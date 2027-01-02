/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 -- Inline Top Projects Table & Dedicated Project Analytics */
(function () {
  const V9 = (window.AgyV9 = window.AgyV9 || {});
  const ESC_MAP = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" };
  const esc = (s) => (V9.escHtml ? V9.escHtml(s) : String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ESC_MAP[c]));
  const safeCol = (c) => (typeof c === "string" && /^(#[0-9a-fA-F]{3,8}|var\(--[a-zA-Z0-9_-]+\)|rgba?\([0-9.,\s%]+\))$/.test(c.trim()) ? c.trim() : "var(--accent)");
  const projActionMap = new WeakMap(), projBoundWraps = new WeakSet(), boundCtrlEls = typeof WeakSet !== "undefined" ? new WeakSet() : null;
  let lastChartSeriesName = "", lastActions = null, inspGlobalBound = false;
  const SORT_IND_SVG = '<svg class="v9-sort-ind" width="10" height="10" viewBox="0 0 12 12" fill="none" aria-hidden="true"><path class="v9-sort-up" d="M3 4.8L6 2L9 4.8" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/><path class="v9-sort-dn" d="M3 7.2L6 10L9 7.2" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/></svg>';
  const clearNode = (n) => { if (n) { if (n.replaceChildren) n.replaceChildren(); else if (n.removeChild) while (n.firstChild) n.removeChild(n.firstChild); else n.innerHTML = ""; } };
  const el = (tag, attr, text, kids) => {
    const n = document.createElement(tag);
    if (typeof attr === "string") { if (attr) n.className = attr; } else if (attr) Object.entries(attr).forEach(([k, v]) => { if (v != null && v !== false) { if (k === "class") n.className = String(v); else n.setAttribute?.(k, v === true ? "" : String(v)); } });
    if (text != null) n.textContent = String(text); if (Array.isArray(kids)) kids.forEach((k) => { if (k) n.appendChild?.(k); }); return n;
  };
  const mkCloseSvg = () => { const ns = "http://www.w3.org/2000/svg", mk = (t, a) => { const n = document.createElementNS ? document.createElementNS(ns, t) : document.createElement(t); Object.entries(a).forEach(([k, v]) => n.setAttribute?.(k, String(v))); return n; }, svg = mk("svg", { width: 12, height: 12, viewBox: "0 0 16 16", fill: "none", "aria-hidden": "true" }); svg.appendChild?.(mk("path", { d: "M4 4L12 12M12 4L4 12", stroke: "currentColor", "stroke-width": "1.7", "stroke-linecap": "round" })); return svg; };
  function resolveSessionStatus(s) {
    const raw = String(s?.status || "").trim().toUpperCase(), isRet = Boolean(s?.is_retired || raw === "RET" || raw === "RETIRED");
    const rawTs = Number(s?.last_updated_ts || 0) || (s?.last_updated ? Date.parse(s.last_updated) / 1000 : 0) || 0, epoch = rawTs > 1e11 ? rawTs / 1000 : rawTs;
    const isStale = Boolean(!s?.has_active_job && epoch > 0 && (Date.now() / 1000 - epoch) > 1800), stuckRun = Boolean(s?.is_running || raw === "RUNNING" || raw === "STALLED_WAITING_APPROVAL");
    if (isRet) return { text: (stuckRun || raw === "RET" || raw === "RETIRED" || !raw) ? "COMPLETED" : raw, tone: "idle", isRunning: false };
    if (stuckRun && (isStale || raw === "COMPLETED" || raw === "KILLED" || raw === "IDLE")) return { text: (raw === "COMPLETED" || raw === "KILLED") ? raw : "IDLE", tone: "idle", isRunning: false };
    const isRun = Boolean(stuckRun && !isStale); return { text: raw || (isRun ? "RUNNING" : "IDLE"), tone: isRun ? "run" : "idle", isRunning: isRun };
  }
  function fmtTok(val) {
    if (typeof V9.fmtTok === "function") return V9.fmtTok(val);
    const n = Number(val || 0);
    if (!Number.isFinite(n) || n === 0) return "0";
    if (Math.abs(n) >= 1e9) return `${(n / 1e9).toFixed(2).replace(/\.00$/, "")}B`;
    return Math.abs(n) >= 1e6 ? `${(n / 1e6).toFixed(1).replace(/\.0$/, "")}M` : (Math.abs(n) >= 1e3 ? `${(n / 1e3).toFixed(1).replace(/\.0$/, "")}K` : String(Math.round(n)));
  }
  const computeScaleMax = (items) => V9.computeTableScaleMax?.(items) ?? V9.CaliperBars?.computeTableScaleMax?.(items) ?? 100;
  function shareBtnInnerHtml(baseLabel, scaleMax) {
    const s = Number(scaleMax), z = Number.isFinite(s) && s > 0 && s < 100, strip = (l) => String(l || "").replace(/\s*(?:\u00b7|\u2022|\|)?\s*5h\s*\/\s*7d\s*$/i, "").trim() || String(l || "");
    const raw = String((V9.formatShareHeaderHtml || ((lbl) => `<span class="v9-th-lbl">${esc(z ? strip(lbl) : lbl)}</span>${z ? ` <span class="v9-th-scale">\u00b7 0\u2013${Math.round(s)}%</span>` : ""}`))(baseLabel, scaleMax) || "");
    return raw.includes("v9-th-lbl") ? raw : `<span class="v9-th-lbl">${esc(raw && !raw.includes("<") ? raw : baseLabel)}</span>`;
  }
  const shareThHtml = (TS, tid, lbl, mx, inner = shareBtnInnerHtml(lbl, mx)) => (TS ? TS.thHtml(tid, "share", lbl, { cls: "v9-col-share-caliper" }).replace(/<span class="v9-th-lbl">[\s\S]*?<\/span>/, () => inner) : `<th class="v9-col-share-caliper">${inner}</th>`);
  function resolveRowShares(row, metric, isLive, SB) {
    const pk = metric === "cost" ? "cost_pct" : (metric === "tokens" ? "tokens_pct" : "steps_pct"), base = SB?.resolveCaliperShares ? SB.resolveCaliperShares(row, metric, isLive) : null, r = (row && row.recent) || row || {};
    const pick = (o, ok) => (!o || ok === false) ? 0 : (Number.isFinite(Number(o[pk] ?? o.share_pct ?? o.pct)) ? Number(o[pk] ?? o.share_pct ?? o.pct) : 0);
    const live5 = base ? base.live5 : (isLive !== false && (!r.last_5h || r.last_5h.live !== false)), live7 = base ? base.live7 : (isLive !== false && (!r.last_7d || r.last_7d.live !== false));
    return { live5, live7, pct5: base?.pct5 || pick(r.last_5h, live5), pct7: base?.pct7 || pick(r.last_7d, live7), prev5: base?.prev5 || pick(r.prev_5h, live5), prev7: base?.prev7 || pick(r.prev_7d, live7) };
  }
  function latestProjectSessionId(proj) {
    let bestId = (proj && proj.latest_session_id) || "", bestTs = -1;
    for (const s of ((proj && proj.sessions) || [])) {
      if (!s || !s.conversation_id) continue;
      const ts = Number(s.last_updated_ts || 0) || (s.last_updated ? Date.parse(s.last_updated) / 1000 : 0) || 0;
      if (!bestId || ts >= bestTs) { bestTs = ts; bestId = s.conversation_id; }
    }
    return bestId;
  }
  function findProjectInBundle(b, projectId) {
    if (!b || !projectId) return null;
    const h = b.project_hierarchy || {}, otherArr = Array.isArray(h.other_projects) ? h.other_projects : (h.other_projects && typeof h.other_projects === "object" ? [h.other_projects] : []);
    for (const grp of [h.top_projects || [], otherArr, h.idle_projects || []]) { const hit = grp.find((p) => p && p.project_id === projectId); if (hit) return hit; }
    return null;
  }
  function summarizeProjectMcps(b, ps) {
    const wire = (b && b.wire_telemetry) || {}, hs = wire.protocol_handshakes || {}, raw = Array.isArray(hs.mcp_servers) ? hs.mcp_servers : (Array.isArray(wire.mcp_servers) ? wire.mcp_servers : []);
    const wsPath = String(ps.workspace_path || ps.code_health?.workspace_path || "").trim().replace(/\/+$/, ""), wsBase = wsPath ? wsPath.split("/").pop() : "";
    const tokens = new Set([ps.project_id, ps.project_name || ps.name, wsPath, wsBase].filter(Boolean).map((x) => String(x).trim().toLowerCase()));
    const isWs = (s) => Boolean(s && String(s.scope || "").toLowerCase() === "workspace");
    const matchWs = (s) => {
      if (!tokens.size) return false;
      const ids = [...(Array.isArray(s.project_ids) ? s.project_ids : []), s.project_id], names = Array.isArray(s.workspace_names) ? s.workspace_names : [], paths = Array.isArray(s.workspaces) ? s.workspaces : [];
      return ids.some((v) => tokens.has(String(v || "").trim().toLowerCase())) || names.some((v) => tokens.has(String(v || "").trim().toLowerCase())) || paths.some((p) => { const norm = String(p || "").trim().replace(/\/+$/, "").toLowerCase(), base = norm ? norm.split("/").pop() : ""; return (norm && tokens.has(norm)) || (base && tokens.has(base)); });
    };
    const wsRows = raw.filter((s) => isWs(s) && matchWs(s)), glRows = raw.filter((s) => !isWs(s));
    const sum = (rows) => rows.reduce((acc, r) => ({ t: acc.t + Number(r?.tool_count || 0), kb: acc.kb + (r?.schema_kb != null ? Number(r.schema_kb) : Number(r?.schema_bytes || 0) / 1024) }), { t: 0, kb: 0 });
    const wsSum = sum(wsRows), glSum = raw.length ? sum(glRows) : { t: Number(hs.global_mcp_summary?.tool_count || 0), kb: Number(hs.global_mcp_summary?.schema_kb || 0) };
    return { wsCount: wsRows.length, glCount: raw.length ? glRows.length : Number(hs.global_mcp_summary?.server_count || 0), wsTools: wsSum.t, glTools: glSum.t, wsKb: wsSum.kb, glKb: glSum.kb, tools: wsSum.t + glSum.t, kb: wsSum.kb + glSum.kb };
  }
  function kpiCardMarkup(opts) {
    const state = opts.state || "nominal", metaTxt = (opts.meta || []).filter(Boolean).join(" \u00b7 ");
    const headRight = opts.pill ? `<span class="va-meta-inline v9-mono-num v9-kpi-head-pill${state === "nominal" ? " is-ok" : ""}" data-state="${esc(state)}" data-mult-ok="${state === "nominal" ? "true" : "false"}" title="${esc(opts.pill)}">${esc(opts.pill)}</span>` : (opts.badge ? `<span class="va-meta-inline v9-mono-num v9-kpi-head-pill" title="${esc(opts.badge)}">${esc(opts.badge)}</span>` : "");
    const activeAttr = opts.tile ? ` data-tile="${esc(opts.tile)}" data-active-metric="${opts.activeMetric ? "true" : "false"}"` : "";
    return `<div class="va-kpi-gauge-card v9-kpi-card is-calm-border"${activeAttr} data-state="nominal" data-kpi-state="${esc(state === "fault" ? "warn" : state)}"><div class="va-kpi-gauge-head"><span class="va-kpi-gauge-label">${opts.labelHtml || esc(opts.label)}</span>${headRight}</div><div class="va-kpi-gauge-val">${opts.valueHtml || esc(opts.value)}</div><div class="va-kpi-gauge-stats v9-kpi-foot" title="${esc(metaTxt)}"><span>${esc(metaTxt)}</span></div></div>`;
  }
  function bindProjectKpiClicks(grid) {
    if (!grid || !grid.addEventListener || boundCtrlEls?.has(grid) || grid.dataset?.projKpiBound === "1") return;
    boundCtrlEls?.add(grid); if (grid.dataset) grid.dataset.projKpiBound = "1";
    grid.addEventListener("click", (ev) => {
      if (!grid.querySelector?.('[data-tile="session_health"]')) return;
      const card = ev?.target?.closest?.('[data-tile="steps"], [data-tile="tokens"]'), tile = card && grid.contains(card) ? (card.getAttribute("data-tile") || "") : "";
      if (!tile) return;
      const next = (V9.state && V9.state.projectKpiTile === tile) ? "" : tile;
      if (V9.state) V9.state.projectKpiTile = next;
      grid.querySelectorAll?.("[data-tile]")?.forEach((c) => c.setAttribute?.("data-active-metric", String(c.getAttribute("data-tile") === next)));
      if (next && V9.TableSort?.setSort && V9.state?.bundle?.project_scope) { V9.TableSort.setSort("sessions", next, "desc"); resortProjTable(V9.state.bundle, renderProjectSessionsCard, lastActions || {}); }
    });
  }
  const SHORT_MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  function fmtPeakDate(raw) {
    const s = String(raw || "").trim();
    if (!s) return "\u2014";
    const m = /^(\d{4})-(\d{2})-(\d{2})(?:$|T)/.exec(s);
    if (m) {
      const mo = Number(m[2]), day = Number(m[3]);
      if (mo >= 1 && mo <= 12 && day >= 1 && day <= 31) return `${SHORT_MONTHS[mo - 1]} ${day}`;
    }
    return V9.Charts?.formatShortDateLabel ? (V9.Charts.formatShortDateLabel(s) || s) : s;
  }
  function renderProjectKpis(b) {
    const grid = document.getElementById("v9KpiGrid");
    if (!grid || !b || !b.project_scope) return false;
    if (grid.classList) { grid.classList.remove("is-two-up"); grid.classList.add("v9-kpi-four-up"); }
    const ps = b.project_scope, k = b.kpis || {}, p = b.period || {}, cb = ps.context_budget || {}, activeTile = (V9.state && V9.state.projectKpiTile) || "";
    const seam = Math.max(1, Number(cb.rollover_seam_steps || cb.seam_steps || 700)), maxSteps = Math.max(0, Number(cb.max_session_steps ?? cb.max_steps ?? 0));
    const headroomPct = Math.max(0, 100 - Math.min(100, Math.max(0, Math.round((maxSteps / seam) * 100))));
    const healthState = (maxSteps >= seam || headroomPct <= 5) ? "fault" : (headroomPct < 20 ? "warn" : "nominal"), healthPill = maxSteps >= seam ? `${V9.fmtNum(seam)}+ Steps` : (headroomPct < 20 ? "Seam Watch" : `Context ${headroomPct}% left`);
    const totalSess = Number(ps.total_sessions || 0), activeSess = Number(ps.active_sessions_count || 0), actDays = Number(ps.active_days || k.active_days || 0);
    const runningCount = Number(ps.running_count ?? cb.running_count ?? 0), idleCount = Number(ps.idle_count ?? cb.idle_count ?? Math.max(0, totalSess - runningCount));
    const seamCue = maxSteps >= seam ? "New chat suggested" : (headroomPct < 20 ? "Near limit" : "Healthy"), sharePct = Number(ps.share_of_workstation_pct ?? ps.share_of_fleet_pct ?? 0).toFixed(1), peak = k.peak_day || {};
    const tools = Number(k.window_tool_calls ?? k.period_tool_calls ?? ps.window_tool_calls ?? 0), cachedRaw = k.cached_pct ?? k.cache_hit_pct;
    const tokMeta = [cachedRaw != null && Number.isFinite(Number(cachedRaw)) ? `${Math.round(Number(cachedRaw))}% cached` : null, `${fmtTok(ps.avg_tokens_per_session || 0)}/sess`, `${V9.fmtNum(tools)} tools`].filter(Boolean).slice(0, 2);
    const mcp = summarizeProjectMcps(b, ps), mcpMeta = mcp.wsCount > 0 ? [`${V9.fmtNum(mcp.wsTools)} project`, `${V9.fmtNum(mcp.glTools)} global tools`] : (mcp.glCount > 0 ? [`${V9.fmtNum(mcp.glTools)} global tools`] : ["No active servers"]);
    const mcpText = (mcp.wsCount > 0 || mcp.glCount > 0) ? (mcp.glCount > 0 ? `${mcp.wsCount} Project \u00b7 ${mcp.glCount} Global` : `${mcp.wsCount} Project`) : "0 Project";
    grid.innerHTML = [
      kpiCardMarkup({ tile: "steps", activeMetric: activeTile === "steps", label: "Project Throughput", value: `${V9.fmtNum(k.window_steps || 0)} steps`, badge: `${actDays}/${Number(p.total_days || 0)}d`, meta: [`${sharePct}%`, `${V9.fmtNum(k.avg_daily_steps || 0)}/d`, `Peak ${fmtPeakDate(peak.date)}`] }),
      kpiCardMarkup({ tile: "tokens", activeMetric: activeTile === "tokens", label: "Tokens and Cache", value: fmtTok(k.window_tokens || 0), badge: `${activeSess}/${totalSess} sess`, meta: tokMeta }),
      kpiCardMarkup({ tile: "session_health", activeMetric: false, label: "Session & Context Health", labelHtml: '<span class="v9-kpi-lbl-full">Session &amp; Context Health</span><span class="v9-kpi-lbl-short" aria-hidden="true">Sessions</span>', value: `${runningCount} running \u00b7 ${idleCount} idle`, valueHtml: `<span class="v9-kpi-val-full">${runningCount} running \u00b7 ${idleCount} idle</span><span class="v9-kpi-val-short" aria-hidden="true">${runningCount} run \u00b7 ${idleCount} idle</span>`, state: healthState, pill: healthPill, meta: [`Max ${V9.fmtNum(maxSteps)}/${V9.fmtNum(seam)}`, seamCue] }),
      kpiCardMarkup({ tile: "workspace_mcps", activeMetric: false, label: "Workspace MCPs", value: mcpText, valueHtml: `<span class="v9-kpi-val-full">${esc(mcpText)}</span><span class="v9-kpi-val-short" aria-hidden="true">${esc(mcpText)}</span>`, badge: mcp.kb > 0 ? `${mcp.kb.toFixed(1)} KB` : "0.0 KB", meta: mcpMeta }),
    ].join("");
    bindProjectKpiClicks(grid);
    return true;
  }
  function buildProjectSessionsChartOption(b, metric, t, fullW, helpers) {
    const pss = b && b.project_sessions_series;
    if (!pss || !(pss.keys || []).length) return { backgroundColor: "transparent", graphic: { type: "text", left: "center", top: "middle", style: { text: "No session activity in this period", fill: t.muted, font: "12px sans-serif" } } };
    const keys = pss.keys || [], labels = pss.labels || {}, colorMap = pss.colors || {}, sessPools = pss.session_pools || {};
    const displayLabels = {}, colorsObj = {}, sessMap = new Map();
    (pss.sessions || []).forEach((s) => { if (s) { if (s.conversation_id) sessMap.set(s.conversation_id, s); if (s.session_id) sessMap.set(s.session_id, s); } });
    keys.forEach((k, idx) => { const full = String(labels[k] || k); displayLabels[k] = full.length > 26 ? `${full.slice(0, 24)}..` : full; colorsObj[k] = k === "__other_sessions__" ? "#94A3B8" : (typeof V9.getSessionPoolColor === "function" ? V9.getSessionPoolColor(sessPools[k] ? { dominant_pool: sessPools[k] } : (sessMap.get(k) || { dominant_pool: "google" }), idx) : V9.getSeriesColor(colorMap[k] !== undefined ? colorMap[k] : idx)); });
    const BP = V9.BidirectionalPlot;
    if (BP && typeof BP.buildOption === "function" && metric !== "cost") {
      const bStp = helpers.binSeriesForDisplay(pss.dates || [], pss.layers || {}, keys);
      const bTok = helpers.binSeriesForDisplay(pss.dates || [], pss.token_layers || {}, keys);
      const len = (bStp.dates || bTok.dates || []).length;
      const sumAvg = (layers) => {
        const totals = Array.from({ length: len }, (_, i) => keys.reduce((s, k) => s + Number(layers[k]?.[i] || 0), 0)).filter((v) => v > 0);
        return totals.length ? totals.reduce((a, c) => a + c, 0) / totals.length : 0;
      };
      const bp = V9.WorkloadUnified?.getBidirPrefs?.();
      return BP.buildOption({
        labels: bStp.dates || bTok.dates || [],
        tokensSeries: keys.map((k) => ({ key: k, name: displayLabels[k], color: colorsObj[k], data: bTok.layers[k] || [] })),
        stepsSeries: keys.map((k) => ({ key: k, name: displayLabels[k], color: colorsObj[k], data: bStp.layers[k] || [] })),
        mode: bp?.mode || V9.state?.bidirMode || "by_model",
        showAvg: Boolean(bp?.showAvg ?? V9.state?.bidirShowAvg),
        activeAvgTokens: sumAvg(bTok.layers || {}),
        activeAvgSteps: sumAvg(bStp.layers || {}),
        soloKey: V9.state?.selectedSession || "",
        chartWidthPx: fullW,
      });
    }
    const effMetric = typeof metric === "string" && metric ? metric : "steps";
    const useCost = effMetric === "cost", useTok = effMetric === "tokens", unit = useCost ? "USD" : (useTok ? "tokens" : "steps");
    const rawLayers = useCost ? (pss.cost_layers || pss.token_layers || {}) : (useTok ? (pss.token_layers || {}) : (pss.layers || {}));
    const binned = helpers.binSeriesForDisplay(pss.dates || [], rawLayers, keys), series = helpers.buildStackedSeriesList(keys, binned.layers, displayLabels, colorsObj, "");
    const opt = helpers.makeStackedBarOption(binned.dates, series, unit, t, fullW);
    opt.yUnit = `session_${unit}`; return opt;
  }
  function buildCaliperBar(row, sharePct, targetPct, metric, isLive, color, extraTip, scaleMax, SB) {
    if (SB?.renderCaliperShareBar && (SB.resolveCaliperShares || row)) { const c = resolveRowShares(row, metric, isLive, SB); return SB.renderCaliperShareBar({ sharePct, targetPct, last5hPct: c.pct5, last7dPct: c.pct7, prev5hPct: c.prev5, prev7dPct: c.prev7, live5h: c.live5, live7d: c.live7, color, extraTip, scaleMax }); }
    const fillP = Math.min(100, Math.max(0, (Number(sharePct || 0) / (scaleMax > 0 ? scaleMax : 100)) * 100));
    return `<div class="v9-inline-share"><span class="va-inline-bar"><span class="va-inline-bar-fill" style="inline-size:${fillP.toFixed(1)}%;background:${esc(safeCol(color))}"></span></span><span class="v9-inline-pct">${Number(sharePct || 0).toFixed(1)}%</span></div>`;
  }
  function mountSortableTable(wrap, tableId, tbodyId, headHtml, rowsHtml, legendHtml = "", shareHdrHtml = "", activeMetric = "steps") {
    const TS = V9.TableSort, exTbl = wrap.querySelector?.(`table[data-v9-table="${tableId}"]`), exBody = exTbl && document.getElementById(tbodyId);
    const stale = exTbl && (exTbl.tHead?.querySelector?.('[data-col="cost"], [data-sort-key="cost"]') || (tableId === "projects" && (!exTbl.tHead?.querySelector || exTbl.tHead.querySelector('[data-sort-table="projects"][data-sort-key="edits_file"], [data-sort-table="projects"][data-sort-key="clean"]') || !exTbl.tHead.querySelector(`[data-sort-table="projects"][data-sort-key="${activeMetric}"]`) || !exTbl.tHead.querySelector('[data-sort-table="projects"][data-sort-key="errors"]'))) || (tableId === "sessions" && !exTbl.tHead?.querySelector?.('[data-sort-table="sessions"][data-sort-key="errors"]')));
    if (exTbl && exBody && !stale) {
      if (TS) TS.syncTheadSort(exTbl.tHead, tableId);
      const btn = shareHdrHtml ? exTbl.tHead?.querySelector?.(`[data-sort-table="${tableId}"][data-sort-key="share"]`) : null;
      if (btn) btn.innerHTML = `${shareHdrHtml}${(btn.querySelector?.(".v9-sort-ind")?.outerHTML) || SORT_IND_SVG}`;
      else if (shareHdrHtml) { const sh = exTbl.tHead?.querySelector?.('[data-col="share"], .v9-col-share-caliper'); if (sh) sh.innerHTML = shareHdrHtml; }
      const lg = wrap.querySelector?.(".v9-table-legend-host"); if (lg) lg.innerHTML = legendHtml || ""; exBody.innerHTML = rowsHtml; return exTbl;
    }
    wrap.innerHTML = `<div class="v9-table-scroll" tabindex="0" role="region" aria-label="Sortable table"><table class="v9-table booktabs" data-v9-table="${tableId}"><thead><tr>${headHtml}</tr></thead><tbody id="${tbodyId}">${rowsHtml}</tbody></table></div><div class="v9-table-legend-host">${legendHtml || ""}</div>`;
    return wrap.querySelector?.(`table[data-v9-table="${tableId}"]`);
  }
  const getErrCnt = (r) => { const n = Number(r?.error_count ?? r?.errors ?? r?.failed_tool_steps ?? 0); return Number.isFinite(n) && n > 0 ? n : 0; };
  const fmtErrCell = (cnt, lbl) => (cnt > 0 ? `<span class="v9-inline-err-pill" title="${esc(`${V9.fmtNum(cnt)} errors${lbl ? ` in ${lbl}` : ""}`)}">${V9.fmtNum(cnt)}</span>` : `<span class="v9-muted-zero">\u2014</span>`);
  const hasOppWin = (w) => Boolean(w && typeof w === "object" && w.live !== false && Number.isFinite(Number(w.tokens)) && Number(w.tokens) > 0 && Number.isFinite(Number(w.steps)) && Number(w.steps) > 0);
  const buildAgeMeta = (item, nowRef, TS) => {
    const ageTs = TS ? TS.recencyEpoch(item, nowRef) : Number(item?.last_updated_ts || 0), ageLabel = TS ? TS.getAgeLabel(item) : (item?.relative_age || "recent");
    const epoch = ageTs > 1e11 ? ageTs / 1000 : ageTs, ageSecs = epoch > 0 ? Math.max(0, Math.round(nowRef - epoch)) : (TS?.parseRelativeAgeSeconds ? TS.parseRelativeAgeSeconds(ageLabel) : null);
    return { ageTs, ageLabel, age: ageLabel, relative_age: item?.relative_age || ageLabel, last_updated_ts: ageTs > 0 ? ageTs : null, updated_at: ageTs > 0 ? ageTs : null, age_seconds: ageSecs != null && Number.isFinite(ageSecs) ? ageSecs : null };
  };
  function enrichProjectEntry(p, origIdx, metric, fleetDenom, TS, SB, nowRef, dates, stepH) {
    const pid = p.project_id || "", metricVal = Number((metric === "tokens" ? p.window_tokens : p.window_steps) || 0), pct = (metric === "steps" && p.share_pct != null) ? Number(p.share_pct) : Number(((metricVal / fleetDenom) * 100).toFixed(1));
    const pm = SB ? SB.computeProjectMetrics(p, "steps", dates, stepH) : null, avgD = p.avg_daily_steps != null ? Number(p.avg_daily_steps) : (pm ? pm.avg : Number(p.window_steps || 0) / Math.max(1, Number(p.active_days || 1)));
    const avgStepsTxt = avgD > 0 && avgD < 10 ? avgD.toFixed(1) : V9.fmtNum(avgD), actSess = Number(p.active_sessions_count != null ? p.active_sessions_count : (p.sessions || []).length), totSess = Number(p.total_sessions || (p.sessions || []).length || actSess);
    return Object.assign({ p, origIdx, pid, pct, metricVal, avgStepsTxt, actSess, totSess, errCnt: getErrCnt(p) }, buildAgeMeta(p, nowRef, TS));
  }
  function resolveProjGray() {
    if (typeof V9.ProjectPalette?.grayscaleColor === "function") return V9.ProjectPalette.grayscaleColor();
    const ta = typeof document !== "undefined" ? String(document.documentElement?.getAttribute?.("data-theme") || document.body?.getAttribute?.("data-theme") || "") : "";
    return (ta === "dark" || ta === "dark-paper" || V9.state?.theme === "dark" || V9.state?.theme === "dark-paper") ? "#94a3b8" : "#64748b";
  }
  function renderTopProjectRow(entry, b, metric, isLive, SB, scaleMax, extraCls, activeList) {
    const { p, origIdx, pid, pct, avgStepsTxt, actSess, totSess, ageLabel } = entry, isOther = typeof extraCls === "string" && extraCls.split(/\s+/).includes("v9-proj-other-child");
    const baseCol = V9.ProjectPalette?.resolveProjectColor ? V9.ProjectPalette.resolveProjectColor(b, pid, p, activeList) : (V9.UiShared?.resolveProjectColor ? V9.UiShared.resolveProjectColor(p, b) : (typeof V9.getSeriesColor === "function" ? V9.getSeriesColor(p.color_slot != null ? p.color_slot : origIdx) : "#2563EB"));
    const color = isOther ? resolveProjGray() : baseCol, latestSid = latestProjectSessionId(p), barHtml = buildCaliperBar(p, pct, p.target_pct, metric, isLive, color, `${avgStepsTxt}/d avg`, scaleMax, V9.CaliperBars || SB);
    const pname = p.project_name || pid, escPid = esc(pid), escName = esc(pname), canWs = Boolean(latestSid || actSess > 0 || totSess > 0);
    return `<tr class="v9-row-click v9-row-compact${extraCls ? ` ${extraCls}` : ""}" data-proj-row="1" data-proj-id="${escPid}" data-series-name="${escName}"><td><div class="v9-tbl-name-wrap"><span class="v9-swatch-dot" style="background:${esc(safeCol(color))}"></span><span class="v9-cell-main v9-tbl-name-txt" title="${esc(`${pname} \u00b7 ${actSess}/${totSess} sess \u00b7 ${avgStepsTxt}/d avg`)}">${escName}</span></div></td><td class="num v9-mono-num">${esc(ageLabel)}</td><td class="v9-col-secondary num">${actSess} / ${totSess}</td><td class="v9-bar-cell v9-col-share-caliper">${barHtml}</td><td data-col="errors" class="num v9-mono-num v9-col-errors">${fmtErrCell(entry.errCnt ?? getErrCnt(p), pname)}</td><td class="num v9-mono-num" title="${esc(`${avgStepsTxt}/d avg`)}">${V9.fmtNum(metric === "tokens" ? (p.window_tokens || 0) : (p.window_steps || 0))}</td><td class="v9-col-actions-sticky"><div class="v9-proj-act-grp"><button type="button" class="v9-proj-act-btn" data-proj-scope-id="${escPid}" aria-label="Scope Analytics to ${escName}" title="Filter Analytics to this project"><svg width="13" height="13" aria-hidden="true"><use href="#fa-chart-line"></use></svg></button><button type="button" class="v9-proj-act-btn" data-proj-ws-id="${escPid}" aria-label="Open ${escName} in Workspace" title="Open project in Workspace"${canWs ? "" : " disabled"}><svg width="13" height="13" aria-hidden="true"><use href="#fa-folder-open"></use></svg></button></div></td></tr>`;
  }
  function collectOtherProjectsData(b, topRows, tailRows, metric, fleetDenom, TS, SB, nowRef, dates, stepH) {
    const h = b.project_hierarchy || {}, seen = new Set(topRows.map((e) => e.pid).filter(Boolean)), subEntries = [...tailRows];
    tailRows.forEach((e) => { if (e.pid) seen.add(e.pid); });
    const rawOther = h.other_projects, otherObj = rawOther && !Array.isArray(rawOther) && typeof rawOther === "object" ? rawOther : null;
    const pushExtra = (list) => (list || []).reduce((added, p, idx) => {
      if (!p || p.is_rollup) return added;
      const pid = String(p.project_id || "").trim(); if (pid && seen.has(pid)) return added;
      if (pid) seen.add(pid); subEntries.push(enrichProjectEntry(p, 10 + subEntries.length + idx, metric, fleetDenom, TS, SB, nowRef, dates, stepH)); return added + 1;
    }, 0);
    const otherAdded = pushExtra(Array.isArray(rawOther) ? rawOther : otherObj?.projects), idleAdded = pushExtra(h.idle_projects);
    const count = tailRows.length + (otherObj ? Math.max(Number(otherObj.projects_count || 0), otherAdded) : otherAdded) + idleAdded;
    const agg = { steps: 0, tokens: 0, sharePct: 0, actSess: 0, totSess: 0, hasAct: false, errors: 0, p5: 0, p7: 0, t5: 0, s5: 0, l5: false, t7: 0, s7: 0, l7: false }, pk = metric === "tokens" ? "tokens_pct" : "steps_pct";
    const addWin = (sub, is7) => {
      if (!sub || typeof sub !== "object" || sub.live === false) return;
      const t = Number(sub.tokens), s = Number(sub.steps), pctV = Number(sub[pk] ?? sub.share_pct ?? 0);
      if (Number.isFinite(t) && t > 0 && Number.isFinite(s) && s > 0) { if (is7) { agg.t7 += t; agg.s7 += s; agg.l7 = true; } else { agg.t5 += t; agg.s5 += s; agg.l5 = true; } }
      if (Number.isFinite(pctV) && pctV > 0) { if (is7) agg.p7 += pctV; else agg.p5 += pctV; }
    };
    const addItem = (p, pct) => {
      agg.steps += Number(p.window_steps || 0); agg.tokens += Number(p.window_tokens || 0); agg.sharePct += Number(pct || 0);
      if (p.active_sessions_count != null) agg.hasAct = true;
      agg.actSess += Number(p.active_sessions_count != null ? p.active_sessions_count : (p.sessions || []).length);
      agg.totSess += Number(p.total_sessions || (p.sessions || []).length || p.active_sessions_count || 0); agg.errors += getErrCnt(p);
      addWin(p.last_5h, false); addWin(p.last_7d, true);
    };
    tailRows.forEach((e) => addItem(e.p, e.pct));
    if (otherObj) {
      const extra = subEntries.slice(tailRows.length), baseErr = agg.errors, baseAct = agg.actSess, baseTot = agg.totSess;
      const mVal = Number((metric === "tokens" ? otherObj.window_tokens : otherObj.window_steps) || 0);
      addItem(otherObj, (metric === "steps" && otherObj.share_pct != null) ? Number(otherObj.share_pct) : Number(((mVal / fleetDenom) * 100).toFixed(1)));
      agg.errors = baseErr + Math.max(getErrCnt(otherObj), extra.reduce((acc, e) => acc + getErrCnt(e.p), 0));
      agg.actSess = baseAct + Math.max(otherObj.active_sessions_count != null ? Number(otherObj.active_sessions_count) : 0, extra.reduce((acc, e) => acc + Number(e.actSess || 0), 0));
      agg.totSess = baseTot + Math.max(otherObj.total_sessions != null ? Number(otherObj.total_sessions) : (otherObj.sessions || []).length, extra.reduce((acc, e) => acc + Number(e.totSess || 0), 0));
      if (extra.some((e) => e.p?.active_sessions_count != null)) agg.hasAct = true;
      if (!otherObj.last_5h) extra.forEach((e) => addWin(e.p.last_5h, false));
      if (!otherObj.last_7d) extra.forEach((e) => addWin(e.p.last_7d, true));
    } else subEntries.slice(tailRows.length).forEach((e) => addItem(e.p, e.pct));
    return { count, subEntries, agg };
  }
  function renderOtherProjectsRow(otherData, metric, isLive, SB, scaleMax, isExp) {
    const slateCol = resolveProjGray(), agg = otherData.agg, barHtml = buildCaliperBar({ last_5h: { steps_pct: agg.p5, tokens_pct: agg.p5, live: isLive }, last_7d: { steps_pct: agg.p7, tokens_pct: agg.p7, live: isLive } }, agg.sharePct, null, metric, isLive, slateCol, "", scaleMax, V9.CaliperBars || SB);
    return `<tr class="va-row-compact v9-proj-rollup-row" data-proj-rollup="other"><td><div class="v9-tbl-name-wrap"><span class="v9-swatch-dot" style="background:${esc(safeCol(slateCol))}"></span><button type="button" class="v9-proj-rollup-btn v9-sub-rollup-btn" aria-expanded="${isExp ? "true" : "false"}">${isExp ? "\u25be" : "\u25b8"} Other Projects (${otherData.count})</button></div></td><td class="num v9-mono-num">\u2014</td><td class="v9-col-secondary num">${agg.totSess > 0 ? `${agg.actSess} / ${agg.totSess}` : "\u2014"}</td><td class="v9-bar-cell v9-col-share-caliper">${barHtml}</td><td data-col="errors" class="num v9-mono-num v9-col-errors">${fmtErrCell(Number(agg.errors || 0), "Other Projects")}</td><td class="num v9-mono-num">${V9.fmtNum(metric === "tokens" ? agg.tokens : agg.steps)}</td><td class="v9-col-actions-sticky"></td></tr>`;
  }
  function setProjHeading(titleEl, baseLabel, b) {
    if (!titleEl) return;
    const lblEl = document.getElementById("v9ProjPlotLabel");
    if (lblEl && (typeof titleEl.contains === "function" ? titleEl.contains(lblEl) : true)) lblEl.textContent = baseLabel; else titleEl.textContent = `${baseLabel} (Daily)`;
    if (b) V9.Analytics?.syncCadenceTags?.(b);
  }
  const resortProjTable = (fb, fn, act) => { const curB = (V9.state && V9.state.bundle) || fb; fn(curB, act); V9.Analytics?.syncCadenceTags?.(curB); };
  const oppSortMap = (extra) => Object.assign({ label: { type: "text", get: (e) => e.label }, name: { type: "text", get: (e) => e.label }, age: (e) => e.ageTs, share: (e) => Math.max(e.tokens_pct, e.steps_pct) * 1e6 + e.tokens_pct * 1e3 + e.steps_pct, tokens_pct: (e) => e.tokens_pct, steps_pct: (e) => e.steps_pct, tokens: (e) => e.tokens, steps: (e) => e.steps, tok_per_step: (e) => (e.steps > 0 && e.tokens > 0 ? e.tokens / e.steps : null), calls: (e) => e.calls, errors: (e) => e.errors }, extra || {});
  function bindOppHover(wrap, nameMap, setAttr) {
    wrap.querySelectorAll("tr.v9-opp-row").forEach((tr) => { const sn = nameMap.get(tr.getAttribute("data-solo-key") || "") || ""; if (sn) { if (setAttr) tr.setAttribute?.("data-series-name", sn); tr.addEventListener("mouseenter", () => V9.Charts?.highlightSeries("v9ProjectChart", sn, true)); tr.addEventListener("mouseleave", () => V9.Charts?.highlightSeries("v9ProjectChart", sn, false)); } });
  }
  function mountOppProjTable(cfg) {
    const OC = V9.OpposingCaliper, TS = V9.TableSort;
    if (!OC?.renderTableHtml && V9.WorkloadTables?.renderOpposingTable) return V9.WorkloadTables.renderOpposingTable(cfg);
    const s = TS?.getSort ? TS.getSort(cfg.tableId) : null, sortState = s?.key ? { key: s.key === "name" ? "label" : s.key, dir: s.dir === "asc" ? "asc" : "desc" } : { key: "tokens", dir: "desc" };
    const html = OC.renderTableHtml({ kind: cfg.kind, tableId: cfg.tableId, rows: cfg.rows, bundleLive: cfg.bundleLive, soloKey: cfg.soloKey, scoped: Boolean(cfg.scoped), bundle: cfg.bundle, showActions: true, onAction: cfg.onAction, expandedDeprecated: Boolean(cfg.expandedDeprecated), sortState, emptyText: cfg.emptyText });
    cfg.wrap.innerHTML = cfg.legendHtml ? `${html}<div class="v9-table-legend-host">${cfg.legendHtml}</div>` : html;
    const tbl = cfg.wrap.querySelector?.(`table[data-v9-table="${cfg.tableId}"]`) || cfg.wrap.querySelector?.("table"), tb = tbl?.tBodies?.[0] || cfg.wrap.querySelector?.("tbody");
    if (tb && cfg.tbodyId) { tb.id = cfg.tbodyId; tb.setAttribute?.("id", cfg.tbodyId); }
    if (OC.bindTableEvents && (tbl || cfg.wrap)) OC.bindTableEvents(tbl || cfg.wrap, { onSolo: cfg.onSolo, onAction: cfg.onAction, onToggleDeprecated: cfg.onToggleDeprecated, onSort: (!TS || !tbl) ? (k) => { TS?.setSort?.(cfg.tableId, k, k === "label" ? "asc" : "desc"); cfg.onSort?.(); } : undefined });
    if (TS && tbl) TS.bindSortHeaders(tbl, cfg.tableId, () => cfg.onSort?.(), () => cfg.primaryCount ?? 0);
    return tbl;
  }
  function toOppProjRow(p, origIdx, b, activeList, totSteps, totTok, TS, SB, nowRef, dates, stepH, isOtherChild) {
    const e = enrichProjectEntry(p, origIdx, "steps", totSteps, TS, SB, nowRef, dates, stepH), steps = Number(p.window_steps || 0), tokens = Number(p.window_tokens || 0), pname = p.project_name || e.pid;
    const baseCol = V9.ProjectPalette?.resolveProjectColor ? V9.ProjectPalette.resolveProjectColor(b, e.pid, p, activeList) : (V9.UiShared?.resolveProjectColor ? V9.UiShared.resolveProjectColor(p, b) : (typeof V9.getSeriesColor === "function" ? V9.getSeriesColor(p.color_slot != null ? p.color_slot : origIdx) : "#2563EB"));
    const sessRaw = p.active_sessions_count ?? p.total_sessions, sessions = sessRaw != null ? Number(sessRaw) : e.actSess, canWs = Boolean(latestProjectSessionId(p) || e.actSess > 0 || e.totSess > 0);
    const status = p.status ? String(p.status) : (p.is_archived || p.archived ? "Archived" : (p.is_idle || (e.actSess <= 0 && steps <= 0) ? "Idle" : "Live"));
    const row = Object.assign(e, { project_id: e.pid, solo_key: e.pid, label: pname, sublabel: `${e.actSess}/${e.totSess} sess \u00b7 ${e.ageLabel}`, color: isOtherChild ? resolveProjGray() : baseCol, steps, tokens, tok_per_step: steps > 0 && tokens > 0 ? tokens / steps : null, sessions, status, calls: Number(p.window_tool_calls ?? p.window_calls ?? p.calls ?? steps), errors: e.errCnt, error_count: e.errCnt, steps_pct: p.steps_pct != null ? Number(p.steps_pct) : (p.share_pct != null ? Number(p.share_pct) : Number(((steps / totSteps) * 100).toFixed(1))), tokens_pct: p.tokens_pct != null ? Number(p.tokens_pct) : Number(((tokens / totTok) * 100).toFixed(1)), actions: e.pid ? [{ action: "scope", key: e.pid, label: "Scope", title: `Filter Analytics to ${pname}` }, ...(canWs ? [{ action: "workspace", key: e.pid, label: "Open", title: `Open ${pname} in Workspace` }] : [])] : [] });
    if (hasOppWin(p.last_5h)) row.last_5h = p.last_5h; if (hasOppWin(p.last_7d)) row.last_7d = p.last_7d;
    if (hasOppWin(p.prev_5h)) row.prev_5h = p.prev_5h; if (hasOppWin(p.prev_7d)) row.prev_7d = p.prev_7d;
    return row;
  }
  function renderTopProjectsTable(b, actions, optMetric) {
    const wrap = document.getElementById("v9ProjTableWrap"), foot = document.getElementById("v9ProjFoot"), titleEl = document.getElementById("v9ProjPlotTitle"), subEl = document.getElementById("v9ProjPlotSub");
    if (!wrap || !b) return;
    if (actions) lastActions = actions;
    closeSessionInspectorDetail(); document.getElementById("v9ProjSessionCtrl")?.classList?.add("hidden");
    const isLive = b.live !== false && (!b.period || b.period.live !== false), h = b.project_hierarchy || {}, active = [...(h.top_projects || [])].filter((p) => p && !p.is_rollup), idle = Array.isArray(h.idle_projects) ? h.idle_projects : [];
    setProjHeading(titleEl, "Top Projects", b);
    if (subEl) subEl.textContent = `${h.active_projects_count || active.length} active \u00b7 ${h.idle_projects_count || idle.length} idle`;
    if (!active.length) { wrap.innerHTML = `<div class="v9-empty">No project activity recorded in this time window.</div>`; if (foot) foot.textContent = ""; return; }
    const TS = V9.TableSort, SB = V9.SparkBars, nowRef = Date.now() / 1000, dates = h.dates || b.velocity_series?.dates || [], stepH = h.step_hours || b.velocity_series?.step_hours || 1;
    const rawOth = h.other_projects, othKids = Array.isArray(rawOth) ? rawOth : (Array.isArray(rawOth?.projects) ? rawOth.projects : []), activeList = [...active, ...othKids.filter((p) => p && !p.is_rollup)];
    if (TS?.getSort && ["cost", "clean", "edits_file"].includes(TS.getSort("projects").key)) TS.setSort("projects", V9.OpposingCaliper?.renderTableHtml ? "tokens" : "share", "desc");
    if (V9.OpposingCaliper?.renderTableHtml && optMetric !== "cost") {
      const totSteps = Math.max(active.reduce((a, p) => a + Number(p.window_steps || 0), 0), Number(b.kpis?.window_steps || 0)) || 1, totTok = Math.max(active.reduce((a, p) => a + Number(p.window_tokens || 0), 0), Number(b.kpis?.window_tokens || 0)) || 1;
      const enriched = active.map((p, i) => toOppProjRow(p, i, b, activeList, totSteps, totTok, TS, SB, nowRef, dates, stepH, false));
      const sorted = TS ? TS.sortItems(enriched, "projects", oppSortMap({ sessions: (e) => e.sessions ?? e.actSess })) : enriched;
      const topRows = sorted.slice(0, 10), isExp = Boolean(V9.state?.showOtherProjects), othS = collectOtherProjectsData(b, topRows, sorted.slice(10), "steps", totSteps, TS, SB, nowRef, dates, stepH), othT = collectOtherProjectsData(b, topRows, sorted.slice(10), "tokens", totTok, TS, SB, nowRef, dates, stepH), oppRows = topRows.slice();
      if (othS.count > 0) {
        const dep = { isDeprecatedGroup: true, label: `Other Projects (${othS.count})`, deprecated_count: othS.count, color: resolveProjGray(), steps: othS.agg.steps, tokens: othS.agg.tokens, tok_per_step: othS.agg.steps > 0 && othS.agg.tokens > 0 ? othS.agg.tokens / othS.agg.steps : null, sessions: othS.agg.hasAct || othS.agg.actSess > 0 ? othS.agg.actSess : othS.agg.totSess, actSess: othS.agg.actSess, totSess: othS.agg.totSess, active_sessions_count: othS.agg.actSess, total_sessions: othS.agg.totSess, status: othS.agg.actSess > 0 ? "Live" : "Idle", calls: othS.agg.steps, errors: othS.agg.errors, error_count: othS.agg.errors, steps_pct: Math.min(100, othS.agg.sharePct), tokens_pct: Math.min(100, othT.agg.sharePct), children: othS.subEntries.map((e, i) => toOppProjRow(e.p, 10 + i, b, activeList, totSteps, totTok, TS, SB, nowRef, dates, stepH, true)) };
        if (isLive && othS.agg.l5) dep.last_5h = { live: true, tokens: othS.agg.t5, steps: othS.agg.s5, steps_pct: othS.agg.p5, tokens_pct: othT.agg.p5 };
        if (isLive && othS.agg.l7) dep.last_7d = { live: true, tokens: othS.agg.t7, steps: othS.agg.s7, steps_pct: othS.agg.p7, tokens_pct: othT.agg.p7 };
        oppRows.push(dep);
      }
      const onAction = (act, key, _btn, ev) => { ev?.stopPropagation?.(); if (!key) return; const a = lastActions || actions || {}; if (act === "workspace" || act === "open") { const fn = a.openProjectWorkspace || a.onOpenWorkspace; if (fn) fn(key); else V9.openProjectScope?.(key, "docs"); } else { const fn = a.openProjectAnalytics || a.onSelectProject; if (fn) fn(key); } };
      mountOppProjTable({ kind: "projects", tableId: "projects", wrap, tbodyId: "v9ProjTableBody", rows: oppRows, bundleLive: isLive, soloKey: V9.state?.soloProject || "", scoped: false, bundle: b, expandedDeprecated: isExp, primaryCount: topRows.length, legendHtml: V9.UiShared?.renderTableFooterLegend ? V9.UiShared.renderTableFooterLegend("projects", "both") : "", emptyText: "No project activity recorded in this time window.", onSort: () => resortProjTable(b, renderTopProjectsTable, actions), onAction, onSolo: (pid) => { const a = lastActions || actions || {}, fn = a.openProjectAnalytics || a.onSelectProject; if (pid && fn) fn(pid); }, onToggleDeprecated: () => { if (V9.state) V9.state.showOtherProjects = !V9.state.showOtherProjects; renderTopProjectsTable((V9.state && V9.state.bundle) || b, actions, optMetric); } });
      if (foot) foot.textContent = ""; bindOppHover(wrap, new Map(oppRows.filter((r) => r.pid).map((r) => [r.pid, r.label])), false); return;
    }
    const metric = typeof optMetric === "string" && optMetric ? optMetric : "steps", sumActive = active.reduce((acc, p) => acc + Number((metric === "tokens" ? p.window_tokens : p.window_steps) || 0), 0), fleetDenom = Math.max(sumActive, b.kpis ? Number((metric === "tokens" ? b.kpis.window_tokens : b.kpis.window_steps) || 0) : 0) || 1;
    const enriched = active.map((p, origIdx) => enrichProjectEntry(p, origIdx, metric, fleetDenom, TS, SB, nowRef, dates, stepH));
    const sorted = TS ? TS.sortItems(enriched, "projects", { name: { type: "text", get: (e) => e.p.project_name || e.pid }, age: (e) => e.ageTs, sessions: (e) => e.actSess, share: (e) => e.pct * 1e6 + e.metricVal, errors: (e) => getErrCnt(e.p), steps: (e) => Number(e.p.window_steps || 0), tokens: (e) => Number(e.p.window_tokens || 0) }) : enriched;
    const topRows = sorted.slice(0, 10), isExp = Boolean(V9.state?.showOtherProjects), otherData = collectOtherProjectsData(b, topRows, sorted.slice(10), metric, fleetDenom, TS, SB, nowRef, dates, stepH);
    const scalePts = (isExp ? topRows.concat(otherData.subEntries) : topRows).map((e) => { const cal = resolveRowShares(e.p, metric, isLive, SB); return { sharePct: e.pct, targetPct: e.p.target_pct, last5hPct: cal.pct5, last7dPct: cal.pct7, prev5hPct: cal.prev5, prev7dPct: cal.prev7 }; });
    if (otherData.count > 0) scalePts.push({ sharePct: otherData.agg.sharePct, last5hPct: otherData.agg.p5, last7dPct: otherData.agg.p7 });
    const scaleMax = computeScaleMax(scalePts), htmlParts = topRows.map((entry) => renderTopProjectRow(entry, b, metric, isLive, SB, scaleMax, "", activeList));
    if (otherData.count > 0) { htmlParts.push(renderOtherProjectsRow(otherData, metric, isLive, SB, scaleMax, isExp)); if (isExp) otherData.subEntries.forEach((entry) => htmlParts.push(renderTopProjectRow(entry, b, metric, isLive, SB, scaleMax, "v9-proj-other-child", activeList))); }
    const metricLbl = metric === "tokens" ? "Tokens" : "Steps", errTh = TS ? TS.thHtml("projects", "errors", "Errors", { cls: "num v9-col-errors" }).replace("<th ", '<th data-col="errors" ') : '<th scope="col" data-col="errors" class="num v9-col-errors">Errors</th>';
    const th = TS ? `${TS.thHtml("projects", "name", "Project", { type: "text" })}${TS.thHtml("projects", "age", "Age", { cls: "num" })}${TS.thHtml("projects", "sessions", "Sessions", { cls: "v9-col-secondary num" })}${shareThHtml(TS, "projects", "Share", scaleMax)}${errTh}${TS.thHtml("projects", metric, metricLbl, { cls: "num" })}<th scope="col" class="v9-col-actions-sticky">Actions</th>` : `<th>Project</th><th class="num">Age</th><th class="v9-col-secondary num">Sessions</th>${shareThHtml(null, "projects", "Share", scaleMax)}${errTh}<th class="num">${metricLbl}</th><th scope="col" class="v9-col-actions-sticky">Actions</th>`;
    const tblEl = mountSortableTable(wrap, "projects", "v9ProjTableBody", th, htmlParts.join(""), V9.UiShared?.renderTableFooterLegend ? V9.UiShared.renderTableFooterLegend("projects", metric) : (SB?.renderTableLegend ? SB.renderTableLegend("projects", metric, { bundle: b }) : ""), shareBtnInnerHtml("Share", scaleMax), metric);
    if (foot) foot.textContent = ""; bindTopProjectTableEvents(wrap, actions); if (TS && tblEl) TS.bindSortHeaders(tblEl, "projects", () => resortProjTable(b, renderTopProjectsTable, actions), () => topRows.length);
  }
  function bindTopProjectTableEvents(wrap, actions) {
    projActionMap.set(wrap, actions || {});
    wrap.querySelectorAll("tr[data-proj-row]").forEach((tr) => { const sn = tr.getAttribute("data-series-name") || ""; tr.addEventListener("mouseenter", () => V9.Charts?.highlightSeries("v9ProjectChart", sn, true)); tr.addEventListener("mouseleave", () => V9.Charts?.highlightSeries("v9ProjectChart", sn, false)); });
    if (projBoundWraps.has(wrap) || !wrap.addEventListener) return; projBoundWraps.add(wrap);
    wrap.addEventListener("click", (ev) => {
      const act = projActionMap.get(wrap) || {}, tgt = ev.target, rollupBtn = tgt?.closest?.(".v9-proj-rollup-btn, tr[data-proj-rollup]");
      if (rollupBtn && wrap.contains(rollupBtn)) { ev.stopPropagation?.(); const hadFocus = typeof document !== "undefined" && document.activeElement?.closest?.(".v9-proj-rollup-btn"); if (V9.state) V9.state.showOtherProjects = !V9.state.showOtherProjects; renderTopProjectsTable((V9.state && V9.state.bundle) || null, act); if (hadFocus) wrap.querySelector?.(".v9-proj-rollup-btn")?.focus?.(); return; }
      const scopeBtn = tgt?.closest?.("[data-proj-scope-id]"), wsBtn = tgt?.closest?.("[data-proj-ws-id]");
      if (scopeBtn && wrap.contains(scopeBtn)) { ev.stopPropagation(); const pid = scopeBtn.getAttribute("data-proj-scope-id"), fn = act.openProjectAnalytics || act.onSelectProject; if (pid && fn) fn(pid); return; }
      if (wsBtn && wrap.contains(wsBtn)) { ev.stopPropagation(); if (wsBtn.disabled) return; const pid = wsBtn.getAttribute("data-proj-ws-id"), fn = act.openProjectWorkspace || act.onOpenWorkspace; if (pid && fn) fn(pid); return; }
      if (tgt?.closest?.("thead, [data-sort-table], button, a")) return;
      const row = tgt?.closest?.("tr[data-proj-row]");
      if (row && wrap.contains(row)) { const pid = row.getAttribute("data-proj-id") || row.getAttribute("data-proj-row"), fn = act.openProjectAnalytics || act.onSelectProject; if (pid && pid !== "1" && fn) fn(pid); }
    });
  }
  function renderSessionTableRow(entry, labelMap, SB, sData, metric) {
    const { s, origIdx, cid, shortId, steps, pct, tokens, ageLabel, sm } = entry, stInfo = resolveSessionStatus(s), slot = (s.color_slot != null && s.color_slot >= 0) ? s.color_slot : ((s.shade_idx != null && s.shade_idx >= 0) ? s.shade_idx : origIdx);
    const color = (s.color_slot === -1 || steps <= 0) ? "#94A3B8" : (typeof V9.getSessionPoolColor === "function" ? V9.getSessionPoolColor(s, slot) : V9.getSeriesColor(slot)), rawLegend = String(labelMap[cid] || ""), seriesName = rawLegend ? (rawLegend.length > 26 ? `${rawLegend.slice(0, 24)}..` : rawLegend) : "";
    const barHtml = SB && sm && sData ? SB.renderSessionCaretBar(sm, sData.scaleMax, sData.avgActive, metric, color) : `<div class="v9-inline-share"><span class="va-inline-bar"><span class="va-inline-bar-fill" style="inline-size:${Math.min(100, pct).toFixed(1)}%;background:${esc(safeCol(color))}"></span></span><span class="v9-inline-pct">${pct.toFixed(1)}%</span></div>`;
    return `<tr class="v9-row-click v9-row-compact" data-sess-row="${esc(cid)}" data-series-name="${esc(seriesName)}"><td><div class="v9-tbl-name-wrap"><span class="v9-swatch-dot" style="background:${esc(safeCol(color))}"></span><span class="v9-cell-main v9-tbl-name-txt" title="${esc(`${s.title || shortId} \u00b7 ${shortId} \u00b7 ${stInfo.text}`)}">${esc(s.title || shortId)}</span></div><div class="v9-sess-mobile-meta">${esc(`${stInfo.text} \u00b7 ${V9.fmtNum(steps)} steps \u00b7 ${fmtTok(tokens)} \u00b7 ${ageLabel}`)}</div></td><td class="num v9-mono-num">${esc(ageLabel)}</td><td class="v9-col-secondary"><span class="v9-status-tag" data-tone="${stInfo.tone}">${esc(stInfo.text)}</span></td><td class="v9-bar-cell v9-col-share-caliper">${barHtml}</td><td data-col="errors" class="num v9-mono-num v9-col-errors">${fmtErrCell(entry.errCnt ?? getErrCnt(s), s.title || shortId)}</td><td class="num">${V9.fmtNum(steps)}</td><td class="v9-col-secondary num">${V9.fmtNum(tokens)}</td><td class="num"><button type="button" class="v9-tbl-btn is-primary" data-open-sess="${esc(cid)}"><span>Open</span><svg width="10" height="10" viewBox="0 0 16 16" fill="none" aria-hidden="true"><path d="M3.5 8H12.5M9 4.5L12.5 8L9 11.5" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"/></svg></button></td></tr>`;
  }
  function bindSessionTableRows(wrap, actions) {
    wrap.querySelectorAll("tr[data-sess-row]").forEach((tr) => {
      const sn = tr.getAttribute("data-series-name") || ""; if (sn) { tr.addEventListener("mouseenter", () => V9.Charts?.highlightSeries("v9ProjectChart", sn, true)); tr.addEventListener("mouseleave", () => V9.Charts?.highlightSeries("v9ProjectChart", sn, false)); }
      tr.addEventListener("click", (ev) => { const cid = tr.getAttribute("data-sess-row"); if (!cid) return; if (ev?.target?.closest?.("[data-open-sess]")) { ev.stopPropagation?.(); const fn = actions?.openSessionWorkspace || V9.openSessionWorkspace; if (fn) fn(cid); return; } openSessionInspectorDetail(cid, { actions }); });
    });
  }
  function highlightSelectedSession(sid, labelMap, highlightChart) {
    const wrap = document.getElementById("v9ProjTableWrap"); let matchedSeries = "";
    wrap?.querySelectorAll?.("tr[data-sess-row], tr[data-solo-key]")?.forEach((tr) => {
      const rowSid = tr.getAttribute("data-sess-row") || tr.getAttribute("data-solo-key") || "";
      const hit = Boolean(sid && rowSid === sid); tr.classList?.toggle?.("is-selected", hit);
      if (hit) { tr.setAttribute?.("aria-selected", "true"); matchedSeries = tr.getAttribute("data-series-name") || ""; } else tr.removeAttribute?.("aria-selected");
    });
    if (!matchedSeries && sid && labelMap && labelMap[sid]) { const raw = String(labelMap[sid] || ""); matchedSeries = raw.length > 26 ? `${raw.slice(0, 24)}..` : raw; }
    if (highlightChart && V9.Charts?.highlightSeries) { if (lastChartSeriesName && lastChartSeriesName !== matchedSeries) V9.Charts.highlightSeries("v9ProjectChart", lastChartSeriesName, false); if (matchedSeries) V9.Charts.highlightSeries("v9ProjectChart", matchedSeries, true); lastChartSeriesName = matchedSeries; }
  }
  function syncProjSessionCtrl(b, ps, sessions, labelMap) {
    const ctrl = document.getElementById("v9ProjSessionCtrl"); ctrl?.classList?.remove("hidden");
    const sel = document.getElementById("v9AnalyticsSessionSelect") || ctrl?.querySelector?.("#v9AnalyticsSessionSelect"), copyBtn = document.getElementById("v9AnalyticsCopySessBtn") || ctrl?.querySelector?.("#v9AnalyticsCopySessBtn");
    const optList = Array.isArray(ps?.sessions) && ps.sessions.length ? ps.sessions : sessions, seen = new Set(), opts = [];
    (optList || []).forEach((s) => { const cid = String(s?.conversation_id || "").trim(); if (!cid || seen.has(cid)) return; seen.add(cid); opts.push({ cid, label: `${String(s.title || s.short_id || cid.slice(0, 8))} \u00b7 ${String(s.short_id || cid.slice(0, 8))} (${Number(s.window_steps != null ? s.window_steps : (s.step_count || 0))}s)` }); });
    if (sel) {
      if (typeof document !== "undefined" && typeof document.createElement === "function" && typeof sel.appendChild === "function") { clearNode(sel); opts.forEach((o) => { const opt = document.createElement("option"); opt.value = o.cid; opt.textContent = o.label; sel.appendChild(opt); }); }
      else sel.innerHTML = opts.map((o) => `<option value="${esc(o.cid)}">${esc(o.label)}</option>`).join("");
    }
    const curSel = String(V9.state?.selectedSession || "").trim(), activeSid = seen.has(curSel) ? curSel : ((ps?.latest_session_id && seen.has(ps.latest_session_id) ? ps.latest_session_id : "") || (opts[0]?.cid || "") || latestProjectSessionId(ps));
    if (sel) { sel.disabled = !opts.length; if (activeSid) sel.value = activeSid; }
    if (copyBtn) copyBtn.disabled = !activeSid;
    if (activeSid && V9.state && !seen.has(curSel)) V9.state.selectedSession = activeSid;
    if (sel && sel.addEventListener && !boundCtrlEls?.has(sel) && sel.dataset?.projSessBound !== "1") {
      boundCtrlEls?.add(sel); if (sel.dataset) sel.dataset.projSessBound = "1";
      sel.addEventListener("change", () => {
        const sid = String(sel.value || "").trim(); if (!sid) return;
        if (V9.state) V9.state.selectedSession = sid; V9.syncUrlState?.();
        highlightSelectedSession(sid, V9.state?.bundle?.project_sessions_series?.labels || labelMap, true);
        const docsSel = document.getElementById("v9DocsSessionSelect"); if (docsSel && (docsSel.options?.length ? Array.from(docsSel.options).some((o) => o.value === sid) : String(docsSel.innerHTML || "").includes(sid))) docsSel.value = sid;
        const insp = document.getElementById("v9SessionInspectorPanel"); if (insp && !insp.classList?.contains?.("hidden")) openSessionInspectorDetail(sid);
      });
    }
    if (copyBtn && copyBtn.addEventListener && !boundCtrlEls?.has(copyBtn) && copyBtn.dataset?.projCopyBound !== "1") {
      boundCtrlEls?.add(copyBtn); if (copyBtn.dataset) copyBtn.dataset.projCopyBound = "1";
      copyBtn.addEventListener("click", () => { const sid = String((sel && sel.value) || V9.state?.selectedSession || "").trim(); if (sid && typeof V9.copyText === "function") V9.copyText(sid, `Copied ${sid.slice(0, 8)}`); });
    }
    return activeSid;
  }
  function renderProjectSessionsCard(b, actions, optMetric) {
    const wrap = document.getElementById("v9ProjTableWrap"), foot = document.getElementById("v9ProjFoot"), titleEl = document.getElementById("v9ProjPlotTitle"), subEl = document.getElementById("v9ProjPlotSub");
    if (!wrap || !b || !b.project_scope) return;
    if (actions) lastActions = actions;
    const isLive = b.live !== false && (!b.period || b.period.live !== false), ps = b.project_scope, pss = b.project_sessions_series || {}, proj = findProjectInBundle(b, ps.project_id);
    const sessions = (pss.sessions && pss.sessions.length ? pss.sessions : (proj && proj.sessions) || []), labelMap = pss.labels || {};
    setProjHeading(titleEl, "Project Sessions", b);
    const activeSid = syncProjSessionCtrl(b, ps, sessions, labelMap), actCount = ps.active_sessions_count != null ? ps.active_sessions_count : sessions.length, totCount = ps.total_sessions != null ? ps.total_sessions : sessions.length;
    if (subEl) subEl.textContent = `${actCount} active \u00b7 ${totCount} total`;
    if (!sessions.length) { wrap.innerHTML = `<div class="v9-empty">No active sessions found for ${esc(ps.project_name || "this project")} in the current window.</div>`; if (foot) foot.textContent = ""; return; }
    const TS = V9.TableSort, SB = V9.SparkBars, nowRef = Date.now() / 1000;
    if (TS?.getSort && TS.getSort("sessions").key === "cost") TS.setSort("sessions", V9.OpposingCaliper?.renderTableHtml ? "tokens" : "share", "desc");
    if (V9.OpposingCaliper?.renderTableHtml && optMetric !== "cost") {
      const totSteps = sessions.reduce((a, s) => a + Number(s.window_steps ?? s.step_count ?? 0), 0) || 1, totTok = sessions.reduce((a, s) => a + Number(s.window_tokens ?? s.tokens ?? 0), 0) || 1;
      const enriched = sessions.map((s, origIdx) => {
        const cid = s.conversation_id || s.session_id || "", shortId = s.short_id || cid.slice(0, 8), steps = Number(s.window_steps ?? s.step_count ?? 0), tokens = Number(s.window_tokens ?? s.tokens ?? 0);
        const stInfo = resolveSessionStatus(s), slot = (s.color_slot != null && s.color_slot >= 0) ? s.color_slot : ((s.shade_idx != null && s.shade_idx >= 0) ? s.shade_idx : origIdx), ageMeta = buildAgeMeta(s, nowRef, TS);
        const color = (s.color_slot === -1 || steps <= 0) ? "#94A3B8" : (typeof V9.getSessionPoolColor === "function" ? V9.getSessionPoolColor(s, slot) : V9.getSeriesColor(slot)), rawLeg = String(labelMap[cid] || ""), err = getErrCnt(s);
        const row = Object.assign(ageMeta, { s, origIdx, cid, solo_key: cid, label: s.title || shortId, sublabel: `${stInfo.text} \u00b7 ${ageMeta.ageLabel}`, color, seriesName: rawLeg ? (rawLeg.length > 26 ? `${rawLeg.slice(0, 24)}..` : rawLeg) : "", steps, tokens, tok_per_step: steps > 0 && tokens > 0 ? tokens / steps : null, status: stInfo.text || String(s.status || ""), calls: Number(s.window_tool_calls ?? s.tool_calls ?? s.calls ?? steps), errors: err, error_count: err, steps_pct: s.steps_pct != null ? Number(s.steps_pct) : (s.share_pct != null ? Number(s.share_pct) : (steps / totSteps) * 100), tokens_pct: s.tokens_pct != null ? Number(s.tokens_pct) : (tokens / totTok) * 100, rank: TS ? TS.statusRank(s) : (s.is_running ? 4 : 3), actions: cid ? [{ action: "open", key: cid, label: "Open", title: `Open ${s.title || shortId} in Workspace` }] : [] });
        if (hasOppWin(s.last_5h)) row.last_5h = s.last_5h; if (hasOppWin(s.last_7d)) row.last_7d = s.last_7d;
        if (hasOppWin(s.prev_5h)) row.prev_5h = s.prev_5h; if (hasOppWin(s.prev_7d)) row.prev_7d = s.prev_7d;
        return row;
      });
      const sorted = TS ? TS.sortItems(enriched, "sessions", oppSortMap({ status: (e) => e.rank })) : enriched;
      const onAction = (act, key, _btn, ev) => { ev?.stopPropagation?.(); if (!key) return; const a = lastActions || actions || {}; if (act === "inspect") openSessionInspectorDetail(key, { actions: a }); else { const fn = a.openSessionWorkspace || V9.openSessionWorkspace; if (fn) fn(key); else openInspectorDocs(ps.project_id, key, { actions: a }); } };
      mountOppProjTable({ kind: "sessions", tableId: "sessions", wrap, tbodyId: "v9ProjSessionTableBody", rows: sorted, bundleLive: isLive, soloKey: activeSid, scoped: true, bundle: b, primaryCount: sorted.length, legendHtml: V9.UiShared?.renderTableFooterLegend ? V9.UiShared.renderTableFooterLegend("sessions", "both") : "", emptyText: `No active sessions found for ${ps.project_name || "this project"} in the current window.`, onSort: () => resortProjTable(b, renderProjectSessionsCard, actions), onAction, onSolo: (cid) => openSessionInspectorDetail(cid, { actions: lastActions || actions }) });
      if (foot) foot.textContent = "Click any session row to inspect details."; bindOppHover(wrap, new Map(sorted.map((e) => [e.cid, e.seriesName])), true);
      if (activeSid) highlightSelectedSession(activeSid, labelMap, false); return;
    }
    const metric = typeof optMetric === "string" && optMetric ? optMetric : "steps", maxShareSteps = sessions.reduce((acc, s) => acc + Number(s.window_steps != null ? s.window_steps : (s.step_count || 0)), 0) || 1, sData = SB ? SB.computeSessionRows(sessions, metric, pss) : null;
    const enriched = sessions.map((s, origIdx) => { const cid = s.conversation_id || "", shortId = s.short_id || cid.slice(0, 8), steps = Number(s.window_steps != null ? s.window_steps : (s.step_count || 0)); return { s, origIdx, cid, shortId, steps, errCnt: getErrCnt(s), sm: sData ? sData.items[origIdx] : null, pct: Number(s.share_pct != null ? s.share_pct : (steps / maxShareSteps) * 100), tokens: Number(s.window_tokens != null ? s.window_tokens : (s.tokens || 0)), ageTs: TS ? TS.recencyEpoch(s, nowRef) : Number(s.last_updated_ts || 0), ageLabel: TS ? TS.getAgeLabel(s) : (s.relative_age || "recent"), rank: TS ? TS.statusRank(s) : (s.is_running ? 4 : 3) }; });
    const sorted = TS ? TS.sortItems(enriched, "sessions", { name: { type: "text", get: (e) => e.s.title || e.shortId }, age: (e) => e.ageTs, status: (e) => e.rank, share: (e) => (e.sm ? (metric === "steps" ? e.sm.stepCount : e.sm.val) : e.pct * 1e9 + e.steps), errors: (e) => getErrCnt(e.s), steps: (e) => e.steps, tokens: (e) => e.tokens }) : enriched;
    const rowsHtml = sorted.map((entry) => renderSessionTableRow(entry, labelMap, SB, sData, metric)).join(""), shareColLbl = metric === "steps" ? "Context / Seam" : "Burn / Avg", errTh = TS ? TS.thHtml("sessions", "errors", "Errors", { cls: "num v9-col-errors" }).replace("<th ", '<th data-col="errors" ') : '<th scope="col" data-col="errors" class="num v9-col-errors">Errors</th>';
    const th = TS ? `${TS.thHtml("sessions", "name", "Session", { type: "text" })}${TS.thHtml("sessions", "age", "Age", { cls: "num" })}${TS.thHtml("sessions", "status", "Status", { cls: "v9-col-secondary" })}${TS.thHtml("sessions", "share", shareColLbl, { cls: "v9-col-share-caliper" })}${errTh}${TS.thHtml("sessions", "steps", "Steps", { cls: "num" })}${TS.thHtml("sessions", "tokens", "Tokens", { cls: "v9-col-secondary num" })}<th scope="col" class="num">Workspace</th>` : `<th>Session</th><th class="num">Age</th><th class="v9-col-secondary">Status</th><th class="v9-col-share-caliper">${shareColLbl}</th>${errTh}<th class="num">Steps</th><th class="v9-col-secondary num">Tokens</th><th scope="col" class="num">Workspace</th>`;
    const tblEl = mountSortableTable(wrap, "sessions", "v9ProjSessionTableBody", th, rowsHtml, SB?.renderTableLegend ? SB.renderTableLegend("sessions", metric, { bundle: b }) : "", `<span class="v9-th-lbl">${esc(shareColLbl)}</span>`);
    if (foot) foot.textContent = "Click any session row to inspect details, or Open to jump to Workspace Docs & Captures.";
    bindSessionTableRows(wrap, actions); if (activeSid) highlightSelectedSession(activeSid, labelMap, false); if (TS && tblEl) TS.bindSortHeaders(tblEl, "sessions", () => resortProjTable(b, renderProjectSessionsCard, actions), () => sorted.length);
  }
  function findSessionForInspector(sid, projectId, b) {
    const match = (s) => s && (s.conversation_id === sid || s.session_id === sid), pss = b?.project_sessions_series, targetPid = String(projectId || b?.project_scope?.project_id || V9.state?.soloProject || "").trim();
    let proj = findProjectInBundle(b, targetPid), s = (pss?.sessions || []).find(match) || (proj?.sessions || []).find(match) || null;
    if (!s && b?.project_hierarchy) { const h = b.project_hierarchy, oth = Array.isArray(h.other_projects) ? h.other_projects : (h.other_projects ? [h.other_projects] : []); for (const p of [...(h.top_projects || []), ...oth, ...(h.idle_projects || [])]) { const hit = (p?.sessions || []).find(match); if (hit) { s = hit; proj = p; break; } } }
    return { s, proj, pid: targetPid || String(proj?.project_id || s?.project_id || "").trim(), labels: pss?.labels || {} };
  }
  function ensureSessionInspectorPanel() {
    if (typeof document === "undefined") return null;
    let panel = document.getElementById("v9SessionInspectorPanel"); if (panel) return panel;
    const card = document.getElementById("v9ProjCard"), foot = document.getElementById("v9ProjFoot"); if (!card || typeof document.createElement !== "function") return null;
    panel = el("section", { id: "v9SessionInspectorPanel", class: "v9-sess-inspector hidden", "aria-label": "Session Run Inspector" }); panel.hidden = true;
    if (foot && foot.parentNode === card && typeof card.insertBefore === "function") card.insertBefore(panel, foot); else card.appendChild?.(panel);
    return panel;
  }
  function closeSessionInspectorDetail() { const p = typeof document !== "undefined" ? document.getElementById("v9SessionInspectorPanel") : null; if (!p) return false; p.classList?.add?.("hidden"); p.hidden = true; return true; }
  function openInspectorDocs(pid, sid, ctx) {
    const act = ctx?.actions || lastActions || {}; if (V9.state && sid) V9.state.selectedSession = sid;
    if (sid && typeof act.openSessionWorkspace === "function") return act.openSessionWorkspace(sid);
    if (typeof act.openProjectWorkspace === "function") return act.openProjectWorkspace(pid, sid);
    if (typeof V9.openProjectScope === "function") { V9.openProjectScope(pid || V9.state?.soloProject || "", "docs"); if (sid && V9.Workspace?.initWorkspace) Promise.resolve(V9.Workspace.initWorkspace()).then(() => V9.Workspace?.selectSession?.(sid)); return true; }
    if (typeof V9.switchView === "function") { V9.switchView("docs"); if (sid && V9.Workspace?.selectSession) V9.Workspace.selectSession(sid); return true; }
    document.getElementById("v9TabDocs")?.click?.();
  }
  function openSessionInspectorDetail(sidOrDetail, ctxArg) {
    const isObj = sidOrDetail && typeof sidOrDetail === "object", ctx = isObj ? sidOrDetail : (ctxArg && typeof ctxArg === "object" ? ctxArg : {});
    const sid = String(isObj ? (sidOrDetail.sessionId || sidOrDetail.conversation_id || sidOrDetail.sid || "") : (sidOrDetail || ctx.sessionId || "")).trim();
    if (!sid || typeof document === "undefined") return false;
    const card = document.getElementById("v9ProjCard"); if (card) { card.classList?.remove?.("hidden"); card.hidden = false; }
    const panel = ensureSessionInspectorPanel(); if (!panel) return false;
    const b = V9.state?.bundle, found = findSessionForInspector(sid, ctx.projectId, b), s = found.s || ctx.session || { conversation_id: sid, title: ctx.title || sid.slice(0, 8), status: ctx.status || "IDLE" };
    const pid = found.pid, projName = String(ctx.projectName || found.proj?.project_name || s.project_name || (pid && b?.project_scope?.project_id === pid ? b.project_scope.project_name : "") || pid || "Project").trim();
    const shortId = String(s.short_id || sid.slice(0, 8)), title = String(s.title || ctx.title || shortId), stInfo = resolveSessionStatus(s);
    const steps = Number(s.window_steps != null ? s.window_steps : (s.step_count || ctx.steps || 0)), tokens = Number(s.window_tokens != null ? s.window_tokens : (s.tokens || ctx.tokens || 0)), ageLabel = V9.TableSort?.getAgeLabel ? V9.TableSort.getAgeLabel(s) : (s.relative_age || "recent");
    const mkBtn = (a, txt, kids, fn) => { const btn = el("button", a, txt, kids); btn.addEventListener?.("click", fn); return btn; };
    const acts = [mkBtn({ type: "button", class: "v9-tbl-btn is-primary", "data-insp-open-docs": sid }, "Open Docs", null, () => openInspectorDocs(pid, sid, ctx)), mkBtn({ type: "button", class: "v9-ghost-btn v9-ghost-btn-sm", "data-insp-copy-id": sid }, "Copy ID", null, () => { if (typeof V9.copyText === "function") V9.copyText(sid, `Copied ${shortId}`); else navigator?.clipboard?.writeText?.(sid); }), mkBtn({ type: "button", class: "v9-nav-btn v9-sess-insp-close", "aria-label": "Close session inspector", "data-insp-close": "1" }, null, [mkCloseSvg(), el("span", null, "Close")], () => closeSessionInspectorDetail())];
    const reasonTxt = ctx.reason ? String(ctx.reason).replace(/^rework_hotspot$/i, "Rework hotspot").replace(/^low_cache$/i, "Low cache").replace(/_/g, " ") : "";
    const hotspotEl = (ctx.module || ctx.edits != null || ctx.failed != null || reasonTxt) ? el("div", "v9-sess-insp-hotspot", null, [ctx.module ? el("span", "v9-sess-insp-module", `Hotspot: ${ctx.module}`) : null, ctx.edits != null ? el("span", "v9-sess-insp-stat", `${V9.fmtNum(ctx.edits)} edits`) : null, ctx.failed != null ? el("span", "v9-sess-insp-stat is-fault", `${V9.fmtNum(ctx.failed)} failed`) : null, reasonTxt ? el("span", "v9-sess-insp-reason", reasonTxt) : null]) : null;
    clearNode(panel);
    panel.appendChild?.(el("div", "v9-sess-insp-head", null, [el("div", "v9-sess-insp-ident", null, [el("h3", "v9-sess-insp-title", title), el("div", "v9-sess-insp-sub", null, [el("span", "v9-sess-insp-proj", projName), el("code", "v9-sess-insp-id", shortId), el("span", { class: "v9-status-tag", "data-tone": stInfo.tone }, stInfo.text)])]), el("div", "v9-sess-insp-actions", null, acts)]));
    if (hotspotEl) panel.appendChild?.(hotspotEl);
    panel.appendChild?.(el("div", "v9-sess-insp-metrics", null, [el("span", "v9-sess-insp-metric", `${V9.fmtNum(steps)} steps`), el("span", "v9-sess-insp-metric", `${fmtTok(tokens)} tokens`), el("span", "v9-sess-insp-metric", `Updated ${ageLabel}`)]));
    panel.classList?.remove?.("hidden"); panel.hidden = false; if (V9.state) V9.state.selectedSession = sid;
    const sel = document.getElementById("v9AnalyticsSessionSelect"); if (sel && sel.options && Array.from(sel.options).some((o) => o && o.value === sid)) sel.value = sid;
    highlightSelectedSession(sid, found.labels, true); panel.scrollIntoView?.({ behavior: "auto", block: "center" }); return true;
  }
  const winRef = typeof window !== "undefined" ? window : null; if (winRef) { winRef.__v9OpenSessionInspector = openSessionInspectorDetail; if (!inspGlobalBound && typeof winRef.addEventListener === "function") { inspGlobalBound = true; winRef.addEventListener("v9:inspect-session", (e) => { if (e && e.detail) openSessionInspectorDetail(e.detail); }); } }
  function renderProjectHealthDrawer(b) {
    const ps = b && b.project_scope, titleEl = document.getElementById("v9HealthDrawerTitle"), summaryEl = document.getElementById("v9HealthSummary"), bodyEl = document.getElementById("v9HealthBody");
    if (!ps || !bodyEl) return false;
    const mh = ps.code_health || {}, wire = b.wire_telemetry || {};
    if (titleEl) titleEl.textContent = "Project Code Health & Modular Hygiene";
    if (!mh.available) { if (summaryEl) summaryEl.textContent = "Workspace path unavailable"; bodyEl.innerHTML = `<div class="v9-empty">No local workspace directory mapped for ${esc(ps.project_name || "this project")}.</div>`; return true; }
    const mods = mh.modules || [], target = Number(mh.target_lines || 500), ceiling = Number(mh.ceiling_lines || 650);
    if (summaryEl) summaryEl.textContent = `${Number(mh.compliant_500 || 0)}/${Number(mh.total_modules || 0)} <= ${target}L \u00b7 ${Number(mh.violations_over_650 || 0)} > ${ceiling}L`;
    const rows = mods.slice(0, 14).map((m) => `<tr><td><span class="v9-wrap-anywhere">${esc(m.name)}</span></td><td class="num">${V9.fmtNum(Number(m.lines || 0))}</td><td><span class="v9-status-tag" data-tone="${m.status === "compliant" ? "idle" : "warn"}">${esc(m.status || "compliant")}</span></td></tr>`).join("");
    bodyEl.innerHTML = `<div class="v9-health-strip"><span><strong>Workspace</strong> ${esc(mh.workspace_path || ps.workspace_path || "\u2014")}</span><span><strong>Modules</strong> ${Number(mh.total_modules || 0)} (${V9.fmtNum(Number(mh.total_lines || 0))}L)</span><span><strong>&lt;= ${target}L</strong> ${Number(mh.compliant_500 || 0)}</span><span><strong>${target + 1}-${ceiling}L Warn</strong> ${Number(mh.warning_501_650 || 0)}</span><span><strong>&gt; ${ceiling}L Over</strong> ${Number(mh.violations_over_650 || 0)}</span><span><strong>Wire Max</strong> ${Number(wire.max_kb || 0)} KB / ${Number(wire.ceiling_kb || 20)} KB</span></div>`
      + (rows ? `<div class="va-table-wrap v9-table-scroll"><table class="v9-table booktabs"><thead><tr><th>Module</th><th class="num">Lines</th><th>Budget</th></tr></thead><tbody>${rows}</tbody></table></div>` : "");
    return true;
  }
  function renderProjectsOrSessionsCard(b, actions) { if (b && b.project_scope) renderProjectSessionsCard(b, actions); else renderTopProjectsTable(b, actions); }
  V9.ProjectView = { latestProjectSessionId, findProjectInBundle, renderProjectKpis, buildProjectSessionsChartOption, renderTopProjectsTable, renderProjectSessionsCard, renderProjectHealthDrawer, renderProjectsOrSessionsCard, openSessionInspectorDetail, closeSessionInspectorDetail, resolveSessionStatus };
})();
