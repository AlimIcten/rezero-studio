from __future__ import annotations

import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.config import get_settings
from app.db import SessionLocal, init_db
from app.routers import api_keys, auth, chapters, editor, glossary, publish, users
from app.seeds.seed_loader import seed_initial_data


@asynccontextmanager
async def lifespan(_app: FastAPI):
    settings = get_settings()
    init_db(settings.db_url)
    with SessionLocal() as db:
        # Recover chapters stuck in 'translating' after a crash/restart
        # and migrate any legacy 'editor' roles to 'translator'
        from app.models import Chapter, Invite, User

        db.query(Chapter).filter(Chapter.status == "translating").update({"status": "draft"})
        db.query(User).filter(User.role == "editor").update({"role": "translator"})
        db.query(Invite).filter(Invite.role == "editor").update({"role": "translator"})
        db.commit()
        if os.environ.get("SKIP_SEED_ON_STARTUP", "0") != "1":
            seed_initial_data(db, seeds_dir=settings.seeds_dir)
    yield


def create_app() -> FastAPI:
    app = FastAPI(title="Re:Zero Studio", version="1.0.0", lifespan=lifespan)

    @app.middleware("http")
    async def add_security_headers(request, call_next):
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        return response

    @app.get("/api/health")
    def health() -> dict:
        return {"status": "ok"}

    app.include_router(auth.router)
    app.include_router(users.router)
    app.include_router(api_keys.router)
    app.include_router(chapters.router)
    app.include_router(editor.router)
    app.include_router(glossary.router)
    app.include_router(publish.router)

    # Optional SPA static serving when frontend/dist is built
    dist_dir: Path = get_settings().frontend_dist_dir
    assets_dir = dist_dir / "assets"
    if assets_dir.exists():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

    @app.get("/{full_path:path}")
    def spa_fallback(full_path: str):
        if full_path.startswith("api/"):
            raise HTTPException(status_code=404, detail="Not Found")
        index_html = get_settings().frontend_dist_dir / "index.html"
        if index_html.exists():
            return FileResponse(str(index_html))
        return {"service": "Re:Zero Studio API", "frontend_built": False}

    return app


app = create_app()
