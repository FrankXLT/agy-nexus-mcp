# AGY-Nexus MCP User Guide (v4.9.1)

## Chapter 1 · Engineering Motivation & Design

**AGY-Nexus MCP** is a local-first Model Context Protocol control plane that connects **Google Gemini** (mobile, web, or Tasks) to an **Antigravity IDE** coding workstation. Rather than opening an interactive shell to the public internet or burning flagship model quota on routine maintenance, the server exposes bounded inspection, handoff, and telemetry interfaces across a split-boundary architecture.

Four engineering goals govern the system in `v4.9.1`:

1. **Remote Mobile Coordination Without Breaking Host OS Isolation** — External clients interact exclusively with a `15`-tool **Nexus Server** behind an unguessable path, passphrase lock, WebAuthn Passkeys, and `1:1:1` scoped session leases, while the `13`-tool **Praxis IDE Tools** doorway enforces strict private-network and non-proxy isolation (`403` on public headers). Together they form a `28`-tool **Two-Doorway Setup**.
2. **Live Quota Visibility** — A dedicated `60s` **Host Quota Poller** (`AGY_QUOTA_POLL_SECONDS`) inside the host bridge continuously refreshes Language Server quota snapshots so `/web` **Analytics** and remote MCP launch cards report consistent `5-Hour` and `7-Day` capacity across **Gemini IDE Pool**, **Partner IDE Pool**, and **Gemini API Budget**.
3. **Zero-Flash Passkey Sessions** — A server-side **First-Frame Cookie Gate** validates `HttpOnly SameSite=Strict` Passkey session cookies during the initial HTML document response, hiding `#v9AuthOverlay` and revealing `#v9AppShell` before first paint, paired with a `v4.9.1` **Versioned Session Cache** (`nexus_stats_cache_v4.9.1:`) that purges prior-version keys automatically.
4. **Multi-Model Cost Governance** — Single-shot API review, visual audit, and wave planning tools run strictly against **Gemini API Budget** instead of IDE pools, while **Run Advisor** launch cards and **Clean-Seam Rollover** hints match each task across `13` synced subagent roles (`Hydrogen 4`, `Neon 4`, `Carbon 4`, and `Claude Opus / Sonnet`).

When you are ready for module layouts, `< 20 KB` wire-budget compaction, and security gate internals, continue to [`docs/HOW_IT_IS_BUILT.md`](HOW_IT_IS_BUILT.md).

---

## Chapter 2 · Common Terms

The project maintains consistent terminology across MCP payloads, Studio views, and **Book-Style Documentation**:

| Term | Definition |
| :--- | :--- |
| **Two-Doorway Setup** | Split architecture pairing the external `15`-tool **Nexus Server** (`/{PATH_SECRET}/mcp` or `--stdio`) with the LAN/loopback-only `13`-tool **Praxis IDE Tools** (`/praxis/{PRAXIS_MCP_TOKEN}/mcp`), totaling `28` MCP tools. |
| **Host Quota Poller** | Background daemon thread (`agy-quota-poller`) inside `host_bridge/agy_host_bridge.py` (`127.0.0.1:8098`) that probes Language Server quota on startup and every `AGY_QUOTA_POLL_SECONDS` (`60` seconds default, clamped `15–3600`). |
| **First-Frame Cookie Gate** | Server-side HTML bootstrap (`apply_html_boot_gate`) that checks the `HttpOnly SameSite=Strict` Passkey cookie before serving `/web`, injects `window.__AGY_BOOT_AUTH`, and suppresses the unlock overlay before first paint. |
| **Versioned Session Cache** | Browser `sessionStorage` stats cache in `web/v9/v9_auth_boot.js` prefixed with `nexus_stats_cache_v4.9.1:` (`60s` TTL) that purges older cache prefixes on startup and skips warm cache on hard browser reloads. |
| **Clean-Seam Rollover** | Session hygiene check that surfaces rollover prompts at `220` and `300` clean steps in **Run Advisor** launch cards and `praxis_claim_handoff` (`SESSION_SEAM_WARNING`) so new waves start in fresh context windows. |
| **Fresh Studio Captures** | Deterministic desktop (`1440px`) and mobile (`390px`) PNG captures of the Studio **Analytics** and **2-Pane Workspace** views stored under `docs/assets/`. |
| **Book-Style Documentation** | Technical manuals (`README.md`, `docs/GUIDE.md`, `docs/WORKFLOWS.md`, `docs/HOW_IT_IS_BUILT.md`, and `./docs/`) structured around engineering motivation, Common Terms, and reference tables. |

---

## Chapter 3 · Architecture, Security Locks & Telemetry Studio

### 1. Two-Doorway Setup (`28` MCP Tools) & Host Bridge

- **Nexus Server (`ag-bridge-mcp`, `15` remote tools)**: Built for Google Gemini (Mobile, Web, and Tasks) and remote MCP clients. Over HTTP it listens on `BIND_HOST` port `8765` behind a random subdomain and 48-character secret path (`https://ag-{SUBDOMAIN_HASH}.<your-domain>/{PATH_SECRET}/mcp`). Private read and handoff tools remain locked until passphrase verification or `1:1:1` `nxl_` session lease approval. For local clients (VS Code, Copilot CLI, Claude Code, or MCP Inspector), `ghcr.io/frankxlt/agy-nexus-mcp:4.9.1 --stdio` runs over standard input/output with zero `stdout` noise and no `PATH_SECRET` requirement; without `PASS_HASH`, safe catalog tools such as `list_models_and_agents` remain available while private workspace tools stay fail-closed.
- **Praxis IDE Tools (`agy-praxis-mcp`, `13` local IDE tools)**: Built for Antigravity IDE and local subagents on the same host or private LAN (`polyglot_map`, `polyglot_search`, `polyglot_outline`, `<repo-slug>-NN` handoffs, Selective **Relay** reads, `praxis_review_bundle`, `praxis_cloud_review`, `praxis_visual_audit`, and `praxis_cloud_plan`). It connects at `/praxis/{PRAXIS_MCP_TOKEN}/mcp` (with backward-compatible `/polyglot/{POLYGLOT_MCP_TOKEN}/mcp` support) or via `python3 -m agy_nexus.tools_praxis --stdio`. `PRAXIS_MCP_TOKEN` derives deterministically from `PATH_SECRET` unless overridden, and the endpoint rejects reverse-proxy headers, browser `Origin` headers, public `Host` names, and non-private client IPs with `403`.
- **Agy Launcher (`agy-host-bridge.service`)**: Listens strictly on `127.0.0.1:8098` (authenticated by `HOST_BRIDGE_TOKEN` in `X-Bridge-Token`) to wake Antigravity chat sessions, register projects, inspect host worktree state, check `background_api_run` capability, and run the `60s` **Host Quota Poller**.

### 2. Passphrase Lock, First-Frame Cookie Gate & `1:1:1` Session Leases

- **Configurable Lock Timer (`TTL_SECONDS`)**: Defaults to `7200` seconds (2 hours) when generated by `scripts/init_secrets.py`, with an enforced floor of `300` seconds (5 minutes). Setting `TTL_SECONDS=1800` inside `~/.config/ag-bridge-mcp/secrets.env` (`0600` permissions) enforces a 30-minute inactivity lock.
- **Voice-Normalized Passphrase & WebAuthn Passkeys**: Input normalization strips punctuation and ignores letter case so phone voice dictation unlocks the bridge reliably, while `/web` supports one-tap **Sign in with Passkey** (**Four-Tab Settings** → **Security**) backed by `HttpOnly SameSite=Strict` cookies and the **First-Frame Cookie Gate**.
- **Remote Lease Approval & `Lock All Leases`**: When a remote `unlock_sessions` call requests a scoped `nxl_` lease (`1:1:1` bound to one project and session), `/web` displays `#v9LeaseApprovalDialog` with a 4-character match code (`25s` timeout, `Approve 1h`/`4h`/`8h` or `Deny`). Active leases can be revoked individually or all at once via **Lock All Leases** or `lock_bridge`.

### 3. Live Quota & Burndown, Efficiency & Rework, 2-Pane Workspace, Relay & Four-Tab Settings

The `/web` Studio turns session logs and **Host Quota Poller** snapshots into three views (**Analytics**, **2-Pane Workspace**, and **Relay**) backed by the `v4.9.1` **Versioned Session Cache**:

- **Row 1 Summary & `Pool Split`**: Separates routing balance from reset timers across **Steps**, **Tokens & Est. $**, and **Pool Split**, displaying single-line Gemini vs. Partner `%`, `▾ 5h` and `△ 7d` G/P splits, and plan target guides (`90/10` on `Ultra 20x`, `75/25` on `Ultra 5x`).
- **`Live Quota & Burndown` (`5-Hour` & `7-Day` Pacers)**: Persists live Language Server snapshots (`write_if_live=True`) so Studio gauges and MCP launch cards match (`LIVE`, `100% Standby` on expired cycles, or `DEMO` in offline previews), highlights expected pacing red below `20%`, and provides keyboard-soloable footer pool bars.
- **`Efficiency & Rework` & Role-Aware `RW`/`RO` Columns**: Positioned directly below **Live Quota & Burndown** and above the **Activity Heatmap**, this 4-tile card tracks `First-Pass Clean %`, `Edits per File`, `Read KB per Edit`, and `Code Survival %` (`Tool Success %`), while **Subagent Workload** and **Top Projects** display `RW` (read-write surgeon) and `RO` (read-only scout/sentinel) columns alongside **Caliper share bars** (`▾` `5h`, `△` `7d`, `MTD SHARE · 0–50%`). **Model & Connection Errors** pairs with the interactive **Disconnect Detail Drawer** (`#v9DropsDrawer`).
- **`2-Pane Workspace` & `Relay`**: **2-Pane Workspace** pairs a recency project rail with an editorial markdown reader and 7-day signed capture gallery. **Relay** preserves a 30-day message bus (`@all`, `@gemini`, role/project mentions), surfaced through the always-visible unlocked topbar **Bell** (`#v9NoticeBtn`), live SSE alerts, RFC 8291 VAPID Web Push, HMAC-SHA256 webhooks, Price Book diffs, and unmapped `M*` alerts.
- **`Four-Tab Settings`**: Organizes controls into `Appearance` (4 Quiet UI palettes), `Security` (Passkeys, leases, session lock), `Notifications` (Bell, SSE, VAPID push, webhooks), and `Budget & System` (inline budget limits and system diagnostics), while **About & Help** closes via its header `Close` button or `Escape`.

### 4. Cost Governance, Run Advisor & `13` Synced Subagent Roles

- **Gemini API Budget & Single-Shot Praxis Cloud Tools**: Tracks rolling `5h` / `7d` / `28d` API caps (`$5` / `$20` / `$70` defaults) and offloads `praxis_cloud_review`, `praxis_visual_audit` (`1–6` PNG/WebP captures), and `praxis_cloud_plan` (`<= 12` files) onto `Hydrogen 4` or `Carbon 4` at zero IDE pool cost.
- **Run Advisor (`launch_card`) & `quota-router.sh`**: Every check-in, session tree, and handoff attaches a deterministic `recommended_setup` and 4-step **Emoji Launch Card** (`1️⃣` Session, `2️⃣` Model & Mode, `3️⃣` Worktree & Branch, `4️⃣` Prompt to Submit) plus `<= 36`-char reply chips (also accessible via `Use in IDE` in **Live Quota & Burndown**). `Start Background API Run` appears for compact tasks only when **Gemini API Budget** headroom is `>= $1` and **Agy Launcher** advertises `background_api_run`. Run `quota-router.sh status` or `quota-router.sh route <role> json` to inspect active pool cooldowns and `% left` before dispatching work.
- **Model Routing & Intended-vs-Actual Receipts (`13` synced roles)**: Telemetry records both each role's intended `targetModel` and the executed model (flagging overrides such as `Intended: Sonnet 5.5 · Ran: 84% Carbon 4 (inherited)`) and raises a 1-click GitHub issue alert if an unmapped `MODEL_PLACEHOLDER_M*` code appears.

| Model Tier | Synced Subagent Roles (`agents/`) | Primary Scope |
| :--- | :--- | :--- |
| **Carbon 4** | `swarm-orchestrator`, `argon-architect`, `carbon-sentinel` | `< 250`-step orchestration, 1M-context blueprints, Tab 1 Mode A review at `0%` Partner cost, **Cloud Wave Planner**, and security **API Code Review**. |
| **Hydrogen 4** | `flash-scout`, `flash-surgeon`, `hydrogen-surgeon`, `flash-auditor` | Fast multi-file scans, mechanical edits, docs/tests, everyday wiring, bounded checks, default **API Code Review**, and **Visual Audit**. |
| **Neon 4** | `neon-surgeon`, `argon-surgeon`, `argon-sentinel` | CSS layout geometry, client state, charts, complex state machines, and diff-scoped bug/leak audits. |
| **Claude Opus / Sonnet** | `claude-specialist`, `claude-sentinel`, `pool-failover` | Strike-2 debugging escalations, cross-family security audits, and Partner-pool failover when Google weekly quota runs low. |

---

## Chapter 4 · Configuration & Path Reference Tables

### Doorways & Connection Modes

| Scenario | Doorway / Mode | Auth & Lock | Notes |
| :--- | :--- | :--- | :--- |
| Steering IDE from Gemini Web/Mobile | **Nexus Server** (`/{PATH_SECRET}/mcp`) | `PATH_SECRET` + `PASS_HASH` / `nxl_` lease | Port `8765`; pairs with `127.0.0.1:8098` **Agy Launcher**. |
| IDE subagents, outlines, visual QA & API planning | **Praxis IDE Tools** (`/praxis/{PRAXIS_MCP_TOKEN}/mcp`) | Local token + private-IP/no-proxy check | `polyglot_*`, handoffs, **Relay**, `praxis_cloud_review`, `praxis_visual_audit`, `praxis_cloud_plan`. |
| Local MCP client / Docker CLI | `ghcr.io/frankxlt/agy-nexus-mcp:4.9.1 --stdio` | Optional `PASS_HASH` for private tools | Zero `stdout` banners; safe catalog tools work immediately. |
| Telemetry, budgets, workspace & alerts | `/web` Studio (or `./demo/` static preview) | Passphrase / Passkey (**First-Frame Cookie Gate**) + signed 7-day media | **Analytics** (`Pool Split`, `Live Quota & Burndown`, `Efficiency & Rework`), **2-Pane Workspace**, **Relay**, **Four-Tab Settings**. |

### Environment Variables

| Variable | Default / Format | Purpose |
| :--- | :--- | :--- |
| `PATH_SECRET` | 48-char random hex | Secret path segment for the external **Nexus Server** and HMAC root for derived tokens. |
| `PRAXIS_MCP_TOKEN` | HMAC-SHA256 derived from `PATH_SECRET` | Local authentication segment for `/praxis/{PRAXIS_MCP_TOKEN}/mcp` (supports `POLYGLOT_MCP_TOKEN` fallback). |
| `PASS_HASH` | SHA-256 hex digest | Normalized passphrase hash verifying `unlock_sessions` and `/web/api/auth/verify`. |
| `TTL_SECONDS` | `7200` (floor `300`; `1800` for 30-min lock) | Inactivity timeout before remote unlock tokens expire. |
| `HOST_BRIDGE_TOKEN` | Explicit `>= 32`-char secret or HMAC-derived | Constant-time `X-Bridge-Token` credential guarding `127.0.0.1:8098/agentapi`. |
| `AGY_HOST_BRIDGE_URL` | `http://127.0.0.1:8098/agentapi` | Loopback URL used by the MCP server to reach **Agy Launcher** and **Host Quota Poller**. |
| `AGY_QUOTA_POLL_SECONDS` | `60` (clamped `15–3600`) | Interval in seconds between automatic Language Server quota probes in `agy-quota-poller`. |

### Listening Ports & Key File Paths

| Resource | Location / Port | Role |
| :--- | :--- | :--- |
| **MCP & Studio HTTP Server** | `BIND_HOST` port `8765` | Serves `/{PATH_SECRET}/mcp`, `/praxis/{PRAXIS_MCP_TOKEN}/mcp`, and `/web`. |
| **Host Bridge Service** | `127.0.0.1:8098` | Serves `/agentapi` for IDE launching, git inspection, and `60s` **Host Quota Poller**. |
| **Secrets File** | `~/.config/ag-bridge-mcp/secrets.env` | External `0600` environment file created by `scripts/init_secrets.py`. |
| **Auth Boot & Cache Module** | `web/v9/v9_auth_boot.js` | Implements `v4.9.1` **Versioned Session Cache** (`nexus_stats_cache_v4.9.1:`) and early unlock form binding. |
| **First-Frame Gate Module** | `src/agy_nexus/passkey_store.py` | Implements `apply_html_boot_gate()` for zero-flash Passkey cookie boot. |
| **Host Poller Implementation** | `host_bridge/agy_host_bridge.py` | Runs `start_quota_poller_thread()` (`AGY_QUOTA_POLL_SECONDS`). |
| **Portfolio Header Switcher** | [`https://projects.oaworkbench.org/agy-nexus-mcp/`](https://projects.oaworkbench.org/agy-nexus-mcp/) | Top navigation strip linking `./` (Overview), `./demo/` (Demo), and `./docs/` (Docs), indexed with 14 registry search topics (see [`DISCOVERABILITY.md`](DISCOVERABILITY.md)). |

---

## Chapter 5 · First-Time Verification, Studio Captures & Sample Telemetry

1. **Generate secrets outside the repository** (writes `~/.config/ag-bridge-mcp/secrets.env` with `0600` permissions):
   ```bash
   python3 scripts/init_secrets.py --domain <your-domain>
   ```
   Set `TTL_SECONDS=1800` inside `~/.config/ag-bridge-mcp/secrets.env` to tighten the inactivity lock to 30 minutes (never lower than `300`).
2. **Verify both MCP doorways** before connecting Gemini:
   ```bash
   python3 ag_bridge.py --self-test
   python3 -m agy_nexus.tools_praxis --self-test
   ```
3. **Preview the dashboard without touching live data**: Open `/web?demo=1` locally or browse `./demo/` on the project site.

### Fresh Studio Captures (`docs/assets/`)

![AGY-Nexus v4.9.1 Analytics View — Pool Split, Live Quota & Burndown, Efficiency & Rework, Caliper Share Bars & Activity Heatmap](assets/dashboard-desktop.png)

![AGY-Nexus v4.9.1 2-Pane Workspace Explorer — Recency Project Rail, Editorial Reader & Capture Gallery](assets/workspace-desktop.png)

<details>
<summary><strong>Fresh Studio Captures — Mobile Views (<code>390px</code> Analytics &amp; 2-Pane Workspace)</strong></summary>

![AGY-Nexus v4.9.1 Mobile Analytics View](assets/dashboard-mobile.png)
![AGY-Nexus v4.9.1 Mobile Workspace View](assets/workspace-mobile.png)

</details>

<details>
<summary>Sample Terminal &amp; ASCII Telemetry Views (<code>v4.9.1</code>)</summary>

### 1. Copy-Ready 76-Column Session Hierarchy (`get_session_tree`)

```text
╔══════════════════════════════════════════════════════════════════════════╗
║ AGY-NEXUS v4.9.1 // PROJECT -> CHAT -> SESSION ID HIERARCHY (COPY-READY) ║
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

### 2. `style="default"` (72-Column Standard Layout) & `style="quick"` (40-Column Mobile)

```text
════════════════════════════════════════╤═══════════════════════════════
AGY-NEXUS v4.9.1 // 91d (Dec 2 ◄── Sep  ┆ Up to Date (v4.9.1)           
════════════════════════════════════════╪═══════════════════════════════
GOOGLE 20x :  90.4% [████████┼█] HEALTHY┆ 0x 429s | Ultra-20x (T:>=90%) 
PARTNER 1x :   9.6% [░┼░░░░░░░░] OK     ┆ 88.0% Wk Left | Lim <=14.3%/d 
API BUDGET :  $0.42/$5 (5h) · $1.10/$20 ┆ $1.10/$70 (28d) | Ready >=$1  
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
AGY-NEXUS v4.9.1 // 91d (Dec 2 ◄── Sep  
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

---

## Chapter 6 · Hands-Off Antigravity IDE Setup & Worktree Discipline

### Settings → General

Configure these four options once under **Settings → General** so pre-scoped Waves run start to finish without interactive pauses:

| Setting | Value | Behavior |
| :--- | :--- | :--- |
| **Queued Messages** | `Queue` | Holds follow-up messages until the active step completes instead of interrupting a running tool. |
| **Permission Preset** | `Turbo` | Executes build, test, and git commands automatically. Check **Settings → Projects** (and any project-override note under **Settings → General**) and clear overrides such as `Auto (Preview)` that restore manual prompts. |
| **Plan Review Policy** | `Always Proceed` | Prevents pre-scoped Waves from halting on manual plan sign-off. In ad-hoc chats, type the slash command `plan` when interactive planning is needed. |
| **Browser Javascript Execution Policy** | `Request Review` | Keeps custom browser-script automation gated while local code, test, and terminal Waves proceed unattended. |

## Git Branches vs IDE Worktrees (`Local` vs `New Worktree`)

The New Conversation composer separates **target Git branch** from **filesystem checkout location** via the **Environment** selector (`Ctrl+.`):

| Mode | When to Use | Branch & Cleanup Rule |
| :--- | :--- | :--- |
| **Default — `Local`** | No parallel Antigravity chat is editing the same repository. | Edits happen in the main checkout (`/projects/<repo>`) on `develop`; dependencies remain cached and commits advance `develop` directly. |
| **Parallel Edit Only — `New Worktree`** | A second active chat is modifying the same repository concurrently. | **`New Worktree` defaults its branch dropdown to `main` (with a checkmark); immediately switch the dropdown from `main` to `develop`** so the worktree does not fork off `main`. Merge into `develop` when done and prune (`git worktree remove ...` + `git worktree prune`). |
| **Unmerged Side Branch — Existing Worktree** | Finishing or rebasing work already sitting on an unmerged side branch. | `praxis_claim_handoff` automatically emits `STALE_WORKTREE_WARNING` whenever a linked worktree falls behind `develop`. |

> **Run Advisor Note**: Every staged handoff's four-step Emoji Launch Card inspects active parallel chats and local branch state, then specifies whether to select `Local` or `New Worktree` (switched to `develop`) before pasting `Run handoff <id>`. Step 2 reads **`<Model> Medium` · `Turbo` · `Main Agent`**: `Main Agent` runs a pre-scoped Wave in one clean context window without extra `swarm-orchestrator` subagent quota fan-out.

---

## Chapter 7 · Further Reading

| Guide | Topics Covered |
| :--- | :--- |
| [`docs/HOW_IT_IS_BUILT.md`](HOW_IT_IS_BUILT.md) | Module architecture, `< 20 KB` wire-budget compaction, security boundaries, and telemetry scanning. |
| [`docs/DEPLOYMENT.md`](DEPLOYMENT.md) | `init_secrets.py`, `agy-host-bridge.service`, reverse proxy headers, Docker Compose, and troubleshooting. |
| [`docs/WORKFLOWS.md`](WORKFLOWS.md) | End-to-end journeys (`WF-01..WF-11`), **2-Pane Workspace**, **Live Quota & Burndown**, **Relay**, and **API Code Review**. |
| [`docs/DISCOVERABILITY.md`](DISCOVERABILITY.md) | Release summary, 14 GitHub search topics, registry URLs, and **Fresh Studio Captures** asset checklist. |
