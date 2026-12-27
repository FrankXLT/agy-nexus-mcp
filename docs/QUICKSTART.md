# Quickstart & IDE Setup

Get **AGY-Nexus MCP** (`v5.6.1`) running locally in five minutes over zero-port `--stdio`, then expand into the full **Overwatch Studio (`/web`)** and **`:8098` Host Companion** setup for remote **Google Gemini** steering and hands-off **Antigravity IDE** waves.

---

## Five-Minute Terminal Quickstart

Run the public container image over zero-stdout JSON-RPC (`--stdio`) for local MCP clients such as VS Code, Claude Code, Copilot CLI, or MCP Inspector—no open HTTP ports or domain setup required:

```bash
docker run -i --rm ghcr.io/frankxlt/agy-nexus-mcp:5.6.1 --stdio
```

Diagnostics write strictly to `stderr`, keeping `stdout` clean for MCP messages, and safe catalog tools work immediately.

To let private session and workspace tools inspect your local state and repositories (behind per-chat `nxl_` leases), mount your Antigravity state directory and workspace root:

```bash
docker run -i --rm \
  -v "${HOME}/.gemini/antigravity:${HOME}/.gemini/antigravity:rw" \
  -v "${HOME}/agentic_workspace:${HOME}/agentic_workspace:ro" \
  ghcr.io/frankxlt/agy-nexus-mcp:5.6.1 --stdio
```

Add the container directly to a local MCP client configuration (`mcpServers`):

```json
{
  "mcpServers": {
    "agy-nexus-mcp": {
      "command": "docker",
      "args": ["run", "-i", "--rm", "ghcr.io/frankxlt/agy-nexus-mcp:5.6.1", "--stdio"]
    }
  }
}
```

If you cloned the repository locally instead of using Docker, verify both MCP doorways before connecting any client:

```bash
python3 ag_bridge.py --self-test
python3 -m agy_nexus.tools_praxis --self-test
```

> **Native Windows 11 Python Support (`v5.5.2`):** Installing from `requirements.txt` or `pyproject.toml` on Windows 11 automatically includes `tzdata>=2024.1` for IANA `DISPLAY_TZ` resolution, uses stdlib `msvcrt.locking` (`src/agy_nexus/file_lock.py`) for atomic JSON stores and `host_bridge`, and decodes percent-encoded `file://` drive-letter/UTF-8 workspace URIs while blocking UNC/SMB shares and control bytes.

---

## Full Studio & Host Companion

While `--stdio` handles local single-client inspection, deploying the full workstation stack adds two pieces that unlock remote control and live quota awareness:

| Component | Port / Route | What It Unlocks |
| :--- | :--- | :--- |
| **Overwatch Studio & Two Doorways (`ag-bridge-mcp`)** | `8765` (`/{PATH_SECRET}/mcp`, `/praxis/{PRAXIS_MCP_TOKEN}/mcp`, `/web`) | Remote HTTPS MCP access for **Google Gemini** Web and Mobile, LAN-only **Praxis IDE Tools** (`polyglot_*`, `praxis_*`), WebAuthn Passkey-protected 6-Tab Unified Scope Cockpit (**Analytics**, **Billing Metrics**, **Handoffs**, **Relays**, **Docs & Captures**, and **Git** with session pins via `/web/api/sessions/{id}/pins` and uploads via `/web/api/workspaces/upload`), **Cross-Project Notes** (`/web/api/workspace-notes`), 7-day signed screenshot galleries, and Web Push alerts. Open `/web?demo=1` anytime to preview Studio on a **depersonalized real-data demo snapshot** (scrubbed of private paths, usernames, and host details), and see **[Guide to Overwatch Plot Types](STUDIO_TOUR.md#guide-to-overwatch-plot-types)** to read every chart. |
| **Host Companion (`agy-host-bridge`)** | `127.0.0.1:8098` (`/agentapi`, `/health`) | Authenticated loopback daemon (`X-Bridge-Token`) that discovers the Antigravity Language Server, polls live `5h` and `7d` quota every `60s`, inspects git/worktree state, advertises `capabilities: ["background_api_run"]` on `/health`, and sends explicit IDE wakeups without exposing an OS shell. |

Generate runtime credentials outside the repository into `~/.config/ag-bridge-mcp/secrets.env` (`0600` permissions) before starting the stack:

```bash
python3 scripts/init_secrets.py --domain mcp.example.com
```

Leave the optional Studio recovery password blank to keep external `/web` login strictly Passkey-only, or configure `--recovery-allowed-ips` alongside `--trusted-proxies` when behind a reverse proxy.

To connect **Antigravity IDE** to the local **Praxis IDE Tools** doorway (`13` workspace tools for symbol outlines, handoffs, Cross-Project Notes, and API code review), add the URL printed by `init_secrets.py` to `~/.gemini/config/mcp_config.json`:

```json
{
  "mcpServers": {
    "agy-praxis-mcp": {
      "serverUrl": "http://localhost:8765/praxis/<PRAXIS_MCP_TOKEN>/mcp"
    }
  }
}
```

Verify the `:8098` Host Companion health locally after starting `agy-host-bridge.service` (confirming `capabilities: ["background_api_run"]`):

```bash
curl -s http://127.0.0.1:8098/health
```

For full systemd unit files (`agy-host-bridge.service`, `ag-bridge.service`), Docker Compose volume mounts, Nginx Proxy Manager rules, and Cloudflare Tunnel setup, follow the user guide in **[Deployment Guide](DEPLOYMENT.md)**.

---

## Linking Google Gemini & First Lease

Once your HTTPS endpoint (`https://mcp.example.com/{PATH_SECRET}/mcp`) and Studio (`/web`) are online, connect **Google Gemini** and approve your first per-chat `nxl_` lease:

1. **Add the custom MCP connector in Google Gemini**
   - Sign in to Google Gemini (`gemini.google.com`) with your Google account and open **Settings → Connected Apps → Add Custom MCP Server**.
   - Set **Server Name** to `agy-nexus-mcp`.
   - Set **Server URL** to `https://mcp.example.com/{PATH_SECRET}/mcp` (using your generated domain and `PATH_SECRET` from `~/.config/ag-bridge-mcp/secrets.env`).
   - Select **Streamable HTTP / SSE**, save, and confirm the status displays **Connected**.
2. **Sign in to Overwatch Studio & configure the User Profile overlay (`v5.6.1`)**
   - Open `https://mcp.example.com/web` (or your dedicated Studio hostname) and register or tap your **WebAuthn Passkey** (`HttpOnly; SameSite=Strict` cookies; external access stays Passkey-only unless `AGY_RECOVERY_ALLOWED_IPS` is explicitly configured).
   - Open the topbar **User Profile** overlay to manage everything in three grouped sections (plus the **`Lock Studio`** footer button):
     - **`Account and Access`** — Register or manage Passkeys, adjust the pending approval window (`15m | 30m | 1h`), inspect **Active Leases**, and revoke all active tokens with **Lock All Leases**.
     - **`Settings`** — Configure **Appearance** (palettes, Light/Dark/Auto modes, density, corners, clock/date/USD formatting), **Notifications** (Bell/SSE alerts, event triggers, Web Push, webhooks), **Budget & Pricing** (Gemini API `5h`/`7d` USD limits and plan/credits overrides), and **Security and Timeouts** (default lease durations and idle revisit timers).
     - **`System and Community`** — Toggle release checks under **Updates and Health**, browse **Newsfeed** and community links, and inspect **Support and Glossary** / **About** version info.
3. **Request a per-chat lease from Gemini**
   - In a Gemini conversation, ask to check your project or call `unlock_sessions(caller_project="<repo>", chat_label="<short label>", scope="read_only")` (use `scope="read_handoff"` when dispatching staged waves).
   - For a brand-new repository that does not exist on disk yet, pass `new_project:<slug>` (or `create_new_project=True`) to trigger a **Greenfield Cold-Start Lease** request.
   - AGY-Nexus holds the request for up to `25s` behind an approval prompt inside Studio displaying a **4-character match code**, `chat_label`, and requested scope.
4. **Confirm the 4-character match code in Studio (and handle `/web/approve` recovery)**
   - Verify the 4-character code, choose **Standing Read-Only** (`Active until revoked`) or a timed write/handoff lease using the **`2h · 4h · 8h`** duration pills and **`1h · 2h · 4h`** idle revisit timer pills (optionally checking **Also keep Standing Read-Only active after timer expires** on timed requests), and click **Approve** (or **Deny**).
   - If you open a `/web/approve` notification link after your Studio session expires (`401`), Studio triggers an in-place **Passkey session-expiry re-prompt** so you can re-authenticate and complete the approval without losing context. If that notification link was already superseded by a newer request, click the **`Review Active`** fallback to jump straight to current pending approvals.
   - On greenfield requests, Studio approval triggers the `:8098` host bridge `ensure-project` bootstrap and mounts a **Zero-Session Project Mount** (`nxl_` token) that automatically binds to your first IDE session once created.
   - Each approved `nxl_` token stays bound to that single chat and home project, and outbound tool outputs scrub `nxl_` tokens automatically. Handoffs never auto-mint leases. Run `lock_bridge` to revoke the active chat's lease, or open **User Profile → Account and Access** and click **Lock All Leases** (or **Lock Studio**) to revoke access immediately.

---

## Hands-Off Antigravity IDE Settings

Configure these four options once under **Settings → General** in **Antigravity IDE** so pre-scoped waves run from start to finish without interactive pauses:

| Setting | Value | Behavior |
| :--- | :--- | :--- |
| **Queued Messages** | `Queue` | Holds follow-up messages until the active step completes instead of interrupting a running tool. |
| **Permission Preset** | `Turbo` | Executes build, test, and git commands automatically. Check **Settings → Projects** (and any project-override note under **Settings → General**) and clear overrides such as `Auto (Preview)` that restore manual prompts. |
| **Plan Review Policy** | `Always Proceed` | Prevents pre-scoped Waves from halting on manual plan sign-off. In ad-hoc chats, type the slash command `plan` when interactive planning is needed. |
| **Browser Javascript Execution Policy** | `Request Review` | Keeps custom browser-script automation gated while local code, test, and terminal Waves proceed unattended. |

When starting a wave in the **New Conversation** composer:

1. Click **`+ New Conversation`** and confirm the target Project.
2. Select **`<Model> Medium` · `Turbo` · `Main Agent`** so a pre-scoped wave stays in one clean context window without unnecessary subagent fan-out.
3. Choose **Environment** (`Ctrl+.`): `Local` or `New Worktree` (switched to `develop`).
4. Paste `Run handoff <id>` to claim (`praxis_claim_handoff`) and execute the staged wave.

---

## Parallel Work & Worktrees

Keeping every conversation bound `1:1:1` (one repository, one branch or worktree, one leased chat) prevents concurrent sessions from overwriting each other's changes:

| Mode | When to Use | Branch & Cleanup Rule |
| :--- | :--- | :--- |
| **`Local` (Default)** | No other Antigravity chat is editing the same repository. | Work happens in the main checkout on `develop`; dependencies stay cached and commits advance `develop` directly. |
| **`New Worktree` (Parallel Edits Only)** | A second active chat is modifying the same repository concurrently. | **`New Worktree` defaults its branch dropdown to `main`; immediately switch it from `main` to `develop`** before submitting so the worktree does not fork off `main`. |
| **Existing Worktree** | Finishing or rebasing work already sitting on an unmerged side branch. | `praxis_claim_handoff` emits `STALE_WORKTREE_WARNING` whenever a linked worktree falls behind `develop`. |

Every staged handoff's **4-step Launch Card** checks live chat activity and local git state so step `3️⃣` (**Worktree & Branch**) tells you whether `Local` or `New Worktree` is appropriate before you submit `Run handoff <id>`. Once a parallel worktree merges back into `develop`, remove and prune it cleanly:

```bash
git worktree remove <worktree-path>
git worktree prune
```

---

## Next Chapters

- **[01 · Overview](OVERVIEW.md)** — Architecture snapshot, two-doorway topology, and where AGY-Nexus fits in your Antigravity workflow.
- **[02 · Use Cases & Core Concepts](CONCEPTS.md)** — Real-world remote check-in, 5h/7d quota headroom, API review, and `1:1:1` lane patterns plus Common Terms.
- **[04 · Everyday Workflows](EVERYDAY_WORKFLOWS.md)** — End-to-end developer journeys for staged handoffs, Launch Cards, and Cross-Project Notes follow-ups.
- **[05 · Reading Overwatch Studio](STUDIO_TOUR.md)** — Walkthrough of the 6-Tab Unified Scope Cockpit (**Analytics**, **Billing Metrics**, **Handoffs**, **Relays**, **Docs & Captures**, and **Git**) plus **[Guide to Overwatch Plot Types](STUDIO_TOUR.md#guide-to-overwatch-plot-types)**.
- **[06 · System Architecture & Security](ARCHITECTURE.md)** — Two-doorway security boundaries, Lease-Only MCP Gate, Praxis index caching, and host-bridge isolation.
- **[07 · Deployment & Reverse Proxy](DEPLOYMENT.md)** — User setup for `init_secrets.py`, systemd services, Docker Compose, Nginx Proxy Manager, and Cloudflare.
- **[08 · Tools, Roles & Price Book](REFERENCE.md)** — Complete `28`-tool inventory, environment variables, ports, and model routing tables.
