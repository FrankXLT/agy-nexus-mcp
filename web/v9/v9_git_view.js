/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 -- Git Wave Cockpit Controller: Home Rollup, Filters, Split Panes & Lifecycle */
((global) => {
  "use strict";
  const root = global && global.window ? global.window : global;
  const V9 = (root.AgyV9 = root.AgyV9 || root.V9 || {});
  if (!root.V9) root.V9 = V9;

  const lsGetDrawerPinned = () => {
    try { const vw = typeof root.innerWidth === "number" ? root.innerWidth : 0; return (!vw || vw >= 1440) && typeof localStorage !== "undefined" && localStorage.getItem("nexus_v9_git_drawer_pinned") === "1"; }
    catch (_) { return false; }
  };
  const lsSetDrawerPinned = (val) => { try { if (typeof localStorage !== "undefined") localStorage.setItem("nexus_v9_git_drawer_pinned", val ? "1" : "0"); } catch (_) {} };

  const INITIAL_STATE = () => ({
    host: null, projectId: "", repos: [], selectedRepoId: "", selectedWorktreeId: "",
    model: null, branchRef: "all", ownerMode: "all", statusFilter: "all", searchQuery: "",
    commitLimit: 15, wrapDiff: false, selectedNodeId: "",
    diffScope: "unstaged", selectedPath: "", diff: null, commitFiles: null,
    diffLoading: false, diffError: "", mobilePane: "graph",
    filesCollapsed: false, railOpen: false, drawerPinned: lsGetDrawerPinned(), railOpenSource: "",
    homeFilter: "all",
    lastTriggerEl: null, lastTriggerNodeId: "", loadSeq: 0, diffSeq: 0, lastDirtyKey: "",
  });
  const GENERATED_FILE_RE = /^(?:.*\/)?(?:demo_snapshot\.js|bundle_manifest\.json|.*(?:\.min\.(?:js|css)|_bundle\.\w+|\.map))$|\/dist\//i;
  let vs = INITIAL_STATE();

  function el(tag, cls, text, attrs) {
    const n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text != null) n.textContent = String(text);
    if (attrs) Object.keys(attrs).forEach((k) => { if (attrs[k] != null) n.setAttribute(k, String(attrs[k])); });
    return n;
  }

  const clearEl = (n) => { if (!n) return; if (typeof n.replaceChildren === "function") n.replaceChildren(); else while (n.firstChild) n.removeChild(n.firstChild); };
  const getHost = (explicit) => explicit || (vs.host && vs.host.isConnected !== false ? vs.host : null) || (typeof document !== "undefined" ? document.getElementById("v9GitHost") : null);
  const setMobilePaneAttr = (host, pane) => { const h = host || getHost(); h?.querySelector?.(".v9-git-stage")?.setAttribute("data-mobile-pane", pane); h?.querySelector?.(".v9-git-split")?.setAttribute("data-mobile-pane", pane); };
  const isVisible = (n) => { if (!n || n.isConnected === false) return false; if (typeof getComputedStyle !== "function") return true; for (let c = n; c && c.nodeType === 1; c = c.parentElement) { const s = getComputedStyle(c); if (s && (s.display === "none" || s.visibility === "hidden")) return false; } return true; };

  function syncDirtyBadge(count) {
    const n = Math.max(0, Number(count || 0)), key = `${vs.projectId}:${n}`;
    if (key === vs.lastDirtyKey) return;
    vs.lastDirtyKey = key;
    if (typeof V9.CockpitNav?.updateGitBadgeCount === "function") V9.CockpitNav.updateGitBadgeCount(n, vs.projectId);
    else V9.setGitDirtyCount?.(n);
    if (typeof document === "undefined") return;
    const targets = [...["v9BadgeGit", "v9BnavBadgeGit"].map((id) => document.getElementById(id)), ...Array.from(document.querySelectorAll?.(".v9-git-nav-badge") || [])];
    targets.forEach((b) => { if (b) { b.textContent = String(n); b.setAttribute("data-count", String(n)); b.classList?.toggle?.("hidden", n <= 0); } });
  }

  function countActiveScopedBranches(model) {
    if (!model) return 0;
    const active = new Set(), isHotSt = (st) => ["RUNNING", "IN_WORK", "STAGED"].includes(String(st || "").toUpperCase());
    (model.uncommitted_nodes || []).forEach((n) => { if (Number(n?.dirty_count || 0) > 0 || isHotSt(n?.status || n?.attribution?.status)) active.add(String(n.branch || n.worktree_id || (n.lane ?? n.node_id ?? ""))); });
    (model.worktrees || []).forEach((w) => { if (Number(w?.dirty_count ?? w?.uncommitted?.dirty_files_total ?? 0) > 0) active.add(String(w.branch || w.worktree_id || "")); });
    (model.branches || []).forEach((b) => { if ((b.sessions || []).some((s) => isHotSt(s?.status))) active.add(String(b.name || b.ref || (b.lane ?? ""))); });
    (model.lanes || []).forEach((ln) => { if (Number(ln?.dirty_count || 0) > 0 || isHotSt(ln?.status)) active.add(String(ln.name || (ln.id ?? ""))); });
    active.delete("");
    if (active.size > 0) return Math.min(99, active.size);
    return Number(model?.status?.counts?.total ?? model?.repo?.summary?.dirty_count ?? 0) > 0 ? 1 : 0;
  }

  function dedupeRepos(list) {
    const seen = new Set(), out = [];
    (Array.isArray(list) ? list : []).forEach((r) => {
      if (!r || typeof r !== "object") return;
      const pid = String(r.project_id || "").trim().toLowerCase(), slug = String(r.slug || r.repo_slug || r.repo_id || "").trim().toLowerCase(), rid = String(r.repo_id || "").trim().toLowerCase();
      const key = (pid || slug) ? `${pid}::${slug || rid}` : rid;
      if (key && !seen.has(key)) { seen.add(key); out.push(r); }
    });
    return out;
  }

  function renderAuthCard(host, msg) {
    V9.GitRail?.destroy?.(); clearEl(host);
    const stage = el("div", "v9-git-stage"), card = el("div", "v9-git-stats-card");
    card.append(el("h3", "v9-git-stats-title", "Sign in / Unlock to view live Git repositories"), el("div", "v9-git-notice-banner", msg || "Authentication is required to inspect live Git repositories and diffs."));
    stage.appendChild(card); host.appendChild(stage);
  }

  function inspectProjectGit(repo) {
    const pid = String(repo?.project_id || repo?.repo_id || "").trim();
    if (!pid) return;
    vs.selectedRepoId = String(repo?.repo_id || pid);
    if (typeof V9.selectProjectScope === "function") { V9.selectProjectScope(pid, { view: "git" }); return; }
    if (V9.CockpitNav?.VALID_VIEWS?.has?.("git") && typeof V9.CockpitNav?.selectProjectScope === "function") { V9.CockpitNav.selectProjectScope(pid, { view: "git" }); return; }
    V9.state = Object.assign(V9.state || {}, { soloProject: pid, selectedProjectId: pid, cockpitView: "git" });
    V9.syncUrlState?.(); init(vs.host);
  }

  function partitionRollupRepos(repos) {
    const modalProjs = typeof V9.ProjectsModal?.collectProjects === "function" ? V9.ProjectsModal.collectProjects(V9.state?.bundle, V9.state?.wsTree, V9.state?.notesData) : [];
    const modalIds = new Set(), modalSlugs = new Set();
    (Array.isArray(modalProjs) ? modalProjs : []).forEach((p) => {
      const pid = String(p?.project_id || "").trim().toLowerCase(), sl = String(p?.slug || p?.repo_slug || "").trim().toLowerCase();
      if (pid) modalIds.add(pid); if (sl) modalSlugs.add(sl);
    });
    const matchesModal = (r) => Boolean((r?.project_id && modalIds.has(String(r.project_id).trim().toLowerCase())) || modalSlugs.has(String(r?.slug || r?.repo_slug || r?.repo_id || "").trim().toLowerCase()));
    const isExplicitSib = (r) => r?.is_registered === false || String(r?.project_id || "").startsWith("ws:");
    const isExplicitReg = (r) => r?.is_registered === true && !String(r?.project_id || "").startsWith("ws:");
    const overlap = modalIds.size || modalSlugs.size ? repos.filter((r) => !isExplicitSib(r) && matchesModal(r)).length : 0;
    const filterByModal = Array.isArray(modalProjs) && modalProjs.length > 0 && overlap >= 3;
    const primaryRepos = [], siblingRepos = [];
    repos.forEach((r) => ((isExplicitSib(r) || (!isExplicitReg(r) && filterByModal && !matchesModal(r))) ? siblingRepos : primaryRepos).push(r));
    return { primaryRepos, siblingRepos };
  }

  const isHotRepo = (r) => Number(r?.summary?.dirty_count || 0) > 0 || Number(r?.summary?.active_sessions_count || 0) > 0;
  function sortRepos(list, getTitle) {
    return (Array.isArray(list) ? list : []).slice().sort((a, b) => {
      const sa = a?.summary || {}, sb = b?.summary || {}, da = Number(sa.dirty_count || 0), db = Number(sb.dirty_count || 0), xa = Number(sa.active_sessions_count || 0), xb = Number(sb.active_sessions_count || 0);
      return ((db > 0 || xb > 0) - (da > 0 || xa > 0)) || (db - da) || (xb - xa) || getTitle(a).localeCompare(getTitle(b), undefined, { sensitivity: "base" });
    });
  }

  function appendRepoRow(list, repo, opts) {
    const { titleCounts, getTitle } = opts, sum = repo.summary || {};
    const dirty = Number(sum.dirty_count || 0), sess = Number(sum.active_sessions_count || 0), wtCount = Number(sum.worktree_count || repo.worktrees?.length || 1);
    const row = el("button", `v9-git-repo-row${sess > 0 ? " is-active" : ""}${dirty > 0 ? " is-dirty" : ""}`, null, {
      type: "button", "data-git-inspect": String(repo.project_id || repo.repo_id || ""), "data-repo-id": String(repo.repo_id || ""),
    });
    row.addEventListener("click", () => inspectProjectGit(repo));
    const left = el("div", "v9-git-repo-left"), right = el("div", "v9-git-repo-right"), title = getTitle(repo), dupCount = titleCounts.get(title.toLowerCase()) || 0;
    const folderSub = repo.display_path ? String(repo.display_path).split("/").filter(Boolean).slice(-2).join("/") : String(repo.slug || repo.repo_id || "");
    left.appendChild(el("span", "v9-git-repo-name", title));
    if (dupCount > 1 && folderSub) left.appendChild(el("span", "v9-git-repo-sub", folderSub));
    const rawBr = sum.branch_count ?? repo.branch_count, isUnborn = Boolean(sum.unborn || repo.unborn || (rawBr != null && Number(rawBr) === 0));
    left.appendChild(isUnborn ? el("span", "v9-git-repo-branch v9-git-unborn", "No commits yet") : el("span", "v9-git-repo-branch", sum.active_branch || repo.default_branch || "main"));
    if (wtCount > 1) left.appendChild(el("span", "v9-git-repo-wt", `${wtCount} worktrees`));
    if (sess > 0) {
      const sessEl = el("span", "v9-git-repo-sess");
      sessEl.append(el("span", "v9-git-sess-dot", null, { "aria-hidden": "true" }), document.createTextNode(`${sess} ${sess === 1 ? "session" : "sessions"}`));
      right.appendChild(sessEl);
    }
    right.appendChild(dirty > 0 ? el("span", "v9-git-pill is-dirty", `${dirty} uncommitted`) : el("span", "v9-git-clean-lbl", "Clean"));
    row.append(left, right); list.appendChild(row);
  }

  function renderHomeRollup(host) {
    V9.GitRail?.destroy?.(); clearEl(host);
    vs.homeFilter = vs.homeFilter || "all";
    const stage = el("div", "v9-git-stage"), repos = (vs.repos = dedupeRepos(vs.repos)), { primaryRepos, siblingRepos } = partitionRollupRepos(repos);
    const activeDirty = primaryRepos.filter(isHotRepo).length;
    syncDirtyBadge(typeof V9.CockpitNav?.countHotPrimaryRepos === "function" ? V9.CockpitNav.countHotPrimaryRepos(repos) : activeDirty);
    const hdr = el("div", "v9-git-hdr"), hLeft = el("div", "v9-git-hdr-left"), hCtrl = el("div", "v9-git-hdr-controls");
    const repoCountTxt = `${primaryRepos.length} ${primaryRepos.length === 1 ? "repository" : "repositories"}`;
    hLeft.append(el("h2", "v9-git-hdr-title", "Git"), el("span", "v9-git-hdr-sub", primaryRepos.length ? (activeDirty > 0 ? `${repoCountTxt} \u00b7 ${activeDirty} with local changes` : `${repoCountTxt} \u00b7 all clean`) : repoCountTxt));
    const filterGrp = el("div", "va-tb-group v9-git-home-filter", null, { role: "group", "aria-label": "Filter repositories" });
    [["all", "All"], ["changes", "With Changes"]].forEach(([val, lbl]) => {
      const active = vs.homeFilter === val, btn = el("button", `va-tb-btn${active ? " is-active" : ""}`, lbl, { type: "button", "data-git-home-filter": val, "aria-pressed": String(active) });
      btn.addEventListener("click", () => {
        vs.homeFilter = val;
        filterGrp.querySelectorAll?.("[data-git-home-filter]")?.forEach?.((b) => b.setAttribute("aria-pressed", String(b.getAttribute("data-git-home-filter") === val)));
        renderHomeRollup(host || getHost());
      });
      filterGrp.appendChild(btn);
    });
    hCtrl.appendChild(filterGrp); hdr.append(hLeft, hCtrl); stage.appendChild(hdr);
    if (!repos.length) { stage.appendChild(el("div", "v9-git-diff-empty", "No Git repositories detected for this workspace.")); host.appendChild(stage); return; }
    const titleCounts = new Map(), getTitle = (r) => String(r.title || r.project_name || r.name || r.slug || r.repo_id || "").trim();
    repos.forEach((r) => { const k = getTitle(r).toLowerCase(); if (k) titleCounts.set(k, (titleCounts.get(k) || 0) + 1); });
    const onlyChanges = vs.homeFilter === "changes", shownPrimary = sortRepos(onlyChanges ? primaryRepos.filter(isHotRepo) : primaryRepos, getTitle), shownSiblings = sortRepos(onlyChanges ? siblingRepos.filter(isHotRepo) : siblingRepos, getTitle);
    if (!shownPrimary.length && !shownSiblings.length) { stage.appendChild(el("div", "v9-git-diff-empty", "No repositories with uncommitted changes or active sessions.")); host.appendChild(stage); return; }
    const buildList = (items) => { const list = el("div", "v9-git-repo-list"); items.forEach((r) => appendRepoRow(list, r, { titleCounts, getTitle })); return list; };
    if (shownPrimary.length) stage.appendChild(buildList(shownPrimary));
    if (shownSiblings.length) {
      const disc = el("details", "v9-git-sibling-disclosure");
      disc.append(el("summary", null, `Show ${shownSiblings.length} unregistered & sibling workspaces`), buildList(shownSiblings));
      stage.appendChild(disc);
    }
    host.appendChild(stage);
  }

  function openDocsForSession(sid) {
    const pid = String(V9.state?.soloProject || vs.projectId || "").trim();
    if (V9.state && sid) V9.state.selectedSession = sid;
    if (sid && typeof V9.openSessionWorkspace === "function") return V9.openSessionWorkspace(sid);
    if (typeof V9.openProjectWorkspace === "function") return V9.openProjectWorkspace(pid, sid);
    const navFn = V9.openProjectScope ? () => V9.openProjectScope(pid, "docs") : (V9.switchView ? () => V9.switchView("docs") : (V9.CockpitNav?.selectView ? () => V9.CockpitNav.selectView("docs") : null));
    if (navFn) {
      navFn();
      if (sid && V9.Workspace?.initWorkspace) Promise.resolve(V9.Workspace.initWorkspace()).then(() => V9.Workspace?.selectSession?.(sid));
      else if (sid) V9.Workspace?.selectSession?.(sid);
      return true;
    }
    if (typeof document !== "undefined") document.getElementById("v9TabDocs")?.click?.();
    return false;
  }

  function buildSelect(options, currentVal, ariaLabel, onChange) {
    const sel = el("select", "v9-git-select", null, { "aria-label": ariaLabel });
    options.forEach(([val, label]) => { const opt = el("option", null, label, { value: val }); if (val === currentVal) opt.selected = true; sel.appendChild(opt); });
    sel.value = currentVal;
    sel.addEventListener("change", () => onChange(sel.value));
    return sel;
  }

  function buildRepoSelect(model) {
    if (!Array.isArray(vs.repos) || vs.repos.length <= 1) return null;
    return buildSelect(vs.repos.map((r) => {
      const sub = r.display_path ? String(r.display_path).split("/").filter(Boolean).slice(-1)[0] : "", lbl = r.title || r.project_name || r.name || r.slug || r.repo_id;
      return [r.repo_id, sub && String(r.repo_id).includes("::") ? `${lbl} (${sub})` : lbl];
    }), vs.selectedRepoId || model?.repo_id || "", "Repository", (val) => {
      Object.assign(vs, { selectedRepoId: val, selectedWorktreeId: "", selectedNodeId: "", selectedPath: "", branchRef: "all", ownerMode: "all", statusFilter: "all", searchQuery: "", commitLimit: 15 });
      loadScopedCockpit();
    });
  }

  function pickDefaultTipFile(model) {
    const st = model?.status || {}, isSrc = (f) => f?.path && !GENERATED_FILE_RE.test(String(f.path));
    const stagedSrc = (st.staged || []).filter(isSrc);
    if (stagedSrc.length) return { scope: "staged", path: stagedSrc[0].path };
    const modSrc = (st.modified || []).filter(isSrc);
    if (modSrc.length) return { scope: "unstaged", path: modSrc[0].path };
    const untrSrc = (st.untracked || []).filter(isSrc);
    if (untrSrc.length) return { scope: "untracked", path: untrSrc[0].path };
    if (st.staged?.length && st.staged[0]?.path) return { scope: "staged", path: st.staged[0].path };
    return { scope: "unstaged", path: "" };
  }

  function getActiveSelection() {
    if (!vs.model || !V9.GitData?.resolveNodeSelection) return null;
    if (vs.selectedNodeId) { const sel = V9.GitData.resolveNodeSelection(vs.model, vs.selectedNodeId); if (sel) return sel; }
    const tips = vs.model.uncommitted_nodes || [], fb = tips.find((n) => n.is_dirty) || tips[0] || (vs.model.commits || [])[0] || null;
    const sel = fb ? V9.GitData.resolveNodeSelection(vs.model, fb) : null;
    if (sel) {
      vs.selectedNodeId = sel.id;
      if (sel.kind === "commit") vs.diffScope = "commit";
      else if (!vs.selectedPath) {
        const def = pickDefaultTipFile(vs.model);
        vs.diffScope = def.scope;
        vs.selectedPath = def.path;
      }
    }
    return sel;
  }

  async function loadDiffForSelection(selection, appendOffset) {
    if (!vs.model || !V9.GitData?.fetchDiff) return;
    const seq = ++vs.diffSeq, lSeq = vs.loadSeq, isAppend = typeof appendOffset === "number" && appendOffset > 0 && vs.diff;
    if (!isAppend) { vs.diffLoading = true; vs.diffError = ""; renderInspectorOnly(); }
    const req = (path, off) => V9.GitData.fetchDiff({
      repo: vs.model.repo_id, projectId: vs.projectId, worktree: selection?.worktree?.worktree_id || vs.model.status?.worktree_id || "",
      scope: vs.diffScope, commit: vs.diffScope === "commit" ? (selection?.commit?.sha || vs.model.head_sha || "") : "", path, offset_lines: off,
    });
    try {
      const res = await req(vs.selectedPath || "", isAppend ? appendOffset : 0);
      if (seq !== vs.diffSeq || lSeq !== vs.loadSeq) return;
      if (isAppend) {
        const prev = vs.diff.diff_text || "", joined = prev && res.diff_text ? `${prev.replace(/\n$/, "")}\n${res.diff_text}` : (prev || res.diff_text || "");
        vs.diff = Object.assign({}, res, { diff_text: joined, returned_lines: Number(vs.diff.returned_lines || 0) + Number(res.returned_lines || 0) });
      } else if (vs.diffScope === "commit" && !vs.selectedPath && Array.isArray(res.files) && res.files.length) {
        vs.commitFiles = res.files;
        const picked = res.files.find((f) => f?.path && !GENERATED_FILE_RE.test(String(f.path))) || res.files[0];
        vs.selectedPath = String(picked?.path || "");
        if (picked?.diff_text) vs.diff = Object.assign({}, res, { path: vs.selectedPath, files: [picked], diff_text: picked.diff_text });
        else if (res.files.length > 1 && vs.selectedPath) {
          const singleRes = await req(vs.selectedPath, 0);
          if (seq !== vs.diffSeq || lSeq !== vs.loadSeq) return;
          vs.diff = singleRes;
        } else vs.diff = res;
      } else vs.diff = res;
      vs.diffLoading = false; renderInspectorOnly();
    } catch (err) {
      if (seq !== vs.diffSeq || lSeq !== vs.loadSeq) return;
      vs.diffLoading = false;
      if (err && (err.status === 401 || err.authRequired)) { const h = getHost(); if (h) renderAuthCard(h, err.message); return; }
      vs.diffError = err?.message || "Failed to load diff."; renderInspectorOnly();
    }
  }

  function handleBackToGraph() {
    vs.mobilePane = "graph";
    const host = getHost();
    setMobilePaneAttr(host, "graph");
    const target = (vs.lastTriggerEl && vs.lastTriggerEl.isConnected !== false ? vs.lastTriggerEl : null) || host?.querySelector?.("[data-git-toggle-timeline]");
    target?.focus?.({ preventScroll: true });
  }

  function syncShellDrawerAttrs(host, triggerEl) {
    const exp = String(Boolean(vs.railOpen || vs.drawerPinned));
    const shell = host?.querySelector?.(".v9-git-scoped-shell");
    if (shell) { shell.setAttribute("data-rail-open", exp); shell.setAttribute("data-drawer-pinned", String(Boolean(vs.drawerPinned))); }
    const btn = (triggerEl && typeof triggerEl.setAttribute === "function" ? triggerEl : null) || host?.querySelector?.("[data-git-toggle-timeline]");
    btn?.setAttribute?.("aria-expanded", exp);
  }

  function handleToggleTimeline(triggerEl) {
    const next = !Boolean(vs.railOpen || vs.drawerPinned), curHost = getHost(), drawerHost = curHost?.querySelector?.(".v9-git-drawer-host");
    vs.railOpen = next;
    vs.railOpenSource = next ? "timeline-btn" : "";
    if (!next && vs.drawerPinned) { vs.drawerPinned = false; lsSetDrawerPinned(false); }
    if (triggerEl && typeof triggerEl.focus === "function") vs.lastTriggerEl = triggerEl;
    syncShellDrawerAttrs(curHost, triggerEl);
    V9.GitRail?.updateDrawerOpen?.(next, { drawerHost, pinned: Boolean(vs.drawerPinned), source: "timeline-btn", restoreFocus: true, triggerEl: triggerEl || vs.lastTriggerEl });
  }

  function renderInspectorOnly() {
    const host = getHost(), inspPane = host?.querySelector?.(".v9-git-inspector-pane");
    if (!inspPane || !V9.GitInspector?.renderInspector) return;
    const act = typeof document !== "undefined" ? document.activeElement : null;
    const hadToggleFocus = Boolean(act && inspPane.contains?.(act) && act.matches?.("[data-git-toggle-timeline]"));
    const commitCount = (vs.model?.uncommitted_nodes?.length || 0) + (vs.model?.commits?.length || 0);
    V9.GitInspector.renderInspector(inspPane, {
      model: vs.model, selection: getActiveSelection(), diff: vs.diff, commitFiles: vs.commitFiles,
      diffScope: vs.diffScope, selectedPath: vs.selectedPath, diffLoading: vs.diffLoading, diffError: vs.diffError,
      wrapLines: vs.wrapDiff, wrapDiff: vs.wrapDiff, filesCollapsed: Boolean(vs.filesCollapsed), repoSelectEl: buildRepoSelect(vs.model),
      commitCount, timelineOpen: Boolean(vs.railOpen || vs.drawerPinned),
      onToggleTimeline: handleToggleTimeline,
      onBackToGraph: handleBackToGraph, onOpenDocs: openDocsForSession,
      onToggleFiles: () => { vs.filesCollapsed = !vs.filesCollapsed; renderInspectorOnly(); },
      onToggleWrap: (next) => { vs.wrapDiff = typeof next === "boolean" ? next : !vs.wrapDiff; renderInspectorOnly(); },
      onSelectScope: (scope) => { if (scope && vs.diffScope !== scope) { vs.diffScope = scope; vs.selectedPath = ""; loadDiffForSelection(getActiveSelection(), 0); } },
      onSelectFile: (file, groupScope) => { vs.selectedPath = String(file?.path || ""); if (groupScope) vs.diffScope = groupScope; loadDiffForSelection(getActiveSelection(), 0); },
      onLoadMoreDiff: (nextOff) => loadDiffForSelection(getActiveSelection(), nextOff),
    });
    V9.GitRail?.syncLayoutGeometry?.();
    if (hadToggleFocus) inspPane.querySelector?.("[data-git-toggle-timeline]")?.focus?.({ preventScroll: true });
  }

  async function handleSelectNode(rawItem, row) {
    const sel = vs.model ? V9.GitData?.resolveNodeSelection?.(vs.model, rawItem) : null;
    if (!sel) return;
    const host = getHost(), seq = vs.loadSeq, act = typeof document !== "undefined" ? document.activeElement : null;
    const wasInDrawer = Boolean(act?.closest?.(".v9-git-drawer, .v9-git-drawer-host")), escId = String(sel.id).replace(/["\\]/g, "\\$&");
    vs.lastTriggerNodeId = row?.id || sel.id;
    const railBtn = host?.querySelector?.(".v9-git-rail-header-btn") || null, toggleBtn = host?.querySelector?.("[data-git-toggle-timeline]") || null;
    const visTrig = [railBtn, toggleBtn].find(isVisible) || toggleBtn || railBtn;
    vs.lastTriggerEl = wasInDrawer ? (visTrig || vs.lastTriggerEl) : (act?.matches?.("[data-git-toggle-timeline], .v9-git-rail-header-btn") ? act : (host?.querySelector?.(`[data-node-id="${escId}"]`) || visTrig));
    Object.assign(vs, { selectedNodeId: sel.id, selectedPath: "", commitFiles: null, diffScope: sel.kind === "commit" ? "commit" : "unstaged", mobilePane: "inspector" });
    setMobilePaneAttr(host, "inspector");
    if (!vs.drawerPinned && vs.railOpen) { vs.railOpen = false; syncShellDrawerAttrs(host); V9.GitRail?.updateDrawerOpen?.(host?.querySelector?.(".v9-git-drawer-host"), { open: false, pinned: false }); }
    if (sel.kind === "uncommitted" && sel.worktree?.worktree_id && sel.worktree.worktree_id !== vs.model.status?.worktree_id) {
      const targetWtId = sel.worktree.worktree_id;
      try {
        const refreshed = await V9.GitData.fetchProjectCockpit({ projectId: vs.projectId, repo: vs.model.repo_id, worktree: targetWtId });
        if (seq !== vs.loadSeq || !vs.model || vs.selectedNodeId !== sel.id) return;
        vs.selectedWorktreeId = targetWtId; if (refreshed?.status) vs.model.status = refreshed.status;
      } catch (err) {
        if (seq !== vs.loadSeq || vs.selectedNodeId !== sel.id) return;
        if (err && (err.status === 401 || err.authRequired)) { V9.handleUnauthorized?.(err.message); if (seq === vs.loadSeq) { const h = getHost(); if (h) renderAuthCard(h, err.message); } return; }
        if (vs.model) vs.model.status = null; vs.diff = null; vs.diffLoading = false; vs.diffError = err?.message || "Failed to load worktree status";
        renderRailOnly(); renderInspectorOnly(); return;
      }
    }
    if (seq !== vs.loadSeq || !vs.model || vs.selectedNodeId !== sel.id) return;
    if (sel.kind === "uncommitted" && !vs.selectedPath) { const def = pickDefaultTipFile(vs.model); vs.diffScope = def.scope; vs.selectedPath = def.path; }
    const preAct = typeof document !== "undefined" ? document.activeElement : null;
    const wasInNav = wasInDrawer || Boolean(act?.closest?.(".v9-git-rail-host"));
    const hadNavFocus = wasInNav && (!preAct || preAct === document.body || preAct === act || Boolean(preAct.closest?.(".v9-git-drawer-host, .v9-git-rail-host")));
    renderRailOnly();
    if (hadNavFocus) {
      const curHost = getHost(), curAct = typeof document !== "undefined" ? document.activeElement : null, closed = !(vs.railOpen || vs.drawerPinned);
      if (!curAct || curAct === document.body || curAct.isConnected === false) {
        const drawerNode = !closed ? curHost?.querySelector?.(`.v9-git-drawer [data-node-id="${escId}"]`) : null, railHdr = curHost?.querySelector?.(".v9-git-rail-header-btn"), timelineBtn = curHost?.querySelector?.("[data-git-toggle-timeline]");
        const target = (closed ? [railHdr, timelineBtn] : [drawerNode, railHdr, timelineBtn]).find((n) => isVisible(n) && typeof n.focus === "function");
        if (target) { target.focus({ preventScroll: true }); vs.lastTriggerEl = target; }
      }
    }
    loadDiffForSelection(sel, 0);
  }

  function computeFilterMatches(model) {
    if (!model) return null;
    const sets = [], fg = (b, o) => new Set(V9.GitData.filterGraphModel(model, { branchRef: b, ownerMode: o }).matched_node_ids);
    if (vs.branchRef !== "all" && V9.GitData?.filterGraphModel) sets.push(fg(vs.branchRef, "all"));
    if (vs.ownerMode !== "all" && V9.GitData?.filterGraphModel) sets.push(fg("all", vs.ownerMode));
    if ((vs.statusFilter === "active" || vs.statusFilter.startsWith("session:")) && V9.GitData?.filterGraphModel) sets.push(fg("all", vs.statusFilter));
    else if (vs.statusFilter === "dirty") sets.push(new Set((model.uncommitted_nodes || []).filter((n) => n.is_dirty || Number(n.dirty_count || 0) > 0).map((n) => n.node_id)));
    const q = String(vs.searchQuery || "").trim().toLowerCase();
    if (q) {
      const ids = new Set();
      [...(model.uncommitted_nodes || []), ...(model.commits || [])].forEach((n) => {
        if ([n.node_id, n.sha, n.short_sha, n.subject, n.message, n.branch, n.author?.name, n.author_name, n.handoff_id, n.attribution?.handoff_id, n.wave_label].filter(Boolean).join(" ").toLowerCase().includes(q)) ids.add(n.node_id || n.sha);
      });
      sets.push(ids);
    }
    return sets.length ? Array.from(sets[0]).filter((id) => sets.every((s) => s.has(id))) : null;
  }

  function closeDrawer(opts) {
    const curHost = getHost(), drawerHost = curHost?.querySelector?.(".v9-git-drawer-host");
    vs.railOpen = false; vs.railOpenSource = "";
    if (opts?.unpin && vs.drawerPinned) { vs.drawerPinned = false; lsSetDrawerPinned(false); }
    syncShellDrawerAttrs(curHost);
    V9.GitRail?.updateDrawerOpen?.(false, Object.assign({ drawerHost, pinned: Boolean(vs.drawerPinned), restoreFocus: false }, opts || {}));
  }

  const FILTER_KEY_MAP = { branch: "branchRef", branchRef: "branchRef", owner: "ownerMode", author: "ownerMode", ownerMode: "ownerMode", status: "statusFilter", statusFilter: "statusFilter", search: "searchQuery", searchQuery: "searchQuery", query: "searchQuery" };
  function applyFilterChange(kind, val) {
    const kMap = kind && typeof kind === "object" ? kind : null, kKey = kMap ? (FILTER_KEY_MAP[kMap.kind] || "") : (FILTER_KEY_MAP[kind] || "");
    if (kMap) {
      ["branchRef", "ownerMode", "statusFilter"].forEach((k) => { if (k in kMap) vs[k] = kMap[k] || "all"; });
      if ("searchQuery" in kMap) vs.searchQuery = String(kMap.searchQuery ?? "");
      if (kKey && !(kKey in kMap)) vs[kKey] = kKey === "searchQuery" ? String(kMap.value ?? "") : (kMap.value || "all");
    } else if (kKey) vs[kKey] = kKey === "searchQuery" ? String(val ?? "") : (val || "all");
  }

  function renderRailOnly() {
    const host = getHost();
    if (!host || !vs.model) return;
    const drawerHost = host.querySelector?.(".v9-git-drawer-host"), selTarget = vs.branchRef.startsWith("wt:") ? vs.branchRef.slice(3) : (vs.branchRef === "all" ? "" : vs.branchRef);
    const filterMatches = computeFilterMatches(vs.model);
    const onSelectBranch = ({ branch, worktree } = {}) => { const next = branch?.ref || branch?.name || (worktree ? `wt:${worktree.worktree_id}` : "all"); vs.branchRef = vs.branchRef === next ? "all" : next; };
    const onShowOlderCommits = (info) => { vs.commitLimit = Number(info?.commitLimit || 0) || ((vs.commitLimit || 15) + 15); };
    syncShellDrawerAttrs(host);
    if (V9.GitRail?.renderRailAndDrawer && drawerHost) {
      const syncOpen = (open, pinned) => { syncShellDrawerAttrs(getHost()); V9.GitRail?.updateDrawerOpen?.(Boolean(open || pinned), { drawerHost, pinned: Boolean(pinned) }); };
      V9.GitRail.renderRailAndDrawer({ railHost: host.querySelector?.(".v9-git-rail-host") || null, drawerHost, mobileTriggerHost: null }, {
        model: vs.model, selectedId: vs.selectedNodeId, selectedTarget: selTarget, branchRef: vs.branchRef, ownerMode: vs.ownerMode,
        statusFilter: vs.statusFilter, searchQuery: vs.searchQuery, commitLimit: vs.commitLimit || 15, filterMatches,
        open: Boolean(vs.railOpen || vs.drawerPinned), pinned: Boolean(vs.drawerPinned), openSource: vs.railOpenSource || "",
        onToggleOpen: (next, src) => { const open = typeof next === "boolean" ? next : !vs.railOpen; vs.railOpen = open; vs.railOpenSource = open ? String(src || "") : ""; if (!open && vs.drawerPinned) { vs.drawerPinned = false; lsSetDrawerPinned(false); } syncOpen(vs.railOpen, vs.drawerPinned); },
        onTogglePin: (next) => { vs.drawerPinned = typeof next === "boolean" ? next : !vs.drawerPinned; vs.railOpen = true; if (!vs.drawerPinned) vs.railOpenSource = "unpin"; lsSetDrawerPinned(vs.drawerPinned); syncOpen(vs.railOpen, vs.drawerPinned); },
        onSelectNode: handleSelectNode, onSelectBranch, onSelectFilter: applyFilterChange, onShowOlderCommits,
        onResetFilters: () => { Object.assign(vs, { branchRef: "all", ownerMode: "all", statusFilter: "all", searchQuery: "", commitLimit: 15 }); },
      });
    }
  }

  function renderScopedPanes() {
    const host = getHost();
    if (!host || !vs.model) return;
    clearEl(host);
    const stage = el("div", "v9-git-stage", null, { "data-mobile-pane": vs.mobilePane });
    const shell = el("div", "v9-git-scoped-shell", null, { "data-rail-open": String(Boolean(vs.railOpen || vs.drawerPinned)), "data-drawer-pinned": String(Boolean(vs.drawerPinned)) });
    const mainStage = el("section", "v9-git-main-stage");
    mainStage.appendChild(el("div", "v9-git-inspector-pane"));
    shell.append(mainStage, el("div", "v9-git-rail-host"), el("div", "v9-git-drawer-host"));
    stage.appendChild(shell); host.appendChild(stage);
    renderRailOnly(); renderInspectorOnly();
  }

  async function loadScopedCockpit() {
    const host = getHost();
    if (!host || !V9.GitData) return;
    const seq = ++vs.loadSeq; vs.diffSeq += 1;
    if (!vs.model) { V9.GitRail?.destroy?.(); clearEl(host); host.appendChild(el("div", "v9-git-graph-empty", "Loading Git topology...")); }
    try {
      if (!vs.repos.length) { const repoRes = await V9.GitData.fetchRepos(vs.projectId).catch(() => ({ repos: [] })); if (seq !== vs.loadSeq) return; vs.repos = dedupeRepos(repoRes?.repos); }
      if (!vs.selectedRepoId && vs.repos.length) vs.selectedRepoId = vs.repos[0].repo_id;
      const model = await V9.GitData.fetchProjectCockpit({ projectId: vs.projectId, repo: vs.selectedRepoId, worktree: vs.selectedWorktreeId });
      if (seq !== vs.loadSeq) return;
      if (!vs.selectedRepoId) vs.selectedRepoId = model?.repo_id || "";
      vs.model = model; syncDirtyBadge(countActiveScopedBranches(model));
      const sel = getActiveSelection(); renderScopedPanes();
      if (sel) loadDiffForSelection(sel, 0);
    } catch (err) {
      if (seq !== vs.loadSeq) return;
      if (err && (err.status === 401 || err.authRequired)) renderAuthCard(host, err.message);
      else { V9.GitRail?.destroy?.(); clearEl(host); host.appendChild(el("div", "v9-git-notice-banner is-sensitive", err?.message || "Failed to load Git Cockpit.")); }
    }
  }

  async function init(container) {
    const host = getHost(container);
    if (!host || !V9.GitData) return null;
    vs.host = host;
    const pid = String(V9.state?.soloProject || "").trim();
    if (!pid) {
      Object.assign(vs, { projectId: "", selectedRepoId: "", selectedWorktreeId: "", model: null, commitLimit: 15, diffSeq: (vs.diffSeq || 0) + 1 });
      const seq = ++vs.loadSeq;
      try {
        const res = await V9.GitData.fetchRepos("");
        if (seq !== vs.loadSeq) return null;
        vs.repos = dedupeRepos(res?.repos); renderHomeRollup(host);
      } catch (err) {
        if (seq !== vs.loadSeq) return null;
        if (err && (err.status === 401 || err.authRequired)) renderAuthCard(host, err.message);
        else { V9.GitRail?.destroy?.(); clearEl(host); host.appendChild(el("div", "v9-git-notice-banner is-sensitive", err?.message || "Failed to load Git repositories.")); }
      }
      return host;
    }
    if (vs.projectId !== pid) vs = Object.assign(INITIAL_STATE(), { host, projectId: pid, selectedRepoId: (!vs.projectId ? vs.selectedRepoId : ""), loadSeq: vs.loadSeq, diffSeq: (vs.diffSeq || 0) + 1 });
    await loadScopedCockpit();
    return host;
  }

  const render = (container) => init(container);
  function reset() {
    const prevHost = getHost(), nextSeq = vs.loadSeq + 1, nextDiffSeq = (vs.diffSeq || 0) + 1;
    V9.GitRail?.destroy?.(); V9.GitInspector?.unbindBracketNav?.();
    vs = Object.assign(INITIAL_STATE(), { loadSeq: nextSeq, diffSeq: nextDiffSeq });
    V9.GitData?.clearCache?.(); clearEl(prevHost);
  }

  function onThemeChange() {
    const host = getHost();
    if (host && vs.projectId && vs.model) renderScopedPanes();
    else if (host && !vs.projectId && vs.repos.length) renderHomeRollup(host);
  }

  V9.GitView = { init, render, closeDrawer, reset, onThemeChange };
})(typeof globalThis !== "undefined" ? globalThis : (typeof window !== "undefined" ? window : {}));
