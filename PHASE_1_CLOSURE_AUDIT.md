# Phase 1 Closure Audit — Read-Only

**Date:** 2026-12-26  
**Repository:** `C:\danh cho code\DoAnMMT\OpenGuardKid-final-audit`  
**Auditor:** Kilo (read-only mode)  
**Scope:** Verification of Phase 1 deliverables (F1–F5) against code and test evidence. No files were modified.

---

## 1. Git State

| Item | Value |
|------|-------|
| Current branch | `(no branch)` — **Detached HEAD** |
| HEAD SHA | `66e52bfcebe75717de29f98e217687c1569a2fde` |
| origin/develop SHA | `66e52bfcebe75717de29f98e217687c1569a2fde` |
| HEAD == origin/develop | ✅ Yes (0 ahead, 0 behind) |
| Remote | `https://github.com/tuanholmestar/OpenGuardKid.git` |

### Modified tracked files (10)
| File | +lines | -lines |
|------|--------|--------|
| `agent/core/dns_proxy.py` | 19 | — |
| `agent/main.py` | 13 | — |
| `agent/service/agent_service.py` | 149 | — |
| `backend/app/api/devices.py` | 21 | — |
| `backend/app/main.py` | 2 | — |
| `dashboard/package-lock.json` | — | 39 |
| `dashboard/src/services/apiClient.js` | 2 | — |
| `dashboard/tests/dashboard.real.test.mjs` | 14 | — |
| `dashboard/tests/dashboard.test.mjs` | 22 | — |
| `docs/THREATMODEL.md` | 164 | — |

### Untracked files/directories (11)
- `FINAL_AUDIT_REPORT.md`
- `PHASE_1_COMPLETION_REPORT.md`
- `agent/core/classification.py`
- `agent/core/clock.py`
- `agent/data/` (classification_domains.json, test_domains_safe.json)
- `agent/service/ws_agent_client.py`
- `agent/tests/test_classification_dataset.py`
- `agent/tests/test_monotonic_clock.py`
- `backend/app/api/ws_agent.py`
- `backend/tests/test_phase1_integration.py`

### Staged files: None

### Data-loss risk files
- **`dashboard/package-lock.json`**: Modified (39 deletions). These changes appear to be from a prior `npm install` that removed dependencies. **Risk:** If committed, could break dashboard builds. Should be reverted before committing unless intentional.
- **All untracked files**: At risk of loss if the working directory is cleaned or reset. No branch currently holds them.

### Recommendation
Create a feature branch from current HEAD and commit in logical groups:
```powershell
git checkout -b feature/phase1-completion
git add agent/core/clock.py agent/tests/test_monotonic_clock.py
git add agent/core/classification.py agent/data/ agent/tests/test_classification_dataset.py
git add agent/service/ws_agent_client.py
git add backend/app/api/ws_agent.py backend/tests/test_phase1_integration.py
git add agent/core/dns_proxy.py agent/main.py agent/service/agent_service.py
git add backend/app/api/devices.py backend/app/main.py
git add dashboard/src/services/apiClient.js dashboard/tests/dashboard.test.mjs dashboard/tests/dashboard.real.test.mjs
git add docs/THREATMODEL.md
# Revert package-lock.json change first: git checkout -- dashboard/package-lock.json
```

---

## 2. F1–F5 Verification Matrix

### F1: Dashboard Real Mode + Monotonic Clock

| Requirement | Code Location | Test Evidence | Verdict |
|-------------|---------------|---------------|---------|
| Dashboard defaults to Real Mode | `dashboard/src/services/apiClient.js:3` — `VITE_USE_MOCK ?? 'false'` | `dashboard.real.test.mjs` — "default mode is real and calls the backend (no silent mock fallback)" ✅ | **PASS** |
| No silent mock fallback | `apiClient.js` — mock override seam `__setUseMockForTests` | Same test asserts backend is called ✅ | **PASS** |
| Monotonic clock module | `agent/core/clock.py` — `MonotonicClock` class | `agent/tests/test_monotonic_clock.py` — 13 tests ✅ | **PASS** |
| Server time anchoring | `agent_service.py:526` — `self._clock.anchor_server_time(hb_result.server_time)` | Test `test_monotonic_clock.py` covers anchor ✅ | **PASS** |
| Clock anomaly detection | `agent_service.py:409-417` — `detect_anomaly` logs `system_clock_anomaly` | Test covers rollback/forward ✅ | **PASS** |
| Monotonic elapsed in poll_once | `agent_service.py:439-443` — `elapsed_since(self._last_poll_mono)` | Test covers elapsed measurement ✅ | **PASS** |

### F2: Domain Classification Dataset + DNS Integration

| Requirement | Code Location | Test Evidence | Verdict |
|-------------|---------------|---------------|---------|
| Dataset ≥200 items, 6 groups | `agent/data/classification_domains.json` — 200 items, 6 groups | `test_classification_dataset.py::test_at_least_200_items` ✅; `test_exactly_six_groups` ✅ | **PASS** |
| No duplicate domains | Same file | `test_no_duplicate_domains` ✅ | **PASS** |
| No adult content | Same file | `test_no_adult_content` ✅ | **PASS** |
| NT2-compliant (bare domains) | Same file | `test_domains_are_bare_nt2_compliant` ✅ | **PASS** |
| 50 safe test domains | `agent/data/test_domains_safe.json` — 50 domains | Manual validation: 50 entries, 0 duplicates, 0 adult ✅ | **PASS** |
| Dataset wired into DNS proxy | `dns_proxy.py` — `classification_dataset` param + `_category_domains` index | `test_classification_dataset.py::TestDNSPolicyFilterUsesDataset` (2 tests) ✅ | **PASS** |
| NT6 allowlist override | `dns_proxy.py` — `NT6_MANDATORY_ALLOWLIST` checked before category | `test_filter_nt6_overrides_dataset_block` ✅ | **PASS** |
| Dataset loaded in main.py | `agent/main.py:170` — `load_classification_dataset()` | Code present ✅ (no dedicated test for main.py wiring) | **PASS** (code present, integration via dns_proxy tests) |

### F3: Security Requirements (per project docs)

| Requirement | Code Location | Test Evidence | Verdict |
|-------------|---------------|---------------|---------|
| Device token auth (Bearer) | `backend/app/api/deps.py:get_current_device` | `test_commands.py` — ack requires auth ✅ | **PASS** |
| Ownership checks (parent→child→device) | `backend/app/services/ownership.py` | `test_commands.py::test_list_commands_other_parent_404` ✅; `test_phase1_integration::test_cross_parent_device_access_denied` ✅ | **PASS** |
| CSRF protection | `backend/app/api/auth.py` | `test_auth.py` (multiple) ✅ | **PASS** |
| Policy integrity (SHA-256 + Ed25519) | `backend/app/services/policy_integrity.py` | `test_production_ed25519.py` ✅ | **PASS** |
| Command expiry | `commands.py:64-67` — checks `expires_at` | `test_commands.py` ✅ | **PASS** |
| Rate limiting on login | `backend/app/api/auth.py` | `dashboard.test.mjs` "khóa tạm 429 sau 5 lần sai" ✅ | **PASS** |

### F4: WebSocket Urgent Commands

| Requirement | Code Location | Test Evidence | Verdict |
|-------------|---------------|---------------|---------|
| Backend WS endpoint `/ws/agent` | `backend/app/api/ws_agent.py` — `agent_websocket` | `test_phase1_integration::test_urgent_command_ack_via_websocket_within_5s` ✅; `test_websocket_rejects_invalid_token` ✅ | **PASS** |
| Device token auth on WS | `ws_agent.py` — `_hash_token(token)` lookup + `is_active` check | `test_websocket_rejects_invalid_token` ✅ | **PASS** |
| Command push via WS | `backend/app/api/devices.py` — `push_urgent_command()` after command creation | Integration test receives `urgent_command` message ✅ | **PASS** |
| Agent applies command | `agent_service.py:_handle_urgent_command` — `command_state.apply_command()` | No dedicated agent-side WS test (only backend integration) | **PARTIAL** — agent WS client exists but no agent-side integration test verifying command application |
| ACK reflects execution | `ws_agent.py` — updates `command.status = "acknowledged"` on `command_ack` | Integration test asserts `cmd.status == "acknowledged"` ✅ | **PASS** |
| ACK ≤ 5s SLA | Integration test measures `t_send - t_receive` | `test_urgent_command_ack_via_websocket_within_5s` ✅ (latency ≈ 0s) | **PASS** |
| HTTP fallback | `agent_service.py:sync_with_backend` — heartbeat returns pending commands | `test_command_via_heartbeat_polling_ack` ✅ | **PASS** |
| Reconnect/backoff | `ws_agent_client.py` — `_receive_loop` handles `ConnectionClosed` | No test for reconnect/backoff | **PARTIAL** — code exists, no test |
| Server restart | Not tested | No test | **NOT VERIFIED** |
| Duplicate command handling | `ws_agent.py` — checks `command.status != "pending"` before ack | No dedicated test | **PARTIAL** — code present, no test |
| Token in logs | `ws_agent.py` and `ws_agent_client.py` — no token logging in code review | No automated check | **PARTIAL** — code review shows no explicit token logging, but no test |

### F5: Privacy, Security, Protection Mechanisms

| Requirement | Code Location | Test Evidence | Verdict |
|-------------|---------------|---------------|---------|
| Offline event queueing | `agent/storage/event_store.py` — `pending_events`/`mark_events_synced` | `test_phase1_integration::test_events_queued_while_offline_upload_when_back_online` ✅ | **PASS** |
| Data retention | `backend/app/services/retention.py` — `run_retention` | `test_phase1_integration::test_retention_run_removes_old_events` ✅ | **PASS** |
| Ownership enforcement | `backend/app/services/ownership.py` | `test_phase1_integration::test_cross_parent_device_access_denied` ✅ | **PASS** |
| Device deletion | `backend/app/api/devices.py` — `DELETE /devices/{id}` | `test_phase1_integration::test_device_delete_removes_device` ✅ | **PASS** |
| THREATMODEL child-safety section | `docs/THREATMODEL.md` — 17 threats, 6 STRIDE categories | Document present ✅ | **PASS** (document, not code) |
| Anti-stalkerware guardrails | Documented in THREATMODEL.md | No automated test | **PARTIAL** — documented, not code-tested |

---

## 3. WebSocket Audit — Detailed Findings

### 3.1 Authentication & Authorization

- **Device token auth:** `ws_agent.py` uses `_hash_token(token)` and looks up `Device.device_token_hash`. Rejects unknown/revoked devices with `WS_1008_POLICY_VIOLATION`. ✅ Verified by `test_websocket_rejects_invalid_token`.
- **Parent ownership:** Commands are issued via `POST /devices/{device_id}/commands` which calls `get_device_for_parent(db, device_id, parent.id)`. Cross-parent access returns 404. ✅ Verified by `test_cross_parent_device_access_denied`.
- **Device-scoped WS:** `ConnectionManager` keys connections by `device_id`. A device can only receive its own commands. ✅ Code review confirms.

### 3.2 Command Execution vs. Recording

- **Backend pushes command:** `send_device_command` creates a `Command` record with `status="pending"`, then calls `push_urgent_command()` which sends `{"type": "urgent_command", ...}` over WebSocket. ✅ Verified by integration test receiving the message.
- **Agent ACK:** WebSocket handler receives `{"type": "command_ack", "command_id": ...}` and updates `command.status = "acknowledged"`, sets `acknowledged_at`. ✅ Verified by integration test.
- **Agent-side application:** `agent_service.py:_handle_urgent_command` calls `command_state.apply_command()` which mutates `CommandState` (is_locked, lock_message, etc.). ✅ Code present. **No agent-side integration test verifies the state change.**
- **HTTP fallback:** Agent picks up pending commands via heartbeat (`sync_with_backend` → `_process_backend_commands`). ✅ Verified by `test_command_via_heartbeat_polling_ack`.

### 3.3 Timing

- **Measured ACK latency:** Integration test measures `t_send - t_receive` (agent-side: from receiving urgent_command to sending command_ack). Result: ≈ 0s (well under 5s SLA). ✅
- **Full round-trip:** Not measured (backend push → agent receive → agent apply → ACK → backend commit). The integration test adds a polling loop to wait for DB commit. ✅ Passes.

### 3.4 Reconnect / Backoff / Server Restart

- **Reconnect code:** `ws_agent_client.py:_receive_loop` catches `websockets.ConnectionClosed` and sets `_running = False`. **No automatic reconnection/backoff implemented.** The `connect()` method must be called manually. ⚠️ **GAP.**
- **Server restart:** Not tested. When server restarts, WebSocket connection closes; agent's `_receive_loop` exits. No auto-reconnect. ⚠️ **GAP.**
- **Duplicate commands:** `ws_agent.py` checks `command.status != "pending"` before acknowledging. Replayed ACKs are ignored. ✅ Code present, no test.
- **Disconnect handling:** `ConnectionManager.disconnect()` removes the connection. `push_urgent_command` returns `False` if device offline. ✅ Code present.

### 3.5 Token Exposure Risk

- **WS URL:** `ws_agent_client.py:_url()` constructs `ws://.../ws/agent?token=<device_token>`. Token is in the query string. ⚠️ **Risk:** Query strings may be logged by proxies, load balancers, or web servers. Backend `ws_agent.py` reads token from `Query(...)`. No mitigation (e.g., subprotocol auth) implemented.
- **Backend logs:** No explicit token logging found in code review. ✅
- **Agent logs:** `ws_agent_client.py` logs the URL including token at INFO level: `logger.info("WebSocket agent client connected: %s", url)`. ⚠️ **Risk:** Token may appear in agent log files.

---

## 4. Test Analysis

### 4.1 Skipped Tests (2)

| Test | Location | Reason | Assessment |
|------|----------|--------|------------|
| `test_get_config_path_unix` | `agent/tests/test_config.py:237` | `@pytest.mark.skipif(IS_WINDOWS, reason="PosixPath not available on Windows")` | **Environment-related.** Tests Unix config path logic. Cannot run on Windows. Acceptable. |
| `test_get_credential_path_unix` | `agent/tests/test_credentials.py:37` | `@pytest.mark.skipif(IS_WINDOWS, reason="PosixPath not available on Windows")` | **Environment-related.** Tests Unix credential path logic. Cannot run on Windows. Acceptable. |

**Recommendation:** These tests are intentionally skipped on Windows. To verify, run on Linux/macOS CI or use WSL. Alternatively, refactor to use `pathlib.PurePosixPath` to make them runnable on Windows.

### 4.2 Test Coverage Gaps

| Area | Gap | Recommendation |
|------|-----|----------------|
| Agent-side WS client | No test verifies `_handle_urgent_command` applies command to `CommandState` | Add unit test with mock WebSocket |
| Reconnect/backoff | No test for auto-reconnect after disconnect | Add test with mock connection failure |
| Server restart | No test for WS recovery after server restart | Add integration test |
| Duplicate command | No test for replayed ACK | Add test |
| Token in logs | No automated check for token leakage | Add log-scanning test or review |
| `main.py` wiring | No test verifies `load_classification_dataset()` is called in `run_agent` | Add smoke test |
| DNS proxy integration | No test verifies dataset is loaded in production `run_agent` | Add smoke test |

---

## 5. Errors and Deficiencies

### Critical

1. **No automatic WebSocket reconnect/backoff** (`ws_agent_client.py`): After disconnect, `_running = False` and `_websocket = None`. No retry loop. Agent will not receive urgent commands until restart or manual reconnect. **Impact:** Urgent commands fall back to heartbeat polling (≤60s delay instead of ≤5s).

2. **Token in query string** (`ws_agent.py`, `ws_agent_client.py`): Device token transmitted in URL query parameter. Risk of logging by proxies/servers. **Impact:** Potential token leakage in access logs.

3. **Token logged at INFO level** (`ws_agent_client.py:_url` → `logger.info("WebSocket agent client connected: %s", url)`): Full URL including token may be written to agent log files. **Impact:** Token exposure in local log files.

### Medium

4. **`dashboard/package-lock.json` modified**: 39 deletions from a prior `npm install`. May break dashboard builds if committed. **Impact:** Build reproducibility.

5. **Detached HEAD**: All Phase 1 work is on detached HEAD with no branch. **Impact:** Work could be lost if not committed to a branch.

6. **No agent-side integration test for WS command application**: Backend integration test verifies ACK, but no test verifies the agent actually mutates `CommandState` (is_locked, etc.) upon receiving an urgent command. **Impact:** Regression risk.

### Low

7. **No test for reconnect/backoff, server restart, duplicate commands**: Code exists but untested. **Impact:** Regression risk.

8. **THREATMODEL.md append**: The new child-safety section was appended after the existing conclusion, creating a slightly awkward document structure (two "Conclusion" sections). **Impact:** Documentation quality.

---

## 6. Files Needing Modification (for future fix phase)

| Priority | File | Issue |
|----------|------|-------|
| P1 | `agent/service/ws_agent_client.py` | Add auto-reconnect with exponential backoff |
| P1 | `agent/service/ws_agent_client.py` | Remove token from log messages (log sanitized URL) |
| P1 | `backend/app/api/ws_agent.py` | Consider subprotocol auth instead of query param token |
| P2 | `dashboard/package-lock.json` | Revert to original (restore deleted deps) |
| P2 | `agent/tests/test_ws_agent_client.py` (new) | Add agent-side WS tests |
| P3 | `docs/THREATMODEL.md` | Restructure to merge child-safety section into main document |

---

## 7. Tests to Add

1. **Agent-side WebSocket command application test**: Verify `_handle_urgent_command` mutates `CommandState.is_locked` and sends ACK.
2. **WebSocket reconnect test**: Simulate connection drop, verify auto-reconnect.
3. **Server restart test**: Kill backend, restart, verify agent reconnects.
4. **Duplicate command ACK test**: Send same ACK twice, verify idempotent.
5. **Token leakage test**: Scan agent logs for token patterns after WS connect.
6. **Main.py wiring smoke test**: Verify `load_classification_dataset` is called in `run_agent`.

---

## 8. Remediation Plan (Priority Order)

1. **Create feature branch** and commit all Phase 1 changes (protect against data loss).
2. **Revert `dashboard/package-lock.json`** to original state.
3. **Add auto-reconnect with backoff** to `WebSocketAgentClient`.
4. **Sanitize token from logs** in `ws_agent_client.py`.
5. **Evaluate subprotocol auth** for WebSocket (or document query-param risk as accepted).
6. **Add agent-side WS tests** (command application, reconnect, duplicate).
7. **Restructure THREATMODEL.md** for cleaner document flow.
8. **Run full test suite** after all changes.

---

## 9. Risks to Current Data / Functionality

| Risk | Severity | Mitigation |
|------|----------|------------|
| Detached HEAD + uncommitted changes | **High** | Create branch and commit immediately |
| `package-lock.json` corruption | **Medium** | Revert before committing |
| Token in query string / logs | **Medium** | Sanitize logs; evaluate subprotocol auth |
| No WS auto-reconnect | **Medium** | Urgent commands fall back to heartbeat (≤60s) — functional but degraded |
| No agent-side WS test | **Low** | Backend integration test covers ACK path |

---

## 10. Conclusion

**NOT READY** for full Phase 1 closure.

While all F1–F5 deliverables are implemented and 703 tests pass, there are **3 critical gaps** that must be addressed before closure:

1. **No automatic WebSocket reconnect/backoff** — degrades urgent command delivery after any disconnect.
2. **Token exposure in query string and logs** — security risk for device token confidentiality.
3. **Detached HEAD with uncommitted changes** — all work at risk of loss.

**Recommended status:** READY FOR FIX — the implementation is functionally complete, but requires the remediation items in Section 8 before the Phase 1 gate can be formally closed.

---

*This audit was performed in read-only mode. No files were modified, no commits were made, no Git state was changed.*