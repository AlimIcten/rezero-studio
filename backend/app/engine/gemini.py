from __future__ import annotations

import re
import time
from typing import Any

import httpx

GEMINI_ENDPOINT = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"


class GeminiAPIError(RuntimeError):
    pass


def extract_text(data: dict[str, Any]) -> str:
    candidates = data.get("candidates") or []
    if not candidates:
        return ""
    content = candidates[0].get("content") or {}
    parts = content.get("parts") or []
    return "".join(str(p.get("text", "")) for p in parts if isinstance(p, dict)).strip()


def call_gemini(
    prompt: str,
    api_keys: list[str],
    models: list[str],
    *,
    system_instruction: str = "",
    temperature: float = 0.2,
    timeout: float = 90.0,
    thinking_mode: str = "low",
) -> str:
    if not api_keys:
        raise GeminiAPIError("Aktif Gemini API anahtarı bulunamadı. Ayarlardan bir anahtar ekleyin.")
    model_list = models or ["gemini-4-helium", "gemini-3.5-flash"]

    gen_cfg: dict[str, Any] = {"temperature": temperature}
    mode_norm = (thinking_mode or "low").strip().lower()
    if mode_norm == "minimal":
        gen_cfg["thinkingConfig"] = {"thinkingLevel": "MINIMAL"}
    elif mode_norm == "low":
        gen_cfg["thinkingConfig"] = {"thinkingLevel": "LOW"}

    payload: dict[str, Any] = {
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": gen_cfg,
    }
    if system_instruction:
        payload["systemInstruction"] = {"parts": [{"text": system_instruction}]}

    last_error = "Bilinmeyen hata"
    with httpx.Client(timeout=timeout) as client:
        for model in model_list:
            url = GEMINI_ENDPOINT.format(model=model)
            for key in api_keys:
                req_payload = payload
                for attempt in range(2):
                    try:
                        resp = client.post(url, headers={"x-goog-api-key": key}, json=req_payload)
                        if resp.status_code == 200:
                            text = extract_text(resp.json())
                            if text:
                                return text
                            last_error = f"{model}: boş yanıt"
                            break
                        if resp.status_code == 400 and "thinkingConfig" in req_payload.get("generationConfig", {}):
                            # Fallback seamlessly if a model doesn't support thinkingLevel
                            fallback_cfg = {
                                k: v for k, v in req_payload["generationConfig"].items() if k != "thinkingConfig"
                            }
                            req_payload = {**req_payload, "generationConfig": fallback_cfg}
                            continue
                        if resp.status_code in {429, 503}:
                            last_error = f"{model}: HTTP {resp.status_code} (kota/yoğunluk)"
                            time.sleep(0.5 * (attempt + 1))
                            continue
                        last_error = f"{model}: HTTP {resp.status_code}"
                        break
                    except Exception as exc:
                        msg = str(exc)
                        for k in api_keys:
                            if k:
                                msg = msg.replace(k, "***")
                        last_error = f"{model}: {msg}"
                        time.sleep(0.3)
    raise GeminiAPIError(f"Gemini isteği başarısız oldu: {last_error}")


def parse_numbered_response(text: str, expected_count: int) -> dict[int, str]:
    result: dict[int, str] = {}
    if not text:
        return result
    # Matches: [1] text, [1]: text, [1]. text, 1. text, 1) text, **1.** text
    pattern = re.compile(
        r"(?:^|\n)\s*(?:\*{1,2})?(?:\[(\d{1,4})\][.):\-]?|(\d{1,4})[.):\-])(?:\*{1,2})?\s*"
    )
    matches = list(pattern.finditer(text))
    for i, m in enumerate(matches):
        idx = int(m.group(1) or m.group(2))
        if 1 <= idx <= expected_count:
            start = m.end()
            end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
            val = text[start:end].strip()
            if val:
                result[idx] = val
    return result
