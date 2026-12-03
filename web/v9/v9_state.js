/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 — Shared State, Safe Tablist WeakMap, Auth Isolation & Helpers */
((global) => {
  const DEFAULT_THEME = "white", DEFAULT_DENSITY = "d2", DEFAULT_PALETTE = "maritime", DEFAULT_APPEARANCE = "light", DEFAULT_MODEL_CARET = "avg";
  const VALID_PALETTES = new Set(["maritime", "fjord", "jade", "telemetry"]);
  const VALID_APPEARANCES = new Set(["light", "dark", "auto"]);
  const VALID_CARET_MODES = new Set(["avg", "lowest", "off"]);
  const DEFAULT_PACER_POOLS = { google: true, partner: true, api: false };
  const MARITIME_LIGHT_RAMP = ["#2563EB", "#0D9488", "#6D28D9", "#4F46E5", "#0284C7", "#059669", "#0891B2", "#8B5CF6"];
  const MARITIME_DARK_RAMP = ["#60A5FA", "#2DD4BF", "#A78BFA", "#818CF8", "#38BDF8", "#34D399", "#22D3EE", "#C4B5FD"];
  const THEME_COLORS = { white: "#FFFFFF", paper: "#F6F4EF", "dark-paper": "#161513", dark: "#090D16" };
  const rawParams = new URLSearchParams(window.location.search);
  const urlDemo = rawParams.get("demo") === "1";
  const urlPass = rawParams.get("pass") || "";
  if (urlPass && window.history && typeof window.history.replaceState === "function") {
    rawParams.delete("pass");
    const qs = rawParams.toString();
    window.history.replaceState(null, "", `${window.location.pathname}${qs ? `?${qs}` : ""}${window.location.hash}`);
  }
  const urlParams = new URLSearchParams(window.location.search);
  const normalizeDensity = (d) => (d === "d3" || d === "d4" ? "d3" : DEFAULT_DENSITY);
  const normalizePalette = (p) => (VALID_PALETTES.has(p) ? p : DEFAULT_PALETTE);
  const normalizeAppearance = (m) => (VALID_APPEARANCES.has(m) ? m : DEFAULT_APPEARANCE);
  const normalizeCaretMode = (m) => (VALID_CARET_MODES.has(m) ? m : DEFAULT_MODEL_CARET);
  const isStaticShowcase = () => Boolean(window.AGY_STATIC_SHOWCASE) || window.location.hostname.endsWith(".github.io");
  const staticShowcase = isStaticShowcase();

  function loadPacerPools() {
    try {
      const p = JSON.parse(localStorage.getItem("nexus_v9_pacer_pools") || "null");
      if (!p || typeof p !== "object") return Object.assign({}, DEFAULT_PACER_POOLS);
      return {
        google: typeof p.google === "boolean" ? p.google : true,
        partner: typeof p.partner === "boolean" ? p.partner : true,
        api: typeof p.api === "boolean" ? p.api : false,
      };
    } catch (_e) { return Object.assign({}, DEFAULT_PACER_POOLS); }
  }

  function loadModelCaretMode() {
    try { return normalizeCaretMode(localStorage.getItem("nexus_v9_model_caret")); }
    catch (_e) { return DEFAULT_MODEL_CARET; }
  }

  function saveModelCaretMode(mode) {
    const next = normalizeCaretMode(mode);
    state.modelCaretMode = next;
    try { localStorage.setItem("nexus_v9_model_caret", next); } catch (_e) {}
    return next;
  }

  function loadYtdTrim() {
    try {
      const raw = localStorage.getItem("nexus_v9_ytd_trim");
      if (raw === null || raw === undefined || raw === "") return true;
      return raw !== "0" && raw !== "false";
    } catch (_e) { return true; }
  }

  function saveYtdTrim(enabled) {
    const next = typeof enabled === "string" ? (enabled !== "0" && enabled !== "false" && enabled !== "") : Boolean(enabled);
    state.ytdTrimEmpty = next;
    try { localStorage.setItem("nexus_v9_ytd_trim", next ? "1" : "0"); } catch (_e) {}
    return next;
  }

  try { localStorage.removeItem("nexus_passphrase"); } catch (_e) {}
  try { sessionStorage.removeItem("nexus_passphrase"); } catch (_e) {}
  const rawBoot = (global && global.window && global.window.__AGY_BOOT_AUTH) || (global && global.__AGY_BOOT_AUTH);
  const bootAuth = rawBoot && typeof rawBoot === "object" ? rawBoot : {};
  const state = {
    theme: localStorage.getItem("nexus_v9_theme") || DEFAULT_THEME,
    palette: normalizePalette(localStorage.getItem("nexus_v9_palette")),
    appearance: normalizeAppearance(localStorage.getItem("nexus_v9_appearance")),
    density: normalizeDensity(localStorage.getItem("nexus_v9_density")),
    surfaceView: window.location.hash === "#workspace" ? "workspace" : (window.location.hash === "#relay" ? "relay" : "analytics"),
    metric: "steps", timeframe: "month", mode: "to_date", offset: 0,
    demoMode: staticShowcase || urlDemo || (!urlPass && localStorage.getItem("nexus_demo_mode") === "1"),
    passphrase: "",
    authBoot: bootAuth,
    sessionUnlocked: Boolean(bootAuth.unlocked || bootAuth.session_unlocked || global?.window?.__V9_EARLY_AUTH?.unlocked),
    hasPasskeys: Boolean(bootAuth.has_passkeys),
    authMethod: "",
    bundle: null, releaseMeta: null, updateOptOut: null, pacerPools: loadPacerPools(),
    modelCaretMode: loadModelCaretMode(), ytdTrimEmpty: loadYtdTrim(),
    soloModel: "", soloSubagent: "", soloProject: (urlParams.get("project") || "").trim(),
    heatWeeks: window.innerWidth <= 560 ? 26 : 53, heatPinned: false, heatSelectedDate: "", heatPeriodKey: "",
    wsMode: "split", docMode: "rendered", railOpen: false,
    railPinned: localStorage.getItem("nexus_v9_rail_pinned") === "1",
    openProjects: new Set(), showAllSessionsForProject: new Set(),
    projectCapturesLoaded: new Set(), projectCapturesPending: new Set(), projectCaptureCounts: {},
    wsTree: null, wsTreePending: null, selectedSession: null, bucket: null,
    currentDocPath: "", comparePair: null, pendingArtifact: "",
    relayScope: "all", relayUnreadOnly: false, relayHideSuperseded: true, relaySelectedId: "", relayData: null,
  };

  function syncUrlState() {
    if (!window.history || typeof window.history.replaceState !== "function") return;
    const params = new URLSearchParams(window.location.search);
    if (state.demoMode && !isStaticShowcase()) params.set("demo", "1");
    else params.delete("demo");
    if (state.soloProject) params.set("project", state.soloProject);
    else params.delete("project");
    if (state.surfaceView === "workspace" && state.selectedSession) params.set("session", state.selectedSession);
    else if (state.surfaceView !== "workspace") params.delete("session");
    const qs = params.toString();
    const hash = state.surfaceView === "workspace" ? "#workspace" : (state.surfaceView === "relay" ? "#relay" : "#analytics");
    window.history.replaceState(null, "", `${window.location.pathname}${qs ? `?${qs}` : ""}${hash}`);
  }

  function getBasePath() {
    return window.location.pathname.replace(/\/web(?:\/v9)?(?:\/index\.html)?\/?$/, "");
  }

  function toAssetUrl(rel) {
    const clean = String(rel || "").replace(/^\.?\/+/, "").replace(/^web\/+/, "");
    return isStaticShowcase() ? `./${clean}` : `${getBasePath()}/web/${clean}`;
  }

  function toAbsUrl(u) {
    const s = String(u || "").replace(/[\u0000-\u0020\u007f]+/g, "").trim();
    if (!s || s.startsWith("//") || s.includes("\\")) return "";
    if (/^[a-zA-Z][a-zA-Z0-9+.-]*:/.test(s)) return /^https?:\/\//i.test(s) ? s : "";
    const href = window.location && typeof window.location.href === "string" ? window.location.href : "";
    if (typeof URL === "function" && href) {
      try {
        const resolved = new URL(s, href).href;
        return /^https?:\/\//i.test(resolved) ? resolved : "";
      } catch (_e) {}
    }
    if (s.startsWith("./") && href) return `${href.split(/[?#]/)[0].replace(/[^/]*$/, "")}${s.slice(2)}`;
    const origin = window.location && typeof window.location.origin === "string" ? window.location.origin : "";
    return origin ? `${origin}${s.startsWith("/") ? "" : "/"}${s}` : "";
  }

  function escHtml(val) {
    return String(val == null ? "" : val)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function fmtNum(val) {
    const n = Number(val || 0);
    if (!Number.isFinite(n)) return "0";
    if (Math.abs(n) >= 1e9) return `${(n / 1e9).toFixed(2)}B`;
    if (Math.abs(n) >= 1e6) return `${(n / 1e6).toFixed(2)}M`;
    if (Math.abs(n) >= 1e4) return `${(n / 1e3).toFixed(1)}k`;
    return Math.round(n).toLocaleString();
  }

  function fmtUsd(val) {
    const n = Number(val || 0);
    if (!Number.isFinite(n)) return "$0.00";
    const abs = Math.abs(n);
    const cents = Math.round(abs * 100);
    const sign = n < 0 && cents > 0 ? "-" : "";
    if (abs >= 100) {
      return cents % 100 === 0
        ? `${sign}$${(cents / 100).toLocaleString()}`
        : `${sign}$${(cents / 100).toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
    }
    return `${sign}$${(cents / 100).toFixed(2)}`;
  }

  function fmtBudgetUsd(val) {
    const n = Number(val || 0);
    if (!Number.isFinite(n)) return "$0";
    const abs = Math.abs(n);
    const cents = Math.round(abs * 100);
    const sign = n < 0 && cents > 0 ? "-" : "";
    if (cents % 100 === 0) return `${sign}$${Math.round(cents / 100)}`;
    return `${sign}$${(cents / 100).toFixed(2)}`;
  }

  function fmtBytes(bytes) {
    const b = Number(bytes || 0);
    if (b >= 1024 * 1024) return `${(b / (1024 * 1024)).toFixed(1)} MB`;
    if (b >= 1024) return `${(b / 1024).toFixed(1)} KB`;
    return `${b} B`;
  }

  function cssVar(name, fallback) {
    try {
      if (typeof getComputedStyle === "function" && typeof document !== "undefined" && document.documentElement) {
        const val = getComputedStyle(document.documentElement).getPropertyValue(name).trim();
        if (val) return val;
      }
    } catch (_e) {}
    return fallback;
  }

  function isDarkActive() {
    const dt = (typeof document !== "undefined" && document?.documentElement?.dataset?.theme) || state.theme || "";
    return String(dt).startsWith("dark");
  }

  function getRampColors() {
    const fb = isDarkActive() ? MARITIME_DARK_RAMP : MARITIME_LIGHT_RAMP;
    return fb.map((def, i) => cssVar(`--v9-series-${i}`, def));
  }

  const getPalette = () => getRampColors();

  function getSeriesColor(index) {
    const raw = Number(index || 0);
    const idx = Number.isFinite(raw) ? Math.abs(Math.trunc(raw)) % 8 : 0;
    const fb = isDarkActive() ? MARITIME_DARK_RAMP : MARITIME_LIGHT_RAMP;
    return cssVar(`--v9-series-${idx}`, fb[idx]);
  }

  const SUNSET_RE = /(argon|flash_3_8|3_8_flash|gpt_oss|gemini_3_pro|gemini_3_flash|deprecated)/;
  const MODEL_COLOR_RULES = [
    [/(^|_)carbon($|_)/, "--v9-g-1", "#3B82F6"],
    [/(^|_)neon($|_)/, "--v9-g-2", "#38BDF8"],
    [/(^|_)hydrogen($|_)/, "--v9-g-3", "#0D9488"],
    [/(^|_)(claude_opus_5_5|opus)($|_)/, "--v9-p-1", "#8B5CF6"],
    [/(^|_)(claude_sonnet_5_5|sonnet)($|_)/, "--v9-p-2", "#A855F7"],
  ];
  const SPAN_TOKEN_MAP = { wtd: "WTD", mtd: "MTD", qtd: "QTD", ytd: "YTD", "7d": "7d", "last 7d": "7d", "30d": "30d", "last 30d": "30d", "90d": "90d", "last 90d": "90d", "1d": "Today", today: "Today" };
  const DAYS_SPAN_MAP = { 1: "Today", 7: "7d", 30: "30d", 90: "90d" };
  const ROLLING_TF_MAP = { week: "7d", month: "30d", quarter: "90d", year: "52w" };
  const TO_DATE_TF_MAP = { week: "WTD", month: "MTD", quarter: "QTD", year: "YTD" };

  function getModelColor(modelOrKey, vendorFamily, isDeprecated) {
    const obj = modelOrKey && typeof modelOrKey === "object" ? modelOrKey : null;
    const keyRaw = obj ? [obj.model_key, obj.key, obj.id, obj.label, obj.short_label].filter(Boolean).join(" ") : String(modelOrKey || "");
    const keyNorm = keyRaw.toLowerCase().replace(/[\s.-]+/g, "_");
    const vendorStr = String(vendorFamily ?? obj?.vendor_family ?? obj?.pool_key ?? obj?.pool ?? "").toLowerCase();
    const deprecated = Boolean(isDeprecated ?? obj?.is_deprecated ?? obj?.is_sunset ?? obj?.deprecated ?? obj?.is_retired);
    if (deprecated || SUNSET_RE.test(keyNorm)) return cssVar("--v9-sunset-muted", "#64748B");
    const hit = MODEL_COLOR_RULES.find(([re]) => re.test(keyNorm));
    if (hit) return cssVar(hit[1], hit[2]);
    if (/(partner|claude|anthropic)/.test(vendorStr) || /(claude|opus|sonnet|haiku|anthropic|partner)/.test(keyNorm)) return cssVar("--v9-p-1", "#8B5CF6");
    if (/(google|gemini)/.test(vendorStr) || /(gemini|google|flash|pro|ultra)/.test(keyNorm)) return cssVar("--v9-g-1", "#3B82F6");
    return cssVar("--v9-sunset-muted", "#64748B");
  }

  function getActiveSpanTag(bundleOrPeriod) {
    if (typeof bundleOrPeriod === "string") {
      const s = bundleOrPeriod.trim().toLowerCase();
      if (SPAN_TOKEN_MAP[s]) return SPAN_TOKEN_MAP[s];
      if (s === "custom") return "Custom";
      return s === "window" ? "Span" : (bundleOrPeriod.trim() || "Span");
    }
    const p = (bundleOrPeriod && typeof bundleOrPeriod === "object" ? bundleOrPeriod.period || bundleOrPeriod : null) || state;
    const rawPreset = String(p.preset || p.kind || "").trim().toLowerCase();
    const rawLabel = String(p.label || "").trim(), lblLow = rawLabel.toLowerCase(), token = rawPreset || lblLow;
    if (SPAN_TOKEN_MAP[token]) return SPAN_TOKEN_MAP[token];
    if (rawPreset === "custom" || lblLow === "custom") return String(p.short_label || rawLabel || "Custom").trim() || "Custom";
    const tf = String(p.timeframe || "").trim().toLowerCase();
    const hm = String(p.horizon_mode || p.mode || "").trim().toLowerCase();
    const daysTag = DAYS_SPAN_MAP[Number(p.days)];
    if ((hm === "rolling" || (!tf && hm !== "to_date")) && daysTag) return daysTag;
    if (hm === "rolling" && ROLLING_TF_MAP[tf]) return ROLLING_TF_MAP[tf];
    if (tf && Number(p.offset || 0) !== 0) return String(p.short_label || rawLabel || "Span").trim() || "Span";
    if (TO_DATE_TF_MAP[tf]) return TO_DATE_TF_MAP[tf];
    const fb = String(p.short_label || rawLabel || "").trim();
    return fb && fb.toLowerCase() !== "window" ? fb : "Span";
  }

  function formatActiveDaysText(count) {
    const raw = Number(count || 0), n = Number.isFinite(raw) ? Math.max(0, Math.round(raw)) : 0;
    return `${n} active ${n === 1 ? "day" : "days"}`;
  }

  function syncPressed(attr, activeVal) {
    if (typeof document === "undefined" || typeof document.querySelectorAll !== "function") return;
    document.querySelectorAll(`[${attr}]`).forEach((b) => b.setAttribute("aria-pressed", String(b.getAttribute(attr) === activeVal)));
  }

  function dispatchEv(name, detail) {
    if (typeof window.dispatchEvent === "function" && typeof CustomEvent === "function") {
      window.dispatchEvent(new CustomEvent(name, { detail }));
    }
  }

  function setRootAttr(attr, val) {
    if (typeof document !== "undefined" && typeof document?.documentElement?.setAttribute === "function") {
      document.documentElement.setAttribute(attr, val);
    }
  }

  function applyTheme(theme) {
    const allowed = new Set(["white", "paper", "dark-paper", "dark"]);
    const next = allowed.has(theme) ? theme : DEFAULT_THEME;
    const isDark = next.startsWith("dark");
    state.theme = next;
    setRootAttr("data-theme", next);
    try { localStorage.setItem("nexus_v9_theme", next); } catch (_e) {}
    if (typeof document !== "undefined" && typeof document.querySelector === "function") {
      document.querySelector('meta[name="theme-color"]')?.setAttribute("content", THEME_COLORS[next] || (isDark ? "#090D16" : "#FFFFFF"));
      document.querySelector('meta[name="color-scheme"]')?.setAttribute("content", isDark ? "dark" : "light");
    }
    syncPressed("data-v9-theme", next);
    if (typeof document !== "undefined" && typeof document.querySelectorAll === "function") {
      const isPaper = next === "paper" || next === "dark-paper";
      document.querySelectorAll("[data-v9-paper]").forEach((b) => b.setAttribute("aria-pressed", String(isPaper)));
    }
    dispatchEv("v9-theme-changed", { theme: next });
  }

  function applyPalette(pal) {
    const next = normalizePalette(pal);
    state.palette = next;
    setRootAttr("data-palette", next);
    try { localStorage.setItem("nexus_v9_palette", next); } catch (_e) {}
    syncPressed("data-v9-palette", next);
    dispatchEv("v9-palette-changed", { palette: next });
  }

  let mqlRef = null;
  let mqlHandler = null;
  function clearAppearanceMql() {
    if (mqlRef && mqlHandler) {
      if (typeof mqlRef.removeEventListener === "function") mqlRef.removeEventListener("change", mqlHandler);
      else if (typeof mqlRef.removeListener === "function") mqlRef.removeListener(mqlHandler);
    }
    mqlRef = null;
    mqlHandler = null;
  }

  function applyAppearance(mode, surfaceVariant) {
    const next = normalizeAppearance(mode);
    const isPaper = surfaceVariant === undefined
      ? (state.theme === "paper" || state.theme === "dark-paper")
      : (surfaceVariant === true || surfaceVariant === "paper" || surfaceVariant === "dark-paper");
    state.appearance = next;
    try { localStorage.setItem("nexus_v9_appearance", next); } catch (_e) {}
    syncPressed("data-v9-appearance", next);
    clearAppearanceMql();
    const mql = typeof window.matchMedia === "function" ? window.matchMedia("(prefers-color-scheme: dark)") : null;
    const isDark = next === "dark" || (next === "auto" && Boolean(mql && mql.matches));
    if (next === "auto" && mql) {
      mqlRef = mql;
      mqlHandler = (ev) => {
        const paperNow = state.theme === "paper" || state.theme === "dark-paper";
        applyTheme((ev && ev.matches) ? (paperNow ? "dark-paper" : "dark") : (paperNow ? "paper" : "white"));
      };
      if (typeof mql.addEventListener === "function") mql.addEventListener("change", mqlHandler);
      else if (typeof mql.addListener === "function") mql.addListener(mqlHandler);
    }
    applyTheme(isDark ? (isPaper ? "dark-paper" : "dark") : (isPaper ? "paper" : "white"));
  }

  function setPacerPoolState(poolOrPatch, enabled) {
    const next = Object.assign({}, state.pacerPools || DEFAULT_PACER_POOLS);
    if (poolOrPatch && typeof poolOrPatch === "object") {
      ["google", "partner", "api"].forEach((k) => { if (typeof poolOrPatch[k] === "boolean") next[k] = poolOrPatch[k]; });
    } else if (poolOrPatch === "google" || poolOrPatch === "partner" || poolOrPatch === "api") {
      next[poolOrPatch] = Boolean(enabled);
    }
    state.pacerPools = next;
    try { localStorage.setItem("nexus_v9_pacer_pools", JSON.stringify(next)); } catch (_e) {}
    dispatchEv("v9-pacer-pools-changed", { pacerPools: Object.assign({}, next) });
    return state.pacerPools;
  }

  function applyDensity(density) {
    const next = normalizeDensity(density);
    state.density = next;
    setRootAttr("data-density", next);
    try { localStorage.setItem("nexus_v9_density", next); } catch (_e) {}
    syncPressed("data-v9-density", next);
  }

  let toastTimer = null;
  function showToast(msg) {
    const el = document.getElementById("v9Toast");
    if (!el || !msg) return;
    el.textContent = msg;
    el.classList.remove("hidden");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => el.classList.add("hidden"), 2400);
  }

  async function copyText(text, label) {
    if (!text) return false;
    try {
      await navigator.clipboard.writeText(String(text));
      showToast(label || "Copied to clipboard");
      return true;
    } catch (_e) {
      return false;
    }
  }

  function authHeaders(extra) {
    const out = extra && typeof extra === "object" && !(extra instanceof Headers) && !Array.isArray(extra)
      ? Object.assign({}, extra)
      : {};
    if (state.passphrase && !("X-Nexus-Passphrase" in out) && !("x-nexus-passphrase" in out)) {
      out["X-Nexus-Passphrase"] = state.passphrase;
    }
    return out;
  }

  async function apiFetch(subPath, init) {
    const opts = Object.assign({}, init || {});
    opts.credentials = opts.credentials || "same-origin";
    const hdrs = new Headers(opts.headers || {});
    if (state.passphrase && !hdrs.has("X-Nexus-Passphrase")) {
      hdrs.set("X-Nexus-Passphrase", state.passphrase);
    }
    opts.headers = hdrs;
    const url = `${getBasePath()}${subPath.startsWith("/") ? subPath : `/${subPath}`}`;
    const res = await fetch(url, opts);
    if (!res.ok) {
      let detail = `HTTP ${res.status}`;
      try {
        const j = await res.json();
        if (j && j.error) detail = j.error;
      } catch (_e) {}
      const err = new Error(detail);
      err.status = res.status;
      throw err;
    }
    return res.json();
  }

  function bindDialogLightDismiss() {
    if ("closedBy" in HTMLDialogElement.prototype) return;
    document.querySelectorAll('dialog[closedby="any"]').forEach((dlg) => {
      let downOut = false;
      const isOutside = (ev) => {
        const r = dlg.getBoundingClientRect();
        return ev.clientX < r.left || ev.clientX > r.right || ev.clientY < r.top || ev.clientY > r.bottom;
      };
      dlg.addEventListener("pointerdown", (ev) => { downOut = ev.target === dlg && isOutside(ev); });
      dlg.addEventListener("pointerup", (ev) => { if (downOut && ev.target === dlg && isOutside(ev)) dlg.close(); });
    });
  }

  const tablistHandlers = new WeakMap();
  function initTabsA11y(tablist, onSelect) {
    if (!tablist) return;
    tablistHandlers.set(tablist, onSelect);
    if (tablist.dataset.v9TabsBound === "1") return;
    tablist.dataset.v9TabsBound = "1";
    tablist.addEventListener("keydown", (ev) => {
      const tabs = Array.from(tablist.querySelectorAll('[role="tab"]'));
      const idx = tabs.indexOf(document.activeElement);
      if (idx < 0 || !tabs.length) return;
      let next = idx;
      if (ev.key === "ArrowRight") next = (idx + 1) % tabs.length;
      else if (ev.key === "ArrowLeft") next = (idx - 1 + tabs.length) % tabs.length;
      else if (ev.key === "Home") next = 0;
      else if (ev.key === "End") next = tabs.length - 1;
      else return;
      ev.preventDefault();
      tabs[next].focus();
      const cb = tablistHandlers.get(tablist);
      if (typeof cb === "function") cb(tabs[next]);
    });
  }

  function registerServiceWorker() {
    if (isStaticShowcase() || !("serviceWorker" in navigator)) return;
    navigator.serviceWorker.register(`${getBasePath()}/web/sw.js`, { scope: `${getBasePath() || ""}/` }).catch(() => {});
    const assetTag = document.querySelector('meta[name="agy-asset-tag"]')?.getAttribute("content") || "4.9.3";
    let swReloading = false;
    navigator.serviceWorker.addEventListener("controllerchange", () => {
      if (swReloading || sessionStorage.getItem("nexus_sw_reloaded") === assetTag) return;
      swReloading = true;
      sessionStorage.setItem("nexus_sw_reloaded", assetTag);
      window.location.reload();
    });
  }

  function syncShowcaseBar() {
    const el = typeof document !== "undefined" && typeof document.getElementById === "function"
      ? document.getElementById("v9ShowcaseBar")
      : null;
    if (el && el.classList && typeof el.classList.toggle === "function") {
      el.classList.toggle("hidden", !isStaticShowcase());
    }
  }

  const isLiveAuthenticated = () => Boolean(!state.demoMode && (state.sessionUnlocked || state.passphrase));

  window.AgyV9 = Object.assign(window.AgyV9 || {}, {
    state, urlParams, isStaticShowcase, isLiveAuthenticated, syncShowcaseBar, syncUrlState, getBasePath, toAssetUrl, toAbsUrl,
    escHtml, fmtNum, fmtUsd, fmtBudgetUsd, fmtBytes, cssVar, getPalette, getRampColors, getSeriesColor,
    getModelColor, getActiveSpanTag, formatActiveDaysText,
    applyTheme, applyPalette, applyAppearance, applyDensity, setPacerPoolState,
    loadModelCaretMode, saveModelCaretMode, loadYtdTrim, saveYtdTrim,
    showToast, copyText, authHeaders, apiFetch, registerServiceWorker, bindDialogLightDismiss, initTabsA11y,
  });

  setRootAttr("data-palette", state.palette);
  if (state.appearance === "auto" && typeof window.matchMedia === "function") applyAppearance("auto");
  syncShowcaseBar();
  if (typeof document !== "undefined" && document.readyState === "loading" && typeof document.addEventListener === "function") {
    document.addEventListener("DOMContentLoaded", syncShowcaseBar, { once: true });
  }
})(typeof globalThis !== "undefined" ? globalThis : (typeof window !== "undefined" ? window : {}));
