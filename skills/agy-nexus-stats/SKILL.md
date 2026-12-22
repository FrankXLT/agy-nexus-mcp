---
name: agy-nexus-stats
description: Render live Dual-Pool Quota & Resets, Gemini API Budget, Run Advisor Conditional 4-line Data-Only Launch Card, Daily Activity Heatmaps, Model & Connection Errors, and Session Rollover guidance for Gemini Mobile and Gemini Web. Activate whenever the user asks for "latest stats", "quota status", "activity heatmap", or "telemetry".
---

# `agy-nexus-stats` — Telemetry, Run Advisor & Session Rollover Guidance Skill

Whenever the user asks for their **latest stats**, **Quota & Resets**, **Gemini API Budget**, **daily activity heatmap**, **error telemetry**, or **Run Advisor**:

## 1. Policy-Safe Single-Call Execution (`get_session_tree` / `telemetry:stats`), Default Period & `style`
1. **Default Timeframe (`period="last_90d"`)**: Never pause to ask the user which timeframe they want unless they explicitly specify one (`"current_month"`, `"last_month"`, `"last_90d"`, `"last_year"`). Default immediately to `period="last_90d"`.
2. **Three-Tier `style` Selection**:
   - `style="default"` (**72-column boxed dashboard**): Standard report showing Executive Summary, 28-Day Activity Calendar (`░▒▓█`), Pool & Model Actual vs Target Quota, Gemini API Budget, and Top Projects.
   - `style="quick"` (**`<= 40`-column borderless mobile summary**): Compact narrow phone screen summary with zero side borders.
   - `style="rich"` (**76-column dual-column widescreen cockpit**): Calendar + 14-Day Velocity Sparkline, Dual-Pool Quota & Resets, Project Velocity, and Agent Matrix.
3. **Zero Redundant Calls, Per-Chat Lease Workflow & `custom_mcp_sybill_policy` Safety**:
   - If `unlock_sessions` or `get_session_tree(include_stats=True)` already ran in this turn for `style="default"`, render its `ascii_mobile_report`, `quota_and_pools`, `gemini_api_budget`, and `run_advisor` immediately without a second tool call.
   - Otherwise pass this conversation's active `lease_token="nxl_..."` directly to **`get_session_tree`** once (`include_stats=True`, `period="last_90d"`, `style=...`, `lease_token=...`) — fallback sequentially once to `ask_workspace_readonly(question="Latest telemetry stats", file_subpath="telemetry:stats:last_90d:default", lease_token=...)` if denied.
   - If this chat has no active `nxl_` lease (or receives `LEASE_REQUIRED`), request 4-char Studio approval via `unlock_sessions(request_lease_session=..., caller_project=..., chat_label=...)`. **NEVER save or reuse `nxl_` tokens across different chats** (strict 1-chat-to-1-lease isolation; passwords are never accepted on MCP).

## 2. Output Format & Three-Pool Metrics
1. Place `ascii_mobile_report` verbatim inside a fenced ```` ```text ```` block at the top of your reply.
2. Summarize in 3 concise bullets:
   - **Gemini IDE Pool** (`5h` & `7d` `% left` + resets) vs **Partner IDE Pool** (`5h` & `7d` `% left` + resets) and **Gemini API Budget** (`5h` `$5` / `7d` `$20` windows or `Not Configured`),
   - Active Days, Token Volume, and **Session Rollover** status (`220` steps before a Big Build / `300` before any new Wave on clean repos),
   - Top Projects & point users to `/web` for live **Caliper share bars**, `prev_5h`/`prev_7d` comparison markers, and **Model & Connection Errors**.

## 3. Conditional 4-Line Data-Only Launch Card & Three-Button Action Bar (`send_handoff_and_resume`)
1. **Staged Manually (`resume_headless=False`) or Failed Headless Launch (`launch_card_required=true`)**: Stage handoffs with explicit `workflow_ids`, `workflow_delta`, and optional `wave_label` (e.g., `"Wave 1 of 2"`). Inside the **Handoff Launch** top-down shape, keep your confirmation sentence short and render the returned **`launch_card` verbatim** — preserving the 4-line **Data-Only Launch Card** (`**Session & Branch:**`, `**Model & Mode:**`, `**Quota Pools:**`, `**Prompt:**` with `` `Run handoff <handoff_id>` ``), keeping `Keep Worktree OFF` on `develop` by default (switching from `main` to `develop` if `New Worktree ON`), and reporting any MCP schema footprints strictly in `bytes / KB`.
2. **Auto-Launched Headlessly (`resumed=true`, `launch_card_required=false`)**: **OMIT** the manual 4-line Launch Card. Reply with the compact **Handoff Launch** top-down shape: 1-sentence confirmation (`project + #ticket`, `branch`, push `OFF`/`ON`, `model`), `3–4` deliverable bullets, an optional `Note:`, a single `Next:` line, and end with `suggested_actions.followup_xml` (the `in_flight` wall-clock check-in chip). Never emit verbose `Roadmap`, `Key Details and Notes`, or `Receipt` boilerplate.
3. **Zero Scare Prompts & `ready_to_run` Three-Button Action Bar (`launch_card_required=true`)**: Never emit legacy headless override confirmation hurdles. When `launch_card_required=true` (staged manually or on failed headless launch), finish with `suggested_actions.followup_xml` providing all three `<= 36`-char `ready_to_run` chips: **`Check In After IDE Run`**, **`Remote Launch (Uses Gemini Pool)`** or **`Remote Launch (Uses Gemini API)`** (remote launch via `Agy Launcher` or `Start Background API Run`; the label names the pool it spends), and **`Revoke Chat Lease`** (per-chat `nxl_` lease revocation via `lock_bridge(lease_token=...)`, replacing legacy Deadbolt).
4. **Clean Session Retirement**: When starting a fresh chat for a finished clean session, pass `create_new_session=True`, `retire_session=True`, and the prior `session_identifier` so Nexus Server writes `RETIRED.json` automatically.
