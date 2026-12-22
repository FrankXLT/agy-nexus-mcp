/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 — Analytics State, Span Persistence & Display/Locale Formatting */
((global) => {
  const win = global.window || global;
  const V9 = (win.AgyV9 = win.AgyV9 || win.V9 || {});
  if (!win.V9) win.V9 = V9;
  const state = (V9.state = V9.state || {});

  const KEYS = {
    timeframe: "nexus_v9_timeframe",
    horizonMode: "nexus_v9_horizon_mode",
    resolution: "nexus_v9_resolution",
    clockFormat: "nexus_v9_clock_fmt",
    dateFormat: "nexus_v9_date_fmt",
    usdStyle: "nexus_v9_usd_style",
    creditsPurchasedUsd: "nexus_v9_credits_usd",
    effectivePlanCostUsd: "nexus_v9_plan_cost_usd",
    pacerPools: "nexus_v9_pacer_pools",
    modelCaret: "nexus_v9_model_caret",
  };
  const VALID_TIMEFRAMES = new Set(["week", "month", "quarter", "year"]);
  const VALID_MODES = new Set(["to_date", "rolling"]);
  const VALID_RESOLUTIONS = new Set(["6h", "12h", "1d", "2d", "1w", "2w", "1mo"]);
  const VALID_CLOCK = new Set(["auto", "24h", "12h"]);
  const VALID_DATE = new Set(["auto", "iso", "mdy", "dmy"]);
  const VALID_USD = new Set(["auto", "cents", "compact"]);
  const VALID_CARET = new Set(["avg", "lowest", "off"]);
  const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  const DEFAULT_DISPLAY_PREFS = Object.freeze({
    clockFormat: "auto",
    dateFormat: "auto",
    usdStyle: "auto",
    creditsPurchasedUsd: null,
    effectivePlanCostUsd: null,
  });

  const lsGet = (k) => { try { return localStorage.getItem(k); } catch (_e) { return null; } };
  const lsSet = (k, v) => { try { localStorage.setItem(k, String(v)); } catch (_e) {} };
  const lsDel = (k) => { try { localStorage.removeItem(k); } catch (_e) {} };
  const pad2 = (n) => String(n).padStart(2, "0");

  const normalizeTimeframe = (v) => {
    const s = String(v || "").trim().toLowerCase();
    return VALID_TIMEFRAMES.has(s) ? s : "month";
  };
  const normalizeHorizonMode = (v) => {
    const s = String(v || "").trim().toLowerCase();
    return VALID_MODES.has(s) ? s : "to_date";
  };
  const normalizeResolution = (v) => {
    const s = String(v || "").trim().toLowerCase();
    return VALID_RESOLUTIONS.has(s) ? s : "";
  };
  const normalizeClock = (v) => (VALID_CLOCK.has(v) ? v : "auto");
  const normalizeDate = (v) => (VALID_DATE.has(v) ? v : "auto");
  const normalizeUsdStyle = (v) => (VALID_USD.has(v) ? v : "auto");

  function parseNonNegNumber(val, fallback) {
    if (val === "" || val === null || val === undefined) return fallback;
    const n = Number(val);
    return Number.isFinite(n) && n >= 0 ? n : fallback;
  }

  function restoreAnalyticsSpan(searchStr) {
    const raw = searchStr !== undefined ? searchStr : (win.location && win.location.search) || "";
    const params = new URLSearchParams(raw);
    const urlTf = (params.get("timeframe") || params.get("tf") || "").trim().toLowerCase();
    const urlHm = (params.get("horizon_mode") || params.get("mode") || "").trim().toLowerCase();
    const urlRes = (params.get("resolution") || params.get("res") || "").trim().toLowerCase();
    const tf = VALID_TIMEFRAMES.has(urlTf) ? urlTf : normalizeTimeframe(lsGet(KEYS.timeframe));
    const hm = VALID_MODES.has(urlHm) ? urlHm : normalizeHorizonMode(lsGet(KEYS.horizonMode));
    const res = VALID_RESOLUTIONS.has(urlRes)
      ? urlRes
      : (urlRes === "auto" ? "" : normalizeResolution(lsGet(KEYS.resolution)));
    state.timeframe = tf;
    state.mode = hm;
    state.horizonMode = hm;
    state.resolution = res;
    return { timeframe: tf, mode: hm, horizonMode: hm, resolution: res };
  }

  function persistResolution(res) {
    const nextRes = normalizeResolution(res);
    state.resolution = nextRes;
    if (nextRes) lsSet(KEYS.resolution, nextRes);
    else lsDel(KEYS.resolution);
    return nextRes;
  }

  function persistAnalyticsSpan(tf, hm, res) {
    const nextTf = normalizeTimeframe(tf !== undefined ? tf : state.timeframe);
    const nextHm = normalizeHorizonMode(hm !== undefined ? hm : (state.mode || state.horizonMode));
    const nextRes = persistResolution(res !== undefined ? res : state.resolution);
    state.timeframe = nextTf;
    state.mode = nextHm;
    state.horizonMode = nextHm;
    lsSet(KEYS.timeframe, nextTf);
    lsSet(KEYS.horizonMode, nextHm);
    return { timeframe: nextTf, mode: nextHm, horizonMode: nextHm, resolution: nextRes };
  }

  function loadDisplayPrefs() {
    state.clockFormat = normalizeClock(lsGet(KEYS.clockFormat));
    state.dateFormat = normalizeDate(lsGet(KEYS.dateFormat));
    state.usdStyle = normalizeUsdStyle(lsGet(KEYS.usdStyle));
    state.creditsPurchasedUsd = parseNonNegNumber(lsGet(KEYS.creditsPurchasedUsd), null);
    state.effectivePlanCostUsd = parseNonNegNumber(lsGet(KEYS.effectivePlanCostUsd), null);
    return getDisplayPrefs();
  }

  function getDisplayPrefs() {
    return {
      clockFormat: normalizeClock(state.clockFormat),
      dateFormat: normalizeDate(state.dateFormat),
      usdStyle: normalizeUsdStyle(state.usdStyle),
      creditsPurchasedUsd: parseNonNegNumber(state.creditsPurchasedUsd, null),
      effectivePlanCostUsd: parseNonNegNumber(state.effectivePlanCostUsd, null),
    };
  }

  function setDisplayPrefs(partial) {
    const patch = partial && typeof partial === "object" ? partial : {};
    if ("clockFormat" in patch) {
      state.clockFormat = normalizeClock(patch.clockFormat);
      lsSet(KEYS.clockFormat, state.clockFormat);
    }
    if ("dateFormat" in patch) {
      state.dateFormat = normalizeDate(patch.dateFormat);
      lsSet(KEYS.dateFormat, state.dateFormat);
    }
    if ("usdStyle" in patch) {
      state.usdStyle = normalizeUsdStyle(patch.usdStyle);
      lsSet(KEYS.usdStyle, state.usdStyle);
    }
    if ("creditsPurchasedUsd" in patch) {
      const nextCred = parseNonNegNumber(patch.creditsPurchasedUsd, null);
      state.creditsPurchasedUsd = nextCred;
      if (nextCred === null) lsDel(KEYS.creditsPurchasedUsd);
      else lsSet(KEYS.creditsPurchasedUsd, nextCred);
    }
    if ("effectivePlanCostUsd" in patch) {
      const nextPlan = parseNonNegNumber(patch.effectivePlanCostUsd, null);
      state.effectivePlanCostUsd = nextPlan;
      if (nextPlan === null) lsDel(KEYS.effectivePlanCostUsd);
      else lsSet(KEYS.effectivePlanCostUsd, nextPlan);
    }
    const snapshot = getDisplayPrefs();
    if (typeof win.dispatchEvent === "function" && typeof CustomEvent === "function") {
      win.dispatchEvent(new CustomEvent("v9-display-prefs-changed", { detail: snapshot }));
    }
    return snapshot;
  }

  function getBillingOverrides() {
    return {
      creditsPurchasedUsd: parseNonNegNumber(state.creditsPurchasedUsd, null),
      effectivePlanCostUsd: parseNonNegNumber(state.effectivePlanCostUsd, null),
    };
  }

  const trimDecimalZeros = (s) => String(s).replace(/\.0+$|(\.\d*[1-9])0+$/, "$1");

  /* Strictly USD ($) formatting — never converts currency */
  function fmtUsd(val, opts) {
    const o = opts && typeof opts === "object" ? opts : {};
    const reqStyle = o.style ?? o.usdStyle;
    const style = VALID_USD.has(reqStyle) ? reqStyle : normalizeUsdStyle(state.usdStyle);
    const n = Number(val || 0);
    if (!Number.isFinite(n)) return style === "compact" ? "$0" : "$0.00";
    const abs = Math.abs(n);
    const cents = Math.round(abs * 100);
    const sign = n < 0 && cents > 0 ? "-" : "";
    if (style === "cents") {
      return `${sign}$${(cents / 100).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
    }
    if (style === "compact") {
      if (abs >= 1e9) return `${sign}$${trimDecimalZeros((abs / 1e9).toFixed(2))}B`;
      if (abs >= 1e6) return `${sign}$${trimDecimalZeros((abs / 1e6).toFixed(2))}M`;
      if (abs >= 1e3) return `${sign}$${trimDecimalZeros((abs / 1e3).toFixed(1))}k`;
      if (cents % 100 === 0) return `${sign}$${Math.round(cents / 100)}`;
      return `${sign}$${(cents / 100).toFixed(2)}`;
    }
    if (abs >= 100) {
      return cents % 100 === 0
        ? `${sign}$${(cents / 100).toLocaleString("en-US")}`
        : `${sign}$${(cents / 100).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
    }
    return `${sign}$${(cents / 100).toFixed(2)}`;
  }

  function parseDateInput(input) {
    if (input === null || input === undefined || input === "") return null;
    if (input instanceof Date) return Number.isNaN(input.getTime()) ? null : input;
    if (typeof input === "number") {
      if (!Number.isFinite(input)) return null;
      const ms = Math.abs(input) < 1e11 ? input * 1000 : input;
      const dt = new Date(ms);
      return Number.isNaN(dt.getTime()) ? null : dt;
    }
    const raw = String(input).trim();
    if (!raw) return null;
    const dateOnly = /^(\d{4})-(\d{2})-(\d{2})$/.exec(raw);
    const dt = dateOnly
      ? new Date(Number(dateOnly[1]), Number(dateOnly[2]) - 1, Number(dateOnly[3]), 12, 0, 0)
      : new Date(raw);
    return Number.isNaN(dt.getTime()) ? null : dt;
  }

  function fmtClock(input, opts) {
    const dt = parseDateInput(input);
    if (!dt) return "";
    const o = opts && typeof opts === "object" ? opts : {};
    const fmt = VALID_CLOCK.has(o.format) ? o.format : normalizeClock(state.clockFormat);
    const showSec = Boolean(o.seconds);
    if (fmt === "24h") {
      const base = `${pad2(dt.getHours())}:${pad2(dt.getMinutes())}`;
      return showSec ? `${base}:${pad2(dt.getSeconds())}` : base;
    }
    if (fmt === "12h") {
      const h24 = dt.getHours();
      const h12 = h24 % 12 || 12;
      const ap = h24 >= 12 ? "PM" : "AM";
      const base = `${h12}:${pad2(dt.getMinutes())}`;
      return `${showSec ? `${base}:${pad2(dt.getSeconds())}` : base} ${ap}`;
    }
    try {
      const intlOpts = { hour: "numeric", minute: "2-digit" };
      if (showSec) intlOpts.second = "2-digit";
      return new Intl.DateTimeFormat(undefined, intlOpts).format(dt);
    } catch (_e) {
      return `${pad2(dt.getHours())}:${pad2(dt.getMinutes())}`;
    }
  }

  function fmtDate(input, opts) {
    const dt = parseDateInput(input);
    if (!dt) return "";
    const o = opts && typeof opts === "object" ? opts : {};
    const fmt = VALID_DATE.has(o.format) ? o.format : normalizeDate(state.dateFormat);
    const y = dt.getFullYear(), m = dt.getMonth(), d = dt.getDate();
    if (fmt === "iso") return `${y}-${pad2(m + 1)}-${pad2(d)}`;
    if (fmt === "mdy") return `${MONTHS[m]} ${d}, ${y}`;
    if (fmt === "dmy") return `${d} ${MONTHS[m]} ${y}`;
    try {
      return new Intl.DateTimeFormat(undefined, { year: "numeric", month: "short", day: "numeric" }).format(dt);
    } catch (_e) {
      return `${MONTHS[m]} ${d}, ${y}`;
    }
  }

  function fmtDateTime(input, opts) {
    const dt = parseDateInput(input);
    if (!dt) return "";
    const dStr = fmtDate(dt, opts);
    const cStr = fmtClock(dt, opts);
    return dStr && cStr ? `${dStr} ${cStr}` : (dStr || cStr);
  }

  function loadPacerPools() {
    try {
      const p = JSON.parse(lsGet(KEYS.pacerPools) || "null");
      if (p && typeof p === "object") {
        return { google: p.google !== false, partner: p.partner !== false, api: p.api === true };
      }
    } catch (_e) {}
    return { google: true, partner: true, api: false };
  }

  function setPacerPoolState(poolOrPatch, enabled) {
    const next = Object.assign({}, state.pacerPools || { google: true, partner: true, api: false });
    if (poolOrPatch && typeof poolOrPatch === "object") {
      ["google", "partner", "api"].forEach((k) => { if (typeof poolOrPatch[k] === "boolean") next[k] = poolOrPatch[k]; });
    } else if (poolOrPatch === "google" || poolOrPatch === "partner" || poolOrPatch === "api") {
      next[poolOrPatch] = Boolean(enabled);
    }
    state.pacerPools = next;
    lsSet(KEYS.pacerPools, JSON.stringify(next));
    if (typeof win.dispatchEvent === "function" && typeof CustomEvent === "function") {
      win.dispatchEvent(new CustomEvent("v9-pacer-pools-changed", { detail: { pacerPools: Object.assign({}, next) } }));
    }
    return state.pacerPools;
  }

  const loadModelCaretMode = () => {
    const raw = lsGet(KEYS.modelCaret);
    return VALID_CARET.has(raw) ? raw : "avg";
  };

  const saveModelCaretMode = (mode) => {
    const next = VALID_CARET.has(mode) ? mode : "avg";
    state.modelCaretMode = next;
    lsSet(KEYS.modelCaret, next);
    return next;
  };

  restoreAnalyticsSpan();
  loadDisplayPrefs();
  state.pacerPools = loadPacerPools();
  state.modelCaretMode = loadModelCaretMode();
  if (!state.metric) state.metric = "steps";
  if (state.offset == null) state.offset = 0;

  const AnalyticsState = {
    KEYS,
    VALID_RESOLUTIONS,
    DEFAULT_DISPLAY_PREFS,
    normalizeTimeframe,
    normalizeHorizonMode,
    normalizeResolution,
    restoreAnalyticsSpan,
    persistAnalyticsSpan,
    persistResolution,
    loadDisplayPrefs,
    getDisplayPrefs,
    setDisplayPrefs,
    getBillingOverrides,
    fmtUsd,
    fmtClock,
    fmtDate,
    fmtDateTime,
    loadPacerPools,
    setPacerPoolState,
    loadModelCaretMode,
    saveModelCaretMode,
  };

  Object.assign(V9, {
    AnalyticsState,
    VALID_RESOLUTIONS,
    normalizeResolution,
    persistAnalyticsSpan,
    persistResolution,
    restoreAnalyticsSpan,
    getDisplayPrefs,
    setDisplayPrefs,
    getBillingOverrides,
    fmtUsd,
    fmtClock,
    fmtDate,
    fmtDateTime,
    setPacerPoolState,
    loadModelCaretMode,
    saveModelCaretMode,
  });
})(typeof globalThis !== "undefined" ? globalThis : (typeof window !== "undefined" ? window : {}));
