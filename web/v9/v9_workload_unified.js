/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 -- Unified Workload Over Time Tabs, Difficulty Bridge & Tier Expansion */
((global) => {
  "use strict";
  const root = global && global.window ? global.window : global;
  const V9 = (root.AgyV9 = root.AgyV9 || root.V9 || {});
  if (!root.V9) root.V9 = V9;

  const TAB_KEY = "agy_v9_workload_tab", DIFF_KEY = "agy_v9_workload_diff";
  const PANELS = [
    { key: "models", cardId: "v9ModelCard", chartId: "v9ModelChart", tabId: "v9WluTabModels", tbodyId: "v9ModelTableBody", label: "Models" },
    { key: "subagents", cardId: "v9SubCard", chartId: "v9SubagentChart", tabId: "v9WluTabSubagents", tbodyId: "v9SubagentTableBody", label: "Subagents" },
    { key: "projects", cardId: "v9ProjCard", chartId: "v9ProjectChart", tabId: "v9WluTabProjects", tbodyId: "", label: "Projects", scopedLabel: "Sessions" },
  ];
  const VALID_TABS = new Set(["models", "subagents", "projects"]), VALID_DIFF = new Set(["combined", "split"]);
  let lastRerenderFn = null, lastBundle = null, lastActions = null, resizeRaf = 0, booted = false;
  const bidirPrefs = { mode: "by_model", showAvg: true, hideDeprecated: false };
  const cadencePrefs = { mode: "rhythm", showBands: true, focusDaypart: null };
  const normCadMode = (m) => (m === "model" || m === "combined" || m === "rhythm" ? m : "rhythm");
  const tierLegendNodes = new Map();
  const getBidirPrefs = () => ({ ...bidirPrefs }), getCadencePrefs = () => ({ ...cadencePrefs });
  const getWD = () => V9.WorkloadDiff || root.V9?.WorkloadDiff || null;
  const lsGet = (k) => { try { return window.localStorage?.getItem?.(k) || ""; } catch (_e) { return ""; } };
  const lsSet = (k, v) => { try { window.localStorage?.setItem?.(k, String(v)); } catch (_e) {} };
  const isDark = () => String(document?.documentElement?.getAttribute?.("data-theme") || V9.state?.theme || "").startsWith("dark");
  const normKey = (s) => String(s || "").trim().toLowerCase();
  const clearNode = (el) => { if (!el) return; if (typeof el.replaceChildren === "function") el.replaceChildren(); else while (el.firstChild) el.removeChild(el.firstChild); };
  const fmtNum = (n) => (typeof V9.fmtNum === "function" ? V9.fmtNum(n) : Math.round(Number(n || 0)).toLocaleString());
  const fmtVal = (v, m) => (m === "cost" ? (V9.fmtUsd ? V9.fmtUsd(v) : `$${Number(v || 0).toFixed(2)}`) : fmtNum(v));
  const safeErrCnt = (v) => { const n = Number(v); return Number.isFinite(n) && n > 0 ? n : 0; };
  const isDepRow = (r) => Boolean(r?.is_deprecated || r?.deprecated || r?.is_sunset || r?.is_retired);
  const soloStateProp = (tab) => (tab === "models" ? "soloModel" : (tab === "subagents" ? "soloSubagent" : "soloProject"));
  const setHiddenState = (el, hide) => { if (!el) return; el.hidden = Boolean(hide); if (hide) { el.setAttribute?.("hidden", ""); el.classList?.add?.("hidden"); } else { el.removeAttribute?.("hidden"); el.classList?.remove?.("hidden"); } };
  const mkEl = (tag, cls, attrs, text) => {
    const el = document.createElement(tag);
    if (cls) el.className = cls;
    if (attrs) Object.keys(attrs).forEach((k) => { if (attrs[k] != null && attrs[k] !== false) { if (k === "id") el.id = String(attrs[k]); el.setAttribute(k, attrs[k] === true ? "" : String(attrs[k])); } });
    if (text != null) el.textContent = String(text);
    return el;
  };
  function getTab() { const mem = normKey(V9.state?.workloadTab); if (VALID_TABS.has(mem)) return mem; const s = normKey(lsGet(TAB_KEY)); return VALID_TABS.has(s) ? s : "models"; }
  function getDifficulty() { const mem = normKey(V9.state?.workloadDiff); if (VALID_DIFF.has(mem)) return mem; const s = normKey(lsGet(DIFF_KEY)); return VALID_DIFF.has(s) ? s : "combined"; }
  function getEffectiveDifficulty(bundle, kind) {
    if (getDifficulty() !== "split") return "combined";
    const b = bundle || lastBundle || V9.state?.bundle, WD = getWD();
    if (!b || !WD || typeof WD.countActiveDifficultyTiers !== "function") return "split";
    const tab = kind || getTab(), diffKind = (tab === "projects" && b.project_scope && b.project_sessions_series) ? "sessions" : tab;
    return WD.countActiveDifficultyTiers(b, diffKind, gatherTableEntities(b, diffKind === "sessions" ? "projects" : diffKind, "tokens"), "tokens") >= 2 ? "split" : "combined";
  }
  const isSplit = (bundle, kind) => getEffectiveDifficulty(bundle, kind) === "split";
  const buildDemoDifficultyWorkload = (bundle) => (getWD()?.buildDemoDifficultyWorkload ? getWD().buildDemoDifficultyWorkload(bundle) : { models: {}, subagents: {}, projects: {} });

  function collectProjectsList(bundle) {
    const ph = bundle?.project_hierarchy || {}, oth = ph.other_projects;
    const othArr = Array.isArray(oth) ? oth : (Array.isArray(oth?.projects) ? oth.projects : (oth && typeof oth === "object" && !oth.is_rollup ? [oth] : []));
    const seen = new Set(), out = [];
    [...(ph.top_projects || []), ...othArr].forEach((p) => {
      if (!p || p.is_rollup) return;
      const pid = String(p.project_id || "").trim();
      if (!pid || seen.has(pid)) return;
      seen.add(pid); out.push(p);
    });
    return out;
  }

  function entityKeysForKind(bundle, kind) {
    if (kind === "models") {
      const ms = bundle?.model_series || {}, rows = bundle?.model_usage_vs_target || bundle?.model_balance || [];
      return (ms.keys || []).map((k) => {
        const meta = rows.find((r) => r && (r.model_key === k || r.key === k)), rawLbl = meta ? (meta.label || meta.short_label || k) : k;
        return { key: k, labels: [V9.UiShared?.normalizeModelLabel ? V9.UiShared.normalizeModelLabel(rawLbl) : rawLbl, rawLbl, k] };
      });
    }
    if (kind === "subagents") return ((bundle?.subagent_series || {}).keys || []).map((k) => ({ key: k, labels: [k] }));
    if (bundle?.project_scope && bundle?.project_sessions_series) {
      const pss = bundle.project_sessions_series, labels = pss.labels || {};
      return (pss.keys || []).map((k) => { const f = String(labels[k] || k); return { key: k, labels: [f.length > 26 ? `${f.slice(0, 24)}..` : f, f, k] }; });
    }
    return collectProjectsList(bundle).map((p) => ({ key: p.project_id, labels: [p.project_name || p.project_id, p.project_id] }));
  }

  function buildBidirDiffPayload(kind, baseOpt, bundle, widthPx, WD, xData, soloKey) {
    const len = xData.length, { map: diffMap, dates: diffDates } = WD.resolveDiffMap(bundle, kind), lookup = entityKeysForKind(bundle, kind);
    const empty3 = () => ({ low: new Array(len).fill(0), mid: new Array(len).fill(0), high: new Array(len).fill(0) });
    const addT = (dst, t) => { for (let i = 0; i < len; i += 1) { dst.low[i] += Number(t.L[i] || 0); dst.mid[i] += Number(t.M[i] || 0); dst.high[i] += Number(t.H[i] || 0); } };
    const byModel = {}, rec = { tokens: empty3(), steps: empty3() }; let sawPerKey = false;
    baseOpt.series.forEach((s) => {
      if (!s || s.type !== "bar") return;
      const role = s._bidirRole === "steps" || s.yAxisIndex === 1 ? "steps" : (s._bidirRole === "tokens" || s.yAxisIndex === 0 ? "tokens" : "");
      if (!role || s._bidirKey === "all_tokens" || s._bidirKey === "all_steps") return;
      sawPerKey = true; const eKey = String(s._bidirKey || s.name || ""), match = lookup.find((it) => it.key === eKey || it.labels.some((l) => normKey(l) === normKey(s.name)));
      const rKey = match ? match.key : eKey, entry = WD.resolveEntityDiffEntry(diffMap, [rKey, eKey], match ? match.labels : [s.name]);
      const ent = (byModel[rKey] = byModel[rKey] || { tokens: empty3(), steps: empty3() });
      addT(ent[role], WD.binEntityTiers(entry, len, Array.isArray(s.data) ? s.data : [], role, false, rKey, { targetDates: xData, bundle, widthPx, fallbackDates: diffDates }));
    });
    if (sawPerKey) return { byModel };
    const solo = soloKey ? String(soloKey) : "", allKeys = lookup.length ? lookup.map((it) => it.key) : Object.keys(diffMap || {});
    const sMatch = solo ? lookup.find((it) => it.key === solo || it.labels.some((l) => normKey(l) === normKey(solo))) : null, rKey = solo ? (sMatch ? sMatch.key : solo) : "", sEntry = solo ? WD.resolveEntityDiffEntry(diffMap, [rKey, solo], sMatch ? sMatch.labels : [solo]) : null, keys = solo ? [rKey] : allKeys;
    const mapAt = (a, b) => { if (!Array.isArray(a) || !a.length) return null; const mp = new Map(); a.forEach((d, i) => { const n = Number(b[i]); mp.set(String(d), (mp.get(String(d)) || 0) + (Number.isFinite(n) ? n : 0)); }); return xData.some((d) => mp.has(String(d))) ? xData.map((d) => mp.get(String(d)) || 0) : null; };
    const alignSolo = (ds, vs) => { if (Array.isArray(ds) && ds.length === len && ds.every((d, i) => String(d) === String(xData[i]))) return vs; const PG = V9.PeriodGrid, st = V9.state || {}, wPx = Number(widthPx || 0), plotW = (wPx > 0 ? (PG?.containerToPlotWidth ? PG.containerToPlotWidth(wPx) : Math.max(200, Math.round(wPx - 68))) : 0) || PG?.measureActivePlotWidth?.() || 0; if (Array.isArray(ds) && ds.length && PG?.binSeries) { const tf = st.timeframe || "month", md = st.mode || "to_date", sub = ds.some((d) => /(?:T|\s)\d{2}(?::\d{2})?$/.test(String(d || ""))), req = (st.preferredResolution !== undefined ? st.preferredResolution : st.resolution) || (PG.defaultResolutionFor ? PG.defaultResolutionFor(tf, md, bundle, plotW) : "1d"), bn = PG.binSeries(ds, { v: vs }, ["v"], PG.autoCoarsenResolution ? PG.autoCoarsenResolution(tf, md, req, plotW, { bundle, offset: st.offset || 0, subDayAvailable: sub }) : req, { keepEmpty: true, plotWidth: plotW }), ba = mapAt(bn?.dates, bn?.layers?.v || []); if (ba) return ba; if (bn?.layers?.v?.length === len) return bn.layers.v; } return mapAt(ds, vs) || (vs.length === len ? vs : new Array(len).fill(0)); };
    ["tokens", "steps"].forEach((role) => {
      const comb = baseOpt.series.find((s) => s && s._bidirKey === (role === "tokens" ? "all_tokens" : "all_steps")); if (!comb) return;
      const rH = [], rM = [], rL = []; let refDates = diffDates, base = Array.isArray(comb.data) ? comb.data : [];
      keys.forEach((k) => { const td = WD.extractTierData?.(solo ? sEntry : WD.resolveEntityDiffEntry(diffMap, [k], []), role, diffDates); if (!td || !Array.isArray(td.rawH)) return; if (!refDates && Array.isArray(td.dates)) refDates = td.dates; for (let i = 0; i < td.rawH.length; i += 1) { rH[i] = (rH[i] || 0) + Number(td.rawH[i] || 0); rM[i] = (rM[i] || 0) + Number(td.rawM?.[i] || 0); rL[i] = (rL[i] || 0) + Number(td.rawL?.[i] || 0); } });
      if (solo) { const ser = kind === "models" ? bundle?.model_series : (kind === "subagents" ? bundle?.subagent_series : (kind === "sessions" ? bundle?.project_sessions_series : null)), proj = kind === "projects" ? collectProjectsList(bundle).find((p) => p.project_id === rKey || p.project_id === solo) : null, lyr = ser ? (role === "tokens" ? ser.token_layers : ser.layers) : null, rv = lyr ? (Array.isArray(lyr[rKey]) ? lyr[rKey] : lyr[solo]) : (proj ? (role === "tokens" ? proj.tokens_series : proj.steps_series) : null), ds = Array.isArray(rv) ? ((ser?.dates?.length ? ser.dates : (proj && bundle?.project_hierarchy?.dates?.length ? bundle.project_hierarchy.dates : null)) || bundle?.model_series?.dates) : refDates, vals = Array.isArray(rv) ? rv : (rH.length ? rH.map((h, i) => (h || 0) + (rM[i] || 0) + (rL[i] || 0)) : null); base = Array.isArray(vals) ? alignSolo(ds, vals) : (allKeys.length <= 1 ? base : new Array(len).fill(0)); }
      addT(rec[role], WD.binEntityTiers(solo ? sEntry : (rH.length ? { dates: refDates, H: rH, M: rM, L: rL } : null), len, base, role, false, solo ? rKey : "combined", { targetDates: xData, bundle, widthPx, fallbackDates: diffDates }));
    });
    return solo ? { byModel: { [rKey]: rec } } : rec;
  }
  function applyDifficultyToChart(kind, baseOpt, bundle, metric, tokens, widthPx) {
    const WD = getWD();
    if (!WD || getEffectiveDifficulty(bundle, kind) !== "split" || !baseOpt || !Array.isArray(baseOpt.series)) return baseOpt;
    if (baseOpt.independentYSpan === true) {
      const BP = V9.BidirectionalPlot || root.V9?.BidirectionalPlot; if (!BP?.applyDifficultyStacks) return baseOpt;
      const metaDates = Array.isArray(baseOpt._rawDates) && baseOpt._rawDates.length ? baseOpt._rawDates : (baseOpt._bidirMeta?.bucketMeta || []).map((m) => m?.rawDate || m?.label).filter(Boolean);
      const xData = metaDates.length ? metaDates : (Array.isArray(baseOpt.xAxis) ? (baseOpt.xAxis[0]?.data || []) : (baseOpt.xAxis?.data || []));
      if (!xData.length) return baseOpt;
      const soloKey = V9.state?.[soloStateProp(kind === "sessions" ? "projects" : kind)] || "";
      return BP.applyDifficultyStacks(baseOpt, buildBidirDiffPayload(kind, baseOpt, bundle, widthPx, WD, xData, soloKey), soloKey, { labels: { low: "Low", mid: "Med", high: "High" } });
    }
    const xData = Array.isArray(baseOpt.xAxis) ? (baseOpt.xAxis[0]?.data || []) : (baseOpt.xAxis?.data || []), targetLen = xData.length;
    if (!targetLen) return baseOpt;
    const isCost = metric === "cost", surface = tokens?.barSeam || tokens?.surface || (isDark() ? "#0F172A" : "#FFFFFF"), seam = tokens?.barSeam || surface;
    const ds = V9.UiShared?.resolveBarDensityStyle ? V9.UiShared.resolveBarDensityStyle(seam, targetLen, 28) : { borderColor: seam, borderWidth: targetLen > 31 ? 0 : 1, borderRadius: targetLen > 31 ? 0 : [1, 1, 0, 0], barMaxWidth: 28 };
    const decal = WD.hatchDecalForSurface(surface), { map: diffMap, dates: diffDates } = WD.resolveDiffMap(bundle, kind), lookup = entityKeysForKind(bundle, kind), nextSeries = [];
    baseOpt.series.forEach((s) => {
      if (!s || s.type !== "bar") { nextSeries.push(s); return; }
      const baseName = String(s.name || ""), match = lookup.find((it) => it.labels.some((l) => normKey(l) === normKey(baseName))), eKey = match ? match.key : baseName;
      const tiers = WD.binEntityTiers(WD.resolveEntityDiffEntry(diffMap, [eKey], match ? match.labels : [baseName]), targetLen, Array.isArray(s.data) ? s.data : [], metric, isCost, eKey, { targetDates: xData, bundle, widthPx, fallbackDates: diffDates });
      const baseColor = s.itemStyle?.color || (isDark() ? "#60A5FA" : "#2563EB");
      WD.TIERS.forEach((tier) => {
        const meta = WD.TIER_META[tier], itemStyle = { color: tier === "H" ? baseColor : WD.blendTowardSurface(baseColor, surface, meta.weight), borderColor: s.itemStyle?.borderColor ?? ds.borderColor, borderWidth: s.itemStyle?.borderWidth ?? ds.borderWidth, borderRadius: tier === "L" ? (s.itemStyle?.borderRadius ?? ds.borderRadius) : 0 };
        if (tier === "L") itemStyle.decal = decal;
        nextSeries.push({ ...s, name: `${baseName} \u00b7 ${meta.label}`, stack: "total", data: tiers[tier], itemStyle, ...(widthPx && widthPx < 440 ? { barMaxWidth: 18 } : {}) });
      });
    });
    const tip = baseOpt.tooltip ? { ...baseOpt.tooltip, renderMode: "richText", valueFormatter: (v) => fmtVal(v, metric) } : undefined;
    return { ...baseOpt, ...(tip ? { tooltip: tip } : {}), series: nextSeries };
  }

  function gatherTableEntities(bundle, tab, metric) {
    const WD = getWD(), fbCol = (i) => (V9.getSeriesColor ? V9.getSeriesColor(i) : (isDark() ? "#60A5FA" : "#2563EB"));
    const diffKind = (tab === "projects" && bundle?.project_scope && bundle?.project_sessions_series) ? "sessions" : tab;
    const diffMap = WD ? WD.resolveDiffMap(bundle, diffKind).map : {};
    const resolveEntry = (keys, labels) => (WD ? WD.resolveEntityDiffEntry(diffMap, keys, labels) : null);
    const hz = (r) => ({ last_5h: r?.last_5h, last_7d: r?.last_7d, prev_5h: r?.prev_5h, prev_7d: r?.prev_7d });
    if (tab === "models") {
      const rows = (bundle?.model_usage_vs_target?.length ? bundle.model_usage_vs_target : null) || (bundle?.project_scope?.model_usage_vs_target?.length ? bundle.project_scope.model_usage_vs_target : null) || bundle?.model_balance || [];
      return rows.map((m, i) => {
        const k = m.model_key || m.key || "", rawLbl = m.label || m.short_label || k;
        const lbl = V9.UiShared?.normalizeModelLabel ? V9.UiShared.normalizeModelLabel(rawLbl) : rawLbl;
        const col = V9.getModelColor ? V9.getModelColor(m, m.vendor_family || m.pool_key || "", false) : fbCol(i);
        const calls = Number(m.actual_calls ?? m.calls ?? 0), steps = Number(m.steps ?? calls), tok = Number(m.est_tokens ?? m.tokens ?? 0);
        return { key: k, name: lbl, color: col, calls, steps, tokens: tok, error_count: safeErrCnt(m.error_count ?? m.errors), error_rate_pct: m.error_rate_pct, val: metric === "tokens" ? tok : steps, entry: resolveEntry([k], [lbl, rawLbl]), ...(isDepRow(m) ? { is_deprecated: true } : {}), ...hz(m) };
      }).filter((e) => e.calls > 0 || e.val > 0);
    }
    if (tab === "subagents") {
      const rawList = bundle?.subagent_list || bundle?.project_scope?.subagent_list || [];
      const list = V9.WorkloadTables?.normalizeSubagentList ? V9.WorkloadTables.normalizeSubagentList(rawList) : rawList;
      return list.map((it, i) => {
        const runs = Number(it.runs || 0), steps = Number(it.steps || 0), tok = Number(it.tokens || 0);
        const rawMdl = it.dominant_model_label || it.dominant_model_key || "";
        const mdl = V9.UiShared?.normalizeModelLabel ? V9.UiShared.normalizeModelLabel(rawMdl) : String(rawMdl || "\u2014");
        return { key: it.role, name: it.role, color: V9.getRolePoolColor ? V9.getRolePoolColor(it) : fbCol(i), calls: runs, steps, tokens: tok, error_count: safeErrCnt(it.error_count ?? it.errors ?? it.failed_tool_steps), error_rate_pct: it.error_rate_pct, val: metric === "tokens" ? tok : steps, model: mdl || "\u2014", entry: resolveEntry([it.role], [it.role]), ...(isDepRow(it) ? { is_deprecated: true } : {}), ...hz(it) };
      }).filter((e) => e.calls > 0 || e.val > 0);
    }
    if (bundle?.project_scope && bundle?.project_sessions_series) {
      const pss = bundle.project_sessions_series, labels = pss.labels || {};
      return (pss.sessions || []).map((s, i) => {
        const cid = s.conversation_id || "", steps = Number(s.window_steps ?? s.step_count ?? 0), tok = Number(s.window_tokens ?? s.tokens ?? 0);
        return { key: cid, name: s.title || labels[cid] || cid.slice(0, 8), color: V9.getSessionPoolColor ? V9.getSessionPoolColor(s, i) : fbCol(i), calls: 1, steps, tokens: tok, error_count: safeErrCnt(s.error_count ?? s.errors ?? s.failed_tool_steps), error_rate_pct: s.error_rate_pct, val: metric === "tokens" ? tok : steps, age: s.relative_age || "\u2014", status: String(s.status || "IDLE").toUpperCase(), entry: resolveEntry([cid], [labels[cid]]), ...(isDepRow(s) ? { is_deprecated: true } : {}), ...hz(s) };
      }).filter((e) => e.val > 0 || e.steps > 0);
    }
    const rawProjs = collectProjectsList(bundle);
    return rawProjs.map((p, i) => {
      const pid = p.project_id || "", steps = Number(p.window_steps || 0), tok = Number(p.window_tokens || 0), actS = Number(p.active_sessions_count || 0), totS = Number(p.total_sessions || actS);
      const col = V9.ProjectPalette?.resolveProjectColor ? V9.ProjectPalette.resolveProjectColor(bundle, pid, p, rawProjs) : (V9.UiShared?.resolveProjectColor ? V9.UiShared.resolveProjectColor(bundle, pid, p) : fbCol(i));
      return { key: pid, name: p.project_name || pid, color: col, calls: actS, steps, tokens: tok, error_count: safeErrCnt(p.error_count ?? p.errors ?? p.failed_tool_steps), error_rate_pct: p.error_rate_pct, sessTxt: `${actS} / ${totS}`, val: metric === "tokens" ? tok : steps, age: p.relative_age || "\u2014", entry: resolveEntry([pid], [p.project_name]), ...(isDepRow(p) ? { is_deprecated: true } : {}), ...hz(p) };
    }).filter((e) => e.val > 0);
  }

  function buildDiffCell(ctx) {
    const { WD, OC, tab, colIdx, ck, entity, tier, sharePct, winShares, scaleMax, spanTag, tierCalls, tierVal, tierSteps, tierTok, surface, isFirst, isOpp, oppRow, oppScale, isLive, overallAvg } = ctx;
    const td = mkEl("td", "", {}), meta = WD.TIER_META[tier];
    const col = tier === "H" ? entity.color : WD.blendTowardSurface(entity.color, surface, meta.weight);
    const renderTrendCell = () => (OC?.buildTrendBarDom ? OC.buildTrendBarDom(oppRow, oppScale, isLive, { color: col, overallAvg }) : mkEl("span", "v9-spk-val v9-mono-num", null, oppRow?.tok_per_step > 0 ? fmtNum(Math.round(oppRow.tok_per_step)) : "\u2014"));
    if (colIdx === 0 && ["label", "model", "role", "name"].includes(ck)) {
      if (isOpp) { td.className = "v9-opp-col-entity"; td.setAttribute("data-sort-val", entity.name); }
      const wrap = mkEl("span", "v9-wlu-row-name"), sw = mkEl("span", `v9-wlu-swatch-inline ${meta.cls}`, { "aria-hidden": "true" });
      sw.style.backgroundColor = col;
      wrap.append(sw, mkEl("span", `v9-wlu-row-lbl${isFirst ? "" : " is-sub"}`, { title: `${entity.name} \u00b7 ${meta.label}` }, entity.name), mkEl("span", "v9-wlu-tier-pill", { "data-tier": tier }, tier));
      td.appendChild(wrap); return td;
    }
    if (ck === "share") {
      td.className = isOpp ? "v9-tps-col-bar v9-col-tps" : "v9-bar-cell v9-col-share-caliper";
      td.appendChild(isOpp ? renderTrendCell() : WD.buildCaliperCellDom({ sharePct, last5hPct: winShares.pct5, last7dPct: winShares.pct7, prev5hPct: winShares.prev5, prev7dPct: winShares.prev7, live5h: winShares.live5, live7d: winShares.live7, color: col, scaleMax, spanTag }));
      return td;
    }
    if (ck === "errors") {
      td.className = "num v9-num v9-col-errors v9-mono-num v9-col-prog-740"; td.setAttribute("data-col", "errors");
      const tierErr = safeErrCnt(entity.entry?.[tier]?.error_count ?? entity.entry?.[tier]?.errors);
      td.appendChild(tierErr > 0 ? mkEl("span", "v9-inline-err-pill", { title: `${fmtNum(tierErr)} errors` }, fmtNum(tierErr)) : mkEl("span", "v9-muted-zero v9-cell-sub", null, "\u2014"));
      return td;
    }
    if (ck === "tok_per_step") {
      td.setAttribute("data-col", "tok_per_step");
      if (isOpp) { td.className = "v9-tps-col-bar v9-col-tps"; td.appendChild(renderTrendCell()); return td; }
      const effTok = tierTok != null ? Number(tierTok) : null, effSt = tierSteps != null ? Number(tierSteps) : null;
      td.className = "num v9-num v9-mono-num v9-col-prog-740";
      td.textContent = (effTok != null && Number.isFinite(effTok) && effTok >= 0 && effSt != null && Number.isFinite(effSt) && effSt > 0) ? fmtNum(Math.round(effTok / effSt)) : "\u2014"; return td;
    }
    if (ck === "tokens_pct" || ck === "steps_pct") {
      const bpCls = isOpp && ck === "tokens_pct" && tab === "projects" ? "v9-col-prog-1024" : "v9-col-prog-740";
      td.className = `num v9-num v9-mono-num ${bpCls}`; td.setAttribute("data-col", ck);
      const pct = ck === "tokens_pct" ? (isOpp && oppRow ? oppRow.tokens_pct : sharePct) : (isOpp && oppRow ? oppRow.steps_pct : NaN);
      td.textContent = Number.isFinite(pct) ? `${pct.toFixed(1)}%` : "\u2014"; return td;
    }
    const numMap = { calls: tierCalls, runs: tierCalls, steps: tierSteps != null ? tierSteps : tierVal, tokens: tierTok != null ? tierTok : tierVal };
    if (ck in numMap) {
      const numCls = { tokens: isOpp ? "num v9-num v9-mono-num v9-opp-col-tokens" : "num v9-num v9-mono-num v9-opp-col-tokens v9-col-secondary", steps: "num v9-num v9-mono-num v9-opp-col-steps", calls: "num v9-num v9-mono-num v9-col-prog-740", runs: "num v9-num v9-mono-num v9-col-prog-740" };
      td.className = numCls[ck]; td.setAttribute("data-col", ck); td.textContent = fmtNum(numMap[ck]);
      if (isOpp && (ck === "tokens" || ck === "steps")) td.setAttribute("title", `${Math.round(Number(numMap[ck] || 0)).toLocaleString("en-US")} ${ck}`);
      return td;
    }
    if (ck === "steps_per_run" || ck === "avg_steps") {
      const effSt = tierSteps != null ? tierSteps : null;
      td.className = isOpp ? "num v9-num v9-mono-num v9-col-prog-740" : "num v9-mono-num v9-col-secondary"; td.textContent = (tierCalls > 0 && effSt != null && effSt > 0) ? fmtNum(Math.round(effSt / tierCalls)) : "\u2014"; return td;
    }
    if (ck === "model" || ck === "dominant_model") {
      const rawMdl = entity.entry?.[tier]?.dominant_model_label || entity.entry?.[tier]?.dominant_model_key || entity.model || "";
      const mdl = V9.UiShared?.normalizeModelLabel && rawMdl ? (V9.UiShared.normalizeModelLabel(rawMdl) || rawMdl) : rawMdl;
      td.setAttribute("data-col", "dominant_model");
      td.className = isOpp ? "v9-opp-col-model v9-col-prog-740" : "v9-col-secondary"; td.textContent = mdl || "\u2014"; return td;
    }
    const firstMap = { age: [isOpp ? "num v9-num v9-mono-num v9-col-prog-740" : "num v9-mono-num", entity.age], sessions: [isOpp ? "num v9-num v9-col-prog-740" : "num v9-col-secondary", entity.sessTxt], status: [isOpp ? "v9-col-prog-740" : "v9-col-secondary", entity.status] };
    if (ck in firstMap) { td.className = firstMap[ck][0]; td.textContent = isFirst ? (firstMap[ck][1] || "\u2014") : "\u2014"; return td; }
    if (ck === "cache_hit_pct") { td.className = "num v9-num v9-mono-num v9-col-prog-1024"; td.setAttribute("data-col", ck); td.textContent = "\u2014"; return td; }
    td.className = ck === "actions" ? (isOpp ? "v9-col-actions v9-col-prog-1024" : "v9-col-actions-sticky") : "v9-col-secondary"; td.textContent = "\u2014"; return td;
  }
  function syncShareHeaderScale(table, ths, scaleMax) {
    if (table.classList?.contains?.("v9-opp-table")) return;
    if (table.tHead?.dataset) table.tHead.dataset.v9ScaleMax = String(scaleMax);
    const shareHost = table.tHead?.querySelector?.('[data-sort-key="share"]') || ths.find((th) => th.getAttribute?.("data-col") === "share"); if (!shareHost) return;
    let lbl = shareHost.querySelector?.(".v9-th-lbl"); const sortInd = shareHost.querySelector?.(".v9-sort-ind") || null;
    if (!lbl) {
      lbl = mkEl("span", "v9-th-lbl", null, "Share");
      if (sortInd) { Array.from(shareHost.childNodes || []).forEach((n) => { if (n.nodeType === 3) { if (n.remove) n.remove(); else shareHost.removeChild?.(n); } }); shareHost.insertBefore(lbl, sortInd); }
      else { clearNode(shareHost); shareHost.appendChild(lbl); }
    } else lbl.textContent = "Share";
    let scEl = shareHost.querySelector?.(".v9-th-scale");
    if (Number.isFinite(scaleMax) && scaleMax < 100) {
      const scTxt = ` \u00b7 0\u2013${Math.round(scaleMax)}%`;
      if (!scEl) { scEl = mkEl("span", "v9-th-scale", null, scTxt); if (sortInd && sortInd.parentNode === shareHost) shareHost.insertBefore(scEl, sortInd); else if (lbl.parentNode === shareHost && lbl.nextSibling) shareHost.insertBefore(scEl, lbl.nextSibling); else shareHost.appendChild(scEl); }
      else scEl.textContent = scTxt;
    } else if (scEl) { if (scEl.remove) scEl.remove(); else scEl.parentNode?.removeChild?.(scEl); }
  }
  function applyDifficultyToTables(bundle) {
    const b = bundle || lastBundle || V9.state?.bundle, WD = getWD(); if (!b || !WD) return;
    const tab = getTab(), diffKind = (tab === "projects" && b.project_scope && b.project_sessions_series) ? "sessions" : tab;
    if (getEffectiveDifficulty(b, diffKind) !== "split") return;
    const def = PANELS.find((p) => p.key === tab), tbody = def && (def.tbodyId ? document.getElementById(def.tbodyId) : document.querySelector?.("#v9ProjTableWrap table tbody")), table = tbody?.closest?.("table");
    if (!tbody || !table) return;
    const isOpp = Boolean(table.classList?.contains?.("v9-opp-table"));
    const ths = Array.from(table.tHead?.rows?.[0]?.cells || []), metric = "tokens";
    const fbCols = tab === "models" ? ["model", "share", "calls", "errors", metric] : (tab === "subagents" ? ["role", "share", "runs", "errors", "steps_per_run", "model", metric] : (b.project_scope ? ["name", "age", "status", "share", "errors", "steps", "tokens", "actions"] : ["name", "age", "sessions", "share", "errors", metric, "actions"]));
    const colKeys = ths.length ? ths.map((th, i) => th.getAttribute("data-col") || th.getAttribute("data-sort-key") || th.querySelector?.("[data-sort-key]")?.getAttribute?.("data-sort-key") || fbCols[i] || "extra") : fbCols;
    const rawEntities = gatherTableEntities(b, tab, metric), sNum = (v) => (Number.isFinite(Number(v)) ? Number(v) : 0);
    const totalVal = rawEntities.reduce((acc, e) => acc + Math.max(0, sNum(e.val)), 0) || 1;
    const totalTok = rawEntities.reduce((acc, e) => acc + Math.max(0, sNum(e.tokens ?? e.val)), 0) || 1;
    const totalSteps = rawEntities.reduce((acc, e) => acc + Math.max(0, sNum(e.steps)), 0) || 1;
    const depCmp = (a, b) => Number(Boolean(isDepRow(a))) - Number(Boolean(isDepRow(b)));
    const baseEnt = rawEntities.slice().sort((a, b) => depCmp(a, b) || (sNum(b.tokens) - sNum(a.tokens)) || (sNum(b.steps) - sNum(a.steps)));
    const TS = V9.TableSort, entities = TS?.sortItems ? TS.sortItems(baseEnt, diffKind, { share: (e) => (isOpp ? (sNum(e.tokens) / totalTok) + (sNum(e.steps) / totalSteps) : sNum(e.tokens) / totalTok), tokens_pct: (e) => (sNum(e.tokens) / totalTok) * 100, steps_pct: (e) => (sNum(e.steps) / totalSteps) * 100, model: { type: "text", get: (e) => e.model || e.name || "" }, tok_per_step: (e) => (sNum(e.steps) > 0 && sNum(e.tokens) > 0 ? sNum(e.tokens) / sNum(e.steps) : null), steps_per_run: (e) => (sNum(e.calls) > 0 ? sNum(e.steps) / sNum(e.calls) : null), sessions: (e) => sNum(e.calls) }).sort(depCmp) : baseEnt;
    const surface = (V9.cssVar && V9.cssVar("--bg-surface", "")) || (isDark() ? "#0F172A" : "#FFFFFF"), soloKey = V9.state?.[soloStateProp(tab)] || "";
    clearNode(tbody);
    const emptyRow = () => { const tr = mkEl("tr", "v9-empty-row"); tr.appendChild(mkEl("td", "v9-cell-sub", { colspan: String(colKeys.length) }, "No activity recorded in this window.")); tbody.appendChild(tr); };
    if (!entities.length) { emptyRow(); return; }
    const { map: diffMap } = WD.resolveDiffMap(b, diffKind), sectionTotals = WD.resolveSectionHorizonTotals(diffMap, metric);
    const stepTotals = isOpp ? WD.resolveSectionHorizonTotals(diffMap, "steps") : null;
    const isLive = Boolean(b && b.live !== false && (!b.period || (b.period.live !== false && Number(b.period.offset ?? 0) >= 0))), spanTag = (typeof V9.getActiveSpanTag === "function" ? V9.getActiveSpanTag(b) : "") || "Span", rowsPlan = [], scaleItems = [], oppRows = [], activeOppRows = [], depOppRows = [];
    entities.forEach((entity) => {
      const valS = WD.sumTierTotals(entity.entry, metric, entity.val, entity.key), callS = WD.sumTierTotals(entity.entry, metric, entity.calls, entity.key);
      const stepS = entity.steps != null ? WD.sumTierTotals(entity.entry, "steps", entity.steps, entity.key) : null, tokS = entity.tokens != null ? WD.sumTierTotals(entity.entry, "tokens", entity.tokens, entity.key) : null;
      WD.TIERS.filter((t) => valS[t] > 0 || callS[t] > 0).forEach((tier, tIdx) => {
        const sharePct = (valS[tier] / totalVal) * 100, winShares = WD.resolveTierWindowShares(entity.entry, tier, metric, entity, sectionTotals, isLive);
        let oppRow = null;
        if (isOpp) {
          const tb = entity.entry && !Array.isArray(entity.entry[tier]) && typeof entity.entry[tier] === "object" ? entity.entry[tier] : null;
          const winSteps = WD.resolveTierWindowShares(entity.entry, tier, "steps", entity, stepTotals, isLive);
          const mkSub = (sub, live) => (live && sub && typeof sub === "object" && sub.live !== false ? { live: true, tokens: sub.tokens, steps: sub.steps } : { live: false });
          const tTok = tokS?.[tier] ?? 0, tStp = stepS?.[tier] ?? 0;
          oppRow = {
            tokens: tTok, steps: tStp, tok_per_step: tStp > 0 && tTok > 0 ? tTok / tStp : null,
            last_5h: mkSub(tb?.last_5h, winSteps.live5 || winShares.live5), last_7d: mkSub(tb?.last_7d, winSteps.live7 || winShares.live7),
            prev_5h: mkSub(tb?.prev_5h, winSteps.live5 || winShares.live5), prev_7d: mkSub(tb?.prev_7d, winSteps.live7 || winShares.live7),
            steps_pct: stepS ? (stepS[tier] / totalSteps) * 100 : 0, tokens_pct: tokS ? (tokS[tier] / totalTok) * 100 : sharePct,
          };
          oppRows.push(oppRow);
          if (isDepRow(entity)) depOppRows.push(oppRow);
          else activeOppRows.push(oppRow);
        }
        scaleItems.push({ sharePct, last5hPct: winShares.pct5, last7dPct: winShares.pct7, prev5hPct: winShares.prev5, prev7dPct: winShares.prev7 });
        rowsPlan.push({ entity, tier, isFirst: tIdx === 0, sharePct, winShares, oppRow, valS, callS, stepS, tokS });
      });
    });
    if (!rowsPlan.length) { emptyRow(); return; }
    const OC = V9.OpposingCaliper || root.V9?.OpposingCaliper;
    const overallAvg = isOpp && OC?.computeOverallAvg ? OC.computeOverallAvg(activeOppRows.length ? activeOppRows : depOppRows) : null;
    const scaleMax = WD.computeScaleMax(scaleItems), oppScale = isOpp ? (OC?.computeTrendScale ? OC.computeTrendScale(overallAvg != null ? oppRows.concat([{ tok_per_step: overallAvg }]) : oppRows, isLive) : { max: 100000 }) : null;
    syncShareHeaderScale(table, ths, scaleMax);
    if (isOpp && oppScale?.max > 0) {
      const lbl = OC?.formatCompact ? OC.formatCompact(oppScale.max) : String(Math.round(oppScale.max));
      const tpsHost = table.tHead?.querySelector?.('[data-sort-key="tok_per_step"]');
      const tpsScale = tpsHost?.querySelector?.(".v9-th-scale");
      if (tpsScale) tpsScale.textContent = `0\u2013${lbl}`;
      tpsHost?.setAttribute?.("aria-label", `Sort by tokens per step, scale 0 to ${lbl}`);
    }
    rowsPlan.forEach(({ entity, tier, isFirst, sharePct, winShares, oppRow, valS, callS, stepS, tokS }) => {
      const isSolo = Boolean(soloKey && soloKey === entity.key), cls = ["v9-wlu-diff-row", isFirst ? "is-group-start" : "", isSolo ? "is-solo" : (soloKey ? "is-dim" : "")].filter(Boolean).join(" ");
      const tr = mkEl("tr", cls, { "data-wlu-entity": entity.key, "data-tier": tier, tabindex: "0" });
      colKeys.forEach((ck, colIdx) => tr.appendChild(buildDiffCell({ WD, OC, tab, colIdx, ck, entity, tier, sharePct, winShares, scaleMax, spanTag, tierCalls: callS[tier], tierVal: valS[tier], tierSteps: stepS?.[tier], tierTok: tokS?.[tier], surface, isFirst, isOpp, oppRow, oppScale, isLive, overallAvg })));
      const toggleSolo = () => { const prop = soloStateProp(tab); if (V9.state) V9.state[prop] = V9.state[prop] === entity.key ? "" : entity.key; if (typeof lastRerenderFn === "function") lastRerenderFn(); else V9.Charts?.renderAllCharts?.(lastBundle || V9.state?.bundle); applyDifficultyToTables(lastBundle || V9.state?.bundle); };
      tr.addEventListener("click", toggleSolo); tr.addEventListener("keydown", (ev) => { if (ev.key === "Enter" || ev.key === " ") { ev.preventDefault(); toggleSolo(); } });
      tbody.appendChild(tr);
    });
  }
  function buildUnifiedBar(stack) {
    let bar = document.getElementById("v9WorkloadUnifiedBar");
    if (!bar) {
      bar = mkEl("div", "v9-wlu-bar", { id: "v9WorkloadUnifiedBar" });
      const left = mkEl("div", "v9-wlu-head-left"), titleEl = mkEl("h2", "v9-wlu-title", { id: "v9WorkloadUnifiedTitle" }, "Workload Over Time");
      V9.PlotHelp?.attach?.("workload", titleEl); left.append(titleEl, mkEl("span", "v9-wlu-meta", { id: "v9WorkloadUnifiedMeta" }, ""));
      const tablist = mkEl("div", "v9-wlu-tabs", { role: "tablist", "aria-label": "Workload view", focusgroup: "tablist nomemory" }), PP = V9.ProjectPalette || root.V9?.ProjectPalette;
      PANELS.forEach((p) => {
        const btn = PP?.createEntityTabButton ? PP.createEntityTabButton({ key: p.key, label: p.label, title: p.label, className: "v9-wlu-tab", activeClass: "is-active", role: "tab", dataAttr: "data-wlu-tab", dataValue: p.key, active: false, onClick: () => setTab(p.key) }) : mkEl("button", "v9-wlu-tab", { type: "button", role: "tab", id: p.tabId, "data-wlu-tab": p.key, "aria-controls": p.cardId, "aria-selected": "false", "aria-label": p.label, title: p.label, tabindex: "-1" }, p.label);
        btn.id = p.tabId; btn.setAttribute("aria-controls", p.cardId); btn.setAttribute("tabindex", "-1"); if (!PP?.createEntityTabButton) btn.addEventListener("click", () => setTab(p.key));
        tablist.appendChild(btn);
      });
      tablist.addEventListener("keydown", (ev) => {
        if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(ev.key)) return; ev.preventDefault();
        const tabs = Array.from(tablist.querySelectorAll('[role="tab"]')), idx = Math.max(0, tabs.findIndex((t) => t === document.activeElement || t.getAttribute("aria-selected") === "true"));
        const nextIdx = ev.key === "Home" ? 0 : (ev.key === "End" ? tabs.length - 1 : (idx + (ev.key === "ArrowRight" ? 1 : -1) + tabs.length) % tabs.length);
        if (tabs[nextIdx]) { tabs[nextIdx].focus(); setTab(tabs[nextIdx].getAttribute("data-wlu-tab")); }
      });
      bar.append(left, tablist);
    } else { const titleEl = bar.querySelector("#v9WorkloadUnifiedTitle"); if (titleEl) V9.PlotHelp?.attach?.("workload", titleEl); }
    if (bar.parentNode !== stack || stack.firstElementChild !== bar) stack.insertBefore(bar, stack.firstChild);
    return bar;
  }
  function wrapQuotaPrefix(caretToggle) {
    const avgBtn = caretToggle?.querySelector?.('button[data-caret-mode="avg"]'); if (!avgBtn || avgBtn.querySelector?.(".v9-quota-prefix")) return;
    const span = avgBtn.querySelector?.("span:not(.v9-quota-prefix)") || Array.from(avgBtn.children || []).find((c) => c.tagName === "SPAN"), txt = span ? String(span.textContent || "") : "";
    if (span && txt.startsWith("Quota: ")) { clearNode(span); span.append(mkEl("span", "v9-quota-prefix", null, "Quota: "), document.createTextNode(txt.slice(7))); }
  }
  const detachNode = (n) => { if (n?.parentNode) n.parentNode.removeChild(n); };
  function parkNode(card, node) {
    if (!card || !node) return;
    setHiddenState(node, true);
    let park = card.querySelector(".v9-wlu-park");
    if (!park) { park = mkEl("div", "v9-wlu-park", { hidden: true, "aria-hidden": "true" }); setHiddenState(park, true); card.appendChild(park); }
    if (node.parentNode !== park) park.appendChild(node);
  }
  function getTierLegendNode(key, hide) {
    let leg = tierLegendNodes.get(key);
    if (!leg || leg.ownerDocument !== document) {
      leg = mkEl("div", "v9-wlu-tier-legend", { "aria-label": "Tier shading legend" });
      [["is-h", "High"], ["is-m", "Mid"], ["is-l", "Low"]].forEach(([cls, txt]) => {
        const item = mkEl("span", "v9-wlu-leg-item"); item.append(mkEl("span", `v9-wlu-swatch ${cls}`, { "aria-hidden": "true" }), document.createTextNode(txt)); leg.appendChild(item);
      });
      tierLegendNodes.set(key, leg);
    }
    setHiddenState(leg, hide); return leg;
  }
  function collectExtraControls(def, card, tab, scoped, effDiff) {
    const extraNodes = [], caret = def.key === "models" ? document.getElementById("v9ModelCaretToggle") : null, sessCtrl = def.key === "projects" ? document.getElementById("v9ProjSessionCtrl") : null;
    if (caret) { if (tab === "models" && effDiff !== "split") { wrapQuotaPrefix(caret); setHiddenState(caret, false); extraNodes.push(caret); } else parkNode(card, caret); }
    if (sessCtrl) {
      if (tab === "projects" && scoped) { if (sessCtrl.style) sessCtrl.style.textTransform = "none"; const lbl = sessCtrl.querySelector?.("label"); if (lbl?.style) lbl.style.textTransform = "none"; setHiddenState(sessCtrl, false); extraNodes.push(sessCtrl); }
      else parkNode(card, sessCtrl);
    }
    extraNodes.forEach(detachNode);
    const oldBridge = card.querySelector(".v9-wlu-bridge"); if (oldBridge) detachNode(oldBridge);
    return extraNodes;
  }
  function syncBidirControlBar(def, ctx) {
    const card = document.getElementById(def.cardId), chartEl = document.getElementById(def.chartId); if (!card || !chartEl || !chartEl.parentNode) return;
    const { canSplit, effDiff, hasDeprecated, tab, scoped, soloProp, soloLabel } = ctx, extraNodes = collectExtraControls(def, card, tab, scoped, effDiff);
    const BP = V9.BidirectionalPlot || root.V9?.BidirectionalPlot; if (!BP?.renderControlBar) { extraNodes.forEach((n) => card.appendChild(n)); return; }
    let host = card.querySelector(".v9-bidir-controls-host");
    if (!host) { host = mkEl("div", "v9-bidir-controls-host", { "data-bidir-host": def.key }); chartEl.parentNode.insertBefore(host, chartEl.nextSibling); }
    else if (chartEl.nextElementSibling !== host && host.parentNode === chartEl.parentNode) chartEl.parentNode.insertBefore(host, chartEl.nextSibling);
    const tierLegendNode = getTierLegendNode(def.key, effDiff !== "split"); detachNode(tierLegendNode);
    const apply = () => { const b = lastBundle || V9.state?.bundle; sync(b); refreshActiveChart(b); };
    BP.renderControlBar(host, { ...bidirPrefs, isBilling: false, canSplit, difficulty: effDiff, hasDeprecated, extraNodes, tierLegendNode, soloLabel }, {
      onViewMode: (v) => {
        if (v === "split") { setDifficulty("split"); return; }
        const cur = lastBundle || V9.state?.bundle, prevDiff = getDifficulty();
        bidirPrefs.mode = v === "combined" ? "combined" : "by_model";
        if (V9.state) V9.state.workloadDiff = "combined"; lsSet(DIFF_KEY, "combined");
        if (prevDiff === "split") restoreCombinedTables(cur);
        sync(cur); refreshActiveChart(cur);
      },
      onMode: (v) => { bidirPrefs.mode = v === "combined" ? "combined" : "by_model"; apply(); },
      onShowAvg: (v) => { bidirPrefs.showAvg = Boolean(v); apply(); },
      onHideDeprecated: (v) => { bidirPrefs.hideDeprecated = Boolean(v); apply(); },
      onClearSolo: () => { const cur = lastBundle || V9.state?.bundle; if (V9.state) V9.state[soloProp] = ""; if (typeof lastRerenderFn === "function") lastRerenderFn(); sync(cur); refreshActiveChart(cur); },
    });
    extraNodes.forEach((n) => { if (!n.parentNode) (host.querySelector?.(".v9-bidir-controls") || host).appendChild(n); });
  }
  function syncCadenceCard(bundle) {
    const CL = V9.CadenceLinear || root.V9?.CadenceLinear, card = document.getElementById("v9CadenceCard"), b = bundle || lastBundle || V9.state?.bundle, hh = b?.hourly_horizons;
    if (!CL || !card) return;
    let ctrlHost = card.querySelector(".v9-cadence-controls-host"), ribbonHost = document.getElementById("v9CadenceDaypartRibbon");
    if (!hh || typeof hh !== "object") { if (ctrlHost) setHiddenState(ctrlHost, true); if (ribbonHost) setHiddenState(ribbonHost, true); return; }
    if (!ctrlHost) {
      ctrlHost = mkEl("div", "v9-bidir-controls-host v9-cadence-controls-host");
      const chartEl = document.getElementById("v9CadenceChart"), anchor = chartEl && chartEl.parentNode === card ? chartEl : card.querySelector(".v9-card-head");
      if (anchor?.parentNode) anchor.parentNode.insertBefore(ctrlHost, anchor.nextSibling); else card.appendChild(ctrlHost);
    }
    if (!ribbonHost) { ribbonHost = mkEl("div", "v9-daypart-ribbon", { id: "v9CadenceDaypartRibbon" }); const foot = document.getElementById("v9CadenceFoot"); if (foot && foot.parentNode === card) card.insertBefore(ribbonHost, foot); else card.appendChild(ribbonHost); }
    setHiddenState(ctrlHost, false); setHiddenState(ribbonHost, false);
    const mRows = [b.model_usage_vs_target, b.model_balance, b.model_breakdown].find((a) => Array.isArray(a) && a.length) || [], modelColorMap = {};
    Object.keys(hh.by_model || {}).forEach((k, i) => {
      const meta = mRows.find((r) => r && (r.model_key === k || r.key === k)), vnd = meta?.vendor_family || meta?.pool_key || meta?.pool || "";
      const c = meta && isDepRow(meta) && typeof V9.getDeprecatedModelColor === "function" ? V9.getDeprecatedModelColor(k, i) : (typeof V9.getModelColor === "function" ? V9.getModelColor(meta || k, vnd, false) : (typeof V9.getSeriesColor === "function" ? V9.getSeriesColor(i) : ""));
      if (c) modelColorMap[k] = c;
    });
    const rerun = () => { const cur = lastBundle || V9.state?.bundle || b; syncCadenceCard(cur); refreshActiveChart(cur); };
    CL.renderControls?.(ctrlHost, { ...cadencePrefs, mode: normCadMode(cadencePrefs.mode), isLive: hh.is_live, hasLast7d: hh.has_last_7d, hasLast5h: hh.has_last_5h, bundle: b }, { onMode: (m) => { cadencePrefs.mode = normCadMode(m); rerun(); }, onShowBands: (on) => { cadencePrefs.showBands = Boolean(on); rerun(); }, onResetFocus: () => { cadencePrefs.focusDaypart = null; rerun(); } });
    CL.renderDaypartRibbon?.(ribbonHost, hh, cadencePrefs.focusDaypart, (dp) => { cadencePrefs.focusDaypart = dp || null; rerun(); }, { modelColorMap, bundle: b });
  }
  function resizeActiveChart() {
    if (resizeRaf && typeof cancelAnimationFrame === "function") { cancelAnimationFrame(resizeRaf); resizeRaf = 0; }
    const def = PANELS.find((p) => p.key === getTab()), host = def && document.getElementById(def.chartId); if (!host) return;
    const run = () => { resizeRaf = 0; if (host.isConnected === false || host.closest?.("[hidden],.is-wlu-hidden") || host.clientWidth <= 0 || host.clientHeight <= 0) return; try { window.echarts?.getInstanceByDom?.(host)?.resize?.(); } catch (_e) {} };
    if (typeof requestAnimationFrame === "function") { let ran = false; const id = requestAnimationFrame(() => { ran = true; run(); }); if (!ran) resizeRaf = id; } else run();
  }
  function refreshActiveChart(bundle) { const b = bundle || lastBundle || V9.state?.bundle; if (b && V9.Charts?.renderAllCharts) V9.Charts.renderAllCharts(b); resizeActiveChart(); }
  function sync(bundle, rerenderFn, actions) {
    if (bundle) lastBundle = bundle; if (typeof rerenderFn === "function") lastRerenderFn = rerenderFn; if (actions && typeof actions === "object") lastActions = actions;
    const b = bundle || lastBundle || V9.state?.bundle, stack = document.getElementById("v9DailyStack"); if (!stack) return false;
    stack.classList.add("is-wlu-unified");
    const WD = getWD(), bar = buildUnifiedBar(stack), tab = getTab(), diff = getDifficulty(), scoped = Boolean(b?.project_scope); let activeEffDiff = diff;
    PANELS.forEach((def) => {
      const active = def.key === tab, btn = bar.querySelector(`[data-wlu-tab="${def.key}"]`);
      if (btn) { btn.setAttribute("aria-selected", active ? "true" : "false"); btn.setAttribute("tabindex", active ? "0" : "-1"); btn.classList?.toggle?.("is-active", active); if (def.key === "projects") { const lbl = scoped ? def.scopedLabel : def.label, lblEl = btn.querySelector?.(".v9-entity-tab-lbl"); if (lblEl) lblEl.textContent = lbl; else btn.textContent = lbl; btn.setAttribute("aria-label", lbl); btn.setAttribute("title", lbl); } }
      const card = document.getElementById(def.cardId);
      if (card) { card.setAttribute("role", "tabpanel"); card.setAttribute("aria-labelledby", def.tabId); if (active) { card.hidden = false; card.removeAttribute("hidden"); card.classList.remove("is-wlu-hidden"); } else { card.hidden = true; card.setAttribute("hidden", ""); card.classList.add("is-wlu-hidden"); } }
      const diffKind = (def.key === "projects" && scoped && b?.project_sessions_series) ? "sessions" : def.key;
      const entities = b ? gatherTableEntities(b, def.key, "tokens") : [];
      const tierCnt = b && WD?.countActiveDifficultyTiers ? WD.countActiveDifficultyTiers(b, diffKind, entities, "tokens") : 3;
      const canSplit = tierCnt >= 2, effDiff = (diff === "split" && canSplit) ? "split" : "combined"; if (active) activeEffDiff = effDiff;
      const hasDeprecated = entities.some(isDepRow), soloProp = soloStateProp(def.key);
      syncBidirControlBar(def, { canSplit, effDiff, hasDeprecated, tab, scoped, soloProp, soloLabel: String(V9.state?.[soloProp] || "") ? "Show All" : "" });
    });
    const metaEl = bar.querySelector("#v9WorkloadUnifiedMeta");
    if (metaEl) {
      const tag = V9.PeriodGrid?.CADENCE_TAGS?.[V9.state?.resolution] || (b?.period?.resolution ? `(${b.period.resolution})` : "(Daily)"), cad = String(tag).replace(/[()]/g, "");
      const runs = b ? gatherTableEntities(b, tab, "tokens").reduce((acc, e) => acc + Math.max(0, Number(e.calls || 0)), 0) : 0;
      metaEl.textContent = `${runs > 0 ? `${fmtNum(runs)} ${tab === "models" ? "calls" : (tab === "subagents" ? "runs" : "sess")} \u00b7 ` : ""}${cad} \u00b7 Tokens \u2191 \u00b7 Steps \u2193${activeEffDiff === "split" ? " \u00b7 L-M-H" : ""}`;
    }
    if (activeEffDiff === "split" && b) applyDifficultyToTables(b);
    syncCadenceCard(b); return true;
  }
  function restoreCombinedTables(bundle) { const b = bundle || lastBundle || V9.state?.bundle; if (!b) return; V9.WorkloadTables?.renderModelSection?.(b, lastRerenderFn); V9.WorkloadTables?.renderSubagentSection?.(b, lastRerenderFn); V9.ProjectView?.renderProjectsOrSessionsCard?.(b, lastActions || {}); }
  function setTab(nextTab) { const t = VALID_TABS.has(normKey(nextTab)) ? normKey(nextTab) : "models"; if (V9.state) V9.state.workloadTab = t; lsSet(TAB_KEY, t); sync(lastBundle || V9.state?.bundle); refreshActiveChart(lastBundle || V9.state?.bundle); return t; }
  function setDifficulty(nextDiff) { const d = VALID_DIFF.has(normKey(nextDiff)) ? normKey(nextDiff) : "combined", prev = getDifficulty(), b = lastBundle || V9.state?.bundle; if (V9.state) V9.state.workloadDiff = d; lsSet(DIFF_KEY, d); if (d === "combined" && prev === "split") restoreCombinedTables(b); sync(b); refreshActiveChart(b); return d; }
  function init(b, fn, actions) { if (!booted) { booted = true; if (V9.state) { V9.state.soloModel = ""; V9.state.soloSubagent = ""; V9.state.soloProject = ""; } } return sync(b || V9.state?.bundle, fn, actions); }
  function reset() { if (resizeRaf && typeof cancelAnimationFrame === "function") cancelAnimationFrame(resizeRaf); resizeRaf = 0; lastBundle = null; lastRerenderFn = null; lastActions = null; cadencePrefs.focusDaypart = null; const m = typeof document !== "undefined" ? document.getElementById("v9WorkloadUnifiedMeta") : null; if (m) m.textContent = ""; }
  const renderCard = (b, fn, actions) => sync(b || V9.state?.bundle, fn, actions);
  const exports = { init, sync, reset, renderCard, applyDifficultyToChart, applyDifficultyToTables, buildDemoDifficultyWorkload, getTab, setTab, getDifficulty, getEffectiveDifficulty, setDifficulty, isSplit, refreshActiveChart, getBidirPrefs, getCadencePrefs, syncCadenceCard };
  V9.WorkloadUnified = exports;
  if (root.V9 && root.V9 !== V9) root.V9.WorkloadUnified = exports;
})(typeof window !== "undefined" ? window : globalThis);
