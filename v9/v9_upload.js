/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 — Multi-Project Batch Upload Modal & Project Scratchpad Loader */
(() => {
  const V9 = (window.AgyV9 = window.AgyV9 || window.V9 || {});
  if (!window.V9) window.V9 = V9;
  const $ = (id) => (typeof document !== "undefined" ? document.getElementById(id) : null);
  let queuedFiles = [], uploadTargetMode = "session", isUploading = false, uploadEpoch = 0;

  const mkEl = (tag, attrs, text) => { const n = document.createElement(tag); Object.keys(attrs || {}).forEach((k) => { if (attrs[k] != null) n.setAttribute(k, String(attrs[k])); }); if (text != null) n.textContent = String(text); return n; };
  const getDocProjects = (tree) => { const col = typeof V9.ProjectsModal?.collectProjects === "function" ? V9.ProjectsModal.collectProjects(V9.state.bundle, tree || V9.state.wsTree, V9.state.notesData) : []; return (Array.isArray(col) && col.length) ? col : (V9.state.tree?.projects || tree?.projects || V9.state.wsTree?.projects || []); };
  const projKey = (p) => String((p && (p.slug || p.project_slug || p.repo_slug || p.project_id || p.project_name)) || "").trim();
  const findProj = (projects, key) => { const low = String(key || "").trim().toLowerCase(); return low ? projects.find((p) => p && [projKey(p), p.project_id, p.slug, p.project_slug, p.repo_slug].some((v) => String(v || "").trim().toLowerCase() === low)) || null : null; };
  const isRetiredSession = (s) => Boolean(!s || s.is_retired || /^(?:RET|RETIRED)$/i.test(String(s.status || "").trim()));
  const getNonRetiredSessions = (proj) => (Array.isArray(proj?.sessions) ? proj.sessions : []).filter((s) => Boolean(s && (s.conversation_id || s.session_id) && !isRetiredSession(s)));
  const setStatusText = (msg) => { const el = $("v9UploadResult"); if (!el) return; el.setAttribute("role", "status"); el.setAttribute("aria-live", "polite"); el.textContent = msg == null ? "" : String(msg); };
  function setUploadTargetMode(mode) {
    uploadTargetMode = mode === "project_scratchpad" ? "project_scratchpad" : "session";
    const isPad = uploadTargetMode === "project_scratchpad", sessSel = $("v9UploadSessionSelect"), projSel = $("v9UploadProjectSelect"), titleEl = $("v9UploadTitle");
    document.querySelectorAll("[data-v9-upload-target]").forEach((b) => b.setAttribute("aria-pressed", String(b.getAttribute("data-v9-upload-target") === uploadTargetMode)));
    if (sessSel) { sessSel.disabled = isPad; sessSel.closest("label")?.classList?.toggle("hidden", isPad); }
    if (titleEl) titleEl.textContent = isPad ? "Stage Project Scratchpad" : "Stage Session Captures";
    if (!V9.state.demoMode && !V9.isStaticShowcase?.() && $("v9UploadRefBar")?.classList?.contains("hidden")) {
      setStatusText(isPad ? `Shared Project Scratchpad (.projects/${projSel?.value || "<slug>"}/scratch)` : "");
    }
  }
  function populateUploadSessions(projSel, sessSel, preferredCid) {
    if (!sessSel) return { hasLiveSession: false, totalSessions: 0, proj: null };
    const proj = findProj(getDocProjects(), projSel ? projSel.value : ""), all = Array.isArray(proj?.sessions) ? proj.sessions : [], live = getNonRetiredSessions(proj);
    sessSel.innerHTML = "";
    sessSel.appendChild(mkEl("option", { value: "auto" }, live.length ? "Latest active session (Auto -> Scratchpad if retired)" : "Auto (Project Scratchpad if retired)"));
    let matched = false;
    all.forEach((s) => {
      const cid = String(s?.conversation_id || s?.session_id || ""); if (!cid) return;
      sessSel.appendChild(mkEl("option", { value: cid }, `${String(s.title || cid.slice(0, 8))} (${cid.slice(0, 8)})${isRetiredSession(s) ? " [retired]" : ""}`));
      if (preferredCid && cid === preferredCid) matched = true;
    });
    sessSel.value = matched ? preferredCid : "auto";
    return { hasLiveSession: live.length > 0, totalSessions: all.length, proj };
  }
  function populateUploadTargets() {
    const projSel = $("v9UploadProjectSelect"), sessSel = $("v9UploadSessionSelect"), projects = getDocProjects();
    if (projSel) {
      projSel.innerHTML = "";
      projects.forEach((p) => { const k = projKey(p); if (k) projSel.appendChild(mkEl("option", { value: k }, p.project_name || k)); });
      const curCid = V9.state.selectedSession || "", owner = curCid ? projects.find((p) => (p.sessions || []).some((s) => (s.conversation_id || s.session_id) === curCid)) : null;
      const pref = String(V9.state.soloProject || V9.state.selectedProject || V9.state.selectedProjectId || V9.state.bucket?.project_id || (owner ? projKey(owner) : "") || "");
      const hit = findProj(projects, pref);
      if (hit) projSel.value = projKey(hit); else if (projSel.options.length) projSel.value = projSel.options[0].value;
    }
    return populateUploadSessions(projSel, sessSel, V9.state.selectedSession || "");
  }
  function setUploadFiles(fileList) {
    const listEl = $("v9UploadList"), submitBtn = $("v9UploadSubmitBtn");
    queuedFiles = Array.from(fileList || []).slice(0, 30);
    if (listEl) listEl.textContent = queuedFiles.length ? `${queuedFiles.length} file(s): ${queuedFiles.map((f) => f.name).join(", ")}` : "No files queued.";
    if (submitBtn) submitBtn.disabled = isUploading || queuedFiles.length === 0 || Boolean(V9.state.demoMode);
  }
  function openUploadWithFiles(fileList) {
    const dlg = $("v9UploadDialog"), inp = $("v9UploadInput"), refBar = $("v9UploadRefBar"), refCode = $("v9UploadRefCode");
    if (isUploading) { setStatusText("Upload already in progress — wait for it to finish."); if (dlg && !dlg.open) dlg.showModal(); return; }
    if (inp) inp.value = ""; if (refBar) refBar.classList.add("hidden"); if (refCode) refCode.textContent = "";
    const info = populateUploadTargets();
    setUploadTargetMode(info.hasLiveSession ? "session" : "project_scratchpad");
    setUploadFiles(fileList || []);
    if (V9.isStaticShowcase?.()) setStatusText("Read-only interactive showcase — file staging is disabled in static preview.");
    else if (V9.state.demoMode) setStatusText("Demo preview mode: unlock live session to upload files.");
    if (dlg && !dlg.open) dlg.showModal();
  }
  function extractScratchpadData(payload, fallbackSlug) {
    const rawArr = Array.isArray(payload) ? payload : (Array.isArray(payload?.batches) ? payload.batches : (Array.isArray(payload?.scratchpad_uploads) ? payload.scratchpad_uploads : []));
    const batches = rawArr.length ? rawArr : (payload && (Array.isArray(payload.files) || Array.isArray(payload.uploaded) || Array.isArray(payload.signed_images) || payload.index_content || payload.index_markdown) ? [payload] : []);
    const slug = String(payload?.project_slug || payload?.slug || payload?.repo_slug || batches[0]?.project_slug || fallbackSlug || "project").trim();
    const defScope = String(payload?.media_scope || `project:${slug}`), images = [], seen = new Set();
    const addImg = (item, scope, relBase) => {
      if (!item?.signed_url) return;
      const name = String(item.saved_name || item.original_name || item.name || "capture"), rel = String(item.rel_path || `${relBase}/${name}`), url = String(item.signed_url), sc = String(item.scope || scope || defScope);
      if (seen.has(url) || seen.has(`${sc}::${rel}`)) return;
      seen.add(url); seen.add(`${sc}::${rel}`);
      images.push({ name, scope: sc, rel_path: rel, signed_url: url, size: Number(item.bytes ?? item.size ?? 0), category: "scratchpad" });
    };
    (Array.isArray(payload?.visual_artifacts) ? payload.visual_artifacts : []).forEach((v) => addImg(v, defScope, "scratch"));
    const mdLines = [`# Project Scratchpad (${slug})`, ""];
    let primaryPrompt = String(payload?.app_prompt || "").trim(), primaryRelBase = String(payload?.relative_folder || (payload?.folder_name ? `scratch/${payload.folder_name}` : "scratch")).replace(/\/+$/, "");
    batches.forEach((b, idx) => {
      if (!b || typeof b !== "object") return;
      const relBase = String(b.relative_folder || (b.folder_name ? `scratch/${b.folder_name}` : "scratch")).replace(/\/+$/, ""), sc = String(b.media_scope || defScope);
      if (idx === 0 && relBase !== "scratch") primaryRelBase = relBase;
      if (!primaryPrompt && b.app_prompt) primaryPrompt = String(b.app_prompt).trim();
      const files = Array.isArray(b.files) ? b.files : (Array.isArray(b.uploaded) ? b.uploaded : []), sImgs = Array.isArray(b.signed_images) ? b.signed_images : [];
      files.forEach((f) => addImg(f, sc, relBase)); sImgs.forEach((f) => addImg(f, sc, relBase));
      if (batches.length > 1 || b.folder_name) mdLines.push(`## ${String(b.folder_name || `Batch ${idx + 1}`)}`, "");
      if (b.app_prompt) mdLines.push(`> ${String(b.app_prompt).trim()}`, "");
      const idxMd = String(b.index_content || b.index_markdown || "").trim();
      if (idxMd) mdLines.push(idxMd, "");
      (files.length ? files : sImgs).forEach((f) => {
        const nm = String(f.original_name || f.saved_name || f.name || "file").replace(/[\r\n`*|\[\]()]/g, "") || "file", sz = f.size_formatted || V9.fmtBytes?.(f.bytes ?? f.size ?? 0) || "";
        const sUrl = f.signed_url || sImgs.find((im) => im && (im.name === f.saved_name || im.name === f.name || (f.rel_path && im.rel_path === f.rel_path)))?.signed_url || "";
        mdLines.push(`- **${nm}**${sz ? ` (${sz})` : ""}${sUrl ? ` — ![${nm}](${sUrl})` : ""}`);
      });
      mdLines.push("");
    });
    if (!batches.length && payload?.index_markdown) mdLines.push(String(payload.index_markdown).trim(), "");
    return { slug, batches, images, relPath: `${primaryRelBase}/INDEX.md`, content: mdLines.join("\n").trim(), appPrompt: primaryPrompt };
  }
  function mergeVisuals(existing, incoming) {
    const prev = Array.isArray(existing) ? existing : [], seen = new Set(), fresh = [];
    const keysFor = (x) => {
      if (!x || typeof x !== "object") return [];
      const keys = [], sc = String(x.scope || "").trim(), rp = String(x.rel_path || "").trim();
      if (x.signed_url) keys.push(String(x.signed_url));
      if (sc || rp) keys.push(`${sc}::${rp}`);
      return keys;
    };
    prev.forEach((x) => keysFor(x).forEach((k) => seen.add(k)));
    (Array.isArray(incoming) ? incoming : []).forEach((x) => {
      const ks = keysFor(x);
      if (!ks.length || ks.some((k) => seen.has(k))) return;
      ks.forEach((k) => seen.add(k)); fresh.push(x);
    });
    return fresh.length ? [...fresh, ...prev] : prev;
  }
  function appendPromptBar(promptText, extraBtn) {
    const contentEl = $("v9DocContent");
    if (!contentEl || (!promptText && !extraBtn)) return;
    const bar = mkEl("div", { class: "v9-upload-ref-bar v9-scratchpad-prompt-bar" });
    if (promptText) {
      bar.appendChild(mkEl("code", { class: "v9-upload-ref-code" }, promptText));
      const cp = mkEl("button", { type: "button", class: "v9-nav-btn" }, "Copy Evaluation Prompt");
      cp.addEventListener("click", () => V9.copyText?.(promptText, "Evaluation prompt copied"));
      bar.appendChild(cp);
    }
    if (extraBtn) bar.appendChild(extraBtn);
    contentEl.appendChild(bar);
  }
  function renderScratchpadDoc(docInfo) {
    const doc = docInfo || V9.state.scratchpadDoc;
    if (!doc) return;
    V9.state.scratchpadDoc = doc; V9.state.currentDocPath = doc.rel_path; V9.Workspace?.ensureDocsVisible?.();
    V9.Markdown?.renderDocument?.(doc, V9.state.bucket, (url, alt) => V9.Lightbox?.openSingle?.([{ name: alt, signed_url: url, rel_path: url }], 0));
    appendPromptBar(doc.app_prompt);
  }
  const hasScratchpadUploads = (b) => { const su = b?.scratchpad_uploads; return Array.isArray(su) ? su.length > 0 : Boolean(su && ((Array.isArray(su.batches) && su.batches.length) || (Array.isArray(su.files) && su.files.length) || (Array.isArray(su.visual_artifacts) && su.visual_artifacts.length))); };
  function mergeScratchpadIntoBucket(bucket) {
    if (!bucket || typeof bucket !== "object" || !hasScratchpadUploads(bucket)) return bucket;
    const nextVis = mergeVisuals(bucket.visual_artifacts, extractScratchpadData(bucket.scratchpad_uploads, bucket.slug || bucket.repo_slug || "").images);
    return nextVis === bucket.visual_artifacts ? bucket : { ...bucket, visual_artifacts: nextVis };
  }
  function appendScratchpadSummary(bucket) {
    if (!hasScratchpadUploads(bucket)) return;
    const parsed = extractScratchpadData(bucket.scratchpad_uploads, bucket.slug || bucket.repo_slug || "");
    if (!parsed.batches.length && !parsed.images.length && !parsed.appPrompt) return;
    const openBtn = mkEl("button", { type: "button", class: "v9-nav-btn" }, `Open Scratchpad INDEX.md (${parsed.batches.length || 1})`);
    openBtn.addEventListener("click", () => renderScratchpadUpload(bucket.scratchpad_uploads, parsed.slug));
    appendPromptBar(parsed.appPrompt || `Project Scratchpad (${parsed.slug})`, openBtn);
  }
  function mergeBatches(existing, incoming) {
    const prev = Array.isArray(existing) ? existing : [], inc = Array.isArray(incoming) ? incoming : [];
    if (!inc.length) return prev;
    if (!prev.length) return inc;
    const seenKeys = new Set(), seenRefs = new Set(), out = [];
    const keyOf = (b) => String(b?.folder_name || b?.batch_folder || b?.relative_folder || "").trim();
    [...inc, ...prev].forEach((b) => {
      if (!b || typeof b !== "object" || seenRefs.has(b)) return;
      const k = keyOf(b);
      if (k) { if (seenKeys.has(k)) return; seenKeys.add(k); }
      seenRefs.add(b); out.push(b);
    });
    return out;
  }
  function renderScratchpadUpload(r, fallbackSlug) {
    const parsed = extractScratchpadData(r, fallbackSlug);
    if (!parsed.batches.length && !parsed.images.length && !parsed.content) return;
    const base = V9.state.bucket && typeof V9.state.bucket === "object" ? V9.state.bucket : null;
    const sameSlug = Boolean(base && String(base.slug || base.repo_slug || "").trim().toLowerCase() === parsed.slug.toLowerCase());
    if (sameSlug) {
      const prevBatches = Array.isArray(base.scratchpad_uploads) ? base.scratchpad_uploads : extractScratchpadData(base.scratchpad_uploads, parsed.slug).batches;
      V9.state.bucket = { ...base, slug: base.slug || parsed.slug, repo_slug: base.repo_slug || parsed.slug, visual_artifacts: mergeVisuals(base.visual_artifacts, parsed.images), scratchpad_uploads: mergeBatches(prevBatches, parsed.batches) };
    } else {
      V9.state.bucket = { conversation_id: "", repo_slug: parsed.slug, slug: parsed.slug, visual_artifacts: parsed.images, repo_visual_assets: [], artifacts: [], scratchpad_uploads: parsed.batches };
    }
    V9.Gallery?.renderBucketGallery?.(V9.state.bucket);
    renderScratchpadDoc({ rel_path: parsed.relPath, content: parsed.content, raw_content: parsed.content, size: parsed.content.length, app_prompt: parsed.appPrompt });
  }
  async function loadProjectScratchpadBucket(projectSlug, opts) {
    const slug = String(projectSlug || "").trim();
    if (!slug || V9.state.demoMode || typeof V9.apiFetch !== "function") return null;
    try {
      const r = await V9.apiFetch(`/web/api/workspace/scratchpad?project=${encodeURIComponent(slug)}`, { credentials: "same-origin" });
      if (opts?.isStale?.() || !r || r.ok === false) return null;
      const parsed = extractScratchpadData(r, slug);
      if (!parsed.batches.length && !parsed.images.length && !r.index_markdown) return null;
      renderScratchpadUpload(r, slug); return r;
    } catch (err) { if (err && (err.status === 401 || err.status === 403)) throw err; return null; }
  }
  async function submitUploadBatch() {
    if (isUploading) return;
    const projSel = $("v9UploadProjectSelect"), sessSel = $("v9UploadSessionSelect"), submitBtn = $("v9UploadSubmitBtn"), refBar = $("v9UploadRefBar"), refCode = $("v9UploadRefCode");
    const projVal = projSel?.value || "", projObj = findProj(getDocProjects(), projVal);
    const projSlug = String(projObj?.slug || projObj?.repo_slug || projKey(projObj) || projVal || V9.state.bucket?.slug || V9.state.soloProject || "").trim();
    const projId = String(projObj?.project_id || V9.state.bucket?.project_id || V9.state.soloProject || projVal || projSlug).trim();
    const sessId = sessSel?.value || "", hasLive = getNonRetiredSessions(projObj).length > 0;
    const effMode = (uploadTargetMode === "project_scratchpad" || ((!sessId || sessId === "auto") && !hasLive)) ? "project_scratchpad" : "session";
    if (effMode !== uploadTargetMode) setUploadTargetMode(effMode);
    if (V9.isStaticShowcase?.() || V9.state.demoMode) { setStatusText("Upload unavailable in demo or static preview."); return; }
    if (!queuedFiles.length) { setStatusText("Select at least one file to upload."); return; }
    if (!projSlug && !projId && !V9.state.selectedSession) { setStatusText("Select a project or session first."); return; }
    const fd = new FormData(), lbl = $("v9UploadLabelInput")?.value.trim() || "";
    queuedFiles.forEach((f) => fd.append("files", f)); if (lbl) fd.append("label", lbl);
    fd.append("target_mode", effMode); if (projSlug) fd.append("project_slug", projSlug); if (projId) fd.append("project_id", projId);
    if (effMode !== "project_scratchpad" && sessId) fd.append("session_id", sessId);
    const url = (effMode === "project_scratchpad" || Boolean(projSlug || projId || sessId)) ? "/web/api/workspaces/upload" : `/web/api/sessions/${encodeURIComponent(V9.state.selectedSession)}/upload`;
    const epoch = ++uploadEpoch, prevCid = V9.state.selectedSession, prevSlug = String(V9.state.soloProject || V9.state.bucket?.slug || V9.state.bucket?.repo_slug || "").trim();
    const isStale = () => epoch !== uploadEpoch || V9.state.selectedSession !== prevCid || (Boolean(prevSlug) && String(V9.state.soloProject || V9.state.bucket?.slug || V9.state.bucket?.repo_slug || "").trim() !== prevSlug);
    isUploading = true; if (submitBtn) { submitBtn.disabled = true; submitBtn.setAttribute("aria-busy", "true"); }
    setStatusText(`Uploading ${queuedFiles.length} file(s)...`);
    try {
      const r = await V9.apiFetch(url, { method: "POST", body: fd, credentials: "same-origin" });
      if (isStale()) return;
      if (r && r.ok === false) throw new Error(r.error || "Upload failed");
      setStatusText(`Uploaded ${r?.file_count || queuedFiles.length} file(s) -> ${r?.folder_name || "uploads"}`);
      const refText = String(r?.app_prompt || r?.batch_folder || r?.relative_folder || "").trim();
      if (refCode) refCode.textContent = refText; if (refBar) refBar.classList.toggle("hidden", !refText);
      const targetCid = r?.conversation_id || prevCid;
      if (effMode === "project_scratchpad" || r?.target_mode === "project_scratchpad") renderScratchpadUpload(r, projSlug);
      else if (targetCid) {
        if (targetCid !== prevCid && r?.project_id) { V9.state.selectedProjectId = r.project_id; V9.state.openProjects?.add?.(r.project_id); }
        await V9.Workspace?.selectSession?.(targetCid);
        if (epoch !== uploadEpoch) return;
        if (targetCid !== prevCid) { V9.syncUrlState?.(); V9.Hierarchy?.renderHierarchy?.(V9.state.bundle); }
      }
      setUploadFiles([]);
    } catch (err) {
      if (epoch !== uploadEpoch) return;
      if (err?.status === 401) { setStatusText("Session locked (401) — unlock to upload."); V9.handleUnauthorized?.("Session locked (401) — unlock to upload."); }
      else if (err?.status === 403) setStatusText("Upload forbidden (403) — check access scope or origin.");
      else setStatusText(`Upload error: ${err?.message || "Request failed"}`);
    } finally { if (epoch === uploadEpoch) { isUploading = false; if (submitBtn) { submitBtn.disabled = queuedFiles.length === 0 || Boolean(V9.state.demoMode); submitBtn.removeAttribute("aria-busy"); } } }
  }
  function bindWorkspaceDropzones() {
    if (typeof document === "undefined") return;
    const zones = ["v9GalPane", "v9WsWorkbench"].map((id) => $(id)).filter((el) => el && el.dataset?.v9DropBound !== "1");
    const clearAll = () => zones.forEach((z) => z.classList.remove("is-drop-over"));
    zones.forEach((el) => {
      if (el.dataset) el.dataset.v9DropBound = "1";
      el.addEventListener("dragover", (e) => { const t = e.dataTransfer?.types; if (t && !Array.from(t).includes("Files")) return; e.preventDefault(); el.classList.add("is-drop-over"); });
      el.addEventListener("dragleave", (e) => { if (!e.relatedTarget || !el.contains(e.relatedTarget)) el.classList.remove("is-drop-over"); });
      el.addEventListener("drop", (e) => { e.preventDefault(); e.stopPropagation(); clearAll(); if (e.dataTransfer?.files?.length) openUploadWithFiles(e.dataTransfer.files); });
    });
  }
  function bindUploadModal() {
    if (typeof document === "undefined") return;
    bindWorkspaceDropzones();
    const dlg = $("v9UploadDialog"), drop = $("v9UploadDrop"), inp = $("v9UploadInput"), projSel = $("v9UploadProjectSelect"), sessSel = $("v9UploadSessionSelect"), marker = dlg || $("v9UploadSubmitBtn");
    if (!marker || marker.dataset?.v9UploadBound === "1") return;
    if (marker.dataset) marker.dataset.v9UploadBound = "1";
    $("v9OpenUploadBtn")?.addEventListener("click", () => openUploadWithFiles([]));
    $("v9UploadCloseBtn")?.addEventListener("click", () => dlg?.close()); $("v9UploadCancelBtn")?.addEventListener("click", () => dlg?.close());
    document.querySelectorAll("[data-v9-upload-target]").forEach((b) => b.addEventListener("click", () => setUploadTargetMode(b.getAttribute("data-v9-upload-target"))));
    $("v9UploadCopyRefBtn")?.addEventListener("click", () => { const t = $("v9UploadRefCode")?.textContent || ""; if (t) V9.copyText(t, "Reference copied"); });
    projSel?.addEventListener("change", () => { const info = populateUploadSessions(projSel, sessSel, V9.state.selectedSession || ""); setUploadTargetMode(!info.hasLiveSession || uploadTargetMode === "project_scratchpad" ? "project_scratchpad" : "session"); });
    drop?.addEventListener("click", () => inp?.click());
    drop?.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); inp?.click(); } });
    drop?.addEventListener("dragover", (e) => { e.preventDefault(); drop.classList.add("is-over"); });
    drop?.addEventListener("dragleave", () => drop.classList.remove("is-over"));
    drop?.addEventListener("drop", (e) => { e.preventDefault(); drop.classList.remove("is-over"); if (!isUploading) setUploadFiles(e.dataTransfer?.files); });
    inp?.addEventListener("change", () => { if (!isUploading) setUploadFiles(inp.files); });
    $("v9UploadSubmitBtn")?.addEventListener("click", submitUploadBatch);
  }
  function resetState() {
    uploadEpoch += 1; queuedFiles = []; isUploading = false; uploadTargetMode = "session";
    const dlg = $("v9UploadDialog"), inp = $("v9UploadInput"), submitBtn = $("v9UploadSubmitBtn");
    if (dlg && dlg.open) dlg.close(); if (inp) inp.value = "";
    if (submitBtn) { submitBtn.disabled = true; submitBtn.removeAttribute("aria-busy"); }
    $("v9UploadRefBar")?.classList?.add("hidden"); ["v9UploadList", "v9UploadResult", "v9UploadRefCode"].forEach((id) => { const el = $(id); if (el) el.textContent = ""; }); setUploadTargetMode("session");
  }
  bindUploadModal();
  V9.Upload = { setUploadTargetMode, populateUploadSessions, populateUploadTargets, setUploadFiles, openUploadWithFiles, renderScratchpadUpload, renderScratchpadDoc, loadProjectScratchpadBucket, mergeScratchpadIntoBucket, hasScratchpadUploads, appendScratchpadSummary, submitUploadBatch, bindUploadModal, bindWorkspaceDropzones, resetState };
  if (V9.Workspace) V9.Workspace.openUploadWithFiles = openUploadWithFiles;
})();
