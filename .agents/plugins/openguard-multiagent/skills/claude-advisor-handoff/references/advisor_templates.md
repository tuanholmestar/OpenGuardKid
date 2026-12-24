# Claude Advisor Handoff Templates

## 1. Template for `docs/advisor/brief.md` (Paste 1-shot into Claude Free)

```markdown
Bạn đóng vai **Cố vấn Kiến trúc & Bảo mật (Principal Architect & Security Advisor)** cho dự án **OpenGuard Kids** (hệ thống quản lý máy tính trẻ em trên Windows gồm 3 module độc lập: `agent/` TV1 Windows Agent, `backend/` TV2 FastAPI + SQLite/Alembic, `dashboard/` TV3 React + Vite).

Hãy đánh giá ngắn gọn, sắc nét và trả lời đúng theo 4 mục cố định để đội Multi-Agent của tôi thực thi ngay:
1. **Quyết định kiến trúc (Decision):** Chọn phương án tối ưu & lý do ngắn gọn.
2. **Rủi ro & Bảo mật (Risks & Edge Cases):** Các bẫy về bảo mật (Auth/CSRF/Ed25519/DPAPI), đồng bộ mạng/offline, hoặc nguyên tắc riêng tư NT1–NT6.
3. **Phân việc chi tiết theo module:**
   - **TV1 (`agent/`):** ... (ghi rõ độ khó T1–T4)
   - **TV2 (`backend/`):** ... (ghi rõ độ khó T1–T4)
   - **TV3 (`dashboard/`):** ... (ghi rõ độ khó T1–T4)
4. **Tiêu chí nghiệm thu cho QA (`qa-integrator`):** Các test case bắt buộc phải pass.

---

### Bối cảnh & Mục tiêu
- **Vấn đề cần cố vấn:** <mô tả 2–4 dòng>
- **Ràng buộc hiện có:** <schema / API / nguyên tắc NT1–NT6 / tiến độ>

### Trích dẫn kỹ thuật liên quan
- `path/to/file`: <tóm tắt ngắn interface/contract, không dán cả file dài>

### Các phương án đang cân nhắc
- **Phương án A:** ... (Ưu / Nhược)
- **Phương án B:** ... (Ưu / Nhược)

### Câu hỏi cần chốt
1. ...
2. ...
```

---

## 2. Template for `docs/advisor/decision.md`

```markdown
# Advisor Decision Record — <Topic>

- **Ngày:** YYYY-MM-DD
- **Cố vấn:** Claude (Free)
- **Trạng thái:** Approved / Executing / Verified

## Chỉ đạo từ cố vấn
<Dán nguyên văn phần quyết định, rủi ro, phân việc TV1/TV2/TV3 và tiêu chí QA từ Claude>
```

---

## 3. Template for `docs/advisor/review-summary.md` (Optional 1-shot sign-off)

```markdown
Đội Multi-Agent đã thực thi xong chỉ đạo của bạn cho hạng mục **<Topic>**. Nhờ bạn review nhanh lần cuối (chỉ ra nếu còn lỗ hổng hoặc điểm thiếu):

### File đã thay đổi
- **TV1 (`agent/`):** ...
- **TV2 (`backend/`):** ...
- **TV3 (`dashboard/`):** ...

### Kết quả kiểm thử (`qa-integrator`)
- Agent (`agent/tests`): X passed, Y skipped, 0 failed
- Backend (`backend/tests`): X passed, 0 failed
- Dashboard (`dashboard/tests` + `vite build`): X passed, build OK
- Live E2E: PASS / N/A

### Ghi chú / Giới hạn còn lại (nếu có)
- ...
```
