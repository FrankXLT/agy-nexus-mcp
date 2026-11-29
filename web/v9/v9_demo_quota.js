/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 — Synthetic Demo Data for Live Quota, API Budget, Run Advisor & Pool Split */
(() => {
  const V9 = (window.AgyV9 = window.AgyV9 || {});
  const DEFAULT_LIMITS = { "5h": 5, "7d": 20, "28d": 70 };
  const DEMO_SPENT = { "5h": 0.12, "7d": 3.45, "28d": 14.8 };
  let activeLimits = Object.assign({}, DEFAULT_LIMITS);

  const round2 = (v) => Math.round(Number(v || 0) * 100) / 100;

  function normalizeLimit(val, fallback) {
    const n = Number(val);
    return Number.isFinite(n) && n >= 0 ? round2(n) : fallback;
  }

  function getLimits() {
    return Object.assign({}, activeLimits);
  }

  function setLimits(next) {
    if (!next || typeof next !== "object") return buildDemoBudget();
    activeLimits = {
      "5h": normalizeLimit(next["5h"], activeLimits["5h"]),
      "7d": normalizeLimit(next["7d"], activeLimits["7d"]),
      "28d": normalizeLimit(next["28d"], activeLimits["28d"]),
    };
    return buildDemoBudget();
  }

  function resetLimits() {
    activeLimits = Object.assign({}, DEFAULT_LIMITS);
    return buildDemoBudget();
  }

  // Demo spend events as [elapsed_pct, usd] across each rolling window; cumulative sums equal DEMO_SPENT.
  const DEMO_EVENTS = {
    "5h": [[22, 0.04], [47, 0.05], [81, 0.03]],
    "7d": [[9, 0.55], [21, 0.4], [34, 0.9], [52, 0.35], [68, 0.75], [88, 0.5]],
  };

  function buildDemoSeries(wk, limit) {
    const evs = DEMO_EVENTS[wk] || [];
    const pts = [{ elapsed_pct: 0, remaining_usd: limit }];
    let used = 0;
    evs.forEach(([el, usd]) => {
      used += usd;
      pts.push({ elapsed_pct: el, remaining_usd: Math.max(0, round2(limit - used)) });
    });
    pts.push({ elapsed_pct: 100, remaining_usd: Math.max(0, round2(limit - used)) });
    return pts;
  }

  function buildDemoBudget() {
    const windows = {};
    let allOk = true;
    ["5h", "7d", "28d"].forEach((wk) => {
      const limit = normalizeLimit(activeLimits[wk], DEFAULT_LIMITS[wk]);
      const spent = DEMO_SPENT[wk];
      const headroom = Math.max(0, round2(limit - spent));
      const headroomOk = limit <= 0 ? spent <= 0 : headroom > limit * 0.15;
      if (!headroomOk) allOk = false;
      windows[wk] = {
        limit_usd: limit,
        spent_usd: spent,
        headroom_usd: headroom,
        headroom_ok: headroomOk,
      };
      if (wk !== "28d") windows[wk].series = buildDemoSeries(wk, limit);
    });
    return {
      state: allOk ? "OK" : "LOW HEADROOM",
      configured: true,
      windows,
    };
  }

  function buildDemoRunAdvisor(bundle) {
    const qp = (bundle && bundle.quota_and_pools) || {};
    const gWk = qp.pools && qp.pools.google && qp.pools.google.bucket_weekly;
    const gRem = gWk && gWk.remaining_pct != null ? Number(gWk.remaining_pct) : 55.3;
    const lowGoogle = Number.isFinite(gRem) && gRem < 35;
    if (lowGoogle) {
      return {
        recommended_setup: {
          pool: "Partner",
          model: "Claude Sonnet 5.5",
          ide_mode: "Tab 2 · Strike-Force",
          why: "Google weekly headroom is below 35% while Partner weekly remains healthy.",
        },
        launch_card: [
          "Tab 2 (Partner 1x) · Claude Sonnet 5.5",
          "Mode: Primary implementation + cross-family /dual-review",
          "Keep Google 20x reserved for high-step scaffolding.",
        ].join("\n"),
      };
    }
    return {
      recommended_setup: {
        pool: "Google",
        model: "Gemini 4 Carbon",
        ide_mode: "Tab 1 · 20x Workhorse",
        why: "Google 5h and 7d quotas are healthy; preserve Partner 1x weekly pool for Strike-2 escalations.",
      },
      launch_card: [
        "Tab 1 (Google 20x) · Gemini 4 Carbon",
        "Delegate coding passes to hydrogen-surgeon / flash-surgeon (1-2 owned files).",
        "Run Intra-Google /dual-review (argon-sentinel + carbon-sentinel) at 0% Partner cost.",
      ].join("\n"),
    };
  }

  function buildDemoPoolSplitRecent() {
    return {
      live: true,
      "5h": {
        steps: { google_pct: 92.4, partner_pct: 7.6 },
        tokens: { google_pct: 91.0, partner_pct: 9.0 },
        cost: { google_pct: 68.5, partner_pct: 31.5 },
      },
      "7d": {
        steps: { google_pct: 89.8, partner_pct: 10.2 },
        tokens: { google_pct: 88.2, partner_pct: 11.8 },
        cost: { google_pct: 61.0, partner_pct: 39.0 },
      },
    };
  }

  const DEMO_ERR_MODELS = { carbon: 3, hydrogen: 6, neon: 1, claude_sonnet_5_5: 5 };

  function buildDemoErrors(bundle) {
    const rows = Array.isArray(bundle.model_usage_vs_target) ? bundle.model_usage_vs_target : [];
    rows.forEach((r) => {
      const ec = DEMO_ERR_MODELS[r.model_key] || 0;
      const ac = Number(r.actual_calls || 0);
      r.error_count = ec;
      r.error_rate_pct = ac > 0 ? Math.round((ec / ac) * 10000) / 100 : 0;
    });
    const totalCalls = Math.max(1, Number((bundle.kpis && bundle.kpis.window_steps) || rows.reduce((s, r) => s + Number(r.actual_calls || 0), 0) || 1));
    // Per-category counts, sources, top models, and hours-ago last-seen (deterministic).
    const spec = [
      { key: "rate_limit_429", label: "Rate Limit (429)", count: 6, sources: ["ide_quota_gate"], top: [["claude_sonnet_5_5", "Sonnet 5.5", 4], ["carbon", "Carbon 4", 2]], ago: 3 },
      { key: "provider_overload_5xx", label: "Provider Overload (5xx)", count: 3, sources: ["gemini_api", "ide_transcript"], top: [["hydrogen", "Hydrogen 4", 3]], ago: 20 },
      { key: "timeout_stream_drop", label: "Timeout or Stream Drop", count: 4, sources: ["ide_session", "launcher"], top: [["hydrogen", "Hydrogen 4", 3], ["neon", "Neon 4", 1]], ago: 7 },
      { key: "context_token_limit", label: "Context or Token Limit", count: 2, sources: ["ide_transcript"], top: [["carbon", "Carbon 4", 1], ["claude_sonnet_5_5", "Sonnet 5.5", 1]], ago: 52 },
      { key: "auth_budget_offline", label: "Auth, Budget or Offline Gate", count: 1, sources: ["gemini_api_budget"], top: [["hydrogen", "Hydrogen 4", 1]], ago: 30 },
    ];
    const total = spec.reduce((s, c) => s + c.count, 0);
    const nowSec = Date.now() / 1000;
    const days = 30;
    const daily = [];
    for (let i = days - 1; i >= 0; i -= 1) {
      const d = new Date(Date.now() - i * 86400000);
      const row = { date: d.toISOString().slice(0, 10), total: 0 };
      spec.forEach((c, ci) => {
        const v = ((i * 7 + ci * 5 + c.count) % 11) < c.count ? 1 + ((i + ci) % 2) : 0;
        row[c.key] = v;
        row.total += v;
      });
      daily.push(row);
    }
    bundle.error_summary = {
      demo: true,
      total_errors: total, total_calls: totalCalls,
      success_rate_pct: Math.round((1 - total / (totalCalls + total)) * 10000) / 100,
      daily_stacked: daily,
      by_category: spec.map((c) => ({
        key: c.key, label: c.label, count: c.count, pct_of_calls: Math.round((c.count / totalCalls) * 10000) / 100,
        sources: c.sources,
        top_models: c.top.map(([mk, lb, ct]) => ({ model_key: mk, label: lb, count: ct })),
        last_seen_ts: nowSec - c.ago * 3600, last_5h: 0, last_7d: c.count,
      })),
      by_model: {},
    };
  }

  function decorate(bundle) {
    if (!bundle || typeof bundle !== "object") return bundle;
    bundle.gemini_api_budget = buildDemoBudget();
    bundle.run_advisor = buildDemoRunAdvisor(bundle);
    bundle.pool_split_recent = buildDemoPoolSplitRecent();
    buildDemoErrors(bundle);
    return bundle;
  }

  V9.DemoQuota = {
    DEFAULT_LIMITS,
    getLimits,
    setLimits,
    resetLimits,
    buildDemoBudget,
    buildDemoRunAdvisor,
    buildDemoPoolSplitRecent,
    decorate,
  };
})();
