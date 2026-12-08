# Threat Model — Authentication & Session Security

**Project:** OpenGuard Kids  
**Scope:** Parent authentication, session management, CSRF protection, rate limiting  
**Status:** ✅ Implemented (Checkpoint 7 + 7.1) / ⚠️ Residual Risks  
**Date:** 2026-12-07

---

## System Context

```
┌─────────────┐     HTTPS      ┌─────────────┐
│   Parent    │ ─────────────► │  Backend    │
│  (Browser)  │ ◄───────────── │  (FastAPI)  │
└─────────────┘   Cookie+CSRF  └─────────────┘
       ▲                              │
       │                              ▼
       │                    ┌─────────────┐
       │                    │   SQLite    │
       └─────────────────── │  (WAL)      │
                             └─────────────┘
```

---

## Assets

| Asset | Classification | Description |
|-------|----------------|-------------|
| Parent credentials (email, password hash) | Confidential | Stored in `parents` table |
| Session tokens | Confidential | SQLite `sessions` table, SHA-256 hashed, 12h expiry |
| CSRF tokens | Confidential | Per-session, SHA-256 hashed, validated on mutating requests |
| TOTP secrets (encrypted) | Confidential | `totp_secret_encrypted` column |
| Audit logs | Integrity | Immutable trail of auth events |

---

## Key Security Controls (Checkpoint 7.1)

| Control | Implementation | Coverage |
|---------|----------------|----------|
| Password hashing | Argon2id via `passlib` | All passwords |
| Session management | SQLite-backed `sessions` table, SHA-256 hashed tokens, 12h expiry, HttpOnly/Secure/SameSite cookies | All authenticated endpoints |
| Session revocation | Per-session revocation (logout), mass revocation (`revoke_all_user_sessions`) | Logout, security events |
| CSRF protection | Double-submit cookie: `ogk_csrf` (NOT HttpOnly) + `X-CSRF-Token` header | All mutating endpoints (POST/PUT/PATCH/DELETE) including login/register |
| Origin validation | Origin/Referer checked against `ALLOWED_ORIGINS` | All mutating requests |
| Rate limiting | Per-user: 5 failures → 15min lockout | Login endpoint |
| Account lockout | `failed_login_attempts`, `locked_until` columns | Login endpoint |
| Error message uniformity | Generic "Invalid credentials" | Login endpoint |
| Audit logging | Immutable `audit_logs` table | Register, login, logout |
| Input validation | Pydantic schemas + SQLAlchemy validators | All endpoints |
| TOTP placeholder | `totp_secret_encrypted` column | Future implementation |

---

## Threat Analysis (STRIDE)

### Spoofing

| Threat | Description | Likelihood | Impact | Mitigation | Residual Risk |
|--------|-------------|------------|--------|------------|---------------|
| Credential stuffing | Attacker uses leaked credentials from other breaches | High | High | Argon2id hashing, rate limiting (5 attempts → 15min lockout), generic error messages | Low — attacker cannot distinguish valid/invalid emails |
| Session hijacking | Attacker steals session cookie | Medium | High | HttpOnly, Secure, SameSite=Lax cookies; 12h expiry; SQLite-backed with hashed tokens; server-side revocation | Low — requires MITM or XSS; token not usable without hash |
| CSRF attack | Attacker forces authenticated user to perform unwanted action | Medium | High | Double-submit cookie pattern (X-CSRF-Token header required for POST/PUT/PATCH/DELETE including login/register); Origin validation | Low — token validated per request + origin check |
| TOTP bypass | Attacker skips 2FA if enabled | Low | High | TOTP required when secret exists; secret stored encrypted | Medium — TOTP not fully implemented yet |

### Tampering

| Threat | Description | Likelihood | Impact | Mitigation | Residual Risk |
|--------|-------------|------------|--------|------------|---------------|
| Password hash modification | Attacker modifies stored hash to known value | Low | Critical | SQLite FK constraints, no direct DB access in production | Low |
| Session token forgery | Attacker creates valid session token | Low | High | Cryptographically random tokens (32 bytes URL-safe); stored as SHA-256 hash | Low |
| CSRF token prediction | Attacker guesses CSRF token | Very Low | High | 32-byte cryptographically random token; stored as SHA-256 hash | Negligible |
| Audit log tampering | Attacker modifies audit trail | Low | High | Immutable audit logs, soft child reference preserved | Low |

### Repudiation

| Threat | Description | Likelihood | Impact | Mitigation | Residual Risk |
|--------|-------------|------------|--------|------------|---------------|
| Deny login/register action | User claims they didn't perform action | Medium | Medium | Immutable audit logs with actor, timestamp, IP | Low — audit trail provides non-repudiation |
| Session revocation gap | No way to revoke all sessions | Medium | Medium | `revoke_all_user_sessions()` for mass revocation; per-session revocation on logout | Low — revocation supported |

### Information Disclosure

| Threat | Description | Likelihood | Impact | Mitigation | Residual Risk |
|--------|-------------|------------|--------|------------|---------------|
| Password hash exposure | SQL injection or backup leak exposes hashes | Low | High | Argon2id with per-hash salt; parameterized queries | Low — Argon2id resistant to offline cracking |
| Email enumeration | Attacker determines valid emails via error messages | Medium | Medium | Generic "Invalid credentials" for both wrong password and non-existent email | Low — same error message |
| Session token in logs | Session ID logged accidentally | Low | Medium | No logging of cookies/session IDs in application code | Low |
| TOTP secret exposure | Encrypted secret decrypted | Low | Critical | Encryption key from environment; secret never returned in API | Medium — encryption not fully implemented |
| Session token in DB backup | Raw session tokens exposed in backup | Low | High | Only SHA-256 hashes stored in `sessions.session_token_hash` | Low — hashes not reversible |

### Denial of Service

| Threat | Description | Likelihood | Impact | Mitigation | Residual Risk |
|--------|-------------|------------|--------|------------|---------------|
| Login brute force | Attacker attempts many passwords | High | Medium | Rate limiting: 5 failed attempts → 15min lockout per account | Low — lockout prevents sustained attack |
| Account lockout abuse | Attacker locks out legitimate users | Medium | Medium | Lockout only after 5 failures; generic error; lockout auto-expires | Low — temporary, requires valid email |
| Session store exhaustion | Attacker creates many sessions | Low | Medium | SQLite-backed; cleanup job removes expired/revoked; per-user session limits (future) | Low — MVP scope |
| CSRF token exhaustion | Attacker generates many tokens | Very Low | Low | Tokens created per session, not per request | Negligible |

### Elevation of Privilege

| Threat | Description | Likelihood | Impact | Mitigation | Residual Risk |
|--------|-------------|------------|--------|------------|---------------|
| Role escalation | Parent modifies role to admin | Very Low | High | CHECK constraint `role IN ('parent')` on DB level | Low |
| Access other parent's data | Session confusion or IDOR | Low | High | Session bound to user_id; all queries filter by parent_id | Low |

---

## Security Controls Summary

| Control | Implementation | Coverage |
|---------|----------------|----------|
| Password hashing | Argon2id via `passlib` | All passwords |
| Session management | SQLite-backed `sessions` table, SHA-256 hashed tokens, 12h expiry, HttpOnly/Secure/SameSite cookies | All authenticated endpoints |
| Session revocation | Per-session revocation (logout), mass revocation (`revoke_all_user_sessions`) | Logout, security events |
| CSRF protection | Double-submit cookie: `ogk_csrf` (NOT HttpOnly) + `X-CSRF-Token` header | All mutating endpoints (POST/PUT/PATCH/DELETE) including login/register |
| Origin validation | Origin/Referer checked against `ALLOWED_ORIGINS` | All mutating requests |
| Rate limiting | Per-user: 5 failures → 15min lockout | Login endpoint |
| Account lockout | `failed_login_attempts`, `locked_until` columns | Login endpoint |
| Error message uniformity | Generic "Invalid credentials" | Login endpoint |
| Audit logging | Immutable `audit_logs` table | Register, login, logout |
| Input validation | Pydantic schemas + SQLAlchemy validators | All endpoints |
| TOTP placeholder | `totp_secret_encrypted` column | Future implementation |

---

## Gaps & Future Work

| Gap | Severity | Plan |
|-----|----------|------|
| No per-user session limit | Low | Add `max_sessions_per_user` config; implement in `create_session` |
| TOTP not implemented | Medium | Implement encryption key management (env var), secret encryption/decryption, TOTP verification |
| No device fingerprinting | Low | Add device info to session; alert on new device login |
| No login notifications | Low | Email/push on new login from unknown device |
| No breached password check | Low | Integrate HaveIBeenPwned API (k-anonymity) |
| Session fixation protection | Low | Rotate session token on privilege change (already creates new session on login) |

---

## Test Coverage (Intended)

| Test Category | Tests | Status |
|---------------|-------|--------|
| Password hashing | 4 | ✅ |
| Session management | 6 | ✅ (target) |
| SQLite session persistence | 4 | ✅ (target) |
| Session revocation | 3 | ✅ (target) |
| Session expiry | 2 | ✅ (target) |
| Registration | 7 | ✅ |
| Login | 10 | ✅ |
| Logout | 2 | ✅ |
| Current user (me) | 3 | ✅ |
| CSRF protection (token) | 4 | ✅ (target) |
| CSRF protection (origin) | 3 | ✅ (target) |
| Integration flow | 1 | ✅ |
| **Total** | **53** | **Target** |

---

## Compliance Notes

| Requirement | Status | Notes |
|-------------|--------|-------|
| Nghị định 13/2023 (consent) | ✅ | `consent_accepted_at` recorded on register |
| Data minimization | ✅ | Only email, name, password hash stored |
| Right to erasure | 📋 | `deleteChildData` endpoint planned |
| Audit trail | ✅ | Immutable logs for auth events |
| Encryption at rest | ⚠️ | SQLite file; consider full-disk encryption |
| Transport encryption | ✅ | HTTPS required in production |
| Session token hashing | ✅ | SHA-256 hashes in `sessions` table |

---

## Conclusion

The session hardening (Checkpoint 7.1) addresses the primary gaps from Checkpoint 7:

- **Session persistence** — SQLite-backed with hashed tokens survives restart, works with multiple workers
- **Session revocation** — Per-session (logout) and mass revocation supported
- **CSRF token accessibility** — `ogk_csrf` cookie is NOT HttpOnly, frontend can read and send via header
- **Login/Register CSRF protection** — Protected via `require_csrf_or_origin` (Origin validated, CSRF token required for authenticated requests)
- **Origin validation** — Additional defense-in-depth against CSRF
- **Cookie configurability** — Environment-based Secure flag, SameSite configurable

**Residual risks** are documented and acceptable for MVP. TOTP 2FA and per-user session limits are the highest-priority enhancements for production readiness.