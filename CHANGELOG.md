# Changelog

All notable changes to **AGY-Nexus MCP** (`agy-nexus-mcp`) are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [4.4.0] — 2026-11-29

### Checkpoint v4-9-0 — Global Efficiency & Rework Card, Role-Aware Overwatch Columns & Single-Shot Cloud Audit/Plan Tools (`2026-12-02`)
- **Single-Pass Surviving-Line Tracking, Window-Scoped Rework & Role/Project Efficiency Aggregation (`telemetry_scanner.py`, `stats_aggregator.py`, `stats_budget_views.py`, `stats_metrics.py`, `stats_series.py`, `stats.py`, `export_depersonalized_showcase.py`)**: Added single-pass surviving-line attribution (`surviving_edited_lines`), window-scoped `day_rework`, enriched `build_rework_summary`, and per-subagent `RW`/`RO` plus per-project efficiency aggregation across backend telemetry and depersonalized showcase exports.
- **Overwatch `Efficiency & Rework` Card & Role-Aware Table Columns (`v9_efficiency_card.{css,js}`, `index.html`, `v9_analytics.js`, `v9_app.js`, `v9_demo_adapter.js`, `v9_workload_tables.js`, `v9_project_view.js`, `build_web_bundles.py`, `web_routes.py`)**: Added the Overwatch `Efficiency & Rework` 4-tile card (live & demo adapters, bundled via `build_web_bundles.py`), role-aware `RW`/`RO` columns in `Subagent Workload`, and efficiency columns in `Top Projects`.
- **Single-Shot Cloud Audit/Plan Tools & `13`-Tool Praxis Registration (`cloud_visual_audit.py`, `cloud_plan.py`, `cloud_http.py`, `tools_praxis.py`, `wire_schemas.py`, `selftest_runner.py`, `handoff_templates.py`)**: Added stateless single-shot Gemini API Budget tools `praxis_visual_audit` (Hydrogen) and `praxis_cloud_plan` (Carbon) over DNS-safe pinned HTTPS (`cloud_http.py`), registered the `13`-tool Praxis doorway (`15` Nexus `11,194B` / `13` Praxis `6,971B` trimmed schemas) with self-test coverage, and added optional Step 1 / Step 4 cloud hints in `handoff_templates.py`.

### Checkpoint 3.3 (v4.7.3) — Shared Nice-Ceiling Caliper Ruler, Consistent MTD Plots, Full-Pool Pacer Burndowns & 6-Fix Polish (`2026-12-01`)
- **Shared Nice-Ceiling Caliper Ruler & Omitted Minor Tethers (`web/v9/v9_caliper_bars.js`, `web/v9/v9_workload_tables.js`, `web/v9/v9_project_view.js`, `web/v9/v9_table_sort.js`, `web/v9/v9_tables_and_rail.css`)**: Added `computeTableScaleMax` (`50%` / `75%` / `100%` with a `50%` floor) and `formatShareHeaderHtml` across `Model Workload`, `Subagent Workload`, and `Top Projects`, rendering `(0–50%)` / `(0–75%)` `.v9-th-scale` header badges, a `50%` `.v9-caliper-midtick`, and a right-edge `┤` `.v9-caliper-endcap` on `.v9-spk-rail.is-scaled`, clamping carets to `1.5%–98.5%`, and suppressing `prev -> now` tethers whenever window share `< 12%` and `|cur - prev| < 2` percentage points.
- **Reordered 7-Column `Subagent Workload`, Unclipped `Top Projects` `Est. $` & 4-Row Billing (`web/v9/v9_workload_tables.js`, `web/v9/v9_project_view.js`, `web/v9/v9_billing.js`, `web/v9/v9_tables_singleline.css`, `web/v9/v9_analytics.css`, `web/index.html`, `web/v9/index.html`)**: Reordered `Subagent Workload` to primary-first columns (`Role`, `Share · 5h/7d`, `Runs`, `Est $`, `Steps / Run`, `Model`, `Tokens`), buffered `Top Projects` `Est. $` padding beside a snug `64px` sticky right actions rail, kept `#v9BillingCard` overflow unclipped (`block-size: auto; overflow: visible`), and refined `isInactiveTier` so all 4 active subscription tiers stay visible.
- **Consistent `MTD` Plots, Unified `active_days` & 24-Slot Hourly Error Strip (`src/agy_nexus/stats.py`, `src/agy_nexus/cost_ledger.py`, `src/agy_nexus/stream_drops.py`, `web/v9/v9_billing.js`, `web/v9/v9_errors_card.js`)**: Unified `active_days` into `compute_hourly_whiskers(..., active_days_count=...)`; rendered `Activity by Hour of Day` `Active Avg` as a `2px` dashed line with `circle` markers on single-day `todayOnly` spans instead of vertical bars; and emitted `granularity: "hourly"` `1h` (`24`-slot) / `2h` error strips with bar widths capped at `20px` and `HH:00` axis labels.
- **Full-Pool Pacer Burndowns, `100%` Standby Line & Monotonic Gemini API Series (`src/agy_nexus/quota_history.py`, `src/agy_nexus/gemini_budget.py`, `web/v9/v9_burndown.js`)**: Added `_backfill_cycle_points` and `_load_telemetry_pool_hourly_steps` (`nexus_stats_cache.json` `slot_1h_models`) to backfill `5h`/`7d` cycles (including Partner `7d`) from `[0.0, 100.0]` when earliest probe samples start past `2%` elapsed; rendered explicit `[[0, 100], [100, 100]]` `Standby · 100%` baselines; and replaced sliding-window lookbacks in `_spend_series` / `computeApiPacerModel` with monotonic downward cumulative remaining spend curves.
- **6-Fix Polish (`web/v9/v9_state.js`, `web/v9/v9_palettes.css`, `web/v9/v9_shell.css`, `web/v9/v9_quota_cards.{js,css}`, `src/agy_nexus/ascii_default.py`, `src/agy_nexus/ascii_rich.py`, `src/agy_nexus/relay_store.py`, `web/v9/dist/`, `web/sw.js`)**: Replaced rust/crimson fallback series slots (`--v9-series-3` / `--v9-series-6` and `MARITIME_*_RAMP`) with clean Indigo and Cyan/Teal across all 4 palettes; tuned `820px–960px` (`860px`) topbar `Steps | Tokens | $` labels and compact KPI Tile 3 (`Est. API Value`) / Tile 4 (`v9-kpi-foot-main` + `v9-kpi-foot-429`) wrapping; aligned `Local Calibrator` pool precedence (`call_share_pct` -> `run_advisor.recommended_setup.pool` -> non-cooldown -> `active_mainchat_model`) across JS and ASCII renderers; added fresher live handoff ticket fallbacks into `relay_store._build_project_statuses_list`; and rebuilt hashed `v9_studio_css.47533357.min.css` and `v9_studio_js.37844ffc.min.js` bundles in `web/sw.js` and `index.html`.

### Checkpoint 3.2 (v4.7.2) — Pacer Red Tail, Footer Pool Solo, Micro Downward Quota Ticks & Borderless Stacked Bars (`2026-12-01`)
- **Below-20% Red Expected Tail & Clean Card Header (`v9_burndown.js`, `v9_live_quota.js`)**: Removed the redundant red `NEAR LIMIT` badge and fault gauge icon from the `Live Quota & Burndown` title row and split each pool's dashed `Expected` projection (`splitProjPointsAt20`) at its exact interpolated `[x_20, 20]` crossing (or colored the entire tail when `<= 20%`) into pool color `>= 20%` and semantic `--status-danger` red `<= 20%` (including the `0%` exhaustion dot in both ECharts and SVG fallback).
- **Interactive Footer Pool Solo Across Both Pacers (`v9_live_quota.js`, `v9_live_quota.css`)**: Removed the top `[All | Google Pool | Partner Pool | Gemini API]` button strip, retained the slim `Actual` / `Active Avg` / `Expected` curve key + metric pill, kept all configured pool bars permanently visible in both `5-Hour` and `7-Day` footers, and turned each row into an accessible `role="button"` (`tabindex="0"`, `aria-pressed`, `Enter`/`Space`/click, focus preservation) control that solos across both Pacers while dimming unselected rows to `0.45` opacity.
- **Micro `▾` Downward Quota Ticks & Borderless Stacked Bars (`v9_quota_caret.js`, `v9_charts.js`, `web/v9/index.html`, `web/index.html`)**: Replaced the `11px` sideways `▸` caret with a `7px` downward `▾` caliper tick (`1px` card-bg halo) joined across populated bins by a `1px` dashed `0.35`-opacity thread, updated toggles to `▾ Avg Quota` and `▾ Lowest Quota`, and set `borderWidth: 0` (`borderRadius: 0` for `> 31` bins, `[1, 1, 0, 0]` for `<= 31`) in `buildStackedSeriesList` so small slices stay visible across `QTD`, `90d`, and `YTD` spans.

### Checkpoint 3.1 (v4.7.1 Polish) — UI, Span-Legend, Color Binding & Drift Filtering (`2026-12-01`)
- **Visual Precision, Topbar Breakpoint & Pacer Blending (`v9_shell.css`, `v9_quota_cards.js`, `v9_live_quota.js`, `v9_burndown.js`, `v9_billing.js`)**: Lowered the single-row topbar breakpoint to `>= 820px`; compacted KPI Tile 3 into a single multiplier-plan header pill (`2x Ultra`), unwrapped the Tile 4 `Pool Split` footer, and gated `NEAR LIMIT` at `< 20%` on active pools; removed below-card pacer status boxes, showed `"100%"` standby labels, and applied `36h` early-cycle `7-Day Pacer` slope blending; kept Billing tiers unclipped (`Google AI Plus` visible with `Current` tier pill) and aligned `Local Calibrator` selection to the active pool.
- **Span-Synchronized Legends, Deterministic Color Binding & 9-Column Tables (`v9_workload_tables.js`, `v9_quota_caret.js`, `v9_charts.js`, `v9_analytics.js`)**: Bound deterministic vendor/model family colors in `Model Workload` (`carbon`/`neon`/`hydrogen` Google Blue/Sky/Sea-Teal, `opus`/`sonnet` Partner Iris/Amethyst, retired muted slate), added a `2px` card-bg halo around `▸` Quota Carets, ordered 9 primary-first columns (`Model`, `<Span> Share · 5h/7d`, `Calls`, `Est $`, `Errors`, `Tokens`, `Guide / Delta`, `Pool`, `Rate`) with flush percentage alignment, synchronized legends to the active span with dynamic `(Hourly)`/`(Daily)`/`(Weekly)` cadence titles, enforced singular `1 active day` grammar, and omitted `+ Last 24h` and `Min–Max Range` on single-day-today spans.
- **Enabled-Only MCP Wire Footprint & Error Classification (`wire_schemas.py`, `v9_charts.js`, `error_telemetry.py`, `v9_errors_card.js`)**: Scoped MCP Wire schema discovery strictly to `mcp_config.json` plus enabled plugins in `config.json`, rendered an enabled-only Wire summary bar and collapsible single-line server table (hiding `Recent MCP Wire Calls` at `0` rows), enforced strict `auth_budget_offline` error classification without bare `"budget"` substring false positives, and styled `.v9-err-row-btn` `▸` category buttons without hyperlink underlines.
- **Sunset & Rate-Epoch Drift Filtering (`scripts/check_model_drift.py`, `model_drift.py`, `cost_ledger.py`)**: Excluded retired sunset models (`argon`, `flash_3_8`, `gpt_oss_120b`) from drift alerts and suppressed Dec 1+ lagging `$2/$10` public feed rates on `carbon` in `read_model_drift_status`.

### Checkpoint 4A (v4.8A-dev Preview) — Single-Symbol AST Slicer, Hydrogen-First Routing, Git Bounds Stamp & Schema Token Gate
- **Single-Symbol AST Slicer & `[STALE SYMBOL]` Verification (`ast_slicer.py`, `polyglot_outline.py`, `tools_workspace.py`, `relay_symbol_check.py`, `v9_relay_helpers.js`)**: Added `ast_slicer.py` to extract targeted symbol spans via `polyglot_outline(..., symbol=...)`, `ask_workspace_readonly(..., symbol=...)`, and `symbol:<path>#<sym>` URIs without loading full files, alongside AST body hashing (`body_ast_hash`) and `relay_symbol_check.py` / `v9_relay_helpers.js` `[STALE SYMBOL]` verification for Relay and handoff references.
- **Hydrogen-First Surgeon Routing & Wave Verification (`handoff_templates.py`, `agents/*.md`, `skills/agy-wave-planner/SKILL.md`)**: Standardized handoff templates, canonical agent specs, and `agy-wave-planner` on Hydrogen-first routing (`hydrogen-surgeon`) for everyday coding, reserving `neon-surgeon` for intricate SVG/ECharts and complex multi-viewport grids, and pairing mid-wave targeted single-file `pytest` runs with a single closeout full sweep via `flash-auditor`.
- **Handoff Git Bounds Stamp & 3-Line `gotchas` (`git_bounds.py`, `tools_praxis.py`, `handoff.py`)**: Added `git_bounds.py` to record `head_sha_before`, `head_sha_after`, `authored_added`, and `authored_deleted` (excluding generated `dist/`, lockfiles, and showcase exports) alongside concise 3-line `gotchas` fields on `praxis_update_handoff` and `🏁 Wave Complete`.
- **MCP Schema Token Gate & Glob-Scoped Rules (`wire_schemas.py`, `server.py`, `tools_praxis.py`, `.agents/rules/*.md`, `AGENTS.md`, `docs/FEATURE_SPEC_TEMPLATE.md`)**: Added `wire_schemas.py` live budget checks, consolidated FastMCP `initialize.instructions`, trimmed Nexus `15`-tool (`11,303B`) and Praxis `11`-tool (`6,049B`) HTTP schemas with Overwatch live wire feed telemetry, and organized repository instructions into glob-scoped `.agents/rules/*.md` rules, a condensed `AGENTS.md` (`<= 120L`), and `docs/FEATURE_SPEC_TEMPLATE.md`.

### Checkpoint 3 (v4.7.0-dev Preview) — Aligned Pacer Bars & Curves, Single Quota Caret, Single-Line Tables & Disconnect Drawer
- **Aligned 5h/7d Pacer Bars, Smooth Curves & `< 20%` Gate (`v9_live_quota.js`, `v9_burndown.js`, `v9_quota_cards.js`, `v9_shell.css`)**: Held Header Row 1 cleanly on a single row at `>= 920px`, added `MTD · Dec 1` single-day labels and singular `1 active day` copy, aligned 3-column pool status bars across `5-Hour` and `7-Day` Pacers (`Google Pool`, `Partner Pool`, `Gemini API`) without Standby/Paused/Cold Start clutter, rendered smooth `Actual` polylines with a `Now` dot only, blended `< 6h` 7d curves with active averages while suppressing mid-cycle `100%` plateaus, gated `NEAR LIMIT` at `< 20%` on active/recommended pools, consolidated inline `Limits` into Settings, and kept `Use in IDE` as plain header text.
- **Single Model Quota Caret, Single-Line Tables, Deprecated Rollup & Wire Footprint (`v9_quota_caret.js`, `v9_tables_singleline.css`, `v9_workload_tables.js`, `v9_analytics.js`, `v9_billing.js`, `v9_charts.js`, `stats_metrics.py`, `stats_recent.py`, `wire_schemas.py`)**: Added the haloed `▸` Model Quota Caret (`Avg Quota | Lowest Quota | Off`) backed by `/web/api/quota/bins`, dynamic `(Daily)`/`(Weekly)` section titles, `YTD Trim Empty Months`, `40px` single-line horizontal-scrolling tables with external legends, a `190px` caliper column, sticky `72px` right `Top Projects` actions, `deprecated`/`sunset_date` metadata on `model_usage_vs_target` powering `▸ Deprecated Models (N)`, `>cap`/`inh` pills, collapsed `▸ Inactive Tiers (N)` Billing rows, atomic `IntersectionObserver` below-the-fold hydration, and per-server `tools/list` token costs with an auto-scaled `MCP Wire Footprint` Y-axis.
- **Disconnect Detail Drawer & Studio Polish (`v9_errors_drawer.{js,css}`, `web_boot.py`, `web_routes.py`, `v9_settings.css`, `v9_state.js`, `v9_palettes.css`, `scripts/build_web_bundles.py`)**: Added the interactive native `<dialog closedby="any">` **Disconnect Detail Drawer** wired to Deadbolt-gated `GET /web/api/errors/drops` (`by_hop`, zero-waste pre-token vs. mid-stream prompt-prefix waste, recent drops, separate `canceled_interrupted`), registered Checkpoint 3 CSS/JS modules in `v9_studio_{css,js}` hashed bundles, added the `High-Contrast` `Crisp Telemetry` tag, `390px` Settings bottom clearance, 2-decimal `$150.40` / whole `$150` USD formatting, `Ultra 20x` multiplier header pill, and rolling `7d` `Pool Split` footer while keeping `__version__ = "4.4.0"` as a local `develop` checkpoint.

### Checkpoint 2 (v4.6.0-dev Preview) — Purged PWA Shell, 4 Palettes, About & Help Modal, 4-Tile KPIs & 5h/7d Pacers
- **Purged PWA Shell, Hashed `v9/dist/` Bundles & Single-Row `390px` Topbar (`web_boot.py`, `web/v9/dist/`, `manifest.webmanifest`)**: Purged legacy root CSS/JS, served content-hashed `v9/dist/*.<8-hex>.min.{js,css}` bundles with `Cache-Control: public, max-age=31536000, immutable`, added a standalone installable manifest and `< 3 KB` inline FA SVG sprite, named the third tab `Relay`, and locked a single-row `390px` icon topbar.
- **Four Color Palettes & Unified Settings (`web/v9/v9_palettes.css`, `web/v9/v9_settings.{js,css}`, `release_poller.py`, `web_boot.py`)**: Added **Quiet Maritime** (default), **Nordic Fjord**, **Editorial Jade**, and **Crisp Telemetry** palettes (`Light` / `Dark` / `Auto`, brown-free 8-color project ramp, `1px` bar seams), unified Settings with inline budget limits (`5h`/`7d`/`28d`) and explicit release-check `opt_out` toggle persistence (`github_release_cache.json` overriding static `settings.json` unless `AGY_DISABLE_GITHUB_RELEASE_CHECK` is set).
- **About & Help Modal, Four-Tile Summary Strip & 5-Hour / 7-Day Pacers (`web/v9/v9_about_modal.js`, `web/v9/v9_live_quota.js`, `web_boot.py`)**: Added the About & Help Modal (`sponsors_url`, Docs/Demo/GitHub/Contributors/Sponsors links, 1-tap upgrade, Metric Glossary), extended sub-8KB `/web/api/boot` for the zero-CLS Four-Tile Summary Strip (`Steps and Tools`, `Tokens and Cache`, `Estimated API Value` + multiplier, `Pool Split` + `90-to-10` target), and rendered `1x1` (`390px`) / `1x2` (`720px+`) 5-Hour and 7-Day Pacers (`Exp @ +5h` / `Exp @ +7d`, Solid Actual / Dotted Avg / Dashed Expected, solo/mute pills, Standby/Cold-Start/Early-Refill badges).

### Unreleased — 4.5.0 Checkpoint 1 (2026-12-01)
- **Fast Boot Summary, Gzip & Static ETag Caching (`web_boot.py`, `web_routes.py`)**: Added `< 8 KB` / `< 250 ms` non-blocking Boot Summary endpoints (`/web/api/stats/summary`, `/web/api/boot`), HTTP gzip compression for text/JSON `> 512 B`, and SHA-256 `ETag`/`304` + tiered `Cache-Control` for static assets while keeping `/web` HTML and `sw.js` `no-store`.
- **35-Day Quota History, Early-Refill Boundaries & Pacer/Bins (`quota_history.py`, `quota_burndown.py`, `ls_quota_probe.py`)**: Added `0600` `quota_history_35d.json` persistence, Early-Refill Bucket Boundary detection (`>2%` jump or `>15m` reset shift) with elapsed-hour active-pace masking, Standby/Cold-Start handling, and `/web/api/quota/pacer` + `/web/api/quota/bins` (excluded from public showcase exports).
- **6-Hour Conditional Release & Contributor Poller (`release_poller.py`, `code_health.py`, `web_boot.py`)**: Added `/web/api/release/metadata` backed by a 6-hour conditional `ETag` (`If-None-Match`) GitHub release notes and top contributors poller with sanitized output, offline `CHANGELOG.md` fallback, and opt-out support (`AGY_DISABLE_RELEASE_CHECK` / `AGY_RELEASE_CHECK_OPT_OUT`).
- **Four-Hop Stream Drop Forensics & Clean Error Counters (`stream_drops.py`, `error_telemetry.py`)**: Bumped `error_telemetry.py` to `CACHE_VERSION = 2` with 3 false-positive trap fixes (`USER_EXPLICIT`/`USER_INPUT` prompt skip, `DONE` non-error skip, stop/abort + tool failure separation into `canceled_interrupted`), plus Four-Hop stream-drop classification (`ls_or_container_restart`, `idle_stream_cliff_30_120s`, `provider_stream_reset`, `headless_launcher_cap_240s`) and pre-token vs. mid-stream prompt-prefix waste analysis.
- **Single-Pass Rework Counters & Headless/Post-Nov-30 Attribution (`telemetry_scanner.py`, `stats_aggregator.py`, `stats_recent.py`)**: Bumped `telemetry_scanner.py` to `CACHE_VERSION = 11` with 6 single-pass rework counters (`edit_ops`, `unique_files_edited`, `rework_loops`, `read_bytes`, `failed_tool_steps`, `gross_edited_lines`), headless `job-*.json` & post-Nov-30 `flash`/`pro` Google Pool 5h attribution, and repo-authoritative agent frontmatter precedence.
- **Dec 1 Carbon Rate Epoch & Sunset Alignment (`cost_ledger.py`, `model_pricing.py`, `usage_calibrator.py`, `data/cost_ledger.json`)**: Activated the Dec 1 Carbon rate-epoch boundary (`$2/$10` per 1M tokens through `2026-11-30`, `$4/$20` starting `2026-12-01`) and Nov 30 sunset alignment (`Argon 4 -> Carbon 4 / Neon 4`, `3.8 Flash -> Hydrogen 4`, `GPT-OSS 120B -> Claude Sonnet 5.5`) while preserving `__version__ = "4.4.0"`.

### Added & Improved (4.4.0)

- **Gemini API Budget & Single-Shot API Code Review (`gemini_budget.py`, `budget_web_api.py`, `cloud_review.py`, `tools_praxis.py`)**: Added `gemini_api_budget.json` (`5h` `$5` / `7d` `$20` / `28d` `$70`, `$0.25` hold, `>= $1` headroom gate, `GET`/`POST /web/api/budget`) and LAN-only `praxis_cloud_review` (`11` Praxis tools / `26` total) sending bounded `<= 120K`-token diff hunks to `Gemini 4 Hydrogen` (or `Carbon 4` on security boundaries).
- **Run Advisor & `5h`/`7d` Rolling Telemetry (`run_advisor.py`, `launcher_capability.py`, `stats_recent.py`, `handoff.py`, `retirement.py`)**: Attached deterministic `recommended_setup`, 4-line `launch_card` outputs, and `<= 36`-char reply chips across check-ins/handoffs (gating `Start Background API Run` on `>= $1` headroom and launcher `/health`), plus `last_5h`/`last_7d` rollups across models, subagents, and projects.
- **Pass B Studio UI (`v9_live_quota.{js,css}`, `v9_budget_limits.js`, `v9_caliper_bars.js`, `v9_quota_cards.js`, `v9_spark_bars.js`)**: Consolidated Row 1 into a foldable-safe three-up **Pool Split** strip (`▾ 5h` / `△ 7d`), added the unified `2x3` **Live Quota & Burndown** card with **Run Advisor** and inline **Limits** popovers, and rendered **Caliper share bars** (`▾` `5h` / `△` `7d`) across tables.
- **Docs & Release Sync (`README.md`, `docs/GUIDE.md`, `docs/WORKFLOWS.md`, `CHANGELOG.md`)**: Streamlined `README.md` with badges, Quick Navigation hub, `26`-tool/`13`-role summary, and Support block; moved ASCII telemetry samples to `docs/GUIDE.md` and updated `WF-03`, `WF-06`, and `WF-11` in `docs/WORKFLOWS.md`.
- **Wave 2 Studio Polish, Launch Card & Hands-Off Setup (`v9_live_quota.js`, `v9_analytics.js`, `v9_caliper_bars.js`, `v9_errors_card.js`, `gemini_budget.py`, `run_advisor.py`, `handoff_templates.py`, `tools_praxis.py`)**: Locked `36px` topbar controls, two-up Row 1, graph-only `2x3` Live Quota with real API Budget burndown graphs, gray dashed `prev -> now` carets, `ERRORS` column, **Model & Connection Errors** card, composer-matched Launch Card with pool-labeled `Remote Launch (Uses Gemini Pool|API)`, Main Agent direct lifecycle, read-only `praxis_cloud_review`, Hands-Off Antigravity IDE Setup docs, and a four-pillar `1280x640` social preview.

## [4.3.0] — 2026-11-28

Rolls up pull requests 4 through 6 and Steps 1 through 5B on `develop`.

### Added & Improved
- **Relay Room & Cross-Project Notes (`src/agy_nexus/{relay_store,relay_schema,relay_web_api,praxis_relay,tools_relay,lane_guard}.py`, `web/v9/{v9_relay,v9_relay_helpers}.js`, `web/v9/v9_relay.css`)**:
  - Added the Relay tab and `list_relay_headers`, `read_relay_messages`, `mark_relay_status`, `post_relay_message` (remote) plus `praxis_read_relay`, `praxis_mark_relay`, `praxis_post_relay` (IDE), growing the tool inventory to `25` (`15` remote + `10` Praxis). Broadcasts to `@all` or `@oaw` collapse to a single recipient-count line with click-to-inspect read receipts, message bodies keep numbered lists, and project status cards dim after four idle hours.
- **Praxis Review Bundles & Expanded Outliners (`src/agy_nexus/{praxis_review_bundle,polyglot_extra_outliners}.py`)**:
  - Added `praxis_review_bundle` (diff plus enclosing symbol spans for shell-free reviewers) and TOML, PowerShell, C/C++, and JS/TS namespace outlining.
- **Quota & Resets, Convergence Burndown & Notices (`src/agy_nexus/{quota_burndown,usage_calibrator,ls_quota_probe}.py`, `web/v9/{v9_burndown,v9_quota_cards,v9_catalog_banner}.js`)**:
  - Always shows four symmetric quota bars, plots a Dual-Pool Convergence Burndown with tethered carets, fixes weekly items being misread as 5-hour series, moves alerts into a topbar bell popover with clear model-sunset notices, and adds instant passphrase unlock.
- **Installable Helper Commands (`src/agy_nexus/cli_entrypoints.py`, `pyproject.toml`)**:
  - `pip install` now provides `agy-visual-matrix` (headless light/dark capture across `390px`/`860px`/`1440px`) and `agy-check-digest` (runs a test or lint command and prints a `<= 1500`-byte digest) alongside `agy-nexus-mcp`. `scripts/visual_matrix.py` and `scripts/bounded_check.py` remain as thin wrappers.
- **Partner-Aware Handoff Lifecycle (`src/agy_nexus/{handoff_templates,handoff}.py`)**:
  - When Google weekly quota enters conservation (`SHIFT_PARTNER`) or the handoff targets `claude-specialist` / `claude-sentinel`, the generated lifecycle lists inherited Partner-pool roles and Flash surgeons instead of Google Pro surgeons.
- **Phone Relay Layout (`web/v9/{v9_shell,v9_relay}.css`, `web/v9/v9_relay_helpers.js`)**:
  - Below `640px` the project status cards collapse behind a single summary toggle and the notice bell stays on the first top-bar row.
- **Docs, README & Proxy Guidance (`README.md`, `docs/*.md`)**:
  - Restored the full `25`-tool tables, `13`-role roster, repository map, and comparison table in the README, and removed internal jargon.
  - The Nginx Proxy Manager snippet no longer repeats `proxy_http_version` and `proxy_set_header Connection` (NPM adds them when Websockets Support is `ON`; repeating them marked the host Offline), allows `/web/icon.svg` for gallery tab icons, and recommends a separate `agy-mcp` Overwatch app host plus staged IDE kickoff (headless resume off) as the safe default.

### Efficiency & Quota Impact (user-observed, local usage calibration)

Quota savings come from keeping scouting, mechanical edits, and screenshot checks on Flash-tier helpers and from running one bounded visual-matrix pass instead of repeated screenshot loops in the main chat. The figures below are a **user-observed workstation measurement**, not provider formulas: one isolated UI matrix run dropped from about `$8.95` to about `$0.35` of advertised Standard API value, which is roughly `S = 6.0%` of an AI Pro (`1x`) weekly allowance. That figure is scaled across the published plan multipliers (AI Pro `1x`, Ultra `5x`, Ultra `20x`).

| Plan | Published Multiplier | Weekly Quota Saved per Matrix Run | Across a 10-Run Week |
| :--- | :---: | :--- | :--- |
| AI Pro | `1x` | `~6.0%` | `~60%` |
| Ultra | `5x` | `~1.2%` | `~12%` |
| Ultra | `20x` | `~0.3%` | `~3.0%` |

Your own savings will vary with run size and plan; the local usage calibrator in `/web` shows your figure.

### Fixed
- **NPM Offline Host**: Removed the duplicate HTTP version and connection header lines from the documented Advanced snippet.

### Changed
- Bumped package, MCP Registry (`server.json`, `ghcr.io/frankxlt/agy-nexus-mcp:4.3.0`), and PWA cache metadata to `4.3.0`.

## [4.2.0] — 2026-11-26

### Added & Improved
- **Three-Route Public Project Site & Static Demo Navigation (`web/site/`, `scripts/{build_github_showcase.py,site_docs_builder.py}`, `web/v9/{v9_state.js,v9_shell.css}`)**:
  - Built the three-route public project site (`./`, `./demo/`, `./docs/`) featuring the **Open Agentic Workbench Portfolio Header Switcher** across sibling projects and added the `#v9ShowcaseBar` return-navigation bar on the static demo route.
- **Plain-Language Docs & `README.md` Overhaul (`README.md`, `docs/GUIDE.md`, `docs/HOW_IT_IS_BUILT.md`)**:
  - Rewrote primary project documentation in plain language covering **Two-Doorway Setup**, **Thirty-Minute Passphrase Lock**, **Quota & Resets Percentage Left**, and **Model Routing Check**, backed by focused user (`docs/GUIDE.md`) and architecture (`docs/HOW_IT_IS_BUILT.md`) guides.
- **Discoverability, Social Card & `4.2.0` Release Parity (`docs/assets/social-preview.png`, `pyproject.toml`, `server.json`, `.github/workflows/publish-mcp.yml`, `src/agy_nexus/__init__.py`, `web/sw.js`)**:
  - Added a `1280x640` Quiet UI social preview card alongside 14 curated discoverability topics and synced `4.2.0` package, MCP Registry (`server.json`), OCI/GHCR (`:4.2.0`), and PWA/SW (`agy-nexus-v4.2.0`) metadata parity.

## [4.1.0] — 2026-11-25

### Added & Improved
- **13-Role Dual-Pool Agent Sync & `carbon-sentinel` (`agents/*.md`, `agents/README.md`, `AGENTS.md`, `README.md`, `.github/workflows/{ci,publish-mcp}.yml`, `tests/test_v408_ghcr_stdio_and_registry.py`)**:
  - Synced all 13 global agent definitions (`13/13` `scripts/sync_agents.py --check` parity), adding [`agents/carbon-sentinel.md`](agents/carbon-sentinel.md) for Tab 1 Mode A Intra-Google Dual-Review (`model: inherit` on Gemini 4 Carbon at `0%` Partner usage), `inheritMcp: true` across role definitions, and strictly shell-free read-only sentinels (`argon-sentinel`, `carbon-sentinel`, `claude-sentinel`).
- **Thin-Coordinator Multi-Surgeon Handoffs (`src/agy_nexus/handoff_templates.py`, `src/agy_nexus/target_resolver.py`)**:
  - Enforced the `< 250`-step Main-Chat coordinator ceiling and 12-role Canonical Subagent Allowlist (`flash-scout`, `argon-architect`, `flash-surgeon`, `hydrogen-surgeon`, `neon-surgeon`, `argon-surgeon`, `flash-auditor`, `argon-sentinel`, `carbon-sentinel`, `claude-specialist`, `claude-sentinel`, `pool-failover`), delegating multi-file edits to `1–2` owned files per surgeon and prohibiting ad-hoc task-prefixed roles or `"research"`/`"self"` fallbacks.
- **Card 4 `Quota & Resets` (% Remaining) & Terminology Scrub (`web/v9/{v9_quota_cards.js,v9_quota_cards.css,v9_analytics.js}`, `src/agy_nexus/{ascii_rich,ascii_default,telemetry_scanner,tools_ops}.py`, `scripts/build_github_showcase.py`, `skills/agy-nexus-stats/SKILL.md`)**:
  - Replaced Card 4 with Option 1 **`Quota & Resets`**, rendering one `5px` semantic `<progress>` bar per active quota window filled to **`% remaining`** (`100%` down to `0%`) with `OK` (`>= 25%` left), `LOW LEFT` (`10%–24.9%`), `NEAR LIMIT` (`< 10%` or cooldown), `STALE`, and `IDE OFFLINE` pills, `!isCooldown` standby guard, 1-line Partner standby footer auto-expanding below `99.95%`, `<= 479px` compact labels, `@media (forced-colors: active)` support, `NaN`/string bounds guards, and full removal of legacy pacing and burn-temperature wording across UI, ASCII rigs, telemetry, docs, and showcase data.
- **Collapsible `Unregistered / Ad-hoc` Subagent Rollup (`src/agy_nexus/{stats_metrics,stats_aggregator}.py`, `web/v9/{v9_analytics.js,v9_tables_and_rail.css}`)**:
  - Tagged every row in `subagent_list` with `is_registered: bool` against canonical definitions (`agents/*.md`) and grouped historical or ad-hoc roles in `#v9SubagentTableBody` under a single collapsible `Unregistered / Ad-hoc (N roles)` `<button aria-expanded>` summary row with keyboard focus restoration.
- **Release Packaging, Ignore Hygiene & Showcase (`pyproject.toml`, `server.json`, `.gitignore`, `.dockerignore`, `web/`, `docs/WORKFLOWS.md`, `tests/test_v410_wave1_quota_resets_and_rollup.py`)**:
  - Ignored `.serena/` workspace metadata, bumped package/MCP Registry/GHCR (`:4.1.0`) and PWA/SW (`agy-nexus-v4.1.0`) metadata, and refreshed depersonalized `web/demo_snapshot.js` + `README.md` (`0` leaks).

### Fixed
- **Post-Unlock & Layout-Change Blank ECharts Daily Charts (`web/v9/{v9_charts.js,v9_app.js}`)**:
  - Deferred `echarts.init()` on `0x0` hidden hosts, reconciled stale chart widths via `ResizeObserver`, and added `syncChartsOnLayout()` across unlock, `Analytics`/`Workspace` switches, and viewport/rail resizes.
- **Tablet `900px–1024px` `PER-RUN` Whisker Overlap (`web/v9/{v9_spark_bars.js,v9_tables_and_rail.css}`)**:
  - Stacked the `PER-RUN` range track and `avg · max` readout cleanly below `1099px` with `5px` horizontal clearance and clamped near-`100%` whisker bar percentages.

## [4.0.9] — 2026-11-25

### Added & Improved
- **Wave 5.2 `develop` Pool Split & Usage Bars KPI Redesign (`web/v9/{v9_quota_cards.js,v9_quota_cards.css,v9_analytics.js,v9_shell.css,v9_demo_adapter.js}`, `model_pricing.py`, `ls_quota_probe.py`, `telemetry_scanner.py`, `ascii_rich.py`, `scripts/build_github_showcase.py`)**:
  - Replaced the duplicate-percentage per-pool KPI cards with **Card 3 (`Pool Split`)**—separating routing strategy (`Target 90/10` on `ultra-20x`, `Target 75/25` on `ultra-5x` computed dynamically from active catalog `target_pct`), single-line **Gemini** vs. **Partner** split reactive across window and `[Steps | Tokens | $ Cost]`, trailing `24h` split context, opposing cobalt-blue/violet dual-fill bar with `2px` center gap + `│`/`▾` target guide, and compact `Carbon 4 · ultra-20x · 429s: 0` footer—and **Card 4 (`Dual-Pool Usage & Reset Bars`)** with paired two-line clock-elapsed vs. quota-used rows (`2px` slate clock bar + `2px` gap + `4px` semantic `<progress>` bar with `STALE`/`IDE OFFLINE` status indicators), localized clock/usage hover tooltips, and Compact Partner Standby that auto-expands whenever Partner `5h` or `Weekly` usage > `0%`.
  - Extended `model_pricing.get_pool_target_split`, `telemetry_scanner.get_live_quota_and_pool_status` (`tier_target_split`), `ls_quota_probe._normalize_bucket` (`window_seconds`, `elapsed_pct`), and `76`-col `ascii_rich._format_rich_quota_lines` (`POOL SPLIT & USAGE BARS`, split `render_ascii_rich <= 100L`) alongside mobile `<= 479px` single-line responsiveness, `@media (forced-colors: active)` support, showcase sync, and Wave 5.2 unit/DOM regression suites.
- **Wave 5.1 `develop` 3px Heatmap Gutters, Larger Integer Cells & Centered 1px Zigzag Divider (`web/v9/{v9_heatmap.js,v9_analytics.css,v9_app.js}`, `docs/WORKFLOWS.md`, `tests/`)**:
  - Tightened heatmap inter-cell spacing to a uniform `3px` gutter across desktop, unfolded tablet, and mobile viewports (`reclaiming 104px` across 53 weeks) and raised the square cell ceiling to `16px` (`16px` on `1440px`, `12px` on `900px` unfolded, `10px` on `390px` `26w` via fixed `.v9-card:has(#v9HeatHost)` mobile padding) with exact vertical centering on `Mon–Sun` labels and aligned `<= 639px` resize breakpoint parity in `v9_app.js`.
  - Refined `.v9-heat-divider-path` to a `1px` crisp SVG line (`stroke-width: 1; stroke-linecap: butt; stroke-linejoin: miter`) snapped to exact `.5` half-pixel gutter midpoints (`1px` clear gap · `1px` divider · `1px` clear gap) stopping flush before hidden `.is-future` cells, with inward `outline-offset: -2px` under `forced-colors: active`.
- **Wave 5 `develop` Option B SVG Heatmap & Live Antigravity Quota Bridge (`ls_quota_probe.py`, `scripts/sync_host_quota.py`, `telemetry_scanner.py`, `stats_metrics.py`, `stats.py`, `ascii_rich.py`, `ascii_models.py`, `scripts/check_model_drift.py`, `web/v9/{v9_heatmap.js,v9_analytics.css,v9_shell.css,v9_analytics.js,v9_demo_adapter.js}`, `scripts/build_github_showcase.py`)**:
  - Replaced stretched `1fr` heatmap columns and CSS pseudo-element hairlines with exact integer-pixel square tracks (`12px` desktop cap, `10px` at `900px`, `9px` at `390px` `26w`) paired with `5px` (`4px` mobile) gutters, a single continuous rounded-join `<svg class="v9-heat-divider-svg">` stepped month path clipping before hidden `.is-future` days, high-contrast `--v9-heat-divider` tokens across all 4 themes + `forced-colors`, inward `2px` `.is-selected` highlight (`inset`), and Monday-anchored `Dec..Nov` headers positioned cleanly to the right of each divider.
  - Added `src/agy_nexus/ls_quota_probe.py` supporting both self-signed HTTPS and HTTP loopback `127.0.0.1` Connect-RPC calls (`RetrieveUserQuotaSummary` + `GetUserStatus`), filtering untouched `100%` rolling reset timers (`remainingFraction >= 0.9999`), redacting all credentials/emails/PII, and writing `0600` `${AGY_BG_DIR}/live_quota_snapshot.json` via `scripts/sync_host_quota.py` (`agy-quota-sync.timer` every 60s on host) so `ag-bridge-mcp`, `ascii_models.py`, `check_model_drift.py`, and `telemetry_scanner.py` reflect live `LS Live: YES` + `5h`/`Weekly` quota and clean offline fallback.
  - Added per-pool `burn_5h` / `burn_7d` telemetry (`stats_metrics.py`, `stats.py`), upgraded **Google 20x Pool** and **Partner Pool** `/web` KPI cards (`v9_analytics.js`) and `76`-col `render_ascii_rich` (`ascii_rich.py`) to lead with `% Quota Used` (`% left`), `5h` + `Weekly` reset countdowns/clocks, and active-window burn, and synced synthetic relative-offset demo buckets into `build_github_showcase.py`, `export_depersonalized_showcase.py`, and `v9_demo_adapter.js`.
- **Wave 4 `develop` Pricing Soak, `16 MiB` Feed Cap, Token Floor & Node 24 Workflow Actions (`catalog_sync.py`, `scripts/catalog_sync.py`, `tools_ops.py`, `web/v9/v9_catalog_banner.js`, `.github/workflows/{ci,catalog-sync,publish-mcp}.yml`)**:
  - Raised the upstream `models.dev` feed parse cap in `scripts/catalog_sync.py` to `16 MiB` (`16 * 1024 * 1024` bytes) while keeping stored `model_catalog.json`, `cost_ledger.json`, and `catalog_override.json` `<= 256 KB`, and guarded `apply_numeric_feed_updates` so lower feed limits never downgrade higher curated `public_api` context/output token ceilings (`262,144` on Carbon/Neon/Hydrogen) while still recording verified USD/1M rate deltas as dated `rate_epochs`.
  - Added strict `{"main", "develop"}` upstream branch resolution (`AGY_CATALOG_BRANCH` -> local `develop` checkout -> fail-closed `"main"`) in `catalog_sync.py`, exposed `upstream_branch` in `/web/api/catalog/status` and `tools_ops._collect_runtime_model_audit`, invalidated stale branch caches automatically, updated `v9_catalog_banner.js` branch labeling, and made `.github/workflows/catalog-sync.yml` branch-aware (`bot/catalog-sync-develop` -> `develop` vs `bot/catalog-sync` -> `main`, scoped `develop` push trigger, and branch-isolated concurrency).
  - Upgraded all deprecated Node 20 GitHub Actions across `ci.yml`, `catalog-sync.yml`, and `publish-mcp.yml` to verified Node 24 tags (`actions/checkout@v6`, `actions/setup-python@v6`, `actions/setup-node@v6` `node-version: "24"`, `docker/setup-qemu-action@v4`, `docker/setup-buildx-action@v4`, `docker/login-action@v4`, `docker/build-push-action@v7`), enabled GitHub Actions PR approval permissions (`can_approve_pull_request_reviews: true`), and synced `.github/README.md`, `src/agy_nexus/data/README.md`, `CONTRIBUTING.md`, and `docs/WORKFLOWS.md`.
- **Wave 3 Anti-Injection Schema Validator, Path-Locked Catalog Bot & Process READMEs (`.github/README.md`, `src/agy_nexus/data/README.md`, `src/agy_nexus/data/schemas/*.schema.json`, `src/agy_nexus/catalog_validator.py`, `catalog_sync.py`, `.github/workflows/{ci,catalog-sync}.yml`)**:
  - Added Draft 2020-12 JSON Schemas (`model_catalog.schema.json`, `cost_ledger.schema.json`) with `"additionalProperties": false` and integer/regex bounds alongside zero-dependency pure-Python `catalog_validator.py` (`<= 256 KB` payload cap, `NaN`/`Infinity`/duplicate-key rejection, `https://`-only vendor host allowlist + anti-SSRF guard, anti-XSS/bidi/control/Markdown-injection checks) wired into `catalog_sync.py` (`load_active_override_pair`, `get_catalog_sync_status`, `accept_catalog_override`), `load_model_catalog` fallback-on-corrupt-override, `scripts/catalog_sync.py --validate-strict`, `ci.yml` (`verify`), and `catalog-sync.yml` (`git diff --name-only` path allowlist gate restricting bot PRs strictly to `model_catalog.json`, `cost_ledger.json`, and `docs/PRICING_HISTORY.md`), plus co-located contributor guides in `.github/README.md`, `.github/PULL_REQUEST_TEMPLATE.md`, and `src/agy_nexus/data/README.md`.
- **Two-File Price Book Ground Truth, 1-Click `/web` Update Banner & `catalog_override.json` (`src/agy_nexus/data/model_catalog.json`, `src/agy_nexus/data/cost_ledger.json`, `src/agy_nexus/catalog_sync.py`, `src/agy_nexus/catalog_report.py`, `src/agy_nexus/model_pricing.py`, `src/agy_nexus/web_routes.py`, `web/v9/v9_catalog_banner.*`, `docs/PRICING_HISTORY.md`)**:
  - Added monotonic `catalog_revision` + `updated_at` to `model_catalog.json` and partitioned each model cleanly into `public_api` vs. locked `antigravity_ide` (`placeholders`, `tier_placeholders`, IDE `context_window` / `max_output_tokens`, `pool_key`, `target_pct`), while extracting effective-dated `rate_epochs` with `source_url` and `verified_at` into repo-tracked `src/agy_nexus/data/cost_ledger.json` and deterministic `docs/PRICING_HISTORY.md` rendering (`scripts/catalog_sync.py --render-docs`).
  - Added 24h fail-open upstream check against protected `main`, git-checkout SHA-256 edit detection, calm `/web` disclosure banner (`Price Book rev <N> available`, native `<dialog id="v9CatalogDiffDialog">` diff preview, `[Accept Update]` writing atomically `0600` to `${AGY_DATA_DIR}/catalog_override.json` strictly behind passphrase auth `/web/api/catalog/{status,accept,reset}`, `[Reset Override]`, auto-retirement when repo catches up, and static showcase suppression).
- **Intended-vs.-Actual Subagent Adjudication & Unmapped `M*` Barcode Alert (`telemetry_scanner.py`, `stats_series.py`, `stats_aggregator.py`, `stats_metrics.py`, `stats.py`, `tools_ops.py`, `web/v9/v9_analytics.js`)**:
  - Fixed `resolve_subagent_model()` so `model: inherit` subagents (`claude-sentinel`, `claude-specialist`) inherit parent main-chat model execution instead of role-name guessing, bumped `CACHE_VERSION = 9` to retain explicit transcript model receipts alongside unrecognized raw model codes (`unmapped_models`), and surfaced Intended-vs.-Actual pills (`Intended: Sonnet 5.5 · Ran: 84% Carbon 4 (inherited)`) across `list_models_and_agents`, `stats`, and `390px`/`900px`/`1440px` `/web` Subagent Workload rows—plus 1-click GitHub Issue reporting for unmapped `M*` barcodes.
- **Wave 1 Heatmap Precision, Grayscale Contrast Boost & Automated Bot/CI PR Workflows (`web/v9/v9_heatmap.js`, `web/v9/v9_shell.css`, `web/v9/v9_analytics.css`, `.github/workflows/ci.yml`, `.github/workflows/catalog-sync.yml`, `CONTRIBUTING.md`)**:
  - Shipped matched-lightness `--v9-heat-out-1..4` out-of-window grayscale tokens boosted `8–10%` further from `--v9-heat-out-0` across all 4 themes (`Pure White`, `Warm Paper`, `Dark Paper`, `Obsidian`), `1px` stepped calendar month dividers, thin soft-red `.is-selected` ring with metric-pinned keyboard navigation, protected-`main` `ci.yml` (`verify` check), and weekly fail-closed `bot/catalog-sync` PR automation (`scripts/catalog_sync.py`).

## [4.0.8] — 2026-11-24

### Added & Improved
- **Public GHCR OCI Container & `--stdio` Transport Mode (`Dockerfile`, `.dockerignore`, `src/agy_nexus/server.py`, `src/agy_nexus/config.py`, `src/agy_nexus/hygiene.py`, `ascii_models.py`, `stats_aggregator.py`, `middleware.py`, `code_health.py`)**:
  - Added slim `python:3.12-slim` `Dockerfile` (`git`, `grep`, `pip install --no-cache-dir .`, `EXPOSE 8765`, `ENTRYPOINT ["agy-nexus-mcp"]`, `io.modelcontextprotocol.server.name="io.github.FrankXLT/agy-nexus-mcp"`, `org.opencontainers.image.source`) and `.dockerignore` excluding `.git`, `.venv`, caches, `.env*`, and `*secrets*`.
  - Implemented `--stdio` transport in `server.py` (`_offload_sync_mcp_tools(mcp)` + `mcp.run(transport="stdio", show_banner=False)`), bypassing HTTP-only `PATH_SECRET` checks and unset `PASS_HASH` exits with zero `stdout` banner noise and diagnostics strictly on `sys.stderr`, while hardening `verify_passphrase` / `is_unlocked` to reject empty or non-64-hex `PASS_HASH` values fail-closed.
  - Added `resolve_package_resource_dir` / `resolve_package_root` in `hygiene.py` so non-editable wheel and container installs resolve `agents/` and `web/` seamlessly, plus CI clean-`HOME` resilience across `tools_workspace.py`, `workspace.py`, and `selftest_runner.py`.
- **Official MCP Registry (`2025-12-11`) & Zero-Secret GitHub OIDC Workflow (`server.json`, `.github/workflows/publish-mcp.yml`, `pyproject.toml`, `README.md`)**:
  - Added schema-validated `server.json` (`io.github.FrankXLT/agy-nexus-mcp`, `< 100`-char description, `ghcr.io/frankxlt/agy-nexus-mcp:4.0.8` OCI `stdio` package with `--stdio` and optional secret `PASS_HASH`).
  - Added `.github/workflows/publish-mcp.yml` triggered on `push` (`v*` tags) and `workflow_dispatch` (`release_tag`), running `pytest`, `--self-test` runners, `--stdio` container smoke test, multi-arch GHCR push (`:version` + `:latest`), Sigstore `cosign` (`v4.1.2`) verification of `mcp-publisher` (`v1.8.1`), `jq` sync, `validate`, `login github-oidc`, and `publish`.
  - Added `<!-- mcp-name: io.github.FrankXLT/agy-nexus-mcp -->` + GHCR `--stdio` usage and updated stale `v4.0.6` headings to `v4.0.8` in `README.md`, added `[project.urls]` in `pyproject.toml`, and synced all 12 `agents/*.md` files (`12/12 SYNCED`).
- **Workflow Baseline, Tests & PWA Sync (`docs/WORKFLOWS.md`, `docs/DEPLOYMENT.md`, `web/`, `tests/test_v408_ghcr_stdio_and_registry.py`)**:
  - Added `Workflow 7: WF-07 — Public GHCR Container, Stdio Mode & MCP Registry OIDC Publishing` and Common Terms (`GHCR OCI Package`, `MCP Registry Manifest`, `Stdio Container Mode`) to `docs/WORKFLOWS.md`, bumped `4.0.8` (`agy-nexus-v4.0.8`), and verified full `pytest` + `--self-test` + Docker `--stdio` smoke suite.

## [4.0.7] — 2026-11-23

### Added & Improved
- **4-Gate `WF-XX` & Common Terms Workflow Engine (`docs/WORKFLOWS.md`, `workflow_baseline.py`, `workflow_gate.py`, `handoff.py`, `tools_praxis.py`, `tools_session.py`, `virtual_uris.py`, `config.py`)**:
  - Added a `Common Terms Glossary` and explicit `WF-01..WF-06` flow headings in `docs/WORKFLOWS.md` without banned terminology, and upgraded `discover_project_workflows` + `format_workflow_baseline_for_wire` so `load_session_into_gemini` and `workflow:baseline` always return `workflow_status` (`READY` vs `MISSING_BASELINE`), the complete `WF-01..WF-NN` index, and `Common Terms` within `< 20 KB` wire caps.
  - Added `workflow_ids`, `workflow_delta`, and `user_terms` parameters to `send_handoff_and_resume`, enforced all 4 plain-language workflow pre-flight gates (`NEEDS_WORKFLOW_SPEC`, `WORKFLOW_BOOTSTRAP_REQUIRED`, `HANDOFF_REJECTED_PLAIN_LANGUAGE` + `WF-XX` binding checks) while preventing `allow_chained_publish=True` from bypassing non-closeout checks, and auto-injected matched `WF-XX` sections + `Common Terms` into `scratch/gemini_research_handoff.md`.
  - Persisted `workflow_ids`, `workflow_delta`, and `docs/WORKFLOWS.md` baseline fingerprints onto staged tickets (`handoff_queue.py`) and gated `praxis_update_handoff(status="COMPLETED")` with `WORKFLOW_DOC_NOT_UPDATED` whenever `docs/WORKFLOWS.md` is left untouched on `bootstrap` / `add_new` / `update_existing` tickets.
- **Thicker Mobile/Tablet Topbar, Hourly Error-Bar Legend & Dedicated Table Legends (`web/v9/`)**:
  - Upgraded `< 680px` folded topbar ergonomics in `v9_shell.css` (`40px` Row 1 targets with `>= 40px` menu button / `18px` icon / `13px` tabs; `36px` Row 2 buttons with `>= 36px` `<`/`>` steppers; `6px` row gap; `8px 12px` padding; `0` horizontal overflow at `390px`) and expanded `680px–1099px` tablet topbar to `56px` with `36px` controls.
  - Fixed `buildCadenceWhiskerOption` (`v9_billing.js`) ECharts legend icons and `itemStyle.color` to match Teal `Min–Max Range` I-beams, Blue `Active Avg` horizontal tick/dash, and Purple `Last 24h` circles across all 4 themes.
  - Added reactive `V9.SparkBars.renderTableLegend(kind, metric)` `.v9-table-legend` swatch bars directly above Model Workload, Subagent Workload, Top Projects, and Project Sessions tables (`v9_spark_bars.js`, `v9_tables_and_rail.css`, `v9_analytics.js`, `v9_project_view.js`, `index.html`), clarified Subagent per-run text as `<avg> avg · <max> max`, and cleaned chart header subtitles.
- **Opt-In Gemini Linux VM Screenshot Audit (`config.py`, `media.py`, `retirement.py`, `tools_session.py`, `tools_media.py`, `docs/DEPLOYMENT.md`)**:
  - Added Rule 6 (`OPT-IN GEMINI VM VISUAL AUDIT`) in `mcp.instructions` and `VISUAL_INSPECTION_HINT` across `load_session_into_gemini` and `inspect_visual_artifacts` so Gemini always presents clickable 7-day `signed_url` links at zero extra token cost first and prompts via `<ElicitationsGroup>` (`Have Gemini audit screenshots in VM (uses extra tokens)`) before pulling images with the `Google-Agent` User-Agent.
  - Updated `docs/DEPLOYMENT.md` (Section 4 Step 2.3) and `docs/WORKFLOWS.md` (`WF-04`) to permit trailing query strings (`(\?.*)?`) on `/web/media/` for Gemini mobile `?hl=en-US` links over split-DNS.
- **Docs, Tests & PWA Sync**: Bumped `4.0.7` (`agy-nexus-v4.0.7`), added `tests/test_v407_workflow_gates_and_mobile_legends.py`, updated `test_v404` & version parity tests, and refreshed showcase snapshots, `docs/assets/*.png`, and verified responsive visuals (`390x844`, `820x1080`, `900x1000`, `1440x900`).

## [4.0.6] — 2026-11-23

### Added & Improved
- **Enforce `@Agy Nexus Mcp` 1-Tap `<FollowUp>` / `<ElicitationsGroup>` Reply Chips Across All Tools & Lifecycles**:
  - Added `REPLY_PROMPT_GUIDANCE` in `src/agy_nexus/config.py`, upgraded `FastMCP` Rule 5 with explicit `<FollowUp label="..." query="@Agy Nexus Mcp ..." />` and `<ElicitationsGroup>` XML syntax + required `@Agy Nexus Mcp ` prefix and exact `conversation_id` / `handoff_id` / `project_name` embedding, and updated `LOCKED_RESPONSE` with next-turn `@Agy Nexus Mcp` guidance.
  - Upgraded `build_suggested_actions()` (`src/agy_nexus/retirement.py`) to accept `handoff_id`, support the `retired` state (prioritized before `step_count >= 900`), prefix all `options` and `query` attributes with `@Agy Nexus Mcp `, embed `conv_id`/`handoff_id`/`target`, and emit `html.escape(..., quote=True)` `followup_xml` strings.
  - Wired `handoff_id=hid` and `REPLY_PROMPT_GUIDANCE` into `src/agy_nexus/handoff.py`, attached lifecycle `suggested_actions` inside `load_session_into_gemini` (`tools_session.py`), and appended `REPLY_PROMPT_GUIDANCE` across `unlock_sessions`, `list_saved_sessions`, `ask_workspace_readonly`, `inspect_git_diff`, `inspect_visual_artifacts`, `get_session_tree`, `list_models_and_agents`, and `manage_background_run`.
- **Docs, Tests & PWA Sync**: Preserved Workflows 1–6 and documented 1-tap reply-chip guidance in `docs/WORKFLOWS.md` (`v4.0.6`), bumped PWA/SW (`agy-nexus-v4.0.6`), added `tests/test_v406_reply_prompt_guidance.py`, and refreshed `demo_snapshot.js` + `README.md`.

## [4.0.5] — 2026-11-23

### Fixed
- **Workspace Gallery `All` (`Select All`) Scoped Strictly to Session Captures (`web/v9/v9_gallery.js`)**:
  - Tracked `currentSessionItems` separately from `currentVisualItems` so clicking **`All`** (`#v9GalAllBtn`) selects only active session captures (`sessionCaps`) and never silently selects collapsed **`Shared Repo Assets`** (`#v9RepoAssetsDrawer`) or inflates `"N selected"` / `PNGs` / `Contact Sheet` / `Download ZIP` exports.
  - Updated `#v9GalAllBtn` label & disabled logic so selecting all session captures immediately flips the button to **`Clear`**, and a `0`-capture session disables **`All`** unless clearing manually selected repo assets.
  - Isolated `Shift+Click` (`handleShiftSelect`) and drag/touch gestures (`bindGalleryGestures`) strictly per grid (`#v9GalGrid` vs `#v9RepoAssetsGrid`) so selection ranges never cross between session captures and shared repo assets.
- **Docs, Tests & PWA Sync**: Updated Workflow 4 & Workflow 6 (`CACHE_NAME = "agy-nexus-v4.0.5"`, `?v=4.0.5`) in `docs/WORKFLOWS.md`, added Node VM & API regression tests (`tests/test_v405_gallery_select_all_scope.py`), and refreshed `demo_snapshot.js`, `README.md`, and `build/gh-pages/` (`0` leaks).

## [4.0.4] — 2026-11-23

### Option A Hybrid Range Whiskers & Target/Seam Caret Bars + Subagent Step-Cap Alerts
- **Per-Run Outlier, Active-Day Range & Trailing 24h Backend Telemetry (`src/agy_nexus/stats_metrics.py`, `cost_ledger.py`, `stats_aggregator.py`, `stats_series.py`, `project_stats.py`, `stats.py`)**:
  - Computed exact active-day `min_daily_*`, `avg_daily_*`, `max_daily_*` (`Steps`, `Tokens`, `$ Cost`) and trailing 24-hour (`last_24h_*` + `has_last_24h`) activity across live and archived ledgers (`l24_slots`), plus session `is_retired` status from `RETIRED.json`.
  - Added per-run subagent distributions (`min_steps_per_run`, `avg_steps_per_run`, `max_steps_per_run`, `min/avg/max_tokens_per_run`, `min/avg/max_cost_per_run`, `last_run_*`, `over_120_runs`) and 24h model `last_24h_steps`/`tokens`/`cost_usd` metrics.
- **Hybrid Range Whiskers & Target/Seam Caret Bars (`web/v9/v9_spark_bars.js`, `v9_tables_and_rail.css`, `v9_analytics.js`, `v9_project_view.js`, `v9_demo_adapter.js`)**:
  - **`Top Projects (Daily)`**: Active-Day Range Whisker (`Min..Peak Day` stem, `│` crossbar at `Active-Day Avg`, `●` dot at `Last 24h` — hollow muted dot when idle in an active window, omitted in closed windows) scaled to highest table peak, reactive to `[Steps | Tokens | $ Cost]`, and sortable via `V9.TableSort`.
  - **`Subagent Workload`**: Per-Run Outlier Whisker (`Min/run..Max/run`, `│` at `Avg/run`, `●` at `Latest Run` / `Last 24h`) with amber `2.5x` burn outlier badges and fault `>120` step-cap warnings when runs exceed `120` steps (`max_steps_per_run > 120` / `over_120_runs > 0`).
  - **`Model Workload`**: Target Guide `│` + `Last 24h ▾` Caret Bar with reactive `Actual %` & `Guide / Delta` across `Steps`, `Tokens`, and `$ Cost`.
  - **`Project Sessions (Daily)`**: `320│ / 700▾` Context-Seam Caret Bar in `Steps` mode (highlighting `500+` warning / `700+` rollover alert on unretired sessions vs. muted `RET` on `RETIRED` sessions) and `Project Avg │ + Last 24h ▾` burn bar in `Tokens` / `$ Cost` modes.
- **Packaging, PWA & Docs**: Registered `v9_spark_bars.js` in `PWA_ASSETS` (`src/agy_nexus/web_routes.py`), `web/sw.js` (`CACHE_NAME = "agy-nexus-v4.0.4"`, `?v=4.0.4`), updated Workflow 6 in `docs/WORKFLOWS.md`, refreshed `demo_snapshot.js`, `README.md`, `docs/assets/`, and `build/gh-pages/` (`0` leaks).

## [4.0.3] — 2026-11-23

### Added
- **Multi-Column Sortable Analytics Tables & `Age` Column (`web/v9/v9_table_sort.js`, `web/v9/v9_tables_and_rail.css`, `web/v9/v9_project_view.js`, `web/v9/v9_analytics.js`, `src/agy_nexus/stats_series.py`, `src/agy_nexus/project_stats.py`)**:
  - Added `V9.TableSort` powering 1-click ascending/descending sorting (`<th scope="col">` buttons with `aria-sort="ascending|descending"` on the active column only and CSS-driven SVG direction arrows) across `Top Projects`, `Project Sessions`, `Model Workload`, and `Subagent Workload`.
  - Added a dedicated `Age` column on both `Top Projects` and `Project Sessions` (backed by project/session `last_updated_ts` + `relative_age` metadata and a relative-age parser fallback for demo/static snapshots), sorted across all active projects prior to slicing the top 14 while preserving ECharts series color indices.
- **Desktop Sidebar Pinning (`>= 1100px`) & Dynamic Menu Affordance (`web/v9/v9_hierarchy.js`, `web/v9/v9_state.js`, `web/v9/v9_app.js`)**:
  - Added `localStorage.nexus_v9_rail_pinned` persistence with `#v9RailPinBtn` in `.v9-rail-hdr` (`>= 1100px`) to dock `#v9NavRail` inline in `#v9AppShell.is-rail-pinned` across `Analytics` and `Workspace`, keeping the rail open across project/session switches and realigning ECharts automatically.
  - Updated `#v9MenuBtn` to render a `☰` hamburger icon when unpinned (or `< 1100px` mobile/tablet overlay mode) and a `◧` docked-panel icon when pinned on desktop, with debounced `1100px` resize synchronization.

### Fixed
- **Opus 5.5 / Sonnet 5.5 Drift Match (`scripts/check_model_drift.py`)**:
  - Pinned `_check_public_rate_feeds` filter tokens to `opus-5-5` / `opus-5.5` and `sonnet-5-5` / `sonnet-5.5`, eliminating false-positive `models.dev` `claude-opus-5` (`$5.00/$25.00`) `RATE_DRIFT` warnings against active `Claude Opus 5.5` (`$4.00/$20.00`) rates.
- **Docs & PWA Cache Sync (`docs/WORKFLOWS.md`, `web/sw.js`, `src/agy_nexus/web_routes.py`, `web/demo_snapshot.js`)**:
  - Registered `v9_table_sort.js` and `v9_tables_and_rail.css` in `PWA_ASSETS` and `web/sw.js` (`CACHE_NAME = "agy-nexus-v4.0.3"`, `?v=4.0.3`), updated Workflow 6 in `docs/WORKFLOWS.md`, and refreshed `demo_snapshot.js` + `build/gh-pages/` (`0` leaks).

## [4.0.2] — 2026-11-22

### Fixed
- **Activity Heatmap Quartiles Across Metrics (`web/v9/v9_heatmap.js`, `src/agy_nexus/stats.py`)**:
  - Replaced linear max-day threshold ratios (`0.16 / 0.38 / 0.65`) on `Tokens` and `$ Cost` with uniform empirical non-zero quartiles (`computeQuartiles`, `P25 / P50 / P75`) over active in-window days (falling back to non-future 52-week strip days when `< 4` positive days exist in window), eliminating October/early-November washout on spike days so `Steps`, `Tokens`, and `$ Cost` match `Model Workload (Daily)`.
- **Out-of-Window Desaturation & Contrast (`web/v9/v9_analytics.css`, `web/v9/v9_heatmap.js`)**:
  - Updated `.v9-heat-cell.is-out` (`filter: grayscale(0.92); opacity: 0.28;`, `0.42` for `data-level="0"`, restoring `grayscale(0.25); opacity: 0.85;` on hover) across all 4 themes (`Pure White`, `Warm Paper`, `Dark Paper`, `Obsidian`) so out-of-window cells clearly recede behind vibrant in-window days.
- **Full-Width Trailing 52w Strip & 1st-of-Month Headers (`src/agy_nexus/stats.py`, `web/v9/v9_heatmap.js`, `web/v9/v9_analytics.css`)**:
  - Anchored trailing `364`-day (`52w–53w` Mon–Sun) heatmap strip at `end_d` for both `to_date` (`MTD` / `QTD` / `YTD` / `Last Month`) and `rolling` presets without popping into `47w` or leaving a right-hand gap (`repeat(keepCols, minmax(10px, 1fr))` shared across `.v9-heat-months` and `.v9-heat-grid`, `2px` mobile gap for `<= 560px` `26w` zero-scroll fit), and anchored `buildMonthLabels(cols)` directly onto the week containing the `1st` (`"-01"`) of each month.
- **Docs, Cache & Showcase Refresh (`docs/WORKFLOWS.md`, `web/sw.js`, `web/demo_snapshot.js`)**:
  - Documented Activity Heatmap invariants in `docs/WORKFLOWS.md` Workflow 6, bumped PWA cache (`agy-nexus-v4.0.2`, `?v=4.0.2`), refreshed `demo_snapshot.js`, `build/gh-pages/` (`0` leaks), and dashboard screenshots.

## [4.0.1] — 2026-11-22

### Fixed
- **Official 4-Tier Google AI Subscription Pricing (`src/agy_nexus/data/model_catalog.json`, `src/agy_nexus/model_pricing.py`, `src/agy_nexus/ascii_models.py`, `docs/WORKFLOWS.md`)**:
  - Corrected `google_ai_ultra_20x` monthly rate from `$99.99/mo` (`99,990,000` micro-USD) to its official US price of **`$199.99/mo`** (`199,990,000` micro-USD, `30 TB` storage, `20x` Pro limits, `$100/mo` developer credits), fixing prorated window cost and break-even multiplier math in `/web`, the static GitHub Pages showcase, and ASCII billing summaries.
  - Added **`Google AI Plus`** (`google_ai_plus`, `$4.99/mo`, `4,990,000` micro-USD, `400 GB` storage, `2x Free` Gemini limits, `Hydrogen 4`) alongside `Google AI Pro` (`$19.99/mo`, `5 TB`, `$10/mo` credits) and `Google AI Ultra (5x)` (`$99.99/mo`, `20 TB`, `$40/mo` credits) in `subscription_tiers`, and exposed `pool_multiplier` and `storage` in `build_billing_comparison()`.
  - Updated `render_ascii_models_status()` (`src/agy_nexus/ascii_models.py`) to format the `SUBSCRIPTION TIERS` box row dynamically from `model_catalog.json` (`Plus $4.99 | Pro $19.99 | 5x $99.99 | 20x $199.99`) within the strict `<= 72`-char inner / `76`-col outer box budget.
- **PWA Cache & Public Showcase Refresh (`web/`, `web/demo_snapshot.js`, `web/demo_thumb_health.png`)**:
  - Bumped PWA cache & query tags (`CACHE_NAME = "agy-nexus-v4.0.1"`, `?v=4.0.1`), refreshed real-data `demo_snapshot.js` + `build/gh-pages/` (`0` leaks) + `web/demo_thumb_health.png` with accurate 4-tier break-even metrics.

## [4.0.0] — 2026-11-22

### Added
- **Quiet UI `v9.3.0` Studio Cutover as Primary `/web` App (`web/index.html`, `web/v9/*`, `src/agy_nexus/web_routes.py`, `web/sw.js`, `web/manifest.webmanifest`)**:
  - Promoted the clean-slate **Quiet UI `v9.3.0` + Apache ECharts `v5.6.0` SVG Studio** to primary live `/web` (`GET /web`, `/web/`, `/web/index.html`) while preserving `/web/v9` route and `/web/v9/*` asset compatibility with `Cache-Control: no-store`.
  - Updated `web/sw.js` (`CACHE_NAME = "agy-nexus-v4.0.0"`, `sessionStorage.nexus_sw_reloaded = "4.0.0"`) and `web/manifest.webmanifest` to precache active Studio modules (`v9/*`, `demo_snapshot.js`, `gallery_select.js`, `sheet_builder.js`) while keeping HTML uncached.
  - Added single-row sticky topbar (`<= 52px`) with invariant left navigation (`Analytics | Workspace <N>`), compound period stepper + 6-preset popover (`MTD`, `QTD`, `YTD`, `30d`, `90d`, `52w`), `[Steps | Tokens | $ Cost]` metric toggle, closed-by-default `Projects & Sessions` overlay drawer (`100vw` / `50vw` / `460px`), Dedicated Project Analytics (`src/agy_nexus/project_stats.py`), and responsive 2-bar Workspace (`100%` Docs + `[Captures (N)]` modal `< 760px`, `64%/36%` `1`-col `760–1279px`, `60%/40%` `2`-col `>= 1280px`) with `Fit | 1:1` + side-by-side **Compare** Lightbox.
- **8-Model Registry, Effective-Dated Micro-USD Cost Ledger & Subscription Break-Even (`src/agy_nexus/data/model_catalog.json`, `src/agy_nexus/model_pricing.py`, `src/agy_nexus/cost_ledger.py`, `src/agy_nexus/telemetry_scanner.py`, `web/v9/v9_billing.js`)**:
  - Cataloged all 8 live Antigravity models (`Gemini 4 Carbon`, `Neon`, `Argon`, `Hydrogen`, `Gemini 3.8 Flash`, `Claude Opus 5.5`, `Claude Sonnet 5.5`, `GPT-OSS 120B`) with effective-dated integer micro-USD rate epochs (`2026-12-01` / `2027-01-01` forecasts) and persistent `cost_ledger.json` (`CACHE_VERSION = 8`, `0600` mode) preserving historical spend even when old `brain/` chats are pruned.
  - Added active-day `Min / Avg / Max` + `Last 24h` **Activity by Hour of Day** whiskers, `Est. $` + `Avg Tok/Run` columns across tables, and the **Subscription Break-Even & Client Billing** card (`Google AI Pro`, `Ultra 5x`, `Ultra 20x`).
- **Deadbolt-Safe `76`-Col Model Matrix, 12-Subagent Sync & `01:45 AM` Drift Timer (`src/agy_nexus/ascii_models.py`, `scripts/sync_agents.py`, `scripts/check_model_drift.py`, `systemd/agy-model-drift-check.{service,timer}`)**:
  - Added `list_models_and_agents(style="ascii", include_skills=False, include_rules=False)` and `manage_background_run(action="models", style="ascii")` returning a deadbolt-safe `76`-col status matrix alongside catalog-driven `ascii_default.py` & `ascii_rich.py` renderers.
  - Expanded synced `agents/*.md` roster to 12 roles (adding `hydrogen-surgeon.md`, `neon-surgeon.md`, and `<= 120` step ceilings) with `sync_agents.py` SHA-256 verification and `01:45 AM` read-only drift monitoring (`model_drift_status.json`).
- **Zero-Leak Real-Data Static Interactive GitHub Pages Showcase (`scripts/export_depersonalized_showcase.py`, `scripts/build_github_showcase.py`, `scripts/publish_to_github.py`)**:
  - Added `scripts/build_github_showcase.py` bundling a self-contained static showcase (`build/gh-pages/` with `.nojekyll`, relative `./` asset paths, all 6 real-data window presets + `Last Month`, and 3–4 interactive Workspace sessions with rendered/raw Markdown and depersonalized PNG captures) gated by an automated `0`-leak privacy & PNG metadata scanner.
  - Wired orphan `gh-pages` branch sync and GitHub Pages REST API configuration into `scripts/publish_to_github.py` (with `--dry-run`).

## [3.2.5] — 2026-11-20

### Added
- **Cloud MCP Header-Only Visual Fast Path (`src/agy_nexus/media_discovery.py`, `src/agy_nexus/tools_media.py`)**:
  - Added `<2ms` zero-pixel header dimension extraction (`read_image_dimensions_fast`) supporting PNG, JPEG SOFn, WebP (`VP8`/`VP8L`/`VP8X`), and GIF with lazy Pillow fallback.
  - Updated `inspect_visual_artifacts(..., include_thumbnails=False)` to skip WebP encoding on Cloud MCP / Gemini Mobile callers when `region="full"` (`cloud_fast_path=True`, `returned_images=0`, `<4 KB` JSON with `original_px` and **7-day** signed `/web/media/` links), while still returning budgeted WebP `ImageContent` blocks for local callers, region crops, or `include_thumbnails=True`.
- **100% `<= 500L` Modular Compliance (`src/agy_nexus/polyglot_lang_outliners.py`, `src/agy_nexus/handoff_queue_store.py`, `src/agy_nexus/bucket_scanner.py`)**:
  - Extracted markup/config outliners (`polyglot_lang_outliners.py`), atomic flock ticket storage/slugifiers (`handoff_queue_store.py`), and session upload/artifact scanners + Markdown media rewriters (`bucket_scanner.py`) with full backward-compatible exports in `polyglot_outline.py`, `handoff_queue.py`, and `bucket_api.py` — achieving `0` modules above `500` lines across `src/agy_nexus/`, `host_bridge/`, and `web/`.

### Changed
- **Strict `< 20 KB` Outer JSON-Escaped Wire Caps & `tools/list` Compaction (`src/agy_nexus/hygiene.py`, `src/agy_nexus/middleware.py`, `src/agy_nexus/tools_workspace.py`, `src/agy_nexus/tools_session.py`, `src/agy_nexus/tools_ops.py`)**:
  - Added dual raw/escaped wire enforcement (`within_wire_budget`, `compact_payload_to_wire_budget`: `<= 18.5 KB` inner UTF-8 / `<= 19.8 KB` JSON-escaped outer) across `ask_workspace_readonly`, `inspect_git_diff`, `load_session_into_gemini`, and `list_models_and_agents`.
  - Added `_compact_tools_list_body()` in `BridgeCompatMiddleware` stripping empty FastMCP `_meta.fastmcp.tags` and redundant auto-generated `title` fields alongside trimmed tool docstrings, reducing `tools/list` to `<= 8.6 KB`.
- **Multi-Feature `plan` Mode Coercion & Deferred Closeout Retirement (`src/agy_nexus/handoff_templates.py`, `src/agy_nexus/handoff.py`, `src/agy_nexus/retirement.py`)**:
  - Added `resolve_execution_mode_with_reason()` coercing accidental `execution_mode="fast"` back to `"plan"` (`coerced_from_fast=True`) for `new_project` and multi-deliverable/complex `feature_update` handoffs (`>= 3` deliverables, `> 2,200` chars, or security scope), while preserving `"fast"` for compact non-security `bug_or_visual_fix` and `allow_chained_publish=True, resume_headless=True` runs.
  - Added `retire_after_closeout=True` deferral on headless `release_closeout` + `retire_session=True` handoffs so `RETIRED.json` is written only after `git commit` and `git push` succeed (via `record_session_retirement(..., final_commit_sha=<HEAD_SHA>)`), while preserving immediate retirement for non-headless `retire_session=True`.

## [3.2.4] — 2026-11-19

### Added
- **Drag-Resizable 2-Pane Workspace Tree & Modular JS Extractions (`web/workspace_resizer.js`, `web/heatmap.js`, `web/index.html`, `web/workspace.css`, `web/styles.css`)**:
  - Widened default `--tree-w` tokens (`D1: 320px`, `D2: 300px`, `D3: 280px`, `D4: 256px`), styled a subtle `thin` (`6px`) scrollbar with WCAG-compliant thumb contrast, and added `#workspaceResizer` (`220px–480px` drag + keyboard splitter persisted in `localStorage.nexus_tree_width`, double-click to reset).
  - Extracted `web/heatmap.js` (<= 160L) and `web/workspace_resizer.js` (<= 140L) so `web/app.js` drops below `500` lines; registered both across `PWA_ASSETS` (`src/agy_nexus/web_routes.py`), `SHELL_ASSETS`/`SHELL_NAMES` (`web/sw.js`), and `web/index.html`.
- **Direct `/web#workspace` Version Hydration (`src/agy_nexus/bucket_api.py`, `web/health.js`, `web/explorer.js`, `web/demo_data.js`)**:
  - Included `"version"` and cached `"version_info"` in `/web/api/workspace/tree` (and `DEMO_WORKSPACE_TREE`) and extracted `updateVersionBadge()` in `web/health.js` so direct `/web#workspace` loads immediately show the current version dot and label without clobbering Analytics state.

### Fixed
- **Widescreen Desktop Docking & Analytics Expansion (`web/workspace.css`, `web/styles.css`)**:
  - Removed `.workspace-main`'s `max-width: 1680px; margin: 0 auto;` centering so Workspace docks flush edge-to-edge under `.topbar` and keeps the `38px` slim rail aligned beneath `#sidebarToggleBtn` (`◧`).
  - Expanded Analytics `.container` to `min(1960px, calc(100% - 32px))` so 4-up KPI footers (`Gemini Web / Cloud MCP`), the 53-week heatmap, and stacked bar charts scale cleanly on `1920px–3440px` monitors without side gutters.
- **Stale HTML Service Worker Caching (`web/sw.js`, `src/agy_nexus/web_routes.py`, `web/app.js`)**:
  - Removed `"/web"` from `SHELL_ASSETS` and `/web` + `/web/index.html` from `isCacheableShellAsset()`, set `Cache-Control: no-store, no-cache, must-revalidate` on `/web` HTML and `sw.js`, bumped `CACHE_NAME` to `"agy-nexus-overwatch-v3.2.4-b1"`, and added a guarded one-time `controllerchange` reload listener (`sessionStorage.nexus_sw_reloaded === "3.2.4"`).
- **`Pure White` Surface Contrast & Muted Disabled `.btn-focal` (`web/styles.css`)**:
  - Updated `[data-surface="white"]` (`--bg-canvas: #f8fafc`, `--bg-shell: #ffffff`, `--bg-card: #ffffff`, `--bg-elevated: #f1f5f9`) with subtle `--card-shadow` separation, and muted `.btn-focal:disabled` (`✦ Share Sheets`) to neutral slate when `0` items are selected.
- **Readable 2-Line Tree Titles, Gallery `Per Sheet` Label & Clean Corner Badges (`web/workspace.css`, `web/gallery_view.js`, `web/explorer.js`, `web/index.html`)**:
  - Updated `#workspaceTreeSearch` placeholder to `"Filter sessions..."`, wrapped `.tree-session-title` cleanly up to 2 lines, and removed the redundant inline `Artifacts` / `Uploads` sub-list under active tree items.
  - Made `.visuals-strip-grid` responsive (`248px` at `>=1100px`, `210px` at `680–1099px`, `145px` mobile), switched `.thumb-lbl` to `overflow-wrap: anywhere`, renamed `Grid` $\rightarrow$ `Per Sheet`, replaced unselected `"✓"` badges with an empty ring, and hover-revealed `.gallery-zoom-btn` (`⤢`) on fine-pointer desktops.
- **Missing `Jan` Month Header & `Year` `24h daily` Bar-Chart Alignment (`web/heatmap.js`, `src/agy_nexus/stats.py`, `src/agy_nexus/stats_series.py`, `web/charts.js`)**:
  - Fixed `computeHeatmapMonthCols()` so `dayOfM === 1` (`Jan 1`) overrides a partial prior-month stub sharing column `0` (`Dec 29–31`), restoring all 12 month headers (`Jan`..`Dec`) on `2026 · 53 WEEKS`.
  - Fixed `build_base_slot_grid()` and `stats.py` so `Year` (`ytd` & `last_year`) always emits `24h daily` bins across the full selected Year calendar span (`Jan 1 – Nov 19` / `52w`) instead of truncating to `12H BINS`, and added `ytd` showcase export support.

## [3.2.3] — 2026-11-18

### Added
- **Two-Tier Proportional Execution Lifecycle (`src/agy_nexus/handoff_templates.py`, `src/agy_nexus/handoff.py`, `src/agy_nexus/inventory.py`)**:
  - Smart `execution_mode="auto"` resolution selecting `"fast"` for `release_closeout` and compact non-security `bug_or_visual_fix` handoffs (`< 6,500` chars) while preserving `"plan"` for `feature_update`, `new_project`, large specs, and any security/auth/deadbolt boundary changes (`touches_security_boundary()`).
  - Extracted `handoff_templates.py` (`128L`) emitting a streamlined **Tier 1 Surgical Fast-Path Lifecycle** (direct Main-Chat `Gemini 4 Carbon` inspection/editing + `pytest`/`--self-test` without multi-subagent ceremony on `<= 3` non-security files) vs. the **Tier 2 Full 4-Step Execution Lifecycle + Intra-Google Dual-Review**.
  - Tightened `_resolve_skill_directives` so `dual-review` only auto-injects for `release_closeout`, `publish_to_github`, or genuine security/auth/deadbolt scope.
- **Byte-Bounded Praxis `polyglot_map` (`src/agy_nexus/polyglot_index.py`, `src/agy_nexus/tools_praxis.py`)**:
  - Added `max_bytes: int = 17500` (`< 20 KB` on-wire budget), grouped `"directory_summary"` stats (`dir`, `files`, `lines`, `symbols`), progressive symbol-prioritized trimming, `truncated` flag, and `drilldown_hint`.
- **Real Depersonalized HTML, Workspace & ASCII Showcase (`scripts/export_depersonalized_showcase.py`, `web/demo_snapshot.js`, `docs/assets/*.png`)**:
  - Created repeatable `scripts/export_depersonalized_showcase.py` (`494L`, zero cleartext private strings; deterministic SHA-256[:12] aliasing and sparse `_z()` + shared-date serialization into `web/demo_snapshot.js`).
  - Exported live 4-window telemetry (`current_month`, `last_month`, `last_90d`, `last_year`), 16-project recency tree, and live Code Health; replaced flat placeholder SVGs with crisp preview captures (`web/demo_thumb_{desktop,workspace,foldable,mobile,health}.png`) registered in `PWA_ASSETS` and `web/sw.js` (`v3.2.3-b2`); refreshed `docs/assets/{dashboard,workspace}-{desktop,mobile}.png` and all four `README.md` ASCII showcase blocks (`get_session_tree`, `default`, `quick`, `rich`).
- **Autouse `pytest` Isolation & Regression Suites (`tests/conftest.py`, `tests/test_v323_wire_caps_fastpath_and_isolation.py`, `tests/test_v323_showcase_privacy_and_compaction.py`)**:
  - Isolated `cfg.STATE_FILE`, `AG_BRIDGE_STATE_FILE`, and in-place `SESSION_STATE` across `pytest` runs and expanded test coverage to **95 `pytest` tests** including zero-leak sub-token hash scans, UUID leak checks, PWA parity, and Markdown/wire-cap bounds.

### Fixed
- **Praxis IDE Attribution & Handshake Separation in Wire Telemetry (`src/agy_nexus/telemetry_scanner.py`, `src/agy_nexus/middleware.py`, `ascii_default.py`, `ascii_rich.py`)**:
  - Fixed `detect_product_name()` to evaluate Praxis/local IDE signals (`doorway == "praxis"`, `praxis`/`polyglot` tokens, `polyglot_*`/`praxis_*` tool names) before generic `"http-client"`/`"google"` User-Agent matches, classifying Praxis calls as `"Antigravity IDE (Praxis MCP)"`, and updated `ascii_rich.py` / `ascii_default.py` client labels dynamically.
  - Recorded `"rpc"` and `[rpc:<method>]` labels in `middleware.py`, computing `total_recorded_calls`, `avg_kb`, `max_kb`, `total_mcp_tokens`, and `budget_compliance_pct` over real `tools/call` traffic while exposing `"protocol_handshakes"` (`calls`, `bytes`, `tokens`, `tools_list_kb`).
- **Tight `load_session_into_gemini` Compaction & Hard `< 20 KB` Wire Loop (`src/agy_nexus/hygiene.py`, `src/agy_nexus/tools_session.py`)**:
  - Fixed `_compact_markdown()` to scale proportionally under `1,800` chars instead of enforcing fixed `~1.8 KB` floors, re-compacted from raw documents, and added `_shrink_optional_payload_fields()` enforcing `<= 17.8 KB` inner JSON (`< 20 KB` wire even with 6 signed `/web/media/` URLs, `include_files`, and large untracked file lists).
- **Stale Test Slot Pruning & `< 17.5 KB` `get_session_tree` Wire Guard (`src/agy_nexus/config.py`, `src/agy_nexus/session_tree.py`, `src/agy_nexus/tools_ops.py`)**:
  - Added `prune_stale_context_slots()` removing dead `/tmp/` and unbacked synthetic test slots on state load/save and in `get_routing_telemetry()`, capped `slots` at `8` compact entries, and tightened `get_session_tree` compaction to `<= 17,500` inner JSON bytes.
- **`/web?demo=1` Offline Resilience, URL XSS Hardening & Compact `tools/list` (`web/explorer.js`, `web/app.js`, `web/charts.js`, `web/gallery_view.js`, `web/markdown_renderer.js`)**:
  - Guarded Demo Mode `viewFile()` (Queue `Read Spec` / Batch `INDEX.md`) and `handleFilesUpload()` against `401` lockouts, synced `localStorage.nexus_period` across Demo horizon switches/reloads, added intrinsic `width`/`height` + `decoding="async"` on gallery thumbnails, hardened `isSafeUrl()` against tab/control-character `javascript:`/`vbscript:`/`data:image/svg+xml` bypasses, and compacted `tools/list` from `12.2 KB` down to `~9.1 KB`.

## [3.2.2] — 2026-11-18

### Added
- **GitHub Community Standards & Documentation Sync (`CODE_OF_CONDUCT.md`, `ACCESSIBILITY.md`, `.github/ISSUE_TEMPLATE/`, `.github/PULL_REQUEST_TEMPLATE.md`, `README.md`, `AGENTS.md`, `CONTRIBUTING.md`)**:
  - Added Contributor Covenant `CODE_OF_CONDUCT.md`, comprehensive `ACCESSIBILITY.md`, YAML Issue Forms (`bug_report.yml`, `feature_request.yml`, `config.yml`), and `PULL_REQUEST_TEMPLATE.md` (`100%` GitHub Community Profile compliance), packaged in `pyproject.toml`, and refreshed `README.md`, `AGENTS.md`, `CONTRIBUTING.md`, and high-DPI `?demo=1` Workspace screenshots in `docs/assets/` to `v3.2.2`.

### Fixed
- **Strict Most-Recent-First Project & Session Ordering (`src/agy_nexus/sessions.py`, `src/agy_nexus/session_tree.py`, `src/agy_nexus/bucket_api.py`, `src/agy_nexus/media_discovery.py`, `web/explorer.js`, `web/workspace.css`)**:
  - Normalized >6-digit ISO fractional seconds in `parse_iso_epoch` (`media_discovery.py`) for Python 3.12 compatibility and computed unified `last_updated_ts = max(db_ts, transcript_mtime, task_md_mtime, brain_dir_mtime)` in `sessions.py` alongside a dedicated sentinel query so brand-new `"0001-01-01..."` SQLite rows are never dropped behind `LIMIT`.
  - Sorted sessions strictly descending by `last_updated_ts` (`is_running` tie-breaker only; `is_pinned` kept visual) and sorted projects strictly descending by newest session or active `STAGED`/`IN_WORK` handoff timestamp in `session_tree.py` and `bucket_api.py`.
  - Updated `web/explorer.js` to display compact `.tree-age-pill` recency badges and auto-select `projects[0].sessions[0]` whenever `selected_session` is empty, missing, or older than the newest active session (preserving explicit `?session=` deep-links).
- **7-Day Media Link Docstrings (`src/agy_nexus/media.py`, `src/agy_nexus/tools_media.py`, `src/agy_nexus/tools_session.py`, `docs/WORKFLOWS.md`)**:
  - Updated stale `"30-min"` / `"30-minute"` media-link docstrings on `load_session_into_gemini`, `inspect_visual_artifacts`, and `sign_media_url` to accurately describe **7-day (`604,800s`) HMAC-signed `/web/media/` HTTPS links**, keeping the 30-minute passphrase deadbolt window distinct.
- **Session-Isolated SQLite Workspace Resolution, Markdown Rewriting & Repo-Aware ZIP Downloads (`src/agy_nexus/bucket_api.py`, `src/agy_nexus/tools_media.py`, `web/`)**:
  - Added `_resolve_session_workspace_info(conv_id)` querying SQLite `conversation_summaries` (`title`, `project_id`, `workspace_uris`) and `pick_primary_workspace_uri()` instead of the nonexistent `conversations` table or borrowing another session's `SESSION_STATE["selected_workspace"]`.
  - Updated `get_session_bucket_payload` (cap raised to `30`, returning `"scope"` and numeric `"mtime"`), `get_session_file_payload` (resolving `ws_path` from SQLite so Markdown previews rewrite both `file://` and relative repository image links), and `build_session_zip` / `/download-zip` (safely bundling both `brain:<conv_id>/` and validated `repo:<slug>/` screenshots while blocking traversal with `403` and deduplicating ZIP member names).
  - Split `handle_bucket_api_request` into helper handlers so every function stays well under `100` lines.
  - Scoped multi-select gallery keys (`scope/rel_path`) in `web/gallery_select.js` / `web/explorer.js`, added `scope` deep-link support and auth-overlay workspace guards in `web/app.js` / `web/charts.js`.
- **Expanded Workspace & Brain Screenshot Discovery (`src/agy_nexus/media.py`, `src/agy_nexus/media_discovery.py`, `src/agy_nexus/bucket_api.py`, `src/agy_nexus/bucket_zip.py`)**:
  - Upgraded `discover_visual_artifacts(limit=30, cap=40)` and added `discover_visual_buckets()` with `"category": "session" | "repo_asset"` ownership windowing so `Session Captures` shows only `brain/<conv_id>/` and active/in-window uncommitted repo captures, moving static `docs/assets/*` into a collapsed `Shared Repo Assets (M)` drawer and exposing fast `capture_count` badges in the left tree.
  - Extracted ZIP archival into `src/agy_nexus/bucket_zip.py` and discovery helpers into `src/agy_nexus/media_discovery.py` so every backend module remains comfortably under `500` lines.
- **Press-and-Glide Gallery Selection, 2/4/8 High-Res Sheets & Workspace UI Cleanups (`web/`)**:
  - Removed the broken `⬚ Drag-Select` toggle and replaced `15×15px` checkboxes with `40×40px` (`44×44px` touch) corner tap zones displaying `1, 2, 3...` selection badges, 260ms touch press-and-glide sweep selection + desktop mouse click-drag in-place (`syncGalleryDomState`), zero layout-shift sticky `.gallery-toolbar`, uncropped `16:10` `object-fit: contain` thumbnails with `WxH` dimension badges, and 2-line tail-preserving filenames.
  - Added `web/sheet_builder.js` (`2 / 4 / 8` per sheet persisted in `localStorage`, aspect-aware `MAX_EDGE=3072` canvas layout engine with direct sequential individual PNG export for `⬇ Sheets (K)` and `⬇ PNGs (N)` alongside optional `⬇ ZIP (N)` / modal `⬇ Sheets ZIP`, plus 10-file Gemini Web Share batching and preview modal), Lightbox `‹ Prev` / `Next ›` / swipe / `✓ Select` controls (`web/gallery_view.js`), and collapsible `+ Upload / Paste` header toggle + hidden empty `Uploads (0)` tree blocks (`web/explorer.js`, `web/workspace.css`).

## [3.2.1] — 2026-11-16

### Fixed
- **Fix [COMPLETED] Ticket Labels & Bounded Historical Display in Session Tree (`src/agy_nexus/session_tree.py`, `docs/WORKFLOWS.md`, `web/styles.css`)**:
  - Fixed `render_ascii_session_tree` to render completed handoff tickets as `[✓ COMPLETED]` instead of falsely falling through to `[⊘ SUPERSEDED -> newer]`.
  - Updated `_attach_handoffs_to_groups` to keep 100% of active `STAGED` and `IN_WORK` tickets visible while bounding historical closed (`COMPLETED` + `SUPERSEDED`) tickets at a clean recent window (4 most recent closed tickets per project) and rendering `(+N older completed)` when truncated, protecting the 20 KB MCP wire budget while keeping total project counts accurate.
  - Added visual styling for `.hier-handoff-row.is-completed` and `.hier-handoff-badge.completed, .hier-handoff-pill.completed` in `web/styles.css`.
- **Fix Remote Tag Semantic Version Comparison in Code Health (`src/agy_nexus/code_health.py`)**:
  - Fixed `_fetch_remote_version()` to collect candidate versions from both GitHub `/releases/latest` and `/tags` and select the highest valid semantic version tag, rather than exiting early on an older GitHub Release (`v2.7.0`).
  - Resolves false `Staged Locally` warnings on tag-pushed releases like `v3.2.0`.
- **Workflow Baseline Documentation (`docs/WORKFLOWS.md`)**:
  - Documented the four distinct ticket badges, closed-ticket bounding rules in `get_session_tree`, and highest-semver release/tag comparison across Workflow 1 and Workflow 2.

## [3.2.0] — 2026-11-15

### Added
- **Plain-Language Workflow Baselines & Handoff Quality Evaluator (`src/agy_nexus/workflow_baseline.py`, `src/agy_nexus/virtual_uris.py`, `src/agy_nexus/tools_session.py`, `docs/WORKFLOWS.md`)**:
  - Extracted modular `src/agy_nexus/workflow_baseline.py` (211L <= 500L) providing `discover_project_workflows()`, `format_workflow_baseline_for_wire()`, `evaluate_handoff_quality()`, and `extract_user_intent_from_handoff()`.
  - Added `workflow:baseline` virtual URI in `virtual_uris.py` for direct read-only inspection.
  - Integrated plain-language `project_workflows` baseline into `load_session_into_gemini` and wire compaction (<20 KB budget).
  - Authored authoritative `docs/WORKFLOWS.md` baseline documenting the 5 core user journeys (voice/mobile status queries, plain-language handoffs, multi-posture analytics, 2-pane workspace explorer, in-place retirement).
- **Plain-Language Handoff Modes & Non-Blocking Quality Advisories (`src/agy_nexus/handoff.py`, `src/agy_nexus/config.py`)**:
  - Replaced legacy modes (`intent`, `surgical_audit`, `visual_critique`) with 4 plain-language stage modes: `feature_update` (default), `new_project`, `bug_or_visual_fix`, `release_closeout` with backward-compatible alias mapping.
  - Increased character limit warning threshold from 4,500 to 24,000 characters, ending the anti-pattern where Gemini was discouraged from providing rich user stories and context.
  - Added non-blocking `handoff_advisory` soft-linting handoffs lacking `# User Goal` or `# Workflow` headings.
  - Updated `FastMCP(instructions=...)` with plain-language, stage-specific rules.
- **Session Continuity Intent Extraction & Ticket Auto-Reconciliation (`src/agy_nexus/retirement.py`, `src/agy_nexus/handoff_queue.py`)**:
  - `extract_prior_session_baton` now extracts prior user goal and workflow context from `gemini_research_handoff.md` across session rollovers.
  - `record_session_retirement` and `reconcile_completed_tickets` now auto-transition claimed `IN_WORK` and `STAGED` tickets to `COMPLETED` whenever a session's `RETIRED.json` manifest is written.
  - Sanitized skill path directives in `inventory.py` to prevent instructing agents to `view_file` on `(unresolved: ...)` skill placeholders.

## [3.1.0] — 2026-11-15

### Added
- **Unified 42px Studio Topbar, Shared D1–D4 Scaling & Collapsible Workspace Sidebar (`web/index.html`, `web/styles.css`, `web/app.js`, `web/explorer.js`)**:
  - Invariant 42px single-row studio topbar (`AGY-NEXUS v3.1.0`) with compact sidebar toggle button `◧` visible ONLY when Workspace is active and hidden on Analytics.
  - Non-wrapping center cluster (`Month | Quarter | Year` · `Current | Rolling` · `‹ [Span] ›` · `Steps | Tokens`) on viewports >= 780px; renamed `To Date` / `TD` to `Current` across all surfaces.
  - Shared `[data-density="D1|D2|D3|D4"]` token scaling across Analytics and Workspace; removed `min-height` on stage (`height: auto`).
  - 34px Unified Stage Header Bar (`[← Bucket] project / filename.md (size) [HTML|Raw|Print|Zen|Copy]`) and 34px compact inline upload dropzone strip.
  - Collapsible Workspace Sidebar (240px Left Tree <-> 38px Slim Rail with initial pills & handoff jump <-> 0px Zen Mode); mobile slide-over drawer with `box-shadow: none` when closed.
- **Single-Hue `#2563eb` Blue Heatmap Ramp & Mobile KPI Scaling (`web/styles.css`, `web/app.js`)**:
  - Unified 5-level single-hue `#2563eb` blue ramp across all 4 themes (`Pure White`, `Warm Paper`, `Dark Paper`, `Obsidian`).
  - Locked 7-row Mon–Sun alignment between `.heatmap-days` and `.heatmap-grid`.
  - Added mobile `26w | 53w` toggle button defaulting to `26w` on small viewports (< 560px).
  - 2×2 mobile KPI grid layout on `< 780px`.
- **Multi-Select Gallery, Bulk .zip Endpoint, Web Share API v2 & Contact Sheet (`web/gallery_select.js`, `src/agy_nexus/bucket_api.py`)**:
  - Extracted `web/gallery_select.js` (257L <= 260L) with multi-selection state, Shift+Click range, Select/Deselect All, and drag marquee.
  - Sticky bulk action bar: Web Share API v2 (`shareToGemini`), `<canvas>` Contact Sheet clipboard copy, bulk `.zip` download, and individual PNG downloads.
  - Added `POST /web/api/sessions/{conv_id}/download-zip` in `bucket_api.py` with path traversal validation and in-memory streaming.
- **Canonical PWA Deep Links & Verified Request Origin Resolution (`src/agy_nexus/media.py`, `web/manifest.webmanifest`, `web/app.js`)**:
  - Fixed origin resolution: reject 12-hex container hostnames, prioritize `_VERIFIED_REQUEST_ORIGIN`, tolerate query parameters like `?hl=en-US`.
  - Added `workspace_url` to visual artifacts and updated PWA manifest with `handle_links: "preferred"` and `launch_handler`.
  - Deep link handler in PWA supporting authenticated direct jump and unauthenticated in-app media viewer fallback with unlock button.
- **In-Place Terminal Session Closeout & Deterministic 5-Phase Suggested Actions (`src/agy_nexus/retirement.py`, `src/agy_nexus/handoff.py`, `src/agy_nexus/session_status.py`, `src/agy_nexus/config.py`)**:
  - Extracted `src/agy_nexus/retirement.py` (177L <= 220L) providing terminal session retirement (`RETIRED.json`), prior-session baton extraction, cleanup directives (`git worktree prune`), and closeout step-cap exemption (`session_continuity="closeout"`).
  - Added `retire_session: bool = False` to `send_handoff_and_resume` (85L <= 95L).
  - Job-first 1-tap `Yes` `suggested_actions` transitions (`ready_to_run`, `in_flight`, `ready_to_ship`) integrated into FastMCP instructions and `/web#workspace` `RETIRED` posture badge.

### Fixed
- **PWA Asset Registry, Responsive Topbar, Foldable KPI Grid & Hierarchy Polish (`src/agy_nexus/web_routes.py`, `web/styles.css`, `web/app.js`, `web/explorer.js`, `web/hierarchy.js`)**:
  - Added `"gallery_select.js"` and HTTP `HEAD` support to `PWA_ASSETS` in `web_routes.py` plus an automated `index.html` $\leftrightarrow$ `PWA_ASSETS` / `sw.js` `SHELL_NAMES` parity test (`test_pwa_assets_and_shell_names_integrity`).
  - Prevented vertical button wrapping in `.topbar`, hid navigation controls while `#authOverlay` is locked, enforced a single-row primary mobile topbar (`<= 780px`), and preserved 4-across KPI cards on unfolded foldables (`>= 781px`).
  - Wired `26w | 53w` heatmap buttons to re-render immediately, sliced `26w` at clean Monday boundaries without clipping `Mon–Sun` labels, replaced raw 36-char UUIDs in Hierarchy rows with compact 8-char click-to-copy pills, and synchronized `#navWorkspaceBadge` with active staged/in-work tickets.
- **Markdown & Breadcrumb Bug Fixes (`web/markdown_renderer.js`, `src/agy_nexus/bucket_api.py`)**:
  - Fixed `__MK_TOKEN_N__` token leak in markdown links wrapping inline code via multi-pass token restoration.
  - Stripped HTML metadata comments (`<!--[\s\S]*?-->`) in Editorial HTML view mode.
  - Real project and repository breadcrumb resolution across Explorer and stage header bar.

---

## [3.0.1] — 2026-11-14

### Added
- **Strict 2-Pane Finder Workspace Layout (`web/index.html`, `web/styles.css`, `web/explorer.js`)**: Eliminated redundant 4-layer navigation and duplicate dual sidebars with a single Left Tree (`288px`) + Full-Width Right Stage (`minmax(0, 1fr)`), mobile `☰ Tree` drawer at `<= 820px`, `◈ Handoffs Queue` (`STAGED` + `IN_WORK` counts, collapsible `▸ + N older sessions`), 4 stage modes (`overview`, `batch`, `doc`, `queue`), compact upload strip (drag/drop, browse, Ctrl+V, batch label), and native `<dialog id="lightboxModal">` with zoom + 1-click 7-day links.

### Fixed
- **Markdown Sanitizer, Media Signer, Heatmap & Topbar Fixes (`web/markdown_renderer.js`, `src/agy_nexus/media.py`, `src/agy_nexus/bucket_api.py`, `web/styles.css`, `web/app.js`, `src/agy_nexus/handoff_queue.py`)**: Added SVG/article/section tags & attributes to DOMPurify allowlist; signed relative `/web/media/...` URLs with origin-invariant copying; replaced fixed heatmap column widths with fluid `aspect-ratio: 1/1` grids; hid `.brand-sub <= 1100px` and disabled forward steppers at `offset <= 0`; fixed hourly `avgBin` calculation; symmetrically populated `ticket_id`/`handoff_id` `<repo-slug>-NN` slugs.

---

> Older releases (`v1.0.0` – `v3.0.0`) are archived in [`docs/CHANGELOG_ARCHIVE.md`](docs/CHANGELOG_ARCHIVE.md).
