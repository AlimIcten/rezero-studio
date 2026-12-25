from __future__ import annotations

import json
import secrets
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional

from urllib.parse import urlparse

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import update
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db
from app.deps import get_current_user, verify_csrf
from app.engine.syosetu import is_dialogue_text
from app.models import BlockRevision, Chapter, ChapterBlock, GlossaryTerm, User
from app.routers.api_keys import resolve_api_keys_for_user
from app.schemas import BlockType, NoteStyle
from app.services.glossary_matcher import find_glossary_matches, get_cached_glossary_terms
from app.services.speaker_tagger import suggest_speakers_for_chapter

router = APIRouter(tags=["editor"])

ALLOWED_IMAGE_MIMES = {
    "image/png": ".png",
    "image/jpeg": ".jpg",
    "image/webp": ".webp",
}
MAX_IMAGE_BYTES = 10 * 1024 * 1024


def _has_valid_image_magic(data: bytes, mime: str) -> bool:
    if mime == "image/png":
        return data.startswith(b"\x89PNG\r\n\x1a\n")
    if mime == "image/jpeg":
        return data.startswith(b"\xff\xd8\xff")
    if mime == "image/webp":
        return len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP"
    return False


def _validate_optional_http_url(url: Optional[str], field_label: str) -> Optional[str]:
    if url is None:
        return None
    raw = url.strip()
    if not raw:
        return ""
    parsed = urlparse(raw)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise HTTPException(status_code=400, detail=f"{field_label} geçerli bir http/https adresi olmalıdır.")
    return raw


def _validate_optional_local_filename(path_str: Optional[str]) -> Optional[str]:
    if path_str is None:
        return None
    raw = path_str.strip()
    if not raw:
        return ""
    if Path(raw).name != raw or ".." in raw or "/" in raw or "\\" in raw:
        raise HTTPException(status_code=400, detail="Geçersiz yerel görsel dosya adı.")
    return raw


def serialize_block(b: ChapterBlock, live_terms: Optional[dict[int, GlossaryTerm]] = None) -> dict:
    try:
        suggestion = json.loads(b.speaker_suggestion_json) if b.speaker_suggestion_json else None
    except Exception:
        suggestion = None
    try:
        matches = json.loads(b.glossary_matches_json) if b.glossary_matches_json else []
    except Exception:
        matches = []
    if live_terms and isinstance(matches, list):
        refreshed = []
        for m in matches:
            if not isinstance(m, dict):
                continue
            tid = m.get("term_id")
            lt = live_terms.get(tid) if isinstance(tid, int) else None
            if lt:
                refreshed.append({**m, "tr": lt.tr_term, "status": lt.status, "category": lt.category})
            else:
                refreshed.append(m)
        matches = refreshed
    return {
        "id": b.id,
        "chapter_id": b.chapter_id,
        "position": b.position,
        "block_type": b.block_type,
        "source_jp": b.source_jp,
        "translated_tr": b.translated_tr,
        "is_dialogue": b.is_dialogue,
        "speaker_name": b.speaker_name,
        "speaker_status": b.speaker_status,
        "speaker_suggestion": suggestion,
        "glossary_matches": matches,
        "image_url": b.image_url,
        "image_local_path": b.image_local_path,
        "image_credit_url": b.image_credit_url,
        "image_credit_label": b.image_credit_label,
        "image_alt": b.image_alt,
        "note_style": b.note_style,
        "version": b.version,
        "updated_by": b.updated_by,
        "updated_at": b.updated_at.isoformat() if b.updated_at else None,
    }


class BlockUpdateRequest(BaseModel):
    version: int
    translated_tr: Optional[str] = None
    source_jp: Optional[str] = None
    speaker_name: Optional[str] = None
    image_url: Optional[str] = None
    image_local_path: Optional[str] = None
    image_credit_url: Optional[str] = None
    image_credit_label: Optional[str] = None
    image_alt: Optional[str] = None
    note_style: Optional[NoteStyle] = None


class BlockInsertRequest(BaseModel):
    after_block_id: Optional[int] = None
    block_type: BlockType = "paragraph"
    translated_tr: str = ""
    source_jp: str = ""
    image_url: str = ""
    image_local_path: str = ""
    image_credit_url: str = ""
    image_credit_label: str = "Görsel Sahibi"
    image_alt: str = ""
    note_style: NoteStyle = "inline"


@router.get("/api/chapters/{chapter_id}/blocks")
def list_blocks(
    chapter_id: int,
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[dict]:
    if not db.get(Chapter, chapter_id):
        raise HTTPException(status_code=404, detail="Bölüm bulunamadı.")
    blocks = (
        db.query(ChapterBlock)
        .filter(ChapterBlock.chapter_id == chapter_id)
        .order_by(ChapterBlock.position.asc(), ChapterBlock.id.asc())
        .all()
    )
    term_ids: set[int] = set()
    for b in blocks:
        try:
            for m in json.loads(b.glossary_matches_json or "[]"):
                if isinstance(m, dict) and isinstance(m.get("term_id"), int):
                    term_ids.add(m["term_id"])
        except Exception:
            pass
    live_terms: dict[int, GlossaryTerm] = {}
    if term_ids:
        for t in db.query(GlossaryTerm).filter(GlossaryTerm.id.in_(term_ids)).all():
            live_terms[t.id] = t
    return [serialize_block(b, live_terms=live_terms) for b in blocks]


@router.patch("/api/blocks/{block_id}", dependencies=[Depends(verify_csrf)])
def update_block(
    block_id: int,
    payload: BlockUpdateRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    blk = db.get(ChapterBlock, block_id)
    if not blk:
        raise HTTPException(status_code=404, detail="Blok bulunamadı.")

    if payload.version != blk.version:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "message": "Bu paragraf başka bir kullanıcı tarafından güncellendi. Güncel metni inceleyin.",
                "current": serialize_block(blk),
            },
        )

    old_text = blk.translated_tr
    old_speaker = blk.speaker_name

    new_translated = payload.translated_tr if payload.translated_tr is not None else blk.translated_tr
    new_source_jp = payload.source_jp if payload.source_jp is not None else blk.source_jp
    new_is_dialogue = (
        is_dialogue_text(new_source_jp, new_translated)
        if blk.block_type == "paragraph" and (payload.translated_tr is not None or payload.source_jp is not None)
        else blk.is_dialogue
    )
    new_speaker = payload.speaker_name.strip() if payload.speaker_name is not None else blk.speaker_name
    new_speaker_status = (
        ("approved" if new_speaker else "none")
        if payload.speaker_name is not None
        else blk.speaker_status
    )
    new_image_url = _validate_optional_http_url(payload.image_url, "Görsel URL")
    new_credit_url = _validate_optional_http_url(payload.image_credit_url, "Görsel Sahibi URL")
    new_local_path = _validate_optional_local_filename(payload.image_local_path)

    update_values = {
        "translated_tr": new_translated,
        "source_jp": new_source_jp,
        "is_dialogue": new_is_dialogue,
        "speaker_name": new_speaker,
        "speaker_status": new_speaker_status,
        "image_url": new_image_url if new_image_url is not None else blk.image_url,
        "image_local_path": new_local_path if new_local_path is not None else blk.image_local_path,
        "image_credit_url": new_credit_url if new_credit_url is not None else blk.image_credit_url,
        "image_credit_label": (
            (payload.image_credit_label.strip() or "Görsel Sahibi")
            if payload.image_credit_label is not None
            else blk.image_credit_label
        ),
        "image_alt": payload.image_alt.strip() if payload.image_alt is not None else blk.image_alt,
        "note_style": payload.note_style if payload.note_style is not None else blk.note_style,
        "version": ChapterBlock.version + 1,
        "updated_by": user.id,
    }

    if blk.block_type == "paragraph" and payload.source_jp is not None:
        if new_source_jp:
            terms = get_cached_glossary_terms(db)
            recomputed = find_glossary_matches(new_source_jp, terms, presorted=True)
            update_values["glossary_matches_json"] = json.dumps(recomputed, ensure_ascii=False)
        else:
            update_values["glossary_matches_json"] = "[]"

    res = db.execute(
        update(ChapterBlock)
        .where(ChapterBlock.id == block_id, ChapterBlock.version == payload.version)
        .values(**update_values)
    )
    if res.rowcount != 1:
        db.expire(blk)
        fresh = db.get(ChapterBlock, block_id)
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "message": "Bu paragraf başka bir kullanıcı tarafından güncellendi. Güncel metni inceleyin.",
                "current": serialize_block(fresh) if fresh else None,
            },
        )

    if new_translated != old_text or new_speaker != old_speaker:
        db.add(
            BlockRevision(
                chapter_id=blk.chapter_id,
                block_id=blk.id,
                user_id=user.id,
                action="edit_text",
                old_text=old_text,
                new_text=new_translated,
                old_speaker=old_speaker,
                new_speaker=new_speaker,
            )
        )

    # Keep chapter.translation_progress in sync with manual edits
    if blk.block_type == "paragraph" and payload.translated_tr is not None:
        ch = db.get(Chapter, blk.chapter_id)
        if ch:
            para_rows = (
                db.query(ChapterBlock.translated_tr)
                .filter(ChapterBlock.chapter_id == blk.chapter_id, ChapterBlock.block_type == "paragraph")
                .all()
            )
            ch.total_paragraphs = len(para_rows)
            ch.translation_progress = sum(1 for (txt,) in para_rows if (txt or "").strip())

    db.commit()
    db.expire(blk)
    blk = db.get(ChapterBlock, block_id)
    return serialize_block(blk)


@router.post("/api/chapters/{chapter_id}/blocks", dependencies=[Depends(verify_csrf)])
def insert_block(
    chapter_id: int,
    payload: BlockInsertRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    ch = db.get(Chapter, chapter_id)
    if not ch:
        raise HTTPException(status_code=404, detail="Bölüm bulunamadı.")

    blocks = (
        db.query(ChapterBlock)
        .filter(ChapterBlock.chapter_id == chapter_id)
        .order_by(ChapterBlock.position.asc(), ChapterBlock.id.asc())
        .all()
    )

    if payload.after_block_id is None:
        new_pos = (blocks[0].position / 2.0) if blocks else 100.0
    else:
        idx = next((i for i, b in enumerate(blocks) if b.id == payload.after_block_id), None)
        if idx is None:
            raise HTTPException(status_code=404, detail="Referans blok bulunamadı.")
        prev_pos = blocks[idx].position
        if idx + 1 < len(blocks):
            next_pos = blocks[idx + 1].position
            new_pos = (prev_pos + next_pos) / 2.0
        else:
            new_pos = prev_pos + 100.0

    safe_img_url = _validate_optional_http_url(payload.image_url, "Görsel URL") or ""
    safe_credit_url = _validate_optional_http_url(payload.image_credit_url, "Görsel Sahibi URL") or ""
    safe_local_path = _validate_optional_local_filename(payload.image_local_path) or ""

    default_text = "△▼△▼△▼△" if payload.block_type == "scene_break" else payload.translated_tr
    blk = ChapterBlock(
        chapter_id=chapter_id,
        position=new_pos,
        block_type=payload.block_type,
        source_jp=payload.source_jp,
        translated_tr=default_text,
        is_dialogue=(
            is_dialogue_text(payload.source_jp, default_text)
            if payload.block_type == "paragraph"
            else False
        ),
        image_url=safe_img_url,
        image_local_path=safe_local_path,
        image_credit_url=safe_credit_url,
        image_credit_label=payload.image_credit_label.strip() or "Görsel Sahibi",
        image_alt=payload.image_alt.strip(),
        note_style=payload.note_style,
        updated_by=user.id,
    )
    db.add(blk)
    db.flush()
    db.add(
        BlockRevision(
            chapter_id=chapter_id,
            block_id=blk.id,
            user_id=user.id,
            action="insert_block",
            old_text="",
            new_text=f"[{payload.block_type}] {default_text[:120]}",
        )
    )
    db.commit()
    db.refresh(blk)
    return serialize_block(blk)


@router.delete("/api/blocks/{block_id}", dependencies=[Depends(verify_csrf)])
def delete_block(
    block_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    blk = db.get(ChapterBlock, block_id)
    if not blk:
        raise HTTPException(status_code=404, detail="Blok bulunamadı.")
    db.add(
        BlockRevision(
            chapter_id=blk.chapter_id,
            block_id=None,
            user_id=user.id,
            action="delete_block",
            old_text=blk.translated_tr,
            new_text="",
            old_speaker=blk.speaker_name,
        )
    )
    db.delete(blk)
    db.commit()
    return {"ok": True}


@router.post("/api/chapters/{chapter_id}/lock", dependencies=[Depends(verify_csrf)])
def heartbeat_chapter_lock(
    chapter_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    ch = db.get(Chapter, chapter_id)
    if not ch:
        raise HTTPException(status_code=404, detail="Bölüm bulunamadı.")

    now = datetime.now(timezone.utc)
    stale_cutoff = now - timedelta(minutes=2)
    locked_at = ch.locked_at
    if locked_at and locked_at.tzinfo is None:
        locked_at = locked_at.replace(tzinfo=timezone.utc)

    if ch.locked_by and ch.locked_by != user.id and locked_at and locked_at > stale_cutoff:
        locker = db.get(User, ch.locked_by)
        return {
            "locked": False,
            "locked_by_other": True,
            "locked_by_name": locker.display_name if locker else "Başka bir kullanıcı",
        }

    ch.locked_by = user.id
    ch.locked_at = now
    db.commit()
    return {"locked": True, "locked_by_other": False, "locked_by_name": user.display_name}


@router.delete("/api/chapters/{chapter_id}/lock", dependencies=[Depends(verify_csrf)])
def release_chapter_lock(
    chapter_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    ch = db.get(Chapter, chapter_id)
    if ch and (ch.locked_by == user.id or user.role == "admin"):
        ch.locked_by = None
        ch.locked_at = None
        db.commit()
    return {"released": True}


@router.get("/api/chapters/{chapter_id}/revisions")
def list_revisions(
    chapter_id: int,
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[dict]:
    revs = (
        db.query(BlockRevision)
        .filter(BlockRevision.chapter_id == chapter_id)
        .order_by(BlockRevision.id.desc())
        .limit(150)
        .all()
    )
    users_cache: dict[int, str] = {}
    out: list[dict] = []
    for r in revs:
        uname = "Sistem"
        if r.user_id:
            if r.user_id not in users_cache:
                u = db.get(User, r.user_id)
                users_cache[r.user_id] = u.display_name if u else f"#{r.user_id}"
            uname = users_cache[r.user_id]
        out.append(
            {
                "id": r.id,
                "block_id": r.block_id,
                "user_name": uname,
                "action": r.action,
                "old_text": r.old_text,
                "new_text": r.new_text,
                "old_speaker": r.old_speaker,
                "new_speaker": r.new_speaker,
                "created_at": r.created_at.isoformat(),
            }
        )
    return out


@router.post("/api/revisions/{revision_id}/restore", dependencies=[Depends(verify_csrf)])
def restore_revision(
    revision_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    rev = db.get(BlockRevision, revision_id)
    if not rev or not rev.block_id:
        raise HTTPException(status_code=404, detail="Geri alınabilecek revizyon bulunamadı.")
    if rev.action in {"insert_block", "delete_block"}:
        raise HTTPException(status_code=400, detail="Blok ekleme/silme kayıtları metin olarak geri alınamaz.")
    blk = db.get(ChapterBlock, rev.block_id)
    if not blk:
        raise HTTPException(status_code=404, detail="İlgili blok artık mevcut değil.")

    prev_text = blk.translated_tr
    prev_speaker = blk.speaker_name
    blk.translated_tr = rev.old_text
    # Only revert speaker fields when restoring a speaker action; never wipe approved speakers on edit_text restore
    if rev.action in {"approve_speaker", "change_speaker", "reject_speaker"}:
        blk.speaker_name = rev.old_speaker
        blk.speaker_status = "approved" if rev.old_speaker else "none"
    if blk.block_type == "paragraph":
        blk.is_dialogue = is_dialogue_text(blk.source_jp, blk.translated_tr)
    blk.version += 1
    blk.updated_by = user.id
    db.add(
        BlockRevision(
            chapter_id=blk.chapter_id,
            block_id=blk.id,
            user_id=user.id,
            action="restore",
            old_text=prev_text,
            new_text=blk.translated_tr,
            old_speaker=prev_speaker,
            new_speaker=blk.speaker_name,
        )
    )
    db.commit()
    db.refresh(blk)
    return serialize_block(blk)


@router.post("/api/chapters/{chapter_id}/uploads", dependencies=[Depends(verify_csrf)])
async def upload_chapter_image(
    chapter_id: int,
    file: UploadFile = File(...),
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    if not db.get(Chapter, chapter_id):
        raise HTTPException(status_code=404, detail="Bölüm bulunamadı.")

    mime = (file.content_type or "").lower()
    if mime not in ALLOWED_IMAGE_MIMES:
        raise HTTPException(
            status_code=400,
            detail="Yalnızca PNG, JPG ve WEBP görseller yüklenebilir.",
        )

    data = await file.read(MAX_IMAGE_BYTES + 1)
    if len(data) == 0 or len(data) > MAX_IMAGE_BYTES:
        raise HTTPException(status_code=400, detail="Görsel boyutu 1 B – 10 MB arasında olmalıdır.")
    if not _has_valid_image_magic(data, mime):
        raise HTTPException(status_code=400, detail="Dosya içeriği geçerli bir görsel değil.")

    ext = ALLOWED_IMAGE_MIMES[mime]
    filename = f"ch{chapter_id}_{secrets.token_hex(8)}{ext}"
    uploads_dir = get_settings().uploads_dir
    dest = uploads_dir / filename
    dest.write_bytes(data)

    return {
        "filename": filename,
        "preview_url": f"/api/uploads/{filename}",
        "size": len(data),
    }


@router.get("/api/uploads/{filename}")
def get_uploaded_image(
    filename: str,
    _user: User = Depends(get_current_user),
):
    safe_name = Path(filename).name
    if safe_name != filename or ".." in filename:
        raise HTTPException(status_code=400, detail="Geçersiz dosya adı.")
    file_path = get_settings().uploads_dir / safe_name
    if not file_path.exists():
        raise HTTPException(status_code=404, detail="Görsel bulunamadı.")
    return FileResponse(str(file_path))


class SpeakerActionRequest(BaseModel):
    action: str = Field(pattern="^(approve|change|reject)$")
    speaker_name: Optional[str] = None


class SuggestSpeakersRequest(BaseModel):
    key_mode: str = "auto"


@router.post("/api/chapters/{chapter_id}/suggest-speakers", dependencies=[Depends(verify_csrf)])
def run_speaker_suggestions(
    chapter_id: int,
    payload: Optional[SuggestSpeakersRequest] = None,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    if not db.get(Chapter, chapter_id):
        raise HTTPException(status_code=404, detail="Bölüm bulunamadı.")
    mode = payload.key_mode if payload else "auto"
    keys = resolve_api_keys_for_user(db, user, mode=mode)
    if not keys:
        raise HTTPException(status_code=400, detail="Aktif Gemini API anahtarı bulunamadı.")
    try:
        return suggest_speakers_for_chapter(db, chapter_id, keys)
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Konuşmacı önerisi başarısız: {exc}")


@router.post("/api/blocks/{block_id}/speaker", dependencies=[Depends(verify_csrf)])
def handle_speaker_action(
    block_id: int,
    payload: SpeakerActionRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    blk = db.get(ChapterBlock, block_id)
    if not blk:
        raise HTTPException(status_code=404, detail="Blok bulunamadı.")

    old_speaker = blk.speaker_name
    if payload.action == "approve":
        try:
            suggestion = json.loads(blk.speaker_suggestion_json) if blk.speaker_suggestion_json else None
        except Exception:
            suggestion = None
        chosen = (payload.speaker_name or (suggestion or {}).get("speaker") or "").strip()
        if not chosen:
            raise HTTPException(status_code=400, detail="Onaylanacak konuşmacı önerisi yok.")
        blk.speaker_name = chosen
        blk.speaker_status = "approved"
        rev_action = "approve_speaker"
    elif payload.action == "change":
        chosen = (payload.speaker_name or "").strip()
        if not chosen:
            raise HTTPException(status_code=400, detail="Yeni konuşmacı adı boş olamaz.")
        blk.speaker_name = chosen
        blk.speaker_status = "approved"
        rev_action = "change_speaker"
    else:
        blk.speaker_name = ""
        blk.speaker_status = "rejected"
        rev_action = "reject_speaker"

    blk.version += 1
    blk.updated_by = user.id
    db.add(
        BlockRevision(
            chapter_id=blk.chapter_id,
            block_id=blk.id,
            user_id=user.id,
            action=rev_action,
            old_text=blk.translated_tr,
            new_text=blk.translated_tr,
            old_speaker=old_speaker,
            new_speaker=blk.speaker_name,
        )
    )
    db.commit()
    db.refresh(blk)
    return serialize_block(blk)
