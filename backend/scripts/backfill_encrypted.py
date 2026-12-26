"""Backfill AES-GCM encrypted columns from legacy plaintext data.

Task A: One-time migration helper to encrypt existing plaintext fields
(children.name/age, audit_logs.old_value/new_value) into the new encrypted
columns. Safe to run multiple times: rows that already have encrypted data
are skipped. The encryption key (OGK_AES_GCM_KEY) is read from the environment
and is never logged or stored.

Usage (after applying migration i9k2l3m4n5o6):
    export OGK_AES_GCM_KEY="<base64 key>"
    python -m backend.scripts.backfill_encrypted --database-url <url>

Options:
    --dry-run   Report counts without modifying data.
    --batch N   Commit every N rows (default 500).
"""

from __future__ import annotations

import argparse
import os
import sys
from typing import Optional

from sqlalchemy import create_engine, select, or_, and_
from sqlalchemy.orm import Session, sessionmaker

from backend.app.core.crypto import encrypt_sensitive, EncryptionKeyError
from backend.app.models import Child, AuditLog


def _backfill_children(session: Session, batch_size: int, dry_run: bool) -> tuple[int, int]:
    """Backfill encrypted name/age for children. Returns (updated, skipped)."""
    updated = 0
    skipped = 0
    stmt = select(Child).where(
        or_(
            and_(
                Child.name.isnot(None),
                Child.name != "",
                Child.name_encrypted.is_(None),
            ),
            and_(
                Child.age.isnot(None),
                Child.age_encrypted.is_(None),
            ),
        )
    )
    # Execute in batches
    offset = 0
    while True:
        rows = session.execute(stmt.offset(offset).limit(batch_size)).scalars().all()
        if not rows:
            break
        offset += len(rows)
        if dry_run:
            updated += len(rows)
            continue
        for child in rows:
            if child.name is not None and child.name != "" and child.name_encrypted is None:
                child.name_encrypted = encrypt_sensitive(child.name)
            if child.age is not None and child.age_encrypted is None:
                child.age_encrypted = encrypt_sensitive(str(child.age))
            updated += 1
        session.commit()
    return updated, skipped


def _backfill_audit_logs(session: Session, batch_size: int, dry_run: bool) -> tuple[int, int]:
    """Backfill encrypted old_value/new_value for audit logs. Returns (updated, skipped)."""
    updated = 0
    stmt = select(AuditLog).where(
        or_(
            and_(
                AuditLog.old_value.isnot(None),
                AuditLog.old_value_encrypted.is_(None),
            ),
            and_(
                AuditLog.new_value.isnot(None),
                AuditLog.new_value_encrypted.is_(None),
            ),
        )
    )
    offset = 0
    while True:
        rows = session.execute(stmt.offset(offset).limit(batch_size)).scalars().all()
        if not rows:
            break
        offset += len(rows)
        if dry_run:
            updated += len(rows)
            continue
        for log in rows:
            if log.old_value is not None and log.old_value_encrypted is None:
                log.old_value_encrypted = encrypt_sensitive(log.old_value)
            if log.new_value is not None and log.new_value_encrypted is None:
                log.new_value_encrypted = encrypt_sensitive(log.new_value)
            updated += 1
        session.commit()
    return updated, 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Backfill AES-GCM encrypted columns")
    parser.add_argument("--database-url", default=os.getenv("DATABASE_URL", "sqlite:///data/openguard_kids.db"))
    parser.add_argument("--dry-run", action="store_true", help="Report counts without modifying data")
    parser.add_argument("--batch", type=int, default=500, help="Commit batch size (default 500)")
    args = parser.parse_args()

    # Validate key presence early
    try:
        encrypt_sensitive("__key_check__")
    except EncryptionKeyError as exc:
        print(f"[backfill] ERROR: {exc}", file=sys.stderr)
        return 1

    engine = create_engine(args.database_url)
    SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)

    try:
        with SessionLocal() as session:
            if args.dry_run:
                # Count rows that need backfill
                child_count = session.execute(
                    select(Child).where(
                        or_(
                            and_(
                                Child.name.isnot(None),
                                Child.name != "",
                                Child.name_encrypted.is_(None),
                            ),
                            and_(
                                Child.age.isnot(None),
                                Child.age_encrypted.is_(None),
                            ),
                        )
                    )
                ).scalars().all()
                log_count = session.execute(
                    select(AuditLog).where(
                        or_(
                            and_(
                                AuditLog.old_value.isnot(None),
                                AuditLog.old_value_encrypted.is_(None),
                            ),
                            and_(
                                AuditLog.new_value.isnot(None),
                                AuditLog.new_value_encrypted.is_(None),
                            ),
                        )
                    )
                ).scalars().all()
                print(f"[backfill] DRY RUN: {len(child_count)} child rows need backfill")
                print(f"[backfill] DRY RUN: {len(log_count)} audit log rows need backfill")
                return 0

            updated_children, _ = _backfill_children(session, args.batch, dry_run=False)
            print(f"[backfill] children rows updated: {updated_children}")

            updated_logs, _ = _backfill_audit_logs(session, args.batch, dry_run=False)
            print(f"[backfill] audit_log rows updated: {updated_logs}")

            print("[backfill] Done.")
            return 0
    except Exception as exc:
        print(f"[backfill] ERROR: {exc}", file=sys.stderr)
        return 1
    finally:
        engine.dispose()


if __name__ == "__main__":
    sys.exit(main())
