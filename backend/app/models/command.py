"""SQLAlchemy model for device commands issued by Parent and acknowledged by Agent."""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import CheckConstraint, ForeignKey, Index, Integer, JSON, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.app.core.database import Base
from backend.app.models.types import UTCDateTime, utc_now

if TYPE_CHECKING:
    from backend.app.models.device import Device


class Command(Base):
    """Command issued by a Parent for a device, delivered via Agent heartbeat polling."""

    __tablename__ = "commands"
    __table_args__ = (
        CheckConstraint(
            "command_type IN ('lock', 'unlock', 'bonus_15m', 'pause_2h', 'wipe_cache')",
            name="ck_commands_command_type_valid",
        ),
        CheckConstraint(
            "status IN ('pending', 'acknowledged', 'expired', 'rejected')",
            name="ck_commands_status_valid",
        ),
        Index("ix_commands_device_status", "device_id", "status"),
        Index("ix_commands_created_at", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    device_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("devices.id", ondelete="CASCADE"), nullable=False
    )
    command_type: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending")
    parameters_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    issued_by: Mapped[str | None] = mapped_column(
        String(64), nullable=True
    )  # parent id who issued the command
    expires_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    acknowledged_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now)

    device: Mapped["Device"] = relationship("Device", back_populates="commands")
