"""Event subject encryption and blind-index helpers (foundation only)."""

from __future__ import annotations

import hashlib
import hmac
import os

from backend.app.core.crypto import decrypt_sensitive, encrypt_sensitive


def _encryption_key_present() -> bool:
    return bool(os.getenv("OGK_AES_GCM_KEY", "").strip())


def encrypt_subject(subject: str) -> str:
    if not _encryption_key_present():
        raise ValueError("OGK_AES_GCM_KEY is required for event subject encryption")
    return encrypt_sensitive(subject, associated_data="event.subject")


def decrypt_subject(ciphertext: str) -> str:
    if not ciphertext:
        raise ValueError("Encrypted event subject is required")
    return decrypt_sensitive(ciphertext, associated_data="event.subject")


def _blind_index_key() -> bytes:
    raw = os.getenv("OGK_EVENT_SUBJECT_BLIND_INDEX_KEY", "").strip()
    if not raw:
        raise ValueError("OGK_EVENT_SUBJECT_BLIND_INDEX_KEY is required")
    if len(raw) < 32:
        raise ValueError("OGK_EVENT_SUBJECT_BLIND_INDEX_KEY must be at least 32 characters")
    return raw.encode("utf-8")


def normalize_subject(subject: str) -> str:
    return subject.strip()


def subject_blind_index(subject: str) -> str:
    key = _blind_index_key()
    normalized = normalize_subject(subject)
    return hmac.new(key, normalized.encode("utf-8"), hashlib.sha256).hexdigest() 