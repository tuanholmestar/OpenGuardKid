# AI Usage — OpenGuard Kids

**Project:** OpenGuard Kids  
**Date:** 2026-12-20  
**Branch:** `feature/dashboard-finalize` (TV3)  

---

## 1. How AI was used

AI was used as a **technical assistant** (per the work plan section 5, step 6: "AI là trợ lý"; section 11 DoD: "`AI_USAGE.md` ghi rõ AI đã hỗ trợ phần nào và nhóm đã xác minh ra sao"). The human (TV3) retained ownership of all decisions, ran all code, and verified all results.

### What AI helped with (TV3)

| Area | AI role | Human verification |
|------|---------|--------------------|
| Repository audit | Summarized existing dashboard structure, pages, components, apiClient, mockData, tests | Human re-read key files; confirmed vs actual code |
| Bug analysis | Identified 2 failing dashboard tests (mock event schema `id`/`policy_id` vs contract 7-field `event_id`; `ALLOWED_EVENT_TYPES` enum mismatch; duplicate `tiktok.com` fixture) | Human read test output, applied fixes, re-ran tests |
| Test fixes | Suggested exact edits to `mockData.js` (event fields) and `tests/dashboard.test.mjs` (enum + domain) | Human applied edits; `npm test` → 4/4 pass |
| Build check | Confirmed `npm run build` succeeds | Human ran build; output captured |
| Branch/commit | Advised on branch `feature/dashboard-finalize`, excluding `backend/pyproject.toml` (TV2 work), adding `dist/` to `.gitignore` | Human ran git commands; commit `80d6193` created |
| Documentation | Drafted `README_DASHBOARD.md`, `docs/PRIVACY.md`, this file | Human reviewed against work plan and API_CONTRACT |

### What AI did NOT do

- Did **not** write production dashboard UI code beyond the test/fixture fixes above (the existing UI was already written by the human/team).
- Did **not** modify `/backend` or `/agent` (TV3 scope is `/dashboard` + assigned docs only).
- Did **not** change `docs/API_CONTRACT.md` (TV2 owns the contract).
- Did **not** access any secrets, real credentials, tokens, or personal data.
- Did **not** create hidden tracking, rootkit behavior, or out-of-scope data collection.
- Did **not** claim any test passed without an actual log.

---

## 2. Verification evidence

Run from repo root, on branch `feature/dashboard-finalize`:

```bash
# Dashboard tests (4 suites, all passing)
cd dashboard
npm test
# Output:
# ✔ INITIAL_MOCK_STATE tuân thủ ma trận 7x48, NT6 allowlist và schema F3 7 trường (NT2)
# ✔ Auth: đăng nhập demo, kiểm tra F5 đăng ký, khóa tạm 429 sau 5 lần sai và đăng xuất
# ✔ Children & Devices CRUD: tạo, sửa, ghép đôi 8 ký tự, đổi tên, gỡ thiết bị và xóa trẻ
# ✔ Policy, Apps SHA-256, Custom Domains (NT2/NT6), Commands, Requests, Events & Delete Data
# ℹ tests 4   ℹ pass 4   ℹ fail 0

# Production build
npm run build
# Output: vite build ✓ built in ~5.5s, dist/ emitted
```

Git state after fixes (commit `80d6193`):

```
* feature/dashboard-finalize
  80d6193 TV3: dashboard baseline on feature/dashboard-finalize
  7345990 Merge pull request #1 from tuanholmestar/Windows-Agent
  218dda9 Merge pull request #2 from tuanholmestar/feature/backend-full-completion
```

Working tree clean except `backend/pyproject.toml` (TV2's staged work, intentionally left uncommitted by TV3).

---

## 3. AI transparency rule

Per the work plan (section 5, rule):  
> Không gửi secret, token thật, mật khẩu, dữ liệu cá nhân hoặc file cấu hình chứa credential cho AI. Không chấp nhận code tạo hành vi ẩn, theo dõi bí mật, thu thập nội dung riêng tư hoặc vượt quyền người dùng.

No secrets, tokens, passwords, or personal data were shared with AI. No hidden tracking or out-of-scope data collection was introduced.

---

## 4. Next steps (integration phase 21–27/12)

- TV3 does **not** merge `feature/dashboard-finalize` into `develop` yet (draft PR only; merge happens in integration branch 21/12+).
- After backend integration, replace mock mode with real API calls (`VITE_USE_MOCK=false`) and re-run tests/build.
- Update this file if AI assists further during integration.
