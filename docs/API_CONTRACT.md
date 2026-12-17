# API Contract

**Project:** OpenGuard Kids  
**Purpose:** Contract between Backend (TV2), Dashboard (TV1/TV3), Windows Agent (TV2)  
**Status:** ✅ Implemented (Checkpoint 8.2)  
**Auth Status:** ✅ Implemented (Checkpoint 7 + 7.1)

---

## Authentication

- **Session:** HttpOnly Secure Cookie (`ogk_session`) — SQLite-backed, 12h expiry, server-side revocation
- **CSRF:** Double-submit cookie — `ogk_csrf` cookie (NOT HttpOnly) + `X-CSRF-Token` header on mutating requests
- **Device Auth:** `Authorization: Bearer <device_token>` (HMAC-SHA256 hash stored in DB)

**Session Storage:** SQLite `sessions` table with SHA-256 hashed tokens. Supports per-session revocation (logout) and mass revocation.

**CSRF Delivery:** `ogk_csrf` cookie is **NOT HttpOnly** so frontend JavaScript can read it and send via `X-CSRF-Token` header.

**Origin Validation:** All mutating requests validated against `ALLOWED_ORIGINS` config.

---

## Base URL

```
Development:  http://localhost:8000
Production:   https://api.openguardkid.local
```

All endpoints prefixed with `/api`.

---

## Endpoints

### Auth

| Method | Endpoint | Auth | Description | Status |
|--------|----------|------|-------------|--------|
| POST | `/api/auth/register` | None | Register parent account | ✅ |
| POST | `/api/auth/login` | None | Login, set session cookie | ✅ |
| POST | `/api/auth/logout` | Cookie | Logout, clear session | ✅ |
| GET | `/api/auth/me` | Cookie | Get current user session | ✅ |

#### POST `/api/auth/register`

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

#### POST `/api/auth/login`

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

#### POST `/api/auth/logout`

**Requires:** `X-CSRF-Token` header (CSRF protected)

**Response 200:**
```json
{ "ok": true }
```

**Cookies:** Clears `ogk_session` and `ogk_csrf`, revokes session server-side

#### GET `/api/auth/me`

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
| GET | `/api/children` | Cookie | List children | ✅ |
| POST | `/api/children` | Cookie | Create child | ✅ |
| GET | `/api/children/{child_id}` | Cookie | Get child details | ✅ |
| PATCH | `/api/children/{child_id}` | Cookie | Update child | ✅ |
| DELETE | `/api/children/{child_id}` | Cookie | Delete child | ✅ |

#### GET `/api/children`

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

#### POST `/api/children`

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

#### GET `/api/children/{child_id}`

**Response 200:** Child object

**Errors:** 401, 404 (not found or access denied)

#### PATCH `/api/children/{child_id}`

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

#### DELETE `/api/children/{child_id}`

**Requires:** `X-CSRF-Token` header

**Response 204** (cascades to devices, events, policies, etc.)

**Errors:** 401, 403 (CSRF), 404

---

## Devices CRUD

| Method | Endpoint | Auth | Description | Status |
|--------|----------|------|-------------|--------|
| GET | `/api/devices` | Cookie | List devices | ✅ |
| GET | `/api/devices/{device_id}` | Cookie | Get device details | ✅ |
| GET | `/api/devices/{device_id}/status` | Cookie | Get device status | ✅ |
| PATCH | `/api/devices/{device_id}` | Cookie | Update device | ✅ |
| DELETE | `/api/devices/{device_id}` | Cookie | Delete/revoke device | ✅ |
| POST | `/api/devices/{device_id}/commands` | Cookie | Send emergency command | ✅ |

#### GET `/api/devices`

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

#### GET `/api/devices/{device_id}/status?child_id=...`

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

#### PATCH `/api/devices/{device_id}`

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

#### DELETE `/api/devices/{device_id}`

**Requires:** `X-CSRF-Token` header

**Response 204** (cascades to events, pairing codes)

#### POST `/api/devices/{device_id}/commands`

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
| POST | `/api/pairing/generate` | Cookie | Generate pairing code | ✅ |
| POST | `/api/pairing/verify` | None (Agent) | Verify pairing code | ✅ |

#### POST `/api/pairing/generate`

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

#### POST `/api/pairing/verify` (Agent → Server)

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

**Errors:** 410 (expired), 422 (invalid/exhausted), 404 (not found)

---

## Heartbeat API (Agent → Server)

| Method | Endpoint | Auth | Description | Status |
|--------|----------|------|-------------|--------|
| POST | `/api/heartbeat` | Device Token | Agent heartbeat | ✅ |

#### POST `/api/heartbeat`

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

**Security:** Validates device token (HMAC-SHA256), updates `last_seen_at`, returns latest policy version

**Errors:** 401 (invalid/missing token), 403 (invalid origin)

---

## Policies CRUD

| Method | Endpoint | Auth | Description | Status |
|--------|----------|------|-------------|--------|
| GET | `/api/children/{child_id}/policies` | Cookie | List policies | ✅ |
| GET | `/api/children/{child_id}/policies/active` | Cookie | Get active policy | ✅ |
| GET | `/api/children/{child_id}/policies/{policy_id}` | Cookie | Get policy details | ✅ |
| POST | `/api/children/{child_id}/policies` | Cookie | Create policy | ✅ |
| PATCH | `/api/children/{child_id}/policies/{policy_id}` | Cookie | Update policy (new version) | ✅ |
| POST | `/api/children/{child_id}/policies/{policy_id}/activate` | Cookie | Activate policy | ✅ |
| GET | `/api/children/{child_id}/policies/{policy_id}/integrity` | Cookie | Get policy integrity | ✅ |

#### GET `/api/children/{child_id}/policies`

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

#### POST `/api/children/{child_id}/policies`

**Requires:** `X-CSRF-Token` header

**Request:** Full policy object (name, limits, schedule_matrix, app_rules, blocked_web_categories, safe_search_enabled)

**Response 201:** Policy object (version = count + 1, is_active = false)

#### PATCH `/api/children/{child_id}/policies/{policy_id}`

**Requires:** `X-CSRF-Token` header

**Request:** Partial policy object (only provided fields updated)

**Response 200:** New policy object (new version = count + 1, is_active = false)

#### POST `/api/children/{child_id}/policies/{policy_id}/activate`

**Requires:** `X-CSRF-Token` header

**Response 200:**
```json
{ "policy_version": "number", "state": {} }
```

#### GET `/api/children/{child_id}/policies/{policy_id}/integrity`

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

---

## Policy Integrity (Agent)

| Method | Endpoint | Auth | Description | Status |
|--------|----------|------|-------------|--------|
| GET | `/api/children/{child_id}/policies/active` | Cookie | Get active policy for Agent | ✅ |

**Response 200:**
```json
{
  "policy": { ...full policy object... },
  "policy_version": "number",
  "hmac_signature": "string (HMAC-SHA256)"
}
```

---

## Audit Logs

| Method | Endpoint | Auth | Description | Status |
|--------|----------|------|-------------|--------|
| GET | `/api/audit-logs` | Cookie | Query audit logs (paginated) | ✅ |
| GET | `/api/audit-logs/{log_id}` | Cookie | Get audit log detail | ✅ |

#### GET `/api/audit-logs`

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

**Actions:** `register`, `child_created`, `child_deleted`, `device_created`, `device_deleted`, `device_paired`, `device_revoked`, `device_command`, `policy_created`, `policy_updated`, `policy_activated`, `pairing_generated`, `pairing_verified`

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
| CSRF protection | Double-submit cookie on all mutating endpoints |
| Origin validation | `ALLOWED_ORIGINS` config on all mutating requests |
| Device token security | HMAC-SHA256 hash stored, never returned after pairing |
| Pairing code security | HMAC-SHA256 with pepper, 10-min expiry, max 5 attempts, single-use |
| Policy integrity | HMAC-SHA256 signing, SHA-256 checksum |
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
| Policy version monotonic | Count-based versioning, no gaps |
| Policy checksum | SHA-256 canonical JSON |
| Policy HMAC | HMAC-SHA256 with server secret |

---

## Version History

| Version | Date | Changes |
|---------|------|---------|
| 0.1 | 2026-12-06 | Initial draft from mock implementation |
| 0.2 | 2026-12-06 | Auth endpoints implemented (Checkpoint 7) |
| 0.3 | 2026-12-07 | Children CRUD (Checkpoint 8.1) |
| 0.4 | 2026-12-07 | Devices, Pairing, Heartbeat, Policies, Audit Log (Checkpoint 8.2) |
