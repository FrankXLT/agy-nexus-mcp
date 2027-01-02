# Use Cases & Core Concepts

**AGY-Nexus MCP** (`v5.6.7`) is a remote observation gallery and quota-aware coordinator for **Antigravity IDE**. It lets you check live coding progress from **Google Gemini** on your phone or browser, balance weekly reasoning headroom across pools, offload bounded work and independent reviews onto metered API budget, and dispatch scoped waves without exposing a host shell to the internet.

---

## Mobile Build Check-Ins

Stepping away during a multi-minute build or refactor usually forces an uncomfortable compromise: leave the session unmonitored or expose SSH and open terminal ports over the network.

With **AGY-Nexus MCP**, remote check-ins stay strictly read-and-dispatch:

1. **Inspect live status via Delta Read-In Slices**
   - Query the **Nexus Server** (`15` bounded remote tools) to inspect the active session tree (`get_session_tree`), see which workspaces are actively running versus pinned or idle, and fetch **Delta Read-In Slices** keyed by `last_seen_step` and `git_tree_hash` with a 64-line Unicode terminal sanitizer (`ask_workspace_readonly`, `inspect_git_diff`), while **Overwatch Studio** delivers sub-second span switching across reporting periods.
   - Open 7-day signed screenshot galleries (`inspect_visual_artifacts`) with **Optional-Text Image Pins** (`#1`, `#2`, `#3` at `(x_pct, y_pct)`) directly from your phone without raw filesystem paths or open port forwarding.

2. **Read the deterministic 4-line Data-Only Launch Card & Plain-Prose Mobile Replies**
   - Every check-in, session tree, and **Use in IDE** recommendation returns a crisp 4-line **Data-Only Launch Card** (zero emojis or tutorial prose) tuned to live pool headroom and local git state:
     - **`Session & Branch`** — Whether to open a new IDE chat or resume an active slot, worktree posture (`Keep Worktree OFF` vs. `New Worktree` on `develop`), and target branch.
     - **`Model & Mode`** — Exact model, mode (`Plan` or `Fast`), and surgeon role (`gemini-surgeon`, `rapid-prototyper`, etc.) so a pre-scoped wave stays inside one clean context window.
     - **`Quota Pools`** — Live Google and Partner weekly `%` remaining, API budget eligibility, and checkout path.
     - **`Prompt`** — Copy-ready prompt (`Run handoff <id>`) alongside short (`<= 36`-char) reply chips for one-tap follow-ups.
   - **Plain-Prose Mobile Translation** keeps mobile replies crisp on `390px` screens: internal identifiers, parameter flags, error codes, and file paths are translated into everyday prose without grey inline backtick pills, reserving inline backticks strictly for copy-paste runnable commands.
   - In **Overwatch Studio**, **Configured IDE MCP Servers** splits enabled servers cleanly into **Global MCPs** vs. **Workspace MCPs** (`Servers · Tools · KB`, dynamically filtered to Global + Workspace-Only when scoped to one workspace) with zero `~tokens`, `% turn overhead`, or schema-token threshold warnings.

3. **Gate every remote chat with a `1:1:1` lease (including Greenfield & Zero-Session Mounts)**
   - Each Gemini conversation requests its own per-chat `nxl_` lease (`unlock_sessions`) scoped strictly to one home project and approved via a 4-character match code in **Overwatch Studio**.
   - Starting a brand-new repository uses **Greenfield Cold-Start Lease & Zero-Session Project Mount**: passing `new_project:<slug>` (or `create_new_project=True`) holds a 4-character match-code approval, runs the host bridge `ensure-project` bootstrap strictly on approval, and mounts a zero-session project lease (`allow_zero_session_project`) for reading repo files, git diffs, and `docs/WORKFLOWS.md` with automatic first-session binding once an IDE chat starts.
   - A standing `read_only` lease (active until revoked) can coexist with a timed `read_write` / `read_handoff` fallback lease so routine mobile check-ins do not hit expiry interruptions while staging a new wave or running mutating tools stays time-bounded.

4. **Receive push alerts from `Relays` & `Handoffs`**
   - Rather than polling in a loop, rely on **`Relays`** `@gemini` notifications and push delivery.
   - The always-visible topbar **Bell** collects wave completions, rollover cues, and `@gemini` updates while browser alerts, encrypted RFC 8291 Web Push notifications, and optional signed webhooks notify your phone the moment a wave finishes.

| Surface | Auth Gate | What You Can Do |
| :--- | :--- | :--- |
| **Google Gemini (`/{PATH_SECRET}/mcp`)** | `PATH_SECRET` + per-chat `nxl_` lease | Inspect delta slices, diffs, galleries, `@gemini` notes, and stage waves. |
| **Overwatch Studio (`/web`)** | WebAuthn Passkeys (`HttpOnly` cookies) | Approve 4-char leases, inspect **`Analytics`**, **`Billing Metrics`**, **`Handoffs`**, **`Relays`**, **`Docs & Captures`**, and **`Git`**, pin captures, and manage push. |
| **Antigravity IDE (`/praxis/`)** | Private LAN/loopback + `PRAXIS_MCP_TOKEN` | Claim compact `<repo-slug>-NN` briefs, run AST outlines, and call API review/audit/plan. |

---

## Pacing 5h and 7d Quota Pools

Interactive coding models operate under two overlapping clocks: a rolling **5-hour (`5h`) burst window** and a **7-day (`7d`) weekly pool** across **Google `20x`** (**Gemini IDE Pool**) and **Partner `1x`** (**Partner IDE Pool**). Burning one pool continuously can trigger `429` cooldowns mid-week while other capacity sits unused.

| Capacity Pool | Included Models & Roles | Reset Clocks & Role |
| :--- | :--- | :--- |
| **Gemini IDE Pool (`20x`)** | `Carbon 4`, `Neon 4`, `Hydrogen 4`, `Gemini Helium` | Primary interactive lane (`90%` target share on `Ultra 20x`, `75%` on `Ultra 5x`) across `5h` and `7d` windows. |
| **Partner IDE Pool (`1x`)** | `Claude Opus`, `Claude Sonnet` | Secondary lane (`10%` target share on `Ultra 20x`) for Strike-2 debugging escalations, cross-family audits, and failover relief. |
| **Gemini API Budget** | `Hydrogen 4`, `Carbon 4`, `praxis_cloud_*` | Metered `$5` `5h` / `$20` `7d` default caps synced directly to **Gemini IDE Pool** reset clocks; `0%` IDE pool burn. |

AGY-Nexus keeps capacity, routing, and USD spend clear before rate limits strike:

- **60-Second Live Quota Polling** — The local Host Companion (`:8098`) probes the Antigravity Language Server every `60s` so **Overwatch Studio** and remote Launch Cards show measured `%` remaining, reset countdowns, linear `% at reset` projections, and recorded `burn_5h` / `burn_7d` window totals (`LIVE`, `100% Standby`, or `DEMO`) bridged with up to 400 days of quota history—with zero `~` future step/token extrapolations.
- **Operational `Analytics` KPIs (`Live Pool Headroom` & `Use in IDE`)** — **`Analytics`** stays `100%` operational (`Steps · Tokens`). At **`Home`**, the KPI strip highlights **`Steps & Tools`**, **`Tokens & Cache`**, **`Live Pool Headroom`**, and **`Use in IDE`** (with its clickable 4-line **Data-Only Launch Card** popover); when scoped to a project, it shifts to **`Project Throughput`**, **`Tokens & Cache`**, **`Session & Context Health`**, and **`Workspace MCPs`** alongside a compact 1-row scoped pacer bar (jumped to directly from Row 1's **`G XX% · P XX%`** pill).
- **Dedicated `Billing Metrics` Tab (`USD`-Only)** — Isolates `100%` of financial reporting into Tab 2 at both **`Home`** and any **`Selected Project`**. At **`Home`**, four financial KPIs (**`API Retail Equivalent`** w/ `Nx Ultra`, **`Your Actual Spend`**, **`Net Savings vs API`**, **`Metered API Burn`**) pair with **`Subscription Break-Even & Tier Comparison`** (`Plan + Credits + API = Grand Total`), **`Gemini API Budget Governor & Price Book`**, clickable **`Client & Project Cost Breakdown`**, and unified **`Daily Cost`** (**`Models | Projects`** switcher comparing **Direct API** vs. **Market Value** across Top-10 active project colors plus a grayscale **`Other Projects`** rollup and a **`Deprecated Models`** toggle). When scoped to a project, four Client Billing KPIs (**`Project API Retail Value`**, **`True Allocated Project Cost`**, **`Prompt Cache Savings`**, **`Project Unit Economics`**) pair with **`Session & Wave Cost Ledger`** (**`Copy Client Summary`**) and **`Project Model Rate Card Breakdown`**.

---

## Zero-Pool API & Dual Reviews

When the same conversation that drafted a change also tests and signs off on it, blind spots compound and weekly Partner `1x` quota drains needlessly. AGY-Nexus breaks that echo chamber with two zero-Partner-cost lanes:

- **Background API Runs & Single-Shot Reviews (`0%` IDE Pool Burn)**
  - The local `:8098` Host Companion runs bounded surgical, documentation, and verification **Background API Runs** on the metered two-window **Gemini API Budget** (`Hydrogen 4` and `Carbon 4`) even when the IDE window is closed, enforcing budget headroom and clean git bounds.
  - From `/praxis/`, agents can also invoke read-only `praxis_cloud_review`, `praxis_visual_audit` (`1–6` PNG/WebP captures), or `praxis_cloud_plan` (`<= 12` files) against the same two-window API budget.

- **Tab 1 Intra-Pool Dual-Review (`0%` Partner Quota)**
  - Separate planning, surgical implementation, and verification across Gemini tiers: scope waves on `Carbon 4`, route bounded `3–10`-file read-only searches (`20–50` steps, escalating `10+`-file audits to `lead-architect` `Carbon High`) to `Gemini Helium Medium` (`repo-scout`), everyday implementation and bounded test checks to `Hydrogen 4` (`gemini-surgeon`, `test-auditor`), UI geometry to `Neon 4` (`gemini-specialist`), or guardrailed standalone scratch UI prototypes and new isolated test files (`Keep Worktree OFF` allowed when standalone; isolated worktree optional unless editing shared tracked files or running parallel writers) to `Gemini Helium` (`rapid-prototyper`), and audit diffs independently with read-only `primary-sentinel` (`0%` Partner usage) under a `60`-step sentinel cap.

- **Efficiency & Rework**
  - Studio tracks `First-Pass Clean %`, `Edits per File per Session`, `KB Read per Edit`, and `Tool Success %` (neutral deterministic tiles with zero subjective status pills, zero churn tables, and zero automated idle digest spend) directly above `RW` / `RO` **Caliper share bars** (`▾ 5h` and `△ 7d` carets).

---

## Isolated 1:1:1 Project Lanes

Running two tasks in the same checkout—or letting one chat wander across multiple repositories—causes overlapping edits, stale diffs, and mixed context. AGY-Nexus enforces **Single-Lane Hygiene (`1:1:1`)** across remote and local sessions:

- **One Chat, One Repo, One Lane**
  Every `nxl_` lease binds one client chat (`chat_label`), one target repository, and one active workspace slot. Symbol searches, `@gemini` notes, and session trees never leak outside that home project.

- **Branches vs. Linked Worktrees**
  When no other chat is editing a repository, work proceeds directly in `Local` on `develop` (including standalone `rapid-prototyper` scratch UI prototypes and new isolated test files with `Keep Worktree OFF`). When a second active chat edits the same repo concurrently—or when a prototype modifies shared tracked files—Launch Cards advise opening a `New Worktree` switched immediately from `main` to `develop` so both lanes run in parallel without file collisions.

| Checkout Mode | When to Use | Branch Discipline |
| :--- | :--- | :--- |
| **`Local` (Default)** | Only one active chat is working in the repository (including standalone `rapid-prototyper` scratch UI prototypes and new isolated test files). | Edit directly in the main checkout on `develop` with cached dependencies (`Keep Worktree OFF`). |
| **`New Worktree`** | A second active chat edits the same repository simultaneously, or a `rapid-prototyper` run edits shared tracked files. | Switch the worktree branch dropdown from `main` to `develop` immediately before submitting. |
| **Existing Worktree** | Finishing or rebasing an unmerged side branch. | `praxis_claim_handoff` emits `STALE_WORKTREE_WARNING` when a linked worktree trails `develop`. |

- **Compact Handoff Inbox & Step-Budget Rollover**
  `praxis_handoff_inbox` returns compact `< 4 KB` 1-line headers (`id`, `wave_label`, `status`, `title`, `workflow_ids`) and loads the full markdown brief only when `praxis_claim_handoff` claims one specific ticket. At `220` and `300` steps, claims and Launch Cards cue a clean commit before continuing in a fresh chat.

---

## Common Terms

- **Background API Run** — Host-companion execution path running bounded surgical, documentation, and verification tasks directly on the metered two-window **Gemini API Budget** (`Hydrogen 4` and `Carbon 4`) at `0%` IDE pool burn.
- **Delta Read-In Slice** — Compact check-in and git diff response returning only new steps and changed hunks since `last_seen_step` and `git_tree_hash`, paired with a 64-line Unicode terminal output sanitizer.
- **Compact Handoff Inbox** — Header-only startup summary in `praxis_handoff_inbox` (`< 4 KB` 1-line headers), loading the full `<repo-slug>-NN` markdown brief only when claimed via `praxis_claim_handoff`.
- **Billing Metrics Tab (`USD`-Only)** — Dedicated second tab across both **`Home`** and any **`Selected Project`**, hosting **`API Retail Equivalent`**, **`Your Actual Spend`**, **`Net Savings vs API`**, **`Metered API Burn`**, **`Subscription Break-Even & Tier Comparison`** (`Plan + Credits + API = Grand Total per Month`), **`Gemini API Budget Governor & Price Book`**, clickable **`Client & Project Cost Breakdown`**, unified **`Daily Cost`** (**`Models | Projects`** switcher comparing **Direct API** vs. **Market Value** across Top-10 active project colors plus grayscale **`Other Projects`** and a **`Deprecated Models`** toggle), and scoped **`Session & Wave Cost Ledger`** (**`Copy Client Summary`**) plus **`Project Model Rate Card Breakdown`**.
- **6-Tab Unified Scope Cockpit** — Global **`Overwatch Studio`** navigation (**`Analytics` · `Billing Metrics` · `Handoffs` · `Relays` · `Docs & Captures` · `Git`**, condensed cleanly on mobile) visible across **`Home`** and any **`Selected Project`** without hidden tabs.
- **Unified `Workload Over Time`** — Stacked **`Steps`** and **`Tokens`** timeline in **`Analytics`** with **`Models | Subagents | Projects`** (`Sessions` when scoped) switching, **`Combined`** vs. **`L-M-H`** complexity stepping, Top-10 project colors plus grayscale **`Other Projects`**, and a **`Deprecated Models`** toggle; see **[Guide to Overwatch Plot Types](STUDIO_TOUR.md#guide-to-overwatch-plot-types)**.
- **Efficiency Map** — Engineering Health individual-run scatter plot on **`Analytics`** (`Runs | Off` toggle, **`Span → 7d → 5h`** solo trend circles, and a sortable table with tap-row-to-solo filtering) plotting **Cache Hit Rate (`0%–100%`) vs. Log-Scaled Tokens per Run** (`1k`–`1M`) against **Uncached Equivalent** equal-burn contour guides (cached = `10%`, uncached = `100%`) to distinguish **True Lean Wins** from prefix bloat; see **[Guide to Overwatch Plot Types](STUDIO_TOUR.md#guide-to-overwatch-plot-types)**.
- **Step Scale & Pace Deviation** — Standalone swimlane scatter card on **`Analytics`** featuring table-synced swimlanes (with contiguous family-grouped `H → M → L` ordering), a **`Trajectories`** toggle rendering labeled **`Y/Q/M/W/D/S`**, **`7d`**, and **`5h`** circular trajectory pucks alongside a **`span center`** / **`L-M-H`** badge legend matching **Efficiency Map**, a calm deterministic 2D emerald-tinted **Approved Target Zone** runway (`Target Zones` default ON, replacing the 4 statistical warning hatches and separate `Limits` button) bounded by an untimed centerline horizontal step-range bracket and the healthy pace band (`-2.0s..+1.5s` `Seconds` / `0.5×..1.35×` `Ratio`), 1-decimal non-zero Rework percentage tooltips (`scored outcome runs, complement of Clean %`), a quiet bottom rail for untimed runs in mixed lanes, and expandable `Other Projects (N)` / `Other Roles (N)` grouping; see **[Guide to Overwatch Plot Types](STUDIO_TOUR.md#guide-to-overwatch-plot-types)**.
- **Circular Plot Info Popovers (`i`)** — Header **`i`** button on Studio chart cards (**Activity Heatmap**, **Live Quota & Burndown**, **Workload Over Time**, **Daily Cost**, **Efficiency Map**, **Step Scale & Pace Deviation**, **MCP Wire Footprint**, and **Activity by Hour of Day**) opening a context-aware popover explaining what the chart answers, how to read its visual guides, and a practical action tip.
- **Three-Group User Profile Overlay** — Centered topbar overlay organized into **`Account and Access`** (Passkeys, pending approval window, active leases, and **Lock All Leases**), **`Settings`** (**Appearance**, **Notifications**, **Budget & Pricing**, and **Security and Timeouts**), and **`System and Community`** (Updates & Health, Newsfeed, and community/support links), anchored by **`Lock Studio`**.
- **Passkey Session-Expiry Re-Prompt** — Opening a `/web/approve` notification link after a Studio session expires (`401`) prompts for WebAuthn Passkey re-authentication in place before completing approval, while superseded approval links offer an explicit **`Review Active`** fallback to jump straight to active requests.
- **Depersonalized Real-Data Demo (`/web?demo=1`)** — Offline Studio preview powered by a real-data telemetry snapshot scrubbed of private paths, usernames, and host details so teams can inspect all 6 tabs and charts safely before pairing a host.
- **IDE Recommendation KPI Card** — Topbar-row KPI card on **`Home` → `Analytics`** displaying the active **`Use in IDE`** model and pool recommendation (`Gemini 4 Carbon · Gemini IDE Pool`) alongside the clickable 4-line **Data-Only Launch Card** popover (**Copy Prompt** and **Copy Launch Card**).
- **Optional-Text Image Pin** — One-tap sequential numbered marker (`#1`, `#2`, `#3`) placed at `(x_pct, y_pct)` coordinates on any screenshot in **`Docs & Captures`** without forced text entry, with optional inline notes or companion markdown descriptions.
- **Per-Chat Lease (`nxl_`)** — Mandatory per-conversation token scoped to one home project and `read_only` (standing or timed) or `read_write` / `read_handoff` (timed fallback), approved via a 4-character match code in **Overwatch Studio** and automatically scrubbed from outbound tool results.
- **Greenfield Cold-Start Lease & Zero-Session Project Mount** — Onboarding path (`new_project:<slug>` or `create_new_project=True`) that holds a 4-character match-code approval, invokes host bridge `ensure-project` strictly upon approval, and mounts a zero-session project lease (`allow_zero_session_project`) with automatic first-session binding once an IDE chat starts.
- **Plain-Prose Mobile Translation** — Reply guardrail keeping `390px` mobile responses free of grey inline backtick pills for internal identifiers, parameter flags, error codes, and file paths—reserving inline backticks strictly for copy-paste runnable commands.
- **Modular Workflow Index** — Split baseline pairing `docs/WORKFLOWS.md` (`<= 500` lines) with companion runbooks in `docs/workflows/*.md` (`<= 500` lines each) so agents load complete `WF-01..WF-12` guidance without truncation.
- **Two Doorways (`/mcp` vs `/praxis/`)** — Isolates the external **Nexus Server** (`/{PATH_SECRET}/mcp`, `15` bounded tools) from local **Praxis IDE Tools** (`/praxis/{PRAXIS_MCP_TOKEN}/mcp`, `13` AST, inbox, and API review tools returning `403` on non-private requests).
- **Local Host Companion** — Loopback-only `:8098` service (`agy-host-bridge.service`) that polls `60s` quota telemetry, inspects git/worktree state, executes **Background API Runs**, and wakes IDE sessions.

---

## Next Chapters

- **[01 · Overview](OVERVIEW.md)** — Executive overview, 6-Tab Unified Scope **Overwatch Studio** summary, and four design principles.
- **[03 · Quickstart & IDE Setup](QUICKSTART.md)** — Five-minute container setup, Gemini pairing, first lease approval, and IDE settings.
- **[04 · Everyday Workflows](EVERYDAY_WORKFLOWS.md)** — Remote check-ins, staged handoffs, Background API Runs, project notes, and `@gemini` requests.
- **[05 · Reading Overwatch Studio](STUDIO_TOUR.md)** — **Analytics** (`Live Quota & Burndown`, `Workload Over Time`, `Efficiency Map`, `Step Scale & Pace Deviation`, `Use in IDE`), **Billing Metrics** (Tier Break-Even, `Daily Cost`, Client Cost Ledger), **Handoffs**, **Relays**, **Docs & Captures**, **Git**, and **[Guide to Overwatch Plot Types](STUDIO_TOUR.md#guide-to-overwatch-plot-types)**.
- **[06 · System Architecture & Security](ARCHITECTURE.md)** — Two-Doorway isolation, `nxl_` lease lifecycle, AST slicing, and telemetry collectors.
- **[07 · Deployment & Reverse Proxy](DEPLOYMENT.md)** — User setup for `init_secrets.py`, systemd units, Docker Compose, Nginx Proxy Manager, and Cloudflare Tunnel.
- **[08 · Tools, Roles & Price Book](REFERENCE.md)** — Lookup for all `28` MCP tools, subagent roles, environment variables, ports, and USD Price Book.
