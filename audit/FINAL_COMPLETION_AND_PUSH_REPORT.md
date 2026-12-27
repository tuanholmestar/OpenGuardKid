# FINAL COMPLETION AND PUSH REPORT — OpenGuardKid (F5 mandatory gaps)

Date: 2026-12-27
Branch: `feature/requirements-completion`
Implementation commit: `424b8d20548fbe72a138d57ee52f17bfc5eed3c7`
Remote: `origin/feature/requirements-completion` @ `424b8d20548fbe72a138d57ee52f17bfc5eed3c7` (pushed)
Baseline HEAD before this task: `6d3a00e1c4d1a792bf5252488e035dd4ae3e6200`

## 1. Remaining mandatory code-level gaps implemented (this task)

### A. Child Windows account privilege (non-Administrator) — `agent/scripts/deploy-preflight.ps1` (NEW)
- No installer/provisioning script exists in the repo (verified: only ACL/DNS scripts and a stale `.pyc`). Per the task, a documented, testable deployment preflight was added.
- `deploy-preflight.ps1` (read-only by default) verifies the configured child account exists and is **not** a member of the local Administrators group using **stable SIDs**: the Administrators group name is resolved from well-known SID `S-1-5-32-544` and membership is compared by the child account's SID (locale-independent).
- Fails clearly with remediation (create/use a standard child account; do not modify the current user or silently remove privileges). It never modifies the current user or removes privileges.
- `-ApplyAcl -Force` optionally runs ACL hardening + verification; default is CHECKS-ONLY (safe on dev). `-Force` allows non-interactive automation.

### B. Agent config ACL integration + safety — `agent/scripts/harden-acl.ps1` (MODIFIED) + preflight
- Existing `harden-acl.ps1` / `harden-acl-verify.ps1` retain SYSTEM+Administrators Full Control, Users no write (or no access with `-NoUsersRead`), use stable SIDs, and fail clearly (non-zero exit). Verified: all 3 scripts parse OK.
- Added `-Force` and an explicit confirmation guard: real (non `-DryRun`/`-Revert`) ACL changes now require interactive confirmation (`APPLY`) or `-Force` for automation, and refuse to apply non-interactively without `-Force`. This satisfies "do not execute destructive ACL changes on the dev machine without explicit confirmation."
- Integration: `deploy-preflight.ps1 -ApplyAcl -Force` sequences child-account check → harden → verify.

### C. Visible indicator fail-safe — `agent/tray/tray_app.py` (MODIFIED), `agent/main.py` (MODIFIED), `agent/tests/test_tray_failsafe.py` (NEW)
- `AgentTrayApp.start()` now fails closed: missing deps, icon-creation failure, thread-start failure, and runtime errors in the icon thread all invoke `on_quit` and return `False` (no partial icon, no hidden fallback). Added idempotent `stop()` and an `is_running` property.
- `run_agent` now guarantees a lifecycle `stop_event` (creates one if absent) and routes tray startup through `_start_tray_or_stop`, which sets the stop event (stopping the agent) when the indicator cannot be displayed — no silent fallback to hidden/background monitoring. Normal tray behavior preserved (success path still starts the icon, notifies, returns True; existing tray tests pass).
- Focused tests cover: missing deps, icon-creation failure, thread-start failure, runtime failure → `on_quit`, stop idempotency/`is_running`, and the `_start_tray_or_stop` wiring (failure sets the event, success does not).

### D. Retention documentation consistency — `docs/THREATMODEL.md` (MODIFIED)
- Actual implementation enforces a **90-day** default (`backend/app/services/retention.py:13`, `backend/app/api/reports.py:588/595`, docstring "older than 90 days"); `PRIVACY.md` already says 90. `THREATMODEL.md` incorrectly said 365 — corrected to 90 (operator-overridable via `POST /reports/retention/run`). No database retention behavior changed (the authoritative default was already 90).
- Note: `QuanLyMayTinhTreEm.docx` (cited as authoritative) is **not present** anywhere in the repo/parent, so the spec was derived from the implementation + F5 audit docs + task text.

### E. WebSocket security tests — `backend/tests/test_ws_security.py` (NEW)
- 5 focused tests through the real `/ws/agent` endpoint: missing token (1008), invalid token (1008), expired device (4001), revoked device (1008), and valid active device accepted via the `Authorization` header (stays connected). Auth trust model unchanged (existing `ws_agent.py` logic).

### F5 defect (carried from F5 verification, now committed)
- `backend/app/services/ownership.py`: child-view read scope enforced via `child_view_child_id` (allow assigned child, deny siblings; parent/admin unchanged). Added `backend/tests/test_f5_security_integration.py` (8 tests).

## 2. Files changed and reasons
- `agent/tray/tray_app.py` — fail-closed tray start/stop/is_running (C).
- `agent/main.py` — guaranteed stop-event + `_start_tray_or_stop` wiring (C).
- `agent/scripts/deploy-preflight.ps1` — NEW child-account non-admin + ACL integration preflight (A/B).
- `agent/scripts/harden-acl.ps1` — added `-Force` + confirmation guard (B).
- `agent/tests/test_tray_failsafe.py` — NEW tray fail-safe tests (C).
- `backend/tests/test_ws_security.py` — NEW WS security tests (E).
- `docs/THREATMODEL.md` — retention 365→90 (D).
- `backend/app/services/ownership.py` — child-view scope enforcement (F5).
- Plus the previously-accumulated Task 1/2/4/5/F5 source, migrations, support modules, and tests (committed together).

## 3. Functionality preservation / what changed and why
- No existing API route or response format was removed or altered; no migration was rewritten; no test was deleted or weakened.
- Parent/admin authorization logic is unchanged by the `ownership.py` fix (only the `child-view` branch is new; parents/admin still require ownership). Verified by 207 focused regression tests and the full suite.
- Tray: the success path behavior (start icon, notify, return True) is preserved (existing `test_service_tray_sync.py` passes); failure paths now stop instead of falling back.
- `harden-acl.ps1`: `-DryRun`/`-Revert`/`-NoUsersRead` behavior preserved; added opt-in `-Force`/confirmation for real changes (default still requires confirmation, not applied automatically).
- Full suites on the final tree: backend **531 passed, 1 failed** (known demo-seed, below); agent **289 passed, 2 skipped** (pre-existing environmental skips, not failures); dashboard **26 passed + build OK**.

## 4. Regression results (exact)
- Backend full: `pytest tests/ -q` → 531 passed, 1 failed (known demo-seed PowerShell `AmpersandNotAllowed`, not modified/skipped).
- Agent full: `pytest tests/ -q` → 289 passed, 2 skipped.
- Dashboard: `npm test` → 26 pass; `npm run build` → OK.
- Focused new: `test_tray_failsafe.py` 7 passed; `test_ws_security.py` 5 passed; `test_f5_security_integration.py` 8 passed.
- PowerShell scripts: `harden-acl.ps1`, `harden-acl-verify.ps1`, `deploy-preflight.ps1` parse OK (Parser).
- `git diff --check` clean (one pre-existing CRLF autocrlf notice only).

## 5. Known remaining failures / limitations
- 1 backend failure (pre-existing baseline, not modified/skipped): `tests/test_security_negative.py::TestDemoSeedScript::test_run_demo_ps1_dry_run_twice_preserves_keypair_child_id_and_policy_version` — PowerShell `AmpersandNotAllowed`.
- 2 agent skips: pre-existing/environmental (not failures).
- Not verified (no live environment performed): live Windows VM (child-account non-admin enforcement, actual ACL application on a machine, indicator-stop on a real desktop), live TLS/certificate-pin handshake, and physical deployment. The deployment scripts are syntax-checked and logically reviewed; live application is separate teammate/VM evidence.
- `QuanLyMayTinhTreEm.docx` was not present; spec derived from implementation + F5 audit docs + task text.

## 6. Git commands executed (exact)
- Inspection: `git status --short`, `git diff --stat`, `git diff --check`, `git ls-remote --heads origin feature/requirements-completion` (absent → no divergence), `git remote -v`.
- Secret scan: private-key/AWS/GitHub token patterns → none found.
- Commit: `git commit -m "feat(security): complete mandatory F5 security requirements"` → `424b8d20548fbe72a138d57ee52f17bfc5eed3c7` (47 files).
- Push: `git push -u origin feature/requirements-completion` → OK (new branch created, tracking set).
- Staging used explicit file paths only — never `git add .` / `git add -A`.
- No destructive commands; no commit/push to `main` or `develop`.

## 7. Final status
PASS — all code-level mandatory F5 gaps (A–E) implemented with focused tests; the F5 child-view RBAC defect is fixed; regressions acceptable (backend 531/1 known baseline, agent 289/2 skips, dashboard 26+build); diff check clean; no secrets; implementation committed and pushed to `origin/feature/requirements-completion` (`424b8d2`); `main`/`develop` not modified or pushed. Live Windows/TLS/deployment verification remains NOT VERIFIED (separate evidence).