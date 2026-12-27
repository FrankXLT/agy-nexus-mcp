/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 -- Efficiency Map Card */
(() => {
  "use strict";
  const root = typeof window !== "undefined" ? window : globalThis;
  const V9 = (root.AgyV9 = root.AgyV9 || root.V9 || {});
  if (!root.V9) root.V9 = V9;

  const STORAGE_KEY = "agy_v9_speed_card", CONTOURS_KEY = "v9_speed_show_contours";
  const VALID_VIEWS = new Set(["models", "subagents", "projects"]);
  const VALID_OVERLAYS = new Set(["scatter", "spread", "off"]);
  const VALID_DIFFS = new Set(["combined", "split"]);
  const DEPRECATED_KEYS = new Set(["argon", "flash_3_8", "gpt_oss_120b"]);
  const EFF_ORDER = Object.freeze({ H: 0, M: 1, L: 2 });
  const VIEW_META = Object.freeze({
    subagents: { title: "Efficiency Map", shortTitle: "Efficiency Map", unit1: "role", unitN: "roles", col1: "Role", attr1: "role", ctxHdr: "Model", empty: "No subagent dispatch runs in this window." },
    models: { title: "Efficiency Map", shortTitle: "Efficiency Map", unit1: "model", unitN: "models", col1: "Model", attr1: "model", ctxHdr: "Active Roles", empty: "No model dispatch runs in this window." },
    projects: { title: "Efficiency Map", shortTitle: "Efficiency Map", unit1: "project", unitN: "projects", col1: "Project", attr1: "project", ctxHdr: "Top Roles", empty: "No project dispatch runs in this window." },
    sessions: { title: "Efficiency Map", shortTitle: "Efficiency Map", unit1: "session", unitN: "sessions", col1: "Session", attr1: "session", ctxHdr: "Models", empty: "No session dispatch runs in this window." },
  });
  const PRESETS = Object.freeze([
    { id: "first_pass", label: "First-Pass Speed", yKey: "clean", xKey: "sps", highlightCol: "clean_pct" },
    { id: "cache", label: "Cache Efficiency", yKey: "cache", xKey: "tokens", highlightCol: "cache_pct" },
    { id: "survival", label: "7d Code Survival", yKey: "survival", xKey: "dur_min", highlightCol: "dur_min" },
    { id: "rework", label: "Rework Drag", yKey: "rework", xKey: "steps", highlightCol: "rework_runs" },
  ]);
  const PRESET_MAP = Object.freeze(Object.fromEntries(PRESETS.map((p) => [p.id, p])));
  const VALID_PRESETS = new Set(PRESETS.map((p) => p.id));
  const ESC_MAP = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" };
  const VALID_COL_RE = /^(#[0-9a-fA-F]{3,8}|var\(--[a-zA-Z0-9_-]+(?:\s*,\s*(?:#[0-9a-fA-F]{3,8}|var\(--[a-zA-Z0-9_-]+\)|rgba?\([0-9.,\s%]+\)|hsla?\([0-9.,\s%]+\)))?\)|rgba?\([0-9.,\s%]+\)|hsla?\([0-9.,\s%]+\))$/;
  const CARET_5H_SVG = '<svg width="8" height="6" viewBox="0 0 8 6" aria-hidden="true"><path d="M4 5.5L0.5 0.5H7.5L4 5.5Z" fill="currentColor"/></svg>';
  const CARET_7D_SVG = '<svg width="8" height="6" viewBox="0 0 8 6" aria-hidden="true"><path d="M4 0.7L7.3 5.3H0.7L4 0.7Z" fill="var(--bg-surface)" stroke="currentColor" stroke-width="1.2" stroke-linejoin="round"/></svg>';

  const esc = (s) => (typeof V9.escHtml === "function" ? V9.escHtml(s) : String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ESC_MAP[c]));
  const safeCol = (c) => (typeof c === "string" && VALID_COL_RE.test(c.trim()) ? c.trim() : "var(--accent-primary)");
  const clamp = (lo, hi, v) => Math.max(lo, Math.min(hi, Number.isFinite(v) ? v : lo));
  const finOrNull = (v) => (v != null && v !== "" && typeof v !== "boolean" && Number.isFinite(Number(v)) ? Number(v) : null);
  const fmtNum = (v) => (typeof V9.fmtNum === "function" ? V9.fmtNum(v) : String(Math.round(Number(v || 0))));
  const toPos = (v) => clamp(0, 100, ((Number(v) - 75) / 25) * 100);
  const normKey = (v) => String(v == null ? "" : v).trim().toLowerCase().replace(/[\s.-]+/g, "_");
  const baseKeyOf = (v) => String(v == null ? "" : v).split("::")[0];
  const getPreset = (id) => PRESET_MAP[id] || PRESETS[0];
  const isCacheAvailable = (data) => !(data && data.has_cache_data === false);
  const getEffectivePreset = (data) => (state.preset === "cache" && !isCacheAvailable(data) ? "first_pass" : state.preset);

  const defaultState = () => ({ view: "subagents", overlay: "scatter", preset: "first_pass", difficulty: "combined", showDeprecated: false, showContours: true, soloKey: "", popoverId: "" });
  const parseBoolFlag = (v) => { if (v === false || v === 0) return false; if (typeof v === "string") { const s = v.trim().toLowerCase(); if (s === "0" || s === "false") return false; } return true; };
  function sanitizeState(raw) {
    const d = defaultState();
    if (!raw || typeof raw !== "object") return d;
    return {
      view: VALID_VIEWS.has(raw.view) ? raw.view : d.view, overlay: VALID_OVERLAYS.has(raw.overlay) ? raw.overlay : d.overlay,
      preset: VALID_PRESETS.has(raw.preset) ? raw.preset : d.preset, difficulty: VALID_DIFFS.has(raw.difficulty) ? raw.difficulty : d.difficulty,
      showDeprecated: Boolean(raw.showDeprecated), showContours: parseBoolFlag(raw.showContours), soloKey: typeof raw.soloKey === "string" ? raw.soloKey : "", popoverId: typeof raw.popoverId === "string" ? raw.popoverId : "",
    };
  }
  function loadState() {
    let base = defaultState(), cRaw = null;
    try { const raw = typeof localStorage !== "undefined" ? localStorage.getItem(STORAGE_KEY) : null; if (raw) base = sanitizeState(JSON.parse(raw)); } catch (_err) {}
    try { cRaw = typeof localStorage !== "undefined" ? localStorage.getItem(CONTOURS_KEY) : null; } catch (_err) {}
    return Object.assign(base, cRaw != null ? { showContours: parseBoolFlag(cRaw) } : null, { soloKey: "", popoverId: "" });
  }
  const emptyDepCtx = () => ({ depCount: 0, depKeys: new Set(), depIndexMap: new Map(), isDepKey: (k) => DEPRECATED_KEYS.has(normKey(k)) });
  let state = loadState(), lastBundle = null, activeDepCtx = emptyDepCtx(), activeDepRoleMap = new Map(), activeEntityColorMap = new Map(), activeProjectRows = [];
  const localSortMap = { speed_subagents: { key: "runs", dir: "desc" }, speed_models: { key: "runs", dir: "desc" }, speed_projects: { key: "runs", dir: "desc" }, speed_sessions: { key: "runs", dir: "desc" } };
  const persistState = () => { try { if (typeof localStorage !== "undefined") { const { view, overlay, preset, difficulty, showDeprecated, showContours } = state; localStorage.setItem(STORAGE_KEY, JSON.stringify({ view, overlay, preset, difficulty, showDeprecated, showContours })); localStorage.setItem(CONTOURS_KEY, showContours ? "1" : "0"); } } catch (_err) {} };
  const getState = () => Object.assign({}, state);
  function updateState(patch) {
    if (!patch || typeof patch !== "object") return state;
    state = sanitizeState(Object.assign({}, state, patch)); persistState(); return state;
  }

  const isDepFlag = (o) => Boolean(o && (o.deprecated || o.is_deprecated || o.is_sunset || o.is_retired || o.dep));
  const hasExplicitDepField = (o) => Boolean(o && typeof o === "object" && (o.deprecated !== undefined || o.is_deprecated !== undefined || o.is_sunset !== undefined || o.is_retired !== undefined));
  function buildDepContext(data) {
    const models = Array.isArray(data && data.by_model) ? data.by_model : [];
    const hasField = models.some(hasExplicitDepField), depKeys = new Set(), activeOverride = new Set(), depIndexMap = new Map();
    let depCount = 0;
    models.forEach((m) => {
      const mk = normKey(m && (m.key ?? m.model_key ?? m.id ?? m.m));
      if (hasExplicitDepField(m) ? isDepFlag(m) : DEPRECATED_KEYS.has(mk)) {
        if (mk && !depKeys.has(mk)) { depIndexMap.set(mk, depIndexMap.size); depKeys.add(mk); depCount += 1; }
        else if (!mk) depCount += 1;
      } else if (mk && hasExplicitDepField(m)) activeOverride.add(mk);
    });
    const isDepKey = (k) => { const nk = normKey(k); return nk ? (depKeys.has(nk) || (!activeOverride.has(nk) && !hasField && DEPRECATED_KEYS.has(nk))) : false; };
    return { depCount, depKeys, depIndexMap, isDepKey };
  }
  function buildDepRoleMap(data) {
    const map = new Map();
    (Array.isArray(data && data.by_role) ? data.by_role : []).forEach((r) => {
      const rk = isDepFlag(r) ? normKey(r && (r.key ?? r.role ?? r.id ?? r.r)) : "";
      if (rk && !map.has(rk)) map.set(rk, map.size);
    });
    return map;
  }
  function isDepCohort(obj, view, depCtx) {
    if (!obj || typeof obj !== "object") return false;
    if (hasExplicitDepField(obj)) return isDepFlag(obj);
    return view === "models" ? (isDepFlag(obj) || depCtx.isDepKey(obj.key ?? obj.model_key ?? obj.id ?? obj.m)) : isDepFlag(obj);
  }
  function isDepRun(run, depCtx, depRoleMap, includeDepRole = true) {
    if (!run || typeof run !== "object") return false;
    if (run.dep || isDepFlag(run)) return true;
    const mk = run.m ?? run.model_key ?? run.model;
    return Boolean((mk && depCtx.isDepKey(mk)) || (includeDepRole && depRoleMap.has(normKey(run.r ?? run.role))));
  }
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
  function buildPlotData(data, depCtx, depRoleMap) {
    if (state.showDeprecated) return data;
    const em = data.effort_medians && typeof data.effort_medians === "object"
      ? Object.assign({}, data.effort_medians, { models: filterEffortList(data.effort_medians.models, "models", depCtx, depRoleMap), subagents: filterEffortList(data.effort_medians.subagents, "subagents", depCtx, depRoleMap) })
      : data.effort_medians;
    const next = Object.assign({}, data, {
      by_model: (Array.isArray(data.by_model) ? data.by_model : []).filter((m) => !isDepCohort(m, "models", depCtx)),
      by_role: (Array.isArray(data.by_role) ? data.by_role : []).filter((r) => !isDepCohort(r, "subagents", depCtx)),
      runs: (Array.isArray(data.runs) ? data.runs : []).filter((r) => !isDepRun(r, depCtx, depRoleMap, true)),
      effort_medians: em,
    });
    if (Array.isArray(data.model_runs)) next.model_runs = data.model_runs.filter((r) => !isDepRun(r, depCtx, depRoleMap, false));
    return next;
  }

  function formatDurationMin(dm) {
    const n = finOrNull(dm);
    if (n == null || n < 0) return "\u2014";
    const totalSec = Math.round(n * 60);
    if (totalSec < 60) return `${totalSec}s`;
    if (totalSec < 3600) { const m = Math.floor(totalSec / 60), s = totalSec % 60; return s > 0 ? `${m}m ${s}s` : `${m}m`; }
    const h = Math.floor(totalSec / 3600), m = Math.floor((totalSec % 3600) / 60);
    return m > 0 ? `${h}h ${m}m` : `${h}h`;
  }
  function buildSessionColorMap(rows, effView) {
    const map = new Map();
    if (effView !== "sessions") return map;
    rows.forEach((r, idx) => {
      const slot = r.color_slot != null && Number.isFinite(Number(r.color_slot)) ? Math.trunc(Number(r.color_slot)) : idx;
      map.set(r.key, typeof V9.getSeriesColor === "function" ? V9.getSeriesColor(slot) : "var(--accent-primary)");
    });
    return map;
  }
  function getColor(key, view, item) {
    const bk = baseKeyOf(key), v = view === "sessions" || VALID_VIEWS.has(view) ? view : state.view, nk = normKey(bk), itemDep = isDepFlag(item);
    if (v === "projects") {
      if (V9.ProjectPalette?.resolveProjectColor) {
        return V9.ProjectPalette.resolveProjectColor(lastBundle, bk, { row: item, extraRows: activeProjectRows });
      }
      return V9.UiShared?.resolveProjectColor ? V9.UiShared.resolveProjectColor(lastBundle, bk, item) : "var(--v9-sunset-muted, var(--text-muted))";
    }
    if (v === "sessions") {
      if (activeEntityColorMap.has(bk)) return activeEntityColorMap.get(bk);
      return typeof V9.getSeriesColor === "function" ? V9.getSeriesColor(item?.color_slot ?? 0) : "var(--accent-primary)";
    }
    if (v === "models" ? (itemDep || activeDepCtx.isDepKey(bk)) : (itemDep || activeDepRoleMap.has(nk))) {
      const idxKey = v === "subagents" && itemDep && item && item.m ? normKey(item.m) : nk;
      const map = activeDepCtx.depIndexMap.has(idxKey) ? activeDepCtx.depIndexMap : activeDepRoleMap;
      return `var(--v9-dep-${(map.has(idxKey) ? map.get(idxKey) : 0) % 4}, var(--text-muted))`;
    }
    if (v === "models") return typeof V9.getModelColor === "function" ? V9.getModelColor(bk) : "var(--accent-primary)";
    return typeof V9.getRolePoolColor === "function" ? V9.getRolePoolColor(bk) : "var(--accent-primary)";
  }
  function countEffortTiers(data, effView, depCtx, depRoleMap) {
    const view = effView || (state.view === "projects" && lastBundle?.project_scope ? "sessions" : state.view);
    let src = data && data.effort_medians && data.effort_medians[view];
    if (!src) return 0;
    if (!state.showDeprecated && (view === "models" || view === "subagents")) {
      src = filterEffortList(src, view, depCtx || buildDepContext(data), depRoleMap || buildDepRoleMap(data));
    }
    const list = Array.isArray(src) ? src : (typeof src === "object" ? Object.keys(src).map((k) => {
      const val = src[k];
      return val && typeof val === "object" ? Object.assign({ effort: k }, val) : null;
    }) : []);
    const tiers = new Set();
    list.forEach((it) => {
      if (!it || typeof it !== "object") return;
      const eff = normEffort(it.effort ?? it.effort_tier ?? it.tier);
      if (eff in EFF_ORDER && (Number(it.runs || 0) || 0) > 0) tiers.add(eff);
    });
    return tiers.size;
  }
  function getEffectiveDifficulty(data, effView, depCtx, depRoleMap) {
    const d = data !== undefined ? data : (lastBundle && lastBundle.speed_first_pass);
    const v = effView || (state.view === "projects" && lastBundle?.project_scope ? "sessions" : state.view);
    return state.difficulty === "split" && countEffortTiers(d, v, depCtx, depRoleMap) >= 2 ? "split" : "combined";
  }
  function normEffort(raw) {
    const s = String(raw == null ? "" : raw).trim().toLowerCase();
    if (!s) return "";
    return s === "l" || s === "low" ? "L" : (s === "m" || s === "med" || s === "medium" ? "M" : (s === "h" || s === "high" || s === "xhigh" || s === "xh" ? "H" : s.slice(0, 1).toUpperCase()));
  }
  function formatRecentModelsText(rm) {
    if (!rm) return "";
    if (typeof rm === "string") return rm.trim();
    const out = [], seen = new Set();
    const pushItem = (x) => { const txt = typeof x === "string" ? x.trim() : String(x?.label || x?.short_label || x?.model_key || "").trim(); if (txt && !seen.has(txt)) { seen.add(txt); out.push(txt); } };
    if (Array.isArray(rm)) { rm.forEach(pushItem); return out.join(", "); }
    if (typeof rm === "object") [rm["5h"], rm["7d"], ...Object.values(rm)].forEach((v) => { if (Array.isArray(v)) v.forEach(pushItem); else if (typeof v === "string") pushItem(v); });
    return out.join(", ");
  }
  function resolveContextText(r, effView) {
    if (effView === "models") return String(r.active_roles_summary || (Array.isArray(r.active_roles) && r.active_roles.length ? r.active_roles.join(", ") : "") || "\u2014").trim();
    if (effView === "projects") return String(r.top_roles_summary || (Array.isArray(r.top_roles) && r.top_roles.length ? r.top_roles.join(", ") : "") || r.active_models_summary || r.model_label || "\u2014").trim();
    if (effView === "sessions") return String(r.active_models_summary || r.model_label || r.dominant_model_label || r.dominant_model_key || "\u2014").trim();
    return String(r.model_label || formatRecentModelsText(r.recent_models) || r.dominant_model_label || r.dominant_model_key || "\u2014").trim();
  }
  function normalizeRow(raw, effView, depCtx, keyOverride) {
    const r = raw && typeof raw === "object" ? raw : {};
    const entityKey = String(r.key ?? r.project_id ?? r.conversation_id ?? r.role ?? r.model_key ?? r.id ?? "").trim();
    const eff = normEffort(r.effort ?? r.effort_tier ?? r.effort_badge ?? r.tier);
    const rawLbl = r.label || r.role_label || r.model_label || (effView === "models" && V9.UiShared?.normalizeModelLabel ? V9.UiShared.normalizeModelLabel(r) : "") || entityKey;
    return Object.assign({}, r, {
      key: keyOverride || entityKey, entityKey, tier: eff, label: String(rawLbl || "\u2014").trim(), effort: eff,
      deprecated: effView === "projects" || effView === "sessions" ? false : isDepCohort(r, effView, depCtx),
      clean_pct: finOrNull(r.clean_pct ?? r.first_pass_clean_pct), cache_pct: finOrNull(r.cache_pct ?? r.cache_hit_pct ?? r.cache_hit_rate_pct),
      clean_5h_pct: finOrNull(r.clean_5h_pct ?? r.horizons?.["5h"]?.clean_pct ?? r.last_5h?.clean_pct),
      clean_7d_pct: finOrNull(r.clean_7d_pct ?? r.horizons?.["7d"]?.clean_pct ?? r.last_7d?.clean_pct),
      runs: Math.max(0, Number(r.runs || 0) || 0), rework_runs: Math.max(0, Number(r.rework_runs ?? r.rework_count ?? 0) || 0),
      avg_steps: finOrNull(r.avg_steps ?? r.steps_per_run ?? r.avg_steps_per_run),
      sps: finOrNull(r.sec_per_step ?? r.sps ?? r.median_sec_per_step ?? r.avg_sec_per_step),
      dur_min: finOrNull(r.median_dur_min ?? r.dur_min ?? r.median_run_min ?? r.median_duration_min),
      contextText: resolveContextText(r, effView),
    });
  }
  function buildSplitRows(data, effView, allBaseRows, fallbackRows, depCtx) {
    const src = data.effort_medians && data.effort_medians[effView];
    const rawList = Array.isArray(src) ? src : (src && typeof src === "object" ? Object.keys(src).map((k) => Object.assign({ effort: k }, src[k])) : []);
    const baseMap = new Map(allBaseRows.map((r) => [r.key, r])), out = [];
    rawList.forEach((it) => {
      if (!it || typeof it !== "object") return;
      const entityKey = String(it.key ?? it.project_id ?? it.conversation_id ?? it.role ?? it.model_key ?? it.id ?? "").trim();
      const eff = normEffort(it.effort ?? it.effort_tier ?? it.tier);
      if (!entityKey || !(eff in EFF_ORDER)) return;
      const base = baseMap.get(entityKey);
      const isDep = effView === "projects" || effView === "sessions" ? false : (base ? base.deprecated : isDepCohort(it, effView, depCtx));
      if (!state.showDeprecated && isDep) return;
      const baseLbl = base ? base.label : String(it.label || entityKey).replace(/\s*\([LMH]\)\s*$/, "").trim();
      const merged = Object.assign({}, base || {}, it, {
        key: entityKey, label: baseLbl, effort: eff, deprecated: isDep, horizons: it.horizons || null,
        clean_5h_pct: finOrNull(it.clean_5h_pct ?? it.horizons?.["5h"]?.clean_pct ?? it.last_5h?.clean_pct),
        clean_7d_pct: finOrNull(it.clean_7d_pct ?? it.horizons?.["7d"]?.clean_pct ?? it.last_7d?.clean_pct),
        last_5h: it.last_5h || null, last_7d: it.last_7d || null,
      });
      out.push(normalizeRow(merged, effView, depCtx, `${entityKey}::${eff}`));
    });
    return out.length ? out : fallbackRows.slice();
  }
  function ensureSpeedSort(tableId) {
    const TS = V9.TableSort;
    if (!TS) return localSortMap[tableId] || (localSortMap[tableId] = { key: "runs", dir: "desc" });
    const st = (V9.state = V9.state || {});
    if (!st.tableSort || typeof st.tableSort !== "object") st.tableSort = {};
    if (!st.tableSort[tableId]) st.tableSort[tableId] = { key: "runs", dir: "desc" };
    return TS.getSort(tableId);
  }
  function sortRows(rows, tableId) {
    const cur = ensureSpeedSort(tableId), asc = cur.dir === "asc", miss = asc ? Number.MAX_SAFE_INTEGER : -1;
    const numOrMiss = (v) => (v != null && Number.isFinite(v) ? v : miss);
    const extractors = {
      label: { type: "text", get: (r) => r.label }, clean_pct: (r) => numOrMiss(r.clean_pct), cache_pct: (r) => numOrMiss(r.cache_pct),
      runs: (r) => r.runs, rework_runs: (r) => r.rework_runs, avg_steps: (r) => numOrMiss(r.avg_steps),
      context: { type: "text", get: (r) => r.contextText }, sps: (r) => numOrMiss(r.sps), dur_min: (r) => numOrMiss(r.dur_min),
    };
    const sortSlice = (slice) => {
      if (V9.TableSort?.sortItems) return V9.TableSort.sortItems(slice, tableId, extractors);
      const spec = extractors[cur.key];
      if (!spec) return slice.slice();
      const isText = typeof spec === "object" && spec.type === "text", getVal = isText ? spec.get : spec, factor = asc ? 1 : -1;
      return slice.slice().sort((a, b) => (isText ? String(getVal(a)).localeCompare(String(getVal(b))) : (Number(getVal(a)) - Number(getVal(b)))) * factor || ((EFF_ORDER[a.tier] ?? 9) - (EFF_ORDER[b.tier] ?? 9)));
    };
    return cur.key === "runs" ? sortSlice(rows.filter((r) => !r.deprecated)).concat(sortSlice(rows.filter((r) => r.deprecated))) : sortSlice(rows);
  }

  function buildHeaderHtml(totalRuns, rowCount, effView, scoped, effDiff) {
    const meta = VIEW_META[effView] || VIEW_META.subagents;
    const unitWord = effDiff === "split" ? (rowCount === 1 ? "tier" : "tiers") : (rowCount === 1 ? meta.unit1 : meta.unitN);
    const subText = totalRuns > 0 ? `${fmtNum(totalRuns)} runs \u00b7 ${rowCount} ${unitWord}` : "0 runs";
    const tabs = [
      { key: "models", value: "models", label: "Models", title: "Models" },
      { key: "subagents", value: "subagents", label: "Subagents", title: "Subagents" },
      { key: scoped ? "sessions" : "projects", value: "projects", label: scoped ? "Sessions" : "Projects", title: scoped ? "Sessions" : "Projects" },
    ];
    const switcherHtml = V9.ProjectPalette?.buildEntitySwitcherHtml
      ? V9.ProjectPalette.buildEntitySwitcherHtml(tabs, state.view, {
        className: "v9-caret-seg v9-speed-view-seg", btnClass: "v9-seg-btn", activeClass: "active",
        dataAttr: "data-speed-view", role: null, ariaLabel: "Breakdown view",
      }).replace(/^<div /, '<div role="group" ')
      : `<div class="v9-caret-seg v9-speed-view-seg" role="group" aria-label="Breakdown view">${tabs.map((t) => {
        const isAct = state.view === t.value;
        return `<button type="button" class="v9-seg-btn${isAct ? " active" : ""}" data-speed-view="${esc(t.value)}" aria-pressed="${isAct}" aria-label="${esc(t.title)}" title="${esc(t.title)}"><span class="v9-entity-tab-lbl">${esc(t.label)}</span></button>`;
      }).join("")}</div>`;
    return `<div class="v9-card-head v9-speed-head">
      <div class="v9-speed-head-left"><h2 id="v9SpeedTitle" class="v9-card-title"><span class="v9-title-full">${esc(meta.title)}</span><span class="v9-title-short">${esc(meta.shortTitle)}</span></h2><span id="v9SpeedSub" class="v9-card-sub">${esc(subText)}</span></div>
      <div class="v9-speed-head-right">${switcherHtml}</div>
    </div>`;
  }

  function renderCleanCellHtml(row, color) {
    if (row.clean_pct == null) {
      return `<div class="v9-fp-bar is-empty" title="No editable runs in window"><span class="v9-fp-track" aria-hidden="true"><span class="v9-fp-rail"><span class="v9-fp-guide-94" style="inset-inline-start:76.0%"></span><span class="v9-fp-endcap"></span></span></span><span class="v9-fp-val v9-mono-num">\u2014</span></div>`;
    }
    const cleanPos = toPos(row.clean_pct);
    const tipParts = [`First-Pass Clean: ${row.clean_pct.toFixed(1)}%`];
    let leaders = "";
    let carets = "";
    if (row.clean_5h_pct != null) {
      const p5 = toPos(row.clean_5h_pct);
      const lo = Math.min(cleanPos, p5);
      const hi = Math.max(cleanPos, p5);
      tipParts.push(`5h: ${row.clean_5h_pct.toFixed(1)}%`);
      leaders += `<span class="v9-fp-leader-5h" style="inset-inline-start:${lo.toFixed(1)}%;inline-size:${(hi - lo).toFixed(1)}%" aria-hidden="true"></span>`;
      carets += `<span class="v9-fp-caret-5h" style="inset-inline-start:${p5.toFixed(1)}%" aria-hidden="true">${CARET_5H_SVG}</span>`;
    }
    if (row.clean_7d_pct != null) {
      const p7 = toPos(row.clean_7d_pct);
      const lo = Math.min(cleanPos, p7);
      const hi = Math.max(cleanPos, p7);
      tipParts.push(`7d: ${row.clean_7d_pct.toFixed(1)}%`);
      leaders += `<span class="v9-fp-leader-7d" style="inset-inline-start:${lo.toFixed(1)}%;inline-size:${(hi - lo).toFixed(1)}%" aria-hidden="true"></span>`;
      carets += `<span class="v9-fp-caret-7d" style="inset-inline-start:${p7.toFixed(1)}%" aria-hidden="true">${CARET_7D_SVG}</span>`;
    }
    const tip = tipParts.join(" \u00b7 ");
    const barStyle = `inline-size:${cleanPos.toFixed(1)}%;background:${safeCol(color)}`;
    return `<div class="v9-fp-bar" title="${esc(tip)}" aria-label="${esc(tip)}"><span class="v9-fp-track" role="img" aria-label="${esc(tip)}"><span class="v9-fp-rail"><span class="v9-fp-fill" style="${esc(barStyle)}"></span><span class="v9-fp-guide-94" style="inset-inline-start:76.0%" aria-hidden="true"></span><span class="v9-fp-endcap" aria-hidden="true"></span>${leaders}${carets}</span></span><span class="v9-fp-val v9-mono-num">${row.clean_pct.toFixed(1)}%</span></div>`;
  }

  function thHtml(tableId, colKey, label, colAttr, opts) {
    if (V9.TableSort?.thHtml) {
      return V9.TableSort.thHtml(tableId, colKey, label, opts).replace("<th ", `<th data-col="${esc(colAttr)}" `);
    }
    const cls = opts?.cls ? ` class="${esc(opts.cls)}"` : "";
    return `<th scope="col" data-col="${esc(colAttr)}"${cls}><button type="button" class="v9-th-sort" data-sort-table="${esc(tableId)}" data-sort-key="${esc(colKey)}"><span class="v9-th-lbl">${esc(label)}</span></button></th>`;
  }

  function formatAvgSteps(val) {
    if (val == null) return "\u2014";
    return val >= 100 ? fmtNum(val) : (Number.isInteger(val) ? String(val) : val.toFixed(1));
  }

  function buildBridgeBarHtml(data, depCount, effView, effDiff, tierCount, effPreset) {
    const cacheOk = isCacheAvailable(data);
    const presetOpts = PRESETS.filter((p) => p.id !== "cache" || cacheOk).map((p) => `<option value="${esc(p.id)}"${p.id === effPreset ? " selected" : ""}>${esc(p.label)}</option>`).join("");
    const presetSel = `<span class="v9-bridge-select-wrap"><select class="v9-bridge-select" data-speed-preset-select="1" aria-label="Plot purpose">${presetOpts}</select><svg class="v9-bridge-select-chev" width="10" height="6" viewBox="0 0 10 6" fill="none" aria-hidden="true"><path d="M1.5 1.25L5 4.75L8.5 1.25" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/></svg></span>`;
    const ovBtn = (k, lbl) => `<button type="button" class="v9-seg-btn v9-speed-seg-btn${state.overlay === k ? " active" : ""}" data-speed-overlay="${k}" aria-pressed="${state.overlay === k}">${esc(lbl)}</button>`;
    const ovSeg = `<div class="v9-caret-seg v9-speed-overlay-seg" role="group" aria-label="Plot overlay">${ovBtn("scatter", "Age")}${ovBtn("spread", "Spread")}${ovBtn("off", "Off")}</div>`;
    const diffBtn = (k, lbl) => `<button type="button" class="v9-seg-btn v9-speed-seg-btn${effDiff === k ? " active" : ""}" data-speed-diff="${k}" aria-pressed="${effDiff === k}">${esc(lbl)}</button>`;
    const diffSeg = tierCount >= 2 ? `<div class="v9-caret-seg v9-speed-diff-seg" role="group" aria-label="Difficulty breakout">${diffBtn("combined", "Combined")}${diffBtn("split", "L-M-H")}</div>` : "";
    const depTitle = `${state.showDeprecated ? "Hide" : "Show"} ${depCount} deprecated ${depCount === 1 ? "model" : "models"}`;
    const depBtn = (effView === "models" || effView === "subagents") && depCount > 0 ? `<button type="button" class="v9-ghost-btn v9-ghost-btn-sm v9-speed-dep-btn${state.showDeprecated ? " active is-active" : ""}" data-speed-dep-toggle="1" aria-pressed="${state.showDeprecated}" title="${esc(depTitle)}">Deprecated (${depCount})</button>` : "";
    const resetBtn = state.soloKey ? '<button type="button" class="v9-ghost-btn v9-ghost-btn-sm v9-speed-reset-btn" data-speed-reset="1">Show All</button>' : "";
    const glyphLeg = effDiff === "split" && state.overlay === "scatter"
      ? '<span class="v9-speed-diff-legend" aria-label="Difficulty dot markers"><span class="v9-speed-leg-item"><span class="v9-speed-diff-glyph is-h" aria-hidden="true"></span>H</span><span class="v9-speed-leg-item"><span class="v9-speed-diff-glyph is-m" aria-hidden="true"></span>M</span><span class="v9-speed-leg-item"><span class="v9-speed-diff-glyph is-l" aria-hidden="true"></span>L</span></span>' : "";
    return `<div class="v9-speed-bridge-bar" role="group" aria-label="Plot controls">${presetSel}${ovSeg}${diffSeg}${depBtn}${resetBtn}${glyphLeg}</div>`;
  }
  function renderTableHtml(rows, tableId, effView, effPreset) {
    const meta = VIEW_META[effView] || VIEW_META.subagents, pCol = getPreset(effPreset || state.preset).highlightCol;
    const colCls = (base, key) => (pCol === key ? `${base} is-preset-col` : base);
    const headHtml = [
      thHtml(tableId, "label", meta.col1, meta.attr1, { type: "text" }),
      thHtml(tableId, "clean_pct", "First-Pass Clean", "clean_pct", { cls: colCls("v9-speed-col-clean", "clean_pct") }),
      thHtml(tableId, "cache_pct", "Cache %", "cache_pct", { cls: colCls("num", "cache_pct") }),
      thHtml(tableId, "runs", "Runs", "runs", { cls: colCls("num", "runs") }),
      thHtml(tableId, "rework_runs", "Rework", "rework_runs", { cls: colCls("num", "rework_runs") }),
      thHtml(tableId, "avg_steps", "Avg Steps", "avg_steps", { cls: colCls("num", "avg_steps") }),
      thHtml(tableId, "context", meta.ctxHdr, "context", { type: "text" }),
      thHtml(tableId, "sps", "Sec / Step", "sps", { cls: colCls("num", "sps") }),
      thHtml(tableId, "dur_min", "Median Run", "dur_min", { cls: colCls("num", "dur_min") }),
    ].join("");
    const bodyHtml = rows.length ? rows.map((row) => {
      const col = safeCol(getColor(row.entityKey || row.key, effView, row));
      const isSolo = Boolean(state.soloKey && (state.soloKey === row.key || (!state.soloKey.includes("::") && state.soloKey === row.entityKey)));
      const rowCls = ["v9-row-click", "va-row-compact", isSolo ? "is-solo" : (state.soloKey ? "is-dim" : ""), row.deprecated ? "is-deprecated" : ""].filter(Boolean).join(" ");
      const depBadge = row.deprecated ? ' <span class="v9-speed-dep-badge" title="Deprecated model">dep</span>' : "";
      const effBadge = row.effort ? ` <span class="v9-speed-effort-badge" data-effort="${esc(row.effort)}" title="Effort tier: ${esc(row.effort)}">${esc(row.effort)}</span>` : "";
      return `<tr class="${rowCls}" data-speed-key="${esc(row.key)}" tabindex="0" data-solo="${isSolo ? "1" : "0"}"><td data-col="entity" class="v9-cell-nowrap"><span class="v9-speed-swatch" style="background:${esc(col)}" aria-hidden="true"></span><span class="v9-cell-main v9-speed-entity-lbl" title="${esc(row.label)}">${esc(row.label)}</span>${depBadge}${effBadge}</td><td data-col="clean_pct" class="${colCls("v9-speed-col-clean v9-cell-nowrap", "clean_pct")}">${renderCleanCellHtml(row, col)}</td><td data-col="cache_pct" class="${colCls("num v9-mono-num v9-cell-nowrap", "cache_pct")}">${esc(row.cache_pct != null ? `${row.cache_pct.toFixed(1)}%` : "\u2014")}</td><td data-col="runs" class="${colCls("num v9-mono-num v9-cell-nowrap", "runs")}">${fmtNum(row.runs)}</td><td data-col="rework_runs" class="${colCls("num v9-mono-num v9-cell-nowrap", "rework_runs")}">${fmtNum(row.rework_runs)}</td><td data-col="avg_steps" class="${colCls("num v9-mono-num v9-cell-nowrap", "avg_steps")}">${esc(formatAvgSteps(row.avg_steps))}</td><td data-col="context" class="v9-cell-nowrap v9-speed-context-cell" title="${esc(row.contextText)}">${esc(row.contextText)}</td><td data-col="sps" class="${colCls("num v9-mono-num v9-cell-nowrap", "sps")}">${esc(row.sps != null ? `${row.sps.toFixed(1)}s` : "\u2014")}</td><td data-col="dur_min" class="${colCls("num v9-mono-num v9-cell-nowrap", "dur_min")}">${esc(formatDurationMin(row.dur_min))}</td></tr>`;
    }).join("") : `<tr class="v9-empty-row"><td colspan="9" class="v9-cell-sub">${esc(meta.empty)}</td></tr>`;
    return `<div class="va-table-wrap v9-table-scroll v9-speed-table-wrap" tabindex="0" role="region" aria-label="Speed and first-pass success breakdown"><table class="v9-table booktabs v9-speed-table" data-v9-table="${esc(tableId)}"><thead><tr>${headHtml}</tr></thead><tbody>${bodyHtml}</tbody></table></div>`;
  }
  function renderFooterLegendHtml(bucketLabel, showDepNote, effPreset, showContours) {
    const bl = typeof bucketLabel === "string" ? bucketLabel.trim() : "";
    const sliceHtml = bl === "6h" || bl === "1d" || bl === "7d" ? `<span class="v9-speed-leg-item">${esc(bl)} slices</span>` : "";
    const on = showContours !== false;
    const eqHtml = effPreset === "cache" ? `<span class="v9-speed-leg-sep" aria-hidden="true">\u00b7</span><span class="v9-speed-leg-item"><button type="button" class="v9-speed-contour-toggle${on ? " is-on" : ""}" data-speed-contours-toggle="1" aria-pressed="${on ? "true" : "false"}" title="Show or hide dashed Uncached Equivalent contour curves and labels"><span class="v9-speed-leg-contour" aria-hidden="true"></span>Contours</button><span>Uncached equivalent (cached = 10%)</span></span>` : "";
    const depHtml = showDepNote ? '<span class="v9-speed-leg-sep" aria-hidden="true">\u00b7</span><span class="v9-speed-leg-item"><span class="v9-speed-dep-badge" aria-hidden="true">dep</span>dashed = deprecated</span>' : "";
    return `<div class="v9-speed-foot-legend" role="note" aria-label="Speed and first-pass legend"><span class="v9-speed-leg-item"><span class="v9-speed-leg-dot is-5h" aria-hidden="true"></span>0\u20135h (95%)</span><span class="v9-speed-leg-item"><span class="v9-speed-leg-dot is-7d" aria-hidden="true"></span>5h\u20137d (45%)</span><span class="v9-speed-leg-item"><span class="v9-speed-leg-dot is-old" aria-hidden="true"></span>older (16%)</span>${sliceHtml}${eqHtml}<span class="v9-speed-leg-sep" aria-hidden="true">\u00b7</span><span class="v9-speed-leg-item"><span class="v9-speed-leg-ring is-low" title="Low effort median">L</span><span class="v9-speed-leg-ring is-med" title="Medium effort median">M</span><span class="v9-speed-leg-ring is-high" title="High effort median">H</span>effort rings</span><span class="v9-speed-leg-sep" aria-hidden="true">\u00b7</span><span class="v9-speed-leg-item v9-speed-leg-trend" title="Solo trend vector from Span to 7d to 5h"><span class="v9-speed-trend-ring is-span" aria-hidden="true"></span><span class="v9-speed-trend-line" aria-hidden="true"></span><span class="v9-speed-trend-ring is-7d" aria-hidden="true"></span><span class="v9-speed-trend-arrow" aria-hidden="true"></span><span class="v9-speed-trend-ring is-5h" aria-hidden="true"></span><span class="v9-speed-trend-lbl">Span -&gt; 7d -&gt; 5h</span></span><span class="v9-speed-leg-sep" aria-hidden="true">\u00b7</span><span class="v9-speed-leg-item"><span class="v9-speed-leg-guide" aria-hidden="true"></span>94% guide</span><span class="v9-speed-leg-item"><span class="v9-lg-sw is-cal5h" aria-hidden="true">${CARET_5H_SVG}</span>5h caret</span><span class="v9-speed-leg-item"><span class="v9-lg-sw is-cal7d" aria-hidden="true">${CARET_7D_SVG}</span>7d caret</span>${depHtml}<span class="v9-lg-hint">Tap row or ring to solo</span></div>`;
  }
  function rerenderActive(focusSpec) {
    render((V9.state && V9.state.bundle) || lastBundle);
    if (!focusSpec || typeof document === "undefined") return;
    const card = document.getElementById("v9SpeedCard");
    if (!card) return;
    if (typeof focusSpec === "object" && focusSpec.focusKey) Array.from(card.querySelectorAll("tbody tr[data-speed-key]")).find((tr) => tr.getAttribute("data-speed-key") === focusSpec.focusKey)?.focus?.();
    else if (typeof focusSpec === "string") card.querySelector?.(focusSpec)?.focus?.();
  }
  function toggleSolo(key, fromKey) {
    updateState({ soloKey: state.soloKey === key ? "" : key, popoverId: "" });
    rerenderActive(fromKey && key ? { focusKey: key } : null);
  }
  function bindCardEvents(cardEl, tableId, rowCount) {
    cardEl.querySelectorAll("[data-speed-view]").forEach((btn) => btn.addEventListener("click", () => {
      const next = btn.getAttribute("data-speed-view");
      if (VALID_VIEWS.has(next) && next !== state.view) { updateState({ view: next, popoverId: "" }); rerenderActive(`[data-speed-view="${next}"]`); }
    }));
    cardEl.querySelectorAll("[data-speed-overlay]").forEach((btn) => btn.addEventListener("click", () => {
      const next = btn.getAttribute("data-speed-overlay");
      if (VALID_OVERLAYS.has(next) && next !== state.overlay) { updateState({ overlay: next, popoverId: "" }); rerenderActive(`[data-speed-overlay="${next}"]`); }
    }));
    cardEl.querySelectorAll("[data-speed-preset-select]").forEach((sel) => sel.addEventListener("change", () => {
      const next = sel.value;
      if (VALID_PRESETS.has(next) && next !== state.preset) { updateState({ preset: next, popoverId: "" }); rerenderActive("[data-speed-preset-select]"); }
    }));
    cardEl.querySelectorAll("[data-speed-diff]").forEach((btn) => btn.addEventListener("click", () => {
      const next = btn.getAttribute("data-speed-diff");
      if (!VALID_DIFFS.has(next) || next === state.difficulty) return;
      updateState({ difficulty: next, soloKey: next === "combined" ? baseKeyOf(state.soloKey) : "", popoverId: "" });
      rerenderActive(`[data-speed-diff="${next}"]`);
    }));
    cardEl.querySelectorAll("[data-speed-dep-toggle]").forEach((btn) => btn.addEventListener("click", () => {
      updateState({ showDeprecated: !state.showDeprecated, popoverId: "" }); rerenderActive('[data-speed-dep-toggle="1"]');
    }));
    cardEl.querySelectorAll("[data-speed-contours-toggle]").forEach((btn) => btn.addEventListener("click", () => {
      updateState({ showContours: !state.showContours }); rerenderActive('[data-speed-contours-toggle="1"]');
    }));
    cardEl.querySelectorAll("[data-speed-reset]").forEach((btn) => btn.addEventListener("click", () => { updateState({ soloKey: "", popoverId: "" }); rerenderActive(); }));
    cardEl.querySelectorAll("tbody tr[data-speed-key]").forEach((tr) => {
      tr.addEventListener("click", () => toggleSolo(tr.getAttribute("data-speed-key") || "", false));
      tr.addEventListener("keydown", (ev) => { if (ev.key === "Enter" || ev.key === " ") { ev.preventDefault(); toggleSolo(tr.getAttribute("data-speed-key") || "", true); } });
    });
    const table = cardEl.querySelector(`table[data-v9-table="${tableId}"]`);
    if (table && V9.TableSort?.bindSortHeaders) V9.TableSort.bindSortHeaders(table, tableId, () => rerenderActive(), () => rowCount);
  }
  const disposePlotHost = (cardEl) => { if (cardEl) V9.SpeedPlot?.dispose?.(cardEl.querySelector?.("#v9SpeedPlotHost")); };
  const attachPlotHelp = (cardEl) => { V9.PlotHelp?.attach?.("speed", cardEl.querySelector ? cardEl.querySelector("#v9SpeedTitle") : document.getElementById("v9SpeedTitle")); };
  function render(bundle) {
    lastBundle = bundle;
    const cardEl = typeof document !== "undefined" && document.getElementById ? document.getElementById("v9SpeedCard") : null;
    if (!cardEl) return;
    const data = bundle && bundle.speed_first_pass, scoped = Boolean(bundle && bundle.project_scope);
    const effView = state.view === "projects" && scoped ? "sessions" : state.view, meta = VIEW_META[effView] || VIEW_META.subagents;
    const hasData = data && (data.total_runs || data.model_total_runs || (Array.isArray(data.by_project) && data.by_project.length) || (Array.isArray(data.by_session) && data.by_session.length));
    if (!hasData) {
      activeDepCtx = emptyDepCtx(); activeDepRoleMap = new Map(); activeEntityColorMap = new Map(); activeProjectRows = [];
      disposePlotHost(cardEl);
      cardEl.innerHTML = `${buildHeaderHtml(0, 0, effView, scoped, "combined")}<div class="v9-speed-empty" role="status">${esc(meta.empty)}</div>`;
      attachPlotHelp(cardEl);
      bindCardEvents(cardEl, `speed_${effView}`, 0);
      return;
    }
    activeDepCtx = buildDepContext(data); activeDepRoleMap = buildDepRoleMap(data);
    const rawList = effView === "models" ? data.by_model : (effView === "projects" ? data.by_project : (effView === "sessions" ? data.by_session : data.by_role));
    const allBaseRows = (Array.isArray(rawList) ? rawList : []).map((r) => normalizeRow(r, effView, activeDepCtx)).filter((r) => r.key);
    const isModelOrRole = effView === "models" || effView === "subagents";
    const baseRows = state.showDeprecated || !isModelOrRole ? allBaseRows : allBaseRows.filter((r) => !r.deprecated);
    activeProjectRows = effView === "projects" ? baseRows : [];
    activeEntityColorMap = buildSessionColorMap(baseRows, effView);
    const tierCount = countEffortTiers(data, effView, activeDepCtx, activeDepRoleMap);
    const effDiff = state.difficulty === "split" && tierCount >= 2 ? "split" : "combined";
    const effPreset = getEffectivePreset(data), activePreset = getPreset(effPreset);
    const displayRows = effDiff === "split" ? buildSplitRows(data, effView, allBaseRows, baseRows, activeDepCtx) : baseRows;
    if (state.soloKey && !displayRows.some((r) => r.key === state.soloKey || r.entityKey === state.soloKey)) updateState({ soloKey: "" });
    const tableId = `speed_${effView}`; ensureSpeedSort(tableId);
    const sorted = sortRows(displayRows, tableId), excludedCount = allBaseRows.length - baseRows.length;
    const baseTotalRuns = effView === "models" && finOrNull(data.model_total_runs) != null ? Number(data.model_total_runs) : (effView === "subagents" ? Number(data.total_runs || 0) : baseRows.reduce((s, r) => s + r.runs, 0));
    const viewTotalRuns = isModelOrRole && excludedCount > 0 ? baseRows.reduce((s, r) => s + r.runs, 0) : baseTotalRuns;
    const depBtnCount = isModelOrRole ? (activeDepCtx.depCount || activeDepRoleMap.size) : 0;
    const plotData = buildPlotData(data, activeDepCtx, activeDepRoleMap);
    disposePlotHost(cardEl);
    cardEl.innerHTML = `${buildHeaderHtml(viewTotalRuns, sorted.length, effView, scoped, effDiff)}<div id="v9SpeedPlotHost" class="v9-speed-plot-shell"></div>${buildBridgeBarHtml(data, depBtnCount, effView, effDiff, tierCount, effPreset)}${renderTableHtml(sorted, tableId, effView, effPreset)}${renderFooterLegendHtml(data.bucket_label, state.showDeprecated && depBtnCount > 0, effPreset, state.showContours)}`;
    attachPlotHelp(cardEl);
    const plotHost = cardEl.querySelector ? cardEl.querySelector("#v9SpeedPlotHost") : document.getElementById("v9SpeedPlotHost");
    if (plotHost) V9.SpeedPlot?.renderPlot?.(plotHost, {
      data: plotData, bundle, rows: sorted, view: effView, overlay: state.overlay, difficulty: effDiff, plotCohortKeys: undefined,
      xKey: activePreset.xKey, yKey: activePreset.yKey, preset: activePreset.id, soloKey: state.soloKey, activePopoverId: state.popoverId, showContours: state.showContours,
      formatDuration: formatDurationMin, getColor, onSolo: (k) => toggleSolo(String(k || ""), false), onRingSolo: (k) => toggleSolo(String(k || ""), false),
      onOpenPopover: (id) => { updateState({ popoverId: String(id || "") }); }, onClosePopover: () => { updateState({ popoverId: "" }); },
    });
    bindCardEvents(cardEl, tableId, sorted.length);
  }
  function reset() {
    lastBundle = null; activeDepCtx = emptyDepCtx(); activeDepRoleMap = new Map(); activeEntityColorMap = new Map(); activeProjectRows = [];
    const cardEl = typeof document !== "undefined" && document.getElementById ? document.getElementById("v9SpeedCard") : null;
    disposePlotHost(cardEl); updateState({ popoverId: "", soloKey: "" });
    if (cardEl) cardEl.innerHTML = "";
  }
  V9.SpeedCard = { render, reset, getState, getEffectiveDifficulty, formatDurationMin };
})();
