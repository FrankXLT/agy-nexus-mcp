/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 -- Sortable Booktabs Table for Step Scale & Pace Deviation */
((global) => {
  "use strict";
  const root = global && global.window ? global.window : global || globalThis;
  const V9 = (root.AgyV9 = root.AgyV9 || root.V9 || {});
  if (!root.V9) root.V9 = V9;

  const SVG_NS = "http://www.w3.org/2000/svg", TABLE_STATE = new WeakMap(), localSortMap = {};
  const DEPRECATED_KEYS = new Set(["argon", "flash_3_8", "gpt_oss_120b"]), NO_TS_TITLE = "Timer timestamps not recorded on older saved runs.";
  const VALID_COL_RE = /^(#[0-9a-fA-F]{3,8}|var\(--[a-zA-Z0-9_-]+(?:\s*,\s*(?:#[0-9a-fA-F]{3,8}|var\(--[a-zA-Z0-9_-]+\)|rgba?\([0-9.,\s%]+\)|hsla?\([0-9.,\s%]+\)))?\)|rgba?\([0-9.,\s%]+\)|hsla?\([0-9.,\s%]+\))$/;
  const DIM_META = { subagents: ["Role", "role", "Model"], models: ["Model", "model", "Active Roles"], projects: ["Project", "project", "Top Roles"], sessions: ["Session", "session", "Top Roles"] };

  const fin = (v) => (v != null && typeof v !== "boolean" && (typeof v !== "string" || v.trim() !== "") && Number.isFinite(Number(v)) ? Number(v) : null);
  const safeCol = (c) => (typeof c === "string" && VALID_COL_RE.test(c.trim()) ? c.trim() : "var(--accent-primary)");
  const baseKeyOf = (v) => String(v == null ? "" : v).split("::")[0];
  const normKey = (v) => String(v == null ? "" : v).trim().toLowerCase().replace(/[\s.-]+/g, "_");
  const fmtInt = (v) => { const n = fin(v); return n === null ? "\u2014" : (typeof V9.fmtNum === "function" ? V9.fmtNum(n) : Math.max(0, Math.round(n)).toLocaleString("en-US")); };
  const esc = (s) => (typeof V9.escHtml === "function" ? V9.escHtml(s) : String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c])));
  const el = (tag, cls, text) => { const n = document.createElement(tag); if (cls) n.className = cls; if (text != null) n.textContent = String(text); return n; };
  const svgEl = (tag, attrs) => { const n = document.createElementNS(SVG_NS, tag); Object.keys(attrs || {}).forEach((k) => { if (attrs[k] != null) n.setAttribute(k, String(attrs[k])); }); return n; };
  const setChild = (p, child) => { if (typeof p.replaceChildren === "function") p.replaceChildren(child); else { p.textContent = ""; if (child) p.appendChild(child); } };
  const parseTableNode = (html, wrap) => (typeof DOMParser === "function" && html ? new DOMParser().parseFromString(wrap === "th" ? `<table><thead><tr>${html}</tr></thead></table>` : `<table><tbody><tr>${html}</tr></tbody></table>`, "text/html").body.querySelector(wrap) : null);

  function getFormatters() {
    const B = V9.TaskSizeBuckets || {};
    const fmtSps = B.formatTimePerStep || ((v) => { const n = fin(v); return n == null || n <= 0 ? "\u2014" : (n < 1 ? n.toFixed(2) : n.toFixed(1)) + "s"; });
    const fmtPaceRange = B.formatPaceRange || ((q) => {
      if (!Array.isArray(q) || q.length < 4) return "\u2014";
      const a = fin(q[1]), b = fin(q[3]);
      if (a == null || b == null || a <= 0 || b <= 0) return "\u2014";
      const f = (v) => (v < 1 ? v.toFixed(2) : v.toFixed(1)), lo = f(Math.min(a, b)), hi = f(Math.max(a, b));
      return lo === hi ? `${lo}s` : `${lo}\u2013${hi}s`;
    });
    const fmtTime = B.formatRunTime || ((v) => { const n = fin(v); return n == null || n <= 0 ? "\u2014" : Math.round(n) + "s"; });
    const fmtSteps = B.formatStepsRange || ((q) => (Array.isArray(q) && fin(q[1]) != null && fin(q[3]) != null ? Math.round(q[1]) + "\u2013" + Math.round(q[3]) : "\u2014"));
    return { fmtSps, fmtPaceRange, fmtTime, fmtSteps };
  }

  function enrichRows(rows, dim, bundle, depCtx) {
    const sfp = bundle?.speed_first_pass || null, metaMap = new Map(), depSet = new Set(DEPRECATED_KEYS);
    const dCtx = depCtx || V9.TaskSizeData?.buildDepContext?.(sfp || bundle) || null;
    const srcList = dim === "models" ? sfp?.by_model : (dim === "projects" ? sfp?.by_project : (dim === "sessions" ? sfp?.by_session : sfp?.by_role));
    (Array.isArray(sfp?.by_model) ? sfp.by_model : []).forEach((m) => {
      const k = normKey(m?.key ?? m?.model_key ?? m?.id);
      if (k && (m.deprecated || m.is_deprecated || m.is_sunset || m.is_retired)) depSet.add(k);
      else if (k && (m.deprecated === false || m.is_deprecated === false || m.is_sunset === false || m.is_retired === false)) depSet.delete(k);
    });
    (Array.isArray(srcList) ? srcList : []).forEach((it) => { if (it && typeof it === "object") [it.key, it.project_id, it.conversation_id, it.role, it.model_key, it.id].forEach((id) => { const k = String(id || "").trim(); if (k && !metaMap.has(k)) metaMap.set(k, it); }); });
    return (Array.isArray(rows) ? rows : []).map((raw) => {
      const r = raw && typeof raw === "object" ? raw : {}, bk = baseKeyOf(r.baseKey || r.key), m = metaMap.get(bk) || metaMap.get(r.key) || {};
      const isSplitRow = Boolean(r.effortKey || (typeof r.key === "string" && r.key.includes("::")));
      const mKey = String(r.model_key || m.model_key || bk).trim(), rFlag = Boolean(r.is_deprecated || r.is_sunset || r.is_retired), mFlag = Boolean(m.deprecated || m.is_deprecated || m.is_sunset || m.is_retired);
      const ctxDep = dim === "models" && (dCtx?.isDepKey ? dCtx.isDepKey(mKey) : depSet.has(normKey(mKey)));
      const dep = typeof r.deprecated === "boolean" ? (r.deprecated || rFlag) : Boolean(rFlag || mFlag || ctxDep);
      const splitGuard = isSplitRow ? { sps: r.sps ?? null, sec_per_step: r.sec_per_step ?? null, dur_min: r.dur_min ?? null, rework_count: r.rework_count ?? null, last_5h: r.last_5h ?? null, last_7d: r.last_7d ?? null, clean_5h_pct: r.clean_5h_pct ?? null, clean_7d_pct: r.clean_7d_pct ?? null } : null;
      const out = Object.assign({}, m, r, splitGuard, { baseKey: bk, deprecated: dep });
      if (dim === "subagents" && !out.role && bk) out.role = bk;
      if (dim === "subagents" && !out.target_model_label && !out.dominant_model_label && !out.model_label && out.active_peers) {
        const ap = String(out.active_peers).trim(), pm = /\s+\+(\d+)\s*$/.exec(ap), tail = pm ? Number(pm[1]) : 0;
        const parts = ap.replace(/\s+\+\d+\s*$/, "").split(",").map((s) => s.trim()).filter(Boolean), tot = Math.max(Array.isArray(out.peer_keys) ? out.peer_keys.length : 0, parts.length + tail);
        if (parts[0]) out.target_model_label = parts[0];
        if (tot > 1 && out.extra_model_count == null) out.extra_model_count = tot - 1;
        if (!out.recent_models && parts.length) out.recent_models = parts;
      }
      return out;
    });
  }

  function resolveRowColor(row, dim, idx, allRows, bundle, st) {
    if (row.isOther) return V9.cssVar ? V9.cssVar("--v9-role-other", "var(--text-muted)") : "var(--text-muted)";
    const bk = baseKeyOf(row.baseKey || row.key), mapped = st?.colorByKey?.[row.key] || st?.colorByKey?.[bk] || row.color;
    if (mapped) return mapped;
    if (dim === "models") {
      const mk = row.model_key || bk;
      if (row.deprecated) { const depIdx = st?.depCtx?.depIndexMap?.get(normKey(mk)) ?? idx; return V9.getDeprecatedModelColor ? V9.getDeprecatedModelColor(mk, depIdx) : "var(--v9-dep-0, var(--text-muted))"; }
      return V9.getModelColor ? V9.getModelColor(mk, row.pool, false) : (V9.getSeriesColor ? V9.getSeriesColor(idx) : "var(--accent-primary)");
    }
    if (dim === "subagents") return V9.getRolePoolColor ? V9.getRolePoolColor(row) : (V9.getSeriesColor ? V9.getSeriesColor(idx) : "var(--accent-primary)");
    if (dim === "projects") {
      if (V9.ProjectPalette?.resolveProjectColor) return V9.ProjectPalette.resolveProjectColor(bundle, bk, { row, extraRows: allRows });
      if (V9.UiShared?.resolveProjectColor) return V9.UiShared.resolveProjectColor(bundle, bk, row);
    }
    const slot = row.color_slot != null && Number.isFinite(Number(row.color_slot)) ? Math.trunc(Number(row.color_slot)) : idx;
    return V9.getSeriesColor ? V9.getSeriesColor(slot) : "var(--accent-primary)";
  }

  function getPeerText(row, dim) {
    if (dim === "models") return String(row.active_roles_summary || row.active_peers || (Array.isArray(row.active_roles) ? row.active_roles.join(", ") : "") || "").trim();
    if (dim === "projects" || dim === "sessions") return String(row.top_roles_summary || row.active_roles_summary || row.active_peers || (Array.isArray(row.top_roles) ? row.top_roles.join(", ") : "") || "").trim();
    return String(row.target_model_label || row.dominant_model_label || row.model_label || row.active_peers || "").trim();
  }

  function getSortCur(tableId) {
    if (!V9.TableSort) return localSortMap[tableId] || (localSortMap[tableId] = { key: "runs", dir: "desc" });
    const st = (V9.state = V9.state || {});
    if (!st.tableSort || typeof st.tableSort !== "object") st.tableSort = {};
    if (!st.tableSort[tableId]) st.tableSort[tableId] = { key: "runs", dir: "desc" };
    return V9.TableSort.getSort(tableId);
  }

  function sortRows(rows, tableId, dim) {
    const cur = getSortCur(tableId), asc = cur.dir === "asc";
    const extractors = {
      label: { type: "text", get: (r) => String(r.label || r.key || "") },
      runs: (r) => fin(r.runs) ?? 0,
      usual_steps: (r) => fin(Array.isArray(r.steps_q) ? r.steps_q[2] : null),
      avg_steps: (r) => fin(r.runs > 0 ? r.avg_steps : null),
      sps: (r) => fin(r.effortKey ? (r.median_sps ?? r.sps_q?.[2]) : (r.median_sps ?? r.sps_q?.[2] ?? r.sps ?? r.sec_per_step)),
      pace_spread: (r) => (Array.isArray(r.sps_q) && fin(r.sps_q[1]) != null && fin(r.sps_q[3]) != null ? Math.max(0, fin(r.sps_q[3]) - fin(r.sps_q[1])) : null),
      rework_runs: (r) => fin(r.retry_runs ?? r.rework_runs ?? r.rework_count),
      context: { type: "text", get: (r) => getPeerText(r, dim) },
      dur_min: (r) => fin(Array.isArray(r.dur_s_q) ? r.dur_s_q[2] : (fin(r.dur_min) != null ? fin(r.dur_min) * 60 : null)),
    };
    const sortSlice = (slice) => {
      if (V9.TableSort?.sortItems) return V9.TableSort.sortItems(slice, tableId, extractors);
      const spec = extractors[cur.key], factor = asc ? 1 : -1;
      if (!spec) return slice.slice();
      const isText = typeof spec === "object" && spec.type === "text", getVal = isText ? spec.get : spec;
      return slice.slice().sort((a, b) => {
        if (isText) return String(getVal(a)).localeCompare(String(getVal(b))) * factor;
        const na = fin(getVal(a)), nb = fin(getVal(b));
        return na == null && nb == null ? 0 : (na == null ? 1 : (nb == null ? -1 : (na - nb) * factor));
      });
    };
    return cur.key === "runs" ? sortSlice(rows.filter((r) => !r.deprecated)).concat(sortSlice(rows.filter((r) => r.deprecated))) : sortSlice(rows);
  }

  function aggregateOtherRows(otherRows) {
    const wAvg = (fn) => { let num = 0, den = 0; otherRows.forEach((r) => { const v = fin(fn(r)), w = fin(r.runs); if (v != null && w != null && w > 0) { num += v * w; den += w; } }); return den > 0 ? num / den : null; };
    const s25 = wAvg((r) => r.steps_q?.[1]), s50 = wAvg((r) => r.steps_q?.[2]), s75 = wAvg((r) => r.steps_q?.[3]);
    const p25 = wAvg((r) => r.sps_q?.[1]), p50 = wAvg((r) => r.sps_q?.[2]), p75 = wAvg((r) => r.sps_q?.[3]);
    const d50 = wAvg((r) => r.dur_s_q?.[2]), hasRw = otherRows.some((r) => (r.retry_runs ?? r.rework_runs) != null);
    const mdl = V9.SubagentShared?.summarizeOtherModels ? V9.SubagentShared.summarizeOtherModels(otherRows) : { label: "\u2014", extraCount: 0, tip: "\u2014" };
    return {
      isOther: true, runs: otherRows.reduce((s, r) => s + (Number(r.runs) || 0), 0), retry_runs: hasRw ? otherRows.reduce((s, r) => s + (Number(r.retry_runs ?? r.rework_runs) || 0), 0) : null,
      steps_q: s25 != null && s75 != null ? [s25, s25, s50 ?? s25, s75, s75] : null, avg_steps: wAvg((r) => r.avg_steps),
      median_sps: wAvg((r) => r.median_sps ?? r.sps_q?.[2] ?? r.sps), sps_q: p25 != null && p75 != null ? [p25, p25, p50 ?? p25, p75, p75] : null,
      dur_s_q: d50 != null ? [d50, d50, d50, d50, d50] : null, target_model_label: mdl.label, extra_model_count: mdl.extraCount, active_peers: mdl.tip,
    };
  }

  function buildThNode(tableId, colKey, label, colAttr, opts, cur) {
    if (V9.TableSort?.thHtml && typeof DOMParser === "function" && typeof V9.escHtml === "function") {
      const th = parseTableNode(V9.TableSort.thHtml(tableId, colKey, label, opts), "th");
      if (th) { th.setAttribute("data-col", colAttr); return th; }
    }
    const th = el("th", opts?.cls || ""), btn = el("button", "v9-th-sort");
    th.scope = "col"; th.setAttribute("data-col", colAttr); if (cur.key === colKey) th.setAttribute("aria-sort", cur.dir === "asc" ? "ascending" : "descending");
    btn.type = "button"; btn.setAttribute("data-sort-table", tableId); btn.setAttribute("data-sort-key", colKey); btn.setAttribute("data-default-dir", opts?.defaultDir || (opts?.type === "text" ? "asc" : "desc"));
    btn.appendChild(el("span", "v9-th-lbl", label));
    const svg = svgEl("svg", { class: "v9-sort-ind", width: "10", height: "10", viewBox: "0 0 12 12", fill: "none", "aria-hidden": "true" });
    svg.appendChild(svgEl("path", { class: "v9-sort-up", d: "M3 4.8L6 2L9 4.8", stroke: "currentColor", "stroke-width": "1.5", "stroke-linecap": "round", "stroke-linejoin": "round" }));
    svg.appendChild(svgEl("path", { class: "v9-sort-dn", d: "M3 7.2L6 10L9 7.2", stroke: "currentColor", "stroke-width": "1.5", "stroke-linecap": "round", "stroke-linejoin": "round" }));
    btn.appendChild(svg); th.appendChild(btn); return th;
  }

  function buildContextTd(row, dim) {
    const td = el("td", "v9-cell-nowrap v9-speed-context-cell v9-ts-col-sec"); td.setAttribute("data-col", "context");
    if (dim === "subagents" && V9.SubagentShared?.buildModelBadgeHtml) {
      const normMdl = V9.UiShared?.normalizeModelLabel ? (v, fb) => V9.UiShared.normalizeModelLabel(v) || fb : undefined;
      const badge = V9.SubagentShared.buildModelBadgeHtml(row, esc, normMdl);
      const tip = (!row.recent_models || (Array.isArray(row.recent_models) && !row.recent_models.some((x) => typeof x === "object"))) && row.active_peers ? row.active_peers : badge.tip;
      const wrap = el("span", "v9-ts-model-wrap"), pri = el("span", "v9-sub-primary v9-cell-nowrap", badge.text);
      Object.assign(wrap.style, { display: "inline-flex", alignItems: "center", gap: "0.25rem", maxWidth: "100%", minWidth: "0" });
      Object.assign(pri.style, { minWidth: "0", overflow: "hidden", textOverflow: "ellipsis" });
      td.title = tip; pri.title = tip; wrap.appendChild(pri);
      if (badge.extra > 0) { const more = el("span", "v9-sub-more", `+${badge.extra}`); more.style.flex = "0 0 auto"; more.title = tip; wrap.appendChild(more); }
      td.appendChild(wrap); return td;
    }
    const txt = getPeerText(row, dim); td.textContent = txt || "\u2014"; if (txt) td.title = txt; return td;
  }

  function appendMetricCells(tr, row, dim, fmt, SA) {
    const cell = (col, txt, extraCls, tip) => { const td = el("td", `num v9-mono-num v9-cell-nowrap${extraCls ? " " + extraCls : ""}`, txt); td.setAttribute("data-col", col); if (tip) td.title = tip; return td; };
    const rw = row.retry_runs ?? row.rework_runs ?? row.rework_count, avg = row.runs > 0 ? fin(row.avg_steps) : null;
    const spsTxt = fmt.fmtSps(row.effortKey ? (row.median_sps ?? row.sps_q?.[2]) : (row.median_sps ?? row.sps_q?.[2] ?? row.sps ?? row.sec_per_step)), spreadTxt = fmt.fmtPaceRange(row.sps_q);
    const durTxt = fmt.fmtTime(Array.isArray(row.dur_s_q) ? fin(row.dur_s_q[2]) : (fin(row.dur_min) != null ? fin(row.dur_min) * 60 : null));
    tr.appendChild(cell("runs", fmtInt(row.runs)));
    tr.appendChild(cell("usual_steps", fmt.fmtSteps(row.steps_q), "is-preset-col"));
    tr.appendChild(cell("avg_steps", avg != null ? avg.toFixed(1) : "\u2014", "v9-ts-col-sec"));
    tr.appendChild(cell("sps", spsTxt, "is-preset-col", spsTxt === "\u2014" ? NO_TS_TITLE : ""));
    tr.appendChild(cell("pace_spread", spreadTxt, "is-preset-col v9-ts-col-sec", spreadTxt === "\u2014" ? NO_TS_TITLE : ""));
    tr.appendChild(cell("rework_runs", rw == null ? "\u2014" : fmtInt(rw), "v9-ts-col-sec"));
    tr.appendChild(buildContextTd(row, dim));
    tr.appendChild(cell("dur_min", durTxt, "", durTxt === "\u2014" ? NO_TS_TITLE : ""));
    if (SA) tr.appendChild((!row.isOther && SA.cellHtml ? parseTableNode(SA.cellHtml(row, esc), "td") : null) || el("td", "v9-col-actions-sticky"));
  }

  function buildDataRow(row, dim, idx, allRows, bundle, focusedKey, fmt, SA, extraCls, st) {
    const col = safeCol(resolveRowColor(row, dim, idx, allRows, bundle, st)), fk = String(row.baseKey || row.key || ""), rk = String(row.key || "");
    const isSolo = Boolean(focusedKey && (focusedKey === rk || (!focusedKey.includes("::") && focusedKey === fk)));
    const tr = el("tr", ["v9-row-click", "va-row-compact", extraCls, isSolo ? "is-solo" : (focusedKey ? "is-dim" : ""), row.deprecated ? "is-deprecated" : ""].filter(Boolean).join(" "));
    tr.tabIndex = 0; tr.dataset.focusKey = fk; tr.dataset.rowKey = rk; tr.dataset.rowLabel = String(row.label || rk); tr.dataset.solo = isSolo ? "1" : "0";
    const tdEnt = el("td", "v9-cell-nowrap"), wrap = el("span", "v9-ts-entity-wrap"), sw = el("span", "v9-speed-swatch"), lbl = el("span", "v9-cell-main v9-speed-entity-lbl", row.label || "\u2014");
    tdEnt.setAttribute("data-col", "entity"); sw.style.background = col; sw.style.flex = "0 0 auto"; sw.setAttribute("aria-hidden", "true"); lbl.title = String(row.label || rk);
    Object.assign(wrap.style, { display: "inline-flex", alignItems: "center", maxWidth: "100%", minWidth: "0", verticalAlign: "middle" });
    Object.assign(lbl.style, { flex: "0 1 auto", minWidth: "0", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" });
    wrap.appendChild(sw); wrap.appendChild(lbl);
    if (row.deprecated) { const dep = el("span", "v9-speed-dep-badge", "dep"); dep.title = "Deprecated model"; dep.style.flex = "0 0 auto"; wrap.appendChild(dep); }
    if (row.effort) { const eff = el("span", "v9-speed-effort-badge", row.effort); eff.dataset.effort = row.effort; eff.title = `Effort tier: ${row.effort}`; Object.assign(eff.style, { flex: "0 0 auto", marginInlineStart: "0.28rem" }); wrap.appendChild(eff); }
    tdEnt.appendChild(wrap); tr.appendChild(tdEnt); appendMetricCells(tr, row, dim, fmt, SA); return tr;
  }

  function buildBaseRowMap(baseRows, fallbackRows) {
    const map = new Map();
    (Array.isArray(baseRows) ? baseRows : []).forEach((r) => { const bk = baseKeyOf(r?.baseKey || r?.key); if (bk && !map.has(bk)) map.set(bk, r); });
    if (map.size > 0) return map;
    (Array.isArray(fallbackRows) ? fallbackRows : []).forEach((r) => {
      const bk = baseKeyOf(r?.baseKey || r?.key);
      if (bk && !r?.effortKey && !String(r?.key || "").includes("::") && !map.has(bk)) map.set(bk, r);
    });
    return map;
  }

  function buildOtherRollupRow(dim, otherCount, expandedOther, agg, fmt, SA) {
    const isProj = dim === "projects";
    const rTr = el("tr", isProj ? "va-row-compact v9-expand-rollup-row v9-ts-proj-rollup-row" : "va-row-compact v9-expand-rollup-row v9-sub-rollup-row");
    const rTd = document.createElement("td"), btn = el("button", isProj ? "v9-ts-proj-other-btn" : "v9-sub-rollup-btn");
    rTr.setAttribute(isProj ? "data-proj-rollup" : "data-sub-rollup", "other");
    btn.type = "button"; btn.setAttribute(isProj ? "data-proj-other-toggle" : "data-sub-other-toggle", "1");
    btn.setAttribute("aria-expanded", expandedOther ? "true" : "false");
    btn.appendChild(document.createTextNode(expandedOther ? "\u25be" : "\u25b8"));
    btn.appendChild(el("span", "", isProj ? `Other Projects (${otherCount})` : `Other Roles (${otherCount})`));
    rTd.appendChild(btn); rTr.appendChild(rTd); appendMetricCells(rTr, agg, dim, fmt, SA);
    return rTr;
  }

  function renderBody(st) {
    const { tbody, rows, dim, effortMode, baseRowByKey, bundle, focusedKey, fmt, SA, tableId, expandedOther } = st;
    const cur = getSortCur(tableId), D = V9.TaskSizeData, frag = document.createDocumentFragment();
    const sorted = typeof D?.orderRowsForView === "function" ? D.orderRowsForView(rows, cur, effortMode, baseRowByKey) : sortRows(rows, tableId, dim);
    if (!sorted.length) { const tr = el("tr", "v9-empty-row"), td = el("td", "v9-cell-sub", "No runs in this window."); td.colSpan = SA ? 10 : 9; tr.appendChild(td); frag.appendChild(tr); setChild(tbody, frag); return; }
    const rawSplit = typeof D?.splitTailRows === "function"
      ? D.splitTailRows(sorted, dim, effortMode)
      : (dim === "subagents" && V9.SubagentShared?.splitOtherRoles ? V9.SubagentShared.splitOtherRoles(sorted) : null);
    const split = { primaryRows: Array.isArray(rawSplit?.primaryRows) ? rawSplit.primaryRows : sorted, otherRows: Array.isArray(rawSplit?.otherRows) ? rawSplit.otherRows : [] };
    split.primaryRows.forEach((r, i) => frag.appendChild(buildDataRow(r, dim, i, sorted, bundle, focusedKey, fmt, SA, "", st)));
    if (split.otherRows.length > 0) {
      const agg = aggregateOtherRows(split.otherRows);
      frag.appendChild(buildOtherRollupRow(dim, split.otherRows.length, expandedOther, agg, fmt, SA));
      const childCls = dim === "projects" ? "v9-expand-subrow v9-ts-proj-child" : "v9-expand-subrow v9-sub-unreg-child";
      if (expandedOther) split.otherRows.forEach((r, i) => frag.appendChild(buildDataRow(r, dim, i, sorted, bundle, focusedKey, fmt, SA, childCls, st)));
    }
    setChild(tbody, frag);
  }

  function updateFocus(container, focusedKey) {
    if (!container) return;
    const fk = focusedKey != null && focusedKey !== "" ? String(focusedKey) : "", st = TABLE_STATE.get(container);
    if (st) st.focusedKey = fk;
    container.querySelectorAll("tbody tr.v9-row-click").forEach((tr) => {
      if (!fk) { tr.classList.remove("is-solo", "is-dim"); tr.dataset.solo = "0"; return; }
      const match = tr.dataset.rowKey === fk || (!fk.includes("::") && tr.dataset.focusKey === fk);
      tr.classList.toggle("is-solo", match); tr.classList.toggle("is-dim", !match); tr.dataset.solo = match ? "1" : "0";
    });
  }

  function renderTable(container, rows, opts) {
    if (!container || typeof document === "undefined") return;
    const o = opts && typeof opts === "object" ? opts : {}, dim = o.dim || "subagents", effortMode = o.effortMode || "combined", tableId = `ts_${dim}`;
    const bundle = o.bundle || V9.state?.bundle || null, fmt = getFormatters(), prev = TABLE_STATE.get(container);
    const SA = dim === "projects" && V9.SpeedActions?.headerHtml && V9.SpeedActions?.cellHtml ? V9.SpeedActions : null;
    const cur = getSortCur(tableId), meta = DIM_META[dim] || DIM_META.subagents;
    const cols = [["label", meta[0], meta[1], { type: "text", defaultDir: "asc" }], ["runs", "Runs", "runs", { cls: "num", defaultDir: "desc" }], ["usual_steps", "Usual Steps", "usual_steps", { cls: "num is-preset-col", defaultDir: "asc" }], ["avg_steps", "Avg Steps", "avg_steps", { cls: "num v9-ts-col-sec", defaultDir: "asc" }], ["sps", "Base Pace", "sps", { cls: "num is-preset-col", defaultDir: "asc" }], ["pace_spread", "Pace Spread", "pace_spread", { cls: "num is-preset-col v9-ts-col-sec", defaultDir: "asc" }], ["rework_runs", "Rework", "rework_runs", { cls: "num v9-ts-col-sec", defaultDir: "desc" }], ["context", meta[2], "context", { type: "text", cls: "v9-ts-col-sec", defaultDir: "asc" }], ["dur_min", "Median Run", "dur_min", { cls: "num", defaultDir: "asc" }]];
    const wrap = el("div", "va-table-wrap v9-table-scroll v9-speed-table-wrap"), table = el("table", "v9-table booktabs v9-speed-table");
    wrap.tabIndex = 0; wrap.setAttribute("role", "region"); wrap.setAttribute("aria-label", "Step scale and pace breakdown"); table.setAttribute("data-v9-table", tableId);
    const thead = document.createElement("thead"), headTr = document.createElement("tr"), tbody = document.createElement("tbody");
    cols.forEach(([k, l, a, co]) => headTr.appendChild(buildThNode(tableId, k, l, a, co, cur)));
    if (SA) headTr.appendChild(parseTableNode(SA.headerHtml(), "th") || Object.assign(el("th", "v9-col-actions-sticky", "Actions"), { scope: "col" }));
    thead.appendChild(headTr); table.appendChild(thead); table.appendChild(tbody); wrap.appendChild(table);
    const enriched = enrichRows(rows, dim, bundle, o.depCtx);
    const st = {
      dim, effortMode, tableId, tbody, thead, bundle, fmt, SA, rows: enriched,
      baseRowByKey: o.baseRowByKey || buildBaseRowMap(o.baseRows, enriched),
      colorByKey: o.colorByKey || null, depCtx: o.depCtx || null, focusedKey: o.focusedKey != null ? String(o.focusedKey) : "",
      expandedOther: typeof o.expandedOther === "boolean" ? o.expandedOther : Boolean(prev && prev.dim === dim && prev.expandedOther),
      onFocus: typeof o.onFocus === "function" ? o.onFocus : null, onToggleOther: typeof o.onToggleOther === "function" ? o.onToggleOther : null,
      onSortChange: typeof o.onSortChange === "function" ? o.onSortChange : null,
    };
    renderBody(st);
    const evTgt = (ev) => (ev.target && ev.target.nodeType === 3 ? ev.target.parentElement : ev.target);
    const ignoreEv = (ev) => { const tgt = evTgt(ev); return Boolean(tgt?.closest?.("button, a, .v9-proj-act-btn, .v9-col-actions-sticky, [data-sub-other-toggle], [data-proj-other-toggle]")); };
    tbody.addEventListener("click", (ev) => {
      const tgt = evTgt(ev);
      const tSel = tgt?.closest?.("[data-sub-other-toggle]") ? "[data-sub-other-toggle]" : (tgt?.closest?.("[data-proj-other-toggle]") ? "[data-proj-other-toggle]" : "");
      if (tSel) { ev.stopPropagation(); st.expandedOther = !st.expandedOther; st.onToggleOther?.(st.expandedOther); renderBody(st); tbody.querySelector(tSel)?.focus?.({ preventScroll: true }); return; }
      if (ignoreEv(ev)) return;
      const tr = tgt?.closest?.("tr.v9-row-click"); if (tr && st.onFocus) st.onFocus(tr.dataset.rowKey || tr.dataset.focusKey || "", tr.dataset.rowLabel || "");
    });
    tbody.addEventListener("keydown", (ev) => {
      if ((ev.key !== "Enter" && ev.key !== " ") || ignoreEv(ev)) return;
      const tr = evTgt(ev)?.closest?.("tr.v9-row-click"); if (tr && st.onFocus) { ev.preventDefault(); st.onFocus(tr.dataset.rowKey || tr.dataset.focusKey || "", tr.dataset.rowLabel || ""); }
    });
    if (SA?.bind) SA.bind(table, o.actions);
    if (V9.TableSort?.bindSortHeaders) V9.TableSort.bindSortHeaders(table, tableId, (nextCur, colKey) => { renderBody(st); V9.TableSort.syncTheadSort(thead, tableId); st.onSortChange?.(nextCur, colKey); }, () => st.rows.length);
    setChild(container, wrap); TABLE_STATE.set(container, st);
  }

  const api = { renderTable, updateFocus };
  V9.TaskSizeTable = api; root.AgyV9.TaskSizeTable = api;
})(typeof window !== "undefined" ? window : globalThis);
