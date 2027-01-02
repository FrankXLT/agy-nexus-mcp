/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 -- Deterministic Demo Mixed Manual + Automated Cadence Synthesizer */
((global) => {
  "use strict";

  const AUTO_WEIGHTS_24 = Object.freeze([
    0.72, 0.70, 0.68, 0.64, 0.60, 0.56, // 00h-05h Overnight: scheduled digests & background audits
    0.38, 0.32, 0.28, 0.24, 0.22, 0.20, // 06h-11h Morning: ramp down into interactive work
    0.24, 0.28, 0.26, 0.22, 0.19, 0.18, // 12h-17h Afternoon: background API reviews
    0.16, 0.14, 0.12, 0.14, 0.18, 0.22, // 18h-23h Evening: peak interactive coding
  ]);
  const AUTO_STEP_FACTOR = 0.85;
  const DAYPART_SPECS = Object.freeze([
    { id: "overnight", label: "Overnight", range: "00h-05h", hours: [0, 5] },
    { id: "morning", label: "Morning", range: "06h-11h", hours: [6, 11] },
    { id: "afternoon", label: "Afternoon", range: "12h-17h", hours: [12, 17] },
    { id: "evening", label: "Evening", range: "18h-23h", hours: [18, 23] },
  ]);
  const DAYPART_HOURS = Object.freeze({ overnight: [0, 5], morning: [6, 11], afternoon: [12, 17], evening: [18, 23] });

  function nonNegFinite(raw) {
    if (typeof raw === "boolean" || raw == null) return 0;
    const n = typeof raw === "number" ? raw : (typeof raw === "string" && raw.trim() !== "" ? Number(raw) : NaN);
    return Number.isFinite(n) && n > 0 ? n : 0;
  }

  function round1(val) {
    return Number.isFinite(val) ? Math.round(val * 10) / 10 : 0;
  }

  function splitValue(rawTotal, weight) {
    const tot = nonNegFinite(rawTotal);
    if (tot <= 0) return [0, 0];
    const w = Math.min(1, Math.max(0, Number.isFinite(weight) ? weight : 0));
    if (Number.isInteger(tot)) {
      const auto = Math.min(tot, Math.max(0, Math.round(tot * w)));
      return [tot - auto, auto];
    }
    const auto = Math.min(tot, Math.max(0, Math.round(tot * w * 10) / 10));
    let manual = Math.max(0, Math.round((tot - auto) * 10) / 10);
    if (manual + auto !== tot) manual = Math.max(0, tot - auto);
    return [manual, auto];
  }

  function splitSeries24(srcArr, weightFactor) {
    const arr = Array.isArray(srcArr) ? srcArr : [];
    const manual = new Array(24);
    const auto = new Array(24);
    for (let h = 0; h < 24; h += 1) {
      const w = Math.min(0.95, Math.max(0, AUTO_WEIGHTS_24[h] * weightFactor));
      const [mVal, aVal] = splitValue(arr[h], w);
      manual[h] = mVal;
      auto[h] = aVal;
    }
    return { manual, auto };
  }

  function sumRange(arr, lo, hi) {
    let sum = 0;
    for (let h = lo; h <= hi; h += 1) sum += nonNegFinite(arr[h]);
    return sum;
  }

  function computeAutoPct(manualTok, autoTok, manualStp, autoStp, lo, hi) {
    const mTok = sumRange(manualTok, lo, hi);
    const aTok = sumRange(autoTok, lo, hi);
    const totTok = mTok + aTok;
    if (totTok > 0) return round1((aTok / totTok) * 100);
    const mStp = sumRange(manualStp, lo, hi);
    const aStp = sumRange(autoStp, lo, hi);
    const totStp = mStp + aStp;
    return totStp > 0 ? round1((aStp / totStp) * 100) : 0;
  }

  function resolveDaypartBounds(dp) {
    if (dp && Array.isArray(dp.hours) && dp.hours.length === 2) {
      const lo = Math.floor(Number(dp.hours[0]));
      const hi = Math.floor(Number(dp.hours[1]));
      if (Number.isFinite(lo) && Number.isFinite(hi) && lo >= 0 && hi <= 23 && lo <= hi) return [lo, hi];
    }
    return DAYPART_HOURS[dp && typeof dp.id === "string" ? dp.id : ""] || null;
  }

  function buildDayparts(rawDayparts, tokSplit, stpSplit) {
    if (Array.isArray(rawDayparts) && rawDayparts.length > 0) {
      return rawDayparts.map((dp) => {
        if (!dp || typeof dp !== "object") return dp;
        const bounds = resolveDaypartBounds(dp);
        const autoPct = bounds
          ? computeAutoPct(tokSplit.manual, tokSplit.auto, stpSplit.manual, stpSplit.auto, bounds[0], bounds[1])
          : 0;
        return Object.assign({}, dp, { automated_pct: autoPct });
      });
    }
    return DAYPART_SPECS.map((spec) => {
      const [lo, hi] = spec.hours;
      const tokSum = round1(sumRange(tokSplit.manual, lo, hi) + sumRange(tokSplit.auto, lo, hi));
      const stpSum = round1(sumRange(stpSplit.manual, lo, hi) + sumRange(stpSplit.auto, lo, hi));
      return {
        id: spec.id, label: spec.label, range: spec.range, hours: [lo, hi],
        tokens_span_avg: tokSum, steps_span_avg: stpSum,
        tok_per_step: stpSum > 0 ? round1(tokSum / stpSum) : 0,
        automated_pct: computeAutoPct(tokSplit.manual, tokSplit.auto, stpSplit.manual, stpSplit.auto, lo, hi),
      };
    });
  }

  function applyIfDemo(horizons, bundle) {
    if (!horizons || typeof horizons !== "object" || horizons.has_automated) return horizons;
    if (bundle?.quota_and_pools?.live_quota?.source !== "demo_showcase") return horizons;
    const totals = horizons.totals && typeof horizons.totals === "object" ? horizons.totals : {};
    const tokSrc = totals.tokens && typeof totals.tokens === "object" ? totals.tokens.span_avg : null;
    const stpSrc = totals.steps && typeof totals.steps === "object" ? totals.steps.span_avg : null;
    const tokSplit = splitSeries24(tokSrc, 1);
    const stpSplit = splitSeries24(stpSrc, AUTO_STEP_FACTOR);
    const automatedPct = computeAutoPct(tokSplit.manual, tokSplit.auto, stpSplit.manual, stpSplit.auto, 0, 23);
    return Object.assign({}, horizons, {
      has_automated: true,
      automated_pct: automatedPct,
      by_mode: {
        manual: { label: "Manual / Interactive", tokens_span_avg: tokSplit.manual, steps_span_avg: stpSplit.manual },
        automated: { label: "Automated", tokens_span_avg: tokSplit.auto, steps_span_avg: stpSplit.auto },
      },
      dayparts: buildDayparts(horizons.dayparts, tokSplit, stpSplit),
      _demo_mixed: true,
    });
  }

  const api = { AUTO_WEIGHTS_24, AUTO_STEP_FACTOR, applyIfDemo };
  const root = global && global.window ? global.window : global || globalThis;
  const AgyV9 = (root.AgyV9 = root.AgyV9 || root.V9 || {});
  const V9 = (root.V9 = root.V9 || AgyV9);
  AgyV9.DemoCadence = api;
  V9.DemoCadence = api;
  root.V9DemoCadence = api;
  if (typeof module !== "undefined" && module.exports) module.exports = api;
})(typeof window !== "undefined" ? window : globalThis);
