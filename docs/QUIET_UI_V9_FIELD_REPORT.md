# AGY-Nexus `v5.6.1` (`/web` & Three-Route Project Site) — Quiet UI `v9.3.0` Field Report

## 1. Executive Summary & Production Parity

Originally introduced at `/web/v9` in `v5.2.0`, the **Quiet UI Skills v9.3.0** Studio (`quiet-ui`, `quiet-evidence`, `quiet-bridge`) powers both the live **`/web`** dashboard in **`v5.6.1`** (retaining `/web/v9` route compatibility) and the **Three-Route Public Project Site** (`./`, `./demo/`, and `./docs/` under `build/gh-pages/`). Inside `/web` and `./demo/`, everything runs directly from `/web/api/*` cost ledgers, `/web/api/boot`, `/web/api/quota/pacer`, `/web/api/quota/bins`, `/web/api/budget`, hourly active-day whiskers, multi-column sortable tables with Caliper share bars, **Engineering Health** & **Efficiency Map**, desktop pinned rail navigation, the symmetric **6-tab Unified Scope Cockpit** (`Analytics`, `Billing Metrics`, `Handoffs`, `Relays`, `Docs & Captures`, `Git`), **Passkeys**, the **centered three-group User Profile overlay**, and session artifact views with zero external CDNs, Playwright, or `!important` CSS overrides.

Tested across folded phone (`390×844`), Pixel Fold (`860×1080` / `820×1080`), desktop (`1440×900`), and widescreen (`2560×1440`), `/web` and `./demo/` share flush `36px`/`30px` topbar controls, an always-visible unlocked `#v9NoticeBtn` Bell (`0` badge hidden, calm empty state + `Notification Settings` button), `#v9ProfileBtn` (`User Profile` trigger with `#fa-lock` `Lock Studio` footer action), clean `Updates and Health` diagnostics, and verified compliance with `audit_quiet_html.py`, `verify_visual_contract.py`, and `scripts/build_github_showcase.py`.

---

## 2. Pre-Edit Output Contract & Visual Grammar

- **Mediums**:
  - Primary Shell & 6-Tab Unified Scope Cockpit (`Analytics`, `Billing Metrics`, `Handoffs`, `Relays`, `Docs & Captures`, `Git`): **`M3` (`data-medium="m3"`)** with **4 contrast-checked palettes** (`Quiet Maritime` default, `Nordic Fjord`, `Editorial Jade`, `Crisp Telemetry`) across `white`, `paper`, `dark-paper`, `dark` (`Light` / `Dark` / `Auto`) and selectable density stops.
  - `Docs & Captures` Session Markdown Reader (`Tasks · Plan · Handoff · Workflows · Captures` + `Split with Captures` + `Raw`/`Print`, `Active Session` vs `Project Scratchpad` uploads, `Optional-Text Image Pins`): **`M2` prose cadence** (`max-inline-size: 72ch`, `.booktabs` tables, GFM task-lists with un-bulleted checkboxes) switching cleanly to crisp light archival ink under `@media print`.
- **Navigation Grammar, Shared Rail & Invariance (`0px` Horizontal Shift)**:
  - Global `46px` Row 1 (`Home`, searchable `Ctrl+K` `Projects` modal, `Launch Card`, `G XX% · P XX%` jump pill) + symmetric `38px` Row 2 (`Analytics · Billing Metrics · Handoffs · Relays · Docs & Captures · Git` across `Home` and any selected project) + `56px` mobile bottom dock (`Analytics · Billing · Handoffs · Relays · Docs · Git`), collapsing `AGY-NEXUS` text cleanly to an `18×18px` brand icon below `460px`.
  - `#v9NavRail` (`Ctrl+B` / `#v9MenuBtn`) opens as an opaque modal drawer (`☰`) or pins inline (`280px` grid on `>= 1100px`) via `localStorage.nexus_v9_rail_pinned`, linking `5`-session capped project trees and unclaimed `STAGED` handoffs directly to `?project=<id>#analytics`, `#billing`, `#handoffs`, `#relays`, `#docs`, and `#git`.
  - Analytics places `#v9EfficiencyCard` (`Efficiency & Rework`) directly below `#v9LiveQuotaCard` and above the 53w/26w **Activity Heatmap** (`3px` gutter, `1px` `.5`-centered stepped month divider, inward `2px` selection ring).
  - The **centered three-group User Profile overlay** (`#v9ProfileDrawer` — **`Account and Access`** [`Profile and Passkeys`, `Active Leases`, footer `Lock Studio`], **`Settings`** [`Appearance`, `Security and Timeouts`, `Budget and Pricing`, `Notifications`], **`System and Community`** [`Updates and Health`, `Newsfeed`, `Support and Glossary`]), **Disconnect Detail Drawer** (`#v9DropsDrawer`), **Remote Lease Approval** (`#v9LeaseApprovalDialog`), and **Lightbox** use native `<dialog closedby="any">`.
- **Concentric Corner Radii & Zero Pictographic Emojis**:
  - Cards (`--radius-card`) -> inner panels/thumbs (`--radius-inner`) -> segmented buttons/badges (`--radius-sm` / `--radius-xs`). Zero UI chrome emojis; crisp inline `<svg stroke="currentColor">` icons (`12–14px`) only.

---

## 3. Data-to-Widget Binding Map (`v5.6.1`)

| Panel / Widget | Source Endpoints & Fields | Rendering & Honesty Contract |
| :--- | :--- | :--- |
| **Compound Period Stepper & 6-Preset Menu** | `stats.{period}`, `DEMO_SNAPSHOT.bundles` | `[ ‹ | Period · Date Span ▾ | › ]` + all 6 presets (`MTD`, `QTD`, `YTD`, `30d`, `90d`, `52w`) + `Last Month` enabled in live `/web`, `?demo=1`, and static `./demo/`. |
| **`Analytics` Boot Strip & `Use in IDE` (`100%` Operational)** | `/web/api/boot`, `kpis`, `run_advisor` | Foldable-safe `< 8 KB` / `< 250 ms` operational strip with `Steps · Tokens` metric toggle, `Live Pool Headroom` / `Session & Context Health`, and **`Use in IDE`** (`recommended_setup`, clickable 4-line **Data-Only Launch Card** popover in Row 1 / Analytics with `Session & Branch`, `Model & Mode`, `Quota Pools`, `Prompt`, plus **Copy Prompt** and **Copy Launch Card**; zero schema-token threshold badges). |
| **Unified `Live Quota & Burndown` Pacers** | `probe_or_read_quota_snapshot(write_if_live=True)`, `/web/api/quota/pacer`, `/web/api/budget` | `5-Hour` and `7-Day` pacers + scoped pacer bar (paired with Row 1 `G XX% · P XX%` jump pill) rendering measured `%` left, reset countdown, linear `% at reset` (red `< 20%`), recorded `burn_5h`/`burn_7d`, live snapshot persistence, `DEMO` pill in `?demo=1`, expired `100% Standby` rollover, and interactive footer pool solo toggles (zero `~` future step/token extrapolations). |
| **Engineering Health (`#v9EfficiencyCard`)** | `rework_summary`, `api_digest`, `subagent_role_breakdown` | Positioned in `Analytics` (`100%` operational) directly below `Live Quota & Burndown` and above `Activity Heatmap`: 4 neutral tiles (`First-Pass Clean %`, `Edits per File per Session`, `KB Read per Edit`, `Tool Success %`; zero subjective status pills or red churn table coloring) plus timestamped **`Scheduled API Digest`** strip (`Off`/`2h`–`24h Nightly` cadence in `Settings -> Budget and Pricing` using unified `GEMINI_API_KEY` + `$0` idle skip) synced to window with `RW`/`RO` role metrics. |
| **Activity Heatmap (`Analytics`)** | `heatmap_series[]` | `100%` operational (`Steps · Tokens` metric toggle): trailing `53w` (`26w` mobile) full-width grid, uniform `P25/P50/P75` quartiles, desaturated `.is-out`, `1px` stepped divider, `1st`-of-month headers. |
| **`Workload Over Time` & `Efficiency Map` (`Analytics`)** | `model_series`, `subagent_series`, `project_hierarchy`, `/web/api/quota/bins` | Unified **`Workload Over Time`** chart/table switcher (`Models · Subagents · Projects`, `Sessions` when scoped, + difficulty/tier expansion) with local-clock `▾` Quota Carets, nice-ceiling `MTD Share · 0–50%` **Caliper share bars**, `RW`/`RO` role efficiency columns, collapsed `Deprecated Models` & `Unregistered` rows, paired with the **`Efficiency Map`** (`0%–100%` bounded Y-axis SVG scatter plot & popover across roles, models, projects, and sessions). |
| **`Billing Metrics` (`100%` Financial USD-Only) & Diagnostics** | `hourly_whiskers`, `billing_comparison`, `wire_telemetry`, `/web/api/errors/drops` | **`Billing Metrics`** tab (`100%` financial USD-only): Home portfolio break-even + clickable `Client & Project Cost Breakdown` + unified **`Daily Cost`** (`Models` / `Projects` switcher replacing `Cost by Model & Subagent Role`), complementing **`Workload Over Time`** and **`Efficiency Map`** in `Analytics`, and Scoped `Project API Retail Value`, `True Allocated Project Cost`, `Prompt Cache Savings`, `Project Unit Economics`, `Session & Wave Cost Ledger` with `Copy Client Summary`, and `Project Model Rate Card Breakdown` (single header `USD` badge, `$0` without `~`, `—` when pre-poller weekly quota samples are unavailable); plus active-day whiskers, **Global MCPs** vs **Workspace MCPs** split (`Servers · Tools · KB`) in **MCP Wire Footprint**, and `24`-slot error strips opening `#v9DropsDrawer`. |
| **`Handoffs`, `Relays`, `Docs & Captures`, `Git` & Passkey Controls** | `/web/api/workspace/*`, `/web/api/workspace-notes`, `/web/api/auth/*`, `/web/api/notices/stream` | Symmetric `Handoffs`, `Relays`, `Docs & Captures` (`Tasks · Plan · Handoff · Workflows · Captures` single sub-bar + `Split with Captures` + `Raw`/`Print`, `Active Session` vs `Project Scratchpad` uploads, `Optional-Text Image Pins`), and `Git` cockpit tabs, `Passkeys` (`HttpOnly` cookie sessions + `/web/approve` `401` re-prompt / `Review Active` fallback), `#v9NoticeBtn` SSE Bell + empty state, and `Settings -> Notifications`. |

---

## 4. Offline Vendoring & Three-Route Public Project Site (`gh-pages`)

- Zero-CDN Studio runtime: all `/web` and `./demo/` styles, ECharts `v5.6.0`, Quiet UI `v9.3.0` adapters, and client scripts load strictly from `/web/v9/vendor/` (cached in `web/sw.js` `CACHE_NAME = "agy-nexus-v5.6.1"`) or relative `./v9/vendor/` inside `build/gh-pages/` via `scripts/build_github_showcase.py`; public `./` and `./docs/` pages additionally include `referrerpolicy="no-referrer"` editorial font stylesheets (`Newsreader`, `Inter`, `JetBrains Mono`) with full local system font fallbacks.
- All showcase outputs pass PNG chunk metadata scrubbing (`tEXt`/`iTXt`/`zTXt`/`eXIf`/`tIME` removed) and automated fail-closed `scan_showcase_privacy()` (`0` private slugs/domains/LAN IPs/UUIDs).

---

## 5. Verification Summary

- `pytest` regression suite + `ag_bridge.py --self-test` + `agy_nexus.tools_praxis --self-test` + `sync_agents.py --check` + `catalog_sync.py --validate-strict`.
- Quiet UI `v9.3.0` auditor (`audit_quiet_html.py` static + `--cdp` across live `/web?demo=1` and static `build/gh-pages/`) and `verify_visual_contract.py --matrix` (`390×844`, `860×1080`, `1440×900`, Light/Dark): **`0` errors**.
