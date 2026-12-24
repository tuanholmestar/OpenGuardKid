# Báo cáo Xác minh Cuối trước Tổng duyệt VM (Go/No-Go Evidence)

**Ngày cập nhật:** 2026-12-24  
**Nguồn review:** `docs/OpenGuard Kids Review cuối trước tổng duyệt VM.pdf`  
**OS kiểm thử:** `Microsoft Windows NT 10.0.26300.0` (`Windows-10-10.0.26300-SP0`), Python `3.11.9`, Node.js (Windows native)

---

## 1. Xác minh 3 mục P0 & 4 lỗ hổng cố vấn yêu cầu

| Hạng mục | Trạng thái | Bằng chứng kỹ thuật & Test đã bổ sung |
| :--- | :---: | :--- |
| **P0 #1 — Anti-replay & `run-demo.ps1` chạy 2 lần** | ✅ PASS | `backend/tests/test_security_negative.py` (`test_seed_demo_cli_double_run_...`, `test_run_demo_ps1_dry_run_twice_...`) + chạy thực tế `run-demo.ps1 -DryRun` **2 lần liên tiếp trên bản clone sạch**: giữ nguyên `POLICY_ED25519_PUBLIC_KEY_B64`, `child_id=child-demo-be-minh`, `policy_version` không giảm (`v1 -> v1`, `v3 -> v3`, `v3 inactive -> v4`). |
| **P0 #2 — Không ghi đè `dns_backup.json` bằng `127.0.0.1`** | ✅ PASS | `agent/core/dns_proxy.py`: `_save_backup(..., overwrite=False)` từ chối ghi đè backup hợp lệ đang tồn tại, lọc bỏ loopback (`127.0.0.1`/`::1`/`localhost`), `recover_from_stale_backup()` giữ cache DNS gốc khi `enable_local_dns()` chạy lại ngay sau crash. Đã test trong `agent/tests/test_dns_proxy.py` (`test_crash_restart_recover_and_reenable_never_overwrites_backup_with_loopback`). |
| **P0 #3 — Khôi phục DNS sau reboot** | ✅ Sẵn sàng | `agent/main.py` gọi `recover_from_stale_backup()` khi Agent khởi động lại; nếu Agent không tự chạy sau reboot, kịch bản demo ghi rõ chạy tay `agent/scripts/restore-dns.ps1` (quyền Admin). |
| **Policy: cùng version khác nội dung / `child_id`+`version` trong chữ ký / verify lại cache sau reboot** | ✅ PASS | `agent/service/policy_sync.py`: từ chối cùng `policy_version` nhưng khác `checksum` (constant-time compare). `agent/tests/test_crypto.py`: chứng minh sửa `child_id` hoặc `version` đều làm sai chữ ký Ed25519 dù tính lại SHA-256. `agent/service/agent_service.py` + `event_store.py`: lưu bền `policy_version`, verify lại checksum + chữ ký Ed25519 khi đọc cache sau reboot (fail-closed + ghi event `cached_policy_tampered` nếu file SQLite bị sửa). |
| **CSRF: tự duyệt toàn bộ `app.routes`** | ✅ PASS | `backend/tests/test_security_negative.py::test_exhaustive_fastapi_route_introspection_csrf_and_origin_audit`: duyệt tự động toàn bộ `POST/PUT/PATCH/DELETE` trên `backend.app.main:app`, kiểm tra đủ **13/13** route phụ huynh có `require_csrf` + trả `403` khi thiếu `X-CSRF-Token` hoặc sai `Origin` (**0 route bị sót**). |
| **ACL bảo vệ `dns_backup.json`, cache & scripts** | ✅ PASS | Tạo `agent/scripts/harden-acl.ps1` dùng `icacls` với SID chuẩn không phụ thuộc ngôn ngữ (`SYSTEM` Full, `Administrators` Full, `Users` Read-only `RX` hoặc `-NoUsersRead`), hỗ trợ `-DryRun` và `-Revert` (đã test AST & dry-run). |
| **Quét secret toàn bộ Git history** | ✅ PASS | `git log --all --name-only` lọc `.env`/`.pem`/`.key`/`.db`/`.sqlite*`: chỉ có 3 file mẫu `.env.example`, **0 file secret/DB thật**. `git log --all -S "BEGIN PRIVATE KEY"` & `"BEGIN ENCRYPTED PRIVATE KEY"`: **0 commit khớp**. |

---

## 2. Kết quả Clone sạch trên Windows & Bộ Test Hồi quy

- **Clone sạch (`git clone --no-hardlinks` sang thư mục tạm, không có `dashboard/node_modules`):**
  - `npm ci`: **exit 0** (167 packages, 12s).
  - `npm run build` (`vite build`): **exit 0** (`2184 modules`, 3.87s).
  - `node --test tests/dashboard.test.mjs tests/dashboard.real.test.mjs`: **19 passed, 0 failed**.
  - `backend\scripts\run-demo.ps1 -DryRun` (2 lần liên tiếp): **exit 0** cả 2 lần, `Ed25519 Verified: True`, giữ nguyên khóa & `child_id` & `policy_version`.
- **Workspace Suites (trên `Windows-10-10.0.26300-SP0`):**
  - **Agent (`agent/tests` trong `agent/venv`):** **207 passed, 4 skipped, 0 failed** (4.87s).
    - **Chi tiết đủ 4 test skipped (không có test Windows/DNS nào bị skip):**
      1. `agent/tests/test_config.py::TestConfigPaths::test_get_config_path_unix` — `PosixPath not available on Windows`
      2. `agent/tests/test_credentials.py::TestCredentialPath::test_get_credential_path_unix` — `PosixPath not available on Windows`
      3. `agent/tests/test_policy_integrity_domains.py::test_parity_agent_and_backend_canonical_with_domains` — `sqlalchemy` không có trong `agent/venv` độc lập (đã chạy & PASS trong bộ Backend + Parity bên dưới)
      4. `agent/tests/test_policy_integrity_domains.py::test_parity_agent_and_backend_canonical_empty_domains` — `sqlalchemy` không có trong `agent/venv` độc lập (đã chạy & PASS trong bộ Backend + Parity bên dưới)
  - **Backend + Cross-layer Parity (`backend/tests` + `test_policy_integrity_domains.py`):** **430 passed, 0 failed** (57.83s).
  - **Dashboard (`dashboard.test.mjs` + `dashboard.real.test.mjs`):** **19 passed, 0 failed** (5.62s).

---

## 3. Bước tiếp theo trên VirtualBox VM (Tổng duyệt 3 lượt từ Snapshot)
- **Không dùng `-BindAll`** khi demo: chạy `backend\scripts\run-demo.ps1` trên `127.0.0.1:8000` + bật `VBoxManage modifyvm "<TenVM>" --nat-localhostreachable1 on`.
- Chốt tài khoản trẻ trên VM, chạy `agent\scripts\harden-acl.ps1` và `agent\scripts\vm-dns-hardening.ps1` (khởi động lại trình duyệt sau khi tắt DoH, kiểm tra `Get-DnsClientServerAddress` không còn DNS đi vòng).
- Kiểm chứng screen-time (`active`/`idle`/`lock`), ngắt mạng VM rồi nối lại (event không trùng), kill Agent + reboot + chạy `restore-dns.ps1`, tổng duyệt 3 lần liên tiếp từ snapshot và quay video dự phòng.
