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
    const f1 = isSteady && el > 5 ? Math.min(0.16, 4 / el) : 0.16;
    const xF = [0, f1, 0.35, 0.56, 0.79, 1.0];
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

  const DEMO_ERR_SPEC = [
    { key: "rate_limit_429", label: "Rate Limit (429)", count: 6, sources: ["ide_quota_gate"], top: [["claude_sonnet_5_5", "Sonnet 5.5", 4], ["carbon", "Carbon 4", 2]], ago: 3 },
    { key: "provider_overload_5xx", label: "Provider Overload (5xx)", count: 3, sources: ["gemini_api", "ide_transcript"], top: [["hydrogen", "Hydrogen 4", 3]], ago: 20 },
    { key: "timeout_stream_drop", label: "Timeout or Stream Drop", count: 4, sources: ["ide_session", "launcher"], top: [["hydrogen", "Hydrogen 4", 3], ["neon", "Neon 4", 1]], ago: 7 },
    { key: "context_token_limit", label: "Context or Token Limit", count: 2, sources: ["ide_transcript"], top: [["carbon", "Carbon 4", 1], ["claude_sonnet_5_5", "Sonnet 5.5", 1]], ago: 52 },
    { key: "auth_budget_offline", label: "Auth, Budget or Offline Gate", count: 1, sources: ["gemini_api_budget"], top: [["hydrogen", "Hydrogen 4", 1]], ago: 30 },
  ];

  const DEMO_BIN_SPECS = [
    {
      id: "google_5h", label: "Gemini 5h", pool: "google", win: "5h", winH: 5,
      avg: [97.4, 93.8, 89.2, 85.6, 81.4, 76.9, 71.5, 65.8, 59.4, 53.2],
      min: [91.0, 84.5, 76.0, 68.4, 61.2, 54.0, 46.8, 39.5, 31.2, 24.0],
      max: [100.0, 99.2, 97.6, 95.8, 93.4, 90.5, 87.2, 83.6, 79.8, 75.4],
      cnt: [16, 15, 14, 14, 13, 12, 11, 10, 9, 8],
    },
    {
      id: "google_weekly", label: "Gemini 7d", pool: "google", win: "7d", winH: 168,
      avg: [96.2, 88.4, 79.1, 69.5, 58.8, 49.2, 40.6, 33.4, 27.1, 21.8],
      min: [89.5, 76.2, 64.0, 52.8, 41.5, 33.0, 25.4, 18.9, 13.6, 9.4],
      max: [100.0, 96.4, 91.0, 84.2, 77.5, 69.0, 61.4, 54.2, 46.8, 39.5],
      cnt: [10, 10, 9, 9, 8, 8, 7, 7, 6, 6],
    },
    {
      id: "claude_5h", label: "Partner 5h", pool: "claude", win: "5h", winH: 5,
      avg: [99.6, 98.8, 97.5, 96.1, 94.8, 93.4, 92.0, 90.6, 89.2, 87.9],
      min: [96.0, 92.5, 88.0, 84.5, 81.0, 78.2, 75.0, 72.4, 69.8, 67.5],
      max: [100.0, 100.0, 100.0, 100.0, 100.0, 99.5, 99.0, 98.5, 98.0, 97.4],
      cnt: [6, 5, 5, 4, 4, 4, 3, 3, 3, 3],
    },
    {
      id: "claude_weekly", label: "Partner 7d", pool: "claude", win: "7d", winH: 168,
      avg: [98.4, 94.6, 90.2, 85.8, 81.2, 76.5, 71.9, 67.4, 63.1, 58.9],
      min: [93.0, 86.4, 79.5, 73.2, 66.8, 60.5, 54.4, 48.8, 43.5, 38.6],
      max: [100.0, 99.5, 97.8, 95.4, 92.8, 90.0, 87.1, 84.0, 80.8, 77.6],
      cnt: [8, 8, 7, 7, 6, 6, 5, 5, 4, 4],
    },
  ];

  const DEMO_DROP_ROWS = [
    {
      id: "demo-drop-01", title: "Pacer chart integration", step: 42, agoH: 7,
      hop: "provider_stream_reset", hopLabel: "Provider Stream Reset", src: "ide_session",
      mk: "hydrogen", mLbl: "Hydrogen 4", elapsed: 41.5, pTok: 22800, oTok: 94, pChr: 390,
      waste: "mid_stream_prefix_waste", wPTok: 22800, wOTok: 94,
      detail: "Upstream provider stream interrupted unexpectedly mid-response",
    },
    {
      id: "demo-drop-02", title: "Headless runner soak check", step: 18, agoH: 19,
      hop: "headless_launcher_cap_240s", hopLabel: "Headless Launcher Cap (240s)", src: "launcher",
      mk: "hydrogen", mLbl: "Hydrogen 4", elapsed: 240.0, pTok: 31500, oTok: 185, pChr: 740,
      waste: "mid_stream_prefix_waste", wPTok: 31500, wOTok: 185,
      detail: "Headless launcher hit 240s runtime cap mid-generation",
    },
    {
      id: "demo-drop-03", title: "SVG axis alignment", step: 9, agoH: 43,
      hop: "idle_stream_cliff_30_120s", hopLabel: "Idle Stream Cliff (30-120s)", src: "ide_session",
      mk: "hydrogen", mLbl: "Hydrogen 4", elapsed: 64.8, pTok: 24200, oTok: 0, pChr: 0,
      waste: "zero_waste_pre_token", wPTok: 0, wOTok: 0,
      detail: "First-byte stream timeout after 64.8s idle prefill wait",
    },
    {
      id: "demo-drop-04", title: "Schema validation sweep", step: 5, agoH: 78,
      hop: "ls_or_container_restart", hopLabel: "Local Language Server / Container Restart", src: "ide_session",
      mk: "neon", mLbl: "Neon 4", elapsed: 14.2, pTok: 18400, oTok: 0, pChr: 0,
      waste: "zero_waste_pre_token", wPTok: 0, wOTok: 0,
      detail: "Local language server IPC socket closed during workspace reload",
    },
  ];

  function buildDemoBinEntry(spec) {
    const unit = spec.win === "5h" ? "h" : "d", tCount = spec.win === "5h" ? 5 : 7;
    const round1 = (v) => Math.round(Number(v || 0) * 10) / 10;
    const bins = spec.avg.map((avgV, i) => {
      const sPct = i * 10, ePct = (i + 1) * 10;
      const pLbl = `${sPct}-${ePct}%`;
      const tLbl = spec.win === "5h" ? `${i * 0.5}h-${(i + 1) * 0.5}h` : `${round1(i * 0.7)}d-${round1((i + 1) * 0.7)}d`;
      return {
        bin_index: i, label: pLbl, pct_label: pLbl, time_label: tLbl, start_pct: sPct, end_pct: ePct,
        start_hours: round2((sPct / 100) * spec.winH), end_hours: round2((ePct / 100) * spec.winH),
        sample_count: spec.cnt[i], avg_remaining_pct: avgV, min_remaining_pct: spec.min[i], max_remaining_pct: spec.max[i],
      };
    });
    const time_bins = Array.from({ length: tCount }, (_x, i) => {
      const lo = spec.win === "5h" ? i * 2 : Math.floor((i * 10) / 7);
      const hi = spec.win === "5h" ? i * 2 + 1 : Math.min(9, Math.floor((((i + 1) * 10) - 0.01) / 7));
      let sumW = 0, cnt = 0, minV = 100, maxV = 0;
      for (let k = lo; k <= hi; k += 1) {
        sumW += spec.avg[k] * spec.cnt[k]; cnt += spec.cnt[k];
        minV = Math.min(minV, spec.min[k]); maxV = Math.max(maxV, spec.max[k]);
      }
      const sPct = round1((i / tCount) * 100), ePct = round1(((i + 1) / tCount) * 100);
      const pLbl = `${sPct}-${ePct}%`, tLbl = `${i}${unit}-${i + 1}${unit}`;
      return {
        bin_index: i, label: tLbl, pct_label: pLbl, time_label: tLbl, start_pct: sPct, end_pct: ePct,
        start_hours: round2(i * (spec.win === "5h" ? 1 : 24)), end_hours: round2((i + 1) * (spec.win === "5h" ? 1 : 24)),
        sample_count: cnt, avg_remaining_pct: round2(sumW / Math.max(1, cnt)), min_remaining_pct: round2(minV), max_remaining_pct: round2(maxV),
      };
    });
    return {
      id: spec.id, label: spec.label, pool: spec.pool, window: spec.win,
      total_samples: bins.reduce((s, b) => s + b.sample_count, 0), bins, time_bins,
    };
  }

  function getQuotaBins() {
    const nowMs = Math.floor(Date.now() / 60000) * 60000;
    const windows = { "5h": [], "7d": [] }, pools = { google: {}, claude: {} };
    DEMO_BIN_SPECS.forEach((spec) => {
      const entry = buildDemoBinEntry(spec);
      windows[spec.win].push(entry);
      pools[spec.pool][spec.win] = entry;
    });
    return {
      ok: true, schema_version: 1, retention_days: 35,
      generated_at: new Date(nowMs).toISOString(), generated_epoch: round3(nowMs / 1000), windows, pools,
    };
  }

  function buildErrorCategoryRows(totalCalls, nowSec) {
    return DEMO_ERR_SPEC.map((c) => ({
      key: c.key, label: c.label, count: c.count, pct_of_calls: Math.round((c.count / totalCalls) * 10000) / 100,
      sources: c.sources, top_models: c.top.map(([mk, lb, ct]) => ({ model_key: mk, label: lb, count: ct })),
      last_seen_ts: round3(nowSec - c.ago * 3600), last_5h: 0, last_7d: c.count,
    }));
  }

  function getDemoDrops(bundle) {
    const nowMs = Math.floor(Date.now() / 60000) * 60000, nowSec = round3(nowMs / 1000);
    const endDate = new Date(nowMs).toISOString().slice(0, 10), startDate = `${endDate.slice(0, 8)}01`;
    const totalCalls = Math.max(1, Number(bundle?.kpis?.window_steps || 1200));
    const totalErr = DEMO_ERR_SPEC.reduce((s, c) => s + c.count, 0);
    const byHop = {};
    DEMO_DROP_ROWS.forEach((r) => { byHop[r.hop] = { key: r.hop, label: r.hopLabel, count: 1, pct: 25.0 }; });
    const recentDrops = DEMO_DROP_ROWS.map((r) => ({
      ts: round3(nowSec - r.agoH * 3600), conv_id: r.id, title: r.title, step_index: r.step,
      hop: r.hop, hop_label: r.hopLabel, source: r.src, model_key: r.mk, model_label: r.mLbl,
      elapsed_sec: r.elapsed, prompt_tokens: r.pTok, output_tokens: r.oTok, partial_chars: r.pChr,
      waste_class: r.waste, wasted_prompt_tokens: r.wPTok, wasted_output_tokens: r.wOTok, detail: r.detail,
    }));
    const canceled = {
      total: 5, count_24h: 2, count_7d: 5, stop_or_abort: 3, tool_failures: 2, other: 0,
      by_source: { ide_transcript: 5 },
      rates: { pct_of_calls: round2((5 / totalCalls) * 100), stop_or_abort_pct: 60.0, tool_failures_pct: 40.0 },
      recent: [
        { ts: round3(nowSec - 5 * 3600), sub_kind: "stop_or_abort", source: "ide_transcript", conv_id: "demo-cancel-01", step_index: 14, model_key: "carbon", detail: "Stopped by user before tool completion" },
        { ts: round3(nowSec - 16 * 3600), sub_kind: "tool_failure", source: "ide_transcript", conv_id: "demo-cancel-02", step_index: 8, model_key: "hydrogen", detail: "Local tool invocation canceled during reset" },
      ],
    };
    return {
      ok: true,
      timeframe: { key: "current_month", label: "Current Month", start_date: startDate, end_date: endDate, timeframe: "month", horizon_mode: "to_date", offset: 0 },
      stream_drops: {
        total: recentDrops.length, by_hop: byHop,
        waste_breakdown: { zero_waste_pre_token: 2, mid_stream_prefix_waste: 2, wasted_prompt_tokens: 54300, wasted_output_tokens: 279 },
        recent_drops: recentDrops,
      },
      canceled_interrupted: canceled,
      by_category: Array.isArray(bundle?.error_summary?.by_category) ? bundle.error_summary.by_category : buildErrorCategoryRows(totalCalls, nowSec),
      total_genuine_errors: totalErr,
      error_rate_pct: round2((totalErr / (totalCalls + totalErr)) * 100),
    };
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
    const total = DEMO_ERR_SPEC.reduce((s, c) => s + c.count, 0), nowSec = Date.now() / 1000, daily = [];
    for (let i = 29; i >= 0; i -= 1) {
      const row = { date: new Date(Date.now() - i * 86400000).toISOString().slice(0, 10), total: 0 };
      DEMO_ERR_SPEC.forEach((c, ci) => { const v = ((i * 7 + ci * 5 + c.count) % 11) < c.count ? 1 + ((i + ci) % 2) : 0; row[c.key] = v; row.total += v; });
      daily.push(row);
    }
    bundle.error_summary = {
      demo: true, total_errors: total, total_calls: totalCalls,
      success_rate_pct: Math.round((1 - total / (totalCalls + total)) * 10000) / 100,
      daily_stacked: daily, by_category: buildErrorCategoryRows(totalCalls, nowSec), by_model: {},
    };
  }

  function decorate(bundle) {
    if (!bundle || typeof bundle !== "object") return bundle;
    const prevDrops = bundle.error_summary?.stream_drops || null;
    const prevCanc = bundle.error_summary?.canceled_interrupted || null;
    bundle.gemini_api_budget = buildDemoBudget();
    bundle.run_advisor = buildDemoRunAdvisor(bundle);
    bundle.pool_split_recent = buildDemoPoolSplitRecent();
    buildDemoErrors(bundle);
    const demoDrops = getDemoDrops(bundle);
    if (!bundle.error_summary.stream_drops) bundle.error_summary.stream_drops = prevDrops || demoDrops.stream_drops;
    if (!bundle.error_summary.canceled_interrupted) bundle.error_summary.canceled_interrupted = prevCanc || demoDrops.canceled_interrupted;
    if (V9.state && V9.state.demoMode) V9.state.pacerData = buildDemoPacerPayload(bundle);
    return bundle;
  }

  V9.DemoQuota = {
    DEFAULT_LIMITS, getLimits, setLimits, resetLimits, buildDemoBudget,
    buildDemoRunAdvisor, buildDemoPoolSplitRecent, buildDemoPacerPayload, getQuotaBins, getDemoDrops, decorate,
  };
})();
