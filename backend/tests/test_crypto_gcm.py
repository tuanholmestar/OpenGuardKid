import base64
import os

import pytest

from backend.app.core.crypto import (
    EncryptionKeyError,
    decrypt_sensitive,
    encrypt_sensitive,
)


def test_aes_gcm_roundtrip_and_random_nonce(monkeypatch):
    key = base64.urlsafe_b64encode(os.urandom(32)).decode("ascii")
    monkeypatch.setenv("OGK_AES_GCM_KEY", key)

    first = encrypt_sensitive("top secret", associated_data="totp")
    second = encrypt_sensitive("top secret", associated_data="totp")

    assert first.startswith("v1:")
    assert first != second
    assert decrypt_sensitive(first, associated_data="totp") == "top secret"
    assert decrypt_sensitive(second, associated_data="totp") == "top secret"


def test_aes_gcm_rejects_wrong_aad_or_tampering(monkeypatch):
    monkeypatch.setenv(
        "OGK_AES_GCM_KEY",
        base64.urlsafe_b64encode(os.urandom(32)).decode("ascii"),
    )
    ciphertext = encrypt_sensitive("secret", associated_data="totp")

    with pytest.raises(Exception):
        decrypt_sensitive(ciphertext, associated_data="other")

    # Reliably corrupt a byte in the encrypted/tag portion (after the 12-byte nonce).
    payload = ciphertext[3:]
    padded = payload + "=" * (-len(payload) % 4)
    raw = bytearray(base64.urlsafe_b64decode(padded))
    # Flip a bit in the ciphertext/tag region (byte index 13+, skipping the 12-byte nonce).
    raw[13] ^= 0x01
    tampered = "v1:" + base64.urlsafe_b64encode(bytes(raw)).decode("ascii").rstrip("=")

    with pytest.raises(Exception):
        decrypt_sensitive(tampered, associated_data="totp")


def test_aes_gcm_requires_configured_key(monkeypatch):
    monkeypatch.delenv("OGK_AES_GCM_KEY", raising=False)
    with pytest.raises(EncryptionKeyError):
        encrypt_sensitive("secret")
