/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 — Workspace Pane Controller, Sequence-Guarded Loaders, 1-Tap MD Tabs & Uploads */
(() => {
  const V9 = window.AgyV9;
  const isLiveAuth = () => (typeof V9.isLiveAuthenticated === "function"
    ? V9.isLiveAuthenticated()
    : Boolean(V9.state && !V9.state.demoMode && (V9.state.sessionUnlocked || V9.state.passphrase)));
  let queuedFiles = [];
  let bucketSeq = 0;
  let docSeq = 0;
  let initSeq = 0;

  const countTotalSessions = (treeData) => (Array.isArray(treeData?.projects) ? treeData.projects : []).reduce((s, p) => s + (Array.isArray(p.sessions) ? p.sessions.length : 0), 0);

  function updateSessionCountBadges(treeData) {
    const total = String(countTotalSessions(treeData));
    ["v9WsCount", "v9WsPaneCount"].forEach((id) => { const el = document.getElementById(id); if (el) el.textContent = total; });
  }

  function closeCapturesModal() {
    const dlg = document.getElementById("v9CapturesDialog"), splitEl = document.getElementById("v9WsSplit"), galPane = document.getElementById("v9GalPane");
    if (dlg && dlg.open) dlg.close();
    if (splitEl && galPane && galPane.parentElement !== splitEl) splitEl.appendChild(galPane);
  }

  function openCapturesModal() {
    const dlg = document.getElementById("v9CapturesDialog"), body = document.getElementById("v9CapturesDialogBody"), galPane = document.getElementById("v9GalPane");
    if (!dlg || !body || !galPane) return;
    if (galPane.parentElement !== body) body.appendChild(galPane);
    galPane.classList.remove("hidden");
    const ttl = document.getElementById("v9CapturesTitle");
    if (ttl) ttl.textContent = `Session Captures (${document.getElementById("v9CapturesBtnCount")?.textContent || "0"})`;
    if (!dlg.open) dlg.showModal();
  }

  const normalizeSubView = (sub) => (String(sub || "").trim().toLowerCase() === "notes" ? "notes" : "docs");

  function mkEl(tag, attrs, text) {
    const node = document.createElement(tag);
    Object.keys(attrs || {}).forEach((k) => { if (attrs[k] != null) node.setAttribute(k, String(attrs[k])); });
    if (text != null) node.textContent = String(text);
    return node;
  }

  function ensureNotesPanel() {
    let panel = document.getElementById("v9WsNotesPanel");
    if (panel || typeof document.createElement !== "function") return panel;
    const bench = document.getElementById("v9WsWorkbench");
    if (!bench) return null;
    panel = mkEl("section", { id: "v9WsNotesPanel", class: "v9-ws-notes-panel hidden", "aria-label": "Project Notes and Handoffs" });
    bench.appendChild(panel);
    return panel;
  }

  function ensureSubNav() {
    let nav = document.getElementById("v9WsSubNav");
    if (!nav && typeof document.createElement === "function") {
      const bar = document.getElementById("v9WsContextBar");
      if (!bar) return null;
      nav = mkEl("div", { id: "v9WsSubNav", class: "va-tb-group v9-ws-subnav", role: "tablist", "aria-label": "Workspace section" });
      const bFiles = mkEl("button", { type: "button", id: "v9WsTabFiles", class: "va-tb-btn", role: "tab", "data-v9-wssub": "files" }, "Files & Captures");
      const bNotes = mkEl("button", { type: "button", id: "v9WsTabNotes", class: "va-tb-btn", role: "tab", "data-v9-wssub": "notes" }, "Notes & Handoffs");
      bNotes.appendChild(document.createTextNode(" "));
      bNotes.appendChild(mkEl("span", { id: "v9WsSubNotesBadge", class: "v9-tab-count hidden" }, "0"));
      nav.appendChild(bFiles);
      nav.appendChild(bNotes);
      const copyBtn = document.getElementById("v9CopySessBtn");
      if (copyBtn && copyBtn.parentElement === bar) bar.insertBefore(nav, copyBtn);
      else bar.appendChild(nav);
    }
    if (nav && nav.dataset && nav.dataset.v9SubBound !== "1") {
      nav.dataset.v9SubBound = "1";
      nav.querySelectorAll("[data-v9-wssub]").forEach((btn) => btn.addEventListener("click", () => setSubView(btn.getAttribute("data-v9-wssub"))));
      V9.initTabsA11y?.(nav, (tab) => setSubView(tab.getAttribute("data-v9-wssub")));
    }
    return nav;
  }

  function ensureProjSignalBadge() {
    let badge = document.getElementById("v9WsProjSignalBadge");
    if (badge || typeof document.createElement !== "function") return badge;
    const bar = document.getElementById("v9WsContextBar");
    if (!bar) return null;
    badge = mkEl("button", { type: "button", id: "v9WsProjSignalBadge", class: "v9-ghost-btn v9-ghost-btn-sm v9-ws-notes-proj-signal hidden" });
    badge.addEventListener("click", () => {
      const pid = (V9.state.bucket && V9.state.bucket.project_id) || V9.state.soloProject || "";
      setSubView("notes", pid ? { projectId: pid } : undefined);
    });
    const sep = document.getElementById("v9WsSep");
    if (sep && sep.parentElement === bar) bar.insertBefore(badge, sep);
    else bar.appendChild(badge);
    return badge;
  }

  function updateSignals(notesData, signalsArg) {
    const tree = V9.state.wsTree;
    const sig = signalsArg || V9.WorkspaceNotes?.countSignals?.(notesData || V9.state.notesData, tree) || {
      geminiCount: 0, stagedHandoffs: Number(tree?.queue?.staged_count || 0), byProject: {},
    };
    const total = Number(sig.geminiCount || 0) + Number(sig.stagedHandoffs || 0);
    const subBadge = document.getElementById("v9WsSubNotesBadge");
    if (subBadge) { subBadge.textContent = String(total); subBadge.classList.toggle("hidden", total <= 0); }
    const projBadge = ensureProjSignalBadge();
    if (projBadge) {
      const pid = (V9.state.bucket && V9.state.bucket.project_id) || V9.state.soloProject || "";
      const pSig = (pid && sig.byProject && sig.byProject[pid]) || null;
      const parts = [];
      if (pSig && pSig.gemini > 0) parts.push(`@gemini ${pSig.gemini}`);
      if (pSig && pSig.handoffs > 0) parts.push(`${pSig.handoffs} handoff${pSig.handoffs === 1 ? "" : "s"}`);
      projBadge.textContent = parts.join(" · ");
      projBadge.classList.toggle("hidden", parts.length === 0);
      projBadge.title = parts.length ? `Open Notes & Handoffs for ${pid}` : "";
    }
  }

  function applyWorkspaceMode(mode) {
    const next = new Set(["split", "docs", "captures"]).has(mode) ? mode : "split";
    V9.state.wsMode = next;
    const isPhone = window.innerWidth < 760;
    if (!isPhone) closeCapturesModal();
    const effective = isPhone ? "docs" : next;
    const splitEl = document.getElementById("v9WsSplit"), docPane = document.getElementById("v9DocPane");
    const galPane = document.getElementById("v9GalPane"), capBtn = document.getElementById("v9OpenCapturesBtn");
    if (splitEl) splitEl.setAttribute("data-ws-mode", effective);
    if (docPane) docPane.classList.toggle("hidden", effective === "captures");
    if (galPane && !galPane.closest("dialog")) galPane.classList.toggle("hidden", effective === "docs");
    if (capBtn) capBtn.classList.toggle("hidden", !isPhone);
    document.querySelectorAll("[data-v9-wsmode]").forEach((b) => b.setAttribute("aria-pressed", String(b.getAttribute("data-v9-wsmode") === effective)));
  }

  function setSubView(sub, opts) {
    const next = normalizeSubView(sub);
    if (V9.WorkspacesState?.setWsSubView) V9.WorkspacesState.setWsSubView(next);
    else V9.state.wsSubView = next;
    if (!opts?.skipUrlSync) V9.syncUrlState?.();
    ensureSubNav();
    const splitEl = document.getElementById("v9WsSplit"), notesPanel = ensureNotesPanel(), modeGrp = document.querySelector("#v9TopbarWorkspaceCtrl .va-tb-group");
    document.querySelectorAll("[data-v9-wssub]").forEach((btn) => {
      const on = normalizeSubView(btn.getAttribute("data-v9-wssub")) === next;
      btn.setAttribute("aria-selected", String(on)); btn.setAttribute("tabindex", on ? "0" : "-1");
    });
    if (modeGrp) modeGrp.classList.toggle("hidden", next === "notes");
    if (next === "notes") {
      closeCapturesModal();
      if (splitEl) splitEl.classList.add("hidden");
      if (notesPanel) { notesPanel.classList.remove("hidden"); V9.WorkspaceNotes?.loadAndRender?.(notesPanel, opts); }
    } else {
      if (notesPanel) notesPanel.classList.add("hidden");
      if (splitEl) splitEl.classList.remove("hidden");
      applyWorkspaceMode(V9.state.wsMode);
    }
    return next;
  }

  function shortDocTabLabel(doc) {
    const raw = String((doc && (doc.name || doc.rel_path)) || "");
    const base = raw.split("/").pop() || raw;
    const low = base.toLowerCase();
    if (low === "implementation_plan.md") return "plan.md";
    if (low === "gemini_research_handoff.md") return "handoff.md";
    return base;
  }

  function renderDocTabs(docs) {
    const host = document.getElementById("v9DocTabs");
    if (!host) return;
    if (!docs.length) {
      host.innerHTML = `<span class="va-meta-inline">No markdown files</span>`;
      return;
    }
    host.innerHTML = docs.map((d) => {
      const active = d.rel_path === V9.state.currentDocPath;
      const lbl = shortDocTabLabel(d);
      return `<button type="button" role="tab" class="va-tab" data-doc-tab="${V9.escHtml(d.rel_path)}" title="${V9.escHtml(d.rel_path)}" aria-selected="${active}" tabindex="${active ? 0 : -1}">${V9.escHtml(lbl)}</button>`;
    }).join("");
    host.querySelectorAll("[data-doc-tab]").forEach((tab) => {
      tab.addEventListener("click", () => viewDoc(tab.getAttribute("data-doc-tab")));
    });
    V9.initTabsA11y(host, (tab) => viewDoc(tab.getAttribute("data-doc-tab")));
  }

  async function viewDoc(relPath) {
    if (!relPath || !V9.state.selectedSession) return;
    const seq = ++docSeq;
    V9.state.currentDocPath = relPath;
    document.querySelectorAll("#v9DocTabs [data-doc-tab]").forEach((tab) => {
      const hit = tab.getAttribute("data-doc-tab") === relPath;
      tab.setAttribute("aria-selected", String(hit));
      tab.setAttribute("tabindex", hit ? "0" : "-1");
    });
    try {
      const resp = V9.state.demoMode
        ? await V9.DemoAdapter.getDemoDocFile(relPath, V9.state.bucket)
        : await V9.apiFetch(`/web/api/sessions/${encodeURIComponent(V9.state.selectedSession)}/file?path=${encodeURIComponent(relPath)}`);
      if (seq !== docSeq) return;
      V9.Markdown.renderDocument(resp, V9.state.bucket, (url, alt) => {
        V9.Lightbox.openSingle([{ name: alt, signed_url: url, rel_path: url }], 0);
      });
    } catch (err) {
      if (seq !== docSeq) return;
      if (err.status === 401 || err.status === 403) {
        V9.handleUnauthorized?.("Session locked (401) — enter passphrase to read artifacts.");
        return;
      }
      const contentEl = document.getElementById("v9DocContent");
      if (contentEl) contentEl.innerHTML = `<div class="v9-empty">Could not load document: ${V9.escHtml(err.message)}</div>`;
    }
  }

  function pickDefaultDoc(docs) {
    if (!docs.length) return "";
    const pref = ["walkthrough.md", "task.md", "implementation_plan.md", "INDEX.md"];
    for (const p of pref) {
      const hit = docs.find((d) => String(d.name || "").toLowerCase() === p.toLowerCase());
      if (hit) return hit.rel_path;
    }
    return docs[0].rel_path;
  }

  function maybeOpenPendingArtifact(bucket) {
    const target = V9.state.pendingArtifact;
    if (!target || !bucket || !V9.Lightbox) return;
    V9.state.pendingArtifact = "";
    const allImgs = [...(bucket.visual_artifacts || []), ...(bucket.repo_visual_assets || [])];
    const base = target.split("/").pop();
    const hitIdx = allImgs.findIndex((it) => it.rel_path === target || it.name === target || it.name === base);
    if (hitIdx >= 0) V9.Lightbox.openSingle(allImgs, hitIdx);
  }

  async function selectSession(cid) {
    if (!cid) return;
    const seq = ++bucketSeq;
    const expectedDemo = Boolean(V9.state.demoMode);
    V9.state.selectedSession = cid;
    document.querySelectorAll("#v9NavRail [data-rail-sess]").forEach((b) => {
      b.setAttribute("aria-current", String(b.getAttribute("data-rail-sess") === cid));
    });
    try {
      const bucket = expectedDemo
        ? await V9.DemoAdapter.getDemoSessionBucket(cid)
        : await V9.apiFetch(`/web/api/sessions/${encodeURIComponent(cid)}/bucket`);
      if (seq !== bucketSeq || Boolean(V9.state.demoMode) !== expectedDemo) return;
      if (!expectedDemo && !isLiveAuth()) return;
      V9.state.bucket = bucket;
      const titleEl = document.getElementById("v9WsTitle");
      const sidEl = document.getElementById("v9WsShortId");
      const projBtn = document.getElementById("v9WsProjBtn");
      const sepEl = document.getElementById("v9WsSep");
      const projNameEl = document.getElementById("v9WsProjName");
      const projDotEl = document.getElementById("v9WsProjDot");
      const hasProj = Boolean(bucket.project_id && bucket.project_name);
      if (projBtn) projBtn.classList.toggle("hidden", !hasProj);
      if (sepEl) sepEl.classList.toggle("hidden", !hasProj);
      if (projNameEl) projNameEl.textContent = bucket.project_name || "";
      if (projDotEl && hasProj) {
        const proj = V9.ProjectView?.findProjectInBundle?.(V9.state.bundle, bucket.project_id);
        const slot = proj && proj.color_slot != null ? proj.color_slot : 0;
        projDotEl.style.background = V9.getSeriesColor ? V9.getSeriesColor(slot) : "var(--accent-primary)";
      }
      if (titleEl) titleEl.textContent = bucket.title || cid.slice(0, 8);
      if (sidEl) sidEl.textContent = cid.slice(0, 8);
      updateSignals();
      const docs = (bucket.artifacts || []).filter((a) => /\.(md|markdown|txt)$/i.test(a.name || a.rel_path || ""));
      const initialDoc = pickDefaultDoc(docs);
      V9.state.currentDocPath = initialDoc;
      renderDocTabs(docs);
      if (V9.Gallery) V9.Gallery.renderBucketGallery(bucket);
      maybeOpenPendingArtifact(bucket);
      if (initialDoc) { await viewDoc(initialDoc); if (seq !== bucketSeq) return; }
      else V9.Markdown.renderDocument(null, bucket);
    } catch (err) {
      if (seq !== bucketSeq) return;
      if (err.status === 401 || err.status === 403) { V9.handleUnauthorized?.("Session locked (401) — enter passphrase to continue."); return; }
      V9.showToast(`Session load failed: ${err.message}`);
    }
  }

  function sessionTs(s) {
    if (!s) return 0;
    const raw = Number(s.last_updated_ts || 0);
    if (raw > 0) return raw;
    if (s.last_updated) { const ms = Date.parse(s.last_updated); if (Number.isFinite(ms)) return ms / 1000; }
    return 0;
  }

  function pickLatestSessionId(tree, projectId) {
    const projs = (tree && tree.projects) || [];
    const scope = projectId ? projs.filter((p) => p && p.project_id === projectId) : projs;
    let bestId = ""; let bestTs = -1;
    for (const p of scope) {
      for (const s of (p.sessions || [])) {
        if (!s || !s.conversation_id) continue;
        const ts = sessionTs(s);
        if (!bestId || ts >= bestTs) { bestTs = ts; bestId = s.conversation_id; }
      }
    }
    return bestId || (tree && tree.selected_session) || "";
  }

  async function initWorkspace(forceRefresh) {
    const seq = ++initSeq;
    const expectedDemo = Boolean(V9.state.demoMode);
    if (!expectedDemo && !isLiveAuth()) return;
    try {
      let tree = V9.state.wsTree;
      if (!tree || forceRefresh) {
        tree = expectedDemo
          ? V9.DemoAdapter.getDemoWorkspaceTree()
          : await V9.apiFetch("/web/api/workspace/tree?include_captures=0");
        if (seq !== initSeq || Boolean(V9.state.demoMode) !== expectedDemo) return;
        if (!expectedDemo && !isLiveAuth()) return;
        V9.state.wsTree = tree;
        if (!expectedDemo && V9.state.passphrase) {
          localStorage.setItem("nexus_passphrase", V9.state.passphrase);
          sessionStorage.setItem("nexus_passphrase", V9.state.passphrase);
        }
      }
      updateSessionCountBadges(tree);
      if (V9.Hierarchy && V9.state.railOpen) V9.Hierarchy.renderHierarchy(V9.state.bundle);
      ensureSubNav();
      setSubView(V9.state.wsSubView, { skipUrlSync: true });
      updateSignals();
      const firstSid = V9.state.selectedSession || pickLatestSessionId(tree, V9.state.soloProject || "") || pickLatestSessionId(tree);
      if (!firstSid) {
        const titleEl = document.getElementById("v9WsTitle");
        if (titleEl) titleEl.textContent = "No workspace sessions found";
        return;
      }
      if (!V9.state.bucket || V9.state.bucket.conversation_id !== firstSid) {
        await selectSession(firstSid);
        if (seq !== initSeq || Boolean(V9.state.demoMode) !== expectedDemo) return;
        V9.syncUrlState?.();
      }
    } catch (err) {
      if (seq !== initSeq) return;
      if (err.status === 401 || err.status === 403) { V9.handleUnauthorized?.("Session locked (401) — enter passphrase to continue."); return; }
      const host = document.getElementById("v9DocContent");
      if (host) host.innerHTML = `<div class="v9-empty">${V9.escHtml(err.message)}</div>`;
    }
  }

  function resetSensitiveState() {
    initSeq += 1; bucketSeq += 1; docSeq += 1; queuedFiles = []; V9.state.docMode = "rendered";
    document.getElementById("v9DocRawBtn")?.setAttribute("aria-pressed", "false");
    ["v9WsProjBtn", "v9WsProjSignalBadge", "v9WsSubNotesBadge", "v9WsSep"].forEach((id) => document.getElementById(id)?.classList.add("hidden"));
    const dlg = document.getElementById("v9UploadDialog"); if (dlg && dlg.open) dlg.close();
    closeCapturesModal();
    const inp = document.getElementById("v9UploadInput"); if (inp) inp.value = "";
    ["v9DocTabs", "v9DocContent", "v9DocMeta", "v9WsProjName", "v9WsTitle", "v9WsShortId", "v9UploadList", "v9UploadResult"].forEach((id) => {
      const el = document.getElementById(id); if (el) el.innerHTML = "";
    });
    ["v9WsCount", "v9WsPaneCount", "v9WsSubNotesBadge"].forEach((id) => { const el = document.getElementById(id); if (el) el.textContent = "0"; });
    V9.WorkspaceNotes?.reset?.(); setSubView("docs", { skipUrlSync: true });
  }

  const getUploadProjects = () => (V9.state.tree?.projects || V9.state.wsTree?.projects || []);
  const projKey = (p) => String((p && (p.project_slug || p.project_id || p.slug || p.project_name)) || "");

  function populateUploadSessions(projSel, sessSel, preferredCid) {
    if (!sessSel) return;
    const proj = getUploadProjects().find((p) => projKey(p) === (projSel ? projSel.value : ""));
    sessSel.innerHTML = "";
    sessSel.appendChild(mkEl("option", { value: "auto" }, "Latest session in project"));
    let matched = false;
    (Array.isArray(proj?.sessions) ? proj.sessions : []).forEach((s) => {
      const cid = String(s?.conversation_id || s?.session_id || "");
      if (!cid) return;
      sessSel.appendChild(mkEl("option", { value: cid }, `${String(s.title || cid.slice(0, 8))} (${cid.slice(0, 8)})`));
      if (preferredCid && cid === preferredCid) matched = true;
    });
    sessSel.value = matched ? preferredCid : "auto";
  }

  function populateUploadTargets() {
    const projSel = document.getElementById("v9UploadProjectSelect"), sessSel = document.getElementById("v9UploadSessionSelect");
    const projects = getUploadProjects();
    if (projSel) {
      projSel.innerHTML = "";
      projects.forEach((p) => { const k = projKey(p); if (k) projSel.appendChild(mkEl("option", { value: k }, p.project_name || k)); });
      const curCid = V9.state.selectedSession || "";
      const owner = curCid ? projects.find((p) => (p.sessions || []).some((s) => (s.conversation_id || s.session_id) === curCid)) : null;
      const pref = V9.state.selectedProject || V9.state.selectedProjectId || V9.state.bucket?.project_id || (owner ? projKey(owner) : "") || "";
      if (pref && Array.from(projSel.options).some((o) => o.value === pref)) projSel.value = pref;
      else if (projSel.options.length) projSel.value = projSel.options[0].value;
    }
    populateUploadSessions(projSel, sessSel, V9.state.selectedSession || "");
  }

  function setUploadFiles(fileList) {
    const listEl = document.getElementById("v9UploadList"), submitBtn = document.getElementById("v9UploadSubmitBtn");
    queuedFiles = Array.from(fileList || []).slice(0, 30);
    if (listEl) listEl.textContent = queuedFiles.length ? `${queuedFiles.length} file(s): ${queuedFiles.map((f) => f.name).join(", ")}` : "No files queued.";
    if (submitBtn) submitBtn.disabled = queuedFiles.length === 0 || V9.state.demoMode;
  }

  function openUploadWithFiles(fileList) {
    const dlg = document.getElementById("v9UploadDialog"), inp = document.getElementById("v9UploadInput"), resEl = document.getElementById("v9UploadResult");
    if (inp) inp.value = "";
    populateUploadTargets();
    setUploadFiles(fileList || []);
    if (resEl) resEl.textContent = V9.isStaticShowcase?.() ? "Read-only interactive showcase — file staging is disabled in static preview." : (V9.state.demoMode ? "Demo preview mode: unlock live session to upload files." : "");
    if (dlg && !dlg.open) dlg.showModal();
  }

  function bindWorkspaceDropzones() {
    const zones = ["v9GalPane", "v9WsWorkbench"].map((id) => document.getElementById(id)).filter(Boolean);
    const clearAll = () => zones.forEach((z) => z.classList.remove("is-drop-over"));
    zones.forEach((el) => {
      el.addEventListener("dragover", (e) => {
        const types = e.dataTransfer?.types;
        if (types && !Array.from(types).includes("Files")) return;
        e.preventDefault(); el.classList.add("is-drop-over");
      });
      el.addEventListener("dragleave", (e) => { if (!e.relatedTarget || !el.contains(e.relatedTarget)) el.classList.remove("is-drop-over"); });
      el.addEventListener("drop", (e) => {
        e.preventDefault(); e.stopPropagation(); clearAll();
        if (e.dataTransfer?.files?.length) openUploadWithFiles(e.dataTransfer.files);
      });
    });
  }

  function bindUploadModal() {
    const dlg = document.getElementById("v9UploadDialog"), drop = document.getElementById("v9UploadDrop");
    const inp = document.getElementById("v9UploadInput"), resEl = document.getElementById("v9UploadResult");
    const submitBtn = document.getElementById("v9UploadSubmitBtn"), projSel = document.getElementById("v9UploadProjectSelect"), sessSel = document.getElementById("v9UploadSessionSelect");
    document.getElementById("v9OpenUploadBtn")?.addEventListener("click", () => openUploadWithFiles([]));
    document.getElementById("v9UploadCloseBtn")?.addEventListener("click", () => dlg?.close());
    document.getElementById("v9UploadCancelBtn")?.addEventListener("click", () => dlg?.close());
    projSel?.addEventListener("change", () => populateUploadSessions(projSel, sessSel, V9.state.selectedSession || ""));
    drop?.addEventListener("click", () => inp?.click());
    drop?.addEventListener("dragover", (e) => { e.preventDefault(); drop.classList.add("is-over"); });
    drop?.addEventListener("dragleave", () => drop.classList.remove("is-over"));
    drop?.addEventListener("drop", (e) => { e.preventDefault(); drop.classList.remove("is-over"); setUploadFiles(e.dataTransfer?.files); });
    inp?.addEventListener("change", () => setUploadFiles(inp.files));
    bindWorkspaceDropzones();
    submitBtn?.addEventListener("click", async () => {
      const projSlug = projSel?.value || "", sessId = sessSel?.value || "";
      const useWs = Boolean(projSel || sessSel) && Boolean(projSlug || sessId);
      if (!queuedFiles.length || V9.state.demoMode || (!useWs && !V9.state.selectedSession)) return;
      const fd = new FormData();
      queuedFiles.forEach((f) => fd.append("files", f));
      const lbl = document.getElementById("v9UploadLabelInput")?.value.trim() || "";
      if (lbl) fd.append("label", lbl);
      if (useWs) { if (projSlug) fd.append("project_slug", projSlug); if (sessId) fd.append("session_id", sessId); }
      const url = useWs ? "/web/api/workspaces/upload" : `/web/api/sessions/${encodeURIComponent(V9.state.selectedSession)}/upload`;
      submitBtn.disabled = true;
      try {
        const prevCid = V9.state.selectedSession, r = await V9.apiFetch(url, { method: "POST", body: fd });
        if (resEl) resEl.textContent = `Uploaded ${r.file_count || queuedFiles.length} file(s) -> ${r.folder_name || "uploads"}`;
        const targetCid = r.conversation_id || prevCid;
        if (targetCid) {
          if (targetCid !== prevCid && r.project_id) { V9.state.selectedProjectId = r.project_id; V9.state.openProjects?.add?.(r.project_id); }
          await selectSession(targetCid);
          if (targetCid !== prevCid) { V9.syncUrlState?.(); V9.Hierarchy?.renderHierarchy?.(V9.state.bundle); }
        }
      } catch (err) {
        if (err.status === 401 || err.status === 403) { V9.handleUnauthorized?.("Session locked (401) — enter passphrase to upload."); return; }
        if (resEl) resEl.textContent = `Upload error: ${err.message}`;
      } finally { submitBtn.disabled = false; }
    });
  }

  function bindWorkspaceControls() {
    ensureSubNav();
    const $ = (id) => document.getElementById(id);
    document.querySelectorAll("[data-v9-wsmode]").forEach((btn) => btn.addEventListener("click", () => applyWorkspaceMode(btn.getAttribute("data-v9-wsmode"))));
    $("v9DocRawBtn")?.addEventListener("click", (e) => {
      const isRaw = V9.state.docMode === "raw";
      V9.state.docMode = isRaw ? "rendered" : "raw";
      e.currentTarget.setAttribute("aria-pressed", String(!isRaw));
      if (V9.state.currentDocPath) viewDoc(V9.state.currentDocPath);
    });
    $("v9WsProjBtn")?.addEventListener("click", () => { const pid = V9.state.bucket?.project_id; if (pid && V9.openProjectAnalytics) V9.openProjectAnalytics(pid); });
    $("v9DocPrintBtn")?.addEventListener("click", () => window.print());
    $("v9CopySessBtn")?.addEventListener("click", () => { if (V9.state.selectedSession) V9.copyText(V9.state.selectedSession, `Copied ${V9.state.selectedSession.slice(0, 8)}`); });
    $("v9OpenCapturesBtn")?.addEventListener("click", () => openCapturesModal());
    $("v9CapturesCloseBtn")?.addEventListener("click", () => { closeCapturesModal(); applyWorkspaceMode(V9.state.wsMode); });
    $("v9CapturesDialog")?.addEventListener("close", (e) => { if (!e.currentTarget?.open) { closeCapturesModal(); applyWorkspaceMode(V9.state.wsMode); } });
    if (typeof window !== "undefined" && typeof window.addEventListener === "function") {
      window.addEventListener("v9-display-prefs-changed", () => {
        if (V9.state.surfaceView === "workspace" && normalizeSubView(V9.state.wsSubView) === "notes") V9.WorkspaceNotes?.render?.($("v9WsNotesPanel"), V9.state.notesData);
      });
    }
    bindUploadModal();
  }

  bindWorkspaceControls();
  V9.Workspace = {
    initWorkspace, selectSession, updateSessionCountBadges, resetSensitiveState, pickLatestSessionId,
    setSubView, updateSignals, openUploadWithFiles,
    syncResponsiveMode: () => (normalizeSubView(V9.state.wsSubView) === "notes" ? setSubView("notes", { skipUrlSync: true }) : applyWorkspaceMode(V9.state.wsMode)),
  };
})();
