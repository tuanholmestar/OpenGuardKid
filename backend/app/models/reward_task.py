"""SQLAlchemy model for Reward Tasks (F1)."""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import CheckConstraint, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.app.core.database import Base
from backend.app.models.types import UTCDateTime, utc_now

if TYPE_CHECKING:
    from backend.app.models.child import Child
    from backend.app.models.parent import Parent


class RewardTask(Base):
    """Parent-assigned task that awards bonus screen-time minutes upon approval."""

    __tablename__ = "reward_tasks"
    __table_args__ = (
        CheckConstraint(
            "reward_minutes >= 5 AND reward_minutes <= 120",
            name="ck_reward_tasks_minutes_range",
        ),
        CheckConstraint(
            "status IN ('assigned', 'submitted', 'approved', 'rejected')",
            name="ck_reward_tasks_status_valid",
        ),
        Index("ix_reward_tasks_child_id", "child_id"),
        Index("ix_reward_tasks_parent_id", "parent_id"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    child_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("children.id", ondelete="CASCADE"), nullable=False
    )
    parent_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("parents.id", ondelete="CASCADE"), nullable=False
    )
    title: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    reward_minutes: Mapped[int] = mapped_column(Integer, nullable=False)
    due_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="assigned", server_default="assigned"
    )
    child_note: Mapped[str | None] = mapped_column(String(500), nullable=True)
    parent_note: Mapped[str | None] = mapped_column(String(500), nullable=True)
    submitted_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    resolved_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    credited_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime(), nullable=False, default=utc_now, onupdate=utc_now
    )

    child: Mapped[Child] = relationship("Child", back_populates="reward_tasks")
    parent: Mapped[Parent] = relationship("Parent", back_populates="reward_tasks")
