/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 — Workspaces, Notes, Auth State & URL Surface Sync */
((global) => {
  const win = global.window || global;
  const V9 = (win.AgyV9 = win.AgyV9 || win.V9 || {});
  if (!win.V9) win.V9 = V9;
  const state = (V9.state = V9.state || {});

  const LEGACY_WS_TOKEN = "re" + "lay";
  const VALID_WS_MODES = new Set(["split", "doc", "gallery"]);
  const VALID_DOC_MODES = new Set(["rendered", "raw"]);
  const VALID_NOTES_FILTERS = new Set(["all", "unread", "pinned", "decision", "handoff"]);
  let legacyHashState = null;

  const lsGet = (k) => { try { return localStorage.getItem(k); } catch (_e) { return null; } };
  const lsSet = (k, v) => { try { localStorage.setItem(k, String(v)); } catch (_e) {} };
  const lsDel = (k) => { try { localStorage.removeItem(k); } catch (_e) {} };

  const isStaticShowcase = () => (
    typeof V9.isStaticShowcase === "function"
      ? V9.isStaticShowcase()
      : Boolean(win.AGY_STATIC_SHOWCASE) || Boolean(win.location && String(win.location.hostname || "").endsWith(".github.io"))
  );

  function mapCockpitToken(raw) {
    const v = String(raw || "").trim().toLowerCase().replace(/^#/, "");
    if (!v) return "";
    if (v === "pools" || v === "pools_billing" || v === "pools-billing" || v === "billing-metrics" || v === "billing_metrics" || v === "billing") return "billing";
    if (v === "workspaces" || v === "workspace" || v === "files" || v === "captures" || v === "docs") return "docs";
    if (v === "notes" || v === LEGACY_WS_TOKEN || v === "relays") return "relays";
    if (v === "handoffs" || v === "handoff") return "handoffs";
    if (v === "git" || v === "git-cockpit" || v === "git_cockpit" || v === "branches") return "git";
    return v === "analytics" ? "analytics" : "";
  }

  function normalizeCockpitView(rawView, rawHash, _hasProject, rawSess) {
    return mapCockpitToken(rawView) || mapCockpitToken(rawHash) || (rawSess ? "docs" : "analytics");
  }

  function normalizeSurfaceView(rawView, rawHash, rawSess) {
    const h = String(rawHash || "").trim().toLowerCase();
    const v = String(rawView || "").trim().toLowerCase();
    if (h === "#workspace" || h === "#workspaces" || h === "#notes" || h === "#docs" || h === "#relays" || h === `#${LEGACY_WS_TOKEN}`) {
      return "workspace";
    }
    if (v === "workspace" || v === "workspaces" || v === "notes" || v === "docs" || v === "relays" || v === LEGACY_WS_TOKEN) {
      return "workspace";
    }
    if (mapCockpitToken(v) === "billing" || mapCockpitToken(h) === "billing") return "billing";
    if (mapCockpitToken(v) === "git" || mapCockpitToken(h) === "git") return "analytics";
    return rawSess ? "workspace" : "analytics";
  }

  function normalizeWsSubView(rawSub, rawView, rawHash) {
    const h = String(rawHash || "").trim().toLowerCase();
    const v = String(rawView || "").trim().toLowerCase();
    const s = String(rawSub || "").trim().toLowerCase();
    if (h === "#notes" || h === "#relays" || v === "notes" || v === "relays" || s === "notes" || s === "relays") return "notes";
    return "docs";
  }

  function ensureDefaults() {
    lsDel("nexus_passphrase");
    try { sessionStorage.removeItem("nexus_passphrase"); } catch (_e) {}
    const rawBoot = (win && win.__AGY_BOOT_AUTH) || (global && global.__AGY_BOOT_AUTH);
    const bootAuth = rawBoot && typeof rawBoot === "object" ? rawBoot : (state.authBoot || {});
    const defaults = {
      surfaceView: "analytics", cockpitView: "analytics", wsSubView: "docs", wsMode: "split", docMode: "rendered",
      railOpen: false, railPinned: lsGet("nexus_v9_rail_pinned") === "1", wsTree: null, wsTreePending: null,
      selectedSession: null, selectedProjectId: "", bucket: null, currentDocPath: "", comparePair: null,
      pendingArtifact: "", notesData: null, notesFilter: "all", notesSelectedId: "", demoMode: false,
      passphrase: "", authBoot: bootAuth,
      sessionUnlocked: Boolean(bootAuth.unlocked || bootAuth.session_unlocked || win.__V9_EARLY_AUTH?.unlocked),
      hasPasskeys: Boolean(bootAuth.has_passkeys), authMethod: "",
      releaseMeta: null, releaseInfo: null, updateOptOut: null, projectCaptureCounts: {},
    };
    Object.keys(defaults).forEach((k) => { if (state[k] === undefined) state[k] = defaults[k]; });
    ["openProjects", "showAllSessionsForProject", "projectCapturesLoaded", "projectCapturesPending"].forEach((k) => {
      if (!(state[k] instanceof Set)) state[k] = new Set();
    });
  }

  function readInitialUrlState(searchStr, hashStr) {
    const loc = win.location || {}, useLiveSearch = searchStr === undefined;
    const rawSearch = useLiveSearch ? String(loc.search || "") : String(searchStr || "");
    const rawHash = hashStr !== undefined ? String(hashStr || "") : String(loc.hash || "");
    const params = new URLSearchParams(rawSearch), urlPass = params.get("pass") || "";
    if (useLiveSearch && urlPass && win.history && typeof win.history.replaceState === "function") {
      params.delete("pass");
      const qs = params.toString();
      win.history.replaceState(null, "", `${loc.pathname || ""}${qs ? `?${qs}` : ""}${rawHash}`);
    }
    const urlDemo = params.get("demo") === "1", rawSess = (params.get("session") || "").trim();
    const sess = /^[a-zA-Z0-9_-]{1,64}$/.test(rawSess) ? rawSess : "";
    const rawProj = (params.get("project") || "").trim();
    const proj = /^[a-zA-Z0-9._-]{1,96}$/.test(rawProj) ? rawProj : "";
    const anchorDate = (params.get("anchor_date") || "").trim();
    const rawView = params.get("view") || "", rawSub = params.get("sub") || params.get("tab") || "";
    const surfaceView = normalizeSurfaceView(rawView, rawHash, sess);
    const wsSubView = surfaceView === "workspace" ? normalizeWsSubView(rawSub, rawView, rawHash) : "docs";
    const cockpitView = normalizeCockpitView(rawView, rawHash, Boolean(proj), sess);
    legacyHashState = (!String(rawView).trim() && String(rawHash).trim().toLowerCase() === "#notes")
      ? { hash: "#notes", cockpit: cockpitView, surface: surfaceView, sub: wsSubView } : null;
    state.surfaceView = surfaceView;
    state.wsSubView = wsSubView;
    state.cockpitView = cockpitView;
    if (sess) state.selectedSession = sess;
    if (proj) {
      state.soloProject = proj;
      if (!state.selectedProjectId) state.selectedProjectId = proj;
    }
    if (anchorDate) state.anchorDate = anchorDate;
    state.demoMode = isStaticShowcase() || urlDemo || (!urlPass && lsGet("nexus_demo_mode") === "1");
    return {
      surfaceView: state.surfaceView, cockpitView: state.cockpitView, wsSubView: state.wsSubView,
      selectedSession: state.selectedSession, selectedProjectId: state.selectedProjectId,
      soloProject: state.soloProject || "", anchorDate: state.anchorDate || "", demoMode: state.demoMode,
    };
  }

  const VALID_RES = new Set(["6h", "12h", "1d", "2d", "1w", "2w", "1mo"]);
  function syncUrlState(extra) {
    if (!win.history || typeof win.history.replaceState !== "function") return;
    const loc = win.location || {}, params = new URLSearchParams(String(loc.search || ""));
    if (state.demoMode && !isStaticShowcase()) params.set("demo", "1");
    else params.delete("demo");
    const hasProject = Boolean(String(state.soloProject || "").trim());
    if (hasProject) params.set("project", state.soloProject);
    else params.delete("project");
    if (state.anchorDate) params.set("anchor_date", state.anchorDate);
    else params.delete("anchor_date");
    const rawRes = extra && extra.res !== undefined ? extra.res : (state.preferredResolution !== undefined ? state.preferredResolution : state.resolution);
    const normRes = String(rawRes || "").trim().toLowerCase();
    if (VALID_RES.has(normRes)) params.set("res", normRes);
    else params.delete("res");
    params.delete("resolution");
    const cv = state.cockpitView ? normalizeCockpitView(state.cockpitView, "", hasProject, "") : "";
    if (cv) {
      state.cockpitView = cv;
      state.surfaceView = cv === "billing" ? "billing" : ((cv === "docs" || cv === "relays") ? "workspace" : "analytics");
    } else {
      state.surfaceView = state.surfaceView === "workspace" ? "workspace" : (state.surfaceView === "billing" ? "billing" : "analytics");
    }
    const keepSession = cv
      ? Boolean(cv === "docs" || (hasProject && cv === "analytics" && state.selectedSession))
      : state.surfaceView === "workspace";
    if (keepSession && state.selectedSession) params.set("session", state.selectedSession);
    else params.delete("session");
    const qs = params.toString();
    const keepLegacy = Boolean(
      legacyHashState && state.cockpitView === legacyHashState.cockpit
      && state.surfaceView === legacyHashState.surface && state.wsSubView === legacyHashState.sub
    );
    const hash = keepLegacy
      ? legacyHashState.hash
      : (cv ? `#${cv}` : (state.surfaceView === "workspace" ? (state.wsSubView === "notes" ? "#notes" : "#workspace") : (state.surfaceView === "billing" ? "#billing" : "#analytics")));
    win.history.replaceState(null, "", `${loc.pathname || ""}${qs ? `?${qs}` : ""}${hash}`);
  }

  function setCockpitView(view) {
    const next = normalizeCockpitView(view, "", Boolean(String(state.soloProject || "").trim()), "");
    legacyHashState = null;
    state.cockpitView = next;
    state.surfaceView = next === "billing" ? "billing" : ((next === "docs" || next === "relays") ? "workspace" : "analytics");
    state.wsSubView = next === "relays" ? "notes" : "docs";
    return next;
  }

  function setSurfaceView(target, subView) {
    const nextView = normalizeSurfaceView(target, "", "");
    legacyHashState = null;
    state.cockpitView = null;
    state.surfaceView = nextView;
    if (nextView === "workspace" && subView !== undefined) state.wsSubView = normalizeWsSubView(subView, target, "");
    return state.surfaceView;
  }

  function setWsSubView(subView) {
    legacyHashState = null;
    state.cockpitView = null;
    state.wsSubView = normalizeWsSubView(subView, "", "");
    return state.wsSubView;
  }

  function setWsMode(mode) { state.wsMode = VALID_WS_MODES.has(mode) ? mode : "split"; return state.wsMode; }
  function setDocMode(mode) { state.docMode = VALID_DOC_MODES.has(mode) ? mode : "rendered"; return state.docMode; }
  function setNotesFilter(filter) {
    const f = String(filter || "").trim().toLowerCase();
    state.notesFilter = VALID_NOTES_FILTERS.has(f) ? f : "all";
    return state.notesFilter;
  }
  function setNotesSelectedId(id) { state.notesSelectedId = String(id || ""); return state.notesSelectedId; }
  function setRailPinned(pinned) { state.railPinned = Boolean(pinned); lsSet("nexus_v9_rail_pinned", state.railPinned ? "1" : "0"); return state.railPinned; }

  function resetWorkspaceState() {
    state.wsTree = null; state.wsTreePending = null; state.selectedSession = null; state.selectedProjectId = "";
    state.bucket = null; state.currentDocPath = ""; state.comparePair = null; state.pendingArtifact = "";
    state.notesData = null; state.notesFilter = "all"; state.notesSelectedId = ""; state.projectCaptureCounts = {};
    ["openProjects", "showAllSessionsForProject", "projectCapturesLoaded", "projectCapturesPending"].forEach((k) => {
      if (state[k] instanceof Set) state[k].clear();
    });
  }

  const isLiveAuthenticated = () => Boolean(!state.demoMode && (state.sessionUnlocked || state.passphrase));
  ensureDefaults();
  readInitialUrlState();

  const WorkspacesState = {
    normalizeCockpitView, normalizeSurfaceView, normalizeWsSubView, readInitialUrlState, syncUrlState,
    setCockpitView, setSurfaceView, setWsSubView, setWsMode, setDocMode, setNotesFilter, setNotesSelectedId,
    setRailPinned, resetWorkspaceState, isLiveAuthenticated,
  };
  Object.assign(V9, { WorkspacesState, readInitialUrlState, syncUrlState, isLiveAuthenticated });
})(typeof globalThis !== "undefined" ? globalThis : (typeof window !== "undefined" ? window : {}));
