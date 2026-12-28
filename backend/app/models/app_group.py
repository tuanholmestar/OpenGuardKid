"""SQLAlchemy models for per-child App Group Budgets (F1)."""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.app.core.database import Base
from backend.app.models.types import UTCDateTime, utc_now

if TYPE_CHECKING:
    from backend.app.models.child import Child


class AppGroup(Base):
    """Per-child application group with an optional independent daily time budget."""

    __tablename__ = "app_groups"
    __table_args__ = (
        CheckConstraint(
            "daily_limit_min IS NULL OR (daily_limit_min >= 5 AND daily_limit_min <= 720)",
            name="ck_app_groups_daily_limit_range",
        ),
        UniqueConstraint("child_id", "name", name="uq_app_groups_child_name"),
        Index("ix_app_groups_child_id", "child_id"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    child_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("children.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    description: Mapped[str | None] = mapped_column(String(255), nullable=True)
    daily_limit_min: Mapped[int | None] = mapped_column(Integer, nullable=True)
    is_archived: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="0"
    )
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime(), nullable=False, default=utc_now, onupdate=utc_now
    )

    child: Mapped[Child] = relationship("Child", back_populates="app_groups")
    items: Mapped[list[AppGroupItem]] = relationship(
        "AppGroupItem", back_populates="group", cascade="all, delete-orphan"
    )


class AppGroupItem(Base):
    """Application membership entry within an AppGroup (unique per child+app)."""

    __tablename__ = "app_group_items"
    __table_args__ = (
        UniqueConstraint("child_id", "app_identifier", name="uq_app_group_items_child_app"),
        Index("ix_app_group_items_group_id", "group_id"),
        Index("ix_app_group_items_child_id", "child_id"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    group_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("app_groups.id", ondelete="CASCADE"), nullable=False
    )
    child_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("children.id", ondelete="CASCADE"), nullable=False
    )
    app_identifier: Mapped[str] = mapped_column(String(128), nullable=False)
    display_name: Mapped[str | None] = mapped_column(String(100), nullable=True)

    group: Mapped[AppGroup] = relationship("AppGroup", back_populates="items")
    child: Mapped[Child] = relationship("Child")
