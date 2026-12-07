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

  function setLimits(next) {
    if (next && typeof next === "object") {
      customLimitsActive = true;
      activeLimits = { "5h": normalizeLimit(next["5h"], activeLimits["5h"]), "7d": normalizeLimit(next["7d"], activeLimits["7d"]) };
    }
    return buildDemoBudget(V9.state?.bundle);
  }
  function resetLimits() {
    customLimitsActive = false;
    activeLimits = Object.assign({}, DEFAULT_LIMITS);
    return buildDemoBudget(V9.state?.bundle);
  }

  function resolveGoogleClock(rawBkt, winSec, nowMs) {
    if (!rawBkt || typeof rawBkt !== "object") return { clock_mode: "rolling_fallback", elapsed_pct: 100, reset_time: null };
    const rawRem = rawBkt.remaining_pct != null ? Number(rawBkt.remaining_pct) : (rawBkt.used_pct != null ? 100 - Number(rawBkt.used_pct) : 100);
    const rem = clampPct(rawRem), hasReset = Boolean(rawBkt.has_active_reset || rawBkt.reset_time || rem < 99.9);
    const isStandby = Boolean(rawBkt.standby) || String(rawBkt.cycle_state || "").toUpperCase() === "STANDBY" || (!hasReset && rem >= 99.9);
    if (isStandby || rawBkt.elapsed_pct == null || !Number.isFinite(Number(rawBkt.elapsed_pct))) return { clock_mode: "rolling_fallback", elapsed_pct: 100, reset_time: null };
    const el = clampPct(rawBkt.elapsed_pct);
    return { clock_mode: "synced_google", elapsed_pct: el, reset_time: rawBkt.reset_time || new Date(nowMs + ((100 - el) / 100) * winSec * 1000).toISOString() };
  }

  function buildDemoBudgetSeries(rawSeries, limit, spent, targetEl) {
    const lim = round2(limit), endEl = targetEl != null && Number.isFinite(Number(targetEl)) ? clampPct(targetEl) : 100;
    const remUsd = Math.max(0, round2(lim - spent));
    if (Array.isArray(rawSeries) && rawSeries.length) {
      return rawSeries.map((pt) => ({
        elapsed_pct: clampPct(pt?.elapsed_pct),
        remaining_usd: Math.max(0, Math.min(lim, round2(pt?.remaining_usd ?? lim))),
      }));
    }
    if (endEl <= 0) return [{ elapsed_pct: 0, remaining_usd: remUsd }];
    return [{ elapsed_pct: 0, remaining_usd: lim }, { elapsed_pct: endEl, remaining_usd: remUsd }];
  }

  function buildDemoBudget(bundle) {
    const b = resolveBundle(bundle), gPool = b?.quota_and_pools?.pools?.google || {};
    const rawBudget = b?.gemini_api_budget && typeof b.gemini_api_budget === "object" ? b.gemini_api_budget : {};
    const rawApi = b?.quota_and_pools?.pacer_summary?.api || {};
    const poolBuckets = { "5h": gPool.bucket_5h, "7d": gPool.bucket_weekly || gPool.bucket_7d }, winSecs = { "5h": 18000, "7d": 604800 };
    const nowMs = Math.floor(Date.now() / 60000) * 60000, windows = {};
    let allOk = true;
    ["5h", "7d"].forEach((wk) => {
      const rw = rawBudget.windows?.[wk] || rawApi[wk] || {};
      const limit = customLimitsActive ? normalizeLimit(activeLimits[wk], DEFAULT_LIMITS[wk]) : normalizeLimit(rw.limit_usd ?? activeLimits[wk], DEFAULT_LIMITS[wk]);
      const spent = Math.max(0, round2(rw.spent_usd ?? 0)), headroom = Math.max(0, round2(limit - spent));
      const headroomOk = limit <= 0 ? spent <= 0 : headroom > limit * 0.15;
      if (!headroomOk) allOk = false;
      const clk = poolBuckets[wk] ? resolveGoogleClock(poolBuckets[wk], winSecs[wk], nowMs)
        : (rw.clock_mode ? { clock_mode: rw.clock_mode, elapsed_pct: clampPct(rw.elapsed_pct ?? 100), reset_time: rw.reset_time || null } : resolveGoogleClock(null, winSecs[wk], nowMs));
      const sameLimit = rw.limit_usd != null && Math.abs(Number(rw.limit_usd) - limit) < 0.005;
      windows[wk] = {
        limit_usd: limit, spent_usd: spent, headroom_usd: headroom, headroom_ok: headroomOk,
        elapsed_pct: clk.elapsed_pct, reset_time: clk.reset_time, clock_mode: clk.clock_mode,
        series: buildDemoBudgetSeries(sameLimit ? rw.series : null, limit, spent, clk.elapsed_pct),
      };
    });
    return { state: allOk ? "OK" : "LOW HEADROOM", configured: true, windows };
  }

  function extractBucketRem(poolObj) {
    const bkt = poolObj?.bucket_weekly || poolObj?.bucket_7d;
    if (!bkt || typeof bkt !== "object") return null;
    if (bkt.remaining_pct != null && Number.isFinite(Number(bkt.remaining_pct))) return clampPct(bkt.remaining_pct);
    if (bkt.used_pct != null && Number.isFinite(Number(bkt.used_pct))) return clampPct(100 - Number(bkt.used_pct));
    return null;
  }

  function buildDemoRunAdvisor(bundle) {
    const b = resolveBundle(bundle), rawRa = b?.run_advisor && typeof b.run_advisor === "object" ? b.run_advisor : {};
    const rawRec = rawRa.recommended_setup && typeof rawRa.recommended_setup === "object" ? rawRa.recommended_setup : {};
    const pools = b?.quota_and_pools?.pools || {};
    const gRem = extractBucketRem(pools.google) ?? (rawRec.gemini_weekly_remaining_pct != null ? clampPct(rawRec.gemini_weekly_remaining_pct) : null);
    const pRem = extractBucketRem(pools.claude || pools.partner) ?? (rawRec.partner_weekly_remaining_pct != null ? clampPct(rawRec.partner_weekly_remaining_pct) : null);
    const usePartner = Boolean(gRem !== null && gRem < 30 && pRem !== null && pRem > gRem);
    const pool = usePartner ? "Partner IDE Pool" : (rawRec.pool && !/tab\s*\d/i.test(rawRec.pool) ? String(rawRec.pool) : "Gemini IDE Pool");
    const ideMode = String(rawRec.ide_mode && !/tab\s*\d/i.test(rawRec.ide_mode) ? rawRec.ide_mode : "Plan");
    const model = usePartner ? "Claude Sonnet 5.5" : String(rawRec.model || (ideMode === "Fast" ? "Gemini 4 Hydrogen" : "Gemini 4 Carbon"));
    const surgeonRole = String(rawRec.surgeon_role || "hydrogen-surgeon");
    const sessRec = String(rawRec.session_recommendation || "Open a New IDE Chat");
    const wtRec = String(rawRec.worktree_recommendation || "Keep Worktree OFF");
    const branch = String(rawRec.branch || "develop").replace(/`/g, "").trim() || "develop";
    const scopePid = String(b?.scope?.project_id || b?.project_id || "").trim();
    const scopePname = String(b?.scope?.project_name || b?.project_name || "").trim();
    const rawHid = String(rawRec.handoff_id || "").trim();
    const handoffId = rawHid && rawHid !== "<handoff_id>" ? rawHid : "";
    const pastePrompt = handoffId ? String(rawRec.paste_prompt || `Run handoff ${handoffId}`) : (scopePname ? `Continue ${scopePname} in a New IDE Chat` : "Open a New IDE Chat");
    const pathLabel = handoffId ? String(rawRec.path_label || (ideMode === "Fast" ? "Staged Locally" : "Staged IDE Build")) : (scopePname ? "Project New IDE Session" : "General New IDE Session");
    const apiBudgetOk = Boolean(rawRec.api_budget_ok ?? (b?.gemini_api_budget?.state === "OK"));
    const bgApiEligible = Boolean(rawRec.background_api_run_eligible);
    const setup = {
      task_size: rawRec.task_size || (ideMode === "Fast" ? "small_fix" : "big_build"),
      path_label: pathLabel, pool, model, ide_mode: ideMode, surgeon_role: surgeonRole,
      handoff_id: handoffId, paste_prompt: pastePrompt, session_recommendation: sessRec,
      worktree_recommendation: wtRec, branch, gemini_weekly_remaining_pct: gRem, partner_weekly_remaining_pct: pRem,
      api_budget_ok: apiBudgetOk, background_api_run_eligible: bgApiEligible,
      ...(scopePname ? { project_id: scopePid, project_name: scopePname } : {}),
    };
    const fmtPct = (v) => (v != null && Number.isFinite(Number(v)) ? `${Math.round(Number(v))}%` : "n/a");
    const qParts = [`Google ${fmtPct(gRem)} wk`, `Partner ${fmtPct(pRem)} wk`];
    if (bgApiEligible) qParts.push("Bg API Eligible"); else if (apiBudgetOk) qParts.push("API Budget OK");
    if (pathLabel) qParts.push(pathLabel);
    const lines = [...(scopePname ? [`**Project:** ${scopePname}`] : []), `**Session & Branch:** ${sessRec} · ${wtRec} · \`${branch}\``, `**Model & Mode:** ${model} · ${ideMode} · ${surgeonRole}`, `**Quota Pools:** ${qParts.join(" · ")}`, `**Prompt:** \`${pastePrompt}\``];
    return { scope_mode: scopePid ? "project" : "home", recommended_setup: setup, launch_card: lines.join("\n"), ...(Array.isArray(rawRa.launch_candidates) ? { launch_candidates: rawRa.launch_candidates } : {}) };
  }

  function resolveTierId(raw) {
    const s = String(raw || "").trim().toLowerCase().replace(/[-\s]+/g, "_");
    if (s.includes("plus") || s.includes("2x_free")) return "google_ai_plus";
    if (s.includes("5x")) return "google_ai_ultra_5x";
    if (s.includes("20x")) return "google_ai_ultra_20x";
    return s.includes("pro") || s === "1x" ? "google_ai_pro" : "google_ai_ultra_20x";
  }

  function resolveDemoWeeklyLoad(bundle, bc, tb) {
    const explicit = tb.base_20x_load_pct !== undefined ? tb.base_20x_load_pct : bc.base_20x_load_pct;
    const explicitSrc = tb.quota_load_source || bc.quota_load_source;
    if (explicit !== undefined) {
      if (explicit == null || !Number.isFinite(Number(explicit))) return { base20xLoad: null, loadSource: explicitSrc || "unavailable" };
      return { base20xLoad: Math.round(Math.max(0, Number(explicit)) * 10) / 10, loadSource: explicitSrc || "live_quota" };
    }
    const gPool = bundle?.quota_and_pools?.pools?.google || {};
    const pacerBk = bundle?.quota_and_pools?.pacer_summary?.buckets || {};
    const candidates = [gPool.bucket_weekly, gPool.bucket_7d, pacerBk.google_weekly, pacerBk.google_7d];
    for (const bkt of candidates) {
      if (!bkt || typeof bkt !== "object") continue;
      if (bkt.sample_count != null && Number(bkt.sample_count) <= 0) continue;
      if (bkt.standby === true && bkt.used_pct == null && bkt.sample_count == null) continue;
      if (bkt.used_pct != null && Number.isFinite(Number(bkt.used_pct))) {
        return { base20xLoad: Math.round(Math.max(0, Number(bkt.used_pct)) * 10) / 10, loadSource: "live_quota" };
      }
      if (bkt.remaining_pct != null && Number.isFinite(Number(bkt.remaining_pct))) {
        return { base20xLoad: Math.round(Math.max(0, 100 - Number(bkt.remaining_pct)) * 10) / 10, loadSource: "live_quota" };
      }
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
      const loadPct = prev && prev.quota_load_pct !== undefined
        ? (prev.quota_load_pct != null ? Number(prev.quota_load_pct) : null)
        : (base20xLoad == null ? null : (base20xLoad * sp.scale > 0 ? Math.max(0.1, Math.round(base20xLoad * sp.scale * 10) / 10) : 0));
      const planUsd = prev && prev.plan_usd != null ? round2(prev.plan_usd) : (isCur && planOvr != null ? round2(planOvr * monthsFactor) : prorated);
      let creditsUsd = null, apiUsd = null, grandTotal = null, spilloverOk = false;
      if (isCur) {
        creditsUsd = prev && prev.credits_usd != null ? round2(prev.credits_usd) : creditsPurchased;
        apiUsd = prev && prev.api_usd != null ? round2(prev.api_usd) : apiMetered;
        grandTotal = prev && prev.grand_total_usd != null ? round2(prev.grand_total_usd) : round2(planUsd + creditsUsd + apiUsd);
        spilloverOk = true;
      } else if (loadPct != null) {
        creditsUsd = prev && prev.credits_usd != null ? round2(prev.credits_usd) : (loadPct > 100 && suppRetail > 0 ? round2(Math.max(0, ((loadPct - 100) / loadPct) * suppRetail - proratedCredits)) : 0);
        apiUsd = prev && prev.api_usd != null ? round2(prev.api_usd) : round2(exclRetail + apiMetered);
        grandTotal = prev && prev.grand_total_usd != null ? round2(prev.grand_total_usd) : round2(planUsd + creditsUsd + apiUsd);
        spilloverOk = true;
      }
      const row = {
        id: sp.id, label: sp.label, monthly_usd: sp.mo, included_credits_usd: sp.inc, pool_multiplier: sp.mult, storage: sp.stor,
        window_cost_usd: prorated, net_savings_usd: round2(curUsage - prorated), value_multiplier: prorated > 0 ? round2(curUsage / prorated) : 0,
        notes: sp.notes, is_current: isCur, is_estimated: !isCur, quota_load_pct: loadPct, capacity_spillover_available: spilloverOk,
        plan_usd: planUsd, credits_usd: creditsUsd, api_usd: apiUsd, api_overage_usd: apiUsd, grand_total_usd: grandTotal,
        plan_monthly_usd: round2(planUsd / monthsFactor),
        credits_per_month_usd: creditsUsd != null ? round2(creditsUsd / monthsFactor) : null,
        api_overage_per_month_usd: apiUsd != null ? round2(apiUsd / monthsFactor) : null,
        grand_total_per_month_usd: grandTotal != null ? round2(grandTotal / monthsFactor) : null,
        excluded_models: sp.excl, excluded_models_retail_usd: exclRetail, supported_ide_retail_usd: suppRetail,
      };
      rows[sp.key] = row;
      return row;
    });
    const curTier = tiers.find((t) => t.is_current) || tiers[0];
    const estApiOnly = round2(Math.max(curUsage, stdUsd) + apiMetered), actualSpend = curTier.grand_total_usd || 0;
    const calDelta = round2(estApiOnly - actualSpend), calMult = actualSpend > 0 ? round2(estApiOnly / actualSpend) : 0;
    const stdDelta = round2(stdUsd - curUsage), stdDeltaPct = curUsage > 0 ? Math.round((stdDelta / curUsage) * 1000) / 10 : 0;
    return {
      currency: "USD", active_profile: activeProfile, active_tier_id: activeTierId, window_days: winDays, active_days: actDays, months_factor: monthsFactor,
      historical_usd: curUsage, forecast_usd: stdUsd, promo_usd: curUsage, standard_usd: stdUsd, standard_delta_usd: stdDelta, standard_delta_pct: stdDeltaPct,
      avg_usd_per_active_day: round2(curUsage / actDays), current_usage_usd: curUsage, est_api_only_usd: estApiOnly,
      actual_spend_usd: actualSpend, actual_spend_per_month_usd: curTier.grand_total_per_month_usd ?? 0,
      credits_purchased_usd: creditsPurchased, plan_override_usd: planOvr, effective_plan_cost_usd: curTier.plan_usd, active_plan_usd: curTier.plan_usd,
      plan_monthly_usd: curTier.plan_monthly_usd, api_metered_usd: apiMetered, base_20x_load_pct: base20xLoad, quota_load_source: loadSource,
      summary_tiles: { current_usage: curUsage, est_api_only_cost: estApiOnly, actual_spend: actualSpend, local_calibrator: { multiplier: calMult, delta_usd: calDelta, break_even_ok: actualSpend > 0 ? calMult >= 1 : estApiOnly > 0 } },
      rows, tiers, drift_status: bc.drift_status || b?.model_drift_status || { status: "OK", checked_at: "", drift_count: 0, summary: "0 drift" },
    };
  }

  function buildDemoApiDigest(bundle) {
    const b = resolveBundle(bundle), snap = getSnapshot();
    const src = (b?.api_digest && typeof b.api_digest === "object" ? b.api_digest : null) || (snap?.api_digest && typeof snap.api_digest === "object" ? snap.api_digest : {});
    const allowed = Array.isArray(src.allowed_cadences) && src.allowed_cadences.length ? src.allowed_cadences.slice() : [0, 2, 4, 6, 8, 12, 16, 24];
    const cadence = Number.isFinite(Number(src.cadence_hours)) ? Number(src.cadence_hours) : 12;
    const lastStatus = String(src.last_status || "never");
    const lastEval = src.last_evaluated_at || src.evaluated_at || null;
    return Object.assign({}, src, {
      cadence_hours: cadence, allowed_cadences: allowed,
      cadence_label: String(src.cadence_label || (cadence === 0 ? "Off" : `Every ${cadence}h`)),
      last_evaluated_at: lastEval, evaluated_at: lastEval, last_checked_at: src.last_checked_at || null,
      last_status: lastStatus, sessions_reviewed: Math.max(0, Math.round(Number(src.sessions_reviewed || 0))),
      cost_usd: Number.isFinite(Number(src.cost_usd)) ? Math.max(0, Number(src.cost_usd)) : 0,
      model_key: String(src.model_key || "hydrogen"), model_label: String(src.model_label || "Hydrogen 4"),
      rework_verdict: String(src.rework_verdict || ""), top_error_pattern: src.top_error_pattern ?? null,
      idle_mcp_summary: String(src.idle_mcp_summary || ""),
      skipped_idle: src.skipped_idle != null ? Boolean(src.skipped_idle) : lastStatus === "skipped_idle",
      idle_note: String(src.idle_note || ""), api_key_configured: Boolean(src.api_key_configured),
    });
  }

  function makeIdealCurve(winHours) {
    return [{ elapsed_hours: 0, elapsed_pct: 0, remaining_pct: 100, used_pct: 0 }, { elapsed_hours: round3(winHours), elapsed_pct: 100, remaining_pct: 0, used_pct: 100 }];
  }

  function buildDemoCurve(el, rem, winHours, nowSec, isSteady) {
    if (el <= 0.2) {
      const e0 = clampPct(el);
      return [{ ts: round3(nowSec), elapsed_hours: round3((e0 / 100) * winHours), elapsed_pct: e0, remaining_pct: rem, used_pct: round2(100 - rem) }];
    }
    const startEl = isSteady ? 0 : round2(Math.min(el * 0.08, 4)), f1 = isSteady && el > 5 ? Math.min(0.16, 4 / el) : 0.16;
    const xF = [0, f1, 0.35, 0.56, 0.79, 1.0], yW = isSteady ? xF : [0, 0.11, 0.31, 0.54, 0.81, 1.0];
    return xF.map((f, i) => {
      const ptEl = clampPct(startEl + (el - startEl) * f), ptRem = clampPct(100 - (100 - rem) * yW[i]);
      return { ts: round3(nowSec - ((el - ptEl) / 100) * winHours * 3600), elapsed_hours: round3((ptEl / 100) * winHours), elapsed_pct: ptEl, remaining_pct: ptRem, used_pct: round2(100 - ptRem) };
    });
  }

  const PERIOD_BASELINES = {
    month: { scale: 1.0, c5h: 3, c7d: 2, api5h: 14.2, api7d: 12.8 },
    quarter: { scale: 0.88, c5h: 5, c7d: 4, api5h: 11.4, api7d: 10.6 },
    year: { scale: 0.76, c5h: 7, c7d: 6, api5h: 9.1, api7d: 8.4 },
    rolling: { scale: 1.08, c5h: 4, c7d: 3, api5h: 15.0, api7d: 13.6 },
  };

  function resolveDemoPeriod(bundle) {
    const p = bundle?.period || {};
    const timeframe = String(p.timeframe || V9.state?.timeframe || "month").trim().toLowerCase();
    const horizonMode = String(p.horizon_mode || p.mode || V9.state?.mode || "to_date").trim().toLowerCase();
    const offset = Number(p.offset ?? V9.state?.offset ?? 0) || 0;
    const spanKey = (horizonMode === "rolling" || timeframe === "rolling") ? "rolling" : (PERIOD_BASELINES[timeframe] ? timeframe : "month");
    return { timeframe, horizonMode, offset, spanKey, prof: PERIOD_BASELINES[spanKey] };
  }

  function computeDemoTrailingPace(curve, trailHours) {
    if (!Array.isArray(curve) || curve.length < 2) return null;
    const first = curve[0], last = curve[curve.length - 1];
    if (last.elapsed_hours - first.elapsed_hours <= 0) return null;
    const targetH = Math.max(first.elapsed_hours, last.elapsed_hours - trailHours);
    let remAtTarget = first.remaining_pct;
    for (let i = 1; i < curve.length; i += 1) {
      const prev = curve[i - 1], cur = curve[i];
      if (cur.elapsed_hours >= targetH) {
        const span = cur.elapsed_hours - prev.elapsed_hours;
        remAtTarget = prev.remaining_pct + (cur.remaining_pct - prev.remaining_pct) * (span > 0 ? (targetH - prev.elapsed_hours) / span : 0);
        break;
      }
    }
    const dtDays = (last.elapsed_hours - targetH) / 24;
    return dtDays > 0 ? round2(Math.max(0, remAtTarget - last.remaining_pct) / dtDays) : null;
  }

  function buildDemoPacerBucket(spec, rawBkt, pacerBkt, nowMs, periodInfo) {
    if (pacerBkt && typeof pacerBkt === "object" && pacerBkt.id) return Object.assign({}, pacerBkt);
    const winH = spec.winSec / 3600, trailH = spec.win === "5h" ? 1.0 : 24.0;
    const rawRem = rawBkt?.remaining_pct != null ? Number(rawBkt.remaining_pct) : (rawBkt?.used_pct != null ? 100 - Number(rawBkt.used_pct) : 100);
    const rem = clampPct(rawRem), hasReset = rawBkt ? Boolean(rawBkt.has_active_reset || rem < 99.9) : false;
    const standby = !hasReset && rem >= 99.9, ideal = makeIdealCurve(winH);
    const basePace = spec.win === "5h" ? (spec.pool === "google" ? 72.0 : 28.5) : (spec.pool === "google" ? 11.8 : 6.4);
    const fallbackAvg = round2(basePace * periodInfo.prof.scale);
    if (standby) {
      return {
        id: spec.id, label: spec.label, pool: spec.pool, window: spec.win, window_seconds: spec.winSec, window_hours: round2(winH),
        cycle_state: "STANDBY", standby: true, cold_start: false, early_refill_detected: false, sample_count: 0,
        reset_time: null, elapsed_hours: 0, elapsed_pct: 0, remaining_pct: 100, active_pace_pct_per_day: null,
        trailing_pace_pct_per_day: null, trailing_window_hours: trailH, period_avg_pace_pct_per_day: fallbackAvg,
        active_curve: [], ideal_curve: ideal, closed_cycles: [],
      };
    }
    const el = clampPct(rawBkt?.elapsed_pct != null ? rawBkt.elapsed_pct : 0);
    const resetTime = rawBkt?.reset_time || (el > 0 ? new Date(nowMs + ((100 - el) / 100) * spec.winSec * 1000).toISOString() : null);
    const curve = rem >= 99.9 ? buildDemoCurve(el, rem, winH, nowMs / 1000, true).slice(-1) : buildDemoCurve(el, rem, winH, nowMs / 1000, spec.steady);
    const coldStart = Boolean(rawBkt?.cold_start) || curve.length < 2;
    const first = curve[0], last = curve[curve.length - 1], dtDays = curve.length >= 2 ? (last.elapsed_hours - first.elapsed_hours) / 24 : 0;
    const pace = !coldStart && dtDays > 0 ? round2(Math.max(0, first.remaining_pct - last.remaining_pct) / dtDays) : null;
    const trailPace = !coldStart ? computeDemoTrailingPace(curve, trailH) : null;
    return {
      id: spec.id, label: spec.label, pool: spec.pool, window: spec.win, window_seconds: spec.winSec, window_hours: round2(winH),
      cycle_state: coldStart ? "COLD_START" : "ACTIVE", standby: false, cold_start: coldStart,
      early_refill_detected: Boolean(rawBkt?.early_refill_detected), sample_count: curve.length, reset_time: resetTime,
      elapsed_hours: round3((el / 100) * winH), elapsed_pct: el, remaining_pct: rem, active_pace_pct_per_day: pace,
      trailing_pace_pct_per_day: trailPace, trailing_window_hours: trailH,
      period_avg_pace_pct_per_day: fallbackAvg, active_curve: curve, ideal_curve: ideal, closed_cycles: [],
    };
  }

  function buildDemoApiPacer(bundle, periodInfo) {
    const budget = bundle?.gemini_api_budget || buildDemoBudget(bundle), rawPacerApi = bundle?.quota_and_pools?.pacer_summary?.api || {}, api = {};
    ["5h", "7d"].forEach((wk) => {
      const bw = budget?.windows?.[wk] || {}, pw = rawPacerApi[wk] || {}, winH = wk === "5h" ? 5 : 168, trailH = wk === "5h" ? 1.0 : 24.0;
      const limitUsd = (bw && bw.limit_usd != null && Number.isFinite(Number(bw.limit_usd))) ? Number(bw.limit_usd) : DEFAULT_LIMITS[wk];
      const spentUsd = Math.max(0, Number(bw.spent_usd ?? pw.spent_usd ?? 0));
      const remPct = limitUsd > 0 ? clampPct(((limitUsd - spentUsd) / limitUsd) * 100) : 100;
      const elPct = bw.elapsed_pct != null ? clampPct(bw.elapsed_pct) : 100, elHours = round3((elPct / 100) * winH);
      const activePace = pw.active_pace_pct_per_day != null ? Number(pw.active_pace_pct_per_day) : (elHours > 0 ? round2(((100 - remPct) / elHours) * 24) : null);
      const trailPace = pw.trailing_pace_pct_per_day != null ? Number(pw.trailing_pace_pct_per_day) : activePace;
      const baseApi = wk === "5h" ? periodInfo.prof.api5h : periodInfo.prof.api7d;
      const periodAvg = pw.period_avg_pace_pct_per_day != null ? Number(pw.period_avg_pace_pct_per_day) : round2(baseApi * (DEFAULT_LIMITS[wk] / Math.max(0.5, limitUsd)));
      api[wk] = {
        window: wk, window_hours: winH, limit_usd: limitUsd, spent_usd: spentUsd, remaining_pct: remPct,
        elapsed_pct: elPct, elapsed_hours: elHours, reset_time: bw.reset_time || pw.reset_time || null,
        clock_mode: bw.clock_mode || pw.clock_mode || "rolling_fallback", active_pace_pct_per_day: activePace,
        trailing_pace_pct_per_day: trailPace, trailing_window_hours: trailH, period_avg_pace_pct_per_day: periodAvg,
      };
    });
    return api;
  }

  function buildDemoPacerPayload(bundle) {
    const b = resolveBundle(bundle), pools = b?.quota_and_pools?.pools || {}, pacerBk = b?.quota_and_pools?.pacer_summary?.buckets || {};
    const nowMs = Math.floor(Date.now() / 60000) * 60000, periodInfo = resolveDemoPeriod(b);
    const specs = [
      [{ id: "google_5h", label: "Gemini 5h", pool: "google", win: "5h", winSec: 18000, steady: false }, pools.google?.bucket_5h, pacerBk.google_5h],
      [{ id: "claude_5h", label: "Partner 5h", pool: "claude", win: "5h", winSec: 18000, steady: true }, pools.claude?.bucket_5h, pacerBk.claude_5h],
      [{ id: "google_weekly", label: "Gemini 7d", pool: "google", win: "7d", winSec: 604800, steady: true }, pools.google?.bucket_weekly || pools.google?.bucket_7d, pacerBk.google_weekly || pacerBk.google_7d],
      [{ id: "claude_weekly", label: "Partner 7d", pool: "claude", win: "7d", winSec: 604800, steady: true }, pools.claude?.bucket_weekly || pools.claude?.bucket_7d, pacerBk.claude_weekly || pacerBk.claude_7d],
    ];
    const windows = { "5h": [], "7d": [] }, buckets = {};
    specs.forEach(([spec, rawBkt, pBkt]) => { const entry = buildDemoPacerBucket(spec, rawBkt, pBkt, nowMs, periodInfo); windows[spec.win].push(entry); buckets[spec.id] = entry; });
    return {
      ok: true, schema_version: 1, retention_days: 400, generated_at: new Date(nowMs).toISOString(), generated_epoch: round3(nowMs / 1000),
      period: { timeframe: periodInfo.timeframe, horizon_mode: periodInfo.horizonMode, offset: periodInfo.offset },
      windows, buckets, api: buildDemoApiPacer(b, periodInfo),
    };
  }

  const BIN_SPECS = [
    { id: "google_5h", label: "Gemini 5h", pool: "google", win: "5h", winH: 5 },
    { id: "google_weekly", label: "Gemini 7d", pool: "google", win: "7d", winH: 168 },
    { id: "claude_5h", label: "Partner 5h", pool: "claude", win: "5h", winH: 5 },
    { id: "claude_weekly", label: "Partner 7d", pool: "claude", win: "7d", winH: 168 },
  ];

  function buildEmptyBinEntry(spec) {
    const unit = spec.win === "5h" ? "h" : "d", tCount = spec.win === "5h" ? 5 : 7, round1 = (v) => Math.round(Number(v || 0) * 10) / 10;
    const bins = Array.from({ length: 10 }, (_x, i) => {
      const sPct = i * 10, ePct = (i + 1) * 10, pLbl = `${sPct}-${ePct}%`;
      const tLbl = spec.win === "5h" ? `${i * 0.5}h-${(i + 1) * 0.5}h` : `${round1(i * 0.7)}d-${round1((i + 1) * 0.7)}d`;
      return { bin_index: i, label: pLbl, pct_label: pLbl, time_label: tLbl, start_pct: sPct, end_pct: ePct, start_hours: round2((sPct / 100) * spec.winH), end_hours: round2((ePct / 100) * spec.winH), sample_count: 0, avg_remaining_pct: 100, min_remaining_pct: 100, max_remaining_pct: 100 };
    });
    const time_bins = Array.from({ length: tCount }, (_x, i) => {
      const sPct = round1((i / tCount) * 100), ePct = round1(((i + 1) / tCount) * 100), pLbl = `${sPct}-${ePct}%`, tLbl = `${i}${unit}-${i + 1}${unit}`;
      return { bin_index: i, label: tLbl, pct_label: pLbl, time_label: tLbl, start_pct: sPct, end_pct: ePct, start_hours: round2(i * (spec.win === "5h" ? 1 : 24)), end_hours: round2((i + 1) * (spec.win === "5h" ? 1 : 24)), sample_count: 0, avg_remaining_pct: 100, min_remaining_pct: 100, max_remaining_pct: 100 };
    });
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
    const totalCalls = Math.max(0, Number(es.total_calls ?? b?.kpis?.window_steps ?? 0));
    const totalErr = Math.max(0, Number(es.total_genuine_errors ?? es.total_errors ?? 0));
    const errRate = es.error_rate_pct != null ? Number(es.error_rate_pct) : (totalCalls + totalErr > 0 ? round2((totalErr / (totalCalls + totalErr)) * 100) : 0);
    return {
      ok: true, timeframe: b?.period || { key: "current_month", label: "Current Month", timeframe: "month", horizon_mode: "to_date", offset: 0 },
      stream_drops: es.stream_drops || emptyDrops, canceled_interrupted: es.canceled_interrupted || emptyCanceled,
      total_genuine_errors: totalErr, error_rate_pct: errRate, by_category: Array.isArray(es.by_category) ? es.by_category : [],
    };
  }

  function buildDemoErrors(bundle) {
    const rows = Array.isArray(bundle.model_usage_vs_target) ? bundle.model_usage_vs_target : [];
    const existing = bundle.error_summary && typeof bundle.error_summary === "object" ? bundle.error_summary : null;
    const byModelCounts = {};
    if (existing && existing.by_model && typeof existing.by_model === "object") {
      Object.entries(existing.by_model).forEach(([mk, val]) => {
        byModelCounts[mk] = typeof val === "number" ? val : Number(val?.count ?? val?.total ?? 0);
      });
    }
    if (existing && Array.isArray(existing.by_category)) {
      existing.by_category.forEach((cat) => {
        (Array.isArray(cat?.top_models) ? cat.top_models : []).forEach((tm) => {
          const mk = String(tm?.model_key || "");
          if (mk && !(mk in byModelCounts)) byModelCounts[mk] = (byModelCounts[mk] || 0) + Number(tm?.count || 0);
        });
      });
    }
    rows.forEach((r) => {
      if (!r) return;
      const ec = r.error_count != null && Number.isFinite(Number(r.error_count)) ? Math.max(0, Number(r.error_count)) : Math.max(0, Number(byModelCounts[r.model_key] || 0));
      const ac = Math.max(0, Number(r.actual_calls ?? r.calls ?? 0));
      r.error_count = ec;
      r.error_rate_pct = r.error_rate_pct != null && Number.isFinite(Number(r.error_rate_pct)) ? Number(r.error_rate_pct) : (ac > 0 ? Math.round((ec / ac) * 10000) / 100 : 0);
    });
    if (existing && (existing.total_errors != null || Array.isArray(existing.by_category))) return;
    const totalCalls = Math.max(0, Number((bundle.kpis && bundle.kpis.window_steps) || rows.reduce((s, r) => s + Number(r?.actual_calls || 0), 0)));
    bundle.error_summary = { demo: true, total_errors: 0, total_calls: totalCalls, success_rate_pct: totalCalls > 0 ? 100 : null, daily_stacked: [], by_category: [], by_model: {} };
  }

  function derivePoolSplitRecent(bundle) {
    const rows = Array.isArray(bundle?.model_usage_vs_target) ? bundle.model_usage_vs_target : [];
    const agg = (winField) => {
      let gS = 0, pS = 0, gT = 0, pT = 0, gC = 0, pC = 0;
      rows.forEach((r) => {
        if (!r || typeof r !== "object") return;
        const w = r[winField] && typeof r[winField] === "object" ? r[winField] : null;
        if (!w) return;
        const isPartner = /partner|claude|opus|sonnet|gpt|anthropic/i.test(String(r.pool_key || r.pool || r.model_key || ""));
        const st = Number(w.steps || 0), tk = Number(w.tokens || 0), cm = Number(w.cost_micros != null ? w.cost_micros : Math.round(Number(w.cost_usd || 0) * 1e6));
        if (isPartner) { pS += st; pT += tk; pC += cm; } else { gS += st; gT += tk; gC += cm; }
      });
      const pair = (g, p) => { const t = g + p; if (t <= 0) return { google_pct: 0, partner_pct: 0 }; const gp = Math.round((g / t) * 1000) / 10; return { google_pct: gp, partner_pct: Math.round((100 - gp) * 10) / 10 }; };
      return { steps: pair(gS, pS), tokens: pair(gT, pT), cost: pair(gC, pC) };
    };
    return { live: bundle?.live !== false, "5h": agg("last_5h"), "7d": agg("last_7d") };
  }

  function decorate(bundle) {
    if (!bundle || typeof bundle !== "object") return bundle;
    bundle.gemini_api_budget = buildDemoBudget(bundle);
    bundle.run_advisor = buildDemoRunAdvisor(bundle);
    const tierBilling = buildDemoTierBilling(bundle);
    if (!bundle.tier_billing || !bundle.tier_billing.summary_tiles || !bundle.tier_billing.rows) bundle.tier_billing = tierBilling;
    bundle.billing_comparison = Object.assign({}, bundle.billing_comparison || {}, tierBilling);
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
    DEFAULT_LIMITS, getLimits, setLimits, resetLimits, buildDemoBudget,
    buildDemoRunAdvisor, buildDemoTierBilling, buildDemoApiDigest, buildDemoPacerPayload, getQuotaBins, getDemoDrops, decorate,
  };
})();
