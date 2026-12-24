# Báo cáo Kiểm thử & Ghi nhận Bug (QA Report)

**Dự án:** OpenGuard Kids  
**Ngày kiểm thử:** 2026-12-24  
**Phạm vi kiểm tra:** Tất cả các nhánh remote sau khi `git fetch --all --prune`:
- `origin/demo` (`1a8f71d` — đã merge PR #3 từ `fix/backend-quota-usage-null-policy`)
- `origin/develop` (`7345990`)
- `origin/Windows-Agent` (`15912a6`)
- `origin/feature/dashboard-finalize` (`74ff72b`)

---

## 1. Tổng hợp kết quả chạy kiểm thử

| Phân hệ / Bộ kiểm thử | Môi trường chạy | Trước khi sửa | Sau khi sửa (trên nhánh `demo`) |
|---|---|---:|---:|
| **Backend Unit & API** (`backend/tests`) | Python 3.11 + SQLite WAL | 390 passed, **1 failed** | **391 passed, 0 failed** |
| **Agent Unit Tests** (`agent/tests`) | `agent/venv` độc lập | 175 passed, **2 failed**, 2 skipped | **175 passed, 0 failed**, 4 skipped |
| **Agent–Backend Canonical Parity** (`test_policy_integrity_domains.py`) | Full venv (có `sqlalchemy`) | 6 passed | **6 passed, 0 failed** |
| **Dashboard Tests** (`dashboard.test.mjs` + `dashboard.real.test.mjs`) | Node.js `node --test` | 17 passed, 0 failed | **17 passed, 0 failed** |
| **Dashboard Production Build** (`vite build`) | Vite 5.4.21 (Windows) | Built OK (0 errors) | **Built OK (0 errors)** |
| **Live Server E2E** (`uvicorn backend.app.main:app`, không override) | Live HTTP `127.0.0.1:8009` | **FAIL** (422 pairing rollback & 500 DB schema) | **PASS 100%** (`pairing=200`, `event=201`, `audit_logs=7`) |
| **TV3 Tray Tests** (`origin/feature/dashboard-finalize:tests/tests/test_tray_ipc_and_warnings.py`) | Chạy cô lập | 13 passed (nhưng có 3 lỗi tích hợp) | Ghi nhận BUG-05, BUG-06, BUG-07 |

---

## 2. Danh sách Bug đã phát hiện

### BUG-01 — [Critical] Mất dữ liệu Pairing, Single Event và Audit Log khi chạy `uvicorn` thật (thiếu `db.commit()`)
- **Trạng thái:** ✅ **Đã sửa trên nhánh `demo`**
- **Phạm vi / File liên quan:**
  - `backend/app/core/database.py` (`get_db()`)
  - `backend/app/api/pairing.py` (`generate_pairing_code`)
  - `backend/app/api/events.py` (`ingest_event`)
  - `backend/app/services/audit_log.py` (`create_audit_log`)
- **Mô tả & Nguyên nhân:**
  - `get_db()` chỉ gọi `db.close()` mà không `db.commit()` khi request thành công (và không `db.rollback()` khi có lỗi).
  - Trong khi đó, `create_pairing_code()`, `ingest_event()` và `create_audit_log()` (được gọi **sau** `db.commit()` ở các route khác) chỉ gọi `db.flush()`.
  - Khi chạy pytest (`conftest.py`), tất cả request trong 1 test dùng chung 1 `Session` nên bug bị che khuất. Khi chạy server thật (`uvicorn backend.app.main:app`), mỗi HTTP request mở một `SessionLocal()` riêng; đóng session mà chưa commit sẽ **tự động rollback** mã pairing, single event và toàn bộ audit log.
- **Tái hiện trước khi sửa:**
  1. Chạy `uvicorn backend.app.main:app --port 8009`.
  2. Gọi `POST /pairing/generate` → trả về `200 OK` kèm mã 8 ký tự (VD: `XT4PSZ68`).
  3. Gọi ngay `POST /pairing/verify` với mã vừa tạo → trả về **`422 {"detail":"Invalid pairing code"}`**.
- **Cách đã sửa:**
  - Bổ sung `db.commit()` / `db.rollback()` vào `get_db()` trong `backend/app/core/database.py`.
  - Bổ sung `db.commit()` tường minh cuối `generate_pairing_code()` (`backend/app/api/pairing.py`) và `ingest_event()` (`backend/app/api/events.py`).
- **Xác minh sau sửa:** Chạy lại `uvicorn backend.app.main:app` thật → `POST /pairing/verify` trả `200`, `POST /events` trả `201` (lưu bền vào DB), `GET /audit-logs` ghi nhận đủ `7` bản ghi.

---

### BUG-02 — [High] `backend/app/core/config.py` bỏ qua biến môi trường `DATABASE_URL`
- **Trạng thái:** ✅ **Đã sửa trên nhánh `demo`**
- **Phạm vi / File liên quan:** `backend/app/core/config.py` (dòng 49)
- **Mô tả & Nguyên nhân:**
  - File cấu hình gán cứng `DATABASE_URL = f"sqlite:///{DATABASE_PATH.as_posix()}"`, không đọc `os.getenv("DATABASE_URL")` dù tài liệu `backend/.env.example` có khai báo biến này.
  - Hệ quả: mọi script/launcher/E2E truyền `DATABASE_URL` riêng đều bị trỏ nhầm vào `backend/data/openguard_kids.db`. Nếu file DB cũ tồn tại từ trước migration `f7g8h9i0j1k2_add_policy_domain_columns.py`, lệnh `POST /children/{id}/policies` sẽ lỗi **`500 Internal Server Error` (`table policies has no column named blocked_domains_json`)**.
- **Cách đã sửa:**
  - Cập nhật thành `DATABASE_URL = os.getenv("DATABASE_URL", "").strip() or f"sqlite:///{DATABASE_PATH.as_posix()}"`.

---

### BUG-03 — [Medium] Test `test_list_devices_success` bị fail ngẫu nhiên trên Windows do trùng timestamp
- **Trạng thái:** ✅ **Đã sửa trên nhánh `demo`**
- **Phạm vi / File liên quan:** `backend/tests/test_devices.py` (`TestDevicesList.test_list_devices_success`)
- **Mô tả & Nguyên nhân:**
  - Test tạo `device1` và `device2` liên tiếp không gán `created_at`. Do độ phân giải đồng hồ hệ thống trên Windows (~15.6 ms), hai bản ghi có cùng `created_at`, khiến truy vấn `ORDER BY created_at DESC` trả về `Device 1` trước `Device 2` → `AssertionError: assert 'Device 1' == 'Device 2'`.
- **Cách đã sửa:**
  - Gán `created_at` tách biệt rõ (`now - timedelta(seconds=10)` cho `device1` và `now` cho `device2`).
- **Xác minh sau sửa:** Toàn bộ `backend/tests` đạt **391/391 passed**.

---

### BUG-04 — [Medium] 2 unit test trong `agent/tests` bị lỗi `ModuleNotFoundError: sqlalchemy` khi chạy độc lập trong `agent/venv`
- **Trạng thái:** ✅ **Đã sửa trên nhánh `demo`**
- **Phạm vi / File liên quan:** `agent/tests/test_policy_integrity_domains.py` (dòng 126–142)
- **Mô tả & Nguyên nhân:**
  - Hai test `test_parity_agent_and_backend_canonical_with_domains` và `test_parity_agent_and_backend_canonical_empty_domains` import trực tiếp `backend.app.services.policy_integrity` (kéo theo `sqlalchemy`). Khi chạy `pytest agent/tests` trong `agent/venv` độc lập (chỉ cài `agent/requirements.txt`), cả 2 test fail với `ModuleNotFoundError: No module named 'sqlalchemy'`.
- **Cách đã sửa:**
  - Thêm `pytest.importorskip("sqlalchemy")` ở đầu 2 test kiểm tra parity liên tầng: trong `agent/venv` độc lập sẽ skip sạch sẽ (0 fail), còn trong môi trường full/CI có `sqlalchemy` vẫn chạy đủ 6/6 test parity và pass.

---

### BUG-05 — [High] Xung đột `agent/tray/` giữa nhánh `origin/feature/dashboard-finalize` và `origin/demo`
- **Trạng thái:** ⚠️ **Cần nhóm thống nhất (chưa merge `feature/dashboard-finalize` commit `74ff72b` vào `demo`)**
- **Phạm vi / File liên quan:**
  - `origin/demo`: `agent/tray/__init__.py`, `agent/tray/tray_app.py` (TV1 — `AgentTrayApp`, `NotificationDispatcher`)
  - `origin/feature/dashboard-finalize` (`74ff72b`): `agent/tray/__init__.py`, `agent/tray/main.py`, `agent/tray/dialogs.py`, `agent/tray/ipc_client.py`, `agent/tray/warning_logic.py` (TV3/zenn)
- **Mô tả:**
  - Hai nhánh đang có hai cài đặt Desktop Tray UI độc lập và đụng trực tiếp (add/add conflict) ở `agent/tray/__init__.py`.
- **Khuyến nghị:** Thống nhất chọn 1 kiến trúc Tray UI duy nhất (hoặc hợp nhất `dialogs.py` / `warning_logic.py` vào `agent/tray/tray_app.py`).

---

### BUG-06 — [High] Local IPC Client trong `feature/dashboard-finalize` trỏ tới server `127.0.0.1:8765` chưa tồn tại
- **Trạng thái:** ⚠️ **Mở (trên nhánh `origin/feature/dashboard-finalize`)**
- **Phạm vi / File liên quan:** `origin/feature/dashboard-finalize:agent/tray/ipc_client.py`
- **Mô tả:**
  - `LocalIPCClient` gọi `GET http://127.0.0.1:8765/status` và `POST http://127.0.0.1:8765/requests` (header `X-Local-Token`), nhưng dịch vụ Agent hiện không mở HTTP server cục bộ tại cổng `8765`. Do đó Tray UI trên nhánh này hiện chỉ chạy được ở chế độ giả lập (`TRAY_USE_MOCK=true`).
- **Khuyến nghị:** Nếu nhóm giữ kiến trúc tách tiến trình Tray ↔ Service, cần bổ sung Local IPC server trên `127.0.0.1:8765` trong `agent/service/`; nếu không, dùng trực tiếp `AgentTrayApp` đã tích hợp sẵn trong `agent/main.py`.

---

### BUG-07 — [Low] Commit file rác `__pycache__/*.pyc`, sai vị trí thư mục test và `dashboard/node_modules/` theo hệ điều hành
- **Trạng thái:** ⚠️ **Mở (cần dọn trước khi chốt release)**
- **Chi tiết:**
  1. Trên `origin/feature/dashboard-finalize` (`74ff72b`): commit nhầm 6 file binary `.pyc` trong `agent/tray/__pycache__/` và `tests/tests/__pycache__/`.
  2. File test tray nằm ở đường dẫn lồng bất thường `tests/tests/test_tray_ipc_and_warnings.py` thay vì `agent/tests/`.
  3. Trên `demo`/`develop`: thư mục `dashboard/node_modules/` đang bị commit thẳng vào git (với binary native bản Linux `@rollup/rollup-linux-x64` và `@esbuild/linux-x64`), khiến máy Windows không chạy được Vite nếu chưa cài thêm gói native Windows.
  4. Cảnh báo cấu hình nhẹ khi chạy `vite build` từ root repo: Tailwind báo thiếu `content` khi chạy sai working directory (chạy trong `dashboard/` là hết), và bundle JS chính `778 kB` > `500 kB` (chưa code-split).

---

## 3. Lưu ý vận hành Agent sau PR #3 (`origin/demo`)

- Từ commit `0a372b1` trên `origin/demo`, `agent/config.py` mặc định `OGK_ENV=production` và áp dụng cơ chế **fail-closed**: Agent sẽ từ chối chạy (`exit code 2`) nếu thiếu khóa công khai `OGK_ED25519_PUBLIC_KEY_PEM`.
- Khi chạy thử nghiệm cục bộ không dùng Ed25519 (chỉ kiểm tra SHA-256 checksum), cần đặt rõ 2 biến môi trường:
  ```powershell
  $env:OGK_ENV = "development"
  $env:OGK_ALLOW_CHECKSUM_ONLY_DEV = "1"
  ```
- Lưu ý: nếu nâng cấp từ database SQLite cũ (trước migration `f7g8h9i0j1k2`), cần chạy `alembic upgrade head` để bổ sung 2 cột `blocked_domains_json` và `allowed_domains_json` vào bảng `policies`.
