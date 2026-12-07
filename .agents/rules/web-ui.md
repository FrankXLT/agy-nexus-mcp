---
trigger: glob
globs: "web/**/*.{html,css,js}"
description: Overwatch & Unified Scope Cockpit frontend rules covering Quiet UI 4-theme parity, Row 1/Row 2 + mobile dock navigation, zero !important, bundle rebuilds, and visual contract verification.
---

# Web UI (Overwatch & Unified Scope Cockpit) Rules

1. **Navigation & Cockpit Identity**
   - Enforce the **Unified Scope Cockpit**: `46px` strictly global Row 1 (`Home`, searchable `Projects` modal, global `Launch Card`, `G XX% · P XX%` jump pill to Quota Pacers when scoped) + `38px` Row 2 (`Analytics`, `Billing Metrics`, `Handoffs`, `Relays`, `Docs & Captures` symmetric at BOTH `Home` and Selected Project; Row 2 metric toggle restricted to `Steps`/`Tokens` on `Analytics`; Period picker visible on both `Analytics` and `Billing Metrics`) on desktop/tablet (`>= 680px`) and sticky `56px` mobile bottom dock (`<= 679px`: `Analytics · Billing · Handoffs · Relays · Docs`).
   - Keep `Session ID` selectors scoped strictly inside `Docs & Captures` and Project `Session Run Inspector` headers.

2. **Quiet UI 4-Theme Parity & Size Budget**
   - Preserve full surface, text, border, and contrast parity across all 4 themes (`Obsidian`, `Dark Paper`, `Warm Paper`, `Pure White`) and responsive layouts.
   - Keep frontend modules `<= 500` lines (`650` lines hard split ceiling) and functions `<= 100` lines.

3. **CSS & Visual Hygiene**
   - **Zero `!important`** declarations in CSS files.
   - **Zero emojis or pictographs** in new `web/` JS or CSS modules (use crisp textual glyphs, status words, or CSS badges).

4. **Safe DOM Construction**
   - Avoid unguarded `innerHTML` assignments for dynamic or untrusted content; prefer `document.createElement` + `textContent` or pass markup through the `DOMParser` XSS sanitizer.

5. **Bundle & Service Worker Synchronization**
   - Rebuild `web/v9/dist/` via `python3 scripts/build_web_bundles.py` after any `web/v9/*.js` edit.
   - Keep `PWA_ASSETS` (`src/agy_nexus/web_routes.py`) and `SHELL_ASSETS` (`web/sw.js`) in sync whenever static assets are added, updated, or renamed (`v9_cockpit.css`, `v9_projects_modal.js`, `v9_cockpit_nav.js`, `v9_handoffs_view.js`, `v9_analytics_state.js`, `v9_workspaces_state.js`, `v9_billing_math.js`, `v9_billing_client.js`, `v9_billing_client.css`, `v9_workspace_notes.js`, `v9_workspace_notes.css`, `v9_lightbox_pins.js`).

6. **Visual Contract Verification & Two-Tier Screenshot Separation**
   - **Private Session Verification Captures** (`<appDataDir>/brain/<conv_id>/...` and internal visual matrices): MUST authenticate live `/web` via **Localhost Deadbolt Unlock** (`deadbolt_auth: true` in `visual_matrix.py` / `visual_matrix_auth.py` reading `AGY_RECOVERY_PASSWORD` at runtime from `AG_BRIDGE_ENV_FILE` / `~/.config/ag-bridge-mcp/secrets.env`), proving unlocked production telemetry with **zero `DEMO` badge** (never `?demo=1`). Never use Playwright (`browser_subagent`, `playwright`); use approved CDP/Selenium tooling with all 6 SwiftShader flags.
   - **Public Showcase Thumbnails & Anonymized Docs Assets** (`web/demo_thumb_*.png`, `docs/assets/*.png`): Keep strictly on `?demo=1` backed by `web/demo_snapshot.js`.
   - **Responsive & Mobile Layout Contract**: Verify rendered geometry, zero horizontal overflow, and contrast via `verify_visual_contract.py --matrix` across `390x844`, `860x1080`, and `1440x900` Light/Dark (`White` / `Obsidian`), preserving `>= 6px` horizontal padding between narrow mobile billing columns (`+ Credits` / `+ API`), collapsed `0`-error sparkline SVGs, and compact responsive cockpit geometry (`#v9Row2Bar`, `#v9MobileBottomNav`, `#v9DocsScopeBadge`).
