# OpenGuard Kids — Multi-Agent Coordination Rules

This project is organized into three isolated code modules plus cross-layer QA so multiple specialized subagents can work in parallel without merge conflicts.

## 1. Agent Roster & Strict Ownership Boundaries

| Subagent Name | Role | Owned Paths (Write Scope) | Primary Verification Command |
| :--- | :--- | :--- | :--- |
| `tv1-windows-agent` | Windows Agent & Network (TV1) | `agent/` | `.\agent\venv\Scripts\python.exe -m pytest agent/tests -q` |
| `tv2-backend-security` | Backend & Security (TV2) | `backend/`, `docs/API_CONTRACT.md` | `pytest backend/tests -q` |
| `tv3-dashboard-ui` | Dashboard & Frontend (TV3) | `dashboard/` | `node --test dashboard/tests/dashboard.test.mjs dashboard/tests/dashboard.real.test.mjs` |
| `qa-integrator` | Cross-Layer QA & Reviewer | Read-only (reports findings back to coordinator) | All 3 suites + live `uvicorn` E2E verification |

## 2. Parallel Multi-Agent Coordination Rules

1. **Respect Module Boundaries:** When delegating parallel tasks across `agent/`, `backend/`, and `dashboard/`, each developer subagent MUST only edit files inside its own module directory. Because the three directories are disjoint, parallel subagents can safely share `Workspace: "inherit"` without file conflicts.
2. **Contract First:** Any API route, request/response field, or policy schema change MUST align with `docs/API_CONTRACT.md` before parallel implementation starts.
   - Parent Dashboard endpoints use Cookie (`ogk_session`) + double-submit CSRF (`ogk_csrf` + `X-CSRF-Token`) + `Origin` validation.
   - Windows Agent endpoints use `Authorization: Bearer <device_token>` (`/pairing/verify`, `/heartbeat`, `/events`, `/events/batch`, `/commands/{id}/ack`, `/access-requests`, `/api/agent/policy`).
3. **Never Break Core Security & Privacy Invariants:**
   - **NT1–NT6 Privacy:** Only log bare domains (never full URLs, paths, query strings, keystrokes, or screenshots). Always keep NT6 mandatory allowlist domains (`*.edu.vn`, `*.gov.vn`, `tongdai111.vn`, `sosvietnam.org`, emergency services) unblocked.
   - **Policy Integrity:** Production Agent fails closed unless `OGK_ED25519_PUBLIC_KEY_PEM` is valid; canonical JSON fields MUST stay identical between `backend/app/services/policy_integrity.py` and `agent/core/crypto.py`.
   - **DB Persistence:** Never rely solely on `db.flush()` in FastAPI routes; ensure `get_db()` commits on success and rolls back on exception.
   - **Process Safety:** `ProcessController` must never terminate Windows system processes or its own PID.
4. **Verify Before Handoff:** Every subagent must run its module's test suite and report exact pass/fail counts back to the coordinator. For cross-layer changes, run `qa-integrator` as the final gate.
5. **Repo Hygiene:** Never commit `__pycache__/*.pyc`, runtime SQLite `.db`/`.sqlite3` files, `backend/data/`, or unrelated folders.

## 3. Model Routing & Token Budget Policy (Easy → Light, Hard → Heavy)

Because Antigravity selects subagent models at invocation time (`invoke_subagent(Model=...)` or `run_workflow` `agent(model=...)`), the coordinator MUST route every delegated task to the lightest model capable of solving it reliably:

### A. Difficulty Tiers

| Tier | Task Complexity | `invoke_subagent` `Model` | `run_workflow` `model` | Typical Tasks |
| :--- | :--- | :--- | :--- | :--- |
| **T1 — Trivial** | Very easy / mechanical | `flash_lite` (or `Gemini Hydrogen (Low)`) | `"flash_lite"` | File search, log scan, running test commands, typo/CSS/copy tweaks |
| **T2 — Standard** | Easy to moderate | `flash` (or `Gemini Hydrogen (Medium)`) | `"flash"` | Unit tests, UI components, simple CRUD, routine QA verification |
| **T3 — Complex** | Multi-file logic | `Gemini Carbon (Medium)` / `Gemini Carbon (High)` | `"inherit"` | `apiClient.js` Real API wiring, SQLite outbox, Process Controller, Alembic migrations |
| **T4 — Critical** | Security / hard debugging | `pro` (or `Gemini Neon (High)`) | `"pro"` | Auth/CSRF/Argon2id, Ed25519/DPAPI crypto, RFC 1035 DNS Proxy, DB concurrency & deep root-cause debugging |

### B. Default Model per Role (Escalate or Downgrade by Task Tier)

| Subagent | Default `Model` | Downgrade (T1/T2 easy task) | Escalate (T4 security/hard task) |
| :--- | :--- | :--- | :--- |
| `qa-integrator` | `flash` | `flash_lite` (run suites & summarize) | `Gemini Neon (Medium)` (security audit / complex E2E root-cause) |
| `tv3-dashboard-ui` | `flash` | `flash_lite` (text, Tailwind, minor UI fix) | `Gemini Carbon (High)` (complex Real API state / auth flows) |
| `tv1-windows-agent` | `Gemini Carbon (Medium)` | `flash` (unit tests, CLI args, logging) | `Gemini Neon (High)` (Win32 API, DPAPI, Ed25519, DNS Proxy, Service) |
| `tv2-backend-security` | `Gemini Carbon (High)` | `flash` (unit tests, simple schemas, docs) | `Gemini Neon (High)` (Auth/CSRF, Ed25519 signing, DB transaction/race conditions) |

### C. Token-Saving Guardrails
- Pass only relevant file paths, contract snippets, and acceptance criteria in subagent prompts — never paste entire large files into prompts.
- Require subagents to return concise bullet summaries (changed files + exact pass/fail counts + blockers), not full file dumps.
- For multi-agent `run_workflow` fan-outs, always wrap execution in `with_budget(max_tokens=..., max_agents=..., max_seconds=...)` and log `tokens_used()`.
- Always honor explicit user model overrides (e.g., if the user requests a specific model for a role).
