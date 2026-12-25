from __future__ import annotations

import asyncio
import json
import threading
from collections import defaultdict
from typing import Any

from app.db import SessionLocal
from app.engine.gemini import call_gemini, parse_numbered_response
from app.engine.qa import (
    clean_stray_small_tsu,
    ensure_dialogue_quotes,
    has_untranslated_cjk,
    normalize_turkish_punctuation,
)
from app.engine.syosetu import format_rezero_tr_title, is_dialogue_text, strip_raw_title_prefix
from app.engine.voices import build_voice_context
from app.models import Chapter, ChapterBlock, ModelConfig
from app.services.glossary_matcher import (
    find_glossary_matches,
    format_glossary_prompt_hint,
    get_cached_glossary_terms,
)

TRANSLATION_SYSTEM_PROMPT = (
    "Sen Re:Zero kara Hajimeru Isekai Seikatsu Web Novel için profesyonel bir Japonca-Türkçe edebi çevirmensin.\n"
    "TEMEL ÇEVİRİ KURALLARI:\n"
    "1. ANLAMA SADAKAT (UYDURMA YOK): Metinde olmayan kelime, açıklama, sıfat veya yorum EKLEME; var olan hiçbir ayrıntıyı da atlama. "
    "Asıl metinde ne yazıyorsa onu doğal, akıcı ve edebi Türkçeye aktar.\n"
    "2. ÖZNESİZ JAPONCA (PRO-DROP) KURALI: Japoncada özne açıkça yazılmamışsa (ör. '嘘は、ありません'), bağlam kesinleştirmiyorsa "
    "kafandan 'ben/sen/o' öznesi uydurma; Türkçede doğal öznesiz ('Yalan yok.') veya bağlamın kesin gösterdiği özneyle çevir.\n"
    "3. BAĞLAM VE KARAKTER ÜSLUBU: Verilen ÖNCEKİ BAĞLAM ve SONRAKİ BAĞLAM bölümlerini çevirme; yalnızca kimin konuştuğunu, "
    "kime hitap edildiğini ve karakterin üslubunu doğru yakalamak için referans al.\n"
    "4. SÖZLÜK VE DİL TEMİZLİĞİ: Sözlük karşılıklarına ve karakter konuşma tarzlarına sadık kal. "
    "Çıktıda HİÇBİR Japonca, Korece, Kiril veya başka yabancı alfabe karakteri bırakma.\n"
    "5. FORMAT: Konuşmaların başına karakter adı EKLEME; yalnızca konuşma tırnaklarını (“...”) koru. "
    "Çıktıyı tam olarak [1] ..., [2] ... numaralandırmasıyla, başka hiçbir açıklama eklemeden ver."
)


def translate_batch_with_gemini(
    paragraphs: list[str],
    glossary_hint: str,
    voice_hint: str,
    api_keys: list[str],
    models: list[str],
    *,
    strict_no_cjk: bool = False,
    prev_context_tr: list[str] | None = None,
    next_context_jp: list[str] | None = None,
    thinking_mode: str = "low",
) -> list[str]:
    numbered = "\n\n".join(f"[{i}] {p}" for i, p in enumerate(paragraphs, start=1))
    parts = []
    if glossary_hint:
        parts.append(f"SÖZLÜK (kesin karşılıklar):\n{glossary_hint}")
    if voice_hint:
        parts.append(f"KARAKTER KONUŞMA TARZLARI:\n{voice_hint}")
    if prev_context_tr:
        prev_block = "\n".join(f"- {ln}" for ln in prev_context_tr if ln.strip())
        if prev_block:
            parts.append(
                "ÖNCEKİ BAĞLAM (çevirme, yalnızca konu/özne/üslup sürekliliği için oku):\n"
                + prev_block
            )
    if next_context_jp:
        next_block = "\n".join(f"- {ln}" for ln in next_context_jp if ln.strip())
        if next_block:
            parts.append(
                "SONRAKİ BAĞLAM (çevirme, yalnızca yukarıdaki konuşmaları kimin söylediğini anlamak için oku):\n"
                + next_block
            )
    if strict_no_cjk:
        parts.append(
            "ÖNEMLİ DÜZELTME: Önceki yanıtta yabancı alfabe karakterleri (Japonca/Korece/Kiril veya 'っ') kaldı. "
            "HİÇBİR yabancı karakter bırakmadan, ekstra bir şey uydurmadan her paragrafı %100 doğal Türkçeye çevir! "
            "Eğer paragraf sadece '「――っ」' gibi bir nefes/ünlem ise '“——!”' gibi doğal Türkçe karşılık yaz."
        )
    parts.append(f"ÇEVRİLECEK PARAGRAFLAR:\n{numbered}")
    prompt = "\n\n".join(parts)

    raw = call_gemini(
        prompt,
        api_keys=api_keys,
        models=models,
        system_instruction=TRANSLATION_SYSTEM_PROMPT,
        temperature=0.15 if strict_no_cjk else 0.2,
        thinking_mode=thinking_mode,
    )
    parsed = parse_numbered_response(raw, len(paragraphs))
    results: list[str] = []
    for i, orig in enumerate(paragraphs, start=1):
        tr = parsed.get(i, "")
        if not tr and len(paragraphs) == 1 and raw.strip():
            tr = raw.strip()
        cleaned = normalize_turkish_punctuation(tr) if tr else ""
        cleaned = clean_stray_small_tsu(cleaned)
        results.append(cleaned)
    return results


def translate_title_with_gemini(
    title_jp: str,
    api_keys: list[str],
    models: list[str],
    *,
    arc_number: int | None = None,
    chapter_key: str = "",
) -> str:
    if not (title_jp or "").strip():
        return ""
    core_jp = strip_raw_title_prefix(title_jp)
    prompt = (
        f"Aşağıdaki Re:Zero Japonca bölüm adını doğal ve kısa Türkçeye çevir. "
        f"Sadece çevrilmiş bölüm adını yaz (Bölüm numarası ekleme, hiçbir Japonca/yabancı karakter bırakma):\n{core_jp}"
    )
    raw = call_gemini(prompt, api_keys=api_keys, models=models, temperature=0.1)
    tr_core = clean_stray_small_tsu(normalize_turkish_punctuation(raw.splitlines()[0].strip())) if raw else ""
    if not tr_core or has_untranslated_cjk(tr_core):
        raw2 = call_gemini(
            f"ÖNEMLİ: Yalnızca doğal Türkçe harflerle çevir, Japonca karakter bırakma:\n{core_jp}",
            api_keys=api_keys,
            models=models,
            temperature=0.1,
        )
        tr_core = clean_stray_small_tsu(normalize_turkish_punctuation(raw2.splitlines()[0].strip())) if raw2 else ""
    if not tr_core or has_untranslated_cjk(tr_core):
        return ""
    if chapter_key:
        return format_rezero_tr_title(arc_number, chapter_key, tr_core)
    return tr_core


def _build_char_limited_batches(blocks: list[ChapterBlock], max_items: int = 8, max_chars: int = 2600) -> list[list[ChapterBlock]]:
    batches: list[list[ChapterBlock]] = []
    current: list[ChapterBlock] = []
    cur_chars = 0
    for b in blocks:
        sz = len(b.source_jp or "")
        if current and (len(current) >= max_items or cur_chars + sz > max_chars):
            batches.append(current)
            current = []
            cur_chars = 0
        current.append(b)
        cur_chars += sz
    if current:
        batches.append(current)
    return batches


class TranslationJobManager:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._cancel_events: dict[int, threading.Event] = {}
        self._running: set[int] = set()
        self._last_error: dict[int, str] = {}
        self._recent_logs: dict[int, list[str]] = defaultdict(list)
        self._subscribers: dict[int, list[tuple[asyncio.AbstractEventLoop, asyncio.Queue]]] = defaultdict(list)

    def is_running(self, chapter_id: int) -> bool:
        with self._lock:
            return chapter_id in self._running

    def get_last_error(self, chapter_id: int) -> str:
        with self._lock:
            return self._last_error.get(chapter_id, "")

    def get_recent_logs(self, chapter_id: int) -> list[str]:
        with self._lock:
            return list(self._recent_logs.get(chapter_id, []))

    def cancel(self, chapter_id: int) -> bool:
        with self._lock:
            ev = self._cancel_events.get(chapter_id)
            if ev:
                ev.set()
                return True
            return False

    def subscribe(self, chapter_id: int, loop: asyncio.AbstractEventLoop) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue(maxsize=200)
        with self._lock:
            self._subscribers[chapter_id].append((loop, q))
        return q

    def unsubscribe(self, chapter_id: int, q: asyncio.Queue) -> None:
        with self._lock:
            self._subscribers[chapter_id] = [
                (lp, queue) for (lp, queue) in self._subscribers[chapter_id] if queue is not q
            ]

    def _emit(self, chapter_id: int, event_type: str, data: dict[str, Any]) -> None:
        payload = {"event": event_type, "data": data}
        with self._lock:
            if event_type == "log" and data.get("message"):
                logs = self._recent_logs[chapter_id]
                logs.append(str(data["message"]))
                if len(logs) > 60:
                    del logs[:-60]
            elif event_type == "job_error" and data.get("message"):
                self._last_error[chapter_id] = str(data["message"])
            subs = list(self._subscribers.get(chapter_id, []))
        for loop, q in subs:
            try:
                loop.call_soon_threadsafe(q.put_nowait, payload)
            except Exception:
                pass

    def run_chapter_translation(
        self,
        chapter_id: int,
        api_keys: list[str],
        *,
        batch_size: int | None = None,
    ) -> dict[str, Any]:
        cancel_event = threading.Event()
        with self._lock:
            if chapter_id in self._running:
                return {"status": "already_running"}
            self._running.add(chapter_id)
            self._cancel_events[chapter_id] = cancel_event
            self._last_error.pop(chapter_id, None)
            self._recent_logs[chapter_id] = []

        try:
            return self._execute(chapter_id, api_keys, cancel_event, batch_size=batch_size)
        finally:
            with self._lock:
                self._running.discard(chapter_id)
                self._cancel_events.pop(chapter_id, None)

    def start_background(self, chapter_id: int, api_keys: list[str], *, batch_size: int | None = None) -> bool:
        cancel_event = threading.Event()
        with self._lock:
            if chapter_id in self._running:
                return False
            self._running.add(chapter_id)
            self._cancel_events[chapter_id] = cancel_event
            self._last_error.pop(chapter_id, None)
            self._recent_logs[chapter_id] = []

        def _runner():
            try:
                self._execute(chapter_id, api_keys, cancel_event, batch_size=batch_size)
            finally:
                with self._lock:
                    self._running.discard(chapter_id)
                    self._cancel_events.pop(chapter_id, None)

        t = threading.Thread(target=_runner, daemon=True)
        t.start()
        return True

    def _execute(
        self,
        chapter_id: int,
        api_keys: list[str],
        cancel_event: threading.Event,
        *,
        batch_size: int | None = None,
    ) -> dict[str, Any]:
        with SessionLocal() as db:
            from app.routers.api_keys import get_translation_settings_dict

            tr_cfg = get_translation_settings_dict(db)
            eff_batch_size = batch_size if batch_size is not None else int(tr_cfg["batch_size"])
            eff_batch_chars = int(tr_cfg["batch_chars"])
            eff_thinking = str(tr_cfg["thinking_mode"])

            chapter = db.get(Chapter, chapter_id)
            if not chapter:
                return {"status": "not_found"}

            models = [
                m.model_name
                for m in db.query(ModelConfig)
                .filter(ModelConfig.is_enabled.is_(True))
                .order_by(ModelConfig.priority.asc())
                .all()
            ] or ["gemini-3.5-flash-lite", "gemini-3.1-flash-lite", "gemini-3.8-flash", "gemini-3.7-flash"]

            terms = get_cached_glossary_terms(db)
            blocks = (
                db.query(ChapterBlock)
                .filter(ChapterBlock.chapter_id == chapter_id)
                .order_by(ChapterBlock.position.asc())
                .all()
            )
            para_blocks = [b for b in blocks if b.block_type == "paragraph"]
            pending = [b for b in para_blocks if not (b.translated_tr or "").strip()]
            done_count = len(para_blocks) - len(pending)

            chapter.total_paragraphs = len(para_blocks)
            chapter.translation_progress = done_count
            chapter.status = "translating"
            db.commit()

            self._emit(
                chapter_id,
                "status",
                {"status": "translating", "total": len(para_blocks), "done": done_count, "message": "Çeviri başlatıldı."},
            )
            self._emit(
                chapter_id,
                "log",
                {
                    "message": (
                        f"Modeller: {', '.join(models)} · Grup: {eff_batch_chars} krk / {eff_batch_size} prg · Thinking: {eff_thinking}"
                    )
                },
            )

            try:
                if chapter.source_title_jp and not chapter.title_tr:
                    try:
                        chapter.title_tr = translate_title_with_gemini(
                            chapter.source_title_jp,
                            api_keys,
                            models,
                            arc_number=chapter.arc_number,
                            chapter_key=chapter.chapter_key,
                        )
                    except TypeError:
                        # Compatibility with 3-arg monkeypatched test stubs
                        chapter.title_tr = translate_title_with_gemini(
                            chapter.source_title_jp, api_keys, models
                        )
                    db.commit()
                    self._emit(chapter_id, "log", {"message": f"Başlık çevrildi: {chapter.title_tr}"})

                para_index_by_id = {b.id: idx for idx, b in enumerate(para_blocks)}
                batches = _build_char_limited_batches(
                    pending, max_items=eff_batch_size, max_chars=eff_batch_chars
                )
                for batch_idx, batch in enumerate(batches, start=1):
                    if cancel_event.is_set():
                        try:
                            fresh_ch = db.get(Chapter, chapter_id)
                            if fresh_ch is not None:
                                fresh_ch.status = "draft"
                                db.commit()
                        except Exception:
                            db.rollback()
                        self._emit(
                            chapter_id,
                            "cancelled",
                            {"status": "draft", "done": done_count, "total": len(para_blocks)},
                        )
                        return {"status": "cancelled", "done": done_count, "total": len(para_blocks)}

                    first_idx = para_index_by_id.get(batch[0].id, 0)
                    last_idx = para_index_by_id.get(batch[-1].id, first_idx)
                    prev_context_tr = [
                        b.translated_tr.strip()
                        for b in para_blocks[max(0, first_idx - 3) : first_idx]
                        if (b.translated_tr or "").strip()
                    ]
                    next_context_jp = [
                        b.source_jp.strip()
                        for b in para_blocks[last_idx + 1 : min(len(para_blocks), last_idx + 3)]
                        if (b.source_jp or "").strip()
                    ]

                    batch_jp = [b.source_jp for b in batch]
                    batch_matches_per_block = [find_glossary_matches(jp, terms, presorted=True) for jp in batch_jp]
                    flat_matches = [m for sub in batch_matches_per_block for m in sub]
                    glossary_hint = format_glossary_prompt_hint(flat_matches)
                    # Include lookahead JP in voice detection so characters revealed right after a quote get their voice guide
                    voice_hint = build_voice_context("\n".join(batch_jp + next_context_jp))

                    self._emit(
                        chapter_id,
                        "log",
                        {
                            "message": (
                                f"Grup {batch_idx}/{len(batches)} ({len(batch)} paragraf) çevriliyor... "
                                f"[Tamamlanan: {done_count}/{len(para_blocks)}]"
                            )
                        },
                    )
                    try:
                        translated_list = translate_batch_with_gemini(
                            batch_jp,
                            glossary_hint,
                            voice_hint,
                            api_keys,
                            models,
                            prev_context_tr=prev_context_tr,
                            next_context_jp=next_context_jp,
                            thinking_mode=eff_thinking,
                        )
                    except TypeError:
                        try:
                            translated_list = translate_batch_with_gemini(
                                batch_jp,
                                glossary_hint,
                                voice_hint,
                                api_keys,
                                models,
                                prev_context_tr=prev_context_tr,
                                next_context_jp=next_context_jp,
                            )
                        except TypeError:
                            translated_list = translate_batch_with_gemini(
                                batch_jp, glossary_hint, voice_hint, api_keys, models
                            )
                    if not any((t or "").strip() for t in translated_list):
                        try:
                            translated_list = translate_batch_with_gemini(
                                batch_jp,
                                glossary_hint,
                                voice_hint,
                                api_keys,
                                models,
                                prev_context_tr=prev_context_tr,
                                next_context_jp=next_context_jp,
                            )
                        except TypeError:
                            translated_list = translate_batch_with_gemini(
                                batch_jp, glossary_hint, voice_hint, api_keys, models
                            )
                    if not any((t or "").strip() for t in translated_list):
                        raise RuntimeError(
                            f"Grup {batch_idx}/{len(batches)} için Gemini çıktısı ayrıştırılamadı."
                        )

                    # Pre-clean stray small-tsu ('っ') so we don't waste an API retry on it
                    translated_list = [
                        clean_stray_small_tsu(normalize_turkish_punctuation(t or ""))
                        for t in translated_list
                    ]

                    # QA retry pass for any paragraph that still contains untranslated foreign script
                    bad_indices = [
                        idx
                        for idx, txt in enumerate(translated_list)
                        if not txt or has_untranslated_cjk(txt)
                    ]
                    if bad_indices and not cancel_event.is_set():
                        self._emit(
                            chapter_id,
                            "log",
                            {"message": f"↻ Grup {batch_idx}: {len(bad_indices)} paragrafta yabancı karakter/eksik tespit edildi, yeniden çevriliyor..."},
                        )
                        retry_jp = [batch_jp[idx] for idx in bad_indices]
                        try:
                            retry_out = translate_batch_with_gemini(
                                retry_jp,
                                glossary_hint,
                                voice_hint,
                                api_keys,
                                models,
                                strict_no_cjk=True,
                                prev_context_tr=prev_context_tr,
                                next_context_jp=next_context_jp,
                            )
                        except TypeError:
                            retry_out = translate_batch_with_gemini(
                                retry_jp, glossary_hint, voice_hint, api_keys, models
                            )
                        for pos_i, new_tr in zip(bad_indices, retry_out):
                            fixed = clean_stray_small_tsu(normalize_turkish_punctuation(new_tr or ""))
                            if fixed and not has_untranslated_cjk(fixed):
                                translated_list[pos_i] = fixed

                    if cancel_event.is_set():
                        try:
                            fresh_ch = db.get(Chapter, chapter_id)
                            if fresh_ch is not None:
                                fresh_ch.status = "draft"
                                db.commit()
                        except Exception:
                            db.rollback()
                        self._emit(
                            chapter_id,
                            "cancelled",
                            {"status": "draft", "done": done_count, "total": len(para_blocks)},
                        )
                        return {"status": "cancelled", "done": done_count, "total": len(para_blocks)}

                    batch_saved = 0
                    for blk, tr_text, matches in zip(batch, translated_list, batch_matches_per_block):
                        cleaned = clean_stray_small_tsu(normalize_turkish_punctuation(tr_text or ""))
                        cleaned = ensure_dialogue_quotes(blk.source_jp, cleaned)
                        # Never accept untranslated Japanese into final translated_tr
                        if cleaned and not has_untranslated_cjk(cleaned):
                            blk.translated_tr = cleaned
                            blk.is_dialogue = is_dialogue_text(blk.source_jp, cleaned)
                            blk.glossary_matches_json = json.dumps(matches, ensure_ascii=False)
                            done_count += 1
                            batch_saved += 1

                    chapter.translation_progress = done_count
                    db.commit()
                    self._emit(
                        chapter_id,
                        "progress",
                        {"done": done_count, "total": len(para_blocks)},
                    )
                    self._emit(
                        chapter_id,
                        "log",
                        {"message": f"✓ Grup {batch_idx}/{len(batches)} kaydedildi (+{batch_saved}, toplam {done_count}/{len(para_blocks)})"},
                    )

                remaining_empty = sum(1 for b in para_blocks if not (b.translated_tr or "").strip())
                final_status = "translated" if remaining_empty == 0 else "draft"
                chapter.status = final_status
                chapter.translation_progress = done_count
                db.commit()
                self._emit(
                    chapter_id,
                    "completed",
                    {
                        "status": final_status,
                        "done": done_count,
                        "total": len(para_blocks),
                        "incomplete": remaining_empty,
                    },
                )
                return {
                    "status": final_status,
                    "done": done_count,
                    "total": len(para_blocks),
                    "incomplete": remaining_empty,
                }
            except Exception as exc:
                try:
                    db.rollback()
                except Exception:
                    pass
                try:
                    fresh_ch = db.get(Chapter, chapter_id)
                    if fresh_ch is not None:
                        fresh_ch.status = "draft"
                        db.commit()
                except Exception:
                    try:
                        db.rollback()
                    except Exception:
                        pass
                self._emit(chapter_id, "job_error", {"message": str(exc)})
                return {"status": "error", "error": str(exc)}


job_manager = TranslationJobManager()
