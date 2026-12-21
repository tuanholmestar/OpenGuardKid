# Privacy — OpenGuard Kids Dashboard (TV3 part)

**Project:** OpenGuard Kids  
**Owner:** TV3 (Dashboard + QA)  
**Scope:** Dashboard (`/dashboard`) data handling, display, and privacy controls  
**Status:** Draft (independent development phase 18–20/12)  
**Date:** 2026-12-20  

---

## 1. Purpose

OpenGuard Kids helps parents manage how long and in what way their children use a Windows computer. The dashboard is the parent-facing web application. This document describes what personal data the dashboard touches, how it is minimized, and what controls parents and children have.

This is the **TV3 part** of the project privacy documentation. It complements `docs/THREATMODEL.md` (auth/session threats) and `docs/API_CONTRACT.md` (backend event schema). It does **not** cover the Windows Agent (`/agent`) or the backend (`/backend`) — those are documented by TV1 and TV2 respectively.

---

## 2. Data minimization (NT2 principle)

Per the project's NT2 principle ("Tối thiểu dữ liệu cá nhân"), the dashboard collects and displays only the minimum data needed for parental supervision:

| Data item | Collected? | Stored by dashboard? | Notes |
|-----------|------------|----------------------|-------|
| Parent name, email | Yes (register) | Session only | Password never stored by dashboard; hashed by backend |
| Child name, age | Yes | Mock state / backend | Displayed in child list and policy banner |
| Device name, last seen | Yes | Mock state / backend | Used for device status |
| App name (e.g. `Scratch.exe`) | Yes | Events only | Process name only — no window title, no content |
| Second-level domain (e.g. `vio.edu.vn`) | Yes | Events only | Domain only — **no full URL**, no query string |
| Duration (seconds) | Yes | Events only | Session length for an app/domain visit |
| Timestamp (UTC) | Yes | Events only | When the event occurred |
| Block/allow decisions | Yes | Policy + events | Which rule caused a block |
| Quota used vs limit | Yes | Dashboard state | Minutes used today vs daily/weekend limit |
| Full URL | **No** | — | Never collected or stored |
| Keystrokes | **No** | — | Never collected |
| Screenshots | **No** | — | Never collected |
| Message/email/document content | **No** | — | Never collected |
| Message/email/document titles | **No** | — | Never collected |

The `subject` field in events holds only an app name or a second-level domain, consistent with `docs/API_CONTRACT.md` section 4.1.

---

## 3. Consent (Nghị định 13/2023)

- Registration requires explicit consent (`consent_accepted`) before an account is created.
- `consent_accepted_at` is recorded at registration (backend).
- The child view explains to the child, in age-appropriate language, that usage is being tracked and why (NT1: "Trẻ biết mình đang được hỗ trợ").
- The child always has a voice (NT3): the child view includes a button to request extra time or report a wrong block (`unlock_request`), and every request receives a parent response.

---

## 4. Transparency (NT4 principle)

Every blocking action in the dashboard must be explainable (NT4: "Mọi hành động phải giải thích được"):

- When an app or domain is blocked, the screen states the reason and who set the rule (parent).
- The `ActivePolicyBanner` shows the active policy, allowed time slots, blocked apps/categories, custom blocked/allowed domains, and the policy HMAC preview (`...chưa ký` if unsigned).
- Audit history lists who did what, when, and from which IP (immutable; no DELETE/PATCH endpoints).

---

## 5. Protected domains (NT6)

The following domains are protected and **cannot be blocked** by a parent through the dashboard:

- `.edu.vn` (Vietnamese education domains)
- `tongdai111.vn` (emergency hotline)

Attempting to block a protected domain returns `403` (mock and contract). This ensures children can always reach educational resources and emergency services.

---

## 6. Session & authentication privacy

- Session cookie: `ogk_session` (HttpOnly, Secure, SameSite=Lax, 12h expiry).
- CSRF: `ogk_csrf` cookie (NOT HttpOnly, readable by frontend) + `X-CSRF-Token` header on all mutating requests (POST/PUT/PATCH/DELETE), including login/register.
- Origin validation: `Origin`/`Referer` checked against `ALLOWED_ORIGINS`.
- Failed login rate limit: 5 failures → 15-minute account lock (F5). Generic error message ("Invalid credentials") prevents email enumeration.
- The dashboard never logs cookies, session IDs, or passwords.

---

## 7. Events & reports privacy

Reports display aggregated, de-identified usage:

- Daily/weekly charts of usage duration (minutes).
- Top 10 apps and top 10 domains by duration.
- Blocked count (blocked_app / blocked_domain events).
- Child requests (extra-time / unlock requests) with parent response status.

No full URLs, no content, no message/email/document titles appear in any report or chart.

---

## 8. Retention & right to erasure

- Events are retained for 90 days, then automatically deleted (retention job on the backend).
- The dashboard provides a "Delete child data" action that removes a child and their associated devices, events, policies, pairing codes, and access requests.
- Audit logs are immutable; a soft reference to the child is preserved on deletion so the audit trail remains meaningful.
- Deletion can be requested on both the server and the agent (offline reconciliation on next sync).

---

## 9. Roles & access control

- Role `parent`: full dashboard access (own children/devices only).
- Child view: read-only usage + request submission; no policy changes.
- Ownership checks: every parent → child → device access is validated server-side; foreign resources return 404 (no enumeration).
- A parent cannot access another parent's children or devices.

---

## 10. What the dashboard does NOT do

- No hidden tracking or background data collection beyond usage telemetry the parent has consented to.
- No rootkit, no hidden process/service, no stealth monitoring.
- No expansion of privilege or disabling of OS protections.
- No collection of data outside the stated purpose (parental supervision of computer usage).

---

## 11. Related documents

| Document | Covers |
|----------|--------|
| `docs/API_CONTRACT.md` | Event schema (7 fields), valid event types, auth format, error format |
| `docs/THREATMODEL.md` | Authentication & session threats, mitigations, residual risks |
| `docs/ARCHITECTURE.md` | System architecture, data flows, security controls |
| `README_DASHBOARD.md` | Dashboard setup, mock vs real API, test checklist |
| `README_BACKEND.md` | Backend setup, auth, security notes |

---

## 12. Questions / contract gaps

TV3 has raised the following to TV2 (contract owner) — no dashboard changes made:

- `custom_domains` is not a field on `Policy` in `API_CONTRACT.md` v0.6; the mock supports it but real mode throws 501.
- Child access-request real-mode endpoints return 501; mock implements them.

These are proposals for TV2; TV3 continues to use the current contract in mock mode.
