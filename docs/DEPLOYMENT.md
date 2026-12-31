# `agy-nexus-mcp` Setup & Deployment Guide (`v5.6.3`)

Deploying `agy-nexus-mcp` places a controlled, two-doorway Model Context Protocol runtime in front of your Antigravity IDE workstation. Remote clients—such as Google Gemini on Web and Mobile—connect through an authenticated HTTPS tunnel, while local IDE tooling communicates over a private workstation endpoint or zero-port `--stdio` container. A lightweight host companion (`agy-host-bridge.service`) handles Language Server discovery, continuous `60s` quota polling, and chat wakeups without exposing the host filesystem to the internet.

### Two-Doorway Topology & Port Map

Each deployment component binds strictly to the network boundary required for its role (`BIND_PORT=8765` for the ASGI server, overriding FastMCP's upstream `8000` default, and `HOST_BRIDGE_BIND_PORT=8098` for the host companion):

| Doorway / Component | Bind & Port | Transport / Route | Access Control |
| :--- | :--- | :--- | :--- |
| **Remote HTTPS Doorway (`ag-bridge-mcp`)** | `0.0.0.0:8765` | `/{PATH_SECRET}/mcp` (Stateless Streamable HTTP) | `PATH_SECRET` (`48` hex chars) + **100% Lease-Only MCP** (`nxl_` `1:1:1` per-chat leases, `read_only` / `read_handoff`) |
| **Local IDE Doorway (`agy-praxis-mcp`)** | `0.0.0.0:8765` | `/praxis/{PRAXIS_MCP_TOKEN}/mcp` (+ `/polyglot/` compat) | Rejects proxy headers (`403`), browser `Origin`, and non-private IPs |
| **Studio PWA (`/web`)** | `0.0.0.0:8765` | `/web`, `/web/api/*`, `/web/media/*`, `/web/gallery/*` | WebAuthn Passkeys (`HttpOnly; SameSite=Strict` cookies, First-Frame Cookie Gate, Passkey-only external DOM), IP-gated `AGY_RECOVERY_PASSWORD` (`403 RECOVERY_IP_NOT_ALLOWED`), 7-day HMAC links |
| **OCI `--stdio` Mode** | `None` (0 ports) | `ghcr.io/frankxlt/agy-nexus-mcp:5.6.3 --stdio` | Zero `stdout` noise; private tools require a per-chat `nxl_` lease (safe catalog tools work immediately) |
| **Host Companion (`agy-host-bridge`)** | `127.0.0.1:8098` | `POST /agentapi`, `GET /health` | `X-Bridge-Token` + `HOST_BRIDGE_ALLOWED_CIDRS` (`127.0.0.0/8`, `::1/128`, Docker bridge); `/health` advertises `capabilities: ["background_api_run"]` |

---

## 1. Configure Secrets, Recovery IP Gate & Environment Variables

All credentials live outside the Git checkout in `~/.config/ag-bridge-mcp/secrets.env` with `0600` file permissions. Generate them with the setup helper:

```bash
python3 scripts/init_secrets.py --domain <your-domain>
```

Leave the optional **Studio Recovery & Setup Password** blank for a strict **Passkey-only** external UI, or pass `--recovery-password` alongside `--recovery-allowed-ips` (for example `127.0.0.1/32,192.0.2.0/24`) and `--trusted-proxies` so recovery login works strictly from allowlisted IPs (`403 RECOVERY_IP_NOT_ALLOWED` elsewhere). To rotate recovery credentials or settings later while preserving existing URLs and tokens:

```bash
python3 scripts/init_secrets.py --keep-existing-urls
```

### Runtime Environment Reference

| Variable | Default / Format | Purpose |
| :--- | :--- | :--- |
| `SUBDOMAIN_HASH` | 12 hex chars | Random subdomain prefix (`ag-{SUBDOMAIN_HASH}.<your-domain>`) |
| `AG_BRIDGE_DOMAIN` / `AG_BRIDGE_PUBLIC_URL` | `https://ag-{SUBDOMAIN_HASH}.<your-domain>` | Public origin (without `PATH_SECRET`) for 7-day signed `/web/media/` and gallery links |
| `AG_BRIDGE_OVERWATCH_URL` | *(optional; falls back to `AG_BRIDGE_PUBLIC_URL`)* | Dedicated HTTPS host for `/web` app install and `workspace_url` deep links |
| `PATH_SECRET` | 48 hex chars (`192` bits) | Capability URL path segment for `/{PATH_SECRET}/mcp` |
| `AGY_RECOVERY_PASSWORD` / `AGY_RECOVERY_PASSWORD_HASH` | Optional UTF-8 password or 64-hex SHA-256 | Emergency Studio recovery password, accepted strictly from `AGY_RECOVERY_ALLOWED_IPS` (`403 RECOVERY_IP_NOT_ALLOWED` elsewhere) |
| `AGY_RECOVERY_ALLOWED_IPS` | Comma-separated CIDRs/IPs *(default empty)* | Allowlist gating Studio recovery password UI & verify routes; empty keeps external `/web` Passkey-only |
| `HOST_BRIDGE_TOKEN` | 64 hex chars | Shared secret for `X-Bridge-Token` on `:8098` `/agentapi` calls |
| `PRAXIS_MCP_TOKEN` | `HMAC-SHA256(PATH_SECRET, "agy-praxis-mcp-v1")[:48]` | Local IDE doorway token (alongside legacy `POLYGLOT_MCP_TOKEN`) |
| `GEMINI_API_KEY` | *(optional)* | Unified key enabling **Scheduled API Digest** (`Off` / `2h`–`24h Nightly` in **User Profile → Settings → Budget and Pricing**, `$0` idle skip), **Background API Runs**, `praxis_cloud_review`, `praxis_visual_audit`, and `praxis_cloud_plan` on Google AI Studio budget |
| `TTL_SECONDS` | `7200` (`MIN_TTL_SECONDS=300`) | Studio Passkey/recovery cookie session lifetime in seconds (leases pair **`Standing Read-Only`** with `2h · 4h · 8h` timed duration and `1h · 2h · 4h` idle revisit timers; backend allows `1h–12h` / `15m–4h`) |
| `AGY_TRUSTED_PROXIES` | *(optional comma-separated CIDRs/IPs)* | Trusted reverse-proxy IPs for `CF-Connecting-IP` / `X-Forwarded-For` client IP resolution, recovery IP gating, and WebAuthn Passkey origin validation |
| `BIND_HOST` / `BIND_PORT` | `0.0.0.0` / `8765` | Listen address and port for `ag-bridge-mcp` |
| `HOST_BRIDGE_BIND_HOST` / `HOST_BRIDGE_BIND_PORT` | `127.0.0.1` / `8098` | Host companion bind address (`172.17.0.1` on Linux when `ag-bridge-mcp` uses Docker bridge networking) |
| `AGY_QUOTA_POLL_SECONDS` | `60` (clamped `15–3600`) | Interval for the background `agy-quota-poller` thread inside `agy_host_bridge.py` |

---

## 2. Start & Verify the Host Companion Service (`agy-host-bridge.service`)

`agy-nexus-mcp` reads transcripts and repositories directly, and delegates Language Server discovery, `60s` quota polling (`agy-quota-poller`), chat wakeups (`agentapi send-message` / `new-conversation`), background API runs (`background_api_run`), greenfield project bootstrap (`ensure-project` / `CreateProject` strictly after Match Code approval), and host worktree inspection to `host_bridge/agy_host_bridge.py` on `:8098`. Every `POST /agentapi` call validates `X-Bridge-Token` and peer CIDR before execution.

Install and start the user unit:

```bash
cp systemd/agy-host-bridge.service ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now agy-host-bridge.service
```

Verify service health, Language Server discovery, and authenticated `probe_quota` sync (requests missing a valid token return `401`):

```bash
curl -s http://127.0.0.1:8098/health

BRIDGE_TOK=$(grep '^HOST_BRIDGE_TOKEN=' ~/.config/ag-bridge-mcp/secrets.env | cut -d= -f2)
curl -s -X POST http://127.0.0.1:8098/agentapi \
  -H "Content-Type: application/json" \
  -H "X-Bridge-Token: ${BRIDGE_TOK}" \
  -d '{"action": "discover"}'

curl -s -X POST http://127.0.0.1:8098/agentapi \
  -H "Content-Type: application/json" \
  -H "X-Bridge-Token: ${BRIDGE_TOK}" \
  -d '{"action": "probe_quota"}'
```

Expected `/health` output:

```json
{"status": "ok", "service": "agy-host-bridge", "capabilities": ["background_api_run"]}
```

Expected `discover` output:

```json
{
  "ok": true,
  "ls_address": "localhost:<port>",
  "app_data_dir": "/home/<user>/.gemini/antigravity"
}
```

When upgrading or rotating `secrets.env`, restart `agy-host-bridge.service` alongside `ag-bridge.service` (or container recreate) so both processes share identical tokens and keep `live_quota_snapshot.json` synchronized:

```bash
systemctl --user restart agy-host-bridge.service ag-bridge.service
# Or, when running ag-bridge-mcp in Docker Compose alongside host systemd:
systemctl --user restart agy-host-bridge.service && docker compose up -d --force-recreate ag-bridge-mcp
```

---

## 3. Start the `agy-nexus-mcp` Server

### Deployment Units Overview

| Unit / Mode | File | Scope | Notes |
| :--- | :--- | :--- | :--- |
| **Docker Compose (`ag-bridge-mcp`)** | `docker-compose.yml` | Containerized `:8765` runtime | Uses `host.docker.internal:8098/agentapi` to reach the host quota poller |
| **MCP Server User Service** | `systemd/ag-bridge.service` | Native Python `:8765` runtime | Sandboxed (`PrivateTmp=true`, `ProtectHome=read-only`, explicit `ReadWritePaths`) |
| **Host Companion User Service** | `systemd/agy-host-bridge.service` | Host `:8098` daemon | Runs `host_bridge/agy_host_bridge.py` + `60s` `agy-quota-poller` thread |
| **Nightly Drift Check Timer** | `systemd/agy-model-drift-check.{service,timer}` | Nightly local schedule (`OnCalendar` in unit) | Runs `scripts/check_model_drift.py --check-only` against `sidecar_data` (rendered dynamically via `V9.fmtClock` in Studio) |
| **GHCR OCI `--stdio`** | `ghcr.io/frankxlt/agy-nexus-mcp:5.6.3` | Local IDE / CLI subprocess | Zero open ports; diagnostics go strictly to `stderr` |

### Option A: Docker Compose / Portainer (Recommended)

Deploy `docker-compose.yml` with the following volume mounts and port mapping:

- `~/.config/ag-bridge-mcp` $\rightarrow$ `/config:ro`
- `~/.gemini/antigravity` $\rightarrow$ `/home/<user>/.gemini/antigravity:rw`
- `~/agentic_workspace` $\rightarrow$ `/home/<user>/agentic_workspace:ro` (`projects/`, `devops/`, `ideation/`, plus optional legacy `~/gitlab:ro`)
- `~/.gemini/config` $\rightarrow$ `/home/<user>/.gemini/config:ro`
- Port: `8765:8765`

### Option B: Direct Systemd User Service

```bash
python3 -m venv ~/.local/share/ag-bridge-mcp/venv
~/.local/share/ag-bridge-mcp/venv/bin/pip install -r requirements.txt
cp systemd/ag-bridge.service ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now ag-bridge.service
```

*(Optional)* Enable the daily read-only model drift check timer:

```bash
cp systemd/agy-model-drift-check.service systemd/agy-model-drift-check.timer ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now agy-model-drift-check.timer
```

### Option C: Public GHCR OCI Container (`--stdio` Mode for Local IDEs)

Run directly inside VS Code, Copilot CLI, Claude Code, or MCP Inspector over zero-stdout JSON-RPC without opening an HTTP port or configuring `PATH_SECRET`:

```bash
docker run -i --rm ghcr.io/frankxlt/agy-nexus-mcp:5.6.3 --stdio
```

To use private session and workspace tools with per-chat `nxl_` leases in `--stdio` mode, mount your Antigravity state directory (sharing `session_leases.json` and `lease_requests.json`) and workspace roots (or pass `-e AG_BRIDGE_ENV_FILE=/config/secrets.env`):

```bash
docker run -i --rm \
  -v "${HOME}/.gemini/antigravity:${HOME}/.gemini/antigravity:rw" \
  -v "${HOME}/agentic_workspace:${HOME}/agentic_workspace:ro" \
  ghcr.io/frankxlt/agy-nexus-mcp:5.6.3 --stdio
```

#### First-Push GHCR Visibility Recovery (`Package validation failed`)

GitHub creates new `ghcr.io/<owner>/<repo>` container packages as Private on the first tagged push. If the `Publish GHCR OCI & MCP Registry` workflow fails at `./mcp-publisher publish`:

1. Open **GitHub Package Settings -> Change visibility -> Public** once for the container package.
2. Re-run **Actions -> Publish GHCR OCI & MCP Registry -> Run workflow** using `workflow_dispatch` with `release_tag` set to `v5.6.3`.

### Native Windows 11 Python Support (`v5.5.2`)

Native Windows 11 installations (`pip install -r requirements.txt` or `pyproject.toml`) require no WSL wrapper or third-party lock package: `tzdata>=2024.1` (`sys_platform == 'win32'`) supplies IANA timezones for `DISPLAY_TZ`, stdlib `src/agy_nexus/file_lock.py` uses `msvcrt.locking` on Windows alongside `safe_fchmod*` permission guards across atomic JSON stores and `host_bridge`, and `file://` URI decoding resolves drive-letter and UTF-8 workspace paths while blocking UNC/SMB shares and control bytes.

---

## 4. Reverse Proxy Setup (Nginx Proxy Manager & Cloudflare)

### Step 1: DNS Record

Create an `A` or `CNAME` record for `ag-{SUBDOMAIN_HASH}.<your-domain>` pointing to your reverse proxy or Cloudflare Tunnel.

### Step 2: Nginx Proxy Manager (NPM)

1. Create a **Proxy Host**:
   - **Domain Names**: `ag-{SUBDOMAIN_HASH}.<your-domain>`
   - **Scheme**: `http`
   - **Forward Hostname**: `<host>.lan`
   - **Forward Port**: `8765`
   - **Cache Assets**: `OFF`
   - **Block Common Exploits**: `ON`
   - **Websockets Support**: `ON`
2. **SSL Tab**:
   - Certificate: `*.<your-domain>`
   - **Force SSL**: `ON`
   - **HTTP/2 Support**: `ON`
3. **Advanced Tab (Allows `/mcp`, 7-Day Signed `/web/media/` & `/web/gallery/` Links & Disables Buffering)**:
   Paste these Nginx rules so streamed MCP responses flush immediately, signed `/web/media/` and `/web/gallery/` links (alongside gallery assets and Gemini `?hl=en-US` & `?theme=` query strings) pass through cleanly, and the interactive `/web` SPA and `/web/api/*` routes stay off the public MCP subdomain:
   ```nginx
   if ($request_method !~ ^(GET|HEAD|POST|DELETE|OPTIONS)$) {
       return 405;
   }
   if ($request_uri ~* "(\.\.|%2e%2e)") {
       return 404;
   }
   if ($request_uri !~ "^(/[0-9a-f]{48}/mcp([/?].*)?|/web/media/[0-9]+/[0-9a-f]{32}/[^?]+(\?.*)?|/web/gallery/[0-9]+/[0-9a-f]{32}/[A-Za-z0-9_-]+(\?.*)?|/web/(icon\.svg|gallery_page\.(css|js)|v9/v9_layers\.css|v9/vendor/quiet-ui-tokens\.css)(\?.*)?)$") {
       return 404;
   }

   proxy_buffering off;
   proxy_cache off;
   proxy_request_buffering off;
   proxy_read_timeout 3600s;
   proxy_send_timeout 3600s;
   chunked_transfer_encoding on;
   add_header X-Accel-Buffering no always;
   ```
   > **Do not add `proxy_http_version` or `proxy_set_header Connection` here.** With **Websockets Support** `ON`, Nginx Proxy Manager already writes both directives; repeating them causes Nginx to reject the config (`duplicate`) and NPM marks the host **Offline**.

### 3-Step Doorway CIDR Radar Proxy & Cloudflare Setup

1. **Exact `/32` `AGY_TRUSTED_PROXIES` (`secrets.env`, `0600`)**: List exact `/32` (or `/128`) peer IPs for `cloudflared` and Nginx Proxy Manager in `~/.config/ag-bridge-mcp/secrets.env` (`chmod 600`):
   ```bash
   AGY_TRUSTED_PROXIES=<cloudflared_peer_ip>/32,<npm_peer_ip>/32
   ```
   **Never** use a broad `/24` LAN subnet—exact `/32` entries prevent untrusted LAN peers from spoofing forwarded headers. Configured trusted proxy peers are unwrapped to resolve real caller IPs and are automatically excluded/pruned from Doorway CIDR Radar plots and tables.
2. **Reverse Proxy Header Passthrough (`cloudflared` & NPM)**: Verify `cloudflared` and NPM forward `CF-Connecting-IP`, `CF-IPCountry`, and `CF-IPASN` intact to `app.example.com` (`ag-bridge-mcp` on `:8765`). Keep NPM **Websockets Support** `ON` and never add duplicate `proxy_http_version` or `Connection` directives in the **Advanced** tab (which drops NPM hosts **Offline**).
3. **Cloudflare Visitor Location Headers & Optional Blocklist (`agy_nexus_doorway_blocklist`)**: Enable Cloudflare Managed Transform **Add visitor location headers** (`Zone -> Transform Rules -> Managed Transforms -> Edit` scope) so caller country and ASN arrive automatically. Optionally create an empty Custom IP List named `agy_nexus_doorway_blocklist` (`Account -> Account Filter Lists -> Edit` scope) and set `CF_API_TOKEN`, `CF_ACCOUNT_ID`, and `CF_BLOCK_LIST_ID` in `secrets.env` (alongside a WAF custom rule blocking `ip.src in $agy_nexus_doorway_blocklist`).

---

## 5. Connect Google Gemini, Local `agy-praxis-mcp` & the `/web` App

### Connect in Google Gemini

1. Open Google Gemini (`gemini.google.com`) $\rightarrow$ **Settings** $\rightarrow$ **Connected Apps** $\rightarrow$ **Add Custom MCP Server**.
2. Enter:
   - **Server Name**: `agy-nexus-mcp`
   - **Server URL**: `https://ag-{SUBDOMAIN_HASH}.<your-domain>/{PATH_SECRET}/mcp`
   - **Transport**: `Streamable HTTP / SSE`
3. Save and confirm that the status displays **Connected**.

### Connect `agy-praxis-mcp` in Your Local IDE (LAN-Only, Zero-Lease)

The local workstation doorway (**`agy-praxis-mcp`**, 13 tools: `polyglot_map`, `polyglot_search`, `polyglot_outline`, `praxis_handoff_inbox`, `praxis_claim_handoff`, `praxis_update_handoff`, `praxis_read_relay`, `praxis_mark_relay`, `praxis_post_relay`, `praxis_review_bundle`, `praxis_cloud_review`, `praxis_visual_audit`, `praxis_cloud_plan`) gives your IDE fast symbol outlines, `<repo-slug>-NN` handoffs, Cross-Project Notes, and API review/planning. Requests to `/praxis/*` (and `/polyglot/*`) return `403 Forbidden` immediately if they carry reverse-proxy headers (`X-Forwarded-For`, `CF-Connecting-IP`, etc.), browser `Origin` headers, or public `Host` names.

Add it to `~/.gemini/config/mcp_config.json` (and `~/.gemini/antigravity/mcp_config.json` if used):

```json
{
  "mcpServers": {
    "agy-praxis-mcp": {
      "serverUrl": "http://<host>.lan:8765/praxis/<PRAXIS_MCP_TOKEN>/mcp"
    }
  }
}
```

*(Copy the exact `serverUrl` printed by `init_secrets.py`, or run `python3 -m agy_nexus.tools_praxis --stdio` locally over stdio.)*

### Open the `/web` Dashboard & Install as an App (PWA)

- **Local Network (HTTP)**: `http://<host>.lan:8765/web` (append `?demo=1` for sample data, or `#billing`, `#handoffs`, `#relays`, `#docs`, `#git` for direct cockpit tabs)
- **Secret Path (HTTPS)**: `https://ag-{SUBDOMAIN_HASH}.<your-domain>/{PATH_SECRET}/web`
- **Dedicated Dashboard Hostname (HTTPS — Recommended for App Install & Deep Links)**:
  Create a second SSL proxy host in Nginx Proxy Manager (for example, `https://agy-mcp.<your-domain>`) forwarding to `http://<host>.lan:8765` with this **Advanced** snippet so `/` and `/web/*` work while `/mcp` and `/praxis/*` remain unreachable there:
  ```nginx
  if ($request_method !~ ^(GET|HEAD|POST|OPTIONS)$) {
      return 405;
  }
  if ($request_uri !~ "^/(web([/?].*)?)?$") {
      return 404;
  }
  proxy_buffering off;
  ```
  - **Install on Mobile or Desktop Chrome**: Visit `https://agy-mcp.<your-domain>/web` and install via Chrome **⋮ → Install page as app…** (or your browser's install prompt), then manage Passkeys, leases, and Studio preferences from the top-right **User Profile** overlay.
  - **Desktop Window (`--app` Mode)**:
    ```bash
    google-chrome --app="https://agy-mcp.<your-domain>/web" --class="AGYNexusOverwatch" --window-size=1440,960
    ```
  - **Point Deep Links at the Dedicated Host**: Set `AG_BRIDGE_OVERWATCH_URL=https://agy-mcp.<your-domain>` (see `.env.example`) so `workspace_url` and session gallery links open the Overwatch app on this host while signed `/web/media/` links remain on the MCP host. If unset, links fall back to the public MCP origin.

> [!NOTE]
> The `/web` HTML shell is served with `Cache-Control: no-store, no-cache, must-revalidate` and `Vary: Accept-Encoding, Cookie` (First-Frame Cookie Gate, issuing `HttpOnly; SameSite=Strict` cookies and rendering a Passkey-only external DOM unless the client IP matches `AGY_RECOVERY_ALLOWED_IPS`) and bypasses the `agy-nexus-v5.6.3` Service Worker cache so Passkey sessions render without an unlock-modal flash and never leak unlocked state across cookies.

### User Profile Overlay & Fast-Track `/web/approve` Gate

- **Three-Group User Profile Overlay (`v5.6.3`)**: Open the centered **User Profile** dialog from the top-right avatar button (`#v9ProfileBtn`):
  - **`Account and Access`**: `Profile and Passkeys` (workstation identity, GitHub sign-in, WebAuthn Passkeys), `Active Leases` (inspect, approve, and revoke active per-chat leases), and the footer **`Lock Studio`** action.
  - **`Settings`**: `Appearance` (theme, paper tone, palette, density, corners, locale), `Security and Timeouts` (default lease durations, idle timers, and approval windows), `Budget and Pricing` (5-hour/7-day Gemini API caps, billing overrides, and Price Book & Model Diff), and `Notifications` (alert channels, triggers, and auto-dismiss rules).
  - **`System and Community`**: `Updates and Health` (release checks, Workstation Code Health & 3-2-1 backup drawer, container upgrade command, and changelog), `Newsfeed`, and `Support and Glossary`.
- **Fast-Track `/web/approve` (`401` Re-Prompt & `Review Active` Fallback)**:
  - Push notification actions and `/web/approve?lease_request=<id>` links open a `< 15 KB` zero-chart approval view.
  - If loading `/web/api/leases/requests` or submitting `/respond` returns **`401`** (expired session cookie or stale boot state), `/web/approve` clears pending request state, shows the `Session expired.` gate, refreshes `/web/api/auth/status`, and re-prompts **Sign in with Passkey** (or recovery password strictly on `AGY_RECOVERY_ALLOWED_IPS`) before reloading the pending request.
  - If a notification link points to a superseded `lease_request` while a newer request is waiting, `/web/approve` displays `Request no longer active` with the active match code and enables **`Review Active`** to switch directly to the current pending request.

### Recommended Safe Default: Staged IDE Kickoff

Keep headless resume disabled (`resume_headless=False`, the default) and let `send_handoff_and_resume` **stage** each `<repo-slug>-NN` ticket. Open the project in Antigravity IDE and run `Run handoff <repo-slug>-NN` (which invokes `praxis_claim_handoff`) so a visible chat claims the work rather than waking an unattended headless session. Reserve headless resume for brief, low-risk follow-ups.

### 7-Day Signed `/web/media/` & `/web/gallery/` Links & Screenshot Sharing

- **7-Day Signed Media & Session Gallery Links**: `/web/media/{exp}/{sig}/{scope}/{filename}` (generating `%3A`-encoded `brain%3A` / `repo%3A` scopes while accepting unencoded colons), `/web/gallery/{exp}/{sig}/{conv_id}` (read-only **Signed Session Gallery Page** scoped to one session without Studio login), and `workspace_url` deep links resolve against your verified public `https://` origin, keep `PATH_SECRET` out of URLs, ignore trailing query parameters like `?hl=en-US` and `?theme=`, and reject private `.lan` or container hostnames. Both `ag-{SUBDOMAIN_HASH}.<your-domain>` and `agy-mcp.<your-domain>` serve **Signed Session Gallery Links** seamlessly.
- **Multi-Select Gallery**: In `/web#docs` (**`Docs & Captures`**), select captures with checkboxes, `Shift+Click`, or drag-select to share via **Web Share API v2**, copy a **`<canvas>` Contact Sheet**, or download a **`.zip` archive** (`POST /web/api/sessions/{conv_id}/download-zip`).
- **Relays, Session Pins & Uploads**: **`Relays`** (`/web#relays`) manages Cross-Project Notes via `/web/api/workspace-notes`, while **`Docs & Captures`** (`/web#docs`) manages per-session artifact pins via `/web/api/sessions/{id}/pins` and authenticated workspace file uploads via `POST /web/api/workspaces/upload`.
- **In-Chat Visual Inspection**: `inspect_visual_artifacts(session_identifier="...", artifact_filter="...", max_images=2)` sends compact WebP previews (`max_edge=840px`) within the `< 20 KB` wire limit alongside 7-day HTTPS media links, `gallery_url`, and `verified_urls`.

---

## 5b. Hands-Off Antigravity IDE Setup

Configure Antigravity IDE once so staged Waves run unattended. Under **Settings → General**, set:

| Setting | Value | Reason |
| :--- | :--- | :--- |
| **Queued Messages** | `Queue` | Follow-ups wait for the current step instead of interrupting a running tool. |
| **Permission Preset** | `Turbo` | Whitelisted build, test, and git commands run hands-off. Clear per-project overrides (for example `Auto (Preview)`) under **Settings → Projects** — and any project-override note under **Settings → General** — because they override global Turbo and trigger prompts. |
| **Plan Review Policy** | `Always Proceed` | Pre-scoped Waves never wait for manual plan sign-off. Type the slash command `plan` in the composer when you want an interactive plan in an ad-hoc chat. |
| **Browser Javascript Execution Policy** | `Request Review` | Custom browser-script automation stays gated while code, test, and terminal Waves run uninterrupted. |

`praxis_cloud_review` (**API Code Review**) is annotated read-only (`readOnlyHint=true`), so the IDE never blocks it with an MCP permission prompt. In the composer, open a fresh IDE chat (`Open a New IDE Chat` in the 4-line **Data-Only Launch Card**), set **`<Model> · Plan/Fast · <role>`**, keep Worktree **`OFF`** / **`Local`** (or **`New Worktree`** with the branch dropdown switched from `main` to `develop`), then paste `Run handoff <id>`.

---

## 6. Viewing Request Logs & Troubleshooting

Every request emits one structured log line with zero secrets, recovery passwords, or `nxl_` lease tokens:

```bash
# Docker / Portainer:
docker logs -f --tail 50 ag-bridge-mcp

# Systemd user services:
journalctl --user -u ag-bridge.service -u agy-host-bridge.service -f
```

Example output:

```text
[*] Starting agy-nexus-mcp v5.6.3 on 0.0.0.0:8765 (stateless_http=True, json_response=True; v5.6.3 Lease-Only MCP: nxl_ per-chat leases + Studio Passkeys / IP-gated AGY_RECOVERY_PASSWORD)
[agy-nexus] http=POST rpc=tools/list tool=- status=200 bytes=9420 ms=1
[agy-nexus] http=POST rpc=tools/call tool=unlock_sessions status=200 bytes=11420 ms=34
[agy-nexus] http=POST rpc=tools/call tool=load_session_into_gemini status=200 bytes=19374 ms=48
[agy-nexus] http=POST rpc=tools/call tool=get_session_tree status=200 bytes=14210 ms=19
[agy-nexus] http=GET rpc=web_stats tool=last_90d status=200 bytes=18412 ms=6
```

`rpc=` and `tool=` name the operation, `bytes=` confirms responses remain under `20 KB` for mobile and web adapters, and `ms=` reports execution latency.

---

## 7. Automated Tests, Price Book Sync & Three-Route Public Project Site (`v5.6.3`)

Run the test suite, built-in self-tests, and sync checks anytime:

```bash
uv run --with pytest --with pytest-asyncio pytest
python3 ag_bridge.py --self-test
python3 -m agy_nexus.tools_praxis --self-test
python3 scripts/sync_agents.py --check
python3 scripts/catalog_sync.py --render-docs --check
python3 scripts/bounded_check.py -- uv run --with pytest --with pytest-asyncio pytest -q
```

### Shared Price Book Sync (`catalog_override.json` & `bot/catalog-sync`)

- **Opt-In Updates (`/web` & `${AGY_DATA_DIR}/catalog_override.json`)**: Live `/web` checks `raw.githubusercontent.com/FrankXLT/agy-nexus-mcp/main/src/agy_nexus/data/` at most once every 24h (continuing smoothly if offline). Saving an update writes to `${AGY_DATA_DIR}/catalog_override.json` (`chmod 600`) without touching your checkout.
- **Weekly Automated PRs (`.github/workflows/catalog-sync.yml`)**: Updates changed `public_api` / `cost_ledger.json` rates (`antigravity_ide` stays locked), refreshes `docs/PRICING_HISTORY.md`, runs `pytest`, and updates one `bot/catalog-sync` PR targeting `develop` (via `git checkout -B "$BOT_BRANCH" HEAD`). Enable **Allow GitHub Actions to create and approve pull requests** and protect `main` with PR approval + the **`verify`** status check.

### Build the Three-Route Public Project Site (`build/gh-pages/`)

Build the privacy-checked static site for GitHub Pages (`./` landing overview, `./demo/` interactive sample dashboard & workspace, and `./docs/` documentation hub):

```bash
python3 scripts/build_github_showcase.py            # Generates ./, ./demo/, and ./docs/ under build/gh-pages/
python3 scripts/build_github_showcase.py --refresh  # Refresh bundled sample data and PNGs first
python3 scripts/publish_to_github.py --dry-run
python3 scripts/publish_to_github.py                # Pushes main + gh-pages + configures GitHub Pages + Release
```

Every build strips PNG metadata, hashes private identifiers via SHA-256, and verifies zero leaks with `scan_showcase_privacy()`.
