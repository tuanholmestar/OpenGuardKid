# Privacy & Data Inventory — OpenGuard Kids

**Scope:** Full system — Backend (`backend/`), Windows Agent (`agent/`), and Parent/Child Dashboard (`dashboard/`).  
**Last Verified Against Source Code:** `develop` branch (models under `backend/app/models/`, agent storage under `agent/storage/`, and dashboard under `dashboard/src/`).

---

## 1. Core Privacy Principles (NT1–NT6)

1. **NT1 — Transparent operation (no stealth mode):** The child is always informed via the visible System Tray icon and Guardy Companion window. The Agent fails closed (`_start_tray_or_stop`) if the mandatory tray indicator cannot be displayed.
2. **NT2 — Strict data minimization:** OpenGuard Kids collects only bare process names, bare second-level/host domains (never full URLs, query strings, paths, or fragments), timestamps, and durations.
3. **NT3 — Child voice:** Children can request extra time or report misclassified/blocked sites directly from the Agent or Child View and receive explicit parent replies.
4. **NT4 — Explainable enforcement:** Every block, quota limit, schedule restriction, or pause explains the exact reason transparently rather than simulating network/OS errors.
5. **NT5 — Bidirectional visibility:** Scoped `child-view` accounts can read their own usage summaries and policy/command audit trail (with sensitive fields like parent IP addresses and hashes redacted).
6. **NT6 — Unblockable educational & child-safety allowlist:** Educational (`*.edu.vn`, `*.gov.vn`) and child protection/emergency services (`tongdai111.vn`, `sosvietnam.org`, 111/113/114/115) are hard-allowlisted and cannot be blocked.

---

## 2. Complete Data Field Inventory (Actual Implemented Fields)

Every data field actually stored by the Backend SQLite database (`backend/app/models/*`) and the Windows Agent local cache (`agent/storage/*`):

| Data field | Purpose | Retention | Who can view |
|---|---|---|---|
| `parents.id` | Internal account identifier | Until account deletion | Owning Parent (self); Admin (count only) |
| `parents.email` | Authentication, login identity, password recovery | Until account deletion | Owning Parent (self) |
| `parents.password_hash` | Argon2id password verification (never plaintext) | Until account deletion / password change | System only (never returned in API) |
| `parents.full_name` | Friendly greeting and actor label in audit trail | Until account deletion | Owning Parent; scoped `child-view` (actor name) |
| `parents.role` | RBAC enforcement (`parent`, `child-view`, `admin`) | Until account deletion | Owning Parent (self); Server RBAC |
| `parents.child_view_child_id` | Binds a read-only `child-view` account strictly to one owned child | Until revoked or child deleted | Owning Parent; Server RBAC |
| `parents.is_active` | Immediate access revocation for disabled/revoked accounts | Until account deletion | Owning Parent (for child-view); Server RBAC |
| `parents.consent_accepted_at` | Records explicit guardian consent (Nghị định 13/2023) | Until account deletion | Owning Parent; Audit compliance |
| `parents.totp_secret_encrypted` | AES-GCM encrypted 2FA TOTP secret (when 2FA enabled) | Until 2FA disabled or account deleted | System only (never returned after enrollment) |
| `parents.totp_recovery_codes_hash_json` | Hashed single-use 2FA recovery codes (when 2FA enabled) | Until used, 2FA disabled, or account deleted | System only (shown once at enrollment) |
| `parents.failed_login_attempts`, `locked_until` | Brute-force account lockout protection (5 failures -> 15 min) | Reset on successful login / expiry | System only |
| `sessions.id`, `parent_id`, `csrf_token`, `expires_at`, `ip_address` | Authenticated parent/`child-view` session state (12h TTL) and CSRF protection | 12 hours or until logout / revocation | System only (`ogk_session` HttpOnly cookie) |
| `login_rate_limits.ip_hash`, `attempts`, `window_start` | IP-based login abuse rate limiting (HMAC-hashed IP, no plaintext IP) | Sliding 15-minute window | System only |
| `children.id`, `parent_id` | Links child profile to owning parent | Until child deleted | Owning Parent; scoped `child-view` (own `child_id`) |
| `children.name_encrypted`, `age_encrypted` *(legacy nullable `name`, `age`)* | Display child profile name and age (1–18); encrypted at rest with AES-GCM | Until child deleted | Owning Parent; scoped `child-view` (own profile only) |
| `children.bonus_today_min`, `bonus_date` | Tracks daily parent-approved bonus / reward minutes | Resets daily; deleted when child deleted | Owning Parent; scoped `child-view`; assigned Child Agent |
| `devices.id`, `child_id`, `name` | Identifies a paired Windows PC belonging to a child | Until device revoked or child deleted | Owning Parent; scoped `child-view` (name/status); assigned Agent |
| `devices.os_version`, `agent_version` | Compatibility diagnostics & support | Until device revoked or child deleted | Owning Parent |
| `devices.ip_address` | Last reported network address for local LAN/VM troubleshooting | Overwritten on heartbeat; deleted on revoke/child deletion | Owning Parent only (**hidden from `child-view`**) |
| `devices.device_token_hash`, `access_token_expires_at` | SHA-256 hash of short-lived Agent Bearer access token | Rotated every 15 min; deleted on revoke/child deletion | System only |
| `devices.refresh_token_hash`, `refresh_token_previous_hash`, `refresh_token_expires_at`, `refresh_token_used_at`, `refresh_token_reused_at` | Refresh-token rotation and replay-attack detection (auto-revokes device on reuse) | Rotated on refresh; deleted on revoke/child deletion | System only |
| `devices.is_active`, `is_locked`, `lock_message`, `paused_until` | Real-time lock/pause enforcement state and parent message to child | Updated on command / auto-expires on `paused_until`; deleted on child deletion | Owning Parent; scoped `child-view`; assigned Child Agent |
| `devices.last_seen_at`, `applied_policy_version`, `pending_data_wipe_at` | Online/offline status, policy sync verification, and offline cache-wipe reconciliation | Until device revoked or child deleted | Owning Parent; assigned Child Agent |
| `pairing_codes.code_hash`, `child_id`, `parent_id`, `device_name`, `expires_at`, `attempts`, `used_at` | One-time 8-character HMAC-hashed enrollment code (10 min TTL, max 5 tries) | 10 minutes TTL; deleted on child deletion | System only (plaintext code displayed once at generation) |
| `policies.*` (`name`, `version`, `weekday_limit_min`, `weekend_limit_min`, `group_limits_json`, `schedule_matrix_json`, `app_rules_json`, `blocked_web_categories_json`, `blocked_domains_json`, `allowed_domains_json`, `safe_search_enabled`, `hmac_signature`) | Versioned, Ed25519-signed parental rules enforced by Agent | Until child deleted | Owning Parent; scoped `child-view` (read-only); assigned Child Agent |
| `app_groups.*`, `app_group_items.*` | Per-child custom application groups (process name/SHA-256) and independent daily budgets | Until group archived/deleted or child deleted | Owning Parent; scoped `child-view` (read-only); assigned Child Agent |
| `reward_tasks.*` (`title`, `description`, `reward_minutes`, `status`, `child_note`, `parent_note`, `due_at`, `credited_at`) | Parent-assigned tasks and idempotent reward-time approvals | Until child deleted | Owning Parent; scoped `child-view` (own tasks); assigned Child Agent |
| `events.ts`, `device_id`, `child_id`, `type`, `duration_sec`, `policy_id`, `idempotency_key` | Minimal usage & enforcement telemetry (`app_start`, `app_stop`, `domain_query`, `blocked_app`, `blocked_domain`, `quota_warning`, `locked`, `unlock_request`, `override_granted`) | **Automatically purged after 90 days** (background scheduler) or immediately via child data deletion | Owning Parent; scoped `child-view` (aggregated/own child only) |
| `events.subject_encrypted`, `events.subject_blind_index` *(legacy nullable `subject`)* | Bare app executable name (e.g. `chrome.exe`) or bare domain (e.g. `vio.edu.vn`) — **never full URLs**, encrypted with AES-GCM + HMAC blind index for aggregation | **Automatically purged after 90 days** or immediately via child data deletion | Owning Parent; scoped `child-view` (own child only; plaintext never stored on new writes) |
| `commands.id`, `device_id`, `command`, `payload_json`, `status`, `expires_at`, `acked_at` | Urgent remote actions (`lock`, `unlock`, `pause_2h`, `bonus_15m`, `wipe_cache`) with idempotent ACK | Until device/child deleted | Owning Parent; assigned Child Agent |
| `access_requests.id`, `child_id`, `device_id`, `request_type`, `requested_value`, `reason`, `status`, `parent_reply`, `handled_by` | Child-initiated extra-time or unblock appeals and parent responses (NT3) | Until child deleted | Owning Parent; scoped `child-view` (own requests); assigned Child Agent |
| `audit_logs.id`, `parent_id`, `child_id`, `actor`, `action`, `target_type`, `target_id`, `old_value_encrypted`, `new_value_encrypted`, `ip_address`, `created_at` | Immutable accountability trail of policy, auth, command, RBAC, and erasure actions (NT5); `old_value`/`new_value` encrypted with AES-GCM | Immutable audit record retained for accountability (soft `child_id` reference; no child PII after erasure) | Owning Parent (own logs); scoped `child-view` (own `child_id` only, **`ip_address` and secrets redacted**) |
| Agent local SQLite (`openguard-agent.sqlite3`: `events` outbox, `cached_policy`, `agent_state`) | Offline screen-time enforcement, event buffering, anti-rollback monotonic clock anchor, persisted `paused_until`, and wipe idempotency | Cleared on sync / **wiped immediately** on `wipe_cache` command | Local `SYSTEM`/Administrators only (protected by `harden-acl.ps1`) |
| Agent Windows DPAPI credential blobs (`device_token`, `refresh_token`) | Protects device authentication tokens using Windows DPAPI (`CryptProtectData`) | Overwritten on 15-min rotation; deleted on unpair/revoke | Local Windows DPAPI scope (`SYSTEM`/Administrators) |
| Agent `dns_backup.json` | Stores pre-Agent Windows DNS adapter settings for crash/uninstall rollback (`restore-dns.ps1`) | Deleted automatically when original DNS is restored | Local `SYSTEM`/Administrators (`harden-acl.ps1`) |

---

## 3. Data Explicitly NEVER Collected

OpenGuard Kids does **not** collect, store, or transmit:
- Full URLs, URL paths, query parameters, or fragments (actively rejected by `Event.validate_subject_privacy` regex and DNS proxy bare-domain extraction).
- Keystrokes, clipboard contents, passwords, or form inputs.
- Screenshots, screen recordings, webcam video, or microphone audio.
- Browser window titles, document filenames, chat messages, or email contents.
- Stealth/hidden background telemetry without a visible Tray/Companion indicator.

---

## 4. Encryption, Retention & Right to Erasure

- **At-rest encryption (F5):** `children.name/age`, `audit_logs.old_value/new_value`, `events.subject`, and `parents.totp_secret_encrypted` use authenticated **AES-256-GCM** with random nonces driven by `OGK_AES_GCM_KEY` (fail-closed — no plaintext fallback when key is missing or invalid).
- **Automatic 90-day retention (F3):** The backend `RetentionScheduler` runs periodically in the FastAPI lifespan (with overlap locking and restart catch-up) to delete `Event` records older than 90 days UTC without touching newer data.
- **Right to erasure & Agent cache wipe (F3):**
  - `DELETE /reports/children/{child_id}/data` deletes all stored activity events for that child and queues an explicit `wipe_cache` command (plus `pending_data_wipe_at`) so the Windows Agent wipes its local SQLite event cache and cannot re-sync deleted data.
  - `DELETE /children/{child_id}` atomically cascades the child profile, devices (invalidating all device access/refresh tokens), policies, events, pairing codes, access requests, app groups, reward tasks, and revokes all linked `child-view` accounts and sessions, recording a minimal immutable audit entry.

---

## 5. Phiên bản dành cho trẻ đọc — "Ứng dụng này ghi nhận gì về em?" (NT1 / NT5)

> Chào em! **OpenGuard Kids (bạn Guardy)** là người bạn đồng hành giúp em học tập và giải trí trên máy tính thật vui và an toàn — **không phải phần mềm theo dõi lén**.

### Bạn Guardy CÓ ghi nhận gì?
- **Tên ứng dụng em đang mở** (ví dụ: `scratch.exe`, `chrome.exe`) và **em dùng bao nhiêu phút** để nhắc em nghỉ mắt và sắp xếp giờ học – giờ chơi.
- **Tên trang web chính** (ví dụ: `vio.edu.vn`, `youtube.com`) để giúp tránh các trang không phù hợp với lứa tuổi.
- **Những lời nhắn em gửi cho ba mẹ** khi em bấm nút **"Xin thêm giờ"** hoặc **"Em nghĩ trang này bị chặn nhầm"**.

### Bạn Guardy KHÔNG BAO GIỜ ghi nhận gì?
- **Không chụp màn hình** và **không quay video/âm thanh** của em.
- **Không đọc tin nhắn, email, bài làm** hay **mật khẩu** em gõ trên bàn phím.
- **Không lưu đường link chi tiết** hay tiêu đề từng tab em mở.
- **Không chạy ẩn:** biểu tượng bạn Guardy luôn hiển thị rõ trên thanh khay hệ thống để em biết ứng dụng đang hoạt động.

### Quyền của em trên máy tính
1. **Em luôn xem được cùng một báo cáo** với ba mẹ (trong màn hình **"Hôm nay em đã dùng gì"** và lịch sử thay đổi luật).
2. **Em luôn có tiếng nói:** nếu em cần thêm 15 phút làm bài tập hoặc thấy một trang học tập bị chặn nhầm, em có thể bấm gửi yêu cầu cho ba mẹ ngay trên cửa sổ Guardy.
3. **Trang học tập và hỗ trợ khẩn cấp luôn mở:** các trang trường học (`*.edu.vn`), Tổng đài Quốc gia Bảo vệ Trẻ em **111** (`tongdai111.vn`) và các số khẩn cấp (`111`, `113`, `114`, `115`) **không bao giờ bị chặn**.
4. **Dữ liệu tự động xóa sau 90 ngày**, hoặc ba mẹ có thể xóa toàn bộ lịch sử hoạt động của em bất cứ lúc nào.

- **Minimization review recommendation:** `devices.ip_address` is stored only for local LAN/VM diagnostics and is never shown to `child-view`; deployments that do not need LAN diagnostics may safely omit or hash it in future revisions.
