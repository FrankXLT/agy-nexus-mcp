/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 — Single-Line Model & Subagent Workload Tables, Collapsible Deprecated Rollup & Compact Badges */
(() => {
  const V9 = (window.AgyV9 = window.AgyV9 || {});
  const ESC_MAP = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" };
  const esc = (s) => (V9.escHtml ? V9.escHtml(s) : String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ESC_MAP[c]));
  const safeCol = (c) => (typeof c === "string" && /^(#[0-9a-fA-F]{3,8}|var\(--[a-zA-Z0-9_-]+\)|rgba?\([0-9.,\s%]+\))$/.test(c.trim()) ? c.trim() : "var(--accent)");
  const fmtNum = (n) => (V9.fmtNum ? V9.fmtNum(n) : String(Math.round(Number(n || 0))));
  const colAt = (i, m) => {
    const isDep = m ? (m.is_deprecated ?? m.is_sunset ?? m.deprecated ?? m.is_retired) : false;
    if (m && typeof V9.getModelColor === "function") return V9.getModelColor(m, m.vendor_family || m.pool_key || m.pool, isDep);
    if (isDep) return V9.cssVar ? V9.cssVar("--v9-sunset-muted", "#64748B") : "#64748B";
    return V9.getSeriesColor ? V9.getSeriesColor(i) : "#2563EB";
  };
  const fmtPool = (p) => { const s = String(p || "").trim(); return /^partner\b/i.test(s) ? "Partner" : (/^google\b/i.test(s) ? "Google" : (/^(?:api\b|gemini_api|direct_api|metered_api)/i.test(s) ? "API" : s)); };
  const REGISTERED_ROLES = new Set([
    "flash-scout", "argon-architect", "flash-surgeon", "hydrogen-surgeon", "neon-surgeon",
    "argon-surgeon", "flash-auditor", "argon-sentinel", "carbon-sentinel", "claude-specialist", "claude-sentinel", "pool-failover",
  ]);
  const isRegisteredRole = (item) => (item && item.is_registered !== undefined ? Boolean(item.is_registered) : REGISTERED_ROLES.has(String((item && item.role) || "").trim().toLowerCase()));

  function sumLayerTokens(modelSeries, modelKey, fallback) {
    const arr = modelSeries && modelSeries.token_layers && modelSeries.token_layers[modelKey];
    return Array.isArray(arr) && arr.length ? arr.reduce((acc, v) => acc + Number(v || 0), 0) : Number(fallback || 0);
  }

  const SORT_IND_SVG = '<svg class="v9-sort-ind" width="10" height="10" viewBox="0 0 12 12" fill="none" aria-hidden="true"><path class="v9-sort-up" d="M3 4.8L6 2L9 4.8" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/><path class="v9-sort-dn" d="M3 7.2L6 10L9 7.2" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/></svg>';

  const computeScaleMax = (items) => {
    if (typeof V9.computeTableScaleMax === "function") return V9.computeTableScaleMax(items);
    if (V9.CaliperBars && typeof V9.CaliperBars.computeTableScaleMax === "function") return V9.CaliperBars.computeTableScaleMax(items);
    let mx = 0;
    (items || []).forEach((r) => {
      if (!r) return;
      if (r.collapsed === true || r.is_collapsed === true) return;
      const isDepGroup = Boolean(r.isDeprecatedGroup || r.is_deprecated_group || r.isDeprecatedSummary || r.is_deprecated_summary || r.deprecatedSummary);
      if (isDepGroup && r.expanded !== true && r.is_expanded !== true && r.collapsed !== false) return;
      [r.sharePct, r.targetPct, r.last5hPct, r.last7dPct, r.prev5hPct, r.prev7dPct].forEach((v) => {
        const n = Number(v);
        if (Number.isFinite(n) && n > mx) mx = n;
      });
    });
    return mx <= 50 ? 50 : (mx <= 75 ? 75 : 100);
  };

  function shareBtnInnerHtml(baseLabel, scaleMax) {
    const fmtHdr = V9.formatShareHeaderHtml || ((lbl, sm) => {
      const rawLabel = String(lbl == null ? "" : lbl);
      const s = Number(sm);
      if (Number.isFinite(s) && s > 0 && s < 100) {
        const compactLabel = rawLabel.replace(/\s*(?:\u00b7|\u2022|\|)?\s*5h\s*\/\s*7d\s*$/i, "").trim() || rawLabel;
        return `<span class="v9-th-lbl">${esc(compactLabel)}</span> <span class="v9-th-scale">\u00b7 0\u2013${Math.round(s)}%</span>`;
      }
      return `<span class="v9-th-lbl">${esc(rawLabel)}</span>`;
    });
    const raw = String(fmtHdr(baseLabel, scaleMax) || "");
    if (raw.includes("v9-th-lbl")) return raw;
    const escLbl = esc(baseLabel);
    if (raw.startsWith(baseLabel)) return `<span class="v9-th-lbl">${escLbl}</span>${raw.slice(baseLabel.length)}`;
    if (raw.startsWith(escLbl)) return `<span class="v9-th-lbl">${escLbl}</span>${raw.slice(escLbl.length)}`;
    return `<span class="v9-th-lbl">${escLbl}</span>`;
  }

  function resolveRowShares(row, metric, isLive, SB) {
    const opM = metric === "tokens" ? "tokens" : "steps";
    const pk = opM === "tokens" ? "tokens_pct" : "steps_pct";
    const base = SB && SB.resolveCaliperShares ? SB.resolveCaliperShares(row, opM, isLive) : null;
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

  function buildBarHtml(opts, entry, SB) {
    if (SB && SB.renderCaliperShareBar && SB.resolveCaliperShares && opts.row) {
      const c = resolveRowShares(opts.row, opts.metric, opts.isLive, SB);
      return SB.renderCaliperShareBar({
        sharePct: opts.sharePct, targetPct: opts.targetPct,
        last5hPct: c.pct5, last7dPct: c.pct7, prev5hPct: c.prev5, prev7dPct: c.prev7,
        live5h: c.live5, live7d: c.live7, color: opts.color,
        extraTip: opts.extraTip, spanTag: opts.spanTag, scaleMax: opts.scaleMax,
      });
    }
    if (opts.isModel && entry && SB && SB.renderModelCaretBar) return SB.renderModelCaretBar(entry, opts.color, opts.metric, opts.isLive, { spanTag: opts.spanTag, scaleMax: opts.scaleMax });
    const pct = Number(opts.sharePct || 0), den = opts.scaleMax > 0 ? Number(opts.scaleMax) : 100;
    const fillP = Math.min(100, Math.max(0, (pct / den) * 100));
    const tgtP = opts.targetPct != null ? Math.min(100, Math.max(0, (Number(opts.targetPct || 0) / den) * 100)) : null;
    const pin = tgtP != null ? `<span class="va-inline-bar-pin" style="inset-inline-start:${tgtP.toFixed(1)}%"></span>` : "";
    return `<span class="v9-inline-share"><span class="va-inline-bar" role="img" aria-label="${pct.toFixed(1)}% share"><span class="va-inline-bar-fill" style="inline-size:${fillP.toFixed(1)}%;background:${esc(safeCol(opts.color))}"></span>${pin}</span><span class="v9-inline-pct">${pct.toFixed(1)}%</span></span>`;
  }

  function thCol(tableId, colKey, label, colAttr, opts) {
    const out = V9.TableSort.thHtml(tableId, colKey, label, opts).replace("<th ", `<th data-col="${esc(colAttr)}" `);
    if (colKey === "share" && opts && opts.scaleMax != null) {
      return out.replace(/<span class="v9-th-lbl">[\s\S]*?<\/span>/, shareBtnInnerHtml(label, opts.scaleMax));
    }
    return out;
  }

  function ensureScrollRegion(table, ariaLabel) {
    const wrap = table && (table.closest?.(".v9-table-scroll, .va-table-wrap") || table.parentElement);
    if (!wrap || wrap === table || typeof wrap.setAttribute !== "function") return;
    if (!wrap.getAttribute?.("role")) wrap.setAttribute("role", "region");
    if (wrap.getAttribute?.("tabindex") == null) wrap.setAttribute("tabindex", "0");
    if (!wrap.getAttribute?.("aria-label")) wrap.setAttribute("aria-label", ariaLabel);
  }

  function ensureWorkloadHead(table, tableId, thHtmlStr, spanTag, shareIdx = 1, shareLabel = "", scaleMax = 100) {
    const thead = table && table.tHead;
    if (!thead || !V9.TableSort) return;
    const prevSpan = thead.dataset ? thead.dataset.v9SpanTag : undefined;
    const hasSort = thead.querySelector && thead.querySelector(`[data-sort-table="${tableId}"]`);
    const hasStaleCost = Boolean(thead.querySelector?.('[data-col="cost"], [data-col="rate"]'));
    const missingSubLayout = tableId === "subagents" && thead.querySelector && (!thead.querySelector('[data-col="steps_per_run"]') || !thead.querySelector('[data-col="efficiency"]'));
    if (!hasSort || hasStaleCost || missingSubLayout || (spanTag && prevSpan && prevSpan !== spanTag)) {
      thead.innerHTML = `<tr>${thHtmlStr}</tr>`;
    } else {
      V9.TableSort.syncTheadSort(thead, tableId);
      const shareBtn = thead.querySelector(`[data-sort-table="${tableId}"][data-sort-key="share"]`);
      const prevScale = thead.dataset ? thead.dataset.v9ScaleMax : undefined;
      const curScale = scaleMax != null ? String(scaleMax) : "";
      const baseLbl = shareLabel || (spanTag ? `${spanTag} Share · 5h/7d` : "Share · 5h/7d");
      if (shareBtn && (prevScale !== curScale || (spanTag && prevSpan !== spanTag))) {
        const indEl = shareBtn.querySelector && shareBtn.querySelector(".v9-sort-ind");
        const indHtml = (indEl && indEl.outerHTML) || SORT_IND_SVG;
        shareBtn.innerHTML = `${shareBtnInnerHtml(baseLbl, scaleMax)}${indHtml}`;
      }
      const shareTh = (shareBtn && shareBtn.closest && shareBtn.closest("th")) || thead.rows?.[0]?.cells?.[shareIdx];
      shareTh?.classList?.add?.("v9-col-share-caliper");
    }
    if (spanTag && thead.dataset) thead.dataset.v9SpanTag = spanTag;
    if (thead.dataset && scaleMax != null) thead.dataset.v9ScaleMax = String(scaleMax);
  }

  function renderModelRow(entry, ctx, extraCls, hiddenAttr) {
    const m = entry.m || {}, mk = m.model_key || m.key || "", isDep = Boolean(m.is_deprecated || m.deprecated), col = colAt(entry.origIdx, m);
    const act = entry.actualPct, tgt = entry.targetPct, delta = entry.deltaPct;
    const deltaStr = `${delta > 0 ? "+" : ""}${delta.toFixed(1)}%`;
    const isGoogle = String(m.pool_key || m.pool || "").toLowerCase().includes("google");
    const deltaCls = (!isGoogle || !ctx.gHealthy) && delta > 12.0 ? "v9-delta-warn" : (delta >= 0 ? "v9-delta-pos" : "v9-delta-neg");
    const poolRaw = String(m.pool || m.pool_key || "").trim(), poolTxt = fmtPool(poolRaw) || "—";
    const solo = Boolean(V9.state && V9.state.soloModel === mk);
    const cls = ["v9-row-click", "va-row-compact", extraCls || "", solo ? "is-solo" : (V9.state && V9.state.soloModel ? "is-dim" : "")].filter(Boolean).join(" ");
    const reps = Array.isArray(m.replacement_models) && m.replacement_models.length ? ` -> ${m.replacement_models.join(", ")}` : "";
    const modelTip = `${m.label || mk}${isDep ? ` (Sunset ${m.sunset_date || "deprecated"}${reps})` : ""}`;
    const barHtml = buildBarHtml({ row: m, sharePct: act, targetPct: tgt, metric: ctx.metric, isLive: ctx.isLive, color: col, isModel: true, spanTag: ctx.spanTag, scaleMax: ctx.scaleMax }, entry, ctx.SB);
    const errCnt = Number(m.error_count != null ? m.error_count : (m.errors || 0)), errRate = Number(m.error_rate_pct || 0);
    const errTxt = errCnt > 0 ? `${fmtNum(errCnt)} (${errRate.toFixed(1)}%)` : "0";
    return `<tr class="${cls}" data-solo-model="${esc(mk)}"${hiddenAttr || ""}>
      <td data-col="model" class="v9-cell-nowrap"><span class="v9-swatch-dot" style="background:${esc(safeCol(col))}"></span><span class="v9-cell-main v9-cell-nowrap" title="${esc(modelTip)}">${esc(m.label || mk)}</span></td>
      <td data-col="share" class="v9-bar-cell v9-col-share-caliper v9-cell-nowrap">${barHtml}</td>
      <td data-col="calls" class="num v9-mono-num v9-cell-nowrap">${fmtNum(m.actual_calls)}</td>
      <td data-col="errors" class="num v9-mono-num v9-cell-nowrap v9-err-cell${errCnt > 0 ? " has-errors" : ""}" title="${esc(errCnt > 0 ? `${fmtNum(errCnt)} errors (${errRate.toFixed(1)}%)` : "0 errors")}">${errTxt}</td>
      <td data-col="tokens" class="num v9-cell-nowrap">${fmtNum(entry.tok)}</td>
      <td data-col="delta" class="num v9-col-secondary v9-cell-nowrap" title="${esc(`Target ${tgt.toFixed(0)}% · Delta ${deltaStr}`)}">${tgt.toFixed(0)}% <span class="${deltaCls}">(${esc(deltaStr)})</span></td>
      <td data-col="pool" class="v9-col-secondary v9-cell-nowrap"><span class="v9-pool-txt v9-cell-nowrap" title="${esc(poolTxt)}">${esc(poolTxt)}</span></td>
    </tr>`;
  }

  function aggregateDeprecatedModels(depRows, metric) {
    const pk = metric === "tokens" ? "tokens_pct" : "steps_pct";
    return depRows.reduce((acc, e) => {
      const m = e.m || {};
      acc.calls += Number(m.actual_calls || 0); acc.tokens += Number(e.tok || 0);
      acc.sharePct += Number(e.actualPct || 0);
      acc.targetPct += Number(e.targetPct || 0); acc.errors += Number(m.error_count != null ? m.error_count : (m.errors || 0));
      if (m.last_5h && m.last_5h.live !== false) acc.p5 += Number(m.last_5h[pk] != null ? m.last_5h[pk] : (m.last_5h.share_pct || 0));
      if (m.last_7d && m.last_7d.live !== false) acc.p7 += Number(m.last_7d[pk] != null ? m.last_7d[pk] : (m.last_7d.share_pct || 0));
      return acc;
    }, { calls: 0, tokens: 0, sharePct: 0, targetPct: 0, errors: 0, p5: 0, p7: 0 });
  }

  function buildDeprecatedSummaryRow(depRows, ctx, isExp) {
    const agg = ctx.depAgg || aggregateDeprecatedModels(depRows, ctx.metric);
    const delta = Number((agg.sharePct - agg.targetPct).toFixed(1)), deltaStr = `${delta > 0 ? "+" : ""}${delta.toFixed(1)}%`;
    const depColor = colAt(0, { is_deprecated: true, deprecated: true, vendor_family: "retired" });
    const barHtml = ctx.SB && ctx.SB.renderCaliperShareBar
      ? ctx.SB.renderCaliperShareBar({ sharePct: agg.sharePct, targetPct: agg.targetPct, last5hPct: agg.p5, last7dPct: agg.p7, live5h: ctx.isLive, live7d: ctx.isLive, color: depColor, spanTag: ctx.spanTag, scaleMax: ctx.scaleMax })
      : buildBarHtml({ sharePct: agg.sharePct, targetPct: agg.targetPct, color: depColor, spanTag: ctx.spanTag, scaleMax: ctx.scaleMax }, null, ctx.SB);
    const ctrlIds = depRows.map((_, i) => `v9-dep-model-row-${i}`).join(" ");
    const errRate = agg.calls > 0 ? (agg.errors / agg.calls) * 100 : 0;
    const errTxt = agg.errors > 0 ? (agg.calls > 0 ? `${fmtNum(agg.errors)} (${errRate.toFixed(1)}%)` : fmtNum(agg.errors)) : "0";
    const namesTip = depRows.map((e) => (e.m && (e.m.label || e.m.model_key)) || "").filter(Boolean).join(", ");
    return `<tr class="va-row-compact v9-deprecated-summary-row" data-deprecated-summary="1">
      <td data-col="model" class="v9-cell-nowrap"><button type="button" class="v9-deprecated-toggle-btn" aria-expanded="${isExp ? "true" : "false"}" aria-controls="${esc(ctrlIds)}" data-deprecated-toggle="1" data-dep-count="${depRows.length}" title="${esc(namesTip)}">${isExp ? "&#9662;" : "&#9656;"} Deprecated Models (${depRows.length})</button></td>
      <td data-col="share" class="v9-bar-cell v9-col-share-caliper v9-cell-nowrap">${barHtml}</td>
      <td data-col="calls" class="num v9-mono-num v9-cell-nowrap">${fmtNum(agg.calls)}</td>
      <td data-col="errors" class="num v9-mono-num v9-cell-nowrap v9-err-cell${agg.errors > 0 ? " has-errors" : ""}">${errTxt}</td>
      <td data-col="tokens" class="num v9-cell-nowrap">${fmtNum(agg.tokens)}</td>
      <td data-col="delta" class="num v9-col-secondary v9-cell-nowrap">${agg.targetPct.toFixed(0)}% <span class="${delta >= 0 ? "v9-delta-pos" : "v9-delta-neg"}">(${esc(deltaStr)})</span></td>
      <td data-col="pool" class="v9-col-secondary v9-cell-nowrap"><span class="v9-cell-sub v9-cell-nowrap">—</span></td>
    </tr>`;
  }

  function bindModelEvents(tbody, b, rerenderFn, depCount) {
    tbody.querySelectorAll("tr[data-solo-model]").forEach((tr) => tr.addEventListener("click", () => {
      const key = tr.getAttribute("data-solo-model") || "";
      if (V9.state) V9.state.soloModel = V9.state.soloModel === key ? "" : key;
      const cur = (V9.state && V9.state.bundle) || b;
      if (typeof rerenderFn === "function") rerenderFn();
      else renderModelSection(cur, rerenderFn);
      V9.QuotaCaret?.bindCaretToggle?.(() => V9.Charts?.renderAllCharts?.((V9.state && V9.state.bundle) || cur));
      V9.Charts?.renderAllCharts?.(cur);
    }));
    tbody.querySelectorAll('button[data-deprecated-toggle="1"]').forEach((btn) => btn.addEventListener("click", (ev) => {
      ev?.stopPropagation?.();
      const next = !(V9.state && V9.state.showDeprecatedModels);
      if (!V9.state) V9.state = {};
      V9.state.showDeprecatedModels = next;
      const mounted = typeof document !== "undefined" && typeof document.getElementById === "function" && document.getElementById("v9ModelTableBody") === tbody;
      if (mounted) {
        renderModelSection((V9.state && V9.state.bundle) || b, rerenderFn);
        tbody.querySelector?.('button[data-deprecated-toggle="1"]')?.focus?.();
        return;
      }
      const count = Number(btn.getAttribute?.("data-dep-count") || depCount || 0);
      btn.setAttribute?.("aria-expanded", next ? "true" : "false");
      btn.innerHTML = `${next ? "&#9662;" : "&#9656;"} Deprecated Models (${count})`;
      if (!String(btn.textContent || "").includes("Deprecated")) btn.textContent = `${next ? "\u25BE" : "\u25B8"} Deprecated Models (${count})`;
      tbody.querySelectorAll("tr.v9-deprecated-child").forEach((tr) => {
        tr.hidden = !next;
        if (next) tr.removeAttribute?.("hidden"); else tr.setAttribute?.("hidden", "");
        tr.classList?.toggle?.("is-collapsed", !next); tr.classList?.toggle?.("is-expanded", next);
      });
    }));
  }

  function renderModelSection(b, rerenderFn) {
    const tbody = document.getElementById("v9ModelTableBody"), subEl = document.getElementById("v9ModelPlotSub");
    if (!tbody || !b) return;
    const opMetric = V9.state?.metric === "tokens" ? "tokens" : "steps";
    const isLive = b.live !== false && (!b.period || b.period.live !== false);
    const spanTag = (typeof V9.getActiveSpanTag === "function" ? V9.getActiveSpanTag(b) : "") || "MTD";
    const rows = (b.model_usage_vs_target?.length ? b.model_usage_vs_target : null) || (b.project_scope?.model_usage_vs_target?.length ? b.project_scope.model_usage_vs_target : null) || (Array.isArray(b.model_usage_vs_target) ? b.model_usage_vs_target : (Array.isArray(b.model_balance) ? b.model_balance : []));
    if (V9.state?.soloModel && !rows.some((m) => (m.model_key || m.key || "") === V9.state.soloModel)) V9.state.soloModel = "";
    const pools = (b.quota_and_pools && b.quota_and_pools.pools) || {}, gHealthy = !pools.google || pools.google.status === "HEALTHY";
    const table = tbody.closest && tbody.closest("table"), TS = V9.TableSort, SB = V9.SparkBars;
    ensureScrollRegion(table, "Model workload summary");
    const enriched = SB ? SB.computeModelRows(rows, opMetric, b.model_series) : rows.map((m, origIdx) => {
      const act = Number(m.actual_pct || 0), tgt = Number(m.target_pct || 0);
      return { m, origIdx, val: Number(m.actual_calls || 0), tok: sumLayerTokens(b.model_series, m.model_key || m.key, m.est_tokens), actualPct: act, targetPct: tgt, deltaPct: m.delta_pct != null ? Number(m.delta_pct) : Number((act - tgt).toFixed(1)) };
    });
    if (subEl) {
      const totCalls = rows.reduce((s, r) => s + Number(r.actual_calls || 0), 0);
      const totTok = enriched.reduce((s, e) => s + Number(e.tok || 0), 0);
      subEl.textContent = `${fmtNum(totCalls)} calls · ${fmtNum(totTok)} tokens`;
    }
    if (TS?.getSort && ["cost", "rate"].includes(TS.getSort("models").key)) TS.setSort("models", "share", "desc");
    const sorted = TS ? TS.sortItems(enriched, "models", {
      name: { type: "text", get: (e) => e.m.label || e.m.model_key || "" },
      share: (e) => e.actualPct * 1e6 + Number(e.val || e.m.actual_calls || 0),
      calls: (e) => Number(e.m.actual_calls || 0),
      errors: (e) => Number(e.m.error_count != null ? e.m.error_count : (e.m.errors || 0)),
      tokens: (e) => e.tok,
      delta: (e) => e.deltaPct,
      pool: { type: "text", get: (e) => fmtPool((e.m && (e.m.pool || e.m.pool_key)) || "") },
    }) : enriched;
    const activeRows = sorted.filter((e) => !(e.m && (e.m.is_deprecated || e.m.deprecated))), depRows = sorted.filter((e) => Boolean(e.m && (e.m.is_deprecated || e.m.deprecated)));
    const depAgg = depRows.length > 0 ? aggregateDeprecatedModels(depRows, opMetric) : null;
    const isExp = Boolean((V9.state && V9.state.showDeprecatedModels) || (V9.state && V9.state.soloModel && depRows.some((e) => (e.m.model_key || e.m.key) === V9.state.soloModel)));
    const scaleRows = isExp ? activeRows.concat(depRows) : activeRows;
    const scalePts = scaleRows.map((e) => {
      const cal = resolveRowShares(e.m || {}, opMetric, isLive, SB);
      return { sharePct: e.actualPct, targetPct: e.targetPct, last5hPct: cal.pct5, last7dPct: cal.pct7, prev5hPct: cal.prev5, prev7dPct: cal.prev7 };
    });
    if (depAgg) scalePts.push({ sharePct: depAgg.sharePct, targetPct: depAgg.targetPct, last5hPct: depAgg.p5, last7dPct: depAgg.p7, isDeprecatedGroup: true, collapsed: !isExp, expanded: isExp });
    const scaleMax = computeScaleMax(scalePts);
    const shareLbl = `${spanTag} Share · 5h/7d`;
    if (TS) {
      const headHtml = [
        thCol("models", "name", "Model", "model", { type: "text" }),
        thCol("models", "share", shareLbl, "share", { cls: "v9-col-share-caliper", scaleMax }),
        thCol("models", "calls", "Calls", "calls", { cls: "num" }),
        thCol("models", "errors", "Errors", "errors", { cls: "num" }),
        thCol("models", "tokens", "Tokens", "tokens", { cls: "num" }),
        thCol("models", "delta", "Guide / Delta", "delta", { cls: "num v9-col-secondary" }),
        thCol("models", "pool", "Pool", "pool", { cls: "v9-col-secondary", type: "text" }),
      ].join("");
      ensureWorkloadHead(table, "models", headHtml, spanTag, 1, shareLbl, scaleMax);
    } else if (table && table.tHead && table.tHead.querySelector) {
      const sh = table.tHead.querySelector('[data-col="share"]');
      if (sh) sh.innerHTML = shareBtnInnerHtml(shareLbl, scaleMax);
    }
    const ml = document.getElementById("v9ModelTableLegend");
    if (ml) ml.innerHTML = SB && SB.renderTableLegend ? SB.renderTableLegend("models", opMetric, spanTag) : "";
    const ctx = { metric: opMetric, isLive, gHealthy, SB, spanTag, scaleMax, depAgg };
    const html = activeRows.map((entry) => renderModelRow(entry, ctx, "", ""));
    if (depRows.length > 0) {
      html.push(buildDeprecatedSummaryRow(depRows, ctx, isExp));
      depRows.forEach((entry, idx) => html.push(renderModelRow(entry, ctx, `v9-deprecated-child ${isExp ? "is-expanded" : "is-collapsed"}`, ` id="v9-dep-model-row-${idx}"${isExp ? "" : " hidden"}`)));
    }
    const emptyMsg = b.project_scope ? "No model usage in this project window." : "No model usage in this window.";
    tbody.innerHTML = html.length ? html.join("") : `<tr class="v9-empty-row"><td colspan="7" class="v9-cell-sub">${esc(emptyMsg)}</td></tr>`;
    bindModelEvents(tbody, b, rerenderFn, depRows.length);
    if (TS && table) TS.bindSortHeaders(table, "models", () => renderModelSection((V9.state && V9.state.bundle) || b, rerenderFn), () => activeRows.length);
  }

  function buildSubagentModelHtml(item, isLive, SB) {
    const fbTip = item.adjudication_text || item.dominant_model_label || item.dominant_model_key || "—";
    const rm = SB && SB.formatPrimaryModel ? SB.formatPrimaryModel(item, isLive) : { html: "", text: item.dominant_model_label || item.dominant_model_key || "—", fullTip: fbTip, adjStatus: String(item.adjudication_status || (item.model_diverged ? "diverged" : "aligned")).toLowerCase() };
    const isInh = Boolean(item.inherited === true || item.is_inherited === true || item.is_inherit === true || /\(inherit(?:ed)?\)/i.test(String(item.dominant_model_label || rm.text || "")));
    const cleanPrimary = String(rm.text || "—").replace(/\s*\(inherit(?:ed)?\)\s*$/i, "").trim() || rm.text || "—";
    const extraMatch = rm.html && rm.html.match(/<span class="v9-sub-more"[^>]*>.*?<\/span>/);
    const inhFlag = isInh ? ` <span class="v9-mini-pill" data-tone="inh" title="Inherits Main Chat model">inh</span>` : "";
    const inner = `<span class="v9-sub-primary v9-cell-nowrap" title="${esc(rm.fullTip || fbTip)}">${esc(cleanPrimary)}</span>${extraMatch ? ` ${extraMatch[0]}` : ""}${inhFlag}`;
    return {
      adjDesktop: `<span class="v9-adj-pill is-plain v9-cell-nowrap" data-adj="${esc(rm.adjStatus)}">${inner}</span>`,
      adjMobile: rm.text && rm.text !== "—" ? `<span class="v9-sub-adj-mobile v9-cell-nowrap" data-adj="${esc(rm.adjStatus)}">${inner}</span>` : "",
    };
  }

  function renderSubagentRow(entry, isLive, metric, SB, extraCls, scaleMax) {
    const item = entry.item, col = typeof V9.getRolePoolColor === "function" ? V9.getRolePoolColor(item) : colAt(entry.origIdx), solo = Boolean(V9.state && V9.state.soloSubagent === item.role);
    const cls = ["v9-row-click", "va-row-compact", extraCls || "", solo ? "is-solo" : (V9.state && V9.state.soloSubagent ? "is-dim" : "")].filter(Boolean).join(" ");
    const barHtml = buildBarHtml({ row: item, sharePct: entry.sharePct, metric, isLive, color: col, extraTip: `${entry.runs} runs · ${entry.avgStepsTxt} avg · ${fmtNum(entry.maxSteps)} max`, scaleMax }, null, SB);
    const { adjDesktop, adjMobile } = buildSubagentModelHtml(item, isLive, SB);
    const over120 = Number(item.over_120_runs || 0), hasCap = over120 > 0 || (item.over_120_runs == null && entry.maxSteps > 120);
    const overFlag = hasCap ? ` <span class="v9-mini-pill" data-tone="cap" title="${esc(over120 > 0 ? `${over120} runs over >120-step cap` : "Run over >120-step cap")}">&gt;cap</span>` : "";
    const effCells = (V9.EfficiencyCard && V9.EfficiencyCard.renderSubagentEfficiencyCells ? V9.EfficiencyCard.renderSubagentEfficiencyCells(item) : "") || '<td data-col="clean" class="num v9-col-secondary">—</td><td data-col="efficiency" class="num v9-col-secondary">—</td>';
    return `<tr class="${cls}" data-solo-sub="${esc(item.role)}">
      <td data-col="role" class="v9-cell-nowrap"><span class="v9-swatch-dot" style="background:${esc(safeCol(col))}"></span><span class="v9-cell-main v9-cell-nowrap" title="${esc(item.role)}">${esc(item.role)}</span>${adjMobile}</td>
      <td data-col="share" class="v9-bar-cell v9-col-share-caliper v9-cell-nowrap">${barHtml}</td>
      <td data-col="runs" class="num v9-mono-num v9-cell-nowrap">${fmtNum(entry.runs)}</td>
      <td data-col="steps_per_run" class="num v9-col-secondary v9-mono-num v9-cell-nowrap" title="${esc(`${entry.avgStepsTxt} avg · ${fmtNum(entry.maxSteps)} max`)}">${esc(entry.avgStepsTxt)} · ${fmtNum(entry.maxSteps)}${overFlag}</td>
      <td data-col="model" class="v9-col-secondary v9-cell-nowrap">${adjDesktop}</td>
      <td data-col="tokens" class="num v9-col-secondary v9-cell-nowrap">${fmtNum(item.tokens)}</td>${effCells}
    </tr>`;
  }

  function aggregateUnregSubagents(unregEntries, metric) {
    const pk = metric === "tokens" ? "tokens_pct" : "steps_pct";
    const agg = unregEntries.reduce((acc, e) => {
      const it = e.item || {};
      acc.runs += Number(e.runs || 0); acc.tokens += Number(it.tokens || 0); acc.steps += Number(it.steps || 0);
      acc.sharePct += Number(e.sharePct || 0);
      acc.over120Runs += Number(it.over_120_runs || 0); acc.maxSteps = Math.max(acc.maxSteps, Number(e.maxSteps || it.max_steps_per_run || 0));
      acc.edit_ops += Number(it.edit_ops || 0); acc.unique_files_edited += Number(it.unique_files_edited || 0);
      acc.rework_loops += Number(it.rework_loops || 0); acc.read_bytes += Number(it.read_bytes || 0);
      const epfSess = it.edits_per_file_per_session != null ? Number(it.edits_per_file_per_session) : null;
      if (epfSess != null && Number.isFinite(epfSess)) {
        const w = Math.max(1, Number(it.sessions_with_edits || e.runs || 1));
        acc._epfSum += epfSess * w; acc._epfWeight += w;
      }
      if (it.last_5h && it.last_5h.live !== false) acc.p5 += Number(it.last_5h[pk] != null ? it.last_5h[pk] : (it.last_5h.share_pct || 0));
      if (it.last_7d && it.last_7d.live !== false) acc.p7 += Number(it.last_7d[pk] != null ? it.last_7d[pk] : (it.last_7d.share_pct || 0));
      return acc;
    }, { runs: 0, tokens: 0, steps: 0, sharePct: 0, over120Runs: 0, maxSteps: 0, p5: 0, p7: 0, edit_ops: 0, unique_files_edited: 0, rework_loops: 0, read_bytes: 0, _epfSum: 0, _epfWeight: 0 });
    if (agg._epfWeight > 0) agg.edits_per_file_per_session = Number((agg._epfSum / agg._epfWeight).toFixed(2));
    delete agg._epfSum; delete agg._epfWeight;
    return agg;
  }

  function buildUnregSummaryRow(unregEntries, isLive, metric, SB, isExpanded, isDim, scaleMax, preAgg) {
    const agg = preAgg || aggregateUnregSubagents(unregEntries, metric);
    const avgSteps = agg.runs > 0 ? agg.steps / agg.runs : 0, avgTxt = avgSteps > 0 && avgSteps < 10 ? avgSteps.toFixed(1) : fmtNum(avgSteps);
    const barHtml = SB && SB.renderCaliperShareBar
      ? SB.renderCaliperShareBar({ sharePct: agg.sharePct, last5hPct: agg.p5, last7dPct: agg.p7, live5h: isLive, live7d: isLive, color: "var(--text-muted)", scaleMax })
      : buildBarHtml({ sharePct: agg.sharePct, color: "var(--text-muted)", scaleMax }, null, SB);
    const overFlag = agg.over120Runs > 0 ? ` <span class="v9-mini-pill" data-tone="cap" title="${esc(`${agg.over120Runs} runs over >120-step cap`)}">&gt;cap</span>` : "";
    const chev = '<svg class="v9-sub-chev" width="10" height="10" viewBox="0 0 10 10" aria-hidden="true"><path d="M3 2l4 3-4 3z" fill="currentColor"/></svg>';
    const effCells = (V9.EfficiencyCard && V9.EfficiencyCard.renderUnregEfficiencyCells ? V9.EfficiencyCard.renderUnregEfficiencyCells(agg) : "") || '<td data-col="clean" class="num v9-col-secondary">—</td><td data-col="efficiency" class="num v9-col-secondary">—</td>';
    return `<tr class="va-row-compact v9-sub-rollup-row${isDim ? " is-dim" : ""}" data-sub-rollup="unregistered">
      <td data-col="role" class="v9-cell-nowrap"><button type="button" class="v9-sub-rollup-btn" aria-expanded="${isExpanded ? "true" : "false"}">${chev}<span>Unregistered / Ad-hoc (${unregEntries.length} ${unregEntries.length === 1 ? "role" : "roles"})</span></button></td>
      <td data-col="share" class="v9-bar-cell v9-col-share-caliper v9-cell-nowrap">${barHtml}</td>
      <td data-col="runs" class="num v9-mono-num v9-cell-nowrap">${fmtNum(agg.runs)}</td>
      <td data-col="steps_per_run" class="num v9-col-secondary v9-mono-num v9-cell-nowrap">${esc(avgTxt)} · ${fmtNum(agg.maxSteps)}${overFlag}</td>
      <td data-col="model" class="v9-col-secondary v9-cell-nowrap"><span class="v9-adj-pill v9-cell-nowrap">Historical ad-hoc</span></td>
      <td data-col="tokens" class="num v9-col-secondary v9-cell-nowrap">${fmtNum(agg.tokens)}</td>${effCells}
    </tr>`;
  }

  function renderSubagentSection(b, rerenderFn) {
    const tbody = document.getElementById("v9SubagentTableBody"), subEl = document.getElementById("v9SubPlotSub");
    if (!tbody || !b) return;
    const opMetric = V9.state?.metric === "tokens" ? "tokens" : "steps";
    const isLive = b.live !== false && (!b.period || b.period.live !== false);
    const list = (b.subagent_list?.length ? b.subagent_list : null) || (b.project_scope?.subagent_list?.length ? b.project_scope.subagent_list : null) || [];
    if (V9.state?.soloSubagent && !list.some((r) => (r.role || "") === V9.state.soloSubagent)) V9.state.soloSubagent = "";
    const totalRuns = list.reduce((s, r) => s + Number(r.runs || 0), 0), totalSteps = list.reduce((s, r) => s + Number(r.steps || 0), 0);
    const totalTok = list.reduce((s, r) => s + Number(r.tokens || 0), 0);
    const totDenom = opMetric === "tokens" ? totalTok : totalSteps;
    const table = tbody.closest && tbody.closest("table"), TS = V9.TableSort, SB = V9.SparkBars;
    ensureScrollRegion(table, "Subagent role summary");
    const enriched = list.map((item, origIdx) => {
      const runs = Number(item.runs || 0), metricVal = opMetric === "tokens" ? Number(item.tokens || 0) : Number(item.steps || 0);
      const sharePct = (opMetric === "steps" && item.share_pct != null) ? Number(item.share_pct) : (totDenom > 0 ? (metricVal / totDenom) * 100 : Number(item.share_pct || 0));
      const rawAvg = item.avg_steps_per_run != null ? Number(item.avg_steps_per_run) : (runs > 0 ? Number(item.steps || 0) / runs : 0);
      const avgSteps = Number.isFinite(rawAvg) ? rawAvg : 0;
      return { item, origIdx, runs, metricVal, sharePct, avgSteps, maxSteps: Number(item.max_steps_per_run || avgSteps || 0), avgStepsTxt: avgSteps > 0 && avgSteps < 10 ? avgSteps.toFixed(1) : fmtNum(avgSteps) };
    });
    const getEff = (e, k) => {
      const m = V9.EfficiencyCard?.getSubagentSortMetrics?.(e.item);
      if (!m) return -1;
      const v = m[k] != null ? m[k] : (k === "clean" ? m.cleanSortVal : (k === "efficiency" ? m.effSortVal : null));
      return v != null ? Number(v) : -1;
    };
    if (TS?.getSort && TS.getSort("subagents").key === "cost") TS.setSort("subagents", "share", "desc");
    const sorted = TS ? TS.sortItems(enriched, "subagents", {
      name: { type: "text", get: (e) => e.item.role || "" },
      share: (e) => e.sharePct * 1e6 + e.metricVal,
      runs: (e) => e.runs,
      steps_per_run: (e) => e.avgSteps,
      steps_run: (e) => e.avgSteps,
      model: { type: "text", get: (e) => (SB && SB.formatSubagentRecentModels ? SB.formatSubagentRecentModels(e.item, isLive).text : (e.item.dominant_model_label || e.item.dominant_model_key || "")) },
      tokens: (e) => Number(e.item.tokens || 0),
      clean: (e) => getEff(e, "clean"),
      efficiency: (e) => getEff(e, "efficiency"),
    }) : enriched;
    const regEntries = [], unregEntries = [];
    sorted.forEach((e) => (isRegisteredRole(e.item) ? regEntries : unregEntries).push(e));
    if (subEl) subEl.textContent = unregEntries.length ? `${totalRuns} runs · ${regEntries.length} canonical + ${unregEntries.length} ad-hoc` : `${totalRuns} runs · ${regEntries.length} roles`;
    const isExpanded = Boolean(V9.state && V9.state.showUnregSubagents), hasSoloUnreg = Boolean(V9.state && V9.state.soloSubagent && unregEntries.some((e) => e.item.role === V9.state.soloSubagent));
    const unregAgg = unregEntries.length > 0 ? aggregateUnregSubagents(unregEntries, opMetric) : null;
    const scaleEntries = isExpanded ? regEntries.concat(unregEntries) : regEntries;
    const scalePts = scaleEntries.map((e) => {
      const cal = resolveRowShares(e.item, opMetric, isLive, SB);
      return { sharePct: e.sharePct, last5hPct: cal.pct5, last7dPct: cal.pct7, prev5hPct: cal.prev5, prev7dPct: cal.prev7 };
    });
    if (unregAgg) scalePts.push({ sharePct: unregAgg.sharePct, last5hPct: unregAgg.p5, last7dPct: unregAgg.p7 });
    const scaleMax = computeScaleMax(scalePts);
    const shareLbl = "Share · 5h/7d";
    if (TS) {
      const headHtml = [
        thCol("subagents", "name", "Role", "role", { type: "text" }),
        thCol("subagents", "share", shareLbl, "share", { cls: "v9-col-share-caliper", scaleMax }),
        thCol("subagents", "runs", "Runs", "runs", { cls: "num" }),
        thCol("subagents", "steps_per_run", "Steps / Run", "steps_per_run", { cls: "num v9-col-secondary" }),
        thCol("subagents", "model", "Model", "model", { type: "text", cls: "v9-col-secondary" }),
        thCol("subagents", "tokens", "Tokens", "tokens", { cls: "num v9-col-secondary" }),
        thCol("subagents", "clean", "Mode / Clean", "clean", { cls: "num v9-col-secondary" }),
        thCol("subagents", "efficiency", "Edits / Read", "efficiency", { cls: "num v9-col-secondary" }),
      ].join("");
      ensureWorkloadHead(table, "subagents", headHtml, "", 1, shareLbl, scaleMax);
    } else if (table && table.tHead && table.tHead.querySelector) {
      const sh = table.tHead.querySelector('[data-col="share"]');
      if (sh) sh.innerHTML = shareBtnInnerHtml(shareLbl, scaleMax);
    }
    const sl = document.getElementById("v9SubagentTableLegend");
    if (sl) sl.innerHTML = SB && SB.renderTableLegend ? SB.renderTableLegend("subagents", opMetric) : "";
    const rowsHtml = regEntries.map((entry) => renderSubagentRow(entry, isLive, opMetric, SB, "", scaleMax));
    if (unregEntries.length > 0) {
      rowsHtml.push(buildUnregSummaryRow(unregEntries, isLive, opMetric, SB, isExpanded, Boolean(V9.state && V9.state.soloSubagent && !hasSoloUnreg), scaleMax, unregAgg));
      if (isExpanded) unregEntries.forEach((entry) => rowsHtml.push(renderSubagentRow(entry, isLive, opMetric, SB, "v9-sub-unreg-child", scaleMax)));
    }
    const emptyMsg = b.project_scope ? "No subagent activity in this project window." : "No subagent activity in this window.";
    tbody.innerHTML = rowsHtml.length ? rowsHtml.join("") : `<tr class="v9-empty-row"><td colspan="8" class="v9-cell-sub">${esc(emptyMsg)}</td></tr>`;
    tbody.querySelectorAll("tr[data-solo-sub]").forEach((tr) => tr.addEventListener("click", () => {
      const role = tr.getAttribute("data-solo-sub") || "";
      if (V9.state) V9.state.soloSubagent = V9.state.soloSubagent === role ? "" : role;
      if (typeof rerenderFn === "function") rerenderFn();
      else renderSubagentSection((V9.state && V9.state.bundle) || b, rerenderFn);
    }));
    tbody.querySelectorAll(".v9-sub-rollup-btn").forEach((btn) => btn.addEventListener("click", () => {
      const hadFocus = typeof document !== "undefined" && document.activeElement === btn;
      if (V9.state) V9.state.showUnregSubagents = !V9.state.showUnregSubagents;
      renderSubagentSection((V9.state && V9.state.bundle) || b, rerenderFn);
      if (hadFocus) tbody.querySelector?.(".v9-sub-rollup-btn")?.focus?.();
    }));
    if (TS && table) TS.bindSortHeaders(table, "subagents", () => renderSubagentSection((V9.state && V9.state.bundle) || b, rerenderFn), () => regEntries.length);
  }

  V9.WorkloadTables = {
    renderModelSection, renderSubagentSection,
    renderModelTable: renderModelSection, renderSubagentTable: renderSubagentSection,
    isRegisteredRole, aggregateDeprecatedModels,
  };
})();
