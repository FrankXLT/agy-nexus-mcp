/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 — Depersonalized Demo Quota, API Budget, Pacer, Launch Card, Digest & Tier Billing */
(() => {
  const V9 = (window.AgyV9 = window.AgyV9 || {});
  const DEFAULT_LIMITS = { "5h": 5, "7d": 20 };
  const TIER_SPECS = [
    { key: "ultra_20x", id: "google_ai_ultra_20x", label: "Google AI Ultra (20x)", mo: 199.99, inc: 100, mult: "20x", stor: "30 TB", scale: 1, excl: [], notes: "$199.99/mo (30 TB, 20x Pro limits, $100/mo dev credits)" },
    { key: "ultra_5x", id: "google_ai_ultra_5x", label: "Google AI Ultra (5x)", mo: 99.99, inc: 40, mult: "5x", stor: "20 TB", scale: 4, excl: [], notes: "$99.99/mo (20 TB, 5x Pro limits, $40/mo dev credits)" },
    { key: "pro_1x", id: "google_ai_pro", label: "Google AI Pro", mo: 19.99, inc: 10, mult: "1x", stor: "5 TB", scale: 20, excl: [], notes: "$19.99/mo ($199.99/yr annual, 5 TB, $10/mo dev credits)" },
    { key: "plus", id: "google_ai_plus", label: "Google AI Plus", mo: 4.99, inc: 0, mult: "2x Free", stor: "400 GB", scale: 100, excl: ["carbon", "neon", "argon"], notes: "$4.99/mo (400 GB, 2x Free Gemini limits, Hydrogen 4)" },
  ];
  let activeLimits = Object.assign({}, DEFAULT_LIMITS);
  let customLimitsActive = false;

  const round2 = (v) => Math.round(Number(v || 0) * 100) / 100;
  const round3 = (v) => Math.round(Number(v || 0) * 1000) / 1000;
  const clampPct = (v) => (Number.isFinite(Number(v)) ? round2(Math.max(0, Math.min(100, Number(v)))) : 0);
  const normalizeLimit = (val, fb) => (Number.isFinite(Number(val)) && Number(val) >= 0 ? round2(val) : fb);
  const getSnapshot = () => (typeof window !== "undefined" ? (window.AgyDemoSnapshot || window.DEMO_SNAPSHOT || null) : null);
  const resolveBundle = (bundle) => (bundle && typeof bundle === "object" ? bundle : (V9.state?.bundle || getSnapshot()?.bundles?.current_month || null));
  const getLimits = () => Object.assign({}, activeLimits);

  function setLimits(next) { if (next && typeof next === "object") { customLimitsActive = true; activeLimits = { "5h": normalizeLimit(next["5h"], activeLimits["5h"]), "7d": normalizeLimit(next["7d"], activeLimits["7d"]) }; } return buildDemoBudget(V9.state?.bundle); }
  function resetLimits() { customLimitsActive = false; activeLimits = Object.assign({}, DEFAULT_LIMITS); return buildDemoBudget(V9.state?.bundle); }
  function resolveGoogleClock(rawBkt, winSec, nowMs) {
    if (!rawBkt || typeof rawBkt !== "object") return { clock_mode: "rolling_fallback", elapsed_pct: 100, reset_time: null };
    const rawRem = rawBkt.remaining_pct != null ? Number(rawBkt.remaining_pct) : (rawBkt.used_pct != null ? 100 - Number(rawBkt.used_pct) : 100);
    const rem = clampPct(rawRem), hasReset = Boolean(rawBkt.has_active_reset || rawBkt.reset_time || rem < 99.9), isStandby = Boolean(rawBkt.standby) || String(rawBkt.cycle_state || "").toUpperCase() === "STANDBY" || (!hasReset && rem >= 99.9);
    if (isStandby || rawBkt.elapsed_pct == null || !Number.isFinite(Number(rawBkt.elapsed_pct))) return { clock_mode: "rolling_fallback", elapsed_pct: 100, reset_time: null };
    const el = clampPct(rawBkt.elapsed_pct);
    return { clock_mode: "synced_google", elapsed_pct: el, reset_time: rawBkt.reset_time || new Date(nowMs + ((100 - el) / 100) * winSec * 1000).toISOString() };
  }
  function buildDemoBudgetSeries(rawSeries, limit, spent, targetEl) {
    const lim = round2(limit), endEl = targetEl != null && Number.isFinite(Number(targetEl)) ? clampPct(targetEl) : 100, remUsd = Math.max(0, round2(lim - spent));
    if (Array.isArray(rawSeries) && rawSeries.length) return rawSeries.map((pt) => ({ elapsed_pct: clampPct(pt?.elapsed_pct), remaining_usd: Math.max(0, Math.min(lim, round2(pt?.remaining_usd ?? lim))) }));
    return endEl <= 0 ? [{ elapsed_pct: 0, remaining_usd: remUsd }] : [{ elapsed_pct: 0, remaining_usd: lim }, { elapsed_pct: endEl, remaining_usd: remUsd }];
  }
  function buildDemoBudget(bundle) {
    const b = resolveBundle(bundle), gPool = b?.quota_and_pools?.pools?.google || {}, rawBudget = b?.gemini_api_budget && typeof b.gemini_api_budget === "object" ? b.gemini_api_budget : {};
    const rawApi = b?.quota_and_pools?.pacer_summary?.api || {}, poolBuckets = { "5h": gPool.bucket_5h, "7d": gPool.bucket_weekly || gPool.bucket_7d }, winSecs = { "5h": 18000, "7d": 604800 }, nowMs = Math.floor(Date.now() / 60000) * 60000, windows = {};
    let allOk = true;
    ["5h", "7d"].forEach((wk) => {
      const rw = rawBudget.windows?.[wk] || rawApi[wk] || {}, limit = customLimitsActive ? normalizeLimit(activeLimits[wk], DEFAULT_LIMITS[wk]) : normalizeLimit(rw.limit_usd ?? activeLimits[wk], DEFAULT_LIMITS[wk]);
      const spent = Math.max(0, round2(rw.spent_usd ?? 0)), headroom = Math.max(0, round2(limit - spent)), headroomOk = limit <= 0 ? spent <= 0 : headroom > limit * 0.15;
      if (!headroomOk) allOk = false;
      const clk = poolBuckets[wk] ? resolveGoogleClock(poolBuckets[wk], winSecs[wk], nowMs) : (rw.clock_mode ? { clock_mode: rw.clock_mode, elapsed_pct: clampPct(rw.elapsed_pct ?? 100), reset_time: rw.reset_time || null } : resolveGoogleClock(null, winSecs[wk], nowMs));
      const sameLimit = rw.limit_usd != null && Math.abs(Number(rw.limit_usd) - limit) < 0.005;
      windows[wk] = { limit_usd: limit, spent_usd: spent, headroom_usd: headroom, headroom_ok: headroomOk, elapsed_pct: clk.elapsed_pct, reset_time: clk.reset_time, clock_mode: clk.clock_mode, series: buildDemoBudgetSeries(sameLimit ? rw.series : null, limit, spent, clk.elapsed_pct) };
    });
    return { state: allOk ? "OK" : "LOW HEADROOM", configured: true, windows };
  }
  function extractBucketRem(poolObj) {
    const bkt = poolObj?.bucket_weekly || poolObj?.bucket_7d;
    if (!bkt || typeof bkt !== "object") return null;
    if (bkt.remaining_pct != null && Number.isFinite(Number(bkt.remaining_pct))) return clampPct(bkt.remaining_pct);
    return bkt.used_pct != null && Number.isFinite(Number(bkt.used_pct)) ? clampPct(100 - Number(bkt.used_pct)) : null;
  }
  function buildDemoRunAdvisor(bundle) {
    const b = resolveBundle(bundle), rawRa = b?.run_advisor && typeof b.run_advisor === "object" ? b.run_advisor : {}, rawRec = rawRa.recommended_setup && typeof rawRa.recommended_setup === "object" ? rawRa.recommended_setup : {};
    const pools = b?.quota_and_pools?.pools || {}, gRem = extractBucketRem(pools.google) ?? (rawRec.gemini_weekly_remaining_pct != null ? clampPct(rawRec.gemini_weekly_remaining_pct) : null);
    const pRem = extractBucketRem(pools.claude || pools.partner) ?? (rawRec.partner_weekly_remaining_pct != null ? clampPct(rawRec.partner_weekly_remaining_pct) : null);
    const usePartner = Boolean(gRem !== null && gRem < 30 && pRem !== null && pRem > gRem);
    const pool = usePartner ? "Partner IDE Pool" : (rawRec.pool && !/tab\s*\d/i.test(rawRec.pool) ? String(rawRec.pool) : "Gemini IDE Pool"), ideMode = String(rawRec.ide_mode && !/tab\s*\d/i.test(rawRec.ide_mode) ? rawRec.ide_mode : "Plan");
    const model = usePartner ? "Claude Sonnet 5.5" : String(rawRec.model || (ideMode === "Fast" ? "Gemini 4 Hydrogen" : "Gemini 4 Carbon")), surgeonRole = String(rawRec.surgeon_role || "hydrogen-surgeon");
    const sessRec = String(rawRec.session_recommendation || "Open a New IDE Chat"), wtRec = String(rawRec.worktree_recommendation || "Keep Worktree OFF"), branch = String(rawRec.branch || "develop").replace(/`/g, "").trim() || "develop";
    const scopePid = String(b?.scope?.project_id || b?.project_id || "").trim(), scopePname = String(b?.scope?.project_name || b?.project_name || "").trim();
    const rawHid = String(rawRec.handoff_id || "").trim(), handoffId = rawHid && rawHid !== "<handoff_id>" ? rawHid : "";
    const pastePrompt = handoffId ? String(rawRec.paste_prompt || `Run handoff ${handoffId}`) : (scopePname ? `Continue ${scopePname} in a New IDE Chat` : "Open a New IDE Chat");
    const pathLabel = handoffId ? String(rawRec.path_label || (ideMode === "Fast" ? "Staged Locally" : "Staged IDE Build")) : (scopePname ? "Project New IDE Session" : "General New IDE Session");
    const apiBudgetOk = Boolean(rawRec.api_budget_ok ?? (b?.gemini_api_budget?.state === "OK")), bgApiEligible = Boolean(rawRec.background_api_run_eligible);
    const setup = { task_size: rawRec.task_size || (ideMode === "Fast" ? "small_fix" : "big_build"), path_label: pathLabel, pool, model, ide_mode: ideMode, surgeon_role: surgeonRole, handoff_id: handoffId, paste_prompt: pastePrompt, session_recommendation: sessRec, worktree_recommendation: wtRec, branch, gemini_weekly_remaining_pct: gRem, partner_weekly_remaining_pct: pRem, api_budget_ok: apiBudgetOk, background_api_run_eligible: bgApiEligible, ...(scopePname ? { project_id: scopePid, project_name: scopePname } : {}) };
    const fmtPct = (v) => (v != null && Number.isFinite(Number(v)) ? `${Math.round(Number(v))}%` : "n/a"), qParts = [`Google ${fmtPct(gRem)} wk`, `Partner ${fmtPct(pRem)} wk`];
    if (bgApiEligible) qParts.push("Bg API Eligible"); else if (apiBudgetOk) qParts.push("API Budget OK");
    if (pathLabel) qParts.push(pathLabel);
    const lines = [...(scopePname ? [`**Project:** ${scopePname}`] : []), `**Session & Branch:** ${sessRec} · ${wtRec} · \`${branch}\``, `**Model & Mode:** ${model} · ${ideMode} · ${surgeonRole}`, `**Quota Pools:** ${qParts.join(" · ")}`, `**Prompt:** \`${pastePrompt}\``];
    return { scope_mode: scopePid ? "project" : "home", recommended_setup: setup, launch_card: lines.join("\n"), ...(Array.isArray(rawRa.launch_candidates) ? { launch_candidates: rawRa.launch_candidates } : {}) };
  }
  function resolveTierId(raw) {
    const s = String(raw || "").trim().toLowerCase().replace(/[-\s]+/g, "_");
    return s.includes("plus") || s.includes("2x_free") ? "google_ai_plus" : (s.includes("5x") ? "google_ai_ultra_5x" : (s.includes("20x") ? "google_ai_ultra_20x" : (s.includes("pro") || s === "1x" ? "google_ai_pro" : "google_ai_ultra_20x")));
  }
  function resolveDemoWeeklyLoad(bundle, bc, tb) {
    const explicit = tb.base_20x_load_pct !== undefined ? tb.base_20x_load_pct : bc.base_20x_load_pct, explicitSrc = tb.quota_load_source || bc.quota_load_source;
    if (explicit !== undefined) return (explicit == null || !Number.isFinite(Number(explicit))) ? { base20xLoad: null, loadSource: explicitSrc || "unavailable" } : { base20xLoad: Math.round(Math.max(0, Number(explicit)) * 10) / 10, loadSource: explicitSrc || "live_quota" };
    const gPool = bundle?.quota_and_pools?.pools?.google || {}, pacerBk = bundle?.quota_and_pools?.pacer_summary?.buckets || {};
    for (const bkt of [gPool.bucket_weekly, gPool.bucket_7d, pacerBk.google_weekly, pacerBk.google_7d]) {
      if (!bkt || typeof bkt !== "object" || (bkt.sample_count != null && Number(bkt.sample_count) <= 0) || (bkt.standby === true && bkt.used_pct == null && bkt.sample_count == null)) continue;
      if (bkt.used_pct != null && Number.isFinite(Number(bkt.used_pct))) return { base20xLoad: Math.round(Math.max(0, Number(bkt.used_pct)) * 10) / 10, loadSource: "live_quota" };
      if (bkt.remaining_pct != null && Number.isFinite(Number(bkt.remaining_pct))) return { base20xLoad: Math.round(Math.max(0, 100 - Number(bkt.remaining_pct)) * 10) / 10, loadSource: "live_quota" };
    }
    return { base20xLoad: null, loadSource: "unavailable" };
  }
  function sumExcludedRetail(bundle, exclKeys) {
    if (!Array.isArray(exclKeys) || !exclKeys.length) return 0;
    const exclSet = new Set(exclKeys), rows = Array.isArray(bundle?.model_usage_vs_target) ? bundle.model_usage_vs_target : [];
    return round2(rows.reduce((sum, r) => (r && exclSet.has(String(r.model_key || "")) ? sum + Math.max(0, Number(r.est_cost_usd || 0)) : sum), 0));
  }

  function buildDemoTierBilling(bundle) {
    const b = resolveBundle(bundle);
    const bc = b?.billing_comparison && typeof b.billing_comparison === "object" ? b.billing_comparison : {};
    const tb = b?.tier_billing && typeof b.tier_billing === "object" ? b.tier_billing : {};
    const k = b?.kpis && typeof b.kpis === "object" ? b.kpis : {};
    const winDays = Math.max(1, Number(bc.window_days ?? tb.window_days ?? b?.period?.total_days ?? 30) || 30);
    const actDays = Math.max(1, Number(k.active_days ?? bc.active_days ?? tb.active_days ?? b?.period?.active_days ?? 1) || 1);
    const monthsFactor = Math.max(1, round2(bc.months_factor ?? tb.months_factor ?? (winDays / 30)));
    const curUsage = round2(bc.current_usage_usd ?? bc.historical_usd ?? bc.promo_usd ?? tb.current_usage_usd ?? k.window_cost_usd ?? 0);
    const stdUsd = round2(bc.standard_usd ?? bc.forecast_usd ?? tb.standard_usd ?? k.forecast_cost_usd ?? curUsage);
    const apiMetered = round2(bc.api_metered_usd ?? tb.api_metered_usd ?? b?.gemini_api_budget?.windows?.["7d"]?.spent_usd ?? 0);
    const estApiOnly = round2(Math.max(curUsage, stdUsd) + apiMetered);
    const creditsPurchased = round2(bc.credits_purchased_usd ?? tb.credits_purchased_usd ?? 0);
    const rawPlanOvr = tb.plan_override_usd ?? bc.effective_plan_cost_usd ?? tb.effective_plan_cost_usd;
    const planOvr = rawPlanOvr != null && Number.isFinite(Number(rawPlanOvr)) ? round2(rawPlanOvr) : null;
    const activeProfile = String(bc.active_profile || tb.active_profile || b?.quota_and_pools?.active_tier_profile || "ultra-20x");
    const activeTierId = String(tb.active_tier_id || bc.active_tier_id || resolveTierId(activeProfile));
    const { base20xLoad, loadSource } = resolveDemoWeeklyLoad(b, bc, tb);
    const prevTiers = Array.isArray(tb.tiers) && tb.tiers.length ? tb.tiers : (Array.isArray(bc.tiers) ? bc.tiers : []);
    const rows = {};
    const tiers = TIER_SPECS.map((sp) => {
      const prev = prevTiers.find((r) => r && r.id === sp.id) || null, isCur = sp.id === activeTierId;
      const prorated = round2(sp.mo * monthsFactor), proratedCredits = round2(sp.inc * monthsFactor);
      const exclRetail = prev && prev.excluded_models_retail_usd != null ? round2(prev.excluded_models_retail_usd) : sumExcludedRetail(b, sp.excl);
      const suppRetail = Math.max(0, round2(curUsage - exclRetail));
      const loadPct = prev && prev.quota_load_pct !== undefined ? (prev.quota_load_pct != null ? Number(prev.quota_load_pct) : null) : (base20xLoad == null ? null : (base20xLoad * sp.scale > 0 ? Math.max(0.1, Math.round(base20xLoad * sp.scale * 10) / 10) : 0));
      const planUsd = prev && prev.plan_usd != null ? round2(prev.plan_usd) : (isCur && planOvr != null ? round2(planOvr * monthsFactor) : prorated);
      let creditsUsd = null, apiUsd = null, grandTotal = null, spilloverOk = false;
      if (isCur || loadPct != null) {
        creditsUsd = prev && prev.credits_usd != null ? round2(prev.credits_usd) : (isCur ? creditsPurchased : (loadPct > 100 && suppRetail > 0 ? round2(Math.max(0, ((loadPct - 100) / loadPct) * suppRetail - proratedCredits)) : 0));
        apiUsd = prev && prev.api_usd != null ? round2(prev.api_usd) : (isCur ? apiMetered : round2(exclRetail + apiMetered));
        grandTotal = prev && prev.grand_total_usd != null ? round2(prev.grand_total_usd) : round2(planUsd + creditsUsd + apiUsd);
        spilloverOk = true;
      }
      const tierSpend = grandTotal != null ? grandTotal : prorated;
      const row = {
        id: sp.id, label: sp.label, monthly_usd: sp.mo, included_credits_usd: sp.inc, pool_multiplier: sp.mult, storage: sp.stor,
        window_cost_usd: prorated, net_savings_usd: round2(estApiOnly - tierSpend), value_multiplier: tierSpend > 0 ? round2(estApiOnly / tierSpend) : 0,
        notes: sp.notes, is_current: isCur, is_estimated: !isCur, quota_load_pct: loadPct, capacity_spillover_available: spilloverOk,
        plan_usd: planUsd, credits_usd: creditsUsd, api_usd: apiUsd, api_overage_usd: apiUsd, grand_total_usd: grandTotal,
        plan_monthly_usd: round2(planUsd / monthsFactor), credits_per_month_usd: creditsUsd != null ? round2(creditsUsd / monthsFactor) : null,
        api_overage_per_month_usd: apiUsd != null ? round2(apiUsd / monthsFactor) : null, grand_total_per_month_usd: grandTotal != null ? round2(grandTotal / monthsFactor) : null,
        excluded_models: sp.excl, excluded_models_retail_usd: exclRetail, supported_ide_retail_usd: suppRetail,
      };
      rows[sp.key] = row;
      return row;
    });
    const curTier = tiers.find((t) => t.is_current) || tiers[0], actualSpend = curTier.grand_total_usd || 0, calDelta = round2(estApiOnly - actualSpend);
    const calMult = actualSpend > 0 ? round2(estApiOnly / actualSpend) : 0, stdDelta = round2(stdUsd - curUsage), stdDeltaPct = curUsage > 0 ? Math.round((stdDelta / curUsage) * 1000) / 10 : 0;
    return {
      currency: "USD", active_profile: activeProfile, active_tier_id: activeTierId, window_days: winDays, active_days: actDays, months_factor: monthsFactor,
      historical_usd: curUsage, forecast_usd: stdUsd, promo_usd: curUsage, standard_usd: stdUsd, standard_delta_usd: stdDelta, standard_delta_pct: stdDeltaPct,
      avg_usd_per_active_day: round2(curUsage / actDays), current_usage_usd: curUsage, est_api_only_usd: estApiOnly,
      actual_spend_usd: actualSpend, net_savings_usd: calDelta, actual_spend_per_month_usd: curTier.grand_total_per_month_usd ?? 0,
      credits_purchased_usd: creditsPurchased, plan_override_usd: planOvr, effective_plan_cost_usd: curTier.plan_usd, active_plan_usd: curTier.plan_usd,
      plan_monthly_usd: curTier.plan_monthly_usd, api_metered_usd: apiMetered, base_20x_load_pct: base20xLoad, quota_load_source: loadSource,
      summary_tiles: { current_usage: curUsage, est_api_only_cost: estApiOnly, est_api_only_usd: estApiOnly, actual_spend: actualSpend, net_savings_usd: calDelta, local_calibrator: { multiplier: calMult, delta_usd: calDelta, break_even_ok: actualSpend > 0 ? calMult >= 1 : estApiOnly > 0 } },
      rows, tiers, drift_status: bc.drift_status || b?.model_drift_status || { status: "OK", checked_at: "", drift_count: 0, summary: "0 drift" },
    };
  }
  function buildDemoApiDigest(bundle) {
    const b = resolveBundle(bundle), snap = getSnapshot();
    const src = (b?.api_digest && typeof b.api_digest === "object" ? b.api_digest : null) || (snap?.api_digest && typeof snap.api_digest === "object" ? snap.api_digest : {});
    const allowed = Array.isArray(src.allowed_cadences) && src.allowed_cadences.length ? src.allowed_cadences.slice() : [0, 2, 4, 6, 8, 12, 16, 24];
    const cadence = Number.isFinite(Number(src.cadence_hours)) ? Number(src.cadence_hours) : 12, lastStatus = String(src.last_status || "never"), lastEval = src.last_evaluated_at || src.evaluated_at || null;
    return Object.assign({}, src, {
      cadence_hours: cadence, allowed_cadences: allowed, cadence_label: String(src.cadence_label || (cadence === 0 ? "Off" : `Every ${cadence}h`)),
      last_evaluated_at: lastEval, evaluated_at: lastEval, last_checked_at: src.last_checked_at || null, last_status: lastStatus,
      sessions_reviewed: Math.max(0, Math.round(Number(src.sessions_reviewed || 0))), cost_usd: Number.isFinite(Number(src.cost_usd)) ? Math.max(0, Number(src.cost_usd)) : 0,
      model_key: String(src.model_key || "hydrogen"), model_label: String(src.model_label || "Hydrogen 4"), rework_verdict: String(src.rework_verdict || ""),
      top_error_pattern: src.top_error_pattern ?? null, idle_mcp_summary: String(src.idle_mcp_summary || ""),
      skipped_idle: src.skipped_idle != null ? Boolean(src.skipped_idle) : lastStatus === "skipped_idle", idle_note: String(src.idle_note || ""), api_key_configured: Boolean(src.api_key_configured),
    });
  }

  const makeIdealCurve = (winHours) => [{ elapsed_hours: 0, elapsed_pct: 0, remaining_pct: 100, used_pct: 0 }, { elapsed_hours: round3(winHours), elapsed_pct: 100, remaining_pct: 0, used_pct: 100 }];
  function buildDemoCurve(el, rem, winHours, nowSec, isSteady) {
    if (el <= 0.2) { const e0 = clampPct(el); return [{ ts: round3(nowSec), elapsed_hours: round3((e0 / 100) * winHours), elapsed_pct: e0, remaining_pct: rem, used_pct: round2(100 - rem) }]; }
    const startEl = isSteady ? 0 : round2(Math.min(el * 0.08, 4)), f1 = isSteady && el > 5 ? Math.min(0.16, 4 / el) : 0.16;
    const xF = [0, f1, 0.35, 0.56, 0.79, 1.0], yW = isSteady ? xF : [0, 0.11, 0.31, 0.54, 0.81, 1.0];
    return xF.map((f, i) => {
      const ptEl = clampPct(startEl + (el - startEl) * f), ptRem = clampPct(100 - (100 - rem) * yW[i]);
      return { ts: round3(nowSec - ((el - ptEl) / 100) * winHours * 3600), elapsed_hours: round3((ptEl / 100) * winHours), elapsed_pct: ptEl, remaining_pct: ptRem, used_pct: round2(100 - ptRem) };
    });
  }

  const PERIOD_BASELINES = { month: { scale: 1.0, c5h: 3, c7d: 2, api5h: 14.2, api7d: 12.8 }, quarter: { scale: 0.88, c5h: 5, c7d: 4, api5h: 11.4, api7d: 10.6 }, year: { scale: 0.76, c5h: 7, c7d: 6, api5h: 9.1, api7d: 8.4 }, rolling: { scale: 1.08, c5h: 4, c7d: 3, api5h: 15.0, api7d: 13.6 } };
  function resolveDemoPeriod(bundle) {
    const p = bundle?.period || {}, timeframe = String(p.timeframe || V9.state?.timeframe || "month").trim().toLowerCase(), horizonMode = String(p.horizon_mode || p.mode || V9.state?.mode || "to_date").trim().toLowerCase(), offset = Number(p.offset ?? V9.state?.offset ?? 0) || 0;
    const spanKey = (horizonMode === "rolling" || timeframe === "rolling") ? "rolling" : (PERIOD_BASELINES[timeframe] ? timeframe : "month");
    return { timeframe, horizonMode, offset, spanKey, prof: PERIOD_BASELINES[spanKey] };
  }
  function computeDemoTrailingPace(curve, trailHours) {
    if (!Array.isArray(curve) || curve.length < 2) return null;
    const first = curve[0], last = curve[curve.length - 1];
    if (last.elapsed_hours - first.elapsed_hours <= 0) return null;
    const targetH = Math.max(first.elapsed_hours, last.elapsed_hours - trailHours); let remAtTarget = first.remaining_pct;
    for (let i = 1; i < curve.length; i += 1) {
      const prev = curve[i - 1], cur = curve[i];
      if (cur.elapsed_hours >= targetH) { const span = cur.elapsed_hours - prev.elapsed_hours; remAtTarget = prev.remaining_pct + (cur.remaining_pct - prev.remaining_pct) * (span > 0 ? (targetH - prev.elapsed_hours) / span : 0); break; }
    }
    const dtDays = (last.elapsed_hours - targetH) / 24;
    return dtDays > 0 ? round2(Math.max(0, remAtTarget - last.remaining_pct) / dtDays) : null;
  }
  function buildDemoPacerBucket(spec, rawBkt, pacerBkt, nowMs, periodInfo) {
    if (pacerBkt && typeof pacerBkt === "object" && pacerBkt.id) return Object.assign({}, pacerBkt);
    const winH = spec.winSec / 3600, trailH = spec.win === "5h" ? 1.0 : 24.0, rawRem = rawBkt?.remaining_pct != null ? Number(rawBkt.remaining_pct) : (rawBkt?.used_pct != null ? 100 - Number(rawBkt.used_pct) : 100);
    const rem = clampPct(rawRem), hasReset = rawBkt ? Boolean(rawBkt.has_active_reset || rem < 99.9) : false, standby = !hasReset && rem >= 99.9, ideal = makeIdealCurve(winH), fallbackAvg = round2((spec.win === "5h" ? (spec.pool === "google" ? 72.0 : 28.5) : (spec.pool === "google" ? 11.8 : 6.4)) * periodInfo.prof.scale);
    if (standby) return { id: spec.id, label: spec.label, pool: spec.pool, window: spec.win, window_seconds: spec.winSec, window_hours: round2(winH), cycle_state: "STANDBY", standby: true, cold_start: false, early_refill_detected: false, sample_count: 0, reset_time: null, elapsed_hours: 0, elapsed_pct: 0, remaining_pct: 100, active_pace_pct_per_day: null, trailing_pace_pct_per_day: null, trailing_window_hours: trailH, period_avg_pace_pct_per_day: fallbackAvg, active_curve: [], ideal_curve: ideal, closed_cycles: [] };
    const el = clampPct(rawBkt?.elapsed_pct != null ? rawBkt.elapsed_pct : 0), resetTime = rawBkt?.reset_time || (el > 0 ? new Date(nowMs + ((100 - el) / 100) * spec.winSec * 1000).toISOString() : null);
    const curve = rem >= 99.9 ? buildDemoCurve(el, rem, winH, nowMs / 1000, true).slice(-1) : buildDemoCurve(el, rem, winH, nowMs / 1000, spec.steady);
    const coldStart = Boolean(rawBkt?.cold_start) || curve.length < 2, first = curve[0], last = curve[curve.length - 1], dtDays = curve.length >= 2 ? (last.elapsed_hours - first.elapsed_hours) / 24 : 0;
    const pace = !coldStart && dtDays > 0 ? round2(Math.max(0, first.remaining_pct - last.remaining_pct) / dtDays) : null;
    return { id: spec.id, label: spec.label, pool: spec.pool, window: spec.win, window_seconds: spec.winSec, window_hours: round2(winH), cycle_state: coldStart ? "COLD_START" : "ACTIVE", standby: false, cold_start: coldStart, early_refill_detected: Boolean(rawBkt?.early_refill_detected), sample_count: curve.length, reset_time: resetTime, elapsed_hours: round3((el / 100) * winH), elapsed_pct: el, remaining_pct: rem, active_pace_pct_per_day: pace, trailing_pace_pct_per_day: !coldStart ? computeDemoTrailingPace(curve, trailH) : null, trailing_window_hours: trailH, period_avg_pace_pct_per_day: fallbackAvg, active_curve: curve, ideal_curve: ideal, closed_cycles: [] };
  }
  function buildDemoApiPacer(bundle, periodInfo) {
    const budget = bundle?.gemini_api_budget || buildDemoBudget(bundle), rawPacerApi = bundle?.quota_and_pools?.pacer_summary?.api || {}, api = {};
    ["5h", "7d"].forEach((wk) => {
      const bw = budget?.windows?.[wk] || {}, pw = rawPacerApi[wk] || {}, winH = wk === "5h" ? 5 : 168, trailH = wk === "5h" ? 1.0 : 24.0;
      const limitUsd = (bw && bw.limit_usd != null && Number.isFinite(Number(bw.limit_usd))) ? Number(bw.limit_usd) : DEFAULT_LIMITS[wk], spentUsd = Math.max(0, Number(bw.spent_usd ?? pw.spent_usd ?? 0));
      const remPct = limitUsd > 0 ? clampPct(((limitUsd - spentUsd) / limitUsd) * 100) : 100, elPct = bw.elapsed_pct != null ? clampPct(bw.elapsed_pct) : 100, elHours = round3((elPct / 100) * winH);
      const activePace = pw.active_pace_pct_per_day != null ? Number(pw.active_pace_pct_per_day) : (elHours > 0 ? round2(((100 - remPct) / elHours) * 24) : null);
      const periodAvg = pw.period_avg_pace_pct_per_day != null ? Number(pw.period_avg_pace_pct_per_day) : round2((wk === "5h" ? periodInfo.prof.api5h : periodInfo.prof.api7d) * (DEFAULT_LIMITS[wk] / Math.max(0.5, limitUsd)));
      api[wk] = { window: wk, window_hours: winH, limit_usd: limitUsd, spent_usd: spentUsd, remaining_pct: remPct, elapsed_pct: elPct, elapsed_hours: elHours, reset_time: bw.reset_time || pw.reset_time || null, clock_mode: bw.clock_mode || pw.clock_mode || "rolling_fallback", active_pace_pct_per_day: activePace, trailing_pace_pct_per_day: pw.trailing_pace_pct_per_day != null ? Number(pw.trailing_pace_pct_per_day) : activePace, trailing_window_hours: trailH, period_avg_pace_pct_per_day: periodAvg };
    });
    return api;
  }
  function buildDemoPacerPayload(bundle) {
    const b = resolveBundle(bundle), pools = b?.quota_and_pools?.pools || {}, pacerBk = b?.quota_and_pools?.pacer_summary?.buckets || {}, nowMs = Math.floor(Date.now() / 60000) * 60000, periodInfo = resolveDemoPeriod(b);
    const specs = [
      [{ id: "google_5h", label: "Gemini 5h", pool: "google", win: "5h", winSec: 18000, steady: false }, pools.google?.bucket_5h, pacerBk.google_5h],
      [{ id: "claude_5h", label: "Partner 5h", pool: "claude", win: "5h", winSec: 18000, steady: true }, pools.claude?.bucket_5h, pacerBk.claude_5h],
      [{ id: "google_weekly", label: "Gemini 7d", pool: "google", win: "7d", winSec: 604800, steady: true }, pools.google?.bucket_weekly || pools.google?.bucket_7d, pacerBk.google_weekly || pacerBk.google_7d],
      [{ id: "claude_weekly", label: "Partner 7d", pool: "claude", win: "7d", winSec: 604800, steady: true }, pools.claude?.bucket_weekly || pools.claude?.bucket_7d, pacerBk.claude_weekly || pacerBk.claude_7d],
    ];
    const windows = { "5h": [], "7d": [] }, buckets = {};
    specs.forEach(([spec, rawBkt, pBkt]) => { const entry = buildDemoPacerBucket(spec, rawBkt, pBkt, nowMs, periodInfo); windows[spec.win].push(entry); buckets[spec.id] = entry; });
    return { ok: true, schema_version: 1, retention_days: 400, generated_at: new Date(nowMs).toISOString(), generated_epoch: round3(nowMs / 1000), period: { timeframe: periodInfo.timeframe, horizon_mode: periodInfo.horizonMode, offset: periodInfo.offset }, windows, buckets, api: buildDemoApiPacer(b, periodInfo) };
  }
  const BIN_SPECS = [{ id: "google_5h", label: "Gemini 5h", pool: "google", win: "5h", winH: 5 }, { id: "google_weekly", label: "Gemini 7d", pool: "google", win: "7d", winH: 168 }, { id: "claude_5h", label: "Partner 5h", pool: "claude", win: "5h", winH: 5 }, { id: "claude_weekly", label: "Partner 7d", pool: "claude", win: "7d", winH: 168 }];
  function buildEmptyBinEntry(spec) {
    const unit = spec.win === "5h" ? "h" : "d", tCount = spec.win === "5h" ? 5 : 7, r1 = (v) => Math.round(Number(v || 0) * 10) / 10;
    const mk = (i, sPct, ePct, lbl, tLbl, sH, eH) => ({ bin_index: i, label: lbl, pct_label: `${sPct}-${ePct}%`, time_label: tLbl, start_pct: sPct, end_pct: ePct, start_hours: round2(sH), end_hours: round2(eH), sample_count: 0, avg_remaining_pct: 100, min_remaining_pct: 100, max_remaining_pct: 100 });
    const bins = Array.from({ length: 10 }, (_x, i) => mk(i, i * 10, (i + 1) * 10, `${i * 10}-${(i + 1) * 10}%`, spec.win === "5h" ? `${i * 0.5}h-${(i + 1) * 0.5}h` : `${r1(i * 0.7)}d-${r1((i + 1) * 0.7)}d`, (i * 0.1) * spec.winH, ((i + 1) * 0.1) * spec.winH));
    const time_bins = Array.from({ length: tCount }, (_x, i) => mk(i, r1((i / tCount) * 100), r1(((i + 1) / tCount) * 100), `${i}${unit}-${i + 1}${unit}`, `${i}${unit}-${i + 1}${unit}`, i * (spec.win === "5h" ? 1 : 24), (i + 1) * (spec.win === "5h" ? 1 : 24)));
    return { id: spec.id, label: spec.label, pool: spec.pool, window: spec.win, total_samples: 0, bins, time_bins };
  }
  function getQuotaBins(bundle) {
    const b = resolveBundle(bundle), snapBins = b?.quota_and_pools?.quota_bins || getSnapshot()?.quota_bins || null;
    if (snapBins && snapBins.windows && snapBins.pools) return Object.assign({}, snapBins);
    const nowMs = Math.floor(Date.now() / 60000) * 60000, windows = { "5h": [], "7d": [] }, pools = { google: {}, claude: {} };
    BIN_SPECS.forEach((spec) => { const entry = buildEmptyBinEntry(spec); windows[spec.win].push(entry); pools[spec.pool][spec.win] = entry; });
    return { ok: true, schema_version: 1, retention_days: 400, generated_at: new Date(nowMs).toISOString(), generated_epoch: round3(nowMs / 1000), windows, pools };
  }
  function getDemoDrops(bundle) {
    const b = resolveBundle(bundle), es = b?.error_summary && typeof b.error_summary === "object" ? b.error_summary : {};
    const emptyDrops = { total: 0, by_hop: {}, waste_breakdown: { zero_waste_pre_token: 0, mid_stream_prefix_waste: 0, wasted_prompt_tokens: 0, wasted_output_tokens: 0 }, recent_drops: [] };
    const emptyCanceled = { total: 0, count_24h: 0, count_7d: 0, stop_or_abort: 0, tool_failures: 0, other: 0, by_source: {}, rates: { pct_of_calls: 0, stop_or_abort_pct: 0, tool_failures_pct: 0 }, recent: [] };
    const totalCalls = Math.max(0, Number(es.total_calls ?? b?.kpis?.window_steps ?? 0)), totalErr = Math.max(0, Number(es.total_genuine_errors ?? es.total_errors ?? 0));
    return { ok: true, timeframe: b?.period || { key: "current_month", label: "Current Month", timeframe: "month", horizon_mode: "to_date", offset: 0 }, stream_drops: es.stream_drops || emptyDrops, canceled_interrupted: es.canceled_interrupted || emptyCanceled, total_genuine_errors: totalErr, error_rate_pct: es.error_rate_pct != null ? Number(es.error_rate_pct) : (totalCalls + totalErr > 0 ? round2((totalErr / (totalCalls + totalErr)) * 100) : 0), by_category: Array.isArray(es.by_category) ? es.by_category : [] };
  }
  function buildDemoErrors(bundle) {
    const rows = Array.isArray(bundle.model_usage_vs_target) ? bundle.model_usage_vs_target : [], existing = bundle.error_summary && typeof bundle.error_summary === "object" ? bundle.error_summary : null, byModel = {};
    if (existing?.by_model && typeof existing.by_model === "object") Object.entries(existing.by_model).forEach(([mk, v]) => { byModel[mk] = typeof v === "number" ? v : Number(v?.count ?? v?.total ?? 0); });
    if (Array.isArray(existing?.by_category)) existing.by_category.forEach((c) => (Array.isArray(c?.top_models) ? c.top_models : []).forEach((tm) => { const mk = String(tm?.model_key || ""); if (mk && !(mk in byModel)) byModel[mk] = (byModel[mk] || 0) + Number(tm?.count || 0); }));
    rows.forEach((r) => {
      if (!r) return;
      const ec = r.error_count != null && Number.isFinite(Number(r.error_count)) ? Math.max(0, Number(r.error_count)) : Math.max(0, Number(byModel[r.model_key] || 0)), ac = Math.max(0, Number(r.actual_calls ?? r.calls ?? 0));
      r.error_count = ec; r.error_rate_pct = r.error_rate_pct != null && Number.isFinite(Number(r.error_rate_pct)) ? Number(r.error_rate_pct) : (ac > 0 ? Math.round((ec / ac) * 10000) / 100 : 0);
    });
    if (existing && (existing.total_errors != null || Array.isArray(existing.by_category))) return;
    const totalCalls = Math.max(0, Number(bundle.kpis?.window_steps || rows.reduce((s, r) => s + Number(r?.actual_calls || 0), 0)));
    bundle.error_summary = { demo: true, total_errors: 0, total_calls: totalCalls, success_rate_pct: totalCalls > 0 ? 100 : null, daily_stacked: [], by_category: [], by_model: {} };
  }
  const POOL_KEYS = ["google", "partner", "api"], POOL_LABELS = { google: "Antigravity Gemini Pool", partner: "Partner Pool", api: "Metered Gemini API" };
  const HANDSHAKE_TOOLS = new Set(["-", "prompts/list", "resources/list", "tools/list", "initialize", "ping"]);
  const round4 = (v) => Math.round(Number(v || 0) * 10000) / 10000, round1 = (v) => Math.round(Number(v || 0) * 10) / 10;
  const isPartnerKey = (mk, row) => /partner|claude|opus|sonnet|gpt|anthropic|o1|o3/i.test(String(row?.pool_key || row?.pool || mk || ""));
  const rowRetailUsd = (r) => (r?.cost_usd_micros != null && Number(r.cost_usd_micros) > 0 ? Number(r.cost_usd_micros) / 1e6 : Math.max(0, Number(r?.est_cost_usd ?? r?.api_retail_usd ?? r?.api_retail_value_usd ?? 0)));
  function threeWayPcts(g, p, a) {
    const vals = [Math.max(0, Number(g || 0)), Math.max(0, Number(p || 0)), Math.max(0, Number(a || 0))], tot = vals[0] + vals[1] + vals[2];
    if (tot <= 0) return [0, 0, 0];
    const pcts = vals.map((v) => round1((v / tot) * 100)), diff = round1(100 - (pcts[0] + pcts[1] + pcts[2]));
    if (Math.abs(diff) >= 0.05) { let best = 0; for (let i = 1; i < 3; i += 1) if (vals[i] > vals[best]) best = i; pcts[best] = round1(Math.max(0, pcts[best] + diff)); }
    return pcts;
  }
  const isoMonday = (s) => { const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(s || "")); if (!m) return String(s || "").slice(0, 10); const d = new Date(Date.UTC(+m[1], +m[2] - 1, +m[3])); d.setUTCDate(d.getUTCDate() - ((d.getUTCDay() + 6) % 7)); return d.toISOString().slice(0, 10); };
  function rollupPoolSeries(dates, sh, gArr, pArr, aArr) {
    const isH = sh === 1 || dates.some((d) => /\d{2}:\d{2}/.test(String(d || ""))), daySet = new Set(dates.map((d) => String(d || "").slice(0, 10)).filter(Boolean));
    const binDaily = isH && daySet.size >= 4 && daySet.size <= 92, binWeekly = daySet.size > 92 && (isH || sh < 168);
    if (!binDaily && !binWeekly) return { res: isH ? "hourly" : (sh >= 168 ? "weekly" : "daily"), sh: isH ? 1 : sh, dates, gArr, pArr, aArr };
    const wk = binWeekly, bkt = new Map();
    dates.forEach((d, i) => {
      const day = String(d || "").slice(0, 10); if (!day) return;
      const k = wk ? isoMonday(day) : day, cur = bkt.get(k) || [0, 0, 0];
      cur[0] += Number(gArr[i] || 0); cur[1] += Number(pArr[i] || 0); cur[2] += Number(aArr[i] || 0); bkt.set(k, cur);
    });
    const outD = Array.from(bkt.keys()).sort();
    return { res: wk ? "weekly" : "daily", sh: wk ? 168 : 24, dates: outD, gArr: outD.map((k) => bkt.get(k)[0]), pArr: outD.map((k) => bkt.get(k)[1]), aArr: outD.map((k) => bkt.get(k)[2]) };
  }

  function buildDailyCostByPool(bundle, opts) {
    const b = resolveBundle(bundle) || {}, ms = b.model_series || {}, dates = Array.isArray(ms.dates) ? ms.dates.slice() : (Array.isArray(b.velocity_series?.dates) ? b.velocity_series.dates.slice() : []);
    const n = dates.length, sh = Number(ms.step_hours || (String(dates[0] || "").length > 10 ? 1 : 24)), rows = Array.isArray(b.model_usage_vs_target) ? b.model_usage_vs_target : (Array.isArray(b.model_rate_card) ? b.model_rate_card : []);
    const pm = new Map(); rows.forEach((r) => { if (r?.model_key) pm.set(String(r.model_key), isPartnerKey(r.model_key, r) ? "partner" : "google"); });
    const sumLayers = (map) => {
      const g = new Array(n).fill(0), p = new Array(n).fill(0);
      if (map && typeof map === "object") Object.entries(map).forEach(([mk, arr]) => { if (!Array.isArray(arr)) return; const dst = (pm.get(mk) || (isPartnerKey(mk) ? "partner" : "google")) === "partner" ? p : g; for (let i = 0; i < Math.min(n, arr.length); i += 1) dst[i] += Math.max(0, Number(arr[i] || 0)); });
      return [g, p];
    };
    let [gArr, pArr] = sumLayers(ms.cost_layers);
    if (n > 0 && gArr.reduce((a, x) => a + x, 0) + pArr.reduce((a, x) => a + x, 0) <= 0) {
      const gRet = rows.reduce((s, r) => s + (!isPartnerKey(r?.model_key, r) ? rowRetailUsd(r) : 0), 0), pRet = rows.reduce((s, r) => s + (isPartnerKey(r?.model_key, r) ? rowRetailUsd(r) : 0), 0);
      let [gAct, pAct] = sumLayers(ms.token_layers); if (gAct.reduce((a, x) => a + x, 0) + pAct.reduce((a, x) => a + x, 0) <= 0) [gAct, pAct] = sumLayers(ms.layers);
      const gTot = gAct.reduce((a, x) => a + x, 0), pTot = pAct.reduce((a, x) => a + x, 0);
      gArr = gTot > 0 ? gAct.map((v) => gRet * (v / gTot)) : new Array(n).fill(gRet > 0 ? gRet / n : 0);
      pArr = pTot > 0 ? pAct.map((v) => pRet * (v / pTot)) : new Array(n).fill(pRet > 0 ? pRet / n : 0);
    }
    const apiTotal = Math.max(0, Number(opts?.apiTotalUsd ?? b.home_billing?.summary?.direct_api_usd ?? b.billing_comparison?.api_metered_usd ?? b.gemini_api_budget?.windows?.["7d"]?.spent_usd ?? 0));
    let aArr;
    if (Array.isArray(opts?.apiLayers) && opts.apiLayers.length === n) aArr = opts.apiLayers.map((v) => Math.max(0, Number(v || 0)));
    else if (Array.isArray(b.daily_cost_by_pool?.layers?.api) && b.daily_cost_by_pool.layers.api.length === n && opts?.apiTotalUsd == null) aArr = b.daily_cost_by_pool.layers.api.map((v) => Math.max(0, Number(v || 0)));
    else if (n > 0 && apiTotal > 0) {
      const w = gArr.map((gv, i) => gv + pArr[i]), wSum = w.reduce((a, x) => a + x, 0), vArr = Array.isArray(b.velocity_series?.values) ? b.velocity_series.values : [], vSum = vArr.reduce((a, x) => a + Math.max(0, Number(x || 0)), 0);
      aArr = wSum > 0 ? w.map((v) => apiTotal * (v / wSum)) : (vSum > 0 ? Array.from({ length: n }, (_, i) => apiTotal * (Math.max(0, Number(vArr[i] || 0)) / vSum)) : new Array(n).fill(apiTotal / n));
    } else aArr = new Array(n).fill(0);
    const rolled = rollupPoolSeries(dates, sh, gArr, pArr, aArr), gOut = rolled.gArr.map(round4), pOut = rolled.pArr.map(round4), aOut = rolled.aArr.map(round4);
    const gT = round2(gOut.reduce((a, x) => a + x, 0)), pT = round2(pOut.reduce((a, x) => a + x, 0)), aT = round2(aOut.reduce((a, x) => a + x, 0));
    return { resolution: rolled.res, step_hours: rolled.sh, dates: rolled.dates, keys: POOL_KEYS.slice(), labels: Object.assign({}, POOL_LABELS), layers: { google: gOut, partner: pOut, api: aOut }, totals: { google: gT, partner: pT, api: aT, all: round2(gT + pT + aT) } };
  }
  function projSharesFromObj(p, fleetShares) {
    if (!p || typeof p !== "object") return fleetShares;
    const rps = p.recent_pool_split?.["7d"] || p.recent_pool_split?.["5h"];
    if (rps && (Number(rps.google_cost_micros || 0) + Number(rps.partner_cost_micros || 0)) > 0) { const g = Number(rps.google_cost_micros || 0), pt = Number(rps.partner_cost_micros || 0); return [g / (g + pt), pt / (g + pt)]; }
    let g = 0, pt = 0;
    const fold = (m) => { if (m && typeof m === "object") Object.entries(m).forEach(([mk, v]) => { const amt = typeof v === "object" ? Number(v?.cost_micros || v?.est_cost_usd || v?.tokens || v?.steps || 0) : Number(v || 0); if (isPartnerKey(mk)) pt += Math.max(0, amt); else g += Math.max(0, amt); }); };
    fold(p.model_cost_micros || p.model_splits);
    (p.sessions || []).forEach((s) => { if (s?.model_cost_micros || s?.model_splits) fold(s.model_cost_micros || s.model_splits); else if (s?.model_key || s?.dominant_model_key) { const amt = Math.max(0, Number(s.window_cost_micros || s.window_cost_usd || s.window_tokens || s.window_steps || 0)); if (isPartnerKey(s.model_key || s.dominant_model_key)) pt += amt; else g += amt; } });
    return (g + pt) > 0 ? [g / (g + pt), pt / (g + pt)] : fleetShares;
  }
  function enrichThreePoolSplits(bundle) {
    if (!bundle || typeof bundle !== "object") return bundle;
    const mRows = Array.isArray(bundle.model_usage_vs_target) ? bundle.model_usage_vs_target : (Array.isArray(bundle.model_rate_card) ? bundle.model_rate_card : []);
    const fg = mRows.reduce((s, r) => s + (!isPartnerKey(r?.model_key, r) ? rowRetailUsd(r) : 0), 0), fp = mRows.reduce((s, r) => s + (isPartnerKey(r?.model_key, r) ? rowRetailUsd(r) : 0), 0);
    const fleetShares = (fg + fp) > 0 ? [fg / (fg + fp), fp / (fg + fp)] : [1, 0], hb = bundle.home_billing && typeof bundle.home_billing === "object" ? bundle.home_billing : null, h = bundle.project_hierarchy && typeof bundle.project_hierarchy === "object" ? bundle.project_hierarchy : {};
    const allTop = [...(Array.isArray(h.top_projects) ? h.top_projects : []), ...(Array.isArray(h.other_projects) ? h.other_projects : (h.other_projects && typeof h.other_projects === "object" ? [h.other_projects] : [])), ...(Array.isArray(h.idle_projects) ? h.idle_projects : [])];
    const apiById = new Map(), shareById = new Map();
    if (hb?.fleet_alloc_index) Object.entries(hb.fleet_alloc_index).forEach(([id, v]) => { if (v && v.direct_api_usd != null) apiById.set(id, Number(v.direct_api_usd)); });
    if (Array.isArray(hb?.project_cost_rows)) hb.project_cost_rows.forEach((r) => { if (r?.project_id && r.direct_api_usd != null) apiById.set(r.project_id, Number(r.direct_api_usd)); });
    allTop.forEach((p) => { if (p?.project_id) shareById.set(p.project_id, projSharesFromObj(p, fleetShares)); (p?.projects || []).forEach((cp) => { if (cp?.project_id) shareById.set(cp.project_id, projSharesFromObj(cp, fleetShares)); }); });
    const applyRow = (p) => {
      if (!p || typeof p !== "object") return;
      const pid = String(p.project_id || ""), [gSh, pSh] = shareById.get(pid) || projSharesFromObj(p, fleetShares);
      const apiUsd = round2(p.direct_api_usd != null ? p.direct_api_usd : (apiById.get(pid) || 0)), retail = Math.max(0, Number(p.api_retail_value_usd != null ? p.api_retail_value_usd : (p.window_cost_micros != null ? Number(p.window_cost_micros) / 1e6 : (p.window_cost_usd || 0))));
      let gUsd = round2(retail * gSh), pUsd = round2(retail * pSh);
      const diff = round2(round2(retail) - (gUsd + pUsd));
      if (retail > 0 && Math.abs(diff) >= 0.005) { if (gSh >= pSh) gUsd = round2(Math.max(0, gUsd + diff)); else pUsd = round2(Math.max(0, pUsd + diff)); }
      const [gPct, pPct, aPct] = threeWayPcts(gUsd, pUsd, apiUsd);
      p.pool_breakdown = { google_usd: gUsd, partner_usd: pUsd, api_usd: apiUsd, google_pct: gPct, partner_pct: pPct, api_pct: aPct, total_usd: round2(gUsd + pUsd + apiUsd) };
      p.google_pct = gPct; p.partner_pct = pPct; p.api_pct = aPct;
      if (Array.isArray(p.projects)) p.projects.forEach(applyRow);
    };
    allTop.forEach(applyRow);
    if (Array.isArray(hb?.project_cost_rows)) hb.project_cost_rows.forEach(applyRow);
    return bundle;
  }

  function filterWireHandshakes(bundle) {
    const wt = bundle?.wire_telemetry;
    if (!wt || !Array.isArray(wt.recent_calls)) return bundle;
    wt.recent_calls = wt.recent_calls.filter((r) => {
      if (!r || typeof r !== "object") return false;
      const rpc = String(r.rpc || "").trim().toLowerCase(), tool = String(r.tool || "").trim().toLowerCase();
      return !((Boolean(rpc) && rpc !== "tools/call" && rpc !== "-") || HANDSHAKE_TOOLS.has(tool) || tool.startsWith("[rpc:") || tool.startsWith("notifications/"));
    });
    return bundle;
  }
  function derivePoolSplitRecent(bundle) {
    const rows = Array.isArray(bundle?.model_usage_vs_target) ? bundle.model_usage_vs_target : [];
    const agg = (winField) => {
      let gS = 0, pS = 0, gT = 0, pT = 0, gC = 0, pC = 0;
      rows.forEach((r) => { const w = r?.[winField]; if (!w || typeof w !== "object") return; const st = Number(w.steps || 0), tk = Number(w.tokens || 0), cm = Number(w.cost_micros != null ? w.cost_micros : Math.round(Number(w.cost_usd || 0) * 1e6)); if (isPartnerKey(r.model_key, r)) { pS += st; pT += tk; pC += cm; } else { gS += st; gT += tk; gC += cm; } });
      const pair = (g, p) => { const t = g + p; if (t <= 0) return { google_pct: 0, partner_pct: 0 }; const gp = round1((g / t) * 100); return { google_pct: gp, partner_pct: round1(100 - gp) }; };
      return { steps: pair(gS, pS), tokens: pair(gT, pT), cost: pair(gC, pC) };
    };
    return { live: bundle?.live !== false, "5h": agg("last_5h"), "7d": agg("last_7d") };
  }
  function ensureHomeModelsAndRateCard(b) {
    if (!b || typeof b !== "object") return;
    if (!Array.isArray(b.model_usage_vs_target) || !b.model_usage_vs_target.length) {
      const fb = [b.model_rate_card, b.home_billing?.model_rate_card, b.model_balance].find((a) => Array.isArray(a) && a.length);
      if (fb) b.model_usage_vs_target = fb.map((r) => Object.assign({}, r));
    }
    const rows = Array.isArray(b.model_usage_vs_target) ? b.model_usage_vs_target : [], totC = rows.reduce((s, r) => s + Math.max(0, Number(r?.est_cost_usd ?? r?.api_retail_usd ?? 0)), 0);
    rows.forEach((r) => {
      if (!r || typeof r !== "object") return;
      const usd = round2(r.est_cost_usd ?? r.api_retail_usd ?? (r.cost_usd_micros != null ? Number(r.cost_usd_micros) / 1e6 : 0));
      if (r.est_cost_usd == null) r.est_cost_usd = usd;
      if (r.api_retail_usd == null) r.api_retail_usd = usd;
      if (r.actual_calls == null && r.calls != null) r.actual_calls = Number(r.calls);
      if (r.est_tokens == null && r.tokens != null) r.est_tokens = Number(r.tokens);
      if (r.cost_share_pct == null) r.cost_share_pct = totC > 0 ? round1((usd / totC) * 100) : 0;
    });
    const hb = b.home_billing && typeof b.home_billing === "object" ? b.home_billing : (b.home_billing = { summary: {}, project_cost_rows: [], unattributed_api_usd: 0 });
    const sortCard = (arr) => arr.map((r) => Object.assign({}, r)).sort((a, x) => (Number(x.api_retail_usd ?? x.est_cost_usd ?? 0) - Number(a.api_retail_usd ?? a.est_cost_usd ?? 0)) || (Number(x.est_tokens ?? 0) - Number(a.est_tokens ?? 0)) || String(a.model_key || "").localeCompare(String(x.model_key || "")));
    if (!Array.isArray(hb.model_rate_card) || !hb.model_rate_card.length) hb.model_rate_card = sortCard(Array.isArray(b.model_rate_card) && b.model_rate_card.length ? b.model_rate_card : rows);
    if (!Array.isArray(b.model_rate_card) || !b.model_rate_card.length) b.model_rate_card = JSON.parse(JSON.stringify(hb.model_rate_card));
  }
  function buildDailyCostByProject(bundle) {
    const b = resolveBundle(bundle) || {}, poolSrc = (Array.isArray(b.daily_cost_by_pool?.dates) && b.daily_cost_by_pool) || (Array.isArray(b.home_billing?.daily_cost_by_pool?.dates) && b.home_billing.daily_cost_by_pool) || buildDailyCostByPool(b);
    const rawDates = Array.isArray(b.project_hierarchy?.dates) && b.project_hierarchy.dates.length ? b.project_hierarchy.dates : (Array.isArray(b.model_series?.dates) && b.model_series.dates.length ? b.model_series.dates : (poolSrc?.dates || []));
    let targetDates = Array.isArray(poolSrc?.dates) ? poolSrc.dates.slice() : [], sh = Number(poolSrc?.step_hours || 24), cadence = sh === 1 ? "hourly" : (sh >= 168 ? "weekly" : "daily");
    if (!targetDates.length && rawDates.length) {
      const r = rollupPoolSeries(rawDates, String(rawDates[0] || "").length > 10 ? 1 : 24, [], [], []);
      targetDates = r.dates.slice(); sh = r.sh; cadence = r.res;
    }
    const n = targetDates.length, idxMap = new Map();
    targetDates.forEach((d, i) => { const s = String(d || "").trim(); idxMap.set(s, i); if (sh === 1 && s.length >= 13 && !idxMap.has(s.slice(0, 13))) idxMap.set(s.slice(0, 13), i); });
    const ly = poolSrc?.layers || {}, wArr = Array.from({ length: n }, (_, i) => Number(ly.google?.[i] || 0) + Number(ly.partner?.[i] || 0) + Number(ly.api?.[i] || 0)), wSum = wArr.reduce((s, v) => s + v, 0);
    const binSeries = (arr, fbUsd) => {
      const out = new Array(n).fill(0);
      if (Array.isArray(arr) && arr.length && n > 0) {
        for (let i = 0; i < Math.min(arr.length, rawDates.length); i += 1) {
          const rd = String(rawDates[i] || "").trim(), k = sh === 1 ? rd : (sh >= 168 ? isoMonday(rd) : rd.slice(0, 10));
          const ti = idxMap.get(k) ?? (sh === 1 ? idxMap.get(rd.slice(0, 13)) : undefined);
          if (ti != null) out[ti] += Math.max(0, Number(arr[i] || 0));
        }
      } else if (fbUsd > 0 && n > 0) { for (let i = 0; i < n; i += 1) out[i] = wSum > 0 ? fbUsd * (wArr[i] / wSum) : fbUsd / n; }
      return out.map(round4);
    };
    const domPool = (p) => {
      const d = String(p?.dominant_pool || "").trim().toLowerCase();
      if (d === "google" || d === "partner" || d === "api") return d;
      if (d === "claude") return "partner";
      const pb = p?.pool_breakdown || {}, v = [["google", Number(pb.google_usd ?? p?.google_pct ?? 0)], ["partner", Number(pb.partner_usd ?? p?.partner_pct ?? 0)], ["api", Number(pb.api_usd ?? p?.api_pct ?? 0)]].sort((a, x) => x[1] - a[1]);
      return v[0][1] > 0 ? v[0][0] : "google";
    };
    const hbRows = [...(Array.isArray(b.home_billing?.projects) ? b.home_billing.projects : []), ...(Array.isArray(b.home_billing?.project_cost_rows) ? b.home_billing.project_cost_rows : [])];
    const hbById = new Map(hbRows.filter((r) => r?.project_id).map((r) => [String(r.project_id), r])), h = b.project_hierarchy || {}, otherRaw = h.other_projects;
    const otherKids = new Set((otherRaw && !Array.isArray(otherRaw) && Array.isArray(otherRaw.projects) ? otherRaw.projects : []).map((c) => String(c?.project_id || "")).filter(Boolean));
    const projMap = new Map();
    const putProj = (p) => { const pid = String(p?.project_id || ""); if (pid && !p.is_rollup) projMap.set(pid, Object.assign({}, hbById.get(pid) || {}, projMap.get(pid) || {}, p)); };
    (Array.isArray(h.top_projects) ? h.top_projects : []).forEach(putProj);
    if (Array.isArray(otherRaw)) otherRaw.forEach(putProj);
    hbRows.forEach((r) => { const pid = String(r?.project_id || ""); if (pid && !projMap.has(pid) && !otherKids.has(pid)) putProj(r); });
    const items = Array.from(projMap.values()).map((p) => {
      const data = binSeries(p.cost_series || p.daily_costs, Math.max(0, Number(p.window_cost_usd ?? p.api_retail_value_usd ?? p.total_usd ?? 0)));
      return { project_id: String(p.project_id), label: String(p.project_name || p.label || p.project_id), dominant_pool: domPool(p), total_usd: round2(data.reduce((s, x) => s + x, 0)), data };
    }).sort((a, x) => (x.total_usd - a.total_usd) || a.project_id.localeCompare(x.project_id));
    const active = items.filter((x) => x.total_usd > 0 || x.data.some((v) => v > 0)), series = active.slice(0, 6), rem = active.slice(6);
    const oData = new Array(n).fill(0); let oCount = rem.length;
    rem.forEach((r) => r.data.forEach((v, i) => { oData[i] += v; }));
    if (otherRaw && !Array.isArray(otherRaw) && typeof otherRaw === "object") {
      const orData = binSeries(otherRaw.cost_series, Math.max(0, Number(otherRaw.window_cost_usd ?? otherRaw.total_usd ?? 0)));
      orData.forEach((v, i) => { oData[i] += v; });
      oCount += Math.max(Number(otherRaw.projects_count ?? otherRaw.projects?.length ?? 0), orData.some((v) => v > 0) ? 1 : 0);
    }
    const oDataOut = oData.map(round4), oRollCnt = otherRaw && !Array.isArray(otherRaw) ? Number(otherRaw.projects_count ?? otherRaw.projects?.length ?? 0) : 0;
    return {
      cadence, step_hours: sh, dates: targetDates, top_n: 6, total_projects: Math.max(items.length + oRollCnt, series.length + oCount, hbById.size),
      series, other_series: { project_id: "__other__", label: "Other", dominant_pool: "mixed", total_usd: round2(oDataOut.reduce((s, x) => s + x, 0)), project_count: oCount, data: oDataOut },
    };
  }
  function decorate(bundle) {
    if (!bundle || typeof bundle !== "object") return bundle;
    bundle.gemini_api_budget = buildDemoBudget(bundle); bundle.run_advisor = buildDemoRunAdvisor(bundle);
    const tierBilling = buildDemoTierBilling(bundle);
    if (!bundle.tier_billing || !bundle.tier_billing.summary_tiles || !bundle.tier_billing.rows) bundle.tier_billing = tierBilling;
    bundle.billing_comparison = Object.assign({}, bundle.billing_comparison || {}, tierBilling);
    ensureHomeModelsAndRateCard(bundle);
    const sum = (bundle.home_billing.summary && typeof bundle.home_billing.summary === "object") ? bundle.home_billing.summary : (bundle.home_billing.summary = {});
    const estApi = round2(tierBilling.est_api_only_usd), actSpend = round2(sum.actual_spend_usd ?? tierBilling.actual_spend_usd);
    sum.est_api_only_usd = estApi; sum.actual_spend_usd = actSpend; sum.net_savings_usd = round2(estApi - actSpend);
    if (bundle.subagent_series && Array.isArray(bundle.model_series?.dates)) bundle.subagent_series.dates = bundle.model_series.dates.slice();
    const poolSeries = buildDailyCostByPool(bundle);
    bundle.daily_cost_by_pool = poolSeries;
    bundle.home_billing.daily_cost_by_pool = JSON.parse(JSON.stringify(poolSeries));
    enrichThreePoolSplits(bundle);
    bundle.home_billing.daily_cost_by_project = buildDailyCostByProject(bundle);
    filterWireHandshakes(bundle);
    bundle.api_digest = buildDemoApiDigest(bundle);
    if (!bundle.pool_split_recent) bundle.pool_split_recent = derivePoolSplitRecent(bundle);
    buildDemoErrors(bundle);
    const drops = getDemoDrops(bundle);
    if (!bundle.error_summary.stream_drops) bundle.error_summary.stream_drops = drops.stream_drops;
    if (!bundle.error_summary.canceled_interrupted) bundle.error_summary.canceled_interrupted = drops.canceled_interrupted;
    V9.DemoRecent?.decorateInsights?.(bundle);
    if (V9.state && V9.state.demoMode) V9.state.pacerData = buildDemoPacerPayload(bundle);
    return bundle;
  }
  V9.DemoQuota = {
    DEFAULT_LIMITS, getLimits, setLimits, resetLimits, buildDemoBudget, buildDemoRunAdvisor, buildDemoTierBilling, buildDemoApiDigest,
    buildDemoPacerPayload, getQuotaBins, getDemoDrops, buildDailyCostByPool, buildDailyCostByProject, enrichThreePoolSplits, filterWireHandshakes, decorate,
  };
})();
