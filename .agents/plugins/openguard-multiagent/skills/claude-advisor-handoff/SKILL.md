---
name: claude-advisor-handoff
description: >-
  Use this skill when the user wants to consult Claude (Free web or Claude Desktop)
  as an external architecture/security advisor for OpenGuard Kids, generate a compact
  one-shot advisor brief (`docs/advisor/brief.md`), or execute an advisor decision
  (`docs/advisor/decision.md`) across the TV1/TV2/TV3/QA multi-agent team.
---

# Claude Free Advisor Handoff (Human-in-the-Loop)

This skill connects **Claude (Free)** as a high-leverage Architecture & Security Advisor
with the **OpenGuard Kids** Antigravity multi-agent team (`tv1-windows-agent`,
`tv2-backend-security`, `tv3-dashboard-ui`, `qa-integrator`) using compact,
one-turn Markdown handoff files under `docs/advisor/`.

See [advisor_templates.md](./references/advisor_templates.md) for the exact templates.

---

## Mode 1: Generate an Advisor Brief (`docs/advisor/brief.md`)

Use when the user asks to prepare a question/design review for Claude (e.g.,
*"tạo brief hỏi Claude về..."*, *"nhờ cố vấn Claude góp ý..."*).

1. **Gather Minimal Context (Cheap Model):**
   - Inspect only the specific files/schemas relevant to the question (or delegate broad lookup to `research` / `qa-integrator` with `Model="flash_lite"`).
   - Never dump entire large files into the brief. Extract only exact file paths, API signatures, schemas, constraints, and error outputs.
2. **Write `docs/advisor/brief.md`** using the **Brief Template** in [advisor_templates.md](./references/advisor_templates.md):
   - Keep total length compact (~400–900 words) so it fits cleanly in **one single Claude Free message**.
   - Start with the ready-to-paste **Advisor Role Header** so Claude responds in a structured format (`Decision`, `Risks & Edge Cases`, `Task Split for TV1 / TV2 / TV3`, `QA Acceptance Criteria`).
   - List 2–3 concrete options and specific questions so Claude does not waste a turn asking obvious clarifications.
3. **Hand Off to User:**
   - Give the clickable link to `docs/advisor/brief.md`.
   - Tell the user to copy/upload `docs/advisor/brief.md` into `claude.ai` (or let Claude Desktop read it), then paste Claude's reply back into chat (or save it to `docs/advisor/decision.md`).

---

## Mode 2: Execute Advisor Decision (`docs/advisor/decision.md`)

Use when the user pastes Claude's recommendation or says *"làm theo chỉ đạo của Claude"* / *"chạy theo `docs/advisor/decision.md`"*.

1. **Persist & Parse the Decision:**
   - If the user pasted Claude's reply in chat, save it cleanly to `docs/advisor/decision.md` so the team has a traceable Architecture Decision Record.
   - Check the decision against OpenGuard Kids non-negotiable invariants (`rules/AGENTS.md`: NT1–NT6 privacy, Ed25519 fail-closed, Cookie/CSRF/Origin, DB session commit, process whitelist). Flag any contradiction to the user before coding.
2. **Delegate in Parallel with Tiered Model Routing (`rules/AGENTS.md` Section 3):**
   - Split tasks strictly by module ownership:
     - `agent/` -> `tv1-windows-agent`
     - `backend/` & `docs/API_CONTRACT.md` -> `tv2-backend-security`
     - `dashboard/` -> `tv3-dashboard-ui`
   - Pick the lightest appropriate `Model` per task tier (`T1: flash_lite`, `T2: flash`, `T3: Gemini Carbon (Medium/High)`, `T4: pro / Gemini Neon (High)`).
   - Launch disjoint module subagents in parallel in one turn; wait for completion messages.
3. **Run QA Verification Gate:**
   - Invoke `qa-integrator` (`Model="flash"` for routine verification, or `Gemini Neon (Medium)` for security audits) to verify all test suites and cross-layer contract parity.
4. **Write Compact Review Summary (`docs/advisor/review-summary.md`):**
   - Write a short (~200–350 word) post-execution summary using the **Review Summary Template** in [advisor_templates.md](./references/advisor_templates.md) so the user can optionally send 1 quick message back to Claude Free for final sign-off.
