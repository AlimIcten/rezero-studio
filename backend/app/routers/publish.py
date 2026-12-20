from __future__ import annotations

import io
import re
import zipfile
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db
from app.deps import get_current_user, require_roles, verify_csrf
from app.models import AppSetting, Chapter, ChapterBlock, User
from app.security import decrypt_secret, encrypt_secret
from app.services import wordpress
from app.services.gutenberg import render_gutenberg_html

router = APIRouter(tags=["publish"])


class WordPressSettingsRequest(BaseModel):
    site_url: str = Field(min_length=8, max_length=255)
    username: str = Field(min_length=1, max_length=120)
    app_password: Optional[str] = None


def _get_setting(db: Session, key: str) -> Optional[AppSetting]:
    return db.get(AppSetting, key)


def _set_setting(db: Session, key: str, *, plain: str = "", encrypted: str = "") -> None:
    row = db.get(AppSetting, key)
    if not row:
        row = AppSetting(key=key, value_plain=plain, value_encrypted=encrypted)
        db.add(row)
    else:
        row.value_plain = plain
        row.value_encrypted = encrypted


@router.get("/api/settings/wordpress")
def get_wordpress_settings(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    site = _get_setting(db, "wp_site_url")
    uname = _get_setting(db, "wp_username")
    pwd = _get_setting(db, "wp_app_password")
    configured = bool(site and site.value_plain and uname and uname.value_plain and pwd and pwd.value_encrypted)
    if user.role != "admin":
        return {"configured": configured}
    return {
        "configured": configured,
        "site_url": site.value_plain if site else "",
        "username": uname.value_plain if uname else "",
        "has_app_password": bool(pwd and pwd.value_encrypted),
    }


@router.put("/api/settings/wordpress", dependencies=[Depends(verify_csrf)])
def save_wordpress_settings(
    payload: WordPressSettingsRequest,
    _admin: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
) -> dict:
    try:
        safe_url = wordpress.validate_wordpress_url(payload.site_url)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    prev_site = _get_setting(db, "wp_site_url")
    prev_pwd = _get_setting(db, "wp_app_password")
    new_pass = (payload.app_password or "").strip()

    # Prevent redirecting stored WP password to a different host
    if prev_site and prev_site.value_plain and prev_site.value_plain != safe_url and not new_pass:
        raise HTTPException(
            status_code=400,
            detail="Site adresi değiştirildiğinde yeni WordPress Application Password girilmelidir.",
        )

    _set_setting(db, "wp_site_url", plain=safe_url)
    _set_setting(db, "wp_username", plain=payload.username.strip())
    if new_pass:
        _set_setting(db, "wp_app_password", encrypted=encrypt_secret(new_pass))
    db.commit()

    has_pwd = bool(new_pass or (prev_pwd and prev_pwd.value_encrypted))
    return {
        "configured": bool(safe_url and payload.username.strip() and has_pwd),
        "site_url": safe_url,
        "username": payload.username.strip(),
        "has_app_password": has_pwd,
    }


@router.get("/api/chapters/{chapter_id}/export/gutenberg")
def export_gutenberg(
    chapter_id: int,
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    ch = db.get(Chapter, chapter_id)
    if not ch:
        raise HTTPException(status_code=404, detail="Bölüm bulunamadı.")
    blocks = (
        db.query(ChapterBlock)
        .filter(ChapterBlock.chapter_id == chapter_id)
        .order_by(ChapterBlock.position.asc(), ChapterBlock.id.asc())
        .all()
    )
    return render_gutenberg_html(ch, blocks)


@router.get("/api/chapters/{chapter_id}/export/images.zip")
def export_chapter_images_zip(
    chapter_id: int,
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ch = db.get(Chapter, chapter_id)
    if not ch:
        raise HTTPException(status_code=404, detail="Bölüm bulunamadı.")
    blocks = (
        db.query(ChapterBlock)
        .filter(ChapterBlock.chapter_id == chapter_id, ChapterBlock.block_type == "image")
        .order_by(ChapterBlock.position.asc())
        .all()
    )
    uploads_dir = get_settings().uploads_dir
    buf = io.BytesIO()
    file_count = 0
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for b in blocks:
            if not b.image_local_path:
                continue
            fp = uploads_dir / Path(b.image_local_path).name
            if fp.exists():
                zf.write(fp, arcname=fp.name)
                file_count += 1
    if file_count == 0:
        raise HTTPException(status_code=404, detail="İndirilecek yerel görsel bulunamadı.")
    buf.seek(0)
    safe_key = re.sub(r"[^A-Za-z0-9._-]+", "_", ch.chapter_key or "").strip("_") or str(ch.id)
    return Response(
        content=buf.getvalue(),
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="bolum_{safe_key}_gorseller.zip"'},
    )


@router.post("/api/chapters/{chapter_id}/publish/wordpress", dependencies=[Depends(verify_csrf)])
def publish_chapter_to_wordpress(
    chapter_id: int,
    _user: User = Depends(require_roles("admin", "translator")),
    db: Session = Depends(get_db),
) -> dict:
    ch = db.get(Chapter, chapter_id)
    if not ch:
        raise HTTPException(status_code=404, detail="Bölüm bulunamadı.")

    site_row = _get_setting(db, "wp_site_url")
    user_row = _get_setting(db, "wp_username")
    pass_row = _get_setting(db, "wp_app_password")
    if not (site_row and user_row and pass_row and site_row.value_plain and pass_row.value_encrypted):
        raise HTTPException(status_code=400, detail="WordPress bağlantısı henüz yapılandırılmamış.")

    site_url = site_row.value_plain
    wp_user = user_row.value_plain
    wp_pass = decrypt_secret(pass_row.value_encrypted)

    blocks = (
        db.query(ChapterBlock)
        .filter(ChapterBlock.chapter_id == chapter_id)
        .order_by(ChapterBlock.position.asc(), ChapterBlock.id.asc())
        .all()
    )

    uploads_dir = get_settings().uploads_dir
    media_url_map: dict[int, tuple[str, int]] = {}
    for b in blocks:
        if b.block_type == "image" and b.image_local_path and not b.image_url:
            fp = uploads_dir / Path(b.image_local_path).name
            if not fp.exists():
                raise HTTPException(
                    status_code=400,
                    detail=f"Yerel görsel dosyası bulunamadı: {Path(b.image_local_path).name}",
                )
            try:
                src_url, media_id = wordpress.upload_media_to_wordpress(site_url, wp_user, wp_pass, fp)
                media_url_map[b.id] = (src_url, media_id)
                # Persist uploaded WP URL immediately so post failure won't duplicate media on retry
                b.image_url = src_url
                db.commit()
            except Exception as exc:
                raise HTTPException(status_code=502, detail=f"WordPress medya yükleme hatası: {exc}")

    rendered = render_gutenberg_html(ch, blocks, media_url_map=media_url_map)
    try:
        res = wordpress.push_draft_to_wordpress(
            site_url,
            wp_user,
            wp_pass,
            title=rendered["title"],
            content_html=rendered["html"],
            existing_post_id=ch.wp_post_id,
        )
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"WordPress taslak gönderimi başarısız: {exc}")

    ch.wp_post_id = res["post_id"]
    ch.wp_post_url = res["post_url"]
    db.commit()
    return {
        "wp_post_id": ch.wp_post_id,
        "wp_post_url": ch.wp_post_url,
        "uploaded_media_count": len(media_url_map),
    }
