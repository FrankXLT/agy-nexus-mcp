/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 -- 4-Tile KPI Strip, Scoped Project KPIs, Pool Split & Quota Helpers */
(() => {
  const V9 = (window.AgyV9 = window.AgyV9 || {});
  const TETHER_CARET_FILLED_SVG = '<svg width="8" height="6" viewBox="0 0 8 6" aria-hidden="true"><polygon points="1,1 7,1 4,5" fill="currentColor"/></svg>';
  const TETHER_CARET_HOLLOW_SVG = '<svg width="8" height="6" viewBox="0 0 8 6" aria-hidden="true"><polygon points="1,1 7,1 4,5" fill="var(--bg-surface, var(--bg-card))" stroke="currentColor" stroke-width="1.3" stroke-linejoin="round"/></svg>';
  const MODEL_SHORT_MAP = { carbon: "Carbon 4", neon: "Neon 4", argon: "Argon 4", hydrogen: "Hydrogen 4", flash_3_8: "Flash 3.8", claude_opus_5_5: "Opus 5.5", claude_sonnet_5_5: "Sonnet 5.5", gpt_oss_120b: "GPT-OSS 120B" };
  const MODEL_FULL_MAP = { carbon: "Gemini 4 Carbon", neon: "Gemini 4 Neon", argon: "Gemini 4 Argon", hydrogen: "Gemini 4 Hydrogen", flash_3_8: "Gemini 3.8 Flash", claude_opus_5_5: "Claude Opus 5.5", claude_sonnet_5_5: "Claude Sonnet 5.5", gpt_oss_120b: "GPT-OSS 120B" };
  const boundIdeEls = typeof WeakSet !== "undefined" ? new WeakSet() : null;
  let idePopoverOpen = false, lastIdeGrid = null, lastLaunchCardText = "";

  const normModelLabel = (label) => { const raw = String(label == null ? "" : label).trim(); return raw ? ((typeof window !== "undefined" ? window.AgyV9?.UiShared?.normalizeModelLabel?.(raw) : V9.UiShared?.normalizeModelLabel?.(raw)) || raw) : ""; };
  const numOrNull = (v) => (typeof v === "number" ? (Number.isFinite(v) ? v : null) : (typeof v === "string" && v.trim() !== "" && Number.isFinite(Number(v)) ? Number(v) : null));
  const clampPct = (v) => Math.max(0, Math.min(100, Number.isFinite(Number(v)) ? Number(v) : 0));
  const clampCaretPct = (v) => Math.max(2, Math.min(98, clampPct(v)));
  const fmtRemText = (remPct) => { const r = clampPct(remPct); return r > 0 && r < 10 ? r.toFixed(1).replace(/\.0$/, "") : String(Math.round(r)); };
  const fmtRecentPct = (v) => { const n = clampPct(v); return Math.abs(n - Math.round(n)) < 0.05 ? String(Math.round(n)) : n.toFixed(1); };
  const fmtSplitPair = (g, p) => `${fmtRecentPct(g)}/${fmtRecentPct(p)}`;
  const fmtUsd = (v) => (typeof V9.fmtUsd === "function" ? V9.fmtUsd(v) : `$${Number(v || 0).toFixed(2)}`);
  const isGoogle = (m) => { const pk = String(m?.pool_key || "").toLowerCase(); return pk ? pk === "google" : String(m?.pool || "").toLowerCase().includes("google"); };
  function fmtTok(val) {
    if (typeof V9.fmtTok === "function") return V9.fmtTok(val);
    const n = Number(val || 0);
    if (!Number.isFinite(n) || n === 0) return "0";
    if (Math.abs(n) >= 1e9) return `${(n / 1e9).toFixed(2).replace(/\.00$/, "")}B`;
    if (Math.abs(n) >= 1e6) return `${(n / 1e6).toFixed(1).replace(/\.0$/, "")}M`;
    return Math.abs(n) >= 1e3 ? `${(n / 1e3).toFixed(1).replace(/\.0$/, "")}K` : String(Math.round(n));
  }
  function resolveWindowKind(bucket, defaultWinSec, shortPrefix, fullPrefix, winType) {
    const raw = String(winType || (bucket && bucket.window) || shortPrefix || fullPrefix || "").toLowerCase();
    return (raw.includes("wk") || raw.includes("week") || raw.includes("7d")) ? "wk" : (raw.includes("5h") ? "5h" : (Number(defaultWinSec) >= 86400 ? "wk" : "5h"));
  }
  function isExpiredResetBucket(bucket, nowMs) {
    if (!bucket || typeof bucket !== "object" || bucket.standby === true || bucket.cycle_state === "STANDBY") return false;
    const rtRaw = bucket.reset_time ?? bucket.resetTime, rtMs = rtRaw ? Date.parse(String(rtRaw)) : (numOrNull(bucket.reset_epoch) !== null ? Number(bucket.reset_epoch) * 1000 : NaN);
    if (!Number.isFinite(rtMs) || (rtMs + 60000) > (nowMs ?? Date.now())) return false;
    const rem = numOrNull(bucket.remaining_pct) ?? (numOrNull(bucket.used_pct) !== null ? 100 - numOrNull(bucket.used_pct) : null);
    return Boolean(bucket.has_active_reset) || rem === null || rem < 99.95;
  }
  const resolveRemainingPct = (bucket) => { const actual = resolveActualRemainingPct(bucket); return actual !== null ? actual : 100; };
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
    return (isCooldown || (Number.isFinite(rem) && rem < 20)) ? "near" : ((Number.isFinite(rem) && rem < 25) ? "low" : "ok");
  }
  function shortModelName(mainObj) {
    if (mainObj && typeof mainObj === "object") {
      if (mainObj.short_label) return String(mainObj.short_label);
      if (mainObj.model_key && MODEL_SHORT_MAP[mainObj.model_key]) return MODEL_SHORT_MAP[mainObj.model_key];
      const lbl = normModelLabel(mainObj.label || "");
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
    const totMin = Math.max(1, Math.floor(diff / 60000)), totHr = Math.floor(totMin / 60), remMin = totMin % 60, days = Math.floor(totHr / 24), remHr = totHr % 24;
    const short = days >= 1 ? `${days}d ${remHr}h` : (totHr >= 1 ? `${totHr}h ${remMin}m` : `${totMin}m`);
    let clock = "";
    try {
      const dt = new Date(ms);
      if (typeof V9.fmtClock === "function") { const tm = String(V9.fmtClock(dt) || ""); clock = days >= 1 && tm ? `${new Intl.DateTimeFormat(undefined, { weekday: "short" }).format(dt)} ${tm}` : tm; }
      else clock = new Intl.DateTimeFormat(undefined, days >= 1 ? { weekday: "short", hour: "numeric", minute: "2-digit" } : { hour: "numeric", minute: "2-digit" }).format(dt);
    } catch (_err) { clock = ""; }
    return { short, clock };
  }
  function computeClockPct(bucket, defaultWinSec) {
    if (!bucket || typeof bucket !== "object" || !bucket.has_active_reset || isExpiredResetBucket(bucket)) return 0;
    const winSec = Math.max(1, Number(bucket.window_seconds || defaultWinSec)), rtMs = bucket.reset_time ? Date.parse(String(bucket.reset_time)) : NaN;
    if (Number.isFinite(rtMs)) return clampPct(Number((((winSec - Math.max(0, Math.min(winSec, (rtMs - Date.now()) / 1000))) / winSec) * 100).toFixed(1)));
    return bucket.elapsed_pct != null ? clampPct(bucket.elapsed_pct) : 0;
  }
  function derivePoolSplit(bundle, metric) {
    const qp = bundle.quota_and_pools || {}, pools = qp.pools || {}, gPool = pools.google || {}, pPool = pools.claude || {};
    const models = Array.isArray(bundle.model_usage_vs_target) ? bundle.model_usage_vs_target : [];
    const computed = V9.SparkBars?.computeModelRows && models.length ? V9.SparkBars.computeModelRows(models, metric || "steps", bundle.model_series) : null;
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
      gTgt = clampPct(Number(tts.google_target_pct)); pTgt = clampPct(Number(tts.partner_target_pct != null ? tts.partner_target_pct : (100 - gTgt)));
    } else if ((gTgt + pTgt) < 0.5) { const is5x = String(qp.active_tier_profile || "").toLowerCase() === "ultra-5x"; gTgt = is5x ? 75 : 90; pTgt = is5x ? 25 : 10; }
    else { gTgt = Number(((gTgt / (gTgt + pTgt)) * 100).toFixed(1)); pTgt = Number((100 - gTgt).toFixed(1)); }
    return { gPct, pPct, gTgt, pTgt, targetLabel: fmtSplitPair(gTgt, pTgt), g24, p24, has24, isZero: (gPct + pPct) < 0.05 };
  }
  function renderRecentPoolSplit(bundle, metric) {
    const psr = bundle && bundle.pool_split_recent;
    if (!psr || psr.live !== true) return { html: "", tipPart: "" };
    const mKey = metric === "cost" ? "cost" : (metric === "tokens" ? "tokens" : "steps");
    const items = [["5h", "5h", psr["5h"]], ["7d", "7d", psr["7d"]]].map(([winKey, badge, winObj]) => {
      const slot = winObj && typeof winObj === "object" ? winObj[mKey] : null, g = slot ? numOrNull(slot.google_pct) : null, p = slot ? numOrNull(slot.partner_pct) : null;
      if (g === null || p === null) return null;
      const splitTxt = `Gemini ${fmtRecentPct(g)}% \u00b7 Partner ${fmtRecentPct(p)}%`;
      return { tip: `${badge} ${splitTxt}`, html: `<span class="v9-split-recent-item" data-split-win="${winKey}"><span class="v9-split-win-lbl">${badge}</span> <span class="v9-split-win-val">${V9.escHtml(splitTxt)}</span></span>` };
    }).filter(Boolean);
    return items.length ? { html: `<div class="v9-split-recent" data-live="true">${items.map((x) => x.html).join("")}</div>`, tipPart: ` \u00b7 ${items.map((x) => x.tip).join(" \u00b7 ")}` } : { html: "", tipPart: "" };
  }
  function resolvePlanMeta(rawProf, tiers) {
    const pStr = String(rawProf || "ultra-20x").trim(), low = pStr.toLowerCase();
    const is20x = low.includes("20x"), is5x = !is20x && low.includes("5x"), isPro = !is20x && !is5x && low.includes("pro"), isPlus = !is20x && !is5x && !isPro && low.includes("plus");
    const planLabel = is20x ? "Ultra 20x" : (is5x ? "Ultra 5x" : (isPro ? "AI Pro 1x" : (isPlus ? "AI Plus" : (low.startsWith("ultra-") ? `Ultra ${pStr.slice(6)}` : (pStr || "Ultra 20x")))));
    let monthlyUsd = is5x ? 99.99 : (isPro ? 19.99 : (isPlus ? 4.99 : 199.99)), windowSubUsd = monthlyUsd, matchedTier = null;
    if (Array.isArray(tiers) && tiers.length) {
      matchedTier = tiers.find((t) => { const tid = String(t?.id || "").toLowerCase(); return is5x ? tid.includes("5x") : (isPro ? tid.includes("pro") : (isPlus ? tid.includes("plus") : tid.includes("20x"))); }) || tiers[tiers.length - 1];
      if (matchedTier) { const mUsd = numOrNull(matchedTier.monthly_usd), wUsd = numOrNull(matchedTier.window_cost_usd); if (mUsd !== null && mUsd > 0) monthlyUsd = mUsd; if (wUsd !== null && wUsd > 0) windowSubUsd = wUsd; }
    }
    return { planLabel, monthlyUsd, windowSubUsd, matchedTier };
  }
  function formatShortPlanName(planLabel) {
    const s = String(planLabel || "").trim();
    if (!s || /\bultra\b/i.test(s)) return "Ultra";
    return /\bpro\b/i.test(s) ? "Pro" : (/\bplus\b/i.test(s) ? "Plus" : (s.replace(/\s*\([^)]*\)\s*/g, " ").replace(/\s+\d+x\b/i, "").trim() || s));
  }
  function formatValueHeaderPill(v) {
    const shortPlan = formatShortPlanName(v && v.planLabel);
    let mult = numOrNull(v && v.mult);
    if (mult === null && v && typeof v.badgeText === "string") mult = numOrNull(v.badgeText.replace(/x$/i, "").trim());
    const r = (mult !== null && mult > 0) ? Number(mult.toFixed(1)) : 0;
    return r > 0 ? `${Number.isInteger(r) ? String(r) : r.toFixed(1)}x ${shortPlan}` : shortPlan;
  }
  let lastLaunchPrompt = "";
  const cleanLaunchStr = (val) => String(val || "").replace(/[\u{1F300}-\u{1FAFF}\u2600-\u27BF\uFE0F\u200D]/gu, "").replace(/\*\*|`/g, "").replace(/\s+/g, " ").trim();
  function resolvePlanOverride(bc) {
    const bm = V9.BillingMath, ovr = bm?.resolveBillingOverrides ? bm.resolveBillingOverrides(null, bc?.credits_purchased_usd) : null;
    if (ovr) return { planUsd: ovr.effectivePlanCostUsd ?? null, profile: ovr.activeProfile || "" };
    const raw = typeof V9.getBillingOverrides === "function" ? V9.getBillingOverrides() : null;
    const src = raw && typeof raw === "object" ? raw : {}, st = V9.state && typeof V9.state === "object" ? V9.state : null;
    const planUsd = numOrNull(src.effectivePlanCostUsd ?? src.effective_plan_cost_usd ?? st?.effectivePlanCostUsd);
    return { planUsd: planUsd !== null && planUsd >= 0 ? planUsd : null, profile: String(src.activeProfile ?? src.active_profile ?? st?.activeProfile ?? "").trim() };
  }
  function buildValueModel(usd, plan, ovrPlanUsd, monthsFactor, explicitMult, histUsd) {
    if (ovrPlanUsd !== null) { plan.monthlyUsd = ovrPlanUsd; plan.windowSubUsd = ovrPlanUsd * Math.max(1, monthsFactor || 1); }
    const useExp = ovrPlanUsd === null && explicitMult !== null && explicitMult > 0 && Math.abs(usd - Number(histUsd ?? usd)) < 0.05;
    const mult = useExp ? explicitMult : (plan.windowSubUsd > 0 ? usd / plan.windowSubUsd : 0), net = usd - plan.windowSubUsd;
    const subtext = usd > 0 && net >= 0 ? `Net Savings ${fmtUsd(net)} \u00b7 ${fmtUsd(plan.monthlyUsd)}/mo` : `${fmtUsd(plan.monthlyUsd)}/mo plan vs Retail`;
    return { usd, mult, planLabel: plan.planLabel, monthlyUsd: plan.monthlyUsd, state: usd > 0 ? "nominal" : "idle", badgeText: `${mult.toFixed(1)}x`, headPillText: formatValueHeaderPill({ planLabel: plan.planLabel, mult }), subtext };
  }

  function fmtCompactDuration(sec) {
    const s = Math.max(1, Math.ceil(Number(sec || 0)));
    if (s >= 3600) { const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60); return m > 0 ? `${h}h ${m}m` : `${h}h`; }
    return s >= 60 ? `${Math.ceil(s / 60)}m` : `${s}s`;
  }
  function parseTsMs(tsRaw) {
    const n = numOrNull(tsRaw);
    if (n !== null && n > 0) return n > 1e12 ? n : n * 1000;
    const ms = typeof tsRaw === "string" && tsRaw.trim() ? Date.parse(tsRaw.trim()) : NaN;
    return Number.isFinite(ms) && ms > 0 ? ms : null;
  }
  function fmtRelativeAge(tsRaw) {
    const ms = parseTsMs(tsRaw); if (ms === null) return "";
    const diffSec = Math.max(0, Math.floor((Date.now() - ms) / 1000));
    return diffSec < 60 ? "just now" : (diffSec < 3600 ? `${Math.round(diffSec / 60)}m ago` : (diffSec < 86400 ? `${Math.round(diffSec / 3600)}h ago` : `${Math.round(diffSec / 86400)}d ago`));
  }
  function buildRateLimitInfo(doc, gPool, pPool) {
    const pools = doc?.quota_and_pools?.pools || {}, gp = gPool || pools.google || {}, pp = pPool || pools.claude || {};
    const qs = doc?.quota_summary && typeof doc.quota_summary === "object" ? doc.quota_summary : {};
    const cat = (Array.isArray(doc?.error_summary?.by_category) ? doc.error_summary.by_category : []).find((c) => c && c.key === "rate_limit_429");
    const maxCd = Math.max(numOrNull(gp?.cooldown_remaining_seconds) || 0, numOrNull(pp?.cooldown_remaining_seconds) || 0, numOrNull(qs.cooldown_remaining_seconds) || 0);
    const isCd = maxCd > 0 || String(gp?.status || "").toUpperCase() === "COOLDOWN_429" || String(pp?.status || "").toUpperCase() === "COOLDOWN_429";
    const count = Math.max(0, Number(cat?.count ?? qs.total_429_count ?? ((Number(gp?.total_429_count || 0)) + (Number(pp?.total_429_count || 0)))) || 0);
    let lastTs = null, lastMs = -1;
    [cat?.last_seen_ts, gp?.last_429_ts, pp?.last_429_ts, qs.last_429_ts].forEach((c) => { const m = parseTsMs(c); if (m !== null && m > lastMs) { lastMs = m; lastTs = c; } });
    const recentMs = lastMs >= 0 ? Math.max(0, Date.now() - lastMs) : null, recent = Boolean(count > 0 || recentMs !== null), age = fmtRelativeAge(lastTs);
    if (isCd) return { count429: count, cooldown: maxCd, recent, recentMs, rateState: "cooldown", rateText: maxCd > 0 ? `Cooldown active \u00b7 clears in ${fmtCompactDuration(maxCd)}` : "Cooldown active \u00b7 clears soon", state: "warn" };
    return recent ? { count429: count, cooldown: 0, recent: true, recentMs, rateState: "recent", rateText: `Recent rate limit: ${age || `${count} in window`}`, state: "nominal" } : { count429: 0, cooldown: 0, recent: false, recentMs: null, rateState: "clear", rateText: "All pools clear", state: "nominal" };
  }

  function buildUseInIdeModel(source, isBoot) {
    const doc = source && typeof source === "object" ? source : {}, ra = doc.run_advisor && typeof doc.run_advisor === "object" ? doc.run_advisor : null;
    const rec = ra && ra.recommended_setup && typeof ra.recommended_setup === "object" ? ra.recommended_setup : null, scopeObj = doc.scope && typeof doc.scope === "object" ? doc.scope : {};
    const qp = doc.quota_and_pools && typeof doc.quota_and_pools === "object" ? doc.quota_and_pools : {}, qs = doc.quota_summary && typeof doc.quota_summary === "object" ? doc.quota_summary : {};
    const mainObj = isBoot ? (doc.active_model || qs.active_mainchat_model) : qp.active_mainchat_model, recModel = rec && rec.model ? cleanLaunchStr(rec.model) : "";
    let modelName = "Gemini 4 Carbon";
    if (recModel) modelName = MODEL_FULL_MAP[recModel] || normModelLabel(recModel);
    else if (mainObj && typeof mainObj === "object") modelName = normModelLabel(cleanLaunchStr(mainObj.label)) || MODEL_FULL_MAP[String(mainObj.model_key || "").trim()] || normModelLabel(shortModelName(mainObj));
    else if (typeof mainObj === "string" && mainObj.trim()) modelName = MODEL_FULL_MAP[mainObj.trim()] || normModelLabel(cleanLaunchStr(mainObj));
    modelName = normModelLabel(modelName) || "Gemini 4 Carbon";
    const rawPool = String((rec && rec.pool) || "").trim();
    let poolKey = "google", poolLabel = "Gemini IDE Pool";
    if (rawPool) {
      if (/partner|claude|opus|sonnet|anthropic/i.test(rawPool)) { poolKey = "partner"; poolLabel = "Partner IDE Pool"; }
      else if (/google|gemini/i.test(rawPool)) { poolKey = "google"; poolLabel = "Gemini IDE Pool"; }
      else poolLabel = cleanLaunchStr(rawPool) || "Gemini IDE Pool";
    } else if (resolvePoolKeyFromToken(mainObj) === "claude") { poolKey = "partner"; poolLabel = "Partner IDE Pool"; }
    const parsed = {};
    String((ra && ra.launch_card) || (rec && rec.launch_card) || "").split(/\r?\n/).forEach((line) => {
      const m = cleanLaunchStr(line).match(/^(Project|Session\s*&\s*Branch|Model\s*&\s*Mode|Quota\s*Pools|Prompt)\s*:\s*(.+)$/i);
      if (!m) return;
      const k = m[1].toLowerCase().replace(/\s+/g, "");
      if (k === "project") parsed.project = m[2].trim(); else if (k.startsWith("session")) parsed.sessionBranch = m[2].trim();
      else if (k.startsWith("model")) parsed.modelMode = m[2].trim(); else if (k.startsWith("quota")) parsed.quotaPools = m[2].trim(); else if (k === "prompt") parsed.prompt = m[2].trim();
    });
    const projectId = cleanLaunchStr(scopeObj.project_id || rec?.project_id || doc.project_id), projectName = cleanLaunchStr(scopeObj.project_name || rec?.project_name || doc.project_name || parsed.project);
    const scopeMode = cleanLaunchStr(ra?.scope_mode || (projectId ? "project" : "home")).toLowerCase() === "project" ? "project" : "home", launchCandidates = Array.isArray(ra?.launch_candidates) ? ra.launch_candidates : [];
    const ideMode = cleanLaunchStr(rec && rec.ide_mode) || "Plan", role = cleanLaunchStr(rec && (rec.surgeon_role || rec.agent_role));
    const pools = qp.pools && typeof qp.pools === "object" ? qp.pools : {}, gPool = pools.google || {}, pPool = pools.claude || {};
    const gWk = numOrNull(rec?.gemini_weekly_remaining_pct) ?? resolveActualRemainingPct(gPool.bucket_weekly) ?? numOrNull(qs.google_weekly_remaining_pct);
    const pWk = numOrNull(rec?.partner_weekly_remaining_pct) ?? resolveActualRemainingPct(pPool.bucket_weekly) ?? numOrNull(qs.partner_weekly_remaining_pct);
    const fmtWk = (v) => (v !== null ? `${Math.round(v)}%` : "n/a"), qParts = [`Google ${fmtWk(gWk)} wk`, `Partner ${fmtWk(pWk)} wk`];
    if (rec?.background_api_run_eligible) qParts.push("Bg API Eligible"); else if (rec?.api_budget_ok) qParts.push("API Budget OK");
    if (rec?.path_label) qParts.push(cleanLaunchStr(rec.path_label));
    const sessionBranch = parsed.sessionBranch || `${cleanLaunchStr(rec?.session_recommendation) || "Open a New IDE Chat"} \u00b7 ${cleanLaunchStr(rec?.worktree_recommendation) || "Keep Worktree OFF"} \u00b7 ${cleanLaunchStr(rec?.branch || doc.branch) || "develop"}`;
    const modelMode = parsed.modelMode || [modelName, ideMode, role].filter(Boolean).join(" \u00b7 "), quotaPools = parsed.quotaPools || qParts.join(" \u00b7 "), handoffId = cleanLaunchStr(rec?.handoff_id);
    const neutralPrompt = projectName && scopeMode === "project" ? `Continue ${projectName} in a New IDE Chat` : "Open a New IDE Chat";
    const prompt = parsed.prompt || cleanLaunchStr(rec?.paste_prompt || ra?.paste_prompt) || (handoffId && scopeMode !== "home" ? `Run handoff ${handoffId}` : neutralPrompt);
    const launchLines = [...(projectName ? [{ label: "Project", value: projectName }] : []), { label: "Session & Branch", value: sessionBranch }, { label: "Model & Mode", value: modelMode }, { label: "Quota Pools", value: quotaPools }, { label: "Prompt", value: prompt }];
    const launchCard = launchLines.map((ln) => `${ln.label}: ${ln.value}`).join("\n"), rl = buildRateLimitInfo(doc, gPool, pPool);
    return { modelName, poolKey, poolLabel, ideMode, handoffId, projectId, projectName, scopeMode, launchCandidates, prompt, launchLines, launchCard, count429: rl.count429, rateState: rl.rateState, rateText: rl.rateText, state: rl.state };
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

  function buildHeadroomModel(source, isBoot) {
    const doc = source && typeof source === "object" ? source : {};
    let bundleLike = doc;
    if (isBoot && !doc.quota_and_pools) {
      const qs = doc.quota_summary && typeof doc.quota_summary === "object" ? doc.quota_summary : {};
      const mkB = (v, sb, rt) => { const n = numOrNull(v); return n !== null ? { remaining_pct: n, has_active_reset: n < 99.95 && !sb, ...(rt ? { reset_time: rt } : {}) } : null; };
      const g5 = mkB(qs.google_5h_rem, qs.standby_google, qs.google_5h_reset_time || qs.google_reset_time), gw = mkB(qs.google_7d_rem, false, qs.google_7d_reset_time);
      const p5 = mkB(qs.partner_5h_rem, qs.standby_claude, qs.partner_5h_reset_time || qs.partner_reset_time), pw = mkB(qs.partner_7d_rem, false, qs.partner_7d_reset_time);
      const alive = Boolean(g5 || gw || p5 || pw), cd = numOrNull(qs.cooldown_remaining_seconds ?? doc.cooldown_remaining_seconds) || 0, l429 = qs.last_429_ts ?? doc.last_429_ts ?? null, c429 = numOrNull(qs.total_429_count ?? doc.total_429_count) || 0;
      const apiCap = Boolean(qs.api_cap_reached || doc.api_cap_reached || doc.gemini_api_budget?.spend_cap_latch?.is_capped), apiRst = qs.api_cap_reset_time || doc.api_cap_reset_time || doc.gemini_api_budget?.spend_cap_latch?.reset_time || "";
      bundleLike = { quota_summary: qs, api_cap_reached: apiCap, gemini_api_budget: doc.gemini_api_budget || (apiCap ? { spend_cap_latch: { is_capped: true, reset_time: apiRst }, spend_cap_reached: true } : undefined), quota_and_pools: { pools: { google: { bucket_5h: g5, bucket_weekly: gw, cooldown_remaining_seconds: cd, last_429_ts: l429, total_429_count: c429 }, claude: { bucket_5h: p5, bucket_weekly: pw } }, live_quota: { state: alive ? "LIVE" : "IDE_OFFLINE", ls_alive: alive, is_fresh: alive } } };
    }
    const st = computeOverallQuotaStatus(bundleLike), g5r = resolveActualRemainingPct(st.gPool.bucket_5h), gwr = resolveActualRemainingPct(st.gPool.bucket_weekly), p5r = resolveActualRemainingPct(st.pPool.bucket_5h), pwr = resolveActualRemainingPct(st.pPool.bucket_weekly);
    const pickBn = (r5, r7) => (V9.PacerMath?.resolvePoolBottleneck ? V9.PacerMath.resolvePoolBottleneck(r5, r7) : (r5 !== null && r7 !== null ? (r7 < r5 - 0.05 ? { pct: clampPct(r7), is7d: true } : { pct: clampPct(r5), is7d: false }) : (r7 !== null ? { pct: clampPct(r7), is7d: true } : { pct: r5 !== null ? clampPct(r5) : null, is7d: false })));
    const gBn = pickBn(g5r, gwr), pBn = pickBn(p5r, pwr), isOff = gBn.pct === null && pBn.pct === null;
    const fmtP = (lbl, bn, cmp) => `${lbl} ${bn.pct !== null ? `${fmtRemText(bn.pct)}%${bn.is7d ? (cmp ? " wk" : " (7d)") : ""}` : "--"}`;
    const valText = isOff ? "IDE Offline" : `${fmtP("Gemini", gBn, false)} \u00b7 ${fmtP("Partner", pBn, false)}`, shortValText = isOff ? "IDE Offline" : `${fmtP("Gemini", gBn, true)} \u00b7 ${fmtP("Partner", pBn, true)}`;
    const pillText = st.pillState === "demo" ? "DEMO" : (!st.hasG || (st.isOff && !st.lq?.is_fresh) ? "IDE OFFLINE" : (st.isStale ? "STALE" : (st.pillHtml || "OK")));
    const nowMs = Date.now(), hasRst = (b) => { if (!b || !b.has_active_reset || isExpiredResetBucket(b, nowMs)) return null; const r = formatCompactReset(b); return r && r.short !== "Active" && r.short !== "100%" ? r : null; };
    const usePSub = (gBn.pct === null || ((g5r === null || g5r >= 99.95) && (gwr === null || gwr >= 99.95))) && ((p5r !== null && p5r < 99.95) || (pwr !== null && pwr < 99.95));
    const s5b = usePSub ? st.p5 : st.g5, s7b = usePSub ? st.pw : st.gw, s5r = usePSub ? p5r : g5r, s7r = usePSub ? pwr : gwr;
    const r5 = hasRst(s5b), r7 = hasRst(s7b), fmtR = (r, verb) => (r ? (r.short === "soon" ? (verb ? "Resets soon" : "soon") : (verb ? `Resets in ${r.short}` : r.short)) : "");
    const anyUsed = [g5r, gwr, p5r, pwr].some((x) => x !== null && x < 99.95), capTag = (pillText === "API Cap" || st.apiCapTag) ? (st.apiCapTag || "Provider Cap") : "";
    let subtext = "Waiting for IDE telemetry";
    if (r5 || r7 || anyUsed) subtext = `5h ${s5r !== null ? `${fmtRemText(s5r)}%` : "--"}${r5 ? ` (${fmtR(r5, true)})` : ""} \u00b7 7d ${s7r !== null ? `${fmtRemText(s7r)}%` : "--"}${r7 ? ` (${fmtR(r7, !r5)})` : ""}${capTag ? ` \u00b7 ${capTag}` : ""}`;
    else if (gBn.pct !== null || pBn.pct !== null) subtext = capTag ? `All windows 100% standby \u00b7 ${capTag}` : "All windows 100% standby";
    const capNote = st.pillAria || (pillText && pillText !== "OK" ? pillText : "");
    const tip = `Live Pool Headroom \u00b7 Gemini 5h ${g5r !== null ? `${fmtRemText(g5r)}%` : "--"}, 7d ${gwr !== null ? `${fmtRemText(gwr)}%` : "--"} \u00b7 Partner 5h ${p5r !== null ? `${fmtRemText(p5r)}%` : "--"}, 7d ${pwr !== null ? `${fmtRemText(pwr)}%` : "--"}${capNote ? ` \u00b7 ${capNote}` : ""}`;
    return { valText, shortValText, pillText, pillAria: st.pillAria || "", pillState: st.pillState, state: st.cardState, subtext, tip };
  }

  function buildModelFromBoot(bootDoc) {
    const doc = bootDoc && typeof bootDoc === "object" ? bootDoc : {}, ks = doc.kpis_summary || {}, qs = doc.quota_summary || {};
    const steps = Math.max(0, Number(ks.window_steps || 0)), tools = numOrNull(ks.window_tools ?? ks.window_tool_calls);
    const activeDays = Math.max(0, Number(ks.active_days || 0)), tokens = Math.max(0, Number(ks.window_tokens || 0));
    const sessions = Math.max(0, Number(ks.total_conversations || 0)), cachedPct = computeCachedPct(ks);
    const usd = Math.max(0, Number(ks.window_cost_usd || 0)), ovr = resolvePlanOverride(doc);
    const rawProf = ovr.profile || String(qs.active_tier_profile || doc.active_tier_profile || "ultra-20x");
    const subMeta = ks.subscription_multiplier && typeof ks.subscription_multiplier === "object" ? ks.subscription_multiplier : null;
    const plan = resolvePlanMeta(rawProf, doc.subscription_tiers);
    if (subMeta) {
      if (subMeta.plan_label && !ovr.profile) { const lbl = String(subMeta.plan_label).trim(); plan.planLabel = lbl.toLowerCase() === "pro" ? "AI Pro 1x" : lbl; }
      const subMo = numOrNull(subMeta.plan_monthly_usd);
      if (subMo !== null && subMo > 0) { plan.monthlyUsd = subMo; plan.windowSubUsd = subMo; }
    }
    const sSub = tools !== null ? `${V9.fmtNum(tools)} tools \u00b7 ${activeDays}d active` : (activeDays > 0 ? `${activeDays}d active \u00b7 Boot summary` : "Boot summary");
    const tSub = cachedPct !== null ? `${cachedPct}% cached \u00b7 ${sessions} sessions` : (sessions > 0 ? `${sessions} sessions \u00b7 Boot summary` : "Boot summary");
    return { isBoot: true, metric: "steps", steps: { value: steps, tools, activeDays, state: steps > 0 ? "nominal" : "idle", subtext: sSub }, tokens: { value: tokens, cachedPct, sessions, state: tokens > 0 ? "nominal" : "idle", subtext: tSub }, value: buildValueModel(usd, plan, ovr.planUsd, 1, subMeta ? numOrNull(subMeta.multiplier_x) : null, usd), headroom: buildHeadroomModel(doc, true), useInIde: buildUseInIdeModel(doc, true) };
  }

  function resolveLastActivityText(ps, k) {
    let bestMs = 0;
    const consider = (raw) => {
      const n = numOrNull(raw);
      if (n !== null && n > 0) { const ms = n > 1e12 ? n : n * 1000; if (ms > bestMs) bestMs = ms; return; }
      if (typeof raw === "string" && raw.trim()) { const p = Date.parse(raw.trim()); if (Number.isFinite(p) && p > bestMs) bestMs = p; }
    };
    consider(ps.last_updated_ts ?? ps.last_updated);
    (Array.isArray(ps.sessions) ? ps.sessions : []).forEach((s) => s && consider(s.last_updated_ts ?? s.last_updated));
    return bestMs > 0 ? fmtRelativeAge(bestMs) : (k.peak_day?.date ? `Peak ${k.peak_day.date}` : "No recent activity");
  }
  function buildScopedProjectModel(bundle) {
    const ps = bundle?.project_scope || {}, k = bundle?.kpis || {}, p = bundle?.period || {};
    const steps = Math.max(0, Number(k.window_steps ?? k.period_steps ?? ps.window_steps ?? 0)), tools = Math.max(0, Number(k.window_tool_calls ?? k.period_tool_calls ?? ps.window_tool_calls ?? 0));
    const activeDays = Math.max(0, Number(ps.active_days ?? k.active_days ?? p.active_days ?? 0)), totalDays = Math.max(0, Number(p.total_days ?? 0));
    const tokens = Math.max(0, Number(k.window_tokens ?? ps.window_tokens ?? 0)), cachedPct = computeCachedPct(k);
    const totalSess = Math.max(0, Number(ps.total_sessions ?? (Array.isArray(ps.sessions) ? ps.sessions.length : 0))), activeSess = Math.max(0, Number(ps.active_sessions_count ?? 0));
    const runningCnt = Math.max(0, Number(ps.running_count ?? ps.context_budget?.running_count ?? 0)), idleCnt = Math.max(0, Number(ps.idle_count ?? ps.context_budget?.idle_count ?? Math.max(0, totalSess - runningCnt)));
    const avgTokPerSess = totalSess > 0 ? Math.round(ps.avg_tokens_per_session ?? (tokens / totalSess)) : 0, sharePct = Math.max(0, Number(ps.share_of_workstation_pct ?? ps.share_of_fleet_pct ?? 0));
    const daysLabel = totalDays > 0 ? `${activeDays}/${totalDays}d active` : `${activeDays}d active`, tokSub = `${cachedPct !== null ? `${cachedPct}% cached \u00b7 ` : ""}${fmtTok(avgTokPerSess)}/sess avg`;
    return { steps, tools, daysLabel, tokens, tokSub, activeSess, totalSess, runningCnt, idleCnt, sharePct, lastActivity: resolveLastActivityText(ps, k) };
  }
  function buildModelFromBundle(bundle, metric) {
    const b = bundle && typeof bundle === "object" ? bundle : {}, mKey = metric === "cost" ? "cost" : (metric === "tokens" ? "tokens" : "steps");
    const k = b.kpis || b.summary || {}, cl = b.cost_ledger || {}, bc = b.billing_comparison || {}, qp = b.quota_and_pools || {};
    const steps = Math.max(0, Number(k.window_steps ?? k.period_steps ?? 0)), tools = Math.max(0, Number(k.window_tool_calls ?? k.period_tool_calls ?? 0));
    const activeDays = Math.max(0, Number(k.active_days ?? (b.period && b.period.active_days) ?? 0));
    const tokens = Math.max(0, Number(k.window_tokens || 0)), sessions = Math.max(0, Number(k.total_conversations || 0)), cachedPct = computeCachedPct(k) ?? 0;
    const usd = Math.max(0, numOrNull(k.window_cost_usd) ?? numOrNull(bc.api_retail_equivalent_usd) ?? numOrNull(bc.est_api_retail_usd) ?? numOrNull(cl.window_cost_usd) ?? numOrNull(cl.historical_usd) ?? numOrNull(bc.historical_usd) ?? numOrNull(bc.promo_usd) ?? 0);
    const ovr = resolvePlanOverride(bc), rawProf = ovr.profile || String(qp.active_tier_profile || qp.active_profile || cl.active_profile || bc.active_profile || "ultra-20x");
    const plan = resolvePlanMeta(rawProf, bc.tiers || cl.tiers), clMo = numOrNull(cl.monthly_usd ?? cl.monthly_plan_usd ?? bc.effective_plan_cost_usd);
    if (clMo !== null && clMo >= 0) plan.monthlyUsd = clMo;
    const monthsFactor = Math.max(1, numOrNull(bc.months_factor) ?? (plan.monthlyUsd > 0 && plan.windowSubUsd > plan.monthlyUsd ? plan.windowSubUsd / plan.monthlyUsd : 1));
    const tierMult = plan.matchedTier ? numOrNull(plan.matchedTier.value_multiplier) : null, scoped = b.project_scope ? buildScopedProjectModel(b) : null;
    return { isBoot: false, metric: mKey, scoped, steps: { value: steps, tools, activeDays, subtext: `${V9.fmtNum(tools)} tools \u00b7 ${activeDays}d active`, state: steps > 0 ? "nominal" : "idle" }, tokens: { value: tokens, cachedPct, sessions, subtext: `${cachedPct}% cached \u00b7 ${sessions} sessions`, state: tokens > 0 ? "nominal" : "idle" }, value: buildValueModel(usd, plan, ovr.planUsd, monthsFactor, tierMult, bc.historical_usd), headroom: buildHeadroomModel(b, false), useInIde: buildUseInIdeModel(b, false) };
  }
  const findIdeEl = (grid, sel, id) => (grid && typeof grid.querySelector === "function" && grid.querySelector(sel)) || (typeof document !== "undefined" && document.getElementById?.(id)) || null;
  const bindOnceEl = (el, fn) => { if (!el?.addEventListener || boundIdeEls?.has(el)) return; boundIdeEls?.add(el); el.addEventListener("click", fn); };
  const copyTimers = typeof WeakMap !== "undefined" ? new WeakMap() : null;
  const flashBtnCopied = (btn, origText) => {
    if (!btn) return; const prev = copyTimers?.get(btn); if (prev) clearTimeout(prev);
    btn.classList?.add("is-copied"); btn.textContent = "Copied";
    if (typeof setTimeout === "function") { const tid = setTimeout(() => { btn.classList?.remove("is-copied"); btn.textContent = origText; copyTimers?.delete(btn); }, 1800); if (tid?.unref) tid.unref(); copyTimers?.set(btn, tid); }
  };
  const copyLaunchValue = (kind, btn) => { const txt = kind === "prompt" ? lastLaunchPrompt : lastLaunchCardText; if (txt && typeof V9.copyText === "function") V9.copyText(txt, kind === "prompt" ? "Prompt copied" : "Launch card copied"); if (btn) flashBtnCopied(btn, kind === "prompt" ? "Copy Prompt" : "Copy Launch Card"); };
  function setIdePopoverOpen(open, restoreFocus, gridRef) {
    idePopoverOpen = Boolean(open);
    const g = gridRef || lastIdeGrid, btn = findIdeEl(g, "#v9UseInIdeBtn", "v9UseInIdeBtn"), pop = findIdeEl(g, "#v9UseInIdePopover", "v9UseInIdePopover");
    if (pop?.classList?.toggle) pop.classList.toggle("hidden", !idePopoverOpen);
    if (btn?.setAttribute) btn.setAttribute("aria-expanded", String(idePopoverOpen));
    if (idePopoverOpen) pop?.focus?.(); else if (restoreFocus) btn?.focus?.();
  }
  function bindUseInIdeEvents(grid) { lastIdeGrid = grid; bindOnceEl(findIdeEl(grid, "#v9UseInIdeCloseBtn", "v9UseInIdeCloseBtn"), (e) => { e?.stopPropagation?.(); setIdePopoverOpen(false, true, grid); }); }
  function renderLaunchCardDialog(ide, dlgRef) {
    const doc = typeof document !== "undefined" ? document : null, dlg = dlgRef || doc?.getElementById?.("v9LaunchCardDialog");
    if (!dlg) return false;
    bindOnceEl(doc?.getElementById?.("v9LaunchCardCloseBtn") || dlg.querySelector?.("#v9LaunchCardCloseBtn"), (e) => { e?.stopPropagation?.(); if (typeof dlg.close === "function" && dlg.open) dlg.close(); else { dlg.open = false; dlg.removeAttribute?.("open"); } });
    const copyCb = (txt, lbl) => { if (txt && typeof V9.copyText === "function") V9.copyText(txt, lbl); };
    if (typeof V9.LaunchModal?.render === "function") return V9.LaunchModal.render(ide, dlg, { copyText: copyCb, document: doc });
    const body = doc?.getElementById?.("v9LaunchCardBody") || dlg.querySelector?.("#v9LaunchCardBody");
    if (body && typeof doc?.createElement === "function") {
      if (typeof body.replaceChildren === "function") body.replaceChildren(); else while (body.firstChild) body.removeChild(body.firstChild);
      const wrap = doc.createElement("div"), ftr = doc.createElement("div"); wrap.className = "v9-ide-pop-lines"; ftr.className = "v9-ide-pop-ftr";
      (Array.isArray(ide.launchLines) ? ide.launchLines : []).forEach((ln) => { const r = doc.createElement("div"), k = doc.createElement("span"), v = doc.createElement("span"); r.className = "v9-ide-pop-line"; k.className = "v9-ide-pop-k"; k.textContent = String(ln.label || ""); v.className = `v9-ide-pop-v${ln.label === "Prompt" ? " is-prompt" : ""}`; v.textContent = String(ln.value || ""); r.appendChild(k); r.appendChild(v); wrap.appendChild(r); });
      const mkBtn = (id, cls, txt, kind) => { const b = doc.createElement("button"); b.type = "button"; b.id = id; b.className = cls; b.textContent = txt; bindOnceEl(b, (e) => { e?.stopPropagation?.(); copyLaunchValue(kind, b); }); return b; };
      ftr.appendChild(mkBtn("v9LaunchCardCopyBtn", "v9-nav-btn", "Copy Launch Card", "card")); ftr.appendChild(mkBtn("v9LaunchCardCopyPromptBtn", "v9-nav-btn v9-btn-primary", "Copy Prompt", "prompt"));
      body.appendChild(wrap); body.appendChild(ftr);
    }
    return true;
  }
  function openLaunchCardPopover() {
    const src = (V9.state && (V9.state.bundle || V9.state.bootDoc)) || {}, ide = buildUseInIdeModel(src, !(V9.state && V9.state.bundle));
    lastLaunchCardText = ide.launchCard || ""; lastLaunchPrompt = ide.prompt || "";
    const dlg = typeof document !== "undefined" ? document.getElementById("v9LaunchCardDialog") : null;
    if (!dlg) { setIdePopoverOpen(true, false); return false; }
    renderLaunchCardDialog(ide, dlg);
    if (typeof dlg.showModal === "function" && !dlg.open) dlg.showModal(); else { dlg.open = true; dlg.setAttribute?.("open", ""); }
    return true;
  }
  function renderUseInIdeTile(ide) {
    lastLaunchCardText = ide.launchCard || ""; lastLaunchPrompt = ide.prompt || "";
    const modelName = normModelLabel(ide.modelName || "Gemini 4 Carbon") || "Gemini 4 Carbon", poolLbl = String(ide.poolLabel || "Gemini IDE Pool"), rateText = String(ide.rateText || "All pools clear"), rateState = String(ide.rateState || "clear");
    const shortPool = String(ide.poolKey || "").toLowerCase() === "partner" || /partner|claude/i.test(poolLbl) ? "Partner" : (/gemini|google/i.test(poolLbl) ? "Gemini" : (poolLbl.replace(/\s+IDE\s+Pool$/i, "").trim() || poolLbl));
    const shortRate = rateState === "clear" ? "Clear" : (rateState === "cooldown" ? rateText.replace(/^Cooldown active(?:\s*\u00b7\s*clears(?:\s+in)?)?/i, "Cooldown") : rateText.replace(/^Recent rate limit:\s*/i, "Limit "));
    const swap = (f, s) => (s && s !== f ? `<span class="v9-kpi-lbl-full">${V9.escHtml(f)}</span><span class="v9-kpi-lbl-short" aria-hidden="true">${V9.escHtml(s)}</span>` : V9.escHtml(f)), poolHtml = `<span class="v9-ide-pool-sub" data-pool="${V9.escHtml(ide.poolKey)}">${swap(poolLbl, shortPool)}</span>`, rateHtml = `<span class="v9-ide-rate-sub" data-rate-state="${V9.escHtml(rateState)}">${swap(rateText, shortRate)}</span>`, footHtml = rateState === "clear" ? `${poolHtml} \u00b7 ${rateHtml}` : `${rateHtml} \u00b7 ${poolHtml}`;
    return `<div id="v9UseInIdeCard" class="va-kpi-gauge-card v9-kpi-card v9-ide-card" data-tile="use_in_ide" data-state="${V9.escHtml(ide.state)}" title="${V9.escHtml(`${modelName} \u00b7 ${poolLbl} \u00b7 ${rateText}`)}"><div class="va-kpi-gauge-head"><span class="va-kpi-gauge-label">Active IDE Model</span></div><div class="va-kpi-gauge-val v9-ide-model-val">${V9.escHtml(modelName)}</div><div class="va-kpi-gauge-stats v9-kpi-foot"><span>${footHtml}</span></div></div>`;
  }
  function renderScopedProjectTiles(grid, sc) {
    const active = V9.state && V9.state.analyticsKpiActive;
    grid.innerHTML = [
      `<div class="va-kpi-gauge-card v9-kpi-card" data-tile="steps" data-state="${sc.steps > 0 ? "nominal" : "idle"}" data-active-metric="${active === "steps"}"><div class="va-kpi-gauge-head"><span class="va-kpi-gauge-label">Project Throughput</span></div><div class="va-kpi-gauge-val">${V9.fmtNum(sc.steps)} steps</div><div class="va-kpi-gauge-stats v9-kpi-foot"><span>${V9.fmtNum(sc.tools)} tools \u00b7 ${V9.escHtml(sc.daysLabel)}</span></div></div>`,
      `<div class="va-kpi-gauge-card v9-kpi-card" data-tile="tokens" data-state="${sc.tokens > 0 ? "nominal" : "idle"}" data-active-metric="${active === "tokens"}"><div class="va-kpi-gauge-head"><span class="va-kpi-gauge-label">Tokens and Cache</span></div><div class="va-kpi-gauge-val">${V9.escHtml(fmtTok(sc.tokens))}</div><div class="va-kpi-gauge-stats v9-kpi-foot"><span>${V9.escHtml(sc.tokSub)}</span></div></div>`,
      `<div class="va-kpi-gauge-card v9-kpi-card" data-tile="sessions" data-state="${sc.activeSess > 0 ? "nominal" : "idle"}"><div class="va-kpi-gauge-head"><span class="va-kpi-gauge-label"><span class="v9-kpi-lbl-full">Active Sessions</span><span class="v9-kpi-lbl-short" aria-hidden="true">Sessions</span></span></div><div class="va-kpi-gauge-val">${V9.fmtNum(sc.activeSess)} / ${V9.fmtNum(sc.totalSess)}</div><div class="va-kpi-gauge-stats v9-kpi-foot"><span>${V9.fmtNum(sc.runningCnt)} running \u00b7 ${V9.fmtNum(sc.idleCnt)} idle</span></div></div>`,
      `<div class="va-kpi-gauge-card v9-kpi-card" data-tile="window_share" data-state="${sc.sharePct > 0 ? "nominal" : "idle"}"><div class="va-kpi-gauge-head"><span class="va-kpi-gauge-label">Window Share</span></div><div class="va-kpi-gauge-val">${sc.sharePct.toFixed(1)}%</div><div class="va-kpi-gauge-stats v9-kpi-foot"><span>Last activity: ${V9.escHtml(sc.lastActivity)}</span></div></div>`,
    ].join("");
  }
  function renderFourTileStrip(grid, summaryModel) {
    if (!grid || !summaryModel) return;
    if (grid.classList) { grid.classList.remove("is-two-up"); grid.classList.add("v9-kpi-four-up"); }
    if (summaryModel.scoped) { renderScopedProjectTiles(grid, summaryModel.scoped); return; }
    const s = summaryModel.steps, t = summaryModel.tokens, h = summaryModel.headroom || buildHeadroomModel(null, Boolean(summaryModel.isBoot)), ide = summaryModel.useInIde || buildUseInIdeModel(null, false);
    const pillCls = `va-meta-inline v9-mono-num v9-kpi-head-pill v9-qr-pill${h.pillState === "nominal" ? " is-ok" : (h.pillState === "demo" ? " is-demo" : "")}`;
    grid.innerHTML = [
      `<div class="va-kpi-gauge-card v9-kpi-card" data-tile="steps" data-state="${V9.escHtml(s.state)}" data-active-metric="${Boolean(V9.state && V9.state.analyticsKpiActive === "steps")}"><div class="va-kpi-gauge-head"><span class="va-kpi-gauge-label">Steps and Tools</span></div><div class="va-kpi-gauge-val">${V9.fmtNum(s.value)} steps</div><div class="va-kpi-gauge-stats v9-kpi-foot"><span>${V9.escHtml(s.subtext)}</span></div></div>`,
      `<div class="va-kpi-gauge-card v9-kpi-card" data-tile="tokens" data-state="${V9.escHtml(t.state)}" data-active-metric="${Boolean(V9.state && V9.state.analyticsKpiActive === "tokens")}"><div class="va-kpi-gauge-head"><span class="va-kpi-gauge-label">Tokens and Cache</span></div><div class="va-kpi-gauge-val">${V9.escHtml(fmtTok(t.value))}</div><div class="va-kpi-gauge-stats v9-kpi-foot"><span>${V9.escHtml(t.subtext)}</span></div></div>`,
      `<div class="va-kpi-gauge-card v9-kpi-card" data-tile="headroom" data-state="${V9.escHtml(h.state)}" title="${V9.escHtml(h.tip)}"><div class="va-kpi-gauge-head"><span class="va-kpi-gauge-label"><span class="v9-kpi-lbl-full">Live Pool Headroom</span><span class="v9-kpi-lbl-short" aria-hidden="true">Pool Headroom</span></span><span class="${pillCls}" data-state="${V9.escHtml(h.pillState)}" data-mult-ok="${h.pillState === "nominal" ? "true" : "false"}"${h.pillAria ? ` aria-label="${V9.escHtml(h.pillAria)}"` : ""} title="${V9.escHtml(h.tip)}">${V9.escHtml(h.pillText)}</span></div><div class="va-kpi-gauge-val">${h.shortValText && h.shortValText !== h.valText ? `<span class="v9-kpi-val-full">${V9.escHtml(h.valText)}</span><span class="v9-kpi-val-short" aria-hidden="true">${V9.escHtml(h.shortValText)}</span>` : V9.escHtml(h.valText)}</div><div class="va-kpi-gauge-stats v9-kpi-foot"><span>${V9.escHtml(h.subtext)}</span></div></div>`,
      renderUseInIdeTile(ide),
    ].join("");
    bindUseInIdeEvents(grid);
  }
  function renderBootSummary(bootDoc, metric) { const grid = typeof document !== "undefined" ? document.getElementById("v9KpiGrid") : null; if (!grid || !bootDoc) return; const model = buildModelFromBoot(bootDoc); if (metric) model.metric = metric; renderFourTileStrip(grid, model); }
  function renderFourTileSummaryStrip(bundle, metric) { const grid = typeof document !== "undefined" ? document.getElementById("v9KpiGrid") : null; if (grid && bundle) renderFourTileStrip(grid, buildModelFromBundle(bundle, metric)); }
  function renderPoolSplitCard(bundle, metric) {
    const qp = bundle.quota_and_pools || {}, sp = derivePoolSplit(bundle, metric), tier = String(qp.active_tier_profile || "ultra-20x"), mainShort = shortModelName(qp.active_mainchat_model);
    const tierHtml = tier.startsWith("ultra-") ? `Ultra ${V9.escHtml(tier.slice(6))}` : V9.escHtml(tier), recent = renderRecentPoolSplit(bundle, metric), mLbl = metric === "cost" ? "$ Cost" : (metric === "tokens" ? "Tokens" : "Steps");
    const tip = `${mLbl} Pool Split: ${sp.gPct.toFixed(1)}% Gemini / ${sp.pPct.toFixed(1)}% Partner \u00b7 Target ${sp.targetLabel} (${tier})${recent.tipPart}`;
    let fillsHtml = "";
    if (!sp.isZero) fillsHtml = sp.gPct > 0.01 && sp.pPct > 0.01 ? `<span class="v9-split-fill-g" style="flex:${sp.gPct.toFixed(2)} 1 0;min-inline-size:3px"></span><span class="v9-split-fill-p" style="flex:${sp.pPct.toFixed(2)} 1 0;min-inline-size:3px"></span>` : (sp.gPct > 0.01 ? `<span class="v9-split-fill-g" style="inline-size:${sp.gPct.toFixed(2)}%"></span>` : `<span class="v9-split-fill-p" style="inline-size:${sp.pPct.toFixed(2)}%"></span>`);
    return `<div class="va-kpi-gauge-card" data-state="nominal" title="${V9.escHtml(tip)}"><div class="va-kpi-gauge-head"><span class="va-kpi-gauge-label">Pool Split</span><span class="va-meta-inline v9-mono-num">Target ${V9.escHtml(sp.targetLabel)}</span></div><div class="v9-split-hero"><span class="v9-split-side is-gemini"><strong class="v9-split-pct">${sp.gPct.toFixed(1)}%</strong> <span class="v9-split-lbl">Gemini</span></span><span class="v9-split-side is-partner"><strong class="v9-split-pct">${sp.pPct.toFixed(1)}%</strong> <span class="v9-split-lbl">Partner</span></span></div><div class="v9-split-bar-wrap" role="img" aria-label="${V9.escHtml(tip)}"><div class="v9-split-track">${fillsHtml}</div><span class="v9-split-guide" style="inset-inline-start:${sp.gTgt.toFixed(1)}%"></span></div>${recent.html}<div class="va-kpi-gauge-stats v9-kpi-foot"><span>Active in IDE: ${V9.escHtml(mainShort)} \u00b7 Plan: ${tierHtml}</span></div></div>`;
  }
  function renderTetherTrackHtml(winKind, rem, bucket) {
    const hasQuotaVal = Boolean(bucket && (numOrNull(bucket.remaining_pct) !== null || numOrNull(bucket.used_pct) !== null));
    if (!hasQuotaVal) return { html: "", hasDelta: false, prevPct: null };
    const rawPrev = numOrNull(bucket.previous_remaining_pct), prevPct = rawPrev !== null ? clampPct(rawPrev) : null, hasDelta = prevPct !== null && Math.abs(prevPct - rem) >= 0.1;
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
    const elapsedPct = exp ? 0 : numOrNull(bucket && bucket.elapsed_pct), guidePct = elapsedPct !== null ? clampPct(100 - elapsedPct) : null, showGuide = !omitTether && guidePct !== null && (!standby || elapsedPct > 0);
    const guideHtml = showGuide ? `<span class="v9-qr-guide" style="inset-inline-start:${guidePct.toFixed(1)}%" aria-hidden="true"></span>` : "";
    const burnTxt = burn && Number(burn.steps || 0) > 0 ? ` \u00b7 Burn: ${V9.fmtNum(burn.steps)}s \u00b7 ${V9.fmtUsd(burn.cost_usd || 0)}` : "";
    const reason = standby ? "100%" : (hasReset ? `Resets in ${rst.short}${rst.clock ? ` (${rst.clock})` : ""}` : (isCooldown ? "Cooldown active" : "Active window"));
    const tip = `${fullName}: ${rem.toFixed(1)}% remaining (${(100 - rem).toFixed(1)}% used) \u00b7 ${reason}${burnTxt}`, deltaNote = tether.hasDelta ? ` \u00b7 ${tether.prevPct.toFixed(1)}% -> ${rem.toFixed(1)}%` : "";
    const wrapTip = showGuide ? `Quota guide: ${guidePct.toFixed(1)}% target remaining (${elapsedPct.toFixed(1)}% elapsed)${deltaNote}` : `Quota guide: ${rem.toFixed(1)}% remaining${deltaNote}`;
    const prefixHtml = `<span class="v9-qr-prefix-full">${V9.escHtml(fullPrefix)}</span><span class="v9-qr-prefix-short">${V9.escHtml(shortPrefix)}</span>`;
    const lblHtml = standby ? `<strong>${prefixHtml}</strong>` : `<strong>${prefixHtml}</strong> \u00b7 ${V9.escHtml(fmtRemText(rem))}% left`;
    const rstHtml = standby ? "100%" : (!hasReset && isCooldown ? "Cooldown" : (hasReset && rst.short !== "Active" && rst.short !== "100%" ? `<span class="v9-qr-rst-pfx">resets in </span>${V9.escHtml(rst.short)}` : "Active"));
    const wrapCls = omitTether ? "v9-qr-prog-wrap is-clean" : "v9-qr-prog-wrap", tetherHtml = omitTether ? "" : `<div class="v9-tether-track" data-window="${winKind}" aria-hidden="true">${tether.html}</div>`;
    return `<div class="v9-qr-row" title="${V9.escHtml(tip)}"><div class="v9-qr-lbl-row"><span class="v9-qr-lbl">${lblHtml}</span><span class="v9-qr-rst">${rstHtml}</span></div><div class="${wrapCls}" data-window="${winKind}" title="${V9.escHtml(wrapTip)}">${tetherHtml}<progress class="v9-qr-prog" data-level="${level}" value="${rem.toFixed(1)}" max="100" aria-label="${V9.escHtml(tip)}"></progress>${guideHtml}</div></div>`;
  }
  function resolvePoolKeyFromToken(raw) {
    if (raw && typeof raw === "object") return (raw.active === false || raw.is_active === false) ? null : resolvePoolKeyFromToken(raw.pool_key || raw.pool || raw.id || raw.key || raw.name || raw.model_key || raw.label || raw.short_label);
    const s = String(raw || "").toLowerCase();
    if (!s) return null;
    if (s.includes("claude") || s.includes("partner") || s.includes("opus") || s.includes("sonnet") || s.includes("gpt") || s.includes("anthropic")) return "claude";
    return (s.includes("google") || s.includes("gemini") || s.includes("carbon") || s.includes("neon") || s.includes("argon") || s.includes("hydrogen") || s.includes("flash")) ? "google" : null;
  }
  function resolveActivePools(bundle) {
    const b = bundle && typeof bundle === "object" ? bundle : {}, qp = b.quota_and_pools || {}, pools = qp.pools || {}, lq = qp.live_quota || {}, ra = (b.run_advisor && typeof b.run_advisor === "object" ? b.run_advisor : {}), set = new Set();
    const addToken = (raw) => { const k = resolvePoolKeyFromToken(raw); if (k) set.add(k); }, rawList = qp.activePools ?? qp.active_pools ?? b.activePools ?? b.active_pools;
    if (Array.isArray(rawList)) rawList.forEach(addToken);
    else if (rawList && typeof rawList === "object") Object.entries(rawList).forEach(([k, on]) => { if (on) addToken(k); });
    else if (typeof rawList === "string") addToken(rawList);
    [qp.active_pool, qp.recommended_pool, b.active_pool, b.recommended_pool, lq.active_pool, lq.recommended_pool, ra.active_pool, ra.recommended_pool, ra.recommended_setup?.pool, qp.active_mainchat_model].forEach(addToken);
    [["google", pools.google], ["claude", pools.claude]].forEach(([pk, po]) => { if (po && typeof po === "object" && (po.active === true || po.is_active === true || po.recommended === true || po.is_recommended === true)) set.add(pk); });
    const activePools = Array.from(set), isInactive = (pk) => Boolean(pools[pk] && typeof pools[pk] === "object" && (pools[pk].active === false || pools[pk].is_active === false));
    return { activePools, inspectPools: activePools.length ? activePools : ["google", "claude"].filter((pk) => !isInactive(pk)) };
  }
  function isActivePool(bundle, poolKey) { const pk = resolvePoolKeyFromToken(poolKey); return pk ? resolveActivePools(bundle).inspectPools.includes(pk) : false; }
  function computeOverallQuotaStatus(bundle) {
    const qp = bundle?.quota_and_pools || {}, pools = qp.pools || {}, gPool = pools.google || {}, pPool = pools.claude || {}, lq = qp.live_quota || {};
    const stateCode = String(lq.state || (lq.ls_alive ? "LIVE" : "IDE_OFFLINE")), ageFmt = V9.Analytics?.formatSnapshotAge ? V9.Analytics.formatSnapshotAge(lq.snapshot_age_seconds) : "";
    const ageShort = (ageFmt && ageFmt !== "live" && ageFmt !== "offline") ? ageFmt.replace(" ago", "") : "";
    const hasBucket = (b) => Boolean(b && (b.remaining_pct != null || b.used_pct != null)), hasG = hasBucket(gPool.bucket_5h) || hasBucket(gPool.bucket_weekly);
    const defBk = { remaining_pct: 100, used_pct: 0, has_active_reset: false }, g5 = gPool.bucket_5h || defBk, gw = gPool.bucket_weekly || defBk, p5 = pPool.bucket_5h || defBk, pw = pPool.bucket_weekly || defBk;
    const { activePools, inspectPools } = resolveActivePools(bundle), poolMap = { google: gPool, claude: pPool };
    const below = (pk, thr) => Boolean(poolMap[pk] && typeof poolMap[pk] === "object" && [poolMap[pk].bucket_5h, poolMap[pk].bucket_weekly].some((b) => { const rem = resolveActualRemainingPct(b); return rem !== null && rem < thr; }));
    const isNear = inspectPools.some((pk) => below(pk, 20)), isLow = !isNear && inspectPools.some((pk) => below(pk, 25));
    const isDemo = Boolean(V9.state?.demoMode), isStale = !isDemo && stateCode === "STALE", isOff = !isDemo && (stateCode === "IDE_OFFLINE" || lq.ls_alive === false);
    const capInfo = V9.PacerMath?.resolveApiCapInfo ? V9.PacerMath.resolveApiCapInfo(bundle) : null, bApi = bundle?.gemini_api_budget;
    const apiCap = capInfo ? capInfo.capped : Boolean(bApi?.spend_cap_latch?.is_capped || bApi?.spend_cap_latch?.active || bApi?.spend_cap_reached || /^(CAP REACHED|CAP_REACHED|SPEND_CAP_REACHED)$/i.test(String(bApi?.state || "").trim()) || bundle?.quota_summary?.api_cap_reached || bundle?.api_cap_reached);
    const apiCapTag = apiCap ? (capInfo?.shortTag || "Provider Cap") : "", apiCapDesc = apiCap ? (capInfo?.reason || "Provider monthly spend cap latched") : "";
    const rl = buildRateLimitInfo(bundle, gPool, pPool), isCd = rl?.rateState === "cooldown" || (rl?.cooldown || 0) > 0, recent = Boolean(rl?.recent && (rl.recentMs != null ? rl.recentMs <= 4 * 3600000 : rl.count429 > 0));
    let pillHtml = isDemo ? "DEMO" : "OK", pillAria = isDemo ? "Demo snapshot preview" : "", pillState = isDemo ? "demo" : "nominal", pillCls = isDemo ? "v9-qr-pill is-demo" : "v9-qr-pill is-ok", cardState = "nominal";
    if (!isDemo && (!hasG || (isOff && !lq.is_fresh))) { pillAria = ageShort ? `IDE OFFLINE \u00b7 ${ageShort}` : "IDE OFFLINE"; pillHtml = ageShort ? `<span class="v9-off-pfx">IDE </span>OFFLINE \u00b7 ${V9.escHtml(ageShort)}` : `<span class="v9-off-pfx">IDE </span>OFFLINE`; pillState = "muted"; pillCls = "v9-qr-pill"; }
    else if (isStale) { pillHtml = ageShort ? `STALE \u00b7 ${V9.escHtml(ageShort)}` : "STALE"; pillState = "warn"; pillCls = "v9-qr-pill"; cardState = "warn"; }
    else if (isNear) { pillHtml = "NEAR LIMIT"; pillState = "fault"; pillCls = "v9-qr-pill"; cardState = "warn"; }
    else if (isLow) { pillHtml = "LOW LEFT"; pillState = "warn"; pillCls = "v9-qr-pill"; cardState = "warn"; }
    else if (!isDemo && isCd && apiCap) { pillHtml = "Cooldown"; pillAria = `IDE Cooldown \u00b7 ${rl.rateText} \u00b7 ${apiCapDesc}`; pillState = "warn"; pillCls = "v9-qr-pill"; cardState = "warn"; }
    else if (!isDemo && isCd) { pillHtml = "Cooldown"; pillAria = `IDE Cooldown \u00b7 ${rl.rateText}`; pillState = "warn"; pillCls = "v9-qr-pill"; cardState = "warn"; }
    else if (!isDemo && apiCap) { pillHtml = "API Cap"; pillAria = recent ? `IDE healthy \u00b7 ${apiCapDesc} \u00b7 ${rl.rateText}` : `IDE healthy \u00b7 ${apiCapDesc}`; pillState = "warn"; pillCls = "v9-qr-pill"; cardState = recent ? "warn" : "nominal"; }
    else if (!isDemo && recent) { pillHtml = "Rate Limit"; pillAria = `Recent rate limit \u00b7 ${rl.rateText}`; pillState = "warn"; pillCls = "v9-qr-pill"; cardState = "warn"; }
    return { hasG, gPool, pPool, g5, gw, p5, pw, lq, activePools, isStale, isOff, isDimmed: Boolean(hasG && (isStale || (isOff && !lq.is_fresh))), apiCapTag, apiCapDesc, pillHtml, pillAria, pillState, pillCls, cardState };
  }
  function renderQuotaResetsCard() { return ""; }
  V9.QuotaCards = {
    renderFourTileStrip, buildModelFromBoot, buildModelFromBundle, buildUseInIdeModel, renderBootSummary, renderFourTileSummaryStrip,
    setIdePopoverOpen, bindUseInIdeEvents, openLaunchCardPopover, renderLaunchCardDialog, renderPoolSplitCard, renderQuotaResetsCard,
    renderQuotaWindowRow, renderRecentPoolSplit, computeOverallQuotaStatus, resolveActivePools, isActivePool, derivePoolSplit,
    resolveRemainingPct, resolveActualRemainingPct, classifyRemainingLevel, formatCompactReset, computeClockPct, isExpiredResetBucket,
    numOrNull, clampCaretPct, resolveWindowKind, fmtRemText, shortModelName,
  };
})();
