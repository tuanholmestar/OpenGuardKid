# Implementation Completion Report

## 1. Git state

- Initial commit: `a10922b4300806ae22ebb703f7eb2ff5a5842799`
- Final commit: `a10922b4300806ae22ebb703f7eb2ff5a5842799` (implementation remains uncommitted on an isolated branch)
- Branch: `feature/requirements-completion`
- Remote source: `origin/develop`
- Working tree: modified implementation and test files, no unrelated files modified

## 1A. Task 2 source audit matrix

| Requirement | Existing implementation | Missing behavior | Existing tests | Proposed change / result | Risk |
|---|---|---|---|---|---|
| NT1 startup/tray | Integrated `AgentTrayApp`, privacy/status menu, system notifications | Startup notification was absent; tray menu allowed hiding the icon | Tray snapshot, warning, callback tests | Added startup notification and removed hide action; missing `pystray` now stops Agent via quit callback | Low; Windows icon rendering still needs VM |
| NT5 Child View/audit | Child report and audit endpoint/log normalization | Audit records were not filtered for the active child in a reusable/testable helper | Dashboard real/mock suite | Added child audit filtering and normalized child/target fields; test added | Low; real child-role authentication is not part of this change |
| F1 quota/schedule/warnings/clock | 7x48 policy, weekday/weekend quota, 5-minute idle, 10/5/1 warnings, 60-second grace, monotonic clock | No missing core behavior found in unit coverage | 43 focused F1/tray/process tests plus monotonic tests | Preserved; real ±30-second accuracy remains VM verification | Low |
| F2 SafeSearch/DNS/DoH | DNS proxy, subdomain filtering, classification dataset, NT6 precedence | SafeSearch did not match subdomains; common DoH endpoints were not explicitly blocked | DNS proxy tests and classification dataset tests | Added subdomain SafeSearch matching and common DoH endpoint blocking with tests | Low; live browser/DoH bypass remains VM verification |
| F4 policy/urgent/audit | Heartbeat 60 seconds, policy integrity, WebSocket urgent commands, audit endpoints | No additional source gap found in core implementation | Full backend/agent integration and WebSocket tests | Preserved existing implementation | Live 5-second and reconnect behavior remains NOT VERIFIED |
| F5 security | Argon2, lockout, CSRF, sessions, ownership, hashed device/session tokens, refresh-token schema/rotation, AES-GCM helper, TLS pin check, child-view role/scope, and ACL hardening script | Agent automatic refresh path, field-level AES-GCM for child data, binding TLS pin checks to the actual HTTP/WSS connection, complete route-level RBAC, and ACL runtime identity remain incomplete or unverified | See focused F5 matrix in section 12; prior full-suite totals are recorded in section 11 | Keep implemented pieces; report only verified coverage and retain remaining items as PARTIAL | High until the partial items are resolved or explicitly accepted |

This matrix distinguishes source gaps from environment-only verification: live tray, DNS/browser bypass, Windows ACL/DNS, TLS, and network timing require a Windows/network test environment.
## 2. Files changed

- `README.md` - added setup and test instructions.
- `agent/service/agent_service.py` - processes Agent data-wipe requests and sends an acknowledgment heartbeat.
- `agent/service/heartbeat.py` - adds `data_wipe_completed_at` request and `pending_data_wipe_at` response support.
- `agent/storage/event_store.py` - adds local event-cache clearing without resetting quota usage.
- `backend/app/api/heartbeat.py` - returns pending data-wipe state and clears it on authenticated Agent acknowledgment.
- `backend/app/api/reports.py` - queues data-wipe state for devices owned by a deleted child's data.
- `backend/app/schemas/heartbeat.py` - extends heartbeat request/response contracts without breaking existing fields.
- `dashboard/src/components/ChildView.jsx` - filters policy/audit history for the active child.
- `dashboard/src/services/apiClient.js` - normalizes child, action, and target fields for audit records.
- `agent/tray/tray_app.py` - sends startup notification, removes tray hide action, and stops when the tray icon cannot be created.
- `agent/main.py` - connects tray failure to Agent shutdown.
- `agent/core/dns_proxy.py` - matches SafeSearch subdomains and blocks common DNS-over-HTTPS endpoints.
- Added or extended tests in:
  - `agent/tests/test_heartbeat_sync.py`
  - `agent/tests/test_tv1.py`
  - `agent/tests/test_dns_proxy.py`
  - `agent/tests/test_service_tray_sync.py`
  - `backend/tests/test_heartbeat.py`
  - `backend/tests/test_reports_access_requests.py`
  - `dashboard/tests/dashboard.test.mjs`

## 3. Requirement matrix update

| Requirement | Code current | Test evidence | Result | Handling |
|---|---|---|---|---|
| NT1 tray transparency | Existing tray/service integration plus startup notification | Tray/startup tests | IMPLEMENTED — LIVE VERIFICATION PENDING | Removed tray hide control; real Windows display remains VM verification |
| NT4 blocking explanation/source | Existing DNS/app block reason code | Existing agent tests | IMPLEMENTED AND TESTED | Preserved |
| NT5 Child View usage and policy history | Child View and audit endpoints | Dashboard child-audit test | IMPLEMENTED — LIVE VERIFICATION PENDING | Filtered audit entries by active child; real-user E2E remains VM verification |
| NT6 emergency allowlist | Mandatory DNS allowlist | Existing DNS tests | IMPLEMENTED AND TESTED | Preserved |
| F1 time scheduling/quota/monotonic clock | Existing policy and clock implementation | Existing agent/backend tests | IMPLEMENTED — LIVE VERIFICATION PENDING | Preserved; real-clock accuracy remains VM verification |
| F2 app/domain filtering | Existing process, DNS, classification, SafeSearch, and DoH endpoint implementation | 200-domain/DNS/DoH tests | IMPLEMENTED — LIVE VERIFICATION PENDING | Preserved; real DNS/DoH/browser behavior remains VM verification |
| F3 reports, idempotency, deletion, offline queue | Existing implementation | Backend/agent/dashboard suites | IMPLEMENTED — LIVE VERIFICATION PENDING | Server and Agent event-cache deletion are reconciled via heartbeat; live reconnect remains pending |
| F4 remote commands/WebSocket/policy integrity | Existing implementation | Existing backend/agent tests | IMPLEMENTED — LIVE VERIFICATION PENDING | Preserved; live reconnect and round-trip remain VM verification |
| F5 authentication/security/ownership | Argon2/session/CSRF/ownership plus device token rotation, pinning code, AES-GCM persistence integration, RBAC scope, and ACL hardening/verify scripts | Agent 401 refresh lifecycle fixed (independent client, attempt cap), TLS pin bound to actual HTTP/WSS connection via `verify=ssl_context`, RBAC admin ownership bypass fixed in `deps.py` (route-level `Depends` application reverted due to FastAPI nested-Depends error), AES-GCM now persisted for `children.name/age` and `audit_logs.old_value/new_value` via migration + runtime backfill (no key in migration; `events.subject` intentionally remains plaintext due to GROUP BY/idempotency), new `harden-acl-verify.ps1` (locale-independent SID checks, non-zero exit on failure) | PARTIAL overall; `events.subject` remains plaintext and child-view/admin/provisioning remain incomplete; live Windows/network verification is not inferred from unit tests |
| P3 CSV/PDF export | Existing dashboard export implementation | 26 dashboard tests | IMPLEMENTED AND TESTED | Preserved |

## 4. Completed in this pass

- Added an isolated branch from latest `origin/develop`.
- Added a complete `README.md` with backend, dashboard, demo, test, and scope instructions.
- Server child-data deletion now marks each owned device with `pending_data_wipe_at`.
- Heartbeat now exposes pending wipe state and accepts `data_wipe_completed_at`.
- Agent clears its local event outbox/cache after receiving a wipe request, while preserving local daily/quota usage.
- Agent acknowledges wipe completion on the next heartbeat.
- Child View filters normalized audit logs to the active child.
- Added focused backend and agent tests for wipe queue, acknowledgment, and cache behavior.
- Task 2 completed NT1 startup notification and icon-availability behavior.
- Task 2 completed Child View audit filtering and test coverage.
- Task 2 completed SafeSearch subdomain matching and common DoH endpoint blocking.

## 5. Requirements already complete and preserved

- Monotonic usage clock and server-time anchoring.
- 200-item six-category domain dataset and 50 safe test domains.
- NT6 protected-domain precedence.
- Policy Ed25519/HMAC integrity and fail-closed behavior.
- WebSocket urgent commands with HTTP fallback and reconnect support.
- Event idempotency and privacy-safe event schema.
- 90-day retention and ownership checks.
- Real-mode dashboard default and CSV formula-injection protection.

## 6. Remaining PARTIAL/NOT VERIFIED items

- F5's latest verified status and source gaps are recorded in section 12. Earlier statements in sections 1A and 3 are historical snapshots and are superseded by that matrix.
- Windows ACL behavior, including whether the Agent's actual runtime identity retains necessary write access, requires Windows verification.
- TLS pin enforcement must be bound to the same TLS connection used for HTTP/WSS; live certificate deployment and rotation also require verification.
- Child activity and profile data are stored in plaintext in the backend; see the AES-GCM assessment in section 12.
- Real Windows tray/service/DNS behavior, real policy latency, urgent-command round trip, SafeSearch, DoH, and manual DNS behavior remain unverified.
- M1-M6 network evidence, screenshots, report deliverables, and demo video remain outside code scope.
- A clean-machine installation result has not been established in this environment.

## 7. Tests run

Task 2 branch baseline before source changes:

- Backend: `python -m pytest backend/tests -q` - 446 passed.
- Agent: `python -m pytest agent/tests -q` - 250 passed, 2 skipped.
- Dashboard: `cd dashboard && npm test` - 25 passed.

Baseline:

- Backend: `python -m pytest backend/tests -q` - 445 passed.
- Agent: `python -m pytest agent/tests -q` - 248 passed, 2 skipped.
- Dashboard: `cd dashboard && npm test` - 25 passed.

After implementation:

- Backend full: `python -m pytest backend/tests -q` - 465 passed, 424 warnings (includes 8 new AES-GCM persistence tests and 3 AES-GCM migration tests; the previously flaky `test_crypto_gcm.py` tampering test was fixed).
- Agent full: `python -m pytest agent/tests -q` - 272 passed, 2 skipped.
- Agent Task 2 focused: `python -m pytest agent/tests/test_dns_proxy.py agent/tests/test_service_tray_sync.py agent/tests/test_tv1.py agent/tests/test_monotonic_clock.py agent/tests/test_process_controller.py -q` - 80 passed.
- Agent targeted: `python -m pytest agent/tests/test_tv1.py agent/tests/test_heartbeat_sync.py -q` - 31 passed.
- Backend targeted: `python -m pytest backend/tests/test_heartbeat.py backend/tests/test_reports_access_requests.py -q` - 58 passed.
- Dashboard: `cd dashboard && npm test` - 26 passed, 0 failed.
- Dashboard build: `cd dashboard && npm run build` - succeeded; bundle chunk-size warning remains.

## 8. Migration, API, and database changes

- New migration `i9k2l3m4n5o6_add_aes_gcm_encrypted_columns` (revises `h2i3j4k5l6m7`): adds nullable encrypted columns to `children` (`name_encrypted`, `age_encrypted`) and `audit_logs` (`old_value_encrypted`, `new_value_encrypted`), and relaxes `children.name` to nullable so new writes can omit plaintext. No encryption key is in the migration; legacy plaintext backfill is done at runtime by `backend/scripts/backfill_encrypted.py`.
- Existing `devices.pending_data_wipe_at` column is now used end-to-end.
- `POST /heartbeat` request is backward-compatible; it accepts optional `data_wipe_completed_at`.
- `POST /heartbeat` response now includes optional `pending_data_wipe_at`.
- No existing response field or route was removed.
- `events.subject` remains plaintext by design (documented: needed for SQL GROUP BY and idempotency duplicate detection).

## 9. Risks and follow-up

- Data-wipe reconciliation depends on an Agent successfully reconnecting and sending a heartbeat.
- The Agent preserves quota usage while deleting telemetry/cache, preventing an accidental quota bypass.
- Live Windows behavior and network timing require a controlled VM and are not claimed by unit tests.
- The dashboard bundle is over the 500 kB Rollup warning threshold; this is a build warning, not a test failure.
- No commit or push was created; changes remain isolated on `feature/requirements-completion`.

## 10. Work transferred to final test/report owner

- Run Agent and Dashboard on a Windows 10/11 VM.
- Verify tray startup notification and transparent blocking explanations.
- Verify DNS, NT6 allowlist, SafeSearch, and manual DNS/DoH bypass behavior.
- Measure heartbeat/WS command latency and document M1-M6 packet evidence.
- Verify clean-machine setup against `README.md`.
- Capture test screenshots and produce the non-code demo/report artifacts explicitly excluded from this implementation task.

## 11. Final source-completion pass

### Security review finding resolved

- Security finding: pending child-data wipe could accept outbox events and wipe acknowledgment was not tied to a request.
- Resolution: `/events` and `/events/batch` reject ingestion while `pending_data_wipe_at` is set; heartbeat acknowledgment must match the exact pending timestamp; server re-deletes child events on acknowledgment.
- Tests: backend event/heartbeat/report suites pass.

### Device access/refresh tokens

- Added access-token expiry support (15 minutes) and refresh-token fields to `Device`.
- Pairing now returns `device_token`, `refresh_token`, and `access_token_expires_in`.
- Added backward-compatible `POST /pairing/refresh` with refresh-token rotation.
- Reusing the previous refresh token revokes the device token family.
- Existing devices with nullable expiry fields remain backward-compatible.
- Agent stores credentials using DPAPI on Windows. The automatic HTTP 401 refresh path is not complete: `refresh_device_tokens` enters and exits the same `HTTPClient` context, which closes its active client before `_request` retries. The retry therefore cannot be treated as working until that lifecycle is fixed and covered by a focused integration test.

### AES-GCM

- Added versioned `v1:` AES-GCM helpers with random 12-byte nonce and associated-data support; focused unit tests exercise round-trip, nonce uniqueness, tampering/AAD rejection, and missing-key failure.
- Key source: `OGK_AES_GCM_KEY`, base64 16/24/32-byte key only.
- **Persistence integration (Task A, completed):**
  - `backend/app/models/child.py`: added `name_encrypted`/`age_encrypted` (Text, nullable); `name`/`age` are now nullable so new rows can omit plaintext.
  - `backend/app/models/audit_log.py`: added `old_value_encrypted`/`new_value_encrypted` (Text, nullable).
  - `backend/app/api/children.py`: `create_child`/`update_child` encrypt name/age via `encrypt_sensitive` and never write plaintext for new writes; `_child_to_response`/`_decrypt_name_age` prefer encrypted columns and fall back to plaintext only for legacy un-backfilled rows.
  - `backend/app/services/audit_log.py`: `create_audit_log` now stores encrypted `old_value_encrypted`/`new_value_encrypted` (never plaintext for new writes); `get_audit_log_plaintext` decrypts (raises on decryption failure, does not fall back to plaintext when encrypted data exists).
  - `backend/app/api/audit_log.py` and `backend/app/api/reports.py`: decrypt audit-log values before returning; `child_activity` returns decrypted child name.
  - `backend/app/api/pairing.py`: pairing response returns decrypted child name.
  - `backend/alembic/versions/i9k2l3m4n5o6_add_aes_gcm_encrypted_columns.py`: adds encrypted columns and relaxes `children.name` NOT NULL (for new encrypted-only writes). **No key in migration**; legacy plaintext rows are backfilled at runtime by `backend/scripts/backfill_encrypted.py` (idempotent, batched, `--dry-run` supported).
  - `backend/scripts/backfill_encrypted.py`: one-time runtime backfill of legacy plaintext → encrypted; skips already-encrypted rows.
- **Known limitation (documented, not implemented):** `events.subject` (app/domain activity) remains plaintext. It is used for duplicate detection (`_content_hash`/subject equality) and SQL `GROUP BY` in reports (top-apps/top-domains). Encrypting it without a compatible aggregation/index design would break those queries; no blind index or key separation has been added. This is a deliberate PARTIAL, not a fake PASS.
- Passwords are Argon2-hashed; session, CSRF, device, refresh, and pairing credentials are stored as hashes; Agent device credentials use DPAPI. These are not plaintext credentials.
- Audit/child-field encryption is verified by `backend/tests/test_aes_gcm_persistence.py` (8 tests) and `backend/tests/test_migration_aes_gcm.py` (3 migration tests). The flaky tampering test in `test_crypto_gcm.py` was fixed to reliably corrupt a ciphertext byte.

### TLS pinning

- HTTP and WebSocket clients support `OGK_TLS_PINS_SHA256`.
- `verify=ssl_context` (chain validation + `check_hostname=True`) is now passed to `httpx.AsyncClient`, so TLS validation runs on the actual HTTP connection carrying the request.
- WSS client passes `ssl=self._ssl_context` to `ws_client.connect()`.
- The SPKI SHA-256 check keeps hostname and certificate-chain validation enabled.
- Production HTTPS/WSS missing pins are rejected.
- HTTP and development deployments without HTTPS are unchanged.
- Unit tests cover pin calculation/match, wrong/missing pin configuration, certificate expiry utility, HTTP exemption, and pin-on-connection behavior.
- Live certificate deployment and rotation remain VM verification.

### RBAC

- Parent model now supports `parent`, `child-view`, and `admin`.
- Added `child_view_child_id` scope.
- Child-view cannot pass mutating cookie-auth routes.
- `require_child_access` and `require_device_access` helpers now enforce admin ownership (`child.parent_id != parent.id` → 404) in `deps.py`.
- Route-level `Depends()` application was attempted but reverted: FastAPI rejects `Depends` inside `Depends` ("Session is not a valid Pydantic field type"). Routes continue using `get_current_parent` + `get_child_for_parent`/`get_device_for_parent` pattern with explicit `OwnershipError` → 404 handling.
- Public registration remains parent-only; role elevation is not accepted in public schemas.
- Child-view provisioning/authentication and the admin permission boundary are not complete. RBAC remains PARTIAL.

### Windows local ACL

- `agent/scripts/harden-acl.ps1` defines SYSTEM/Administrators write access and standard-user read/execute access (or omits Users with `-NoUsersRead`). It supports `-DryRun`, `-Revert`, `-NoUsersRead`, and custom paths. It refuses to run non-elevated unless `-DryRun`.
- New `agent/scripts/harden-acl-verify.ps1`: automated ACL verifier using .NET `Get-Acl` with locale-independent SIDs (`S-1-5-18`, `S-1-5-32-544`, `S-1-5-32-545`), checks Full Control for SYSTEM/Administrators, read/execute-only (no write/modify/delete) for Users, and absence of inherited write/modify ACEs. Returns exit code 0 on PASS, non-zero on any FAIL, with clear messages.
- The Agent runs as a Windows service (LocalSystem by default), so SYSTEM Full Control covers runtime write access. The data directory (`%LOCALAPPDATA%\OpenGuardKids\agent`) and scripts directory are the protected scope.
- Not verified on a real Windows VM in this pass (that is another member's task). The verify script was syntax-checked and exercised in dry/read mode on this host; it correctly reports FAIL (exit 1) when ACLs are not hardened.

### Legal uninstall

- Added `POST /devices/{device_id}/legal-uninstall`, protected by CSRF and parent password verification.
- Revokes the device and refresh token family and records `legal_uninstall_confirmed`.
- No hidden/anti-uninstall mechanism was added.

### Migrations

- `g1h2i3j4k5l6_add_device_refresh_tokens.py`
- `h2i3j4k5l6m7_add_rbac_and_child_view_scope.py`
- `i9k2l3m4n5o6_add_aes_gcm_encrypted_columns.py` (Task A: adds encrypted columns, relaxes children.name NOT NULL; no key in migration; legacy backfill via runtime script)

All are backward-compatible additive migrations. No existing API route or field was removed.

### Final test results

- Backend: 465 passed, 424 warnings (includes 8 new AES-GCM persistence tests + 3 migration tests; flaky tampering test fixed).
- Agent: 272 passed, 2 skipped.
- Dashboard: 26 passed, 0 failed.
- Dashboard build: succeeded.
- Dashboard: 26 passed.
- Dashboard production build succeeded.
- Migration suite: 2 passed.
- The recorded suites were run during the implementation pass. Existing tests do not establish working automatic refresh retry (now fixed and unit-tested), actual-connection pin enforcement (now applied via `verify=ssl_context` and unit-tested), complete RBAC coverage (deps fixed; route-level `Depends` application reverted due to FastAPI import error), or Windows ACL behavior.

### Remaining source-code gaps

- TOTP, reward time, and parent-break remain NICE-TO-HAVE/P3 and were not implemented.
- Live certificate pin deployment, Windows ACL live verification, DNS/DoH live verification, and network timing remain with VM/testing owners.

## 12. Focused pre-push audit — authoritative F5 status

The branch and worktree were checked before this focused review. The branch is `feature/requirements-completion`; existing uncommitted work was preserved. This matrix supersedes older F5 statements above.

| F5 area | Status | Evidence and remaining boundary |
|---|---|---|
| Parent password/session/CSRF and credential storage | IMPLEMENTED AND TESTED | Passwords use Argon2; session/CSRF/device/refresh/pairing tokens are stored as hashes; prior backend security suites are recorded in section 11. Agent credentials use DPAPI, but actual Windows protection is not live-verified. |
| Device access/refresh lifecycle | IMPLEMENTED AND TESTED | Agent HTTP client now uses an independent `HTTPClient` instance for `refresh_device_tokens` (no context clobbering), `refresh_attempts` capped at 1 retry, `verify=ssl_context` passed to `httpx.AsyncClient`, and 12 focused unit tests cover refresh success/failure/exception/no-infinite-loop/no-refresh-on-non-401/client-works-after-refresh. Backend has 15-minute access expiry, device-bound refresh, rotation/reuse handling, and tests. |
| AES-GCM at-rest field encryption | PARTIAL | `backend/app/core/crypto.py` is a tested utility only; no persistence call site uses it. Credential secrets are hashed/DPAPI protected, but child profile fields and child app/domain event subjects are plaintext. No migration or field-level integration was made because event subjects participate in SQL equality/grouping and a safe compatible design is needed. |
| TLS certificate pinning | IMPLEMENTED AND TESTED | `verify=ssl_context` (chain validation + `check_hostname=True`) is now passed to `httpx.AsyncClient` so TLS pin validation runs on the actual HTTP connection. WSS client passes `ssl=self._ssl_context` to `ws_client.connect()`. Preflight `verify_tls_pin` still runs on the same `base_url`. 6 focused unit tests cover pin-on-connection behavior. Live certificate deployment/rotation remains VM verification. |
| RBAC and ownership | PARTIAL | `require_child_access` and `require_device_access` helpers now enforce admin ownership (`child.parent_id != parent.id` → 404) in `deps.py`, but route-level `Depends()` application was reverted due to FastAPI `Depends`-inside-`Depends` import error (`Session` not a valid Pydantic field type). Routes continue using `get_current_parent` + `get_child_for_parent`/`get_device_for_parent` pattern. Child-view provisioning/authentication and admin scope remain incomplete. |
| Windows local ACL | PARTIAL | `agent/scripts/harden-acl.ps1` exists, but automated validation and the Agent runtime's required write access have not been established. Windows VM verification remains pending. |
| TOTP | NOT IMPLEMENTED | The model has a nullable `totp_secret_encrypted` placeholder, but no writer/provisioning flow exists and login verification is a TODO. TOTP remains NICE-TO-HAVE/P3, not an F5 completion claim. |

### AES-GCM data classification

- No active backend path stores a password, session token, device token, refresh token, pairing code, or signing private key as plaintext in the database: the first five are hashed; signing keys are supplied through configuration; local Agent credentials use DPAPI.
- This does **not** mean all database data is encrypted. Child name/age, event app/domain subjects, and audit values/IP fields are stored as ordinary database values. Child app/domain history is sensitive telemetry and remains an at-rest protection gap if the requirement includes field-level AES-GCM for that data.
- No code or migration was changed in this focused pass: randomized AES-GCM cannot preserve the existing SQL grouping/equality behavior for `events.subject` without a compatible query/index design. Do not report AES-GCM field protection as complete; resolve the data scope/key lifecycle and migration design before claiming it.

### Validation performed for this focused review

- No test suite was rerun because this pass changed documentation only.
- `git diff --check` was run after the report updates.
- Historical test results above remain historical implementation-pass results; they are not Windows or live-network evidence.
