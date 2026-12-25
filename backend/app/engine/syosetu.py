from __future__ import annotations

import json
import os
import re
import tempfile
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Optional
from urllib.parse import urljoin, urlparse

import httpx
from bs4 import BeautifulSoup

from app.config import get_settings

SYOSETU_ROOT = "https://ncode.syosetu.com"
SYOSETU_BASE = "https://ncode.syosetu.com/n2267be"
ALLOWED_HOSTS = {"ncode.syosetu.com"}
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
)

DEFAULT_ARC_TITLES_TR: dict[int, str] = {
    1: "Kısım 1: Çalkantılı Başkent Günü",
    2: "Kısım 2: Malikânedeki Çalkantılı Hafta",
    3: "Kısım 3: Kraliyet Başkenti'ne Dönüş",
    4: "Kısım 4: Ebedi Sözleşme",
    5: "Kısım 5: Tarihi Yazan Yıldızlar",
    6: "Kısım 6: Anıların Koridoru",
    7: "Kısım 7: Kurtlar Ülkesi",
    8: "Kısım 8: Vincent Vollachia",
    9: "Kısım 9: İsimsiz Yıldızın Işığı",
    10: "Kısım 10: Aslan Kralın Ülkesi",
}

ROMAN_ARCS: dict[int, str] = {
    1: "I", 2: "II", 3: "III", 4: "IV", 5: "V",
    6: "VI", 7: "VII", 8: "VIII", 9: "IX", 10: "X",
}

SCENE_BREAK_RE = re.compile(r"^[\s△▼▽▲※＊*・\-—―─=＝]+$")
_JP_DIGITS = str.maketrans("０１２３４５６７８９", "0123456789")
_TOC_TTL_SECONDS = 3600
_TOC_CACHE_LOCK = threading.Lock()


@dataclass
class SyosetuChapterData:
    source_url: str
    title_jp: str
    paragraphs: list[str]
    arc_number: Optional[int] = None
    chapter_key: str = "1"


def is_scene_break(text: str) -> bool:
    s = (text or "").strip()
    if not s:
        return False
    if "△▼" in s or "※" in s:
        return len(s) <= 40 and bool(SCENE_BREAK_RE.match(s))
    return len(s) >= 3 and len(s) <= 30 and bool(SCENE_BREAK_RE.match(s))


def _is_full_quoted_dialogue(text: str, open_ch: str, close_ch: str) -> bool:
    """Return True if text is a dialogue enclosed in open_ch..close_ch (allowing nested quotes
    or slash-separated dual dialogue), and False if open_ch..close_ch only wraps a leading term
    followed by narration (e.g. '『色欲』の大罪司教...')."""
    if not text.startswith(open_ch):
        return False
    depth = 0
    for idx, ch in enumerate(text):
        if ch == open_ch:
            depth += 1
        elif ch == close_ch:
            depth -= 1
            if depth == 0:
                rest = text[idx + 1 :].strip()
                if not rest:
                    return True
                # Allow dual dialogue on the same line: 「...」／「...」 or 「...」 / 「...」
                if rest[0] in {"/", "／"}:
                    after_slash = rest[1:].strip()
                    return after_slash.startswith(("「", "『", "“", '"'))
                # Trailing narration after closing quote means this was a quoted term, not dialogue
                return False
    # Unclosed opening quote (e.g. truncated speech) still counts as dialogue
    return depth > 0


def is_dialogue_text(jp_text: str, tr_text: str = "") -> bool:
    jp = (jp_text or "").strip()
    tr = (tr_text or "").strip()
    if jp:
        if jp.startswith("「"):
            return _is_full_quoted_dialogue(jp, "「", "」")
        if jp.startswith("『"):
            return _is_full_quoted_dialogue(jp, "『", "』")
        return False
    if tr.startswith("“"):
        return _is_full_quoted_dialogue(tr, "“", "”")
    if tr.startswith('"'):
        # Simple check for straight quotes: closing quote must be at the end
        end_idx = tr.find('"', 1)
        return end_idx == -1 or end_idx == len(tr) - 1
    return False


def validate_syosetu_url(url: str) -> str:
    parsed = urlparse((url or "").strip())
    if parsed.scheme != "https" or (parsed.hostname or "").lower() not in ALLOWED_HOSTS:
        raise ValueError("Yalnızca https://ncode.syosetu.com/ bağlantıları desteklenir.")
    if parsed.username or parsed.password:
        raise ValueError("Geçersiz Syosetu URL.")
    return parsed.geturl()


def split_raw_jp_paragraphs(raw_text: str) -> list[str]:
    text = (raw_text or "").replace("\r\n", "\n").replace("\r", "\n")
    lines = [ln.strip() for ln in text.split("\n")]
    return [ln for ln in lines if ln]


def extract_arc_number(arc_title: str) -> int:
    if not arc_title:
        return 0
    jp_map = {
        "一": 1, "二": 2, "三": 3, "四": 4, "五": 5,
        "六": 6, "七": 7, "八": 8, "九": 9, "十": 10,
    }
    m = re.search(r"第([一二三四五六七八九十]+)章", arc_title)
    if m:
        raw = m.group(1)
        if raw in jp_map:
            return jp_map[raw]
        if raw.startswith("十"):
            return 10 + jp_map.get(raw[1:], 0)
    m2 = re.search(r"(?:第\s*(\d+)\s*章|Arc\s*(\d+))", arc_title, re.I)
    if m2:
        return int(m2.group(1) or m2.group(2))
    return 0


def extract_syosetu_chapter_number(title: str) -> Optional[int]:
    if not title:
        return None
    norm = title.translate(_JP_DIGITS)
    if any(k in norm for k in ("プロローグ", "幕間", "閑話", "後日談")) and not re.search(r"章\s*第?\s*\d+", norm):
        return None
    m = re.search(r"章\s*第?\s*(\d{1,3})", norm)
    if m:
        return int(m.group(1))
    m2 = re.match(r"^\s*第?\s*(\d{1,3})\s*[話章\s ]", norm)
    if m2:
        return int(m2.group(1))
    return None


def strip_raw_title_prefix(raw_title: str) -> str:
    if not raw_title:
        return ""
    s = raw_title.strip()
    s = re.sub(r"^\s*\[\d+\]\s*", "", s)
    norm = s.translate(_JP_DIGITS)
    # Remove '第十章２７' or '第10章 27' prefix
    cleaned = re.sub(r"^第[一二三四五六七八九十\d]+章\s*(?:第?\d+[話]?|幕間|閑話|プロローグ|後日談)?\s*", "", norm).strip()
    # Peel outer Japanese quotes if matched
    for lq, rq in (("『", "』"), ("「", "」")):
        if cleaned.startswith(lq) and cleaned.endswith(rq) and len(cleaned) > 2:
            cleaned = cleaned[1:-1].strip()
    return cleaned or s


def format_rezero_tr_title(arc_number: Optional[int], chapter_key: str, translated_core: str) -> str:
    core = (translated_core or "").strip().strip('"\'“”『』「」')
    roman = ROMAN_ARCS.get(arc_number or 0, str(arc_number)) if arc_number else ""
    prefix = f"Kısım {roman}, Bölüm {chapter_key}" if roman else f"Bölüm {chapter_key}"
    return f"{prefix} – “{core}”" if core else prefix


def _format_interlude_key(base_num: int, sub: int) -> str:
    return f"{base_num}.5" if sub == 0 else f"{base_num}.{5 + sub}"


def parse_syosetu_chapter_html(
    html: str,
    source_url: str,
    *,
    arc_number: Optional[int] = None,
    chapter_key: Optional[str] = None,
) -> SyosetuChapterData:
    soup = BeautifulSoup(html, "html.parser")
    title_el = (
        soup.select_one("h1.p-novel__title")
        or soup.select_one("p.novel_subtitle")
        or soup.select_one("h1")
    )
    title_jp = title_el.get_text(strip=True) if title_el else ""

    body = (
        soup.select_one("div.p-novel__body")
        or soup.select_one("div#novel_honbun")
        or soup.select_one("div.js-novel-text")
    )
    paragraphs: list[str] = []
    if body:
        for p in body.find_all("p"):
            txt = p.get_text("", strip=True)
            if txt:
                paragraphs.append(txt)

    if not chapter_key:
        ext_num = extract_syosetu_chapter_number(title_jp)
        if ext_num is not None:
            chapter_key = str(ext_num)
        else:
            m = re.search(r"/n2267be/(\d+)/?", source_url)
            chapter_key = m.group(1) if m else "1"

    if arc_number is None:
        inferred_arc = extract_arc_number(title_jp)
        arc_number = inferred_arc or None

    return SyosetuChapterData(
        source_url=source_url,
        title_jp=title_jp,
        paragraphs=paragraphs,
        arc_number=arc_number,
        chapter_key=str(chapter_key),
    )


def fetch_syosetu_chapter(
    url: str,
    timeout: float = 30.0,
    *,
    arc_number: Optional[int] = None,
    chapter_key: Optional[str] = None,
) -> SyosetuChapterData:
    safe_url = validate_syosetu_url(url)
    with httpx.Client(
        timeout=timeout,
        follow_redirects=False,
        headers={"User-Agent": USER_AGENT},
    ) as client:
        resp = client.get(safe_url)
        resp.raise_for_status()
        return parse_syosetu_chapter_html(
            resp.text, safe_url, arc_number=arc_number, chapter_key=chapter_key
        )


def _toc_cache_path() -> Path:
    return get_settings().data_dir / "syosetu_toc_cache.json"


def _load_toc_cache() -> dict:
    p = _toc_cache_path()
    if not p.exists():
        return {}
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _save_toc_cache(data: dict) -> None:
    p = _toc_cache_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    with _TOC_CACHE_LOCK:
        _write_toc_cache_atomic(p, data)


def _write_toc_cache_atomic(p: Path, data: dict) -> None:
    tmp_path: Optional[Path] = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=str(p.parent),
            prefix=f"{p.name}.",
            suffix=".tmp",
            delete=False,
        ) as fh:
            tmp_path = Path(fh.name)
            json.dump(data, fh, ensure_ascii=False)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_path, p)
    except Exception:
        if tmp_path is not None:
            try:
                tmp_path.unlink(missing_ok=True)
            except Exception:
                pass
        raise


def _update_toc_cache_arc(arc_key: str, entry: dict) -> None:
    p = _toc_cache_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    with _TOC_CACHE_LOCK:
        latest = _load_toc_cache()
        latest.setdefault("arcs", {})[arc_key] = entry
        _write_toc_cache_atomic(p, latest)


def _parse_eplist_page(html: str, current_arc: int) -> tuple[list[dict], int, bool]:
    soup = BeautifulSoup(html, "html.parser")
    ep = soup.select_one("div.p-eplist")
    if not ep:
        return [], current_arc, False

    items: list[dict] = []
    arc = current_arc
    for el in ep.children:
        if not getattr(el, "name", None):
            continue
        classes = el.get("class", [])
        if "p-eplist__chapter-title" in classes or el.select_one("div.p-eplist__chapter-title"):
            txt = el.get_text(strip=True)
            found_arc = extract_arc_number(txt)
            if found_arc:
                arc = found_arc
            continue
        if "p-eplist__sublist" in classes:
            a = el.select_one("a.p-eplist__subtitle")
            if not a:
                continue
            href = (a.get("href") or "").strip()
            title = a.get_text(strip=True)
            full_url = urljoin(SYOSETU_ROOT, href)
            m = re.search(r"/(\d+)/?$", href)
            idx = int(m.group(1)) if m else 0
            # Also infer arc from chapter title if page started mid-arc
            title_arc = extract_arc_number(title)
            effective_arc = title_arc or arc
            if title_arc:
                arc = title_arc
            date_el = el.select_one("div.p-eplist__update")
            update_date = date_el.get_text(strip=True) if date_el else ""
            items.append(
                {
                    "index": idx,
                    "arc_number": effective_arc,
                    "title_jp": title,
                    "url": full_url,
                    "update_date": update_date,
                }
            )
    has_next = bool(soup.select_one("a.c-pager__item--next"))
    return items, arc, has_next


def _assign_chapter_keys(raw_items: list[dict]) -> list[dict]:
    arc_last_main: dict[int, int] = {}
    arc_sub: dict[int, int] = {}
    arc_used: dict[int, set[str]] = {}
    out: list[dict] = []
    for ch in raw_items:
        a = ch["arc_number"]
        used = arc_used.setdefault(a, set())
        last_main = arc_last_main.get(a, 0)
        ext = extract_syosetu_chapter_number(ch["title_jp"])
        if ext is not None and ext > 0:
            key = str(ext)
            if key in used:
                sub = arc_sub.get(a, 0) + 1
                arc_sub[a] = sub
                key = f"{ext}.{sub}"
            else:
                arc_sub[a] = 0
            arc_last_main[a] = max(last_main, ext)
            used.add(key)
            is_interlude = False
        else:
            is_interlude = True
            if last_main == 0:
                sub = arc_sub.get(a, 0)
                key = "0" if sub == 0 else f"0.{sub}"
                while key in used:
                    sub += 1
                    key = f"0.{sub}"
                arc_sub[a] = sub + 1
            else:
                sub = arc_sub.get(a, 0)
                key = _format_interlude_key(last_main, sub)
                while key in used:
                    sub += 1
                    key = _format_interlude_key(last_main, sub)
                arc_sub[a] = sub + 1
            used.add(key)

        out.append({**ch, "chapter_key": key, "is_interlude": is_interlude})
    return out


def fetch_syosetu_arc_chapters(arc_number: int, *, force_refresh: bool = False, timeout: float = 30.0) -> list[dict]:
    """Fetch chapters for a specific Arc (fast tail-first for Arc 8-10, cached for 1 hour)."""
    cache = _load_toc_cache()
    arc_key = str(arc_number)
    cached_arc = cache.get("arcs", {}).get(arc_key)
    now = time.time()
    if (
        not force_refresh
        and cached_arc
        and isinstance(cached_arc.get("items"), list)
        and (now - float(cached_arc.get("fetched_at", 0))) < _TOC_TTL_SECONDS
    ):
        return cached_arc["items"]

    with httpx.Client(
        timeout=timeout,
        follow_redirects=False,
        headers={"User-Agent": USER_AGENT},
    ) as client:
        first_resp = client.get(f"{SYOSETU_BASE}/")
        first_resp.raise_for_status()
        first_soup = BeautifulSoup(first_resp.text, "html.parser")
        last_link = first_soup.select_one("a.c-pager__item--last")
        max_page = 1
        if last_link and last_link.get("href"):
            m_p = re.search(r"[?&]p=(\d+)", str(last_link["href"]))
            if m_p:
                max_page = int(m_p.group(1))

        collected: list[dict] = []
        if arc_number >= 8 and max_page > 1:
            # Tail-first scan: only fetches 1-3 pages (~1s) for recent arcs
            page_chunks: list[tuple[list[dict], int]] = []
            for p in range(max_page, 0, -1):
                url = f"{SYOSETU_BASE}/" if p == 1 else f"{SYOSETU_BASE}/?p={p}"
                if p == 1:
                    html = first_resp.text
                else:
                    resp = client.get(url)
                    resp.raise_for_status()
                    html = resp.text
                page_items, end_arc, _ = _parse_eplist_page(html, 0)
                page_chunks.append((page_items, end_arc))
                arcs_on_page = {it["arc_number"] for it in page_items if it["arc_number"] > 0}
                if arcs_on_page and min(arcs_on_page) < arc_number:
                    break
            # Replay pages in chronological order so page-leading interludes (arc_number == 0)
            # inherit the arc context carried over from the preceding page.
            cur_arc = 0
            for chunk, end_arc in reversed(page_chunks):
                for it in chunk:
                    if it["arc_number"] > 0:
                        cur_arc = it["arc_number"]
                    elif cur_arc > 0:
                        it = {**it, "arc_number": cur_arc}
                    collected.append(it)
                if end_arc > 0:
                    cur_arc = end_arc
        else:
            # Forward scan from page 1 until we pass target arc
            cur_arc = 0
            for p in range(1, max_page + 1):
                url = f"{SYOSETU_BASE}/" if p == 1 else f"{SYOSETU_BASE}/?p={p}"
                if p == 1:
                    html = first_resp.text
                else:
                    resp = client.get(url)
                    resp.raise_for_status()
                    html = resp.text
                page_items, cur_arc, has_next = _parse_eplist_page(html, cur_arc)
                collected.extend(page_items)
                if cur_arc > arc_number:
                    break
                if not has_next:
                    break

    # Deduplicate by Syosetu episode index and filter to requested arc
    seen_idx: set[int] = set()
    filtered: list[dict] = []
    for it in collected:
        if it["arc_number"] != arc_number:
            continue
        if it["index"] and it["index"] in seen_idx:
            continue
        seen_idx.add(it["index"])
        filtered.append(it)

    assigned = _assign_chapter_keys(filtered)
    if assigned:
        _update_toc_cache_arc(arc_key, {"fetched_at": now, "items": assigned})
    return assigned


def fetch_syosetu_toc(page: int = 1, timeout: float = 30.0) -> list[dict]:
    url = f"{SYOSETU_BASE}/?p={max(1, int(page))}"
    with httpx.Client(
        timeout=timeout,
        follow_redirects=False,
        headers={"User-Agent": USER_AGENT},
    ) as client:
        resp = client.get(url)
        resp.raise_for_status()
        items, _, _ = _parse_eplist_page(resp.text, 0)
    return [
        {"chapter_index": str(it["index"]), "title_jp": it["title_jp"], "url": it["url"]}
        for it in items
    ]
