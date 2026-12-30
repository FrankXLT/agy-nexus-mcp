/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 -- Base-Bucket RAM Cache & Lazy Cohort/Wire Slice Loader */
((global) => {
  "use strict";
  const root = global && global.window ? global.window : global;
  const V9 = (root.V9 = root.V9 || {});

  const MAX_BASE_CACHE = 12;
  const COHORTS = new Set(["models", "subagents", "projects", "sessions", "billing"]);
  const baseCache = new Map();
  const scatterCache = new Map();
  const wireCache = new Map();
  const inFlight = new Map();

  let loadGen = 0;
  let activeBaseKey = "";
  const counters = { coreFetches: 0, sliceFetches: 0, cacheHits: 0 };

  const normalizeCohort = (c) => {
    const k = String(c || "models").trim().toLowerCase();
    return COHORTS.has(k) ? k : "models";
  };

  const parseOffset = (v) => {
    const has = v !== undefined && v !== null && v !== "";
    return has && Number.isFinite(Number(v)) ? Math.trunc(Number(v)) : 0;
  };

  function makeBaseKey(params) {
    const p = params || {};
    const tf = String(p.timeframe || "").trim().toLowerCase();
    const hm = String(p.horizon_mode || "").trim().toLowerCase();
    const anchor = String(p.anchor_date || "").trim();
    const pid = String(p.project_id || "").trim();
    return `${tf}|${hm}|${parseOffset(p.offset)}|${anchor}|${pid}`;
  }

  function makeQuery(params, extra) {
    const p = params || {};
    const qs = new URLSearchParams();
    if (p.timeframe) qs.set("timeframe", String(p.timeframe));
    if (p.horizon_mode) qs.set("horizon_mode", String(p.horizon_mode));
    qs.set("offset", String(parseOffset(p.offset)));
    qs.set("include_ascii", "0");
    const pid = String(p.project_id || "").trim();
    if (pid) qs.set("project_id", pid);
    else qs.set("compact_sessions", "1");
    const anchor = String(p.anchor_date || "").trim();
    if (anchor) qs.set("anchor_date", anchor);
    if (extra && typeof extra === "object") {
      for (const k of Object.keys(extra)) {
        const v = extra[k];
        if (v !== undefined && v !== null && v !== "") qs.set(k, String(v));
      }
    }
    return qs;
  }

  function evictKeyCaches(baseKey) {
    const prefix = baseKey + ":";
    for (const k of scatterCache.keys()) {
      if (k.startsWith(prefix)) scatterCache.delete(k);
    }
    wireCache.delete(baseKey);
    for (const fk of inFlight.keys()) {
      if (fk === `core:${baseKey}` || fk.startsWith(`scatter:${prefix}`) || fk === `wire:${baseKey}`) {
        inFlight.delete(fk);
      }
    }
  }

  function getBaseBundle(baseKey) {
    if (!baseCache.has(baseKey)) return null;
    const bundle = baseCache.get(baseKey);
    baseCache.delete(baseKey);
    baseCache.set(baseKey, bundle);
    return bundle;
  }

  function setBaseBundle(baseKey, bundle) {
    if (!baseKey || !bundle || typeof bundle !== "object") return null;
    if (baseCache.has(baseKey)) baseCache.delete(baseKey);
    baseCache.set(baseKey, bundle);
    while (baseCache.size > MAX_BASE_CACHE) {
      const oldest = baseCache.keys().next().value;
      baseCache.delete(oldest);
      evictKeyCaches(oldest);
    }
    return bundle;
  }

  function rerollBundle(baseBundle, res) {
    if (!baseBundle || typeof baseBundle !== "object") return baseBundle;
    const targetRes = String(res || "").trim();
    if (targetRes && V9.BucketRollup && typeof V9.BucketRollup.rollupBundleToRes === "function") {
      return V9.BucketRollup.rollupBundleToRes(baseBundle, targetRes);
    }
    return baseBundle;
  }

  const isStale = (reqGen, baseKey) => reqGen !== loadGen || Boolean(activeBaseKey && activeBaseKey !== baseKey);

  function extractSlice(raw, nestedKey) {
    if (!raw || typeof raw !== "object") return {};
    if (raw[nestedKey] && typeof raw[nestedKey] === "object") return raw[nestedKey];
    if (raw.slice && typeof raw.slice === "object") return raw.slice;
    return raw;
  }

  function coalesceFetch(flightKey, params, extra, extractKey, counterName, apiFetchFn) {
    let req = inFlight.get(flightKey);
    if (req) return req;
    const qs = makeQuery(params, extra);
    counters[counterName] += 1;
    req = Promise.resolve()
      .then(() => apiFetchFn("/web/api/stats?" + qs.toString()))
      .then((raw) => (extractKey ? extractSlice(raw, extractKey) : raw))
      .finally(() => {
        if (inFlight.get(flightKey) === req) inFlight.delete(flightKey);
      });
    inFlight.set(flightKey, req);
    return req;
  }

  function fetchCoreStats(params, apiFetchFn, opts) {
    const p = params || {};
    const baseKey = makeBaseKey(p);
    const refresh = Boolean(opts && opts.refresh);
    if (refresh || baseKey !== activeBaseKey) {
      loadGen += 1;
      activeBaseKey = baseKey;
    }
    const reqGen = loadGen;
    if (!refresh) {
      const cached = getBaseBundle(baseKey);
      if (cached) {
        counters.cacheHits += 1;
        return Promise.resolve({ bundle: rerollBundle(cached, p.res), baseBundle: cached, fromCache: true, baseKey });
      }
    } else {
      evictKeyCaches(baseKey);
    }
    const extra = { stage: "core", res: p.res || "", refresh: refresh ? "1" : "" };
    return coalesceFetch(`core:${baseKey}`, p, extra, "", "coreFetches", apiFetchFn).then((baseBundle) => {
      if (isStale(reqGen, baseKey)) {
        return { bundle: null, baseBundle: null, fromCache: false, baseKey, stale: true };
      }
      if (baseBundle && typeof baseBundle === "object") setBaseBundle(baseKey, baseBundle);
      return { bundle: rerollBundle(baseBundle, p.res), baseBundle, fromCache: false, baseKey };
    });
  }

  function mergeScatterSlice(bundleObj, sliceObj, cohortName) {
    if (!bundleObj || typeof bundleObj !== "object" || !sliceObj || typeof sliceObj !== "object") return;
    const prev = bundleObj.speed_first_pass;
    const sfp = (bundleObj.speed_first_pass = prev && typeof prev === "object" ? prev : {});
    const prevCohorts = sfp.cohortSlices && typeof sfp.cohortSlices === "object" ? sfp.cohortSlices : {};
    Object.assign(sfp, sliceObj);
    sfp.scatter_deferred = false;
    sfp.active_cohort = cohortName;
    sfp.cohortSlices = prevCohorts;
    sfp.cohortSlices[cohortName] = sliceObj;
  }

  function applySliceBoth(baseKey, targetBundle, mergeFn) {
    const baseBundle = baseCache.get(baseKey);
    if (baseBundle && baseBundle !== targetBundle) mergeFn(baseBundle);
    if (targetBundle && typeof targetBundle === "object") mergeFn(targetBundle);
  }

  function ensureScatterCohort(baseKey, params, cohort, apiFetchFn, targetBundle) {
    const bk = baseKey || makeBaseKey(params);
    const normCohort = normalizeCohort(cohort);
    const ck = `${bk}:${normCohort}`;
    const sfp = targetBundle && targetBundle.speed_first_pass;
    const hasCohortMap = Boolean(sfp && sfp.cohortSlices && typeof sfp.cohortSlices === "object");
    if (hasCohortMap && sfp.cohortSlices[normCohort]) {
      const cachedCohort = sfp.cohortSlices[normCohort];
      counters.cacheHits += 1;
      if (sfp.active_cohort !== normCohort) {
        applySliceBoth(bk, targetBundle, (b) => mergeScatterSlice(b, cachedCohort, normCohort));
      }
      return Promise.resolve({ slice: cachedCohort, fromCache: true, cohort: normCohort, baseKey: bk });
    }
    if (!hasCohortMap && sfp && !sfp.scatter_deferred && !sfp.active_cohort && Array.isArray(sfp.scatter_runs) && sfp.scatter_runs.length > 0 && !scatterCache.has(ck)) {
      return Promise.resolve({ slice: sfp, fromCache: true, cohort: normCohort, baseKey: bk });
    }
    if (scatterCache.has(ck)) {
      const cachedSlice = scatterCache.get(ck);
      counters.cacheHits += 1;
      applySliceBoth(bk, targetBundle, (b) => mergeScatterSlice(b, cachedSlice, normCohort));
      return Promise.resolve({ slice: cachedSlice, fromCache: true, cohort: normCohort, baseKey: bk });
    }
    const reqGen = loadGen;
    const extra = { stage: "slice", slice: "scatter", cohort: normCohort, res: (params && params.res) || "" };
    return coalesceFetch(`scatter:${ck}`, params, extra, "speed_first_pass", "sliceFetches", apiFetchFn).then((sliceObj) => {
      if (isStale(reqGen, bk)) return { slice: null, fromCache: false, stale: true, cohort: normCohort, baseKey: bk };
      scatterCache.set(ck, sliceObj);
      applySliceBoth(bk, targetBundle, (b) => mergeScatterSlice(b, sliceObj, normCohort));
      return { slice: sliceObj, fromCache: false, cohort: normCohort, baseKey: bk };
    });
  }

  function mergeWireSlice(bundleObj, wireObj) {
    if (!bundleObj || typeof bundleObj !== "object" || !wireObj || typeof wireObj !== "object") return;
    const prev = bundleObj.wire_telemetry;
    const wt = (bundleObj.wire_telemetry = prev && typeof prev === "object" ? prev : {});
    Object.assign(wt, wireObj);
    if (Array.isArray(wireObj.window_calls)) wt.window_calls = wireObj.window_calls;
    if (Array.isArray(wireObj.recent_calls)) wt.recent_calls = wireObj.recent_calls;
    wt.wire_deferred = false;
  }

  function ensureWireSlice(baseKey, params, apiFetchFn, targetBundle) {
    const bk = baseKey || makeBaseKey(params);
    const wt = targetBundle && targetBundle.wire_telemetry;
    if (wt && !wt.wire_deferred) return Promise.resolve({ slice: wt, fromCache: true, baseKey: bk });
    if (wireCache.has(bk)) {
      const cachedWire = wireCache.get(bk);
      counters.cacheHits += 1;
      applySliceBoth(bk, targetBundle, (b) => mergeWireSlice(b, cachedWire));
      return Promise.resolve({ slice: cachedWire, fromCache: true, baseKey: bk });
    }
    const reqGen = loadGen;
    return coalesceFetch(`wire:${bk}`, params, { stage: "slice", slice: "wire" }, "wire_telemetry", "sliceFetches", apiFetchFn)
      .then((wireObj) => {
        if (isStale(reqGen, bk)) return { slice: null, fromCache: false, stale: true, baseKey: bk };
        wireCache.set(bk, wireObj);
        applySliceBoth(bk, targetBundle, (b) => mergeWireSlice(b, wireObj));
        return { slice: wireObj, fromCache: false, baseKey: bk };
      });
  }

  function schedulePostPaintHydration(fn) {
    const token = { cancelled: false, rafId: null, timerId: null, cancel: null };
    const raf = typeof root.requestAnimationFrame === "function" ? root.requestAnimationFrame.bind(root) : (cb) => setTimeout(cb, 0);
    const caf = typeof root.cancelAnimationFrame === "function" ? root.cancelAnimationFrame.bind(root) : (id) => clearTimeout(id);
    token.cancel = () => {
      token.cancelled = true;
      if (token.rafId !== null) { caf(token.rafId); token.rafId = null; }
      if (token.timerId !== null) { clearTimeout(token.timerId); token.timerId = null; }
    };
    if (typeof fn !== "function") return token;
    const scheduledGen = loadGen;
    token.rafId = raf(() => {
      token.rafId = null;
      if (token.cancelled || scheduledGen !== loadGen) return;
      token.timerId = setTimeout(() => {
        token.timerId = null;
        if (!token.cancelled && scheduledGen === loadGen) fn();
      }, 0);
    });
    return token;
  }

  const hasCohortCache = (baseKey, cohort) => scatterCache.has(`${baseKey}:${normalizeCohort(cohort)}`);

  function clearCache() {
    baseCache.clear();
    scatterCache.clear();
    wireCache.clear();
    inFlight.clear();
    loadGen += 1;
    activeBaseKey = "";
  }

  const resetForLock = () => clearCache();

  const getStatsCounters = () => ({
    coreFetches: counters.coreFetches,
    sliceFetches: counters.sliceFetches,
    cacheHits: counters.cacheHits,
    baseCacheSize: baseCache.size,
    scatterCacheSize: scatterCache.size,
    wireCacheSize: wireCache.size,
    inFlightCount: inFlight.size,
    loadGen,
  });

  V9.SmartLoader = {
    makeBaseKey, makeQuery, getBaseBundle, setBaseBundle, rerollBundle,
    fetchCoreStats, ensureScatterCohort, ensureWireSlice,
    schedulePostPaintHydration, hasCohortCache, clearCache, resetForLock,
    getStatsCounters,
  };
  if (root.AgyV9 && root.AgyV9 !== V9) root.AgyV9.SmartLoader = V9.SmartLoader;
})(typeof window !== "undefined" ? window : globalThis);
