/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 -- Sum-Preserving Client Base-Bucket Rollup Engine */
((global) => {
  "use strict";
  const root = global && global.window ? global.window : global;
  const V9 = (root.V9 = root.V9 || {});
  if (root.AgyV9 && !root.AgyV9.BucketRollup) root.AgyV9 = root.AgyV9;

  const DAY_MS = 86400000;
  const MON_EPOCH = 4; // 1970-01-05 is UTC Monday (day index 4).
  const DATE_RE = /^(\d{4})-(\d{2})-(\d{2})(?:[T\s](\d{1,2})(?::(\d{2}))?)?/;
  const STEP_MAP = Object.freeze({
    "1h": 1, "6h": 6, "12h": 12, "1d": 24, "2d": 48,
    "1w": 168, "7d": 168, "2w": 336, "1mo": 720, "30d": 720,
  });
  const RES_1H = new Set(["day", "24h", "week", "7d", "last_7d"]);
  const RES_6H = new Set(["month", "current_month", "last_month", "30d", "mtd", "quarter", "last_90d", "qtd"]);
  const RES_1D = new Set(["year", "ytd", "last_year", "52w", "all"]);

  const pad2 = (n) => String(Math.floor(n)).padStart(2, "0");
  const round6 = (n) => Math.round((Number(n) || 0) * 1e6) / 1e6;
  const inferStep = (series) => Number(series.step_hours) || (String(series.dates[0]).length > 10 ? 1 : 24);

  function stepHoursForRes(res) {
    const key = String(res || "").trim().toLowerCase();
    return Object.hasOwn(STEP_MAP, key) ? STEP_MAP[key] : 24;
  }

  function canonicalBaseRes(tf, hm, pk) {
    const cands = [tf, pk, hm].map((v) => String(v || "").trim().toLowerCase()).filter(Boolean);
    for (let i = 0; i < cands.length; i += 1) {
      if (RES_1H.has(cands[i])) return "1h";
      if (RES_6H.has(cands[i])) return "6h";
      if (RES_1D.has(cands[i]) || cands[i].startsWith("year_")) return "1d";
    }
    return "6h";
  }

  function bucketKeyForStep(dateLabel, stepHours) {
    const raw = String(dateLabel || "").trim();
    const m = DATE_RE.exec(raw);
    if (!m) return raw;
    const step = Math.max(1, Math.floor(Number(stepHours) || 24));
    const dayIso = `${m[1]}-${m[2]}-${m[3]}`;
    if (step < 24) {
      const hr = m[4] != null ? Math.min(23, Math.max(0, Number(m[4]))) : 0;
      const slotH = Math.floor((Number.isFinite(hr) ? hr : 0) / step) * step;
      return `${dayIso} ${pad2(slotH)}:00`;
    }
    if (step === 24) return dayIso;
    if (step >= 720) return `${m[1]}-${m[2]}-01`;
    const utcMs = Date.UTC(Number(m[1]), Number(m[2]) - 1, Number(m[3]));
    const dayNum = Math.floor(utcMs / DAY_MS);
    if (step === 48) {
      return new Date(Math.floor(dayNum / 2) * 2 * DAY_MS).toISOString().slice(0, 10);
    }
    const dow = (new Date(dayNum * DAY_MS).getUTCDay() + 6) % 7;
    const monDay = dayNum - dow;
    if (step === 168) return new Date(monDay * DAY_MS).toISOString().slice(0, 10);
    if (step === 336) {
      const biMon = Math.floor((monDay - MON_EPOCH) / 14) * 14 + MON_EPOCH;
      return new Date(biMon * DAY_MS).toISOString().slice(0, 10);
    }
    return dayIso;
  }

  function buildRollupPlan(dates, targetStepHours) {
    const bucketIdx = new Map();
    const outDates = [];
    const idxMap = new Array(dates.length);
    for (let i = 0; i < dates.length; i += 1) {
      const bk = bucketKeyForStep(dates[i], targetStepHours);
      let bi = bucketIdx.get(bk);
      if (bi === undefined) {
        bi = outDates.length;
        bucketIdx.set(bk, bi);
        outDates.push(bk);
      }
      idxMap[i] = bi;
    }
    return { dates: outDates, idxMap, count: outDates.length };
  }

  function sumArrayByPlan(arr, plan, isFloat) {
    const acc = new Array(plan.count).fill(0);
    const len = Math.min(arr.length, plan.idxMap.length);
    for (let i = 0; i < len; i += 1) {
      const v = Number(arr[i]);
      if (Number.isFinite(v)) acc[plan.idxMap[i]] += v;
    }
    for (let b = 0; b < acc.length; b += 1) {
      acc[b] = isFloat ? round6(acc[b]) : Math.round(acc[b]);
    }
    return acc;
  }

  function sumLayersByPlan(layersObj, plan, isFloat) {
    const out = {};
    const keys = Object.keys(layersObj);
    for (let i = 0; i < keys.length; i += 1) {
      const k = keys[i];
      if (Array.isArray(layersObj[k])) out[k] = sumArrayByPlan(layersObj[k], plan, isFloat);
    }
    return out;
  }

  function rollupSeries(series, targetStepHours) {
    if (!series || !Array.isArray(series.dates) || !series.dates.length) return series;
    const targetStep = Number(targetStepHours) || 24;
    if (inferStep(series) >= targetStep) return Object.assign({}, series);
    const plan = buildRollupPlan(series.dates, targetStep);
    const out = Object.assign({}, series, {
      dates: plan.dates,
      step_hours: targetStep,
      resolution: `${targetStep}h rolled`,
    });
    if (Array.isArray(series.values)) out.values = sumArrayByPlan(series.values, plan, false);
    if (Array.isArray(series.token_values)) out.token_values = sumArrayByPlan(series.token_values, plan, false);
    if (Array.isArray(series.cost_values)) out.cost_values = sumArrayByPlan(series.cost_values, plan, true);
    if (series.layers && typeof series.layers === "object") out.layers = sumLayersByPlan(series.layers, plan, false);
    if (series.token_layers && typeof series.token_layers === "object") out.token_layers = sumLayersByPlan(series.token_layers, plan, false);
    if (series.cost_layers && typeof series.cost_layers === "object") out.cost_layers = sumLayersByPlan(series.cost_layers, plan, true);
    return out;
  }

  function rollupProjEntry(item, plan) {
    if (!item || typeof item !== "object") return item;
    const out = Object.assign({}, item);
    if (Array.isArray(item.steps_series)) out.steps_series = sumArrayByPlan(item.steps_series, plan, false);
    if (Array.isArray(item.tokens_series)) out.tokens_series = sumArrayByPlan(item.tokens_series, plan, false);
    if (Array.isArray(item.cost_series)) out.cost_series = sumArrayByPlan(item.cost_series, plan, true);
    if (item.overflow_sessions_series && typeof item.overflow_sessions_series === "object") {
      out.overflow_sessions_series = rollupProjEntry(item.overflow_sessions_series, plan);
    }
    if (Array.isArray(item.sessions)) out.sessions = item.sessions.map((s) => rollupProjEntry(s, plan));
    if (Array.isArray(item.projects)) out.projects = item.projects.map((p) => rollupProjEntry(p, plan));
    return out;
  }

  function rollupProjectHierarchy(pHier, targetStepHours) {
    if (!pHier || typeof pHier !== "object" || !Array.isArray(pHier.dates) || !pHier.dates.length) return pHier;
    const targetStep = Number(targetStepHours) || 24;
    if (inferStep(pHier) >= targetStep) return Object.assign({}, pHier);
    const plan = buildRollupPlan(pHier.dates, targetStep);
    const out = Object.assign({}, pHier, {
      dates: plan.dates,
      step_hours: targetStep,
      resolution: `${targetStep}h rolled`,
    });
    if (Array.isArray(pHier.top_projects)) out.top_projects = pHier.top_projects.map((p) => rollupProjEntry(p, plan));
    if (Array.isArray(pHier.idle_projects)) out.idle_projects = pHier.idle_projects.map((p) => rollupProjEntry(p, plan));
    if (Array.isArray(pHier.other_projects)) out.other_projects = pHier.other_projects.map((p) => rollupProjEntry(p, plan));
    else if (pHier.other_projects && typeof pHier.other_projects === "object") {
      out.other_projects = rollupProjEntry(pHier.other_projects, plan);
    }
    return out;
  }

  function rollupDailyCost(dailyCost, targetStepHours) {
    if (!dailyCost || typeof dailyCost !== "object" || !Array.isArray(dailyCost.dates) || !dailyCost.dates.length) {
      return dailyCost;
    }
    const targetStep = Number(targetStepHours) || 24;
    if (inferStep(dailyCost) >= targetStep) return Object.assign({}, dailyCost);
    const plan = buildRollupPlan(dailyCost.dates, targetStep);
    const out = Object.assign({}, dailyCost, {
      dates: plan.dates,
      step_hours: targetStep,
      resolution: `${targetStep}h rolled`,
    });
    if (dailyCost.layers && typeof dailyCost.layers === "object") {
      out.layers = sumLayersByPlan(dailyCost.layers, plan, true);
    }
    return out;
  }

  function rollupBundleToRes(baseBundle, targetRes) {
    if (!baseBundle || typeof baseBundle !== "object") return baseBundle;
    const resStr = String(targetRes || "").trim().toLowerCase() || "1d";
    const targetStep = stepHoursForRes(resStr);
    const out = Object.assign({}, baseBundle);
    if (baseBundle.velocity_series) out.velocity_series = rollupSeries(baseBundle.velocity_series, targetStep);
    if (baseBundle.model_series) out.model_series = rollupSeries(baseBundle.model_series, targetStep);
    if (baseBundle.subagent_series) out.subagent_series = rollupSeries(baseBundle.subagent_series, targetStep);
    if (baseBundle.workspace_series) out.workspace_series = rollupSeries(baseBundle.workspace_series, targetStep);
    if (baseBundle.project_sessions_series) out.project_sessions_series = rollupSeries(baseBundle.project_sessions_series, targetStep);
    if (baseBundle.project_hierarchy) out.project_hierarchy = rollupProjectHierarchy(baseBundle.project_hierarchy, targetStep);
    if (baseBundle.daily_cost_by_pool) out.daily_cost_by_pool = rollupDailyCost(baseBundle.daily_cost_by_pool, targetStep);
    out.period = baseBundle.period && typeof baseBundle.period === "object"
      ? Object.assign({}, baseBundle.period, { resolution: resStr })
      : { resolution: resStr };
    return out;
  }

  V9.BucketRollup = {
    canonicalBaseRes,
    stepHoursForRes,
    bucketKeyForStep,
    rollupSeries,
    rollupProjectHierarchy,
    rollupDailyCost,
    rollupBundleToRes,
  };
  if (root.AgyV9 && root.AgyV9 !== V9) root.AgyV9.BucketRollup = V9.BucketRollup;
})(typeof window !== "undefined" ? window : globalThis);
