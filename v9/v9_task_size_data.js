/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 -- Task Size Enriched Data Adapter, Palette & Drift Helpers */
((global) => {
  "use strict";

  const DEPRECATED_KEYS = Object.freeze(["argon", "flash_3_8", "gpt_oss_120b"]);
  const DEP_SET = new Set(DEPRECATED_KEYS);
  const VALID_DIMS = new Set(["models", "subagents", "projects", "sessions"]);
  const EFF_LABELS = Object.freeze({ L: "Low", M: "Med", H: "High" });
  const EFF_NORM = Object.freeze({ L: "L", LOW: "L", M: "M", MED: "M", MEDIUM: "M", H: "H", HIGH: "H", XHIGH: "H", XH: "H" });
  const ID_FIELDS = ["key", "role", "model_key", "project_id", "conversation_id", "session_id", "id"];

  const CARET_5H_SVG = '<svg width="8" height="6" viewBox="0 0 8 6" aria-hidden="true"><path d="M4 5.5L0.5 0.5H7.5L4 5.5Z" fill="currentColor"/></svg>';
  const CARET_7D_SVG = '<svg width="8" height="6" viewBox="0 0 8 6" aria-hidden="true"><path d="M4 0.7L7.3 5.3H0.7L4 0.7Z" fill="var(--bg-surface)" stroke="currentColor" stroke-width="1.2" stroke-linejoin="round"/></svg>';

  const getRoot = () => (global && global.window ? global.window : global || globalThis);
  const fin = (v) => (v != null && v !== "" && typeof v !== "boolean" && Number.isFinite(Number(v)) ? Number(v) : null);
  const posFin = (v) => { const n = fin(v); return n !== null && n > 0 ? n : null; };
  const normKey = (raw) => String(raw == null ? "" : raw).trim().toLowerCase().replace(/[\s.-]+/g, "_");
  const normEffort = (raw) => EFF_NORM[String(raw == null ? "" : raw).trim().toUpperCase()] || "";
  const isDepFlag = (o) => Boolean(o && (o.deprecated || o.is_deprecated || o.is_sunset || o.is_retired || o.dep));
  const hasExplicitDep = (o) => Boolean(o && typeof o === "object" && (o.deprecated !== undefined || o.is_deprecated !== undefined || o.is_sunset !== undefined || o.is_retired !== undefined));
  const toCleanPos = (v) => { const n = Number(v); return Number.isFinite(n) ? Math.max(0, Math.min(100, ((n - 75) / 25) * 100)) : 0; };
  const fmtInt = (n) => { const v = fin(n); return v === null ? "\u2014" : Math.max(0, Math.round(v)).toLocaleString("en-US"); };

  function extractSpsQ(src) {
    if (!src || !Array.isArray(src.sps_q) || src.sps_q.length < 5) return null;
    const q = src.sps_q.slice(0, 5).map(posFin);
    return q.some((x) => x !== null) ? q : null;
  }
  function resolvePace(primary, fallback) {
    const p = primary && typeof primary === "object" ? primary : {}, f = fallback && typeof fallback === "object" ? fallback : {};
    let spsQ = extractSpsQ(p) || extractSpsQ(f);
    const p25 = posFin(spsQ ? spsQ[1] : null) ?? posFin(p.p25_sps) ?? posFin(f.p25_sps);
    const p50 = posFin(spsQ ? spsQ[2] : null) ?? posFin(p.median_sps) ?? posFin(p.sps) ?? posFin(p.sec_per_step) ?? posFin(f.median_sps) ?? posFin(f.sps) ?? posFin(f.sec_per_step);
    const p75 = posFin(spsQ ? spsQ[3] : null) ?? posFin(p.p75_sps) ?? posFin(f.p75_sps);
    if (!spsQ && (p25 !== null || p50 !== null || p75 !== null)) {
      spsQ = [posFin(p.p10_sps ?? f.p10_sps) ?? p25, p25, p50, p75, posFin(p.p90_sps ?? f.p90_sps) ?? p75];
    }
    return { sps_q: spsQ, p25_sps: p25, p75_sps: p75, median_sps: p50 };
  }
  function mergeHorizons(rH, mH, mObj, medSps) {
    const out = {};
    for (const hk of ["span", "7d", "5h"]) {
      const rh = rH && typeof rH[hk] === "object" ? rH[hk] : null;
      const mh = (mH && typeof mH[hk] === "object" ? mH[hk] : null) || (hk === "5h" ? mObj?.last_5h : (hk === "7d" ? mObj?.last_7d : null));
      if (!rh && !mh) { out[hk] = null; continue; }
      const p50 = posFin(rh?.p50_sps) ?? posFin(rh?.sps) ?? posFin(rh?.sec_per_step) ?? posFin(mh?.p50_sps) ?? posFin(mh?.sps) ?? posFin(mh?.sec_per_step) ?? (hk === "span" ? posFin(medSps) : null);
      out[hk] = Object.assign({}, mh || {}, rh || {}, { p50_sps: p50 });
    }
    return out;
  }

  function buildDepContext(sfp) {
    const models = Array.isArray(sfp && sfp.by_model) ? sfp.by_model : [];
    const hasField = models.some(hasExplicitDep), depKeys = new Set(), activeOverride = new Set(), depIndexMap = new Map();
    let depCount = 0;
    for (let i = 0; i < models.length; i += 1) {
      const m = models[i], mk = normKey(m && (m.key ?? m.model_key ?? m.id ?? m.m));
      if (hasExplicitDep(m) ? isDepFlag(m) : DEP_SET.has(mk)) {
        if (mk && !depKeys.has(mk)) { depIndexMap.set(mk, depIndexMap.size); depKeys.add(mk); depCount += 1; }
        else if (!mk) depCount += 1;
      } else if (mk && hasExplicitDep(m)) activeOverride.add(mk);
    }
    const isDepKey = (k) => { const nk = normKey(k); return nk ? (depKeys.has(nk) || (!activeOverride.has(nk) && !hasField && DEP_SET.has(nk))) : false; };
    return { depCount, depKeys, depIndexMap, isDepKey };
  }

  function indexEntityList(list, map) {
    if (!Array.isArray(list)) return;
    for (let i = 0; i < list.length; i += 1) {
      const item = list[i];
      if (!item || typeof item !== "object") continue;
      for (let j = 0; j < ID_FIELDS.length; j += 1) {
        const rawId = item[ID_FIELDS[j]];
        if (rawId == null) continue;
        const k = String(rawId).trim(), nk = normKey(k);
        if (k && !map.has(k)) map.set(k, item);
        if (nk && !map.has(nk)) map.set(nk, item);
      }
    }
  }

  function indexEffortMedians(sfp, dim, map) {
    const src = sfp && sfp.effort_medians && sfp.effort_medians[dim];
    const list = Array.isArray(src) ? src : (src && typeof src === "object" ? Object.keys(src).map((k) => (src[k] && typeof src[k] === "object" ? Object.assign({ effort: k }, src[k]) : null)) : []);
    for (let i = 0; i < list.length; i += 1) {
      const it = list[i];
      if (!it || typeof it !== "object") continue;
      const eff = normEffort(it.effort ?? it.effort_tier ?? it.tier);
      const ent = String(it.key ?? it.role ?? it.model_key ?? it.project_id ?? it.conversation_id ?? it.id ?? "").trim();
      if (ent && eff) map.set(ent + "::" + eff, it);
    }
  }

  function mergeEffortsMap(efforts, baseKey, metaByKey) {
    if (!efforts || typeof efforts !== "object") return null;
    const out = {};
    for (const ek of ["L", "M", "H"]) {
      const sub = efforts[ek];
      if (!sub || typeof sub !== "object") continue;
      const em = metaByKey.get(baseKey + "::" + ek) || {}, pace = resolvePace(sub, em);
      out[ek] = Object.assign({}, sub, pace, {
        clean_5h_pct: fin(sub.clean_5h_pct ?? em.clean_5h_pct ?? sub.horizons?.["5h"]?.clean_pct ?? em.horizons?.["5h"]?.clean_pct ?? em.last_5h?.clean_pct),
        clean_7d_pct: fin(sub.clean_7d_pct ?? em.clean_7d_pct ?? sub.horizons?.["7d"]?.clean_pct ?? em.horizons?.["7d"]?.clean_pct ?? em.last_7d?.clean_pct),
        rework_runs: sub.retry_runs ?? em.rework_runs ?? 0,
        horizons: mergeHorizons(sub.horizons, em.horizons, em, pace.median_sps),
      });
    }
    return out;
  }

  function enrichRow(row, dim, metaByKey, depCtx) {
    const r = row && typeof row === "object" ? row : {};
    const baseKey = String(r.baseKey || r.key || "").split("::")[0].trim();
    const m = metaByKey.get(baseKey) || metaByKey.get(normKey(baseKey)) || {};
    const eff = normEffort(r.effort ?? m.effort ?? m.effort_tier ?? m.tier);
    const root = getRoot(), SS = root.AgyV9?.SubagentShared || root.V9?.SubagentShared;
    const isReg = r.is_registered !== undefined ? Boolean(r.is_registered) : (m.is_registered !== undefined ? Boolean(m.is_registered) : (dim === "subagents" && SS?.isRegisteredRole ? SS.isRegisteredRole(baseKey) : true));
    const modelKey = String(r.model_key ?? m.model_key ?? (dim === "models" ? baseKey : (m.dominant_model_key ?? m.target_model_key ?? ""))).trim();
    const isDep = dim === "models" ? Boolean(isDepFlag(r) || isDepFlag(m) || depCtx.isDepKey(modelKey || baseKey)) : Boolean(isDepFlag(r) || isDepFlag(m));
    const extraCnt = fin(r.extra_model_count ?? m.extra_model_count);
    const actSess = r.active_sessions ?? m.active_sessions ?? m.active_sessions_count ?? null;
    const actSessCnt = r.active_sessions_count ?? m.active_sessions_count ?? r.active_sessions ?? m.active_sessions ?? null;
    const pace = resolvePace(r, m);
    return Object.assign({}, r, pace, {
      baseKey,
      clean_5h_pct: fin(r.clean_5h_pct ?? m.clean_5h_pct ?? r.horizons?.["5h"]?.clean_pct ?? m.horizons?.["5h"]?.clean_pct ?? m.last_5h?.clean_pct),
      clean_7d_pct: fin(r.clean_7d_pct ?? m.clean_7d_pct ?? r.horizons?.["7d"]?.clean_pct ?? m.horizons?.["7d"]?.clean_pct ?? m.last_7d?.clean_pct),
      deprecated: isDep, is_registered: isReg,
      pool: String(r.pool ?? m.pool ?? m.pool_key ?? m.dominant_pool ?? m.vendor_family ?? "").trim(),
      effort: eff, effort_label: String(r.effort_label ?? m.effort_label ?? (eff ? EFF_LABELS[eff] || "" : "")),
      recent_models: r.recent_models ?? m.recent_models ?? null,
      extra_model_count: extraCnt !== null ? Math.max(0, Math.round(extraCnt)) : 0,
      target_model_label: String(r.target_model_label ?? m.target_model_label ?? ""),
      dominant_model_label: String(r.dominant_model_label ?? m.dominant_model_label ?? ""),
      model_label: String(r.model_label ?? m.model_label ?? ""), model_key: modelKey,
      active_roles: Array.isArray(r.active_roles) ? r.active_roles.slice() : (Array.isArray(m.active_roles) ? m.active_roles.slice() : []),
      active_roles_summary: String(r.active_roles_summary ?? m.active_roles_summary ?? ""),
      top_roles_summary: String(r.top_roles_summary ?? m.top_roles_summary ?? ""),
      active_models_summary: String(r.active_models_summary ?? m.active_models_summary ?? ""),
      latest_session_id: r.latest_session_id ?? m.latest_session_id ?? null,
      active_sessions: actSess, active_sessions_count: actSessCnt, total_sessions: r.total_sessions ?? m.total_sessions ?? null,
      color_slot: fin(r.color_slot ?? m.color_slot),
      project_id: r.project_id ?? m.project_id ?? (dim === "projects" ? baseKey : null),
      project_name: String(r.project_name ?? m.project_name ?? (dim === "projects" ? (m.label || r.label || "") : "")),
      rework_runs: r.retry_runs ?? m.rework_runs ?? 0,
      role: dim === "subagents" ? String(r.role ?? m.role ?? baseKey) : (r.role ?? m.role ?? ""),
      target_limit: posFin(r.target_limit) ?? posFin(m.target_limit) ?? null,
      cap_source: r.cap_source ?? m.cap_source ?? null,
      is_dispatcher: r.is_dispatcher !== undefined ? Boolean(r.is_dispatcher) : Boolean(m.is_dispatcher),
      spawned_children: Array.isArray(r.spawned_children) ? r.spawned_children.slice() : (fin(r.spawned_children) ?? (Array.isArray(m.spawned_children) ? m.spawned_children.slice() : fin(m.spawned_children))),
      horizons: mergeHorizons(r.horizons, m.horizons, m, pace.median_sps),
      efforts: mergeEffortsMap(r.efforts, baseKey, metaByKey),
    });
  }

  function resolveEnrichedView(bundle, dim, opts) {
    const viewDim = VALID_DIMS.has(dim) ? dim : "subagents";
    const sfp = (bundle && bundle.speed_first_pass) || bundle || {};
    const root = getRoot(), B = root.AgyV9?.TaskSizeBuckets || root.V9?.TaskSizeBuckets;
    const base = B && typeof B.resolveViewData === "function" ? B.resolveViewData(bundle, viewDim, opts) : { total_runs: 0, editable_runs: 0, timed_runs: 0, excluded_zero_step: 0, rows: [], buckets: [], top_handler_keys: [], zones: [] };
    const depCtx = buildDepContext(sfp);
    const metaByKey = new Map();
    const lists = {
      subagents: sfp.by_role,
      models: sfp.by_model,
      projects: sfp.by_project || (bundle && bundle.by_project),
      sessions: sfp.by_session || (bundle && bundle.by_session),
    };
    indexEntityList(lists[viewDim], metaByKey);
    indexEffortMedians(sfp, viewDim, metaByKey);
    const rows = (Array.isArray(base.rows) ? base.rows : []).map((r) => enrichRow(r, viewDim, metaByKey, depCtx));
    const zones = Array.isArray(base?.zones) ? base.zones : [];
    return Object.assign({}, base, { rows, zones, depCtx, metaByKey });
  }

  function filterDeprecated(rows, depCtx, showDeprecated, dim) {
    const list = Array.isArray(rows) ? rows : [];
    if (dim !== "models" || showDeprecated) return list.slice();
    return list.filter((r) => {
      if (!r || isDepFlag(r)) return false;
      const k = r.model_key || r.baseKey || r.key;
      return !(depCtx && typeof depCtx.isDepKey === "function" ? depCtx.isDepKey(k) : DEP_SET.has(normKey(k)));
    });
  }

  function expandEffortRows(rows, effortMode) {
    const list = Array.isArray(rows) ? rows : [];
    const root = getRoot(), B = root.AgyV9?.TaskSizeBuckets || root.V9?.TaskSizeBuckets;
    const srcMap = new Map();
    for (let i = 0; i < list.length; i += 1) {
      const r = list[i], bk = String((r && (r.baseKey || r.key)) || "").split("::")[0];
      if (bk && !srcMap.has(bk)) srcMap.set(bk, r);
    }
    const expanded = B && typeof B.expandEffortRows === "function" ? B.expandEffortRows(list, effortMode) : list.slice();
    return expanded.map((outRow) => {
      const baseKey = String(outRow.baseKey || String(outRow.key || "").split("::")[0]);
      const src = srcMap.get(baseKey) || {};
      const isSplit = effortMode === "split" && Boolean(outRow.effortKey);
      const eff = normEffort(outRow.effortKey || outRow.effort || src.effort);
      const effMeta = isSplit && eff && src.efforts && src.efforts[eff] ? src.efforts[eff] : null;
      const pace = isSplit ? resolvePace(outRow, effMeta) : resolvePace(outRow, src);
      const horizons = isSplit
        ? mergeHorizons(outRow.horizons, effMeta?.horizons, effMeta, pace.median_sps)
        : mergeHorizons(outRow.horizons, src.horizons, src, pace.median_sps);
      const splitClear = isSplit ? {
        sps: outRow.sps ?? null, sec_per_step: outRow.sec_per_step ?? null, dur_min: outRow.dur_min ?? null,
        rework_count: outRow.rework_count ?? null, last_5h: outRow.last_5h ?? null, last_7d: outRow.last_7d ?? null,
        clean_5h_pct: outRow.clean_5h_pct ?? null, clean_7d_pct: outRow.clean_7d_pct ?? null,
      } : null;
      return Object.assign({}, src, outRow, splitClear, pace, {
        baseKey, effort: eff,
        effort_label: eff ? (EFF_LABELS[eff] || "") : String(src.effort_label || ""),
        clean_5h_pct: isSplit ? fin(effMeta?.clean_5h_pct ?? outRow.horizons?.["5h"]?.clean_pct) : fin(src.clean_5h_pct ?? outRow.horizons?.["5h"]?.clean_pct),
        clean_7d_pct: isSplit ? fin(effMeta?.clean_7d_pct ?? outRow.horizons?.["7d"]?.clean_pct) : fin(src.clean_7d_pct ?? outRow.horizons?.["7d"]?.clean_pct),
        rework_runs: isSplit ? (outRow.retry_runs ?? effMeta?.rework_runs ?? 0) : (outRow.retry_runs ?? src.rework_runs ?? 0),
        target_limit: posFin(outRow.target_limit) ?? posFin(src.target_limit) ?? null,
        cap_source: outRow.cap_source ?? src.cap_source ?? null,
        is_dispatcher: outRow.is_dispatcher !== undefined ? Boolean(outRow.is_dispatcher) : Boolean(src.is_dispatcher),
        spawned_children: outRow.spawned_children ?? src.spawned_children ?? null,
        horizons,
      });
    });
  }

  function getEntityColor(rowOrKey, dim, bundle, depCtx, idx) {
    const V9 = getRoot().V9 || getRoot().AgyV9 || {};
    const isObj = Boolean(rowOrKey && typeof rowOrKey === "object"), row = isObj ? rowOrKey : null;
    const rawId = isObj ? (row.baseKey || row.project_id || row.model_key || row.role || row.key || "") : String(rowOrKey || "");
    const key = String(rawId).split("::")[0].trim();
    const fb = () => (typeof V9.getSeriesColor === "function" ? V9.getSeriesColor(idx) : "") || "var(--accent-primary)";
    if (dim === "models") {
      const mKey = (row && row.model_key) || key;
      const isDep = Boolean((row && isDepFlag(row)) || (depCtx && typeof depCtx.isDepKey === "function" ? depCtx.isDepKey(mKey) : DEP_SET.has(normKey(mKey))));
      if (isDep) {
        const nk = normKey(mKey);
        const depIdx = depCtx && depCtx.depIndexMap && depCtx.depIndexMap.has(nk) ? depCtx.depIndexMap.get(nk) : (Number.isFinite(Number(idx)) ? Math.trunc(Number(idx)) : 0);
        return (typeof V9.getDeprecatedModelColor === "function" && V9.getDeprecatedModelColor(mKey, depIdx)) || "var(--text-muted)";
      }
      return (typeof V9.getModelColor === "function" && V9.getModelColor(mKey, row?.pool, false)) || fb();
    }
    if (dim === "subagents") {
      const arg = row ? (row.role ? row : Object.assign({}, row, { role: key })) : key;
      return (typeof V9.getRolePoolColor === "function" && V9.getRolePoolColor(arg, row?.pool)) || fb();
    }
    if (dim === "projects") {
      return (V9.ProjectPalette && typeof V9.ProjectPalette.resolveProjectColor === "function" && V9.ProjectPalette.resolveProjectColor(bundle, row?.project_id || key, row)) || fb();
    }
    if (dim === "sessions") {
      const slot = row && row.color_slot != null && Number.isFinite(Number(row.color_slot)) ? Math.trunc(Number(row.color_slot)) : (Number.isFinite(Number(idx)) ? Math.trunc(Number(idx)) : 0);
      return (typeof V9.getSeriesColor === "function" && V9.getSeriesColor(slot)) || "var(--accent-primary)";
    }
    return fb();
  }

  function sortLaneRows(rows, metric) {
    const list = Array.isArray(rows) ? rows.slice() : [], isTime = metric === "time";
    return list.sort((a, b) => {
      const va = fin(isTime ? a?.dur_s_q?.[2] : a?.steps_q?.[2]);
      const vb = fin(isTime ? b?.dur_s_q?.[2] : b?.steps_q?.[2]);
      if (va === null && vb === null) return ((b?.runs || 0) - (a?.runs || 0)) || String(a?.key || "").localeCompare(String(b?.key || ""));
      if (va === null) return 1;
      if (vb === null) return -1;
      if (va !== vb) return va - vb;
      return ((b?.runs || 0) - (a?.runs || 0)) || String(a?.key || "").localeCompare(String(b?.key || ""));
    });
  }

  const EFF_RANK = Object.freeze({ H: 0, M: 1, L: 2 }), SORT_STR_KEYS = new Set(["label", "context"]);
  const rowBaseKey = (r) => String((r && (r.baseKey || r.key)) || "").split("::")[0].trim();
  const tieBreakRows = (a, b) => String(a?.label || "").localeCompare(String(b?.label || ""), undefined, { sensitivity: "base" }) || String(a?.key || a?.baseKey || "").localeCompare(String(b?.key || b?.baseKey || ""));
  function extractSortValue(r, key) {
    if (!r || typeof r !== "object") return null;
    if (key === "label") return String(r.label ?? r.key ?? "").trim() || null;
    if (key === "context") { const s = String(r.active_roles_summary || r.top_roles_summary || r.target_model_label || r.dominant_model_label || r.model_label || r.active_peers || r.context || "").trim(); return s && s !== "\u2014" ? s : null; }
    if (key === "usual_steps") return fin(r.steps_q?.[2] ?? r.usual_steps);
    if (key === "avg_steps") return r.runs > 0 ? fin(r.avg_steps) : null;
    if (key === "sps") return fin(r.median_sps ?? r.sps_q?.[2] ?? r.sps ?? r.sec_per_step);
    if (key === "pace_spread") { const q1 = fin(r.sps_q?.[1] ?? r.p25_sps), q3 = fin(r.sps_q?.[3] ?? r.p75_sps); return q1 !== null && q3 !== null ? q3 - q1 : null; }
    if (key === "rework_runs") return fin(r.retry_runs ?? r.rework_runs ?? r.rework_count);
    if (key === "dur_min") { const s = fin(r.dur_s_q?.[2]); if (s !== null) return s; const m = fin(r.dur_min); return m !== null ? m * 60 : null; }
    return fin(r.runs);
  }
  function cmpRowsBySort(a, b, sc) {
    if (sc.key === "runs") { const d = (isDepFlag(a) ? 1 : 0) - (isDepFlag(b) ? 1 : 0); if (d !== 0) return d; }
    const va = extractSortValue(a, sc.key), vb = extractSortValue(b, sc.key);
    if (va === null && vb === null) return tieBreakRows(a, b);
    if (va === null) return 1;
    if (vb === null) return -1;
    const cmp = SORT_STR_KEYS.has(sc.key) ? String(va).localeCompare(String(vb), undefined, { sensitivity: "base" }) : (va - vb);
    return cmp !== 0 ? (sc.dir === "asc" ? cmp : -cmp) : tieBreakRows(a, b);
  }
  function getTierRank(r) {
    const k = String((r && r.key) || ""), eff = normEffort((r && (r.effortKey || r.effort)) || (k.includes("::") ? k.split("::")[1] : ""));
    return Object.hasOwn(EFF_RANK, eff) ? EFF_RANK[eff] : 3;
  }
  function orderRowsForView(rows, sortCur, effortMode, baseRowByKey) {
    const list = Array.isArray(rows) ? rows.slice() : [];
    const sc = sortCur && sortCur.key ? { key: String(sortCur.key), dir: sortCur.dir === "asc" ? "asc" : "desc" } : { key: "runs", dir: "desc" };
    if (effortMode !== "split") return list.sort((a, b) => cmpRowsBySort(a, b, sc));
    const groups = new Map(), families = [];
    for (let i = 0; i < list.length; i += 1) { const bk = rowBaseKey(list[i]); let arr = groups.get(bk); if (!arr) { arr = []; groups.set(bk, arr); } arr.push(list[i]); }
    groups.forEach((members, bk) => {
      const parent = baseRowByKey ? (typeof baseRowByKey.get === "function" ? baseRowByKey.get(bk) : baseRowByKey[bk]) : null;
      const rankRow = parent || Object.assign({}, members[0], { baseKey: bk, key: bk, runs: members.reduce((s, m) => s + (fin(m?.runs) || 0), 0), deprecated: members.some(isDepFlag) });
      members.sort((a, b) => (getTierRank(a) - getTierRank(b)) || tieBreakRows(a, b));
      families.push({ rankRow, members });
    });
    return families.sort((a, b) => cmpRowsBySort(a.rankRow, b.rankRow, sc)).flatMap((f) => f.members);
  }
  function splitTailRows(rows, dim, effortMode) {
    const list = Array.isArray(rows) ? rows : [];
    if (dim === "subagents") {
      const root = getRoot(), SS = root.V9?.SubagentShared || root.AgyV9?.SubagentShared;
      const res = SS && typeof SS.splitOtherRoles === "function" ? SS.splitOtherRoles(list) : null;
      return res && Array.isArray(res.primaryRows) && Array.isArray(res.otherRows) ? res : { primaryRows: list.slice(), otherRows: [] };
    }
    if (dim === "projects") {
      const parentRuns = new Map();
      for (let i = 0; i < list.length; i += 1) { const bk = rowBaseKey(list[i]); if (bk) parentRuns.set(bk, (parentRuns.get(bk) || 0) + (fin(list[i]?.runs) || 0)); }
      if (parentRuns.size <= 12) return { primaryRows: list.slice(), otherRows: [] };
      const topSet = new Set(Array.from(parentRuns.keys()).sort((a, b) => (parentRuns.get(b) - parentRuns.get(a)) || a.localeCompare(b)).slice(0, 12));
      const primaryRows = [], otherRows = [];
      for (let i = 0; i < list.length; i += 1) (topSet.has(rowBaseKey(list[i])) ? primaryRows : otherRows).push(list[i]);
      return { primaryRows, otherRows };
    }
    return { primaryRows: list.slice(), otherRows: [] };
  }

  const normBucket = (raw) => { const v = typeof raw === "string" ? raw.trim().toLowerCase() : raw; return v === 0 || v === "0" || v === "5h" ? 0 : (v === 1 || v === "1" || v === "7d" ? 1 : 2); };
  const runCohortKey = (x, dim) => (dim === "models" ? String(x.m || "").trim() : (dim === "projects" ? String(x._pid || x.p || "").trim() : (dim === "sessions" ? String(x._cid || x.cid || x.c || "").trim() : (x.mn != null && Number(x.mn) !== 0 ? "" : String(x.r || "").trim()))));
  function buildCohortRunsMap(bundle, dim, opts) {
    const viewDim = VALID_DIMS.has(dim) ? dim : "subagents", sfp = (bundle && bundle.speed_first_pass) || bundle || {};
    const SR = getRoot().V9?.SpeedRuns || getRoot().AgyV9?.SpeedRuns;
    const rawRuns = SR && typeof SR.unpackScatterRuns === "function" ? SR.unpackScatterRuns(sfp, viewDim, { targetPid: opts?.targetPid, depFilter: opts?.depFilter }) : [];
    const list = Array.isArray(rawRuns) ? rawRuns : [], out = new Map();
    const pushPt = (k, pt) => { let arr = out.get(k); if (!arr) { arr = []; out.set(k, arr); } arr.push(pt); };
    for (let i = 0; i < list.length; i += 1) {
      const x = list[i]; if (!x || typeof x !== "object") continue;
      const baseKey = runCohortKey(x, viewDim); if (!baseKey) continue;
      const st = Math.max(0, Math.round(fin(x.st) || 0)), rawDur = posFin(x._active_s) ?? (posFin(x.dm) !== null ? posFin(x.dm) * 60 : null);
      const durS = rawDur !== null && rawDur > 0 ? (Math.round(rawDur * 1000) / 1000 || rawDur) : null;
      const hasSps = Object.hasOwn(x, "sps") && x.sps != null;
      const rawSps = hasSps ? posFin(x.sps) : (st > 0 && durS !== null ? durS / st : null);
      const sps = rawSps !== null && rawSps > 0 ? (Math.round(rawSps * 1000) / 1000 || rawSps) : null;
      const ms = !x._no_rw && !(Object.hasOwn(x, "fp") && x.fp === null), e = normEffort(x.e);
      const pt = { st, sps, durS, rw: Boolean(ms && (fin(x.rw) || 0) > 0), b: normBucket(x.b), ts: posFin(x.ts), e };
      pushPt(baseKey, pt); if (e) pushPt(baseKey + "::" + e, pt);
    }
    return out;
  }

  const api = {
    DEPRECATED_KEYS, normKey, buildDepContext, resolveEnrichedView, filterDeprecated,
    expandEffortRows, getEntityColor, toCleanPos, sortLaneRows, orderRowsForView, splitTailRows,
    fmtInt, CARET_5H_SVG, CARET_7D_SVG, buildCohortRunsMap,
  };
  const root = getRoot();
  const AgyV9 = (root.AgyV9 = root.AgyV9 || root.V9 || {});
  const V9 = (root.V9 = root.V9 || AgyV9);
  AgyV9.TaskSizeData = api;
  V9.TaskSizeData = api;
})(typeof window !== "undefined" ? window : globalThis);
