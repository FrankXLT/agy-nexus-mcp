# Reading Overwatch Studio

Overwatch Studio (`/web`, or `/web?demo=1` for an offline preview) turns raw IDE transcripts, quota probes, and session artifacts into one calm two-tab control room across phone, foldable, tablet, and desktop screens.

This tour walks through Overwatch Studio v5.1.0 from top to bottom—what each surface displays and what practical action to take when a signal shifts.

![Overwatch Studio Desktop Analytics](assets/dashboard-desktop.png)

<details>
<summary><strong>Mobile Analytics View</strong></summary>

![Overwatch Studio Mobile Analytics](assets/dashboard-mobile.png)

</details>

---

## 1. Top Status Bar, Two-Tab Navigation & Settings

At the top of every Studio view sits a sticky control bar tuned for both desktop pointers and mobile touch:

- **Two-Tab Navigation & Scope Rail** — The left drawer button opens the project and session rail (pinning inline on desktop or sliding out over mobile/tablet views). Beside the **AGY-NEXUS** brand sit strictly **two primary tabs**: **`Analytics`** and **`Workspaces`** (`/web#workspace`, displaying the active session count badge).
- **Period & Metric Controls (Persisted)** — Step backward and forward across **MTD**, **QTD**, **YTD**, **30d**, **90d**, **52w**, or **Last Month** (`<` and `>`), and switch charts and tables between **Steps**, **Tokens**, and **$ Cost** (`Step` / `Tok` / `$` on mobile). Login and time-span switches serve immediately from the stale-while-revalidate RAM index for sub-second updates, and your selected `timeframe` and `horizonMode` (`to_date` vs. `rolling`) persist in browser storage across reloads.
- **Notice Bell, About, Settings & Lock** — The **Bell** gathers unread Price Book updates, unmapped model alerts, and `@gemini Requests`. **Settings** groups controls into four panels:
  - **Appearance (Theme + Display & Locale):** Four palettes (**Quiet Maritime**, **Nordic Fjord**, **Editorial Jade**, and high-contrast **Crisp Telemetry**) across **Light**, **Dark**, and **Auto** modes, plus **Display & Locale** controls for **Clock Format** (`Auto`, `24-Hour`, `12-Hour`), **Date Format** (`Auto`, `YYYY-MM-DD`, `MMM D, YYYY`, `D MMM YYYY`), and **USD Number Style** (`Auto`, `Exact Cents`, `Compact`—display-only `USD` formatting with zero currency conversion).
  - **Security:** Passkey sign-in/management, both **`Standing Read-Only`** (`Active until revoked`) and **`Timed Write & Handoff`** lease tiers, default **Max Lease** (`1h`–`12h`) and **Idle Revisit** (`15m`–`2h`) timers, per-chat **Active Leases** cards, and **Lock All Leases**.
  - **Notifications:** Bell, browser alert, Web Push, and webhook triggers.
  - **Budget & System:** Editable `5h` and `7d` **Gemini API Budget** caps, **Monthly Plan & Credits Override (USD)** inputs for **`Credits Purchased This Month (USD)`** and optional **`Effective Monthly Plan Cost (USD)`** (with **Reset Overrides**), **Scheduled Gemini API Digest** cadence selector (`Off` / `2h`–`24h Nightly` using the unified `GEMINI_API_KEY` with `$0` idle skip), and bridge diagnostics.

> **Practical action when it shifts:** An active **Bell** badge means there is an actionable notice waiting—check for upward `@gemini Requests` in **Workspaces → `Notes & Handoffs`** or Price Book updates before starting new work. Switching between **Steps**, **Tokens**, and **$ Cost** quickly reveals whether a spike came from step volume or heavy token/cache usage.

---

## 2. KPI Strip (`Use in IDE`), Single-Row Live Quota & Additive Tier Billing (`USD`-Only)

Directly below the top bar, the four-tile KPI strip, **Live Quota & Burndown** card, and **Additive Tier Billing** table keep capacity pacing and spend crystal clear:

- **Four-Tile KPI Strip**
  1. **Steps and Tools** — Total steps and tool executions across the selected window.
  2. **Tokens and Cache** — Input, output, and cached token volume.
  3. **API Retail Equivalent** (compact label `API Retail Eq.`) — Equivalent API retail value paired with your subscription multiplier badge and Net Savings / plan subtext.
  4. **`Use in IDE`** — Displays the active recommended model and pool (**`Gemini 4 Carbon · Gemini IDE Pool`**) and a clickable **`Launch Card`** pill that opens the 4-line **Data-Only Launch Card** popover (**`Session & Branch`**, **`Model & Mode`**, **`Quota Pools`**, **`Prompt`**) with **Copy Prompt** and **Copy Launch Card** buttons.
- **Single-Row Live Quota & Burndown** — Uses a clean single-row card header with a right-aligned **`Actual · Active Avg · Expected`** legend (no second toolbar row and no duplicate metric callout pill). Side-by-side **5-Hour Pacer** and **7-Day Pacer** charts on desktop (stacked on phones) plot solid, dotted, and dashed trajectories across the active reset window from measured `%` remaining, reset countdowns, linear `% at reset` projections, and recorded `burn_5h` / `burn_7d` window totals (with zero `~` future step/token extrapolations):
  - Click or tap any footer row (**Google Pool**, **Partner Pool**, or **Gemini API**) to solo or mute that pool across both charts.
  - Each row shows measured `%` remaining (or `$` remaining) alongside its reset countdown (`2h 51m`, `4d 2h`). Expired buckets with zero post-reset usage roll automatically to **`100%` (`Standby`)**, while fresh cycles show **`Cold Start`** or **`Early Refill`** when applicable.
  - When a linear `% at reset` curve dips below **`20%`**, its dashed tail turns red with an `Exp @ +5h` / `Exp @ +7d` exhaustion marker.
- **Additive Tier Billing (`USD`-Only)** — Replaces legacy multi-currency grids with a single header **`USD`** badge (zero per-tile `USD` badges) and a dynamic drift check timestamp (`0 drift (HH:MM)` / `N drift (HH:MM)` formatted via the active Clock Format):
  - **4-Tile Summary Strip:** **`Current Usage`**, **`Est API-Only Cost`**, **`Your Actual Spend`**, and **`Net Savings vs API`** (with `%` badge and signed USD delta).
  - **5-Column Monthly-Normalized Additive Tier Table:** **`Tier & Quota Load`**, **`Plan`**, **`+ Credits`**, **`+ API`**, and **`Grand Total per Month`** (`Plan + Credits + API = Grand Total per Month`). The active **`CURRENT`** tier renders actual monthly plan fee, purchased credits, and metered API spend (reflecting any Settings overrides), `$0` renders cleanly without `~`, and non-active tiers (`Ultra 20x`, `Ultra 5x`, `Pro 1x`, `Plus`, plus collapsible **Inactive Tiers**) render `~` on non-zero estimated spillover or `—` (`Quota N/A`) when pre-poller weekly quota samples are unavailable. Fits `390x844` mobile widths cleanly without horizontal scrolling.
- **`5h` and `7d` Caliper Share Bars (`▾` and `△`)** — Inside **Model Workload**, **Subagent Workload**, and **Top Projects**, each row pairs a filled downward **`▾` (`5h`)** caret above the bar with a hollow upward **`△` (`7d`)** caret below, joined by subtle previous-window tethers across clean `0–50%`, `0–75%`, or `0–100%` scales.

> **Practical action when it shifts:**
> - If **MCP Wire Footprint** shows heavy **Workspace MCPs** or **Global MCPs** schema bytes, disable unused servers before launching pure UI or code waves.
> - If a **5-Hour** or **7-Day Pacer** linear `% at reset` tail turns red below `20%`, pause non-urgent IDE waves, route bounded tasks to **Background API Run** or **Gemini API**, or switch to the healthier pool.
> - If **`Net Savings vs API`** dips or **`~` spillover** rises on your **`CURRENT`** tier, compare **`Plan + Credits + API = Grand Total per Month`** across adjacent plans.

---

## 3. Calendar-Year Heatmaps, Range Whiskers & Trimmed Stacked Bar Charts

Mid-page charts track cadence across hours, days, and rolling weeks:

- **Activity Heatmap (`Jan 1 – Dec 31` vs. Trailing `52w`)** — Automatically shows the full **Calendar Year (`Jan 1 – Dec 31`, 52 weeks)** whenever `MTD`, `QTD`, or `YTD` is active, and switches to a trailing **52 weeks ending today (`52w`)** in **`Rolling`** mode (with a compact 26-week phone grid). Active days render in four blue intensity quartiles, out-of-window days shift to neutral grayscale, stepped dividers mark month boundaries, and tapping any cell updates the pinned date summary below.
- **Trimmed Stacked Bar Charts (`Model`, `Subagent`, `Project`)** — Leading zeros and trailing zeros are automatically trimmed across all stacked bar timelines while **intermixed zeros** (quiet days between active bursts) remain intact so idle gaps stay honest.
- **Activity by Hour of Day & Table Range Whiskers** — Both the hourly chart and **Top Projects** / **Subagent Workload** tables share one consistent range grammar:
  - **Range bar (`Min–Max` / `Min–Peak`)** — The spread between quietest and busiest periods.
  - **Vertical line (`│`)** — Active average (`Avg / day` or `Avg / run`).
  - **Solid dot (`●`) & hollow ring (`○`)** — Latest run or `Last 24h` dot (`○` marks idle `24h` in active windows).

> **Practical action when it shifts:** When **`●` (`Last 24h` / `Latest run`)** jumps well past the **`│` average** toward the peak edge, check whether one conversation ran past `220`–`300` steps without rolling over or hit repeated edit loops.

---

## 4. Model & Subagent Workload Breakdown

Stacked daily/hourly workload charts and single-line tables show exactly which models and roles carried the load:

- **Model Workload** — Groups **Google** (`Gemini 4 Carbon`, `Gemini 4 Neon`, `Gemini 4 Hydrogen`) and **Partner** (`Claude Opus`, `Claude Sonnet`) rows with target guides, `▾ Avg Quota` / `▾ Lowest Quota` overlays, error rates, and a collapsible **Deprecated Models** group for historical rows.
- **Subagent Workload** — Separates read-write surgeons (**`RW`**) from read-only scouts and sentinels (**`RO`**), surfaces **`Intended vs. Actual`** badges whenever `inherit` redirected a role to another main-chat model, flags runs over `120` steps (`>120`) or heavy burn outliers (`2.5x`), and rolls ad-hoc roles into a collapsible **Unregistered / Ad-hoc** row.

> **Practical action when it shifts:**
> - If **`RW`** surgeon volume climbs with very little **`RO`** scout activity, run a quick read-only scan first so surgeons do not edit blind.
> - If **`Intended vs. Actual`** shows an inherited subagent running on a heavier model than expected, change the main-chat dropdown or pin the role's model.
> - If **`>120`** flags appear, narrow future handoffs to `1–2` owned files.

---

## 5. Efficiency & Rework, Scheduled API Digest & MCP Wire Footprint

Directly beneath **Live Quota & Burndown** sits the four-tile **Efficiency & Rework** card with its **Scheduled API Digest** strip, paired near the bottom with **MCP Wire Footprint** and **Model & Connection Errors** (opening the **Disconnect Detail Drawer** whenever errors appear):

| Indicator | What It Measures | Action When It Shifts |
| :--- | :--- | :--- |
| **First-Pass Clean %** | Percentage of edits completed without rework loops (`100% - (rework_loops / edit_ops)`). | Tighten handoff clarity (`Goal & Why` + acceptance checks) and narrow scope to `1–2` files. |
| **Edits per File per Session** | Mean edit passes per unique touched file across edited sessions. | Split large tasks into smaller waves or switch pools if a model is struggling on a bug. |
| **KB Read per Edit** | Average context kilobytes read before each edit operation. | Instruct agents to fetch single-symbol outlines before reading full files. |
| **Tool Success %** | Percentage of tool calls completing without failed steps. | Check failing tool calls or overlapping edits; open **Disconnect Detail Drawer** on stream drops. |

- **Scheduled API Digest Strip:** Embedded at the base of **Efficiency & Rework**, this compact strip displays the `Hydrogen 4` badge, dynamic `V9.fmtClock` check timestamp (`Checked HH:MM`), active cadence (`Off` or `2h`–`24h Nightly`, or `Idle skipped ($0)`), a **Run Now** trigger, and concise `Rework Verdict`, `Top Error Pattern`, and `Idle MCPs` summaries. Configure cadence in **Settings → Budget & System** using your unified `GEMINI_API_KEY`—idle intervals skip automatically at `$0`.
- **MCP Wire Footprint (`Global MCPs` vs. `Workspace MCPs`):** Summarizes enabled servers as `Servers · Tools · KB` split cleanly between **Global MCPs** and **Workspace MCPs** (dynamically filtered to Global + Workspace-Only servers when scoped to a single workspace), with zero `~tokens`, `% turn overhead`, or schema-token threshold warnings.

> **Error & Disconnect Check:** When **Model & Connection Errors** surfaces non-zero failures, open the **Disconnect Detail Drawer** to distinguish upstream rate limits (cool down that pool and shift work) from local launcher disconnects (restart or inspect the local launcher service before re-dispatching).

---

## 6. Unified `Workspaces` Tab: `Files & Captures` + `Notes & Handoffs`

Switch to **`Workspaces`** (`/web#workspace`) to manage session docs, visual reviews, cross-project notes, and handoffs in one unified workspace:

![Overwatch Studio Desktop Workspace](assets/workspace-desktop.png)

<details>
<summary><strong>Mobile Workspace View</strong></summary>

![Overwatch Studio Mobile Workspace](assets/workspace-mobile.png)

</details>

- **Project & Session Tree** — Sorted most-recently-active first with compact age pills (`5m`, `4h`) and capture counts (`🖼 N`). Switch cleanly between **`Files & Captures`** and **`Notes & Handoffs`** inside the `Workspaces` sub-navigation.
- **`Files & Captures` (Docs, Gallery, Tap-to-Pin Lightbox & Batch Uploads):**
  - **Active Handoff Drawer & Markdown Reader** — Displays the active project, handoff/session title, short session ID with **Copy ID**, **Split / Docs / Captures** switcher (**Captures (N)** modal button on phones), and tabs for `task.md`, `plan.md`, `walkthrough.md`, and `handoff.md` (**Raw** view and print).
  - **Visual Media Gallery & Multi-Project Batch Uploads** — Shows session-only captures in uncropped `16:10` frames with natural resolution labels (keeping shared repo assets collapsed below). Drag and drop images across projects or trigger **mobile batch uploads** directly inside `Workspaces`. Use **All**, **Compare**, **PNGs**, or **More** (**Contact Sheet** at **2 / 4 / 8** per sheet, **Download ZIP**, **Share**) with press-and-glide touch selection or `Shift+Click`.
  - **Optional-Text Tap-to-Pin Lightbox Markers (`#1`, `#2`, `#3`)** — Inside the lightbox (**Fit**, **1:1 Native**, **2-Up Compare**), tap or click anywhere on an image to place sequential numbered pins (`#1`, `#2`, `#3`) at exact `(x_pct, y_pct)` coordinates **without forcing any text prompt**. Drag a pin to reposition, tap a pin to remove, or optionally attach a short inline label or companion markdown note later so Antigravity agents read exact pin locations on check-in.
- **`Notes & Handoffs` (Merged Project Notes, `@gemini Requests` & `Handoff Queue`):**
  - Expand **`Project Status`** to scan each repository's live `Working:` and `Up Next:` lines.
  - Filter notes by **`All`**, **`@oaw`**, **`Directed`**, **`@gemini`** (or the header **`@gemini Requests`** pill), **`Unread Only`**, **`Show History`**, and per-project chips.
  - Review **`Handoff Queue`** tickets (`STAGED`, `IN_WORK`, `COMPLETED`, `SUPERSEDED`), spot **`[STALE SYMBOL]`** badges when referenced code changed after posting, and click **`Copy Technical Note`** for a ready-to-paste markdown summary.

> **Practical action when it shifts:** If an active session shows an aging handoff or approaches `220`–`300` steps, land a clean commit (`allow_chained_publish=False` keeps local staging safe), verify captures or drop `#1`–`#3` pins in `Workspaces`, and roll over to a fresh Step-0 chat for the next wave.

---

## Signal-to-Action Quick Reference

| Studio Signal | What It Means | Practical Action |
| :--- | :--- | :--- |
| **Bell badge count > 0** | Unread Price Book diff, unmapped model alert, or `@gemini Requests` note. | Open the Bell popover or **Workspaces → `Notes & Handoffs` → `@gemini Requests`**. |
| **High `Global MCPs` / `Workspace MCPs` KB** | Enabled servers carry heavy tool schemas in **MCP Wire Footprint**. | Inspect the Global vs. Workspace-Only table and disable unused MCPs before pure UI or code waves. |
| **Pacer linear `% at reset` turns red (`< 20%`)** | Current burn pace projects exhausting that pool before reset. | Pause non-urgent IDE waves, route bounded tasks to **Background API Run**, or switch pools. |
| **`Net Savings vs API` negative or high `~` spillover** | Actual spend or projected tier spillover exceeds plan headroom. | Compare **`Plan + Credits + API = Grand Total per Month`** in **Additive Tier Billing (`USD`)**. |
| **`▾ 5h` caret spikes past `△ 7d`** | Short-term burst on one project, model, or subagent role. | Check that lane for retry loops or heavy unrolled sessions. |
| **`RW` climbs with near-zero `RO`** | Surgeons are editing without prior scout/read passes. | Run a quick read-only scan first so edits start with context. |
| **`[STALE SYMBOL]` in `Notes & Handoffs`** | Referenced symbol changed since the note was posted. | Re-read the updated symbol slice before acting on that note. |
| **Session approaches `220`–`300` steps** | Context window is accumulating stale diffs. | Commit clean work, review gallery captures, and roll over to a fresh Step-0 chat. |

---

## Mobile, Foldable & Desktop Tips

Overwatch Studio adapts automatically across viewports without hiding core controls:

- **On Phones (`390×844`):** The top bar keeps **Analytics** / **Workspaces** and the **Bell** on row one, wraps period and metric toggles cleanly onto row two, fits the 5-column **Additive Tier Billing** table cleanly without horizontal scroll, collapses **Workspaces** into **Docs** vs. **Captures (N)** / **Notes & Handoffs**, and supports touch tap-to-pin and mobile batch uploads.
- **On Foldables & Tablets (`860×1080`):** The 4-tile KPI strip and billing summary tiles pair into balanced rows, tables preserve clean alignment for caliper carets and range whiskers, and **Workspaces** splits markdown reading beside a single-column gallery.
- **On Desktop & Widescreen (`1440×900`):** Pin the left project rail open while switching cleanly between **`Analytics`** and **`Workspaces`** (`Files & Captures` and `Notes & Handoffs`).

> **Safe Offline Preview:** Need to test a layout or show Overwatch Studio without connecting a live workstation? Open `/web?demo=1`—the `DEMO` pill in **Live Quota & Burndown** indicates preview data with zero live lease or workspace exposure.
