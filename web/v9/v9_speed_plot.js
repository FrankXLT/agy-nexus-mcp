/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 -- Efficiency Map Responsive SVG Scatter Plot & Clamped Popover */
((global) => {
  "use strict";
  const root = global && global.window ? global.window : global;
  const V9 = (root.AgyV9 = root.AgyV9 || root.V9 || {});
  if (!root.V9) root.V9 = V9;

  const SVG_NS = "http://www.w3.org/2000/svg";
  const PAD = Object.freeze({ top: 30, right: 20, bottom: 42, left: 48 });
  const Y_OPTS = Object.freeze([["clean", "First-Pass Clean %"], ["survival", "7-Day Code Survival %"], ["rework", "Rework Rate %"], ["cache", "Cache Hit Rate %"]]);
  const X_OPTS = Object.freeze([["sps", "Seconds per Step"], ["dur_min", "Median Minutes per Run"], ["steps", "Average Steps per Run"], ["tokens", "Tokens per Run (log scale)"]]);
  const EFFORT_LABELS = Object.freeze({ L: "Low", M: "Medium", H: "High" });
  const METRIC_ALIASES = Object.freeze({
    sps: ["sps", "sec_per_step", "median_sps"], dur_min: ["dur_min", "dm", "median_min", "median_dur_min"],
    steps: ["steps", "st", "avg_steps", "steps_per_run"], tokens: ["median_tokens", "tokens", "tokens_per_run", "tk", "tok"],
    clean: ["clean", "clean_pct", "fp", "first_pass_clean_pct"], survival: ["survival", "survival_pct", "sv", "survival_7d_pct"],
    rework: ["rework", "rework_rate_pct", "rework_pct"], cache: ["cache", "cache_pct", "ch", "cache_hit_pct", "cache_hit_rate_pct"],
  });
  const IQR_ALIASES = Object.freeze({
    sps: ["sps"], dur_min: ["dur_min", "dm", "dur"], steps: ["steps"], tokens: ["tokens", "tokens_per_run"],
    clean: ["clean_pct", "clean"], survival: ["survival_pct", "survival"], rework: ["rework_pct", "rework"], cache: ["cache_pct", "cache"],
  });
  const VALID_COL_RE = /^(#[0-9a-fA-F]{3,8}|var\(--[a-zA-Z0-9_-]+(?:\s*,\s*(?:#[0-9a-fA-F]{3,8}|var\(--[a-zA-Z0-9_-]+\)|rgba?\([0-9.,\s%]+\)|hsla?\([0-9.,\s%]+\)))?\)|rgba?\([0-9.,\s%]+\)|hsla?\([0-9.,\s%]+\)|(?:Canvas|CanvasText|GrayText|Highlight|HighlightText|LinkText|ButtonText))$/;

  const fin = (v) => (v != null && v !== "" && typeof v !== "boolean" && Number.isFinite(Number(v)) ? Number(v) : null);
  const safeCol = (c) => (typeof c === "string" && VALID_COL_RE.test(c.trim()) ? c.trim() : "var(--accent-primary)");
  const clearEl = (node) => { while (node && node.firstChild) node.removeChild(node.firstChild); };
  const el = (tag, cls, text) => { const n = document.createElement(tag); if (cls) n.className = cls; if (text != null) n.textContent = String(text); return n; };
  const svgEl = (tag, attrs) => { const n = document.createElementNS(SVG_NS, tag); if (attrs) Object.keys(attrs).forEach((k) => { if (attrs[k] != null) n.setAttribute(k, String(attrs[k])); }); return n; };
  const isPctKey = (k) => k === "clean" || k === "survival" || k === "rework" || k === "cache";
  const optLabel = (opts, key) => { const hit = opts.find((o) => o[0] === key); return hit ? hit[1] : String(key || ""); };
  const normTier = (raw) => { const s = String(raw ?? "").trim().toUpperCase(); return s.startsWith("H") ? "H" : (s.startsWith("M") ? "M" : (s.startsWith("L") ? "L" : "")); };
  const isDepObj = (o, c) => Boolean((o && (o.deprecated === true || o.dep === true)) || (c && (c.deprecated === true || c.dep === true)));
  const runsOf = (o, c) => fin(c?.runs ?? c?.window_runs ?? o?.runs ?? o?.window_runs ?? o?.count ?? o?.n);
  function readMetric(obj, key) {
    if (!obj || typeof obj !== "object") return null;
    const keys = METRIC_ALIASES[key] || [key];
    for (let i = 0; i < keys.length; i += 1) { const v = fin(obj[keys[i]]); if (v != null) return v; }
    if (key === "rework") { const fp = fin(obj.fp ?? obj.clean_pct); if (fp != null) return Math.max(0, Math.min(100, Number((100 - fp).toFixed(1)))); }
    return null;
  }
  function readIqr(obj, key) {
    if (!obj || typeof obj !== "object") return null;
    const logK = isLogTok(key), ok = (a, b) => a != null && b != null && (!logK || (a > 0 && b > 0));
    const nested = obj.iqr && obj.iqr[key];
    if (Array.isArray(nested) && ok(fin(nested[0]), fin(nested[1]))) return [Math.min(fin(nested[0]), fin(nested[1])), Math.max(fin(nested[0]), fin(nested[1]))];
    const keys = IQR_ALIASES[key] || [key];
    for (let i = 0; i < keys.length; i += 1) {
      const k = keys[i], lo = fin(obj["p25_" + k] ?? obj[k + "_p25"] ?? obj.p25?.[k]), hi = fin(obj["p75_" + k] ?? obj[k + "_p75"] ?? obj.p75?.[k]);
      if (ok(lo, hi)) return [Math.min(lo, hi), Math.max(lo, hi)];
    }
    return null;
  }
  const readCohortY = (row, yKey) => readMetric(row, yKey);
  function defaultFmtDur(min) {
    const n = fin(min); if (n == null || n < 0) return "--";
    return n < 1 ? Math.round(n * 60) + "s" : (n < 60 ? (n < 10 ? n.toFixed(1) : Math.round(n)) + "m" : Math.floor(n / 60) + "h " + Math.round(n % 60) + "m");
  }
  const fmtPct = (v) => { const n = fin(v); return n == null ? "--" : (Math.abs(n % 1) < 0.05 ? Math.round(n) : n.toFixed(1)) + "%"; };
  const fmtTick = (v, key) => { const SL = getSL(); if (isLogTok(key)) return SL?.fmtTokCompact ? SL.fmtTokCompact(v) : String(Math.round(v)); const s = Math.abs(v % 1) < 0.05 ? String(Math.round(v)) : v.toFixed(1); return isPctKey(key) ? s + "%" : (key === "sps" ? s + "s" : (key === "dur_min" ? s + "m" : String(Number(s)))); };
  function computeNiceTicks(vals, isPct, key) {
    if (isPct) return [0, 25, 50, 75, 100];
    const fallback = [0, 5, 10, 15], clean = vals.filter((v) => Number.isFinite(v));
    if (!clean.length) return fallback;
    let lo = clean[0], hi = clean[0];
    for (let i = 1; i < clean.length; i += 1) { if (clean[i] < lo) lo = clean[i]; if (clean[i] > hi) hi = clean[i]; }
    const rawSpan = Math.max(hi - lo, 1);
    if (!Number.isFinite(rawSpan)) return fallback;
    lo -= rawSpan * 0.08; hi += rawSpan * 0.14;
    if (lo < (hi - lo) * 0.55 || lo < 0) lo = 0;
    const span = Math.max(hi - lo, 1e-6);
    if (!Number.isFinite(lo) || !Number.isFinite(hi) || !Number.isFinite(span)) return fallback;
    const mag = Math.pow(10, Math.floor(Math.log10(Math.max(span / 4, 1e-6))));
    const step = [1, 2, 2.5, 5, 10].map((m) => m * mag).find((s) => Number.isFinite(s) && s > 0 && span / s <= 4.5) || (10 * mag);
    if (!Number.isFinite(mag) || !Number.isFinite(step) || step <= 0) return fallback;
    const t0 = Math.floor(lo / step) * step, t1 = Math.ceil(hi / step) * step;
    if (!Number.isFinite(t0) || !Number.isFinite(t1)) return fallback;
    const out = [];
    for (let v = t0; v <= t1 + step * 0.01 && out.length < 16 && Number.isFinite(v); v += step) out.push(Number(v.toFixed(4)));
    if (!out.length) return fallback;
    while (out.length < 3) { const next = out[out.length - 1] + step; if (!Number.isFinite(next) || next === out[out.length - 1]) break; out.push(Number(next.toFixed(4))); }
    return out.length > 5 ? [out[0], out[Math.round((out.length - 1) / 3)], out[Math.round(((out.length - 1) * 2) / 3)], out[out.length - 1]] : out;
  }
  const getST = () => V9.SpeedTrends || null, getSL = () => root.V9SpeedLog || V9.SpeedLog || null, isLogTok = (k) => Boolean(getSL()?.isLogTokKey?.(k));
  const VALID_VIEWS = new Set(["subagents", "models", "projects", "sessions"]);
  const SLATE_HEX = new Set(["#64748b", "#94a3b8"]);
  const recencyOpOf = (b) => (b === "5h" ? "0.95" : (b === "7d" ? "0.45" : "0.16"));
  const fallbackParseSolo = (raw) => {
    const s = String(raw == null ? "" : raw).trim(), sep = s.lastIndexOf("::");
    if (sep > 0) { const t = s.slice(sep + 2).trim().toUpperCase(); if (t === "H" || t === "M" || t === "L") return { entityKey: s.slice(0, sep), tier: t }; }
    return { entityKey: s, tier: "" };
  };
  const parseSolo = (raw) => (getST()?.parseSoloKey ? getST().parseSoloKey(raw) : fallbackParseSolo(raw));
  const entityKeyOf = (obj, view, isRun) => {
    if (!obj) return "";
    if (view === "models") return String(isRun ? (obj.m ?? obj.model_key ?? obj.model ?? "") : (obj.key ?? obj.model_key ?? obj.model ?? obj.m ?? ""));
    if (view === "projects") return String(isRun ? (obj.p ?? obj.project_id ?? obj.key ?? "") : (obj.key ?? obj.project_id ?? obj.p ?? ""));
    if (view === "sessions") return String(isRun ? (obj.cid ?? obj.conversation_id ?? obj.session_id ?? obj.key ?? "") : (obj.key ?? obj.conversation_id ?? obj.session_id ?? obj.cid ?? ""));
    return String(isRun ? (obj.r ?? obj.role ?? "") : (obj.key ?? obj.role ?? obj.r ?? ""));
  };
  const isSlate = (c) => { const lo = String(c || "").trim().toLowerCase(); return !lo || SLATE_HEX.has(lo) || (V9.UiShared?.slateColor ? lo === String(V9.UiShared.slateColor()).toLowerCase() : false); };
  function resolveColor(opts, entityKey, view, item, cohort) {
    const dep = isDepObj(item, cohort), ST = getST();
    const colItem = !dep ? item : (item && item.deprecated === true && item.dep === true ? item : Object.assign({}, cohort, item, { deprecated: true, dep: true }));
    if (view === "projects" && !dep && V9.ProjectPalette?.resolveProjectColor) { const pc = V9.ProjectPalette.resolveProjectColor(opts.bundle || opts.data, entityKey, cohort || item, opts._cohorts); if (pc) return safeCol(pc); }
    if (typeof opts.getColor === "function") {
      const got = opts.getColor(entityKey, view, colItem);
      if (got && !(view === "projects" && !dep && ST?.resolveProjectSwatch && isSlate(got))) return safeCol(got);
    }
    if (dep) return safeCol((typeof V9.getDeprecatedModelColor === "function" ? V9.getDeprecatedModelColor(entityKey) : "") || (typeof V9.cssVar === "function" ? V9.cssVar("--v9-dep-0", "") : "") || "var(--v9-dep-0, var(--text-muted))");
    if ((view === "projects" || view === "sessions") && ST?.resolveProjectSwatch) return safeCol(ST.resolveProjectSwatch(opts, entityKey, view, item, cohort));
    const slug = String(entityKey || "").toLowerCase().replace(/[^a-z0-9-]/g, "");
    return safeCol((typeof V9.cssVar === "function" && slug ? V9.cssVar("--v9-role-" + slug, "") : "") || "var(--accent-primary)");
  }
  function normalizeEfforts(data, view) {
    const src = data && data.effort_medians && data.effort_medians[view]; if (!src) return [];
    const list = Array.isArray(src) ? src : Object.keys(src).map((k) => Object.assign({ effort: k }, src[k]));
    return list.map((it) => { if (!it || typeof it !== "object") return null; const tier = normTier(it.effort ?? it.tier ?? ""); return tier ? Object.assign({}, it, { _tier: tier }) : null; }).filter(Boolean);
  }
  function setRingRadius(hostEl, popId, grow) {
    const nodes = hostEl && popId && hostEl.querySelectorAll ? hostEl.querySelectorAll(".v9-speed-ring[data-speed-pop-id]") : [];
    for (let i = 0; i < nodes.length; i += 1) {
      if (nodes[i].getAttribute("data-speed-pop-id") !== popId) continue;
      const c = nodes[i].querySelector("circle"); if (c) c.setAttribute("r", grow || nodes[i].getAttribute("data-solo") === "1" ? "8" : "7"); break;
    }
  }
  const abortGlobalListeners = (hostEl) => { if (hostEl && hostEl._speedAc) { try { hostEl._speedAc.abort(); } catch (_err) {} hostEl._speedAc = null; } };
  function closePopover(hostEl, notify) {
    if (!hostEl) return;
    if (hostEl._speedActivePopId) setRingRadius(hostEl, hostEl._speedActivePopId, false);
    abortGlobalListeners(hostEl); hostEl._speedActivePopId = null; if (hostEl._speedOpts) hostEl._speedOpts.activePopoverId = "";
    const prev = hostEl.querySelector && hostEl.querySelector(".v9-speed-popover"); if (prev && prev.parentNode) prev.parentNode.removeChild(prev);
    if (notify && hostEl._speedOpts && typeof hostEl._speedOpts.onClosePopover === "function") hostEl._speedOpts.onClosePopover();
  }
  function buildMetaLine(item, cohort, view, kind, data) {
    if (kind === "horizon") {
      const m = Array.isArray(item?._mergedKeys) && item._mergedKeys.length > 1 ? " (" + item._mergedKeys.join(" + ") + ")" : "";
      return "Horizon trend \u00b7 " + (item?._horizonLabel || item?._horizon || "") + m;
    }
    if (kind === "effort") {
      const ek = entityKeyOf(item, view, false), unit = view === "models" ? "model" : (view === "projects" ? "project" : (view === "sessions" ? "session" : "subagent"));
      return ek ? "Cohort median (" + (EFFORT_LABELS[item._tier] || item._tier) + " effort)" : "Median across " + unit + " runs";
    }
    const nRuns = fin(item && item.n), sliceTxt = kind === "run" && nRuns != null && nRuns > 1 ? Math.round(nRuns) + " runs \u00b7 " + (data?.bucket_label ? data.bucket_label + " slice" : "slice") : "";
    const src = Object.assign({}, cohort, item);
    let base = "";
    if (view === "models") {
      const fmtList = (arr) => arr.map((r) => (typeof r === "string" ? r : (r && (r.label || r.role || r.name)) || "")).filter(Boolean).join(", ");
      const roles = src.active_roles_summary || (Array.isArray(src.active_roles) ? fmtList(src.active_roles) : "") || (Array.isArray(src.roles) ? fmtList(src.roles) : "") || (typeof src.active_roles === "string" ? src.active_roles : "") || src.roles_summary || "";
      base = roles ? "Roles: " + roles : "";
    } else if (view === "projects") {
      const mods = src.active_models_summary || "", roles = src.top_roles_summary || "", sc = fin(src.session_count);
      base = [sc != null ? Math.round(sc) + " sessions" : "", mods ? "Models: " + mods : "", roles ? "Roles: " + roles : ""].filter(Boolean).join(" \u00b7 ");
    } else if (view === "sessions") {
      const proj = src.project_name || src.pl || "", model = src.model_label || src.model || src.model_key || src.m || "";
      base = [proj ? "Project: " + proj : "", model ? "Model: " + model : ""].filter(Boolean).join(" \u00b7 ");
    } else {
      const model = src.model_label || src.model || src.model_key || src.m || "";
      base = model ? "Model: " + model : "";
    }
    return [sliceTxt, base].filter(Boolean).join(" \u00b7 ");
  }

  function buildPopoverBody(entry, opts, hostEl) {
    const data = opts.data || {}, cohort = entry.cohort || {}, src = entry.item || {};
    const fmtDur = typeof opts.formatDuration === "function" ? opts.formatDuration : defaultFmtDur;
    const pop = el("div", "v9-speed-popover");
    pop.setAttribute("role", "dialog"); pop.setAttribute("aria-label", entry.title + " details");
    const head = el("div", "v9-speed-pop-head"), titleWrap = el("div", "v9-speed-pop-title");
    if (entry.color) { const sw = el("span", "v9-speed-swatch"); sw.style.background = entry.color; titleWrap.appendChild(sw); }
    titleWrap.appendChild(el("span", "", entry.title)); head.appendChild(titleWrap);
    const actions = el("div", "v9-speed-pop-actions");
    if (entry.entityKey && typeof opts.onSolo === "function") {
      const { entityKey: soloEk, tier: soloTier } = parseSolo(opts.soloKey);
      const entParsed = parseSolo(entry.entityKey), entTier = entParsed.tier || normTier(src.e ?? src.effort ?? src._tier);
      const isSolo = opts.soloKey === entry.entityKey || (entry.kind === "horizon" && Boolean(opts.soloKey))
        || Boolean(soloEk && entParsed.entityKey === soloEk && (!soloTier || entTier === soloTier));
      const soloBtn = el("button", "v9-speed-pop-solo", isSolo ? "Show All" : "Solo");
      soloBtn.type = "button"; soloBtn.setAttribute("aria-pressed", String(isSolo));
      soloBtn.addEventListener("click", (ev) => { ev.stopPropagation(); opts.onSolo(isSolo ? opts.soloKey : entry.entityKey); });
      actions.appendChild(soloBtn);
    }
    const closeBtn = el("button", "v9-speed-pop-close", "\u00d7");
    closeBtn.type = "button"; closeBtn.setAttribute("aria-label", "Close details");
    closeBtn.addEventListener("click", (ev) => { ev.stopPropagation(); closePopover(hostEl, true); });
    actions.appendChild(closeBtn); head.appendChild(actions); pop.appendChild(head);
    if (entry.subline) pop.appendChild(el("div", "v9-speed-pop-sub", entry.subline));
    const isRun = entry.kind === "run", isHz = entry.kind === "horizon", isTierOrHz = isHz || entry.kind === "effort";
    const winRuns = fin(isTierOrHz ? (src.runs ?? src.window_runs) : (cohort.runs ?? cohort.window_runs ?? src.runs ?? src.window_runs));
    const runs5h = fin(isTierOrHz ? (src.runs_5h ?? src.last_5h_runs ?? src.recent_5h_runs) : (cohort.runs_5h ?? cohort.last_5h_runs ?? cohort.recent_5h_runs ?? src.runs_5h ?? src.last_5h_runs));
    const rwCnt = fin(isTierOrHz ? (src.rework_runs ?? src.rework_count ?? src.rework_loops) : (cohort.rework_runs ?? src.rework_runs ?? src.rework_count ?? src.rework_loops ?? cohort.rework_count ?? cohort.rework_loops));
    const spsVal = readMetric(src, "sps") ?? readMetric(cohort, "sps"), dmVal = readMetric(src, "dur_min") ?? readMetric(cohort, "dur_min");
    const c7d = fin(isTierOrHz ? (src.clean_7d ?? src.clean_7d_pct ?? src.horizons?.["7d"]?.clean_pct) : (cohort.clean_7d ?? cohort.clean_7d_pct ?? src.clean_7d ?? src.clean_7d_pct));
    const c5h = fin(isTierOrHz ? (src.clean_5h ?? src.clean_5h_pct ?? src.horizons?.["5h"]?.clean_pct) : (cohort.clean_5h ?? cohort.clean_5h_pct ?? src.clean_5h ?? src.clean_5h_pct));
    const sliceRl = isRun ? fin(src.rl ?? src.rework_loops) : null, sliceFs = isRun ? fin(src.fs ?? src.failed_steps) : null;
    const hasSliceCounts = isRun && (sliceRl != null || sliceFs != null);
    const rwRate = isTierOrHz ? readMetric(src, "rework") : (readMetric(cohort, "rework") ?? readMetric(src, "rework"));
    const rwCell = hasSliceCounts
      ? ["Rework Loops / Failed", (sliceRl != null ? Math.round(sliceRl) : "--") + " / " + (sliceFs != null ? Math.round(sliceFs) : "--")]
      : (isRun || isHz ? ["Rework Rate", fmtPct(rwRate)] : ["Rework", (rwCnt != null ? Math.round(rwCnt) : "--") + " (" + fmtPct(rwRate) + ")"]);
    const cleanVal = isRun || isHz ? (readMetric(src, "clean") ?? readMetric(cohort, "clean")) : (readCohortY(src, "clean") ?? readCohortY(cohort, "clean"));
    const cacheVal = isRun || isHz ? (readMetric(src, "cache") ?? readMetric(cohort, "cache")) : (readCohortY(src, "cache") ?? readCohortY(cohort, "cache"));
    const grid = el("div", "v9-speed-pop-grid"), cells = [
      [isHz ? "Horizon Runs" : "Window / 5h Runs", isHz ? (winRuns != null ? String(Math.round(winRuns)) : "--") : ((winRuns != null ? Math.round(winRuns) : "--") + " / " + (runs5h != null ? Math.round(runs5h) : "--"))],
      rwCell, ["First-Pass Clean", fmtPct(cleanVal)], ["7d / 5h Clean", "7d " + fmtPct(c7d) + " / 5h " + fmtPct(c5h)],
      ["Sec / Step", spsVal != null ? spsVal.toFixed(1) + "s" : "--"], ["Median Run", dmVal != null ? fmtDur(dmVal) : "--"], ["Cache Hit Rate", fmtPct(cacheVal)],
    ];
    const SL = getSL();
    if (SL?.isCacheTokView?.(opts.xKey, opts.yKey, opts.preset) || isLogTok(opts.xKey)) {
      const tokVal = readMetric(src, "tokens") ?? readMetric(cohort, "tokens"), fmtT = (v) => (SL?.fmtTokCompact ? SL.fmtTokCompact(v) : String(Math.round(v)));
      const effVal = tokVal != null && tokVal > 0 && cacheVal != null && SL?.effectiveUncachedLoad ? SL.effectiveUncachedLoad(tokVal, cacheVal) : null;
      cells.push(["Tokens per Run", tokVal != null ? fmtT(tokVal) : "--"], ["Uncached Equivalent", effVal != null ? fmtT(effVal) : "--"]);
    }
    cells.forEach(([k, v]) => { const c = el("div", "v9-speed-pop-cell"); c.appendChild(el("span", "v9-speed-pop-k", k)); c.appendChild(el("span", "v9-speed-pop-v", v)); grid.appendChild(c); });
    pop.appendChild(grid);
    const notes = [];
    if (entry.deprecated) notes.push("Deprecated");
    if (isRun) {
      const sliceN = fin(src.n), ageLbl = src.b === "5h" ? "0-5h" : (src.b === "7d" ? "5h-7d" : "older");
      const runLbl = sliceN != null && sliceN > 1 ? Math.round(sliceN) + " runs, " + (data.bucket_label ? data.bucket_label + " slice" : "slice") : "Single run";
      notes.push(runLbl + " (" + ageLbl + ") \u00b7 " + (hasSliceCounts ? "slice loops/failed; cohort totals above" : "cohort counts above"));
    }
    if (cohort.is_read_only || cohort.is_ro || cohort.ro_only || src.is_ro) notes.push("Read-only role (limited edit metrics)");
    if (opts.yKey === "survival" && Boolean(data.survival_is_fallback || cohort.survival_is_fallback || src.survival_is_fallback || src.sf)) notes.push("7-day survival uses fallback estimate");
    if (notes.length) pop.appendChild(el("div", "v9-speed-pop-note", notes.join(" \u00b7 ")));
    return pop;
  }
  function mountPopover(hostEl, entry, opts) {
    closePopover(hostEl, false);
    if (!entry) return;
    hostEl._speedActivePopId = entry.id;
    if (hostEl._speedOpts) hostEl._speedOpts.activePopoverId = entry.id;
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
      const ac = new AbortController(); hostEl._speedAc = ac;
      document.addEventListener("pointerdown", (ev) => {
        if (!pop.isConnected) { abortGlobalListeners(hostEl); return; }
        const t = ev.target; if (pop.contains(t) || (t && typeof t.closest === "function" && t.closest("[data-speed-pop-id]"))) return;
        closePopover(hostEl, true);
      }, { signal: ac.signal });
      document.addEventListener("keydown", (ev) => {
        if (!pop.isConnected) { abortGlobalListeners(hostEl); return; }
        if (ev.key === "Escape") closePopover(hostEl, true);
      }, { signal: ac.signal });
    }
  }

  function bindMark(node, entry, hostEl, opts, token) {
    node.setAttribute("data-speed-pop-id", entry.id);
    const open = (ev) => {
      if (ev) ev.stopPropagation();
      const isRing = entry.kind === "effort" || entry.kind === "cohort";
      if (isRing && typeof opts.onRingSolo === "function" && entry.soloTarget && entry.soloTarget !== opts.soloKey && !(ev && (ev.altKey || ev.shiftKey))) {
        opts.onRingSolo(entry.soloTarget); return;
      }
      if (typeof opts.onOpenPopover === "function") opts.onOpenPopover(entry.id, entry);
      if (hostEl._speedRenderToken === token) mountPopover(hostEl, entry, opts);
    };
    node.addEventListener("click", open);
    node.addEventListener("keydown", (ev) => { if (ev.key === "Enter" || ev.key === " ") { ev.preventDefault(); open(ev); } });
  }
  function drawAxesAndGrid(svg, xTicks, yTicks, sx, sy, w, h, xKey, yKey) {
    const gridG = svgEl("g", { class: "v9-speed-grid-layer", "aria-hidden": "true" }), tickG = svgEl("g", { class: "v9-speed-tick-layer", "aria-hidden": "true" });
    const x0 = PAD.left, x1 = w - PAD.right, y0 = PAD.top, y1 = h - PAD.bottom;
    yTicks.forEach((tv) => {
      const py = sy(tv); gridG.appendChild(svgEl("line", { x1: x0, y1: py, x2: x1, y2: py, class: "v9-speed-grid-line" }));
      const lbl = svgEl("text", { x: x0 - 6, y: py, "text-anchor": "end", "dominant-baseline": "central", class: "v9-speed-tick-lbl" });
      lbl.textContent = fmtTick(tv, yKey); tickG.appendChild(lbl);
    });
    xTicks.forEach((tv) => {
      const px = sx(tv); if (px == null || !Number.isFinite(px)) return;
      gridG.appendChild(svgEl("line", { x1: px, y1: y0, x2: px, y2: y1, class: "v9-speed-grid-line" }));
      const lbl = svgEl("text", { x: px, y: y1 + 14, "text-anchor": px > w - 26 ? "end" : (px < PAD.left + 12 ? "start" : "middle"), class: "v9-speed-tick-lbl" });
      lbl.textContent = fmtTick(tv, xKey); tickG.appendChild(lbl);
    });
    gridG.appendChild(svgEl("line", { x1: x0, y1: y0, x2: x0, y2: y1, class: "v9-speed-axis-line" }));
    gridG.appendChild(svgEl("line", { x1: x0, y1: y1, x2: x1, y2: y1, class: "v9-speed-axis-line" }));
    const yCap = svgEl("text", { x: PAD.left, y: 11, "text-anchor": "start", class: "v9-speed-axis-cap" });
    yCap.textContent = optLabel(Y_OPTS, yKey); tickG.appendChild(yCap);
    const xCap = svgEl("text", { x: (PAD.left + w - PAD.right) / 2, y: h - 8, "text-anchor": "middle", class: "v9-speed-axis-cap" });
    xCap.textContent = optLabel(X_OPTS, xKey); tickG.appendChild(xCap);
    svg.appendChild(gridG); svg.appendChild(tickG);
  }
  const clampYPos = (sy, yv, y0, y1) => { const raw = sy(yv); return raw > y1 ? { y: y1, clamped: "low" } : (raw < y0 ? { y: y0, clamped: "high" } : { y: raw, clamped: "" }); };
  function drawWhiskers(g, row, cx, cy, ctx, color, isDim, isDep) {
    const { sx, sy, x0, x1, y0, y1, xKey, yKey, logX } = ctx;
    const wg = svgEl("g", { class: "v9-speed-whisker-grp" + (isDim ? " is-dim" : ""), "aria-hidden": "true" });
    const cX = (v) => Math.max(x0, Math.min(x1, v)), cY = (v) => Math.max(y0, Math.min(y1, v));
    const ln = (xA, yA, xB, yB, op, cls) => { const a = { x1: xA, y1: yA, x2: xB, y2: yB, stroke: color, "stroke-opacity": op, class: cls }; if (isDep && cls === "v9-speed-whisker") a["stroke-dasharray"] = "2 2"; wg.appendChild(svgEl("line", a)); };
    const xi = readIqr(row, xKey), yi = readIqr(row, yKey);
    if (xi && (!logX || (xi[0] > 0 && xi[1] > 0))) {
      const rx0 = sx(xi[0]), rx1 = sx(xi[1]);
      if (rx0 != null && rx1 != null && Number.isFinite(rx0) && Number.isFinite(rx1) && Math.abs(cX(rx1) - cX(rx0)) >= 2) { const lx = cX(rx0), rx = cX(rx1); ln(lx, cy, rx, cy, "0.62", "v9-speed-whisker"); ln(lx, cy - 3, lx, cy + 3, "0.78", "v9-speed-cap"); ln(rx, cy - 3, rx, cy + 3, "0.78", "v9-speed-cap"); }
    }
    if (yi) { const ty = cY(sy(yi[1])), by = cY(sy(yi[0])); if (Math.abs(by - ty) >= 2) { ln(cx, ty, cx, by, "0.62", "v9-speed-whisker"); ln(cx - 3, ty, cx + 3, ty, "0.78", "v9-speed-cap"); ln(cx - 3, by, cx + 3, by, "0.78", "v9-speed-cap"); } }
    g.appendChild(wg);
  }
  function drawEffortRing(parent, item, cx, cy, ctx, meta) {
    if (cx == null || !Number.isFinite(cx) || cy == null || !Number.isFinite(cy)) return;
    const tier = meta.tier || "", ek = meta.ek || "", cohort = meta.cohort || item, ST = getST();
    const col = meta.col || (ek ? resolveColor(ctx.colorOpts, ek, ctx.view, item, cohort) : "var(--text-primary)");
    const soloTarget = ctx.isSplit && tier ? ek + "::" + tier : ek, isDep = Boolean(meta.isDep);
    const isSolo = Boolean(ctx.soloEk && ek === ctx.soloEk && (!ctx.isSplit || !ctx.soloTier || tier === ctx.soloTier));
    const isDim = Boolean(ctx.soloEk && !isSolo), id = meta.id, isSel = Boolean(ctx.opts.activePopoverId && ctx.opts.activePopoverId === id);
    const r = isSolo || isSel ? 8 : 7, label = meta.label || item.label || ek || "Cohort";
    const gAttrs = { class: "v9-speed-ring" + (isDim ? " is-dim" : "") + (isDep ? " is-dep" : "") + (isSolo ? " is-solo" : ""), tabindex: "0", role: "button", "aria-label": label };
    if (isSolo) gAttrs["data-solo"] = "1";
    if (meta.clamped) gAttrs["data-clamped"] = meta.clamped;
    const g = svgEl("g", gAttrs), cAttrs = { cx, cy, r, fill: "var(--bg-surface)", "fill-opacity": "0.94", stroke: col, class: "v9-speed-ring-focus" };
    if (ST?.applyEffortRingStyle) ST.applyEffortRingStyle(cAttrs, tier, isDep);
    else { cAttrs["stroke-width"] = tier === "H" ? "2.4" : (tier === "L" ? "1.45" : "1.6"); if (isDep || tier === "L") cAttrs["stroke-dasharray"] = "2 2"; }
    g.appendChild(svgEl("circle", cAttrs));
    if (tier) { const txt = svgEl("text", { x: cx, y: cy, class: "v9-speed-ring-lbl" }); txt.textContent = tier; g.appendChild(txt); }
    const entry = {
      id, kind: meta.kind, title: label, subline: buildMetaLine(item, cohort, ctx.view, meta.kind, ctx.opts.data),
      item, cohort, x: cx, y: cy, entityKey: soloTarget || ek, soloTarget, color: col, deprecated: isDep, plotW: ctx.w, plotH: ctx.h,
    };
    ctx.entries.set(id, entry); bindMark(g, entry, ctx.hostEl, ctx.opts, ctx.token); parent.appendChild(g);
  }
  const matchesSolo = (ek, tier, ctx) => Boolean(ctx.soloEk && ek === ctx.soloEk && (!ctx.isSplit || !ctx.soloTier || tier === ctx.soloTier));
  function findSoloItem(cohortMap, efforts, view, isSplit, soloEk, soloTier) {
    if (!soloEk) return null;
    if (isSplit && soloTier) return efforts.find((e) => entityKeyOf(e, view, false) === soloEk && e._tier === soloTier) || cohortMap.get(soloEk) || null;
    return cohortMap.get(soloEk) || efforts.find((e) => entityKeyOf(e, view, false) === soloEk) || null;
  }
  function maybeDrawSoloTrend(ringsG, ctx) {
    const ST = getST();
    if (!ctx.soloEk || !ctx.soloItem || !ST?.drawSoloHorizonTrend) return false;
    const cohort = ctx.cohortMap.get(ctx.soloEk) || ctx.soloItem, isDep = isDepObj(ctx.soloItem, cohort);
    const col = resolveColor(ctx.colorOpts, ctx.soloEk, ctx.view, ctx.soloItem, cohort);
    const label = String(ctx.soloItem.label || cohort.label || cohort.name || ctx.soloEk);
    return ST.drawSoloHorizonTrend(svgEl, ringsG, ctx.soloItem, Object.assign({}, ctx, { ek: ctx.soloEk, col, isDep, label, bindMark }));
  }
  function makeDotNode(attrs, tier, isSplit, opBase, col, isDep, isDim) {
    const ST = getST();
    if (ST?.renderDifficultyDot) return ST.renderDifficultyDot(svgEl, attrs, tier, isSplit, opBase, col, isDep, isDim);
    const is5h = attrs["data-bucket"] === "5h", a = Object.assign({}, attrs, {
      fill: col, "fill-opacity": isDim ? "0.06" : opBase, stroke: isDep ? col : "var(--bg-surface)",
      "stroke-width": isDep ? (isDim ? "0.6" : "1") : (is5h && !isDim ? "0.6" : "0"),
    });
    if (isDep) a["stroke-dasharray"] = "2 2";
    return svgEl("circle", a);
  }
  function renderScatterMarks(marksG, ctx) {
    const { runs, cohortMap, efforts, xKey, yKey, view, soloEk, isSplit, colorOpts, opts, hostEl, token, sx, sy, x0, x1, y0, y1, w, h, entries } = ctx;
    const dotsG = svgEl("g", { class: "v9-speed-dots-layer" }), ringsG = svgEl("g", { class: "v9-speed-rings-layer" });
    const orderedRuns = soloEk ? runs.slice().sort((a, b) => Number(matchesSolo(entityKeyOf(a, view, true), normTier(a.e ?? a.effort), ctx)) - Number(matchesSolo(entityKeyOf(b, view, true), normTier(b.e ?? b.effort), ctx))) : runs;
    orderedRuns.forEach((run, idx) => {
      const xv = readMetric(run, xKey), yv = readMetric(run, yKey);
      if (xv == null || yv == null) return;
      const ek = entityKeyOf(run, view, true), tier = normTier(run.e ?? run.effort), cohort = cohortMap.get(ek) || null;
      const isDep = isDepObj(run, cohort), col = resolveColor(colorOpts, ek, view, run, cohort);
      const isDim = Boolean(soloEk && !matchesSolo(ek, tier, ctx)), opBase = recencyOpOf(run.b);
      const cx = sx(xv); if (cx == null || !Number.isFinite(cx)) return;
      const cyInfo = clampYPos(sy, yv, y0, y1);
      if (isDim && (cx < x0 || cx > x1 || cyInfo.clamped)) return;
      const title = String(cohort?.label || cohort?.name || ek || "Run"), runN = fin(run.n);
      const attrs = {
        cx, cy: cyInfo.y, r: run.b === "5h" ? "3.8" : "3.2", "data-bucket": run.b || "",
        class: "v9-speed-dot" + (isDim ? " is-dim" : "") + (isDep ? " is-dep" : ""),
        tabindex: "0", role: "button", "aria-label": title + (runN != null && runN > 1 ? " " + Math.round(runN) + "-run slice" : " run"),
      };
      if (cyInfo.clamped) attrs["data-clamped"] = cyInfo.clamped;
      const dot = makeDotNode(attrs, tier, isSplit, opBase, col, isDep, isDim), id = "run:" + (run.id != null ? String(run.id) : String(idx));
      const entry = { id, kind: "run", title, subline: buildMetaLine(run, cohort, view, "run", opts.data), item: run, cohort: cohort || {}, x: cx, y: cyInfo.y, entityKey: ek, color: col, deprecated: isDep, plotW: w, plotH: h };
      entries.set(id, entry); bindMark(dot, entry, hostEl, opts, token); dotsG.appendChild(dot);
    });
    if (!maybeDrawSoloTrend(ringsG, ctx)) {
      const list = soloEk ? efforts.filter((e) => matchesSolo(entityKeyOf(e, view, false), e._tier, ctx)) : efforts;
      list.forEach((eff) => {
        const xv = readMetric(eff, xKey), yv = readCohortY(eff, yKey);
        if (xv == null || yv == null) return;
        const cx = sx(xv); if (cx == null || !Number.isFinite(cx)) return;
        const ek = entityKeyOf(eff, view, false), cohort = cohortMap.get(ek) || eff, isDep = isDepObj(eff, cohort);
        const col = ek ? resolveColor(colorOpts, ek, view, eff, cohort) : "var(--text-primary)", tier = eff._tier;
        const tierLbl = (EFFORT_LABELS[tier] || tier) + " Effort Median", cyInfo = clampYPos(sy, yv, y0, y1);
        drawEffortRing(ringsG, eff, cx, cyInfo.y, ctx, { id: "effort:" + view + ":" + (ek || "all") + ":" + tier, kind: "effort", tier, ek, cohort, col, isDep, label: eff.label ? eff.label + " \u00b7 " + tierLbl : tierLbl, clamped: cyInfo.clamped });
      });
    }
    marksG.appendChild(dotsG); marksG.appendChild(ringsG);
  }
  function renderMarks(marksG, ctx) {
    if (ctx.overlay === "scatter") { renderScatterMarks(marksG, ctx); return; }
    const { overlay, cohorts, xKey, yKey, view, soloEk, colorOpts, sx, sy, y0, y1 } = ctx;
    const whiskersG = overlay === "spread" ? svgEl("g", { class: "v9-speed-whiskers-layer", "aria-hidden": "true" }) : null;
    const ringsG = svgEl("g", { class: "v9-speed-rings-layer" }), trendDrawn = maybeDrawSoloTrend(ringsG, ctx);
    const list = soloEk ? cohorts.filter((row) => entityKeyOf(row, view, false) === soloEk) : cohorts;
    list.forEach((row) => {
      const xv = readMetric(row, xKey), yv = readCohortY(row, yKey);
      if (xv == null || yv == null) return;
      const cx = sx(xv); if (cx == null || !Number.isFinite(cx)) return;
      const ek = entityKeyOf(row, view, false), isDep = isDepObj(row, null), col = resolveColor(colorOpts, ek, view, row, row);
      const cyInfo = clampYPos(sy, yv, y0, y1), tier = normTier(row.effort ?? row.effort_tier ?? row.effort_badge ?? row.tier);
      if (whiskersG) drawWhiskers(whiskersG, row, cx, cyInfo.y, ctx, col, false, isDep);
      if (!trendDrawn) drawEffortRing(ringsG, row, cx, cyInfo.y, ctx, { id: "cohort:" + ek, kind: "cohort", tier, ek, cohort: row, col, isDep, label: String(row.label || row.name || ek), clamped: cyInfo.clamped });
    });
    if (whiskersG) marksG.appendChild(whiskersG);
    marksG.appendChild(ringsG);
  }
  const filterYDomain = (yPts, isPct) => (isPct ? yPts.map((p) => p.v) : yPts.filter((p) => Number.isFinite(p.v)).map((p) => p.v));
  function collectDomain(overlay, runs, cohorts, _cohortMap, efforts, view, xKey, yKey, soloCtx) {
    const logX = isLogTok(xKey), okX = (v) => v != null && Number.isFinite(v) && (!logX || v > 0), xs = [], yPts = [];
    const push = (o, yReader) => { const xv = readMetric(o, xKey), yv = yReader(o, yKey); if (okX(xv) && yv != null) { xs.push(xv); yPts.push({ v: yv }); } };
    const fill = (rList, cList, eList) => {
      if (overlay === "scatter") { rList.forEach((r) => push(r, readMetric)); eList.forEach((e) => push(e, readCohortY)); }
      else cList.forEach((c) => {
        push(c, readCohortY);
        if (overlay === "spread") {
          const xi = readIqr(c, xKey), yi = readIqr(c, yKey);
          if (xi && okX(xi[0]) && okX(xi[1])) xs.push(xi[0], xi[1]);
          if (yi) yPts.push({ v: yi[0] }, { v: yi[1] });
        }
      });
    };
    if (soloCtx && soloCtx.soloEk) {
      fill(runs.filter((r) => matchesSolo(entityKeyOf(r, view, true), normTier(r.e ?? r.effort), soloCtx)), cohorts.filter((c) => entityKeyOf(c, view, false) === soloCtx.soloEk), efforts.filter((e) => matchesSolo(entityKeyOf(e, view, false), e._tier, soloCtx)));
      if (soloCtx.trendStops.length) soloCtx.trendStops.forEach((s) => { if (okX(s.x)) { xs.push(s.x); yPts.push({ v: s.y }); } });
      if (!xs.length || !yPts.length) fill(runs, cohorts, efforts);
    } else fill(runs, cohorts, efforts);
    return { xs, ys: filterYDomain(yPts, isPctKey(yKey)) };
  }
  function ensureResizeObserver(hostEl) {
    if (hostEl._speedRo || typeof ResizeObserver !== "function") return;
    hostEl._speedRo = new ResizeObserver(() => {
      const nextW = Math.round(hostEl.clientWidth || 0);
      if (nextW >= 120 && Math.abs(nextW - (hostEl._speedLastW || 0)) >= 2 && hostEl._speedOpts) renderPlot(hostEl, hostEl._speedOpts);
    });
    hostEl._speedRo.observe(hostEl);
  }
  function prepareViewData(data, view, o) {
    const rawC = view === "models" ? data.by_model : (view === "projects" ? data.by_project : (view === "sessions" ? data.by_session : data.by_role));
    const rawR = view === "models" && Array.isArray(data.model_runs) ? data.model_runs : (view === "projects" && Array.isArray(data.project_runs) ? data.project_runs : (view === "sessions" && Array.isArray(data.session_runs) ? data.session_runs : data.runs));
    let cohorts = Array.isArray(rawC) ? rawC : [], runs = Array.isArray(rawR) ? rawR : [], efforts = normalizeEfforts(data, view), projectRankMap = null;
    if (view === "projects") {
      if (Array.isArray(o.plotCohortKeys) && o.plotCohortKeys.length) {
        const allow = new Set(o.plotCohortKeys.map(String));
        cohorts = cohorts.filter((c) => allow.has(entityKeyOf(c, view, false))); runs = runs.filter((r) => allow.has(entityKeyOf(r, view, true))); efforts = efforts.filter((e) => allow.has(entityKeyOf(e, view, false)));
      }
      const ranked = V9.ProjectPalette?.rankProjects?.(o.bundle || data, cohorts);
      projectRankMap = ranked instanceof Map ? ranked : new Map();
      if (!(ranked instanceof Map) && ranked && typeof ranked === "object" && !Array.isArray(ranked)) {
        const rKs = Object.keys(ranked); if (rKs.length && rKs.every((k) => fin(ranked[k]) != null)) rKs.forEach((k) => projectRankMap.set(k, Number(ranked[k])));
      }
      if (!projectRankMap.size) {
        const keys = Array.isArray(ranked) && ranked.length ? ranked.map((x) => (typeof x === "string" ? x : entityKeyOf(x, view, false))) : cohorts.slice().sort((a, b) => (Number(b?.last_updated_ts || 0) - Number(a?.last_updated_ts || 0)) || ((runsOf(b) || 0) - (runsOf(a) || 0))).map((c) => entityKeyOf(c, view, false));
        keys.forEach((k, i) => { if (k && !projectRankMap.has(k)) projectRankMap.set(k, i); });
      }
    } else if (view === "sessions") {
      projectRankMap = new Map();
      cohorts.slice().sort((a, b) => (runsOf(b) || 0) - (runsOf(a) || 0)).forEach((c, i) => { const k = entityKeyOf(c, view, false); if (k && !projectRankMap.has(k)) projectRankMap.set(k, i); });
    }
    return { cohorts, cohortMap: new Map(cohorts.map((c) => [entityKeyOf(c, view, false), c])), runs, efforts, projectRankMap };
  }
  function renderPlot(hostEl, opts) {
    if (!hostEl) return;
    const o = opts || {}, token = (hostEl._speedRenderToken || 0) + 1, ST = getST();
    hostEl._speedOpts = o; hostEl._speedRenderToken = token; abortGlobalListeners(hostEl);
    const data = o.data || {}, view = VALID_VIEWS.has(o.view) ? o.view : "subagents";
    const overlay = o.overlay === "spread" || o.overlay === "off" ? o.overlay : "scatter", isSplit = o.difficulty === "split";
    const xKey = o.xKey || "sps", yKey = o.yKey || "clean", soloKey = o.soloKey ? String(o.soloKey) : "";
    const { entityKey: soloEk, tier: soloTier } = parseSolo(soloKey);
    const { cohorts, cohortMap, runs, efforts, projectRankMap } = prepareViewData(data, view, o);
    const colorOpts = projectRankMap || view === "projects" ? Object.assign({}, o, projectRankMap ? { projectRankMap } : null, view === "projects" ? { _cohorts: cohorts } : null) : o;
    const soloItem = findSoloItem(cohortMap, efforts, view, isSplit, soloEk, soloTier);
    const trendStops = soloItem && ST?.buildTrendStops ? ST.buildTrendStops(soloItem, xKey, yKey, o.bundle || data) : [];
    const rawW = hostEl.clientWidth || (hostEl.getBoundingClientRect && hostEl.getBoundingClientRect().width) || 740;
    const w = Math.max(300, Math.round(rawW)), h = w < 520 ? 250 : 300; hostEl._speedLastW = Math.round(rawW || w);
    clearEl(hostEl);
    const { xs, ys } = collectDomain(overlay, runs, cohorts, cohortMap, efforts, view, xKey, yKey, { soloEk, soloTier, isSplit, trendStops });
    if (!xs.length || !ys.length) hostEl.appendChild(el("div", "v9-speed-empty", "No plottable runs for the selected axes."));
    else {
      const SL = getSL(), logX = isLogTok(xKey), logDom = logX && SL?.computeLogDomain ? SL.computeLogDomain(xs) : null;
      const isCacheTok = Boolean(SL?.isCacheTokView?.(xKey, yKey, o.preset));
      const xTicks = logDom ? logDom.ticks : computeNiceTicks(xs, false, xKey), yTicks = computeNiceTicks(ys, isPctKey(yKey), yKey);
      const xMin = xTicks[0], xMax = Math.max(xTicks[xTicks.length - 1], xMin + 1e-6), yMin = yTicks[0], yMax = Math.max(yTicks[yTicks.length - 1], yMin + 1e-6);
      const x0 = PAD.left, x1 = w - PAD.right, y0 = PAD.top, y1 = h - PAD.bottom;
      const sx = logDom ? (v) => logDom.sx(v, x0, x1) : (v) => x0 + ((v - xMin) / (xMax - xMin)) * (x1 - x0), sy = (v) => y0 + (1 - (v - yMin) / (yMax - yMin)) * (y1 - y0);
      const svg = svgEl("svg", { class: "v9-speed-svg", viewBox: "0 0 " + w + " " + h, width: w, height: h, role: "img", "aria-label": "Efficiency Map: " + optLabel(Y_OPTS, yKey) + " versus " + optLabel(X_OPTS, xKey) + " scatter plot" });
      drawAxesAndGrid(svg, xTicks, yTicks, sx, sy, w, h, xKey, yKey);
      if (isCacheTok && o.showContours !== false && logDom && SL?.renderEqualBurnContours) SL.renderEqualBurnContours(svg, { x0, x1, y0, y1, loTok: logDom.lo, hiTok: logDom.hi, sx, sy, svgCreate: svgEl });
      const marksG = svgEl("g", { class: "v9-speed-marks-layer" }), entries = new Map();
      renderMarks(marksG, { overlay, runs, cohorts, cohortMap, efforts, xKey, yKey, view, soloKey, soloEk, soloTier, soloItem, isSplit, colorOpts, opts: o, hostEl, token, sx, sy, x0, x1, y0, y1, w, h, entries, logX });
      svg.appendChild(marksG); hostEl.appendChild(svg);
      if (o.activePopoverId && entries.has(o.activePopoverId)) mountPopover(hostEl, entries.get(o.activePopoverId), o);
    }
    ensureResizeObserver(hostEl);
  }
  function dispose(hostEl) { if (!hostEl) return; if (hostEl._speedRo) { try { hostEl._speedRo.disconnect(); } catch (_err) {} hostEl._speedRo = null; } closePopover(hostEl, false); hostEl._speedOpts = null; }
  V9.SpeedPlot = { renderPlot, closePopover: (hostEl) => closePopover(hostEl, false), dispose };
})(typeof window !== "undefined" ? window : globalThis);
