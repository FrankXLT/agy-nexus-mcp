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

  function decorate(bundle) {
    if (!bundle || typeof bundle !== "object") return bundle;
    bundle.gemini_api_budget = buildDemoBudget();
    bundle.run_advisor = buildDemoRunAdvisor(bundle);
    bundle.pool_split_recent = buildDemoPoolSplitRecent();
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
