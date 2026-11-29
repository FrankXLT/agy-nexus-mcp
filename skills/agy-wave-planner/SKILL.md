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

## 3. Three Worktree Rules (Default Worktree OFF)
1. **`Keep Worktree OFF — Main Workspace on develop`** *(Default)*: Whenever no parallel chat is editing the same repository and recent commits land on `develop`, work in the main checkout with **Worktree OFF** (keeps shared dependencies built and avoids stale branch drift).
2. **`New Worktree ON`**: Only turn a new worktree ON when a second active chat is concurrently editing the same repository.
3. **`Existing Worktree`**: Only target an existing worktree when continuing an unmerged side branch that already exists there.

## 4. Verbatim Four-Step Emoji Launch Card UX
Render `launch_card` **verbatim** after one short opening sentence, and finish with `suggested_actions.followup_xml`:
- Header: `🧭\u2003**<Wave or Task Title>**` + italicized estimate line (`*Big Build · ~150 steps*` or `*Small Fix or Closeout · Fast mode*`).
- Top-level steps `1️⃣`, `2️⃣`, `3️⃣`, `4️⃣`: NO leading `- ` bullets (prevents double-bullets on Gemini Mobile), `U+2003` em-space after every emoji, details on indented `- ` sub-bullets, and NEVER wrap inline backtick code spans inside parentheses.
- Step `2️⃣` lists **`Partner IDE Pool:`** and **`Gemini IDE Pool:`** weekly `%` remaining on separate sub-bullets, marking the chosen pool `— recommended`.
- Step `4️⃣` (`Prompt to Submit`) places `Run handoff <handoff_id>` inside a fenced ```` ```text ```` Copy block immediately on the next line.
- End with all three `<= 36`-char `ready_to_run` chips: **Check In After IDE Run**, **Have Gemini Launch It Now**, and **Lock Nexus Server Deadbolt**.
