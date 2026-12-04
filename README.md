# AGY-Nexus MCP (v4.9.4)

<!-- mcp-name: io.github.FrankXLT/agy-nexus-mcp -->

[![CI Verification](https://github.com/FrankXLT/agy-nexus-mcp/actions/workflows/ci.yml/badge.svg)](https://github.com/FrankXLT/agy-nexus-mcp/actions/workflows/ci.yml) [![GHCR & MCP Registry](https://img.shields.io/badge/GHCR%20%26%20MCP%20Registry-v4.9.4-blue?logo=docker)](https://github.com/FrankXLT/agy-nexus-mcp/pkgs/container/agy-nexus-mcp) [![License: AGPL-3.0](https://img.shields.io/badge/License-AGPL--3.0-blue.svg)](LICENSE)  
[![Sponsor: Token Tip Jar](https://img.shields.io/badge/Sponsor-Token%20Tip%20Jar-ea4aaa?logo=githubsponsors)](https://github.com/sponsors/FrankXLT) [![Live Hub: Overview · Demo · Docs](https://img.shields.io/badge/Live%20Hub-Overview%20%C2%B7%20Demo%20%C2%B7%20Docs-2563EB.svg)](https://projects.oaworkbench.org/agy-nexus-mcp/)

---

## Why Workstation Coding Needs a Calm Remote Control

Stepping away from a coding workstation during multi-minute agent runs usually forces a bad trade: either leave the IDE running blind and hope a long loop does not stall or quietly drain your weekly quota, or expose interactive shells and ports to the internet. Neither option fits how real development works when builds take minutes, tests need a second pair of eyes, and life pulls you away from the desk.

Letting a single frontier model write code and tests unchecked inside an overgrown chat window does not save time either. As context stretches past a few hundred turns, small misunderstandings compound into context drift, silent model fallbacks, and wasted rework—burning through scarce weekly reasoning pools long before the milestone is ready to ship.

**AGY-Nexus MCP** resolves both problems by acting like a **locked glass observation gallery above your local workshop**. It connects **Google Gemini** on your phone, foldable, or browser—alongside the zero-CDN **Studio** web app—to **Antigravity IDE**, letting you read symbol slices, inspect diffs, check live quota countdowns, and dispatch bounded **Waves** from anywhere while workstation execution tools remain sealed inside your private network.

---

## Four Principles Behind the Design

1. **Separate Remote Observation from Local Execution** — External Gemini clients enter through a tightly scoped observation doorway (`15` remote tools) guarded exclusively by per-chat `nxl_` session leases, while the Studio web app requires WebAuthn Passkeys (`HttpOnly` cookies) or an approved-IP-only recovery password, and the local IDE doorway (`13` workspace tools) rejects proxied or non-private requests outright.
2. **Make Every Quota Pool Visible Every 60 Seconds** — A local host bridge polls live language-server quota snapshots every minute so Studio and remote launch cards always show current `5-Hour` and `7-Day` headroom across **Gemini IDE Pool**, **Partner IDE Pool**, and **Gemini API Budget** without guesswork.
3. **Offload Independent Reviews onto Gemini API Budget** — Single-shot diff reviews, visual audits, and wave plans run against metered **Gemini API Budget** instead of consuming scarce interactive IDE pool slots, catching regressions before another multi-minute loop begins.
4. **Keep Parallel Project Chats in Clean `1:1:1` Lanes** — Each remote lease binds one client chat (`chat_label`), one target repository, and one active conversation in a dedicated `1:1:1` lane, pairing bounded **Waves** and fresh-session rollover hints with calm routing onto fast everyday models.

![AGY-Nexus MCP v4.9.4 — Remote Workstation Control, Live Quota & Burndown, and API Code Review](docs/assets/social-preview.png)

![AGY-Nexus v4.9.4 Analytics View — Pool Split, Live Quota & Burndown, Efficiency & Rework, Caliper Share Bars & Activity Heatmap](docs/assets/dashboard-desktop.png)

![AGY-Nexus v4.9.4 2-Pane Workspace Explorer — Recency Project Rail, Editorial Reader & Capture Gallery](docs/assets/workspace-desktop.png)

<details>
<summary><strong>Mobile Studio Views (<code>390px</code> Analytics &amp; 2-Pane Workspace)</strong></summary>

![AGY-Nexus v4.9.4 Mobile Analytics View](docs/assets/dashboard-mobile.png)
![AGY-Nexus v4.9.4 Mobile Workspace View](docs/assets/workspace-mobile.png)

</details>

---

## Common Terms

Across its MCP payloads, Studio views, and guides, the project uses eight core concepts:

| Term | What It Means in Practice |
| :--- | :--- |
| **Two-Doorway Setup** | Splits remote read-and-dispatch access (`15` **Nexus Server** tools) from private LAN/loopback execution (`13` **Praxis IDE Tools**), keeping host execution unreachable from the public internet. |
| **Passkeys & IP-Gated Recovery** | Protects the Studio web app behind one-tap WebAuthn Passkeys (`HttpOnly SameSite=Strict` cookies) and an optional approved-IP-only recovery password (`AGY_RECOVERY_ALLOWED_IPS`), omitting password controls from external HTML. |
| **Scoped Session Leases** | Mandatory per-chat capability tokens (`nxl_`, SHA-256 `token_digest` storage) approved via a 4-character Studio code with `chat_label`, `read_only` or `read_handoff` scope, configurable `1h–12h` max / `15m–2h` idle revisit timers, and a `Lock All Leases` kill-switch. |
| **Waves & Launch Cards** | Numbered `<repo-slug>-NN` work packages paired with a deterministic 4-step **Emoji Launch Card** matching the Antigravity composer so unattended runs start cleanly. |
| **Clean-Seam Rollover** | Context-hygiene guardrails (`220`/`300` step thresholds) that nudge long sessions to hand off cleanly into a fresh conversation before drift or rework sets in. |
| **Pool Split & Gemini API Budget** | Tracks the balance between interactive **Gemini IDE Pool** / **Partner IDE Pool** usage (`Target 90/10`) and two-window (`5h`/`7d`) **Gemini API Budget** synced to **Gemini IDE Pool** reset clocks for single-shot reviews and visual audits. |
| **Caliper Share Bars** | Compact Studio breakdown bars showing read/write (`RW`/`RO`) role distribution and `▾ 5h` / `△ 7d` window trends across active models and helper roles. |
| **Relay Room** | A persistent 30-day workspace message bus for `@all`, `@gemini`, role, and project mentions with live topbar **Bell** alerts, SSE updates, Web Push, and signed webhooks. |

---

## Quick Navigation & Live Three-Route Hub

Explore the static showcase at [**projects.oaworkbench.org/agy-nexus-mcp/**](https://projects.oaworkbench.org/agy-nexus-mcp/) or jump directly to any repository guide:

| View | Path | Contents |
| :--- | :--- | :--- |
| **Overview** | [`./`](https://projects.oaworkbench.org/agy-nexus-mcp/) | Landing tour, capability highlights, and container quickstart. |
| **Demo** | [`./demo/`](https://projects.oaworkbench.org/agy-nexus-mcp/demo/) | Interactive Studio preview (**Analytics**, **2-Pane Workspace**, and **Relay**) with sample telemetry. |
| **Docs** | [`./docs/`](https://projects.oaworkbench.org/agy-nexus-mcp/docs/) | Searchable technical handbook, architecture diagrams, and `Ctrl+K` / `/` search. |
| **User Guide** | [`docs/GUIDE.md`](docs/GUIDE.md) | Core concepts, Passkey and lease mechanics, Studio walkthrough, and ASCII telemetry samples. |
| **Workflows (`WF-01..WF-11`)** | [`docs/WORKFLOWS.md`](docs/WORKFLOWS.md) | Canonical Common Terms, multi-agent handoff gates, **Relay**, and **Gemini API Budget** flows. |
| **Architecture & Setup** | [`docs/HOW_IT_IS_BUILT.md`](docs/HOW_IT_IS_BUILT.md) · [`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md) | `< 20 KB` wire compaction, **Two-Doorway Setup** isolation, Docker Compose, `--stdio`, and reverse proxy rules. |
| **Changelog (`v4.9.4`)** | [`CHANGELOG.md`](CHANGELOG.md) | Release history and milestone notes through `v4.9.4`. |

---

## Core Engineering Capabilities (`v4.9.4`)

- **01 · Lease-Only Remote Bridge, Passkeys & Approved-IP Recovery (`15` remote tools):** Inspect active coding chats, git diffs, and 7-day signed `/web/media/` and `/web/gallery/` screenshot galleries from Gemini Web, Mobile, or Tasks behind a 100% **Lease-Only MCP Gate** (retiring legacy global `PASS_HASH`, `is_unlocked`, and `try_inline_unlock` from MCP). Each remote chat obtains its own `nxl_` `lease_token` via 4-character Studio approval (`chat_label`, `read_only` vs `read_handoff` scope, configurable `Max Lease Duration` `1h/4h/8h/12h` and `Idle Revisit Window` `15m/30m/1h/2h`, zero auto-minted leases on handoffs, SHA-256 `token_digest` storage, and outbound `nxl_` scrubbing). Studio (`/web`) pairs one-tap **WebAuthn Passkeys** (`HttpOnly SameSite=Strict` cookies) with an **Approved-IP-Only Recovery Password** (`AGY_RECOVERY_ALLOWED_IPS` + `AGY_TRUSTED_PROXIES`), omitting password controls server-side from non-approved HTML (`Vary: Accept-Encoding, Cookie`, `Cache-Control: no-store`) and rejecting unapproved password attempts with `403 RECOVERY_IP_NOT_ALLOWED`, alongside LAN-only `403` isolation on the `13`-tool Praxis doorway.
- **02 · Wave & Session Guardrails:** Numbered `<repo-slug>-NN` Waves, **Clean-Seam Rollover** hints, stale-worktree warnings (`STALE_WORKTREE_WARNING`), Git-bounded handoffs (`gotchas`), single-symbol AST slicing (`symbol:<path>#<sym>` and `[STALE SYMBOL]`), and a deterministic four-step **Emoji Launch Card** matching the Antigravity composer (`+ New Conversation` · `<Model> Medium` · `Turbo` · `Main Agent` · Environment `Local` or `New Worktree`, followed by `Run handoff <id>`).
- **03 · Zero-Pool API Review, Visual Audit & Wave Planning:** Single-shot, read-only `praxis_cloud_review`, `praxis_visual_audit`, and `praxis_cloud_plan` execute against **Gemini API Budget** rather than IDE pools, letting closeout checks run Tier-0 review and visual verification with compact verdicts instead of local multi-agent fan-out.
- **04 · Studio Analytics, 2-Pane Workspace, Relay & Four-Tab Settings:** Inside `/web`, **Analytics** pairs **Steps, Tokens & Est. Value** with **Pool Split** (`Target 90/10`), followed by the `5-Hour` / `7-Day` **Live Quota & Burndown** chart fed by the `60s` **Host Quota Poller** and a 400-day pacer history with telemetry-calibrated baselines, continuous trend-weighted expected curves, exhaustion-capped `+5h`/`+7d` projections, two-window (`5h`/`7d`) **Gemini API Budget** synced to **Gemini IDE Pool** reset clocks, `LIVE` / `100% Standby` / `DEMO` status pills, red `< 20%` low-headroom alerts, and compact clickable legend rows. Directly beneath sits the 4-tile **Efficiency & Rework** card above the **Activity Heatmap**, **Caliper share bars** (`RW`/`RO` role metrics and `▾ 5h`/`△ 7d` carets), and **Model & Connection Errors** with its **Disconnect Detail Drawer**. **2-Pane Workspace** pairs a recency project rail with an editorial reader and capture gallery, **Relay** maintains a 30-day message bus (`@all`, `@gemini`, role/project mentions, always-visible unlocked topbar **Bell**, SSE alerts, RFC 8291 VAPID Web Push, HMAC-SHA256 webhooks), and **Four-Tab Settings** (`Appearance`, `Security`, `Notifications`, `Budget & System`) manages themes, passkeys, per-chat `Active Leases` cards, configurable lease timers, alerts, and two-window budget caps with `< 8 KB` / `< 250 ms` Boot + ETag caching.

---

## Reference Configuration: Environment Variables, Ports & Paths

### Environment Variables

| Variable | Default / Format | Purpose |
| :--- | :--- | :--- |
| `PATH_SECRET` | 48-char random hex | Secret URL path segment for the external **Nexus Server** (`/{PATH_SECRET}/mcp`) and HMAC derivation root for derived tokens. |
| `PRAXIS_MCP_TOKEN` | Derived from `PATH_SECRET` (or explicit override) | Local route token for `/praxis/{PRAXIS_MCP_TOKEN}/mcp` (with backward-compatible `POLYGLOT_MCP_TOKEN` fallback). |
| `AGY_RECOVERY_PASSWORD` / `AGY_RECOVERY_PASSWORD_HASH` | Optional plaintext or 64-hex SHA-256 digest | Studio-only recovery password accepted strictly from client IPs matching `AGY_RECOVERY_ALLOWED_IPS` (issues browser `HttpOnly SameSite=Strict` cookies; never unlocks MCP tools). |
| `AGY_RECOVERY_ALLOWED_IPS` | Comma-separated IPs/CIDRs (empty = disabled) | Client IP/CIDR allowlist for Studio recovery password login; empty/unset enforces a Passkey-only external DOM and `403 RECOVERY_IP_NOT_ALLOWED` on password attempts. |
| `AGY_TRUSTED_PROXIES` | Comma-separated proxy IPs/CIDRs | Reverse-proxy peers trusted when resolving `CF-Connecting-IP` and `X-Forwarded-For` for recovery IP checks and WebAuthn origin checks. |
| `HOST_BRIDGE_TOKEN` | Explicit `>= 32`-char secret or HMAC-derived | Shared `X-Bridge-Token` credential authenticating requests between the MCP server and the host bridge. |
| `AGY_HOST_BRIDGE_URL` | `http://127.0.0.1:8098/agentapi` | Loopback endpoint for **Agy Launcher** actions (`discover`, `new-conversation`, `git-inspect`, `probe_quota`). |
| `AGY_QUOTA_POLL_SECONDS` | `60` (clamped `15–3600`) | Polling interval in seconds for the background **Host Quota Poller** thread. |

### Network Doorways & Listening Ports

| Service / Doorway | Bind & Port | Route / Transport | Access Boundary |
| :--- | :--- | :--- | :--- |
| **Nexus Server** (`ag-bridge-mcp`) | `BIND_HOST` port `8765` | `/{PATH_SECRET}/mcp` or `--stdio` | Public HTTPS via reverse proxy; gated by `PATH_SECRET` and 100% **Lease-Only MCP Gate** (`nxl_` per-chat leases). |
| **Praxis IDE Tools** (`agy-praxis-mcp`) | `BIND_HOST` port `8765` | `/praxis/{PRAXIS_MCP_TOKEN}/mcp` or `--stdio` | Private LAN / loopback only; rejects `Origin`, reverse-proxy headers, public `Host` headers, and non-private IPs (`403`). |
| **Agy Launcher & Quota Poller** (`agy-host-bridge`) | `127.0.0.1:8098` | `/agentapi` | Host loopback only; requires constant-time `X-Bridge-Token` (`HOST_BRIDGE_TOKEN`). |
| **Studio Web App** (`/web`) | `BIND_HOST` port `8765` | `/web`, `/web?demo=1`, `/web/media/`, `/web/gallery/` | Protected by `HttpOnly SameSite=Strict` cookies, WebAuthn Passkeys (Passkey-only DOM off allowlisted IPs), approved-IP recovery passwords, and 7-day signed media URLs. |

### Repository & Runtime Paths

| Path | Role |
| :--- | :--- |
| `ag_bridge.py` | Backward-compatible launcher shim for server startup and `--self-test`. |
| `src/agy_nexus/` | **Nexus Server** (`15` tools), **Praxis IDE Tools** (`13` tools), `lease_policy.py`, `recovery_auth.py`, Passkey store, Push notifications, and budget tracking. |
| `web/` | `/web` Studio (**Analytics**, **2-Pane Workspace**, **Relay**), auth boot gate, `v9_lease_ui.js`, `sw.js`, and 3-route static shell. |
| `host_bridge/` | `:8098` **Agy Launcher**, `agy-quota-poller` (`Host Quota Poller`), and Language Server bridge. |
| `.agents/rules/` | Glob-scoped engineering rules (`python-backend`, `web-ui`, `tests`). |
| `agents/` | `13` synced helper role definitions (`<= 120` subagent step budgets). |
| `skills/` | Bundled skills (`agy-nexus-stats`, `agy-wave-planner`, `dual-review`). |
| `scripts/` | Asset bundler, static showcase builder, headless visual matrix, and bounded check runners. |
| `docs/` | `GUIDE.md`, `WORKFLOWS.md`, `HOW_IT_IS_BUILT.md`, `DEPLOYMENT.md`, `FEATURE_SPEC_TEMPLATE.md`, and `assets/`. |
| `tests/` | Unit, wire-budget, Passkey/notification, and UI test suites. |
| `~/.config/ag-bridge-mcp/secrets.env` | External `0600` environment file generated by `scripts/init_secrets.py`. |

---

## Install & Verify

Run the public OCI container over zero-stdout `--stdio` (for VS Code, Claude Code, Copilot CLI, or MCP Inspector), launch the local Compose stack, or execute verification checks:

```bash
# 1. Run public OCI container over --stdio (private MCP tools require a per-chat nxl_ lease_token)
docker run -i --rm ghcr.io/frankxlt/agy-nexus-mcp:4.9.4 --stdio

# 2. Or start the local Two-Doorway server + /web Studio via Docker Compose
docker compose up -d

# 3. Verify both MCP doorways, unit tests, and the zero-leak static showcase build
python3 ag_bridge.py --self-test
python3 -m agy_nexus.tools_praxis --self-test
uv run --with pytest --with pytest-asyncio pytest
python3 scripts/build_github_showcase.py --check

# 4. Run directly from a cloned repository without Docker
python3 ag_bridge.py
```

| Client / Mode | Connection Configuration |
| :--- | :--- |
| **Local IDEs & MCP Registry (`--stdio`)** | Configure `io.github.FrankXLT/agy-nexus-mcp` using `docker run -i --rm ghcr.io/frankxlt/agy-nexus-mcp:4.9.4 --stdio`. |
| **Gemini Web, Mobile & Tasks** | Connect `https://<your-domain>/{PATH_SECRET}/mcp` and approve a per-chat `nxl_` lease (`read_only` or `read_handoff`) from Studio. |
| **Antigravity IDE (`agy-praxis-mcp`)** | Point `~/.gemini/config/mcp_config.json` to `http://<host>.lan:8765/praxis/<PRAXIS_MCP_TOKEN>/mcp` (or `python3 -m agy_nexus.tools_praxis --stdio`). |
| **Studio Web App (`/web`)** | Open `https://<your-domain>/web` (or `/web?demo=1` for offline sample telemetry). |

```json
{
  "mcpServers": {
    "agy-nexus-mcp": {
      "command": "docker",
      "args": ["run", "-i", "--rm", "ghcr.io/frankxlt/agy-nexus-mcp:4.9.4", "--stdio"]
    }
  }
}
```

---

## Hands-Off Antigravity IDE Setup

Configure these four options under **Settings → General** once so pre-scoped Waves run start to finish without approval stalls:

| Setting | Value | Operational Effect |
| :--- | :--- | :--- |
| **Queued Messages** | `Queue` | Holds follow-up messages until the active step completes instead of interrupting a running tool. |
| **Permission Preset** | `Turbo` | Runs build, test, and git commands uninterrupted. Inspect **Settings → Projects** (and any project-override note under **Settings → General**) to clear overrides such as `Auto (Preview)` that restore manual prompts. |
| **Plan Review Policy** | `Always Proceed` | Prevents pre-scoped Waves from pausing on manual plan sign-off. In ad-hoc chats, invoke the slash command `plan` when interactive planning is desired. |
| **Browser Javascript Execution Policy** | `Request Review` | Keeps custom browser-script automation gated while local code, test, and terminal Waves proceed unattended. |

In the **New Conversation** composer, click **`+ New Conversation`**, confirm the Project, select **`<Model> Medium` · `Turbo` · `Main Agent`** (one clean context window without extra `swarm-orchestrator` fan-out), set **Environment** (`Ctrl+.`) to **`Local`** (or **`New Worktree`** and immediately switch its branch from `main` to `develop`), and paste `Run handoff <id>`.

---

## Active Models, `28` MCP Tools & `13` Synced Subagent Roles

AGY-Nexus `v4.9.4` tracks the active model lineup across **Gemini IDE Pool**, **Partner IDE Pool**, and **Gemini API Budget**, orchestrating **`28` MCP tools** (`15` **Nexus Server** + `13` **Praxis IDE Tools**) alongside **`13` synced subagent roles** under `agents/`:

| Tier / Pool | Active Lineup & Scope | Details |
| :--- | :--- | :--- |
| **Gemini IDE Pool & API** | **Carbon 4**, **Neon 4**, **Hydrogen 4** | Coordinator and security-boundary **API Code Review / Plan** (`Carbon 4`), UI and charts (`Neon 4`), everyday edits and default **API Code Review / Visual Audit** (`Hydrogen 4`). |
| **Partner IDE Pool** | **Claude Opus**, **Claude Sonnet** | Cross-family Strike-2 debugging, high-risk security audits, and pool-conservation handoffs. |
| **Subagent Roster (`13` roles)** | `swarm-orchestrator` (`<250` steps) + `12` subagents (`<=120`) | Routes scouting, tests, and docs to `Hydrogen 4`, UI to `Neon 4`, blueprints and Mode A review to `Carbon 4`, and escalations/failover to `Claude Sonnet` / `Opus`. |
| **Nexus Server (`15` tools)** | Sessions, diffs, visuals, handoffs, **Relay**, ops | `unlock_sessions`, `lock_bridge`, `list_saved_sessions`, `load_session_into_gemini`, `get_session_tree`, `ask_workspace_readonly`, `inspect_git_diff`, `inspect_visual_artifacts`, `send_handoff_and_resume`, `manage_background_run`, `list_models_and_agents`, `list_relay_headers`, `read_relay_messages`, `mark_relay_status`, `post_relay_message`. |
| **Praxis IDE Tools (`13` tools)** | Code spans, handoffs, **Relay**, review, audit, plan | `polyglot_map`, `polyglot_search`, `polyglot_outline`, `praxis_handoff_inbox`, `praxis_claim_handoff`, `praxis_update_handoff`, `praxis_read_relay`, `praxis_mark_relay`, `praxis_post_relay`, `praxis_review_bundle`, `praxis_cloud_review`, `praxis_visual_audit`, `praxis_cloud_plan`. |

### Synced Subagent Roles (`agents/`)

| Model Tier | Role Identifiers | Primary Responsibility |
| :--- | :--- | :--- |
| **Carbon 4** | `swarm-orchestrator`, `argon-architect`, `carbon-sentinel` | Thin `< 250`-step orchestration, blueprints, Mode A review, `praxis_cloud_plan`, and security **API Code Review**. |
| **Hydrogen 4** | `flash-scout`, `flash-surgeon`, `hydrogen-surgeon`, `flash-auditor` | Fast repo scans, docs/tests, everyday wiring, bounded checks, default **API Code Review**, and `praxis_visual_audit`. |
| **Neon 4** | `neon-surgeon`, `argon-surgeon`, `argon-sentinel` | Quiet UI CSS geometry, charts, complex state machines, and diff-scoped bug/leak audits. |
| **Claude Opus / Sonnet** | `claude-specialist`, `claude-sentinel`, `pool-failover` | Strike-2 escalation fixes, cross-family security audits, and Partner-pool failover. |

### Comparison With a Typical Single-Session MCP Server

| Capability | Typical Single-Session MCP | `agy-nexus-mcp` (`v4.9.4`) |
| :--- | :--- | :--- |
| **Doorways & Auth** | One shared endpoint | **Two-Doorway Setup**: 100% **Lease-Only MCP Gate** (`nxl_` per-chat `read_only` / `read_handoff` leases) on **Nexus Server** (`15` tools) + WebAuthn Passkey & IP-gated recovery Studio (`/web`) + LAN-only **Praxis IDE Tools** (`13` tools). |
| **Quota, Spend & Efficiency** | Untracked | `60s` **Host Quota Poller**, 400-day pacer history & unified `5h`/`7d` **Live Quota & Burndown**, compact clickable legend rows, **Pool Split**, two-window (`5h`/`7d`) **Gemini API Budget** caps synced to Google Pool reset clocks, **Efficiency & Rework**, and **Relay** / push alerts. |
| **Review, Audit & Planning** | Manual copy and paste | Single-shot `praxis_cloud_review`, `praxis_visual_audit`, `praxis_cloud_plan` + 4-step **Run Advisor** launch cards and **Clean-Seam Rollover**. |

See [`AGENTS.md`](AGENTS.md), [`.agents/rules/`](.agents/rules/), [`docs/FEATURE_SPEC_TEMPLATE.md`](docs/FEATURE_SPEC_TEMPLATE.md), [`agents/README.md`](agents/README.md), [`SECURITY.md`](SECURITY.md), and [`ACCESSIBILITY.md`](ACCESSIBILITY.md) for engineering invariants and contributor standards.

---

## License, Attribution & Security Integrity (`GNU AGPLv3`)

`agy-nexus-mcp` is free and open-source software licensed under the **GNU Affero General Public License v3.0 or later (`AGPL-3.0-or-later`)** — see [`LICENSE`](LICENSE) and [`NOTICE`](NOTICE).

- **Always Open & Share-Alike (AGPLv3 §13)**: Anyone running a modified version as a network-accessible MCP or `/web` server must publish the complete corresponding source code under `AGPLv3`.
- **Attribution & Security Integrity (AGPLv3 §7)**: Derivative works must preserve upstream attribution in [`NOTICE`](NOTICE), `/web`, and ASCII outputs, and prominently disclose any change that weakens `nxl_` per-chat lease isolation, `AGY_RECOVERY_ALLOWED_IPS` / Passkey Studio auth, `PATH_SECRET`, LAN-only `agy-praxis-mcp` isolation, path sandboxing, or read-only SQLite isolation.

---

## Support

All tools here are free and open—zero paywalls, zero delivery contracts. If this project saves you time, consider tipping via [GitHub Sponsors](https://github.com/sponsors/FrankXLT).

<p align="center"><a href="https://github.com/sponsors/FrankXLT"><picture><source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/FrankXLT/.github/main/sponsors-dark.svg" /><img src="https://raw.githubusercontent.com/FrankXLT/.github/main/sponsors.svg" alt="FrankXLT Supporters Hall of Fame" width="800" /></picture></a></p>
