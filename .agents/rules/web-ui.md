---
trigger: glob
globs: "web/**/*.{html,css,js}"
description: Overwatch & Workspace frontend rules covering Quiet UI 4-theme parity, Relay tab naming, zero !important, bundle rebuilds, and visual contract verification.
---

# Web UI (Overwatch & Workspace) Rules

1. **Navigation & Tab Identity**
   - Keep the 3rd navigation tab named `Relay` (`#v9TabRelay`) alongside `Analytics` and `Workspace`.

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
   - Keep `PWA_ASSETS` (`src/agy_nexus/web_routes.py`) and `SHELL_ASSETS` (`web/sw.js`) synchronized whenever static assets are added or renamed.

6. **Visual Contract Verification**
   - Verify rendered geometry, zero horizontal overflow, and contrast across `390px`, `860px`, and `1440px` viewports in light and dark modes with `verify_visual_contract.py --matrix`.
