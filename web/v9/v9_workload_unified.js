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

  const getWD = () => V9.WorkloadDiff || root.V9?.WorkloadDiff || null;
  const lsGet = (k) => { try { return window.localStorage?.getItem?.(k) || ""; } catch (_e) { return ""; } };
  const lsSet = (k, v) => { try { window.localStorage?.setItem?.(k, String(v)); } catch (_e) {} };
  const isDark = () => String(document?.documentElement?.getAttribute?.("data-theme") || V9.state?.theme || "").startsWith("dark");
  const normKey = (s) => String(s || "").trim().toLowerCase();
  const clearNode = (el) => { if (!el) return; if (typeof el.replaceChildren === "function") el.replaceChildren(); else while (el.firstChild) el.removeChild(el.firstChild); };
  const fmtNum = (n) => (typeof V9.fmtNum === "function" ? V9.fmtNum(n) : Math.round(Number(n || 0)).toLocaleString());
  const fmtVal = (v, m) => (m === "cost" ? (V9.fmtUsd ? V9.fmtUsd(v) : `$${Number(v || 0).toFixed(2)}`) : fmtNum(v));
  const safeErrCnt = (v) => { const n = Number(v); return Number.isFinite(n) && n > 0 ? n : 0; };
  const soloStateProp = (tab) => (tab === "models" ? "soloModel" : (tab === "subagents" ? "soloSubagent" : "soloProject"));
  const setHiddenState = (el, hide) => {
    if (!el) return;
    el.hidden = Boolean(hide);
    if (hide) { el.setAttribute?.("hidden", ""); el.classList?.add?.("hidden"); }
    else { el.removeAttribute?.("hidden"); el.classList?.remove?.("hidden"); }
  };
  const mkEl = (tag, cls, attrs, text) => {
    const el = document.createElement(tag);
    if (cls) el.className = cls;
    if (attrs) Object.keys(attrs).forEach((k) => { if (attrs[k] != null && attrs[k] !== false) { if (k === "id") el.id = String(attrs[k]); el.setAttribute(k, attrs[k] === true ? "" : String(attrs[k])); } });
    if (text != null) el.textContent = String(text);
    return el;
  };

  function getTab() {
    const mem = normKey(V9.state?.workloadTab);
    if (VALID_TABS.has(mem)) return mem;
    const saved = normKey(lsGet(TAB_KEY));
    return VALID_TABS.has(saved) ? saved : "models";
  }
  function getDifficulty() {
    const mem = normKey(V9.state?.workloadDiff);
    if (VALID_DIFF.has(mem)) return mem;
    const saved = normKey(lsGet(DIFF_KEY));
    return VALID_DIFF.has(saved) ? saved : "combined";
  }
  function getEffectiveDifficulty(bundle, kind) {
    if (getDifficulty() !== "split") return "combined";
    const b = bundle || lastBundle || V9.state?.bundle, WD = getWD();
    if (!b || !WD || typeof WD.countActiveDifficultyTiers !== "function") return "split";
    const tab = kind || getTab(), metric = V9.state?.metric === "tokens" ? "tokens" : "steps";
    const diffKind = (tab === "projects" && b.project_scope && b.project_sessions_series) ? "sessions" : tab;
    const entities = gatherTableEntities(b, diffKind === "sessions" ? "projects" : diffKind, metric);
    return WD.countActiveDifficultyTiers(b, diffKind, entities, metric) >= 2 ? "split" : "combined";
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

  function applyDifficultyToChart(kind, baseOpt, bundle, metric, tokens, widthPx) {
    const WD = getWD();
    if (!WD || getEffectiveDifficulty(bundle, kind) !== "split" || !baseOpt || !Array.isArray(baseOpt.series)) return baseOpt;
    const xData = Array.isArray(baseOpt.xAxis) ? (baseOpt.xAxis[0]?.data || []) : (baseOpt.xAxis?.data || []);
    const targetLen = xData.length;
    if (!targetLen) return baseOpt;
    const isCost = metric === "cost", surface = tokens?.barSeam || tokens?.surface || (isDark() ? "#0F172A" : "#FFFFFF"), seam = tokens?.barSeam || surface;
    const ds = V9.UiShared?.resolveBarDensityStyle ? V9.UiShared.resolveBarDensityStyle(seam, targetLen, 28) : { borderColor: seam, borderWidth: targetLen > 31 ? 0 : 1, borderRadius: targetLen > 31 ? 0 : [1, 1, 0, 0], barMaxWidth: 28 };
    const decal = WD.hatchDecalForSurface(surface), { map: diffMap, dates: diffDates } = WD.resolveDiffMap(bundle, kind), lookup = entityKeysForKind(bundle, kind), nextSeries = [];
    baseOpt.series.forEach((s) => {
      if (!s || s.type !== "bar") { nextSeries.push(s); return; }
      const baseName = String(s.name || ""), match = lookup.find((it) => it.labels.some((l) => normKey(l) === normKey(baseName)));
      const eKey = match ? match.key : baseName, rawEntry = WD.resolveEntityDiffEntry(diffMap, [eKey], match ? match.labels : [baseName]);
      const tiers = WD.binEntityTiers(rawEntry, targetLen, Array.isArray(s.data) ? s.data : [], metric, isCost, eKey, { targetDates: xData, bundle, widthPx, fallbackDates: diffDates });
      const baseColor = s.itemStyle?.color || (isDark() ? "#60A5FA" : "#2563EB");
      WD.TIERS.forEach((tier) => {
        const meta = WD.TIER_META[tier];
        const itemStyle = {
          color: tier === "H" ? baseColor : WD.blendTowardSurface(baseColor, surface, meta.weight),
          borderColor: s.itemStyle?.borderColor ?? ds.borderColor, borderWidth: s.itemStyle?.borderWidth ?? ds.borderWidth,
          borderRadius: tier === "L" ? (s.itemStyle?.borderRadius ?? ds.borderRadius) : 0,
        };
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
        return { key: k, name: lbl, color: col, calls, steps, tokens: tok, error_count: safeErrCnt(m.error_count ?? m.errors), error_rate_pct: m.error_rate_pct, val: metric === "tokens" ? tok : steps, entry: resolveEntry([k], [lbl, rawLbl]), ...hz(m) };
      }).filter((e) => e.calls > 0 || e.val > 0);
    }
    if (tab === "subagents") {
      const rawList = bundle?.subagent_list || bundle?.project_scope?.subagent_list || [];
      const list = V9.WorkloadTables?.normalizeSubagentList ? V9.WorkloadTables.normalizeSubagentList(rawList) : rawList;
      return list.map((it, i) => {
        const runs = Number(it.runs || 0), steps = Number(it.steps || 0), tok = Number(it.tokens || 0);
        const rawMdl = it.dominant_model_label || it.dominant_model_key || "";
        const mdl = V9.UiShared?.normalizeModelLabel ? V9.UiShared.normalizeModelLabel(rawMdl) : String(rawMdl || "\u2014");
        return { key: it.role, name: it.role, color: V9.getRolePoolColor ? V9.getRolePoolColor(it) : fbCol(i), calls: runs, steps, tokens: tok, error_count: safeErrCnt(it.error_count ?? it.errors ?? it.failed_tool_steps), error_rate_pct: it.error_rate_pct, val: metric === "tokens" ? tok : steps, model: mdl || "\u2014", entry: resolveEntry([it.role], [it.role]), ...hz(it) };
      }).filter((e) => e.calls > 0 || e.val > 0);
    }
    if (bundle?.project_scope && bundle?.project_sessions_series) {
      const pss = bundle.project_sessions_series, labels = pss.labels || {};
      return (pss.sessions || []).map((s, i) => {
        const cid = s.conversation_id || "", steps = Number(s.window_steps ?? s.step_count ?? 0), tok = Number(s.window_tokens ?? s.tokens ?? 0);
        return { key: cid, name: s.title || labels[cid] || cid.slice(0, 8), color: V9.getSessionPoolColor ? V9.getSessionPoolColor(s, i) : fbCol(i), calls: 1, steps, tokens: tok, error_count: safeErrCnt(s.error_count ?? s.errors ?? s.failed_tool_steps), error_rate_pct: s.error_rate_pct, val: metric === "tokens" ? tok : steps, age: s.relative_age || "\u2014", status: String(s.status || "IDLE").toUpperCase(), entry: resolveEntry([cid], [labels[cid]]), ...hz(s) };
      }).filter((e) => e.val > 0 || e.steps > 0);
    }
    const rawProjs = collectProjectsList(bundle);
    return rawProjs.map((p, i) => {
      const pid = p.project_id || "", steps = Number(p.window_steps || 0), tok = Number(p.window_tokens || 0), actS = Number(p.active_sessions_count || 0), totS = Number(p.total_sessions || actS);
      const col = V9.ProjectPalette?.resolveProjectColor ? V9.ProjectPalette.resolveProjectColor(bundle, pid, p, rawProjs) : (V9.UiShared?.resolveProjectColor ? V9.UiShared.resolveProjectColor(bundle, pid, p) : fbCol(i));
      return { key: pid, name: p.project_name || pid, color: col, calls: actS, steps, tokens: tok, error_count: safeErrCnt(p.error_count ?? p.errors ?? p.failed_tool_steps), error_rate_pct: p.error_rate_pct, sessTxt: `${actS} / ${totS}`, val: metric === "tokens" ? tok : steps, age: p.relative_age || "\u2014", entry: resolveEntry([pid], [p.project_name]), ...hz(p) };
    }).filter((e) => e.val > 0);
  }

  function buildDiffCell(ctx) {
    const { WD, tab, colIdx, ck, entity, tier, sharePct, winShares, scaleMax, spanTag, tierCalls, tierVal, tierSteps, tierTok, surface, isFirst } = ctx;
    const td = mkEl("td", "", {}), meta = WD.TIER_META[tier];
    const col = tier === "H" ? entity.color : WD.blendTowardSurface(entity.color, surface, meta.weight);
    if (colIdx === 0 && (tab === "subagents" ? ck === "role" : ["model", "role", "name"].includes(ck))) {
      const wrap = mkEl("span", "v9-wlu-row-name"), sw = mkEl("span", `v9-wlu-swatch-inline ${meta.cls}`, { "aria-hidden": "true" });
      sw.style.backgroundColor = col;
      wrap.append(sw, mkEl("span", `v9-wlu-row-lbl${isFirst ? "" : " is-sub"}`, { title: `${entity.name} \u00b7 ${meta.label}` }, entity.name), mkEl("span", "v9-wlu-tier-pill", { "data-tier": tier }, tier));
      td.appendChild(wrap); return td;
    }
    if (ck === "share") {
      td.className = "v9-bar-cell v9-col-share-caliper";
      td.appendChild(WD.buildCaliperCellDom({
        sharePct, last5hPct: winShares.pct5, last7dPct: winShares.pct7, prev5hPct: winShares.prev5, prev7dPct: winShares.prev7,
        live5h: winShares.live5, live7d: winShares.live7, color: col, scaleMax, spanTag,
      }));
      return td;
    }
    if (ck === "errors") {
      td.className = "num v9-num v9-col-errors v9-mono-num";
      td.setAttribute("data-col", "errors");
      const tierErr = safeErrCnt(entity.entry?.[tier]?.error_count ?? entity.entry?.[tier]?.errors);
      td.appendChild(tierErr > 0
        ? mkEl("span", "v9-inline-err-pill", { title: `${fmtNum(tierErr)} errors` }, fmtNum(tierErr))
        : mkEl("span", "v9-muted-zero v9-cell-sub", null, "\u2014"));
      return td;
    }
    const numMap = { calls: tierCalls, runs: tierCalls, steps: tierSteps != null ? tierSteps : tierVal, tokens: tierTok != null ? tierTok : tierVal };
    if (ck in numMap) { td.className = ck === "tokens" ? "num v9-mono-num v9-col-secondary" : "num v9-mono-num"; td.textContent = fmtNum(numMap[ck]); return td; }
    if (ck === "steps_per_run") {
      const effSt = tierSteps != null ? tierSteps : (V9.state?.metric === "tokens" ? null : tierVal);
      td.className = "num v9-mono-num v9-col-secondary"; td.textContent = (tierCalls > 0 && effSt != null && effSt > 0) ? fmtNum(Math.round(effSt / tierCalls)) : "\u2014"; return td;
    }
    if (ck === "model") {
      const rawMdl = entity.entry?.[tier]?.dominant_model_label || entity.entry?.[tier]?.dominant_model_key || entity.model || "";
      const mdl = V9.UiShared?.normalizeModelLabel && rawMdl ? (V9.UiShared.normalizeModelLabel(rawMdl) || rawMdl) : rawMdl;
      td.className = "v9-col-secondary"; td.textContent = mdl || "\u2014"; return td;
    }
    const firstMap = { age: ["num v9-mono-num", entity.age], sessions: ["num v9-col-secondary", entity.sessTxt], status: ["v9-col-secondary", entity.status] };
    if (ck in firstMap) { td.className = firstMap[ck][0]; td.textContent = isFirst ? (firstMap[ck][1] || "\u2014") : "\u2014"; return td; }
    td.className = ck === "actions" ? "v9-col-actions-sticky" : "v9-col-secondary"; td.textContent = "\u2014";
    return td;
  }

  function syncShareHeaderScale(table, ths, scaleMax) {
    if (table.tHead?.dataset) table.tHead.dataset.v9ScaleMax = String(scaleMax);
    const shareBtn = table.tHead?.querySelector?.('[data-sort-key="share"]');
    const shareHost = shareBtn || ths.find((th) => th.getAttribute?.("data-col") === "share");
    if (!shareHost) return;
    let lbl = shareHost.querySelector?.(".v9-th-lbl");
    const sortInd = shareHost.querySelector?.(".v9-sort-ind") || null;
    if (!lbl) {
      lbl = mkEl("span", "v9-th-lbl", null, "Share");
      if (sortInd) {
        Array.from(shareHost.childNodes || []).forEach((n) => { if (n.nodeType === 3) { if (n.remove) n.remove(); else shareHost.removeChild?.(n); } });
        shareHost.insertBefore(lbl, sortInd);
      } else { clearNode(shareHost); shareHost.appendChild(lbl); }
    } else { lbl.textContent = "Share"; }
    let scEl = shareHost.querySelector?.(".v9-th-scale");
    if (Number.isFinite(scaleMax) && scaleMax < 100) {
      const scTxt = ` \u00b7 0\u2013${Math.round(scaleMax)}%`;
      if (!scEl) {
        scEl = mkEl("span", "v9-th-scale", null, scTxt);
        if (sortInd && sortInd.parentNode === shareHost) shareHost.insertBefore(scEl, sortInd);
        else if (lbl.parentNode === shareHost && lbl.nextSibling) shareHost.insertBefore(scEl, lbl.nextSibling);
        else shareHost.appendChild(scEl);
      } else { scEl.textContent = scTxt; }
    } else if (scEl) { if (scEl.remove) scEl.remove(); else scEl.parentNode?.removeChild?.(scEl); }
  }

  function applyDifficultyToTables(bundle) {
    const b = bundle || lastBundle || V9.state?.bundle, WD = getWD();
    if (!b || !WD) return;
    const tab = getTab(), diffKind = (tab === "projects" && b.project_scope && b.project_sessions_series) ? "sessions" : tab;
    if (getEffectiveDifficulty(b, diffKind) !== "split") return;
    const def = PANELS.find((p) => p.key === tab);
    const tbody = def && (def.tbodyId ? document.getElementById(def.tbodyId) : document.querySelector?.("#v9ProjTableWrap table tbody"));
    const table = tbody?.closest?.("table");
    if (!tbody || !table) return;
    const ths = Array.from(table.tHead?.rows?.[0]?.cells || []), metric = V9.state?.metric === "tokens" ? "tokens" : "steps";
    const fbCols = tab === "models" ? ["model", "share", "calls", "errors", metric] : (tab === "subagents" ? ["role", "share", "runs", "errors", "steps_per_run", "model", metric] : (b.project_scope ? ["name", "age", "status", "share", "errors", "steps", "tokens", "actions"] : ["name", "age", "sessions", "share", "errors", metric, "actions"]));
    const colKeys = ths.length ? ths.map((th, i) => th.getAttribute("data-col") || th.getAttribute("data-sort-key") || th.querySelector?.("[data-sort-key]")?.getAttribute?.("data-sort-key") || fbCols[i] || "extra") : fbCols;
    const entities = gatherTableEntities(b, tab, metric), totalVal = entities.reduce((acc, e) => acc + Math.max(0, Number(e.val || 0)), 0) || 1;
    const surface = (V9.cssVar && V9.cssVar("--bg-surface", "")) || (isDark() ? "#0F172A" : "#FFFFFF"), soloKey = V9.state?.[soloStateProp(tab)] || "";
    clearNode(tbody);
    if (!entities.length) { const tr = mkEl("tr", "v9-empty-row"); tr.appendChild(mkEl("td", "v9-cell-sub", { colspan: String(colKeys.length) }, "No activity recorded in this window.")); tbody.appendChild(tr); return; }
    const { map: diffMap } = WD.resolveDiffMap(b, diffKind), sectionTotals = WD.resolveSectionHorizonTotals(diffMap, metric);
    const isLive = b?.live !== false, spanTag = (typeof V9.getActiveSpanTag === "function" ? V9.getActiveSpanTag(b) : "") || "Span";
    const rowsPlan = [], scaleItems = [];
    entities.forEach((entity) => {
      const valS = WD.sumTierTotals(entity.entry, metric, entity.val, entity.key), callS = WD.sumTierTotals(entity.entry, metric, entity.calls, entity.key);
      const stepS = entity.steps != null ? WD.sumTierTotals(entity.entry, "steps", entity.steps, entity.key) : null, tokS = entity.tokens != null ? WD.sumTierTotals(entity.entry, "tokens", entity.tokens, entity.key) : null;
      const activeTiers = WD.TIERS.filter((t) => valS[t] > 0 || callS[t] > 0);
      activeTiers.forEach((tier, tIdx) => {
        const sharePct = (valS[tier] / totalVal) * 100, winShares = WD.resolveTierWindowShares(entity.entry, tier, metric, entity, sectionTotals, isLive);
        scaleItems.push({ sharePct, last5hPct: winShares.pct5, last7dPct: winShares.pct7, prev5hPct: winShares.prev5, prev7dPct: winShares.prev7 });
        rowsPlan.push({ entity, tier, isFirst: tIdx === 0, sharePct, winShares, valS, callS, stepS, tokS });
      });
    });
    if (!rowsPlan.length) { const tr = mkEl("tr", "v9-empty-row"); tr.appendChild(mkEl("td", "v9-cell-sub", { colspan: String(colKeys.length) }, "No activity recorded in this window.")); tbody.appendChild(tr); return; }
    const scaleMax = WD.computeScaleMax(scaleItems);
    syncShareHeaderScale(table, ths, scaleMax);
    rowsPlan.forEach(({ entity, tier, isFirst, sharePct, winShares, valS, callS, stepS, tokS }) => {
      const isSolo = Boolean(soloKey && soloKey === entity.key);
      const cls = ["v9-wlu-diff-row", isFirst ? "is-group-start" : "", isSolo ? "is-solo" : (soloKey ? "is-dim" : "")].filter(Boolean).join(" ");
      const tr = mkEl("tr", cls, { "data-wlu-entity": entity.key, "data-tier": tier, tabindex: "0" });
      colKeys.forEach((ck, colIdx) => tr.appendChild(buildDiffCell({
        WD, tab, colIdx, ck, entity, tier, sharePct, winShares, scaleMax, spanTag,
        tierCalls: callS[tier], tierVal: valS[tier], tierSteps: stepS?.[tier], tierTok: tokS?.[tier], surface, isFirst,
      })));
      const toggleSolo = () => {
        const prop = soloStateProp(tab);
        if (V9.state) V9.state[prop] = V9.state[prop] === entity.key ? "" : entity.key;
        if (typeof lastRerenderFn === "function") lastRerenderFn(); else V9.Charts?.renderAllCharts?.(lastBundle || V9.state?.bundle);
        applyDifficultyToTables(lastBundle || V9.state?.bundle);
      };
      tr.addEventListener("click", toggleSolo);
      tr.addEventListener("keydown", (ev) => { if (ev.key === "Enter" || ev.key === " ") { ev.preventDefault(); toggleSolo(); } });
      tbody.appendChild(tr);
    });
  }

  function buildUnifiedBar(stack) {
    let bar = document.getElementById("v9WorkloadUnifiedBar");
    if (!bar) {
      bar = mkEl("div", "v9-wlu-bar", { id: "v9WorkloadUnifiedBar" });
      const left = mkEl("div", "v9-wlu-head-left");
      const titleEl = mkEl("h2", "v9-wlu-title", { id: "v9WorkloadUnifiedTitle" }, "Workload Over Time");
      V9.PlotHelp?.attach?.("workload", titleEl);
      left.append(titleEl, mkEl("span", "v9-wlu-meta", { id: "v9WorkloadUnifiedMeta" }, ""));
      const tablist = mkEl("div", "v9-wlu-tabs", { role: "tablist", "aria-label": "Workload view", focusgroup: "tablist nomemory" });
      const PP = V9.ProjectPalette || root.V9?.ProjectPalette;
      PANELS.forEach((p) => {
        let btn;
        if (PP?.createEntityTabButton) {
          btn = PP.createEntityTabButton({ key: p.key, label: p.label, title: p.label, className: "v9-wlu-tab", activeClass: "is-active", role: "tab", dataAttr: "data-wlu-tab", dataValue: p.key, active: false, onClick: () => setTab(p.key) });
          btn.id = p.tabId; btn.setAttribute("aria-controls", p.cardId); btn.setAttribute("tabindex", "-1");
        } else {
          btn = mkEl("button", "v9-wlu-tab", { type: "button", role: "tab", id: p.tabId, "data-wlu-tab": p.key, "aria-controls": p.cardId, "aria-selected": "false", "aria-label": p.label, title: p.label, tabindex: "-1" }, p.label);
          btn.addEventListener("click", () => setTab(p.key));
        }
        tablist.appendChild(btn);
      });
      tablist.addEventListener("keydown", (ev) => {
        if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(ev.key)) return;
        ev.preventDefault();
        const tabs = Array.from(tablist.querySelectorAll('[role="tab"]'));
        const idx = Math.max(0, tabs.findIndex((t) => t === document.activeElement || t.getAttribute("aria-selected") === "true"));
        const nextIdx = ev.key === "Home" ? 0 : (ev.key === "End" ? tabs.length - 1 : (idx + (ev.key === "ArrowRight" ? 1 : -1) + tabs.length) % tabs.length);
        if (tabs[nextIdx]) { tabs[nextIdx].focus(); setTab(tabs[nextIdx].getAttribute("data-wlu-tab")); }
      });
      bar.append(left, tablist);
    } else {
      const titleEl = bar.querySelector("#v9WorkloadUnifiedTitle");
      if (titleEl) V9.PlotHelp?.attach?.("workload", titleEl);
    }
    if (bar.parentNode !== stack || stack.firstElementChild !== bar) stack.insertBefore(bar, stack.firstChild);
    return bar;
  }

  function wrapQuotaPrefix(caretToggle) {
    const avgBtn = caretToggle?.querySelector?.('button[data-caret-mode="avg"]');
    if (!avgBtn || avgBtn.querySelector?.(".v9-quota-prefix")) return;
    const span = avgBtn.querySelector?.("span:not(.v9-quota-prefix)") || Array.from(avgBtn.children || []).find((c) => c.tagName === "SPAN");
    const txt = span ? String(span.textContent || "") : "";
    if (span && txt.startsWith("Quota: ")) { clearNode(span); span.append(mkEl("span", "v9-quota-prefix", null, "Quota: "), document.createTextNode(txt.slice(7))); }
  }

  function ensureBridge(def) {
    const card = document.getElementById(def.cardId), host = document.getElementById(def.chartId);
    if (!card || !host || !host.parentNode) return null;
    let bridge = card.querySelector(".v9-wlu-bridge");
    if (!bridge) {
      bridge = mkEl("div", "v9-wlu-bridge", { "data-wlu-bridge": def.key });
      const ctrl = mkEl("div", "v9-wlu-bridge-ctrl"), seg = mkEl("div", "v9-wlu-seg", { role: "group", "aria-label": "Difficulty breakout" });
      [["combined", "Combined"], ["split", "L-M-H"]].forEach(([mode, lbl]) => {
        const btn = mkEl("button", "v9-wlu-seg-btn", { type: "button", "data-wlu-diff": mode, "aria-pressed": mode === "combined" ? "true" : "false" }, lbl);
        btn.addEventListener("click", () => setDifficulty(mode));
        seg.appendChild(btn);
      });
      ctrl.appendChild(seg);
      const leg = mkEl("div", "v9-wlu-tier-legend", { hidden: true, "aria-label": "Tier shading legend" });
      [["is-h", "H 100%"], ["is-m", "M 68%"], ["is-l", "L 38%"]].forEach(([cls, txt]) => {
        const item = mkEl("span", "v9-wlu-leg-item");
        item.append(mkEl("span", `v9-wlu-swatch ${cls}`, { "aria-hidden": "true" }), document.createTextNode(txt));
        leg.appendChild(item);
      });
      bridge.append(ctrl, leg);
    } else {
      const oldLbl = bridge.querySelector(".v9-wlu-bridge-lbl");
      if (oldLbl && oldLbl.parentNode) oldLbl.parentNode.removeChild(oldLbl);
    }
    const ctrl = bridge.querySelector(".v9-wlu-bridge-ctrl") || bridge;
    if (def.key === "models") {
      const caret = document.getElementById("v9ModelCaretToggle");
      if (caret) { wrapQuotaPrefix(caret); if (caret.parentNode !== ctrl) ctrl.appendChild(caret); }
    } else if (def.key === "projects") {
      const sessCtrl = document.getElementById("v9ProjSessionCtrl");
      if (sessCtrl) {
        if (sessCtrl.style) sessCtrl.style.textTransform = "none";
        const lbl = sessCtrl.querySelector?.("label");
        if (lbl?.style) lbl.style.textTransform = "none";
        if (sessCtrl.parentNode !== ctrl) ctrl.appendChild(sessCtrl);
      }
    }
    if (host.nextElementSibling !== bridge) host.parentNode.insertBefore(bridge, host.nextSibling);
    return bridge;
  }

  function resizeActiveChart() {
    if (resizeRaf && typeof cancelAnimationFrame === "function") { cancelAnimationFrame(resizeRaf); resizeRaf = 0; }
    const def = PANELS.find((p) => p.key === getTab()), host = def && document.getElementById(def.chartId);
    if (!host) return;
    const run = () => {
      resizeRaf = 0;
      if (host.isConnected === false || host.closest?.("[hidden],.is-wlu-hidden") || host.clientWidth <= 0 || host.clientHeight <= 0) return;
      try { window.echarts?.getInstanceByDom?.(host)?.resize?.(); } catch (_e) {}
    };
    if (typeof requestAnimationFrame === "function") { let ran = false; const id = requestAnimationFrame(() => { ran = true; run(); }); if (!ran) resizeRaf = id; }
    else run();
  }
  function refreshActiveChart(bundle) { const b = bundle || lastBundle || V9.state?.bundle; if (b && V9.Charts?.renderAllCharts) V9.Charts.renderAllCharts(b); resizeActiveChart(); }

  function sync(bundle, rerenderFn, actions) {
    if (bundle) lastBundle = bundle;
    if (typeof rerenderFn === "function") lastRerenderFn = rerenderFn;
    if (actions && typeof actions === "object") lastActions = actions;
    const b = bundle || lastBundle || V9.state?.bundle, stack = document.getElementById("v9DailyStack");
    if (!stack) return false;
    stack.classList.add("is-wlu-unified");
    const WD = getWD(), bar = buildUnifiedBar(stack), tab = getTab(), diff = getDifficulty(), scoped = Boolean(b?.project_scope);
    const metric = V9.state?.metric === "tokens" ? "tokens" : "steps";
    let activeEffDiff = diff;
    PANELS.forEach((def) => {
      const active = def.key === tab, btn = bar.querySelector(`[data-wlu-tab="${def.key}"]`);
      if (btn) {
        btn.setAttribute("aria-selected", active ? "true" : "false"); btn.setAttribute("tabindex", active ? "0" : "-1");
        btn.classList?.toggle?.("is-active", active);
        if (def.key === "projects") {
          const lbl = scoped ? def.scopedLabel : def.label, lblEl = btn.querySelector?.(".v9-entity-tab-lbl");
          if (lblEl) lblEl.textContent = lbl; else btn.textContent = lbl;
          btn.setAttribute("aria-label", lbl); btn.setAttribute("title", lbl);
        }
      }
      const card = document.getElementById(def.cardId);
      if (card) {
        card.setAttribute("role", "tabpanel"); card.setAttribute("aria-labelledby", def.tabId);
        if (active) { card.hidden = false; card.removeAttribute("hidden"); card.classList.remove("is-wlu-hidden"); }
        else { card.hidden = true; card.setAttribute("hidden", ""); card.classList.add("is-wlu-hidden"); }
      }
      const diffKind = (def.key === "projects" && scoped && b?.project_sessions_series) ? "sessions" : def.key;
      const tierCnt = b && WD?.countActiveDifficultyTiers ? WD.countActiveDifficultyTiers(b, diffKind, gatherTableEntities(b, def.key, metric), metric) : 3;
      const canSplit = tierCnt >= 2, effDiff = (diff === "split" && canSplit) ? "split" : "combined";
      if (active) activeEffDiff = effDiff;
      const bridge = ensureBridge(def);
      if (bridge) {
        const seg = bridge.querySelector(".v9-wlu-seg"), leg = bridge.querySelector(".v9-wlu-tier-legend");
        setHiddenState(seg, !canSplit);
        bridge.querySelectorAll("[data-wlu-diff]").forEach((el) => el.setAttribute("aria-pressed", el.getAttribute("data-wlu-diff") === effDiff ? "true" : "false"));
        setHiddenState(leg, effDiff !== "split");
        const caret = def.key === "models" ? document.getElementById("v9ModelCaretToggle") : null;
        const showCaret = Boolean(caret && tab === "models" && effDiff !== "split");
        if (caret) setHiddenState(caret, !showCaret);
        const sessCtrl = def.key === "projects" ? document.getElementById("v9ProjSessionCtrl") : null;
        const showSess = Boolean(sessCtrl && tab === "projects" && scoped);
        if (sessCtrl) setHiddenState(sessCtrl, !showSess);
        setHiddenState(bridge, !(canSplit || effDiff === "split" || showCaret || showSess));
      }
    });
    const metaEl = bar.querySelector("#v9WorkloadUnifiedMeta");
    if (metaEl) {
      const tag = V9.PeriodGrid?.CADENCE_TAGS?.[V9.state?.resolution] || (b?.period?.resolution ? `(${b.period.resolution})` : "(Daily)");
      const cad = String(tag).replace(/[()]/g, ""), runs = b ? gatherTableEntities(b, tab, metric).reduce((acc, e) => acc + Math.max(0, Number(e.calls || 0)), 0) : 0;
      const runPart = runs > 0 ? `${fmtNum(runs)} ${tab === "models" ? "calls" : (tab === "subagents" ? "runs" : "sess")} \u00b7 ` : "";
      metaEl.textContent = `${runPart}${cad} \u00b7 ${metric}${activeEffDiff === "split" ? " \u00b7 L-M-H" : ""}`;
    }
    if (activeEffDiff === "split" && b) applyDifficultyToTables(b);
    return true;
  }

  function restoreCombinedTables(bundle) {
    const b = bundle || lastBundle || V9.state?.bundle;
    if (!b) return;
    V9.WorkloadTables?.renderModelSection?.(b, lastRerenderFn);
    V9.WorkloadTables?.renderSubagentSection?.(b, lastRerenderFn);
    V9.ProjectView?.renderProjectsOrSessionsCard?.(b, lastActions || {});
  }
  function setTab(nextTab) {
    const t = VALID_TABS.has(normKey(nextTab)) ? normKey(nextTab) : "models";
    if (V9.state) V9.state.workloadTab = t;
    lsSet(TAB_KEY, t); sync(lastBundle || V9.state?.bundle); refreshActiveChart(lastBundle || V9.state?.bundle); return t;
  }
  function setDifficulty(nextDiff) {
    const d = VALID_DIFF.has(normKey(nextDiff)) ? normKey(nextDiff) : "combined", prev = getDifficulty(), b = lastBundle || V9.state?.bundle;
    if (V9.state) V9.state.workloadDiff = d;
    lsSet(DIFF_KEY, d);
    if (d === "combined" && prev === "split") restoreCombinedTables(b);
    sync(b); refreshActiveChart(b); return d;
  }
  function init(b, fn, actions) {
    if (!booted) { booted = true; if (V9.state) { V9.state.soloModel = ""; V9.state.soloSubagent = ""; V9.state.soloProject = ""; } }
    return sync(b || V9.state?.bundle, fn, actions);
  }
  function reset() {
    if (resizeRaf && typeof cancelAnimationFrame === "function") cancelAnimationFrame(resizeRaf);
    resizeRaf = 0; lastBundle = null; lastRerenderFn = null; lastActions = null;
    const metaEl = typeof document !== "undefined" ? document.getElementById("v9WorkloadUnifiedMeta") : null; if (metaEl) metaEl.textContent = "";
  }
  const renderCard = (b, fn, actions) => sync(b || V9.state?.bundle, fn, actions);
  const exports = { init, sync, reset, renderCard, applyDifficultyToChart, applyDifficultyToTables, buildDemoDifficultyWorkload, getTab, setTab, getDifficulty, getEffectiveDifficulty, setDifficulty, isSplit, refreshActiveChart };
  V9.WorkloadUnified = exports;
  if (root.V9 && root.V9 !== V9) root.V9.WorkloadUnified = exports;
})(typeof window !== "undefined" ? window : globalThis);
