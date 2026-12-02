# AGY-Nexus `v4.9.0` (`/web` & Three-Route Project Site) — Quiet UI `v9.3.0` Field Report

## 1. Executive Summary & Production Parity

Originally introduced at `/web/v9`, the **Quiet UI Skills v9.3.0** Studio (`quiet-ui`, `quiet-evidence`, `quiet-bridge`) powers both the live **`/web`** dashboard in **`v4.9.0`** (retaining `/web/v9` route compatibility) and the **Three-Route Public Project Site** (`./`, `./demo/`, and `./docs/` under `build/gh-pages/`). Inside `/web` and `./demo/`, everything runs directly from `/web/api/*` cost ledgers, `/web/api/boot`, `/web/api/quota/pacer`, `/web/api/quota/bins`, `/web/api/budget`, hourly active-day whiskers, multi-column sortable tables with Caliper share bars, **Efficiency & Rework**, desktop pinned rail navigation, **Relay**, **Four-Tab Settings**, and session artifact views with zero external CDNs, Playwright, or `!important` CSS overrides.

Tested across folded phone (`390×844`), Pixel Fold (`860×1080` / `820×1080`), desktop (`1440×900`), and widescreen (`2560×1440`), `/web` and `./demo/` share flush `36px`/`30px` topbar controls, an always-visible unlocked `#v9NoticeBtn` Bell (`0` badge hidden, calm empty state + `Notification Settings` button), `#fa-lock` Deadbolt button, clean `About & Help` dialog (no bottom `Done` bar), and verified compliance with `audit_quiet_html.py`, `verify_visual_contract.py`, and `scripts/build_github_showcase.py`.

---

## 2. Pre-Edit Output Contract & Visual Grammar

- **Mediums**:
  - Primary Shell, Telemetry Overwatch, Relay & Workspace Workbench: **`M3` (`data-medium="m3"`)** with **4 contrast-checked palettes** (`Quiet Maritime` default, `Nordic Fjord`, `Editorial Jade`, `Crisp Telemetry`) across `white`, `paper`, `dark-paper`, `dark` (`Light` / `Dark` / `Auto`) and selectable density stops.
  - Session Markdown Reader inside Workspace: **`M2` prose cadence** (`max-inline-size: 72ch`, `.booktabs` tables, GFM task-lists with un-bulleted checkboxes, `Rendered | Raw | Print`) switching cleanly to crisp light archival ink under `@media print`.
- **Navigation Grammar, Shared Rail & Invariance (`0px` Horizontal Shift)**:
  - Sticky single-row topbar (`>= 820px`) keeping `Analytics | Workspace <N> | Relay` reachable across every viewport (`390px`–`2560px`), collapsing `AGY-NEXUS` text cleanly to an `18×18px` brand icon below `460px`.
  - `#v9NavRail` (`Ctrl+B` / `#v9MenuBtn`) opens as an opaque modal drawer (`☰`) or pins inline (`280px` grid on `>= 1100px`) via `localStorage.nexus_v9_rail_pinned`, linking `5`-session capped project trees and unclaimed `STAGED` handoffs directly to `?project=<id>#analytics` and `#workspace`.
  - Analytics places `#v9EfficiencyCard` (`Efficiency & Rework`) directly below `#v9LiveQuotaCard` and above the 53w/26w **Activity Heatmap** (`3px` gutter, `1px` `.5`-centered stepped month divider, inward `2px` selection ring).
  - **Four-Tab WAI-ARIA Settings (`Appearance`, `Security`, `Notifications`, `Budget & System`)**, **Disconnect Detail Drawer** (`#v9DropsDrawer`), **Remote Lease Approval** (`#v9LeaseApprovalDialog`), **About & Help** (`#v9AboutDialog`), and **Lightbox** use native `<dialog closedby="any">`.
- **Concentric Corner Radii & Zero Pictographic Emojis**:
  - Cards (`--radius-card`) -> inner panels/thumbs (`--radius-inner`) -> segmented buttons/badges (`--radius-sm` / `--radius-xs`). Zero UI chrome emojis; crisp inline `<svg stroke="currentColor">` icons (`12–14px`) only.

---

## 3. Data-to-Widget Binding Map (`v4.9.0`)

| Panel / Widget | Source Endpoints & Fields | Rendering & Honesty Contract |
| :--- | :--- | :--- |
| **Compound Period Stepper & 6-Preset Menu** | `stats.{period}`, `DEMO_SNAPSHOT.bundles` | `[ ‹ | Period · Date Span ▾ | › ]` + all 6 presets (`MTD`, `QTD`, `YTD`, `30d`, `90d`, `52w`) + `Last Month` enabled in live `/web`, `?demo=1`, and static `./demo/`. |
| **Four-Tile Boot / Row 1 (`Pool Split`)** | `/web/api/boot`, `kpis`, `quota_and_pools` | Foldable-safe `< 8 KB` / `< 250 ms` strip pairing Step/Token/$ KPIs with `Pool Split` (`Target 90/10` / `75/25`, window G/P `%`, plus `▾ 5h` and `△ 7d` G/P splits). |
| **Unified `Live Quota & Burndown` Pacers** | `probe_or_read_quota_snapshot(write_if_live=True)`, `/web/api/quota/pacer`, `/web/api/budget` | `5-Hour` and `7-Day` pacers with live snapshot persistence, `DEMO` pill in `?demo=1`, expired `100% Standby` rollover, below-`20%` red projections, and interactive footer pool solo toggles. |
| **Efficiency & Rework (`#v9EfficiencyCard`)** | `rework_summary`, `subagent_role_breakdown` | Positioned directly below `Live Quota & Burndown` and above `Activity Heatmap`: 4 tiles (`First-Pass Clean %`, `Edits per File`, `Read KB per Edit`, `Code Survival %`) synced to window with `RW`/`RO` role metrics. |
| **Activity Heatmap** | `heatmap_series[]` | Trailing `53w` (`26w` mobile) full-width grid, uniform `P25/P50/P75` quartiles (`Steps`/`Tokens`/`$ Cost`), desaturated `.is-out`, `1px` stepped divider, `1st`-of-month headers. |
| **Daily Spine 1–3 (`Steps / Tokens / $ Cost`)** | `model_series`, `subagent_series`, `project_hierarchy`, `/web/api/quota/bins` | Local-clock `▾` Quota Carets, nice-ceiling `MTD Share · 0–50%` **Caliper share bars**, `RW`/`RO` role efficiency columns, collapsed `Deprecated Models` & `Unregistered` rows. |
| **Secondary Pair & Diagnostics** | `hourly_whiskers`, `billing_comparison`, `wire_telemetry`, `/web/api/errors/drops` | Active-day whiskers, 4-tier Billing + `01:45 AM` drift badge, enabled-only **MCP Wire Footprint**, and `24`-slot error strips opening `#v9DropsDrawer`. |
| **Workspace, Relay & Passkey Controls** | `/web/api/workspace/*`, `/web/api/relay`, `/web/api/auth/*`, `/web/api/notices/stream` | Responsive 2-pane Workspace, deadbolt-gated `Relay`, Passkey `HttpOnly` cookie sessions, `#v9NoticeBtn` SSE Bell + empty state, and `Settings -> Notifications`. |

---

## 4. Offline Vendoring & Three-Route Public Project Site (`gh-pages`)

- Zero-CDN Studio runtime: all `/web` and `./demo/` styles, ECharts `v5.6.0`, Quiet UI `v9.3.0` adapters, and client scripts load strictly from `/web/v9/vendor/` (cached in `web/sw.js` `CACHE_NAME = "agy-nexus-v4.9.0"`) or relative `./v9/vendor/` inside `build/gh-pages/` via `scripts/build_github_showcase.py`; public `./` and `./docs/` pages additionally include `referrerpolicy="no-referrer"` editorial font stylesheets (`Newsreader`, `Inter`, `JetBrains Mono`) with full local system font fallbacks.
- All showcase outputs pass PNG chunk metadata scrubbing (`tEXt`/`iTXt`/`zTXt`/`eXIf`/`tIME` removed) and automated fail-closed `scan_showcase_privacy()` (`0` private slugs/domains/LAN IPs/UUIDs).

---

## 5. Verification Summary

- `pytest` regression suite + `ag_bridge.py --self-test` + `agy_nexus.tools_praxis --self-test` + `sync_agents.py --check` + `catalog_sync.py --validate-strict`.
- Quiet UI `v9.3.0` auditor (`audit_quiet_html.py` static + `--cdp` across live `/web?demo=1` and static `build/gh-pages/`) and `verify_visual_contract.py --matrix` (`390×844`, `860×1080`, `1440×900`, Light/Dark): **`0` errors**.
