/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 — Hourly Whisker Plots & Compact 4-Tile / 5-Col Additive Billing Card */
(() => {
  const root = typeof window !== "undefined" ? window : globalThis;
  const V9 = (root.AgyV9 = root.AgyV9 || {});
  const rawEsc = (s) => String(s ?? "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;").replace(/'/g, "&#39;");
  const esc = (s) => (V9.escHtml ? V9.escHtml(s) : rawEsc(s));
  const SORT_SVG = '<svg class="v9-sort-ind" width="10" height="10" viewBox="0 0 12 12" fill="none" aria-hidden="true"><path class="v9-sort-up" d="M3 4.8L6 2L9 4.8" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/><path class="v9-sort-dn" d="M3 7.2L6 10L9 7.2" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/></svg>';
  const tierSort = { key: null, dir: "asc" };
  let lastBillingBundle = null;

  function finiteNum(val, fallback = 0) {
    if (val == null || val === "" || typeof val === "boolean") return fallback;
    const n = Number(val);
    return Number.isFinite(n) ? n : fallback;
  }

  function optNonNeg(val) {
    if (val == null || val === "" || typeof val === "boolean") return null;
    const n = Number(val);
    return Number.isFinite(n) && n >= 0 ? n : null;
  }

  const round2 = (n) => Math.round(finiteNum(n, 0) * 100) / 100;
  const formatWhiskerVal = (val, metric) => (metric === "cost" ? (V9.fmtUsd ? V9.fmtUsd(val) : `$${finiteNum(val, 0).toFixed(2)}`) : V9.fmtNum(val));

  function fmtActiveDays(n) {
    const c = Math.max(0, Math.round(finiteNum(n, 0)));
    return typeof V9.formatActiveDaysText === "function" ? V9.formatActiveDaysText(c) : `${c} active ${c === 1 ? "day" : "days"}`;
  }

  function resolveSpanTag(b) {
    const src = b && b.period ? b : (V9.state?.bundle || b || {});
    if (typeof V9.getActiveSpanTag === "function") {
      const tag = V9.getActiveSpanTag(src);
      if (tag && tag !== "Span") return tag;
    }
    const p = (src && src.period) || {}, tf = String(p.timeframe || V9.state?.timeframe || "").toLowerCase();
    const hm = String(p.horizon_mode || V9.state?.mode || "").toLowerCase();
    if (hm === "rolling") return tf === "week" ? "7d" : (tf === "quarter" ? "90d" : (tf === "year" ? "52w" : "30d"));
    return tf === "week" ? "WTD" : (tf === "quarter" ? "QTD" : (tf === "year" ? "YTD" : (tf === "month" ? "MTD" : "")));
  }

  function formatSpanPrefix(b) {
    const tag = resolveSpanTag(b), p = (b && b.period) || {};
    const shortSpan = p.start_date && p.end_date && V9.Analytics?.formatShortSpan ? V9.Analytics.formatShortSpan(p.start_date, p.end_date) : "";
    return [tag, shortSpan].filter(Boolean).join(" · ");
  }

  function isSingleTodaySpan(b, hw, rows, actDays) {
    const days = actDays != null ? finiteNum(actDays, 0) : finiteNum(b?.kpis?.active_days ?? hw?.active_days_count, 0);
    if (days <= 1) return true;
    if (finiteNum(hw?.hourly_days_count, 0) > 1 || !hw || !hw.has_last_24h) return false;
    const p = (b && b.period) || {};
    if ((p.start_date && p.end_date && String(p.start_date) === String(p.end_date)) || Number(p.total_days || 0) === 1) return true;
    if (Array.isArray(b?.heatmap_series) && p.end_date) {
      const actCells = b.heatmap_series.filter((c) => c && c.in_window && !c.future && (finiteNum(c.steps, 0) > 0 || finiteNum(c.tokens, 0) > 0 || finiteNum(c.cost_usd, 0) > 0));
      if (actCells.length === 1) return String(actCells[0].date || "") === String(p.end_date);
      if (actCells.length > 1) return false;
    }
    const actRows = (Array.isArray(rows) ? rows : []).filter((r) => finiteNum(r?.active_days, 0) > 0 && finiteNum(r?.max, 0) > 0);
    if (!actRows.length || actRows.some((r) => finiteNum(r?.active_days, 0) > 1)) return false;
    return actRows.every((r) => r.last_24h != null && Math.abs(finiteNum(r.last_24h, 0) - finiteNum(r.max, 0)) <= 0.001);
  }

  function buildCadenceFallbackOption(b, metric, t, axisFont, yName, spanPrefix) {
    const dowNames = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"], dowTotals = new Array(7).fill(0);
    (b?.heatmap_series || []).forEach((c) => {
      if (c.in_window && !c.future && c.weekday >= 0 && c.weekday < 7) dowTotals[c.weekday] += Number(metric === "cost" ? c.cost_usd : (metric === "tokens" ? c.tokens : c.steps)) || 0;
    });
    return {
      subNote: `${spanPrefix ? `${spanPrefix} · ` : ""}Weekday summary`, footNote: "Activity by weekday (fallback dataset)",
      opt: {
        animation: false, independentXSpan: true, yUnit: `cadence_${metric}`, backgroundColor: "transparent",
        tooltip: { trigger: "axis", confine: true, backgroundColor: t.elev, borderColor: t.spine, textStyle: { color: t.text, fontSize: 12 } },
        grid: { left: 54, right: 16, top: 32, bottom: 28, containLabel: false },
        xAxis: { type: "category", data: dowNames, axisLine: { lineStyle: { color: t.spine } }, axisTick: { show: false }, axisLabel: { color: t.muted, fontSize: 11, fontFamily: axisFont } },
        yAxis: { type: "value", name: yName, splitNumber: 4, axisLine: { show: false }, axisLabel: { color: t.muted, fontSize: 11, fontFamily: axisFont, formatter: (v) => formatWhiskerVal(v, metric) }, splitLine: { lineStyle: { color: t.grid, type: "dashed" } } },
        series: [{ name: "Weekday", type: "bar", barMaxWidth: 20, itemStyle: { color: V9.getSeriesColor(1) }, data: dowTotals }],
      },
    };
  }

  function buildWhiskerSeriesAndLegend(rows, t, todayOnly, showL24) {
    const stemColor = V9.getSeriesColor(1), avgColor = (t && Array.isArray(t.series) && t.series[0]) || V9.getSeriesColor(0), l24Color = V9.getSeriesColor(2);
    const avgLineData = rows.map((r) => (Number(r.active_days || 0) > 0 && Number(r.max || 0) > 0 ? finiteNum(r.avg ?? r.max, 0) : null));
    const avgSeries = {
      name: "Active Avg", type: "line", data: avgLineData, symbol: "circle", symbolSize: todayOnly ? 6 : 5, showSymbol: true,
      showAllSymbol: todayOnly ? true : "auto", connectNulls: false, itemStyle: { color: avgColor }, lineStyle: { color: avgColor, width: 2, type: "dashed" }, z: 3,
    };
    const avgLegend = { name: "Active Avg", icon: "path://M1,6.5H6V9.5H1ZM9,6.5H14V9.5H9Z", itemStyle: { color: avgColor, borderWidth: 0 } };
    if (todayOnly) return { colors: [avgColor], series: [avgSeries], legendData: [avgLegend] };
    const customData = rows.map((r, idx) => [idx, Number(r.min || 0), Number(r.avg || 0), Number(r.max || 0), Number(r.active_days || 0)]);
    const l24Data = rows.map((r) => (showL24 && r.last_24h != null && Number(r.last_24h) > 0 ? Number(r.last_24h) : null));
    const series = [
      {
        name: "Min–Max Range", type: "custom", itemStyle: { color: stemColor },
        renderItem: (_params, api) => {
          const xIdx = api.value(0), yMin = api.value(1), yAvg = api.value(2), yMax = api.value(3), obs = api.value(4);
          if (!obs || yMax <= 0) return null;
          const pMax = api.coord([xIdx, yMax]), pMin = api.coord([xIdx, yMin]), pAvg = api.coord([xIdx, yAvg]);
          return {
            type: "group",
            children: [
              { type: "line", shape: { x1: pMin[0], y1: pMin[1], x2: pMax[0], y2: pMax[1] }, style: { stroke: stemColor, lineWidth: 1.6 } },
              { type: "line", shape: { x1: pMax[0] - 4, y1: pMax[1], x2: pMax[0] + 4, y2: pMax[1] }, style: { stroke: stemColor, lineWidth: 1.6 } },
              { type: "line", shape: { x1: pMin[0] - 4, y1: pMin[1], x2: pMin[0] + 4, y2: pMin[1] }, style: { stroke: stemColor, lineWidth: 1.6 } },
              { type: "line", shape: { x1: pAvg[0] - 5, y1: pAvg[1], x2: pAvg[0] + 5, y2: pAvg[1] }, style: { stroke: avgColor, lineWidth: 2.5 } },
            ],
          };
        },
        encode: { x: 0, y: [1, 3] }, data: customData, z: 2,
      },
      avgSeries,
    ];
    const legendData = [{ name: "Min–Max Range", icon: "path://M3,1H11V2.6H8V13.4H11V15H3V13.4H6V2.6H3Z", itemStyle: { color: stemColor, borderWidth: 0 } }, avgLegend];
    if (showL24) {
      series.push({ name: "Last 24h", type: "scatter", symbol: "circle", symbolSize: 7, itemStyle: { color: l24Color, borderColor: t.surface, borderWidth: 1.2 }, data: l24Data, z: 4 });
      legendData.push({ name: "Last 24h", icon: "circle", itemStyle: { color: l24Color, borderColor: t.surface, borderWidth: 1 } });
    }
    return { colors: [stemColor, avgColor, l24Color], series, legendData };
  }

  function buildCadenceWhiskerOption(b, metric, t, cardW) {
    const opM = metric === "tokens" ? "tokens" : "steps";
    const hw = b && (b.hourly_whiskers || b.hourly_activity_whiskers), axisFont = V9.cssVar("--font-mono", "monospace");
    const mKey = opM, yName = opM, spanPrefix = formatSpanPrefix(b);
    if (!hw || !Array.isArray(hw.hours) || !Array.isArray(hw[mKey])) return buildCadenceFallbackOption(b, opM, t, axisFont, yName, spanPrefix);
    const rows = hw[mKey], hasL24Raw = Boolean(hw.has_last_24h);
    const actDays = Math.max(0, Math.round(finiteNum(hw.active_days_count ?? b?.kpis?.active_days ?? b?.period?.active_days, 0)));
    const todayOnly = actDays <= 1 || isSingleTodaySpan(b, hw, rows, actDays), showL24 = hasL24Raw && !todayOnly;
    const { colors, series, legendData } = buildWhiskerSeriesAndLegend(rows, t, todayOnly, showL24);
    const metricLbl = opM === "tokens" ? "Tokens" : "Steps";
    const opt = {
      color: colors, animation: false, independentXSpan: true, yUnit: `whiskers_${opM}`, backgroundColor: "transparent",
      legend: { show: true, top: 2, right: 8, itemWidth: 11, itemHeight: 11, data: legendData, textStyle: { color: t.sub, fontSize: 10, fontFamily: axisFont } },
      tooltip: {
        trigger: "axis", confine: true, backgroundColor: t.elev, borderColor: t.spine, textStyle: { color: t.text, fontSize: 12, fontFamily: axisFont },
        formatter: (params) => {
          const first = Array.isArray(params) ? params[0] : params, idx = first ? first.dataIndex : 0;
          const row = rows[idx] || {}, hLbl = hw.hours[idx] || `${String(idx).padStart(2, "0")}h`;
          if (!row.active_days) return `${hLbl} · No active sessions in window`;
          if (todayOnly) return `${hLbl} (${fmtActiveDays(row.active_days)})<br>${metricLbl}: ${formatWhiskerVal(row.avg ?? row.max, opM)}`;
          const base = `${hLbl} (${fmtActiveDays(row.active_days)})<br>Max: ${formatWhiskerVal(row.max, opM)} · Avg: ${formatWhiskerVal(row.avg, opM)} · Min: ${formatWhiskerVal(row.min, opM)}`;
          return showL24 && row.last_24h != null ? `${base}<br>Last 24h: ${formatWhiskerVal(row.last_24h, opM)}` : base;
        },
      },
      grid: { left: 54, right: 16, top: 34, bottom: 28, containLabel: false },
      xAxis: { type: "category", data: hw.hours, axisLine: { lineStyle: { color: t.spine } }, axisTick: { show: false }, axisLabel: { color: t.muted, fontSize: 11, fontFamily: axisFont, interval: cardW < 480 ? 3 : 1, hideOverlap: true } },
      yAxis: {
        type: "value", name: yName, nameGap: 10, nameTextStyle: { color: t.muted, fontSize: 11, fontFamily: axisFont }, splitNumber: 4,
        axisLine: { show: false }, axisLabel: { color: t.muted, fontSize: 11, fontFamily: axisFont, margin: 8, formatter: (v) => formatWhiskerVal(v, opM) },
        splitLine: { lineStyle: { color: t.grid, type: "dashed" } },
      },
      series,
    };
    const daysTxt = fmtActiveDays(actDays), subPrefix = spanPrefix ? `${spanPrefix} · ` : "";
    return {
      opt,
      subNote: todayOnly ? `${subPrefix}${daysTxt}` : `${subPrefix}${daysTxt} · Min / Avg / Max${showL24 ? " + Last 24h" : ""}`,
      footNote: todayOnly ? `Local clock (00h–23h) · Dash: Active Avg (${daysTxt})` : `Local clock (00h–23h) · Range: active-day Min–Max · Dash: Avg${showL24 ? " · Dot: Last 24h" : " · Past closed window"}`,
    };
  }

  function fmtUsdVal(val, opts) {
    if (V9.BillingMath?.fmtBillingUsd) return V9.BillingMath.fmtBillingUsd(val, opts);
    const usdStyle = String((opts && (opts.usdStyle || opts.style)) || V9.state?.usdStyle || "auto").trim().toLowerCase();
    const n = finiteNum(val, 0), abs = Math.abs(n), cents = Math.round(abs * 100), sign = n < 0 && cents > 0 ? "-" : "";
    if (typeof V9.fmtUsd === "function") {
      const raw = String(V9.fmtUsd(n, { usdStyle }) ?? "");
      if (usdStyle === "cents" && !/\.\d{2}(?:\s*USD)?$/.test(raw.trim())) {
        return `${sign}$${(cents / 100).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
      }
      return usdStyle === "compact" && /\.00$/.test(raw) ? raw.replace(/\.00$/, "") : raw;
    }
    if (usdStyle === "compact" && cents % 100 === 0) return `${sign}$${(cents / 100).toLocaleString("en-US")}`;
    return `${sign}$${(cents / 100).toFixed(2)}`;
  }

  function formatZeroSafe(val, opts) {
    if (V9.BillingMath?.formatZeroSafe) return V9.BillingMath.formatZeroSafe(val, opts);
    if (val === null || val === undefined || val === "" || typeof val === "boolean") return "—";
    const n = Number(val);
    if (!Number.isFinite(n)) return "—";
    const usdStyle = String((opts && (opts.usdStyle || opts.style)) || V9.state?.usdStyle || "auto").trim().toLowerCase();
    if (Math.round(Math.abs(n) * 100) === 0) return usdStyle === "cents" ? "$0.00" : "$0";
    return fmtUsdVal(n, opts);
  }

  function fmtTierUsdCell(val, isEst, opts) {
    const formatted = formatZeroSafe(val, opts);
    if (formatted === "—" || formatted === "$0" || formatted === "$0.00") return formatted;
    return `${isEst ? "~" : ""}${formatted}`;
  }

  function isCurrentTier(tier, activeProf) {
    if (V9.BillingMath?.isCurrentTier) return V9.BillingMath.isCurrentTier(tier, activeProf);
    if (tier?.is_current_plan === true || tier?.is_current === true || tier?.current === true || tier?.is_current_tier === true) return true;
    const ap = String(activeProf || "").toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^_|_$/g, "");
    const tid = String(tier?.id || "").toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^_|_$/g, "");
    if (!ap || !tid) return false;
    return ap === tid || (ap.includes("20x") && tid.includes("20x")) || (ap.includes("5x") && tid.includes("5x"))
      || (ap === "pro" && (tid === "google_ai_pro" || tid === "pro")) || (ap === "plus" && (tid === "google_ai_plus" || tid === "plus"));
  }

  function isInactiveTier(tier, isCur) {
    if (V9.BillingMath?.isInactiveTier) return V9.BillingMath.isInactiveTier(tier, isCur);
    if (isCur) return false;
    if (tier?.is_inactive === true) return true;
    const st = String(tier?.status || "").toLowerCase();
    return st === "inactive" || st === "disabled";
  }

  function computeBillingFallback(b) {
    const bc = b?.billing_comparison || {}, k = b?.kpis || {}, st = V9.state || {};
    const rawOvr = typeof V9.getBillingOverrides === "function" ? V9.getBillingOverrides() : (st.billingOverrides && typeof st.billingOverrides === "object" ? st.billingOverrides : null);
    const ovr = rawOvr && typeof rawOvr === "object" ? rawOvr : {};
    const ovrCredits = optNonNeg(ovr.creditsPurchasedUsd ?? ovr.credits_purchased_usd) ?? (!rawOvr ? optNonNeg(st.creditsPurchasedUsd) : null);
    const ovrPlan = optNonNeg(ovr.effectivePlanCostUsd ?? ovr.effective_plan_cost_usd) ?? (!rawOvr ? optNonNeg(st.effectivePlanCostUsd) : null);
    const ovrApi = optNonNeg(ovr.apiMeteredUsd ?? ovr.api_metered_usd);
    const usdStyle = String(ovr.usdStyle || st.usdStyle || "auto").trim().toLowerCase();
    const curUsd = round2(optNonNeg(bc.current_usage_usd ?? bc.api_retail_equivalent_usd ?? bc.est_api_retail_usd ?? bc.historical_usd ?? bc.promo_usd ?? k.window_cost_usd) ?? 0);
    const apiBase = round2(ovrApi != null ? ovrApi : (optNonNeg(bc.api_metered_usd) ?? 0));
    const stdUsd = round2(optNonNeg(bc.standard_usd ?? bc.forecast_usd) ?? curUsd);
    const monthsFactor = Math.max(1, finiteNum(bc.months_factor, Math.max(1, Math.round(finiteNum(bc.window_days ?? b?.period?.total_days, 30))) / 30));
    const activeProf = String(ovr.activeProfile || bc.active_profile || b?.quota_and_pools?.active_tier_profile || "");
    const tiers = (Array.isArray(bc.tiers) ? bc.tiers : []).map((t) => {
      const isCur = isCurrentTier(t, activeProf), spilloverUnavailable = !isCur && t.capacity_spillover_available === false;
      const basePlanMo = optNonNeg(t.plan_monthly_usd ?? t.monthly_usd);
      const basePlan = round2(optNonNeg(t.plan_usd ?? t.window_cost_usd ?? (basePlanMo != null ? basePlanMo * monthsFactor : null) ?? t.cost_usd) ?? 0);
      const planUsd = isCur && ovrPlan !== null ? round2(ovrPlan * monthsFactor) : basePlan;
      const planPerMonthUsd = isCur && ovrPlan !== null ? round2(ovrPlan) : round2(basePlanMo ?? (planUsd / monthsFactor));
      const creditsUsd = isCur ? round2(ovrCredits ?? optNonNeg(t.credits_usd ?? bc.credits_purchased_usd) ?? 0) : (spilloverUnavailable || t.credits_usd === null ? null : round2(optNonNeg(t.credits_usd) ?? 0));
      const creditsPerMonthUsd = isCur && ovrCredits !== null ? round2(ovrCredits / monthsFactor) : (creditsUsd === null || t.credits_per_month_usd === null || spilloverUnavailable ? null : round2(optNonNeg(t.credits_per_month_usd) ?? (creditsUsd / monthsFactor)));
      const apiUsd = isCur ? round2(ovrApi ?? optNonNeg(t.api_usd ?? t.api_overage_usd) ?? apiBase) : (spilloverUnavailable || t.api_usd === null || t.api_overage_usd === null ? null : round2(optNonNeg(t.api_usd ?? t.api_overage_usd) ?? apiBase));
      const apiPerMonthUsd = isCur && ovrApi != null ? round2(ovrApi / monthsFactor) : (apiUsd === null || t.api_overage_per_month_usd === null || spilloverUnavailable ? null : round2(optNonNeg(t.api_overage_per_month_usd) ?? (apiUsd / monthsFactor)));
      const grandTotalUsd = creditsUsd === null || apiUsd === null || spilloverUnavailable ? null : round2(planUsd + creditsUsd + apiUsd);
      const grandTotalPerMonthUsd = creditsPerMonthUsd === null || apiPerMonthUsd === null || spilloverUnavailable ? null : round2(planPerMonthUsd + creditsPerMonthUsd + apiPerMonthUsd);
      return { raw: t, id: String(t.id || ""), label: String(t.label || t.id || "Plan"), notes: String(t.notes || ""), isCurrent: isCur, isEstimated: !isCur, isInactive: isInactiveTier(t, isCur), spilloverUnavailable, quotaLoadPct: optNonNeg(t.quota_load_pct), planUsd, creditsUsd, apiUsd, grandTotalUsd, planPerMonthUsd, creditsPerMonthUsd, apiPerMonthUsd, grandTotalPerMonthUsd };
    });
    const cur = tiers.find((t) => t.isCurrent) || null;
    const activePlan = cur ? cur.planUsd : round2(ovrPlan != null ? ovrPlan * monthsFactor : (optNonNeg(bc.effective_plan_cost_usd ?? bc.active_plan_usd ?? bc.plan_monthly_usd) ?? 0));
    const activeCredits = cur ? (cur.creditsUsd ?? 0) : round2(ovrCredits ?? optNonNeg(bc.credits_purchased_usd) ?? 0);
    const activeApi = cur ? (cur.apiUsd ?? apiBase) : apiBase;
    const estApiOnlyUsd = !b?.project_scope && bc.est_api_only_usd != null && ovrApi == null
      ? round2(optNonNeg(bc.est_api_only_usd) ?? (Math.max(curUsd, stdUsd) + apiBase)) : round2(Math.max(curUsd, stdUsd) + activeApi);
    const actualSpend = round2(activePlan + activeCredits + activeApi), delta = round2(estApiOnlyUsd - actualSpend);
    const pctRound = estApiOnlyUsd > 0 ? Math.round((delta / estApiOnlyUsd) * 100) : null;
    return {
      usdStyle, tiers, currentTier: cur, activeProfile: activeProf, activePlanUsd: activePlan, creditsPurchasedUsd: activeCredits,
      apiMeteredUsd: activeApi, actualSpendUsd: actualSpend, estApiOnlyUsd, apiRetailValueUsd: round2(curUsd + activeApi),
      netSavingsUsd: delta, savingsPct: pctRound, savingsPctText: pctRound != null ? `${pctRound >= 0 ? "+" : ""}${pctRound}%` : "",
      isBreakEvenOrBetter: actualSpend > 0 ? delta >= 0 : estApiOnlyUsd > 0,
    };
  }

  function fmtLoadPct(pct) {
    if (pct == null || !Number.isFinite(Number(pct))) return "";
    const n = Number(pct);
    return Math.abs(n - Math.round(n)) < 0.05 ? `${Math.round(n)}%` : `${n.toFixed(1)}%`;
  }

  function normalizeRawRowForRender(tier, isCur) {
    if (tier && tier.planPerMonthUsd !== undefined) return tier;
    const t = tier && typeof tier === "object" ? tier : {};
    const months = Math.max(1, finiteNum(t.months_factor, 1)), spilloverUnavailable = !isCur && t.capacity_spillover_available === false;
    const planMo = round2(optNonNeg(t.plan_monthly_usd ?? t.monthly_usd) ?? ((optNonNeg(t.plan_usd ?? t.window_cost_usd ?? t.cost_usd) ?? 0) / months));
    const creditsMo = spilloverUnavailable || t.credits_per_month_usd === null || t.credits_usd === null ? null : round2(optNonNeg(t.credits_per_month_usd) ?? ((optNonNeg(t.credits_usd) ?? 0) / months));
    const apiMo = spilloverUnavailable || t.api_overage_per_month_usd === null || t.api_usd === null || t.api_overage_usd === null ? null : round2(optNonNeg(t.api_overage_per_month_usd) ?? ((optNonNeg(t.api_usd ?? t.api_overage_usd) ?? 0) / months));
    return {
      id: t.id, label: t.label || t.id || "Plan", notes: t.notes || "", quotaLoadPct: optNonNeg(t.quota_load_pct), spilloverUnavailable,
      planPerMonthUsd: planMo, creditsPerMonthUsd: creditsMo, apiPerMonthUsd: apiMo,
      grandTotalPerMonthUsd: creditsMo === null || apiMo === null || spilloverUnavailable ? null : round2(planMo + creditsMo + apiMo),
    };
  }

  function renderTierRow(tier, isCur, baseUsdOrOpts, inactiveIdx) {
    const opts = baseUsdOrOpts && typeof baseUsdOrOpts === "object" ? baseUsdOrOpts : undefined;
    const norm = normalizeRawRowForRender(tier, isCur), isInactive = Number(inactiveIdx) >= 0, isEst = !isCur;
    const cls = [isCur ? "is-solo" : "", isInactive ? "v9-billing-inactive-row is-collapsed" : ""].filter(Boolean).join(" ");
    const attrs = `${isInactive ? ` id="v9-billing-inactive-${inactiveIdx}" hidden` : ""} data-current="${isCur ? "true" : "false"}" data-tier-id="${esc(norm.id || "")}"`;
    const curPill = isCur ? `<span class="v9-tier-cur-pill">Current</span>` : "";
    const loadTxt = fmtLoadPct(norm.quotaLoadPct), subTxt = loadTxt ? `${loadTxt} load` : (norm.spilloverUnavailable ? "Quota N/A" : (norm.notes || ""));
    const subHtml = subTxt ? `<div class="v9-cell-sub">${esc(subTxt)}</div>` : "", estCls = isEst ? " v9-bill-est" : "";
    return `<tr class="${cls}"${attrs}><td><div class="v9-tier-head"><span class="v9-cell-main">${esc(norm.label)}</span>${curPill}</div>${subHtml}</td><td class="num v9-mono-num">${esc(fmtTierUsdCell(norm.planPerMonthUsd, false, opts))}</td><td class="num v9-mono-num${estCls}">${esc(fmtTierUsdCell(norm.creditsPerMonthUsd, isEst, opts))}</td><td class="num v9-mono-num${estCls}">${esc(fmtTierUsdCell(norm.apiPerMonthUsd, isEst, opts))}</td><td class="num v9-mono-num${estCls}"><strong>${esc(fmtTierUsdCell(norm.grandTotalPerMonthUsd, isEst, opts))}</strong></td></tr>`;
  }

  function sortTierList(list) {
    const rows = list.slice();
    if (!tierSort.key) return rows.sort((a, b) => Number(b.isCurrent) - Number(a.isCurrent));
    const key = tierSort.key, factor = tierSort.dir === "asc" ? 1 : -1;
    const f = { plan: "planPerMonthUsd", credits: "creditsPerMonthUsd", api: "apiPerMonthUsd", total: "grandTotalPerMonthUsd" }[key];
    return rows.map((t, idx) => ({ t, idx })).sort((a, b) => {
      if (key === "tier") {
        const cmp = String(a.t.label || a.t.id || "").localeCompare(String(b.t.label || b.t.id || ""), undefined, { numeric: true, sensitivity: "base" });
        return cmp !== 0 ? cmp * factor : a.idx - b.idx;
      }
      const av = a.t[f], bv = b.t[f];
      if (av == null && bv == null) return a.idx - b.idx;
      if (av == null || bv == null) return av == null ? 1 : -1;
      const cmp = Number(av) - Number(bv);
      return cmp !== 0 ? cmp * factor : a.idx - b.idx;
    }).map((x) => x.t);
  }

  function billingSortTh(key, innerHtml, cls, defDir) {
    const aria = tierSort.key === key ? ` aria-sort="${tierSort.dir === "asc" ? "ascending" : "descending"}"` : "";
    return `<th scope="col"${cls ? ` class="${cls}"` : ""}${aria}><button type="button" class="v9-th-sort" data-billing-sort="${key}" data-sort-table="billing_tiers" data-sort-key="${key}" data-billing-dir="${defDir}"><span class="v9-th-lbl">${innerHtml}</span>${SORT_SVG}</button></th>`;
  }

  function renderTierRows(tiers, fmtOpts) {
    const active = [], inactive = [];
    (Array.isArray(tiers) ? tiers : []).forEach((t) => (t.isInactive ? inactive : active).push(t));
    const sAct = sortTierList(active), sInact = sortTierList(inactive);
    const activeHtml = sAct.map((t) => renderTierRow(t, t.isCurrent, fmtOpts, -1)).join("");
    if (!sInact.length) return activeHtml;
    const ctrlIds = sInact.map((_, i) => `v9-billing-inactive-${i}`).join(" ");
    const summaryHtml = `<tr class="v9-billing-inactive-summary"><td colspan="5"><button type="button" class="v9-billing-toggle-btn" aria-expanded="false" aria-controls="${esc(ctrlIds)}" data-count="${sInact.length}">\u25B8 Inactive Tiers (${sInact.length})</button></td></tr>`;
    return `${activeHtml}${summaryHtml}${sInact.map((t, i) => renderTierRow(t, t.isCurrent, fmtOpts, i)).join("")}`;
  }

  function bindBillingToggle(bodyEl) {
    const btn = bodyEl.querySelector(".v9-billing-toggle-btn");
    if (btn) {
      const count = Number(btn.dataset.count || 0);
      btn.addEventListener("click", () => {
        const open = btn.getAttribute("aria-expanded") !== "true";
        btn.setAttribute("aria-expanded", open ? "true" : "false");
        btn.textContent = `${open ? "\u25BE" : "\u25B8"} Inactive Tiers (${count})`;
        bodyEl.querySelectorAll("tr.v9-billing-inactive-row").forEach((tr) => {
          tr.hidden = !open; tr.classList.toggle("is-collapsed", !open); tr.classList.toggle("is-expanded", open);
        });
      });
    }
    if (!bodyEl._v9SortClickBound && typeof bodyEl.addEventListener === "function") {
      bodyEl._v9SortClickBound = true;
      bodyEl.addEventListener("click", (ev) => {
        const sortBtn = ev?.target?.closest?.("[data-billing-sort], [data-sort-table='billing_tiers']");
        if (!sortBtn) return;
        const sortKey = sortBtn.getAttribute("data-sort-key") || sortBtn.getAttribute("data-billing-sort");
        const defDir = sortBtn.getAttribute("data-billing-dir") || "desc";
        if (!sortKey) return;
        const lblEl = sortBtn.querySelector?.(".v9-hide-narrow") || sortBtn.querySelector?.(".v9-th-lbl");
        const labelText = String((lblEl ? lblEl.textContent : sortBtn.textContent) || sortKey).replace(/\s+/g, " ").trim();
        if (tierSort.key === sortKey) tierSort.dir = tierSort.dir === "asc" ? "desc" : "asc";
        else { tierSort.key = sortKey; tierSort.dir = defDir === "asc" ? "asc" : "desc"; }
        const bundle = lastBillingBundle || V9.state?.bundle;
        if (bundle) renderBillingCard(bundle);
        const sel = `[data-sort-table="billing_tiers"][data-sort-key="${sortKey}"]`;
        const nextBtn = bodyEl.querySelector?.(sel) || (typeof document !== "undefined" ? document.querySelector?.(sel) : null);
        if (nextBtn && typeof nextBtn.focus === "function") nextBtn.focus({ preventScroll: true });
        const statusEl = typeof document !== "undefined" ? document.getElementById("v9SortStatus") : null;
        if (statusEl) {
          const dir = tierSort.dir === "asc" ? "ascending" : "descending";
          const tierCount = bodyEl.querySelectorAll?.("tbody tr[data-tier-id]")?.length || (Array.isArray(bundle?.billing_comparison?.tiers) ? bundle.billing_comparison.tiers.length : 0);
          statusEl.textContent = `${labelText} sorted ${dir}, ${tierCount} rows`;
        }
      });
    }
  }

  function ensureHeaderUsdBadge() {
    const titleEl = typeof document !== "undefined" ? document.getElementById("v9BillingTitle") : null;
    if (!titleEl || titleEl.querySelector?.("#v9BillingUsdBadge") || (typeof titleEl.innerHTML === "string" && titleEl.innerHTML.includes("v9BillingUsdBadge"))) return;
    if (typeof document.createElement === "function" && typeof titleEl.appendChild === "function") {
      const badge = document.createElement("span");
      badge.id = "v9BillingUsdBadge"; badge.className = "v9-billing-usd-badge"; badge.textContent = "USD";
      titleEl.appendChild(badge);
    } else if (typeof titleEl.innerHTML === "string") {
      titleEl.innerHTML = `${esc(titleEl.textContent || "Tier Billing")} <span id="v9BillingUsdBadge" class="v9-billing-usd-badge">USD</span>`;
    }
  }

  function renderBillingStatusBar(model, fmtOpts) {
    const curLabel = model.currentTier?.label || model.activeProfile || "Active Tier";
    const spendTxt = fmtUsdVal(model.actualSpendUsd, fmtOpts), estApiTxt = fmtUsdVal(model.estApiOnlyUsd, fmtOpts);
    const delta = round2(model.netSavingsUsd);
    const netTxt = V9.BillingMath?.fmtSignedDeltaUsd ? V9.BillingMath.fmtSignedDeltaUsd(delta, fmtOpts) : (Math.abs(delta) < 0.005 ? fmtUsdVal(0, fmtOpts) : `${delta >= 0 ? "+" : "-"}${fmtUsdVal(Math.abs(delta), fmtOpts)}`);
    const pctTxt = model.savingsPctText ? ` (${model.savingsPctText})` : "", okAttr = model.isBreakEvenOrBetter ? "true" : "false";
    return `<div class="v9-bill-reconcile v9-billing-status-bar"${model.isBreakEvenOrBetter ? "" : ' data-tone="warn"'}><span class="v9-billing-status-meta"><strong>${esc(curLabel)}</strong> · Spend <strong class="v9-mono-num">${esc(spendTxt)}</strong> · Est API-Only <strong class="v9-mono-num">${esc(estApiTxt)}</strong></span><span class="v9-kpi-mult-badge v9-billing-mult-pill" data-mult-ok="${okAttr}">Net Savings: ${esc(netTxt)}${esc(pctTxt)}</span></div>`;
  }

  function renderBillingCard(b) {
    const bodyEl = document.getElementById("v9BillingBody"), subEl = document.getElementById("v9BillingSub"), footEl = document.getElementById("v9BillingFoot");
    if (!bodyEl || !b) return;
    lastBillingBundle = b;
    ensureHeaderUsdBadge();
    const bc = b.billing_comparison || {}, k = b.kpis || {}, drift = b.model_drift_status || bc.drift_status || {};
    const dStatus = String(drift.status || "NOT_RUN"), dCount = finiteNum(drift.drift_count, 0), rawCheckedAt = drift.checked_at || drift.last_checked_at || "";
    const driftClock = rawCheckedAt && typeof V9.fmtClock === "function" ? String(V9.fmtClock(rawCheckedAt) || "").trim() : "";
    const clkSuffix = driftClock ? ` (${driftClock})` : "";
    const pillState = dStatus === "DRIFT_DETECTED" ? "warn" : (dStatus === "OK" ? "nominal" : "neutral");
    const pillLabel = dStatus === "OK" ? `0 drift${clkSuffix}` : (dStatus === "DRIFT_DETECTED" ? `${dCount} drift${clkSuffix}` : "Drift check pending");
    const spanTag = resolveSpanTag(b), actDays = Math.max(0, Math.round(finiteNum(k.active_days ?? bc.active_days ?? b?.period?.active_days, 0)));
    if (subEl) subEl.innerHTML = `<span class="v9-billing-span">${esc(`${spanTag ? `${spanTag} · ` : ""}${fmtActiveDays(actDays)}`)}</span> <span class="va-pill" data-variant="status" data-state="${esc(pillState)}">${esc(pillLabel)}</span>`;
    const model = V9.BillingMath?.computeBillingModel ? V9.BillingMath.computeBillingModel(b) : computeBillingFallback(b);
    const fmtOpts = { usdStyle: model.usdStyle }, tierRows = renderTierRows(model.tiers, fmtOpts);
    const ths = [
      billingSortTh("tier", '<span class="v9-hide-narrow">Tier &amp; Quota Load</span><span class="v9-show-narrow">Tier</span>', "", "asc"),
      billingSortTh("plan", "Plan", "num", "desc"),
      billingSortTh("credits", '<span class="v9-hide-narrow">+ Credits</span><span class="v9-show-narrow">+Cr</span>', "num", "desc"),
      billingSortTh("api", '<span class="v9-hide-narrow">+ API</span><span class="v9-show-narrow">+API</span>', "num", "desc"),
      billingSortTh("total", '<span class="v9-hide-narrow v9-hide-sm">Grand Total per Month</span><span class="v9-show-sm">Total per Mo</span><span class="v9-show-narrow">Total</span>', "num", "desc"),
    ].join("");
    bodyEl.innerHTML = `${renderBillingStatusBar(model, fmtOpts)}<div class="va-table-wrap v9-table-scroll" tabindex="0" role="region" aria-label="Subscription additive billing comparison"><table class="v9-table booktabs v9-billing-table" data-v9-table="billing_tiers"><colgroup><col class="v9-bill-col-tier" /><col class="v9-bill-col-plan" /><col class="v9-bill-col-credits" /><col class="v9-bill-col-api" /><col class="v9-bill-col-total" /></colgroup><thead><tr>${ths}</tr></thead><tbody>${tierRows || `<tr><td colspan="5" class="v9-cell-sub">Tier pricing loaded from catalog</td></tr>`}</tbody></table></div>`;
    bindBillingToggle(bodyEl);
    if (footEl) {
      const fList = Array.isArray(drift.findings) ? drift.findings : [], checkPfx = driftClock ? `${driftClock} check` : "Drift check";
      footEl.textContent = dCount > 0 && fList.length ? `${checkPfx}: ${fList[0].detail || drift.summary}` : `${String(drift.summary || "Monthly USD billing (Plan + Credits + API = Grand Total per Month). Non-active rows are ~estimates.")}`;
    }
  }

  if (typeof root.addEventListener === "function" && !V9._v9BillingListenersBound) {
    V9._v9BillingListenersBound = true;
    const onSettingsSync = () => { if (V9.state?.bundle && typeof document !== "undefined" && document.getElementById("v9BillingBody")) renderBillingCard(V9.state.bundle); };
    ["v9-billing-overrides-changed", "v9-billing-changed", "v9-usd-style-changed", "v9-settings-changed", "v9-display-prefs-changed"].forEach((evt) => root.addEventListener(evt, onSettingsSync));
  }

  V9.Billing = { buildCadenceWhiskerOption, renderBillingCard, renderTierRow, isCurrentTier };
})();
