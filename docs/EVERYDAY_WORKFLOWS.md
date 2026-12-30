# Everyday Workflows

**AGY-Nexus MCP v5.6.3** is built for the moments you step away from your desk—checking progress from your phone, approving scoped remote access in seconds (now with a configurable 30-minute pending window and Five Top-Down Mobile Reply Shapes and headless Launch Card suppression), steering an IDE wave or Background API Run without guesswork, and reviewing pinned visual results or live Git diffs before you commit.

This chapter walks through the seven everyday developer journeys from start to finish.

---

## 1. Approving a Per-Chat Lease in Overwatch Studio

Global shared passphrases are retired. Every remote Gemini conversation requests its own isolated `nxl_` lease bound strictly to **one conversation, one project, and one session** (`1:1:1`).

1. **Start a remote request from Gemini**
   When you ask Gemini on your phone or browser to check a workspace, it calls `unlock_sessions` with a friendly `chat_label`, your home project name, and the requested access scope (or `new_project:<slug>` / `create_new_project=True` when starting a brand-new repository):

   | Scope | What the Chat Can Do | When to Choose It |
   | :--- | :--- | :--- |
   | **`read_only`** | Inspect sessions, read workspace files/symbols, view git diffs, open galleries, and browse home-project **Notes & Handoffs**. Can be approved as a **Standing Read-Only** lease (active until revoked) alongside a timed write fallback so mobile check-ins do not hit expiry interruptions. | Everyday mobile status checks and code Q&A. |
   | **`read_write` / `read_handoff`** | Everything in `read_only`, plus staging handoffs and launching eligible background runs in that same home project on a timed lease window. | Steering work or dispatching fixes away from your desk. |

2. **Match the 4-character code in Overwatch Studio**
   Gemini pauses up to `25` seconds while Overwatch Studio pops up an approval prompt (delivered over live Studio alerts and optional Web Push) displaying:
   - The **4-character match code**
   - The conversation's `chat_label`, target project, and session
   - The requested scope (`Standing Read-Only`, `Read-Only (Workspaces & Notes)`, `Timed Write & Relay`, or `Read + Handoff`)

3. **Approve as Standing Read-Only or with a bounded lifetime (or Deny)**
   Verify that the 4-character code matches what Gemini displayed, adjust the scope if you want tighter access, and approve either a **Standing Read-Only** lease (`Active until revoked`) or a timed **`read_write` / `read_handoff`** lease using the **`2h · 4h · 8h`** timed duration pills, **`1h · 2h · 4h`** idle revisit pills, and the **Also keep Standing Read-Only active after timer expires** option (plus **Approve** or **Deny**). Both tiers can coexist cleanly per project so read check-ins fall back seamlessly without losing access when a timed write window expires.
   - Open the **User Profile overlay** to manage everything in three groups: under **`Account and Access`**, review both lease tiers and edit active leases inline between **Standing Read-Only** and **`2h · 4h · 8h`** timed windows in **`Active Leases`**, register Passkeys in **`Profile and Passkeys`**, or click **`Lock Studio`** in the footer; under **`Settings`**, configure **`Appearance`**, **`Notifications`**, **`Budget and Pricing`**, and **`Security and Timeouts`** (**Default Max Lease** **`2h · 4h · 8h`**, **Default Idle Revisit** **`1h · 2h · 4h`**, and the `30m` default **Pending Approval Window**; the backend API also supports `1h–12h` and `15m–4h` when edited via API); and under **`System and Community`**, check **`Updates and Health`**, **`Newsfeed`**, and **`Support and Glossary`** for updates and community links.
   - From external networks, Overwatch Studio and `/web/approve` render a Passkey-only login screen so lease approvals stay protected behind your device Passkey. If your Studio session expires before you submit on `/web/approve` (`401`), `/web/approve` triggers an inline **Passkey session-expiry re-prompt** (`Sign in with Passkey`) so you can re-authenticate and continue immediately; if a notification link points to an already resolved or superseded request while a newer request is waiting, `/web/approve` offers an explicit **`Review Active`** fallback button to switch directly to the active request.

4. **Greenfield Cold-Start Lease & Zero-Session Project Mount (`new_project:<slug>`)**
   When starting a brand-new repository from mobile or web, passing `new_project:<slug>` holds a `4`-character match-code approval without touching disk first. Strictly upon approval, the `:8098` host bridge executes `ensure-project` to create the workspace directory and mounts a **Zero-Session Project Mount** (`nxl_` lease) so you can inspect repo files, git diffs, and `docs/WORKFLOWS.md` immediately—while automatically binding the first IDE session once created.

5. **Isolated by default**
   Approved `nxl_` tokens are never auto-minted by handoffs, scrubbed automatically from tool outputs and saved handoffs, and restricted strictly to their assigned project.

---

## 2. Checking Status, Delta Slices, and Git Diffs from Mobile Gemini

Once a chat holds an active `nxl_` lease, you can check on builds from Mobile Gemini without risking accidental file edits, stalled compiles, or bloated re-reads—and switch time spans in Overwatch Studio with sub-second responsiveness:

- **See what is running vs. idle** — Ask *"How are my sessions doing?"* Gemini calls `get_session_tree` (or `list_saved_sessions`), sorting projects and sessions most-recently-active first:
  - `[● RUNNING]` — Active main writer session currently in progress.
  - `[◉ PINNED · IDLE]` — Open conversation waiting for follow-up.
  - `[◈ STAGED · UNCLAIMED]` — Handoff ticket ready to claim in the IDE.
  - `[▶ IN-WORK]` — Handoff currently being executed.
  - `[✓ COMPLETED]` / `[⊘ SUPERSEDED]` — Finished or replaced tickets.
- **Load Delta Read-In Slices (`last_seen_step` + `git_tree_hash`)** — Instead of re-streaming an entire session transcript or working tree on every check-in:
  - Pass `last_seen_step` to `load_session_into_gemini` so the server returns only new transcript turns since your last check-in, accompanied by `latest_step` for your next slice.
  - Pass `git_tree_hash` to `inspect_git_diff`; when the repository tree hash matches, AGY-Nexus returns a compact `< 1 KB` unchanged delta slice instead of re-sending untouched hunks.
  - Terminal and command output inside transcript turns passes through a **64-line Unicode terminal output sanitizer** (`sanitize_terminal_output`) that strips ANSI escape codes, carriage-return progress frames, and C0 control bytes while preserving UTF-8 symbols and capping long logs to a clean `24`-line head + `39`-line tail summary.
- **Inspect targeted symbols** — Ask a specific question about a function or module with `ask_workspace_readonly(symbol=<name>)` to read just that symbol slice cleanly, keeping mobile replies fast and focused.
- **Plain-Prose Mobile Translation & 1-tap reply chips** — Every mobile reply translates internal identifiers, parameter flags, error codes, and file paths into everyday prose with zero grey inline backtick pills—reserving backticks strictly for copy-paste runnable commands—and pairs concise answers with short `@Agy Nexus Mcp` follow-up chips (such as checking on a build, viewing a diff, or revoking the lease). Routine read-only checks never touch files or alter other projects' note receipts.

---

## 3. Reading the 4-Line Data-Only Launch Card & `Use in IDE`

Whenever you check on a session, stage a handoff, or click **Launch Card** on Overwatch Studio's **`Use in IDE`** KPI card, AGY-Nexus returns a deterministic 4-line **Data-Only Launch Card** (zero emojis or tutorial prose) tuned to your live pool headroom and local repository state:

```text
Session & Branch: Open a New IDE Chat · Keep Worktree OFF · develop
Model & Mode: Gemini 4 Carbon · Plan · gemini-surgeon
Quota Pools: Google 89% wk · Partner 100% wk · API Budget OK · Local
Prompt: Run handoff <id>
```

Read the four lines from top to bottom before clicking **Submit** in Antigravity IDE:

1. **`Session & Branch`** — Tells you whether to open a new IDE chat or resume an existing slot, whether to keep worktree off (`Local` on `develop`) or open a **`New Worktree`** (switching its branch dropdown immediately from `main` to `develop` when a parallel writer is active), and the target branch.
2. **`Model & Mode`** — Gives the exact model, mode (`Plan` or `Fast`), and surgeon role (`gemini-surgeon`, `rapid-prototyper`, etc.), matching the **`Use in IDE`** KPI card (`Gemini 4 Carbon · Gemini IDE Pool`) on the **`Analytics`** view.
3. **`Quota Pools`** — Reports measured Google and Partner weekly `%` remaining, API budget eligibility, and checkout path so you avoid mid-wave exhaustion. To inspect enabled tool overhead in **Overwatch Studio**, check **MCP Wire Footprint** and expand **Configured IDE MCP Servers** (**`Server | Scope | Tools | Schema KB`**, filtered to Workspace-Only servers when scoped to one workspace).
4. **`Prompt`** — Gives the copy-ready prompt alongside **Copy Prompt** and **Copy Launch Card** controls in Studio and quick action chips in Gemini.

> **One-time Antigravity IDE Setup (`IDE Settings → General`):** For unattended pre-scoped waves, set **Queued Messages** to `Queue`, **Permission Preset** to `Turbo` (clearing any per-project overrides under `IDE Settings → Projects`), **Plan Review Policy** to `Always Proceed`, and **Browser Javascript Execution Policy** to `Request Review`.

---

## 4. Staged Handoffs (`allow_chained_publish=False`) vs. Background API Runs

When delegating work from Gemini (`send_handoff_and_resume`) or dispatching a bounded task directly (`manage_background_run`), choose between local IDE staging and a metered **Background API Run**:

| Mode | Best Used For | How It Runs |
| :--- | :--- | :--- |
| **Staged Handoff (`STAGED`)** | Multi-file features (`feature_update`), new projects (`new_project`), UI/visual fixes (`bug_or_visual_fix`), or interactive IDE supervision. | Saves a structured ticket locally with `workflow_ids`, goal/why context, and **`allow_chained_publish=False`** by default (stage and local preview only—halting before `git push` or remote production deploys); launches when you open the IDE and run the Launch Card prompt. |
| **Background API Run** | Bounded surgical, documentation, and verification tasks when your host companion advertises API-run support and **Gemini API Budget** has headroom. | Trigger via `manage_background_run(action='api_run', ...)` or `send_handoff_and_resume(execution_target='background_api_run', ...)`. Executes via the host companion on **`Hydrogen 4`** or **`Carbon 4`** against the metered **Gemini API Budget** (`0%` IDE pool burn), even when the IDE window is closed, enforcing clean git bounds. |

- **Modular Workflow Index (`docs/WORKFLOWS.md` + `docs/workflows/*.md`):** Staged handoffs bind `workflow_ids` (`WF-01..WF-12`) against a modular index (`<= 500` lines per file) so both headless agents and IDE sessions load the full baseline without truncation.
- **Home Lane Isolation:** A remote chat scoped to Project A can stage a non-executing `STAGED` ticket (`allow_chained_publish=False`) for Project B if needed, but cross-project background execution is blocked automatically so one chat never runs background edits in another project's lane.
- **Automatic `5h` and `7d` Window Rollover:** Whenever an expired `5h` or `7d` reset clock passes with zero post-reset usage, both **Gemini IDE Pool** and **Partner IDE Pool** roll back to **`100%` (`Standby`)**. Both **Gemini API Budget** windows (`5h` `$5` / `7d` `$20` defaults) stay synchronized to your Google IDE Pool reset clocks (falling back to rolling windows during `Standby`).
- **Dual-Pool Pacing in Practice:**
  - Keep **Gemini IDE Pool** (`Gemini 4 Carbon`, `Gemini 4 Neon`, `Gemini 4 Hydrogen`) as your primary interactive lane (`90/10` target on `Ultra 20x`, `75/25` on `Ultra 5x`).
  - Save **Partner IDE Pool** (`Claude Opus / Sonnet`) for strike-2 debugging escalations, cross-family reviews, or failover relief when weekly Google headroom dips.
  - Route single-shot, read-only code reviews (`praxis_cloud_review`), visual audits (`praxis_visual_audit`), cloud blueprints (`praxis_cloud_plan`), and bounded **Background API Runs** onto the **Gemini API Budget**.
- **Step-Budget Rollover:** Long conversations accumulate stale diffs and superseded tool output. Once a committed, clean session reaches `220` steps before a large build (or `300` steps before any new wave), Launch Cards and claim checks prompt you to land a clean commit and start fresh at Step 0.

---

## 5. Unified Scope Cockpit: `Billing Metrics`, `Handoffs`, `Relays` & Compact `< 4 KB` Inbox

AGY-Nexus v5.6.3 delivers an **Analytics-First Symmetric 6-Tab Cockpit**: switch between **`Home`** (`All Projects`) and any repository via the searchable **`Projects`** modal, then navigate **`Analytics`**, **`Billing Metrics`**, **`Handoffs`**, **`Relays`**, **`Docs & Captures`**, and **`Git`** (**`Analytics · Billing · Handoffs · Relays · Docs · Git`** on phones) with zero tabs hidden when scoping—complete with Row 2's Calendar & Time Span selector across both **`Analytics`** (featuring **`Workload Over Time`**, **`Efficiency Map`**, and circular **`i`** plot info popovers on every chart card) and **`Billing Metrics`** (featuring unified **`Daily Cost`** across `Models` and `Projects`, **`Client & Project Cost Breakdown`**, and scoped **`Session & Wave Cost Ledger`** exports via **`Copy Client Summary`**), header-scoped **`Session ID`** filtering, and **`Project Scratchpad`** uploads. See [Guide to Overwatch Plot Types](STUDIO_TOUR.md#guide-to-overwatch-plot-types) for how to read each chart card.

1. **Compact `< 4 KB` Handoff Inbox in the IDE (`praxis_handoff_inbox` → `praxis_claim_handoff`)**
   - At session startup, `praxis_handoff_inbox` returns **header-only summaries** (`id`, `wave_label`, `status`, `title`, and `workflow_ids`) kept strictly under `4 KB` instead of dumping multi-kilobyte specifications up front.
   - When you submit `Run handoff <id>`, the IDE calls `praxis_claim_handoff(handoff_id=...)` to load the full clean markdown specification for that single ticket, surface up to `5` matching unseen directed hints for your workspace, and flag any outdated code pointers with **`[STALE SYMBOL]`**.
2. **Triage `Handoffs`, `Relays`, and `Handoff Queue` across `Home` or `Projects`**
   Open **`Handoffs`** or **`Relays`** in Overwatch Studio (at **`Home`** for cross-repository activity, or scoped to one repository via the searchable **`Projects`** modal and optional header **`Session ID`** filter) to review active work:
   - Expand **`Project Status`** to scan live `Working:` and `Up Next:` lines per repository.
   - Inspect the collapsible **`Handoff Queue`** strip in **`Handoffs`** (`STAGED`, `IN_WORK`, `COMPLETED`, or toggle **`Show History`** for `SUPERSEDED` tickets).
   - Filter **`Relays`** using **`All`**, configured **`@<group>`** filter pills (shown when groups exist), **`Directed`**, **`@gemini`**, **`Unread Only`**, and per-project filter dropdown.
   - Any referenced symbol whose code changed since posting displays an amber **`[STALE SYMBOL]`** badge so you do not act on outdated context.
   - Click **`Copy Technical Note`** on any card to copy a clean markdown summary with metadata and references straight to your clipboard.
3. **Answer upward `@gemini Requests`**
   Instead of guessing mid-wave, Antigravity posts upward `@gemini` notes for three triggers:
   - External web or API research
   - Cross-repo questions across isolated `1:1:1` lanes
   - Quota or clean-seam stop decisions

   These surface automatically during Gemini check-ins, in the Studio **Bell**, and under the **`@gemini Requests`** pill inside **`Relays`** (and **`Handoffs`**) so you can reply cleanly in one turn.

---

## 6. Reviewing 7-Day Galleries, Tap-to-Pin Markers & Batch Uploads

Verification passes capture desktop, tablet, and mobile screenshots so you can inspect visual results and pin exact feedback coordinates without typing long descriptions:

1. **Open 7-day signed gallery links from Gemini**
   `load_session_into_gemini` and `inspect_visual_artifacts` return a **7-day signed gallery link** (`gallery_url`), individual **7-day signed capture links**, and deduplicated `verified_urls`. Tapping `gallery_url` opens a read-only contact sheet scoped solely to that session—no Studio unlock or raw filesystem paths required.
2. **Drop Optional-Text Tap-to-Pin Image Markers in `Docs & Captures`**
   - Open any capture in the full-screen **Lightbox** (`Fit`, `1:1 Native`, or `2-Up Compare` via `Prev` / `Next` or swipe).
   - **Tap or click anywhere on the screenshot** to drop sequential numbered pins (**`#1`**, **`#2`**, **`#3`**) at exact `(x_pct, y_pct)` coordinates—**no text entry required**.
   - **Drag** a pin to reposition it, or **tap** a pin to remove it.
   - Optionally attach a short label to any pin or write a companion markdown description note later; coordinates persist alongside session media metadata so Antigravity agents read exact `(x_pct, y_pct)` targets on check-in.
3. **Header `Project Scratchpad` Uploads, Batch Drop & Contact Sheets**
   - Drag and drop multiple reference images, attach files via header-scoped **`Project Scratchpad`** uploads, or trigger **mobile batch uploads** directly inside **`Docs & Captures`** (at **`Home`** or any repository chosen in the searchable **`Projects`** modal) to attach visual references to active sessions (optionally filtered by header-scoped **`Session ID`**).
   - Use **All**, **Compare**, **PNGs**, or **More** (**Contact Sheet** at **2 / 4 / 8** per sheet, **Download ZIP**, **Share**) with press-and-glide touch selection or `Shift+Click` on desktop.
4. **Opt-in deeper VM visual inspection**
   By default, Gemini surfaces metadata and clickable links at zero extra image-token cost. Whenever you want Gemini to inspect pixel layout directly inside its Linux VM, confirm the explicit opt-in VM visual audit chip.

---

## 7. Retiring or Locking a Finished Chat

When a sprint lands cleanly, closing out takes two quick steps:

1. **Retire the IDE session on a clean commit**
   After tests and verification pass (`allow_chained_publish=False` keeps local staging safe until you approve a push), a `release_closeout` wave prunes stale git worktrees (`git worktree prune`) and writes `RETIRED.json` with the final commit SHA. Associated `IN_WORK` or `STAGED` tickets reconcile automatically to `COMPLETED`.
2. **Revoke only the active chat's lease (`lock_bridge`)**
   In Gemini, ask to lock the bridge or tap **Revoke Chat Lease**. Calling `lock_bridge(lease_token=...)` revokes **only that conversation's** `nxl_` lease—leaving any other concurrent Gemini chats untouched.
3. **Full stop in Overwatch Studio**
   To revoke every active chat and browser session at once, open the **User Profile overlay → `Account and Access → Active Leases`** and click **Lock All Leases** (or revoke individual **Active Leases** cards one by one, and click **Lock Studio** in the overlay footer to lock the Studio session).

---

## Quick Everyday Checklist

| Situation | First Action |
| :--- | :--- |
| New remote Gemini conversation | Request an `nxl_` lease and match the 4-character code in Overwatch Studio or `/web/approve`. |
| Checking progress on the move | Ask Gemini for the session tree, `last_seen_step` / `git_tree_hash` delta slice, or a symbol answer. |
| Starting a new IDE wave | Read `Use in IDE` + the 4-line Data-Only Launch Card (`Session & Branch`, `Model & Mode`, `Quota Pools`, `Prompt`); switch `New Worktree` to `develop` if parallel. |
| Checking workload, efficiency, or spend | Open **`Analytics`** (**`Workload Over Time`**, **`Efficiency Map`**) or **`Billing Metrics`** (**`Daily Cost`**, **`Client & Project Cost Breakdown`**, **`Subscription Break-Even & Tier Comparison`**, or scoped **`Session & Wave Cost Ledger`** + **`Copy Client Summary`**), tap any chart's circular **`i`** info popover, or see [Guide to Overwatch Plot Types](STUDIO_TOUR.md#guide-to-overwatch-plot-types). |
| Bounded fix without IDE burn | Trigger a **Background API Run** (`manage_background_run(action='api_run')` or `execution_target='background_api_run'`). |
| Coordinating across repositories | Open **`Home` → `Relays`** or **`Handoffs`**, filter **`@gemini Requests`**, check **`[STALE SYMBOL]`**, or click **`Copy Technical Note`**. |
| Reviewing UI verification passes | Open `gallery_url` or **`Docs & Captures`** (optionally scoped by header **`Session ID`**), tap to drop `#1, #2, #3` pins, batch-upload or use **`Project Scratchpad`** uploads, or stitch **2 / 4 / 8** sheets. |
| Wrapping up a sprint | Retire the session on a clean commit and revoke the chat's lease via `lock_bridge`. |

### Quick Recoveries

- **Lease prompt timed out (`25s`):** Ask Gemini to request the lease again while Overwatch Studio is open, then confirm the new 4-character match code.
- **`/web/approve` session expired (`401`) or superseded notification link:** Re-authenticate right inside `/web/approve`'s inline **Passkey session-expiry re-prompt** (`Sign in with Passkey`) to continue the approval; if a push link opened an already resolved or superseded request while a newer request is waiting, tap **`Review Active`** to jump to the active pending code.
- **Cross-project handoff blocked:** Start the remote launch or Background API Run from a Gemini chat leased to that target repository, or stage a local `STAGED` ticket (`allow_chained_publish=False`) instead.
- **Worktree created on `main` by mistake:** Switch the branch to `develop` before committing, or prune the unused worktree and create a fresh one from `develop`.
