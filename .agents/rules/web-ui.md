---
trigger: glob
globs: "web/**/*.{html,css,js}"
description: Overwatch & Workspaces frontend rules covering Quiet UI 4-theme parity, two-tab Analytics & Workspaces navigation, zero !important, bundle rebuilds, and visual contract verification.
---

# Web UI (Overwatch & Workspace) Rules

1. **Navigation & Tab Identity**
   - Enforce two-tab **`Analytics`** & **`Workspaces`** navigation (retiring any 3rd navigation tab; cross-project notes and handoff history live inside `Workspaces`).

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
   - Keep `PWA_ASSETS` (`src/agy_nexus/web_routes.py`) and `SHELL_ASSETS` (`web/sw.js`) in sync whenever static assets are added, updated, or renamed (`v9_analytics_state.js`, `v9_workspaces_state.js`, `v9_billing_math.js`, `v9_workspace_notes.js`, `v9_workspace_notes.css`, `v9_lightbox_pins.js`).

6. **Visual Contract Verification & Two-Tier Screenshot Separation**
   - **Private Session Verification Captures** (`<appDataDir>/brain/<conv_id>/...` and internal visual matrices): MUST authenticate live `/web` via **Localhost Deadbolt Unlock** (`deadbolt_auth: true` in `visual_matrix.py` / `visual_matrix_auth.py` reading `AGY_RECOVERY_PASSWORD` at runtime from `AG_BRIDGE_ENV_FILE` / `~/.config/ag-bridge-mcp/secrets.env`), proving unlocked production telemetry with **zero `DEMO` badge** (never `?demo=1`). Never use Playwright (`browser_subagent`, `playwright`); use approved CDP/Selenium tooling with all 6 SwiftShader flags.
   - **Public Showcase Thumbnails & Anonymized Docs Assets** (`web/demo_thumb_*.png`, `docs/assets/*.png`): Keep strictly on `?demo=1` backed by `web/demo_snapshot.js`.
   - **Responsive & Mobile Layout Contract**: Verify rendered geometry, zero horizontal overflow, and contrast via `verify_visual_contract.py --matrix` across `390x844`, `860x1080`, and `1440x900` Light/Dark (`White` / `Obsidian`), preserving `>= 6px` horizontal padding between narrow mobile billing columns (`+ Credits` / `+ API`), collapsed `0`-error sparkline SVGs, and `align-self: center` compact workspace header pills (`#v9WsProjSignalBadge`).
