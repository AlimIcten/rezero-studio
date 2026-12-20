from __future__ import annotations

import secrets
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import require_roles, verify_csrf
from app.models import Invite, User
from app.schemas import InviteCreateRequest, UserOut, UserRoleUpdateRequest
from app.security import hash_token

router = APIRouter(prefix="/api/users", tags=["users"])


@router.get("", response_model=list[UserOut])
def list_users(
    _admin: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
) -> list[UserOut]:
    rows = db.query(User).order_by(User.id.asc()).all()
    return [UserOut.model_validate(u) for u in rows]


@router.patch("/{user_id}", response_model=UserOut, dependencies=[Depends(verify_csrf)])
def update_user_role(
    user_id: int,
    payload: UserRoleUpdateRequest,
    admin: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
) -> UserOut:
    target = db.get(User, user_id)
    if not target:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Kullanıcı bulunamadı.")
    if target.id == admin.id and payload.is_active is False:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Kendi hesabınızı pasifleştiremezsiniz.")
    if target.role == "admin" and (payload.role and payload.role != "admin" or payload.is_active is False):
        active_admins = (
            db.query(User).filter(User.role == "admin", User.is_active.is_(True)).count()
        )
        if active_admins <= 1:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Sistemdeki son aktif Admin yetkisizleştirilemez.",
            )
    if payload.role is not None:
        target.role = payload.role
    if payload.is_active is not None:
        target.is_active = payload.is_active
    db.commit()
    db.refresh(target)
    return UserOut.model_validate(target)


@router.post("/invites", dependencies=[Depends(verify_csrf)])
def create_invite(
    payload: InviteCreateRequest,
    admin: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
) -> dict:
    raw_token = secrets.token_urlsafe(24)
    expires_at = datetime.now(timezone.utc) + timedelta(hours=payload.expires_hours)
    inv = Invite(
        token_hash=hash_token(raw_token),
        role=payload.role,
        created_by=admin.id,
        expires_at=expires_at,
    )
    db.add(inv)
    db.commit()
    db.refresh(inv)
    return {
        "id": inv.id,
        "role": inv.role,
        "token": raw_token,
        "expires_at": inv.expires_at.isoformat(),
    }


@router.get("/invites")
def list_invites(
    _admin: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
) -> list[dict]:
    rows = db.query(Invite).order_by(Invite.id.desc()).limit(50).all()
    return [
        {
            "id": r.id,
            "role": r.role,
            "expires_at": r.expires_at.isoformat(),
            "used": r.used_by is not None,
            "used_at": r.used_at.isoformat() if r.used_at else None,
        }
        for r in rows
    ]
