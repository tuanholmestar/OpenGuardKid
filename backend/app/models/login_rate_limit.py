"""SQLAlchemy model for persistent IP-based login rate limiting."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import Index, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from backend.app.core.database import Base
from backend.app.models.types import UTCDateTime, utc_now


class LoginRateLimit(Base):
    """Persistent per-IP login attempt counter."""

    __tablename__ = "login_rate_limits"
    __table_args__ = (
        Index("ix_login_rate_limits_ip_hash", "ip_hash", unique=True),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ip_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    window_start: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now)
    count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now)