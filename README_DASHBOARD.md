# OpenGuard Kids - Dashboard (TV3)

React dashboard for parents to manage children's computer usage. Owned by TV3 (Dashboard + QA). In the independent development phase (18–20/12) it runs entirely against a **mock service/fixture** matching `docs/API_CONTRACT.md` v0.6 — no real backend required. Integration with the real backend happens 21–27/12.

## Scope (TV3 only)

TV3 owns `/dashboard` and the QA/privacy docs assigned to it (`PRIVACY.md`, this README, frontend tests). TV3 does **not** modify `/agent` or `/backend`.

## Tech Stack

- React 18
- Vite 5 (build tool, dev server, HMR)
- Tailwind CSS 3 (styling)
- lucide-react (icons)
- recharts 2 (daily/weekly charts, top-10 lists)
- node:test (frontend tests, `npm test`)

| Dependency | Purpose |
|------------|---------|
| react, react-dom | UI framework |
| lucide-react | Icon set |
| recharts | Charts (line/bar/composed) |
| vite, @vitejs/plugin-react | Build/dev server |
| tailwindcss, postcss, autoprefixer | Utility-first CSS |

## Project Layout

```
dashboard/
  index.html              # Entry HTML (lang=vi, csrf-token meta)
  package.json            # Scripts: dev / build / preview / test
  vite.config.js          # Vite + React plugin config
  tailwind.config.js      # Tailwind theme
  postcss.config.js       # PostCSS (Tailwind)
  .env                    # VITE_USE_MOCK=true (mock mode by default)
  .env.example            # Env template (no secrets)
  src/
    main.jsx              # React entry point
    App.jsx               # App shell: auth flow, tab routing, context selection
    Layout.jsx            # Sidebar nav, pairing modal, child/device selector
    services/
      apiClient.js        # Unified mock+real HTTP client matching API_CONTRACT v0.6
    mocks/
      mockData.js         # INITIAL_MOCK_STATE + buildDefaultMatrix (offline fixture)
    pages/
      LandingPage.jsx     # Public landing + NT1..NT4 principles
      LoginPage.jsx       # Login (demo credentials, TOTP toggle, F5 lockout)
      RegisterPage.jsx    # Register (≥10-char password, consent per Nghị định 13/2023)
      Overview.jsx        # Parent dashboard: children, devices, quota, commands, requests
      Schedule.jsx        # Weekly 7×48 schedule + weekday/weekend quota
      Filtering.jsx       # App + domain rules (block/allow, NT6 protected domains)
      ChildrenAndDevices.jsx  # Child/device CRUD, pairing, rename, delete
      ReportsAndAudit.jsx # Daily/weekly charts, top 10 apps/domains, blocked count, audit log
    components/
      ChildView.jsx       # Child view: today's usage, extra-time/unlock requests
      ActivePolicyBanner.jsx  # Active policy summary + HMAC preview
  tests/
    dashboard.test.mjs    # node:test suite (mock state schema, auth F5, CRUD, policy, commands, requests, events)
  dist/                   # Build output (gitignored)
```

## Setup

### 1. Install dependencies

```bash
cd dashboard
npm install
```

### 2. Environment variables

Copy the template and edit as needed:

```bash
cp .env.example .env
```

| Variable | Default | Meaning |
|----------|---------|---------|
| `VITE_USE_MOCK` | `true` | `true` = use mock service/fixture (offline, no backend); `false` = call real backend API |
| `VITE_API_BASE_URL` | `` (empty) | Base URL for real backend (e.g. `http://localhost:8000`) |

### 3. Run the dev server

```bash
cd dashboard
npm run dev
```

Open `http://localhost:5173` (Vite default). The app starts on the landing page; log in with the demo credentials shown on the login page.

### 4. Build for production

```bash
cd dashboard
npm run build
```

Output goes to `dashboard/dist/`. Preview with `npm run preview`.

### 5. Run tests

```bash
cd dashboard
npm test
# or: node --test tests/dashboard.test.mjs
```

**Baseline (18–20/12):** 4 test suites, all passing. See `tests/dashboard.test.mjs` for coverage.

## Authentication (mock mode)

The dashboard uses cookie session (`ogk_session`) + CSRF double-submit (`ogk_csrf`) per `API_CONTRACT.md`. In mock mode the session is stored in `sessionStorage` and the CSRF token is read from the page meta tag.

- Login: `POST /auth/login` → sets session + CSRF; 5 failed attempts → 429 temporary lock (F5).
- Register: `POST /auth/register` → password ≥ 10 chars, consent required (Nghị định 13/2023).
- Logout: clears session and returns to landing.
- All mutating endpoints require `X-CSRF-Token` header.

Demo credentials are prefilled via the "Điền demo" button on LoginPage.

## Mock vs real API

`src/services/apiClient.js` is a single client with a `USE_MOCK` gate controlled by `VITE_USE_MOCK`:

- **Mock mode (`VITE_USE_MOCK=true`):** all requests are simulated against `INITIAL_MOCK_STATE` in `src/mocks/mockData.js`. Request/response shapes match `API_CONTRACT.md` v0.6. No network calls.
- **Real mode (`VITE_USE_MOCK=false`):** calls the real FastAPI backend. Several endpoints (custom domains, child requests) currently throw 501 in real mode — proposals sent to TV2; see the contract-gap notes below.

Mark clearly: any screen, test, or fixture that calls `apiClient` in mock mode is **mock**, not real API.

## Screens by group (TV3 work plan)

| Group | Screens / components | Status |
|-------|----------------------|--------|
| Foundation | React app, routing, layout, navigation, theme/components | ✅ Build passes; no severe console errors |
| Authentication UI | LoginPage, RegisterPage, LandingPage, loading/error/empty states | ✅ Form validation; F5 lockout |
| Parent Dashboard | Overview (children, devices, quota), Schedule (7×48), Filtering (app/domain rules), ChildrenAndDevices (CRUD, pairing) | ✅ CRUD with mock service |
| Reports | ReportsAndAudit (daily/weekly charts, top 10 apps/domains, blocked count, audit log) | ✅ Empty + large datasets handled |
| Child View + Requests | ChildView (today's usage, extra-time/unlock requests, audit history) | ✅ Child-friendly; no out-of-scope data |
| QA + Docs | tests/dashboard.test.mjs, README_DASHBOARD.md, PRIVACY.md, test checklist | ✅ Tests mark mock vs real |

Every screen has loading, error, empty, and success states. Form validation is present on login, register, child/device forms, schedule, and filtering forms.

## Contract gaps (proposals to TV2 — not TV3 changes)

| Gap | Detail | Blocker? |
|-----|--------|----------|
| `custom_domains` not on Policy | `apiClient.toggleCustomDomain` throws 501 in real mode; mock supports it | No (mock mode only) |
| `child requests` real-mode 501 | `submitChildRequest` real mode not yet implemented | No (mock mode only) |

These are documented here so TV2 is aware; TV3 makes no backend or contract changes.

## Security & privacy highlights

- Passwords: argon2id/scrypt (backend contract); dashboard never stores passwords.
- Session: `ogk_session` (HttpOnly) + `ogk_csrf` double-submit; CSRF required on mutating endpoints.
- NT6 protected domains (`.edu.vn`, `tongdai111.vn`) cannot be blocked.
- Events store minimum metadata only: app name or second-level domain, duration, timestamp. No full URLs, keystrokes, screenshots, or message content.
- See `docs/PRIVACY.md` (TV3 part) and `docs/THREATMODEL.md`.

## Running the full repo

From the repo root:

```bash
# Backend (TV2)
cd backend && pip install -r requirements.txt && uvicorn app.main:app --reload --port 8000

# Dashboard (TV3) — mock mode (default)
cd dashboard && npm install && npm run dev

# Dashboard tests
cd dashboard && npm test
```

## Test checklist (QA)

| Flow | Mock test | Real API test | Status |
|------|-----------|---------------|--------|
| Login / logout / session | ✅ tests/dashboard.test.mjs (Auth) | ⬜ Pending integration | Pass |
| Register + F5 lockout (5 fails → 429) | ✅ tests/dashboard.test.mjs (Auth) | ⬜ Pending integration | Pass |
| Children & Devices CRUD | ✅ tests/dashboard.test.mjs | ⬜ Pending integration | Pass |
| Pairing (8-char code) | ✅ tests/dashboard.test.mjs | ⬜ Pending integration | Pass |
| Policy / Apps / Custom domains | ✅ tests/dashboard.test.mjs | ⬜ Pending integration | Pass |
| Commands (lock/unlock/pause/bonus) | ✅ tests/dashboard.test.mjs | ⬜ Pending integration | Pass |
| Child requests (extra time / unlock) | ✅ tests/dashboard.test.mjs | ⬜ Pending integration | Pass |
| Events schema (7-field F3) + valid types | ✅ tests/dashboard.test.mjs | ⬜ Pending integration | Pass |
| Delete child data | ✅ tests/dashboard.test.mjs | ⬜ Pending integration | Pass |

Tests marked ✅ run against the mock fixture (`VITE_USE_MOCK=true`). Real API tests run only after integration (21–27/12).

## Handoff (TV3)

- Source: `/dashboard`
- `package.json` (scripts: dev/build/preview/test)
- `README_DASHBOARD.md` (this file)
- Frontend tests: `tests/dashboard.test.mjs`
- Mock fixtures: `src/mocks/mockData.js`
- `PRIVACY.md`: `docs/PRIVACY.md` (TV3 part)
- Evidence: test output + screenshots + video demo (see `AI_USAGE.md`)
