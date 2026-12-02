# How It Is Built — Deep Technical Architecture (`AGY-Nexus MCP v4.9.0`)

`agy-nexus-mcp` is built as a modular dual-doorway Model Context Protocol (MCP) runtime, a host-level Language Server companion, and a zero-CDN Quiet UI Studio frontend. Every subsystem is constrained by deterministic file-size ceilings, strict `< 20 KB` wire budgets, constant-time cryptographic boundary checks, and fail-closed privacy verification.

---

## 1. System Architecture Blueprint

The runtime separates untrusted external MCP transport, deadbolt/passkey/lease isolation, local IDE indexing, and host process orchestration across strict privilege boundaries styled with Quiet UI CSS tokens (`--bg-canvas`, `--bg-card`, `--bg-elevated`, `--border-hairline`, `--accent-focal`):

<svg viewBox="0 0 920 384" width="100%" role="img" aria-label="AGY-Nexus MCP v4.9.0 Dual-Doorway Architecture Diagram" xmlns="http://www.w3.org/2000/svg">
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
  <text x="24" y="34" font-family="-apple-system, BlinkMacSystemFont, Inter, Segoe UI, sans-serif" font-size="13" font-weight="700" letter-spacing="0.04em" fill="var(--text-primary, #0f172a)">AGY-NEXUS MCP v4.9.0 — DUAL-DOORWAY, WIRE-BUDGET &amp; ROUTING ARCHITECTURE</text>
  <text x="896" y="34" text-anchor="end" font-family="JetBrains Mono, ui-monospace, monospace" font-size="11" fill="var(--text-secondary, #475569)">&lt;= 500L Modules · &lt; 20 KB Wire Cap</text>

  <!-- Column 1: Clients -->
  <rect x="22" y="56" width="184" height="86" rx="8" fill="var(--bg-card, #ffffff)" stroke="var(--border-strong, #cbd5e1)" />
  <rect x="22" y="56" width="4" height="86" rx="2" fill="var(--accent-focal, #2563eb)" />
  <text x="38" y="80" font-family="-apple-system, BlinkMacSystemFont, Inter, sans-serif" font-size="12" font-weight="700" fill="var(--text-primary, #0f172a)">Cloud &amp; Mobile MCP</text>
  <text x="38" y="99" font-family="JetBrains Mono, ui-monospace, monospace" font-size="10.5" fill="var(--text-secondary, #475569)">/{PATH_SECRET}/mcp</text>
  <text x="38" y="117" font-family="-apple-system, BlinkMacSystemFont, Inter, sans-serif" font-size="10.5" fill="var(--text-secondary, #475569)">Stateless Streamable HTTP</text>
  <text x="38" y="133" font-family="-apple-system, BlinkMacSystemFont, Inter, sans-serif" font-size="10.5" fill="var(--text-secondary, #475569)">Deadbolt + 1:1:1 nxl_ Leases</text>

  <rect x="22" y="158" width="184" height="86" rx="8" fill="var(--bg-card, #ffffff)" stroke="var(--border-strong, #cbd5e1)" />
  <text x="36" y="182" font-family="-apple-system, BlinkMacSystemFont, Inter, sans-serif" font-size="12" font-weight="700" fill="var(--text-primary, #0f172a)">OCI --stdio Clients</text>
  <text x="36" y="201" font-family="JetBrains Mono, ui-monospace, monospace" font-size="10.5" fill="var(--text-secondary, #475569)">--stdio (0 stdout noise)</text>
  <text x="36" y="219" font-family="-apple-system, BlinkMacSystemFont, Inter, sans-serif" font-size="10.5" fill="var(--text-secondary, #475569)">VS Code / CLI / Claude</text>
  <text x="36" y="235" font-family="-apple-system, BlinkMacSystemFont, Inter, sans-serif" font-size="10.5" fill="var(--text-secondary, #475569)">Fail-Closed PASS_HASH</text>

  <rect x="22" y="260" width="184" height="98" rx="8" fill="var(--bg-card, #ffffff)" stroke="var(--border-strong, #cbd5e1)" />
  <text x="36" y="284" font-family="-apple-system, BlinkMacSystemFont, Inter, sans-serif" font-size="12" font-weight="700" fill="var(--text-primary, #0f172a)">Quiet UI Studio PWA</text>
  <text x="36" y="303" font-family="JetBrains Mono, ui-monospace, monospace" font-size="10.5" fill="var(--text-secondary, #475569)">/web + Passkeys + Push</text>
  <text x="36" y="321" font-family="-apple-system, BlinkMacSystemFont, Inter, sans-serif" font-size="10.5" fill="var(--text-secondary, #475569)">3-Route Static Showcase</text>
  <text x="36" y="338" font-family="JetBrains Mono, ui-monospace, monospace" font-size="10.5" fill="var(--text-secondary, #475569)">./ · ./demo/ · ./docs/</text>

  <!-- Column 2: Core Middleware & Engine -->
  <rect x="248" y="56" width="230" height="302" rx="10" fill="var(--bg-elevated, #f1f5f9)" stroke="var(--accent-focal, #2563eb)" stroke-width="1.5" />
  <text x="264" y="79" font-family="-apple-system, BlinkMacSystemFont, Inter, sans-serif" font-size="12" font-weight="700" fill="var(--text-primary, #0f172a)">BridgeCompatMiddleware &amp; Core</text>

  <rect x="262" y="92" width="202" height="74" rx="6" fill="var(--bg-card, #ffffff)" stroke="var(--border-hairline, #e2e8f0)" />
  <text x="274" y="112" font-family="-apple-system, BlinkMacSystemFont, Inter, sans-serif" font-size="11.5" font-weight="700" fill="var(--text-primary, #0f172a)">Deadbolt, Passkeys &amp; Leases</text>
  <text x="274" y="130" font-family="JetBrains Mono, ui-monospace, monospace" font-size="10" fill="var(--text-secondary, #475569)">SHA-256 + WebAuthn + nxl_ (0600)</text>
  <text x="274" y="147" font-family="JetBrains Mono, ui-monospace, monospace" font-size="10" fill="var(--text-secondary, #475569)">TTL_SECONDS + flock + SSE Push</text>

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
  <text x="532" y="237" font-family="JetBrains Mono, ui-monospace, monospace" font-size="10" fill="var(--text-secondary, #475569)">CreateProject Connect-RPC</text>
  <text x="532" y="254" font-family="JetBrains Mono, ui-monospace, monospace" font-size="10" fill="var(--text-secondary, #475569)">/health capabilities + agentapi</text>

  <rect x="518" y="288" width="204" height="70" rx="8" fill="var(--bg-card, #ffffff)" stroke="var(--border-strong, #cbd5e1)" />
  <text x="532" y="311" font-family="-apple-system, BlinkMacSystemFont, Inter, sans-serif" font-size="12" font-weight="700" fill="var(--text-primary, #0f172a)">Quota &amp; API Budget</text>
  <text x="532" y="330" font-family="JetBrains Mono, ui-monospace, monospace" font-size="10" fill="var(--text-secondary, #475569)">live_quota_snapshot.json</text>
  <text x="532" y="346" font-family="JetBrains Mono, ui-monospace, monospace" font-size="10" fill="var(--text-secondary, #475569)">gemini_api_budget.json ($5/$20/$70)</text>

  <!-- Column 4: Pools & Routing -->
  <rect x="760" y="56" width="138" height="106" rx="8" fill="var(--bg-card, #ffffff)" stroke="var(--border-strong, #cbd5e1)" />
  <text x="774" y="79" font-family="-apple-system, BlinkMacSystemFont, Inter, sans-serif" font-size="11.5" font-weight="700" fill="var(--text-primary, #0f172a)">Gemini Pool &amp; API</text>
  <text x="774" y="99" font-family="JetBrains Mono, ui-monospace, monospace" font-size="10" fill="var(--text-secondary, #475569)">Gemini 4 Carbon</text>
  <text x="774" y="116" font-family="JetBrains Mono, ui-monospace, monospace" font-size="10" fill="var(--text-secondary, #475569)">Gemini 4 Neon</text>
  <text x="774" y="133" font-family="JetBrains Mono, ui-monospace, monospace" font-size="10" fill="var(--text-secondary, #475569)">Gemini 4 Hydrogen</text>
  <text x="774" y="150" font-family="JetBrains Mono, ui-monospace, monospace" font-size="10" fill="var(--text-secondary, #475569)">API Budget $5/$20/$70</text>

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

---

## 2. Modular `src/agy_nexus/` Package Design & `75`-Line Root Shim

All production backend code lives inside cohesive domain modules under `src/agy_nexus/` rather than a monolithic script or fragmented micro-files:

- **Hard Size & Complexity Ceilings**: `src/agy_nexus/hygiene.py` codifies `TARGET_FILE_LINES = 500` and `HARD_MAX_FILE_LINES = 650` alongside a `<= 100`-line function ceiling enforced across `src/agy_nexus/*.py`, `host_bridge/*.py`, `web/`, and `web/v9/`. Every backend module currently stays at `<= 500` lines, with automated checks in `tests/test_v408_ghcr_stdio_and_registry.py`, `tests/test_v450_checkpoint1.py`, `tests/test_v474_morning_polish.py`, and `tests/test_step5_unlock_popover_burndown.py`.
- **`75`-Line Backward-Compatible Root Shim (`ag_bridge.py`)**: Preserves compatibility with Docker Compose, `systemd` units, CLI scripts, and test imports by prepending `src/` to `sys.path`, re-exporting core symbols (`mcp`, `praxis_mcp`, `BridgeCompatMiddleware`, `SESSION_STATE`, `is_unlocked`, `main`), and delegating `__main__` directly to `agy_nexus.server.main()`.
- **Non-Blocking Async Thread Offload (`src/agy_nexus/server.py`)**: `_offload_sync_mcp_tools()` inspects FastMCP `_tool_manager._tools` and `_local_provider._components` at startup and wraps synchronous tool callables in `anyio.to_thread.run_sync(functools.partial(...))`, ensuring SQLite reads, git diffs, and Pillow WebP encoding never stall Uvicorn's ASGI event loop. `build_nexus_http_app()` mounts both `mcp` and `praxis_mcp` under `BridgeCompatMiddleware`, whose `_multiplex_lifespan()` coordinates both ASGI lifespans in lockstep.

| Layer | Location | Line Budget | Key Responsibilities |
| :--- | :--- | :---: | :--- |
| Root Shim | `ag_bridge.py` | `75` lines | `sys.path` injection + public symbol re-exports |
| Backend Core | `src/agy_nexus/*.py` | `<= 500` lines/file | Auth, Passkeys/leases, wire compaction, Polyglot, telemetry, Push, Cloud API tools |
| Host Companion | `host_bridge/*.py` | `<= 356` lines/file | `:8098` Language Server discovery, `CreateProject` RPC, `/agentapi`, CIDR auth |
| Quiet UI Studio | `web/` & `web/v9/` | `<= 500` lines/file | Layered CSS tokens (`@layer`), ECharts pacers, Efficiency card, 4-tab Settings, Workspace, Relay |

---

## 3. Two-Doorway Setup Architecture, Passkeys, Leases & Zero-Stdout `--stdio`

The `ag-bridge-mcp` service (`agy-nexus-mcp`) exposes two isolated protocol doorways from a single runtime process, plus a container-native `--stdio` mode:

### External Streamable HTTP Doorway (`ag-bridge-mcp` / `agy-nexus-mcp`)
1. **Capability URL Path & Stateless HTTP**: Mounted at `/{PATH_SECRET}/mcp` (`PATH_SECRET >= 32` hex characters) with `stateless_http=True`, `json_response=True`, and `host_origin_protection=False` behind reverse proxies. `BridgeCompatMiddleware._handle_non_post_http()` returns `204 No Content` (`Allow: POST, OPTIONS`) on `OPTIONS` preflights and strict Streamable HTTP `405 Method Not Allowed` JSON-RPC errors on `GET`/`HEAD`/`DELETE` calls to `/mcp`.
2. **Header Normalization & `tools/list` Compaction**: `_prepare_post_scope_and_summary()` injects `Accept: application/json, text/event-stream` if missing, while `_compact_tools_list_body()` strips empty `_meta.fastmcp.tags` and redundant auto-generated `title` properties from `tools/list` responses (`<= 12 KB` budget).
3. **SHA-256 Passphrase Gate, WebAuthn Passkeys & `1:1:1` Scoped Leases**: `normalize_phrase()` strips non-alphanumeric chars before SHA-256 verification via `hmac.compare_digest()` (`PASS_HASH`). `/web` adds **WebAuthn Passkeys** (`passkey_store.py`, `passkey_auth.py`, `web_auth_routes.py`) issuing HMAC-signed `HttpOnly`, `SameSite=Strict` cookies (`AGY_TRUSTED_PROXIES` + CSRF origin check), while remote `unlock_sessions` waits up to `25s` behind `#v9LeaseApprovalDialog` (`4-char` match code) to mint an atomic `0600` SHA-256-backed `nxl_` lease strictly bound to one `(project_id, session_id)` tuple (`4h` max / `1h` idle revisit defaults, `LEASE_SCOPE_MISMATCH` cross-scope/Relay block, `Lock All Leases` kill-switch).
4. **Configurable Sliding-TTL Lock & Parallel Context Isolation**: `TTL_SECONDS` defaults to `7200` seconds (`MIN_TTL_SECONDS = 300`; set `1800` for 30 minutes). Valid `is_unlocked()` calls refresh `unlocked_at` atomically via `fcntl.flock` + `os.replace()` (`0600`), while `lock_bridge` revokes Deadbolt state and active `nxl_` leases immediately.

### Internal Workstation Doorway (`agy-praxis-mcp`)
- **Deadbolt-Free Local Endpoint with Zero-Trust LAN Guard**: `tools_praxis.py` exposes `FastMCP("agy-praxis-mcp")` (`13` tools: `polyglot_map`, `polyglot_search`, `polyglot_outline`, `praxis_handoff_inbox`, `praxis_claim_handoff`, `praxis_update_handoff`, `praxis_read_relay`, `praxis_mark_relay`, `praxis_post_relay`, `praxis_review_bundle`, `praxis_cloud_review`, `praxis_visual_audit`, `praxis_cloud_plan`) at `/praxis/{PRAXIS_MCP_TOKEN}/mcp` (plus `/polyglot/{POLYGLOT_MCP_TOKEN}/mcp` compatibility routing).
- **Strict `403` Boundary Enforcement**: `BridgeCompatMiddleware._route_praxis_doorway()` rejects (`403`) reverse-proxy headers (`X-Forwarded-*`, `Forwarded`, `CF-Connecting-IP`), duplicate `Host`/`Origin` headers, non-LAN `Host` or `Origin` values, and non-private client IPs before constant-time token verification.

### Zero-Stdout `--stdio` Container Mode
- Passing `--stdio` (or `--stdio=true|1|yes`) invokes `_run_stdio_transport()` (`mcp.run(transport="stdio", show_banner=False)`), routing all startup diagnostics to `sys.stderr` so `stdout` carries strictly valid JSON-RPC messages.

---

## 4. Wire-Budget Engineering & SHA-256 Polyglot Semantic Index

Cloud MCP adapters impose strict `20 KB` payload ceilings on JSON-RPC responses—counting **escaped** bytes inside the outer JSON-RPC wrapper as well as raw UTF-8 characters.

### Dual Raw + Escaped `< 20 KB` Budget & Progressive Compaction
- **Dual Byte Guards (`src/agy_nexus/hygiene.py`)**: `within_wire_budget()` verifies both `len(raw_text.encode("utf-8")) <= WIRE_INNER_CAP_BYTES` (`18500` B) and `len(json.dumps(raw_text, ensure_ascii=False).encode("utf-8")) <= WIRE_ESCAPED_CAP_BYTES` (`19800` B).
- **Progressive Compaction Pipeline (`compact_payload_to_wire_budget`)**: Progressively slices secondary search arrays, compacts multi-repo drift arrays (`(20,4) -> (10,2) -> (6,0) -> (3,0)`), truncates git diffs with cursor hints, and shrinks `file_details` while keeping JSON valid.

### `840px` WebP Thumbnails & `<2ms` Header-Only Fast Path (`src/agy_nexus/tools_media.py`)
- When `include_thumbnails=False`, `read_image_dimensions_fast()` skips image transcoding (`<2ms`) and signs 7-day `/web/media/` & `/web/gallery/` links; when thumbnails are enabled (`limit=2`), Lanczos resizing + WebP quality ladders (`78 -> 22`) keep total inline payloads `< 20 KB`.

### SHA-256 Cached Polyglot Semantic Index & AST Slicer (`polyglot_index.py`, `polyglot_outline.py`, `ast_slicer.py`)
- Maintains `0700`/`0600` per-workspace JSON indexes guarded by `is_sensitive_filename()`, `MAX_INDEX_FILE_BYTES = 524288`, `MAX_INDEXED_FILES = 2500`, and `MEM_DEBOUNCE_SECONDS = 4.0`, plus O(1) `symbol:<path>#<sym>` byte slicing and `body_ast_hash` staleness detection (`relay_symbol_check.py`).

---

## 5. Host Companion (`:8098`), Notifications, SQLite Scanner & Static Showcase

### Host Companion (`:8098`), Live Probe Write-Back & Outbound Pinned HTTPS
- `host_bridge/agy_host_bridge.py` (`127.0.0.1:8098`) pairs constant-time `X-Bridge-Token` + peer CIDR auth (`host_bridge/bridge_security.py`) with Language Server discovery and `CreateProject` RPC (`host_bridge/project_manager.py`).
- `ls_quota_probe.py` (`probe_or_read_quota_snapshot(..., write_if_live=True)`), `telemetry_scanner.py`, and `web_boot.py` persist every successful loopback probe atomically into `0600` `live_quota_snapshot.json` and `quota_history_35d.json`, eliminating stale disk drift between Overwatch and MCP Launch Cards.
- `relay_bus.py`, `notifications_push.py`, and `cloud_http.py` deliver live SSE Bell alerts, RFC 8291 VAPID Web Push (`_PinnedPushAdapter`), HMAC-SHA256 webhooks, and Gemini API calls over DNS-pinned SSRF-hardened HTTPS (blocking private IPs, redirects, and HTTP).

### Privacy-Stripped Static Three-Route Showcase Builder (`scripts/build_github_showcase.py`)
- Assembles `build/gh-pages/` (`./`, `./demo/`, `./docs/`, `.nojekyll`, `window.AGY_STATIC_SHOWCASE = true`, hashed `v9/dist/` bundles, offline ECharts), scrubs PNG metadata chunks (`tEXt`/`zTXt`/`iTXt`/`eXIf`/`tIME`), and enforces fail-closed `scan_showcase_privacy()` (`0` leaks).

---

## 6. Quiet UI Studio (`v9.3.0`), Efficiency & 13-Agent Routing

- **Analytics Topology & Popovers (`web/v9/`)**: `@layer` cascade with zero `!important`, 4 color palettes (`Quiet Maritime`, `Nordic Fjord`, `Editorial Jade`, `Crisp Telemetry`), Row 1 KPIs + `Pool Split`, `5h`/`7d` `Live Quota & Burndown` pacers (`DEMO` badge in demo mode, below-`20%` red projections, expired `100% Standby` rollover, keyboard-soloable footer bars), `#v9EfficiencyCard` (placed immediately above `Activity Heatmap` with `surviving_edited_lines` & `RW`/`RO` role metrics), **Disconnect Detail Drawer** (`#v9DropsDrawer`), **Four-Tab WAI-ARIA Settings**, always-visible unlocked Bell (`#v9NoticeBtn`), `#fa-lock` Deadbolt button, and streamlined `About & Help` (`#v9AboutDialog`).
- **Dual-Pool, `Gemini API Budget` & 13-Agent Cloud Tools**: Separates IDE pools (`Carbon 4`, `Neon 4`, `Hydrogen 4`, `Claude Opus/Sonnet`) from rolling **Gemini API Budget** (`gemini_budget.py`, `$5`/`$20`/`$70`), powering single-shot `praxis_cloud_review` (Tier-0 review), `praxis_visual_audit` (`Hydrogen`, `< 4 KB`), and `praxis_cloud_plan` (`Carbon`, `< 6 KB`).
