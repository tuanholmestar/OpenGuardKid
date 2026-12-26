"""SQLAlchemy model for transparent bidirectional audit logs."""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import CheckConstraint, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.app.core.database import Base
from backend.app.models.types import UTCDateTime, utc_now

if TYPE_CHECKING:
    from backend.app.models.parent import Parent


class AuditLog(Base):
    """Immutable audit trail of policy, command, auth, and deletion actions."""

    __tablename__ = "audit_logs"
    __table_args__ = (
        CheckConstraint("length(trim(actor)) > 0", name="ck_audit_logs_actor_nonempty"),
        CheckConstraint("length(trim(action)) > 0", name="ck_audit_logs_action_nonempty"),
        Index("ix_audit_logs_parent_created", "parent_id", "created_at"),
        Index("ix_audit_logs_child_id", "child_id"),
        Index("ix_audit_logs_action", "action"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    parent_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("parents.id", ondelete="SET NULL"), nullable=True
    )
    # Soft reference to preserve audit history even if a child profile is deleted.
    child_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    actor: Mapped[str] = mapped_column(String(120), nullable=False)
    action: Mapped[str] = mapped_column(String(64), nullable=False)
    target_type: Mapped[str | None] = mapped_column(String(40), nullable=True)
    target_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    # AES-GCM encrypted versions of old_value/new_value (Task A: at-rest field encryption).
    # Encrypted columns take precedence over plaintext old_value/new_value when populated.
    old_value: Mapped[str | None] = mapped_column(Text, nullable=True)
    new_value: Mapped[str | None] = mapped_column(Text, nullable=True)
    old_value_encrypted: Mapped[str | None] = mapped_column(Text, nullable=True)
    new_value_encrypted: Mapped[str | None] = mapped_column(Text, nullable=True)
    ip_address: Mapped[str | None] = mapped_column(String(45), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now)

    parent: Mapped[Parent | None] = relationship("Parent", back_populates="audit_logs")
