/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 -- Single-Line Model & Subagent Workload Tables, Collapsible Rollups & Footer Legends */
(() => {
  const V9 = (window.AgyV9 = window.AgyV9 || {});
  const ESC_MAP = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" };
  const esc = (s) => (V9.escHtml ? V9.escHtml(s) : String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ESC_MAP[c]));
  const VALID_COL_RE = /^(#[0-9a-fA-F]{3,8}|var\(--[a-zA-Z0-9_-]+(?:\s*,\s*(?:#[0-9a-fA-F]{3,8}|var\(--[a-zA-Z0-9_-]+\)|rgba?\([0-9.,\s%]+\)|hsla?\([0-9.,\s%]+\)|(?:Canvas|CanvasText|GrayText|Highlight|HighlightText|LinkText|ButtonText)))?\)|rgba?\([0-9.,\s%]+\)|hsla?\([0-9.,\s%]+\)|(?:Canvas|CanvasText|GrayText|Highlight|HighlightText|LinkText|ButtonText))$/;
  const safeCol = (c) => (typeof c === "string" && VALID_COL_RE.test(c.trim()) ? c.trim() : "var(--accent-primary, #2563EB)");
  const fmtNum = (n) => (V9.fmtNum ? V9.fmtNum(n) : String(Math.round(Number(n || 0))));
  const formatAvgSteps = (v) => (V9.SubagentShared?.formatAvgSteps ? V9.SubagentShared.formatAvgSteps(v, fmtNum) : (v == null ? "\u2014" : (v >= 100 ? fmtNum(v) : (Number.isInteger(v) ? String(v) : v.toFixed(1)))));
  const safeErrCnt = (v) => { const n = Number(v); return Number.isFinite(n) && n > 0 ? n : 0; };
  const SUBAGENT_PRIMARY_CAP = 12;
  const getDepColor = (m, idx) => safeCol(V9.getDeprecatedModelColor ? V9.getDeprecatedModelColor(m, idx) : (V9.cssVar ? V9.cssVar("--v9-dep-0", "rgba(15, 23, 42, 0.26)") : "rgba(15, 23, 42, 0.26)"));
  const getDepGroupColor = () => safeCol(V9.getDeprecatedGroupColor ? V9.getDeprecatedGroupColor() : (V9.cssVar ? V9.cssVar("--v9-dep-group", "rgba(15, 23, 42, 0.22)") : "rgba(15, 23, 42, 0.22)"));
  const isModelDep = (m) => Boolean(m && (m.is_deprecated || m.deprecated || m.is_sunset || m.is_retired));
  const colAt = (i, m) => {
    if (isModelDep(m)) return getDepColor(m, i);
    if (m && typeof V9.getModelColor === "function") return V9.getModelColor(m, m.vendor_family || m.pool_key || m.pool, false);
    return V9.getSeriesColor ? V9.getSeriesColor(i) : "#2563EB";
  };

  const normModelLabel = (raw, fb = "") => {
    if (V9.UiShared && typeof V9.UiShared.normalizeModelLabel === "function") return V9.UiShared.normalizeModelLabel(raw) || fb;
    const src = raw && typeof raw === "object" ? (raw.label || raw.short_label || raw.model_key || raw.key || "") : raw;
    return String(src == null ? "" : src).replace(/\s*\((?:inherit|inherited)\)\s*/gi, " ").replace(/\s+/g, " ").trim() || fb;
  };

  const LEGACY_ROLE_MAP = {
    "argon-architect": "lead-architect", "flash-scout": "repo-scout", "flash-auditor": "test-auditor", "hydrogen-surgeon": "gemini-surgeon",
    "flash-surgeon": "gemini-surgeon", "neon-surgeon": "gemini-specialist", "argon-surgeon": "gemini-specialist", "claude-specialist": "partner-specialist",
    "pool-failover": "partner-backup", "carbon-sentinel": "primary-sentinel", "argon-sentinel": "secondary-sentinel", "claude-sentinel": "partner-sentinel",
  };
  const REGISTERED_ROLES = new Set([
    "lead-architect", "repo-scout", "test-auditor", "gemini-surgeon", "gemini-specialist",
    "rapid-prototyper", "partner-specialist", "partner-backup", "primary-sentinel", "secondary-sentinel", "partner-sentinel",
  ]);
  const resolveCanonicalRole = (raw) => {
    const k = String(raw == null ? "" : raw).trim().toLowerCase();
    return !k ? "" : (typeof V9.resolveCanonicalRole === "function" ? String(V9.resolveCanonicalRole(k) || k).trim().toLowerCase() : (LEGACY_ROLE_MAP[k] || k));
  };
  const isRegisteredRole = (item) => (item && item.is_registered !== undefined ? Boolean(item.is_registered) : REGISTERED_ROLES.has(resolveCanonicalRole(item && item.role)));
  const ROLE_EFF = { "lead-architect": "H", "swarm-orchestrator": "M", "repo-scout": "M", "test-auditor": "L", "gemini-surgeon": "H", "rapid-prototyper": "H", "gemini-specialist": "M", "partner-specialist": "M", "partner-backup": "M", "primary-sentinel": "H", "secondary-sentinel": "H", "partner-sentinel": "H" };
  const roleEffort = (item) => { const r = String(item?.effort || item?.effort_tier || V9.SubagentShared?.getRoleEffort?.(item?.role) || ROLE_EFF[resolveCanonicalRole(item?.role)] || "").trim().toUpperCase().charAt(0); return (r === "H" || r === "M" || r === "L") ? r : ""; };

  function sumLayer(layerMap, modelKey, fallback) {
    const arr = layerMap && layerMap[modelKey];
    return Array.isArray(arr) && arr.length ? arr.reduce((acc, v) => acc + Number(v || 0), 0) : Number(fallback || 0);
  }
  const sumLayerTokens = (modelSeries, modelKey, fallback) => sumLayer(modelSeries && modelSeries.token_layers, modelKey, fallback);
  const SORT_IND_SVG = '<svg class="v9-sort-ind" width="10" height="10" viewBox="0 0 12 12" fill="none" aria-hidden="true"><path class="v9-sort-up" d="M3 4.8L6 2L9 4.8" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/><path class="v9-sort-dn" d="M3 7.2L6 10L9 7.2" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/></svg>';

  const computeScaleMax = (items) => {
    if (typeof V9.computeTableScaleMax === "function") return V9.computeTableScaleMax(items);
    if (V9.CaliperBars && typeof V9.CaliperBars.computeTableScaleMax === "function") return V9.CaliperBars.computeTableScaleMax(items);
    let mx = 0;
    (items || []).forEach((r) => {
      if (!r || r.collapsed === true || r.is_collapsed === true) return;
      const isDep = Boolean(r.isDeprecatedGroup || r.is_deprecated_group || r.isDeprecatedSummary || r.is_deprecated_summary || r.deprecatedSummary);
      if (isDep && r.expanded !== true && r.is_expanded !== true && r.collapsed !== false) return;
      [r.sharePct, r.targetPct, r.last5hPct, r.last7dPct, r.prev5hPct, r.prev7dPct].forEach((v) => { const n = Number(v); if (Number.isFinite(n) && n > mx) mx = n; });
    });
    return mx <= 50 ? 50 : (mx <= 75 ? 75 : 100);
  };

  function shareBtnInnerHtml(baseLabel, scaleMax) {
    const fmtHdr = V9.formatShareHeaderHtml || ((lbl, sm) => {
      const rawLabel = String(lbl == null ? "" : lbl), s = Number(sm);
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
    const opM = metric === "tokens" ? "tokens" : "steps", pk = opM === "tokens" ? "tokens_pct" : "steps_pct";
    const base = SB && SB.resolveCaliperShares ? SB.resolveCaliperShares(row, opM, isLive) : null, r = (row && row.recent) || row || {};
    const pick = (obj, liveOk) => (!obj || liveOk === false ? 0 : (Number.isFinite(Number(obj[pk] ?? obj.share_pct ?? obj.pct)) ? Number(obj[pk] ?? obj.share_pct ?? obj.pct) : 0));
    const live5 = base ? base.live5 : (isLive !== false && (!r.last_5h || r.last_5h.live !== false));
    const live7 = base ? base.live7 : (isLive !== false && (!r.last_7d || r.last_7d.live !== false));
    return { live5, live7, pct5: base?.pct5 || pick(r.last_5h, live5), pct7: base?.pct7 || pick(r.last_7d, live7), prev5: base?.prev5 || pick(r.prev_5h, live5), prev7: base?.prev7 || pick(r.prev_7d, live7) };
  }

  function buildBarHtml(opts, entry, SB) {
    if (SB && SB.renderCaliperShareBar && SB.resolveCaliperShares && opts.row) {
      const c = resolveRowShares(opts.row, opts.metric, opts.isLive, SB);
      return SB.renderCaliperShareBar({
        sharePct: opts.sharePct, targetPct: opts.targetPct, last5hPct: c.pct5, last7dPct: c.pct7,
        prev5hPct: c.prev5, prev7dPct: c.prev7, live5h: c.live5, live7d: c.live7,
        color: opts.color, extraTip: opts.extraTip, spanTag: opts.spanTag, scaleMax: opts.scaleMax,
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
    return colKey === "share" && opts && opts.scaleMax != null ? out.replace(/<span class="v9-th-lbl">[\s\S]*?<\/span>/, shareBtnInnerHtml(label, opts.scaleMax)) : out;
  }

  function ensureScrollRegion(table, ariaLabel) {
    const wrap = table && (table.closest?.(".v9-table-scroll, .va-table-wrap") || table.parentElement);
    if (!wrap || wrap === table || typeof wrap.setAttribute !== "function") return;
    if (!wrap.getAttribute?.("role")) wrap.setAttribute("role", "region");
    if (wrap.getAttribute?.("tabindex") == null) wrap.setAttribute("tabindex", "0");
    if (!wrap.getAttribute?.("aria-label")) wrap.setAttribute("aria-label", ariaLabel);
  }

  function ensureWorkloadHead(table, tableId, thHtmlStr, metric, spanTag, shareIdx, shareLabel, scaleMax) {
    const thead = table && table.tHead;
    if (!thead || !V9.TableSort) return;
    const prevSpan = thead.dataset ? thead.dataset.v9SpanTag : undefined, prevMetric = thead.dataset ? thead.dataset.v9Metric : undefined;
    const hasSort = thead.querySelector && thead.querySelector(`[data-sort-table="${tableId}"]`);
    const hasStaleCols = tableId === "models"
      ? Boolean(thead.querySelector?.('[data-col="delta"], [data-col="pool"], [data-col="rate"], [data-col="cost"]'))
      : Boolean(thead.querySelector?.('[data-col="cost"], [data-col="rate"], [data-col="clean"], [data-col="efficiency"]'));
    const missingCols = thead.querySelector && (!thead.querySelector('[data-col="errors"]') || (tableId === "subagents" && (!thead.querySelector('[data-col="steps_per_run"]') || !thead.querySelector('[data-col="model"]'))));
    if (!hasSort || hasStaleCols || missingCols || prevMetric !== metric || (spanTag && prevSpan && prevSpan !== spanTag)) {
      thead.innerHTML = `<tr>${thHtmlStr}</tr>`;
    } else {
      V9.TableSort.syncTheadSort(thead, tableId);
      const shareBtn = thead.querySelector(`[data-sort-table="${tableId}"][data-sort-key="share"]`);
      const prevScale = thead.dataset ? thead.dataset.v9ScaleMax : undefined, curScale = scaleMax != null ? String(scaleMax) : "";
      if (shareBtn && (prevScale !== curScale || (spanTag && prevSpan !== spanTag))) {
        const indEl = shareBtn.querySelector && shareBtn.querySelector(".v9-sort-ind");
        shareBtn.innerHTML = `${shareBtnInnerHtml(shareLabel || "Share", scaleMax)}${(indEl && indEl.outerHTML) || SORT_IND_SVG}`;
      }
      const shareTh = (shareBtn && shareBtn.closest && shareBtn.closest("th")) || thead.rows?.[0]?.cells?.[shareIdx];
      shareTh?.classList?.add?.("v9-col-share-caliper");
    }
    if (thead.dataset) { if (spanTag) thead.dataset.v9SpanTag = spanTag; if (metric) thead.dataset.v9Metric = metric; if (scaleMax != null) thead.dataset.v9ScaleMax = String(scaleMax); }
  }

  const parOf = (n) => (n && (n.parentElement || n.parentNode)) || null;
  function moveInto(parent, child) {
    if (!parent || !child || typeof parent.appendChild !== "function") return;
    const old = parOf(child);
    if (old === parent && parent.children && parent.children[parent.children.length - 1] === child) return;
    if (old && typeof old.removeChild === "function") old.removeChild(child);
    parent.appendChild(child);
  }

  function mountModelCaretToggle(tbody) {
    const stack = document.getElementById("v9DailyStack"), toggle = document.getElementById("v9ModelCaretToggle");
    if (stack?.classList?.contains?.("is-wlu-unified") || toggle?.closest?.(".v9-wlu-bridge") || parOf(toggle)?.classList?.contains?.("v9-wlu-bridge")) return;
    const card = (tbody && tbody.closest && tbody.closest("#v9ModelCard")) || document.getElementById("v9ModelCard");
    const head = card && card.querySelector ? card.querySelector(".v9-card-head") : null;
    if (!head || typeof head.appendChild !== "function") return;
    const grp = head.querySelector ? head.querySelector(".v9-analytics-bar-grp") : null, subEl = document.getElementById("v9ModelPlotSub");
    if (grp && subEl && parOf(subEl) !== grp) moveInto(grp, subEl);
    if (toggle && (parOf(toggle) !== head || (head.children && head.children[head.children.length - 1] !== toggle))) moveInto(head, toggle);
  }

  function mountTableFooterLegend(tbody, legendId, html) {
    const el = document.getElementById(legendId);
    if (!el) return;
    el.innerHTML = html || "";
    const wrap = tbody && tbody.closest ? tbody.closest(".v9-table-scroll, .va-table-wrap") : null;
    const card = (tbody && tbody.closest && tbody.closest(".v9-card, .va-card, article")) || parOf(wrap) || null;
    if (card && parOf(el) === card) moveInto(card, el);
  }

  function buildErrCell(cnt, rate) {
    const n = safeErrCnt(cnt), r = Number(rate), tip = n > 0 ? esc(`${fmtNum(n)} errors (${(Number.isFinite(r) ? r : 0).toFixed(1)}%)`) : "";
    const inner = n > 0 ? `<span class="v9-inline-err-pill" title="${tip}">${fmtNum(n)}</span>` : '<span class="v9-muted-zero v9-cell-sub">\u2014</span>';
    return `<td data-col="errors" class="num v9-num v9-col-errors v9-mono-num v9-cell-nowrap">${inner}</td>`;
  }

  function renderModelRow(entry, ctx, extraCls, hiddenAttr) {
    const m = entry.m || {}, mk = m.model_key || m.key || "", isDep = isModelDep(m), col = colAt(entry.origIdx, m);
    const label = entry.label || normModelLabel(m, mk), solo = Boolean(V9.state && V9.state.soloModel === mk);
    const cls = ["v9-row-click", "va-row-compact", extraCls || "", solo ? "is-solo" : (V9.state && V9.state.soloModel ? "is-dim" : "")].filter(Boolean).join(" ");
    const reps = Array.isArray(m.replacement_models) && m.replacement_models.length ? ` -> ${m.replacement_models.join(", ")}` : "";
    const modelTip = `${label}${isDep ? ` (Sunset ${m.sunset_date || "deprecated"}${reps})` : ""}`;
    const barHtml = buildBarHtml({ row: m, sharePct: entry.actualPct, targetPct: entry.targetPct, metric: ctx.metric, isLive: ctx.isLive, color: col, isModel: true, spanTag: ctx.spanTag, scaleMax: ctx.scaleMax }, entry, ctx.SB);
    const errCnt = safeErrCnt(m.error_count ?? m.errors), calls = Number(m.actual_calls || 0);
    const errRate = m.error_rate_pct != null ? Number(m.error_rate_pct) : (calls > 0 ? (errCnt / calls) * 100 : 0);
    return `<tr class="${cls}" data-solo-model="${esc(mk)}"${hiddenAttr || ""}>
      <td data-col="model" class="v9-cell-nowrap"><span class="v9-swatch-dot" style="background:${esc(safeCol(col))}"></span><span class="v9-cell-main v9-cell-nowrap" title="${esc(modelTip)}">${esc(label)}</span></td>
      <td data-col="share" class="v9-bar-cell v9-col-share-caliper v9-cell-nowrap">${barHtml}</td>
      <td data-col="calls" class="num v9-mono-num v9-cell-nowrap">${fmtNum(m.actual_calls)}</td>${buildErrCell(errCnt, errRate)}
      <td data-col="${esc(ctx.metric)}" class="num v9-mono-num v9-cell-nowrap">${fmtNum(ctx.metric === "tokens" ? entry.tok : entry.steps)}</td>
    </tr>`;
  }

  function aggregateDeprecatedModels(depRows, metric) {
    const pk = metric === "tokens" ? "tokens_pct" : "steps_pct";
    return depRows.reduce((acc, e) => {
      const m = e.m || {};
      acc.calls += Number(m.actual_calls || 0); acc.tokens += Number(e.tok || 0);
      acc.steps += Number(e.steps != null ? e.steps : (m.actual_calls || 0));
      acc.sharePct += Number(e.actualPct || 0); acc.targetPct += Number(e.targetPct || 0);
      acc.errors += safeErrCnt(m.error_count ?? m.errors);
      if (m.last_5h && m.last_5h.live !== false) acc.p5 += Number(m.last_5h[pk] != null ? m.last_5h[pk] : (m.last_5h.share_pct || 0));
      if (m.last_7d && m.last_7d.live !== false) acc.p7 += Number(m.last_7d[pk] != null ? m.last_7d[pk] : (m.last_7d.share_pct || 0));
      return acc;
    }, { calls: 0, tokens: 0, steps: 0, sharePct: 0, targetPct: 0, errors: 0, p5: 0, p7: 0 });
  }

  function buildDeprecatedSummaryRow(depRows, ctx, isExp) {
    const agg = ctx.depAgg || aggregateDeprecatedModels(depRows, ctx.metric), depColor = getDepGroupColor();
    const barHtml = ctx.SB && ctx.SB.renderCaliperShareBar
      ? ctx.SB.renderCaliperShareBar({ sharePct: agg.sharePct, targetPct: agg.targetPct, last5hPct: agg.p5, last7dPct: agg.p7, live5h: ctx.isLive, live7d: ctx.isLive, color: depColor, spanTag: ctx.spanTag, scaleMax: ctx.scaleMax })
      : buildBarHtml({ sharePct: agg.sharePct, targetPct: agg.targetPct, color: depColor, spanTag: ctx.spanTag, scaleMax: ctx.scaleMax }, null, ctx.SB);
    const ctrlIds = depRows.map((_, i) => `v9-dep-model-row-${i}`).join(" "), depErrs = safeErrCnt(agg.errors), errRate = agg.calls > 0 ? (depErrs / agg.calls) * 100 : 0;
    const namesTip = depRows.map((e) => e.label || normModelLabel(e.m, e.m?.model_key || "")).filter(Boolean).join(", ");
    return `<tr class="va-row-compact v9-deprecated-summary-row v9-expand-rollup-row" data-deprecated-summary="1">
      <td data-col="model" class="v9-cell-nowrap"><span class="v9-swatch-dot" style="background:${esc(depColor)}"></span><button type="button" class="v9-deprecated-toggle-btn" aria-expanded="${isExp ? "true" : "false"}" aria-controls="${esc(ctrlIds)}" data-deprecated-toggle="1" data-dep-count="${depRows.length}" title="${esc(namesTip)}">${isExp ? "&#9662;" : "&#9656;"} Deprecated Models (${depRows.length})</button></td>
      <td data-col="share" class="v9-bar-cell v9-col-share-caliper v9-cell-nowrap">${barHtml}</td>
      <td data-col="calls" class="num v9-mono-num v9-cell-nowrap">${fmtNum(agg.calls)}</td>${buildErrCell(depErrs, errRate)}
      <td data-col="${esc(ctx.metric)}" class="num v9-mono-num v9-cell-nowrap">${fmtNum(ctx.metric === "tokens" ? agg.tokens : agg.steps)}</td>
    </tr>`;
  }

  function bindModelEvents(tbody, b, rerenderFn, depCount) {
    tbody.querySelectorAll("tr[data-solo-model]").forEach((tr) => tr.addEventListener("click", () => {
      const key = tr.getAttribute("data-solo-model") || "";
      if (V9.state) V9.state.soloModel = V9.state.soloModel === key ? "" : key;
      const cur = (V9.state && V9.state.bundle) || b;
      if (typeof rerenderFn === "function") rerenderFn(); else renderModelSection(cur, rerenderFn);
      V9.QuotaCaret?.bindCaretToggle?.(() => V9.Charts?.renderAllCharts?.((V9.state && V9.state.bundle) || cur));
      V9.Charts?.renderAllCharts?.(cur);
    }));
    tbody.querySelectorAll('button[data-deprecated-toggle="1"]').forEach((btn) => btn.addEventListener("click", (ev) => {
      ev?.stopPropagation?.();
      const next = !(V9.state && V9.state.showDeprecatedModels);
      if (!V9.state) V9.state = {};
      V9.state.showDeprecatedModels = next;
      if (typeof document !== "undefined" && document.getElementById?.("v9ModelTableBody") === tbody) {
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
    mountModelCaretToggle(tbody);
    const opMetric = V9.state?.metric === "tokens" ? "tokens" : "steps";
    const isLive = b.live !== false && (!b.period || b.period.live !== false);
    const spanTag = (typeof V9.getActiveSpanTag === "function" ? V9.getActiveSpanTag(b) : "") || "MTD";
    const rows = (b.model_usage_vs_target?.length ? b.model_usage_vs_target : null) || (b.project_scope?.model_usage_vs_target?.length ? b.project_scope.model_usage_vs_target : null) || (Array.isArray(b.model_usage_vs_target) ? b.model_usage_vs_target : (Array.isArray(b.model_balance) ? b.model_balance : []));
    if (V9.state?.soloModel && !rows.some((m) => (m.model_key || m.key || "") === V9.state.soloModel)) V9.state.soloModel = "";
    const table = tbody.closest && tbody.closest("table"), TS = V9.TableSort, SB = V9.SparkBars;
    ensureScrollRegion(table, "Model workload summary");
    const baseEnriched = SB ? SB.computeModelRows(rows, opMetric, b.model_series) : rows.map((m, origIdx) => ({ m, origIdx, val: Number(m.actual_calls || 0), actualPct: Number(m.actual_pct || 0), targetPct: Number(m.target_pct || 0) }));
    const enriched = baseEnriched.map((e) => {
      const m = e.m || {}, mk = m.model_key || m.key || "";
      const tok = m.est_tokens != null ? Number(m.est_tokens) : (m.tokens != null ? Number(m.tokens) : sumLayerTokens(b.model_series, mk, 0));
      const layerSteps = sumLayer(b.model_series && b.model_series.layers, mk, 0);
      const steps = m.steps != null ? Number(m.steps) : (layerSteps > 0 ? layerSteps : Number(m.actual_steps ?? m.actual_calls ?? m.calls ?? 0));
      const calls = Number(m.actual_calls ?? m.calls ?? 0), costUsd = Number(m.est_cost_usd ?? m.api_retail_usd ?? e.costUsd ?? 0);
      return Object.assign({}, e, { tok, steps, calls, costUsd, label: normModelLabel(m, mk) });
    }).filter((e) => e.calls > 0 || e.tok > 0 || e.costUsd > 0);
    if (subEl) subEl.textContent = `${fmtNum(enriched.reduce((s, e) => s + e.calls, 0))} calls \u00b7 ${fmtNum(enriched.reduce((s, e) => s + e.tok, 0))} tokens`;
    if (TS?.getSort) {
      const sk = TS.getSort("models").key;
      if (["delta", "pool", "rate", "cost"].includes(sk)) TS.setSort("models", "share", "desc");
      else if (opMetric === "tokens" && sk === "steps") TS.setSort("models", "tokens", TS.getSort("models").dir);
      else if (opMetric === "steps" && sk === "tokens") TS.setSort("models", "steps", TS.getSort("models").dir);
    }
    const sorted = TS ? TS.sortItems(enriched, "models", {
      name: { type: "text", get: (e) => e.label }, share: (e) => e.actualPct * 1e6 + Number(e.val || e.calls),
      calls: (e) => e.calls, errors: (e) => safeErrCnt(e.m?.error_count ?? e.m?.errors), steps: (e) => e.steps, tokens: (e) => e.tok,
    }) : enriched;
    const activeRows = sorted.filter((e) => !isModelDep(e.m)), depRows = sorted.filter((e) => isModelDep(e.m));
    const depAgg = depRows.length > 0 ? aggregateDeprecatedModels(depRows, opMetric) : null;
    const isExp = Boolean((V9.state && V9.state.showDeprecatedModels) || (V9.state && V9.state.soloModel && depRows.some((e) => (e.m.model_key || e.m.key) === V9.state.soloModel)));
    const scalePts = (isExp ? activeRows.concat(depRows) : activeRows).map((e) => {
      const cal = resolveRowShares(e.m || {}, opMetric, isLive, SB);
      return { sharePct: e.actualPct, targetPct: e.targetPct, last5hPct: cal.pct5, last7dPct: cal.pct7, prev5hPct: cal.prev5, prev7dPct: cal.prev7 };
    });
    if (depAgg) scalePts.push({ sharePct: depAgg.sharePct, targetPct: depAgg.targetPct, last5hPct: depAgg.p5, last7dPct: depAgg.p7, isDeprecatedGroup: true, collapsed: !isExp, expanded: isExp });
    const scaleMax = computeScaleMax(scalePts);
    if (TS) {
      const headHtml = [
        thCol("models", "name", "Model", "model", { type: "text" }),
        thCol("models", "share", "Share", "share", { cls: "v9-col-share-caliper", scaleMax: 100 }),
        thCol("models", "calls", "Calls", "calls", { cls: "num" }),
        thCol("models", "errors", "Errors", "errors", { cls: "num v9-num v9-col-errors" }),
        thCol("models", opMetric, opMetric === "tokens" ? "Tokens" : "Steps", opMetric, { cls: "num" }),
      ].join("");
      ensureWorkloadHead(table, "models", headHtml, opMetric, spanTag, 1, "Share", 100);
    } else if (table?.tHead?.querySelector) {
      const sh = table.tHead.querySelector('[data-col="share"]');
      if (sh) sh.innerHTML = shareBtnInnerHtml("Share", 100);
    }
    const footerHtml = V9.UiShared?.renderTableFooterLegend ? V9.UiShared.renderTableFooterLegend("models", opMetric, { spanTag }) : (SB?.renderTableLegend ? SB.renderTableLegend("models", opMetric, spanTag) : "");
    mountTableFooterLegend(tbody, "v9ModelTableLegend", footerHtml);
    const ctx = { metric: opMetric, isLive, SB, spanTag, scaleMax, depAgg };
    const html = activeRows.map((entry) => renderModelRow(entry, ctx, "", ""));
    if (depRows.length > 0) {
      html.push(buildDeprecatedSummaryRow(depRows, ctx, isExp));
      depRows.forEach((entry, idx) => html.push(renderModelRow(entry, ctx, `v9-deprecated-child v9-expand-subrow ${isExp ? "is-expanded" : "is-collapsed"}`, ` id="v9-dep-model-row-${idx}"${isExp ? "" : " hidden"}`)));
    }
    const emptyMsg = b.project_scope ? "No model usage in this project window." : "No model usage in this window.";
    tbody.innerHTML = html.length ? html.join("") : `<tr class="v9-empty-row"><td colspan="5" class="v9-cell-sub">${esc(emptyMsg)}</td></tr>`;
    bindModelEvents(tbody, b, rerenderFn, depRows.length);
    if (TS && table) TS.bindSortHeaders(table, "models", () => renderModelSection((V9.state && V9.state.bundle) || b, rerenderFn), () => activeRows.length);
  }

  function buildSubagentModelHtml(item, isLive, SB) {
    const fbRaw = item.dominant_model_label || item.dominant_model_key || item.target_model_label || item.adjudication_text || "";
    const adjFb = String(item.adjudication_status || (item.model_diverged ? "diverged" : "aligned")).toLowerCase();
    const wrap = (inner, p, a) => ({ adjDesktop: inner.includes("v9-adj-pill") ? inner : `<span class="v9-adj-pill is-plain v9-cell-nowrap" data-adj="${esc(a)}">${inner}</span>`, adjMobile: p && p !== "\u2014" ? `<span class="v9-sub-adj-mobile v9-cell-nowrap" data-adj="${esc(a)}">${inner}</span>` : "", sortText: p });
    if (V9.SubagentShared?.buildModelBadgeHtml && (item.target_model_label || Number(item.extra_model_count || 0) > 0)) {
      const sh = V9.SubagentShared.buildModelBadgeHtml(item, esc, normModelLabel), shHtml = typeof sh === "string" ? sh : (sh?.html || "");
      if (sh?.adjDesktop) return sh;
      if (shHtml) return wrap(shHtml, normModelLabel(sh?.text || sh?.primary || fbRaw, "\u2014"), sh?.adjStatus || adjFb);
    }
    const rm = SB && SB.formatPrimaryModel ? SB.formatPrimaryModel(item, isLive) : { html: "", text: fbRaw, fullTip: fbRaw, adjStatus: adjFb }, cleanPrimary = normModelLabel(rm.text || fbRaw, "\u2014");
    const extraMatch = rm.html && rm.html.match(/<span class="v9-sub-more"[^>]*>.*?<\/span>/), extraN = Number(item.extra_model_count || 0);
    const extraSpan = extraMatch ? ` ${extraMatch[0]}` : (extraN > 0 ? ` <span class="v9-sub-more" title="${esc(rm.fullTip || cleanPrimary)}">+${extraN}</span>` : "");
    return wrap(`<span class="v9-sub-primary v9-cell-nowrap" title="${esc(rm.fullTip ? normModelLabel(rm.fullTip, cleanPrimary) : cleanPrimary)}">${esc(cleanPrimary)}</span>${extraSpan}`, cleanPrimary, rm.adjStatus);
  }

  function renderSubagentRow(entry, isLive, metric, SB, extraCls, scaleMax) {
    const item = entry.item, col = typeof V9.getRolePoolColor === "function" ? V9.getRolePoolColor(item) : colAt(entry.origIdx), solo = Boolean(V9.state && V9.state.soloSubagent === item.role);
    const cls = ["v9-row-click", "va-row-compact", extraCls || "", solo ? "is-solo" : (V9.state && V9.state.soloSubagent ? "is-dim" : "")].filter(Boolean).join(" ");
    const barHtml = buildBarHtml({ row: item, sharePct: entry.sharePct, metric, isLive, color: col, extraTip: `${entry.runs} runs \u00b7 ${entry.avgStepsTxt} avg \u00b7 ${fmtNum(entry.maxSteps)} max`, scaleMax }, null, SB);
    const { adjDesktop, adjMobile } = buildSubagentModelHtml(item, isLive, SB), errCnt = safeErrCnt(item.error_count ?? item.errors ?? item.failed_tool_steps), stepsN = Number(item.steps || 0);
    const errRate = item.error_rate_pct != null ? Number(item.error_rate_pct) : (stepsN > 0 ? (errCnt / stepsN) * 100 : (entry.runs > 0 ? (errCnt / entry.runs) * 100 : 0));
    const roleTitle = V9.SubagentShared?.formatRoleTitle ? V9.SubagentShared.formatRoleTitle(item.role) : item.role, eff = roleEffort(item), effBadge = eff ? ` <span class="v9-speed-effort-badge" data-effort="${esc(eff)}" title="Effort tier: ${esc(eff)}">${esc(eff)}</span>` : "";
    return `<tr class="${cls}" data-solo-sub="${esc(item.role)}">
      <td data-col="role" class="v9-cell-nowrap"><span class="v9-swatch-dot" style="background:${esc(safeCol(col))}"></span><span class="v9-cell-main v9-cell-nowrap" title="${esc(item.role)}">${esc(roleTitle)}</span>${effBadge}${adjMobile}</td>
      <td data-col="share" class="v9-bar-cell v9-col-share-caliper v9-cell-nowrap">${barHtml}</td><td data-col="runs" class="num v9-mono-num v9-cell-nowrap">${fmtNum(entry.runs)}</td>${buildErrCell(errCnt, errRate)}
      <td data-col="steps_per_run" class="num v9-col-secondary v9-mono-num v9-cell-nowrap" title="${esc(`${entry.avgStepsTxt} avg \u00b7 ${fmtNum(entry.maxSteps)} max`)}">${esc(entry.avgStepsTxt)}</td><td data-col="model" class="v9-col-secondary v9-cell-nowrap">${adjDesktop}</td><td data-col="${esc(metric)}" class="num v9-col-secondary v9-mono-num v9-cell-nowrap">${fmtNum(metric === "tokens" ? item.tokens : item.steps)}</td></tr>`;
  }

  function aggregateTailSubagents(tailEntries, metric) {
    const pk = metric === "tokens" ? "tokens_pct" : "steps_pct", models = new Set();
    const agg = tailEntries.reduce((acc, e) => {
      const it = e.item || {}, mdl = normModelLabel(it.dominant_model_label || it.dominant_model_key || "");
      acc.runs += Number(e.runs || 0); acc.tokens += Number(it.tokens || 0); acc.steps += Number(it.steps || 0); acc.sharePct += Number(e.sharePct || 0);
      acc.errors += safeErrCnt(it.error_count ?? it.errors ?? it.failed_tool_steps);
      if (mdl) models.add(mdl);
      if (it.last_5h && it.last_5h.live !== false) acc.p5 += Number(it.last_5h[pk] != null ? it.last_5h[pk] : (it.last_5h.share_pct || 0));
      if (it.last_7d && it.last_7d.live !== false) acc.p7 += Number(it.last_7d[pk] != null ? it.last_7d[pk] : (it.last_7d.share_pct || 0));
      return acc;
    }, { runs: 0, tokens: 0, steps: 0, sharePct: 0, errors: 0, p5: 0, p7: 0 });
    agg.modelLabel = models.size === 1 ? Array.from(models)[0] : "\u2014";
    return agg;
  }

  function buildOtherRolesRow(tailEntries, isLive, metric, SB, isExpanded, isDim, scaleMax, preAgg) {
    const agg = preAgg || aggregateTailSubagents(tailEntries, metric), avgSteps = agg.runs > 0 ? agg.steps / agg.runs : 0;
    const avgTxt = formatAvgSteps(avgSteps), otherCol = safeCol(V9.cssVar ? V9.cssVar("--v9-role-other", "rgba(15, 23, 42, 0.12)") : "rgba(15, 23, 42, 0.12)");
    const barHtml = SB && SB.renderCaliperShareBar
      ? SB.renderCaliperShareBar({ sharePct: agg.sharePct, last5hPct: agg.p5, last7dPct: agg.p7, live5h: isLive, live7d: isLive, color: otherCol, scaleMax })
      : buildBarHtml({ sharePct: agg.sharePct, color: otherCol, scaleMax }, null, SB);
    const chev = '<svg class="v9-sub-chev" width="10" height="10" viewBox="0 0 10 10" aria-hidden="true"><path d="M3 2l4 3-4 3z" fill="currentColor"/></svg>';
    const errRate = agg.steps > 0 ? (agg.errors / agg.steps) * 100 : (agg.runs > 0 ? (agg.errors / agg.runs) * 100 : 0);
    return `<tr class="va-row-compact v9-expand-rollup-row v9-sub-rollup-row${isDim ? " is-dim" : ""}" data-sub-rollup="other">
      <td data-col="role" class="v9-cell-nowrap"><button type="button" class="v9-sub-rollup-btn" aria-expanded="${isExpanded ? "true" : "false"}">${chev}<span>Other Roles (${tailEntries.length})</span></button></td>
      <td data-col="share" class="v9-bar-cell v9-col-share-caliper v9-cell-nowrap">${barHtml}</td>
      <td data-col="runs" class="num v9-mono-num v9-cell-nowrap">${fmtNum(agg.runs)}</td>${buildErrCell(agg.errors, errRate)}
      <td data-col="steps_per_run" class="num v9-col-secondary v9-mono-num v9-cell-nowrap">${esc(avgTxt)}</td>
      <td data-col="model" class="v9-col-secondary v9-cell-nowrap"><span class="v9-adj-pill is-plain v9-cell-nowrap">${esc(agg.modelLabel)}</span></td>
      <td data-col="${esc(metric)}" class="num v9-col-secondary v9-mono-num v9-cell-nowrap">${fmtNum(metric === "tokens" ? agg.tokens : agg.steps)}</td>
    </tr>`;
  }

  function splitSubagentEntries(sorted) {
    const regByShare = sorted.filter((e) => isRegisteredRole(e.item)).slice().sort((a, b) => (b.sharePct - a.sharePct) || (b.metricVal - a.metricVal));
    const primarySet = new Set(regByShare.slice(0, SUBAGENT_PRIMARY_CAP).map((e) => e.origIdx));
    const primaryEntries = [], tailEntries = [];
    sorted.forEach((e) => (primarySet.has(e.origIdx) ? primaryEntries : tailEntries).push(e));
    return { primaryEntries, tailEntries };
  }

  function bindSubagentEvents(tbody, table, b, rerenderFn, primaryCount) {
    tbody.querySelectorAll("tr[data-solo-sub]").forEach((tr) => tr.addEventListener("click", () => {
      const role = tr.getAttribute("data-solo-sub") || "";
      if (V9.state) V9.state.soloSubagent = V9.state.soloSubagent === role ? "" : role;
      if (typeof rerenderFn === "function") rerenderFn(); else renderSubagentSection((V9.state && V9.state.bundle) || b, rerenderFn);
    }));
    tbody.querySelectorAll(".v9-sub-rollup-btn").forEach((btn) => btn.addEventListener("click", () => {
      const hadFocus = typeof document !== "undefined" && document.activeElement === btn;
      if (V9.state) { const next = !(V9.state.showOtherSubagents || V9.state.showUnregSubagents); V9.state.showOtherSubagents = V9.state.showUnregSubagents = next; }
      renderSubagentSection((V9.state && V9.state.bundle) || b, rerenderFn);
      if (hadFocus) tbody.querySelector?.(".v9-sub-rollup-btn")?.focus?.();
    }));
    if (V9.TableSort && table) V9.TableSort.bindSortHeaders(table, "subagents", () => renderSubagentSection((V9.state && V9.state.bundle) || b, rerenderFn), () => primaryCount);
  }

  const SUB_SUM_KEYS = ["runs", "steps", "tokens", "cost", "cost_usd", "est_cost_usd", "api_retail_usd", "errors", "error_count", "share_pct", "total_steps", "tool_calls", "edit_ops", "unique_files_edited", "rework_loops", "read_bytes", "failed_tool_steps", "sessions_with_edits"];
  const mergeRoleWin = (a, b) => (!a || !b) ? Object.assign({}, a || b) : ["steps_pct", "tokens_pct", "share_pct", "pct", "steps", "tokens", "runs"].reduce((o, k) => {
    const aL = a.live !== false, bL = b.live !== false;
    if ((aL && a[k] != null) || (bL && b[k] != null)) o[k] = (aL ? Number(a[k] || 0) : 0) + (bL ? Number(b[k] || 0) : 0); return o;
  }, Object.assign({}, a, { live: a.live !== false || b.live !== false }));
  function mergeSubagentItems(a, b) {
    const out = Object.assign({}, (Number(b.steps || 0) || Number(b.runs || 0)) > (Number(a.steps || 0) || Number(a.runs || 0)) ? b : a, { role: a.role });
    SUB_SUM_KEYS.forEach((k) => { if (a[k] != null || b[k] != null) { const fn = k === "errors" || k === "error_count" || k === "failed_tool_steps" ? safeErrCnt : (v) => Number(v || 0); out[k] = fn(a[k]) + fn(b[k]); } });
    const pickErr = (x) => x.error_count ?? x.errors ?? x.failed_tool_steps;
    if (pickErr(a) != null || pickErr(b) != null) out.error_count = safeErrCnt(pickErr(a)) + safeErrCnt(pickErr(b));
    if (a.max_steps_per_run != null || b.max_steps_per_run != null) out.max_steps_per_run = Math.max(Number(a.max_steps_per_run || 0), Number(b.max_steps_per_run || 0));
    out.avg_steps_per_run = Number(out.runs || 0) > 0 ? Number(out.steps || 0) / Number(out.runs || 0) : 0;
    if (a.is_registered !== undefined || b.is_registered !== undefined) out.is_registered = Boolean(a.is_registered || b.is_registered || REGISTERED_ROLES.has(out.role));
    if (a.is_read_only === false || b.is_read_only === false || String(a.role_mode || "").toUpperCase() === "RW" || String(b.role_mode || "").toUpperCase() === "RW") { out.is_read_only = false; out.role_mode = "RW"; }
    ["last_5h", "last_7d", "prev_5h", "prev_7d"].forEach((w) => { if (a[w] || b[w]) out[w] = mergeRoleWin(a[w], b[w]); });
    ["first_pass_clean_pct", "edits_per_file", "edits_per_file_per_session", "read_kb_per_edit", "read_kb_per_step", "tool_success_pct", "error_rate_pct"].forEach((k) => delete out[k]);
    return out;
  }
  const normalizeSubagentList = (rawList) => Array.from((Array.isArray(rawList) ? rawList : []).reduce((m, raw) => {
    if (!raw || typeof raw !== "object") return m;
    const role = resolveCanonicalRole(raw.role) || "unknown", item = raw.role === role ? raw : Object.assign({}, raw, { role });
    return m.set(role, m.has(role) ? mergeSubagentItems(m.get(role), item) : item);
  }, new Map()).values());
  function renderSubagentSection(b, rerenderFn) {
    const tbody = document.getElementById("v9SubagentTableBody"), subEl = document.getElementById("v9SubPlotSub");
    if (!tbody || !b) return;
    const opMetric = V9.state?.metric === "tokens" ? "tokens" : "steps", isLive = b.live !== false && (!b.period || b.period.live !== false);
    const list = normalizeSubagentList((b.subagent_list?.length ? b.subagent_list : null) || (b.project_scope?.subagent_list?.length ? b.project_scope.subagent_list : null) || []);
    if (V9.state?.soloSubagent) { const sc = resolveCanonicalRole(V9.state.soloSubagent); V9.state.soloSubagent = list.some((r) => r.role === sc) ? sc : ""; }
    const totalRuns = list.reduce((s, r) => s + Number(r.runs || 0), 0), totalSteps = list.reduce((s, r) => s + Number(r.steps || 0), 0);
    const totalTok = list.reduce((s, r) => s + Number(r.tokens || 0), 0), totDenom = opMetric === "tokens" ? totalTok : totalSteps;
    const table = tbody.closest && tbody.closest("table"), TS = V9.TableSort, SB = V9.SparkBars;
    ensureScrollRegion(table, "Subagent role summary");
    const enriched = list.map((item, origIdx) => {
      const runs = Number(item.runs || 0), metricVal = opMetric === "tokens" ? Number(item.tokens || 0) : Number(item.steps || 0);
      const sharePct = totDenom > 0 ? (metricVal / totDenom) * 100 : Number(item.share_pct || 0);
      const rawAvg = item.avg_steps_per_run != null ? Number(item.avg_steps_per_run) : (runs > 0 ? Number(item.steps || 0) / runs : 0);
      const avgSteps = Number.isFinite(rawAvg) ? rawAvg : 0;
      return { item, origIdx, runs, metricVal, sharePct, avgSteps, maxSteps: Number(item.max_steps_per_run || avgSteps || 0), avgStepsTxt: formatAvgSteps(avgSteps) };
    });
    if (TS?.getSort) {
      const sk = TS.getSort("subagents").key;
      if (["cost", "clean", "efficiency"].includes(sk)) TS.setSort("subagents", "share", "desc");
      else if (opMetric === "tokens" && sk === "steps") TS.setSort("subagents", "tokens", TS.getSort("subagents").dir);
      else if (opMetric === "steps" && sk === "tokens") TS.setSort("subagents", "steps", TS.getSort("subagents").dir);
    }
    const sorted = TS ? TS.sortItems(enriched, "subagents", {
      name: { type: "text", get: (e) => e.item.role || "" }, share: (e) => e.sharePct * 1e6 + e.metricVal, runs: (e) => e.runs,
      errors: (e) => safeErrCnt(e.item?.error_count ?? e.item?.errors ?? e.item?.failed_tool_steps),
      steps_per_run: (e) => e.avgSteps, steps_run: (e) => e.avgSteps, model: { type: "text", get: (e) => buildSubagentModelHtml(e.item, isLive, SB).sortText },
      steps: (e) => Number(e.item.steps || 0), tokens: (e) => Number(e.item.tokens || 0),
    }) : enriched;
    const { primaryEntries, tailEntries } = splitSubagentEntries(sorted);
    const hasSoloTail = Boolean(V9.state?.soloSubagent && tailEntries.some((e) => e.item.role === V9.state.soloSubagent));
    const isExpanded = Boolean(V9.state && (V9.state.showOtherSubagents || V9.state.showUnregSubagents || hasSoloTail));
    if (subEl) subEl.textContent = `${fmtNum(totalRuns)} runs \u00b7 ${V9.SubagentShared?.formatRoleCountText ? V9.SubagentShared.formatRoleCountText(primaryEntries.length, tailEntries.length, isExpanded) : (!isExpanded && tailEntries.length > 0 ? `${primaryEntries.length} ${primaryEntries.length === 1 ? "role" : "roles"} \u00b7 +${tailEntries.length} other` : `${list.length} ${list.length === 1 ? "role" : "roles"}`)}`;
    const tailAgg = tailEntries.length > 0 ? aggregateTailSubagents(tailEntries, opMetric) : null;
    const scalePts = (isExpanded ? primaryEntries.concat(tailEntries) : primaryEntries).map((e) => {
      const cal = resolveRowShares(e.item, opMetric, isLive, SB);
      return { sharePct: e.sharePct, last5hPct: cal.pct5, last7dPct: cal.pct7, prev5hPct: cal.prev5, prev7dPct: cal.prev7 };
    });
    if (tailAgg) scalePts.push({ sharePct: tailAgg.sharePct, last5hPct: tailAgg.p5, last7dPct: tailAgg.p7 });
    const scaleMax = computeScaleMax(scalePts), shareLbl = "Share \u00b7 5h/7d";
    if (TS) {
      const headHtml = [
        thCol("subagents", "name", "Role", "role", { type: "text" }),
        thCol("subagents", "share", shareLbl, "share", { cls: "v9-col-share-caliper", scaleMax }),
        thCol("subagents", "runs", "Runs", "runs", { cls: "num" }),
        thCol("subagents", "errors", "Errors", "errors", { cls: "num v9-num v9-col-errors" }),
        thCol("subagents", "steps_per_run", "Avg Steps", "steps_per_run", { cls: "num v9-col-secondary" }),
        thCol("subagents", "model", "Model", "model", { type: "text", cls: "v9-col-secondary" }),
        thCol("subagents", opMetric, opMetric === "tokens" ? "Tokens" : "Steps", opMetric, { cls: "num v9-col-secondary" }),
      ].join("");
      ensureWorkloadHead(table, "subagents", headHtml, opMetric, "", 1, shareLbl, scaleMax);
    } else if (table?.tHead?.querySelector) {
      const sh = table.tHead.querySelector('[data-col="share"]');
      if (sh) sh.innerHTML = shareBtnInnerHtml(shareLbl, scaleMax);
    }
    const footerHtml = V9.UiShared?.renderTableFooterLegend ? V9.UiShared.renderTableFooterLegend("subagents", opMetric) : (SB?.renderTableLegend ? SB.renderTableLegend("subagents", opMetric) : "");
    mountTableFooterLegend(tbody, "v9SubagentTableLegend", footerHtml);
    const rowsHtml = primaryEntries.map((entry) => renderSubagentRow(entry, isLive, opMetric, SB, "", scaleMax));
    if (tailEntries.length > 0) {
      rowsHtml.push(buildOtherRolesRow(tailEntries, isLive, opMetric, SB, isExpanded, Boolean(V9.state?.soloSubagent && !hasSoloTail), scaleMax, tailAgg));
      if (isExpanded) tailEntries.forEach((entry) => rowsHtml.push(renderSubagentRow(entry, isLive, opMetric, SB, "v9-expand-subrow v9-sub-unreg-child", scaleMax)));
    }
    const emptyMsg = b.project_scope ? "No subagent activity in this project window." : "No subagent activity in this window.";
    tbody.innerHTML = rowsHtml.length ? rowsHtml.join("") : `<tr class="v9-empty-row"><td colspan="7" class="v9-cell-sub">${esc(emptyMsg)}</td></tr>`;
    bindSubagentEvents(tbody, table, b, rerenderFn, primaryEntries.length);
  }
  V9.WorkloadTables = { renderModelSection, renderSubagentSection, renderModelTable: renderModelSection, renderSubagentTable: renderSubagentSection, isRegisteredRole, aggregateDeprecatedModels, resolveCanonicalRole, normalizeSubagentList };
})();
