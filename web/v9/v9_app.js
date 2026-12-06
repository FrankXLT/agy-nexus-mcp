/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 — App Bootstrap, Sticky Topbar Controller, Lazy Loading & Deep Links */
(() => {
  const V9 = (window.AgyV9 = window.AgyV9 || window.V9 || {});
  if (!window.V9) window.V9 = V9;
  const st = V9.state;
  V9.isLiveAuthenticated = V9.isLiveAuthenticated || (() => Boolean(!st.demoMode && (st.sessionUnlocked || st.passphrase)));
  if (window.V9 && window.V9 !== V9) window.V9.isLiveAuthenticated = V9.isLiveAuthenticated;
  const isLiveAuth = () => V9.isLiveAuthenticated();
  const isUnlocked = () => Boolean(st.passphrase || st.sessionUnlocked || st.demoMode);
  const getPasskeys = () => V9.Passkeys || window.V9?.Passkeys;
  const getAuthBoot = () => V9.AuthBoot || window.V9?.AuthBoot || (typeof window !== "undefined" ? window.V9AuthBoot : null);
  const clearLegacyPassphrase = () => { try { localStorage.removeItem("nexus_passphrase"); sessionStorage.removeItem("nexus_passphrase"); } catch (_e) {} };
  const storePassphrase = clearLegacyPassphrase;
  const LEGACY_NOTES_TOKEN = "re" + "lay";
  const resetScrollTop = () => { window.scrollTo?.(0, 0); if (document.documentElement) document.documentElement.scrollTop = 0; };
  let statsSeq = 0, bootFetched = false, lastPacerPeriodSig = "", lastMobileHeat = window.innerWidth <= 639;

  function syncActiveProjChip(b) {
    const wrap = document.getElementById("v9ActiveProjWrap");
    if (!wrap) return;
    const pid = st.soloProject || "";
    if (!pid) { wrap.classList.add("hidden"); return; }
    const ps = (b && b.project_scope) || V9.ProjectView?.findProjectInBundle?.(b, pid);
    const label = (ps && ps.project_name) || pid;
    const dotEl = document.getElementById("v9ActiveProjDot"), nameEl = document.getElementById("v9ActiveProjName");
    if (dotEl) dotEl.style.background = V9.getSeriesColor(ps && ps.color_slot != null ? ps.color_slot : 0);
    if (nameEl) { nameEl.textContent = label; nameEl.title = label; }
    wrap.classList.remove("hidden");
  }

  function setUpdatingHint(active) {
    const el = document.getElementById("v9UpdatingHint");
    if (!el) return;
    el.classList.toggle("hidden", !active); el.setAttribute("aria-busy", String(Boolean(active)));
    if (active && !el.textContent.trim()) el.textContent = "Updating...";
  }

  function getUnlockButtons(form) {
    const btns = ["v9UnlockBtn", "v9UnlockSubmitBtn"].map((id) => document.getElementById(id)).filter(Boolean);
    const fb = !btns.length ? (form || document.getElementById("v9UnlockForm"))?.querySelector?.('button[type="submit"]') : null;
    return btns.length ? btns : (fb ? [fb] : []);
  }
  const resetUnlockBtn = () => getUnlockButtons().forEach((b) => { b.disabled = false; b.removeAttribute?.("aria-busy"); b.textContent = "Unlock"; });

  function updateVisibility() {
    const unlocked = isUnlocked();
    const isStatic = Boolean(window.AGY_STATIC_SHOWCASE) || window.location.hostname.endsWith(".github.io");
    const sel = st.surfaceView === "workspace" ? "workspace" : "analytics";
    const isAnal = unlocked && sel === "analytics", isWs = unlocked && sel === "workspace";
    const authOverlay = document.getElementById("v9AuthOverlay");
    if (authOverlay) { if (unlocked) authOverlay.setAttribute?.("aria-hidden", "true"); else authOverlay.removeAttribute?.("aria-hidden"); }
    [
      ["v9MenuBtn", !unlocked], ["v9AuthOverlay", unlocked], ["v9AppShell", !unlocked], ["v9NoticeWrap", !unlocked],
      ["v9LockBtn", !unlocked || isStatic], ["v9TopbarAnalyticsCtrl", !isAnal], ["v9TopbarWorkspaceCtrl", !isWs],
      ["v9AnalyticsView", !isAnal], ["v9WorkspaceView", !isWs],
    ].forEach(([id, hide]) => document.getElementById(id)?.classList.toggle("hidden", hide));
    if (unlocked) V9.CatalogBanner?.refreshUi?.();
    [["v9TabAnalytics", sel === "analytics"], ["v9TabWorkspace", sel === "workspace"]].forEach(([id, active]) => {
      const el = document.getElementById(id); el?.setAttribute("aria-selected", String(active)); el?.setAttribute("tabindex", active ? "0" : "-1");
    });
    V9.Hierarchy?.syncRailLayout?.();
  }

  function lockAndReset(reasonMsg) {
    statsSeq += 1; bootFetched = false; lastPacerPeriodSig = ""; setUpdatingHint(false);
    window.V9AuthBoot?.clearWarmStats?.();
    if (typeof window !== "undefined") window.__V9_EARLY_AUTH = null;
    clearLegacyPassphrase(); try { localStorage.removeItem("nexus_demo_mode"); } catch (_e) {}
    st.passphrase = ""; st.sessionUnlocked = false; st.authMethod = ""; st.demoMode = false; st.bundle = null; st.bootDoc = null; st.pacerData = null;
    if (st.authBoot && typeof st.authBoot === "object") st.authBoot = Object.assign({}, st.authBoot, { unlocked: false, session_unlocked: false, cookie_valid: false });
    st.wsTree = null; st.wsTreePending = null; st.selectedSession = null; st.bucket = null;
    st.currentDocPath = ""; st.soloModel = ""; st.soloSubagent = ""; st.soloProject = ""; st.pendingArtifact = "";
    st.heatPinned = false; st.heatSelectedDate = ""; st.heatPeriodKey = "";
    st.projectCaptureCounts = {}; st.notesData = null; st.notesSelectedId = ""; st.releaseInfo = null;
    ["openProjects", "showAllSessionsForProject", "projectCapturesLoaded", "projectCapturesPending"].forEach((k) => { if (st[k] instanceof Set) st[k].clear(); });
    V9.Settings?.closeDialog?.(false); V9.AboutModal?.closeDialog?.(false); V9.QuotaCards?.setIdePopoverOpen?.(false, false); V9.ErrorsDrawer?.close?.();
    const dd = document.getElementById("v9DropsDrawer"); if (dd) dd.innerHTML = "";
    ["v9LightboxDialog", "sheetExportDialog", "v9UploadDialog", "v9CatalogDiffDialog", "v9BudgetLimitsDialog", "v9CapturesDialog", "v9SettingsDialog", "v9AboutDialog", "v9LeaseApprovalDialog"].forEach((id) => { const dlg = document.getElementById(id); if (dlg && dlg.open) dlg.close(); });
    V9.Notifications?.stopSSE?.(); V9.Notifications?.reset?.();
    V9.CatalogBanner?.reset?.(); V9.Analytics?.resetHydration?.(); V9.QuotaCaret?.clearCache?.(); V9.ErrorsCard?.render?.(null);
    if (V9.Heatmap?.reset) V9.Heatmap.reset();
    V9.Charts?.disposeAll?.(); V9.LiveQuota?.dispose?.(); V9.DemoQuota?.resetLimits?.(); V9.Lightbox?.reset?.(); V9.Gallery?.reset?.();
    if (window.GallerySelect) { window.GallerySelect.clearSelection(); window.GallerySelect.cleanupGestures(); }
    V9.Workspace?.resetSensitiveState?.(); V9.Hierarchy?.reset?.();
    ["v9CatalogAlertHost", "v9LiveAlertsHost", "v9CatalogDiffBody", "v9KpiGrid", "v9LiveQuotaCard", "v9HeatHost", "v9ModelTableBody", "v9SubagentTableBody", "v9ProjTableWrap", "v9WireClientHost", "v9WireCallsHost", "v9HealthBody", "v9HeatSummary", "v9ModelPlotSub", "v9SubPlotSub", "v9ProjPlotSub", "v9ProjFoot", "v9CadenceSub", "v9CadenceFoot", "v9BillingBody", "v9BillingSub", "v9BillingFoot", "v9WireSub", "v9HealthSummary", "v9PeriodTriggerLabel", "v9ErrorsCard", "v9EfficiencyCard"].forEach((id) => { const el = document.getElementById(id); if (el) el.innerHTML = ""; });
    const inp = document.getElementById("v9PassInput"); if (inp) { inp.value = ""; inp.removeAttribute?.("aria-invalid"); }
    resetUnlockBtn();
    const statusEl = document.getElementById("v9AuthStatus"); if (statusEl) statusEl.textContent = reasonMsg || "";
    syncActiveProjChip(null); V9.syncUrlState?.(); updateVisibility();
    getPasskeys()?.syncPasskeyButton?.();
  }

  function hydrateUnlocked(arg1, arg2) {
    st.demoMode = false;
    try { localStorage.removeItem("nexus_demo_mode"); } catch (_e) {}
    V9.syncUrlState?.(); updateVisibility();
    if (isLiveAuth()) { V9.Notifications?.hydrateFromBootAuth?.(); V9.Notifications?.startSSE?.(); V9.Notifications?.handlePendingDeepLink?.(); }
    const statsOpts = (arg2 && typeof arg2 === "object") ? arg2 : (arg1 && typeof arg1 === "object" && ("refresh" in arg1 || "forceFresh" in arg1) ? arg1 : {});
    return loadStats(statsOpts).then((ok) => { if (ok && isLiveAuth()) initActiveSurface(); return ok; });
  }

  function focusAuthTarget() {
    const pass = document.getElementById("v9PassInput");
    if (pass && !pass.classList?.contains("hidden") && !pass.hidden) { pass.focus?.(); return; }
    const pk = document.getElementById("v9PasskeyUnlockBtn");
    if (pk && !pk.classList?.contains("hidden") && !pk.hidden && pk.style?.display !== "none" && !pk.disabled) { pk.focus?.(); return; }
    document.getElementById("v9PreviewDemoBtn")?.focus?.();
  }

  async function onEarlyUnlock(arg) {
    const isObj = Boolean(arg && typeof arg === "object"), isStr = typeof arg === "string" && Boolean(arg.trim());
    if ((!isObj && !isStr) || (isObj && arg.ok === false)) return false;
    clearLegacyPassphrase();
    st.sessionUnlocked = true; st.authMethod = (isObj && arg.auth_method) || "recovery_password"; st.passphrase = "";
    return hydrateUnlocked();
  }

  V9.handleUnauthorized = lockAndReset; V9.onEarlyUnlock = onEarlyUnlock; V9.openProjectAnalytics = openProjectAnalytics;
  V9.lockDashboard = (reasonMsg) => { lockAndReset(reasonMsg || ""); focusAuthTarget(); };
  V9.hydrateUnlocked = hydrateUnlocked;
  if (window.V9 && window.V9 !== V9) { window.V9.lockDashboard = V9.lockDashboard; window.V9.hydrateUnlocked = hydrateUnlocked; }

  async function ensureWorkspaceTree(force) {
    if (st.demoMode && V9.DemoAdapter) {
      if (!st.wsTree || force) { st.wsTree = V9.DemoAdapter.getDemoWorkspaceTree(); V9.Workspace?.updateSessionCountBadges(st.wsTree); }
      return st.wsTree;
    }
    if (!force && st.wsTree) return st.wsTree;
    if (!force && st.wsTreePending) return st.wsTreePending;
    if (!isLiveAuth()) return null;
    st.wsTreePending = V9.apiFetch("/web/api/workspace/tree?include_captures=0").then((t) => {
      if (!isLiveAuth() || st.demoMode) return null;
      st.wsTree = t; storePassphrase();
      V9.Workspace?.updateSessionCountBadges(t);
      return t;
    }).catch((err) => {
      if (err && (err.status === 401 || err.status === 403)) lockAndReset("Session locked — sign in to continue.");
      return null;
    }).finally(() => { st.wsTreePending = null; });
    return st.wsTreePending;
  }

  function openProjectAnalytics(pid) {
    st.soloProject = pid || ""; st.soloModel = ""; st.soloSubagent = "";
    V9.syncUrlState?.(); st.surfaceView = "analytics"; updateVisibility(); resetScrollTop(); loadStats();
  }

  async function openSessionWorkspace(sid) {
    if (!sid) return;
    st.selectedSession = sid; st.surfaceView = "workspace";
    V9.syncUrlState?.(); updateVisibility(); resetScrollTop();
    if (V9.Workspace) {
      await V9.Workspace.initWorkspace();
      if (st.selectedSession !== sid || st.surfaceView !== "workspace") return;
      if (!st.bucket || st.bucket.conversation_id !== sid) await V9.Workspace.selectSession(sid);
    }
  }

  async function openProjectWorkspace(pid, explicitSid) {
    let sid = explicitSid || "";
    if (!sid && st.bundle && V9.ProjectView) sid = V9.ProjectView.latestProjectSessionId(V9.ProjectView.findProjectInBundle(st.bundle, pid));
    if (!sid) {
      const tree = await ensureWorkspaceTree(false);
      if (tree && V9.Workspace?.pickLatestSessionId) sid = V9.Workspace.pickLatestSessionId(tree, pid);
    }
    if (sid) return openSessionWorkspace(sid);
    st.soloProject = pid || st.soloProject;
    switchSurface("workspace");
  }

  function clearProjectScope() { if (st.soloProject || st.surfaceView !== "analytics") openProjectAnalytics(""); }

  const appActions = { openProjectAnalytics, openProjectWorkspace, openSessionWorkspace, clearProjectScope, ensureWorkspaceTree, reloadStats: loadStats };

  function isDemoPresetAvailable(tf, hm) {
    if (!st.demoMode) return true;
    if (V9.DemoAdapter?.isPresetAvailable) return V9.DemoAdapter.isPresetAvailable(tf, hm);
    return (tf === "month" && hm === "to_date") || (tf === "quarter" && hm === "rolling") || (tf === "year" && (hm === "to_date" || hm === "rolling"));
  }

  function syncControlButtons() {
    document.querySelectorAll(".v9-period-opt[data-v9-tf]").forEach((btn) => {
      const tf = btn.getAttribute("data-v9-tf") || "month", hm = btn.getAttribute("data-v9-mode") || "to_date";
      const avail = isDemoPresetAvailable(tf, hm);
      btn.disabled = !avail; btn.setAttribute("aria-disabled", String(!avail));
      if (!avail) btn.title = "Unlock live workstation for this window"; else btn.removeAttribute("title");
      const active = avail && st.offset === 0 && tf === st.timeframe && hm === st.mode;
      btn.setAttribute("aria-checked", String(active)); btn.classList.toggle("is-active", active);
    });
    document.querySelectorAll("[data-v9-metric]").forEach((b) => b.setAttribute("aria-pressed", String(b.getAttribute("data-v9-metric") === st.metric)));
    document.getElementById("v9PeriodTodayBtn")?.classList.toggle("hidden", st.offset === 0);
    const prevBtn = document.getElementById("v9PrevPeriodBtn"), nextBtn = document.getElementById("v9NextPeriodBtn");
    const bounds = st.demoMode && V9.DemoAdapter ? V9.DemoAdapter.getDemoBounds(st.timeframe, st.mode, st.offset) : null;
    if (prevBtn) prevBtn.disabled = bounds ? !bounds.canPrev : false;
    if (nextBtn) nextBtn.disabled = bounds ? !bounds.canNext : st.offset >= 0;
  }

  function renderBundle(b) {
    if (!b) return;
    st.bundle = b;
    const totalSess = b.project_hierarchy && b.project_hierarchy.total_sessions_count;
    const wsBadge = document.getElementById("v9WsCount");
    if (wsBadge && totalSess != null && !st.wsTree) wsBadge.textContent = String(totalSess);
    V9.Analytics.renderAnalytics(b, () => renderBundle(st.bundle), appActions);
    // Live Quota & Burndown renders via V9.Charts.renderAllCharts -> v9_burndown.js -> V9.LiveQuota.render.
    V9.Heatmap.renderHeatmap(b); V9.Charts.renderAllCharts(b); V9.Hierarchy.renderHierarchy(b, appActions);
    syncActiveProjChip(b); syncControlButtons();
    requestAnimationFrame(() => { if (st.bundle) V9.Charts.syncChartsOnLayout?.(st.bundle); });
  }

  const initActiveSurface = () => { if (st.surfaceView === "workspace") V9.Workspace?.initWorkspace?.(); };
  function refreshWorkspaceSignals() {
    if (!isUnlocked()) return;
    const panel = document.getElementById("v9WsNotesPanel");
    if (typeof V9.WorkspaceNotes?.loadAndRender !== "function") { V9.Workspace?.updateSignals?.(st.notesData); return; }
    Promise.resolve(V9.WorkspaceNotes.loadAndRender(panel)).then((data) => {
      if (data && data.locked !== true) st.notesData = data;
      V9.Workspace?.updateSignals?.(data && data.locked !== true ? data : st.notesData);
    }).catch(() => {});
  }

  function prefetchBootAndPacer(seq, force) {
    if (!isLiveAuth() || st.demoMode || typeof V9.apiFetch !== "function") return;
    if (!bootFetched || force) {
      bootFetched = true;
      V9.apiFetch(force ? "/web/api/boot?refresh=1" : "/web/api/boot").then((bootDoc) => {
        if (!bootDoc || !isLiveAuth() || st.demoMode) return;
        st.bootDoc = bootDoc;
        const fromBoot = !st.bundle && seq === statsSeq;
        if (fromBoot) V9.Analytics?.renderBootSummary?.(bootDoc);
        const dotRes = V9.AboutModal?.syncUpdateDot?.(bootDoc);
        const markBoot = () => { if (fromBoot && !st.bundle && seq === statsSeq && (st.releaseInfo || bootDoc.version_info || V9.Analytics?.renderBootSummary)) st.releaseInfo = { ...(st.releaseInfo || bootDoc.version_info || {}), _fromBootSummary: true }; };
        markBoot();
        if (dotRes && typeof dotRes.then === "function") dotRes.then(markBoot).catch(() => {});
      }).catch(() => {});
    }
    const periodSig = [st.timeframe, st.mode, st.offset, st.anchorDate || ""].join("|"), periodChanged = periodSig !== lastPacerPeriodSig;
    if ((!st.pacerData || force || periodChanged) && typeof V9.LiveQuota?.ensurePacerLoaded === "function") { lastPacerPeriodSig = periodSig; V9.LiveQuota.ensurePacerLoaded(Boolean(force || periodChanged)); }
  }

  async function loadStats(opts = {}) {
    const seq = ++statsSeq, authStatus = document.getElementById("v9AuthStatus"), boot = getAuthBoot();
    if (st.demoMode) {
      st.pacerData = null; lastPacerPeriodSig = ""; setUpdatingHint(false);
      const b = V9.DemoAdapter.getDemoStatsBundle(st.timeframe, st.mode, st.offset, st.soloProject || "");
      if (b && seq === statsSeq) { updateVisibility(); renderBundle(b); V9.AboutModal?.syncUpdateDot?.(); refreshWorkspaceSignals(); return true; }
      return false;
    }
    const forceClientSkip = Boolean(opts && (opts.refresh === true || opts.forceFresh));
    const forceServerRefresh = Boolean(opts && opts.refresh === true);
    const cacheKey = boot?.buildStatsKey?.({ timeframe: st.timeframe, horizon_mode: st.mode, offset: st.offset, project_id: st.soloProject || "", anchor_date: st.anchorDate || "" }) || "";
    const cached = isLiveAuth() && !forceClientSkip && cacheKey ? boot?.readWarmStats?.(cacheKey) : null;
    if (cached) { if (authStatus) authStatus.textContent = ""; updateVisibility(); renderBundle(cached); setUpdatingHint(true); }
    else setUpdatingHint(Boolean(forceClientSkip && st.bundle));
    prefetchBootAndPacer(seq, forceServerRefresh);
    try {
      const q = new URLSearchParams({ timeframe: st.timeframe, horizon_mode: st.mode, offset: String(st.offset), include_ascii: "0" });
      if (st.soloProject) q.set("project_id", st.soloProject); else q.set("compact_sessions", "1");
      if (st.anchorDate) q.set("anchor_date", st.anchorDate);
      if (forceServerRefresh) q.set("refresh", "1");
      const b = await V9.apiFetch(`/web/api/stats?${q.toString()}`);
      if (seq !== statsSeq) return false;
      if (authStatus) authStatus.textContent = "";
      storePassphrase();
      if (b && cacheKey && isLiveAuth()) boot?.writeWarmStats?.(cacheKey, b);
      setUpdatingHint(false); resetUnlockBtn(); updateVisibility(); renderBundle(b);
      if (V9.CatalogBanner?.refreshStatusOnce) V9.CatalogBanner.refreshStatusOnce(b, () => loadStats());
      refreshWorkspaceSignals();
      return true;
    } catch (err) {
      if (seq !== statsSeq) return false;
      setUpdatingHint(false); resetUnlockBtn();
      if (err.status === 401 || err.status === 403) lockAndReset("Invalid or locked passphrase. Try again or preview Demo.");
      else {
        if (!st.bundle && !st.sessionUnlocked) { st.passphrase = ""; st.authMethod = ""; }
        if (authStatus) authStatus.textContent = `Stats unavailable: ${err.message}`;
        V9.showToast?.(`Stats unavailable: ${err.message}`); updateVisibility();
      }
      return false;
    }
  }

  function switchSurface(target) {
    const raw = String(target || "").trim().toLowerCase(), wantsNotes = raw === "notes" || raw === LEGACY_NOTES_TOKEN;
    const next = (raw === "workspace" || raw === "workspaces" || wantsNotes) ? "workspace" : "analytics";
    if (wantsNotes) { if (V9.WorkspacesState?.setWsSubView) V9.WorkspacesState.setWsSubView("notes"); else st.wsSubView = "notes"; }
    st.surfaceView = next;
    const diffDlg = document.getElementById("v9CatalogDiffDialog"); if (diffDlg && diffDlg.open) diffDlg.close();
    if (next !== "analytics") {
      V9.LiveQuota?.setAdvisorOpen?.(false, false); V9.QuotaCards?.setIdePopoverOpen?.(false, false); V9.ErrorsDrawer?.close?.();
      const limDlg = document.getElementById("v9BudgetLimitsDialog"); if (limDlg && limDlg.open) limDlg.close();
    }
    if (next !== "workspace") ["v9CapturesDialog", "v9LightboxDialog", "v9UploadDialog", "sheetExportDialog"].forEach((id) => { const d = document.getElementById(id); if (d && d.open) d.close(); });
    V9.syncUrlState?.(); updateVisibility(); resetScrollTop();
    if (!isUnlocked()) return;
    if (next === "workspace") V9.Workspace?.initWorkspace?.();
    else if (next === "analytics" && st.bundle) requestAnimationFrame(() => { if (st.bundle) { V9.Heatmap.renderHeatmap(st.bundle); V9.Charts.renderAllCharts(st.bundle); V9.Charts.syncChartsOnLayout?.(st.bundle); } });
  }

  function closeNoticePopover(restoreFocus) {
    const pop = document.getElementById("v9NoticePopover");
    if (!pop || pop.classList.contains("hidden")) return;
    if (V9.CatalogBanner?.closePopover) { V9.CatalogBanner.closePopover(restoreFocus); return; }
    pop.classList.add("hidden");
    const btn = document.getElementById("v9NoticeBtn"); btn?.setAttribute?.("aria-expanded", "false"); if (restoreFocus) btn?.focus?.();
  }

  function bindHeaderEvents() {
    document.getElementById("v9TabAnalytics")?.addEventListener("click", () => switchSurface("analytics"));
    document.getElementById("v9TabWorkspace")?.addEventListener("click", () => switchSurface("workspace"));
    document.getElementById("v9BrandLink")?.addEventListener("click", (e) => { e.preventDefault(); clearProjectScope(); });
    document.getElementById("v9ResetProjBtn")?.addEventListener("click", () => clearProjectScope());
    document.getElementById("v9LockBtn")?.addEventListener("click", async () => {
      const wasLive = isLiveAuth() && !st.demoMode;
      if (wasLive && getPasskeys()?.logoutSession) await getPasskeys().logoutSession(true);
      else { lockAndReset(""); getPasskeys()?.probeAuthStatus?.(); }
      focusAuthTarget();
    });
    V9.initTabsA11y(document.querySelector('[role="tablist"]'), (tab) => switchSurface(tab.id === "v9TabWorkspace" ? "workspace" : "analytics"));
    function closePeriodPopover(restoreFocus) {
      const pBtn = document.getElementById("v9PeriodPickerBtn"), pPop = document.getElementById("v9PeriodPopover");
      if (!pPop || pPop.classList.contains("hidden")) return;
      pPop.classList.add("hidden"); pPop.style.removeProperty("inset-inline-start"); pPop.style.removeProperty("inset-inline-end");
      pBtn?.setAttribute("aria-expanded", "false"); if (restoreFocus) pBtn?.focus();
    }
    function openPeriodPopover(focusItem) {
      const pBtn = document.getElementById("v9PeriodPickerBtn"), pPop = document.getElementById("v9PeriodPopover");
      if (!pPop || !pBtn) return;
      pPop.style.removeProperty("inset-inline-start"); pPop.style.removeProperty("inset-inline-end");
      pPop.classList.remove("hidden"); pBtn.setAttribute("aria-expanded", "true");
      const r = pPop.getBoundingClientRect(), parentLeft = pPop.parentElement ? pPop.parentElement.getBoundingClientRect().left : 0;
      if (r.left < 12) { pPop.style.insetInlineEnd = "auto"; pPop.style.insetInlineStart = `${Math.ceil(12 - parentLeft)}px`; }
      const r2 = pPop.getBoundingClientRect();
      if (r2.right > window.innerWidth - 12) pPop.style.insetInlineStart = `${parseFloat(pPop.style.insetInlineStart || "0") - Math.ceil(r2.right - (window.innerWidth - 12))}px`;
      if (focusItem) {
        const enabled = Array.from(pPop.querySelectorAll(".v9-period-opt")).filter((el) => !el.disabled);
        (enabled.find((el) => el.getAttribute("aria-checked") === "true") || enabled[0])?.focus();
      }
    }
    document.addEventListener("click", (e) => {
      const pWrap = document.getElementById("v9PeriodWrap"), nWrap = document.getElementById("v9NoticeWrap");
      if (pWrap && typeof pWrap.contains === "function" && !pWrap.contains(e.target)) closePeriodPopover(false);
      if (nWrap && typeof nWrap.contains === "function" && !nWrap.contains(e.target)) closeNoticePopover(false);
    });
    document.addEventListener("keydown", (e) => {
      if (!document.querySelector("dialog[open]") && e.key === "Escape") { closePeriodPopover(true); closeNoticePopover(true); }
    });
    V9._periodPopover = { openPeriodPopover, closePeriodPopover };
  }

  function bindAuthEvents() {
    const unlockForm = document.getElementById("v9UnlockForm"), unlockBtns = getUnlockButtons(unlockForm);
    let fallbackBusy = false;
    if (window.V9AuthBoot?.bindUnlockForm) window.V9AuthBoot.bindUnlockForm(unlockForm);
    else {
      const submitFallback = async (e) => {
        e?.preventDefault?.(); if (fallbackBusy) return;
        const passEl = document.getElementById("v9PassInput"), pass = passEl?.value?.trim?.() || "";
        if (!pass) {
          passEl?.setAttribute?.("aria-invalid", "true"); passEl?.focus?.();
          const sEl = document.getElementById("v9AuthStatus"); if (sEl) sEl.textContent = "Enter your recovery password to sign in.";
          return;
        }
        fallbackBusy = true;
        unlockBtns.forEach((b) => { b.disabled = true; b.setAttribute?.("aria-busy", "true"); b.textContent = "Unlocking..."; });
        st.passphrase = pass;
        try { await hydrateUnlocked(); } finally { fallbackBusy = false; resetUnlockBtn(); }
      };
      unlockForm?.addEventListener("submit", submitFallback);
      unlockBtns.forEach((b) => b.addEventListener("click", (e) => { if (!unlockForm || typeof unlockForm.requestSubmit !== "function") submitFallback(e); }));
    }
    document.getElementById("v9PreviewDemoBtn")?.addEventListener("click", () => {
      clearLegacyPassphrase();
      if (typeof window !== "undefined") window.__V9_EARLY_AUTH = null;
      setUpdatingHint(false); st.passphrase = ""; st.sessionUnlocked = false; st.authMethod = ""; st.demoMode = true; st.offset = 0; st.pacerData = null; lastPacerPeriodSig = "";
      if (!isDemoPresetAvailable(st.timeframe, st.mode)) { st.timeframe = "month"; st.mode = "to_date"; }
      try { localStorage.setItem("nexus_demo_mode", "1"); } catch (_e) {}
      V9.syncUrlState?.(); loadStats().then((ok) => { if (ok) initActiveSurface(); });
    });
    document.getElementById("v9RefreshStatsBtn")?.addEventListener("click", () => loadStats({ refresh: true }));
  }

  function bindAnalyticsAndAuthEvents() {
    bindAuthEvents();
    const pBtn = document.getElementById("v9PeriodPickerBtn"), pPop = document.getElementById("v9PeriodPopover");
    pBtn?.addEventListener("click", (e) => {
      e.stopPropagation();
      if (!pPop || pPop.classList.contains("hidden")) V9._periodPopover?.openPeriodPopover(e.detail === 0);
      else V9._periodPopover?.closePeriodPopover(false);
    });
    pBtn?.addEventListener("keydown", (e) => { if (e.key === "ArrowDown") { e.preventDefault(); V9._periodPopover?.openPeriodPopover(true); } });
    pPop?.addEventListener("keydown", (e) => {
      const opts = Array.from(pPop.querySelectorAll(".v9-period-opt")).filter((el) => !el.disabled), idx = opts.indexOf(document.activeElement);
      if (!opts.length) return;
      if (e.key === "ArrowDown") { e.preventDefault(); opts[(idx + 1) % opts.length].focus(); }
      else if (e.key === "ArrowUp") { e.preventDefault(); opts[(idx - 1 + opts.length) % opts.length].focus(); }
      else if (e.key === "Home") { e.preventDefault(); opts[0].focus(); }
      else if (e.key === "End") { e.preventDefault(); opts[opts.length - 1].focus(); }
      else if (e.key === "Tab") V9._periodPopover?.closePeriodPopover(false);
    });
    document.querySelectorAll(".v9-period-opt[data-v9-tf]").forEach((opt) => opt.addEventListener("click", (e) => {
      if (opt.disabled) return;
      st.timeframe = opt.getAttribute("data-v9-tf") || "month"; st.mode = opt.getAttribute("data-v9-mode") || "to_date"; st.offset = 0;
      V9.persistAnalyticsSpan?.(st.timeframe, st.mode); V9.syncUrlState?.();
      V9._periodPopover?.closePeriodPopover(e.detail === 0); loadStats();
    }));
    document.getElementById("v9PeriodTodayBtn")?.addEventListener("click", () => { st.offset = 0; loadStats(); });
    document.getElementById("v9PrevPeriodBtn")?.addEventListener("click", () => { st.offset -= 1; loadStats(); });
    document.getElementById("v9NextPeriodBtn")?.addEventListener("click", () => { if (st.offset < 0) { st.offset += 1; loadStats(); } });
    document.querySelectorAll("[data-v9-metric]").forEach((b) => b.addEventListener("click", () => { st.metric = b.getAttribute("data-v9-metric") || "steps"; if (st.bundle) renderBundle(st.bundle); }));
    document.getElementById("v9HeatWeeksBtn")?.addEventListener("click", () => { st.heatPinned = true; st.heatWeeks = st.heatWeeks <= 26 ? 53 : 26; if (st.bundle) V9.Heatmap.renderHeatmap(st.bundle); });
    let lastDesktopRail = window.innerWidth >= 1100, resizeRailTimer = null;
    window.addEventListener("resize", () => {
      const nowMob = window.innerWidth <= 639;
      if (nowMob !== lastMobileHeat) { lastMobileHeat = nowMob; if (!st.heatPinned) st.heatWeeks = nowMob ? 26 : 53; if (st.bundle) V9.Heatmap.renderHeatmap(st.bundle); }
      const nowDesktop = window.innerWidth >= 1100;
      if (nowDesktop !== lastDesktopRail) { lastDesktopRail = nowDesktop; V9.Hierarchy?.syncRailLayout?.(); }
      else { clearTimeout(resizeRailTimer); resizeRailTimer = setTimeout(() => V9.Hierarchy?.syncRailLayout?.(), 80); }
      if (st.bundle && st.surfaceView === "analytics") V9.Charts.scheduleRealign();
      if (isUnlocked() && V9.Workspace?.syncResponsiveMode) V9.Workspace.syncResponsiveMode();
    });
  }

  function handleDeepLink() {
    const p = V9.urlParams, view = (p.get("view") || "").trim().toLowerCase();
    const sub = (p.get("subview") || p.get("sub") || p.get("tab") || "").trim().toLowerCase();
    const hash = String(window.location.hash || "").trim().toLowerCase();
    const sess = /^[a-zA-Z0-9_-]{1,64}$/.test(p.get("session") || "") ? p.get("session") : "";
    const proj = /^[a-zA-Z0-9._-]{1,96}$/.test(p.get("project") || "") ? p.get("project") : "";
    if (proj) st.soloProject = proj;
    const artifact = p.get("artifact") || "", t = p.get("t"), sig = p.get("sig");
    const scopeParam = p.get("scope") || (sess ? ["brain", sess].join(":") : "");
    const wantsNotes = view === LEGACY_NOTES_TOKEN || view === "notes" || hash === `#${LEGACY_NOTES_TOKEN}` || hash === "#notes" || sub === "notes";
    if (wantsNotes || view === "workspace" || view === "workspaces" || sess || hash === "#workspace" || hash === "#workspaces") st.surfaceView = "workspace";
    if (wantsNotes) { if (V9.WorkspacesState?.setWsSubView) V9.WorkspacesState.setWsSubView("notes"); else st.wsSubView = "notes"; }
    if (sess) st.selectedSession = sess;
    if (artifact) {
      if (!isUnlocked() && t && sig && scopeParam && V9.Lightbox) {
        const encArt = artifact.split("/").map(encodeURIComponent).join("/");
        const mUrl = `${V9.getBasePath()}/web/media/${encodeURIComponent(t)}/${encodeURIComponent(sig)}/${encodeURIComponent(scopeParam).replace(/%3A/gi, ":")}/${encArt}`;
        V9.Lightbox.openSingle([{ name: artifact.split("/").pop(), signed_url: mUrl }], 0);
      } else { st.pendingArtifact = artifact; }
    }
    const leaseReq = /^[a-zA-Z0-9_-]{1,64}$/.test(p.get("lease_request") || "") ? p.get("lease_request") : "";
    if (leaseReq) V9.Notifications?.handleDeepLinkLease?.(leaseReq);
  }

  function reconcileBootAuth() {
    const pk = getPasskeys();
    if (typeof pk?.probeAuthStatus !== "function") return;
    Promise.resolve(pk.probeAuthStatus((info) => { if (info?.authenticated) { st.sessionUnlocked = true; st.authMethod = info.auth_method || st.authMethod || "passkey_session"; } })).then((info) => {
      if (st.sessionUnlocked && info && !info.error && !info.demo && !st.demoMode && !st.passphrase && (info.unlocked === false || (info.ok === true && info.authenticated === false))) lockAndReset("Session locked — sign in to continue.");
    }).catch(() => {});
  }

  if (V9.applyAppearance) V9.applyAppearance(st.appearance, st.theme === "paper" || st.theme === "dark-paper"); else V9.applyTheme(st.theme);
  V9.applyPalette?.(st.palette); V9.applyDensity(st.density); V9.registerServiceWorker?.(); V9.bindDialogLightDismiss();
  V9.Hierarchy.wireRailEvents(appActions); bindHeaderEvents(); bindAnalyticsAndAuthEvents();
  V9.CatalogBanner?.bindEvents?.(); V9.BudgetLimits?.bindEvents?.(); V9.Settings?.bindEvents?.(); V9.AboutModal?.bindEvents?.();
  if (!V9.AuthBoot && typeof window !== "undefined" && window.V9AuthBoot) { V9.AuthBoot = window.V9AuthBoot; if (window.V9 && !window.V9.AuthBoot) window.V9.AuthBoot = V9.AuthBoot; }
  V9.AuthBoot?.purgeStaleStatsCaches?.();
  const earlyAuth = typeof window !== "undefined" ? window.__V9_EARLY_AUTH : null;
  if (earlyAuth?.unlocked && earlyAuth.passphrase) { st.passphrase = earlyAuth.passphrase; st.demoMode = false; localStorage.removeItem("nexus_demo_mode"); V9.syncUrlState?.(); }
  handleDeepLink();
  const onVisualChange = () => { if (st.bundle && st.surfaceView === "analytics") requestAnimationFrame(() => renderBundle(st.bundle)); };
  const onDisplayPrefsChange = () => {
    if (st.bundle) renderBundle(st.bundle);
    else if (st.bootDoc) V9.QuotaCards?.renderBootSummary?.(st.bootDoc, st.metric || "steps");
  };
  window.addEventListener("hashchange", () => {
    const h = String(window.location.hash || "").trim().toLowerCase();
    switchSurface(h === "#notes" || h === `#${LEGACY_NOTES_TOKEN}` ? "notes" : (h === "#workspace" || h === "#workspaces" ? "workspace" : "analytics"));
  });
  window.addEventListener("v9-theme-changed", onVisualChange); window.addEventListener("v9-palette-changed", onVisualChange);
  window.addEventListener("v9-display-prefs-changed", onDisplayPrefsChange);
  updateVisibility();
  if (isUnlocked()) {
    if (isLiveAuth()) {
      hydrateUnlocked({ forceFresh: Boolean(V9.AuthBoot?.isReloadNavigation?.()) });
      if (st.sessionUnlocked && (st.authBoot?.unlocked || st.authBoot?.session_unlocked || !st.passphrase)) reconcileBootAuth();
    } else loadStats().then((ok) => { if (ok && isUnlocked()) initActiveSurface(); });
  } else {
    if (!st.sessionUnlocked && !st.demoMode) getPasskeys()?.syncPasskeyButton?.(Boolean(st.hasPasskeys || st.authBoot?.has_passkeys));
    getPasskeys()?.probeAuthStatus?.((info) => {
      if ((info?.authenticated || info?.unlocked) && !st.bundle) { st.sessionUnlocked = true; st.authMethod = info.auth_method || "passkey_session"; hydrateUnlocked({ forceFresh: Boolean(V9.AuthBoot?.isReloadNavigation?.()) }); }
    });
  }
})();
