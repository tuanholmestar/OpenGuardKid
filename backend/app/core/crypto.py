"""Versioned AES-GCM utilities for truly sensitive application fields."""

from __future__ import annotations

import base64
import os
from typing import Optional

from cryptography.hazmat.primitives.ciphers.aead import AESGCM


class EncryptionKeyError(ValueError):
    pass


def _load_key() -> bytes:
    raw = os.getenv("OGK_AES_GCM_KEY", "").strip()
    if not raw:
        raise EncryptionKeyError("OGK_AES_GCM_KEY is required for AES-GCM encryption")
    try:
        key = base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4))
    except Exception as exc:
        raise EncryptionKeyError("OGK_AES_GCM_KEY is not valid base64") from exc
    if len(key) not in (16, 24, 32):
        raise EncryptionKeyError("OGK_AES_GCM_KEY must encode 16, 24, or 32 bytes")
    return key


def encrypt_sensitive(plaintext: str, *, associated_data: Optional[str] = None) -> str:
    key = _load_key()
    nonce = os.urandom(12)
    aad = associated_data.encode("utf-8") if associated_data else None
    ciphertext = AESGCM(key).encrypt(nonce, plaintext.encode("utf-8"), aad)
    payload = base64.urlsafe_b64encode(nonce + ciphertext).decode("ascii").rstrip("=")
    return f"v1:{payload}"


def decrypt_sensitive(ciphertext: str, *, associated_data: Optional[str] = None) -> str:
    if not ciphertext.startswith("v1:"):
        raise EncryptionKeyError("Unsupported AES-GCM ciphertext version")
    payload = ciphertext[3:]
    try:
        raw = base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4))
    except Exception as exc:
        raise EncryptionKeyError("Malformed AES-GCM ciphertext") from exc
    if len(raw) < 28:
        raise EncryptionKeyError("Malformed AES-GCM ciphertext")
    key = _load_key()
    nonce, encrypted = raw[:12], raw[12:]
    aad = associated_data.encode("utf-8") if associated_data else None
    plaintext = AESGCM(key).decrypt(nonce, encrypted, aad)
    return plaintext.decode("utf-8")
