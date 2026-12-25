from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
import json
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import case, func, or_
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import get_current_user, require_roles, verify_csrf
from app.engine.syosetu import (
    DEFAULT_ARC_TITLES_TR,
    fetch_syosetu_arc_chapters,
    fetch_syosetu_chapter,
    fetch_syosetu_toc,
    is_dialogue_text,
    is_scene_break,
    split_raw_jp_paragraphs,
)
from app.models import Chapter, ChapterBlock, User
from app.routers.api_keys import resolve_api_keys_for_user
from app.schemas import ChapterStatus
from app.services.translation_job import job_manager

router = APIRouter(tags=["chapters"])


class ChapterCreateRequest(BaseModel):
    arc_number: Optional[int] = None
    chapter_key: str = Field(default="1", min_length=1, max_length=32)
    source_url: str = ""
    source_title_jp: str = ""
    title_tr: str = ""
    raw_jp_text: str = ""


class FetchSyosetuRequest(BaseModel):
    url: str
    arc_number: Optional[int] = None
    chapter_key: Optional[str] = None


class FetchByArcRequest(BaseModel):
    arc_number: int = Field(ge=1, le=20)
    chapter_key: str = Field(min_length=1, max_length=32)
    force_refresh: bool = False


class ChapterUpdateRequest(BaseModel):
    arc_number: Optional[int] = None
    chapter_key: Optional[str] = None
    title_tr: Optional[str] = None
    status: Optional[ChapterStatus] = None


class TranslateChapterRequest(BaseModel):
    key_mode: str = "auto"  # auto | personal | shared
    sync: bool = False


def _serialize_chapters(chapters: list[Chapter], db: Session) -> list[dict]:
    if not chapters:
        return []

    chapter_ids = [ch.id for ch in chapters]
    dialogue_rows = (
        db.query(
            ChapterBlock.chapter_id,
            func.coalesce(func.sum(case((ChapterBlock.is_dialogue.is_(True), 1), else_=0)), 0),
            func.coalesce(
                func.sum(
                    case(
                        (
                            (ChapterBlock.is_dialogue.is_(True)) & (ChapterBlock.speaker_status == "approved"),
                            1,
                        ),
                        else_=0,
                    )
                ),
                0,
            ),
        )
        .filter(ChapterBlock.chapter_id.in_(chapter_ids))
        .group_by(ChapterBlock.chapter_id)
        .all()
    )
    dialogue_counts: dict[int, tuple[int, int]] = {
        cid: (int(total or 0), int(approved or 0))
        for cid, total, approved in dialogue_rows
    }

    now = datetime.now(timezone.utc)
    stale_cutoff = now - timedelta(minutes=2)
    active_locks: dict[int, Optional[int]] = {}
    user_ids: set[int] = set()
    for ch in chapters:
        if ch.translator_id:
            user_ids.add(ch.translator_id)
        locked_at = ch.locked_at
        if locked_at and locked_at.tzinfo is None:
            locked_at = locked_at.replace(tzinfo=timezone.utc)
        lock_active = bool(ch.locked_by and locked_at and locked_at > stale_cutoff)
        active_locks[ch.id] = ch.locked_by if lock_active else None
        if lock_active and ch.locked_by:
            user_ids.add(ch.locked_by)

    users_by_id: dict[int, User] = {}
    if user_ids:
        for u in db.query(User).filter(User.id.in_(user_ids)).all():
            users_by_id[u.id] = u

    out: list[dict] = []
    for ch in chapters:
        dialogue_total, dialogue_approved = dialogue_counts.get(ch.id, (0, 0))
        translator = users_by_id.get(ch.translator_id) if ch.translator_id else None
        locker_id = active_locks.get(ch.id)
        locker = users_by_id.get(locker_id) if locker_id else None
        out.append(
            {
                "id": ch.id,
                "arc_number": ch.arc_number,
                "chapter_key": ch.chapter_key,
                "source_url": ch.source_url,
                "source_title_jp": ch.source_title_jp,
                "title_tr": ch.title_tr,
                "status": ch.status,
                "translation_progress": ch.translation_progress,
                "total_paragraphs": ch.total_paragraphs,
                "dialogue_total": dialogue_total,
                "dialogue_approved": dialogue_approved,
                "translator_name": translator.display_name if translator else None,
                "locked_by_name": locker.display_name if locker else None,
                "locked_by": locker_id,
                "wp_post_id": ch.wp_post_id,
                "wp_post_url": ch.wp_post_url,
                "is_running": job_manager.is_running(ch.id),
                "last_error": job_manager.get_last_error(ch.id),
                "recent_logs": job_manager.get_recent_logs(ch.id),
                "created_at": ch.created_at.isoformat(),
                "updated_at": ch.updated_at.isoformat(),
            }
        )
    return out


def _serialize_chapter(ch: Chapter, db: Session) -> dict:
    return _serialize_chapters([ch], db)[0]


def _create_blocks_from_paragraphs(db: Session, chapter_id: int, paragraphs: list[str]) -> int:
    para_count = 0
    prev_was_break = False
    for idx, text in enumerate(paragraphs):
        pos = float((idx + 1) * 100)
        if is_scene_break(text):
            if prev_was_break:
                continue
            prev_was_break = True
            db.add(
                ChapterBlock(
                    chapter_id=chapter_id,
                    position=pos,
                    block_type="scene_break",
                    source_jp=text,
                    translated_tr="△▼△▼△▼△",
                    is_dialogue=False,
                )
            )
        else:
            prev_was_break = False
            para_count += 1
            db.add(
                ChapterBlock(
                    chapter_id=chapter_id,
                    position=pos,
                    block_type="paragraph",
                    source_jp=text,
                    translated_tr="",
                    is_dialogue=is_dialogue_text(text),
                )
            )
    return para_count


@router.get("/api/syosetu/arcs")
def get_syosetu_arcs(_user: User = Depends(get_current_user)) -> list[dict]:
    return [{"arc_number": k, "title": v} for k, v in DEFAULT_ARC_TITLES_TR.items()]


@router.get("/api/syosetu/arc/{arc_number}")
def get_syosetu_arc_chapters(
    arc_number: int,
    refresh: bool = Query(default=False),
    _user: User = Depends(get_current_user),
) -> list[dict]:
    if arc_number < 1 or arc_number > 20:
        raise HTTPException(status_code=400, detail="Geçersiz Kısım (Arc) numarası.")
    try:
        return fetch_syosetu_arc_chapters(arc_number, force_refresh=refresh)
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Syosetu Kısım {arc_number} fihristi alınamadı: {exc}")


@router.post("/api/chapters/fetch-by-arc", dependencies=[Depends(verify_csrf)])
def fetch_chapter_by_arc(
    payload: FetchByArcRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    try:
        arc_items = fetch_syosetu_arc_chapters(payload.arc_number, force_refresh=payload.force_refresh)
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Syosetu fihristi alınamadı: {exc}")

    wanted = payload.chapter_key.strip()
    match = next((it for it in arc_items if str(it["chapter_key"]).lower() == wanted.lower()), None)
    if not match and not payload.force_refresh:
        # Retry once with fresh TOC in case it's a brand-new chapter
        try:
            arc_items = fetch_syosetu_arc_chapters(payload.arc_number, force_refresh=True)
            match = next((it for it in arc_items if str(it["chapter_key"]).lower() == wanted.lower()), None)
        except Exception:
            pass

    if not match:
        raise HTTPException(
            status_code=404,
            detail=f"Kısım {payload.arc_number}, Bölüm {wanted} Syosetu fihristinde bulunamadı.",
        )

    try:
        data = fetch_syosetu_chapter(
            match["url"], arc_number=payload.arc_number, chapter_key=match["chapter_key"]
        )
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Syosetu bölümü çekilemedi: {exc}")

    ch = Chapter(
        arc_number=payload.arc_number,
        chapter_key=match["chapter_key"],
        source_url=data.source_url,
        source_title_jp=data.title_jp or match["title_jp"],
        title_tr="",
        status="draft",
        translator_id=user.id,
    )
    db.add(ch)
    db.flush()
    ch.total_paragraphs = _create_blocks_from_paragraphs(db, ch.id, data.paragraphs)
    db.commit()
    db.refresh(ch)
    return _serialize_chapter(ch, db)


@router.get("/api/syosetu/toc")
def get_syosetu_toc(
    page: int = Query(default=1, ge=1, le=50),
    _user: User = Depends(get_current_user),
) -> list[dict]:
    try:
        return fetch_syosetu_toc(page=page)
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Syosetu fihristi alınamadı: {exc}")


@router.get("/api/chapters")
def list_chapters(
    status_filter: Optional[str] = Query(default=None, alias="status"),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[dict]:
    q = db.query(Chapter)
    if status_filter and status_filter != "all":
        q = q.filter(Chapter.status == status_filter)
    rows = q.order_by(Chapter.updated_at.desc(), Chapter.id.desc()).all()
    return _serialize_chapters(rows, db)


@router.get("/api/chapters/check-duplicate")
def check_duplicate_chapter(
    arc_number: Optional[int] = Query(default=None),
    chapter_key: Optional[str] = Query(default=None),
    source_url: Optional[str] = Query(default=None),
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[dict]:
    clean_key = (chapter_key or "").strip().lower()
    clean_url = (source_url or "").strip().rstrip("/").lower()
    if not clean_key and not clean_url:
        return []

    conditions = []
    if clean_url:
        norm_url = func.lower(func.rtrim(func.trim(Chapter.source_url), "/"))
        conditions.append((Chapter.source_url != "") & (norm_url == clean_url))
    if clean_key:
        key_cond = func.lower(func.trim(Chapter.chapter_key)) == clean_key
        if arc_number is not None:
            key_cond = key_cond & (Chapter.arc_number == arc_number)
        conditions.append(key_cond)

    matches = (
        db.query(Chapter)
        .filter(or_(*conditions))
        .order_by(Chapter.updated_at.desc(), Chapter.id.desc())
        .all()
    )
    return _serialize_chapters(matches, db)


@router.post("/api/chapters", dependencies=[Depends(verify_csrf)])
def create_chapter(
    payload: ChapterCreateRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    ch = Chapter(
        arc_number=payload.arc_number,
        chapter_key=payload.chapter_key.strip(),
        source_url=payload.source_url.strip(),
        source_title_jp=payload.source_title_jp.strip(),
        title_tr=payload.title_tr.strip(),
        status="draft",
        translator_id=user.id,
    )
    db.add(ch)
    db.flush()

    paragraphs = split_raw_jp_paragraphs(payload.raw_jp_text)
    ch.total_paragraphs = _create_blocks_from_paragraphs(db, ch.id, paragraphs)
    db.commit()
    db.refresh(ch)
    return _serialize_chapter(ch, db)


@router.post("/api/chapters/fetch-syosetu", dependencies=[Depends(verify_csrf)])
def fetch_chapter_from_syosetu(
    payload: FetchSyosetuRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    try:
        data = fetch_syosetu_chapter(payload.url)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Syosetu bölümü çekilemedi: {exc}")

    ch = Chapter(
        arc_number=payload.arc_number,
        chapter_key=(payload.chapter_key or data.chapter_key).strip(),
        source_url=data.source_url,
        source_title_jp=data.title_jp,
        title_tr="",
        status="draft",
        translator_id=user.id,
    )
    db.add(ch)
    db.flush()
    ch.total_paragraphs = _create_blocks_from_paragraphs(db, ch.id, data.paragraphs)
    db.commit()
    db.refresh(ch)
    return _serialize_chapter(ch, db)


@router.get("/api/chapters/{chapter_id}")
def get_chapter(
    chapter_id: int,
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    ch = db.get(Chapter, chapter_id)
    if not ch:
        raise HTTPException(status_code=404, detail="Bölüm bulunamadı.")
    return _serialize_chapter(ch, db)


@router.patch("/api/chapters/{chapter_id}", dependencies=[Depends(verify_csrf)])
def update_chapter(
    chapter_id: int,
    payload: ChapterUpdateRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    ch = db.get(Chapter, chapter_id)
    if not ch:
        raise HTTPException(status_code=404, detail="Bölüm bulunamadı.")
    if payload.arc_number is not None:
        ch.arc_number = payload.arc_number
    if payload.chapter_key is not None and payload.chapter_key.strip():
        ch.chapter_key = payload.chapter_key.strip()[:32]
    if payload.title_tr is not None:
        ch.title_tr = payload.title_tr.strip()
    if payload.status is not None:
        ch.status = payload.status
    db.commit()
    db.refresh(ch)
    return _serialize_chapter(ch, db)


@router.delete("/api/chapters/{chapter_id}", dependencies=[Depends(verify_csrf)])
def delete_chapter(
    chapter_id: int,
    _admin: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
) -> dict:
    ch = db.get(Chapter, chapter_id)
    if not ch:
        raise HTTPException(status_code=404, detail="Bölüm bulunamadı.")
    job_manager.cancel(chapter_id)
    db.delete(ch)
    db.commit()
    return {"ok": True}


@router.post("/api/chapters/{chapter_id}/translate", dependencies=[Depends(verify_csrf)])
def start_chapter_translation(
    chapter_id: int,
    payload: TranslateChapterRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    ch = db.get(Chapter, chapter_id)
    if not ch:
        raise HTTPException(status_code=404, detail="Bölüm bulunamadı.")
    keys = resolve_api_keys_for_user(db, user, mode=payload.key_mode)
    if not keys:
        raise HTTPException(
            status_code=400,
            detail="Aktif Gemini API anahtarı yok. Ayarlardan kişisel veya ortak anahtar ekleyin.",
        )
    if payload.sync:
        return job_manager.run_chapter_translation(chapter_id, keys)
    started = job_manager.start_background(chapter_id, keys)
    return {"started": started, "status": "translating"}


@router.post("/api/chapters/{chapter_id}/cancel", dependencies=[Depends(verify_csrf)])
def cancel_chapter_translation(
    chapter_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    ch = db.get(Chapter, chapter_id)
    cancelled = job_manager.cancel(chapter_id)
    if ch and ch.status == "translating" and not job_manager.is_running(chapter_id):
        ch.status = "draft"
        db.commit()
    return {"cancelled": cancelled}


@router.get("/api/chapters/{chapter_id}/events")
async def chapter_events(
    chapter_id: int,
    _user: User = Depends(get_current_user),
):
    loop = asyncio.get_running_loop()
    queue = job_manager.subscribe(chapter_id, loop)

    async def event_stream():
        try:
            yield f"event: ping\ndata: {json.dumps({'ok': True})}\n\n"
            while True:
                try:
                    msg = await asyncio.wait_for(queue.get(), timeout=15.0)
                    ev_name = msg.get("event", "message")
                    data = json.dumps(msg.get("data", {}), ensure_ascii=False)
                    yield f"event: {ev_name}\ndata: {data}\n\n"
                    if ev_name in {"completed", "cancelled", "job_error"}:
                        break
                except asyncio.TimeoutError:
                    yield f"event: ping\ndata: {json.dumps({'ok': True})}\n\n"
        finally:
            job_manager.unsubscribe(chapter_id, queue)

    return StreamingResponse(event_stream(), media_type="text/event-stream")
