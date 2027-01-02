/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 — WebAuthn Passkeys, Session Auth Probe & Scoped Leases UI */
(() => {
  const root = typeof window !== "undefined" ? window : globalThis;
  const B64URL_RE = /^[A-Za-z0-9_-]+$/;
  const TRANSPORT_LABELS = { internal: "This device", hybrid: "Cross-device QR", usb: "Security key", nfc: "NFC key", ble: "Bluetooth" };
  const DEFAULT_LEASE_META = { allowed_hours: [1, 2, 4, 8, 12], allowed_revisit_seconds: [900, 1800, 3600, 7200, 14400], allowed_approval_window_seconds: [900, 1800, 3600], default_max_hours: 4, default_revisit_seconds: 3600, approval_window_seconds: 1800 };
  const APPROVAL_WIN_OPTS = [[900, "15m"], [1800, "30m"], [3600, "1h"]];
  const boundEls = typeof WeakSet === "function" ? new WeakSet() : null;
  let lastRpId = "", cachedUserId = "", confirmRevokePasskeyId = "", lastHasPasskeys = false;
  let lastPasskeys = [], lastLeases = [], loginBusy = false, registerBusy = false, lockAllBusy = false, savingDefaults = false, grantBusy = false, syncSeq = 0, leaseSavedTimer = null, leaseTickTimer = null;
  let lastLeaseCounts = { standing_count: undefined, timed_count: undefined };
  let lastLeaseDefaults = { max_duration_hours: 4, revisit_seconds: 3600, approval_window_seconds: 1800 };
  let lastRequestSummary = { pending: [], expired: [], active_count: 0, expired_count: 0, approval_window_seconds: 1800, latest_expired: null, fetched_at_ms: 0 };

  const getV9 = () => { const v9 = root.V9 || root.AgyV9 || {}; if (!root.AgyV9) root.AgyV9 = v9; if (!root.V9) root.V9 = v9; return v9; };
  const getState = () => { const V9 = getV9(); return (V9.state = V9.state || {}); };
  const getLeaseUi = () => getV9().LeaseUI || root.V9?.LeaseUI || root.AgyV9?.LeaseUI || null;
  const cloneMeta = (s) => ({ allowed_hours: (s?.allowed_hours || DEFAULT_LEASE_META.allowed_hours).slice(), allowed_revisit_seconds: (s?.allowed_revisit_seconds || DEFAULT_LEASE_META.allowed_revisit_seconds).slice(), allowed_approval_window_seconds: (s?.allowed_approval_window_seconds || DEFAULT_LEASE_META.allowed_approval_window_seconds).slice(), default_max_hours: Number(s?.default_max_hours || 4), default_revisit_seconds: Number(s?.default_revisit_seconds || 3600), approval_window_seconds: Number(s?.approval_window_seconds || 1800) });
  let leaseMeta = cloneMeta(getLeaseUi()?.DEFAULT_META || DEFAULT_LEASE_META);

  const formatTransportLabel = (t) => TRANSPORT_LABELS[String(t || "").trim().toLowerCase()] || "Passkey";
  const getEl = (id) => (typeof document !== "undefined" && typeof document.getElementById === "function" ? document.getElementById(id) : null);
  const isResOk = (res) => Boolean(res && (res.ok === true || (res.ok === undefined && (res.status == null || (res.status >= 200 && res.status < 300)))));
  const isValidBase64Url = (s) => typeof s === "string" && s.length > 0 && s.length % 4 !== 1 && B64URL_RE.test(s);
  const isCancelErr = (err) => Boolean(err && (err.name === "NotAllowedError" || err.name === "AbortError"));
  const cleanIdStr = (cred) => String((cred && (cred.id || cred.rawId)) || "").replace(/=+$/, "");
  const isWebAuthnAvailable = () => Boolean(typeof root.PublicKeyCredential !== "undefined" && typeof navigator !== "undefined" && navigator.credentials && typeof navigator.credentials.get === "function" && typeof navigator.credentials.create === "function");
  const appendAll = (p, kids) => { kids.forEach((k) => { if (k) p.appendChild(k); }); return p; };
  const insertBeforeOrAppend = (p, n, ref) => (ref && typeof p?.insertBefore === "function" ? p.insertBefore(n, ref) : p?.appendChild?.(n));
  const checkVerifyOk = (res, msg, status) => { if (!res || res.ok !== false) return res; const err = new Error(res.error || msg); err.status = res.status || status; err.code = res.code || ""; throw err; };

  const getApiRoot = () => { const V9 = getV9(), st = getState(); return typeof st.apiRoot === "string" && st.apiRoot.trim() ? st.apiRoot.trim().replace(/\/+$/, "") : typeof V9.getBasePath === "function" ? String(V9.getBasePath() || "").replace(/\/+$/, "") : (typeof root.location?.pathname === "string" ? root.location.pathname : "").replace(/\/web(?:\/v9)?(?:\/index\.html)?\/?$/, ""); };
  function base64urlToUint8Array(input) {
    if (input instanceof Uint8Array || input instanceof ArrayBuffer) return input instanceof Uint8Array ? input : new Uint8Array(input);
    const clean = String(input || "").replace(/=+$/, ""); if (!isValidBase64Url(clean)) throw new Error("Invalid Base64URL string.");
    const b64 = clean.replace(/-/g, "+").replace(/_/g, "/"), bin = atob(b64 + (b64.length % 4 ? "=".repeat(4 - (b64.length % 4)) : "")), out = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i += 1) out[i] = bin.charCodeAt(i); return out;
  }
  function uint8ArrayToBase64url(buf) {
    if (typeof buf === "string") return buf.replace(/=+$/, "");
    const bytes = buf instanceof Uint8Array ? buf : new Uint8Array(buf || 0); let bin = "";
    for (let i = 0; i < bytes.length; i += 1) bin += String.fromCharCode(bytes[i]);
    return btoa(bin).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
  }
  function parseWebAuthnOptions(raw, jsonMethod, listKey) {
    const opts = Object.assign({}, raw || {});
    if (typeof root.PublicKeyCredential?.[jsonMethod] === "function") { try { return root.PublicKeyCredential[jsonMethod](opts); } catch (_e) {} }
    if (opts.challenge) opts.challenge = base64urlToUint8Array(opts.challenge);
    if (opts.user?.id) opts.user = Object.assign({}, opts.user, { id: base64urlToUint8Array(opts.user.id) });
    if (Array.isArray(opts[listKey])) opts[listKey] = opts[listKey].map((c) => Object.assign({}, c, { id: base64urlToUint8Array(c.id) }));
    return opts;
  }
  function serializeCredential(cred) {
    if (!cred) return null; if (typeof cred.toJSON === "function") return cred.toJSON();
    const r = cred.response || {}, rawId = cred.rawId ? uint8ArrayToBase64url(cred.rawId) : (cred.id || "");
    const out = { id: cred.id || rawId, rawId, type: cred.type || "public-key", clientExtensionResults: typeof cred.getClientExtensionResults === "function" ? cred.getClientExtensionResults() : (cred.clientExtensionResults || {}), response: {} };
    if (cred.authenticatorAttachment) out.authenticatorAttachment = cred.authenticatorAttachment;
    if (r.clientDataJSON) out.response.clientDataJSON = uint8ArrayToBase64url(r.clientDataJSON);
    if (r.attestationObject) { out.response.attestationObject = uint8ArrayToBase64url(r.attestationObject); if (typeof r.getTransports === "function") out.response.transports = r.getTransports(); else if (Array.isArray(r.transports)) out.response.transports = r.transports.slice(); }
    else { if (r.authenticatorData) out.response.authenticatorData = uint8ArrayToBase64url(r.authenticatorData); if (r.signature) out.response.signature = uint8ArrayToBase64url(r.signature); if ("userHandle" in r) out.response.userHandle = r.userHandle ? uint8ArrayToBase64url(r.userHandle) : null; }
    return out;
  }
  async function apiJson(subPath, init) {
    const V9 = getV9(), st = getState(), opts = Object.assign({ credentials: "same-origin" }, init || {});
    if (typeof V9.apiFetch === "function" && !st.apiRoot) return V9.apiFetch(subPath, opts);
    const hdrs = typeof Headers === "function" ? new Headers(opts.headers || {}) : Object.assign({}, opts.headers || {});
    if (st.passphrase) { if (typeof hdrs.set === "function") { if (!hdrs.has("X-Nexus-Passphrase")) hdrs.set("X-Nexus-Passphrase", st.passphrase); } else if (!hdrs["X-Nexus-Passphrase"]) hdrs["X-Nexus-Passphrase"] = st.passphrase; }
    opts.headers = hdrs; const res = await fetch(`${getApiRoot()}${subPath.startsWith("/") ? subPath : `/${subPath}`}`, opts);
    let data = null; try { data = await res.json(); } catch (_e) {}
    if (!isResOk(res)) { const err = new Error((data && data.error) || `HTTP ${res ? res.status : "error"}`); err.status = res ? res.status : 0; if (data && data.code) err.code = data.code; throw err; }
    return data;
  }
  const postJson = (subPath, body) => apiJson(subPath, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body || {}) });
  const patchJson = (subPath, body) => apiJson(subPath, { method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body || {}) });
  function el(tag, className, text, attrs) {
    const node = document.createElement(tag);
    if (className) { node.className = className; if (String(className).split(/\s+/).includes("hidden")) node.classList?.add?.("hidden"); }
    if (text !== undefined && text !== null) node.textContent = String(text);
    if (attrs) Object.entries(attrs).forEach(([k, v]) => (k === "role" || k === "for" || k.startsWith("aria-") || k.startsWith("data-") ? node.setAttribute?.(k, String(v)) : (node[k] = v)));
    return node;
  }
  const mkBtn = (className, text, onClick, attrs) => { const b = el("button", className, text, Object.assign({ type: "button" }, attrs || {})); if (typeof onClick === "function") b.addEventListener?.("click", onClick); return b; };
  const setBtnBusy = (b, busy, busyLabel, idleLabel) => { if (!b) return; b.disabled = Boolean(busy); if (busy) { b.setAttribute?.("aria-busy", "true"); b.textContent = busyLabel; } else { b.removeAttribute?.("aria-busy"); b.textContent = idleLabel; } };
  const setAuthError = (msg) => { const text = String(msg || "").trim(), errEl = getEl("v9AuthErr"), stEl = getEl("v9AuthStatus"); if (errEl) { errEl.textContent = text; errEl.classList?.toggle?.("hidden", !text); } else if (stEl) stEl.textContent = text; };
  const setSettingsStatus = (msg, isError) => { const n = getEl("v9PasskeysStatus"); if (!n) return; const t = String(msg || "").trim(); n.textContent = t; n.classList?.toggle?.("hidden", !t); n.classList?.toggle?.("is-error", Boolean(t && isError)); };
  const bindUnlockBtn = (btn) => { if (!btn || btn.dataset?.v9PkBound === "1" || (boundEls && boundEls.has(btn))) return; if (btn.dataset) btn.dataset.v9PkBound = "1"; boundEls?.add(btn); btn.addEventListener?.("click", () => loginWithPasskey()); };

  function ensurePasskeyOverlayControls() {
    const overlay = getEl("v9AuthOverlay"); let unlockBtn = getEl("v9PasskeyUnlockBtn"), note = getEl("v9PasskeySupportNote");
    if (!unlockBtn && overlay && typeof document.createElement === "function") {
      const row = el("div", "v9-passkey-gate-row", "", { id: "v9PasskeyUnlockRow" }); unlockBtn = el("button", "v9-nav-btn v9-btn-primary v9-passkey-cta hidden", "Sign in with Passkey", { type: "button", id: "v9PasskeyUnlockBtn" });
      row.appendChild(unlockBtn); const anchor = getEl("v9AuthStatus"); if (anchor && anchor.parentNode === overlay) overlay.insertBefore(row, anchor); else overlay.appendChild(row);
    }
    if (!note && unlockBtn?.parentNode && typeof document.createElement === "function") { note = el("span", "v9-passkey-note hidden", "", { id: "v9PasskeySupportNote" }); unlockBtn.parentNode.appendChild(note); }
    bindUnlockBtn(unlockBtn); return { btn: unlockBtn, note, row: getEl("v9PasskeyUnlockRow") };
  }
  const getBootAuth = () => { const st = getState(); return st.authBoot && typeof st.authBoot === "object" ? st.authBoot : (root.__AGY_BOOT_AUTH && typeof root.__AGY_BOOT_AUTH === "object" ? root.__AGY_BOOT_AUTH : null); };
  function updateBootAuth(patch) {
    const prev = getBootAuth() || {}, raw = root.__AGY_BOOT_AUTH, clean = {};
    if (patch && typeof patch === "object") Object.entries(patch).forEach(([k, v]) => { if (v !== undefined) clean[k] = v; });
    const next = Object.assign({}, prev, clean);
    if (next.password_allowed === undefined && typeof raw?.password_allowed === "boolean") next.password_allowed = raw.password_allowed;
    if (next.passkey_count === undefined && raw?.passkey_count != null) next.passkey_count = raw.passkey_count;
    getState().authBoot = next; if (raw && typeof raw === "object") Object.assign(raw, next); return next;
  }
  function syncPasswordGate(boot) {
    const b = boot || getBootAuth(); if (!b || typeof b !== "object") return;
    const pwRow = getEl("v9PasswordUnlockRow"), note = getEl("v9RecoveryUnavailableNote"), hasPk = Boolean(b.has_passkeys || b.passkey_enabled || Number(b.passkey_count || 0) > 0);
    if (b.password_allowed === false) { pwRow?.classList?.add?.("hidden"); note?.classList?.toggle?.("hidden", Boolean(hasPk || b.unlocked)); }
    else if (b.password_allowed === true) { pwRow?.classList?.remove?.("hidden"); note?.classList?.add?.("hidden"); }
  }
  const clearWarmStatsCache = () => { const V9 = getV9(); V9.AuthBoot?.clearWarmStats?.(); if (root.V9AuthBoot && root.V9AuthBoot !== V9.AuthBoot) root.V9AuthBoot.clearWarmStats?.(); };
  function syncPasskeyButton(hasPasskeysArg) {
    const b = getBootAuth();
    if (typeof hasPasskeysArg === "boolean") lastHasPasskeys = hasPasskeysArg; else if (!lastHasPasskeys && (b?.has_passkeys || b?.passkey_enabled || Number(b?.passkey_count || 0) > 0)) lastHasPasskeys = true;
    const V9 = getV9(), isStatic = typeof V9.isStaticShowcase === "function" && V9.isStaticShowcase(), { btn: unlockBtn, note, row } = ensurePasskeyOverlayControls(), webauthnOk = isWebAuthnAvailable();
    const showBtn = Boolean(!isStatic && lastHasPasskeys && webauthnOk), showNote = Boolean(!isStatic && lastHasPasskeys && !webauthnOk);
    if (row) row.classList?.toggle?.("hidden", !(showBtn || showNote)); if (unlockBtn) unlockBtn.classList?.toggle?.("hidden", !showBtn);
    if (note) { note.textContent = showNote ? "Passkeys registered; WebAuthn unavailable in this browser." : ""; note.classList?.toggle?.("hidden", !showNote); }
    return showBtn;
  }
  function syncFromBootAuth() {
    const st = getState(), rawBoot = root.__AGY_BOOT_AUTH;
    if (rawBoot && typeof rawBoot === "object") st.authBoot = Object.assign({}, st.authBoot || {}, rawBoot);
    const boot = getBootAuth(); if (boot) updateBootAuth(boot);
    const hasPk = Boolean(boot && (boot.has_passkeys || boot.passkey_enabled || Number(boot.passkey_count || 0) > 0));
    if (hasPk) syncPasskeyButton(true); else { lastHasPasskeys = false; if (getEl("v9PasskeyUnlockRow")) syncPasskeyButton(false); else bindUnlockBtn(getEl("v9PasskeyUnlockBtn")); }
    syncPasswordGate(boot); return boot;
  }
  const signalCred = (m, p) => (typeof root.PublicKeyCredential?.[m] === "function" ? root.PublicKeyCredential[m](p).catch((e) => console.warn(`PublicKeyCredential.${m} failed:`, e)) : Promise.resolve());
  const signalUnknown = (rpId, credentialId) => (rpId && isValidBase64Url(credentialId) ? signalCred("signalUnknownCredential", { rpId, credentialId }) : Promise.resolve());
  const signalAcceptedList = (rpId, userId, passkeys) => (rpId && isValidBase64Url(userId) ? signalCred("signalAllAcceptedCredentials", { rpId, userId, allAcceptedCredentialIds: (Array.isArray(passkeys) ? passkeys : []).map((p) => String((p && p.id) || "").replace(/=+$/, "")).filter(isValidBase64Url) }) : Promise.resolve());
  async function triggerUnlockedHydration(data, opts) {
    const V9 = getV9(), cb = typeof opts === "function" ? opts : opts?.onAuthenticated;
    getEl("v9AuthOverlay")?.classList?.add?.("hidden"); getEl("v9AppShell")?.classList?.remove?.("hidden");
    if (typeof cb === "function") return cb(data);
    const hydrateOpts = opts && typeof opts === "object" && opts.refresh ? { refresh: true } : undefined, fn = V9.hydrateUnlocked || root.V9?.hydrateUnlocked || root.AgyV9?.hydrateUnlocked || V9.reloadAll || root.V9?.reloadAll || root.AgyV9?.reloadAll;
    return typeof fn === "function" ? (hydrateOpts ? fn(data, hydrateOpts) : fn(data)) : data;
  }
  async function probeAuthStatus(opts) {
    const V9 = getV9(), st = getState(), isDemo = () => Boolean(st.demoMode || (typeof V9.isStaticShowcase === "function" && V9.isStaticShowcase()));
    const onProbeErr = (extra) => { syncPasskeyButton(Boolean(getBootAuth()?.has_passkeys)); syncPasswordGate(getBootAuth()); return Object.assign({ authenticated: false, error: true }, extra); };
    if (isDemo()) { syncPasskeyButton(false); return { authenticated: false, demo: true }; }
    try {
      const res = await fetch(`${getApiRoot()}/web/api/auth/status`, { method: "GET", credentials: "same-origin", cache: "no-store" });
      if (!isResOk(res)) return onProbeErr({ status: res?.status || 0 });
      const data = await res.json().catch(() => ({})); if (isDemo()) { syncPasskeyButton(false); return { authenticated: false, demo: true }; }
      if (data.rp_id) lastRpId = String(data.rp_id); if (data.user_id && isValidBase64Url(String(data.user_id))) cachedUserId = String(data.user_id);
      const unlocked = Boolean(data.authenticated === true || data.unlocked === true), prevBoot = getBootAuth() || {}, rawCnt = data.passkey_count ?? data.registered_count;
      const hasPasskeys = Boolean(data.has_passkeys || data.passkeys_registered || Number(rawCnt || 0) > 0), passkeyCount = rawCnt != null && Number.isFinite(Number(rawCnt)) ? Math.max(0, Math.round(Number(rawCnt))) : (hasPasskeys ? (Number(prevBoot.passkey_count) > 0 ? Number(prevBoot.passkey_count) : 1) : 0);
      const patch = { unlocked, has_passkeys: hasPasskeys, passkey_enabled: Boolean(data.passkey_enabled ?? hasPasskeys), passkey_count: passkeyCount, session_unlocked: Boolean(data.session_unlocked ?? (unlocked && (data.auth_method === "passkey_session" || prevBoot.session_unlocked))), cookie_valid: Boolean(data.cookie_valid ?? (unlocked && data.auth_method === "passkey_session")) };
      if (typeof data.password_allowed === "boolean") patch.password_allowed = data.password_allowed;
      const nextBoot = updateBootAuth(patch); syncPasskeyButton(hasPasskeys); syncPasswordGate(nextBoot);
      if (unlocked) { st.sessionUnlocked = true; st.authMethod = data.auth_method || st.authMethod || "passkey_session"; st.demoMode = false; await triggerUnlockedHydration(data.authenticated === true ? data : Object.assign({}, data, { authenticated: true }), opts); }
      return data;
    } catch (_err) { return onProbeErr(); }
  }
  async function loginWithPasskey(opts) {
    if (loginBusy) return { ok: false, busy: true };
    const st = getState(), unlockBtn = getEl("v9PasskeyUnlockBtn"), pwAllowed = () => getBootAuth()?.password_allowed !== false;
    if (!isWebAuthnAvailable()) { setAuthError("Passkeys require a WebAuthn-capable browser over HTTPS or localhost."); return { ok: false, error: "WEBAUTHN_UNAVAILABLE" }; }
    loginBusy = true; setAuthError(""); setBtnBusy(unlockBtn, true, "Signing in...", "Sign in with Passkey"); let rpId = lastRpId, credId = "";
    try {
      const optRes = await postJson("/web/api/auth/passkey/login/options", {}), rawOpts = optRes.options || optRes;
      rpId = String(optRes.rp_id || rawOpts.rpId || rawOpts.rp?.id || rpId || ""); if (rpId) lastRpId = rpId;
      let rawCred; try { rawCred = await navigator.credentials.get({ publicKey: parseWebAuthnOptions(rawOpts, "parseRequestOptionsFromJSON", "allowCredentials") }); }
      catch (err) { if (isCancelErr(err)) { setAuthError(pwAllowed() ? "Passkey sign-in was cancelled. Try again or enter your passphrase." : "Passkey sign-in was cancelled. Try again with your passkey."); return { ok: false, cancelled: true }; } setAuthError((err && err.message) || "Passkey prompt failed."); return { ok: false, error: err?.name || "WEBAUTHN_GET_FAILED" }; }
      const credential = serializeCredential(rawCred); credId = cleanIdStr(credential); if (!credential || !credId) { setAuthError("No passkey credential returned."); return { ok: false, error: "EMPTY_CREDENTIAL" }; }
      const verified = checkVerifyOk(await postJson("/web/api/auth/passkey/login/verify", { challenge_id: optRes.challenge_id, credential }), "Passkey verification failed.", 401);
      st.sessionUnlocked = true; st.authMethod = verified.auth_method || "passkey_session"; st.demoMode = false; st.bundle = null;
      const pkPatch = { unlocked: true, session_unlocked: true, has_passkeys: true, passkey_enabled: true, cookie_valid: true };
      if (typeof verified?.password_allowed === "boolean") pkPatch.password_allowed = verified.password_allowed;
      if (verified?.passkey_count != null && Number.isFinite(Number(verified.passkey_count))) pkPatch.passkey_count = Math.max(1, Math.round(Number(verified.passkey_count))); else if (!(Number(getBootAuth()?.passkey_count) > 0)) pkPatch.passkey_count = 1;
      syncPasswordGate(updateBootAuth(pkPatch)); try { localStorage.removeItem("nexus_demo_mode"); } catch (_e) {}
      clearWarmStatsCache(); setAuthError(""); await triggerUnlockedHydration(verified, typeof opts === "function" ? { onAuthenticated: opts } : Object.assign({}, opts || {})); return verified;
    } catch (err) {
      if (err && (err.status === 404 || err.code === "CREDENTIAL_NOT_FOUND")) { await signalUnknown(rpId, credId); setAuthError(pwAllowed() ? "This passkey is no longer registered. Sign in with your passphrase or another passkey." : "This passkey is no longer registered. Sign in with another registered passkey."); }
      else setAuthError((err && err.message) || "Passkey verification failed.");
      return { ok: false, status: err?.status || 0, error: err?.message || "LOGIN_FAILED" };
    } finally { loginBusy = false; setBtnBusy(unlockBtn, false, "Signing in...", "Sign in with Passkey"); }
  }
  function clearLeaseAndPasskeyCaches() {
    stopLeaseTicker(); confirmRevokePasskeyId = ""; lastPasskeys = []; lastLeases = [];
    lastLeaseCounts = { standing_count: undefined, timed_count: undefined };
    lastRequestSummary = { pending: [], expired: [], active_count: 0, expired_count: 0, approval_window_seconds: lastLeaseDefaults.approval_window_seconds, latest_expired: null, fetched_at_ms: 0 };
    if (getEl("v9PasskeysList")) getEl("v9PasskeysList").textContent = "";
    if (getEl("v9LeasesList")) getEl("v9LeasesList").textContent = "";
    getLeaseUi()?.resetState?.(); renderRequestStatus();
  }
  function resetToLockedUI(reasonMsg) {
    const V9 = getV9(), st = getState();
    clearLeaseAndPasskeyCaches(); st.sessionUnlocked = false; st.authMethod = "";
    if (getBootAuth()) syncPasswordGate(updateBootAuth({ unlocked: false, session_unlocked: false, cookie_valid: false }));
    V9.Settings?.closeDialog?.(false);
    if (typeof V9.lockDashboard === "function") V9.lockDashboard(reasonMsg); else if (typeof V9.handleUnauthorized === "function") V9.handleUnauthorized(reasonMsg || "");
    else { getEl("v9AppShell")?.classList?.add?.("hidden"); getEl("v9AuthOverlay")?.classList?.remove?.("hidden"); }
    setAuthError(reasonMsg || "");
  }
  function clearQueuedApproveState() {
    try { getV9().Notifications?.clearPendingApprove?.(); } catch (_err) {}
    try { if (typeof sessionStorage !== "undefined") { sessionStorage.removeItem("agy_pending_approve_req"); sessionStorage.removeItem("pending_approve_request_id"); } } catch (_err) {}
  }
  async function logoutSession(lockLeases = false) { const st = getState(); if (!Boolean(st.demoMode || (!st.passphrase && !st.sessionUnlocked))) { try { await postJson("/web/api/auth/logout", { lock_leases: Boolean(lockLeases) }); } catch (_err) {} } clearQueuedApproveState(); resetToLockedUI(""); await probeAuthStatus(); return { ok: true, lock_leases: Boolean(lockLeases) }; }
  async function lockAllLeases() {
    if (lockAllBusy) return { ok: false, busy: true };
    const V9 = getV9(), lockBtn = getEl("v9LockAllLeasesBtn"); lockAllBusy = true; setBtnBusy(lockBtn, true, "Locking...", "Lock All Leases");
    try { const res = await postJson("/web/api/leases/lock-all", {}); V9.showToast?.("Locked all scoped leases and signed out"); clearQueuedApproveState(); resetToLockedUI("All scoped leases locked. Sign in to continue."); await probeAuthStatus(); return res; }
    catch (err) { const msg = (err && err.message) || "Failed to lock active leases."; setSettingsStatus(msg, true); V9.showToast?.(msg); return { ok: false, error: err?.message || "LOCK_ALL_FAILED" }; }
    finally { lockAllBusy = false; setBtnBusy(lockBtn, false, "Locking...", "Lock All Leases"); }
  }
  const formatDuration = (seconds) => { const ui = getLeaseUi(); if (typeof ui?.formatDuration === "function") return ui.formatDuration(seconds); const s = Math.max(0, Math.round(Number.isFinite(Number(seconds)) ? Number(seconds) : 0)), m = Math.floor(s / 60); return s < 60 ? `${s}s` : m < 60 ? `${m}m` : `${Math.floor(m / 60)}h${m % 60 ? ` ${m % 60}m` : ""}`; };
  const formatTimestamp = (val) => { if (!val) return "Never"; const d = typeof val === "number" ? new Date(val * 1000) : new Date(val); if (Number.isNaN(d.getTime())) return String(val); const V9 = getV9(); return typeof V9.fmtDateTime === "function" ? V9.fmtDateTime(d) : d.toLocaleString(undefined, { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" }); };
  async function loadPasskeys() { const res = await apiJson("/web/api/auth/passkeys", { method: "GET", cache: "no-store" }); if (res?.rp_id) lastRpId = String(res.rp_id); if (res?.user_id && isValidBase64Url(String(res.user_id))) cachedUserId = String(res.user_id); return Array.isArray(res) ? res : (res?.passkeys || []); }
  function collectWorkspaceProjects() {
    const st = getState(), b = st.bundle || {}, h = b.project_hierarchy || {}, out = [], seen = new Set();
    const pushProj = (p) => { if (!p || typeof p !== "object" || p.is_rollup) return; const pid = String(p.project_id || p.id || "").trim(), pname = String(p.project_name || p.name || pid).trim(), key = (pid || pname).toLowerCase(); if (key && key !== "__other_projects__" && !seen.has(key)) { seen.add(key); out.push({ project_id: pid || pname, project_name: pname || pid }); } };
    [b.projects, h.top_projects, h.idle_projects, st.wsTree?.projects, h.other_projects?.sessions].forEach((arr) => { if (Array.isArray(arr)) arr.forEach(pushProj); });
    return out;
  }
  function updateLeaseMeta(res) {
    if (!res || Array.isArray(res)) { lastLeaseCounts = { standing_count: undefined, timed_count: undefined }; return; }
    const normCnt = (v) => (v != null && Number.isFinite(Number(v)) ? Math.max(0, Math.round(Number(v))) : undefined);
    lastLeaseCounts = { standing_count: normCnt(res.standing_count), timed_count: normCnt(res.timed_count) };
    if (Array.isArray(res.allowed_hours) && res.allowed_hours.length) leaseMeta.allowed_hours = res.allowed_hours.map(Number).filter((n) => Number.isFinite(n) && n > 0);
    if (Array.isArray(res.allowed_revisit_seconds) && res.allowed_revisit_seconds.length) leaseMeta.allowed_revisit_seconds = res.allowed_revisit_seconds.map(Number).filter((n) => Number.isFinite(n) && n > 0);
    if (Array.isArray(res.allowed_approval_window_seconds) && res.allowed_approval_window_seconds.length) leaseMeta.allowed_approval_window_seconds = res.allowed_approval_window_seconds.map(Number).filter((n) => Number.isFinite(n) && n > 0);
    const mh = Number(res.default_max_hours ?? res.max_duration_hours), rs = Number(res.default_revisit_seconds ?? res.revisit_seconds);
    const aw = Number(res.approval_window_seconds || lastLeaseDefaults.approval_window_seconds || 1800);
    if (Number.isFinite(mh) && mh > 0) { leaseMeta.default_max_hours = mh; lastLeaseDefaults.max_duration_hours = mh; }
    if (Number.isFinite(rs) && rs > 0) { leaseMeta.default_revisit_seconds = rs; lastLeaseDefaults.revisit_seconds = rs; }
    if (Number.isFinite(aw) && aw > 0) { lastLeaseDefaults.approval_window_seconds = aw; leaseMeta.approval_window_seconds = aw; }
  }
  function normalizeRequestSummary(data) {
    const src = data && typeof data === "object" ? (data.request_summary && typeof data.request_summary === "object" ? data.request_summary : data) : {};
    const pending = Array.isArray(src.pending) ? src.pending : (Array.isArray(data?.requests) ? data.requests : []);
    const expired = Array.isArray(src.expired) ? src.expired : [];
    const active_count = Number.isFinite(Number(src.active_count)) ? Math.max(0, Math.round(Number(src.active_count))) : pending.length;
    const expired_count = Number.isFinite(Number(src.expired_count)) ? Math.max(0, Math.round(Number(src.expired_count))) : expired.length;
    const aw = Number(src.approval_window_seconds || data?.approval_window_seconds || lastLeaseDefaults.approval_window_seconds || 1800);
    const latest_expired = src.latest_expired && typeof src.latest_expired === "object" ? src.latest_expired : (expired[0] || null);
    return { pending, expired, active_count, expired_count, approval_window_seconds: Number.isFinite(aw) && aw > 0 ? aw : 1800, latest_expired, fetched_at_ms: Date.now() };
  }
  async function loadLeases() { const res = await apiJson("/web/api/leases", { method: "GET", cache: "no-store" }); updateLeaseMeta(res); return Array.isArray(res) ? res : (res?.leases || res?.items || []); }
  async function loadLeaseRequestSummary() {
    const res = await apiJson("/web/api/leases/requests", { method: "GET", cache: "no-store" });
    lastRequestSummary = normalizeRequestSummary(res);
    if (res?.approval_window_seconds || res?.request_summary?.approval_window_seconds) { lastLeaseDefaults.approval_window_seconds = lastRequestSummary.approval_window_seconds; leaseMeta.approval_window_seconds = lastRequestSummary.approval_window_seconds; }
    if (Array.isArray(res?.allowed_approval_window_seconds) && res.allowed_approval_window_seconds.length) leaseMeta.allowed_approval_window_seconds = res.allowed_approval_window_seconds.map(Number).filter((n) => Number.isFinite(n) && n > 0);
    renderRequestStatus(); if (lastRequestSummary.active_count > 0) startLeaseTicker(lastLeases);
    return lastRequestSummary;
  }
  async function loadLeaseSettings() { const leases = await loadLeases(); syncLeaseDefaultControls(); renderLeaseList(leases); return leases; }
  function setLeaseStatus(msg, isError) { const node = getEl("v9LeasesStatus"); if (!node) { if (isError && msg) setSettingsStatus(msg, true); return; } const text = String(msg || "").trim(); node.textContent = text; node.classList?.toggle?.("hidden", !text); node.classList?.toggle?.("is-error", Boolean(text && isError)); }
  async function syncPasskeyListAfterChange(rpId, userId) { const list = await loadPasskeys(); if (getBootAuth()) updateBootAuth({ has_passkeys: list.length > 0, passkey_enabled: list.length > 0, passkey_count: list.length }); await signalAcceptedList(rpId, userId, list); renderPasskeyList(list); }
  async function registerPasskey(labelArg) {
    if (registerBusy) return { ok: false, busy: true };
    const V9 = getV9(), inp = getEl("v9PasskeyLabelInput"), regBtn = getEl("v9RegisterPasskeyBtn");
    if (!isWebAuthnAvailable()) { setSettingsStatus("WebAuthn is unavailable in this browser context.", true); return { ok: false, error: "WEBAUTHN_UNAVAILABLE" }; }
    const label = String(labelArg !== undefined ? labelArg : (inp ? inp.value : "")).trim().slice(0, 80);
    registerBusy = true; setSettingsStatus("", false); setBtnBusy(regBtn, true, "Registering...", "Register Passkey"); let rpId = lastRpId, credId = "";
    try {
      const optRes = await postJson("/web/api/auth/passkey/register/options", { label }), rawOpts = optRes.options || optRes;
      rpId = String(optRes.rp_id || rawOpts.rp?.id || rpId || ""); if (rpId) lastRpId = rpId;
      if (rawOpts.user?.id && isValidBase64Url(String(rawOpts.user.id))) cachedUserId = String(rawOpts.user.id);
      const credential = serializeCredential(await navigator.credentials.create({ publicKey: parseWebAuthnOptions(rawOpts, "parseCreationOptionsFromJSON", "excludeCredentials") }));
      credId = cleanIdStr(credential); if (!credential || !credId) throw new Error("No passkey credential created.");
      let verifyRes;
      try { verifyRes = checkVerifyOk(await postJson("/web/api/auth/passkey/register/verify", { challenge_id: optRes.challenge_id, credential, label }), "Registration verify failed.", 400); }
      catch (verifyErr) { if (verifyErr?.status !== 409 && verifyErr?.code !== "DUPLICATE_CREDENTIAL") await signalUnknown(rpId, credId); throw verifyErr; }
      if (inp) inp.value = ""; V9.showToast?.("Passkey registered"); await syncPasskeyListAfterChange(rpId, String(verifyRes?.user_id || cachedUserId)); return verifyRes;
    } catch (err) {
      if (isCancelErr(err)) { setSettingsStatus("Passkey registration was cancelled.", false); return { ok: false, cancelled: true }; }
      setSettingsStatus((err && err.message) || "Passkey registration failed.", true); return { ok: false, error: err?.message || "REGISTER_FAILED" };
    } finally { registerBusy = false; setBtnBusy(regBtn, false, "Registering...", "Register Passkey"); }
  }
  async function revokePasskey(id) {
    const V9 = getV9(), cleanId = String(id || "").trim(); if (!cleanId) return { ok: false };
    try { const res = await postJson(`/web/api/auth/passkeys/${encodeURIComponent(cleanId)}/revoke`, {}); confirmRevokePasskeyId = ""; V9.showToast?.("Passkey revoked"); await syncPasskeyListAfterChange(String(res?.rp_id || lastRpId), String(res?.user_id || cachedUserId)); return res; }
    catch (err) { setSettingsStatus((err && err.message) || "Failed to revoke passkey.", true); return { ok: false, error: err?.message || "REVOKE_FAILED" }; }
  }
  async function grantStandingLease(payload) {
    if (grantBusy) return { ok: false, busy: true };
    const V9 = getV9(), btn = getEl("v9GrantStandingLeaseBtn"), chatInp = getEl("v9StandingLeaseChatInput"), projSel = getEl("v9StandingLeaseProjectSelect");
    const selOpt = projSel?.options && projSel.selectedIndex >= 0 ? projSel.options[projSel.selectedIndex] : null;
    const projectId = String(payload?.project_id ?? projSel?.value ?? "").trim(), projectName = String(payload?.project_name ?? selOpt?.textContent ?? "").trim(), chatLabel = String(payload?.chat_label ?? chatInp?.value ?? "").trim().slice(0, 80);
    if (!projectId && !projectName) { setLeaseStatus("Select a workspace project first.", true); return { ok: false, error: "PROJECT_REQUIRED" }; }
    grantBusy = true; setLeaseStatus("", false); setBtnBusy(btn, true, "Granting...", "+ Standing Read-Only");
    try { const res = await postJson("/web/api/leases", { standing: true, scope: "read_only", project_id: projectId, project_name: projectName, chat_label: chatLabel }); if (chatInp) chatInp.value = ""; setLeaseStatus("Standing Read-Only lease granted.", false); V9.showToast?.("Standing Read-Only lease granted"); await loadLeaseSettings(); return res; }
    catch (err) { setLeaseStatus((err && err.message) || "Failed to grant standing lease.", true); return { ok: false, error: err?.message || "GRANT_STANDING_FAILED" }; }
    finally { grantBusy = false; setBtnBusy(btn, false, "Granting...", "+ Standing Read-Only"); }
  }
  const isDlgOpen = (d) => Boolean(d && (d.open === true || (typeof d.getAttribute === "function" && d.getAttribute("open") !== null)));
  const isSettingsDialogOpen = () => { const drawer = getEl("v9ProfileDrawer"), panel = getEl("v9DrawerPanelLeases") || getEl("v9DrawerPanelSettings"); return (isDlgOpen(drawer) && !panel?.hidden && !panel?.classList?.contains?.("hidden")) || isDlgOpen(getEl("v9SettingsDialog")); };
  const stopLeaseTicker = () => { if (leaseTickTimer) { if (typeof clearInterval === "function") clearInterval(leaseTickTimer); leaseTickTimer = null; } };
  const bindSettingsDialogClose = () => [getEl("v9ProfileDrawer"), getEl("v9SettingsDialog")].forEach((dlg) => { if (!dlg || dlg.dataset?.v9LeaseCloseBound === "1" || (boundEls && boundEls.has(dlg))) return; if (dlg.dataset) dlg.dataset.v9LeaseCloseBound = "1"; boundEls?.add(dlg); dlg.addEventListener?.("close", stopLeaseTicker); });
  function tickRequestCountdowns() {
    const host = getEl("v9LeaseRequestStatus"); if (!host) return 0;
    const nodes = [], walk = (n) => Array.from(n?.children || []).forEach((c) => { if (c?.getAttribute?.("data-req-expires-ms") != null) nodes.push(c); walk(c); }); walk(host);
    const nowMs = Date.now(), fmt = getLeaseUi()?.formatApprovalCountdown || formatDuration; let active = 0, expiredNow = false;
    nodes.forEach((n) => {
      const expMs = Number(n.getAttribute?.("data-req-expires-ms")); if (!Number.isFinite(expMs) || expMs <= 0) return;
      const rem = Math.max(0, Math.round((expMs - nowMs) / 1000)); n.textContent = fmt(rem);
      if (rem > 0) active += 1; else expiredNow = true;
    });
    if (expiredNow && !active && lastRequestSummary) { lastRequestSummary.active_count = 0; renderRequestStatus(); }
    return active;
  }
  function startLeaseTicker(leases) {
    bindSettingsDialogClose();
    const arr = Array.isArray(leases) ? leases : (leases?.leases || leases?.items || []), ui = getLeaseUi();
    const hasTimed = arr.some((l) => l && !l.revoked && l.standing !== true) && typeof ui?.tickLeaseCountdowns === "function", hasPendingReq = Number(lastRequestSummary?.active_count || 0) > 0;
    if (!isSettingsDialogOpen() || (!hasTimed && !hasPendingReq) || typeof setInterval !== "function") { stopLeaseTicker(); return; }
    if (!leaseTickTimer) {
      leaseTickTimer = setInterval(() => {
        if (!isSettingsDialogOpen()) { stopLeaseTicker(); return; }
        const h = getEl("v9LeasesList"), leaseTicks = h && typeof getLeaseUi()?.tickLeaseCountdowns === "function" ? Number(getLeaseUi().tickLeaseCountdowns(h, formatDuration) || 0) : 0;
        const reqTicks = Number(lastRequestSummary?.active_count || 0) > 0 ? tickRequestCountdowns() : 0;
        if (!(leaseTicks > 0 || reqTicks > 0)) stopLeaseTicker();
      }, 1000);
      leaseTickTimer?.unref?.();
    }
  }
  const syncLeaseTicker = (leases) => startLeaseTicker(leases);
  async function updateLease(leaseId, patch, rowEl) {
    const V9 = getV9(), cleanId = String(leaseId || "").trim(); if (!cleanId) return { ok: false }; rowEl?.setAttribute?.("data-pending", "1");
    try { const res = await patchJson(`/web/api/leases/${encodeURIComponent(cleanId)}`, patch || {}); setLeaseStatus("", false); V9.showToast?.("Lease updated"); await loadLeaseSettings(); return res; }
    catch (err) { setLeaseStatus((err && err.message) || "Failed to update scoped lease.", true); rowEl?.removeAttribute?.("data-pending"); renderLeaseList(lastLeases); return { ok: false, error: err?.message || "UPDATE_LEASE_FAILED" }; }
  }
  async function revokeLease(leaseId) {
    const V9 = getV9(), cleanId = String(leaseId || "").trim(); if (!cleanId) return { ok: false };
    try { const res = await postJson(`/web/api/leases/${encodeURIComponent(cleanId)}/revoke`, {}); V9.showToast?.("Scoped lease revoked"); setLeaseStatus("", false); await loadLeaseSettings(); return res; }
    catch (err) { setLeaseStatus((err && err.message) || "Failed to revoke scoped lease.", true); return { ok: false, error: err?.message || "REVOKE_LEASE_FAILED" }; }
  }
  function renderPasskeyList(passkeys) {
    const host = getEl("v9PasskeysList"), list = Array.isArray(passkeys) ? passkeys : []; lastPasskeys = list.slice();
    if (!host) return; host.textContent = ""; if (!list.length) { host.appendChild(el("p", "v9-pk-empty", "No passkeys registered yet.")); return; }
    list.forEach((pk) => {
      const id = String(pk?.id || ""), row = el("div", "v9-pk-item"), meta = el("div", "v9-pk-meta"), badges = el("div", "v9-pk-badges"), actions = el("div", "v9-pk-actions");
      (Array.isArray(pk?.transports) && pk.transports.length ? pk.transports : [""]).forEach((tr) => badges.appendChild(el("span", "v9-pk-badge", formatTransportLabel(tr))));
      appendAll(meta, [el("div", "v9-pk-title", pk?.label || "Unnamed Passkey"), el("div", "v9-pk-sub", `Added ${formatTimestamp(pk?.created_at)} \u00b7 ${pk?.last_used_at ? `Last used ${formatTimestamp(pk.last_used_at)}` : "Never used"}`), badges]);
      if (confirmRevokePasskeyId === id) appendAll(actions, [mkBtn("v9-nav-btn v9-btn-danger-outline", "Confirm Revoke", () => revokePasskey(id)), mkBtn("v9-nav-btn", "Cancel", () => { confirmRevokePasskeyId = ""; renderPasskeyList(list); })]);
      else actions.appendChild(mkBtn("v9-nav-btn v9-btn-danger-outline", "Revoke", () => { confirmRevokePasskeyId = id; renderPasskeyList(list); }));
      host.appendChild(appendAll(row, [meta, actions]));
    });
  }
  function renderRequestStatus() {
    const host = getEl("v9LeaseRequestStatus"); if (!host) return;
    const sum = lastRequestSummary || { pending: [], expired: [], active_count: 0, expired_count: 0 }, awSec = lastLeaseDefaults.approval_window_seconds || 1800, ui = getLeaseUi();
    if (typeof ui?.renderRequestStatusSummary === "function") return ui.renderRequestStatusSummary(host, sum, awSec, Date.now());
    host.textContent = "";
    const pend = Array.isArray(sum.pending) ? sum.pending : [], exp = Array.isArray(sum.expired) ? sum.expired : [];
    const activeCnt = Number.isFinite(Number(sum.active_count)) ? Number(sum.active_count) : pend.length, expCnt = Number.isFinite(Number(sum.expired_count)) ? Number(sum.expired_count) : exp.length;
    const reqState = activeCnt > 0 ? "active" : ((sum.latest_expired || expCnt > 0) ? "expired" : "empty");
    host.setAttribute?.("data-request-state", reqState); if (host.dataset) host.dataset.requestState = reqState;
    const parts = [activeCnt > 0 ? `${activeCnt} pending approval${activeCnt === 1 ? "" : "s"}` : "No pending requests"];
    if (expCnt > 0) parts.push(`${expCnt} expired`);
    parts.push(`Window ${formatDuration(awSec)}`);
    host.appendChild(el("div", "v9-pk-sub", parts.join(" \u00b7 ")));
    pend.forEach((req) => {
      const label = req?.project_name || req?.caller_project || req?.chat_label || req?.request_id || "Request", mc = String(req?.match_code || "").trim(), baseMs = sum.fetched_at_ms || Date.now();
      const expMs = Number.isFinite(Number(req?.expires_at)) && Number(req.expires_at) > 0 ? Number(req.expires_at) * 1000 : (Number.isFinite(Number(req?.remaining_s)) && Number(req.remaining_s) > 0 ? baseMs + Math.round(Number(req.remaining_s) * 1000) : 0);
      const remS = expMs > 0 ? Math.max(0, Math.round((expMs - Date.now()) / 1000)) : Math.max(0, Math.round(Number(req?.remaining_s || 0)));
      host.appendChild(appendAll(el("div", "v9-lease-req-item"), [el("span", "v9-pk-sub", mc ? `${label} (${mc})` : label), el("span", "v9-lease-countdown", formatDuration(remS), expMs > 0 ? { "data-req-expires-ms": String(Math.round(expMs)) } : null)]));
    });
  }
  function renderLeaseList(leases) {
    lastLeases = leases || []; const ui = getLeaseUi(), projects = collectWorkspaceProjects();
    const deps = { revokeLease, updateLease, onUpdate: updateLease, default_max_hours: leaseMeta.default_max_hours, default_revisit_seconds: leaseMeta.default_revisit_seconds, onGrantStanding: grantStandingLease, projects, standing_count: lastLeaseCounts.standing_count, timed_count: lastLeaseCounts.timed_count, leaseStatusEl: getEl("v9LeasesStatus"), requestSummary: lastRequestSummary };
    if (typeof ui?.renderLeaseSection === "function") { const out = ui.renderLeaseSection(leases, null, formatDuration, deps); syncLeaseTicker(leases); return out; }
    if (typeof ui?.renderLeaseList === "function") { const out = ui.renderLeaseList(leases, deps); syncLeaseTicker(leases); return out; }
    const host = getEl("v9LeasesList"); if (!host) { syncLeaseTicker([]); return; } host.textContent = "";
    const list = (Array.isArray(leases) ? leases : []).filter((l) => l && !l.revoked);
    if (!list.length) { host.appendChild(el("p", "v9-pk-empty", "No active scoped leases.")); syncLeaseTicker([]); return; }
    list.forEach((l) => {
      const lid = String(l.lease_id || ""), mc = String(l.match_code || "").trim(), matchTxt = mc ? ("Match " + mc) : "", isSt = l.standing === true, hasPid = Boolean(String(l.project_id || "").trim());
      const isDisc = Boolean((l.discovery || l.lease_mode === "discovery") && l.mounted !== true && !hasPid), isMon = Boolean(isDisc && isSt);
      const proj = isDisc ? (isSt ? "All Projects" : "Discovery (Unpinned)") : (l.project_name || l.project_id), sc = l.session_count != null ? Number(l.session_count) : (Array.isArray(l.session_ids) ? l.session_ids.length : (l.session_id ? 1 : 0));
      const scopeTxt = isMon ? "Standing Monitor" : (isSt ? "Standing Read-Only" : (l.scope === "read_write" ? "Timed Write & Relay" : (l.scope === "read_handoff" ? "Timed Handoff" : "Timed Read-Only")));
      const subTxt = isSt ? [isMon ? "Standing Monitor \u00b7 Active until revoked" : "Until revoked", matchTxt, lid].filter(Boolean).join(" \u00b7 ") : [`Max ${formatDuration(l.remaining_max_s)} \u00b7 Idle ${formatDuration(l.remaining_revisit_s)}`, matchTxt, `${sc} session(s)`, lid].filter(Boolean).join(" \u00b7 ");
      const badges = appendAll(el("div", "v9-pk-badges"), [el("span", "v9-pk-badge v9-lease-tier-badge", scopeTxt, isMon ? { "data-tier": "standing", "data-lease-mode": "monitor" } : { "data-tier": isSt ? "standing" : "timed" }), proj ? el("span", isDisc ? "v9-pk-badge v9-lease-scope-badge" : "v9-pk-badge", proj, isDisc ? { "data-lease-scope": isMon ? "all-projects" : "discovery" } : null) : null, isSt ? el("span", "v9-pk-badge v9-lease-no-expiry", "No Expiry", { "data-lease-expiry": "none" }) : null]);
      const meta = appendAll(el("div", "v9-pk-meta"), [el("div", "v9-pk-title", l.chat_label || proj || "Project"), el("div", "v9-pk-sub", subTxt), badges]);
      host.appendChild(appendAll(el("div", "v9-lease-item", null, { "data-lease-id": lid, "data-tier": isSt ? "standing" : "timed", "data-lease-mode": isMon ? "monitor" : (isDisc ? "discovery" : "pinned") }), [meta, appendAll(el("div", "v9-pk-actions"), [isSt ? null : el("span", "v9-pk-badge", `${l.duration_hours || 4}h`), mkBtn("v9-nav-btn v9-btn-danger-outline", "Revoke", () => revokeLease(lid), { "data-v9-revoke-lease": lid })])]));
    });
    syncLeaseTicker(list);
  }
  const walkDefBtns = (host, fn) => Array.from(host?.children || []).forEach((ch) => { if (ch.getAttribute?.("data-v9-default-max") != null || ch.getAttribute?.("data-v9-default-revisit") != null || ch.getAttribute?.("data-v9-approval-window") != null) fn(ch); walkDefBtns(ch, fn); });
  const syncDefaultPills = (host, attr, val) => walkDefBtns(host, (ch) => { const av = ch.getAttribute?.(attr); if (av != null) { const on = String(av) === String(val); ch.setAttribute?.("aria-pressed", on ? "true" : "false"); ch.classList?.toggle?.("is-active", on); } });
  const fillSelectEl = (id, vals, fmt, cur, attr) => {
    const row = getEl("v9LeaseDefaultsRow"), s = getEl(id); if (!s) return;
    s.textContent = ""; vals.forEach((v) => { const o = el("option", null, fmt(v), { value: String(v) }); if (String(v) === String(cur)) o.selected = true; s.appendChild(o); });
    const res = vals.some((v) => String(v) === String(cur)) ? String(cur) : String(vals[0] ?? ""); s.value = res; syncDefaultPills(row || s.parentNode, attr, res);
  };
  function syncLeaseDefaultControls() {
    const ui = getLeaseUi();
    if (typeof ui?.syncDefaultControls === "function") ui.syncDefaultControls(leaseMeta);
    else { fillSelectEl("v9LeaseDefaultMaxSelect", leaseMeta.allowed_hours, (h) => `${h}h`, leaseMeta.default_max_hours, "data-v9-default-max"); fillSelectEl("v9LeaseDefaultRevisitSelect", leaseMeta.allowed_revisit_seconds, formatDuration, leaseMeta.default_revisit_seconds, "data-v9-default-revisit"); }
    fillSelectEl("v9LeaseApprovalWindowSelect", leaseMeta.allowed_approval_window_seconds || [900, 1800, 3600], formatDuration, lastLeaseDefaults.approval_window_seconds, "data-v9-approval-window");
    renderRequestStatus();
  }
  function setLeaseDefaultsStatus(msg, isError) {
    if (leaseSavedTimer) { clearTimeout(leaseSavedTimer); leaseSavedTimer = null; }
    const node = getEl("v9LeaseDefaultsStatus"); if (!node) return; const text = String(msg || "").trim();
    node.textContent = text; node.className = isError ? "v9-pk-status is-error" : "v9-inline-saved"; node.classList?.toggle?.("hidden", !text);
    if (text && !isError && typeof setTimeout === "function") leaseSavedTimer = setTimeout(() => { leaseSavedTimer = null; getEl("v9LeaseDefaultsStatus")?.classList?.add?.("hidden"); }, 2800);
  }
  const setDefaultsBusy = (b) => { ["v9LeaseDefaultMaxSelect", "v9LeaseDefaultRevisitSelect", "v9LeaseApprovalWindowSelect"].forEach((id) => { const s = getEl(id); if (s) s.disabled = b; }); walkDefBtns(getEl("v9LeaseDefaultsRow"), (btn) => { btn.disabled = b; }); };
  async function saveLeaseDefaults() {
    if (savingDefaults) return { ok: false, busy: true };
    const maxSel = getEl("v9LeaseDefaultMaxSelect"), revSel = getEl("v9LeaseDefaultRevisitSelect"), prevMax = leaseMeta.default_max_hours, prevRev = leaseMeta.default_revisit_seconds;
    savingDefaults = true; setDefaultsBusy(true); setLeaseDefaultsStatus("", false);
    try { const res = await postJson("/web/api/leases/defaults", { max_duration_hours: Number(maxSel?.value || prevMax), revisit_seconds: Number(revSel?.value || prevRev) }); updateLeaseMeta(res); syncLeaseDefaultControls(); setLeaseDefaultsStatus("Saved", false); return res; }
    catch (err) { leaseMeta.default_max_hours = prevMax; leaseMeta.default_revisit_seconds = prevRev; syncLeaseDefaultControls(); setLeaseDefaultsStatus((err && err.message) || "Failed to save defaults.", true); return { ok: false, error: err?.message || "SAVE_DEFAULTS_FAILED" }; }
    finally { savingDefaults = false; setDefaultsBusy(false); }
  }
  async function saveApprovalWindow(rawVal) {
    if (savingDefaults) return { ok: false, busy: true };
    const prevAw = lastLeaseDefaults.approval_window_seconds, nextVal = Number(rawVal ?? getEl("v9LeaseApprovalWindowSelect")?.value ?? prevAw ?? 1800);
    savingDefaults = true; setDefaultsBusy(true); setLeaseDefaultsStatus("", false);
    try { const res = await postJson("/web/api/leases/defaults", { approval_window_seconds: nextVal }); updateLeaseMeta(res); const savedAw = Number(res?.approval_window_seconds || nextVal || prevAw || 1800); lastLeaseDefaults.approval_window_seconds = savedAw; leaseMeta.approval_window_seconds = savedAw; syncLeaseDefaultControls(); setLeaseDefaultsStatus("Saved", false); return res; }
    catch (err) { lastLeaseDefaults.approval_window_seconds = prevAw; leaseMeta.approval_window_seconds = prevAw; syncLeaseDefaultControls(); setLeaseDefaultsStatus((err && err.message) || "Failed to save approval window.", true); return { ok: false, error: err?.message || "SAVE_APPROVAL_WINDOW_FAILED" }; }
    finally { savingDefaults = false; setDefaultsBusy(false); }
  }
  const mkPillRow = (title, sub, attr, opts, sel, cur, onSave = saveLeaseDefaults) => {
    const grp = el("div", "v9-approval-pills", null, { role: "group", "aria-label": title });
    opts.forEach(([v, l]) => { const sv = String(v), on = sv === String(cur); grp.appendChild(mkBtn(`v9-approval-pill${on ? " is-active" : ""}`, l, () => { if (savingDefaults || sel?.disabled) return; if (sel) sel.value = sv; syncDefaultPills(grp, attr, sv); onSave(sv); }, { [attr]: sv, "aria-pressed": on ? "true" : "false" })); });
    return appendAll(el("div", "v9-lease-default-pill-row"), [appendAll(el("div", "v9-toggle-meta"), [el("span", "v9-toggle-title", title), el("span", "v9-toggle-sub", sub)]), grp]);
  };
  function renderDefaultsRow(row, onSaveAw = saveApprovalWindow) {
    getLeaseUi()?.renderDefaultsRow?.({ row, meta: leaseMeta, defaults: lastLeaseDefaults, saveDefaults: saveLeaseDefaults, saveApprovalWindow: onSaveAw });
    if (!row || getEl("v9LeaseApprovalWindowSelect")) return row;
    const awSel = el("select", "v9-select hidden", null, { id: "v9LeaseApprovalWindowSelect", "aria-label": "Pending Approval Window", "aria-hidden": "true", tabIndex: -1 });
    APPROVAL_WIN_OPTS.forEach(([v, l]) => awSel.appendChild(el("option", null, l, { value: String(v) })));
    awSel.addEventListener?.("change", () => onSaveAw(awSel.value));
    const pillRow = mkPillRow("Pending Approval Window", "Expiry for unanswered approval prompts", "data-v9-approval-window", APPROVAL_WIN_OPTS, awSel, lastLeaseDefaults.approval_window_seconds, onSaveAw);
    const stEl = getEl("v9LeaseDefaultsStatus"), ref = stEl && stEl.parentNode === row ? stEl : null;
    insertBeforeOrAppend(row, pillRow, ref); insertBeforeOrAppend(row, awSel, ref); return row;
  }
  const getMounts = () => ({ pkMount: getEl("v9ProfilePasskeysMount"), leasesMount: getEl("v9ActiveLeasesMount"), timeoutsMount: getEl("v9SecurityTimeoutsMount"), legacyMount: getEl("v9SettingsPasskeysMount") });
  function ensureSettingsMountShell(mountsOrEl) {
    const m = mountsOrEl && (mountsOrEl.pkMount !== undefined || mountsOrEl.leasesMount !== undefined || mountsOrEl.timeoutsMount !== undefined || mountsOrEl.legacyMount !== undefined) ? mountsOrEl : { legacyMount: mountsOrEl };
    const hasSplit = Boolean(m.pkMount || m.leasesMount || m.timeoutsMount), pkTarget = m.pkMount || m.legacyMount, leasesTarget = m.leasesMount || m.legacyMount, timeoutsTarget = m.timeoutsMount || null;
    if (pkTarget && pkTarget.dataset?.v9PkBuilt !== "1") {
      if (pkTarget.dataset) pkTarget.dataset.v9PkBuilt = "1"; pkTarget.textContent = "";
      pkTarget.appendChild(appendAll(el("div", "v9-pk-subsection"), [el("h3", "v9-settings-label", "Passkeys"), appendAll(el("div", "v9-pk-register-row"), [el("input", "v9-input", null, { type: "text", id: "v9PasskeyLabelInput", maxLength: 80, placeholder: "e.g. Pixel Fold, YubiKey", "aria-label": "Passkey device label" }), mkBtn("v9-nav-btn v9-btn-primary", "Register Passkey", () => registerPasskey(), { id: "v9RegisterPasskeyBtn" })]), el("div", "v9-pk-status hidden", "", { id: "v9PasskeysStatus", role: "status", "aria-live": "polite" }), el("div", "v9-pk-list", "", { id: "v9PasskeysList" })]));
    }
    [leasesTarget, timeoutsTarget].forEach((n) => { if (hasSplit && n && n !== pkTarget && n.dataset?.v9PkBuilt !== "1") { if (n.dataset) n.dataset.v9PkBuilt = "1"; n.textContent = ""; } });
    const ui = getLeaseUi(), mkHidSel = (id, txt) => { const s = el("select", "v9-select hidden", null, { id, "aria-label": txt, "aria-hidden": "true", tabIndex: -1 }); s.addEventListener?.("change", () => saveLeaseDefaults()); return s; };
    let leaseSub = getEl("v9LeaseSubsection");
    if (typeof ui?.ensureLeaseSubsection === "function") {
      leaseSub = ui.ensureLeaseSubsection({ saveDefaults: saveLeaseDefaults, saveApprovalWindow, lockAllLeases, onGrantStanding: grantStandingLease, revokeLease, updateLease, projects: collectWorkspaceProjects(), meta: leaseMeta, mount: m.legacyMount, leasesMount: m.leasesMount, timeoutsMount: m.timeoutsMount, requestSummary: lastRequestSummary });
    } else if (!leaseSub && (leasesTarget || timeoutsTarget)) {
      const maxSel = mkHidSel("v9LeaseDefaultMaxSelect", "Default Max Lease"), revSel = mkHidSel("v9LeaseDefaultRevisitSelect", "Default Idle Revisit");
      const defRow = appendAll(el("div", "v9-lease-defaults-row", null, { id: "v9LeaseDefaultsRow" }), [mkPillRow("Default Max Lease", "Cap for timed approval requests", "data-v9-default-max", [[2, "2h"], [4, "4h"], [8, "8h"]], maxSel, leaseMeta.default_max_hours), mkPillRow("Default Idle Revisit", "Idle timeout before re-prompting", "data-v9-default-revisit", [[3600, "1h"], [7200, "2h"], [14400, "4h"]], revSel, leaseMeta.default_revisit_seconds), maxSel, revSel, el("span", "v9-inline-saved hidden", "", { id: "v9LeaseDefaultsStatus", role: "status", "aria-live": "polite" })]);
      leaseSub = appendAll(el("div", "v9-pk-subsection", null, { id: "v9LeaseSubsection" }), [appendAll(el("div", "v9-pk-lease-hdr"), [el("h3", "v9-settings-label", "Session Leases"), mkBtn("v9-nav-btn v9-btn-danger-outline", "Lock All Leases", () => lockAllLeases(), { id: "v9LockAllLeasesBtn" })]), timeoutsTarget ? null : defRow, el("div", "v9-pk-status hidden", "", { id: "v9LeasesStatus", role: "status", "aria-live": "polite" }), el("div", "v9-pk-list", "", { id: "v9LeasesList" })]);
      if (timeoutsTarget) timeoutsTarget.appendChild(defRow);
      if (leasesTarget) leasesTarget.appendChild(leaseSub);
    }
    renderDefaultsRow(getEl("v9LeaseDefaultsRow"), saveApprovalWindow);
    if (leaseSub && !getEl("v9LeaseRequestStatus")) {
      const defRow = getEl("v9LeaseDefaultsRow"), kids = leaseSub.children ? Array.from(leaseSub.children) : [], idx = defRow && defRow.parentNode === leaseSub ? kids.indexOf(defRow) : -1;
      insertBeforeOrAppend(leaseSub, el("div", "v9-lease-req-status", "", { id: "v9LeaseRequestStatus", role: "status", "aria-live": "polite" }), idx >= 0 ? (defRow.nextSibling ?? (kids[idx + 1] || null)) : null);
    }
    syncLeaseDefaultControls();
  }
  function resetPendingConfirm() {
    stopLeaseTicker(); const hadConfirm = Boolean(confirmRevokePasskeyId); confirmRevokePasskeyId = "";
    const mount = getEl("v9ProfilePasskeysMount") || getEl("v9SettingsPasskeysMount"), host = getEl("v9PasskeysList");
    if (hadConfirm && host && (!mount || !mount.classList?.contains?.("hidden"))) renderPasskeyList(lastPasskeys);
  }
  async function syncSettingsSection() {
    const seq = ++syncSeq, V9 = getV9(), st = getState(), isLive = () => Boolean(V9.isLiveAuthenticated?.() ?? (!st.demoMode && (st.sessionUnlocked || st.passphrase))), unlockedLive = isLive();
    const mounts = getMounts(), hasSplit = Boolean(mounts.pkMount || mounts.leasesMount || mounts.timeoutsMount);
    if (!hasSplit && !mounts.legacyMount && unlockedLive) {
      const body = document.querySelector("#v9SettingsPanelSecurity, #v9SettingsDialog .v9-settings-body");
      if (body) { mounts.legacyMount = el("section", "v9-settings-section v9-passkeys-section", null, { id: "v9SettingsPasskeysMount", "aria-label": "Passkeys and session leases" }); body.appendChild(mounts.legacyMount); }
    }
    const toggleHints = (locked) => ["v9ProfilePasskeysLockedHint", "v9LeasesLockedHint", "v9SecurityLockedHint"].forEach((id) => getEl(id)?.classList?.toggle?.("hidden", !locked));
    if (!unlockedLive) {
      clearLeaseAndPasskeyCaches(); setSettingsStatus("", false); setLeaseDefaultsStatus("", false); setLeaseStatus("", false);
      [mounts.pkMount, mounts.leasesMount, mounts.timeoutsMount, mounts.legacyMount].forEach((n) => n?.classList?.add?.("hidden"));
      toggleHints(true); return;
    }
    if (!hasSplit && !mounts.legacyMount) return;
    if (hasSplit) { [mounts.pkMount, mounts.leasesMount, mounts.timeoutsMount].forEach((n) => n?.classList?.remove?.("hidden")); mounts.legacyMount?.classList?.add?.("hidden"); }
    else mounts.legacyMount.classList?.remove?.("hidden");
    toggleHints(false); ensureSettingsMountShell(hasSplit ? mounts : mounts.legacyMount);
    const regBtn = getEl("v9RegisterPasskeyBtn"); if (regBtn) regBtn.disabled = !isWebAuthnAvailable();
    getLeaseUi()?.syncStandingProjectSelect?.(collectWorkspaceProjects());
    if (seq !== syncSeq || !isLive()) { stopLeaseTicker(); return; }
    try { const [pks, leases] = await Promise.all([loadPasskeys().catch(() => []), loadLeases().catch(() => []), loadLeaseRequestSummary().catch(() => null)]); if (seq !== syncSeq || !isLive()) { stopLeaseTicker(); return; } renderPasskeyList(pks); syncLeaseDefaultControls(); renderLeaseList(leases); } catch (_err) { stopLeaseTicker(); }
  }
  const api = { isValidBase64Url, base64urlToUint8Array, uint8ArrayToBase64url, isWebAuthnAvailable, formatTransportLabel, probeAuthStatus, syncPasskeyButton, syncFromBootAuth, getBootAuth, updateBootAuth, loginWithPasskey, logoutSession, lockAllLeases, registerPasskey, revokePasskey, updateLease, revokeLease, grantStandingLease, loadPasskeys, loadLeases, loadLeaseSettings, loadLeaseRequestSummary, saveLeaseDefaults, saveApprovalWindow, renderLeaseList, syncLeaseDefaultControls, syncSettingsSection, refresh: syncSettingsSection, resetPendingConfirm, startLeaseTicker, stopLeaseTicker };
  const V9 = getV9(); V9.Passkeys = api; root.AgyV9.Passkeys = api; root.V9.Passkeys = api;
  syncFromBootAuth();
  if (typeof document !== "undefined" && document.readyState === "loading") document.addEventListener?.("DOMContentLoaded", syncFromBootAuth, { once: true });
})();
