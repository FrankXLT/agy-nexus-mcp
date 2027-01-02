# Antigravity Nexus (`v5.6.7`)

<!-- mcp-name: io.github.FrankXLT/agy-nexus-mcp -->

**AGY-Nexus MCP & Overwatch Studio** — a calm, lease-gated remote observation and handoff bridge between **Google Gemini**, **Overwatch Studio**, and your local **Antigravity IDE**.

[![CI Verification](https://github.com/FrankXLT/agy-nexus-mcp/actions/workflows/ci.yml/badge.svg)](https://github.com/FrankXLT/agy-nexus-mcp/actions/workflows/ci.yml) [![GHCR & MCP Registry](https://img.shields.io/badge/GHCR%20%26%20MCP%20Registry-v5.6.7-blue?logo=docker)](https://github.com/FrankXLT/agy-nexus-mcp/pkgs/container/agy-nexus-mcp) [![License: AGPL-3.0](https://img.shields.io/badge/License-AGPL--3.0-blue.svg)](LICENSE)
[![Sponsor: Token Tip Jar](https://img.shields.io/badge/Sponsor-Token%20Tip%20Jar-ea4aaa?logo=githubsponsors)](https://github.com/sponsors/FrankXLT) [![Live Hub: Overview · Demo · Docs](https://img.shields.io/badge/Live%20Hub-Overview%20%C2%B7%20Demo%20%C2%B7%20Docs-2563EB.svg)](https://projects.oaworkbench.org/agy-nexus-mcp/)

---

## Why Antigravity Nexus

Stepping away from a coding workstation during multi-minute agent runs usually forces an uncomfortable choice: leave the IDE running blind and hope a loop does not stall or silently drain your weekly quota, or leave interactive SSH and shell tunnels exposed to the public internet. Neither fits how real engineering works when builds take minutes, diffs need a second pair of eyes, and life pulls you away from the desk.

At the same time, letting a single conversation write code, run tests, and review itself inside an overgrown context window compounds small misunderstandings into context drift and wasted rework.

**Antigravity Nexus** keeps workstation execution sealed inside your private network while giving **Google Gemini** (web, mobile, or tasks) and **Overwatch Studio** a locked observation gallery above your workspace. Inspect symbol slices, **Delta Slices**, and git diffs, monitor live quota headroom, review screenshot captures with **Image Pins**, and dispatch bounded **Waves** or **Background API Run** jobs from anywhere—without exposing a shell.

---

## Four Core Design Principles

1. **Two Doorways** — Remote Gemini clients enter through the scoped **Nexus Server** (`/<secret>/mcp`), strictly isolated from the private LAN/loopback **Praxis IDE** doorway (`/praxis/<token>/mcp`), which rejects reverse-proxy headers, browser `Origin` headers, public hosts, and non-private IPs with `403`.
2. **Per-Chat Leases (`nxl_`)** — Zero-password MCP access. Every remote chat obtains coexisting **`Standing Read-Only`** (`Active until revoked`) plus timed `read_write` / `read_handoff` `nxl_` `lease_token` credentials (`2h · 4h · 8h` timed write/handoff leases and `1h · 2h · 4h` idle revisit timers, with clean `read_only` fallback on timed expiry and fail-closed `LEASE_REVOKED` on revocation) via a 4-character approval code in **Overwatch Studio**, paired with WebAuthn Passkeys and approved-IP-only recovery for the `/web` app.
3. **Dual-Pool Headroom (`5h` + `7d`) & Sub-100ms Telemetry** — A 60-second Host Quota Poller and 400-day runway ledger track `5-Hour` and `7-Day` capacity across **Gemini IDE Pool**, **Partner IDE Pool**, and synced **Gemini API Budget**, while a two-layer in-memory RAM fleet index and stale-while-revalidate (`SWR`) cache deliver sub-100ms span/project slicing with a `< 2ms` live quota overlay—offloading single-shot reviews, **Background API Run** jobs, and visual audits so interactive slots stay open.
4. **Single-Lane Hygiene (`1:1:1`)** — Each lease binds one client chat, one target repository, and one active conversation in a dedicated `1:1:1` lane, pairing bounded `<repo-slug>-NN` **Waves** (`allow_chained_publish=False` stage-and-preview default), **Clean-Seam Rollover** hints, and **`Use in IDE`** Launch Cards.

---

## Overwatch Studio Previews

Explore the interactive **Overwatch Studio** demo on the Open Agentic Workbench live hub at [**projects.oaworkbench.org/agy-nexus-mcp/**](https://projects.oaworkbench.org/agy-nexus-mcp/)—running on a **depersonalized real-data demo** snapshot mapped to realistic general software project names (also available locally at `/web?demo=1`). Open [`./demo/`](https://projects.oaworkbench.org/agy-nexus-mcp/demo/) for sample **Unified Scope Cockpit** telemetry across the Analytics-first symmetric 6-tab bar (**`Analytics · Billing Metrics · Handoffs · Relays · Docs & Captures · Git`**): **Live Pool Headroom** / **Session & Context Health**, `5h` & `7d` Quota Pacers, unified **`Workload Over Time`** (`Models | Subagents | Projects`, `Combined` vs. `L-M-H` complexity split), **Manual vs. Automated Rhythm** (`Automated %` cadence & 4-row Daypart bars with `Next 5h Reset` pin), and Engineering Health (**`Efficiency Map`** as a pure **Cache Hit Rate (`0%–100%`) vs. Log-Scaled Tokens per Run** plot with **equal-burn contour guides** and `Span → 7d → 5h` solo trend circles, standalone **`Step Scale & Pace Deviation`** swimlane scatter with table-synced `H → M → L` family-grouped swimlanes, a **`Trajectories`** toggle rendering labeled **`Y/Q/M/W/D/S`**, **`7d`**, and **`5h`** circular trajectory pucks alongside a **`span center`** / **`L-M-H`** legend matching Efficiency Map, self-calibrating SVG-hatched **Optimization Zones** [`Zones` ON / `Envelope` OFF by default], quiet bottom rail for untimed runs in mixed lanes, and expandable `Other Projects (N)` / `Other Roles (N)` grouping, **`MCP Wire Footprint`**, **Provider & Stream Errors**, and **Code Health**) on **Analytics**; [`./demo/#billing`](https://projects.oaworkbench.org/agy-nexus-mcp/demo/#billing) for Home **Billing Metrics** featuring portfolio break-even + clickable **Client & Project Cost Breakdown** + unified **`Daily Cost`** (`Models | Projects` switcher, Top-10 active project colors + grayscale `Other Projects`), and [`./demo/?project=agy-nexus-mcp#billing`](https://projects.oaworkbench.org/agy-nexus-mcp/demo/?project=agy-nexus-mcp#billing) for scoped per-project **Project API Retail Value**, **True Allocated Project Cost**, **Prompt Cache Savings**, **Project Unit Economics**, **Session & Wave Cost Ledger** with **Copy Client Summary**, and **Project Model Rate Card Breakdown**; plus [`./demo/?project=agy-nexus-mcp#docs`](https://projects.oaworkbench.org/agy-nexus-mcp/demo/?project=agy-nexus-mcp#docs) for the single **Docs & Captures** sub-bar (`Tasks · Plan · Handoff · Workflows · Captures` + `Split with Captures`), **Background API Run**, optional-text **Image Pins**, batch uploads, **`Use in IDE`**, circular **`i`** plot info popovers, the centered **three-group User Profile overlay** (`Account and Access`, `Settings`, `System and Community`), and the Passkey session-expiry re-prompt flow (`/web/approve` `401` re-prompt + **Review Active** fallback).

![Overwatch Studio Analytics View — Live Pool Headroom, 5h & 7d Quota Pacers, Efficiency & Rework, Caliper Share Bars & Activity Heatmap](docs/assets/dashboard-desktop.png)

![Overwatch Studio Home Billing Metrics — API Retail Equivalent, Your Actual Spend, Net Savings vs API, Metered API Burn, Subscription Break-Even & Client & Project Cost Breakdown](docs/assets/billing-desktop.png)

![Overwatch Studio Scoped Per-Project Client Billing — Project API Retail Value, True Allocated Project Cost, Prompt Cache Savings, Session & Wave Cost Ledger with Copy Client Summary](docs/assets/billing-client-desktop.png)

![Overwatch Studio Docs & Captures — Single Doc Sub-Bar, Split with Captures, Optional-Text Image Pins, Batch Uploads & Use in IDE](docs/assets/workspace-desktop.png)

<details>
<summary><strong>Mobile Overwatch Studio Views (<code>390px</code> Analytics, Billing Metrics &amp; Docs &amp; Captures)</strong></summary>

![Overwatch Studio Mobile Analytics View](docs/assets/dashboard-mobile.png)
![Overwatch Studio Mobile Billing Metrics View](docs/assets/billing-mobile.png)
![Overwatch Studio Mobile Docs & Captures View](docs/assets/workspace-mobile.png)

</details>

### Guide to Overwatch Plot Types

Every chart header includes a circular **`i`** info popover; for the full reading & action guide, see [`docs/STUDIO_TOUR.md#guide-to-overwatch-plot-types`](docs/STUDIO_TOUR.md#guide-to-overwatch-plot-types) or the live public showcase [`./#plot-guide`](https://projects.oaworkbench.org/agy-nexus-mcp/#plot-guide):

- **Live Quota Pacers (`5h` & `7d`):** Compare solid **Actual** remaining capacity against dotted **Active Average** and dashed **Expected** reset curves (red exhaustion markers trigger below `20%`).
- **Workload Over Time, Daily Cost & Manual vs. Automated Rhythm:** Unified stacked timelines across `Steps` / `Tokens` (`Models | Subagents | Projects`, `Combined` vs. `L-M-H` complexity stepping), `USD` spend (`Models | Projects`, Top-10 active project colors + grayscale `Other Projects`), and 24h **Manual vs. Automated Rhythm** (`Automated %` cadence, `Next 5h Reset` pin + pre-reset shading, and 4-row Daypart bars with `Now` / `5h Reset` badges).
- **Efficiency Map (`0%–100%` Locked Vertical Axis):** Pure **Cache Hit Rate (`0%–100%`) vs. Log-Scaled Tokens per Run** scatter plot with **`True Scatter: Age`** / **`Spread Bars`**, **`Span → 7d → 5h`** solo trend circles, and faint **equal-burn contour guides** (**Uncached Equivalent**: cached at `10%`, uncached at `100%`), separating **True Lean Wins** (down-and-left into a lower burn contour) from higher-hit-rate prefix bloat.
- **Step Scale & Pace Deviation:** Standalone swimlane scatter card featuring table-synced swimlanes (with contiguous family-grouped `H → M → L` ordering), a `Trajectories` toggle rendering labeled `Y/Q/M/W/D/S`, `7d`, and `5h` circular trajectory pucks alongside a `span center` / `L-M-H` legend matching Efficiency Map, self-calibrating SVG-hatched **Optimization Zones** (`Zones` ON by default, `Envelope` OFF by default: coral cross-hatch for cap overrun/stall knee, amber 45° slash for project-and-role stratified tier overlap, cyan-slate horizontal hatch for parent dispatcher child-wait drag), a quiet bottom rail for untimed runs in mixed lanes, and expandable `Other Projects (N)` / `Other Roles (N)` grouping.
- **Caliper Share Bars and Dual Momentum Carets:** Filled downward **`▾ 5h`** above and hollow upward **`△ 7d`** below each row, plus a **`94%`** target guide tick on `75–100%` First-Pass Clean bars.
- **Activity Heatmap & MCP Wire Footprint:** Calendar-year (`Jan 1 – Dec 31`) or trailing `52w` day-by-day activity intensity grid paired with per-call KB scatter against the `20 KB` wire ceiling (`Handshakes excluded`).

---

## One-Command Quickstart

Run the public OCI container over zero-stdout `--stdio` for VS Code, Claude Code, Copilot CLI, or MCP Inspector:

```bash
docker run -i --rm ghcr.io/frankxlt/agy-nexus-mcp:5.6.7 --stdio
```

Register the server in any `--stdio` MCP client configuration:

```json
{
  "mcpServers": {
    "agy-nexus-mcp": {
      "command": "docker",
      "args": ["run", "-i", "--rm", "ghcr.io/frankxlt/agy-nexus-mcp:5.6.7", "--stdio"]
    }
  }
}
```

When developing from source, verify both doorways and the test suite locally:

```bash
python3 ag_bridge.py --self-test
python3 -m agy_nexus.tools_praxis --self-test
uv run --with pytest --with pytest-asyncio pytest
```

For the full **Overwatch Studio** web app (`/web`), `:8098` **Host Companion** (`agy-host-bridge`), Docker Compose, WebAuthn Passkeys, and `https://mcp.example.com` reverse-proxy setup, follow [`docs/QUICKSTART.md`](docs/QUICKSTART.md) and [`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md).

---

## Four-Layer Documentation Map

Start with Layer 1 to get running in minutes, or jump directly to workflows, architecture, or the full reference manual:

| Layer | Chapter | Focus |
| :--- | :--- | :--- |
| **Layer 1 · Why & First Run** | [01 · Overview](docs/OVERVIEW.md) | Why remote observation matters, how the gallery works, and the four design principles. |
| **Layer 1 · Why & First Run** | [02 · Use Cases & Core Concepts](docs/CONCEPTS.md) | Why two doorways exist, per-chat `nxl_` leases, Waves, and `1:1:1` lanes. |
| **Layer 1 · Why & First Run** | [03 · Quickstart & IDE Setup](docs/QUICKSTART.md) | `--stdio` container setup, Antigravity IDE settings, and first lease pairing. |
| **Layer 2 · Workflows** | [04 · Everyday Workflows](docs/EVERYDAY_WORKFLOWS.md) | Multi-agent handoffs, **Project Notes & Handoffs**, **`Use in IDE`**, **Background API Run**, and **Clean-Seam Rollover**. |
| **Layer 2 · Workflows** | [05 · Reading Overwatch Studio](docs/STUDIO_TOUR.md) | **6-Tab Unified Scope Cockpit** tour (**Analytics · Billing Metrics · Handoffs · Relays · Docs & Captures · Git**): **Live Pool Headroom** / **Session & Context Health**, `5h` & `7d` Quota Pacers, **3-stop Corners & 4-palette Heatmaps**, **4-column Scoped Billing**, **Mobile Portrait & Landscape Polish**, **Two-Speed Replies**, and **30m Approval Window**. |
| **Layer 3 · Architecture** | [06 · System Architecture & Security](docs/ARCHITECTURE.md) | Two-Doorway isolation, Passkeys, approved-IP recovery, and `< 20 KB` wire compaction. |
| **Layer 4 · Reference** | [07 · Deployment & Reverse Proxy](docs/DEPLOYMENT.md) | Docker Compose, `:8098` Host Companion, reverse proxy headers, and verification. |
| **Layer 4 · Reference** | [08 · Tools, Roles & Price Book](docs/REFERENCE.md) | Full `28`-tool inventory, environment variables, ports, and `13` synced helper roles. |
| **Layer 4 · Reference** | [09 · Changelog](CHANGELOG.md) | Release milestones and upgrade notes through `v5.6.7`. |
| **Layer 4 · Reference** | [10 · Roadmap (v5.3–v5.6 & v6.0–v6.2)](docs/ROADMAP.md) | Shipped `v5.6.3` Efficiency Map & Run Cost Map (`10k` 1-dot-per-run scatters, wide-screen plots, `420px` info popovers), Wave 9–10D Subagent Unification / cached-PWA `401` recovery / two-stage smart loading / `6h` slots, Wave 10E transport-aware `20 KB` Gemini-cap MCP Wire Footprint & `< 19.5 KB` handoff wire guard, `v5.6.1` True Token Efficiency, and upcoming `v6.0` Provenance Stats Engine. |

---

## Policy, Pricing History & License

- **Security, Accessibility & Contributor Rules**: [`SECURITY.md`](SECURITY.md) · [`ACCESSIBILITY.md`](ACCESSIBILITY.md) · [`AGENTS.md`](AGENTS.md)
- **Model & Quota Pricing History**: [`docs/PRICING_HISTORY.md`](docs/PRICING_HISTORY.md)
- **License (`GNU AGPL-3.0-or-later`)**: [`LICENSE`](LICENSE) · [`NOTICE`](NOTICE) — network-deployed modifications must publish corresponding source under AGPLv3 §13 and preserve upstream attribution and security integrity disclosures under AGPLv3 §7.

### Support

All tools here are free and open—zero paywalls, zero delivery contracts. If this project saves you time, consider tipping via [GitHub Sponsors](https://github.com/sponsors/FrankXLT).

<p align="center"><a href="https://github.com/sponsors/FrankXLT"><picture><source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/FrankXLT/.github/main/sponsors-dark.svg" /><img src="https://raw.githubusercontent.com/FrankXLT/.github/main/sponsors.svg" alt="FrankXLT Supporters Hall of Fame" width="800" /></picture></a></p>
