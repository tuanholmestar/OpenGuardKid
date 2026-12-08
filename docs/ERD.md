# Entity Relationship Diagram (ERD)

**Project:** OpenGuard Kids  
**Database:** SQLite  
**Generated from:** SQLAlchemy Models + Alembic Migration `cc9bccfd30da`

---

## Mermaid ERD

```mermaid
erDiagram
    parents ||--o{ children : "1:N (CASCADE)"
    parents ||--o{ pairing_codes : "1:N (CASCADE)"
    parents ||--o{ audit_logs : "1:N (SET NULL)"
    parents ||--o{ policies : "1:N created_by (SET NULL)"
    parents ||--o{ access_requests : "1:N handled_by (SET NULL)"

    children ||--o{ devices : "1:N (CASCADE)"
    children ||--o{ policies : "1:N (CASCADE)"
    children ||--o{ events : "1:N (CASCADE)"
    children ||--o{ pairing_codes : "1:N (CASCADE)"
    children ||--o{ access_requests : "1:N (CASCADE)"

    devices ||--o{ events : "1:N (CASCADE)"
    devices ||--o{ access_requests : "1:N (CASCADE)"

    policies ||--o{ events : "1:N (RESTRICT)"

    %% Tables with attributes

    parents {
        varchar_64 id PK
        varchar_255 email UK "NOT NULL"
        varchar_255 password_hash "NOT NULL"
        varchar_120 full_name "NOT NULL"
        varchar_20 role "DEFAULT 'parent'"
        boolean is_active "DEFAULT true"
        datetime_utc consent_accepted_at
        varchar_255 totp_secret_encrypted
        integer failed_login_attempts "DEFAULT 0"
        datetime_utc locked_until
        datetime_utc created_at "DEFAULT utc_now()"
        datetime_utc updated_at "DEFAULT utc_now() ON UPDATE"
    }

    children {
        varchar_64 id PK
        varchar_64 parent_id FK "NOT NULL, CASCADE"
        varchar_100 name "NOT NULL"
        integer age "CHECK 1-18"
        integer bonus_today_min "DEFAULT 0"
        date bonus_date
        datetime_utc created_at "DEFAULT utc_now()"
        datetime_utc updated_at "DEFAULT utc_now() ON UPDATE"
    }

    devices {
        varchar_64 id PK
        varchar_64 child_id FK "NOT NULL, CASCADE"
        varchar_100 name "NOT NULL"
        varchar_80 os_version
        varchar_40 agent_version
        varchar_45 ip_address
        varchar_128 device_token_hash UK "NOT NULL"
        boolean is_locked "DEFAULT false"
        varchar_255 lock_message
        datetime_utc paused_until
        datetime_utc last_seen_at
        integer applied_policy_version "DEFAULT 0"
        datetime_utc pending_data_wipe_at
        datetime_utc created_at "DEFAULT utc_now()"
        datetime_utc updated_at "DEFAULT utc_now() ON UPDATE"
    }

    policies {
        varchar_64 id PK
        varchar_64 child_id FK "NOT NULL, CASCADE"
        varchar_120 name "DEFAULT 'Default Policy'"
        integer version "DEFAULT 1"
        boolean is_active "DEFAULT true"
        integer weekday_limit_min "DEFAULT 90"
        integer weekend_limit_min "DEFAULT 150"
        json group_limits_json "DEFAULT {}"
        json schedule_matrix_json "DEFAULT []"
        json app_rules_json "DEFAULT []"
        json blocked_web_categories_json "DEFAULT []"
        boolean safe_search_enabled "DEFAULT true"
        varchar_64 created_by_parent_id FK "SET NULL"
        datetime_utc created_at "DEFAULT utc_now()"
    }

    events {
        integer id PK "AUTOINCREMENT"
        datetime_utc ts "DEFAULT utc_now()"
        varchar_64 device_id FK "NOT NULL, CASCADE"
        varchar_64 child_id FK "NOT NULL, CASCADE"
        varchar_32 type "NOT NULL, CHECK 9 types"
        varchar_255 subject "NOT NULL, no URLs"
        integer duration_sec "DEFAULT 0"
        varchar_64 policy_id FK "NOT NULL, RESTRICT"
    }

    audit_logs {
        integer id PK "AUTOINCREMENT"
        varchar_64 parent_id FK "SET NULL"
        varchar_64 child_id "SOFT REF (no FK)"
        varchar_120 actor "NOT NULL"
        varchar_64 action "NOT NULL"
        varchar_40 target_type
        varchar_64 target_id
        text old_value
        text new_value
        varchar_45 ip_address
        datetime_utc created_at "DEFAULT utc_now()"
    }

    pairing_codes {
        integer id PK "AUTOINCREMENT"
        varchar_64 parent_id FK "NOT NULL, CASCADE"
        varchar_64 child_id FK "NOT NULL, CASCADE"
        varchar_128 code_hash UK "NOT NULL"
        varchar_100 device_name "NOT NULL"
        integer failed_attempts "DEFAULT 0"
        integer max_attempts "DEFAULT 5"
        datetime_utc expires_at "NOT NULL"
        datetime_utc used_at
        datetime_utc created_at "DEFAULT utc_now()"
    }

    access_requests {
        varchar_64 id PK
        varchar_64 child_id FK "NOT NULL, CASCADE"
        varchar_64 device_id FK "NOT NULL, CASCADE"
        varchar_32 request_type "CHECK extra_time/false_positive"
        varchar_120 requested_value "NOT NULL"
        varchar_500 reason "NOT NULL"
        varchar_20 status "DEFAULT 'pending'"
        varchar_500 parent_reply
        varchar_64 handled_by FK "SET NULL"
        datetime_utc created_at "DEFAULT utc_now()"
        datetime_utc resolved_at
    }
```

---

## Relationship Details

| From | To | Cardinality | On Delete | Notes |
|------|-----|-------------|-----------|-------|
| `parents` | `children` | 1:N | CASCADE | Parent owns child profiles |
| `parents` | `pairing_codes` | 1:N | CASCADE | Parent owns pairing codes |
| `parents` | `audit_logs` | 1:N | SET NULL | Preserve audit when parent deleted |
| `parents` | `policies` | 1:N | SET NULL | `created_by_parent_id` reference |
| `parents` | `access_requests` | 1:N | SET NULL | `handled_by` reference |
| `children` | `devices` | 1:N | CASCADE | Child owns devices |
| `children` | `policies` | 1:N | CASCADE | Child owns policies |
| `children` | `events` | 1:N | CASCADE | Child owns events |
| `children` | `pairing_codes` | 1:N | CASCADE | Child owns pairing codes |
| `children` | `access_requests` | 1:N | CASCADE | Child owns requests |
| `devices` | `events` | 1:N | CASCADE | Device owns events |
| `devices` | `access_requests` | 1:N | CASCADE | Device owns requests |
| `policies` | `events` | 1:N | RESTRICT | Protect events from policy deletion |

---

## Key Constraints

| Table | Constraint | Columns | Type |
|-------|------------|---------|------|
| `parents` | `uq_parents_email` | `email` | UNIQUE |
| `parents` | `ck_parents_role_valid` | `role` | CHECK |
| `parents` | `ck_parents_failed_attempts_nonneg` | `failed_login_attempts` | CHECK |
| `children` | `ck_children_age_range` | `age` | CHECK |
| `children` | `ck_children_bonus_nonneg` | `bonus_today_min` | CHECK |
| `children` | `ix_children_parent_id` | `parent_id` | INDEX |
| `devices` | `uq_devices_token_hash` | `device_token_hash` | UNIQUE |
| `devices` | `ck_devices_applied_ver_nonneg` | `applied_policy_version` | CHECK |
| `devices` | `ix_devices_child_id` | `child_id` | INDEX |
| `devices` | `ix_devices_last_seen_at` | `last_seen_at` | INDEX |
| `policies` | `uq_policies_child_version` | `child_id`, `version` | UNIQUE |
| `policies` | `uq_policies_active_per_child` | `child_id` WHERE `is_active=1` | PARTIAL UNIQUE INDEX |
| `policies` | `ix_policies_child_active` | `child_id`, `is_active` | INDEX |
| `policies` | `ck_policies_version_pos` | `version` | CHECK |
| `policies` | `ck_policies_weekday_range` | `weekday_limit_min` | CHECK |
| `policies` | `ck_policies_weekend_range` | `weekend_limit_min` | CHECK |
| `events` | `ck_events_type_valid` | `type` | CHECK (9 values) |
| `events` | `ck_events_duration_nonneg` | `duration_sec` | CHECK |
| `events` | `ck_events_subject_nonempty` | `subject` | CHECK |
| `events` | `ix_events_child_ts` | `child_id`, `ts` | INDEX |
| `events` | `ix_events_device_ts` | `device_id`, `ts` | INDEX |
| `events` | `ix_events_policy_id` | `policy_id` | INDEX |
| `events` | `ix_events_type` | `type` | INDEX |
| `audit_logs` | `ck_audit_logs_actor_nonempty` | `actor` | CHECK |
| `audit_logs` | `ck_audit_logs_action_nonempty` | `action` | CHECK |
| `audit_logs` | `ix_audit_logs_parent_created` | `parent_id`, `created_at` | INDEX |
| `audit_logs` | `ix_audit_logs_child_id` | `child_id` | INDEX |
| `audit_logs` | `ix_audit_logs_action` | `action` | INDEX |
| `pairing_codes` | `uq_pairing_codes_code_hash` | `code_hash` | UNIQUE |
| `pairing_codes` | `ck_pairing_codes_failed_nonneg` | `failed_attempts` | CHECK |
| `pairing_codes` | `ck_pairing_codes_max_pos` | `max_attempts` | CHECK |
| `pairing_codes` | `ix_pairing_codes_expires_at` | `expires_at` | INDEX |
| `pairing_codes` | `ix_pairing_codes_parent_child` | `parent_id`, `child_id` | INDEX |
| `access_requests` | `ck_access_requests_type_valid` | `request_type` | CHECK |
| `access_requests` | `ck_access_requests_status_valid` | `status` | CHECK |
| `access_requests` | `ix_access_requests_child_status` | `child_id`, `status` | INDEX |
| `access_requests` | `ix_access_requests_device_id` | `device_id` | INDEX |
| `access_requests` | `ix_access_requests_created_at` | `created_at` | INDEX |

---

## Notes

- **PK Strategy:** `VARCHAR(64)` for string IDs (UUIDv4 compatible), `INTEGER AUTOINCREMENT` for internal surrogate keys (`events.id`, `audit_logs.id`, `pairing_codes.id`)
- **Partial Unique Index:** `uq_policies_active_per_child` uses SQLite `WHERE is_active = 1` to enforce exactly one active policy per child
- **Soft Reference:** `audit_logs.child_id` has NO foreign key to preserve history after `deleteChild`
- **RESTRICT:** `events.policy_id` prevents deletion of policy referenced by events
- **UTC Only:** All datetime columns use `UTCDateTime` type (timezone-aware, normalized to UTC)
- **JSON Defaults:** Policy JSON fields use `default=dict` / `default=list` factories