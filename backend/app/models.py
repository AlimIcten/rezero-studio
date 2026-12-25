from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    username: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    display_name: Mapped[str] = mapped_column(String(120), nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(String(20), nullable=False, default="translator")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    preferred_theme: Mapped[str] = mapped_column(String(20), nullable=False, default="emilia")
    use_personal_keys_first: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    token_version: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Invite(Base):
    __tablename__ = "invites"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    token_hash: Mapped[str] = mapped_column(String(128), unique=True, nullable=False, index=True)
    role: Mapped[str] = mapped_column(String(20), nullable=False, default="translator")
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    used_by: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    used_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ApiKey(Base):
    __tablename__ = "api_keys"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    scope: Mapped[str] = mapped_column(String(16), nullable=False, default="shared")  # shared | personal
    owner_user_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=True, index=True
    )
    label: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    encrypted_key: Mapped[str] = mapped_column(Text, nullable=False)
    key_masked: Mapped[str] = mapped_column(String(32), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    rpm_limit: Mapped[int] = mapped_column(Integer, nullable=False, default=10)
    daily_used: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_error: Mapped[str] = mapped_column(Text, nullable=False, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ModelConfig(Base):
    __tablename__ = "model_configs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    model_name: Mapped[str] = mapped_column(String(128), unique=True, nullable=False)
    priority: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    rpm_limit: Mapped[int] = mapped_column(Integer, nullable=False, default=10)
    is_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class Chapter(Base):
    __tablename__ = "chapters"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    arc_number: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, index=True)
    chapter_key: Mapped[str] = mapped_column(String(32), nullable=False, default="1")
    source_url: Mapped[str] = mapped_column(Text, nullable=False, default="")
    source_title_jp: Mapped[str] = mapped_column(Text, nullable=False, default="")
    title_tr: Mapped[str] = mapped_column(Text, nullable=False, default="")
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="draft", index=True)
    translation_progress: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    total_paragraphs: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    translator_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    wp_post_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    wp_post_url: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    locked_by: Mapped[Optional[int]] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    locked_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    blocks: Mapped[list["ChapterBlock"]] = relationship(
        "ChapterBlock",
        back_populates="chapter",
        cascade="all, delete-orphan",
        order_by="ChapterBlock.position",
    )


class ChapterBlock(Base):
    __tablename__ = "chapter_blocks"
    __table_args__ = (Index("ix_chapter_blocks_chapter_pos", "chapter_id", "position"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    chapter_id: Mapped[int] = mapped_column(
        ForeignKey("chapters.id", ondelete="CASCADE"), nullable=False, index=True
    )
    position: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    block_type: Mapped[str] = mapped_column(
        String(24), nullable=False, default="paragraph"
    )  # paragraph | scene_break | image | translator_note
    source_jp: Mapped[str] = mapped_column(Text, nullable=False, default="")
    translated_tr: Mapped[str] = mapped_column(Text, nullable=False, default="")
    is_dialogue: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    speaker_name: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    speaker_status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="none"
    )  # none | pending | approved | rejected
    speaker_suggestion_json: Mapped[str] = mapped_column(Text, nullable=False, default="")
    glossary_matches_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    image_url: Mapped[str] = mapped_column(Text, nullable=False, default="")
    image_local_path: Mapped[str] = mapped_column(Text, nullable=False, default="")
    image_credit_url: Mapped[str] = mapped_column(Text, nullable=False, default="")
    image_credit_label: Mapped[str] = mapped_column(String(120), nullable=False, default="Görsel Sahibi")
    image_alt: Mapped[str] = mapped_column(Text, nullable=False, default="")
    note_style: Mapped[str] = mapped_column(String(16), nullable=False, default="inline")  # inline | footer
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    updated_by: Mapped[Optional[int]] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    chapter: Mapped["Chapter"] = relationship("Chapter", back_populates="blocks")


class BlockRevision(Base):
    __tablename__ = "block_revisions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    chapter_id: Mapped[int] = mapped_column(
        ForeignKey("chapters.id", ondelete="CASCADE"), nullable=False, index=True
    )
    block_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("chapter_blocks.id", ondelete="SET NULL"), nullable=True, index=True
    )
    user_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    action: Mapped[str] = mapped_column(String(32), nullable=False)
    old_text: Mapped[str] = mapped_column(Text, nullable=False, default="")
    new_text: Mapped[str] = mapped_column(Text, nullable=False, default="")
    old_speaker: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    new_speaker: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)


class GlossaryTerm(Base):
    __tablename__ = "glossary_terms"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    jp_term: Mapped[str] = mapped_column(String(255), unique=True, nullable=False, index=True)
    tr_term: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    category: Mapped[str] = mapped_column(String(64), nullable=False, default="general", index=True)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="unverified", index=True
    )  # unverified | verified | edited
    notes: Mapped[str] = mapped_column(Text, nullable=False, default="")
    source: Mapped[str] = mapped_column(String(20), nullable=False, default="seed")  # seed | manual | auto
    updated_by: Mapped[Optional[int]] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class AppSetting(Base):
    __tablename__ = "app_settings"

    key: Mapped[str] = mapped_column(String(128), primary_key=True)
    value_plain: Mapped[str] = mapped_column(Text, nullable=False, default="")
    value_encrypted: Mapped[str] = mapped_column(Text, nullable=False, default="")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)
