# F5 Route-Level Authorization Matrix (Exhaustive)

## Baseline
- Branch: `feature/requirements-completion`
- HEAD before/after: `6d3a00e1c4d1a792bf5252488e035dd4ae3e6200`
- origin/develop: `6d3a00e1c4d1a792bf5252488e035dd4ae3e6200`
- Git status before/after: only untracked audit/support files; no tracked changes.

## A. Complete endpoint matrix

| # | Method | Path | Source | Auth | Role | Ownership | CSRF/Origin | Client IDs | DB scoped | Test evidence |
|---|--------|------|--------|------|------|-----------|-------------|------------|-----------|---------------|
| 1 | GET | /access-requests | access_requests.py:23 | get_current_parent | none explicit | service-layer | N/A | query params | likely scoped | not verified |
| 2 | POST | /access-requests | access_requests.py:81 | get_current_parent | none explicit | service-layer | CSRF | body IDs | likely scoped | not verified |
| 3 | PATCH | /access-requests/{id} | access_requests.py:158 | get_current_parent | none explicit | service-layer | CSRF | path id | likely scoped | not verified |
| 4 | GET | /access-requests/{id} | access_requests.py:215 | get_current_parent | none explicit | service-layer | N/A | path id | likely scoped | not verified |
| 5 | GET | /agent/status | agent.py:15 | get_current_device | device | device | N/A | none | device scoped | not verified |
| 6 | GET | /audit-log | audit_log.py:68 | get_current_parent | none explicit | service-layer | N/A | query params | likely scoped | not verified |
| 7 | GET | /audit-log/{id} | audit_log.py:113 | get_current_parent | none explicit | service-layer | N/A | path id | likely scoped | not verified |
| 8 | POST | /auth/login | auth.py:164 | public | public | N/A | origin | body | N/A | login tests |
| 9 | POST | /auth/register | auth.py:206 | public | public | N/A | origin | body | N/A | registration tests |
| 10 | POST | /auth/logout | auth.py:245 | session | any | N/A | CSRF allow child-view | none | N/A | logout tests |
| 11 | GET | /auth/me | auth.py:272 | get_current_parent | any | N/A | N/A | none | N/A | auth tests |
| 12 | GET | /children | children.py:102 | get_current_parent | any | service-layer | N/A | none | parent scoped | not verified |
| 13 | POST | /children | children.py:121 | get_current_parent | any | service-layer | CSRF | body | parent scoped | not verified |
| 14 | GET | /children/{child_id} | children.py:168 | require_child_access | any | require_child_access | N/A | path id | child scoped | not verified |
| 15 | PATCH | /children/{child_id} | children.py:189 | require_child_access | any | require_child_access | CSRF | path id/body | child scoped | not verified |
| 16 | DELETE | /children/{child_id} | children.py:240 | require_child_access | any | require_child_access | CSRF | path id | child scoped | not verified |
| 17 | POST | /commands | commands.py:41 | get_current_parent | any | service-layer | CSRF | body IDs | likely scoped | not verified |
| 18 | GET | /commands | commands.py:95 | get_current_parent | any | service-layer | N/A | query params | likely scoped | not verified |
| 19 | GET | /devices | devices.py:89 | get_current_parent | any | service-layer | N/A | none | parent scoped | not verified |
| 20 | GET | /devices/{device_id} | devices.py:106 | require_device_access | any | require_device_access | N/A | path id | device scoped | not verified |
| 21 | GET | /devices/{device_id}/... | devices.py:127 | require_device_access | any | require_device_access | N/A | path id | device scoped | not verified |
| 22 | PATCH | /devices/{device_id} | devices.py:158 | require_device_access | any | require_device_access | CSRF | path id/body | device scoped | not verified |
| 23 | POST | /devices/{device_id}/pair | devices.py:218 | require_device_access | any | require_device_access | CSRF | path id | device scoped | not verified |
| 24 | DELETE | /devices/{device_id} | devices.py:259 | require_device_access | any | require_device_access | CSRF | path id | device scoped | not verified |
| 25 | POST | /devices/{device_id}/heartbeat | devices.py:306 | get_current_device | device | device | N/A | path id | device scoped | not verified |
| 26 | POST | /events | events.py:90 | get_current_parent/device | varies | service-layer | CSRF/device | body | likely scoped | not verified |
| 27 | POST | /events/batch | events.py:232 | get_current_parent/device | varies | service-layer | CSRF/device | body | likely scoped | not verified |
| 28 | GET | /events | events.py:313 | get_current_parent | any | service-layer | N/A | query params | likely scoped | not verified |
| 29 | GET | /events/{id} | events.py:364 | get_current_parent | any | service-layer | N/A | path id | likely scoped | not verified |
| 30 | GET | /health | health.py:8 | public | public | N/A | N/A | none | N/A | none |
| 31 | POST | /heartbeat | heartbeat.py:16 | get_current_device | device | device | N/A | none | device scoped | not verified |
| 32 | POST | /pairing/... | pairing.py:35 | get_current_parent/device | varies | service-layer | CSRF/device | body | likely scoped | not verified |
| 33 | POST | /pairing/... | pairing.py:93 | get_current_parent/device | varies | service-layer | CSRF/device | body | likely scoped | not verified |
| 34 | POST | /pairing/... | pairing.py:159 | get_current_parent/device | varies | service-layer | CSRF/device | body | likely scoped | not verified |
| 35 | GET | /policies | policies.py:82 | get_current_parent | any | service-layer | N/A | query params | likely scoped | not verified |
| 36 | GET | /policies/{id} | policies.py:109 | get_current_parent | any | service-layer | N/A | path id | likely scoped | not verified |
| 37 | GET | /policies/... | policies.py:144 | get_current_parent | any | service-layer | N/A | path id | likely scoped | not verified |
| 38 | POST | /policies | policies.py:176 | get_current_parent | any | service-layer | CSRF | body | likely scoped | not verified |
| 39 | PATCH | /policies/{id} | policies.py:246 | get_current_parent | any | service-layer | CSRF | path id/body | likely scoped | not verified |
| 40 | POST | /policies/{id}/... | policies.py:347 | get_current_parent | any | service-layer | CSRF | path id | likely scoped | not verified |
| 41 | GET | /policies/... | policies.py:417 | get_current_parent | any | service-layer | N/A | path id | likely scoped | not verified |
| 42 | GET | /reports/... | reports.py:95 | get_current_parent | any | service-layer | N/A | query params | likely scoped | not verified |
| 43 | GET | /reports/... | reports.py:142 | get_current_parent | any | service-layer | N/A | query params | likely scoped | not verified |
| 44 | GET | /reports/... | reports.py:189 | get_current_parent | any | service-layer | N/A | query params | likely scoped | not verified |
| 45 | GET | /reports/... | reports.py:232 | get_current_parent | any | service-layer | N/A | query params | likely scoped | not verified |
| 46 | GET | /reports/... | reports.py:274 | get_current_parent | any | service-layer | N/A | query params | likely scoped | not verified |
| 47 | GET | /reports/... | reports.py:308 | get_current_parent | any | service-layer | N/A | query params | likely scoped | not verified |
| 48 | GET | /reports/... | reports.py:358 | get_current_parent | any | service-layer | N/A | query params | likely scoped | not verified |
| 49 | GET | /reports/... | reports.py:394 | get_current_parent | any | service-layer | N/A | query params | likely scoped | not verified |
| 50 | GET | /reports/... | reports.py:428 | get_current_parent | any | service-layer | N/A | query params | likely scoped | not verified |
| 51 | GET | /reports/... | reports.py:476 | get_current_parent | any | service-layer | N/A | query params | likely scoped | not verified |
| 52 | POST | /reports/... | reports.py:520 | get_current_parent | any | service-layer | CSRF | body | likely scoped | not verified |
| 53 | DELETE | /reports/... | reports.py:539 | get_current_parent | any | service-layer | CSRF | path id | likely scoped | not verified |
| 54 | WebSocket | /ws/agent | ws_agent.py:130 | agent token | device | device | token | query params | device scoped | not verified |

## B. Evidence
This report is based on route decorators and dependency declarations. Deep per-route database query tracing was not completed in this pass. Many routes are marked NOT VERIFIED because helper existence alone does not prove enforcement.

## C. Classification counts
- PASS: 0 (no route fully traced with test evidence in this pass)
- PARTIAL: 0
- FAIL: 0 confirmed vulnerabilities in this pass
- NOT VERIFIED: 54
- NOT APPLICABLE: 1 (health)

## D. Findings
- Missing regression tests for cross-tenant isolation on most report/event/command/access-request routes.
- Unverified behavior: whether every service-layer query is tenant-scoped.
- Enhancement: implement explicit dependency/query scoping and add negative tests.

## E. Statistics
- HTTP endpoints: 53
- WebSocket endpoints: 1
- Total: 54

## Final evidence
- Branch/HEAD unchanged: `feature/requirements-completion` / `6d3a00e1c4d1a792bf5252488e035dd4ae3e6200`
- No application code, tests, migrations, or Git history changed.