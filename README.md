# AGY-Nexus MCP (v4.4.0)

<!-- mcp-name: io.github.FrankXLT/agy-nexus-mcp -->

[![CI Verification](https://github.com/FrankXLT/agy-nexus-mcp/actions/workflows/ci.yml/badge.svg)](https://github.com/FrankXLT/agy-nexus-mcp/actions/workflows/ci.yml) [![GHCR & MCP Registry](https://img.shields.io/badge/GHCR%20%26%20MCP%20Registry-v4.4.0-blue?logo=docker)](https://github.com/FrankXLT/agy-nexus-mcp/pkgs/container/agy-nexus-mcp) [![License: AGPL-3.0](https://img.shields.io/badge/License-AGPL--3.0-blue.svg)](LICENSE)  
[![Sponsor: Token Tip Jar](https://img.shields.io/badge/Sponsor-Token%20Tip%20Jar-ea4aaa?logo=githubsponsors)](https://github.com/sponsors/FrankXLT) [![Live Hub: Overview · Demo · Docs](https://img.shields.io/badge/Live%20Hub-Overview%20%C2%B7%20Demo%20%C2%B7%20Docs-2563EB.svg)](https://projects.oaworkbench.org/agy-nexus-mcp/)

**AGY-Nexus MCP** connects **Google Gemini** (on your phone, tablet, or browser) to your local **Antigravity IDE** coding workstation—giving you a passphrase-locked remote control and a zero-CDN usage studio without exposing your terminal to the internet. It pairs a `15`-tool remote **Nexus Server** with `13` local **Praxis IDE Tools**, live **Gemini IDE Pool** / **Partner IDE Pool** / **Gemini API Budget** tracking, single-shot **API Code Review**, and deterministic **Run Advisor** launch cards.

![AGY-Nexus MCP v4.4.0 — Remote Workstation Control, Live Quota & Burndown, and API Code Review](docs/assets/social-preview.png)

![AGY-Nexus v4.4.0 Analytics View — Three-Up Pool Split, Live Quota & Burndown, Caliper Share Bars & Activity Heatmap](docs/assets/dashboard-desktop.png)

![AGY-Nexus v4.4.0 2-Pane Workspace Explorer — Recency Project Rail, Editorial Reader & Capture Gallery](docs/assets/workspace-desktop.png)

<details>
<summary><strong>Mobile Studio Captures (<code>390px</code> — Analytics &amp; Workspace)</strong></summary>

![AGY-Nexus v4.4.0 Mobile Analytics View](docs/assets/dashboard-mobile.png)
![AGY-Nexus v4.4.0 Mobile Workspace View](docs/assets/workspace-mobile.png)

</details>

---

## Quick Navigation & Live Three-Route Hub

Explore the zero-backend showcase online at [**projects.oaworkbench.org/agy-nexus-mcp/**](https://projects.oaworkbench.org/agy-nexus-mcp/) or jump directly to any repository guide:

| **View** | **Local Path** | **What You Will Find** |
| :--- | :--- | :--- |
| **Overview** | [`./`](https://projects.oaworkbench.org/agy-nexus-mcp/) | Plain-language landing tour, feature highlights, and container quickstart. |
| **Demo** | [`./demo/`](https://projects.oaworkbench.org/agy-nexus-mcp/demo/) | Interactive Studio preview (**Analytics**, **Workspace**, and **Relay**) with zero backend setup. |
| **Docs** | [`./docs/`](https://projects.oaworkbench.org/agy-nexus-mcp/docs/) | Searchable plain-language documentation, architecture diagrams, and `Ctrl+K` / `/` search. |
| **User Guide** | [`docs/GUIDE.md`](docs/GUIDE.md) | Everyday concepts, passphrase lock tips, Studio walkthrough, and sample ASCII telemetry views. |
| **Workflows (`WF-01..WF-11`)** | [`docs/WORKFLOWS.md`](docs/WORKFLOWS.md) | Canonical Common Terms, multi-agent handoff gates, Relay Room, and API Budget flows. |
| **Architecture & Setup** | [`docs/HOW_IT_IS_BUILT.md`](docs/HOW_IT_IS_BUILT.md) · [`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md) | `< 20 KB` wire compaction, Dual-Doorway isolation, Docker Compose, `--stdio`, and reverse proxy rules. |
| **Changelog (`v4.4.0`)** | [`CHANGELOG.md`](CHANGELOG.md) | Release notes from `v1.0.0` through `v4.4.0` (including `v4.8A` Checkpoint 4A previews). |

---

## What AGY-Nexus Solves

- **01 · Remote Bridge & Deadbolt (`15` remote tools, passphrase-locked):** Inspect active coding chats, diffs, and 7-day signed `/web/media/` & `/web/gallery/` screenshot galleries from Gemini Web, Mobile, or Tasks, and stage numbered `<repo-slug>-NN` handoffs behind a voice-normalized SHA-256 **Thirty-Minute Passphrase Lock** (`TTL_SECONDS`). The Praxis IDE doorway (`13` LAN-only tools) stays isolated and rejects reverse-proxy headers with `403`.
- **02 · Wave & Session Guardrails:** Numbered `<repo-slug>-NN` Waves, Clean-Seam session rollover hints, stale-worktree warnings, and a four-step **Emoji Launch Card** that matches the real Antigravity composer (`+ New Conversation` · `<Model> Medium` · `Turbo` · `Main Agent` · Environment `Local` or `New Worktree`, then paste `Run handoff <id>`).
- **03 · Zero-Pool API Review, Audit & Plan:** Single-shot, read-only `praxis_cloud_review`, `praxis_visual_audit`, and `praxis_cloud_plan` on the **Gemini API Budget** (never the IDE pools), so Antigravity never pauses for tool approval and a Wave plans, visually audits, or closes out with a short verdict instead of local reviewer fan-out.
- **04 · Relay Room & Live Quota:** A 30-day **Relay Room** for cross-project notes, plus a graph-only 2×3 **Live Quota & Burndown** card (**Gemini** / **Partner** IDE pools and **Gemini API Budget** across `5-Hour` and `7-Day`), gray `prev → now` **Caliper** carets, and a **Model & Connection Errors** panel.
- **05 · `v4.8A` & `v4-9-0` Guardrails & Overwatch:** Single-symbol AST slicing (`ast_slicer.py`, `symbol:<path>#<sym>`) and `[STALE SYMBOL]` Relay/handoff checks (`body_ast_hash`), Hydrogen-first surgeon routing, git-bounded handoff stamps (`git_bounds.py`) with 3-line `gotchas`, trimmed MCP schemas (`15` Nexus `11,194B` / `13` Praxis `6,971B`) via `wire_schemas.py`, `v4-9-0` global **Efficiency & Rework** 4-tile card with role-aware `RW`/`RO` Overwatch columns, and glob-scoped `.agents/rules/` + `docs/FEATURE_SPEC_TEMPLATE.md`.

---

## Install & Verify

Run the public OCI container over zero-stdout `--stdio` (for VS Code, Claude Code, Copilot CLI, or MCP Inspector), launch the local Compose stack, or run self-tests and the zero-leak showcase check:

```bash
# 1. Run public OCI container over --stdio (optional PASS_HASH unlocks private tools)
docker run -i --rm ghcr.io/frankxlt/agy-nexus-mcp:4.4.0 --stdio

# 2. Or start the local Dual-Doorway server + /web Studio via Docker Compose
docker compose up -d

# 3. Verify both MCP doorways, unit tests, and the 0-leak static showcase build
python3 ag_bridge.py --self-test
python3 -m agy_nexus.tools_praxis --self-test
uv run --with pytest --with pytest-asyncio pytest
python3 scripts/build_github_showcase.py --check
# 4. Run from a cloned repository without Docker
python3 ag_bridge.py
```

- **Local IDEs & MCP Registry (`--stdio`)**: Install `io.github.FrankXLT/agy-nexus-mcp` using `ghcr.io/frankxlt/agy-nexus-mcp:4.4.0 --stdio` (VS Code, Claude Code, Copilot CLI, or MCP Inspector):
  ```json
  {
    "mcpServers": {
      "agy-nexus-mcp": {
        "command": "docker",
        "args": ["run", "-i", "--rm", "ghcr.io/frankxlt/agy-nexus-mcp:4.4.0", "--stdio"]
      }
    }
  }
  ```
- **Gemini Web, Mobile & Tasks**: Connect `https://<your-domain>/{PATH_SECRET}/mcp` and unlock on demand with your passphrase.
- **Antigravity IDE (`agy-praxis-mcp`)**: Point `~/.gemini/config/mcp_config.json` to `http://<host>.lan:8765/praxis/<PRAXIS_MCP_TOKEN>/mcp` (or `python3 -m agy_nexus.tools_praxis --stdio`).
- **Studio Web App (`/web`)**: Open `https://<your-domain>/web` (or `/web?demo=1` for sample data).

---

## Hands-Off Antigravity IDE Setup

Set these four options under **Settings → General** so pre-scoped Waves run start to finish without approval stalls:

| Setting | Value | Why it matters |
| :--- | :--- | :--- |
| **Queued Messages** | `Queue` | Holds follow-up messages until the current step finishes instead of interrupting a running tool. |
| **Permission Preset** | `Turbo` | Runs build, test, and git commands hands-off. Also open **Settings → Projects** (and look for a project-override note under **Settings → General**) and clear overrides such as `Auto (Preview)`, which silently beat global Turbo and bring back constant prompts. |
| **Plan Review Policy** | `Always Proceed` | Stops pre-scoped Waves from waiting on manual plan sign-off. For an interactive plan in an un-scoped ad-hoc chat, type the slash command `plan` in the composer. |
| **Browser Javascript Execution Policy** | `Request Review` | Keeps custom browser-script automation gated while local code, test, and terminal Waves run uninterrupted. |

In the **New Conversation** composer, click **`+ New Conversation`**, confirm the Project, pick **`<Model> Medium` · `Turbo` · `Main Agent`** (one clean context window, no extra `swarm-orchestrator` fan-out), set **Environment** (`Ctrl+.`) to **`Local`** (or **`New Worktree`** and immediately switch its branch from `main` to `develop`), then paste `Run handoff <id>`.

---

## Active Models, `28` MCP Tools & Repository Map

AGY-Nexus `v4.4.0` tracks the post-November-30 active model lineup across **Gemini IDE Pool**, **Partner IDE Pool**, and **Gemini API Budget**, routing work across **`28` MCP tools** (`15` **Nexus Server** + `13` **Praxis IDE Tools**) and the **`13`-role helper roster** (`agents/`):

| Surface / Pool | Active Lineup & Capabilities | Details |
| :--- | :--- | :--- |
| **Gemini IDE Pool & API** | **Carbon 4**, **Neon 4**, **Hydrogen 4** | Coordinator & security-boundary **API Code Review / Plan** (`Carbon 4`), UI/charts (`Neon 4`), everyday edits & default **API Code Review / Visual Audit** (`Hydrogen 4`). |
| **Partner IDE Pool** | **Claude Opus**, **Claude Sonnet** | Cross-family Strike-2 debugging, high-risk security audits, and pool-conservation handoffs. |
| **Helper Roster (`agents/`)** | `swarm-orchestrator` (`<250` steps) + `12` subagents (`<=120`) | Routes scouting, tests, and docs to `Hydrogen 4`, UI to `Neon 4`, blueprints/Mode A review to `Carbon 4`, and escalations/failover to `Claude Sonnet` / `Opus`. |
| **Nexus Server (`15` tools)** | Sessions, diffs, visuals, handoffs, Relay, ops | `unlock_sessions`, `lock_bridge`, `list_saved_sessions`, `load_session_into_gemini`, `get_session_tree`, `ask_workspace_readonly`, `inspect_git_diff`, `inspect_visual_artifacts`, `send_handoff_and_resume`, `manage_background_run`, `list_models_and_agents`, `list_relay_headers`, `read_relay_messages`, `mark_relay_status`, `post_relay_message`. |
| **Praxis IDE Tools (`13` tools)** | Code spans, handoffs, Relay, review, audit, plan | `polyglot_map`, `polyglot_search`, `polyglot_outline`, `praxis_handoff_inbox`, `praxis_claim_handoff`, `praxis_update_handoff`, `praxis_read_relay`, `praxis_mark_relay`, `praxis_post_relay`, `praxis_review_bundle`, `praxis_cloud_review`, `praxis_visual_audit`, `praxis_cloud_plan`. |

### Helper Roster (`agents/`) & Studio Controls

| Model Tier | Helper Roles | Primary Focus |
| :--- | :--- | :--- |
| **Carbon 4** | `swarm-orchestrator`, `argon-architect`, `carbon-sentinel` | Thin `< 250`-step orchestration, blueprints, Mode A review, and security **API Code Review**. |
| **Hydrogen 4** | `flash-scout`, `flash-surgeon`, `hydrogen-surgeon`, `flash-auditor` | Fast repo scans, docs/tests, everyday wiring, bounded checks, and default **API Code Review**. |
| **Neon 4** | `neon-surgeon`, `argon-surgeon`, `argon-sentinel` | Quiet UI CSS geometry, charts, complex state machines, and diff-scoped bug/leak audits. |
| **Claude Opus / Sonnet** | `claude-specialist`, `claude-sentinel`, `pool-failover` | Strike-2 escalation fixes, cross-family security audits, and Partner-pool failover. |

Inside `/web` **Analytics**, Row 1 is a balanced two-up strip (**Workload & Cost** beside **Pool Split**, with a single `Target 90 to 10` tick), followed by the graph-only 2-row × 3-column **Live Quota & Burndown** card (**Gemini** / **Partner** `5-Hour` and `7-Day` IDE pools plus **Gemini API Budget** burndown graphs, with the **Limits** popover backed by `GET`/`POST /web/api/budget`), **Caliper share bars** with gray dashed `prev → now` carets, and a bottom **Model & Connection Errors** panel.

### Repository Map

```text
agy-nexus-mcp/
├── ag_bridge.py              # Backward-compatible launcher shim
├── src/agy_nexus/            # Nexus Server (15), Praxis IDE Tools (11), Budget & Run Advisor
├── web/                      # /web Studio (Analytics, Workspace, Relay) & 3-route site shell
├── host_bridge/              # :8098 Host Companion (Agy Launcher & Language Server bridge)
├── .agents/rules/            # Glob-scoped rules (python-backend, web-ui, tests)
├── agents/                   # 13 synced helper role definitions (<= 120 subagent step budgets)
├── skills/                   # Bundled agent skills (agy-nexus-stats, agy-wave-planner, dual-review)
├── scripts/                  # Showcase builder, visual-matrix & bounded-check runners
├── docs/                     # User Guide, Workflows (WF-01..WF-11), Architecture & FEATURE_SPEC_TEMPLATE.md
├── tests/                    # Automated unit, wire-budget, and UI regression suites
├── Dockerfile · docker-compose.yml · server.json · pyproject.toml
└── README.md · CHANGELOG.md · AGENTS.md · SECURITY.md · LICENSE
```

### How It Compares With a Typical Single-Session MCP Server

| Capability | Typical Single-Session MCP | `agy-nexus-mcp` (`v4.4.0`) |
| :--- | :--- | :--- |
| **Doorways** | One shared endpoint | Passphrase-locked remote **Nexus Server** + LAN-only **Praxis IDE Tools** |
| **Quota & Spend** | Untracked | Unified `5h`/`7d` **Live Quota & Burndown** + editable **Gemini API Budget** limits |
| **Code Review & Launch** | Manual copy and paste | Single-shot **API Code Review** (`praxis_cloud_review`) + 4-line **Run Advisor** cards |

See [`AGENTS.md`](AGENTS.md), [`.agents/rules/`](.agents/rules/), [`docs/FEATURE_SPEC_TEMPLATE.md`](docs/FEATURE_SPEC_TEMPLATE.md), [`agents/README.md`](agents/README.md), [`SECURITY.md`](SECURITY.md), and [`ACCESSIBILITY.md`](ACCESSIBILITY.md) for engineering invariants and contributor standards.

---

## License, Attribution & Security Integrity (`GNU AGPLv3`)

`agy-nexus-mcp` is free and open-source software licensed under the **GNU Affero General Public License v3.0 or later (`AGPL-3.0-or-later`)** — see [`LICENSE`](LICENSE) and [`NOTICE`](NOTICE).

- **Always Open & Share-Alike (AGPLv3 §13)**: Anyone running a modified version as a network-accessible MCP or `/web` server must publish the complete corresponding source code under `AGPLv3`.
- **Attribution & Security Integrity (AGPLv3 §7)**: Derivative works must preserve upstream attribution in [`NOTICE`](NOTICE), `/web`, and ASCII outputs, and prominently disclose any change that weakens `PASS_HASH`, `PATH_SECRET`, LAN-only `agy-praxis-mcp` isolation, path sandboxing, or read-only SQLite isolation.

---

## Support

All tools here are free and open—zero paywalls, zero delivery contracts. If this project saves you time, consider tipping via [GitHub Sponsors](https://github.com/sponsors/FrankXLT).

<p align="center"><a href="https://github.com/sponsors/FrankXLT"><picture><source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/FrankXLT/.github/main/sponsors-dark.svg" /><img src="https://raw.githubusercontent.com/FrankXLT/.github/main/sponsors.svg" alt="FrankXLT Supporters Hall of Fame" width="800" /></picture></a></p>
