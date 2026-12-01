/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 — Active-Day Hourly Min/Avg/Max Whiskers & Subscription Break-Even Card */
(() => {
  const V9 = (window.AgyV9 = window.AgyV9 || {});
  const rawEsc = (s) => String(s ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
  const esc = (s) => (V9.escHtml ? V9.escHtml(s) : rawEsc(s));

  function finiteNum(val, fallback = 0) {
    if (val == null || val === "" || typeof val === "boolean") return fallback;
    const n = Number(val);
    return Number.isFinite(n) ? n : fallback;
  }

  function formatCompactMetric(val) {
    const n = finiteNum(val, 0);
    if (Math.abs(n) >= 1000) return V9.fmtNum(n);
    return Math.abs(n - Math.round(n)) < 0.05 ? String(Math.round(n)) : n.toFixed(1);
  }

  function formatWhiskerVal(val, metric) {
    if (metric === "cost") return V9.fmtUsd(val);
    return V9.fmtNum(val);
  }

  function buildCadenceWhiskerOption(b, metric, t, cardW) {
    const hw = b && b.hourly_whiskers;
    const axisFont = V9.cssVar("--font-mono", "monospace");
    const mKey = metric === "cost" ? "cost" : (metric === "tokens" ? "tokens" : "steps");
    const yName = metric === "cost" ? "USD" : (metric === "tokens" ? "tokens" : "steps");

    if (!hw || !Array.isArray(hw.hours) || !Array.isArray(hw[mKey])) {
      const dowNames = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
      const dowTotals = new Array(7).fill(0);
      (b.heatmap_series || []).forEach((c) => {
        if (c.in_window && !c.future && c.weekday >= 0 && c.weekday < 7) {
          dowTotals[c.weekday] += Number(metric === "cost" ? c.cost_usd : (metric === "tokens" ? c.tokens : c.steps)) || 0;
        }
      });
      return {
        subNote: "Weekday summary",
        footNote: "Activity by weekday (fallback dataset)",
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

    const rows = hw[mKey];
    const hasL24 = Boolean(hw.has_last_24h);
    const actDays = Number(hw.active_days_count || 0);
    const customData = rows.map((r, idx) => [idx, Number(r.min || 0), Number(r.avg || 0), Number(r.max || 0), Number(r.active_days || 0)]);
    const avgLineData = rows.map((r) => (Number(r.active_days || 0) > 0 && Number(r.max || 0) > 0 ? Number(r.avg || 0) : null));
    const l24Data = rows.map((r) => (hasL24 && r.last_24h != null && Number(r.last_24h) > 0 ? Number(r.last_24h) : null));

    const stemColor = V9.getSeriesColor(1);
    const avgColor = V9.getSeriesColor(0);
    const l24Color = V9.getSeriesColor(2);

    const series = [
      {
        name: "Min–Max Range",
        type: "custom",
        itemStyle: { color: stemColor },
        renderItem: (_params, api) => {
          const xIdx = api.value(0);
          const yMin = api.value(1);
          const yAvg = api.value(2);
          const yMax = api.value(3);
          const obs = api.value(4);
          if (!obs || yMax <= 0) return null;
          const pMax = api.coord([xIdx, yMax]);
          const pMin = api.coord([xIdx, yMin]);
          const pAvg = api.coord([xIdx, yAvg]);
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
        encode: { x: 0, y: [1, 3] },
        data: customData,
        z: 2,
      },
      {
        name: "Active Avg",
        type: "line",
        data: avgLineData,
        symbol: "none",
        connectNulls: false,
        itemStyle: { color: avgColor },
        lineStyle: { color: avgColor, width: 1.4, type: "dashed" },
        z: 3,
      },
    ];
    if (hasL24) {
      series.push({
        name: "Last 24h",
        type: "scatter",
        symbol: "circle",
        symbolSize: 7,
        itemStyle: { color: l24Color, borderColor: t.surface, borderWidth: 1.2 },
        data: l24Data,
        z: 4,
      });
    }

    const legendData = [
      { name: "Min–Max Range", icon: "path://M3,1H11V2.6H8V13.4H11V15H3V13.4H6V2.6H3Z", itemStyle: { color: stemColor, borderWidth: 0 } },
      { name: "Active Avg", icon: "path://M1,6.5H6V9.5H1ZM9,6.5H14V9.5H9Z", itemStyle: { color: avgColor, borderWidth: 0 } },
    ];
    if (hasL24) {
      legendData.push({ name: "Last 24h", icon: "circle", itemStyle: { color: l24Color, borderColor: t.surface, borderWidth: 1 } });
    }
    const opt = {
      color: [stemColor, avgColor, l24Color],
      animation: false,
      independentXSpan: true,
      yUnit: `whiskers_${metric}`,
      backgroundColor: "transparent",
      legend: {
        show: true, top: 2, right: 8, itemWidth: 11, itemHeight: 11,
        data: legendData,
        textStyle: { color: t.sub, fontSize: 10, fontFamily: axisFont },
      },
      tooltip: {
        trigger: "axis",
        confine: true,
        backgroundColor: t.elev,
        borderColor: t.spine,
        textStyle: { color: t.text, fontSize: 12, fontFamily: axisFont },
        formatter: (params) => {
          const first = Array.isArray(params) ? params[0] : params;
          const idx = first ? first.dataIndex : 0;
          const row = rows[idx] || {};
          const hLbl = hw.hours[idx] || `${String(idx).padStart(2, "0")}h`;
          if (!row.active_days) return `${hLbl} · No active sessions in window`;
          const base = `${hLbl} (${row.active_days} active day${row.active_days === 1 ? "" : "s"})<br>`
            + `Max: ${formatWhiskerVal(row.max, metric)} · Avg: ${formatWhiskerVal(row.avg, metric)} · Min: ${formatWhiskerVal(row.min, metric)}`;
          return hasL24 && row.last_24h != null
            ? `${base}<br>Last 24h: ${formatWhiskerVal(row.last_24h, metric)}`
            : base;
        },
      },
      grid: { left: 54, right: 16, top: 34, bottom: 28, containLabel: false },
      xAxis: {
        type: "category", data: hw.hours,
        axisLine: { lineStyle: { color: t.spine } }, axisTick: { show: false },
        axisLabel: { color: t.muted, fontSize: 11, fontFamily: axisFont, interval: cardW < 480 ? 3 : 1, hideOverlap: true },
      },
      yAxis: {
        type: "value", name: yName, nameGap: 10,
        nameTextStyle: { color: t.muted, fontSize: 11, fontFamily: axisFont },
        splitNumber: 4,
        axisLine: { show: false },
        axisLabel: { color: t.muted, fontSize: 11, fontFamily: axisFont, margin: 8, formatter: (v) => formatWhiskerVal(v, metric) },
        splitLine: { lineStyle: { color: t.grid, type: "dashed" } },
      },
      series,
    };
    return {
      opt,
      subNote: `${actDays} active days · Min / Avg / Max${hasL24 ? " + Last 24h" : ""}`,
      footNote: `Local clock (00h–23h) · Range: active-day Min–Max · Dash: Avg${hasL24 ? " · Dot: Last 24h" : " · Past closed window"}`,
    };
  }

  function resolveRateComparison(bc, uc, k) {
    const rateCmp = uc.standard_rate_comparison && typeof uc.standard_rate_comparison === "object"
      ? uc.standard_rate_comparison : {};
    const fleetAvg = uc.fleet_session_averages && typeof uc.fleet_session_averages === "object"
      ? uc.fleet_session_averages : {};
    const histUsd = finiteNum(bc.historical_usd ?? k.window_cost_usd ?? rateCmp.promo_usd, 0);
    const foreUsd = finiteNum(bc.forecast_usd ?? k.forecast_cost_usd ?? rateCmp.standard_usd, histUsd);
    const promoUsd = finiteNum(bc.promo_usd, histUsd);
    const stdUsd = finiteNum(bc.standard_usd, foreUsd);
    const avgDay = finiteNum(bc.avg_usd_per_active_day ?? k.cost_per_day_usd, 0);

    const hasExplicitStd = bc.standard_usd != null || bc.promo_usd != null;
    const deltaPct = bc.standard_delta_pct != null
      ? finiteNum(bc.standard_delta_pct, 0)
      : (!hasExplicitStd && bc.forecast_delta_pct != null
        ? finiteNum(bc.forecast_delta_pct, 0)
        : (promoUsd > 0 && stdUsd !== promoUsd
          ? ((stdUsd - promoUsd) / promoUsd) * 100
          : finiteNum(rateCmp.standard_delta_pct, 0)));
    const stdSub = promoUsd > 0 && Math.abs(deltaPct) >= 0.5
      ? `${deltaPct >= 0 ? "+" : ""}${deltaPct.toFixed(0)}% vs intro rate`
      : "Standard API rates";

    const totTok = Math.max(0, finiteNum(rateCmp.total_tokens ?? fleetAvg.total_tokens ?? k.window_tokens, 0));
    const rawTokPerStd = finiteNum(rateCmp.tokens_per_standard_dollar, 0);
    const tokPerStd = rawTokPerStd > 0 ? rawTokPerStd : (stdUsd > 0 && totTok > 0 ? totTok / stdUsd : 0);
    return {
      promoUsd, stdUsd, avgDay, stdSub,
      tokPerStdVal: tokPerStd > 0 ? V9.fmtNum(tokPerStd) : "—",
      tokPerStdSub: totTok > 0 ? `${V9.fmtNum(totTok)} tok` : "No token volume",
    };
  }

  function resolveCleanSeamSummary(uc) {
    const fleet = uc.fleet_session_averages && typeof uc.fleet_session_averages === "object"
      ? uc.fleet_session_averages : null;
    const seamSteps = Math.max(1, Math.round(finiteNum(fleet?.clean_seam_steps ?? uc.clean_seam_steps, 320)));
    if (!fleet) return { val: `— / ${seamSteps}s`, sub: "Awaiting session rows" };
    const avgSteps = Math.max(0, finiteNum(fleet.avg_steps, 0));
    const avgFiles = Math.max(0, finiteNum(fleet.avg_touched_files, 0));
    const avgLines = Math.max(0, finiteNum(fleet.avg_diff_lines, 0));
    return {
      val: `${formatCompactMetric(avgSteps)} / ${seamSteps}s`,
      sub: `${formatCompactMetric(avgFiles)} files · ${formatCompactMetric(avgLines)} lines`,
    };
  }

  function resolveCalibratorSummary(uc) {
    const qp = uc.quota_projection && typeof uc.quota_projection === "object" ? uc.quota_projection : null;
    const wins = qp?.windows && typeof qp.windows === "object" ? qp.windows : {};
    const order = ["google.5h", "google.weekly", "partner.5h", "partner.weekly"];
    const keys = [...order.filter((k) => wins[k]), ...Object.keys(wins).filter((k) => !order.includes(k))];
    const calibrated = [];
    let anyAwaiting = qp?.calibration_status === "AWAITING_DELTA";
    let totalSamples = 0;

    keys.forEach((wk) => {
      const w = wins[wk];
      if (!w || typeof w !== "object") return;
      totalSamples += Math.max(0, finiteNum(w.samples, 0));
      if (w.calibration_status === "AWAITING_DELTA") anyAwaiting = true;
      const left = w.projected_clean_sessions_left;
      if (w.calibration_status === "CALIBRATED" && left != null && Number.isFinite(Number(left))) {
        calibrated.push({ key: wk, w, left: Math.max(0, Math.round(Number(left))) });
      }
    });

    if (!calibrated.length || qp?.calibration_status === "UNINITIALIZED") {
      return {
        val: "Awaiting first % delta",
        sub: anyAwaiting ? "Baseline captured · 0 deltas" : (totalSamples > 0 ? "Calibrating local deltas" : "No quota deltas yet"),
      };
    }
    calibrated.sort((a, b) => a.left - b.left);
    const lead = calibrated[0];
    const poolRaw = String(lead.w.pool || (lead.key.startsWith("partner") ? "partner" : "google")).toLowerCase();
    const poolLbl = poolRaw.includes("partner") || poolRaw.includes("claude") ? "Partner" : "Google";
    const winLbl = String(lead.w.window || (lead.key.includes("weekly") ? "weekly" : "5h"));
    const rate = finiteNum(lead.w.pct_per_clean_session, 0);
    const rateTxt = rate > 0 ? ` · ${rate < 1 ? rate.toFixed(2) : rate.toFixed(1)}%/sess` : "";
    return { val: `~${lead.left} clean sess left`, sub: `${poolLbl} ${winLbl}${rateTxt}` };
  }

  function isCurrentTier(tier, activeProf) {
    if (tier?.is_current_plan === true || tier?.is_current === true || tier?.current === true) return true;
    const ap = String(activeProf || "").toLowerCase();
    const tid = String(tier?.id || "").toLowerCase();
    if (!ap || !tid) return false;
    return (ap.includes("20x") && tid.includes("20x"))
      || (ap.includes("5x") && tid.includes("5x"))
      || ap === tid;
  }

  function isInactiveTier(tier, isCur) {
    if (isCur) return false;
    if (tier?.is_inactive === true || tier?.inactive === true || tier?.unconfigured === true) return true;
    if (tier?.is_active === false || tier?.active === false || tier?.enabled === false || tier?.configured === false) return true;
    const status = String(tier?.status || "").toLowerCase();
    if (status === "inactive" || status === "unconfigured" || status === "disabled") return true;
    const cost = finiteNum(tier?.window_cost_usd ?? tier?.monthly_usd ?? tier?.cost_usd ?? tier?.spend_usd ?? tier?.cost, 0);
    const steps = finiteNum(tier?.steps ?? tier?.calls ?? tier?.actual_calls ?? tier?.sessions ?? tier?.tokens, 0);
    return cost <= 0 && steps <= 0;
  }

  function renderTierRow(tier, isCur, baseUsd, inactiveIdx) {
    const fmtExactUsd = (val) => `$${Math.abs(finiteNum(val, 0)).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
    const subWin = finiteNum(tier?.window_cost_usd ?? tier?.monthly_usd ?? tier?.cost_usd ?? tier?.spend_usd ?? tier?.cost, 0);
    const rawMult = finiteNum(tier?.value_multiplier, 0);
    const mult = rawMult > 0 ? rawMult : (subWin > 0 ? baseUsd / subWin : 0);
    const net = tier?.net_savings_usd != null ? finiteNum(tier.net_savings_usd, 0) : (baseUsd - subWin);
    const netCls = net >= 0 ? "v9-delta-pos" : "v9-delta-neg";
    const isInactive = inactiveIdx >= 0;
    const cls = [isCur ? "is-solo" : "", isInactive ? "v9-billing-inactive-row is-collapsed" : ""].filter(Boolean).join(" ");
    const attrs = isInactive ? ` id="v9-billing-inactive-${inactiveIdx}" hidden` : "";
    return `<tr class="${cls}"${attrs}>
      <td><span class="v9-cell-main">${esc(tier?.label)}</span><div class="v9-cell-sub">${esc(tier?.notes || "")}</div></td>
      <td class="num v9-mono-num">${esc(fmtExactUsd(subWin))}</td>
      <td class="num v9-mono-num"><span class="${netCls}">${net >= 0 ? "+" : "-"}${esc(V9.fmtUsd(Math.abs(net)))}</span></td>
      <td class="num v9-mono-num"><strong>${esc(mult.toFixed(1))}x</strong></td>
    </tr>`;
  }

  function renderTierRows(tiers, activeProf, baseUsd) {
    const active = [];
    const inactive = [];
    tiers.forEach((tier) => {
      const isCur = isCurrentTier(tier, activeProf);
      if (isInactiveTier(tier, isCur)) inactive.push({ tier, isCur });
      else active.push({ tier, isCur });
    });
    active.sort((a, b) => Number(b.isCur) - Number(a.isCur));
    const activeHtml = active.map(({ tier, isCur }) => renderTierRow(tier, isCur, baseUsd, -1)).join("");
    if (!inactive.length) return activeHtml;
    const ctrlIds = inactive.map((_, i) => `v9-billing-inactive-${i}`).join(" ");
    const summaryHtml = `<tr class="v9-billing-inactive-summary"><td colspan="4"><button type="button" class="v9-billing-toggle-btn" aria-expanded="false" aria-controls="${esc(ctrlIds)}" data-count="${inactive.length}">\u25B8 Inactive Tiers (${inactive.length})</button></td></tr>`;
    const inactiveHtml = inactive.map(({ tier, isCur }, i) => renderTierRow(tier, isCur, baseUsd, i)).join("");
    return `${activeHtml}${summaryHtml}${inactiveHtml}`;
  }

  function bindBillingToggle(bodyEl) {
    const btn = bodyEl.querySelector(".v9-billing-toggle-btn");
    if (!btn) return;
    const count = Number(btn.dataset.count || 0);
    btn.addEventListener("click", () => {
      const open = btn.getAttribute("aria-expanded") !== "true";
      btn.setAttribute("aria-expanded", open ? "true" : "false");
      btn.textContent = `${open ? "\u25BE" : "\u25B8"} Inactive Tiers (${count})`;
      bodyEl.querySelectorAll("tr.v9-billing-inactive-row").forEach((tr) => {
        tr.hidden = !open;
        tr.classList.toggle("is-collapsed", !open);
        tr.classList.toggle("is-expanded", open);
      });
    });
  }

  function renderBillingCard(b) {
    const bodyEl = document.getElementById("v9BillingBody");
    const subEl = document.getElementById("v9BillingSub");
    const footEl = document.getElementById("v9BillingFoot");
    if (!bodyEl || !b) return;
    const bc = b.billing_comparison || {};
    const k = b.kpis || {};
    const uc = b.usage_calibrator && typeof b.usage_calibrator === "object" ? b.usage_calibrator : {};
    const drift = b.model_drift_status || bc.drift_status || {};
    const dStatus = String(drift.status || "NOT_RUN");
    const dCount = finiteNum(drift.drift_count, 0);
    const pillState = dStatus === "DRIFT_DETECTED" ? "warn" : (dStatus === "OK" ? "nominal" : "neutral");
    const pillLabel = dStatus === "OK" ? "0 drift (01:45)" : (dStatus === "DRIFT_DETECTED" ? `${dCount} drift (01:45)` : "Drift check pending");

    if (subEl) {
      subEl.innerHTML = `<span class="va-pill" data-variant="status" data-state="${esc(pillState)}">${esc(pillLabel)}</span>`;
    }

    const rate = resolveRateComparison(bc, uc, k);
    const seam = resolveCleanSeamSummary(uc);
    const cal = resolveCalibratorSummary(uc);

    const uIn = Math.max(0, finiteNum(k.uncached_input_tokens, 0));
    const cIn = Math.max(0, finiteNum(k.cached_input_tokens, 0));
    const oTok = Math.max(0, finiteNum(k.output_tokens, 0));
    const totSplit = Math.max(1, uIn + cIn + oTok);
    const uPct = Math.round((uIn / totSplit) * 100);
    const cPct = Math.round((cIn / totSplit) * 100);
    const oPct = Math.max(0, 100 - uPct - cPct);
    const tierRows = renderTierRows(Array.isArray(bc.tiers) ? bc.tiers : [], String(bc.active_profile || ""), rate.promoUsd);

    bodyEl.innerHTML = `
      <div class="v9-billing-kpis">
        <div class="v9-billing-kpi">
          <div class="v9-billing-lbl">Est. API Retail</div>
          <div class="v9-billing-val v9-mono-num">${esc(V9.fmtUsd(rate.promoUsd))}</div>
          <div class="v9-billing-sub">${esc(V9.fmtUsd(rate.avgDay))}/act-d</div>
        </div>
        <div class="v9-billing-kpi">
          <div class="v9-billing-lbl">Standard Rate Value</div>
          <div class="v9-billing-val v9-mono-num">${esc(V9.fmtUsd(rate.stdUsd))}</div>
          <div class="v9-billing-sub">${esc(rate.stdSub)}</div>
        </div>
        <div class="v9-billing-kpi">
          <div class="v9-billing-lbl">Token Billing Split</div>
          <div class="v9-billing-val v9-mono-num">${esc(cPct)}% cache</div>
          <div class="v9-billing-sub">${esc(uPct)}% in · ${esc(oPct)}% out</div>
        </div>
        <div class="v9-billing-kpi">
          <div class="v9-billing-lbl">Tokens / Std $</div>
          <div class="v9-billing-val v9-mono-num">${esc(rate.tokPerStdVal)}</div>
          <div class="v9-billing-sub">${esc(rate.tokPerStdSub)}</div>
        </div>
        <div class="v9-billing-kpi">
          <div class="v9-billing-lbl">Clean Seam Avg</div>
          <div class="v9-billing-val v9-mono-num">${esc(seam.val)}</div>
          <div class="v9-billing-sub">${esc(seam.sub)}</div>
        </div>
        <div class="v9-billing-kpi">
          <div class="v9-billing-lbl">Local Calibrator</div>
          <div class="v9-billing-val v9-mono-num">${esc(cal.val)}</div>
          <div class="v9-billing-sub">${esc(cal.sub)}</div>
        </div>
      </div>
      <div class="va-table-wrap v9-table-scroll" tabindex="0" role="region" aria-label="Subscription break-even comparison">
        <table class="v9-table booktabs">
          <thead><tr><th scope="col">Subscription Tier</th><th scope="col" class="num">Window Sub</th><th scope="col" class="num">API Savings</th><th scope="col" class="num">Value</th></tr></thead>
          <tbody>${tierRows || `<tr><td colspan="4" class="v9-cell-sub">Tier pricing loaded from catalog</td></tr>`}</tbody>
        </table>
      </div>`;
    bindBillingToggle(bodyEl);

    if (footEl) {
      const fList = Array.isArray(drift.findings) ? drift.findings : [];
      footEl.textContent = dCount > 0 && fList.length
        ? `01:45 AM check: ${fList[0].detail || drift.summary}`
        : `${String(drift.summary || "Effective-dated integer micro-USD billing across cached + uncached tokens.")}`;
    }
  }

  V9.Billing = { buildCadenceWhiskerOption, renderBillingCard };
})();
