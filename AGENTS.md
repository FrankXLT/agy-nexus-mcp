# AGENTS.md — AI Coding Assistant & Multi-Agent Architecture Guide

Repository-wide invariants, security boundaries, and multi-agent routing rules for **AGY-Nexus MCP** (`agy-nexus-mcp`). All AI assistants and subagents working in this repository must follow this guide alongside the glob-scoped rules in `.agents/rules/`.

## 1. Package Directory Overview

| Path | Role |
| :--- | :--- |
| `ag_bridge.py` | 75-line backward-compatible root entrypoint shim re-exporting `src/agy_nexus/` |
| `src/agy_nexus/` | Modular FastMCP server (`Nexus` + local `Praxis`), Lease-Only MCP Gate, Polyglot index, telemetry, Relay, and web routes |
| `host_bridge/` | Authenticated `:8098` Host Companion (`agy_host_bridge`, `project_manager`, `bridge_security`) |
| `web/` | Quiet UI 4-theme Analytics & 2-Pane Workspace PWA, `/web/gallery/`, Relay (`web/v9/`), `sw.js`, and `web/site/` |
| `docs/` | Architecture, deployment, workflows, pricing history, and `docs/FEATURE_SPEC_TEMPLATE.md` |
| `scripts/` | Build, verification, and sync utilities (`visual_matrix.py`, `bounded_check.py`, `build_github_showcase.py`, `sync_agents.py`) |
| `tests/` | `pytest` unit and integration regression suites |
| `agents/`, `skills/` | Bundled 13-agent definitions (`agents/*.md`) and domain runbooks (`skills/`) |

## 2. Universal Architecture & Modularity Invariants

- **Praxis-First Navigation**: Query `agy-praxis-mcp` (`polyglot_map`, `polyglot_search`, `polyglot_outline`; legacy `/polyglot/` alias) first for SHA-256 cached `Lstart-Lend` spans before reading full files. Use `praxis_handoff_*` for `<repo-slug>-NN` handoffs, `praxis_*_relay` for selective relay / upward `@gemini` requests, and `praxis_review_bundle` for bounded diff + symbol impact bundles.
- **Modular Size Budget**: Keep cohesive Python modules (`src/agy_nexus/`) and frontend files (`web/`) `<= 500` lines (`650` lines hard split ceiling; `501–650` warning band) and functions/methods `<= 100` lines with zero circular imports and no artificial micro-file sprawl.
- **Root-Directory Hygiene**: Never add new `ag_bridge_*.py` modules or temp/scratch files at the repository root. Place backend code in `src/agy_nexus/`, UI in `web/`, skills in `skills/`, agent templates in `agents/`, docs in `docs/`, scripts in `scripts/`, and tests in `tests/`.
- **Wire & Compactness Guard**: Enforce `< 20 KB` MCP wire budgets (`<= 18.5 KB` inner / `<= 19.8 KB` escaped outer) via `hygiene.py`.

## 3. Security & Container Safety Invariants

- **Zero Hardcoded Secrets & Paths**: Never commit `PATH_SECRET`, `PRAXIS_MCP_TOKEN`, `POLYGLOT_MCP_TOKEN`, `PASS_HASH`, `HOST_BRIDGE_TOKEN`, `SUBDOMAIN_HASH`, API tokens, personal hostnames, private LAN IPs, real domains, or local username paths. Load runtime secrets strictly from `AG_BRIDGE_ENV_FILE` (`~/.config/ag-bridge-mcp/secrets.env`, `0600`).
- **Lease-Only MCP Gate**: All 14 private `agy-nexus-mcp` tools require an explicit per-chat `nxl_` `lease_token` (`lease_policy.require_mcp_lease`); passwords are rejected with `LEASE_REQUIRED`, `send_handoff_and_resume` never auto-mints leases, and strict 1-chat-to-1-lease isolation plus `hygiene.scrub_nxl_tokens` prevent cross-chat token leakage.
- **LAN-Only `/praxis/` Guard**: `/praxis/{PRAXIS_MCP_TOKEN}/mcp` (and legacy `/polyglot/{POLYGLOT_MCP_TOKEN}/mcp`) must enforce constant-time `hmac.compare_digest` and immediately return `403` on reverse-proxy headers, browser `Origin` headers, public `Host` domains, or non-private client IPs.
- **Approved-IP Recovery Password**: Studio password login is restricted to `AGY_RECOVERY_PASSWORD*` (`AGY_RECOVERY_PASSWORD` / `AGY_RECOVERY_PASSWORD_HASH`) + `AGY_RECOVERY_ALLOWED_IPS` (`recovery_auth.is_password_login_allowed`); non-allowlisted / external clients are Passkey-only (`403 RECOVERY_IP_NOT_ALLOWED`).
- **Path Traversal & `0600` State Hygiene**: Canonicalize all workspace, archive, upload, and index paths via `Path.resolve()`, `.is_relative_to(...)`, and `is_sensitive_filename()`. Guard mutable JSON stores with `fcntl.flock` and write sensitive state/scratch/quota/index files with `0600` (`0700` directories).
- **Container & Portainer GitOps Safety**: Never spawn ephemeral/helper containers (`docker run`, `POST /containers/create`) or run in-container `docker exec` builds/restarts. Deploy exclusively via committed code + container restart or `StackGitRedeploy` (`init: true`, explicit `mem_limit`, and zero `runc exec` healthchecks on Synology Kernel 4.4).

## 4. Multi-Agent Routing Summary (`agents/`)

Subagents obey a `<= 120`-step ceiling (`1–2` `OWNED_FILES` per parallel surgeon dispatch) coordinated by a thin `< 250`-step `swarm-orchestrator` (`inherit` / Gemini 4 Carbon in Tab 1):

- **Hydrogen-First Default**: Route everyday multi-file feature/API wiring and `<= 500L` module splits to `hydrogen-surgeon` (`flash` / Gemini 4 Hydrogen); route mechanical edits, CRUD, docs, tests, and version bumps to `flash-surgeon`; delegate `3+`-file recon to `flash-scout` and bounded test/lint/visual verification to `flash-auditor`.
- **Neon & Argon Exceptions**: Use `neon-surgeon` (`pro` / Gemini 4 Neon) for Quiet UI CSS geometry, client state machines, and SVG/ECharts charts; reserve `argon-surgeon` for `1–2` complex concurrency/algorithmic files and `argon-architect` for 1M+ context blueprinting.
- **Mid-Wave vs. Closeout Routing**:
  - *Mid-wave*: Run parallel `1–2`-file `OWNED_FILES` implementation waves on `hydrogen-surgeon` / `flash-surgeon` / `neon-surgeon` with targeted syntax/unit checks; defer heavy adversarial dual-review to wave boundaries or closeout.
  - *Closeout & Dual-Review*: Run `flash-auditor` (regression + `--self-test` + `visual_matrix`) plus shell-free diff-scoped sentinels: Tab 1 Mode A (`argon-sentinel` + `carbon-sentinel`, `0%` Partner usage) or Tab 2 Mode B (`claude-sentinel` + `argon-sentinel`, Claude tabs only). Reserve `claude-specialist` for Tab 2 Strike-2 escalation (or Pool-Conservation `SHIFT_PARTNER`), and `pool-failover` for `quota-router.sh` arbitrage.

| Role Group | Canonical Subagents (`agents/*.md`) |
| :--- | :--- |
| **Recon & Planning** | `flash-scout` (`flash`, `RO+Ex`), `argon-architect` (`pro`, `RO+Ex`) |
| **Surgeons (`1–2` files)** | `hydrogen-surgeon` (`flash`), `flash-surgeon` (`flash`), `neon-surgeon` (`pro`), `argon-surgeon` (`pro`), `claude-specialist` (Tab 2) |
| **Audit & Failover** | `flash-auditor` (`flash`, `RO+Ex`), `pool-failover` (`flash`, `RO+Ex`) |
| **Shell-Free Sentinels** | `argon-sentinel` (`pro`), `carbon-sentinel` (`inherit` Tab 1), `claude-sentinel` (`inherit` Tab 2) |

## 5. Scoped Rules, Templates & Verification

Read the applicable glob-scoped rule file before modifying files in its scope:

- [`.agents/rules/python-backend.md`](.agents/rules/python-backend.md) — `src/agy_nexus/` & `host_bridge/` backend invariants, Lease-Only MCP Gate, wire budgets, and Praxis/Polyglot conventions
- [`.agents/rules/web-ui.md`](.agents/rules/web-ui.md) — `web/` Quiet UI 4-theme parity, PWA/`sw.js` cache discipline, and visual verification rules
- [`.agents/rules/tests.md`](.agents/rules/tests.md) — `tests/` conventions, bounded checks, and fixture hygiene
- [`docs/FEATURE_SPEC_TEMPLATE.md`](docs/FEATURE_SPEC_TEMPLATE.md) — Standard specification template for new features and multi-wave plans

Before committing changes, verify with the regression suite and built-in self-tests:

```bash
uv run --with pytest --with pytest-asyncio pytest
python3 ag_bridge.py --self-test
python3 -m agy_nexus.tools_praxis --self-test
```

For bounded digests or headless visual matrix verification, use `scripts/bounded_check.py` and `scripts/visual_matrix.py`.
