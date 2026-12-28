"""SQLAlchemy model for parent accounts."""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import Boolean, CheckConstraint, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship, validates

from backend.app.core.database import Base
from backend.app.models.types import UTCDateTime, utc_now

if TYPE_CHECKING:
    from backend.app.models.access_request import AccessRequest
    from backend.app.models.audit_log import AuditLog
    from backend.app.models.child import Child
    from backend.app.models.pairing_code import PairingCode
    from backend.app.models.policy import Policy
    from backend.app.models.reward_task import RewardTask
    from backend.app.models.session import Session


class Parent(Base):
    """Parent / guardian account managing one or more children."""

    __tablename__ = "parents"
    __table_args__ = (
        UniqueConstraint("email", name="uq_parents_email"),
        CheckConstraint("failed_login_attempts >= 0", name="ck_parents_failed_attempts_nonneg"),
        CheckConstraint("role IN ('parent', 'child-view', 'admin')", name="ck_parents_role_valid"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    email: Mapped[str] = mapped_column(String(255), nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    full_name: Mapped[str] = mapped_column(String(120), nullable=False)
    role: Mapped[str] = mapped_column(String(20), nullable=False, default="parent")
    child_view_child_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    consent_accepted_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    totp_secret_encrypted: Mapped[str | None] = mapped_column(String(255), nullable=True)
    totp_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="0")
    totp_recovery_codes_hash_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    totp_last_used_step: Mapped[int | None] = mapped_column(Integer, nullable=True)
    failed_login_attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    locked_until: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime(), nullable=False, default=utc_now, onupdate=utc_now
    )

    children: Mapped[list[Child]] = relationship("Child", back_populates="parent", cascade="all, delete-orphan")
    audit_logs: Mapped[list[AuditLog]] = relationship("AuditLog", back_populates="parent")
    pairing_codes: Mapped[list[PairingCode]] = relationship("PairingCode", back_populates="parent", cascade="all, delete-orphan")
    created_policies: Mapped[list[Policy]] = relationship(
        "Policy", back_populates="created_by_parent"
    )
    handled_requests: Mapped[list[AccessRequest]] = relationship(
        "AccessRequest", back_populates="handler"
    )
    sessions: Mapped[list[Session]] = relationship("Session", back_populates="user", cascade="all, delete-orphan")
    reward_tasks: Mapped[list[RewardTask]] = relationship("RewardTask", back_populates="parent", cascade="all, delete-orphan")

    @validates("email")
    def normalize_email(self, _key: str, value: str) -> str:
        cleaned = value.strip().lower()
        if not cleaned or "@" not in cleaned:
            raise ValueError("Parent email must be a valid non-empty email address.")
        return cleaned
