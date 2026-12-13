/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 — Scoped & Fleet Handoffs Queue View */
((global) => {
  "use strict";
  const root = global && global.window ? global.window : global;
  const V9 = (root.AgyV9 = root.AgyV9 || root.V9 || {});
  if (!root.V9) root.V9 = V9;

  const hv = { showHistory: false, hostEl: null, reqSeq: 0 };
  const getSt = () => (V9.state = V9.state || {});
  const isLiveAuth = (st = getSt()) => (typeof V9.isLiveAuthenticated === "function"
    ? V9.isLiveAuthenticated() : Boolean(st && !st.demoMode && (st.sessionUnlocked || st.passphrase)));
  const slugify = (s) => String(s || "").trim().toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "");
  const clearNode = (n) => { if (!n) return; if (typeof n.replaceChildren === "function") n.replaceChildren(); else while (n.firstChild) n.removeChild(n.firstChild); };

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

  function renderLockedSummary(host, st) {
    const c = st.notesData?.counts || {}, q = st.wsTree?.queue || {};
    const stats = [["Staged", c.staged_count ?? q.staged_count ?? 0], ["In Work", c.in_work_count ?? 0], ["Active Projects", c.active_projects_count ?? 0]]
      .map(([lbl, val]) => el("div", "v9-ws-notes-locked-stat", null, [el("dt", "v9-ws-notes-locked-lbl", lbl), el("dd", "v9-ws-notes-locked-val", String(Math.max(0, Number(val) || 0)))]));
    const card = el("section", { class: "v9-ws-notes-locked-card", "aria-label": "Handoffs locked summary" }, null, [
      el("div", "v9-ws-notes-locked-hdr", null, [el("span", "va-kicker", "Handoffs · Queue Summary"), el("span", { class: "v9-ws-notes-badge", "data-tone": "warn" }, "Locked")]),
      el("dl", "v9-ws-notes-locked-grid", null, stats),
      el("p", "v9-ws-notes-locked-prompt", "Sign in to Studio to view staged handoffs, run prompts, and session docs."),
    ]);
    clearNode(host); host.appendChild(card);
    return card;
  }

  async function copyRunPrompt(ticket) {
    const hid = String(ticket.handoff_id || ticket.ticket_id || ticket.id || "handoff").trim();
    const title = String(ticket.title || hid).trim(), status = String(ticket.status || "STAGED").toUpperCase();
    const ws = String(ticket.project_name || ticket.repo_slug || ticket.project_id || "workspace").trim();
    const summary = String(ticket.summary || ticket.notes || ticket.wave_label || ticket.task || ticket.gotchas || "").trim();
    const prompt = `Continue handoff ${hid}: ${title} (workspace: ${ws})\nStatus: ${status}${summary ? `\n\n${summary}` : ""}`;
    if (typeof V9.copyText === "function" && await V9.copyText(prompt, "Copied run prompt")) return true;
    try { await navigator.clipboard?.writeText?.(prompt); V9.showToast?.("Copied run prompt"); return true; } catch (_e) { return false; }
  }

  function resolveTargetPid(t) {
    const raw = String(t.project_id || t.repo_slug || "").trim();
    if (t.project_id) return raw;
    const low = String(t.repo_slug || t.project_name || "").trim().toLowerCase();
    const hit = low ? collectProjectCatalog().find((p) => [p.project_id, p.slug, p.repo_slug, p.project_name].some((v) => String(v || "").trim().toLowerCase() === low)) : null;
    return String(hit?.project_id || raw || "").trim();
  }

  function openTicketDocs(ticket, sid) {
    const st = getSt(), targetPid = resolveTargetPid(ticket);
    st.selectedSession = sid;
    if (!st.soloProject && targetPid) {
      if (typeof V9.CockpitNav?.selectProjectScope === "function") V9.CockpitNav.selectProjectScope(targetPid);
      else { st.soloProject = targetPid; st.selectedProjectId = targetPid; }
      st.selectedSession = sid;
    }
    if (typeof V9.CockpitNav?.selectView === "function") V9.CockpitNav.selectView("docs");
    else { V9.Workspace?.setSubView?.("docs"); V9.Workspace?.selectSession?.(sid); }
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
    const maxLen = Math.max(toksA.length, toksB.length);
    const setA = new Set(toksA), setB = new Set(toksB);
    let shared = 0;
    setA.forEach((t) => { if (setB.has(t)) shared += 1; });
    return maxLen > 0 && (shared / maxLen) >= 0.78;
  }

  function truncateSummary(text, maxLen = 170) {
    const clean = String(text || "").trim().replace(/\s+/g, " ");
    if (!clean || clean.length <= maxLen) return clean;
    const sliced = clean.slice(0, maxLen + 1);
    const trimmed = /\s/.test(sliced) ? sliced.replace(/\s+\S*$/, "") : clean.slice(0, maxLen);
    const stripped = trimmed.replace(/[\s.,;:!?\-—–…]+$/, "");
    return `${stripped || clean.slice(0, maxLen).trim()}...`;
  }

  function buildControlsBar(host, scopedName, counts) {
    const histChk = el("input", {
      type: "checkbox",
      id: "v9HandoffsHistoryChk",
      class: "v9-switch-input",
      role: "switch",
      "aria-checked": hv.showHistory ? "true" : "false",
    });
    histChk.checked = hv.showHistory;
    histChk.addEventListener("change", () => {
      hv.showHistory = Boolean(histChk.checked);
      histChk.setAttribute("aria-checked", hv.showHistory ? "true" : "false");
      render(host);
    });
    const refreshBtn = el("button", { type: "button", class: "v9-nav-btn v9-ws-notes-refresh v9-handoffs-refresh" }, "Refresh");
    refreshBtn.addEventListener("click", () => refresh());
    return el("header", "v9-ws-notes-hdr v9-handoffs-hdr", null, [
      el("div", "v9-handoffs-top-row", null, [
        el("h2", "v9-ws-notes-title v9-handoffs-title", scopedName ? `${scopedName} · Handoffs` : "Handoffs"),
        refreshBtn,
      ]),
      el("div", "v9-handoffs-controls-row", null, [
        el("div", "v9-handoffs-counts", null, [
          el("span", "v9-ws-notes-age", `${counts.staged} staged \u00b7 ${counts.inWork} in work \u00b7 ${counts.shown} shown`),
        ]),
        el("label", { class: "v9-ws-notes-toggle v9-switch-pill", for: "v9HandoffsHistoryChk" }, null, [
          histChk,
          el("span", { class: "v9-switch-track", "aria-hidden": "true" }, null, [el("span", "v9-switch-thumb")]),
          el("span", "", "Completed History"),
        ]),
      ]),
    ]);
  }

  function buildTicketCard(host, t, isScoped) {
    const status = String(t.status || "STAGED").toUpperCase();
    const toneAttr = status === "COMPLETED"
      ? { "data-kind": "handoff", "data-status-tone": "neutral" }
      : { "data-status-tone": "neutral", "data-tone": "muted" };
    const hid = String(t.handoff_id || t.ticket_id || t.id || "").trim(), targetPid = resolveTargetPid(t);
    const projName = String(t.project_name || t.repo_slug || t.project_id || "").trim();
    let projPill = null;
    if (projName && !isScoped) {
      if (targetPid) {
        projPill = el("button", { type: "button", class: "v9-ghost-btn v9-ghost-btn-sm v9-handoff-proj-btn", title: `Scope to ${projName}` }, projName);
        projPill.addEventListener("click", () => {
          if (typeof V9.CockpitNav?.selectProjectScope === "function") V9.CockpitNav.selectProjectScope(targetPid);
          else { getSt().soloProject = targetPid; getSt().selectedProjectId = targetPid; render(host); }
        });
      } else projPill = el("span", "v9-ws-notes-badge", projName);
    }
    const prio = String(t.priority || "").trim().toUpperCase();
    const prioBadge = prio ? el("span", { class: "v9-ws-notes-badge", "data-tone": /^(HIGH|P0|P1|URGENT)$/.test(prio) ? "warn" : "muted" }, prio) : null;
    const tsStr = fmtTs(t.updated_ts || t.updated_at || t.created_at || t.ts, t.relative_age || t.age || "");
    const wfBadges = (Array.isArray(t.workflow_ids) ? t.workflow_ids : []).map((wf) => el("span", { class: "v9-ws-notes-badge", "data-tone": "muted" }, wf));
    const titleTxt = String(t.title || hid || "Handoff Ticket").trim();
    const cleanStr = (v) => String(v || "").trim().replace(/\s+/g, " ");
    const summaryTxt = [t.summary, t.notes, t.wave_label, t.task, t.gotchas].map((x) => cleanStr(x)).find((c) => c && !isDuplicatePreview(c, titleTxt)) || "";
    const showSummary = Boolean(summaryTxt);
    const sid = String(t.claimed_by_conversation_id || t.conversation_id || t.session_id || "").trim();
    const copyBtn = el("button", { type: "button", class: "v9-card-action-btn" }, "Copy Run Prompt");
    copyBtn.addEventListener("click", () => copyRunPrompt(t));
    const openBtn = sid ? el("button", { type: "button", class: "v9-card-action-btn" }, "Open Docs") : null;
    if (openBtn) openBtn.addEventListener("click", () => openTicketDocs(t, sid));
    const metaKids = [hid ? el("code", "v9-ws-notes-code-chip", hid) : null, ...wfBadges, tsStr ? el("span", "v9-ws-notes-age", tsStr) : null].filter(Boolean);
    const mainCol = el("div", "v9-handoff-main", null, [
      el("div", "v9-card-head v9-handoff-card-head", null, [
        el("h3", "v9-card-title v9-handoff-title", titleTxt),
        el("div", "v9-ws-notes-badges", null, [el("span", Object.assign({ class: "v9-ws-notes-badge" }, toneAttr), status), prioBadge, projPill]),
      ]),
      showSummary ? el("p", { class: "v9-ws-notes-prose v9-handoff-summary", title: summaryTxt }, summaryTxt) : null,
      metaKids.length ? el("div", "v9-handoff-meta", null, metaKids) : null,
    ]);
    const actionsCol = el("div", "v9-ws-notes-actions v9-handoff-actions", null, [copyBtn, openBtn]);
    return el("article", { class: "v9-card v9-handoff-card", "data-handoff-id": hid, "data-status": status }, null, [
      el("div", "v9-handoff-top", null, [mainCol, actionsCol]),
    ]);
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
    const staged = scopedAll.filter((t) => String(t.status || "").toUpperCase() === "STAGED").length;
    const inWork = scopedAll.filter((t) => /^(IN_WORK|CLAIMED)$/.test(String(t.status || "").toUpperCase())).length;
    clearNode(host);
    host.appendChild(buildControlsBar(host, matcher.scoped ? matcher.label : "", { staged, inWork, shown: shown.length }));
    if (!shown.length) {
      const isLoading = Boolean(st.wsTreeLoading || st.notesLoading || (isLiveAuth(st) && !(st.notesData || st.wsTree) && !(st.wsTreeAttempted && st.notesAttempted)));
      if (isLoading) {
        host.appendChild(el("div", "va-empty-state v9-handoffs-loading", null, [
          el("p", "va-empty-title", "Loading handoffs\u2026"),
        ]));
        return host;
      }
      const hiddenHist = !hv.showHistory && scopedAll.length > 0;
      const showHistBtn = hiddenHist ? el("button", { type: "button", class: "v9-nav-btn" }, "Show Completed History") : null;
      if (showHistBtn) showHistBtn.addEventListener("click", () => { hv.showHistory = true; render(host); });
      host.appendChild(el("section", { class: "va-empty-state", "data-kind": hiddenHist ? "filtered" : "empty" }, null, [
        el("h3", "va-empty-title", hiddenHist ? "No active handoffs" : "No handoffs recorded"),
        el("p", "va-empty-copy", hiddenHist ? "Completed and superseded handoffs are hidden until Show Completed History is checked." : "Staged and in-work handoff tickets for this scope will appear here."),
        showHistBtn ? el("div", "va-empty-actions", null, [showHistBtn]) : null,
      ]));
      return host;
    }
    const list = el("div", "v9-handoff-cards", null, shown.map((t) => buildTicketCard(host, t, matcher.scoped)));
    host.appendChild(list);
    return host;
  }

  async function refresh() {
    const seq = ++hv.reqSeq, st = getSt();
    const treeTask = typeof V9.ensureWorkspaceTree === "function" ? V9.ensureWorkspaceTree(true)
      : (typeof V9.Workspace?.initWorkspace === "function" ? V9.Workspace.initWorkspace(true)
        : (st.demoMode && typeof V9.DemoAdapter?.getDemoWorkspaceTree === "function" ? Promise.resolve(st.wsTree = V9.DemoAdapter.getDemoWorkspaceTree()) : null));
    const notesTask = typeof V9.WorkspaceNotes?.refresh === "function" ? V9.WorkspaceNotes.refresh() : null;
    await Promise.allSettled([treeTask, notesTask].filter(Boolean));
    if (seq !== hv.reqSeq) return null;
    const out = render(hv.hostEl);
    V9.CockpitNav?.syncChrome?.();
    return out;
  }

  V9.HandoffsView = { render, refresh, filterTickets, isDuplicatePreview, truncateSummary };
})(typeof globalThis !== "undefined" ? globalThis : (typeof window !== "undefined" ? window : {}));
