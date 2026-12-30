/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 -- Single Source of Truth for Rich Chart Help Popovers & Settings Plot Guide */
((global) => {
  "use strict";
  const root = global && global.window ? global.window : global;
  const V9 = (root.AgyV9 = root.AgyV9 || root.V9 || {});
  if (!root.V9) root.V9 = V9;

  const DOC_ANCHOR = "#guide-to-overwatch-plot-types";
  const ORDER = Object.freeze(["heatmap", "quota", "workload", "billing", "billing_scatter", "speed", "wire", "errors", "cadence"]);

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
        { lead: "Steps & Tokens Over Time", text: "Stacks daily or hourly Steps and Tokens across Models, Subagents, Projects, or individual Sessions." },
        { lead: "5h vs. 7d Share Markers", text: "Small markers above (5h filled) and below (7d hollow) each share bar let you compare recent hours against your weekly mix." },
      ],
      healthyZone: [
        { lead: "Right Effort for the Task", text: "In L-M-H split (High 100%, Medium 68%, Low 38% shade), routine low-effort steps should stay on lighter tiers rather than top reasoning models." },
        { lead: "Sudden 5h Jumps", text: "If a 5h marker jumps far ahead of its 7d marker, check that row for a sudden burst of work or a retry loop." },
      ],
      formula: null,
      quickControls: [
        "Switch Combined vs. L-M-H to see how much work went into low, medium, and high-effort steps.",
        "Use YTD @ 1d, QTD @ 6h, or 7d @ 1h in the toolbar to zoom in or out.",
        "Click any row or chip to focus on it, or toggle Deprecated Models to include retired tiers.",
      ],
      docAnchor: DOC_ANCHOR,
      variants: {
        models: {
          label: "Models",
          defaultTab: "Models \u00b7 L-M-H",
          whatItAnswers: [{ lead: "Model Mix Over Time", text: "Shows how your steps and tokens are divided across active model tiers so you can see where reasoning capacity goes." }],
          healthyZone: [{ lead: "Balanced Tier Usage", text: "Turn on L-M-H to verify simple tasks run on fast, lighter models instead of heavy flagship tiers." }],
          quickControls: ["Toggle Combined vs. L-M-H effort split.", "Turn on Deprecated Models to show retired tiers in muted gray."],
        },
        subagents: {
          label: "Subagents",
          defaultTab: "Subagents \u00b7 L-M-H",
          whatItAnswers: [{ lead: "Delegation Over Time", text: "Tracks how much work is handled by the main planner versus helper subagents." }],
          healthyZone: [{ lead: "Healthy Handoffs", text: "Smooth waves hand routine edits to focused helpers while keeping complex planning bounded." }],
          quickControls: ["Switch Combined vs. L-M-H to see which helpers carry heavy-effort steps.", "Tap any subagent chip or row to focus on its timeline."],
        },
        projects: {
          label: "Projects",
          defaultTab: "Projects \u00b7 Top-10",
          whatItAnswers: [{ lead: "Top-10 Project Colors", text: "Compares workload across your 10 busiest active projects in color, grouping older repositories into grayscale Other Projects." }],
          healthyZone: [{ lead: "Balanced Attention", text: "Watch for one project's 5h marker racing far ahead of its 7d share or crowding out other work." }],
          quickControls: ["Tap any Top-10 project chip or bar segment to focus on that repository.", "Expand grayscale Other Projects or toggle Combined vs. L-M-H."],
        },
        sessions: {
          label: "Sessions",
          defaultTab: "Sessions \u00b7 Scoped",
          whatItAnswers: [{ lead: "Session Burst Profile", text: "Breaks down workload by individual conversation session so long marathons and sudden spikes stand out right away." }],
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
        { lead: "Monthly Bottom Line", text: "Connects daily bars to Plan + Credits + API totals and shows how much Market Value your subscription saved you." },
      ],
      healthyZone: [
        { lead: "Strong Plan Value", text: "When Market Value stays comfortably above your Plan + API Cost, your subscription is covering heavy work without extra overage." },
        { lead: "5h vs. 7d Spend Shifts", text: "When a 5h marker jumps well past the 7d marker below it, inspect that row for an unexpected spend spike or repeated retries." },
      ],
      formula: { label: "Monthly Total", expr: "Plan + Credits + API = Grand Total" },
      quickControls: [
        "Switch Direct API vs. Market Value to compare actual out-of-pocket API bills against Market Value (retail list-price worth).",
        "Switch Models | Projects, toggle Deprecated Models, or click any column header to sort.",
        "Click any project row to see IDE vs. Gemini API splits, or expand grayscale Other Projects.",
      ],
      docAnchor: DOC_ANCHOR,
      variants: {
        models: {
          label: "Models",
          defaultTab: "Models \u00b7 Direct API",
          whatItAnswers: [{ lead: "Per-Model Daily Spend", text: "Compares daily Direct API out-of-pocket bills against Market Value (public retail list price) across active and retired models." }],
          quickControls: ["Toggle Deprecated Models to include retired tiers in muted gray.", "Click any column header to sort by spend, 5h, or 7d Market Share."],
        },
        projects: {
          label: "Projects",
          defaultTab: "Projects \u00b7 Top-10",
          whatItAnswers: [{ lead: "Top-10 Project Spend", text: "Compares daily Direct API cost and Market Value across your 10 busiest projects, grouping older ones into grayscale Other Projects." }],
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
      defaultTab: "Cache Efficiency",
      whatItAnswers: [
        { lead: "Two Efficiency Views (1 dot = 1 run)", text: "Plots every run across your active timeframe (independent of Workload bar width) in two modes: Cache Efficiency (0%\u2013100% Cache Hit Rate vs. Tokens per run) and Execution Pace (0.5s\u201360s Seconds per Step vs. Tokens per run), keeping scales locked across all tabs." },
        { lead: "Center Rings, Solo Trails & Table", text: "Combined view stamps a center ring (Y, Q, M, W, D, or L/M/H in split view). Focusing a row hides all other dots (0 extra dots) and traces Y/Q/M/W/D \u2192 7d \u2192 5h. Sortable table columns below show First-Pass Clean, Rework, Runs, Avg Steps, Cache %, Sec / Step, and Median Run." },
      ],
      healthyZone: [
        { lead: "Cache Efficiency & Uncached Equivalent", text: "Dashed Uncached Equivalent curves along the top edge mark equal full-price token burn (cached tokens count as 10%, uncached as 100%). Down and left means leaner runs; pairs with the CACHE % highlight and Contours toggle." },
        { lead: "Execution Pace", text: "A clean contour-free view pairing Seconds per Step (0.5s\u201360s) against Tokens per run with the SEC / STEP column highlighted. Down and left means fast steps with low token use." },
      ],
      formula: { label: "Uncached Equivalent", expr: "Tokens \u00d7 (1 \u2212 0.9 \u00d7 CacheRate)" },
      quickControls: [
        "Switch between Cache Efficiency (default, CACHE % highlight + Contours toggle) and Execution Pace (contour-free, SEC / STEP highlight).",
        "Use Runs | Off beside Combined | L-M-H to show or hide individual run dots around center rings.",
        "Click any chip, row, or ring to focus it (0 extra dots) and follow its Y/Q/M/W/D \u2192 7d \u2192 5h trend trail.",
      ],
      docAnchor: DOC_ANCHOR,
      variants: {
        cache: {
          label: "Cache Efficiency",
          defaultTab: "Cache Efficiency",
          whatItAnswers: [{ lead: "Cache Hit Rate vs. Tokens (1 dot = 1 run)", text: "Default view plotting locked 0%\u2013100% Cache Hit Rate against log-scaled Tokens per run across your active timeframe, highlighting the CACHE % table column." }],
          healthyZone: [{ lead: "Dashed Uncached Equivalent Curves", text: "Top-edge dashed Uncached Equivalent curves show equal full-price token burn (cached = 10%, uncached = 100%; down-left is leaner). First-Pass Clean, Rework, Runs, Avg Steps, Cache %, Sec / Step, and Median Run stay sortable below." }],
          formula: { label: "Uncached Equivalent", expr: "Tokens \u00d7 (1 \u2212 0.9 \u00d7 CacheRate)" },
          quickControls: [
            "Toggle Contours under the plot to show or hide the dashed Uncached Equivalent curves (saved across reloads).",
            "Use Runs | Off beside Combined | L-M-H, or focus any row for 0 extra dots and its Y/Q/M/W/D \u2192 7d \u2192 5h trail.",
          ],
        },
        pace: {
          label: "Execution Pace",
          defaultTab: "Execution Pace",
          whatItAnswers: [{ lead: "Seconds per Step vs. Tokens (1 dot = 1 run)", text: "Contour-free view plotting log-scaled Seconds per Step (0.5s\u201360s) against log-scaled Tokens per run on locked scales across Models, Subagents, Projects, and focused rows, highlighting SEC / STEP." }],
          healthyZone: [{ lead: "Fast & Lean Corner", text: "Clusters toward the bottom-left show quick step timing with lean token burn; First-Pass Clean, Rework, Runs, Avg Steps, Cache %, Sec / Step, and Median Run remain sortable in the table below." }],
          formula: null,
          quickControls: [
            "Check the highlighted SEC / STEP column in the table alongside First-Pass Clean, Rework, Runs, Avg Steps, Cache %, and Median Run.",
            "Use Runs | Off or focus any row for 0 extra dots and its locked Y/Q/M/W/D \u2192 7d \u2192 5h trail.",
          ],
        },
      },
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
        { lead: "Logarithmic KB (log) Y-Axis & 20 KB Gemini Cap", text: "Across both Scatter and Over Time \u2192 Payload KB vs. 20 KB Cap, a logarithmic KB (log) Y-axis spreads payloads from 0.5 KB to 300+ KB cleanly while keeping the dashed 20 KB Gemini cap line centered across the plot. Hover tooltips and table cells always show exact un-clamped KB values." },
        { lead: "Recency Fade & Option A 1-to-1 Keyed Trajectories", text: "In Scatter (1 dot = 1 call by wait time vs. payload KB), dots fade across 3 recency tiers (0\u20135h at 95%, 5h\u20137d at 45%, older at 16%). At rest, only the emerald (agy-nexus) and steel-blue (agy-praxis) server-level M \u2192 7d \u2192 5h trajectories appear; tapping 1 or more table rows switches to per-sub-tool trajectories whose colors match each selected row's left dot swatch and accent bar 1-to-1." },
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
      shortLabel: "Hourly",
      title: "Activity by Hour of Day",
      family: "Analytics",
      defaultTab: "24h Whiskers",
      whatItAnswers: [
        { lead: "24-Hour Work Rhythm", text: "Groups workload by hour of day (00\u201323) so you can see peak interactive focus hours and overnight background runs." },
        { lead: "Weekday vs. Weekend", text: "Compares typical weekday rhythm against weekend or scheduled background activity." },
      ],
      healthyZone: [
        { lead: "Predictable Clusters", text: "Clear daytime peaks with flat, low overnight bars usually reflect healthy pacing and scheduled jobs." },
        { lead: "Quiet Off-Hours", text: "Low late-night troughs confirm interactive tasks are wrapping up instead of looping overnight." },
      ],
      formula: null,
      quickControls: [
        "Hover or tap any hour column to read exact step totals and weekday vs. weekend splits.",
        "Combine with a Project Scope or Period filter to check the daily rhythm for one repository.",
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
      if (s.includes("pace") || s.includes("sps") || s.includes("sec")) return "pace";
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
