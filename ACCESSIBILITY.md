# Accessibility Statement (`v4.9.2`)

## Engineering Commitment

**AGY-Nexus MCP** (`agy-nexus-mcp`) treats visual ergonomics, deterministic keyboard operation, and assistive-technology compatibility as architectural invariants across Overwatch Studio (`/web`), the documentation hub (`web/site/`), and terminal/chat telemetry outputs.

---

## 1. Color Contrast, Palettes & Surface Themes

Overwatch Studio (`web/v9/v9_palettes.css`, `web/v9/vendor/quiet-ui-tokens.css`) enforces WCAG AA text and interactive-control contrast across all sixteen palette-and-surface combinations, alongside `Light`, `Dark`, and `System Auto` mode selection:

| Palette (`data-palette`) | Light Surfaces (`white`, `paper`) | Dark Surfaces (`dark-paper`, `dark`) | Accessibility Guarantees |
| :--- | :--- | :--- | :--- |
| **Quiet Maritime** (`maritime`) | `Pure White` / `Warm Paper` | `Dark Paper` / `Obsidian` | WCAG AA foreground/surface contrast, tabular numerals (`tabular-nums slashed-zero`) |
| **Nordic Fjord** (`fjord`) | `Pure White` / `Warm Paper` | `Dark Paper` / `Obsidian` | WCAG AA foreground/surface contrast, distinct focus rings (`2px solid var(--accent-primary)`) |
| **Editorial Jade** (`jade`) | `Pure White` / `Warm Paper` | `Dark Paper` / `Obsidian` | WCAG AA foreground/surface contrast across chart series and status badges |
| **Crisp Telemetry** (`telemetry`) | `Pure White` / `Warm Paper` | `Dark Paper` / `Obsidian` | WCAG AA foreground/surface contrast tuned for dense telemetry tables |

- **Forced-Colors & Color-Blind-Safe Scales**: Caliper ticks and heatmap month dividers honor `@media (forced-colors: active)`. The 53-week / 26-week activity heatmap uses a single-hue `#2563eb` intensity ramp (`level 1..4`) paired with desaturated out-of-window cells, `1px` stepped month dividers, an inward coral selection ring, and explicit date tooltips.
- **Density & Touch Geometry**: Shared Quiet UI `Cozy` / `Compact` density tokens and concentric radii prevent `!important` overrides while maintaining `40×40px` (`44×44px` on coarse pointers) gallery tap targets.

---

## 2. Authentication Gate, Modals & Keyboard Controls

### `#v9AuthOverlay` & Frame-1 Passkey Readiness
- Before streaming `/web` HTML, `apply_html_boot_gate` resolves `verify_web_session_cookie` and `has_registered_passkeys` server-side so `#v9AuthOverlay`, `#v9AppShell`, `#v9PasskeyUnlockRow`, and `#v9PasskeyUnlockBtn` (**Sign in with Passkey**) arrive in their exact visibility state on frame 1 without layout shifts or focus loss.
- When locked with registered credentials, `#v9PasskeyUnlockBtn` renders immediately in the primary focus order above `#v9PassInput` (workstation passphrase) and `#v9PreviewDemoBtn`, paired with an `aria-live="polite"` status region (`#v9AuthStatus`).
- **Voice-Friendly Deadbolt Input**: `normalize_phrase` strips punctuation, whitespace, and letter case prior to SHA-256 verification so mobile speech-to-text dictation differences never cause false rejections.

### Semantic `<dialog closedby="any">` Modals & Popovers
- All studio dialogs—**Settings** (`#v9SettingsDialog`), **About & Help** (`#v9AboutDialog`), **Remote Lease Approval** (`#v9LeaseApprovalDialog`), **Captures** (`#v9CapturesDialog`), **Lightbox** (`#v9LightboxDialog`), **Contact Sheet Export** (`#sheetExportDialog`), **Upload** (`#v9UploadDialog`), **Catalog Diff** (`#v9CatalogDiffDialog`), and **Budget Limits** (`#v9BudgetLimitsDialog`)—use native `<dialog closedby="any">` elements with backdrop click, `Escape`, and header `Close` dismissal.
- **Four-Tab Settings**: Implements WAI-ARIA `role="tablist"` across `Appearance`, `Security`, `Notifications`, and `Budget & System` with `ArrowLeft`, `ArrowRight`, `Home`, and `End` tab switching.
- **Topbar Notice Popover (`#v9NoticeBtn`)**: Remains visible when unlocked, hides the `0` count badge, renders a calm `No unread alerts` state with a focusable `Notification Settings` shortcut to `Settings -> Notifications`, and dismisses via `Escape` or outside click.

### Keyboard-Soloable Pool Pills & Studio Shortcuts
- **Footer Pool Filter Pills (`web/v9/v9_live_quota.js`)**: Live Quota footer pool rows (`data-v9-pool-filter`) expose `role="button"`, `tabindex="0"`, and `aria-pressed="true|false"` so users can solo or restore a quota pool via pointer click, `Enter`, or `Space`.
- **Workspace & Gallery Shortcuts**:
  - `Ctrl+B` / `Cmd+B`: Toggle the Workspace explorer sidebar (`280px` pinned $\leftrightarrow$ drawer $\leftrightarrow$ Zen mode).
  - `Ctrl+K` or `/`: Open Universal Search on public showcase routes.
  - `ArrowLeft` / `ArrowRight` / `Escape`: Step through or close images inside the Lightbox viewer.
  - `Shift+Click`: Select contiguous image ranges in the multi-select gallery.

---

## 3. Responsive Viewport Geometry (`390px` / `860px` / `1440px+`)

Headless visual contract checks validate layout geometry across `390px` mobile phones, `860px–900px` unfolded foldables, and `1440px+` desktop monitors with zero horizontal overflow:

| Viewport Class | Topbar & Control Contract | YTD **Trim Empty Months** (`#v9YtdTrimBtn`) |
| :--- | :--- | :--- |
| **`390px` Mobile** | Wraps cleanly; topbar action controls lock to flush `36px` (`block-size: 36px; min-block-size: 36px`) with expanded `::after` touch insets | Full `aria-pressed` toggle accessible inside wrapped control row |
| **`860px` Foldable (`820px–1120px`)** | Single-row nowrap header with `36px` flush segmented controls (`.va-tb-group`) and step buttons (`.v9-step-btn`) | `flex-shrink: 0; white-space: nowrap; max-inline-size: none; overflow: visible; text-overflow: clip;` prevents label clipping or ellipsis |
| **`1440px+` Desktop** | Uncompressed single-row navigation, 2-pane Workspace, and widescreen telemetry cards | Full-width pill adjacent to period stepper and metric selector |

---

## 4. Assistive Text Telemetry & Known Limitations

- **Three-Tier Text & Unicode Block Telemetry**: `get_session_tree` and telemetry renderers emit structured text and Unicode block (`░▒▓█`) summaries in `default` (`72`-column), `quick` (`<= 40`-column mobile), and `rich` (`76`-column widescreen) formats for screen readers and narrow terminals.
- **Interactive Charts & Canvas Export**: Interactive ECharts stacked bar charts, quota pacers (`v9_charts.js`, `v9_burndown.js`), and `<canvas>` contact sheet previews (`sheet_builder.js`) are visual surfaces paired with borderless DOM tabular legends (`.v9-table-legend`), numeric ARIA readouts, and equivalent structured MCP text summaries.

---

## 5. Reporting Accessibility Barriers

If you encounter a keyboard trap, insufficient contrast in any palette or theme, missing ARIA state, or layout clipping:

1. Open a GitHub Issue using the templates in [`.github/ISSUE_TEMPLATE/`](.github/ISSUE_TEMPLATE/) with the `accessibility` label.
2. Include your **viewport width** (`390px`, `860px`, `1440px+`), active **palette and surface theme**, and **assistive technology** or browser version.
3. **Never** include `secrets.env`, `PATH_SECRET`, `PRAXIS_MCP_TOKEN`, passphrases, private LAN IPs, or personal URLs—reproduce `/web` issues with `?demo=1` whenever possible.
