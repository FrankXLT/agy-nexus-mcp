---
name: agy-wave-planner
description: Plan bounded development Waves (<= 250 steps), compact stacked Wave summaries, Worktree OFF vs ON rules, Session Rollover, and conditional 4-line Data-Only Launch Card UX.
---

# `agy-wave-planner` — Bounded Wave Planning, Worktrees & Data-Only Launch Card

Use this repository skill whenever breaking a large feature sprint into **Waves** or presenting a `send_handoff_and_resume` launch card to the user.

## 1. Wave Sizing & Session-ID Roadmaps (`<= 250` Steps Target)
1. **Keep Each Wave Focused**: Target each Wave at `<= 250` steps ending at a clean commit seam on `develop` (or the feature branch) rather than cramming 600+ steps into one overloaded handoff.
2. **Tag `wave_label`**: Pass an explicit `wave_label` (e.g., `"Wave 1 of 2"`, `"Wave 2 of 2"`) on `send_handoff_and_resume` so `get_session_tree` and `praxis_handoff_inbox` map every Wave ticket directly to its Session ID.
3. **Concise Stacked Wave Summaries**: Whenever multiple Waves exist in a project tree or handoff response, summarize them as concise stacked bullets paired cleanly with each short 6-8 char Session ID (or `#ticket`; never full 36-char UUIDs in prose) and `<repo-slug>-NN` handoff ID rather than verbose `Roadmap` blocks.

## 2. Session Rollover (`220` / `300` Step Rule)
- **Open a New IDE Chat (putting fresh-session actions first)** whenever a committed, clean session (`has_uncommitted_work == False` and `open_task_items == 0`) is at:
  - **`>= 220` steps** before starting a **`Big Build`** (`plan` mode), or
  - **`>= 300` steps** before starting **any new Wave**.
- **Retire Clean Completed Sessions**: When rolling forward to a fresh chat with `create_new_session=True`, pass `retire_session=True` + the prior `session_identifier` so Nexus Server retires the finished clean session automatically.
- **Never Interrupt Dirty Mid-Edits**: If uncommitted edits or open checklist items remain (`< 650` steps), keep work in the current tab until committed cleanly.

## 3. Environment Rules (`Keep Worktree OFF` Default)
1. **`Keep Worktree OFF`** *(Default)*: Whenever no parallel chat is editing the same repository, work in the main checkout so commits land directly on `develop` (keeps shared dependencies built and avoids stale branch drift).
2. **`New Worktree ON`**: Only when a second active chat is concurrently editing the same repository. `New Worktree` defaults its branch dropdown to `main` (with a checkmark), so **immediately switch the branch from `main` to `develop`**.
3. **`Existing Worktree`**: Only target one when continuing an unmerged side branch that already exists there.

## 4. Conditional 4-Line Data-Only Launch Card UX
- **Staged Manually (`resume_headless=False`) or Failed Headless Launch (`launch_card_required=true`)**: Render `launch_card` **verbatim** ONLY when `launch_card_required=true` (when staged manually or on failed headless launch), after one short opening sentence, and finish with `suggested_actions.followup_xml`:
  - Line 1 (`**Session & Branch:**`): `<Open a New IDE Chat | Stay in Current Tab> · <Keep Worktree OFF | New Worktree ON | Existing Worktree> · \`<branch>\`` (defaulting to `Keep Worktree OFF` on `develop`; if `New Worktree ON`, switch branch from `main` to `develop`).
  - Line 2 (`**Model & Mode:**`): `<Model> · <Fast | Plan> · <surgeon_role>` (for example `Gemini 4 Carbon · Plan · hydrogen-surgeon`).
  - Line 3 (`**Quota Pools:**`): `Google <X>% wk · Partner <Y>% wk` plus optional `Bg API Eligible` / `API Budget OK` and `Staged Locally` / `Staged IDE Build` labels (reporting any MCP schema metrics strictly in `bytes / KB`).
  - Line 4 (`**Prompt:**`): `` `Run handoff <handoff_id>` ``.
  - When `launch_card_required=true`, end with the 3-button `ready_to_run` action bar (`<= 36`-char chips): **`Check In After IDE Run`**, the pool-labeled **`Remote Launch`** (**`Remote Launch (Uses Gemini Pool)`** or **`Remote Launch (Uses Gemini API)`**), and **`Revoke Chat Lease`**.
- **Auto-Launched Headlessly (`resumed=true`, `launch_card_required=false`)**: **OMIT** the manual 4-line Launch Card completely. Follow the compact **Handoff Launch** top-down shape (1-sentence confirmation -> `3–4` deliverable bullets -> optional `Note:` -> single `Next:` line) and end with `suggested_actions.followup_xml` (the `in_flight` wall-clock check-in chip), with no verbose `Roadmap`, `Key Details and Notes`, or `Receipt` boilerplate.

## 5. Checkpoint 4A Execution, Surgeon Routing & Closeout Rules
1. **Single-Symbol Praxis Reads First**: Fetch targeted functions, classes, or CSS blocks via `polyglot_outline(..., symbol=...)` or `symbol:<path>#<sym>` (`O(1)` byte slices `< 2 KB`) before reading full files.
2. **Hydrogen-First Surgeon Routing**: Route HTML, CSS, DOM wiring, API routes, tests, and `2–4` file Python modules by default to `hydrogen-surgeon` (`$1.50/$7.50`); reserve `neon-surgeon` (`$3/$15`) strictly for intricate SVG/ECharts geometry and complex multi-viewport grid math.
3. **Mid-Wave Single-File `pytest` vs. Single Closeout Sweep**: Run targeted single-file `pytest` checks during mid-wave surgeon dispatches, and run one full regression, `--self-test`, and `visual_matrix` sweep via `flash-auditor` at wave closeout.
4. **Completion Git Bounds & 3-Line `gotchas` Debrief**: When closing a Wave via `praxis_update_handoff(status="COMPLETED")`, verify the captured Git Bounds (`head_sha_before`, `head_sha_after`, `+authored_added/-authored_deleted`) and include an optional 3-line `gotchas` debrief capturing any non-obvious pitfalls or invariants for follow-up waves.

