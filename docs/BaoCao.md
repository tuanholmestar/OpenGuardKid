<!-- COVER_PAGE_START -->
TRƯỜNG ĐẠI HỌC KHOA HỌC TỰ NHIÊN — ĐHQG TP. HỒ CHÍ MINH
KHOA CÔNG NGHỆ THÔNG TIN
BÁO CÁO ĐỒ ÁN MÔN HỌC
XÂY DỰNG ỨNG DỤNG HỖ TRỢ QUẢN LÝ VIỆC SỬ DỤNG MÁY TÍNH CỦA TRẺ EM (OPENGUARD KIDS)
"Công cụ đồng hành, không phải phần mềm theo dõi lén"
Giảng viên hướng dẫn: [Điền tên Giảng viên hướng dẫn]
Nhóm thực hiện (03 sinh viên):
1. [Họ tên Sinh viên 1 — MSSV] (Windows Agent & Mạng)
2. [Họ tên Sinh viên 2 — MSSV] (Backend & Bảo mật)
3. [Họ tên Sinh viên 3 — MSSV] (Dashboard & Giao diện)
Thành phố Hồ Chí Minh — Tháng 12/2026
<!-- COVER_PAGE_END -->
<!-- PAGEBREAK -->

# THÔNG TIN NỘP BÀI & PHÂN CÔNG NHÓM

## Thông tin chung của đồ án

| Hạng mục | Nội dung |
|---|---|
| **Tên đề tài** | OpenGuard Kids — Hệ thống hỗ trợ quản lý việc sử dụng máy tính của trẻ em |
| **Đơn vị** | Khoa Công nghệ Thông tin — Trường ĐH Khoa học Tự nhiên, ĐHQG-HCM (HCMUS) |
| **Quy mô nhóm** | 03 sinh viên (Windows Agent · Backend & Bảo mật · Dashboard & Giao diện) |
| **Link mã nguồn (GitHub)** | `https://github.com/tuanholmestar/OpenGuardKid` |
| **Nhánh kiểm chứng** | `develop` & `main` (cập nhật 29/12/2026) |
| **Link Video Demo (YouTube)** | `https://youtu.be/5eMiqC0Vu-g` (6 phút 27 giây — Demo đầy đủ 8 chức năng trên máy ảo Windows 10 thật) |
| **Nền tảng & Công nghệ** | Windows 10/11 (x64) · Python 3.11+ · FastAPI · SQLAlchemy · Alembic · SQLite (WAL) · Uvicorn · pywin32/psutil · React 18 · Vite 5 · Tailwind CSS |

## Bảng phân công & Tự đánh giá đóng góp (03 thành viên)

> *Ghi chú: Nhóm tự điền họ tên, MSSV và tỷ lệ phần trăm đóng góp thực tế trước khi nộp file Word.*

| STT | Họ và tên sinh viên | MSSV | Phân hệ & Hạng mục phụ trách | Tỷ lệ đóng góp (%) |
|---:|---|---|---|---:|
| 1 | `[Điền họ tên TV1]` | `[MSSV 1]` | **Windows Agent & Mạng (`agent/`):** Screen-time Counter (`MonotonicClock`), `ProcessController` (SHA-256 + cây tiến trình con), Local DNS Proxy (`127.0.0.1:53`), SQLite offline cache, DPAPI/Ed25519 verifier, Guardy Tray UI, kỹ thuật mạng M1–M6 | `[...%]` |
| 2 | `[Điền họ tên TV2]` | `[MSSV 2]` | **Backend & Bảo mật (`backend/`):** FastAPI REST API, SQLAlchemy & Alembic migrations, Argon2id/Cookie/CSRF/TOTP, RBAC 3 vai trò, AES-256-GCM PII encryption, Ed25519 signing, WebSocket `/ws/agent`, Reports & Audit Logs, `THREATMODEL.md` | `[...%]` |
| 3 | `[Điền họ tên TV3]` | `[MSSV 3]` | **Dashboard & Giao diện (`dashboard/`):** React 18 + Vite 5 + Tailwind CSS, giao diện Phụ huynh (Lịch 7×48, Lọc Ứng dụng/Nhóm ngân sách/Trang web, Báo cáo & CSV, Yêu cầu của trẻ) & Child View minh bạch (NT5), `PRIVACY.md` | `[...%]` |

## Cấu trúc nội dung báo cáo

- **Chương 1:** Tổng quan đề tài, Mục tiêu học tập (LO1–LO6), Triết lý NT1–NT6 & Khung pháp lý Việt Nam (Nghị định 13/2023/NĐ-CP).
- **Chương 2:** Phân tích yêu cầu phần mềm theo đặc tả (F1–F5: Bắt buộc / Nên có / Có thì tốt).
- **Chương 3:** Thiết kế Kiến trúc hệ thống, Cơ sở dữ liệu (13 bảng), Đặc tả API Contract & Giao thức vòng đời (kèm chính sách hết hạn ngoại tuyến).
- **Chương 4:** Chi tiết hiện thực 3 phân hệ (Windows Agent, Backend FastAPI, Parent & Child Dashboard).
- **Chương 5:** Bảo mật, Kiểm kê Quyền riêng tư (kèm phiên bản cho trẻ đọc), Mô hình mối đe dọa STRIDE & Checklist OWASP ASVS v4.0.
- **Chương 6:** Kiểm thử toàn hệ thống (957 tests PASS) & Bộ 60 tên miền công khai an toàn.
- **Chương 7 (Phụ lục kỹ thuật mạng trọng tâm):** M1–M6 đầy đủ (Luồng gói tin & PCAP/VM Lab, So sánh 4 phương án, 9 kỹ thuật Bypass, Benchmark 35 mẫu, Fault Tolerance, Time Synchronization).
- **Chương 8:** Nhật ký sử dụng AI trong quá trình tạo phần mềm.
- **Chương 9:** Hướng dẫn cài đặt nhanh (15 phút trên máy sạch), Hạn chế & Kết luận.

<!-- PAGEBREAK -->

## CHƯƠNG 1. TỔNG QUAN ĐỀ TÀI, MỤC TIÊU HỌC TẬP & TRIẾT LÝ THIẾT KẾ

### 1.1. Đặt vấn đề & Mục tiêu học tập (LO1–LO6)
Trẻ em trong độ tuổi tiểu học và trung học cơ sở (6–15 tuổi) sử dụng máy tính Windows hằng ngày cho việc học trực tuyến và giải trí. Các phần mềm kiểm soát truyền thống thường đi theo hướng giám sát bí mật (chụp màn hình, đọc tin nhắn, chạy ẩn), vừa xâm phạm quyền riêng tư vừa tạo tâm lý đối kháng giữa cha mẹ và con cái. **OpenGuard Kids** giải quyết bài toán này theo hướng minh bạch, tôn trọng trẻ và đáp ứng đầy đủ 6 chuẩn đầu ra học tập:

- **LO1 (Kiến trúc phân tán & giao thức):** Thiết kế hệ thống 3 tầng gồm Windows Agent (`agent/`), Backend API (`backend/`) và Parent/Child Dashboard (`dashboard/`), đặc tả đầy đủ giao thức ghép đôi, heartbeat, WebSocket lệnh khẩn, đồng bộ ngoại tuyến và chống trùng sự kiện.
- **LO2 (Kiến trúc mạng & tiến trình trên Windows):** Hiện thực Local DNS Proxy RFC 1035 (`127.0.0.1:53`) và Process Controller (`psutil` + mã băm SHA-256 + cây tiến trình con).
- **LO3 (Phân tích đường vòng — Bypass Analysis):** Phân tích 9 kỹ thuật vượt rào thực tế (Manual DNS, DoH, DoT, VPN/Proxy, Direct IP, Safe Mode, USB Boot, Alternate Account, Process Termination), nêu rõ cơ chế đối phó và giới hạn trung thực.
- **LO4 (Bảo mật & Tối thiểu hóa dữ liệu):** Áp dụng Argon2id, HttpOnly/Secure/SameSite cookie + double-submit CSRF, Ed25519 ký chính sách, AES-256-GCM mã hóa PII tại nghỉ, Windows DPAPI, RBAC 3 vai trò (`parent`, `child-view`, `admin`) và nhật ký kiểm toán bất biến.
- **LO5 (Khung pháp lý Việt Nam):** Vận dụng **Nghị định 13/2023/NĐ-CP** về Bảo vệ Dữ liệu Cá nhân vào mã nguồn: ghi nhận sự đồng ý tường minh của phụ huynh (`parents.consent_accepted_at` + bước ghép đôi có chủ đích), tối thiểu hóa dữ liệu (NT2), tự động xóa dữ liệu sau 90 ngày (`RetentionScheduler`) và quyền xóa toàn bộ dữ liệu trẻ (`DELETE /reports/children/{id}/data` + lệnh `wipe_cache`).
- **LO6 (Đo lường & kiểm thử):** Thực nghiệm đo hiệu năng M4 (`n = 35` mẫu/phép đo), kiểm thử tự động toàn hệ thống (**957 test PASS**, 0 FAIL) và bộ công cụ nghiệm thu tái lập được tại `tools/acceptance/`.

### 1.2. Sáu nguyên tắc thiết kế bắt buộc (NT1–NT6) & Danh mục cấm

| Nguyên tắc | Nội dung bắt buộc | Hiện thực cụ thể trong OpenGuard Kids |
|---|---|---|
| **NT1** | Trẻ biết mình đang được hỗ trợ | Biểu tượng System Tray & cửa sổ Guardy Companion luôn hiển thị; Agent fail-closed (`_start_tray_or_stop`) nếu không mở được tray. |
| **NT2** | Tối thiểu dữ liệu | Chỉ lưu tên tiến trình (`chrome.exe`) và **bare domain** (`youtube.com`, `vio.edu.vn`). **Tuyệt đối không lưu URL đầy đủ, tiêu đề tab/cửa sổ, keystroke hay ảnh chụp màn hình.** |
| **NT3** | Trẻ có tiếng nói | Nút **"Xin thêm giờ"** và **"Em nghĩ trang này bị chặn nhầm"** trên Guardy UI & Child View gửi yêu cầu tới phụ huynh và nhận phản hồi (`parent_reply`). |
| **NT4** | Mọi hành động phải giải thích được | Khi chặn app/web, hết quota hay khóa máy đều hiển thị thông báo rõ lý do và chính sách áp dụng, không giả vờ lỗi mạng. |
| **NT5** | Minh bạch hai chiều | Tài khoản `child-view` xem được cùng báo cáo sử dụng và lịch sử thay đổi luật (`audit_logs` đã ẩn IP/secret). |
| **NT6** | An toàn có ưu tiên tuyệt đối | Allowlist cứng không thể chặn: `*.edu.vn`, `*.gov.vn`, `tongdai111.vn`, `sosvietnam.org` và dịch vụ khẩn cấp 111/113/114/115. |

**Tuân thủ Danh mục Cấm:** Hệ thống không đọc tin nhắn/email/tài liệu, không ẩn tiến trình/rootkit, không gửi dữ liệu cho bên thứ ba, không thử nghiệm trên trẻ em thật, và tuyệt đối không dùng tên miền nội dung người lớn thật để thử nghiệm.

## CHƯƠNG 2. PHÂN TÍCH YÊU CẦU CHỨC NĂNG (F1–F5)

### 2.1. F1 — Quản lý thời gian sử dụng

| Mức | Yêu cầu đặc tả | Hiện thực trong OpenGuard Kids | Trạng thái |
|---|---|---|---|
| BẮT BUỘC | Hạn mức theo ngày (ngày thường / cuối tuần riêng) | `weekday_limit_min` & `weekend_limit_min` (15–720 phút) trong `Policy` và `AgentPolicy.quota_for()` | **Hoàn thành** |
| BẮT BUỘC | Lịch tuần 7×48 (độ phân giải 30 phút) | Ma trận 7×48 bit trên Dashboard (`Schedule.jsx`) và kiểm tra tức thời tại `AgentPolicy.is_allowed_at()` | **Hoàn thành** |
| BẮT BUỘC | Đếm thời gian thực (không tính khi khóa máy / idle > 5 phút) | `WindowsActivitySource` dùng `GetLastInputInfo` phát hiện idle ≥ 300s và trạng thái khóa phiên Windows | **Hoàn thành** |
| BẮT BUỘC | Cảnh báo 10, 5, 1 phút + ân hạn 60 giây | `WARNINGS_MINUTES = (10, 5, 1)` và `GRACE_PERIOD_SECONDS = 60` trong `agent_service.py` + thông báo Guardy | **Hoàn thành** |
| BẮT BUỘC | Chống chỉnh đồng hồ hệ thống | `MonotonicClock` (`time.monotonic()`) + neo `server_time` từ Heartbeat + `detect_anomaly()` ngưỡng 30s | **Hoàn thành** |
| NÊN CÓ | Ngân sách theo nhóm ứng dụng (học tập không giới hạn, trò chơi 45p...) | Bảng `app_groups`, `app_group_items`, API `/children/{id}/app-groups`, UI tab **Nhóm ngân sách** trong `Filtering.jsx` | **Hoàn thành** |
| CÓ THÌ TỐT | Cơ chế thưởng giờ khi hoàn thành nhiệm vụ | Bảng `reward_tasks`, API `/children/{id}/reward-tasks` cộng `bonus_today_min` idempotent | **Hoàn thành** |

### 2.2. F2 — Lọc và kiểm soát ứng dụng / website theo độ tuổi

| Mức | Yêu cầu đặc tả | Hiện thực trong OpenGuard Kids | Trạng thái |
|---|---|---|---|
| BẮT BUỘC | Chặn ứng dụng theo tên tiến trình + mã băm SHA-256 (chống đổi tên `.exe`) | `ProcessController._match_app_rule()` đối chiếu cả `process_name` và `_cached_sha256(proc.exe)` | **Hoàn thành** |
| BẮT BUỘC | Khi chặn: kết thúc tiến trình (kèm tiến trình con) và giải thích lý do | `_default_terminate()` dừng cây tiến trình con (bỏ qua `PROTECTED_PROCESSES`) + thông báo Guardy NT4 | **Hoàn thành** |
| BẮT BUỘC | Local DNS Proxy `127.0.0.1:53`, chặn domain & toàn bộ subdomain | `LocalDNSProxy` + `DNSPolicyFilter` (`domain_matches`) + UI tab **Trang web** (`Filtering.jsx`) | **Hoàn thành** |
| BẮT BUỘC | Hạ tầng phân loại 6 nhóm (≥ 200 mục), mặc định 6–11 tuổi | `agent/core/classification.py` (6 nhóm, ≥ 200 bare domains an toàn NT2, không nội dung người lớn) | **Hoàn thành** |
| BẮT BUỘC | Cưỡng chế SafeSearch qua DNS | `SAFESEARCH_A_RECORDS` ánh xạ `google.com`, `bing.com`, `duckduckgo.com`, `youtube.com` về SafeSearch VIP | **Hoàn thành** |
| NÊN CÓ | Đối phó DoH (chặn endpoint DoH + trả NXDOMAIN cho canary `use-application-dns.net`) | `DOH_ENDPOINT_DOMAINS` + `doh_canary` luôn trả `NXDOMAIN (RCODE=3)` + `vm-dns-hardening.ps1` | **Hoàn thành** |
| NÊN CÓ | Chặn cấu hình lại DNS thủ công | `harden-firewall-dns.ps1` (User-mode WFP Firewall rules) + `check_adapter_dns_status()` phát hiện tamper | **Hoàn thành** |
| CÓ THÌ TỐT | Đánh giá HTTP(S) Proxy / WFP | Báo cáo đánh giá kiến trúc đầy đủ tại `docs/WFP_AND_HTTPS_PROXY_ASSESSMENT.md` & Mục M2 | **Hoàn thành** |

> **Giải thích thiết kế quan trọng về Chrome & YouTube (Tuân thủ NT2):** Tầng Process chỉ ghi nhận tên tệp chạy (`chrome.exe`) và tuyệt đối không đọc tiêu đề tab hay URL đầy đủ để tuân thủ NT2. Trong khi đó, tầng **Local DNS Proxy (`127.0.0.1:53`)** ghi nhận chính xác tên miền gốc `youtube.com` (sự kiện `domain_query` / `blocked_domain`). Khi bật DNS Proxy, Dashboard hiển thị đồng thời cả `chrome.exe` (Top Ứng dụng) lẫn `youtube.com` (Top Tên miền) và cho phép chặn riêng từng trang web.

### 2.3. F3 — Ghi nhận & Báo cáo hoạt động minh bạch
- **Lược đồ sự kiện 7 trường chuẩn NT2:** `ts, device_id, child_id, type, subject, duration_sec, policy_id` với enum sự kiện chuẩn (`app_start`, `app_stop`, `domain_query`, `blocked_app`, `blocked_domain`, `quota_warning`, `locked`, `unlock_request`, `override_granted`).
- **Dashboard phụ huynh & Child View:** Biểu đồ sử dụng ngày/tuần, Top ứng dụng, Top tên miền, số lần bị chặn, quản lý yêu cầu của trẻ (`Overview.jsx`, `ReportsAndAudit.jsx`, `ChildView.jsx`).
- **Lưu trữ 90 ngày & Quyền xóa dữ liệu:** `RetentionScheduler` chạy nền tự động dọn `events` > 90 ngày; nút **"Xóa toàn bộ dữ liệu của con tôi"** gọi `DELETE /reports/children/{id}/data` xóa trên server đồng thời gửi lệnh `wipe_cache` xóa SQLite cục bộ trên Agent.
- **Xuất báo cáo CSV (Nên có):** `GET /reports/export/csv` có chống CSV Formula Injection (`sanitize_csv_cell`).
- **Gợi ý nghỉ mắt 20-20-20 (Có thì tốt):** Hiện thực trong `agent/core/eye_break.py`.

### 2.4. F4 — Agent, Bảng điều khiển & Cấu hình từ xa
- Mô hình dữ liệu chuẩn `1 Parent : N Children : M Devices`.
- Đồng bộ chính sách trong ≤ 60 giây (Heartbeat) và lệnh khẩn (`lock`, `unlock`, `bonus_15m`, `pause_2h`, `wipe_cache`) qua WebSocket `< 5 giây`.
- Chính sách có số phiên bản tăng dần bất biến (`version`) và ký **Ed25519** (`policy_integrity.py` ↔ `agent/core/crypto.py`).
- Nhật ký kiểm toán (`audit_logs`) ghi rõ ai, lúc nào, từ IP nào, giá trị cũ/mới (mã hóa AES-GCM); `child-view` xem được nhật ký thay đổi của chính mình (ẩn IP).
- Chế độ **Tạm nghỉ 2 giờ (`pause_2h`)** có lưu bền vững `paused_until` trong SQLite và ghi log; quy trình gỡ cài đặt có xác thực mật khẩu phụ huynh (`agent/scripts/`).

### 2.5. F5 — Bảo mật & Quyền riêng tư
- **Xác thực phụ huynh:** Argon2id (`passlib`), mật khẩu ≥ 10 ký tự, khóa 15 phút sau 5 lần sai, giới hạn tần suất theo IP (`login_rate_limits` băm HMAC IP), hỗ trợ 2FA **TOTP** + 8 mã khôi phục dùng một lần.
- **Phiên & CSRF:** Cookie `HttpOnly`, `Secure`, `SameSite=Lax`, TTL 12 giờ, lưu hash trong SQLite, double-submit CSRF (`ogk_csrf` + `X-CSRF-Token`) + kiểm tra `Origin`.
- **Kênh truyền & Pinning:** Hỗ trợ TLS 1.2+ và ghim chứng chỉ (`verify_tls_pinning` SHA-256).
- **Định danh thiết bị:** Access token ngắn hạn (15 phút) + Refresh token rotation phát hiện tái sử dụng (`refresh_token_reused_at` tự thu hồi thiết bị).
- **Mã hóa tại nghỉ:** AES-256-GCM (`OGK_AES_GCM_KEY`, fail-closed) cho `children.name/age`, `events.subject`, `audit_logs.old_value/new_value`, `parents.totp_secret_encrypted`; Windows DPAPI cho token thiết bị trên Agent.
- **Phân quyền & Chống IDOR:** 3 vai trò (`parent`, `child-view`, `admin`) kiểm tra quyền sở hữu tại tầng truy vấn (`require_child_access`, `require_device_access`).

## CHƯƠNG 3. THIẾT KẾ KIẾN TRÚC, CƠ SỞ DỮ LIỆU, API CONTRACT & GIAO THỨC

### 3.1. Kiến trúc tổng thể & Trách nhiệm thành phần

![Kiến trúc mạng tổng thể OpenGuard Kids (M1)](evidence/diagrams/m1_architecture.svg)

| Thành phần | Thư mục | Trách nhiệm chính | Công nghệ |
|---|---|---|---|
| **Windows Agent Service** | `agent/` | Thực thi Policy, đếm screen-time (`MonotonicClock`), `ProcessController`, `LocalDNSProxy` (`127.0.0.1:53`), đệm SQLite offline | Python 3.11+, `psutil`, `pywin32`, `cryptography`, `websockets`, SQLite WAL |
| **Agent Tray & Guardy UI** | `agent/ui/` | Biểu tượng Tray bắt buộc (NT1), màn hình minh bạch cho trẻ, gửi yêu cầu NT3, popup giải thích NT4 | `pystray`, `tkinter` / Windows Toast |
| **Backend API Server** | `backend/` | Auth/RBAC/CSRF/TOTP, quản lý trẻ/thiết bị/policy/app-groups/reward-tasks, ký Ed25519, nhận events, đẩy lệnh WS `/ws/agent`, báo cáo & audit | FastAPI, SQLAlchemy 2.0, Alembic, SQLite WAL, Argon2id, AES-256-GCM |
| **Parent & Child Dashboard** | `dashboard/` | Quản trị từ xa responsive (máy tính & điện thoại): Lịch 7×48, Lọc App/Nhóm/Web, Báo cáo & Audit, Child View | React 18, Vite 5, Tailwind CSS |

### 3.2. Thiết kế Cơ sở dữ liệu (13 bảng SQLite WAL + Alembic Migrations)

| STT | Bảng CSDL | Vai trò chính | Khóa / Ràng buộc & Bảo mật nổi bật |
|---:|---|---|---|
| 1 | `parents` | Tài khoản phụ huynh / `child-view` / `admin` | `UNIQUE(email)`, Argon2id `password_hash`, `consent_accepted_at` (NĐ 13/2023), `totp_secret_encrypted` (AES-GCM), `failed_login_attempts` / `locked_until` |
| 2 | `sessions` | Phiên đăng nhập phía máy chủ | Token 32B lưu dạng SHA-256 hash, TTL 12 giờ, `csrf_token`, thu hồi tức thì khi logout |
| 3 | `login_rate_limits` | Chống brute-force đăng nhập theo IP | Lưu `ip_hash` (HMAC, không lưu IP plaintext), cửa sổ trượt 15 phút |
| 4 | `children` | Hồ sơ trẻ em (`1 Parent : N Children`) | FK `parent_id` CASCADE, `name_encrypted` & `age_encrypted` (AES-256-GCM), `bonus_today_min` |
| 5 | `devices` | Máy tính Windows đã ghép đôi (`1 Child : M Devices`) | `device_token_hash` (15p), `refresh_token_hash` + phát hiện tái sử dụng (`refresh_token_reused_at`), `is_locked`, `paused_until`, `applied_policy_version`, `pending_data_wipe_at` |
| 6 | `pairing_codes` | Mã ghép đôi một lần 8 ký tự | Lưu `code_hash` (HMAC-SHA256 + pepper), TTL 10 phút, tối đa 5 lần thử |
| 7 | `policies` | Chính sách bất biến đánh số phiên bản | `UNIQUE(child_id, version)`, partial unique index `uq_policies_active_per_child`, JSON lịch 7×48, `app_rules`, `blocked_web_categories`, `blocked_domains`, `allowed_domains`, `safe_search_enabled` |
| 8 | `app_groups` | Nhóm ngân sách ứng dụng tùy chỉnh (F1) | `daily_limit_min` (NULL = không giới hạn), `is_archived` |
| 9 | `app_group_items` | Thành viên ứng dụng trong nhóm | Hỗ trợ tên tiến trình (`steam.exe`) hoặc mã SHA-256 64 ký tự |
| 10 | `reward_tasks` | Nhiệm vụ thưởng thêm phút sử dụng (F1) | Trạng thái duyệt & `credited_at` chống cộng thưởng trùng lặp |
| 11 | `events` | Nhật ký sử dụng & thực thi tối thiểu (NT2) | `subject_encrypted` (AES-GCM) + `subject_blind_index` (HMAC để gom nhóm Top App/Domain), `UNIQUE(device_id, idempotency_key)`, tự xóa sau 90 ngày |
| 12 | `commands` | Hàng đợi lệnh từ xa khẩn cấp | `lock`, `unlock`, `pause_2h`, `bonus_15m`, `wipe_cache`, trạng thái `pending` / `acknowledged` / `expired` |
| 13 | `access_requests` & `audit_logs` | Yêu cầu của trẻ (NT3) & Nhật ký kiểm toán (NT5) | `audit_logs` bất biến, `old_value_encrypted` / `new_value_encrypted` (AES-GCM), ẩn IP khi `child-view` đọc |

### 3.3. Đặc tả API Contract & Ranh giới tin cậy (Trust Boundaries)

Hệ thống tách biệt tuyệt đối **2 ranh giới xác thực**:

| Nhóm API | Endpoint tiêu biểu | Cơ chế xác thực | Chức năng chính |
|---|---|---|---|
| **Parent Auth & 2FA** | `POST /auth/register`, `/auth/login`, `/auth/logout`, `/auth/2fa/enroll`, `/auth/2fa/verify`, `/auth/2fa/disable` | Cookie `ogk_session` + `X-CSRF-Token` + `Origin` | Đăng ký có đồng ý NĐ 13/2023, đăng nhập, quản lý 2FA TOTP & mã khôi phục |
| **Children, Devices & Pairing** | `CRUD /children`, `POST /pairing/generate`, `GET/DELETE /devices/{id}`, `POST /devices/{id}/commands` | Cookie + CSRF + Ownership check (anti-IDOR) | Quản lý hồ sơ trẻ, tạo mã ghép đôi 8 ký tự, gửi lệnh khẩn cấp (`lock`/`unlock`/`bonus_15m`/`pause_2h`) |
| **Policies, App Groups & Rewards** | `GET/POST/PATCH /children/{id}/policies`, `POST .../activate`, `/children/{id}/app-groups`, `/children/{id}/reward-tasks` | Cookie + CSRF + Ownership check | Tạo/cập nhật/kích hoạt chính sách bất biến, quản lý nhóm ngân sách & nhiệm vụ thưởng giờ |
| **Reports, Audit & Erasure** | `GET /reports/daily`, `/weekly`, `/top-apps`, `/top-domains`, `/blocked-count`, `/export/csv`, `/audit-logs`, `DELETE /reports/children/{id}/data` | Cookie + RBAC (`parent` / `child-view`) | Biểu đồ sử dụng, xuất CSV chống formula injection, nhật ký kiểm toán, xóa sạch dữ liệu server + queue `wipe_cache` |
| **Agent Enrollment & Sync** | `POST /pairing/verify`, `POST /pairing/refresh`, `POST /heartbeat`, `GET /api/agent/policy`, `GET /api/agent/app-groups` | `Authorization: Bearer <device_token>` (không dùng CSRF/Origin) | Ghép đôi thiết bị, làm mới token, heartbeat 60s, tải chính sách có chữ ký Ed25519 |
| **Agent Telemetry & Urgent WS** | `POST /events`, `POST /events/batch`, `POST /commands/{id}/ack`, `POST /access-requests`, `WS /ws/agent` | `Authorization: Bearer <device_token>` | Đồng bộ sự kiện chống trùng, nhận lệnh khẩn < 5s qua WebSocket + ACK |

### 3.4. Đặc tả Vòng đời & Giao thức (Bắt buộc theo Mục 4.3)
1. **Ghép đôi thiết bị (Enrollment):** Phụ huynh tạo mã 8 ký tự trên Dashboard (`POST /pairing/generate`, TTL 10 phút, tối đa 5 lần thử, băm HMAC). Agent gọi `POST /pairing/verify` nhận `device_id`, `access_token` (15 phút) và `refresh_token` lưu bảo vệ bằng Windows DPAPI. Đây là mốc xác nhận đồng ý theo Nghị định 13/2023.
2. **Nhịp tim (Heartbeat 60 giây — `POST /heartbeat`):** Agent gửi `Authorization: Bearer <access_token>` cùng `policy_version`; Backend trả `server_time` (UTC), `latest_policy_version`, trạng thái khóa/tạm nghỉ và `pending_commands`. Khi lệch version, Agent tải `GET /api/agent/policy`, xác minh SHA-256 + **Ed25519** rồi áp dụng ngay.
3. **Lệnh khẩn qua WebSocket (`WS /ws/agent`, < 5 giây) & Khắc phục lỗi 403:** Backend trả mã đóng chuẩn `4001` (`token_expired`) khi token hết hạn (thay vì để Starlette che thành HTTP 403); Agent tự làm mới token qua `on_auth_refresh` (tối đa 1 lần) rồi kết nối lại, đồng thời duy trì **Heartbeat Polling fallback** khi WS gián đoạn.
4. **Chế độ ngoại tuyến & Idempotency:** Khi mất mạng, Agent dùng `cached_policy` trong SQLite, đệm sự kiện kèm `idempotency_key` và đồng bộ hàng loạt (`POST /events/batch`) không trùng khi có mạng lại.
5. **Chính sách hết hạn ngoại tuyến (Bảo vệ lựa chọn khi vấn đáp):** Nhóm chọn **Fail-Closed trên `cached_policy` gần nhất đã ký Ed25519, KÈM NT6 Always-Allow**. Không chọn Fail-Open (vì trẻ chỉ cần rút dây mạng để né quota/chặn game offline) và không chọn khóa trắng máy (vì sẽ cản trở việc học offline và dịch vụ khẩn cấp 111).

## CHƯƠNG 4. HIỆN THỰC & KIỂM CHỨNG CÁC TÍNH NĂNG CỐT LÕI

### 4.1. Luồng DNS Proxy & Quản lý tên miền xuyên suốt
- **Backend:** `validate_domains_json` chuẩn hóa chữ thường, loại dấu chấm cuối FQDN, chặn trùng lặp (không phân biệt hoa/thường), từ chối port (`example.com:8080`), IPv4 trần (`192.168.1.1`), ký tự non-ASCII với HTTP 422. `blocked_domains` và `allowed_domains` nằm trong canonical JSON ký **Ed25519** đồng nhất giữa Backend và Agent.
- **Agent:** `DNSPolicyFilter` áp dụng thứ tự ưu tiên: `NT6 Allowlist` → `DoH Canary (NXDOMAIN)` / `DoH Endpoints` → `Parent Allowlist` → `Parent Blocklist` (domain & toàn bộ subdomain) → `6 Web Categories` → `SafeSearch VIP`.
- **Dashboard:** `Filtering.jsx` có 3 tab **Ứng dụng**, **Nhóm ngân sách**, **Trang web** (kèm badge số tên miền tùy chỉnh); chặn nhập nhầm tên miền web vào form Thêm ứng dụng (ngăn tạo `example.com.exe`); `ActivePolicyBanner.jsx` hiển thị số tên miền chặn và trạng thái đồng bộ `Đồng bộ vX` / `Chờ đồng bộ`.

### 4.2. Chặn ứng dụng, Quản lý Quota & Giao diện Minh bạch trên Windows 11 VM
- `ProcessController` phân biệt tường minh `mode="monitor"` (`dry_run=True`) và `mode="enforcement"` (`--enforce`).
- Khi ở chế độ Enforcement, `_default_terminate(pid)` kết thúc toàn bộ cây tiến trình con (`proc.children(recursive=True)`, bỏ qua `PROTECTED_PROCESSES` và PID Agent), chờ tối đa 2 giây rồi `kill()` nếu còn sót, chỉ trả `terminated=True` khi `not proc.is_running()`.
- Sự kiện `blocked_app` ghi đầy đủ `mode`, `terminated`, `error` và chống trùng lặp trong cửa sổ 30 giây theo đồng hồ đơn điệu.

![Thực nghiệm chặn ứng dụng chống đổi tên tệp theo mã băm SHA-256 trên máy ảo Windows 11 (mayTreCon): tệp đổi tên game_renamed_demo.exe (PID 9996) vẫn bị nhận diện và kết thúc với terminated=True](evidence/vm_lab/vm_m3_app_sha256.png)

![Giao diện Guardy Kid Companion minh bạch cho trẻ (NT1/NT3/NT4) chạy thực tế trên máy ảo Windows 11 (mayTreCon): hiển thị thời lượng còn lại 55/90 phút, nút Xin thêm giờ, Báo trang bị chặn nhầm và Ứng dụng này xem gì](evidence/vm_lab/vm_nt1_guardy_ui.png)

## CHƯƠNG 5. BẢO MẬT, QUYỀN RIÊNG TƯ & MÔ HÌNH MỐI ĐE DỌA

### 5.1. Kiểm kê dữ liệu cá nhân (`docs/PRIVACY.md`)

| Nhóm dữ liệu | Trường cụ thể | Mục đích | Thời hạn lưu | Người được xem |
|---|---|---|---|---|
| **Tài khoản & Phiên** | `parents.email`, `password_hash` (Argon2id), `consent_accepted_at`, `sessions`, `totp_secret_encrypted` | Xác thực, RBAC, 2FA, ghi nhận đồng ý NĐ 13/2023 | Phiên 12h; tài khoản đến khi xóa | Chính phụ huynh (secret/hash chỉ hệ thống) |
| **Hồ sơ trẻ & Thiết bị** | `children.name_encrypted`, `age_encrypted`, `devices.name`, `ip_address`, `applied_policy_version` | Định danh trẻ & máy tính, chẩn đoán kết nối | Đến khi gỡ thiết bị hoặc xóa trẻ | Phụ huynh sở hữu (`child-view` ẩn IP) |
| **Chính sách & Ngân sách** | `policies.*`, `app_groups.*`, `reward_tasks.*` | Thực thi lịch 7×48, quota, lọc app/web, thưởng giờ | Đến khi xóa trẻ | Phụ huynh, `child-view` (đọc), Agent |
| **Nhật ký hoạt động (NT2)** | `events.ts`, `type`, `subject_encrypted` (bare app/domain), `duration_sec`, `policy_id` | Thống kê thời lượng, top app/domain, số lần chặn | **Tự xóa sau 90 ngày** hoặc xóa ngay khi yêu cầu | Phụ huynh sở hữu & `child-view` (trẻ đó) |
| **Yêu cầu & Kiểm toán** | `access_requests.*`, `audit_logs.*` (`old/new_value_encrypted`) | Tiếng nói của trẻ (NT3) & minh bạch thay đổi luật (NT5) | Kiểm toán bất biến (không lưu PII sau xóa) | Phụ huynh & `child-view` (ẩn IP/secret) |
| **Cache cục bộ Agent** | SQLite `openguard-agent.sqlite3`, DPAPI token, `dns_backup.json` | Chạy ngoại tuyến, bảo vệ token, khôi phục DNS khi crash | Xóa ngay khi nhận `wipe_cache` / gỡ cài đặt | Chỉ `SYSTEM`/Administrators (`harden-acl.ps1`) |

**Dữ liệu tuyệt đối KHÔNG thu thập:** URL đầy đủ/query string, tiêu đề cửa sổ/tab trình duyệt, keystroke/clipboard/mật khẩu, ảnh chụp màn hình/webcam/microphone, tin nhắn/email/nội dung tài liệu.

### 5.2. Phiên bản Quyền riêng tư dành cho trẻ đọc — "Ứng dụng này ghi nhận gì về em?" (NT1 / NT5)
> Chào em! **OpenGuard Kids (bạn Guardy)** là người bạn đồng hành giúp em học tập và giải trí an toàn trên máy tính — **không phải phần mềm theo dõi lén**.
> - **Bạn Guardy CÓ ghi nhận:** Tên ứng dụng em mở (`scratch.exe`, `chrome.exe`), số phút sử dụng, tên trang web chính (`vio.edu.vn`, `youtube.com`) và lời nhắn em gửi ba mẹ khi bấm **"Xin thêm giờ"** hoặc **"Em nghĩ trang này bị chặn nhầm"**.
> - **Bạn Guardy KHÔNG BAO GIỜ ghi nhận:** Ảnh chụp màn hình, video/âm thanh, tin nhắn, bài làm, mật khẩu hay tiêu đề từng tab em mở. Biểu tượng Guardy luôn hiện rõ trên khay hệ thống.
> - **Quyền của em:** Em luôn xem được cùng một báo cáo với ba mẹ, được gửi yêu cầu cho ba mẹ, và các trang học tập (`*.edu.vn`) cùng Tổng đài bảo vệ trẻ em **111** (`tongdai111.vn`) luôn được mở. Dữ liệu tự động xóa sau 90 ngày.

### 5.3. Mô hình mối đe dọa STRIDE (`docs/THREATMODEL.md`)

| STT | Kịch bản đe dọa (STRIDE) | Mô tả nguy cơ | Biện pháp kiểm soát đã hiện thực | Rủi ro còn lại |
|---:|---|---|---|---|
| 1 | **Spoofing — Brute-force tài khoản phụ huynh** | Kẻ tấn công dò mật khẩu đăng nhập | Argon2id (≥10 ký tự), khóa 15p sau 5 lần sai, IP rate limit băm HMAC, hỗ trợ 2FA TOTP | Thấp |
| 2 | **Spoofing — Đánh cắp phiên / CSRF** | Giả mạo yêu cầu từ trình duyệt phụ huynh | Cookie `HttpOnly/Secure/SameSite=Lax` (12h) + double-submit `X-CSRF-Token` + kiểm tra `Origin` | Thấp |
| 3 | **Tampering — Sửa đổi chính sách** | Sửa file policy local hoặc trên đường truyền | Chữ ký số **Ed25519** + SHA-256 (fail-closed ở production) + TLS Certificate Pinning | Thấp |
| 4 | **Tampering — Replay Refresh Token** | Tái sử dụng refresh token cũ của thiết bị bị đánh cắp | Rotation token 15p + lưu `refresh_token_previous_hash`, tự thu hồi thiết bị khi phát hiện replay | Rất thấp |
| 5 | **Chính trẻ là người tấn công (Lùi đồng hồ / Đổi tên app)** | Trẻ lùi giờ Windows để tăng quota hoặc đổi tên `notepad.exe` → `game.exe` | `MonotonicClock` + neo `server_time` (ngưỡng 30s); chặn app theo mã băm **SHA-256** | Thấp |
| 6 | **Chính trẻ là người tấn công (Vượt lọc DNS / Tắt Agent)** | Trẻ đổi DNS `8.8.8.8`, bật DoH, hoặc dùng Task Manager tắt Agent | Chặn `DOH_ENDPOINT_DOMAINS` + canary `use-application-dns.net` NXDOMAIN, Firewall WFP User-mode, `harden-acl.ps1`, Windows Service recovery | Trung bình nếu trẻ có quyền Admin (khuyến nghị Standard User) |
| 7 | **Lạm dụng theo dõi người lớn (Anti-Stalkerware)** | Biến sản phẩm thành phần mềm theo dõi lén người trưởng thành | Cấm stealth mode (Tray UI bắt buộc fail-closed NT1), không thu thập URL/keystroke/screenshot/GPS (NT2), minh bạch `child-view` (NT5), audit log bất biến | Cần kết hợp quy định pháp lý & đồng thuận |
| 8 | **Information Disclosure — IDOR & Lộ CSDL** | Phụ huynh A truy cập dữ liệu trẻ của Phụ huynh B hoặc đọc trộm SQLite | `require_child_access`/`require_device_access` chống IDOR tầng query; mã hóa **AES-256-GCM** cho PII & `events.subject`; tự xóa sau 90 ngày | Thấp |
| 9 | **Repudiation — Chối bỏ thay đổi luật** | Thay đổi chính sách/lệnh khóa không để lại dấu vết | Bảng `audit_logs` bất biến ghi actor, action, timestamp, IP, old/new value (AES-GCM) | Rất thấp |
| 10 | **Elevation of Privilege — Tiêm công thức CSV / SQLi** | Chèn công thức Excel vào tên thiết bị/sự kiện hoặc SQL Injection | SQLAlchemy ORM parameterized queries + `sanitize_csv_cell()` chống CSV Formula Injection + Pydantic `extra="forbid"` | Rất thấp |

### 5.4. Checklist xác minh OWASP ASVS v4.0 (`docs/THREATMODEL.md`)

| Mã ASVS | Yêu cầu kiểm soát | Hiện thực trong OpenGuard Kids | Kết quả |
|---|---|---|---|
| **V2.1.1 / V2.4.1** | Mật khẩu ≥ 10 ký tự & băm Argon2id | `backend/app/services/auth.py` (Argon2id via `passlib`) | **PASS** |
| **V2.2.1** | Chống brute-force & giới hạn tần suất theo IP | Khóa 15p sau 5 lần sai + `login_rate_limits` (HMAC IP) | **PASS** |
| **V2.7.1 / V2.8.1** | Xác thực 2 yếu tố TOTP & mã khôi phục an toàn | `totp_secret_encrypted` (AES-GCM) + 8 recovery codes băm HMAC | **PASS** |
| **V3.2.1 / V3.3.1** | Phiên ngẫu nhiên phía máy chủ & thu hồi khi đăng xuất | Token 32B lưu SHA-256 trong `sessions` (12h), hủy tức thì khi logout | **PASS** |
| **V3.4.1–V3.4.3** | Cờ bảo mật Cookie (`HttpOnly`, `Secure`, `SameSite=Lax`) | Thiết lập bắt buộc trên `ogk_session` trong `backend/app/api/auth.py` | **PASS** |
| **V4.1.3 / V4.2.1** | Kiểm tra quyền sở hữu đối tượng (chống IDOR) & RBAC | `require_child_access`, `require_device_access`, `require_roles` | **PASS** |
| **V4.2.2** | Chống CSRF cho mọi thao tác ghi | Double-submit cookie (`ogk_csrf` + `X-CSRF-Token`) + `Origin` check | **PASS** |
| **V5.1.3 / V5.3.4** | Xác thực đầu vào chặt & chống SQLi / CSV Injection | Pydantic `extra="forbid"`, ORM parameterized query, `sanitize_csv_cell` | **PASS** |
| **V6.2.1 / V6.4.1** | Mã hóa xác thực tại nghỉ & quản lý khóa không hardcode | AES-256-GCM (`OGK_AES_GCM_KEY`, fail-closed) + Windows DPAPI | **PASS** |
| **V6.2.5 / V9.2.1** | Toàn vẹn chính sách bất đối xứng & TLS 1.2+ Pinning | Ed25519 signing/verify + `verify_tls_pinning()` | **PASS** |
| **V7.1.1 / V7.2.2** | Không ghi secret vào log & nhật ký kiểm toán bất biến | Structured logging ẩn token; `audit_logs` bất biến | **PASS** |
| **V8.3.4** | Tối thiểu hóa dữ liệu & quyền xóa dữ liệu (90 ngày) | NT2 schema + `RetentionScheduler` + `DELETE /reports/children/{id}/data` | **PASS** |

## CHƯƠNG 6. KIỂM THỬ TOÀN HỆ THỐNG & BỘ 60 TÊN MIỀN AN TOÀN

### 6.1. Kết quả kiểm thử tự động toàn hệ thống

| Phân hệ | Lệnh kiểm thử | Passed | Failed | Skipped | Bằng chứng |
|---|---|---:|---:|---:|---|
| **Windows Agent (`agent/`)** | `pytest agent/tests -q` | **342** | **0** | **2** | `docs/evidence/*_acceptance.log` |
| **Backend API (`backend/`)** | `pytest backend/tests -q` | **583** | **0** | **0** | Gồm `alembic upgrade head` SQLite sạch |
| **Parent Dashboard (`dashboard/`)** | `node --test dashboard/tests/*.mjs` + `vite build` | **32** | **0** | **0** | Mock + Real API Mode; `vite build` 0 lỗi |
| **Tổng cộng** | — | **957** | **0** | **2** | Vượt xa yêu cầu tối thiểu 15 unit / 5 integration |

### 6.2. Kiểm chứng Bộ 60 tên miền công khai an toàn (Phụ lục Trang 11)
Bài kiểm thử `test_hcmus_safe_60_domain_corpus_and_doh_canary` (tuyệt đối không dùng tên miền nội dung người lớn thật):
- **20/20 tên miền Giáo dục & NT6 (`*.edu.vn`, `*.gov.vn`, `tongdai111.vn`, `sosvietnam.org`...):** Được phép (**0% dương tính giả**).
- **5/5 điểm cuối DoH + Canary (`use-application-dns.net`):** Bị chặn 100%; `use-application-dns.net` trả chuẩn **NXDOMAIN (`RCODE=3`)** ngay cả ở chế độ sinkhole.
- **25+ tên miền mô phỏng trung tính (`sim-blocked-01.example`..`10`), mạng xã hội, trò chơi & subdomain:** Bị chặn **100%** (vượt chuẩn ≥ 95%).

## CHƯƠNG 7 (PHỤ LỤC KỸ THUẬT MẠNG TRỌNG TÂM). M1 – M6

### 7.1. M1 — Sơ đồ luồng gói tin & Bằng chứng bắt gói tin thực tế
Luồng xử lý truy vấn DNS: **Browser/App → Windows Stub Resolver → Agent Local DNS Proxy (`127.0.0.1:53`) → `DNSPolicyFilter` → DNS Response**.

![Luồng gói tin DNS: Domain được phép vs Domain bị chặn](evidence/diagrams/m1_dns_flow.svg)

Kết quả bắt gói tin UDP DNS thực tế từ `LocalDNSProxy` (`tools/acceptance/capture_dns_pcap.py`, lưu tại `docs/evidence/m1_dns_proxy_real_capture.pcap` — mở trực tiếp bằng Wireshark với Display Filter `dns` — và `docs/evidence/m1_dns_packet_trace.txt`):

| Kịch bản | QNAME | TXID | RCODE | IPv4 trả về | RTT (ms) | Event ghi nhận |
|---|---|---|---|---|---:|---|
| Allowed (NT6 Education) | `vio.edu.vn` | `0x1001` | `0 (NOERROR)` | `103.160.85.94`, ... (6 IP từ `1.1.1.1`) | `85.741` | `domain_query` (`nt6_allowlist`) |
| Blocked (Custom Domain) | `example.com` | `0x1002` | `3 (NXDOMAIN)` | `[]` | `0.322` | `blocked_domain` (`blocked_domain_rule`) |
| Blocked (Subdomain) | `sub.example.com` | `0x1003` | `3 (NXDOMAIN)` | `[]` | `0.234` | `blocked_domain` (`blocked_domain_rule`) |
| Blocked (DoH Canary) | `use-application-dns.net` | `0x1004` | `3 (NXDOMAIN)` | `[]` | `0.216` | `blocked_domain` (`doh_canary`) |

![Thực nghiệm LocalDNSProxy trực tiếp trên máy ảo Windows 11 (mayTreCon): cho phép vio.edu.vn (RCODE=0 NOERROR, IPv4 thực 103.160.85.x) và chặn example.com, sub.example.com, dns.google (RCODE=3 NXDOMAIN)](evidence/vm_lab/vm_m1_dns_live.png)

### 7.2. M2 — So sánh 4 phương án chặn theo 5 tiêu chí

| Tiêu chí | Hosts file | Local DNS Proxy (`127.0.0.1:53` — **Chọn**) | HTTP(S) Proxy (MITM) | WFP (Firewall / Kernel) |
|---|---|---|---|---|
| **Accuracy** | Thấp (không hỗ trợ subdomain tự động) | Cao ở mức domain & toàn bộ subdomain, NT6, SafeSearch | Rất cao (lọc tới đường dẫn URL) | Rất cao ở mức IP/Port/Process |
| **HTTPS Blocking** | Chặn tầng DNS trước TLS | Chặn tầng DNS trước TLS, không phá TLS pinning, chuẩn NT2 | Phải cài Root CA giải mã TLS → vi phạm NT2, phá pinning/QUIC | User-mode chặn port 443/853 theo IP; lọc nội dung cần kernel `.sys` |
| **Implementation Cost** | Rất thấp | Trung bình (User-mode Python async UDP RFC 1035) | Rất cao (quản lý Root CA, cert động, HSTS/QUIC) | User-mode: Thấp–TB; Kernel `.sys`: Rất cao (EV/WHQL signing) |
| **Bypass Resistance** | Thấp | Trung bình–Cao khi kết hợp khóa DoH + Firewall WFP User-mode | Trung bình (pinning/QUIC/VPN vẫn né được) | Cao nhất ở tầng OS/Firewall |
| **Performance Impact** | Thấp (chậm nếu file lớn) | Rất thấp (~8–10 ms forward; **0.34 ms** khi chặn; RAM 45.9 MB) | Cao (CPU giải mã TLS toàn bộ lưu lượng) | Thấp (nhưng kernel driver sai gây BSOD) |

**Kết luận M2:** Chọn **Local DNS Proxy + User-mode WFP Firewall (`harden-firewall-dns.ps1`) + Enterprise DoH Policy (`vm-dns-hardening.ps1`)** nhằm cân bằng tối ưu giữa độ chính xác tên miền/subdomain, hiệu năng rất nhẹ, an toàn User-mode và tuân thủ tuyệt đối NT2.

### 7.3. M3 — Phân tích 9 kỹ thuật vượt rào (Bypass Analysis)

| STT | Kỹ thuật vượt rào | Cơ chế phòng thủ trong OpenGuard Kids | Kết quả & Rủi ro còn lại | Trạng thái |
|---:|---|---|---|---|
| 1 | **Manual DNS** | `check_adapter_dns_status()` phát hiện tamper + `harden-firewall-dns.ps1` chặn trình duyệt ra UDP/TCP 53 trực tiếp | Unit test PASS. Rủi ro: trẻ có quyền Admin vẫn đổi được firewall/DNS. | **PARTIAL** (VM Lab) |
| 2 | **DNS-over-HTTPS (DoH)** | Chặn `DOH_ENDPOINT_DOMAINS`, trả **NXDOMAIN** cho `use-application-dns.net`, `vm-dns-hardening.ps1`, firewall chặn IP DoH 443 | Unit test & PCAP PASS (5/5 DoH + canary NXDOMAIN). Rủi ro: DoH tư nhân lạ. | **PARTIAL** (VM Lab) |
| 3 | **DNS-over-TLS (DoT)** | `harden-firewall-dns.ps1` chặn outbound TCP/UDP 853 cho trình duyệt | Script firewall verified. Rủi ro: app ngoài danh sách trình duyệt dùng 853. | **PARTIAL** (VM Lab) |
| 4 | **Public VPN / Proxy** | Chặn app VPN bằng `ProcessController` (tên + SHA-256) và chặn tên miền tải VPN | App block PASS. Rủi ro: VPN/extension mới chưa nằm trong rule. | **PARTIAL** (VM Lab) |
| 5 | **Direct IP Access** | Giới hạn cố hữu tầng DNS; đa số web hiện đại dùng HTTPS SNI/CDN nên lỗi cert khi truy cập IP trần | Đã ghi nhận giới hạn trong `WFP_AND_HTTPS_PROXY_ASSESSMENT.md`. | **PASS** (Phân tích) |
| 6 | **Windows Safe Mode** | Cài dạng Windows Service + ACL (`harden-acl.ps1`); khuyến nghị khóa BIOS/BitLocker | Safe Mode chỉ nạp dịch vụ lõi Windows → cần bảo vệ vật lý/Admin. | **PENDING (VM Lab)** |
| 7 | **USB Boot / Live OS** | Ngoài phạm vi OS; khuyến nghị bật Secure Boot + mật khẩu UEFI, tắt USB Boot | Phần mềm tầng OS không chặn được khởi động từ thiết bị ngoài. | **PENDING (Hardware)** |
| 8 | **Alternate Windows Account** | Chạy Windows Service dưới `SYSTEM` áp dụng chung toàn máy và toàn adapter DNS | Code Windows Service có test. Chạy user-mode EXE không bao phủ user khác. | **PARTIAL** (VM Lab) |
| 9 | **Agent Process Termination** | `PROTECTED_PROCESSES` bảo vệ PID Agent, Windows Service auto-recovery, `harden-acl.ps1`, tài khoản trẻ là Standard User | Unit test PASS. Rủi ro: tài khoản có quyền Admin vẫn chạy được `sc stop`. | **PARTIAL** (VM Lab) |

### 7.4. M4 — Kết quả đo hiệu năng thực nghiệm (`n = 35` mẫu/phép đo)
Nguồn dữ liệu thô: `docs/evidence/benchmark_dns.csv`, `benchmark_agent.csv`, `benchmark_policy_propagation.csv`, `benchmark_summary.json` (Windows 11, 16 cores, Python 3.15.0, Upstream `1.1.1.1`).

| Hạng mục đo (n = 35 mẫu) | Min | Mean | p50 | p95 | Max |
|---|---:|---:|---:|---:|---:|
| **DNS Direct — Không Agent (`example.org`, ms)** | 32.332 | 76.644 | 93.866 | 107.757 | 115.060 |
| **DNS Có Agent Proxy — Allowed (`example.org`, ms)** | 43.192 | 87.319 | 101.925 | 105.253 | 140.393 |
| **DNS Có Agent Proxy — Blocked NXDOMAIN (`example.com`, ms)** | 0.243 | 0.370 | 0.339 | 0.541 | 0.609 |
| **Agent CPU Idle (%)** | 0.00 | 0.87 | 0.00 | 0.00 | 30.40 |
| **Agent CPU Active Burst (2.000 lượt lọc/mẫu, %)** | 42.10 | 70.81 | 71.40 | 82.13 | 91.80 |
| **Agent RAM Idle / Active (RSS, MB)** | 45.86 | 45.86 | 45.86 | 45.86 | 45.86 |
| **Policy Ed25519 Sign → Verify → DNS Apply (ms)** | 0.224 | 0.447 | 0.254 | 0.559 | 5.792 |

### 7.5. M5 — Khả năng chịu lỗi & M6 — Đồng bộ thời gian
- **M5 (Fault Tolerance — `fault_tolerance_acceptance.log`):** Cả 3 kịch bản (Mất mạng, Backend ngừng hoạt động/WS lỗi, Agent bị kết thúc/khởi động lại) đều đạt **PASS** qua integration test với **0 sự kiện bị mất** (SQLite WAL outbox + `idempotency_key` + `cached_policy` + `dns_backup.json` recovery < 2 giây).
- **M6 (Time Synchronization — `time_sync_acceptance.log`, 14/14 PASS):** `MonotonicClock` dùng `time.monotonic()` neo theo `server_time` (UTC) từ Heartbeat, ngưỡng cảnh báo lệch đồng hồ `30 giây`; kiểm chứng miễn nhiễm hoàn toàn khi lùi đồng hồ (-2h/-3h), tăng đồng hồ (+3h), lệch múi giờ và reboot.

## CHƯƠNG 8. NHẬT KÝ SỬ DỤNG AI TRONG QUÁ TRÌNH TẠO PHẦN MỀM

Nhóm sử dụng công cụ AI với vai trò **trợ lý kỹ thuật** (phân tích kiến trúc, rà soát lỗi, viết kiểm thử tự động và chuẩn hóa tài liệu), không chia sẻ secret/mật khẩu/dữ liệu cá nhân, không chấp nhận mã nguồn vi phạm NT1–NT6, và chạy thực tế toàn bộ kiểm thử/benchmark để xác minh:

| Giai đoạn | Vai trò hỗ trợ của AI | Cách nhóm xác minh thực tế |
|---|---|---|
| **Kiểm toán toàn hệ thống** | Rà soát Backend, Agent, Dashboard đối chiếu đặc tả HCMUS & `API_CONTRACT.md` | Đọc trực tiếp mã nguồn, kiểm tra bằng Graphify & chạy test nền |
| **Sửa WebSocket 403 & Polling** | Xác định pre-accept close che mã `4001` thành HTTP 403; bổ sung `on_auth_refresh` + mã `4001` | Chạy `pytest backend/tests/test_completion_domain_ws.py` & `agent/tests/test_ws_agent_client.py` (PASS 100%) |
| **DNS Proxy, DoH Canary & Domain UI** | Bổ sung `use-application-dns.net` trả NXDOMAIN, siết validate domain, ngăn lỗi `example.com.exe` trên Dashboard | Chạy bộ 60 tên miền an toàn (0% FP giáo dục, 100% chặn DoH/canary/mô phỏng), `dashboard.real.test.mjs`, `vite build` |
| **App Blocking & Quota** | Kết thúc cây tiến trình con (`children(recursive=True)`), tách `monitor`/`enforcement`, chống spam `blocked_app` 30s | Chạy `pytest agent/tests` (342 PASS, 0 FAIL) |
| **Benchmark M4, PCAP M1 & Báo cáo** | Viết `benchmark_runner.py`, `capture_dns_pcap.py`, bộ `tools/acceptance/*.ps1` và xuất báo cáo Word/PDF | Chạy trực tiếp 35 mẫu/phép đo, thu tệp `.pcap` thật, đối chiếu CSV/JSON/log trong `docs/evidence/` |

## CHƯƠNG 9. HƯỚNG DẪN CÀI ĐẶT NHANH (15 PHÚT) & KẾT LUẬN

```powershell
# 1. Clone dự án & cài đặt môi trường Python
git clone https://github.com/tuanholmestar/OpenGuardKid.git
cd OpenGuardKid
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend/requirements.txt -r agent/requirements.txt

# 2. Khởi tạo CSDL Backend & chạy Server
.\.venv\Scripts\python.exe -m alembic -c backend/alembic.ini upgrade head
.\.venv\Scripts\python.exe -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000

# 3. Chạy Dashboard (Terminal 2)
cd dashboard; npm install; npm run dev

# 4. Chạy Windows Agent (Terminal 3 - chạy PowerShell Admin trên VM để bật DNS Proxy cổng 53)
.\.venv\Scripts\python.exe -m agent.main --pair <MA_GHEP_DOI_8_KY_TU>
.\.venv\Scripts\python.exe -m agent.main --run --enforce --enable-dns-proxy --configure-system-dns

# 5. Chạy toàn bộ bộ kiểm thử & benchmark nghiệm thu tự động
.\tools\acceptance\collect_evidence.ps1
```

**Kết luận:** OpenGuard Kids đã hoàn thiện đầy đủ toàn bộ các hạng mục **BẮT BUỘC**, **NÊN CÓ** và **CÓ THÌ TỐT** của đồ án (LO1–LO6, NT1–NT6, F1–F5, M1–M6) với **957/957 bài kiểm thử khả dụng PASS** (0 FAIL), dữ liệu benchmark M4 (35 mẫu) và tệp bắt gói tin DNS `.pcap` thực tế lưu đầy đủ trong `docs/evidence/`.
