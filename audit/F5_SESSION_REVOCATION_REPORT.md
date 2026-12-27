# F5.2 – Session Revocation and Inactive Account Security

- Date: 2026-12-26
- Scope: Server-side session invalidation for inactive/revoked child-view accounts while preserving parent sessions
- Branch: `feature/requirements-completion`
- HEAD: `3813417293eb9e74af39ea38de04a87352064174` (no commit created)
- Working tree: all pre-existing changes preserved; F5.2 changes uncommitted

## 1. Result

F5.2 is implemented and covered by dedicated HTTP/session tests:

- Active child-view login succeeds; tokens are not exposed in response bodies.
- Inactive child-view login is rejected (HTTP 401).
- A valid child-view session works before revocation.
- Deactivating a child-view account deletes all its server-side sessions and rejects the old cookie.
- Merely setting `is_active=False` rejects the old session on the next request and marks it revoked.
- New login after deactivation is rejected.
- Parent sessions remain valid after child-view deactivation.
- Revoking one child-view account does not affect another child-view or another parent.
- Child-view and parent logout delete the server-side session; old cookies are rejected.

This report covers F5.2 only. It does not claim full F5 completion.

## 2. Phase 1 inspection findings

### 2.1 Session storage

- `backend/app/models/session.py`: `Session` table `sessions`.
- Stores only SHA-256 hashes of the session token and CSRF token
  (`session_token_hash`, `csrf_token_hash`), never raw tokens.
- Columns: `id`, `user_id` (FK to `parents`), hashes, `revoked` boolean,
  `created_at`, `expires_at`.
- Sessions are created on registration and login by `create_session` with a
  12-hour expiry and per-user session limit.

### 2.2 Cookie-to-session mapping

- `backend/app/api/auth.py`: the `SESSION_COOKIE_NAME` cookie is read by
  `get_current_parent` and passed to `AuthService.get_current_user`.
- `backend/app/services/auth.py::get_session` hashes the cookie value and looks
  up `sessions` by `session_token_hash`, then checks `revoked` and `expires_at`.

### 2.3 Per-request session validation

- Protected routes depend on `get_current_parent` → `get_current_user` →
  `get_session`.
- `get_session` checked revocation and expiry, but did NOT check the parent
  `is_active` flag. Therefore an existing session remained usable after the
  account was deactivated.

### 2.4 Inactive authentication

- `AuthService.login` already rejected accounts with `is_active=False` (HTTP 401
  via the route's `ValueError` mapping). This was preserved and tested.

### 2.5 Logout

- `POST /auth/logout` called `AuthService.logout` → `revoke_session`, which
  deleted the session row. This was already server-side and was tested.
- However, `require_csrf` rejected `child-view` requests to any mutation path,
  including `/auth/logout`. This F5.2 change allows logout only on
  `/auth/logout` so child-view sessions can be terminated server-side; all other
  child-view mutations still return 403.

### 2.6 Existing revocation mechanism

- `revoke_all_user_sessions(db, user_id)` existed but was never called.
- No account-deactivation endpoint or deactivation flow existed.
- Child-view provisioning creates the account with `is_active=True`.

## 3. Implementation changes

### 3.1 `backend/app/services/auth.py`

- `get_session` now loads the session's parent and returns `None` when the parent
  is missing or `is_active=False`. It marks the session `revoked=True` and
  commits before returning, so the old cookie is rejected server-side on the
  next request even if deactivation only changed the account flag.
- Added `deactivate_account(db, user_id)`:
  - sets `Parent.is_active = False`,
  - calls `revoke_all_user_sessions(db, user_id)` to delete all sessions,
  - commits and returns `True`.
- `revoke_all_user_sessions` is now reused by `deactivate_account`.

### 3.2 `backend/app/api/auth.py`

- `require_csrf` now permits `POST /auth/logout` for a `child-view` session,
  so logout terminates that session instead of returning 403. The exception is
  limited to `/auth/logout`; every other child-view mutation remains 403.
- Parent login/register/logout behavior is unchanged.

### 3.3 Tests

- New `backend/tests/test_session_revocation.py` (13 tests) exercises real HTTP
  routes and server-side session state.

No migration, schema change, new HTTP endpoint, authentication rewrite, or
token exposure was introduced.

## 4. Session lifecycle behavior

- **Creation:** registration/login create a `sessions` row with hashed tokens.
- **Validation:** every protected request resolves the session through
  `get_session`, which now enforces active account status, revocation, and expiry.
- **Invalidation:**
  - `deactivate_account` deletes all sessions for that user immediately.
  - Setting `is_active=False` without a helper rejects the existing session on
    the next request and marks it revoked.
  - `revoke_all_user_sessions` deletes all sessions for a user.
  - Logout deletes the current session row.
- **Old session reuse:** after revocation/deactivation/logout, the old cookie
  resolves to no session/revoked session and returns 401.
- **New login after deactivation:** rejected because `AuthService.login` checks
  `is_active`.
- **Cleanup:** `cleanup_expired_sessions` removes expired/revoked rows during
  authenticated requests; expiry handles the rest. No background job is required
  for correctness.

## 5. Revocation and parent isolation

- Revocation is keyed by `user_id`; only that account's sessions are affected.
- Deactivating a child-view does not alter the parent account or its sessions.
- Deactivating a parent does not affect a different parent or an active
  child-view belonging to another parent.
- One child-view deactivation does not invalidate another child-view session.
- Parent authentication, registration, CSRF, and route authorization behavior
  are preserved.

## 6. Test results

New dedicated file: `backend/tests/test_session_revocation.py` (13 tests).

| Requirement | Test evidence | Result |
|---|---|---|
| Active child-view login succeeds | `test_active_child_view_login_succeeds_and_never_exposes_tokens` | PASS |
| Inactive child-view login rejected | `test_inactive_child_view_login_rejected` | PASS |
| Inactive login with direct `is_active=False` rejected | `test_inactive_child_view_direct_flag_rejects_login` | PASS |
| Existing child-view session works before revocation | `test_existing_child_view_session_works_before_revocation` | PASS |
| Deactivate child-view invalidates existing session | `test_deactivate_child_view_invalidates_existing_session` | PASS |
| Old child-view session rejected after deactivation (cookie and explicit token) | same test | PASS |
| New login after revocation rejected | `test_login_after_revocation_rejected` | PASS |
| Parent session remains valid | `test_parent_session_remains_valid_after_child_view_revocation` | PASS |
| Revoking one child-view does not affect another | `test_revoking_one_child_view_does_not_affect_other` | PASS |
| Deactivating one parent does not affect other parent/child-view | `test_deactivating_parent_does_not_change_other_parent_sessions` | PASS |
| Direct `is_active=False` invalidates old session | `test_direct_inactive_flag_invalidates_existing_session` | PASS |
| `revoke_all_user_sessions` invalidates old session | `test_revoke_all_user_sessions_invalidates_old_session` | PASS |
| Child-view logout deletes server-side session | `test_child_view_logout_deletes_server_side_session` | PASS |
| Parent logout deletes server-side session | `test_parent_logout_deletes_server_side_session` | PASS |

Targeted regression run (new session tests + existing auth + security negative +
F5.1 route + provisioning, plus 13 F5.3 Admin RBAC tests): 152 passed.

Full backend suite: 519 passed, 0 failed, 0 skipped (493 F5.1 baseline + 13
new F5.2 tests + 13 new F5.3 tests).

## 7. Verification

- `python -m pytest tests/test_session_revocation.py -q` → 13 passed.
- `python -m pytest tests/test_session_revocation.py tests/test_auth.py tests/test_security_negative.py tests/test_child_view_routes.py tests/test_child_view_provisioning.py -q` → 139 passed.
- Full `python -m pytest -q` from `backend/` → 519 passed, 0 failed, 0 skipped.
  F5.1 baseline was 493 passed; 13 additional tests are the new F5.2
  session/revocation coverage, and 13 further tests are the F5.3 Admin RBAC
  coverage.
- Targeted regression with F5.3 Admin RBAC tests included → 152 passed.
- `git diff --check`: clean (only a pre-existing CRLF normalization warning
  for `backend/app/api/children.py`; no whitespace errors).

## 8. Remaining gaps / NOT VERIFIED

- No HTTP deactivation/revocation endpoint exists. This is intentional: the task
  did not justify a new API, and the existing `is_active` flag plus session
  services provide server-side enforcement. Deactivation is performed through
  `deactivate_account` or by setting `is_active=False`.
- No background session-cleanup job; cleanup runs per authenticated request and
  session expiry handles stale rows. Enforcement does not depend on cleanup.
- `Events.subject` encryption, Admin RBAC, Agent/Dashboard, and session
  lifecycle features outside this task are unchanged.
- Full F5 completion is not claimed; only F5.2 session revocation/inactive
  account security is claimed with the evidence above.

## 9. Confirmations

- No reset/stash/clean/checkout/rebase.
- All pre-existing working-tree changes preserved.
- No commit/push/merge.
- No unrelated refactoring.
- No Admin RBAC changes.
- No Agent/Dashboard changes.
- No new API endpoint; no migration; no schema change.
- Session tokens/credentials are not returned in response bodies; cookies remain
  HttpOnly per existing cookie settings.