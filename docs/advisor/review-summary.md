Đội Multi-Agent đã hoàn tất thực thi toàn bộ chỉ đạo từ tài liệu cố vấn của bạn (`docs/advisor/decision.md`) cho hạng mục **Release Hardening, Repo Cleanup & 2-Machine Demo Prep**. Nhờ bạn review nhanh lần cuối (chỉ ra nếu còn lỗ hổng hoặc điểm thiếu trước khi tổng duyệt trên Windows VM):

### 1. Các thay đổi đã hoàn tất theo từng vai trò
- **Wave 0 — Vệ sinh Git (commit `8510f4e`):**
  - Tạo tag backup `pre-cleanup`; bổ sung `.gitignore` (`node_modules/`, `backend/data/`, `*.db-wal`, `*.db-shm`, `*.sqlite3*`); gỡ 9.555 file `dashboard/node_modules/` khỏi Git index (không rewrite history).
  - Kiểm tra `git ls-files` (178 file): **0** `node_modules/`, **0** `.pyc`, **0** `.env`, **0** `.db`/`.sqlite3`, **0** private key PEM.
- **TV1 (`agent/`) — Model `Gemini 4 Neon (High)`:**
  - **DNS Backup/Rollback & Anti-Loop (`agent/core/dns_proxy.py`, `agent/main.py`):** Lưu DNS gốc IPv4/IPv6 + cờ DHCP từng adapter vào `dns_backup.json` (atomic write), tự khôi phục khi thoát & khi khởi động lại sau crash/kill, `ipconfig /flushdns` sau khi cập nhật policy, từ chối upstream loopback/self (`127.0.0.0/8`, `::1`, `localhost`, `0.0.0.0`).
  - Tạo `agent/scripts/restore-dns.ps1` (khôi phục khẩn) và `agent/scripts/vm-dns-hardening.ps1` (tắt DoH Chrome/Edge/Firefox & xóa IPv6 DNS tĩnh trên VM, có `-Revert`).
  - **Anti-Replay & Cross-Child Binding (`agent/service/policy_sync.py`, `agent_service.py`):** Từ chối policy có `version < current_policy_version`, lệch version giữa envelope/body, hoặc `child_id` khác với `child_id` đã ghép nối; giữ fail-closed khi chữ ký Ed25519 sai.
  - **Tray UI Phương án A (`agent/tray/tray_app.py`):** Nhặt chọn lọc dialog nhập lý do Tkinter (`validate_request_reason`), màn hình minh bạch dữ liệu NT1–NT6 và `WarningTracker` (`10/5/1` phút, tự reset khi thưởng thêm giờ); không kéo Local IPC `8765` hay `.pyc`.
- **TV2 (`backend/`) — Model `Gemini 4 Carbon (High)`:**
  - **Vá 2 lỗ hổng bảo mật/bug phát hiện trong lúc viết test phủ định:** bổ sung `Depends(require_csrf)` và giới hạn `parent_id=parent.id` cho `POST /reports/retention/run` (chặn CSRF & cross-tenant xóa event phụ huynh khác); sửa lỗi unpack ORM ở `GET /reports/unlock-requests`; thêm `sanitize_csv_cell()` phòng thủ sâu.
  - Thêm bộ test phủ định `backend/tests/test_security_negative.py` (27 test: IDOR đa endpoint, CSRF/Origin 403, pairing hết hạn/dùng lại/brute-force, lockout 429 ngay cả khi nhập mật khẩu đúng).
  - Tạo `backend/scripts/seed_demo.py` (sinh khóa Ed25519 demo chỉ lưu ở `backend/.env` bị gitignore, seed Demo Parent/Child/Policy, in lệnh PowerShell cho VM) và `backend/scripts/run-demo.ps1` (`alembic upgrade head` → seed → `uvicorn 127.0.0.1:8000`, có `-BindAll` & `-DryRun`).
- **TV3 (`dashboard/`) — Model `flash`:**
  - Chống **CSV Formula Injection** (`sanitizeCsvCell` chặn `=`, `+`, `-`, `@`, `\t`, `\r` kể cả khoảng trắng đầu dòng) trong `dashboard/src/services/apiClient.js` + unit test.
  - Hiển thị rõ badge `Live Server` / `Mock Mode`, trạng thái thiết bị `Online`/`Offline` và trạng thái đồng bộ `policyVersion` trong `Layout.jsx`, `Overview.jsx`, `ActivePolicyBanner.jsx`; không thêm trang mới.

### 2. Kết quả kiểm thử cổng cuối (`qa-integrator` — read-only, Model `flash`)
- **Agent (`agent/tests`):** **198 passed, 4 skipped, 0 failed** (4.03s).
- **Backend + Cross-layer Parity (`backend/tests` + `test_policy_integrity_domains.py`):** **427 passed, 0 failed** (48.18s; gồm 7 revision Alembic upgrade/downgrade).
- **Dashboard (`dashboard.test.mjs` + `dashboard.real.test.mjs` + `vite build`):** **19 passed, 0 failed**, build sạch **exit 0** (5.31s).
- **Live Server thật (`uvicorn backend.app.main:app`, không override):** **PASS 100%** (`alembic upgrade head` 7 revision → `pairing=200`, `event=201`, `audit_logs=7`).

### 3. Việc còn lại ở bước tổng duyệt thực tế (chưa thực hiện tự động)
- Dựng VM Windows trong VirtualBox 7 (nhớ chạy `VBoxManage modifyvm "<TenVM>" --nat-localhostreachable1 on`), kiểm chứng thực tế trên VM: `nslookup` qua DNS port `53`, chặn domain trên trình duyệt, đổi tên `.exe` bị chặn, kill Agent + reboot + chạy `restore-dns.ps1`, và tổng duyệt 3 lần từ snapshot.
