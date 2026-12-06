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

  const lsGet = (k) => { try { return localStorage.getItem(k); } catch (_e) { return null; } };
  const lsSet = (k, v) => { try { localStorage.setItem(k, String(v)); } catch (_e) {} };
  const lsDel = (k) => { try { localStorage.removeItem(k); } catch (_e) {} };

  const isStaticShowcase = () => (
    typeof V9.isStaticShowcase === "function"
      ? V9.isStaticShowcase()
      : Boolean(win.AGY_STATIC_SHOWCASE) || Boolean(win.location && String(win.location.hostname || "").endsWith(".github.io"))
  );

  function normalizeSurfaceView(rawView, rawHash, rawSess) {
    const h = String(rawHash || "").trim().toLowerCase();
    const v = String(rawView || "").trim().toLowerCase();
    if (h === "#workspace" || h === "#workspaces" || h === "#notes" || h === `#${LEGACY_WS_TOKEN}`) {
      return "workspace";
    }
    if (v === "workspace" || v === "workspaces" || v === "notes" || v === LEGACY_WS_TOKEN) {
      return "workspace";
    }
    if (rawSess) return "workspace";
    return "analytics";
  }

  function normalizeWsSubView(rawSub, rawView, rawHash) {
    const h = String(rawHash || "").trim().toLowerCase();
    const v = String(rawView || "").trim().toLowerCase();
    const s = String(rawSub || "").trim().toLowerCase();
    if (h === "#notes" || v === "notes" || s === "notes") return "notes";
    return "docs";
  }

  function ensureDefaults() {
    lsDel("nexus_passphrase");
    try { sessionStorage.removeItem("nexus_passphrase"); } catch (_e) {}
    const rawBoot = (win && win.__AGY_BOOT_AUTH) || (global && global.__AGY_BOOT_AUTH);
    const bootAuth = rawBoot && typeof rawBoot === "object" ? rawBoot : (state.authBoot || {});
    const defaults = {
      surfaceView: "analytics",
      wsSubView: "docs",
      wsMode: "split",
      docMode: "rendered",
      railOpen: false,
      railPinned: lsGet("nexus_v9_rail_pinned") === "1",
      wsTree: null,
      wsTreePending: null,
      selectedSession: null,
      selectedProjectId: "",
      bucket: null,
      currentDocPath: "",
      comparePair: null,
      pendingArtifact: "",
      notesData: null,
      notesFilter: "all",
      notesSelectedId: "",
      demoMode: false,
      passphrase: "",
      authBoot: bootAuth,
      sessionUnlocked: Boolean(bootAuth.unlocked || bootAuth.session_unlocked || win.__V9_EARLY_AUTH?.unlocked),
      hasPasskeys: Boolean(bootAuth.has_passkeys),
      authMethod: "",
      releaseMeta: null,
      releaseInfo: null,
      updateOptOut: null,
      projectCaptureCounts: {},
    };
    Object.keys(defaults).forEach((k) => {
      if (state[k] === undefined) state[k] = defaults[k];
    });
    if (!(state.openProjects instanceof Set)) state.openProjects = new Set();
    if (!(state.showAllSessionsForProject instanceof Set)) state.showAllSessionsForProject = new Set();
    if (!(state.projectCapturesLoaded instanceof Set)) state.projectCapturesLoaded = new Set();
    if (!(state.projectCapturesPending instanceof Set)) state.projectCapturesPending = new Set();
  }

  function readInitialUrlState(searchStr, hashStr) {
    const loc = win.location || {};
    const useLiveSearch = searchStr === undefined;
    const rawSearch = useLiveSearch ? String(loc.search || "") : String(searchStr || "");
    const rawHash = hashStr !== undefined ? String(hashStr || "") : String(loc.hash || "");
    const params = new URLSearchParams(rawSearch);
    const urlPass = params.get("pass") || "";
    if (useLiveSearch && urlPass && win.history && typeof win.history.replaceState === "function") {
      params.delete("pass");
      const qs = params.toString();
      win.history.replaceState(null, "", `${loc.pathname || ""}${qs ? `?${qs}` : ""}${rawHash}`);
    }
    const urlDemo = params.get("demo") === "1";
    const rawSess = (params.get("session") || "").trim();
    const sess = /^[a-zA-Z0-9_-]{1,64}$/.test(rawSess) ? rawSess : "";
    const rawProj = (params.get("project") || "").trim();
    const proj = /^[a-zA-Z0-9._-]{1,96}$/.test(rawProj) ? rawProj : "";
    const anchorDate = (params.get("anchor_date") || "").trim();
    const rawView = params.get("view") || "";
    const rawSub = params.get("sub") || params.get("tab") || "";

    const surfaceView = normalizeSurfaceView(rawView, rawHash, sess);
    const wsSubView = surfaceView === "workspace" ? normalizeWsSubView(rawSub, rawView, rawHash) : "docs";
    state.surfaceView = surfaceView;
    state.wsSubView = wsSubView;
    if (sess) state.selectedSession = sess;
    if (proj) {
      state.soloProject = proj;
      if (!state.selectedProjectId) state.selectedProjectId = proj;
    }
    if (anchorDate) state.anchorDate = anchorDate;
    state.demoMode = isStaticShowcase() || urlDemo || (!urlPass && lsGet("nexus_demo_mode") === "1");

    return {
      surfaceView: state.surfaceView,
      wsSubView: state.wsSubView,
      selectedSession: state.selectedSession,
      selectedProjectId: state.selectedProjectId,
      soloProject: state.soloProject || "",
      anchorDate: state.anchorDate || "",
      demoMode: state.demoMode,
    };
  }

  function syncUrlState() {
    if (!win.history || typeof win.history.replaceState !== "function") return;
    const loc = win.location || {};
    const params = new URLSearchParams(String(loc.search || ""));
    if (state.demoMode && !isStaticShowcase()) params.set("demo", "1");
    else params.delete("demo");
    if (state.soloProject) params.set("project", state.soloProject);
    else params.delete("project");
    if (state.anchorDate) params.set("anchor_date", state.anchorDate);
    else params.delete("anchor_date");
    state.surfaceView = state.surfaceView === "workspace" ? "workspace" : "analytics";
    if (state.surfaceView === "workspace" && state.selectedSession) params.set("session", state.selectedSession);
    else if (state.surfaceView !== "workspace") params.delete("session");
    const qs = params.toString();
    const hash = state.surfaceView === "workspace"
      ? (state.wsSubView === "notes" ? "#notes" : "#workspace")
      : "#analytics";
    win.history.replaceState(null, "", `${loc.pathname || ""}${qs ? `?${qs}` : ""}${hash}`);
  }

  function setSurfaceView(target, subView) {
    const nextView = normalizeSurfaceView(target, "", "");
    state.surfaceView = nextView;
    if (nextView === "workspace" && subView !== undefined) {
      state.wsSubView = normalizeWsSubView(subView, target, "");
    }
    return state.surfaceView;
  }

  function setWsSubView(subView) {
    state.wsSubView = normalizeWsSubView(subView, "", "");
    return state.wsSubView;
  }

  function setWsMode(mode) {
    state.wsMode = VALID_WS_MODES.has(mode) ? mode : "split";
    return state.wsMode;
  }

  function setDocMode(mode) {
    state.docMode = VALID_DOC_MODES.has(mode) ? mode : "rendered";
    return state.docMode;
  }

  function setNotesFilter(filter) {
    const f = String(filter || "").trim().toLowerCase();
    state.notesFilter = VALID_NOTES_FILTERS.has(f) ? f : "all";
    return state.notesFilter;
  }

  function setNotesSelectedId(id) {
    state.notesSelectedId = String(id || "");
    return state.notesSelectedId;
  }

  function setRailPinned(pinned) {
    state.railPinned = Boolean(pinned);
    lsSet("nexus_v9_rail_pinned", state.railPinned ? "1" : "0");
    return state.railPinned;
  }

  function resetWorkspaceState() {
    state.wsTree = null;
    state.wsTreePending = null;
    state.selectedSession = null;
    state.selectedProjectId = "";
    state.bucket = null;
    state.currentDocPath = "";
    state.comparePair = null;
    state.pendingArtifact = "";
    state.notesData = null;
    state.notesFilter = "all";
    state.notesSelectedId = "";
    state.projectCaptureCounts = {};
    ["openProjects", "showAllSessionsForProject", "projectCapturesLoaded", "projectCapturesPending"].forEach((k) => {
      if (state[k] instanceof Set) state[k].clear();
    });
  }

  const isLiveAuthenticated = () => Boolean(!state.demoMode && (state.sessionUnlocked || state.passphrase));

  ensureDefaults();
  readInitialUrlState();

  const WorkspacesState = {
    normalizeSurfaceView,
    normalizeWsSubView,
    readInitialUrlState,
    syncUrlState,
    setSurfaceView,
    setWsSubView,
    setWsMode,
    setDocMode,
    setNotesFilter,
    setNotesSelectedId,
    setRailPinned,
    resetWorkspaceState,
    isLiveAuthenticated,
  };

  Object.assign(V9, {
    WorkspacesState,
    readInitialUrlState,
    syncUrlState,
    isLiveAuthenticated,
  });
})(typeof globalThis !== "undefined" ? globalThis : (typeof window !== "undefined" ? window : {}));
