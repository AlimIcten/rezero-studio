from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Cookie, Depends, Header, HTTPException, Response, status
from sqlalchemy import update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db
from app.deps import SESSION_COOKIE_NAME, get_current_user, verify_csrf
from app.models import AppSetting, Invite, User
from app.schemas import (
    LoginRequest,
    ProfileUpdateRequest,
    RegisterInviteRequest,
    SetupRequest,
    UserOut,
)
from app.security import (
    create_access_token,
    decode_access_token,
    hash_password,
    hash_token,
    verify_password,
)

router = APIRouter(prefix="/api/auth", tags=["auth"])


def _set_session_cookie(response: Response, user: User) -> None:
    settings = get_settings()
    token = create_access_token(user.id, user.role, token_version=int(user.token_version or 0))
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=token,
        httponly=True,
        samesite="lax",
        secure=settings.cookie_secure,
        max_age=settings.access_token_ttl_hours * 3600,
        path="/",
    )


@router.get("/status")
def auth_status(db: Session = Depends(get_db)) -> dict:
    user_count = db.query(User).count()
    return {"needs_setup": user_count == 0}


@router.post("/setup")
def bootstrap_setup(
    payload: SetupRequest,
    response: Response,
    db: Session = Depends(get_db),
) -> dict:
    if db.query(User).count() > 0:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="İlk kurulum zaten tamamlandı.")

    # Atomic unique sentinel row prevents concurrent double-bootstrap
    try:
        db.add(AppSetting(key="__bootstrap_admin_done__", value_plain="1", value_encrypted=""))
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="İlk kurulum zaten tamamlandı.")

    user = User(
        username=payload.username.strip().lower(),
        display_name=payload.display_name.strip(),
        password_hash=hash_password(payload.password),
        role="admin",
        is_active=True,
        preferred_theme="emilia",
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    _set_session_cookie(response, user)
    return {"user": UserOut.model_validate(user)}


@router.post("/login")
def login(
    payload: LoginRequest,
    response: Response,
    db: Session = Depends(get_db),
) -> dict:
    username = payload.username.strip().lower()
    user = db.query(User).filter(User.username == username).first()
    if not user or not user.is_active or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Kullanıcı adı veya şifre hatalı.")

    _set_session_cookie(response, user)
    return {"user": UserOut.model_validate(user)}


@router.post("/register-invite")
def register_with_invite(
    payload: RegisterInviteRequest,
    response: Response,
    db: Session = Depends(get_db),
) -> dict:
    token_digest = hash_token(payload.token.strip())
    invite = db.query(Invite).filter(Invite.token_hash == token_digest).first()
    now = datetime.now(timezone.utc)
    if not invite or invite.used_by is not None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Davet bağlantısı geçersiz veya kullanılmış.")

    exp = invite.expires_at
    if exp.tzinfo is None:
        exp = exp.replace(tzinfo=timezone.utc)
    if exp < now:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Davet bağlantısının süresi dolmuş.")

    username = payload.username.strip().lower()
    if db.query(User).filter(User.username == username).first():
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Bu kullanıcı adı zaten alınmış.")

    user = User(
        username=username,
        display_name=payload.display_name.strip(),
        password_hash=hash_password(payload.password),
        role=invite.role,
        is_active=True,
    )
    db.add(user)
    db.flush()
    claimed = db.execute(
        update(Invite)
        .where(Invite.id == invite.id, Invite.used_by.is_(None))
        .values(used_by=user.id, used_at=now)
    )
    if claimed.rowcount != 1:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Davet bağlantısı zaten kullanılmış.")
    db.commit()
    db.refresh(user)
    _set_session_cookie(response, user)
    return {"user": UserOut.model_validate(user)}


@router.post("/logout", dependencies=[Depends(verify_csrf)])
def logout(
    response: Response,
    session_cookie: str | None = Cookie(default=None, alias=SESSION_COOKIE_NAME),
    authorization: str | None = Header(default=None),
    db: Session = Depends(get_db),
) -> dict:
    token = session_cookie
    if not token and authorization and authorization.lower().startswith("bearer "):
        token = authorization[7:].strip()
    if token:
        try:
            payload = decode_access_token(token)
            user_id = int(payload["sub"])
            token_version = int(payload["tv"])
            user = db.get(User, user_id)
            if user and user.is_active and token_version == int(user.token_version or 0):
                user.token_version = int(user.token_version or 0) + 1
                db.commit()
        except Exception:
            pass
    settings = get_settings()
    response.delete_cookie(
        key=SESSION_COOKIE_NAME,
        path="/",
        httponly=True,
        samesite="lax",
        secure=settings.cookie_secure,
    )
    return {"ok": True}


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(get_current_user)) -> UserOut:
    return UserOut.model_validate(user)


@router.patch("/me", response_model=UserOut, dependencies=[Depends(verify_csrf)])
def update_profile(
    payload: ProfileUpdateRequest,
    response: Response,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> UserOut:
    password_changed = False
    if payload.new_password:
        if not payload.current_password or not verify_password(payload.current_password, user.password_hash):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Şifre değiştirmek için mevcut şifrenizi doğru girmelisiniz.",
            )
        user.password_hash = hash_password(payload.new_password)
        user.token_version = int(user.token_version or 0) + 1
        password_changed = True
    if payload.display_name is not None:
        user.display_name = payload.display_name.strip()
    if payload.preferred_theme is not None:
        user.preferred_theme = payload.preferred_theme
    if payload.use_personal_keys_first is not None:
        user.use_personal_keys_first = payload.use_personal_keys_first
    db.add(user)
    db.commit()
    db.refresh(user)
    if password_changed:
        _set_session_cookie(response, user)
    return UserOut.model_validate(user)
