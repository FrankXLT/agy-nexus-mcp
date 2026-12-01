---
name: agy-wave-planner
description: Plan bounded development Waves (<= 250 steps), Session-ID roadmaps, Worktree OFF vs ON rules, Clean-Seam rollover, and verbatim Four-Step Emoji Launch Card presentation.
---

# `agy-wave-planner` — Bounded Wave Planning, Worktrees & Emoji Launch Card

Use this repository skill whenever breaking a large feature sprint into **Waves** or presenting a `send_handoff_and_resume` launch card to the user.

## 1. Wave Sizing & Session-ID Roadmaps (`<= 250` Steps Target)
1. **Keep Each Wave Focused**: Target each Wave at `<= 250` steps ending at a clean commit seam on `develop` (or the feature branch) rather than cramming 600+ steps into one overloaded handoff.
2. **Tag `wave_label`**: Pass an explicit `wave_label` (e.g., `"Wave 1 of 2"`, `"Wave 2 of 2"`) on `send_handoff_and_resume` so `get_session_tree` and `praxis_handoff_inbox` map every Wave ticket directly to its Session ID.
3. **Display Wave Roadmaps**: Whenever multiple Waves exist in a project tree or handoff response, summarize the Wave roadmap paired cleanly with each `Session ID` and `<repo-slug>-NN` handoff ID.

## 2. Clean-Seam Rollover (`220` / `300` Step Rule)
- **Open a New IDE Chat (putting fresh-session actions first)** whenever a committed, clean session (`has_uncommitted_work == False` and `open_task_items == 0`) is at:
  - **`>= 220` steps** before starting a **`Big Build`** (`plan` mode), or
  - **`>= 300` steps** before starting **any new Wave**.
- **Retire Clean Completed Sessions**: When rolling forward to a fresh chat with `create_new_session=True`, pass `retire_session=True` + the prior `session_identifier` so Nexus Server retires the finished clean session automatically.
- **Never Interrupt Dirty Mid-Edits**: If uncommitted edits or open checklist items remain (`< 650` steps), keep work in the current tab until committed cleanly.

## 3. Environment Rules (composer `Ctrl+.`, Default `Local`)
1. **`Local`** *(Default)*: Whenever no parallel chat is editing the same repository, work in the main checkout so commits land directly on `develop` (keeps shared dependencies built and avoids stale branch drift).
2. **`New Worktree`**: Only when a second active chat is concurrently editing the same repository. `New Worktree` defaults its branch dropdown to `main` (with a checkmark), so **immediately switch the branch from `main` to `develop`**.
3. **Existing worktree**: Only target one when continuing an unmerged side branch that already exists there.

## 4. Verbatim Four-Step Emoji Launch Card UX
Render `launch_card` **verbatim** after one short opening sentence, and finish with `suggested_actions.followup_xml`:
- Header: `🧭\u2003**<Wave or Task Title>**` + italicized estimate line (`*Big Build · ~150 steps*` or `*Small Fix or Closeout · Fast mode*`).
- Top-level steps `1️⃣`, `2️⃣`, `3️⃣`, `4️⃣`: NO leading `- ` bullets (prevents double-bullets on Gemini Mobile), `U+2003` em-space after every emoji, details on indented `- ` sub-bullets, and NEVER wrap inline backtick code spans inside parentheses.
- Step `1️⃣` (**Conversation & Project**): click **`+ New Conversation`** in the top-left sidebar and confirm the Project above the composer.
- Step `2️⃣` (**Model, Policy & Agent**): **`<Model> Medium`** · **`Turbo`** · **`Main Agent`**. `Main Agent` runs a pre-scoped Wave in one clean context window without extra `swarm-orchestrator` subagent quota fan-out. Keep **`Partner IDE Pool:`** and **`Gemini IDE Pool:`** weekly `%` remaining on separate sub-bullets, marking the chosen pool `— recommended`; when Partner is recommended, note that remote phone launch via `Agy Launcher` uses Gemini IDE Pool while pasting in the IDE uses Partner IDE Pool. Never emit the legacy "Set Mode to Plan" instruction (slash `plan` is only for raw ad-hoc chats).
- Step `3️⃣` (**Environment, `Ctrl+.`**): `Local` by default, or `New Worktree` plus the explicit "switch the branch dropdown from `main` to `develop`" reminder.
- Step `4️⃣` (`Prompt to Submit`) places `Run handoff <handoff_id>` inside a fenced ```` ```text ```` Copy block immediately on the next line.
- End with all three `<= 36`-char `ready_to_run` chips: **Check In After IDE Run**, the pool-labeled remote launch (**`Remote Launch (Uses Gemini Pool)`** while the launcher only supports Google models, **`Remote Launch (Uses Gemini API)`** once API-capable), and **Lock Nexus Server Deadbolt**.

## 5. Checkpoint 4A Execution, Surgeon Routing & Closeout Rules
1. **Single-Symbol Praxis Reads First**: Fetch targeted functions, classes, or CSS blocks via `polyglot_outline(..., symbol=...)` or `symbol:<path>#<sym>` (`O(1)` byte slices `< 2 KB`) before reading full files.
2. **Hydrogen-First Surgeon Routing**: Route HTML, CSS, DOM wiring, API routes, tests, and `2–4` file Python modules by default to `hydrogen-surgeon` (`$1.50/$7.50`); reserve `neon-surgeon` (`$3/$15`) strictly for intricate SVG/ECharts geometry and complex multi-viewport grid math.
3. **Mid-Wave Single-File `pytest` vs. Single Closeout Sweep**: Run targeted single-file `pytest` checks during mid-wave surgeon dispatches, and run one full regression, `--self-test`, and `visual_matrix` sweep via `flash-auditor` at wave closeout.
4. **Completion Git Bounds & 3-Line `gotchas` Debrief**: When closing a Wave via `praxis_update_handoff(status="COMPLETED")`, verify the captured Git Bounds (`head_sha_before`, `head_sha_after`, `+authored_added/-authored_deleted`) and include an optional 3-line `gotchas` debrief capturing any non-obvious pitfalls or invariants for follow-up waves.

