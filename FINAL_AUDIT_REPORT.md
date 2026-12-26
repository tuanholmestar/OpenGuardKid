# FINAL_AUDIT_REPORT — OPENGUARD KIDS

**Dự án:** OpenGuard Kids — Hỗ trợ quản lý việc sử dụng máy tính của trẻ em  
**Repository:** https://github.com/tuanholmestar/OpenGuardKid.git  
**Branch kiểm toán:** `develop` (origin/develop)  
**Worktree kiểm toán:** `C:\danh cho code\DoAnMMT\OpenGuardKid-final-audit` (detached, không commit, không push)  
**SHA kiểm toán:** `66e52bfcebe75717de29f98e217687c1569a2fde` — trùng `origin/develop`  
**Người kiểm toán:** Kilo (Senior SE / System Architect / Security Reviewer / QA Lead)  
**Thời gian:** 2026-12-26  
**Môi trường chạy test:** Windows (win32), Python 3.15, Node.js (npm), SQLite (backend/agent), Vite (dashboard)  

---

## A. Executive Summary

- Code `origin/develop` được đồng bộ sạch vào worktree detached `66e52bf`; working tree ban đầu không bị xâm động, không có thay tracked file.
- Backend: **430 passed, 0 failed** (pytest). Agent: **209 passed, 2 skipped**. Dashboard: **24 passed, 0 failed** (sau `npm install`); `vite build` OK.
- Sản phẩm đã triển khai phần lớn khung kỹ thuật (FastAPI backend, agent Python có service/tray/DNS proxy/process controller, React dashboard) và bộ test tự động giàu (600+ test). Các luồng chính (pairing → heartbeat → policy → event → command → ACK) có code và được test coverage tốt.
- Tuy nhiên, còn **nhiều mục bắt buộc của đề bài chưa có bằng chứng thực tế hoặc chưa đủ mức**: báo cáo chính (`BaoCao.docx`), báo cáo kỹ thuật mạng M1–M6 (`BaoCaoKyThuatMang.pdf`), video demo, `README.md` cài 15 phút, bảng phân loại ≥200 mục, bộ 50 domain thử nghiệm an toàn, và kiểm thử thực tế trên Windows (Wireshark/tcpdump, hiệu năng M4, chịu lỗi M5) chưa được nộp/chứng minh.
- Dashboard mặc định chạy ở **Mock Mode** (`VITE_USE_MOCK ?? 'true'`); 통합 thực tế chỉ hoạt động khi thiết lập `VITE_USE_MOCK=false` và backend chạy. Đây là rủi ro tích hợp cao cho buổi demo/nghiệm thu.

**Kết luận sẵn sàng nghiệm thu:** CHƯA ĐỦ. Cần giải quyết các blocker P0 trước khi demo.

---

## B. Git Verification

| Mục | Giá trị |
|-----|---------|
| Repo gốc | `C:\danh cho code\DoAnMMT\OpenGuardKid` (branch `develop`, SHA `70bdabe`, working tree BỌN — có thay tracked + untracked, KHÔNG pull trực tiếp) |
| Remote | `origin` → https://github.com/tuanholmestar/OpenGuardKid.git (fetch + push) |
| Thao tác Git | `git fetch origin --prune` (thành công); `git worktree add --detach <audit> origin/develop` |
| SHA origin/develop | `66e52bfcebe75717de29f98e217687c1569a2fde` — "fix(web): resolve 17 QA bugs across dashboard and real-mode backend endpoints" |
| SHA worktree HEAD | `66e52bfcebe75717de29f98e217687c1569a2fde` (TRÙNG origin/develop) |
| Trạng thái worktree | Sạch (`git status --short` rỗng), không có tracked file bị thay |
| Commit mới nhất develop | `66e52bf` (1 commit so với trạng thái audit) |
| Branch được kiểm toán | `develop` (detached HEAD tại worktree); branch cục bộ gốc `develop` không bị thay |
| Không bypass commit mới | Fetch đã lấy toàn bộ remote; worktree tạo từ đúng `origin/develop`, không bỏ sót commit |

**Ghi chú:** Thao tác Git chỉ bao gồm `fetch --prune` + `worktree add --detach`. Không reset, không clean, không stash, không checkout đè, không commit, không push. Working tree gốc giữ nguyên toàn bộ dữ liệu (bao gồm `node_modules`, `.env`, `backend/data` chưa tracked).

---

## C. Feature Compliance Matrix

Mã trạng thái: PASS (có code + bằng chứng kiểm thử), PARTIAL (triển khai một phần), FAIL (không đáp ứng/lỗi), NOT VERIFIED (có code chưa chứng minh), MISSING (chưa tìm thấy triển khai).

| ID | Yêu cầu đề bài | Mức độ | File/line thực hiện | Test/evidence | Trạng thái | Ghi chú |
|----|----------------|--------|---------------------|---------------|------------|---------|
| F1.1 | Hạn mức ngày thường/cuối tuần, cấu hình riêng | BẮT BUỘC | `agent/core/policy.py:228` `quota_for`; `backend/scripts/seed_demo.py:411` | agent tests + backend tests | PASS | Có weekday/weekend quota; seed demo 90/150 phút |
| F1.2 | Lịch tuần 7×48 độ phân giải 30 phút | BẮT BUỘC | `agent/core/policy.py:233` `is_allowed_at`; SLOTS_PER_DAY=48 | agent tests | PASS | Ma trận 7×48 được validate |
| F1.3 | Đếm thời gian thực; không tính máy khóa/idle >5p | BẮT BUỘC | `agent/service/agent_service.py:728` `_record_elapsed_usage`; `core/activity.py` | agent tests | PARTIAL | Có code; chưa có bằng chứng đo sai số ±30s/giờ thực tế |
| F1.4 | Cảnh báo 10/5/1 phút; grace 60s | BẮT BUỘC | `agent/core/policy.py:15` WARNINGS_MINUTES; `:16` GRACE_PERIOD=60; `agent/service/agent_service.py:793` | agent tests | PARTIAL | Có code; chưa chứng minh demo thực |
| F1.5 | Chống chỉnh lùi đồng hồ hệ thống | BẮT BUỘC | `agent/core/policy.py` dùng `datetime.now(timezone.utc)`; không rõ dùng monotonic clock rõ ràng | — | NOT VERIFIED | Khối code chưa thấy gọi `time.monotonic` rõ ràng; đề bài bắt buộc monotonic clock |
| F2.1 | Allowlist/blocklist theo tên tiến trình + SHA-256 | BẮT BUỘC | `agent/core/process_controller.py:95` `_compute_file_sha256`; `:183` `_match_app_rule` | agent tests | PASS | Khớp tên và SHA-256; đổi tên exe vẫn nhận dạng qua hash |
| F2.2 | Khi chặn → kết thúc tiến trình + hiển thị lý do | BẮT BUỘC | `agent/core/process_controller.py:161` `_default_terminate`; `agent/service/agent_service.py:873` log `blocked_app` + notifier | agent tests | PARTIAL | Có code terminate + lý do; tray hiển thị lý do chưa chứng minh thực tế trên Windows |
| F2.3 | DNS proxy bind 127.0.0.1:53, xử lý query/response đúng | BẮT BUỘC | `agent/core/dns_proxy.py:620` `LocalDNSProxy`; `:654` `start` bind UDP | agent tests (test_dns_proxy) | PASS | RFC 1035 parsing/response; unit test済 |
| F2.4 | Chặn domain + subdomain | BẮT BUỘC | `agent/core/dns_proxy.py:129` `domain_matches` (endswith ".rule") | agent tests | PASS | Hỗ trợ subdomain |
| F2.5 | IPv4/IPv6 (A/AAAA) | BẮT BUỘC | `agent/core/dns_proxy.py:30` QTYPE_A/QTYPE_AAAA; `:226` sinkhole 0.0.0.0/:: | agent tests | PARTIAL | Có code; chưa thử nghiệm thực tế |
| F2.6 | Bảo vệ NT6 allowlist (giáo dục, 111, SOS) | BẮT BUỘC | `agent/core/dns_proxy.py:35` NT6_MANDATORY_ALLOWLIST; `:295` ưu tiên cao nhất | agent tests | PASS | NT6 không thể bị chặn bằng category/blocklist |
| F2.7 | SafeSearch enforcement | NÊN CÓ | `agent/core/dns_proxy.py:100` SAFESEARCH_A_RECORDS; `:320` action safesearch | agent tests | PARTIAL | Có bản ghi; chưa chứng minh bằng nslookup/trình duyệt thực |
| F2.8 | Cache và xử lý lỗi upstream DNS | NÊN CÓ | `agent/core/dns_proxy.py:674` `_forward_upstream` + try/except OSError | agent tests | PARTIAL | Có xử lý lỗi upstream; chưa có bằng chứng cache/latency |
| F2.9 | Log metadata domain, không lưu URL đầy đủ | BẮT BUỘC (NT2) | `agent/core/dns_proxy.py:114` `sanitize_domain` (loại scheme/path/query); `:716` event subject=domain | agent tests | PASS | Chỉ lưu domain cấp hai/tên miền, không URL đầy đủ |
| F2.10 | DNS proxy khởi chạy cùng Agent Service | BẮT BUỘC | `agent/main.py:230` `--enable-dns-proxy`; `agent/service/agent_service.py` | agent tests | PARTIAL | Có cờ CLI; chưa chứng minh chạy kèm service trên Windows 10/11 |
| F2.11 | Cấu hình DNS Windows thiết lập & khôi phục an toàn | BẮT BUỘC | `agent/core/dns_proxy.py:720` `WindowsDNSConfigurator` (backup/restore/netsh) | agent tests | PARTIAL | Code có backup/restore; chưa chạy thử thật trên Windows adapter |
| F3.1 | Lược đồ sự kiện 7 trường: ts, device_id, child_id, type, subject, duration_sec, policy_id | BẮT BUỘC | `backend/app/models/event.py`; `backend/app/api/events.py` | backend tests | PASS | Schema F3 tuân thủ |
| F3.2 | Các type sự kiện hợp lệ (9 loại) | BẮT BUỘC | `backend/app/models/event.py`; validated trong API | backend tests | PASS | Có enum/validation |
| F3.3 | Không lưu URL đầy đủ/tiêu đề cửa sổ/nội dung riêng tư | BẮT BUỘC (NT2) | `agent/core/dns_proxy.py:114` sanitize; `agent/service/agent_service.py:271` `record_dns_event` subject=domain | agent/backend tests | PASS | Code chỉ lưu domain |
| F3.4 | Idempotency key chống ghi trùng | BẮT BUỘC | `backend/app/api/events.py` idempotency; migration `e5f6a7b8c9d0` | backend tests | PASS | Có unique idempotency key |
| F3.5 | Batch ingestion sự kiện | BẮT BUỘC | `backend/app/api/events.py` ingest batch; `agent/storage/event_store.py` | backend tests | PASS | Có batch upload |
| F3.6 | Báo cáo ngày/tuần, Top 10 app/domain, số lần chặn, danh sách yêu cầu | BẮT BUỘC | `backend/app/api/reports.py` | backend tests | PASS | Có endpoint báo cáo |
| F3.7 | Màn hình 'Hôm nay em đã dùng gì' cho trẻ | BẮT BUỘC | dashboard Child View | dashboard tests | PARTIAL | Có giao diện Child View; chưa chứng minh cùng dữ liệu thực với Parent View |
| F3.8 | Lưu trữ 90 ngày + tác vụ xóa tự động | BẮT BUỘC | `backend/app/services/retention.py` | backend tests | PARTIAL | Có service retention; chưa có bằng chứng tác vụ chạy tự động thực |
| F3.9 | Nút xóa toàn bộ dữ liệu trẻ (server + agent local cache) | BẮT BUỘC | `backend/app/api/reports.py` DELETE /reports/children/:id/data; `agent/storage/event_store.py` | dashboard tests (deleteChildData) | PARTIAL | Có endpoint; xóa agent local cache chưa chứng minh |
| F3.10 | PRIVACY.md bảng dữ liệu | BẮT BUỘC | `docs/PRIVACY.md` | Tồn tại file | PASS | File tồn tại (xem phần G) |
| F4.1 | Mô hình 1 phụ huynh : n trẻ : m thiết bị | BẮT BUỘC | `backend/app/models/parent.py, child.py, device.py` | backend tests | PASS | Quan hệ PK/FK đã có |
| F4.2 | Thay đổi政策 hiệu lực ≤60s; lệnh khẩn ≤5s | BẮT BUỘC | `agent/service/agent_service.py:430` heartbeat 60s; WebSocket lệnh khẩn (đề bài) | backend/agent tests | PARTIAL | Heartbeat 60s có code; WebSocket lệnh khẩn ≤5s chưa chứng minh |
| F4.3 | Policy version + HMAC/chữ ký; agent từ chối policy bị sửa | BẮT BUỘC | `agent/core/crypto.py`; `agent/service/policy_sync.py` verify; Ed25519 | backend + agent tests (test_production_ed25519) | PASS | Ed25519 ký xác minh; test tương thích BE↔agent |
| F4.4 | Audit log ai/lúc nào/IP/giá trị cũ-mới; trẻ xem được | BẮT BUỘC (NT5) | `backend/app/api/audit_log.py`; `backend/app/services/audit_log.py` | backend tests | PASS | Có audit log + endpoint cho trẻ |
| F4.5 | Ba vai trò parent, child-view, admin; chống IDOR ở tầng truy vấn | BẮT BUỘC | `backend/app/services/ownership.py`; schemas role | backend tests (test_security_negative) | PASS | Ownership validation + test anti-IDOR |
| F4.6 | Authentication: đăng ký/đăng nhập/đăng xuất, Argon2id/scrypt, ≥10 ký tự, khóa 15p sau 5 sai, rate limit IP | BẮT BUỘC | `backend/app/api/auth.py`; `backend/app/services/auth.py` | backend tests | PASS | Có argon2, lockout, rate limit |
| F4.7 | Session: cookie HttpOnly/Secure/SameSite=Lax, 12h, logout thu hồi server-side, CSRF, Origin/Referer | BẮT BUỘC | `backend/app/api/auth.py` cookies; CSRF | backend tests | PARTIAL | Có code; cookie Secure/SameSite cần cấu hình production (TLS) chưa chứng minh |
| F4.8 | Enrollment: mã 8 ký tự, hết hạn 10 phút, giới hạn thử, device fingerprint, access+refresh token gắn device_id, thu hồi khi gỡ | BẮT BUỘC | `backend/app/api/pairing.py`; `backend/app/services/pairing.py`; tokens | backend tests | PASS | Có mã 8 ký tự/10p, fingerprint, token cặp |
| F4.9 | Heartbeat 60s: agent gửi trạng thái+policy_version; BE trả server_time, policy_version, command chờ | BẮT BUỘC | `backend/app/api/heartbeat.py`; `agent/service/heartbeat.py` | backend + agent tests | PASS | Có heartbeat cycle |
| F4.10 | Commands: lock/unlock/bonus 15p/pause 2h; trạng thái, nhận, thực thi, ACK; xử lý trùng/hết hạn | BẮT BUỘC | `backend/app/api/commands.py`; `agent/service/agent_service.py:513` `_process_backend_commands` + ack | backend + agent tests | PASS | Có trạng thái command + ACK |
| F5.1 | Không hidden tracking; không đọc tin nhắn/email/tài liệu; không keylogger; không chụp màn hình | BẮT BUỘC (NT2) | Code agent chỉ thu thập app/domain/thời gian | Kiểm tra code | PASS | Không thấy module keylogger/screenshot |
| F5.2 | Không gửi dữ liệu bên thứ ba; không tự nâng quyền; không anti-uninstall rootkit | BẮT BUỘC | `agent/core/process_controller.py` PROTECTED_PROCESSES (chống tự chặn hệ thống, không rootkit) | Kiểm tra code | PASS | Không thấy rootkit/anti-uninstall |
| F5.3 | Trẻ biết Agent chạy (biểu tượng khay, thông báo khởi động, màn hình minh bạch) | BẮT BUỘC (NT1) | `agent/tray/tray_app.py`; `agent/main.py:249` `--tray` | agent tests (test_service_tray_sync) | PARTIAL | Có code tray; chưa chứng minh hiển thị thực trên Windows 10/11 |
| F5.4 | Trẻ có nút Xin thêm giờ + Báo chặn nhầm; được giải thích khi bị chặn | BẮT BUỘC (NT3/NT4) | `agent/main.py:252` on_request_extra_time/on_report_false_positive; notifier | agent + dashboard tests | PARTIAL | Có API access_requests; UI nut chưa chứng minh thực tế |
| F5.5 | Trẻ xem cùng báo cáo + nhật ký thay đổi chính sách | BẮT BUỘC (NT5) | `backend/app/api/audit_log.py`; dashboard Child View | backend tests | PARTIAL | Có endpoint; chưa chứng minh Child View xem được audit log thực |
| F5.6 | NT6 allowlist không thể bị phụ huynh ghi đè | BẮT BUỘC (NT6) | `agent/core/dns_proxy.py:295` NT6 ưu tiên trước explicit allowlist | agent tests | PASS | Code-level ưu tiên NT6 |
| M1–M6 | Báo cáo kỹ thuật mạng (sơ đồ gói tin, so sánh chặn, đường vòng, hiệu năng, chịu lỗi, đồng bộ thời gian) + ảnh Wireshark | BẮT BUỘC | `docs/BaoCaoKyThuatMang.pdf` | — | MISSING | File chưa tồn tại; không có ảnh Wireshark/tcpdump; không có số liệu đo thực |
| Deliverable | docs/BaoCao.docx (20–30 trang, phân công theo %) | BẮT BUỘC | — | — | MISSING | File chưa tồn tại |
| Deliverable | demo/video.mp4 (5–7 phút, phụ đề/thuyết minh Tiếng Việt) | BẮT BUỘC | — | — | MISSING | File chưa tồn tại |
| Deliverable | README.md cài 15 phút trên máy sạch | BẮT BUỘC | — | — | MISSING | Chỉ có README_BACKEND.md + README_DASHBOARD.md |
| Deliverable | Bảng phân loại ≥200 mục (6 nhóm) | BẮT BUỘC (F2) | `agent/core/dns_proxy.py:51` CATEGORY_DOMAINS (~35 mục) | — | FAIL | Chỉ ~35 domain mẫu, dưới ngưỡng 200 mục; không có bảng phân loại nộp kèm |
| Deliverable | Bộ 50 domain thử nghiệm an toàn | BẮT BUỘC (F2) | — | — | MISSING | Không tìm thấy bộ 50 domain an toàn |
| Deliverable | Tài khoản demo + hướng dẫn chạy | BẮT BUỘC | `backend/scripts/seed_demo.py` (parent@openguardkid.com) | — | PARTIAL | Có seed demo; chưa có hướng dẫn chạy tổng thể trong README.md |
| Deliverable | Ảnh chụp kết quả test | BẮT BUỘC | — | — | MISSING | Không có ảnh chụp kết quả test |
| Deliverable | THREATMODEL.md STRIDE ≥8 (trẻ tấn công, stalkerware) | BẮT BUỘC (F5) | `docs/THREATMODEL.md` | Tồn tại file | PARTIAL | File tồn tại; cần xác nhận số lượng mối đe dọa và 2 kịch bản bắt buộc |
| Deliverable | AI_USAGE.md | BẮT BUỘC | `docs/AI_USAGE.md` | Tồn tại file | PASS | File tồn tại |
| Integration | Agent↔Backend↔Dashboard kết nối thực tế | BẮT BUỘC | API contract `docs/API_CONTRACT.md` | dashboard real tests (VITE_USE_MOCK=false) | PARTIAL | Dashboard mặc định MOCK; 통합 thực tế cần cài env |

---

## D. Bug List

| ID | Severity | Thành phần | Mô tả lỗi | Bằng chứng | Hậu quả | Hướng khắc phục |
|----|----------|------------|-----------|------------|---------|-----------------|
| BUG-A | Critical | Dashboard | Mặc định chạy Mock Mode (`VITE_USE_MOCK ?? 'true'`), silent fallback từ Real sang Mock; tất cả màn hình hiển thị dữ liệu giả nếu không thiết lập env | `dashboard/src/services/apiClient.js:3` | Buổi demo/nghiệm thu có thể showc feature không hoạt động với backend thật | Đặt mặc định REAL mode; yêu cầu env rõ ràng cho production; loại silent fallback |
| BUG-B | High | Dashboard/Backend | Không có bằng chứng kết nối thực tế Dashboard ↔ Backend (chỉ test real mode với stubbed network) | dashboard tests dùng mock network | Rủi ro integration cao | Chạy E2E thật: uvicorn backend + dashboard VITE_USE_MOCK=false |
| BUG-C | High | Agent | Không chứng minh hoạt động trên Windows 10/11 thật (service cài đặt/chạy, tray hiển thị, DNS redirect adapter) | Chỉ unit test agent (mock psutil/netsh) | Không chạy được trên máy giảng viên | Triển khai và ghi hình cài service + tray trên Windows sạch |
| BUG-D | High | Kiến trúc | Không rõ lệnh khẩn (lock/unlock/bonus) được truyền qua WebSocket ≤5s như đòi hỏi; code hiện có REST heartbeat/poll | `agent/service/agent_service.py:430` poll 60s | Lệnh khẩn có thể trễ hơn 5s | Thực hiện WebSocket lệnh khẩn + đo độ trễ |
| BUG-E | Medium | Agent | Không thấy sử dụng `time.monotonic` rõ ràng để chống chỉnh đồng hồ | `agent/core/policy.py` dùng `datetime.now()` | Vi đè F1.5 (chống chỉnh đồng hồ) | Bổ sung monotonic clock + đối chiếu server time mỗi heartbeat |
| BUG-F | Medium | Agent | SafeSearch/DoH/manual DNS bypass chỉ có code, chưa thử nghiệm thực (nslookup, Chrome DoH, đổi DNS 8.8.8.8) | `agent/core/dns_proxy.py` SAFESEARCH | Không chứng minh F2.7/F2 NÊN CÓ | Thử nghiệm thực trên Windows và ghi kết quả vào BaoCaoKyThuatMang.pdf |
| BUG-G | Medium | Backend | Cookie Secure/SameSite=Lax và rate limit cấu hình production chưa rõ | `backend/app/api/auth.py` | Rủi ro session hijack trên HTTP lab | Đảm bảo Secure chỉ bật khi TLS; document config production/dev |
| BUG-H | Medium | Tray | Hai cài đặt Tray UI độc lập có thể đụng (tham khảo QA_BUG_REPORT BUG-05/BUG-06 trên nhánh khác) | docs/QA_BUG_REPORT.md | Tray UI có thể chạy mock hoặc không kết nối IPC | Thống nhất 1 kiến trúc Tray (AgentTrayApp tích hợp) |
| BUG-I | Low | Repo | `dashboard/node_modules/` và `__pycache__/*.pyc` có thể bị commit vào git (tham khảo QA_BUG_REPORT BUG-07) | git status gốc | Repo rác, build Windows bị lỗi native module | Cập nhật .gitignore, loại bỏ node_modules/pyc khỏi theo dõi |

---

## E. Security & Privacy Findings

| # | Thành phần | Khảo sát | Kết quả | Rủi ro còn tồn |
|---|------------|----------|---------|----------------|
| E1 | Mã hóa truyền tải | TLS 1.2+, certificate pinning Agent | Code khai báo pinning (`OGK_ED25519_PUBLIC_KEY_PEM`), FastAPI có thể chạy TLS | Chưa có bằng chứng TLS thật trên lab/VPS; pinning chưa thử nghiệm |
| E2 | Mã hóa lưu trữ | AES-GCM trường nhạy cảm; khóa từ env/DPAPI, không hardcode | `agent/core/crypto.py`; seed_demo khóa trong `.env` gitignored | Không thấy mã hóa rõ ràng cho trường nhạy cảm trong DB; cần xác nhận |
| E3 | Xác thực | Argon2id (passlib), ≥10 ký tự, lockout 15p/5 sai, rate limit IP | `backend/app/services/auth.py`, tests pass | TOTP 2FA chỉ là điểm cộng, chưa bắt buộc |
| E4 | Session | Cookie HttpOnly/Secure/SameSite=Lax, 12h, logout thu hồi server, CSRF | `backend/app/api/auth.py` | Secure cookie đòi hỏi HTTPS; lab dùng HTTP có thể lỗi |
| E5 | Phân quyền | 3 vai trò, ownership validation tầng truy vấn, anti-IDOR | `backend/app/services/ownership.py`, test_security_negative pass | Chỉ có code; chưa review penetrasi thực |
| E6 | Thu thập dữ liệu | Chỉ metadata (app, domain, thời gian, ts); không URL đầy đủ/tiêu đề/nội dung | `agent/core/dns_proxy.py:114` sanitize | Tuân thủ NT2 ở cấp code |
| E7 | NT6 | Allowlist giáo dục/111/SOS không thể ghi đè | `agent/core/dns_proxy.py:295` ưu tiên NT6 | Code-level pass |
| E8 | Sharding | Không hidden tracking, không keylogger, không screenshot, không bên thứ ba | Kiểm tra code agent | Không thấy module cấm |
| E9 | STRIDE | THREATMODEL.md tồn tại; yêu cầu ≥8 mối, bao gồm trẻ tấn công + stalkerware | File `docs/THREATMODEL.md` tồn tại | Chưa xác nhận số lượng và 2 kịch bản bắt buộc |
| E10 | Anti-tamper | Policy Ed25519 ký, agent xác minh, từ chối policy bị sửa | `agent/service/policy_sync.py`, test_production_ed25519 pass | Fail-closed khi thiếu khóa production (exit code 2) — hợp lý nhưng cần docs |

**Phân loại triển khai bảo mật:** Đã triển khai (code): xác thực, session cơ bản, CSRF, pairing, Ed25519 policy, NT6, data minimisation, audit log. Có code nhưng chưa chứng minh: TLS pinning, AES-GCM trường nhạy cảm, cookie Secure trên HTTPS. Chỉ mô tả trong tài liệu: WFP/HTTP proxy, Anti-stalkerware sử dụng thật. Chưa triển khai: báo cáo STRIDE bằng chứng kiểm thử.

---

## F. Test Results

| Bộ test | Lệnh chạy | Môi trường | Kết quả thực tế |
|---------|-----------|------------|-----------------|
| Backend | `python -m pytest` (trong `backend/`) | Windows, Python 3.15, SQLite WAL | **430 passed, 0 failed, 0 skipped** (~116s); 98 warnings (deprecation passlib/starlette/SQLAlchemy) |
| Agent | `python -m pytest -q` (trong `agent/`) | Windows, Python 3.15 | **209 passed, 2 skipped** (~11s) |
| Dashboard | `npm test` (node --test) | Windows, Node.js (sau `npm install`) | **24 passed, 0 failed** (~6s) |
| Dashboard build | `npm run build` | Vite 5.4.21 | **Built OK** (0 errors); chunk chính 762 kB > 500 kB cảnh báo |
| Windows-specific tests | — | — | **CHƯA CHẠY THỰC TẾ**: service cài đặt/chạy, tray UI hiển thị, DNS redirect netsh, flushdns — chỉ unit test với mock |

**Nhận xét về chất lượng test:** Backend và agent tests kiểm tra logic thật (không toàn bộ mock) — có test anti-IDOR, Ed25519 parity, idempotency, migration. Dashboard tests bao gồm real-mode với stub network. Top-level `/tests` chỉ có 1 file (`tests/tests/test_tray_ipc_and_warnings.py`); chưa đủ 5 kịch bản tích hợp theo đề bài (enrollment→heartbeat→policy→event→report, command→ACK, offline→sync, v.v.) nếu tính riêng thư mục `/tests`; tuy nhiên `agent/tests` + `backend/tests` đã vượt ngưỡng 15 unit test.

---

## G. Missing Deliverables (theo đề bài Phần 8/9)

| # | File / sản phẩm | Trạng thái | Ghi chú |
|---|-----------------|------------|---------|
| 1 | `docs/BaoCao.docx` (báo cáo chính 20–30 trang, có phân công %) | **MISSING** | Không tìm thấy file |
| 2 | `docs/BaoCaoKyThuatMang.pdf` (M1–M6, kèm ảnh Wireshark/tcpdump) | **MISSING** | Không tìm thấy file; không có số liệu đo thực |
| 3 | `demo/video.mp4` (5–7 phút, TT/phụ đề Tiếng Việt) | **MISSING** | Không tìm thấy thư mục `demo` |
| 4 | `README.md` (cài 15 phút trên máy sạch) | **MISSING** | Chỉ có `README_BACKEND.md`, `README_DASHBOARD.md` |
| 5 | Bảng phân loại ≥200 mục (6 nhóm, trẻ 6–11) | **FAIL** | Chỉ `CATEGORY_DOMAINS` ~35 mẫu trong code |
| 6 | Bộ 50 domain thử nghiệm an toàn | **MISSING** | Không tìm thấy |
| 7 | Tài khoản demo + hướng dẫn chạy | **PARTIAL** | Có `seed_demo.py` (parent@openguardkid.com); thiếu hướng dẫn tổng thể |
| 8 | Ảnh chụp kết quả test | **MISSING** | Không có ảnh/running report |
| 9 | `QuanLyMayTinhTreEm.docx` (đề bài) | Tồn tại ở repo gốc (untracked) | Không nằm trong worktree audit (không tracked) |
| 10 | `docs/PRIVACY.md` | Tồn tại | Có bảng dữ liệu |
| 11 | `docs/THREATMODEL.md` | Tồn tại | Cần xác nhận STRIDE ≥8 + 2 kịch bản bắt buộc |
| 12 | `docs/AI_USAGE.md` | Tồn tại | Có khai báo AI |

---

## H. Final Readiness

| Tiêu chí | Đánh giá | Lý do ngắn |
|----------|----------|------------|
| Chức năng (F1–F5) | PARTIAL | Có code phần lớn; thiếu bằng chứng thực tế (tray, DNS redirect, warning/grace) |
| Backend | PASS | 430 test pass; API đầy đủ auth/enrollment/heartbeat/policy/event/command/report/audit |
| Agent | PARTIAL | 209 test pass; code thực (process controller, DNS proxy, service, tray) nhưng chưa chạy thử thật Windows |
| Dashboard | PARTIAL | 24 test pass + build OK; mặc định Mock Mode, chưa tích hợp thực với backend |
| Bảo mật | PARTIAL | Mã hóa/password/pairing/policy signing có code; TLS pinning, AES-GCM, cookie Secure chưa chứng minh |
| Kiểm thử | PASS (lượng) / PARTIAL (bằng chứng) | 600+ test tự động pass; thiếu ảnh chụp, E2E thật, test Windows thực tế |
| Báo cáo/tài liệu | FAIL | Thiếu BaoCao.docx, BaoCaoKyThuatMang.pdf, README.md, video, dữ liệu phân loại 200, 50 domain |
| Khả năng demo | FAIL | Dashboard mock mặc định; thiếu video; thiếu báo cáo; chưa chạy E2E thật |

---

## I. Priority Plan

### P0 — Phải sửa trước khi demo/nghiệm thu
1. **Tạo `README.md`** cài đặt 15 phút trên máy sạch (backend + agent + dashboard + demo account). File: root `README.md`. Điều kiện: giảng viên cài thành công theo tài liệu. Test: chạy theo README trên máy sạch.
2. **Tạo `docs/BaoCao.docx`** (20–30 trang) có phân công/% đóng góp. Điều kiện: nộp kèm sản phẩm.
3. **Tạo `docs/BaoCaoKyThuatMang.pdf`** M1–M6 kèm ảnh Wireshark/tcpdump thực tế và số liệu đo (không bịa). Điều kiện: đủ sáu mục, có bằng chứng ảnh.
4. **Tạo `demo/video.mp4`** 5–7 phút, thuyết minh/phụ đề Tiếng Việt.
5. **Dashboard mặc định REAL mode** (tắt silent Mock fallback) hoặc dokument rõ env `VITE_USE_MOCK=false` cho demo. File: `dashboard/src/services/apiClient.js`, `.env.example`. Test: dashboard gọi API backend thật, không hiển thị mock data.
6. **Chạy E2E thật:** uvicorn backend + agent + dashboard, enrollment→heartbeat→policy→event→report, command→ACK, offline→sync. Ghi ảnh chụp.

### P1 — Cần sửa để đáp ứng yêu cầu bắt buộc
7. **Bảng phân loại ≥200 mục** (6 nhóm, mặc định trẻ 6–11) + nộp kèm theo đề bài. File: dữ liệu phân loại (backend seed hoặc docs).
8. **Bộ 50 domain thử nghiệm an toàn** (miền example/trường học/báo, không người lớn).
9. **Xác nhận monotonic clock + chống chỉnh đồng hồ** (F1.5) và ghi bằng chứng.
10. **Xác nhận SafeSearch + DoH/manual DNS bypass** thực tế trên Windows (nslookup, trình duyệt) và ghi vào BaoCaoKyThuatMang.pdf (M2/M3).
11. **Hoàn thiện THREATMODEL.md** xác nhận ≥8 mối, có 2 kịch bản bắt buộc (trẻ tấn công, stalkerware).

### P2 — Nên hoàn thiện để nâng chất lượng
12. Thêm 5 kịch bản tích hợp vào `/tests` (theo đề bài). Test: chạy pass.
13. Tách code-split bundle dashboard (762 kB > 500 kB).
14. Viết lại `.gitignore` loại bỏ `node_modules`, `__pycache__`, `.env`, `.db` khỏi commit.
15. Cấu hình cookie Secure/SameSite cho production (HTTPS) và document env dev vs prod.

### P3 — Điểm cộng
16. TOTP hai yếu tố (F5).
17. Gợi ý nghỉ mắt 20-20-20 (F1).
18. Xuất báo cáo tuần PDF/CSV (F3).
19. Chế độ tạm nghỉ phụ huynh 2 giờ (F4).

**Đánh giá cuối:** Đồ án **CHƯA đủ điều kiện demo/nghiệm thu**. Code backend/agent/dashboard đã chạy test tốt và triển khai phần lớn khung kỹ thuật, nhưng thiếu hoàn toàn báo cáo chính, báo cáo kỹ thuật mạng, video demo, README cài đặt, dữ liệu phân loại 200 mục, bộ 50 domain, và chưa có bằng chứng tích hợp thực tế (Windows thật, E2E, Wireshark, hiệu năng). Khuyên nhóm ưu tiên P0 trước khi lên lịch nghiệm thu.

Tôi không sửa code, không commit, không push trong giai đoạn audit. Báo cáo này nằm tại worktree `C:\danh cho code\DoAnMMT\OpenGuardKid-final-audit\FINAL_AUDIT_REPORT.md`. Chờ bạn review trước khi thực hiện sửa đổi.
