# Database Schema Documentation

**Project:** OpenGuard Kids  
**Version:** MVP (Modular Monolith)  
**Database:** SQLite with WAL mode  
**ORM:** SQLAlchemy 2.1  
**Migrations:** Alembic

---

## Overview

This document describes the database schema for OpenGuard Kids backend. The schema implements 8 tables supporting parental control functionality for managing children's device usage, policies, and transparent telemetry.

**Design Principles:**
- UTC-only datetime storage with timezone awareness
- Immutable policy versioning (no overwrites)
- Privacy-first event schema (no URLs, no content)
- Cascade delete for owned entities, SET NULL for references
- Partial unique index for active policy enforcement

---

## Tables

### 1. `parents` — Parent/Guardian Accounts

| Column | Type | Nullable | Default | Constraints |
|--------|------|----------|---------|-------------|
| `id` | VARCHAR(64) | NO | — | PRIMARY KEY |
| `email` | VARCHAR(255) | NO | — | UNIQUE (`uq_parents_email`) |
| `password_hash` | VARCHAR(255) | NO | — | — |
| `full_name` | VARCHAR(120) | NO | — | — |
| `role` | VARCHAR(20) | NO | `'parent'` | CHECK `role IN ('parent','child-view','admin')` (`ck_parents_role_valid`) |
| `is_active` | BOOLEAN | NO | `true` | — |
| `consent_accepted_at` | DATETIME (UTC) | YES | — | — |
| `totp_secret_encrypted` | VARCHAR(255) | YES | — | — |
| `failed_login_attempts` | INTEGER | NO | `0` | CHECK `>= 0` (`ck_parents_failed_attempts_nonneg`) |
| `locked_until` | DATETIME (UTC) | YES | — | — |
| `created_at` | DATETIME (UTC) | NO | `utc_now()` | — |
| `updated_at` | DATETIME (UTC) | NO | `utc_now()` | `onupdate=utc_now()` |

**Role:** Root entity. Owns children, pairing codes, and audit logs.  
**Relationships:** 1→N children, 1→N pairing_codes, 1→N audit_logs, 1→N policies (created_by), 1→N access_requests (handled_by)

---

### 2. `children` — Child Profiles

| Column | Type | Nullable | Default | Constraints |
|--------|------|----------|---------|-------------|
| `id` | VARCHAR(64) | NO | — | PRIMARY KEY |
| `parent_id` | VARCHAR(64) | NO | — | FK → `parents.id` ON DELETE CASCADE |
| `name` | VARCHAR(100) | NO | — | — |
| `age` | INTEGER | YES | — | CHECK `age IS NULL OR (age >= 1 AND age <= 18)` (`ck_children_age_range`) |
| `bonus_today_min` | INTEGER | NO | `0` | CHECK `>= 0` (`ck_children_bonus_nonneg`) |
| `bonus_date` | DATE | YES | — | — |
| `created_at` | DATETIME (UTC) | NO | `utc_now()` | — |
| `updated_at` | DATETIME (UTC) | NO | `utc_now()` | `onupdate=utc_now()` |

**Role:** Core entity linking parent to devices, policies, events.  
**Indexes:** `ix_children_parent_id` on `parent_id`  
**Relationships:** N→1 parent, 1→N devices, 1→N policies, 1→N events, 1→N pairing_codes, 1→N access_requests

---

### 3. `devices` — Windows Devices Running Agent

| Column | Type | Nullable | Default | Constraints |
|--------|------|----------|---------|-------------|
| `id` | VARCHAR(64) | NO | — | PRIMARY KEY |
| `child_id` | VARCHAR(64) | NO | — | FK → `children.id` ON DELETE CASCADE |
| `name` | VARCHAR(100) | NO | — | — |
| `os_version` | VARCHAR(80) | YES | — | — |
| `agent_version` | VARCHAR(40) | YES | — | — |
| `ip_address` | VARCHAR(45) | YES | — | — |
| `device_token_hash` | VARCHAR(128) | NO | — | UNIQUE (`uq_devices_token_hash`) |
| `is_locked` | BOOLEAN | NO | `false` | — |
| `lock_message` | VARCHAR(255) | YES | — | — |
| `paused_until` | DATETIME (UTC) | YES | — | — |
| `last_seen_at` | DATETIME (UTC) | YES | — | — |
| `applied_policy_version` | INTEGER | NO | `0` | CHECK `>= 0` (`ck_devices_applied_ver_nonneg`) |
| `pending_data_wipe_at` | DATETIME (UTC) | YES | — | — |
| `created_at` | DATETIME (UTC) | NO | `utc_now()` | — |
| `updated_at` | DATETIME (UTC) | NO | `utc_now()` | `onupdate=utc_now()` |

**Role:** Managed device running Windows Agent. Bound to exactly one child.  
**Indexes:** `ix_devices_child_id` on `child_id`, `ix_devices_last_seen_at` on `last_seen_at`  
**Relationships:** N→1 child, 1→N events, 1→N access_requests

---

### 4. `policies` — Immutable Versioned Usage Policies

| Column | Type | Nullable | Default | Constraints |
|--------|------|----------|---------|-------------|
| `id` | VARCHAR(64) | NO | — | PRIMARY KEY |
| `child_id` | VARCHAR(64) | NO | — | FK → `children.id` ON DELETE CASCADE |
| `name` | VARCHAR(120) | NO | `'Default Policy'` | — |
| `version` | INTEGER | NO | `1` | CHECK `>= 1` (`ck_policies_version_pos`) |
| `is_active` | BOOLEAN | NO | `true` | — |
| `weekday_limit_min` | INTEGER | NO | `90` | CHECK `15–720` (`ck_policies_weekday_range`) |
| `weekend_limit_min` | INTEGER | NO | `150` | CHECK `15–720` (`ck_policies_weekend_range`) |
| `group_limits_json` | JSON | NO | `{}` | Validated via Pydantic |
| `schedule_matrix_json` | JSON | NO | `[]` | Validated 7×48 matrix of 0/1 |
| `app_rules_json` | JSON | NO | `[]` | Validated app rule array |
| `blocked_web_categories_json` | JSON | NO | `[]` | Validated category ID array |
| `safe_search_enabled` | BOOLEAN | NO | `true` | — |
| `created_by_parent_id` | VARCHAR(64) | YES | — | FK → `parents.id` ON DELETE SET NULL |
| `created_at` | DATETIME (UTC) | NO | `utc_now()` | — |

**Role:** Immutable policy snapshot. Each change creates new version.  
**Indexes:**
- `uq_policies_child_version` UNIQUE on (`child_id`, `version`)
- `uq_policies_active_per_child` UNIQUE on `child_id` WHERE `is_active = 1` (partial, SQLite)
- `ix_policies_child_active` on (`child_id`, `is_active`)

**Check Constraints:** Version, weekday/weekend limits ranges  
**JSON Validation:** All 4 JSON fields validated via `@validates` + Pydantic models  
**Relationships:** N→1 child, N→1 created_by_parent, 1→N events

---

### 5. `events` — Transparent Telemetry Events (7 Business Fields)

| Column | Type | Nullable | Default | Constraints |
|--------|------|----------|---------|-------------|
| `id` | INTEGER | NO | AUTOINCREMENT | PRIMARY KEY (internal surrogate) |
| `ts` | DATETIME (UTC) | NO | `utc_now()` | — |
| `device_id` | VARCHAR(64) | NO | — | FK → `devices.id` ON DELETE CASCADE |
| `child_id` | VARCHAR(64) | NO | — | FK → `children.id` ON DELETE CASCADE |
| `type` | VARCHAR(32) | NO | — | CHECK `IN (9 event types)` (`ck_events_type_valid`) |
| `subject` | VARCHAR(255) | NO | — | CHECK `NOT EMPTY`, validated no URLs (`ck_events_subject_nonempty`) |
| `duration_sec` | INTEGER | NO | `0` | CHECK `>= 0` (`ck_events_duration_nonneg`) |
| `policy_id` | VARCHAR(64) | NO | — | FK → `policies.id` ON DELETE RESTRICT |

**Role:** Append-only telemetry. Strict 7-field schema.  
**Indexes:** `ix_events_child_ts` (`child_id`, `ts`), `ix_events_device_ts` (`device_id`, `ts`), `ix_events_policy_id` (`policy_id`), `ix_events_type` (`type`)

**Event Types (9):** `app_start`, `app_stop`, `domain_query`, `blocked_app`, `blocked_domain`, `quota_warning`, `locked`, `unlock_request`, `override_granted`

**Privacy Rules:**
- `subject` = app name OR bare domain (e.g., `Chrome`, `google.com`)
- **NEVER** full URLs (no `://`, `/`, `?`, `#`)
- **NEVER** message content, emails, documents, keystrokes, screenshots
- Validator uses regex: `^(?:[a-zA-Z][a-zA-Z0-9+.-]*://|[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}(?:[/?#]))`

**Relationships:** N→1 device, N→1 child, N→1 policy (RESTRICT prevents policy deletion)

---

### 6. `audit_logs` — Immutable Bidirectional Audit Trail

| Column | Type | Nullable | Default | Constraints |
|--------|------|----------|---------|-------------|
| `id` | INTEGER | NO | AUTOINCREMENT | PRIMARY KEY |
| `parent_id` | VARCHAR(64) | YES | — | FK → `parents.id` ON DELETE SET NULL |
| `child_id` | VARCHAR(64) | YES | — | **Soft reference** (no FK) |
| `actor` | VARCHAR(120) | NO | — | CHECK `NOT EMPTY` (`ck_audit_logs_actor_nonempty`) |
| `action` | VARCHAR(64) | NO | — | CHECK `NOT EMPTY` (`ck_audit_logs_action_nonempty`) |
| `target_type` | VARCHAR(40) | YES | — | — |
| `target_id` | VARCHAR(64) | YES | — | — |
| `old_value` | TEXT | YES | — | — |
| `new_value` | TEXT | YES | — | — |
| `ip_address` | VARCHAR(45) | YES | — | — |
| `created_at` | DATETIME (UTC) | NO | `utc_now()` | — |

**Role:** Immutable audit trail for policy changes, commands, auth, deletions.  
**Indexes:** `ix_audit_logs_parent_created` (`parent_id`, `created_at`), `ix_audit_logs_child_id` (`child_id`), `ix_audit_logs_action` (`action`)

**Soft Reference:** `child_id` has NO foreign key. Preserved when child is deleted (deleteChild vs deleteChildData distinction).

**Relationships:** N→1 parent (SET NULL), no relationship to child

---

### 7. `pairing_codes` — One-Time Device Pairing Codes

| Column | Type | Nullable | Default | Constraints |
|--------|------|----------|---------|-------------|
| `id` | INTEGER | NO | AUTOINCREMENT | PRIMARY KEY |
| `parent_id` | VARCHAR(64) | NO | — | FK → `parents.id` ON DELETE CASCADE |
| `child_id` | VARCHAR(64) | NO | — | FK → `children.id` ON DELETE CASCADE |
| `code_hash` | VARCHAR(128) | NO | — | UNIQUE (`uq_pairing_codes_code_hash`) |
| `device_name` | VARCHAR(100) | NO | — | — |
| `failed_attempts` | INTEGER | NO | `0` | CHECK `>= 0` (`ck_pairing_codes_failed_nonneg`) |
| `max_attempts` | INTEGER | NO | `5` | CHECK `>= 1` (`ck_pairing_codes_max_pos`) |
| `expires_at` | DATETIME (UTC) | NO | — | — |
| `used_at` | DATETIME (UTC) | YES | — | — |
| `created_at` | DATETIME (UTC) | NO | `utc_now()` | — |

**Role:** HMAC-SHA256 hashed 8-char codes (`[A-Z0-9]{8}`). Single-use, 10-min expiry, max 5 attempts.  
**Indexes:** `ix_pairing_codes_expires_at` (`expires_at`), `ix_pairing_codes_parent_child` (`parent_id`, `child_id`)

**Relationships:** N→1 parent, N→1 child

---

### 8. `access_requests` — Child Override/Review Requests

| Column | Type | Nullable | Default | Constraints |
|--------|------|----------|---------|-------------|
| `id` | VARCHAR(64) | NO | — | PRIMARY KEY |
| `child_id` | VARCHAR(64) | NO | — | FK → `children.id` ON DELETE CASCADE |
| `device_id` | VARCHAR(64) | NO | — | FK → `devices.id` ON DELETE CASCADE |
| `request_type` | VARCHAR(32) | NO | — | CHECK `IN ('extra_time', 'false_positive')` |
| `requested_value` | VARCHAR(120) | NO | — | — |
| `reason` | VARCHAR(500) | NO | — | — |
| `status` | VARCHAR(20) | NO | `'pending'` | CHECK `IN ('pending', 'approved', 'rejected')` |
| `parent_reply` | VARCHAR(500) | YES | — | — |
| `handled_by` | VARCHAR(64) | YES | — | FK → `parents.id` ON DELETE SET NULL |
| `created_at` | DATETIME (UTC) | NO | `utc_now()` | — |
| `resolved_at` | DATETIME (UTC) | YES | — | — |

**Role:** Child-initiated requests for extra time or false-positive domain review.  
**Indexes:** `ix_access_requests_child_status` (`child_id`, `status`), `ix_access_requests_device_id` (`device_id`), `ix_access_requests_created_at` (`created_at`)

**Relationships:** N→1 child, N→1 device, N→1 handler (parent)

---

## Relationships Summary

```
parents (1) ──────< children (N)
  │                   │
  │                   ├─< devices (N)
  │                   │     ├─< events (N)
  │                   │     └─< access_requests (N)
  │                   │
  │                   ├─< policies (N) ──< events (N)
  │                   │     │
  │                   │     └─ (RESTRICT on policy→events)
  │                   │
  │                   ├─< pairing_codes (N)
  │                   └─< access_requests (N) [via child]
  │
  ├─< audit_logs (N) [SET NULL]
  ├─< pairing_codes (N) [CASCADE]
  ├─< policies (N) [created_by_parent_id, SET NULL]
  └─< access_requests (N) [handled_by, SET NULL]
```

---

## UTCDateTime Type

**Implementation:** `backend/app/models/types.py::UTCDateTime` (SQLAlchemy `TypeDecorator`)

**Behavior:**
- **Write:** Requires timezone-aware datetime. Rejects naive datetime with `ValueError`. Normalizes to UTC.
- **Read:** Returns timezone-aware UTC datetime. Restores UTC if stored as naive (SQLite compatibility).
- **Storage:** SQLite `DATETIME` with `timezone=True`

**Helper:** `utc_now()` returns `datetime.now(timezone.utc)`

**Rationale:** No silent naive→UTC assumption. Explicit timezone handling prevents drift.

---

## JSON Fields & Validation

All Policy JSON fields use `default=dict` / `default=list` factories (not mutable defaults).

| Field | Validator | Schema |
|-------|-----------|--------|
| `group_limits_json` | `validate_group_limits_json` | `{study_unlimited: bool, study_min: int, games_min: int, entertainment_min: int}` |
| `schedule_matrix_json` | `validate_schedule_matrix_json` | `list[list[int]]` 7×48, values 0/1 |
| `app_rules_json` | `validate_app_rules_json` | `list[{id, name, process_name, sha256, group, blocked}]` |
| `blocked_web_categories_json` | `validate_blocked_web_categories_json` | `list[str]` category IDs, no URLs |

**Validation:** Runs on ORM attribute set via `@validates`. Rejects invalid structure at application layer.

---

## Event Data Protection

**Hard Requirements (from design):**
1. **7 business fields only:** `ts, device_id, child_id, type, subject, duration_sec, policy_id`
2. **No content collection:** No messages, emails, documents, keystrokes, screenshots
3. **No full URLs:** `subject` validated to reject `://`, `/`, `?`, `#`
4. **Internal PK only:** `id` (integer) is internal surrogate, excluded from API

**Validator:** `Event.validate_subject_privacy` uses regex to allow app names and bare domains, reject URL-like strings.

---

## Key Design Decisions

| Decision | Rationale |
|----------|-----------|
| String PK (VARCHAR(64)) | UUIDv4 compatible, no sequence coordination |
| Policy versioning (immutable) | Audit trail, rollback capability, no overwrite |
| Partial unique index on `policies.is_active` | Enforce single active policy per child at DB level |
| `audit_logs.child_id` soft reference | Preserve history after `deleteChild` (vs `deleteChildData`) |
| `events.policy_id` RESTRICT | Prevent orphaned events referencing deleted policy |
| UTCDateTime rejects naive | Explicit timezone, no silent bugs |
| JSON default factories | Avoid mutable default sharing across instances |
| SQLite WAL + FK + busy_timeout | Concurrency, integrity, lock timeout |
| `PairingCode.code_hash` only | Never store raw 8-char code; HMAC-SHA256 with pepper |

---

## Migration History

| Revision | Description | Date |
|----------|-------------|------|
| `cc9bccfd30da` | Initial migration: create all tables | 2026-12-06 |

Run migrations:
```bash
cd backend
alembic upgrade head
alembic downgrade -1
```

---

## Verification Commands

```bash
# Run all model tests
pytest backend/tests/test_models.py -v

# Run health check tests
pytest backend/tests/test_health.py -v

# Verify schema via Alembic
alembic check  # (PostgreSQL only, not SQLite)

# Inspect database
sqlite3 backend/data/openguard_kids.db ".schema"
```