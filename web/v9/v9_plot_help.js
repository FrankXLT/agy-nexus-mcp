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
  const EDGE_PAD = 8;
  const TRIGGER_GAP = 8;
  const CARD_SELECTORS = Object.freeze({
    heatmap: "#v9HeatHeading",
    quota: "#v9LiveQuotaTitle",
    workload: "#v9WorkloadUnifiedTitle",
    billing: "#v9BillingUnifiedTitle",
    speed: "#v9SpeedTitle",
    wire: "#v9WireTitle",
    cadence: "#v9CadenceTitle",
  });
  const CARD_KEYS = Object.freeze(Object.keys(CARD_SELECTORS));

  const WORKLOAD_TAB_MAP = Object.freeze({
    models: {
      answers: "Breaks down step and token workload across model tiers over time to show where reasoning capacity goes.",
      tip: "Toggle Combined vs. L-M-H complexity split, or use the Deprecated Models toggle to inspect retired tiers.",
    },
    subagents: {
      answers: "Tracks workload delegated across orchestrator and subagent roles over time to reveal handoff balance.",
      tip: "Switch between Combined and L-M-H complexity split to see which subagent roles absorb high-difficulty steps.",
    },
    projects: {
      answers: "Compares workload share across Top-10 active project color assignments over time, grouping older repos in the grayscale Other Projects rollup.",
      tip: "Tap any Top-10 project chip or bar segment to isolate it, or switch Combined vs. L-M-H complexity split.",
    },
    sessions: {
      answers: "Plots workload by individual session over time so heavy marathons and burst runs stand out immediately.",
      tip: "Tap a session segment to focus its burst window, or toggle Combined vs. L-M-H complexity split.",
    },
  });

  const SPEED_VIEW_MAP = Object.freeze({
    speed: {
      title: "Efficiency Map — First-Pass Speed",
      answers: "Maps First-Pass Speed (clean runs without retries), with presets for Cache Efficiency, 7d Code Survival, and Rework Drag.",
      guides: "Upper-left is the healthy zone (fast completion with high first-pass rate); lower-right flags slow runs needing retries.",
    },
    cache: {
      title: "Efficiency Map — Cache Efficiency",
      answers: "Maps locked 0%\u2013100% Cache Hit Rate against Log-Scaled Tokens per Run (3k, 10k, 30k, 100k, 300k, 1M) so lightweight scout runs and full orchestrator runs spread cleanly, alongside First-Pass Speed, 7d Code Survival, and Rework Drag presets.",
      guides: "Dashed equal-burn contour guides trace constant Uncached Equivalent (cached = 10% weight, uncached = 100% weight; Tokens \u00d7 (1 \u2212 0.9 \u00d7 CacheRate)). A True Lean Win shifts down-and-left into a lower burn contour (even if shorter prefixes lower cache %), versus prefix bloat shifting straight down or down-and-right.",
    },
    survival: {
      title: "Efficiency Map — 7d Code Survival",
      answers: "Maps 7d Code Survival (edits remaining intact after seven days), alongside First-Pass Speed, Cache Efficiency, and Rework Drag presets.",
      guides: "High survival near the top reflects durable edits; steep drops highlight rushed patches or shifting requirements.",
    },
    rework: {
      title: "Efficiency Map — Rework Drag",
      answers: "Maps Rework Drag (effort spent fixing prior outputs), alongside First-Pass Speed, Cache Efficiency, and 7d Code Survival presets.",
      guides: "Lower drag percentages are healthier; elevated clusters mark workflows that benefit from tighter upfront specs.",
    },
  });

  const supportsPopover = () => typeof HTMLElement !== "undefined" && Object.hasOwn(HTMLElement.prototype, "popover");
  let popoverEl = null;
  let titleNode = null;
  let fieldNodes = null;
  let activeKey = null;
  let activeTrigger = null;
  let listenersBound = false;

  function normWorkloadTab(raw) {
    const s = String(raw || "models").trim().toLowerCase();
    if (s.startsWith("subagent") || s === "agent" || s === "agents") return "subagents";
    if (s.startsWith("project")) return "projects";
    if (s.startsWith("session")) return "sessions";
    return "models";
  }

  function normSpeedView(raw) {
    const s = String(raw || "speed").trim().toLowerCase();
    if (s.includes("cache")) return "cache";
    if (s.includes("surviv")) return "survival";
    if (s.includes("rework") || s.includes("drag")) return "rework";
    return "speed";
  }

  function readScopeLabel() {
    const scope = V9.state?.bundle?.project_scope;
    if (!scope) return "";
    if (typeof scope === "string") {
      const s = scope.trim();
      return !s || s.toLowerCase() === "all" ? "" : s.slice(0, 48);
    }
    if (typeof scope === "object") {
      const mode = String(scope.mode || "").trim().toLowerCase();
      if (mode === "all" || mode === "global") return "";
      const raw = String(scope.project_name || scope.label || scope.name || scope.project_id || "").trim();
      return raw && raw.toLowerCase() !== "all" ? raw.slice(0, 48) : "";
    }
    return "";
  }

  function resolveWorkloadContent() {
    const wu = V9.WorkloadUnified;
    const scopeLabel = readScopeLabel();
    const rawTab = normWorkloadTab(typeof wu?.getTab === "function" ? wu.getTab() : "models");
    const tab = normWorkloadTab(rawTab === "projects" && scopeLabel ? "sessions" : rawTab);
    const diffRaw = String(typeof wu?.getDifficulty === "function" ? wu.getDifficulty() : "combined").trim().toLowerCase();
    const isSplit = diffRaw === "lmh" || diffRaw === "split" || diffRaw === "l-m-h" || diffRaw === "by_difficulty";
    const meta = WORKLOAD_TAB_MAP[tab] || WORKLOAD_TAB_MAP.models;
    const guides = isSplit
      ? "L-M-H complexity split separates low, medium, and high tiers (vs. Combined). Top-10 active projects get color slots while Other Projects stays grayscale; Deprecated Models toggles retired tiers."
      : "Combined mode totals all complexity tiers per bucket (vs. L-M-H split). Top-10 active projects get color slots while Other Projects stays grayscale; Deprecated Models toggles retired tiers.";
    return {
      title: "Workload Over Time",
      answers: scopeLabel ? `${meta.answers} Scoped to ${scopeLabel}.` : meta.answers,
      guides,
      tip: meta.tip,
    };
  }

  function formatDifficultyLabel(raw) {
    const s = String(raw || "").trim().toLowerCase();
    if (!s || s === "all" || s === "combined") return "";
    if (s === "l" || s === "low") return "low";
    if (s === "m" || s === "med" || s === "medium") return "medium";
    if (s === "h" || s === "high") return "high";
    return s.slice(0, 16);
  }

  function resolveSpeedContent() {
    const st = typeof V9.SpeedCard?.getState === "function" ? (V9.SpeedCard.getState() || {}) : {};
    const view = normSpeedView(st.preset || st.view);
    const base = SPEED_VIEW_MAP[view] || SPEED_VIEW_MAP.speed;
    const preset = String(st.preset || "").trim().toLowerCase();
    const diffRaw = String(st.difficulty || "").trim().toLowerCase();
    const diffLbl = formatDifficultyLabel(diffRaw);
    const overlay = String(st.overlay || "off").trim().toLowerCase();
    const extraParts = [];
    if (preset && preset !== "default" && preset !== "all" && preset !== view && !(view === "speed" && preset === "first_pass")) {
      extraParts.push(`Preset: ${preset.replace(/[_-]+/g, " ").slice(0, 24)}.`);
    }
    if (diffRaw === "split" || diffRaw === "lmh" || diffRaw === "l-m-h" || diffRaw === "by_difficulty") {
      extraParts.push("Split into L-M-H effort tiers.");
    } else if (diffLbl) {
      extraParts.push(`Filtered to ${diffLbl} difficulty.`);
    }
    const isCache = view === "cache";
    let guides = `${base.guides} Vertical axis stays locked at 0% to 100% to prevent misleading zoom distortion.`;
    let tip = isCache
      ? "Click any point for formatted Tokens per Run and Uncached Equivalent, or solo an entity for Span -> 7d -> 5h trend circles."
      : "Solo any entity (chip or dot) to draw linked Span -> 7d -> 5h trend circles, or switch between True Scatter: Age and Spread Bars.";
    if (overlay === "scatter" || overlay === "age") {
      guides = `${guides} True Scatter: Age fades older runs by opacity with L/M/H effort median rings; Spread Bars show interquartile whiskers.`;
      tip = isCache
        ? "Dot opacity reflects age in True Scatter: Age; click any point for Tokens per Run and Uncached Equivalent, or solo for Span -> 7d -> 5h trend circles."
        : "Dot opacity reflects age in True Scatter: Age; solo any entity to draw linked Span -> 7d -> 5h trend circles.";
    } else if (overlay === "spread") {
      const spreadNote = isCache ? "interquartile p25\u2013p75 whiskers (including horizontal token spread)" : "interquartile whiskers around medians";
      guides = `${guides} Spread Bars draw ${spreadNote}; True Scatter: Age shows age opacity and L/M/H effort median rings.`;
      tip = isCache
        ? "Horizontal token and vertical cache-rate Spread Bars show variance; solo any entity to draw linked Span -> 7d -> 5h trend circles."
        : "Interquartile whiskers in Spread Bars show variance; solo any entity to draw linked Span -> 7d -> 5h trend circles.";
    } else {
      guides = `${guides} Toggle True Scatter: Age (age opacity + L/M/H effort median rings) or Spread Bars (interquartile whiskers).`;
    }
    return { title: base.title, answers: extraParts.length ? `${base.answers} ${extraParts.join(" ")}` : base.answers, guides, tip };
  }

  function resolveBillingContent() {
    const scopeLabel = readScopeLabel();
    const rawTab = String(V9.BillingUnified?.getTab?.() || "models").trim().toLowerCase();
    const tab = !scopeLabel && rawTab.startsWith("project") ? "projects" : "models";
    const isProjects = tab === "projects";
    const baseAnswers = isProjects
      ? "Uses the Models | Projects switcher to compare daily spend across Top-10 active project colors, rolling older repos into the grayscale Other Projects group."
      : "Uses the Models | Projects switcher to track daily spend across model tiers, or switch to Projects for Top-10 colors vs. grayscale Other Projects.";
    return {
      title: "Daily Cost",
      answers: scopeLabel ? `${baseAnswers} Scoped to ${scopeLabel}.` : baseAnswers,
      guides: "Cost reflects Direct API spend only; Market Value adds IDE subscription usage to Direct API. Quota share carets mark filled 5h caret above vs. hollow 7d caret below.",
      tip: isProjects
        ? "Click any project row for client splits, expand Other Projects, or switch Models | Projects and Deprecated Models."
        : "Use the Deprecated Models toggle to show retired models, switch Models | Projects, or click any column header to sort.",
    };
  }

  const CONTENT_RESOLVERS = Object.freeze({
    heatmap: () => ({
      title: "Activity Heatmap",
      answers: "Maps daily intensity ramps across palettes, switching between a fixed Jan 1–Dec 31 calendar year and a trailing 52w rolling window.",
      guides: "Stepped daily intensity ramps scale across the active palette from light to peak saturation; blank cells reflect idle days or filtered scopes.",
      tip: "Switch Jan 1–Dec 31 vs. trailing 52w, or click any day cell to inspect exact steps, runs, and project activity.",
    }),
    quota: () => ({
      title: "Live Quota & Burndown",
      answers: "Tracks rolling 5-hour and 7-day quota per pool, comparing the solid Actual burn curve against the dotted Active Average and dashed Expected linear pace.",
      guides: "Staying below Expected linear pace preserves headroom; projected % remaining at reset turns red at < 20% as an early warning.",
      tip: "Hover or tap a pool row to compare Actual vs. Active Average burn, projected % remaining at reset, and reset countdown.",
    }),
    workload: resolveWorkloadContent,
    billing: resolveBillingContent,
    speed: resolveSpeedContent,
    wire: () => ({
      title: "MCP Wire Footprint",
      answers: "Quantifies payload bytes and tool call volume across MCP connections against the 20 KB wire ceiling (Handshakes excluded).",
      guides: "Keeping tool responses well below the 20 KB wire ceiling prevents context bloat; startup handshakes are separated (Handshakes excluded).",
      tip: "Select any server or tool bar to compare request counts against average wire bytes returned.",
    }),
    cadence: () => ({
      title: "Activity by Hour of Day",
      answers: "Aggregates workload across the 24-hour clock to reveal peak focus windows and overnight automation.",
      guides: "Predictable clusters show healthy rhythm; flat overnight bars usually represent scheduled jobs or background agents.",
      tip: "Hover or tap an hour column to read exact step totals and compare weekday versus weekend cadence.",
    }),
  });

  function getContent(cardKey) {
    const key = String(cardKey || "").trim().toLowerCase();
    if (Object.hasOwn(CONTENT_RESOLVERS, key)) return CONTENT_RESOLVERS[key]();
    return {
      title: "Chart Guide",
      answers: "Summarizes activity metrics for the active filter scope and selected timeframe.",
      guides: "Compare values against your recent baseline to spot unexpected spikes or regressions.",
      tip: "Tap any legend item or data point to inspect underlying details.",
    };
  }

  function createSvgEl(tag, attrs) {
    const el = document.createElementNS(SVG_NS, tag);
    Object.keys(attrs).forEach((k) => el.setAttribute(k, attrs[k]));
    return el;
  }

  function buildInfoIcon() {
    const svg = createSvgEl("svg", {
      class: "v9-info-btn-svg", width: "16", height: "16", viewBox: "0 0 16 16",
      fill: "none", stroke: "currentColor", "stroke-width": "1.35", "aria-hidden": "true",
    });
    svg.appendChild(createSvgEl("circle", { cx: "8", cy: "8", r: "6.4" }));
    svg.appendChild(createSvgEl("path", { d: "M8 7.2v4", "stroke-linecap": "round" }));
    svg.appendChild(createSvgEl("circle", { cx: "8", cy: "4.9", r: "0.85", fill: "currentColor", stroke: "none" }));
    return svg;
  }

  function buildCloseIcon() {
    const svg = createSvgEl("svg", {
      width: "12", height: "12", viewBox: "0 0 12 12", fill: "none",
      stroke: "currentColor", "stroke-width": "1.5", "stroke-linecap": "round", "aria-hidden": "true",
    });
    svg.appendChild(createSvgEl("path", { d: "M2.5 2.5l7 7M9.5 2.5l-7 7" }));
    return svg;
  }

  function ensurePopover() {
    if (popoverEl && popoverEl.isConnected) return popoverEl;
    if (typeof document === "undefined" || !document.body) return null;
    const stale = document.getElementById(POPOVER_ID);
    if (stale && stale.parentNode) stale.parentNode.removeChild(stale);

    const pop = document.createElement("div");
    pop.id = POPOVER_ID;
    pop.className = "v9-plot-help-pop";
    pop.setAttribute("role", "dialog");
    pop.setAttribute("aria-modal", "false");
    pop.setAttribute("aria-labelledby", TITLE_ID);
    pop.tabIndex = -1;
    if (supportsPopover()) {
      pop.setAttribute("popover", "manual");
    } else {
      pop.style.zIndex = "9999";
      pop.hidden = true;
      pop.style.display = "none";
    }
    // Override UA popover centering and clamp width to 320px (or viewport - 16px on phones).
    Object.assign(pop.style, { position: "fixed", margin: "0", right: "auto", bottom: "auto", maxWidth: "min(320px, calc(100vw - 16px))" });

    const head = document.createElement("div");
    head.className = "v9-plot-help-head";
    titleNode = document.createElement("h3");
    titleNode.id = TITLE_ID;
    titleNode.className = "v9-plot-help-title";
    const closeBtn = document.createElement("button");
    closeBtn.type = "button";
    closeBtn.className = "v9-plot-help-close";
    closeBtn.setAttribute("aria-label", "Close help");
    closeBtn.appendChild(buildCloseIcon());
    closeBtn.addEventListener("click", (ev) => { ev.stopPropagation(); close(true); });
    head.appendChild(titleNode);
    head.appendChild(closeBtn);
    pop.appendChild(head);

    const body = document.createElement("div");
    body.className = "v9-plot-help-list";
    const rows = [["answers", "What it answers"], ["guides", "Healthy zone & guides"], ["tip", "Quick tap tip"]];
    fieldNodes = {};
    for (let i = 0; i < rows.length; i += 1) {
      const [field, label] = rows[i];
      const row = document.createElement("div");
      row.className = "v9-plot-help-row";
      const k = document.createElement("span");
      k.className = "v9-plot-help-k";
      k.textContent = label;
      const v = document.createElement("p");
      v.className = "v9-plot-help-v";
      v.setAttribute("data-help-field", field);
      row.appendChild(k);
      row.appendChild(v);
      body.appendChild(row);
      fieldNodes[field] = v;
    }
    pop.appendChild(body);
    document.body.appendChild(pop);
    popoverEl = pop;
    return pop;
  }

  function isOpen() {
    if (!popoverEl || !activeKey) return false;
    if (supportsPopover()) {
      try {
        return popoverEl.matches(":popover-open") || (popoverEl.getAttribute("data-open") === "true" && popoverEl.style.display === "block");
      } catch (_err) {
        return popoverEl.getAttribute("data-open") === "true";
      }
    }
    return !popoverEl.hidden && popoverEl.style.display !== "none";
  }

  function positionPopover(pop, trigger) {
    if (!pop || !trigger || typeof trigger.getBoundingClientRect !== "function") return;
    const tr = trigger.getBoundingClientRect();
    const pr = pop.getBoundingClientRect();
    const popW = pr.width > 0 ? pr.width : 300;
    const popH = pr.height > 0 ? pr.height : 180;
    const vw = root.innerWidth || document.documentElement?.clientWidth || 1024;
    const vh = root.innerHeight || document.documentElement?.clientHeight || 768;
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

  function hideFallback(pop) {
    pop.hidden = true;
    pop.style.display = "none";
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
        try {
          if (popoverEl.matches(":popover-open")) popoverEl.hidePopover();
          else hideFallback(popoverEl);
        } catch (_err) {
          hideFallback(popoverEl);
        }
      } else {
        hideFallback(popoverEl);
      }
      if (titleNode) titleNode.textContent = "";
      if (fieldNodes) Object.keys(fieldNodes).forEach((k) => { if (fieldNodes[k]) fieldNodes[k].textContent = ""; });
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
    if (!pop || !titleNode || !fieldNodes) return false;
    const trigger = triggerEl || findTriggerForCard(key);
    if (activeTrigger && activeTrigger !== trigger) activeTrigger.setAttribute("aria-expanded", "false");
    const content = getContent(key);
    titleNode.textContent = content.title;
    fieldNodes.answers.textContent = content.answers;
    fieldNodes.guides.textContent = content.guides;
    fieldNodes.tip.textContent = content.tip;
    activeKey = key;
    activeTrigger = trigger || null;
    pop.setAttribute("data-help-card", key);
    pop.setAttribute("data-open", "true");
    if (activeTrigger) activeTrigger.setAttribute("aria-expanded", "true");
    pop.hidden = false;
    if (supportsPopover()) {
      pop.style.display = "";
      try {
        if (!pop.matches(":popover-open")) pop.showPopover();
      } catch (_err) {
        pop.setAttribute("data-open", "true");
        pop.style.zIndex = "9999";
        pop.style.display = "block";
      }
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
