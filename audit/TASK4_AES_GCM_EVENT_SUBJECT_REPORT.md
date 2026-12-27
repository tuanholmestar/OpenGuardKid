# TASK 4 FINAL VALIDATION REPORT — AES-256-GCM Event Subject at Rest

## Scope
Encrypt `events.subject` at rest with AES-256-GCM using a separate HMAC-SHA256 blind index for
authorized grouping/idempotency, while preserving retrieval, reports, and safe legacy migration/backfill.

## Implementation
- `backend/services/event_subject_crypto.py`: `encrypt_subject` / `decrypt_subject` / `subject_blind_index`.
  - AES-256-GCM, random 96-bit nonce per operation, base64url payload `v1:<iv>:<ct>:<tag>`.
  - Blind index = HMAC-SHA256(blind_key, subject) hex; deterministic for equality/grouping, not reversible.
  - Fails closed: missing/invalid `OGK_AES_GCM_KEY` or `OGK_EVENT_SUBJECT_BLIND_INDEX_KEY` raises in production;
    no plaintext fallback. Separate keys (never reused).
- `backend/app/models/event.py`: nullable `subject` plus `subject_encrypted` and `subject_blind_index`;
  `@validates("subject")` auto-encrypts on ORM insert/update (so direct ORM writes are also encrypted);
  `decrypted_subject()` helper. Check relaxed to `subject IS NULL OR length(trim(subject)) > 0`.
- `backend/app/api/events.py`: `_event_to_response` decrypts subject on read; ingest/batch idempotency and
  content-equality use the blind index (legacy plaintext fallback only when blind index is NULL); audit log
  `new_value` stores the blind index, not plaintext.
- `backend/app/api/reports.py`: `top_apps` / `top_domains` group by blind index, decrypt a representative per
  group for labels; NULL blind-index rows stay as separate single-row groups (never merged).
- `backend/scripts/backfill_event_subjects.py`: dry-run by default; `--apply` required; idempotent/resumable;
  verifies decrypt+re-index round-trip before persisting; counts-only output; retains legacy plaintext until
  verified; no full URLs logged.

## Migration
- `backend/alembic/versions/k2l3m4n5o6p7_relax_event_subject_nullable.py`: relaxes `events.subject` NOT NULL,
  adds blind-index foundation check. Symmetric upgrade/downgrade. Head: `k2l3m4n5o6p7_relax_event_subject_nullable`.
- Foundation migration `k1l2m3n4o5p6_add_event_subject_encryption_foundation.py` adds encrypted/index columns.

## Tests
- New `backend/tests/test_event_subject_encryption.py` (10 tests): round-trip, distinct nonces, tamper
  rejection, wrong-key rejection, missing-prod-key fail closed, blind-index determinism + key separation,
  no plaintext persistence, retrieval/ownership (B cannot read A), reports grouping with NULL-index separation,
  backfill dry-run/apply idempotency, migration roundtrip, unauthorized cannot decrypt.
- Updated `test_aes_gcm_persistence.py` (rename), `test_phase1_integration.py` (storage/retention assertions),
  `test_reports_access_requests.py` (blind-index retention), `test_new_migration_roundtrip_isolated`.
- Focused suites: `test_event_subject_encryption` + `test_aes_gcm_persistence` + `test_reports_access_requests`
  + `test_phase1_integration`: 62 passed.
- Full backend suite: 505 passed, 14 failed.

## Pre-existing failures (NOT Task 4, left visible)
- 13 × `tests/test_production_ed25519.py`: `RuntimeError: IP_HASH_SECRET must be set in production environment`
  (fixture/config issue in Task 1/2 scope; small fixture config correction permitted but not applied).
- 1 × `tests/test_security_negative.py::TestDemoSeedScript`: PowerShell `ParserError: AmpersandNotAllowed`
  (demo-seed environment issue, not Task 4).

## Known limitations
- Legacy plaintext is retained in `events.subject` until the backfill `--apply` verifies and the operator
  chooses a later deletion step; new writes are encrypted immediately.
- Reports rely on the blind index; rows created before the blind-index migration with a plaintext subject
  and NULL blind index remain separate single-row groups until backfilled.

## Final status
PASS (Task 4 requirements implemented and verified; only pre-existing non-Task-4 failures remain).