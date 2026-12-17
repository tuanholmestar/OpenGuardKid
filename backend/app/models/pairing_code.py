"""SQLAlchemy model for one-time device pairing codes."""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import CheckConstraint, ForeignKey, Index, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.app.core.database import Base
from backend.app.models.types import UTCDateTime, utc_now

if TYPE_CHECKING:
    from backend.app.models.child import Child
    from backend.app.models.parent import Parent


class PairingCode(Base):
    """Hashed one-time pairing code bound to a parent and target child profile."""

    __tablename__ = "pairing_codes"
    __table_args__ = (
        UniqueConstraint("code_hash", name="uq_pairing_codes_code_hash"),
        CheckConstraint("failed_attempts >= 0", name="ck_pairing_codes_failed_nonneg"),
        CheckConstraint("max_attempts >= 1", name="ck_pairing_codes_max_pos"),
        Index("ix_pairing_codes_parent_child", "parent_id", "child_id"),
        Index("ix_pairing_codes_expires_at", "expires_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    parent_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("parents.id", ondelete="CASCADE"), nullable=False
    )
    child_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("children.id", ondelete="CASCADE"), nullable=False
    )
    # Stores HMAC-SHA256 digest (using server pepper outside DB), never the raw 8-char code.
    code_hash: Mapped[str] = mapped_column(String(128), nullable=False)
    device_name: Mapped[str] = mapped_column(String(100), nullable=False)
    failed_attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    max_attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=5)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    used_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now)

    parent: Mapped[Parent] = relationship("Parent", back_populates="pairing_codes")
    child: Mapped[Child] = relationship("Child", back_populates="pairing_codes")
