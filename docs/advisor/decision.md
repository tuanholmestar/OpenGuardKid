# Advisor Decision Record — Release Hardening, Repo Cleanup & 2-Machine Demo Plan

- **Ngày:** 2026-12-24
- **Cố vấn:** Claude (Free)
- **Nguồn gốc:** `docs/OpenGuard Kids Cố vấn kiến trúc và bảo mật.pdf`
- **Trạng thái:** Approved — Ready for Multi-Agent Execution

---

## 1. Quyết định kiến trúc đã chốt (Feature Freeze)

| Hạng mục | Quyết định từ cố vấn |
| :--- | :--- |
| **Tray UI** | **Phương án A:** Giữ `agent/tray/tray_app.py` (chạy in-process trong user session, tránh lỗi Session 0 của Windows Service). **Không merge** `feature/dashboard-finalize`; chỉ nhặt chọn lọc phần dialog & ngưỡng cảnh báo hữu ích vào `agent/tray/`, không kèm `.pyc`. |
| **Vệ sinh Git** | Tạo tag backup `pre-cleanup`, cập nhật `.gitignore` (`node_modules/`, `__pycache__/`, `*.pyc`, `.env`), gỡ `dashboard/node_modules` khỏi git index (`git rm -r --cached`), commit sạch trên `develop`. **Không rewrite history** trước bảo vệ. |
| **Môi trường Demo** | VirtualBox NAT + `10.0.2.2` (bật `VBoxManage modifyvm "<TenVM>" --nat-localhostreachable1 on`), Backend bind `127.0.0.1:8000`, **Ed25519 thật**, **DNS port 53 thật** (không dùng `5353`), có snapshot VM và script khôi phục DNS `restore-dns.ps1`. |

---

## 2. Danh sách rủi ro P0 / P1 cần vá

### P0 (Có thể làm hỏng demo)
- **Session 0:** Demo chạy Agent in-process trong phiên người dùng có quyền elevated (không chạy dạng Windows Service Session 0).
- **Mất mạng sau khi Agent crash/kill/reboot:** Lưu trạng thái DNS gốc của từng adapter (kể cả cờ DHCP) xuống đĩa trước khi đổi sang `127.0.0.1`; tự khôi phục khi thoát, khi khởi động lại sau crash, và cung cấp script khôi phục khẩn `agent/scripts/restore-dns.ps1`.
- **DNS bypass / loop / cache cũ:** Ngăn upstream loop (không trỏ upstream về `127.0.0.1`/chính proxy), xử lý IPv6 DNS & DoH (tài liệu + script cấu hình cho VM), và `ipconfig /flushdns` sau khi đổi policy.

### P1 (Giảng viên dễ hỏi về bảo mật)
- **Anti-replay & Cross-child/device policy binding:** Agent phải từ chối policy có `version < current_version` (replay policy cũ) và từ chối policy có `child_id` khác với `child_id` đã ghép nối.
- **Bảo mật khóa & secrets:** Private key Ed25519, `.env`, file `.db`/`.sqlite3` tuyệt đối không nằm trong Git; DPAPI token giữ user scope hoặc siết ACL.
- **Auth / IDOR / CSV injection:** Kiểm chứng test phủ định cho IDOR giữa 2 phụ huynh, CSRF, sai Origin, pairing code dùng lại/hết hạn, rate limit; chống **CSV Formula Injection** (`=`, `+`, `-`, `@`) khi xuất CSV báo cáo.

---

## 3. Kế hoạch phân công Multi-Agent (kèm phân tầng Model T1–T4)

### Wave 0 — Vệ sinh Git (Coordinator / `qa-integrator` T2)
1. `git tag pre-cleanup`
2. Bổ sung `.gitignore` (`node_modules/`, `__pycache__/`, `*.pyc`, `.env`, `*.sqlite3`, `*.db`, `backend/data/`, `freelance-radar/`)
3. `git rm -r --cached dashboard/node_modules` và commit sạch

### Wave 1 — Triển khai song song 3 Module (Disjoint Directories)
- **`tv1-windows-agent` (`agent/`, Model: `Gemini Neon (High)` cho T4 DNS/Anti-Replay + `flash` cho T2 Tray dialog):**
  - **[T4]** Nâng cấp `WindowsDNSConfigurator` trong `agent/core/dns_proxy.py`: lưu/khôi phục DNS gốc từng adapter (kể cả cờ DHCP) vào file JSON bền vững khi crash/reboot, chống upstream loop (`127.0.0.1`/`::1`), gọi `ipconfig /flushdns` khi đổi policy, kèm `agent/scripts/restore-dns.ps1` + hướng dẫn tắt DoH/IPv6 DNS trên VM.
  - **[T3]** Chống replay policy (`policy_version < current_version`) và kiểm tra khớp `child_id` trong `agent/service/policy_sync.py` & `agent/service/agent_service.py`, fail-closed khi chữ ký sai + unit test.
  - **[T2]** Nhặt cải tiến dialog nhập lý do (xin thêm giờ / báo chặn nhầm) và ngưỡng cảnh báo rõ ràng từ nhánh TV3 vào `agent/tray/tray_app.py` (không kéo Local IPC server `8765`, không kéo `.pyc`) + unit test.
- **`tv2-backend-security` (`backend/`, Model: `Gemini Carbon (High)` cho T3 Security + `flash` cho T1/T2 scripts):**
  - **[T3]** Kiểm tra & bổ sung test phủ định (IDOR, CSRF, sai Origin, pairing dùng lại/hết hạn, rate limit) và kiểm tra/vá **CSV Formula Injection** trong `backend/app/api/reports.py` (nếu có export CSV).
  - **[T2]** Kiểm tra sạch secret (`.env`, private key, `.db`) trong repo; viết script tạo khóa Ed25519 demo & seed dữ liệu demo (`scripts/seed_demo.py`).
  - **[T1]** Viết `scripts/run-demo.ps1` (chạy Alembic `upgrade head`, seed demo, chạy `uvicorn` trên `127.0.0.1:8000`).
- **`tv3-dashboard-ui` (`dashboard/`, Model: `flash` cho T2):**
  - **[T2]** Kiểm tra `dashboard/src/services/apiClient.js` chống CSV formula injection phía client (nếu xuất CSV từ frontend), đảm bảo `package.json`/`vite build` sạch trên Windows, trạng thái Online/Offline + Active Policy hiển thị rõ trong Real API Mode.
  - **[T1]** Không thêm trang mới.

### Wave 2 — Cổng kiểm thử cuối (`qa-integrator`, Model: `flash` / `Gemini Neon (Medium)`)
- Chạy lại toàn bộ 3 bộ test (`agent/tests`, `backend/tests`, `dashboard/tests` + `vite build`) và live E2E sau khi vá.
- Kiểm tra danh sách kiểm thử bảo mật (replay policy, sai `child_id`, sai chữ ký, IDOR, CSRF, DNS rollback dry-run) và xuất `docs/advisor/review-summary.md` gửi lại Claude Free duyệt lần cuối.
