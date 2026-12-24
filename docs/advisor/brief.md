Bạn đóng vai **Cố vấn Kiến trúc & Bảo mật (Principal Architect & Security Advisor)** cho dự án đồ án Mạng Máy Tính **OpenGuard Kids** (hệ thống đồng hành & quản lý máy tính trẻ em trên Windows theo 6 nguyên tắc minh bạch NT1–NT6, gồm 3 module: `agent/` TV1 Windows Agent, `backend/` TV2 FastAPI + SQLite/Alembic, `dashboard/` TV3 React + Vite).

Tôi đang vận hành đội **Multi-Agent trên Antigravity** (4 subagent: `tv1-windows-agent`, `tv2-backend-security`, `tv3-dashboard-ui`, `qa-integrator`, phân tầng model từ T1 nhẹ đến T4 nặng). Hãy đánh giá tiến độ hiện tại và trả lời ngắn gọn, sắc nét theo đúng **4 mục cố định** để tôi dán lại cho đội Multi-Agent thực thi ngay:

1. **Đánh giá tổng quan & Quyết định kiến trúc (Decision):** Đánh giá mức độ sẵn sàng hiện tại và chốt phương án cho 3 vấn đề tồn đọng bên dưới.
2. **Rủi ro & Bảo mật cần ưu tiên (Risks & Edge Cases):** Điểm yếu cần vá trước khi demo/bảo vệ đồ án (Auth/CSRF/Ed25519/DPAPI, DNS rollback, Windows Firewall/VM, quyền riêng tư NT1–NT6).
3. **Kế hoạch phân việc ưu tiên theo module (ghi rõ độ khó T1–T4):**
   - **TV1 (`agent/`):** ...
   - **TV2 (`backend/`):** ...
   - **TV3 (`dashboard/`):** ...
4. **Checklist nghiệm thu cho `qa-integrator` & Kịch bản Demo 2 máy (Host Phụ huynh ↔ VM Trẻ em).**

---

### 1. Tiến độ hiện tại của dự án (cập nhật 2026-12-24, nhánh `origin/develop` `70bdabe`)

- **TV1 — Windows Agent & Network (`agent/`, ~95%):**
  - Đã hoàn thiện 5 mảng: Screen-time Counter (`core/activity.py` Win32 active/idle 5p/locked), Policy 7×48 + custom blocked/allowed domains + Ed25519 fail-closed (`core/policy.py`, `core/crypto.py`, `service/policy_sync.py`), Process Controller chống đổi tên bằng SHA-256 + whitelist hệ thống (`core/process_controller.py`), Local UDP DNS Proxy RFC 1035 + NT6 allowlist + SafeSearch + log domain-only (`core/dns_proxy.py`), SQLite WAL offline cache/outbox (`storage/event_store.py`), Pairing/Heartbeat/Events/Commands ACK/Access Requests (`service/backend_sync.py`), Windows Service & Tray UI (`service/windows_service.py`, `tray/tray_app.py`).
  - Kiểm thử: **175 passed, 0 failed** (standalone `agent/venv`) + **6/6** canonical parity passed.
- **TV2 — Backend & Security (`backend/`, ~98%):**
  - FastAPI + SQLAlchemy + Alembic (migration mới nhất `f7g8h9i0j1k2` thêm `blocked_domains_json`/`allowed_domains_json`).
  - Đủ Auth (Argon2id, Cookie HttpOnly `ogk_session`, double-submit `ogk_csrf`, `Origin` validation), Children/Devices/Pairing (HMAC-SHA256)/Heartbeat/Policies (versioning + SHA-256 + Ed25519)/Events (Idempotency-Key)/Commands/Reports/Access Requests/Audit Log.
  - Vừa vá xong lỗi `get_db()` thiếu `db.commit()`/`rollback()` và lỗi `config.py` bỏ qua env `DATABASE_URL`.
  - Kiểm thử: **391/391 passed** + **Live `uvicorn` E2E PASS 100%** (`pairing=200`, `event=201`, `audit_logs=7`).
- **TV3 — Dashboard & Frontend (`dashboard/`, ~90%):**
  - React 18 + Vite 5 + Tailwind: đủ các trang Landing, Login/Register, Overview, ChildrenAndDevices, Schedule 7×48, Filtering (apps/categories/custom domains NT6), ReportsAndAudit (CSV/PDF), ChildView.
  - Đã hỗ trợ cả Mock Mode và Real API Mode (`changeOrigin: false` trong `vite.config.js`), **17/17 tests passed**, `vite build` OK.

---

### 2. Ba vấn đề tồn đọng cần cố vấn chốt phương án

1. **Xung đột 2 bản Tray UI (nhánh `origin/feature/dashboard-finalize` `74ff72b` chưa merge):**
   - **Phương án A:** Giữ `agent/tray/tray_app.py` (đang chạy in-process cùng `agent/main.py` trên `develop`, đã nối trực tiếp `AgentService` & `submit_access_request`), chỉ nhặt các cải tiến giao diện dialog/ngưỡng cảnh báo từ nhánh TV3 nếu cần.
   - **Phương án B:** Bổ sung Local IPC HTTP server (`127.0.0.1:8765`, header `X-Local-Token`) vào Agent Service để chạy tách tiến trình với bộ `agent/tray/main.py` + `dialogs.py` + `ipc_client.py` của TV3.
2. **Vệ sinh Git & Đóng gói chạy đa máy:**
   - Hiện `dashboard/node_modules/` (chứa binary Linux của Rollup/esbuild) đang bị track trong Git khiến máy Windows lỗi khi chạy Vite; nhánh `feature/dashboard-finalize` cũng commit nhầm 6 file `.pyc` và đặt test ở `tests/tests/`.
   - Cần chốt thứ tự dọn repo an toàn trước khi nộp bài/bảo vệ.
3. **Kiến trúc Demo bảo vệ (Máy thật làm Phụ huynh ↔ Máy ảo VirtualBox Windows làm Trẻ em):**
   - Đã cài VirtualBox 7.2.24 trên máy Windows Home; định chạy Backend (`0.0.0.0:8000`) + Dashboard Real API trên máy thật và Windows Agent trong VM nối về `http://10.0.2.2:8000`.
   - Cần chốt cấu hình tối ưu cho demo (bật Ed25519 thật hay dev mode, DNS Proxy port `53` thật hay `5353`, xử lý khôi phục DNS khi tắt Agent, và các kịch bản demo ấn tượng nhất trong 5–7 phút).

---

### 3. Câu hỏi cần chốt ngay
1. Chọn **Phương án A hay B** cho Tray UI?
2. Thứ tự 3–5 việc quan trọng nhất cần làm từ nay tới lúc bảo vệ để đạt điểm tối đa về **Mạng máy tính & Bảo mật** (tránh sa đà tính năng thừa)?
3. Đề xuất **kịch bản demo 5 phút** rõ từng bước giữa máy Phụ huynh và máy ảo Trẻ em để chứng minh trọn vẹn luồng hệ thống?
