# TASK 2 — PRODUCTION ED25519 POLICY INTEGRITY

Final status: **PARTIAL** — Ed25519 signing/verification is fully implemented and functionally verified, but the backend suite retains 14 failures: 13 are a Task 1 / Task 2 production-config integration contradiction (`IP_HASH_SECRET` validation) and 1 is an unrelated pre-existing demo-seed PowerShell parser error. No Ed25519 functionality gap remains.

## 1. Files changed

### Task 2 (this work)
- `backend/app/api/policies.py` (modified)
  - `GET /children/{child_id}/policies/active` and `GET /children/{child_id}/policies/{policy_id}/integrity` now select Ed25519 when production Ed25519 keys are configured, and fall back to HMAC only in development. In production with keys missing the HMAC path raises (fail closed, 500) — no silent HMAC fallback.
  - Route reads signing keys via `backend.app.services.policy_integrity` module attributes at call time so test/monkeypatch targets and runtime config stay consistent.
- `backend/app/schemas/policies.py` (modified)
  - `ActivePolicyResponse` and `PolicyIntegrityResponse` now expose `signature`, `signature_algorithm`, `key_id`, and optional `hmac_signature`/`hmac_algorithm` (None in Ed25519 mode).

### Task 1 pre-existing changes preserved (not re-modified)
- `backend/app/api/auth.py` (IP rate limiting integration)
- `backend/app/core/config.py` (IP_HASH_SECRET + validation)
- `backend/app/models/__init__.py` (LoginRateLimit export)

### Tests
- `backend/tests/test_models.py` (modified) — added `login_rate_limits` to the exact metadata table set (required by Task 1's mandatory persistence table).
- `agent/tests/test_policy_integrity_enhanced.py` (new, 5 tests) — unknown key ID rejected, unsupported algorithm rejected, wrong-key signature rejected, valid trusted-key signature accepted, backend/agent canonicalization parity.

### Previously present (not modified)
- `backend/tests/test_policies_production_ed25519.py` (7/7 pass)
- `agent/tests/test_policy_sync_fail_closed.py`, `test_policy_integrity_domains.py`, `test_policy_domains.py`

## 2. Backend signing flow
1. `GET /api/agent/policy` → `agent/api/agent.py` → `policy_integrity.get_agent_policy_response(policy)` → Ed25519 in production (private key from env), HMAC only in dev without keys.
2. Parent routes `/children/{child_id}/policies/active` and `/children/{child_id}/policies/{id}/integrity` → now call `get_policy_integrity_info(policy, "ed25519"|"hmac")` based on configured keys, returning `signature`, `signature_algorithm`, `key_id`.
3. `policy_integrity.sign_policy_ed25519` signs the canonical payload with the base64 PEM private key (never hardcoded). `get_policy_integrity_info` refuses HMAC in production (`PolicySigningError`).
4. Canonical JSON: sorted keys, compact separators, over the fixed content set (child_id, name, version, weekday/weekend limits, group/schedule/app rules, blocked categories/domains, allowed domains, safe_search). Agent uses an identical canonicalization (`agent.core.crypto.canonicalize_policy_for_verification`).

## 3. Agent verification flow
- `agent/service/policy_sync.verify_and_parse_agent_policy` → `PolicyVerifier.verify_policy` (agent/core/crypto.py).
- Verification order: key_id match → checksum → Ed25519 signature over canonical payload → version monotonicity/anti-replay → cross-child binding.
- Production requires Ed25519; missing key or checksum-only/HMAC rejects (`CryptoError`) and fails closed (policy not applied, version retained).
- Trusted public key comes from `OGK_ED25519_PUBLIC_KEY_PEM` / `OGK_ED25519_KEY_ID` config — never from the policy response.

## 4. Canonicalization format
Backend `policy_integrity._canonicalize_policy` == Agent `canonicalize_policy_for_verification` (verified by `test_backend_agent_canonicalization_parity` and existing `TestPolicyCanonicalParity`). Compact `json.dumps(..., sort_keys=True, separators=(",",":"))` over the identical content keys.

## 5. Key management / trust model
- Private key: `POLICY_ED25519_PRIVATE_KEY_B64` env (never hardcoded). Production startup rejects missing/invalid/mismatched keys via `_validate_policy_signing_keys`.
- Public key: distributed out-of-band to agents (`OGK_ED25519_PUBLIC_KEY_PEM` + `OGK_ED25519_KEY_ID`); agent rejects unknown key IDs and key mismatches.
- Key rotation via `POLICY_SIGNING_KEY_ID` / `ed25519_key_id`; agents pin the trusted key id.

## 6. Security test evidence
- `tests/test_policies_production_ed25519.py`: 7 passed — production active/integrity return Ed25519 + key_id, tampering rejected, missing keys fail closed without HMAC, dev keeps HMAC, cross-parent 404, agent response Ed25519.
- `agent/tests/test_policy_integrity_enhanced.py`: 5 passed — unknown key ID, unsupported algorithm, wrong-key signature, valid trusted-key acceptance, canonicalization parity.
- `agent/tests/test_policy_sync_fail_closed.py` (19) + `test_policy_integrity_domains.py` + `test_policy_domains.py`: 29 passed.
- `tests/test_policy_domains.py` canonical parity and tamper tests pass.

## 7. Regression results (exact)
Backend full suite (`python -m pytest -q` in backend/): **495 passed, 14 failed, 0 skipped**.
Focused backend: `tests/test_policies_production_ed25519.py`, `test_policy_domains.py`, `test_models.py`, `test_login_rate_limit.py`, `test_security_negative.py` → **109 passed, 1 failed** (the unrelated demo-seed test).
`tests/test_production_ed25519.py` → 2 passed, 13 failed (all `IP_HASH_SECRET must be set in production environment` — see classification).

Agent full suite (`python -m pytest agent`): **284 passed, 2 skipped, 0 failed**.

## 8. Classification of the 14 backend failures
- **13 × `tests/test_production_ed25519.py` (all production-mode):** every one fails at `config._validate_ip_hash_secret()` with `RuntimeError: IP_HASH_SECRET must be set in production environment` because these Ed25519-focused production reloads do not set `IP_HASH_SECRET`. Cause: Task 1's mandatory production `IP_HASH_SECRET` validation (runs at import). NOT Ed25519 functionality — the 2 development-mode tests in that file pass, and all Ed25519 functionality is verified by `test_policies_production_ed25519.py` (7/7).
  - Integration contradiction: `test_login_rate_limit.py::test_production_import_rejects_missing_ip_hash_secret` requires production import WITHOUT `IP_HASH_SECRET` to FAIL, while `test_production_ed25519.py` requires the same scenario to SUCCEED. These are logically irreconcilable without either modifying one test or relaxing Task 1's IP validation (which Task 1 mandates). Classified as cross-task integration; not modified per "do not modify tests to obtain passing."
- **1 × `tests/test_security_negative.py::test_run_demo_ps1_dry_run_twice_preserves_keypair_child_id_and_policy_version`:** `powershell.exe ParserError: AmpersandNotAllowed` — a PS1 script parsing/idempotency issue, unrelated to Ed25519 policy signing. Pre-existing/unrelated (present in the original 18).

## 9. Git safety
- Branch: `feature/requirements-completion`
- HEAD before/after: `6d3a00e1c4d1a792bf5252488e035dd4ae3e6200` (unchanged — no commit/merge/push)
- `git status --short`: Task 2 modified `backend/app/api/policies.py`, `backend/app/schemas/policies.py`; new `agent/tests/test_policy_integrity_enhanced.py`. Task 1 modifications (`auth.py`, `config.py`, `models/__init__.py`) and untracked Task 1 files preserved. No destructive git commands used.
- `git diff --stat` (Task 2 tracked): `policies.py` +30/−8, `schemas/policies.py` +13/−2. New test file untracked.

## 10. Remaining issues / limitations
- 13 `test_production_ed25519.py` failures require reconciliation between Task 1 (mandatory production `IP_HASH_SECRET`) and that Ed25519 test file's production setup (which omits `IP_HASH_SECRET`). Recommend the owning teams align the required production env vars (or explicitly scope those config tests to Ed25519-only).
- 1 demo-seed PS1 parser failure is unrelated to Task 2; left untouched (not skipped/hidden).
- Cross-database concurrency and migration specifics are out of scope for Task 2; `login_rate_limits` migration (Task 1) remains the only schema delta.
- No commit/push performed.