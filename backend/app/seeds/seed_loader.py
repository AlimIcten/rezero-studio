from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Optional

from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import GlossaryTerm, ModelConfig
from app.services.glossary_matcher import invalidate_glossary_cache

JP_CHAR_RE = re.compile(r"[\u3040-\u30ff\u3400-\u9fff]")

DEFAULT_MODELS = [
    ("gemini-4-hydrogen", 1, 10),
    ("gemini-4-helium", 2, 10),
    ("gemini-3.8-flash", 3, 10),
    ("gemini-3.7-flash", 4, 10),
    ("gemini-3.6-flash", 5, 10),
    ("gemini-3.5-flash", 6, 10),
    ("gemini-3.5-flash-lite", 7, 15),
    ("gemini-3.1-flash-lite", 8, 15),
]


def seed_initial_data(db: Session, seeds_dir: Optional[Path] = None) -> dict[str, int]:
    target_dir = seeds_dir or get_settings().seeds_dir
    glossary_path = target_dir / "glossary.json"

    glossary_inserted = 0
    if glossary_path.exists():
        raw = json.loads(glossary_path.read_text(encoding="utf-8"))
        existing = {
            row[0] for row in db.query(GlossaryTerm.jp_term).all()
        }
        to_add: list[GlossaryTerm] = []
        seen_batch: set[str] = set()

        for category, entries in raw.items():
            if category == "meta" or not isinstance(entries, dict):
                continue
            for src_term, tr_term in entries.items():
                if not isinstance(src_term, str) or not isinstance(tr_term, str):
                    continue
                jp = src_term.strip()
                tr = tr_term.strip()
                if not jp or not tr:
                    continue
                if not JP_CHAR_RE.search(jp):
                    continue
                if jp in existing or jp in seen_batch:
                    continue
                seen_batch.add(jp)
                to_add.append(
                    GlossaryTerm(
                        jp_term=jp,
                        tr_term=tr,
                        category=str(category),
                        status="unverified",
                        source="seed",
                    )
                )

        if to_add:
            db.bulk_save_objects(to_add)
            glossary_inserted = len(to_add)

    models_inserted = 0
    existing_models = {row[0] for row in db.query(ModelConfig.model_name).all()}
    for model_name, priority, rpm in DEFAULT_MODELS:
        if model_name not in existing_models:
            db.add(
                ModelConfig(
                    model_name=model_name,
                    priority=priority,
                    rpm_limit=rpm,
                    is_enabled=True,
                )
            )
            models_inserted += 1

    db.commit()
    if glossary_inserted > 0:
        invalidate_glossary_cache()
    return {
        "glossary_inserted": glossary_inserted,
        "models_inserted": models_inserted,
    }
