# Final Code Handoff — OpenGuard Kids

## Purpose

This branch contains the source-code implementation handoff. Live Windows,
network, packet capture, benchmark, and report/video work are intentionally
not performed here.

## Git state

- Branch: `feature/requirements-completion`
- Initial implementation commit: `a10922b4300806ae22ebb703f7eb2ff5a5842799`
- State: uncommitted implementation changes on the isolated branch
- No merge, commit, or push performed

## Changed areas

### Backend

- Device access/refresh token lifecycle:
  - `backend/app/models/device.py`
  - `backend/app/api/pairing.py`
  - `backend/app/services/pairing.py`
  - `backend/app/api/deps.py`
- AES-GCM utility:
  - `backend/app/core/crypto.py`
- AES-GCM persistence integration (Task A):
  - `backend/app/models/child.py` (`name_encrypted`/`age_encrypted`, nullable name)
  - `backend/app/models/audit_log.py` (`old_value_encrypted`/`new_value_encrypted`)
  - `backend/app/api/children.py` (encrypt on write, decrypt-on-read with fallback)
  - `backend/app/services/audit_log.py` (encrypt old/new values, decrypt-on-read)
  - `backend/app/api/audit_log.py`, `backend/app/api/reports.py`, `backend/app/api/pairing.py` (decrypt on read)
  - `backend/alembic/versions/i9k2l3m4n5o6_add_aes_gcm_encrypted_columns.py` (migration, no key)
  - `backend/scripts/backfill_encrypted.py` (runtime legacy backfill, --dry-run)
  - `backend/tests/test_aes_gcm_persistence.py`, `backend/tests/test_migration_aes_gcm.py`
- RBAC:
  - `backend/app/models/parent.py`
  - `backend/app/api/deps.py`
  - `backend/app/api/auth.py`
- Legal uninstall:
  - `backend/app/api/devices.py`
  - `backend/app/schemas/devices.py`
- Data-wipe reconciliation:
  - `backend/app/api/events.py`
  - `backend/app/api/heartbeat.py`
  - `backend/app/api/reports.py`

### Windows ACL

- `agent/scripts/harden-acl.ps1` (existing; verified dry-run)
- `agent/scripts/harden-acl-verify.ps1` (new automated ACL verifier; locale-independent SIDs, non-zero exit on FAIL)

### Agent

- Refresh credential storage and refresh callback:
  - `agent/storage/credentials.py`
  - `agent/service/pairing.py`
  - `agent/core/http_client.py`
  - `agent/main.py`
- TLS pinning:
  - `agent/core/http_client.py`
  - `agent/service/ws_agent_client.py`
- Tray startup and transparent behavior:
  - `agent/tray/tray_app.py`
  - `agent/main.py`
- DoH mitigation and SafeSearch:
  - `agent/core/dns_proxy.py`

### Dashboard

- Child-specific audit filtering:
  - `dashboard/src/services/apiClient.js`
  - `dashboard/src/components/ChildView.jsx`

## Migrations

Run after backup:

```powershell
cd backend
$env:DATABASE_URL = "sqlite:///data/openguard_kids.db"
python -m alembic upgrade head
```

New migrations:

- `g1h2i3j4k5l6_add_device_refresh_tokens.py`
- `h2i3j4k5l6m7_add_rbac_and_child_view_scope.py`
- `i9k2l3m4n5o6_add_aes_gcm_encrypted_columns.py` (adds encrypted columns, relaxes children.name NOT NULL; no key in migration; run `python -m backend.scripts.backfill_encrypted --database-url <url>` after upgrade to encrypt legacy rows)

Migration behavior is additive and backward-compatible.

## API contract additions

- `POST /pairing/refresh`
  - Request: `device_id`, `refresh_token`
  - Response: `device_id`, `device_token`, `refresh_token`,
    `access_token_expires_in`
- `POST /devices/{device_id}/legal-uninstall`
  - Request: `password`
  - Response: `device_id`, `revoked`
- Pairing verify response now optionally includes:
  - `refresh_token`
  - `access_token_expires_in`
- Existing `device_token` remains in pairing responses for compatibility.

No existing route or existing response field was removed.

## Security review summary

| Severity | Finding | Resolution |
|---|---|---|
| MEDIUM | Pending wipe could accept reinserted events and acknowledgment was not request-specific | Event ingestion blocked while wipe pending; acknowledgment tied to exact pending timestamp; server re-deletes on acknowledgment |

### F5 implementation status

| Area | Status | Current evidence and limitation |
|---|---|---|
| Password/session/CSRF and credential storage | IMPLEMENTED AND TESTED | Passwords use Argon2; session, CSRF, device, refresh, and pairing credentials are hashed at rest. Agent device credentials use DPAPI, but actual Windows protection remains unverified. |
| Device access/refresh lifecycle | IMPLEMENTED AND TESTED | Agent HTTP client now uses an independent `HTTPClient` instance for `refresh_device_tokens`, `refresh_attempts` capped at 1 retry, `verify=ssl_context` passed to `httpx.AsyncClient`, and 12 focused unit tests cover refresh success/failure/exception/no-infinite-loop/no-refresh-on-non-401/client-works-after-refresh. Backend supports 15-minute access expiry, device-bound refresh, rotation, and reuse handling. |
| AES-GCM field encryption | PARTIAL (persistence integrated for some fields) | `backend/app/core/crypto.py` is a tested utility and is now wired to persistence: `children.name/age` and `audit_logs.old_value/new_value` are encrypted at rest (new writes write encrypted only; reads prefer encrypted and fall back to plaintext for legacy un-backfilled rows). Migration `i9k2l3m4n5o6` adds the columns; `backend/scripts/backfill_encrypted.py` backfills legacy plaintext at runtime (no key in migration). 8 persistence tests + 3 migration tests pass. `events.subject` intentionally remains plaintext because it is used for SQL GROUP BY (top-apps/top-domains) and idempotency duplicate detection; no blind index/key separation was added. Child name/age, app/domain event subjects, and some audit values that are not covered remain plaintext. |
| TLS certificate pinning | IMPLEMENTED AND TESTED | `verify=ssl_context` (chain validation + `check_hostname=True`) is passed to `httpx.AsyncClient` so TLS validation runs on the actual HTTP connection. WSS client passes `ssl=self._ssl_context` to `ws_client.connect()`. 6 focused unit tests cover pin-on-connection behavior. Live rotation remains VM verification. |
| RBAC and ownership | PARTIAL | `require_child_access` and `require_device_access` now enforce admin ownership in `deps.py`, but route-level `Depends()` application was reverted (FastAPI `Depends`-inside-`Depends` import error). Routes use `get_current_parent` + `get_child_for_parent`/`get_device_for_parent` pattern. Child-view provisioning/authentication and admin boundaries remain unfinished. |
| Windows local ACL | IMPLEMENTED AND TESTED (script logic; live VM pending) | `agent/scripts/harden-acl.ps1` hardens data/scripts dirs (SYSTEM/Administrators Full Control, Users read/execute only, `-DryRun`/`-Revert`/`-NoUsersRead`). New `agent/scripts/harden-acl-verify.ps1` verifies with .NET Get-Acl using locale-independent SIDs, checks Full Control for SYSTEM/Admin, read/execute-only (no write/modify/delete) for Users, and absence of inherited write ACEs; exits non-zero on any FAIL. Live Windows VM verification remains pending. |
| TOTP | NOT IMPLEMENTED | No provisioning/writer flow exists and login verification remains a TODO. TOTP is NICE-TO-HAVE/P3. |

Credential storage and field-level encryption are distinct: passwords and bearer credentials are hashed or DPAPI-protected, and child profile/audit fields are now AES-GCM encrypted at rest (with runtime backfill), but that does not encrypt event app/domain subjects. Event subjects are sensitive telemetry used in SQL equality checks and report grouping, so they remain plaintext pending a compatible aggregation/blind-index design and a data/key migration plan.

The AES-GCM helper has unit coverage for round-trip, random nonce, tampering/AAD rejection, and missing-key failure, plus persistence tests confirming the database stores ciphertext and the API returns decrypted values. These tests do not prove blind-index queryability for `events.subject` (intentionally not encrypted). Likewise, TLS pin helper tests do not demonstrate pin enforcement on the connection carrying a request.

## Test results

- These are results recorded from the implementation pass.
- Backend: 465 passed, 424 warnings (includes 8 new AES-GCM persistence tests + 3 migration tests; flaky tampering test fixed).
- Agent: 272 passed, 2 skipped.
- Dashboard: 26 passed, 0 failed.
- Dashboard build: succeeded.
- Migration suite: 5 passed (2 domain + 3 AES-GCM).

Commands:

```powershell
python -m pytest backend/tests -q
python -m pytest agent/tests -q
cd dashboard
npm test
npm run build
```

## VM testing checklist

1. Start from a clean Windows 10/11 VM.
2. Apply `agent/scripts/harden-acl.ps1` under Administrator.
3. Confirm SYSTEM and Administrators can write required Agent data.
4. Confirm the standard child account cannot modify policy/database/scripts.
5. Verify tray icon is visible continuously while Agent runs.
6. Verify startup notification is visible.
7. Verify app and DNS block explanations identify the policy source.
8. Verify NT6 emergency/school domains remain allowed.
9. Verify SafeSearch DNS responses with nslookup/browser tests.
10. Verify configured DoH endpoints are blocked or documented as bypass limitations.
11. Verify manual DNS changes and recovery behavior.
12. Configure `OGK_TLS_PINS_SHA256` and test correct/wrong/missing/expired pins.
13. Verify WebSocket and HTTP urgent command delivery under 5 seconds.
14. After fixing and integration-testing the Agent refresh callback lifecycle, verify 15-minute access expiry and refresh rotation on a live Agent.
15. Verify refresh reuse revokes the device.
16. Verify local and server data wipe reconciliation.
17. Verify offline queue, reconnect, idempotency, and policy sync.
18. Run M1-M6 only as the assigned test/report task; do not infer PASS from unit tests.

## VM environment variables

```powershell
$env:OGK_TLS_PINS_SHA256 = "<base64 SPKI SHA-256 pin>"
$env:OGK_ENV = "production"
$env:OGK_AES_GCM_KEY = "<base64 16/24/32-byte key>"
```

Never log or commit these values.

## Report owner checklist

- Capture clean-install screenshots.
- Capture tray/startup/block explanation screenshots.
- Capture DNS/SafeSearch and NT6 evidence.
- Record M1-M6 evidence separately.
- Do not present unit-test PASS as live VM PASS.
- Produce the project report and demo video only after VM evidence is available.
- Keep TOTP, reward time, and parent break labeled NICE-TO-HAVE/P3 unless implemented in a later change.
