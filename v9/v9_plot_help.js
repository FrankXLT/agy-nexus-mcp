/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 -- Context-Aware Plot Info Buttons & Top-Layer Help Popovers */
((global) => {
  "use strict";
  const root = global && global.window ? global.window : global;
  const V9 = (root.AgyV9 = root.AgyV9 || root.V9 || {});
  if (!root.V9) root.V9 = V9;

  const SVG_NS = "http://www.w3.org/2000/svg";
  const POPOVER_ID = "v9PlotHelpPopover";
  const TITLE_ID = "v9PlotHelpTitle";
  const EDGE_PAD = 12;
  const TRIGGER_GAP = 8;
  const CARD_SELECTORS = Object.freeze({
    heatmap: "#v9HeatHeading",
    quota: "#v9LiveQuotaTitle",
    workload: "#v9WorkloadUnifiedTitle",
    billing: "#v9BillingUnifiedTitle",
    billing_scatter: "#v9BillingScatterTitle",
    speed: "#v9SpeedTitle",
    task_size: "#v9TaskSizeTitle",
    wire: "#v9WireTitle",
    cidr_radar: "#v9CidrRadarTitle",
    errors: "#v9ErrorsTitle",
    cadence: "#v9CadenceTitle",
  });
  const CARD_KEYS = Object.freeze(Object.keys(CARD_SELECTORS));

  const FB_CARDS = Object.freeze({
    heatmap: ["Activity Heatmap", "Analytics", "52w / Calendar Year", "Shades daily activity squares from quiet to peak across Jan 1\u2013Dec 31 or a trailing 52w window.", "Even bands show steady pace; isolated dark tiles highlight long marathon days.", null, "Switch Jan 1\u2013Dec 31 vs. trailing 52w, or tap any day square to inspect steps and runs."],
    quota: ["Live Quota & Burndown", "Analytics", "5h & 7d Pacers", "Tracks rolling 5h and 7d quota left per pool against live reset countdowns.", "Staying near or above the dashed Expected line keeps headroom; < 20% turns the tail red.", { label: "Exhaustion Alert", expr: "Projected % at Reset < 20% \u2192 red tail" }, "Tap any pool row below the chart to isolate its burn line and check reset countdowns."],
    workload: ["Workload Over Time", "Analytics", "Models \u00b7 L-M-H", "Plots bidirectional Tokens \u2191 (above 0, 0.90 opacity) and Steps \u2193 (below 0, 0.65 opacity, positive ticks) on independent scales; the Steps | Tokens toggle is retired so both stay visible together. Merged table uses a center-zero opposing share caliper (\u2190 Steps % | 0 | Tokens % \u2192) with 7d (|) ticks, 5h drift carets, Tok / Step, and progressive columns (390px 4-col, 860px + Tok / Step & %, 1100px+ + Calls / Errors).", "In L-M-H split, keep simple steps on lighter tiers; check rows where 5h drift carets pull past their 7d (|) guide ticks.", null, "Toggle Combined vs. L-M-H effort split, widen to 860px / 1100px+ for Tok / Step, %, Calls, and Errors, or click any row or chip to focus."],
    billing: ["Daily Cost", "Billing Metrics", "Direct API vs Market", "Tracks daily USD across Models or Top-10 Projects, switching API Cost vs. Market Value, paired with the center-zero opposing share caliper (\u2190 Steps % | 0 | Tokens % \u2192, 7d (|) ticks, 5h drift carets) and progressive columns (390px 4-col, 860px + Tok / Step & %, 1100px+ + Market Value / Direct API $).", "API Cost is actual metered out-of-pocket dollars; Market Value is public retail list price. Watch 5h drift carets vs. 7d (|) guide ticks.", { label: "Monthly Total", expr: "Plan + Credits + API = Grand Total" }, "Switch Direct API vs. Market Value, toggle Deprecated Models, or click column headers to sort."],
    billing_scatter: ["Run Cost Map", "Billing", "Cost vs. Tokens", "Plots every run (1 dot = 1 run): Cost vs. Tokens and Cache Rate vs. Cost using Market Cost (retail list-price value, distinct from metered API Cost).", "Diagonal $/1M contours show unit price (down-right is cheaper); 94% cache line spots costly uncached runs (bottom-right).", { label: "Effective $/1M Tokens", expr: "(Cost / Tokens) \u00d7 1,000,000" }, "Switch Models | Subagents | Projects, Runs | Off, Combined | L-M-H, Contours, or click a row for its Y/Q/M/W/D \u2192 7d \u2192 5h trail."],
    speed: ["Efficiency Map", "Analytics", "Cache Hit Rate", "Plots every run (1 dot = 1 run) across the active timeframe with 0%\u2013100% Cache Hit Rate vertically vs. logarithmic Tokens horizontally across Models | Subagents | Projects, Runs | Off age tiers, and Combined | L-M-H center rings.", "Dashed Uncached Equivalent contours mark equal full-price token burn (down-left is leaner). Focusing a row hides other dots (0 extra dots) and traces its Y/Q/M/W/D \u2192 7d \u2192 5h trail.", { label: "Uncached Equivalent", expr: "Tokens \u00d7 (1 \u2212 0.9 \u00d7 CacheRate)" }, "Switch Models | Subagents | Projects, Runs | Off, Combined | L-M-H, Contours, or click any row to follow its Y/Q/M/W/D \u2192 7d \u2192 5h trail."],
    task_size: ["Step Scale & Pace Deviation", "Analytics", "Swimlane Scatter", "Swimlane Pace-Deviation Scatter with shared logarithmic Steps per Run (1\u2013500+, faint 35-step guide) on X and one horizontal lane per Model, Subagent, Project, or Session on Y, paired with a synced Booktabs table featuring a sortable In Bounds % column immediately left of Rework on Models and Subagents views (1-decimal, switching dynamically between Ratio and Seconds, weighted rollup on Other rows) beside Rework count and 1-decimal percentage (for non-zero rework) of scored outcome runs matching the complement of Clean %.", "Target Zones (default ON, single consolidated toggle) renders a fast-floor pace corridor per Subagent role and Model effort tier using a split underlay tint (behind scatter dots) and a hollow crisp 1.25px border frame (above dots, below Trajectory pucks, border-only hover so inner dots remain individually hoverable): horizontal from the approved step floor to the configured max step cap, and vertical down to the lane fast floor above any untimed rail up to +1.5s vs median in Seconds mode or 1.35\u00d7 base pace in Ratio mode (fast runs always count as in bounds; untimed rows show a centerline horizontal step-range bracket). Left of the box signals heavyweight tier overkill on tiny tasks, right signals step-cap overruns, and above signals child dispatch wait or context stall drag. Each timed run plots vertically around its lane's dashed median pace centerline \u2014 Ratio mode (\u00bd\u00d7 fast below, 1\u00d7 centerline, 2\u00d7 slow drag above) or Seconds mode (\u00b1\u0394s/st); archived runs without step timers appear as hollow centerline dots. Labeled circular trajectory pucks (Y/Q/M/W/D/S dashed baseline ring, 7d solid medium ring, 5h bold high-contrast ring) connect via rim-to-rim dashed arrows with contrast halos, matching Efficiency Map; single-stop lanes show a lone labeled span-center puck.", null, "Switch Models | Subagents | Projects/Sessions, Combined | L-M-H, and Ratio | Seconds; toggle Target Zones (default ON, split underlay tint + hollow crisp 1.25px border frame with border-only hover), Envelope (P25\u2013P75 box), Trajectories (off shows the single labeled span center puck: Y/Q/M/W/D/S in Combined mode or L/M/H tier badge in L-M-H mode), Rework Rings, and Deprecated (N) (Models), or click the synced Booktabs table (sortable In Bounds % left of Rework on Models and Subagents; footer legend mirrors span center, L-M-H, and the dynamic span-letter \u2192 7d \u2192 5h trajectory key)."],
    wire: ["MCP Wire Footprint", "Analytics", "20 KB Gemini cap", "Switch top-right between Scatter (1 dot = 1 tool call by wait time on an adaptive 1ms / 0.2ms log-X horizontal floor: 0.2ms automatically when the active window contains any positive call below 0.95ms, collapsing to 1ms when all calls are 0.95ms or higher so no empty left space appears, with 0.01ms fractional latency precision on new calls and zero fake jitter on legacy whole-integer rows vs. payload KB) and Over Time (three period-synced views on exact 100%-window buckets). Both Scatter and Over Time \u2192 Payload KB vs. 20 KB Cap use a logarithmic KB (log) Y-axis from a 0.1 KB (100-byte) exact byte-ratio vertical floor (0.1, 0.5, 2, 5, 20, 50, 100, 300 KB) computed from exact bytes / 1024 (preferring raw bytes over pre-rounded KB) with the 20 KB Gemini Web cap dashed line intact across the plot; exact un-clamped KB appears in tooltips and table cells. Dots fade in 3 recency tiers (0\u20135h at 95%, 5h\u20137d at 45%, older at 16%). At rest, only the emerald (agy-nexus) and steel-blue (agy-praxis) server-level M \u2192 7d \u2192 5h drift trajectories (sharing the adaptive 1ms / 0.2ms and 0.1 KB bounds) show; tapping 1 or more table rows switches to per-sub-tool trajectories whose colors match each selected row's left dot swatch and accent bar 1-to-1.", "Keep Gemini Web, Mobile, and Cloud inner replies \u2264 18.5 KB and outer envelopes \u2264 19.8 KB so calls stay green under the 20 KB Gemini cap; Local IDE calls are uncapped. In Over Time, pick Volume & Over-Cap Bars (stacked bars + dashed P95 KB or P95 ms overlay), Payload KB vs. 20 KB Cap (KB (log) dots + P50/P95 trend lines vs. 20 KB Gemini cap), or Latency P50 / P95 (response-time P50/P95 lines + optional dots).", { label: "Wire Budget", expr: "Gemini Web/Cloud \u2264 20 KB (Inner \u2264 18.5 KB \u00b7 Outer \u2264 19.8 KB); Local IDE uncapped" }, "Switch Scatter | Over Time, and use the rectangular segmented bottom bar: All | agy-nexus | agy-praxis (plus any active MCP server, clean labels with hover totals), Calls | Off, and Trajectories | Off. In Top MCP Sub-Tools, read P50 / P95 ms, P50 / P95 KB, and Wire Share with 5h and 7d drift carets; tap rows to switch from resting server trajectories to 1-to-1 color-keyed sub-tool trajectories."],
    cidr_radar: ["Doorway CIDR Radar & Recency Map", "Security", "Proportional IPs \u00b7 Log Recency", "Tracks doorway network access across External /mcp, Local /praxis, Studio /web, and Signed Media grouped into /24 IPv4 and /48 IPv6 CIDR lanes per User and Profile (zero AI model names tracked or stored).", "X-axis lane widths scale proportionally to unique IPs (#1..#N, 32px min tap floor); Y-axis shows log minutes since last seen (<1m to 30d) with dashed 5h and 7d horizons. Emerald is Lease Success >=94%, amber is Handshake / Re-Auth Prompt, crimson is Denied / Unauthorized Probe, and a dashed slate ring is Blocked at Cloudflare Edge.", null, "Toggle Proportional IPs | Equal Lanes or Mask CIDRs, tap a lane for Solo CIDR Lane or Block at CF / Unblock, and Export Verified CIDRs for Nexus MCP Router, Cloudflare, and NPM Nginx."],
    errors: ["Model & Connection Errors", "Analytics", "Stream & Provider", "Stacks daily or hourly errors across 429, 5xx Overload, Stream Drops, Token Limits, and Auth/Budget.", "Near-zero active errors keep waves smooth; startup auth checks stay excluded.", null, "Click Disconnect Details or Stream Drops to inspect restart, timeout, and provider reset breakdowns."],
    cadence: ["Manual vs. Automated Rhythm", "Analytics", "Manual vs. Automated \u00b7 00h\u201323h", "Switches between Manual vs. Automated (default) and By Model across 00h\u201323h, plotting Tokens \u2191 (above 0) and Steps \u2193 (below 0, positive ticks) to separate interactive IDE work from unattended automated runs (headless auto-waves, background API jobs, scheduled digests/timers), with a calm single-hue Manual baseline when 0% automated.", "Track the live Now cursor, dashed 5h Reset vertical pin (with subtle pre-reset shading when ahead today), 7d Avg dashed trace, optional P25\u2013P75 band, and active-only violet Last 5h markers.", null, "Switch Manual vs. Automated | By Model, toggle the P25\u2013P75 band, or click a 4-row Daypart Booktabs row (Automated % share bar + Now/5h Reset badges) for 6h focus and All 24 Hours reset."],
  });
  const FB_VARIANTS = Object.freeze({
    workload: {
      models: ["Models", "Models \u00b7 L-M-H", "Plots bidirectional Tokens \u2191 (0.90 opacity) and Steps \u2193 (0.65 opacity, positive ticks) across model tiers with the opposing share caliper (\u2190 Steps % | 0 | Tokens % \u2192, 7d | ticks, 5h carets, Tok / Step, Calls / Errors)."],
      subagents: ["Subagents", "Subagents \u00b7 L-M-H", "Tracks bidirectional Tokens \u2191 and Steps \u2193 across main and helper subagents with the center-zero opposing share caliper and progressive columns."],
      projects: ["Projects", "Projects \u00b7 Top-10", "Compares bidirectional Tokens \u2191 and Steps \u2193 across Top-10 active project colors (grouping older repos into Other Projects) with the opposing share caliper."],
      sessions: ["Sessions", "Sessions \u00b7 Scoped", "Plots individual sessions on bidirectional Tokens \u2191 / Steps \u2193 scales so long marathons and spikes stand out beside the opposing share caliper."],
    },
    billing: {
      models: ["Models", "Models \u00b7 Direct API", "Compares daily Direct API out-of-pocket spend against Market Value across model tiers with the opposing share caliper (\u2190 Steps % | 0 | Tokens % \u2192), Tok / Step (860px+), and Market Value / Direct API $ (1100px+)."],
      projects: ["Projects", "Projects \u00b7 Top-10", "Compares daily spend across Top-10 project colors (grouping older repos into Other Projects) with the opposing share caliper, Tok / Step, and Market Value / Direct API $ columns."],
    },
    billing_scatter: {
      cost_tokens: ["Cost vs. Tokens", "Cost vs. Tokens", "Plots log-scaled Market Cost per run (retail list price, distinct from metered API Cost) vs. Tokens.", "Diagonal $/1M Tokens contours ($0.25/1M to $15/1M) show price per token: lower-right is cheaper.", { label: "Effective $/1M Tokens", expr: "(Cost / Tokens) \u00d7 1,000,000" }],
      cache_cost: ["Cache Rate vs. Cost", "Cache Rate vs. Cost", "Plots 0%\u2013100% Cache Hit Rate against log-scaled Market Cost per run (retail list-price value).", "The 94% line separates cold starts (bottom-left) from pricey uncached runs (bottom-right) and large cached runs (top-right).", { label: "Cache Hit Target", expr: "Cache Hit Rate \u2265 94%" }],
    },
    speed: {
      cache: ["Cache Hit Rate", "Cache Hit Rate", "Plots every run (1 dot = 1 run) by 0%\u2013100% Cache Hit Rate vertically vs. logarithmic Tokens horizontally across Models | Subagents | Projects, Runs | Off, and Combined | L-M-H.", "Dashed Uncached Equivalent contours trace full-price token burn (cached = 10%, uncached = 100%; down-left is leaner).", { label: "Uncached Equivalent", expr: "Tokens \u00d7 (1 \u2212 0.9 \u00d7 CacheRate)" }],
    },
  });

  const supportsPopover = () => typeof HTMLElement !== "undefined" && Object.hasOwn(HTMLElement.prototype, "popover");
  let popoverEl = null;
  let uiNodes = null;
  let activeKey = null;
  let activeTrigger = null;
  let listenersBound = false;

  const normWorkloadTab = (r) => { const s = String(r || "models").trim().toLowerCase(); return s.startsWith("subagent") || s === "agent" || s === "agents" ? "subagents" : s.startsWith("project") ? "projects" : s.startsWith("session") ? "sessions" : "models"; };
  const normSpeedView = () => "cache";
  const normBillingScatterView = (r) => { const s = String(r || "").trim().toLowerCase(); return (s === "cache_cost" || s === "cache" || s.includes("cache")) ? "cache_cost" : "cost_tokens"; };
  const formatDifficultyLabel = (r) => { const s = String(r || "").trim().toLowerCase(); return (!s || s === "all" || s === "combined") ? "" : (s === "l" || s === "low") ? "low" : (s === "m" || s === "med" || s === "medium") ? "medium" : (s === "h" || s === "high") ? "high" : s.slice(0, 16); };

  function readScopeLabel() {
    const scope = V9.state?.bundle?.project_scope;
    if (!scope) return "";
    if (typeof scope === "string") { const s = scope.trim(); return !s || s.toLowerCase() === "all" ? "" : s.slice(0, 48); }
    if (typeof scope === "object") {
      const mode = String(scope.mode || "").trim().toLowerCase();
      if (mode === "all" || mode === "global") return "";
      const raw = String(scope.project_name || scope.label || scope.name || scope.project_id || "").trim();
      return raw && raw.toLowerCase() !== "all" ? raw.slice(0, 48) : "";
    }
    return "";
  }

  function resolveLiveContext(key) {
    const scopeLabel = readScopeLabel();
    if (key === "workload") {
      const wu = V9.WorkloadUnified;
      const rawTab = normWorkloadTab(typeof wu?.getTab === "function" ? wu.getTab() : "models");
      const tab = normWorkloadTab(rawTab === "projects" && scopeLabel ? "sessions" : rawTab);
      const diffRaw = String(typeof wu?.getDifficulty === "function" ? wu.getDifficulty() : "combined").trim().toLowerCase();
      return { variant: tab, scopeLabel, isSplit: diffRaw === "lmh" || diffRaw === "split" || diffRaw === "l-m-h" || diffRaw === "by_difficulty" };
    }
    if (key === "billing") {
      const rawTab = String(V9.BillingUnified?.getTab?.() || "models").trim().toLowerCase();
      return { variant: !scopeLabel && rawTab.startsWith("project") ? "projects" : "models", scopeLabel };
    }
    if (key === "speed" || key === "billing_scatter") {
      const card = key === "billing_scatter" ? V9.BillingScatter : V9.SpeedCard;
      const st = typeof card?.getState === "function" ? (card.getState() || {}) : {};
      const rawPreset = String(st.effectivePreset || st.preset || st.view || "").trim().toLowerCase();
      const diffRaw = String(st.difficulty || "").trim().toLowerCase();
      const normFn = key === "billing_scatter" ? normBillingScatterView : normSpeedView;
      return { variant: rawPreset ? normFn(rawPreset) : "", scopeLabel, preset: rawPreset, diffRaw, diffLbl: formatDifficultyLabel(diffRaw), overlay: String(st.overlay || "off").trim().toLowerCase(), isSolo: Boolean(st.soloKey) };
    }
    return { scopeLabel };
  }

  function resolveFallbackEntry(key, ctx) {
    const row = Object.hasOwn(FB_CARDS, key) ? FB_CARDS[key] : null;
    if (!row) {
      return {
        cardKey: key, anchorId: `plot-guide-${key}`, title: "Chart Guide", family: "Analytics", defaultTab: "", variantLabel: "",
        whatItAnswers: [{ lead: "Overview", text: "Summarizes activity metrics for the active filter scope and timeframe." }],
        healthyZone: [{ lead: "Baseline", text: "Compare values against recent days to spot sudden shifts." }],
        formula: null, quickControls: ["Tap any legend item or data point to inspect details."],
      };
    }
    const vMap = Object.hasOwn(FB_VARIANTS, key) ? FB_VARIANTS[key] : null;
    const v = ctx.variant && vMap && Object.hasOwn(vMap, ctx.variant) ? vMap[ctx.variant] : null;
    const whatItAnswers = [{ lead: v ? v[0] : row[0], text: v && v[2] ? v[2] : row[3] }];
    if (ctx.scopeLabel) whatItAnswers.push({ lead: "Active Scope", text: `Scoped to ${ctx.scopeLabel}.` });
    const healthyZone = [{ lead: "3-Second Read", text: v && v[3] ? v[3] : row[4] }];
    return {
      cardKey: key, anchorId: `plot-guide-${key}`, title: row[0], family: row[1],
      defaultTab: v ? v[1] : row[2], variantLabel: v ? v[0] : "",
      whatItAnswers, healthyZone, formula: v && v.length >= 5 ? v[4] : row[5], quickControls: [row[6]],
    };
  }

  const flattenBullets = (list) => (Array.isArray(list) ? list : []).map((b) => (b?.lead ? `${b.lead}: ${b.text || ""}` : String(b?.text || ""))).filter(Boolean).join(" ");

  function getContent(cardKey) {
    const key = String(cardKey || "").trim().toLowerCase();
    const ctx = resolveLiveContext(key);
    const resolved = V9.PlotGuideData?.resolveEntry?.(key, ctx) || null;
    const entry = resolved || resolveFallbackEntry(key, ctx);
    const answers = entry.whatItAnswers.slice();
    const guides = entry.healthyZone.slice();
    const controls = entry.quickControls.slice();
    let title = entry.title;
    let presetLabel = entry.defaultTab || entry.variantLabel || "";

    if (key === "workload") {
      presetLabel = `${(entry.variantLabel || "Models").trim()} \u00b7 ${ctx.isSplit ? "L-M-H" : "Combined"}`;
      guides.unshift({
        lead: ctx.isSplit ? "L-M-H Effort Split" : "Combined View",
        text: ctx.isSplit ? "Separates low, medium, and high-effort tiers in each time bucket." : "Totals all effort tiers per bucket (switch to L-M-H to inspect effort split).",
      });
    } else if (key === "billing") {
      const joined = flattenBullets(guides);
      if (!joined.includes("API Cost") || !joined.includes("Market Value")) {
        guides.push({ lead: "API Cost vs. Market Value", text: "API Cost is actual metered out-of-pocket dollars; Market Value is retail list-price worth, paired with the center-zero opposing share caliper (7d | ticks and 5h drift carets)." });
      }
    } else if (key === "speed" || key === "billing_scatter") {
      if (entry.variantLabel) title = `${entry.title} \u2014 ${entry.variantLabel}`;
      if (!entry.variantLabel && ctx.preset && ctx.preset !== "default" && ctx.preset !== "all") {
        answers.push({ lead: "Active View", text: `View: ${ctx.preset.replace(/[_-]+/g, " ").slice(0, 24)}.` });
      }
      if (ctx.diffRaw === "split" || ctx.diffRaw === "lmh" || ctx.diffRaw === "l-m-h" || ctx.diffRaw === "by_difficulty") answers.push({ lead: "Effort Split", text: "Split into L-M-H effort tiers (L/M/H center rings)." });
      else if (ctx.diffLbl) answers.push({ lead: "Effort Filter", text: `Filtered to ${ctx.diffLbl} effort.` });
      const scaleDesc = key === "billing_scatter"
        ? (ctx.variant === "cache_cost" ? "X (Log Market Cost) and Y (0%\u2013100% Cache Hit Rate)" : "X (Log Tokens) and Y (Log Market Cost)")
        : "X (Log Tokens) and Y (0%\u2013100% Cache Hit Rate)";
      guides.push({ lead: "Locked Scales", text: `${scaleDesc} stay locked across Models, Subagents, Projects, and focused rows.` });
      if (ctx.isSolo) guides.push({ lead: "Focused Row Trail", text: "Hides other rows completely (0 extra dots) and shows the Y/Q/M/W/D \u2192 7d \u2192 5h path." });
      if (ctx.overlay === "runs" || ctx.overlay === "scatter" || ctx.overlay === "age") guides.push({ lead: "Runs Shown (1 dot = 1 run)", text: "Draws individual runs faded by age behind center rings (Y, Q, M, W, D or L/M/H)." });
      else if (ctx.overlay === "off") guides.push({ lead: "Runs Hidden", text: "Shows only clean center rings (Y, Q, M, W, D or L/M/H) and focused trend trails." });
    }

    return {
      cardKey: entry.cardKey || key, anchorId: entry.anchorId || `plot-guide-${key}`, title,
      family: entry.family || "Analytics", presetLabel,
      answers: flattenBullets(answers), guides: flattenBullets(guides), tip: controls.join(" "),
      formula: entry.formula || null, quickControls: controls, whatItAnswers: answers, healthyZone: guides,
    };
  }

  function createSvgEl(tag, attrs) {
    const node = document.createElementNS(SVG_NS, tag);
    Object.keys(attrs).forEach((k) => node.setAttribute(k, attrs[k]));
    return node;
  }
  function buildIcon(size, vb, shapes) {
    const svg = createSvgEl("svg", { class: size === 16 ? "v9-info-btn-svg" : "", width: String(size), height: String(size), viewBox: vb, fill: "none", stroke: "currentColor", "stroke-width": size === 16 ? "1.35" : "1.5", "stroke-linecap": "round", "aria-hidden": "true" });
    shapes.forEach(([t, a]) => svg.appendChild(createSvgEl(t, a)));
    return svg;
  }
  const buildInfoIcon = () => buildIcon(16, "0 0 16 16", [["circle", { cx: "8", cy: "8", r: "6.4" }], ["path", { d: "M8 7.2v4" }], ["circle", { cx: "8", cy: "4.9", r: "0.85", fill: "currentColor", stroke: "none" }]]);
  const buildCloseIcon = () => buildIcon(12, "0 0 12 12", [["path", { d: "M2.5 2.5l7 7M9.5 2.5l-7 7" }]]);
  function el(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null) node.textContent = String(text);
    return node;
  }

  function openGuideInSettings(cardKey, prevTrigger) {
    const anchor = cardKey ? `plot-guide-${cardKey}` : "plot-guide-heatmap";
    const drawer = root.AgyV9?.ProfileDrawer || V9.ProfileDrawer;
    if (typeof drawer?.openSection === "function") { drawer.openSection("support", { anchor, triggerEl: prevTrigger }); return; }
    const about = root.AgyV9?.AboutModal || V9.AboutModal;
    if (typeof about?.openDialog === "function") { about.openDialog("support"); root.AgyV9?.PlotGuide?.scrollToCard?.(anchor); }
  }

  function ensurePopover() {
    if (popoverEl && popoverEl.isConnected) return popoverEl;
    if (typeof document === "undefined" || !document.body) return null;
    const stale = document.getElementById(POPOVER_ID);
    if (stale && stale.parentNode) stale.parentNode.removeChild(stale);

    const pop = el("div", "v9-plot-help-pop");
    pop.id = POPOVER_ID;
    pop.setAttribute("role", "dialog");
    pop.setAttribute("aria-modal", "false");
    pop.setAttribute("aria-labelledby", TITLE_ID);
    pop.tabIndex = -1;
    if (supportsPopover()) pop.setAttribute("popover", "manual");
    else { pop.style.zIndex = "9999"; pop.hidden = true; pop.style.display = "none"; }
    Object.assign(pop.style, { position: "fixed", margin: "0", right: "auto", bottom: "auto", maxWidth: "min(420px, calc(100vw - 24px))" });

    const head = el("div", "v9-plot-help-head");
    const headMain = el("div", "v9-plot-help-head-main");
    const titleNode = el("h3", "v9-plot-help-title");
    titleNode.id = TITLE_ID;
    const pillNode = el("span", "v9-plot-help-pill");
    pillNode.hidden = true;
    headMain.appendChild(titleNode);
    headMain.appendChild(pillNode);

    const closeBtn = el("button", "v9-plot-help-close");
    closeBtn.type = "button";
    closeBtn.setAttribute("aria-label", "Close help");
    closeBtn.appendChild(buildCloseIcon());
    closeBtn.addEventListener("click", (ev) => { ev.stopPropagation(); close(true); });
    head.appendChild(headMain);
    head.appendChild(closeBtn);
    pop.appendChild(head);

    const body = el("div", "v9-plot-help-body");
    const makeSection = (heading, field, listCls) => {
      const sec = el("section", "v9-plot-help-sec");
      sec.appendChild(el("h4", "v9-plot-help-k", heading));
      const list = el("ul", `${listCls} v9-plot-help-v`);
      list.setAttribute("data-help-field", field);
      sec.appendChild(list);
      body.appendChild(sec);
      return list;
    };

    const answersList = makeSection("What You Are Looking At", "answers", "v9-plot-help-bullets");
    const guidesList = makeSection("How to Read Trends in 3 Seconds", "guides", "v9-plot-help-bullets");
    const formulaWrap = el("div", "v9-plot-help-formula");
    formulaWrap.hidden = true;
    const formulaLabel = el("span", "v9-plot-help-formula-label");
    const formulaExpr = el("code", "v9-plot-help-formula-expr");
    formulaWrap.appendChild(formulaLabel);
    formulaWrap.appendChild(formulaExpr);
    body.appendChild(formulaWrap);
    const controlsList = makeSection("What to Try When It Shifts", "tip", "v9-plot-help-controls");
    pop.appendChild(body);

    const foot = el("div", "v9-plot-help-foot");
    const guideBtn = el("button", "v9-plot-help-guide-link", "Open Full Plot Guide in Settings \u2192");
    guideBtn.type = "button";
    guideBtn.setAttribute("aria-label", "Open Full Plot Guide in Settings Support and Glossary");
    guideBtn.addEventListener("click", (ev) => {
      ev.stopPropagation();
      const cardKey = activeKey || "";
      const prevTrigger = activeTrigger;
      close(false);
      openGuideInSettings(cardKey, prevTrigger);
    });
    foot.appendChild(guideBtn);
    pop.appendChild(foot);

    document.body.appendChild(pop);
    popoverEl = pop;
    uiNodes = { titleNode, pillNode, answersList, guidesList, formulaWrap, formulaLabel, formulaExpr, controlsList, guideBtn };
    return pop;
  }

  function renderBullets(listEl, items) {
    listEl.textContent = "";
    const rows = Array.isArray(items) ? items : [];
    for (let i = 0; i < rows.length; i += 1) {
      const item = rows[i] || {};
      const li = document.createElement("li");
      if (item.lead) {
        li.appendChild(el("strong", "v9-plot-help-lead", `${item.lead}:`));
        li.appendChild(document.createTextNode(` ${String(item.text || "")}`));
      } else {
        li.textContent = String(item.text || "");
      }
      listEl.appendChild(li);
    }
  }

  function renderControls(listEl, items) {
    listEl.textContent = "";
    const rows = Array.isArray(items) ? items : [];
    for (let i = 0; i < rows.length; i += 1) listEl.appendChild(el("li", "", rows[i]));
  }

  function isOpen() {
    if (!popoverEl || !activeKey) return false;
    if (supportsPopover()) {
      try { return popoverEl.matches(":popover-open") || (popoverEl.getAttribute("data-open") === "true" && popoverEl.style.display === "block"); }
      catch (_err) { return popoverEl.getAttribute("data-open") === "true"; }
    }
    return !popoverEl.hidden && popoverEl.style.display !== "none";
  }

  function positionPopover(pop, trigger) {
    if (!pop || !trigger || typeof trigger.getBoundingClientRect !== "function") return;
    const tr = trigger.getBoundingClientRect();
    const pr = pop.getBoundingClientRect();
    const vw = root.innerWidth || document.documentElement?.clientWidth || 1024;
    const vh = root.innerHeight || document.documentElement?.clientHeight || 768;
    const popW = pr.width > 0 ? pr.width : Math.min(420, Math.max(220, vw - EDGE_PAD * 2));
    const popH = pr.height > 0 ? pr.height : 240;
    let top = tr.bottom + TRIGGER_GAP;
    if (top + popH > vh - EDGE_PAD && tr.top - TRIGGER_GAP - popH >= EDGE_PAD) top = tr.top - TRIGGER_GAP - popH;
    const left = Math.min(Math.max(EDGE_PAD, tr.left), Math.max(EDGE_PAD, vw - popW - EDGE_PAD));
    top = Math.min(Math.max(EDGE_PAD, top), Math.max(EDGE_PAD, vh - popH - EDGE_PAD));
    pop.style.left = `${Math.round(left)}px`;
    pop.style.top = `${Math.round(top)}px`;
  }

  const onDocKeydown = (ev) => { if (ev && ev.key === "Escape" && isOpen()) { ev.preventDefault(); close(true); } };
  const onDocOutside = (ev) => {
    if (!isOpen() || !popoverEl) return;
    const t = ev && ev.target;
    if (t && (popoverEl.contains(t) || (activeTrigger && activeTrigger.contains(t)))) return;
    close(false);
  };
  const onWinResize = () => {
    if (!isOpen() || !popoverEl) return;
    if (!activeTrigger || !activeTrigger.isConnected) { close(false); return; }
    positionPopover(popoverEl, activeTrigger);
  };
  const onDocScroll = (ev) => {
    if (!isOpen() || !popoverEl || (ev && ev.target && popoverEl.contains(ev.target))) return;
    close(false);
  };

  function toggleGlobalListeners(bind) {
    if (bind === listenersBound || typeof document === "undefined") return;
    const docFn = bind ? document.addEventListener.bind(document) : document.removeEventListener.bind(document);
    docFn("keydown", onDocKeydown);
    docFn("pointerdown", onDocOutside, true);
    docFn("click", onDocOutside, true);
    docFn("scroll", onDocScroll, true);
    const winFn = bind ? root.addEventListener : root.removeEventListener;
    if (typeof winFn === "function") winFn.call(root, "resize", onWinResize);
    listenersBound = bind;
  }

  const hideFallback = (pop) => { pop.hidden = true; pop.style.display = "none"; };

  function clearPopoverContent() {
    if (!uiNodes) return;
    [uiNodes.titleNode, uiNodes.pillNode, uiNodes.answersList, uiNodes.guidesList, uiNodes.controlsList, uiNodes.formulaLabel, uiNodes.formulaExpr].forEach((n) => { n.textContent = ""; });
    uiNodes.pillNode.hidden = true;
    uiNodes.formulaWrap.hidden = true;
  }

  function close(restoreFocus) {
    const prevTrigger = activeTrigger;
    if (prevTrigger) prevTrigger.setAttribute("aria-expanded", "false");
    activeKey = null;
    activeTrigger = null;
    toggleGlobalListeners(false);
    if (popoverEl) {
      popoverEl.removeAttribute("data-open");
      popoverEl.removeAttribute("data-help-card");
      if (supportsPopover()) {
        try { if (popoverEl.matches(":popover-open")) popoverEl.hidePopover(); else hideFallback(popoverEl); }
        catch (_err) { hideFallback(popoverEl); }
      } else {
        hideFallback(popoverEl);
      }
      clearPopoverContent();
    }
    if (restoreFocus && prevTrigger && prevTrigger.isConnected && typeof prevTrigger.focus === "function") prevTrigger.focus();
  }

  function findExistingButton(titleEl, cardKey) {
    const kids = titleEl.children || [];
    for (let i = 0; i < kids.length; i += 1) {
      const child = kids[i];
      if (child.classList && child.classList.contains("v9-info-btn") && child.getAttribute("data-plot-help") === cardKey) return child;
    }
    return null;
  }

  function findTriggerForCard(cardKey) {
    if (typeof document === "undefined" || !Object.hasOwn(CARD_SELECTORS, cardKey)) return null;
    const titleEl = document.querySelector(CARD_SELECTORS[cardKey]);
    return titleEl ? (findExistingButton(titleEl, cardKey) || titleEl) : null;
  }

  function open(cardKey, triggerEl) {
    const key = String(cardKey || "").trim().toLowerCase();
    const pop = ensurePopover();
    if (!pop || !uiNodes) return false;
    const trigger = triggerEl || findTriggerForCard(key);
    if (activeTrigger && activeTrigger !== trigger) activeTrigger.setAttribute("aria-expanded", "false");
    const content = getContent(key);
    uiNodes.titleNode.textContent = content.title;
    uiNodes.pillNode.textContent = content.presetLabel || "";
    uiNodes.pillNode.hidden = !content.presetLabel;
    renderBullets(uiNodes.answersList, content.whatItAnswers);
    renderBullets(uiNodes.guidesList, content.healthyZone);
    const hasFormula = Boolean(content.formula && content.formula.expr);
    uiNodes.formulaLabel.textContent = hasFormula ? (content.formula.label || "Formula / Scale") : "";
    uiNodes.formulaExpr.textContent = hasFormula ? content.formula.expr : "";
    uiNodes.formulaWrap.hidden = !hasFormula;
    renderControls(uiNodes.controlsList, content.quickControls);
    uiNodes.guideBtn.setAttribute("aria-label", `Open full ${content.title} guide in Settings Support and Glossary`);

    activeKey = key;
    activeTrigger = trigger || null;
    pop.setAttribute("data-help-card", key);
    pop.setAttribute("data-open", "true");
    if (activeTrigger) activeTrigger.setAttribute("aria-expanded", "true");
    pop.hidden = false;
    if (supportsPopover()) {
      pop.style.display = "";
      try { if (!pop.matches(":popover-open")) pop.showPopover(); }
      catch (_err) { pop.setAttribute("data-open", "true"); pop.style.zIndex = "9999"; pop.style.display = "block"; }
    } else {
      pop.style.display = "block";
    }
    positionPopover(pop, activeTrigger);
    toggleGlobalListeners(true);
    return true;
  }

  /** Idempotently append a 16px circular SVG info button inside a card heading without altering textContent. */
  function attach(cardKey, titleEl) {
    const key = String(cardKey || "").trim().toLowerCase();
    if (!key || typeof document === "undefined") return null;
    const target = titleEl || (Object.hasOwn(CARD_SELECTORS, key) ? document.querySelector(CARD_SELECTORS[key]) : null);
    if (!target) return null;
    const existing = findExistingButton(target, key);
    const label = `About ${getContent(key).title}`;
    if (existing) { existing.setAttribute("aria-label", label); return existing; }
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "v9-info-btn";
    btn.setAttribute("data-plot-help", key);
    btn.setAttribute("aria-label", label);
    btn.setAttribute("aria-expanded", activeKey === key && isOpen() ? "true" : "false");
    btn.setAttribute("aria-controls", POPOVER_ID);
    btn.appendChild(buildInfoIcon());
    btn.addEventListener("click", (ev) => {
      ev.stopPropagation();
      ev.preventDefault();
      if (isOpen() && activeKey === key) close(false); else open(key, btn);
    });
    target.appendChild(btn);
    return btn;
  }

  function attachAll() {
    const attached = {};
    for (let i = 0; i < CARD_KEYS.length; i += 1) {
      const btn = attach(CARD_KEYS[i]);
      if (btn) attached[CARD_KEYS[i]] = btn;
    }
    return attached;
  }

  V9.PlotHelp = { attach, attachAll, open, close, getContent, isOpen, CARD_KEYS };
})(typeof window !== "undefined" ? window : globalThis);
