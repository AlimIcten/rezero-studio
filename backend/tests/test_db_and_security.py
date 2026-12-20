import re
from pathlib import Path

from sqlalchemy import text

from app.db import init_db, SessionLocal
from app.models import GlossaryTerm, ModelConfig
from app.security import (
    create_access_token,
    decode_access_token,
    decrypt_secret,
    encrypt_secret,
    hash_password,
    mask_secret,
    verify_password,
)
from app.seeds.seed_loader import seed_initial_data


JP_RE = re.compile(r"[\u3040-\u30ff\u3400-\u9fff]")


def test_sqlite_wal_mode_enabled(tmp_path):
    db_path = tmp_path / "studio.db"
    engine = init_db(f"sqlite:///{db_path}")
    with engine.connect() as conn:
        journal = conn.execute(text("PRAGMA journal_mode")).scalar()
        fk = conn.execute(text("PRAGMA foreign_keys")).scalar()
    assert str(journal).lower() == "wal"
    assert fk == 1


def test_password_hash_and_verify():
    hashed = hash_password("Sifre123!")
    assert hashed != "Sifre123!"
    assert verify_password("Sifre123!", hashed) is True
    assert verify_password("Yanlis!", hashed) is False


def test_fernet_secret_roundtrip_and_mask(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    plain = "AIzaSy1234567890abcd"
    token = encrypt_secret(plain)
    assert plain not in token
    assert decrypt_secret(token) == plain
    assert mask_secret(plain) == "AIza...abcd"
    assert mask_secret("short") == "***"


def test_jwt_token_roundtrip(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    token = create_access_token(user_id=7, role="admin")
    payload = decode_access_token(token)
    assert payload["sub"] == "7"
    assert payload["role"] == "admin"


def test_seed_loads_japanese_glossary_terms_only(tmp_path):
    db_path = tmp_path / "seed_test.db"
    init_db(f"sqlite:///{db_path}")
    seeds_dir = Path(__file__).resolve().parents[1] / "seeds"

    with SessionLocal() as db:
        first = seed_initial_data(db, seeds_dir=seeds_dir)
        second = seed_initial_data(db, seeds_dir=seeds_dir)
        terms = db.query(GlossaryTerm).all()
        models = db.query(ModelConfig).order_by(ModelConfig.priority.asc()).all()

    assert 1400 <= first["glossary_inserted"] <= 1550
    assert second["glossary_inserted"] == 0
    assert len(terms) == first["glossary_inserted"]
    assert all(JP_RE.search(t.jp_term) for t in terms)
    assert all(t.status == "unverified" for t in terms)
    assert len(models) >= 3
