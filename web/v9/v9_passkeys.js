/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 — WebAuthn Passkeys, Session Auth Probe & Scoped Leases UI */
(() => {
  const root = typeof window !== "undefined" ? window : globalThis;
  const B64URL_RE = /^[A-Za-z0-9_-]+$/;
  const TRANSPORT_LABELS = { internal: "This device", hybrid: "Cross-device QR", usb: "Security key", nfc: "NFC key", ble: "Bluetooth" };
  const DEFAULT_LEASE_META = { allowed_hours: [1, 4, 8, 12], allowed_revisit_seconds: [900, 1800, 3600, 7200], default_max_hours: 4, default_revisit_seconds: 3600 };
  const boundEls = typeof WeakSet === "function" ? new WeakSet() : null;
  let lastRpId = "", cachedUserId = "", confirmRevokePasskeyId = "", lastHasPasskeys = false;
  let lastPasskeys = [], loginBusy = false, registerBusy = false, lockAllBusy = false, savingDefaults = false, syncSeq = 0, leaseSavedTimer = null;

  const getV9 = () => { const v9 = root.V9 || root.AgyV9 || {}; if (!root.AgyV9) root.AgyV9 = v9; if (!root.V9) root.V9 = v9; return v9; };
  const getState = () => { const V9 = getV9(); return (V9.state = V9.state || {}); };
  const getLeaseUi = () => getV9().LeaseUI || root.V9?.LeaseUI || root.AgyV9?.LeaseUI || null;
  const cloneMeta = (s) => ({ allowed_hours: (s?.allowed_hours || DEFAULT_LEASE_META.allowed_hours).slice(), allowed_revisit_seconds: (s?.allowed_revisit_seconds || DEFAULT_LEASE_META.allowed_revisit_seconds).slice(), default_max_hours: Number(s?.default_max_hours || 4), default_revisit_seconds: Number(s?.default_revisit_seconds || 3600) });
  let leaseMeta = cloneMeta(getLeaseUi()?.DEFAULT_META || DEFAULT_LEASE_META);

  const formatTransportLabel = (t) => TRANSPORT_LABELS[String(t || "").trim().toLowerCase()] || "Passkey";
  const getEl = (id) => (typeof document !== "undefined" && typeof document.getElementById === "function" ? document.getElementById(id) : null);
  const isResOk = (res) => Boolean(res && (res.ok === true || (res.ok === undefined && (res.status == null || (res.status >= 200 && res.status < 300)))));
  const isValidBase64Url = (s) => typeof s === "string" && s.length > 0 && s.length % 4 !== 1 && B64URL_RE.test(s);
  const isCancelErr = (err) => Boolean(err && (err.name === "NotAllowedError" || err.name === "AbortError"));
  const cleanIdStr = (cred) => String((cred && (cred.id || cred.rawId)) || "").replace(/=+$/, "");
  const isWebAuthnAvailable = () => Boolean(typeof root.PublicKeyCredential !== "undefined" && typeof navigator !== "undefined" && navigator.credentials && typeof navigator.credentials.get === "function" && typeof navigator.credentials.create === "function");
  const appendAll = (p, kids) => { kids.forEach((k) => { if (k) p.appendChild(k); }); return p; };
  const checkVerifyOk = (res, msg, status) => { if (!res || res.ok !== false) return res; const err = new Error(res.error || msg); err.status = res.status || status; err.code = res.code || ""; throw err; };

  function getApiRoot() {
    const V9 = getV9(), st = getState();
    if (typeof st.apiRoot === "string" && st.apiRoot.trim()) return st.apiRoot.trim().replace(/\/+$/, "");
    return typeof V9.getBasePath === "function" ? String(V9.getBasePath() || "").replace(/\/+$/, "") : (typeof root.location?.pathname === "string" ? root.location.pathname : "").replace(/\/web(?:\/v9)?(?:\/index\.html)?\/?$/, "");
  }
  function base64urlToUint8Array(input) {
    if (input instanceof Uint8Array || input instanceof ArrayBuffer) return input instanceof Uint8Array ? input : new Uint8Array(input);
    const clean = String(input || "").replace(/=+$/, "");
    if (!isValidBase64Url(clean)) throw new Error("Invalid Base64URL string.");
    const b64 = clean.replace(/-/g, "+").replace(/_/g, "/"), bin = atob(b64 + (b64.length % 4 ? "=".repeat(4 - (b64.length % 4)) : "")), out = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i += 1) out[i] = bin.charCodeAt(i);
    return out;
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
    if (!cred) return null;
    if (typeof cred.toJSON === "function") return cred.toJSON();
    const r = cred.response || {}, rawId = cred.rawId ? uint8ArrayToBase64url(cred.rawId) : (cred.id || "");
    const out = { id: cred.id || rawId, rawId, type: cred.type || "public-key", clientExtensionResults: typeof cred.getClientExtensionResults === "function" ? cred.getClientExtensionResults() : (cred.clientExtensionResults || {}), response: {} };
    if (cred.authenticatorAttachment) out.authenticatorAttachment = cred.authenticatorAttachment;
    if (r.clientDataJSON) out.response.clientDataJSON = uint8ArrayToBase64url(r.clientDataJSON);
    if (r.attestationObject) {
      out.response.attestationObject = uint8ArrayToBase64url(r.attestationObject);
      if (typeof r.getTransports === "function") out.response.transports = r.getTransports(); else if (Array.isArray(r.transports)) out.response.transports = r.transports.slice();
    } else {
      if (r.authenticatorData) out.response.authenticatorData = uint8ArrayToBase64url(r.authenticatorData);
      if (r.signature) out.response.signature = uint8ArrayToBase64url(r.signature);
      if ("userHandle" in r) out.response.userHandle = r.userHandle ? uint8ArrayToBase64url(r.userHandle) : null;
    }
    return out;
  }
  async function apiJson(subPath, init) {
    const V9 = getV9(), st = getState(), opts = Object.assign({ credentials: "same-origin" }, init || {});
    if (typeof V9.apiFetch === "function" && !st.apiRoot) return V9.apiFetch(subPath, opts);
    const hdrs = typeof Headers === "function" ? new Headers(opts.headers || {}) : Object.assign({}, opts.headers || {});
    if (st.passphrase) { if (typeof hdrs.set === "function") { if (!hdrs.has("X-Nexus-Passphrase")) hdrs.set("X-Nexus-Passphrase", st.passphrase); } else if (!hdrs["X-Nexus-Passphrase"]) hdrs["X-Nexus-Passphrase"] = st.passphrase; }
    opts.headers = hdrs;
    const res = await fetch(`${getApiRoot()}${subPath.startsWith("/") ? subPath : `/${subPath}`}`, opts);
    let data = null; try { data = await res.json(); } catch (_e) {}
    if (!isResOk(res)) { const err = new Error((data && data.error) || `HTTP ${res ? res.status : "error"}`); err.status = res ? res.status : 0; if (data && data.code) err.code = data.code; throw err; }
    return data;
  }
  const postJson = (subPath, body) => apiJson(subPath, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body || {}) });
  function el(tag, className, text, attrs) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null) node.textContent = String(text);
    if (attrs) Object.entries(attrs).forEach(([k, v]) => (k === "role" || k === "for" || k.startsWith("aria-") ? node.setAttribute?.(k, v) : (node[k] = v)));
    return node;
  }
  function mkBtn(className, text, onClick, attrs) { const b = el("button", className, text, Object.assign({ type: "button" }, attrs || {})); if (typeof onClick === "function") b.addEventListener?.("click", onClick); return b; }
  function setBtnBusy(b, busy, busyLabel, idleLabel) { if (!b) return; b.disabled = Boolean(busy); if (busy) { b.setAttribute?.("aria-busy", "true"); b.textContent = busyLabel; } else { b.removeAttribute?.("aria-busy"); b.textContent = idleLabel; } }
  function setAuthError(msg) { const text = String(msg || "").trim(), errEl = getEl("v9AuthErr"), stEl = getEl("v9AuthStatus"); if (errEl) { errEl.textContent = text; errEl.classList?.toggle?.("hidden", !text); } else if (stEl) stEl.textContent = text; }
  function setSettingsStatus(msg, isError) { const n = getEl("v9PasskeysStatus"); if (!n) return; const t = String(msg || "").trim(); n.textContent = t; n.classList?.toggle?.("hidden", !t); n.classList?.toggle?.("is-error", Boolean(t && isError)); }
  function bindUnlockBtn(btn) { if (!btn || btn.dataset?.v9PkBound === "1" || (boundEls && boundEls.has(btn))) return; if (btn.dataset) btn.dataset.v9PkBound = "1"; boundEls?.add(btn); btn.addEventListener?.("click", () => loginWithPasskey()); }

  function ensurePasskeyOverlayControls() {
    const overlay = getEl("v9AuthOverlay"); let unlockBtn = getEl("v9PasskeyUnlockBtn"), note = getEl("v9PasskeySupportNote");
    if (!unlockBtn && overlay && typeof document.createElement === "function") {
      const row = el("div", "v9-passkey-gate-row", "", { id: "v9PasskeyUnlockRow" });
      unlockBtn = el("button", "v9-nav-btn v9-btn-primary v9-passkey-cta hidden", "Sign in with Passkey", { type: "button", id: "v9PasskeyUnlockBtn" });
      row.appendChild(unlockBtn);
      const anchor = getEl("v9AuthStatus");
      if (anchor && anchor.parentNode === overlay) overlay.insertBefore(row, anchor); else overlay.appendChild(row);
    }
    if (!note && unlockBtn?.parentNode && typeof document.createElement === "function") { note = el("span", "v9-passkey-note hidden", "", { id: "v9PasskeySupportNote" }); unlockBtn.parentNode.appendChild(note); }
    bindUnlockBtn(unlockBtn);
    return { btn: unlockBtn, note, row: getEl("v9PasskeyUnlockRow") };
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
    if (typeof hasPasskeysArg === "boolean") lastHasPasskeys = hasPasskeysArg;
    else if (!lastHasPasskeys && (b?.has_passkeys || b?.passkey_enabled || Number(b?.passkey_count || 0) > 0)) lastHasPasskeys = true;
    const V9 = getV9(), isStatic = typeof V9.isStaticShowcase === "function" && V9.isStaticShowcase();
    const { btn: unlockBtn, note, row } = ensurePasskeyOverlayControls(), webauthnOk = isWebAuthnAvailable();
    const showBtn = Boolean(!isStatic && lastHasPasskeys && webauthnOk), showNote = Boolean(!isStatic && lastHasPasskeys && !webauthnOk);
    if (row) row.classList?.toggle?.("hidden", !(showBtn || showNote));
    if (unlockBtn) unlockBtn.classList?.toggle?.("hidden", !showBtn);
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
    const hydrateOpts = opts && typeof opts === "object" && opts.refresh ? { refresh: true } : undefined;
    const fn = V9.hydrateUnlocked || root.V9?.hydrateUnlocked || root.AgyV9?.hydrateUnlocked || V9.reloadAll || root.V9?.reloadAll || root.AgyV9?.reloadAll;
    return typeof fn === "function" ? (hydrateOpts ? fn(data, hydrateOpts) : fn(data)) : data;
  }
  async function probeAuthStatus(opts) {
    const V9 = getV9(), st = getState(), isDemo = () => Boolean(st.demoMode || (typeof V9.isStaticShowcase === "function" && V9.isStaticShowcase()));
    const onProbeErr = (extra) => { syncPasskeyButton(Boolean(getBootAuth()?.has_passkeys)); syncPasswordGate(getBootAuth()); return Object.assign({ authenticated: false, error: true }, extra); };
    if (isDemo()) { syncPasskeyButton(false); return { authenticated: false, demo: true }; }
    try {
      const res = await fetch(`${getApiRoot()}/web/api/auth/status`, { method: "GET", credentials: "same-origin", cache: "no-store" });
      if (!isResOk(res)) return onProbeErr({ status: res?.status || 0 });
      const data = await res.json().catch(() => ({}));
      if (isDemo()) { syncPasskeyButton(false); return { authenticated: false, demo: true }; }
      if (data.rp_id) lastRpId = String(data.rp_id);
      if (data.user_id && isValidBase64Url(String(data.user_id))) cachedUserId = String(data.user_id);
      const unlocked = Boolean(data.authenticated === true || data.unlocked === true), prevBoot = getBootAuth() || {}, rawCnt = data.passkey_count ?? data.registered_count;
      const hasPasskeys = Boolean(data.has_passkeys || data.passkeys_registered || Number(rawCnt || 0) > 0);
      const passkeyCount = rawCnt != null && Number.isFinite(Number(rawCnt)) ? Math.max(0, Math.round(Number(rawCnt))) : (hasPasskeys ? (Number(prevBoot.passkey_count) > 0 ? Number(prevBoot.passkey_count) : 1) : 0);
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
    loginBusy = true; setAuthError(""); setBtnBusy(unlockBtn, true, "Signing in...", "Sign in with Passkey");
    let rpId = lastRpId, credId = "";
    try {
      const optRes = await postJson("/web/api/auth/passkey/login/options", {}), rawOpts = optRes.options || optRes;
      rpId = String(optRes.rp_id || rawOpts.rpId || rawOpts.rp?.id || rpId || ""); if (rpId) lastRpId = rpId;
      let rawCred;
      try { rawCred = await navigator.credentials.get({ publicKey: parseWebAuthnOptions(rawOpts, "parseRequestOptionsFromJSON", "allowCredentials") }); }
      catch (err) {
        if (isCancelErr(err)) { setAuthError(pwAllowed() ? "Passkey sign-in was cancelled. Try again or enter your passphrase." : "Passkey sign-in was cancelled. Try again with your passkey."); return { ok: false, cancelled: true }; }
        setAuthError((err && err.message) || "Passkey prompt failed."); return { ok: false, error: err?.name || "WEBAUTHN_GET_FAILED" };
      }
      const credential = serializeCredential(rawCred); credId = cleanIdStr(credential);
      if (!credential || !credId) { setAuthError("No passkey credential returned."); return { ok: false, error: "EMPTY_CREDENTIAL" }; }
      const verified = checkVerifyOk(await postJson("/web/api/auth/passkey/login/verify", { challenge_id: optRes.challenge_id, credential }), "Passkey verification failed.", 401);
      st.sessionUnlocked = true; st.authMethod = verified.auth_method || "passkey_session"; st.demoMode = false; st.bundle = null;
      const pkPatch = { unlocked: true, session_unlocked: true, has_passkeys: true, passkey_enabled: true, cookie_valid: true };
      if (typeof verified?.password_allowed === "boolean") pkPatch.password_allowed = verified.password_allowed;
      if (verified?.passkey_count != null && Number.isFinite(Number(verified.passkey_count))) pkPatch.passkey_count = Math.max(1, Math.round(Number(verified.passkey_count)));
      else if (!(Number(getBootAuth()?.passkey_count) > 0)) pkPatch.passkey_count = 1;
      syncPasswordGate(updateBootAuth(pkPatch));
      try { localStorage.removeItem("nexus_demo_mode"); } catch (_e) {}
      clearWarmStatsCache(); setAuthError("");
      await triggerUnlockedHydration(verified, typeof opts === "function" ? { onAuthenticated: opts, refresh: true } : Object.assign({ refresh: true }, opts || {}));
      return verified;
    } catch (err) {
      if (err && (err.status === 404 || err.code === "CREDENTIAL_NOT_FOUND")) {
        await signalUnknown(rpId, credId);
        setAuthError(pwAllowed() ? "This passkey is no longer registered. Sign in with your passphrase or another passkey." : "This passkey is no longer registered. Sign in with another registered passkey.");
      } else setAuthError((err && err.message) || "Passkey verification failed.");
      return { ok: false, status: err?.status || 0, error: err?.message || "LOGIN_FAILED" };
    } finally { loginBusy = false; setBtnBusy(unlockBtn, false, "Signing in...", "Sign in with Passkey"); }
  }
  function resetToLockedUI(reasonMsg) {
    const V9 = getV9(), st = getState();
    st.sessionUnlocked = false; st.authMethod = ""; confirmRevokePasskeyId = ""; lastPasskeys = [];
    if (getBootAuth()) syncPasswordGate(updateBootAuth({ unlocked: false, session_unlocked: false, cookie_valid: false }));
    V9.Settings?.closeDialog?.(false);
    if (typeof V9.lockDashboard === "function") V9.lockDashboard(reasonMsg);
    else if (typeof V9.handleUnauthorized === "function") V9.handleUnauthorized(reasonMsg || "");
    else { getEl("v9AppShell")?.classList?.add?.("hidden"); getEl("v9AuthOverlay")?.classList?.remove?.("hidden"); }
    setAuthError(reasonMsg || "");
  }
  async function logoutSession(lockLeases = false) {
    const st = getState(), isDemo = Boolean(st.demoMode || (!st.passphrase && !st.sessionUnlocked));
    if (!isDemo) { try { await postJson("/web/api/auth/logout", { lock_leases: Boolean(lockLeases) }); } catch (_err) {} }
    resetToLockedUI(""); await probeAuthStatus(); return { ok: true, lock_leases: Boolean(lockLeases) };
  }
  async function lockAllLeases() {
    if (lockAllBusy) return { ok: false, busy: true };
    const V9 = getV9(), lockBtn = getEl("v9LockAllLeasesBtn");
    lockAllBusy = true; setBtnBusy(lockBtn, true, "Locking...", "Lock All Leases");
    try {
      const res = await postJson("/web/api/leases/lock-all", {}); V9.showToast?.("Locked all scoped leases and signed out");
      resetToLockedUI("All scoped leases locked. Sign in to continue."); await probeAuthStatus(); return res;
    } catch (err) {
      const msg = (err && err.message) || "Failed to lock active leases."; setSettingsStatus(msg, true); V9.showToast?.(msg); return { ok: false, error: err?.message || "LOCK_ALL_FAILED" };
    } finally { lockAllBusy = false; setBtnBusy(lockBtn, false, "Locking...", "Lock All Leases"); }
  }
  const formatDuration = (seconds) => {
    const ui = getLeaseUi(); if (typeof ui?.formatDuration === "function") return ui.formatDuration(seconds);
    const s = Math.max(0, Math.round(Number.isFinite(Number(seconds)) ? Number(seconds) : 0)), m = Math.floor(s / 60);
    return s < 60 ? `${s}s` : m < 60 ? `${m}m` : `${Math.floor(m / 60)}h${m % 60 ? ` ${m % 60}m` : ""}`;
  };
  const formatTimestamp = (val) => {
    if (!val) return "Never";
    const d = typeof val === "number" ? new Date(val * 1000) : new Date(val);
    if (Number.isNaN(d.getTime())) return String(val);
    const V9 = getV9();
    return typeof V9.fmtDateTime === "function" ? V9.fmtDateTime(d) : d.toLocaleString(undefined, { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" });
  };
  async function loadPasskeys() {
    const res = await apiJson("/web/api/auth/passkeys", { method: "GET", cache: "no-store" });
    if (res?.rp_id) lastRpId = String(res.rp_id); if (res?.user_id && isValidBase64Url(String(res.user_id))) cachedUserId = String(res.user_id);
    return Array.isArray(res) ? res : (res?.passkeys || []);
  }
  function updateLeaseMeta(res) {
    if (!res || Array.isArray(res)) return;
    if (Array.isArray(res.allowed_hours) && res.allowed_hours.length) leaseMeta.allowed_hours = res.allowed_hours.map(Number).filter((n) => Number.isFinite(n) && n > 0);
    if (Array.isArray(res.allowed_revisit_seconds) && res.allowed_revisit_seconds.length) leaseMeta.allowed_revisit_seconds = res.allowed_revisit_seconds.map(Number).filter((n) => Number.isFinite(n) && n > 0);
    const mh = Number(res.default_max_hours ?? res.max_duration_hours), rs = Number(res.default_revisit_seconds ?? res.revisit_seconds);
    if (Number.isFinite(mh) && mh > 0) leaseMeta.default_max_hours = mh; if (Number.isFinite(rs) && rs > 0) leaseMeta.default_revisit_seconds = rs;
  }
  async function loadLeases() { const res = await apiJson("/web/api/leases", { method: "GET", cache: "no-store" }); updateLeaseMeta(res); return Array.isArray(res) ? res : (res?.leases || res?.items || []); }
  async function syncPasskeyListAfterChange(rpId, userId) {
    const list = await loadPasskeys();
    if (getBootAuth()) updateBootAuth({ has_passkeys: list.length > 0, passkey_enabled: list.length > 0, passkey_count: list.length });
    await signalAcceptedList(rpId, userId, list); renderPasskeyList(list);
  }
  async function registerPasskey(labelArg) {
    if (registerBusy) return { ok: false, busy: true };
    const V9 = getV9(), inp = getEl("v9PasskeyLabelInput"), regBtn = getEl("v9RegisterPasskeyBtn");
    if (!isWebAuthnAvailable()) { setSettingsStatus("WebAuthn is unavailable in this browser context.", true); return { ok: false, error: "WEBAUTHN_UNAVAILABLE" }; }
    const label = String(labelArg !== undefined ? labelArg : (inp ? inp.value : "")).trim().slice(0, 80);
    registerBusy = true; setSettingsStatus("", false); setBtnBusy(regBtn, true, "Registering...", "Register Passkey");
    let rpId = lastRpId, credId = "";
    try {
      const optRes = await postJson("/web/api/auth/passkey/register/options", { label }), rawOpts = optRes.options || optRes;
      rpId = String(optRes.rp_id || rawOpts.rp?.id || rpId || ""); if (rpId) lastRpId = rpId;
      if (rawOpts.user?.id && isValidBase64Url(String(rawOpts.user.id))) cachedUserId = String(rawOpts.user.id);
      const credential = serializeCredential(await navigator.credentials.create({ publicKey: parseWebAuthnOptions(rawOpts, "parseCreationOptionsFromJSON", "excludeCredentials") }));
      credId = cleanIdStr(credential); if (!credential || !credId) throw new Error("No passkey credential created.");
      let verifyRes;
      try { verifyRes = checkVerifyOk(await postJson("/web/api/auth/passkey/register/verify", { challenge_id: optRes.challenge_id, credential, label }), "Registration verify failed.", 400); }
      catch (verifyErr) { if (verifyErr?.status !== 409 && verifyErr?.code !== "DUPLICATE_CREDENTIAL") await signalUnknown(rpId, credId); throw verifyErr; }
      if (inp) inp.value = ""; V9.showToast?.("Passkey registered");
      await syncPasskeyListAfterChange(rpId, String(verifyRes?.user_id || cachedUserId)); return verifyRes;
    } catch (err) {
      if (isCancelErr(err)) { setSettingsStatus("Passkey registration was cancelled.", false); return { ok: false, cancelled: true }; }
      setSettingsStatus((err && err.message) || "Passkey registration failed.", true); return { ok: false, error: err?.message || "REGISTER_FAILED" };
    } finally { registerBusy = false; setBtnBusy(regBtn, false, "Registering...", "Register Passkey"); }
  }
  async function revokePasskey(id) {
    const V9 = getV9(), cleanId = String(id || "").trim(); if (!cleanId) return { ok: false };
    try {
      const res = await postJson(`/web/api/auth/passkeys/${encodeURIComponent(cleanId)}/revoke`, {});
      confirmRevokePasskeyId = ""; V9.showToast?.("Passkey revoked");
      await syncPasskeyListAfterChange(String(res?.rp_id || lastRpId), String(res?.user_id || cachedUserId)); return res;
    } catch (err) { setSettingsStatus((err && err.message) || "Failed to revoke passkey.", true); return { ok: false, error: err?.message || "REVOKE_FAILED" }; }
  }
  async function revokeLease(leaseId) {
    const V9 = getV9(), cleanId = String(leaseId || "").trim(); if (!cleanId) return { ok: false };
    try {
      const res = await postJson(`/web/api/leases/${encodeURIComponent(cleanId)}/revoke`, {});
      V9.showToast?.("Scoped lease revoked"); renderLeaseList(await loadLeases()); return res;
    } catch (err) { setSettingsStatus((err && err.message) || "Failed to revoke scoped lease.", true); return { ok: false, error: err?.message || "REVOKE_LEASE_FAILED" }; }
  }
  function renderPasskeyList(passkeys) {
    const host = getEl("v9PasskeysList"), list = Array.isArray(passkeys) ? passkeys : []; lastPasskeys = list.slice();
    if (!host) return; host.textContent = "";
    if (!list.length) { host.appendChild(el("p", "v9-pk-empty", "No passkeys registered yet.")); return; }
    list.forEach((pk) => {
      const id = String(pk?.id || ""), row = el("div", "v9-pk-item"), meta = el("div", "v9-pk-meta"), badges = el("div", "v9-pk-badges"), actions = el("div", "v9-pk-actions");
      (Array.isArray(pk?.transports) && pk.transports.length ? pk.transports : [""]).forEach((tr) => badges.appendChild(el("span", "v9-pk-badge", formatTransportLabel(tr))));
      appendAll(meta, [el("div", "v9-pk-title", pk?.label || "Unnamed Passkey"), el("div", "v9-pk-sub", `Added ${formatTimestamp(pk?.created_at)} \u00b7 ${pk?.last_used_at ? `Last used ${formatTimestamp(pk.last_used_at)}` : "Never used"}`), badges]);
      if (confirmRevokePasskeyId === id) appendAll(actions, [mkBtn("v9-nav-btn v9-btn-danger-outline", "Confirm Revoke", () => revokePasskey(id)), mkBtn("v9-nav-btn", "Cancel", () => { confirmRevokePasskeyId = ""; renderPasskeyList(list); })]);
      else actions.appendChild(mkBtn("v9-nav-btn v9-btn-danger-outline", "Revoke", () => { confirmRevokePasskeyId = id; renderPasskeyList(list); }));
      host.appendChild(appendAll(row, [meta, actions]));
    });
  }
  function renderLeaseList(leases) {
    const ui = getLeaseUi(); if (typeof ui?.renderLeaseList === "function") return ui.renderLeaseList(leases, { revokeLease });
    const host = getEl("v9LeasesList"); if (!host) return; host.textContent = "";
    const list = (Array.isArray(leases) ? leases : []).filter((l) => l && !l.revoked);
    if (!list.length) { host.appendChild(el("p", "v9-pk-empty", "No active scoped leases.")); return; }
    list.forEach((l) => {
      const lid = String(l.lease_id || ""), proj = l.project_name || l.project_id, sc = l.session_count != null ? Number(l.session_count) : (Array.isArray(l.session_ids) ? l.session_ids.length : (l.session_id ? 1 : 0));
      const badges = appendAll(el("div", "v9-pk-badges"), [proj ? el("span", "v9-pk-badge", proj) : null, el("span", "v9-pk-badge", l.scope === "read_handoff" ? "Read + Handoff" : "Read-Only")]);
      const meta = appendAll(el("div", "v9-pk-meta"), [el("div", "v9-pk-title", l.chat_label || proj || "Project"), el("div", "v9-pk-sub", [lid, l.token_prefix, `${sc} session(s)`, `${formatDuration(l.remaining_revisit_s)} idle`, `${formatDuration(l.remaining_max_s)} max`].filter(Boolean).join(" \u00b7 ")), badges]);
      host.appendChild(appendAll(el("div", "v9-lease-item"), [meta, appendAll(el("div", "v9-pk-actions"), [el("span", "v9-pk-badge", `${l.duration_hours || 4}h`), mkBtn("v9-nav-btn v9-btn-danger-outline", "Revoke", () => revokeLease(lid))])]));
    });
  }
  function syncLeaseDefaultControls() {
    const ui = getLeaseUi(); if (typeof ui?.syncDefaultControls === "function") return ui.syncDefaultControls(leaseMeta);
    const fill = (id, vals, fmt, cur) => { const s = getEl(id); if (!s) return; s.textContent = ""; vals.forEach((v) => { const o = el("option", null, fmt(v), { value: String(v) }); if (String(v) === String(cur)) o.selected = true; s.appendChild(o); }); s.value = vals.some((v) => String(v) === String(cur)) ? String(cur) : String(vals[0] ?? ""); };
    fill("v9LeaseDefaultMaxSelect", leaseMeta.allowed_hours, (h) => `${h}h`, leaseMeta.default_max_hours); fill("v9LeaseDefaultRevisitSelect", leaseMeta.allowed_revisit_seconds, formatDuration, leaseMeta.default_revisit_seconds);
  }
  function setLeaseDefaultsStatus(msg, isError) {
    if (leaseSavedTimer) { clearTimeout(leaseSavedTimer); leaseSavedTimer = null; }
    const node = getEl("v9LeaseDefaultsStatus"); if (!node) return; const text = String(msg || "").trim();
    node.textContent = text; node.className = isError ? "v9-pk-status is-error" : "v9-inline-saved"; node.classList?.toggle?.("hidden", !text);
    if (text && !isError && typeof setTimeout === "function") leaseSavedTimer = setTimeout(() => { leaseSavedTimer = null; getEl("v9LeaseDefaultsStatus")?.classList?.add?.("hidden"); }, 2800);
  }
  async function saveLeaseDefaults() {
    if (savingDefaults) return { ok: false, busy: true };
    const maxSel = getEl("v9LeaseDefaultMaxSelect"), revSel = getEl("v9LeaseDefaultRevisitSelect"), prevMax = leaseMeta.default_max_hours, prevRev = leaseMeta.default_revisit_seconds;
    savingDefaults = true; if (maxSel) maxSel.disabled = true; if (revSel) revSel.disabled = true; setLeaseDefaultsStatus("", false);
    try {
      const res = await postJson("/web/api/leases/defaults", { max_duration_hours: Number(maxSel?.value || prevMax), revisit_seconds: Number(revSel?.value || prevRev) });
      updateLeaseMeta(res); syncLeaseDefaultControls(); setLeaseDefaultsStatus("Saved", false); return res;
    } catch (err) {
      leaseMeta.default_max_hours = prevMax; leaseMeta.default_revisit_seconds = prevRev; syncLeaseDefaultControls();
      setLeaseDefaultsStatus((err && err.message) || "Failed to save defaults.", true); return { ok: false, error: err?.message || "SAVE_DEFAULTS_FAILED" };
    } finally { savingDefaults = false; if (maxSel) maxSel.disabled = false; if (revSel) revSel.disabled = false; }
  }
  function ensureSettingsMountShell(mount) {
    if (mount.dataset.v9PkBuilt === "1") return;
    mount.dataset.v9PkBuilt = "1"; mount.textContent = "";
    const pkSub = appendAll(el("div", "v9-pk-subsection"), [
      el("h3", "v9-settings-label", "Passkeys"),
      appendAll(el("div", "v9-pk-register-row"), [el("input", "v9-input", null, { type: "text", id: "v9PasskeyLabelInput", maxLength: 80, placeholder: "e.g. Pixel Fold, YubiKey", "aria-label": "Passkey device label" }), mkBtn("v9-nav-btn v9-btn-primary", "Register Passkey", () => registerPasskey(), { id: "v9RegisterPasskeyBtn" })]),
      el("div", "v9-pk-status hidden", "", { id: "v9PasskeysStatus", role: "status", "aria-live": "polite" }), el("div", "v9-pk-list", "", { id: "v9PasskeysList" }),
    ]);
    const ui = getLeaseUi(), mkSel = (id, txt) => { const lbl = el("label", "v9-settings-budget-field", txt, { for: id }), sel = el("select", "v9-select", null, { id, "aria-label": txt }); sel.addEventListener?.("change", () => saveLeaseDefaults()); lbl.appendChild(sel); return lbl; };
    const leaseSub = typeof ui?.ensureLeaseSubsection === "function" ? ui.ensureLeaseSubsection({ saveDefaults: saveLeaseDefaults, lockAllLeases, meta: leaseMeta })
      : appendAll(el("div", "v9-pk-subsection", null, { id: "v9LeaseSubsection" }), [
          appendAll(el("div", "v9-pk-lease-hdr"), [el("h3", "v9-settings-label", "Session Leases"), mkBtn("v9-nav-btn v9-btn-danger-outline", "Lock All Leases", () => lockAllLeases(), { id: "v9LockAllLeasesBtn" })]),
          appendAll(el("div", "v9-lease-defaults-row", null, { id: "v9LeaseDefaultsRow" }), [mkSel("v9LeaseDefaultMaxSelect", "Default Max Lease"), mkSel("v9LeaseDefaultRevisitSelect", "Default Idle Revisit"), el("span", "v9-inline-saved hidden", "", { id: "v9LeaseDefaultsStatus", role: "status", "aria-live": "polite" })]),
          el("div", "v9-pk-list", "", { id: "v9LeasesList" }),
        ]);
    appendAll(mount, [pkSub, leaseSub]); syncLeaseDefaultControls();
  }
  function resetPendingConfirm() {
    const hadConfirm = Boolean(confirmRevokePasskeyId); confirmRevokePasskeyId = "";
    const mount = getEl("v9SettingsPasskeysMount"), host = getEl("v9PasskeysList");
    if (hadConfirm && host && (!mount || !mount.classList?.contains?.("hidden"))) renderPasskeyList(lastPasskeys);
  }
  async function syncSettingsSection() {
    const seq = ++syncSeq, V9 = getV9(), st = getState(), isLive = () => Boolean(V9.isLiveAuthenticated?.() ?? (!st.demoMode && (st.sessionUnlocked || st.passphrase))), unlockedLive = isLive();
    let mount = getEl("v9SettingsPasskeysMount");
    if (!mount && unlockedLive) {
      const body = document.querySelector("#v9SettingsPanelSecurity, #v9SettingsDialog .v9-settings-body");
      if (body) { mount = el("section", "v9-settings-section v9-passkeys-section", null, { id: "v9SettingsPasskeysMount", "aria-label": "Passkeys and session leases" }); body.appendChild(mount); }
    }
    if (!unlockedLive) {
      confirmRevokePasskeyId = ""; lastPasskeys = [];
      if (getEl("v9PasskeysList")) getEl("v9PasskeysList").textContent = ""; if (getEl("v9LeasesList")) getEl("v9LeasesList").textContent = "";
      setSettingsStatus("", false); setLeaseDefaultsStatus("", false);
      mount?.classList?.add?.("hidden"); getEl("v9SecurityLockedHint")?.classList?.remove?.("hidden"); return;
    }
    if (!mount) return;
    mount.classList?.remove?.("hidden"); getEl("v9SecurityLockedHint")?.classList?.add?.("hidden"); ensureSettingsMountShell(mount);
    const regBtn = getEl("v9RegisterPasskeyBtn"); if (regBtn) regBtn.disabled = !isWebAuthnAvailable();
    if (seq !== syncSeq || !isLive()) return;
    try { const [pks, leases] = await Promise.all([loadPasskeys().catch(() => []), loadLeases().catch(() => [])]); if (seq !== syncSeq || !isLive()) return; renderPasskeyList(pks); syncLeaseDefaultControls(); renderLeaseList(leases); } catch (_err) {}
  }
  const api = {
    isValidBase64Url, base64urlToUint8Array, uint8ArrayToBase64url, isWebAuthnAvailable, formatTransportLabel,
    probeAuthStatus, syncPasskeyButton, syncFromBootAuth, getBootAuth, updateBootAuth, loginWithPasskey, logoutSession,
    lockAllLeases, registerPasskey, revokePasskey, revokeLease, loadPasskeys, loadLeases, saveLeaseDefaults,
    renderLeaseList, syncLeaseDefaultControls, syncSettingsSection, refresh: syncSettingsSection, resetPendingConfirm,
  };
  const V9 = getV9(); V9.Passkeys = api; root.AgyV9.Passkeys = api; root.V9.Passkeys = api;
  syncFromBootAuth();
  if (typeof document !== "undefined" && document.readyState === "loading") document.addEventListener?.("DOMContentLoaded", syncFromBootAuth, { once: true });
})();
