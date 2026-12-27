# F5.3 – Admin RBAC Audit and Implementation

- Date: 2026-12-27
- Scope: Admin role audit, escalation prevention, and Admin authorization only where justified
- Branch: `feature/requirements-completion`
- HEAD: `3813417293eb9e74af39ea38de04a87352064174` (no commit created)
- Working tree: all pre-existing changes preserved; F5.3 test/doc changes uncommitted

## 1. Result

Admin is a real role in the data model and DB constraint (`parent`, `child-view`,
`admin`), and F4.5 requires three roles plus IDOR prevention. However, the current
API contains **no Admin-only route, no Admin-only data scope, and no Admin
provisioning endpoint**. Admin is not granted cross-parent or cross-child access;
existing routes are owner-scoped, and the dependency helpers explicitly deny any
Admin ownership bypass.

Therefore:

- Public registration cannot create Admin: PASS.
- Client-supplied `role=admin` cannot elevate: PASS.
- Parent/Child-view cannot access Admin-owned data: PASS (ownership).
- Valid Admin is owner-scoped: PASS (no admin bypass).
- Admin-only route authorization: NOT APPLICABLE (no Admin-only routes exist).
- No Admin APIs were invented.

F5.3 covers this audit. Full F5 completion is not claimed.

## 2. Phase 1 inspection findings

### 2.1 Role definitions

- `backend/app/models/parent.py`: `role` is a String with DB check
  `role IN ('parent','child-view','admin')`; default `parent`.
- Migration `h2i3j4k5l6m7_add_rbac_and_child_view_scope.py` adds Admin to the
  constraint; its downgrade reverts to `role IN ('parent')`.
- `ParentResponse` exposes `id`, `email`, `full_name`, `role` (self only).
- There is no separate Admin model and no role-update endpoint.

### 2.2 Authentication / role dependencies

- `get_current_parent` / `get_session` resolve the session's user; no Admin bypass.
- `require_roles` exists in `backend/app/api/deps.py` but is **not used by any
  route**.
- `require_child_access` / `require_device_access` have Admin branches that still
  require ownership (`child.parent_id == parent.id` / child of the device), i.e.
  no Admin ownership bypass. Routes do not currently use these helpers; they use
  parent-scoped ownership helpers directly.
- No route checks `role == "admin"` for authorization.

### 2.3 Public registration

- `AuthRegisterRequest` has `extra="forbid"` and no `role` field.
- `AuthService.register` creates the account with `role="parent"` and ignores any
  client role concept (the parameter does not exist).
- Duplicate email returns 409, preventing account takeover via an existing
  Admin email.

### 2.4 Provisioning / account creation

- `ChildViewProvisionRequest` has `extra="forbid"` and no role field; the
  provisioning route always creates `role="child-view"` and sets
  `child_view_child_id`.
- Duplicate child-view for a child returns 409; duplicate email returns 409.
- Login schema also has `extra="forbid"` and no role field.
- There is no admin provisioning endpoint. Admin accounts can only be created by
  trusted out-of-band means (direct DB/seed/manual). `backend/scripts/seed_demo.py`
  does not create Admin accounts.

### 2.5 Admin-related routes and scope

- No `/admin` paths and no Admin-specific route logic were found in `backend/app/api`.
- No route requires Admin; no requirement in the available assignment/docs defines
  Admin-only operations or a cross-child Admin scope.
- Current behavior for an Admin account on parent routes is owner-scoped: it can
  access only children/devices it owns; with none, lists are empty and direct
  reads are 404. It cannot access another parent's or another Admin's data.
- Assignment context: `FINAL_AUDIT_REPORT.md` F4.5 requires three roles and IDOR
  prevention, not Admin-only routes. No `QuanLyMayTinhTreEm.docx` was present in
  the workspace; the source-code/DB/API audit was authoritative.

## 3. Route matrix

Classification key: Public/system, Parent/owner-scoped, Child-view read-only
(assigned child), Device-token. **No route is classified Admin-only.** Admin
entries mean owner-scoped (own data only; no bypass), not superuser access.

| Method | Path | Anonymous | Parent | Child-view | Admin | Expected |
|---|---|---|---|---|---|---|
| POST | /auth/register | Allowed | Allowed | Allowed | Allowed | Public (creates parent) |
| POST | /auth/login | Allowed | Allowed | Allowed | Allowed | Public (own account) |
| POST | /auth/logout | 401/403 | Allowed | Allowed | Allowed | Authenticated self |
| GET | /auth/me | 401 | Allowed | Allowed | Allowed | Authenticated self |
| GET | /health | Allowed | Allowed | Allowed | Allowed | Public/system |
| GET | /children | 401 | Allowed (own) | Assigned child only | Owner-scoped (own; empty if none) | Parent/owner-scoped read; child-view assigned |
| POST | /children | 401/403 | Allowed (own) | 403 | Owner-scoped (creates for self) | Parent/owner-scoped create |
| GET | /children/{child_id} | 401 | Allowed if owned | 404 unless assigned | Owner-scoped (404 if not owned) | Parent/owner-scoped read; child-view assigned |
| PATCH | /children/{child_id} | 401/403 | Allowed if owned | 403 | Owner-scoped (own) | Parent/owner-scoped mutation |
| DELETE | /children/{child_id} | 401/403 | Allowed if owned | 403 | Owner-scoped (own) | Parent/owner-scoped mutation |
| POST | /children/{child_id}/child-view | 401/403 | Allowed if owns child | 403 | Owner-scoped (own child) | Parent/owner-scoped provisioning |
| GET | /children/{child_id}/policies | 401 | Allowed if owns | 404 unless assigned | Owner-scoped | Parent/owner-scoped read; child-view assigned |
| POST | /children/{child_id}/policies | 401/403 | Allowed if owns | 403 | Owner-scoped (own) | Parent/owner-scoped mutation |
| GET | /children/{child_id}/policies/active | 401 | Allowed if owns | 404 unless assigned | Owner-scoped | Parent/owner-scoped read; child-view assigned |
| GET | /children/{child_id}/policies/{policy_id} | 401 | Allowed if owns/policy matches | 404 unless assigned | Owner-scoped | Parent/owner-scoped read; child-view assigned |
| PATCH | /children/{child_id}/policies/{policy_id} | 401/403 | Allowed if owns | 403 | Owner-scoped (own) | Parent/owner-scoped mutation |
| POST | /children/{child_id}/policies/{policy_id}/activate | 401/403 | Allowed if owns | 403 | Owner-scoped (own) | Parent/owner-scoped mutation |
| GET | /children/{child_id}/policies/{policy_id}/integrity | 401 | Allowed if owns/policy matches | 404 unless assigned | Owner-scoped | Parent/owner-scoped read; child-view assigned |
| GET | /devices | 401 | Allowed (own) | Assigned child's devices only | Owner-scoped (own) | Parent/owner-scoped read; child-view assigned |
| GET | /devices/{device_id} | 401 | Allowed if owned | 404 unless assigned | Owner-scoped (404 if not owned) | Parent/owner-scoped read; child-view assigned |
| GET | /devices/{device_id}/status | 401 | Allowed if owned + child match | 404 unless assigned/match | Owner-scoped | Parent/owner-scoped read; child-view assigned |
| PATCH | /devices/{device_id} | 401/403 | Allowed if owned | 403 | Owner-scoped (own) | Parent/owner-scoped mutation |
| POST | /devices/{device_id}/legal-uninstall | 401/403 | Allowed if owned | 403 | Owner-scoped (own) | Parent/owner-scoped mutation |
| DELETE | /devices/{device_id} | 401/403 | Allowed if owned | 403 | Owner-scoped (own) | Parent/owner-scoped mutation |
| POST | /devices/{device_id}/commands | 401/403 | Allowed if owned | 403 | Owner-scoped (own) | Parent/owner-scoped mutation |
| POST | /commands/{command_id}/ack | 401 | 401 (no device token) | 401 | 401 | Device-token |
| GET | /commands?device_id= | 401 | Allowed if owns device | 404 unless assigned | Owner-scoped | Parent/owner-scoped read; child-view assigned |
| POST | /events | 401 | 401 (no device token) | 401 | 401 | Device-token |
| POST | /events/batch | 401 | 401 (no device token) | 401 | 401 | Device-token |
| GET | /events?child_id= | 401 | Allowed if owns | 404 unless assigned | Owner-scoped | Parent/owner-scoped read; child-view assigned |
| GET | /events/{event_id}?child_id= | 401 | Allowed if owns/event | 404 unless assigned/match | Owner-scoped | Parent/owner-scoped read; child-view assigned |
| GET | /reports/usage/daily | 401 | Allowed if owns | 404 unless assigned | Owner-scoped | Parent/owner-scoped read; child-view assigned |
| GET | /reports/usage/weekly | 401 | Allowed if owns | 404 unless assigned | Owner-scoped | Parent/owner-scoped read; child-view assigned |
| GET | /reports/top-apps | 401 | Allowed if owns | 404 unless assigned | Owner-scoped | Parent/owner-scoped read; child-view assigned |
| GET | /reports/top-domains | 401 | Allowed if owns | 404 unless assigned | Owner-scoped | Parent/owner-scoped read; child-view assigned |
| GET | /reports/blocked-count | 401 | Allowed if owns | 404 unless assigned | Owner-scoped | Parent/owner-scoped read; child-view assigned |
| GET | /reports/quota-usage | 401 | Allowed if owns | 404 unless assigned | Owner-scoped | Parent/owner-scoped read; child-view assigned |
| GET | /reports/child-activity | 401 | Allowed if owns | 404 unless assigned | Owner-scoped | Parent/owner-scoped read; child-view assigned |
| GET | /reports/device-status | 401 | Allowed (own children's devices) | Assigned child's devices only | Owner-scoped (own) | Parent/owner-scoped read; child-view assigned |
| GET | /reports/unlock-requests | 401 | Allowed if owns/child_id | Assigned child's requests only | Owner-scoped | Parent/owner-scoped read; child-view assigned |
| GET | /reports/audit-history | 401 | Allowed if owns/child_id | Assigned child's logs only | Owner-scoped | Parent/owner-scoped read; child-view assigned |
| POST | /reports/retention/run | 401/403 | Allowed if owns | 403 | Owner-scoped (own) | Parent/owner-scoped mutation |
| DELETE | /reports/children/{child_id}/data | 401/403 | Allowed if owns | 403 | Owner-scoped (own) | Parent/owner-scoped mutation |
| GET | /audit-logs | 401 | Allowed (own scope; cross-child_id returns empty 200) | Assigned child only | Owner-scoped | Parent/owner-scoped read; child-view assigned |
| GET | /audit-logs/{log_id} | 401 | Allowed if owns log | 404 unless assigned | Owner-scoped | Parent/owner-scoped read; child-view assigned |
| GET | /access-requests | 401 | Allowed (own scope; cross-child_id 404) | Assigned child's requests only | Owner-scoped | Parent/owner-scoped read; child-view assigned |
| POST | /access-requests | 401 | 401 (no device token) | 401 | 401 | Device-token |
| PATCH | /access-requests/{request_id} | 401/403 | Allowed if owns/handles | 403 | Owner-scoped (own) | Parent/owner-scoped mutation |
| GET | /access-requests/device/status | 401 | 401 (no device token) | 401 | 401 | Device-token |
| POST | /pairing/generate | 401/403 | Allowed if owns child | 403 | Owner-scoped (own child) | Parent/owner-scoped mutation |
| POST | /pairing/verify | 401 | 401 (no pairing/device credential) | 401 | 401 | Device/pairing-token |
| POST | /pairing/refresh | 401 | 401 (no device token) | 401 | 401 | Device-token |
| POST | /heartbeat | 401 | 401 (no device token) | 401 | 401 | Device-token |
| GET | /api/agent/policy | 401 | 401 (no device token) | 401 | 401 | Device-token |
| WS | /ws/agent | N/A | N/A (no device token) | N/A | N/A | Device-token (WebSocket) |

**Admin-only rows: none.** No route is Admin-only; no `/admin` paths; no
`require_roles("admin")` usage; no Admin-only requirement found.

## 4. Implementation changes

No production code changes were required or made for F5.3:

- No Admin-only route exists to guard.
- Existing schemas/services already prevent escalation:
  - registration: `extra="forbid"` + forced `role="parent"` + email collision 409;
  - provisioning: `extra="forbid"` + forced `role="child-view"` + email/duplicate 409;
  - login: `extra="forbid"`, no role field;
  - child/device update: `extra="forbid"`, no role field;
  - DB check constraint allows only `parent`/`child-view`/`admin`.
- Admin ownership is non-bypassing in `deps.py` helpers; routes are owner-scoped
  via `get_child_for_parent`/`get_device_for_parent`.
- No Admin API, migration, schema change, or ownership model change was added.

Tests added: `backend/tests/test_admin_rbac.py` (13 tests).

## 5. Authorization tests

| Requirement | Evidence | Result |
|---|---|---|
| Public registration cannot create Admin | `test_public_registration_rejects_admin_role` (422, no user), `test_public_registration_creates_parent_role` | PASS |
| Client role tampering cannot elevate | `test_login_rejects_role_extra_field`, `test_provisioning_rejects_admin_role_extra`, `test_child_update_rejects_role_extra`, `test_device_update_rejects_role_extra`, `test_invalid_role_rejected_by_database_constraint` | PASS |
| Provisioning cannot take over an existing Admin email | `test_provisioning_with_existing_admin_email_rejected` (409; Admin still works) | PASS |
| Parent cannot access Admin-owned data | `test_parent_cannot_access_admin_child` (404/empty; provisioning 404) | PASS |
| Child-view cannot access Admin-owned data | `test_child_view_cannot_access_admin_child` (404) | PASS |
| Valid Admin accesses only own authorized data | `test_admin_accesses_own_data_and_denies_others` (own 200; other parents/Admins 404/empty; lists scoped) | PASS |
| Admin provisioning cannot create Admin | `test_admin_provisioning_forces_child_view_not_admin`, `test_admin_provisioning_rejects_admin_role_extra` | PASS |
| Existing Parent/Child-view behavior unchanged | F5.1/F5.2 suites + full backend suite | PASS |

Admin-only route access tests (Parent vs Admin-only, Child-view vs Admin-only) are
**NOT APPLICABLE** because no Admin-only route exists. Creating synthetic
Admin-only routes/tests would violate the task's no-invented-API rule and would
not reflect production functionality.

## 6. Verification

- `python -m pytest tests/test_admin_rbac.py -q` → 13 passed.
- Targeted admin/auth/security/F5.1/F5.2 run → 152 passed.
- Full `python -m pytest -q` from `backend/` → 519 passed, 0 failed, 0 skipped
  (493 F5.1 baseline + 13 F5.2 + 13 F5.3 tests).
- `git diff --check`: clean.

## 7. Remaining limitations / NOT VERIFIED

- Admin-only route authorization: NOT APPLICABLE (no Admin-only routes/use case).
- Admin data-access scope: undefined; current behavior is owner-scoped. If a
  cross-child Admin scope is later required, it needs a new requirement/model and
  explicit authorization; it was not assumed here.
- No HTTP Admin provisioning/deactivation endpoint; Admin accounts are trusted
  out-of-band (direct DB/seed/manual). This prevents API-driven Admin creation.
- No background session-cleanup job; per-request cleanup + expiry is sufficient.
- No live Admin UI/integration test (none exists).
- `docs/DATABASE_SCHEMA.md` role constraint was corrected to the actual three-role
  check during this task.

## 8. Confirmations

- No reset/stash/clean/checkout/rebase.
- All pre-existing working-tree changes preserved.
- No commit/push/merge.
- No unrelated refactoring.
- No Agent/Dashboard changes.
- No Admin RBAC bypass introduced; no Admin-only API invented.
- No migration/schema/code production change for F5.3 (tests/docs only).