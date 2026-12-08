"""SQLAlchemy model for child access/override requests."""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import CheckConstraint, ForeignKey, Index, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.app.core.database import Base
from backend.app.models.types import UTCDateTime, utc_now

if TYPE_CHECKING:
    from backend.app.models.child import Child
    from backend.app.models.device import Device
    from backend.app.models.parent import Parent


class AccessRequest(Base):
    """Child-initiated request for extra time or false-positive domain review."""

    __tablename__ = "access_requests"
    __table_args__ = (
        CheckConstraint(
            "request_type IN ('extra_time', 'false_positive')",
            name="ck_access_requests_type_valid",
        ),
        CheckConstraint(
            "status IN ('pending', 'approved', 'rejected')",
            name="ck_access_requests_status_valid",
        ),
        Index("ix_access_requests_child_status", "child_id", "status"),
        Index("ix_access_requests_device_id", "device_id"),
        Index("ix_access_requests_created_at", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    child_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("children.id", ondelete="CASCADE"), nullable=False
    )
    device_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("devices.id", ondelete="CASCADE"), nullable=False
    )
    request_type: Mapped[str] = mapped_column(String(32), nullable=False)
    requested_value: Mapped[str] = mapped_column(String(120), nullable=False)
    reason: Mapped[str] = mapped_column(String(500), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending")
    parent_reply: Mapped[str | None] = mapped_column(String(500), nullable=True)
    handled_by: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("parents.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now)
    resolved_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)

    child: Mapped[Child] = relationship("Child", back_populates="access_requests")
    device: Mapped[Device] = relationship("Device", back_populates="access_requests")
    handler: Mapped[Parent | None] = relationship("Parent", back_populates="handled_requests")
