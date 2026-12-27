# F5 RBAC Gap Assessment (Read-Only)

## Git state
- Branch: feature/requirements-completion
- HEAD: 3813417293eb9e74af39ea38de04a87352064174
- Working tree: NOT clean. Uncommitted: provisioning endpoint + schemas + provisioning tests (pre-existing), F5.1 route authorization changes + new route tests, F5.2 session revocation changes + new session tests, F5.3 Admin RBAC tests + reports + DATABASE_SCHEMA doc correction. No commit/push performed. Full suite result is recorded in F5_SESSION_REVOCATION_REPORT.md and F5_ADMIN_RBAC_REPORT.md.

## Child-view read-only route matrix (summary)

F5.1 child-view route authorization is implemented and covered by HTTP route tests
(`backend/tests/test_child_view_routes.py`, 22 tests). Full matrix: see
`audit/F5_CHILD_VIEW_ROUTE_AUTH_REPORT.md`.

| Route group | Method | Child-view expected | Status |
|---|---|---|---|
| Children list/get | GET | assigned child only | PASS (route-tested) |
| Children create/update/delete/provision | POST/PATCH/DELETE/POST | denied (403) | PASS (route-tested) |
| Devices list/get/status | GET | assigned child device(s) only | PASS (route-tested) |
| Devices mutations | POST/PATCH/DELETE | denied (403) | PASS (route-tested) |
| Policies GET list/active/detail/integrity | GET | assigned child only | PASS (route-tested) |
| Policies POST/PATCH/activate | POST/PATCH | denied (403) | PASS (route-tested) |
| Reports (usage/top-apps/top-domains/blocked/quota/activity/device-status/unlock/audit-history) | GET | assigned child only | PASS (route-tested) |
| Reports retention run / child data delete | POST/DELETE | denied (403) | PASS (route-tested) |
| Events list/get | GET | assigned child only | PASS (route-tested) |
| Events ingest/batch | POST | device-token route, not parent session | N/A (unchanged) |
| Access requests GET | GET | assigned child only | PASS (route-tested) |
| Access requests create/resolve | POST/PATCH | denied for parent session (403); create is device-token | PASS for resolve; create N/A |
| Commands GET | GET | assigned device only | PASS (route-tested) |
| Commands send/ack | POST/POST | denied for parent session / device-token | PASS for send; ack N/A |
| Audit logs list/detail | GET | assigned child only | PASS (route-tested) |

## Session lifecycle / revocation (F5.2)

| Behavior | Implementation / test | Status |
|---|---|---|
| Active child-view login succeeds | new session test | PASS |
| Inactive child-view login rejected | new session test (helper + direct is_active) | PASS |
| Existing child-view session works before revocation | new session test | PASS |
| Deactivate account deletes sessions | `deactivate_account` + new test | PASS |
| Old session rejected after revocation (cookie/token) | new session tests | PASS |
| New login after revocation rejected | new session test | PASS |
| Parent sessions remain valid | new session tests | PASS |
| One child-view revocation does not affect another | new session test | PASS |
| Logout deletes server-side session (child-view and parent) | new session tests | PASS |
| Session token not exposed in response bodies | new session test | PASS |

Full matrix and evidence: `audit/F5_SESSION_REVOCATION_REPORT.md`.

## Session lifecycle (updated by F5.2)

- Session stored in DB via `sessions` table with hashed tokens; cookie maps to
  the row by `session_token_hash`.
- Inactive account login: rejected and tested.
- Revocation: `deactivate_account` sets `is_active=False` and deletes all user
  sessions; `is_active=False` alone rejects/marks revoked the old session on
  the next request; `revoke_all_user_sessions` deletes all sessions; logout
  deletes the current session. Server-side enforcement is in `get_session`.
- Logout: invalidates the server-side session (tested for child-view and parent).
- Parent session isolation: tested for child-view/parent and parent/parent cases.

## Admin RBAC

Audit result: no `/admin` routes or Admin-only endpoints exist, so there are no
Admin-only route guards to add. Admin is owner-scoped in deps and cannot bypass
parent-child ownership. The only verified paths into the role are provisioning,
which forces `child-view`, and trusted out-of-band provisioning; no Admin
provisioning/deactivation endpoint exists by design. `require_roles` exists but
is unused. Full matrix and evidence: `audit/F5_ADMIN_RBAC_REPORT.md` (13 tests).
This is a deliberate scope decision, not an unverified gap.

- Role 'admin' allowed in DB constraint.
- No admin provisioning endpoint found (by design).
- No admin-only routes identified; admin treated as owner-scoped in deps.
- Public registration forces role='parent' (verified: `test_public_registration_creates_parent_role`).
- Admin route coverage: N/A (no Admin-only routes); escalation prevention PASS.

## Test coverage
- Provisioning: 6 tests PASS.
- F5.1 child-view route tests: 22 tests PASS (allowed reads, cross-child 404,
  all parent mutations 403, parent regression, anonymous 401).
- F5.2 session revocation/inactive-account tests: 13 tests PASS.
- F5.3 Admin RBAC escalation tests: 13 tests PASS (Admin cannot reach
  parent-child data; registration forces parent; provisioning forces
  child-view; duplicate email/provisioning 409; DB rejects superadmin).
- Full backend suite: 519 passed, 0 failed, 0 skipped (506 baseline + 13
  F5.2 tests + 13 F5.3 tests).
- No helper-only substitution: tests exercise real HTTP routes and cookies.

## Confirmed gaps
1. Admin route guards beyond owner-scoped deps: NOT A GAP — no Admin-only
   routes exist; Admin escalation is prevented and tested (N/A by design).
2. No HTTP deactivation/revocation endpoint (intentionally not created per task
   instructions; server-side enforcement via `deactivate_account`/is_active is
   in place and tested).
3. No background session-cleanup job; per-request cleanup + expiry is sufficient
   for enforcement (operational note).
4. F5.1 child-view route authorization: IMPLEMENTED + route-tested (no longer a gap).
5. F5.2 session revocation/inactive-account security: IMPLEMENTED + tested (no longer a gap).
6. Admin scope is undefined beyond owner-scoped access; no Admin provisioning
   or deactivation endpoint exists (design limitation, not a current bypass).

## Next implementation tasks (ordered)
1. Define Admin scope/product requirements; if Admin-only functionality is
   required, add explicit routes with `require_roles` and a provisioning path.
2. Consider an HTTP deactivation/revocation endpoint only if product requirements
   justify it; server-side enforcement is already implemented via
   `deactivate_account` / `is_active` + session deletion.
3. Final full backend suite (519 passed) and `git diff --check` are recorded;
   future changes must rerun them.

## Conclusion
F5.1 child-view route authorization, F5.2 session revocation/inactive-account
security, and F5.3 Admin RBAC audit (no Admin-only routes; escalation
prevention tested) are implemented, documented, and covered by HTTP/session-level
tests. Full F5 is NOT complete: Admin scope is undefined and there is no Admin
provisioning/deactivation endpoint or background cleanup job by design. No
commit/push performed.
