# Everyday Workflows

**AGY-Nexus MCP** is built for the moments you step away from your desk—checking progress from your phone, approving scoped remote access in seconds, steering an IDE wave without guesswork, and reviewing visual results before you commit.

This chapter walks through the seven everyday developer journeys from start to finish.

---

## 1. Approving a Per-Chat Lease in Overwatch Studio

Global shared passphrases are retired. Every remote Gemini conversation requests its own isolated `nxl_` lease bound strictly to **one conversation, one project, and one session** (`1:1:1`).

1. **Start a remote request from Gemini**
   When you ask Gemini on your phone or browser to check a workspace, it calls `unlock_sessions` with a friendly `chat_label`, your home project name, and the requested access scope:

   | Scope | What the Chat Can Do | When to Choose It |
   | :--- | :--- | :--- |
   | **`read_only`** | Inspect sessions, read workspace files/symbols, view git diffs, open galleries, and browse home-project Relay feeds. | Everyday mobile status checks and code Q&A. |
   | **`read_handoff`** | Everything in `read_only`, plus staging handoffs and launching eligible background runs in that same home project. | Steering work or dispatching fixes away from your desk. |

2. **Match the 4-character code in Overwatch Studio**
   Gemini pauses up to `25` seconds while Overwatch Studio pops up an approval prompt (delivered over live Studio alerts and optional Web Push) displaying:
   - The **4-character match code**
   - The conversation's `chat_label`, target project, and session
   - The requested scope (`Read-Only (Workspace & Relay)` or `Read + Handoff`)

3. **Approve with a bounded lifetime (or Deny)**
   Verify that the 4-character code matches what Gemini displayed, adjust the scope if you want tighter access, and click **Approve 1h**, **Approve 4h**, **Approve 8h**, or **Deny**.
   - In **Settings → Security**, you can customize **Default Max Lease** (`1h` / `4h` / `8h` / `12h`) and **Default Idle Revisit** (`15m` / `30m` / `1h` / `2h`).
   - From external networks, Overwatch Studio renders a Passkey-only login screen so lease approvals stay protected behind your device Passkey.

4. **Isolated by default**
   Approved `nxl_` tokens are never auto-minted by handoffs, scrubbed automatically from tool outputs and saved handoffs, and restricted strictly to their assigned project.

---

## 2. Checking Status, Answers, and Git Diffs from Mobile Gemini

Once a chat holds an active `nxl_` lease, you can check on builds from Mobile Gemini without risking accidental file edits or stalled compiles:

- **See what is running vs. idle** — Ask *"How are my sessions doing?"* Gemini calls `get_session_tree` (or `list_saved_sessions`), sorting projects and sessions most-recently-active first:
  - `[● RUNNING]` — Active main writer session currently in progress.
  - `[◉ PINNED · IDLE]` — Open conversation waiting for follow-up.
  - `[◈ STAGED · UNCLAIMED]` — Handoff ticket ready to claim in the IDE.
  - `[▶ IN-WORK]` — Handoff currently being executed.
  - `[✓ COMPLETED]` / `[⊘ SUPERSEDED]` — Finished or replaced tickets.
- **Load a session briefing** — Ask about a specific session (`load_session_into_gemini`) to read its `task.md` checklist, recent walkthrough highlights, git working tree state, and clickable gallery links.
- **Inspect diffs and targeted symbols** — Ask *"Show me the uncommitted git diff"* (`inspect_git_diff`) or ask a specific question about a function or module (`ask_workspace_readonly`). Using `symbol=<name>` reads just that symbol slice cleanly, keeping mobile replies fast and focused.
- **Tap 1-tap reply chips** — Every response includes short `@Agy Nexus Mcp` follow-up chips (such as checking on a build, viewing a diff, or revoking the lease) so you can steer from your phone with single taps instead of typing long prompts. Routine read-only checks never touch files or alter other projects' Relay receipts.

---

## 3. Reading a 4-Step Launch Card Before Kicking Off Work

Whenever you check on a session or stage a handoff, Gemini returns a deterministic **4-step Launch Card** tuned to your live pool headroom and local repository state:

```text
🧭 Launch Card
1️⃣ Session: + New Conversation (clean seam ready)
2️⃣ Model & Mode: Carbon 4 Medium · Turbo · Main Agent
   • Gemini IDE Pool: 89% left · resets in 2h 51m
   • Partner IDE Pool: 100% left · Standby
3️⃣ Worktree & Branch: Local on develop (no parallel writer)
4️⃣ Prompt to Submit: Run handoff <id>
```

Read the four lines from top to bottom before clicking **Submit** in Antigravity IDE:

1. **`1️⃣ Session`** — Tells you whether to continue an existing chat slot or open **`+ New Conversation`** (for example, when a session crosses a clean-seam rollover threshold).
2. **`2️⃣ Model & Mode`** — Gives the exact composer settings (`Medium`, `Turbo`, `Main Agent`) and current headroom across both IDE pools so you avoid running out of quota mid-wave.
3. **`3️⃣ Worktree & Branch`** — Checks if another Antigravity chat is editing the same repository:
   - **No parallel writer:** Keep **`Local`** selected on `develop` so local build caches remain warm and commits advance `develop` directly.
   - **Parallel writer active:** Select **`New Worktree`** in the composer—and immediately switch its branch dropdown from `main` to `develop` so your worktree branches cleanly off `develop`.
4. **`4️⃣ Prompt to Submit`** — Gives the copy-ready prompt alongside a three-button action bar to check in after the IDE run, trigger an eligible remote launch, or lock your chat lease.

> **One-time IDE Setup (`Settings → General`):** For unattended pre-scoped waves, set **Queued Messages** to `Queue`, **Permission Preset** to `Turbo` (clearing any per-project overrides under `Settings → Projects`), **Plan Review Policy** to `Always Proceed`, and **Browser Javascript Execution Policy** to `Request Review`.

---

## 4. Staged Handoffs vs. Background API Waves & Pool Pacing

When delegating work from Gemini (`send_handoff_and_resume`), choose between local staging and a background API wave depending on task scope and pool headroom:

| Mode | Best Used For | How It Runs |
| :--- | :--- | :--- |
| **Staged Handoff (`STAGED`)** | Multi-file features (`feature_update`), new projects (`new_project`), UI/visual fixes (`bug_or_visual_fix`), or interactive IDE supervision. | Saves a structured ticket locally with `workflow_ids` and goal/why context; launches when you open the IDE and run the Launch Card prompt. |
| **Background API Wave** | Compact fixes or release closeouts when your host launcher advertises background API support and **Gemini API Budget** has at least `$1` headroom. | Starts directly from your phone via the host launcher on the **Gemini API Budget** without spending IDE pool quota. |

- **Home Lane Isolation:** A remote chat scoped to Project A can stage a non-executing `STAGED` ticket for Project B if needed, but cross-project background execution is blocked automatically so one chat never runs background edits in another project's lane.
- **Automatic `5h` and `7d` Window Rollover:** You never need to reset counters manually overnight. Whenever an expired `5h` or `7d` reset clock passes with zero post-reset usage, both **Gemini IDE Pool** and **Partner IDE Pool** roll back to **`100%` (`Standby`)**. Both **Gemini API Budget** windows (`5h` `$5` / `7d` `$20` defaults) stay synchronized to your Google IDE Pool reset clocks (falling back to rolling windows during `Standby`).
- **Dual-Pool Pacing in Practice:**
  - Keep **Gemini IDE Pool** (`Carbon 4`, `Neon 4`, `Hydrogen 4`) as your primary interactive lane (`90/10` target on `Ultra 20x`, `75/25` on `Ultra 5x`).
  - Save **Partner IDE Pool** (`Claude Opus / Sonnet`) for strike-2 debugging escalations, cross-family reviews, or failover relief when weekly Google headroom dips.
  - Route single-shot, read-only code reviews (`praxis_cloud_review`), visual audits (`praxis_visual_audit`), and cloud blueprints (`praxis_cloud_plan`) onto the **Gemini API Budget**.
- **Clean-Seam Rollover:** Long conversations accumulate stale diffs and superseded tool output. Once a committed, clean session reaches `220` steps before a large build (or `300` steps before any new wave), Launch Cards and claim checks prompt you to land a clean commit and start fresh at Step 0.

---

## 5. Using Selective Relay & Upward `@gemini` Notes

When multiple chats or IDE sessions run across projects, **Selective Relay** lets them share concise 30-day notes without cluttering your main prompt:

1. **Browse subject headers first**
   In Gemini, call `list_relay_headers` to scan compact unread subject headers (`[KIND][area] summary` across `STYLE`, `BREAKING`, `HANDOFF`, `FYI`, and `QUESTION`) plus the live per-project status board. Inside the IDE, `praxis_handoff_inbox` and `praxis_claim_handoff` surface only up to `5` unseen directed hints matching your current workspace.
2. **Read and acknowledge on demand**
   Fetch full note bodies only for the IDs you care about (`read_relay_messages` in Gemini, `praxis_read_relay` with explicit IDs in the IDE). Every project tracks its own independent receipt (`unseen`, `read`, `skipped`, `accepted`, or `replied`) via `mark_relay_status` / `praxis_mark_relay`, so reading headers never clears another project's unread badge. Any referenced symbol whose code changed since posting is automatically flagged as stale.
3. **Answer upward `@gemini` escalations**
   Instead of guessing mid-wave, Antigravity posts `praxis_post_relay(to="@gemini", ...)` for three upward triggers:
   - External web or API research
   - Cross-repo questions across isolated `1:1:1` lanes
   - Quota or clean-seam stop decisions

   These notes surface automatically during Gemini check-ins and under **`@gemini · Needs Gemini`** in Overwatch Studio's **Relay** tab so you can reply cleanly in one turn.

---

## 6. Reviewing 7-Day Screenshot Galleries

Verification passes capture desktop, tablet, and mobile screenshots so you can confirm visual quality away from your desk:

1. **Open 7-day signed gallery links from Gemini**
   `load_session_into_gemini` and `inspect_visual_artifacts` return a **7-day signed gallery link** (`gallery_url`), individual **7-day signed capture links**, and deduplicated `verified_urls`. Tapping `gallery_url` opens a read-only contact sheet scoped solely to that session—no Studio unlock or raw filesystem paths required.
2. **Select and stitch batch sheets in Overwatch Studio**
   Open **Workspace → Captures** in Overwatch Studio to inspect session-only screenshots (with committed repo assets tucked into a collapsed drawer below):
   - Press-and-glide on touchscreens (or drag-select / `Shift+Click` on desktop) to number captures `1`, `2`, `3`...
   - Choose **2**, **4**, or **8** images per stitched high-resolution batch sheet and share or download them directly into Gemini.
   - Tap any card's zoom control to open the full-screen lightbox (`Prev` / `Next`, touch swipe, or keyboard arrows).
3. **Opt-in deeper VM visual inspection**
   By default, Gemini surfaces metadata and clickable links at zero extra image-token cost. Whenever you want Gemini to inspect pixel layout directly inside its Linux VM, confirm the explicit opt-in VM visual audit chip.

---

## 7. Retiring or Locking a Finished Chat

When a sprint lands cleanly, closing out takes two quick steps:

1. **Retire the IDE session on a clean commit**
   After tests and verification pass, a `release_closeout` wave prunes stale git worktrees (`git worktree prune`) and writes `RETIRED.json` with the final commit SHA. Associated `IN_WORK` or `STAGED` tickets reconcile automatically to `COMPLETED`.
2. **Revoke only the active chat's lease (`lock_bridge`)**
   In Gemini, ask to lock the bridge or tap **Revoke Chat Lease**. Calling `lock_bridge(lease_token=...)` revokes **only that conversation's** `nxl_` lease—leaving any other concurrent Gemini chats untouched.
3. **Full stop in Overwatch Studio**
   To revoke every active chat and browser session at once, open **Overwatch Studio → Settings → Security** and click **Lock All Leases** (or revoke individual **Active Leases** cards one by one).

---

## Quick Everyday Checklist

| Situation | First Action |
| :--- | :--- |
| New remote Gemini conversation | Request an `nxl_` lease and match the 4-character code in Overwatch Studio. |
| Checking progress on the move | Ask Gemini for the session tree, git diff, or a targeted symbol answer. |
| Starting a new IDE wave | Read steps `1️⃣`–`4️⃣` on the Launch Card; switch `New Worktree` to `develop` if parallel. |
| Weekly quota getting tight | Keep `5h`/`7d` pacers above `20%`, route reviews to Gemini API, or shift to Partner Pool. |
| Coordinating across repositories | Scan `list_relay_headers`, read only needed IDs, and answer `@gemini` escalations. |
| Reviewing UI verification passes | Open the 7-day `gallery_url` on mobile or stitch **2 / 4 / 8** sheets in **Workspace → Captures**. |
| Wrapping up a sprint | Retire the session on a clean commit and revoke the chat's lease via `lock_bridge`. |

### Quick Recoveries

- **Lease prompt timed out (`25s`):** Ask Gemini to request the lease again while Overwatch Studio is open, then confirm the new 4-character match code.
- **Cross-project handoff blocked:** Start the remote launch from a Gemini chat leased to that target repository, or stage a local `STAGED` ticket instead.
- **Worktree created on `main` by mistake:** Switch the branch to `develop` before committing, or prune the unused worktree and create a fresh one from `develop`.
