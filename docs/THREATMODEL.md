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

---
---
# Threat Model — Child Safety & Anti-Stalkerware

**Project:** OpenGuard Kids  
**Scope:** Child protection against abuse via the system, prevention of stalkerware misuse by parents/guardians  
**Status:** ✅ Implemented (Phase 1 F1–F5) / ⚠️ Residual Risks  
**Date:** 2026-12-26

## System Context

```
┌─────────────┐     HTTPS/WSS     ┌─────────────┐
│   Parent    │ ─────────────────►│  Backend    │
│  (Browser)  │ ◄──────────────── │  (FastAPI)  │
└─────────────┘   Cookie+CSRF     └──────┬──────┘
        ▲                                │
        │             HTTPS/WSS           ▼
        │                    ┌─────────────┐
        │                    │   Agent     │
        │                    │(Windows)    │
        └───────────────────►│ DNS Proxy   │
                             │ + Enforcement│
                             └──────┬──────┘
                                    │
                             ┌──────▼──────┐
                             │   Child     │
                             │  (Device)   │
                             └─────────────┘
```

---

## Assets (Child-Safety Scope)

| Asset | Classification | Description |
|-------|----------------|-------------|
| Child's location / device state | Highly Sensitive | Real-time device lock, pause, screen-time data |
| Child's web browsing history | Highly Sensitive | DNS query logs, blocked domain records |
| Child's app usage data | Sensitive | App start/stop events, quota usage |
| Parent's command authority | Confidential | Ability to lock/unlock/pause child's device |
| Device pairing token | Confidential | Links device to child/parent; must not be exfiltratable |
| Policy integrity | High | Signed policy must not be forged by child or third party |
| Child's privacy boundary | High | Data collected only for safety, not for commercial profiling |

---

## Key Security Controls (Phase 1 F1–F5)

| Control | Implementation | Coverage |
|---------|----------------|----------|
| Monotonic clock | `agent/core/clock.py` anchors to server time; detects rollback/forward tampering | Usage-quota measurement (F1.5) |
| Classification dataset | `agent/data/classification_domains.json` 200+ items, 6 groups, NT2-compliant, no adult content | DNS category filtering (F2) |
| DNS proxy policy filter | `DNSPolicyFilter` with NT6 allowlist override, classification dataset indexing | Web filtering (F2) |
| WebSocket urgent command | `backend/app/api/ws_agent.py` + `agent/service/ws_agent_client.py`; ACK ≤ 5s SLA | Real-time commands (F4) |
| Command ownership | Device token auth; parent must own device through child | Command authorization |
| Offline event sync | `EventStore` queues pending events; `mark_events_synced` on reconnect | Data integrity (F5) |
| Data retention | `run_retention` purges events older than retention window | Data minimization (F5) |
| Policy integrity | SHA-256 checksum + Ed25519 signature verification | Policy tampering prevention |
| NT6 mandatory allowlist | `NT6_MANDATORY_ALLOWLIST` overrides category blocks for edu domains | False-positive prevention |

---

## Threat Analysis (STRIDE) — Child Safety & Anti-Stalkerware

### Spoofing

| Threat | Description | Likelihood | Impact | Mitigation | Residual Risk |
|--------|-------------|------------|--------|------------|---------------|
| Child impersonates parent | Child forges a command or policy to unlock device | Medium | Critical | Policy Ed25519 signature verification; device token auth; parent-only command issuance | Low — child cannot sign policies |
| Third-party impersonates agent | Malware impersonates the Agent to backend | Low | Critical | Device token Bearer auth; token hash stored, never plaintext; TLS required | Low — token exfiltration required |
| Parent impersonates another parent | Abusive parent accesses another family's child | Low | Critical | Ownership checks: parent→child→device; 404 for cross-parent access | Low — enforced server-side |

### Tampering

| Threat | Description | Likelihood | Impact | Mitigation | Residual Risk |
|--------|-------------|------------|--------|------------|---------------|
| Clock rollback to extend quota | Child sets system clock back to gain more screen time | High | High | Monotonic clock (`time.monotonic()`); server-time anchor from heartbeat; anomaly detection logs `system_clock_anomaly` | Low — tampering detected and logged |
| DNS bypass to unblock sites | Child configures system DNS to bypass local proxy | Medium | High | DNS proxy binds 127.0.0.1; NT6 allowlist; process controller can block DNS-changing apps | Medium — requires admin rights; detectable |
| Policy file tampering | Child modifies local policy JSON to remove restrictions | Low | Critical | Policy checksum + signature verification; fail-closed in production without valid key | Low — unsigned policies rejected |
| Command replay | Child replays a captured "unlock" command | Low | High | Command IDs are single-use; `command_ack` marks status; replayed commands return 404/422 | Low — idempotent command handling |

### Repudiation

| Threat | Description | Likelihood | Impact | Mitigation | Residual Risk |
|--------|-------------|------------|--------|------------|---------------|
| Parent denies issuing lock command | Parent claims they didn't lock the child's device | Medium | Medium | Immutable audit log: `DEVICE_COMMAND` action with actor, timestamp, before/after state | Low — audit trail provides non-repudiation |
| Child denies blocked access | Child claims they weren't blocked | Low | Low | DNS block events logged with domain, reason, timestamp; app block events logged | Low — event log evidence |

### Information Disclosure

| Threat | Description | Likelihood | Impact | Mitigation | Residual Risk |
|--------|-------------|------------|--------|------------|---------------|
| Child's browsing history leaked | DNS query logs exposed to unauthorized party | Medium | High | Events scoped to authenticated device; parent must own device; audit log sanitization | Low — ownership enforced |
| Device token exfiltration | Malware steals device token from agent storage | Low | Critical | Token stored in DPAPI-encrypted credential storage; only hash sent to backend | Medium — local storage protection depends on OS |
| Stalkerware misuse — excessive monitoring | Abusive parent uses real-time commands to constantly monitor/control child | Medium | Critical | Urgent commands are audited; command history visible; rate limits on command issuance (future) | High — policy-level, requires human oversight |
| Location tracking abuse | Lock/pause commands reveal child's device activity patterns | Medium | High | Commands limited to lock/unlock/bonus/pause; no GPS or location data collected | Low — no location data in system |

### Denial of Service

| Threat | Description | Likelihood | Impact | Mitigation | Residual Risk |
|--------|-------------|------------|--------|------------|---------------|
| Parent locks child out indefinitely | Abusive parent issues lock command with no unlock plan | Medium | Critical | Lock command requires message; audit log tracks all lock/unlock; offline heartbeat still applies pending commands | High — requires policy/legal intervention, not technical |
| Child floods event upload | Child generates excessive events to exhaust storage | Low | Medium | Event batch max 1000; idempotency keys prevent duplicates; retention purges old events | Low — rate limits + retention |
| WebSocket connection exhaustion | Attacker opens many WebSocket connections | Low | Medium | One WebSocket per device token; connection manager tracks active connections | Low — device-scoped |

### Elevation of Privilege

| Threat | Description | Likelihood | Impact | Mitigation | Residual Risk |
|--------|-------------|------------|--------|------------|---------------|
| Child gains admin rights on device | Child disables or uninstalls the Agent | Medium | Critical | Process controller enforces blocking; Windows service install; tray UI not easily bypassed | High — OS-level protection needed; agent is not tamper-proof against admin child |
| Parent escalates to another parent's child | IDOR on device/command endpoints | Low | Critical | Ownership validation on every endpoint; 404 (not 403) prevents enumeration | Low — server-side enforcement |

---

## Anti-Stalkerware Specific Controls

Stalkerware is legitimate monitoring software repurposed for abusive surveillance. OpenGuard Kids is designed as a **child safety tool with built-in anti-stalkerware guardrails**:

1. **No covert surveillance**: The Agent is visible (tray icon, notifications). No silent background recording, keylogging, or screenshot capture.
2. **Auditability**: Every command (lock, unlock, bonus, pause) is logged with actor, timestamp, and before/after state. Parents can review their own command history.
3. **Data minimization**: Only DNS domains, app names, and timestamps are collected — no content, no messages, no location, no keystrokes.
4. **Ownership boundaries**: A parent can only manage their own linked children/devices. Cross-parent access returns 404.
5. **Command transparency**: The child's device receives notifications when locked/paused (tray notifications). Commands are not silent.
6. **Retention limits**: Event data is automatically purged after the retention window (default 90 days; operator-overridable via ``POST /reports/retention/run``).

---

## Test Coverage (Intended)

| Test Category | Tests | Status |
|---------------|-------|--------|
| Enrollment → policy | 1 | ✅ |
| Event → report | 2 | ✅ |
| Command → ACK (WebSocket ≤ 5s) | 3 | ✅ |
| Command → ACK (HTTP polling fallback) | 1 | ✅ |
| Offline → sync | 1 | ✅ |
| Ownership / cross-parent denial | 1 | ✅ |
| Device delete | 1 | ✅ |
| Retention run | 1 | ✅ |
| **Total** | **11** | **✅** |

---

## Compliance Notes (Child Safety)

| Requirement | Status | Notes |
|-------------|--------|-------|
| Nghị định 13/2023 (consent) | ✅ | `consent_accepted_at` recorded on parent register |
| Data minimization | ✅ | Domains, app names, timestamps only — no content/location |
| Right to erasure | ✅ | `DELETE /devices/{id}` removes device; retention purges old events |
| Audit trail | ✅ | Immutable logs for all commands and auth events |
| No covert surveillance | ✅ | Agent visible; notifications on lock/pause; no keylogging/screen capture |

---

## Conclusion

Phase 1 implements child-safety controls spanning monotonic clock integrity (anti-quota-bypass), NT2-compliant classification (no adult content, 6 categories), NT6 allowlist override (false-positive prevention), WebSocket urgent commands (≤5s ACK), offline event sync, data retention, and strict ownership boundaries. Anti-stalkerware guardrails ensure the tool cannot be used for covert surveillance: no location tracking, no content inspection, visible agent, full audit trail, and ownership-enforced access.

**Residual risks** center on OS-level tampering (child with admin rights can disable the agent) and stalkerware policy misuse (abusive parent issuing excessive lock commands) — these require non-technical (policy, legal, educational) measures alongside the technical controls above.

---

## OWASP ASVS v4.0 Verification Checklist (OpenGuard Kids)

| ASVS ID | Control Requirement | OpenGuard Kids Implementation | Status |
|---|---|---|---|
| **V2.1.1 / V2.4.1** | Password length ≥ 10 chars & Argon2id hashing | `backend/app/services/auth.py` (Argon2id via `passlib`, min 10 chars) | **PASS** |
| **V2.2.1** | Anti-automation / brute-force lockout & IP rate limit | 5 failed logins → 15 min lockout + HMAC-hashed IP rate limiter (`login_rate_limits`) | **PASS** |
| **V2.7.1 / V2.8.1** | Optional 2FA (TOTP) with encrypted secret & recovery codes | `parents.totp_secret_encrypted` (AES-256-GCM) + hashed single-use recovery codes | **PASS** |
| **V3.2.1 / V3.3.1** | Cryptographically random server-side sessions & logout revocation | 32-byte URL-safe tokens stored SHA-256 hashed in `sessions` (12h TTL), revoked on logout/password reset | **PASS** |
| **V3.4.1–V3.4.3** | Secure cookie flags (`HttpOnly`, `Secure`, `SameSite=Lax`) | `ogk_session` cookie flags enforced in `backend/app/api/auth.py` | **PASS** |
| **V4.1.3 / V4.2.1** | Object-level ownership checks (anti-IDOR) & RBAC (`parent`, `child-view`, `admin`) | `require_child_access`, `require_device_access`, `require_roles` in `backend/app/api/deps.py` | **PASS** |
| **V4.2.2** | CSRF protection on all state-changing endpoints | Double-submit cookie (`ogk_csrf` + `X-CSRF-Token`) + `Origin`/`Referer` allowlist (`require_csrf`) | **PASS** |
| **V5.1.3 / V5.3.4** | Strict input validation & SQL injection prevention | Pydantic `extra="forbid"` schemas + SQLAlchemy ORM parameterized queries + CSV formula sanitization | **PASS** |
| **V6.2.1 / V6.4.1** | Authenticated encryption at rest & key management (no hardcoded secrets) | AES-256-GCM (`OGK_AES_GCM_KEY`) for PII & events; DPAPI for Windows Agent tokens | **PASS** |
| **V6.2.5 / V9.2.1** | Asymmetric policy integrity & TLS 1.2+ certificate pinning | Ed25519 signing (`policy_integrity.py`) + fail-closed `PolicyVerifier` + `verify_tls_pinning()` | **PASS** |
| **V7.1.1 / V7.2.2** | No sensitive tokens/passwords in logs; immutable audit trail | Structured logging masks tokens; `audit_logs` records actor, action, encrypted old/new values | **PASS** |
| **V8.3.4** | Data minimization & right to erasure (90-day retention) | NT2 bare-domain/process-only schema + `RetentionScheduler` (90d) + `DELETE /reports/children/{id}/data` + `wipe_cache` | **PASS** |
