/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 — Client Billing & Cost Attribution View (Home Fleet + Scoped Project) */
((global) => {
  "use strict";
  const root = global && global.window ? global.window : global;
  const V9 = (root.AgyV9 = root.AgyV9 || root.V9 || {});
  if (!root.V9) root.V9 = V9;

  const SORT_DEFAULTS = {
    billing_projects: { key: "retail", dir: "desc" },
    billing_sessions: { key: "updated", dir: "desc" },
    billing_proj_models: { key: "retail", dir: "desc" },
  };
  const sortState = {};
  const boundHosts = typeof WeakSet === "function" ? new WeakSet() : null;
  let lastBundle = null, lastActions = null, projectsExpanded = false;

  const getEl = (id) => (typeof document !== "undefined" && document.getElementById ? document.getElementById(id) : null);
  const esc = (s) => (typeof V9.escHtml === "function" ? V9.escHtml(s) : String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c])));
  const readCss = (k, fb) => (typeof V9.cssVar === "function" ? V9.cssVar(k, fb) : fb);
  const num = (v, fb = 0) => { const n = Number(v); return v !== "" && v != null && typeof v !== "boolean" && Number.isFinite(n) ? n : fb; };
  const round2 = (n) => Math.round(num(n, 0) * 100) / 100;
  const round1 = (n) => Math.round(num(n, 0) * 10) / 10;
  const fmtNum = (n) => (typeof V9.fmtNum === "function" ? V9.fmtNum(n) : Math.round(num(n, 0)).toLocaleString());
  const fmtTok = (v) => {
    if (typeof V9.fmtTok === "function") return V9.fmtTok(v);
    const n = num(v, 0), a = Math.abs(n);
    return a === 0 ? "0" : (a >= 1e9 ? `${(n / 1e9).toFixed(2).replace(/\.00$/, "")}B` : (a >= 1e6 ? `${(n / 1e6).toFixed(1).replace(/\.0$/, "")}M` : (a >= 1e3 ? `${(n / 1e3).toFixed(1).replace(/\.0$/, "")}K` : String(Math.round(n)))));
  };
  const fmtUsd = (v) => (typeof V9.fmtUsd === "function" ? V9.fmtUsd(v) : `$${round2(v).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`);
  const fmtUsd2 = (v) => `$${round2(v).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
  const fmtSignedUsd = (v) => { const n = round2(v); return Math.abs(n) < 0.005 ? fmtUsd(0) : `${n >= 0 ? "+" : "-"}${fmtUsd(Math.abs(n))}`; };
  const fmtBudgetCap = (v) => (typeof V9.fmtBudgetUsd === "function" ? V9.fmtBudgetUsd(v) : (Math.round(num(v) * 100) % 100 === 0 ? `$${Math.round(num(v))}` : fmtUsd2(v)));
  const fmtRate = (v) => { const n = num(v, 0); return `$${n.toFixed(n > 0 && n < 0.1 ? 3 : 2)}`; };
  const safeCol = (c) => (typeof c === "string" && /^(#[0-9a-fA-F]{3,8}|var\(--[a-zA-Z0-9_-]+\)|rgba?\([0-9.,\s%]+\))$/.test(c.trim()) ? c.trim() : "var(--accent-primary, #2563EB)");
  const modelColor = (mk, meta) => safeCol(typeof V9.getModelColor === "function" ? V9.getModelColor(meta || mk, meta?.vendor_family || meta?.pool_key || meta?.pool, meta?.deprecated) : (V9.getSeriesColor ? V9.getSeriesColor(0) : "#2563EB"));
  const seriesColor = (idx) => safeCol(typeof V9.getSeriesColor === "function" ? V9.getSeriesColor(idx) : "#2563EB");

  function resolvePlanInfo(bundle, bm) {
    const bc = bundle?.billing_comparison || {};
    const ovr = typeof V9.QuotaCards?.resolvePlanOverride === "function"
      ? V9.QuotaCards.resolvePlanOverride(bc)
      : (V9.BillingMath?.resolveBillingOverrides ? V9.BillingMath.resolveBillingOverrides(null, bc.credits_purchased_usd) : {});
    const rawProf = ovr?.profile || ovr?.activeProfile || bm?.activeProfile || bc.active_profile || bundle?.quota_and_pools?.active_tier_profile || "ultra-20x";
    if (typeof V9.QuotaCards?.resolvePlanMeta === "function") {
      const meta = V9.QuotaCards.resolvePlanMeta(rawProf, bc.tiers);
      const low = String(meta.planLabel || "").toLowerCase();
      const shortPlan = low.includes("ultra") ? "Ultra" : (low.includes("pro") ? "Pro" : (low.includes("plus") ? "Plus" : meta.planLabel));
      return { ...meta, shortPlan };
    }
    const low = String(rawProf).toLowerCase(), is20 = low.includes("20x"), is5 = !is20 && low.includes("5x"), isPro = !is20 && !is5 && low.includes("pro"), isPlus = !is20 && !is5 && !isPro && low.includes("plus");
    const planLabel = is20 ? "Ultra 20x" : (is5 ? "Ultra 5x" : (isPro ? "AI Pro 1x" : (isPlus ? "AI Plus" : "Ultra 20x")));
    const shortPlan = isPro ? "Pro" : (isPlus ? "Plus" : "Ultra");
    const monthlyUsd = is5 ? 99.99 : (isPro ? 19.99 : (isPlus ? 4.99 : 199.99));
    return { planLabel, shortPlan, monthlyUsd, windowSubUsd: monthlyUsd * Math.max(1, bm?.monthsFactor || 1) };
  }

  function getSort(tid) {
    if (!sortState[tid]) sortState[tid] = { ...(SORT_DEFAULTS[tid] || { key: "retail", dir: "desc" }) };
    return sortState[tid];
  }
  function toggleSort(tid, key, defDir) {
    const cur = getSort(tid);
    if (cur.key === key) cur.dir = cur.dir === "asc" ? "desc" : "asc"; else { cur.key = key; cur.dir = defDir === "asc" ? "asc" : "desc"; }
    sortState[tid] = cur;
    return cur;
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
    return `<th scope="col"${cls}${aria}><button type="button" class="v9-th-sort" data-bill-sort="${esc(tid)}" data-bill-key="${esc(key)}" data-sort-table="${esc(tid)}" data-sort-key="${esc(key)}" data-bill-dir="${opts.type === "text" ? "asc" : "desc"}"><span class="v9-th-lbl">${esc(label)}</span>${SORT_SVG}</button></th>`;
  }
  async function copySummaryText(text) {
    if (!text) return false;
    try {
      if (navigator?.clipboard?.writeText) { await navigator.clipboard.writeText(String(text)); V9.showToast?.("Copied client billing summary"); return true; }
    } catch (_e) { /* fall through to copyText */ }
    return typeof V9.copyText === "function" ? V9.copyText(text, "Copied client billing summary") : false;
  }

  function normalizeRateRow(r) {
    const u = num(r?.uncached_input_tokens), c = num(r?.cached_input_tokens), o = num(r?.output_tokens);
    const tot = num(r?.est_tokens ?? r?.tokens, u + c + o);
    const inTok = u || c || o ? u : Math.round(tot * 0.6), caTok = u || c || o ? c : Math.round(tot * 0.25), outTok = u || c || o ? o : Math.max(0, tot - inTok - caTok);
    const inR = num(r?.input_usd_per_1m, 1.25), caR = num(r?.cached_usd_per_1m, inR * 0.25), outR = num(r?.output_usd_per_1m, 5.0);
    const sav = r?.cache_savings_usd != null ? num(r.cache_savings_usd) : round2((caTok * Math.max(0, inR - caR)) / 1e6);
    const retail = round2(r?.api_retail_usd ?? r?.est_cost_usd ?? r?.window_cost_usd ?? 0);
    return {
      model_key: String(r?.model_key || r?.key || "unknown"),
      label: String(r?.label || r?.short_label || r?.model_key || "Model"),
      pool: String(r?.pool || r?.pool_key || r?.vendor_family || ""),
      pool_key: String(r?.pool_key || (/partner|claude/i.test(String(r?.pool || r?.model_key || "")) ? "partner" : "google")),
      uncached_input_tokens: inTok, cached_input_tokens: caTok, output_tokens: outTok,
      input_usd_per_1m: inR, cached_usd_per_1m: caR, output_usd_per_1m: outR,
      cache_savings_usd: sav, api_retail_usd: retail, deprecated: Boolean(r?.deprecated || r?.is_deprecated),
    };
  }

  function buildScopedFallback(bundle) {
    const b = bundle && typeof bundle === "object" ? bundle : {}, ps = b.project_scope || {};
    const pid = String(ps.project_id || ""), pname = String(ps.project_name || pid || "Project");
    const bm = V9.BillingMath?.computeBillingModel ? V9.BillingMath.computeBillingModel(b) : null;
    const hb = b.home_billing || {}, idxAlloc = hb.fleet_alloc_index?.[pid] || (hb.project_cost_rows || []).find((r) => r && r.project_id === pid) || {};
    const rawModels = [b.model_rate_card, b.model_usage_vs_target, ps.model_breakdown].find((a) => Array.isArray(a) && a.length) || [];
    const modelRateCard = rawModels.map(normalizeRateRow).sort((a, c) => c.api_retail_usd - a.api_retail_usd);
    const rawSessions = Array.isArray(ps.sessions) ? ps.sessions : [];
    const ledger = rawSessions.filter((s) => s && (s.conversation_id || s.short_id)).map((s) => {
      const cid = String(s.conversation_id || s.short_id || ""), tok = num(s.window_tokens ?? s.tokens);
      const u = num(s.uncached_input_tokens, Math.round(tok * 0.6)), c = num(s.cached_input_tokens, Math.round(tok * 0.25));
      const direct = round2(s.direct_api_usd), retail = round2(s.api_retail_value_usd ?? s.window_cost_usd ?? s.cost_usd);
      return {
        conversation_id: cid, short_id: String(s.short_id || cid.slice(0, 8)), title: String(s.title || cid.slice(0, 8)),
        wave_label: String(s.wave_label || s.mode || (String(s.workspace_path || "").includes("/worktrees/") ? "WORKTREE" : "MAIN TREE")),
        updated_at: String(s.last_updated || s.updated_at || ""), last_updated_ts: num(s.last_updated_ts),
        relative_age: String(s.relative_age || ""), steps: num(s.window_steps ?? s.steps), tokens: tok,
        uncached_input_tokens: u, cached_input_tokens: c, output_tokens: num(s.output_tokens, Math.max(0, tok - u - c)),
        cache_hit_pct: u + c > 0 ? round1((c / (u + c)) * 100) : 0, direct_api_usd: direct, api_retail_value_usd: retail,
        cache_savings_usd: round2(s.cache_savings_usd ?? ((c * 1.5) / 1e6)),
      };
    });
    const steps = ledger.reduce((a, r) => a + r.steps, 0) || num(ps.window_steps ?? b.kpis?.window_steps) || rawModels.reduce((a, r) => a + num(r.actual_calls), 0);
    const tokens = ledger.reduce((a, r) => a + r.tokens, 0) || num(ps.window_tokens ?? b.kpis?.window_tokens) || modelRateCard.reduce((a, r) => a + r.uncached_input_tokens + r.cached_input_tokens + r.output_tokens, 0);
    const retail = round2(idxAlloc.api_retail_value_usd ?? (modelRateCard.reduce((a, r) => a + r.api_retail_usd, 0) || ledger.reduce((a, r) => a + r.api_retail_value_usd, 0) || ps.window_cost_usd || b.kpis?.window_cost_usd));
    const sharePct = round1(idxAlloc.pool_share_pct ?? (hb.summary?.api_retail_value_usd > 0 ? Math.min(100, (retail / hb.summary.api_retail_value_usd) * 100) : (retail > 0 || steps > 0 ? 100 : 0)));
    const allocPlan = round2(idxAlloc.allocated_plan_usd ?? ((bm?.activePlanUsd ?? 0) * (sharePct / 100)));
    const allocCred = round2(idxAlloc.allocated_credits_usd ?? ((bm?.creditsPurchasedUsd ?? 0) * (sharePct / 100)));
    const allocShare = round2(idxAlloc.allocated_plan_share_usd ?? (allocPlan + allocCred));
    const directApi = round2(idxAlloc.direct_api_usd ?? ledger.reduce((a, r) => a + r.direct_api_usd, 0));
    const trueCost = round2(allocShare + directApi);
    const uSum = modelRateCard.length ? modelRateCard.reduce((a, r) => a + r.uncached_input_tokens, 0) : ledger.reduce((a, r) => a + r.uncached_input_tokens, 0);
    const cSum = modelRateCard.length ? modelRateCard.reduce((a, r) => a + r.cached_input_tokens, 0) : ledger.reduce((a, r) => a + r.cached_input_tokens, 0);
    const cacheSav = round2(idxAlloc.cache_savings_usd ?? (modelRateCard.length ? modelRateCard.reduce((a, r) => a + r.cache_savings_usd, 0) : ledger.reduce((a, r) => a + r.cache_savings_usd, 0)));
    const sessCount = ledger.length || num(ps.session_count);
    return {
      project_id: pid, project_name: pname, slug: String(ps.slug || pid), pool_share_pct: sharePct,
      api_retail_value_usd: retail, allocated_plan_usd: allocPlan, allocated_credits_usd: allocCred,
      allocated_plan_share_usd: allocShare, direct_api_usd: directApi, true_allocated_cost_usd: trueCost,
      cache_savings_usd: cacheSav, cache_hit_pct: uSum + cSum > 0 ? round1((cSum / (uSum + cSum)) * 100) : 0,
      tokens, session_count: sessCount, steps,
      cost_per_session_usd: sessCount > 0 ? round2(trueCost / sessCount) : 0,
      cost_per_1k_steps_usd: steps > 0 ? round2((trueCost / steps) * 1000) : 0,
      session_cost_ledger: ledger, model_rate_card: modelRateCard,
    };
  }

  function formatClientSummaryMarkdown(bundle, pbArg) {
    const pb = pbArg || bundle?.project_billing || buildScopedFallback(bundle);
    const p = bundle?.period || {}, span = p.start_date && p.end_date ? `${p.start_date} to ${p.end_date}` : (p.label || "Current Window");
    const lines = [
      `# Client Billing Summary — ${pb.project_name || pb.project_id || "Project"}`, `Window: ${span} (${p.label || "Active"})`, "", "## Executive Cost Attribution",
      `- **Project API Retail Value**: ${fmtUsd2(pb.api_retail_value_usd)} (${fmtTok(pb.tokens ?? ((pb.session_cost_ledger || []).reduce((a, r) => a + num(r.tokens), 0)))} tokens, ${num(pb.cache_hit_pct).toFixed(1)}% cached)`,
      `- **True Allocated Project Cost**: ${fmtUsd2(pb.true_allocated_cost_usd)} (${num(pb.pool_share_pct).toFixed(1)}% pool share: Plan Share ${fmtUsd2(pb.allocated_plan_share_usd)} + Direct API ${fmtUsd2(pb.direct_api_usd)})`,
      `- **Prompt Cache Savings**: ${fmtUsd2(pb.cache_savings_usd)} (${num(pb.cache_hit_pct).toFixed(1)}% cache hit rate vs uncached input rates)`,
      `- **Unit Economics**: ${fmtUsd2(pb.cost_per_session_usd)} / session (${fmtNum(pb.session_count)} sessions) | ${fmtUsd2(pb.cost_per_1k_steps_usd)} / 1k steps (${fmtNum(pb.steps)} steps)`,
      "", "## Model Rate Card Breakdown", "| Model | Input | Cached | Output | Price Book ($/1M) | Cache Saved $ | Retail $ |", "| --- | ---: | ---: | ---: | --- | ---: | ---: |",
    ];
    (pb.model_rate_card || []).forEach((m) => lines.push(`| ${m.label || m.model_key} | ${fmtTok(m.uncached_input_tokens)} | ${fmtTok(m.cached_input_tokens)} | ${fmtTok(m.output_tokens)} | ${fmtRate(m.input_usd_per_1m)} / ${fmtRate(m.cached_usd_per_1m)} / ${fmtRate(m.output_usd_per_1m)} | ${fmtUsd2(m.cache_savings_usd)} | ${fmtUsd2(m.api_retail_usd)} |`));
    lines.push("", "## Top Sessions Ledger", "| Updated | Session | Wave | Steps | Tokens | Direct API $ | API Retail $ |", "| --- | --- | --- | ---: | ---: | ---: | ---: |");
    (pb.session_cost_ledger || []).slice(0, 15).forEach((s) => lines.push(`| ${s.relative_age || (s.updated_at ? String(s.updated_at).slice(0, 10) : "—")} | ${s.title || s.short_id} (${s.short_id || ""}) | ${s.wave_label || "MAIN"} | ${fmtNum(s.steps)} | ${fmtTok(s.tokens)} | ${fmtUsd2(s.direct_api_usd)} | ${fmtUsd2(s.api_retail_value_usd)} |`));
    return lines.join("\n");
  }

  function dispose() {
    if (typeof V9.BillingPoolChart?.dispose === "function") V9.BillingPoolChart.dispose();
    if (typeof V9.BillingProjectChart?.dispose === "function") V9.BillingProjectChart.dispose();
    lastBundle = null;
  }

  function resizeCharts() {
    if (typeof V9.BillingPoolChart?.resize === "function") V9.BillingPoolChart.resize();
    if (typeof V9.BillingProjectChart?.resize === "function") V9.BillingProjectChart.resize();
  }

  function kpiCardHtml(opts) {
    const badge = opts.badge ? `<span class="v9-kpi-head-pill v9-bill-kpi-pill" data-mult-ok="${opts.badgeOk ? "true" : "false"}">${esc(opts.badge)}</span>` : "";
    return `<div class="va-kpi-gauge-card v9-kpi-card v9-bill-kpi-card" data-billing-kpi="${esc(opts.key)}" data-state="${esc(opts.state || "nominal")}"><div class="va-kpi-gauge-head v9-bill-kpi-head"><span class="va-kpi-gauge-label v9-bill-kpi-label">${esc(opts.label)}</span>${badge}</div><div class="va-kpi-gauge-val v9-bill-kpi-val v9-mono-num">${esc(opts.value)}</div><div class="va-kpi-gauge-stats v9-kpi-foot v9-bill-kpi-sub"><span>${esc(opts.sub)}</span></div></div>`;
  }

  function computeHomeBillingMetrics(bundle, bmArg) {
    const bm = bmArg || V9.BillingMath?.computeBillingModel?.(bundle) || null;
    const hbSum = bundle?.home_billing?.summary || {}, bc = bundle?.billing_comparison || {};
    if (bm) {
      const retailUsd = round2(bm && bm.estApiOnlyUsd != null ? bm.estApiOnlyUsd : (hbSum.api_retail_value_usd ?? bm.estApiOnlyUsd));
      const planUsd = round2(bm.activePlanUsd), creditsUsd = round2(bm.creditsPurchasedUsd), apiUsd = round2(bm.apiMeteredUsd), actualSpend = round2(bm.actualSpendUsd);
      const netSav = round2(bm && bm.estApiOnlyUsd != null && bm.netSavingsUsd != null ? bm.netSavingsUsd : (retailUsd - actualSpend));
      const savPct = retailUsd > 0 ? (bm.estApiOnlyUsd > 0 && bm.savingsPct != null ? bm.savingsPct : Math.round((netSav / retailUsd) * 100)) : 0;
      const badgeOk = retailUsd === round2(bm.estApiOnlyUsd) ? Boolean(bm.isBreakEvenOrBetter) : (actualSpend > 0 ? netSav >= 0 : retailUsd > 0);
      return { bm, retailUsd, planUsd, creditsUsd, apiUsd, actualSpend, netSav, savPct, badgeOk };
    }
    const effRetail = round2(bc.current_usage_usd ?? bc.api_retail_equivalent_usd ?? hbSum.api_retail_value_usd ?? bc.promo_usd ?? bundle?.kpis?.window_cost_usd ?? 0);
    const stdUsd = round2(bc.standard_usd ?? bc.forecast_usd ?? bc.est_api_retail_usd ?? effRetail);
    const planUsd = round2(hbSum.plan_usd ?? bc.effective_plan_cost_usd ?? bc.active_plan_usd ?? 0);
    const creditsUsd = round2(hbSum.credits_usd ?? bc.credits_purchased_usd ?? 0), apiUsd = round2(hbSum.direct_api_usd ?? bc.api_metered_usd ?? 0);
    const retailUsd = round2(bc.est_api_only_usd ?? (Math.max(effRetail, stdUsd) + apiUsd)), actualSpend = round2(planUsd + creditsUsd + apiUsd), netSav = round2(retailUsd - actualSpend);
    return { bm: null, retailUsd, planUsd, creditsUsd, apiUsd, actualSpend, netSav, savPct: retailUsd > 0 ? Math.round((netSav / retailUsd) * 100) : 0, badgeOk: actualSpend > 0 ? netSav >= 0 : retailUsd > 0 };
  }

  function readGovWindow(gab, winKey, bundle) {
    if (typeof V9.ApiBudget?.readWindowMetrics === "function") return V9.ApiBudget.readWindowMetrics(gab, winKey, bundle);
    const w = gab?.windows?.[winKey] && typeof gab.windows[winKey] === "object" ? gab.windows[winKey] : {};
    const limit = Math.max(0, num(w.limit_usd, 0)), spent = Math.max(0, num(w.spent_usd, 0));
    const over = spent > limit ? round2(spent - limit) : 0;
    const pctUsed = limit > 0 ? Math.min(100, Math.max(0, round1((spent / limit) * 100))) : (spent > 0 ? 100 : 0);
    const headroomOk = w.headroom_ok !== undefined ? Boolean(w.headroom_ok) : (limit <= 0 ? spent <= 0 : spent < limit);
    const state = (limit > 0 && spent >= limit) || (limit <= 0 && spent > 0) ? "fault" : (!headroomOk || pctUsed >= 80 ? "warn" : "nominal");
    return { limit, spent, over, pctUsed, headroomOk, state };
  }

  function resolveGovPill(gab, w5, w7) {
    const raw = String(gab?.state || "").trim(), up = raw.toUpperCase();
    const uncfg = gab?.configured === false || up === "NOT CONFIGURED" || up === "UNCONFIGURED";
    if (typeof V9.ApiBudget?.resolveBudgetPill === "function") {
      const p = V9.ApiBudget.resolveBudgetPill(gab, w5, w7);
      const lbl = uncfg || /not\s*config|unconfig/i.test(String(p?.label || "")) ? "Unconfigured" : String(p?.label || "OK");
      return { state: uncfg ? "idle" : (p?.state || "nominal"), label: lbl, configured: !uncfg };
    }
    if (up === "OVER" || up === "BLOCKED" || up === "BUDGET_LOW" || (!uncfg && (w5.over > 0 || w7.over > 0 || w5.state === "fault" || w7.state === "fault"))) {
      return { state: "crit", label: up === "BLOCKED" ? "BLOCKED" : "OVER", configured: !uncfg };
    }
    if (up === "WARN" || up === "CAUTION" || up === "LOW HEADROOM" || (!uncfg && (!w5.headroomOk || !w7.headroomOk))) {
      return { state: "warn", label: up === "WARN" || up === "CAUTION" ? up : "LOW HEADROOM", configured: !uncfg };
    }
    if (uncfg) return { state: "idle", label: "Unconfigured", configured: false };
    return { state: "nominal", label: raw || "OK", configured: true };
  }

  function resolveCatalogSyncPayload(bundle) {
    const b = bundle && typeof bundle === "object" ? bundle : {};
    const gab = b.gemini_api_budget && typeof b.gemini_api_budget === "object" ? b.gemini_api_budget : {};
    const pc = b.pricing_catalog && typeof b.pricing_catalog === "object" ? b.pricing_catalog : {};
    const sync = b.catalog_sync && typeof b.catalog_sync === "object" ? b.catalog_sync : null;
    if (sync) return sync;
    const ver = String(gab.catalog_version || pc.catalog_version || pc.version || "").trim();
    const rev = pc.catalog_revision ?? null;
    return {
      effective_revision: rev || 1, upstream_revision: rev || 1, local_version: ver || undefined,
      diff: { revision_from: rev || 1, revision_to: rev || 1, updated_at: ver || "bundled", summary_lines: [ver ? `Price Book ${ver}` : "Bundled Price Book"] },
    };
  }

  function renderApiGovCard(bundle, m) {
    const gab = bundle?.gemini_api_budget && typeof bundle.gemini_api_budget === "object" ? bundle.gemini_api_budget : {};
    const w5 = readGovWindow(gab, "5h", bundle), w7 = readGovWindow(gab, "7d", bundle);
    const pill = resolveGovPill(gab, w5, w7);
    const raw7dSpent = gab.windows?.["7d"]?.spent_usd;
    const govSpend = round2(raw7dSpent != null ? w7.spent : (bundle?.home_billing?.summary?.direct_api_usd ?? m.apiUsd ?? 0));
    const drift = (bundle?.model_drift_status && typeof bundle.model_drift_status === "object" ? bundle.model_drift_status : bundle?.billing_comparison?.drift_status) || {};
    const dCount = Math.max(0, Math.round(num(drift.drift_count ?? bundle?.catalog_drift_count, 0)));
    const priceLbl = dCount > 0 ? `Price Book · ${dCount} drift` : "Price Book";
    const barRow = (lbl, w) => {
      const capTxt = w.limit > 0 ? `${fmtUsd2(w.spent)} / ${fmtBudgetCap(w.limit)}` : `${fmtUsd2(w.spent)} / —`;
      const pct = Math.min(100, Math.max(0, num(w.pctUsed, 0)));
      return `<div class="v9-api-gov-bar"><div class="v9-quota-win-row"><span>${esc(lbl)}</span><span class="v9-mono-num">${esc(capTxt)}</span></div><div class="va-kpi-gauge-track is-mini" role="progressbar" aria-valuenow="${Math.round(pct)}" aria-valuemin="0" aria-valuemax="100" aria-label="${esc(lbl)} API spend"><div class="va-kpi-gauge-fill v9-api-gov-fill" data-state="${esc(w.state)}" style="inline-size:${pct.toFixed(1)}%"></div></div></div>`;
    };
    const pillHtml = `<span class="v9-kpi-head-pill v9-bill-kpi-pill" data-mult-ok="${pill.configured && pill.state === "nominal" ? "true" : "false"}" data-gov-state="${esc(pill.state)}">${esc(pill.label)}</span>`;
    return `<div class="va-kpi-gauge-card v9-kpi-card v9-bill-kpi-card" data-billing-kpi="api_gov" data-state="${esc(pill.state)}"><div class="va-kpi-gauge-head v9-bill-kpi-head"><span class="va-kpi-gauge-label v9-bill-kpi-label">API Governance</span>${pillHtml}</div><div class="va-kpi-gauge-val v9-bill-kpi-val v9-mono-num">${esc(fmtUsd2(govSpend))}</div><div class="v9-quota-wk-wrap v9-api-gov-bars">${barRow("5h", w5)}${barRow("7d", w7)}</div><div class="va-kpi-gauge-stats v9-kpi-foot v9-bill-kpi-sub"><button type="button" id="v9ApiPriceBookBtn" class="v9-bill-price-btn">${esc(priceLbl)}</button></div></div>`;
  }

  function renderHomeKpis(bundle, bmArg) {
    const m = computeHomeBillingMetrics(bundle, bmArg), plan = resolvePlanInfo(bundle, m.bm);
    const mult = plan.windowSubUsd > 0 ? m.retailUsd / plan.windowSubUsd : 0;
    const savBadge = m.retailUsd <= 0 ? (m.actualSpend <= 0 ? "No spend" : "0%") : (m.netSav < 0 ? `${Math.round(Math.abs(m.savPct))}% over API` : `${m.savPct}% saved`);
    return [
      kpiCardHtml({ key: "retail", label: "API Retail Equivalent", badge: `${mult.toFixed(1)}x ${plan.shortPlan}`, badgeOk: mult >= 1, value: fmtUsd(m.retailUsd), sub: `${fmtTok(bundle?.kpis?.window_tokens)} tokens · ${plan.planLabel}` }),
      kpiCardHtml({ key: "actual", label: "Your Actual Spend", value: fmtUsd(m.actualSpend), sub: `Plan ${fmtUsd(m.planUsd)} + Credits ${fmtUsd(m.creditsUsd)} + API ${fmtUsd(m.apiUsd)}` }),
      kpiCardHtml({ key: "savings", label: "Net Savings vs API", badge: savBadge, badgeOk: m.badgeOk, value: fmtSignedUsd(m.netSav), sub: "API Retail minus Actual Spend" }),
      renderApiGovCard(bundle, m),
    ].join("");
  }

  function resolveHomeProjectRows(bundle) {
    const raw = bundle?.home_billing?.project_cost_rows;
    if (Array.isArray(raw) && raw.length) return raw;
    const projs = Array.isArray(bundle?.project_hierarchy?.top_projects) ? bundle.project_hierarchy.top_projects : [];
    const totRetail = projs.reduce((a, p) => a + num(p?.window_cost_usd), 0);
    return projs.filter((p) => p && p.project_id).map((p, idx) => {
      const retail = round2(p.window_cost_usd), share = totRetail > 0 ? round1((retail / totRetail) * 100) : 0;
      return {
        project_id: p.project_id, project_name: p.project_name || p.project_id, slug: p.slug || "", color_slot: p.color_slot ?? idx,
        tokens: num(p.window_tokens), cache_hit_pct: 25, direct_api_usd: num(p.direct_api_usd), allocated_plan_share_usd: 0,
        google_pct: p.google_pct, partner_pct: p.partner_pct, api_pct: p.api_pct, pool_breakdown: p.pool_breakdown,
        pct_of_total_cost: share, api_retail_value_usd: retail,
      };
    });
  }

  function renderThreePoolBar(r, pct, col) {
    let sp = V9.CaliperBars?.resolveProjectPoolSplit?.(r);
    if (!sp || !sp.hasPool) {
      const pb = r?.pool_breakdown && typeof r.pool_breakdown === "object" ? r.pool_breakdown : {};
      const g = num(r?.google_pct ?? pb.google_pct ?? pb.google, NaN), p = num(r?.partner_pct ?? pb.partner_pct ?? pb.partner, NaN), a = num(r?.api_pct ?? pb.api_pct ?? pb.api, NaN);
      const vg = Number.isFinite(g) ? Math.max(0, g) : 0, vp = Number.isFinite(p) ? Math.max(0, p) : 0, va = Number.isFinite(a) ? Math.max(0, a) : 0, sum = vg + vp + va;
      if (sum > 0 && (Number.isFinite(g) || Number.isFinite(p) || Number.isFinite(a))) {
        const ng = (vg / sum) * 100, np = (vp / sum) * 100, na = Math.max(0, 100 - ng - np);
        sp = { hasPool: true, g: ng, p: np, a: na, label: `Gemini ${Math.round(ng)}% · Partner ${Math.round(np)}% · API ${Math.round(na)}%` };
      }
    }
    if (!sp?.hasPool) return `<span class="va-inline-bar" role="img" aria-label="${pct.toFixed(1)}% cost"><span class="va-inline-bar-fill" style="inline-size:${pct.toFixed(1)}%;background:${esc(col)}"></span></span>`;
    const seam = "var(--v9-bar-seam, var(--bg-surface))", aria = `${pct.toFixed(1)}% cost (${sp.label})`;
    const segs = [{ cls: "is-gemini", k: "google", w: sp.g, bg: "var(--v9-pool-gemini, #1D4ED8)" }, { cls: "is-partner", k: "partner", w: sp.p, bg: "var(--v9-pool-partner, #6D28D9)" }, { cls: "is-api", k: "api", w: sp.a, bg: "var(--v9-pool-api, var(--v9-api-1, #D97706))" }].filter((x) => x.w > 0.05);
    const spans = segs.map((x, idx) => `<span class="v9-pool-seg ${x.cls}" data-pool="${x.k}" style="flex:0 0 ${x.w.toFixed(2)}%;background:${x.bg}${idx > 0 ? `;border-inline-start:1px solid ${seam}` : ""}"></span>`).join("");
    return `<span class="va-inline-bar" role="img" aria-label="${esc(aria)}" title="${esc(aria)}"><span class="v9-pool-cost-stack v9-pool-split-bar" style="display:inline-flex;align-items:stretch;vertical-align:top;block-size:100%;inline-size:${pct.toFixed(1)}%;border-radius:var(--radius-pill,999px);overflow:hidden">${spans}</span></span>`;
  }

  function resolveProjectSwatchColor(bundle, r, idx, colorMap, seriesIds) {
    const pid = String(r?.project_id || "");
    const mapped = colorMap instanceof Map ? colorMap.get(pid) : (colorMap && typeof colorMap === "object" ? colorMap[pid] : null);
    if (mapped) return safeCol(mapped);
    if (colorMap || (seriesIds && seriesIds.size > 0 && !seriesIds.has(pid))) return "var(--text-muted, #64748B)";
    return typeof V9.getProjectPoolColor === "function" ? V9.getProjectPoolColor(r) : seriesColor(r?.color_slot ?? idx);
  }

  function renderHomeProjectsCard(bundle) {
    const rows = sortRows(resolveHomeProjectRows(bundle), "billing_projects", {
      project: { type: "text", get: (r) => r.project_name || r.project_id },
      pct: (r) => r.pct_of_total_cost, tokens: (r) => r.tokens,
      api: (r) => r.direct_api_usd, plan: (r) => r.allocated_plan_share_usd, retail: (r) => r.api_retail_value_usd,
    });
    const dcp = bundle?.home_billing?.daily_cost_by_project;
    const topN = Math.max(1, Math.round(num(dcp?.top_n, 6))), totalRows = rows.length, hasMore = totalRows > topN;
    const visibleRows = hasMore && !projectsExpanded ? rows.slice(0, topN) : rows;
    let colorMap = typeof V9.BillingProjectChart?.resolveProjectColorMap === "function" ? V9.BillingProjectChart.resolveProjectColorMap(bundle, rows, topN) : null;
    if (colorMap && dcp && ((colorMap instanceof Map && colorMap.size === 0) || (!(colorMap instanceof Map) && typeof colorMap === "object" && Object.keys(colorMap).length === 0))) {
      colorMap = V9.BillingProjectChart.resolveProjectColorMap(dcp, rows, topN);
    }
    const seriesIds = Array.isArray(dcp?.series) ? new Set(dcp.series.map((s) => String(s?.project_id || ""))) : null;
    const body = visibleRows.length ? visibleRows.map((r, i) => {
      const pct = Math.min(100, Math.max(0, num(r.pct_of_total_cost))), col = resolveProjectSwatchColor(bundle, r, i, colorMap, seriesIds);
      return `<tr class="v9-bill-proj-row v9-row-compact" tabindex="0" data-bill-pid="${esc(r.project_id)}"><td><div class="v9-bill-proj-cell"><span class="v9-swatch-dot" style="background:${esc(col)}"></span><span class="v9-bill-proj-name">${esc(r.project_name || r.project_id)}</span></div></td><td class="v9-bar-cell"><span class="v9-inline-share">${renderThreePoolBar(r, pct, col)}<span class="v9-inline-pct">${pct.toFixed(1)}%</span></span></td><td class="num v9-mono-num">${esc(fmtTok(r.tokens))} · ${num(r.cache_hit_pct).toFixed(0)}% cached</td><td class="num v9-mono-num">${esc(fmtUsd2(r.direct_api_usd))}</td><td class="num v9-mono-num">${esc(fmtUsd2(r.allocated_plan_share_usd))}</td><td class="num v9-mono-num v9-bill-retail">${esc(fmtUsd2(r.api_retail_value_usd))}</td></tr>`;
    }).join("") : `<tr><td colspan="6" class="v9-cell-sub">No project billing activity in this window.</td></tr>`;
    const expandBtn = hasMore ? `<div class="v9-bill-projects-toggle"><button type="button" id="v9ProjectsExpandBtn" class="v9-bill-expand-btn" aria-expanded="${projectsExpanded ? "true" : "false"}">${esc(projectsExpanded ? `Collapse to top ${topN}` : `Show all ${totalRows} projects`)}</button></div>` : "";
    const unattr = num(bundle?.home_billing?.unattributed_api_usd ?? bundle?.home_billing?.summary?.unattributed_api_usd);
    const foot = unattr > 0 ? `<div class="v9-bill-foot-note">Includes ${esc(fmtUsd2(unattr))} workstation-level API spend not tied to a single repo.</div>` : "";
    return `<article id="v9HomeProjectsCard" class="va-card v9-card v9-bill-card" aria-labelledby="v9BillProjectsTitle"><div class="v9-card-head"><h2 id="v9BillProjectsTitle" class="v9-card-title">Client &amp; Project Cost Breakdown</h2><span class="v9-card-sub">Click any project to inspect client billing</span></div><div id="v9ProjectCostOverTimeChart" class="v9-echarts-host v9-echarts-host-daily" aria-label="Project cost over time"></div><div class="v9-bill-table-scroll" role="region" tabindex="0" aria-label="Client and project cost breakdown"><table class="v9-table booktabs v9-bill-table" data-v9-table="billing_projects"><thead><tr>${sortTh("billing_projects", "project", "Project", { type: "text" })}${sortTh("billing_projects", "pct", "% Cost")}${sortTh("billing_projects", "tokens", "Tokens & Cache", { cls: "num" })}${sortTh("billing_projects", "api", "Direct API $", { cls: "num" })}${sortTh("billing_projects", "plan", "Plan Share $", { cls: "num" })}${sortTh("billing_projects", "retail", "API Retail $", { cls: "num" })}</tr></thead><tbody>${body}</tbody></table></div>${expandBtn}${foot}</article>`;
  }

  function renderScopedKpis(bundle, pb) {
    const tok = num(pb.tokens ?? (pb.session_cost_ledger || []).reduce((a, r) => a + num(r.tokens), 0)), sessLbl = pb.session_count === 1 ? "session" : "sessions";
    return [
      kpiCardHtml({ key: "proj_retail", label: "Project API Retail Value", value: fmtUsd2(pb.api_retail_value_usd), sub: `${fmtTok(tok)} tokens · ${num(pb.cache_hit_pct).toFixed(1)}% cached · Client list benchmark` }),
      kpiCardHtml({ key: "proj_cost", label: "True Allocated Project Cost", badge: `${num(pb.pool_share_pct).toFixed(1)}% share`, badgeOk: true, value: fmtUsd2(pb.true_allocated_cost_usd), sub: `Plan ${fmtUsd2(pb.allocated_plan_share_usd)} + API ${fmtUsd2(pb.direct_api_usd)}` }),
      kpiCardHtml({ key: "proj_cache", label: "Prompt Cache Savings", badge: `${num(pb.cache_hit_pct).toFixed(1)}% hit`, badgeOk: num(pb.cache_hit_pct) > 0, value: fmtUsd2(pb.cache_savings_usd), sub: "Saved vs uncached input rates" }),
      kpiCardHtml({ key: "proj_unit", label: "Project Unit Economics", badge: `${fmtNum(pb.session_count)} ${sessLbl}`, badgeOk: true, value: `${fmtUsd2(pb.cost_per_session_usd)} / sess`, sub: `Avg ${fmtUsd2(pb.cost_per_1k_steps_usd)} / 1k steps (${fmtNum(pb.steps)} steps)` }),
    ].join("");
  }

  function renderScopedLedgerCard(pb) {
    const rows = sortRows(pb.session_cost_ledger || [], "billing_sessions", {
      updated: (r) => r.last_updated_ts || Date.parse(r.updated_at || "") || 0, title: { type: "text", get: (r) => r.title || r.short_id },
      steps: (r) => r.steps, tokens: (r) => r.tokens, api: (r) => r.direct_api_usd, retail: (r) => r.api_retail_value_usd,
    });
    const body = rows.length ? rows.map((s) => {
      const upd = s.relative_age || (s.updated_at ? String(s.updated_at).slice(0, 10) : "—"), lbl = String(s.wave_label || "");
      const isShared = /shared|read-?only/i.test(lbl), waveType = /worktree/i.test(lbl) ? "worktree" : (isShared ? "shared" : "main");
      const wave = lbl ? `<span class="v9-bill-wave-badge ${isShared ? "v9-shared-badge-quiet" : "v9-wave-badge-quiet"}" data-wave="${isShared ? "shared" : "quiet"}" data-wave-kind="${waveType}">${esc(lbl)}</span>` : "";
      const titleText = s.title || s.short_id, metaLine = `<span class="v9-ledger-mobile-meta">${esc(upd)} · ${esc(fmtNum(s.steps))} steps · ${esc(fmtTok(s.tokens))} · ${esc(fmtUsd2(s.direct_api_usd))} direct · ${esc(fmtUsd2(s.api_retail_value_usd))} retail</span>`;
      return `<tr class="v9-row-compact"><td class="v9-mono-num">${esc(upd)}</td><td><span class="v9-cell-main v9-ledger-title" title="${esc(titleText)}">${esc(titleText)}</span> <code class="v9-bill-id-chip">${esc(s.short_id || "")}</code> ${wave}${metaLine}</td><td class="num v9-mono-num">${esc(fmtNum(s.steps))}</td><td class="num v9-mono-num">${esc(fmtTok(s.tokens))}</td><td class="num v9-mono-num">${esc(fmtUsd2(s.direct_api_usd))}</td><td class="num v9-mono-num v9-bill-retail">${esc(fmtUsd2(s.api_retail_value_usd))}</td></tr>`;
    }).join("") : `<tr><td colspan="6" class="v9-cell-sub">No session billing records in this window.</td></tr>`;
    return `<article class="va-card v9-card v9-bill-card" aria-labelledby="v9BillLedgerTitle"><div class="v9-card-head"><h2 id="v9BillLedgerTitle" class="v9-card-title">Session &amp; Wave Cost Ledger</h2><div class="v9-bill-head-actions"><button type="button" id="v9CopyClientSummaryBtn" class="v9-bill-copy-btn">Copy Client Summary</button></div></div><div class="v9-bill-table-scroll" role="region" tabindex="0" aria-label="Session and wave cost ledger"><table class="v9-table booktabs v9-bill-table" data-v9-table="billing_sessions"><thead><tr>${sortTh("billing_sessions", "updated", "Updated")}${sortTh("billing_sessions", "title", "Session Title & Short ID", { type: "text" })}${sortTh("billing_sessions", "steps", "Steps", { cls: "num" })}${sortTh("billing_sessions", "tokens", "Tokens", { cls: "num" })}${sortTh("billing_sessions", "api", "Direct API $", { cls: "num" })}${sortTh("billing_sessions", "retail", "API Retail Value $", { cls: "num" })}</tr></thead><tbody>${body}</tbody></table></div></article>`;
  }

  function renderScopedRateCard(pb) {
    const rows = sortRows((pb.model_rate_card || []).map(normalizeRateRow), "billing_proj_models", {
      model: { type: "text", get: (r) => r.label }, input: (r) => r.uncached_input_tokens, cached: (r) => r.cached_input_tokens,
      output: (r) => r.output_tokens, price: (r) => r.input_usd_per_1m, saved: (r) => r.cache_savings_usd, retail: (r) => r.api_retail_usd,
    });
    const body = rows.length ? rows.map((m) => {
      const poolLbl = /partner/i.test(m.pool_key || m.pool) ? "Partner" : "Google", rates = `${fmtRate(m.input_usd_per_1m)} / ${fmtRate(m.cached_usd_per_1m)} / ${fmtRate(m.output_usd_per_1m)}`;
      return `<tr class="v9-row-compact"><td><span class="v9-swatch-dot" style="background:${esc(modelColor(m.model_key, m))}"></span><span class="v9-cell-main">${esc(m.label)}</span> <span class="v9-bill-rate-pill">${esc(poolLbl)}</span></td><td class="num v9-mono-num">${esc(fmtTok(m.uncached_input_tokens))}</td><td class="num v9-mono-num">${esc(fmtTok(m.cached_input_tokens))}</td><td class="num v9-mono-num">${esc(fmtTok(m.output_tokens))}</td><td class="num v9-mono-num">${esc(rates)}</td><td class="num v9-mono-num v9-bill-savings">${esc(fmtUsd2(m.cache_savings_usd))}</td><td class="num v9-mono-num v9-bill-retail">${esc(fmtUsd2(m.api_retail_usd))}</td></tr>`;
    }).join("") : `<tr><td colspan="7" class="v9-cell-sub">No model rate card entries in this window.</td></tr>`;
    return `<article class="va-card v9-card v9-bill-card" aria-labelledby="v9BillRateCardTitle"><div class="v9-card-head"><h2 id="v9BillRateCardTitle" class="v9-card-title">Project Model Rate Card Breakdown</h2><span class="v9-card-sub">Token tiers &amp; prompt cache savings</span></div><div class="v9-bill-table-scroll" role="region" tabindex="0" aria-label="Project model rate card breakdown"><table class="v9-table booktabs v9-bill-table" data-v9-table="billing_proj_models"><thead><tr>${sortTh("billing_proj_models", "model", "Model", { type: "text" })}${sortTh("billing_proj_models", "input", "Input", { cls: "num" })}${sortTh("billing_proj_models", "cached", "Cached", { cls: "num" })}${sortTh("billing_proj_models", "output", "Output", { cls: "num" })}${sortTh("billing_proj_models", "price", "Price Book ($/1M)", { cls: "num" })}${sortTh("billing_proj_models", "saved", "Cache Saved $", { cls: "num" })}${sortTh("billing_proj_models", "retail", "Retail Subtotal $", { cls: "num" })}</tr></thead><tbody>${body}</tbody></table></div></article>`;
  }

  function bindKpiEvents(kpiGrid) {
    if (!kpiGrid || (boundHosts && boundHosts.has(kpiGrid)) || typeof kpiGrid.addEventListener !== "function") return;
    if (boundHosts) boundHosts.add(kpiGrid);
    kpiGrid.addEventListener("click", (ev) => {
      if (ev?.target?.closest?.("#v9ApiPriceBookBtn")) {
        V9.CatalogBanner?.openDiffModal?.(resolveCatalogSyncPayload(lastBundle));
      }
    });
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
      const tbl = sortBtn.getAttribute("data-bill-sort") || sortBtn.getAttribute("data-sort-table") || "";
      const col = sortBtn.getAttribute("data-bill-key") || sortBtn.getAttribute("data-sort-key") || "";
      const lbl = String(sortBtn.querySelector?.(".v9-th-lbl")?.textContent || sortBtn.textContent || col).replace(/\s+/g, " ").trim();
      const next = toggleSort(tbl, col, sortBtn.getAttribute("data-bill-dir"));
      if (lastBundle) render(lastBundle, lastActions);
      const nextBtn = tbl && col ? (host.querySelector?.(`[data-sort-table="${tbl}"][data-sort-key="${col}"]`) || host.querySelector?.(`[data-bill-sort="${tbl}"][data-bill-key="${col}"]`)) : null;
      if (nextBtn && typeof nextBtn.focus === "function") nextBtn.focus({ preventScroll: true });
      const statusEl = getEl("v9SortStatus"), rows = tbl ? host.querySelectorAll?.(`table[data-v9-table="${tbl}"] tbody tr.v9-row-compact`)?.length : null;
      if (statusEl) statusEl.textContent = `Sorted by ${lbl}, ${next.dir === "asc" ? "ascending" : "descending"}${rows != null ? `, ${rows} rows` : ""}`;
    };
    host.addEventListener("click", (ev) => {
      const t = ev?.target, sortBtn = t?.closest?.("[data-bill-sort]");
      if (sortBtn) { onSort(sortBtn); return; }
      if (t?.closest?.("#v9ProjectsExpandBtn")) {
        projectsExpanded = !projectsExpanded;
        if (lastBundle) render(lastBundle, lastActions);
        const btn = getEl("v9ProjectsExpandBtn") || host.querySelector?.("#v9ProjectsExpandBtn");
        if (btn && typeof btn.focus === "function") btn.focus({ preventScroll: true });
        return;
      }
      if (t?.closest?.("#v9CopyClientSummaryBtn")) { if (lastBundle) copySummaryText(formatClientSummaryMarkdown(lastBundle)); return; }
      const row = t?.closest?.("tr[data-bill-pid]");
      if (row) selectProject(row.getAttribute("data-bill-pid"));
    });
    host.addEventListener("keydown", (ev) => {
      if (ev.key !== "Enter" && ev.key !== " ") return;
      const row = ev.target?.closest?.("tr[data-bill-pid]");
      if (row) { ev.preventDefault(); selectProject(row.getAttribute("data-bill-pid")); }
    });
  }

  const DAILY_POOL_CARD_HTML = '<article id="v9BillingDailyPoolCard" class="va-card v9-card v9-bill-card" data-dynamic-pool-card="1" aria-labelledby="v9DailyPoolTitle"><div class="v9-card-head"><div class="v9-analytics-bar-grp"><h2 id="v9DailyPoolTitle" class="v9-card-title">Daily Cost by Model</h2><span id="v9DailyPoolSub" class="v9-card-sub"></span></div></div><div id="v9DailyPoolCostChart" class="v9-echarts-host v9-echarts-host-daily" data-dynamic-pool-chart="1" aria-label="Daily cost chart"></div><div id="v9DailyModelTableWrap" class="v9-daily-model-table-wrap"></div></article>';

  function resolveExternalPoolTarget(host) {
    const ids = ["v9BillingDailyPoolCard", "v9DailyPoolHost", "v9DailyPoolCostChart"];
    for (let i = 0; i < ids.length; i += 1) {
      const el = getEl(ids[i]);
      if (el && el.getAttribute?.("data-dynamic-pool-card") !== "1" && el.getAttribute?.("data-dynamic-pool-chart") !== "1" && (!host || (el !== host && !host.contains?.(el)))) return el;
    }
    return null;
  }

  function render(bundle, actions) {
    if (!bundle || typeof bundle !== "object") return;
    lastBundle = bundle;
    if (actions !== undefined) lastActions = actions;
    const isScoped = Boolean(bundle.project_scope);
    const secPair = getEl("v9BillingSecondaryPair"), kpiGrid = getEl("v9BillingKpiGrid"), host = getEl("v9ClientBillingHost");
    if (secPair) { secPair.hidden = isScoped; secPair.classList?.toggle?.("hidden", isScoped); }
    if (kpiGrid?.classList) { kpiGrid.classList.remove("is-two-up"); kpiGrid.classList.add("va-kpi-gauge-grid", "v9-kpi-four-up"); }
    const extTarget = resolveExternalPoolTarget(host), poolPfx = !extTarget && host ? DAILY_POOL_CARD_HTML : "";
    if (isScoped) {
      if (typeof V9.BillingProjectChart?.dispose === "function") V9.BillingProjectChart.dispose();
      const pb = bundle.project_billing || buildScopedFallback(bundle);
      if (kpiGrid) { kpiGrid.innerHTML = renderScopedKpis(bundle, pb); bindKpiEvents(kpiGrid); }
      if (host) { host.innerHTML = `${poolPfx}${renderScopedLedgerCard(pb)}${renderScopedRateCard(pb)}`; bindHostEvents(host); }
    } else {
      const bm = V9.BillingMath?.computeBillingModel ? V9.BillingMath.computeBillingModel(bundle) : null;
      if (kpiGrid) { kpiGrid.innerHTML = renderHomeKpis(bundle, bm); bindKpiEvents(kpiGrid); }
      if (host) { host.innerHTML = `${poolPfx}${renderHomeProjectsCard(bundle)}`; bindHostEvents(host); }
      const projCard = getEl("v9HomeProjectsCard") || host?.querySelector?.("#v9HomeProjectsCard") || null;
      const projHost = getEl("v9ProjectCostOverTimeChart") || host?.querySelector?.("#v9ProjectCostOverTimeChart") || null;
      V9.BillingProjectChart?.render?.(bundle, { cardEl: projCard, hostEl: projHost });
    }
    const poolOpts = extTarget ? (extTarget.id === "v9DailyPoolCostChart" ? { hostEl: extTarget } : { cardEl: extTarget })
      : { cardEl: getEl("v9BillingDailyPoolCard") || host?.querySelector?.("#v9BillingDailyPoolCard") || null, hostEl: getEl("v9DailyPoolCostChart") || host?.querySelector?.("#v9DailyPoolCostChart") || null };
    V9.BillingPoolChart?.renderDailyPoolCostChart?.(bundle, poolOpts);
  }

  if (typeof root.addEventListener === "function" && !V9._v9BillingClientListenersBound) {
    V9._v9BillingClientListenersBound = true;
    const onBillingChange = () => { const b = lastBundle || V9.state?.bundle; if (b && (getEl("v9BillingKpiGrid") || getEl("v9ClientBillingHost"))) render(b, lastActions); };
    ["v9-billing-overrides-changed", "v9-billing-changed", "v9-usd-style-changed", "v9-settings-changed", "v9-display-prefs-changed", "v9-budget-changed", "v9-theme-changed", "v9-palette-changed"].forEach((ev) => root.addEventListener(ev, onBillingChange));
  }

  V9.BillingClient = { render, buildScopedFallback, formatClientSummaryMarkdown, resizeCharts, dispose };
})(typeof globalThis !== "undefined" ? globalThis : (typeof window !== "undefined" ? window : {}));
