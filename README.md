# OpenGuard Kids

OpenGuard Kids is a local parental-control project with three components:

- **Backend:** FastAPI API, SQLite/Alembic data layer, policy integrity, audit logs.
- **Windows Agent:** usage tracking, policy enforcement, DNS filtering, and device commands.
- **Dashboard:** React/Vite parent and child views.

## Prerequisites

- Windows 10/11
- Python 3.11+
- Node.js 20+
- PowerShell

## Quick start (development)

### 1. Backend

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r backend/requirements.txt
copy backend\.env.example backend\.env
python -m uvicorn backend.app.main:app --reload --port 8000
```

Open `http://localhost:8000/docs` for the API.

### 2. Dashboard

```powershell
cd dashboard
npm install
npm run dev
```

Open `http://localhost:5173`.

`VITE_USE_MOCK=false` is the default and uses the real backend. Set
`VITE_USE_MOCK=true` only for isolated UI/mock testing.

### 3. Demo data

With the backend running, in a separate PowerShell:

```powershell
$env:DATABASE_URL = "sqlite:///backend/data/openguard_kids.db"
python backend/scripts/seed_demo.py
```

## Tests

```powershell
python -m pytest backend/tests -q
python -m pytest agent/tests -q
cd dashboard
npm test
npm run build
```

## Security and operations

- Use HTTPS/TLS in any production deployment.
- Keep `POLICY_SIGNING_SECRET` and pairing secrets out of source control.
- Use Ed25519 policy keys instead of the development HMAC fallback.
- Set `OGK_AES_GCM_KEY` to a base64-encoded 16/24/32-byte key when using
  AES-GCM protected fields.
- Set `OGK_TLS_PINS_SHA256` to a comma-separated list of Base64-encoded SPKI
  SHA-256 pins for HTTPS/WSS production endpoints.
- Rotate the TLS pin configuration only after updating both the Agent and
  deployment certificate; production rejects HTTPS/WSS when pins are missing.
- Review `docs/API_CONTRACT.md`, `docs/ARCHITECTURE.md`,
  `docs/DATABASE_SCHEMA.md`, `docs/THREATMODEL.md`, and `docs/PRIVACY.md`
  before deployment.

## Scope

Real Windows service installation, DNS adapter changes, packet captures,
performance measurements, and demo artifacts require controlled VM testing
and are intentionally not performed by this repository's unit test suites.
