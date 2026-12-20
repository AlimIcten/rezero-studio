from __future__ import annotations

import re

# Detects untranslated Japanese (Hiragana/Katakana/Kanji/Halfwidth Katakana/iteration marks),
# Korean Hangul, Cyrillic, Hebrew, Arabic, and Thai leaks in Turkish translations.
FOREIGN_SCRIPT_RE = re.compile(
    r"[\u3005-\u3007\u3040-\u30ff\u3400-\u9fff\uf900-\ufaff\uff65-\uff9f"
    r"\uac00-\ud7af\u1100-\u11ff\u3130-\u318f\ua960-\ua97f\ud7b0-\ud7ff"
    r"\u0400-\u04ff\u0590-\u05ff\u0600-\u06ff\u0e00-\u0e7f]"
)
SMALL_TSU_RE = re.compile(r"[っッｯ]+")

_FULLWIDTH_MAP = str.maketrans(
    "０１２３４５６７８９ＡＢＣＤＥＦＧＨＩＪＫＬＭＮＯＰＱＲＳＴＵＶＷＸＹＺ"
    "ａｂｃｄｅｆｇｈｉｊｋｌｍｎｏｐｑｒｓｔｕｖｗｘｙｚ"
    "（）：；，．！？～〜",
    "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    "abcdefghijklmnopqrstuvwxyz"
    "():;,.!?~~",
)


def normalize_turkish_punctuation(text: str) -> str:
    if not text:
        return ""
    s = text.strip()
    s = s.translate(_FULLWIDTH_MAP)
    s = s.replace("「", "“").replace("」", "”")
    s = s.replace("『", "“").replace("』", "”")
    s = s.replace("«", "“").replace("»", "”")
    s = s.replace("。", ".").replace("、", ",")
    s = s.replace("\u3000", " ")
    s = re.sub(r"…{2,}", "…", s)
    s = re.sub(r"――+", "——", s)
    s = re.sub(r"[ \t]{2,}", " ", s)
    if s.startswith('"') and s.endswith('"') and s.count('"') == 2:
        s = f"“{s[1:-1]}”"
    return s


def has_untranslated_cjk(text: str) -> bool:
    return bool(FOREIGN_SCRIPT_RE.search(text or ""))


def clean_stray_small_tsu(text: str) -> str:
    """If the ONLY remaining foreign characters are stray 'っ'/'ッ', strip them cleanly."""
    if not text or not SMALL_TSU_RE.search(text):
        return text
    candidate = SMALL_TSU_RE.sub("", text)
    if not has_untranslated_cjk(candidate):
        return normalize_turkish_punctuation(candidate)
    return text


def ensure_dialogue_quotes(source_jp: str, translated_tr: str) -> str:
    """If the Japanese source is a full dialogue line, ensure the Turkish output stays wrapped in “...”."""
    from app.engine.syosetu import is_dialogue_text

    tr = (translated_tr or "").strip()
    if not tr:
        return tr
    if not is_dialogue_text(source_jp):
        return tr

    # Already wrapped in typographic quotes (including dual dialogue “...” / “...”)
    if tr.startswith("“") and tr.endswith("”"):
        return tr
    if tr.startswith('"') and tr.endswith('"'):
        return f"“{tr[1:-1].strip()}”"
    if tr.startswith("“") and not tr.endswith("”"):
        return f"{tr}”"
    if not tr.startswith("“") and tr.endswith("”"):
        return f"“{tr}"
    return f"“{tr}”"
