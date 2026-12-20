from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import get_current_user, require_roles, verify_csrf
from app.models import ApiKey, AppSetting, ModelConfig, User
from app.schemas import ApiKeyCreateRequest, ApiKeyOut, ModelConfigIn, ModelConfigOut
from app.security import decrypt_secret, encrypt_secret, mask_secret

router = APIRouter(tags=["api-keys"])


def resolve_api_keys_for_user(db: Session, user: User, mode: str = "auto") -> list[str]:
    """Return decrypted Gemini API keys according to hybrid preference.

    mode:
      - 'auto': personal first (if user.use_personal_keys_first) then shared, or shared then personal
      - 'personal': only user's active personal keys
      - 'shared': only active shared pool keys
    """
    personal_rows = (
        db.query(ApiKey)
        .filter(ApiKey.scope == "personal", ApiKey.owner_user_id == user.id, ApiKey.is_active.is_(True))
        .order_by(ApiKey.id.asc())
        .all()
    )
    shared_rows = (
        db.query(ApiKey)
        .filter(ApiKey.scope == "shared", ApiKey.is_active.is_(True))
        .order_by(ApiKey.id.asc())
        .all()
    )

    if mode == "personal":
        ordered = personal_rows
    elif mode == "shared":
        ordered = shared_rows
    else:
        ordered = (personal_rows + shared_rows) if user.use_personal_keys_first else (shared_rows + personal_rows)

    keys: list[str] = []
    seen: set[str] = set()
    for row in ordered:
        try:
            plain = decrypt_secret(row.encrypted_key).strip()
        except Exception:
            continue
        if plain and plain not in seen:
            seen.add(plain)
            keys.append(plain)
    return keys


@router.get("/api/api-keys", response_model=list[ApiKeyOut])
def list_api_keys(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[ApiKeyOut]:
    personal = (
        db.query(ApiKey)
        .filter(ApiKey.scope == "personal", ApiKey.owner_user_id == user.id)
        .order_by(ApiKey.id.desc())
        .all()
    )
    shared = (
        db.query(ApiKey)
        .filter(ApiKey.scope == "shared")
        .order_by(ApiKey.id.desc())
        .all()
    )
    return [ApiKeyOut.model_validate(r) for r in (personal + shared)]


@router.post("/api/api-keys", response_model=ApiKeyOut, dependencies=[Depends(verify_csrf)])
def add_api_key(
    payload: ApiKeyCreateRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ApiKeyOut:
    if payload.scope == "shared" and user.role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Ortak ekip havuzuna yalnızca Admin anahtar ekleyebilir.",
        )

    raw_key = payload.api_key.strip()
    row = ApiKey(
        scope=payload.scope,
        owner_user_id=None if payload.scope == "shared" else user.id,
        label=payload.label.strip() or ("Ortak Anahtar" if payload.scope == "shared" else "Kişisel Anahtar"),
        encrypted_key=encrypt_secret(raw_key),
        key_masked=mask_secret(raw_key),
        is_active=True,
        rpm_limit=payload.rpm_limit,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return ApiKeyOut.model_validate(row)


@router.delete("/api/api-keys/{key_id}", dependencies=[Depends(verify_csrf)])
def delete_api_key(
    key_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    row = db.get(ApiKey, key_id)
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="API anahtarı bulunamadı.")
    if row.scope == "shared" and user.role != "admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Yetkiniz yok.")
    if row.scope == "personal" and row.owner_user_id != user.id and user.role != "admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Yetkiniz yok.")
    db.delete(row)
    db.commit()
    return {"ok": True}


@router.get("/api/models", response_model=list[ModelConfigOut])
def list_models(
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[ModelConfigOut]:
    rows = db.query(ModelConfig).order_by(ModelConfig.priority.asc(), ModelConfig.id.asc()).all()
    return [ModelConfigOut.model_validate(r) for r in rows]


@router.post("/api/models", response_model=ModelConfigOut, dependencies=[Depends(verify_csrf)])
def upsert_model(
    payload: ModelConfigIn,
    _admin: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
) -> ModelConfigOut:
    name = payload.model_name.strip()
    existing = db.query(ModelConfig).filter(ModelConfig.model_name == name).first()
    if existing:
        existing.priority = payload.priority
        existing.rpm_limit = payload.rpm_limit
        existing.is_enabled = payload.is_enabled
        db.commit()
        db.refresh(existing)
        return ModelConfigOut.model_validate(existing)

    row = ModelConfig(
        model_name=name,
        priority=payload.priority,
        rpm_limit=payload.rpm_limit,
        is_enabled=payload.is_enabled,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return ModelConfigOut.model_validate(row)


@router.delete("/api/models/{model_id}", dependencies=[Depends(verify_csrf)])
def delete_model(
    model_id: int,
    _admin: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
) -> dict:
    row = db.get(ModelConfig, model_id)
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Model bulunamadı.")
    db.delete(row)
    db.commit()
    return {"ok": True}


@router.post("/api/models/reset", response_model=list[ModelConfigOut], dependencies=[Depends(verify_csrf)])
def reset_models_to_defaults(
    _admin: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
) -> list[ModelConfigOut]:
    from app.seeds.seed_loader import DEFAULT_MODELS

    db.query(ModelConfig).delete()
    for model_name, priority, rpm in DEFAULT_MODELS:
        db.add(ModelConfig(model_name=model_name, priority=priority, rpm_limit=rpm, is_enabled=True))
    db.commit()
    rows = db.query(ModelConfig).order_by(ModelConfig.priority.asc()).all()
    return [ModelConfigOut.model_validate(r) for r in rows]


@router.post("/api/models/discover", dependencies=[Depends(verify_csrf)])
def discover_latest_models(
    admin: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
) -> dict:
    from app.services.model_discovery import discover_active_free_tier_models

    keys = resolve_api_keys_for_user(db, admin, mode="auto")
    if not keys:
        raise HTTPException(
            status_code=400,
            detail="Modelleri taramak için önce en az bir aktif Gemini API anahtarı ekleyin.",
        )

    try:
        result = discover_active_free_tier_models(keys[0], top_n=8)
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Gemini model listesi alınamadı: {exc}")

    selected = result["selected"]
    if not selected:
        raise HTTPException(
            status_code=502,
            detail="API anahtarınızla Free Tier'da aktif yanıt veren model bulunamadı (kota dolmuş olabilir).",
        )

    db.query(ModelConfig).delete()
    for idx, item in enumerate(selected, start=1):
        is_lite = "lite" in item["model_name"].lower()
        db.add(
            ModelConfig(
                model_name=item["model_name"],
                priority=idx,
                rpm_limit=15 if is_lite else 10,
                is_enabled=True,
            )
        )
    db.commit()
    rows = db.query(ModelConfig).order_by(ModelConfig.priority.asc()).all()
    return {
        "models": [ModelConfigOut.model_validate(r) for r in rows],
        "probed_count": result["probed_count"],
        "selected_count": len(selected),
    }


DEFAULT_TRANSLATION_SETTINGS = {
    "batch_chars": 5000,
    "batch_size": 18,
    "speaker_window_size": 80,
    "thinking_mode": "low",
}


class TranslationSettingsRequest(BaseModel):
    batch_chars: int = Field(default=5000, ge=1500, le=12000)
    batch_size: int = Field(default=18, ge=4, le=40)
    speaker_window_size: int = Field(default=80, ge=20, le=150)
    thinking_mode: Literal["minimal", "low", "default"] = "low"


def get_translation_settings_dict(db: Session) -> dict:
    out = dict(DEFAULT_TRANSLATION_SETTINGS)
    for key, default_val in DEFAULT_TRANSLATION_SETTINGS.items():
        row = db.get(AppSetting, f"tr_{key}")
        if not row or not row.value_plain:
            continue
        if isinstance(default_val, int):
            try:
                out[key] = int(row.value_plain)
            except ValueError:
                pass
        else:
            if row.value_plain in {"minimal", "low", "default"}:
                out[key] = row.value_plain
    return out


@router.get("/api/settings/translation")
def get_translation_settings(
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    return get_translation_settings_dict(db)


@router.put("/api/settings/translation", dependencies=[Depends(verify_csrf)])
def update_translation_settings(
    payload: TranslationSettingsRequest,
    _user: User = Depends(require_roles("admin", "translator")),
    db: Session = Depends(get_db),
) -> dict:
    values = payload.model_dump()
    for key, val in values.items():
        db_key = f"tr_{key}"
        row = db.get(AppSetting, db_key)
        if not row:
            db.add(AppSetting(key=db_key, value_plain=str(val), value_encrypted=""))
        else:
            row.value_plain = str(val)
    db.commit()
    return values
