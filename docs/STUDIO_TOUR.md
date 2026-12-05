# Reading Overwatch Studio

Overwatch Studio (`/web`, or `/web?demo=1` for an offline preview) turns raw IDE transcripts, quota probes, and session artifacts into one calm control room across phone, foldable, tablet, and desktop screens.

This tour walks through Overwatch Studio from top to bottom—what each surface displays and what practical action to take when a signal shifts.

![Overwatch Studio Desktop Analytics](assets/dashboard-desktop.png)

<details>
<summary><strong>Mobile Analytics View</strong></summary>

![Overwatch Studio Mobile Analytics](assets/dashboard-mobile.png)

</details>

---

## 1. Top Status Bar, Pool Pills & 4-Theme / Viewport Controls

At the top of every Studio view sits a sticky control bar tuned for both desktop pointers and mobile touch:

- **Navigation & Scope Rail** — The left drawer button opens the project and session rail (pinning inline on desktop or sliding out over mobile/tablet views). Beside the **AGY-NEXUS** brand sit the three primary views: **Analytics**, **Workspace** (with active session count), and **Relay** (with unread count).
- **Period & Metric Controls** — Step backward and forward across **MTD**, **QTD**, **YTD**, **30d**, **90d**, **52w**, or **Last Month** (`<` and `>`), and switch every chart and table between **Steps**, **Tokens**, and **$ Cost** (`Step` / `Tok` / `$` on mobile).
- **Notice Bell, About, Settings & Lock** — The **Bell** gathers unread Price Book updates, unmapped model alerts, and `@gemini` Relay pings. **Settings** groups controls into four tabs:
  - **Appearance:** Four palettes (**Quiet Maritime**, **Nordic Fjord**, **Editorial Jade**, and high-contrast **Crisp Telemetry**) across **Light**, **Dark**, and **Auto** modes.
  - **Security:** Passkey sign-in/management, default **Max Lease** (`1h`–`12h`) and **Idle Revisit** (`15m`–`2h`) timers, per-chat **Active Leases** cards, and **Lock All Leases**.
  - **Notifications:** Bell, browser alert, Web Push, and webhook triggers.
  - **Budget & System:** Editable `5h` and `7d` **Gemini API Budget** caps and bridge diagnostics.

> **Practical action when it shifts:** An active **Bell** badge means there is an actionable notice waiting—check for upward `@gemini` Relay requests or Price Book updates before starting new work. Switching between **Steps**, **Tokens**, and **$ Cost** quickly reveals whether a spike came from step volume or heavy token/cache usage.

---

## 2. Dual-Pool Reset Clocks, Pacers & `5h` / `7d` Caliper Share Bars (`▾` / `△`)

Directly below the top bar, the four-tile summary strip and **Live Quota & Burndown** card keep capacity pacing clear at a glance:

- **Four-Tile Summary Strip** — Summarizes **Steps and Tools**, **Tokens and Cache**, **Estimated API Value** (with your subscription multiplier badge), and **Pool Split**, which compares your **Gemini vs. Partner** share against your plan target (`Target 90/10` on `Ultra 20x`, `Target 75/25` on `Ultra 5x`).
- **Dual-Pool Pacers (`5-Hour Pacer` & `7-Day Pacer`)** — Displayed side by side on desktop and stacked on phones, both pacers plot **Solid Actual**, **Dotted Active Avg**, and **Dashed Expected** trajectories across the active reset window:
  - Click or tap any footer row (**Google Pool**, **Partner Pool**, or **Gemini API**) to solo or mute that pool across both charts.
  - Each row shows `% remaining` (or `$ remaining`) alongside its reset countdown (`2h 51m`, `4d 2h`). Expired buckets with zero post-reset usage roll automatically to **`100%` (`Standby`)**, while fresh cycles show **`Cold Start`** or **`Early Refill`** when applicable.
  - When a projected curve dips below **`20%`**, its dashed tail turns red with an `Exp @ +5h` / `Exp @ +7d` exhaustion estimate.
- **`5h` and `7d` Caliper Share Bars (`▾` and `△`)** — Inside **Model Workload**, **Subagent Workload**, and **Top Projects**, each row pairs a filled downward **`▾` (`5h`)** caret above the bar with a hollow upward **`△` (`7d`)** caret below, joined by subtle previous-window tethers across clean `0–50%`, `0–75%`, or `0–100%` scales.

> **Practical action when it shifts:**
> - If **Pool Split** drifts far from target, steer upcoming tasks toward the under-used pool before weekly limits tighten.
> - If a **5-Hour** or **7-Day Pacer** expected tail turns red below `20%`, pause non-urgent IDE waves, move closeout reviews onto **Gemini API**, or fail over eligible work to the healthier pool.
> - If a **`▾ 5h`** caret surges far ahead of **`△ 7d`** on a single project or role, inspect that lane for a short-term retry loop.

---

## 3. Rolling Window Range Whiskers & Activity Heatmaps

Mid-page charts track cadence across hours, days, and rolling weeks:

- **Activity Heatmap** — Displays a trailing 53-week grid on desktop/tablet and a compact 26-week grid on phones (with an optional full-year toggle). Active days within the selected timeframe render in four blue intensity quartiles, out-of-window days shift to neutral grayscale, stepped dividers mark month boundaries, and tapping any square updates the pinned date summary below.
- **Activity by Hour of Day & Table Range Whiskers** — Both the hourly chart and **Top Projects** / **Subagent Workload** tables share one consistent range grammar:
  - **Range bar (`Min–Max` / `Min–Peak`)** — The spread between quietest and busiest periods.
  - **Vertical line (`│`)** — Active average (`Avg / day` or `Avg / run`).
  - **Solid dot (`●`) & hollow ring (`○`)** — Latest run or `Last 24h` dot (`○` marks idle `24h` in active windows).

> **Practical action when it shifts:** When **`●` (`Last 24h` / `Latest run`)** jumps well past the **`│` average** toward the peak edge, check whether one conversation ran past `220`–`300` clean steps without rolling over or hit repeated edit loops.

---

## 4. Model & Subagent Workload Breakdown

Stacked daily/hourly workload charts and single-line tables show exactly which models and roles carried the load:

- **Model Workload** — Groups **Google** (`Carbon 4`, `Neon 4`, `Hydrogen 4`) and **Partner** (`Claude Opus`, `Claude Sonnet`) rows with target guides, `▾ Avg Quota` / `▾ Lowest Quota` overlays, error rates, and a collapsible **Deprecated Models** group for historical rows.
- **Subagent Workload** — Separates read-write surgeons (**`RW`**) from read-only scouts and sentinels (**`RO`**), surfaces **`Intended vs. Actual`** badges whenever `inherit` redirected a role to another main-chat model, flags runs over `120` steps (`>120`) or heavy burn outliers (`2.5x`), and rolls ad-hoc roles into a collapsible **Unregistered / Ad-hoc** row.

> **Practical action when it shifts:**
> - If **`RW`** surgeon volume climbs with very little **`RO`** scout activity, run a quick read-only scan first so surgeons do not edit blind.
> - If **`Intended vs. Actual`** shows an inherited subagent running on a heavier model than expected, change the main-chat dropdown or pin the role's model.
> - If **`>120`** flags appear, narrow future handoffs to `1–2` owned files.

---

## 5. Efficiency & Rework Ratio Indicators

Directly beneath **Live Quota & Burndown** sits the four-tile **Efficiency & Rework** card, paired near the bottom with **Model & Connection Errors** (and the clickable **Disconnect Detail Drawer** whenever errors appear):

| Indicator | Healthy State | What It Measures | Action When It Shifts |
| :--- | :--- | :--- | :--- |
| **First-Pass Clean %** | `Clean` | Edits completed without rework loops. | Tighten handoff clarity (`Goal & Why` + acceptance checks) and narrow scope to `1–2` files. |
| **Edits per File** | Low count | Average edit passes per touched file (`Churn` when high). | Split large tasks into smaller waves or switch pools if a model is struggling on a bug. |
| **Read KB per Edit** | `Lean` | Context read before each edit. | Instruct agents to fetch single-symbol outlines before reading full files. |
| **Code Survival %** | `Durable` | Edited lines retained alongside **Tool Success %**. | Check failing tool calls or overlapping edits; open **Disconnect Detail Drawer** on stream drops. |

> **Error & Disconnect Check:** When **Model & Connection Errors** surfaces non-zero failures, open the **Disconnect Detail Drawer** to distinguish upstream rate limits (cool down that pool and shift work) from local launcher disconnects (restart or inspect the local launcher service before re-dispatching).

---

## 6. Workspace Mode: Session Tree, Active Handoff Drawer, Launch Card & Media Gallery

Switch to **Workspace** to inspect session plans, walkthroughs, and verification screenshots side by side:

![Overwatch Studio Desktop Workspace](assets/workspace-desktop.png)

<details>
<summary><strong>Mobile Workspace View</strong></summary>

![Overwatch Studio Mobile Workspace](assets/workspace-mobile.png)

</details>

- **Project & Session Tree** — Sorted most-recently-active first with compact age pills (`5m`, `4h`) and capture counts (`🖼 N`). Use the top-right **Split / Docs / Captures** switcher (or **Captures (N)** modal button on phones) to focus on reading or visual inspection.
- **Active Handoff Drawer & Editorial Reader** — Displays the active project, handoff/session title, short session ID with **Copy ID**, and clickable tabs for `task.md`, `plan.md`, `walkthrough.md`, and `handoff.md` (with **Raw** view and print).
- **4-Step Launch Card & `Use in IDE`** — Links from **Live Quota & Burndown** (`Use in IDE: ...`) and check-in Launch Cards align your target session slot, model/mode, `Local` vs. `New Worktree` (on `develop`), and copy-ready kickoff prompt.
- **Visual Media Gallery** — Shows session-only captures in uncropped `16:10` frames with natural resolution labels, keeping committed shared repository assets collapsed below. Select captures via press-and-glide (touch) or drag/`Shift+Click` (desktop) to stitch **2 / 4 / 8** high-resolution batch sheets, open the full-screen lightbox, or upload extra reference captures via **Upload**.

> **Practical action when it shifts:** If an active session shows an aging handoff or approaches the `220`–`300` clean-step seam, land a clean commit, verify desktop and mobile captures in the gallery, and roll over to a fresh Step-0 conversation for the next wave.

---

## Signal-to-Action Quick Reference

| Studio Signal | What It Means | Practical Action |
| :--- | :--- | :--- |
| **Bell badge count > 0** | Unread Price Book diff, unmapped model alert, or `@gemini` Relay note. | Open the Bell popover or **Relay → `@gemini · Needs Gemini`** before starting a wave. |
| **Pacer expected tail turns red (`< 20%`)** | Current burn pace projects exhausting that pool before reset. | Pause non-urgent IDE waves, move reviews to **Gemini API**, or switch to the healthier pool. |
| **Pool Split drifts off `90/10` or `75/25`** | Recent tasks leaned heavily on one pool. | Steer the next few tasks toward the under-used pool. |
| **`▾ 5h` caret spikes past `△ 7d`** | Short-term burst on one project, model, or subagent role. | Check that lane for retry loops or heavy unrolled sessions. |
| **`RW` climbs with near-zero `RO`** | Surgeons are editing without prior scout/read passes. | Run a quick read-only scan first so edits start with context. |
| **`First-Pass Clean %` drops / `Churn` rises** | Handoffs are triggering repeated edit-retry cycles. | Narrow handoffs to `1–2` owned files, sharpen acceptance criteria, or switch pools. |
| **`Read KB per Edit` spikes** | Agents are reading whole files before small edits. | Fetch single-symbol outlines before reading broader blocks. |
| **Session approaches `220`–`300` steps** | Context window is accumulating stale diffs. | Commit clean work, review gallery captures, and roll over to a fresh Step-0 chat. |

---

## Mobile, Foldable & Desktop Tips

Overwatch Studio adapts automatically without hiding core controls:

- **On Phones:** The top bar keeps navigation and the **Bell** on row one, wraps period and metric toggles cleanly onto row two, collapses **Workspace** into **Docs** vs. **Captures (N)** views, and folds the Relay status board into an expandable summary header.
- **On Foldables & Tablets:** The summary strip pairs into balanced rows, tables maintain clean alignment for caliper carets and range whiskers, and **Workspace** splits markdown reading beside a single-column gallery.
- **On Desktop & Widescreen:** Pin the left project rail open while switching across **Analytics**, **Workspace**, and **Relay** (`Working On` status strip beside a two-column message reader and receipt list).

> **Safe Offline Preview:** Need to test a layout or show Overwatch Studio without connecting a live workstation? Open `/web?demo=1`—the `DEMO` pill in **Live Quota & Burndown** indicates preview data with zero live lease or workspace exposure.
