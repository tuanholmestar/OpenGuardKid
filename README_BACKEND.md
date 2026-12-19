# OpenGuard Kids - Backend

Backend API for the OpenGuard Kids parental-control system. Provides REST endpoints for the Dashboard (TV1/TV3) and the Windows Agent (TV2), covering authentication, children/device management, telemetry event ingestion, commands, reports, access requests, audit logging, policy integrity, and data retention.

## Tech Stack

- Python 3.11+
- FastAPI
- SQLAlchemy (SQLite for dev/tests)
- Alembic (migrations)
- Pydantic v2
- Passlib (argon2 password hashing)
- cryptography (Ed25519 policy signing)

## Project Layout

```
backend/
  app/
    main.py                 # FastAPI app, router mounting, CORS
    core/
      database.py           # Engine, session, Base, get_db dependency
      config.py             # Pydantic-free settings from env vars
    api/
      auth.py               # register/login/logout/me, get_current_parent
      children.py           # children CRUD
      devices.py            # devices CRUD + send_device_command
      events.py             # POST /events, /events/batch, GET /events, /events/{id}
      commands.py           # GET /commands, POST /commands/{id}/ack
      reports.py            # usage, top-apps/domains, blocked-count, quota-usage,
                            # child-activity, device-status, unlock-requests,
                            # audit-history, retention/run
      access_requests.py    # GET/POST/PATCH /access-requests
      pairing.py, heartbeat.py, policies.py, audit_log.py, agent.py, health.py
    models/                 # SQLAlchemy models (Parent, Child, Device, Event,
                            # Command, Policy, AccessRequest, AuditLog, ...)
    schemas/                # Pydantic request/response schemas
    services/
      auth.py               # AuthService (register/login/session)
      ownership.py          # parent -> child -> device ownership checks
      audit_log.py          # create_audit_log, get_audit_logs
      retention.py          # run_retention
      policy_integrity.py   # SHA-256 + Ed25519 policy signing/verification
  alembic/                  # database migrations
  tests/                    # pytest test suite
.env.example                # environment variable template
```

## Setup

### 1. Create a virtual environment

```powershell
python -m venv .venv315
.\.venv315\Scripts\Activate.ps1
```

### 2. Install dependencies

```powershell
pip install -r backend/requirements.txt
```

*(If no `requirements.txt` exists, install the packages imported by the app: `fastapi`, `uvicorn`, `sqlalchemy`, `alembic`, `pydantic`, `passlib[bcrypt]`, `python-jose[cryptography]`, `cryptography`, `pytest`, `httpx`.)*

### 3. Environment variables

```powershell
# Copy the template and edit as needed
copy backend\.env.example backend\.env
```

Set at minimum `ENVIRONMENT`, `ALLOWED_ORIGINS`, `PAIRING_PEPPER`, and `POLICY_SIGNING_SECRET`. In production you must also configure Ed25519 keys (`POLICY_ED25519_PRIVATE_KEY_B64`, `POLICY_ED25519_PUBLIC_KEY_B64`) and use a non-default `POLICY_SIGNING_SECRET`.

### 4. Run the server

```powershell
uvicorn backend.app.main:app --reload --port 8000
```

API base URL: `http://localhost:8000`  
Interactive docs: `http://localhost:8000/docs`

## Authentication

- **Dashboard (cookie session):** `POST /auth/register`, `POST /auth/login` set `ogk_session` (HttpOnly) and `ogk_csrf` cookies. Mutating endpoints require `X-CSRF-Token` and an allowed `Origin`.
- **Windows Agent (bearer token):** `Authorization: Bearer <device_token>` on `/pairing/verify`, `/heartbeat`, `/events`, `/events/batch`, `/access-requests`, `/commands/{id}/ack`, `/api/agent/policy`.

## Running Tests

```powershell
# From the repo root
.\.venv315\Scripts\pytest.exe backend/tests/ -v
```

All tests use a per-test temporary SQLite database, so they run in isolation.

## Migrations

```powershell
.\.venv315\Scripts\alembic.exe upgrade head
```

Migrations live in `backend/alembic/versions/`.

## API Contract

See `docs/API_CONTRACT.md` for the full endpoint reference (request/response shapes, auth, status codes).

## Security Notes

- Passwords are hashed with argon2 (never stored plaintext).
- Device tokens are SHA-256 hashed; the plaintext is returned only once at pairing.
- Audit logs sanitize sensitive fields (passwords, tokens, secrets).
- All parent → child → device access is validated server-side via `services/ownership.py`; foreign resources return 404 (no enumeration).
- Production policy integrity uses SHA-256 checksum + Ed25519 signature; HMAC-SHA256 is a development fallback only.
- Event idempotency keys are scoped to the authenticated device (`(device_id, idempotency_key)` partial unique index). A reused key with a different payload returns 409; an identical retry returns the existing event (200).
- Access Request `POST /access-requests` requires the client-supplied `device_id` to match the Bearer-authenticated device; the persisted record always references the authenticated device's id. Mismatched identifiers are rejected with 403 and no record is persisted.
