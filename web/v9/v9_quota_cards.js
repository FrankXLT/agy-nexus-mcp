/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 — Card 3 Pool Split & Card 4 Quota & Resets */
(() => {
  const V9 = (window.AgyV9 = window.AgyV9 || {});
  const CARET_SVG = '<svg width="8" height="5" viewBox="0 0 8 6" aria-hidden="true"><path d="M4 6L0.4 0.5H7.6L4 6Z" fill="currentColor"/></svg>';
  const TETHER_CARET_FILLED_SVG = '<svg width="8" height="6" viewBox="0 0 8 6" aria-hidden="true"><polygon points="1,1 7,1 4,5" fill="currentColor"/></svg>';
  const TETHER_CARET_HOLLOW_SVG = '<svg width="8" height="6" viewBox="0 0 8 6" aria-hidden="true"><polygon points="1,1 7,1 4,5" fill="var(--bg-surface, var(--bg-card))" stroke="currentColor" stroke-width="1.3" stroke-linejoin="round"/></svg>';
  const MODEL_SHORT_MAP = {
    carbon: "Carbon 4", neon: "Neon 4", argon: "Argon 4", hydrogen: "Hydrogen 4",
    flash_3_8: "Flash 3.8", claude_opus_5_5: "Opus 5.5", claude_sonnet_5_5: "Sonnet 5.5", gpt_oss_120b: "GPT-OSS 120B",
  };

  const numOrNull = (v) => {
    if (typeof v === "number") return Number.isFinite(v) ? v : null;
    if (typeof v === "string" && v.trim() !== "") { const n = Number(v); return Number.isFinite(n) ? n : null; }
    return null;
  };
  const clampPct = (v) => Math.max(0, Math.min(100, Number.isFinite(Number(v)) ? Number(v) : 0));
  const clampCaretPct = (v) => Math.max(2, Math.min(98, clampPct(v)));
  const fmtRemText = (remPct) => { const r = clampPct(remPct); return r > 0 && r < 10 ? r.toFixed(1).replace(/\.0$/, "") : String(Math.round(r)); };
  const fmtRecentPct = (v) => { const n = clampPct(v); return Math.abs(n - Math.round(n)) < 0.05 ? String(Math.round(n)) : n.toFixed(1); };
  const fmtSplitPair = (g, p) => `${fmtRecentPct(g)}/${fmtRecentPct(p)}`;
  const fmtMonthlyUsd = (v) => { const n = Number(v || 0); return !Number.isFinite(n) ? "$0" : (Math.abs(n - Math.round(n)) < 0.005 ? `$${Math.round(n)}` : `$${n.toFixed(2)}`); };
  const isGoogle = (m) => { const pk = String(m?.pool_key || "").toLowerCase(); return pk ? pk === "google" : String(m?.pool || "").toLowerCase().includes("google"); };

  function fmtTok(val) {
    if (typeof V9.fmtTok === "function") return V9.fmtTok(val);
    const n = Number(val || 0);
    if (!Number.isFinite(n) || n === 0) return "0";
    if (Math.abs(n) >= 1e9) return `${(n / 1e9).toFixed(2).replace(/\.00$/, "")}B`;
    if (Math.abs(n) >= 1e6) return `${(n / 1e6).toFixed(1).replace(/\.0$/, "")}M`;
    if (Math.abs(n) >= 1e3) return `${(n / 1e3).toFixed(1).replace(/\.0$/, "")}K`;
    return String(Math.round(n));
  }

  function resolveWindowKind(bucket, defaultWinSec, shortPrefix, fullPrefix, winType) {
    const raw = String(winType || (bucket && bucket.window) || shortPrefix || fullPrefix || "").toLowerCase();
    if (raw.includes("wk") || raw.includes("week") || raw.includes("7d")) return "wk";
    if (raw.includes("5h")) return "5h";
    return Number(defaultWinSec) >= 86400 ? "wk" : "5h";
  }
  function isExpiredResetBucket(bucket, nowMs) {
    if (!bucket || typeof bucket !== "object" || !bucket.has_active_reset) return false;
    const rtMs = bucket.reset_time ? Date.parse(String(bucket.reset_time)) : (numOrNull(bucket.reset_epoch) !== null ? Number(bucket.reset_epoch) * 1000 : NaN);
    return Number.isFinite(rtMs) && (rtMs + 60000) <= (nowMs ?? Date.now());
  }
  function resolveRemainingPct(bucket) { const actual = resolveActualRemainingPct(bucket); return actual !== null ? actual : 100; }
  function resolveActualRemainingPct(bucket) {
    if (!bucket || typeof bucket !== "object") return null;
    if (isExpiredResetBucket(bucket)) return 100;
    const rawRem = numOrNull(bucket.remaining_pct);
    if (rawRem !== null) return clampPct(rawRem);
    const used = numOrNull(bucket.used_pct);
    return used !== null ? clampPct(100 - used) : null;
  }
  function classifyRemainingLevel(remPct, isCooldown) {
    const rem = Number(remPct);
    if (isCooldown || (Number.isFinite(rem) && rem < 20)) return "near";
    return (Number.isFinite(rem) && rem < 25) ? "low" : "ok";
  }

  function shortModelName(mainObj) {
    if (mainObj && typeof mainObj === "object") {
      if (mainObj.short_label) return String(mainObj.short_label);
      if (mainObj.model_key && MODEL_SHORT_MAP[mainObj.model_key]) return MODEL_SHORT_MAP[mainObj.model_key];
      const lbl = String(mainObj.label || "").trim();
      if (/^Gemini\s+4\s+([A-Za-z]+)/i.test(lbl)) return `${lbl.replace(/^Gemini\s+4\s+/i, "")} 4`;
      if (/^Gemini\s+([\d.]+)\s+Flash/i.test(lbl)) return lbl.replace(/^Gemini\s+([\d.]+)\s+Flash.*/i, "Flash $1");
      if (lbl) return lbl;
    }
    return "Carbon 4";
  }

  function formatCompactReset(bucket) {
    const expired = isExpiredResetBucket(bucket);
    if (!bucket || typeof bucket !== "object" || !bucket.has_active_reset || !bucket.reset_time || expired) return { short: expired || resolveRemainingPct(bucket) >= 99.95 ? "100%" : "Active", clock: "" };
    const ms = Date.parse(String(bucket.reset_time)), diff = Number.isFinite(ms) ? ms - Date.now() : NaN;
    if (!Number.isFinite(ms)) return { short: "Active", clock: "" };
    if (diff <= 0) return { short: diff > -60000 ? "soon" : "100%", clock: "" };
    const totMin = Math.max(1, Math.floor(diff / 60000)), totHr = Math.floor(totMin / 60), remMin = totMin % 60;
    const days = Math.floor(totHr / 24), remHr = totHr % 24;
    const short = days >= 1 ? `${days}d ${remHr}h` : (totHr >= 1 ? `${totHr}h ${remMin}m` : `${totMin}m`);
    let clock = "";
    try {
      const opts = days >= 1 ? { weekday: "short", hour: "numeric", minute: "2-digit" } : { hour: "numeric", minute: "2-digit" };
      clock = new Intl.DateTimeFormat(undefined, opts).format(new Date(ms));
    } catch (_err) { clock = ""; }
    return { short, clock };
  }

  function computeClockPct(bucket, defaultWinSec) {
    if (!bucket || typeof bucket !== "object" || !bucket.has_active_reset || isExpiredResetBucket(bucket)) return 0;
    const winSec = Math.max(1, Number(bucket.window_seconds || defaultWinSec));
    const rtMs = bucket.reset_time ? Date.parse(String(bucket.reset_time)) : NaN;
    if (Number.isFinite(rtMs)) {
      const remSec = Math.max(0, Math.min(winSec, (rtMs - Date.now()) / 1000));
      return clampPct(Number((((winSec - remSec) / winSec) * 100).toFixed(1)));
    }
    return bucket.elapsed_pct != null ? clampPct(bucket.elapsed_pct) : 0;
  }

  function derivePoolSplit(bundle, metric) {
    const qp = bundle.quota_and_pools || {};
    const pools = qp.pools || {};
    const gPool = pools.google || {}, pPool = pools.claude || {};
    const models = Array.isArray(bundle.model_usage_vs_target) ? bundle.model_usage_vs_target : [];
    const computed = (V9.SparkBars && V9.SparkBars.computeModelRows && models.length)
      ? V9.SparkBars.computeModelRows(models, metric || "steps", bundle.model_series) : null;
    let gPct = 0, pPct = 0, gTgt = 0, pTgt = 0, g24 = null, p24 = null, has24 = false;
    if (computed && computed.length) {
      let gAct = 0, pAct = 0, gL = 0, pL = 0, anyL = false;
      computed.forEach((r) => {
        const g = isGoogle(r.m);
        if (g) { gAct += r.actualPct; gTgt += r.targetPct; } else { pAct += r.actualPct; pTgt += r.targetPct; }
        if (r.last24hPct != null) { anyL = true; if (g) gL += r.last24hPct; else pL += r.last24hPct; }
      });
      if ((gAct + pAct) > 0.01) { gPct = Number(((gAct / (gAct + pAct)) * 100).toFixed(1)); pPct = Number((100 - gPct).toFixed(1)); }
      has24 = models.some((m) => m.has_last_24h !== false);
      if (anyL && (gL + pL) > 0.01) { g24 = Number(((gL / (gL + pL)) * 100).toFixed(1)); p24 = Number((100 - g24).toFixed(1)); }
    } else if (gPool.call_share_pct != null || pPool.call_share_pct != null) {
      const gRaw = Number(gPool.call_share_pct || 0), pRaw = Number(pPool.call_share_pct || 0);
      if ((gRaw + pRaw) > 0.01) { gPct = Number(((gRaw / (gRaw + pRaw)) * 100).toFixed(1)); pPct = Number((100 - gPct).toFixed(1)); }
    }
    const tts = qp.tier_target_split;
    if ((gTgt + pTgt) < 0.5 && tts && Number.isFinite(Number(tts.google_target_pct))) {
      gTgt = clampPct(Number(tts.google_target_pct));
      pTgt = clampPct(Number(tts.partner_target_pct != null ? tts.partner_target_pct : (100 - gTgt)));
    } else if ((gTgt + pTgt) < 0.5) {
      const is5x = String(qp.active_tier_profile || "").toLowerCase() === "ultra-5x";
      gTgt = is5x ? 75 : 90; pTgt = is5x ? 25 : 10;
    } else {
      gTgt = Number(((gTgt / (gTgt + pTgt)) * 100).toFixed(1)); pTgt = Number((100 - gTgt).toFixed(1));
    }
    return { gPct, pPct, gTgt, pTgt, targetLabel: fmtSplitPair(gTgt, pTgt), g24, p24, has24, isZero: (gPct + pPct) < 0.05 };
  }

  function renderRecentPoolSplit(bundle, metric) {
    const psr = bundle && bundle.pool_split_recent;
    if (!psr || psr.live !== true) return { html: "", tipPart: "" };
    const mKey = metric === "cost" ? "cost" : (metric === "tokens" ? "tokens" : "steps");
    const items = [["5h", "5h", psr["5h"]], ["7d", "7d", psr["7d"]]].map(([winKey, badge, winObj]) => {
      const slot = winObj && typeof winObj === "object" ? winObj[mKey] : null;
      const g = slot ? numOrNull(slot.google_pct) : null, p = slot ? numOrNull(slot.partner_pct) : null;
      if (g === null || p === null) return null;
      const splitTxt = `G ${fmtRecentPct(g)}% · P ${fmtRecentPct(p)}%`;
      return { tip: `${badge} ${splitTxt}`, html: `<span class="v9-split-recent-item" data-split-win="${winKey}"><span class="v9-split-win-lbl">${badge}</span> <span class="v9-split-win-val">${V9.escHtml(splitTxt)}</span></span>` };
    }).filter(Boolean);
    if (!items.length) return { html: "", tipPart: "" };
    return { html: `<div class="v9-split-recent" data-live="true">${items.map((x) => x.html).join("")}</div>`, tipPart: ` · ${items.map((x) => x.tip).join(" · ")}` };
  }

  function resolvePlanMeta(rawProf, tiers) {
    const pStr = String(rawProf || "ultra-20x").trim(), low = pStr.toLowerCase();
    const is20x = low.includes("20x"), is5x = !is20x && low.includes("5x");
    const isPro = !is20x && !is5x && low.includes("pro");
    const isPlus = !is20x && !is5x && !isPro && low.includes("plus");
    const planLabel = is20x ? "Ultra 20x" : (is5x ? "Ultra 5x" : (isPro ? "AI Pro 1x" : (isPlus ? "AI Plus" : (low.startsWith("ultra-") ? `Ultra ${pStr.slice(6)}` : (pStr || "Ultra 20x")))));
    let monthlyUsd = is5x ? 99.99 : (isPro ? 19.99 : (isPlus ? 4.99 : 199.99)), windowSubUsd = monthlyUsd, matchedTier = null;
    if (Array.isArray(tiers) && tiers.length) {
      matchedTier = tiers.find((t) => {
        const tid = String(t?.id || "").toLowerCase();
        return is5x ? tid.includes("5x") : (isPro ? tid.includes("pro") : (isPlus ? tid.includes("plus") : tid.includes("20x")));
      }) || tiers[tiers.length - 1];
      if (matchedTier) {
        const mUsd = numOrNull(matchedTier.monthly_usd), wUsd = numOrNull(matchedTier.window_cost_usd);
        if (mUsd !== null && mUsd > 0) monthlyUsd = mUsd;
        if (wUsd !== null && wUsd > 0) windowSubUsd = wUsd;
      }
    }
    return { planLabel, monthlyUsd, windowSubUsd, matchedTier };
  }

  function formatShortPlanName(planLabel) {
    const s = String(planLabel || "").trim();
    if (!s || /\bultra\b/i.test(s)) return "Ultra";
    if (/\bpro\b/i.test(s)) return "Pro";
    if (/\bplus\b/i.test(s)) return "Plus";
    return s.replace(/\s*\([^)]*\)\s*/g, " ").replace(/\s+\d+x\b/i, "").trim() || s;
  }

  function formatValueHeaderPill(v) {
    const shortPlan = formatShortPlanName(v && v.planLabel);
    let mult = numOrNull(v && v.mult);
    if (mult === null && v && typeof v.badgeText === "string") mult = numOrNull(v.badgeText.replace(/x$/i, "").trim());
    const r = (mult !== null && mult > 0) ? Number(mult.toFixed(1)) : 0;
    return r > 0 ? `${Number.isInteger(r) ? String(r) : r.toFixed(1)}x ${shortPlan}` : shortPlan;
  }

  function formatPoolSplitFooter(psr, metricKey, activeModel, count429) {
    let main = activeModel;
    if (psr && psr.live !== false && psr["7d"] && typeof psr["7d"] === "object") {
      const slot = psr["7d"][metricKey] || (psr["7d"].google_pct != null ? psr["7d"] : null);
      const gRaw = slot ? numOrNull(slot.google_pct) : null, pRaw = slot ? numOrNull(slot.partner_pct) : null;
      if (gRaw !== null && pRaw !== null && (gRaw + pRaw) > 0.05) {
        const g7 = Number(((gRaw / (gRaw + pRaw)) * 100).toFixed(1));
        main = `7d: ${fmtRecentPct(g7)}%G / ${fmtRecentPct(Number((100 - g7).toFixed(1)))}%P`;
      }
    }
    return { main, subtext: `${main} · 429s: ${count429}` };
  }

  function computeCachedPct(k) {
    if (!k || typeof k !== "object") return null;
    const explicit = numOrNull(k.cached_pct) ?? numOrNull(k.cache_hit_pct);
    if (explicit !== null) return Math.round(clampPct(explicit));
    const cIn = numOrNull(k.cached_input_tokens ?? k.cached_tokens), uIn = numOrNull(k.uncached_input_tokens ?? k.uncached_tokens), out = numOrNull(k.output_tokens);
    if (cIn === null && uIn === null && out === null) return null;
    const tot = Math.max(0, Number(cIn || 0)) + Math.max(0, Number(uIn || 0)) + Math.max(0, Number(out || 0));
    return tot > 0 ? Math.round((Math.max(0, Number(cIn || 0)) / tot) * 100) : 0;
  }

  function buildModelFromBoot(bootDoc) {
    const doc = bootDoc && typeof bootDoc === "object" ? bootDoc : {};
    const ks = doc.kpis_summary || {}, qs = doc.quota_summary || {}, es = doc.error_summary || {};
    const steps = Math.max(0, Number(ks.window_steps || 0)), tools = numOrNull(ks.window_tools ?? ks.window_tool_calls);
    const activeDays = Math.max(0, Number(ks.active_days || 0)), tokens = Math.max(0, Number(ks.window_tokens || 0));
    const sessions = Math.max(0, Number(ks.total_conversations || 0)), cachedPct = computeCachedPct(ks);
    const usd = Math.max(0, Number(ks.window_cost_usd || 0));
    const rawProf = String(qs.active_tier_profile || doc.active_tier_profile || "ultra-20x");
    const subMeta = ks.subscription_multiplier && typeof ks.subscription_multiplier === "object" ? ks.subscription_multiplier : null;
    const plan = resolvePlanMeta(rawProf, doc.subscription_tiers);
    if (subMeta) {
      if (subMeta.plan_label) {
        const lbl = String(subMeta.plan_label).trim();
        plan.planLabel = lbl.toLowerCase() === "pro" ? "AI Pro 1x" : lbl;
      }
      const subMo = numOrNull(subMeta.plan_monthly_usd);
      if (subMo !== null && subMo > 0) plan.monthlyUsd = subMo;
    }
    const mult = subMeta && numOrNull(subMeta.multiplier_x) !== null ? Number(subMeta.multiplier_x) : (plan.windowSubUsd > 0 ? usd / plan.windowSubUsd : 0);
    const psObj = ks.pool_split && typeof ks.pool_split === "object" ? ks.pool_split : qs;
    const targetG = clampPct(numOrNull(psObj.target_google_pct ?? qs.target_google_pct) ?? (rawProf.toLowerCase().includes("5x") ? 75 : 90));
    const gRaw = numOrNull(psObj.google_pct ?? qs.google_pct), pRaw = numOrNull(psObj.partner_pct ?? qs.partner_pct);
    const hasSplit = gRaw !== null && pRaw !== null && (gRaw + pRaw) > 0.05;
    const gPct = hasSplit ? Number(((gRaw / (gRaw + pRaw)) * 100).toFixed(1)) : null;
    const pPct = hasSplit ? Number((100 - gPct).toFixed(1)) : null;
    const count429 = Math.max(0, Number(qs.total_429_count ?? es.rate_limit_429 ?? 0));
    const activeModel = shortModelName(doc.active_model);
    const psFoot = formatPoolSplitFooter(doc.pool_split_recent, "steps", activeModel, count429);
    return {
      isBoot: true, metric: "steps",
      steps: {
        value: steps, tools, activeDays, state: steps > 0 ? "nominal" : "idle",
        subtext: tools !== null ? `${V9.fmtNum(tools)} tools · ${activeDays}d active` : (activeDays > 0 ? `${activeDays}d active · Boot summary` : "Boot summary"),
      },
      tokens: {
        value: tokens, cachedPct, sessions, state: tokens > 0 ? "nominal" : "idle",
        subtext: cachedPct !== null ? `${cachedPct}% cached · ${sessions} sessions` : (sessions > 0 ? `${sessions} sessions · Boot summary` : "Boot summary"),
      },
      value: {
        usd, mult, planLabel: plan.planLabel, monthlyUsd: plan.monthlyUsd, state: usd > 0 ? "nominal" : "idle",
        badgeText: `${mult.toFixed(1)}x`, headPillText: formatValueHeaderPill({ planLabel: plan.planLabel, mult }),
        subtext: `${fmtMonthlyUsd(plan.monthlyUsd)}/mo plan vs API`,
      },
      poolSplit: {
        targetLabel: fmtSplitPair(targetG, 100 - targetG), targetGooglePct: targetG, gPct, pPct, hasSplit,
        activeModel, profile: plan.planLabel, count429, state: count429 > 0 ? "warn" : "nominal",
        mainText: hasSplit ? `G ${fmtRecentPct(gPct)}% · P ${fmtRecentPct(pPct)}%` : "G --% · P --%",
        footMain: psFoot.main, subtext: psFoot.subtext,
      },
    };
  }

  function buildModelFromBundle(bundle, metric) {
    const b = bundle && typeof bundle === "object" ? bundle : {};
    const mKey = metric === "cost" ? "cost" : (metric === "tokens" ? "tokens" : "steps");
    const k = b.kpis || b.summary || {}, cl = b.cost_ledger || {}, bc = b.billing_comparison || {}, qp = b.quota_and_pools || {};
    const steps = Math.max(0, Number(k.window_steps ?? k.period_steps ?? 0));
    const tools = Math.max(0, Number(k.window_tool_calls ?? k.period_tool_calls ?? 0));
    const activeDays = Math.max(0, Number(k.active_days ?? (b.period && b.period.active_days) ?? 0));
    const tokens = Math.max(0, Number(k.window_tokens || 0)), sessions = Math.max(0, Number(k.total_conversations || 0));
    const cachedPct = computeCachedPct(k) ?? 0;
    const usd = Math.max(0, numOrNull(k.window_cost_usd) ?? numOrNull(cl.window_cost_usd) ?? numOrNull(cl.historical_usd) ?? numOrNull(bc.historical_usd) ?? numOrNull(bc.promo_usd) ?? 0);
    const rawProf = String(qp.active_tier_profile || qp.active_profile || cl.active_profile || bc.active_profile || "ultra-20x");
    const plan = resolvePlanMeta(rawProf, bc.tiers || cl.tiers);
    const clMo = numOrNull(cl.monthly_usd ?? cl.monthly_plan_usd);
    if (clMo !== null && clMo > 0) plan.monthlyUsd = clMo;
    const tierMult = plan.matchedTier ? numOrNull(plan.matchedTier.value_multiplier) : null;
    const mult = (tierMult !== null && tierMult > 0 && Math.abs(usd - Number(bc.historical_usd ?? usd)) < 0.05)
      ? tierMult : (plan.windowSubUsd > 0 ? usd / plan.windowSubUsd : 0);
    let sp = derivePoolSplit(b, mKey);
    if (sp.isZero && b.pool_split_recent) {
      const slot = (b.pool_split_recent["7d"] && b.pool_split_recent["7d"][mKey]) || (b.pool_split_recent["5h"] && b.pool_split_recent["5h"][mKey]);
      if (slot && numOrNull(slot.google_pct) !== null && numOrNull(slot.partner_pct) !== null) {
        const g = clampPct(slot.google_pct), p = clampPct(slot.partner_pct);
        if ((g + p) > 0.05) sp = Object.assign({}, sp, { gPct: Number(((g / (g + p)) * 100).toFixed(1)), pPct: Number((100 - ((g / (g + p)) * 100)).toFixed(1)), isZero: false });
      }
    }
    const gPool = (qp.pools && qp.pools.google) || {}, pPool = (qp.pools && qp.pools.claude) || {};
    const pool429 = Number(gPool.total_429_count || 0) + Number(pPool.total_429_count || 0);
    const errCats = Array.isArray(b.error_summary && b.error_summary.by_category) ? b.error_summary.by_category : [];
    const err429 = Number((errCats.find((c) => c && c.key === "rate_limit_429") || {}).count || 0);
    const count429 = Math.max(0, pool429 > 0 ? pool429 : err429);
    const activeModel = shortModelName(qp.active_mainchat_model);
    const isCd = gPool.status === "COOLDOWN_429" || pPool.status === "COOLDOWN_429";
    const psFoot = formatPoolSplitFooter(b.pool_split_recent, mKey, activeModel, count429);
    return {
      isBoot: false, metric: mKey,
      steps: { value: steps, tools, activeDays, subtext: `${V9.fmtNum(tools)} tools · ${activeDays}d active`, state: steps > 0 ? "nominal" : "idle" },
      tokens: { value: tokens, cachedPct, sessions, subtext: `${cachedPct}% cached · ${sessions} sessions`, state: tokens > 0 ? "nominal" : "idle" },
      value: {
        usd, mult, planLabel: plan.planLabel, monthlyUsd: plan.monthlyUsd, badgeText: `${mult.toFixed(1)}x`,
        headPillText: formatValueHeaderPill({ planLabel: plan.planLabel, mult }),
        subtext: `${fmtMonthlyUsd(plan.monthlyUsd)}/mo plan vs API`, state: usd > 0 ? "nominal" : "idle",
      },
      poolSplit: {
        targetLabel: sp.targetLabel, targetGooglePct: sp.gTgt, gPct: sp.gPct, pPct: sp.pPct, hasSplit: !sp.isZero,
        activeModel, profile: plan.planLabel, count429, state: (isCd || count429 > 0) ? "warn" : "nominal",
        mainText: !sp.isZero ? `G ${fmtRecentPct(sp.gPct)}% · P ${fmtRecentPct(sp.pPct)}%` : "G --% · P --%",
        footMain: psFoot.main, subtext: psFoot.subtext,
      },
    };
  }

  function renderSplitBarHtml(ps) {
    let fills = "";
    if (ps.hasSplit) {
      if (ps.gPct > 0.01 && ps.pPct > 0.01) {
        fills = `<span class="v9-split-bar-g" style="flex:${ps.gPct.toFixed(2)} 1 0;min-inline-size:3px"></span><span class="v9-split-bar-p" style="flex:${ps.pPct.toFixed(2)} 1 0;min-inline-size:3px"></span>`;
      } else if (ps.gPct > 0.01) {
        fills = `<span class="v9-split-bar-g is-solo" style="inline-size:${ps.gPct.toFixed(2)}%"></span>`;
      } else {
        fills = `<span class="v9-split-bar-p is-solo" style="inline-size:${ps.pPct.toFixed(2)}%"></span>`;
      }
    }
    const lbl = `Pool Split ${ps.mainText} · Target ${ps.targetLabel}`;
    return `<div class="v9-split-bar-wrap" role="img" aria-label="${V9.escHtml(lbl)}"><div class="v9-split-bar-track">${fills}<span class="v9-split-target-pin" style="inset-inline-start:${clampPct(ps.targetGooglePct).toFixed(1)}%" title="Target ${V9.escHtml(ps.targetLabel)}"></span></div></div>`;
  }

  function renderFourTileStrip(grid, summaryModel) {
    if (!grid || !summaryModel) return;
    if (grid.classList) { grid.classList.remove("is-two-up"); grid.classList.add("v9-kpi-four-up"); }
    const s = summaryModel.steps, t = summaryModel.tokens, v = summaryModel.value, ps = summaryModel.poolSplit, m = summaryModel.metric;
    const valuePill = (v && v.headPillText) || formatValueHeaderPill(v);
    const valueTip = `${(v && v.planLabel) || "Ultra"}${v && v.mult > 0 ? ` · ${v.badgeText || `${v.mult.toFixed(1)}x`} API value` : ""}`;
    const splitMain = ps.hasSplit
      ? `<span class="is-g">G ${V9.escHtml(fmtRecentPct(ps.gPct))}%</span> <span class="v9-kpi-dot">·</span> <span class="is-p">P ${V9.escHtml(fmtRecentPct(ps.pPct))}%</span>`
      : V9.escHtml(ps.mainText);
    const footIdx = !ps.footMain && typeof ps.subtext === "string" ? ps.subtext.lastIndexOf(" · 429s:") : -1;
    const psFootMain = ps.footMain || (footIdx >= 0 ? ps.subtext.slice(0, footIdx) : ps.subtext);
    const psFootTail = ps.footMain ? `· 429s: ${ps.count429 ?? 0}` : (footIdx >= 0 ? ps.subtext.slice(footIdx + 1) : "");
    const psFootHtml = psFootTail
      ? `<span class="v9-kpi-foot-main" style="flex:0 1 auto">${V9.escHtml(psFootMain)}</span><span class="v9-kpi-foot-429" style="flex:0 0 auto;padding-inline-start:0.25em">${V9.escHtml(psFootTail)}</span>`
      : `<span>${V9.escHtml(psFootMain)}</span>`;
    grid.innerHTML = [
      `<div class="va-kpi-gauge-card v9-kpi-card" data-tile="steps" data-state="${V9.escHtml(s.state)}" data-active-metric="${m === "steps"}"><div class="va-kpi-gauge-head"><span class="va-kpi-gauge-label">Steps and Tools</span></div><div class="va-kpi-gauge-val">${V9.fmtNum(s.value)} steps</div><div class="va-kpi-gauge-stats v9-kpi-foot"><span>${V9.escHtml(s.subtext)}</span></div></div>`,
      `<div class="va-kpi-gauge-card v9-kpi-card" data-tile="tokens" data-state="${V9.escHtml(t.state)}" data-active-metric="${m === "tokens"}"><div class="va-kpi-gauge-head"><span class="va-kpi-gauge-label">Tokens and Cache</span></div><div class="va-kpi-gauge-val">${V9.escHtml(fmtTok(t.value))}</div><div class="va-kpi-gauge-stats v9-kpi-foot"><span>${V9.escHtml(t.subtext)}</span></div></div>`,
      `<div class="va-kpi-gauge-card v9-kpi-card" data-tile="value" data-state="${V9.escHtml(v.state)}" data-active-metric="${m === "cost"}"><div class="va-kpi-gauge-head"><span class="va-kpi-gauge-label"><span class="v9-kpi-lbl-full">Estimated API Value</span><span class="v9-kpi-lbl-short" aria-hidden="true">Est. API Value</span></span><span class="va-meta-inline v9-mono-num v9-kpi-head-pill" data-mult-ok="${v.mult >= 1 ? "true" : "false"}" title="${V9.escHtml(valueTip)}">${V9.escHtml(valuePill)}</span></div><div class="va-kpi-gauge-val">${V9.fmtUsd(v.usd)}</div><div class="va-kpi-gauge-stats v9-kpi-foot"><span>${V9.escHtml(v.subtext)}</span></div></div>`,
      `<div class="va-kpi-gauge-card v9-kpi-card" data-tile="pool_split" data-state="${V9.escHtml(ps.state)}" title="${V9.escHtml(`${ps.mainText} · Target ${ps.targetLabel} · ${ps.subtext}`)}"><div class="va-kpi-gauge-head"><span class="va-kpi-gauge-label">Pool Split</span><span class="va-meta-inline v9-mono-num v9-kpi-head-pill"><span class="v9-kpi-target-word">Target </span>${V9.escHtml(ps.targetLabel)}</span></div><div class="va-kpi-gauge-val v9-kpi-split-val">${splitMain}</div>${renderSplitBarHtml(ps)}<div class="va-kpi-gauge-stats v9-kpi-foot">${psFootHtml}</div></div>`,
    ].join("");
  }

  function renderBootSummary(bootDoc, metric) {
    const grid = typeof document !== "undefined" ? document.getElementById("v9KpiGrid") : null;
    if (!grid || !bootDoc) return;
    const model = buildModelFromBoot(bootDoc);
    if (metric) model.metric = metric;
    renderFourTileStrip(grid, model);
  }

  function renderFourTileSummaryStrip(bundle, metric) {
    const grid = typeof document !== "undefined" ? document.getElementById("v9KpiGrid") : null;
    if (!grid || !bundle) return;
    renderFourTileStrip(grid, buildModelFromBundle(bundle, metric));
  }

  function renderPoolSplitCard(bundle, metric) {
    const qp = bundle.quota_and_pools || {}, sp = derivePoolSplit(bundle, metric);
    const tier = String(qp.active_tier_profile || "ultra-20x"), mainShort = shortModelName(qp.active_mainchat_model);
    const tierHtml = tier.startsWith("ultra-") ? `Ultra ${V9.escHtml(tier.slice(6))}` : V9.escHtml(tier);
    const recent = renderRecentPoolSplit(bundle, metric), mLbl = metric === "cost" ? "$ Cost" : (metric === "tokens" ? "Tokens" : "Steps");
    const tip = `${mLbl} Pool Split: ${sp.gPct.toFixed(1)}% Gemini / ${sp.pPct.toFixed(1)}% Partner · Target ${sp.targetLabel} (${tier})${recent.tipPart}`;
    let fillsHtml = "";
    if (!sp.isZero) {
      if (sp.gPct > 0.01 && sp.pPct > 0.01) fillsHtml = `<span class="v9-split-fill-g" style="flex:${sp.gPct.toFixed(2)} 1 0;min-inline-size:3px"></span><span class="v9-split-fill-p" style="flex:${sp.pPct.toFixed(2)} 1 0;min-inline-size:3px"></span>`;
      else if (sp.gPct > 0.01) fillsHtml = `<span class="v9-split-fill-g" style="inline-size:${sp.gPct.toFixed(2)}%"></span>`;
      else fillsHtml = `<span class="v9-split-fill-p" style="inline-size:${sp.pPct.toFixed(2)}%"></span>`;
    }
    return `<div class="va-kpi-gauge-card" data-state="nominal" title="${V9.escHtml(tip)}"><div class="va-kpi-gauge-head"><span class="va-kpi-gauge-label">Pool Split</span><span class="va-meta-inline v9-mono-num">Target ${V9.escHtml(sp.targetLabel)}</span></div><div class="v9-split-hero"><span class="v9-split-side is-gemini"><strong class="v9-split-pct">${sp.gPct.toFixed(1)}%</strong> <span class="v9-split-lbl">Gemini</span></span><span class="v9-split-side is-partner"><strong class="v9-split-pct">${sp.pPct.toFixed(1)}%</strong> <span class="v9-split-lbl">Partner</span></span></div><div class="v9-split-bar-wrap" role="img" aria-label="${V9.escHtml(tip)}"><div class="v9-split-track">${fillsHtml}</div><span class="v9-split-guide" style="inset-inline-start:${sp.gTgt.toFixed(1)}%"></span></div>${recent.html}<div class="va-kpi-gauge-stats v9-kpi-foot"><span>Active in IDE: ${V9.escHtml(mainShort)} · Plan: ${tierHtml}</span></div></div>`;
  }

  function renderTetherTrackHtml(winKind, rem, bucket) {
    const hasQuotaVal = Boolean(bucket && (numOrNull(bucket.remaining_pct) !== null || numOrNull(bucket.used_pct) !== null));
    if (!hasQuotaVal) return { html: "", hasDelta: false, prevPct: null };
    const rawPrev = numOrNull(bucket.previous_remaining_pct), prevPct = rawPrev !== null ? clampPct(rawPrev) : null;
    const hasDelta = prevPct !== null && Math.abs(prevPct - rem) >= 0.1;
    const caretSvg = winKind === "wk" ? TETHER_CARET_HOLLOW_SVG : TETHER_CARET_FILLED_SVG, currPos = clampCaretPct(rem);
    let lineHtml = "", prevHtml = "";
    if (hasDelta) {
      const prevPos = clampCaretPct(prevPct), leftPct = Math.min(prevPos, currPos), widthPct = Math.abs(currPos - prevPos);
      lineHtml = `<span class="v9-tether-line" style="inset-inline-start:${leftPct.toFixed(1)}%;width:${widthPct.toFixed(1)}%"></span>`;
      prevHtml = `<span class="v9-tether-caret" data-caret="prev" style="inset-inline-start:${prevPos.toFixed(1)}%">${caretSvg}</span>`;
    }
    return { html: `${lineHtml}${prevHtml}<span class="v9-tether-caret" data-caret="curr" style="inset-inline-start:${currPos.toFixed(1)}%">${caretSvg}</span>`, hasDelta, prevPct };
  }

  function renderQuotaWindowRow({ fullPrefix, shortPrefix, fullName, bucket, defaultWinSec, burn, isCooldown, winType, omitTether }) {
    const exp = isExpiredResetBucket(bucket), rem = exp ? 100 : resolveRemainingPct(bucket), hasReset = !exp && Boolean(bucket && bucket.has_active_reset);
    const standby = (exp || (!hasReset && rem >= 99.95)) && !isCooldown, level = classifyRemainingLevel(rem, isCooldown);
    const rst = formatCompactReset(bucket), winKind = resolveWindowKind(bucket, defaultWinSec, shortPrefix, fullPrefix, winType);
    const tether = omitTether ? { html: "", hasDelta: false, prevPct: null } : renderTetherTrackHtml(winKind, rem, (exp || standby) ? { ...bucket, previous_remaining_pct: null } : bucket);
    const elapsedPct = exp ? 0 : numOrNull(bucket && bucket.elapsed_pct), guidePct = elapsedPct !== null ? clampPct(100 - elapsedPct) : null;
    const showGuide = !omitTether && guidePct !== null && (!standby || elapsedPct > 0);
    const guideHtml = showGuide ? `<span class="v9-qr-guide" style="inset-inline-start:${guidePct.toFixed(1)}%" aria-hidden="true"></span>` : "";
    const burnTxt = burn && Number(burn.steps || 0) > 0 ? ` · Burn: ${V9.fmtNum(burn.steps)}s · ${V9.fmtUsd(burn.cost_usd || 0)}` : "";
    const reason = standby ? "100%" : (hasReset ? `Resets in ${rst.short}${rst.clock ? ` (${rst.clock})` : ""}` : (isCooldown ? "Cooldown active" : "Active window"));
    const tip = `${fullName}: ${rem.toFixed(1)}% remaining (${(100 - rem).toFixed(1)}% used) · ${reason}${burnTxt}`;
    const deltaNote = tether.hasDelta ? ` · ${tether.prevPct.toFixed(1)}% -> ${rem.toFixed(1)}%` : "";
    const wrapTip = showGuide ? `Quota guide: ${guidePct.toFixed(1)}% target remaining (${elapsedPct.toFixed(1)}% elapsed)${deltaNote}` : `Quota guide: ${rem.toFixed(1)}% remaining${deltaNote}`;
    const prefixHtml = `<span class="v9-qr-prefix-full">${V9.escHtml(fullPrefix)}</span><span class="v9-qr-prefix-short">${V9.escHtml(shortPrefix)}</span>`;
    const lblHtml = standby ? `<strong>${prefixHtml}</strong>` : `<strong>${prefixHtml}</strong> · ${V9.escHtml(fmtRemText(rem))}% left`;
    const rstHtml = standby ? "100%" : (!hasReset && isCooldown ? "Cooldown" : (hasReset && rst.short !== "Active" && rst.short !== "100%" ? `<span class="v9-qr-rst-pfx">resets in </span>${V9.escHtml(rst.short)}` : "Active"));
    const wrapCls = omitTether ? "v9-qr-prog-wrap is-clean" : "v9-qr-prog-wrap";
    const tetherHtml = omitTether ? "" : `<div class="v9-tether-track" data-window="${winKind}" aria-hidden="true">${tether.html}</div>`;
    return `<div class="v9-qr-row" title="${V9.escHtml(tip)}"><div class="v9-qr-lbl-row"><span class="v9-qr-lbl">${lblHtml}</span><span class="v9-qr-rst">${rstHtml}</span></div><div class="${wrapCls}" data-window="${winKind}" title="${V9.escHtml(wrapTip)}">${tetherHtml}<progress class="v9-qr-prog" data-level="${level}" value="${rem.toFixed(1)}" max="100" aria-label="${V9.escHtml(tip)}"></progress>${guideHtml}</div></div>`;
  }

  function resolvePoolKeyFromToken(raw) {
    if (raw && typeof raw === "object") {
      if (raw.active === false || raw.is_active === false) return null;
      return resolvePoolKeyFromToken(raw.pool_key || raw.pool || raw.id || raw.key || raw.name || raw.model_key || raw.label || raw.short_label);
    }
    const s = String(raw || "").toLowerCase();
    if (!s) return null;
    if (s.includes("claude") || s.includes("partner") || s.includes("opus") || s.includes("sonnet") || s.includes("gpt") || s.includes("anthropic")) return "claude";
    if (s.includes("google") || s.includes("gemini") || s.includes("carbon") || s.includes("neon") || s.includes("argon") || s.includes("hydrogen") || s.includes("flash")) return "google";
    return null;
  }

  function resolveActivePools(bundle) {
    const b = bundle && typeof bundle === "object" ? bundle : {};
    const qp = b.quota_and_pools || {}, pools = qp.pools || {}, lq = qp.live_quota || {};
    const ra = b.run_advisor && typeof b.run_advisor === "object" ? b.run_advisor : {};
    const set = new Set();
    const addToken = (raw) => { const k = resolvePoolKeyFromToken(raw); if (k) set.add(k); };
    const rawList = qp.activePools ?? qp.active_pools ?? b.activePools ?? b.active_pools;
    if (Array.isArray(rawList)) rawList.forEach(addToken);
    else if (rawList && typeof rawList === "object") Object.entries(rawList).forEach(([k, on]) => { if (on) addToken(k); });
    else if (typeof rawList === "string") addToken(rawList);
    [qp.active_pool, qp.recommended_pool, b.active_pool, b.recommended_pool, lq.active_pool, lq.recommended_pool,
      ra.active_pool, ra.recommended_pool, ra.recommended_setup && ra.recommended_setup.pool, qp.active_mainchat_model].forEach(addToken);
    [["google", pools.google], ["claude", pools.claude]].forEach(([pk, po]) => {
      if (po && typeof po === "object" && (po.active === true || po.is_active === true || po.recommended === true || po.is_recommended === true)) set.add(pk);
    });
    const activePools = Array.from(set);
    const isInactive = (pk) => Boolean(pools[pk] && typeof pools[pk] === "object" && (pools[pk].active === false || pools[pk].is_active === false));
    return { activePools, inspectPools: activePools.length ? activePools : ["google", "claude"].filter((pk) => !isInactive(pk)) };
  }

  function isActivePool(bundle, poolKey) {
    const pk = resolvePoolKeyFromToken(poolKey);
    return pk ? resolveActivePools(bundle).inspectPools.includes(pk) : false;
  }

  function computeOverallQuotaStatus(bundle) {
    const qp = (bundle && bundle.quota_and_pools) || {}, pools = qp.pools || {}, gPool = pools.google || {}, pPool = pools.claude || {}, lq = qp.live_quota || {};
    const stateCode = String(lq.state || (lq.ls_alive ? "LIVE" : "IDE_OFFLINE"));
    const ageFmt = (V9.Analytics && V9.Analytics.formatSnapshotAge) ? V9.Analytics.formatSnapshotAge(lq.snapshot_age_seconds) : "";
    const ageShort = (ageFmt && ageFmt !== "live" && ageFmt !== "offline") ? ageFmt.replace(" ago", "") : "";
    const hasBucket = (b) => Boolean(b && (b.remaining_pct != null || b.used_pct != null));
    const hasG = hasBucket(gPool.bucket_5h) || hasBucket(gPool.bucket_weekly);
    const g5 = gPool.bucket_5h || { remaining_pct: 100, used_pct: 0, has_active_reset: false }, gw = gPool.bucket_weekly || { remaining_pct: 100, used_pct: 0, has_active_reset: false };
    const p5 = pPool.bucket_5h || { remaining_pct: 100, used_pct: 0, has_active_reset: false }, pw = pPool.bucket_weekly || { remaining_pct: 100, used_pct: 0, has_active_reset: false };
    const { activePools, inspectPools } = resolveActivePools(bundle);
    const poolMap = { google: gPool, claude: pPool };
    const hasPoolBucketBelow = (pk, threshold) => {
      const po = poolMap[pk];
      return Boolean(po && typeof po === "object" && [po.bucket_5h, po.bucket_weekly].some((b) => {
        const curRem = resolveActualRemainingPct(b);
        return curRem !== null && curRem < threshold;
      }));
    };
    const isNear = inspectPools.some((pk) => hasPoolBucketBelow(pk, 20));
    const isLow = !isNear && inspectPools.some((pk) => hasPoolBucketBelow(pk, 25));
    const isDemo = Boolean(V9.state && V9.state.demoMode), isStale = !isDemo && stateCode === "STALE", isOff = !isDemo && (stateCode === "IDE_OFFLINE" || lq.ls_alive === false);
    let pillHtml = isDemo ? "DEMO" : "OK", pillAria = isDemo ? "Demo snapshot preview" : "", pillState = isDemo ? "demo" : "nominal", pillCls = isDemo ? "v9-qr-pill is-demo" : "v9-qr-pill is-ok", cardState = "nominal";
    if (!isDemo && (!hasG || (isOff && !lq.is_fresh))) {
      pillAria = ageShort ? `IDE OFFLINE · ${ageShort}` : "IDE OFFLINE";
      pillHtml = ageShort ? `<span class="v9-off-pfx">IDE </span>OFFLINE · ${V9.escHtml(ageShort)}` : `<span class="v9-off-pfx">IDE </span>OFFLINE`;
      pillState = "muted"; pillCls = "v9-qr-pill";
    } else if (isStale) {
      pillHtml = ageShort ? `STALE · ${V9.escHtml(ageShort)}` : "STALE"; pillState = "warn"; pillCls = "v9-qr-pill"; cardState = "warn";
    } else if (isNear) {
      pillHtml = "NEAR LIMIT"; pillState = "fault"; pillCls = "v9-qr-pill"; cardState = "warn";
    } else if (isLow) {
      pillHtml = "LOW LEFT"; pillState = "warn"; pillCls = "v9-qr-pill"; cardState = "warn";
    }
    return { hasG, gPool, pPool, g5, gw, p5, pw, lq, activePools, isStale, isOff, isDimmed: Boolean(hasG && (isStale || (isOff && !lq.is_fresh))), pillHtml, pillAria, pillState, pillCls, cardState };
  }

  function renderQuotaResetsCard() { return ""; }

  V9.QuotaCards = {
    renderFourTileStrip, buildModelFromBoot, buildModelFromBundle, renderBootSummary, renderFourTileSummaryStrip,
    renderPoolSplitCard, renderQuotaResetsCard, renderQuotaWindowRow, renderRecentPoolSplit,
    computeOverallQuotaStatus, resolveActivePools, isActivePool, derivePoolSplit, resolveRemainingPct, resolveActualRemainingPct, classifyRemainingLevel,
    formatCompactReset, computeClockPct, isExpiredResetBucket, numOrNull, clampCaretPct, resolveWindowKind, fmtRemText, shortModelName,
  };
})();
