# F5.1 – Child-View Route Authorization Report

- Date: 2026-12-26
- Scope: Child-view read-only route authorization (F5.1 only)
- Branch: `feature/requirements-completion`
- HEAD: `3813417293eb9e74af39ea38de04a87352064174` (no commit created)
- Working tree: changes are uncommitted (pre-existing provisioning changes preserved)

## 1. Result

F5.1 is implemented and covered by dedicated HTTP route tests:

- Child-view GET for its assigned child's records/reports/audit logs: allowed.
- Child-view GET for another parent's child/device/event/policy/request: 404 (no data disclosed).
- Child-view POST/PUT/PATCH/DELETE on parent routes: 403.
- Parent reads and mutations: regression verified.
- Anonymous access to protected routes: 401.

This report covers F5.1 only. It does not claim full F5 completion.

## 2. Implementation summary

### 2.1 Ownership helpers (`backend/app/services/ownership.py`)

Added actor-aware helpers that reuse the existing parent-ownership logic:

- `get_child_for_actor(db, child_id, parent)` – child-view is limited to
  `parent.child_view_child_id`; all other roles use `get_child_for_parent`.
- `get_device_for_actor(db, device_id, parent)` – child-view is limited to a
  device whose `child_id` equals `parent.child_view_child_id`; other roles use
  `get_device_for_parent`.
- `get_children_for_actor(db, parent)` – child-view returns only the assigned
  child; parent behavior is unchanged.
- `get_devices_for_actor(db, parent)` – child-view returns only devices of the
  assigned child; parent behavior is unchanged.

Client-supplied `child_id`/`device_id` values are never trusted: they are
checked against the server-side child-view scope before any query returns data.

### 2.2 Dependency fix (`backend/app/api/deps.py`)

Fixed `require_device_access` for the `child-view` role. The previous combined
branch checked `child.parent_id == parent.id` before the child-view scope check,
which made the child-view branch unreachable (it compared the child-view's own
id with the child's owning parent). The role is now handled separately:

- `child-view`: device must exist and belong to `child_view_child_id`.
- `admin`: retains the existing no-ownership-bypass behavior.

### 2.3 Read routes updated

Read-only routes now use the actor-aware helpers:

- `backend/app/api/children.py`: `GET /children`, `GET /children/{child_id}`.
- `backend/app/api/devices.py`: `GET /devices`, `GET /devices/{device_id}`,
  `GET /devices/{device_id}/status`.
- `backend/app/api/policies.py`: policy list/active/detail/integrity GETs.
- `backend/app/api/events.py`: `GET /events`, `GET /events/{event_id}`.
- `backend/app/api/reports.py`: all usage/top-apps/top-domains/blocked-count/
  quota-usage/child-activity reports, `/reports/device-status`,
  `/reports/unlock-requests`, `/reports/audit-history`.
- `backend/app/api/audit_log.py`: `GET /audit-logs`,
  `GET /audit-logs/{log_id}`.
- `backend/app/api/access_requests.py`: `GET /access-requests`.
- `backend/app/api/commands.py`: `GET /commands`.

### 2.4 Write access

All parent-facing mutation routes declare `require_csrf`, which rejects any
authenticated `child-view` session with HTTP 403 before the handler runs. This
covers child/device/policy/access-request mutations, pairing generation,
retention, telemetry-data deletion, and child-view provisioning. Device-token
routes (`/events`, `/events/batch`, `/commands/{id}/ack`,
`/pairing/verify`, `/pairing/refresh`, `/heartbeat`, `/api/agent/policy`) are
not parent session routes and are unchanged.

No new API endpoint, schema, migration, or authentication change was introduced.

## 3. Route matrix

Legend: PASS = implementation + route-level test evidence; 403/404 are the
denied responses.

| Method + Path | Child-view expected | Actual authorization | Ownership enforcement | Test evidence | Status |
|---|---|---|---|---|---|
| GET /children | assigned child only | allowed; returns assigned child | `get_children_for_actor` filters to `child_view_child_id` | `test_children_list_returns_only_assigned_child` | PASS |
| POST /children | denied | 403 via `require_csrf` | n/a (write) | `test_all_parent_mutations_return_403` | PASS |
| GET /children/{child_id} | assigned child only | allowed assigned; 404 other | `get_child_for_actor` | `test_child_get_own_and_cross_child_denied` | PASS |
| PATCH /children/{child_id} | denied | 403 | n/a (write) | mutation matrix | PASS |
| DELETE /children/{child_id} | denied | 403 | n/a (write) | mutation matrix | PASS |
| POST /children/{child_id}/child-view | denied | 403 | n/a (write/provision) | mutation matrix | PASS |
| GET /children/{child_id}/policies | assigned child only | allowed assigned; 404 other | `get_child_for_actor` | `test_policies_list_own_and_cross_child_denied` | PASS |
| POST /children/{child_id}/policies | denied | 403 | n/a (write) | mutation matrix | PASS |
| GET /children/{child_id}/policies/active | assigned child only | allowed assigned; 404 other | `get_child_for_actor` | `test_policy_detail_and_integrity_scope` | PASS |
| GET /children/{child_id}/policies/{policy_id} | assigned child + policy | allowed assigned; 404 otherwise | `get_child_for_actor` + policy child filter | `test_policy_detail_and_integrity_scope` | PASS |
| PATCH /children/{child_id}/policies/{policy_id} | denied | 403 | n/a (write) | mutation matrix | PASS |
| POST /children/{child_id}/policies/{policy_id}/activate | denied | 403 | n/a (write) | mutation matrix | PASS |
| GET /children/{child_id}/policies/{policy_id}/integrity | assigned child + policy | allowed assigned; 404 otherwise | `get_child_for_actor` + policy child filter | `test_policy_detail_and_integrity_scope` | PASS |
| GET /devices | assigned child's devices only | allowed; assigned child only | `get_devices_for_actor` | `test_devices_list_returns_only_assigned_child_devices` | PASS |
| GET /devices/{device_id} | assigned device only | allowed assigned; 404 other | `get_device_for_actor` | `test_device_get_own_and_cross_device_denied` | PASS |
| GET /devices/{device_id}/status | assigned device + matching child | allowed with matching child_id; 404 mismatch/other | `get_device_for_actor` + child_id check | `test_device_status_requires_matching_child` | PASS |
| PATCH /devices/{device_id} | denied | 403 | n/a (write) | mutation matrix | PASS |
| POST /devices/{device_id}/legal-uninstall | denied | 403 | n/a (write) | mutation matrix | PASS |
| DELETE /devices/{device_id} | denied | 403 | n/a (write) | mutation matrix | PASS |
| POST /devices/{device_id}/commands | denied | 403 | n/a (write) | mutation matrix | PASS |
| GET /commands?device_id= | assigned device only | allowed assigned; 404 other | `get_device_for_actor` | `test_commands_list_scoped_to_assigned_device` | PASS |
| GET /events?child_id= | assigned child only | allowed assigned; 404 other | `get_child_for_actor` | `test_events_list_and_detail_scoped` | PASS |
| POST /events | denied to parent session | device-token route; child-view session has no device token (401) | device token ownership | not a parent-session route | N/A |
| POST /events/batch | denied to parent session | device-token route; 401 for session | device token ownership | not a parent-session route | N/A |
| GET /events/{event_id}?child_id= | assigned child + event | allowed assigned; 404 mismatch/other | `get_child_for_actor` + event child filter | `test_events_list_and_detail_scoped` | PASS |
| GET /reports/usage/daily | assigned child only | allowed assigned; 404 other | `get_child_for_actor` | `test_reports_usage_daily_scoped_to_assigned_child` | PASS |
| GET /reports/usage/weekly | assigned child only | allowed assigned; 404 other | `get_child_for_actor` | `test_reports_other_endpoints_scope` | PASS |
| GET /reports/top-apps | assigned child only | allowed assigned; 404 other | `get_child_for_actor` | `test_reports_other_endpoints_scope` | PASS |
| GET /reports/top-domains | assigned child only | allowed assigned; 404 other | `get_child_for_actor` | `test_reports_other_endpoints_scope` | PASS |
| GET /reports/blocked-count | assigned child only | allowed assigned; 404 other | `get_child_for_actor` | `test_reports_other_endpoints_scope` | PASS |
| GET /reports/quota-usage | assigned child only | allowed assigned; 404 other | `get_child_for_actor` | `test_reports_other_endpoints_scope` | PASS |
| GET /reports/child-activity | assigned child only | allowed assigned; 404 other | `get_child_for_actor` | `test_reports_other_endpoints_scope` | PASS |
| GET /reports/device-status | assigned child's devices only | allowed; assigned child only | `get_devices_for_actor` | `test_reports_device_status_only_assigned_child`, query-param bypass test | PASS |
| GET /reports/unlock-requests | assigned child's requests only | allowed assigned; 404 other child_id | child-view scoped query / `get_child_for_actor` for parent | `test_unlock_requests_scoped` | PASS |
| GET /reports/audit-history | assigned child's logs only | allowed assigned; 404 other child_id | child-view scoped query with owning parent id | `test_reports_audit_history_scoped` | PASS |
| POST /reports/retention/run | denied | 403 | n/a (write) | mutation matrix | PASS |
| DELETE /reports/children/{child_id}/data | denied | 403 | n/a (write) | mutation matrix | PASS |
| GET /audit-logs | assigned child's logs only | allowed assigned; 404 other child_id | child-view scoped to assigned child + owning parent | `test_audit_logs_list_and_detail_scoped` | PASS |
| GET /audit-logs/{log_id} | assigned child's log only | allowed assigned; 404 other | child-view scoped log query | `test_audit_logs_list_and_detail_scoped` | PASS |
| GET /access-requests | assigned child's requests only | allowed assigned; 404 other child_id | child-view scoped query | `test_access_requests_scoped` | PASS |
| POST /access-requests | denied to parent session | device-token route; 401 for session | device token ownership | not a parent-session route | N/A |
| PATCH /access-requests/{request_id} | denied | 403 | n/a (write) | mutation matrix | PASS |
| GET /access-requests/device/status | device-token route | device token required; session 401 | device token ownership | not a parent-session route | N/A |
| POST /pairing/generate | denied | 403 | n/a (write) | mutation matrix | PASS |
| POST /pairing/verify | device-token route | device token required; session 401 | pairing code/device ownership | not a parent-session route | N/A |
| POST /pairing/refresh | device-token route | device token required; session 401 | refresh token ownership | not a parent-session route | N/A |
| POST /heartbeat | device-token route | device token required; session 401 | device token ownership | not a parent-session route | N/A |
| GET /api/agent/policy | device-token route | device token required; session 401 | device token ownership | not a parent-session route | N/A |
| GET /auth/me | own identity | allowed | n/a (self; no child data) | existing auth suite | PASS |
| POST /auth/login, POST /auth/register | public | public | n/a | anonymous/login tests | PASS |
| POST /auth/logout | own session | allowed | n/a (session lifecycle out of scope) | not changed | PASS |
| GET /health | public | public | n/a | existing health tests | PASS |

## 4. Ownership / IDOR evidence

- Child-view GET `/children/{other_child}` → 404.
- Child-view GET `/devices/{other_device}` → 404.
- Child-view GET `/reports/usage/daily?child_id={other_child}` → 404.
- Child-view GET `/reports/usage/daily?child_id={other_child}&parent_id={own_child}` → 404.
- Child-view GET `/audit-logs?child_id={other_child}&parent_id={own_child}` → 404.
- Child-view GET `/events?child_id={other_child}&device_id={own_device}` → 404.
- Child-view GET `/events/{own_event}?child_id={other_child}` → 404.
- Child-view GET `/reports/device-status?child_id={other_child}` → 200 but returns only assigned child's device.
- Child-view GET `/children/{child_b}/policies/{policy_b}` → 404.
- All mutation attempts use valid parent-shaped payloads and still return 403.

## 5. Parent regression

- Parent GET own child/device/status/policies/reports/audit/events: 200.
- Parent GET other parent's child/device: 404.
- Parent PATCH child, create policy, PATCH policy, activate policy, PATCH device,
  send device command, resolve access request, create child, delete child: PASS.
- Anonymous GET on protected child/device/policy/report/event/audit routes: 401.

## 6. Test results

New dedicated route-level file: `backend/tests/test_child_view_routes.py`
(22 tests across allowed reads, denied mutations, parent regression, anonymous).

- New child-view route tests: 22 passed.
- Dedicated provisioning tests: 6 passed.
- New child-view route + provisioning files together: 28 passed.
- Related auth/ownership/route suites (provisioning + security negative +
  children/devices/events/reports/access requests/policies/commands): 208 passed
  in the targeted run before the final test additions.
- Full backend suite: 493 passed, 0 failed, 0 skipped (471 baseline + 22 new),
  165.97s. Warnings are pre-existing deprecation warnings (passlib/argon2,
  SQLAlchemy/SQLite, httpx/starlette); none are failures.

## 7. Verification commands and results

- `python -m pytest tests/test_child_view_routes.py tests/test_child_view_provisioning.py -q`
  → 28 passed.
- Full `python -m pytest -q` from `backend/` → 493 passed, 0 failed, 0 skipped
  (165.97s). Baseline was 471/471; the 22 additional tests are the new
  child-view route coverage.
- `git diff --check`: clean (no whitespace errors).

## 8. Remaining gaps / out of scope

- Session revocation and logout/session lifecycle: not changed, not verified
  under F5.1.
- Admin RBAC route guards: not changed, not verified under F5.1.
- Inactive-account login behavior: not verified under F5.1.
- `Events.subject` encryption: not changed.
- Agent/Dashboard behavior: not changed.
- Full F5 completion is not claimed; only F5.1 child-view route authorization.

## 9. Confirmations

- No session lifecycle changes.
- No Admin RBAC changes.
- No commit/push/merge.
- No reset/checkout/stash/clean/rebase.
- Existing uncommitted provisioning changes were preserved.
- No migration and no new API endpoint were created.