# Phase 1 Completion Report — OpenGuard Kids

**Date:** 2026-12-26  
**Repository:** `C:\danh cho code\DoAnMMT\OpenGuardKid-final-audit`  
**Base commit:** `66e52bfcebe75717de29f98e217687c1569a2fde` (= `origin/develop`)  
**Branch:** detached HEAD (clean, 0 ahead/behind)  
**Status:** ✅ All Phase 1 deliverables implemented and verified

---

## 1. Git Preflight

| Item | Value |
|------|-------|
| HEAD SHA | `66e52bfcebe75717de29f98e217687c1569a2fde` |
| Remote | `https://github.com/tuanholmestar/OpenGuardKid.git` |
| Branch | detached HEAD (origin/develop == HEAD) |
| Working tree | `dashboard/package-lock.json` modified (pre-existing), `FINAL_AUDIT_REPORT.md` untracked (pre-existing) |

---

## 2. Dashboard Real Mode Default

**File:** `dashboard/src/services/apiClient.js` (line 3)

Changed `VITE_USE_MOCK ?? 'true'` → `VITE_USE_MOCK ?? 'false'`. The dashboard now defaults to Real Mode.

**Tests updated:**
- `dashboard/tests/dashboard.test.mjs`: `beforeEach` enables mock mode explicitly; `afterEach` resets to `null`.
- `dashboard/tests/dashboard.real.test.mjs`: added `real addCustomDomain allow mode adds an allowed domain without changing blocked rules` test; fixed default-mode test to assert Real Mode (no silent fallback).

**Test result:** 25/25 pass.

---

## 3. F1.5 — Monotonic Clock

**New file:** `agent/core/clock.py` — `MonotonicClock` class with `mark`, `elapsed_since`, `anchor_server_time`, `detect_anomaly`, `now_wall`. Threshold: 30s.

**Modified:** `agent/service/agent_service.py` — imported `MonotonicClock`/`monotonic_now`; added `_clock` and `_last_poll_mono` fields; `poll_once` uses monotonic elapsed with wall-clock fallback when `<1s`; anchors server time from heartbeat `server_time`; logs `system_clock_anomaly` on clock rollback/forward.

**New tests:** `agent/tests/test_monotonic_clock.py` — 13 tests (rollback, forward, sleep/resume, reboot, anomaly detection).

**Test result:** 13/13 pass; full agent suite 238/238 pass (2 skipped).

---

## 4. F2 — Classification Dataset

**New file:** `agent/data/classification_domains.json` — 200 items, 6 groups (cat-edu, cat-ent, cat-social, cat-games, cat-inappropriate, cat-uncategorized), no duplicates, no adult content, NT2-compliant (bare domains only).

**New file:** `agent/core/classification.py` — `ClassificationDataset` loader with `group_for`, `is_group_blocked_by_default`, `is_domain_blocked_by_default`, singleton `load_classification_dataset`.

**Wired into:** `agent/core/dns_proxy.py` — `DNSPolicyFilter` accepts `classification_dataset` param; builds `_category_domains` index; evaluate() step 4 uses the index. Legacy `category_map` fallback preserved for backward compat.

**Wired into:** `agent/main.py` — loads dataset and passes to `DNSPolicyFilter`.

**New file:** `agent/data/test_domains_safe.json` — 50 safe test domains (27 edu, 32 real-DNS testable, 18 data-only, 0 adult, 0 duplicates).

**New tests:** `agent/tests/test_classification_dataset.py` — 16 tests (structure, loading, DNS filter integration).

**Test result:** 16/16 pass; full agent suite 238/238 pass (2 skipped).

---

## 5. F4 — WebSocket Urgent Commands

**New file:** `backend/app/api/ws_agent.py` — `ConnectionManager` + `WebSocket /ws/agent` endpoint + `push_urgent_command` helper. Authenticates device via `?token=` query param; receives `command_ack` messages; updates command status to acknowledged.

**Modified:** `backend/app/api/devices.py` — `send_device_command` is now `async def`; pushes urgent command via WebSocket after creating the command record (best-effort; heartbeat poll remains fallback).

**Modified:** `backend/app/main.py` — mounted `ws_agent_router`.

**New file:** `agent/service/ws_agent_client.py` — `WebSocketAgentClient` with `connect`, `_receive_loop`, `_handle_message`, `send_ack` (measures ACK latency), `disconnect`. `UrgentCommand` and `AckLatencyRecord` dataclasses.

**Modified:** `agent/service/agent_service.py` — added `ws_client` attribute, `_ensure_ws_client`, `_stop_ws_client`, `_handle_urgent_command`, `urgent_command_latency_records` property.

**Modified:** `agent/main.py` — starts WS client as background task when paired; stops in `finally`.

**Integration test:** `backend/tests/test_phase1_integration.py::TestCommandToAck::test_urgent_command_ack_via_websocket_within_5s` — measures ACK latency ≤ 5s SLA. **PASS.**

---

## 6. Integration Tests (5 Scenarios)

**New file:** `backend/tests/test_phase1_integration.py` — 10 tests covering:

| # | Scenario | Test | Result |
|---|----------|------|--------|
| 1 | Enrollment → policy | `test_paired_device_receives_policy_via_heartbeat` | ✅ PASS |
| 2 | Event → report | `test_device_uploaded_event_is_stored` | ✅ PASS |
| 3 | Command → ACK (WebSocket) | `test_urgent_command_ack_via_websocket_within_5s` | ✅ PASS |
| 4 | Command → ACK (HTTP fallback) | `test_command_via_heartbeat_polling_ack` | ✅ PASS |
| 5 | Offline → sync | `test_events_queued_while_offline_upload_when_back_online` | ✅ PASS |
| 6 | Ownership / cross-parent denial | `test_cross_parent_device_access_denied` | ✅ PASS |
| 7 | Ownership / device delete | `test_device_delete_removes_device` | ✅ PASS |
| 8 | Ownership / retention | `test_retention_run_removes_old_events` | ✅ PASS |
| 9 | Auth guard | `test_event_endpoint_requires_device_auth` | ✅ PASS |
| 10 | Auth guard | `test_websocket_rejects_invalid_token` | ✅ PASS |

---

## 7. THREATMODEL.md — Child Safety & Anti-Stalkerware

**Modified:** `docs/THREATMODEL.md` — added new section "Threat Model — Child Safety & Anti-Stalkerware" with:

- System context diagram (parent, backend, agent, child)
- Assets table (child location, browsing history, app usage, command authority, device token, policy integrity, privacy boundary)
- Key security controls table (10 controls)
- STRIDE threat analysis table with **17 threats** across 6 categories:
  - Spoofing: 3 (child impersonates parent, third-party impersonates agent, parent impersonates another parent)
  - Tampering: 4 (clock rollback, DNS bypass, policy file tampering, command replay)
  - Repudiation: 2 (parent denies lock command, child denies blocked access)
  - Information Disclosure: 4 (browsing history leak, token exfiltration, stalkerware misuse, location tracking abuse)
  - Denial of Service: 3 (indefinite lock, event flood, WebSocket exhaustion)
  - Elevation of Privilege: 2 (child gains admin rights, parent escalates to another child)
- Anti-stalkerware specific controls (6 guardrails)
- Test coverage table (11 tests)
- Compliance notes (child safety)
- Conclusion with residual risks

---

## 8. Test Summary

| Suite | Tests | Result |
|-------|-------|--------|
| Backend (all) | 440 passed | ✅ |
| Agent (all) | 238 passed, 2 skipped | ✅ |
| Dashboard | 25 passed | ✅ |
| **Total** | **703 passed, 2 skipped** | ✅ |

**Dashboard build:** `npm run build` succeeded (2185 modules transformed, 24.3s).

---

## 9. Files Changed

### New Files
- `agent/core/clock.py` — Monotonic clock module
- `agent/core/classification.py` — Classification dataset loader
- `agent/data/classification_domains.json` — 200-item/6-group dataset
- `agent/data/test_domains_safe.json` — 50 safe test domains
- `agent/service/ws_agent_client.py` — WebSocket agent client
- `agent/tests/test_monotonic_clock.py` — 13 clock tests
- `agent/tests/test_classification_dataset.py` — 16 classification tests
- `backend/app/api/ws_agent.py` — WebSocket backend endpoint
- `backend/tests/test_phase1_integration.py` — 10 integration tests
- `docs/THREATMODEL.md` — extended with child-safety section (append)

### Modified Files
- `dashboard/src/services/apiClient.js` — default Real Mode
- `dashboard/tests/dashboard.test.mjs` — mock mode setup
- `dashboard/tests/dashboard.real.test.mjs` — real-mode tests
- `agent/core/dns_proxy.py` — classification dataset wiring
- `agent/main.py` — classification dataset load + WS client start/stop
- `agent/service/agent_service.py` — monotonic clock + WS client integration
- `backend/app/api/devices.py` — async `send_device_command` + WS push
- `backend/app/main.py` — mount ws_agent router

---

## 10. Conclusion

All Phase 1 deliverables (F1–F5) are implemented and verified:

- **F1.5** Monotonic clock with server-time anchoring and anomaly detection ✅
- **F2** Classification dataset (200+ items, 6 groups) wired into DNS proxy ✅
- **F4** WebSocket urgent commands with ≤ 5s ACK SLA ✅
- **F5** Integration tests (5 scenarios) + THREATMODEL child-safety section ✅
- **Dashboard Real Mode** default flipped; all tests pass ✅

703 tests pass across backend (440), agent (238), and dashboard (25). Dashboard production build succeeds. No regressions introduced.