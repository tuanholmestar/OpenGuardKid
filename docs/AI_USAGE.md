# AI Usage & Verification Record — OpenGuard Kids

**Repository:** `https://github.com/tuanholmestar/OpenGuardKid`  
**Last Updated:** 2026-12-28  
**Branch:** `feature/requirements-completion`

---

## 1. Nguyên tắc sử dụng AI trong đồ án

AI được sử dụng với vai trò **trợ lý kỹ thuật (coding, QA, documentation assistant)** trong suốt quá trình phát triển và kiểm toán hoàn thiện đồ án OpenGuard Kids:

- Không gửi secret, mật khẩu thật, token sản xuất, hoặc dữ liệu cá nhân của người dùng cho AI.
- Không chấp nhận mã nguồn tạo hành vi ẩn (stealth), keylogger, chụp màn hình, hoặc thu thập URL đầy đủ trái nguyên tắc **NT1–NT6**.
- Mọi kết quả kiểm thử và số liệu benchmark đều được **chạy trực tiếp trên môi trường thật** và xuất log lưu tại `docs/evidence/`; tuyệt đối không bịa số liệu hoặc giả lập kết quả VM.
- Không ghi nhận tỷ lệ đóng góp cá nhân tự suy diễn; nhóm dự án tự quản lý phân công thực tế.

## 2. Phạm vi hỗ trợ của AI & Cách xác minh

| Hạng mục | Hỗ trợ của AI | Cách xác minh thực tế |
|---|---|---|
| Audit toàn hệ thống (Backend, Agent, Dashboard) | Rà soát luồng DNS Proxy, App Blocking, Quota, WebSocket 403, Policy Ed25519, Dashboard UI & Time Sync (M6) | Đọc trực tiếp source code, đối chiếu với `docs/API_CONTRACT.md` và chạy toàn bộ test suite |
| Sửa lỗi WebSocket 403 & Polling fallback | Xác định nguyên nhân token hết hạn trên `/ws/agent` gây 403 pre-accept; bổ sung cơ chế `on_auth_refresh` + tự kết nối lại khi heartbeat làm mới token | Kiểm chứng bằng unit & integration test trong `agent/tests/` và `backend/tests/` |
| Sửa lỗi ProcessController & Quota (`terminated=False`) | Bổ sung kết thúc cả tiến trình con (child process tree), tách rõ `monitor` vs `enforcement` mode, chống spam sự kiện `blocked_app` trùng lặp | Kiểm chứng qua `pytest agent/tests` với mock process & safe process scenarios |
| Cải thiện Dashboard Filtering & Sync Banner | Ngăn lỗi tạo nhầm `example.com.exe` ở tab Ứng dụng, hiển thị số lượng tên miền tùy chỉnh & trạng thái đồng bộ policy | Chạy `node --test dashboard/tests/*.mjs` và `npm run build` |
| Bộ script nghiệm thu & Benchmark M4 | Xây dựng `tools/acceptance/*.ps1` và `benchmark_runner.py` (≥ 30 mẫu/phép đo) | Chạy thực tế trên môi trường Windows, xuất `docs/evidence/benchmark_*.csv`, `benchmark_summary.json`, `benchmark_summary.md` |
| Báo cáo kỹ thuật mạng M1–M6 & Nghiệm thu | Biên soạn `docs/BaoCaoKyThuatMang.md` (xuất `.docx`, `.pdf`) và `docs/FINAL_ACCEPTANCE_REPORT.md` | Đối chiếu từng bảng số liệu với log/CSV thật trong `docs/evidence/`, đánh dấu rõ mục `PENDING` cần thao tác trên VM |

## 3. Liên kết bằng chứng kiểm chứng

- Bộ script nghiệm thu tự động: `tools/acceptance/`
- Log kiểm thử & dữ liệu benchmark thật: `docs/evidence/`
- Báo cáo kỹ thuật mạng M1–M6: `docs/BaoCaoKyThuatMang.md`, `docs/BaoCaoKyThuatMang.docx`, `docs/BaoCaoKyThuatMang.pdf`
- Báo cáo nghiệm thu tổng hợp: `docs/FINAL_ACCEPTANCE_REPORT.md`
