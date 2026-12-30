/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 -- Client Billing & Cost Attribution View (Home Fleet + Scoped Project) */
((global) => {
  "use strict";
  const root = global && global.window ? global.window : global;
  const V9 = (root.AgyV9 = root.AgyV9 || root.V9 || {});
  if (!root.V9) root.V9 = V9;

  const SORT_DEFAULTS = { billing_projects: { key: "retail", dir: "desc" }, billing_sessions: { key: "updated", dir: "desc" } };
  const sortState = {}, boundHosts = typeof WeakSet === "function" ? new WeakSet() : null;
  let lastBundle = null, lastActions = null, projectsExpanded = false;

  const getEl = (id) => (typeof document !== "undefined" && document.getElementById ? document.getElementById(id) : null);
  const esc = (s) => (typeof V9.escHtml === "function" ? V9.escHtml(s) : String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c])));
  const num = (v, fb = 0) => { const n = Number(v); return v !== "" && v != null && typeof v !== "boolean" && Number.isFinite(n) ? n : fb; };
  const round2 = (n) => Math.round(num(n, 0) * 100) / 100, round1 = (n) => Math.round(num(n, 0) * 10) / 10;
  const rowMkt = (s) => round2(s?.market_value_usd ?? (num(s?.api_retail_value_usd) + num(s?.direct_api_usd)));
  const fmtNum = (n) => (typeof V9.fmtNum === "function" ? V9.fmtNum(n) : Math.round(num(n, 0)).toLocaleString());
  const fmtTok = (v) => { if (typeof V9.fmtTok === "function") return V9.fmtTok(v); const n = num(v, 0), a = Math.abs(n); return a === 0 ? "0" : (a >= 1e9 ? `${(n / 1e9).toFixed(2).replace(/\.00$/, "")}B` : (a >= 1e6 ? `${(n / 1e6).toFixed(1).replace(/\.0$/, "")}M` : (a >= 1e3 ? `${(n / 1e3).toFixed(1).replace(/\.0$/, "")}K` : String(Math.round(n))))); };
  const fmtUsd2 = (v) => `$${round2(v).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`, fmtPct = (v) => round1(v).toFixed(1);
  const fmtSignedUsd2 = (v) => { const n = round2(v); return Math.abs(n) < 0.005 ? fmtUsd2(0) : `${n >= 0 ? "+" : "-"}${fmtUsd2(Math.abs(n))}`; };
  const fmtBudgetCap = (v) => (typeof V9.fmtBudgetUsd === "function" ? V9.fmtBudgetUsd(v) : (Math.round(num(v) * 100) % 100 === 0 ? `$${Math.round(num(v))}` : fmtUsd2(v)));
  const fmtRate = (v) => { const n = num(v, 0); return `$${n.toFixed(n > 0 && n < 0.1 ? 3 : 2)}`; };
  const safeCol = (c) => (typeof c === "string" && /^(#[0-9a-fA-F]{3,8}|var\(--[a-zA-Z0-9_-]+\)|rgba?\([0-9.,\s%]+\))$/.test(c.trim()) ? c.trim() : "var(--accent-primary, #2563EB)");
  const isDarkTheme = () => (typeof V9.isDarkTheme === "function" ? V9.isDarkTheme() : String((typeof document !== "undefined" && (document.documentElement?.dataset?.theme || document.documentElement?.getAttribute?.("data-theme"))) || V9.state?.theme || "").trim().toLowerCase().startsWith("dark"));

  function resolveSpanTag(bundle) {
    const src = bundle && bundle.period ? bundle : (V9.state?.bundle || bundle || {});
    const tag = typeof V9.getActiveSpanTag === "function" ? String(V9.getActiveSpanTag(src) || "").trim() : "";
    if (tag && tag !== "Span") return tag;
    const p = (src && src.period) || {}, tf = String(p.timeframe || V9.state?.timeframe || "").toLowerCase(), hm = String(p.horizon_mode || V9.state?.mode || "").toLowerCase();
    if (hm === "rolling") return tf === "week" ? "7d" : (tf === "quarter" ? "90d" : (tf === "year" ? "52w" : "30d"));
    return tf === "week" ? "WTD" : (tf === "quarter" ? "QTD" : (tf === "year" ? "YTD" : "MTD"));
  }

  function resolvePlanInfo(bundle, bm) {
    const bc = bundle?.billing_comparison || {};
    const ovr = typeof V9.QuotaCards?.resolvePlanOverride === "function" ? V9.QuotaCards.resolvePlanOverride(bc) : (V9.BillingMath?.resolveBillingOverrides ? V9.BillingMath.resolveBillingOverrides(null, bc.credits_purchased_usd) : {});
    const rawProf = ovr?.profile || ovr?.activeProfile || bm?.activeProfile || bc.active_profile || bundle?.quota_and_pools?.active_tier_profile || "ultra-20x";
    if (typeof V9.QuotaCards?.resolvePlanMeta === "function") {
      const meta = V9.QuotaCards.resolvePlanMeta(rawProf, bc.tiers), low = String(meta.planLabel || "").toLowerCase();
      return { ...meta, shortPlan: low.includes("ultra") ? "Ultra" : (low.includes("pro") ? "Pro" : (low.includes("plus") ? "Plus" : meta.planLabel)) };
    }
    const low = String(rawProf).toLowerCase(), is20 = low.includes("20x"), is5 = !is20 && low.includes("5x"), isPro = !is20 && !is5 && low.includes("pro"), isPlus = !is20 && !is5 && !isPro && low.includes("plus");
    const planLabel = is20 ? "Ultra 20x" : (is5 ? "Ultra 5x" : (isPro ? "AI Pro 1x" : (isPlus ? "AI Plus" : "Ultra 20x")));
    const shortPlan = isPro ? "Pro" : (isPlus ? "Plus" : "Ultra"), monthlyUsd = is5 ? 99.99 : (isPro ? 19.99 : (isPlus ? 4.99 : 199.99));
    return { planLabel, shortPlan, monthlyUsd, windowSubUsd: monthlyUsd * Math.max(1, bm?.monthsFactor || 1) };
  }

  function getSort(tid) { if (!sortState[tid]) sortState[tid] = { ...(SORT_DEFAULTS[tid] || { key: "retail", dir: "desc" }) }; return sortState[tid]; }
  function toggleSort(tid, key, defDir) {
    const cur = getSort(tid);
    if (cur.key === key) cur.dir = cur.dir === "asc" ? "desc" : "asc"; else { cur.key = key; cur.dir = defDir === "asc" ? "asc" : "desc"; }
    return (sortState[tid] = cur);
  }
  function sortRows(rows, tid, extractors) {
    const list = Array.isArray(rows) ? rows.slice() : [], cur = getSort(tid), spec = extractors?.[cur.key], getVal = typeof spec === "function" ? spec : spec?.get;
    if (typeof getVal !== "function") return list;
    const isText = spec?.type === "text", factor = cur.dir === "asc" ? 1 : -1;
    return list.map((item, idx) => ({ item, idx, v: getVal(item) })).sort((a, b) => {
      const c = isText ? String(a.v || "").localeCompare(String(b.v || ""), undefined, { numeric: true, sensitivity: "base" }) : (num(a.v, 0) - num(b.v, 0));
      return c !== 0 ? c * factor : a.idx - b.idx;
    }).map((x) => x.item);
  }
  const SORT_SVG = '<svg class="v9-sort-ind" width="10" height="10" viewBox="0 0 12 12" fill="none" aria-hidden="true"><path class="v9-sort-up" d="M3 4.8L6 2L9 4.8" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/><path class="v9-sort-dn" d="M3 7.2L6 10L9 7.2" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/></svg>';
  function sortTh(tid, key, label, opts = {}) {
    const cur = getSort(tid), aria = cur.key === key ? ` aria-sort="${cur.dir === "asc" ? "ascending" : "descending"}"` : "", cls = opts.cls ? ` class="${esc(opts.cls)}"` : "";
    const inner = opts.html != null ? opts.html : esc(label), btnAria = opts.html != null ? ` aria-label="${esc(label)}"` : "";
    return `<th scope="col"${cls}${aria}><button type="button" class="v9-th-sort" data-bill-sort="${esc(tid)}" data-bill-key="${esc(key)}" data-sort-table="${esc(tid)}" data-sort-key="${esc(key)}" data-bill-dir="${opts.type === "text" ? "asc" : "desc"}"${btnAria}><span class="v9-th-lbl">${inner}</span>${SORT_SVG}</button></th>`;
  }

  function normalizeRateRow(r) {
    const u = num(r?.uncached_input_tokens), c = num(r?.cached_input_tokens), o = num(r?.output_tokens), tot = num(r?.est_tokens ?? r?.tokens, u + c + o);
    const hasSplit = r?.uncached_input_tokens != null || r?.cached_input_tokens != null || r?.output_tokens != null;
    const inTok = u || c || o ? u : Math.round(tot * 0.6), caTok = u || c || o ? c : Math.round(tot * 0.25), outTok = u || c || o ? o : Math.max(0, tot - inTok - caTok);
    const inR = num(r?.input_usd_per_1m, 1.25), caR = num(r?.cached_usd_per_1m, inR * 0.25), outR = num(r?.output_usd_per_1m, 5.0);
    const ideUsd = round2(r?.ide_retail_usd ?? r?.api_retail_usd ?? r?.est_cost_usd ?? r?.window_cost_usd ?? 0);
    return {
      model_key: String(r?.model_key || r?.key || "unknown"), label: String(r?.label || r?.short_label || r?.model_key || "Model"),
      pool: String(r?.pool || r?.pool_key || r?.vendor_family || ""), pool_key: String(r?.pool_key || (/partner|claude/i.test(String(r?.pool || r?.model_key || "")) ? "partner" : "google")),
      uncached_input_tokens: inTok, cached_input_tokens: caTok, output_tokens: outTok, input_usd_per_1m: inR, cached_usd_per_1m: caR, output_usd_per_1m: outR,
      has_split: hasSplit, cache_savings_usd: r?.cache_savings_usd != null ? num(r.cache_savings_usd) : round2((caTok * Math.max(0, inR - caR)) / 1e6),
      ide_retail_usd: ideUsd, api_retail_usd: ideUsd, direct_api_usd: round2(r?.direct_api_usd ?? 0),
      market_value_usd: r?.market_value_usd != null ? round2(r.market_value_usd) : null, deprecated: Boolean(r?.deprecated || r?.is_deprecated),
    };
  }

  function buildScopedFallback(bundle) {
    const b = bundle && typeof bundle === "object" ? bundle : {}, ps = b.project_scope || {}, pid = String(ps.project_id || ""), pname = String(ps.project_name || pid || "Project");
    const bm = V9.BillingMath?.computeBillingModel ? V9.BillingMath.computeBillingModel(b) : null;
    const hb = b.home_billing || {}, idxAlloc = hb.fleet_alloc_index?.[pid] || (hb.project_cost_rows || []).find((r) => r && r.project_id === pid) || {};
    const rawModels = [b.model_rate_card, b.model_usage_vs_target, ps.model_breakdown].find((a) => Array.isArray(a) && a.length) || [];
    const modelRateCard = rawModels.map(normalizeRateRow).sort((a, c) => c.api_retail_usd - a.api_retail_usd);
    const ledger = (Array.isArray(ps.sessions) ? ps.sessions : []).filter((s) => s && (s.conversation_id || s.short_id)).map((s) => {
      const cid = String(s.conversation_id || s.short_id || ""), tok = num(s.window_tokens ?? s.tokens);
      const u = num(s.uncached_input_tokens, Math.round(tok * 0.6)), c = num(s.cached_input_tokens, Math.round(tok * 0.25));
      return {
        conversation_id: cid, short_id: String(s.short_id || cid.slice(0, 8)), title: String(s.title || cid.slice(0, 8)),
        wave_label: String(s.wave_label || s.mode || (String(s.workspace_path || "").includes("/worktrees/") ? "WORKTREE" : "MAIN TREE")),
        updated_at: String(s.last_updated || s.updated_at || ""), last_updated_ts: num(s.last_updated_ts), relative_age: String(s.relative_age || ""),
        steps: num(s.window_steps ?? s.steps), tokens: tok, uncached_input_tokens: u, cached_input_tokens: c, output_tokens: num(s.output_tokens, Math.max(0, tok - u - c)),
        has_split: s.uncached_input_tokens != null || s.cached_input_tokens != null,
        cache_hit_pct: u + c > 0 ? round1((c / (u + c)) * 100) : 0, direct_api_usd: round2(s.direct_api_usd),
        api_retail_value_usd: round2(s.api_retail_value_usd ?? s.ide_retail_usd ?? s.window_cost_usd ?? s.cost_usd),
        market_value_usd: s.market_value_usd != null ? round2(s.market_value_usd) : null, cache_savings_usd: round2(s.cache_savings_usd ?? ((c * 1.5) / 1e6)),
      };
    });
    const steps = ledger.reduce((a, r) => a + r.steps, 0) || num(ps.window_steps ?? b.kpis?.window_steps) || rawModels.reduce((a, r) => a + num(r.actual_calls), 0);
    const modelTok = modelRateCard.reduce((a, r) => a + r.uncached_input_tokens + r.cached_input_tokens + r.output_tokens, 0);
    const tokens = ledger.reduce((a, r) => a + r.tokens, 0) || modelTok || num(ps.window_tokens ?? ps.tokens ?? b.kpis?.window_tokens);
    const savSrc = modelRateCard.length ? modelRateCard : ledger, cacheSrc = savSrc.filter((r) => r.has_split);
    const uSum = cacheSrc.reduce((a, r) => a + num(r.uncached_input_tokens), 0), cacheRd = cacheSrc.reduce((a, r) => a + num(r.cached_input_tokens), 0), totIn = uSum + cacheRd;
    const cacheHitPct = totIn > 0 ? Number(((cacheRd / totIn) * 100).toFixed(1)) : round1(idxAlloc.cache_hit_pct ?? ps.cache_hit_pct ?? 0);
    const cacheSav = round2((num(idxAlloc.cache_savings_usd) > 0 ? idxAlloc.cache_savings_usd : null) ?? (savSrc.reduce((a, r) => a + num(r.cache_savings_usd), 0) || ps.cache_savings_usd));
    const retail = round2(idxAlloc.ide_retail_usd ?? idxAlloc.api_retail_value_usd ?? (modelRateCard.reduce((a, r) => a + r.ide_retail_usd, 0) || ledger.reduce((a, r) => a + r.api_retail_value_usd, 0) || ps.window_cost_usd || b.kpis?.window_cost_usd));
    const sharePct = round1(idxAlloc.pool_share_pct ?? (hb.summary?.api_retail_value_usd > 0 ? Math.min(100, (retail / hb.summary.api_retail_value_usd) * 100) : (retail > 0 || steps > 0 ? 100 : 0)));
    const allocPlan = round2(idxAlloc.allocated_plan_usd ?? ((bm?.activePlanUsd ?? 0) * (sharePct / 100))), allocCred = round2(idxAlloc.allocated_credits_usd ?? ((bm?.creditsPurchasedUsd ?? 0) * (sharePct / 100)));
    const allocShare = round2(idxAlloc.allocated_plan_share_usd ?? (allocPlan + allocCred)), directApi = round2(idxAlloc.direct_api_usd ?? ledger.reduce((a, r) => a + r.direct_api_usd, 0));
    const mktFromModels = modelRateCard.some((r) => r.market_value_usd != null) ? round2(modelRateCard.reduce((a, r) => a + (r.market_value_usd ?? round2(r.ide_retail_usd + r.direct_api_usd)), 0)) : null;
    const mktFromLedger = ledger.some((r) => r.market_value_usd != null) ? round2(ledger.reduce((a, r) => a + (r.market_value_usd ?? round2(r.api_retail_value_usd + r.direct_api_usd)), 0)) : null;
    const marketVal = round2(idxAlloc.market_value_usd ?? mktFromModels ?? mktFromLedger ?? (retail + directApi));
    const trueCost = round2(allocShare + directApi), sessCount = ledger.length || num(ps.session_count ?? idxAlloc.session_count);
    return {
      project_id: pid, project_name: pname, slug: String(ps.slug || pid), pool_share_pct: sharePct, api_retail_value_usd: retail, market_value_usd: marketVal,
      allocated_plan_usd: allocPlan, allocated_credits_usd: allocCred, allocated_plan_share_usd: allocShare, direct_api_usd: directApi,
      true_allocated_cost_usd: trueCost, cache_savings_usd: cacheSav, cache_hit_pct: cacheHitPct, tokens, session_count: sessCount, steps,
      cost_per_session_usd: sessCount > 0 ? round2(trueCost / sessCount) : 0, cost_per_1k_steps_usd: steps > 0 ? round2((trueCost / steps) * 1000) : 0,
      session_cost_ledger: ledger, model_rate_card: modelRateCard,
    };
  }

  function formatClientSummaryMarkdown(bundle, pbArg) {
    const pb = pbArg || bundle?.project_billing || buildScopedFallback(bundle), p = bundle?.period || {};
    const span = p.start_date && p.end_date ? `${p.start_date} to ${p.end_date}` : (p.label || "Current Window");
    const lines = [
      `# Client Billing Summary -- ${pb.project_name || pb.project_id || "Project"}`, `Window: ${span} (${p.label || "Active"})`, "",
      `- **Market Value**: ${fmtUsd2(pb.market_value_usd ?? pb.api_retail_value_usd)} (${fmtTok(pb.tokens ?? ((pb.session_cost_ledger || []).reduce((a, r) => a + num(r.tokens), 0)))} tokens)`,
      `- **Allocated Cost**: ${fmtUsd2(pb.true_allocated_cost_usd)} (${num(pb.pool_share_pct).toFixed(1)}% plan share)`,
      "", "## Top Sessions Ledger", "| Updated | Session | Wave | Steps | Tokens | Direct API $ | Market Value $ |", "| --- | --- | --- | ---: | ---: | ---: | ---: |",
    ];
    (pb.session_cost_ledger || []).slice(0, 15).forEach((s) => lines.push(`| ${s.relative_age || (s.updated_at ? String(s.updated_at).slice(0, 10) : "\u2014")} | ${s.title || s.short_id} (${s.short_id || ""}) | ${s.wave_label || "MAIN"} | ${fmtNum(s.steps)} | ${fmtTok(s.tokens)} | ${fmtUsd2(s.direct_api_usd)} | ${fmtUsd2(rowMkt(s))} |`));
    return lines.join("\n");
  }

  function dispose() { V9.BillingPoolChart?.dispose?.(); V9.BillingProjectChart?.dispose?.(); lastBundle = null; }
  function resizeCharts() { try { V9.BillingPoolChart?.resize?.(); } catch (_e) {} try { V9.BillingProjectChart?.resize?.(); } catch (_e) {} }

  function kpiCardHtml(opts) {
    const badge = opts.badge ? `<span class="v9-kpi-head-pill v9-bill-kpi-pill" data-mult-ok="${opts.badgeOk ? "true" : "false"}">${esc(opts.badge)}</span>` : "";
    return `<div class="va-kpi-gauge-card v9-kpi-card v9-bill-kpi-card" data-billing-kpi="${esc(opts.key)}" data-state="${esc(opts.state || "nominal")}"><div class="va-kpi-gauge-head v9-bill-kpi-head"><span class="va-kpi-gauge-label v9-bill-kpi-label">${esc(opts.label)}</span>${badge}</div><div class="va-kpi-gauge-val v9-bill-kpi-val v9-mono-num">${esc(opts.value)}</div><div class="va-kpi-gauge-stats v9-kpi-foot v9-bill-kpi-sub"><span>${esc(opts.sub)}</span></div></div>`;
  }

  function computeBillingMetrics(bundle, bmArg) {
    const bm = bmArg || V9.BillingMath?.computeBillingModel?.(bundle) || null;
    const hb = bundle?.home_billing || {}, hbSum = hb.summary || {}, bc = bundle?.billing_comparison || {};
    const rcList = Array.isArray(hb.model_rate_card) && hb.model_rate_card.length ? hb.model_rate_card : (Array.isArray(bundle?.model_rate_card) ? bundle.model_rate_card : []);
    const rcMktSum = rcList.some((r) => r && r.market_value_usd != null && Number.isFinite(Number(r.market_value_usd)))
      ? round2(rcList.reduce((s, r) => s + Math.max(0, num(r?.market_value_usd, 0)), 0)) : null;
    if (bm) {
      const retailUsd = round2(bm.marketValueUsd ?? bm.apiRetailValueUsd ?? hbSum.market_value_usd ?? hb.market_value_usd ?? rcMktSum ?? (num(bm.currentUsageUsd) + num(bm.apiMeteredUsd)));
      const planUsd = round2(bm.activePlanUsd), creditsUsd = round2(bm.creditsPurchasedUsd), apiUsd = round2(bm.apiMeteredUsd), actualSpend = round2(bm.actualSpendUsd);
      const netSav = round2(retailUsd - actualSpend), savPct = retailUsd > 0 ? Math.round((netSav / retailUsd) * 100) : 0;
      return { bm, retailUsd, marketValueUsd: retailUsd, planUsd, creditsUsd, apiUsd, actualSpend, netSav, savPct, badgeOk: actualSpend > 0 ? netSav >= 0 : retailUsd > 0 };
    }
    const planUsd = round2(hbSum.plan_usd ?? bc.effective_plan_cost_usd ?? bc.active_plan_usd ?? 0), creditsUsd = round2(hbSum.credits_usd ?? bc.credits_purchased_usd ?? 0), apiUsd = round2(hbSum.direct_api_usd ?? bc.api_metered_usd ?? 0);
    const effRetail = round2(bc.current_usage_usd ?? bc.api_retail_equivalent_usd ?? hbSum.api_retail_value_usd ?? bc.promo_usd ?? bundle?.kpis?.window_cost_usd ?? 0);
    const retailUsd = round2(hbSum.market_value_usd ?? hb.market_value_usd ?? rcMktSum ?? bc.market_value_usd ?? (effRetail + apiUsd));
    const actualSpend = round2(planUsd + creditsUsd + apiUsd), netSav = round2(retailUsd - actualSpend);
    return { bm: null, retailUsd, marketValueUsd: retailUsd, planUsd, creditsUsd, apiUsd, actualSpend, netSav, savPct: retailUsd > 0 ? Math.round((netSav / retailUsd) * 100) : 0, badgeOk: actualSpend > 0 ? netSav >= 0 : retailUsd > 0 };
  }

  const isGovUncfg = (g) => g?.configured === false || /^(not\s*configured|unconfigured)$/i.test(String(g?.state || "").trim());

  function isZeroRollingMonthlyCapFallback(gab, w5, w7) {
    if (isGovUncfg(gab) || !(gab?.spend_cap_reached || /cap.?reached/i.test(String(gab?.state || "")))) return false;
    const l = gab?.spend_cap_latch && typeof gab.spend_cap_latch === "object" ? gab.spend_cap_latch : null;
    const sc = String(l?.scope || "").trim().toLowerCase();
    if (sc && sc !== "monthly") return false;
    const rst = String(l?.reset_time || "").trim(), rstMs = rst ? Date.parse(rst) : NaN;
    if (Number.isFinite(rstMs) && rstMs <= Date.now()) return false;
    if (!(sc === "monthly" || /monthly/i.test(`${l?.reason || ""} ${gab?.cap_reset_label || ""} ${gab?.spend_cap_reason || ""}`) || (Number.isFinite(rstMs) && rstMs > Date.now()))) return false;
    const g5 = gab?.windows?.["5h"]?.spent_usd, g7 = gab?.windows?.["7d"]?.spent_usd;
    if ((g5 != null && (!Number.isFinite(Number(g5)) || Number(g5) < 0)) || (g7 != null && (!Number.isFinite(Number(g7)) || Number(g7) < 0))) return false;
    const r5 = w5?.spent ?? g5, r7 = w7?.spent ?? g7;
    const n5 = r5 == null ? 0 : (typeof r5 === "boolean" || r5 === "" ? NaN : Number(r5)), n7 = r7 == null ? 0 : (typeof r7 === "boolean" || r7 === "" ? NaN : Number(r7));
    if (!Number.isFinite(n5) || !Number.isFinite(n7) || n5 < 0 || n7 < 0) return false;
    const s5 = round2(n5), s7 = round2(n7);
    return Number.isFinite(s5) && s5 === 0 && Number.isFinite(s7) && s7 === 0;
  }

  function readGovWindow(gab, winKey, bundle) {
    const capReached = !isGovUncfg(gab) && Boolean(gab?.spend_cap_reached || /cap.?reached/i.test(String(gab?.state || "")));
    if (typeof V9.ApiBudget?.readWindowMetrics === "function") {
      const m = V9.ApiBudget.readWindowMetrics(gab, winKey, bundle);
      return capReached && m && typeof m === "object" ? { ...m, headroomOk: false, state: "fault" } : m;
    }
    const w = gab?.windows?.[winKey] && typeof gab.windows[winKey] === "object" ? gab.windows[winKey] : {};
    const limit = Math.max(0, num(w.limit_usd, 0)), spent = Math.max(0, num(w.spent_usd, 0)), over = spent > limit ? round2(spent - limit) : 0;
    const pctUsed = limit > 0 ? Math.min(100, Math.max(0, round1((spent / limit) * 100))) : (spent > 0 ? 100 : 0);
    const headroomOk = capReached ? false : (w.headroom_ok !== undefined ? Boolean(w.headroom_ok) : (limit <= 0 ? spent <= 0 : spent < limit));
    return { limit, spent, over, pctUsed, headroomOk, state: capReached || (limit > 0 && spent >= limit) || (limit <= 0 && spent > 0) ? "fault" : (!headroomOk || pctUsed >= 80 ? "warn" : "nominal") };
  }

  function resolveGovPill(gab, w5, w7) {
    if (isGovUncfg(gab)) return { state: "idle", label: "Unconfigured", configured: false };
    const raw = String(gab?.state || "").trim(), up = raw.toUpperCase(), capReached = Boolean(gab?.spend_cap_reached || /cap.?reached/i.test(raw));
    const zeroMon = typeof V9.ApiBudget?.isZeroRollingMonthlyCap === "function" ? V9.ApiBudget.isZeroRollingMonthlyCap(gab, w5, w7) : isZeroRollingMonthlyCapFallback(gab, w5, w7);
    if (typeof V9.ApiBudget?.resolveBudgetPill === "function") {
      const p = V9.ApiBudget.resolveBudgetPill(gab, w5, w7), lbl0 = String(p?.label || ""), mon = zeroMon || /monthly\s*cap/i.test(lbl0);
      if (mon || capReached || /cap.?reached/i.test(lbl0)) return { state: "crit", label: mon ? "Monthly Cap" : "0% Cap Reached", configured: true };
      const isUncfgLbl = /not\s*config|unconfig/i.test(lbl0);
      return { state: isUncfgLbl ? "idle" : (p?.state || "nominal"), label: isUncfgLbl ? "Unconfigured" : (lbl0 || "OK"), configured: !isUncfgLbl };
    }
    if (zeroMon || capReached) return { state: "crit", label: zeroMon ? "Monthly Cap" : "0% Cap Reached", configured: true };
    if (up === "OVER" || up === "BLOCKED" || up === "BUDGET_LOW" || w5.over > 0 || w7.over > 0 || w5.state === "fault" || w7.state === "fault") return { state: "crit", label: up === "BLOCKED" ? "BLOCKED" : "OVER", configured: true };
    if (up === "WARN" || up === "CAUTION" || up === "LOW HEADROOM" || !w5.headroomOk || !w7.headroomOk) return { state: "warn", label: up === "WARN" || up === "CAUTION" ? up : "LOW HEADROOM", configured: true };
    return { state: "nominal", label: raw || "OK", configured: true };
  }

  function renderApiGovCard(bundle, m, spanTagArg, pb) {
    const spanTag = spanTagArg || resolveSpanTag(bundle), gab = bundle?.gemini_api_budget && typeof bundle.gemini_api_budget === "object" ? bundle.gemini_api_budget : {};
    const w5 = readGovWindow(gab, "5h", bundle), w7 = readGovWindow(gab, "7d", bundle), pill = resolveGovPill(gab, w5, w7);
    const raw7dSpent = gab.windows?.["7d"]?.spent_usd, hasMetered = m.apiUsd > 0 || bundle?.home_billing?.summary?.direct_api_usd != null || bundle?.billing_comparison?.api_metered_usd != null;
    const apiSpend = round2(pb ? pb.direct_api_usd : (hasMetered ? m.apiUsd : (raw7dSpent != null ? w7.spent : 0)));
    const capStr = (w) => (w.limit > 0 ? `${fmtUsd2(w.spent)}/${fmtBudgetCap(w.limit)}` : fmtUsd2(w.spent));
    const capOn = Boolean(pill.configured && (gab?.spend_cap_reached || /cap.?reached/i.test(String(gab?.state || "")))), mtdVal = num(gab?.pst_month_spend_usd ?? gab?.spend_cap_latch?.pst_month_spend_usd, null), rstRaw = String(gab?.spend_cap_latch?.reset_time || gab?.reset_time || "").trim(), rstMs = rstRaw ? Date.parse(rstRaw) : NaN;
    let rstDay = ""; if (Number.isFinite(rstMs)) { try { rstDay = new Intl.DateTimeFormat("en-US", { timeZone: "America/Los_Angeles", month: "short", day: "numeric" }).format(new Date(rstMs)); } catch (_e) {} }
    const capMeta = capOn && (mtdVal != null || rstRaw || gab?.cap_reset_label) ? `${String(gab?.cap_reset_label || "").trim() || (rstDay ? `Monthly Cap \u00b7 resets ${rstDay}` : "Monthly Cap")}${mtdVal != null ? ` (${fmtUsd2(mtdVal)} MTD)` : ""}` : "";
    const baseSub = pill.configured || w5.limit > 0 || w7.limit > 0 ? `5h ${capStr(w5)} \u00b7 7d ${capStr(w7)}` : "No budget caps configured", subTxt = capMeta ? `${capMeta} \u00b7 ${baseSub}` : baseSub;
    return `<div class="va-kpi-gauge-card v9-kpi-card v9-bill-kpi-card" data-billing-kpi="api_gov" data-state="${esc(pill.state)}"><div class="va-kpi-gauge-head v9-bill-kpi-head"><span class="va-kpi-gauge-label v9-bill-kpi-label">${esc(`${spanTag} ${pb ? "Project Metered API" : "Metered API"}`)}</span><span class="v9-kpi-head-pill v9-bill-kpi-pill" data-mult-ok="${pill.configured && pill.state === "nominal" ? "true" : "false"}" data-gov-state="${esc(pill.state)}">${esc(pill.label)}</span></div><div class="va-kpi-gauge-val v9-bill-kpi-val v9-mono-num">${esc(fmtUsd2(apiSpend))}</div><div class="va-kpi-gauge-stats v9-kpi-foot v9-bill-kpi-sub"><span>${esc(subTxt)}</span></div></div>`;
  }

  function renderHomeKpis(bundle, bmArg) {
    const m = computeBillingMetrics(bundle, bmArg), plan = resolvePlanInfo(bundle, m.bm), spanTag = resolveSpanTag(bundle);
    const mult = plan.windowSubUsd > 0 ? m.retailUsd / plan.windowSubUsd : 0;
    const savBadge = m.retailUsd <= 0 ? (m.actualSpend <= 0 ? "No spend" : "0%") : (m.netSav < 0 ? `${Math.round(Math.abs(m.savPct))}% over Market` : `${m.savPct}% saved`);
    return [
      kpiCardHtml({ key: "retail", label: `${spanTag} Market Value`, badge: `${mult.toFixed(1)}x ${plan.shortPlan}`, badgeOk: mult >= 1, value: fmtUsd2(m.retailUsd), sub: `${fmtTok(bundle?.kpis?.window_tokens)} tokens \u00b7 ${plan.planLabel}` }),
      kpiCardHtml({ key: "actual", label: `${spanTag} Actual Spend`, value: fmtUsd2(m.actualSpend), sub: `Plan ${fmtUsd2(m.planUsd)} + Credits ${fmtUsd2(m.creditsUsd)} + API ${fmtUsd2(m.apiUsd)}` }),
      kpiCardHtml({ key: "savings", label: `${spanTag} Net Savings`, badge: savBadge, badgeOk: m.badgeOk, value: fmtSignedUsd2(m.netSav), sub: "Market Value minus Actual Spend" }),
      renderApiGovCard(bundle, m, spanTag),
    ].join("");
  }

  function resolveProjectTokenSplit(r) {
    if (r?.input_tokens != null || r?.uncached_input_tokens != null || r?.cached_input_tokens != null) {
      const inTok = r.input_tokens != null ? Math.max(0, num(r.input_tokens)) : Math.max(0, num(r.uncached_input_tokens) + num(r.cached_input_tokens));
      return { inputTokens: inTok, outputTokens: r.output_tokens != null ? Math.max(0, num(r.output_tokens)) : Math.max(0, num(r.tokens) - inTok) };
    }
    const tot = Math.max(0, num(r?.tokens ?? r?.window_tokens)); if (tot <= 0) return { inputTokens: 0, outputTokens: 0 };
    const cached = Math.max(0, num(r?.cached_tokens)), hit = num(r?.cache_hit_pct);
    const inTok = cached > 0 && hit > 0 && hit <= 100 ? Math.min(tot, Math.max(cached, Math.round(cached / (hit / 100)))) : Math.round(tot * 0.85);
    return { inputTokens: inTok, outputTokens: Math.max(0, tot - inTok) };
  }

  function enrichHomeProjectRow(r, hierMap, totalMkt) {
    const pid = String(r?.project_id || ""), h = hierMap.get(pid) || null, tokSplit = resolveProjectTokenSplit(r);
    const marketVal = round2(r?.market_value_usd ?? (num(r?.api_retail_value_usd ?? r?.ide_retail_usd ?? r?.window_cost_usd ?? h?.window_cost_usd) + num(r?.direct_api_usd)));
    const costUsd = round2(r?.direct_api_usd ?? 0);
    const trueCost = round2(r?.true_allocated_cost_usd ?? (num(r?.allocated_plan_share_usd) + num(r?.direct_api_usd)));
    const costSharePct = num(r?.cost_share_pct, totalMkt > 0 ? round1((marketVal / totalMkt) * 100) : 0);
    const pct = num(r?.pct_of_total_cost ?? r?.cost_share_pct ?? r?.share_pct, totalMkt > 0 ? round1((marketVal / totalMkt) * 100) : 0);
    return {
      ...r, project_id: pid, project_name: String(r?.project_name || h?.project_name || pid),
      last_5h: r?.last_5h || h?.last_5h || null, last_7d: r?.last_7d || h?.last_7d || null, prev_5h: r?.prev_5h || h?.prev_5h || null, prev_7d: r?.prev_7d || h?.prev_7d || null,
      input_tokens: tokSplit.inputTokens, output_tokens: tokSplit.outputTokens, cost_usd: costUsd, true_allocated_cost_usd: trueCost, market_value_usd: marketVal, cost_share_pct: costSharePct, pct_of_total_cost: pct,
    };
  }

  function resolveHomeProjectRows(bundle) {
    const projs = Array.isArray(bundle?.project_hierarchy?.top_projects) ? bundle.project_hierarchy.top_projects : [];
    const hierMap = new Map(projs.filter((p) => p?.project_id).map((p) => [String(p.project_id), p]));
    const raw = Array.isArray(bundle?.home_billing?.project_cost_rows) && bundle.home_billing.project_cost_rows.length
      ? bundle.home_billing.project_cost_rows
      : projs.filter((p) => p && p.project_id && !p.is_rollup).map((p, idx) => ({
          project_id: p.project_id, project_name: p.project_name || p.project_id, slug: p.slug || "", color_slot: p.color_slot ?? idx,
          tokens: num(p.window_tokens), direct_api_usd: num(p.direct_api_usd), allocated_plan_share_usd: 0,
          api_retail_value_usd: round2(p.window_cost_usd), market_value_usd: round2(num(p.window_cost_usd) + num(p.direct_api_usd)), pct_of_total_cost: num(p.share_pct, NaN),
        }));
    const totMkt = raw.reduce((s, r) => s + round2(r?.market_value_usd ?? (num(r?.api_retail_value_usd ?? r?.ide_retail_usd ?? r?.window_cost_usd) + num(r?.direct_api_usd))), 0);
    return raw.filter((r) => r && r.project_id).map((r) => enrichHomeProjectRow(r, hierMap, totMkt));
  }

  function collectOtherBillingProjects(bundle, primaryRows, tailRows) {
    const h = bundle?.project_hierarchy || {}, seen = new Set(), isLive = bundle?.live !== false && (!bundle?.period || bundle.period.live !== false);
    const hasCanonical = Array.isArray(bundle?.home_billing?.project_cost_rows) && bundle.home_billing.project_cost_rows.length > 0;
    primaryRows.forEach((r) => { if (r?.project_id) seen.add(String(r.project_id)); });
    tailRows.forEach((r) => { if (r?.project_id) seen.add(String(r.project_id)); });
    const rawOther = h.other_projects, otherObj = rawOther && !Array.isArray(rawOther) && typeof rawOther === "object" ? rawOther : null;
    const otherList = Array.isArray(rawOther) ? rawOther : (Array.isArray(otherObj?.projects) ? otherObj.projects : []);
    const idleList = Array.isArray(h.idle_projects) ? h.idle_projects : [], extraRows = [];
    const pushExtra = (list) => {
      let added = 0;
      list.forEach((p) => {
        if (!p || p.is_rollup) return;
        const pid = String(p.project_id || "").trim();
        if (!pid || seen.has(pid)) return;
        seen.add(pid);
        const tokSplit = resolveProjectTokenSplit({ ...p, tokens: p.tokens ?? p.window_tokens });
        extraRows.push({
          ...p, project_id: pid, project_name: String(p.project_name || pid),
          input_tokens: hasCanonical ? 0 : tokSplit.inputTokens, output_tokens: hasCanonical ? 0 : tokSplit.outputTokens,
          cost_usd: hasCanonical ? 0 : round2(p.direct_api_usd ?? 0),
          true_allocated_cost_usd: hasCanonical ? 0 : round2(p.true_allocated_cost_usd ?? (num(p.allocated_plan_share_usd) + num(p.direct_api_usd))),
          market_value_usd: hasCanonical ? 0 : round2(p.market_value_usd ?? (num(p.api_retail_value_usd ?? p.window_cost_usd) + num(p.direct_api_usd))),
          cost_share_pct: hasCanonical ? 0 : num(p.cost_share_pct ?? p.share_pct, 0),
          pct_of_total_cost: hasCanonical ? 0 : num(p.pct_of_total_cost ?? p.share_pct, 0),
        });
        added += 1;
      });
      return added;
    };
    const otherAdded = pushExtra(otherList), idleAdded = pushExtra(idleList);
    const tailCount = tailRows.length + otherAdded + idleAdded;
    const count = (!otherList.length && otherObj && num(otherObj.projects_count) > tailCount)
      ? num(otherObj.projects_count) : tailCount;
    const agg = { pct: 0, inputTokens: 0, outputTokens: 0, costUsd: 0, marketValueUsd: 0, p5: 0, p7: 0 };
    const addAgg = (r) => {
      agg.pct += num(r.cost_share_pct ?? r.pct_of_total_cost); agg.inputTokens += num(r.input_tokens); agg.outputTokens += num(r.output_tokens);
      agg.costUsd = round2(agg.costUsd + num(r.cost_usd ?? r.direct_api_usd)); agg.marketValueUsd = round2(agg.marketValueUsd + num(r.market_value_usd));
      if (isLive && r.last_5h && r.last_5h.live !== false) agg.p5 += num(r.last_5h.cost_pct ?? r.last_5h.share_pct);
      if (isLive && r.last_7d && r.last_7d.live !== false) agg.p7 += num(r.last_7d.cost_pct ?? r.last_7d.share_pct);
    };
    tailRows.forEach(addAgg);
    if (!hasCanonical && otherObj && otherAdded === 0) {
      const oTok = resolveProjectTokenSplit({ ...otherObj, tokens: otherObj.tokens ?? otherObj.window_tokens });
      agg.pct += num(otherObj.cost_share_pct ?? otherObj.pct_of_total_cost ?? otherObj.share_pct); agg.inputTokens += oTok.inputTokens; agg.outputTokens += oTok.outputTokens;
      agg.costUsd = round2(agg.costUsd + num(otherObj.direct_api_usd));
      agg.marketValueUsd = round2(agg.marketValueUsd + num(otherObj.market_value_usd ?? otherObj.window_cost_usd));
    }
    extraRows.forEach(addAgg);
    agg.pct = round1(agg.pct);
    return { count, subRows: tailRows.concat(extraRows), agg };
  }

  function resolveProjColor(rowOrId, bundle) {
    if (typeof V9.ProjectPalette?.resolveProjectColor === "function") {
      const isObj = Boolean(rowOrId && typeof rowOrId === "object"), pid = isObj ? String(rowOrId.project_id ?? rowOrId.id ?? "").trim() : String(rowOrId ?? "").trim();
      return safeCol(V9.ProjectPalette.resolveProjectColor(bundle, pid, { row: isObj ? rowOrId : null }));
    }
    if (typeof V9.UiShared?.resolveProjectColor === "function") return safeCol(V9.UiShared.resolveProjectColor(rowOrId, bundle));
    return typeof rowOrId === "string" ? "#64748B" : safeCol(typeof V9.getProjectPoolColor === "function" ? V9.getProjectPoolColor(rowOrId) : "#2563EB");
  }

  function renderSingleColorShareBar(r, pct, col, isLive, spanTag, bundle, scaleMax) {
    const share = Math.min(100, Math.max(0, num(pct, 0))), CB = V9.CaliperBars, den = scaleMax > 0 ? scaleMax : 100;
    if (CB?.renderCaliperShareBar && CB?.resolveCaliperShares) {
      const cal = CB.resolveCaliperShares(r || {}, "cost", isLive);
      return CB.renderCaliperShareBar({ sharePct: share, last5hPct: cal.pct5, last7dPct: cal.pct7, prev5hPct: cal.prev5, prev7dPct: cal.prev7, live5h: cal.live5, live7d: cal.live7, singleColor: true, accentColor: col, color: col, scaleMax: den, spanTag, bundle });
    }
    const fill = Math.min(100, Math.max(0, (share / den) * 100));
    return `<span class="v9-inline-share"><span class="va-inline-bar" role="img" aria-label="${share.toFixed(1)}% market share"><span class="va-inline-bar-fill" style="inline-size:${fill.toFixed(1)}%;background:${esc(col)}"></span></span><span class="v9-inline-pct">${share.toFixed(1)}%</span></span>`;
  }

  function renderProjectRowHtml(r, bundle, isLive, spanTag, scaleMax, extraCls = "") {
    const pct = Math.min(100, Math.max(0, num(r.cost_share_pct ?? r.pct_of_total_cost)));
    const isOtherChild = /\bv9-proj-other-child\b/.test(String(extraCls || ""));
    const col = isOtherChild ? (isDarkTheme() ? "#94a3b8" : "#64748b") : resolveProjColor(r, bundle);
    return `<tr class="v9-bill-proj-row v9-row-compact${extraCls ? ` ${extraCls}` : ""}" tabindex="0" data-bill-pid="${esc(r.project_id)}"><td><div class="v9-bill-proj-cell"><span class="v9-swatch-dot" style="background:${esc(col)}"></span><span class="v9-bill-proj-name">${esc(r.project_name || r.project_id)}</span></div></td><td class="v9-bar-cell">${renderSingleColorShareBar(r, pct, col, isLive, spanTag, bundle, scaleMax)}</td><td class="num v9-mono-num">${esc(fmtTok(r.input_tokens))}</td><td class="num v9-mono-num">${esc(fmtTok(r.output_tokens))}</td><td class="num v9-mono-num">${esc(fmtUsd2(r.cost_usd))}</td><td class="num v9-mono-num v9-bill-retail">${esc(fmtUsd2(r.market_value_usd))}</td></tr>`;
  }

  function renderOtherProjectsRowHtml(otherData, bundle, isLive, spanTag, scaleMax) {
    const slateCol = resolveProjColor("__other_projects__", bundle), agg = otherData.agg;
    const barHtml = renderSingleColorShareBar({ last_5h: { cost_pct: agg.p5, live: isLive }, last_7d: { cost_pct: agg.p7, live: isLive } }, agg.pct, slateCol, isLive, spanTag, bundle, scaleMax);
    return `<tr class="v9-row-compact v9-proj-rollup-row" data-bill-rollup="other"><td><div class="v9-bill-proj-cell"><span class="v9-swatch-dot" style="background:${esc(slateCol)}"></span><button type="button" class="v9-proj-rollup-btn v9-sub-rollup-btn" aria-expanded="${projectsExpanded ? "true" : "false"}">${projectsExpanded ? "\u25be" : "\u25b8"} Other Projects (${otherData.count})</button></div></td><td class="v9-bar-cell">${barHtml}</td><td class="num v9-mono-num">${esc(fmtTok(agg.inputTokens))}</td><td class="num v9-mono-num">${esc(fmtTok(agg.outputTokens))}</td><td class="num v9-mono-num">${esc(fmtUsd2(agg.costUsd))}</td><td class="num v9-mono-num v9-bill-retail">${esc(fmtUsd2(agg.marketValueUsd))}</td></tr>`;
  }

  function renderHomeProjectsCard(bundle) {
    const rawRows = resolveHomeProjectRows(bundle), rankMap = typeof V9.ProjectPalette?.rankProjects === "function" ? V9.ProjectPalette.rankProjects(bundle, rawRows) : null;
    const ranked = rankMap && typeof rankMap.get === "function" && rankMap.size > 0
      ? rawRows.map((r, idx) => ({ r, idx, rk: rankMap.has(String(r.project_id)) ? rankMap.get(String(r.project_id)) : 1e9 })).sort((a, b) => (a.rk - b.rk) || (a.idx - b.idx)).map((x) => x.r)
      : rawRows;
    const sortSpec = {
      project: { type: "text", get: (r) => r.project_name || r.project_id }, pct: (r) => r.cost_share_pct * 1e6 + r.market_value_usd,
      input: (r) => r.input_tokens, output: (r) => r.output_tokens, cost: (r) => r.cost_usd, retail: (r) => r.market_value_usd,
    };
    const isLive = bundle?.live !== false && (!bundle?.period || bundle.period.live !== false), spanTag = resolveSpanTag(bundle), CB = V9.CaliperBars;
    const primaryRows = sortRows(ranked.slice(0, 10), "billing_projects", sortSpec);
    const otherData = collectOtherBillingProjects(bundle, primaryRows, sortRows(ranked.slice(10), "billing_projects", sortSpec));
    const scalePts = (projectsExpanded ? primaryRows.concat(otherData.subRows) : primaryRows).map((r) => {
      const cal = CB?.resolveCaliperShares ? CB.resolveCaliperShares(r || {}, "cost", isLive) : null;
      return { sharePct: num(r.cost_share_pct ?? r.pct_of_total_cost), last5hPct: cal?.pct5 || 0, last7dPct: cal?.pct7 || 0, prev5hPct: cal?.prev5 || 0, prev7dPct: cal?.prev7 || 0 };
    });
    if (otherData.count > 0) scalePts.push({ sharePct: otherData.agg.pct, last5hPct: otherData.agg.p5, last7dPct: otherData.agg.p7, prev5hPct: 0, prev7dPct: 0 });
    const maxPct = scalePts.reduce((m, p) => Math.max(m, p.sharePct || 0, p.last5hPct || 0, p.last7dPct || 0), 0);
    const scaleMax = Math.max(50, CB?.computeTableScaleMax ? CB.computeTableScaleMax(scalePts) : (maxPct <= 50 ? 50 : (maxPct <= 75 ? 75 : 100)));
    const parts = primaryRows.map((r) => renderProjectRowHtml(r, bundle, isLive, spanTag, scaleMax));
    if (otherData.count > 0) {
      parts.push(renderOtherProjectsRowHtml(otherData, bundle, isLive, spanTag, scaleMax));
      if (projectsExpanded) otherData.subRows.forEach((r) => parts.push(renderProjectRowHtml(r, bundle, isLive, spanTag, scaleMax, "v9-proj-other-child")));
    }
    const body = parts.length ? parts.join("") : `<tr><td colspan="6" class="v9-cell-sub">No project billing activity in this window.</td></tr>`;
    const head = `<tr>${sortTh("billing_projects", "project", "Project", { type: "text" })}${sortTh("billing_projects", "pct", "Market Share", { cls: "v9-col-share-caliper" })}${sortTh("billing_projects", "input", "Input", { cls: "num" })}${sortTh("billing_projects", "output", "Output", { cls: "num" })}${sortTh("billing_projects", "cost", "API Cost", { cls: "num" })}${sortTh("billing_projects", "retail", "Market Value", { cls: "num" })}</tr>`;
    const legend = V9.UiShared?.renderTableFooterLegend ? V9.UiShared.renderTableFooterLegend("billing_projects") : "";
    const hb = bundle?.home_billing, unattrMkt = num(hb?.unattributed_market_value_usd), unattrApi = num(hb?.unattributed_api_usd ?? hb?.summary?.unattributed_api_usd);
    const foot = unattrMkt > 0 || unattrApi > 0 ? `<div class="v9-bill-foot-note">${unattrMkt > 0 && unattrApi > 0 ? `Includes ${esc(fmtUsd2(unattrMkt))} workstation-level Market Value (${esc(fmtUsd2(unattrApi))} metered API) not tied to a single repo.` : unattrMkt > 0 ? `Includes ${esc(fmtUsd2(unattrMkt))} workstation-level Market Value not tied to a single repo.` : `Includes ${esc(fmtUsd2(unattrApi))} workstation-level metered API spend not tied to a single repo.`}</div>` : "";
    return `<article id="v9HomeProjectsCard" class="va-card v9-card v9-bill-card" aria-labelledby="v9BillProjectsTitle"><div class="v9-card-head"><h2 id="v9BillProjectsTitle" class="v9-card-title">Client &amp; Project Cost Breakdown</h2><span class="v9-card-sub">Click any project to inspect client billing</span></div><div id="v9ProjectCostOverTimeChart" class="v9-echarts-host v9-echarts-host-daily" aria-label="Project cost over time"></div><div class="v9-bill-table-scroll" role="region" tabindex="0" aria-label="Client and project cost breakdown"><table class="v9-table booktabs v9-bill-table" data-v9-table="billing_projects"><thead>${head}</thead><tbody>${body}</tbody></table></div>${legend}${foot}</article>`;
  }

  function renderScopedKpis(bundle, pb) {
    const span = resolveSpanTag(bundle), tok = num(pb.tokens ?? (pb.session_cost_ledger || []).reduce((a, r) => a + num(r.tokens), 0));
    const proj = String(pb.project_name || pb.project_id || bundle?.project_scope?.project_name || bundle?.project_scope?.project_id || "Project"), directApi = round2(pb.direct_api_usd);
    return [
      kpiCardHtml({ key: "proj_retail", label: `${span} Project Market Value`, badge: `${fmtPct(pb.pool_share_pct)}% share`, badgeOk: true, value: fmtUsd2(pb.market_value_usd ?? pb.api_retail_value_usd), sub: `${proj} \u00b7 List equiv` }),
      kpiCardHtml({ key: "proj_actual", label: `${span} Allocated True Cost`, badge: `${fmtUsd2(pb.allocated_plan_share_usd)} plan`, badgeOk: true, value: fmtUsd2(pb.true_allocated_cost_usd), sub: `Plan share + ${fmtUsd2(directApi)} direct API` }),
      kpiCardHtml({ key: "proj_tokens", label: `${span} Project Tokens & Cache`, badge: `${fmtPct(pb.cache_hit_pct)}% cache`, badgeOk: num(pb.cache_hit_pct) > 0, value: fmtTok(tok), sub: `${fmtNum(pb.session_count || 0)} sessions \u00b7 ${fmtUsd2(pb.cache_savings_usd)} saved` }),
      renderApiGovCard(bundle, { apiUsd: directApi }, span, pb),
    ].join("");
  }

  function renderScopedLedgerCard(pb) {
    const rows = sortRows(pb.session_cost_ledger || [], "billing_sessions", {
      updated: (r) => r.last_updated_ts || Date.parse(r.updated_at || "") || 0, title: { type: "text", get: (r) => r.title || r.short_id },
      steps: (r) => r.steps, tokens: (r) => r.tokens, api: (r) => r.direct_api_usd, retail: (r) => rowMkt(r),
    });
    const body = rows.length ? rows.map((s) => {
      const upd = s.relative_age || (s.updated_at ? String(s.updated_at).slice(0, 10) : "\u2014"), lbl = String(s.wave_label || "");
      const isShared = /shared|read-?only/i.test(lbl), waveType = /worktree/i.test(lbl) ? "worktree" : (isShared ? "shared" : "main");
      const wave = lbl ? `<span class="v9-bill-wave-badge ${isShared ? "v9-shared-badge-quiet" : "v9-wave-badge-quiet"}" data-wave="${isShared ? "shared" : "quiet"}" data-wave-kind="${waveType}">${esc(lbl)}</span>` : "";
      const titleText = s.title || s.short_id;
      const metaLine = `<span class="v9-ledger-mobile-meta">${esc(upd)} \u00b7 ${esc(fmtNum(s.steps))} steps \u00b7 ${esc(fmtTok(s.tokens))} \u00b7 ${esc(fmtUsd2(s.direct_api_usd))} direct \u00b7 ${esc(fmtUsd2(rowMkt(s)))} market</span>`;
      return `<tr class="v9-row-compact"><td class="v9-mono-num">${esc(upd)}</td><td><span class="v9-cell-main v9-ledger-title" title="${esc(titleText)}">${esc(titleText)}</span> <code class="v9-bill-id-chip">${esc(s.short_id || "")}</code> ${wave}${metaLine}</td><td class="num v9-mono-num">${esc(fmtNum(s.steps))}</td><td class="num v9-mono-num">${esc(fmtTok(s.tokens))}</td><td class="num v9-mono-num">${esc(fmtUsd2(s.direct_api_usd))}</td><td class="num v9-mono-num v9-bill-retail">${esc(fmtUsd2(rowMkt(s)))}</td></tr>`;
    }).join("") : `<tr><td colspan="6" class="v9-cell-sub">No session billing records in this window.</td></tr>`;
    const sub = `${esc(pb.project_name || pb.project_id || "Project")} \u00b7 ${fmtNum(pb.session_count)} ${pb.session_count === 1 ? "session" : "sessions"}`;
    const head = `<tr>${sortTh("billing_sessions", "updated", "Updated")}${sortTh("billing_sessions", "title", "Session Title & Short ID", { type: "text" })}${sortTh("billing_sessions", "steps", "Steps", { cls: "num" })}${sortTh("billing_sessions", "tokens", "Tokens", { cls: "num" })}${sortTh("billing_sessions", "api", "Direct API $", { cls: "num" })}${sortTh("billing_sessions", "retail", "Market Value $", { cls: "num", html: '<span class="v9-hide-sm">Market Value $</span><span class="v9-show-sm">MKT VALUE</span>' })}</tr>`;
    return `<section id="v9ScopedLedgerCard" class="va-card v9-card v9-bill-card" aria-labelledby="v9BillLedgerTitle"><div class="v9-card-head"><h2 id="v9BillLedgerTitle" class="v9-card-title">Session &amp; Wave Cost Ledger</h2><span class="v9-card-sub">${sub}</span></div><div class="v9-bill-table-scroll" role="region" tabindex="0" aria-label="Session and wave cost ledger"><table class="v9-table booktabs v9-bill-table" data-v9-table="billing_sessions"><thead>${head}</thead><tbody>${body}</tbody></table></div></section>`;
  }

  function bindHostEvents(host) {
    if (!host || (boundHosts && boundHosts.has(host)) || typeof host.addEventListener !== "function") return;
    if (boundHosts) boundHosts.add(host);
    const selectProject = (pid) => {
      if (!pid) return;
      if (typeof lastActions?.onSelectProject === "function") lastActions.onSelectProject(pid, "billing", { view: "billing" });
      else if (typeof V9.CockpitNav?.selectProjectScope === "function") V9.CockpitNav.selectProjectScope(pid, { view: "billing" });
    };
    const onSort = (sortBtn) => {
      const tbl = sortBtn.getAttribute("data-bill-sort") || sortBtn.getAttribute("data-sort-table") || "", col = sortBtn.getAttribute("data-bill-key") || sortBtn.getAttribute("data-sort-key") || "";
      const lbl = String(sortBtn.getAttribute("aria-label") || sortBtn.querySelector?.(".v9-th-lbl")?.textContent || sortBtn.textContent || col).replace(/\s+/g, " ").trim(), next = toggleSort(tbl, col, sortBtn.getAttribute("data-bill-dir"));
      if (lastBundle) render(lastBundle, lastActions);
      const cardEl = tbl === "billing_projects" ? getEl("v9HomeProjectsCard") : null, focusRoot = (cardEl && (!host.contains || !host.contains(cardEl))) ? cardEl : host;
      const nextBtn = tbl && col ? (host.querySelector?.(`[data-sort-table="${tbl}"][data-sort-key="${col}"]`) || host.querySelector?.(`[data-bill-sort="${tbl}"][data-bill-key="${col}"]`) || focusRoot.querySelector?.(`[data-sort-table="${tbl}"][data-sort-key="${col}"]`) || focusRoot.querySelector?.(`[data-bill-sort="${tbl}"][data-bill-key="${col}"]`)) : null;
      if (nextBtn && typeof nextBtn.focus === "function") nextBtn.focus({ preventScroll: true });
      const statusEl = getEl("v9SortStatus"), rows = tbl ? (focusRoot.querySelectorAll?.(`table[data-v9-table="${tbl}"] tbody tr.v9-row-compact`)?.length) : null;
      if (statusEl) statusEl.textContent = `Sorted by ${lbl}, ${next.dir === "asc" ? "ascending" : "descending"}${rows != null ? `, ${rows} rows` : ""}`;
    };
    host.addEventListener("click", (ev) => {
      const t = ev?.target, sortBtn = t?.closest?.("[data-bill-sort]");
      if (sortBtn) { onSort(sortBtn); return; }
      if (t?.closest?.(".v9-proj-rollup-btn, tr[data-bill-rollup]")) {
        projectsExpanded = !projectsExpanded;
        if (lastBundle) render(lastBundle, lastActions);
        const cardEl = getEl("v9HomeProjectsCard"), btn = host.querySelector?.(".v9-proj-rollup-btn") || cardEl?.querySelector?.(".v9-proj-rollup-btn");
        if (btn && typeof btn.focus === "function") btn.focus({ preventScroll: true });
        return;
      }
      const row = t?.closest?.("tr[data-bill-pid]");
      if (row) selectProject(row.getAttribute("data-bill-pid"));
    });
    host.addEventListener("keydown", (ev) => { if (ev.key !== "Enter" && ev.key !== " ") return; const row = ev.target?.closest?.("tr[data-bill-pid]"); if (row) { ev.preventDefault(); selectProject(row.getAttribute("data-bill-pid")); } });
  }

  const DAILY_POOL_CARD_HTML = '<article id="v9BillingDailyPoolCard" class="va-card v9-card v9-bill-card" data-dynamic-pool-card="1" aria-labelledby="v9DailyPoolTitle"><div class="v9-card-head"><div class="v9-analytics-bar-grp"><h2 id="v9DailyPoolTitle" class="v9-card-title">Daily Cost by Model</h2><span id="v9DailyPoolSub" class="v9-card-sub"></span></div></div><div id="v9DailyPoolCostChart" class="v9-echarts-host v9-echarts-host-daily" data-dynamic-pool-chart="1" aria-label="Daily cost chart"></div><div id="v9DailyModelTableWrap" class="v9-daily-model-table-wrap"></div></article>';
  const resolveExternalPoolTarget = (host) => ["v9BillingDailyPoolCard", "v9DailyPoolHost", "v9DailyPoolCostChart"].map(getEl).find((el) => el && el.getAttribute?.("data-dynamic-pool-card") !== "1" && el.getAttribute?.("data-dynamic-pool-chart") !== "1" && (!host || (el !== host && !host.contains?.(el)))) || null;

  function render(bundle, actions) {
    if (!bundle || typeof bundle !== "object") return;
    lastBundle = bundle; if (actions !== undefined) lastActions = actions;
    const isScoped = Boolean(bundle.project_scope), secPair = getEl("v9BillingSecondaryPair"), kpiGrid = getEl("v9BillingKpiGrid"), host = getEl("v9ClientBillingHost");
    if (secPair) { secPair.hidden = isScoped; secPair.classList?.toggle?.("hidden", isScoped); }
    if (kpiGrid?.classList) { kpiGrid.classList.remove("is-two-up"); kpiGrid.classList.add("va-kpi-gauge-grid", "v9-kpi-four-up"); }
    const extTarget = resolveExternalPoolTarget(host), poolPfx = !extTarget && host ? DAILY_POOL_CARD_HTML : "";
    if (isScoped) {
      V9.BillingProjectChart?.dispose?.();
      const pb = bundle.project_billing || buildScopedFallback(bundle);
      if (kpiGrid) kpiGrid.innerHTML = renderScopedKpis(bundle, pb);
      if (host) { host.innerHTML = `${poolPfx}${renderScopedLedgerCard(pb)}`; bindHostEvents(host); }
      V9.BillingUnified?.sync?.(bundle, lastActions);
    } else {
      const bm = V9.BillingMath?.computeBillingModel ? V9.BillingMath.computeBillingModel(bundle) : null;
      if (kpiGrid) kpiGrid.innerHTML = renderHomeKpis(bundle, bm);
      if (host) { host.innerHTML = `${poolPfx}${renderHomeProjectsCard(bundle)}`; bindHostEvents(host); }
      const buTab = V9.BillingUnified?.sync?.(bundle, lastActions);
      V9.BillingProjectChart?.render?.(bundle, { cardEl: getEl("v9HomeProjectsCard") || host?.querySelector?.("#v9HomeProjectsCard") || null, hostEl: getEl("v9ProjectCostOverTimeChart") || host?.querySelector?.("#v9ProjectCostOverTimeChart") || null });
    }
    const poolOpts = extTarget ? (extTarget.id === "v9DailyPoolCostChart" ? { hostEl: extTarget } : { cardEl: extTarget }) : { cardEl: getEl("v9BillingDailyPoolCard") || host?.querySelector?.("#v9BillingDailyPoolCard") || null, hostEl: getEl("v9DailyPoolCostChart") || host?.querySelector?.("#v9DailyPoolCostChart") || null };
    V9.BillingPoolChart?.renderDailyPoolCostChart?.(bundle, poolOpts);
  }

  if (typeof root.addEventListener === "function" && (!V9._v9BillingClientListenersBound || V9._v9BillingClientWin !== root)) {
    V9._v9BillingClientListenersBound = true; V9._v9BillingClientWin = root;
    const onBillingChange = () => { const b = lastBundle || V9.state?.bundle; if (b && (getEl("v9BillingKpiGrid") || getEl("v9ClientBillingHost"))) render(b, lastActions); };
    ["v9-billing-overrides-changed", "v9-billing-changed", "v9-usd-style-changed", "v9-settings-changed", "v9-display-prefs-changed", "v9-budget-changed", "v9-theme-changed", "v9-palette-changed"].forEach((ev) => root.addEventListener(ev, onBillingChange));
    let densityPending = false;
    root.addEventListener("v9-density-changed", () => { const raf = typeof root.requestAnimationFrame === "function" ? root.requestAnimationFrame.bind(root) : (typeof requestAnimationFrame === "function" ? requestAnimationFrame : null); if (!raf) { resizeCharts(); return; } if (!densityPending) { densityPending = true; try { raf(() => { densityPending = false; try { resizeCharts(); } catch (_e) {} }); } catch (_e) { densityPending = false; } } });
  }

  V9.BillingClient = { render, bindHostEvents, buildScopedFallback, formatClientSummaryMarkdown, resizeCharts, dispose };
})(typeof globalThis !== "undefined" ? globalThis : (typeof window !== "undefined" ? window : {}));
