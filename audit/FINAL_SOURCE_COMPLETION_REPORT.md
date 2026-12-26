# Final Source Completion Report — OpenGuard Kids F5

## 1. Branch and HEAD

- Repository: `tuanholmestar/OpenGuardKid`
- Branch: `feature/requirements-completion`
- Initial HEAD (at start of this pass): `a10922b4` (Merge pull request #5)
- Final HEAD: unchanged (`a10922b4`); no commit/push/merge performed
- All work is uncommitted on the working tree (preserved)

## 2. Changed files (this pass)

### Backend — AES-GCM persistence (Task A)
- `backend/app/models/child.py` — added `name_encrypted`/`age_encrypted`; `name` made nullable
- `backend/app/models/audit_log.py` — added `old_value_encrypted`/`new_value_encrypted`
- `backend/app/api/children.py` — encrypt on write, decrypt-on-read with legacy fallback
- `backend/app/services/audit_log.py` — encrypt old/new values; decrypt-on-read helper
- `backend/app/api/audit_log.py` — decrypt values in response
- `backend/app/api/reports.py` — decrypt child name and audit values; added `_parse_date` restore
- `backend/app/api/pairing.py` — decrypted child name in pairing response
- `backend/alembic/versions/i9k2l3m4n5o6_add_aes_gcm_encrypted_columns.py` (new migration)
- `backend/scripts/backfill_encrypted.py` (new runtime backfill, `--dry-run`)
- `backend/tests/test_aes_gcm_persistence.py` (new, 8 tests)
- `backend/tests/test_migration_aes_gcm.py` (new, 3 migration tests)
- `backend/tests/test_crypto_gcm.py` — fixed flaky tampering test (reliable byte corruption)
- `backend/tests/conftest.py` — set deterministic `OGK_AES_GCM_KEY` for suite
- `backend/.env.example` — documented `OGK_AES_GCM_KEY`

### Windows ACL (Task C)
- `agent/scripts/harden-acl-verify.ps1` (new) — automated ACL verifier (locale-independent SIDs, non-zero exit on FAIL)

### RBAC (Task B) — verified/confirmed
- Route-level ownership already enforced via `get_current_parent` + `get_child_for_parent`/`get_device_for_parent`; `deps.py` admin ownership bypass previously fixed. No new route changes needed this pass (nested `Depends` avoided per constraint).

### Pre-existing from earlier passes (unchanged this pass)
- `agent/core/http_client.py`, `agent/service/pairing.py`, `agent/service/ws_agent_client.py` (refresh/TLS)
- `backend/app/api/deps.py` (admin ownership bypass)
- Various agent/backend/dashboard files from prior passes

## 3. F5 requirement status

| Requirement | Status | Evidence / notes |
|---|---|---|
| Agent token refresh lifecycle (401→refresh→retry, no client clobber, attempt cap) | IMPLEMENTED AND TESTED | `agent/core/http_client.py` independent client + `refresh_attempts` cap; 12 unit tests |
| TLS pinning bound to actual HTTP/WSS connection | IMPLEMENTED AND TESTED | `verify=ssl_context` on httpx client; `ssl=self._ssl_context` on WSS connect; 6 unit tests |
| AES-GCM persistence — children.name/age | IMPLEMENTED AND TESTED | Encrypted at rest on new writes; decrypt-on-read; migration + backfill; 8 persistence tests |
| AES-GCM persistence — audit_logs.old_value/new_value | IMPLEMENTED AND TESTED | Encrypted on write; decrypted on read; same tests |
| AES-GCM migration (no key, backward compatible, rollback) | IMPLEMENTED AND TESTED | `i9k2l3m4n5o6` adds nullable columns, relaxes name NOT NULL; 3 migration tests; runtime backfill separate |
| AES-GCM legacy data backfill | IMPLEMENTED AND TESTED | `backend/scripts/backfill_encrypted.py` idempotent/batched/`--dry-run`; verified on temp DB |
| AES-GCM events.subject encryption | PARTIAL / NOT IMPLEMENTED (documented) | Subject used for SQL GROUP BY (reports) and idempotency duplicate detection; encrypting would break these. No blind index/key separation added. Deliberate PARTIAL. |
| RBAC — parent isolation | IMPLEMENTED AND TESTED | All routes use ownership checks; parent A cannot access parent B data (404) |
| RBAC — child-view read-only scope | PARTIAL | `require_csrf` blocks child-view mutations; child-view read scope/provisioning incomplete (no dedicated read routes; `get_child_for_parent` checks `parent_id`) |
| RBAC — admin ownership | IMPLEMENTED (helper) / PARTIAL (route wiring) | `deps.py` helpers enforce admin ownership; route-level `Depends` application reverted (FastAPI nested-Depends import error) |
| RBAC — no self role elevation | IMPLEMENTED AND TESTED | Public registration forces `role="parent"`; role from DB, not client |
| RBAC — revocation takes effect | IMPLEMENTED AND TESTED | Tests cover revocation/session invalidation |
| Windows ACL hardening (SYSTEM/Admin write, Users no write, agent runtime write) | IMPLEMENTED (script logic) | `harden-acl.ps1` grants SYSTEM/Admin F, Users RX; agent runs as LocalSystem so covered. Live VM not run (other member). |
| Windows ACL verify script (non-zero exit on failure) | IMPLEMENTED AND TESTED (logic) | `harden-acl-verify.ps1` uses Get-Acl + SIDs; exits 0/1; syntax-checked; reports FAIL when not hardened on this host |
| Fix failing AES-GCM tampering test | IMPLEMENTED AND TESTED | `test_aes_gcm_rejects_wrong_aad_or_tampering` fixed to reliably corrupt a ciphertext byte; passes 20/20 |

## 4. Migration and impact on old data

- Migration `i9k2l3m4n5o6_add_aes_gcm_encrypted_columns`:
  - Adds nullable columns: `children.name_encrypted`, `children.age_encrypted`, `audit_logs.old_value_encrypted`, `audit_logs.new_value_encrypted`.
  - Relaxes `children.name` to nullable (new encrypted-only writes omit plaintext).
  - **No encryption key in migration** (per requirement).
  - Downgrade: drops encrypted columns, restores `children.name` NOT NULL.
- Legacy rows: plaintext remains in `name`/`age`/`old_value`/`new_value` and encrypted columns are NULL until backfilled. The application reads encrypted first, then falls back to plaintext for legacy rows (backfill is idempotent and can be run after upgrade).
- New writes: encrypted only (plaintext NULL for name/age; plaintext old_value/new_value NULL for audit logs).
- No data loss on upgrade; downgrade preserves rows (encrypted columns dropped, plaintext columns retained). Note: downgrade with rows that have NULL plaintext and encrypted-only data would fail the restored NOT NULL — recommend backup or restore plaintext before downgrade (documented risk).

## 5. Tests run and results

- `python -m pytest backend/tests -q` → **465 passed, 424 warnings**
  - includes 8 new AES-GCM persistence tests, 3 AES-GCM migration tests, fixed flaky tampering test
- `python -m pytest agent/tests -q` → **272 passed, 2 skipped**
- `npm test` (dashboard) → **26 passed, 0 failed**
- `npm run build` (dashboard) → succeeded (chunk-size warning remains)
- Migration suite: **5 passed** (2 domain + 3 AES-GCM)
- `git diff --check` → clean (only pre-existing CRLF warning)
- ACL verify script: syntax-checked; reports FAIL (exit 1) when ACLs not hardened (expected pre-hardening)

## 6. Failing tests

- None. All backend/agent/dashboard tests pass. The previously failing `test_aes_gcm_rejects_wrong_aad_or_tampering` was fixed (test tampering was unreliable due to base64 "A"/"B" lower-2-bits == 00 quirk; now corrupts a ciphertext byte directly).

## 7. Remaining issues

- `events.subject` remains plaintext (required for GROUP BY/idempotency; no blind index/key separation).
- Child-view provisioning/authentication and dedicated read routes incomplete (RBAC PARTIAL for those sub-areas).
- Route-level `Depends()` application of `require_child_access`/`require_device_access` reverted (FastAPI nested-Depends limitation); routes use the ownership-function pattern instead.
- Downgrade with encrypted-only (NULL plaintext) rows would violate restored NOT NULL — document backup-before-downgrade.
- AES-GCM key rotation and blind-index/HMAC design not implemented (would be needed for `events.subject` and key rotation).
- Windows VM/network verification not performed (other member).

## 8. Items for other members to verify on Windows VM / network (M1–M6)

- Run `harden-acl.ps1` elevated and confirm `harden-acl-verify.ps1` returns 0 on a hardened machine.
- Confirm Agent service (LocalSystem) can write data dir and that a standard user cannot modify protected files.
- Live HTTP/WSS TLS pin enforcement and certificate rotation.
- End-to-end AES-GCM backfill on a real production DB (with key) and confirm reports/idempotency unaffected.
- M1–M6 network tests, packet captures, benchmarks, demo video, final report/slides (excluded from this task).

## 9. Final git status

- Branch: `feature/requirements-completion`
- HEAD: `a10922b4` (unchanged)
- Working tree: many uncommitted modifications + new files (models, API, migration, backfill script, ACL verify script, tests, .env.example, audit reports). No commit/push/merge/reset/clean performed.

## Conclusion

**READY FOR TEAM VM TESTING** for the source-code scope: AES-GCM persistence is integrated for children.name/age and audit-log values with migration and runtime backfill, the failing tampering test is fixed, RBAC parent isolation is confirmed, and ACL hardening/verify scripts are in place. The following are intentionally PARTIAL and must be communicated to the team: `events.subject` remains plaintext (GROUP BY/idempotency constraint), child-view provisioning and route-level admin `Depends` wiring remain incomplete, and live Windows/network verification is pending other members. No commit/push/merge was performed; changes remain uncommitted on the branch.
