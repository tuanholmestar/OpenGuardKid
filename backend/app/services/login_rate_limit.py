"""Persistent IP-based login rate limiting service.

The counter is advanced with a single atomic UPDATE ... WHERE so concurrent
requests for the same IP cannot lose increments. The statement only matches a
row when the window is expired (reset) or the count is below the limit.
"""

import hashlib
import hmac
from datetime import datetime, timedelta, timezone

from sqlalchemy import case, insert, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.app.core.config import IP_HASH_SECRET, LOGIN_RATE_LIMIT_MAX_ATTEMPTS, LOGIN_RATE_LIMIT_WINDOW_SECONDS
from backend.app.models.login_rate_limit import LoginRateLimit


def hash_ip(ip: str) -> str:
    return hmac.new(IP_HASH_SECRET.encode(), ip.encode(), hashlib.sha256).hexdigest()


def _blocked_retry_after(window_start: datetime, now: datetime) -> int:
    if window_start.tzinfo is None:
        window_start = window_start.replace(tzinfo=timezone.utc)
    retry = int(
        (window_start + timedelta(seconds=LOGIN_RATE_LIMIT_WINDOW_SECONDS) - now).total_seconds()
    )
    return max(retry, 1)


def check_and_increment(db: Session, ip: str):
    """Atomically count one attempt for ``ip``.

    Returns ``(allowed, retry_after_seconds)``. ``allowed`` is True only when
    the request was counted (or the window expired and was reset). This uses a
    single database UPDATE that is guarded by the limit and window so that
    concurrent writers cannot lose increments or exceed the limit.
    """
    now = datetime.now(timezone.utc)
    window_start = now - timedelta(seconds=LOGIN_RATE_LIMIT_WINDOW_SECONDS)
    ip_hash = hash_ip(ip)

    stmt = (
        update(LoginRateLimit)
        .where(
            LoginRateLimit.ip_hash == ip_hash,
            or_(
                LoginRateLimit.window_start < window_start,
                LoginRateLimit.count < LOGIN_RATE_LIMIT_MAX_ATTEMPTS,
            ),
        )
        .values(
            count=case(
                (LoginRateLimit.window_start < window_start, 1),
                else_=LoginRateLimit.count + 1,
            ),
            window_start=case(
                (LoginRateLimit.window_start < window_start, now),
                else_=LoginRateLimit.window_start,
            ),
            updated_at=now,
        )
    )
    result = db.execute(stmt)
    if result.rowcount == 1:
        return True, 0

    # No row was updated. Either the row does not exist (insert it) or the
    # existing row is blocked (window active and count >= limit).
    existing = db.scalars(
        select(LoginRateLimit).where(LoginRateLimit.ip_hash == ip_hash)
    ).first()

    if existing is None:
        try:
            with db.begin_nested():
                db.execute(
                    insert(LoginRateLimit).values(
                        ip_hash=ip_hash,
                        window_start=now,
                        count=1,
                        updated_at=now,
                    )
                )
            return True, 0
        except IntegrityError:
            # Another concurrent request inserted the row between our UPDATE
            # and INSERT. Roll back only this savepoint and retry the atomic
            # increment; the row now exists.
            result = db.execute(stmt)
            if result.rowcount == 1:
                return True, 0
            existing = db.scalars(
                select(LoginRateLimit).where(LoginRateLimit.ip_hash == ip_hash)
            ).first()

    if existing is None:
        # Extremely rare (row deleted after our select); allow and let the
        # caller's transaction persist the increment on retry by inserting.
        db.add(
            LoginRateLimit(
                ip_hash=ip_hash,
                window_start=now,
                count=1,
                updated_at=now,
            )
        )
        db.flush()
        return True, 0

    return False, _blocked_retry_after(existing.window_start, now)