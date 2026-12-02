/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 — Inline Top Projects Table & Dedicated Project Analytics */
(function () {
  const V9 = (window.AgyV9 = window.AgyV9 || {});
  const ESC_MAP = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" };
  const esc = (s) => (V9.escHtml ? V9.escHtml(s) : String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ESC_MAP[c]));
  const safeCol = (c) => (typeof c === "string" && /^(#[0-9a-fA-F]{3,8}|var\(--[a-zA-Z0-9_-]+\)|rgba?\([0-9.,\s%]+\))$/.test(c.trim()) ? c.trim() : "var(--accent)");
  const projActionMap = new WeakMap();
  const projBoundWraps = new WeakSet();
  const SORT_IND_SVG = '<svg class="v9-sort-ind" width="10" height="10" viewBox="0 0 12 12" fill="none" aria-hidden="true"><path class="v9-sort-up" d="M3 4.8L6 2L9 4.8" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/><path class="v9-sort-dn" d="M3 7.2L6 10L9 7.2" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/></svg>';

  const computeScaleMax = (items) => {
    if (typeof V9.computeTableScaleMax === "function") return V9.computeTableScaleMax(items);
    if (V9.CaliperBars && typeof V9.CaliperBars.computeTableScaleMax === "function") return V9.CaliperBars.computeTableScaleMax(items);
    let mx = 0;
    (items || []).forEach((r) => {
      if (!r) return;
      [r.sharePct, r.targetPct, r.last5hPct, r.last7dPct, r.prev5hPct, r.prev7dPct].forEach((v) => {
        const n = Number(v);
        if (Number.isFinite(n) && n > mx) mx = n;
      });
    });
    return mx <= 50 ? 50 : (mx <= 75 ? 75 : 100);
  };

  function shareBtnInnerHtml(baseLabel, scaleMax) {
    const strip5h7d = (lbl) => String(lbl || "").replace(/\s*(?:\u00b7|\u2022|\|)?\s*5h\s*\/\s*7d\s*$/i, "").trim() || String(lbl || "");
    const fmtHdr = V9.formatShareHeaderHtml || ((lbl, sm) => {
      const s = Number(sm), zoomed = Number.isFinite(s) && s > 0 && s < 100;
      const compact = zoomed ? strip5h7d(lbl) : lbl;
      const scale = zoomed ? ` <span class="v9-th-scale">\u00b7 0\u2013${Math.round(s)}%</span>` : "";
      return `<span class="v9-th-lbl">${esc(compact)}</span>${scale}`;
    });
    const raw = String(fmtHdr(baseLabel, scaleMax) || "");
    if (raw.includes("v9-th-lbl")) return raw;
    const compact = strip5h7d(baseLabel);
    for (const [c, lbl] of [[baseLabel, baseLabel], [esc(baseLabel), baseLabel], [compact, compact], [esc(compact), compact]]) {
      if (c && raw.startsWith(c)) return `<span class="v9-th-lbl">${esc(lbl)}</span>${raw.slice(c.length)}`;
    }
    return `<span class="v9-th-lbl">${esc(raw && !raw.includes("<") ? raw : baseLabel)}</span>`;
  }

  function shareThHtml(TS, tableId, baseLabel, scaleMax) {
    const inner = shareBtnInnerHtml(baseLabel, scaleMax);
    if (!TS) return `<th class="v9-col-share-caliper">${inner}</th>`;
    return TS.thHtml(tableId, "share", baseLabel, { cls: "v9-col-share-caliper" })
      .replace(/<span class="v9-th-lbl">[\s\S]*?<\/span>/, () => inner);
  }

  function resolveRowShares(row, metric, isLive, SB) {
    const pk = metric === "cost" ? "cost_pct" : (metric === "tokens" ? "tokens_pct" : "steps_pct");
    const base = SB && SB.resolveCaliperShares ? SB.resolveCaliperShares(row, metric, isLive) : null;
    const r = (row && row.recent) || row || {};
    const pick = (obj, liveOk) => {
      if (!obj || liveOk === false) return 0;
      const v = obj[pk] != null ? obj[pk] : (obj.share_pct != null ? obj.share_pct : obj.pct);
      return Number.isFinite(Number(v)) ? Number(v) : 0;
    };
    const live5 = base ? base.live5 : (isLive !== false && (!r.last_5h || r.last_5h.live !== false));
    const live7 = base ? base.live7 : (isLive !== false && (!r.last_7d || r.last_7d.live !== false));
    return {
      live5, live7,
      pct5: base && base.pct5 ? base.pct5 : pick(r.last_5h, live5),
      pct7: base && base.pct7 ? base.pct7 : pick(r.last_7d, live7),
      prev5: base && base.prev5 ? base.prev5 : pick(r.prev_5h, live5),
      prev7: base && base.prev7 ? base.prev7 : pick(r.prev_7d, live7),
    };
  }

  function latestProjectSessionId(proj) {
    const list = (proj && proj.sessions) || [];
    let bestId = (proj && proj.latest_session_id) || "", bestTs = -1;
    for (const s of list) {
      if (!s || !s.conversation_id) continue;
      const ts = Number(s.last_updated_ts || 0) || (s.last_updated ? Date.parse(s.last_updated) / 1000 : 0) || 0;
      if (!bestId || ts >= bestTs) { bestTs = ts; bestId = s.conversation_id; }
    }
    return bestId;
  }

  function findProjectInBundle(b, projectId) {
    if (!b || !projectId) return null;
    const h = b.project_hierarchy || {};
    const otherArr = Array.isArray(h.other_projects) ? h.other_projects : (h.other_projects && typeof h.other_projects === "object" ? [h.other_projects] : []);
    for (const grp of [h.top_projects || [], otherArr, h.idle_projects || []]) {
      const hit = grp.find((p) => p && p.project_id === projectId);
      if (hit) return hit;
    }
    return null;
  }

  function kpiCardMarkup(opts) {
    const state = opts.state || "nominal";
    const headRight = opts.pill
      ? `<span class="va-pill" data-variant="status" data-state="${V9.escHtml(state)}">${V9.escHtml(opts.pill)}</span>`
      : `<span class="va-meta-inline v9-mono-num">${V9.escHtml(opts.badge || "")}</span>`;
    const track = opts.hasTrack
      ? `<div class="va-kpi-gauge-track"><div class="va-kpi-gauge-fill" style="inline-size:${Math.min(100, Math.max(0, Number(opts.trackPct || 0))).toFixed(1)}%"></div></div>`
      : "";
    const metaHtml = (opts.meta || []).map((m) => `<span>${V9.escHtml(m)}</span>`).join("");
    return `<div class="va-kpi-gauge-card" data-state="${V9.escHtml(state === "fault" ? "warn" : state)}"><div class="va-kpi-gauge-head"><span class="va-kpi-gauge-label">${V9.escHtml(opts.label)}</span>${headRight}</div><div class="va-kpi-gauge-val">${opts.valueHtml || V9.escHtml(opts.value)}</div>${track}<div class="va-kpi-gauge-stats">${metaHtml}</div></div>`;
  }

  function renderProjectKpis(b) {
    const grid = document.getElementById("v9KpiGrid");
    if (!grid || !b || !b.project_scope) return false;
    if (grid.classList) grid.classList.remove("is-two-up");
    const ps = b.project_scope, k = b.kpis || {}, p = b.period || {}, cb = ps.context_budget || {};
    const seam = Math.max(1, Number(cb.rollover_seam_steps || 700)), maxSteps = Math.max(0, Number(cb.max_session_steps || 0));
    const rawPct = (maxSteps / seam) * 100, clampedPct = Math.min(100, Math.max(0, Math.round(rawPct)));
    const budgetState = rawPct >= 95 ? "fault" : rawPct >= 75 ? "warn" : "nominal";
    const budgetPill = maxSteps > seam ? "OVER SEAM" : rawPct >= 75 ? "NEAR SEAM" : "NOMINAL";
    const totalSess = Number(ps.total_sessions || 0), activeSess = Number(ps.active_sessions_count || 0);
    const sharePct = Number(ps.share_of_workstation_pct || 0).toFixed(1);
    const staged = Number(ps.staged_count || 0), inWork = Number(ps.in_work_handoff_count || 0);
    const peak = k.peak_day || {}, actDays = Number(ps.active_days || k.active_days || 0);
    grid.innerHTML = [
      kpiCardMarkup({ label: "Project Throughput", value: `${V9.fmtNum(k.window_steps || 0)} steps`, badge: `${actDays}/${Number(p.total_days || 0)}d`, meta: [`${sharePct}% of workstation`, `Avg ${V9.fmtNum(k.avg_daily_steps || 0)}/d`, `Peak ${V9.escHtml(peak.date || "—")}`] }),
      kpiCardMarkup({ label: "Project Volume & Cost", value: V9.fmtNum(k.window_tokens || 0), badge: V9.fmtUsd(ps.window_cost_usd != null ? ps.window_cost_usd : (k.window_cost_usd || 0)), meta: [`${V9.fmtNum(ps.avg_tokens_per_session || 0)}/sess avg`, `${V9.fmtNum(k.total_subagents_spawned || 0)} subagents`, `${activeSess}/${totalSess} sess`] }),
      kpiCardMarkup({ label: "Session Context Budget", valueHtml: `${clampedPct}% <span class="va-meta-inline">${V9.fmtNum(maxSteps)} / ${seam} steps</span>`, state: budgetState, pill: budgetPill, hasTrack: true, trackPct: clampedPct, meta: [`Max ${(cb.top_session_id || "").slice(0, 8) || "none"}`, `${ps.running_count || 0} running`, `${ps.idle_count || 0} idle`] }),
      kpiCardMarkup({ label: "Handoff & Session Queue", value: `${staged} staged · ${inWork} active`, badge: `${ps.completed_count || 0} done`, meta: [`${activeSess}/${totalSess} active`, V9.formatActiveDaysText ? V9.formatActiveDaysText(actDays) : `${actDays} active ${actDays === 1 ? "day" : "days"}`, `${V9.fmtNum(ps.fleet_window_steps || 0)} fleet`] }),
    ].join("");
    return true;
  }

  function buildProjectSessionsChartOption(b, metric, t, fullW, helpers) {
    const pss = b && b.project_sessions_series;
    if (!pss || !(pss.keys || []).length) {
      return {
        backgroundColor: "transparent",
        graphic: { type: "text", left: "center", top: "middle", style: { text: "No session activity in this period", fill: t.muted, font: "12px sans-serif" } },
      };
    }
    const useCost = metric === "cost";
    const useTok = metric === "tokens";
    const unit = useCost ? "USD" : (useTok ? "tokens" : "steps");
    const keys = pss.keys || [];
    const labels = pss.labels || {};
    const colorMap = pss.colors || {};
    const rawLayers = useCost ? (pss.cost_layers || pss.token_layers || {}) : (useTok ? (pss.token_layers || {}) : (pss.layers || {}));
    const dates = pss.dates || [];
    const displayLabels = {}, colorsObj = {};
    keys.forEach((k, idx) => {
      const full = String(labels[k] || k);
      displayLabels[k] = full.length > 26 ? `${full.slice(0, 24)}..` : full;
      colorsObj[k] = k === "__other_sessions__" ? "#94A3B8" : V9.getSeriesColor(colorMap[k] !== undefined ? colorMap[k] : idx);
    });
    const binned = helpers.binSeriesForDisplay(dates, rawLayers, keys);
    const series = helpers.buildStackedSeriesList(keys, binned.layers, displayLabels, colorsObj, "");
    const opt = helpers.makeStackedBarOption(binned.dates, series, unit, t, fullW);
    opt.yUnit = `session_${unit}`;
    return opt;
  }

  function buildCaliperBar(row, sharePct, targetPct, metric, isLive, color, extraTip, scaleMax, SB) {
    const den = scaleMax > 0 ? scaleMax : 100;
    if (SB && SB.renderCaliperShareBar && (SB.resolveCaliperShares || row)) {
      const cal = resolveRowShares(row, metric, isLive, SB);
      return SB.renderCaliperShareBar({ sharePct, targetPct, last5hPct: cal.pct5, last7dPct: cal.pct7, prev5hPct: cal.prev5, prev7dPct: cal.prev7, live5h: cal.live5, live7d: cal.live7, color, extraTip, scaleMax });
    }
    const fillP = Math.min(100, Math.max(0, (Number(sharePct || 0) / den) * 100));
    return `<div class="v9-inline-share"><span class="va-inline-bar"><span class="va-inline-bar-fill" style="inline-size:${fillP.toFixed(1)}%;background:${esc(safeCol(color))}"></span></span><span class="v9-inline-pct">${Number(sharePct || 0).toFixed(1)}%</span></div>`;
  }

  function mountSortableTable(wrap, tableId, tbodyId, headHtml, rowsHtml, legendHtml = "", shareHdrHtml = "") {
    const TS = V9.TableSort;
    const existingTbl = wrap.querySelector && wrap.querySelector(`table[data-v9-table="${tableId}"]`);
    const existingBody = existingTbl && document.getElementById(tbodyId);
    const staleProjHead = tableId === "projects" && existingTbl && (!existingTbl.tHead || (existingTbl.tHead.querySelector && !existingTbl.tHead.querySelector(TS ? '[data-sort-table="projects"][data-sort-key="edits_file"]' : '[data-col="edits_file"]')));
    if (existingTbl && existingBody && !staleProjHead) {
      if (TS) TS.syncTheadSort(existingTbl.tHead, tableId);
      if (shareHdrHtml && existingTbl.tHead && existingTbl.tHead.querySelector) {
        const btn = existingTbl.tHead.querySelector(`[data-sort-table="${tableId}"][data-sort-key="share"]`);
        if (btn) {
          const ind = btn.querySelector && btn.querySelector(".v9-sort-ind");
          btn.innerHTML = `${shareHdrHtml}${(ind && ind.outerHTML) || SORT_IND_SVG}`;
        } else {
          const sh = existingTbl.tHead.querySelector('[data-col="share"], .v9-col-share-caliper');
          if (sh) sh.innerHTML = shareHdrHtml;
        }
      }
      const lgHost = wrap.querySelector && wrap.querySelector(".v9-table-legend-host");
      if (lgHost) lgHost.innerHTML = legendHtml || "";
      existingBody.innerHTML = rowsHtml;
      return existingTbl;
    }
    const extraHost = tableId === "sessions" ? '<div id="v9ProjModelBreakdownHost" class="v9-proj-breakdown-host"></div>' : "";
    wrap.innerHTML = `<div class="v9-table-legend-host">${legendHtml || ""}</div><div class="v9-table-scroll" tabindex="0" role="region" aria-label="Sortable table"><table class="v9-table booktabs" data-v9-table="${tableId}"><thead><tr>${headHtml}</tr></thead><tbody id="${tbodyId}">${rowsHtml}</tbody></table></div>${extraHost}`;
    return wrap.querySelector && wrap.querySelector(`table[data-v9-table="${tableId}"]`);
  }

  function renderTopProjectRow(entry, metric, isLive, SB, scaleMax) {
    const { p, origIdx, pid, pct, avgStepsTxt, actSess, totSess, ageLabel } = entry;
    const color = V9.getSeriesColor(p.color_slot != null ? p.color_slot : origIdx);
    const latestSid = latestProjectSessionId(p);
    const barHtml = buildCaliperBar(p, pct, p.target_pct, metric, isLive, color, `${avgStepsTxt}/d avg`, scaleMax, SB);
    const summaryLine = SB && SB.renderProjectSummaryLine ? SB.renderProjectSummaryLine(p, actSess, totSess, isLive, avgStepsTxt) : `${actSess}/${totSess} sess · ${avgStepsTxt}/d avg`;
    const pname = p.project_name || pid, escPid = V9.escHtml(pid), escName = V9.escHtml(pname), canWs = Boolean(latestSid || actSess > 0 || totSess > 0);
    const effCells = (V9.EfficiencyCard && V9.EfficiencyCard.renderProjectEfficiencyCells ? V9.EfficiencyCard.renderProjectEfficiencyCells(p) : "") || '<td data-col="clean" class="v9-col-secondary num">—</td><td data-col="edits_file" class="v9-col-secondary num">—</td>';
    return `<tr class="v9-row-click v9-row-compact" data-proj-row="${escPid}" data-series-name="${escName}">
        <td><div class="v9-tbl-name-wrap"><span class="v9-swatch-dot" style="background:${esc(safeCol(color))}"></span><span class="v9-cell-main v9-tbl-name-txt" title="${V9.escHtml(`${pname} · ${summaryLine}`)}">${escName}</span></div></td>
        <td class="num v9-mono-num">${V9.escHtml(ageLabel)}</td>
        <td class="v9-col-secondary num">${actSess} / ${totSess}</td>
        <td class="v9-bar-cell v9-col-share-caliper">${barHtml}</td>
        <td class="num v9-mono-num" title="${V9.escHtml(`${avgStepsTxt}/d avg`)}">${V9.fmtNum(p.window_steps || 0)}</td>
        <td class="v9-col-secondary num">${V9.fmtNum(p.window_tokens || 0)}</td>
        <td data-col="cost" class="num v9-mono-num">${V9.fmtUsd(p.window_cost_usd || 0)}</td>${effCells}
        <td class="v9-col-actions-sticky"><div class="v9-proj-act-grp"><button type="button" class="v9-proj-act-btn" data-proj-scope-id="${escPid}" aria-label="Scope Analytics to ${escName}" title="Filter Analytics to this project"><svg width="13" height="13" aria-hidden="true"><use href="#fa-chart-line"></use></svg></button><button type="button" class="v9-proj-act-btn" data-proj-ws-id="${escPid}" aria-label="Open ${escName} in Workspace" title="Open project in Workspace"${canWs ? "" : " disabled"}><svg width="13" height="13" aria-hidden="true"><use href="#fa-folder-open"></use></svg></button></div></td>
      </tr>`;
  }

  /** Update heading text without stripping the cadence badge span inside titleEl. */
  function setProjHeading(titleEl, baseLabel, b) {
    if (!titleEl) return;
    const lblEl = document.getElementById("v9ProjPlotLabel");
    if (lblEl && (typeof titleEl.contains === "function" ? titleEl.contains(lblEl) : true)) lblEl.textContent = baseLabel;
    else titleEl.textContent = `${baseLabel} (Daily)`;
    if (b) V9.Analytics?.syncCadenceTags?.(b);
  }

  /** Recompute YTD-trimmed bundle and sync cadence tags after sorting a project table. */
  function resortProjTable(fallbackBundle, renderFn, actions) {
    const raw = (V9.state && V9.state.bundle) || fallbackBundle;
    const curB = V9.Analytics?.applyYtdTrim ? V9.Analytics.applyYtdTrim(raw) : raw;
    renderFn(curB, actions);
    V9.Analytics?.syncCadenceTags?.(curB);
  }

  function renderTopProjectsTable(b, actions) {
    const wrap = document.getElementById("v9ProjTableWrap"), foot = document.getElementById("v9ProjFoot");
    const titleEl = document.getElementById("v9ProjPlotTitle"), subEl = document.getElementById("v9ProjPlotSub");
    if (!wrap || !b) return;
    const metric = V9.state.metric || "steps", isLive = b.live !== false && (!b.period || b.period.live !== false), h = b.project_hierarchy || {};
    const active = [...(h.top_projects || [])].filter((p) => p && !p.is_rollup);
    const otherCnt = (h.other_projects && !Array.isArray(h.other_projects) ? Number(h.other_projects.projects_count || 0) : 0);
    const idle = Array.isArray(h.idle_projects) ? h.idle_projects : [];
    setProjHeading(titleEl, "Top Projects", b);
    if (subEl) subEl.textContent = `${h.active_projects_count || active.length} active · ${h.idle_projects_count || idle.length} idle`;
    if (!active.length) {
      wrap.innerHTML = `<div class="v9-empty">No project activity recorded in this time window.</div>`;
      if (foot) foot.textContent = "";
      return;
    }
    const TS = V9.TableSort, SB = V9.SparkBars, nowRef = Date.now() / 1000;
    const dates = h.dates || (b.velocity_series && b.velocity_series.dates) || [], stepH = h.step_hours || (b.velocity_series && b.velocity_series.step_hours) || 1;
    const sumActive = active.reduce((acc, p) => acc + Number((metric === "cost" ? p.window_cost_usd : (metric === "tokens" ? p.window_tokens : p.window_steps)) || 0), 0);
    const kpiTot = b.kpis ? Number((metric === "cost" ? b.kpis.window_cost_usd : (metric === "tokens" ? b.kpis.window_tokens : b.kpis.window_steps)) || 0) : 0;
    const fleetDenom = Math.max(sumActive, kpiTot) || 1;
    const enriched = active.map((p, origIdx) => {
      const pid = p.project_id || "", metricVal = Number((metric === "cost" ? p.window_cost_usd : (metric === "tokens" ? p.window_tokens : p.window_steps)) || 0);
      const pct = (metric === "steps" && p.share_pct != null) ? Number(p.share_pct) : Number(((metricVal / fleetDenom) * 100).toFixed(1));
      const pm = SB ? SB.computeProjectMetrics(p, "steps", dates, stepH) : null;
      const avgD = p.avg_daily_steps != null ? Number(p.avg_daily_steps) : (pm ? pm.avg : Number(p.window_steps || 0) / Math.max(1, Number(p.active_days || 1)));
      const avgStepsTxt = avgD > 0 && avgD < 10 ? avgD.toFixed(1) : V9.fmtNum(avgD);
      const actSess = Number(p.active_sessions_count != null ? p.active_sessions_count : (p.sessions || []).length);
      const totSess = Number(p.total_sessions || (p.sessions || []).length || actSess);
      return { p, origIdx, pid, pct, metricVal, avgStepsTxt, actSess, totSess, ageTs: TS ? TS.recencyEpoch(p, nowRef) : Number(p.last_updated_ts || 0), ageLabel: TS ? TS.getAgeLabel(p) : (p.relative_age || "recent") };
    });
    const sorted = TS ? TS.sortItems(enriched, "projects", {
      name: { type: "text", get: (e) => e.p.project_name || e.pid }, age: (e) => e.ageTs, sessions: (e) => e.actSess,
      share: (e) => e.pct * 1e6 + e.metricVal, steps: (e) => Number(e.p.window_steps || 0), tokens: (e) => Number(e.p.window_tokens || 0), cost: (e) => Number(e.p.window_cost_usd || 0),
      clean: (e) => (e.p.first_pass_clean_pct != null ? Number(e.p.first_pass_clean_pct) : -1), edits_file: (e) => (e.p.edits_per_file != null ? Number(e.p.edits_per_file) : -1),
    }) : enriched;
    const topRows = sorted.slice(0, 14);
    const scaleMax = computeScaleMax(topRows.map((e) => {
      const cal = resolveRowShares(e.p, metric, isLive, SB);
      return { sharePct: e.pct, targetPct: e.p.target_pct, last5hPct: cal.pct5, last7dPct: cal.pct7, prev5hPct: cal.prev5, prev7dPct: cal.prev7 };
    }));
    const rowsHtml = topRows.map((entry) => renderTopProjectRow(entry, metric, isLive, SB, scaleMax)).join("");
    const projTh = (k, lbl, cls) => (TS ? TS.thHtml("projects", k, lbl, { cls }).replace("<th ", `<th data-col="${k}" `) : `<th data-col="${k}" class="${cls}">${lbl}</th>`);
    const tailTh = `${projTh("cost", "Est. $", "num")}${projTh("clean", "Clean %", "v9-col-secondary num")}${projTh("edits_file", "Edits/File", "v9-col-secondary num")}`;
    const th = TS
      ? `${TS.thHtml("projects", "name", "Project", { type: "text" })}${TS.thHtml("projects", "age", "Age", { cls: "num" })}${TS.thHtml("projects", "sessions", "Sessions", { cls: "v9-col-secondary num" })}${shareThHtml(TS, "projects", "Share · 5h/7d", scaleMax)}${TS.thHtml("projects", "steps", "Steps", { cls: "num" })}${TS.thHtml("projects", "tokens", "Tokens", { cls: "v9-col-secondary num" })}${tailTh}<th scope="col" class="v9-col-actions-sticky">Actions</th>`
      : `<th>Project</th><th class="num">Age</th><th class="v9-col-secondary num">Sessions</th>${shareThHtml(null, "projects", "Share · 5h/7d", scaleMax)}<th class="num">Steps</th><th class="v9-col-secondary num">Tokens</th>${tailTh}<th scope="col" class="v9-col-actions-sticky">Actions</th>`;
    const legendHtml = SB && SB.renderTableLegend ? SB.renderTableLegend("projects", metric, { bundle: b }) : "";
    const tblEl = mountSortableTable(wrap, "projects", "v9ProjTableBody", th, rowsHtml, legendHtml, shareBtnInnerHtml("Share · 5h/7d", scaleMax));
    if (foot) {
      const hiddenNotes = [];
      if (otherCnt > 0) hiddenNotes.push(`${otherCnt} smaller project${otherCnt === 1 ? "" : "s"} rolled up`);
      if (idle.length > 0) hiddenNotes.push(`${idle.length} idle`);
      foot.textContent = hiddenNotes.length
        ? `${hiddenNotes.join(" · ")} (all accessible via [Menu]); hover any row to highlight stack or filter Analytics / open Workspace.`
        : "Hover a row to highlight its stack; use Actions to filter Analytics or jump straight to its latest session in Workspace.";
    }
    bindTopProjectTableEvents(wrap, actions);
    if (TS && tblEl) TS.bindSortHeaders(tblEl, "projects", () => resortProjTable(b, renderTopProjectsTable, actions), () => topRows.length);
  }

  function bindTopProjectTableEvents(wrap, actions) {
    projActionMap.set(wrap, actions || {});
    wrap.querySelectorAll("tr[data-proj-row]").forEach((tr) => {
      const seriesName = tr.getAttribute("data-series-name") || "";
      tr.addEventListener("mouseenter", () => V9.Charts && V9.Charts.highlightSeries("v9ProjectChart", seriesName, true));
      tr.addEventListener("mouseleave", () => V9.Charts && V9.Charts.highlightSeries("v9ProjectChart", seriesName, false));
    });
    if (projBoundWraps.has(wrap) || !wrap.addEventListener) return;
    projBoundWraps.add(wrap);
    wrap.addEventListener("click", (ev) => {
      const act = projActionMap.get(wrap) || {};
      const tgt = ev.target;
      const scopeBtn = tgt && tgt.closest ? tgt.closest("[data-proj-scope-id]") : null;
      if (scopeBtn && wrap.contains(scopeBtn)) {
        ev.stopPropagation();
        const pid = scopeBtn.getAttribute("data-proj-scope-id");
        const fn = act.openProjectAnalytics || act.onSelectProject;
        if (pid && fn) fn(pid);
        return;
      }
      const wsBtn = tgt && tgt.closest ? tgt.closest("[data-proj-ws-id]") : null;
      if (wsBtn && wrap.contains(wsBtn)) {
        ev.stopPropagation();
        if (wsBtn.disabled) return;
        const pid = wsBtn.getAttribute("data-proj-ws-id");
        const fn = act.openProjectWorkspace || act.onOpenWorkspace;
        if (pid && fn) fn(pid);
        return;
      }
      if (tgt && tgt.closest && tgt.closest("thead, [data-sort-table], button, a")) return;
      const row = tgt && tgt.closest ? tgt.closest("tr[data-proj-row]") : null;
      if (row && wrap.contains(row)) {
        const pid = row.getAttribute("data-proj-row");
        const fn = act.openProjectAnalytics || act.onSelectProject;
        if (pid && fn) fn(pid);
      }
    });
  }

  function renderSessionTableRow(entry, labelMap, SB, sData, metric) {
    const { s, origIdx, cid, shortId, steps, pct, tokens, costUsd, ageLabel, sm } = entry;
    const slot = (s.color_slot != null && s.color_slot >= 0) ? s.color_slot : ((s.shade_idx != null && s.shade_idx >= 0) ? s.shade_idx : origIdx);
    const color = (s.color_slot === -1 || steps <= 0) ? "#94A3B8" : V9.getSeriesColor(slot);
    const rawLegend = String(labelMap[cid] || "");
    const seriesName = rawLegend ? (rawLegend.length > 26 ? `${rawLegend.slice(0, 24)}..` : rawLegend) : "";
    const tone = s.is_running ? "run" : "idle";
    const barHtml = SB && sm && sData
      ? SB.renderSessionCaretBar(sm, sData.scaleMax, sData.avgActive, metric, color)
      : `<div class="v9-inline-share"><span class="va-inline-bar"><span class="va-inline-bar-fill" style="inline-size:${Math.min(100, pct).toFixed(1)}%;background:${esc(safeCol(color))}"></span></span><span class="v9-inline-pct">${pct.toFixed(1)}%</span></div>`;
    return `<tr class="v9-row-click v9-row-compact" data-sess-row="${V9.escHtml(cid)}" data-series-name="${V9.escHtml(seriesName)}">
        <td><div class="v9-tbl-name-wrap"><span class="v9-swatch-dot" style="background:${esc(safeCol(color))}"></span><span class="v9-cell-main v9-tbl-name-txt" title="${V9.escHtml(`${s.title || shortId} · ${shortId} · ${s.status || "IDLE"}`)}">${V9.escHtml(s.title || shortId)}</span></div></td>
        <td class="num v9-mono-num">${V9.escHtml(ageLabel)}</td>
        <td class="v9-col-secondary"><span class="v9-status-tag" data-tone="${tone}">${V9.escHtml(s.status || "IDLE")}</span></td>
        <td class="v9-bar-cell v9-col-share-caliper">${barHtml}</td>
        <td class="num">${V9.fmtNum(steps)}</td>
        <td class="v9-col-secondary num">${V9.fmtNum(tokens)}</td>
        <td class="num v9-mono-num">${V9.fmtUsd(costUsd)}</td>
        <td class="num"><button type="button" class="v9-tbl-btn is-primary" data-open-sess="${V9.escHtml(cid)}"><span>Open</span><svg width="10" height="10" viewBox="0 0 16 16" fill="none" aria-hidden="true"><path d="M3.5 8H12.5M9 4.5L12.5 8L9 11.5" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"/></svg></button></td>
      </tr>`;
  }

  function bindSessionTableRows(wrap, actions) {
    wrap.querySelectorAll("tr[data-sess-row]").forEach((tr) => {
      const seriesName = tr.getAttribute("data-series-name") || "";
      if (seriesName) {
        tr.addEventListener("mouseenter", () => V9.Charts && V9.Charts.highlightSeries("v9ProjectChart", seriesName, true));
        tr.addEventListener("mouseleave", () => V9.Charts && V9.Charts.highlightSeries("v9ProjectChart", seriesName, false));
      }
      tr.addEventListener("click", () => {
        const cid = tr.getAttribute("data-sess-row");
        if (cid && actions && actions.openSessionWorkspace) actions.openSessionWorkspace(cid);
      });
    });
  }

  function renderProjectModelBreakdown(host, b, actions) {
    if (!host) return;
    const raw = Array.isArray(b.model_breakdown) ? b.model_breakdown : (Array.isArray(b.project_scope && b.project_scope.model_breakdown) ? b.project_scope.model_breakdown : []);
    if (!raw.length) { host.innerHTML = ""; return; }
    const TS = V9.TableSort, SB = V9.SparkBars, metric = V9.state.metric || "steps";
    const isLive = b.live !== false && (!b.period || b.period.live !== false);
    const enriched = raw.map((r, origIdx) => {
      const steps = Number(r.steps != null ? r.steps : (r.actual_calls || 0));
      const tokens = Number(r.tokens != null ? r.tokens : (r.est_tokens || 0));
      const costUsd = Number(r.cost_usd != null ? r.cost_usd : (Number(r.cost_micros || 0) / 1e6));
      const sharePct = metric === "cost" ? Number(r.cost_pct || 0) : (metric === "tokens" ? Number(r.tokens_pct || 0) : Number(r.steps_pct != null ? r.steps_pct : (r.share_pct || 0)));
      const metricVal = metric === "cost" ? costUsd : (metric === "tokens" ? tokens : steps);
      return { r, origIdx, steps, tokens, costUsd, sharePct, metricVal };
    });
    const sorted = TS ? TS.sortItems(enriched, "model_breakdown", {
      name: { type: "text", get: (e) => e.r.label || e.r.model_key || "" },
      share: (e) => e.sharePct * 1e6 + e.metricVal, steps: (e) => e.steps, tokens: (e) => e.tokens, cost: (e) => e.costUsd,
    }) : enriched;
    const scaleMax = computeScaleMax(sorted.map((e) => {
      const cal = resolveRowShares(e.r, metric, isLive, SB);
      return { sharePct: e.sharePct, targetPct: e.r.target_pct, last5hPct: cal.pct5, last7dPct: cal.pct7, prev5hPct: cal.prev5, prev7dPct: cal.prev7 };
    }));
    const rowsHtml = sorted.map((e) => {
      const r = e.r, col = (V9.getModelColor && V9.getModelColor(r, r.vendor_family || r.pool_key || r.pool, r.is_deprecated)) || V9.getSeriesColor(e.origIdx);
      const barHtml = buildCaliperBar(r, e.sharePct, null, metric, isLive, col, "", scaleMax, SB);
      const pk = String(r.pool_key || r.pool || "google").toLowerCase().includes("partner") ? "partner" : "google";
      return `<tr class="v9-row-compact">
        <td><div class="v9-tbl-name-wrap"><span class="v9-swatch-dot" style="background:${esc(safeCol(col))}"></span><span class="v9-cell-main">${V9.escHtml(r.label || r.short_label || r.model_key)}</span><span class="v9-model-tag" data-pool="${pk}">${V9.escHtml(pk === "partner" ? "Partner" : "Google")}</span></div></td>
        <td class="v9-bar-cell v9-col-share-caliper">${barHtml}</td>
        <td class="num">${V9.fmtNum(e.steps)}</td><td class="num">${V9.fmtNum(e.tokens)}</td><td class="num v9-mono-num">${V9.fmtUsd(e.costUsd)}</td>
      </tr>`;
    }).join("");
    const th = TS
      ? `${TS.thHtml("model_breakdown", "name", "Model", { type: "text" })}${shareThHtml(TS, "model_breakdown", "Share · 5h/7d", scaleMax)}${TS.thHtml("model_breakdown", "steps", "Steps", { cls: "num" })}${TS.thHtml("model_breakdown", "tokens", "Tokens", { cls: "num" })}${TS.thHtml("model_breakdown", "cost", "$ Cost", { cls: "num" })}`
      : `<th>Model</th>${shareThHtml(null, "model_breakdown", "Share · 5h/7d", scaleMax)}<th class="num">Steps</th><th class="num">Tokens</th><th class="num">$ Cost</th>`;
    const lg = SB && SB.renderTableLegend ? SB.renderTableLegend("model_breakdown", metric, { bundle: b }) : "";
    host.innerHTML = `<div class="v9-proj-breakdown-hdr"><span class="v9-card-title">Project Model Breakdown</span><span class="v9-card-sub">${sorted.length} model${sorted.length === 1 ? "" : "s"}</span></div><div class="v9-table-legend-host">${lg}</div><div class="v9-table-scroll" tabindex="0" role="region" aria-label="Project model breakdown"><table class="v9-table booktabs" data-v9-table="model_breakdown"><thead><tr>${th}</tr></thead><tbody id="v9ProjModelBreakdownBody">${rowsHtml}</tbody></table></div>`;
    const bdTbl = host.querySelector && host.querySelector('table[data-v9-table="model_breakdown"]');
    if (TS && bdTbl) TS.bindSortHeaders(bdTbl, "model_breakdown", () => resortProjTable(b, (curB) => renderProjectModelBreakdown(host, curB, actions), actions), () => sorted.length);
  }

  function renderProjectSessionsCard(b, actions) {
    const wrap = document.getElementById("v9ProjTableWrap"), foot = document.getElementById("v9ProjFoot");
    const titleEl = document.getElementById("v9ProjPlotTitle"), subEl = document.getElementById("v9ProjPlotSub");
    if (!wrap || !b || !b.project_scope) return;
    const metric = V9.state.metric || "steps", ps = b.project_scope, pss = b.project_sessions_series || {}, proj = findProjectInBundle(b, ps.project_id);
    const sessions = (pss.sessions && pss.sessions.length ? pss.sessions : (proj && proj.sessions) || []), labelMap = pss.labels || {};
    setProjHeading(titleEl, "Project Sessions", b);
    const actCount = ps.active_sessions_count != null ? ps.active_sessions_count : sessions.length;
    const totCount = ps.total_sessions != null ? ps.total_sessions : sessions.length;
    if (subEl) subEl.textContent = `${actCount} active · ${totCount} total`;
    if (!sessions.length) {
      wrap.innerHTML = `<div class="v9-empty">No active sessions found for ${V9.escHtml(ps.project_name || "this project")} in the current window.</div><div id="v9ProjModelBreakdownHost" class="v9-proj-breakdown-host"></div>`;
      renderProjectModelBreakdown(document.getElementById("v9ProjModelBreakdownHost") || (wrap.querySelector && wrap.querySelector("#v9ProjModelBreakdownHost")), b, actions);
      if (foot) foot.textContent = "";
      return;
    }
    const TS = V9.TableSort, SB = V9.SparkBars, nowRef = Date.now() / 1000;
    const maxShareSteps = sessions.reduce((acc, s) => acc + Number(s.window_steps != null ? s.window_steps : (s.step_count || 0)), 0) || 1;
    const sData = SB ? SB.computeSessionRows(sessions, metric, pss) : null;
    const enriched = sessions.map((s, origIdx) => {
      const cid = s.conversation_id || "", shortId = s.short_id || cid.slice(0, 8);
      const steps = Number(s.window_steps != null ? s.window_steps : (s.step_count || 0));
      return {
        s, origIdx, cid, shortId, steps, sm: sData ? sData.items[origIdx] : null,
        pct: Number(s.share_pct != null ? s.share_pct : (steps / maxShareSteps) * 100),
        tokens: Number(s.window_tokens != null ? s.window_tokens : (s.tokens || 0)), costUsd: Number(s.window_cost_usd || 0),
        ageTs: TS ? TS.recencyEpoch(s, nowRef) : Number(s.last_updated_ts || 0),
        ageLabel: TS ? TS.getAgeLabel(s) : (s.relative_age || "recent"), rank: TS ? TS.statusRank(s) : (s.is_running ? 4 : 3),
      };
    });
    const sorted = TS ? TS.sortItems(enriched, "sessions", {
      name: { type: "text", get: (e) => e.s.title || e.shortId }, age: (e) => e.ageTs, status: (e) => e.rank,
      share: (e) => (e.sm ? (metric === "steps" ? e.sm.stepCount : e.sm.val) : e.pct * 1e9 + e.steps),
      steps: (e) => e.steps, tokens: (e) => e.tokens, cost: (e) => e.costUsd,
    }) : enriched;
    const rowsHtml = sorted.map((entry) => renderSessionTableRow(entry, labelMap, SB, sData, metric)).join("");
    const shareColLbl = metric === "steps" ? "Context / Seam" : "Burn / Avg";
    const th = TS
      ? `${TS.thHtml("sessions", "name", "Session", { type: "text" })}${TS.thHtml("sessions", "age", "Age", { cls: "num" })}${TS.thHtml("sessions", "status", "Status", { cls: "v9-col-secondary" })}${TS.thHtml("sessions", "share", shareColLbl, { cls: "v9-col-share-caliper" })}${TS.thHtml("sessions", "steps", "Steps", { cls: "num" })}${TS.thHtml("sessions", "tokens", "Tokens", { cls: "v9-col-secondary num" })}${TS.thHtml("sessions", "cost", "Est. $", { cls: "num" })}<th scope="col" class="num">Workspace</th>`
      : `<th>Session</th><th class="num">Age</th><th class="v9-col-secondary">Status</th><th class="v9-col-share-caliper">${shareColLbl}</th><th class="num">Steps</th><th class="v9-col-secondary num">Tokens</th><th class="num">Est. $</th><th class="num">Workspace</th>`;
    const legendHtml = SB && SB.renderTableLegend ? SB.renderTableLegend("sessions", metric, { bundle: b }) : "";
    const tblEl = mountSortableTable(wrap, "sessions", "v9ProjSessionTableBody", th, rowsHtml, legendHtml, `<span class="v9-th-lbl">${V9.escHtml(shareColLbl)}</span>`);
    const bdHost = (wrap.querySelector && wrap.querySelector("#v9ProjModelBreakdownHost")) || document.getElementById("v9ProjModelBreakdownHost");
    renderProjectModelBreakdown(bdHost, b, actions);
    if (foot) foot.textContent = "Click any session row or Open to inspect its deliverables, Markdown docs, and captures in Workspace.";
    bindSessionTableRows(wrap, actions);
    if (TS && tblEl) TS.bindSortHeaders(tblEl, "sessions", () => resortProjTable(b, renderProjectSessionsCard, actions), () => sorted.length);
  }

  function renderProjectHealthDrawer(b) {
    const ps = b && b.project_scope;
    const titleEl = document.getElementById("v9HealthDrawerTitle");
    const summaryEl = document.getElementById("v9HealthSummary");
    const bodyEl = document.getElementById("v9HealthBody");
    if (!ps || !bodyEl) return false;
    const mh = ps.code_health || {};
    const wire = b.wire_telemetry || {};
    if (titleEl) titleEl.textContent = "Project Code Health & Modular Hygiene";
    if (!mh.available) {
      if (summaryEl) summaryEl.textContent = "Workspace path unavailable";
      bodyEl.innerHTML = `<div class="v9-empty">No local workspace directory mapped for ${V9.escHtml(ps.project_name || "this project")}.</div>`;
      return true;
    }
    const mods = mh.modules || [];
    const target = mh.target_lines || 500;
    const ceiling = mh.ceiling_lines || 650;
    if (summaryEl) summaryEl.textContent = `${mh.compliant_500 || 0}/${mh.total_modules || 0} <= ${target}L · ${mh.violations_over_650 || 0} > ${ceiling}L`;
    const rows = mods.slice(0, 14).map((m) => `<tr>
      <td><span class="v9-wrap-anywhere">${V9.escHtml(m.name)}</span></td>
      <td class="num">${V9.fmtNum(m.lines || 0)}</td>
      <td><span class="v9-status-tag" data-tone="${m.status === "compliant" ? "idle" : "warn"}">${V9.escHtml(m.status || "compliant")}</span></td>
    </tr>`).join("");
    bodyEl.innerHTML = `<div class="v9-health-strip">
      <span><strong>Workspace</strong> ${V9.escHtml(mh.workspace_path || ps.workspace_path || "—")}</span>
      <span><strong>Modules</strong> ${mh.total_modules || 0} (${V9.fmtNum(mh.total_lines || 0)}L)</span>
      <span><strong>&lt;= ${target}L</strong> ${mh.compliant_500 || 0}</span>
      <span><strong>${target + 1}-${ceiling}L Warn</strong> ${mh.warning_501_650 || 0}</span>
      <span><strong>&gt; ${ceiling}L Over</strong> ${mh.violations_over_650 || 0}</span>
      <span><strong>Wire Max</strong> ${wire.max_kb || 0} KB / ${wire.ceiling_kb || 20} KB</span>
    </div>
    ${rows ? `<div class="va-table-wrap v9-table-scroll"><table class="v9-table booktabs"><thead><tr><th>Module</th><th class="num">Lines</th><th>Budget</th></tr></thead><tbody>${rows}</tbody></table></div>` : ""}`;
    return true;
  }

  function renderProjectsOrSessionsCard(b, actions) {
    if (b && b.project_scope) renderProjectSessionsCard(b, actions);
    else renderTopProjectsTable(b, actions);
  }

  V9.ProjectView = {
    latestProjectSessionId, findProjectInBundle, renderProjectKpis, buildProjectSessionsChartOption,
    renderTopProjectsTable, renderProjectSessionsCard, renderProjectHealthDrawer, renderProjectsOrSessionsCard,
  };
})();
