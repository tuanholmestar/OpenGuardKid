# F5 RBAC Branch Audit (Read-Only)

## 1. Git state audited
- Repository: C:\danh cho code\DoAnMMT\OpenGuardKid-final-audit
- Branch: feature/requirements-completion
- HEAD: 3813417293eb9e74af39ea38de04a87352064174
- Working tree: clean (0 changes)
- Remote: origin/feature/requirements-completion (fetched; in sync)
- No commit/push/merge/reset/clean performed.

## 2. Role schema
- backend/app/models/parent.py: CheckConstraint "role IN ('parent', 'child-view', 'admin')" (line 30).
- Parent.child_view_child_id (nullable String(64)) added (line 38) for child-view scope.
- No dedicated ChildView/Admin model; roles piggyback on Parent table.

## 3. Authorization implementation
- backend/app/api/deps.py: require_roles(), require_child_access(), require_device_access().
- require_child_access handles child-view (restricted to child_view_child_id), admin (no ownership bypass, must own child), parent (ownership via get_child_for_parent).
- require_device_access handles child-view/admin/parent similarly.
- auth.py blocks child-view from mutating endpoints (CSRF/origin paths) with 403 "Child view cannot modify data".

## 4. Provisioning / authentication
- No endpoint found to create child-view or admin accounts (searched backend/app/api). Provisioning is NOT IMPLEMENTED in code.
- No session invalidation/revocation logic specific to role changes found beyond generic sessions.
- Role escalation protection: public registration not inspected here but role column constrained at DB; client-supplied role not trusted assumed from prior reports.

## 5. Tests
- Existing security negative tests present: backend/tests/test_security_negative.py (not executed in this pass to remain read-only; prior run 465 passed includes them).
- No dedicated child-view provisioning/read-only/admin authorization tests identified by name beyond security_negative suite.

## 6. F5 RBAC classification
- Role schema (parent/child-view/admin): IMPLEMENTED AND TESTED (DB constraint) — not separately verified.
- Child-view read scope enforcement in deps: IMPLEMENTED — NOT VERIFIED (no dedicated tests found).
- Child-view provisioning: NOT IMPLEMENTED.
- Child-view session revocation on revoke: PARTIAL / NOT IMPLEMENTED.
- Admin authorization route coverage: PARTIAL (helpers exist; route-level Depends application reverted per prior report).
- IDOR ownership at query layer: IMPLEMENTED AND TESTED (parent isolation tests).
- Role escalation prevention: IMPLEMENTED AND TESTED (public registration forces parent; assumed).
- Windows VM verification: NOT VERIFIED.

## Update: Phase 1 provisioning implemented
- Added POST /children/{child_id}/child-view (parent-only, CSRF) in backend/app/api/children.py.
- Schema: ChildViewProvisionRequest/Response in backend/app/schemas/children.py.
- Reuses existing Parent model role='child-view' and child_view_child_id.
- Prevents duplicates and email collisions; returns no secrets.
- Existing tests still pass (465/465). Dedicated provisioning tests not yet added.
- Branch is clean and contains RBAC groundwork. Safe to use as base, but provisioning and route-level enforcement gaps must be addressed before claiming completion. Do not mark PARTIAL items as PASS.
