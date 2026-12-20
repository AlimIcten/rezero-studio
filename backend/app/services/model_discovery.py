from __future__ import annotations

import concurrent.futures
import re
from typing import Any

import httpx

MODELS_LIST_URL = "https://generativelanguage.googleapis.com/v1beta/models"
GENERATE_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"

_EXCLUDED_SUBSTRINGS = (
    "tts",
    "image",
    "nano-banana",
    "transcribe",
    "robotics",
    "computer-use",
    "embedding",
    "aqa",
    "customtools",
    "live",
    "audio",
    "veo",
    "imagen",
    "omni",
    "-latest",
    "-exp",
)

# Tier weights inside the same generation (higher = smarter / preferred for literary translation)
_TIER_WEIGHTS = [
    ("ultra", 90),
    ("pro", 85),
    ("neon", 84),
    ("argon", 82),
    ("carbon", 80),
    ("hydrogen", 74),
    ("helium", 72),
    ("flash-lite", 50),
    ("lite", 50),
    ("flash", 68),
]


def is_translation_candidate_model(model_name: str) -> bool:
    name = (model_name or "").strip().lower()
    if not name.startswith("gemini-"):
        return False
    if any(bad in name for bad in _EXCLUDED_SUBSTRINGS):
        return False
    # Skip unversioned bare element aliases like 'gemini-helium' when 'gemini-4-helium' exists
    if not re.search(r"gemini-\d", name):
        return False
    return True


def score_gemini_model(model_name: str) -> tuple[float, int, int, str]:
    """Return sortable tuple (major.minor version, tier_weight, stability, name) — higher is newer & smarter."""
    name = (model_name or "").strip().lower()
    m = re.search(r"gemini-(\d+)(?:\.(\d+))?", name)
    major = int(m.group(1)) if m else 0
    minor = int(m.group(2)) if (m and m.group(2) is not None) else 0
    version_score = major * 100 + minor * 10

    tier_weight = 60
    for token, weight in _TIER_WEIGHTS:
        if token in name:
            tier_weight = weight
            break

    stability = 0 if "preview" in name else 1
    return (version_score, tier_weight, stability, name)


def list_candidate_models_from_api(api_key: str, timeout: float = 20.0) -> list[dict[str, str]]:
    resp = httpx.get(
        MODELS_LIST_URL,
        headers={"x-goog-api-key": api_key},
        params={"pageSize": 200},
        timeout=timeout,
    )
    resp.raise_for_status()
    raw_models = resp.json().get("models", [])
    candidates: list[dict[str, str]] = []
    seen: set[str] = set()
    for item in raw_models:
        methods = item.get("supportedGenerationMethods") or []
        if "generateContent" not in methods:
            continue
        name = str(item.get("name", "")).replace("models/", "").strip()
        if not name or name in seen or not is_translation_candidate_model(name):
            continue
        seen.add(name)
        candidates.append({"model_name": name, "display_name": str(item.get("displayName", name))})

    candidates.sort(key=lambda x: score_gemini_model(x["model_name"]), reverse=True)
    return candidates


def _probe_single_model(api_key: str, model_name: str, timeout: float = 20.0) -> tuple[str, int]:
    """Probe model accessibility.
    Returns HTTP status code, or -1 on ReadTimeout (which indicates the model accepted
    the request and started thinking rather than rejecting with 429/404/403).
    """
    payload = {
        "contents": [{"role": "user", "parts": [{"text": "ok"}]}],
        "generationConfig": {"maxOutputTokens": 4},
    }
    try:
        resp = httpx.post(
            GENERATE_URL.format(model=model_name),
            headers={"x-goog-api-key": api_key},
            json=payload,
            timeout=timeout,
        )
        return model_name, resp.status_code
    except httpx.ReadTimeout:
        return model_name, -1
    except Exception:
        return model_name, 0


def discover_active_free_tier_models(
    api_key: str,
    *,
    top_n: int = 8,
    max_probe: int = 18,
) -> dict[str, Any]:
    """Fetch all current Gemini models from API, rank newest/smartest first,
    live-probe Free Tier availability, and return top_n accessible models in rank order.

    Models returning 200 (ready), 503 (temporarily busy on Free Tier), or -1 (slow thinking
    response without 429/404 rejection) are kept in their intelligence/version rank order.
    Models rejected with 429 (quota/paid-only), 404, or 403 are excluded.
    """
    candidates = list_candidate_models_from_api(api_key)
    to_probe = candidates[:max_probe]

    statuses: dict[str, int] = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as ex:
        for name, code in ex.map(lambda c: _probe_single_model(api_key, c["model_name"]), to_probe):
            statuses[name] = code

    selected: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []

    for c in to_probe:
        name = c["model_name"]
        code = statuses.get(name, 0)
        entry = {"model_name": name, "display_name": c["display_name"], "status_code": code}
        if code in {200, 503, -1}:
            selected.append(entry)
        else:
            skipped.append(entry)

    return {
        "selected": selected[:top_n],
        "probed_count": len(to_probe),
        "total_candidates": len(candidates),
        "skipped": skipped,
    }
