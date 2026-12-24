"""SQLAlchemy model for immutable versioned child usage policies."""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import Boolean, CheckConstraint, ForeignKey, Index, Integer, JSON, String, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column, relationship, validates

from backend.app.core.database import Base
from backend.app.models.types import UTCDateTime, utc_now
from backend.app.models.validators import (
    validate_app_rules_json,
    validate_blocked_web_categories_json,
    validate_domains_json,
    validate_group_limits_json,
    validate_schedule_matrix_json,
)

if TYPE_CHECKING:
    from backend.app.models.child import Child
    from backend.app.models.event import Event
    from backend.app.models.parent import Parent


class Policy(Base):
    """Immutable versioned policy snapshot governing a child's schedule and filters."""

    __tablename__ = "policies"
    __table_args__ = (
        UniqueConstraint("child_id", "version", name="uq_policies_child_version"),
        Index(
            "uq_policies_active_per_child",
            "child_id",
            unique=True,
            sqlite_where=text("is_active = 1"),
        ),
        Index("ix_policies_child_active", "child_id", "is_active"),
        CheckConstraint("version >= 1", name="ck_policies_version_pos"),
        CheckConstraint(
            "weekday_limit_min >= 15 AND weekday_limit_min <= 720",
            name="ck_policies_weekday_range",
        ),
        CheckConstraint(
            "weekend_limit_min >= 15 AND weekend_limit_min <= 720",
            name="ck_policies_weekend_range",
        ),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    child_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("children.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False, default="Default Policy")
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    weekday_limit_min: Mapped[int] = mapped_column(Integer, nullable=False, default=90)
    weekend_limit_min: Mapped[int] = mapped_column(Integer, nullable=False, default=150)
    group_limits_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    schedule_matrix_json: Mapped[list[list[int]]] = mapped_column(JSON, nullable=False, default=list)
    app_rules_json: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    blocked_web_categories_json: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    safe_search_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    blocked_domains_json: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    allowed_domains_json: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    created_by_parent_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("parents.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now)

    child: Mapped[Child] = relationship("Child", back_populates="policies")
    created_by_parent: Mapped[Parent | None] = relationship(
        "Parent", back_populates="created_policies"
    )
    events: Mapped[list[Event]] = relationship("Event", back_populates="policy")

    @validates("group_limits_json")
    def validate_group_limits(self, _key: str, value: Any) -> dict[str, Any]:
        return validate_group_limits_json(value)

    @validates("schedule_matrix_json")
    def validate_schedule_matrix(self, _key: str, value: Any) -> list[list[int]]:
        return validate_schedule_matrix_json(value)

    @validates("app_rules_json")
    def validate_app_rules(self, _key: str, value: Any) -> list[dict[str, Any]]:
        return validate_app_rules_json(value)

    @validates("blocked_web_categories_json")
    def validate_blocked_web_categories(self, _key: str, value: Any) -> list[str]:
        return validate_blocked_web_categories_json(value)

    @validates("blocked_domains_json")
    def validate_blocked_domains(self, _key: str, value: Any) -> list[str]:
        return validate_domains_json(value)

    @validates("allowed_domains_json")
    def validate_allowed_domains(self, _key: str, value: Any) -> list[str]:
        return validate_domains_json(value)
