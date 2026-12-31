# Tools, Roles & Price Book

Complete technical reference for **AGY-Nexus MCP (`v5.6.4`)**: all **28 MCP tools** across both doorways, the **12 synced subagent roles**, runtime environment variables and state paths, HTTP/ASGI ports and endpoints, the active US subscription & API rate book, and terminal telemetry formats.

---

## 28 MCP Tools

AGY-Nexus separates remote observation from local execution across two isolated doorways:

- **`Remote (/mcp)` (`ag-bridge-mcp`, `15` tools)** — Stateless Streamable HTTP at `/{PATH_SECRET}/mcp`, gated by `PATH_SECRET` (`48` hex chars) and **100% Lease-Only MCP** (`nxl_` `1:1:1` per-chat leases).
- **`Local (/praxis/)` (`agy-praxis-mcp`, `13` tools)** — Zero-lease workstation endpoint at `/praxis/{PRAXIS_MCP_TOKEN}/mcp` (plus `/polyglot/` compatibility), restricted to direct LAN/loopback clients (`403` on reverse-proxy headers, browser `Origin`, or public hosts).

| Tool | Doorway | Category | Access | Description |
| :--- | :--- | :--- | :--- | :--- |
| `unlock_sessions` | Remote (/mcp) | Session & Access | Read | Verify an active per-chat `nxl_` lease or initiate a Studio 4-character match-code approval (`read_only`, `read_handoff`, or `new_project:<slug>` greenfield cold-start & zero-session project mount) with home-project stats. |
| `lock_bridge` | Remote (/mcp) | Session & Access | Write | Revoke only the calling chat's `nxl_` session lease (`session_leases.json`), leaving unrelated concurrent chats active. |
| `list_saved_sessions` | Remote (/mcp) | Session & Access | Read | List recent Antigravity conversations scoped to the leased home project with `task.md` and `walkthrough.md` previews. |
| `load_session_into_gemini` | Remote (/mcp) | Session & Access | Read | Load scoped session status, git summary, `last_seen_step` delta slices, image pins, 7-day signed `/web/media/` and `/web/gallery/` links, docs, and recent transcript turns. |
| `ask_workspace_readonly` | Remote (/mcp) | Workspace & Media | Read | Read scoped files, line ranges, AST `symbol:` slices, `transcript:latest`, or code/symbol search results within the leased workspace. |
| `inspect_git_diff` | Remote (/mcp) | Workspace & Media | Read | Inspect git branch, short status, untracked files, `git_tree_hash` fast-path delta slices, and paginated diffs via a 64-line Unicode terminal sanitizer. |
| `inspect_visual_artifacts` | Remote (/mcp) | Workspace & Media | Read | Return 7-day signed `/web/media/` and `/web/gallery/` URLs, surfaced image pin `(x_pct, y_pct)` coordinates with optional notes, and optional `< 20 KB` WebP previews (`max_edge=840px`) or region zooms. |
| `praxis_review_bundle` | Local (/praxis/) | Workspace & Media | Read | Write a bounded `review_diff.patch` (`0600`) to scratch and return `< 18 KB` diff stats, enclosing symbol spans, and `>500L` hygiene warnings. |
| `send_handoff_and_resume` | Remote (/mcp) | Handoffs & Notes | Write | Stage a `<repo-slug>-NN` handoff, dispatch `execution_target='background_api_run'`, or resume via host companion with a 4-step Launch Card (`read_handoff` lease required; never auto-mints leases). |
| `list_relay_headers` | Remote (/mcp) | Handoffs & Notes | Read | List scoped 30-day cross-project note headers (`all`, `group`, `<group-tag>` (with or without `@`), `directed`, `gemini`, or `<project>`) alongside a compact project status strip. |
| `read_relay_messages` | Remote (/mcp) | Handoffs & Notes | Write | Fetch full Project Notes entries by explicit `rly-NNNN` IDs within the `< 20 KB` wire budget and mark unseen notes as read. |
| `mark_relay_status` | Remote (/mcp) | Handoffs & Notes | Write | Update Project Notes receipt status (`read`, `accepted`, `skipped`, or `replied`) and optionally link a `<repo-slug>-NN` handoff ID. |
| `post_relay_message` | Remote (/mcp) | Handoffs & Notes | Write | Post, supersede, or retract a structured cross-project note (`@all` (default), `@<group>`, `@gemini`, role, or `<project>`) in the 30-day Project Notes feed. |
| `praxis_handoff_inbox` | Local (/praxis/) | Handoffs & Notes | Read | Return a `< 4 KB` compact 1-line header inbox summary of local `<repo-slug>-NN` handoffs filtered by workspace and status alongside pending directed Project Notes IDs. |
| `praxis_claim_handoff` | Local (/praxis/) | Handoffs & Notes | Write | Claim a `STAGED` handoff for the active IDE chat (`IN_WORK`), running seam, stale-worktree, and `[STALE SYMBOL]` pointer checks. |
| `praxis_update_handoff` | Local (/praxis/) | Handoffs & Notes | Write | Update handoff state; `COMPLETED` records an optional 3-line `gotchas` debrief, verifies workflow docs, and emits a `git_bounds` receipt. |
| `praxis_read_relay` | Local (/praxis/) | Handoffs & Notes | Write | Read explicit `rly-NNNN` Project Notes entries from the IDE workspace without full-feed scanning and update unseen read state. |
| `praxis_mark_relay` | Local (/praxis/) | Handoffs & Notes | Write | Set local Project Notes receipt status (`read`, `accepted`, `skipped`, or `replied`) with an optional `linked_handoff_id`. |
| `praxis_post_relay` | Local (/praxis/) | Handoffs & Notes | Write | Post an upward `@gemini` request (`QUESTION`) or cross-project note directly from the local IDE workspace. |
| `get_session_tree` | Remote (/mcp) | Telemetry & Cloud | Read | Render the copy-ready 76-column project/chat/handoff/session ID hierarchy with optional compact quota and usage stats. |
| `manage_background_run` | Remote (/mcp) | Telemetry & Cloud | Read | Manage headless `api_run` / `list` / `status` / `tail` / `stop` jobs or inspect `stats`, `telemetry`, `models`, `sessions`, and `export_notebook`. |
| `list_models_and_agents` | Remote (/mcp) | Telemetry & Cloud | Read | Return the synced 12-role agent roster, skills, rules, live quota status, model drift check, and catalog sync metadata. |
| `praxis_cloud_review` | Local (/praxis/) | Telemetry & Cloud | Read | Run single-shot Gemini API diff and symbol impact review (`< 4 KB` verdict) charged to Gemini API Budget (`0%` IDE pool cost). |
| `praxis_visual_audit` | Local (/praxis/) | Telemetry & Cloud | Read | Run single-shot Gemini API visual inspection (`< 4 KB` verdict) across `1–6` local PNG/WebP captures at `0%` IDE pool cost. |
| `praxis_cloud_plan` | Local (/praxis/) | Telemetry & Cloud | Read | Generate a single-shot Gemini API wave plan (`< 6 KB`) across up to `12` target files at `0%` IDE pool cost. |
| `polyglot_map` | Local (/praxis/) | Praxis Code Index | Read | Build or read the SHA-256 cached `< 18 KB` repository file and symbol map for a workspace. |
| `polyglot_search` | Local (/praxis/) | Praxis Code Index | Read | Search indexed symbol names, keys, and `Lstart-Lend` spans across the workspace without reading full files. |
| `polyglot_outline` | Local (/praxis/) | Praxis Code Index | Read | Return `Lstart-Lend` symbol spans for a file, or an `O(1)` single-symbol AST slice via `symbol=`. |

### Lease Scopes, Wire Budget & Call Governance

| Constraint | Value / Rule | Enforcement Point |
| :--- | :--- | :--- |
| **Per-Chat Lease Scopes** | `read_only` (standing or timed inspection) vs. `read_write` / `read_handoff` (timed `send_handoff_and_resume`, `export_notebook`, `stop`) | `lease_policy.require_mcp_lease` + `dual_leases.py` (`nxl_` SHA-256 `token_digest` only) |
| **Greenfield & Zero-Session Mount** | `new_project:<slug>` match-code approval -> host bridge `ensure-project` on approve -> zero-session project mount (`allow_zero_session_project=True`, auto-binds first session) | `lease_discovery.py`, `lease_requests.py`, `lease_policy.py` (fails closed on `transcript:` / `brain:` URIs) |
| **Lease Lifetimes** | Standing Read-Only (active until revoked) + 2h · 4h · 8h timed duration pills and 1h · 2h · 4h idle revisit timers (backend allows 1h–12h / 15m–4h) | `session_leases.json` (`0600`), atomic `fcntl.flock` + `os.replace` |
| **MCP Wire Budget** | `< 20 KB` total (`<= 18.5 KB` raw inner JSON / `<= 19.8 KB` escaped outer JSON) | `hygiene.compact_payload_to_wire_budget` + `scrub_nxl_tokens` |
| **Plain-Prose Mobile Translation** | No grey inline backtick pills for internal identifiers, parameter flags, error codes, or file paths; backticks reserved strictly for copy-paste runnable commands | `reply_guidance.py` (`PLAIN_PROSE_TRANSLATION_RULE`, `ERROR_REPLY_GUIDANCE`) |
| **Sequential Turn Cap** | Sequential read-only calls only (`1` call at a time, up to `4` hops/turn; never parallel) | `mcp` FastMCP instructions (`tools_session`, `tools_workspace`) |

### Key Tool Parameter & URI Reference

| Tool / Parameter | Accepted Values / Prefixes | Notes |
| :--- | :--- | :--- |
| `ask_workspace_readonly` (`file_subpath`) | `path/to/file.py`, `outline:<file>`, `symbol:<file>#<sym>`, `workflow:baseline`, `transcript:latest`, `brain:<artifact>`, `image:<target>` | Supports comma-separated batching up to `12` items; enforces home-project lease boundaries (`LEASE_SCOPE_MISMATCH` outside scope). |
| `manage_background_run` (`action`) | `status`, `tail`, `stop`, `list`, `api_run`, `stats`, `telemetry`, `models`, `sessions`, `export_notebook` | `stats` supports `period` (`last_7d`, `last_30d`, `last_90d`, `mtd`, `qtd`, `ytd`) and `style` (`default`, `quick`, `rich`); `api_run`, `stop`, and `export_notebook` require `read_handoff`. |
| `send_handoff_and_resume` (`handoff_mode`) | `feature_update`, `new_project`, `bug_or_visual_fix`, `prototype`, `release_closeout` | `execution_mode='auto'` selects Tier 1 fast path or Tier 2 full multi-agent plan + dual-review; `prototype` routes to `rapid-prototyper` (`Gemini Helium`) for standalone scratch UI prototypes and new isolated test files (`Keep Worktree OFF` allowed when standalone; isolated worktree optional unless editing shared tracked files or running parallel writers); supports `execution_target='background_api_run'` and `resume_headless=False`. |
| `list_relay_headers` (`scope`) | `all`, `group`, `<group-tag>` (with or without `@`), `directed`, `gemini`, or `<project>` | `praxis_handoff_inbox` surfaces pending directed Project Notes (`rly-NNNN`) IDs so IDE sessions read only targeted entries. |

---

## 12 Subagent Roles

All 12 canonical definitions live in [`agents/`](../agents/README.md) and sync to `~/.gemini/config/agents/` via `python3 scripts/sync_agents.py --apply` (audit parity with `--check`). Subagents enforce a `<= 120`-step ceiling (`<= 60` steps for shell-free sentinels) while `swarm-orchestrator` operates under `< 250` steps.

| Role Identifier | `model` Arg | Target Tier | Effort | Tools | Primary Scope |
| :--- | :---: | :--- | :---: | :--- | :--- |
| `swarm-orchestrator` | `inherit` | Gemini 4 Carbon | Medium | Main Agent | Thin `< 250`-step Dual-Tab coordinator and wave router. |
| `lead-architect` | `pro` | Gemini 4 Carbon | High | `RO+Ex` | 1M+ context blueprinting, schema design, and `OWNED_FILES` partitioning. |
| `repo-scout` | `flash` | Gemini Helium | Medium | `RO+Ex` | Bounded `3–10`-file read-only searches (`20–50` steps), AST symbol slicing, and directory mapping (escalate `10+`-file architectural audits to `lead-architect` on Carbon High). |
| `test-auditor` | `flash` | Gemini 4 Hydrogen | Low | `RO+Ex` | Single closeout pass: bounded `pytest`, `--self-test`, showcase check, visual matrix, Strong-Spec prototype audits. |
| `gemini-surgeon` | `flash` | Gemini 4 Hydrogen | High | `RW+Ex` | Default everyday HTML, CSS, DOM wiring, API routes, Python modules, tests, docs, and `<= 500L` splits. |
| `gemini-specialist` | `pro` | Gemini 4 Neon | Medium | `RW+Ex` | Intricate SVG/ECharts geometry, multi-viewport grid math, and deep concurrency/state-machine modules (`1–2` files). |
| `rapid-prototyper` | `flash` | Gemini Helium | High | `RW+Ex` | Unlocked first-pass prototyping for standalone scratch UI prototypes and new isolated test files (`Keep Worktree OFF` allowed when standalone; isolated worktree optional unless editing shared tracked files or running parallel writers) under Strong-Spec Guardrail Contract prior to Carbon + Hydrogen/Neon promotion. |
| `partner-specialist` | `pro` | Claude Sonnet 5.5 | Medium | `RW+Ex` | Explicit-binding Strike-2 escalation fixes (`< 3k` token briefs) and primary implementer under `SHIFT_PARTNER`. |
| `partner-backup` | `flash` | Claude Sonnet 5.5 | Medium | `RO+Ex` | Queries `quota-router.sh` for Partner Pool / Gemini Helium failover routing. |
| `primary-sentinel` | `pro` | Gemini 4 Carbon | High | `RO` (shell-free) | Explicit-binding Mode A intra-Google security, auth, and contract gate (`0%` Partner cost). |
| `secondary-sentinel` | `pro` | Gemini 4 Neon | High | `RO` (shell-free) | Diff-scoped race condition, resource leak, and 6-point invariant auditor. |
| `partner-sentinel` | `pro` | Claude Sonnet 5.5 | High | `RO` (shell-free) | Explicit-binding Mode B cross-family auth, crypto, and `/dual-review` security gate. |

> **Legacy & Wildcard Alias Rollup:** For historical telemetry and backward compatibility (`src/agy_nexus/role_aliases.py`), superseded template names (`argon-architect`, `flash-scout`, `flash-auditor`, `flash-surgeon`/`hydrogen-surgeon`, `neon-surgeon`/`argon-surgeon`, `claude-specialist`, `pool-failover`, `carbon-sentinel`, `argon-sentinel`, `claude-sentinel`), wildcard tokens (`research`, `*-sentinel`, `*-surgeon`), and `s1_sub_*` variants roll up deterministically into the canonical 12-role roster while keeping `Gemini 4 Hydrogen` (`gemini-surgeon`, `test-auditor`) and `Gemini Helium` (`repo-scout`, `rapid-prototyper`) distinct (see [`agents/README.md`](../agents/README.md)).

### Routing & Verification Discipline

- **Hydrogen-First Everyday Routing + Helium Scout & Unlocked Standalone Prototyping**: Everyday HTML, CSS, DOM wiring, API routes, tests, docs, and cohesive `<= 500`-line Python modules (`1–2` owned files/dispatch) route to `gemini-surgeon` (`Gemini 4 Hydrogen`), keeping `gemini-specialist` (`Gemini 4 Neon`) reserved for intricate SVG/ECharts geometry, multi-viewport grid math, or deep concurrency/state-machine modules. `repo-scout` runs on `Gemini Helium` (`Medium` effort) for bounded `3–10`-file read-only searches (`20–50` steps), escalating `10+`-file architectural audits to `lead-architect` (`Carbon High`). `rapid-prototyper` (`Gemini Helium`, `High` effort, `prototype` mode) is unlocked for standalone scratch UI prototypes and new isolated test files even when isolated worktrees are disabled (`Keep Worktree OFF` allowed when standalone; isolated worktree optional unless editing shared tracked files or running parallel writers), while preserving the **Strong-Spec Guardrail Contract** (`test-auditor` audit before `lead-architect` + `gemini-surgeon`/`gemini-specialist` promotion).
- **Shell-Free Sentinels & Explicit Bindings**: `primary-sentinel`, `secondary-sentinel`, and `partner-sentinel` run without shell access (`<= 60` steps), auditing `review_diff.patch` (`praxis_review_bundle`) and `Lstart-Lend` symbol spans (`polyglot_outline`) only. `partner-specialist`, `primary-sentinel`, and `partner-sentinel` declare `modelBinding: explicit` (`model: pro` for Antigravity YAML loader compliance).
- **Tab Affinity & Dual-Review**: Mode A (`primary-sentinel` + `secondary-sentinel`) executes at `0%` Partner usage in Gemini-pinned Tab 1; Mode B (`partner-sentinel` + `secondary-sentinel`) and `partner-specialist` target Claude Sonnet 5.5 in Tab 2.

---

## Environment Variables & Paths

### Environment Variables

| Variable | Default / Format | Purpose |
| :--- | :--- | :--- |
| `AG_BRIDGE_ENV_FILE` | `/config/secrets.env` (fallback `~/.config/ag-bridge-mcp/secrets.env`) | External `0600` credential file loaded at startup. |
| `SUBDOMAIN_HASH` | 12 hex chars | Random subdomain prefix (`ag-{SUBDOMAIN_HASH}.<your-domain>`). |
| `AG_BRIDGE_DOMAIN` / `AG_BRIDGE_PUBLIC_URL` | `https://ag-{SUBDOMAIN_HASH}.<your-domain>` | Public HTTPS origin (without `PATH_SECRET`) for 7-day signed `/web/media/` and gallery links. |
| `AG_BRIDGE_OVERWATCH_URL` | *(optional; falls back to `AG_BRIDGE_PUBLIC_URL`)* | Dedicated HTTPS host for `/web` Studio app install and `workspace_url` deep links. |
| `PATH_SECRET` | 48 hex chars (`192` bits) | Secret URL path segment for `/{PATH_SECRET}/mcp` and HMAC derivation root. |
| `PRAXIS_MCP_TOKEN` | `HMAC-SHA256(PATH_SECRET, "agy-praxis-mcp-v1")[:48]` | Local IDE doorway token for `/praxis/{PRAXIS_MCP_TOKEN}/mcp` (`POLYGLOT_MCP_TOKEN` compat). |
| `AGY_RECOVERY_PASSWORD` / `AGY_RECOVERY_PASSWORD_HASH` | Optional UTF-8 password or 64-hex SHA-256 | Emergency Studio password accepted strictly from `AGY_RECOVERY_ALLOWED_IPS` (`403` elsewhere). |
| `AGY_RECOVERY_ALLOWED_IPS` | Comma-separated IPs/CIDRs *(default empty)* | Client IP allowlist gating Studio recovery password UI; empty enforces Passkey-only external DOM. |
| `AGY_TRUSTED_PROXIES` | Comma-separated proxy IPs/CIDRs | Reverse-proxy peers trusted for `CF-Connecting-IP` / `X-Forwarded-For` and Passkey origin checks. |
| `HOST_BRIDGE_TOKEN` | 64 hex chars (`>= 32` chars) | Constant-time `X-Bridge-Token` authenticating `:8098/agentapi` calls. |
| `AGY_HOST_BRIDGE_URL` | `http://127.0.0.1:8098/agentapi` | Loopback URL used by the MCP server to reach the host companion and quota poller. |
| `BIND_HOST` / `BIND_PORT` | `0.0.0.0` / `8765` | Listen address and port for the `agy-nexus-mcp` ASGI server. |
| `HOST_BRIDGE_BIND_HOST` / `HOST_BRIDGE_BIND_PORT` | `127.0.0.1` / `8098` | Listen address and port for `host_bridge/agy_host_bridge.py`. |
| `HOST_BRIDGE_ALLOWED_CIDRS` | `127.0.0.0/8,::1/128,172.16.0.0/12` | Peer CIDR allowlist enforced on `:8098/agentapi`. |
| `TTL_SECONDS` / `MIN_TTL_SECONDS` | `7200` / `300` | Studio Passkey/recovery cookie session lifetime bounds in seconds. |
| `AGY_QUOTA_POLL_SECONDS` | `60` (clamped `15–3600`) | Polling interval in seconds for the background `agy-quota-poller` thread. |
| `GEMINI_API_KEY` | *(optional)* | Enables `praxis_cloud_review`, `praxis_visual_audit`, and `praxis_cloud_plan` on Gemini API Budget. |
| `AGY_DATA_DIR` / `AGY_BG_DIR` | `~/.gemini/antigravity` / `.../sidecar_data/ag-bridge-bg` | Antigravity state root and `0600` sidecar state directory (`session_leases.json`, quota, Project Notes). |
| `AGY_WORKSPACE_DIR` | `~/agentic_workspace` | Workspace umbrella containing `projects/`, `workbooks/`, and `configuration/`. |
| `MAX_FILE_CHARS` / `MAX_TOTAL_FILE_CHARS` / `MAX_DIFF_CHARS` | `48000` / `120000` / `40000` | Context window and diff pagination budgets for remote reads. |
| `ENFORCE_MODULAR_HYGIENE` / `TARGET_FILE_LINES` / `HARD_MAX_FILE_LINES` | `true` / `500` / `650` | Modular line-budget guardrails enforced on handoffs and review bundles. |

### Persistent State & Repository Paths

| Path | Mode / Scope | Role |
| :--- | :--- | :--- |
| `~/.config/ag-bridge-mcp/secrets.env` | `0600` (outside Git) | Secrets and deployment overrides generated by `scripts/init_secrets.py`. |
| `~/.gemini/antigravity/sidecar_data/ag-bridge-bg/` | `0700` dir / `0600` JSON | Atomic `fcntl.flock` stores (`session_leases.json`, `lease_requests.json`, `session_state.json`, `live_quota_snapshot.json`, `passkeys.json`, `relay_room.jsonl`, `catalog_override.json`). |
| `~/.gemini/antigravity/conversation_summaries.db` | Read-only SQLite URI | Source database for session titles, status, step counts, and workspace URIs. |
| `ag_bridge.py` / `src/agy_nexus/` | Backend package | Root entrypoint shim and modular FastMCP server, lease policy, media, telemetry, `project_billing.py`, and web APIs. |
| `host_bridge/` / `web/` | Companion & Studio | `:8098` host bridge + Studio PWA (`web/v9/` including `v9_cockpit_nav.js`, `v9_workload_unified.{js,css}`, `v9_speed_card.js`, `v9_speed_plot.js`, `v9_speed_trends.js`, `v9_billing_unified.{js,css}`, `v9_billing_client.{js,css}`, `v9_overlay_helpers.js`, `sw.js`, `web/site/`). |
| `agents/` / `skills/` / `scripts/` / `docs/` / `tests/` | Repo layout | Synced role templates, runbooks, build/check utilities, handbook + **Modular Workflow Index** (`docs/WORKFLOWS.md` + `docs/workflows/*.md`), and `pytest` suite. |

---

## Ports & Endpoints

| Port / Transport | Endpoint / Route | Auth & Access Boundary | Purpose |
| :--- | :--- | :--- | :--- |
| `:8765` (HTTP/ASGI) | `/{PATH_SECRET}/mcp` | `PATH_SECRET` + `1:1:1` `nxl_` lease | Remote **Nexus Server** Streamable HTTP endpoint (`15` tools). |
| `:8765` (HTTP/ASGI) | `/praxis/{PRAXIS_MCP_TOKEN}/mcp` | Token + LAN/loopback only (`403` on proxy headers) | Local **Praxis IDE Tools** endpoint (`13` tools; `/polyglot/` compat alias). |
| `:8765` (HTTP/ASGI) | `/health` | Open loopback/health probe | Lightweight ASGI server readiness probe. |
| `:8765` (HTTP/ASGI) | `/web`, `/web/v9`, `/web?demo=1` | WebAuthn Passkeys + IP-gated recovery (`no-store`) | Studio PWA (Analytics-First Symmetric 6-Tab Cockpit: **Analytics**, **Billing Metrics**, **Handoffs**, **Relays**, **Docs & Captures**, **Git**—`Analytics · Billing · Handoffs · Relays · Docs · Git` on phones—with **Workload Over Time**, **Efficiency Map**, and **Daily Cost** ([Plot Types Guide](STUDIO_TOUR.md#guide-to-overwatch-plot-types)), `/web?demo=1` depersonalized real-data demo mode, and the three-group **User Profile overlay** (**Account and Access**, **Settings**, **System and Community**), with zero tabs hidden when scoped). |
| `:8765` (HTTP/ASGI) | `/web/api/*` | Session cookie + CSRF checks | Boot summary, quota pacer/bins, difficulty & efficiency telemetry, project billing, workspace explorer, push, and lease APIs. |
| `:8765` (HTTP/ASGI) | `/web/api/workspace-notes` | Session cookie + CSRF checks | List, read, post, and mark cross-project notes and `@gemini` requests in Studio. |
| `:8765` (HTTP/ASGI) | `/web/api/sessions/{id}/pins` | Session cookie + CSRF checks | Read, create, and delete `(x_pct, y_pct)` visual image pins and optional notes. |
| `:8765` (HTTP/ASGI) | `/web/api/workspaces/upload` | Session cookie + CSRF checks | Upload scoped media/files into the active workspace with path-traversal guards. |
| `:8765` (HTTP/ASGI) | `/web/media/{exp}/{sig}/{scope}/{file}` | 7-day HMAC-SHA256 signature | Ephemeral signed screenshot/artifact delivery without `PATH_SECRET`. |
| `:8765` (HTTP/ASGI) | `/web/gallery/{exp}/{sig}/{conv_id}` | 7-day HMAC-SHA256 signature | Read-only signed Session Gallery page scoped to one session. |
| `:8765` (HTTP/ASGI) | `/github-webhook-sync` | Webhook secret verification | Optional GitHub webhook sync proxy. |
| Static (`web/site/` -> `/site/`) | `./`, `./demo/`, `./docs/` (`build/gh-pages/`) | Zero-leak static build (`scan_showcase_privacy`) | Three-route public project site (Overview, Interactive Demo, Docs Hub). |
| `:8098` (Loopback) | `POST /agentapi`, `GET /health` | `X-Bridge-Token` + `HOST_BRIDGE_ALLOWED_CIDRS` | Host Companion for Language Server discovery, `60s` quota polling, and wakeups. |
| `--stdio` (`0` ports) | `ghcr.io/frankxlt/agy-nexus-mcp:5.6.4 --stdio` | `nxl_` lease for private tools (`tools_praxis --stdio` local) | Zero-stdout JSON-RPC subprocess mode for local IDEs and MCP Inspector. |

### Host Companion Actions & CLI Entrypoints

| Interface | Commands / Actions | Purpose |
| :--- | :--- | :--- |
| **Host Bridge (`POST /agentapi`)** | `discover`, `probe_quota`, `ensure-project`, `new-conversation`, `send-message`, `git-inspect` | Authenticated `:8098` actions invoked by `ag-bridge-mcp` and `agy-quota-poller`. |
| **CLI Self-Tests & Parity** | `python3 ag_bridge.py --self-test` · `python3 -m agy_nexus.tools_praxis --self-test` | Isolated sandbox verification for both doorways without mutating live state. |
| **Catalog, Sync & Showcase** | `scripts/sync_agents.py --check` · `scripts/catalog_sync.py --render-docs --check` · `scripts/export_depersonalized_showcase.py` · `scripts/showcase_privacy_ext.py` · `scripts/build_github_showcase.py` | Check 12-role parity, verify price-book docs, export depersonalized real-data showcase snapshots with privacy scrubbing, and build zero-leak static showcase routes. |

---

## Subscription Tiers & Active Price Book

Rates and tiers below reflect `src/agy_nexus/data/model_catalog.json` and `src/agy_nexus/data/cost_ledger.json` (**Catalog Revision `2`** · Verified `2026-11-24`).

### US Subscription Tiers

| Tier | Monthly USD | Included Dev Credits | Pool Multiplier | Storage & Notes |
| :--- | ---: | ---: | :---: | :--- |
| **Google AI Plus** | $4.99 | $0.00 | 2x Free | 400 GB, 2x Free Gemini limits, Hydrogen 4 |
| **Google AI Pro** | $19.99 | $10.00 | 1x | $199.99/yr annual, 5 TB, $10/mo dev credits |
| **Google AI Ultra (5x)** | $99.99 | $40.00 | 5x | 20 TB, 5x Pro limits, $40/mo dev credits |
| **Google AI Ultra (20x)** | $199.99 | $100.00 | 20x | 30 TB, 20x Pro limits, $100/mo dev credits |

### Active Model API Rate Book & Context Limits

| Model | Effective Rate | Input / 1M | Cache / 1M | Output / 1M | IDE Ctx / Out (Locked) | API Ctx / Out |
| :--- | :--- | ---: | ---: | ---: | :---: | :---: |
| **Gemini 4 Carbon** (`carbon`) | `2026-12-01` .. `present` *(intro $2.00/$0.100/$10.00 through `2026-11-30`)* | $4.00 | $0.200 | $20.00 | `1048k / 65k` | `1048k / 262k` |
| **Gemini 4 Neon** (`neon`) | `2025-01-01` .. `present` | $3.00 | $0.150 | $15.00 | `1048k / 65k` | `1048k / 262k` |
| **Gemini 4 Hydrogen** (`hydrogen`) | `2025-01-01` .. `present` | $1.50 | $0.075 | $7.50 | `1048k / 65k` | `1048k / 262k` |
| **Claude Opus 5.5** (`claude_opus_5_5`) | `2025-01-01` .. `present` | $4.00 | $0.200 | $20.00 | `200k / 32k` | `1000k / 128k` |
| **Claude Sonnet 5.5** (`claude_sonnet_5_5`) | `2025-01-01` .. `present` | $2.00 | $0.100 | $10.00 | `200k / 64k` | `1000k / 128k` |

### Active Model Pool Targets & Placeholders

| Model | Pool | Reasoning Tiers | `MODEL_PLACEHOLDER_*` Registry | Target (`Ultra 20x` / `5x`) |
| :--- | :--- | :--- | :--- | :---: |
| **Gemini 4 Hydrogen** | Google 20x | Low, Medium, High, XHigh | `M527` (Low), `M526` (Medium), `M525` (High), `M528` (XHigh) | `45%` / `38%` |
| **Gemini 4 Carbon** | Google 20x | Low, Medium, High | `M438` (Low), `M437` (Medium), `M427` (High) | `20%` / `17%` |
| **Gemini 4 Neon** | Google 20x | Low, Medium, High, XHigh | `M534` (Low), `M533` (Medium), `M532` (High), `M535` (XHigh) | `20%` / `15%` |
| **Gemini Helium** | Google 20x | Low, Medium, High, XHigh | `M558` (Low), `M557` (Medium), `M556` (High), `M559` (XHigh) | `5%` / `5%` |
| **Claude Sonnet 5.5** | Partner 1x | Low, Medium, High | `M403` (Low), `M404` (Medium), `M405` (High) | `7%` / `17%` |
| **Claude Opus 5.5** | Partner 1x | Low, Medium, High | `M400` (Low), `M401` (Medium), `M402` (High) | `3%` / `8%` |

*(Three retired/legacy catalog slots remain registered at `0%` target allocation for historical attribution, preserving `90/10` on Ultra 20x and `75/25` on Ultra 5x.)*

For historical rate epochs and retired-model schedules, see [`PRICING_HISTORY.md`](PRICING_HISTORY.md).

---

## Terminal Telemetry Reference

Terminal MCP callers (`get_session_tree` and `manage_background_run`) emit fixed-width ASCII reports bounded under the `< 20 KB` wire cap.

### 1. Copy-Ready 76-Column Session Hierarchy (`get_session_tree`)

```text
╔══════════════════════════════════════════════════════════════════════════╗
║ AGY-NEXUS v5.6.4 // PROJECT -> CHAT -> SESSION ID HIERARCHY (COPY-READY) ║
╠══════════════════════════════════════════════════════════════════════════╣
║ SLOTS: 3 | STAGED: 0 | IN-WORK: 3 | PINNED: 24 | TTL: 119.5m             ║
║ 3-2-1 BACKUP: a83e7f8 (SYNCED ✓ · 23763.1 KB · 2h ago)                   ║
╚══════════════════════════════════════════════════════════════════════════╝

[PROJECT 1] AGY Nexus MCP [SHARED REPO] [▶ 1 IN-WORK]
  project_id : f1378431-5b09-4545-a48c-ac5c67c04fd3
  workspaces : /home/dev/agentic_workspace/projects/agy-nexus-mcp
  ├─ [HANDOFF agy-nexus-mcp-78] AGY Nexus — Live Quota & Burndown & Run Advisor
  │   pass_off   : [▶ IN-WORK] · develop · 1h ago
  │   session_id : 19891ec2-aa3c-4eb5-b421-e7a03c8eee52
  ├─ [HANDOFF agy-nexus-mcp-77] AGY Nexus — Gemini API Budget & API Code Review
  │   pass_off   : [✓ COMPLETED] · develop · 2h ago
  │   session_id : a7f919d1-9e7c-49dd-92ec-3684ca729602
  ├─ [#1] AGY Nexus — Live Quota & Burndown & Run Advisor
  │   session_id : 19891ec2-aa3c-4eb5-b421-e7a03c8eee52
  │   workspace  : /home/dev/agentic_workspace/projects/agy-nexus-mcp
  │   status     : [● RUNNING] · MAIN WRITER · 240 steps · 10s ago
  └─ [#4] AGY Nexus — Gemini API Budget & API Code Review
      session_id : a7f919d1-9e7c-49dd-92ec-3684ca729602
      workspace  : /home/dev/agentic_workspace/projects/agy-nexus-mcp
      status     : [◉ PINNED · IDLE] · SHARED (READ-ONLY) · 276 steps · 2h ago
```

### 2. `style="default"` (72-Column Standard) & `style="quick"` (40-Column Mobile)

```text
════════════════════════════════════════╤═══════════════════════════════
AGY-NEXUS v5.6.4 // 91d (Dec 2 ◄── Sep  ┆ Up to Date (v5.6.4)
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
AGY-NEXUS v5.6.4 // 91d (Dec 2 ◄── Sep
════════════════════════════════════════
G-20x:  90% [████████┼█] OK | 0x 429s
P-1x :  10% [░┼░░░░░░░░] OK | 88% WkLft
API$ : $0.42/$5 (5h) | $1.10/$20 (7d)
Steps:396.3k | Tools:222.8k | Act:57d
Burn:20.6B | $5,403 | 361.1M/d
Health: Poly 4371s | 110/110 <=500L | up
════════════════════════════════════════
```
