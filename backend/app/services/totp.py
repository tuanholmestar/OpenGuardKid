"""Pure-stdlib RFC 6238 TOTP 2FA and single-use recovery code service (F5)."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import struct
import time
from urllib.parse import quote, urlencode

from backend.app.core.config import PAIRING_PEPPER

TOTP_PERIOD_SECONDS = 30
TOTP_DIGITS = 6
TOTP_STEP_WINDOW = 1
RECOVERY_CODE_COUNT = 8
_RECOVERY_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def generate_totp_secret(num_bytes: int = 20) -> str:
    """Generate a cryptographically secure Base32-encoded TOTP secret (RFC 4648, no padding)."""
    raw = secrets.token_bytes(num_bytes)
    return base64.b32encode(raw).decode("ascii").rstrip("=")


def _decode_base32_secret(secret: str) -> bytes:
    cleaned = secret.strip().replace(" ", "").upper()
    pad_len = (-len(cleaned)) % 8
    return base64.b32decode(cleaned + ("=" * pad_len), casefold=True)


def build_otpauth_uri(
    secret: str,
    account_name: str,
    issuer: str = "OpenGuard Kids",
) -> str:
    """Build an ``otpauth://totp/...`` URI compatible with standard authenticator apps."""
    label = quote(f"{issuer}:{account_name}", safe=":")
    query = urlencode(
        {
            "secret": secret,
            "issuer": issuer,
            "algorithm": "SHA1",
            "digits": str(TOTP_DIGITS),
            "period": str(TOTP_PERIOD_SECONDS),
        }
    )
    return f"otpauth://totp/{label}?{query}"


def generate_totp_code(
    secret: str,
    *,
    for_time: float | None = None,
    step: int | None = None,
) -> str:
    """Compute a 6-digit RFC 6238 TOTP code (SHA-1, 30s period)."""
    key = _decode_base32_secret(secret)
    if step is None:
        ts = time.time() if for_time is None else float(for_time)
        counter = int(ts // TOTP_PERIOD_SECONDS)
    else:
        counter = int(step)

    msg = struct.pack(">Q", counter)
    digest = hmac.new(key, msg, hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    code_int = (struct.unpack(">I", digest[offset : offset + 4])[0] & 0x7FFFFFFF) % (
        10**TOTP_DIGITS
    )
    return f"{code_int:0{TOTP_DIGITS}d}"


def verify_totp_code(
    secret: str,
    code: str,
    last_used_step: int | None = None,
    *,
    for_time: float | None = None,
    window: int = TOTP_STEP_WINDOW,
) -> int | None:
    """Verify a 6-digit TOTP code within ±``window`` steps with strict anti-replay.

    Returns the matched integer ``time_step`` if valid and strictly greater than
    ``last_used_step``; otherwise returns ``None``.
    """
    if not isinstance(code, str):
        return None
    cleaned = code.strip()
    if len(cleaned) != TOTP_DIGITS or not cleaned.isascii() or not cleaned.isdigit():
        return None

    ts = time.time() if for_time is None else float(for_time)
    current_step = int(ts // TOTP_PERIOD_SECONDS)

    try:
        _decode_base32_secret(secret)
    except Exception:
        return None

    for offset in range(-window, window + 1):
        candidate_step = current_step + offset
        if candidate_step < 0:
            continue
        if last_used_step is not None and candidate_step <= last_used_step:
            continue
        expected = generate_totp_code(secret, step=candidate_step)
        if hmac.compare_digest(expected, cleaned):
            return candidate_step

    return None


def generate_recovery_codes(count: int = RECOVERY_CODE_COUNT) -> list[str]:
    """Generate ``count`` human-readable single-use recovery codes (``XXXX-XXXX``)."""
    codes: list[str] = []
    seen: set[str] = set()
    while len(codes) < count:
        left = "".join(secrets.choice(_RECOVERY_ALPHABET) for _ in range(4))
        right = "".join(secrets.choice(_RECOVERY_ALPHABET) for _ in range(4))
        code = f"{left}-{right}"
        if code not in seen:
            seen.add(code)
            codes.append(code)
    return codes


def normalize_recovery_code(code: str) -> str:
    """Normalize recovery code by stripping whitespace/hyphens and uppercasing."""
    return code.strip().replace("-", "").replace(" ", "").upper()


def hash_recovery_code(code: str) -> str:
    """Compute an HMAC-SHA256 hash of a recovery code keyed with ``PAIRING_PEPPER``."""
    normalized = normalize_recovery_code(code)
    return hmac.new(
        PAIRING_PEPPER.encode("utf-8"),
        f"totp-recovery:{normalized}".encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


def hash_recovery_codes_json(codes: list[str]) -> str:
    """Hash a list of plaintext recovery codes and serialize hashes as JSON."""
    return json.dumps([hash_recovery_code(c) for c in codes])


def count_remaining_recovery_codes(hashes_json: str | None) -> int:
    """Count remaining unused recovery code hashes stored in JSON."""
    if not hashes_json:
        return 0
    try:
        parsed = json.loads(hashes_json)
        if isinstance(parsed, list):
            return len(parsed)
    except (ValueError, TypeError):
        pass
    return 0


def verify_and_consume_recovery_code(
    code: str,
    hashes_json: str | None,
) -> tuple[bool, str | None]:
    """Verify a single-use recovery code against stored HMAC-SHA256 hashes.

    If valid, removes the matched hash and returns ``(True, updated_hashes_json)``.
    Otherwise returns ``(False, hashes_json)``.
    """
    if not code or not hashes_json:
        return False, hashes_json

    normalized = normalize_recovery_code(code)
    if len(normalized) != 8 or not normalized.isalnum():
        return False, hashes_json

    try:
        stored_hashes = json.loads(hashes_json)
    except (ValueError, TypeError):
        return False, hashes_json

    if not isinstance(stored_hashes, list) or not stored_hashes:
        return False, hashes_json

    candidate_hash = hash_recovery_code(code)
    matched_idx: int | None = None
    for idx, stored in enumerate(stored_hashes):
        if isinstance(stored, str) and hmac.compare_digest(stored, candidate_hash):
            if matched_idx is None:
                matched_idx = idx

    if matched_idx is None:
        return False, hashes_json

    remaining = [h for i, h in enumerate(stored_hashes) if i != matched_idx]
    return True, json.dumps(remaining)
