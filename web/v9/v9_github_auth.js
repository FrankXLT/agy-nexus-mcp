/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 -- GitHub Auth Controller, Topbar & Drawer Sync, Profile Panel */
(() => {
  window.V9 = window.V9 || window.AgyV9 || {};
  const V9 = window.V9;

  const OCTOCAT_SVG_15 = '<svg width="15" height="15" viewBox="0 0 16 16" fill="currentColor" aria-hidden="true"><path d="M8 1a7 7 0 0 0-2.21 13.64c.35.06.48-.15.48-.34v-1.2c-1.95.42-2.36-.94-2.36-.94-.32-.81-.78-1.03-.78-1.03-.64-.43.05-.42.05-.42.7.05 1.07.72 1.07.72.63 1.07 1.64.76 2.04.58.06-.45.24-.76.44-.93-1.56-.18-3.2-.78-3.2-3.47 0-.77.27-1.4.72-1.89-.07-.18-.31-.9.07-1.86 0 0 .59-.19 1.93.72a6.7 6.7 0 0 1 3.52 0c1.34-.91 1.93-.72 1.93-.72.38.96.14 1.68.07 1.86.45.49.72 1.12.72 1.89 0 2.7-1.64 3.29-3.2 3.46.25.22.48.64.48 1.3v1.92c0 .19.13.41.48.34A7 7 0 0 0 8 1z" /></svg>';
  const AVATAR_PREFIXES = ["https://avatars.githubusercontent.com/", "https://github.com/"];
  const MAX_DEVICE_POLLS = 90;

  const state = {
    connected: false,
    mode: "local",
    oauth_configured: false,
    device_flow_configured: false,
    pat_enabled: true,
    repo: "",
    scopes: [],
    user: null,
    loading: false,
    connectOpen: false,
    deviceFlow: null,
  };

  let initialized = false, demoSignedIn = false, pollTimer = null, pollCount = 0, connectError = "";

  const escHtml = (v) => String(v == null ? "" : v).replace(/[&<>"']/g, (ch) => (
    { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[ch]
  ));
  const safeAvatarUrl = (url) => {
    const s = typeof url === "string" ? url.trim() : "";
    return AVATAR_PREFIXES.some((p) => s.startsWith(p)) ? s : "";
  };
  const safeGithubUrl = (url, allowRel) => {
    const s = typeof url === "string" ? url.trim() : "";
    if (s.startsWith("https://github.com/")) return s;
    return allowRel && s.startsWith("/") && !s.startsWith("//") ? s : "";
  };
  const isDemoActive = () => Boolean(V9.Demo?.isDemo?.() || V9.state?.demoMode || (typeof window !== "undefined" && window.AGY_STATIC_SHOWCASE));
  const isLiveAuth = () => (typeof V9.isLiveAuthenticated === "function"
    ? Boolean(V9.isLiveAuthenticated())
    : Boolean(!V9.state?.demoMode && (V9.state?.unlocked || V9.state?.sessionUnlocked || V9.state?.passphrase || document.documentElement?.classList?.contains("v9-unlocked") || window.__V9_EARLY_AUTH?.unlocked)));
  const isSignedIn = () => Boolean(state.connected && state.user && state.user.login);

  function getStatus() {
    return Object.assign({}, state, {
      scopes: state.scopes.slice(),
      user: state.user ? Object.assign({}, state.user) : null,
      deviceFlow: state.deviceFlow ? Object.assign({}, state.deviceFlow) : null,
    });
  }

  function emitStatus() {
    if (typeof window !== "undefined" && typeof window.dispatchEvent === "function" && typeof CustomEvent === "function") {
      window.dispatchEvent(new CustomEvent("agy:github-status-changed", { detail: getStatus() }));
    }
  }

  async function apiRequest(url, opts) {
    const res = typeof V9.apiFetch === "function"
      ? await V9.apiFetch(url, opts)
      : await fetch(url, Object.assign({ credentials: "same-origin" }, opts));
    if (res && typeof res.json === "function" && "ok" in res) {
      const payload = await res.json().catch(() => ({}));
      if (!res.ok) {
        const err = new Error(payload?.error || payload?.detail || `Request failed (${res.status})`);
        err.status = res.status;
        err.data = payload;
        throw err;
      }
      return payload;
    }
    return res || {};
  }

  function clearDeviceFlow() {
    if (pollTimer) { clearTimeout(pollTimer); pollTimer = null; }
    pollCount = 0;
    state.deviceFlow = null;
  }

  function applyStatusPayload(data) {
    const d = data && typeof data === "object" ? data : {};
    state.connected = Boolean(d.connected);
    state.mode = typeof d.mode === "string" && d.mode ? d.mode : (state.connected ? "github" : "local");
    state.oauth_configured = Boolean(d.oauth_configured);
    state.device_flow_configured = Boolean(d.device_flow_configured);
    state.pat_enabled = d.pat_enabled !== undefined ? Boolean(d.pat_enabled) : true;
    state.repo = typeof d.repo === "string" ? d.repo : "";
    state.scopes = Array.isArray(d.scopes) ? d.scopes.map((s) => String(s)) : [];
    state.user = d.user && typeof d.user === "object" ? d.user : null;
    if (state.connected) { state.connectOpen = false; clearDeviceFlow(); }
  }

  function buildDemoPayload(signedIn) {
    const ds = typeof V9.Demo?.getGitHubStatus === "function" ? V9.Demo.getGitHubStatus() : null;
    const isConnected = ds ? Boolean(ds.connected ?? ds.authenticated ?? ds.signed_in ?? signedIn) : Boolean(signedIn);
    demoSignedIn = isConnected;
    if (!isConnected) {
      return {
        connected: false,
        mode: "demo",
        pat_enabled: ds?.pat_enabled !== undefined ? Boolean(ds.pat_enabled) : true,
        repo: typeof ds?.repo === "string" && ds.repo ? ds.repo : "octo-demo/agy-nexus-mcp",
      };
    }
    const rawUser = ds?.user && typeof ds.user === "object" ? ds.user : ds || {};
    const login = String(rawUser.login || "octo-demo");
    return {
      connected: true,
      mode: ds?.mode || "demo",
      oauth_configured: ds?.oauth_configured !== undefined ? Boolean(ds.oauth_configured) : true,
      device_flow_configured: ds?.device_flow_configured !== undefined ? Boolean(ds.device_flow_configured) : true,
      pat_enabled: ds?.pat_enabled !== undefined ? Boolean(ds.pat_enabled) : true,
      repo: typeof ds?.repo === "string" && ds.repo ? ds.repo : "octo-demo/agy-nexus-mcp",
      scopes: Array.isArray(ds?.scopes) && ds.scopes.length ? ds.scopes : ["read:user", "public_repo"],
      user: {
        login,
        name: String(rawUser.name || "Octo Demo"),
        avatar_url: String(rawUser.avatar_url || "https://avatars.githubusercontent.com/u/583231?v=4"),
        html_url: String(rawUser.html_url || `https://github.com/${encodeURIComponent(login)}`),
      },
    };
  }

  async function refreshStatus() {
    if (isDemoActive()) {
      applyStatusPayload(buildDemoPayload(demoSignedIn));
      state.loading = false; syncUI(); renderProfilePanel(); emitStatus();
      return getStatus();
    }
    if (!isLiveAuth()) {
      clearDeviceFlow(); state.connectOpen = false; connectError = "";
      applyStatusPayload({ connected: false, mode: "local", pat_enabled: true });
      state.loading = false; syncUI(); renderProfilePanel(); emitStatus();
      return getStatus();
    }
    state.loading = true;
    try {
      applyStatusPayload(await apiRequest("/web/api/github/status"));
    } catch (_err) {
      // Quietly keep current state without spamming toasts when locked or unavailable.
    } finally {
      state.loading = false; syncUI(); renderProfilePanel(); emitStatus();
    }
    return getStatus();
  }

  const BLANK_AVATAR_SRC = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNkYAAAAAYAAjCB0C8AAAAASUVORK5CYII=";

  function syncAvatarElement(imgId, avatarUrl, login, signedIn) {
    const img = document.getElementById(imgId);
    if (!img) return;
    const valid = signedIn ? safeAvatarUrl(avatarUrl) : "";
    const wrap = img.closest?.("[data-avatar-wrap], .v9-profile-avatar, .v9-drawer-avatar");
    const prevSvg = img.previousElementSibling?.tagName?.toLowerCase() === "svg" ? img.previousElementSibling : null;
    const fallbackSvg = wrap ? wrap.querySelector("svg") : prevSvg;
    const showFallback = () => {
      img.onerror = null; img.onload = null;
      img.classList.add("hidden");
      if (img.getAttribute("src") !== BLANK_AVATAR_SRC) img.src = BLANK_AVATAR_SRC;
      if (fallbackSvg) fallbackSvg.classList.remove("hidden");
    };
    if (!valid) { showFallback(); return; }
    img.alt = login ? `@${login}` : "GitHub avatar";
    img.onerror = showFallback;
    img.onload = () => { img.classList.remove("hidden"); if (fallbackSvg) fallbackSvg.classList.add("hidden"); };
    if (img.getAttribute("src") !== valid) img.src = valid;
    img.classList.remove("hidden");
    if (fallbackSvg) fallbackSvg.classList.add("hidden");
  }

  function bindHeaderButtons() {
    const signInBtn = document.getElementById("v9GhHeaderSignInBtn");
    if (signInBtn && !signInBtn.dataset.ghBound) {
      signInBtn.dataset.ghBound = "1";
      signInBtn.innerHTML = `${OCTOCAT_SVG_15}<span>Sign in with GitHub</span>`;
      signInBtn.addEventListener("click", () => openSignInPrompt());
    }
    const discBtn = document.getElementById("v9GhHeaderDisconnectBtn");
    if (discBtn && !discBtn.dataset.ghBound) {
      discBtn.dataset.ghBound = "1";
      discBtn.textContent = "Disconnect";
      discBtn.addEventListener("click", () => { disconnect(); });
    }
  }

  function syncUI() {
    const signedIn = isSignedIn();
    const login = signedIn ? String(state.user.login) : "";
    const avatarUrl = signedIn ? String(state.user.avatar_url || "") : "";
    document.documentElement.classList.toggle("v9-gh-signed-in", signedIn);

    const btn = document.getElementById("v9ProfileBtn");
    if (btn) {
      btn.classList.toggle("v9-profile-btn--signed", signedIn);
      btn.setAttribute("aria-label", signedIn ? `Profile (@${login})` : "Profile");
    }
    syncAvatarElement("v9ProfileAvatarImg", avatarUrl, login, signedIn);
    syncAvatarElement("v9DrawerAvatarImg", avatarUrl, login, signedIn);

    const handleEl = document.getElementById("v9ProfileHandle");
    if (handleEl) { handleEl.textContent = signedIn ? `@${login}` : ""; handleEl.classList.toggle("hidden", !signedIn); }

    const authEl = document.getElementById("v9ProfileAuthStatus");
    if (authEl) authEl.textContent = signedIn ? `@${login}` : "GitHub Sign-In Ready";

    const pillEl = document.getElementById("v9ProfileReadinessPill");
    if (pillEl) {
      pillEl.textContent = signedIn ? "Connected" : "Local";
      pillEl.classList.toggle("nominal", signedIn);
      pillEl.dataset.state = signedIn ? "nominal" : "local";
    }
    bindHeaderButtons();
    document.getElementById("v9GhHeaderSignInBtn")?.classList.toggle("hidden", signedIn);
    document.getElementById("v9GhHeaderDisconnectBtn")?.classList.toggle("hidden", !signedIn);
  }

  function ensureProfileCard() {
    let card = document.getElementById("v9GhProfileCard");
    if (card) return card;
    const panel = document.getElementById("v9DrawerPanelProfile");
    if (!panel) return null;
    card = document.createElement("div");
    card.id = "v9GhProfileCard";
    card.className = "v9-gh-card";
    panel.prepend(card);
    return card;
  }

  function renderDeviceFlowMarkup() {
    const df = state.deviceFlow;
    if (!df) return "";
    const verifyUrl = safeGithubUrl(df.verification_uri, false);
    const link = verifyUrl ? `<a class="v9-gh-btn v9-gh-btn--quiet" href="${escHtml(verifyUrl)}" target="_blank" rel="noopener noreferrer">Open GitHub Verification</a>` : "";
    return `<div class="v9-gh-device-box"><div class="v9-gh-device-label">Enter this code on GitHub:</div><div class="v9-gh-device-code"><code>${escHtml(df.user_code || "")}</code></div><div class="v9-gh-device-actions">${link}<button type="button" id="v9GhDeviceCancelBtn" class="v9-gh-btn v9-gh-btn--quiet">Cancel</button></div></div>`;
  }

  function renderConnectSheetMarkup() {
    const dis = state.loading ? "disabled" : "";
    const oauth = state.oauth_configured
      ? `<button type="button" id="v9GhOAuthBtn" class="v9-gh-btn v9-gh-btn--primary" ${dis}>${OCTOCAT_SVG_15}<span>Continue with GitHub</span></button>` : "";
    const device = state.device_flow_configured && !state.deviceFlow
      ? `<button type="button" id="v9GhDeviceStartBtn" class="v9-gh-btn v9-gh-btn--quiet" ${dis}>${OCTOCAT_SVG_15}<span>Sign in with GitHub Code</span></button>` : renderDeviceFlowMarkup();
    const pat = state.pat_enabled !== false
      ? `<form id="v9GhPatForm" class="v9-gh-pat-form" autocomplete="off"><input id="v9GhPatInput" class="v9-gh-pat-input" type="password" autocomplete="off" placeholder="ghp_... or github_pat_..." aria-label="GitHub Personal Access Token" ${dis}><button id="v9GhPatSubmitBtn" type="submit" class="v9-gh-btn v9-gh-btn--quiet" ${dis}>Connect</button></form>` : "";
    const demo = isDemoActive() ? `<button type="button" id="v9GhDemoPreviewBtn" class="v9-gh-btn v9-gh-btn--quiet">Preview Signed-In Demo (@octo-demo)</button>` : "";
    const err = connectError ? `<div id="v9GhConnectError" class="v9-gh-error" role="alert">${escHtml(connectError)}</div>` : "";
    return `<div id="v9GhConnectSheet" class="v9-gh-sheet${state.connectOpen ? "" : " hidden"}">${oauth}${device}${pat}${demo}${err}</div>`;
  }

  function renderSignedInCard(card) {
    const user = state.user || {}, login = String(user.login || ""), name = String(user.name || login);
    const avatarUrl = safeAvatarUrl(user.avatar_url || "");
    const profileUrl = safeGithubUrl(user.html_url || (login ? `https://github.com/${encodeURIComponent(login)}` : ""), false);
    const scopes = state.scopes.length ? `<div class="v9-gh-scopes">${state.scopes.map((s) => `<span class="v9-gh-scope-pill">${escHtml(s)}</span>`).join("")}</div>` : "";
    const avatar = avatarUrl
      ? `<img id="v9GhCardAvatarImg" class="v9-gh-avatar-lg" src="${escHtml(avatarUrl)}" alt="@${escHtml(login)}" width="36" height="36"><span class="v9-gh-avatar-lg-fallback hidden">${OCTOCAT_SVG_15}</span>`
      : `<span class="v9-gh-avatar-lg-fallback">${OCTOCAT_SVG_15}</span>`;
    const link = profileUrl ? `<a class="v9-gh-btn v9-gh-btn--quiet" href="${escHtml(profileUrl)}" target="_blank" rel="noopener noreferrer">View Profile</a>` : "";
    card.innerHTML = `<div class="v9-gh-profile-row"><div class="v9-gh-avatar-wrap">${avatar}</div><div class="v9-gh-profile-meta"><div class="v9-gh-display-name">${escHtml(name)}</div><div class="v9-gh-login">@${escHtml(login)}</div></div></div>${scopes}<div class="v9-gh-card-actions">${link}<button type="button" id="v9GhProfileDisconnectBtn" class="v9-gh-btn v9-gh-btn--quiet" ${state.loading ? "disabled" : ""}>Disconnect</button></div>`;
    const img = card.querySelector("#v9GhCardAvatarImg"), fb = card.querySelector(".v9-gh-avatar-lg-fallback");
    if (img && fb) img.onerror = () => { img.classList.add("hidden"); img.removeAttribute("src"); fb.classList.remove("hidden"); };
    card.querySelector("#v9GhProfileDisconnectBtn")?.addEventListener("click", () => { disconnect(); });
  }

  function renderSignedOutCard(card) {
    card.innerHTML = `<div class="v9-gh-signed-out-head"><button type="button" id="v9GhProfileSignInBtn" class="v9-gh-btn v9-gh-btn--signin" aria-expanded="${String(Boolean(state.connectOpen))}">${OCTOCAT_SVG_15}<span>Sign in with GitHub</span></button></div>${renderConnectSheetMarkup()}`;
    card.querySelector("#v9GhProfileSignInBtn")?.addEventListener("click", () => { state.connectOpen = !state.connectOpen; connectError = ""; renderProfilePanel(); });
    card.querySelector("#v9GhOAuthBtn")?.addEventListener("click", () => { startOAuthPopup(); });
    card.querySelector("#v9GhDeviceStartBtn")?.addEventListener("click", () => { startDeviceFlow(); });
    card.querySelector("#v9GhDeviceCancelBtn")?.addEventListener("click", () => { clearDeviceFlow(); connectError = ""; renderProfilePanel(); });
    card.querySelector("#v9GhPatForm")?.addEventListener("submit", (e) => { e.preventDefault(); submitPatConnect(card.querySelector("#v9GhPatInput")); });
    card.querySelector("#v9GhDemoPreviewBtn")?.addEventListener("click", () => {
      demoSignedIn = true;
      V9.Demo?.toggleGitHubDemoSignIn?.(demoSignedIn);
      connectError = ""; state.connectOpen = false; refreshStatus();
    });
  }

  function renderProfilePanel() {
    const card = ensureProfileCard();
    if (!card) return;
    if (isSignedIn()) renderSignedInCard(card);
    else renderSignedOutCard(card);
  }

  async function startOAuthPopup() {
    connectError = ""; state.loading = true; renderProfilePanel();
    try {
      const data = await apiRequest("/web/api/github/login?format=json");
      if (data?.error) throw new Error(data.error);
      const url = safeGithubUrl(data?.url || data?.authorize_url || data?.auth_url || "", true);
      if (!url) throw new Error("Invalid OAuth authorization URL.");
      const popup = window.open(url, "agy_github_oauth", "width=620,height=720");
      if (!popup) throw new Error("Popup blocked. Allow popups or connect with a token.");
    } catch (err) {
      connectError = err?.message || "Unable to start GitHub sign-in.";
    } finally {
      state.loading = false; renderProfilePanel();
    }
  }

  function scheduleDevicePoll(delayMs) {
    if (pollTimer) clearTimeout(pollTimer);
    if (!state.deviceFlow || isSignedIn()) return;
    pollTimer = setTimeout(() => { pollDeviceFlow(); }, Math.max(5000, delayMs));
  }

  async function startDeviceFlow() {
    clearDeviceFlow(); connectError = ""; state.loading = true; renderProfilePanel();
    try {
      const data = await apiRequest("/web/api/github/device/start", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" });
      if (data?.error) throw new Error(data.error);
      const expiresIn = Math.max(60, Number(data?.expires_in || 900)), interval = Math.max(5, Number(data?.interval || 5));
      state.deviceFlow = {
        device_code: String(data?.device_code || ""), user_code: String(data?.user_code || ""),
        verification_uri: String(data?.verification_uri || ""), interval, expiresAt: Date.now() + expiresIn * 1000,
      };
      scheduleDevicePoll(interval * 1000);
    } catch (err) {
      connectError = err?.message || "Unable to start GitHub device code flow.";
    } finally {
      state.loading = false; renderProfilePanel();
    }
  }

  async function pollDeviceFlow() {
    const df = state.deviceFlow;
    if (!df || isSignedIn()) return;
    if (Date.now() >= df.expiresAt || pollCount >= MAX_DEVICE_POLLS) {
      clearDeviceFlow(); connectError = "GitHub verification code expired. Start again."; renderProfilePanel();
      return;
    }
    pollCount += 1;
    try {
      const data = await apiRequest("/web/api/github/device/poll", {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ device_code: df.device_code }),
      });
      const st = String(data?.status || data?.error || "").toLowerCase();
      if (data?.connected || st === "connected") { clearDeviceFlow(); state.connectOpen = false; await refreshStatus(); return; }
      if (st === "slow_down") df.interval = Math.min(30, (df.interval || 5) + 5);
      if (st === "expired_token" || st === "access_denied") {
        clearDeviceFlow(); connectError = "GitHub sign-in was cancelled or expired."; renderProfilePanel();
        return;
      }
      scheduleDevicePoll((df.interval || 5) * 1000);
    } catch (err) {
      if (err?.status === 400 || err?.status === 401 || err?.status === 403) {
        clearDeviceFlow(); connectError = err?.message || "GitHub sign-in was cancelled or expired."; renderProfilePanel();
        return;
      }
      scheduleDevicePoll((df.interval || 5) * 1000);
    }
  }

  async function submitPatConnect(inputEl) {
    const token = String(inputEl?.value || "").trim();
    if (inputEl) inputEl.value = "";
    if (!token) { connectError = "Enter a GitHub token to connect."; renderProfilePanel(); return; }
    connectError = ""; state.loading = true; renderProfilePanel();
    try {
      const data = await apiRequest("/web/api/github/connect", {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ token }),
      });
      if (data?.error) throw new Error(data.error);
      if (data && data.connected) { applyStatusPayload(data); state.connectOpen = false; syncUI(); emitStatus(); }
      else await refreshStatus();
    } catch (err) {
      connectError = err?.message || "GitHub token connection failed.";
    } finally {
      state.loading = false; renderProfilePanel();
    }
  }

  async function disconnect() {
    clearDeviceFlow(); connectError = "";
    if (isDemoActive()) {
      demoSignedIn = false;
      V9.Demo?.toggleGitHubDemoSignIn?.(false);
      state.connectOpen = false;
      return refreshStatus();
    }
    state.loading = true; renderProfilePanel();
    try {
      const data = await apiRequest("/web/api/github/disconnect", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" });
      if (data?.error) throw new Error(data.error);
      applyStatusPayload({ connected: false, mode: "local", oauth_configured: state.oauth_configured, device_flow_configured: state.device_flow_configured, pat_enabled: state.pat_enabled });
    } catch (err) {
      connectError = err?.message || "Unable to disconnect GitHub.";
    } finally {
      state.loading = false; syncUI(); renderProfilePanel(); emitStatus();
    }
    return getStatus();
  }

  function openSignInPrompt() {
    connectError = "";
    if (!isSignedIn()) state.connectOpen = true;
    if (typeof V9.ProfileDrawer?.open === "function") V9.ProfileDrawer.open("profile");
    renderProfilePanel();
  }

  function onWindowMessage(e) {
    if (e.origin !== window.location.origin || e.data?.type !== "agy:github-auth") return;
    const msgErr = e.data?.status?.error || e.data?.error;
    if (e.data?.ok === false || msgErr) { connectError = String(msgErr || "GitHub authorization failed."); renderProfilePanel(); return; }
    state.connectOpen = false; connectError = "";
    refreshStatus();
  }

  function reset() {
    clearDeviceFlow();
    state.connected = false; state.user = null; state.scopes = []; state.connectOpen = false;
    state.mode = "local"; state.loading = false; demoSignedIn = false; connectError = "";
    syncUI(); renderProfilePanel(); emitStatus();
  }

  function init() {
    if (initialized) { syncUI(); renderProfilePanel(); return; }
    initialized = true;
    if (typeof window !== "undefined" && typeof window.addEventListener === "function") {
      window.addEventListener("message", onWindowMessage);
    }
    syncUI();
    renderProfilePanel();
    refreshStatus();
  }

  V9.GitHubAuth = { init, reset, refreshStatus, syncUI, renderProfilePanel, openSignInPrompt, disconnect, getStatus, octocatSvg: () => OCTOCAT_SVG_15 };
})();
