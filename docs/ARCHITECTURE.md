# System Architecture & Security

`agy-nexus-mcp` (`v5.6.7`) separates untrusted remote Model Context Protocol transport from local workstation indexing and Language Server telemetry inside a single modular container runtime, paired with an authenticated `:8098` host companion and a zero-CDN Overwatch Studio PWA. Every layer enforces explicit engineering and security boundaries: `<= 500`-line cohesive modules (`650`-line hard cap), `< 20 KB` wire-budgeted MCP responses, `1:1:1` per-chat `nxl_` leases, WebAuthn Passkeys with IP-gated recovery, and fail-closed privacy guarantees.

For user deployment steps and complete tool/role/configuration tables, see [07 · Deployment & Reverse Proxy](DEPLOYMENT.md) and [08 · Tools, Roles & Price Book](REFERENCE.md).

---

## End-to-End System Topology

A single deployment connects six cooperating planes across clear trust boundaries:

1. **Remote & IDE Clients**: Mobile Gemini and Gemini Web connect over HTTPS through a reverse proxy to the remote `/mcp` doorway, while local Antigravity IDE, Claude, and CLI clients connect over LAN or portless `--stdio` JSON-RPC.
2. **Overwatch Studio PWA (`/web`)**: Served directly from the ASGI server with a First-Frame Cookie Gate, WebAuthn Passkey authentication, Push notifications (configurable `30m` default Pending Approval Window), and an **Analytics-First Symmetric 6-Tab Cockpit** (**`Analytics` · `Billing Metrics` · `Handoffs` · `Relays` · `Docs & Captures` · `Git`**) featuring **`Subscription Break-Even & Tier Comparison`**, scoped **`Session & Wave Cost Ledger`** client billing, **Project Notes & Handoffs**, **Live Git Tree & Diffs**, optional-text **Image Pins**, batch uploads, and **`Use in IDE`**.
3. **Single-Container FastMCP Core (`BridgeCompatMiddleware` on `:8765`)**: Composes both `ag-bridge-mcp` (external doorway) and `agy-praxis-mcp` (local IDE doorway) under shared lifespan orchestration, sync-to-thread offloading, **Delta Slices**, and `< 20 KB` wire compaction.
4. **Host Companion (`agy-host-bridge` on `127.0.0.1:8098`)**: Bridges container isolation to host Antigravity Language Servers via `X-Bridge-Token` + CIDR filtering, a `60s` `agy-quota-poller`, `CreateProject` Connect-RPC, `/health` (`capabilities: ["background_api_run"]`), and `agentapi` wakeups / **Background API Run** dispatch.
5. **Authentication & State Hygiene**: Combines WebAuthn Passkeys, `AGY_RECOVERY_ALLOWED_IPS` recovery gating, `0600` atomic `nxl_` lease files, path traversal guards, read-only SQLite access (`?mode=ro`), and `7`-day HMAC-signed `/web/media/` links.
6. **Dual-Pool & API Quota Routing**: Balances high-volume work on the Google `20x` IDE Pool (`Gemini 4 Carbon`, `Gemini 4 Neon`, `Gemini 4 Hydrogen`), conserves the Partner `1x` Pool (`Claude Opus 5.5`, `Claude Sonnet 5.5`), and meters single-shot cloud calls and **Background API Run** jobs against the `Gemini API Budget` (`$5` `5h` / `$20` `7d`) with additive USD tier billing.

---

## Two-Doorway Isolation & Lease-Only MCP

The ASGI runtime isolates external remote access from workstation-local IDE tooling so neither surface inherits the other's attack surface or token footprint.

<svg viewBox="0 0 920 344" width="100%" role="img" aria-label="End-to-End System Topology: Phone and Proxy to Two Doorways, Studio PWA, and Host Companion (:8098)" xmlns="http://www.w3.org/2000/svg">
  <title>End-to-End System Topology: Phone and Proxy to Two Doorways, Studio PWA, and Host Companion (:8098)</title>
  <defs>
    <marker id="arch-p" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
      <path d="M 1 1 L 9 5 L 1 9 z" fill="var(--accent-primary)" />
    </marker>
    <marker id="arch-ok" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
      <path d="M 1 1 L 9 5 L 1 9 z" fill="var(--status-ok)" />
    </marker>
  </defs>
  <rect x="2" y="2" width="916" height="340" rx="10" fill="var(--bg-surface)" stroke="var(--border-subtle)" stroke-width="1.5" />
  <rect x="2" y="2" width="916" height="4" rx="2" fill="var(--accent-primary)" />
  <text x="22" y="32" font-family="sans-serif" font-size="13" font-weight="700" fill="var(--text-primary)">END-TO-END TOPOLOGY — TWO DOORWAYS, STUDIO PWA &amp; HOST COMPANION (:8098)</text>
  <text x="898" y="32" text-anchor="end" font-family="monospace" font-size="10.5" fill="var(--text-secondary)">&lt;= 500L Modules · &lt; 20 KB Wire Cap</text>

  <rect x="20" y="54" width="196" height="92" rx="8" fill="var(--bg-elevated)" stroke="var(--accent-primary)" stroke-width="1.5" />
  <text x="34" y="76" font-family="sans-serif" font-size="12" font-weight="700" fill="var(--text-primary)">Mobile Gemini &amp; Web</text>
  <text x="34" y="96" font-family="monospace" font-size="10.5" fill="var(--text-secondary)">Reverse Proxy (HTTPS)</text>
  <text x="34" y="114" font-family="monospace" font-size="10.5" fill="var(--text-secondary)">/{PATH_SECRET}/mcp</text>
  <text x="34" y="132" font-family="sans-serif" font-size="10.5" fill="var(--text-secondary)">Stateless Streamable HTTP</text>

  <rect x="20" y="160" width="196" height="82" rx="8" fill="var(--bg-elevated)" stroke="var(--status-ok)" stroke-width="1.5" />
  <text x="34" y="182" font-family="sans-serif" font-size="12" font-weight="700" fill="var(--text-primary)">Antigravity IDE &amp; CLI</text>
  <text x="34" y="201" font-family="monospace" font-size="10.5" fill="var(--text-secondary)">LAN Direct / --stdio</text>
  <text x="34" y="218" font-family="monospace" font-size="10.5" fill="var(--text-secondary)">/praxis/{TOKEN}/mcp</text>
  <text x="34" y="234" font-family="sans-serif" font-size="10.5" fill="var(--text-secondary)">0-Stdout JSON-RPC Mode</text>

  <rect x="20" y="256" width="196" height="68" rx="8" fill="var(--bg-elevated)" stroke="var(--border-strong)" />
  <text x="34" y="278" font-family="sans-serif" font-size="12" font-weight="700" fill="var(--text-primary)">Overwatch Studio PWA</text>
  <text x="34" y="297" font-family="monospace" font-size="10.5" fill="var(--text-secondary)">/web + Cookie Gate</text>
  <text x="34" y="314" font-family="sans-serif" font-size="10.5" fill="var(--text-secondary)">Passkeys &amp; Push Alerts</text>

  <rect x="250" y="54" width="224" height="270" rx="10" fill="var(--bg-elevated)" stroke="var(--accent-primary)" stroke-width="1.5" />
  <text x="264" y="76" font-family="sans-serif" font-size="12" font-weight="700" fill="var(--text-primary)">BridgeCompatMiddleware (:8765)</text>

  <rect x="262" y="88" width="200" height="70" rx="6" fill="var(--bg-surface)" stroke="var(--border-subtle)" />
  <text x="274" y="108" font-family="sans-serif" font-size="11.5" font-weight="700" fill="var(--text-primary)">Two-Doorway Lease Gate</text>
  <text x="274" y="126" font-family="monospace" font-size="10" fill="var(--text-secondary)">nxl_ 1:1:1 Lease Policy</text>
  <text x="274" y="143" font-family="monospace" font-size="10" fill="var(--text-secondary)">403 Proxy &amp; Origin Guard</text>

  <rect x="262" y="168" width="200" height="70" rx="6" fill="var(--bg-surface)" stroke="var(--border-subtle)" />
  <text x="274" y="188" font-family="sans-serif" font-size="11.5" font-weight="700" fill="var(--text-primary)">Wire Payload Compactor</text>
  <text x="274" y="206" font-family="monospace" font-size="10" fill="var(--text-secondary)">&lt;= 18.5 KB raw / &lt; 20 KB</text>
  <text x="274" y="223" font-family="monospace" font-size="10" fill="var(--text-secondary)">anyio.to_thread + WebP</text>

  <rect x="262" y="248" width="200" height="66" rx="6" fill="var(--bg-surface)" stroke="var(--border-subtle)" />
  <text x="274" y="268" font-family="sans-serif" font-size="11.5" font-weight="700" fill="var(--text-primary)">Web Auth &amp; Media HMAC</text>
  <text x="274" y="286" font-family="monospace" font-size="10" fill="var(--text-secondary)">WebAuthn + IP Recovery</text>
  <text x="274" y="303" font-family="monospace" font-size="10" fill="var(--text-secondary)">7-Day /web/media/ Links</text>

  <rect x="508" y="54" width="198" height="126" rx="8" fill="var(--bg-surface)" stroke="var(--status-ok)" stroke-width="1.5" />
  <text x="522" y="76" font-family="sans-serif" font-size="12" font-weight="700" fill="var(--text-primary)">Praxis &amp; Polyglot (13)</text>
  <text x="522" y="96" font-family="monospace" font-size="10.5" fill="var(--text-secondary)">~14 KB AST Outlines</text>
  <text x="522" y="114" font-family="monospace" font-size="10.5" fill="var(--text-secondary)">&lt;repo-slug&gt;-NN Inbox</text>
  <text x="522" y="132" font-family="monospace" font-size="10.5" fill="var(--text-secondary)">Cross-Project Notes Bus</text>
  <text x="522" y="150" font-family="sans-serif" font-size="10.5" fill="var(--text-secondary)">3 Cloud API Tools</text>

  <rect x="508" y="194" width="198" height="130" rx="8" fill="var(--bg-surface)" stroke="var(--border-strong)" />
  <text x="522" y="216" font-family="sans-serif" font-size="12" font-weight="700" fill="var(--text-primary)">Host Companion :8098</text>
  <text x="522" y="236" font-family="monospace" font-size="10.5" fill="var(--text-secondary)">127.0.0.1 / Docker CIDR</text>
  <text x="522" y="254" font-family="monospace" font-size="10.5" fill="var(--text-secondary)">X-Bridge-Token Auth</text>
  <text x="522" y="272" font-family="monospace" font-size="10.5" fill="var(--text-secondary)">60s agy-quota-poller</text>
  <text x="522" y="290" font-family="sans-serif" font-size="10.5" fill="var(--text-secondary)">probe_quota &amp; agentapi</text>

  <rect x="736" y="54" width="164" height="126" rx="8" fill="var(--bg-elevated)" stroke="var(--border-strong)" />
  <text x="750" y="76" font-family="sans-serif" font-size="12" font-weight="700" fill="var(--text-primary)">State &amp; SQLite RO</text>
  <text x="750" y="96" font-family="monospace" font-size="10" fill="var(--text-secondary)">0600 nxl_ Leases</text>
  <text x="750" y="114" font-family="monospace" font-size="10" fill="var(--text-secondary)">0700/0600 Polyglot</text>
  <text x="750" y="132" font-family="monospace" font-size="10" fill="var(--text-secondary)">summaries.db?mode=ro</text>
  <text x="750" y="150" font-family="monospace" font-size="10" fill="var(--text-secondary)">quota_history_400d</text>

  <rect x="736" y="194" width="164" height="130" rx="8" fill="var(--bg-elevated)" stroke="var(--border-strong)" />
  <text x="750" y="216" font-family="sans-serif" font-size="12" font-weight="700" fill="var(--text-primary)">Dual Quota &amp; API</text>
  <text x="750" y="236" font-family="monospace" font-size="10" fill="var(--text-secondary)">Google 20x IDE Pool</text>
  <text x="750" y="254" font-family="monospace" font-size="10" fill="var(--text-secondary)">Partner 1x IDE Pool</text>
  <text x="750" y="272" font-family="monospace" font-size="10" fill="var(--text-secondary)">Gemini API ($5/$20)</text>
  <text x="750" y="290" font-family="sans-serif" font-size="10" fill="var(--text-secondary)">13-Agent Routing</text>

  <line x1="216" y1="100" x2="248" y2="114" stroke="var(--accent-primary)" stroke-width="1.8" marker-end="url(#arch-p)" />
  <line x1="216" y1="201" x2="248" y2="201" stroke="var(--status-ok)" stroke-width="1.8" marker-end="url(#arch-ok)" />
  <line x1="216" y1="290" x2="248" y2="281" stroke="var(--accent-primary)" stroke-width="1.8" marker-end="url(#arch-p)" />
  <line x1="474" y1="118" x2="506" y2="118" stroke="var(--status-ok)" stroke-width="1.8" marker-end="url(#arch-ok)" />
  <line x1="474" y1="246" x2="506" y2="246" stroke="var(--accent-primary)" stroke-width="1.8" marker-end="url(#arch-p)" />
  <line x1="706" y1="118" x2="734" y2="118" stroke="var(--status-ok)" stroke-width="1.8" marker-end="url(#arch-ok)" />
  <line x1="706" y1="259" x2="734" y2="259" stroke="var(--accent-primary)" stroke-width="1.8" marker-end="url(#arch-p)" />
</svg>

### Network Ports & Doorway Boundaries

| Doorway / Component | Bind & Port | Route / Transport | Auth & Isolation Boundary |
| :--- | :--- | :--- | :--- |
| **External Nexus (`ag-bridge-mcp`)** | `0.0.0.0:8765` (`BIND_PORT`) | `/{PATH_SECRET}/mcp` (Stateless Streamable HTTP) | `PATH_SECRET` (`>= 32` hex) + **100% Lease-Only MCP** (`nxl_` `1:1:1` per-chat leases, `read_only` / `read_handoff`, home-project scoping) |
| **Internal Praxis (`agy-praxis-mcp`)** | `0.0.0.0:8765` (`BIND_PORT`) | `/praxis/{PRAXIS_MCP_TOKEN}/mcp` (`/polyglot/...` alias) | `403` on reverse-proxy headers (`X-Forwarded-*`, `Forwarded`, `CF-Connecting-IP`), browser `Origin`, duplicate `Host`/`Origin`, or non-private IP |
| **Overwatch Studio (`/web`)** | `0.0.0.0:8765` (`BIND_PORT`) | `/web`, `/web/api/*`, `/web/media/*`, `/web/gallery/*` | First-Frame Cookie Gate (`HttpOnly; SameSite=Strict` Passkey cookie, `Vary: Accept-Encoding, Cookie`), Passkey-only external DOM, CSRF origin check, `7`-day HMAC links |
| **OCI `--stdio` Container** | None (`0` open ports) | JSON-RPC over `stdin`/`stdout` | Diagnostics pinned to `stderr`; private tools require an active per-chat `nxl_` lease (`LEASE_REQUIRED`) |
| **Host Companion (`agy-host-bridge`)** | `127.0.0.1:8098` (`HOST_BRIDGE_BIND_PORT`) | `POST /agentapi`, `GET /health` | Constant-time `X-Bridge-Token` + `HOST_BRIDGE_ALLOWED_CIDRS` (`127.0.0.0/8`, `::1/128`, Docker bridge); `/health` advertises `capabilities: ["background_api_run"]` |

### External Doorway & 100% Lease-Only Enforcement

1. **Stateless Capability Route**: `ag-bridge-mcp` mounts at `/{PATH_SECRET}/mcp` behind a reverse proxy with `stateless_http=True`, `json_response=True`, and `host_origin_protection=False`. `BridgeCompatMiddleware._handle_non_post_http()` returns `204 No Content` (`Allow: POST, OPTIONS`) on `OPTIONS` preflights and strict Streamable HTTP `405 Method Not Allowed` JSON-RPC errors on `GET`, `HEAD`, or `DELETE` requests to `/mcp`.
2. **Per-Chat `1:1:1` `nxl_` Leases**: Global passphrases are retired (`LEASE_REQUIRED`). Every private MCP tool calls `require_mcp_lease()` (`lease_policy.py`, `session_leases.py`, `dual_leases.py`). Remote `unlock_sessions(request_lease_session=..., caller_project=..., chat_label=..., scope=...)` blocks up to `25s` behind `#v9LeaseApprovalDialog` (`4`-character match code) to mint an atomic `0600` SHA-256-backed `nxl_` lease bound strictly to one `(project_id, session_id)` chat lane.
3. **Scoped Capabilities, Dual Tiers & Sliding Windows**: Leases support coexisting **`Standing Read-Only`** (`Active until revoked`) and timed `read_write` / `read_handoff` fallback tiers (`dual_leases.py`), with Studio pills for `2h · 4h · 8h` timed write/handoff duration and `1h · 2h · 4h` sliding idle revisit timers (backend validation supports `1h–12h` max lifetimes and `15m–4h` idle revisit windows, refreshed atomically on `touch=True` via `fcntl.flock` + `os.replace()`). `send_handoff_and_resume` requires `read_handoff`, defaults to `allow_chained_publish=False` (stage-and-preview only without auto-push), and never auto-mints leases; `scrub_nxl_tokens()` strips lease secrets from outputs and persisted handoffs, `lock_bridge` revokes only the active chat's lease, and **Lock All Leases** revokes all active leases and web sessions immediately.
4. **Greenfield Cold-Start Lease & Zero-Session Project Mount**: Passing `new_project:<slug>` (or `create_new_project=True`) to `unlock_sessions` validates the slug and holds a `PENDING_APPROVAL` match-code prompt (`lease_discovery.py`) without writing to disk. Strictly on approval, `lease_requests._bootstrap_new_project_on_approve()` calls `:8098` host bridge `ensure-project` and issues a zero-session project mount (`allow_zero_session_project=True` in `lease_policy.py`, permitting workspace files, git diffs, and `docs/WORKFLOWS.md` while failing closed on session-only `transcript:` and `brain:` URIs) that binds automatically when the first IDE session starts.

### Internal Workstation Doorway (`agy-praxis-mcp`) & `--stdio`

- **Zero-Trust LAN Guard**: `tools_praxis.py` exposes `FastMCP("agy-praxis-mcp")` with `13` local tools (`polyglot_map`, `polyglot_search`, `polyglot_outline`, `praxis_handoff_inbox`, `praxis_claim_handoff`, `praxis_update_handoff`, `3` cross-project notes bus tools, `praxis_review_bundle`, `praxis_cloud_review`, `praxis_visual_audit`, `praxis_cloud_plan`). `BridgeCompatMiddleware._route_praxis_doorway()` rejects reverse-proxy headers, duplicate `Host`/`Origin` headers, non-LAN hosts or origins, and non-private client IPs with `403` before constant-time token verification.
- **Zero-Stdout `--stdio` Mode**: Passing `--stdio` (or `--stdio=true|1|yes`) invokes `_run_stdio_transport()` (`mcp.run(transport="stdio", show_banner=False)`), routing all startup diagnostics to `sys.stderr` so `stdout` carries strictly valid JSON-RPC frames.

---

## Dual-Pool Quota & Model Routing Check

To prevent weekly Partner capacity exhaustion during routine engineering passes, execution is partitioned across the Google `20x` IDE Pool, the Partner `1x` IDE Pool, and the metered `Gemini API Budget`.

<svg viewBox="0 0 920 300" width="100%" role="img" aria-label="Two-Doorway Security Gate and Dual-Pool Quota Routing" xmlns="http://www.w3.org/2000/svg">
  <title>Two-Doorway Security Gate and Dual-Pool Quota Routing</title>
  <defs>
    <marker id="dp-p" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
      <path d="M 1 1 L 9 5 L 1 9 z" fill="var(--accent-primary)" />
    </marker>
    <marker id="dp-ok" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
      <path d="M 1 1 L 9 5 L 1 9 z" fill="var(--status-ok)" />
    </marker>
  </defs>
  <rect x="2" y="2" width="916" height="296" rx="10" fill="var(--bg-surface)" stroke="var(--border-subtle)" stroke-width="1.5" />
  <rect x="2" y="2" width="916" height="4" rx="2" fill="var(--status-ok)" />
  <text x="22" y="32" font-family="sans-serif" font-size="13" font-weight="700" fill="var(--text-primary)">TWO-DOORWAY SECURITY GATE &amp; DUAL-POOL QUOTA ROUTING</text>
  <text x="898" y="32" text-anchor="end" font-family="monospace" font-size="10.5" fill="var(--text-secondary)">Google 20x + Partner 1x + API Budget</text>

  <rect x="20" y="54" width="250" height="222" rx="8" fill="var(--bg-elevated)" stroke="var(--border-strong)" />
  <text x="36" y="78" font-family="sans-serif" font-size="12" font-weight="700" fill="var(--text-primary)">Security &amp; Lease Gate</text>
  <text x="36" y="102" font-family="monospace" font-size="10.5" fill="var(--text-secondary)">Passkeys (WebAuthn) on /web</text>
  <text x="36" y="124" font-family="monospace" font-size="10.5" fill="var(--text-secondary)">AGY_RECOVERY_ALLOWED_IPS</text>
  <text x="36" y="146" font-family="monospace" font-size="10.5" fill="var(--text-secondary)">nxl_ 1:1:1 (4-Char Code)</text>
  <text x="36" y="168" font-family="monospace" font-size="10.5" fill="var(--text-secondary)">Standing + 2h/4h/8h · 1h-4h Idle</text>
  <text x="36" y="190" font-family="monospace" font-size="10.5" fill="var(--text-secondary)">403 Proxy Guard (/praxis)</text>
  <text x="36" y="212" font-family="monospace" font-size="10.5" fill="var(--text-secondary)">0600 State + Path Guards</text>
  <text x="36" y="242" font-family="sans-serif" font-size="10.5" fill="var(--text-secondary)">Fail-Closed Boundary Check</text>

  <rect x="316" y="54" width="268" height="102" rx="8" fill="var(--bg-surface)" stroke="var(--accent-primary)" stroke-width="1.5" />
  <text x="332" y="78" font-family="sans-serif" font-size="12" font-weight="700" fill="var(--text-primary)">Google 20x IDE Pool</text>
  <text x="332" y="100" font-family="monospace" font-size="10.5" fill="var(--text-secondary)">Gemini 4 Carbon / Neon / Hydrogen</text>
  <text x="332" y="120" font-family="monospace" font-size="10.5" fill="var(--text-secondary)">0% Partner Quota Usage</text>
  <text x="332" y="140" font-family="sans-serif" font-size="10.5" fill="var(--text-secondary)">Scouts, Surgeons &amp; Mode A</text>

  <rect x="316" y="174" width="268" height="102" rx="8" fill="var(--bg-surface)" stroke="var(--border-strong)" />
  <text x="332" y="198" font-family="sans-serif" font-size="12" font-weight="700" fill="var(--text-primary)">Partner 1x IDE Pool</text>
  <text x="332" y="220" font-family="monospace" font-size="10.5" fill="var(--text-secondary)">Claude Opus 5.5 / Sonnet 5.5</text>
  <text x="332" y="240" font-family="monospace" font-size="10.5" fill="var(--text-secondary)">Conserved Weekly Capacity</text>
  <text x="332" y="260" font-family="sans-serif" font-size="10.5" fill="var(--text-secondary)">Strike-2 &amp; Mode B Review</text>

  <rect x="630" y="54" width="270" height="222" rx="8" fill="var(--bg-elevated)" stroke="var(--status-ok)" stroke-width="1.5" />
  <text x="646" y="78" font-family="sans-serif" font-size="12" font-weight="700" fill="var(--text-primary)">Quota Poller &amp; 13-Agent Routing</text>
  <text x="646" y="102" font-family="monospace" font-size="10.5" fill="var(--text-secondary)">60s probe_quota (:8098)</text>
  <text x="646" y="124" font-family="monospace" font-size="10.5" fill="var(--text-secondary)">5h &amp; 7d % Left (OK/LOW/Standby)</text>
  <text x="646" y="146" font-family="monospace" font-size="10.5" fill="var(--text-secondary)">Gemini API Budget ($5 / $20)</text>
  <text x="646" y="168" font-family="monospace" font-size="10.5" fill="var(--text-secondary)">Cloud Review / Audit / Plan</text>
  <text x="646" y="190" font-family="monospace" font-size="10.5" fill="var(--text-secondary)">12 Subagents (&lt;= 120 Steps)</text>
  <text x="646" y="212" font-family="monospace" font-size="10.5" fill="var(--text-secondary)">model_catalog + cost_ledger</text>
  <text x="646" y="242" font-family="sans-serif" font-size="10.5" fill="var(--text-secondary)">4-Line Composer Launch Card</text>

  <line x1="270" y1="105" x2="314" y2="105" stroke="var(--accent-primary)" stroke-width="1.8" marker-end="url(#dp-p)" />
  <line x1="270" y1="225" x2="314" y2="225" stroke="var(--status-ok)" stroke-width="1.8" marker-end="url(#dp-ok)" />
  <line x1="584" y1="105" x2="628" y2="125" stroke="var(--accent-primary)" stroke-width="1.8" marker-end="url(#dp-p)" />
  <line x1="584" y1="225" x2="628" y2="205" stroke="var(--status-ok)" stroke-width="1.8" marker-end="url(#dp-ok)" />
</svg>

- **Google `20x` IDE Pool**: Routes reconnaissance, documentation, everyday coding, and Mode A checks through `Gemini 4 Carbon`, `Gemini 4 Neon`, and `Gemini 4 Hydrogen` with `0%` Partner quota consumption.
- **Partner `1x` IDE Pool**: Reserves `Claude Opus 5.5` and `Claude Sonnet 5.5` for Strike-2 escalations, high-risk architecture verification, and Mode B security reviews.
- **Gemini API Budget, Additive USD Billing & `60s` Host Quota Poller**: `gemini_budget.py` tracks `$5` (`5h`) and `$20` (`7d`) tiers synchronized with Google Pool reset clocks for single-shot `praxis_cloud_review`, `praxis_visual_audit` (`< 4 KB`), `praxis_cloud_plan` (`< 6 KB`), and **Background API Run** jobs (`bg_api_runner.py`). Meanwhile, the `:8098` `agy-quota-poller` records `live_quota_snapshot.json` and `quota_history_400d.json` so `Live Quota & Burndown` (`OK` / `LOW` / `Standby`, `70/30` trend-weighted `Expected` curves, `100% Standby` rollover), `tier_billing.py` additive USD tier billing, and effective-dated `model_catalog.json` + `cost_ledger.json` Price Book attribution remain aligned.

---

## `BridgeCompatMiddleware` & Wire Payload Budget

Cloud MCP adapters impose a strict `20 KB` ceiling on JSON-RPC responses, counting **escaped** bytes inside the outer JSON-RPC transport envelope alongside raw UTF-8 characters. `BridgeCompatMiddleware` normalizes transport framing and enforces deterministic response compaction before frames leave the server:

| Transport & Budget Guard | Module | Budget / Ceiling | Runtime Behavior |
| :--- | :--- | :--- | :--- |
| **Header & `tools/list` Framing** | `src/agy_nexus/server.py` | `<= 12 KB` schema payload | `_prepare_post_scope_and_summary()` injects missing `Accept: application/json, text/event-stream` headers; `_compact_tools_list_body()` strips empty `_meta.fastmcp.tags` and redundant auto-generated `title` fields |
| **Dual Wire Byte Guards** | `src/agy_nexus/hygiene.py` | `18,500 B` raw / `19,800 B` escaped | `within_wire_budget()` verifies both unescaped UTF-8 and `json.dumps()` escaped lengths to prevent outer JSON-RPC envelope overflow |
| **Progressive Compaction & Delta Slices** | `src/agy_nexus/hygiene.py`, `delta_slices.py` | `< 20 KB` wire target | `compact_payload_to_wire_budget()` trims secondary arrays, drift tuples `(20, 4) -> (3, 0)`, and diff tails while `delta_slices.py` emits compact incremental session/diff slices |
| **Header-Only Media Fast Path** | `src/agy_nexus/tools_media.py` | `< 2 ms` (`include_thumbnails=False`) | `read_image_dimensions_fast()` avoids image transcoding and emits signed `7`-day `/web/media/` and `/web/gallery/` links |
| **Budgeted WebP Thumbnails** | `src/agy_nexus/tools_media.py` | `840px` max edge, `limit=2` | Lanczos downscaling + WebP quality ladder (`78 -> 22`) keeps inline `ImageContent` responses inside the `< 20 KB` wire cap |

---

## Single-Container FastMCP Composition & Host Companion (`:8098`)

Production code avoids both monolithic scripts and fragmented micro-files by enforcing deterministic module boundaries checked by automated tests (`src/agy_nexus/hygiene.py`: `TARGET_FILE_LINES = 500`, `HARD_MAX_FILE_LINES = 650`, and a `<= 100`-line function ceiling):

| Layer | Location | Line Budget | Key Responsibilities |
| :--- | :--- | :---: | :--- |
| **Root Shim** | `ag_bridge.py` | `75` lines | Prepends `src/` to `sys.path`, re-exports `SESSION_STATE`, `mcp`, `praxis_mcp`, `BridgeCompatMiddleware`, and delegates `__main__` to `agy_nexus.server.main()` |
| **Backend Core** | `src/agy_nexus/*.py` | `<= 500` lines/file | `nxl_` lease policy (`dual_leases.py`, `lease_discovery.py`), `reply_guidance.py`, `workflow_baseline.py`, `workflow_gate.py`, `fleet_index.py`, `error_scan_cache.py`, `stats_swr.py`, WebAuthn Passkeys & IP-gated recovery, wire compaction, Polyglot index, telemetry (`difficulty_telemetry.py`, `speed_telemetry.py`, `speed_horizons.py`, `execution_mode.py`), `quota_pacer_period.py`, `bg_api_runner.py`, `delta_slices.py`, `tier_billing.py`, `project_billing.py`, `image_pins.py`, `visual_matrix_checks.py`, Push, Cloud API tools |
| **Host Companion** | `host_bridge/*.py` | `<= 405` lines/file | `:8098` Language Server discovery, `60s` quota poller, `CreateProject` Connect-RPC, `/health` (`capabilities: ["background_api_run"]`), `/agentapi`, CIDR + token guard |
| **Overwatch Studio** | `web/` & `web/v9/` | `<= 500` lines/file | Layered CSS tokens (`@layer`, zero `!important`), symmetric 6-tab cockpit (**`Analytics` · `Billing Metrics` · `Handoffs` · `Relays` · `Docs & Captures` · `Git`**), `Use in IDE`, ECharts pacers (`v9_burndown.js` + `v9_pacer_math.js`), `v9_cockpit_nav.js`, `v9_billing_client.{js,css}`, `v9_billing_unified.{css,js}`, `v9_workload_unified.{css,js}`, `v9_speed_card.{css,js}`, `v9_speed_plot.js`, `v9_speed_trends.js`, `v9_speed_difficulty.{js,css}`, `v9_cadence_rhythm.{js,css}`, `v9_demo_cadence.js`, `v9_plot_help.{css,js}`, `v9_project_palette.js`, `v9_git_{view,inspector,rail}.{js,css}`, `v9_analytics_state.js`, `v9_workspaces_state.js`, `v9_billing_math.js`, `v9_workspace_notes.js`, `v9_lightbox_pins.js`, centered three-group User Profile overlay (`v9_overlay_shell.css`, `v9_overlay_helpers.js`: `Account and Access`, `Settings`, `System and Community`, `< 780px` single-picker collapse, `Lock Studio` footer) |

- **Multiplexed ASGI Lifespan & Thread Offloading (`src/agy_nexus/server.py`)**: `build_nexus_http_app()` mounts both `mcp` and `praxis_mcp` under `BridgeCompatMiddleware`, whose `_multiplex_lifespan()` coordinates both ASGI lifespans in lockstep. At startup, `_offload_sync_mcp_tools()` wraps synchronous `_tool_manager._tools` and `_local_provider._components` callables in `anyio.to_thread.run_sync(functools.partial(...))` so SQLite queries, git diffs, and Pillow transcoding never stall Uvicorn's event loop.
- **Host Companion (`host_bridge/agy_host_bridge.py`, `host_bridge/project_manager.py`)**: On startup, `start_quota_poller_thread()` launches the idempotent `agy-quota-poller` daemon thread (`AGY_QUOTA_POLL_SECONDS`, default `60s`, clamped `15–3600s`). `GET /health` advertises `capabilities: ["background_api_run"]` for `bg_api_runner.py` dispatch via `POST /agentapi` (`{"action": "background_api_run"}`). When containerized `ls_quota_probe.py` cannot reach host loopback Language Servers directly (`source="ls_direct"`), `_probe_host_bridge_quota()` invokes `POST /agentapi` (`{"action": "probe_quota"}`, `2.0s` timeout) on `:8098` with `Cache-Control: no-store`. Outbound alerts in the cross-project notes bus, `notifications_push.py` (RFC 8291 VAPID Web Push via `_PinnedPushAdapter`, HMAC-SHA256 webhooks), and `cloud_http.py` use DNS-pinned SSRF-hardened HTTPS that blocks private IPs, redirects, and plain HTTP.
- **`v5.4.1–v5.6.7` Unified Telemetry Charts, Wire Guards, Warm RAM Switching & User Profile Overlay**:
  - `src/agy_nexus/{wire_window,handoff_wire_budget,stats_slices,speed_cost}.py` & `web/v9/{v9_wire_card,v9_billing_scatter}.{css,js}`, `v9_widescreen_plots.css`, `v9_bucket_rollup.js`: Add Option 1 `20 KB` Gemini cap vs. uncapped Local IDE wire analytics (`10,000`-call stratified window), `< 19.5 KB` (`<= 19,499` escaped bytes) `send_handoff_and_resume` wire guard preserving full markdown on disk, sub-`6 ms` warm RAM span/resolution switches, individual-run **Efficiency Map** & Billing **Run Cost Map**, and wide-screen `~2x` plot sizing.
  - `web/v9/v9_overlay_shell.css` & `web/v9/v9_overlay_helpers.js`: Render the centered three-group **User Profile overlay** (**`Account and Access`**, **`Settings`**, **`System and Community`**) with a persistent **`Lock Studio`** footer, collapsing to a single-picker `<select>` below `780px`.
  - `web/v9/v9_workload_unified.{css,js}` & `src/agy_nexus/difficulty_telemetry.py`: Unify **`Workload Over Time`** (`Models`, `Subagents`, `Projects` / scoped `Sessions`, `Combined` vs. `L-M-H` complexity split).
  - `web/v9/v9_speed_card.{css,js}`, `v9_speed_plot.js`, `v9_speed_trends.js`, `v9_speed_difficulty.{js,css}`, `src/agy_nexus/speed_telemetry.py`, & `src/agy_nexus/speed_horizons.py`: Power **`Efficiency Map`** (**`Cache Efficiency`** with `Uncached Equivalent` contours and **`Task Difficulty & Pace`** log-log `Steps per Run` vs. `Seconds per Step` with `30s · 2m · 10m · 30m` iso-duration contours and routing fit badges, `Runs | Off` individual-run scatter, `Span → 7d → 5h` trend overlays).
  - `src/agy_nexus/execution_mode.py`, `web/v9/v9_cadence_rhythm.{js,css}`, & `web/v9/v9_demo_cadence.js`: Attribute Manual vs. Automated execution across 24-hour cadence slots, resolve the next `5h` quota reset pin/badge, and render daypart `Automated %` mini-bars with deterministic demo cadence synthesis.
  - `web/v9/v9_plot_help.{css,js}` & `web/v9/v9_project_palette.js`: Attach **circular plot info popovers** across all 7 chart cards (`heatmap`, `quota`, `workload`, `billing`, `speed`, `wire`, `cadence`) and assign deterministic **Top-10 project palette** colors with a grayscale `Other Projects` rollup.
  - `src/agy_nexus/{lease_discovery,lease_requests,lease_policy}.py`: Handle **Greenfield Cold-Start Lease & Zero-Session Project Mount** (`new_project:<slug>` match-code approval -> host bridge `ensure-project` bootstrap on approve -> zero-session project mount via `allow_zero_session_project=True` & automatic first-session binding).
  - `src/agy_nexus/reply_guidance.py`: Enforces **Plain-Prose Mobile Translation** (`PLAIN_PROSE_TRANSLATION_RULE`, `ERROR_REPLY_GUIDANCE`) so mobile replies translate internal identifiers, parameter flags, error codes, and file paths into everyday prose with zero grey inline backtick pills and reserve backticks strictly for copy-paste runnable commands.
  - `src/agy_nexus/workflow_baseline.py` & `workflow_gate.py`: Assemble and fingerprint the **Modular Workflow Index** (`docs/WORKFLOWS.md` + `docs/workflows/*.md`, each `<= 500` lines) so headless agents and IDE sessions load the complete `WF-01..WF-12` baseline without truncation.
- **`v5.2.0–v5.4.0` Unified Scope Cockpit, Client Billing & Git Modules**:
  - `src/agy_nexus/project_billing.py`: Computes scoped project billing attribution (`Project API Retail Value`, `True Allocated Project Cost`, `Prompt Cache Savings`, `Project Unit Economics`), `Session & Wave Cost Ledger` (`Copy Client Summary`), and `Project Model Rate Card Breakdown` against active `Price Book` rates.
  - `src/agy_nexus/git_prober.py` & `git_web_routes.py`: Provide read-only Git repository, branch/worktree topology, commit lineage, status, and bounded diff inspection behind WebAuthn Passkeys and path-traversal guards.
  - `web/v9/v9_billing_client.{js,css}` & `web/v9/v9_billing_unified.{css,js}`: Render Tab 2 (**`Billing Metrics`**) across both **`Home`** (`Client & Project Cost Breakdown`, `Subscription Break-Even & Tier Comparison`, `Gemini API Budget Governor & Price Book`, unified **`Daily Cost`** across `Models` and `Projects`) and scoped client views.
  - `web/v9/v9_{cockpit.css,cockpit_nav.js,projects_modal.js,handoffs_view.js,git_view.js}`: Implement the symmetric 6-tab cockpit navigation, searchable **`Projects`** modal, **`Handoffs`**, and **`Git Cockpit`** views.
- **v5.1.0 Core & Split Studio Modules**:
  - `src/agy_nexus/dual_leases.py`: Coexisting standing `read_only` (`Active until revoked`) and timed `read_write` / `read_handoff` fallback lease helpers (`scope_satisfies()`, `lease_tier()`).
  - `src/agy_nexus/fleet_index.py`: Two-layer RAM fleet index combining a Layer-1 incremental `mtime` ledger (`FleetLedger`) with a Layer-2 pure RAM window slicer for sub-second period switching.
  - `src/agy_nexus/error_scan_cache.py`: Layer-1 RAM and v2 `0600` disk cache helpers for incremental transcript error telemetry.
  - `src/agy_nexus/stats_swr.py`: Stale-while-revalidate stats cache pairing a decoupled live quota overlay, single-flight coalescing, and 5-minute background health/MCP warmers.
  - `src/agy_nexus/bg_api_runner.py`: Validates `:8098` `/health` (`capabilities: ["background_api_run"]`), `Gemini API Budget` headroom, and `allow_chained_publish=False` before dispatching **Background API Run** jobs (`POST /agentapi`).
  - `src/agy_nexus/delta_slices.py`: Generates bounded incremental **Delta Slices** for session timelines and code diffs inside the `< 20 KB` wire budget.
  - `src/agy_nexus/tier_billing.py`: Computes additive USD tier billing across IDE pools and metered API usage.
  - `src/agy_nexus/image_pins.py`: Stores and validates optional-text **Image Pins** and batch upload annotations for **`Docs & Captures`**.
  - `src/agy_nexus/visual_matrix_checks.py`: Executes deterministic headless DOM/layout contract assertions for the visual verification matrix.
  - **Split Studio Modules (`web/v9/`)**: `v9_analytics_state.js`, `v9_workspaces_state.js`, `v9_billing_math.js`, `v9_workspace_notes.js`, and `v9_lightbox_pins.js` partition **`Analytics`**, **`Billing Metrics`**, **`Relays`**, **`Docs & Captures`** (`Use in IDE`), and optional-text lightbox **Image Pins** cleanly below the `500`-line target.

---

## WebAuthn Passkeys, Approved-IP Recovery & State Hygiene

1. **First-Frame Cookie Gate, Passkey-Only External DOM & `/web/approve` Recovery (`web_routes.py`, `passkey_store.py`, `passkey_auth.py`, `web_auth_routes.py`, `web/approve.html`)**: On every `GET` or `HEAD` to `/web` or `/web/v9`, `_resolve_html_boot_auth()` evaluates `authorize_web_request()`, `verify_web_session_cookie()`, `has_registered_passkeys()`, and `is_password_login_allowed()` in `< 1 ms`. `apply_html_boot_gate()` injects `window.__AGY_BOOT_AUTH` into `<head>`, pre-hides `#v9AuthOverlay`, and strips `AGY_RECOVERY_PASSWORD_START..END` via `_omit_password_login_html()` outside `AGY_RECOVERY_ALLOWED_IPS` so external browsers receive a strictly Passkey-only DOM. Every rendered HTML shell returns `Cache-Control: no-store, no-cache, must-revalidate` and `Vary: Accept-Encoding, Cookie` (`merge_vary_headers()`). On `/web/approve`, any `401` response clears the active dialog into an inline **Passkey session-expiry re-prompt** (`Sign in with Passkey`) so approvals resume in place, while resolved or superseded notification links surface an explicit **`Review Active`** fallback button when another pending lease request is waiting.
2. **Approved-IP Recovery & Cookie Hardening (`recovery_auth.py`)**: `AGY_RECOVERY_PASSWORD` and `AGY_RECOVERY_PASSWORD_HASH` are accepted exclusively from `AGY_RECOVERY_ALLOWED_IPS` (`403 RECOVERY_IP_NOT_ALLOWED` elsewhere). Web sessions issue HMAC-signed `HttpOnly; SameSite=Strict` cookies (`TTL_SECONDS = 7200` default, `MIN_TTL_SECONDS = 300`) protected by `AGY_TRUSTED_PROXIES` and CSRF origin checks.
3. **Path Traversal Guards, `0600` State Files, Read-Only SQLite & Depersonalized Showcase Export**: State persistence enforces `0700` directories and `0600` atomic `fcntl.flock` + `os.replace()` writes for `nxl_` leases, Passkey credentials, `live_quota_snapshot.json`, and `quota_history_400d.json`. Antigravity session databases open strictly read-only (`conversation_summaries.db?mode=ro`), media endpoints require `7`-day (`604800s`) HMAC-signed `/web/media/<exp>/<sig>` tokens with canonical path-root containment checks, the depersonalized real-data showcase exporter (`scripts/export_depersonalized_showcase.py` + `scripts/showcase_privacy_ext.py`) scrubs live `speed_first_pass`, `difficulty_workload`, `daily_cost_by_pool`, and `workspace_series` payloads into realistic general software project aliases behind fail-closed `assert_no_export_leaks()` checking, and `scripts/build_github_showcase.py` strips PNG metadata chunks (`tEXt`/`zTXt`/`iTXt`/`eXIf`/`tIME`) and enforces fail-closed `scan_showcase_privacy()`.

---

## Polyglot Semantic Code Index & Cross-Project Notes Bus

- **Bounded SHA-256 AST Index (`src/agy_nexus/polyglot_index.py`)**: Indexes up to `2,500` source files (`512 KB`/file ceiling) inside `0700`/`0600` storage filtered by `is_sensitive_filename()` with a `4.0s` filesystem debounce and `body_ast_hash` drift tracking. `polyglot_map`, `polyglot_search`, and `polyglot_outline` deliver compact `~14 KB`-scale AST outlines so subagents read only targeted symbol ranges instead of whole files.
- **1:1:1 Chat Lanes & Cross-Project Notes Bus**: Remote MCP `polyglot:search`, session trees, and `30`-day **Project Notes & Handoffs** (`@gemini` escalations and cross-repo handoffs via the Cross-Project Notes Bus) are scoped to each leased chat's home project (`LEASE_SCOPE_MISMATCH` on cross-project reads) with per-project read receipts, `< 20 KB` payload caps, and automatic `nxl_` token scrubbing.
