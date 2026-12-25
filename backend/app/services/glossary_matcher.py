from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
import threading
from typing import Optional

from sqlalchemy import event
from sqlalchemy.orm import Session

from app.models import GlossaryTerm


@dataclass(frozen=True, slots=True)
class GlossaryTermSnapshot:
    id: int
    jp_term: str
    tr_term: str
    category: str
    status: str


_CACHE_LOCK = threading.Lock()
_CACHED_BIND_KEY: Optional[str] = None
_CACHED_TERMS: Optional[tuple[GlossaryTermSnapshot, ...]] = None


def invalidate_glossary_cache() -> None:
    global _CACHED_BIND_KEY, _CACHED_TERMS
    with _CACHE_LOCK:
        _CACHED_BIND_KEY = None
        _CACHED_TERMS = None


def _on_glossary_orm_change(_mapper, _connection, _target) -> None:
    invalidate_glossary_cache()


event.listen(GlossaryTerm, "after_insert", _on_glossary_orm_change)
event.listen(GlossaryTerm, "after_update", _on_glossary_orm_change)
event.listen(GlossaryTerm, "after_delete", _on_glossary_orm_change)


def get_cached_glossary_terms(db: Session) -> tuple[GlossaryTermSnapshot, ...]:
    """Return pre-sorted (longest jp_term first) glossary snapshots with thread-safe in-memory caching."""
    global _CACHED_BIND_KEY, _CACHED_TERMS
    bind = db.get_bind()
    bind_key = str(getattr(bind, "url", id(bind)))

    with _CACHE_LOCK:
        if _CACHED_TERMS is not None and _CACHED_BIND_KEY == bind_key:
            return _CACHED_TERMS

    rows = (
        db.query(
            GlossaryTerm.id,
            GlossaryTerm.jp_term,
            GlossaryTerm.tr_term,
            GlossaryTerm.category,
            GlossaryTerm.status,
        )
        .all()
    )
    snapshots = tuple(
        sorted(
            (
                GlossaryTermSnapshot(
                    id=r[0],
                    jp_term=r[1],
                    tr_term=r[2],
                    category=r[3],
                    status=r[4],
                )
                for r in rows
                if r[1]
            ),
            key=lambda t: len(t.jp_term),
            reverse=True,
        )
    )
    with _CACHE_LOCK:
        _CACHED_BIND_KEY = bind_key
        _CACHED_TERMS = snapshots
    return snapshots


def find_glossary_matches(
    jp_text: str,
    terms: Sequence[GlossaryTerm | GlossaryTermSnapshot],
    max_matches: int = 30,
    *,
    presorted: bool = False,
) -> list[dict]:
    """Find JP glossary terms appearing in jp_text, longest-first."""
    if not jp_text or not terms:
        return []
    matches: list[dict] = []
    seen_ids: set[int] = set()
    # Sort longest JP term first so compound names match before short substrings
    ordered = terms if presorted else sorted(terms, key=lambda t: len(t.jp_term), reverse=True)
    for term in ordered:
        if term.id in seen_ids:
            continue
        if term.jp_term in jp_text:
            seen_ids.add(term.id)
            matches.append(
                {
                    "term_id": term.id,
                    "jp": term.jp_term,
                    "tr": term.tr_term,
                    "category": term.category,
                    "status": term.status,
                    "match_type": "context",
                }
            )
            if len(matches) >= max_matches:
                break
    return matches


def format_glossary_prompt_hint(matches: list[dict]) -> str:
    if not matches:
        return ""
    seen: set[tuple[str, str]] = set()
    lines: list[str] = []
    for m in matches:
        pair = (m["jp"], m["tr"])
        if pair in seen:
            continue
        seen.add(pair)
        lines.append(f"- {m['jp']} = {m['tr']}")
    return "\n".join(lines)
