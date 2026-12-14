/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 — Scoped & Fleet Handoffs 2-Line Inbox + Reader Shell */
((global) => {
  "use strict";
  const root = global && global.window ? global.window : global;
  const V9 = (root.AgyV9 = root.AgyV9 || root.V9 || {});
  if (!root.V9) root.V9 = V9;

  const hv = { showHistory: false, selectedId: "", visibleTickets: [], rowById: new Map(), hostEl: null, shellEl: null, mainEl: null, reqSeq: 0 };
  const getSt = () => (V9.state = V9.state || {});
  const isLiveAuth = (st = getSt()) => (typeof V9.isLiveAuthenticated === "function"
    ? V9.isLiveAuthenticated() : Boolean(st && !st.demoMode && (st.sessionUnlocked || st.passphrase)));
  const slugify = (s) => String(s || "").trim().toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "");
  const clearNode = (n) => { if (!n) return; if (typeof n.replaceChildren === "function") n.replaceChildren(); else while (n.firstChild) n.removeChild(n.firstChild); };
  const ticketId = (t, idx = 0) => String((t && (t.handoff_id || t.ticket_id || t.id)) || `handoff-${idx}`).trim();

  function el(tag, clsOrAttrs, text, kids) {
    const node = document.createElement(tag);
    if (typeof clsOrAttrs === "string") { if (clsOrAttrs) node.className = clsOrAttrs; }
    else if (clsOrAttrs && typeof clsOrAttrs === "object") {
      Object.entries(clsOrAttrs).forEach(([k, v]) => {
        if (v !== undefined && v !== null && v !== false) { if (k === "class") node.className = String(v); else node.setAttribute(k, v === true ? "" : String(v)); }
      });
    }
    if (text !== undefined && text !== null) node.textContent = String(text);
    if (Array.isArray(kids)) kids.forEach((k) => { if (k) node.appendChild(k); });
    return node;
  }

  const fmtTs = (input, fb) => {
    if (input != null && input !== "" && typeof V9.fmtDateTime === "function") { const out = V9.fmtDateTime(input); if (out) return out; }
    return fb ? String(fb) : "";
  };

  function toSortEpoch(t) {
    const raw = t?.updated_ts ?? t?.updated_at ?? t?.created_at ?? t?.ts ?? 0;
    if (typeof raw === "number") return Number.isFinite(raw) ? raw : 0;
    if (typeof raw === "string" && raw.trim()) { const n = Number(raw); if (Number.isFinite(n)) return n; const ms = Date.parse(raw); return Number.isFinite(ms) ? ms / 1000 : 0; }
    return 0;
  }

  function collectProjectCatalog(st = getSt()) {
    const list = [], seen = new Set();
    const push = (p) => {
      if (!p || typeof p !== "object" || p.is_rollup || p.project_id === "__other_projects__") return;
      const pid = String(p.project_id || p.slug || "").trim();
      if (!pid && !p.project_name) return;
      const k = `${pid.toLowerCase()}|${String(p.project_name || "").toLowerCase()}`;
      if (!seen.has(k)) { seen.add(k); list.push(p); }
    };
    const modal = typeof V9.ProjectsModal?.collectProjects === "function" ? V9.ProjectsModal.collectProjects(st.bundle, st.wsTree, st.notesData) : [];
    (Array.isArray(modal) ? modal : []).forEach(push);
    (Array.isArray(st.wsTree?.projects) ? st.wsTree.projects : []).forEach(push);
    const h = st.bundle?.project_hierarchy || {};
    [h.top_projects, h.other_projects, h.idle_projects, h.other_projects?.projects].forEach((a) => Array.isArray(a) && a.forEach(push));
    (Array.isArray(st.notesData?.project_statuses) ? st.notesData.project_statuses : []).forEach(push);
    if (st.bundle?.project_scope) push(st.bundle.project_scope);
    return list;
  }

  function collectRawTickets(st = getSt()) {
    const byKey = new Map();
    let idx = 0;
    const add = (raw, p) => {
      if (!raw || typeof raw !== "object") return;
      const base = p ? { project_id: raw.project_id || p.project_id || "", project_name: raw.project_name || p.project_name || "", repo_slug: raw.repo_slug || p.repo_slug || p.slug || "", workspace_path: raw.workspace_path || p.workspace_path || "" } : {};
      const m = Object.assign({}, base, raw);
      const idKey = String(m.handoff_id || m.ticket_id || m.id || "").trim() || `__anon_${idx += 1}`;
      const out = Object.assign({}, byKey.get(idKey) || {});
      Object.entries(m).forEach(([k, v]) => {
        if (v !== undefined && v !== null && (v !== "" || out[k] == null) && !(Array.isArray(v) && !v.length && Array.isArray(out[k]) && out[k].length)) out[k] = v;
      });
      byKey.set(idKey, out);
    };
    const demoTree = !st.wsTree && st.demoMode && typeof V9.DemoAdapter?.getDemoWorkspaceTree === "function" ? V9.DemoAdapter.getDemoWorkspaceTree() : null;
    (Array.isArray(st.notesData?.handoff_tickets) ? st.notesData.handoff_tickets : []).forEach((t) => add(t, null));
    (Array.isArray((st.wsTree || demoTree)?.queue?.tickets) ? (st.wsTree || demoTree).queue.tickets : []).forEach((t) => add(t, null));
    collectProjectCatalog(st).forEach((p) => (Array.isArray(p?.staged_handoffs) ? p.staged_handoffs : []).forEach((t) => add(t, p)));
    return Array.from(byKey.values());
  }

  function buildScopeMatcher(scopeRaw, st = getSt()) {
    const raw = String(scopeRaw || "").trim();
    if (!raw) return { scoped: false, label: "", tokens: null };
    const low = raw.toLowerCase(), tokens = new Set([low, low.replace(/^@/, "")]);
    let label = "";
    collectProjectCatalog(st).forEach((p) => {
      const keys = [p.project_id, p.slug, p.repo_slug, p.project_name, slugify(p.project_name)].map((x) => String(x || "").trim().toLowerCase()).filter(Boolean);
      if (keys.some((k) => k === low || k === low.replace(/^@/, ""))) { keys.forEach((k) => tokens.add(k)); if (!label && p.project_name) label = String(p.project_name); }
    });
    return { scoped: true, label: label || raw, tokens };
  }

  function ticketMatchesScope(t, matcher) {
    if (!matcher || !matcher.scoped) return true;
    if (!t || typeof t !== "object") return false;
    const wsTail = String(t.workspace_path || "").replace(/\\/g, "/").replace(/\/+$/, "").split("/").pop();
    return [t.project_id, t.repo_slug, t.slug, t.project_name, slugify(t.project_name), wsTail]
      .some((v) => matcher.tokens.has(String(v || "").trim().toLowerCase()));
  }

  function filterTickets(tickets, opts) {
    const o = typeof opts === "string" ? { soloProject: opts } : (opts && typeof opts === "object" ? opts : {});
    const scopeKey = o.soloProject !== undefined ? o.soloProject : (o.projectId !== undefined ? o.projectId : getSt().soloProject);
    const showHist = o.showHistory !== undefined ? Boolean(o.showHistory) : hv.showHistory;
    const matcher = buildScopeMatcher(scopeKey), rank = { STAGED: 0, IN_WORK: 1, CLAIMED: 1, COMPLETED: 2, SUPERSEDED: 3 };
    return (Array.isArray(tickets) ? tickets : [])
      .filter((t) => t && typeof t === "object" && ticketMatchesScope(t, matcher) && (showHist || !/^(COMPLETED|SUPERSEDED)$/.test(String(t.status || "STAGED").toUpperCase())))
      .sort((a, b) => ((rank[String(a.status || "STAGED").toUpperCase()] ?? 4) - (rank[String(b.status || "STAGED").toUpperCase()] ?? 4)) || (toSortEpoch(b) - toSortEpoch(a)));
  }

  async function copyString(text, label) {
    const val = String(text || "");
    if (!val) return false;
    if (typeof V9.copyText === "function" && await V9.copyText(val, label || "Copied")) return true;
    try { await root.navigator?.clipboard?.writeText?.(val); V9.showToast?.(label || "Copied"); return true; } catch (_e) { return false; }
  }

  async function copyRunPrompt(ticket) {
    const hid = ticketId(ticket, 0), title = String(ticket?.title || hid).trim(), status = String(ticket?.status || "STAGED").toUpperCase();
    const ws = String(ticket?.project_name || ticket?.repo_slug || ticket?.project_id || "workspace").trim();
    const summary = String(ticket?.summary || ticket?.notes || ticket?.wave_label || ticket?.task || ticket?.gotchas || "").trim();
    const prompt = String(ticket?.run_prompt || "").trim() || `Continue handoff ${hid}: ${title} (workspace: ${ws})\nStatus: ${status}${summary ? `\n\n${summary}` : ""}`;
    return copyString(prompt, "Copied run prompt");
  }

  function resolveTargetPid(t) {
    const raw = String(t?.project_id || t?.repo_slug || "").trim();
    if (t?.project_id) return raw;
    const low = String(t?.repo_slug || t?.project_name || "").trim().toLowerCase();
    const hit = low ? collectProjectCatalog().find((p) => [p.project_id, p.slug, p.repo_slug, p.project_name].some((v) => String(v || "").trim().toLowerCase() === low)) : null;
    return String(hit?.project_id || raw || "").trim();
  }

  function openTicketDocs(ticket, sid) {
    const st = getSt(), targetPid = resolveTargetPid(ticket);
    st.selectedSession = sid || "";
    if (!st.soloProject && targetPid) {
      if (typeof V9.CockpitNav?.selectProjectScope === "function") V9.CockpitNav.selectProjectScope(targetPid);
      else { st.soloProject = targetPid; st.selectedProjectId = targetPid; }
      st.selectedSession = sid || "";
    }
    if (typeof V9.CockpitNav?.selectView === "function") V9.CockpitNav.selectView("docs");
    else { V9.Workspace?.setSubView?.("docs"); if (sid) V9.Workspace?.selectSession?.(sid); }
  }

  function isDuplicatePreview(preview, title) {
    const norm = (s) => String(s || "").toLowerCase().replace(/[\s\-.:/\\—–_,;!?'"`()[\]{}…|+&]+/g, " ").trim();
    const normA = norm(preview), normB = norm(title);
    if (!normA) return true;
    if (!normB) return false;
    if (normA === normB) return true;
    if (normA.includes(normB) || normB.includes(normA)) {
      const [longer, shorter] = normA.length >= normB.length ? [normA, normB] : [normB, normA];
      const extra = longer.replace(shorter, " ").trim();
      if ((extra ? extra.split(/\s+/).filter(Boolean).length : 0) < 2) return true;
    }
    const toksA = normA.split(/\s+/).filter(Boolean), toksB = normB.split(/\s+/).filter(Boolean);
    const maxLen = Math.max(toksA.length, toksB.length), setA = new Set(toksA), setB = new Set(toksB);
    let shared = 0; setA.forEach((t) => { if (setB.has(t)) shared += 1; });
    return maxLen > 0 && (shared / maxLen) >= 0.78;
  }

  function truncateSummary(text, maxLen = 170) {
    const clean = String(text || "").trim().replace(/\s+/g, " ");
    if (!clean || clean.length <= maxLen) return clean;
    const sliced = clean.slice(0, maxLen + 1), trimmed = /\s/.test(sliced) ? sliced.replace(/\s+\S*$/, "") : clean.slice(0, maxLen);
    return `${trimmed.replace(/[\s.,;:!?\-—–…]+$/, "") || clean.slice(0, maxLen).trim()}...`;
  }

  function renderLockedSummary(host, st) {
    V9.HandoffDrawer?.close?.({ restoreFocus: false });
    hv.shellEl = null; hv.mainEl = null; hv.rowById.clear();
    const c = st.notesData?.counts || {}, q = st.wsTree?.queue || {};
    const stats = [["Staged", c.staged_count ?? q.staged_count ?? 0], ["In Work", c.in_work_count ?? 0], ["Active Projects", c.active_projects_count ?? 0]]
      .map(([lbl, val]) => el("div", "v9-ws-notes-locked-stat", null, [el("dt", "v9-ws-notes-locked-lbl", lbl), el("dd", "v9-ws-notes-locked-val", String(Math.max(0, Number(val) || 0)))]));
    const card = el("section", { class: "v9-ws-notes-locked-card", "aria-label": "Handoffs locked summary" }, null, [
      el("div", "v9-ws-notes-locked-hdr", null, [el("span", "va-kicker", "Handoffs · Queue Summary"), el("span", { class: "v9-ws-notes-badge", "data-tone": "warn" }, "Locked")]),
      el("dl", "v9-ws-notes-locked-grid", null, stats),
      el("p", "v9-ws-notes-locked-prompt", "Sign in to Studio to view staged handoffs, run prompts, and session docs."),
    ]);
    clearNode(host); host.appendChild(card); return card;
  }

  function buildControlsBar(host, scopedName, counts) {
    const histChk = el("input", { type: "checkbox", id: "v9HandoffsHistoryChk", class: "v9-switch-input", role: "switch", "aria-checked": hv.showHistory ? "true" : "false" });
    histChk.checked = hv.showHistory;
    histChk.addEventListener("change", () => { hv.showHistory = Boolean(histChk.checked); histChk.setAttribute("aria-checked", hv.showHistory ? "true" : "false"); render(host); });
    const refreshBtn = el("button", { type: "button", class: "v9-nav-btn v9-ws-notes-refresh v9-handoffs-refresh" }, "Refresh");
    refreshBtn.addEventListener("click", () => refresh());
    return el("header", "v9-ws-notes-hdr v9-handoffs-hdr", null, [
      el("div", "v9-handoffs-top-row", null, [el("h2", "v9-ws-notes-title v9-handoffs-title", scopedName ? `${scopedName} · Handoffs` : "Handoffs"), refreshBtn]),
      el("div", "v9-handoffs-controls-row", null, [
        el("div", "v9-handoffs-counts", null, [el("span", "v9-ws-notes-age", `${counts.staged} staged \u00b7 ${counts.inWork} in work \u00b7 ${counts.shown} shown`)]),
        el("label", { class: "v9-ws-notes-toggle v9-switch-pill", for: "v9HandoffsHistoryChk" }, null, [
          histChk, el("span", { class: "v9-switch-track", "aria-hidden": "true" }, null, [el("span", "v9-switch-thumb")]), el("span", "", "Completed History"),
        ]),
      ]),
    ]);
  }

  function selectTicketInPlace(targetId) {
    const nextId = String(targetId || "");
    hv.selectedId = nextId;
    let hit = null;
    hv.rowById.forEach((btn, id) => {
      const active = Boolean(nextId && id === nextId);
      btn.classList?.toggle?.("is-selected", active);
      if (active) { btn.setAttribute("aria-current", "true"); hit = btn; } else btn.removeAttribute?.("aria-current");
    });
    return hit;
  }

  const buildDrawerOpts = (ticket, tickets, idx, triggerEl) => ({
    ticket, tickets, index: idx, selectedId: ticketId(ticket, idx), hostEl: hv.hostEl, shellEl: hv.shellEl, mainEl: hv.mainEl, triggerEl,
    onSelect: (_t, nextId) => selectTicketInPlace(nextId), onCopyPrompt: (t) => copyRunPrompt(t),
    onCopyBrief: (txt) => copyString(txt, "Copied brief"), onOpenDocs: (t, sid) => openTicketDocs(t, sid), fmtTs,
  });

  const selectAndOpenTicket = (ticket, hid, idx, triggerEl) => V9.HandoffDrawer?.open?.(buildDrawerOpts(ticket, hv.visibleTickets, idx, selectTicketInPlace(hid) || triggerEl));

  function buildHandoffsList(tickets) {
    hv.rowById.clear();
    const list = el("div", { class: "v9-ws-notes-list v9-ho-list", role: "list", "aria-label": "Handoffs inbox" });
    tickets.forEach((t, idx) => {
      const hid = ticketId(t, idx), status = String(t.status || "STAGED").trim().toUpperCase(), selected = Boolean(hv.selectedId && hid === hv.selectedId);
      const projName = String(t.project_name || t.repo_slug || t.project_id || "").trim(), titleTxt = String(t.title || hid || "Handoff Ticket").trim();
      const tsStr = fmtTs(t.updated_ts || t.updated_at || t.created_at || t.ts, t.relative_age || t.age || "");
      const metaText = [projName, hid].filter(Boolean).join(" \u00b7 ");
      const rowAttrs = { type: "button", class: selected ? "v9-ws-notes-row v9-ho-row is-selected" : "v9-ws-notes-row v9-ho-row", "data-handoff-id": hid, "data-status": status };
      if (selected) rowAttrs["aria-current"] = "true";
      const rowBtn = el("button", rowAttrs, null, [
        el("div", "v9-ws-notes-row-top", null, [
          el("div", "v9-ws-notes-row-main", null, [el("span", { class: "v9-ho-status-dot", "data-status": status, "aria-hidden": "true" }), el("span", "v9-ws-notes-summary", titleTxt)]),
          tsStr ? el("span", "v9-ws-notes-age", tsStr) : null,
        ]),
        el("div", "v9-ws-notes-row-meta", null, [
          el("span", { class: "v9-ws-notes-badge v9-ho-status-tag", "data-status": status, "data-tone": /^(COMPLETED|SUPERSEDED)$/.test(status) ? "muted" : "neutral" }, status.replace(/_/g, " ")),
          metaText ? el("span", "v9-ws-notes-route", metaText) : null,
        ]),
      ]);
      rowBtn.addEventListener("click", () => selectAndOpenTicket(t, hid, idx, rowBtn));
      rowBtn.addEventListener("keydown", (ev) => { if (ev && (ev.key === "Enter" || ev.key === " ")) { ev.preventDefault(); selectAndOpenTicket(t, hid, idx, rowBtn); } });
      hv.rowById.set(hid, rowBtn);
      list.appendChild(rowBtn);
    });
    return list;
  }

  function ensureHandoffsShell(host) {
    if (hv.shellEl && hv.mainEl && hv.shellEl.parentNode === host && hv.mainEl.parentNode === hv.shellEl) { clearNode(hv.mainEl); return { shell: hv.shellEl, main: hv.mainEl }; }
    clearNode(host); hv.shellEl = el("div", "v9-ws-relays-shell v9-handoffs-shell"); hv.mainEl = el("div", "v9-ws-relays-main v9-handoffs-main");
    hv.shellEl.appendChild(hv.mainEl); host.appendChild(hv.shellEl); return { shell: hv.shellEl, main: hv.mainEl };
  }

  function render(containerEl) {
    const host = containerEl || hv.hostEl || (typeof document !== "undefined" ? document.getElementById("v9HandoffsHost") : null);
    if (!host || typeof host.appendChild !== "function" || typeof document.createElement !== "function") return null;
    hv.hostEl = host;
    const st = getSt(), rawTickets = collectRawTickets(st);
    if (!st.demoMode && (st.notesData?.locked === true || (!isLiveAuth(st) && !rawTickets.length))) return renderLockedSummary(host, st);
    const matcher = buildScopeMatcher(st.soloProject, st);
    const scopedAll = filterTickets(rawTickets, { soloProject: st.soloProject, showHistory: true });
    const shown = filterTickets(rawTickets, { soloProject: st.soloProject, showHistory: hv.showHistory });
    hv.visibleTickets = shown;
    const selectedIdx = hv.selectedId ? shown.findIndex((t, i) => ticketId(t, i) === hv.selectedId) : -1;
    if (selectedIdx < 0 && hv.selectedId) hv.selectedId = "";
    const staged = scopedAll.filter((t) => String(t.status || "").toUpperCase() === "STAGED").length;
    const inWork = scopedAll.filter((t) => /^(IN_WORK|CLAIMED)$/.test(String(t.status || "").toUpperCase())).length;
    const { main } = ensureHandoffsShell(host);
    main.appendChild(buildControlsBar(host, matcher.scoped ? matcher.label : "", { staged, inWork, shown: shown.length }));
    if (!shown.length) {
      hv.rowById.clear(); V9.HandoffDrawer?.close?.({ restoreFocus: false });
      const isLoading = Boolean(st.wsTreeLoading || st.notesLoading || (isLiveAuth(st) && !(st.notesData || st.wsTree) && !(st.wsTreeAttempted && st.notesAttempted)));
      if (isLoading) { main.appendChild(el("div", "va-empty-state v9-handoffs-loading", null, [el("p", "va-empty-title", "Loading handoffs\u2026")])); return host; }
      const hiddenHist = !hv.showHistory && scopedAll.length > 0;
      const showHistBtn = hiddenHist ? el("button", { type: "button", class: "v9-nav-btn" }, "Show Completed History") : null;
      if (showHistBtn) showHistBtn.addEventListener("click", () => { hv.showHistory = true; render(host); });
      main.appendChild(el("section", { class: "va-empty-state", "data-kind": hiddenHist ? "filtered" : "empty" }, null, [
        el("h3", "va-empty-title", hiddenHist ? "No active handoffs" : "No handoffs recorded"),
        el("p", "va-empty-copy", hiddenHist ? "Completed and superseded handoffs are hidden until Show Completed History is checked." : "Staged and in-work handoff tickets for this scope will appear here."),
        showHistBtn ? el("div", "va-empty-actions", null, [showHistBtn]) : null,
      ]));
      return host;
    }
    main.appendChild(buildHandoffsList(shown));
    if (V9.HandoffDrawer?.isOpen?.()) {
      if (selectedIdx >= 0) V9.HandoffDrawer.render(buildDrawerOpts(shown[selectedIdx], shown, selectedIdx, hv.rowById.get(hv.selectedId) || null));
      else V9.HandoffDrawer.close({ restoreFocus: false });
    }
    return host;
  }

  async function refresh() {
    V9.HandoffDrawer?.clearFailed?.();
    const seq = ++hv.reqSeq, st = getSt();
    const treeTask = typeof V9.ensureWorkspaceTree === "function" ? V9.ensureWorkspaceTree(true)
      : (typeof V9.Workspace?.initWorkspace === "function" ? V9.Workspace.initWorkspace(true)
        : (st.demoMode && typeof V9.DemoAdapter?.getDemoWorkspaceTree === "function" ? Promise.resolve(st.wsTree = V9.DemoAdapter.getDemoWorkspaceTree()) : null));
    const notesTask = typeof V9.WorkspaceNotes?.refresh === "function" ? V9.WorkspaceNotes.refresh() : null;
    await Promise.allSettled([treeTask, notesTask].filter(Boolean));
    if (seq !== hv.reqSeq) return null;
    const out = render(hv.hostEl); V9.CockpitNav?.syncChrome?.(); return out;
  }

  function reset() {
    hv.reqSeq += 1; hv.showHistory = false; hv.selectedId = ""; hv.visibleTickets = []; hv.rowById.clear();
    V9.HandoffDrawer?.destroy?.(); hv.shellEl = null; hv.mainEl = null;
    clearNode(hv.hostEl || (typeof document !== "undefined" ? document.getElementById("v9HandoffsHost") : null));
  }

  V9.HandoffsView = {
    collectRawTickets, collectProjectCatalog, buildScopeMatcher, filterTickets,
    render, refresh, openTicketDocs, copyRunPrompt, reset, isDuplicatePreview, truncateSummary,
  };
})(typeof globalThis !== "undefined" ? globalThis : (typeof window !== "undefined" ? window : {}));
