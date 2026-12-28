# BÁO CÁO NGHIỆM THU CUỐI CÙNG — OPENGUARD KIDS

**Repository:** `https://github.com/tuanholmestar/OpenGuardKid`  
**Nhánh / Commit:** `feature/requirements-completion` (`71d68a9` + bản vá kiểm toán ngày 2026-12-28)  
**Ngày nghiệm thu:** 2026-12-28  
**Phạm vi:** Backend (`backend/`), Windows Agent (`agent/`), Parent Dashboard (`dashboard/`), Báo cáo kỹ thuật mạng M1–M6 (`docs/BaoCaoKyThuatMang.{md,docx,pdf}`), Bộ công cụ nghiệm thu (`tools/acceptance/`) và Bằng chứng (`docs/evidence/`).

---

## 1. Bảng đối chiếu nghiệm thu yêu cầu đồ án

| Yêu cầu | Implementation | Test | Evidence | Status |
|---|---|---|---|---|
| **3.1. DNS Proxy & Domain Blocklist xuyên suốt (Backend → Agent → Dashboard)** | `backend/app/models/validators.py`, `backend/app/api/policies.py`, `backend/app/services/policy_integrity.py`, `agent/core/dns_proxy.py`, `agent/core/crypto.py`, `dashboard/src/pages/Filtering.jsx`, `dashboard/src/components/ActivePolicyBanner.jsx` (hỗ trợ domain + subdomain, Ed25519 signing/verify, NXDOMAIN/sinkhole, `domain_query`/`blocked_domain`, chặn nhập nhầm `example.com.exe`) | `agent/tests/test_dns_proxy.py` (25 passed), `agent/tests/test_completion_audit.py`, `backend/tests/test_completion_domain_ws.py` (20 passed), `dashboard/tests/*.mjs` (32 passed) | `docs/evidence/dns_proxy_acceptance.log`, `docs/evidence/policy_sync_acceptance.log` | **PASS** *(Kiểm thử live UDP 53 trên VM: **PENDING**)* |
| **3.2. App Blocking (Process + SHA-256 + Monitor vs Enforcement)** | `agent/core/process_controller.py` (process name, SHA-256, child process tree termination, `PROTECTED_PROCESSES`, `mode="monitor"` vs `"enforcement"`), `agent/service/agent_service.py` (dedup 30s, không ghi `terminated=True` khi thất bại) | `agent/tests/test_process_controller.py`, `agent/tests/test_app_groups.py`, `agent/tests/test_completion_audit.py` | `docs/evidence/app_blocking_acceptance.log` | **PASS** |
| **3.3. Quota & Grace Period (10p/5p/1p + 60s + Recovery)** | `agent/service/agent_service.py`, `agent/core/clock.py`, `agent/core/process_controller.py` (monotonic timing, 60s grace, child process termination, `bonus_15m` recovery, daily reset, dedup `blocked_app`) | `agent/tests/test_completion_audit.py` + `agent/tests/` (341 passed, 2 skipped) | `docs/evidence/time_sync_acceptance.log` | **PASS** |
| **3.4. WebSocket 403 Fix & Heartbeat Polling Fallback** | `backend/app/api/ws_agent.py` (trả close code chuẩn `4001` cho token hết hạn, giữ `1008` cho token không hợp lệ), `agent/service/ws_agent_client.py` (`on_auth_refresh` thử làm mới 1 lần rồi dừng sạch nếu bị thu hồi), `agent/service/agent_service.py` (tự kết nối lại WS sau khi heartbeat làm mới token + polling fallback) | `agent/tests/test_ws_agent_client.py`, `agent/tests/test_completion_audit.py`, `backend/tests/test_completion_domain_ws.py` | `docs/evidence/policy_sync_acceptance.log` | **PASS** |
| **3.5. Parent Dashboard (Real API, Domain UI, Sync Status, Build)** | `dashboard/src/pages/Filtering.jsx` (ngăn tạo `example.com.exe`, badge số lượng domain), `dashboard/src/components/ActivePolicyBanner.jsx` (hiển thị số tên miền chặn & trạng thái đồng bộ `vX`), `dashboard/src/services/apiClient.js` (Real mode không fallback mock) | `dashboard/tests/dashboard.test.mjs` + `dashboard.real.test.mjs` (32 passed) + `vite build` (0 lỗi) | `docs/evidence/test_suite_results.log` *(hoặc output test trực tiếp)* | **PASS** |
| **M1 — Packet Flow & Wireshark Guide** | Sơ đồ kiến trúc & luồng gói tin DNS (`docs/evidence/diagrams/m1_architecture.svg`, `m1_dns_flow.svg` + Mermaid trong `docs/BaoCaoKyThuatMang.md`), bộ lọc Wireshark & script VM `tools/acceptance/vm_wireshark_and_bypass_lab.ps1` | `agent/tests/test_dns_proxy.py` (RFC 1035 packet parse/response) | `docs/BaoCaoKyThuatMang.md`, `docs/evidence/diagrams/*.svg`, `docs/evidence/dns_proxy_acceptance.log` | **PARTIAL** *(Kiến trúc + Packet test PASS; chụp `.pcapng` Wireshark trên VM: **PENDING**)* |
| **M2 — So sánh 4 phương án chặn (5 tiêu chí)** | Bảng so sánh Hosts file vs Local DNS Proxy vs HTTP(S) Proxy vs WFP theo 5 tiêu chí + kết luận kiến trúc | Đối chiếu `docs/WFP_AND_HTTPS_PROXY_ASSESSMENT.md` & mã nguồn thực tế | `docs/BaoCaoKyThuatMang.md` (Mục 4) | **PASS** |
| **M3 — Bypass Analysis (9 kỹ thuật)** | Phân tích đầy đủ 9 kỹ thuật (Manual DNS, DoH, DoT, Public VPN/Proxy, Direct IP, Safe Mode, USB Boot, Alternate Account, Agent Termination) | Unit/integration test DoH block, DNS tamper, Firewall rules, App SHA-256 block, Protected PIDs | `docs/BaoCaoKyThuatMang.md` (Mục 5), `tools/acceptance/vm_wireshark_and_bypass_lab.ps1` | **PARTIAL** *(Phân tích + Unit test PASS; kiểm thử thực địa trên VM: **PENDING**)* |
| **M4 — Performance Benchmark (≥ 30 mẫu)** | `tools/acceptance/benchmark_runner.py`, `benchmark_dns.ps1`, `benchmark_agent.ps1` (đo thực 35 mẫu/phép đo: DNS không Agent vs có Agent, p50/p95, CPU/RAM idle/peak, Policy propagation) | Chạy thực nghiệm 35/35 mẫu thành công | `docs/evidence/benchmark_dns.csv`, `benchmark_agent.csv`, `benchmark_policy_propagation.csv`, `benchmark_summary.json`, `benchmark_summary.md` | **PASS** |
| **M5 — Fault Tolerance (3 kịch bản)** | SQLite WAL outbox, `cached_policy`, `dns_backup.json` crash recovery, WebSocket → Heartbeat fallback | `agent/tests/test_completion_audit.py` | `docs/evidence/fault_tolerance_acceptance.log` | **PASS** *(Integration test PASS; ngắt NIC / `taskkill` trên VM: **PENDING**)* |
| **M6 — Time Synchronization** | `agent/core/clock.py` (`MonotonicClock`, `anchor_server_time`, `detect_anomaly`, `ZoneInfo`) | `agent/tests/test_monotonic_clock.py` + `agent/tests/test_completion_audit.py` | `docs/evidence/time_sync_acceptance.log` | **PASS** |
| **Test toàn hệ thống & Database Migration** | Yêu cầu ≥ 15 unit tests & ≥ 5 integration scenarios; kiểm tra `alembic upgrade head`; bộ 60 tên miền an toàn + DoH canary NXDOMAIN | **957 passed, 0 failed, 2 skipped** (Agent 342, Backend 583, Dashboard 32) + Alembic `upgrade head` PASS | `docs/evidence/*_acceptance.log` | **PASS** |
| **Báo cáo chính Word + M1–M6 (MD/DOCX/PDF) & Tài liệu phụ trợ** | `docs/BaoCao.docx` (báo cáo chính nộp bài kèm link GitHub, chỗ dán link YouTube & Nhật ký AI), `docs/BaoCaoKyThuatMang.{md,docx,pdf}`, `docs/AI_USAGE.md`, `docs/PRIVACY.md` (kèm bản cho trẻ đọc), `docs/THREATMODEL.md` (STRIDE + OWASP ASVS) | Xuất tự động qua `tools/acceptance/export_report.py` | `docs/BaoCao.docx`, `docs/BaoCaoKyThuatMang.{md,docx,pdf}`, `docs/AI_USAGE.md`, `docs/PRIVACY.md`, `docs/THREATMODEL.md` | **PASS** |
| **Bộ công cụ nghiệm thu (`tools/acceptance/`)** | 11 file script & README trong `tools/acceptance/` | Đã kiểm chạy thực tế trên Windows PowerShell 5.1 | `tools/acceptance/`, `docs/evidence/` | **PASS** |

---

## 2. Danh sách các thao tác VM Lab còn PENDING (cần người dùng chạy trên Windows VM)

Vì quy tắc an toàn không cho phép thay đổi DNS adapter, bật firewall lock, ngắt card mạng hoặc khởi động Safe Mode trên máy thật, các bước sau cần chạy trực tiếp trong **Windows VM Lab**:

1. **Chạy Agent ở chế độ đầy đủ trên VM (Admin PowerShell):**
   ```powershell
   .\.venv\Scripts\python.exe -m agent.main --run --enforce --enable-dns-proxy --configure-system-dns
   ```
2. **Thu thập bằng chứng M1 (Wireshark / `nslookup` cổng 53) & M3 (Bypass probe):**
   ```powershell
   .\tools\acceptance\vm_wireshark_and_bypass_lab.ps1 -BlockedDomain example.com -AllowedDomain vio.edu.vn
   ```
   - Chụp gói tin bằng Wireshark trên `Npcap Loopback Adapter` với Display Filter:
     `dns && (dns.qry.name contains "example.com" || dns.qry.name contains "vio.edu.vn")`
   - Lưu `.pcapng` và ảnh chụp vào `docs/evidence/vm_lab/`.
3. **Kiểm thử M3 nâng cao trên VM (nếu giảng viên yêu cầu):**
   - Thử đổi DNS thủ công / bật DoH trên trình duyệt sau khi chạy `agent/scripts/vm-dns-hardening.ps1` và `agent/scripts/harden-firewall-dns.ps1`.
   - Thử đăng nhập tài khoản Windows Standard User và chạy `taskkill` để xác nhận bảo vệ Windows Service.
4. **Kiểm thử M5 thực địa trên VM (nếu giảng viên yêu cầu):**
   - Tạm ngắt NIC mạng ảo của VM trong 2 phút, truy cập `example.com` và mở app, sau đó bật lại NIC để xác nhận sự kiện đồng bộ lên Dashboard không mất dữ liệu.
