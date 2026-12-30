/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 -- Run Cost Map Card */
(() => {
  "use strict";
  const root = typeof window !== "undefined" ? window : globalThis;
  const V9 = (root.AgyV9 = root.AgyV9 || root.V9 || {});
  if (!root.V9) root.V9 = V9;

  const STORAGE_KEY = "agy_v9_billing_scatter", CONTOURS_KEY = "v9_bill_scatter_contours";
  const VALID_VIEWS = new Set(["models", "subagents", "projects"]), VALID_OVERLAYS = new Set(["scatter", "off"]);
  const VALID_DIFFS = new Set(["combined", "split"]), VALID_PRESETS = new Set(["cost_tokens", "cache_cost"]);
  const DEPRECATED_KEYS = new Set(["argon", "flash_3_8", "gpt_oss_120b"]), EFF_ORDER = Object.freeze({ H: 0, M: 1, L: 2 });
  const VIEW_META = Object.freeze({
    models: { unit1: "model", unitN: "models", col1: "Model", attr1: "model", empty: "No model cost data in this window." },
    subagents: { unit1: "role", unitN: "roles", col1: "Role", attr1: "role", empty: "No subagent cost data in this window." },
    projects: { unit1: "project", unitN: "projects", col1: "Project", attr1: "project", empty: "No project cost data in this window." },
    sessions: { unit1: "session", unitN: "sessions", col1: "Session", attr1: "session", empty: "No session cost data in this window." },
  });
  const PRESETS = Object.freeze([
    { id: "cost_tokens", label: "Cost vs. Tokens", xKey: "tokens", yKey: "cost_usd", highlightCol: "eff_usd_per_1m" },
    { id: "cache_cost", label: "Cache Rate vs. Cost", xKey: "cost_usd", yKey: "cache", highlightCol: "cache_pct" },
  ]);
  const PRESET_MAP = Object.freeze(Object.fromEntries(PRESETS.map((p) => [p.id, p])));
  const ESC_MAP = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" };
  const VALID_COL_RE = /^(#[0-9a-fA-F]{3,8}|var\(--[a-zA-Z0-9_-]+(?:\s*,\s*(?:#[0-9a-fA-F]{3,8}|var\(--[a-zA-Z0-9_-]+\)|rgba?\([0-9.,\s%]+\)|hsla?\([0-9.,\s%]+\)))?\)|rgba?\([0-9.,\s%]+\)|hsla?\([0-9.,\s%]+\))$/;
  const CARET_5H_SVG = '<svg width="8" height="6" viewBox="0 0 8 6" aria-hidden="true"><path d="M4 5.5L0.5 0.5H7.5L4 5.5Z" fill="currentColor"/></svg>';
  const CARET_7D_SVG = '<svg width="8" height="6" viewBox="0 0 8 6" aria-hidden="true"><path d="M4 0.7L7.3 5.3H0.7L4 0.7Z" fill="var(--bg-surface)" stroke="currentColor" stroke-width="1.2" stroke-linejoin="round"/></svg>';

  const esc = (s) => (typeof V9.escHtml === "function" ? V9.escHtml(s) : String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ESC_MAP[c]));
  const safeCol = (c) => (typeof c === "string" && VALID_COL_RE.test(c.trim()) ? c.trim() : "var(--accent-primary)");
  const finOrNull = (v) => (v != null && v !== "" && typeof v !== "boolean" && Number.isFinite(Number(v)) ? Number(v) : null);
  const fmtNum = (v) => (typeof V9.fmtNum === "function" ? V9.fmtNum(v) : String(Math.round(Number(v || 0))));
  const fmtInt = (n) => Math.round(Number(n || 0)).toLocaleString("en-US");
  const normKey = (v) => String(v == null ? "" : v).trim().toLowerCase().replace(/[\s.-]+/g, "_");
  const baseKeyOf = (v) => String(v == null ? "" : v).split("::")[0];
  const resolveData = (b) => (b && typeof b === "object" ? (b.billing_scatter || b.speed_first_pass || null) : null);
  const getPreset = (id) => PRESET_MAP[id] || PRESETS[0], isCacheAvailable = (data) => !(data && data.has_cache_data === false);

  function fmtTok(v) {
    const n = finOrNull(v);
    if (n == null) return "\u2014";
    if (typeof V9.SpeedLog?.fmtTokCompact === "function") return V9.SpeedLog.fmtTokCompact(n);
    if (typeof V9.fmtTok === "function") return V9.fmtTok(n);
    const a = Math.abs(n);
    return a >= 1e6 ? `${(n / 1e6).toFixed(1).replace(/\.0$/, "")}M` : (a >= 1e3 ? `${(n / 1e3).toFixed(1).replace(/\.0$/, "")}k` : String(Math.round(n)));
  }
  function fmtUsd(v) {
    const n = finOrNull(v);
    if (n == null) return "\u2014";
    if (typeof V9.BillingMath?.formatUsd === "function") return V9.BillingMath.formatUsd(n);
    const style = String(V9.state?.usdStyle || "auto").trim().toLowerCase();
    if (typeof V9.BillingMath?.fmtBillingUsd === "function" && (Math.abs(n) === 0 || Math.abs(n) >= 0.01 || style === "cents")) return V9.BillingMath.fmtBillingUsd(n);
    if (typeof V9.SpeedLog?.fmtUsdCompact === "function") return V9.SpeedLog.fmtUsdCompact(n);
    const a = Math.abs(n), sign = n < 0 ? "-" : "";
    if (a === 0) return "$0";
    if (a < 0.0001) return `${n < 0 ? "-<" : "<"}$0.0001`;
    return `${sign}$${a < 0.01 ? a.toFixed(4) : (a < 1 ? a.toFixed(3) : (a < 100 ? a.toFixed(2) : (a >= 1000 ? Math.round(a).toLocaleString("en-US") : a.toFixed(1).replace(/\.0$/, ""))))}`;
  }
  const fmtRate = (v) => { const n = finOrNull(v); return n == null || n < 0 ? "\u2014" : (typeof V9.SpeedLog?.fmtRatePer1m === "function" ? V9.SpeedLog.fmtRatePer1m(n) : `$${n.toFixed(2)}/1M`); };

  const defaultState = () => ({ view: "models", overlay: "scatter", preset: "cost_tokens", difficulty: "combined", showRetiredModels: true, showDeprecated: true, showContours: true, soloKey: "", popoverId: "" });
  const parseBoolFlag = (v) => !(v === false || v === 0 || (typeof v === "string" && ["0", "false"].includes(v.trim().toLowerCase())));
  function sanitizeState(raw, ignoreLegacyDep) {
    const d = defaultState();
    if (!raw || typeof raw !== "object") return d;
    const showRetired = typeof raw.showRetiredModels === "boolean" ? raw.showRetiredModels : (!ignoreLegacyDep && typeof raw.showDeprecated === "boolean" ? raw.showDeprecated : d.showRetiredModels);
    return {
      view: VALID_VIEWS.has(raw.view) ? raw.view : d.view, overlay: VALID_OVERLAYS.has(raw.overlay) ? raw.overlay : d.overlay,
      preset: VALID_PRESETS.has(raw.preset) ? raw.preset : d.preset, difficulty: VALID_DIFFS.has(raw.difficulty) ? raw.difficulty : d.difficulty,
      showRetiredModels: showRetired, showDeprecated: showRetired, showContours: parseBoolFlag(raw.showContours),
      soloKey: typeof raw.soloKey === "string" ? raw.soloKey : "", popoverId: typeof raw.popoverId === "string" ? raw.popoverId : "",
    };
  }
  function persistRawState(st) {
    try { if (typeof localStorage === "undefined") return; const { view, overlay, preset, difficulty, showDeprecated, showContours } = st; localStorage.setItem(STORAGE_KEY, JSON.stringify({ view, overlay, preset, difficulty, showRetiredModels: showDeprecated, showDeprecated, showContours })); localStorage.setItem(CONTOURS_KEY, showContours ? "1" : "0"); } catch (_err) {}
  }
  function loadState() {
    let base = defaultState(), cRaw = null, migrated = false;
    try { const raw = typeof localStorage !== "undefined" ? localStorage.getItem(STORAGE_KEY) : null; if (raw) { const p = JSON.parse(raw); if (p && typeof p === "object" && ((p.preset !== undefined && !VALID_PRESETS.has(p.preset)) || p.showRetiredModels === undefined)) migrated = true; base = sanitizeState(p, true); } } catch (_err) {}
    try { cRaw = typeof localStorage !== "undefined" ? localStorage.getItem(CONTOURS_KEY) : null; } catch (_err) {}
    const next = Object.assign(base, cRaw != null ? { showContours: parseBoolFlag(cRaw) } : null, { soloKey: "", popoverId: "" });
    if (migrated) persistRawState(next);
    return next;
  }

  const emptyDepCtx = () => ({ depCount: 0, depKeys: new Set(), depIndexMap: new Map(), isDepKey: (k) => DEPRECATED_KEYS.has(normKey(k)) });
  let state = loadState(), lastBundle = null, lastActions = null, otherRolesExpanded = false, lastPlotCtx = null, pendingBillingRef = null;
  let activeDepCtx = emptyDepCtx(), activeDepRoleMap = new Map(), activeEntityColorMap = new Map(), activeProjectRows = [];
  const localSortMap = { bill_scatter_models: { key: "cost_usd", dir: "desc" }, bill_scatter_subagents: { key: "cost_usd", dir: "desc" }, bill_scatter_projects: { key: "cost_usd", dir: "desc" }, bill_scatter_sessions: { key: "cost_usd", dir: "desc" } };

  const getEffectivePreset = (data) => (state.preset === "cache_cost" && !isCacheAvailable(data !== undefined ? data : resolveData(lastBundle)) ? "cost_tokens" : state.preset);
  const getState = () => Object.assign({}, state, { effectivePreset: getEffectivePreset(resolveData(lastBundle)) });
  function updateState(patch, skipPersist) {
    if (!patch || typeof patch !== "object") return state;
    const merged = Object.assign({}, state, patch);
    if (typeof patch.showRetiredModels === "boolean") merged.showDeprecated = patch.showRetiredModels;
    else if (typeof patch.showDeprecated === "boolean") merged.showRetiredModels = patch.showDeprecated;
    state = sanitizeState(merged, false); if (!skipPersist) persistRawState(state); return state;
  }
  function isBillingViewActive() {
    const st = V9.state, av = st && (st.activeView || st.cockpitView);
    const el = typeof document !== "undefined" && document.getElementById ? document.getElementById("v9BillingView") : null;
    if (el) return !el.classList?.contains?.("hidden") && (!st?.activeView || st.activeView === "billing");
    return av === "billing";
  }
  function resolveBillingSlice(data, bundle) {
    const slices = (data && typeof data.cohortSlices === "object" && data.cohortSlices) || (bundle?.speed_first_pass?.cohortSlices && typeof bundle.speed_first_pass.cohortSlices === "object" ? bundle.speed_first_pass.cohortSlices : null);
    return slices ? (slices.billing || null) : null;
  }
  function applyBillingSlice(data, bundle) {
    const slice = resolveBillingSlice(data, bundle);
    if (!slice) return data;
    if (Array.isArray(slice)) return Object.assign({}, data, { scatter_runs: slice, scatter_deferred: false });
    return typeof slice === "object" ? Object.assign({}, data, slice, { scatter_deferred: false }) : data;
  }
  function needsBillingHydration(data, bundle) {
    if (!data || typeof data !== "object" || data.has_cost_data === false) return false;
    if (resolveBillingSlice(data, bundle)) return false;
    if (data.cohortSlices && typeof data.cohortSlices === "object") return true;
    return data.scatter_deferred === true && (!Array.isArray(data.scatter_runs) || data.scatter_runs.length === 0);
  }
  function syncLoadingPill(cardEl, text) {
    const sub = cardEl?.querySelector ? cardEl.querySelector("#v9BillingScatterSub") : (typeof document !== "undefined" ? document.getElementById("v9BillingScatterSub") : null);
    if (!sub) return;
    const prev = sub.querySelector?.(".v9-scatter-loading-pill");
    if (!text) { if (prev) prev.remove(); return; }
    if (prev) { prev.textContent = text; return; }
    if (typeof document === "undefined" || !document.createElement) return;
    const pill = document.createElement("span");
    pill.className = "v9-warm-pill v9-scatter-loading-pill";
    pill.setAttribute("role", "status"); pill.setAttribute("aria-live", "polite");
    pill.textContent = text;
    sub.appendChild(document.createTextNode(" ")); sub.appendChild(pill);
  }
  function requestBillingHydration(cardEl, rawData) {
    if (!rawData || pendingBillingRef === rawData || typeof V9.hydrateScatterCohort !== "function") return;
    let res;
    try { res = V9.hydrateScatterCohort("billing"); } catch (_err) { syncLoadingPill(cardEl, ""); return; }
    if (res && typeof res.then === "function") {
      pendingBillingRef = rawData;
      res.then(() => { if (pendingBillingRef === rawData) pendingBillingRef = null; }, () => { if (pendingBillingRef === rawData) { pendingBillingRef = null; syncLoadingPill(getCardEl() || cardEl, ""); } });
    }
  }

  const isDepFlag = (o) => Boolean(o && (o.deprecated || o.is_deprecated || o.is_sunset || o.is_retired || o.dep));
  const hasExplicitDepField = (o) => Boolean(o && typeof o === "object" && (o.deprecated !== undefined || o.is_deprecated !== undefined || o.is_sunset !== undefined || o.is_retired !== undefined));
  function buildDepContext(data) {
    const models = Array.isArray(data && data.by_model) ? data.by_model : [], hasField = models.some(hasExplicitDepField), depKeys = new Set(), activeOverride = new Set(), depIndexMap = new Map();
    let depCount = 0;
    models.forEach((m) => {
      const mk = normKey(m && (m.key ?? m.model_key ?? m.id ?? m.m));
      if (hasExplicitDepField(m) ? isDepFlag(m) : DEPRECATED_KEYS.has(mk)) { if (mk && !depKeys.has(mk)) { depIndexMap.set(mk, depIndexMap.size); depKeys.add(mk); depCount += 1; } else if (!mk) depCount += 1; }
      else if (mk && hasExplicitDepField(m)) activeOverride.add(mk);
    });
    const isDepKey = (k) => { const nk = normKey(k); return nk ? (depKeys.has(nk) || (!activeOverride.has(nk) && !hasField && DEPRECATED_KEYS.has(nk))) : false; };
    return { depCount, depKeys, depIndexMap, isDepKey };
  }
  function buildDepRoleMap(data) { const map = new Map(); (Array.isArray(data && data.by_role) ? data.by_role : []).forEach((r) => { const rk = isDepFlag(r) ? normKey(r && (r.key ?? r.role ?? r.id ?? r.r)) : ""; if (rk && !map.has(rk)) map.set(rk, map.size); }); return map; }
  const isDepCohort = (obj, view, depCtx) => (!obj || typeof obj !== "object" ? false : (hasExplicitDepField(obj) ? isDepFlag(obj) : (view === "models" ? (isDepFlag(obj) || depCtx.isDepKey(obj.key ?? obj.model_key ?? obj.id ?? obj.m)) : isDepFlag(obj))));
  const isDepRun = (run, depCtx, depRoleMap, incRole = true) => Boolean(run && typeof run === "object" && (run.dep || isDepFlag(run) || ((run.m ?? run.model_key ?? run.model) && depCtx.isDepKey(run.m ?? run.model_key ?? run.model)) || (incRole && depRoleMap.has(normKey(run.r ?? run.role)))));
  function filterEffortList(src, view, depCtx, depRoleMap) {
    if (!src) return src;
    const keep = (it) => {
      if (!it || typeof it !== "object") return true;
      if (isDepFlag(it)) return false;
      const mk = view === "models" ? (it.key ?? it.model_key ?? it.model ?? it.m) : (it.model_key ?? it.m);
      return !(mk && depCtx.isDepKey(mk)) && !(view === "subagents" && depRoleMap.has(normKey(it.key ?? it.role ?? it.r)));
    };
    if (Array.isArray(src)) return src.filter(keep);
    if (typeof src !== "object") return src;
    const out = {};
    Object.keys(src).forEach((k) => { if (keep(src[k]) && !(view === "models" ? depCtx.isDepKey(k) : depRoleMap.has(normKey(k)))) out[k] = src[k]; });
    return out;
  }
  function buildPlotData(data, depCtx, depRoleMap, effView) {
    if (!data || state.showDeprecated || (effView && effView !== "models")) return data;
    const em = data.effort_medians && typeof data.effort_medians === "object"
      ? Object.assign({}, data.effort_medians, { models: filterEffortList(data.effort_medians.models, "models", depCtx, depRoleMap) })
      : data.effort_medians;
    const next = Object.assign({}, data, {
      by_model: (Array.isArray(data.by_model) ? data.by_model : []).filter((m) => !isDepCohort(m, "models", depCtx)),
      runs: (Array.isArray(data.runs) ? data.runs : []).filter((r) => !isDepRun(r, depCtx, depRoleMap, false)),
      effort_medians: em,
    });
    if (Array.isArray(data.model_runs)) next.model_runs = data.model_runs.filter((r) => !isDepRun(r, depCtx, depRoleMap, false));
    next._hideDepCtx = { isDepKey: depCtx.isDepKey, depRoleMap: null, includeDepRole: false };
    return next;
  }

  function buildSessionColorMap(rows, effView) {
    const map = new Map();
    if (effView !== "sessions") return map;
    rows.forEach((r, idx) => { const slot = r.color_slot != null && Number.isFinite(Number(r.color_slot)) ? Math.trunc(Number(r.color_slot)) : idx; map.set(r.key, typeof V9.getSeriesColor === "function" ? V9.getSeriesColor(slot) : "var(--accent-primary)"); });
    return map;
  }
  function getColor(key, view, item) {
    const bk = baseKeyOf(key), v = view === "sessions" || VALID_VIEWS.has(view) ? view : state.view, nk = normKey(bk), itemDep = isDepFlag(item);
    if (v === "projects") return V9.ProjectPalette?.resolveProjectColor ? V9.ProjectPalette.resolveProjectColor(lastBundle, bk, { row: item, extraRows: activeProjectRows }) : (V9.UiShared?.resolveProjectColor ? V9.UiShared.resolveProjectColor(lastBundle, bk, item) : "var(--v9-sunset-muted, var(--text-muted))");
    if (v === "sessions") return activeEntityColorMap.get(bk) || (typeof V9.getSeriesColor === "function" ? V9.getSeriesColor(item?.color_slot ?? 0) : "var(--accent-primary)");
    if (v === "models" ? (itemDep || activeDepCtx.isDepKey(bk)) : (itemDep || activeDepRoleMap.has(nk))) {
      const idxKey = v === "subagents" && itemDep && item && item.m ? normKey(item.m) : nk;
      const map = activeDepCtx.depIndexMap.has(idxKey) ? activeDepCtx.depIndexMap : activeDepRoleMap;
      return `var(--v9-dep-${(map.has(idxKey) ? map.get(idxKey) : 0) % 4}, var(--text-muted))`;
    }
    if (v === "models") return typeof V9.getModelColor === "function" ? V9.getModelColor(bk) : "var(--accent-primary)";
    return typeof V9.getRolePoolColor === "function" ? V9.getRolePoolColor(bk) : "var(--accent-primary)";
  }
  function normEffort(raw) {
    const s = String(raw == null ? "" : raw).trim().toLowerCase();
    return !s ? "" : (s === "l" || s === "low" ? "L" : (s === "m" || s === "med" || s === "medium" ? "M" : (s === "h" || s === "high" || s === "xhigh" || s === "xh" ? "H" : s.slice(0, 1).toUpperCase())));
  }
  function countEffortTiers(data, effView, depCtx, depRoleMap) {
    const view = effView || (state.view === "projects" && lastBundle?.project_scope ? "sessions" : state.view);
    let src = data && data.effort_medians && data.effort_medians[view];
    if (!src) return 0;
    if (!state.showDeprecated && view === "models") src = filterEffortList(src, view, depCtx || buildDepContext(data), depRoleMap || buildDepRoleMap(data));
    const list = Array.isArray(src) ? src : (typeof src === "object" ? Object.keys(src).map((k) => (src[k] && typeof src[k] === "object" ? Object.assign({ effort: k }, src[k]) : null)) : []);
    const tiers = new Set();
    list.forEach((it) => { if (it && typeof it === "object") { const eff = normEffort(it.effort ?? it.effort_tier ?? it.tier); if (eff in EFF_ORDER && (Number(it.runs || 0) || 0) > 0) tiers.add(eff); } });
    return tiers.size;
  }

  function normalizeRow(raw, effView, depCtx, keyOverride) {
    const r = raw && typeof raw === "object" ? raw : {}, entityKey = String(r.key ?? r.project_id ?? r.conversation_id ?? r.role ?? r.model_key ?? r.id ?? "").trim();
    const eff = normEffort(r.effort ?? r.effort_tier ?? r.effort_badge ?? r.tier);
    const rawLbl = effView === "subagents"
      ? (V9.SubagentShared?.formatRoleTitle?.(r.label || entityKey) || r.label || r.role_label || entityKey)
      : (r.label || r.role_label || r.model_label || r.project_name || (effView === "models" && V9.UiShared?.normalizeModelLabel ? V9.UiShared.normalizeModelLabel(r) : "") || entityKey);
    const runs = Math.max(0, Number(r.runs || 0) || 0), costUsd = finOrNull(r.cost_usd ?? r.api_cost_usd);
    const avgCost = finOrNull(r.avg_cost_usd ?? r.median_cost_usd ?? r.cost_per_run) ?? (runs > 0 && costUsd != null ? costUsd / runs : null);
    const tpr = finOrNull(r.tokens_per_run ?? r.median_tokens), totalTokens = finOrNull(r.total_tokens ?? r.tokens) ?? (tpr != null ? tpr * runs : null);
    const effRate = finOrNull(r.eff_usd_per_1m) ?? (totalTokens > 0 && costUsd != null ? (costUsd * 1e6) / totalTokens : null);
    return Object.assign({}, r, {
      key: keyOverride || entityKey, entityKey, tier: eff, effort: eff, label: String(rawLbl || "\u2014").trim(),
      deprecated: effView !== "models" ? false : isDepCohort(r, effView, depCtx),
      runs, runs_5h: Math.max(0, Number(r.runs_5h || 0) || 0), runs_7d: Math.max(0, Number(r.runs_7d || 0) || 0),
      cost_usd: costUsd, avg_cost_usd: avgCost, eff_usd_per_1m: effRate, cache_saved_usd: finOrNull(r.cache_saved_usd),
      cache_pct: finOrNull(r.cache_pct ?? r.cache_hit_pct ?? r.cache_hit_rate_pct), total_tokens: totalTokens,
      cost_5h: finOrNull(r.cost_5h ?? r.horizons?.["5h"]?.cost_usd), cost_7d: finOrNull(r.cost_7d ?? r.horizons?.["7d"]?.cost_usd),
      share_5h_pct: finOrNull(r.share_5h_pct), share_7d_pct: finOrNull(r.share_7d_pct),
      ...(effView === "subagents" && !r.role && entityKey ? { role: entityKey } : null),
    });
  }
  function attachCostShares(rows, baseRows) {
    const ref = Array.isArray(baseRows) && baseRows.length ? baseRows : rows, sumOf = (fn) => ref.reduce((s, r) => s + Math.max(0, fn(r) || 0), 0);
    const sumCost = sumOf((r) => r.cost_usd), sumRuns = sumOf((r) => r.runs), sumC5 = sumOf((r) => r.cost_5h), sumC7 = sumOf((r) => r.cost_7d), sumR5 = sumOf((r) => r.runs_5h), sumR7 = sumOf((r) => r.runs_7d);
    rows.forEach((r) => {
      r.sharePct = sumCost > 0 ? (Math.max(0, r.cost_usd || 0) / sumCost) * 100 : (sumRuns > 0 ? (r.runs / sumRuns) * 100 : 0);
      r.share5hPct = sumC5 > 0 && r.cost_5h != null ? (Math.max(0, r.cost_5h) / sumC5) * 100 : (r.share_5h_pct ?? (sumR5 > 0 ? (r.runs_5h / sumR5) * 100 : 0));
      r.share7dPct = sumC7 > 0 && r.cost_7d != null ? (Math.max(0, r.cost_7d) / sumC7) * 100 : (r.share_7d_pct ?? (sumR7 > 0 ? (r.runs_7d / sumR7) * 100 : 0));
    });
    return rows;
  }
  function buildSplitRows(data, effView, allBaseRows, fallbackRows, depCtx) {
    const src = data.effort_medians && data.effort_medians[effView], rawList = Array.isArray(src) ? src : (src && typeof src === "object" ? Object.keys(src).map((k) => Object.assign({ effort: k }, src[k])) : []), baseMap = new Map(allBaseRows.map((r) => [r.key, r])), out = [];
    rawList.forEach((it) => {
      if (!it || typeof it !== "object") return;
      const entityKey = String(it.key ?? it.project_id ?? it.conversation_id ?? it.role ?? it.model_key ?? it.id ?? "").trim(), eff = normEffort(it.effort ?? it.effort_tier ?? it.tier);
      if (!entityKey || !(eff in EFF_ORDER)) return;
      const base = baseMap.get(entityKey), isDep = effView !== "models" ? false : (base ? base.deprecated : isDepCohort(it, effView, depCtx));
      if (effView === "models" && !state.showDeprecated && isDep) return;
      const baseLbl = base ? base.label : String(it.label || entityKey).replace(/\s*\([LMH]\)\s*$/, "").trim();
      const tierTok = it.total_tokens !== undefined ? it.total_tokens : (finOrNull(it.tokens_per_run) != null && finOrNull(it.runs) != null ? Number(it.tokens_per_run) * Number(it.runs) : null);
      out.push(normalizeRow(Object.assign({}, base || {}, it, { key: entityKey, label: baseLbl, effort: eff, deprecated: isDep, horizons: it.horizons || null, total_tokens: tierTok, runs_5h: it.runs_5h ?? 0, runs_7d: it.runs_7d ?? 0, cost_5h: it.cost_5h ?? null, cost_7d: it.cost_7d ?? null, share_5h_pct: it.share_5h_pct ?? null, share_7d_pct: it.share_7d_pct ?? null }), effView, depCtx, `${entityKey}::${eff}`));
    });
    return out.length ? out : fallbackRows.slice();
  }
  function ensureSort(tableId) {
    const TS = V9.TableSort;
    if (!TS) return localSortMap[tableId] || (localSortMap[tableId] = { key: "cost_usd", dir: "desc" });
    const st = (V9.state = V9.state || {});
    if (!st.tableSort || typeof st.tableSort !== "object") st.tableSort = {};
    if (!st.tableSort[tableId]) st.tableSort[tableId] = { key: "cost_usd", dir: "desc" };
    return TS.getSort(tableId);
  }
  const resolveNormMdl = () => { const fn = V9.UiShared?.normalizeModelLabel || V9.normalizeModelLabel; return typeof fn === "function" ? (v, fb) => fn(v) || fb : undefined; };
  function sortRows(rows, tableId) {
    const cur = ensureSort(tableId), asc = cur.dir === "asc", miss = asc ? Number.MAX_SAFE_INTEGER : -1, numOrMiss = (v) => (v != null && Number.isFinite(v) ? v : miss), normMdl = resolveNormMdl();
    const getModelSortText = (r) => (V9.SubagentShared?.buildModelBadgeHtml ? V9.SubagentShared.buildModelBadgeHtml(r, esc, normMdl).text : ((normMdl ? normMdl(r.target_model_label || r.dominant_model_label || r.model_label || "", "\u2014") : String(r.target_model_label || r.dominant_model_label || r.model_label || "").trim()) || "\u2014"));
    const preSorted = rows.slice().sort((a, b) => (b.runs - a.runs) || ((EFF_ORDER[a.tier] ?? 9) - (EFF_ORDER[b.tier] ?? 9)));
    const extractors = { label: { type: "text", get: (r) => r.label }, model: { type: "text", get: getModelSortText }, share: (r) => numOrMiss(r.sharePct), cost_usd: (r) => numOrMiss(r.cost_usd), avg_cost_usd: (r) => numOrMiss(r.avg_cost_usd), eff_usd_per_1m: (r) => numOrMiss(r.eff_usd_per_1m), cache_saved_usd: (r) => numOrMiss(r.cache_saved_usd), cache_pct: (r) => numOrMiss(r.cache_pct), runs: (r) => r.runs, total_tokens: (r) => numOrMiss(r.total_tokens) };
    if (V9.TableSort?.sortItems) return V9.TableSort.sortItems(preSorted, tableId, extractors);
    const spec = extractors[cur.key];
    if (!spec) return preSorted;
    const isText = typeof spec === "object" && spec.type === "text", getVal = isText ? spec.get : spec, factor = asc ? 1 : -1;
    return preSorted.sort((a, b) => (isText ? String(getVal(a)).localeCompare(String(getVal(b))) : (Number(getVal(a)) - Number(getVal(b)))) * factor || (b.runs - a.runs));
  }

  function buildHeaderHtml(totalCost, totalRuns, rowCount, effView, scoped, effDiff, countText, loadingText = "") {
    const meta = VIEW_META[effView] || VIEW_META.models, unitWord = effDiff === "split" ? (rowCount === 1 ? "tier" : "tiers") : (rowCount === 1 ? meta.unit1 : meta.unitN), countStr = countText || `${rowCount} ${unitWord}`;
    const subText = totalRuns > 0 ? `${totalCost != null ? `${fmtUsd(totalCost)} \u00b7 ` : ""}${fmtNum(totalRuns)} runs \u00b7 ${countStr}` : "0 runs";
    const loadingHtml = loadingText ? ` <span class="v9-warm-pill v9-scatter-loading-pill" role="status" aria-live="polite">${esc(loadingText)}</span>` : "";
    const tabs = [{ key: "models", value: "models", label: "Models", title: "Models" }, { key: "subagents", value: "subagents", label: "Subagents", title: "Subagents" }, { key: scoped ? "sessions" : "projects", value: "projects", label: scoped ? "Sessions" : "Projects", title: scoped ? "Sessions" : "Projects" }];
    const switcherHtml = V9.ProjectPalette?.buildEntitySwitcherHtml
      ? V9.ProjectPalette.buildEntitySwitcherHtml(tabs, state.view, { className: "v9-caret-seg v9-speed-view-seg", btnClass: "v9-seg-btn", activeClass: "active", dataAttr: "data-bill-scatter-view", role: null, ariaLabel: "Breakdown view" }).replace(/^<div /, '<div role="group" ')
      : `<div class="v9-caret-seg v9-speed-view-seg" role="group" aria-label="Breakdown view">${tabs.map((t) => `<button type="button" class="v9-seg-btn${state.view === t.value ? " active" : ""}" data-bill-scatter-view="${esc(t.value)}" aria-pressed="${state.view === t.value}" aria-label="${esc(t.title)}" title="${esc(t.title)}"><span class="v9-entity-tab-lbl">${esc(t.label)}</span></button>`).join("")}</div>`;
    return `<div class="v9-card-head v9-speed-head"><div class="v9-speed-head-left"><h2 id="v9BillingScatterTitle" class="v9-card-title"><span class="v9-title-full">Run Cost Map</span><span class="v9-title-short">Run Cost Map</span></h2><span id="v9BillingScatterSub" class="v9-card-sub">${esc(subText)}${loadingHtml}</span></div><div class="v9-speed-head-right">${switcherHtml}</div></div>`;
  }
  function buildBridgeBarHtml(data, depCount, effView, effDiff, tierCount, effPreset) {
    const cacheOk = isCacheAvailable(data), cOn = state.showContours !== false;
    const presetOpts = PRESETS.filter((p) => p.id !== "cache_cost" || cacheOk).map((p) => `<option value="${esc(p.id)}"${p.id === effPreset ? " selected" : ""}>${esc(p.label)}</option>`).join("");
    const presetSel = `<span class="v9-bridge-select-wrap"><select class="v9-bridge-select" data-bill-scatter-preset-select="1" aria-label="Plot purpose">${presetOpts}</select><svg class="v9-bridge-select-chev" width="10" height="6" viewBox="0 0 10 6" fill="none" aria-hidden="true"><path d="M1.5 1.25L5 4.75L8.5 1.25" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/></svg></span>`;
    const ovBtn = (k, lbl) => `<button type="button" class="v9-seg-btn v9-speed-seg-btn${state.overlay === k ? " active" : ""}" data-bill-scatter-overlay="${k}" aria-pressed="${state.overlay === k}">${esc(lbl)}</button>`;
    const diffBtn = (k, lbl) => `<button type="button" class="v9-seg-btn v9-speed-seg-btn${effDiff === k ? " active" : ""}" data-bill-scatter-diff="${k}" aria-pressed="${effDiff === k}">${esc(lbl)}</button>`;
    const ovSeg = `<div class="v9-caret-seg v9-speed-overlay-seg" role="group" aria-label="Plot overlay">${ovBtn("scatter", "Runs")}${ovBtn("off", "Off")}</div>`;
    const diffSeg = tierCount >= 2 ? `<div class="v9-caret-seg v9-speed-diff-seg" role="group" aria-label="Difficulty breakout">${diffBtn("combined", "Combined")}${diffBtn("split", "L-M-H")}</div>` : "";
    const contourBtn = effPreset === "cost_tokens" ? `<button type="button" class="v9-ghost-btn v9-ghost-btn-sm v9-speed-contour-toggle${cOn ? " is-on" : ""}" data-bill-scatter-contours-toggle="1" aria-pressed="${cOn ? "true" : "false"}" title="Show or hide dashed Effective $/1M contour lines"><span class="v9-speed-leg-contour" aria-hidden="true"></span>Contours</button>` : "";
    const depBtn = effView === "models" && depCount > 0 ? `<button type="button" class="v9-ghost-btn v9-ghost-btn-sm v9-speed-dep-btn${state.showDeprecated ? " active is-active" : ""}" data-bill-scatter-dep-toggle="1" aria-pressed="${state.showDeprecated}" title="${esc(`${state.showDeprecated ? "Hide" : "Show"} ${depCount} retired ${depCount === 1 ? "model" : "models"}`)}">Deprecated (${depCount})</button>` : "";
    const resetBtn = state.soloKey ? '<button type="button" class="v9-ghost-btn v9-ghost-btn-sm v9-speed-reset-btn" data-bill-scatter-reset="1">Clear Solo</button>' : "";
    const glyphLeg = effDiff === "split" && state.overlay === "scatter" ? '<span class="v9-speed-diff-legend" aria-label="Difficulty dot markers"><span class="v9-speed-leg-item"><span class="v9-speed-diff-glyph is-h" aria-hidden="true"></span>H</span><span class="v9-speed-leg-item"><span class="v9-speed-diff-glyph is-m" aria-hidden="true"></span>M</span><span class="v9-speed-leg-item"><span class="v9-speed-diff-glyph is-l" aria-hidden="true"></span>L</span></span>' : "";
    return `<div class="v9-speed-bridge-bar" role="toolbar" aria-label="Plot controls" aria-controls="v9BillingScatterPlotHost">${presetSel}${ovSeg}${diffSeg}${contourBtn}${depBtn}${resetBtn}${glyphLeg}</div>`;
  }
  function thHtml(tableId, colKey, label, colAttr, opts) {
    if (V9.TableSort?.thHtml) return V9.TableSort.thHtml(tableId, colKey, label, opts).replace("<th ", `<th data-col="${esc(colAttr)}" `);
    return `<th scope="col" data-col="${esc(colAttr)}"${opts?.cls ? ` class="${esc(opts.cls)}"` : ""}><button type="button" class="v9-th-sort" data-sort-table="${esc(tableId)}" data-sort-key="${esc(colKey)}"><span class="v9-th-lbl">${esc(label)}</span></button></th>`;
  }
  function renderShareCellHtml(row, col, scaleMax, spanTag, bundle) {
    const share = Math.min(100, Math.max(0, Number(row.sharePct || 0))), CB = V9.CaliperBars;
    const isLive = bundle?.live !== false && (!bundle?.period || bundle.period.live !== false);
    if (CB?.renderCaliperShareBar) return CB.renderCaliperShareBar({ sharePct: share, last5hPct: row.share5hPct, last7dPct: row.share7dPct, live5h: isLive, live7d: isLive, singleColor: true, accentColor: col, color: col, scaleMax, spanTag, bundle });
    const fill = Math.min(100, Math.max(0, (share / (scaleMax > 0 ? scaleMax : 100)) * 100));
    return `<span class="v9-inline-share"><span class="va-inline-bar" role="img" aria-label="${share.toFixed(1)}% market share"><span class="va-inline-bar-fill" style="inline-size:${fill.toFixed(1)}%;background:${esc(col)}"></span></span><span class="v9-inline-pct">${share.toFixed(1)}%</span></span>`;
  }
  function aggregateOtherBillingRows(otherRows, normMdl) {
    const sumOpt = (k) => (otherRows.some((r) => r[k] != null) ? otherRows.reduce((s, r) => s + (r[k] || 0), 0) : null), runs = otherRows.reduce((s, r) => s + r.runs, 0), costUsd = sumOpt("cost_usd"), tok = sumOpt("total_tokens");
    let cNum = 0, cDen = 0;
    otherRows.forEach((r) => { if (r.cache_pct != null) { const w = r.total_tokens > 0 ? r.total_tokens : Math.max(1, r.runs); cNum += r.cache_pct * w; cDen += w; } });
    const otherModelSum = V9.SubagentShared?.summarizeOtherModels ? V9.SubagentShared.summarizeOtherModels(otherRows, normMdl) : { label: "\u2014", extraCount: 0, tip: "\u2014" };
    return {
      _isOtherRollup: true, otherModelSum, runs, cost_usd: costUsd, avg_cost_usd: runs > 0 && costUsd != null ? costUsd / runs : null, eff_usd_per_1m: tok > 0 && costUsd != null ? (costUsd * 1e6) / tok : null,
      cache_saved_usd: sumOpt("cache_saved_usd"), cache_pct: cDen > 0 ? cNum / cDen : null, total_tokens: tok,
      sharePct: otherRows.reduce((s, r) => s + Math.max(0, Number(r.sharePct || 0)), 0), share5hPct: otherRows.reduce((s, r) => s + Math.max(0, Number(r.share5hPct || 0)), 0), share7dPct: otherRows.reduce((s, r) => s + Math.max(0, Number(r.share7dPct || 0)), 0),
    };
  }
  function renderTableHtml(rows, tableId, effView, effPreset, spanTag, bundle, emptyMsg) {
    const meta = VIEW_META[effView] || VIEW_META.models, pCol = getPreset(effPreset || state.preset).highlightCol;
    const isSub = effView === "subagents", SA = effView === "projects" ? V9.SpeedActions : null, showAct = Boolean(SA?.headerHtml && SA?.cellHtml);
    const colCls = (base, key) => (pCol === key ? `${base} is-col-active is-preset-col` : base);
    const cols = [["label", meta.col1, meta.attr1, { type: "text" }], ...(isSub ? [["model", "Model", "model", { type: "text" }]] : []), ["share", "Market Share \u00b7 5h/7d", "share", { cls: "v9-col-share-caliper" }], ["cost_usd", "Market Cost", "cost_usd", { cls: "num" }], ["avg_cost_usd", "Avg / Run", "avg_cost_usd", { cls: "num" }], ["eff_usd_per_1m", "Eff. $/1M", "eff_usd_per_1m", { cls: colCls("num", "eff_usd_per_1m") }], ["cache_saved_usd", "Cache Saved", "cache_saved_usd", { cls: "num" }], ["cache_pct", "Cache %", "cache_pct", { cls: colCls("num", "cache_pct") }], ["runs", "Runs", "runs", { cls: "num" }], ["total_tokens", "Tokens", "total_tokens", { cls: "num" }]];
    const headHtml = cols.map(([k, l, a, o]) => thHtml(tableId, k, l, a, o)).join("") + (showAct ? SA.headerHtml() : "");
    const SS = isSub ? V9.SubagentShared : null, normMdl = isSub ? resolveNormMdl() : undefined;
    const { primaryRows, otherRows } = SS?.splitOtherRoles && SS?.buildOtherRolesRowHtml ? SS.splitOtherRoles(rows) : { primaryRows: rows, otherRows: [] };
    const agg = otherRows.length > 0 ? aggregateOtherBillingRows(otherRows, normMdl) : null;
    const scaleSrc = (agg ? primaryRows.concat([agg]) : rows).map((r) => ({ sharePct: r.sharePct, last5hPct: r.share5hPct, last7dPct: r.share7dPct }));
    const scaleMax = V9.CaliperBars?.computeTableScaleMax ? Math.max(50, V9.CaliperBars.computeTableScaleMax(scaleSrc)) : 100;
    const renderModelCell = (row) => {
      if (!isSub) return "";
      if (row._isOtherRollup) {
        const m = row.otherModelSum || { label: "\u2014", extraCount: 0, tip: "\u2014" };
        const more = m.extraCount > 0 ? ` <span class="v9-sub-more" title="${esc(m.tip)}">+${m.extraCount}</span>` : "";
        return `<td data-col="model" class="v9-cell-nowrap v9-sub-model-cell" title="${esc(m.tip)}"><span class="v9-sub-primary v9-cell-nowrap" title="${esc(m.tip)}">${esc(m.label)}</span>${more}</td>`;
      }
      const badge = SS?.buildModelBadgeHtml ? SS.buildModelBadgeHtml(row, esc, normMdl) : null;
      const tip = badge ? badge.tip : (normMdl ? normMdl(row.target_model_label || row.dominant_model_label || row.model_label || "", "\u2014") : String(row.target_model_label || row.dominant_model_label || row.model_label || "").trim() || "\u2014");
      return `<td data-col="model" class="v9-cell-nowrap v9-sub-model-cell" title="${esc(tip)}">${badge ? badge.html : esc(tip)}</td>`;
    };
    const renderCells = (row, col, withAct) => `${renderModelCell(row)}<td data-col="share" class="v9-bar-cell v9-col-share-caliper v9-cell-nowrap">${renderShareCellHtml(row, col, scaleMax, spanTag, bundle)}</td><td data-col="cost_usd" class="num v9-mono-num v9-cell-nowrap">${esc(fmtUsd(row.cost_usd))}</td><td data-col="avg_cost_usd" class="num v9-mono-num v9-cell-nowrap">${esc(fmtUsd(row.avg_cost_usd))}</td><td data-col="eff_usd_per_1m" class="${colCls("num v9-mono-num v9-cell-nowrap", "eff_usd_per_1m")}">${esc(fmtRate(row.eff_usd_per_1m))}</td><td data-col="cache_saved_usd" class="num v9-mono-num v9-cell-nowrap">${esc(fmtUsd(row.cache_saved_usd))}</td><td data-col="cache_pct" class="${colCls("num v9-mono-num v9-cell-nowrap", "cache_pct")}">${esc(row.cache_pct != null ? `${row.cache_pct.toFixed(1)}%` : "\u2014")}</td><td data-col="runs" class="num v9-mono-num v9-cell-nowrap">${fmtNum(row.runs)}</td><td data-col="total_tokens" class="num v9-mono-num v9-cell-nowrap">${esc(fmtTok(row.total_tokens))}</td>${withAct ? SA.cellHtml(row, esc) : ""}`;
    const renderRow = (row, extraCls = "") => {
      const col = safeCol(getColor(row.entityKey || row.key, effView, row)), isSolo = Boolean(state.soloKey && (state.soloKey === row.key || (!state.soloKey.includes("::") && state.soloKey === row.entityKey)));
      const rowCls = ["v9-row-click", "va-row-compact", extraCls, isSolo ? "is-solo" : (state.soloKey ? "is-dim" : ""), row.deprecated ? "is-deprecated" : ""].filter(Boolean).join(" ");
      const depBadge = row.deprecated ? ' <span class="v9-speed-dep-badge" title="Retired model">dep</span>' : "";
      const effBadge = row.effort ? ` <span class="v9-speed-effort-badge" data-effort="${esc(row.effort)}" title="Effort tier: ${esc(row.effort)}">${esc(row.effort)}</span>` : "";
      return `<tr class="${rowCls}" data-bill-scatter-key="${esc(row.key)}" tabindex="0" data-solo="${isSolo ? "1" : "0"}"><td data-col="entity" class="v9-cell-nowrap"><span class="v9-speed-swatch" style="background:${esc(col)}" aria-hidden="true"></span><span class="v9-cell-main v9-speed-entity-lbl" title="${esc(row.label)}">${esc(row.label)}</span>${depBadge}${effBadge}</td>${renderCells(row, col, showAct)}</tr>`;
    };
    let bodyHtml = "";
    if (rows.length) {
      bodyHtml = primaryRows.map((row) => renderRow(row)).join("");
      if (agg) {
        const otherCol = safeCol(V9.cssVar ? V9.cssVar("--v9-role-other", "var(--text-muted)") : "var(--text-muted)");
        bodyHtml += SS.buildOtherRolesRowHtml({ count: otherRows.length, expanded: otherRolesExpanded, cellsHtml: renderCells(agg, otherCol, false) });
        if (otherRolesExpanded) bodyHtml += otherRows.map((row) => renderRow(row, "v9-expand-subrow v9-sub-unreg-child")).join("");
      }
    } else bodyHtml = `<tr class="v9-empty-row"><td colspan="${cols.length + (showAct ? 1 : 0)}" class="v9-cell-sub">${esc(emptyMsg || meta.empty)}</td></tr>`;
    return `<div class="va-table-wrap v9-table-scroll v9-speed-table-wrap" tabindex="0" role="region" aria-label="Market cost breakdown"><table class="v9-table booktabs v9-speed-table" data-v9-table="${esc(tableId)}"><thead><tr>${headHtml}</tr></thead><tbody>${bodyHtml}</tbody></table></div>`;
  }
  function renderFooterLegendHtml(showDepNote, effPreset, showContours, spanLetter, capNoteHtml) {
    const sl = spanLetter || "S";
    const contourHtml = effPreset === "cost_tokens" && showContours !== false ? '<span class="v9-speed-leg-sep" aria-hidden="true">\u00b7</span><span class="v9-speed-leg-item v9-speed-leg-contour-note"><span class="v9-speed-leg-contour" aria-hidden="true"></span>Effective $/1M contours: equal blended dollar rate per 1M tokens (down-right = cheaper per token)</span>' : "";
    const guideHtml = effPreset === "cache_cost" ? '<span class="v9-speed-leg-sep" aria-hidden="true">\u00b7</span><span class="v9-speed-leg-item"><span class="v9-bill-leg-guide" aria-hidden="true"></span>94% guide</span>' : "";
    const depHtml = showDepNote ? '<span class="v9-speed-leg-sep" aria-hidden="true">\u00b7</span><span class="v9-speed-leg-item"><span class="v9-speed-dep-badge" aria-hidden="true">dep</span>dashed = deprecated</span>' : "";
    return `<div class="v9-speed-foot-legend" role="note" aria-label="Run cost map legend"><span class="v9-speed-leg-item"><span class="v9-speed-leg-dot is-5h" aria-hidden="true"></span>0\u20135h (95%)</span><span class="v9-speed-leg-item"><span class="v9-speed-leg-dot is-7d" aria-hidden="true"></span>5h\u20137d (45%)</span><span class="v9-speed-leg-item"><span class="v9-speed-leg-dot is-old" aria-hidden="true"></span>older (16%)</span><span class="v9-speed-leg-sep" aria-hidden="true">\u00b7</span><span class="v9-speed-leg-item">1 dot = 1 run</span>${contourHtml}<span class="v9-speed-leg-sep" aria-hidden="true">\u00b7</span><span class="v9-speed-leg-item"><span class="v9-speed-leg-ring is-span" title="Full-span center (${esc(sl)})">${esc(sl)}</span>span center</span><span class="v9-speed-leg-item"><span class="v9-speed-leg-ring is-low" title="Low effort median">L</span><span class="v9-speed-leg-ring is-med" title="Medium effort median">M</span><span class="v9-speed-leg-ring is-high" title="High effort median">H</span>L-M-H</span><span class="v9-speed-leg-sep" aria-hidden="true">\u00b7</span><span class="v9-speed-leg-item v9-speed-leg-trend" title="Solo trend vector from ${esc(sl)} to 7d to 5h"><span class="v9-speed-trend-ring is-span" aria-hidden="true"></span><span class="v9-speed-trend-line" aria-hidden="true"></span><span class="v9-speed-trend-ring is-7d" aria-hidden="true"></span><span class="v9-speed-trend-arrow" aria-hidden="true"></span><span class="v9-speed-trend-ring is-5h" aria-hidden="true"></span><span class="v9-speed-trend-lbl">${esc(sl)} -&gt; 7d -&gt; 5h</span></span>${guideHtml}<span class="v9-speed-leg-sep" aria-hidden="true">\u00b7</span><span class="v9-speed-leg-item"><span class="v9-lg-sw is-cal5h" aria-hidden="true">${CARET_5H_SVG}</span>5h caret</span><span class="v9-speed-leg-item"><span class="v9-lg-sw is-cal7d" aria-hidden="true">${CARET_7D_SVG}</span>7d caret</span>${depHtml}${capNoteHtml || ""}<span class="v9-lg-hint">Tap row or ring to solo</span></div>`;
  }

  function rerenderActive(focusSpec) {
    render((V9.state && V9.state.bundle) || lastBundle, lastActions);
    const card = typeof document !== "undefined" ? document.getElementById("v9BillingScatterCard") : null;
    if (!focusSpec || !card) return;
    if (typeof focusSpec === "object" && focusSpec.focusKey) Array.from(card.querySelectorAll("tbody tr[data-bill-scatter-key]")).find((tr) => tr.getAttribute("data-bill-scatter-key") === focusSpec.focusKey)?.focus?.();
    else if (typeof focusSpec === "string") card.querySelector?.(focusSpec)?.focus?.();
  }
  const toggleSolo = (key, fromKey) => { updateState({ soloKey: state.soloKey === key ? "" : key, popoverId: "" }); rerenderActive(fromKey && key ? { focusKey: key } : null); };
  function bindCardEvents(cardEl, tableId, rowCount, effView, actions) {
    const onAll = (sel, evName, fn) => cardEl.querySelectorAll(sel).forEach((el) => el.addEventListener(evName, (ev) => fn(el, ev)));
    onAll("[data-bill-scatter-view]", "click", (b) => { const n = b.getAttribute("data-bill-scatter-view"); if (VALID_VIEWS.has(n) && n !== state.view) { updateState({ view: n, popoverId: "" }); rerenderActive(`[data-bill-scatter-view="${n}"]`); } });
    onAll("[data-bill-scatter-overlay]", "click", (b) => { const n = b.getAttribute("data-bill-scatter-overlay"); if (VALID_OVERLAYS.has(n) && n !== state.overlay) { updateState({ overlay: n, popoverId: "" }); rerenderActive(`[data-bill-scatter-overlay="${n}"]`); } });
    onAll("[data-bill-scatter-preset-select]", "change", (s) => { const n = s.value; if (VALID_PRESETS.has(n) && n !== state.preset) { updateState({ preset: n, popoverId: "" }); rerenderActive("[data-bill-scatter-preset-select]"); } });
    onAll("[data-bill-scatter-diff]", "click", (b) => { const n = b.getAttribute("data-bill-scatter-diff"); if (VALID_DIFFS.has(n) && n !== state.difficulty) { updateState({ difficulty: n, soloKey: n === "combined" ? baseKeyOf(state.soloKey) : "", popoverId: "" }); rerenderActive(`[data-bill-scatter-diff="${n}"]`); } });
    onAll("[data-bill-scatter-dep-toggle]", "click", () => { const next = !state.showDeprecated; updateState({ showDeprecated: next, showRetiredModels: next, popoverId: "" }); rerenderActive('[data-bill-scatter-dep-toggle="1"]'); });
    onAll("[data-bill-scatter-contours-toggle]", "click", () => { updateState({ showContours: !state.showContours }); rerenderActive('[data-bill-scatter-contours-toggle="1"]'); });
    onAll('[data-sub-other-toggle="1"]', "click", (_b, ev) => { ev.stopPropagation(); otherRolesExpanded = !otherRolesExpanded; rerenderActive('[data-sub-other-toggle="1"]'); });
    onAll("[data-bill-scatter-reset]", "click", () => { updateState({ soloKey: "", popoverId: "" }); rerenderActive(); });
    const isActTarget = (ev) => Boolean(ev.target?.closest?.("button, a, .v9-proj-act-btn, .v9-col-actions-sticky"));
    onAll("tbody tr[data-bill-scatter-key]", "click", (tr, ev) => { if (!isActTarget(ev)) toggleSolo(tr.getAttribute("data-bill-scatter-key") || "", false); });
    onAll("tbody tr[data-bill-scatter-key]", "keydown", (tr, ev) => { if (!isActTarget(ev) && (ev.key === "Enter" || ev.key === " ")) { ev.preventDefault(); toggleSolo(tr.getAttribute("data-bill-scatter-key") || "", true); } });
    const table = cardEl.querySelector(`table[data-v9-table="${tableId}"]`);
    if (table && effView === "projects" && V9.SpeedActions?.bind) V9.SpeedActions.bind(table, actions);
    if (table && V9.TableSort?.bindSortHeaders) V9.TableSort.bindSortHeaders(table, tableId, () => rerenderActive(), () => rowCount);
  }

  const getCardEl = () => (typeof document !== "undefined" && document.getElementById ? document.getElementById("v9BillingScatterCard") : null);
  const disposePlotHost = (cardEl) => { if (cardEl) V9.BillingScatterPlot?.dispose?.(cardEl.querySelector?.("#v9BillingScatterPlotHost")); };
  function attachPlotHelp(cardEl) {
    const titleEl = cardEl?.querySelector ? cardEl.querySelector("#v9BillingScatterTitle") : document.getElementById("v9BillingScatterTitle");
    if (titleEl) (typeof V9.PlotHelp?.attachTrigger === "function" ? V9.PlotHelp.attachTrigger("billing_scatter", titleEl) : V9.PlotHelp?.attach?.("billing_scatter", titleEl));
  }

  function drawPlot(plotHost, plotData, bundle, rows, effView, effDiff, activePreset) {
    if (!plotHost) return;
    V9.BillingScatterPlot?.renderPlot?.(plotHost, {
      data: plotData, bundle, rows, view: effView, overlay: state.overlay, difficulty: effDiff,
      otherRolesExpanded, plotCohortKeys: undefined, xKey: activePreset.xKey, yKey: activePreset.yKey, preset: activePreset.id, soloKey: state.soloKey,
      activePopoverId: state.popoverId, showContours: state.showContours, formatUsd: fmtUsd, formatRate: fmtRate, getColor,
      onSolo: (k) => toggleSolo(String(k || ""), false), onRingSolo: (k) => toggleSolo(String(k || ""), false),
      onOpenPopover: (id) => { updateState({ popoverId: String(id || "") }, true); }, onClosePopover: () => { updateState({ popoverId: "" }, true); },
    });
  }
  function render(bundle, actions) {
    lastBundle = bundle;
    if (actions !== undefined) lastActions = actions;
    const effActions = V9.SpeedActions?.resolveActions ? V9.SpeedActions.resolveActions(lastActions) : lastActions, cardEl = getCardEl();
    if (!cardEl) return;
    const rawData = resolveData(bundle), data = applyBillingSlice(rawData, bundle), scoped = Boolean(bundle && bundle.project_scope);
    const effView = state.view === "projects" && scoped ? "sessions" : state.view, meta = VIEW_META[effView] || VIEW_META.models;
    activeDepCtx = data ? buildDepContext(data) : emptyDepCtx(); activeDepRoleMap = data ? buildDepRoleMap(data) : new Map();
    const rawList = data ? (effView === "models" ? data.by_model : (effView === "projects" ? data.by_project : (effView === "sessions" ? data.by_session : data.by_role))) : [];
    const allBaseRows = (Array.isArray(rawList) ? rawList : []).map((r) => normalizeRow(r, effView, activeDepCtx)).filter((r) => r.key);
    const isModelsView = effView === "models", baseRows = state.showDeprecated || !isModelsView ? allBaseRows : allBaseRows.filter((r) => !r.deprecated);
    activeProjectRows = effView === "projects" ? baseRows : []; activeEntityColorMap = buildSessionColorMap(baseRows, effView);
    const tierCount = data ? countEffortTiers(data, effView, activeDepCtx, activeDepRoleMap) : 0, effDiff = state.difficulty === "split" && tierCount >= 2 ? "split" : "combined";
    const effPreset = getEffectivePreset(data), activePreset = getPreset(effPreset), tableId = `bill_scatter_${effView}`;
    const hasCostCohorts = Boolean(data && data.has_cost_data !== false && baseRows.some((r) => r.runs > 0 || (r.cost_usd != null && r.cost_usd > 0)));
    const depBtnCount = isModelsView ? activeDepCtx.depCount : 0, spanTag = (typeof V9.getActiveSpanTag === "function" ? V9.getActiveSpanTag(bundle) : "") || "Span", spanLetter = V9.SpeedTrends?.resolveSpanLetter?.(bundle || data) || "S";
    disposePlotHost(cardEl);
    if (!hasCostCohorts) {
      lastPlotCtx = null;
      if (state.soloKey) updateState({ soloKey: "", popoverId: "" }, true);
      const emptyMsg = data && data.has_cost_data === false ? "No Market Cost data available in this window." : meta.empty;
      cardEl.innerHTML = `${buildHeaderHtml(null, 0, 0, effView, scoped, effDiff)}<div id="v9BillingScatterPlotHost" class="v9-speed-plot-shell"><div class="v9-speed-empty" role="status">${esc(emptyMsg)}</div></div>${buildBridgeBarHtml(data, depBtnCount, effView, effDiff, tierCount, effPreset)}${renderTableHtml([], tableId, effView, effPreset, spanTag, bundle, emptyMsg)}${renderFooterLegendHtml(false, effPreset, state.showContours, spanLetter, "")}`;
      attachPlotHelp(cardEl); bindCardEvents(cardEl, tableId, 0, effView, effActions);
      return;
    }
    const displayRows = attachCostShares(effDiff === "split" ? buildSplitRows(data, effView, allBaseRows, baseRows, activeDepCtx) : baseRows.slice(), baseRows);
    if (state.soloKey && !displayRows.some((r) => r.key === state.soloKey || r.entityKey === state.soloKey)) updateState({ soloKey: "" });
    ensureSort(tableId);
    const sorted = sortRows(displayRows, tableId), excludedCount = allBaseRows.length - baseRows.length, totalFilteredRuns = baseRows.reduce((s, r) => s + r.runs, 0);
    const baseTotalRuns = effView === "models" && finOrNull(data.model_total_runs) != null ? Number(data.model_total_runs) : (effView === "subagents" ? Number(data.total_runs || 0) : totalFilteredRuns);
    const viewTotalRuns = isModelsView && excludedCount > 0 ? totalFilteredRuns : baseTotalRuns, rowCostSum = baseRows.reduce((s, r) => s + (r.cost_usd || 0), 0);
    const viewTotalCost = isModelsView && excludedCount > 0 ? rowCostSum : (finOrNull(data.total_cost_usd) != null && effView === "models" ? Number(data.total_cost_usd) : rowCostSum);
    const plotData = buildPlotData(data, activeDepCtx, activeDepRoleMap, effView), isInd = Boolean(V9.SpeedRuns?.isIndividualMode?.(data)), rawCap = Number(data.scatter_cap);
    const scatterCap = V9.SubagentShared?.resolveCap ? V9.SubagentShared.resolveCap(data.scatter_cap) : (Number.isFinite(rawCap) && rawCap > 0 ? Math.max(1, Math.round(rawCap)) : 10000);
    const rawRunsLen = Array.isArray(data.scatter_runs) ? data.scatter_runs.length : 0, targetPid = bundle?.project_scope?.project_id || bundle?.project_scope?.id || "";
    const unpackedLen = isInd && V9.SpeedRuns?.unpackScatterRuns ? V9.SpeedRuns.unpackScatterRuns(plotData, effView, { targetPid }).length : rawRunsLen, plottedLen = Math.min(scatterCap, unpackedLen);
    const capNoteHtml = isInd && (rawRunsLen >= scatterCap || unpackedLen > scatterCap) && totalFilteredRuns > plottedLen ? `<span class="v9-speed-leg-sep" aria-hidden="true">\u00b7</span><span class="v9-speed-cap-note">${esc(plottedLen.toLocaleString("en-US"))} of ${esc(totalFilteredRuns.toLocaleString("en-US"))} runs plotted</span>` : "";
    const SS = effView === "subagents" ? V9.SubagentShared : null, roleSplit = SS?.splitOtherRoles ? SS.splitOtherRoles(sorted) : { primaryRows: sorted, otherRows: [] };
    const u1 = effDiff === "split" ? "tier" : meta.unit1, uN = effDiff === "split" ? "tiers" : meta.unitN, hdrCountText = SS?.formatRoleCountText ? SS.formatRoleCountText(roleSplit.primaryRows.length, roleSplit.otherRows.length, otherRolesExpanded, u1, uN) : "";
    const needsHydration = needsBillingHydration(rawData, bundle) && isBillingViewActive(), loadingText = needsHydration ? "Loading billing scatter..." : "";
    cardEl.innerHTML = `${buildHeaderHtml(viewTotalCost, viewTotalRuns, sorted.length, effView, scoped, effDiff, hdrCountText, loadingText)}<div id="v9BillingScatterPlotHost" class="v9-speed-plot-shell"></div>${buildBridgeBarHtml(data, depBtnCount, effView, effDiff, tierCount, effPreset)}${renderTableHtml(sorted, tableId, effView, effPreset, spanTag, bundle)}${renderFooterLegendHtml(isModelsView && state.showDeprecated && depBtnCount > 0, effPreset, state.showContours, spanLetter, capNoteHtml)}`;
    attachPlotHelp(cardEl);
    drawPlot(cardEl.querySelector ? cardEl.querySelector("#v9BillingScatterPlotHost") : document.getElementById("v9BillingScatterPlotHost"), plotData, bundle, sorted, effView, effDiff, activePreset);
    lastPlotCtx = { bundle, rawData, effView, rows: sorted, effDiff, activePreset };
    bindCardEvents(cardEl, tableId, sorted.length, effView, effActions);
    if (needsHydration) requestBillingHydration(cardEl, rawData);
  }
  function onScatterHydrated(cohort) {
    const c = typeof cohort === "string" ? cohort.trim() : "";
    if (c && c !== "billing") return;
    const bundle = (V9.state && V9.state.bundle) || lastBundle, cardEl = getCardEl(), rawData = resolveData(bundle);
    if (!rawData || pendingBillingRef === rawData) pendingBillingRef = null;
    if (!cardEl || !rawData) return;
    syncLoadingPill(cardEl, "");
    const plotHost = cardEl.querySelector ? cardEl.querySelector("#v9BillingScatterPlotHost") : document.getElementById("v9BillingScatterPlotHost");
    if (!plotHost || !lastPlotCtx || lastPlotCtx.rawData !== rawData) { if (lastPlotCtx) render(bundle, lastActions); return; }
    const data = applyBillingSlice(rawData, bundle), plotData = buildPlotData(data, activeDepCtx, activeDepRoleMap, lastPlotCtx.effView);
    disposePlotHost(cardEl);
    drawPlot(plotHost, plotData, bundle, lastPlotCtx.rows, lastPlotCtx.effView, lastPlotCtx.effDiff, lastPlotCtx.activePreset);
  }
  function dispose() {
    disposePlotHost(getCardEl()); lastBundle = null; lastActions = null; lastPlotCtx = null; pendingBillingRef = null;
    activeDepCtx = emptyDepCtx(); activeDepRoleMap = new Map(); activeEntityColorMap = new Map(); activeProjectRows = [];
  }
  function reset() { const cardEl = getCardEl(); dispose(); otherRolesExpanded = false; updateState({ popoverId: "", soloKey: "" }); if (cardEl) cardEl.innerHTML = ""; }
  if (typeof root.addEventListener === "function" && (!V9._v9BillingScatterListenersBound || V9._v9BillingScatterWin !== root)) {
    V9._v9BillingScatterListenersBound = true; V9._v9BillingScatterWin = root;
    const onVisualOrBillingChange = () => { const b = lastBundle || V9.state?.bundle; if (b && getCardEl()) render(b, lastActions); };
    ["v9-theme-changed", "v9-palette-changed", "v9-density-changed", "v9-usd-style-changed", "v9-billing-changed"].forEach((ev) => root.addEventListener(ev, onVisualOrBillingChange));
  }
  V9.BillingScatter = { render, reset, getState, getEffectivePreset, dispose, onScatterHydrated };
})();
