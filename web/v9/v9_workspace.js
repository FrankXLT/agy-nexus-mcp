/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 — Docs & Captures Controller, Scoped Rollup, Category Pills & Scratchpad Uploads */
(() => {
  const V9 = window.AgyV9;
  const $ = (id) => document.getElementById(id);
  const isLiveAuth = () => (typeof V9.isLiveAuthenticated === "function"
    ? V9.isLiveAuthenticated() : Boolean(V9.state && !V9.state.demoMode && (V9.state.sessionUnlocked || V9.state.passphrase)));
  let bucketSeq = 0, docSeq = 0, initSeq = 0, activeDocPill = "tasks";
  let homeInspectSid = /^[a-zA-Z0-9_-]{1,64}$/.test(V9.urlParams?.get?.("session") || "") ? V9.urlParams.get("session") : "";
  let lastScopedPid = String(V9.state?.soloProject || "").trim();

  const countTotalSessions = (tree) => (Array.isArray(tree?.projects) ? tree.projects : []).reduce((s, p) => s + (Array.isArray(p.sessions) ? p.sessions.length : 0), 0);
  function updateSessionCountBadges(tree) {
    const total = String(countTotalSessions(tree));
    ["v9WsCount", "v9WsPaneCount"].forEach((id) => { const el = $(id); if (el) el.textContent = total; });
  }
  function mkEl(tag, attrs, text) {
    const node = document.createElement(tag);
    Object.keys(attrs || {}).forEach((k) => { if (attrs[k] != null) node.setAttribute(k, String(attrs[k])); });
    if (text != null) node.textContent = String(text);
    return node;
  }
  function closeCapturesModal() {
    const dlg = $("v9CapturesDialog"), splitEl = $("v9WsSplit"), galPane = $("v9GalPane");
    if (dlg && dlg.open) dlg.close();
    if (splitEl && galPane && galPane.parentElement !== splitEl) splitEl.appendChild(galPane);
  }
  function openCapturesModal() {
    const dlg = $("v9CapturesDialog"), body = $("v9CapturesDialogBody"), galPane = $("v9GalPane"), ttl = $("v9CapturesTitle");
    if (!dlg || !body || !galPane) return;
    if (galPane.parentElement !== body) body.appendChild(galPane);
    galPane.classList.remove("hidden");
    if (ttl) ttl.textContent = `Session Captures (${$("v9CapturesBtnCount")?.textContent || "0"})`;
    if (!dlg.open) dlg.showModal();
  }
  function syncDocPillButtons(pill) {
    document.querySelectorAll("[data-v9-doc-pill]").forEach((btn) => {
      const hidden = btn.hidden || btn.disabled || btn.classList.contains("hidden");
      const on = !hidden && btn.getAttribute("data-v9-doc-pill") === pill;
      btn.setAttribute("aria-selected", String(on)); btn.setAttribute("tabindex", on ? "0" : "-1"); btn.classList?.toggle?.("is-active", on);
    });
  }
  function applyWorkspaceMode(mode) {
    const next = new Set(["split", "docs", "captures"]).has(mode) ? mode : "split", isPhone = window.innerWidth < 760;
    V9.state.wsMode = next;
    if (!isPhone) closeCapturesModal();
    const eff = isPhone ? "docs" : next, splitEl = $("v9WsSplit"), docPane = $("v9DocPane"), galPane = $("v9GalPane"), capBtn = $("v9OpenCapturesBtn");
    if (splitEl) splitEl.setAttribute("data-ws-mode", eff);
    if (docPane) docPane.classList.toggle("hidden", eff === "captures");
    if (galPane && !galPane.closest("dialog")) galPane.classList.toggle("hidden", eff === "docs");
    if (capBtn) capBtn.classList.toggle("hidden", !isPhone);
    const chk = $("v9SplitWithCapturesChk"); if (chk && next !== "captures") chk.checked = next === "split";
    document.querySelectorAll("[data-v9-wsmode]").forEach((b) => b.setAttribute("aria-pressed", String(b.getAttribute("data-v9-wsmode") === eff)));
  }
  function setSubView(sub, opts) {
    const next = String(sub || "").trim().toLowerCase() === "notes" ? "notes" : "docs";
    if (V9.WorkspacesState?.setWsSubView) V9.WorkspacesState.setWsSubView(next); else V9.state.wsSubView = next;
    if (next === "notes") closeCapturesModal(); else applyWorkspaceMode(V9.state.wsMode);
    if (!opts?.skipUrlSync) V9.CockpitNav?.selectView?.(next === "notes" ? "relays" : "docs", opts);
    return next;
  }
  const updateSignals = () => V9.CockpitNav?.syncChrome?.();
  const getBucketDocs = (b) => ((b && Array.isArray(b.artifacts)) ? b.artifacts : []).filter((a) => /\.(md|markdown|txt)$/i.test(a.name || a.rel_path || ""));
  function pickDefaultDoc(docs) {
    if (!docs.length) return "";
    for (const p of ["walkthrough.md", "task.md", "implementation_plan.md", "INDEX.md"]) {
      const hit = docs.find((d) => String(d.name || "").toLowerCase() === p.toLowerCase());
      if (hit) return hit.rel_path;
    }
    return docs[0].rel_path;
  }
  function findDocForCategory(docsOrBucket, pill) {
    const docs = Array.isArray(docsOrBucket) ? docsOrBucket : getBucketDocs(docsOrBucket);
    if (!docs.length) return "";
    const byName = (cands) => {
      for (const c of cands) { const hit = docs.find((d) => String((d.name || d.rel_path || "").split("/").pop() || "").toLowerCase() === c.toLowerCase()); if (hit) return hit.rel_path; }
      return "";
    };
    const cat = String(pill || "tasks").toLowerCase();
    if (cat === "plan") return byName(["implementation_plan.md", "plan.md"]) || (docs.find((d) => String(d.kind || "").toLowerCase() === "plan" || /(?:^|\/)(?:implementation_)?plan\.(md|markdown|txt)$/i.test(String(d.name || d.rel_path || "")))?.rel_path || "");
    if (cat === "tasks") return byName(["task.md", "implementation_plan.md", "walkthrough.md"]) || pickDefaultDoc(docs);
    if (cat === "handoff") return byName(["handoff.md", "gemini_research_handoff.md"]) || (docs.find((d) => /handoff/i.test(String(d.name || d.rel_path || "")))?.rel_path || "");
    if (cat === "workflows") return byName(["workflows.md", "WORKFLOWS.md", "walkthrough.md"]) || (docs.find((d) => /workflow|guide/i.test(String(d.name || d.rel_path || "")))?.rel_path || pickDefaultDoc(docs));
    return pickDefaultDoc(docs);
  }
  function syncPlanPillVisibility(docsOrBucket) {
    const hasPlan = Boolean(findDocForCategory(docsOrBucket, "plan"));
    document.querySelectorAll('[data-v9-doc-pill="plan"]').forEach((btn) => {
      btn.classList.toggle("hidden", !hasPlan); btn.hidden = !hasPlan; btn.disabled = !hasPlan; btn.setAttribute("aria-hidden", String(!hasPlan));
    });
    if (!hasPlan && activeDocPill === "plan") activeDocPill = "tasks";
    return hasPlan;
  }
  function renderHandoffFallback(bucket) {
    const pid = String(bucket?.project_id || V9.state.soloProject || "").trim().toLowerCase(), cid = String(V9.state.selectedSession || bucket?.conversation_id || "");
    const pool = [...(Array.isArray(V9.state.notesData?.handoff_tickets) ? V9.state.notesData.handoff_tickets : []), ...(Array.isArray(V9.state.wsTree?.queue?.tickets) ? V9.state.wsTree.queue.tickets : [])];
    const seen = new Set(), tickets = pool.filter((t) => {
      if (!t || typeof t !== "object") return false;
      const k = String(t.handoff_id || t.ticket_id || t.id || t.title || "");
      if (k && seen.has(k)) return false; if (k) seen.add(k);
      if (!pid) return true;
      const tp = String(t.project_id || t.repo_slug || t.slug || "").trim().toLowerCase();
      return !tp || tp === pid || (cid && t.claimed_by_conversation_id === cid);
    });
    if (!tickets.length) {
      V9.Markdown?.renderDocument?.(null, bucket);
      const el = $("v9DocContent"); if (el) el.innerHTML = `<div class="v9-empty">No handoff document or staged handoffs for this session.</div>`;
      return;
    }
    const md = ["# Staged Handoff Summary", ""];
    tickets.slice(0, 10).forEach((t) => {
      md.push(`## [${String(t.status || "STAGED").toUpperCase()}] ${t.title || t.handoff_id || "Handoff"}`);
      if (t.summary || t.body || t.prompt) md.push(String(t.summary || t.body || t.prompt));
      const meta = [t.target_agent, t.age, t.project_name || t.project_id].filter(Boolean).join(" · ");
      if (meta) md.push(`- ${meta}`);
      md.push("");
    });
    V9.Markdown?.renderDocument?.({ rel_path: "handoff-summary.md", content: md.join("\n") }, bucket);
  }
  async function viewDoc(relPath) {
    if (V9.state.scratchpadDoc && relPath && relPath === V9.state.scratchpadDoc.rel_path) {
      V9.Upload?.renderScratchpadDoc?.(V9.state.scratchpadDoc);
      return;
    }
    if (!relPath || !V9.state.selectedSession) return;
    if (relPath === "__handoff_summary__") { renderHandoffFallback(V9.state.bucket); return; }
    const seq = ++docSeq; V9.state.currentDocPath = relPath;
    try {
      const resp = V9.state.demoMode
        ? await V9.DemoAdapter.getDemoDocFile(relPath, V9.state.bucket)
        : await V9.apiFetch(`/web/api/sessions/${encodeURIComponent(V9.state.selectedSession)}/file?path=${encodeURIComponent(relPath)}`);
      if (seq !== docSeq) return;
      V9.Markdown.renderDocument(resp, V9.state.bucket, (url, alt) => V9.Lightbox.openSingle([{ name: alt, signed_url: url, rel_path: url }], 0));
    } catch (err) {
      if (seq !== docSeq) return;
      if (err.status === 401 || err.status === 403) { V9.handleUnauthorized?.("Session locked (401) — enter passphrase to read artifacts."); return; }
      const contentEl = $("v9DocContent"); if (contentEl) contentEl.innerHTML = `<div class="v9-empty">Could not load document: ${V9.escHtml(err.message)}</div>`;
    }
  }
  async function renderBucketDoc(bucket, isStale) {
    const docs = getBucketDocs(bucket);
    syncPlanPillVisibility(docs);
    if (V9.state.wsMode !== "captures" && activeDocPill === "captures") activeDocPill = "tasks";
    const targetPill = activeDocPill === "captures" ? "tasks" : activeDocPill;
    syncDocPillButtons(activeDocPill);
    const targetPath = findDocForCategory(docs, targetPill) || (targetPill !== "handoff" ? findDocForCategory(docs, "tasks") : "");
    V9.state.currentDocPath = targetPath || (activeDocPill === "handoff" ? "__handoff_summary__" : "");
    if (targetPath) { await viewDoc(targetPath); if (isStale?.()) return; }
    else if (activeDocPill === "handoff") renderHandoffFallback(bucket);
    else if (V9.Upload?.hasScratchpadUploads?.(bucket)) { V9.Upload.renderScratchpadUpload(bucket.scratchpad_uploads, bucket.slug || bucket.repo_slug); return; }
    else V9.Markdown?.renderDocument?.(null, bucket);
    if (activeDocPill !== "handoff" && V9.Upload?.hasScratchpadUploads?.(bucket)) V9.Upload.appendScratchpadSummary?.(bucket);
  }
  async function hydrateActiveDoc() {
    if (!String(V9.state.soloProject || "").trim() && !homeInspectSid) return;
    const bucket = V9.state.bucket;
    if (!bucket) { if (V9.state.selectedSession && (String(V9.state.soloProject || "").trim() || homeInspectSid)) await selectSession(V9.state.selectedSession); return; }
    if (bucket.conversation_id) { V9.state.selectedSession = bucket.conversation_id; syncSessionSelectValues(bucket.conversation_id); }
    applyWorkspaceMode(activeDocPill === "captures" && V9.state.wsMode === "captures" ? "captures" : V9.state.wsMode);
    if (V9.Gallery && !$("v9GalGrid")?.children?.length) V9.Gallery.renderBucketGallery(bucket);
    await renderBucketDoc(bucket);
  }
  async function selectDocPill(pill) {
    const allowed = new Set(["tasks", "plan", "handoff", "workflows", "captures"]);
    let next = allowed.has(pill) ? pill : "tasks";
    if (next === "plan" && V9.state.bucket && !findDocForCategory(V9.state.bucket, "plan")) next = "tasks";
    activeDocPill = next; syncDocPillButtons(next);
    if (next === "captures") { applyWorkspaceMode("captures"); if (window.innerWidth < 760) openCapturesModal(); return; }
    const chk = $("v9SplitWithCapturesChk"); applyWorkspaceMode(chk && !chk.checked ? "docs" : "split");
    if (V9.state.bucket) await renderBucketDoc(V9.state.bucket);
  }
  function maybeOpenPendingArtifact(bucket) {
    const target = V9.state.pendingArtifact; if (!target || !bucket || !V9.Lightbox) return;
    V9.state.pendingArtifact = "";
    const allImgs = [...(bucket.visual_artifacts || []), ...(bucket.repo_visual_assets || [])], base = target.split("/").pop();
    const hitIdx = allImgs.findIndex((it) => it.rel_path === target || it.name === target || it.name === base);
    if (hitIdx >= 0) V9.Lightbox.openSingle(allImgs, hitIdx);
  }
  function syncSessionSelectValues(cid) {
    ["v9DocsSessionSelect", "v9AnalyticsSessionSelect"].forEach((id) => {
      const sel = $(id); if (sel && cid && Array.from(sel.options || []).some((o) => o.value === cid)) sel.value = cid;
    });
  }
  async function selectSession(cid) {
    if (!cid) return;
    const seq = ++bucketSeq, expectedDemo = Boolean(V9.state.demoMode);
    V9.state.selectedSession = cid;
    if (!String(V9.state.soloProject || "").trim()) {
      homeInspectSid = cid; $("v9DocsSubbar")?.classList?.remove("hidden"); $("v9WsWorkbench")?.classList?.remove("hidden");
    }
    syncSessionSelectValues(cid);
    document.querySelectorAll("#v9NavRail [data-rail-sess]").forEach((b) => b.setAttribute("aria-current", String(b.getAttribute("data-rail-sess") === cid)));
    try {
      const rawBucket = expectedDemo ? await V9.DemoAdapter.getDemoSessionBucket(cid) : await V9.apiFetch(`/web/api/sessions/${encodeURIComponent(cid)}/bucket`);
      if (seq !== bucketSeq || Boolean(V9.state.demoMode) !== expectedDemo) return;
      if (!expectedDemo && !isLiveAuth()) return;
      const bucket = V9.Upload?.mergeScratchpadIntoBucket ? V9.Upload.mergeScratchpadIntoBucket(rawBucket) : rawBucket;
      V9.state.scratchpadDoc = null; V9.state.bucket = bucket; updateSignals();
      if (V9.Gallery) V9.Gallery.renderBucketGallery(bucket);
      maybeOpenPendingArtifact(bucket);
      await renderBucketDoc(bucket, () => seq !== bucketSeq);
    } catch (err) {
      if (seq !== bucketSeq) return;
      if (err.status === 401 || err.status === 403) { V9.handleUnauthorized?.("Session locked (401) — enter passphrase to continue."); return; }
      V9.showToast(`Session load failed: ${err.message}`);
    }
  }
  function sessionTs(s) {
    if (!s) return 0;
    const raw = Number(s.last_updated_ts || 0); if (raw > 0) return raw;
    if (s.last_updated) { const ms = Date.parse(s.last_updated); if (Number.isFinite(ms)) return ms / 1000; }
    return 0;
  }
  function pickLatestSessionId(tree, projectId) {
    const projs = (tree && tree.projects) || [], pidLow = String(projectId || "").trim().toLowerCase();
    const scope = projectId ? projs.filter((p) => p && (p.project_id === projectId || p.slug === projectId || String(p.project_id || "").toLowerCase() === pidLow)) : projs;
    let bestId = "", bestTs = -1, bestDocId = "", bestDocTs = -1;
    for (const p of scope) for (const s of (p.sessions || [])) {
      const cid = s && (s.conversation_id || s.session_id); if (!cid) continue;
      const ts = sessionTs(s);
      if (!bestId || ts >= bestTs) { bestTs = ts; bestId = cid; }
      if (getBucketDocs(s).length && (!bestDocId || ts >= bestDocTs)) { bestDocTs = ts; bestDocId = cid; }
    }
    return bestDocId || bestId || (projectId ? "" : ((tree && tree.selected_session) || ""));
  }
  function getDocProjects(tree) {
    const col = typeof V9.ProjectsModal?.collectProjects === "function" ? V9.ProjectsModal.collectProjects(V9.state.bundle, tree || V9.state.wsTree, V9.state.notesData) : [];
    return (Array.isArray(col) && col.length) ? col : (V9.state.tree?.projects || tree?.projects || V9.state.wsTree?.projects || []);
  }
  const findProj = (projects, pid) => projects.find((p) => p && (p.project_id === pid || p.slug === pid || String(p.project_id || "").toLowerCase() === String(pid || "").trim().toLowerCase())) || null;
  const cleanTaskPreview = (v) => (typeof V9.UiShared?.cleanInlineCodeText === "function" ? V9.UiShared.cleanInlineCodeText(v) : String(v == null ? "" : v).replace(/`([^`]*)`/g, "$1").replace(/`/g, ""));
  function populateDocsSessionSelect(sessions, selectedCid) {
    const sel = $("v9DocsSessionSelect"); if (!sel) return "";
    sel.innerHTML = "";
    (Array.isArray(sessions) ? sessions : []).forEach((s) => {
      const cid = String(s?.conversation_id || s?.session_id || ""); if (!cid) return;
      const shortId = cid.slice(0, 8), title = cleanTaskPreview(s.title || shortId) || shortId, steps = Number(s.step_count ?? s.window_steps ?? s.steps ?? 0);
      sel.appendChild(mkEl("option", { value: cid }, `${title} · ${shortId} (${steps}s)`));
    });
    const hasMatch = selectedCid && Array.from(sel.options).some((o) => o.value === selectedCid);
    const chosen = hasMatch ? selectedCid : (sel.options[0]?.value || "");
    if (chosen) sel.value = chosen;
    syncSessionSelectValues(chosen);
    return chosen;
  }
  function renderHomeRollup(projects, tree) {
    const host = $("v9DocsHomeRollup"); if (!host) return;
    host.innerHTML = "";
    const latestSid = pickLatestSessionId(tree), hdr = mkEl("div", { class: "v9-proj-row is-home-row", style: "grid-template-columns: minmax(0, 1fr);" }), hdrMain = mkEl("div", { class: "v9-proj-row-main" });
    const hdrHead = mkEl("div", { class: "v9-proj-row-head" });
    hdrHead.appendChild(mkEl("span", { class: "v9-proj-row-name", style: "flex: 1 1 auto; min-inline-size: 0;" }, `Fleet Docs & Captures (${projects.length} projects)`));
    if (latestSid) {
      const act = mkEl("div", { class: "v9-proj-row-actions", style: "margin-inline-start: auto; flex-shrink: 0; display: inline-flex; align-items: center; gap: 0.3rem;" });
      const btn = mkEl("button", { type: "button", id: "v9DocsInspectLatestBtn", class: "v9-card-action-btn" }, `Inspect Latest (${latestSid.slice(0, 8)})`);
      btn.addEventListener("click", () => selectSession(latestSid));
      act.appendChild(btn); hdrHead.appendChild(act);
    }
    hdrMain.appendChild(hdrHead);
    hdrMain.appendChild(mkEl("span", { class: "v9-proj-row-task" }, "Select a project card to scope Docs & Captures, or inspect the latest active session."));
    hdr.appendChild(hdrMain);
    host.appendChild(hdr);
    if (!projects.length) { host.appendChild(mkEl("div", { class: "v9-proj-empty" }, "No workspace sessions found across projects.")); return; }
    const listWrap = mkEl("div", { class: "v9-proj-list" });
    projects.forEach((p, idx) => {
      const pid = String(p.project_id || p.slug || ""), sess = Array.isArray(p.sessions) ? p.sessions : [];
      const sessCnt = Math.max(Number(p.total_sessions || 0), sess.length), capCnt = Number(p.capture_count ?? sess.reduce((a, s) => a + Number(s.capture_count || 0), 0));
      const row = mkEl("button", { type: "button", class: "v9-proj-row", "data-v9-docs-proj": pid }), main = mkEl("div", { class: "v9-proj-row-main" }), head = mkEl("span", { class: "v9-proj-row-head" });
      const dot = mkEl("span", { class: "v9-swatch-dot" }); dot.style.background = V9.getSeriesColor ? V9.getSeriesColor(p.color_slot ?? idx) : "var(--accent-primary)";
      head.appendChild(dot); head.appendChild(mkEl("span", { class: "v9-proj-row-name" }, p.project_name || pid));
      main.appendChild(head); main.appendChild(mkEl("span", { class: "v9-proj-row-task" }, cleanTaskPreview(sess[0]?.title || p.working_on_now || "Open project docs & captures")));
      const stats = mkEl("span", { class: "v9-proj-row-stats" });
      stats.appendChild(mkEl("span", { class: "v9-proj-stat-badge" }, `${sessCnt} sess`));
      stats.appendChild(mkEl("span", { class: "v9-proj-stat-badge" }, `${capCnt} captures`));
      if (Number(p.active_staged_handoffs || 0) > 0) stats.appendChild(mkEl("span", { class: "v9-proj-stat-badge" }, `${p.active_staged_handoffs} staged`));
      row.appendChild(main); row.appendChild(stats);
      row.addEventListener("click", () => {
        if (V9.CockpitNav?.selectProjectScope) V9.CockpitNav.selectProjectScope(pid);
        else if (V9.openProjectScope) V9.openProjectScope(pid, "docs");
        else { V9.state.soloProject = pid; initWorkspace(false); }
      });
      listWrap.appendChild(row);
    });
    host.appendChild(listWrap);
  }
  const syncScopePid = () => { const pid = String(V9.state.soloProject || "").trim(); if (lastScopedPid && !pid) homeInspectSid = ""; lastScopedPid = pid; return pid; };
  function applyDocsScopeContainers(opts) {
    const showBench = Boolean(opts.scoped || opts.showBench);
    if (!showBench) closeCapturesModal();
    if (typeof opts.showSessCtrl === "boolean") $("v9DocsSessionCtrl")?.classList?.toggle("hidden", !opts.showSessCtrl);
    [["v9DocsSubbar", !showBench], ["v9WsWorkbench", !showBench], ["v9DocsHomeRollup", Boolean(opts.scoped)]].forEach(([id, h]) => $(id)?.classList?.toggle("hidden", h));
    if (opts.scopeSub != null && $("v9DocsScopeSub")) $("v9DocsScopeSub").textContent = opts.scopeSub;
  }
  const setRollupMessage = (txt, loading) => { const r = $("v9DocsHomeRollup"); if (r) { r.innerHTML = ""; r.appendChild(mkEl("div", loading ? { class: "v9-proj-empty v9-docs-loading", role: "status", "aria-live": "polite" } : { class: "v9-proj-empty" }, txt)); } };
  function syncPreFetchDocsScopeUi(willFetch) {
    const pid = syncScopePid(), showBench = Boolean(pid || homeInspectSid);
    applyDocsScopeContainers({ scoped: Boolean(pid), showBench, showSessCtrl: pid ? (willFetch && !V9.state.wsTree ? false : undefined) : false, scopeSub: pid ? undefined : "All Projects Rollup" });
    if (!pid && !showBench && willFetch && !$("v9DocsHomeRollup")?.querySelector?.(".v9-proj-list")) setRollupMessage("Loading project docs & captures...", true);
  }
  function syncDocsScopeUi(tree) {
    const pid = syncScopePid(), projects = getDocProjects(tree), proj = pid ? findProj(projects, pid) : null, sessions = pid ? (Array.isArray(proj?.sessions) ? proj.sessions : []) : [];
    if (!pid) {
      applyDocsScopeContainers({ scoped: false, showBench: Boolean(homeInspectSid), showSessCtrl: false, scopeSub: "All Projects Rollup" });
      if ($("v9DocsHomeRollup")) renderHomeRollup(projects, tree);
      return { scoped: false, firstSid: homeInspectSid, proj: null };
    }
    const pName = proj?.project_name || V9.ProjectView?.findProjectInBundle?.(V9.state.bundle, pid)?.project_name || pid;
    applyDocsScopeContainers({ scoped: true, showBench: true, showSessCtrl: sessions.length > 0, scopeSub: `${pName} · ${sessions.length} session${sessions.length === 1 ? "" : "s"}` });
    const curSid = V9.state.selectedSession || "", inScope = sessions.some((s) => (s.conversation_id || s.session_id) === curSid), targetSid = inScope ? curSid : (pickLatestSessionId(tree, pid) || String(sessions[0]?.conversation_id || sessions[0]?.session_id || ""));
    return { scoped: true, firstSid: populateDocsSessionSelect(sessions, targetSid) || targetSid, proj };
  }
  async function initWorkspace(forceRefresh) {
    const seq = ++initSeq, expectedDemo = Boolean(V9.state.demoMode);
    if (!expectedDemo && !isLiveAuth()) return;
    try {
      let tree = V9.state.wsTree, willFetch = !tree || Boolean(forceRefresh);
      syncPreFetchDocsScopeUi(willFetch);
      if (willFetch) {
        tree = expectedDemo ? V9.DemoAdapter.getDemoWorkspaceTree() : await V9.apiFetch("/web/api/workspace/tree?include_captures=0");
        if (seq !== initSeq || Boolean(V9.state.demoMode) !== expectedDemo) return;
        if (!expectedDemo && !isLiveAuth()) return;
        V9.state.wsTree = tree;
      }
      updateSessionCountBadges(tree);
      if (V9.Hierarchy && V9.state.railOpen) V9.Hierarchy.renderHierarchy(V9.state.bundle);
      if (V9.state.wsMode !== "captures" && activeDocPill === "captures") activeDocPill = "tasks";
      syncPlanPillVisibility(V9.state.bucket); syncDocPillButtons(activeDocPill);
      applyWorkspaceMode(activeDocPill === "captures" ? "captures" : V9.state.wsMode); updateSignals();
      const { scoped, firstSid, proj } = syncDocsScopeUi(tree);
      if (!firstSid) {
        bucketSeq += 1; docSeq += 1;
        if (scoped) {
          V9.state.selectedSession = null; V9.state.bucket = null; V9.state.scratchpadDoc = null; V9.state.currentDocPath = "";
          syncPlanPillVisibility([]); syncDocPillButtons(activeDocPill); V9.Gallery?.reset?.(); V9.syncUrlState?.();
          const slug = String(proj?.slug || proj?.repo_slug || proj?.project_slug || proj?.project_id || V9.state.soloProject || "").trim();
          const loaded = slug && V9.Upload?.loadProjectScratchpadBucket ? await V9.Upload.loadProjectScratchpadBucket(slug, { isStale: () => seq !== initSeq || Boolean(V9.state.demoMode) !== expectedDemo }) : null;
          if (seq !== initSeq || Boolean(V9.state.demoMode) !== expectedDemo) return;
          if (!loaded) { const el = $("v9DocContent"); if (el) el.innerHTML = `<div class="v9-empty">No sessions yet for this project. Use Upload Batch to stage files into Project Scratchpad.</div>`; }
        }
        return;
      }
      if (!V9.state.bucket || V9.state.bucket.conversation_id !== firstSid) await selectSession(firstSid);
      else { bucketSeq += 1; await hydrateActiveDoc(); }
      if (seq !== initSeq || Boolean(V9.state.demoMode) !== expectedDemo) return;
      V9.syncUrlState?.();
    } catch (err) {
      if (seq !== initSeq) return;
      if (err.status === 401 || err.status === 403) { V9.handleUnauthorized?.("Session locked (401) — enter passphrase to continue."); return; }
      if (!String(V9.state.soloProject || "").trim() && !homeInspectSid) setRollupMessage(err.message || "Could not load workspace docs.", false);
      const host = $("v9DocContent"); if (host) host.innerHTML = `<div class="v9-empty">${V9.escHtml(err.message)}</div>`;
    }
  }
  function resetSensitiveState() {
    initSeq += 1; bucketSeq += 1; docSeq += 1; homeInspectSid = ""; lastScopedPid = ""; activeDocPill = "tasks"; V9.state.docMode = "rendered"; V9.state.scratchpadDoc = null;
    $("v9DocRawBtn")?.setAttribute("aria-pressed", "false");
    ["v9DocsSessionCtrl", "v9UploadRefBar", "v9DocsSubbar", "v9WsWorkbench", "v9DocsHomeRollup"].forEach((id) => $(id)?.classList?.add("hidden"));
    closeCapturesModal();
    ["v9DocContent", "v9DocMeta", "v9DocsScopeSub", "v9DocsHomeRollup", "v9DocsSessionSelect"].forEach((id) => { const el = $(id); if (el) el.innerHTML = ""; });
    ["v9WsCount", "v9WsPaneCount"].forEach((id) => { const el = $(id); if (el) el.textContent = "0"; });
    syncPlanPillVisibility([]); syncDocPillButtons("tasks"); V9.Upload?.resetState?.(); setSubView("docs", { skipUrlSync: true });
  }
  function bindWorkspaceControls() {
    document.querySelectorAll("[data-v9-wsmode]").forEach((btn) => btn.addEventListener("click", () => applyWorkspaceMode(btn.getAttribute("data-v9-wsmode"))));
    document.querySelectorAll("[data-v9-doc-pill]").forEach((btn) => btn.addEventListener("click", () => selectDocPill(btn.getAttribute("data-v9-doc-pill"))));
    V9.initTabsA11y?.($("v9DocsSubTabs"), (tab) => selectDocPill(tab.getAttribute("data-v9-doc-pill")));
    $("v9SplitWithCapturesChk")?.addEventListener("change", (e) => {
      V9.state.wsMode = e.currentTarget?.checked ? "split" : "docs";
      if (activeDocPill === "captures") selectDocPill("tasks");
      else { applyWorkspaceMode(V9.state.wsMode); if (V9.state.bucket && !$("v9DocContent")?.innerHTML?.trim()) hydrateActiveDoc(); }
    });
    $("v9DocsSessionSelect")?.addEventListener("change", (e) => { const cid = e.currentTarget?.value || ""; if (!cid) return; syncSessionSelectValues(cid); selectSession(cid); V9.syncUrlState?.(); });
    $("v9DocRawBtn")?.addEventListener("click", (e) => { const r = V9.state.docMode === "raw"; V9.state.docMode = r ? "rendered" : "raw"; e.currentTarget.setAttribute("aria-pressed", String(!r)); if (V9.state.currentDocPath) viewDoc(V9.state.currentDocPath); });
    $("v9DocPrintBtn")?.addEventListener("click", () => window.print());
    $("v9CopySessBtn")?.addEventListener("click", () => { const sid = V9.state.selectedSession || $("v9DocsSessionSelect")?.value || ""; if (sid) V9.copyText(sid, `Copied ${sid.slice(0, 8)}`); });
    $("v9OpenCapturesBtn")?.addEventListener("click", () => openCapturesModal());
    $("v9CapturesCloseBtn")?.addEventListener("click", () => { closeCapturesModal(); applyWorkspaceMode(V9.state.wsMode); });
    $("v9CapturesDialog")?.addEventListener("close", (e) => { if (!e.currentTarget?.open) { closeCapturesModal(); applyWorkspaceMode(V9.state.wsMode); } });
    window.addEventListener("v9-theme-changed", () => { if (V9.state.cockpitView === "docs" && (V9.state.bucket || V9.state.selectedSession)) hydrateActiveDoc(); });
    V9.Upload?.bindUploadModal?.();
  }
  bindWorkspaceControls();
  V9.Workspace = {
    initWorkspace, selectSession, updateSessionCountBadges, resetSensitiveState, pickLatestSessionId, setSubView, updateSignals, selectDocPill, findDocForCategory, hydrateActiveDoc,
    openUploadWithFiles: (...args) => V9.Upload?.openUploadWithFiles?.(...args),
    ensureDocsVisible: () => { $("v9DocsSubbar")?.classList?.remove("hidden"); $("v9WsWorkbench")?.classList?.remove("hidden"); if (activeDocPill === "captures") { activeDocPill = "tasks"; syncDocPillButtons(activeDocPill); } applyWorkspaceMode(window.innerWidth >= 760 ? "split" : V9.state.wsMode); },
    clearHomeInspect: () => { homeInspectSid = ""; lastScopedPid = String(V9.state.soloProject || "").trim(); },
    syncResponsiveMode: () => (V9.state.cockpitView === "relays" ? closeCapturesModal() : applyWorkspaceMode(V9.state.wsMode)),
  };
})();
