---
name: multiagent-orchestrator
description: >-
  Use this skill when a task in OpenGuard Kids spans multiple modules (agent/, backend/, dashboard/),
  requires parallel execution across TV1/TV2/TV3 specialist subagents, or needs full-stack QA verification.
---

# OpenGuard Kids Multi-Agent Orchestrator

Use this playbook to coordinate the project's four specialist subagents cleanly without conflicts.

## Available Project Subagents

- `tv1-windows-agent`: Owns `agent/` (Screen-time Counter, Process Controller, Local DNS Proxy, SQLite offline cache, Windows Service & Tray UI, DPAPI/Ed25519).
- `tv2-backend-security`: Owns `backend/` and `docs/API_CONTRACT.md` (FastAPI, SQLAlchemy/Alembic, Auth/CSRF, Policies/Ed25519, Events/Commands/Reports/Audit Log).
- `tv3-dashboard-ui`: Owns `dashboard/` (React 18, Vite 5, Tailwind CSS, `apiClient.js` Mock & Real API modes, NT1–NT6 UI).
- `qa-integrator`: Read-only verifier that runs all test suites, live server E2E checks, and audits contract parity across layers.

## Playbook A: Parallel Feature Implementation with Model Routing (2–3 Modules)

1. **Freeze the Contract First:** Inspect `docs/API_CONTRACT.md` (and `backend/app/schemas/` if needed) to confirm exact endpoints, field names, and error codes.
2. **Classify Task Difficulty & Pick Model per Subagent:**
   - **T1 (Trivial — CSS/copy/test runner/scan):** `Model="flash_lite"` (or `"Gemini Hydrogen (Low)"`)
   - **T2 (Standard — UI page/unit test/routine QA):** `Model="flash"` (or `"Gemini Hydrogen (Medium)"`)
   - **T3 (Complex — multi-file business logic/API wiring):** `Model="Gemini Carbon (Medium)"` or `"Gemini Carbon (High)"`
   - **T4 (Critical — security/crypto/DNS/concurrency/hard bug):** `Model="pro"` or `"Gemini Neon (High)"`
3. **Fan Out in Parallel (`invoke_subagent`):** Launch only the relevant specialist subagents in the same turn with their matched `Model`:
   - Pass exact file paths, schema contract, and acceptance criteria to each subagent (keep prompts concise to save tokens).
   - Keep `Workspace: "inherit"` when agents edit disjoint directories (`agent/` vs `backend/` vs `dashboard/`). If two agents ever need to touch the same directory, use `Workspace: "branch"` or serialize them.
   - Do not poll; stop calling tools after launching subagents and wait for completion messages.
4. **Final Verification Gate (`qa-integrator`):** Invoke `qa-integrator` with `Model="flash"` (for standard test verification) or `Model="Gemini Neon (Medium)"` (for security/deep E2E audits) to verify zero regressions or contract drift.
5. **Aggregate & Report:** Summarize changed files, model tier used per subagent, test counts per module, and any remaining follow-ups.

## Playbook B: Budget-Capped Multi-Module QA Audit (`run_workflow`)

For automated parallel audits across all three modules with tiered models and a hard token cap, run a dynamic workflow script with `run_workflow`:

```python
async def run_qa(scope):
    phase("Tiered Parallel Module QA")
    targets = [
        ("tv1-windows-agent", "flash", "Run agent/tests in agent/venv and report pass/fail counts + any regressions."),
        ("tv2-backend-security", "inherit", "Run backend/tests and audit backend/ for DB commit, auth/CSRF, or schema bugs."),
        ("tv3-dashboard-ui", "flash_lite", "Run dashboard tests + vite build and report pass/fail counts."),
    ]

    results = await parallel(
        targets,
        lambda item: agent(
            item[2],
            schema={"type": "string"},
            role=f"QA {item[0]} ({item[1]})",
            type_name="qa-integrator",
            model=item[1],
        ),
    )

    phase("Summary")
    for (name, tier, _), report in zip(targets, results):
        log(f"=== {name} [{tier}] ===\n{report}")
    log("Total tokens:", tokens_used(scope))
    return results

try:
    await with_budget(run_qa, max_tokens=250_000, max_agents=4, max_seconds=300)
except BudgetExceeded as exc:
    log("Stopped by token/time budget:", exc)
```

## Playbook C: Large Autonomous Milestones

If the user wants an interactive multi-agent team collaborating asynchronously on a large milestone, recommend starting a team session with the `/teamwork` slash command.
