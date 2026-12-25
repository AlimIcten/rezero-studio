from __future__ import annotations

import json
import re
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import get_current_user, require_roles, verify_csrf
from app.models import BlockRevision, ChapterBlock, GlossaryTerm, User
from app.schemas import GlossaryStatus
from app.services.glossary_matcher import invalidate_glossary_cache

router = APIRouter(prefix="/api/glossary", tags=["glossary"])


def _serialize_term(t: GlossaryTerm) -> dict:
    return {
        "id": t.id,
        "jp_term": t.jp_term,
        "tr_term": t.tr_term,
        "category": t.category,
        "status": t.status,
        "notes": t.notes,
        "source": t.source,
        "updated_by": t.updated_by,
        "updated_at": t.updated_at.isoformat() if t.updated_at else None,
    }


class GlossaryCreateRequest(BaseModel):
    jp_term: str = Field(min_length=1, max_length=255)
    tr_term: str = Field(min_length=1, max_length=255)
    category: str = Field(default="general", max_length=64)
    notes: str = ""


class GlossaryUpdateRequest(BaseModel):
    tr_term: Optional[str] = Field(default=None, min_length=1, max_length=255)
    category: Optional[str] = Field(default=None, max_length=64)
    status: Optional[GlossaryStatus] = None
    notes: Optional[str] = None
    apply_to_chapter_id: Optional[int] = None


class GlossaryImportRequest(BaseModel):
    terms: dict[str, str]
    category: str = "imported"


@router.get("")
def list_glossary(
    q: str = Query(default=""),
    status_filter: str = Query(default="all", alias="status"),
    category: str = Query(default="all"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    query = db.query(GlossaryTerm)
    if q.strip():
        like = f"%{q.strip()}%"
        query = query.filter(or_(GlossaryTerm.jp_term.ilike(like), GlossaryTerm.tr_term.ilike(like)))
    if status_filter != "all":
        query = query.filter(GlossaryTerm.status == status_filter)
    if category != "all":
        query = query.filter(GlossaryTerm.category == category)

    total = query.count()
    items = (
        query.order_by(GlossaryTerm.id.asc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )
    categories = [r[0] for r in db.query(GlossaryTerm.category).distinct().order_by(GlossaryTerm.category).all()]
    counts = {
        "total": db.query(GlossaryTerm).count(),
        "unverified": db.query(GlossaryTerm).filter(GlossaryTerm.status == "unverified").count(),
        "verified": db.query(GlossaryTerm).filter(GlossaryTerm.status == "verified").count(),
        "edited": db.query(GlossaryTerm).filter(GlossaryTerm.status == "edited").count(),
    }
    return {
        "items": [_serialize_term(t) for t in items],
        "total": total,
        "page": page,
        "page_size": page_size,
        "categories": categories,
        "counts": counts,
    }


@router.post("", dependencies=[Depends(verify_csrf)])
def create_glossary_term(
    payload: GlossaryCreateRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    jp = payload.jp_term.strip()
    if db.query(GlossaryTerm).filter(GlossaryTerm.jp_term == jp).first():
        raise HTTPException(status_code=409, detail="Bu Japonca terim sözlükte zaten mevcut.")
    term = GlossaryTerm(
        jp_term=jp,
        tr_term=payload.tr_term.strip(),
        category=payload.category.strip() or "general",
        status="verified",
        notes=payload.notes.strip(),
        source="manual",
        updated_by=user.id,
    )
    db.add(term)
    db.commit()
    db.refresh(term)
    invalidate_glossary_cache()
    return _serialize_term(term)


@router.post("/{term_id}/verify", dependencies=[Depends(verify_csrf)])
def verify_glossary_term(
    term_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    term = db.get(GlossaryTerm, term_id)
    if not term:
        raise HTTPException(status_code=404, detail="Terim bulunamadı.")
    term.status = "verified"
    term.updated_by = user.id
    db.commit()
    db.refresh(term)
    invalidate_glossary_cache()
    return _serialize_term(term)


@router.patch("/{term_id}", dependencies=[Depends(verify_csrf)])
def update_glossary_term(
    term_id: int,
    payload: GlossaryUpdateRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    term = db.get(GlossaryTerm, term_id)
    if not term:
        raise HTTPException(status_code=404, detail="Terim bulunamadı.")

    old_tr = term.tr_term
    if payload.tr_term is not None and payload.tr_term.strip() != term.tr_term:
        term.tr_term = payload.tr_term.strip()
        term.status = payload.status or "edited"
    elif payload.status is not None:
        term.status = payload.status
    if payload.category is not None:
        term.category = payload.category.strip() or term.category
    if payload.notes is not None:
        term.notes = payload.notes.strip()
    term.updated_by = user.id

    updated_blocks = 0
    if payload.apply_to_chapter_id and old_tr and old_tr != term.tr_term:
        # Honorific/hyphenated terms (e.g. "-tan") can follow a letter immediately ("Emilia-tan"),
        # while normal word terms (e.g. "Rem") require a leading word boundary so "Remzi" is untouched.
        if old_tr[0].isalnum():
            term_re = re.compile(rf"(?<!\w){re.escape(old_tr)}(?!\w)")
        else:
            term_re = re.compile(rf"{re.escape(old_tr)}(?!\w)")
        blocks = (
            db.query(ChapterBlock)
            .filter(
                ChapterBlock.chapter_id == payload.apply_to_chapter_id,
                ChapterBlock.block_type == "paragraph",
            )
            .all()
        )
        for blk in blocks:
            if not term_re.search(blk.translated_tr):
                continue
            prev_text = blk.translated_tr
            new_text = term_re.sub(lambda _m: term.tr_term, blk.translated_tr)
            if new_text == prev_text:
                continue
            blk.translated_tr = new_text
            try:
                matches = json.loads(blk.glossary_matches_json or "[]")
                for m in matches:
                    if m.get("term_id") == term.id:
                        m["tr"] = term.tr_term
                        m["status"] = term.status
                blk.glossary_matches_json = json.dumps(matches, ensure_ascii=False)
            except Exception:
                pass
            blk.version += 1
            blk.updated_by = user.id
            db.add(
                BlockRevision(
                    chapter_id=blk.chapter_id,
                    block_id=blk.id,
                    user_id=user.id,
                    action="edit_text",
                    old_text=prev_text,
                    new_text=blk.translated_tr,
                    old_speaker=blk.speaker_name,
                    new_speaker=blk.speaker_name,
                )
            )
            updated_blocks += 1

    db.commit()
    db.refresh(term)
    invalidate_glossary_cache()
    return {"term": _serialize_term(term), "updated_blocks": updated_blocks}


@router.delete("/{term_id}", dependencies=[Depends(verify_csrf)])
def delete_glossary_term(
    term_id: int,
    _admin: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
) -> dict:
    term = db.get(GlossaryTerm, term_id)
    if not term:
        raise HTTPException(status_code=404, detail="Terim bulunamadı.")
    db.delete(term)
    db.commit()
    invalidate_glossary_cache()
    return {"ok": True}


@router.get("/export")
def export_glossary_json(
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    terms = db.query(GlossaryTerm).order_by(GlossaryTerm.category.asc(), GlossaryTerm.jp_term.asc()).all()
    grouped: dict[str, dict[str, str]] = {}
    for t in terms:
        grouped.setdefault(t.category, {})[t.jp_term] = t.tr_term
    return {"total": len(terms), "terms": grouped}


@router.post("/import", dependencies=[Depends(verify_csrf)])
def import_glossary_json(
    payload: GlossaryImportRequest,
    admin: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
) -> dict:
    added = 0
    updated = 0
    for jp_raw, tr_raw in payload.terms.items():
        jp = jp_raw.strip()
        tr = tr_raw.strip()
        if not jp or not tr:
            continue
        existing = db.query(GlossaryTerm).filter(GlossaryTerm.jp_term == jp).first()
        if existing:
            if existing.tr_term != tr:
                existing.tr_term = tr
                existing.status = "edited"
                existing.updated_by = admin.id
                updated += 1
        else:
            db.add(
                GlossaryTerm(
                    jp_term=jp,
                    tr_term=tr,
                    category=payload.category,
                    status="verified",
                    source="manual",
                    updated_by=admin.id,
                )
            )
            added += 1
    db.commit()
    invalidate_glossary_cache()
    return {"added": added, "updated": updated}
