/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 — Synthetic Demo Data for Live Quota, API Budget, Pacer & Pool Split */
(() => {
  const V9 = (window.AgyV9 = window.AgyV9 || {});
  const DEFAULT_LIMITS = { "5h": 5, "7d": 20, "28d": 70 };
  const DEMO_SPENT = { "5h": 0.12, "7d": 3.45, "28d": 14.8 };
  const DEMO_EVENTS = {
    "5h": [[22, 0.04], [47, 0.05], [81, 0.03]],
    "7d": [[9, 0.55], [21, 0.4], [34, 0.9], [52, 0.35], [68, 0.75], [88, 0.5]],
  };
  const DEMO_ERR_MODELS = { carbon: 3, hydrogen: 6, neon: 1, claude_sonnet_5_5: 5 };
  let activeLimits = Object.assign({}, DEFAULT_LIMITS);

  const round2 = (v) => Math.round(Number(v || 0) * 100) / 100;
  const round3 = (v) => Math.round(Number(v || 0) * 1000) / 1000;
  const clampPct = (v) => (Number.isFinite(Number(v)) ? round2(Math.max(0, Math.min(100, Number(v)))) : 0);

  function normalizeLimit(val, fallback) {
    const n = Number(val);
    return Number.isFinite(n) && n >= 0 ? round2(n) : fallback;
  }

  function getLimits() { return Object.assign({}, activeLimits); }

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

  function buildDemoSeries(wk, limit) {
    const pts = [{ elapsed_pct: 0, remaining_usd: limit }];
    let used = 0;
    (DEMO_EVENTS[wk] || []).forEach(([el, usd]) => {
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
      windows[wk] = { limit_usd: limit, spent_usd: spent, headroom_usd: headroom, headroom_ok: headroomOk };
      if (wk !== "28d") windows[wk].series = buildDemoSeries(wk, limit);
    });
    return { state: allOk ? "OK" : "LOW HEADROOM", configured: true, windows };
  }

  function buildDemoRunAdvisor(bundle) {
    const gWk = bundle?.quota_and_pools?.pools?.google?.bucket_weekly;
    const gRem = gWk && gWk.remaining_pct != null ? Number(gWk.remaining_pct) : 55.3;
    if (Number.isFinite(gRem) && gRem < 35) {
      return {
        recommended_setup: {
          pool: "Partner", model: "Claude Sonnet 5.5", ide_mode: "Tab 2 · Strike-Force",
          why: "Google weekly headroom is below 35% while Partner weekly remains healthy.",
        },
        launch_card: "Tab 2 (Partner 1x) · Claude Sonnet 5.5\nMode: Primary implementation + cross-family /dual-review\nKeep Google 20x reserved for high-step scaffolding.",
      };
    }
    return {
      recommended_setup: {
        pool: "Google", model: "Gemini 4 Carbon", ide_mode: "Tab 1 · 20x Workhorse",
        why: "Google 5h and 7d quotas are healthy; preserve Partner 1x weekly pool for Strike-2 escalations.",
      },
      launch_card: "Tab 1 (Google 20x) · Gemini 4 Carbon\nDelegate coding passes to hydrogen-surgeon / flash-surgeon (1-2 owned files).\nRun Intra-Google /dual-review (argon-sentinel + carbon-sentinel) at 0% Partner cost.",
    };
  }

  function buildDemoPoolSplitRecent() {
    return {
      live: true,
      "5h": { steps: { google_pct: 92.4, partner_pct: 7.6 }, tokens: { google_pct: 91.0, partner_pct: 9.0 }, cost: { google_pct: 68.5, partner_pct: 31.5 } },
      "7d": { steps: { google_pct: 89.8, partner_pct: 10.2 }, tokens: { google_pct: 88.2, partner_pct: 11.8 }, cost: { google_pct: 61.0, partner_pct: 39.0 } },
    };
  }

  function makeIdealCurve(winHours) {
    return [
      { elapsed_hours: 0, elapsed_pct: 0, remaining_pct: 100, used_pct: 0 },
      { elapsed_hours: round3(winHours), elapsed_pct: 100, remaining_pct: 0, used_pct: 100 },
    ];
  }

  function buildDemoCurve(el, rem, winHours, nowSec, isSteady) {
    if (el <= 0.2) {
      const e0 = clampPct(el);
      return [{ ts: round3(nowSec), elapsed_hours: round3((e0 / 100) * winHours), elapsed_pct: e0, remaining_pct: rem, used_pct: round2(100 - rem) }];
    }
    const startEl = isSteady ? 0 : round2(Math.min(el * 0.08, 4));
    const xF = [0, 0.16, 0.35, 0.56, 0.79, 1.0];
    const yW = isSteady ? xF : [0, 0.11, 0.31, 0.54, 0.81, 1.0];
    return xF.map((f, i) => {
      const ptEl = clampPct(startEl + (el - startEl) * f);
      const ptRem = clampPct(100 - (100 - rem) * yW[i]);
      return {
        ts: round3(nowSec - ((el - ptEl) / 100) * winHours * 3600),
        elapsed_hours: round3((ptEl / 100) * winHours),
        elapsed_pct: ptEl,
        remaining_pct: ptRem,
        used_pct: round2(100 - ptRem),
      };
    });
  }

  function buildDemoPacerBucket(spec, rawBkt, nowMs) {
    const winH = spec.winSec / 3600;
    const rawRem = rawBkt?.remaining_pct != null ? Number(rawBkt.remaining_pct) : (rawBkt?.used_pct != null ? 100 - Number(rawBkt.used_pct) : spec.defRem);
    const rem = clampPct(rawRem);
    const hasReset = rawBkt ? Boolean(rawBkt.has_active_reset || rem < 99.9) : spec.defReset;
    const standby = !hasReset && rem >= 99.9;
    const ideal = makeIdealCurve(winH);
    const closed = spec.closed || [];
    if (standby) {
      return {
        id: spec.id, label: spec.label, pool: spec.pool, window: spec.win, window_seconds: spec.winSec, window_hours: round2(winH),
        cycle_state: "STANDBY", standby: true, cold_start: false, early_refill_detected: false, sample_count: 0,
        reset_time: null, elapsed_hours: 0, elapsed_pct: 0, remaining_pct: 100, active_pace_pct_per_day: null,
        active_curve: [], ideal_curve: ideal, closed_cycles: closed,
      };
    }
    const el = clampPct(rawBkt?.elapsed_pct != null ? rawBkt.elapsed_pct : spec.defEl);
    const resetTime = rawBkt?.reset_time || new Date(nowMs + ((100 - el) / 100) * spec.winSec * 1000).toISOString();
    const curve = rem >= 99.9
      ? buildDemoCurve(el, rem, winH, nowMs / 1000, true).slice(-1)
      : buildDemoCurve(el, rem, winH, nowMs / 1000, spec.steady);
    const coldStart = Boolean(rawBkt?.cold_start) || curve.length < 2;
    const first = curve[0], last = curve[curve.length - 1];
    const dtDays = curve.length >= 2 ? (last.elapsed_hours - first.elapsed_hours) / 24 : 0;
    const pace = !coldStart && dtDays > 0 ? round2(Math.max(0, first.remaining_pct - last.remaining_pct) / dtDays) : null;
    return {
      id: spec.id, label: spec.label, pool: spec.pool, window: spec.win, window_seconds: spec.winSec, window_hours: round2(winH),
      cycle_state: coldStart ? "COLD_START" : "ACTIVE", standby: false, cold_start: coldStart,
      early_refill_detected: Boolean(rawBkt?.early_refill_detected),
      sample_count: curve.length, reset_time: resetTime, elapsed_hours: round3((el / 100) * winH), elapsed_pct: el,
      remaining_pct: rem, active_pace_pct_per_day: pace, active_curve: curve, ideal_curve: ideal, closed_cycles: closed,
    };
  }

  function buildDemoPacerPayload(bundle) {
    const pools = bundle?.quota_and_pools?.pools || {};
    const nowMs = Math.floor(Date.now() / 60000) * 60000;
    const pwClosed = [{
      cycle_id: "demo-pw-early-1", closed_reason: "early_refill", early_refill: true,
      closed_elapsed_hours: 102.4, closed_elapsed_pct: 61.0, sample_count: 4, active_pace_pct_per_day: 6.4,
      active_curve: [
        { elapsed_hours: 0, elapsed_pct: 0, remaining_pct: 100 },
        { elapsed_hours: 48, elapsed_pct: 28.6, remaining_pct: 91.5 },
        { elapsed_hours: 102.4, elapsed_pct: 61.0, remaining_pct: 83.7 },
      ],
    }];
    const specs = [
      [{ id: "google_5h", label: "Gemini 5h", pool: "google", win: "5h", winSec: 18000, defEl: 42.7, defRem: 85.8, defReset: true, steady: false }, pools.google?.bucket_5h],
      [{ id: "claude_5h", label: "Partner 5h", pool: "claude", win: "5h", winSec: 18000, defEl: 0, defRem: 100, defReset: false, steady: true }, pools.claude?.bucket_5h],
      [{ id: "google_weekly", label: "Gemini 7d", pool: "google", win: "7d", winSec: 604800, defEl: 41.1, defRem: 55.3, defReset: true, steady: true }, pools.google?.bucket_weekly],
      [{ id: "claude_weekly", label: "Partner 7d", pool: "claude", win: "7d", winSec: 604800, defEl: 41.1, defRem: 81.5, defReset: true, steady: true, closed: pwClosed }, pools.claude?.bucket_weekly],
    ];
    const windows = { "5h": [], "7d": [] }, buckets = {};
    specs.forEach(([spec, rawBkt]) => {
      const entry = buildDemoPacerBucket(spec, rawBkt, nowMs);
      windows[spec.win].push(entry);
      buckets[spec.id] = entry;
    });
    return { ok: true, schema_version: 1, retention_days: 35, generated_at: new Date(nowMs).toISOString(), generated_epoch: round3(nowMs / 1000), windows, buckets };
  }

  function buildDemoErrors(bundle) {
    const rows = Array.isArray(bundle.model_usage_vs_target) ? bundle.model_usage_vs_target : [];
    rows.forEach((r) => {
      const ec = DEMO_ERR_MODELS[r.model_key] || 0;
      const ac = Number(r.actual_calls || 0);
      r.error_count = ec;
      r.error_rate_pct = ac > 0 ? Math.round((ec / ac) * 10000) / 100 : 0;
    });
    const totalCalls = Math.max(1, Number((bundle.kpis && bundle.kpis.window_steps) || rows.reduce((s, r) => s + Number(r.actual_calls || 0), 0) || 1));
    const spec = [
      { key: "rate_limit_429", label: "Rate Limit (429)", count: 6, sources: ["ide_quota_gate"], top: [["claude_sonnet_5_5", "Sonnet 5.5", 4], ["carbon", "Carbon 4", 2]], ago: 3 },
      { key: "provider_overload_5xx", label: "Provider Overload (5xx)", count: 3, sources: ["gemini_api", "ide_transcript"], top: [["hydrogen", "Hydrogen 4", 3]], ago: 20 },
      { key: "timeout_stream_drop", label: "Timeout or Stream Drop", count: 4, sources: ["ide_session", "launcher"], top: [["hydrogen", "Hydrogen 4", 3], ["neon", "Neon 4", 1]], ago: 7 },
      { key: "context_token_limit", label: "Context or Token Limit", count: 2, sources: ["ide_transcript"], top: [["carbon", "Carbon 4", 1], ["claude_sonnet_5_5", "Sonnet 5.5", 1]], ago: 52 },
      { key: "auth_budget_offline", label: "Auth, Budget or Offline Gate", count: 1, sources: ["gemini_api_budget"], top: [["hydrogen", "Hydrogen 4", 1]], ago: 30 },
    ];
    const total = spec.reduce((s, c) => s + c.count, 0), nowSec = Date.now() / 1000, daily = [];
    for (let i = 29; i >= 0; i -= 1) {
      const row = { date: new Date(Date.now() - i * 86400000).toISOString().slice(0, 10), total: 0 };
      spec.forEach((c, ci) => { const v = ((i * 7 + ci * 5 + c.count) % 11) < c.count ? 1 + ((i + ci) % 2) : 0; row[c.key] = v; row.total += v; });
      daily.push(row);
    }
    bundle.error_summary = {
      demo: true, total_errors: total, total_calls: totalCalls,
      success_rate_pct: Math.round((1 - total / (totalCalls + total)) * 10000) / 100,
      daily_stacked: daily,
      by_category: spec.map((c) => ({ key: c.key, label: c.label, count: c.count, pct_of_calls: Math.round((c.count / totalCalls) * 10000) / 100, sources: c.sources, top_models: c.top.map(([mk, lb, ct]) => ({ model_key: mk, label: lb, count: ct })), last_seen_ts: nowSec - c.ago * 3600, last_5h: 0, last_7d: c.count })),
      by_model: {},
    };
  }

  function decorate(bundle) {
    if (!bundle || typeof bundle !== "object") return bundle;
    bundle.gemini_api_budget = buildDemoBudget();
    bundle.run_advisor = buildDemoRunAdvisor(bundle);
    bundle.pool_split_recent = buildDemoPoolSplitRecent();
    buildDemoErrors(bundle);
    if (V9.state && V9.state.demoMode) V9.state.pacerData = buildDemoPacerPayload(bundle);
    return bundle;
  }

  V9.DemoQuota = {
    DEFAULT_LIMITS, getLimits, setLimits, resetLimits, buildDemoBudget,
    buildDemoRunAdvisor, buildDemoPoolSplitRecent, buildDemoPacerPayload, decorate,
  };
})();
