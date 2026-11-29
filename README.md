# `agy-nexus-mcp` — Steer Your Coding Workstation from Gemini (`v4.3.0`)

<!-- mcp-name: io.github.FrankXLT/agy-nexus-mcp -->

`agy-nexus-mcp` connects **Google Gemini** (on your phone, tablet, or browser) to your local **Antigravity IDE** coding workstation—giving you a calm, locked-down remote control and an offline-capable usage studio without leaving your terminal open to the internet.

Whether you are away from your desk or managing multiple repositories at once, `agy-nexus-mcp` delivers **three everyday payoffs**:

1. **Steer your coding workstation from Gemini on phone or web** — Check active coding chats, read diffs and walkthrough screenshots, and send your next feature or bugfix straight to your workstation.
2. **Check Gemini & Claude Quota & Resets Percentage Left** — Track live 5-hour and weekly remaining capacity and reset countdowns across every account, alongside estimated API value compared to `Plus`, `Pro`, and `Ultra` plans.
3. **Keep routine scouting and edits on faster helper models with Model Routing Checks** — Confirm that everyday file scans, mechanical edits, and test runs stayed on fast helper models instead of silently falling back to heavy, expensive defaults.

### Explore the Open Agentic Workbench Project Site

- **[Project Overview](https://projects.oaworkbench.org/agy-nexus-mcp/)** — Quick tour, feature highlights, and architecture summary
- **[Live Interactive Demo](https://projects.oaworkbench.org/agy-nexus-mcp/demo/)** — Try the Analytics ledger and 2-Pane Workspace Explorer right in your browser (zero backend required)
- **[Searchable Docs](https://projects.oaworkbench.org/agy-nexus-mcp/docs/)** — Setup walkthroughs, everyday prompts, and troubleshooting

---

## Live `/web` Studio (`Analytics` + 2-Pane `Workspace`)

### 1. `Analytics` — Quota & Resets, 8-Model Cost Ledger & Activity Matrix
![AGY-NEXUS v4.3.0 Analytics View — Quiet UI Studio with Quota & Resets (% Left), 8-Model Cost Ledger, Activity Heatmap & Code Health](docs/assets/dashboard-desktop.png)

### 2. `Workspace` — 2-Pane Session Explorer, Editorial Reader & Capture Gallery
![AGY-NEXUS v4.3.0 2-Pane Workspace Explorer — Recency Project Rail, Editorial Markdown Tabs & Direct PNG / Sheet Gallery](docs/assets/workspace-desktop.png)

**Mobile (`390px`)**: Analytics and Workspace stay readable on a phone.
![AGY-NEXUS v4.3.0 Mobile Analytics View](docs/assets/dashboard-mobile.png) ![AGY-NEXUS v4.3.0 Mobile Workspace View](docs/assets/workspace-mobile.png)


---

## Quickstart (`4.3.0`)

Run the public OCI container over `--stdio` with no local Python setup (optional `PASS_HASH` unlocks private workspace tools):

```bash
docker run -i --rm ghcr.io/frankxlt/agy-nexus-mcp:4.3.0 --stdio
```

Or run and self-test directly from a cloned repository:

```bash
python3 ag_bridge.py --self-test
python3 -m agy_nexus.tools_praxis --self-test
python3 ag_bridge.py
```

### Connect Your Clients

- **Local IDEs & MCP Registry (`--stdio`)**: Install `io.github.FrankXLT/agy-nexus-mcp` using `ghcr.io/frankxlt/agy-nexus-mcp:4.3.0 --stdio` (in VS Code, Claude Code, Copilot CLI, or MCP Inspector):
  ```json
  {
    "mcpServers": {
      "agy-nexus-mcp": {
        "command": "docker",
        "args": ["run", "-i", "--rm", "ghcr.io/frankxlt/agy-nexus-mcp:4.3.0", "--stdio"]
      }
    }
  }
  ```
- **Gemini Web, Mobile & Tasks**: Add your HTTPS endpoint `https://<your-domain>/{PATH_SECRET}/mcp` and unlock on demand with your voice or text passphrase.
- **Antigravity IDE (`agy-praxis-mcp`)**: Point `~/.gemini/config/mcp_config.json` to your LAN-only doorway `http://<host>.lan:8765/praxis/<PRAXIS_MCP_TOKEN>/mcp` for codebase indexing and `<repo-slug>-NN` handoff claims.
- **Studio Web App (`/web`)**: Open `https://<your-domain>/web` (or add `?demo=1` for a depersonalized preview) to browse usage charts, sessions, and screenshots.

---

## Core Concepts in Plain Language

- **Two-Doorway Setup**: `agy-nexus-mcp` (`15` tools) is your authenticated remote bridge for Gemini Web, Mobile, and Tasks, while `agy-praxis-mcp` (`10` tools) is a strict LAN-only doorway inside your Antigravity IDE for fast SHA-256 codebase indexing (`polyglot_map`, `polyglot_search`, `polyglot_outline`), `<repo-slug>-NN` tickets, Selective Relay reads, and `praxis_review_bundle`.
- **Thirty-Minute Passphrase Lock**: A sliding-TTL voice/text deadbolt (`PASS_HASH`) keeps source code, file paths, and chat transcripts fail-closed until you speak or type your phrase—automatically re-locking after idle timeout. You can optionally enable `AG_BRIDGE_ALLOW_LOCKED_STATS=true` (privacy-safe quota summaries) or `AG_BRIDGE_ALLOW_LOCKED_STAGING=true` (quarantined task staging) while locked.
- **Quota & Resets Percentage Left**: Live 5-hour and weekly `% left` gauges with `"resets in ..."` countdowns across Google (`Gemini 4 Carbon`, `Neon`, `Argon`, `Hydrogen`, `3.8 Flash`) and Partner (`Claude Opus 5.5`, `Sonnet 5.5`, `GPT-OSS 120B`) pools, plus estimated API value alongside `Plus`, `Pro`, and `Ultra` plans.
- **Model Routing Check**: Compares each subagent's intended `targetModel` against actual transcript runs so accidental `model: inherit` fallbacks and unregistered ad-hoc roles are flagged cleanly in `/web` and ASCII reports.
- **Local Usage Calibrator & Step-4 Toolkit**: Computes Terms-clean Standard vs. Promo advertised API rate comparisons, clean-seam (`320`-step) fleet session averages, and universal `320`-step seam checkpoint / quota-gated dual-pool hints across `13/13` synced `agents/*.md` roles, paired with `praxis_review_bundle`, expanded Polyglot outliners (`.toml`, `.ps1`, C/C++, JS/TS namespaces), the installable `agy-visual-matrix` and `agy-check-digest` commands (also available as `scripts/visual_matrix.py` and `scripts/bounded_check.py`).
- **Handoff Modes (`send_handoff_and_resume`)**: `feature_update` (default), `new_project`, `bug_or_visual_fix`, and `release_closeout`; each runs a proportional lifecycle described in [Workflow Recipes](docs/WORKFLOWS.md).

### `25` MCP Tools Across Both Doorways

#### `agy-nexus-mcp` Remote Bridge (`15` tools — Gemini Web, Mobile & Tasks)

| Tool | What It Does For You |
| :--- | :--- |
| `unlock_sessions` | Unlocks private session and workspace tools with your spoken or typed passphrase (sliding 30-minute lock). |
| `lock_bridge` | Locks everything again immediately. |
| `list_saved_sessions` | Lists recent coding chats grouped by project, newest first. |
| `load_session_into_gemini` | Loads one chat's task list, plan, and walkthrough into Gemini, with a shareable gallery link. |
| `get_session_tree` | Prints a copy-ready `Project → Chat → Session ID` tree plus optional quota and usage stats. |
| `ask_workspace_readonly` | Reads files, searches code, and answers questions about a workspace without changing it. |
| `inspect_git_diff` | Shows `git status` and paged diffs for a repository so you can review changes remotely. |
| `inspect_visual_artifacts` | Returns compact screenshot previews plus 7-day signed links and a session gallery link. |
| `send_handoff_and_resume` | Stages or sends your next feature, bugfix, or release closeout to the workstation as a numbered `<repo-slug>-NN` handoff. |
| `manage_background_run` | Checks, lists, or stops background jobs started by handoffs. |
| `list_models_and_agents` | Lists installed helper agents, skills, and model routing, and flags mismatches. |
| `list_relay_headers` | Lists cross-project Relay notes as short headers. |
| `read_relay_messages` | Reads full Relay notes and records read receipts. |
| `mark_relay_status` | Sets a project's "working on" and "up next" status lines. |
| `post_relay_message` | Posts a note to one project or a project group. |

#### `agy-praxis-mcp` Local IDE Doorway (`10` tools — LAN-only, no passphrase)

| Tool | What It Does For You |
| :--- | :--- |
| `polyglot_map` | Byte-bounded map of a workspace with cached line spans for every file. |
| `polyglot_search` | Finds symbols and text with exact `Lstart-Lend` spans. |
| `polyglot_outline` | One-file outline with signatures, one-line summaries, and long-function warnings. |
| `praxis_handoff_inbox` | Lists staged `<repo-slug>-NN` handoffs waiting for this IDE. |
| `praxis_claim_handoff` | Claims a handoff and returns its full specification. |
| `praxis_update_handoff` | Marks a handoff `IN_WORK`, `SUPERSEDED`, or `COMPLETED`. |
| `praxis_read_relay` | Reads Relay notes addressed to this project. |
| `praxis_mark_relay` | Records read, skipped, or unseen receipts on Relay notes. |
| `praxis_post_relay` | Posts a Relay note from the IDE. |
| `praxis_review_bundle` | Bundles a diff and touched line spans for shell-free reviewer agents. |

### 13-Role Helper Roster (`agents/`)

| Role | Model Tier | Effort | Tools | Best For |
| :--- | :--- | :---: | :--- | :--- |
| `swarm-orchestrator` | Gemini 4 Carbon (`inherit`) | Medium | Main chat | Thin coordinator that routes work to the roles below. |
| `flash-scout` | Gemini 3.8 Flash | Low | Read + run | Fast directory mapping and symbol lookup. |
| `argon-architect` | Gemini 4 Argon / Carbon | High | Read + run | Large-context blueprints, schemas, and task splits. |
| `flash-surgeon` | Gemini 3.8 Flash | Medium | Read + write | Mechanical edits, tests, docs, and version bumps. |
| `hydrogen-surgeon` | Gemini 4 Hydrogen | Medium | Read + write | Everyday multi-file feature and API wiring. |
| `neon-surgeon` | Gemini 4 Neon | Medium | Read + write | CSS layout, client state, and charts. |
| `argon-surgeon` | Gemini 4 Argon | Medium | Read + write | Complex concurrency and algorithm files. |
| `flash-auditor` | Gemini 3.8 Flash | Low | Read + run | Bounded test, lint, build, and visual-matrix runs. |
| `argon-sentinel` | Gemini 4 Argon | High | Read only | Diff-scoped bug, race, and leak review. |
| `carbon-sentinel` | Gemini 4 Carbon (`inherit`) | High | Read only | Security and contract review without using Partner quota. |
| `claude-specialist` | Claude Sonnet 5.5 (`inherit`) | Medium | Read + write | Partner-pool implementer for hard bugs or when Google weekly quota runs low. |
| `claude-sentinel` | Claude Sonnet 5.5 (`inherit`) | High | Read only | Cross-family security and architecture review. |
| `pool-failover` | GPT-OSS 120B | Medium | Read + run | Routes work to the Partner pool when Google quota is exhausted. |

### Repository Map

```
agy-nexus-mcp/
├── ag_bridge.py            # Backward-compatible launcher shim
├── src/agy_nexus/          # Server, tools, telemetry, handoffs, Relay, CLI helpers
├── web/                    # /web Studio (Analytics, Workspace, Relay) and project site
├── agents/                 # 13 helper role definitions
├── scripts/                # Release, showcase, visual-matrix, and bounded-check helpers
├── docs/                   # Guide, architecture, deployment, workflows, changelog archive
├── Dockerfile · docker-compose.yml · server.json · pyproject.toml
└── README.md · CHANGELOG.md · AGENTS.md · SECURITY.md · LICENSE
```

### How It Compares With a Typical Single-Session MCP Server

| Capability | Typical MCP Server | `agy-nexus-mcp` |
| :--- | :--- | :--- |
| Doorways | One endpoint for everything | Remote bridge plus a LAN-only IDE doorway |
| Quota | Not tracked | Live `% left` and reset countdowns across Google and Partner pools |
| Handoffs | Manual copy and paste | Numbered `<repo-slug>-NN` tickets with stage-and-preview safety |

---

## Documentation & Guides

- **[User Guide](docs/GUIDE.md)** — Everyday workflows, passphrase lock tips, and Studio walkthrough
- **[How It Is Built](docs/HOW_IT_IS_BUILT.md)** — Modular `src/agy_nexus/` layout, 5-layer security model, and Dual-Doorway data flow
- **[Deployment Guide](docs/DEPLOYMENT.md)** — Docker Compose, reverse proxy, GHCR `--stdio`, and `systemd` timers
- **[Workflow Recipes](docs/WORKFLOWS.md)** — Gemini Notebook research handoffs, multi-repo drift audits, and `export_notebook`
- **[Changelog (`v4.3.0`)](CHANGELOG.md)** — Full release notes and version history
- **[Agents & Architecture (`AGENTS.md`)](AGENTS.md)** · **[13-Agent Roster (`agents/`)](agents/README.md)** · **[Security Policy](SECURITY.md)** · **[Accessibility](ACCESSIBILITY.md)**

---

<details>
<summary>Live Terminal & ASCII Telemetry Views (`v4.3.0`)</summary>

### 1. Copy-Ready 76-Column Session Hierarchy (`get_session_tree`)

```text
╔══════════════════════════════════════════════════════════════════════════╗
║ AGY-NEXUS v4.3.0 // PROJECT -> CHAT -> SESSION ID HIERARCHY (COPY-READY) ║
╠══════════════════════════════════════════════════════════════════════════╣
║ SLOTS: 3 | STAGED: 0 | IN-WORK: 3 | PINNED: 24 | TTL: 119.5m             ║
║ 3-2-1 BACKUP: a83e7f8 (SYNCED ✓ · 23763.1 KB · 2h ago)                   ║
╚══════════════════════════════════════════════════════════════════════════╝

[PROJECT 1] AGY Nexus MCP [SHARED REPO] [▶ 1 IN-WORK]
  project_id : f1378431-5b09-4545-a48c-ac5c67c04fd3
  workspaces : /home/dev/agentic_workspace/projects/agy-nexus-mcp, /home/dev/.gemini/antigravity/worktrees/agy-nexus-mcp/run_handoff_antigravity_config
  ├─ [HANDOFF agy-nexus-mcp-76] AGY Nexus Step 4 — Local Usage Calibrator & Universal Quota Toolkit
  │   pass_off   : [▶ IN-WORK] · plan/feature_update · 1h ago
  │   session_id : 19891ec2-aa3c-4eb5-b421-e7a03c8eee52
  ├─ [HANDOFF agy-nexus-mcp-74] AGY Nexus — Praxis Selective Relay, One-Way @gemini Channel, Claim Guard & Fast Closeouts
  │   pass_off   : [✓ COMPLETED] · plan/feature_update · 1h ago
  │   session_id : a7f919d1-9e7c-49dd-92ec-3684ca729602
  ├─ (+4 older completed)
  ├─ [#1] AGY Nexus Step 4 — Local Usage Calibrator & Universal Quota Toolkit
  │   session_id : 19891ec2-aa3c-4eb5-b421-e7a03c8eee52
  │   workspace  : /home/dev/agentic_workspace/projects/agy-nexus-mcp
  │   status     : [● RUNNING] · MAIN WRITER · 506 steps · 10s ago
  ├─ [#4] AGY Nexus — Praxis Selective Relay, One-Way @gemini Channel, Claim Guard & Fast Closeouts
  │   session_id : a7f919d1-9e7c-49dd-92ec-3684ca729602
  │   workspace  : /home/dev/agentic_workspace/projects/agy-nexus-mcp
  │   status     : [◉ PINNED · IDLE] · SHARED (READ-ONLY) · 276 steps · 2h ago
  └─ [#6] Antigravity Config Handoff Execution
      session_id : 39ec0607-9d3c-40bc-b20e-148b828f1121
      workspace  : /home/dev/.gemini/antigravity/worktrees/agy-nexus-mcp/run_handoff_antigravity_config
      status     : [○ IDLE] · WORKTREE · 17 steps · 4h ago

[PROJECT 2] Edge Proxy [SHARED REPO] [▶ 2 IN-WORK]
  project_id : f36c8b15-8713-4371-a35b-215a65cadfb7
  workspaces : /home/dev/agentic_workspace/projects/edge-proxy-rs
  ├─ [HANDOFF edge-proxy-rs-20] Phase 1.0 — Core Pipeline Architecture & Modular Hygiene
  │   pass_off   : [▶ IN-WORK] · fast/bug_or_visual_fix · 1h ago
  │   session_id : d2f7dbb8-caa0-4024-bdae-35ba10de826b
  ├─ [HANDOFF edge-proxy-rs-19] Phase 1.2 — Worker Buffering, Retry Backoff & Verification
  │   pass_off   : [▶ IN-WORK] · plan/feature_update · 4h ago
  │   session_id : d2f7dbb8-caa0-4024-bdae-35ba10de826b
  ├─ (+17 older completed)
  ├─ [#2] Phase 1.2 — Worker Buffering, Retry Backoff & Verification
  │   session_id : d2f7dbb8-caa0-4024-bdae-35ba10de826b
  │   workspace  : /home/dev/agentic_workspace/projects/edge-proxy-rs
  │   status     : [● RUNNING] · MAIN WRITER · 981 steps · 19s ago
  ├─ [#8] Phase 1.0 — Core Pipeline Architecture & Modular Hygiene
  │   session_id : 5f6b87ab-3451-4327-b31b-7f3897941b4f
  │   workspace  : /home/dev/agentic_workspace/projects/edge-proxy-rs
  │   status     : [○ COMPLETED] · SHARED (READ-ONLY) · 940 steps · 5h ago
  └─ [#15] Phase 1.1 — Responsive Telemetry Views & Parity Checks
      session_id : 9d67f46b-c0f5-4a32-9227-7b309a433c8c
      workspace  : /home/dev/agentic_workspace/projects/edge-proxy-rs
      status     : [○ COMPLETED] · SHARED (READ-ONLY) · 241 steps · 17h ago

[PROJECT 3] Home Telemetry Bus
  project_id : 641b4c97-cd4c-407c-a991-dd155eb94c69
  workspaces : /home/dev/agentic_workspace/projects/home-telemetry-bus, /home/dev/.gemini/antigravity/worktrees/home-telemetry-bus/fix_ws_reconnect
  └─ [#3] Storage Collector Integration — Sequence Engine & Buffering
      session_id : 38a69559-a9dd-4774-9727-ef05035fcdce
      workspace  : /home/dev/.gemini/antigravity/worktrees/home-telemetry-bus/fix_ws_reconnect
      status     : [○ IDLE] · WORKTREE · 6,068 steps · 1h ago
```

### 2. `style="default"` (72-Column Standard Layout)

```text
════════════════════════════════════════╤═══════════════════════════════
AGY-NEXUS v4.3.0 // 91d (Nov 28 ◄── Aug ┆ Up to Date (v4.3.0)           
════════════════════════════════════════╪═══════════════════════════════
GOOGLE 20x :  99.2% [████████┼█] HEALTHY┆ 0x 429s | Ultra-20x (T:>=90%) 
PARTNER 1x :  99.2% [░┼░░░░░░░░] OK     ┆ 88.0% Wk Left | Lim <=14.3%/d 
STEPS/TOOLS: 396,327s | 222,779t | 301c ┆ 6,953 s/act-d | 4,355 s/cal-d 
TOKEN BURN : ~20.6B | $5,402.87         ┆ 361.1M/d | $94.79/d (1783r)   
MCP WIRE   : 95% <20KB (avg 10.1/189.7KB┆ 151 req (423k tok) | Web+Praxi
CODE HEALTH: Poly 4371 syms | 110/110 <=┆ 0 >650L | Praxis+Serena       
────────────────────────────────────────┴───────────────────────────────
DAILY HEATMAP (NOW: W01 ──► 22w AGO)   Peak: 11/27 (44,335s) | Act: 57d
Wk    01 02 03 04 05 06 07 08 09 10 11 12 13 14 15 16 17 18 19 20 21 22
Mon   ██ ██ ▒▒ ▒▒ ▓▓ ░░ ░░ ·· ░░ ·· ·· ·· ·· ·· ·· ·· ·· ·· ·· ·· ·· ··
Tue   ██ ██ ▓▓ ▒▒ ▒▒ ░░ ░░ ·· ·· ░░ ·· ·· ·· ·· ·· ·· ·· ·· ·· ·· ·· ··
Wed   ██ ██ ▒▒ ▓▓ ▒▒ ·· ░░ ·· ░░ ░░ ·· ·· ·· ·· ·· ·· ·· ·· ·· ·· ·· ··
Thu   ██ ██ ▒▒ ▒▒ ▒▒ ░░ ░░ ·· ·· ░░ ·· ·· ·· ·· ·· ·· ·· ·· ·· ·· ·· ··
Fri   ██ ██ ▓▓ ▓▓ ▒▒ ▓▓ ░░ ·· ▒▒ ▓▓ ·· ·· ·· ·· ·· ·· ·· ·· ·· ·· ·· ··
Sat   ██ ██ ██ ▓▓ ▓▓ ▓▓ ░░ ·· ▓▓ ▒▒ ·· ·· ·· ·· ·· ·· ·· ·· ·· ·· ·· ··
Sun   ·· ██ ██ ▓▓ ▓▓ ▒▒ ▒▒ ·· ▓▓ ·· ·· ·· ·· ·· ·· ·· ·· ·· ·· ·· ·· ··
Vol   ██ ▄▄ ▃▃ ▂▂ ▂▂ ▁▁ ▁▁ ── ▁▁ ▁▁ ── ── ── ── ── ── ── ── ── ── ── ──
────────────────────────────────────────────────────────────────────────
8H SUB-DAILY PACE (NOW ──► SEP 21)   [Avg: 441/8h | Peak: 2.4k | ░▒▓█]
2.4k ╷  █                                                              
1.3k ┤  █          ▄                                                   
 441 ┼─██──────────█───────────────────────────────────────────────────
   0 ╵▄░▓▄▓    ▄▓▄██▄     ░   ▄ ░     ▄▄░                 ▄▄     ▄░▄   
     └─▲────────────▲────────────▲────────────▲────────────▲──────────▲─
      Nov 28       Nov 14       Oct 31       Oct 17       Oct 03     Sep
      Stack: [█] stem-curricul (19%)  [▓] agy-nexus-mcp (11%)  [▒] quiet
────────────────────────────────────────────────────────────────────────
MODEL       [QUOTA ┼ TARGET] SHARE    CALLS     TOK    EST.$  DLT  STAT
Carbon 4    [░░░┼░░░░░░░░░░]  1.6%   2,544  382.1M  $133.8  -18% WARN
Neon 4      [░┼░░░░░░░░░░░░]  2.9%   4,779  732.2M  $361.8   -7% OK  
Argon 4     [███┼████▓░░░░░] 55.9%  91,434   16.9B  $4,415  +31% WARN
Hydrogen 4  [█░┼░░░░░░░░░░░]  3.6%   5,907  604.6M  $166.1  -11% OK  
Flash 3.8   [███┼█▓░░░░░░░░] 35.2%  57,526    1.5B  $249.4  +15% WARN
Opus 5.5    [▏░░░░░░░░░░░░░]  0.0%       0       0   $0.00   -3% OK  
Sonnet 5.5  [░┼░░░░░░░░░░░░]  0.8%   1,232  320.0M   $77.0   -4% OK  
GPT-OSS 120 [▏░░░░░░░░░░░░░]  0.0%       9    264k   $0.00   -2% OK  
BILLING    Promo:$5,403 | Std:$10,201 (+89%) | 2.0M/std$ | 20x:8.9x
CALIBRATOR: Seam 1270.3/320s | 42.8f | 218.8L | awaiting delta
────────────────────────────────────────────────────────────────────────
WORKSPACES (21)  CHATS  STEPS    TOK   TOK/D   TOK/WK   EST.$  SHARE
1. stem-curricul  79c 74,029    4.3B  75.3M  527.1M  $1,126  18.7%
2. agy-nexus-mcp  46c 42,358    2.6B  46.5M  325.3M  $709.2  10.7%
3. quiet-ui-skil  47c 41,118    2.5B  44.6M  312.2M  $706.3  10.4%
4. mail-triage-u  37c 38,038    2.5B  44.6M  312.3M  $550.9   9.6%
5. home-telemetr   4c 32,842    2.1B  36.4M  254.9M  $506.7   8.3%
6. task-queue-en   1c 25,933  346.9M  6.09M   42.6M   $96.3   6.5%
7. net-topology-   6c 20,803  955.2M  16.8M  117.3M  $219.2   5.2%
8. telemetry-ing  11c 20,319    1.2B  21.8M  152.5M  $351.9   5.1%
9. edge-proxy-rs   9c 19,532    1.1B  20.1M  140.9M  $311.9   4.9%
10. task-dispatc  11c 16,364  905.5M  15.9M  111.2M  $303.1   4.1%
11. cloud-gitops   4c 15,070   52.7M   925k   6.47M   $11.9   3.8%
12. edge-iot-con   6c 12,250    9.5M   166k   1.16M   $1.51   3.1%
13. agent-harnes  11c 11,046  572.7M  10.0M   70.3M  $150.5   2.8%
14. scratch-prot   8c  7,880  361.7M  6.35M   44.4M  $112.6   2.0%
15. container-gi   5c  5,706  295.4M  5.18M   36.3M   $82.1   1.4%
16. media-pipeli   6c  4,373  202.7M  3.56M   24.9M   $57.2   1.1%
17. auth-broker-   6c  3,771  183.2M  3.21M   22.5M   $53.6   1.0%
18. billing-ledg   2c  2,983  165.4M  2.90M   20.3M   $45.5   0.8%
19. astro-sky-ma   1c  1,126    294k   5.2k     36k   $0.02   0.3%
20. rf-dsp-modem   0c    609   34.6M   607k   4.25M   $4.37   0.2%
21. civic-map-en   1c    177    6.9M   122k    851k   $1.74   0.0%
────────────────────────────────────────────────────────────────────────
SUBAGENTS (24)    RUNS  STEPS    TOK   TOK/D   TOK/WK   EST.$  SHARE
1. flash-surgeon 440r 37,358  695.1M  12.2M   85.4M  $111.9  21.9%
2. argon-sentine 232r 36,657    1.8B  32.0M  223.7M  $671.8  21.5%
3. flash-auditor 290r 19,810  497.7M  8.73M   61.1M   $79.1  11.6%
4. argon-surgeon  82r 16,258    1.1B  18.8M  131.9M  $294.0   9.5%
5. hydrogen-surg 238r 14,463  609.4M  10.7M   74.8M  $166.1   8.5%
6. neon-surgeon  139r 12,143  736.7M  12.9M   90.5M  $361.8   7.1%
7. research       96r 11,268  503.8M  8.84M   61.9M  $187.5   6.6%
8. flash-scout   138r 10,737  246.1M  4.32M   30.2M   $42.3   6.3%
9. carbon-sentin  72r  7,200  356.2M  6.25M   43.7M  $139.8   4.2%
10. claude-senti  33r  2,895  152.6M  2.68M   18.7M   $61.7   1.7%
11. argon-archit   6r    560   18.9M   331k   2.32M   $7.61   0.3%
12. sprint19-sen   4r    370   10.2M   179k   1.25M   $5.08   0.2%
13. v960-argon-s   1r    160    5.1M    90k    632k   $2.27   0.1%
14. v3-argon-sen   1r    110    5.3M    93k    648k   $3.50   0.1%
15. wave1-argon-   1r    103    3.7M    65k    455k   $1.81   0.1%
16. security-sen   1r     87    3.4M    60k    423k   $1.56   0.1%
17. diff-auditor   1r     51    2.3M    40k    277k   $1.02   0.0%
18. flash-doc-su   1r     38    251k   4.4k     31k   $0.12   0.0%
19. claude-speci   1r     31   11.8k    207    1.4k   $0.00   0.0%
20. wave4-audito   1r     26    216k   3.8k     27k   $0.14   0.0%
21. pool-failove   2r     24    266k   4.7k     33k   $0.00   0.0%
22. SCL-flash-au   1r     18    341k   6.0k     42k   $0.10   0.0%
23. self           1r     12    148k   2.6k     18k   $0.11   0.0%
24. hygiene-audi   1r      4   18.1k    318    2.2k   $0.04   0.0%
════════════════════════════════════════════════════════════════════════
```

### 3. `style="quick"` (40-Column Mobile Layout)

```text
════════════════════════════════════════
AGY-NEXUS v4.3.0 // 91d (Nov 28 ◄── Aug 
════════════════════════════════════════
G-20x:  99% [████████┼█] OK | 0x 429s
P-1x :  99% [░┼░░░░░░░░] OK | 88% WkLft
Steps:396.3k | Tools:222.8k | Act:57d
Burn:20.6B | $5,403 | 361.1M/d
Health: Poly 4371s | 110/110 <=500L | up
────────────────────────────────────────
HEATMAP (NOW ──► 13w Ago)  │ PEAK & VOL
Mo ██▒▒▓░░·░····           │ Pk: 11/27
Tu ██▓▒▒░░··░···           │ 44,335 stp
We ██▒▓▒·░·░░···           │ Avg:6,953/d
Th ██▒▒▒░░··░···           │ Cost: $5,40
Fr ██▓▓▒▓░·▒▓···           │ Subs : 1783
Sa ███▓▓▓░·▓▒···           │ Tok/d:361.1
Su ·██▓▓▒▒·▓····           │ Tok/w:2.53B
────────────────────────────────────────
8H PACE & STACK (NOW──►OLD) Pk:3.6k
3.6k╷ █                              
1.8k┤ █                              
 499┼─█──────────────────────────────
   0╵▄▒  ▄▄▄  ▄▄▄ ▄▄              ▄  
────────────────────────────────────────
MODEL   [PIN]    PCT   TOK  EST.$   DLT
Carbon4 [░┼░░░░░░]  2% 382.1M $133.8 -18
Neon 4  [░┼░░░░░░]  3% 732.2M $361.8  -7
Argon 4 [██┼█▓░░░] 56% 16.9B $4,415 +31
Hydro 4 [░┼░░░░░░]  4% 604.6M $166.1 -11
Flash38 [█┼█▓░░░░] 35%  1.5B $249.4 +15
Opus5.5 [▏░░░░░░░]  0%     0  $0.00  -3
Sonn5.5 [▏░░░░░░░]  1% 320.0M  $77.0  -4
GPT-120 [▏░░░░░░░]  0%  264k  $0.00  -2
────────────────────────────────────────
WORKSPACES & SUBS  TOK   EST.$  TOK/WK
stem-curriculum  4.3B  $1,126  527.1M
agy-nexus-mcp    2.6B  $709.2  325.3M
quiet-ui-skills  2.5B  $706.3  312.2M
mail-triage-ui   2.5B  $550.9  312.3M
home-telemetry-  2.1B  $506.7  254.9M
task-queue-engi 346.9M   $96.3   42.6M
*flash-surgeon  695.1M  $111.9   85.4M
*argon-sentinel  1.8B  $671.8  223.7M
*flash-auditor  497.7M   $79.1   61.1M
════════════════════════════════════════
```

### 4. `style="rich"` (76-Column Widescreen Layout)

```text
╔══════════════════════════════════════════════════════════════════════════╗
║ ▄▀█ █▀▀ █▄█ ▄▄ █▄░█ █▀▀ ▀▄▀ █░█ █▀   v4.3.0 // RICH TELEMETRY RIG        ║
║ █▀█ █▄█ ░█░ ░░ █░▀█ ██▄ █░█ █▄█ ▄█   WINDOW: 91d (Nov 28 ◄── Aug 30)     ║
╠════════════════════════════════════╦═════════════════════════════════════╣
║ QUOTA & RESETS & POOL SPLIT        │ STEP & TOOL VELOCITY                ║
║ G 5h: 85% lft [█████·] 2h52  OK    │ Total : 396,327 steps | 222,779 too ║
║ G Wk: 21% lft [█·····] 4d3h  LOW   │ Active: 6,953 s/act-d (57d active)  ║
║ P:Wk 88% 4d3h G99/1 429:0          │ Calend: 4,355 s/cal-d (301c, 1783r) ║
╠════════════════════════════════════╬═════════════════════════════════════╣
║ TOKEN BURN & API COST LEDGER       │ MCP WIRE & CLIENT SURFACES          ║
║ Total : ~20.6B | $5,402.87         │ Wire  : 95% <20KB (avg 10.1/189.7KB ║
║ Daily : 361.1M/d ($94.79/d)        │ Calls : 151 MCP reqs (423k tok)     ║
║ StdRt:$5,403/$10,201 +89% 2.0M/$   │ Client: Web 31% · Prx 69% · Mob 0%  ║
╠════════════════════════════════════╦═════════════════════════════════════╣
║ VERSION & RELEASE STATUS           │ POLYGLOT & MODULAR CODE HEALTH      ║
║ Installed: v4.3.0 (up_to_date)     │ Poly: 4371s | 110/110 <=500L 0>650L ║
║ Remote   : v4.3.0                  │ IDE MCP  : agy-praxis-mcp + Serena  ║
╠════════════════════════════════════╩═════════════════════════════════════╣
║ DAILY ACTIVITY MATRIX (NOW: W01 ──► W13)     [·· 0  ░░ <1k  ▒▒ <4k  ██]  ║
║ Wk   W01 W02 W03 W04 W05 W06 W07 W08 W09 W10 W11 W12 W13  ┌─ PEAK DAY ─┐ ║
║ Mon  ███ ███ ▒▒▒ ▒▒▒ ▓▓▓ ░░░ ░░░ ··· ░░░ ··· ··· ··· ···  │ Nov 27     │ ║
║ Tue  ███ ███ ▓▓▓ ▒▒▒ ▒▒▒ ░░░ ░░░ ··· ··· ░░░ ··· ··· ···  │ 44,335 stp │ ║
║ Wed  ███ ███ ▒▒▒ ▓▓▓ ▒▒▒ ··· ░░░ ··· ░░░ ░░░ ··· ··· ···  ├────────────┤ ║
║ Thu  ███ ███ ▒▒▒ ▒▒▒ ▒▒▒ ░░░ ░░░ ··· ··· ░░░ ··· ··· ···  │ Act: 57d   │ ║
║ Fri  ███ ███ ▓▓▓ ▓▓▓ ▒▒▒ ▓▓▓ ░░░ ··· ▒▒▒ ▓▓▓ ··· ··· ···  │ Avg:  7.0k │ ║
║ Sat  ███ ███ ███ ▓▓▓ ▓▓▓ ▓▓▓ ░░░ ··· ▓▓▓ ▒▒▒ ··· ··· ···  │ Sub: 1783r   ║
║ Sun  ··· ███ ███ ▓▓▓ ▓▓▓ ▒▒▒ ▒▒▒ ··· ▓▓▓ ··· ··· ··· ···  └────────────┘ ║
║ Vol  ███ ▄▄▄ ▃▃▃ ▂▂▂ ▂▂▂ ▁▁▁ ▁▁▁ ─── ▁▁▁ ▁▁▁ ─── ─── ───  PeakWk:138.4k  ║
║ Steps 138k 84k 53k 35k 31k 19k  7k  ·  16k 12k  ·   ·   ·                ║
╠══════════════════════════════════════════════════════════════════════════╣
║ 8H SUB-DAILY HORIZON CURVE & PROJECT STACK (NOW ──► SEP 21)              ║
║ 3.5k ╷  █                                                                ║
║ 2.7k ┤  █                                                                ║
║ 1.9k ┤  █                                                                ║
║  481 ┼  █ ▄                                                              ║
║  633 ┤─██▄█───▄──▄────────────────────────────────────────────────────   ║
║    0 ╵▄░█▓▒   █▒▄█ ▓  ░ ▄▄▄▄▄  ▄▄ ░  ▄                    ▄     ▄ ▄      ║
║      └─▲───────────▲───────────▲───────────▲───────────▲───────────▲───  ║
║       Nov 28      Nov 14      Oct 31      Oct 17      Oct 03      Sep 21 ║
║       Stack: [█]stem-curricu(19%)  [▓]agy-nexus-mc(11%)  [▒]quiet-ui-ski ║
╠══════════════════════════════════════════════════════════════════════════╣
║ MODEL       [QUOTA ┼ TARGET] SHARE    CALLS     TOK    EST.$  DLT  STAT  ║
║ Carbon 4    [░░░┼░░░░░░░░░░]  1.6%   2,544  382.1M  $133.8  -18% WRN     ║
║ Neon 4      [░┼░░░░░░░░░░░░]  2.9%   4,779  732.2M  $361.8   -7% OK      ║
║ Argon 4     [███┼████▓░░░░░] 55.9%  91,434   16.9B  $4,415  +31% WRN     ║
║ Hydrogen 4  [█░┼░░░░░░░░░░░]  3.6%   5,907  604.6M  $166.1  -11% OK      ║
║ Flash 3.8   [███┼█▓░░░░░░░░] 35.2%  57,526    1.5B  $249.4  +15% WRN     ║
║ Opus 5.5    [▏░░░░░░░░░░░░░]  0.0%       0       0   $0.00   -3% OK      ║
║ Sonnet 5.5  [░┼░░░░░░░░░░░░]  0.8%   1,232  320.0M   $77.0   -4% OK      ║
║ GPT-OSS 120 [▏░░░░░░░░░░░░░]  0.0%       9    264k   $0.00   -2% OK      ║
║ StdRate CMP: Promo $5,403 vs Std $10,201 (+89%) | 2.0M/std$ | 20x 8.9x   ║
║ CALIBRATOR : Seam 1270.3/320s · 42.8f · 218.8L | awaiting delta          ║
╠══════════════════════════════════════════════════════════════════════════╣
║ WORKSPACES (21)  CHATS   STEPS     TOK   TOK/D   EST.$ SHARE GAUGE       ║
║ 1. stem-curricul  79c  74,029    4.3B  75.3M  $1,126 █░░░░░ 18.7%        ║
║ 2. agy-nexus-mcp  46c  42,358    2.6B  46.5M  $709.2 ▍░░░░░ 10.7%        ║
║ 3. quiet-ui-skil  47c  41,118    2.5B  44.6M  $706.3 ▍░░░░░ 10.4%        ║
║ 4. mail-triage-u  37c  38,038    2.5B  44.6M  $550.9 ▍░░░░░  9.6%        ║
║ 5. home-telemetr   4c  32,842    2.1B  36.4M  $506.7 ▍░░░░░  8.3%        ║
║ 6. task-queue-en   1c  25,933  346.9M  6.09M   $96.3 ▍░░░░░  6.5%        ║
║ 7. net-topology-   6c  20,803  955.2M  16.8M  $219.2 ▍░░░░░  5.2%        ║
║ 8. telemetry-ing  11c  20,319    1.2B  21.8M  $351.9 ▍░░░░░  5.1%        ║
║ 9. edge-proxy-rs   9c  19,532    1.1B  20.1M  $311.9 ▍░░░░░  4.9%        ║
║ 10. task-dispatc  11c  16,364  905.5M  15.9M  $303.1 ░░░░░░  4.1%        ║
║ 11. cloud-gitops   4c  15,070   52.7M   925k   $11.9 ░░░░░░  3.8%        ║
║ 12. edge-iot-con   6c  12,250    9.5M   166k   $1.51 ░░░░░░  3.1%        ║
║ 13. agent-harnes  11c  11,046  572.7M  10.0M  $150.5 ░░░░░░  2.8%        ║
║ 14. scratch-prot   8c   7,880  361.7M  6.35M  $112.6 ░░░░░░  2.0%        ║
║ 15. container-gi   5c   5,706  295.4M  5.18M   $82.1 ░░░░░░  1.4%        ║
║ 16. media-pipeli   6c   4,373  202.7M  3.56M   $57.2 ░░░░░░  1.1%        ║
║ 17. auth-broker-   6c   3,771  183.2M  3.21M   $53.6 ░░░░░░  1.0%        ║
║ 18. billing-ledg   2c   2,983  165.4M  2.90M   $45.5 ░░░░░░  0.8%        ║
║ 19. astro-sky-ma   1c   1,126    294k   5.2k   $0.02 ░░░░░░  0.3%        ║
║ 20. rf-dsp-modem   0c     609   34.6M   607k   $4.37 ░░░░░░  0.2%        ║
║ 21. civic-map-en   1c     177    6.9M   122k   $1.74 ░░░░░░  0.0%        ║
╟──────────────────────────────────────────────────────────────────────────╢
║ SUBAGENTS (24)    RUNS   STEPS     TOK   TOK/D   EST.$ SHARE GAUGE       ║
║ 1. flash-surgeon 440r  37,358  695.1M  12.2M  $111.9 █▍░░░░ 21.9%        ║
║ 2. argon-sentine 232r  36,657    1.8B  32.0M  $671.8 █▍░░░░ 21.5%        ║
║ 3. flash-auditor 290r  19,810  497.7M  8.73M   $79.1 ▍░░░░░ 11.6%        ║
║ 4. argon-surgeon  82r  16,258    1.1B  18.8M  $294.0 ▍░░░░░  9.5%        ║
║ 5. hydrogen-surg 238r  14,463  609.4M  10.7M  $166.1 ▍░░░░░  8.5%        ║
║ 6. neon-surgeon  139r  12,143  736.7M  12.9M  $361.8 ▍░░░░░  7.1%        ║
║ 7. research       96r  11,268  503.8M  8.84M  $187.5 ▍░░░░░  6.6%        ║
║ 8. flash-scout   138r  10,737  246.1M  4.32M   $42.3 ▍░░░░░  6.3%        ║
║ 9. carbon-sentin  72r   7,200  356.2M  6.25M  $139.8 ▍░░░░░  4.2%        ║
║ 10. claude-senti  33r   2,895  152.6M  2.68M   $61.7 ░░░░░░  1.7%        ║
║ 11. argon-archit   6r     560   18.9M   331k   $7.61 ░░░░░░  0.3%        ║
║ 12. sprint19-sen   4r     370   10.2M   179k   $5.08 ░░░░░░  0.2%        ║
║ 13. v960-argon-s   1r     160    5.1M    90k   $2.27 ░░░░░░  0.1%        ║
║ 14. v3-argon-sen   1r     110    5.3M    93k   $3.50 ░░░░░░  0.1%        ║
║ 15. wave1-argon-   1r     103    3.7M    65k   $1.81 ░░░░░░  0.1%        ║
║ 16. security-sen   1r      87    3.4M    60k   $1.56 ░░░░░░  0.1%        ║
║ 17. diff-auditor   1r      51    2.3M    40k   $1.02 ░░░░░░  0.0%        ║
║ 18. flash-doc-su   1r      38    251k   4.4k   $0.12 ░░░░░░  0.0%        ║
║ 19. claude-speci   1r      31   11.8k    207   $0.00 ░░░░░░  0.0%        ║
║ 20. wave4-audito   1r      26    216k   3.8k   $0.14 ░░░░░░  0.0%        ║
║ 21. pool-failove   2r      24    266k   4.7k   $0.00 ░░░░░░  0.0%        ║
║ 22. SCL-flash-au   1r      18    341k   6.0k   $0.10 ░░░░░░  0.0%        ║
║ 23. self           1r      12    148k   2.6k   $0.11 ░░░░░░  0.0%        ║
║ 24. hygiene-audi   1r       4   18.1k    318   $0.04 ░░░░░░  0.0%        ║
╚══════════════════════════════════════════════════════════════════════════╝
```

</details>

---

## License, Attribution & Security Integrity (`GNU AGPLv3`)

`agy-nexus-mcp` is free and open-source software licensed under the **GNU Affero General Public License v3.0 or later (`AGPL-3.0-or-later`)** — see [`LICENSE`](LICENSE) and [`NOTICE`](NOTICE).

- **Always Open & Share-Alike (AGPLv3 §13)**: Anyone running a modified version as a network-accessible MCP or `/web` server must publish the complete corresponding source code under `AGPLv3`.
- **Attribution & Brand Protection (AGPLv3 §7(b), §7(c), §7(e))**: Forks and derivative works must preserve upstream attribution in [`NOTICE`](NOTICE), `/web`, and ASCII outputs, and must clearly mark modifications.
- **Security-Integrity Disclosure (AGPLv3 §7(c), §5(a))**: Any fork that weakens or bypasses `PASS_HASH`, `PATH_SECRET`, LAN-only `agy-praxis-mcp` isolation, path sandboxing, or read-only SQLite isolation must prominently disclose the change.
