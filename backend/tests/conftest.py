from __future__ import annotations

import pytest
from fastapi.testclient import TestClient


@pytest.fixture()
def studio_client(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'studio.db'}")
    monkeypatch.setenv("APP_SECRET_KEY", "test-secret-key-rezero-studio-2026")
    monkeypatch.setenv("SKIP_SEED_ON_STARTUP", "1")

    from app.db import init_db
    from app.main import create_app

    init_db(f"sqlite:///{tmp_path / 'studio.db'}")
    app = create_app()
    with TestClient(app) as client:
        client.headers.update({"X-Requested-With": "XMLHttpRequest"})
        yield client
