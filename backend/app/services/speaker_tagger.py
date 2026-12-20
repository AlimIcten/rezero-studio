from __future__ import annotations

import json
import math
import re
from typing import Any

from sqlalchemy.orm import Session

from app.engine.gemini import call_gemini
from app.models import ChapterBlock, ModelConfig

SPEAKER_SYSTEM_PROMPT = (
    "Sen Re:Zero Web Novel editör asistanısın. Görevin, verilen bölüm bağlamına bakarak "
    "yalnızca [DİYALOG block_id=...] olarak işaretlenmiş paragraflarda kimin konuştuğunu belirlemektir.\n"
    "KESİN KURALLAR:\n"
    "1. KISA İSİM KURALI: Karakterleri her zaman yalnızca kısa/ilk adlarıyla yaz; soyadı EKLEME! "
    "(Örnek: 'Crusch Karsten' yerine 'Crusch', 'Subaru Natsuki' yerine 'Subaru', 'Russell Fellow' yerine 'Russell', "
    "'Beatrice', 'Emilia', 'Roswaal', 'Otto', 'Dandon'). Yalnızca unvan veya kod adıyla anılan karakterlerde kısa unvanı/kod adını yaz "
    "('Vikont Moro', 'Beyaz Koç', 'Kara Köpek', 'Tüccar').\n"
    "2. Bir karakterin gerçek adı, lakabı veya kod adı metinde söylendiği ANDAN İTİBAREN (o satır dahil!) "
    "artık ASLA '???' yazma; doğrudan o kısa adı/kod adını yaz!\n"
    "3. '???' YALNIZCA konuşmacının ne gerçek adı ne de kod adı/lakabı o ana kadar metinde hiç geçmediyse kullanılır.\n"
    "4. Kendi gerekçende karakterin adını veya kod adını biliyorsan, speaker alanına da o kısa adı yaz, '???' yazma.\n"
    "5. Yalnızca geçerli bir JSON dizisi döndür: "
    '[{"block_id": 12, "speaker": "Subaru", "confidence": 0.92, "reason": "kısa Türkçe gerekçe"}]'
)


def parse_speaker_suggestions(raw_text: str) -> list[dict[str, Any]]:
    """Parse JSON list from Gemini output, recovering valid objects even if output is truncated."""
    text = (raw_text or "").strip()
    if not text:
        return []
    text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.IGNORECASE)
    text = re.sub(r"\s*```$", "", text)

    try:
        data = json.loads(text)
        if isinstance(data, list):
            return _normalize_items(data)
    except Exception:
        pass

    recovered: list[dict[str, Any]] = []
    for m in re.finditer(r"\{[^{}]+\}", text):
        try:
            obj = json.loads(m.group(0))
            if isinstance(obj, dict):
                recovered.append(obj)
        except Exception:
            continue
    return _normalize_items(recovered)


def _normalize_items(items: list[Any]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        raw_bid = item.get("block_id")
        if isinstance(raw_bid, bool) or raw_bid is None:
            continue
        try:
            block_id = int(raw_bid)
        except (TypeError, ValueError):
            continue
        speaker = str(item.get("speaker", "")).strip()
        if not speaker:
            continue
        try:
            confidence = float(item.get("confidence", 0.5))
            if not math.isfinite(confidence):
                confidence = 0.5
        except (TypeError, ValueError):
            confidence = 0.5
        confidence = max(0.0, min(1.0, confidence))
        reason = str(item.get("reason", "")).strip()[:240]
        out.append(
            {
                "block_id": block_id,
                "speaker": speaker[:80],
                "confidence": round(confidence, 2),
                "reason": reason,
            }
        )
    return out


def suggest_speakers_for_chapter(
    db: Session,
    chapter_id: int,
    api_keys: list[str],
    *,
    window_size: int | None = None,
) -> dict[str, int]:
    from app.routers.api_keys import get_translation_settings_dict

    tr_cfg = get_translation_settings_dict(db)
    eff_window = window_size if window_size is not None else int(tr_cfg["speaker_window_size"])
    eff_thinking = str(tr_cfg["thinking_mode"])
    blocks = (
        db.query(ChapterBlock)
        .filter(ChapterBlock.chapter_id == chapter_id)
        .order_by(ChapterBlock.position.asc(), ChapterBlock.id.asc())
        .all()
    )
    models = [
        m.model_name
        for m in db.query(ModelConfig)
        .filter(ModelConfig.is_enabled.is_(True))
        .order_by(ModelConfig.priority.asc())
        .all()
    ] or ["gemini-3.5-flash-lite", "gemini-3.1-flash-lite", "gemini-3.8-flash", "gemini-3.7-flash"]

    block_by_id = {b.id: b for b in blocks}
    suggested_count = 0

    # Stateful running cast across windows so revealed names/codenames persist throughout the chapter
    known_speakers: list[str] = []
    resolved_by_block: dict[int, str] = {}
    for b in blocks:
        if b.speaker_status == "approved" and b.speaker_name:
            resolved_by_block[b.id] = b.speaker_name
            if b.speaker_name != "???" and b.speaker_name not in known_speakers:
                known_speakers.append(b.speaker_name)

    for start in range(0, len(blocks), eff_window):
        chunk = blocks[start : start + eff_window]
        dialogue_targets = [
            b
            for b in chunk
            if b.block_type == "paragraph"
            and b.is_dialogue
            and (b.translated_tr or "").strip()
            and b.speaker_status not in {"approved", "rejected"}
        ]
        if not dialogue_targets:
            continue

        # Carry 8 blocks of preceding context with already-resolved speaker labels
        ctx_start = max(0, start - 8)
        context_chunk = blocks[ctx_start : start + eff_window]
        target_ids = {b.id for b in dialogue_targets}

        lines: list[str] = []
        for b in context_chunk:
            if b.block_type == "scene_break":
                lines.append("--- SAHNE GEÇİŞİ ---")
                continue
            if b.block_type != "paragraph":
                continue
            txt = (b.translated_tr or b.source_jp or "").strip()
            if not txt:
                continue
            if b.id in target_ids:
                lines.append(f"[DİYALOG block_id={b.id}] {txt}")
            elif b.id in resolved_by_block:
                lines.append(f"[KONUŞAN: {resolved_by_block[b.id]}] {txt}")
            else:
                lines.append(f"[ANLATIM] {txt}")

        cast_note = ""
        if known_speakers:
            cast_note = (
                "BÖLÜMDE ŞİMDİYE KADAR TESPİT EDİLEN KARAKTERLER / KOD ADLARI "
                "(adı öğrenilen karakter için artık '???' kullanma): "
                + ", ".join(known_speakers[-20:])
                + "\n\n"
            )

        prompt = (
            cast_note
            + "Aşağıdaki Re:Zero bölüm kesitinde yalnızca [DİYALOG block_id=...] satırları için konuşmacı önerisi üret:\n\n"
            + "\n".join(lines)
        )
        raw = call_gemini(
            prompt,
            api_keys=api_keys,
            models=models,
            system_instruction=SPEAKER_SYSTEM_PROMPT,
            temperature=0.1,
            thinking_mode=eff_thinking,
        )
        suggestions = parse_speaker_suggestions(raw)
        for s in suggestions:
            blk = block_by_id.get(s["block_id"])
            if not blk or blk.id not in target_ids:
                continue
            blk.speaker_suggestion_json = json.dumps(
                {
                    "speaker": s["speaker"],
                    "confidence": s["confidence"],
                    "reason": s["reason"],
                },
                ensure_ascii=False,
            )
            # Never auto-apply speaker_name; keep pending for per-dialogue human approval
            blk.speaker_status = "pending"
            resolved_by_block[blk.id] = s["speaker"]
            if s["speaker"] != "???" and s["speaker"] not in known_speakers:
                known_speakers.append(s["speaker"])
            suggested_count += 1

        # Commit per window so progress is preserved across long chapters
        db.commit()

    return {"suggested_count": suggested_count}
