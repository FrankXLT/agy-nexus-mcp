/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 -- App Bootstrap, Unified Scope Cockpit Controller, Lazy Loading & Deep Links */
(() => {
  const V9 = (window.AgyV9 = window.AgyV9 || window.V9 || {}), st = V9.state;
  if (!window.V9) window.V9 = V9;
  V9.isLiveAuthenticated = V9.isLiveAuthenticated || (() => Boolean(!st.demoMode && (st.sessionUnlocked || st.passphrase)));
  if (window.V9 && window.V9 !== V9) window.V9.isLiveAuthenticated = V9.isLiveAuthenticated;
  const isLiveAuth = () => V9.isLiveAuthenticated(), isUnlocked = () => Boolean(st.passphrase || st.sessionUnlocked || st.demoMode);
  const getPasskeys = () => V9.Passkeys || window.V9?.Passkeys, getAuthBoot = () => V9.AuthBoot || window.V9?.AuthBoot || (typeof window !== "undefined" ? window.V9AuthBoot : null);
  const clearLegacyPassphrase = () => { try { localStorage.removeItem("nexus_passphrase"); sessionStorage.removeItem("nexus_passphrase"); } catch (_e) {} };
  const storePassphrase = clearLegacyPassphrase, LEGACY_NOTES_TOKEN = "re" + "lay";
  const BADGE_IDS = ["v9BadgeHandoffs", "v9BnavBadgeHandoffs", "v9BadgeRelays", "v9BnavBadgeRelays", "v9BadgeDocs", "v9BnavBadgeDocs", "v9BadgeGit", "v9BnavBadgeGit"];
  const VIEW_SECTIONS = [["analytics", "v9AnalyticsView"], ["billing", "v9BillingView"], ["handoffs", "v9HandoffsView"], ["relays", "v9RelaysView"], ["docs", "v9DocsView"], ["git", "v9GitView"]];
  const resetScrollTop = () => { window.scrollTo?.(0, 0); if (document.documentElement) document.documentElement.scrollTop = 0; };
  let statsSeq = 0, bootRetryCount = 0, wsTreeSeq = 0, notesSeq = 0, bootFetched = false, gitReposBootPrefetched = false, lastPacerPeriodSig = "", lastMobileHeat = window.innerWidth <= 639, loadedBundlePid = "__init__", lastScopePid = "", activeRenderedView = "", visualDirty = false, lastHeatHostW = 0, lastHeatVw = 0, viewportCoord = null;
  const VIEW_ALIASES = { workspace: "docs", workspaces: "docs", files: "docs", captures: "docs", notes: "relays", [LEGACY_NOTES_TOKEN]: "relays", relay: "relays", pools: "billing", pools_billing: "billing", "pools-billing": "billing", "billing-metrics": "billing", billing_metrics: "billing", handoff: "handoffs", "git-cockpit": "git", git_cockpit: "git", branches: "git" };
  function normalizeView(raw, hasProject) {
    const scoped = hasProject !== undefined ? Boolean(hasProject) : Boolean(String(st.soloProject || "").trim());
    if (typeof V9.CockpitNav?.normalizeCockpitView === "function") return V9.CockpitNav.normalizeCockpitView(raw, scoped);
    const v0 = String(raw || "").trim().toLowerCase().replace(/^#/, ""), v = VIEW_ALIASES[v0] || v0;
    return ["analytics", "billing", "handoffs", "relays", "docs", "git"].includes(v) ? v : "analytics";
  }
  function applyViewState(view) {
    st.cockpitView = view; if (view === "analytics" && st.metric === "cost") st.metric = "steps";
    if (view === "docs" || view === "relays") { st.surfaceView = "workspace"; st.wsSubView = view === "relays" ? "notes" : "docs"; }
    else { st.surfaceView = view === "billing" ? "billing" : "analytics"; st.wsSubView = "docs"; }
    return view;
  }
  function syncCockpitChrome(opts) { const res = V9.CockpitNav?.syncChrome?.(opts); BADGE_IDS.forEach((id) => { const el = document.getElementById(id); if (el) el.setAttribute("data-count", String(Math.max(0, Number(el.textContent || 0)))); }); return res; }
  function setUpdatingHint(active) { const el = document.getElementById("v9UpdatingHint"); if (!el) return; el.classList.toggle("hidden", !active); el.setAttribute("aria-busy", String(Boolean(active))); if (active && !el.textContent.trim()) el.textContent = "Updating..."; }
  function getUnlockButtons(form) {
    const btns = ["v9UnlockBtn", "v9UnlockSubmitBtn"].map((id) => document.getElementById(id)).filter(Boolean);
    const fb = !btns.length ? (form || document.getElementById("v9UnlockForm"))?.querySelector?.('button[type="submit"]') : null;
    return btns.length ? btns : (fb ? [fb] : []);
  }
  const resetUnlockBtn = () => getUnlockButtons().forEach((b) => { b.disabled = false; b.removeAttribute?.("aria-busy"); b.textContent = "Sign in with Password"; });
  function updateVisibility() {
    const unlocked = isUnlocked(), isStatic = Boolean(window.AGY_STATIC_SHOWCASE) || window.location.hostname.endsWith(".github.io");
    const view = applyViewState(normalizeView(st.cockpitView || (st.surfaceView === "workspace" ? (st.wsSubView === "notes" ? "relays" : "docs") : st.surfaceView), Boolean(st.soloProject)));
    const authOverlay = document.getElementById("v9AuthOverlay");
    if (authOverlay) { if (unlocked) authOverlay.setAttribute?.("aria-hidden", "true"); else authOverlay.removeAttribute?.("aria-hidden"); }
    [["v9AuthOverlay", unlocked], ["v9AppShell", !unlocked], ["v9ProjectPickerBtn", !unlocked], ["v9LaunchCardBtn", !unlocked], ["v9Row2Bar", !unlocked], ["v9MobileBottomNav", !unlocked], ["v9NoticeWrap", !unlocked], ["v9LockBtn", !unlocked || isStatic], ...VIEW_SECTIONS.map(([key, id]) => [id, !(unlocked && view === key)])].forEach(([id, hide]) => document.getElementById(id)?.classList.toggle("hidden", hide));
    if (!unlocked) ["v9ClearProjectBtn", "v9PoolJumpBtn", "v9OpenUploadBtn", "v9Row2RepoLink"].forEach((id) => document.getElementById(id)?.classList.add("hidden"));
    else { V9.CatalogBanner?.refreshUi?.(); syncCockpitChrome({ view }); viewportCoord?.observeTargets?.(); if (V9.PoolPopover?.syncPill) V9.PoolPopover.syncPill(st.bundle, st.bootDoc, { unlocked }); else document.getElementById("v9PoolJumpBtn")?.classList.remove("hidden"); }
  }
  function lockAndReset(reasonMsg) {
    statsSeq += 1; getAuthBoot()?.clearBootRetry?.(); bootRetryCount = 0; ++wsTreeSeq; ++notesSeq; bootFetched = false; gitReposBootPrefetched = false; lastPacerPeriodSig = ""; loadedBundlePid = "__init__"; lastScopePid = ""; activeRenderedView = ""; visualDirty = false; setUpdatingHint(false);
    window.V9AuthBoot?.clearWarmStats?.(); V9.CockpitNav?.clearProjNameCache?.();
    if (typeof window !== "undefined") window.__V9_EARLY_AUTH = null;
    clearLegacyPassphrase(); try { localStorage.removeItem("nexus_demo_mode"); } catch (_e) {}
    st.passphrase = ""; st.sessionUnlocked = false; st.authMethod = ""; st.demoMode = false; st.bundle = null; st.baseBundle = null; st.baseKey = ""; st.statsParams = null; st.bootDoc = null; st.pacerData = null; st.liveQuotaSnap = null;
    if (st.authBoot && typeof st.authBoot === "object") st.authBoot = Object.assign({}, st.authBoot, { unlocked: false, session_unlocked: false, cookie_valid: false });
    st.wsTree = null; st.wsTreePending = null; st.wsTreeLoading = false; st.wsTreeAttempted = false; st.selectedSession = null; st.bucket = null;
    st.currentDocPath = ""; st.soloModel = ""; st.soloSubagent = ""; st.soloProject = ""; st.selectedProjectId = ""; st.pendingArtifact = "";
    st.cockpitView = "analytics"; st.surfaceView = "analytics"; st.wsSubView = "docs";
    st.heatPinned = false; st.heatSelectedDate = ""; st.heatPeriodKey = ""; st.projectCaptureCounts = {}; st.notesData = null; st.notesLoading = false; st.notesAttempted = false; st.notesSelectedId = ""; st.releaseInfo = null;
    ["openProjects", "showAllSessionsForProject", "projectCapturesLoaded", "projectCapturesPending"].forEach((k) => { if (st[k] instanceof Set) st[k].clear(); });
    V9.ProfileDrawer?.close?.(false); V9.IssueMarkup?.close?.(); V9.Settings?.closeDialog?.(false); V9.AboutModal?.closeDialog?.(false); V9._periodPopover?.closePeriodPopover?.(false); V9.PeriodGrid?.reset?.(); V9.QuotaCards?.setIdePopoverOpen?.(false, false); V9.PoolPopover?.reset?.(); V9.PlotHelp?.close?.(false); document.getElementById("v9PoolJumpBtn")?.classList.add("hidden"); V9.ErrorsDrawer?.close?.(); V9.RelayDrawer?.close?.({ restoreFocus: false }); V9.HandoffDrawer?.destroy?.();
    const dd = document.getElementById("v9DropsDrawer"); if (dd) dd.innerHTML = "";
    ["v9ProjectsDialog", "v9LaunchCardDialog", "v9LightboxDialog", "sheetExportDialog", "v9UploadDialog", "v9CatalogDiffDialog", "v9BudgetLimitsDialog", "v9CapturesDialog", "v9SettingsDialog", "v9AboutDialog", "v9LeaseApprovalDialog"].forEach((id) => { const dlg = document.getElementById(id); if (dlg && dlg.open) dlg.close(); });
    V9.SmartLoader?.resetForLock?.(); V9.Notifications?.stopSSE?.(); V9.Notifications?.reset?.(); V9.CatalogBanner?.reset?.(); V9.Analytics?.resetHydration?.(); V9.QuotaCaret?.clearCache?.(); V9.ErrorsCard?.render?.(null);
    V9.ProfileDrawer?.renderHealthDrawer?.(null); if (V9.Heatmap?.reset) V9.Heatmap.reset();
    V9.Charts?.disposeAll?.(); V9.WireCard?.resetState?.(); V9.LiveQuota?.dispose?.(); V9.BillingClient?.dispose?.(); V9.BillingUnified?.reset?.(); V9.BillingScatter?.reset?.(); V9.DemoQuota?.resetLimits?.(); V9.Lightbox?.reset?.(); V9.Gallery?.reset?.();
    if (window.GallerySelect) { window.GallerySelect.clearSelection(); window.GallerySelect.cleanupGestures(); }
    V9.Workspace?.resetSensitiveState?.(); V9.WorkspaceNotes?.reset?.(); V9.HandoffsView?.reset?.(); V9.GitHubAuth?.reset?.(); V9.IssueTracker?.reset?.(); V9.GitView?.reset?.(); V9.CockpitNav?.updateGitBadgeCount?.(null); V9.ErrorsCard?.reset?.();
    ["v9CatalogAlertHost", "v9LiveAlertsHost", "v9CatalogDiffBody", "v9KpiGrid", "v9BillingKpiGrid", "v9DailyModelTableWrap", "v9ClientBillingHost", "v9BillingScatterCard", "v9ScopedPacerHost", "v9LiveQuotaCard", "v9HeatHost", "v9ModelTableBody", "v9SubagentTableBody", "v9ProjTableWrap", "v9WireClientHost", "v9WireCallsHost", "v9HealthBody", "v9HealthDrawerSummary", "v9HeatSummary", "v9ModelPlotSub", "v9SubPlotSub", "v9ProjPlotSub", "v9ProjFoot", "v9CadenceSub", "v9CadenceFoot", "v9BillingBody", "v9BillingSub", "v9BillingFoot", "v9ApiBudgetBody", "v9ApiBudgetSub", "v9ApiBudgetFoot", "v9WireSub", "v9HealthSummary", "v9PeriodTriggerLabel", "v9ErrorsCard", "v9EfficiencyCard", "v9HandoffsHost", "v9RelaysHost", "v9DocsHomeRollup", "v9GitHost", "v9LaunchCardBody", "v9PoolPopover"].forEach((id) => { const el = document.getElementById(id); if (el) el.innerHTML = ""; });
    const inp = document.getElementById("v9PassInput"); if (inp) { inp.value = ""; inp.removeAttribute?.("aria-invalid"); }
    resetUnlockBtn(); const bootAuth = getAuthBoot(); if (bootAuth?.setAuthStatus) bootAuth.setAuthStatus(reasonMsg || ""); else { const statusEl = document.getElementById("v9AuthStatus"); if (statusEl) statusEl.textContent = reasonMsg || ""; }
    BADGE_IDS.forEach((id) => { const el = document.getElementById(id); if (el) { el.textContent = "0"; el.classList.add("hidden"); } });
    syncCockpitChrome(); V9.syncUrlState?.(); updateVisibility(); getPasskeys()?.syncPasskeyButton?.();
  }
  function resetGitOnLiveUnlock() {
    const wasDemo = Boolean(st.demoMode); st.demoMode = false; gitReposBootPrefetched = false; st.bootDoc = null;
    if (wasDemo) { V9.GitView?.reset?.(); V9.HandoffsView?.reset?.(); V9.HandoffDrawer?.destroy?.(); V9.CockpitNav?.updateGitBadgeCount?.(null); }
  }
  function hydrateUnlocked(arg1, arg2) {
    resetGitOnLiveUnlock(); try { localStorage.removeItem("nexus_demo_mode"); } catch (_e) {}
    V9.syncUrlState?.(); updateVisibility();
    if (isLiveAuth()) { V9.Notifications?.hydrateFromBootAuth?.(); V9.Notifications?.startSSE?.(); V9.Notifications?.handlePendingDeepLink?.(); }
    if (st.cockpitView === "docs") V9.Workspace?.initWorkspace?.();
    const statsOpts = (arg2 && typeof arg2 === "object") ? arg2 : (arg1 && typeof arg1 === "object" && ("refresh" in arg1 || "forceFresh" in arg1) ? arg1 : {});
    const req = loadStats(statsOpts).then((ok) => { if (ok && isLiveAuth() && st.cockpitView !== "docs") initActiveView(); return ok; });
    V9.GitHubAuth?.refreshStatus?.(); V9.IssueTracker?.init?.(); return req;
  }
  function focusAuthTarget() {
    const pass = document.getElementById("v9PassInput"), pk = document.getElementById("v9PasskeyUnlockBtn"), vis = (el) => el && !el.classList?.contains("hidden") && !el.hidden;
    if (vis(pass)) pass.focus?.(); else if (vis(pk) && pk.style?.display !== "none" && !pk.disabled) pk.focus?.(); else document.getElementById("v9PreviewDemoBtn")?.focus?.();
  }
  async function onEarlyUnlock(arg) {
    const isObj = Boolean(arg && typeof arg === "object"), isStr = typeof arg === "string" && Boolean(arg.trim());
    if ((!isObj && !isStr) || (isObj && arg.ok === false)) return false;
    clearLegacyPassphrase(); st.sessionUnlocked = true; st.authMethod = (isObj && arg.auth_method) || "recovery_password"; st.passphrase = ""; return hydrateUnlocked();
  }
  async function ensureWorkspaceTree(force) {
    if (st.demoMode && V9.DemoAdapter) {
      if (!st.wsTree || force) { st.wsTree = V9.DemoAdapter.getDemoWorkspaceTree(); V9.Workspace?.updateSessionCountBadges?.(st.wsTree); syncCockpitChrome(); }
      st.wsTreeLoading = false; st.wsTreeAttempted = true; return st.wsTree;
    }
    if (!force && st.wsTree) { st.wsTreeLoading = false; st.wsTreeAttempted = true; return st.wsTree; }
    if (!force && st.wsTreePending) return st.wsTreePending;
    if (!isLiveAuth()) { st.wsTreeLoading = false; return null; }
    const seq = ++wsTreeSeq; st.wsTreeLoading = true;
    st.wsTreePending = V9.apiFetch("/web/api/workspace/tree?include_captures=0").then((t) => {
      if (seq !== wsTreeSeq || !isLiveAuth() || st.demoMode) return null;
      st.wsTree = t; storePassphrase(); V9.Workspace?.updateSessionCountBadges?.(t); syncCockpitChrome(); return t;
    }).catch((err) => { if (seq === wsTreeSeq && err && (err.status === 401 || err.status === 403)) lockAndReset("Session locked -- sign in to continue."); return null; })
      .finally(() => { if (seq === wsTreeSeq) { st.wsTreePending = null; st.wsTreeLoading = false; st.wsTreeAttempted = true; } });
    return st.wsTreePending;
  }
  function renderBillingSurface(b) {
    if (!b) return; const act = { onSelectProject: (pid, opts) => V9.CockpitNav?.selectProjectScope?.(pid, opts), onOpenWorkspace: (pid) => openProjectWorkspace(pid) };
    V9.Billing?.renderBillingCard?.(b); V9.ApiBudget?.render?.(b); V9.BillingClient?.render?.(b, act); V9.BillingScatter?.render?.(b, act);
  }
  function scheduleViewCharts(targetView, bundleArg) {
    const view = targetView || st.cockpitView || "analytics", b = bundleArg || st.bundle;
    if (!b || (view !== "analytics" && view !== "billing")) return;
    requestAnimationFrame(() => { const cur = bundleArg || st.bundle; if (!cur || st.cockpitView !== view) return;
      if (view === "analytics") { V9.Heatmap?.renderHeatmap?.(cur); V9.Charts?.renderAllCharts?.(cur); V9.Charts?.syncChartsOnLayout?.(cur); V9.LiveQuota?.render?.(cur); V9.LiveQuota?.resizePacerCharts?.(); }
      else { if (V9.state?.cockpitView !== "billing") V9.Charts?.renderWireChart?.(cur); renderBillingSurface(cur); V9.BillingClient?.resizeCharts?.(); } });
  }
  function initActiveView(targetView) {
    if (!isUnlocked()) return;
    const view = targetView || st.cockpitView || "analytics";
    if (view === "analytics" && st.metric === "cost") st.metric = "steps";
    if (view === "billing" || view === "analytics") {
      if (!st.bundle || loadedBundlePid !== String(st.soloProject || "")) loadStats();
      else { if (view === "billing") renderBillingSurface(st.bundle); else syncControlButtons(); scheduleViewCharts(view, st.bundle); }
    } else if (view === "handoffs") {
      const rerender = () => { if (st.cockpitView === "handoffs") V9.HandoffsView?.render?.(document.getElementById("v9HandoffsHost")); };
      const needSignals = (!st.demoMode && (!st.wsTree || !st.notesData)) || !st.notesData;
      ensureWorkspaceTree().then(rerender); if (needSignals) refreshWorkspaceSignals().then(rerender); V9.HandoffsView?.render?.(document.getElementById("v9HandoffsHost"));
    } else if (view === "relays") refreshWorkspaceSignals(); else if (view === "docs") V9.Workspace?.initWorkspace?.(); else if (view === "git") V9.GitView?.init?.();
  }
  function openProjectScope(pid, targetView, opts) {
    const nextPid = String(pid || "").trim(), prevPid = lastScopePid !== nextPid ? lastScopePid : String(st.soloProject || "").trim();
    st.soloProject = nextPid; st.selectedProjectId = nextPid; st.soloModel = ""; st.soloSubagent = ""; lastScopePid = nextPid;
    const view = applyViewState(normalizeView(targetView || st.cockpitView || st.surfaceView, Boolean(nextPid))); activeRenderedView = view;
    if (view !== "relays" || nextPid !== prevPid) V9.RelayDrawer?.close?.({ restoreFocus: false });
    if (view !== "handoffs" || nextPid !== prevPid) V9.HandoffDrawer?.close?.({ restoreFocus: false });
    if (nextPid !== prevPid) { V9.WireCard?.resetState?.(); V9.Workspace?.clearHomeInspect?.(); V9.GitView?.closeDrawer?.({ restoreFocus: false, source: "scope_switch" }); } else if (view !== "git") { const gd = document.querySelector("#v9GitView aside.v9-git-drawer[data-open='true']:not([data-pinned='true'])"); if (gd) V9.GitView?.closeDrawer?.({ restoreFocus: false, source: "tab_switch" }); }
    if (!opts?.skipUrlSync) V9.syncUrlState?.();
    updateVisibility(); resetScrollTop();
    if (!isUnlocked()) return view;
    if (view === "billing" || view === "analytics" || nextPid !== loadedBundlePid) loadStats();
    if (view !== "billing" && view !== "analytics") {
      if (view !== "relays") initActiveView(view);
      if (view === "handoffs") { if (st.wsTree && st.notesData) refreshWorkspaceSignals().then(() => { if (st.cockpitView === "handoffs") V9.HandoffsView?.render?.(document.getElementById("v9HandoffsHost")); }); } else refreshWorkspaceSignals();
    }
    return view;
  }
  const openProjectAnalytics = (pid) => openProjectScope(pid, "analytics");
  async function openSessionWorkspace(sid) {
    if (!sid) return;
    V9.RelayDrawer?.close?.({ restoreFocus: false }); V9.HandoffDrawer?.close?.({ restoreFocus: false });
    st.selectedSession = sid; applyViewState("docs"); activeRenderedView = "docs"; V9.syncUrlState?.(); updateVisibility(); resetScrollTop();
    if (!V9.Workspace) return;
    await V9.Workspace.initWorkspace();
    if (st.selectedSession === sid && st.cockpitView === "docs" && (!st.bucket || st.bucket.conversation_id !== sid || !String(st.soloProject || "").trim())) await V9.Workspace.selectSession(sid);
  }
  async function openProjectWorkspace(pid, explicitSid) {
    let sid = explicitSid || (st.bundle && V9.ProjectView ? V9.ProjectView.latestProjectSessionId(V9.ProjectView.findProjectInBundle(st.bundle, pid)) : "");
    if (!sid) { const tree = await ensureWorkspaceTree(false); if (tree && V9.Workspace?.pickLatestSessionId) sid = V9.Workspace.pickLatestSessionId(tree, pid); }
    return sid ? openSessionWorkspace(sid) : openProjectScope(pid || st.soloProject, "docs");
  }
  const clearProjectScope = () => { if (st.soloProject || st.cockpitView !== "analytics") openProjectScope("", "analytics"); };
  function switchView(target, opts) {
    const prevView = activeRenderedView || normalizeView(st.cockpitView || (st.surfaceView === "workspace" ? (st.wsSubView === "notes" ? "relays" : "docs") : st.surfaceView), Boolean(st.soloProject));
    const prevMetric = st.metric, next = applyViewState(normalizeView(target, Boolean(st.soloProject))); activeRenderedView = next;
    const keepScroll = (prevView === "analytics" || prevView === "billing") && (next === "analytics" || next === "billing");
    V9._periodPopover?.closePeriodPopover?.(false); closeNoticePopover(false); V9.PoolPopover?.closePopover?.(false); V9.PlotHelp?.close?.(false); V9.ProjectsModal?.close?.(); V9.ProfileDrawer?.close?.(false);
    const diffDlg = document.getElementById("v9CatalogDiffDialog"); if (next !== "billing" && diffDlg?.open) diffDlg.close();
    if (next !== "billing" && next !== "analytics") { V9.LiveQuota?.setAdvisorOpen?.(false, false); V9.QuotaCards?.setIdePopoverOpen?.(false, false); V9.ErrorsDrawer?.close?.(); const limDlg = document.getElementById("v9BudgetLimitsDialog"); if (limDlg?.open) limDlg.close(); }
    if (next !== "docs") ["v9CapturesDialog", "v9LightboxDialog", "v9UploadDialog", "sheetExportDialog"].forEach((id) => { const d = document.getElementById(id); if (d?.open) d.close(); });
    if (next !== "git") { const gd = document.querySelector("#v9GitView aside.v9-git-drawer[data-open='true']:not([data-pinned='true'])"); if (gd) V9.GitView?.closeDrawer?.({ restoreFocus: false, source: "tab_switch" }); V9.GitInspector?.unbindBracketNav?.(); }
    if (next !== "relays") V9.RelayDrawer?.close?.({ restoreFocus: false }); if (next !== "handoffs") V9.HandoffDrawer?.close?.({ restoreFocus: false });
    if (!opts?.skipUrlSync) V9.syncUrlState?.();
    updateVisibility(); if (!keepScroll) resetScrollTop();
    if (next === "analytics" && (prevMetric === "cost" || visualDirty) && st.bundle && loadedBundlePid === String(st.soloProject || "")) { visualDirty = false; renderBundle(st.bundle); } else initActiveView(next);
    return next;
  }
  const switchSurface = (target, opts) => switchView(target, opts);
  const appActions = {
    openProjectScope, openProjectAnalytics, openProjectWorkspace, openSessionWorkspace, clearProjectScope, ensureWorkspaceTree, reloadStats: loadStats, switchView, switchSurface,
    onSelectView: (next, opts) => switchView(next, opts), onSelectProject: (pid, curView, opts) => openProjectScope(pid, typeof curView === "string" ? curView : (curView?.view || st.cockpitView || "analytics"), opts),
    onJumpToQuotaPacers: () => { if (st.cockpitView !== "analytics") switchView("analytics"); V9.LiveQuota?.expandScopedPacer?.(); },
    onJumpToHomePools: () => { if (st.cockpitView !== "analytics") switchView("analytics"); V9.LiveQuota?.expandScopedPacer?.(); },
  };
  const isDemoPresetAvailable = (tf, hm) => !st.demoMode || (V9.DemoAdapter?.isPresetAvailable ? V9.DemoAdapter.isPresetAvailable(tf, hm) : ((tf === "month" && hm === "to_date") || (tf === "quarter" && hm === "rolling") || (tf === "year" && (hm === "to_date" || hm === "rolling"))));
  function syncEffResolution(b) {
    const pg = V9.PeriodGrid, pw = pg?.measureActivePlotWidth?.();
    if (V9.AnalyticsState?.applyEffectiveResolution) return V9.AnalyticsState.applyEffectiveResolution(pg, b, pw, { bundle: b, offset: st.offset });
    const desired = (st.preferredResolution !== undefined ? st.preferredResolution : st.resolution) || pg?.defaultResolutionFor?.(st.timeframe, st.mode, b, pw);
    if (!pg || !desired) return st.resolution || "";
    const eff = pg.autoCoarsenResolution?.(st.timeframe, st.mode, desired, pw, { bundle: b, offset: st.offset }) || desired; st.resolution = eff; return eff;
  }
  function syncPeriodGrid(popEl, extra) {
    const pg = V9.PeriodGrid; if (!pg?.syncPopover) return;
    const plotWidth = pg.measureActivePlotWidth?.(), res = st.resolution || pg.defaultResolutionFor?.(st.timeframe, st.mode, st.bundle, plotWidth) || "1d";
    pg.syncPopover(Object.assign({ popEl, tf: st.timeframe, timeframe: st.timeframe, mode: st.mode, selectedMode: st.mode, res, resolution: res, bundle: st.bundle, offset: st.offset, plotWidth }, extra || {}));
  }
  function syncControlButtons() {
    syncPeriodGrid();
    document.querySelectorAll(".v9-period-opt[data-v9-tf]").forEach((btn) => {
      const tf = btn.getAttribute("data-v9-tf") || "month", hm = btn.getAttribute("data-v9-mode") || "to_date", avail = isDemoPresetAvailable(tf, hm), active = avail && st.offset === 0 && tf === st.timeframe && hm === st.mode;
      btn.disabled = !avail; btn.setAttribute("aria-disabled", String(!avail)); if (!avail) btn.title = "Unlock live workstation for this window"; else btn.removeAttribute("title");
      btn.setAttribute("aria-checked", String(active)); btn.classList.toggle("is-active", active);
    });
    document.querySelectorAll("[data-v9-metric]").forEach((b) => b.setAttribute("aria-pressed", String(b.getAttribute("data-v9-metric") === st.metric)));
    document.getElementById("v9PeriodTodayBtn")?.classList.toggle("hidden", st.offset === 0);
    const prevBtn = document.getElementById("v9PrevPeriodBtn"), nextBtn = document.getElementById("v9NextPeriodBtn"), bounds = st.demoMode && V9.DemoAdapter?.getDemoBounds ? V9.DemoAdapter.getDemoBounds(st.timeframe, st.mode, st.offset) : null;
    if (prevBtn) prevBtn.disabled = bounds ? !bounds.canPrev : false; if (nextBtn) nextBtn.disabled = bounds ? !bounds.canNext : st.offset >= 0;
  }
  function renderBundle(b) {
    if (!b) return; visualDirty = false;
    b = V9.Burndown?.syncLiveQuotaOnBundle?.(b, st) || V9.PacerMath?.syncLiveQuotaOnBundle?.(b, st) || b;
    st.bundle = b; syncEffResolution(b);
    if ((st.cockpitView || "analytics") === "analytics" && st.metric === "cost") st.metric = "steps";
    const totalSess = b.project_hierarchy && b.project_hierarchy.total_sessions_count, wsBadge = document.getElementById("v9WsCount");
    if (wsBadge && totalSess != null && !st.wsTree) wsBadge.textContent = String(totalSess);
    V9.Analytics?.renderAnalytics?.(b, () => renderBundle(st.bundle), appActions); V9.ProfileDrawer?.renderHealthDrawer?.(b); V9.AboutModal?.renderHealth?.(b);
    V9.Heatmap?.renderHeatmap?.(b); lastHeatHostW = Number(document.getElementById("v9HeatHost")?.clientWidth || 0); lastHeatVw = Number(window.innerWidth || 0); V9.Charts?.renderAllCharts?.(b); renderBillingSurface(b);
    syncControlButtons(); syncCockpitChrome(); V9.HandoffsView?.render?.(document.getElementById("v9HandoffsHost")); scheduleViewCharts(st.cockpitView || "analytics", b);
  }
  function syncRelayDrawerOnSignals(panel, data) {
    if (st.cockpitView !== "relays" || !data || data.locked === true) { V9.RelayDrawer?.close?.({ restoreFocus: false }); return; }
    if (!V9.RelayDrawer?.isOpen?.()) return;
    const activeId = String(st.notesSelectedId || "").trim(), hasDom = Boolean(panel?.querySelector?.(".v9-ws-notes-list, .va-empty-state, .v9-ws-notes-locked-card"));
    if (hasDom) { if (!activeId || !Array.from(panel.querySelectorAll(".v9-ws-notes-row[data-note-id]")).some((r) => r.getAttribute("data-note-id") === activeId)) V9.RelayDrawer.close({ restoreFocus: false }); }
    else if (typeof V9.WorkspaceNotes?.filterNotesLocally === "function" && Array.isArray(data.messages)) { const pid = String(st.soloProject || "").trim(); if (!activeId || !V9.WorkspaceNotes.filterNotesLocally(data.messages, { project_id: pid ? [pid] : [] }).some((m, i) => String(m?.id || `note-${i}`) === activeId)) V9.RelayDrawer.close({ restoreFocus: false }); }
  }
  function refreshWorkspaceSignals() {
    if (!isUnlocked()) { st.notesLoading = false; return Promise.resolve(null); }
    const panel = document.getElementById("v9RelaysHost") || document.getElementById("v9WsNotesPanel");
    if (typeof V9.WorkspaceNotes?.loadAndRender !== "function") { ++notesSeq; st.notesLoading = false; st.notesAttempted = true; V9.Workspace?.updateSignals?.(st.notesData); V9.HandoffsView?.render?.(document.getElementById("v9HandoffsHost")); syncCockpitChrome(); return Promise.resolve(st.notesData || null); }
    const seq = ++notesSeq; st.notesLoading = true;
    return Promise.resolve(V9.WorkspaceNotes.loadAndRender(panel)).then((data) => {
      if (seq !== notesSeq) return null; st.notesLoading = false; st.notesAttempted = true; if (data && data.locked !== true) st.notesData = data;
      syncRelayDrawerOnSignals(panel, data); V9.Workspace?.updateSignals?.(data && data.locked !== true ? data : st.notesData); V9.HandoffsView?.render?.(document.getElementById("v9HandoffsHost")); syncCockpitChrome(); return data;
    }).catch(() => { if (seq !== notesSeq) return null; st.notesLoading = false; st.notesAttempted = true; syncRelayDrawerOnSignals(panel, null); V9.HandoffsView?.render?.(document.getElementById("v9HandoffsHost")); return null; });
  }
  function prefetchBootAndPacer(seq, force) {
    if (!isLiveAuth() || st.demoMode || typeof V9.apiFetch !== "function") return;
    if (!bootFetched || force) {
      bootFetched = true;
      V9.apiFetch(force ? "/web/api/boot?refresh=1" : "/web/api/boot").then((bootDoc) => {
        if (!bootDoc || !isLiveAuth() || st.demoMode) return;
        st.bootDoc = bootDoc; const fromBoot = !st.bundle && seq === statsSeq;
        if (fromBoot) { V9.Analytics?.renderBootSummary?.(bootDoc); if (bootDoc.code_health || bootDoc.modular_hygiene || bootDoc.routing_telemetry || bootDoc.backup_321) { V9.ProfileDrawer?.renderHealthDrawer?.(bootDoc); V9.AboutModal?.renderHealth?.(bootDoc); } }
        syncCockpitChrome(); V9.CatalogBanner?.syncPulsePricing?.(bootDoc.pulse_pricing); const dotRes = V9.AboutModal?.syncUpdateDot?.(bootDoc);
        const markBoot = () => { if (fromBoot && !st.bundle && seq === statsSeq && (st.releaseInfo || bootDoc.version_info || V9.Analytics?.renderBootSummary)) st.releaseInfo = { ...(st.releaseInfo || bootDoc.version_info || {}), _fromBootSummary: true }; };
        markBoot(); if (dotRes && typeof dotRes.then === "function") dotRes.then(markBoot).catch(() => {});
      }).catch(() => { bootFetched = false; });
    }
    if ((!gitReposBootPrefetched || force) && !st.soloProject && typeof V9.GitData?.fetchRepos === "function") {
      gitReposBootPrefetched = true;
      Promise.resolve(V9.GitData.fetchRepos("")).then((repoRes) => {
        if (st.soloProject || !isLiveAuth() || st.demoMode || !Array.isArray(repoRes?.repos)) return;
        const cnt = typeof V9.CockpitNav?.countHotPrimaryRepos === "function" ? V9.CockpitNav.countHotPrimaryRepos(repoRes.repos)
          : repoRes.repos.filter((r) => r && r.is_registered !== false && !String(r.project_id || "").startsWith("ws:") && (Number(r?.summary?.dirty_count ?? r?.dirty_count ?? 0) > 0 || Number(r?.summary?.active_sessions_count ?? r?.active_sessions_count ?? 0) > 0)).length;
        V9.CockpitNav?.updateGitBadgeCount?.(cnt, ""); syncCockpitChrome();
      }).catch(() => { gitReposBootPrefetched = false; });
    }
    const periodSig = [st.timeframe, st.mode, st.offset, st.anchorDate || ""].join("|"), periodChanged = periodSig !== lastPacerPeriodSig;
    if ((!st.pacerData || force || periodChanged) && typeof V9.LiveQuota?.ensurePacerLoaded === "function") { lastPacerPeriodSig = periodSig; V9.LiveQuota.ensurePacerLoaded(Boolean(force || periodChanged)); }
  }
  const buildStatsParams = (effRes) => ({ timeframe: st.timeframe, horizon_mode: st.mode, offset: st.offset, anchor_date: st.anchorDate || "", project_id: String(st.soloProject || ""), res: effRes != null ? effRes : String(st.resolution || "").trim().toLowerCase() });
  const currentBaseKey = () => { const p = buildStatsParams(""); return V9.SmartLoader?.makeBaseKey ? V9.SmartLoader.makeBaseKey(p) : `${p.timeframe}|${p.horizon_mode}|${p.offset}|${p.anchor_date}|${p.project_id}`; };
  function tryClientRollupRender(targetRes) {
    if (st.demoMode || !st.baseBundle || !st.baseKey || currentBaseKey() !== st.baseKey || typeof V9.BucketRollup?.rollupBundleToRes !== "function") return false;
    const eff = String(targetRes || st.resolution || "").trim().toLowerCase(), rolled = V9.BucketRollup.rollupBundleToRes(st.baseBundle, eff);
    if (!rolled) return false;
    if (st.statsParams) st.statsParams = { ...st.statsParams, res: eff };
    renderBundle(rolled); return true;
  }
  async function hydrateScatterCohort(cohort) {
    if (st.demoMode || !st.bundle || typeof V9.SmartLoader?.ensureScatterCohort !== "function") return null;
    const params = st.statsParams || buildStatsParams(), baseKey = st.baseKey || currentBaseKey();
    const res = await V9.SmartLoader.ensureScatterCohort(baseKey, params, cohort, V9.apiFetch, st.bundle);
    if (!res || res.stale || (st.baseKey && st.baseKey !== res.baseKey)) return null;
    if (res.cohort === "billing") V9.BillingScatter?.onScatterHydrated?.(res.cohort); else V9.SpeedCard?.onScatterHydrated?.(res.cohort);
    return res;
  }
  async function hydrateWireSlice() {
    if (st.demoMode || !st.bundle || typeof V9.SmartLoader?.ensureWireSlice !== "function") return null;
    const params = st.statsParams || buildStatsParams(), baseKey = st.baseKey || currentBaseKey();
    const res = await V9.SmartLoader.ensureWireSlice(baseKey, params, V9.apiFetch, st.bundle);
    return (!res || res.stale || (st.baseKey && st.baseKey !== res.baseKey)) ? null : st.bundle;
  }
  async function loadStats(opts = {}) {
    const seq = ++statsSeq, authStatus = document.getElementById("v9AuthStatus"), boot = getAuthBoot(), scopePid = String(st.soloProject || "");
    if (!opts?._isRetry) { boot?.clearBootRetry?.(); bootRetryCount = 0; }
    const calcEffRes = () => { const bp = st.bundle?.period; return String(syncEffResolution(bp && bp.timeframe === st.timeframe && bp.horizon_mode === st.mode && (bp.offset || 0) === (st.offset || 0) ? st.bundle : null) || st.resolution || "").trim().toLowerCase(); };
    const syncResUrl = () => V9.syncUrlState?.({ res: st.preferredResolution !== undefined ? st.preferredResolution : st.resolution });
    let effRes = calcEffRes(); syncResUrl();
    if (st.demoMode) {
      st.pacerData = null; lastPacerPeriodSig = "";
      if (!(window.DEMO_SNAPSHOT || window.AgyDemoSnapshot?.bundles) && typeof V9.ensureDemoSnapshotLoaded === "function") setUpdatingHint(true);
      const showDemoErr = (msg) => { if (authStatus) authStatus.textContent = msg; V9.showToast?.(msg); return false; };
      let loaded = true;
      try { loaded = await V9.ensureDemoSnapshotLoaded?.(); } catch (err) { if (seq !== statsSeq || !st.demoMode) return false; setUpdatingHint(false); return showDemoErr(`Demo snapshot unavailable: ${err?.message || "load failed"}`); }
      if (seq !== statsSeq || !st.demoMode) return false;
      setUpdatingHint(false);
      if (loaded === false) return showDemoErr("Demo snapshot unavailable: load failed");
      if (!isDemoPresetAvailable(st.timeframe, st.mode)) { st.timeframe = "month"; st.mode = "to_date"; st.horizonMode = "to_date"; effRes = calcEffRes(); syncResUrl(); }
      const b = V9.DemoAdapter.getDemoStatsBundle(st.timeframe, st.mode, st.offset, scopePid, { res: effRes });
      if (b) { loadedBundlePid = scopePid; updateVisibility(); renderBundle(b); V9.AboutModal?.syncUpdateDot?.(); refreshWorkspaceSignals(); return true; }
      return false;
    }
    const forceClientSkip = Boolean(opts && (opts.refresh === true || opts.forceFresh)), forceServerRefresh = Boolean(opts && opts.refresh === true);
    const params = buildStatsParams(effRes), cacheKey = boot?.buildStatsKey?.(params) || "";
    const cached = isLiveAuth() && !forceClientSkip && cacheKey ? boot?.readWarmStats?.(cacheKey) : null;
    if (cached) { if (authStatus) authStatus.textContent = ""; loadedBundlePid = scopePid; st.baseKey = currentBaseKey(); st.statsParams = params; updateVisibility(); renderBundle(cached); setUpdatingHint(true); }
    else setUpdatingHint(Boolean(forceClientSkip && st.bundle));
    prefetchBootAndPacer(seq, forceServerRefresh);
    let fetchOk = false; try {
      let b = null;
      if (typeof V9.SmartLoader?.fetchCoreStats === "function") {
        const res = await V9.SmartLoader.fetchCoreStats(params, V9.apiFetch, { refresh: forceServerRefresh });
        if (seq !== statsSeq || res?.stale) return false;
        b = res?.bundle || res; if (!b) return false;
        st.baseBundle = res?.baseBundle || b; st.baseKey = res?.baseKey || currentBaseKey(); st.statsParams = params;
      } else {
        const q = new URLSearchParams({ timeframe: st.timeframe, horizon_mode: st.mode, offset: String(st.offset), include_ascii: "0" });
        if (scopePid) q.set("project_id", scopePid); else q.set("compact_sessions", "1");
        if (st.anchorDate) q.set("anchor_date", st.anchorDate); if (effRes) q.set("res", effRes); if (forceServerRefresh) q.set("refresh", "1");
        b = await V9.apiFetch(`/web/api/stats?${q.toString()}`);
        if (seq !== statsSeq) return false;
        st.baseBundle = null; st.baseKey = ""; st.statsParams = params;
      }
      fetchOk = true; boot?.clearBootRetry?.(); bootRetryCount = 0; if (authStatus) authStatus.textContent = "";
      storePassphrase(); loadedBundlePid = scopePid; setUpdatingHint(false); resetUnlockBtn(); updateVisibility(); renderBundle(b);
      if (st.bundle && cacheKey && isLiveAuth()) boot?.writeWarmStats?.(cacheKey, st.bundle);
      if (b?.speed_first_pass?.scatter_deferred && typeof V9.SmartLoader?.schedulePostPaintHydration === "function") {
        const actView = st.activeView || st.cockpitView || "analytics", cohort = actView === "billing" ? "billing" : (actView === "analytics" ? (st.speedView || V9.SpeedCard?.getState?.()?.view || "models") : "");
        if (cohort) { const expKey = st.baseKey; V9.SmartLoader.schedulePostPaintHydration(() => { if (!st.demoMode && st.baseKey === expKey) hydrateScatterCohort(cohort).catch(() => {}); }); }
      }
      if (V9.CatalogBanner?.refreshStatusOnce) V9.CatalogBanner.refreshStatusOnce(b, () => loadStats());
      refreshWorkspaceSignals(); return true;
    } catch (err) {
      if (seq !== statsSeq) return false;
      if (err?.status === 401 || err?.status === 403) { setUpdatingHint(false); resetUnlockBtn(); lockAndReset("Invalid or locked passphrase. Try again or preview Demo."); return false; }
      if (!fetchOk && !st.bundle && !st.demoMode && boot?.isTransientStatsError?.(err) && typeof boot.scheduleBootRetry === "function") {
        const delay = boot.scheduleBootRetry(() => { if (isUnlocked() && !st.demoMode && !st.bundle) loadStats({ ...opts, _isRetry: true, forceFresh: true }); }, bootRetryCount);
        if (delay > 0) { bootRetryCount += 1; setUpdatingHint(true); if (authStatus) authStatus.textContent = `Reconnecting after restart (retrying in ${(delay / 1000).toFixed(1)}s)...`; return false; }
      }
      setUpdatingHint(false); resetUnlockBtn();
      if (!st.bundle && !st.sessionUnlocked) { st.passphrase = ""; st.authMethod = ""; }
      if (authStatus) authStatus.textContent = `Stats unavailable: ${err.message}`; V9.showToast?.(`Stats unavailable: ${err.message}`); updateVisibility(); return false;
    }
  }
  function closeNoticePopover(restoreFocus) {
    const pop = document.getElementById("v9NoticePopover"); if (!pop || pop.classList.contains("hidden")) return;
    if (V9.CatalogBanner?.closePopover) { V9.CatalogBanner.closePopover(restoreFocus); return; }
    pop.classList.add("hidden"); const btn = document.getElementById("v9NoticeBtn"); btn?.setAttribute?.("aria-expanded", "false"); if (restoreFocus) btn?.focus?.();
  }
  function bindHeaderEvents() {
    V9.CockpitNav?.bindEvents?.(appActions); V9.ProjectsModal?.bindEvents?.();
    document.getElementById("v9BrandLink")?.addEventListener("click", (e) => { const handled = e.defaultPrevented; e.preventDefault(); if (!handled) openProjectScope("", "analytics"); });
    if (!V9.ProfileDrawer?.init?.()) document.getElementById("v9LockBtn")?.addEventListener("click", async () => { if (isLiveAuth() && !st.demoMode && getPasskeys()?.logoutSession) await getPasskeys().logoutSession(true); else { lockAndReset(""); getPasskeys()?.probeAuthStatus?.(); } focusAuthTarget(); });
    const clearPeriodPopPos = (el) => ["inset-inline-start", "inset-inline-end", "inset-block-start", "transform", "position", "left", "right", "inline-size", "max-block-size", "overflow-y"].forEach((prop) => el?.style?.removeProperty?.(prop));
    function closePeriodPopover(restoreFocus) { const pBtn = document.getElementById("v9PeriodPickerBtn"), pPop = document.getElementById("v9PeriodPopover"); document.getElementById("v9Row2Bar")?.classList?.remove("is-popover-open"); pBtn?.setAttribute("aria-expanded", "false"); if (pPop) clearPeriodPopPos(pPop); if (!pPop || pPop.classList.contains("hidden")) return; pPop.classList.add("hidden"); if (restoreFocus) pBtn?.focus(); }
    function openPeriodPopover(focusItem) {
      const pBtn = document.getElementById("v9PeriodPickerBtn"), pPop = document.getElementById("v9PeriodPopover"); if (!pPop || !pBtn) return;
      closeNoticePopover(false); V9.PoolPopover?.closePopover?.(false); clearPeriodPopPos(pPop);
      pPop.classList.remove("hidden"); pBtn.setAttribute("aria-expanded", "true"); document.getElementById("v9Row2Bar")?.classList?.add("is-popover-open");
      syncPeriodGrid(pPop); if (V9.PeriodGrid?.clampPopoverToViewport) V9.PeriodGrid.clampPopoverToViewport(pPop);
      if (focusItem) {
        const cells = Array.from(pPop.querySelectorAll(".v9-pgrid-cell")).filter((el) => !el.disabled), opts = cells.length ? [] : Array.from(pPop.querySelectorAll(".v9-period-opt")).filter((el) => !el.disabled);
        (cells.find((el) => el.classList.contains("is-active") || el.getAttribute("aria-pressed") === "true") || cells[0] || opts.find((el) => el.getAttribute("aria-checked") === "true") || opts[0])?.focus?.();
      }
    }
    document.addEventListener("click", (e) => {
      if (document.getElementById("v9PeriodWrap")?.contains?.(e.target) === false) closePeriodPopover(false);
      if (document.getElementById("v9NoticeWrap")?.contains?.(e.target) === false) closeNoticePopover(false);
      if (document.getElementById("v9PoolWrap")?.contains?.(e.target) === false) V9.PoolPopover?.closePopover?.(false);
    });
    document.addEventListener("keydown", (e) => { if (!document.querySelector("dialog[open]") && e.key === "Escape") { closePeriodPopover(true); closeNoticePopover(true); const pp = document.getElementById("v9PoolPopover"); if (pp && !pp.classList.contains("hidden")) V9.PoolPopover?.closePopover?.(true); } });
    V9._periodPopover = { openPeriodPopover, closePeriodPopover };
  }
  function bindAuthEvents() {
    const unlockForm = document.getElementById("v9UnlockForm"), unlockBtns = getUnlockButtons(unlockForm); let fallbackBusy = false;
    if (window.V9AuthBoot?.bindUnlockForm) window.V9AuthBoot.bindUnlockForm(unlockForm);
    else {
      const submitFallback = async (e) => {
        e?.preventDefault?.(); if (fallbackBusy) return;
        const passEl = document.getElementById("v9PassInput"), pass = passEl?.value?.trim?.() || "";
        if (!pass) { passEl?.setAttribute?.("aria-invalid", "true"); passEl?.focus?.(); const sEl = document.getElementById("v9AuthStatus"); if (sEl) sEl.textContent = "Enter your recovery password to sign in."; return; }
        fallbackBusy = true; unlockBtns.forEach((b) => { b.disabled = true; b.setAttribute?.("aria-busy", "true"); b.textContent = "Unlocking..."; }); st.passphrase = pass;
        try { await hydrateUnlocked(); } finally { fallbackBusy = false; resetUnlockBtn(); }
      };
      unlockForm?.addEventListener("submit", submitFallback); unlockBtns.forEach((b) => b.addEventListener("click", (e) => { if (!unlockForm || typeof unlockForm.requestSubmit !== "function") submitFallback(e); }));
    }
    document.getElementById("v9PreviewDemoBtn")?.addEventListener("click", () => {
      clearLegacyPassphrase(); window.V9AuthBoot?.clearWarmStats?.(); if (typeof window !== "undefined") window.__V9_EARLY_AUTH = null;
      setUpdatingHint(false); gitReposBootPrefetched = false; st.passphrase = ""; st.sessionUnlocked = false; st.authMethod = ""; st.bootDoc = null; V9.CockpitNav?.clearProjNameCache?.(); V9.CatalogBanner?.reset?.(); V9.GitView?.reset?.(); V9.HandoffsView?.reset?.(); V9.HandoffDrawer?.destroy?.(); V9.CockpitNav?.updateGitBadgeCount?.(null); st.demoMode = true; st.offset = 0; st.pacerData = null; st.liveQuotaSnap = null; lastPacerPeriodSig = "";
      try { localStorage.setItem("nexus_demo_mode", "1"); } catch (_e) {}
      V9.syncUrlState?.(); V9.GitHubAuth?.refreshStatus?.(); V9.IssueTracker?.init?.(); loadStats().then((ok) => { if (ok && st.demoMode) initActiveView(); });
    });
    document.getElementById("v9RefreshStatsBtn")?.addEventListener("click", () => loadStats({ refresh: true }));
  }
  function bindAnalyticsAndAuthEvents() {
    bindAuthEvents(); const pBtn = document.getElementById("v9PeriodPickerBtn"), pPop = document.getElementById("v9PeriodPopover"); let popDetail = 1;
    pBtn?.addEventListener("click", (e) => { e.stopPropagation(); if (!pPop || pPop.classList.contains("hidden")) V9._periodPopover?.openPeriodPopover(e.detail === 0); else V9._periodPopover?.closePeriodPopover(false); });
    pBtn?.addEventListener("keydown", (e) => { if (e.key === "ArrowDown") { e.preventDefault(); V9._periodPopover?.openPeriodPopover(true); } });
    pPop?.addEventListener("click", (e) => { popDetail = e.detail; if (!e.target?.closest?.(".v9-period-opt")) e.stopPropagation(); });
    const onModeToggle = (nextMode, coarsenedRes) => {
      const prevMode = st.mode; st.mode = nextMode; st.horizonMode = nextMode; st.offset = 0; const pg = V9.PeriodGrid, pw = pg?.measureActivePlotWidth?.(), modeB = nextMode !== prevMode ? null : st.bundle;
      const intentRes = st.preferredResolution !== undefined ? st.preferredResolution : st.resolution, desired = intentRes || pg?.defaultResolutionFor?.(st.timeframe, nextMode, modeB, pw, { offset: 0 });
      const eff = coarsenedRes || pg?.autoCoarsenResolution?.(st.timeframe, nextMode, desired, pw, { bundle: modeB, offset: 0 }) || desired;
      st.resolution = eff; V9.persistAnalyticsSpan?.(st.timeframe, st.mode, eff, { preservePreferred: true }); V9.syncUrlState?.({ res: intentRes }); syncPeriodGrid(pPop);
      if (!tryClientRollupRender(eff)) loadStats();
    };
    const onSelectCell = (tf, mode, res, ev) => {
      st.timeframe = tf; st.mode = mode; st.horizonMode = mode; st.preferredResolution = res; st.resolution = res; st.offset = 0;
      V9.persistAnalyticsSpan?.(tf, mode, res); V9.syncUrlState?.({ res }); V9._periodPopover?.closePeriodPopover((ev ? ev.detail : popDetail) === 0);
      const eff = st.baseBundle ? (syncEffResolution(st.baseBundle) || res) : res;
      if (!tryClientRollupRender(eff)) loadStats();
    };
    const hasGrid = Boolean(V9.PeriodGrid?.mount?.(pPop, { onModeChange: onModeToggle, onModeToggle, onSelect: (s) => s && onSelectCell(s.tf, s.mode, s.res), onSelectCell, onClose: () => V9._periodPopover?.closePeriodPopover(true) }));
    pPop?.addEventListener("keydown", (e) => {
      if (e.key === "Tab") { V9._periodPopover?.closePeriodPopover(false); return; }
      if (hasGrid) return;
      const opts = Array.from(pPop.querySelectorAll(".v9-period-opt")).filter((el) => !el.disabled), idx = opts.indexOf(document.activeElement);
      if (opts.length && (e.key === "ArrowDown" || e.key === "ArrowUp")) { e.preventDefault(); opts[(idx + (e.key === "ArrowDown" ? 1 : opts.length - 1)) % opts.length].focus(); }
      else if (opts.length && (e.key === "Home" || e.key === "End")) { e.preventDefault(); opts[e.key === "Home" ? 0 : opts.length - 1].focus(); }
    });
    if (!hasGrid) pPop?.querySelectorAll(".v9-period-opt[data-v9-tf]").forEach((opt) => opt.addEventListener("click", (e) => { if (!opt.disabled) onSelectCell(opt.getAttribute("data-v9-tf") || "month", opt.getAttribute("data-v9-mode") || "to_date", st.preferredResolution !== undefined ? st.preferredResolution : st.resolution, e); }));
    document.getElementById("v9PeriodTodayBtn")?.addEventListener("click", () => { st.offset = 0; loadStats(); });
    document.getElementById("v9PrevPeriodBtn")?.addEventListener("click", () => { st.offset -= 1; loadStats(); });
    document.getElementById("v9NextPeriodBtn")?.addEventListener("click", () => { if (st.offset < 0) { st.offset += 1; loadStats(); } });
    document.querySelectorAll("[data-v9-metric]").forEach((b) => b.addEventListener("click", () => { st.metric = b.getAttribute("data-v9-metric") || "steps"; if (st.bundle) renderBundle(st.bundle); }));
    document.getElementById("v9HeatWeeksBtn")?.addEventListener("click", () => { st.heatPinned = true; st.heatWeeks = st.heatWeeks <= 26 ? 53 : 26; if (st.bundle) V9.Heatmap?.renderHeatmap?.(st.bundle); });
    const handleViewportLayoutChange = (settled) => {
      const sc = (fn) => { try { fn?.(); } catch (_e) {} }, vw = Number(window.innerWidth || 0), nowMob = vw <= 639, mobChanged = nowMob !== lastMobileHeat;
      if (mobChanged) { lastMobileHeat = nowMob; if (!st.heatPinned) st.heatWeeks = nowMob ? 26 : 53; }
      const prevRes = st.resolution, nextRes = st.bundle ? syncEffResolution(st.bundle) : prevRes;
      if (st.bundle && nextRes !== prevRes) {
        const nextB = (!st.demoMode && st.baseBundle && currentBaseKey() === st.baseKey && typeof V9.BucketRollup?.rollupBundleToRes === "function") ? (V9.BucketRollup.rollupBundleToRes(st.baseBundle, nextRes) || st.bundle) : st.bundle;
        if (st.statsParams && nextB !== st.bundle) st.statsParams = { ...st.statsParams, res: nextRes };
        sc(() => renderBundle(nextB)); if (pPop && !pPop.classList.contains("hidden")) sc(() => syncPeriodGrid(pPop)); sc(() => V9.Workspace?.syncResponsiveMode?.()); return;
      }
      if (pPop && !pPop.classList.contains("hidden")) sc(() => syncPeriodGrid(pPop)); if (isUnlocked()) { sc(syncCockpitChrome); sc(() => V9.Workspace?.syncResponsiveMode?.()); sc(syncControlButtons); }
      if (st.bundle && st.cockpitView === "analytics") {
        const heatW = Number(document.getElementById("v9HeatHost")?.clientWidth || 0), avHid = Boolean(document.getElementById("v9AnalyticsView")?.classList?.contains?.("hidden")); if (!avHid && heatW > 0 && (mobChanged || Math.abs(heatW - lastHeatHostW) >= 2 || Math.abs(vw - lastHeatVw) >= 2)) { lastHeatHostW = heatW; lastHeatVw = vw; sc(() => V9.Heatmap?.renderHeatmap?.(st.bundle)); }
        if (settled) { sc(() => V9.Charts?.syncChartsOnLayout?.(st.bundle)); sc(() => V9.Charts?.scheduleRealign?.()); } sc(() => V9.LiveQuota?.resizePacerCharts?.());
      } else if (st.bundle && st.cockpitView === "billing") { sc(() => V9.Charts?.renderWireChart?.(st.bundle)); if (settled) sc(() => renderBillingSurface(st.bundle)); sc(() => V9.BillingClient?.resizeCharts?.()); }
    };
    viewportCoord = V9.AnalyticsState?.createViewportSettleCoordinator?.({ onLayoutChange: handleViewportLayoutChange, settleMs: 160, minDeltaPx: 4, targetIds: ["v9AppShell"] }) || null; if (!viewportCoord) window.addEventListener("resize", () => handleViewportLayoutChange(true));
  }
  function handleDeepLink() {
    const p = V9.urlParams, rawView = (p.get("view") || "").trim().toLowerCase(), sub = (p.get("subview") || p.get("sub") || p.get("tab") || "").trim().toLowerCase(), hash = String(window.location.hash || "").trim().toLowerCase();
    const sess = /^[a-zA-Z0-9_-]{1,64}$/.test(p.get("session") || "") ? p.get("session") : "", proj = /^[a-zA-Z0-9._-]{1,96}$/.test(p.get("project") || "") ? p.get("project") : "";
    if (proj) { st.soloProject = proj; st.selectedProjectId = proj; lastScopePid = proj; } if (sess) st.selectedSession = sess;
    const wantsRelaySub = sub === "notes" || sub === LEGACY_NOTES_TOKEN || sub === "relays" || sub === "relay";
    activeRenderedView = applyViewState(normalizeView(wantsRelaySub ? "relays" : (rawView || hash || (sess ? "docs" : st.cockpitView || "analytics")), Boolean(st.soloProject)));
    const artifact = p.get("artifact") || "", t = p.get("t"), sig = p.get("sig"), scopeParam = p.get("scope") || (sess ? ["brain", sess].join(":") : "");
    if (artifact) {
      if (!isUnlocked() && t && sig && scopeParam && V9.Lightbox) V9.Lightbox.openSingle([{ name: artifact.split("/").pop(), signed_url: `${V9.getBasePath()}/web/media/${encodeURIComponent(t)}/${encodeURIComponent(sig)}/${encodeURIComponent(scopeParam).replace(/%3A/gi, ":")}/${artifact.split("/").map(encodeURIComponent).join("/")}` }], 0);
      else st.pendingArtifact = artifact;
    }
    const leaseReq = /^[a-zA-Z0-9_-]{1,64}$/.test(p.get("lease_request") || "") ? p.get("lease_request") : "";
    if (leaseReq) V9.Notifications?.handleDeepLinkLease?.(leaseReq);
  }
  function reconcileBootAuth() {
    const pk = getPasskeys(); if (typeof pk?.probeAuthStatus !== "function") return;
    Promise.resolve(pk.probeAuthStatus((info) => { if (info?.authenticated) { st.sessionUnlocked = true; st.authMethod = info.auth_method || st.authMethod || "passkey_session"; } }))
      .then((info) => { if (st.sessionUnlocked && info && !info.error && !info.demo && !st.demoMode && !st.passphrase && (info.unlocked === false || (info.ok === true && info.authenticated === false))) lockAndReset("Session locked -- sign in to continue."); }).catch(() => {});
  }
  Object.assign(V9, { handleUnauthorized: lockAndReset, onEarlyUnlock, openProjectScope, openProjectAnalytics, openProjectWorkspace, switchView, switchSurface, hydrateUnlocked, refreshWorkspaceSignals, loadStats, hydrateScatterCohort, hydrateWireSlice, reloadStats: (opts) => loadStats(Object.assign({ refresh: true }, opts || {})), lockDashboard: (reasonMsg) => { lockAndReset(reasonMsg || ""); focusAuthTarget(); } });
  if (window.V9 && window.V9 !== V9) Object.assign(window.V9, { lockDashboard: V9.lockDashboard, hydrateUnlocked, loadStats, reloadStats: V9.reloadStats, hydrateScatterCohort, hydrateWireSlice, openProjectScope, openProjectAnalytics, openProjectWorkspace, switchView, switchSurface });
  if (V9.applyAppearance) V9.applyAppearance(st.appearance, st.theme === "paper" || st.theme === "dark-paper"); else V9.applyTheme(st.theme);
  V9.applyPalette?.(st.palette); V9.applyDensity(st.density); V9.applyCorners?.(st.corners); V9.registerServiceWorker?.(); V9.bindDialogLightDismiss(); bindHeaderEvents(); bindAnalyticsAndAuthEvents();
  V9.CatalogBanner?.bindEvents?.(); V9.BudgetLimits?.bindEvents?.(); V9.Settings?.bindEvents?.(); V9.AboutModal?.bindEvents?.(); V9.ProfileDrawer?.init?.();
  if (!V9.AuthBoot && typeof window !== "undefined" && window.V9AuthBoot) { V9.AuthBoot = window.V9AuthBoot; if (window.V9 && !window.V9.AuthBoot) window.V9.AuthBoot = V9.AuthBoot; }
  V9.AuthBoot?.purgeStaleStatsCaches?.();
  const earlyAuth = typeof window !== "undefined" ? window.__V9_EARLY_AUTH : null;
  if (earlyAuth?.unlocked && earlyAuth.passphrase) { st.passphrase = earlyAuth.passphrase; st.demoMode = false; localStorage.removeItem("nexus_demo_mode"); V9.syncUrlState?.(); }
  handleDeepLink();
  const onVisualChange = () => { if ((st.cockpitView || "analytics") !== "analytics") visualDirty = true; requestAnimationFrame(() => { const v = st.cockpitView || "analytics";
    if (st.bundle && v === "analytics") renderBundle(st.bundle); else if (st.bundle && v === "billing") { renderBillingSurface(st.bundle); V9.Charts?.renderWireChart?.(st.bundle); V9.BillingClient?.resizeCharts?.(); }
    else if (v === "docs") { V9.Workspace?.hydrateActiveDoc?.(); V9.WorkspaceNotes?.syncTheme?.(); } else if (v === "relays") V9.WorkspaceNotes?.syncTheme?.(); else if (v === "git") V9.GitView?.onThemeChange?.(); }); };
  const onDisplayPrefsChange = () => { if (st.bundle) renderBundle(st.bundle); else if (st.bootDoc) V9.QuotaCards?.renderBootSummary?.(st.bootDoc, st.metric || "steps"); };
  const safeCall = (fn) => { try { fn?.(); } catch (_e) {} }; let densityRaf = 0; const onDensityChange = () => { if (densityRaf) return; let ran = false; try { densityRaf = requestAnimationFrame(() => { ran = true; densityRaf = 0; const v = st.cockpitView, sv = st.surfaceView;
    if ((!v || v === "analytics") && (!sv || sv === "analytics")) { if (st.bundle) { safeCall(() => V9.Heatmap?.renderHeatmap?.(st.bundle)); safeCall(() => V9.Charts?.syncChartsOnLayout?.(st.bundle)); } safeCall(() => V9.Charts?.scheduleRealign?.()); safeCall(() => V9.LiveQuota?.resizePacerCharts?.()); }
    else if (v === "billing" || sv === "billing") { if (st.bundle) safeCall(() => V9.Charts?.renderWireChart?.(st.bundle)); safeCall(() => V9.BillingClient?.resizeCharts?.()); } }); } catch (_e) { densityRaf = 0; } if (ran) densityRaf = 0; };
  if (V9._v9AppListenersWin !== window) { V9._v9AppListenersWin = window; window.addEventListener("hashchange", () => switchView(window.location.hash || "analytics"));
    window.addEventListener("v9-theme-changed", onVisualChange); window.addEventListener("v9-palette-changed", onVisualChange); window.addEventListener("v9-display-prefs-changed", onDisplayPrefsChange); window.addEventListener("v9-density-changed", onDensityChange); window.addEventListener("v9-corners-changed", onDensityChange); }
  updateVisibility();
  if (isUnlocked()) {
    if (isLiveAuth()) { hydrateUnlocked({ forceFresh: Boolean(V9.AuthBoot?.isReloadNavigation?.()) }); if (st.sessionUnlocked && (st.authBoot?.unlocked || st.authBoot?.session_unlocked || !st.passphrase)) reconcileBootAuth(); }
    else loadStats().then((ok) => { if (ok && isUnlocked()) initActiveView(); });
  } else {
    if (!st.sessionUnlocked && !st.demoMode) getPasskeys()?.syncPasskeyButton?.(Boolean(st.hasPasskeys || st.authBoot?.has_passkeys));
    getPasskeys()?.probeAuthStatus?.((info) => { if ((info?.authenticated || info?.unlocked) && !st.bundle) { st.sessionUnlocked = true; st.authMethod = info.auth_method || "passkey_session"; hydrateUnlocked({ forceFresh: Boolean(V9.AuthBoot?.isReloadNavigation?.()) }); } });
  }
})();
