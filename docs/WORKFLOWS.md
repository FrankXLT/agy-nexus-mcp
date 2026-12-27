# AGY-Nexus MCP — User Workflows & Operational Baseline (`v5.6.1`)

This index defines the primary user journeys, shared vocabulary, and operational invariants for **AGY-Nexus MCP** (`agy-nexus-mcp` `v5.6.1`, building on the `v5.4.6` baseline). It is organized as a **Modular Workflow Index** (`docs/WORKFLOWS.md` + `docs/workflows/*.md`) so AI coding assistants (Gemini Web/Mobile, Antigravity, and subagents) read the complete `WF-01..WF-12` baseline without truncation and drill into companion runbooks when needed.

---

## The User & Orchestration Model

- **The User**: A lead developer and systems architect managing multiple software projects across local and network-hosted environments, often monitoring progress, reviewing visual changes, and directing agent swarms from mobile (`390px` folded / `900px` unfolded) or desktop Chrome.
- **The Orchestrator (Google Gemini)**: Receives voice dictation, chat messages, or visual critiques, inspects live project and session states via read-only MCP tools, and stages or executes structured handoffs.
- **The Execution Engine (Google Antigravity)**: Headless or interactive multi-agent developer environment executing scoped Waves across the orthogonal agent roster (`Carbon 4`, `Hydrogen 4`, `Neon 4`, and `Claude` escalation specialists) under strict verification gates and `<= 500L` modular file budgets.

---

## Common Terms Glossary

- **Modular Workflow Index**: Splitting `docs/WORKFLOWS.md` (`< 500L` Master Index) and `docs/workflows/*.md` (`< 500L` companion runbooks) merged seamlessly by `workflow_baseline.py` and fingerprinted jointly by `workflow_gate.py`.
- **Greenfield Cold-Start Lease**: Unleased `unlock_sessions` onboarding path (`create_new_project=True` or `new_project:<slug>` prefix) emitting a `PENDING_APPROVAL` payload and `4-character` Match Code (`build_new_project_pending_payload`) to create and mount a new project on disk.
- **Zero-Session Project Mount**: Scoped `nxl_` lease mode (`allow_zero_session_project=True`) enabling mounted project leases with zero active IDE sessions to inspect workspace files, git diffs, and `docs/WORKFLOWS.md` while failing closed on session-only `transcript:` and `brain:` URIs.
- **Plain-Prose Identifier Translation**: Reply formatting guardrail (`PLAIN_PROSE_TRANSLATION_RULE`, `ERROR_REPLY_GUIDANCE`) translating internal functions, parameter flags, error codes, and filesystem paths into everyday human prose—reserving inline backticks strictly for runnable copy-paste commands.
- **Foreground 9-Second Polling**: Synchronous `9-second` (`WaitMsBeforeAsync=9000`) foreground command execution during headless or non-GUI verification runs so short checks finish in one turn without triggering intermediate idle planner responses.
- **450-to-500-Step Session Rotation**: Proactive clean-seam session rollover at `450–500` cumulative steps (paired with `220`/`300` Wave-start rollover checks ahead of the `700`-step ceiling) to preserve responsiveness and context precision.
- **Lease-Only MCP Gate & Approved-IP Recovery**: Per-chat `nxl_` `lease_token` capability gate protecting all private Nexus MCP tools (`0600` SHA-256 `token_digest` in `session_leases.json`), paired with WebAuthn Passkeys (`HttpOnly SameSite=Strict` cookies) and optional approved-IP recovery (`AGY_RECOVERY_ALLOWED_IPS`) on `/web`, separate from 7-day signed screenshot links.
- **Pending Lease Approval Window**: Configurable remote Match Code approval expiry defaulting to **30 minutes (`1800s`)** with `15m | 30m | 1h` options in `Settings -> Security and Timeouts`, humanized countdowns (`29m 45s` / `45s`), and `#v9LeaseRequestStatus` status messaging, paired with the `/web/approve` `401` Passkey session-expiry re-prompt flow and `Review Active` recovery button for superseded links.
- **Three-Stage Cold-Start Lease**: Unpinned onboarding pairing Stage 1 blind `Read-Only Discovery` (`discover` Match Code + Web Push, zero oracle on `PENDING_TIMEOUT`), Stage 2 metadata-only `get_session_tree` + atomic 1:1 mount (`LEASE_NOT_MOUNTED` until mounted), and Stage 3 project-pinned `write_upgrade` step-up preserving standing `read_only` fallback.
- **Coexisting Lease Tiers**: Dual per-chat lease model letting **Standing Read-Only** (`Active until revoked`) coexist with timed `read_write` / `read_handoff` leases (`2h · 4h · 8h` max duration, `1h · 2h · 4h` idle revisit timer; `1h–12h` / `15m–4h` backend bounds) and inline in-place editing (`PATCH /web/api/leases/{lease_id}`) without re-issuing `nxl_`.
- **Write-Upgrade Claim Priority**: Routing behavior in `unlock_sessions` prioritizing claiming an approved pending `lreq_*` upgrade request even when a standing read-only or expired timed `nxl_` token is also provided.
- **Standing Session Monitor Lease**: Unmounted, non-expiring `Standing Read-Only Discovery` token (`discovery: true`, `standing: true`, `mounted: false`, `expires_at: null`, `revisit_expires_at: null`) authorized for cross-project completion status checks across `unlock_sessions` search, `get_session_tree`, `list_saved_sessions` (without raw brain markdown contents), read-only `manage_background_run` status/stats, and `list_relay_headers` without auto-mutating into a single-project lease, while failing closed on workspace reads, git diffs, full session/transcript loads, relay writes/receipt mutations, and handoffs.
- **No-Expiry Read-Only Duration Pill**: Explicit `No Expiry` toggle button alongside `2h`, `4h`, and `8h` in the `Approve Lease Duration` pill group (both standalone `/web/approve` and Studio approval modal) that selects `Standing Read-Only` (or `Standing Read-Only Discovery` for cross-project requests) and disables the `Idle Timer` pills, while `read_write` and `read_handoff` scopes disable `No Expiry`.
- **Standing-Fallback Write-Upgrade Claim**: Matching rule in `lease_discovery._validate_lease_matches_lreq` allowing an expired timed token backed by a project-wide `standing` read-only lease to claim a `write_upgrade` for a newer session in the same project when `upgrade_from_lease_id` equals the fallback lease ID (`fb_lid == up_lid`), while rejecting cross-session peer hijacks (`up_lid != fb_lid`).
- **Two-Speed Mobile Reply**: Reply structure built for `390px` screens pairing a Fast Scan top (plain 1–2 sentence headline, 3-bullet `Roadmap` tally, **bold 2–4 word lead** bullets) above `Key Details and Notes`, a 1-line `Receipt`, and a 1-tap `@Agy Nexus Mcp` `<FollowUp>` or `<ElicitationsGroup>` chip across 4 Mode Shapes (`Status Check-In and Code Exploration`, `Handoff Launch or Approval`, `Brainstorming and Strategy`, `Troubleshooting and Review Audits`).
- **Roadmap Tally**: Compact 3-bullet progress anchor (`Just finished`, `Now`, `Up next`) shown near the top of multi-step check-in, handoff, and audit replies.
- **Five Top-Down Reply Shapes**: `v5.4.6` mobile reply contract superseding the legacy **Two-Speed Mobile Reply** and **Roadmap Tally** boilerplate with a compact top-down flow (status/trade-off -> links/blockers -> 2–4 bullets -> single `Next` line + chip) across `brainstorming`, `handoff_launch`, `status_checkin`, `completed_closeout`, and `blocked_decision` (plus backward-compatible `troubleshooting`).
- **Headless Launch Card Suppression**: `v5.4.6` rule setting `include_card=False` and `launch_card_required=false` when `resumed=true` on headless auto-runs, reserving the verbatim 4-line Launch Card strictly for handoffs staged manually or on failed headless launch (`launch_card_required=true`).
- **Workflow IDs (`WF-01..WF-NN`) & Delta (`workflow_delta`)**: Numbered user journeys in `docs/WORKFLOWS.md` paired with explicit handoff declarations (`unchanged`, `update_existing`, `add_new`, `bootstrap`) verified at kickoff and `COMPLETED` closeout.
- **Delta Read-In Slice**: Step-incremental `load_session_into_gemini(last_seen_step=...)`, `< 1 KB` `inspect_git_diff(git_tree_hash=...)` fast path, and 64-line Unicode terminal sanitizer keeping check-ins under `< 20 KB` (`17.5 KB` tree/map cap).
- **Single-Symbol AST Slicer (`symbol:<path>#<sym>`)**: `O(1)` byte-sliced function/class/CSS reads (`< 2 KB`) indexed by `(start_byte, end_byte, body_ast_hash)` with `[STALE SYMBOL]` staleness detection.
- **Compact Handoff Inbox**: Header-only `praxis_handoff_inbox` projection (`< 4 KB` instead of `61 KB`) loading full briefs only on `praxis_claim_handoff`.
- **Signed Session Gallery Page**: Read-only 7-day HMAC-signed route (`/web/gallery/<exp>/<sig>/<conv_id>`, `gallery_url`) rendering a responsive contact sheet and verified external link pills without unlocking studio authentication.
- **Top-Level Verified URL List & Embedded Plain-Label Web Links**: Deduplicated `verified_urls` extracted from closeout/walkthrough/task text and formatted as plain descriptive Markdown links (`[Open Session Gallery](...)`, `[Open in Antigravity Web](...)`), never bare domain brackets or fenced URLs.
- **Percent-Encoded Media Scope & Opt-In Gemini VM Visual Audit**: Encoding colons in signed 7-day `/web/media/` scopes (`brain%3A...`, `repo%3A...`, `project%3A...`) while offering `curl` (`Google-Agent`) + `view_file` VM inspection as a 1-tap opt-in noting extra token usage.
- **Two-Doorway Setup**: Dual MCP setup pairing remote per-chat `nxl_` lease-gated `agy-nexus-mcp` (`15` tools) with local LAN-only `agy-praxis-mcp` (`13` IDE tools; `28` total).
- **Unified Scope Cockpit (`6-tab cockpit`)**: Two-row navigation shell pairing `46px` Row 1 (`All Projects` / scoped project pill, `Launch`, monochrome `#v9PoolJumpBtn` quota pill, `#v9NoticeBtn`, `#v9ProfileBtn` -> centered `#v9ProfileDrawer` overlay) with symmetric `38px` Row 2 (`Analytics`, `Billing Metrics`, `Handoffs`, `Relays`, `Docs & Captures`, `Git`) and `56px` mobile bottom dock (`<= 679px`).
- **Balanced Density (`d2`) vs. Compact Density (`d3`)**: Two-tier workbench density toggle (`#v9DensityGroup` in `Settings -> Appearance`, `data-density`, `v9-density-changed`): **`Balanced` (`d2`, default)** uses `42–44px` table rows (`--density-card-pad: 0.9rem`), while **`Compact` (`d3`)** tightens rows to `32–36px` (~20–25% more rows above the fold, `--density-card-pad: 0.65rem`) preserving caliper legibility and `>= 44px` coarse-pointer tap halos.
- **Three-Group User Profile Overlay (`#v9ProfileDrawer`)**: Spacious centered overlay (`min(88vw, 1040px)` on `>= 780px`, full-screen sheet + single picker `< 780px` via `v9_overlay_shell.css` and `v9_overlay_helpers.js`) replacing the narrow right-half drawer + double nested tabs across **Account and Access** (Profile and Passkeys, Active Leases with search/filter, Match Code approval, Lock All Leases `#v9LockBtn`), **Settings** (Appearance, Security and Timeouts `2h/4h/8h`, `1h/2h/4h`, `15m/30m/1h`, Budget and Pricing with `#v9SettingsPriceBookBtn` and no duplicate Updates, Notifications including auto-dismiss rule), and **System and Community** (Updates and Health with auto-check toggle, Check for Updates, upgrade command, Workstation Code Health, collapsible release notes; Newsfeed with expandable Technical Details disclosure; Support and Glossary with Report Issue + Metric Glossary).
- **Corners Dial & Four Color Palettes**: Three-stop `Sharp` (`0px` default), `Subtle`, and `Rounded` concentric radius selector (`v9_corners.css`) paired with 4 Light/Dark WCAG AA palettes (`Quiet Maritime`, `Nordic Fjord`, `Editorial Jade`, `Crisp Telemetry`).
- **OAW GitHub Login Pill, Community Pulse, Issue Sub-Switcher & Visual Screen Tagging**: Row 1 GitHub handle/avatar pill paired inside `#v9ProfileDrawer` (`System and Community`) with `<oaw-pulse-feed>` Newsfeed (expandable `Technical Details` disclosure), `Support and Glossary` (`Report Issue` + `Metric Glossary`, `Known on This Version` / `My Issues` / `Report New`), and slide-aside client-side redaction + numbered pin captures.
- **Carets (`▾` / `△`) & Shared Nice-Ceiling Caliper Ruler (`50%` / `75%` / `100%`)**: Table share bars pairing `▾` (`5h`) above and `△` (`7d`) below (`320│ / 700▾` on `Project Sessions`) with zoomed `0–50%` / `0–75%` headers, `.v9-caliper-midtick`, `.v9-caliper-endcap` (`┤`), and active-model ceiling exclusion.
- **Out-of-Window Grayscale (`is-out`), Stepped Month Divider & Selected Cell Ring**: Matched-lightness grayscale heatmap cells (`--v9-heat-out-1..4`), `.5`-centered `1px` `<svg class="v9-heat-divider-svg">` boundaries across `3px` gutters, and inward `inset 0 0 0 2px` `.is-selected` ring synced to the date readout.
- **Local-Clock Quota Timeline & Expired Window Auto-Rollover**: 35-day `hourly_timeline`/`daily_timeline` mapped to browser local wall-clock (`v9_quota_caret.js`), with expired buckets rolling to `100%` Refilled (`STANDBY`) across backend probes and frontend plots.
- **5-Hour & 7-Day Pacers & 400-Day Quota History**: Unsmoothed burndown curves (`quota_history_400d.json`, Douglas-Peucker simplification, stitched `early_refill` spans, flat idle plateaus, `< 20%` red Expected tail, interactive solo footer, `borderWidth: 0` stacked bars).
- **Symmetric Billing Metrics & Plot-Over-Table Grammar**: Unified `$0.00` Market Value reconciliation (`KPI Tile 1 == Model Breakdown == Project Cost Breakdown + unattributed`), always-open 4-tier `Subscription Break-Even` (`Ultra 20x` `$199.99`, `Ultra 5x` `$99.99`, `Pro` `$19.99`, `Plus` `$4.99`), unified **`Daily Cost`** (`Models | Projects` switcher, `Direct API` vs. `Market Value` legend, `daily_cost_by_pool`), and Top-10 `Client & Project Cost Breakdown` with `—` on pre-poller spillover.
- **Single Docs & Captures Sub-Bar (`#v9DocsSubbar`) & Synchronous Scope Guard**: Project-scoped `Tasks · Plan · Handoff · Workflows · Captures` + `Split with Captures` bar defaulting `.hidden` on `All Projects` frame one, paired with `Active Session` vs. `Project Scratchpad` uploads, optional-text `#1`/`#2`/`#3` lightbox pins, and `2`/`4`/`8` `3072×3072` batch sheets.
- **Workspace Notes Feed (`Relays`) & Project Groups Registry**: 30-day cross-project notes feed (`@all`, `@<group_tag>`, `@<slug>`, `@gemini`) with `Per-Project Receipt` isolation, `[STALE SYMBOL]` AST validation, and user-defined `0600` `AGY_DATA_DIR/project_groups.json`.
- **Home Lane Kickoff Guard & Workspace Claim Guard**: Server-enforced isolation blocking cross-lane `resume_headless=True` (`CROSS_LANE_EXECUTION_BLOCKED`) and foreign-workspace IDE claims (`WORKSPACE_MISMATCH`).
- **Two-Layer RAM Fleet Index & SWR Live Quota Overlay**: Sub-100ms span/project slicing (`fleet_index.py`) paired with `< 2ms` live quota overlay (`stats_swr.py`) and `< 8 KB` `/web/api/boot` snapshots.
- **Mechanized Notifications (`frame_v=1`) & Topbar Bell Popover**: 5 active factual triggers (`Remote Lease Approvals`, `Build Complete or Stalled`, `Directed Notes & Gemini Mentions`, `Quota Low < 20% or Refilled`, `Stream Disconnect Spikes`) wired to `#v9NoticeBtn` (`dedupe_key` upserts), RFC 8291 Web Push, and HMAC webhooks.
- **Gemini API Budget, Background API Run & API Code Review**: Two-window (`5h` `$5` / `7d` `$20`) AI Studio budget with HTTP 429 monthly spend-cap latch (`SPEND_CAP_REACHED`), `:8098` `/agentapi` Background API Runs at `0%` IDE burn, and Tier-0 `praxis_cloud_review` ahead of IDE sentinel fallback.
- **Thin-Coordinator Handoff Lifecycle & Hydrogen-First Surgeon Routing**: `< 250`-step Main Chat (`Carbon 4`) delegating `20–50`-step bounded `3–10`-file read-only searches to `repo-scout` (`Gemini Helium Medium`, escalating `10+`-file audits to `lead-architect` on `Carbon High`), `<= 120`-step everyday tasks to `gemini-surgeon` on `Hydrogen 4` (`$1.50/$7.50` default), intricate SVG/ECharts/grid/state-machine modules to `gemini-specialist` on `Neon 4`, guardrailed standalone scratch UI prototypes and new isolated test files (`Keep Worktree OFF` allowed when standalone; isolated worktree optional unless editing shared tracked files or running parallel writers) to `rapid-prototyper` on `Gemini Helium` (`prototype` mode), and `<= 60`-step audits to shell-free sentinels (`12` synced roles).
- **Run Advisor Data-Only Launch Card, Wave & Clean-Seam Rollover**: Deterministic 4-line Launch Card (`Session & Branch`, `Model & Mode`, `Quota Pools`, `Prompt`) guiding `<= 250`-step Waves, `220`/`300` Wave-start checks, and `450–500`-step clean-seam rotations.
- **Model & Connection Errors (`error_telemetry.py`, `stream_drops.py`)**: 5-category error classifier (`CACHE_VERSION = 2`) with 3 false-positive fixes, separate `Canceled or Interrupted` counter, Four-Hop stream drops, and `CACHE_VERSION = 12` 6 rework counters.
- **Price Book, Catalog Security Validator & OAW Pulse Sync**: Two-file `model_catalog.json` + `cost_ledger.json` (`catalog_validator.py`), `catalog_override.json`, `unmapped_models` barcode alerts, Dec 1 Carbon epoch (`$2/$10` -> `$4/$20`), Nov 30 sunset suppression, and 6-hour `pulse_sync.py` checks.
- **Protected-`main` PR CI Gate (`verify`) & MCP Wire Footprint**: `.github/workflows/ci.yml` checks (`pytest`, `--self-test`, `sync_agents.py --check`, `catalog_sync.py`, `build_github_showcase.py`, `--stdio` smoke) paired with `wire_schemas.py` (`tools/list` byte/KB caps) and `.agents/rules/*.md`.
- **Git Cockpit Tab & Three-Tier Session Attribution**: Visual branch lanes, live uncommitted tips (`<N> uncommitted`, `No commits yet`), `72px`/`76px` docked Timeline rail + scrimless drawer, Tier 1/2/3 session-to-commit attribution (`RETIRED.json` + handoffs -> `Agy-Session`/`Agy-Handoff` trailers -> Git authors), `700`-step `Context` bar, and secret-scrubbed diff reader.
- **Three-Route Public Project Site, Plot Types Guide, Circular Plot Info Popovers (7 Cards) & Depersonalized Real-Data Demo**: `./` Overview, `./demo/` Live Showcase, and `./docs/` Four-Layer 10-Chapter Docs paired with the **Plot Types Guide** (`STUDIO_TOUR.md#guide-to-overwatch-plot-types` & public site `#plot-guide`), **circular plot info popovers (7 cards)** (`v9_plot_help.{css,js}`), and **depersonalized real-data demo** export (`export_depersonalized_showcase.py` + `showcase_privacy_ext.py` with realistic general software engineering aliases, live `speed_first_pass` / `difficulty_workload` / `daily_cost_by_pool` / `workspace_series`, and fail-closed leak guard), plus `ghcr.io/frankxlt/agy-nexus-mcp` `--stdio` OCI container and `registry.modelcontextprotocol.io` `server.json` OIDC publishing.
- **Twelve-Role Wildcard Rollup**: Canonical `12`-role roster (`agents/README.md`, `role_aliases.py`) normalizing legacy aliases, wildcard tokens (`*-sentinel`, `*-surgeon`, `research`), and `s1_sub_*` variants into the `12` synced roles while keeping `Hydrogen 4` (`gemini-surgeon`, `test-auditor`) and `Gemini Helium` (`repo-scout`, `rapid-prototyper`) distinct.
- **Complexity-Tier Subagent Colors**: Deterministic subagent palette mapping roles by reasoning/complexity tier across Studio workload charts and tables, keeping Carbon, Neon, Claude, Hydrogen, and Helium tiers visually distinct in Light and Dark themes.
- **Card-Blended Deprecated Models**: Collapsible **Deprecated Models** and **Unregistered / Ad-hoc** rows shaded with card-blended muted panels in Studio Analytics & Billing tables so historical telemetry remains legible without competing with active models.
- **Strong-Spec Rapid-Prototyper & Helium `repo-scout`**: Unlocked `rapid-prototyper` (`Gemini Helium`, `prototype` mode) runs standalone scratch UI prototypes and new isolated test files even when isolated worktrees are disabled (`Keep Worktree OFF` allowed when standalone; isolated worktree optional unless editing shared tracked files or running parallel writers) under the **Strong-Spec Guardrail Contract** (`test-auditor` audit prior to `lead-architect` + `gemini-surgeon`/`gemini-specialist` promotion), paired with `repo-scout` on `Gemini Helium Medium` (`3–10`-file bounded read-only searches, `20–50` steps, escalating `10+`-file audits to `lead-architect` `Carbon High`).
- **5.6.x True Token Efficiency (`Efficiency Map` · `v9_speed_log.js`)**: Upgrade to `#v9SpeedCard`'s **Cache Efficiency** preset plotting `Cache Hit Rate (0%–100%)` against **Log-Scaled Tokens per Run** (`1k`/`3k`/`10k`/`30k`/`100k`/`300k`/`1M` ticks via companion `v9_speed_log.js`, backed by per-run `tokens_per_run`, `median_tokens`, `p25_tokens`, `p75_tokens`, scatter `tk`, and horizon tokens) overlaid with **equal-burn contour guides** (2–3 muted dashed background curves of constant **Uncached Equivalent** `Tokens × (1 − 0.9 × CacheRate)`), revealing a **True Lean Win** when `Span → 7d → 5h` trend circles shift down-and-left into a lower burn contour (even when shorter prefixes dip cache `%`) rather than masking prefix bloat.

---

## Workflow 1: WF-01 — Voice & Mobile Session Check-Ins & Read-In (`v5.1.0 / v5.2.1 / v5.3.1 / v5.4.1 / v5.4.2 / v5.4.6`)

### User Goal
Ask Gemini from mobile or desktop for an immediate, accurate status check-in on any project or session without risking unintended edits, build restarts, or verbose jargon dumps.

### Why It Matters
Mobile check-ins must stay strictly read-only, fit `390px` screens cleanly, and protect private codebases behind per-chat capability leases.

### End-to-End Summary
1. **Lease-Only MCP Gate (`nxl_`), Three-Stage Onboarding & Standing Session Monitor**:
   - Every private Nexus tool fails closed (`LEASE_REQUIRED`) until given an active per-chat `nxl_` `lease_token` (`0600` SHA-256 `token_digest` in `session_leases.json`).
   - Unleased callers run `unlock_sessions(request_lease_session="discover")` for a `4-character` Match Code under the configurable **Pending Lease Approval Window** (`30-minute` / `1800s` default, `15m | 30m | 1h` in `Settings -> Security and Timeouts`), live SSE + RFC 8030 Web Push 1-tap actions, and `/web/approve` fallback, then mount 1:1 (`Standing Read-Only` + timed fallback vs. `LEASE_REVOKED`).
   - Approving `discover` with the **No-Expiry Read-Only Duration Pill** (`No Expiry` -> `Standing Read-Only Discovery`, disabling `Idle Timer` pills; disabled for `read_write` / `read_handoff`) mints an unmounted **Standing Session Monitor Lease** for cross-project read-only status checks (`unlock_sessions` search, `get_session_tree`, `list_saved_sessions` without raw brain markdown, read-only `manage_background_run`, and `list_relay_headers`) without auto-mutating into a single-project lease, while failing closed on workspace reads, git diffs, full session/transcript loads, relay writes/receipt mutations, and handoffs (requiring a project-pinned mounted lease).
   - **Standing-Fallback Write-Upgrade Claim** lets an expired timed token backed by a project-wide `standing` read-only lease claim a `write_upgrade` for a newer session in the same project (`fb_lid == up_lid`) while blocking cross-session peer hijacks (`up_lid != fb_lid`).
2. **Greenfield Cold-Start Lease & Zero-Session Project Mount (`v5.4.1`)**:
   - Callers launching a brand-new repository pass `create_new_project=True` (or `new_project:<slug>`) to trigger `PENDING_APPROVAL` creation/mount approval (`build_new_project_pending_payload`).
   - Mounted leases for projects with zero active sessions (`allow_zero_session_project=True`) permit inspecting workspace files, git diffs, and `docs/WORKFLOWS.md` while failing closed on session-only `transcript:` and `brain:` URIs.
3. **Delta Read-In, Wire Caps & Visual Verification Links**:
   - `load_session_into_gemini(last_seen_step=...)`, `inspect_git_diff(git_tree_hash=...)` (`< 1 KB` unchanged fast path), 64-line Unicode sanitization, and `symbol:<path>#<sym>` AST slices keep responses `< 20 KB` (`17.5 KB` `get_session_tree` and `polyglot_map` caps).
   - Responses emit `workflow_status`, `WF-01..WF-NN` + `Common Terms`, **7-day** `%3A`-encoded `/web/media/` HTTPS links (**Percent-Encoded Media Scope**), `gallery_url` (**Signed Session Gallery Page**), **Top-Level Verified URL List** (`verified_urls`), **Embedded Plain-Label Web Links**, lightbox `pins`, and **Opt-In Gemini VM Visual Audit** (`Google-Agent` + `view_file`).
4. **Five Top-Down Reply Shapes, Session Routing, Plain-Prose Translation & Timed Follow-Ups (`v5.4.1 / v5.4.2 / v5.4.6`)**:
   - All 15 Nexus tools enforce **Five Top-Down Reply Shapes** (superseding legacy **Two-Speed Mobile Reply** and **Roadmap Tally** boilerplate with top-down status/trade-off -> links/blockers -> 2–4 bullets -> single `Next` line + `@Agy Nexus Mcp` `<FollowUp` / `<ElicitationsGroup>` chip) and **Plain-Prose Identifier Translation** (translating functions, flags, error codes, and paths into everyday prose; backticks strictly for runnable commands; UUIDs strictly inside hidden `query` attributes).
   - `load_session_into_gemini` routes session reads across `completed_closeout`, `blocked_decision`, and `status_checkin` shapes, while running and headless check-in follow-up buttons display concrete **wall-clock check-in target times** so mobile callers know when to tap back for an update.
5. **Detailed Runbook**: [WF-01 Detailed Runbook](workflows/wf_01_05_sessions_handoffs.md#wf-01)

---

## Workflow 2: WF-02 — Clear Stage-Specific Handoffs (`v5.1.0 / v5.2.1 / v5.3.1 / v5.4.1 / v5.4.2 / v5.4.3 / v5.4.6`)

### User Goal
Delegate scoped work to Antigravity in clear human prose using five modes (`feature_update`, `new_project`, `bug_or_visual_fix`, `prototype`, `release_closeout`) with deterministic routing and zero cross-lane collisions.

### Why It Matters
Line-number code dumps caused a historical **42.6% rework rate**. Binding `WF-XX` sections, `Common Terms`, home-lane guards, and proportional execution keeps first-pass builds reliable.

### End-to-End Summary
1. **4-Gate Pre-Flight & `read_handoff` Step-Up**:
   - Requires a mounted `read_handoff` `nxl_` lease matching `caller_project` (**Write-Upgrade Claim Priority** claims approved `lreq_*` upgrades even alongside standing/expired tokens; **Zero Auto-Minted Leases**; **Pending Lease Approval Window** `1800s` default; **Greenfield Cold-Start Lease** & **Zero-Session Project Mount**).
   - Gates enforce `NEEDS_WORKFLOW_SPEC` (`new_project`), `WORKFLOW_BOOTSTRAP_REQUIRED`, `HANDOFF_REJECTED_PLAIN_LANGUAGE`, and matched `WF-XX` + `Common Terms` injection (never bypassed by `allow_chained_publish=True` except pure `release_closeout`).
2. **Compact `< 4 KB` Inbox, Guards & Headless Launch Card Suppression (`v5.4.6`)**:
   - `praxis_handoff_inbox` projects `< 4 KB` headers; `send_handoff_and_resume` enforces **Home Lane Kickoff Guard** (`CROSS_LANE_EXECUTION_BLOCKED`) and applies **Headless Launch Card Suppression** (`include_card=False`, `launch_card_required=false` when `resumed=true` on headless auto-runs), emitting the verbatim 4-line **Data-Only Launch Card** + `ready_to_run` chips strictly when staged manually or on failed headless launch (`launch_card_required=true`); `praxis_claim_handoff` enforces **Workspace Claim Guard** (`WORKSPACE_MISMATCH`) and `320`/`450–500` seam warnings.
3. **Surgical Fast-Path, 4-Step `plan` Coercion & Guardrailed Prototyping (`v5.4.3`)**:
   - Compact non-security fixes and `release_closeout` (**Fast-Closeout Preservation**) stay on **Surgical Fast-Path** (`< 250` Main Chat steps, `Hydrogen-First` default via `gemini-surgeon` on `Hydrogen 4`, `< 18 KB` `praxis_review_bundle`), while `new_project`, multi-deliverable `feature_update`, `>= 6,500`-char specs, or security/auth changes coerce to full `plan` + `praxis_cloud_review` / sentinel review; bounded `3–10`-file read-only searches (`20–50` steps) route to `repo-scout` (`Gemini Helium Medium`, escalating `10+`-file architectural audits to `lead-architect` on `Carbon High`).
   - `prototype` mode unlocks **Strong-Spec Rapid-Prototyper on Gemini Helium** (`rapid-prototyper`) for standalone scratch UI prototypes and new isolated test files even when isolated worktrees are disabled (`Keep Worktree OFF` allowed when standalone; isolated worktree optional unless editing shared tracked files or running parallel writers) under the **Strong-Spec Guardrail Contract**, audited by `test-auditor` before `lead-architect` (`Carbon 4`) and `gemini-surgeon`/`gemini-specialist` (`Hydrogen 4`/`Neon 4`) production promotion.
4. **Headless 9-Second Polling, 450–500-Step Rotation, Timed Follow-Ups & Five Top-Down Reply Shapes (`v5.4.1 / v5.4.2 / v5.4.6`)**:
   - Headless runs without a live GUI tab execute commands via **Foreground 9-Second Polling** (`WaitMsBeforeAsync=9000`) so agents avoid intermediate idle planner responses before short commands finish.
   - Clean sessions rotate proactively via **450-to-500-Step Session Rotation** (`create_new_session=True` + `retire_session=True`) ahead of `700`-step limits, running/headless handoff follow-up buttons carry **wall-clock check-in target times**, and replies follow **Plain-Prose Identifier Translation** + **Five Top-Down Reply Shapes** (`handoff_launch` without a redundant card when `resumed=true`).
5. **Detailed Runbook**: [WF-02 Detailed Runbook](workflows/wf_01_05_sessions_handoffs.md#wf-02)

---

## Workflow 3: WF-03 — Overwatch Analytics Across Form Factors (`v5.2.1 / v5.4.0 / v5.4.1 / v5.4.2 / v5.4.3 / v5.4.4 / v5.4.5 / v5.5.1 / v5.5.2 / v5.5.3 / v5.6.1 / v5.6.x`)

### User Goal
Monitor operational telemetry, live quota burndowns, workload calipers, and client billing across phone (`390px`), unfolded foldable (`860px–900px`), and desktop (`1440px–2560px+`) viewports.

### Why It Matters
Clean separation between operational `Analytics` (`Steps · Tokens`) and financial `Billing Metrics`, passkey-only external security, and responsive density keep telemetry legible with zero horizontal overflow.

### End-to-End Summary
1. **Passkey-Only External Auth, Session-Expiry Re-Prompt & 6-Tab Cockpit**:
   - `_resolve_html_boot_auth` omits password controls off `AGY_RECOVERY_ALLOWED_IPS` (`403 RECOVERY_IP_NOT_ALLOWED`); approved IPs validate `< 10ms` with `HttpOnly SameSite=Strict` cookies, while `/web/approve` handles expired sessions (`401`) with an in-place Passkey re-prompt flow plus a `Review Active` fallback for superseded notification links.
   - Row 1 houses scope picker, `Launch`, monochrome `#v9PoolJumpBtn` (`min(5h, 7d)` with `(7d)`/`wk` bottleneck tags + `Provider Cap`/`28d Cap` scopes) + `#v9PoolPopover`, Bell `#v9NoticeBtn`, and `#v9ProfileBtn` (the **three-group User Profile overlay** `#v9ProfileDrawer`); Row 2 renders `Analytics · Billing Metrics · Handoffs · Relays · Docs & Captures · Git` (collapsing `< 680px` into the `56px` mobile bottom dock) with `window.scrollY` persistence and `#v9Row2RepoLink`.
2. **Ordered `Analytics`, Heatmaps, Pacers & `Billing Metrics` (`v5.4.2 / v5.4.3 / v5.4.4 / v5.4.5 / v5.5.3 / v5.6.1 / v5.6.x`)**:
   - Orders `#v9KpiGrid` (`Steps and Tools`, `Tokens and Cache`, `Live Pool Headroom` aligned `min(5h, 7d)` with `(7d)`/`wk` tags + paired `5h` vs `7d` reset countdowns, `Use in IDE` / scoped `Project Throughput`, `Session & Context Health`, `Workspace MCPs`) -> `Activity Heatmap` (`Jan 1–Dec 31` `>= 52w`, `3px` gutter, `1px` `<svg>` stepped month divider, `inset 0 0 0 2px` ring, grayscale `is-out`) -> `Live Quota & Burndown` (continuous `>= 2`-point 7d `Actual` curves with `[refillStartX, 100]` anchors even on `earlyRefill`, plus `0%` Capped Metered API clamp) / flat `#v9ScopedPacerBar` -> unified **Workload Over Time** (`v9_workload_unified.{css,js}`, consolidating `#v9ModelCard`, `#v9SubCard`, and `#v9ProjCard` behind a shared `Models | Subagents | Projects` [`Sessions` when scoped] switcher with locked DOM order preserved and `~2,400px` scroll reclaimed, plus an under-plot `Difficulty: Combined | Split L-M-H` bridge bar with within-hue stepping [`H 100%`, `M 68%`, `L 38%` + SVG `decal` hatch] and 1-to-1 row expansion via `difficulty_telemetry.py` + demo fallback across `Model` **PriceBook `r4` Hydrogen-first target guide bars**, `Subagent` **12-role rollup** / **Complexity-Tier Subagent Colors** / **Card-Blended Deprecated Models**, and `Top Projects` / `Project Sessions` calipers) -> **Efficiency Map** (`#v9SpeedCard` directly above `#v9WireCard` with matching Plot Help heading across all entity views: `Models | Subagents | Projects` switcher [`Sessions` when globally scoped, plotting top-10 recent chromatic + 11+ grayscale swatches + all active projects in the table], single-row 4-preset **Plot Purpose** toolbar [`First-Pass Speed`, `Cache Efficiency`, `7d Code Survival`, `Rework Drag`] keeping `0%`–`100%` Y-axes on `First-Pass Speed` / `7d Code Survival` / `Rework Drag` while **`Cache Efficiency` (`5.6.x True Token Efficiency`)** plots `Cache Hit Rate (0%–100%)` vs. **Log-Scaled Tokens per Run** [`1k`/`3k`/`10k`/`30k`/`100k`/`300k`/`1M` ticks via companion `v9_speed_log.js`, per-run `tokens_per_run` / `median_tokens` / `p25_tokens` / `p75_tokens` / scatter `tk` / horizon tokens] with 2–3 muted dashed **equal-burn contour guides** of constant **Uncached Equivalent** [`Tokens × (1 − 0.9 × CacheRate)`], muted mono in-grid Y/X captions and active-column highlight, under-plot `Difficulty: Combined | Split L-M-H` Fill-vs-Ring geometry [`H` solid circle, `M` hollow solid ring with punch-out, `L` hollow dashed ring with punch-out; Hue = Entity, Opacity = Recency `95%/45%/16%`], `True Scatter: Age` / `Spread Bars` / `Off`, `Deprecated (N)` toggle, `Show All` solo reset, floating click popover tooltip with `Cache Hit Rate`, sortable 9-col Studio table, footer legend, and linked `Span → 7d → 5h` solo trend circles on row or center-ring tap where a **True Lean Win** shifts down-and-left into a lower burn contour even when shorter prefixes dip cache `%` vs. prefix bloat, via `speed_horizons.py` and `v9_speed_trends.js`) -> `MCP Wire Footprint` (`#v9WireCard`, `log`-X scatter + `Top MCP Sub-Tools`) -> `Errors` -> `Activity by Hour of Day` -> `Efficiency & Rework`, with **circular plot info popovers (7 cards)** (`v9_plot_help.{css,js}`) and the **Plot Types Guide** (`STUDIO_TOUR.md#guide-to-overwatch-plot-types`) spanning `Activity Heatmap`, `Live Quota & Burndown`, `Workload Over Time`, `Daily Cost`, `Efficiency Map`, `MCP Wire Footprint`, and `Activity by Hour of Day`.
   - `Billing Metrics` delivers `$0.00` Market Value reconciliation across `Subscription Break-Even`, unified **`Daily Cost`** (`v9_billing_unified.{css,js}` with `Models | Projects` switcher, `Direct API` vs. `Market Value` legend, `daily_cost_by_pool`, and `(i)` plot help popover), and `Client & Project Cost Breakdown`, backed by **PriceBook `r4`** (`Gemini Helium` rates + Hydrogen-first targets), the **12-role subagent rollup**, and **Card-Blended Deprecated Models**.
3. **Period-by-Resolution 3x7 Grid, DPI Muting, Density-Tied Bar Borders, Corners & Palettes (`v5.3.0 / v5.4.0 / v5.5.1 / v5.5.2`)**:
   - Replaces flat timeframe pills with the **Period-by-Resolution 3x7 Grid** (`To Date` [`MTD/QTD/YTD`] vs. `Rolling` [`30d/90d/52w`] `28px` inset slide toggle × 7 cadences `6h`, `12h`, `1d`, `2d`, `1w`, `2w`, `1mo`) governed by **Dynamic Marker-Width DPI Muting** (`< 2` bars or `< 5px` pitch muted, `5px–8px` pitch auto-hiding point dots so `390px` `Year × 1w` stays legible, plus auto-coarsening on resize, fold, or mode flip).
   - Reconnects **`Balanced`** (`d2`, `42–44px` rows) vs. **`Compact`** (`d3`, `32–36px` rows) across Analytics tables, KPI strips, and Pacers with coalesced `rAF` resize sync, **Density-Tied Bar Borders** (`d2` `1px` card seams vs. `d3` `0px`/transparent stacked bar borders re-rendering live on `v9-density-changed`), **Corners Dial** (`Sharp` / `Subtle` / `Rounded`), 4 Light/Dark palettes, Pass 6 mobile phone polish, and cross-tab parity with **Wave 3 Inline `Relays` Accordion**.
4. **Detailed Runbook**: [WF-03 Detailed Runbook](workflows/wf_03_06_09_studio_and_site.md#wf-03)

---

## Workflow 4: WF-04 — Unified Scope Docs & Captures, Handoffs & Project Scratchpad (`v5.2.0 / v5.2.1 / v5.4.0 / v5.4.2`)

### User Goal
Inspect session docs (`Tasks · Plan · Handoff · Workflows · Captures`), annotate screenshots with optional-text `#1`/`#2`/`#3` pins, batch-upload captures (`Active Session` or `Project Scratchpad`), and export crisp stitched sheets or archives.

### Why It Matters
Keeps document reading, visual pin feedback, and multi-image Gemini exports uncluttered across `390px` phones and `1440px+` desktops.

### End-to-End Summary
1. **Single Sub-Bar, Synchronous Scope Guard & Isolated Grids**:
   - `#v9DocsSubbar` and `#v9WsWorkbench` default `.hidden` synchronously on frame one when `All Projects` is active (`#v9DocsHomeRollup` shown).
   - Scoped galleries separate session captures from collapsed **Shared Repo Assets** (`#v9GalAllBtn` targets strictly `sessionCaps`).
2. **Tap-to-Pin Lightbox, Scratchpad Fallback Uploads & `3072×3072` Batch Exports (`v5.4.2`)**:
   - Users tap screenshots to place `#1`/`#2`/`#3` pins (`x_pct`, `y_pct`, optional `note`/`companion_note` in `0600` `image_pins.py`) without forced modals, upload to `brain/<conv_id>/scratch/` or `.projects/<slug>/scratch/` (with **retired or zero-session repo uploads** automatically falling back to **Project Scratchpad** and surfacing in **Docs & Captures**), and export `2`/`4`/`8` lossless `3072×3072` sheets via **Share Sheets (K)**, **`⬇ Sheets (K)`**, **`⬇ PNGs (N)`**, or **`⬇ ZIP (N)`**.
3. **Density Reconnection & Mobile Lightbox (`v5.4.0`)**:
   - Reconnects **`Balanced`** (`d2`) vs. **`Compact`** (`d3`) spacing across `#v9HandoffsView` (2-line inbox + `#v9HandoffDrawer`), `#v9DocsHomeRollup`, and `#v9DocsSubbar`, while `< 640px` `#v9LightboxDialog` reflows into a two-band header with clean filename truncation.
4. **Detailed Runbook**: [WF-04 Detailed Runbook](workflows/wf_01_05_sessions_handoffs.md#wf-04)

---

## Workflow 5: WF-05 — In-Place Release Closeout, Worktree Cleanup & Ticket Retirement (`v5.4.1`)

### User Goal
Close out completed Waves cleanly by running bounded verification, updating `docs/WORKFLOWS.md` and `docs/workflows/*.md`, stamping Git Bounds, committing/pushing on `develop`, and retiring the session in place.

### Why It Matters
Prevents stale worktrees, stuck `IN_WORK` tickets, outdated workflow baselines, and unnecessary idle turns during headless verification.

### End-to-End Summary
1. **CI Gate, Modular Budgets & Modular Workflow Index Check (`v5.4.1`)**:
   - Pushes to `develop` and PRs to `main` run `.github/workflows/ci.yml` (`verify`), enforcing `<= 500L` modules (`650L` ceiling, `<= 100L` functions) and `< 8.6 KB` `tools/list` schema budgets.
   - `praxis_update_handoff(status="COMPLETED")` verifies fingerprints and git status across both `docs/WORKFLOWS.md` and `docs/workflows/*.md` (`WORKFLOW_DOC_NOT_UPDATED` if unmodified on required deltas) and stamps **Handoff Git Bounds** + optional 3-line `gotchas`.
2. **Headless Foreground 9-Second Polling & 450–500-Step Rotation (`v5.4.1`)**:
   - Headless verification commands without a live GUI tab use **Foreground 9-Second Polling** (`WaitMsBeforeAsync=9000`) so commands finish synchronously without emitting premature intermediate idle planner turns.
   - Clean sessions rotate proactively at **450-to-500-Step Session Rotation** (`create_new_session=True` + `retire_session=True`) ahead of `700`-step limits.
3. **Fast-Closeout Preservation & Deferred Retirement**:
   - Zero-edit `release_closeout` stays on `fast` mode (`is_surgical_fast_path`), emits **Full HTTPS Closeout Links** (`verified_urls`) with **Plain-Prose Identifier Translation**, defers `RETIRED.json` until `git commit` + `git push` succeed (`retire_after_closeout=True`), prunes worktrees, and reconciles via `reconcile_completed_tickets` + `extract_prior_session_baton`.
4. **Detailed Runbook**: [WF-05 Detailed Runbook](workflows/wf_01_05_sessions_handoffs.md#wf-05)

---

## Workflow 6: WF-06 — Quiet UI `v9.3.0` Live `/web` Studio & Interactive GitHub Pages Showcase (`v4.0.8 / v5.2.1 / v5.4.0 / v5.4.3 / v5.4.4 / v5.4.5 / v5.4.6 / v5.5.1 / v5.5.2 / v5.5.3 / v5.6.1 / v5.6.x`)

### User Goal
Serve Quiet UI `v9.3.0` as the primary `/web` and `/web/v9` studio backed by live Language Server probes, sortable caliper tables, unified `$0.00` billing, the **three-group User Profile overlay** (`#v9ProfileDrawer`), and a zero-leak GitHub Pages showcase (`gh-pages`).

### Why It Matters
Preserves strict security, visual polish, and bundle parity across live authenticated `/web`, `?demo=1`, and static showcase deployments.

### End-to-End Summary
1. **Live `/web` Shell, PWA Parity, Passkey Re-Prompt & `6-tab cockpit`**:
   - Serves `v9.3.0` HTML (`Vary: Accept-Encoding, Cookie`, `no-store`), `v9_auth_boot.js`, `v9_period_grid.js` / `v9_period_grid.css`, `v9_overlay_shell.css` / `v9_overlay_helpers.js`, `v9_speed_log.js`, and `v9_plot_help.{css,js}` across `PWA_ASSETS` / `SHELL_ASSETS` / `v9/dist/` bundles (`agy-nexus-v5.6.1` service-worker cache), and the **6-tab cockpit** (`Analytics`, `Billing Metrics`, `Handoffs`, `Relays`, `Docs & Captures`, `` `Git` ``) anchored by the **three-group User Profile overlay** (`#v9ProfileDrawer`, `min(88vw, 1040px)` `>= 780px`, full-screen sheet + single picker `< 780px`) covering **Account and Access** (Profile and Passkeys, Active Leases with search/filter, Match Code approval, Lock All Leases `#v9LockBtn`), **Settings** (Appearance, Security and Timeouts `2h/4h/8h`, `1h/2h/4h`, `15m/30m/1h`, Budget and Pricing without duplicate Updates, Notifications including auto-dismiss rule), and **System and Community** (Updates and Health with auto-check toggle, Check for Updates, upgrade command, Workstation Code Health, collapsible release notes; Newsfeed with expandable Technical Details disclosure; Support and Glossary with Report Issue + Metric Glossary) plus **Pending Lease Approval Window** (`1800s` default, `#v9LeaseRequestStatus`) and the `/web/approve` `401` Passkey session-expiry re-prompt flow + `Review Active` recovery button.
2. **Tables, Calipers, Carets, Unified Workload, `#v9SpeedCard`, `Daily Cost`, Popovers & Pacers (`v4.0.8` / `v4.7.2` / `v4.7.4` / `v5.4.4` / `v5.4.5` / `v5.5.1` / `v5.5.3` / `v5.6.1 / v5.6.x`)**:
   - Implements **Multi-Column Table Sorting** (`Age`, preserved `origIdx`), **Hybrid Range Whiskers & Target/Seam Caret Bars** (`320│ / 700▾` on `Project Sessions`), unified **Workload Over Time** (`v9_workload_unified.{css,js}` consolidating `#v9ModelCard`, `#v9SubCard`, and `#v9ProjCard` under `Models | Subagents | Projects`/`Sessions`, `~2,400px` scroll reclaimed, `Difficulty: Combined | Split L-M-H` within-hue stepping `H 100%`/`M 68%`/`L 38%` + SVG `decal` hatch and 1-to-1 row expansion via `difficulty_telemetry.py` + demo fallback), unified **`Daily Cost`** (`v9_billing_unified.{css,js}`, `Models | Projects` switcher, `Direct API` vs. `Market Value` legend, `daily_cost_by_pool`), **Efficiency Map** (`#v9SpeedCard` directly above `#v9WireCard` with matching Plot Help heading across all entity views: `Models | Subagents | Projects` switcher [`Sessions` when globally scoped, top-10 recent chromatic + 11+ grayscale swatches in plot + all active projects in table], single-row 4-preset **Plot Purpose** toolbar [`First-Pass Speed`, `Cache Efficiency`, `7d Code Survival`, `Rework Drag`] keeping `0%`–`100%` Y-axes on `First-Pass Speed` / `7d Code Survival` / `Rework Drag` while **`Cache Efficiency` (`v5.6.1` True Token Efficiency)** renders `Cache Hit Rate (0%–100%)` vs. **Log-Scaled Tokens per Run** [`1k`/`3k`/`10k`/`30k`/`100k`/`300k`/`1M` ticks via `v9_speed_log.js`, backed by per-run `tokens_per_run`, `median_tokens`, `p25_tokens`, `p75_tokens`, scatter `tk`, and horizon tokens] with 2–3 muted dashed **equal-burn contour guides** of constant **Uncached Equivalent** [`Tokens × (1 − 0.9 × CacheRate)`], `0.625rem` muted mono in-grid Y/X captions and active-column highlight, under-plot `Difficulty: Combined | Split L-M-H` Fill-vs-Ring legend and marker geometry [`H` solid circle, `M` hollow solid ring with punch-out, `L` hollow dashed ring with punch-out; Hue = Entity, Opacity = Recency `95%/45%/16%`], `True Scatter: Age` / `Spread Bars` / `Off`, `Deprecated (N)` card-blended muted gray toggle, `Show All` solo reset, floating click popover tooltip with `Cache Hit Rate`, sortable 9-col Studio table with `Cache %` + right-aligned `Rework` and `75–100%` First-Pass Clean bar, footer legend, and linked `Span → 7d → 5h` solo trend circles highlighting **True Lean Win** down-and-left contour crossings even on cache `%` dips vs. prefix bloat via `speed_horizons.py` + `v9_speed_trends.js`), **circular plot info popovers (7 cards)** (`v9_plot_help.{css,js}` across `Activity Heatmap`, `Live Quota & Burndown`, `Workload Over Time`, `Daily Cost`, `Efficiency Map`, `MCP Wire Footprint`, and `Activity by Hour of Day`) paired with the **Plot Types Guide** (`STUDIO_TOUR.md#guide-to-overwatch-plot-types`), `Model Workload` (**PriceBook `r4` Hydrogen-first white target guide bars**: `45/20/20/5` & `7/3` on `ultra-20x`, `38/17/15/5` & `17/8` on `ultra-5x`, `0–50%` zoomed caliper headers, `hourly_timeline` local-clock alignment, `STANDBY` expired rollover), `5-Hour` & `7-Day` Pacers (continuous `>= 2`-point `Actual` curve with `[refillStartX, 100]` origin/refill anchor even on `earlyRefill`, `0%` Capped Metered API clamp on active latch/28d exhaustion, `< 20%` red tail, solo footer rows, and density-tied bottom-up stacked bar borders: `1px` card seams in `d2` vs. `0px`/transparent in `d3`), `min(5h, 7d)` `(7d)`/`wk` Pool Headroom alignment across `#v9PoolJumpBtn`, `#v9PoolPopover`, and Tile 3, `inset: -3px -1px` flush topbar hit halos (`v4.7.4`), and `#v9GalAllBtn` excluding **Shared Repo Assets**.
   - **Period-by-Resolution 3x7 Grid & Early-YTD Sub-Day Slots (`v5.5.1`)**: `v9_period_grid.js` / `v9_period_grid.css` drive the `To Date` (`MTD/QTD/YTD`) vs. `Rolling` (`30d/90d/52w`) × 7-cadence (`6h`–`1mo`) selector with Dynamic Marker-Width DPI Muting (`5px–8px` dot auto-hide + auto-coarsen), while `stats_series.py` emits `1h` sub-day base slots for early-YTD (`<= 92d`) windows and keeps `> 92d` Year windows on daily base slots (`< 20 KB`).
   - **Full-Year Calendar Heatmap & Stepped Month Dividers (`WF-06`)**: Uses **Consistent Quartile Buckets Across Metrics**, **Clear Out-of-Window Desaturation** (`is-out`), **Full `Jan 1–Dec 31` (`>= 52w`) Right-Scrolled Strip & 1st-of-Month Headers**, `inset 0 0 0 2px` `.is-selected` rings, and `#v9GalAllBtn` excluding **Shared Repo Assets**.
3. **Density, Corners, Palettes, Accordions & Depersonalized Real-Data Demo Showcase (`v5.3.0` / `v5.4.0` / `v5.4.3` / `v5.4.4` / `v5.4.5` / `v5.4.6` / `v5.5.1 / v5.5.2 / v5.6.1`)**:
   - Reconnects **`Balanced`** (`d2`) vs. **`Compact`** (`d3`) with coalesced `rAF` resize sync and live `v9-density-changed` chart option re-rendering (`1px` card seams in `d2` vs. `0px`/transparent borders in `d3`), **Corners Dial** (`Sharp`/`Subtle`/`Rounded`), 4 Light/Dark palettes, **Complexity-Tier Subagent Colors** + `12`-row Subagent cap, **Card-Blended Deprecated Models** shading, `--v9-stage-max` (`1480px`/`1920px`/`2240px`) wide tiers, **Wave 3 Inline `Relays` Card Expansion**, `OAW GitHub Login Pill`, `Community Pulse`, `Visual Screen Tagging`, **depersonalized real-data demo** export (`export_depersonalized_showcase.py` + `showcase_privacy_ext.py` generating realistic general software engineering aliases, live `speed_first_pass` / `difficulty_workload` / `daily_cost_by_pool` / `workspace_series`, and fail-closed leak guard), and `scripts/build_github_showcase.py` (`0`-leak privacy gate + `scripts/visual_matrix.py` / `visual_matrix_checks.py` bounded post-Deadbolt Studio hydration wait of up to `8s` for hidden auth gate, populated project count selector, non-dash live quota header pill, and rendered workload rows, failing closed with `unhydrated_studio` on timeout before capturing `390x844`, `860x1080`, and `1440x900` Light/Dark verification screenshots).
4. **Detailed Runbook**: [WF-06 Detailed Runbook](workflows/wf_03_06_09_studio_and_site.md#wf-06)

---

## Workflow 7: WF-07 — Public GHCR Container, Stdio Mode & MCP Registry OIDC Publishing (`v4.0.8 / v4.3.0 / v5.5.2 / v5.5.3`)

### User Goal
Install `AGY-Nexus MCP` in one click from the Official MCP Registry or GitHub MCP Registry via `ghcr.io/frankxlt/agy-nexus-mcp:5.5.2` (`--stdio`) or native Windows 11 / POSIX Python while keeping local HTTP and `/web` Studio intact.

### Why It Matters
Zero-secret `--stdio` container startup, OIDC-verified publishing, and stdlib cross-platform locking let external MCP clients run safely on Linux, macOS, and native Windows 11 without managing reverse proxies or third-party lock packages.

### End-to-End Summary
1. **Zero-Stdout `--stdio` & Registry Metadata (`v4.0.8`)**:
   - `docker run -i --rm ghcr.io/frankxlt/agy-nexus-mcp:5.5.2 --stdio` routes all diagnostics to `stderr` (`0` stdout banners), permits public `initialize`/`tools/list`/`list_models_and_agents(style="ascii")`, and fails closed on private tools unless unlocked.
2. **OIDC Publishing, CLI Entrypoints & Native Windows 11 Support (`v4.3.0` / `v5.5.2`)**:
   - `.github/workflows/publish-mcp.yml` builds/signs via `sigstore/cosign-installer` and `mcp-publisher login github-oidc` for `server.json` (`2025-12-11`), `cli_entrypoints.py` installs `agy-visual-matrix` and `agy-check-digest`, and Nginx Proxy Manager snippets defer WebSocket headers cleanly to the proxy toggle.
   - `v5.5.2` adds native Windows 11 support: stdlib `src/agy_nexus/file_lock.py` (`msvcrt.locking` on Windows, `fcntl.flock` on POSIX, `safe_fchmod*` guards), `tzdata>=2024.1; sys_platform == 'win32'`, and `file://` drive-letter & UTF-8 decoding with UNC/SMB SSRF and control-byte rejection across call sites and `host_bridge`.
3. **Detailed Runbook**: [WF-07 Detailed Runbook](workflows/wf_07_08_11_12_platform_git.md#wf-07)

---

## Workflow 8: WF-08 — Shared Price Book Sync, Subagent Model Adjudication & Unmapped Barcode Alerts (`v4.1.0 / v5.0.0 / v5.2.1 / v5.3.1 / v5.4.3 / v5.4.5 / v5.5.2 / v5.5.3 / v5.6.1`)

### User Goal
Keep API pricing and new `M*` model codes synced cleanly from upstream Price Books and OAW Pulse without manual JSON edits, track intended vs. inherited subagent execution, and reconcile 4-tier USD spillover accurately.

### Why It Matters
Protects pricing integrity against XSS/SSRF/tampering, eliminates false-positive drift after Dec 1 rate epochs and Nov 30 sunsets via active-date epoch comparison, targets `develop` cleanly, and attributes subagent runs accurately.

### End-to-End Summary
1. **Two-File Price Book, Security Gate & `develop` Bot Sync (`v4.1.0` / `v5.4.5` / `v5.5.2` / `v5.5.3`)**:
   - `model_catalog.json` (`catalog_revision: 4`, `2026-12-21`, locked Hydrogen-first `target_pct`: `45/20/20/5` & `7/3` on `ultra-20x`, `38/17/15/5` & `17/8` on `ultra-5x`, preserving `90/10` and `75/25`) + `cost_ledger.json` validate against Draft 2020-12 schemas (`<= 256 KB`, `https://` vendor allowlist in `catalog_validator.py`), documented in `src/agy_nexus/data/README.md`, and sync via `.github/workflows/catalog-sync.yml` (`git diff --name-only` path allowlist, `AGY_CATALOG_BRANCH` defaulting to `develop` with clean `git checkout -B "$BOT_BRANCH" HEAD` reset and active-date `pick_diff_epochs` / `compute_catalog_diff` comparison) or `0600` `catalog_override.json` via `#v9NoticeBtn` / `#v9SettingsPriceBookBtn`.
   - In `v5.5.3`, `.github/workflows/catalog-sync.yml` installs `-e .`, runs `--render-docs`, `--validate-strict --require-jsonschema`, `--render-docs --check`, and path-allowlist/symlink/`antigravity_ide` lock checks before `pytest`, while structured Price Book JSONs under `src/agy_nexus/data/` (and `schemas/`) are exempt from the 500-line source ceiling and governed by the `<= 256 KB` byte cap (`MAX_CATALOG_BYTES`).
2. **Subagent Adjudication, Epochs, 12-Role Rollup & `tier_billing.py` (`v5.0.0` / `v5.2.1` / `v5.4.3` / `v5.5.3` / `v5.6.1`)**:
   - Displays `Intended: Sonnet 5.5 · Ran: 84% Carbon 4 (inherited)`, `unmapped_models` 1-click issue links, Dec 1 Carbon rate epoch (`$2/$10` -> `$4/$20`), Nov 30 sunset `MODEL_SUNSET` suppression, and USD-only `Subscription Break-Even` plus unified **`Daily Cost`** (`daily_cost_by_pool`) across `Ultra 20x`, `Ultra 5x`, `Pro`, and `Plus`.
   - Enforces the permanent **12-role canonical roster** (`Hydrogen 4` everyday defaults for `gemini-surgeon`/`test-auditor`, `Gemini Helium Medium` for bounded `3–10`-file `repo-scout` searches escalating `10+` to `lead-architect` `Carbon High`, plus unlocked standalone `rapid-prototyper` on `Gemini Helium High` with `Keep Worktree OFF` allowed for standalone scratch UI prototypes & new isolated test files), **Twelve-Role Wildcard Rollup** (`*-sentinel`, `*-surgeon`, `research`, `s1_sub_*`), **Complexity-Tier Subagent Colors**, and **Card-Blended Deprecated Models**.
3. **6-Hour OAW Pulse Catalog Sync (`v5.3.1`)**:
   - `pulse_sync.py` runs conditional `ETag` `GET /v1/pricing` checks, displays human-readable `label` drift alerts in `#v9SettingsPulseDriftMount`, and submits opt-outable 6-hour anonymous boolean heartbeats (`POST /v1/heartbeat`).
4. **Detailed Runbook**: [WF-08 Detailed Runbook](workflows/wf_07_08_11_12_platform_git.md#wf-08)

---

## Workflow 9: WF-09 — Three-Route Public Project Site & Four-Layer Documentation (`v4.3.0 / v4.9.3 / v5.3.1 / v5.4.4 / v5.4.5 / v5.4.6 / v5.5.1 / v5.5.2 / v5.5.3 / v5.6.1 / v5.6.x`)

### User Goal
Explore the public project site (`./` Overview, `./demo/` Live Studio Demo, `./docs/` Four-Layer Guide) comfortably across `390px`, `860px`, `900px`, and `1440px` viewports in all 4 themes.

### Why It Matters
Newcomers get a clear, searchable, zero-leak front door separated cleanly from private workstation telemetry and internal operational baselines.

### End-to-End Summary
1. **Three Routes, Plot Types Guide, Unified `46px` OAW Top Bar & Depersonalized Real-Data Demo**:
   - `./` pairs an editorial hero, the **Plot Types Guide** (`#plot-guide` aligned with `STUDIO_TOUR.md#guide-to-overwatch-plot-types`), a `3x2` Demo Preview grid (`web/demo_thumb_*.png` + `docs/assets/`), and `<oaw-pulse-feed>` `#community-pulse` grid (`docs/ROADMAP.md` channel sync); `./demo/` runs the full 6-tab cockpit showcase with the **three-group User Profile overlay**, **Workload Over Time**, **Efficiency Map** (including **5.6.x True Token Efficiency** on the `Cache Efficiency` preset: `Cache Hit Rate (0%–100%)` vs. **Log-Scaled Tokens per Run** `1k`/`3k`/`10k`/`30k`/`100k`/`300k`/`1M` via `v9_speed_log.js`, 2–3 dashed **equal-burn contour guides** `Tokens × (1 − 0.9 × CacheRate)`, and `Span → 7d → 5h` **True Lean Win** shifts vs. prefix bloat), unified **`Daily Cost`**, and **circular plot info popovers (7 cards)** backed by the **depersonalized real-data demo** export (`export_depersonalized_showcase.py` + `showcase_privacy_ext.py` with realistic general software engineering aliases, live `speed_first_pass` [`tokens_per_run`, `median_tokens`, `p25_tokens`, `p75_tokens`, scatter `tk`, horizon tokens] / `difficulty_workload` / `daily_cost_by_pool` / `workspace_series`, and fail-closed leak guard); all routes share the `46px` OAW Projects top bar and `Ctrl+K` universal search (`search-index.json`).
2. **Four-Layer 10-Chapter `./docs/` Reader (`960px` / `860px` · `v5.4.6` / `v5.5.2` / `v5.6.1` / `v5.6.x`)**:
   - `site_docs_builder.py` compiles `v5.6.x` chapters `01`–`10` (`Why & First Run`, `Workflows`, `Architecture`, `Reference`, plus `10 · Roadmap (5.5 & 6.x)`, documenting all `12` synced roles, **Five Top-Down Reply Shapes**, **Headless Launch Card Suppression**, **Plot Types Guide**, **three-group User Profile overlay**, **Workload Over Time**, **Efficiency Map** with **5.6.x True Token Efficiency** `Cache Efficiency` log-scaled tokens + equal-burn contour guides + **True Lean Win**, and unified **`Daily Cost`**) while excluding internal baselines (`docs/WORKFLOWS.md`, `docs/workflows/*.md`, `docs/DISCOVERABILITY.md`).
   - Desktop (`>= 960px`) shows the **Active-Chapter Accordion TOC**, `< 960px` (`860px` foldable / `390px` phone) collapses into `#docsMobileSubbar` + `Chapters` `<dialog>`, **Single-Chapter Reader Mode** supports `#hash` / legacy-alias deep-linking + `28`-tool filter chips, and **Wave 3 `390x844` Public Docs Wide-Table Scroll Containment** wraps wide tables cleanly.
3. **Detailed Runbook**: [WF-09 Detailed Runbook](workflows/wf_03_06_09_studio_and_site.md#wf-09)

---

## Workflow 10: WF-10 — 30-Day Cross-Project Workspace Notes & Home Lane Kickoff Guard (`v5.2.0 / v5.2.1 / v5.3.0 / v5.4.0`)

### User Goal
Exchange lightweight status notes, breaking-change alerts, and non-executing handoffs across sibling projects inside **`Relays`** (`#v9RelaysView`) without cross-lane execution collisions or wire bloat.

### Why It Matters
Isolates per-project receipts, validates live AST symbol freshness (`[STALE SYMBOL]`), and prevents foreign-lane headless runs.

### End-to-End Summary
1. **Two-Step `< 20 KB` Scan, Selective Praxis & Upward `@gemini`**:
   - Requires a home-project `nxl_` lease; Step 1 fetches `1–6 KB` unread **Notes Header Index** (`@all`, `@<group_tag>`, `@<slug>`, `@gemini`) and Step 2 reads/updates independent **Per-Project Receipts** (`unseen`, `read`, `skipped`, `accepted`, `replied`), while Praxis shows up to `5` directed hints + `praxis_review_bundle` (`< 18 KB`).
2. **Home Lane Kickoff Guard & Project Groups**:
   - Blocks cross-lane `resume_headless=True` (`CROSS_LANE_EXECUTION_BLOCKED`) and foreign-workspace claims (`WORKSPACE_MISMATCH`), storing user groups strictly outside git in `AGY_DATA_DIR/project_groups.json` (`0600`).
3. **Inline Accordion -> Slide-Out Drawer & Density (`v5.3.0` / `v5.4.0`)**:
   - Evolved from **Release `v5.3` Wave 3 — Inline `Relays` Card Accordion** (`28px` quiet pills, inline `What & Why`) into flush `~46px` rows opening right-edge `#v9RelayDrawer` under single top-bar project scoping, `860px` single-row filter alignment, and **`Balanced` (`d2`) vs. `Compact` (`d3`)** density reconnection.
4. **Detailed Runbook**: [WF-10 Detailed Runbook](workflows/wf_01_05_sessions_handoffs.md#wf-10)

---

## Workflow 11: WF-11 — Gemini API Budget Governor, Background API Run, API Code Review, Error Telemetry & Run Advisor (`v4.9.2 / v5.2.1 / v5.4.0`)

### User Goal
Offload bounded docs/verify/fix runs and single-shot reviews onto the two-window **Gemini API Budget** (`0%` IDE burn), diagnose genuine vs. canceled errors, and govern clean `<= 250`-step Waves.

### Why It Matters
Preserves scarce Google/Partner IDE pool headroom while keeping API spend capped (`$5` `5h` / `$20` `7d`) and error rates accurate.

### End-to-End Summary
1. **Budget Governor, HTTP 429 Latch & Background API Run**:
   - `gemini_api_budget.json` (`5h`/`7d` windows, `$0.25` hold, `$1` headroom gate) auto-latches `SPEND_CAP_REACHED` until 1st-of-month `00:00 America/Los_Angeles` reset (`API Cap` in `#v9PoolJumpBtn`), while `:8098` `/agentapi` executes `background_api_run` on `Hydrogen 4`/`Carbon 4` at `0%` IDE cost and `praxis_cloud_review` runs Tier-0 closeout reviews.
2. **Error Telemetry, Rework Counters & Launch Advisor**:
   - `error_telemetry.py` (`CACHE_VERSION = 2`) isolates genuine 5-category errors and Four-Hop stream drops from non-error **Canceled or Interrupted** stops and localhost startup probes; `telemetry_scanner.py` (`CACHE_VERSION = 12`) tracks 6 rework counters; `run_advisor.py` emits the 4-line **Data-Only Launch Card** + `praxis_guards.py` Wave receipts.
3. **Detailed Runbook**: [WF-11 Detailed Runbook](workflows/wf_07_08_11_12_platform_git.md#wf-11)

---

## Workflow 12: WF-12 — Top-Level Git Cockpit Tab, Three-Tier Session Attribution & Live Branch Diagnostics (`v5.4.0`)

### User Goal
Inspect multi-branch repository topology, linked worktrees, live uncommitted tips, session-to-commit attribution, and secret-scrubbed code diffs inside Overwatch's top-level **`Git`** tab.

### Why It Matters
Shows which `Session ID`, handoff ticket, quota pool, and `700`-step `Context` budget produced every branch tip or commit across solo Waves and collaborators without shell access.

### End-to-End Summary
1. **Boot Badge Parity, Dense Home List & Right Timeline Rail**:
   - Shares `compute_registered_git_rollup` (`active_repo_count`) across `/web/api/boot`, `Analytics`, and `Git`; lists single-row repositories active/uncommitted first (`<N> uncommitted`, `No commits yet`); and docks the `72px`/`76px` vertical Timeline rail + scrimless `440px`/`480px` slide-out drawer (`390px` sheet) cleanly on full-width scoped stages.
2. **Three-Tier Attribution, KPI Band & Unified Diff Reader**:
   - Joins commits via Tier 1 (`RETIRED.json` + handoffs), Tier 2 (`Agy-Session`/`Agy-Handoff` trailers), and Tier 3 (Git authors) above an always-open 4-col `#v9GitKpiGrid` (`2x2` `<= 920px`), side-by-side Changed Files (`[Sensitive Redacted]` blocking `.env`/`.pem`/`.key`), and 4-theme `<= 800`-line / `<= 64 KB` unified diff reader synced to **`Balanced` (`d2`) vs. `Compact` (`d3`)** density, **Corners Dial**, and 4 palettes.
3. **Detailed Runbook**: [WF-12 Detailed Runbook](workflows/wf_07_08_11_12_platform_git.md#wf-12)
