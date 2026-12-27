"""SQLAlchemy model for transparent telemetry events."""

from __future__ import annotations

import re
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import (
    CheckConstraint,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship, validates

from backend.app.core.crypto import decrypt_sensitive
from backend.app.core.database import Base
from backend.app.models.types import UTCDateTime, utc_now
from backend.app.services.event_subject_crypto import (
    decrypt_subject,
    encrypt_subject,
    subject_blind_index,
)

if TYPE_CHECKING:
    from backend.app.models.child import Child
    from backend.app.models.device import Device
    from backend.app.models.policy import Policy

EVENT_TYPES: tuple[str, ...] = (
    "app_start",
    "app_stop",
    "domain_query",
    "blocked_app",
    "blocked_domain",
    "quota_warning",
    "locked",
    "unlock_request",
    "override_granted",
)

_EVENT_TYPES_SQL = ", ".join(f"'{event_type}'" for event_type in EVENT_TYPES)

# Rejects full URLs (with scheme, path, query, fragment) but allows app names and bare domains.
# Matches: scheme://..., domain.tld/..., domain.tld?..., domain.tld#...
# Does NOT match: "Chrome", "AC/DC", "C++", "google.com", "sub.domain.com"
_URL_LIKE_PATTERN = re.compile(
    r'^(?:[a-zA-Z][a-zA-Z0-9+.-]*://|[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}(?:[/?#]))'
)


class Event(Base):
    """Telemetry event adhering strictly to the 7-field project Event Schema."""

    __tablename__ = "events"
    __table_args__ = (
        CheckConstraint(f"type IN ({_EVENT_TYPES_SQL})", name="ck_events_type_valid"),
        CheckConstraint("duration_sec >= 0", name="ck_events_duration_nonneg"),
        CheckConstraint(
            "(subject IS NULL OR length(trim(subject)) > 0)",
            name="ck_events_subject_nonempty",
        ),
        Index("ix_events_child_ts", "child_id", "ts"),
        Index("ix_events_device_ts", "device_id", "ts"),
        Index("ix_events_policy_id", "policy_id"),
        Index("ix_events_type", "type"),
        Index("ix_events_subject_blind_index", "subject_blind_index"),
        # Device-scoped partial uniqueness for idempotency keys. Only rows
        # with a non-null idempotency_key participate; events without a key
        # are never considered duplicates of one another. The composite
        # (device_id, idempotency_key) scope prevents one device from ever
        # resolving another device's idempotency key.
        Index(
            "uq_events_device_idempotency_key",
            "device_id",
            "idempotency_key",
            unique=True,
            sqlite_where=text("idempotency_key IS NOT NULL"),
        ),
    )

    # Internal SQLite surrogate primary key; excluded from the 7-field Event API schema.
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)

    ts: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now)
    device_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("devices.id", ondelete="CASCADE"), nullable=False
    )
    child_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("children.id", ondelete="CASCADE"), nullable=False
    )
    type: Mapped[str] = mapped_column(String(32), nullable=False)
    subject: Mapped[str] = mapped_column(String(255), nullable=True)
    # At-rest ciphertext + deterministic blind index for the subject. For new
    # events ``subject`` is NULL and these two columns hold the encrypted value
    # and its HMAC blind index. Legacy rows may still carry plaintext ``subject``
    # with NULL encrypted columns until the backfill/removal runs.
    subject_encrypted: Mapped[str | None] = mapped_column(Text(), nullable=True)
    subject_blind_index: Mapped[str | None] = mapped_column(String(64), nullable=True)
    duration_sec: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    policy_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("policies.id", ondelete="RESTRICT"), nullable=False
    )
    idempotency_key: Mapped[str | None] = mapped_column(
        String(128), nullable=True, index=True
    )

    device: Mapped[Device] = relationship("Device", back_populates="events")
    child: Mapped[Child] = relationship("Child", back_populates="events")
    policy: Mapped[Policy] = relationship("Policy", back_populates="events")

    @validates("type")
    def validate_event_type(self, _key: str, value: str) -> str:
        if value not in EVENT_TYPES:
            raise ValueError(f"Unsupported event type '{value}'. Must be one of: {EVENT_TYPES}.")
        return value

    @validates("subject")
    def validate_subject_privacy(self, _key: str, value: str) -> None:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Event subject must not be empty.")
        if _URL_LIKE_PATTERN.match(cleaned):
            raise ValueError(
                "Event subject must only contain an app name or bare domain, not a full URL."
            )
        # Never persist the plaintext subject. Store ciphertext + blind index and
        # leave the plaintext column NULL. Fails closed if the encryption/blind
        # index keys are missing (no plaintext fallback).
        self.subject_encrypted = encrypt_subject(cleaned)
        self.subject_blind_index = subject_blind_index(cleaned)
        return None


def decrypted_subject(event: "Event") -> str:
    """Return the plaintext subject for an authorized response.

    New events are stored encrypted; decrypt ``subject_encrypted``. Legacy rows
    that still carry a plaintext ``subject`` (NULL encrypted columns, pending
    backfill/removal) fall back to that value explicitly rather than merging
    them with anything else.
    """
    if event.subject_encrypted:
        return decrypt_subject(event.subject_encrypted)
    if event.subject:
        return event.subject
    raise ValueError("Event subject is neither encrypted nor available")
