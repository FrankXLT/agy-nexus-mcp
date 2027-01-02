# Reading Overwatch Studio

Overwatch Studio (`/web`, or `/web?demo=1` for an offline preview) turns raw IDE transcripts, quota probes, and session artifacts into one calm **Unified Scope Cockpit** across phone, foldable, tablet, and desktop screens.

This tour walks through Overwatch Studio `v5.6.7` from top to bottom—what each view displays, how to read trends in seconds, and what action to take when a signal shifts.

![Overwatch Studio Desktop Analytics](assets/dashboard-desktop.png)

<details>
<summary><strong>Mobile Analytics View</strong></summary>

![Overwatch Studio Mobile Analytics](assets/dashboard-mobile.png)

</details>

---

## 1. Unified Scope Cockpit, Navigation & Settings

At the top of every Studio view sits a two-row sticky header tuned for desktop pointers, tablets, and mobile touch:

- **Row 1 — Global Scope Header (`46px`):** Shows the **AGY-NEXUS** **`Home`** button beside the searchable **`Ctrl+K` `Projects`** switcher for jumping between **`Home`** (`All Projects`) and any **`Selected Project`**. When scoped to a project, a **`G XX% · P XX%`** pill jumps straight to **Pacers** without clearing your project scope, paired with **`Launch Card`**, **Bell**, **User Profile**, and **Lock**.
- **Row 2 — Scope-Symmetric 6-Tab Sub-Navigation (`38px` / `56px` Mobile Dock):** Desktop and tablet screens render **`Analytics`**, **`Billing Metrics`**, **`Handoffs`**, **`Relays`**, **`Docs & Captures`**, and **`Git`** at both **`Home`** and any **`Selected Project`**. Phones (`390px`, `<= 679px`) pin all 6 tabs in a `56px` bottom dock while wrapping Row 2 controls cleanly.
- **Calendar, Time Span, Demo Loader & Slim SWR Cache:** Step backward or forward across **MTD**, **QTD**, **YTD**, **30d**, **90d**, **52w**, or **Last Month** (`<` and `>`). Widescreen monitors (`1440px–2560px`) unlock **`YTD` / `52w` @ `1d`** and **`QTD` / `90d` @ `6h`** (`<= 420` buckets). **`Analytics`** locks the metric toggle to **`Steps · Tokens`** while **`Billing Metrics`** owns `100%` of financial views. Live logins skip loading the heavy demo bundle (loaded on demand only for `?demo=1`), and a slim warm SWR reload cache keeps page reloads and span switches snappy without stale payload bloat.
- **Circular Plot Info Popovers (`i`):** All **10** Studio chart cards (**Activity Heatmap**, **Live Quota & Burndown**, **Workload Over Time**, **Daily Cost**, **Run Cost Map**, **Efficiency Map**, **Step Scale & Pace Deviation**, **MCP Wire Footprint**, **Activity by Hour of Day**, and **Model & Connection Errors**) include an **`i`** button opening a `420px` context-aware popover with **What It Answers**, **Healthy Zone & Guides**, **Formula / Scale** chips, **Quick Controls**, and an **`Open Full Plot Guide in Settings →`** deep-link.
- **Notice Bell & Centered Three-Group User Profile Overlay:** The **Bell** gathers unread Price Book diffs, unmapped model alerts, and `@gemini Requests`. Opening the **User Profile overlay** shows three groups (collapsing into a section picker below `780px`) with a **`Lock Studio`** footer button:
  - **Account and Access:** Passkeys, **`Standing Read-Only`**, **Pending Approval Window** (`15m | 30m | 1h`), **`Timed Write & Handoff`** lease tiers (`2h · 4h · 8h` and `1h · 2h · 4h` idle revisit), live **Active Leases** cards, **Lock All Leases**, and in-place Passkey re-authentication plus **Review Active** fallback on `/web/approve`.
  - **Settings:** **Appearance** (four themes—**Quiet Maritime**, **Nordic Fjord**, **Editorial Jade**, and **Crisp Telemetry**—across **Light**, **Dark**, and **Auto** modes; **`Balanced`** vs. **`Compact`** density; **`Sharp` · `Subtle` · `Rounded`** corners; Clock, Date, and USD Number Style), **Notifications** (5 event triggers, Web Push, Webhooks), **Budget & Pricing** (`5h`/`7d` API limits and monthly plan/credit overrides), and **Security and Timeouts**.
  - **System and Community:** **Updates and Health**, **Newsfeed**, **Support and Glossary** (housing the full in-app **Plot Types Guide**), and **About** version info.

> **What to Try When It Shifts:** An active **Bell** badge means an actionable notice is waiting—check **`Relays` → `@gemini Requests`** or Price Book diffs before launching new waves. Toggle **`Steps · Tokens`** on **`Analytics`** to separate step spikes from heavy token/cache volume, then open **`Billing Metrics`** to audit USD spend.

---

## 2. Tab 1 (`Analytics`): Operational KPIs, Live Quota Pacers & Tab 2 (`Billing Metrics`)

Overwatch Studio keeps operational telemetry (**`Analytics`**) cleanly separated from financial reporting (**`Billing Metrics`**) at both **`Home`** and **`Selected Project`** scopes:

- **Operational `Analytics` KPI Strip (`Steps · Tokens`):**
  - **At `Home` (`All Projects`):** **`Steps & Tools`**, **`Tokens & Cache`** (with compact `k`/`M`/`B` billion-token formatting such as `1.48B` or `22.17B`), **`Live Pool Headroom`**, and **`Use in IDE`** (paired with the 4-line **`Launch Card`** popover).
  - **When `Scoped` to a Project:** **`Project Throughput`**, **`Tokens & Cache`**, **`Session & Context Health`**, and **`Workspace MCPs`**.
- **Live Quota & Burndown (`5-Hour` & `7-Day` Pacers + Scoped Pacer Bar):** Side-by-side **5-Hour** and **7-Day** pacers (stacked on phones; compact 1-row bar when **`Scoped`**) plot solid **Actual** curves alongside dotted **Active Average** and dashed **Expected** trajectories toward reset countdowns (`2h 51m`, `4d 2h`). Tap any footer row (**Google Pool**, **Partner Pool**, **Gemini API**) to solo or mute it; expired idle buckets roll to **`100%` (`Standby`)**, while a linear projection dipping below **`20%`** turns its dashed tail red (`Exp @ +5h` / `Exp @ +7d`).
- **Tab 2 — `Billing Metrics` (`100%` Financial, `USD`-Only):** Under a header **`USD`** badge and dynamic drift timestamp:
  - **At `Home` (`All Projects`):**
    1. **4 Financial KPIs:** **`Market Value`** (public retail list-price token value across IDE + API, paired with your `Nx Ultra` multiplier badge), **`Your Actual Spend`**, **`Net Savings`** (**`Market Value`** minus Actual Spend), and **`Metered API Burn`**.
    2. **`Subscription Break-Even & Tier Comparison`:** 5-column monthly table (**`Plan + Credits + API = Grand Total per Month`**) comparing your **`CURRENT`** tier against `Ultra 20x`, `Ultra 5x`, `Pro 1x`, `Plus`, and collapsible **Inactive Tiers**.
    3. **`Gemini API Budget Governor & Price Book`:** Tracks `5h` and `7d` API headroom beside effective-dated `Price Book` rates.
    4. **Clickable `Client & Project Cost Breakdown`:** Ranked table distinguishing **`Market Share`**, **`API Cost`** (actual metered API spend), and **`Market Value`** (public retail list-price equivalent). Click any project row to scope into its client billing view.
    5. **`Daily Cost`:** Stacked daily `$` chart switching **`Models | Projects`** and **`Direct API`** vs. **`Market Value`** across Top-10 project colors + grayscale **`Other Projects`** and **`Deprecated Models`**, with full uncut desktop tables.
    6. **`Run Cost Map`:** Placed beneath **`Daily Cost`**, plotting `1 dot = 1 run` (up to `10,000` runs) across **`Models`**, **`Subagents`** (with a **`MODEL (+N)`** column showing each role's primary model and `+N` extra models), and **`Projects`** (or **`Sessions`** when scoped) on locked X/Y scales. Choose **`Cost vs. Tokens`** (log Market Cost vs. log Tokens per Run, with 45° **Effective $/1M Tokens** contours toggled via **`Contours`**) or **`Cache Rate vs. Cost`** (`0%–100%` Cache Hit Rate with **`94%`** target guide vs. log Market Cost). Supports **`Runs | Off`**, **`Combined | L-M-H`**, zero ghost dots on solo with `Y/Q/M/W/D -> 7d -> 5h` trend chains, and an uncut 9/10-column sortable desktop table.
  - **When `Scoped` to a `Selected Project`:** Shows **`Project Market Value`**, **`True Allocated Project Cost`**, **`Prompt Cache Savings`**, **`Project Unit Economics`**, **`Session & Wave Cost Ledger`** (with **`Copy Client Summary`**), and **`Project Model Rate Card Breakdown`**.

![Overwatch Studio Home Billing Metrics](assets/billing-desktop.png)

![Overwatch Studio Scoped Per-Project Client Billing](assets/billing-client-desktop.png)

<details>
<summary><strong>Mobile Billing Metrics View (<code>390px</code>)</strong></summary>

![Overwatch Studio Mobile Billing Metrics](assets/billing-mobile.png)

</details>

- **`Tok / Step Trend Bar` & Caliper Share Bars (`▾` / `│` / `△`):** **`Workload Over Time`** and **`Daily Cost`** tables render a single-direction **`Tok / Step Trend Bar`** (`7d` vertical guide tick `│` plus `5h` top drift caret `▾`, tinted amber when `>= +12%` heavier or teal when `<= -10%` leaner, omitted when idle), while **`Run Cost Map`** and **`Efficiency Map`** pair a filled **`▾` (`5h`)** caret above the bar with a hollow **`△` (`7d`)** caret below it across `0–50%`, `0–75%`, or `0–100%` scales.

> **What to Try When It Shifts:** If a pacer tail turns red (`< 20%`), pause non-urgent IDE waves or shift bounded tasks to **Background API Run**. If **`Net Savings`** dips or **`API Cost`** rises on **`Billing Metrics`**, inspect **`Subscription Break-Even & Tier Comparison`** and **`Client & Project Cost Breakdown`** to see which repository drove the spend.

---

## 3. Calendar-Year Heatmaps, Range Whiskers & Trimmed Stacked Bar Charts

- **Activity Heatmap (`Jan 1 – Dec 31` vs. Trailing `52w`):** Displays the full calendar year whenever `MTD`, `QTD`, or `YTD` is active, or trailing `52w` in **`Rolling`** mode (`26w` on phones). Widescreen monitors (`1440px–2560px`) cap heatmap cells at `18px` while roughly doubling analytical chart heights.
- **Trimmed Stacked Bar Charts (`Workload Over Time` & `Daily Cost`):** Leading and trailing zero-activity days are trimmed automatically while intermixed quiet days stay visible.
- **Activity by Hour of Day & Table Range Whiskers:** Hourly charts and **`Workload Over Time`** tables share one range whisker visual: a **`Min–Max` / `Min–Peak`** span bar, vertical **`│`** active average mark, and **`●`** (`Last 24h` / latest run) or hollow **`○`** (idle `24h`).

> **What to Try When It Shifts:** When **`●`** jumps past **`│`** toward the peak edge, check whether a session ran past `220`–`300` steps without rolling over or hit repeated edit loops.

---

## 4. Unified `Workload Over Time` Breakdown

**`Workload Over Time`** combines a stacked chart with uncut desktop tables behind a **`Models | Subagents | Projects`** (`Sessions` when scoped) switcher, **`Combined | L-M-H`** complexity toggle, pure **`Calls`**, **`B`** billion-token formatting (`1.48B`, `22.17B`), and a dedicated right-aligned sortable **`Errors`** column:

- **`Combined` vs. `L-M-H`:** **`L-M-H`** steps hues by difficulty (**`H`** `100%`, **`M`** `68%`, **`L`** `38%` + hatch) so low-difficulty work landing on heavyweight tiers stands out immediately.
- **`Models` View:** Groups **Google** and **Partner** rows with target guides, `▾ Avg Quota` / `▾ Lowest Quota` overlays, and a collapsible **`Deprecated Models`** toggle.
- **`Subagents` View:** Separates **`RW`** surgeons from **`RO`** scouts across the `12`-role roster, surfaces **`Intended vs. Actual`** badges, flags `>120` step runs or `2.5x` burn outliers, and collapses ad-hoc roles cleanly.
- **`Projects` / `Sessions` View:** Colors your **Top-10 active projects** and folds older repositories into grayscale **`Other Projects`**.

> **What to Try When It Shifts:** If **`RW`** surgeon calls climb without **`RO`** scout passes, run a quick read-only scan first. If **`>120`** flags appear, narrow future handoffs to `1–2` owned files.

---

## 5. Efficiency & Rework & Engineering Health

Beneath **Live Quota & Burndown** sit 4 deterministic **Efficiency & Rework** KPI tiles, followed by **`Efficiency Map`**, **`Step Scale & Pace Deviation`**, **`MCP Wire Footprint`**, scoped **`Provider & Stream Errors`**, and **`Code Health`**:

| Indicator | What You Are Looking At | What to Try When It Shifts |
| :--- | :--- | :--- |
| **First-Pass Clean %** | Edits completed without rework loops (`100% - (rework_loops / edit_ops)`). | Tighten handoff specs and narrow scope to `1–2` files. |
| **Edits per File per Session** | Mean edit passes per unique touched file across edited sessions. | Split large waves or switch pools if a model stalls. |
| **KB Read per Edit** | Average context kilobytes read before each edit operation. | Fetch single-symbol outlines before reading full files. |
| **Tool Success %** | Percentage of tool calls completing without failed steps. | Inspect failing calls or open **Disconnect Detail Drawer**. |

### Efficiency Map

![Overwatch Studio Efficiency Map Scatter](assets/plot-efficiency-scatter.png)

- **What You Are Looking At:** Pure **Cache Hit Rate (`0%–100%` locked Y-axis) vs. log-scaled Tokens per Run** (`1 dot = 1 run`, up to `10,000` runs across the full selected span regardless of `6h`–`1mo` bar resolution) across **`Subagents` | `Models` | `Projects`** (`Sessions` when scoped), with top-edge dashed **Uncached Equivalent** contours toggled via **`Contours`** and **`CACHE %`** highlighted. Toggle **`Runs | Off`** and **`Combined | L-M-H`** above the uncut 9/10-column sortable table (**`First-Pass Clean`**, **`Cache %`**, **`Runs`**, **`Rework`**, **`Avg Steps`**, **`Sec / Step`**, **`Median Run`**, and **`Projects`** **`Actions`**).
- **How to Read Trends in 3 Seconds:** **`Combined`** stamps a single-letter **`Y` / `Q` / `M` / `W` / `D`** span center ring (`L`/`M`/`H` in **`L-M-H`**). Soloing any row or ring hides unselected dots (**zero ghost dots on solo**) and traces an anchored **`Y/Q/M/W/D -> 7d -> 5h`** trajectory ring chain. Moving **down-and-left** across dashed top-edge contours is a **True Lean Win** (lower full-price token burn even if shorter prompts trim cache `%`).
- **What to Try When It Shifts:** If runs drift **down-and-right** into hotter Uncached Equivalent contours or **`▾ 5h`** drops below the **`94%`** First-Pass Clean guide tick, shorten prefixes, trim stale context, or tighten handoff scope.

### Step Scale & Pace Deviation

- **What You Are Looking At:** Standalone swimlane scatter plotting per-run step scale and execution pace deviation across table-synced rows and contiguous family-grouped **`H → M → L`** complexity tiers, with a mixed-lane untimed bottom rail, density-softened rework rings, expandable **`Other Projects (N)`** beyond the top 12 projects, and a **`span center`** / **`L-M-H`** badge legend matching **Efficiency Map**. A single consolidated **`Target Zones`** toggle (default **ON**—replacing the old `Zones` warning hatches and separate `Limits` button—alongside **`Envelope`** default **OFF** and **`Trajectories`**) renders a calm deterministic 2D emerald-tinted **Approved Target Zone** runway per Subagent role and Model effort tier: horizontally from the approved step floor to the configured max step cap, and vertically from **`-2.0s` to `+1.5s`** in **Seconds** mode or **`0.5×` to `1.35×`** base pace in **Ratio** mode (untimed rows show a centerline horizontal step-range bracket).
- **How to Read Trends in 3 Seconds:** With **`Trajectories`** enabled, labeled **`Y/Q/M/W/D/S`**, **`7d`**, and **`5h`** circular trajectory pucks (and **`L`/`M`/`H`** badges in **`L-M-H`**) with a contrast halo track recent cadence inside each emerald-tinted **Approved Target Zone** runway. Dots **left** of the box signal tier overkill on tiny tasks, **right** of the box signal step-cap overruns, and **above** the box signal child dispatch wait or context stall drag; hovering or tapping reveals exact step bounds, pace ceiling, and 1-decimal in-bounds run share with zero 15-run minimum cutoff.
- **What to Try When It Shifts:** When **`Y/Q/M/W/D/S → 7d → 5h`** trajectory pucks or run dots drift **left** (tier overkill—route tiny tasks to lighter tiers), **right** (step-cap overruns—tighten handoff scope), or **above** a lane's **Approved Target Zone** (child dispatch wait or context stall drag), hover/tap the zone for exact bounds and in-bounds share, toggle **`Trajectories`** or **`Envelope`** to inspect trend paths vs. the broader outer scatter envelope, or inspect untimed runs in the bottom rail.

### MCP Wire Footprint (`Hosted 20 KB Ceiling vs. Uncapped Local IDE`)

![Overwatch Studio MCP Wire Footprint Scatter](assets/plot-mcp-wire-scatter.png)

- **What You Are Looking At:** Full-span **`1 dot = 1 tool call`** scatter (up to `10,000` stratified calls, prioritizing every hosted `> 20 KB` call) separating **Hosted Gemini** Web/Mobile/Cloud MCP responses—carrying the real **`20 KB`** ceiling (**emerald green** `<= 20 KB`, **high-contrast red** `> 20 KB` drawn on top)—from uncapped **Local Antigravity IDE** calls such as **`agy-praxis`**, which have no `20 KB` cap and stay **calm steel-blue** at every payload size. Includes **`All | Gemini Cap | Local IDE`** transport pills (auto-zoomed around `20 KB` in **`Gemini Cap`**), clickable per-server pills (`agy-nexus`, `agy-praxis`, etc.), **`Auto-Zoom | Full Scale`**, a sortable **`Top MCP Sub-Tools`** table (`Sub-Tool`, `Calls`, `P50 / P95 ms`, `P50 / P95 KB`, and `Gemini <20 KB` showing muted `—` on local-only IDE rows) where tapping rows (single or multi-select) plots labeled **`M`** median `(P50 ms, P50 KB)` anchor rings, plus a per-client handshake strip, collapsed **`Configured IDE MCP Servers`**, and **`Recent MCP Wire Calls`**.
- **How to Read Trends in 3 Seconds:** In **`Gemini Cap`**, green dots below **`20 KB`** confirm lean hosted Gemini envelopes while red dots above **`20 KB`** flag hosted calls breaching the cap; steel-blue **Local IDE** dots have no `20 KB` limit at any size.
- **What to Try When It Shifts:** If red hosted Gemini dots appear or **`Gemini <20 KB`** dips, filter to **`Gemini Cap`**, tap the sub-tool row to check its **`M`** median anchor, switch agents to single-symbol outlines instead of full-file reads, or disable unused servers in **`Configured IDE MCP Servers`**.

- **Scoped `Provider & Stream Errors` & `Code Health`:** Tracks 429 limits, 5xx errors, and stream drops (via **Disconnect Detail Drawer**) alongside module-size and symbol coverage at the bottom of **`Analytics`**.

---

## 6. Cockpit Views: `Handoffs`, `Relays` & `Docs & Captures`

Use Row 2 (desktop/tablet) or the `56px` mobile bottom dock to move between **`Handoffs`**, **`Relays`**, and **`Docs & Captures`**:

![Overwatch Studio Desktop Workspace](assets/workspace-desktop.png)

<details>
<summary><strong>Mobile Workspace View</strong></summary>

![Overwatch Studio Mobile Workspace](assets/workspace-mobile.png)

</details>

- **`Docs & Captures`:** Header-scoped **`Session ID`** + **`Copy ID`**, consolidated **`Tasks · Plan · Handoff · Workflows · Captures`** sub-bar, **`Split with Captures`**, **`Active Session`** vs. **`Project Scratchpad`** batch uploads, **Contact Sheet** (**2 / 4 / 8**), and tap-to-pin lightbox markers (**`#1`**, **`#2`**, **`#3`**) at exact `(x_pct, y_pct)` coordinates without forcing a text prompt.
- **`Handoffs` & `Session Run Inspector`:** Review **`Handoff Queue`** tickets (`STAGED`, `IN_WORK`, `COMPLETED`, `SUPERSEDED`), **`[STALE SYMBOL]`** badges, **`Copy Technical Note`**, and per-project run timelines.
- **`Relays`:** Scan **`Project Status`** (`Working:` / `Up Next:`) and filter **`@<group>`**, **`Directed`**, **`@gemini`**, **`Unread Only`**, and **`Show History`** notes.

> **What to Try When It Shifts:** When a session approaches `220`–`300` steps or shows aging handoffs, commit clean work, drop `#1`–`#3` lightbox pins if reviewing UI, and roll over to a fresh Step-0 chat.

---

## Guide to Overwatch Plot Types

All **10** Studio chart cards feature a `420px` **`i`** popover and link into **System and Community → Support and Glossary**. Explore any chart safely in `/web?demo=1`, which loads the depersonalized demo snapshot on demand.

### 1. Live Quota & Burndown Pacers (`5-Hour` & `7-Day`)

![Three-Curve Quota Pacer](assets/trend-quota-pacer.svg)

- **What You Are Looking At:** Side-by-side **5-Hour** and **7-Day** quota remaining `%` curves across **Google Pool**, **Partner Pool**, and **Gemini API**.
- **How to Read Trends in 3 Seconds:** Compare the solid **Actual** line against dotted **Active Average** and dashed **Expected** pace to reset; if projected remaining `%` dips below **`20%`**, the dashed tail turns red (`Exp @ +5h` / `Exp @ +7d`).
- **What to Try When It Shifts:** Tap a pool row to solo it; if a tail turns red, pause non-urgent IDE waves or route bounded work to **Background API Run** or the healthier pool.

### 2. Caliper Share Bars & Dual Momentum Triangles (`▾ 5h` & `△ 7d`)

![Share-Bar Momentum Triangles](assets/trend-share-triangles.svg)

- **What You Are Looking At:** Row-level **`Market Share`** / share bars inside **`Run Cost Map`** and **`Efficiency Map`** (whereas **`Workload Over Time`** and **`Daily Cost`** tables use the single-direction **`Tok / Step Trend Bar`** with a `7d` `│` guide tick and amber/teal `5h` `▾` drift caret).
- **How to Read Trends in 3 Seconds:** Filled **`▾` (`5h`)** above the bar tracks recent short-window share while hollow **`△` (`7d`)** below tracks the weekly baseline; **`Efficiency Map`** adds a **`94%`** First-Pass Clean guide tick.
- **What to Try When It Shifts:** When **`▾ 5h`** races ahead of **`△ 7d`**, inspect that lane for retry loops or sudden bursts; when **`▾ 5h`** drops left of **`△ 7d`** and **`94%`** on First-Pass Clean, tighten handoffs before launching more waves.

### 3. `Efficiency Map` & Billing `Run Cost Map` (Scatter Chains & Contours)

![Scatter Trend Chain and Dashed Guides](assets/trend-scatter-contours.svg)

- **What You Are Looking At:** Individual-run scatters (`1 dot = 1 run`, up to `10,000` plotted) on locked X/Y scales: **`Efficiency Map`** (pure **Cache Hit Rate `0%–100%` vs. log Tokens** per Run with top-edge dashed **Uncached Equivalent** contours + `Contours` toggle) and Billing **`Run Cost Map`** (`Cost vs. Tokens` with 45° **Effective $/1M Tokens** contours + `Contours` toggle; `Cache Rate vs. Cost` **`0%–100%`** with **`94%`** guide, plus **`MODEL (+N)`** on **`Subagents`**).
- **How to Read Trends in 3 Seconds:** `Y`/`Q`/`M`/`W`/`D` center rings mark cohort medians; soloing hides background dots completely (**zero ghost dots**) and draws **`Y/Q/M/W/D -> 7d -> 5h`** trend vectors. Down-left on **`Efficiency Map`** means leaner token burn across Uncached Equivalent contours; down-right on **`Cost vs. Tokens`** means lower unit `$/1M`; above **`94%`** on **`Cache Rate vs. Cost`** separates healthy cached runs from uncached leaks.
- **What to Try When It Shifts:** Watch for solo chains drifting down-and-right into hotter Uncached Equivalent contours or high-cost runs sitting below **`94%`** cache rate—adjust model routing (`MODEL (+N)`), shorten prefixes, trim stale context, or split marathon runs.

### 4. `Step Scale & Pace Deviation` (Swimlane Scatter)

- **What You Are Looking At:** Standalone swimlane scatter plotting per-run step scale and execution pace deviation with table-synced row ordering and contiguous family-grouped **`H → M → L`** tiers, a mixed-lane untimed bottom rail, density-softened rework rings, expandable **`Other Projects (N)`** beyond top 12, and a **`span center`** / **`L-M-H`** badge legend matching **`Efficiency Map`**. A single consolidated **`Target Zones`** toggle (default **ON**, replacing old `Zones` hatches and separate `Limits`, alongside **`Envelope`** default **OFF** and **`Trajectories`**) draws a deterministic 2D emerald-tinted **Approved Target Zone** runway per Subagent role and Model effort tier (horizontal: approved step floor to configured max step cap; vertical: **`-2.0s` to `+1.5s`** in Seconds mode or **`0.5×` to `1.35×`** base pace in Ratio mode; untimed rows show a centerline horizontal step-range bracket).
- **How to Read Trends in 3 Seconds:** With **`Trajectories`** on, labeled **`Y/Q/M/W/D/S`**, **`7d`**, and **`5h`** circular trajectory pucks (and **`L`/`M`/`H`** badges in **`L-M-H`**) with a contrast halo highlight shifts against each lane's emerald-tinted **Approved Target Zone**. Left of the box = tier overkill on tiny tasks, right = step-cap overruns, above = child dispatch wait or context stall drag; hovering/tapping displays exact step bounds, pace ceiling, and 1-decimal in-bounds run share with zero 15-run minimum cutoff.
- **What to Try When It Shifts:** When **`Y/Q/M/W/D/S → 7d → 5h`** trajectory pucks or rework rings drift **left** (down-tier tiny tasks), **right** (narrow handoff scope before step caps), or **above** an **Approved Target Zone** (investigate child dispatch wait or context stall drag), hover/tap the zone for exact bounds and 1-decimal in-bounds share, toggle **`Trajectories`** or **`Envelope`** vs. full outer spread, or check the untimed bottom rail.

### 5. Unified `Workload Over Time` & Billing `Daily Cost`

- **What You Are Looking At:** Stacked daily/hourly bars across **`Models | Subagents | Projects`** (`Sessions` when scoped) with **`Combined | L-M-H`** difficulty stepping on **`Workload Over Time`** and **`Direct API`** vs. **`Market Value`** on **`Daily Cost`**, paired with uncut desktop tables (`B` billion-token labels, **`API Cost`** vs. **`Market Value`**, and sortable **`Errors`**).
- **How to Read Trends in 3 Seconds:** Look for **`L-M-H`** light-hatched low-difficulty bars stacking on flagship models, Top-10 project color shifts, or rising **`Errors`** counts.
- **What to Try When It Shifts:** Sort by **`Errors`** to isolate failing lanes, or re-route routine `L` tasks to lighter models.

### 6. Calendar-Year Activity Heatmap, `MCP Wire Footprint` & Errors

![MCP Wire 20 KB Ceiling](assets/trend-wire-ceiling.svg)

- **What You Are Looking At:** Palette-synced **`Jan 1 – Dec 31`** / **`52w`** Activity Heatmap (`18px` max cell on widescreen), full-span **`MCP Wire Footprint`** (`1 dot = 1 tool call`, up to `10,000` plotted against the **`20 KB`** ceiling with `Handshakes excluded`), and 5-category **Model & Connection Errors**.
- **How to Read Trends in 3 Seconds:** Steady heatmap streaks signal sustainable cadence while isolated dark cells mark marathon bursts; wire dots staying safely below the dashed **`20 KB`** ceiling confirm lean MCP envelopes.
- **What to Try When It Shifts:** Disable heavy unused servers in **`Configured IDE MCP Servers`**, request single-symbol outlines when wire dots climb near **`20 KB`**, and open **Disconnect Detail Drawer** on stream drops.

### 7. `Activity by Hour of Day` (`Manual vs. Automated` & `By Model`)

- **What You Are Looking At:** Hourly cadence breakdown switching between **`Manual vs. Automated`** (default) and **`By Model`**, paired with a **`Next 5h Reset`** pin and **`Automated %`** daypart share bars.
- **How to Read Trends in 3 Seconds:** **`Manual vs. Automated`** contrasts interactive IDE activity against automated/background runs across the 24-hour clock while **`Automated %`** daypart share bars track each daypart's automation mix, and the **`Next 5h Reset`** pin marks the upcoming 5-hour quota reset boundary; switch to **`By Model`** to inspect hourly model distribution.
- **What to Try When It Shifts:** If automated runs cluster right before the **`Next 5h Reset`** pin while pool headroom is tight, stagger scheduled waves into quieter dayparts or rebalance model selection in **`By Model`**.

---

## Signal-to-Action Quick Reference

| Studio Signal | What It Means | What to Try When It Shifts |
| :--- | :--- | :--- |
| **Bell badge > 0** | Unread Price Book diff, unmapped model, or `@gemini Requests`. | Open Bell or **`Relays` → `@gemini Requests`**. |
| **Wire dots near `20 KB` / high Schema KB** | Heavy tool payloads or server schemas in **MCP Wire Footprint**. | Disable unused MCPs in **Configured IDE MCP Servers** and read single symbols. |
| **Pacer tail turns red (`< 20%`)** | Current burn pace projects exhausting that pool before reset. | Pause non-urgent IDE waves, use **Background API Run**, or switch pools. |
| **`Net Savings` dips / `API Cost` jumps** | Spend or projected spillover exceeds plan headroom. | Review **`Subscription Break-Even`** and **`Client & Project Cost Breakdown`**. |
| **`▾ 5h` spikes past `△ 7d`** | Short-term burst on one project, model, or subagent role. | Inspect that lane for retry loops or unrolled marathon sessions. |
| **`RW` climbs with near-zero `RO`** | Surgeons are editing without prior read-only scout context. | Run a quick read-only scan before launching edit waves. |
| **`[STALE SYMBOL]` in `Handoffs` / `Relays`** | Referenced symbol changed after the entry was posted. | Re-read the updated symbol slice before acting. |
| **Session approaches `220`–`300` steps** | Context window is accumulating stale diffs. | Commit clean work, review gallery captures, and roll to Step 0. |

---

## Mobile, Foldable & Desktop Tips

- **On Phones (`390×844`, `<= 679px`):** `46px` Row 1 keeps **`Home`**, **`Ctrl+K` `Projects`**, **`Launch Card`**, and **Bell** pinned; Row 2 wraps cleanly; the `56px` bottom dock holds all 6 tabs; break-even and cost tables fit without horizontal scroll.
- **On Foldables & Tablets (`860×1080`):** `38px` Row 2 sub-nav sits cleanly beneath Row 1, KPI tiles pair neatly, and **`Docs & Captures`** supports **`Split with Captures`**.
- **On Desktop & Widescreen (`1440px–2560px`):** Heatmap cells stay compact (`18px` max) while analytical plots roughly double in height, **`YTD` / `52w` @ `1d`** and **`QTD` / `90d` @ `6h`** unlock, and desktop tables display uncut columns.

> **Safe Offline Preview:** Open `/web?demo=1` anytime to load the depersonalized demo snapshot on demand with zero live lease or workspace exposure.
