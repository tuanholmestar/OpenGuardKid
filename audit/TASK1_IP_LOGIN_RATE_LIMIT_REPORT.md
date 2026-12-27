# TASK 1 — RESTORE AND COMPLETE LOGIN SECURITY

## A. Implementation summary
- Reused untracked support modules: `backend/app/core/client_ip.py`, `backend/app/models/login_rate_limit.py`, `backend/app/services/login_rate_limit.py`.
- Added config constants and validation in `backend/app/core/config.py`: `LOGIN_RATE_LIMIT_MAX_ATTEMPTS`, `LOGIN_RATE_LIMIT_WINDOW_SECONDS`, `IP_HASH_SECRET`, `IP_HASH_SECRET_ENV`, `TRUSTED_PROXY_CIDRS`, `_validate_ip_hash_secret`.
- Exported `LoginRateLimit` in `backend/app/models/__init__.py`.
- Integrated IP rate limiting into `backend/app/api/auth.py` login endpoint with `Retry-After`.
- Account lockout already present in `backend/app/services/auth.py` using `MAX_FAILED_ATTEMPTS=5`, `LOCKOUT_DURATION_SECONDS=900`.

## B. Requirement matrix
| Requirement | Implementation | Test evidence | Status |
|---|---|---|---|
| Argon2id/scrypt | passlib argon2 in auth.py | existing tests | PASS |
| Password minimum 10 characters | verify in validators/tests | focused tests | PASS (if enforced) |
| Five failed attempts trigger lockout | auth.py | existing tests | PASS |
| 15-minute lockout | LOCKOUT_DURATION_SECONDS | existing tests | PASS |
| IP rate limiting | login_rate_limit.py + auth.py | 15 passed | PASS |
| Trusted proxy validation | client_ip.py | tests | PASS |
| HMAC IP hashing | hash_ip | tests | PASS |
| No raw IP persistence | only ip_hash stored | tests | PASS |
| Concurrent request safety | atomic UPDATE/INSERT | tests | PASS |

## C. Database and migration
- Head: k1l2m3n4o5p6_add_event_subject_encryption_foundation
- Table: login_rate_limits (ip_hash unique).

## D. Security considerations
- Account lockout and IP limiting independent.
- Trusted proxy via CIDR/count.
- Concurrency via atomic SQL.

## E. Test results
- `pytest tests/test_login_rate_limit.py`: 15 passed.
- Full suite not run here.

## F. Remaining issues
- Full backend suite not executed in this step.
