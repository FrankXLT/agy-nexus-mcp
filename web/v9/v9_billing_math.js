/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 -- Deterministic Additive Billing Math & Live Override Reconciliation (USD-only) */
(() => {
  const root = typeof window !== "undefined" ? window : globalThis;
  const V9 = (root.AgyV9 = root.AgyV9 || root.V9 || {});
  root.V9 = root.V9 || V9;

  const TIER_SCALE_20X = { google_ai_ultra_20x: 1, google_ai_ultra_5x: 4, google_ai_pro: 20, google_ai_plus: 100 };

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
  const round1 = (n) => Math.round(finiteNum(n, 0) * 10) / 10;
  const normSlug = (raw) => String(raw || "").toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^_|_$/g, "");

  function resolveUsdStyle(opts) {
    const raw = String((opts && (opts.usdStyle || opts.style)) || V9.state?.usdStyle || "auto").trim().toLowerCase();
    return raw === "cents" || raw === "compact" ? raw : "auto";
  }

  function fmtBillingUsd(val, opts) {
    const usdStyle = resolveUsdStyle(opts);
    const n = finiteNum(val, 0), abs = Math.abs(n), cents = Math.round(abs * 100), sign = n < 0 && cents > 0 ? "-" : "";
    if (typeof V9.fmtUsd === "function") {
      const raw = String(V9.fmtUsd(n, { style: usdStyle, usdStyle }) ?? "");
      if (usdStyle === "cents" && !/\.\d{2}(?:\s*USD)?$/.test(raw.trim())) {
        return `${sign}$${(cents / 100).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
      }
      if (usdStyle === "compact" && /\.00$/.test(raw)) return raw.replace(/\.00$/, "");
      return raw;
    }
    if ((usdStyle === "compact" || (usdStyle === "auto" && abs >= 100)) && cents % 100 === 0) {
      return `${sign}$${(cents / 100).toLocaleString("en-US")}`;
    }
    return `${sign}$${(cents / 100).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
  }

  function formatZeroSafe(val, opts) {
    if (val === null || val === undefined || val === "" || typeof val === "boolean") return "\u2014";
    const n = Number(val);
    if (!Number.isFinite(n)) return "\u2014";
    if (Math.round(Math.abs(n) * 100) === 0) {
      return resolveUsdStyle(opts) === "cents" ? "$0.00" : "$0";
    }
    return fmtBillingUsd(n, opts);
  }

  function fmtSignedDeltaUsd(val, opts) {
    const n = round2(val);
    return Math.abs(n) < 0.005 ? fmtBillingUsd(0, opts) : `${n >= 0 ? "+" : "-"}${fmtBillingUsd(Math.abs(n), opts)}`;
  }

  function matchProfileToken(tierId, profile) {
    const ap = normSlug(profile), tid = normSlug(tierId);
    if (!ap || !tid) return false;
    return ap === tid
      || (ap.includes("20x") && tid.includes("20x")) || (ap.includes("5x") && tid.includes("5x"))
      || ((ap === "pro" || ap === "1x" || ap === "google_ai_pro") && (tid === "google_ai_pro" || tid === "pro"))
      || ((ap === "plus" || ap === "2x_free" || ap === "google_ai_plus") && (tid === "google_ai_plus" || tid === "plus"));
  }

  function isCurrentTier(tier, activeProf, activeTierId, forceProfile) {
    if (forceProfile && activeProf) return matchProfileToken(tier?.id, activeProf);
    if (tier?.is_current_plan === true || tier?.is_current === true || tier?.current === true || tier?.is_current_tier === true) return true;
    return matchProfileToken(tier?.id, activeTierId) || matchProfileToken(tier?.id, activeProf);
  }

  function isInactiveTier(tier, isCur) {
    if (isCur) return false;
    if (tier?.is_inactive === true) return true;
    const status = String(tier?.status || "").toLowerCase();
    return status === "inactive" || status === "disabled";
  }

  function tierCapacityScale(tier) {
    const explicit = optNonNeg(tier?.capacity_scale_from_20x);
    if (explicit !== null && explicit > 0) return explicit;
    const tid = normSlug(tier?.id);
    if (TIER_SCALE_20X[tid]) return TIER_SCALE_20X[tid];
    if (tid.includes("20x")) return 1;
    if (tid.includes("5x")) return 4;
    if (tid.includes("pro")) return 20;
    return tid.includes("plus") ? 100 : 1;
  }

  function resolveBillingOverrides(overridesArg) {
    let raw = overridesArg && typeof overridesArg === "object" ? overridesArg : null;
    const hasGetter = typeof V9.getBillingOverrides === "function";
    if (!raw && hasGetter) {
      try { raw = V9.getBillingOverrides(); } catch (_e) { raw = null; }
    }
    const st = V9.state && typeof V9.state === "object" ? V9.state : null;
    if (!raw && st && typeof st.billingOverrides === "object") raw = st.billingOverrides;
    const src = raw && typeof raw === "object" ? raw : {};
    let credits = optNonNeg(src.creditsPurchasedUsd ?? src.credits_purchased_usd);
    let plan = optNonNeg(src.effectivePlanCostUsd ?? src.effective_plan_cost_usd);
    if (!raw && st) {
      const stCred = optNonNeg(st.creditsPurchasedUsd);
      if (stCred !== null) credits = stCred;
      const stPlan = optNonNeg(st.effectivePlanCostUsd);
      if (stPlan !== null) plan = stPlan;
    }
    const rawStyle = String(src.usdStyle ?? src.usd_style ?? st?.usdStyle ?? "").trim().toLowerCase();
    return {
      creditsPurchasedUsd: credits,
      effectivePlanCostUsd: plan,
      apiMeteredUsd: optNonNeg(src.apiMeteredUsd ?? src.api_metered_usd),
      activeProfile: String(src.activeProfile ?? src.active_profile ?? "").trim(),
      usdStyle: rawStyle === "cents" || rawStyle === "compact" || rawStyle === "auto" ? rawStyle : "",
    };
  }

  function normalizeTierRow(tier, ctx) {
    const t = tier && typeof tier === "object" ? tier : {}, c = ctx || {}, ovr = c.overrides || {};
    const monthsFactor = Math.max(1, finiteNum(c.monthsFactor, 1));
    const isCur = Boolean(c.isCurrent), isInactive = isInactiveTier(t, isCur);
    const spilloverUnavailable = !isCur && t.capacity_spillover_available === false;
    const rawPlanMo = optNonNeg(t.plan_monthly_usd ?? t.monthly_usd);
    const basePlanUsd = round2(optNonNeg(t.plan_usd ?? t.window_cost_usd ?? (rawPlanMo != null ? rawPlanMo * monthsFactor : null) ?? t.cost_usd) ?? 0);
    const planUsd = isCur && ovr.effectivePlanCostUsd != null ? round2(ovr.effectivePlanCostUsd * monthsFactor) : basePlanUsd;
    const planPerMonthUsd = isCur && ovr.effectivePlanCostUsd != null ? round2(ovr.effectivePlanCostUsd) : round2(rawPlanMo ?? (planUsd / monthsFactor));

    const rawCredits = optNonNeg(t.credits_usd), rawCreditsMo = optNonNeg(t.credits_per_month_usd);
    const creditsUsd = isCur
      ? round2(ovr.creditsPurchasedUsd ?? rawCredits ?? optNonNeg(c.bcCreditsUsd) ?? 0)
      : (spilloverUnavailable || t.credits_usd === null ? null : round2(rawCredits ?? 0));
    const creditsPerMonthUsd = isCur && ovr.creditsPurchasedUsd != null
      ? round2(ovr.creditsPurchasedUsd / monthsFactor)
      : (creditsUsd === null || t.credits_per_month_usd === null || spilloverUnavailable
        ? null : round2(rawCreditsMo ?? (creditsUsd / monthsFactor)));

    const fallbackApi = round2(finiteNum(c.apiMeteredBaseUsd, 0));
    const rawApi = optNonNeg(t.api_usd ?? t.api_overage_usd), rawApiMo = optNonNeg(t.api_overage_per_month_usd);
    const apiUsd = isCur
      ? round2(ovr.apiMeteredUsd ?? rawApi ?? fallbackApi)
      : (spilloverUnavailable || t.api_usd === null || t.api_overage_usd === null ? null : round2(rawApi ?? fallbackApi));
    const apiPerMonthUsd = isCur && ovr.apiMeteredUsd != null
      ? round2(ovr.apiMeteredUsd / monthsFactor)
      : (apiUsd === null || t.api_overage_per_month_usd === null || spilloverUnavailable
        ? null : round2(rawApiMo ?? (apiUsd / monthsFactor)));

    const hasAdditive = t.plan_usd != null || t.credits_usd != null || t.api_usd != null || t.api_overage_usd != null || isCur;
    const grandTotalUsd = creditsUsd === null || apiUsd === null || spilloverUnavailable
      ? null
      : (!hasAdditive && t.grand_total_usd != null ? round2(optNonNeg(t.grand_total_usd) ?? (planUsd + creditsUsd + apiUsd)) : round2(planUsd + creditsUsd + apiUsd));
    const grandTotalPerMonthUsd = creditsPerMonthUsd === null || apiPerMonthUsd === null || spilloverUnavailable
      ? null : round2(planPerMonthUsd + creditsPerMonthUsd + apiPerMonthUsd);

    let quotaLoadPct = optNonNeg(t.quota_load_pct);
    if (quotaLoadPct !== null) quotaLoadPct = round1(quotaLoadPct);
    else if (!spilloverUnavailable && c.base20xLoadPct != null && c.base20xLoadPct > 0) {
      quotaLoadPct = Math.max(0.1, round1(c.base20xLoadPct * tierCapacityScale(t)));
    } else if (!spilloverUnavailable && c.base20xLoadPct === 0) quotaLoadPct = 0;

    return {
      raw: t, id: String(t.id || ""), label: String(t.label || t.id || "Plan"), notes: String(t.notes || ""),
      isCurrent: isCur, isEstimated: !isCur, isInactive, spilloverUnavailable, quotaLoadPct,
      planUsd, creditsUsd, apiUsd, grandTotalUsd, planPerMonthUsd, creditsPerMonthUsd, apiPerMonthUsd, grandTotalPerMonthUsd,
      excludedModels: Array.isArray(t.excluded_models) ? t.excluded_models : [],
      excludedRetailUsd: round2(optNonNeg(t.excluded_models_retail_usd) ?? 0),
    };
  }

  function buildSummaryTiles(m, opts) {
    const fmt = (v) => fmtBillingUsd(v, opts), fmtZ = (v) => formatZeroSafe(v, opts);
    const spendSub = `${fmtZ(m.activePlanUsd)} + ${fmtZ(m.creditsPurchasedUsd)} cr + ${fmtZ(m.apiMeteredUsd)} API`;
    return [
      { key: "current_usage", label: "Current Usage", valueText: fmt(m.currentUsageUsd), subText: `${fmt(m.avgPerActiveDay)}/act-d`, toneClass: "" },
      { key: "market_value", label: "Market Value", valueText: fmt(m.marketValueUsd), subText: "IDE + metered API", toneClass: "" },
      { key: "actual_spend", label: "Your Actual Spend", valueText: fmt(m.actualSpendUsd), subText: spendSub, toneClass: "" },
      {
        key: "net_savings", label: "Net Savings vs API",
        pctText: m.savingsPctText, pctOk: m.isBreakEvenOrBetter,
        valueText: fmtSignedDeltaUsd(m.netSavingsUsd, opts), subText: m.savingsSub,
        toneClass: m.netSavingsUsd >= 0 ? "v9-delta-pos" : "v9-delta-neg",
      },
    ];
  }

  function resolveRateCardMarketSum(b, hb, pb, isScoped) {
    const rcList = isScoped
      ? ([pb.model_rate_card, b.project_scope?.billing?.model_rate_card, b.model_rate_card].find((a) => Array.isArray(a) && a.length) || [])
      : ([hb.model_rate_card, b.model_rate_card].find((a) => Array.isArray(a) && a.length) || []);
    if (!rcList.length || !rcList.some((r) => r && optNonNeg(r.market_value_usd) !== null)) return null;
    return round2(rcList.reduce((s, r) => s + (optNonNeg(r?.market_value_usd) ?? 0), 0));
  }

  function computeBillingModel(bundle, opts) {
    const b = bundle && typeof bundle === "object" ? bundle : {};
    const bc = b.billing_comparison && typeof b.billing_comparison === "object" ? b.billing_comparison : {};
    const hb = b.home_billing && typeof b.home_billing === "object" ? b.home_billing : {};
    const hbSum = hb.summary && typeof hb.summary === "object" ? hb.summary : {};
    const pb = b.project_billing && typeof b.project_billing === "object" ? b.project_billing : {};
    const k = b.kpis && typeof b.kpis === "object" ? b.kpis : {};
    const ovr = resolveBillingOverrides(opts && opts.overrides, bc.credits_purchased_usd);
    const usdStyle = resolveUsdStyle({ usdStyle: (opts && opts.usdStyle) || ovr.usdStyle });
    const fmtOpts = { usdStyle }, isScoped = Boolean(b.project_scope);

    const currentUsageUsd = isScoped
      ? round2(optNonNeg(bc.historical_usd ?? bc.promo_usd ?? k.window_cost_usd ?? bc.current_usage_usd ?? bc.api_retail_equivalent_usd) ?? 0)
      : round2(optNonNeg(bc.current_usage_usd ?? bc.api_retail_equivalent_usd ?? bc.est_api_retail_usd ?? hbSum.api_retail_value_usd ?? bc.historical_usd ?? bc.promo_usd ?? k.window_cost_usd) ?? 0);
    const baseApiFromBundle = optNonNeg(bc.api_metered_usd ?? hbSum.direct_api_usd ?? hb.direct_api_usd) ?? 0;
    const apiMeteredBaseUsd = round2(ovr.apiMeteredUsd != null ? ovr.apiMeteredUsd : baseApiFromBundle);
    const stdBase = round2(optNonNeg(bc.standard_usd ?? bc.forecast_usd) ?? currentUsageUsd);

    const actDays = Math.max(1, Math.round(finiteNum(k.active_days ?? bc.active_days ?? b.period?.active_days, 1)));
    const avgPerActiveDay = round2(optNonNeg(bc.avg_usd_per_active_day ?? k.cost_per_day_usd) ?? (currentUsageUsd / actDays));
    const winDays = Math.max(1, Math.round(finiteNum(bc.window_days ?? b.period?.total_days, 30)));
    const monthsFactor = Math.max(1, finiteNum(bc.months_factor, winDays / 30));
    const base20xLoadPct = optNonNeg(bc.base_20x_load_pct);

    const activeProf = ovr.activeProfile || String(bc.active_profile || b.quota_and_pools?.active_tier_profile || "");
    const activeTierId = String(bc.active_tier_id || "");
    const tiers = (Array.isArray(bc.tiers) ? bc.tiers : []).map((t) => normalizeTierRow(t, {
      isCurrent: isCurrentTier(t, activeProf, activeTierId, Boolean(ovr.activeProfile)),
      overrides: ovr, bcCreditsUsd: bc.credits_purchased_usd, apiMeteredBaseUsd, base20xLoadPct, currentUsageUsd, monthsFactor,
    }));

    const currentTier = tiers.find((t) => t.isCurrent) || null;
    const activePlanUsd = currentTier ? currentTier.planUsd : round2(ovr.effectivePlanCostUsd != null ? ovr.effectivePlanCostUsd * monthsFactor : (optNonNeg(bc.effective_plan_cost_usd ?? bc.active_plan_usd ?? bc.plan_monthly_usd) ?? 0));
    const creditsPurchasedUsd = currentTier ? (currentTier.creditsUsd ?? 0) : round2(ovr.creditsPurchasedUsd ?? optNonNeg(bc.credits_purchased_usd) ?? 0);
    const apiMeteredUsd = currentTier ? (currentTier.apiUsd ?? apiMeteredBaseUsd) : apiMeteredBaseUsd;
    const estApiOnlyUsd = !isScoped && bc.est_api_only_usd != null && ovr.apiMeteredUsd == null
      ? round2(optNonNeg(bc.est_api_only_usd) ?? (Math.max(currentUsageUsd, stdBase) + apiMeteredBaseUsd))
      : round2(Math.max(currentUsageUsd, stdBase) + apiMeteredUsd);

    const rcMktSum = resolveRateCardMarketSum(b, hb, pb, isScoped);
    const canonMktBase = !isScoped
      ? (optNonNeg(hbSum.market_value_usd ?? hb.market_value_usd) ?? rcMktSum ?? optNonNeg(bc.market_value_usd))
      : optNonNeg(pb.market_value_usd ?? b.project_scope?.billing?.market_value_usd ?? rcMktSum ?? bc.market_value_usd);
    const apiAdj = ovr.apiMeteredUsd != null || (currentTier && currentTier.apiUsd != null) ? round2(apiMeteredUsd - baseApiFromBundle) : 0;
    const marketValueUsd = canonMktBase != null ? round2(Math.max(0, canonMktBase + apiAdj)) : round2(currentUsageUsd + apiMeteredUsd);
    const apiRetailValueUsd = marketValueUsd;
    const apiRetailUsd = marketValueUsd;
    const actualSpendUsd = round2(activePlanUsd + creditsPurchasedUsd + apiMeteredUsd);
    const netSavingsUsd = round2(marketValueUsd - actualSpendUsd);
    const savingsPct = marketValueUsd > 0 ? Math.round((netSavingsUsd / marketValueUsd) * 100) : null;
    const isBreakEvenOrBetter = actualSpendUsd > 0 ? netSavingsUsd >= 0 : marketValueUsd > 0;
    const standardDeltaPct = bc.standard_delta_pct != null
      ? finiteNum(bc.standard_delta_pct, 0) : (currentUsageUsd > 0 ? ((stdBase - currentUsageUsd) / currentUsageUsd) * 100 : 0);
    const savingsPctText = savingsPct != null ? `${savingsPct >= 0 ? "+" : ""}${savingsPct}%` : "";
    const savingsSub = actualSpendUsd <= 0 && marketValueUsd <= 0
      ? "No spend in window"
      : (marketValueUsd <= 0
        ? `${fmtBillingUsd(actualSpendUsd, fmtOpts)} to break even`
        : (netSavingsUsd > 0
          ? `${savingsPct}% saved vs Market`
          : (netSavingsUsd === 0 ? "At break-even" : `${fmtBillingUsd(Math.abs(netSavingsUsd), fmtOpts)} to break even`)));

    const summary = {
      currency: "USD", usdStyle, monthsFactor, currentUsageUsd, marketValueUsd, estApiOnlyUsd, apiRetailUsd, apiRetailValueUsd, actualSpendUsd,
      avgPerActiveDay, activePlanUsd, creditsPurchasedUsd, apiMeteredUsd, netSavingsUsd, breakEvenDeltaUsd: netSavingsUsd,
      savingsPct, savingsPctText, isBreakEvenOrBetter, standardDeltaPct, savingsSub, activeProfile: activeProf, tiers, currentTier,
    };
    summary.tiles = buildSummaryTiles(summary, fmtOpts);
    return summary;
  }

  function resolveInputTokens(src) {
    if (!src || typeof src !== "object") return null;
    const direct = optNonNeg(src.input_tokens ?? src.total_input_tokens ?? src.prompt_tokens ?? src.tokens_input);
    const unc = optNonNeg(src.uncached_input_tokens), cac = optNonNeg(src.cached_input_tokens ?? src.cached_tokens);
    if (direct !== null && (direct > 0 || (unc === null && cac === null) || ((unc ?? 0) + (cac ?? 0) === 0))) return direct;
    return unc !== null || cac !== null ? (unc ?? 0) + (cac ?? 0) : null;
  }

  /** Hoist normalized token splits, market rates, USD totals, tok_per_step, and 5h/7d windows for billing model rows. */
  function extractBillingRowFields(raw, usageRow, chartModel) {
    const r = raw && typeof raw === "object" ? raw : {}, u = usageRow && typeof usageRow === "object" ? usageRow : {};
    const cm = chartModel && typeof chartModel === "object" ? chartModel : {};
    const rp = r.pricing && typeof r.pricing === "object" ? r.pricing : (r.rate && typeof r.rate === "object" ? r.rate : {});
    const up = u.pricing && typeof u.pricing === "object" ? u.pricing : (u.rate && typeof u.rate === "object" ? u.rate : {});
    const pickOpt = (fn) => { const a = optNonNeg(fn(r)); return a !== null ? a : optNonNeg(fn(u)); };
    const microUsd = (o) => { const m = optNonNeg(o.cost_usd_micros); return m !== null ? m / 1e6 : null; };
    const pickWin = (a, b) => (a && typeof a === "object" ? a : (b && typeof b === "object" ? b : null));
    const steps = Math.max(optNonNeg(u.actual_calls ?? u.calls ?? u.steps) ?? 0, optNonNeg(r.actual_calls ?? r.calls ?? r.steps) ?? 0, optNonNeg(cm.totalSteps ?? cm.steps) ?? 0);
    const tokens = Math.max(optNonNeg(r.tokens ?? r.est_tokens ?? r.total_tokens) ?? 0, optNonNeg(u.est_tokens ?? u.tokens ?? u.total_tokens) ?? 0, optNonNeg(cm.totalTokens ?? cm.tokens) ?? 0);
    const direct_api_usd = Math.max(round2(optNonNeg(r.direct_api_usd ?? r.direct_usd ?? r.api_cost_usd) ?? 0), round2(optNonNeg(u.direct_api_usd ?? u.direct_usd ?? u.api_cost_usd) ?? 0), round2(optNonNeg(cm.totalDirect) ?? 0));
    const ideUsd = Math.max(round2(optNonNeg(r.ide_retail_usd ?? r.api_retail_usd ?? r.est_cost_usd ?? microUsd(r)) ?? 0), round2(optNonNeg(u.ide_retail_usd ?? u.api_retail_usd ?? u.est_cost_usd ?? microUsd(u)) ?? 0));
    let market_value_usd = Math.max(round2(optNonNeg(r.market_value_usd ?? r.market_usd) ?? 0), round2(optNonNeg(u.market_value_usd ?? u.market_usd) ?? 0), round2(ideUsd + direct_api_usd));
    if (market_value_usd <= 0 && (optNonNeg(cm.total) ?? 0) > 0) market_value_usd = round2(cm.total);
    return {
      input_tokens: resolveInputTokens(r) ?? resolveInputTokens(u),
      cached_input_tokens: pickOpt((o) => o.cached_input_tokens ?? o.cached_tokens),
      output_tokens: pickOpt((o) => o.output_tokens ?? o.completion_tokens ?? o.tokens_output),
      input_usd_per_1m: optNonNeg(r.input_usd_per_1m ?? r.rate_in ?? r.input_rate ?? r.market_rate_in ?? rp.input ?? rp.in) ?? optNonNeg(u.input_usd_per_1m ?? u.rate_in ?? u.input_rate ?? u.market_rate_in ?? up.input ?? up.in),
      cached_usd_per_1m: optNonNeg(r.cached_usd_per_1m ?? r.rate_cache ?? r.cache_rate ?? r.cached_rate ?? r.market_rate_cache ?? rp.cache ?? rp.cached) ?? optNonNeg(u.cached_usd_per_1m ?? u.rate_cache ?? u.cache_rate ?? u.cached_rate ?? u.market_rate_cache ?? up.cache ?? up.cached),
      output_usd_per_1m: optNonNeg(r.output_usd_per_1m ?? r.rate_out ?? r.output_rate ?? r.market_rate_out ?? rp.output ?? rp.out) ?? optNonNeg(u.output_usd_per_1m ?? u.rate_out ?? u.output_rate ?? u.market_rate_out ?? up.output ?? up.out),
      direct_api_usd, market_value_usd, steps, tokens,
      tok_per_step: steps > 0 && tokens > 0 && Number.isFinite(tokens / steps) ? tokens / steps : null,
      last_5h: pickWin(u.last_5h, r.last_5h),
      last_7d: pickWin(u.last_7d, r.last_7d),
    };
  }

  V9.BillingMath = {
    finiteNum, optNonNeg, round2, round1, resolveUsdStyle, fmtBillingUsd, formatZeroSafe, fmtSignedDeltaUsd,
    isCurrentTier, isInactiveTier, resolveBillingOverrides, normalizeTierRow, buildSummaryTiles, computeBillingModel,
    extractBillingRowFields,
  };
})();
