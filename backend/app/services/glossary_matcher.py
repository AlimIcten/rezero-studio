from __future__ import annotations

from app.models import GlossaryTerm


def find_glossary_matches(
    jp_text: str,
    terms: list[GlossaryTerm],
    max_matches: int = 30,
) -> list[dict]:
    """Find JP glossary terms appearing in jp_text, longest-first."""
    if not jp_text or not terms:
        return []
    matches: list[dict] = []
    seen_ids: set[int] = set()
    # Sort longest JP term first so compound names match before short substrings
    ordered = sorted(terms, key=lambda t: len(t.jp_term), reverse=True)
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
