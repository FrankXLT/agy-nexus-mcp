/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 -- Billing Scatter Plot & Lazy Safe-DOM Popover */
((global) => {
  "use strict";
  const root = global && global.window ? global.window : global;
  const V9 = (root.AgyV9 = root.AgyV9 || root.V9 || {});
  if (!root.V9) root.V9 = V9;

  const SVG_NS = "http://www.w3.org/2000/svg";
  const PAD = Object.freeze({ top: 30, right: 20, bottom: 42, left: 48 });
  const COST_LEFT_PAD = 64, CACHE_TICKS = Object.freeze([0, 25, 50, 75, 100]);
  const PRESET_DEFS = Object.freeze({
    cost_tokens: Object.freeze({ id: "cost_tokens", xKey: "tokens", yKey: "cu", xCap: "Tokens per Run (log scale)", yCap: "Market Cost per Run (log scale)", aria: "Billing Scatter: Market Cost per Run versus Tokens per Run" }),
    cache_cost: Object.freeze({ id: "cache_cost", xKey: "cu", yKey: "cache", xCap: "Market Cost per Run (log scale)", yCap: "Cache Hit Rate %", aria: "Billing Scatter: Cache Hit Rate versus Market Cost per Run" }),
  });
  const EFFORT_LABELS = Object.freeze({ L: "Low", M: "Medium", H: "High" });
  const RUN_ALIASES = Object.freeze({
    tokens: ["tk", "tokens", "median_tokens", "tokens_per_run", "tok"],
    cu: ["cu", "costUsd", "cost_usd", "median_cost_usd", "avg_cost_usd", "cost_per_run", "cost"],
    cs: ["cs", "cacheSavedUsd", "cache_saved_usd"],
    cache: ["ch", "cache", "cache_pct", "cache_hit_pct", "cache_hit_rate_pct"],
    steps: ["st", "steps", "avg_steps", "steps_per_run"],
  });
  const COHORT_ALIASES = Object.freeze({
    tokens: ["median_tokens", "tokens_per_run", "tokens", "tk", "tok"],
    cu: ["median_cost_usd", "avg_cost_usd", "cost_usd", "cost_per_run", "cu", "cost"],
    cs: ["cache_saved_usd", "cs", "cacheSavedUsd"],
    cache: ["cache_pct", "cache", "ch", "cache_hit_pct", "cache_hit_rate_pct"],
    steps: ["avg_steps", "steps", "st", "steps_per_run"],
  });
  const VALID_VIEWS = new Set(["subagents", "models", "projects", "sessions"]), SLATE_HEX = new Set(["#64748b", "#94a3b8"]);
  const VALID_COL_RE = /^(#[0-9a-fA-F]{3,8}|var\(--[a-zA-Z0-9_-]+(?:\s*,\s*(?:#[0-9a-fA-F]{3,8}|var\(--[a-zA-Z0-9_-]+\)|rgba?\([0-9.,\s%]+\)|hsla?\([0-9.,\s%]+\)))?\)|rgba?\([0-9.,\s%]+\)|hsla?\([0-9.,\s%]+\)|(?:Canvas|CanvasText|GrayText|Highlight|HighlightText|LinkText|ButtonText))$/;

  const fin = (v) => (v != null && v !== "" && typeof v !== "boolean" && Number.isFinite(Number(v)) ? Number(v) : null);
  const safeCol = (c) => (typeof c === "string" && VALID_COL_RE.test(c.trim()) ? c.trim() : "var(--accent-primary)");
  const clearEl = (n) => { while (n && n.firstChild) n.removeChild(n.firstChild); };
  const el = (tag, cls, text) => { const n = document.createElement(tag); if (cls) n.className = cls; if (text != null) n.textContent = String(text); return n; };
  const svgEl = (tag, attrs) => { const n = document.createElementNS(SVG_NS, tag); if (attrs) Object.keys(attrs).forEach((k) => { if (attrs[k] != null) n.setAttribute(k, String(attrs[k])); }); return n; };
  const normRole = (v) => String(v == null ? "" : v).trim().toLowerCase().replace(/[\s.-]+/g, "_");
  const normTier = (raw) => { const s = String(raw ?? "").trim().toUpperCase(); return s.startsWith("H") ? "H" : (s.startsWith("M") ? "M" : (s.startsWith("L") ? "L" : "")); };
  const isDepFlag = (o) => Boolean(o && (o.deprecated === true || o.dep === true || o.is_deprecated === true || o.is_sunset === true || o.is_retired === true));
  const isDepObj = (o, c) => isDepFlag(o) || isDepFlag(c);
  const runsOf = (o, c) => fin(c?.runs ?? c?.window_runs ?? o?.runs ?? o?.window_runs ?? o?.count ?? o?.n);
  const getST = () => V9.SpeedTrends || null, getSL = () => root.V9SpeedLog || V9.SpeedLog || null, getSR = () => root.V9SpeedRuns || V9.SpeedRuns || null;
  const resolvePreset = (raw) => (raw === "cache_cost" ? PRESET_DEFS.cache_cost : PRESET_DEFS.cost_tokens);
  const isLogTok = (k) => (getSL()?.isLogTokKey ? Boolean(getSL().isLogTokKey(k)) : (k === "tokens" || k === "tok" || k === "tk" || k === "tokens_per_run"));
  const isLogUsd = (k) => (getSL()?.isLogUsdKey ? Boolean(getSL().isLogUsdKey(k)) : (k === "cu" || k === "cost" || k === "cost_usd" || k === "avg_cost_usd" || k === "median_cost_usd" || k === "cost_per_run"));
  const recencyOpOf = (b) => (b === "5h" ? "0.95" : (b === "7d" ? "0.45" : "0.16"));

  const readFrom = (obj, key, aliases) => { if (!obj || typeof obj !== "object") return null; const keys = aliases[key] || [key]; for (let i = 0; i < keys.length; i += 1) { const v = fin(obj[keys[i]]); if (v != null) return v; } return null; };
  const readRunMetric = (obj, key) => readFrom(obj, key, RUN_ALIASES), readCohortMetric = (obj, key) => readFrom(obj, key, COHORT_ALIASES);
  const pickNum = (p, fb, keys, allowFb) => { for (let i = 0; i < keys.length; i += 1) { const v = fin(p?.[keys[i]]); if (v != null) return v; } if (allowFb) for (let i = 0; i < keys.length; i += 1) { const v = fin(fb?.[keys[i]]); if (v != null) return v; } return null; };
  const fmtPct = (v) => { const n = fin(v); return n == null ? "--" : (Math.abs(n % 1) < 0.05 ? Math.round(n) : n.toFixed(1)) + "%"; };
  const fmtTok = (v) => { const n = fin(v); return n == null ? "--" : (getSL()?.fmtTokCompact ? getSL().fmtTokCompact(n) : (n >= 1e6 ? (n / 1e6).toFixed(1) + "M" : (n >= 1e3 ? Math.round(n / 1e3) + "k" : String(Math.round(n))))); };
  const fmtUsdTick = (v) => {
    const SL = getSL(); if (SL?.fmtUsdTick) return SL.fmtUsdTick(v);
    const n = fin(v); if (n == null) return "--"; if (n === 0) return "$0";
    const s = n < 0 ? "-" : "", a = Math.abs(n);
    return a >= 1 ? s + "$" + (Math.abs(a - Math.round(a)) < 1e-6 ? Math.round(a) : a.toFixed(2).replace(/\.00$/, "")) : (a >= 0.01 ? s + "$" + a.toFixed(2) : (a >= 0.001 ? s + "$" + a.toFixed(3) : (a >= 0.0001 ? s + "$" + a.toFixed(4) : (n < 0 ? "-<" : "<") + "$0.0001")));
  };
  const fmtUsdCompact = (v) => {
    const SL = getSL(); if (SL?.fmtUsdCompact) return SL.fmtUsdCompact(v);
    const n = fin(v); if (n == null) return "--"; if (n === 0) return "$0";
    const s = n < 0 ? "-" : "", a = Math.abs(n);
    return a < 0.0001 ? (n < 0 ? "-<" : "<") + "$0.0001" : s + "$" + (a < 0.01 ? a.toFixed(4) : (a < 1 ? a.toFixed(3) : (a < 100 ? a.toFixed(2) : (a >= 1000 ? Math.round(a).toLocaleString("en-US") : a.toFixed(1).replace(/\.0$/, "")))));
  };
  const fmtRate = (v) => { const n = fin(v); if (n == null || n < 0) return "--"; const SL = getSL(); return SL?.fmtRatePer1m ? SL.fmtRatePer1m(n) : (n >= 1 ? "$" + (Math.abs(n - Math.round(n)) < 1e-6 ? Math.round(n) : n.toFixed(2).replace(/\.?0+$/, "")) + "/1M" : "$" + n.toFixed(2) + "/1M"); };
  const fmtTick = (v, key) => (isLogTok(key) ? fmtTok(v) : (isLogUsd(key) ? fmtUsdTick(v) : fmtPct(v)));
  const parseSolo = (raw) => { if (getST()?.parseSoloKey) return getST().parseSoloKey(raw); const s = String(raw == null ? "" : raw).trim(), sep = s.lastIndexOf("::"), t = sep > 0 ? s.slice(sep + 2).trim().toUpperCase() : ""; return t === "H" || t === "M" || t === "L" ? { entityKey: s.slice(0, sep), tier: t } : { entityKey: s, tier: "" }; };
  const entityKeyOf = (o, view, isRun) => (!o ? "" : (view === "models" ? String(isRun ? (o.m ?? o.model_key ?? o.model ?? "") : (o.key ?? o.model_key ?? o.model ?? o.m ?? "")) : (view === "projects" ? String(isRun ? (o.p ?? o.project_id ?? o.key ?? "") : (o.key ?? o.project_id ?? o.p ?? "")) : (view === "sessions" ? String(isRun ? (o.cid ?? o.conversation_id ?? o.session_id ?? o.key ?? "") : (o.key ?? o.conversation_id ?? o.session_id ?? o.cid ?? "")) : String(isRun ? (o.r ?? o.role ?? "") : (o.key ?? o.role ?? o.r ?? ""))))));
  const isSlate = (c) => { const lo = String(c || "").trim().toLowerCase(); return !lo || SLATE_HEX.has(lo) || (V9.UiShared?.slateColor ? lo === String(V9.UiShared.slateColor()).toLowerCase() : false); };

  function resolveColor(opts, entityKey, view, item, cohort) {
    const dep = isDepObj(item, cohort), ST = getST();
    const colItem = !dep ? item : (item && item.deprecated === true && item.dep === true ? item : Object.assign({}, cohort, item, { deprecated: true, dep: true }));
    if (view === "projects" && !dep && V9.ProjectPalette?.resolveProjectColor) {
      const pc = V9.ProjectPalette.resolveProjectColor(opts.bundle || opts.data, entityKey, cohort || item, opts._cohorts);
      if (pc) return safeCol(pc);
    }
    if (typeof opts.getColor === "function") {
      const got = opts.getColor(entityKey, view, colItem);
      if (got && !(view === "projects" && !dep && ST?.resolveProjectSwatch && isSlate(got))) return safeCol(got);
    }
    if (dep) return safeCol((typeof V9.getDeprecatedModelColor === "function" ? V9.getDeprecatedModelColor(entityKey) : "") || (typeof V9.cssVar === "function" ? V9.cssVar("--v9-dep-0", "") : "") || "var(--v9-dep-0, var(--text-muted))");
    if ((view === "projects" || view === "sessions") && ST?.resolveProjectSwatch) return safeCol(ST.resolveProjectSwatch(opts, entityKey, view, item, cohort));
    const slug = String(entityKey || "").toLowerCase().replace(/[^a-z0-9-]/g, "");
    return safeCol((typeof V9.cssVar === "function" && slug ? V9.cssVar("--v9-role-" + slug, "") : "") || "var(--accent-primary)");
  }
  function getMemoColor(ctx, ek, item, cohort, isDep) {
    const cKey = ek + "|" + (isDep ? "1" : "0");
    let col = ctx.colorCache.get(cKey);
    if (col === undefined) { col = ek ? resolveColor(ctx.colorOpts, ek, ctx.view, item, cohort) : "var(--text-primary)"; ctx.colorCache.set(cKey, col); }
    return col;
  }

  function normalizeEfforts(data, view) {
    const src = data && data.effort_medians && data.effort_medians[view]; if (!src) return [];
    const list = Array.isArray(src) ? src : Object.keys(src).map((k) => Object.assign({ effort: k }, src[k]));
    return list.map((it) => { if (!it || typeof it !== "object") return null; const tier = normTier(it.effort ?? it.tier ?? ""); return tier ? Object.assign({}, it, { _tier: tier }) : null; }).filter(Boolean);
  }
  function setRingRadius(hostEl, popId, grow) {
    const nodes = hostEl && popId && hostEl.querySelectorAll ? hostEl.querySelectorAll(".v9-speed-ring[data-speed-pop-id]") : [];
    for (let i = 0; i < nodes.length; i += 1) if (nodes[i].getAttribute("data-speed-pop-id") === popId) {
      const c = nodes[i].querySelector("circle"), isSpan = nodes[i].hasAttribute("data-span-badge");
      if (c) c.setAttribute("r", isSpan ? (grow ? "9" : "8") : (grow || nodes[i].getAttribute("data-solo") === "1" ? "8" : "7")); break;
    }
  }
  const abortGlobalListeners = (hostEl) => { if (hostEl && hostEl._billScatterAc) { try { hostEl._billScatterAc.abort(); } catch (_err) {} hostEl._billScatterAc = null; } };
  function closePopover(hostEl, notify) {
    if (!hostEl) return;
    if (hostEl._billActivePopId) setRingRadius(hostEl, hostEl._billActivePopId, false);
    abortGlobalListeners(hostEl); hostEl._billActivePopId = null;
    if (hostEl._billScatterOpts) hostEl._billScatterOpts.activePopoverId = "";
    const prev = hostEl.querySelector && hostEl.querySelector(".v9-speed-popover"); if (prev && prev.parentNode) prev.parentNode.removeChild(prev);
    if (notify && typeof hostEl._billScatterOpts?.onClosePopover === "function") hostEl._billScatterOpts.onClosePopover();
  }
  function buildMetaLine(item, cohort, view, kind, data) {
    if (kind === "horizon") { const m = Array.isArray(item?._mergedKeys) && item._mergedKeys.length > 1 ? " (" + item._mergedKeys.join(" + ") + ")" : ""; return "Horizon trend \u00b7 " + (item?._horizonLabel || item?._horizon || "") + m; }
    if (kind === "effort") { const ek = entityKeyOf(item, view, false), unit = view === "models" ? "model" : (view === "projects" ? "project" : (view === "sessions" ? "session" : "subagent")); return ek ? "Cohort median (" + (EFFORT_LABELS[item._tier] || item._tier) + " effort)" : "Median across " + unit + " runs"; }
    const nRuns = fin(item && item.n), bl = typeof data?.bucket_label === "string" ? data.bucket_label.trim() : "", sliceTxt = kind === "run" && nRuns != null && nRuns > 1 ? Math.round(nRuns) + " runs \u00b7 " + (bl ? bl + " slice" : "slice") : "", src = Object.assign({}, cohort, item);
    let base = "";
    if (view === "models") { const fmtList = (a) => a.map((r) => (typeof r === "string" ? r : (r && (r.label || r.role || r.name)) || "")).filter(Boolean).join(", "); const roles = src.active_roles_summary || (Array.isArray(src.active_roles) ? fmtList(src.active_roles) : "") || (Array.isArray(src.roles) ? fmtList(src.roles) : "") || (typeof src.active_roles === "string" ? src.active_roles : "") || src.roles_summary || ""; base = roles ? "Roles: " + roles : ""; }
    else if (view === "projects") { const sc = fin(src.session_count); base = [sc != null ? Math.round(sc) + " sessions" : "", src.active_models_summary ? "Models: " + src.active_models_summary : "", src.top_roles_summary ? "Roles: " + src.top_roles_summary : ""].filter(Boolean).join(" \u00b7 "); }
    else if (view === "sessions") { const proj = src.project_name || src.pl || "", model = src.model_label || src.model || src.model_key || src.m || ""; base = [proj ? "Project: " + proj : "", model ? "Model: " + model : ""].filter(Boolean).join(" \u00b7 "); }
    else { const model = src.model_label || src.model || src.model_key || src.m || ""; base = model ? "Model: " + model : ""; }
    return [sliceTxt, base].filter(Boolean).join(" \u00b7 ");
  }

  function buildPopoverCells(entry) {
    const src = entry.item || {}, cohort = entry.cohort || {};
    if (entry.kind === "run") {
      const runCost = readRunMetric(src, "cu"), runSaved = readRunMetric(src, "cs");
      const runTok = readRunMetric(src, "tokens") ?? readCohortMetric(cohort, "tokens");
      const runCache = readRunMetric(src, "cache") ?? readCohortMetric(cohort, "cache");
      const runSteps = readRunMetric(src, "steps");
      const effRate = runCost != null && runTok != null && runTok > 0 ? (runCost * 1e6) / runTok : fin(src.eff_usd_per_1m);
      const cells = [["Market Cost", fmtUsdCompact(runCost)], ["Cache Saved", fmtUsdCompact(runSaved)], ["Eff. $/1M", fmtRate(effRate)], ["Tokens per Run", fmtTok(runTok)], ["Cache Hit Rate", fmtPct(runCache)], ["Steps", runSteps != null ? String(Math.round(runSteps)) : "--"]];
      const tsFmt = getSR()?.formatRunTimestamp ? getSR().formatRunTimestamp(src.ts) : "";
      if (tsFmt) cells.push(["Timestamp", tsFmt]);
      return cells;
    }
    const allowFb = entry.kind !== "horizon", hSrc = entry.kind === "horizon" && src._horizonRaw ? src._horizonRaw : src;
    const totCost = pickNum(hSrc, cohort, ["cost_usd", "total_cost_usd"], allowFb), winRuns = pickNum(hSrc, cohort, ["runs", "window_runs"], allowFb);
    const avgCost = pickNum(hSrc, cohort, ["avg_cost_usd"], allowFb) ?? (totCost != null && winRuns != null && winRuns > 0 ? totCost / winRuns : null);
    const totTok = pickNum(hSrc, cohort, ["total_tokens", "tokens"], allowFb);
    const effRate = pickNum(hSrc, cohort, ["eff_usd_per_1m"], allowFb) ?? (totCost != null && totTok != null && totTok > 0 ? (totCost * 1e6) / totTok : null);
    const savedUsd = pickNum(hSrc, cohort, ["cache_saved_usd", "cs", "cacheSavedUsd"], allowFb);
    const cacheVal = pickNum(hSrc, cohort, ["cache_pct", "cache", "ch", "cache_hit_pct", "cache_hit_rate_pct"], allowFb);
    return [["Total Market Cost", fmtUsdCompact(totCost)], ["Avg / Run", fmtUsdCompact(avgCost)], ["Eff. $/1M", fmtRate(effRate)], ["Cache Saved", fmtUsdCompact(savedUsd)], ["Cache Hit Rate", fmtPct(cacheVal)], ["Runs", winRuns != null ? String(Math.round(winRuns)) : "--"], ["Tokens", fmtTok(totTok)]];
  }

  function buildPopoverBody(entry, opts, hostEl) {
    const data = opts.data || {}, src = entry.item || {}, pop = el("div", "v9-speed-popover");
    pop.setAttribute("role", "dialog"); pop.setAttribute("aria-label", entry.title + " details");
    const head = el("div", "v9-speed-pop-head"), titleWrap = el("div", "v9-speed-pop-title");
    if (entry.color) { const sw = el("span", "v9-speed-swatch"); sw.style.background = entry.color; titleWrap.appendChild(sw); }
    titleWrap.appendChild(el("span", "", entry.title)); head.appendChild(titleWrap);
    const actions = el("div", "v9-speed-pop-actions");
    if (entry.entityKey && typeof opts.onSolo === "function") {
      const { entityKey: soloEk, tier: soloTier } = parseSolo(opts.soloKey);
      const entParsed = parseSolo(entry.entityKey), entTier = entParsed.tier || normTier(src.e ?? src.effort ?? src._tier);
      const isSolo = opts.soloKey === entry.entityKey || (entry.kind === "horizon" && Boolean(opts.soloKey)) || Boolean(soloEk && entParsed.entityKey === soloEk && (!soloTier || entTier === soloTier));
      const soloBtn = el("button", "v9-speed-pop-solo", isSolo ? "Show All" : "Solo");
      soloBtn.type = "button"; soloBtn.setAttribute("aria-pressed", String(isSolo));
      soloBtn.addEventListener("click", (ev) => { ev.stopPropagation(); opts.onSolo(isSolo ? opts.soloKey : entry.entityKey); }); actions.appendChild(soloBtn);
    }
    const closeBtn = el("button", "v9-speed-pop-close", "\u00d7"); closeBtn.type = "button"; closeBtn.setAttribute("aria-label", "Close details");
    closeBtn.addEventListener("click", (ev) => { ev.stopPropagation(); closePopover(hostEl, true); });
    actions.appendChild(closeBtn); head.appendChild(actions); pop.appendChild(head);
    if (entry.subline) pop.appendChild(el("div", "v9-speed-pop-sub", entry.subline));
    const grid = el("div", "v9-speed-pop-grid");
    buildPopoverCells(entry).forEach(([k, v]) => {
      const c = el("div", "v9-speed-pop-cell"), valEl = el("span", "v9-speed-pop-v", v);
      if (k === "Timestamp") valEl.style.whiteSpace = "nowrap";
      c.appendChild(el("span", "v9-speed-pop-k", k)); c.appendChild(valEl); grid.appendChild(c);
    });
    pop.appendChild(grid);
    const notes = []; if (entry.deprecated) notes.push("Deprecated");
    if (entry.kind === "run") {
      const sliceN = fin(src.n), ageLbl = src.b === "5h" ? "0\u20135h" : (src.b === "7d" ? "5h\u20137d" : "older");
      const bl = typeof data.bucket_label === "string" ? data.bucket_label.trim() : "";
      const runLbl = sliceN != null && sliceN > 1 ? Math.round(sliceN) + " runs, " + (bl ? bl + " slice" : "slice") : "Single run";
      notes.push(runLbl + " (" + ageLbl + ") \u00b7 cohort totals above");
    }
    if (notes.length) pop.appendChild(el("div", "v9-speed-pop-note", notes.join(" \u00b7 ")));
    return pop;
  }

  function mountPopover(hostEl, entry, opts) {
    closePopover(hostEl, false); if (!entry) return;
    hostEl._billActivePopId = entry.id; if (hostEl._billScatterOpts) hostEl._billScatterOpts.activePopoverId = entry.id;
    setRingRadius(hostEl, entry.id, true);
    const pop = buildPopoverBody(entry, opts, hostEl);
    pop.style.visibility = "hidden"; pop.style.left = "0px"; pop.style.top = "0px"; hostEl.appendChild(pop);
    const hostW = Math.max(200, hostEl.clientWidth || entry.plotW || 740), hostH = Math.max(160, hostEl.clientHeight || entry.plotH || 280);
    const popW = pop.offsetWidth || Math.min(264, hostW - 16), popH = pop.offsetHeight || 168;
    const rawL = entry.x + 12 + popW <= hostW - 8 ? entry.x + 12 : entry.x - popW - 12;
    pop.style.left = Math.round(Math.max(8, Math.min(Math.max(8, hostW - popW - 8), rawL))) + "px";
    pop.style.top = Math.round(Math.max(8, Math.min(Math.max(8, hostH - popH - 8), entry.y - popH / 2))) + "px";
    pop.style.visibility = "visible";
    if (typeof AbortController === "function") {
      const ac = new AbortController(); hostEl._billScatterAc = ac;
      document.addEventListener("pointerdown", (ev) => {
        if (!pop.isConnected) { abortGlobalListeners(hostEl); return; }
        const t = ev.target; if (pop.contains(t) || (t && typeof t.closest === "function" && t.closest("[data-speed-pop-id], [data-speed-idx]"))) return;
        closePopover(hostEl, true);
      }, { signal: ac.signal });
      document.addEventListener("keydown", (ev) => { if (!pop.isConnected) { abortGlobalListeners(hostEl); return; } if (ev.key === "Escape") closePopover(hostEl, true); }, { signal: ac.signal });
    }
  }
  function bindMark(node, entry, hostEl, opts, token) {
    node.setAttribute("data-speed-pop-id", entry.id);
    const open = (ev) => {
      if (ev) ev.stopPropagation();
      const isRing = entry.kind === "effort" || entry.kind === "cohort";
      if (isRing && typeof opts.onRingSolo === "function" && entry.soloTarget && entry.soloTarget !== opts.soloKey && !(ev && (ev.altKey || ev.shiftKey))) { opts.onRingSolo(entry.soloTarget); return; }
      if (typeof opts.onOpenPopover === "function") opts.onOpenPopover(entry.id, entry);
      if (hostEl._billScatterToken === token) mountPopover(hostEl, entry, opts);
    };
    node.addEventListener("click", open);
    node.addEventListener("keydown", (ev) => { if (ev.key === "Enter" || ev.key === " ") { ev.preventDefault(); open(ev); } });
  }

  function drawAxesAndGrid(svg, xTicks, yTicks, sx, sy, ctx) {
    const { w, h, x0, x1, y0, y1, preset } = ctx;
    const gridG = svgEl("g", { class: "v9-speed-grid-layer", "aria-hidden": "true" }), tickG = svgEl("g", { class: "v9-speed-tick-layer", "aria-hidden": "true" });
    yTicks.forEach((tv) => {
      const py = sy(tv); if (py == null || !Number.isFinite(py)) return;
      gridG.appendChild(svgEl("line", { x1: x0, y1: py, x2: x1, y2: py, class: "v9-speed-grid-line" }));
      const lbl = svgEl("text", { x: x0 - 6, y: py, "text-anchor": "end", "dominant-baseline": "central", class: "v9-speed-tick-lbl" }); lbl.textContent = fmtTick(tv, preset.yKey); tickG.appendChild(lbl);
    });
    xTicks.forEach((tv) => {
      const px = sx(tv); if (px == null || !Number.isFinite(px)) return;
      gridG.appendChild(svgEl("line", { x1: px, y1: y0, x2: px, y2: y1, class: "v9-speed-grid-line" }));
      const lbl = svgEl("text", { x: px, y: y1 + 14, "text-anchor": px > w - 26 ? "end" : (px < x0 + 12 ? "start" : "middle"), class: "v9-speed-tick-lbl" }); lbl.textContent = fmtTick(tv, preset.xKey); tickG.appendChild(lbl);
    });
    gridG.appendChild(svgEl("line", { x1: x0, y1: y0, x2: x0, y2: y1, class: "v9-speed-axis-line" }));
    gridG.appendChild(svgEl("line", { x1: x0, y1: y1, x2: x1, y2: y1, class: "v9-speed-axis-line" }));
    const yCap = svgEl("text", { x: x0, y: 12, "text-anchor": "start", class: "v9-speed-axis-cap" }); yCap.textContent = preset.yCap; tickG.appendChild(yCap);
    const xCap = svgEl("text", { x: (x0 + x1) / 2, y: h - 8, "text-anchor": "middle", class: "v9-speed-axis-cap" }); xCap.textContent = preset.xCap; tickG.appendChild(xCap);
    svg.appendChild(gridG); svg.appendChild(tickG);
  }
  function drawCacheGuide94(svg, sy, x0, x1, y0, y1) {
    const gy = sy(94); if (gy == null || !Number.isFinite(gy) || gy < y0 || gy > y1) return;
    const g = svgEl("g", { class: "v9-bill-guide-layer", "aria-hidden": "true" });
    g.appendChild(svgEl("line", { x1: x0, y1: gy, x2: x1, y2: gy, class: "v9-bill-guide-line" }));
    const lbl = svgEl("text", { x: x1 - 3, y: gy - 3, "text-anchor": "end", class: "v9-bill-guide-lbl" }); lbl.textContent = "94% target"; g.appendChild(lbl); svg.appendChild(g);
  }

  const clampYPos = (sy, yv, y0, y1) => { const raw = sy(yv); return raw == null || !Number.isFinite(raw) ? null : (raw > y1 ? { y: y1, clamped: "low" } : (raw < y0 ? { y: y0, clamped: "high" } : { y: raw, clamped: "" })); };
  const matchesSolo = (ek, tier, ctx) => Boolean(ctx.soloEk && ek === ctx.soloEk && (!ctx.isSplit || !ctx.soloTier || tier === ctx.soloTier));
  const findSoloItem = (cMap, effs, view, isSplit, soloEk, soloTier) => (!soloEk ? null : ((isSplit && soloTier ? effs.find((e) => entityKeyOf(e, view, false) === soloEk && e._tier === soloTier) : null) || cMap.get(soloEk) || effs.find((e) => entityKeyOf(e, view, false) === soloEk) || null));
  function projectPt(obj, reader, ctx) {
    const xv = reader(obj, ctx.xKey), yv = reader(obj, ctx.yKey);
    if (xv == null || yv == null || xv <= 0 || (ctx.logY && yv <= 0)) return null;
    const rawX = ctx.sx(xv); if (rawX == null || !Number.isFinite(rawX)) return null;
    const xMin = Math.min(ctx.x0, ctx.x1), xMax = Math.max(ctx.x0, ctx.x1);
    const cx = rawX < xMin ? xMin : (rawX > xMax ? xMax : rawX);
    const xClamp = rawX < xMin ? "low" : (rawX > xMax ? "high" : "");
    const cyInfo = clampYPos(ctx.sy, yv, ctx.y0, ctx.y1);
    return cyInfo ? { cx, cy: cyInfo.y, clamped: cyInfo.clamped || xClamp } : null;
  }

  function drawEffortRing(parent, item, cx, cy, ctx, meta) {
    if (cx == null || !Number.isFinite(cx) || cy == null || !Number.isFinite(cy)) return;
    const tier = meta.tier || "", ek = meta.ek || "", cohort = meta.cohort || item, ST = getST(), isDep = Boolean(meta.isDep);
    const col = meta.col || getMemoColor(ctx, ek, item, cohort, isDep), isSpan = Boolean(meta.isSpanCenter);
    const soloTarget = ctx.isSplit && !isSpan && tier ? ek + "::" + tier : ek;
    const isSolo = Boolean(ctx.soloEk && ek === ctx.soloEk && (!ctx.isSplit || !ctx.soloTier || isSpan || tier === ctx.soloTier));
    const isSel = Boolean(ctx.opts.activePopoverId && ctx.opts.activePopoverId === meta.id);
    const r = meta.r != null ? meta.r : (isSpan || isSolo || isSel ? 8 : 7), label = meta.label || item.label || ek || "Cohort";
    const gAttrs = { class: "v9-speed-ring" + (isDep ? " is-dep" : "") + (isSolo ? " is-solo" : ""), tabindex: "0", role: "button", "aria-label": label };
    if (isSolo) gAttrs["data-solo"] = "1"; if (isSpan && tier) gAttrs["data-span-badge"] = tier; if (meta.clamped) gAttrs["data-clamped"] = meta.clamped;
    const g = svgEl("g", gAttrs), cAttrs = { cx, cy, r, fill: "var(--bg-surface)", "fill-opacity": "0.94", stroke: col, class: "v9-speed-ring-focus" };
    if (ST?.applyEffortRingStyle) ST.applyEffortRingStyle(cAttrs, tier, isDep, isSpan);
    else { cAttrs["stroke-width"] = isSpan ? "1.9" : (tier === "H" ? "2.4" : (tier === "L" ? "1.45" : "1.6")); if (isDep || (!isSpan && tier === "L")) cAttrs["stroke-dasharray"] = "2 2"; }
    g.appendChild(svgEl("circle", cAttrs));
    if (tier) { const txt = svgEl("text", { x: cx, y: cy, class: "v9-speed-ring-lbl" }); txt.textContent = tier; g.appendChild(txt); }
    const entry = { id: meta.id, kind: meta.kind, title: label, subline: buildMetaLine(item, cohort, ctx.view, meta.kind, ctx.opts.data), item, cohort, x: cx, y: cy, entityKey: soloTarget || ek, soloTarget, color: col, deprecated: isDep, plotW: ctx.w, plotH: ctx.h };
    ctx.entries.set(meta.id, entry); bindMark(g, entry, ctx.hostEl, ctx.opts, ctx.token); parent.appendChild(g);
  }
  function maybeDrawSoloTrend(ringsG, ctx) {
    const ST = getST(); if (!ctx.soloEk || !ctx.soloItem || !ST?.drawSoloHorizonTrend) return false;
    const cohort = ctx.cohortMap.get(ctx.soloEk) || ctx.soloItem, isDep = isDepObj(ctx.soloItem, cohort), col = getMemoColor(ctx, ctx.soloEk, ctx.soloItem, cohort, isDep);
    return ST.drawSoloHorizonTrend(svgEl, ringsG, ctx.soloItem, Object.assign({}, ctx, { ek: ctx.soloEk, col, isDep, isLogX: true, isLogY: ctx.logY, label: String(ctx.soloItem.label || cohort.label || cohort.name || ctx.soloEk), bindMark }));
  }
  function renderOverlayRings(ringsG, ctx) {
    if (ctx.soloEk && maybeDrawSoloTrend(ringsG, ctx)) return;
    const list = ctx.isSplit ? ctx.efforts : ctx.cohorts;
    const hideUnreg = ctx.view === "subagents" && !ctx.soloEk && !ctx.opts?.otherRolesExpanded && typeof V9.SubagentShared?.isRegisteredRole === "function";
    (Array.isArray(list) ? list : []).forEach((row) => {
      if (hideUnreg && !V9.SubagentShared.isRegisteredRole(row)) return;
      const ek = entityKeyOf(row, ctx.view, false), tier = ctx.isSplit ? row._tier : ctx.spanLetter;
      if (ctx.soloEk && (ek !== ctx.soloEk || (ctx.isSplit && ctx.soloTier && tier !== ctx.soloTier))) return;
      const pt = projectPt(row, readCohortMetric, ctx); if (!pt) return;
      const cohort = ctx.isSplit ? (ctx.cohortMap.get(ek) || row) : row, isDep = isDepObj(row, ctx.isSplit ? cohort : null), col = getMemoColor(ctx, ek, row, cohort, isDep);
      const meta = ctx.isSplit
        ? { id: "effort:" + ctx.view + ":" + (ek || "all") + ":" + tier, kind: "effort", tier, ek, cohort, col, isDep, label: (row.label ? row.label + " \u00b7 " : "") + (EFFORT_LABELS[tier] || tier) + " Effort Median", clamped: pt.clamped }
        : { id: "cohort:" + ek, kind: "cohort", tier, isSpanCenter: true, r: 8, ek, cohort, col, isDep, label: String(row.label || row.name || ek), clamped: pt.clamped };
      drawEffortRing(ringsG, row, pt.cx, pt.cy, ctx, meta);
    });
  }
  function makeDotNode(attrs, tier, isSplit, opBase, col, isDep) {
    const ST = getST();
    if (ST?.renderDifficultyDot) return ST.renderDifficultyDot(svgEl, attrs, tier, isSplit, opBase, col, isDep, false);
    const a = Object.assign({}, attrs, { fill: col, "fill-opacity": opBase, stroke: isDep ? col : "var(--bg-surface)", "stroke-width": isDep ? "1" : (attrs["data-bucket"] === "5h" ? "0.6" : "0") });
    if (isDep) a["stroke-dasharray"] = "2 2";
    return svgEl("circle", a);
  }
  function renderScatterMarks(marksG, ctx) {
    const { runs, cohortMap, view, soloEk, isSplit, opts, hostEl, token, w, h, entries } = ctx;
    const SR = getSR(), isInd = Boolean(SR?.isIndividualMode?.(opts.data) || runs.length > 80), useDelegation = Boolean(SR?.bindDelegatedPlotMarks);
    const hiDens = runs.length > 1000, r5 = hiDens ? "2.6" : (isInd ? "3.2" : "3.8"), rO = hiDens ? "2.1" : (isInd ? "2.7" : "3.2");
    const dotsG = svgEl("g", { class: "v9-speed-dots-layer" }), ringsG = svgEl("g", { class: "v9-speed-rings-layer" }), dotRecords = [];
    const buildDotEntry = (d) => ({ id: d.id, kind: "run", title: d.title, subline: buildMetaLine(d.run, d.cohort, view, "run", opts.data), item: d.run, cohort: d.cohort || {}, x: d.cx, y: d.cy, entityKey: d.ek, color: d.col, deprecated: d.isDep, plotW: w, plotH: h });
    for (let idx = 0; idx < runs.length; idx += 1) {
      const run = runs[idx], ek = entityKeyOf(run, view, true), tier = normTier(run.e ?? run.effort);
      if (soloEk && !matchesSolo(ek, tier, ctx)) continue;
      const pt = projectPt(run, readRunMetric, ctx); if (!pt) continue;
      const cohort = cohortMap.get(ek) || null, isDep = isDepObj(run, cohort), col = getMemoColor(ctx, ek, run, cohort, isDep);
      const title = String(cohort?.label || cohort?.name || ek || "Run"), rawId = run.id != null ? String(run.id) : "";
      const id = rawId ? (rawId.startsWith("run:") ? rawId : "run:" + rawId) : "run:" + String(idx);
      const dotIdx = dotRecords.length, rec = { id, run, cohort, ek, col, isDep, title, cx: pt.cx, cy: pt.cy }; dotRecords.push(rec);
      const attrs = { cx: pt.cx, cy: pt.cy, r: run.b === "5h" ? r5 : rO, "data-bucket": run.b || "", "data-speed-idx": String(dotIdx), class: "v9-speed-dot" + (isDep ? " is-dep" : "") };
      if (!isInd) { const runN = fin(run.n); attrs.tabindex = "0"; attrs.role = "button"; attrs["aria-label"] = title + (runN != null && runN > 1 ? " " + Math.round(runN) + "-run slice" : " run"); }
      if (pt.clamped) attrs["data-clamped"] = pt.clamped;
      const dot = makeDotNode(attrs, tier, isSplit, recencyOpOf(run.b), col, isDep);
      if (!useDelegation) { const entry = buildDotEntry(rec); entries.set(id, entry); bindMark(dot, entry, hostEl, opts, token); }
      dotsG.appendChild(dot);
    }
    ctx.resolveDotById = (popId) => { const hit = dotRecords.find((d) => d.id === popId); return hit ? buildDotEntry(hit) : null; };
    if (useDelegation) {
      const resolveDotEntry = (targetEl) => { const raw = targetEl?.getAttribute?.("data-speed-idx"), i = raw != null && raw !== "" ? Number(raw) : -1; return Number.isInteger(i) && i >= 0 && i < dotRecords.length ? buildDotEntry(dotRecords[i]) : null; };
      SR.bindDelegatedPlotMarks(dotsG, hostEl, resolveDotEntry, Object.assign({}, opts, { mountPopover }), token);
    }
    renderOverlayRings(ringsG, ctx); marksG.appendChild(dotsG); marksG.appendChild(ringsG);
  }

  function collectDomain(domainRuns, domainCohorts, xKey, yKey) {
    const logX = isLogTok(xKey) || isLogUsd(xKey), logY = isLogUsd(yKey);
    const okX = (v) => v != null && Number.isFinite(v) && (!logX || v > 0), okY = (v) => v != null && Number.isFinite(v) && (!logY || v > 0);
    const xs = [], yPts = [], push = (o, xr, yr) => { const xv = xr(o, xKey), yv = yr(o, yKey); if (okX(xv)) xs.push(xv); if (okY(yv)) yPts.push({ v: yv }); };
    if (Array.isArray(domainRuns)) domainRuns.forEach((r) => push(r, readRunMetric, readRunMetric));
    if (Array.isArray(domainCohorts)) domainCohorts.forEach((c) => push(c, readCohortMetric, readCohortMetric));
    return { xs, ys: yPts.map((p) => p.v) };
  }
  function prepareViewData(data, view, o) {
    const SR = getSR(), isIndData = Boolean(SR?.isIndividualMode?.(data)), targetPid = o.bundle?.project_scope?.project_id || o.bundle?.project_scope?.id || "";
    const rawC = view === "models" ? data.by_model : (view === "projects" ? data.by_project : (view === "sessions" ? data.by_session : data.by_role));
    const rawR = SR?.unpackScatterRuns ? SR.unpackScatterRuns(data, view, { plotCohortKeys: o.plotCohortKeys, targetPid })
      : (view === "models" && Array.isArray(data.model_runs) ? data.model_runs : (view === "projects" && Array.isArray(data.project_runs) ? data.project_runs : (view === "sessions" && Array.isArray(data.session_runs) ? data.session_runs : data.runs)));
    let cohorts = Array.isArray(rawC) ? rawC : [], runs = Array.isArray(rawR) ? rawR : [], efforts = normalizeEfforts(data, view), projectRankMap = null;
    if (view === "projects") {
      if (Array.isArray(o.plotCohortKeys) && o.plotCohortKeys.length) {
        const allow = new Set(o.plotCohortKeys.map(String));
        cohorts = cohorts.filter((c) => allow.has(entityKeyOf(c, view, false))); if (!isIndData) runs = runs.filter((r) => allow.has(entityKeyOf(r, view, true))); efforts = efforts.filter((e) => allow.has(entityKeyOf(e, view, false)));
      }
      const ranked = V9.ProjectPalette?.rankProjects?.(o.bundle || data, cohorts);
      projectRankMap = ranked instanceof Map ? ranked : new Map();
      if (!(ranked instanceof Map) && ranked && typeof ranked === "object" && !Array.isArray(ranked)) Object.keys(ranked).forEach((k) => { if (fin(ranked[k]) != null) projectRankMap.set(k, Number(ranked[k])); });
      if (!projectRankMap.size) {
        const keys = Array.isArray(ranked) && ranked.length ? ranked.map((x) => (typeof x === "string" ? x : entityKeyOf(x, view, false))) : cohorts.slice().sort((a, b) => (Number(b?.last_updated_ts || 0) - Number(a?.last_updated_ts || 0)) || ((runsOf(b) || 0) - (runsOf(a) || 0))).map((c) => entityKeyOf(c, view, false));
        keys.forEach((k, i) => { if (k && !projectRankMap.has(k)) projectRankMap.set(k, i); });
      }
    } else if (view === "sessions") {
      projectRankMap = new Map(); cohorts.slice().sort((a, b) => (runsOf(b) || 0) - (runsOf(a) || 0)).forEach((c, i) => { const k = entityKeyOf(c, view, false); if (k && !projectRankMap.has(k)) projectRankMap.set(k, i); });
    }
    const rawCap = Number(data.scatter_cap);
    const cap = V9.SubagentShared?.resolveCap ? V9.SubagentShared.resolveCap(data.scatter_cap) : (Number.isFinite(rawCap) && rawCap > 0 ? Math.max(1, Math.round(rawCap)) : 10000);
    runs = V9.SubagentShared?.capViewRuns ? V9.SubagentShared.capViewRuns(runs, cap) : (runs.length > cap ? runs.slice(0, cap) : runs);
    return { cohorts, cohortMap: new Map(cohorts.map((c) => [entityKeyOf(c, view, false), c])), runs, efforts, projectRankMap };
  }
  function buildDomainInputs(data, o, fallbackRuns) {
    const SR = getSR(), targetPid = o.bundle?.project_scope?.project_id || o.bundle?.project_scope?.id || "";
    const rawDomRuns = SR?.unpackScatterRuns ? SR.unpackScatterRuns(data, "models", { targetPid }) : (Array.isArray(data.model_runs) ? data.model_runs : (Array.isArray(data.runs) ? data.runs : fallbackRuns));
    const hideDep = data._hideDepCtx, depKeyFn = typeof hideDep?.isDepKey === "function" ? hideDep.isDepKey : null;
    const depRoleMap = hideDep?.depRoleMap && typeof hideDep.depRoleMap.has === "function" ? hideDep.depRoleMap : null;
    const keepDom = (c, sv) => c && typeof c === "object" && (!hideDep || (!isDepObj(c, null) && !(sv === "models" && depKeyFn && depKeyFn(entityKeyOf(c, "models", false) || String(c.id ?? ""))) && !(sv === "subagents" && depRoleMap && depRoleMap.has(normRole(entityKeyOf(c, "subagents", false))))));
    const domainCohorts = [["models", data.by_model], ["subagents", data.by_role], ["projects", data.by_project], ["sessions", data.by_session]]
      .reduce((acc, [sv, arr]) => { if (Array.isArray(arr)) arr.forEach((c) => { if (keepDom(c, sv)) acc.push(c); }); return acc; }, []);
    return { domainRuns: Array.isArray(rawDomRuns) ? rawDomRuns : [], domainCohorts };
  }
  function ensureResizeObserver(hostEl) {
    if (hostEl._billScatterRo || typeof ResizeObserver !== "function") return;
    hostEl._billScatterRo = new ResizeObserver(() => {
      const nextW = Math.round(hostEl.clientWidth || 0);
      if (nextW >= 120 && Math.abs(nextW - (hostEl._billScatterLastW || 0)) >= 2 && hostEl._billScatterOpts) renderPlot(hostEl, hostEl._billScatterOpts);
    });
    hostEl._billScatterRo.observe(hostEl);
  }

  function renderPlot(hostEl, opts) {
    if (!hostEl) return;
    const o = opts || {}, token = (hostEl._billScatterToken || 0) + 1, ST = getST(), SL = getSL();
    hostEl._billScatterOpts = o; hostEl._billScatterToken = token; hostEl._speedRenderToken = token; abortGlobalListeners(hostEl);
    const data = o.data || {}, view = VALID_VIEWS.has(o.view) ? o.view : "subagents", preset = resolvePreset(o.preset), isCostTok = preset.id === "cost_tokens";
    const overlay = o.overlay === "off" ? "off" : "scatter", isSplit = o.difficulty === "split", spanLetter = ST?.resolveSpanLetter ? ST.resolveSpanLetter(o.bundle || data) : "S";
    const soloKey = o.soloKey ? String(o.soloKey) : "", { entityKey: soloEk, tier: soloTier } = parseSolo(soloKey);
    const { cohorts, cohortMap, runs, efforts, projectRankMap } = prepareViewData(data, view, o);
    const colorOpts = projectRankMap || view === "projects" ? Object.assign({}, o, projectRankMap ? { projectRankMap } : null, view === "projects" ? { _cohorts: cohorts } : null) : o;
    const soloItem = findSoloItem(cohortMap, efforts, view, isSplit, soloEk, soloTier);
    const rawW = hostEl.clientWidth || (hostEl.getBoundingClientRect && hostEl.getBoundingClientRect().width) || 740;
    const w = Math.max(300, Math.round(rawW)), h = w < 520 ? 250 : w < 900 ? 310 : w < 1200 ? 400 : w < 1550 ? 460 : 520;
    hostEl._billScatterLastW = Math.round(rawW || w); clearEl(hostEl);
    const { domainRuns, domainCohorts } = buildDomainInputs(data, o, runs);
    const { xs, ys } = collectDomain(domainRuns, domainCohorts, preset.xKey, preset.yKey);
    const xLogDom = xs.length ? (isCostTok ? SL?.computeLogDomain?.(xs) : SL?.computeUsdLogDomain?.(xs)) : null;
    const yLogDom = ys.length && isCostTok ? SL?.computeUsdLogDomain?.(ys) : null;
    if (!xs.length || !ys.length || !xLogDom || (isCostTok && !yLogDom)) {
      hostEl.appendChild(el("div", "v9-speed-empty", "No priced runs for the selected axes."));
    } else {
      const showContours = isCostTok && o.showContours !== false, x0 = isCostTok ? (w < 520 ? 58 : COST_LEFT_PAD) : PAD.left, x1 = w - PAD.right, y0 = showContours ? 46 : PAD.top, y1 = h - PAD.bottom;
      const sx = (v) => xLogDom.sx(v, x0, x1), sy = isCostTok ? (v) => yLogDom.sy(v, y0, y1) : (v) => y0 + (1 - v / 100) * (y1 - y0);
      const svg = svgEl("svg", { class: "v9-speed-svg", viewBox: "0 0 " + w + " " + h, width: w, height: h, role: "img", "aria-label": preset.aria });
      drawAxesAndGrid(svg, xLogDom.ticks, isCostTok ? yLogDom.ticks : CACHE_TICKS, sx, sy, { w, h, x0, x1, y0, y1, preset });
      if (showContours && SL?.renderRatePer1mContours) SL.renderRatePer1mContours(svg, { x0, x1, y0, y1, loTok: xLogDom.lo, hiTok: xLogDom.hi, loUsd: yLogDom.lo, hiUsd: yLogDom.hi, sx, sy, svgCreate: svgEl, w, isNarrow: w < 560 });
      if (!isCostTok) drawCacheGuide94(svg, sy, x0, x1, y0, y1);
      const marksG = svgEl("g", { class: "v9-speed-marks-layer" }), entries = new Map(), colorCache = new Map();
      const plotCtx = { overlay, runs, cohorts, cohortMap, efforts, xKey: preset.xKey, yKey: preset.yKey, view, soloKey, soloEk, soloTier, soloItem, isSplit, spanLetter, colorOpts, colorCache, opts: o, hostEl, token, sx, sy, x0, x1, y0, y1, w, h, entries, logX: true, logY: isCostTok };
      if (overlay === "scatter") renderScatterMarks(marksG, plotCtx);
      else { const ringsG = svgEl("g", { class: "v9-speed-rings-layer" }); renderOverlayRings(ringsG, plotCtx); marksG.appendChild(ringsG); }
      svg.appendChild(marksG); hostEl.appendChild(svg);
      const restore = o.activePopoverId ? (entries.get(o.activePopoverId) || (plotCtx.resolveDotById ? plotCtx.resolveDotById(o.activePopoverId) : null)) : null;
      if (restore) mountPopover(hostEl, restore, o);
    }
    ensureResizeObserver(hostEl);
  }
  function dispose(hostEl) {
    if (!hostEl) return;
    const nextToken = (hostEl._billScatterToken || 0) + 1;
    hostEl._billScatterToken = nextToken; hostEl._speedRenderToken = nextToken;
    if (hostEl._billScatterRo) { try { hostEl._billScatterRo.disconnect(); } catch (_err) {} hostEl._billScatterRo = null; }
    closePopover(hostEl, false); hostEl._billScatterOpts = null;
  }
  V9.BillingScatterPlot = { renderPlot, closePopover: (hostEl) => closePopover(hostEl, false), dispose };
})(typeof window !== "undefined" ? window : globalThis);
