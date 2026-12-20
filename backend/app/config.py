from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Settings:
    data_dir: Path
    uploads_dir: Path
    db_url: str
    seeds_dir: Path
    frontend_dist_dir: Path
    cookie_secure: bool
    access_token_ttl_hours: int


def get_settings() -> Settings:
    base_backend = Path(__file__).resolve().parents[1]
    data_dir = Path(os.environ.get("DATA_DIR", str(base_backend.parent / "data"))).resolve()
    uploads_dir = data_dir / "uploads"
    data_dir.mkdir(parents=True, exist_ok=True)
    uploads_dir.mkdir(parents=True, exist_ok=True)

    db_url = os.environ.get("DATABASE_URL") or f"sqlite:///{data_dir / 'studio.db'}"
    seeds_dir = Path(os.environ.get("SEEDS_DIR", str(base_backend / "seeds"))).resolve()
    frontend_dist_dir = Path(
        os.environ.get("FRONTEND_DIST_DIR", str(base_backend.parent / "frontend" / "dist"))
    ).resolve()
    cookie_secure = os.environ.get("COOKIE_SECURE", "false").strip().lower() in {
        "1",
        "true",
        "yes",
    }
    ttl_hours = int(os.environ.get("ACCESS_TOKEN_TTL_HOURS", "168"))
    return Settings(
        data_dir=data_dir,
        uploads_dir=uploads_dir,
        db_url=db_url,
        seeds_dir=seeds_dir,
        frontend_dist_dir=frontend_dist_dir,
        cookie_secure=cookie_secure,
        access_token_ttl_hours=ttl_hours,
    )
