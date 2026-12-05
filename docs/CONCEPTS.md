# Use Cases & Core Concepts

**AGY-Nexus MCP** (`v4.9.7`) is a remote observation gallery and quota-aware coordinator for **Antigravity IDE**. It lets you check live coding progress from **Google Gemini** on your phone or browser, balance weekly reasoning headroom across pools, offload independent code reviews onto metered API budget, and dispatch bounded work waves without exposing a host shell to the internet.

---

## Mobile Build Check-Ins

Stepping away during a multi-minute build or refactor usually forces an uncomfortable compromise: leave the session unmonitored or expose SSH and open terminal ports over the network.

With **AGY-Nexus MCP**, remote check-ins stay strictly read-and-dispatch:

1. **Inspect live status from Gemini Mobile or Web**
   - Query the **Nexus Server** (`15` bounded remote tools) to inspect the active session tree (`get_session_tree`), see which workspaces are actively running versus pinned or idle, and read targeted symbol slices or recent diffs (`ask_workspace_readonly`, `inspect_git_diff`).
   - Open 7-day signed screenshot galleries (`inspect_visual_artifacts`) directly from your phone without raw filesystem paths or open port forwarding.

2. **Read the deterministic 4-step Launch Card:**
   Every check-in, session tree, and staged handoff returns a **4-step Launch Card** tuned to live pool headroom and local git state:
   - `Step 1` **Session** — Which Antigravity chat slot (or `+ New Conversation`) to open.
   - `Step 2` **Model & Mode** — Exact composer settings (`<Model> Medium` · `Turbo` · `Main Agent`) so a pre-scoped wave stays inside one clean context window.
   - `Step 3` **Worktree & Branch** — Whether to stay in `Local` or open a `New Worktree` switched to `develop` when another chat edits the same repository.
   - `Step 4` **Prompt to Submit** — Copy-ready prompt (`Run handoff <id>`) alongside short (`<= 36`-char) reply chips for one-tap follow-ups.

3. **Gate every remote chat with a `1:1:1` lease**
   - Each Gemini conversation requests its own per-chat `nxl_` lease (`unlock_sessions`) scoped strictly to one home project and approved via a 4-character match code in **Overwatch Studio**.
   - Read-only inspection uses `read_only`; staging a new wave requires `read_handoff`.

4. **Receive push alerts instead of polling**
   - Rather than polling in a loop, rely on **Selective Relay** and push delivery.
   - The always-visible topbar **Bell** collects wave completions and clean-seam warnings while browser alerts, encrypted RFC 8291 Web Push notifications, and optional signed webhooks notify your phone the moment a wave finishes.

| Surface | Auth Gate | What You Can Do |
| :--- | :--- | :--- |
| **Google Gemini (`/{PATH_SECRET}/mcp`)** | `PATH_SECRET` + per-chat `nxl_` lease | Inspect session trees, diffs, symbol slices, galleries, Relay, and stage waves. |
| **Overwatch Studio (`/web`)** | WebAuthn Passkeys (`HttpOnly` cookies) | Approve 4-char leases, monitor `5h`/`7d` quota, browse workspaces, manage Relay & push. |
| **Antigravity IDE (`/praxis/`)** | Private LAN/loopback + `PRAXIS_MCP_TOKEN` | Claim `<repo-slug>-NN` handoffs, run AST outlines, and call API code review/audit/plan. |

---

## Pacing 5h and 7d Quota Pools

Interactive coding models operate under two overlapping clocks: a rolling **5-hour (`5h`) burst window** and a **7-day (`7d`) weekly pool** across **Google `20x`** (**Gemini IDE Pool**) and **Partner `1x`** (**Partner IDE Pool**). Burning one pool continuously can trigger `429` cooldowns mid-week while other capacity sits unused.

| Capacity Pool | Included Models & Roles | Reset Clocks & Role |
| :--- | :--- | :--- |
| **Gemini IDE Pool (`20x`)** | `Carbon 4`, `Neon 4`, `Hydrogen 4` | Primary interactive lane (`90%` target share on `Ultra 20x`, `75%` on `Ultra 5x`) across `5h` and `7d` windows. |
| **Partner IDE Pool (`1x`)** | `Claude Opus`, `Claude Sonnet` | Secondary lane (`10%` target share on `Ultra 20x`) for Strike-2 debugging escalations, cross-family audits, and failover relief. |
| **Gemini API Budget** | `praxis_cloud_review`, `praxis_visual_audit`, `praxis_cloud_plan` | Metered `$5` `5h` / `$20` `7d` default caps synced directly to **Gemini IDE Pool** reset clocks; `0` IDE pool cost. |

AGY-Nexus keeps pacing visible before rate limits strike:

- **60-Second Live Quota Polling** — The local Host Companion (`:8098`) probes the Antigravity Language Server every `60s` so **Overwatch Studio** and remote Launch Cards show live `5h` and `7d` headroom (`LIVE`, `100% Standby`, or `DEMO`) bridged with up to 400 days of quota history.
- **Pool Split vs. Reset Timers** — Studio's **Analytics** view separates your routing mix (**Gemini vs. Partner** `5h` and `7d` percentages against your plan target) from countdown timers so routing drift stands out immediately.
- **Early Low-Headroom Alerts** — When a `5-Hour` or `7-Day` pacer drops below `20%`, expected-pace markers turn red, signaling you to pause non-urgent IDE waves, shift closeout reviews onto **Gemini API Budget**, or route eligible tasks to the healthier pool.

---

## Zero-Pool API & Dual Reviews

When the same conversation that drafted a change also tests and signs off on it, blind spots compound and weekly Partner `1x` quota drains needlessly. AGY-Nexus breaks that echo chamber with two zero-Partner-cost review lanes:

- **Single-Shot Gemini API Reviews (`0` IDE Pool Cost)**
  - From the local IDE doorway (`/praxis/`), run read-only `praxis_cloud_review`, `praxis_visual_audit` (`1–6` PNG/WebP captures), or `praxis_cloud_plan` (`<= 12` files) against your metered **Gemini API Budget**.
  - Compact tasks can also trigger a direct background API run from Launch Cards whenever **Gemini API Budget** has at least `$1` of headroom.

- **Tab 1 Intra-Pool Dual-Review (`0%` Partner Quota)**
  - Separate planning, surgical implementation, and verification across Gemini tiers: scope waves on `Carbon 4`, route everyday implementation and bounded test checks to `Hydrogen 4` (`hydrogen-surgeon`, `flash-auditor`) or UI geometry to `Neon 4` (`neon-surgeon`), and audit diffs independently with read-only `carbon-sentinel` (`0%` Partner usage).
  - Reserve **Partner IDE Pool** (`Claude Opus` / `Claude Sonnet`) for true Strike-2 escalations or cross-family security audits.

- **Efficiency & Rework Guardrails**
  - Studio tracks `First-Pass Clean %`, `Edits per File`, `Read KB per Edit`, and `Code Survival %` directly above `RW` / `RO` **Caliper share bars** (`▾ 5h` and `△ 7d` carets).
  - When `RW` climbs without a preceding read-only scout pass, or `Read KB per Edit` spikes, switch agents to symbol-sliced AST outlines before reading whole files.

---

## Isolated 1:1:1 Project Lanes

Running two tasks in the same checkout—or letting one chat wander across multiple repositories—causes overlapping edits, stale diffs, and mixed context. AGY-Nexus enforces **Single-Lane Hygiene (`1:1:1`)** across remote and local sessions:

- **One Chat, One Repo, One Lane**
  Every `nxl_` lease binds one client chat (`chat_label`), one target repository, and one active workspace slot. Symbol searches, Relay messages, and session trees never leak outside that home project.

- **Branches vs. Linked Worktrees**
  When no other chat is editing a repository, work proceeds directly in `Local` on `develop`. When a second active chat edits the same repo concurrently, Launch Cards advise opening a `New Worktree` switched immediately from `main` to `develop` so both lanes run in parallel without file collisions.

| Checkout Mode | When to Use | Branch Discipline |
| :--- | :--- | :--- |
| **`Local` (Default)** | Only one active chat is working in the repository. | Edit directly in the main checkout on `develop` with cached dependencies. |
| **`New Worktree`** | A second active chat edits the same repository simultaneously. | Switch the worktree branch dropdown from `main` to `develop` immediately before submitting. |
| **Existing Worktree** | Finishing or rebasing an unmerged side branch. | `praxis_claim_handoff` emits `STALE_WORKTREE_WARNING` when a linked worktree trails `develop`. |

- **Clean-Seam Rollover**
  Long conversations accumulate superseded diffs and lower first-pass accuracy. At `220` and `300` clean steps, handoff claims and Launch Cards prompt you to land the current wave on a clean commit and continue in a fresh conversation window.

- **Safe Handoff Default (`resume_headless=False`)**
  By default, `send_handoff_and_resume` stages `<repo-slug>-NN` tickets rather than waking an unattended headless session, so you can open the advised lane in Antigravity IDE and submit `Run handoff <id>` deliberately.

---

## Common Terms

Across the MCP tools, Studio views, and guides, AGY-Nexus uses eight core concepts:

- **Per-Chat Lease (`nxl_`)**
  Mandatory per-conversation capability token scoped to one home project and `read_only` or `read_handoff` permission. Approved in Studio via a 4-character match code (`1h / 4h / 8h / 12h` max duration; `15m / 30m / 1h / 2h` idle revisit), with `Lock All Leases` for instant revocation. Outbound tool results and handoffs automatically scrub `nxl_` tokens.

- **Overwatch Studio**
  The zero-CDN `/web` web application (and `/web?demo=1` offline preview) protected by WebAuthn Passkeys and optional IP-gated recovery. Combines **Analytics**, **2-Pane Workspace**, **Relay**, 7-day signed capture galleries, and **Four-Tab Settings**.

- **Two Doorways (`/mcp` vs `/praxis/`)**
  Separates the remote **Nexus Server** (`/{PATH_SECRET}/mcp`, `15` bounded read-and-dispatch tools) from local **Praxis IDE Tools** (`/praxis/{PRAXIS_MCP_TOKEN}/mcp`, `13` symbol-slice, handoff, Relay, and API review tools that return `403` on proxied or non-private requests).

- **Handoff & Background Wave**
  A numbered `<repo-slug>-NN` work package paired with a deterministic **4-step Launch Card** (`Session`, `Model & Mode`, `Worktree & Branch`, `Prompt to Submit`). Staged handoffs wait for `Run handoff <id>` inside Antigravity IDE; compact tasks can also launch background API runs when Gemini API Budget has at least `$1` of headroom.

- **Selective Relay**
  Persistent 30-day workspace message bus for `@all`, `@gemini`, role, and project mentions. Surfaces unread notices on the topbar **Bell**, live browser alerts, RFC 8291 Web Push notifications, and optional signed webhooks.

- **`5h` vs `7d` Pool Windows**
  Rolling 5-hour (`5h`) burst limits and 7-day (`7d`) weekly allowances tracked across **Gemini IDE Pool**, **Partner IDE Pool**, and two-window **Gemini API Budget** (synced directly to Google Pool reset clocks).

- **Single-Lane Hygiene (`1:1:1`)**
  Keeping one remote leased chat bound to one repository and one active branch or `git worktree` so parallel waves never collide or cross-contaminate context.

- **Local Host Companion**
  The loopback-only `:8098` service (`agy-host-bridge.service` / Agy Launcher) that discovers the Antigravity Language Server, runs the `60s` quota poller, inspects git/worktree state, and triggers IDE wakeups.

---

## Next Chapters

Continue through the documentation set using the chapter links below:

- **[01 · Overview](OVERVIEW.md)** — Start with the executive overview, system capabilities, and documentation map across all eight chapters.
- **[03 · Quickstart & IDE Setup](QUICKSTART.md)** — Run the five-minute `--stdio` container, link Google Gemini, approve your first lease, and configure hands-off IDE settings.
- **[04 · Everyday Workflows](EVERYDAY_WORKFLOWS.md)** — Step-by-step developer journeys for remote check-ins, staged handoffs, API code reviews, and Relay handbacks.
- **[05 · Reading Overwatch Studio](STUDIO_TOUR.md)** — Walk through Analytics, Live Quota & Burndown, Efficiency & Rework, Caliper share bars, and the 2-Pane Workspace.
- **[06 · System Architecture & Security](ARCHITECTURE.md)** — Inspect the Two-Doorway security model, lease lifecycle, AST symbol slicing, and telemetry collectors.
- **[07 · Deployment & Reverse Proxy](DEPLOYMENT.md)** — Operator setup for `init_secrets.py`, systemd units, Docker Compose, Nginx Proxy Manager, and Cloudflare Tunnel.
- **[08 · Tools, Roles & Price Book](REFERENCE.md)** — Look up all `28` MCP tools, environment variables, ports, and the synced subagent routing table.
