# Reading Overwatch Studio

Overwatch Studio (`/web`, or `/web?demo=1` for an offline preview) turns raw IDE transcripts, quota probes, and session artifacts into one calm **Unified Scope Cockpit** across phone, foldable, tablet, and desktop screens.

This tour walks through Overwatch Studio v5.6.0 from top to bottom—what each surface displays and what practical action to take when a signal shifts.

![Overwatch Studio Desktop Analytics](assets/dashboard-desktop.png)

<details>
<summary><strong>Mobile Analytics View</strong></summary>

![Overwatch Studio Mobile Analytics](assets/dashboard-mobile.png)

</details>

---

## 1. Unified Scope Cockpit, Navigation & Settings

At the top of every Studio view sits a two-row sticky cockpit header tuned for desktop pointers, tablets, and mobile touch:

- **Row 1 — Strictly Global Scope Header (`46px`):** Displays the **AGY-NEXUS** **`Home`** button alongside the searchable **`Ctrl+K` `Projects`** modal switcher (for jumping cleanly between **`Home`** (`All Projects`) and any **`Selected Project`** without a side drawer). When scoped to a project, a quiet **`G XX% · P XX%`** pool jump pill jumps straight to **Pacers** without clearing project scope, paired with the global **`Launch Card`** trigger, **Bell**, **About**, **Settings**, and **Lock** controls.
- **Row 2 — Scope-Symmetric 6-Tab Sub-Navigation (`38px` / `56px` Mobile Dock):** Desktop and tablet screens render a clean `38px` second row across **`Analytics`**, **`Billing Metrics`**, **`Handoffs`**, **`Relays`**, **`Docs & Captures`**, and **`Git`**, visible symmetrically at both **`Home`** and any **`Selected Project`** with zero hidden tabs. On phones (`390px`, `<= 679px`), the `56px` bottom dock pins the `v5.6.0` 6-tab navigation (**`Analytics · Billing · Handoffs · Relays · Docs · Git`**) under your thumb while the Row 2 control bar uses clean flex-wrap and spacing across **`MTD`** / **`30d`** controls, the metric toggle, and actions.
- **Calendar, Time Span & Metric Controls (Persisted)** — The Row 2 **Calendar & Time Span** popover is available on both **`Analytics`** and **`Billing Metrics`** to step backward and forward across **MTD**, **QTD**, **YTD**, **30d**, **90d**, **52w**, or **Last Month** (`<` and `>`), wrapping cleanly across `390px` mobile widths alongside the metric toggle and actions. On **`Analytics`**, the Row 2 metric toggle is restricted to **`Steps · Tokens`** (`Step` / `Tok` on phones) so operational telemetry stays clean while **`Billing Metrics`** owns `100%` of financial views. Login and span switches serve immediately from the stale-while-revalidate RAM index, and your `timeframe` and `horizonMode` (`to_date` vs. `rolling`) persist in browser storage.
- **Notice Bell, About, Settings & Lock** — The **Bell** gathers unread Price Book updates, unmapped model alerts, and `@gemini Requests`. **Settings** groups controls into four panels:
  - **Appearance (Theme + Density + Corners + Display & Locale):** Four palettes (**Quiet Maritime**, **Nordic Fjord**, **Editorial Jade**, and high-contrast **Crisp Telemetry**) with synced Light/Dark Activity Heatmap ramps across **Light**, **Dark**, and **Auto** modes, **`Balanced`** vs. **`Compact`** density, a 3-stop **Corners** selector (**`Sharp` · `Subtle` · `Rounded`**), plus **Display & Locale** controls for **Clock Format** (`Auto`, `24-Hour`, `12-Hour`), **Date Format** (`Auto`, `YYYY-MM-DD`, `MMM D, YYYY`, `D MMM YYYY`), and **USD Number Style** (`Auto`, `Exact Cents`, `Compact`—display-only `USD` formatting with zero currency conversion).
  - **Security:** Passkey sign-in/management, **`Standing Read-Only`** (`Active until revoked`), configurable **Pending Approval Window** (`15m | 30m | 1h`, default `30m`), and **`Timed Write & Handoff`** lease tiers (`2h · 4h · 8h` duration pills and `1h · 2h · 4h` sliding idle revisit pills; inline editable on active leases; API validation allows `1h–12h` / `15m–4h`), live empty/active/expired request status banner, per-chat **Active Leases** cards, and **Lock All Leases**.
  - **Notifications:** Bell/live SSE alerts, **Event Triggers** across 5 triggers (**Remote Lease Approvals**, **Build Complete or Stalled**, **Project & `@gemini` Mentions**, **Quota Low < 20% or Refilled**, and **Stream Disconnect Spikes**), **Device Web Push**, and **Outbound Webhook** delivery.
  - **Budget & System:** Clean 3-section panel covering **Gemini API Budget Limits** (`5-hour` and `7-day` USD caps), **Monthly Plan & Credits Override (USD)** (**`Credits Purchased This Month (USD)`** and optional **`Effective Monthly Plan Cost (USD)`** with **Reset Overrides**), and **Updates** (**Check GitHub Releases** toggle).

> **Practical action when it shifts:** An active **Bell** badge means there is an actionable notice waiting—check for upward `@gemini Requests` in **`Relays`** or Price Book updates before starting new work. Toggle **`Steps · Tokens`** on **`Analytics`** to isolate step-volume spikes from heavy token/cache usage, then switch to **`Billing Metrics`** when auditing USD spend or client billing.

---

## 2. Tab 1 (`Analytics`): Operational KPIs, Live Quota Pacers & Tab 2 (`Billing Metrics`)

Overwatch Studio separates `100%` operational telemetry (**`Analytics`**) from `100%` financial reporting (**`Billing Metrics`**) at both **`Home`** and any **`Selected Project`**:

- **Operational `Analytics` KPI Strip (`Steps · Tokens`)**
  - **At `Home` (`All Projects`):**
    1. **`Steps & Tools`** — Total steps and tool executions across the selected window.
    2. **`Tokens & Cache`** — Input, output, and cached token volume.
    3. **`Live Pool Headroom`** — Real-time remaining `5h` and `7d` capacity across **Google** and **Partner** pools.
    4. **`Use in IDE`** — Displays the active recommended model and pool (**`Gemini 4 Carbon · Gemini IDE Pool`**) alongside the global Row 1 **`Launch Card`** trigger, opening the 4-line **Data-Only Launch Card** popover (**`Session & Branch`**, **`Model & Mode`**, **`Quota Pools`**, **`Prompt`**) with **Copy Prompt** and **Copy Launch Card** buttons.
  - **When `Scoped` to a Project:**
    1. **`Project Throughput`** — Scoped steps, tool calls, and session activity for the active repository.
    2. **`Tokens & Cache`** — Scoped input, cached, and output token totals.
    3. **`Session & Context Health`** — Context hygiene, active step posture, and rollover readiness for the selected project.
    4. **`Workspace MCPs`** — Active Global + Workspace-Only MCP count and schema footprint for that repository.
- **Live Quota & Burndown (`5-Hour` & `7-Day` Pacers + Scoped Pacer Bar)** — Uses a clean single-row card header with a right-aligned **`Actual · Active Avg · Expected`** legend. At **`Home`**, side-by-side **5-Hour Pacer** and **7-Day Pacer** charts (stacked on phones) plot solid, dotted, and dashed trajectories across the active reset window from measured `%` remaining, reset countdowns, linear `% at reset` projections, and recorded `burn_5h` / `burn_7d` window totals (with zero `~` future step/token extrapolations). When **`Scoped`**, a compact 1-row scoped pacer bar keeps live headroom visible without crowding project charts—and tapping Row 1's **`G XX% · P XX%`** pill jumps right to Pacers without clearing your project scope:
  - Click or tap any footer row (**Google Pool**, **Partner Pool**, or **Gemini API**) to solo or mute that pool across both charts.
  - Each row shows measured `%` remaining (or `$` remaining) alongside its reset countdown (`2h 51m`, `4d 2h`). Expired buckets with zero post-reset usage roll automatically to **`100%` (`Standby`)**, while fresh cycles show **`Cold Start`** or **`Early Refill`** when applicable.
  - When a linear `% at reset` curve dips below **`20%`**, its dashed tail turns red with an `Exp @ +5h` / `Exp @ +7d` exhaustion marker.
- **Tab 2 — `Billing Metrics` (`100%` Financial, `USD`-Only)** — Under a single header **`USD`** badge and dynamic drift check timestamp (`0 drift (HH:MM)` / `N drift (HH:MM)` formatted via the active Clock Format), **`Billing Metrics`** adapts cleanly between **`Home`** and **`Scoped`** project views:
  - **At `Home` (`All Projects`):**
    1. **4 Financial KPIs:** **`API Retail Equivalent`** (paired with your `Nx Ultra` multiplier badge), **`Your Actual Spend`**, **`Net Savings vs API`**, and **`Metered API Burn`**.
    2. **`Subscription Break-Even & Tier Comparison`:** 5-column monthly-normalized table (**`Tier & Quota Load` · `Plan` · `+ Credits` · `+ API` · `Grand Total per Month`**, where `Plan + Credits + API = Grand Total per Month`). The active **`CURRENT`** tier reflects actual monthly plan fee, purchased credits, and metered API spend (including Settings overrides), `$0` renders cleanly without `~`, non-active tiers (`Ultra 20x`, `Ultra 5x`, `Pro 1x`, `Plus`, plus collapsible **Inactive Tiers**) mark estimated non-zero spillover with `~` or `—` (`Quota N/A`) when pre-poller weekly samples are unavailable, and the table fits `390x844` mobile widths cleanly without horizontal scroll.
    3. **`Gemini API Budget Governor & Price Book`:** Displays active `5h` and `7d` API budget headroom alongside effective-dated `Price Book` rates.
    4. **Clickable `Client & Project Cost Breakdown`:** Ranked project spend table—click any repository row to scope straight into that project's **`Billing Metrics`** view.
    5. **`Cost by Model & Subagent Role`:** Daily `$` stacked chart paired with model rate and subagent role spend tables.
  - **When `Scoped` to a `Selected Project`:**
    1. **4 Client Billing KPIs:** **`Project API Retail Value`**, **`True Allocated Project Cost`**, **`Prompt Cache Savings`**, and **`Project Unit Economics`** (**`Avg Cost per Session`** & **`Avg Cost per 1k Steps`**).
    2. **`Session & Wave Cost Ledger`:** Per-session and per-wave USD ledger with one-click **`Copy Client Summary`** export.
    3. **`Project Model Rate Card Breakdown`:** Per-model **`Input / Cached / Output`** volumes, active **`Price Book`** per-1M rates, **`Cache Saved $`**, and **`Retail Subtotal $`**.

![Overwatch Studio Home Billing Metrics — API Retail Equivalent, Your Actual Spend, Net Savings vs API, Metered API Burn, Subscription Break-Even & Client & Project Cost Breakdown](assets/billing-desktop.png)

![Overwatch Studio Scoped Per-Project Client Billing — Project API Retail Value, True Allocated Project Cost, Prompt Cache Savings, Session & Wave Cost Ledger & Copy Client Summary](assets/billing-client-desktop.png)

<details>
<summary><strong>Mobile Billing Metrics View (<code>390px</code>)</strong></summary>

![Overwatch Studio Mobile Billing Metrics](assets/billing-mobile.png)

</details>

- **`5h` and `7d` Caliper Share Bars (`▾` and `△`)** — Inside **Model Workload**, **Subagent Workload**, and **Top Projects**, each row pairs a filled downward **`▾` (`5h`)** caret above the bar with a hollow upward **`△` (`7d`)** caret below, joined by subtle previous-window tethers across clean `0–50%`, `0–75%`, or `0–100%` scales.

> **Practical action when it shifts:**
> - If **MCP Wire Footprint** shows heavy server schema bytes in **Configured IDE MCP Servers**, disable unused servers before launching pure UI or code waves.
> - If a **5-Hour** or **7-Day Pacer** linear `% at reset` tail turns red below `20%`, pause non-urgent IDE waves, route bounded tasks to **Background API Run** or **Gemini API**, or switch to the healthier pool.
> - If **`Net Savings vs API`** dips or **`~` spillover** rises on your **`CURRENT`** tier in **`Billing Metrics`**, compare **`Plan + Credits + API = Grand Total per Month`** in **`Subscription Break-Even & Tier Comparison`**, or drill into **`Client & Project Cost Breakdown`** to see which repository drove the burn.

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

- **Model Workload** — Groups **Google** (`Gemini 4 Carbon`, `Gemini 4 Neon`, `Gemini 4 Hydrogen`, `Gemini Helium`) and **Partner** (`Claude Opus`, `Claude Sonnet`) rows with target guides, `▾ Avg Quota` / `▾ Lowest Quota` overlays, error rates, and a collapsible card-blended **Deprecated Models** group for historical rows.
- **Subagent Workload** — Separates read-write surgeons (**`RW`**) from read-only scouts and sentinels (**`RO`**) with complexity-tier colors across the `12`-role rollup, surfaces **`Intended vs. Actual`** badges whenever `inherit` redirected a role to another main-chat model, flags runs over `120` steps (`>120`) or heavy burn outliers (`2.5x`), and rolls ad-hoc roles into a collapsible card-blended **Unregistered / Ad-hoc** row.

> **Practical action when it shifts:**
> - If **`RW`** surgeon volume climbs with very little **`RO`** scout activity, run a quick read-only scan first so surgeons do not edit blind.
> - If **`Intended vs. Actual`** shows an inherited subagent running on a heavier model than expected, change the main-chat dropdown or pin the role's model.
> - If **`>120`** flags appear, narrow future handoffs to `1–2` owned files.

---

## 5. Efficiency & Rework & Engineering Health

Beneath **Live Quota & Burndown** sits **Efficiency & Rework**—rendered as a clean header (active span tag + sessions/tool-call summary) and 4 deterministic KPI tiles—followed at the bottom of **`Analytics`** by **Engineering Health**: **`Speed & First-Pass Success`** (directly below **Top Projects** / **Project Sessions** and directly above **`MCP Wire Footprint`**), **`MCP Wire Footprint`**, scoped **`Provider & Stream Errors`** (opening the **Disconnect Detail Drawer** whenever errors appear), and **`Code Health`**:

| Indicator | What It Measures | Action When It Shifts |
| :--- | :--- | :--- |
| **First-Pass Clean %** | Percentage of edits completed without rework loops (`100% - (rework_loops / edit_ops)`). | Tighten handoff clarity (`Goal & Why` + acceptance checks) and narrow scope to `1–2` files. |
| **Edits per File per Session** | Mean edit passes per unique touched file across edited sessions. | Split large tasks into smaller waves or switch pools if a model is struggling on a bug. |
| **KB Read per Edit** | Average context kilobytes read before each edit operation. | Instruct agents to fetch single-symbol outlines before reading full files. |
| **Tool Success %** | Percentage of tool calls completing without failed steps. | Check failing tool calls or overlapping edits; open **Disconnect Detail Drawer** on stream drops. |

- **Speed & First-Pass Success:** Placed directly above **MCP Wire Footprint** (right below **Top Projects** / **Project Sessions**), pairing a **`Subagent Speed & First-Pass Success`** <-> **`Model Speed & First-Pass Success`** view toggle, **`True Scatter: Age`** (`0–5h` / `5h–7d` / older opacity + small `r=7`/`8` `L`/`M`/`H` effort median rings) / **`Spread Bars`** (p25–p75 IQR whiskers with `3px` caps beneath those exact same small effort rings) / **`Off`** mode toggle, **`Deprecated (N)`** card-blended muted gray toggle (hidden by default; dashed rings + `dep` badge grouped below active cohorts when enabled), **`Show All`** solo reset, and a single-row 4-preset **Plot Purpose** toolbar (`First-Pass Speed`, `Cache Efficiency`, `7d Code Survival`, `Rework Drag`) with muted mono in-grid Y/X axis captions and active-column highlight. Clicking any point opens a floating click popover tooltip inside the plot frame (including **Cache Hit Rate**); below the plot sits a sortable 9-column Studio table with **`Cache %`** (between `First-Pass Clean` and `Runs`), right-aligned **`Rework`**, a `75–100%` First-Pass Clean bar (`94%` guide tick, right end-cap bracket, filled `5h` caret above + hollow `7d` caret below with dotted leaders), a compact footer legend, and **tap-row-to-solo** filtering.
- **MCP Wire Footprint (`MCP Wire Footprint vs. 20 KB Ceiling`):** Plots recorded tool-call payload sizes on a scatter plot against the `20 KB` ceiling alongside call count, avg/max KB, and `<= 20 KB` compliance. Beneath the chart sits a per-client **handshake strip** (with `Handshakes excluded` and protocol/tools-list KB details), followed by the **collapsed-by-default `Configured IDE MCP Servers`** summary card (`Servers · Global · Workspace · Tools · Schema KB`, filtered to Workspace-Only servers when scoped to one repository) whose **`Show All N`** toggle expands the **`Server | Scope | Tools | Schema KB`** table. The **`Recent MCP Wire Calls`** drawer (`Time`, `Tool`, `Client`, `Payload KB`, `Latency ms`) appears only when recorded calls exist for the active scope.
- **Scoped `Provider & Stream Errors` & `Code Health`:** Tracks upstream rate limits and local launcher stream drops alongside **`Code Health`** module-size and symbol coverage at the bottom of **`Analytics`**.

> **Error & Disconnect Check:** When **`Provider & Stream Errors`** surfaces non-zero failures, open the **Disconnect Detail Drawer** to distinguish upstream rate limits (cool down that pool and shift work) from local launcher disconnects (restart or inspect the local launcher service before re-dispatching).

---

## 6. Cockpit Views: `Handoffs`, `Relays` & `Docs & Captures`

Use Row 2 (desktop/tablet) or the `56px` mobile bottom dock to switch across **`Handoffs`**, **`Relays`**, and **`Docs & Captures`** inside any scope (or jump across projects via **`Ctrl+K` `Projects`**):

![Overwatch Studio Desktop Workspace](assets/workspace-desktop.png)

<details>
<summary><strong>Mobile Workspace View</strong></summary>

![Overwatch Studio Mobile Workspace](assets/workspace-mobile.png)

</details>

- **`Docs & Captures` (Session Reader, Gallery, Tap-to-Pin Lightbox & Scoped Uploads):**
  - **Header-Scoped `Session ID` + `Copy ID` & Consolidated Sub-Bar** — Displays the active project, auto-detected credential-scrubbed **`GitHub`** / **`GitLab`** remote link, handoff/session title, and header-scoped **`Session ID`** with **`Copy ID`**. A single consolidated sub-bar provides **`Tasks · Plan · Handoff · Workflows · Captures`**, **`Split with Captures`** (desktop/tablet, or **`Captures (N)`** sheet on phones), and **`Raw` / `Print`** across `task.md`, `plan.md`, `walkthrough.md`, `handoff.md`, and workflow artifacts.
  - **Visual Media Gallery & `Active Session` vs `Project Scratchpad` Uploads** — Shows session-only captures in uncropped `16:10` frames with natural resolution labels (keeping shared repo assets collapsed below). Upload files or trigger mobile batch uploads directly into **`Active Session`** or **`Project Scratchpad`**. Use **All**, **Compare**, **PNGs**, or **More** (**Contact Sheet** at **2 / 4 / 8** per sheet, **Download ZIP**, **Share**) with press-and-glide touch selection or `Shift+Click`.
  - **Optional-Text Tap-to-Pin Lightbox Markers (`#1`, `#2`, `#3`)** — Inside the lightbox (**Fit**, **1:1 Native**, **2-Up Compare**), tap or click anywhere on an image to place sequential numbered pins (`#1`, `#2`, `#3`) at exact `(x_pct, y_pct)` coordinates **without forcing any text prompt**. Drag a pin to reposition, tap a pin to remove, or optionally attach a short inline label or companion markdown note later so Antigravity agents read exact pin locations on check-in.
- **`Handoffs` & Project `Session Run Inspector`:**
  - Review **`Handoff Queue`** tickets (`STAGED`, `IN_WORK`, `COMPLETED`, `SUPERSEDED`), spot **`[STALE SYMBOL]`** badges when referenced code changed after posting, and click **`Copy Technical Note`** for a ready-to-paste markdown summary.
  - When scoped to a project, inspect active and recent runs inside the Project **`Session Run Inspector`**, complete with its header-scoped **`Session ID`** + **`Copy ID`**, step counts, and status badges.
- **`Relays` (Project Status, `@gemini Requests` & Cross-Project Notes):**
  - Expand **`Project Status`** to scan each repository's live `Working:` and `Up Next:` lines.
  - Filter notes by **`All`**, custom **`@<group>`** group pills (when configured), **`Directed`**, **`@gemini`** (or the header **`@gemini Requests`** pill), **`Unread Only`**, **`Show History`**, and per-project selector.

> **Practical action when it shifts:** If an active session shows an aging handoff or approaches `220`–`300` steps, land a clean commit (`allow_chained_publish=False` keeps local staging safe), verify captures or drop `#1`–`#3` pins in **`Docs & Captures`**, and roll over to a fresh Step-0 chat for the next wave.

---

## Signal-to-Action Quick Reference

| Studio Signal | What It Means | Practical Action |
| :--- | :--- | :--- |
| **Bell badge count > 0** | Unread Price Book diff, unmapped model alert, or `@gemini Requests` note. | Open the Bell popover or **`Relays` → `@gemini Requests`**. |
| **High `Global` / `Workspace` Schema KB** | Enabled servers carry heavy tool schemas in **MCP Wire Footprint**. | Expand **Configured IDE MCP Servers** (`Server | Scope | Tools | Schema KB`) and disable unused MCPs before pure UI or code waves. |
| **Pacer linear `% at reset` turns red (`< 20%`)** | Current burn pace projects exhausting that pool before reset. | Pause non-urgent IDE waves, route bounded tasks to **Background API Run**, or switch pools. |
| **`Net Savings vs API` negative or high `~` spillover** | Actual spend or projected tier spillover exceeds plan headroom. | Compare **`Plan + Credits + API = Grand Total per Month`** in **`Billing Metrics` → `Subscription Break-Even & Tier Comparison`**, or inspect **`Client & Project Cost Breakdown`**. |
| **`▾ 5h` caret spikes past `△ 7d`** | Short-term burst on one project, model, or subagent role. | Check that lane for retry loops or heavy unrolled sessions. |
| **`RW` climbs with near-zero `RO`** | Surgeons are editing without prior scout/read passes. | Run a quick read-only scan first so edits start with context. |
| **`[STALE SYMBOL]` in `Handoffs` / `Relays`** | Referenced symbol changed since the note or handoff was posted. | Re-read the updated symbol slice before acting on that entry. |
| **Session approaches `220`–`300` steps** | Context window is accumulating stale diffs. | Commit clean work, review gallery captures, and roll over to a fresh Step-0 chat. |

---

## Mobile, Foldable & Desktop Tips

Overwatch Studio adapts automatically across viewports without hiding core controls:

- **On Phones (`390×844`, `<= 679px`):** The `46px` global Row 1 keeps **`Home`**, the **`Ctrl+K` `Projects`** switcher, global **`Launch Card`**, and the **Bell** at the top, the Row 2 control bar flex-wraps cleanly across **`MTD`** / **`30d`** controls, the **`Step` / `Tok`** metric toggle, and actions without crowding, and the `56px` bottom dock pins the `v5.6.0` 6-tab navigation (**`Analytics · Billing · Handoffs · Relays · Docs · Git`**) symmetrically under your thumb at both **`Home`** and any **`Selected Project`**. **`Subscription Break-Even & Tier Comparison`** and **`Session & Wave Cost Ledger`** fit without horizontal scroll, **`Docs & Captures`** uses the single **`Tasks · Plan · Handoff · Workflows · Captures`** sub-bar, and touch tap-to-pin plus **`Active Session`** / **`Project Scratchpad`** batch uploads work on-device.
- **On Foldables & Tablets (`860×1080`):** The `38px` Row 2 sub-nav sits cleanly beneath Row 1, the 4-tile KPI strip and **`Billing Metrics`** summary tiles pair into balanced rows, tables preserve clean alignment for caliper carets and range whiskers, and **`Docs & Captures`** supports **`Split with Captures`** beside a single-column gallery.
- **On Desktop & Widescreen (`1440×900`):** Jump across scopes via **`Home`** or **`Ctrl+K` `Projects`**, use the quiet **`G XX% · P XX%`** pill when scoped to jump right to Pacers without clearing scope, and move cleanly across **`Analytics`**, **`Billing Metrics`**, **`Handoffs`**, **`Relays`**, **`Docs & Captures`**, and **`Git`** with **`Split with Captures`** side-by-side.

> **Safe Offline Preview:** Need to test a layout or show Overwatch Studio without connecting a live workstation? Open `/web?demo=1`—the `DEMO` pill in **Live Quota & Burndown** indicates preview data with zero live lease or workspace exposure.
