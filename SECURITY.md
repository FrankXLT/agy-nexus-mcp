# Security Architecture & Policy (`v4.9.3`)

**AGY-Nexus MCP** (`agy-nexus-mcp`) bridges remote AI clients (Gemini Mobile, Gemini Web, Gemini Tasks) and local IDE workspaces over an authenticated, fail-closed control plane. Security invariants apply at the network boundary, HTTP response frame, session lease layer, host companion socket, and filesystem.

---

## 1. Two-Doorway Isolation Model

AGY-Nexus exposes two physically separated MCP doorways alongside the authenticated web studio and local host companion:

| Surface | Route / Socket | Trust Boundary | Primary Authentication |
| :--- | :--- | :--- | :--- |
| **Public Bridge Doorway** | `/{PATH_SECRET}/mcp` | Unlisted subdomain + Cloudflare Tunnel | `SUBDOMAIN_HASH`, 192-bit `PATH_SECRET`, 100% **Lease-Only MCP Gate** (`nxl_` per-chat lease) |
| **LAN Index Doorway** | `/praxis/{PRAXIS_MCP_TOKEN}/mcp` *(legacy `/polyglot/{POLYGLOT_MCP_TOKEN}/mcp`)* | Private RFC1918 / loopback LAN only (`403` on proxy headers, `Origin`, or public `Host`) | 192-bit domain-separated `PRAXIS_MCP_TOKEN` (`hmac.compare_digest`), fail-closed `503` |
| **Overwatch Studio Web** | `/web`, `/web/api/*` | Authenticated browser session | First-frame cookie gate (`verify_web_session_cookie`), WebAuthn Passkey (`HttpOnly` `SameSite=Strict`), or Approved-IP-Only Recovery Password |
| **Host Companion Bridge** | `127.0.0.1:8098` (`/agentapi`) | Loopback + local Docker bridge CIDRs | `HOST_BRIDGE_ALLOWED_CIDRS`, `X-Bridge-Token` (`HMAC-SHA256`), `Origin` rejection |

---

## 2. Five-Layer Defense Architecture

### Layer 1 — Unlisted Subdomain (`SUBDOMAIN_HASH`)
- Generated with `secrets.token_hex(6)` via `scripts/init_secrets.py`.
- Eliminates predictable hostnames against automated subdomain enumeration.

### Layer 2 — 192-Bit Route Capability (`PATH_SECRET`)
- Generated with `secrets.token_hex(24)` (`48` hex characters / `192` bits of entropy).
- Requests outside `/{PATH_SECRET}/mcp` (or authenticated `/web` routes) are rejected before entering the MCP router.

### Layer 3 — Lease-Only MCP Gate, First-Frame Cookie Gate & Approved-IP Recovery
- **100% Lease-Only MCP Gate (`lease_policy.py`, `session_leases.py`, `lease_requests.py`)**:
  - Legacy global MCP Deadbolt passphrases (`PASS_HASH`, `is_unlocked`, `try_inline_unlock`) are retired from MCP tools. Every private Nexus MCP tool (`unlock_sessions`, `lock_bridge`, `list_saved_sessions`, `load_session_into_gemini`, `get_session_tree`, `ask_workspace_readonly`, `inspect_git_diff`, `inspect_visual_artifacts`, `send_handoff_and_resume`, `manage_background_run`, and Relay tools) fails closed with `LEASE_REQUIRED` until presented with an active per-chat `nxl_` `lease_token`.
  - Remote conversations request scoped access via `unlock_sessions(request_lease_session=..., caller_project=..., chat_label=..., scope=..., reason=...)`, pausing up to `25s` behind `#v9LeaseApprovalDialog` with a `4-character` verification code, `chat_label`, and explicit scope selector (`Read-Only` `read_only` vs `Read + Handoff` `read_handoff`).
  - Approved `nxl_` tokens are persisted atomically in `0600` `session_leases.json` solely as SHA-256 `token_digest` digests (`hmac.compare_digest` lookup, never plaintext), and outbound MCP payloads/errors run through `scrub_nxl_tokens` (`[REDACTED_LEASE_TOKEN]`).
  - Each `nxl_` lease binds `(project_id, session_id)` and `chat_label` with configurable **Max Lease Duration** (`1h`, `4h` default, `8h`, `12h`) and **Idle Revisit Window** (`15m`, `30m`, `1h` default, `2h`) in `Settings -> Security`, rejects cross-project, cross-session, `polyglot:search`, or unpermitted handoff calls with `LEASE_SCOPE_MISMATCH` (`read_only` cannot invoke `send_handoff_and_resume`, whereas `read_handoff` is required for handoffs), and **never auto-mints leases on handoffs**. `lock_bridge()` revokes only the caller chat's `nxl_` lease without disrupting concurrent chats, while **Lock All Leases** revokes all active leases and web sessions immediately.
- **First-Frame Cookie Gate & WebAuthn Passkeys (`passkey_store.py`, `passkey_auth.py`, `web_routes.py`)**:
  - `/web` supports FIDO2/WebAuthn Passkey registration and **Sign in with Passkey** authentication (`passkeys.json` stored at `0600`), issuing HMAC-signed `HttpOnly`, `SameSite=Strict` browser-only cookies (`Secure` on HTTPS) tracked in `web_sessions.json` with a `revoked_before` kill-switch. Browser `localStorage`/`sessionStorage` never persists passphrases.
  - On initial HTML delivery, `web_routes.py` resolves `verify_web_session_cookie`, `has_registered_passkeys`, and `is_password_login_allowed` (`_resolve_html_boot_auth`) and runs `apply_html_boot_gate` before emitting bytes. HTML responses carry `Vary: Accept-Encoding, Cookie` (via `merge_vary_headers`) and `Cache-Control: no-store, no-cache, must-revalidate` (and `no-store, no-cache, private` on API/auth responses) so shared caches never retain authenticated or IP-scoped markup.
  - The injected `window.__AGY_BOOT_AUTH` bootstrap object contains **zero secrets**—only booleans and counts (`unlocked`, `session_unlocked`, `has_passkeys`, `passkey_enabled`, `passkey_count`, `password_allowed`, `cookie_valid`).
  - Reverse-proxy headers are honored strictly against `AGY_TRUSTED_PROXIES`, paired with explicit `Sec-Fetch-Site` / `Origin` checks on state-mutating `/web/api/*` and Relay routes via `authorize_web_request` and `reject_if_cookie_csrf`.
- **Approved-IP-Only Recovery Password & Passkey-Only External DOM (`recovery_auth.py`, `web_auth_routes.py`)**:
  - Browser recovery login is gated by `AGY_RECOVERY_PASSWORD` or 64-hex SHA-256 `AGY_RECOVERY_PASSWORD_HASH` paired with non-empty `AGY_RECOVERY_ALLOWED_IPS` and `AGY_TRUSTED_PROXIES` (which limits `CF-Connecting-IP` and `X-Forwarded-For` resolution strictly to trusted proxy peers).
  - On non-approved or external IPs (or whenever `AGY_RECOVERY_ALLOWED_IPS` is empty/unset), `apply_html_boot_gate` omits password login controls from the server-rendered HTML (`_omit_password_login_html`) so external clients receive a **Passkey-only DOM**, and password attempts against `/web/api/auth/verify`, `/web/api/unlock`, or passphrase headers fail closed with `403 RECOVERY_IP_NOT_ALLOWED`.
  - From an approved client IP, recovery password verification issues a browser-only `HttpOnly`, `SameSite=Strict` session cookie (rejecting `nxl_` tokens as passwords and never granting MCP tool access).

### Layer 4 — Host Companion Bridge (`host_bridge/agy_host_bridge.py`, `:8098`)
- **Loopback Binding & CIDR Allowlist (`host_bridge/bridge_security.py`)**:
  - `HOST_BRIDGE_BIND_HOST` defaults to `127.0.0.1` (`systemd/agy-host-bridge.service`).
  - `HOST_BRIDGE_ALLOWED_CIDRS` restricts `/agentapi` socket peers to `127.0.0.0/8,::1/128,172.16.0.0/12`, rejecting LAN peers with `403 Forbidden`.
- **Constant-Time HMAC Secret & Envelope Guard**:
  - Every `POST /agentapi` call requires a 256-bit `X-Bridge-Token` (`HOST_BRIDGE_TOKEN` or domain-separated `HMAC-SHA256(PATH_SECRET, "agy-host-bridge-agentapi-v1")`) checked via `hmac.compare_digest`. If no secret (`>= 32` chars) is configured, the daemon fails closed (`503`).
  - Browser `Origin` headers (`403`), `OPTIONS` preflights (`405`), non-JSON content types, and payloads exceeding `1 MB` (`413`) are rejected.
- **`probe_quota` & `git-inspect` Sandboxing**:
  - The `probe_quota` / `probe-quota` action invokes `run_quota_probe_once()`, which queries only the local Antigravity Language Server (`probe_local_language_server`) and writes/reads sanitized quota snapshots inside `AGY_BG_DIR` (`0600`) without spawning arbitrary shell commands or accepting path arguments.
  - `git-inspect` restricts repository inspection to configured workspace roots and `AGY_DATA_DIR/worktrees`, stripping leading dashes on git refs to block option injection (`CWE-88`).

### Layer 5 — LAN-Only `agy-praxis-mcp` Doorway (`/praxis/{PRAXIS_MCP_TOKEN}/mcp`)
- **Domain-Separated Capability Token**:
  - Verified via `hmac.compare_digest` against `PRAXIS_MCP_TOKEN` (`>= 32` chars) or `HMAC-SHA256(PATH_SECRET, "agy-praxis-mcp-v1")[:48]` (with `/polyglot/{POLYGLOT_MCP_TOKEN}/mcp` backward compatibility), failing closed (`503`) if unconfigured.
- **Anti-Proxy, Anti-CSRF & Anti-DNS-Rebinding (`403 Forbidden`)**:
  - Rejects requests containing proxy/tunnel headers (`X-Forwarded-For`, `X-Real-IP`, `Forwarded`, `CF-Connecting-IP`, `X-Forwarded-Proto`, `X-Forwarded-Host`), any `Origin` header, any non-local `Host` header (only loopback, `localhost`, `.lan` / `.local`, or RFC1918 literals pass), or any non-private socket peer IP.

---

## 3. Sandboxing, Outbound Pinning & `0600` State Hygiene

| Control Domain | Implementation | Invariant |
| :--- | :--- | :--- |
| **Read-Only Research & SQLite** | `list_saved_sessions`, `ask_workspace_readonly`, `inspect_git_diff`, `polyglot_*`, `praxis_*` | SQLite opened in `?mode=ro` URI mode, closed in `try/finally`, zero source mutations |
| **Path & `.zip` Traversal Guard** | `search.py`, `workspace.py`, `bucket_api.py`, `uploads.py`, `polyglot_index.py`, `target_resolver.py` | `Path.resolve()` + `.is_relative_to(allowed_root)`; blocks `$HOME`, `/`, umbrella roots, and `../` escapes (`403`) |
| **DNS-Pinned HTTPS & Web Push** | `cloud_http.py`, `notifications_push.py` (`_PinnedPushAdapter`) | Pins resolved public IPs pre-connect; blocks non-HTTPS URLs, redirects, loopback/RFC1918/link-local SSRF, and URL credentials |
| **Ephemeral Media & Deep Links** | `src/agy_nexus/media.py` | `PATH_SECRET` HMAC-SHA256 signatures (`7`-day `604800s` TTL); strips `PATH_SECRET` and rejects `.lan` / 12-hex container hosts on public links |
| **Secrets & State File Modes** | `secrets.env`, `passkeys.json`, `web_sessions.json`, `session_leases.json` (`token_digest`), `lease_requests.json`, `polyglot_index/`, `live_quota_snapshot.json`, `quota_history_35d.json` | Stored outside Git in `~/.config/ag-bridge-mcp/secrets.env` and `AGY_BG_DIR` / `~/.local/share/ag-bridge-mcp/` with `0700` directories, atomic `0600` files, `fcntl.flock`, `nxl_` scrubbing, sensitive-filename exclusions, and inline YAML scalar redaction |

---

## 4. Reporting a Vulnerability

If you discover a security vulnerability in **AGY-Nexus MCP**:

1. **Do not** open a public issue containing exploit payloads, private LAN topologies, or credentials.
2. Submit a private **GitHub Security Advisory** under the repository's **Security $\rightarrow$ Advisories** tab with reproduction steps and affected modules under `src/agy_nexus/` or `host_bridge/`.

### Acknowledgments
- **Shiqiang Chen** (Independent Researcher) — Responsible disclosure of unauthenticated host bridge exposure and `$HOME` `git-inspect` scope (`CWE-306`), remediated in `v2.6.0`.
