# Accessibility Statement

## Commitment

**AGY-Nexus MCP** (`agy-nexus-mcp`) is committed to making its AI mission control bridge, Overwatch Studio (`/web` Analytics, Workspace & Relay), and terminal/chat telemetry accessible across mobile phones, unfolded foldables, desktop monitors, and assistive chat/terminal workflows. We treat visual ergonomics, keyboard operability, and plain-text clarity as core engineering requirements.

## Conformance & Visual Ergonomics

Our `/web` Overwatch Studio (`web/v9/`) and three-route documentation hub (`web/site/`) are engineered around the following visual and ergonomic standards:

- **Four Contrast-Checked Palettes & Surface Themes**: Switch between `Quiet Maritime`, `Nordic Fjord`, `Editorial Jade`, and `Crisp Telemetry` palettes paired with `Pure White`, `Warm Paper`, `Dark Paper`, and `Obsidian` surfaces (`Light` / `Dark` / `System Auto`, `web/v9/v9_palettes.css`, `web/v9/vendor/quiet-ui-tokens.css`), plus `forced-colors: active` media support on caliper ticks and heatmap dividers.
- **Density & Spacing Tokens**: Shared Quiet UI density (`Cozy` / `Compact`) and concentric radius tokens provide predictable visual hierarchy, `40px`/`44px` mobile touch targets, and scannable tabular alignment without `!important` overrides.
- **Responsive Multi-Viewport Layouts**: Verified across `390px` phone viewports, `860px–900px` unfolded foldable viewports, and `1440px+` desktop screens via headless visual contract gates with zero horizontal overflow.
- **Accessible Color-Blind-Safe Heatmap Scale**: The 53-week / 26-week activity heatmap pairs single-hue `#2563eb` intensity levels (`level 1..4`) and desaturated out-of-window cells with a crisp `1px` stepped month divider, inward coral selection ring, and explicit date tooltips/legends.
- **Touch-Friendly Gallery Targets**: Visual gallery thumbnails provide `40×40px` (`44×44px` on coarse/touch pointers) corner tap badges for reliable selection without mis-taps on mobile and tablet screens.

## Supported Environments & Assistive Features

- **Semantic Modals, 4-Tab Settings & Controls**: **Settings** (`Appearance`, `Security`, `Notifications`, `Budget & System`), **About & Help**, **Disconnect Detail Drawer**, **Remote Lease Approval**, **Universal Search** (`Ctrl+K` / `/`), and **Lightbox** use native `<dialog closedby="any">` elements with `Escape` and header `Close` dismissal. Four-tab Settings implements WAI-ARIA `role="tablist"` (`ArrowLeft`/`ArrowRight`/`Home`/`End`), while Live Quota footer pool rows expose `role="button"` and `aria-pressed` solo toggles (`Enter`/`Space`).
- **Accessible Topbar Bell Notice Popover**: `#v9NoticeBtn` stays cleanly visible whenever unlocked (hiding its unread count badge at `0` and rendering a calm `No unread alerts` state with a keyboard-focusable `Notification Settings` button pointing straight to `Settings -> Notifications`), paired with `Escape` and outside-click dismissal.
- **Keyboard Navigation**:
  - `Ctrl+B` / `Cmd+B` toggles the Workspace explorer sidebar (`280px` pinned ↔ drawer ↔ Zen mode).
  - `ArrowLeft`, `ArrowRight`, and `Escape` navigate and close images inside the Lightbox viewer; `Ctrl+K` or `/` opens Universal Search on public showcase routes.
  - `Shift+Click` supports contiguous range selection in the multi-select visual gallery.
- **Three-Tier Plain-Text & Unicode Telemetry**: For screen-reader, mobile chat, and narrow-terminal workflows, `get_session_tree` and telemetry renderers provide three plain-text/Unicode block (`░▒▓█`) tiers: `default` (`72`-column), `quick` (`<= 40` columns for mobile), and `rich` (`76`-column widescreen).
- **Voice-Friendly Passphrase Deadbolt & One-Tap Passkeys**: Spoken unlock passphrases strip punctuation, whitespace, and letter case (`normalize_phrase`) before SHA-256 verification so mobile voice dictation differences do not lock out speech-input users, alongside native WebAuthn **Sign in with Passkey** unlock.

## Known Limitations

- **Interactive ECharts Plots & Canvas Contact Sheet Composer**: The interactive ECharts stacked bar charts, `5-Hour` / `7-Day` quota pacers (`web/v9/v9_charts.js`, `v9_burndown.js`), and `<canvas>` contact sheet generator (`web/sheet_builder.js`) are visual surfaces. To keep quantitative insights accessible, every chart pairs with borderless DOM tabular legends (`.v9-table-legend`), numeric SVG/ARIA readouts, and equivalent structured MCP plain-text summaries (`default` / `quick` / `rich`).

## Reporting Accessibility Barriers

If you encounter a keyboard trap, unreadable contrast in any palette/theme, screen-reader labeling gap, or layout overflow:

1. Open a GitHub Issue using the templates in [`.github/ISSUE_TEMPLATE/`](.github/ISSUE_TEMPLATE/) and apply the `accessibility` label.
2. Include your **viewport width** (e.g., `390px`, `860px`, `1440px+`), active **palette & surface theme**, and **assistive technology** or browser/client details.
3. **Never** paste `secrets.env`, `PATH_SECRET`, `PRAXIS_MCP_TOKEN`, passphrases, private LAN IPs, or personal URLs into issue reports—reproduce `/web` issues using `?demo=1` whenever possible.
