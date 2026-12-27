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
      tip: "Toggle L-M-H split to check whether routine low-difficulty steps are landing on heavyweight models.",
    },
    subagents: {
      answers: "Tracks workload delegated across orchestrator and subagent roles over time to reveal handoff balance.",
      tip: "Switch between Combined and L-M-H to see which subagent roles absorb high-difficulty steps.",
    },
    projects: {
      answers: "Compares workload share across your 10 most recent projects over time, with older projects muted in neutral gray.",
      tip: "Tap any project legend chip or bar segment to isolate that project across the timeline.",
    },
    sessions: {
      answers: "Plots workload by individual session over time so heavy marathons and burst runs stand out immediately.",
      tip: "Tap a session segment to focus its burst window and compare against adjacent days.",
    },
  });

  const SPEED_VIEW_MAP = Object.freeze({
    speed: {
      title: "Efficiency Map — First-Pass Speed",
      answers: "Compares how quickly runs complete against how often they succeed without corrective follow-up turns.",
      guides: "Upper-left is the healthy zone (fast completion with high first-pass rate); lower-right flags slow runs needing retries.",
    },
    cache: {
      title: "Efficiency Map — Cache Efficiency",
      answers: "Shows how effectively runs reuse cached prompt context relative to average steps per run.",
      guides: "Higher cache hit ratios lower cost and wait time; repeated cold misses suggest volatile prompt prefixes.",
    },
    survival: {
      title: "Efficiency Map — 7d Code Survival",
      answers: "Measures what share of written changes remain intact after seven days versus getting rewritten or reverted.",
      guides: "High survival near the top reflects durable edits; steep drops highlight rushed patches or shifting requirements.",
    },
    rework: {
      title: "Efficiency Map — Rework Drag",
      answers: "Highlights time and turns spent fixing prior outputs rather than advancing new work.",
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
      ? "L-M-H split separates low, medium, and high difficulty work; persistent high-tier spikes signal tasks worth decomposing."
      : "Combined mode totals all difficulty tiers per bucket; watch for sudden step surges relative to your recent baseline.";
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
    let guides = `${base.guides} Vertical axis is locked at 0% to 100% for consistent comparison.`;
    let tip = "Tap a project chip or dot to isolate matching runs, and toggle Age or Spread overlays to spot drift over time.";
    if (overlay === "scatter" || overlay === "age") {
      guides = `${guides} Age overlay shades points from recent runs to older history.`;
      tip = "Dot shade reflects run age; tap any cluster to compare recent runs against older history.";
    } else if (overlay === "spread") {
      guides = `${guides} Spread overlay draws percentile bands showing run-to-run variance.`;
      tip = "Band width reflects run variance; tap any series to isolate outliers widening the spread.";
    }
    return { title: base.title, answers: extraParts.length ? `${base.answers} ${extraParts.join(" ")}` : base.answers, guides, tip };
  }

  function resolveBillingContent() {
    const scopeLabel = readScopeLabel();
    const rawTab = String(V9.BillingUnified?.getTab?.() || "models").trim().toLowerCase();
    const tab = !scopeLabel && rawTab.startsWith("project") ? "projects" : "models";
    const isProjects = tab === "projects";
    const baseAnswers = isProjects
      ? "Compares daily cost share across your 10 most recent projects over the selected window, grouping older projects in neutral gray behind Other Projects."
      : "Tracks daily API-equivalent spend across model tiers over the selected window to show where budget concentrates.";
    return {
      title: "Daily Cost",
      answers: scopeLabel ? `${baseAnswers} Scoped to ${scopeLabel}.` : baseAnswers,
      guides: "Cost reflects Direct API spend only; Market Value combines IDE subscription usage plus Direct API. Filled down-carets show 5-hour share and hollow up-carets show 7-day share.",
      tip: isProjects
        ? "Click any project row to inspect its client billing breakdown, or expand Other Projects for older repos."
        : "Click Deprecated Models to expand retired models or click any column header to sort.",
    };
  }

  const CONTENT_RESOLVERS = Object.freeze({
    heatmap: () => ({
      title: "Activity Heatmap",
      answers: "Shows how daily step volume and session intensity are distributed across the active calendar window.",
      guides: "Steady shaded streaks indicate balanced daily cadence; blank stretches reflect idle days or filtered-out scopes.",
      tip: "Click or focus any day cell to inspect exact steps, runs, and project activity for that date.",
    }),
    quota: () => ({
      title: "Live Quota & Burndown",
      answers: "Tracks rolling 5-hour and 7-day quota consumption against each pool's reset window and safe burn pace.",
      guides: "Staying below the pace marker leaves headroom before reset; bars crossing the line risk early throttling.",
      tip: "Hover or tap a pool row to compare exact remaining budget, reset countdown, and peak burn window.",
    }),
    workload: resolveWorkloadContent,
    billing: resolveBillingContent,
    speed: resolveSpeedContent,
    wire: () => ({
      title: "MCP Wire Footprint",
      answers: "Quantifies payload bytes, tool call volume, and serialization overhead sent across MCP connections.",
      guides: "Compact responses per call keep context lean; oversized payload spikes pinpoint tools needing pagination or trimming.",
      tip: "Select any server or tool bar to compare request counts against average bytes returned.",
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
