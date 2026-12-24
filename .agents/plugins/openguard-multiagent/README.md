# OpenGuard Kids Multi-Agent Team Plugin

Workspace plugin cài sẵn hệ thống **Multi-Agent** cho dự án **OpenGuard Kids**, chia đúng theo 3 module song song (TV1 / TV2 / TV3) + 1 agent kiểm thử tích hợp (QA).

## Thành phần trong plugin

| Thành phần | Đường dẫn | Vai trò |
| :--- | :--- | :--- |
| **Coordinator Rules** | `rules/AGENTS.md` | Quy tắc phân vùng thư mục, contract API, bảo mật & quyền riêng tư NT1–NT6 |
| **TV1 Agent** (`tv1-windows-agent`) | `agents/tv1-windows-agent.md` | Phụ trách `agent/` (Screen-time, Process Controller, DNS Proxy, SQLite, Service & Tray) |
| **TV2 Agent** (`tv2-backend-security`) | `agents/tv2-backend-security.md` | Phụ trách `backend/` & `docs/API_CONTRACT.md` (FastAPI, SQLAlchemy, Alembic, Security) |
| **TV3 Agent** (`tv3-dashboard-ui`) | `agents/tv3-dashboard-ui.md` | Phụ trách `dashboard/` (React/Vite/Tailwind, Mock & Real API, NT1–NT6 UI) |
| **QA Agent** (`qa-integrator`) | `agents/qa-integrator.md` | Kiểm thử read-only cả 3 tầng, kiểm tra lệch contract và test E2E |
| **Orchestrator Skill** | `skills/multiagent-orchestrator/SKILL.md` | Quy trình điều phối chạy song song nhiều agent và kiểm thử tự động |
| **Claude Advisor Skill** | `skills/claude-advisor-handoff/SKILL.md` | Tạo brief 1 lượt hỏi **Claude Free** làm cố vấn & tự đọc quyết định để chia việc cho TV1/TV2/TV3/QA |

## Phân tầng Model theo vai trò & độ khó (tối ưu token)

| Mức độ task | Model được chọn tự động | Áp dụng cho |
| :--- | :--- | :--- |
| **T1 — Rất dễ (ít token nhất)** | `flash_lite` / `Gemini Hydrogen (Low)` | Tìm file, đọc log, sửa text/CSS nhỏ, chạy lại bộ test |
| **T2 — Dễ / Trung bình** | `flash` / `Gemini Hydrogen (Medium)` | Sửa giao diện Dashboard, viết unit test, chạy `qa-integrator` định kỳ |
| **T3 — Khó** | `Gemini Carbon (Medium)` / `Gemini Carbon (High)` | Tích hợp Real API (`apiClient.js`), SQLite outbox, Process Controller, migration |
| **T4 — Rất khó / Bảo mật** | `pro` / `Gemini Neon (High)` | Auth/CSRF/Argon2id, Ed25519/DPAPI, DNS Proxy, debug race-condition / concurrency |

**Mặc định theo từng vai trò** (tự hạ model khi task dễ, tự nâng khi task khó):
- `qa-integrator`: `flash` (hạ `flash_lite` nếu chỉ chạy test; nâng `Gemini Neon (Medium)` nếu audit bảo mật)
- `tv3-dashboard-ui`: `flash` (hạ `flash_lite` cho CSS/copy; nâng `Gemini Carbon (High)` cho Real API phức tạp)
- `tv1-windows-agent`: `Gemini Carbon (Medium)` (hạ `flash` cho unit test; nâng `Gemini Neon (High)` cho Win32/DPAPI/DNS)
- `tv2-backend-security`: `Gemini Carbon (High)` (hạ `flash` cho test/docs; nâng `Gemini Neon (High)` cho Auth/CSRF/Ed25519/DB)

## Cách sử dụng

1. **Gọi làm song song nhiều phần:** Nhắn trực tiếp trong chat, ví dụ:
   - *"Giao `tv1-windows-agent` thêm tính năng X ở Agent và `tv2-backend-security` thêm API Y ở Backend song song, xong cho `qa-integrator` kiểm thử."*
   - *"Chỉ định rõ model nếu muốn ghi đè: cho `tv3-dashboard-ui` dùng Hydrogen sửa CSS, còn `tv2-backend-security` dùng Neon High kiểm tra CSRF."*
   - *"Chạy `multiagent-orchestrator` để audit lỗi toàn dự án có giới hạn trần token (`with_budget`)."*
2. **Chạy nhóm tác tử tự trị cho task lớn:** Gõ lệnh `/teamwork` trong khung chat.
3. **Bật / tắt plugin:** Mở mục **Plugins / Customizations** trong Antigravity để bật/tắt toàn bộ gói `openguard-multiagent` chỉ bằng 1 công tắc.
