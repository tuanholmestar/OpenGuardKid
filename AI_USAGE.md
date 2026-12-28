# Nhật ký sử dụng AI (AI Usage Log)

**Đồ án:** OpenGuardKid (Hệ thống quản lý máy tính trẻ em)  
**Nhóm thực hiện:** Nhóm KKK / 25CTT1  
**Kho mã nguồn:** `https://github.com/tuanholmestar/OpenGuardKid`  
**Thời gian thực hiện:** 25/11/2026 – 28/12/2026  
**Nguyên tắc sử dụng:** AI chỉ đóng vai trò hỗ trợ gợi ý kiến trúc, sinh mã khung, gỡ lỗi, viết khung kiểm thử và rà soát tài liệu. Mọi mã nguồn, thiết kế, kết quả kiểm thử và số liệu trong báo cáo đều được các thành viên tự đọc hiểu, chỉnh sửa, kiểm chứng và chịu trách nhiệm.

## 0. Thông tin thành viên nhóm (3 người)

| Mã TV | Họ và tên | MSSV | Vai trò & Module phụ trách chính |
| :--- | :--- | :--- | :--- |
| **TV1** | Lê Bá Huy | 25120065 | Windows Agent & Network (`agent/`), Process Controller, Local DNS Proxy, tích hợp hệ thống & đóng gói |
| **TV2** | Trịnh Tuấn Hưng | 25120064 | Backend & Security (`backend/`), FastAPI, SQLAlchemy/Alembic, Auth/CSRF/Ed25519/AES-GCM, `docs/API_CONTRACT.md` |
| **TV3** | Tháng Hoàng Duy | 25120050  | Web Dashboard (`dashboard/`), Tray UI trẻ em (`agent/tray/`), kiểm thử UI & tài liệu hướng dẫn |

## 1. Công cụ AI đã sử dụng

| Công cụ | Phiên bản / Gói | Mục đích chính | Thành viên sử dụng |
| :--- | :--- | :--- | :--- |
| Gemini (Web / Antigravity) | Helium / Neon | Phân tích kiến trúc, sinh mã khung, gỡ lỗi đa module, rà soát tài liệu | TV1, TV2, TV3 |
| Claude | Miễn phí | Giải thích lỗi, phổ cập kiến thức, điều chỉnh câu chữ báo cáo | TV1, TV2, TV3 |

## 2. Chi tiết nhật ký sử dụng theo thành viên

| Ngày | Thành viên | Công cụ | Module / File liên quan | Nội dung nhờ AI hỗ trợ (tóm tắt prompt) | Phần nhóm tự chỉnh sửa & kiểm chứng |
| :--- | :--- | :--- | :--- | :--- | :--- |
| 25/11/2026 | TV2 | Gemini | Cấu trúc dự án, `.gitignore` | Gợi ý cấu trúc monorepo tách biệt `agent/`, `backend/`, `dashboard/` và danh sách file cần bỏ qua trong `.gitignore` | Tự tạo repo, dọn cấu trúc thư mục và push commit khởi tạo |
| 29/11/2026 | TV3 | Gemini | `dashboard/` | Gợi ý bố cục trang quản lý phụ huynh bằng React + Vite + Tailwind CSS và mock state ban đầu | Tự điều chỉnh luồng màn hình, màu sắc và chạy thử giao diện |
| 30/11/2026 | TV1 | Gemini | `agent/` | Gợi ý cấu trúc module Windows Agent (activity tracker, policy, storage, logging) theo nguyên tắc riêng tư NT1–NT6 | Tự kiểm tra chỉ ghi nhận tên ứng dụng và tên miền cấp 2, commit nhánh `Windows-Agent` |
| 05/12/2026 | TV2 | Gemini | `backend/app/main.py`, `backend/app/core/database.py`, `backend/alembic/` | Gợi ý khung FastAPI `/health`, cấu hình SQLAlchemy SQLite (WAL, foreign keys, busy timeout) và Alembic migration | Tự chạy migration, kiểm tra bảng DB và test endpoint bằng Swagger UI |
| 08/12/2026 | TV2 | Claude / Gemini | `backend/app/api/auth.py`, `backend/app/services/pairing.py`, `agent/service/pairing.py` | Tư vấn hardening bảo mật (checkpoint 8.2.1): Argon2id, Cookie HttpOnly + double-submit CSRF, ghép đôi mã 8 ký tự có pepper | Tự rà soát luồng đăng nhập/ghép đôi, viết test âm và kiểm tra mã lỗi 401/403/422 |
| 12/12/2026 | TV2 | Gemini | `backend/app/api/heartbeat.py` | Hỏi nguyên nhân Windows Agent gọi `/heartbeat` bị từ chối `403 Invalid origin` | Xác nhận endpoint Agent dùng Bearer token không cần check `Origin` trình duyệt, sửa và test lại  |
| 17/12/2026 | TV1 | Gemini | `agent/core/activity.py`, `agent/storage/event_store.py`, `agent/service/heartbeat.py`, `agent/service/policy_sync.py` | Gợi ý tích hợp bộ đếm screen-time, SQLite offline cache/outbox và vòng lặp đồng bộ heartbeat/policy | Tự chạy thử chu kỳ offline→online trên Windows, sửa lỗi đồng bộ và kiểm tra dữ liệu lưu cục bộ |
| 19/12/2026 | TV2 | Claude | `backend/app/api/events.py`, `commands.py`, `reports.py`, `access_requests.py` | Sinh khung CRUD/schema Pydantic cho sự kiện, lệnh điều khiển, báo cáo và yêu cầu xin thêm giờ/báo chặn nhầm | Tự đối chiếu `docs/API_CONTRACT.md`, kiểm tra quyền sở hữu parent→child→device và chạy pytest |
| 20/12/2026 | TV2 | Claude | `backend/app/services/events.py`, `backend/app/api/access_requests.py` | Rà soát chống gửi trùng (idempotency theo `(device_id, idempotency_key)`) và kiểm tra giả mạo `device_id` khi gửi access request | Tự bổ sung ràng buộc partial unique index và test case trả 200/403/409 |
| 20/12/2026 | TV3 | Gemini | `dashboard/src/mocks/mockData.js`, `dashboard/tests/dashboard.test.mjs`, `README_DASHBOARD.md`, `docs/PRIVACY.md` | Rà soát cấu trúc dashboard, tìm nguyên nhân 2 test fail (schema sự kiện 7 trường NT2, enum `ALLOWED_EVENT_TYPES`, fixture trùng `tiktok.com`) và soạn khung tài liệu | Tự sửa fixture/test, chạy `npm test` (4/4 pass), `npm run build` OK và tạo nhánh `feature/dashboard-finalize` |
| 21/12/2026 | TV1 | Gemini | `agent/core/process_controller.py`, `agent/core/dns_proxy.py`, `agent/service/windows_service.py`, `agent/service/heartbeat.py` | Hỗ trợ thiết kế Process Controller an toàn (không kill PID hệ thống), Local DNS Proxy UDP, Windows Service/schtasks và khớp path `/heartbeat` | Tự kiểm thử chặn app/domain, kiểm tra không chặn `*.edu.vn`/`tongdai111.vn`, chạy test agent |
| 21/12/2026 | TV2 | Gemini | `backend/app/api/reports.py`, `dashboard/vite.config.js`, `backend/tests/` | Tìm nguyên nhân báo cáo `quota-usage` lỗi khi trẻ chưa có policy và lỗi đăng nhập `403` qua Vite proxy (do `changeOrigin: true` đổi `Origin`) | Tự đổi `changeOrigin: false`, xử lý null policy, viết harness tái hiện lỗi pairing |
| 23/12/2026 | TV3 | Claude | `agent/tray/main.py`, `agent/tray/dialogs.py`, `agent/tray/ipc_client.py`, `agent/tray/warning_logic.py`, `agent/tests/` | Gợi ý kiến trúc đa luồng an toàn giữa `tkinter` + `pystray` (`queue.Queue` + `root.after`), logic cảnh báo 10/5/1 phút và khung unit test IPC | Tự thiết kế hộp thoại tiếng Việt (NT3, minh bạch NT6), chỉnh điều kiện reset cảnh báo khi cộng giờ thưởng, chạy `pytest` pass |
| 24/12/2026 | TV2 | Gemini | `agent/requirements.txt`, `agent/tray/` | Hỗ trợ tích hợp nhánh `integration/tray-ui` vào `develop` và bổ sung dependency `pystray`, `Pillow` | Tự xử lý xung đột merge, kiểm tra cài đặt gói trên Windows |
| 24/12/2026 | TV1 | Claude / Gemini | `backend/app/core/database.py`, `agent/scripts/harden-acl.ps1`, `agent/scripts/restore-dns.ps1` | Rà soát toàn hệ thống sau merge: lỗi quên commit DB session, chống DNS backup bị ghi đè, chống replay policy cùng version, khóa quyền NTFS ACL và CSV injection | Tự chạy `run-demo.ps1` thực tế, quét lộ secret, dọn `node_modules`/DB khỏi Git |
| 25/12/2026 | TV1 | Gemini | `dashboard/src/`, `dashboard/src/components/ChildView.jsx`, `PlayfulMascot.jsx` | Gợi ý redesign giao diện thân thiện trẻ em (bảng màu pastel storybook, linh vật Guardy SVG) và rà soát 17 bug QA khi kết nối Real API | Tự chỉnh CSS/UX từng trang, chạy test mock + real API và kiểm chứng luồng phụ huynh/trẻ em |
| 26/12/2026 | TV2 | Gemini | `backend/requirements.txt`, `backend/app/core/crypto.py`, `backend/alembic/` | Sửa lỗi thiếu `email-validator`, hoàn thiện mã hóa cột nhạy cảm AES-GCM (`OGK_AES_GCM_KEY`) và các bản sửa Phase 1 / F5 baseline | Tự chạy migration, kiểm tra mã hóa/giải mã không fallback plaintext và mở PR #4, #5 |
| 27/12/2026 | TV2 | Claude | `backend/`, `docs/` | Rà soát đáp ứng đầy đủ yêu cầu bảo mật bắt buộc F5 và tổng hợp báo cáo hoàn thành | Tự kiểm tra đối chiếu từng tiêu chí bảo mật, merge PR #6 |
| 27/12/2026 | TV1 | Gemini / Claude | `agent/service/ws_agent_client.py`, `backend/app/api/ws_agent.py`, `agent/core/http_client.py` | Gỡ lỗi 10 bug P0/P1 sau pull (WebSocket lệnh khẩn, AES-GCM, RBAC `child-view`, đóng gói) | Tự chạy bộ test hồi quy `test_p0_p1_regressions.py`, `test_ws_agent_client.py` và sửa lỗi |
| 27–28/12/2026 | TV1 | Gemini / Claude | `agent/`, `backend/`, `dashboard/`, `docs/` | Hoàn thiện wizard ghép đôi không cần PowerShell, bộ script deploy HTTPS nội bộ, đóng gói EXE cho máy trẻ em, hoàn tất các hạng mục Wave A F1–F5 | Tự rà soát README, kiểm thử trên môi trường thực tế và hợp nhất toàn bộ nhánh |
| 28/12/2026 | TV3 | Gemini | `AI_USAGE.md`, `/docs/BaoCao.docx` | Tổng hợp nhật ký sử dụng AI dựa trên lịch sử commit GitHub, rà soát chính tả và bố cục mục lục báo cáo | Thành viên tự kiểm tra lại thông tin cá nhân, đối chiếu commit, số liệu thực tế và hình ảnh demo |

## 3. Các ví dụ prompt tiêu biểu

- **Thiết kế Tray UI & logic cảnh báo (TV3):** *"Thiết kế kiến trúc `tkinter` + `pystray` an toàn đa luồng trên Windows/Linux sao cho vòng lặp polling 10 giây không làm treo giao diện, và viết `WarningTracker` cảnh báo ở mốc 10, 5, 1 phút nhưng tự reset khi phụ huynh cộng giờ thưởng."*
  - **Kết quả nhận được:** AI gợi ý chạy `pystray` và polling trên daemon thread, đẩy event qua `queue.Queue` về main thread xử lý bằng `root.after(200, ...)`, kèm lớp `WarningTracker` lưu tập ngưỡng đã cảnh báo.
  - **Điều chỉnh của nhóm:** Nhóm giữ nguyên cơ chế queue đa luồng, bổ sung hộp thoại tiếng Việt thân thiện cho học sinh tiểu học, thêm thông tin minh bạch NT1–NT6 và tự viết bộ unit test kiểm chứng trong `agent/tests/`.

- **Sửa lỗi tích hợp Dashboard–Backend qua Vite proxy (TV2):** *"Khi gọi `POST /auth/login` từ Dashboard (`localhost:5173`) qua Vite proxy sang FastAPI (`127.0.0.1:8000`) thì bị lỗi `403 Invalid origin`, nguyên nhân là gì?"*
  - **Kết quả nhận được:** AI giải thích `changeOrigin: true` trong Vite làm đổi header `Host`/`Origin` sang địa chỉ backend (`127.0.0.1:8000`), không khớp danh sách `ALLOWED_ORIGINS`.
  - **Điều chỉnh của nhóm:** Giữ `changeOrigin: false` trong `dashboard/vite.config.js`, thêm test hồi quy `BUG-03` trong `dashboard/tests/dashboard.test.mjs` và tự bổ sung handler trả `503 JSON` khi backend chưa bật để tránh hiển thị nhầm lỗi `500`.

- **Gỡ lỗi `Invalid CSRF token` & `500` thiếu khóa AES-GCM (TV3 & TV2):** *"Chạy song song backend và frontend cứ bị `Lỗi máy chủ (500)` khi gọi `/auth/me` hoặc `/children`, còn khi đăng nhập/đăng ký lại bị `Invalid CSRF token` sau khi reset DB."*
  - **Kết quả nhận được:** AI chỉ ra 3 nguyên nhân gốc: DB SQLite chưa chạy `alembic upgrade head`, backend không tự nạp `backend/.env` nên thiếu `OGK_AES_GCM_KEY`, và `require_csrf_or_origin` kiểm tra CSRF kể cả với cookie `ogk_session` đã hết hạn/chết.
  - **Điều chỉnh của nhóm:** Không tắt cơ chế mã hóa hay CSRF; nhóm chỉ bổ sung loader đọc `backend/.env` (dùng `setdefault`), exception handler trả thông báo rõ ràng (vẫn fail-closed), và chỉ kiểm tra CSRF ở `/auth/login` & `/auth/register` khi session còn hợp lệ. Tự test lại 6 kịch bản CSRF đều đạt.

- **Bảo mật Local DNS Proxy & Process Controller (TV1):** *"Kiểm tra rủi ro nếu tiến trình Agent tắt đột ngột khi đang trỏ DNS adapter Windows về `127.0.0.1`, và đảm bảo `ProcessController` không bao giờ tắt nhầm tiến trình hệ thống."*
  - **Kết quả nhận được:** AI đề xuất lưu `dns_backup.json` trước khi đổi DNS, phục hồi khi khởi động lại, kèm script PowerShell khôi phục khẩn cấp và allowlist PID/tên tiến trình Windows cốt lõi.
  - **Điều chỉnh của nhóm:** Nhóm giữ hướng fail-safe, viết `agent/scripts/restore-dns.ps1`, `vm-dns-hardening.ps1`, `harden-acl.ps1` và tự test khôi phục DNS trên máy ảo Windows 10.

## 4. Phần không sử dụng AI & cam kết đạo đức

- Không đưa dữ liệu nhạy cảm, mật khẩu, device token, khóa Ed25519/AES-GCM thật, file `.env` hoặc thông tin cá nhân vào công cụ AI.
- Không chấp nhận mã nguồn tạo hành vi ẩn, theo dõi bí mật, chụp màn hình, ghi phím gõ, thu thập nội dung riêng tư hoặc vượt quyền người dùng.
- Các bước cài đặt máy ảo Windows 10, cấu hình adapter DNS thực tế, đo đạc hiệu năng, chụp màn hình demo, quay video và kiểm thử tích hợp end-to-end đều do nhóm tự thực hiện.
- Cả nhóm hiểu rõ toàn bộ mã nguồn đã nộp và sẵn sàng giải trình trực tiếp khi vấn đáp.
