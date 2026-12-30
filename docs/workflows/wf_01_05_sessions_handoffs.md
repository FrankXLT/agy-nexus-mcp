# AGY-Nexus MCP — Detailed Runbook: Sessions, Handoffs, Docs & Relays (`WF-01`, `WF-02`, `WF-04`, `WF-05`, `WF-10`)

Companion runbook to [WORKFLOWS.md](../WORKFLOWS.md) covering session check-ins (`WF-01`), handoffs (`WF-02`), unified docs & captures (`WF-04`), release closeout (`WF-05`), and cross-project relays (`WF-10`).

---

<a id="wf-01"></a>
## WF-01 — Voice & Mobile Session Check-Ins & Read-In (`v5.1.0 / v5.2.1 / v5.3.1 / v5.4.1 / v5.4.6 / v5.6.1 / v5.6.2`)

### Lease-Only MCP Gate & Three-Stage Cold-Start Onboarding
- **Fail-Closed Per-Chat Isolation (`lease_policy.py`, `session_leases.py`, `lease_requests.py`)**:
  - Legacy global Deadbolt passphrases (`PASS_HASH`, `is_unlocked`, `try_inline_unlock`) are retired from MCP tools.
  - Every private Nexus call returns `LEASE_REQUIRED` until given a per-chat `nxl_` `lease_token` stored atomically as `0600` SHA-256 `token_digest` in `session_leases.json` and scrubbed via `scrub_nxl_tokens`.
- **Configurable Pending Approval Window & Dialog (`v5.1.0 / v5.4.0 Pass 7 / v5.4.1 / v5.6.1 / v5.6.2`)**:
  - Remote `unlock_sessions` calls wait up to `25s` per poll under a `30-minute` (`1800s`) default **Pending Lease Approval Window** (`15m | 30m | 1h` in the **three-group User Profile overlay** via `Settings -> Security and Timeouts`, while `Account and Access` houses active leases, passkeys, Match Code approval, and `Lock All Leases`).
  - Frame-1 `apply_html_boot_gate` hydrates `#v9LeaseApprovalDialog` (`2h · 4h · 8h · No Expiry` duration pills + `1h · 2h · 4h` idle pills with `Idle <= Duration` snapping, `Also keep Standing Read-Only active after timer expires` checkbox, `29m 45s` / `45s` countdowns).
  - **No-Expiry Read-Only Duration Pill**: In both standalone `/web/approve` (`approve.html`) and `#v9LeaseApprovalDialog`, clicking `No Expiry` selects `Standing Read-Only` (or `Standing Read-Only Discovery` for cross-project `discover` requests) and disables the `Idle Timer` pills, while `read_write` and `read_handoff` scopes disable `No Expiry`.
  - `web_push.py` sends RFC 8030 `Urgency: high` + `Topic` (`<= 32` chars) Web Push 1-tap actions (`sw.js`) with `< 15 KB` `/web/approve` (`approve.html`) fallback.
  - **Approved/Denied/Expired Lease Notification Self-Dismiss (`relay_bus.py`, `lease_requests.py`, `notifications_web_api.py`, `web/sw.js`, `web/approve.html`, `v9_notifications.js`)**: Resolving (`approve`/`deny`) or expiring a remote lease request (via Studio modal, standalone `/web/approve`, or Web Push action) immediately marks the persisted `relay_bus` notice dismissed (`dismiss_notice_by_dedupe_key` / `_dismiss_lease_notice`), and `_active_notices_and_leases` runs `sweep_resolved_lease_notices` on SSE `snapshot` and notifications config fetches (`/web/api/notifications`) to clear stale resolved/expired `lease_approval` notices. Canonical `nexus-<request_id>` notification tags are shared across `relay_bus`, `web_push`, and `web/sw.js`; resolving posts `nexus:close_notification` / `nexus:lease_resolved` messages so `web/sw.js` (`closeLeaseNotifications`) closes pinned OS notification banners matching that `tag` or `request_id`. In `web/sw.js`, `notificationclick` treats `404`/`409` responses as resolved, closes matching banners, and broadcasts `nexus:lease_resolved` (`status: "RESOLVED"`), while standalone `/web/approve` stays `< 15,360` B, enforces strict `?lease_request=` matching without falling back to unrelated pending requests, and displays `"Expired"` / disables `Approve` on expired requests even when `Standing Read-Only` is selected. On `401` during initial request load or approve/deny submit, `/web/approve` returns to the Passkey sign-in gate (`"Session expired."`), refreshes `/web/api/auth/status`, and reloads pending requests after sign-in, while offering an explicit **Review Active** (`#altB`) fallback when `?lease_request=<id>` points to a superseded request. In `v5.6.2`, `0600` `web_sessions.json` persists across restarts, and on `401`/`403` during push or Bell dropdown approval, `web/sw.js` keeps a clickable `"Sign in required to approve lease [CODE]"` notice (`auth_required: true`) while Studio stashes `agy_pending_approve_req` in `sessionStorage`, locks to `#v9AuthOverlay` with a bordered `#v9AuthStatus[data-persistent="1"]` alert pill, and auto-opens that approval modal after Passkey/recovery sign-in.
- **Three-Stage Cold-Start Lease, Standing Session Monitor & Greenfield / Zero-Session Mount (`v5.3.1 / v5.4.1`)**:
  - **Stage 1 (`Read-Only Discovery`)**: Unleased `unlock_sessions(request_lease_session="discover")` emits a `4-character` Match Code with zero existence oracle on `PENDING_TIMEOUT` and an `@Agy Nexus Mcp` `<FollowUp />` chip.
  - **Standing Cross-Project Session Monitor (`Standing Read-Only Discovery`)**: Approving a `discover` request with `No Expiry` (`Standing Read-Only Discovery`) issues an unmounted, non-expiring **Standing Session Monitor Lease** (`discovery: true`, `standing: true`, `mounted: false`, `expires_at: null`, `revisit_expires_at: null`).
    - Authorized for read-only cross-project completion checks across `unlock_sessions` search, `get_session_tree`, `list_saved_sessions` (metadata only, without raw brain markdown contents), read-only `manage_background_run` status/stats, and `list_relay_headers` (`allow_monitor_caller=True`) without auto-mutating into a single-project lease.
    - Fails closed (`LEASE_NOT_MOUNTED` / `LEASE_SCOPE_MISMATCH`) on workspace file reads, git diffs, full session/transcript loads, relay writes/receipt mutations, and handoffs, all of which require a project-pinned mounted lease.
  - **Stage 2 (`Metadata Browse & 1:1 Mount`)**: Timed discovery leases browse `get_session_tree` (`match_project_aliases`) while blocking workspace reads (`LEASE_NOT_MOUNTED`) until mounted 1:1 via `load_session_into_gemini` or `unlock_sessions` (`bind_discovery_lease`), locking out cross-project hops (`LEASE_SCOPE_MISMATCH`).
  - **Stage 3 (`write_upgrade` & Standing-Fallback Write-Upgrade Claim)**: Active `read_only` leases calling `unlock_sessions(..., scope="read_write"|"read_handoff")` trigger a project-pinned `write_upgrade` Match Code while preserving `Standing Read-Only` fallback on timed expiry vs. `LEASE_REVOKED` on `lock_bridge` / `Lock All Leases`. In `lease_discovery._validate_lease_matches_lreq`, an expired timed token backed by a project-wide `standing` read-only lease can claim a `write_upgrade` for a newer session in the same project when `upgrade_from_lease_id` equals the fallback lease ID (`fb_lid == up_lid`), while rejecting cross-session peer hijacks (`up_lid != fb_lid`).
  - **v5.4.1 Greenfield Cold-Start Lease**: `unlock_sessions(..., create_new_project=True)` or `new_project:<slug>` issues `PENDING_APPROVAL` (`build_new_project_pending_payload`) to create and mount a new project on disk safely.
  - **v5.4.1 Zero-Session Project Mount**: Mounted project leases with zero active IDE sessions (`allow_zero_session_project=True` in `lease_policy.py` and `tools_workspace.py`) allow inspecting repo files, git diffs, and `docs/WORKFLOWS.md` while failing closed on session-bound `transcript:` and `brain:` URIs.

### Delta Read-In, Wire Caps & Visual Verification Links
- **Delta Read-In & `git_tree_hash` Fast Path (`delta_slices.py`)**:
  - `load_session_into_gemini(last_seen_step=...)` returns delta turns (`delta_mode: true`) + 64-line UTF-8 `sanitize_terminal_output`.
  - `inspect_git_diff(git_tree_hash=...)` returns a `< 1 KB` unchanged slice (`unchanged: true`, saving ~14,500 tokens).
  - `symbol:<path>#<sym>` AST slices fetch `< 2 KB` targets in `O(1)` bytes.
- **Strict `< 20 KB` Wire Budget & Active-First Ordering**:
  - Responses stay `<= 18.5 KB` inner / `<= 19.8 KB` outer (`get_session_tree` and `polyglot_map` capped at `17.5 KB`; `tools/list <= 8.6 KB`; latest `4` closed tickets per project + `(+N older completed)`).
  - Projects and sessions sort most-recently-active first (`last_updated_ts`), excluding retired sessions (`RETIRED.json`) from `other_running_sessions`.
- **Cloud Fast-Path, Signed Links & Opt-In VM Audit**:
  - `inspect_visual_artifacts` skips pixel encoding in cloud mode (`read_image_dimensions_fast`, `< 4 KB` JSON, `returned_images=0`), attaches `visual_artifacts[].pins`, **7-day** `%3A`-encoded `/web/media/` links (`604,800s`), `gallery_url` (`/web/gallery/<exp>/<sig>/<conv_id>`), and deduplicated `verified_urls`.
  - Assistants format plain descriptive labels (`[Open Session Gallery](...)`, `[Open in Antigravity Web](...)`) and offer **Opt-In Gemini VM Visual Audit** (`curl` `Google-Agent` + `view_file`) via `<ElicitationsGroup>` noting extra tokens.
- **Public Model Status & Two-Step Notes Scan**:
  - `list_models_and_agents(style="ascii")` runs lease-free (`76`-col table, Dec 1 `$2/$10` -> `$4/$20` Carbon epoch, `13/13` `agents/*.md`, `usage_calibrator.py`).
  - `/web/api/boot` delivers `< 8 KB` / `< 250 ms` summaries; Workspace Notes run a 2-step `< 20 KB` scan without mutating foreign project receipts.

### Five Top-Down Mobile Reply Shapes & Plain-Prose Identifier Translation (`v5.4.6`)
- **Five Top-Down Mobile Reply Shapes (`reply_guidance.py`, `config.py`, `v5.4.6`)**:
  - Supersedes legacy Two-Speed `Roadmap` / `Key Details and Notes` / `Receipt` boilerplate: all 15 Nexus tools inject `REPLY_PROMPT_GUIDANCE` (`REPLY_MODE_ORDER` / `REPLY_MODE_SHAPES`) across `brainstorming` (`Brainstorming and Strategy`), `handoff_launch` (`Handoff Launch or Approval`), `status_checkin` (`Status Check-In and Code Exploration`), `completed_closeout` (`Completed Closeout and Clean Audits`), and `blocked_decision` (`Blocked or Decision Needed`), with `troubleshooting` routing clean audits to `completed_closeout` and active faults to `blocked_decision`.
  - Each shape opens with a plain 1–2 sentence headline or verdict upfront (no filler openers), places tappable links or exact blockers immediately under line 1, uses 2–4 non-repetitive **bold 2–4 word lead** bullets, and ends with an optional 1-line `Note`, a single `Next` line, and an `@Agy Nexus Mcp` `<FollowUp>` / `<ElicitationsGroup>` chip.
- **`load_session_into_gemini` Guidance Routing (`tools_session.py`, `v5.4.6`)**:
  - Dynamically selects `status_checkin` when running, `blocked_decision` when awaiting approval (`pending_approval`) or killed without retirement, and `completed_closeout` when retired or completed.
- **Mobile Anti-Fatigue, Wall-Clock Check-Ins & Plain-Prose Identifier Translation (`v5.4.1 / v5.4.6`)**:
  - `PLAIN_PROSE_TRANSLATION_RULE` and `ERROR_REPLY_GUIDANCE` translate internal function names, parameter flags, error status codes, and filesystem paths into everyday prose (no grey inline code pills; backticks strictly for runnable copy-paste commands).
  - Prose uses human project names and `#ticket` IDs (36-char UUIDs strictly inside hidden `query` attributes; never raw Wave Session IDs in prose), local wall-clock check-in targets when running (omitting wait timers when idle or awaiting approval), and stacked bullets instead of clipped 3+ column tables.

---

<a id="wf-02"></a>
## WF-02 — Clear Stage-Specific Handoffs (`v5.1.0 / v5.2.1 / v5.3.1 / v5.4.1 / v5.4.6 / v5.6.2`)

### Four Handoff Modes & 4-Gate Pre-Flight Check
- **Modes (`feature_update`, `new_project`, `bug_or_visual_fix`, `release_closeout`)**:
  - `feature_update` binds `workflow_ids` + `workflow_delta`; `new_project` enforces Day-1 `docs/WORKFLOWS.md` creation across `390px`/`900px`/`1440px` + empty/error states.
  - `bug_or_visual_fix` defaults `workflow_delta` to `update_existing`; only zero-edit `release_closeout` skips the structured body gate (historical **42.6% rework rate** on code-only dumps).
- **Lease Gate, Write-Upgrade Claim Priority & Greenfield / Zero-Session Support (`v5.3.1 / v5.4.1`)**:
  - `send_handoff_and_resume` requires a mounted `read_handoff` `nxl_` lease matching `caller_project`, never auto-mints `nxl_` leases (`lease_hours` validated within `(0, 1, 2, 4, 8, 12)`), and scrubs `nxl_` tokens via `scrub_nxl_text`.
  - `unlock_sessions` prioritizes claiming approved `lreq_*` upgrades (**Write-Upgrade Claim Priority**) even alongside standing/expired tokens, and supports **Greenfield Cold-Start Lease** (`create_new_project=True`) and **Zero-Session Project Mount**.
- **Pre-Flight Gates 1–4**:
  - Gate 1 returns `NEEDS_WORKFLOW_SPEC` unless `Who & Goal`, `Common Terms`, and `>= 2` `WF-XX` flows exist.
  - Gate 2 returns `WORKFLOW_BOOTSTRAP_REQUIRED` on missing `docs/WORKFLOWS.md` unless `workflow_delta="bootstrap"`.
  - Gates 3–4 reject code dumps (`HANDOFF_REJECTED_PLAIN_LANGUAGE`) and prepend matched `Common Terms` + `WF-XX` sections into `scratch/gemini_research_handoff.md` (never bypassed by `allow_chained_publish=True` on feature/fix runs).

### Ticket Staging, Compact Inbox, Guards & Execution Lifecycles
- **Compact `< 4 KB` Inbox, `< 19.5 KB` Handoff Wire Guard & Lifecycle States (`v5.6.2`)**:
  - `extract_markdown_heading` skips generic headers and synthesizes `<= 72`-char titles; `praxis_handoff_inbox` caps startup headers (`id`, `wave_label` clipped `<= 120` chars, `status`, `title`, `workflow_ids`) under `< 4 KB` (down from `61 KB`); full briefs load on `praxis_claim_handoff`.
  - `handoff_wire_budget.py` enforces compact JSON plus 5-stage echoed-summary compaction so every `send_handoff_and_resume` MCP return payload stays strictly `< 19,500` UTF-8 bytes (`< 19.5 KB`) while preserving 100% of persisted handoff markdown on disk.
  - `Handoffs` (`v5.4.0 Wave 3/3D/3E`) renders a flush 2-line `~48px` inbox with plain muted counts opening `#v9HandoffDrawer` (`GET /web/api/handoffs/detail`, `box-decoration-break: clone` code chips).
- **Home Lane, Workspace Claim & Seam Guards**:
  - `lane_guard.py` blocks cross-lane `resume_headless=True` (`CROSS_LANE_EXECUTION_BLOCKED`) while permitting staged `resume_headless=False` (`allow_chained_publish=False`).
  - `praxis_claim_handoff` enforces `WORKSPACE_MISMATCH` (**Workspace Claim Guard**), `SESSION_SEAM_WARNING`, and `STALE_WORKTREE_WARNING`.
  - Closeout stamps **Handoff Git Bounds** (`head_sha_before`..`head_sha_after`, excluding `dist/` and showcase bundles) + 3-line `gotchas` + `Wave Complete` receipt.
- **Headless Launch Card Suppression & Two-Tier Routing (`handoff.py`, `handoff_templates.py`, `v5.6.2`)**:
  - **Tier 1 (`Surgical Fast-Path` & `Fast-Closeout Preservation`)**: Compact `< 6,500`-char non-security fixes, `<= 2,200`-char (`< 3` deliverables) chained runs, and `release_closeout` (even when prose mentions auth/deadbolt terms) stay in `fast` mode: `< 250`-step Main Chat (`Carbon 4`) uses `polyglot_outline(..., symbol=...)`, **Hydrogen-First Surgeon Routing** (`hydrogen-surgeon` `$1.50/$7.50` default; `flash-surgeon` for docs/mechanical; `neon-surgeon` strictly for SVG/ECharts/complex grids; `rly-0092` `12/12` agent sync routing `repo-scout` -> `Gemini 4 Hydrogen` Medium `3–6` files `<= 55` steps), `< 18 KB` `praxis_review_bundle`, and `bounded_check.py` (`<= 1500B`).
  - **Tier 2 (`plan` Coercion & Partner Mode)**: `new_project`, `>= 3`-deliverable or `>= 6,500`-char specs, and security/auth modules coerce to `plan` (`coerced_from_fast=True`) with `12`-agent Thin-Coordinator delegation (`lead-architect` `6+`/`4+` `<= 90` steps), `praxis_cloud_review` Tier-0 / `<= 60`-step sentinel fallback, and single closeout `flash-auditor` sweep (`scripts/visual_matrix.py`). `SHIFT_PARTNER` (`google.weekly < 35%` or runway `< 0.70`, `partner.weekly >= 50%`) switches to Partner-conserving roles.
- **v5.4.1 / v5.4.6 Headless 9-Second Polling, 450–500-Step Rotation & Headless Launch Card Suppression**:
  - **Foreground 9-Second Polling**: Headless runs lacking a live GUI tab execute short verification commands synchronously with a `9-second` (`WaitMsBeforeAsync=9000`) foreground wait so agents avoid intermediate idle planner turns prematurely.
  - **450-to-500-Step Session Rotation**: Clean sessions rotate proactively at `450–500` cumulative steps (alongside `220`/`300` Wave-start checks) via `create_new_session=True` + `retire_session=True` ahead of the `700`-step ceiling.
  - **Headless Launch Card Suppression & Top-Down Launch Replies (`handoff.py`, `v5.4.6`)**: Handoff Launch replies follow the `handoff_launch` top-down shape (1-sentence confirmation + 3–4 deliverable bullets + optional `Note` + `Next` line + `@Agy Nexus Mcp` chip, `#ticket` references, and zero raw Wave Session IDs in visible prose). Headless auto-runs where `resumed=true` (as well as `ALREADY_RUNNING` and background API runs) suppress the manual card via `include_card=False` and `launch_card_required=false`; the verbatim 4-line `Launch Card` (`U+2003` em-spaces) is emitted strictly when manually staged (`resume_headless=False`, `STAGED_ONLY`) or on a failed headless launch (`resumed=false`, `launch_card_required=true`).

---

<a id="wf-04"></a>
## WF-04 — Unified Scope Docs & Captures, Handoffs & Project Scratchpad (`v5.2.0 / v5.2.1 / v5.4.0`)

### Single `#v9DocsSubbar`, Synchronous Scope Guard & Isolated Capture Grids
- **Synchronous Frame-One Scope Guard (`v5.4.0 Pass 2B / 3B`)**:
  - `web/v9/index.html` and `resetSensitiveState()` default `#v9DocsSubbar` and `#v9WsWorkbench` to `.hidden` before awaiting `/web/api/workspace/tree?include_captures=0`.
  - On `All Projects`, `#v9DocsHomeRollup` displays per-project summaries (`Inspect Latest`) without flashing empty scoped panes; selecting a project opens `#v9DocsSessionCtrl`, `#v9DocsSubbar` (`Tasks · Plan · Handoff · Workflows · Captures` + `Split with Captures`), and immediately auto-hydrates `Tasks` (with backtick-safe `clean_truncated_backticks` previews and `480px` clamp isolated to `dialog#v9ProjectsDialog`).
- **Session Captures vs. Shared Repo Assets (`v9_gallery.js`)**:
  - Session Captures show only `brain/<conv_id>/` (depth 3) + session-window repo images (`aspect-ratio: 16/10` uncropped `object-fit: contain`), while committed static assets stay collapsed inside `Shared Repo Assets (M)` (`#v9RepoAssetsDrawer`).
  - `#v9GalAllBtn` (`All` / `Clear`) targets strictly `sessionCaps` (never selecting `Shared Repo Assets`), and `walkthrough.md` local image paths rewrite to 7-day `/web/media/` links.

### Tap-to-Pin Lightbox, Uploads & `3072×3072` Batch Exports
- **Optional-Text Tap-to-Pin (`v9_lightbox_pins.js`, `image_pins.py`)**:
  - Users tap screenshots to drop/drag/remove numbered pins (`#1`..`#50` at `x_pct, y_pct`) without forced modals, optionally adding `note` (`<= 500` chars) or `companion_note` (`<= 4,000` chars) saved in `0600` `scratch/image_pins.json` / `image_pins_notes.md`.
  - On `<= 639px` phones (`Pass 6`), `#v9LightboxDialog` uses a two-band header preventing long-filename collisions.
- **Batch Uploads & Exports**:
  - `POST /web/api/workspaces/upload` targets either `Active Session` (`brain/<conv_id>/scratch/`, `brain%3A...`) or `Project Scratchpad` (dot-prefixed `.projects/<slug>/scratch/`, `project%3A...`).
  - `40×40px` (`44×44px` touch) numbered selection badges (`260ms` press-and-glide / `Shift+Click`) feed `2`/`4`/`8` lossless `3072×3072` sheets exported via `Share Sheets (K)`, `⬇ Sheets (K)`, `⬇ PNGs (N)`, or `⬇ ZIP (N)`.
- **Signed Session Gallery, Visual Audit & Density (`v5.4.0 Pass 3`)**:
  - `/web/gallery/<exp>/<sig>/<conv_id>` renders verified links + responsive contact sheets without deadbolt unlock (`403` on invalid signatures; NPM proxy `(\?.*)?` allowlists documented in `DEPLOYMENT.md`).
  - `praxis_visual_audit` audits 1–6 PNGs on `Hydrogen 4` (`< 4 KB`); `Balanced` (`d2`) vs. `Compact` (`d3`) spacing reconnects across `#v9HandoffsView`, `#v9DocsHomeRollup`, and `#v9DocsSubbar`.

---

<a id="wf-05"></a>
## WF-05 — In-Place Release Closeout, Worktree Cleanup & Ticket Retirement (`v5.4.1`)

### Verification, Modular Workflow Index & Headless Polling
- **Protected-`main` PR CI Gate**:
  - Work stages on `develop` and merges via PR to `main`, running `.github/workflows/ci.yml` (`verify`: `pytest`, `--self-test` runners, `sync_agents.py --check`, `build_github_showcase.py` `0`-leak gate, Docker `--stdio` smoke, `<= 500L` modules / `650L` ceiling / `<= 100L` functions, `< 8.6 KB` `tools/list` schema gate).
- **Modular Workflow Index Verification (`v5.4.1`, `workflow_gate.py`)**:
  - `praxis_update_handoff(status="COMPLETED")` fingerprints and inspects git status across both `docs/WORKFLOWS.md` and `docs/workflows/*.md` (`WORKFLOW_DOC_NOT_UPDATED` if unmodified on required deltas), then stamps **Handoff Git Bounds** + optional 3-line `gotchas`.
- **Foreground 9-Second Polling & 450–500-Step Rotation (`v5.4.1`)**:
  - Headless verification runs without a live GUI tab execute commands with synchronous `9-second` (`WaitMsBeforeAsync=9000`) foreground waiting to prevent premature idle planner stops.
  - Sessions rotate cleanly at `450–500` steps ahead of `700`-step limits.

### Fast-Closeout Preservation, Deferred Retirement & Continuity
- **Fast-Closeout Preservation & Full HTTPS Links**:
  - Zero-edit `release_closeout` stays on `fast` mode (`is_surgical_fast_path`), running one closeout sweep (`flash-auditor`) + `argon-sentinel`/`carbon-sentinel` checks, recording **Full HTTPS Closeout Links** (`verified_urls`), and writing **Plain-Prose Identifier Translation** summaries.
- **Deferred Retirement & Baton Extraction**:
  - Combined `handoff_mode="release_closeout"`, `resume_headless=True`, and `retire_session=True` sets `retire_after_closeout=True` so `RETIRED.json` is written only after `git commit` and `git push` succeed (`record_session_retirement`).
  - `git worktree prune`, `reconcile_completed_tickets`, and `extract_prior_session_baton` preserve cross-session continuity.

---

<a id="wf-10"></a>
## WF-10 — 30-Day Cross-Project Workspace Notes & Home Lane Kickoff Guard (`v5.2.0 / v5.2.1 / v5.3.0 / v5.4.0`)

### Two-Step `< 20 KB` Workspace Notes Scan & Selective Praxis Bridge
- **Per-Chat Scoping & Three-Part Schema**:
  - All 4 Workspace Notes tools require a home-project `nxl_` lease (`read_only` or `read_handoff`, `LEASE_SCOPE_MISMATCH` on foreign `caller_project`, `scrub_nxl_tokens` on output).
  - Step 1 fetches a `1–6 KB` unread **Notes Header Index** (`scope="all"|"group"|<group-tag>|"directed"|"gemini"|<project>`); Step 2 reads/updates independent **Per-Project Receipts** (`unseen`, `read`, `skipped`, `accepted`, `replied`).
  - `post_relay_message` defaults `to="@all"`, enforces `[KIND][area] summary` (`<= 70` chars), human `what_and_why` (no paths/code fences), `technical_nugget` (`<= 25` lines / `<= 1536` B), `references[]` (`symbol:<path>#<sym>` with `body_ast_hash`), `supersedes_id`, `> 72h` `Stale` badges, and `retract_id`.
- **Selective Praxis Notes, Review Bundle & `@gemini` Upward Channel**:
  - `praxis_handoff_inbox` and `praxis_claim_handoff` emit up to `5` directed hints, `~320`-step `seam_checkpoint_hint`, and quota-gated `antigravity_pool_hint` without sweeping the 30-day feed; `praxis_review_bundle` emits `< 18 KB` `review_diff.patch` + Polyglot spans.
  - Upward `@gemini` handles external research, cross-repo answers, and quota/seam stops; `usage_calibrator.py` emits deduplicated `SHIFT_PARTNER` and post-sunset `MODEL_SUNSET` `FYI` notices.

### Home Lane Guard, User Project Groups & Symmetric `Relays` UI
- **Home Lane Kickoff Guard & Zero-UUID `project_groups.json`**:
  - `lane_guard.py` blocks cross-lane `resume_headless=True` (`CROSS_LANE_EXECUTION_BLOCKED`) and permits staged `resume_headless=False`; `praxis_claim_handoff` enforces `WORKSPACE_MISMATCH`; user-defined groups live in `0600` `AGY_DATA_DIR/project_groups.json` (one-time local migration, excluding `/archive/`).
- **Evolution to Flush `Relays` Inbox + `#v9RelayDrawer` (`v5.2.0` -> `v5.4.0 Pass 3`)**:
  - Evolved from `v5.3` **Wave 3 — Inline `Relays` Card Accordion** (`28px` quiet outline `Mark Read` / `Skip` / `Copy Note` / `Copy Technical Note` pills with `44px` coarse halos) and `v5.4.0` Wave 3 compact `44–48px` rows into single top-bar project scoping (`#v9WsNotesProjSelect` removed).
  - Dense `~46px` rows open right-edge `#v9RelayDrawer` (`480–520px` dock / `390px` sheet, `[STALE SYMBOL]` AST check, collapsed `Project Receipts`) alongside an `860px` single-row filter bar, clean list without `buildStatusStrip`, and **`Balanced` (`d2`) vs. `Compact` (`d3`)** density reconnection (`frame_v=1` notifications + `0`-leak `?demo=1` fixtures).
