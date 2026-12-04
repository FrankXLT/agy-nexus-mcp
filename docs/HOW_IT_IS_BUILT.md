# How It Is Built — Deep Technical Architecture (`AGY-Nexus MCP v4.9.4`)

`agy-nexus-mcp` separates remote Model Context Protocol orchestration from local workstation execution inside a single modular runtime, paired with an authenticated host companion and a zero-CDN Studio frontend. Each layer operates within explicit boundaries: bounded module sizes (`<= 500` target lines), strict `< 20 KB` wire budgets on MCP responses, constant-time cryptographic verification, and fail-closed privacy guarantees.

For high-level visual diagrams of these boundaries, see [Two-Doorway Isolation & Lease-Only MCP](#two-doorway-isolation-lease-only-mcp) and [Dual-Pool Quota & Model Routing Check](#dual-pool-quota-model-routing-check) in the Architecture overview.

---

## 1. System Architecture Blueprint

The runtime isolates untrusted external HTTP transport, 100% lease-only MCP enforcement, Passkey and IP-gated recovery Studio auth, local IDE indexing, and host Language Server polling across distinct privilege boundaries styled with Quiet UI CSS tokens (`--bg-canvas`, `--bg-card`, `--bg-elevated`, `--border-hairline`, `--accent-focal`):

<svg viewBox="0 0 920 384" width="100%" role="img" aria-label="AGY-Nexus MCP v4.9.4 Dual-Doorway Architecture Diagram" xmlns="http://www.w3.org/2000/svg">
  <defs>
    <marker id="agyArrow" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
      <path d="M 1 1 L 9 5 L 1 9 z" fill="var(--accent-focal, #2563eb)" />
    </marker>
    <marker id="agyMutedArrow" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
      <path d="M 1 1 L 9 5 L 1 9 z" fill="var(--border-strong, #94a3b8)" />
    </marker>
  </defs>

  <rect x="2" y="2" width="916" height="380" rx="10" fill="var(--bg-canvas, #f8fafc)" stroke="var(--border-hairline, #e2e8f0)" stroke-width="1.5" />
  <rect x="2" y="2" width="916" height="4" rx="2" fill="var(--accent-focal, #2563eb)" />
  <text x="24" y="34" font-family="-apple-system, BlinkMacSystemFont, Inter, Segoe UI, sans-serif" font-size="13" font-weight="700" letter-spacing="0.04em" fill="var(--text-primary, #0f172a)">AGY-NEXUS MCP v4.9.4 — DUAL-DOORWAY, WIRE-BUDGET &amp; ROUTING ARCHITECTURE</text>
  <text x="896" y="34" text-anchor="end" font-family="JetBrains Mono, ui-monospace, monospace" font-size="11" fill="var(--text-secondary, #475569)">&lt;= 500L Modules · &lt; 20 KB Wire Cap</text>

  <!-- Column 1: Clients -->
  <rect x="22" y="56" width="184" height="86" rx="8" fill="var(--bg-card, #ffffff)" stroke="var(--border-strong, #cbd5e1)" />
  <rect x="22" y="56" width="4" height="86" rx="2" fill="var(--accent-focal, #2563eb)" />
  <text x="38" y="80" font-family="-apple-system, BlinkMacSystemFont, Inter, sans-serif" font-size="12" font-weight="700" fill="var(--text-primary, #0f172a)">Cloud &amp; Mobile MCP</text>
  <text x="38" y="99" font-family="JetBrains Mono, ui-monospace, monospace" font-size="10.5" fill="var(--text-secondary, #475569)">/{PATH_SECRET}/mcp</text>
  <text x="38" y="117" font-family="-apple-system, BlinkMacSystemFont, Inter, sans-serif" font-size="10.5" fill="var(--text-secondary, #475569)">Stateless Streamable HTTP</text>
  <text x="38" y="133" font-family="-apple-system, BlinkMacSystemFont, Inter, sans-serif" font-size="10.5" fill="var(--text-secondary, #475569)">100% Lease-Only nxl_ (1:1:1)</text>

  <rect x="22" y="158" width="184" height="86" rx="8" fill="var(--bg-card, #ffffff)" stroke="var(--border-strong, #cbd5e1)" />
  <text x="36" y="182" font-family="-apple-system, BlinkMacSystemFont, Inter, sans-serif" font-size="12" font-weight="700" fill="var(--text-primary, #0f172a)">OCI --stdio Clients</text>
  <text x="36" y="201" font-family="JetBrains Mono, ui-monospace, monospace" font-size="10.5" fill="var(--text-secondary, #475569)">--stdio (0 stdout noise)</text>
  <text x="36" y="219" font-family="-apple-system, BlinkMacSystemFont, Inter, sans-serif" font-size="10.5" fill="var(--text-secondary, #475569)">VS Code / CLI / Claude</text>
  <text x="36" y="235" font-family="-apple-system, BlinkMacSystemFont, Inter, sans-serif" font-size="10.5" fill="var(--text-secondary, #475569)">Per-Chat nxl_ Lease Gate</text>

  <rect x="22" y="260" width="184" height="98" rx="8" fill="var(--bg-card, #ffffff)" stroke="var(--border-strong, #cbd5e1)" />
  <text x="36" y="284" font-family="-apple-system, BlinkMacSystemFont, Inter, sans-serif" font-size="12" font-weight="700" fill="var(--text-primary, #0f172a)">Quiet UI Studio PWA</text>
  <text x="36" y="303" font-family="JetBrains Mono, ui-monospace, monospace" font-size="10.5" fill="var(--text-secondary, #475569)">/web + Cookie Gate + Push</text>
  <text x="36" y="321" font-family="-apple-system, BlinkMacSystemFont, Inter, sans-serif" font-size="10.5" fill="var(--text-secondary, #475569)">nexus_stats_cache_v4.9.4</text>
  <text x="36" y="338" font-family="JetBrains Mono, ui-monospace, monospace" font-size="10.5" fill="var(--text-secondary, #475569)">./ · ./demo/ · ./docs/</text>

  <!-- Column 2: Core Middleware & Engine -->
  <rect x="248" y="56" width="230" height="302" rx="10" fill="var(--bg-elevated, #f1f5f9)" stroke="var(--accent-focal, #2563eb)" stroke-width="1.5" />
  <text x="264" y="79" font-family="-apple-system, BlinkMacSystemFont, Inter, sans-serif" font-size="12" font-weight="700" fill="var(--text-primary, #0f172a)">BridgeCompatMiddleware (:8765)</text>

  <rect x="262" y="92" width="202" height="74" rx="6" fill="var(--bg-card, #ffffff)" stroke="var(--border-hairline, #e2e8f0)" />
  <text x="274" y="112" font-family="-apple-system, BlinkMacSystemFont, Inter, sans-serif" font-size="11.5" font-weight="700" fill="var(--text-primary, #0f172a)">Lease-Only, Passkeys &amp; IP</text>
  <text x="274" y="130" font-family="JetBrains Mono, ui-monospace, monospace" font-size="10" fill="var(--text-secondary, #475569)">nxl_ (0600) + WebAuthn + IP Gate</text>
  <text x="274" y="147" font-family="JetBrains Mono, ui-monospace, monospace" font-size="10" fill="var(--text-secondary, #475569)">Vary: Accept-Encoding, Cookie</text>

  <rect x="262" y="178" width="202" height="78" rx="6" fill="var(--bg-card, #ffffff)" stroke="var(--border-hairline, #e2e8f0)" />
  <text x="274" y="198" font-family="-apple-system, BlinkMacSystemFont, Inter, sans-serif" font-size="11.5" font-weight="700" fill="var(--text-primary, #0f172a)">Wire-Budget Compaction</text>
  <text x="274" y="216" font-family="JetBrains Mono, ui-monospace, monospace" font-size="10" fill="var(--text-secondary, #475569)">&lt;= 18.5 KB raw / &lt;= 19.8 KB esc</text>
  <text x="274" y="233" font-family="JetBrains Mono, ui-monospace, monospace" font-size="10" fill="var(--text-secondary, #475569)">anyio.to_thread + 840px WebP</text>

  <rect x="262" y="268" width="202" height="78" rx="6" fill="var(--bg-card, #ffffff)" stroke="var(--border-hairline, #e2e8f0)" />
  <text x="274" y="288" font-family="-apple-system, BlinkMacSystemFont, Inter, sans-serif" font-size="11.5" font-weight="700" fill="var(--text-primary, #0f172a)">SQLite RO &amp; 7-Day Media HMAC</text>
  <text x="274" y="306" font-family="JetBrains Mono, ui-monospace, monospace" font-size="10" fill="var(--text-secondary, #475569)">conversation_summaries.db?mode=ro</text>
  <text x="274" y="323" font-family="JetBrains Mono, ui-monospace, monospace" font-size="10" fill="var(--text-secondary, #475569)">/web/media/&lt;exp&gt;/&lt;sig&gt; (604800s)</text>

  <!-- Column 3: Local Doorway & Host Companion -->
  <rect x="518" y="56" width="204" height="106" rx="8" fill="var(--bg-card, #ffffff)" stroke="var(--border-strong, #cbd5e1)" />
  <rect x="518" y="56" width="4" height="106" rx="2" fill="var(--accent-emerald, #0b7d71)" />
  <text x="534" y="79" font-family="-apple-system, BlinkMacSystemFont, Inter, sans-serif" font-size="12" font-weight="700" fill="var(--text-primary, #0f172a)">agy-praxis-mcp (LAN)</text>
  <text x="534" y="98" font-family="JetBrains Mono, ui-monospace, monospace" font-size="10" fill="var(--text-secondary, #475569)">/praxis/{TOKEN}/mcp (13 tools)</text>
  <text x="534" y="115" font-family="-apple-system, BlinkMacSystemFont, Inter, sans-serif" font-size="10.5" fill="var(--text-secondary, #475569)">403 Proxy &amp; Origin Guard</text>
  <text x="534" y="132" font-family="-apple-system, BlinkMacSystemFont, Inter, sans-serif" font-size="10.5" fill="var(--text-secondary, #475569)">Polyglot + 3 Cloud API Tools</text>
  <text x="534" y="149" font-family="JetBrains Mono, ui-monospace, monospace" font-size="10" fill="var(--text-secondary, #475569)">&lt;repo-slug&gt;-NN Handoff Inbox</text>

  <rect x="518" y="178" width="204" height="94" rx="8" fill="var(--bg-card, #ffffff)" stroke="var(--border-strong, #cbd5e1)" />
  <text x="532" y="201" font-family="-apple-system, BlinkMacSystemFont, Inter, sans-serif" font-size="12" font-weight="700" fill="var(--text-primary, #0f172a)">Agy Launcher :8098</text>
  <text x="532" y="220" font-family="JetBrains Mono, ui-monospace, monospace" font-size="10" fill="var(--text-secondary, #475569)">X-Bridge-Token + CIDR Auth</text>
  <text x="532" y="237" font-family="JetBrains Mono, ui-monospace, monospace" font-size="10" fill="var(--text-secondary, #475569)">60s agy-quota-poller + probe_quota</text>
  <text x="532" y="254" font-family="JetBrains Mono, ui-monospace, monospace" font-size="10" fill="var(--text-secondary, #475569)">CreateProject RPC + agentapi</text>

  <rect x="518" y="288" width="204" height="70" rx="8" fill="var(--bg-card, #ffffff)" stroke="var(--border-strong, #cbd5e1)" />
  <text x="532" y="311" font-family="-apple-system, BlinkMacSystemFont, Inter, sans-serif" font-size="12" font-weight="700" fill="var(--text-primary, #0f172a)">Quota &amp; API Budget</text>
  <text x="532" y="330" font-family="JetBrains Mono, ui-monospace, monospace" font-size="10" fill="var(--text-secondary, #475569)">live_quota_snapshot.json</text>
  <text x="532" y="346" font-family="JetBrains Mono, ui-monospace, monospace" font-size="10" fill="var(--text-secondary, #475569)">gemini_api_budget.json ($5/$20)</text>

  <!-- Column 4: Pools & Routing -->
  <rect x="760" y="56" width="138" height="106" rx="8" fill="var(--bg-card, #ffffff)" stroke="var(--border-strong, #cbd5e1)" />
  <text x="774" y="79" font-family="-apple-system, BlinkMacSystemFont, Inter, sans-serif" font-size="11.5" font-weight="700" fill="var(--text-primary, #0f172a)">Gemini Pool &amp; API</text>
  <text x="774" y="99" font-family="JetBrains Mono, ui-monospace, monospace" font-size="10" fill="var(--text-secondary, #475569)">Gemini 4 Carbon</text>
  <text x="774" y="116" font-family="JetBrains Mono, ui-monospace, monospace" font-size="10" fill="var(--text-secondary, #475569)">Gemini 4 Neon</text>
  <text x="774" y="133" font-family="JetBrains Mono, ui-monospace, monospace" font-size="10" fill="var(--text-secondary, #475569)">Gemini 4 Hydrogen</text>
  <text x="774" y="150" font-family="JetBrains Mono, ui-monospace, monospace" font-size="10" fill="var(--text-secondary, #475569)">API Budget $5/$20</text>

  <rect x="760" y="178" width="138" height="94" rx="8" fill="var(--bg-card, #ffffff)" stroke="var(--border-strong, #cbd5e1)" />
  <text x="774" y="201" font-family="-apple-system, BlinkMacSystemFont, Inter, sans-serif" font-size="11.5" font-weight="700" fill="var(--text-primary, #0f172a)">Partner IDE Pool</text>
  <text x="774" y="221" font-family="JetBrains Mono, ui-monospace, monospace" font-size="10" fill="var(--text-secondary, #475569)">Claude Opus 5.5</text>
  <text x="774" y="238" font-family="JetBrains Mono, ui-monospace, monospace" font-size="10" fill="var(--text-secondary, #475569)">Claude Sonnet 5.5</text>
  <text x="774" y="255" font-family="JetBrains Mono, ui-monospace, monospace" font-size="10" fill="var(--text-secondary, #475569)">Strike-2 &amp; Failover</text>

  <rect x="760" y="288" width="138" height="70" rx="8" fill="var(--bg-card, #ffffff)" stroke="var(--border-strong, #cbd5e1)" />
  <text x="774" y="311" font-family="-apple-system, BlinkMacSystemFont, Inter, sans-serif" font-size="11.5" font-weight="700" fill="var(--text-primary, #0f172a)">13-Agent + Advisor</text>
  <text x="774" y="330" font-family="JetBrains Mono, ui-monospace, monospace" font-size="10" fill="var(--text-secondary, #475569)">12 Subagents &lt;=120</text>
  <text x="774" y="346" font-family="JetBrains Mono, ui-monospace, monospace" font-size="10" fill="var(--text-secondary, #475569)">4-Line Launch Card</text>

  <!-- Connectors -->
  <line x1="206" y1="99" x2="246" y2="120" stroke="var(--accent-focal, #2563eb)" stroke-width="1.6" marker-end="url(#agyArrow)" />
  <line x1="206" y1="201" x2="246" y2="201" stroke="var(--accent-focal, #2563eb)" stroke-width="1.6" marker-end="url(#agyArrow)" />
  <line x1="206" y1="308" x2="246" y2="308" stroke="var(--border-strong, #94a3b8)" stroke-width="1.5" marker-end="url(#agyMutedArrow)" />
  <line x1="478" y1="110" x2="516" y2="110" stroke="var(--accent-focal, #2563eb)" stroke-width="1.6" marker-end="url(#agyArrow)" />
  <line x1="478" y1="225" x2="516" y2="225" stroke="var(--accent-focal, #2563eb)" stroke-width="1.6" marker-end="url(#agyArrow)" />
  <line x1="478" y1="323" x2="516" y2="323" stroke="var(--border-strong, #94a3b8)" stroke-width="1.5" marker-end="url(#agyMutedArrow)" />
  <line x1="722" y1="109" x2="758" y2="109" stroke="var(--border-strong, #94a3b8)" stroke-width="1.5" marker-end="url(#agyMutedArrow)" />
  <line x1="722" y1="225" x2="758" y2="225" stroke="var(--border-strong, #94a3b8)" stroke-width="1.5" marker-end="url(#agyMutedArrow)" />
  <line x1="722" y1="323" x2="758" y2="323" stroke="var(--border-strong, #94a3b8)" stroke-width="1.5" marker-end="url(#agyMutedArrow)" />
</svg>

### Network Ports & Privilege Boundaries

The runtime binds two distinct TCP ports (`BIND_PORT=8765` for the ASGI server, overriding FastMCP's upstream `8000` default, and `HOST_BRIDGE_BIND_PORT=8098` for the host companion) plus a portless `--stdio` transport:

| Component | Default Port & Bind | Route / Transport | Auth & Isolation Boundary |
| :--- | :--- | :--- | :--- |
| **Nexus Server (`ag-bridge-mcp`)** | `0.0.0.0:8765` (`BIND_PORT`) | `/{PATH_SECRET}/mcp` (Stateless Streamable HTTP) | `PATH_SECRET` (`>= 32` hex) + **100% Lease-Only MCP** (`nxl_` `1:1:1` per-chat leases, `read_only` / `read_handoff`, home-project scoping) |
| **Praxis IDE Tools (`agy-praxis-mcp`)** | `0.0.0.0:8765` (`BIND_PORT`) | `/praxis/{PRAXIS_MCP_TOKEN}/mcp` (or `/polyglot/...`) | `403` on proxy headers (`X-Forwarded-*`, `CF-Connecting-IP`), browser `Origin`, or public `Host`/`IP` |
| **Quiet UI Studio (`/web`)** | `0.0.0.0:8765` (`BIND_PORT`) | `/web`, `/web/api/*`, `/web/media/*`, `/web/gallery/*` | First-Frame Cookie Gate (`HttpOnly; SameSite=Strict` Passkey cookie, `Vary: Accept-Encoding, Cookie`), Passkey-only external DOM (`AGY_RECOVERY_ALLOWED_IPS` + `403 RECOVERY_IP_NOT_ALLOWED`), CSRF origin check, 7-day HMAC links |
| **OCI `--stdio` Container** | None (0 open ports) | JSON-RPC over `stdin`/`stdout` | Diagnostics pinned to `stderr`; private tools require an active per-chat `nxl_` lease (`LEASE_REQUIRED`) |
| **Host Companion (`agy-host-bridge`)** | `127.0.0.1:8098` (`HOST_BRIDGE_BIND_PORT`) | `POST /agentapi`, `GET /health` | Constant-time `X-Bridge-Token` + `HOST_BRIDGE_ALLOWED_CIDRS` (`127.0.0.0/8`, `::1/128`, Docker bridge) |

---

## 2. Modular `src/agy_nexus/` Package Design & `75`-Line Root Shim

Production code is partitioned into cohesive domain modules rather than a monolithic script or fragmented micro-files. Each module owns a narrow responsibility and obeys deterministic size ceilings enforced in automated tests:

| Layer | Location | Line Budget | Key Responsibilities |
| :--- | :--- | :---: | :--- |
| **Root Shim** | `ag_bridge.py` | `75` lines | `sys.path` injection + public symbol re-exports (`mcp`, `praxis_mcp`, `BridgeCompatMiddleware`, `main`) |
| **Backend Core** | `src/agy_nexus/*.py` | `<= 500` lines/file | `nxl_` lease policy, Passkeys & IP-gated recovery, wire compaction, Polyglot index, telemetry, `quota_pacer_period.py`, Push, Cloud API tools |
| **Host Companion** | `host_bridge/*.py` | `<= 405` lines/file | `:8098` Language Server discovery, `60s` quota poller, `CreateProject` RPC, `/agentapi`, CIDR guard |
| **Quiet UI Studio** | `web/` & `web/v9/` | `<= 500` lines/file | Layered CSS tokens (`@layer`), ECharts pacers (`v9_burndown.js` + `v9_pacer_math.js`), Efficiency card, 4-tab Settings, Workspace, Relay |

- **Hard Size & Complexity Ceilings**: `src/agy_nexus/hygiene.py` defines `TARGET_FILE_LINES = 500` and `HARD_MAX_FILE_LINES = 650` alongside a `<= 100`-line function ceiling checked across `src/agy_nexus/*.py`, `host_bridge/*.py`, `web/`, and `web/v9/` by the test suite.
- **`75`-Line Root Shim (`ag_bridge.py`)**: Preserves compatibility with Docker Compose, `systemd` units, CLI scripts, and test imports by prepending `src/` to `sys.path`, re-exporting core symbols (`SESSION_STATE`, `mcp`, `praxis_mcp`, `BridgeCompatMiddleware`), and delegating `__main__` to `agy_nexus.server.main()`.
- **Non-Blocking Async Thread Offload (`src/agy_nexus/server.py`)**: `_offload_sync_mcp_tools()` inspects FastMCP `_tool_manager._tools` and `_local_provider._components` at startup and wraps synchronous tool callables in `anyio.to_thread.run_sync(functools.partial(...))`, ensuring SQLite reads, git diffs, and Pillow WebP encoding never block Uvicorn's ASGI event loop. `build_nexus_http_app()` mounts both `mcp` and `praxis_mcp` under `BridgeCompatMiddleware`, whose `_multiplex_lifespan()` coordinates both ASGI lifespans in lockstep.

---

## 3. Two-Doorway Protocol Routing, Lease-Only MCP, Passkeys & `--stdio`

A single ASGI process serves both the remote **Nexus Server** doorway and the workstation-local **Praxis IDE Tools** doorway, while also supporting container-native `--stdio` execution.

### External Streamable HTTP Doorway (`ag-bridge-mcp`)

1. **Capability Path & Stateless HTTP**: Mounted at `/{PATH_SECRET}/mcp` (`PATH_SECRET >= 32` hex characters) with `stateless_http=True`, `json_response=True`, and `host_origin_protection=False` behind reverse proxies. `BridgeCompatMiddleware._handle_non_post_http()` returns `204 No Content` (`Allow: POST, OPTIONS`) on `OPTIONS` preflights and strict Streamable HTTP `405 Method Not Allowed` JSON-RPC errors on `GET`/`HEAD`/`DELETE` calls to `/mcp`.
2. **Header Normalization & `tools/list` Compaction**: `_prepare_post_scope_and_summary()` injects `Accept: application/json, text/event-stream` if missing, while `_compact_tools_list_body()` strips empty `_meta.fastmcp.tags` and redundant auto-generated `title` fields from `tools/list` responses (`<= 12 KB` budget).
3. **100% Lease-Only MCP, WebAuthn Passkeys & Strict Approved-IP-Only Recovery**: Every private MCP call enforces `require_mcp_lease()` (`lease_policy.py`, `session_leases.py`); global passphrases are retired (`LEASE_REQUIRED`). Remote `unlock_sessions(request_lease_session=..., caller_project=..., chat_label=..., scope=...)` waits up to `25s` behind `#v9LeaseApprovalDialog` (`4-char` match code) to mint an atomic `0600` SHA-256-backed `nxl_` lease strictly bound to one `(project_id, session_id)` tuple with `read_only` or `read_handoff` scope and configurable `1h/4h/8h/12h` max duration and `15m/30m/1h/2h` idle revisit windows. `send_handoff_and_resume` requires `read_handoff` and never auto-mints leases, `scrub_nxl_tokens()` scrubs `nxl_` tokens from outputs and persisted handoffs, and home-project filtering scopes `polyglot:search`, Relay, and session trees to the leased project (`LEASE_SCOPE_MISMATCH` on cross-scope access). For `/web`, **WebAuthn Passkeys** (`passkey_store.py`, `passkey_auth.py`, `web_auth_routes.py`) issue HMAC-signed `HttpOnly; SameSite=Strict` cookies (`AGY_TRUSTED_PROXIES` + CSRF origin check), while `recovery_auth.py` restricts `AGY_RECOVERY_PASSWORD` / `AGY_RECOVERY_PASSWORD_HASH` strictly to `AGY_RECOVERY_ALLOWED_IPS` (`403 RECOVERY_IP_NOT_ALLOWED` elsewhere).
4. **Sliding Revisit Window, Studio TTL & Per-Chat Revocation**: Each `nxl_` lease enforces both its max lifetime (`1h/4h/8h/12h`) and sliding idle revisit window (`15m/30m/1h/2h`, refreshed atomically on `touch=True` via `fcntl.flock` + `os.replace()` at `0600`). `lock_bridge` revokes only the active chat's `nxl_` lease without disrupting concurrent chats, while **Lock All Leases** in Studio revokes all leases and web sessions immediately. `TTL_SECONDS` (`7200` default, `MIN_TTL_SECONDS = 300`) governs Studio Passkey/recovery cookie lifetime.

### First-Frame Cookie Gate, Passkey-Only External DOM & Versioned Session Cache (`v4.9.4`)

To prevent an unauthenticated unlock modal from flashing over an already authenticated Passkey session—and to eliminate stale browser asset or telemetry caches across upgrades—HTML rendering and client boot operate as a coordinated pair:

- **First-Frame Cookie Gate & Passkey-Only External DOM (`src/agy_nexus/web_routes.py` + `src/agy_nexus/passkey_store.py`)**: On every `GET` or `HEAD` for `/web` or `/web/v9`, `_resolve_html_boot_auth()` calls `authorize_web_request()`, `verify_web_session_cookie()`, `has_registered_passkeys()`, and `is_password_login_allowed()` in `< 1ms` per request. `apply_html_boot_gate()` injects `window.__AGY_BOOT_AUTH` (`unlocked`, `session_unlocked`, `has_passkeys`, `passkey_enabled`, `cookie_valid`, `password_allowed`) directly into the HTML `<head>`, pre-hides `#v9AuthOverlay` (`class="hidden" aria-hidden="true"`), and—when the client IP is outside `AGY_RECOVERY_ALLOWED_IPS`—strips the recovery password markup (`AGY_RECOVERY_PASSWORD_START..END`) via `_omit_password_login_html()` so external browsers receive a strictly **Passkey-only DOM**.
- **Strict Non-Cacheable Document Headers**: `web_routes.py` pairs `_send_html_bytes()` with `merge_vary_headers()` so every rendered `/web` shell response carries `Cache-Control: no-store, no-cache, must-revalidate` and `Vary: Accept-Encoding, Cookie` (preventing shared proxy or browser caches from serving an unlocked shell or IP-gated recovery form across clients).
- **Versioned Session Cache & Service Worker Bypass (`web/v9/v9_auth_boot.js`, `web/sw.js`)**: Client telemetry warm-paint caching uses `CACHE_PREFIX = "nexus_stats_cache_v4.9.4:"` (`CACHE_TTL_MS = 60000`, 60-second expiry). On boot, `purgeStaleStatsCaches()` deletes any legacy `nexus_stats_cache_*` keys, and `readWarmStats()` checks `isReloadNavigation()` so explicit browser reloads fetch fresh server telemetry. Simultaneously, `web/sw.js` (`CACHE_NAME = "agy-nexus-v4.9.4"`) enforces `isNetworkOnlyRequest()` across `NETWORK_ONLY_HTML_PATHS`, `mode === "navigate"`, `Accept: text/html`, and `/web/api/` so HTML documents and live API payloads always bypass the Service Worker cache.

### Internal Workstation Doorway (`agy-praxis-mcp`) & `--stdio` Mode

- **Local Endpoint with Zero-Trust LAN Guard**: `tools_praxis.py` exposes `FastMCP("agy-praxis-mcp")` (`13` tools: `polyglot_map`, `polyglot_search`, `polyglot_outline`, `praxis_handoff_inbox`, `praxis_claim_handoff`, `praxis_update_handoff`, `praxis_read_relay`, `praxis_mark_relay`, `praxis_post_relay`, `praxis_review_bundle`, `praxis_cloud_review`, `praxis_visual_audit`, `praxis_cloud_plan`) at `/praxis/{PRAXIS_MCP_TOKEN}/mcp` (plus `/polyglot/{POLYGLOT_MCP_TOKEN}/mcp` compatibility routing). `BridgeCompatMiddleware._route_praxis_doorway()` returns `403` on reverse-proxy headers (`X-Forwarded-*`, `Forwarded`, `CF-Connecting-IP`), duplicate `Host`/`Origin` headers, non-LAN `Host`/`Origin` values, or non-private client IPs before constant-time token verification.
- **Zero-Stdout `--stdio` Mode**: Passing `--stdio` (or `--stdio=true|1|yes`) runs `_run_stdio_transport()` (`mcp.run(transport="stdio", show_banner=False)`), sending all startup diagnostics to `sys.stderr` so `stdout` carries strictly valid JSON-RPC frames.

---

## 4. Wire-Budget Engineering & SHA-256 Polyglot Semantic Index

Cloud MCP adapters enforce a strict `20 KB` ceiling on JSON-RPC responses—counting **escaped** bytes inside the outer JSON-RPC envelope as well as raw UTF-8 characters.

| Mechanism | Module | Budget / Limit | Behavior |
| :--- | :--- | :--- | :--- |
| **Dual Wire Byte Guards** | `src/agy_nexus/hygiene.py` | `18,500 B` raw / `19,800 B` escaped | `within_wire_budget()` verifies both unescaped UTF-8 and `json.dumps()` escaped lengths |
| **Progressive Compaction** | `src/agy_nexus/hygiene.py` | `< 20 KB` target | `compact_payload_to_wire_budget()` trims secondary arrays, drift tuples `(20,4)->(3,0)`, and diff tails |
| **Header-Only Media Fast Path** | `src/agy_nexus/tools_media.py` | `< 2 ms` (`include_thumbnails=False`) | `read_image_dimensions_fast()` avoids transcoding and signs 7-day `/web/media/` & `/web/gallery/` links |
| **Budgeted WebP Thumbnails** | `src/agy_nexus/tools_media.py` | `840px` max edge, `limit=2` | Lanczos resize + WebP quality ladder (`78 -> 22`) keeps inline `ImageContent` payloads under cap |
| **Polyglot Semantic Index** | `src/agy_nexus/polyglot_index.py` | `512 KB`/file, `2,500` files max | `0700`/`0600` SHA-256 index guarded by `is_sensitive_filename()`, `4.0s` debounce, and `body_ast_hash` |

---

## 5. Host Companion (`:8098`), Host Quota Poller, Notifications & Static Showcase

### Host Companion (`:8098`) & 60s Host Quota Poller (`v4.9.4`)

When `ag-bridge-mcp` runs inside a Docker container, it cannot reach host loopback Language Server ports directly. `v4.9.4` pairs this container runtime with a continuous host-side poller and an authenticated RPC fallback:

1. **Background `agy-quota-poller` Thread (`host_bridge/agy_host_bridge.py`)**: On startup, `main()` invokes `start_quota_poller_thread()`, spawning an idempotent daemon thread (`agy-quota-poller`) that runs `run_quota_probe_once()` immediately and repeats every `AGY_QUOTA_POLL_SECONDS` (`60` seconds default, clamped `15–3600` seconds). Each live probe writes `0600` `live_quota_snapshot.json` and updates `quota_history_400d.json` inside `AGY_BG_DIR` (automatically migrating any legacy quota history file on first load, while `src/agy_nexus/quota_pacer_period.py` bridges pre-history telemetry across `MTD`/`QTD`/`YTD`/`Rolling` windows).
2. **Authenticated `probe_quota` `/agentapi` RPC**: `POST /agentapi` with `{"action": "probe_quota"}` (or `"probe-quota"`) passes constant-time `X-Bridge-Token` and peer CIDR validation (`host_bridge/bridge_security.py`), executes `run_quota_probe_once()`, and returns the current live or cached snapshot with `Cache-Control: no-store`.
3. **Container Fallback (`src/agy_nexus/ls_quota_probe.py`)**: `probe_or_read_quota_snapshot()` attempts direct loopback Language Server discovery first (`source="ls_direct"`). When running containerized or when `live_quota_snapshot.json` is missing, offline, or older than `60` seconds, `_probe_host_bridge_quota()` queries `AGY_HOST_BRIDGE_URL` (`probe_quota`, `2.0s` timeout), rolls over expired buckets, and atomically persists the snapshot (`write_if_live=True`) so Overwatch and MCP Launch Cards stay aligned.
4. **IDE Process & Outbound HTTPS Bridges**: `host_bridge/project_manager.py` handles Language Server discovery, `CreateProject` Connect-RPC, and `agentapi` wakeups, while `relay_bus.py`, `notifications_push.py`, and `cloud_http.py` deliver SSE Bell alerts, RFC 8291 VAPID Web Push (`_PinnedPushAdapter`), HMAC-SHA256 webhooks, and Gemini API calls over DNS-pinned SSRF-hardened HTTPS (blocking private IPs, redirects, and plain HTTP).

### Privacy-Stripped Static Three-Route Showcase Builder (`scripts/build_github_showcase.py`)

- Assembles `build/gh-pages/` (`./`, `./demo/`, `./docs/`, `.nojekyll`, `window.AGY_STATIC_SHOWCASE = true`, content-hashed `v9/dist/` bundles, offline ECharts), scrubs PNG metadata chunks (`tEXt`/`zTXt`/`iTXt`/`eXIf`/`tIME`), and enforces fail-closed `scan_showcase_privacy()` (`0` leaks).

---

## 6. Quiet UI Studio (`v9.3.0`), Efficiency & 13-Agent Routing

- **Analytics Topology & Popovers (`web/v9/`)**: `@layer` cascade with zero `!important`, 4 color palettes (`Quiet Maritime`, `Nordic Fjord`, `Editorial Jade`, `Crisp Telemetry`), Row 1 KPIs + `Pool Split`, period-aware `5h`/`7d` `Live Quota & Burndown` pacers (`v9_burndown.js` paired with `v9_pacer_math.js` for `70/30` trend-weighted `Expected` curves, `Active Avg` x-intercepts, below-`20%` red projections, expired `100% Standby` rollover, `DEMO` badge in demo mode, and bar-free clickable legend rows), `#v9EfficiencyCard` (placed immediately above `Activity Heatmap` with `surviving_edited_lines` & `RW`/`RO` role metrics), **Disconnect Detail Drawer** (`#v9DropsDrawer`), **Four-Tab WAI-ARIA Settings**, always-visible unlocked Bell (`#v9NoticeBtn`), `#fa-lock` lock button, and `#v9AboutDialog` with nested Markdown release notes.
- **Dual-Pool, `Gemini API Budget` & 13-Agent Cloud Tools**: Separates IDE pools (`Carbon 4`, `Neon 4`, `Hydrogen 4`, `Claude Opus/Sonnet`) from the two-window **Gemini API Budget** (`gemini_budget.py`, `$5` `5h` / `$20` `7d`, synchronized with Google Pool reset clocks), powering single-shot `praxis_cloud_review` (Tier-0 review), `praxis_visual_audit` (`Hydrogen`, `< 4 KB`), and `praxis_cloud_plan` (`Carbon`, `< 6 KB`).
