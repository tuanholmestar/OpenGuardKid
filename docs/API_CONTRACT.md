# API Contract

**Project:** OpenGuard Kids  
**Purpose:** Contract between Backend (TV2), Dashboard (TV1/TV3), Windows Agent (TV2)  
**Status:** ✅ Implemented (Checkpoint 8.2)  
**Auth Status:** ✅ Implemented (Checkpoint 7 + 7.1)

---

## Authentication

- **Session:** HttpOnly Secure Cookie (`ogk_session`) — SQLite-backed, 12h expiry, server-side revocation
- **CSRF:** Double-submit cookie — `ogk_csrf` cookie (NOT HttpOnly) + `X-CSRF-Token` header on mutating requests
- **Device Auth:** `Authorization: Bearer <device_token>` (SHA-256 hash stored in DB; the plaintext token is returned once at pairing). This is distinct from the pairing-code hash, which is HMAC-SHA256 with a server pepper.

**Session Storage:** SQLite `sessions` table with SHA-256 hashed tokens. Supports per-session revocation (logout) and mass revocation.

**CSRF Delivery:** `ogk_csrf` cookie is **NOT HttpOnly** so frontend JavaScript can read it and send via `X-CSRF-Token` header.

**Origin Validation:** Dashboard cookie-session mutating requests are validated against `ALLOWED_ORIGINS` (as part of CSRF protection). Native Agent requests authenticated with a Bearer Device Token (`POST /pairing/verify`, `POST /heartbeat`, `GET /api/agent/policy`) do not require Origin/Referer or CSRF headers.

---

## Base URL

```
Development:  http://localhost:8000
Production:   https://api.openguardkid.local
```

Routers are mounted at their own prefixes without a uniform `/api` prefix (e.g. `/auth`, `/children`, `/devices`, `/pairing`, `/heartbeat`, `/audit-logs`); only the Agent policy router is mounted under `/api/agent`. Endpoint paths below reflect the actual backend routes.

---

## Endpoints

### Auth

| Method | Endpoint | Auth | Description | Status |
|--------|----------|------|-------------|--------|
| POST | `/auth/register` | None | Register parent account | ✅ |
| POST | `/auth/login` | None | Login, set session cookie | ✅ |
| POST | `/auth/logout` | Cookie | Logout, clear session | ✅ |
| GET | `/auth/me` | Cookie | Get current user session | ✅ |

#### POST `/auth/register`

**Request:**
```json
{
  "full_name": "string (min 2 chars)",
  "email": "string (email format)",
  "password": "string (min 10 chars)",
  "confirm_password": "string",
  "consent_accepted": "boolean (required, Nghị định 13/2023)"
}
```

**Response 201:**
```json
{
  "user": { "id": "string", "email": "string", "full_name": "string", "role": "parent" },
  "state": "DashboardState"
}
```

**Cookies Set:** `ogk_session` (HttpOnly), `ogk_csrf` (NOT HttpOnly)

**Errors:** 400 (validation), 409 (email exists), 422 (consent required, passwords mismatch), 403 (invalid origin)

#### POST `/auth/login`

**Request:**
```json
{
  "email": "string",
  "password": "string"
}
```

**Response 200:** Same as register

**Cookies Set:** `ogk_session` (HttpOnly), `ogk_csrf` (NOT HttpOnly)

**Errors:** 401 (invalid credentials), 429 (locked 15min after 5 fails), 403 (invalid origin)

#### POST `/auth/logout`

**Requires:** `X-CSRF-Token` header (CSRF protected)

**Response 200:**
```json
{ "ok": true }
```

**Cookies:** Clears `ogk_session` and `ogk_csrf`, revokes session server-side

#### GET `/auth/me`

**Response 200:**
```json
{
  "user": { "id": "string", "email": "string", "full_name": "string", "role": "parent" } | null
}
```

**Errors:** 401 (unauthenticated)

---

## Children CRUD

| Method | Endpoint | Auth | Description | Status |
|--------|----------|------|-------------|--------|
| GET | `/children` | Cookie | List children | ✅ |
| POST | `/children` | Cookie | Create child | ✅ |
| GET | `/children/{child_id}` | Cookie | Get child details | ✅ |
| PATCH | `/children/{child_id}` | Cookie | Update child | ✅ |
| DELETE | `/children/{child_id}` | Cookie | Delete child | ✅ |

#### GET `/children`

**Response 200:**
```json
{
  "children": [
    {
      "id": "string",
      "parent_id": "string",
      "name": "string",
      "age": "number?",
      "bonus_today_min": "number",
      "bonus_date": "string?",
      "created_at": "ISO8601",
      "updated_at": "ISO8601"
    }
  ]
}
```

#### POST `/children`

**Requires:** `X-CSRF-Token` header

**Request:**
```json
{
  "name": "string (1-100 chars)",
  "age": "number? (1-18)"
}
```

**Response 201:** Child object

**Errors:** 401, 403 (CSRF), 422 (validation)

#### GET `/children/{child_id}`

**Response 200:** Child object

**Errors:** 401, 404 (not found or access denied)

#### PATCH `/children/{child_id}`

**Requires:** `X-CSRF-Token` header

**Request:**
```json
{
  "name": "string? (1-100 chars)",
  "age": "number? (1-18)"
}
```

**Response 200:** Updated child object

**Errors:** 401, 403 (CSRF), 404, 422

#### DELETE `/children/{child_id}`

**Requires:** `X-CSRF-Token` header

**Response 204** (cascades to devices, events, policies, etc.)

**Errors:** 401, 403 (CSRF), 404

---

## Devices CRUD

| Method | Endpoint | Auth | Description | Status |
|--------|----------|------|-------------|--------|
| GET | `/devices` | Cookie | List devices | ✅ |
| GET | `/devices/{device_id}` | Cookie | Get device details | ✅ |
| GET | `/devices/{device_id}/status` | Cookie | Get device status | ✅ |
| PATCH | `/devices/{device_id}` | Cookie | Update device | ✅ |
| DELETE | `/devices/{device_id}` | Cookie | Delete/revoke device | ✅ |
| POST | `/devices/{device_id}/commands` | Cookie | Send emergency command | ✅ |

#### GET `/devices`

**Response 200:**
```json
{
  "devices": [
    {
      "id": "string",
      "child_id": "string",
      "name": "string",
      "os_version": "string?",
      "agent_version": "string?",
      "ip_address": "string?",
      "is_locked": "boolean",
      "lock_message": "string?",
      "paused_until": "string?",
      "last_seen_at": "string?",
      "applied_policy_version": "number",
      "pending_data_wipe_at": "string?",
      "created_at": "string",
      "updated_at": "string"
    }
  ]
}
```

#### GET `/devices/{device_id}/status?child_id=...`

**Response 200:**
```json
{
  "id": "string",
  "name": "string",
  "os": "string?",
  "online": "boolean",
  "is_locked": "boolean",
  "paused_until": "string? (HH:MM)",
  "lock_message": "string?",
  "agent_version": "string?",
  "last_sync": "string?",
  "last_sync_epoch": "number?",
  "policy_version": "number",
  "ip_address": "string?"
}
```

#### PATCH `/devices/{device_id}`

**Requires:** `X-CSRF-Token` header

**Request:**
```json
{
  "name": "string? (1-100 chars)",
  "os_version": "string? (max 80 chars)",
  "agent_version": "string? (max 40 chars)"
}
```

**Response 200:** Device object

#### DELETE `/devices/{device_id}`

**Requires:** `X-CSRF-Token` header

**Response 204** (cascades to events, pairing codes)

#### POST `/devices/{device_id}/commands`

**Requires:** `X-CSRF-Token` header

**Request:**
```json
{
  "child_id": "string",
  "command": "lock | unlock | bonus_15m | pause_2h",
  "message": "string? (required for lock)"
}
```

**Response 200:**
```json
{
  "feedback_title": "string",
  "feedback_detail": "string",
  "state": {}
}
```

---

## Device Enrollment / Pairing

| Method | Endpoint | Auth | Description | Status |
|--------|----------|------|-------------|--------|
| POST | `/pairing/generate` | Cookie | Generate pairing code | ✅ |
| POST | `/pairing/verify` | None (Agent) | Verify pairing code | ✅ |

#### POST `/pairing/generate`

**Requires:** `X-CSRF-Token` header

**Request:**
```json
{
  "child_id": "string",
  "device_name": "string"
}
```

**Response 200:**
```json
{
  "code": "string (8 chars A-Z0-9)",
  "expires_in_seconds": 600,
  "child_name": "string",
  "device_name": "string",
  "state": {}
}
```

**Security:** HMAC-SHA256 with pepper, 10-min expiry, max 5 attempts, single-use

#### POST `/pairing/verify` (Agent → Server)

**Request:**
```json
{
  "child_id": "string",
  "code": "string (8 chars)"
}
```

**Response 200:**
```json
{
  "device": { "id": "string", "child_id": "string", "name": "string", ... },
  "device_token": "string (plaintext, returned once!)",
  "state": {}
}
```

**Errors:** 410 (expired), 422 (invalid/exhausted code or validation failure, e.g. malformed `code`)

---

## Heartbeat API (Agent → Server)

| Method | Endpoint | Auth | Description | Status |
|--------|----------|------|-------------|--------|
| POST | `/heartbeat` | Device Token | Agent heartbeat | ✅ |

#### POST `/heartbeat`

**Auth:** `Authorization: Bearer <device_token>`

**Request:**
```json
{
  "is_locked": "boolean?",
  "lock_message": "string?",
  "paused_until": "ISO8601?",
  "used_today_min": "number?",
  "policy_version": "number",
  "agent_version": "string?",
  "os_version": "string?",
  "ip_address": "string?"
}
```

**Response 200:**
```json
{
  "policy_version": "number",
  "policy_updated": "boolean",
  "commands": [],
  "server_time": "ISO8601"
}
```

**Security:** Validates the Device Token (SHA-256 hash lookup), updates `last_seen_at`, and returns the latest active policy version. `policy_updated` is computed by the Backend by comparing the latest active version with the applied version recorded *before* this request — the `policy_version` claimed in the current request is stored as telemetry only and is not treated as proof that a policy was applied. Agent-reported `is_locked`/`lock_message`/`paused_until` are ignored (Parent-authoritative via device commands). No Origin/Referer or CSRF header is required: those protections apply to the Dashboard's cookie session, not to this Bearer-token endpoint.

**Errors:** 401 (invalid/missing token), 422 (validation failure — the request does not update device state)

---

## Policies CRUD

| Method | Endpoint | Auth | Description | Status |
|--------|----------|------|-------------|--------|
| GET | `/children/{child_id}/policies` | Cookie | List policies | ✅ |
| GET | `/children/{child_id}/policies/active` | Cookie | Get active policy | ✅ |
| GET | `/children/{child_id}/policies/{policy_id}` | Cookie | Get policy details | ✅ |
| POST | `/children/{child_id}/policies` | Cookie | Create policy | ✅ |
| PATCH | `/children/{child_id}/policies/{policy_id}` | Cookie | Update policy (new version) | ✅ |
| POST | `/children/{child_id}/policies/{policy_id}/activate` | Cookie | Activate policy | ✅ |
| GET | `/children/{child_id}/policies/{policy_id}/integrity` | Cookie | Get policy integrity | ✅ |

#### GET `/children/{child_id}/policies`

**Response 200:**
```json
{
  "policies": [
    {
      "id": "string",
      "child_id": "string",
      "name": "string",
      "version": "number",
      "is_active": "boolean",
      "weekday_limit_min": "number",
      "weekend_limit_min": "number",
      "group_limits": { "study_unlimited": "boolean", "study_min": "number", "games_min": "number", "entertainment_min": "number" },
      "schedule_matrix": "number[][]",
      "app_rules": "object[]",
      "blocked_web_categories": "string[]",
      "safe_search_enabled": "boolean",
      "created_by_parent_id": "string?",
      "created_at": "ISO8601"
    }
  ]
}
```

#### POST `/children/{child_id}/policies`

**Requires:** `X-CSRF-Token` header

**Request:** Full policy object (name, limits, schedule_matrix, app_rules, blocked_web_categories, safe_search_enabled)

**Response 201:** Policy object (version = max existing version + 1, is_active = false)

#### PATCH `/children/{child_id}/policies/{policy_id}`

**Requires:** `X-CSRF-Token` header

**Request:** Partial policy object (only provided fields updated)

**Response 200:** New policy object (new version = max existing version + 1, is_active = false; activate it to make it the child's active policy)

#### POST `/children/{child_id}/policies/{policy_id}/activate`

**Requires:** `X-CSRF-Token` header

**Response 200:**
```json
{ "policy_version": "number", "state": {} }
```

#### GET `/children/{child_id}/policies/{policy_id}/integrity`

**Response 200:**
```json
{
  "policy_id": "string",
  "version": "number",
  "checksum": "string (SHA-256)",
  "algorithm": "SHA-256",
  "hmac_signature": "string (HMAC-SHA256)",
  "hmac_algorithm": "HMAC-SHA256"
}
```

> Note: this Parent-facing endpoint returns the legacy HMAC fields shown above. It is not the Agent download channel: the Agent uses `GET /api/agent/policy` (below), where production policy integrity is SHA-256 checksum + Ed25519 signature — HMAC is not the production Agent signing mechanism.

---

## Policy Integrity (Agent)

| Method | Endpoint | Auth | Description | Status |
|--------|----------|------|-------------|--------|
| GET | `/api/agent/policy` | Bearer Device Token | Download the active policy for the authenticated device's child | ✅ |

The Child is determined by the Backend from the Device resolved via the Device Token; the Agent does not send a Child ID and cannot override it. No Origin/Referer or CSRF header is required.

**Response 200:**
```json
{
  "policy": { "...full policy object..." },
  "policy_version": "number",
  "checksum": "string (SHA-256 hex of the canonical policy JSON)",
  "signature": "string (base64 Ed25519 signature over the same canonical JSON)",
  "signature_algorithm": "Ed25519",
  "key_id": "string (signing key identifier)"
}
```

The canonical policy JSON contains exactly 12 fields: `child_id`, `name`, `version`, `weekday_limit_min`, `weekend_limit_min`, `group_limits`, `schedule_matrix`, `app_rules`, `blocked_web_categories`, `blocked_domains`, `allowed_domains`, `safe_search_enabled` — serialized with sorted keys and compact separators. The Agent recomputes the SHA-256 checksum and verifies the Ed25519 signature against its configured public key (and `key_id`, when configured) before accepting the policy. In production the Backend always signs with Ed25519; HMAC-SHA256 appears only as a backend development fallback when no Ed25519 keys are configured, and such policies must not be treated as production-verified.

**Agent verification environment (fail-closed):**
- Production (`OGK_ENV=production`, default) requires a valid Ed25519 public key (`OGK_ED25519_PUBLIC_KEY_PEM`) and optional key ID. A missing or invalid key fails startup validation or policy verification before any policy is applied. HMAC-SHA256 and checksum-only are never accepted as production substitutes.
- Development (`OGK_ENV=development`) may use SHA-256 checksum-only only when `OGK_ALLOW_CHECKSUM_ONLY_DEV=1` is explicitly set. Without that flag, development also requires Ed25519. An invalid key fails closed even when the fallback flag is set.
- A failed verification never replaces the active policy; the agent keeps the last verified policy and logs the failure.

**Errors:** 401 (invalid/missing Device Token), 404 (no active policy for the device's child), verification failure (policy not applied; previous policy retained).

---

## Audit Logs

| Method | Endpoint | Auth | Description | Status |
|--------|----------|------|-------------|--------|
| GET | `/audit-logs` | Cookie | Query audit logs (paginated) | ✅ |
| GET | `/audit-logs/{log_id}` | Cookie | Get audit log detail | ✅ |

#### GET `/audit-logs`

**Query Params:** `action?`, `target_type?`, `target_id?`, `child_id?`, `start_date?`, `end_date?`, `page?`, `page_size?`

**Response 200:**
```json
{
  "logs": [
    {
      "id": "number",
      "parent_id": "string",
      "child_id": "string?",
      "actor": "string",
      "action": "string",
      "target_type": "string?",
      "target_id": "string?",
      "target": "string?",
      "old_value": "object?",
      "new_value": "object?",
      "ip_address": "string?",
      "created_at": "ISO8601"
    }
  ],
  "total": "number",
  "page": "number",
  "page_size": "number"
}
```

**Actions:** `register`, `child_created`, `child_deleted`, `delete_child_data`, `device_created`, `device_deleted`, `device_paired`, `device_revoked`, `device_command`, `policy_created`, `policy_updated`, `policy_activated`, `pairing_generated`, `pairing_verified`

**Security:** Sanitizes sensitive data (passwords, tokens), parent-only access, immutable (no DELETE/PATCH endpoints)

---

## Error Response Format

All errors follow RFC 7807 / FastAPI default:

```json
{
  "detail": "Human-readable error message"
}
```

**HTTP Status Codes:**
- 200 OK
- 201 Created
- 204 No Content
- 400 Bad Request (validation)
- 401 Unauthorized (invalid/missing session)
- 403 Forbidden (CSRF fail, invalid origin, insufficient perms)
- 404 Not Found
- 409 Conflict (duplicate email, version conflict)
- 410 Gone (pairing code expired)
- 422 Unprocessable Entity (semantic validation)
- 429 Too Many Requests (rate limit, account locked)
- 500 Internal Server Error

---

## Security Requirements Met

| Requirement | Implementation |
|-------------|----------------|
| Parent authentication required | Cookie-based session validation |
| Ownership validation | Parent → Child → Device/Policy chain via `ownership.py` |
| No client-trusted IDs | All IDs validated server-side via ownership chain |
| No cross-parent access | 404 for foreign resources (prevents enumeration) |
| CSRF protection | Double-submit cookie on Dashboard cookie-session mutating endpoints |
| Origin validation | `ALLOWED_ORIGINS` config on Dashboard cookie-session mutating requests (Bearer Device Token endpoints do not require Origin/Referer) |
| Device token security | SHA-256 hash stored, never returned after pairing |
| Pairing code security | HMAC-SHA256 with pepper, 10-min expiry, max 5 attempts, single-use |
| Policy integrity | SHA-256 checksum + Ed25519 signature (production, required); checksum-only only with explicit OGK_ENV=development and OGK_ALLOW_CHECKSUM_ONLY_DEV=1 |
| Audit log sanitization | Removes passwords, tokens, secrets from old/new values |
| Audit log immutability | No DELETE/PATCH endpoints |
| Input validation | Pydantic schemas with strict constraints |
| Database constraints | FK cascade, partial unique indexes, CHECK constraints |

---

## Data Integrity

| Constraint | Implementation |
|------------|----------------|
| Single active policy per child | Partial unique index on `policies(child_id) WHERE is_active` |
| FK cascade on delete | `child → devices/events/policies/pairing_codes/access_requests` |
| Device token hash | SHA-256 stored, never plaintext |
| Pairing code hash | HMAC-SHA256 with pepper |
| Policy version monotonic | max(existing version) + 1 per child, never reused |
| Policy checksum | SHA-256 canonical JSON |
| Policy signature | Ed25519 (production); HMAC-SHA256 development fallback only |

---

## Events

| Method | Endpoint | Auth | Description | Status |
|--------|----------|------|-------------|--------|
| POST | `/events` | Device Token | Ingest a single telemetry event | ✅ |
| POST | `/events/batch` | Device Token | Ingest a batch of telemetry events | ✅ |
| GET | `/events` | Cookie | List events for a child (paginated) | ✅ |
| GET | `/events/{event_id}` | Cookie | Get event details by ID | ✅ |

#### POST `/events`

**Auth:** `Authorization: Bearer <device_token>`

**Request:**
```json
{
  "ts": "ISO 8601",
  "device_id": "string",
  "child_id": "string",
  "type": "app_start | domain_query | blocked_app | blocked_domain | ...",
  "subject": "string",
  "duration_sec": "number",
  "policy_id": "string?"
}
```

**Response 201:** Event object (`id`, `device_id`, `child_id`, `type`, `subject`, `duration_sec`, `created_at`, ...)

**Idempotency:** `Idempotency-Key` header prevents duplicates on retry. Keys are **scoped to the authenticated device** — one device can never resolve another device's key.

- Identical retry (same device + same key + same logical payload): returns the existing event with **200** (no duplicate created).
- Same device + same key + **different** logical payload: **409 Conflict** ("Idempotency key already used with a different payload"). No second event is created.
- Different device + same key: treated as a distinct key; creates a separate event (no cross-device leakage).
- A database-level partial unique index on `(device_id, idempotency_key) WHERE idempotency_key IS NOT NULL` enforces uniqueness against concurrent duplicates.

Events without an `Idempotency-Key` are not idempotency-protected (content-hash dedup within a single request only).

**Errors:** 401 (invalid token), 403 (device/child mismatch), 409 (idempotency key conflict), 422 (future timestamp, invalid policy)

#### POST `/events/batch`

**Auth:** `Authorization: Bearer <device_token>`

**Request:** array of event objects (same fields as `/events`)

**Response 200:** array of ingested event objects

**Idempotency:** this endpoint does **not** accept an `Idempotency-Key` header and does not apply per-event idempotency keys. Each event is deduplicated within this request by content hash and validated against device ownership. Cross-request idempotency (retries of the whole batch) is not supported; use `POST /events` with an `Idempotency-Key` when idempotent single-event ingestion is required. Ownership and integrity checks apply to every event in the batch.

**Errors:** 401, 403, 422

#### GET `/events`

**Query Params:** `child_id`, `type?`, `start_date?`, `end_date?`, `page?`, `page_size?`

**Response 200:**
```json
{
  "events": [ {...event objects...} ],
  "total": "number",
  "page": "number",
  "page_size": "number"
}
```

**Errors:** 401, 404 (child not found or access denied)

#### GET `/events/{event_id}`

**Query Params:** `child_id` (for ownership validation)

**Response 200:** Event object

**Errors:** 401, 404 (event not found or access denied)

---

## Commands

| Method | Endpoint | Auth | Description | Status |
|--------|----------|------|-------------|--------|
| GET | `/commands` | Cookie | List commands for a device (paginated) | ✅ |
| POST | `/commands/{command_id}/ack` | Device Token | Acknowledge a pending command | ✅ |

#### GET `/commands`

**Query Params:** `device_id`, `status?`, `page?`, `page_size?`

**Response 200:**
```json
{
  "commands": [
    {
      "id": "string",
      "device_id": "string",
      "command_type": "lock | unlock | bonus_15m | pause_2h",
      "status": "pending | acknowledged | expired | rejected",
      "parameters": "object",
      "issued_by": "string?",
      "expires_at": "ISO8601?",
      "acknowledged_at": "ISO8601?",
      "created_at": "ISO8601"
    }
  ],
  "total": "number",
  "page": "number",
  "page_size": "number"
}
```

**Errors:** 401, 404 (device not found or access denied)

#### POST `/commands/{command_id}/ack`

**Auth:** `Authorization: Bearer <device_token>`

**Response 200:**
```json
{
  "id": "string",
  "status": "acknowledged",
  "acknowledged_at": "ISO8601"
}
```

**Errors:** 401, 404 (command not found), 422 (not pending or expired)

---

## Reports

| Method | Endpoint | Auth | Description | Status |
|--------|----------|------|-------------|--------|
| GET | `/reports/usage/daily` | Cookie | Daily usage per child (minutes) | ✅ |
| GET | `/reports/usage/weekly` | Cookie | Weekly usage per child (minutes) | ✅ |
| GET | `/reports/top-apps` | Cookie | Top 10 apps by usage duration | ✅ |
| GET | `/reports/top-domains` | Cookie | Top 10 domains by query count | ✅ |
| GET | `/reports/blocked-count` | Cookie | Count of blocked events | ✅ |
| GET | `/reports/quota-usage` | Cookie | Quota usage vs active policy limits | ✅ |
| GET | `/reports/child-activity` | Cookie | Overall child activity summary | ✅ |
| GET | `/reports/device-status` | Cookie | Device status for all children | ✅ |
| GET | `/reports/unlock-requests` | Cookie | Pending unlock / extra-time requests | ✅ |
| GET | `/reports/audit-history` | Cookie | Audit history (alias to audit logs) | ✅ |
| POST | `/reports/retention/run` | Cookie | Run data retention (delete old events) | ✅ |
| DELETE | `/reports/children/{child_id}/data` | Cookie | Delete all activity telemetry events for a specific child | ✅ |

All report endpoints take `child_id` query param (except `/reports/device-status`, `/reports/audit-history`, `/reports/retention/run`, and `/reports/children/{child_id}/data`) and optional `start_date`/`end_date` (ISO 8601).

**Errors:** 401, 404 (child not found or access denied)

#### GET `/reports/quota-usage`

**Query Params:** `child_id`

**Response 200:**
```json
{
  "child_id": "string",
  "policy_version": "number",
  "used_today_min": "number",
  "bonus_today_min": "number (integer daily bonus minutes granted today)",
  "limit_min": "number (effective daily limit = active policy weekday/weekend limit + bonus_today_min)",
  "remaining_min": "number",
  "exceeded": "boolean"
}
```

#### DELETE `/reports/children/{child_id}/data`

**Requires:** Authenticated parent `ogk_session` cookie + `X-CSRF-Token` header (double-submit `ogk_csrf` + `ALLOWED_ORIGINS` check) + strict `parent_id` ownership check on `child_id`.

**Response 200:**
```json
{
  "deleted_events": "number",
  "child_id": "string"
}
```

**Behavior:** Deletes all `Event` rows belonging to `child_id`, records an immutable `AuditLog` entry (`action = "delete_child_data"`), and commits cleanly.

**Errors:** 401 (unauthenticated), 403 (missing/invalid CSRF token or invalid Origin), 404 (child not found or owned by another parent)

---

## Access Requests

| Method | Endpoint | Auth | Description | Status |
|--------|----------|------|-------------|--------|
| GET | `/access-requests` | Cookie | List access requests (paginated) | ✅ |
| POST | `/access-requests` | Device Token | Create an access request | ✅ |
| PATCH | `/access-requests/{request_id}` | Cookie | Resolve an access request | ✅ |

#### GET `/access-requests`

**Query Params:** `child_id?`, `status?`, `page?`, `page_size?`

**Response 200:**
```json
{
  "total": "number",
  "page": "number",
  "page_size": "number",
  "requests": [
    {
      "id": "string",
      "child_id": "string",
      "device_id": "string",
      "request_type": "extra_time | false_positive",
      "requested_value": "string",
      "reason": "string",
      "status": "pending | approved | rejected",
      "parent_reply": "string?",
      "handled_by": "string?",
      "created_at": "ISO8601?",
      "resolved_at": "ISO8601?"
    }
  ]
}
```

#### POST `/access-requests`

**Auth:** `Authorization: Bearer <device_token>`

**Device identity:** The authenticated device (resolved from the Bearer device token) is the source of truth. The client-supplied `device_id` is accepted **only** if it equals the authenticated device's `id`; otherwise the request is rejected with **403**. The persisted `AccessRequest.device_id` always equals the authenticated device's `id` — never an untrusted client-supplied identifier. The authenticated device must also belong to the specified `child_id`.

**Query Params:** `child_id`, `device_id`, `request_type` (`extra_time | false_positive`), `requested_value`, `reason`

**Response 201:** Created access request object

**Errors:** 401 (invalid or revoked device token), 403 (device_id does not match authenticated device, or device does not belong to child), 404 (child not found)

#### PATCH `/access-requests/{request_id}`

**Query Params:** `status` (`approved | rejected`)

**Response 200:** Updated access request object

**Errors:** 401, 404 (request not found or access denied)

---

## Version History

| Version | Date | Changes |
|---------|------|---------|
| 0.1 | 2026-12-06 | Initial draft from mock implementation |
| 0.2 | 2026-12-06 | Auth endpoints implemented (Checkpoint 7) |
| 0.3 | 2026-12-07 | Children CRUD (Checkpoint 8.1) |
| 0.4 | 2026-12-07 | Devices, Pairing, Heartbeat, Policies, Audit Log (Checkpoint 8.2) |
| 0.5 | 2026-12-19 | Events, Commands, Reports, Access Requests backend completion |
| 0.6 | 2026-12-19 | Access Request device-identity enforcement; device-scoped event idempotency + unique index (revision e5f6a7b8c9d0) |
