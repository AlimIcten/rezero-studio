from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

from app.config import get_settings


@lru_cache(maxsize=2)
def _load_voice_profiles(seeds_dir_str: str) -> list[tuple[str, list[str], str]]:
    path = Path(seeds_dir_str) / "character_voices.json"
    if not path.exists():
        return []
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return []
    entries = raw.get("characters", raw) if isinstance(raw, dict) else []
    profiles: list[tuple[str, list[str], str]] = []
    if isinstance(entries, dict):
        for name, info in entries.items():
            if not isinstance(info, dict):
                continue
            triggers = [str(t) for t in info.get("triggers", [name]) if t]
            guide = str(info.get("guide") or info.get("voice") or info.get("note") or "").strip()
            if triggers and guide:
                profiles.append((str(name), triggers, guide))
    elif isinstance(entries, list):
        for item in entries:
            if not isinstance(item, dict):
                continue
            name = str(item.get("name", "")).strip()
            triggers = [str(t) for t in item.get("triggers", []) if t]
            guide = str(item.get("guide") or item.get("voice") or item.get("note") or "").strip()
            if name and triggers and guide:
                profiles.append((name, triggers, guide))
    return profiles


def build_voice_context(jp_text: str, max_characters: int = 8) -> str:
    profiles = _load_voice_profiles(str(get_settings().seeds_dir))
    lines: list[str] = []
    for name, triggers, guide in profiles:
        if any(tr in jp_text for tr in triggers):
            lines.append(f"- {name}: {guide}")
            if len(lines) >= max_characters:
                break
    return "\n".join(lines)
