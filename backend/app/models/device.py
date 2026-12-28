"""SQLAlchemy model for managed Windows devices."""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import Boolean, CheckConstraint, ForeignKey, Index, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.app.core.database import Base
from backend.app.models.types import UTCDateTime, utc_now

if TYPE_CHECKING:
    from backend.app.models.access_request import AccessRequest
    from backend.app.models.child import Child
    from backend.app.models.command import Command
    from backend.app.models.event import Event


class Device(Base):
    """Windows device paired to a child profile and running the OpenGuard Agent."""

    __tablename__ = "devices"
    __table_args__ = (
        UniqueConstraint("device_token_hash", name="uq_devices_token_hash"),
        CheckConstraint("applied_policy_version >= 0", name="ck_devices_applied_ver_nonneg"),
        Index("ix_devices_child_id", "child_id"),
        Index("ix_devices_last_seen_at", "last_seen_at"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    child_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("children.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    os_version: Mapped[str | None] = mapped_column(String(80), nullable=True)
    agent_version: Mapped[str | None] = mapped_column(String(40), nullable=True)
    ip_address: Mapped[str | None] = mapped_column(String(45), nullable=True)
    device_token_hash: Mapped[str] = mapped_column(String(128), nullable=False)
    access_token_expires_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    refresh_token_hash: Mapped[str | None] = mapped_column(String(128), nullable=True)
    refresh_token_previous_hash: Mapped[str | None] = mapped_column(String(128), nullable=True)
    refresh_token_expires_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    refresh_token_used_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    refresh_token_reused_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    is_locked: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    lock_message: Mapped[str | None] = mapped_column(String(255), nullable=True)
    paused_until: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    last_seen_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    applied_policy_version: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    pending_data_wipe_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    data_wipe_completed_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime(), nullable=False, default=utc_now, onupdate=utc_now
    )

    child: Mapped[Child] = relationship("Child", back_populates="devices")
    events: Mapped[list[Event]] = relationship("Event", back_populates="device", cascade="all, delete-orphan")
    access_requests: Mapped[list[AccessRequest]] = relationship(
        "AccessRequest", back_populates="device", cascade="all, delete-orphan"
    )
    commands: Mapped[list[Command]] = relationship(
        "Command", back_populates="device", cascade="all, delete-orphan"
    )
