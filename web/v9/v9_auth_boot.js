/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 — Instant Auth Boot & Warm sessionStorage Stats Cache */
(() => {
  const APP_VERSION = "5.6.5";
  const CACHE_PREFIX = "nexus_stats_cache_v5.6.5:";
  const CACHE_TTL_MS = 60000;
  const WARM_MAX_BYTES = 480000;
  const STALE_CACHE_PREFIX = "nexus_stats_cache_";
  const SPEED_KEEP_KEYS = Object.freeze({ by_role: 1, by_model: 1, by_project: 1, total_runs: 1, model_total_runs: 1, runs_5h: 1, runs_7d: 1, schema_version: 1, scatter_tables: 1, scatter_cols: 1, scatter_deferred: 1 });
  const WIRE_KEEP_KEYS = Object.freeze(["total_recorded_calls", "avg_kb", "max_kb", "total_mcp_tokens", "budget_compliance_pct", "by_product", "top_subtools", "plotted_calls_count", "truncated", "window_start", "window_end", "wire_deferred"]);
  const WARM_STRIP_KEYS = Object.freeze(["ascii", "ascii_report_default", "ascii_report_quick", "ascii_report_rich", "ascii_mobile_dashboard", "ascii_mobile_report", "project_session_tree", "error_summary", "code_health", "api_digest", "difficulty_workload", "doorway_cidr_radar"]);
  const WARM_TIER2_KEYS = Object.freeze(["subagent_series", "model_series", "workspace_series", "project_hierarchy", "home_billing", "project_billing", "error_summary", "speed_first_pass", "subagent_role_breakdown", "model_rate_card", "run_advisor", "daily_cost_by_pool", "all_workspaces"]);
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

  const SCATTER_RES_ALIASES = Object.freeze({
    "1": "1h", "1h": "1h",
    "6": "6h", "6h": "6h",
    "12": "12h", "12h": "12h",
    "24": "1d", "1d": "1d",
    "48": "2d", "2d": "2d",
    "168": "1w", "7d": "1w", "1w": "1w",
    "336": "2w", "2w": "2w",
    "720": "1mo", "30d": "1mo", "1mo": "1mo",
  });

  function normScatterRes(raw) {
    if (typeof raw !== "string" && (typeof raw !== "number" || !Number.isFinite(raw))) return "";
    const k = String(raw).trim().toLowerCase();
    return Object.hasOwn(SCATTER_RES_ALIASES, k) ? SCATTER_RES_ALIASES[k] : "";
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
    const res = normScatterRes(hasGet ? (src.get("res") || src.get("resolution")) : (src?.res || src?.resolution));
    const base = `${CACHE_PREFIX}tf=${encodeURIComponent(tf)}&hm=${encodeURIComponent(hm)}&off=${off}&pid=${encodeURIComponent(pid)}`;
    const withAd = ad ? `${base}&ad=${encodeURIComponent(ad)}` : base;
    return res ? `${withAd}&res=${encodeURIComponent(res)}` : withAd;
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

  function slimHierarchyProject(p) {
    if (!p || typeof p !== "object") return p;
    const copy = Object.assign({}, p, { sessions: [] });
    if ("files" in copy) copy.files = [];
    if ("commits" in copy) copy.commits = [];
    if (Array.isArray(copy.projects)) copy.projects = copy.projects.map(slimHierarchyProject);
    return copy;
  }

  function slimBundleForWarmCache(bundle) {
    if (!bundle || typeof bundle !== "object") return bundle;
    const out = Object.assign({}, bundle, { _slim_warm: true });
    WARM_STRIP_KEYS.forEach((k) => { delete out[k]; });
    if (bundle.speed_first_pass && typeof bundle.speed_first_pass === "object") {
      const sp = bundle.speed_first_pass, spOut = {};
      Object.keys(sp).forEach((k) => {
        if (Object.hasOwn(SPEED_KEEP_KEYS, k) || k.startsWith("has_") || k.startsWith("bucket_") || k.startsWith("window_")) spOut[k] = sp[k];
      });
      spOut.scatter_runs = []; spOut.runs = []; spOut.model_runs = [];
      spOut.project_runs = []; spOut.session_runs = []; spOut.effort_medians = {};
      out.speed_first_pass = spOut;
    }
    if (bundle.wire_telemetry && typeof bundle.wire_telemetry === "object") {
      const wt = bundle.wire_telemetry, wtOut = {};
      WIRE_KEEP_KEYS.forEach((k) => { if (Object.hasOwn(wt, k)) wtOut[k] = wt[k]; });
      wtOut.window_calls = []; wtOut.recent_calls = []; wtOut.calls = []; wtOut.points = [];
      out.wire_telemetry = wtOut;
    }
    if (bundle.project_hierarchy && typeof bundle.project_hierarchy === "object") {
      const ph = Object.assign({}, bundle.project_hierarchy);
      if (Array.isArray(ph.top_projects)) ph.top_projects = ph.top_projects.map(slimHierarchyProject);
      if (Array.isArray(ph.idle_projects)) ph.idle_projects = ph.idle_projects.map(slimHierarchyProject);
      if (Array.isArray(ph.projects)) ph.projects = ph.projects.map(slimHierarchyProject);
      if (Array.isArray(ph.other_projects)) ph.other_projects = ph.other_projects.map(slimHierarchyProject);
      else if (ph.other_projects && typeof ph.other_projects === "object") ph.other_projects = slimHierarchyProject(ph.other_projects);
      out.project_hierarchy = ph;
    }
    return out;
  }

  function getWarmPayloadBytes(json) {
    const utf16 = json.length * 2;
    return typeof TextEncoder === "function" ? Math.max(utf16, new TextEncoder().encode(json).length) : utf16;
  }

  function trySetWarmJson(ss, fullKey, json) {
    try { ss.setItem(fullKey, json); return { ok: true, quota: false }; }
    catch (err) { return { ok: false, quota: isQuotaError(err) }; }
  }

  function writeWarmStats(...args) {
    const { key, extra: bundle } = resolveWarmKey(args, true);
    const fullKey = normalizeCacheKey(key);
    const ss = fullKey && bundle && typeof bundle === "object" ? getStorage("sessionStorage") : null;
    if (!ss) return false;
    let json = "";
    try {
      const now = Date.now(), warm = slimBundleForWarmCache(bundle);
      json = JSON.stringify({ ts: now, version: APP_VERSION, bundle: warm });
      if (getWarmPayloadBytes(json) > WARM_MAX_BYTES) {
        WARM_TIER2_KEYS.forEach((k) => { delete warm[k]; });
        json = JSON.stringify({ ts: now, version: APP_VERSION, bundle: warm });
      }
    } catch (_e) { return false; }
    if (!json || getWarmPayloadBytes(json) > WARM_MAX_BYTES) return false;
    const first = trySetWarmJson(ss, fullKey, json);
    if (first.ok) return true;
    if (!first.quota) return false;
    const entries = listWarmKeys(ss).filter((k) => k !== fullKey).map((k) => {
      let ts = 0;
      try { const p = JSON.parse(ss.getItem(k) || "{}"); if (p && typeof p.ts === "number") ts = p.ts; } catch (_e) {}
      return { key: k, ts };
    }).sort((a, b) => a.ts - b.ts);
    while (entries.length > 0) {
      try { ss.removeItem(entries.shift().key); } catch (_e) {}
      const res = trySetWarmJson(ss, fullKey, json);
      if (res.ok) return true;
      if (!res.quota) return false;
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

  const PENDING_APPROVE_KEY = "agy_pending_approve_req";
  const SAFE_REQ_RE = /^lreq_[A-Za-z0-9_-]+$/;
  const cleanMeta = (v, maxLen) => String(v || "").replace(/[\x00-\x1f\x7f<>]/g, "").trim().slice(0, maxLen);
  const getSubmitBtn = (form) => getEl("v9UnlockBtn") || getEl("v9UnlockSubmitBtn") || form?.querySelector?.('button[type="submit"], input[type="submit"]') || null;
  const getAuthMsgEl = () => getEl("v9AuthStatus") || getEl("v9AuthErr") || getEl("v9AuthMsg");

  function readQueuedApproveMeta() {
    try {
      const n = typeof window !== "undefined" ? (window.V9?.Notifications?.readPendingApprove?.() || window.AgyV9?.Notifications?.readPendingApprove?.()) : null;
      const normalize = (src, fallbackRid) => {
        const obj = src && typeof src === "object" ? src : null;
        const rid = String(obj ? (obj.request_id || obj.pending_approve_request_id || fallbackRid || "") : (fallbackRid || "")).trim();
        return SAFE_REQ_RE.test(rid) ? { request_id: rid, match_code: cleanMeta(obj?.match_code, 16), project_name: cleanMeta(obj?.project_name, 80) } : null;
      };
      if (n && typeof n === "object") return normalize(n, "");
      const ss = getStorage("sessionStorage");
      const raw = ss?.getItem?.(PENDING_APPROVE_KEY);
      let parsed = null;
      if (raw) { try { parsed = JSON.parse(raw); } catch (_e) { parsed = null; } }
      const hasObjRid = Boolean(parsed && typeof parsed === "object" && (parsed.request_id || parsed.pending_approve_request_id));
      return normalize(parsed, hasObjRid ? "" : ss?.getItem?.("pending_approve_request_id"));
    } catch (_e) { return null; }
  }

  function formatPendingApproveMsg(meta) {
    if (!meta || !meta.request_id) return "";
    const code = String(meta.match_code || "").trim(), proj = String(meta.project_name || "").trim();
    return "Session expired — sign in with Passkey to approve lease" + (code ? " [" + code + "]" : "") + (proj ? " (" + proj + ")" : "") + ".";
  }

  function applyPersistentApproveNotice(el, meta) {
    const target = el || getAuthMsgEl(), msg = formatPendingApproveMsg(meta || readQueuedApproveMeta());
    if (!target || !msg) return false;
    target.textContent = msg;
    target.classList?.remove?.("hidden");
    target.classList?.add?.("is-persistent", "v9-auth-status-persistent");
    target.setAttribute?.("data-persistent", "1");
    target.setAttribute?.("role", "alert");
    return true;
  }

  function setAuthStatus(msg, opts) {
    const el = getAuthMsgEl();
    if (!el) return;
    const meta = readQueuedApproveMeta(), isAuthPrompt = !msg || Boolean(opts?.authRequired || opts?.status === 401 || opts?.status === 403);
    if (meta && !opts?.force && (isAuthPrompt || el.getAttribute?.("data-persistent") === "1")) { applyPersistentApproveNotice(el, meta); return; }
    el.textContent = msg || "";
    if (!meta || opts?.force) {
      el.classList?.remove?.("is-persistent", "v9-auth-status-persistent");
      el.removeAttribute?.("data-persistent");
      el.setAttribute?.("role", "status");
    }
  }

  function showAuthOverlay(reasonMsg, opts) {
    const ov = getEl("v9AuthOverlay"), shell = getEl("v9AppShell");
    ov?.classList?.remove?.("hidden"); ov?.removeAttribute?.("aria-hidden");
    shell?.classList?.add?.("hidden");
    const meta = readQueuedApproveMeta();
    if (meta) applyPersistentApproveNotice(null, meta); else setAuthStatus(reasonMsg || "", opts);
    return Boolean(meta);
  }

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
        setAuthStatus("", { force: true });
        if (passEl) passEl.value = "";
        const earlyCb = typeof window !== "undefined" ? (window.AgyV9?.onEarlyUnlock || window.V9?.onEarlyUnlock) : null;
        if (typeof earlyCb === "function") { try { earlyCb(data); } catch (_e) {} }
        return true;
      }
      setBusyBtn(btn, false);
      passEl?.setAttribute?.("aria-invalid", "true");
      passEl?.focus?.();
      if (res && res.status === 403 && data?.code === "RECOVERY_IP_NOT_ALLOWED") {
        setAuthStatus(data?.error || "Recovery password login is disabled for this client IP.", { status: 403, authRequired: true });
      } else {
        const isAuthErr = Boolean(res && (res.status === 401 || res.status === 403));
        const fallback = isAuthErr ? "Invalid or locked passphrase. Try again or preview Demo." : `Unlock failed (HTTP ${res ? res.status : "error"}).`;
        setAuthStatus((data && data.error) || fallback, isAuthErr ? { status: res.status, authRequired: true } : undefined);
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
    WARM_MAX_BYTES,
    BOOT_RETRY_DELAYS_MS,
    buildStatsKey,
    slimBundleForWarmCache,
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
    readQueuedApproveMeta,
    showAuthOverlay,
    setAuthStatus,
    setAuthMsg: setAuthStatus,
    syncPendingApproveBanner: applyPersistentApproveNotice,
  };
  function syncAuthDesc() {
    if (typeof window === "undefined" || window.__AGY_BOOT_AUTH?.password_allowed !== false) return;
    const descEl = getEl("v9AuthDesc");
    if (descEl) descEl.textContent = "Sign in with a Passkey to query live token metering, quotas, and workspace artifacts, or open offline demo preview.";
  }
  function syncBootPendingApproveBanner() {
    const ov = getEl("v9AuthOverlay");
    const visible = Boolean(!ov || (!ov.classList?.contains?.("hidden") && !ov.hidden && ov.getAttribute?.("aria-hidden") !== "true"));
    if (visible && readQueuedApproveMeta()) applyPersistentApproveNotice();
    if (ov && typeof MutationObserver === "function") {
      try {
        const obs = new MutationObserver(() => {
          const isVis = !ov.classList?.contains?.("hidden") && !ov.hidden && ov.getAttribute?.("aria-hidden") !== "true";
          if (isVis && readQueuedApproveMeta()) applyPersistentApproveNotice();
        });
        obs.observe(ov, { attributes: true, attributeFilter: ["class", "hidden", "aria-hidden"] });
      } catch (_e) {}
    }
  }

  if (typeof window !== "undefined") window.V9AuthBoot = api;
  purgeStaleStatsCaches();
  syncAuthDesc();
  bindUnlockForm();
  syncBootPendingApproveBanner();
})();
