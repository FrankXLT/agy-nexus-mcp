# AGY-Nexus MCP — Detailed Runbook: Platform, Price Book, Budget & Git Cockpit (`WF-07`, `WF-08`, `WF-11`, `WF-12`)

Companion runbook to [WORKFLOWS.md](../WORKFLOWS.md) covering GHCR/stdio/OIDC publishing (`WF-07`), Price Book sync & subagent adjudication (`WF-08`), API Budget/Background Runs/Error Telemetry (`WF-11`), and the Git Cockpit tab (`WF-12`).

---

<a id="wf-07"></a>
## WF-07 — Public GHCR Container, Stdio Mode & MCP Registry OIDC Publishing (`v4.0.8 / v4.3.0`)

### Registry Discovery & Zero-Stdout `--stdio` Startup
- **One-Click MCP Registry Listing (`v4.0.8`)**:
  - `AGY-Nexus MCP` (`io.github.FrankXLT/agy-nexus-mcp`) publishes to `registry.modelcontextprotocol.io` and `github.com/mcp` backed by `ghcr.io/frankxlt/agy-nexus-mcp:4.0.8` (`server.json` `2025-12-11` schema, `stdio` transport, `--stdio` named argument, optional `PASS_HASH`, `<= 100`-char description across `390px`/`900px`/`1440px`).
- **Zero-Stdout `--stdio` & Fail-Closed Secrets**:
  - `docker run -i --rm ghcr.io/frankxlt/agy-nexus-mcp:4.0.8 --stdio` runs `_offload_sync_mcp_tools(mcp)` and `mcp.run(transport="stdio", show_banner=False)` with `0` banner lines on `stdout` (diagnostics strictly on `sys.stderr`).
  - Without `PATH_SECRET`/`PASS_HASH`, `initialize`, `tools/list` (`15` tools), and `list_models_and_agents(style="ascii", include_skills=False, include_rules=False)` succeed while private tools fail closed (`LOCKED_RESPONSE` unless valid 64-hex `PASS_HASH` is unlocked).
- **Local Workstation HTTP Continuity**:
  - `docker compose up -d` or `python3 ag_bridge.py` enforces `len(PATH_SECRET) >= 32` and `len(PASS_HASH) == 64`, preserving Streamable HTTP, LAN-only `/praxis/`, and `/web` Studio.

### Tagged OIDC Release, CLI Helpers & Safe Proxy Defaults (`4.3.0`)
- **Automated OIDC & First-Push Visibility Recovery**:
  - Pushing tag `v*` triggers `.github/workflows/publish-mcp.yml` (`contents: read`, `packages: write`, `id-token: write`), running `pytest`, `--self-test` checks, `--stdio` smoke test, multi-arch GHCR push, `sigstore/cosign-installer@v4.1.2` verification of `mcp-publisher` (`v1.8.1`), `jq` `server.json` sync, and `mcp-publisher login github-oidc`.
  - If a new GHCR package starts Private (`Package validation failed`), flipping visibility to Public and re-running `workflow_dispatch` (`release_tag`) completes publication without bumping the tag.
- **Installable Console Commands & NPM Defaults**:
  - `pip install agy-nexus-mcp` exposes `agy-visual-matrix` and `agy-check-digest` (`cli_entrypoints.py`) alongside `agy-nexus-mcp`, `agy-praxis-mcp`, and `ag-bridge`.
  - Nginx Proxy Manager snippets omit duplicate `proxy_http_version` / `Connection` headers when WebSockets Support is `ON`, allow `/web/icon.svg`, pair `AG_BRIDGE_OVERWATCH_URL`, and recommend `resume_headless=False` staged kickoff by default.

---

<a id="wf-08"></a>
## WF-08 — Shared Price Book Sync, Subagent Model Adjudication & Unmapped Barcode Alerts (`v4.1.0 / v5.0.0 / v5.2.1 / v5.3.1 / v5.4.5 / v5.5.3`)

### Two-File Price Book, Security Validator & Override Lifecycle
- **Two-File Ground Truth (`v4.1.0` / `v5.4.5` / `v5.5.3`)**:
  - `src/agy_nexus/data/model_catalog.json` stores `catalog_revision` (`4`, `2026-12-21`) + `updated_at` and separates `public_api` specs (`262,144` curated output floor) from locked `antigravity_ide` tier metadata (Hydrogen-first `target_pct`: `45/20/20/5` Google & `7/3` Partner on `ultra-20x`, `38/17/15/5` & `17/8` on `ultra-5x`, preserving `90/10` and `75/25`).
  - `src/agy_nexus/data/cost_ledger.json` stores `rate_epochs` compiled deterministically into `docs/PRICING_HISTORY.md` (`scripts/catalog_sync.py --render-docs`), documented in `src/agy_nexus/data/README.md` and `.github/WORKFLOWS_GOVERNANCE.md`. Structured Price Book JSONs under `src/agy_nexus/data/` (and `schemas/`) are exempt from the 500-line source ceiling and governed by the `<= 256 KB` byte cap (`MAX_CATALOG_BYTES`).
- **Defense-in-Depth Validator (`catalog_validator.py`)**:
  - Enforces Draft 2020-12 JSON schemas (`additionalProperties: false`, `0 <= rate <= 500_000_000`), `<= 256 KB` stored cap (`16 MiB` temporary `models.dev` feed cap), `NaN`/`Infinity`/duplicate-key checks, anti-XSS/bidi/Markdown-injection checks, and `https://`-only vendor host allowlisting across `--validate-strict`, CI, `accept_catalog_override`, and `load_model_catalog`.
- **Topbar Bell Upsert & Branch-Aware PR Sync (`v5.5.3`)**:
  - Unlocked `/web` resolves `upstream_branch` strictly in `{"main", "develop"}` (`AGY_CATALOG_BRANCH` -> local `develop` -> fail-closed `"main"`), showing updates inside `#v9NoticeBtn` (`[Preview Diff]` `#v9CatalogDiffDialog`, `[Accept Update]` `0600` `catalog_override.json`, `[Reset Override]`, auto-retiring when bundled `catalog_revision >= override.catalog_revision`).
  - `.github/workflows/catalog-sync.yml` runs on Node 24 actions (`actions/*@v6`), installs `-e .`, executes `--render-docs`, `--validate-strict --require-jsonschema`, `--render-docs --check`, and path-allowlist/symlink/`antigravity_ide` lock checks before `pytest`, and updates `bot/catalog-sync` or `bot/catalog-sync-develop` strictly on allowed paths.

### Subagent Adjudication, Epochs, Capacity Billing & OAW Pulse Sync
- **Intended-vs.-Actual Adjudication & `is_registered`**:
  - `telemetry_scanner.py`, `stats_series.py`, `stats_aggregator.py`, and `stats_metrics.py` preserve `targetModel` intent (`13/13` repo-authoritative `agents/*.md` precedence) alongside executed inherited runs (`Intended: Sonnet 5.5 · Ran: 84% Carbon 4 (inherited)`).
  - Classifies `12` canonical subagents vs. `Unregistered / Ad-hoc (N roles)` (`<button aria-expanded>`) and exposes `unmapped_models` (`MODEL_PLACEHOLDER_M*`) inside `#v9NoticeBtn` with 1-click GitHub issue links.
- **Nov 30 Sunset, Dec 1 Epoch & Drift Suppression (`v4.7.1` / `v5.0.0`)**:
  - `agents/*.md` and `cost_ledger.json` track Nov 30 sunsets (`Argon 4 -> Carbon 4 / Neon 4`, `3.8 Flash -> Hydrogen 4`, `GPT-OSS 120B -> Claude Sonnet 5.5`), Dec 1 Carbon rate-epoch boundary (`$2/$10` -> `$4/$20`), `check_model_drift.py` sunset/epoch suppression, and `usage_calibrator.py` `MODEL_SUNSET` suppression when `post_sunset_calls == 0` (`>= 2026-12-01`).
- **USD-Only Spillover, `UI_LOCK` Profile Drawer Drift & Active Pool (`v4.7.3` / `v5.0.0` / `v5.2.1`)**:
  - `tier_billing.py` calculates additive `Plan + Credits + API = Grand Total per Month` from cumulative period weekly drawdown (`—` when unavailable) across `Ultra 20x` (`$199.99`), `Ultra 5x` (`$99.99`), `Pro` (`$19.99`), and `Plus` (`$4.99`).
  - `v5.2.1` strips Tile 4 `#v9ApiPriceBookBtn` in favor of `#v9SettingsPriceBookBtn` inside `#v9ProfileDrawer` and enforces `$0.00` Market Value reconciliation (`1,461` convs, zero fake `"Metered Gemini API"` rows); `v5.3` adds `Issue Sub-Switcher`, `Visual Screen Tagging`, and `Community Pulse`.
- **6-Hour OAW Pulse Catalog Sync & Heartbeat (`v5.3.1`)**:
  - `pulse_sync.py` runs conditional `ETag` `GET /v1/pricing` every `6h` (`0ms` `read_pulse_version_notice` on session trees, `evaluate_local_pricing_drift` when `GEMINI_API_KEY` exists, `pulse_upsert_pricing` baseline sync, canonical human `label` titles across `#v9SettingsPulseDriftMount` and `#v9NoticeBtn`).
  - Opt-outable (`PULSE_HEARTBEAT=0`) 6-hour anonymous boolean heartbeats (`POST /v1/heartbeat`) submit `voter_sha256`, `parse_fork_repo_identifier`, 4-tier integrity hashes, and zero usage counts or IPs.

---

<a id="wf-11"></a>
## WF-11 — Gemini API Budget Governor, Background API Run, API Code Review, Error Telemetry & Run Advisor (`v4.9.2 / v5.2.1 / v5.4.0`)

### Two-Window Budget, Spend-Cap Latch, API Review & Background API Run
- **Two-Window Budget Governor & HTTP 429 Latch**:
  - `gemini_api_budget.json` (`0600`, `fcntl.flock`) governs editable `5h` (`$5`) and `7d` (`$20`) caps synced to active Google Pool reset clocks (rolling fallback on `STANDBY`, legacy `28d` ignored), holding `$0.25` at kickoff (`>= $1` headroom gate) and settling at Price Book rates.
  - Upstream HTTP `429` spend-cap errors latch `spend_cap_latch` (`gemini_spend_latch.py`) until 1st-of-month `00:00 America/Los_Angeles` reset (`SPEND_CAP_REACHED`, `API Cap` dot `.v9-pool-cap-dot` on `#v9PoolJumpBtn`, `API Cap resets Jan 1` / `Resets Jan 1`, `IDE Healthy · API Capped`), routing work immediately to Gemini IDE Pool.
- **Tier-0 `praxis_cloud_review` & Host-Companion `Background API Run` (`v5.0.0`)**:
  - Step-3 closeout invokes single-shot `praxis_cloud_review` (`readOnlyHint=true`, dual Carbon+Hydrogen on security diffs) ahead of `<= 60`-step `argon-sentinel` + `carbon-sentinel` fallback (`UNCONFIGURED` / `BUDGET_LOW` / `API_ERROR`).
  - Bounded `docs`/`verify`/`fix` tasks (`manage_background_run(action="api_run")` or `send_handoff_and_resume(execution_target="background_api_run")`) dispatch to `:8098` `/agentapi` (`capabilities: ["background_api_run"]` or `LAUNCHER_CAPABILITY_MISSING`) on `Hydrogen 4`/`Carbon 4` at `0%` IDE burn under `read_handoff`, Home Lane, clean-git, and `$1` headroom gates.

### Error Telemetry, Rework Counters, Pacers, Wire Footprints & Launch Advisor
- **Error Telemetry (`CACHE_VERSION = 2`), Four-Hop Drops & 6 Rework Counters**:
  - `error_telemetry.py` aggregates 5 categories (`Rate Limit (429)`, `Provider Overload (5xx)`, `Timeout or Stream Drop`, `Context or Token Limit`, `Auth, Budget or Offline Gate`), applies 3 false-positive fixes (`USER_EXPLICIT`, `DONE` without error, user stop/abort + `LOCAL_TOOL_TOKENS` -> separate `Canceled or Interrupted` counter), and isolates `is_startup_auth_probe` localhost `401`/`403` startup probes from active-run errors.
  - Classifies Four-Hop stream drops (`ls_or_container_restart`, `idle_stream_cliff_30_120s`, `provider_stream_reset`, `headless_launcher_cap_240s`) in `#v9DropsDrawer` (`GET /web/api/errors/drops`), and collects 6 single-pass rework counters in `telemetry_scanner.py` (`CACHE_VERSION = 12`).
- **400-Day Quota History, Unsmoothed Pacers & Wire Footprint**:
  - `quota_history_400d.json` (`2400` active / `336` closed points, `quota_curve.py` Douglas-Peucker + prefix/interior gap reconstruction, flat horizontal idle plateaus, stitched `early_refill` `5h`/`7d` spans, monotonic downward API burndown) powers `5-Hour` & `7-Day` Pacers (`v9_burndown.js` `smooth: false`, `< 20%` red tail, color-only footer, flat `#v9ScopedPacerBar`).
  - `wire_schemas.py` enforces `NEXUS_TOOLS_LIST_MAX_BYTES = 11500` / `PRAXIS_TOOLS_LIST_MAX_BYTES = 7500` and feeds Global vs. Workspace MCP counts, `log`-X scatter, and `Top MCP Sub-Tools`.
- **Run Advisor & Calm Top Bar Integration**:
  - `run_advisor.py` emits the 4-line **Data-Only Launch Card** + `ready_to_run` chips (`Remote Launch (Uses Gemini Pool)` / `Remote Launch (Uses Gemini API)`), pairing with `praxis_guards.py` Wave receipts, `60s` Host Quota Poller (`probe_quota`), `visual_matrix_auth.py` container env fallback, and `v5.2.1` zero idle digest spend (`DEFAULT_CADENCE_HOURS = 0`, 5 active Notification triggers).
- **Empty & Error States**:
  - Missing `GEMINI_API_KEY` -> `UNCONFIGURED` (`Not Configured`, zero spurious logs); `LAUNCHER_CAPABILITY_MISSING` / `BUDGET_LOW` / `API_ERROR` log to `error_events.jsonl`; user stops accumulate strictly in `canceled_interrupted`.

---

<a id="wf-12"></a>
## WF-12 — Top-Level Git Cockpit Tab, Three-Tier Session Attribution & Live Branch Diagnostics (`v5.4.0`)

### Boot Badge Parity, Home Rollup & Docked Right Timeline Rail
- **Boot/Analytics/Git Badge Parity & Home Rollup (`git_topology.py`, `v9_git_view.js`)**:
  - `web_boot.py` and `stats_series.py` share `compute_registered_git_rollup` (`git_registered_rollup_cache.json`) so `active_repo_count` and `<N> with local changes` / `<N> uncommitted` badges sync from first paint across `/web/api/boot`, `/web/api/stats`, and `#v9GitView`.
  - Home (`v5.4.0 Wave 3D`) renders a full-width `~44px` single-row repository list sorted active-session and uncommitted first (`With Changes` / `All` toggle, `No commits yet` for newly initialized repos, closed-by-default sibling disclosure).
- **Docked Right Timeline Rail & Scrimless Slide-Out Drawer (`Pass 1 / 1B`)**:
  - On `>= 860px`, `.v9-git-rail-host` docks a `72px` (`860–1024px`) / `76px` (`>= 1025px`) vertical SVG Timeline rail flush against the right edge (`#v9GitView:has(.v9-git-scoped-shell)` uncapped full-width) with `Today`/`Yesterday`/`Last Week`/`Last Month`/`Older` dividers and `partitionBranchesForLegend` (`+N` bot/remote collapse).
  - Hover/tap opens the scrimless `440px`/`480px` slide-out `.v9-git-drawer` (`z-index: 35`, `Pin` on `>= 1440px`, hiding `.v9-git-rail-panel` cleanly while open); `< 860px` (`390px` phone) uses the `28px` Timeline button opening a `100%`/`100dvh` sheet alongside the `#git` mobile bottom dock.

### Three-Tier Attribution, Telemetry Ribbon, Changed Files & Diff Reader
- **Three-Tier Attribution & Always-Open 4-Col KPI Band**:
  - `git_attribution.py` joins branch tips and commits across Tier 1 (`RETIRED.json` `final_commit_sha`, `handoff_queue_store` `head_sha_before`..`after`, worktrees), Tier 2 (`Agy-Session:` / `Agy-Handoff:` trailers), and Tier 3 (Git authors, excluding minified/dist bundles from authored LOC totals).
  - Compressed 2-line headers (`Copy ID`, `Docs`) sit above the always-open flush 4-column `#v9GitKpiGrid` (`Session Effort`, `Session Tokens`, `Branch Activity`, `Branch Volume`; `2x2` `<= 920px`, `.v9-git-kpi-tok` nowrap wrapping) and `88px–104px` two-row telemetry ribbon (`700`-step `Context` bar, `Gemini % · Partner % · API %`).
- **Changed Files, Unified Diff Reader & Pass 3/4/6 Polish**:
  - `240px–260px` Changed Files (`Staged`, `Modified`, `Untracked`, `Conflicted`, borderless `M`/`A`/`D`/`R`/`U`/`C` badges, collapsed generated artifacts, `[Sensitive Redacted]` single-row protection) sit beside the 4-theme unified diff reader (`Wrap Lines`, `[` / `]` navigation, `<= 800` lines / `<= 64 KB` pagination, dark `1px` `--v9-git-divider` zone dividers + thin dark scrollbars).
  - Reconnects **`Balanced` (`d2`) vs. `Compact` (`d3`)** density, **Corners Dial** (`Sharp`/`Subtle`/`Rounded`), 4 Light/Dark palettes, and `64px + safe-area` mobile dock clearance.
- **Empty & Error States**:
  - Locked/unauthorized requests return `401` and write HTTP methods return `405`; missing/detached worktrees return `0` lanes safely (`<= 2.5s` git timeout); `.env`/`.pem`/`.key`/`credentials*` paths are blocked from diffs; binary files report structured metadata only.
