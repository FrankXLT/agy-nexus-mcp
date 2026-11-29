/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 — Instant Auth Boot & Warm sessionStorage Stats Cache */
(() => {
  const CACHE_PREFIX = "nexus_stats_cache_v1:";
  const boundForms = typeof WeakSet === "function" ? new WeakSet() : null;
  const boundInputs = typeof WeakSet === "function" ? new WeakSet() : null;
  let inFlight = false;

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
    return `${CACHE_PREFIX}tf=${encodeURIComponent(tf)}&hm=${encodeURIComponent(hm)}&off=${off}&pid=${encodeURIComponent(pid)}`;
  }

  const normalizeCacheKey = (key) => {
    const s = String(key || "");
    return !s ? "" : (s.startsWith(CACHE_PREFIX) ? s : `${CACHE_PREFIX}${s}`);
  };

  function listWarmKeys(ss) {
    const keys = [];
    if (!ss) return keys;
    if (typeof ss.key === "function" && typeof ss.length === "number") {
      for (let i = 0; i < ss.length; i += 1) { const k = ss.key(i); if (k && k.startsWith(CACHE_PREFIX)) keys.push(k); }
      return keys;
    }
    Object.keys(ss).forEach((k) => { if (k && k.startsWith(CACHE_PREFIX)) keys.push(k); });
    return keys;
  }

  function readWarmStats(key) {
    const fullKey = normalizeCacheKey(key);
    const ss = fullKey ? getStorage("sessionStorage") : null;
    if (!ss) return null;
    try {
      const raw = ss.getItem(fullKey);
      if (!raw) return null;
      const parsed = JSON.parse(raw);
      if (!parsed || typeof parsed !== "object") return null;
      if (typeof parsed.ts === "number" && "bundle" in parsed) return parsed.bundle && typeof parsed.bundle === "object" ? parsed.bundle : null;
      return parsed;
    } catch (_e) { return null; }
  }

  function isQuotaError(err) {
    return Boolean(err && (err.name === "QuotaExceededError" || err.name === "NS_ERROR_DOM_QUOTA_REACHED"
      || err.code === 22 || err.code === 1014 || /quota/i.test(String(err.message || ""))));
  }

  function trySetWarmItem(ss, fullKey, ts, payload) {
    try { ss.setItem(fullKey, JSON.stringify({ ts, bundle: payload })); return { ok: true, quota: false }; }
    catch (err) { return { ok: false, quota: isQuotaError(err) }; }
  }

  function writeWarmStats(key, bundle) {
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

  const getSubmitBtn = (form) => getEl("v9UnlockSubmitBtn") || form?.querySelector?.('button[type="submit"], input[type="submit"]') || null;
  const setAuthStatus = (msg) => { const el = getEl("v9AuthStatus"); if (el) el.textContent = msg || ""; };

  function setBusyBtn(btn, busy) {
    if (!btn) return;
    btn.disabled = Boolean(busy);
    if (busy) { btn.setAttribute?.("aria-busy", "true"); btn.textContent = "Unlocking..."; }
    else { btn.removeAttribute?.("aria-busy"); btn.textContent = "Unlock"; }
  }

  function persistPassphrase(pass) {
    const ls = getStorage("localStorage");
    const ss = getStorage("sessionStorage");
    try { ls?.setItem?.("nexus_passphrase", pass); ls?.removeItem?.("nexus_demo_mode"); } catch (_e) {}
    try { ss?.setItem?.("nexus_passphrase", pass); } catch (_e) {}
    if (typeof window !== "undefined") window.__V9_EARLY_AUTH = { unlocked: true, passphrase: pass };
  }

  async function handleUnlockSubmit(e) {
    if (e && typeof e.preventDefault === "function") e.preventDefault();
    if (inFlight) return false;
    if (typeof window !== "undefined" && window.AGY_STATIC_SHOWCASE) {
      setAuthStatus("Static showcase is read-only. Click Preview Demo Snapshot below.");
      return false;
    }
    const form = getEl("v9UnlockForm") || (e?.currentTarget?.tagName === "BUTTON" ? e.currentTarget.form : e?.currentTarget) || null;
    const passEl = getEl("v9PassInput");
    const btn = getSubmitBtn(form);
    const pass = (passEl && typeof passEl.value === "string" ? passEl.value : "").trim();
    if (!pass) {
      passEl?.setAttribute?.("aria-invalid", "true");
      passEl?.focus?.();
      setAuthStatus("Enter your workstation passphrase to unlock.");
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
        headers: { "X-Nexus-Passphrase": pass },
        cache: "no-store",
      });
      let data = null;
      try { data = await res.json(); } catch (_e) {}
      if (res && res.ok && data && data.ok === true) {
        persistPassphrase(pass);
        const earlyCb = typeof window !== "undefined" ? (window.AgyV9?.onEarlyUnlock || window.V9?.onEarlyUnlock) : null;
        if (typeof earlyCb === "function") { try { earlyCb(pass); } catch (_e) {} }
        return true;
      }
      setBusyBtn(btn, false);
      passEl?.setAttribute?.("aria-invalid", "true");
      passEl?.focus?.();
      const fallback = res && (res.status === 401 || res.status === 403)
        ? "Invalid or locked passphrase. Try again or preview Demo."
        : `Unlock failed (HTTP ${res ? res.status : "error"}).`;
      setAuthStatus((data && data.error) || fallback);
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

  const api = { buildStatsKey, readWarmStats, writeWarmStats, clearWarmStats, bindUnlockForm, handleUnlockSubmit, getBasePath };
  if (typeof window !== "undefined") window.V9AuthBoot = api;
  bindUnlockForm();
})();
