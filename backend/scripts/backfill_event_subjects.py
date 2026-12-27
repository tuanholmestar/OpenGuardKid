"""Backfill event subject encryption from plaintext ``events.subject``.

Defaults to DRY RUN. Use ``--apply`` to modify data.

Safety properties:
- Idempotent: rows already encrypted (subject_encrypted + subject_blind_index
  both present) are skipped, so re-running / resuming is safe.
- Verifies each row after encryption (decrypt round-trip + blind-index match)
  before counting it as applied.
- Reports counts only — never prints sensitive subject values.
- Does NOT delete plaintext ``subject``. Plaintext is retained so a rollback or
  an interrupted backfill remains recoverable; a separate, explicit removal
  step (documented in the audit report) drops it only after all rows are
  encrypted and verified.

Never run ``--apply`` against a real/shared database without a backup. Use an
isolated test database for validation.
"""

from __future__ import annotations

import argparse
import os
import sys

# Make the ``backend`` package importable when run as a standalone script.
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from sqlalchemy import create_engine, select, update

from backend.app.models import Event
from backend.app.services.event_subject_crypto import (
    decrypt_subject,
    encrypt_subject,
    subject_blind_index,
)


def main() -> int:
    parser = argparse.ArgumentParser(description="Backfill event subject encryption (dry-run by default).")
    parser.add_argument("--apply", action="store_true", help="Commit changes (omit to dry-run).")
    parser.add_argument("--database-url", default=os.getenv("DATABASE_URL", "sqlite:///./data/app.db"))
    parser.add_argument("--batch-size", type=int, default=200)
    args = parser.parse_args()

    engine = create_engine(args.database_url)
    inspected = already = eligible = applied = verified = failed = 0

    with engine.begin() as conn:
        # Materialize rows first (do not stream while updating the same connection).
        rows = conn.execute(
            select(Event.id, Event.subject, Event.subject_encrypted, Event.subject_blind_index).where(
                Event.subject.isnot(None)
            )
        ).all()

        for row in rows:
            inspected += 1
            if row.subject is None or not str(row.subject).strip():
                continue
            if row.subject_encrypted and row.subject_blind_index:
                already += 1
                continue
            eligible += 1

            if not args.apply:
                continue

            subject = str(row.subject).strip()
            ct = encrypt_subject(subject)
            idx = subject_blind_index(subject)
            # Verify round-trip and blind-index determinism before persisting.
            if decrypt_subject(ct) != subject or idx != subject_blind_index(subject):
                failed += 1
                continue
            conn.execute(
                update(Event)
                .where(Event.id == row.id)
                .values(subject_encrypted=ct, subject_blind_index=idx)
            )
            applied += 1
            verified += 1

    mode = "APPLIED" if args.apply else "DRY-RUN"
    print(
        f"[{mode}] inspected={inspected} already_encrypted={already} "
        f"eligible={eligible} applied={applied} verified={verified} failed={failed}"
    )
    if not args.apply:
        print("dry-run: no changes made; re-run with --apply to commit")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())