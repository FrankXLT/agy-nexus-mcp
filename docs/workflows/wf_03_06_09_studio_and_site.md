# AGY-Nexus MCP — Detailed Runbook: Overwatch Studio & Public Site (`WF-03`, `WF-06`, `WF-09`)

Companion runbook to [WORKFLOWS.md](../WORKFLOWS.md) covering Overwatch form-factor analytics (`WF-03`), live `/web` Quiet UI `v9.3.0` architecture (`WF-06`), and the three-route public site & four-layer docs (`WF-09`).

---

<a id="wf-03"></a>
## WF-03 — Overwatch Analytics Across Form Factors (`v5.2.1 / v5.4.0 / v5.4.1 / v5.4.5 / v5.5.0 / v5.5.1 / v5.5.2`)

### Auth Gate, Cockpit Chrome & Multi-Viewport Layouts
- **Passkey-First / Passkey-Only External Auth (`web_routes.py`, `v9_auth_boot.js`)**:
  - `_resolve_html_boot_auth` + `apply_html_boot_gate` (`Vary: Accept-Encoding, Cookie`, `Cache-Control: no-store`) omit password controls server-side (`_omit_password_login_html`) off `AGY_RECOVERY_ALLOWED_IPS` (`403 RECOVERY_IP_NOT_ALLOWED`).
  - On allowlisted IPs, `v9_auth_boot.js` clears legacy passphrases, validates via `POST /web/api/auth/verify` (`< 10ms`, `HttpOnly SameSite=Strict` cookie), and paints `< 100ms` cached stats (`nexus_stats_cache_v5.5.2:*`), synchronizing ECharts `.resize()` across tabs.
- **Global `46px` Row 1 + Symmetric `38px` Row 2 + `56px` Mobile Dock**:
  - Row 1 houses `All Projects (N)` / `<Active Project> ×` (`Ctrl+K` `#v9ProjectsDialog`), `Launch`, monochrome `#v9PoolJumpBtn` (`G <pct>% · P <pct>%` `<= 430px`, `Gem <pct>% · Prt <pct>% · Cap` `431–679px`, `Gemini <pct>% · Partner <pct>% · API Cap` `>= 680px` using `min(5h, 7d)` with `(7d)`/`wk` bottleneck tags + `.v9-pool-cap-dot` beside `API Cap`, opening `#v9PoolPopover`), Bell `#v9NoticeBtn` (`dedupe_key` upserts), and `#v9ProfileBtn` (`28x28` at `<= 430px`) opening `#v9ProfileDrawer`.
  - Row 2 (`30–32px` controls, `#v9PeriodPickerBtn` sans-serif `QTD · ...` label, `[Steps Icon | Coin Icon]` on `Analytics`, `#v9Row2RepoLink` scoped GitHub/GitLab SVG) swaps cleanly across `Analytics`, `Billing Metrics`, `Handoffs`, `Relays`, `Docs & Captures`, and `Git` (`#git` hash routing, `window.scrollY` preserved across `Analytics <-> Billing Metrics`), collapsing `< 680px` into the 6-column `#v9MobileBottomNav` (`64px + safe-area` clearance; `40px` landscape topbar).
- **Breakpoint Scaling (`390px`, `860px–900px`, `1440px–2560px+`)**:
  - `--v9-stage-max` scales across `1480px`, `1920px` (`>= 2200px`), and `2240px` (`>= 3200px`) while `#v9GitView:has(.v9-git-scoped-shell)` stays full-bleed.
  - `860px` tablet KPI headers fit `Tokens and Cache` beside 3-digit pills without ellipsis; `Pure White` pairs `#f8fafc` canvas with `#ffffff` cards and subtle shadow.

### Operational `Analytics` Order, Heatmaps, Pacers, Tables & `Billing Metrics`
- **Row 1 KPI Band (`~72–74px`) & Vertical Order (`#v9AnalyticsView`)**:
  - `Home` displays **Steps and Tools**, **Tokens and Cache**, **Live Pool Headroom** (`min(5h, 7d)` bottleneck aligned with `#v9PoolJumpBtn` + explicit `(7d)`/`wk` tags, paired `5h` vs `7d` reset countdowns, and `Provider Cap` / `28d Cap` scopes across `IDE Healthy` / `IDE Healthy · API Capped` / `IDE Cooldown` / `Recent Rate Limit` / `LOW LEFT` / `NEAR LIMIT` / `STALE` / `IDE OFFLINE` / `DEMO`), and **Use in IDE** (`#v9UseInIdeCard` without `#v9UseInIdeBtn`).
  - Scoped projects display **Project Throughput**, **Tokens and Cache**, **Session & Context Health** (`700+ Steps` / `New chat suggested`), and **Workspace MCPs** (`N Project · M Global`).
  - Cards follow `#v9KpiGrid` -> `#v9HeatSection` -> `#v9LiveQuotaCard` / flat `#v9ScopedPacerBar` -> `#v9DailyStack` (`Model Workload`, `Subagent Workload`, `Top Projects` / `Project Sessions`, `#v9WireCard`, `#v9ErrorsCard`) -> `#v9CadenceCard` -> `#v9EfficiencyCard`.
- **Calendar-Year Heatmap & Stepped Month Dividers**:
  - `to_date` presets (`MTD`/`QTD`/`YTD`) render full `Jan 1–Dec 31` (`>= 52w`) right-scrolled grids (`16px` desktop / `12px` `900px` / `10px` `390px`, `3px` gutter, zero `$`) with `is-out` matched-lightness grayscale, `1px` `.5`-centered `<svg class="v9-heat-divider-svg">` dividers, Monday-anchored month labels, and inward `inset 0 0 0 2px` `.is-selected` ring synced to the legend swatch.
- **Period-by-Resolution 3x7 Grid, DPI Muting & Foldable Round-Trip (`v5.5.0 / v5.5.1`)**:
  - `#v9PeriodPickerBtn` opens the Period-by-Resolution 3x7 Grid (`28px` inset `To Date`/`Rolling` toggle switching `MTD/QTD/YTD` vs `30d/90d/52w` across `6h/12h/1d/2d/1w/2w/1mo`).
  - Dynamic elapsed-day marker-width DPI muting auto-hides `5px–8px` dots on narrow `390px` phones and auto-coarsens incompatible buckets on fold/mode flip without overwriting saved `preferredResolution`, restoring fine buckets on unfold via a multi-frame `visualViewport`/`orientationchange`/`ResizeObserver` settle coordinator (`160ms`) and `overflow-x: clip` chart/pacer hosts; stacked bar borders tie to density (`d2` `1px` card seams vs `d3` `0px`/transparent).
- **Pacers, Calipers & `Efficiency & Rework`**:
  - `5-Hour` & `7-Day` Pacers (`>= 640px` side-by-side) render continuous `>= 2`-point solid `Actual` curves (`resolveRefillStartX` prepending mid-window refill `100%` or `0` cycle start anchors even when `earlyRefill` trims prior samples) into forward dashed `Expected` projections (`Gemini IDE Pool` Blue/Teal, `Partner IDE Pool` Rose/Violet, `Metered API` Amber — clamped cleanly to `0%` Capped via `resolveApiCapInfo` when `spend_cap_latch`, `spend_cap_reached`, `api_cap_reached`, or `28d` exhaustion is active — `< 20%` danger red tail, `STANDBY` expired rollover, color-only footer legend, deduplicated `#v9ScopedPacerBar` dock).
  - Tables show 4-col `Model Workload` (`Avg | Lowest | Off`, **PriceBook Rev 4 Hydrogen-first white vertical target guide markers**: `45/20/20/5` Google & `7/3` Partner on `ultra-20x`, `38/17/15/5` & `17/8` on `ultra-5x`, `hourly_timeline` local-clock carets), 6-col `Subagent Workload` (`▸ Other Roles (N)`), 6-col `Top Projects` (`resolveProjectColor`, `▸ Other Projects (N)`), and `Project Sessions` (`320│ / 700▾`), all topped by `.v9-table-legend`.
  - `MCP Wire Footprint` plots a `log`-X scatter + `Top MCP Sub-Tools`; `Activity by Hour of Day` shows `Min–Max Range` / `Active Avg` / `Last 24h`; `#v9EfficiencyCard` stays strictly 4 deterministic KPI tiles (`DEFAULT_CADENCE_HOURS = 0`).
- **Symmetric `Billing Metrics` (`#v9BillingView`, `$0.00` Reconciliation)**:
  - Reconciles `KPI Tile 1 == Model Breakdown == Project Cost Breakdown + unattributed` within `$0.01` across `1,461` archived `cost_ledger.json` records (zero fake `"Metered Gemini API"` rows; zero-proration marginal `COST`).
  - Displays Home KPIs (`Market Value`, `Actual Spend`, `Net Savings`, `Metered API` Tile 4), always-open 4-tier `Subscription Break-Even` (`per mo`), Plot-Over-Table `Daily Cost by Model` (`7` cols), and 6-col Top-10 `Client & Project Cost Breakdown`, plus clean `By Project · Billing`.

### Cross-Tab Polish: Density (`d2`/`d3`), Corners Dial, 4 Palettes & Approval/Settings Parity
- **Density Reconnection (`v5.4.0 Pass 3`)**:
  - `#v9DensityGroup` (`Settings -> Appearance`) toggles **`Balanced` (`d2`, default: `42–44px` rows)** vs. **`Compact` (`d3`: `32–36px` rows, ~20–25% more rows above the fold)** across Analytics, Billing, Pacers, and KPI bands with coalesced `rAF` `v9-density-changed` resize sync and `>= 44px` touch halos.
- **Corners Dial & 4 Palettes (`v5.4.0 Pass 4/5`)**:
  - `Settings -> Appearance` exposes `Sharp` (`0px` default), `Subtle`, and `Rounded` concentric tokens (`v9_corners.css`) across `Quiet Maritime`, `Nordic Fjord`, `Editorial Jade` (`#047857`/`#34D399`), and `Crisp Telemetry` (Okabe-Ito).
- **Drawer, Relays Accordion & Backend Feeds**:
  - `#v9ProfileDrawer` hosts `Community Pulse` (`<oaw-pulse-feed>` `3500ms` silent collapse), `Issue Sub-Switcher` (`Known on This Version`, `My Issues`, `Report New`), `Visual Screen Tagging`, `Workstation Code Health`, `Settings`, and `Lock Studio`, aligned with **Wave 3 Inline `Relays` Accordion**, `< 8 KB` `/web/api/boot` gzip/ETag, `400-Day Quota History`, and `6-Hour Conditional Release Poller`.
- **Approval & Settings UI Parity (`v5.4.1`, `390x844` / `860x1080` / `1440x900` Light/Dark)**:
  - Standalone `/web/approve` (`< 15,360` bytes) and Studio `#v9LeaseApprovalDialog` render the explicit `No Expiry` pill alongside `2h`, `4h`, and `8h` in `Approve Lease Duration`; tapping `No Expiry` selects `Standing Read-Only` (`Standing Read-Only Discovery` for cross-project monitors) and disables `Idle Timer` pills, while `read_write` and `read_handoff` scopes disable `No Expiry` to enforce time-boxed write authority.
  - `Settings -> Security -> Active Leases` clearly labels cross-project Standing Monitor leases with `All Projects` + `No Expiry` (`Active until revoked`) badges and single-project standing leases with a `No Expiry` badge and one-tap `Revoke`.

---

<a id="wf-06"></a>
## WF-06 — Quiet UI `v9.3.0` Live `/web` Studio & Interactive GitHub Pages Showcase (`v4.0.8 / v5.2.1 / v5.4.0 / v5.4.4 / v5.4.5 / v5.4.6 / v5.5.0 / v5.5.1 / v5.5.2`)

### Live `/web` Cutover, Asset Sync & `6-tab cockpit` Architecture
- **Routes, Auth & Bundle Sync (`v4.0.8` .. `v5.5.2`)**:
  - `/web`, `/web/index.html`, `/web/v9`, and `/web/v9/index.html` serve `v9.3.0` HTML (`Vary: Accept-Encoding, Cookie`, `no-store`) with `_WEB_ASSET_TAG` in `meta[name="agy-asset-tag"]` and `web/sw.js` (`agy-nexus-v5.5.2`), `v9_auth_boot.js`, and minified content-hashed `v9/dist/` bundles registered across `PWA_ASSETS` (`web_routes.py`), `SHELL_ASSETS` (`sw.js`), and `scripts/build_web_bundles.py`.
  - Interactive `workspace_url` / `/web/gallery/` use `AG_BRIDGE_OVERWATCH_URL`; `/web/media/` uses `get_public_base_url()`.
- **6-Tab Cockpit & `v9ProfileDrawer` (`UI_LOCK` `v5.2.1` / `v5.4.0`)**:
  - Row 1 (`All Projects` pill, `Launch`, `#v9PoolJumpBtn` + `#v9PoolPopover`, `#v9NoticeBtn`, `#v9ProfileBtn` -> **`v9ProfileDrawer`**) pairs with Row 2 **`6-tab cockpit`** (`Analytics`, `Billing Metrics`, `Handoffs`, `Relays`, `Docs & Captures`, `` `Git` ``, plus `56px` mobile dock `< 680px`) and `window.scrollY` cross-tab persistence.
  - `#v9ProfileDrawer` uses single vertical touch-scroll chaining (`.v9-drawer-body`), `44px` tap targets, and drag-out backdrop guards (`Pass 2A`).
- **4-Tab Settings, Notifications & Lease Window (`v4.8B-2` .. `Pass 7`)**:
  - Accessible `role="tablist"` (`Appearance`, `Security`, `Notifications`, `Budget & System`) manages `Display & Locale`, `#v9DensityGroup` (`Balanced` `d2` / `Compact` `d3`), `Corners Dial`, 4-Palette `3 + 2 + 1` swatches, WebAuthn Passkeys, and inline-editable `Active Leases` (`PATCH /web/api/leases/{id}`).
  - Includes configurable **Pending Lease Approval Window** (`1800s` default, `15m | 30m | 1h`, `#v9LeaseRequestStatus` + `29m 45s` / `45s` countdowns), 5 factual `frame_v=1` Notification triggers + `VAPID` Web Push (`sw.js`) + `/web/approve`, and `5h`/`7d` Budget limits + `#v9SettingsPriceBookBtn`.

### Tables, Calipers, Heatmap, Pacers & Financial Modules
- **Multi-Column Table Sorting & Hybrid Range Whiskers (`v4.0.8` / `v4.0.4`)**:
  - `v9_table_sort.js` drives `aria-sort` across `Top Projects`, `Project Sessions`, `Model Workload`, and `Subagent Workload` (`Age` column, preserved `origIdx`).
  - `v9_spark_bars.js` / `v9_caliper_bars.js` render **Hybrid Range Whiskers & Target/Seam Caret Bars** (`320│ / 700▾` on `Project Sessions`, Hydrogen-first `PriceBook Rev 4` target guides on `Model Workload`, shared `computeTableScaleMax` `0–50%` / `0–75%` excluding collapsed `Deprecated Models`, `.v9-caliper-midtick`, `.v9-caliper-endcap` `┤`, suppressed `< 12%` / `< 2pp` tethers).
- **Checkpoint `v4.7.2` / `v4.7.4` Visual Precision**:
  - `v4.7.2` adds `< 20%` red Expected tails (`splitProjPointsAt20`), keyboard-accessible solo footer pool rows (`0.45` `.is-muted`), `7px` `▾` quota ticks, and bottom-up `sortStackedSeriesLargestAtBottom` stacked bars (`borderWidth: 0` zero-seam segments).
  - `v4.7.4` tightens zoomed headers (`0–50%`, `16px` gutter), local-clock `hourly_timeline` / `daily_timeline` quota carets, expired `STANDBY` bucket auto-rollover, dashed-over-solid `100%` lines, and `.va-tb-btn::after` `inset: -3px -1px` flush topbar hit halos.
- **Full-Year Heatmap, `v5.3.2` / `v5.4.4` Pacer Curves & `v5.4.0` Pass 3–6 Polish**:
  - Full `Jan 1–Dec 31` (`>= 52w`) right-scrolled heatmaps (`is-out` grayscale, `.5`-centered `<svg>` month dividers, `inset 0 0 0 2px` `.is-selected`).
  - `v5.3.0/v5.3.2` unsmoothed `0h`-to-now curves with Douglas-Peucker simplification + monotonic cross-period timer sync; `v5.4.4` continuous `>= 2`-point 7d `Actual` curves (`resolveRefillStartX` for `earlyRefill` + cycle start anchors), `0%` Capped Metered API clamp (`resolveApiCapInfo` on latch/`28d` cap), and shared `resolvePoolBottleneck` `min(5h, 7d)` `(7d)`/`wk` Pool Headroom alignment; `v5.4.0` Wave 3 Flush Hairline Workbench Standard + flat `#v9ScopedPacerBar`, Wave 3D color-only pacer legend, Wave 3E narrow axes, Pass 3 `Balanced` (`d2`) vs. `Compact` (`d3`) rAF sync, Pass 4 `Corners Dial` + 4 palettes, and Pass 5 wide tiers (`1480px`/`1920px`/`2240px`, `>= 11px` font floor, `scroll-margin-top`).
- **Period-by-Resolution Grid, Live Density Re-Render & YTD `1h` Slots (`v5.5.0`)**:
  - `v9_period_grid.js` + `v9_period_grid.css` render the 3x7 Period-by-Resolution matrix (`To Date`/`Rolling` toggle, DPI dot muting, resize/fold auto-coarsen), `v9_charts.js` / `v9_billing*.js` listen for live `v9-density-changed` chart option re-render (`d2` `1px` seams vs `d3` `0px`), and stats serialization emits `1h` sub-day slots for early-YTD (`<= 92d`) windows while keeping `> 92d` Year windows daily (`< 20 KB`).
- **Docs Gallery Isolation, Relays & Showcase Gate**:
  - `#v9GalAllBtn` selects strictly `sessionCaps` while leaving **Shared Repo Assets** untouched; `Relays` evolved from **Wave 3 Inline `Relays` Card Expansion** (`28px` quiet pills) into `#v9RelayDrawer` (`v9_relay_drawer.js`) and `Handoffs` into `#v9HandoffDrawer` (`v9_handoff_drawer.js`).
  - `scripts/build_github_showcase.py` enforces a fail-closed `0`-leak privacy check (redacting private remotes via `git_remote.py` and Notes via synthetic fixtures), and `scripts/visual_matrix.py` (`visual_matrix_checks.py`) enforces a bounded post-Deadbolt Studio hydration wait (up to `8s` for hidden auth gate, populated project count selector, non-dash live quota header pill, and rendered workload rows, failing closed with `unhydrated_studio` on timeout) before capturing `390x844`, `860x1080`, and `1440x900` Light/Dark verification screenshots without Playwright.

---

<a id="wf-09"></a>
## WF-09 — Three-Route Public Project Site & Four-Layer Documentation (`v4.3.0 / v4.9.3 / v5.3.1 / v5.4.5 / v5.4.6 / v5.5.0 / v5.5.2`)

### Public Routes (`./`, `./demo/`, `./docs/`) & Unified `46px` Top Bar
- **Overview (`./`) & Community Pulse (`v4.9.5` .. `v5.3.1`)**:
  - `README.md` + `web/site/index.html` present the centered `1080px` `Newsreader` hero (`--stdio`/`--http`, `Explore Live Demo`, `Read the Docs` -> `./docs/` Chapter `01`, `GitHub`), the **Two-Doorway Setup**, **Coexisting Lease Tiers**, **6-card `3x2` Demo Preview grid** (`?project=<slug>` deep links), `1280x640` metadata-stripped social preview (`render_social_preview.py`), and `<oaw-pulse-feed variant="grid" show-filters>` inside `#community-pulse` (`docs/ROADMAP.md` `[Shipped]`/`[Planned]` channel sync + `pulse.oaworkbench.org` showcase allowlist).
- **Demo (`./demo/`) & Unified `46px` OAW Sub-Project Top Bar**:
  - `./demo/` runs the full 6-tab cockpit showcase (`window.AGY_STATIC_SHOWCASE = true`, `DEMO_SNAPSHOT`, `V9.DemoDocs`).
  - `./`, `./demo/`, and `./docs/` share the `46px` OAW Projects bar (`All Projects` Row 1 checkmark, `Overview`/`Demo`/`Docs` tabs `>= 680px` folding into `Pages` `<= 679px`, `Ctrl+K` / `/` `#oawSearchDialog` backed by `search-index.json`, 9-dot `Research` `Preview`, and 4-theme `@FrankXLT` menu).

### Four-Layer 10-Chapter `./docs/` Reader & Responsive Containment
- **Deterministic Compilation & Internal-Doc Exclusion (`site_docs_builder.py`)**:
  - Compiles 10 chapters across 4 layers—**`Why & First Run`** (`01 · Overview`, `02 · Use Cases & Core Concepts`, `03 · Quickstart & IDE Setup`), **`Workflows`** (`04 · Everyday Workflows`, `05 · Reading Overwatch Studio`), **`Architecture`** (`06 · System Architecture & Security`), and **`Reference`** (`07 · Deployment & Reverse Proxy`, `08 · Tools, Roles & Price Book`, `09 · Changelog`, `10 · Roadmap (5.5 & 6.x)`)—into `docs_data.js` and `search-index.json`, explicitly excluding internal baselines (`docs/WORKFLOWS.md`, `docs/workflows/*.md`, `docs/DISCOVERABILITY.md`, `docs/QUIET_UI_V9_FIELD_REPORT.md`).
- **Active-Chapter Accordion TOC & Single-Chapter Reader Mode (`960px` / `860px`)**:
  - At `>= 960px`, the sticky left rail renders the **Active-Chapter Accordion TOC** (no `Quick Jumps`) expanding `h2` subsections for the active chapter synced to `#docsMobileSubbar` breadcrumbs; below `960px` (`860px` foldable, `900px` tablet, `390px` phone), the rail collapses into sticky `38px` `#docsMobileSubbar` + `<dialog id="docsTocDialog">` `Chapters` sheet.
  - **Single-Chapter Reader Mode** (`docs_app.js`) resolves `#doc-overview` as Chapter `01` plus legacy aliases (`#doc-common-terms`, `#doc-workflows`, etc.), supports live `#docsSearchInput` (`10 chapters` / `N of 10 chapters`), `initToolsFilterBar` (`28` tools across 5 category chips), and **Wave 3 `390x844` Public Docs Wide-Table Scroll Containment** (`.doc-table-wrap` horizontal containment + `scroll-margin-block-start: 100px` anchor clearance).
