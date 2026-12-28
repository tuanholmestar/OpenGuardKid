"""SQLAlchemy model for child profiles."""

from __future__ import annotations

from datetime import date, datetime
from typing import TYPE_CHECKING

from sqlalchemy import CheckConstraint, Date, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.app.core.database import Base
from backend.app.models.types import UTCDateTime, utc_now

if TYPE_CHECKING:
    from backend.app.models.access_request import AccessRequest
    from backend.app.models.app_group import AppGroup
    from backend.app.models.device import Device
    from backend.app.models.event import Event
    from backend.app.models.pairing_code import PairingCode
    from backend.app.models.parent import Parent
    from backend.app.models.policy import Policy
    from backend.app.models.reward_task import RewardTask


class Child(Base):
    """Child profile owned by a parent and linked to devices, policies, and events."""

    __tablename__ = "children"
    __table_args__ = (
        CheckConstraint("age IS NULL OR (age >= 1 AND age <= 18)", name="ck_children_age_range"),
        CheckConstraint("bonus_today_min >= 0", name="ck_children_bonus_nonneg"),
        Index("ix_children_parent_id", "parent_id"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    parent_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("parents.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str | None] = mapped_column(String(100), nullable=True)
    age: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # AES-GCM encrypted versions of name/age (Task A: at-rest field encryption).
    # name_encrypted/age_encrypted take precedence over name/age when populated.
    # name/age are nullable so new writes can omit them and rely on encrypted columns.
    # Backfilled by migration for legacy rows; new writes always populate the
    # encrypted columns and never write plaintext. Plaintext columns remain
    # nullable/legacy and are only read as a last-resort fallback before backfill.
    name_encrypted: Mapped[str | None] = mapped_column(Text, nullable=True)
    age_encrypted: Mapped[str | None] = mapped_column(Text, nullable=True)
    bonus_today_min: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    bonus_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime(), nullable=False, default=utc_now, onupdate=utc_now
    )

    parent: Mapped[Parent] = relationship("Parent", back_populates="children")
    devices: Mapped[list[Device]] = relationship("Device", back_populates="child", cascade="all, delete-orphan")
    policies: Mapped[list[Policy]] = relationship("Policy", back_populates="child", cascade="all, delete-orphan")
    events: Mapped[list[Event]] = relationship("Event", back_populates="child", cascade="all, delete-orphan")
    pairing_codes: Mapped[list[PairingCode]] = relationship("PairingCode", back_populates="child", cascade="all, delete-orphan")
    access_requests: Mapped[list[AccessRequest]] = relationship(
        "AccessRequest", back_populates="child", cascade="all, delete-orphan"
    )
    app_groups: Mapped[list[AppGroup]] = relationship(
        "AppGroup", back_populates="child", cascade="all, delete-orphan"
    )
    reward_tasks: Mapped[list[RewardTask]] = relationship(
        "RewardTask", back_populates="child", cascade="all, delete-orphan"
    )
