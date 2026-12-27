/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 — Instant Auth Boot & Warm sessionStorage Stats Cache */
(() => {
  const APP_VERSION = "5.6.0";
  const CACHE_PREFIX = "nexus_stats_cache_v5.6.0:";
  const CACHE_TTL_MS = 60000;
  const STALE_CACHE_PREFIX = "nexus_stats_cache_";
  const boundForms = typeof WeakSet === "function" ? new WeakSet() : null;
  const boundInputs = typeof WeakSet === "function" ? new WeakSet() : null;
  const BOOT_RETRY_DELAYS_MS = Object.freeze([1500, 3000]);
  let inFlight = false;
  let bootRetryTimer = null;

  const getEl = (id) => (typeof document !== "undefined" && typeof document.getElementById === "function" ? document.getElementById(id) : null);

  function getStorage(kind) {
    try {
      if (typeof window !== "undefined" && window[kind]) return window[kind];
      if (typeof globalThis !== "undefined" && globalThis[kind]) return globalThis[kind];
    } catch (_e) {}
    return null;
  }

  function getBasePath() {
    if (typeof window !== "undefined" && window.AgyV9?.getBasePath) return window.AgyV9.getBasePath();
    const p = typeof window !== "undefined" && typeof window.location?.pathname === "string" ? window.location.pathname : "";
    return p.replace(/\/web(?:\/v9)?(?:\/index\.html)?\/?$/, "");
  }

  function buildStatsKey(params) {
    let src = params;
    if (typeof src === "string" && typeof URLSearchParams === "function") src = new URLSearchParams(src.replace(/^\?/, ""));
    const hasGet = Boolean(src && typeof src.get === "function");
    const tf = String((hasGet ? src.get("timeframe") : src?.timeframe) || "month");
    const hm = String((hasGet ? (src.get("horizon_mode") || src.get("mode")) : (src?.horizon_mode || src?.mode)) || "to_date");
    const rawOff = hasGet ? src.get("offset") : src?.offset;
    const off = Number.isFinite(Number(rawOff)) ? Number(rawOff) : 0;
    const pid = String((hasGet ? (src.get("project_id") || src.get("soloProject")) : (src?.project_id ?? src?.soloProject)) || "");
    const ad = String((hasGet ? (src.get("anchor_date") || src.get("anchorDate")) : (src?.anchor_date ?? src?.anchorDate)) || "");
    const base = `${CACHE_PREFIX}tf=${encodeURIComponent(tf)}&hm=${encodeURIComponent(hm)}&off=${off}&pid=${encodeURIComponent(pid)}`;
    return ad ? `${base}&ad=${encodeURIComponent(ad)}` : base;
  }

  const normalizeCacheKey = (key) => {
    const s = String(key || "");
    return !s ? "" : (s.startsWith(CACHE_PREFIX) ? s : `${CACHE_PREFIX}${s}`);
  };

  function listStorageKeys(ss, prefix, excludePrefix) {
    const keys = [];
    if (!ss) return keys;
    try {
      const pushIfMatch = (k) => {
        if (typeof k === "string" && k.startsWith(prefix) && (!excludePrefix || !k.startsWith(excludePrefix))) keys.push(k);
      };
      if (typeof ss.key === "function" && typeof ss.length === "number") {
        for (let i = 0; i < ss.length; i += 1) pushIfMatch(ss.key(i));
        return keys;
      }
      Object.keys(ss).forEach(pushIfMatch);
    } catch (_e) {}
    return keys;
  }

  const listWarmKeys = (ss) => listStorageKeys(ss, CACHE_PREFIX, "");

  function clearLegacyPassphrase() {
    try { getStorage("localStorage")?.removeItem?.("nexus_passphrase"); } catch (_e) {}
    try { getStorage("sessionStorage")?.removeItem?.("nexus_passphrase"); } catch (_e) {}
  }

  function purgeStaleStatsCaches(storage) {
    clearLegacyPassphrase();
    let removed = 0;
    try {
      const ss = storage || getStorage("sessionStorage");
      if (!ss || typeof ss.removeItem !== "function") return 0;
      listStorageKeys(ss, STALE_CACHE_PREFIX, CACHE_PREFIX).forEach((k) => {
        try { ss.removeItem(k); removed += 1; } catch (_e) {}
      });
    } catch (_e) {}
    return removed;
  }

  function isReloadNavigation() {
    try {
      const perf = (typeof window !== "undefined" && window.performance)
        || (typeof performance !== "undefined" ? performance : null);
      const nav = perf && typeof perf.getEntriesByType === "function" ? perf.getEntriesByType("navigation") : null;
      return Boolean(nav && nav[0] && nav[0].type === "reload");
    } catch (_e) {
      return false;
    }
  }

  function resolveWarmKey(args, isWrite) {
    if (isWrite ? args.length >= 5 : args.length >= 4) {
      return {
        key: buildStatsKey({ project_id: args[0] || "", timeframe: args[1], horizon_mode: args[2], offset: args[3] }),
        extra: args[4],
      };
    }
    return { key: args[0], extra: args[1] };
  }

  function readWarmStats(...args) {
    const { key, extra: opts } = resolveWarmKey(args, false);
    if (!opts?.allowReloadCache && isReloadNavigation()) return null;
    const fullKey = normalizeCacheKey(key);
    const ss = fullKey ? getStorage("sessionStorage") : null;
    if (!ss) return null;
    try {
      const raw = ss.getItem(fullKey);
      if (!raw) return null;
      const parsed = JSON.parse(raw);
      if (!parsed || typeof parsed !== "object" || parsed.version !== APP_VERSION
        || (Date.now() - Number(parsed.ts || 0)) > CACHE_TTL_MS) {
        try { ss.removeItem(fullKey); } catch (_e) {}
        return null;
      }
      return parsed.bundle && typeof parsed.bundle === "object" ? parsed.bundle : null;
    } catch (_e) { return null; }
  }

  function isQuotaError(err) {
    return Boolean(err && (err.name === "QuotaExceededError" || err.name === "NS_ERROR_DOM_QUOTA_REACHED"
      || err.code === 22 || err.code === 1014 || /quota/i.test(String(err.message || ""))));
  }

  function trySetWarmItem(ss, fullKey, ts, payload) {
    try { ss.setItem(fullKey, JSON.stringify({ ts, version: APP_VERSION, bundle: payload })); return { ok: true, quota: false }; }
    catch (err) { return { ok: false, quota: isQuotaError(err) }; }
  }

  function writeWarmStats(...args) {
    const { key, extra: bundle } = resolveWarmKey(args, true);
    const fullKey = normalizeCacheKey(key);
    const ss = fullKey && bundle && typeof bundle === "object" ? getStorage("sessionStorage") : null;
    if (!ss) return false;
    const now = Date.now();
    const first = trySetWarmItem(ss, fullKey, now, bundle);
    if (first.ok) return true;
    if (!first.quota) return false;
    const slim = "ascii" in bundle ? Object.assign({}, bundle) : null;
    if (slim) {
      delete slim.ascii;
      if (trySetWarmItem(ss, fullKey, now, slim).ok) return true;
    }
    const entries = listWarmKeys(ss).filter((k) => k !== fullKey).map((k) => {
      let ts = 0;
      try { const p = JSON.parse(ss.getItem(k) || "{}"); if (p && typeof p.ts === "number") ts = p.ts; } catch (_e) {}
      return { key: k, ts };
    }).sort((a, b) => a.ts - b.ts);
    while (entries.length > 0) {
      try { ss.removeItem(entries.shift().key); } catch (_e) {}
      if (trySetWarmItem(ss, fullKey, now, bundle).ok) return true;
      if (slim && trySetWarmItem(ss, fullKey, now, slim).ok) return true;
    }
    return false;
  }

  function clearWarmStats() {
    const ss = getStorage("sessionStorage");
    if (!ss) return 0;
    let removed = 0;
    listWarmKeys(ss).forEach((k) => { try { ss.removeItem(k); removed += 1; } catch (_e) {} });
    return removed;
  }

  const getSubmitBtn = (form) => getEl("v9UnlockBtn") || getEl("v9UnlockSubmitBtn") || form?.querySelector?.('button[type="submit"], input[type="submit"]') || null;
  const setAuthStatus = (msg) => { const el = getEl("v9AuthStatus"); if (el) el.textContent = msg || ""; };

  function setBusyBtn(btn, busy) {
    if (!btn) return;
    btn.disabled = Boolean(busy);
    if (busy) { btn.setAttribute?.("aria-busy", "true"); btn.textContent = "Unlocking..."; }
    else { btn.removeAttribute?.("aria-busy"); btn.textContent = "Sign in with Password"; }
  }

  function markEarlyUnlock(data) {
    clearLegacyPassphrase();
    try { getStorage("localStorage")?.removeItem?.("nexus_demo_mode"); } catch (_e) {}
    if (typeof window !== "undefined") {
      window.__V9_EARLY_AUTH = {
        unlocked: true,
        sessionUnlocked: true,
        authMethod: data?.auth_method || "recovery_password",
      };
    }
  }

  async function handleUnlockSubmit(e) {
    if (e && typeof e.preventDefault === "function") e.preventDefault();
    if (inFlight) return false;
    if (typeof window !== "undefined" && window.AGY_STATIC_SHOWCASE) {
      setAuthStatus("Static showcase is read-only. Click Preview Demo Snapshot below.");
      return false;
    }
    if (typeof window !== "undefined" && window.__AGY_BOOT_AUTH?.password_allowed === false) {
      setAuthStatus("Recovery password login is disabled for this client IP. Use Sign in with Passkey.");
      return false;
    }
    const form = getEl("v9UnlockForm") || (e?.currentTarget?.tagName === "BUTTON" ? e.currentTarget.form : e?.currentTarget) || null;
    const passEl = getEl("v9PassInput");
    const btn = getSubmitBtn(form);
    const pass = (passEl && typeof passEl.value === "string" ? passEl.value : "").trim();
    if (!pass) {
      passEl?.setAttribute?.("aria-invalid", "true");
      passEl?.focus?.();
      setAuthStatus("Enter your recovery password to sign in.");
      return false;
    }
    passEl?.removeAttribute?.("aria-invalid");
    setAuthStatus("");
    inFlight = true;
    setBusyBtn(btn, true);
    try {
      const fetchFn = typeof fetch === "function" ? fetch : (typeof window !== "undefined" ? window.fetch : null);
      if (typeof fetchFn !== "function") throw new Error("fetch unavailable");
      const res = await fetchFn(`${getBasePath()}/web/api/auth/verify`, {
        method: "POST",
        credentials: "same-origin",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ password: pass }),
        cache: "no-store",
      });
      let data = null;
      try { data = await res.json(); } catch (_e) {}
      if (res && res.ok && data?.ok === true) {
        markEarlyUnlock(data);
        if (passEl) passEl.value = "";
        const earlyCb = typeof window !== "undefined" ? (window.AgyV9?.onEarlyUnlock || window.V9?.onEarlyUnlock) : null;
        if (typeof earlyCb === "function") { try { earlyCb(data); } catch (_e) {} }
        return true;
      }
      setBusyBtn(btn, false);
      passEl?.setAttribute?.("aria-invalid", "true");
      passEl?.focus?.();
      if (res && res.status === 403 && data?.code === "RECOVERY_IP_NOT_ALLOWED") {
        setAuthStatus(data?.error || "Recovery password login is disabled for this client IP.");
      } else {
        const fallback = res && (res.status === 401 || res.status === 403)
          ? "Invalid or locked passphrase. Try again or preview Demo."
          : `Unlock failed (HTTP ${res ? res.status : "error"}).`;
        setAuthStatus((data && data.error) || fallback);
      }
      return false;
    } catch (err) {
      setBusyBtn(btn, false);
      passEl?.focus?.();
      setAuthStatus(`Unlock failed: ${err && err.message ? err.message : "network error"}.`);
      return false;
    } finally {
      inFlight = false;
    }
  }

  function bindUnlockForm(formArg) {
    const form = formArg || getEl("v9UnlockForm");
    if (!form || typeof form.addEventListener !== "function") return false;
    const already = boundForms ? boundForms.has(form) : form.dataset?.v9AuthBootBound === "1";
    if (!already) {
      if (boundForms) boundForms.add(form);
      if (form.dataset) form.dataset.v9AuthBootBound = "1";
      form.addEventListener("submit", handleUnlockSubmit);
      const btn = getSubmitBtn(form);
      if (btn && typeof btn.addEventListener === "function" && typeof form.requestSubmit !== "function") {
        btn.addEventListener("click", handleUnlockSubmit);
      }
    }
    const passEl = getEl("v9PassInput");
    const inpBound = boundInputs ? boundInputs.has(passEl) : passEl?.dataset?.v9PassBound === "1";
    if (passEl && !inpBound && typeof passEl.addEventListener === "function") {
      if (boundInputs) boundInputs.add(passEl);
      if (passEl.dataset) passEl.dataset.v9PassBound = "1";
      passEl.addEventListener("input", () => passEl.removeAttribute?.("aria-invalid"));
    }
    return true;
  }

  function isTransientStatsError(err) {
    if (!err || err.name === "AbortError" || err instanceof ReferenceError || err instanceof RangeError) return false;
    const raw = err.status;
    if (raw !== null && raw !== undefined && raw !== "" && typeof raw !== "boolean" && Number.isFinite(Number(raw))) {
      const s = Number(raw);
      return s === 0 || s === 408 || s === 429 || s >= 500;
    }
    return true;
  }

  function clearBootRetry() {
    if (bootRetryTimer == null) return;
    if (typeof clearTimeout === "function") clearTimeout(bootRetryTimer);
    else if (typeof window !== "undefined" && typeof window.clearTimeout === "function") window.clearTimeout(bootRetryTimer);
    bootRetryTimer = null;
  }

  function scheduleBootRetry(fn, attempt = 0) {
    clearBootRetry();
    const idx = Math.max(0, Math.floor(Number(attempt) || 0));
    if (idx >= BOOT_RETRY_DELAYS_MS.length || typeof fn !== "function") return 0;
    const delay = BOOT_RETRY_DELAYS_MS[idx];
    const run = () => { bootRetryTimer = null; fn(); };
    if (typeof setTimeout === "function") bootRetryTimer = setTimeout(run, delay);
    else if (typeof window !== "undefined" && typeof window.setTimeout === "function") bootRetryTimer = window.setTimeout(run, delay);
    else return 0;
    return delay;
  }

  const api = {
    APP_VERSION,
    CACHE_PREFIX,
    CACHE_TTL_MS,
    BOOT_RETRY_DELAYS_MS,
    buildStatsKey,
    readWarmStats,
    writeWarmStats,
    clearWarmStats,
    clearLegacyPassphrase,
    purgeStaleStatsCaches,
    isReloadNavigation,
    isTransientStatsError,
    scheduleBootRetry,
    clearBootRetry,
    bindUnlockForm,
    handleUnlockSubmit,
    getBasePath,
  };
  function syncAuthDesc() {
    if (typeof window === "undefined" || window.__AGY_BOOT_AUTH?.password_allowed !== false) return;
    const descEl = getEl("v9AuthDesc");
    if (descEl) descEl.textContent = "Sign in with a Passkey to query live token metering, quotas, and workspace artifacts, or open offline demo preview.";
  }

  if (typeof window !== "undefined") window.V9AuthBoot = api;
  purgeStaleStatsCaches();
  syncAuthDesc();
  bindUnlockForm();
})();
