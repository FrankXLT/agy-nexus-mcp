/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 -- Single Source of Truth for Rich Chart Help Popovers & Settings Plot Guide */
((global) => {
  "use strict";
  const root = global && global.window ? global.window : global;
  const V9 = (root.AgyV9 = root.AgyV9 || root.V9 || {});
  if (!root.V9) root.V9 = V9;

  const DOC_ANCHOR = "#guide-to-overwatch-plot-types";
  const ORDER = Object.freeze(["heatmap", "quota", "workload", "billing", "billing_scatter", "speed", "task_size", "wire", "cidr_radar", "errors", "cadence"]);

  const ENTRIES = Object.freeze({
    heatmap: {
      cardKey: "heatmap",
      anchorId: "plot-guide-heatmap",
      shortLabel: "Heatmap",
      title: "Activity Heatmap",
      family: "Analytics",
      defaultTab: "52w / Calendar Year",
      whatItAnswers: [
        { lead: "Daily Activity Tiles", text: "Shows how busy each day was by shading calendar squares from light (quiet) to deep color (peak activity)." },
        { lead: "Year vs. Rolling View", text: "Switches between the fixed Jan 1\u2013Dec 31 calendar year (MTD, QTD, YTD) and a trailing 52-week window (26 weeks on phones)." },
      ],
      healthyZone: [
        { lead: "Steady Rhythm", text: "Even, unbroken bands of light-to-medium tiles show steady daily progress; blank squares are idle days or days outside your active filter." },
        { lead: "Isolated Dark Tiles", text: "A single very dark square surrounded by blank days usually points to one long marathon run that may benefit from smaller tasks." },
      ],
      formula: null,
      quickControls: [
        "Choose MTD, QTD, or YTD for Jan 1\u2013Dec 31, or switch to Rolling for the trailing 52 weeks.",
        "Click or tap any day square to inspect that day's steps, runs, and projects.",
        "Change your color theme in Settings \u2192 Appearance if you want softer or higher-contrast shading.",
      ],
      docAnchor: DOC_ANCHOR,
    },
    quota: {
      cardKey: "quota",
      anchorId: "plot-guide-quota",
      shortLabel: "Quota",
      title: "Live Quota & Burndown",
      family: "Analytics",
      defaultTab: "5h & 7d Pacers",
      whatItAnswers: [
        { lead: "Remaining Allowance", text: "Tracks your rolling 5-hour and 7-day quota left per model pool alongside live countdowns to the next reset." },
        { lead: "Three Pace Lines", text: "Compares your solid Actual usage curve against your dotted Active Average pace and the dashed Expected straight-line path to reset." },
      ],
      healthyZone: [
        { lead: "Staying Above the Line", text: "Keeping the solid line near or above the dashed Expected line means you have plenty of breathing room until reset." },
        { lead: "Red Warning Tail", text: "When the projected line drops below 20% remaining before reset, the dashed tail turns red with Exp @ +5h / +7d." },
      ],
      formula: { label: "Exhaustion Alert", expr: "Projected % at Reset < 20% \u2192 red tail" },
      quickControls: [
        "Tap any pool row below the chart to isolate or hide its burn line.",
        "Check each row's projected % at reset and countdown timer before starting a big batch.",
        "If a tail turns red (< 20%), move bounded tasks to Background API Run or Gemini API until reset.",
      ],
      docAnchor: DOC_ANCHOR,
    },
    workload: {
      cardKey: "workload",
      anchorId: "plot-guide-workload",
      shortLabel: "Workload",
      title: "Workload Over Time",
      family: "Analytics",
      defaultTab: "Models \u00b7 L-M-H",
      whatItAnswers: [
        { lead: "Bidirectional Tokens \u2191 / Steps \u2193", text: "Always plots Tokens \u2191 above 0 (0.90 opacity) and Steps \u2193 below 0 (0.65 opacity, positive tick labels) on independent scales so neither crushes the other. The top-right Steps | Tokens toggle is retired\u2014both metrics stay visible together." },
        { lead: "Tok / Step Caliper Rail & Progressive Columns", text: "Each row pairs a slim 6px Tok / Step caliper rail (scaled from 0 to the table ceiling with a 50% mid-tick, ] endcap, and right-aligned monospace value for Window Tok / Step) against a vertical \u2502 Overall Avg pin across the active table. Opposing neutral carets mark trailing 5h (\u25bc solid top caret) and 7d (\u25b3 hollow bottom caret) Tok / Step, with optional muted previous-window carets linked by dashed drift tethers (omitted cleanly when idle). Icon key: Window Tok / Step, Overall Avg, 5h caret, 7d caret, and Tap row to solo. Progressive columns expand from 4 core columns at 390px to unfolded foldable detail at >= 740px (restoring Tok %, Step %, Calls, Errors, Runs, Avg Steps, Model, Sessions/Status, and Age) and full detail at >= 1024px (adding Cache Hit % and Actions where available; Cache Hit % omitted unless real cache-hit telemetry is present)." },
      ],
      healthyZone: [
        { lead: "Right Effort for the Task", text: "In L-M-H split (High 100%, Medium 68%, Low 38% shade), routine low-effort steps should stay on lighter tiers while heavy reasoning stays bounded." },
        { lead: "5h & 7d Carets vs. Overall Avg Pin", text: "On the slim 6px Tok / Step caliper rail, compare the solid top 5h caret (\u25bc) and hollow bottom 7d caret (\u25b3) against the vertical \u2502 Overall Avg pin (and any muted previous-window carets with dashed drift tethers): a 5h caret sitting far right of the 7d caret or Overall Avg pin flags heavier recent token intensity, while sitting left signals leaner steps. Idle windows omit carets cleanly; tap any row to solo." },
      ],
      formula: null,
      quickControls: [
        "Switch Combined vs. L-M-H to inspect low, medium, and high-effort tiers across both Tokens \u2191 and Steps \u2193.",
        "Use YTD @ 1d, QTD @ 6h, or 7d @ 1h in the toolbar to zoom in or out; progressive columns expand from 4 core columns at 390px to >= 740px (unfolded foldable) and >= 1024px (Cache Hit % shown only with real cache-hit telemetry).",
        "Tap any row to solo it (legend: Window Tok / Step, Overall Avg, 5h caret, 7d caret, Tap row to solo), or toggle Deprecated Models to include retired tiers.",
      ],
      docAnchor: DOC_ANCHOR,
      variants: {
        models: {
          label: "Models",
          defaultTab: "Models \u00b7 L-M-H",
          whatItAnswers: [
            { lead: "Model Mix (Tokens \u2191 / Steps \u2193)", text: "Shows how Tokens \u2191 (above 0) and Steps \u2193 (below 0) split across active model tiers simultaneously on independent scales." },
            { lead: "Tok / Step Caliper Rail & Progressive Columns", text: "Reads each model's slim 6px Tok / Step caliper rail (50% mid-tick, ] endcap, right-aligned monospace Window Tok / Step value) with a vertical \u2502 Overall Avg pin, solid top 5h caret (\u25bc), hollow bottom 7d caret (\u25b3), and optional muted previous-window carets with dashed drift tethers (omitted when idle). Expands from 4 core columns at 390px to >= 740px (restoring Tok %, Step %, Calls, and Errors) and >= 1024px (adding Cache Hit % when real cache-hit telemetry is present); tap row to solo." },
          ],
          healthyZone: [{ lead: "Balanced Tier Usage", text: "Turn on L-M-H to verify simple tasks run on fast, lighter models instead of heavy flagship tiers." }],
          quickControls: ["Toggle Combined vs. L-M-H effort split.", "Turn on Deprecated Models to show retired tiers in muted gray."],
        },
        subagents: {
          label: "Subagents",
          defaultTab: "Subagents \u00b7 L-M-H",
          whatItAnswers: [
            { lead: "Delegation (Tokens \u2191 / Steps \u2193)", text: "Tracks Tokens \u2191 above 0 and Steps \u2193 below 0 across main and helper subagents together without switching modes." },
            { lead: "Tok / Step Caliper Rail & Progressive Columns", text: "Reads each role's slim 6px Tok / Step caliper rail (50% mid-tick, ] endcap, right-aligned monospace Window Tok / Step value) with a vertical \u2502 Overall Avg pin, solid top 5h caret (\u25bc), hollow bottom 7d caret (\u25b3), and optional muted previous-window carets with dashed drift tethers (omitted when idle). Expands from 4 core columns at 390px to >= 740px (restoring Runs, Avg Steps, Model, and Errors) and >= 1024px; tap row to solo." },
          ],
          healthyZone: [{ lead: "Healthy Handoffs", text: "Smooth waves hand routine edits to focused helpers while keeping complex planning bounded." }],
          quickControls: ["Switch Combined vs. L-M-H to see which helpers carry heavy-effort steps.", "Tap any subagent chip or row to focus on its timeline."],
        },
        projects: {
          label: "Projects",
          defaultTab: "Projects \u00b7 Top-10",
          whatItAnswers: [
            { lead: "Top-10 Project Colors", text: "Compares Tokens \u2191 (above 0) and Steps \u2193 (below 0) across your 10 busiest active projects in color, grouping older repos into grayscale Other Projects." },
            { lead: "Tok / Step Caliper Rail & Progressive Columns", text: "Compare each project's slim 6px Tok / Step caliper rail (50% mid-tick, ] endcap, right-aligned monospace Window Tok / Step value) with a vertical \u2502 Overall Avg pin, solid top 5h caret (\u25bc), hollow bottom 7d caret (\u25b3), and optional muted previous-window carets with dashed drift tethers (omitted when idle). Expands from 4 core columns at 390px to >= 740px (restoring Sessions/Status, Age, and Errors) and >= 1024px (adding Tok % and Actions); tap row to solo." },
          ],
          healthyZone: [{ lead: "Balanced Attention", text: "Watch for a project's solid top 5h caret (\u25bc) pulling past its hollow bottom 7d caret (\u25b3) or the vertical \u2502 Overall Avg pin on the Tok / Step caliper rail (or trailing a long dashed drift tether from a muted previous-window caret), or crowding out other work." }],
          quickControls: ["Tap any Top-10 project chip or bar segment to focus on that repository.", "Expand grayscale Other Projects or toggle Combined vs. L-M-H."],
        },
        sessions: {
          label: "Sessions",
          defaultTab: "Sessions \u00b7 Scoped",
          whatItAnswers: [
            { lead: "Session Burst Profile", text: "Breaks down Tokens \u2191 (above 0) and Steps \u2193 (below 0) by individual session so long marathons and token spikes stand out together." },
            { lead: "Tok / Step Caliper Rail & Progressive Columns", text: "Shows each session's slim 6px Tok / Step caliper rail (50% mid-tick, ] endcap, right-aligned monospace Window Tok / Step value) with a vertical \u2502 Overall Avg pin, solid top 5h caret (\u25bc), hollow bottom 7d caret (\u25b3), and optional muted previous-window carets with dashed drift tethers (omitted when idle). Expands from 4 core columns at 390px to >= 740px (restoring Status, Age, and Errors) and >= 1024px (adding Tok % and Actions); tap row to solo." },
          ],
          healthyZone: [{ lead: "Manageable Session Length", text: "Sessions climbing past 220\u2013300 steps are good candidates for a clean commit, summary, and fresh start." }],
          quickControls: ["Tap a session segment to focus on its burst window.", "Toggle Combined vs. L-M-H to check effort levels inside that session."],
        },
      },
    },
    billing: {
      cardKey: "billing",
      anchorId: "plot-guide-billing",
      shortLabel: "Daily Cost",
      title: "Daily Cost",
      family: "Billing Metrics",
      defaultTab: "Direct API vs Market",
      whatItAnswers: [
        { lead: "Out-of-Pocket vs. Retail Value", text: "Tracks daily USD across Models or Projects, letting you switch between API Cost (actual metered dollars billed outside your plan) and Market Value (what those tokens would cost at public retail list prices)." },
        { lead: "Tok / Step Caliper Rail & Progressive Columns", text: "Pairs daily spend with a slim 6px Tok / Step caliper rail (50% mid-tick, ] endcap, right-aligned monospace Window Tok / Step value), a vertical \u2502 Overall Avg pin across the active table, opposing neutral carets (\u25bc solid top 5h caret, \u25b3 hollow bottom 7d caret), and optional muted previous-window carets with dashed drift tethers (omitted cleanly when idle). Icon key: Window Tok / Step, Overall Avg, 5h caret, 7d caret, and Tap row to solo. Progressive columns expand from 4 core columns at 390px to >= 740px unfolded foldable (restoring Steps and Direct API $) and >= 1024px (adding Input, Output, and Market Rate)." },
      ],
      healthyZone: [
        { lead: "Strong Plan Value", text: "When Market Value stays comfortably above your Plan + API Cost, your subscription is covering heavy work without extra overage." },
        { lead: "5h & 7d Carets vs. Overall Avg Pin", text: "When a row's solid top 5h caret (\u25bc) pulls well past its hollow bottom 7d caret (\u25b3) or the vertical \u2502 Overall Avg pin on the Tok / Step caliper rail (or extends a wide dashed drift tether from a muted previous-window caret), inspect that row for heavier token intensity, a spend spike, or repeated retries; idle windows omit carets cleanly and you can tap any row to solo." },
      ],
      formula: { label: "Monthly Total", expr: "Plan + Credits + API = Grand Total" },
      quickControls: [
        "Switch Direct API vs. Market Value to compare actual out-of-pocket API bills against Market Value (retail list-price worth).",
        "Switch Models | Projects, toggle Deprecated Models, or click any column header to sort; Billing Metrics columns expand from 4 core columns at 390px to >= 740px unfolded foldable (Steps, Direct API $) and >= 1024px (Input, Output, Market Rate).",
        "Click any project row to see IDE vs. Gemini API splits, or expand grayscale Other Projects.",
      ],
      docAnchor: DOC_ANCHOR,
      variants: {
        models: {
          label: "Models",
          defaultTab: "Models \u00b7 Direct API",
          whatItAnswers: [{ lead: "Per-Model Daily Spend", text: "Compares daily Direct API out-of-pocket bills against Market Value across active and retired models, paired with the slim 6px Tok / Step caliper rail (50% mid-tick, ] endcap, right-aligned monospace value, \u2502 Overall Avg pin, \u25bc 5h caret, \u25b3 7d caret, and optional muted previous-window carets with dashed drift tethers omitted when idle). Progressive columns expand from 4 core columns at 390px to >= 740px (Steps, Direct API $) and >= 1024px (Input, Output, Market Rate); tap row to solo." }],
          quickControls: ["Toggle Deprecated Models to include retired tiers in muted gray.", "Click any column header to sort by spend, Tok / Step, or share."],
        },
        projects: {
          label: "Projects",
          defaultTab: "Projects \u00b7 Top-10",
          whatItAnswers: [{ lead: "Top-10 Project Spend", text: "Compares daily Direct API cost and Market Value across your 10 busiest projects (grouping older ones into Other Projects), paired with the slim 6px Tok / Step caliper rail (50% mid-tick, ] endcap, right-aligned monospace value, \u2502 Overall Avg pin, \u25bc 5h caret, \u25b3 7d caret, and optional muted previous-window carets with dashed drift tethers omitted when idle). Progressive columns expand from 4 core columns at 390px to >= 740px (Steps, Direct API $) and >= 1024px (Input, Output, Market Rate); tap row to solo." }],
          quickControls: ["Click any project row to inspect client splits across IDE and Gemini API.", "Expand grayscale Other Projects or switch back to Models."],
        },
      },
    },
    billing_scatter: {
      cardKey: "billing_scatter",
      anchorId: "plot-guide-billing_scatter",
      shortLabel: "Cost Map",
      title: "Run Cost Map",
      family: "Billing",
      defaultTab: "Cost vs. Tokens",
      whatItAnswers: [
        { lead: "Market Cost vs. API Cost (1 dot = 1 run)", text: "Plots every run across two views: Cost vs. Tokens (Market Cost per run vs. Tokens) and Cache Rate vs. Cost (0%\u2013100% Cache Hit Rate vs. Market Cost). Market Cost is what those tokens would cost at public retail list prices, distinct from actual metered API Cost billed out of pocket." },
        { lead: "Center Rings & Trend Trails", text: "Combined view stamps a center ring with the timeframe letter (Y, Q, M, W, D, or L/M/H in split view). Focusing one row hides all other dots (0 extra dots) and draws its Y/Q/M/W/D \u2192 7d \u2192 5h path." },
      ],
      healthyZone: [
        { lead: "Reading Cost vs. Tokens", text: "Diagonal $/1M Tokens contour lines ($0.25/1M, $1/1M, $5/1M, $15/1M) show unit price: dots sitting lower and farther right cost less per token, with lighter models banding below heavier ones." },
        { lead: "Reading Cache Rate vs. Cost", text: "A 94% cache target line separates small cold starts (bottom-left) from pricey uncached runs (bottom-right) and large well-cached runs (top-right)." },
      ],
      formula: { label: "Effective $/1M Tokens", expr: "(Cost / Tokens) \u00d7 1,000,000" },
      quickControls: [
        "Switch Models | Subagents | Projects, Runs | Off, and Combined | L-M-H on locked X & Y scales.",
        "Use the Contours toggle under Cost vs. Tokens to show or hide the diagonal $/1M Tokens guide lines.",
        "Click any row or ring to isolate it (0 extra dots) and trace how recent 7d and 5h runs shifted.",
      ],
      docAnchor: DOC_ANCHOR,
      variants: {
        cost_tokens: {
          label: "Cost vs. Tokens",
          defaultTab: "Cost vs. Tokens",
          whatItAnswers: [{ lead: "Market Cost vs. Tokens (1 dot = 1 run)", text: "Default view plotting log-scaled Market Cost per run (public retail list-price value, distinct from actual metered API Cost) against log-scaled Tokens across Models, Subagents, Projects, and focused rows." }],
          healthyZone: [{ lead: "Diagonal $/1M Tokens Guides", text: "Diagonal Effective $/1M Tokens lines ($0.25/1M, $1/1M, $5/1M, $15/1M) show price per token: lower-right is cheaper per token, and lighter tiers sit below Carbon/Partner." }],
          formula: { label: "Effective $/1M Tokens", expr: "(Cost / Tokens) \u00d7 1,000,000" },
          quickControls: [
            "Toggle Contours under the plot to show or hide diagonal $/1M Tokens guides.",
            "Switch Models | Subagents | Projects, Runs | Off, and Combined | L-M-H, or focus any row for its Y/Q/M/W/D \u2192 7d \u2192 5h trail.",
          ],
        },
        cache_cost: {
          label: "Cache Rate vs. Cost",
          defaultTab: "Cache Rate vs. Cost",
          whatItAnswers: [{ lead: "Cache Hit Rate vs. Market Cost (1 dot = 1 run)", text: "Plots locked 0%\u2013100% Cache Hit Rate against log-scaled Market Cost per run (public retail list-price value, distinct from metered API Cost) across Models, Subagents, Projects, and focused rows." }],
          healthyZone: [{ lead: "94% Cache Target & Leak Corner", text: "The 94% line separates cheap cold starts (bottom-left) from costly uncached runs (bottom-right) and large cached runs (top-right)." }],
          formula: { label: "Cache Hit Target", expr: "Cache Hit Rate \u2265 94%" },
          quickControls: [
            "Check dots in the bottom-right below 94% to spot expensive runs that missed the prompt cache.",
            "Switch Models | Subagents | Projects, Runs | Off, and Combined | L-M-H, or focus any row for its Y/Q/M/W/D \u2192 7d \u2192 5h trail.",
          ],
        },
      },
    },
    speed: {
      cardKey: "speed",
      anchorId: "plot-guide-speed",
      shortLabel: "Efficiency",
      title: "Efficiency Map",
      family: "Analytics",
      defaultTab: "Cache Hit Rate",
      whatItAnswers: [
        { lead: "Cache Hit Rate vs. Tokens (1 dot = 1 run)", text: "Plots every run across your active timeframe (independent of Workload bar width) with 0%\u2013100% Cache Hit Rate vertically against logarithmic Tokens per run horizontally across Models | Subagents | Projects, keeping scales locked across all tabs." },
        { lead: "Effort Rings, Opacity Tiers & Solo Trails", text: "Combined view stamps a center ring (Y, Q, M, W, D, or L-M-H effort rings in split view) with Runs | Off age-faded opacity tiers. Focusing a row hides all other dots (0 extra dots) and traces its Y/Q/M/W/D \u2192 7d \u2192 5h path beside sortable Cache %, Runs, and Token columns." },
      ],
      healthyZone: [
        { lead: "Dashed Uncached Equivalent Contours", text: "Dashed Uncached Equivalent contours along the top edge mark equal full-price token burn (cached tokens count as 10%, uncached as 100%). Down and left means leaner runs; pairs with the CACHE % column highlight and Contours toggle." },
      ],
      formula: { label: "Uncached Equivalent", expr: "Tokens \u00d7 (1 \u2212 0.9 \u00d7 CacheRate)" },
      quickControls: [
        "Switch Models | Subagents | Projects, or toggle Contours under the plot to show or hide the dashed Uncached Equivalent curves (saved across reloads).",
        "Use Runs | Off beside Combined | L-M-H to show or hide individual run opacity tiers around center rings.",
        "Click any chip, row, or ring to focus it (0 extra dots) and follow its Y/Q/M/W/D \u2192 7d \u2192 5h trajectory trail.",
      ],
      docAnchor: DOC_ANCHOR,
      variants: {
        cache: {
          label: "Cache Hit Rate",
          defaultTab: "Cache Hit Rate",
          whatItAnswers: [{ lead: "Cache Hit Rate vs. Tokens (1 dot = 1 run)", text: "Plots locked 0%\u2013100% Cache Hit Rate vertically against logarithmic Tokens horizontally across Models | Subagents | Projects, highlighting the CACHE % table column." }],
          healthyZone: [{ lead: "Dashed Uncached Equivalent Curves", text: "Top-edge dashed Uncached Equivalent curves show equal full-price token burn (cached = 10%, uncached = 100%; down-left is leaner)." }],
          formula: { label: "Uncached Equivalent", expr: "Tokens \u00d7 (1 \u2212 0.9 \u00d7 CacheRate)" },
          quickControls: [
            "Toggle Contours under the plot to show or hide the dashed Uncached Equivalent curves (saved across reloads).",
            "Use Runs | Off beside Combined | L-M-H, or focus any row for 0 extra dots and its Y/Q/M/W/D \u2192 7d \u2192 5h trail.",
          ],
        },
      },
    },
    task_size: {
      cardKey: "task_size",
      anchorId: "plot-guide-task_size",
      shortLabel: "Step Scale",
      title: "Step Scale & Pace Deviation",
      family: "Analytics",
      defaultTab: "Swimlane Scatter",
      whatItAnswers: [
        { lead: "Swimlane Pace-Deviation Scatter", text: "Plots each run on a shared logarithmic Steps per Run X-axis (1\u2013500+ with a faint 35-step guide) across one horizontal lane per Model, Subagent, Project, or Session on Y." },
        { lead: "Synced Booktabs Table", text: "Pairs the swimlanes with a synced Booktabs summary table (Runs desc, Base Pace, Pace Spread, sortable In Bounds % immediately left of Rework on Models and Subagents views\u20141-decimal, switching dynamically between Ratio and Seconds with weighted rollup on Other rows\u2014Rework count and 1-decimal percentage for non-zero rework of scored outcome runs matching the complement of Clean %, Median Run, and collapsible Other Roles)." },
      ],
      healthyZone: [
        { lead: "Approved Target Zone Runway", text: "Target Zones (default ON, single consolidated toggle) renders a fast-floor pace corridor per Subagent role and Model effort tier using a split underlay tint (behind scatter dots) and a hollow crisp 1.25px border frame (above dots, below Trajectory pucks, with border-only hover so inner dots remain individually hoverable): horizontal from the approved step floor to the configured max step cap, and vertical down to the lane fast floor above any untimed rail up to +1.5s vs median in Seconds mode or 1.35\u00d7 base pace in Ratio mode (fast runs always count as in bounds; untimed rows show a centerline horizontal step-range bracket). Out-of-bounds reading: left of the box indicates heavyweight tier overkill on tiny tasks, right indicates step-cap overruns, and above indicates child dispatch wait or context stall drag." },
        { lead: "Ratio vs. Seconds Centerline", text: "Each timed run plots vertically around its lane's dashed median pace centerline: Ratio mode (\u00bd\u00d7 fast below, 1\u00d7 centerline, 2\u00d7 slow drag above) or Seconds mode (\u00b1\u0394s/st). Archived runs without step timers appear as hollow centerline dots." },
        { lead: "Envelope, Trajectories & Rework Rings", text: "Envelope draws each lane's P25\u2013P75 box; Trajectories overlay labeled circular pucks (Y/Q/M/W/D/S dashed baseline ring, 7d solid medium ring, 5h bold high-contrast ring) connected by rim-to-rim dashed arrows with contrast halos, matching Efficiency Map. Single-stop lanes show a lone labeled span-center puck, and turning off Trajectories shows the single labeled span center puck (Y/Q/M/W/D/S in Combined mode or L/M/H tier badge in L-M-H mode). Rework Rings add coral outlines to mechanical rework loops." },
      ],
      formula: null,
      quickControls: [
        "Switch Models | Subagents | Projects/Sessions, Combined | L-M-H, and Ratio | Seconds.",
        "Toggle Target Zones (default ON; split underlay tint + hollow crisp 1.25px border frame with border-only hover so inner dots stay hoverable), Envelope (P25\u2013P75 box), Trajectories (Y/Q/M/W/D/S \u2192 7d \u2192 5h circular pucks, or single labeled span center puck / L/M/H tier badge when off), Rework Rings (coral outlines on mechanical rework loops), and Deprecated (N) (Models).",
        "Use the Booktabs table (Runs desc, Base Pace, Pace Spread, sortable In Bounds % left of Rework on Models and Subagents switching dynamically between Ratio and Seconds with weighted rollup on Other rows, Rework count and 1-decimal %, Median Run, collapsible Other Roles) synced to swimlanes; the footer legend mirrors span center, L-M-H, and the dynamic span-letter \u2192 7d \u2192 5h trajectory key.",
      ],
      docAnchor: DOC_ANCHOR,
    },
    wire: {
      cardKey: "wire",
      anchorId: "plot-guide-wire",
      shortLabel: "MCP Wire",
      title: "MCP Wire Footprint",
      family: "Analytics",
      defaultTab: "20 KB Gemini cap",
      whatItAnswers: [
        { lead: "Scatter | Over Time Switcher", text: "Use the top-right Scatter | Over Time switcher to flip between individual tool-call dots (Scatter) and period-synced trend views backed by exact 100%-window time buckets (Over Time)." },
        { lead: "Logarithmic KB (log) Y-Axis & 20 KB Gemini Cap", text: "Across both Scatter and Over Time \u2192 Payload KB vs. 20 KB Cap, a logarithmic KB (log) Y-axis spreads payloads from a 0.1 KB (100-byte) exact byte-ratio vertical floor (0.1, 0.5, 2, 5, 20, 50, 100, 300 KB) computed from exact bytes / 1024 (preferring raw bytes over pre-rounded KB) while keeping the dashed 20 KB Gemini Web cap line intact across the plot. Hover tooltips and table cells always show exact un-clamped KB values." },
        { lead: "Adaptive 1ms / 0.2ms Log Latency X-Axis & 1-to-1 Trajectories", text: "In Scatter (1 dot = 1 call by wait time on an adaptive 1ms / 0.2ms log-X horizontal floor: 0.2ms automatically when the active window contains any positive call below 0.95ms, collapsing to 1ms when all calls are 0.95ms or higher so no empty left space appears, with 0.01ms fractional latency precision on new calls and zero fake jitter on legacy whole-integer rows vs. payload KB on the 0.1 KB exact byte-ratio vertical floor), dots fade across 3 recency tiers (0\u20135h at 95%, 5h\u20137d at 45%, older at 16%). At rest, only the emerald (agy-nexus) and steel-blue (agy-praxis) server-level M \u2192 7d \u2192 5h drift trajectories (sharing the adaptive 1ms / 0.2ms and 0.1 KB bounds) appear; tapping 1 or more table rows switches to per-sub-tool trajectories whose colors match each selected row's left dot swatch and accent bar 1-to-1." },
        { lead: "Three Over Time Presets", text: "Over Time offers three period-synced presets on exact 100%-window buckets: Volume & Over-Cap Bars (stacked bars + dashed P95 KB or P95 ms overlay), Payload KB vs. 20 KB Cap (KB (log) wall-clock dots + P50/P95 trend lines vs. the 20 KB Gemini cap), and Latency P50 / P95 (response-time P50/P95 trend lines + optional dots)." },
      ],
      healthyZone: [
        { lead: "Green Under the 20 KB Gemini Cap", text: "For hosted Gemini Web, Mobile, and Cloud calls, keep inner replies \u2264 18.5 KB and outer envelopes \u2264 19.8 KB so calls stay green below the 20 KB Gemini cap without clipping risk. Local Antigravity IDE calls (including Praxis) are uncapped." },
        { lead: "Top MCP Sub-Tools & Wire Share", text: "Read P50 / P95 MS (typical and tail wait time), P50 / P95 KB (exact un-clamped payload size; hover for max KB), GEMINI <20 KB (muted \u2014 dash for uncapped local tools), and the Wire Share spark-bar column with 5h and 7d drift carets showing recent share shifts." },
      ],
      formula: { label: "Wire Budget", expr: "Gemini Web/Cloud \u2264 20 KB (Inner \u2264 18.5 KB \u00b7 Outer \u2264 19.8 KB); Local IDE uncapped" },
      quickControls: [
        "Use the top-right Scatter | Over Time switcher, and pick one of the three Over Time presets (Volume & Over-Cap Bars, Payload KB vs. 20 KB Cap, or Latency P50 / P95).",
        "Use the simplified rectangular segmented bottom bar to filter servers with All | agy-nexus | agy-praxis (plus any active MCP server; clean button text with hover totals), toggle Calls | Off, and toggle Trajectories | Off.",
        "Tap 1 or more rows in Top MCP Sub-Tools (each with a left dot swatch, accent bar, and Wire Share 5h/7d drift carets) to switch from the resting emerald and steel-blue server trajectories to 1-to-1 color-matched per-sub-tool M \u2192 7d \u2192 5h trajectories.",
      ],
      docAnchor: DOC_ANCHOR,
    },
    cidr_radar: {
      cardKey: "cidr_radar",
      anchorId: "plot-guide-cidr_radar",
      shortLabel: "CIDR Radar",
      title: "Doorway CIDR Radar & Recency Map",
      family: "Security",
      defaultTab: "Proportional IPs \u00b7 Log Recency",
      whatItAnswers: [
        { lead: "Doorway Network Access by CIDR Lane", text: "Tracks doorway network access across External /mcp, Local /praxis, Studio /web, and Signed Media grouped into /24 IPv4 and /48 IPv6 CIDR lanes per User and Profile. Zero AI model names are tracked or stored here." },
        { lead: "Proportional X-Axis & Log Recency Y-Axis", text: "Horizontal lane widths scale proportionally to detected unique IPs (#1..#N) with a 32px minimum tap floor. The Y-axis shows logarithmic minutes since last seen (<1m to 30d) against dashed 5h and 7d horizons." },
      ],
      healthyZone: [
        { lead: "Connection-Outcome Colors", text: "Emerald marks Lease Success >=94%, amber marks Handshake / Re-Auth Prompt events, crimson flags Denied / Unauthorized Probe activity, and a dashed slate ring marks subnets Blocked at Cloudflare Edge." },
        { lead: "Trusted User & Profile Lanes", text: "Recognized User and Profile /24 or /48 lanes stay emerald near active horizons; unfamiliar crimson probes or unverified outer subnets can be isolated or blocked immediately." },
      ],
      formula: null,
      quickControls: [
        "Switch Proportional IPs | Equal Lanes to compare unique-IP share against uniform lane spacing, and toggle Mask CIDRs before sharing screenshots.",
        "Tap any lane or row to Solo CIDR Lane, or use Block at CF / Unblock to update edge enforcement directly.",
        "Use Export Verified CIDRs to generate allowlist rules for Nexus MCP Router, Cloudflare, and NPM Nginx.",
      ],
      docAnchor: DOC_ANCHOR,
    },
    errors: {
      cardKey: "errors",
      anchorId: "plot-guide-errors",
      shortLabel: "Errors",
      title: "Model & Connection Errors",
      family: "Analytics",
      defaultTab: "Stream & Provider",
      whatItAnswers: [
        { lead: "5 Error Categories Over Time", text: "Stacks daily or hourly failures across 429 Rate Limits, 5xx Overload, Stream Drops, Token Limits, and Auth/Budget." },
        { lead: "Real Runs vs. Background Noise", text: "Separates active-run errors and stream drops from excluded startup auth checks and user-canceled runs." },
      ],
      healthyZone: [
        { lead: "Near-Zero Error Strips", text: "Empty or near-empty bars with high Call Success % mean waves are running cleanly without retry loops." },
        { lead: "Why Streams Drop", text: "Stream Drops break down server or container restarts, idle timeouts (30\u2013120s), 240s headless caps, and upstream provider resets." },
      ],
      formula: null,
      quickControls: [
        "Click Disconnect Details or Stream Drops to open the Disconnects drawer and inspect where connections dropped.",
        "Check Source (IDE, Launcher, Gemini API) and Top affected model columns to pinpoint noisy routes.",
        "Switch period cadence (such as 7d @ 1h vs. YTD @ 1d) to inspect hourly vs. daily error buckets.",
      ],
      docAnchor: DOC_ANCHOR,
    },
    cadence: {
      cardKey: "cadence",
      anchorId: "plot-guide-cadence",
      shortLabel: "Rhythm",
      title: "Manual vs. Automated Rhythm",
      family: "Analytics",
      defaultTab: "Manual vs. Automated \u00b7 00h\u201323h",
      whatItAnswers: [
        { lead: "Manual vs. Automated (Default) | By Model", text: "Switches between Manual vs. Automated (default) and By Model across 00h\u201323h, plotting Tokens \u2191 above 0 (0.90 opacity) and Steps \u2193 below 0 (0.65 opacity, positive tick labels) on independent linear scales." },
        { lead: "Interactive IDE vs. Unattended Automated Runs", text: "Separates interactive IDE work from unattended automated runs (headless auto-waves, background API jobs, and scheduled digests or timers). When a window has 0% automated activity, the chart settles into a calm single-hue Manual baseline." },
        { lead: "Live Cursor, 5h Reset Pin & Horizon Overlays", text: "Tracks the live Now cursor alongside a dashed 5h Reset vertical pin (with subtle pre-reset shading when usage is ahead today), a 7d Avg dashed trace, an optional P25\u2013P75 typical band when 4 or more active days are present, and active-only violet Last 5h markers (omitted on idle hours). Older windows beyond 6h show a 6h archive notice." },
      ],
      healthyZone: [
        { lead: "4-Row Daypart Booktabs Summary", text: "Summarizes Overnight 00\u201305h, Morning 06\u201311h, Afternoon 12\u201317h, and Evening 18\u201323h with an Automated % share bar, live Now and 5h Reset badges, Avg Tok/hr, Avg Steps/hr, and a Tok / Step caliper rail with 5h/7d carets. Progressive columns expand at >= 740px (7d Avg \u0394 or Quiet pill and Last 5h) and >= 1024px (Peak Hr and Top Model)." },
        { lead: "Spotting Off-Hours Drift", text: "Watch for active-only violet Last 5h markers climbing above the 7d Avg dashed trace or heavy Automated % shares during Overnight 00\u201305h, which can highlight runaway headless waves or retry loops before your 5h Reset arrives." },
      ],
      formula: null,
      quickControls: [
        "Switch Manual vs. Automated (default) | By Model above the chart to compare interactive vs. unattended rhythm or per-model hourly slices.",
        "Click any row in the 4-row Daypart Booktabs summary (Overnight, Morning, Afternoon, Evening) to focus a 6h window, and click All 24 Hours to reset.",
        "Toggle the optional P25\u2013P75 typical band (available with 4+ active days) or hover any 00h\u201323h bar for Span Avg, 7d Avg, and Last 5h details.",
      ],
      docAnchor: DOC_ANCHOR,
    },
  });

  function cloneBullets(list) {
    return Array.isArray(list) ? list.map((b) => ({ lead: String(b.lead || ""), text: String(b.text || "") })) : [];
  }

  function normVariantKey(cardKey, raw) {
    const s = String(raw || "").trim().toLowerCase();
    if (!s) return "";
    if (cardKey === "workload") {
      if (s.startsWith("subagent") || s === "agent" || s === "agents") return "subagents";
      if (s.startsWith("project")) return "projects";
      if (s.startsWith("session")) return "sessions";
      if (s.startsWith("model")) return "models";
    } else if (cardKey === "billing") {
      if (s.startsWith("project")) return "projects";
      if (s.startsWith("model")) return "models";
    } else if (cardKey === "billing_scatter") {
      if (s === "cache_cost" || s === "cache" || (s.includes("cache") && !s.includes("token"))) return "cache_cost";
      if (s === "cost_tokens" || s === "cost" || s === "tokens" || s.includes("token")) return "cost_tokens";
      return "cost_tokens";
    } else if (cardKey === "speed") {
      return "cache";
    }
    return s;
  }

  function resolveEntry(cardKey, ctx) {
    const key = String(cardKey || "").trim().toLowerCase();
    if (!Object.hasOwn(ENTRIES, key)) return null;
    const base = ENTRIES[key];
    const opts = typeof ctx === "string" ? { variant: ctx } : (ctx && typeof ctx === "object" ? ctx : {});
    const vRaw = opts.variant || opts.preset || opts.view || opts.tab || "";
    const vKey = normVariantKey(key, vRaw);
    const variant = vKey && base.variants && Object.hasOwn(base.variants, vKey) ? base.variants[vKey] : null;
    const whatItAnswers = cloneBullets(variant && variant.whatItAnswers ? variant.whatItAnswers : base.whatItAnswers);
    const healthyZone = cloneBullets(variant && variant.healthyZone ? variant.healthyZone : base.healthyZone);
    const quickControls = (variant && variant.quickControls ? variant.quickControls : base.quickControls).slice();
    const formulaRaw = variant && Object.hasOwn(variant, "formula") ? variant.formula : base.formula;
    const scopeLabel = String(opts.scopeLabel || "").trim();
    if (scopeLabel) whatItAnswers.push({ lead: "Active Scope", text: `Scoped to ${scopeLabel}.` });
    return {
      cardKey: base.cardKey,
      anchorId: base.anchorId,
      shortLabel: base.shortLabel,
      title: base.title,
      family: base.family,
      defaultTab: (variant && variant.defaultTab) || base.defaultTab,
      activeVariant: variant ? vKey : "",
      variantLabel: variant ? variant.label : "",
      whatItAnswers,
      healthyZone,
      formula: formulaRaw ? { label: String(formulaRaw.label || ""), expr: String(formulaRaw.expr || "") } : null,
      quickControls,
      docAnchor: base.docAnchor,
      variants: base.variants || null,
    };
  }

  V9.PlotGuideData = Object.freeze({ ORDER, ENTRIES, resolveEntry });
})(typeof window !== "undefined" ? window : globalThis);
