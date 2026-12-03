/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 — WebAuthn Passkeys, Session Auth Probe & Scoped Leases UI */
(() => {
  const root = typeof window !== "undefined" ? window : globalThis;
  const B64URL_RE = /^[A-Za-z0-9_-]+$/;
  const TRANSPORT_LABELS = { internal: "This device", hybrid: "Cross-device QR", usb: "Security key", nfc: "NFC key", ble: "Bluetooth" };
  const DEFAULT_ALLOWED_HOURS = [1, 2, 4, 8, 12], DEFAULT_ALLOWED_REVISIT = [1800, 3600, 7200, 14400];
  const boundEls = typeof WeakSet === "function" ? new WeakSet() : null;
  let lastRpId = "", cachedUserId = "", confirmRevokePasskeyId = "", lastHasPasskeys = false;
  let lastPasskeys = [], loginBusy = false, registerBusy = false, lockAllBusy = false, savingDefaults = false;
  let syncSeq = 0, leaseSavedTimer = null;
  let leaseMeta = { allowed_hours: DEFAULT_ALLOWED_HOURS.slice(), allowed_revisit_seconds: DEFAULT_ALLOWED_REVISIT.slice(), default_max_hours: 4, default_revisit_seconds: 3600 };
  const formatTransportLabel = (t) => TRANSPORT_LABELS[String(t || "").trim().toLowerCase()] || "Passkey";

  const getV9 = () => { const v9 = root.V9 || root.AgyV9 || {}; if (!root.AgyV9) root.AgyV9 = v9; if (!root.V9) root.V9 = v9; return v9; };
  const getState = () => { const V9 = getV9(); return (V9.state = V9.state || {}); };
  const getEl = (id) => (typeof document !== "undefined" && typeof document.getElementById === "function" ? document.getElementById(id) : null);
  const isResOk = (res) => Boolean(res && (res.ok === true || (res.ok === undefined && (res.status == null || (res.status >= 200 && res.status < 300)))));
  const isValidBase64Url = (s) => typeof s === "string" && s.length > 0 && s.length % 4 !== 1 && B64URL_RE.test(s);
  const isCancelErr = (err) => Boolean(err && (err.name === "NotAllowedError" || err.name === "AbortError"));
  const cleanIdStr = (cred) => String((cred && (cred.id || cred.rawId)) || "").replace(/=+$/, "");
  function getApiRoot() {
    const V9 = getV9(), st = getState();
    if (typeof st.apiRoot === "string" && st.apiRoot.trim()) return st.apiRoot.trim().replace(/\/+$/, "");
    if (typeof V9.getBasePath === "function") return String(V9.getBasePath() || "").replace(/\/+$/, "");
    return (typeof root.location?.pathname === "string" ? root.location.pathname : "").replace(/\/web(?:\/v9)?(?:\/index\.html)?\/?$/, "");
  }
  function base64urlToUint8Array(input) {
    if (input instanceof Uint8Array) return input;
    if (input instanceof ArrayBuffer) return new Uint8Array(input);
    const clean = String(input || "").replace(/=+$/, "");
    if (!isValidBase64Url(clean)) throw new Error("Invalid Base64URL string.");
    const b64 = clean.replace(/-/g, "+").replace(/_/g, "/");
    const bin = atob(b64 + (b64.length % 4 ? "=".repeat(4 - (b64.length % 4)) : "")), out = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i += 1) out[i] = bin.charCodeAt(i);
    return out;
  }
  function uint8ArrayToBase64url(buf) {
    if (typeof buf === "string") return buf.replace(/=+$/, "");
    const bytes = buf instanceof Uint8Array ? buf : new Uint8Array(buf || 0);
    let bin = "";
    for (let i = 0; i < bytes.length; i += 1) bin += String.fromCharCode(bytes[i]);
    return btoa(bin).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
  }
  const isWebAuthnAvailable = () => Boolean(typeof root.PublicKeyCredential !== "undefined" && typeof navigator !== "undefined" && navigator.credentials && typeof navigator.credentials.get === "function" && typeof navigator.credentials.create === "function");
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
    const r = cred.response || {}, out = { id: cred.id || (cred.rawId ? uint8ArrayToBase64url(cred.rawId) : ""), rawId: cred.rawId ? uint8ArrayToBase64url(cred.rawId) : (cred.id || ""), type: cred.type || "public-key", clientExtensionResults: typeof cred.getClientExtensionResults === "function" ? cred.getClientExtensionResults() : (cred.clientExtensionResults || {}), response: {} };
    if (cred.authenticatorAttachment) out.authenticatorAttachment = cred.authenticatorAttachment;
    if (r.clientDataJSON) out.response.clientDataJSON = uint8ArrayToBase64url(r.clientDataJSON);
    if (r.attestationObject) {
      out.response.attestationObject = uint8ArrayToBase64url(r.attestationObject);
      if (typeof r.getTransports === "function") out.response.transports = r.getTransports();
      else if (Array.isArray(r.transports)) out.response.transports = r.transports.slice();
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
    if (st.passphrase) {
      if (typeof hdrs.set === "function") { if (!hdrs.has("X-Nexus-Passphrase")) hdrs.set("X-Nexus-Passphrase", st.passphrase); }
      else if (!hdrs["X-Nexus-Passphrase"]) hdrs["X-Nexus-Passphrase"] = st.passphrase;
    }
    opts.headers = hdrs;
    const res = await fetch(`${getApiRoot()}${subPath.startsWith("/") ? subPath : `/${subPath}`}`, opts);
    let data = null;
    try { data = await res.json(); } catch (_e) {}
    if (!isResOk(res)) { const err = new Error((data && data.error) || `HTTP ${res ? res.status : "error"}`); err.status = res ? res.status : 0; if (data && data.code) err.code = data.code; throw err; }
    return data;
  }
  const postJson = (subPath, body) => apiJson(subPath, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body || {}) });
  function el(tag, className, text, attrs) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null) node.textContent = String(text);
    if (attrs) Object.entries(attrs).forEach(([k, v]) => (k === "role" || k === "for" || k.startsWith("aria-") ? node.setAttribute(k, v) : (node[k] = v)));
    return node;
  }
  function mkBtn(className, text, onClick, attrs) {
    const b = el("button", className, text, Object.assign({ type: "button" }, attrs || {}));
    if (typeof onClick === "function") b.addEventListener("click", onClick);
    return b;
  }
  function setBtnBusy(b, busy, busyLabel, idleLabel) {
    if (!b) return;
    b.disabled = Boolean(busy);
    if (busy) { b.setAttribute?.("aria-busy", "true"); b.textContent = busyLabel; } else { b.removeAttribute?.("aria-busy"); b.textContent = idleLabel; }
  }
  function setAuthError(msg) {
    const text = String(msg || "").trim(), errEl = getEl("v9AuthErr"), statusEl = getEl("v9AuthStatus");
    if (errEl) { errEl.textContent = text; errEl.classList?.toggle?.("hidden", !text); } else if (statusEl) statusEl.textContent = text;
  }
  function setSettingsStatus(msg, isError) {
    const node = getEl("v9PasskeysStatus");
    if (!node) return;
    const text = String(msg || "").trim();
    node.textContent = text; node.classList?.toggle?.("hidden", !text); node.classList?.toggle?.("is-error", Boolean(text && isError));
  }
  function bindUnlockBtn(unlockBtn) {
    if (!unlockBtn || unlockBtn.dataset?.v9PkBound === "1" || (boundEls && boundEls.has(unlockBtn))) return;
    if (unlockBtn.dataset) unlockBtn.dataset.v9PkBound = "1";
    if (boundEls) boundEls.add(unlockBtn);
    unlockBtn.addEventListener?.("click", () => loginWithPasskey());
  }

  function ensurePasskeyOverlayControls() {
    const overlay = getEl("v9AuthOverlay");
    let unlockBtn = getEl("v9PasskeyUnlockBtn"), note = getEl("v9PasskeySupportNote");
    if (!unlockBtn && overlay && typeof document.createElement === "function") {
      const row = el("div", "v9-passkey-gate-row", "", { id: "v9PasskeyUnlockRow" });
      unlockBtn = el("button", "v9-nav-btn v9-btn-primary v9-passkey-cta hidden", "Sign in with Passkey", { type: "button", id: "v9PasskeyUnlockBtn" });
      row.appendChild(unlockBtn);
      const anchor = getEl("v9AuthStatus") || getEl("v9RelayLockedCard");
      if (anchor && anchor.parentNode === overlay) overlay.insertBefore(row, anchor); else overlay.appendChild(row);
    }
    if (!note && unlockBtn?.parentNode && typeof document.createElement === "function") {
      note = el("span", "v9-passkey-note hidden", "", { id: "v9PasskeySupportNote" });
      unlockBtn.parentNode.appendChild(note);
    }
    bindUnlockBtn(unlockBtn);
    return { btn: unlockBtn, note, row: getEl("v9PasskeyUnlockRow") };
  }

  function getBootAuth() {
    const st = getState();
    if (st.authBoot && typeof st.authBoot === "object") return st.authBoot;
    return root.__AGY_BOOT_AUTH && typeof root.__AGY_BOOT_AUTH === "object" ? root.__AGY_BOOT_AUTH : null;
  }
  function updateBootAuth(patch) {
    const next = Object.assign({}, getBootAuth() || {}, patch || {});
    getState().authBoot = next;
    if (root.__AGY_BOOT_AUTH && typeof root.__AGY_BOOT_AUTH === "object") Object.assign(root.__AGY_BOOT_AUTH, next);
    return next;
  }
  function clearWarmStatsCache() {
    const V9 = getV9();
    V9.AuthBoot?.clearWarmStats?.();
    if (root.V9AuthBoot && root.V9AuthBoot !== V9.AuthBoot) root.V9AuthBoot.clearWarmStats?.();
  }
  function syncPasskeyButton(hasPasskeysArg) {
    if (typeof hasPasskeysArg === "boolean") lastHasPasskeys = hasPasskeysArg;
    else if (!lastHasPasskeys && (getBootAuth()?.has_passkeys || getBootAuth()?.passkey_enabled)) lastHasPasskeys = true;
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
    if (rawBoot && typeof rawBoot === "object" && !st.authBoot) st.authBoot = Object.assign({}, rawBoot);
    const boot = getBootAuth(), hasPk = Boolean(boot && (boot.has_passkeys || boot.passkey_enabled));
    if (hasPk) syncPasskeyButton(true); else bindUnlockBtn(getEl("v9PasskeyUnlockBtn"));
    return boot;
  }
  async function signalUnknown(rpId, credentialId) {
    if (!rpId || !isValidBase64Url(credentialId) || typeof root.PublicKeyCredential?.signalUnknownCredential !== "function") return;
    try { await root.PublicKeyCredential.signalUnknownCredential({ rpId, credentialId }); }
    catch (err) { console.warn("PublicKeyCredential.signalUnknownCredential failed:", err); }
  }
  async function signalAcceptedList(rpId, userId, passkeys) {
    if (!rpId || !isValidBase64Url(userId) || typeof root.PublicKeyCredential?.signalAllAcceptedCredentials !== "function") return;
    const allAcceptedCredentialIds = (Array.isArray(passkeys) ? passkeys : []).map((p) => String((p && p.id) || "").replace(/=+$/, "")).filter(isValidBase64Url);
    try { await root.PublicKeyCredential.signalAllAcceptedCredentials({ rpId, userId, allAcceptedCredentialIds }); }
    catch (err) { console.warn("PublicKeyCredential.signalAllAcceptedCredentials failed:", err); }
  }
  async function triggerUnlockedHydration(data, opts) {
    const V9 = getV9(), cb = typeof opts === "function" ? opts : opts?.onAuthenticated;
    getEl("v9AuthOverlay")?.classList?.add?.("hidden");
    getEl("v9AppShell")?.classList?.remove?.("hidden");
    if (typeof cb === "function") return cb(data);
    const hydrateOpts = opts && typeof opts === "object" && opts.refresh ? { refresh: true } : undefined;
    const hydrate = V9.hydrateUnlocked || root.V9?.hydrateUnlocked || root.AgyV9?.hydrateUnlocked;
    if (typeof hydrate === "function") return hydrateOpts ? hydrate(data, hydrateOpts) : hydrate(data);
    const reload = V9.reloadAll || root.V9?.reloadAll || root.AgyV9?.reloadAll;
    if (typeof reload === "function") return hydrateOpts ? reload(data, hydrateOpts) : reload(data);
    return data;
  }
  async function probeAuthStatus(opts) {
    const V9 = getV9(), st = getState();
    const isDemo = () => Boolean(st.demoMode || (typeof V9.isStaticShowcase === "function" && V9.isStaticShowcase()));
    if (isDemo()) { syncPasskeyButton(false); return { authenticated: false, demo: true }; }
    try {
      const res = await fetch(`${getApiRoot()}/web/api/auth/status`, { method: "GET", credentials: "same-origin", cache: "no-store" });
      if (!isResOk(res)) { syncPasskeyButton(Boolean(getBootAuth()?.has_passkeys)); return { authenticated: false, error: true, status: res?.status || 0 }; }
      const data = await res.json().catch(() => ({}));
      if (isDemo()) { syncPasskeyButton(false); return { authenticated: false, demo: true }; }
      if (data.rp_id) lastRpId = String(data.rp_id);
      if (data.user_id && isValidBase64Url(String(data.user_id))) cachedUserId = String(data.user_id);
      const unlocked = Boolean(data.authenticated === true || data.unlocked === true);
      const hasPasskeys = Boolean(data.has_passkeys || data.passkeys_registered || Number(data.registered_count || 0) > 0);
      const prevBoot = getBootAuth() || {};
      updateBootAuth({
        unlocked, has_passkeys: hasPasskeys, passkey_enabled: Boolean(data.passkey_enabled ?? hasPasskeys),
        session_unlocked: Boolean(data.session_unlocked ?? (unlocked && (data.auth_method === "passkey_session" || prevBoot.session_unlocked))),
        cookie_valid: Boolean(data.cookie_valid ?? (unlocked && data.auth_method === "passkey_session")),
      });
      syncPasskeyButton(hasPasskeys);
      if (unlocked) {
        st.sessionUnlocked = true; st.authMethod = data.auth_method || st.authMethod || "passkey_session"; st.demoMode = false;
        await triggerUnlockedHydration(data.authenticated === true ? data : Object.assign({}, data, { authenticated: true }), opts);
      }
      return data;
    } catch (_err) { syncPasskeyButton(Boolean(getBootAuth()?.has_passkeys)); return { authenticated: false, error: true }; }
  }
  async function loginWithPasskey(opts) {
    if (loginBusy) return { ok: false, busy: true };
    const st = getState(), unlockBtn = getEl("v9PasskeyUnlockBtn");
    if (!isWebAuthnAvailable()) { setAuthError("Passkeys require a WebAuthn-capable browser over HTTPS or localhost."); return { ok: false, error: "WEBAUTHN_UNAVAILABLE" }; }
    loginBusy = true; setAuthError(""); setBtnBusy(unlockBtn, true, "Signing in...", "Sign in with Passkey");
    let rpId = lastRpId, credId = "";
    try {
      const optRes = await postJson("/web/api/auth/passkey/login/options", {}), rawOpts = optRes.options || optRes;
      rpId = String(optRes.rp_id || rawOpts.rpId || rawOpts.rp?.id || rpId || ""); if (rpId) lastRpId = rpId;
      let rawCred;
      try { rawCred = await navigator.credentials.get({ publicKey: parseWebAuthnOptions(rawOpts, "parseRequestOptionsFromJSON", "allowCredentials") }); }
      catch (err) {
        if (isCancelErr(err)) { setAuthError("Passkey sign-in was cancelled. Try again or enter your passphrase."); return { ok: false, cancelled: true }; }
        setAuthError((err && err.message) || "Passkey prompt failed."); return { ok: false, error: err?.name || "WEBAUTHN_GET_FAILED" };
      }
      const credential = serializeCredential(rawCred); credId = cleanIdStr(credential);
      if (!credential || !credId) { setAuthError("No passkey credential returned."); return { ok: false, error: "EMPTY_CREDENTIAL" }; }
      const verified = await postJson("/web/api/auth/passkey/login/verify", { challenge_id: optRes.challenge_id, credential });
      if (verified && verified.ok === false) { const verr = new Error(verified.error || "Passkey verification failed."); verr.status = verified.status || 401; verr.code = verified.code || ""; throw verr; }
      st.sessionUnlocked = true; st.authMethod = verified.auth_method || "passkey_session"; st.demoMode = false; st.bundle = null;
      updateBootAuth({ unlocked: true, session_unlocked: true, has_passkeys: true, passkey_enabled: true, cookie_valid: true });
      try { localStorage.removeItem("nexus_demo_mode"); } catch (_e) {}
      clearWarmStatsCache(); setAuthError("");
      const hydrateArg = typeof opts === "function" ? { onAuthenticated: opts, refresh: true } : Object.assign({ refresh: true }, opts || {});
      await triggerUnlockedHydration(verified, hydrateArg);
      return verified;
    } catch (err) {
      if (err && (err.status === 404 || err.code === "CREDENTIAL_NOT_FOUND")) {
        await signalUnknown(rpId, credId);
        setAuthError("This passkey is no longer registered. Sign in with your passphrase or another passkey.");
      } else setAuthError((err && err.message) || "Passkey verification failed.");
      return { ok: false, status: err?.status || 0, error: err?.message || "LOGIN_FAILED" };
    } finally { loginBusy = false; setBtnBusy(unlockBtn, false, "Signing in...", "Sign in with Passkey"); }
  }
  function resetToLockedUI(reasonMsg) {
    const V9 = getV9(), st = getState();
    st.sessionUnlocked = false; st.authMethod = ""; confirmRevokePasskeyId = ""; lastPasskeys = [];
    if (getBootAuth()) updateBootAuth({ unlocked: false, session_unlocked: false, cookie_valid: false });
    V9.Settings?.closeDialog?.(false);
    if (typeof V9.lockDashboard === "function") V9.lockDashboard(reasonMsg);
    else if (typeof V9.handleUnauthorized === "function") V9.handleUnauthorized(reasonMsg || "");
    else { getEl("v9AppShell")?.classList?.add?.("hidden"); getEl("v9AuthOverlay")?.classList?.remove?.("hidden"); }
    setAuthError(reasonMsg || "");
  }

  async function logoutSession(lockLeases = false) {
    const st = getState(), isDemo = Boolean(st.demoMode || (!st.passphrase && !st.sessionUnlocked));
    if (!isDemo) { try { await postJson("/web/api/auth/logout", { lock_leases: Boolean(lockLeases) }); } catch (_err) {} }
    resetToLockedUI(""); await probeAuthStatus();
    return { ok: true, lock_leases: Boolean(lockLeases) };
  }
  async function lockAllLeases() {
    if (lockAllBusy) return { ok: false, busy: true };
    const V9 = getV9(), lockBtn = getEl("v9LockAllLeasesBtn");
    lockAllBusy = true; setBtnBusy(lockBtn, true, "Locking...", "Lock All Leases");
    try {
      const res = await postJson("/web/api/leases/lock-all", {});
      V9.showToast?.("Locked all scoped leases and signed out");
      resetToLockedUI("All scoped leases locked. Sign in to continue."); await probeAuthStatus(); return res;
    } catch (err) {
      const msg = (err && err.message) || "Failed to lock active leases.";
      setSettingsStatus(msg, true); V9.showToast?.(msg); return { ok: false, error: err?.message || "LOCK_ALL_FAILED" };
    } finally { lockAllBusy = false; setBtnBusy(lockBtn, false, "Locking...", "Lock All Leases"); }
  }
  function formatDuration(seconds) {
    const s = Math.max(0, Math.round(Number(seconds || 0)));
    if (s < 60) return `${s}s`;
    const mins = Math.floor(s / 60);
    if (mins < 60) return `${mins}m`;
    const hrs = Math.floor(mins / 60), rem = mins % 60;
    return rem ? `${hrs}h ${rem}m` : `${hrs}h`;
  }
  function formatTimestamp(val) {
    if (!val) return "Never";
    const d = typeof val === "number" ? new Date(val * 1000) : new Date(val);
    return Number.isNaN(d.getTime()) ? String(val) : d.toLocaleString(undefined, { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" });
  }
  async function loadPasskeys() {
    const res = await apiJson("/web/api/auth/passkeys", { method: "GET", cache: "no-store" });
    if (res?.rp_id) lastRpId = String(res.rp_id);
    if (res?.user_id && isValidBase64Url(String(res.user_id))) cachedUserId = String(res.user_id);
    return Array.isArray(res) ? res : (res?.passkeys || []);
  }
  function updateLeaseMeta(res) {
    if (!res || Array.isArray(res)) return;
    if (Array.isArray(res.allowed_hours) && res.allowed_hours.length) leaseMeta.allowed_hours = res.allowed_hours.map(Number).filter(Number.isFinite);
    if (Array.isArray(res.allowed_revisit_seconds) && res.allowed_revisit_seconds.length) leaseMeta.allowed_revisit_seconds = res.allowed_revisit_seconds.map(Number).filter(Number.isFinite);
    const mh = Number(res.default_max_hours ?? res.max_duration_hours), rs = Number(res.default_revisit_seconds ?? res.revisit_seconds);
    if (Number.isFinite(mh) && mh > 0) leaseMeta.default_max_hours = mh;
    if (Number.isFinite(rs) && rs > 0) leaseMeta.default_revisit_seconds = rs;
  }
  async function loadLeases() {
    const res = await apiJson("/web/api/leases", { method: "GET", cache: "no-store" });
    updateLeaseMeta(res);
    return Array.isArray(res) ? res : (res?.leases || res?.items || []);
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
      const rawCred = await navigator.credentials.create({ publicKey: parseWebAuthnOptions(rawOpts, "parseCreationOptionsFromJSON", "excludeCredentials") });
      const credential = serializeCredential(rawCred); credId = cleanIdStr(credential);
      if (!credential || !credId) throw new Error("No passkey credential created.");
      let verifyRes;
      try {
        verifyRes = await postJson("/web/api/auth/passkey/register/verify", { challenge_id: optRes.challenge_id, credential, label });
        if (verifyRes && verifyRes.ok === false) { const verr = new Error(verifyRes.error || "Registration verify failed."); verr.status = verifyRes.status || 400; verr.code = verifyRes.code || ""; throw verr; }
      } catch (verifyErr) {
        if (verifyErr?.status !== 409 && verifyErr?.code !== "DUPLICATE_CREDENTIAL") await signalUnknown(rpId, credId);
        throw verifyErr;
      }
      if (inp) inp.value = "";
      V9.showToast?.("Passkey registered");
      const list = await loadPasskeys();
      await signalAcceptedList(rpId, String(verifyRes?.user_id || cachedUserId), list);
      renderPasskeyList(list); return verifyRes;
    } catch (err) {
      if (isCancelErr(err)) { setSettingsStatus("Passkey registration was cancelled.", false); return { ok: false, cancelled: true }; }
      setSettingsStatus((err && err.message) || "Passkey registration failed.", true); return { ok: false, error: err?.message || "REGISTER_FAILED" };
    } finally { registerBusy = false; setBtnBusy(regBtn, false, "Registering...", "Register Passkey"); }
  }
  async function revokePasskey(id) {
    const V9 = getV9(), cleanId = String(id || "").trim();
    if (!cleanId) return { ok: false };
    try {
      const res = await postJson(`/web/api/auth/passkeys/${encodeURIComponent(cleanId)}/revoke`, {});
      confirmRevokePasskeyId = ""; V9.showToast?.("Passkey revoked");
      const list = await loadPasskeys();
      await signalAcceptedList(String(res?.rp_id || lastRpId), String(res?.user_id || cachedUserId), list);
      renderPasskeyList(list); return res;
    } catch (err) { setSettingsStatus((err && err.message) || "Failed to revoke passkey.", true); return { ok: false, error: err?.message || "REVOKE_FAILED" }; }
  }
  async function revokeLease(leaseId) {
    const V9 = getV9(), cleanId = String(leaseId || "").trim();
    if (!cleanId) return { ok: false };
    try {
      const res = await postJson(`/web/api/leases/${encodeURIComponent(cleanId)}/revoke`, {});
      V9.showToast?.("Scoped lease revoked"); renderLeaseList(await loadLeases()); return res;
    } catch (err) { setSettingsStatus((err && err.message) || "Failed to revoke scoped lease.", true); return { ok: false, error: err?.message || "REVOKE_LEASE_FAILED" }; }
  }

  function renderPasskeyList(passkeys) {
    const host = getEl("v9PasskeysList"), list = Array.isArray(passkeys) ? passkeys : [];
    lastPasskeys = list.slice();
    if (!host) return;
    host.textContent = "";
    if (!list.length) { host.appendChild(el("p", "v9-pk-empty", "No passkeys registered yet.")); return; }
    list.forEach((pk) => {
      const id = String(pk?.id || ""), row = el("div", "v9-pk-item"), meta = el("div", "v9-pk-meta");
      meta.append(el("div", "v9-pk-title", pk?.label || "Unnamed Passkey"), el("div", "v9-pk-sub", `Added ${formatTimestamp(pk?.created_at)} \u00b7 ${pk?.last_used_at ? `Last used ${formatTimestamp(pk.last_used_at)}` : "Never used"}`));
      const badges = el("div", "v9-pk-badges");
      (Array.isArray(pk?.transports) && pk.transports.length ? pk.transports : [""]).forEach((tr) => badges.appendChild(el("span", "v9-pk-badge", formatTransportLabel(tr))));
      meta.appendChild(badges);
      const actions = el("div", "v9-pk-actions");
      if (confirmRevokePasskeyId === id) actions.append(mkBtn("v9-nav-btn v9-btn-danger-outline", "Confirm Revoke", () => revokePasskey(id)), mkBtn("v9-nav-btn", "Cancel", () => { confirmRevokePasskeyId = ""; renderPasskeyList(list); }));
      else actions.appendChild(mkBtn("v9-nav-btn v9-btn-danger-outline", "Revoke", () => { confirmRevokePasskeyId = id; renderPasskeyList(list); }));
      row.append(meta, actions); host.appendChild(row);
    });
  }

  function renderLeaseList(leases) {
    const host = getEl("v9LeasesList");
    if (!host) return;
    host.textContent = "";
    const list = (Array.isArray(leases) ? leases : []).filter((l) => !l?.revoked);
    if (!list.length) { host.appendChild(el("p", "v9-pk-empty", "No active scoped leases. Grant a time-bounded scoped session token when issuing a cloud or mobile handoff.")); return; }
    list.forEach((lease) => {
      const lid = String(lease?.lease_id || ""), row = el("div", "v9-lease-item"), meta = el("div", "v9-pk-meta");
      const sid = lease?.short_session_id || String(lease?.session_id || "").slice(0, 8);
      const subTxt = [sid, lease?.token_prefix, `${formatDuration(lease?.remaining_revisit_s)} revisit`, `${formatDuration(lease?.remaining_max_s)} max`].filter(Boolean).join(" \u00b7 ");
      meta.append(el("div", "v9-pk-title", lease?.project_name || lease?.project_id || "Project"), el("div", "v9-pk-sub", subTxt));
      const actions = el("div", "v9-pk-actions");
      actions.append(el("span", "v9-pk-badge", `${lease?.duration_hours || 4}h`), mkBtn("v9-nav-btn v9-btn-danger-outline", "Revoke", () => revokeLease(lid)));
      row.append(meta, actions); host.appendChild(row);
    });
  }
  function populateLeaseSelect(id, values, fmt, currentVal) {
    const sel = getEl(id);
    if (!sel) return;
    sel.textContent = "";
    const strVal = String(currentVal);
    values.forEach((v) => { const opt = el("option", null, fmt(v), { value: String(v) }); if (String(v) === strVal) opt.selected = true; sel.appendChild(opt); });
    sel.value = values.some((v) => String(v) === strVal) ? strVal : String(values[0] ?? "");
  }
  function syncLeaseDefaultControls() {
    populateLeaseSelect("v9LeaseDefaultMaxSelect", leaseMeta.allowed_hours, (h) => `${h}h`, leaseMeta.default_max_hours);
    populateLeaseSelect("v9LeaseDefaultRevisitSelect", leaseMeta.allowed_revisit_seconds, formatDuration, leaseMeta.default_revisit_seconds);
  }
  function setLeaseDefaultsStatus(msg, isError) {
    if (leaseSavedTimer) { clearTimeout(leaseSavedTimer); leaseSavedTimer = null; }
    const node = getEl("v9LeaseDefaultsStatus");
    if (!node) return;
    const text = String(msg || "").trim();
    node.textContent = text; node.className = isError ? "v9-pk-status is-error" : "v9-inline-saved"; node.classList?.toggle?.("hidden", !text);
    if (text && !isError && typeof setTimeout === "function") leaseSavedTimer = setTimeout(() => { leaseSavedTimer = null; getEl("v9LeaseDefaultsStatus")?.classList?.add?.("hidden"); }, 2800);
  }
  async function saveLeaseDefaults() {
    if (savingDefaults) return { ok: false, busy: true };
    const maxSel = getEl("v9LeaseDefaultMaxSelect"), revSel = getEl("v9LeaseDefaultRevisitSelect");
    const prevMax = leaseMeta.default_max_hours, prevRev = leaseMeta.default_revisit_seconds;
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
    const pkSub = el("div", "v9-pk-subsection"), formRow = el("div", "v9-pk-register-row");
    formRow.append(el("input", "v9-input", null, { type: "text", id: "v9PasskeyLabelInput", maxLength: 80, placeholder: "e.g. Pixel Fold, YubiKey", "aria-label": "Passkey device label" }), mkBtn("v9-nav-btn v9-btn-primary", "Register Passkey", () => registerPasskey(), { id: "v9RegisterPasskeyBtn" }));
    pkSub.append(el("h3", "v9-settings-label", "Passkeys"), formRow, el("div", "v9-pk-status hidden", "", { id: "v9PasskeysStatus", role: "status", "aria-live": "polite" }), el("div", "v9-pk-list", "", { id: "v9PasskeysList" }));
    const leaseSub = el("div", "v9-pk-subsection"), leaseHdr = el("div", "v9-pk-lease-hdr"), defaultsRow = el("div", "v9-lease-defaults-row", null, { id: "v9LeaseDefaultsRow" });
    const mkSelField = (id, labelTxt) => {
      const lbl = el("label", "v9-settings-budget-field", labelTxt, { for: id }), sel = el("select", "v9-select", null, { id, "aria-label": labelTxt });
      sel.addEventListener("change", () => saveLeaseDefaults()); lbl.appendChild(sel); return lbl;
    };
    defaultsRow.append(mkSelField("v9LeaseDefaultMaxSelect", "Default Max Lease"), mkSelField("v9LeaseDefaultRevisitSelect", "Default Idle Revisit"), el("span", "v9-inline-saved hidden", "", { id: "v9LeaseDefaultsStatus", role: "status", "aria-live": "polite" }));
    leaseHdr.append(el("h3", "v9-settings-label", "Session Leases"), mkBtn("v9-nav-btn v9-btn-danger-outline", "Lock All Leases", () => lockAllLeases(), { id: "v9LockAllLeasesBtn" }));
    leaseSub.append(leaseHdr, defaultsRow, el("div", "v9-pk-list", "", { id: "v9LeasesList" }));
    mount.append(pkSub, leaseSub); syncLeaseDefaultControls();
  }
  function resetPendingConfirm() {
    const hadConfirm = Boolean(confirmRevokePasskeyId); confirmRevokePasskeyId = "";
    const mount = getEl("v9SettingsPasskeysMount"), host = getEl("v9PasskeysList");
    if (hadConfirm && host && (!mount || !mount.classList?.contains?.("hidden"))) renderPasskeyList(lastPasskeys);
  }
  async function syncSettingsSection() {
    const seq = ++syncSeq, V9 = getV9(), st = getState();
    const isLive = () => Boolean(V9.isLiveAuthenticated?.() ?? (!st.demoMode && (st.sessionUnlocked || st.passphrase)));
    const unlockedLive = isLive();
    let mount = getEl("v9SettingsPasskeysMount");
    if (!mount && unlockedLive) {
      const body = document.querySelector("#v9SettingsPanelSecurity, #v9SettingsDialog .v9-settings-body");
      if (body) { mount = el("section", "v9-settings-section v9-passkeys-section", null, { id: "v9SettingsPasskeysMount", "aria-label": "Passkeys and session leases" }); body.appendChild(mount); }
    }
    if (!unlockedLive) {
      confirmRevokePasskeyId = ""; lastPasskeys = [];
      const pkHost = getEl("v9PasskeysList"), leaseHost = getEl("v9LeasesList");
      if (pkHost) pkHost.textContent = ""; if (leaseHost) leaseHost.textContent = "";
      setSettingsStatus("", false); setLeaseDefaultsStatus("", false);
      mount?.classList?.add?.("hidden"); getEl("v9SecurityLockedHint")?.classList?.remove?.("hidden"); return;
    }
    if (!mount) return;
    mount.classList?.remove?.("hidden"); getEl("v9SecurityLockedHint")?.classList?.add?.("hidden"); ensureSettingsMountShell(mount);
    const regBtn = getEl("v9RegisterPasskeyBtn");
    if (regBtn) regBtn.disabled = !isWebAuthnAvailable();
    if (seq !== syncSeq || !isLive()) return;
    try {
      const [pks, leases] = await Promise.all([loadPasskeys().catch(() => []), loadLeases().catch(() => [])]);
      if (seq !== syncSeq || !isLive()) return;
      renderPasskeyList(pks); syncLeaseDefaultControls(); renderLeaseList(leases);
    } catch (_err) {}
  }
  const api = {
    isValidBase64Url, base64urlToUint8Array, uint8ArrayToBase64url, isWebAuthnAvailable, formatTransportLabel,
    probeAuthStatus, syncPasskeyButton, syncFromBootAuth, loginWithPasskey, logoutSession, lockAllLeases,
    registerPasskey, revokePasskey, revokeLease, loadPasskeys, loadLeases, saveLeaseDefaults,
    syncSettingsSection, refresh: syncSettingsSection, resetPendingConfirm,
  };
  const V9 = getV9(); V9.Passkeys = api; root.AgyV9.Passkeys = api; root.V9.Passkeys = api;
  syncFromBootAuth();
  if (typeof document !== "undefined" && document.readyState === "loading") document.addEventListener?.("DOMContentLoaded", syncFromBootAuth, { once: true });
})();
