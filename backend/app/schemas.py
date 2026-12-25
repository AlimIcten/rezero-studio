from __future__ import annotations

from datetime import datetime
from typing import Literal, Optional

from pydantic import BaseModel, Field

RoleType = Literal["admin", "translator"]
ThemeType = Literal["emilia", "rem", "beatrice", "subaru"]
ApiKeyScope = Literal["shared", "personal"]
ChapterStatus = Literal["draft", "translating", "translated", "in_review", "ready", "published"]
BlockType = Literal["paragraph", "scene_break", "image", "translator_note"]
NoteStyle = Literal["inline", "footer"]
GlossaryStatus = Literal["unverified", "verified", "edited"]


class UserOut(BaseModel):
    id: int
    username: str
    display_name: str
    role: str
    is_active: bool
    preferred_theme: str
    use_personal_keys_first: bool
    created_at: datetime

    model_config = {"from_attributes": True}


class SetupRequest(BaseModel):
    username: str = Field(min_length=3, max_length=64)
    display_name: str = Field(min_length=1, max_length=120)
    password: str = Field(min_length=8, max_length=128)


class LoginRequest(BaseModel):
    username: str
    password: str


class RegisterInviteRequest(BaseModel):
    token: str = Field(min_length=8)
    username: str = Field(min_length=3, max_length=64)
    display_name: str = Field(min_length=1, max_length=120)
    password: str = Field(min_length=8, max_length=128)


class ProfileUpdateRequest(BaseModel):
    display_name: Optional[str] = Field(default=None, min_length=1, max_length=120)
    preferred_theme: Optional[ThemeType] = None
    use_personal_keys_first: Optional[bool] = None
    current_password: Optional[str] = Field(default=None, min_length=1, max_length=128)
    new_password: Optional[str] = Field(default=None, min_length=8, max_length=128)


class InviteCreateRequest(BaseModel):
    role: RoleType = "translator"
    expires_hours: int = Field(default=72, ge=1, le=720)


class UserRoleUpdateRequest(BaseModel):
    role: Optional[RoleType] = None
    is_active: Optional[bool] = None


class ApiKeyCreateRequest(BaseModel):
    scope: ApiKeyScope = "personal"
    label: str = Field(default="", max_length=120)
    api_key: str = Field(min_length=10, max_length=512)
    rpm_limit: int = Field(default=10, ge=1, le=1000)


class ApiKeyOut(BaseModel):
    id: int
    scope: str
    owner_user_id: Optional[int]
    label: str
    key_masked: str
    is_active: bool
    rpm_limit: int
    daily_used: int
    last_error: str
    created_at: datetime

    model_config = {"from_attributes": True}


class ModelConfigIn(BaseModel):
    model_name: str = Field(min_length=3, max_length=128)
    priority: int = Field(default=10, ge=0, le=999)
    rpm_limit: int = Field(default=10, ge=1, le=1000)
    is_enabled: bool = True


class ModelConfigOut(BaseModel):
    id: int
    model_name: str
    priority: int
    rpm_limit: int
    is_enabled: bool

    model_config = {"from_attributes": True}
