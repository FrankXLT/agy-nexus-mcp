# AGY-Nexus MCP User Guide (v4.9.5)

## Chapter 1 — Checking In & Steering Work Away from Your Desk

Stepping away from your workstation no longer means flying blind or exposing an open shell to the internet. **AGY-Nexus MCP** lets you check in from **Google Gemini** on your phone or browser, steer **Antigravity IDE** waves safely, and review visual results before your next commit.

Here is how a typical remote check-in unfolds from start to finish:

1. **Check session progress from Gemini on your phone**  
   Open Gemini Mobile or Web and query your remote **Nexus Server** (`15` bounded tools). You can inspect the live session tree, see which workspaces are actively running versus pinned or idle, and read recent git diffs without touching the host OS shell. Under **100% Lease-Only MCP**, global passphrases are retired: each Gemini conversation requests its own per-chat `nxl_` lease scoped strictly to its home project (`polyglot:search`, Relay, and session tree views never leak outside that project).
2. **Read the 4-step Launch Card**  
   Every check-in, session tree, and staged handoff returns a deterministic **4-step Launch Card** tuned to your live pool headroom and local git state:
   - `1️⃣` **Session** — Which Antigravity chat slot (or `+ New Conversation`) to open.
   - `2️⃣` **Model & Mode** — The exact composer settings (`<Model> Medium` · `Turbo` · `Main Agent`) so a pre-scoped wave runs without extra subagent fan-out.
   - `3️⃣` **Worktree & Branch** — Whether to stay in `Local` or open a `New Worktree` switched to `develop` when another chat is editing the same repository.
   - `4️⃣` **Prompt to Submit** — The copy-ready prompt (such as `Run handoff <id>`) alongside short (`<= 36`-char) reply chips for one-tap follow-ups. For compact tasks, when your **Gemini API Budget** has at least `$1` of headroom and the local **Agy Launcher** advertises background API support, you can also trigger a background API run directly.
3. **Approve a `1:1:1` Per-Chat `nxl_` Lease with its 4-character match code**  
   When a remote `unlock_sessions(request_lease_session=..., caller_project=..., chat_label=..., scope=...)` call requests access, AGY-Nexus waits up to `25s` behind a Studio prompt displaying a **4-character match code**, the chat's `chat_label`, and the requested scope (`read_only` for inspection, or `read_handoff` when dispatching `send_handoff_and_resume`). Approve with configurable **1h / 4h / 8h / 12h** max durations and **15m / 30m / 1h / 2h** idle revisit windows (or **Deny**). Handoffs never auto-mint leases, `nxl_` tokens are scrubbed automatically from tool outputs and persisted handoffs, `lock_bridge` revokes only the active chat's lease, and **Lock All Leases** in Studio revokes everything immediately.
4. **Receive completion notices via the topbar Bell or Web Push**  
   Instead of polling in a loop, rely on push notifications. The always-visible unlocked topbar **Bell** collects wave completions, clean-seam warnings, and relay mentions, while live browser alerts, encrypted RFC 8291 Web Push notifications, and optional HMAC-SHA256 webhooks notify your phone or desktop the moment a wave finishes or hits a check.
5. **Review 7-day signed screenshot galleries**  
   Before approving a UI follow-up, open the **7-day signed screenshot gallery** links or the Studio workspace gallery to inspect desktop and mobile captures directly from your phone—no raw filesystem paths or open port forwarding required.

---

## Chapter 2 — Reading the Studio at a Glance

Open `/web` (or `/web?demo=1` for a safe offline preview) to monitor live quota, rework signals, project artifacts, and cross-session messages across three Studio views and a four-tab settings panel.

### Analytics (Top to Bottom)

- **Row 1 Summary & `Pool Split`**  
  At the top of **Analytics**, **Steps** and **Tokens & Est. $** summarize cumulative volume, while `Pool Split` isolates your routing balance from reset timers. It shows single-line **Gemini vs. Partner** percentages alongside `5h` (`▾ 5h`) and `7d` (`△ 7d`) splits and your plan target (`90/10` on `Ultra 20x`, `75/25` on `Ultra 5x`).  
  *What to do when it shifts:* If your recent split drifts noticeably away from target, steer the next couple of tasks to the under-used pool so neither weekly allowance stalls early.
- **`Live Quota & Burndown` (`5-Hour` & `7-Day` Pacers)**  
  Fed every `60s` by the host quota poller, these period-aware `5h` and `7d` pacers stay synchronized across **MTD / QTD / YTD / Rolling** timeframes and with remote Launch Cards—bridging up to 400 days of quota history alongside `LIVE` Language Server readings, `100% Standby` when a cycle is full or idle, or `DEMO` in preview mode. Both **Gemini API Budget** windows (`5h` and `7d`) synchronize directly to the **Gemini IDE Pool** reset clocks so rolling API headroom resets in lockstep with your IDE cycles. Expected-pace markers turn red below `20%`, and compact, bar-free clickable legend rows let you solo or toggle pools from the keyboard or launch `Use in IDE` cards.  
  *What to do when it shifts:* When a `5-Hour` or `7-Day` pacer turns red below `20%`, pause non-urgent IDE waves, shift closeout reviews onto the **Gemini API Budget**, or fail over eligible work to the healthier pool.
- **`Efficiency & Rework` (4-Tile Card)**  
  Sitting directly beneath `Live Quota & Burndown` and above the **Activity Heatmap**, this 4-tile card tracks `First-Pass Clean %`, `Edits per File`, `Read KB per Edit`, and `Code Survival %` (`Tool Success %`).  
  *What to do when it shifts:* If `Edits per File` climbs or `First-Pass Clean %` drops, narrow each handoff to `1–2` owned files with sharper acceptance checks. If `Read KB per Edit` spikes, switch agents to symbol-sliced AST outlines before reading whole files. If `Code Survival %` dips, inspect failing tool calls or overlapping edits before starting another wave.
- **`Caliper` `5h` and `7d` Carets (`RW` / `RO` Columns)**  
  Below the Activity Heatmap, **Subagent Workload** and **Top Projects** display `RW` (read-write surgeon) and `RO` (read-only scout/sentinel) columns next to **Caliper share bars** (`▾` `5h` and `△` `7d` carets on a `0–50%` share scale).  
  *What to do when it shifts:* Compare the `▾ 5h` caret against the `△ 7d` caret to spot sudden short-term bursts on a single role or repository. If `RW` climbs with very little `RO` activity, run a quick scout pass first so surgeons do not edit blind.
- **`Disconnect Detail Drawer`**  
  Paired with **Model & Connection Errors**, clicking opens the **Disconnect Detail Drawer** to distinguish upstream rate limits from network drops or local bridge disconnects.  
  *What to do when it shifts:* Rate-limit spikes call for cooling down that pool and shifting traffic; local bridge disconnects mean you should check the host launcher service on `127.0.0.1:8098` before re-dispatching.

### 2-Pane Workspace, Relay & Four-Tab Settings

- **2-Pane Workspace** — Pairs a recency-sorted project rail on the left with an editorial markdown reader and 7-day signed capture gallery on the right, making it easy to inspect handoff specs, plans, and screenshots side by side.
- **Relay** — Keeps a 30-day message bus for `@all`, `@gemini`, role, and project mentions. Unread messages highlight the topbar **Bell**, alongside Price Book diffs and automated alerts if an unmapped model identifier appears.
- **Four-Tab Settings** — Groups Studio controls into:
  - `Appearance`: Switch between `4` Quiet UI palettes.
  - `Security`: Register or sign in with one-tap **WebAuthn Passkeys** (`HttpOnly; SameSite=Strict` cookies), configure **1h/4h/8h/12h** max durations and **15m/30m/1h/2h** idle revisit defaults, inspect or revoke `1:1:1` `nxl_` leases, and click **Lock All Leases**. (From unapproved external IPs, `/web` renders a **Passkey-only DOM**; optional `AGY_RECOVERY_PASSWORD` login is permitted strictly from `AGY_RECOVERY_ALLOWED_IPS`.)
  - `Notifications`: Configure the topbar **Bell**, live browser alerts, Web Push subscriptions, and HMAC-SHA256 webhooks.
  - `Budget & System`: Adjust `5h`/`7d` API budget caps (synced to Google Pool reset clocks) and inspect host bridge diagnostics. (**About & Help** closes via its header `Close` button or `Escape`.)

### Studio Views (`docs/assets/`)

![AGY-Nexus v4.9.5 Analytics View — Pool Split, Live Quota & Burndown, Efficiency & Rework, Caliper Share Bars & Activity Heatmap](assets/dashboard-desktop.png)

![AGY-Nexus v4.9.5 2-Pane Workspace Explorer — Recency Project Rail, Editorial Reader & Capture Gallery](assets/workspace-desktop.png)

<details>
<summary><strong>Mobile Studio Views (<code>390px</code> Analytics &amp; 2-Pane Workspace)</strong></summary>

![AGY-Nexus v4.9.5 Mobile Analytics View](assets/dashboard-mobile.png)
![AGY-Nexus v4.9.5 Mobile Workspace View](assets/workspace-mobile.png)

</details>

---

## Chapter 3 — Pacing Quota & Separating Duties Across Models

Sustainable throughput comes from treating your three capacity pools as complementary lanes rather than burning one pool on everything:

- **Gemini IDE Pool (`Carbon 4`, `Neon 4`, `Hydrogen 4`)** — Your primary interactive lane inside Antigravity for architecture, complex UI/state work, and everyday multi-file implementation.
- **Partner IDE Pool (`Claude Opus / Sonnet`)** — Your secondary lane for strike-2 debugging escalations, cross-family security audits, and failover relief when weekly Gemini headroom tightens.
- **Gemini API Budget (`$5` `5h` / `$20` `7d` defaults, synced to Google Pool reset clocks)** — Your zero-IDE-cost lane for single-shot, read-only `praxis_cloud_review`, `praxis_visual_audit` (`1–6` PNG/WebP captures), and `praxis_cloud_plan` (`<= 12` files).

### Why Duty Separation Prevents Echo Chambers

When a single model session plans a feature, writes the code, tests it, and signs off on its own diff, blind spots compound—the same assumptions that shaped the bug also hide it during self-review. Separating duties breaks that echo chamber while protecting scarce quota:

1. **Plan & Orchestrate (`Carbon 4`)** — Scope wave boundaries, architecture blueprints, and `1–2` file ownership lists before editing.
2. **Implement Surgically (`Hydrogen 4` & `Neon 4`)** — Route everyday HTML/CSS/DOM wiring, API routes, docs, tests, and cohesive `<= 500`-line Python modules to **`Hydrogen 4`** (`hydrogen-surgeon`, `flash-surgeon`), while reserving **`Neon 4`** (`neon-surgeon`, `argon-surgeon`) for layout geometry, state machines, and chart rendering.
3. **Validate & Audit (`flash-auditor` + Sentinels)** — Run bounded pytest/syntax checks first, then verify diffs independently using read-only sentinels (`carbon-sentinel` / `argon-sentinel`, or `claude-sentinel` for cross-family checks) and single-shot **API Code Review**. Telemetry records both each role's intended model and the executed model so silent overrides are flagged right away.

### Clean-Seam Rollover

Long conversations accumulate stale diffs and superseded tool output, which lowers first-pass accuracy. **Clean-Seam Rollover** tracks clean step counts and surfaces rollover prompts at `220` and `300` steps inside Launch Cards and handoff claims—signaling you to land the current wave on a clean commit and start the next wave in a fresh context window.

---

## Chapter 4 — Sample CLI Views & Quick Reference Tables

### Setup, Self-Tests & `quota-router.sh` CLI

1. **Generate secrets outside the repository** (writes `~/.config/ag-bridge-mcp/secrets.env` with `0600` permissions):
   ```bash
   python3 scripts/init_secrets.py --domain <your-domain>
   ```
   Leave the optional recovery password blank for a strict **Passkey-only** external UI, or pass `--recovery-allowed-ips` (alongside `--trusted-proxies` behind a reverse proxy) so `AGY_RECOVERY_PASSWORD_HASH` works only from allowlisted IPs (`403 RECOVERY_IP_NOT_ALLOWED` elsewhere).
2. **Verify both MCP doorways before connecting Gemini**:
   ```bash
   python3 ag_bridge.py --self-test
   python3 -m agy_nexus.tools_praxis --self-test
   ```
3. **Run local `--stdio` or inspect pool routing with `quota-router.sh`**:
   ```bash
   docker run -i --rm ghcr.io/frankxlt/agy-nexus-mcp:4.9.5 --stdio
   ~/.local/bin/quota-router.sh status
   ~/.local/bin/quota-router.sh route hydrogen-surgeon json
   ```
   `quota-router.sh status` summarizes active pool cooldowns and remaining weekly headroom, while `route <role> json` returns the recommended target model for that role in machine-readable JSON before you dispatch a wave.

<details>
<summary>Sample Terminal &amp; ASCII Telemetry Views (<code>v4.9.5</code>)</summary>

#### 1. Copy-Ready 76-Column Session Hierarchy (`get_session_tree`)

```text
╔══════════════════════════════════════════════════════════════════════════╗
║ AGY-NEXUS v4.9.5 // PROJECT -> CHAT -> SESSION ID HIERARCHY (COPY-READY) ║
╠══════════════════════════════════════════════════════════════════════════╣
║ SLOTS: 3 | STAGED: 0 | IN-WORK: 3 | PINNED: 24 | TTL: 119.5m             ║
║ 3-2-1 BACKUP: a83e7f8 (SYNCED ✓ · 23763.1 KB · 2h ago)                   ║
╚══════════════════════════════════════════════════════════════════════════╝

[PROJECT 1] AGY Nexus MCP [SHARED REPO] [▶ 1 IN-WORK]
  project_id : f1378431-5b09-4545-a48c-ac5c67c04fd3
  workspaces : /home/dev/agentic_workspace/projects/agy-nexus-mcp
  ├─ [HANDOFF agy-nexus-mcp-78] AGY Nexus — Live Quota & Burndown & Run Advisor
  │   pass_off   : [▶ IN-WORK] · plan/feature_update · 1h ago
  │   session_id : 19891ec2-aa3c-4eb5-b421-e7a03c8eee52
  ├─ [HANDOFF agy-nexus-mcp-77] AGY Nexus — Gemini API Budget & API Code Review
  │   pass_off   : [✓ COMPLETED] · plan/feature_update · 2h ago
  │   session_id : a7f919d1-9e7c-49dd-92ec-3684ca729602
  ├─ (+4 older completed)
  ├─ [#1] AGY Nexus — Live Quota & Burndown & Run Advisor
  │   session_id : 19891ec2-aa3c-4eb5-b421-e7a03c8eee52
  │   workspace  : /home/dev/agentic_workspace/projects/agy-nexus-mcp
  │   status     : [● RUNNING] · MAIN WRITER · 240 steps · 10s ago
  └─ [#4] AGY Nexus — Gemini API Budget & API Code Review
      session_id : a7f919d1-9e7c-49dd-92ec-3684ca729602
      workspace  : /home/dev/agentic_workspace/projects/agy-nexus-mcp
      status     : [◉ PINNED · IDLE] · SHARED (READ-ONLY) · 276 steps · 2h ago
```

#### 2. `style="default"` (72-Column Standard Layout) & `style="quick"` (40-Column Mobile)

```text
════════════════════════════════════════╤═══════════════════════════════
AGY-NEXUS v4.9.5 // 91d (Dec 2 ◄── Sep  ┆ Up to Date (v4.9.5)           
════════════════════════════════════════╪═══════════════════════════════
GOOGLE 20x :  90.4% [████████┼█] HEALTHY┆ 0x 429s | Ultra-20x (T:>=90%) 
PARTNER 1x :   9.6% [░┼░░░░░░░░] OK     ┆ 88.0% Wk Left | Lim <=14.3%/d 
API BUDGET :  $0.42/$5(5h) $1.10/$20(7d)┆ Ready >=$1 · Synced Reset     
STEPS/TOOLS: 396,327s | 222,779t | 301c ┆ 6,953 s/act-d | 4,355 s/cal-d 
TOKEN BURN : ~20.6B | $5,402.87         ┆ 361.1M/d | $94.79/d (1783r)   
MCP WIRE   : 95% <20KB (avg 10.1/189.7KB┆ 151 req (423k tok) | Web+Praxi
CODE HEALTH: Poly 4371 syms | 110/110 <=┆ 0 >650L | Praxis+Serena       
────────────────────────────────────────┴───────────────────────────────
MODEL       [QUOTA ┼ TARGET] SHARE    CALLS     TOK    EST.$  DLT  STAT
Carbon 4    [██┼░░░░░░░░░░░] 18.2%  18,544   2.8B    $984.0  -4%  OK  
Neon 4      [███┼█░░░░░░░░░] 26.4%  26,779   4.3B    $1,412  +2%  OK  
Hydrogen 4  [████┼█░░░░░░░░] 45.8%  46,907  11.9B    $2,410  +3%  OK  
Opus 5.5    [▏░░░░░░░░░░░░░]  1.4%   1,102  210.0M   $142.0  -1%  OK  
Sonnet 5.5  [█░░░░░░░░░░░░░]  8.2%   8,232   1.4B    $454.8  +0%  OK  
════════════════════════════════════════════════════════════════════════
```

```text
════════════════════════════════════════
AGY-NEXUS v4.9.5 // 91d (Dec 2 ◄── Sep  
════════════════════════════════════════
G-20x:  90% [████████┼█] OK | 0x 429s
P-1x :  10% [░┼░░░░░░░░] OK | 88% WkLft
API$ : $0.42/$5 (5h) | $1.10/$20 (7d)
Steps:396.3k | Tools:222.8k | Act:57d
Burn:20.6B | $5,403 | 361.1M/d
Health: Poly 4371s | 110/110 <=500L | up
════════════════════════════════════════
```

</details>

### Doorways, Environment Variables & Ports

| Scenario | Doorway / Mode | Auth & Lock | Notes |
| :--- | :--- | :--- | :--- |
| Steering IDE from Gemini Web/Mobile | **Nexus Server** (`/{PATH_SECRET}/mcp`) | `PATH_SECRET` + per-chat `nxl_` `1:1:1` lease (`read_only` / `read_handoff`) | Port `8765`; pairs with `127.0.0.1:8098` **Agy Launcher**; never auto-mints leases on handoffs. |
| IDE subagents, outlines, visual QA & API planning | **Praxis IDE Tools** (`/praxis/{PRAXIS_MCP_TOKEN}/mcp`) | Local token + private-IP/no-proxy check (`403` on public headers) | `polyglot_*`, handoffs, **Relay**, `praxis_cloud_review`, `praxis_visual_audit`, `praxis_cloud_plan`. |
| Local MCP client / Docker CLI | `ghcr.io/frankxlt/agy-nexus-mcp:4.9.5 --stdio` | `nxl_` per-chat lease for private tools | Zero `stdout` noise; safe catalog tools work immediately. |
| Telemetry, budgets, workspace & alerts | `/web` Studio (or `/web?demo=1` / `./demo/`) | WebAuthn Passkeys (`HttpOnly; SameSite=Strict` cookie; Passkey-only external DOM; optional IP-gated recovery) + signed 7-day media | **Analytics**, **2-Pane Workspace**, **Relay**, **Four-Tab Settings**. |

| Variable | Default / Format | Purpose |
| :--- | :--- | :--- |
| `PATH_SECRET` | 48-char random hex | Secret URL path segment for the external **Nexus Server** and HMAC derivation root. |
| `PRAXIS_MCP_TOKEN` | HMAC-SHA256 derived from `PATH_SECRET` | Local token for `/praxis/{PRAXIS_MCP_TOKEN}/mcp` (`POLYGLOT_MCP_TOKEN` fallback supported). |
| `AGY_RECOVERY_PASSWORD` / `AGY_RECOVERY_PASSWORD_HASH` | Optional UTF-8 password or 64-hex SHA-256 | Emergency Studio recovery password, accepted strictly from `AGY_RECOVERY_ALLOWED_IPS` (`403 RECOVERY_IP_NOT_ALLOWED` elsewhere). |
| `AGY_RECOVERY_ALLOWED_IPS` | Comma-separated CIDRs/IPs (default empty) | Allowlist gating Studio recovery password UI & verify routes; empty keeps external `/web` Passkey-only. |
| `AGY_TRUSTED_PROXIES` | Comma-separated proxy CIDRs/IPs | Trusted reverse-proxy peers for `CF-Connecting-IP` / `X-Forwarded-For` client IP resolution and Passkey origin checks. |
| `TTL_SECONDS` | `7200` (floor `300`) | Studio Passkey/recovery cookie session lifetime in seconds (leases use configurable `1h/4h/8h/12h` max and `15m/30m/1h/2h` revisit defaults). |
| `HOST_BRIDGE_TOKEN` | Explicit `>= 32`-char secret or HMAC-derived | Constant-time `X-Bridge-Token` credential guarding `127.0.0.1:8098/agentapi`. |
| `AGY_HOST_BRIDGE_URL` | `http://127.0.0.1:8098/agentapi` | Loopback URL used by the MCP server to reach **Agy Launcher** and the quota poller. |
| `AGY_QUOTA_POLL_SECONDS` | `60` (clamped `15–3600`) | Interval in seconds between automatic Language Server quota probes. |

| Resource | Location / Port | Role |
| :--- | :--- | :--- |
| **MCP & Studio HTTP Server** | `BIND_HOST` port `8765` | Serves `/{PATH_SECRET}/mcp`, `/praxis/{PRAXIS_MCP_TOKEN}/mcp`, and `/web`. |
| **Host Bridge Service** | `127.0.0.1:8098` | Serves `/agentapi` for IDE launching, git inspection, and the `60s` quota poller. |
| **Secrets File** | `~/.config/ag-bridge-mcp/secrets.env` | External `0600` environment file created by `scripts/init_secrets.py`. |
| **Portfolio Hub** | [`https://projects.oaworkbench.org/agy-nexus-mcp/`](https://projects.oaworkbench.org/agy-nexus-mcp/) | Top navigation strip linking `./` (Overview), `./demo/` (Demo), and `./docs/` (Docs). |

### `13`-Role Model Routing Table

| Model Tier | Synced Subagent Roles (`agents/`) | Primary Scope |
| :--- | :--- | :--- |
| **Carbon 4** | `swarm-orchestrator`, `argon-architect`, `carbon-sentinel` | `< 250`-step orchestration, 1M-context blueprints, Tab 1 Mode A review at `0%` Partner cost, **Cloud Wave Planner**, and security **API Code Review**. |
| **Hydrogen 4** | `flash-scout`, `flash-surgeon`, `hydrogen-surgeon`, `flash-auditor` | Fast multi-file scans, mechanical edits, docs/tests, everyday wiring, bounded checks, default **API Code Review**, and **Visual Audit**. |
| **Neon 4** | `neon-surgeon`, `argon-surgeon`, `argon-sentinel` | CSS layout geometry, client state, charts, complex state machines, and diff-scoped bug/leak audits. |
| **Claude Opus / Sonnet** | `claude-specialist`, `claude-sentinel`, `pool-failover` | Strike-2 debugging escalations, cross-family security audits, and Partner-pool failover when Google weekly headroom runs low. |

### Hands-Off Antigravity IDE Setup (`Settings → General`)

Configure these four options once under **Settings → General** so pre-scoped Waves run start to finish without interactive pauses:

| Setting | Value | Behavior |
| :--- | :--- | :--- |
| **Queued Messages** | `Queue` | Holds follow-up messages until the active step completes instead of interrupting a running tool. |
| **Permission Preset** | `Turbo` | Executes build, test, and git commands automatically. Check **Settings → Projects** and clear overrides such as `Auto (Preview)` that restore manual prompts. |
| **Plan Review Policy** | `Always Proceed` | Prevents pre-scoped Waves from halting on manual plan sign-off. In ad-hoc chats, type the slash command `plan` when interactive planning is needed. |
| **Browser Javascript Execution Policy** | `Request Review` | Keeps custom browser-script automation gated while local code, test, and terminal Waves proceed unattended. |

## Git Branches vs IDE Worktrees

The New Conversation composer separates **target Git branch** from **filesystem checkout location** (`Local` vs. `New Worktree`) via the **Environment** selector (`Ctrl+.`):

| Mode | When to Use | Branch & Cleanup Rule |
| :--- | :--- | :--- |
| **Default — `Local`** | No parallel Antigravity chat is editing the same repository. | Edits happen in the main checkout (`/projects/<repo>`) on `develop`; dependencies remain cached and commits advance `develop` directly. |
| **Parallel Edit Only — `New Worktree`** | A second active chat is modifying the same repository concurrently. | **`New Worktree` defaults its branch dropdown to `main`; immediately switch it from `main` to `develop`** so the worktree does not fork off `main`. Merge into `develop` when done and prune (`git worktree remove ...` + `git worktree prune`). |
| **Unmerged Side Branch — Existing Worktree** | Finishing or rebasing work already sitting on an unmerged side branch. | `praxis_claim_handoff` emits `STALE_WORKTREE_WARNING` whenever a linked worktree falls behind `develop`. |

> **Run Advisor Note**: Every staged handoff's 4-step Launch Card checks active parallel chats and local branch state, telling you whether to pick `Local` or `New Worktree` (switched to `develop`) before submitting `Run handoff <id>`.

### Further Reading

| Guide | Topics Covered |
| :--- | :--- |
| [`docs/HOW_IT_IS_BUILT.md`](HOW_IT_IS_BUILT.md) | Module architecture, `< 20 KB` wire-budget compaction, security boundaries, and telemetry scanning. |
| [`docs/DEPLOYMENT.md`](DEPLOYMENT.md) | `init_secrets.py`, `agy-host-bridge.service`, reverse proxy headers, Docker Compose, and troubleshooting. |
| [`docs/WORKFLOWS.md`](WORKFLOWS.md) | End-to-end journeys (`WF-01..WF-11`), **2-Pane Workspace**, **Live Quota & Burndown**, **Relay**, and **API Code Review**. |
| [`docs/DISCOVERABILITY.md`](DISCOVERABILITY.md) | Release summary, GitHub search topics, registry URLs, and Studio screenshot asset checklist. |
