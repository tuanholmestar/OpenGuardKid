# Backend Architecture Documentation

**Project:** OpenGuard Kids  
**Version:** MVP (Modular Monolith)  
**Status:** ✅ Implemented / 📋 Designed / ❌ Not Started

---

## Architecture Overview

```
┌─────────────────────────────────────────────────────────────────┐
│                    OPEN GUARD KIDS BACKEND                      │
│                      Modular Monolith                           │
├─────────────────────────────────────────────────────────────────┤
│  ┌──────────────┐  ┌──────────────┐  ┌──────────────┐          │
│  │   FastAPI    │  │   SQLAlchemy │  │   Alembic    │          │
│  │   App        │◄─┤   ORM        │◄─┤   Migrations │          │
│  └──────┬───────┘  └──────┬───────┘  └──────┬───────┘          │
│         │                 │                 │                   │
│         ▼                 ▼                 ▼                   │
│  ┌──────────────────────────────────────────────────────────┐  │
│  │                    SQLite Database                        │  │
│  │  (WAL mode, FK=ON, busy_timeout=5000ms)                   │  │
│  └──────────────────────────────────────────────────────────┘  │
└─────────────────────────────────────────────────────────────────┘
                               ▲
                               │ HTTP + Cookie (HttpOnly)
                               │ CSRF Token (X-CSRF-Token)
                               ▼
┌─────────────────────────────────────────────────────────────────┐
│                    REACT DASHBOARD (TV1/TV3)                    │
│  Mock Mode (VITE_USE_MOCK=true) ↔ Real API Mode                │
└─────────────────────────────────────────────────────────────────┘
                               ▲
                               │ HTTPS + Device Token
                               ▼
┌─────────────────────────────────────────────────────────────────┐
│                    WINDOWS AGENT (TV2)                          │
│  Telemetry Events │ Policy Sync │ Commands (Lock/Unlock)       │
└─────────────────────────────────────────────────────────────────┘
```

---

## Directory Structure

```
backend/
├── app/
│   ├── api/                    # API Routes (✅ All implemented)
│   │   ├── __init__.py         # ✅ Exports all routers
│   │   ├── health.py           # ✅ GET /health
│   │   ├── auth.py             # ✅ Auth endpoints (register, login, logout, me)
│   │   ├── children.py         # ✅ Children CRUD (Checkpoint 8.1)
│   │   ├── devices.py          # ✅ Devices CRUD + Commands (Checkpoint 8.2)
│   │   ├── pairing.py          # ✅ Device Enrollment/Pairing (Checkpoint 8.2)
│   │   ├── heartbeat.py        # ✅ Heartbeat API (Checkpoint 8.2)
│   │   ├── policies.py         # ✅ Policies CRUD + Versioning + Integrity (Checkpoint 8.2)
│   │   └── audit_log.py        # ✅ Audit Log API (Checkpoint 8.2)
│   ├── core/                   # Core Configuration & Database (✅)
│   │   ├── __init__.py
│   │   ├── config.py           # ✅ Paths, DATABASE_URL, SQLite settings, session/CSRF/CORS/pairing config
│   │   └── database.py         # ✅ Engine, SessionLocal, Base, get_db()
│   ├── models/                 # SQLAlchemy ORM Models (✅ 9 tables)
│   │   ├── __init__.py         # ✅ Exports all models + types
│   │   ├── parent.py           # ✅ Parent accounts
│   │   ├── child.py            # ✅ Child profiles
│   │   ├── device.py           # ✅ Windows devices
│   │   ├── policy.py           # ✅ Versioned policies + JSON validation
│   │   ├── event.py            # ✅ Telemetry events (7 fields)
│   │   ├── audit_log.py        # ✅ Immutable audit trail
│   │   ├── pairing_code.py     # ✅ HMAC-SHA256 pairing codes
│   │   ├── access_request.py   # ✅ Child override requests
│   │   ├── session.py          # ✅ SQLite-backed sessions (SHA-256 hashed tokens)
│   │   ├── types.py            # ✅ UTCDateTime, utc_now()
│   │   └── validators.py       # ✅ Pydantic JSON validators
│   ├── schemas/                # Pydantic Request/Response Schemas (✅ All)
│   │   ├── __init__.py         # ✅ Exports all schemas
│   │   ├── auth.py             # ✅ Auth request/response schemas
│   │   ├── children.py         # ✅ Children CRUD schemas
│   │   ├── devices.py          # ✅ Device CRUD + command schemas
│   │   ├── pairing.py          # ✅ Pairing schemas
│   │   ├── heartbeat.py        # ✅ Heartbeat schemas
│   │   ├── policies.py         # ✅ Policy CRUD + integrity schemas
│   │   └── audit_log.py        # ✅ Audit log schemas
│   ├── services/               # Business Logic Services (✅ All)
│   │   ├── __init__.py
│   │   ├── auth.py             # ✅ Auth service (hash, SQLite session, CSRF, rate limit, origin validation)
│   │   ├── ownership.py        # ✅ Parent→Child→Device/Policy ownership chain
│   │   ├── pairing.py          # ✅ Pairing code generation/verification (HMAC-SHA256)
│   │   ├── policy_integrity.py # ✅ Policy HMAC-SHA256 signing + checksum
│   │   └── audit_log.py        # ✅ Audit log service (sanitization, IP extraction)
│   └── main.py                 # ✅ FastAPI app entry point
├── tests/                      # Pytest Test Suite (✅ 280 tests passing)
│   ├── __init__.py
│   ├── conftest.py             # ✅ Shared fixtures (temp DB, session, TestClient)
│   ├── test_models.py          # ✅ 23 model tests
│   ├── test_health.py          # ✅ 11 health + fixture tests
│   ├── test_auth.py            # ✅ 83 auth tests
│   ├── test_children.py        # ✅ 31 Children CRUD tests
│   ├── test_devices.py         # ✅ 39 Device CRUD + Command tests
│   ├── test_pairing.py         # ✅ 24 Pairing tests
│   ├── test_heartbeat.py       # ✅ 15 Heartbeat tests
│   ├── test_policies.py        # ✅ 43 Policy CRUD + Versioning + Integrity tests
│   └── test_audit_log.py       # ✅ 18 Audit Log tests
├── alembic/                    # Database Migrations (✅)
│   ├── env.py                  # ✅ Configured with project settings
│   ├── script.py.mako
│   └── versions/
│       └── cc9bccfd30da_initial_migration_create_all_tables.py  # ✅
├── alembic.ini                 # ✅ Alembic config
├── requirements.txt            # ✅ Dependencies (incl. alembic, passlib, email-validator, httpx)
└── data/                       # SQLite database (runtime)
    └── openguard_kids.db       # (created on first run)
```

---

## Component Status

| Component | Status | Description |
|-----------|--------|-------------|
| FastAPI App | ✅ | Running with health check + auth + all CRUD |
| SQLite WAL | ✅ | `journal_mode=WAL`, `foreign_keys=ON`, `busy_timeout=5000` |
| SQLAlchemy 2.1 | ✅ | Declarative models, async-ready |
| Alembic | ✅ | Initial migration created |
| 9 Models | ✅ | Parent, Child, Device, Policy, Event, AuditLog, PairingCode, AccessRequest, Session |
| UTCDateTime | ✅ | Timezone-aware, rejects naive, normalizes to UTC |
| JSON Validation | ✅ | Pydantic validators on Policy fields |
| Partial Unique Index | ✅ | One active policy per child (SQLite `WHERE`) |
| Event Privacy | ✅ | No URLs, no content in `subject` |
| Cascade/Soft Delete | ✅ | ORM cascade + FK ondelete aligned |
| Pytest Fixtures | ✅ | temp DB, session, TestClient, dependency override |
| Model Tests | ✅ | 23 tests passing |
| Health Tests | ✅ | 11 tests passing |
| Auth Tests | ✅ | 83 tests passing (hashing, session, register, login, logout, me, CSRF, rate limit) |
| Children CRUD Tests | ✅ | 31 tests passing |
| Device CRUD Tests | ✅ | 39 tests passing |
| Pairing Tests | ✅ | 24 tests passing |
| Heartbeat Tests | ✅ | 15 tests passing |
| Policy CRUD Tests | ✅ | 43 tests passing |
| Audit Log Tests | ✅ | 18 tests passing |
| **Total Tests** | ✅ | **280 passing** |

---

## Request Flow

### Dashboard → Backend (Cookie + CSRF)

```
1. Browser sends request with HttpOnly Cookie (session)
2. State-mutating requests (POST/PUT/PATCH/DELETE) include X-CSRF-Token header
3. FastAPI dependency validates CSRF + Origin for mutating requests
4. get_db() dependency provides SQLAlchemy Session
5. API route executes business logic via AuthService/OwnershipService
6. Session committed/rolled back automatically
7. Response returned as JSON with auth cookies
```

### Authentication Flow (Register/Login)

```
Register:
1. POST /api/auth/register with {full_name, email, password, confirm_password, consent_accepted}
2. Validate input (email format, password ≥10 chars, passwords match, consent accepted)
3. Check email uniqueness
4. Hash password with Argon2id
5. Create Parent record with consent_accepted_at
6. Create session (SQLite-backed) → session_token + csrf_token
7. Set cookies: ogk_session (HttpOnly), ogk_csrf (NOT HttpOnly for frontend access)
8. Return user info + DashboardState
9. Audit log: register action

Login:
1. POST /api/auth/login with {email, password}
2. Find parent by email (case-insensitive)
3. Check is_active
3. Check account lock (locked_until > now)
4. Verify password with Argon2id (timing-safe)
5. On failure: increment failed_login_attempts, lock after 5 attempts (15min)
6. On success: reset failed_login_attempts, locked_until
7. Create session (SQLite-backed) → session_token + csrf_token
8. Set cookies: ogk_session (HttpOnly), ogk_csrf (NOT HttpOnly)
9. Return user info + DashboardState
10. Audit log: login action
```

### Windows Agent → Backend (Device Token)

```
1. Agent starts, pairs via 8-char code (HMAC-SHA256 verified)
2. Device receives token_hash, stores securely
3. Periodic telemetry: POST /api/events (batch) with device_token
4. Policy sync: GET /api/policies/active?device_id=...
5. Commands: POST /api/devices/{id}/commands
6. Heartbeat: POST /api/heartbeat every 60s
7. Response: Lock, Unlock, Pause, Bonus, Policy Update
```

### Device Enrollment / Pairing Flow

```
1. Parent: POST /api/pairing/generate {child_id, device_name}
   → Returns 8-char code (HMAC-SHA256 + pepper, 10-min expiry, max 5 attempts)
2. Agent: POST /api/pairing/verify {child_id, code}
   → Returns device_id + device_token (plaintext, once only)
3. Device token stored by Agent (HMAC-SHA256 hash in DB)
4. Audit log: pairing_generated, pairing_verified
```

### Heartbeat Flow

```
1. Agent: POST /api/heartbeat (Authorization: Bearer <device_token>) every 60s
2. Server: Validates device token (HMAC-SHA256), updates last_seen_at
3. Server: Returns latest policy_version, policy_updated flag
4. Agent: Checks policy_updated, fetches new policy if needed
```

### Policy Versioning & Integrity Flow

```
1. Parent: POST /children/{child_id}/policies (creates v1, inactive)
2. Parent: PATCH /children/{child_id}/policies/{id} (creates v2, inactive)
3. Parent: POST /children/{child_id}/policies/{id}/activate (sets is_active=true, deactivates others)
4. Agent: GET /children/{child_id}/policies/active
   → Returns full policy + HMAC-SHA256 signature
5. Server: Computes SHA-256 checksum + HMAC-SHA256 on canonical policy JSON
6. Agent: Verifies HMAC-SHA256 using shared secret, checks version
```

### Audit Log Flow

```
1. Any mutating operation (create child, pair device, activate policy, etc.)
2. Service calls create_audit_log() with old/new values
3. Service sanitizes sensitive data (passwords, tokens, secrets)
4. Log stored with parent_id, child_id, actor, action, target_type, target_id, IP
5. Parent: GET /api/audit-logs (paginated, filterable)
6. Immutable: No DELETE/PATCH endpoints for audit logs
```

---

## Database Access Pattern

```
FastAPI Route
      │
      ▼
get_db() ──► SessionLocal() ──► Session
      │                          │
      │              ┌───────────┴───────────┐
      │              ▼                       ▼
      │         ORM Queries            Raw SQL (rare)
      │              │                       │
      │              ▼                       ▼
      │         Model Methods          text() queries
      │              │                       │
      └──────────────┴───────────┬───────────┘
                                 ▼
                        Session.commit()
                                 │
                     ┌───────────┴───────────┐
                     ▼                       ▼
               Success: 200 OK         Error: Rollback + 500/4xx
```

**Session Management:**
- `autoflush=False`, `autocommit=False`
- Dependency `get_db()` yields session, ensures `close()` in `finally`
- Test override replaces with test session (see `conftest.py`)

---

## Running the Backend

### Development

```bash
cd backend
# Install dependencies
pip install -r requirements.txt

# Run development server (auto-reload)
uvicorn app.main:app --reload --port 8000

# Health check
curl http://localhost:8000/health
# {"status":"ok","service":"OpenGuard Kids Backend"}

# Auth test
curl -X POST http://localhost:8000/api/auth/register \
  -H "Content-Type: application/json" \
  -d '{"full_name":"Test","email":"test@example.com","password":"SecurePass123","confirm_password":"SecurePass123","consent_accepted":true}'
```

### Database

```bash
# Run migrations
alembic upgrade head

# Create new migration after model changes
alembic revision --autogenerate -m "description"

# Downgrade
alembic downgrade -1

# Current revision
alembic current
```

### Tests

```bash
# Run all tests
pytest backend/tests/ -v

# Run specific test file
pytest backend/tests/test_models.py -v
pytest backend/tests/test_health.py -v
pytest backend/tests/test_auth.py -v
pytest backend/tests/test_children.py -v
pytest backend/tests/test_devices.py -v
pytest backend/tests/test_pairing.py -v
pytest backend/tests/test_heartbeat.py -v
pytest backend/tests/test_policies.py -v
pytest backend/tests/test_audit_log.py -v

# Run with coverage
pytest --cov=backend.app backend/tests/
```

---

## Configuration

**File:** `backend/app/core/config.py`

```python
BACKEND_DIR = Path(__file__).resolve().parents[2]
DATA_DIR = BACKEND_DIR / "data"
DATABASE_PATH = DATA_DIR / "openguard_kids.db"
DATABASE_URL = f"sqlite:///{DATABASE_PATH.as_posix()}"
SQLITE_BUSY_TIMEOUT_MS = 5_000

# Pairing settings
PAIRING_CODE_LENGTH = 8
PAIRING_CODE_CHARS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"
PAIRING_CODE_EXPIRY_SECONDS = 600  # 10 minutes
PAIRING_CODE_MAX_ATTEMPTS = 5
PAIRING_PEPPER = os.getenv("PAIRING_PEPPER", "dev-pepper-change-in-production")

# Policy integrity
POLICY_SIGNING_SECRET = os.getenv("POLICY_SIGNING_SECRET", "dev-policy-secret-change-in-production")
```

**SQLite Settings (applied on every connection):**
- `PRAGMA journal_mode=WAL` — Better concurrency
- `PRAGMA foreign_keys=ON` — Enforce FK constraints
- `PRAGMA busy_timeout=5000` — Wait 5s for locks

---

## Security Considerations

| Aspect | Implementation |
|--------|----------------|
| Passwords | Argon2id hashing via `passlib` (✅ implemented) |
| Sessions | HttpOnly Secure Cookies, SameSite=Lax, 12h expiry, SQLite-backed with SHA-256 hashed tokens (✅) |
| Session Revocation | Per-session (logout) + mass revocation via `revoke_all_user_sessions()` (✅) |
| CSRF | Double-submit cookie pattern (X-CSRF-Token header) + Origin validation (✅) |
| Device Auth | HMAC-SHA256 token, stored as hash (✅) |
| Pairing Codes | 8-char `[A-Z0-9]`, HMAC-SHA256 + pepper, 10-min expiry, max 5 attempts (✅) |
| Telemetry Privacy | No URLs, no content, bare domains only (✅ validator) |
| Audit Trail | Immutable, soft child reference preserved on delete (✅) |
| TOTP | Secret encryption placeholder (📋 TBD - needs encryption key) |
| Rate Limiting | Per-user: 5 failed attempts → 15min lockout (✅) |
| Policy Integrity | HMAC-SHA256 signing + SHA-256 checksum (✅) |
| Audit Sanitization | Removes passwords, tokens, secrets from old/new values (✅) |
| Audit Immutability | No DELETE/PATCH endpoints for audit logs (✅) |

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

## Implemented vs Designed vs Not Started

| Layer | Component | Status |
|-------|-----------|--------|
| **API** | Health Check (`GET /health`) | ✅ |
| **API** | Auth (register, login, logout, me) | ✅ |
| **API** | Auth (TOTP enable/verify) | 📋 TBD |
| **API** | Children CRUD | ✅ (Checkpoint 8.1) |
| **API** | Devices CRUD + Commands | ✅ (Checkpoint 8.2) |
| **API** | Device Pairing (generate, verify) | ✅ (Checkpoint 8.2) |
| **API** | Heartbeat API | ✅ (Checkpoint 8.2) |
| **API** | Policies CRUD + Versioning + Integrity | ✅ (Checkpoint 8.2) |
| **API** | Audit Logs (query, immutable) | ✅ (Checkpoint 8.2) |
| **Core** | Config, Database, UTCDateTime | ✅ |
| **Models** | All 9 tables + validators | ✅ |
| **Migrations** | Initial + upgrade/downgrade | ✅ |
| **Tests** | Model tests (23), Health tests (11), Auth tests (83), Children (31), Devices (39), Pairing (24), Heartbeat (15), Policies (43), Audit Log (18) | ✅ **280 total** |
| **Services** | Auth, Ownership, Pairing, Policy Integrity, Audit Log | ✅ |
| **Schemas** | Pydantic request/response models (all) | ✅ |

---

## Next Development Steps

1. **TOTP 2FA** — Encryption key management, secret storage, verification
2. **Access Requests** — Child submit, parent approve/reject (AccessRequest model exists)
3. **Events Ingestion** — Batch endpoint, validation, aggregation (Event model exists)
4. **Reports** — CSV/PDF export (models exist)
5. **Windows Agent** — Pairing flow, telemetry sender, command receiver
6. **Dashboard Integration** — Replace mock mode with real API calls
