# F5 RBAC Implementation Plan (Read-Only)

## Current architecture
- Roles stored on `parents` table: `role IN ('parent','child-view','admin')` (backend/app/models/parent.py).
- Parent has `child_view_child_id` for child-view scope (backend/app/models/parent.py:38).
- Auth: session cookie + CSRF; `get_current_parent` returns (session, parent).
- Ownership: backend/app/services/ownership.py (`get_child_for_parent`, `get_device_for_parent`).
- Deps: backend/app/api/deps.py (`require_roles`, `require_child_access`, `require_device_access`).
- Child-view read-only enforced in auth.py (mutation routes return 403).
- No provisioning endpoint for child-view/admin accounts.

## Proposed architecture
- Reuse `parents` table as identity store with role discriminator.
- Add a provisioning flow: parent creates child-view account bound to one of their children via a new endpoint (parent-only, CSRF-protected).
- Authentication identical to parent (email/password session), but role determines scope.
- Session invalidation on revoke: delete sessions for the child-view user.
- Admin accounts created only via seed/migration/manual DB (no public registration).
- Public registration forces role='parent'.

## Schema changes
- None required for roles (already exist).
- Optional: add `revoked_at` to parents for child-view accounts (nullable, safe, additive). Prefer session deletion over new column to minimize migration risk.

## Session/authentication changes
- Provisioning endpoint creates Parent row role='child-view', child_view_child_id=<owned child>, hashed password, is_active=true.
- Revoke endpoint sets is_active=false and deletes sessions.
- Login already rejects inactive users (verify in auth service).
- Read-only enforced at mutation routes + require_roles on admin routes.

## Route authorization matrix (existing)
- Public: /auth/register, /auth/login, /health
- Parent-only: children CRUD, devices, policies, pairing, reports mutations
- Child-view: GET reports/audit for assigned child only; all mutations 403
- Admin-only: none currently exposed (admin treated as owner-scoped)
- Shared: GET reports/audit (ownership enforced)

## Test plan
- Provisioning: valid, cross-parent rejected, duplicate rejected.
- Auth: valid login, invalid password, inactive rejected.
- Session revoke: old session 401 after revoke.
- Child-view: read assigned child OK; read other child 403/404; mutations 403.
- Admin: admin-only routes 403 for parent/child-view; 200 for admin.
- Escalation: registration role ignored; client child_id ignored.
- Migration: upgrade/downgrade safe.

## Implementation order
1. Add provisioning + revoke endpoints (parent-only) with tests.
2. Add session invalidation on revoke.
3. Enforce read-only on all mutation routes (verify).
4. Add admin route guards where needed.
5. Add negative tests.
6. Update docs.

## Risks
- Session invalidation must not break parent sessions.
- Provisioning must not allow role escalation.
- Downgrade must preserve data (child_view_child_id nullable).

## Acceptance criteria
- All new tests pass; full backend suite passes.
- No regression in parent auth.
- git diff --check clean.

## Recommendation
Safe to proceed in small, independently tested steps starting with provisioning endpoint and its tests. Do not batch large changes.
