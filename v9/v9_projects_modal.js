/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 -- Searchable Project Scope Modal & Unified Project Collector */
((global) => {
  "use strict";
  const root = global && global.window ? global.window : global;
  const V9 = (root.AgyV9 = root.AgyV9 || root.V9 || {});
  if (!root.V9) root.V9 = V9;

  const PUBLIC_DEMO_REPOS = new Set(["agy-nexus-mcp", "quiet-ui-skills"]);
  const boundNodes = typeof WeakSet !== "undefined" ? new WeakSet() : null;
  let globalBound = false, highlightIdx = 0, renderedRows = [];

  const getSt = () => (V9.state = V9.state || {});
  const isUnlocked = () => { const st = getSt(); return Boolean(st.passphrase || st.sessionUnlocked || st.demoMode || V9.isLiveAuthenticated?.()); };
  const clearNode = (node) => { if (!node) return; if (typeof node.replaceChildren === "function") node.replaceChildren(); else while (node.firstChild) node.removeChild(node.firstChild); };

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

  function toTs(val) {
    if (typeof val === "number") return Number.isFinite(val) ? (Math.abs(val) > 1e11 ? val / 1000 : val) : 0;
    if (typeof val === "string" && val.trim()) {
      const n = Number(val);
      if (Number.isFinite(n)) return Math.abs(n) > 1e11 ? n / 1000 : n;
      const ms = Date.parse(val);
      return Number.isFinite(ms) ? ms / 1000 : 0;
    }
    return 0;
  }

  function sanitizeRepoUrl(raw) {
    const s = String(raw || "").replace(/[\u0000-\u0020\u007f]+/g, "").trim();
    if (!/^https?:\/\//i.test(s) || s.includes("\\") || typeof URL !== "function") return "";
    try {
      const u = new URL(s);
      if (u.protocol !== "http:" && u.protocol !== "https:") return "";
      u.username = ""; u.password = "";
      return u.href;
    } catch (_e) { return ""; }
  }

  function applyRepoPrivacy(entry) {
    let provider = String(entry.repo_provider || "").trim().toLowerCase(), label = String(entry.repo_label || "").trim(), url = sanitizeRepoUrl(entry.repo_url);
    if (getSt().demoMode) {
      const redactor = V9.DemoAdapter?.redactDemoRepo;
      if (typeof redactor === "function") {
        const res = redactor({ project_id: entry.project_id, project_name: entry.project_name, slug: entry.slug, repo_provider: provider, repo_label: label, repo_url: url });
        if (res == null || res === true || (typeof res === "object" && (res.redacted === true || res.public === false || res.is_public === false))) {
          provider = ""; label = ""; url = "";
        } else if (res && typeof res === "object") {
          provider = String(res.repo_provider || "").trim().toLowerCase(); label = String(res.repo_label || "").trim(); url = sanitizeRepoUrl(res.repo_url);
        }
      } else if (![entry.project_id, entry.slug, entry.repo_slug, entry.project_name].some((x) => PUBLIC_DEMO_REPOS.has(String(x || "").trim().toLowerCase()))) {
        provider = ""; label = ""; url = "";
      }
    }
    if (!provider && url) provider = url.toLowerCase().includes("gitlab") ? "gitlab" : (url.toLowerCase().includes("github") ? "github" : "");
    if (provider !== "github" && provider !== "gitlab") provider = "";
    if (!label && provider) label = provider === "gitlab" ? "GitLab" : "GitHub";
    return { repo_provider: provider, repo_label: url || provider ? label : "", repo_url: url };
  }

  function computeNotesSignals(notesData) {
    const unreadByKey = new Map();
    (Array.isArray(notesData?.messages) ? notesData.messages : []).forEach((m) => {
      if (!m || m.retracted || m.superseded_by) return;
      if (!(m.my_status === "unseen" || (Number(m.counts?.unseen || 0) > 0 && m.my_status !== "read"))) return;
      const seen = new Set();
      [m.sender_project_id, m.sender_slug, ...(Array.isArray(m.target_project_ids) ? m.target_project_ids : [])].forEach((k) => {
        const norm = String(k || "").trim().toLowerCase();
        if (norm && norm !== "gemini" && !seen.has(norm)) { seen.add(norm); unreadByKey.set(norm, (unreadByKey.get(norm) || 0) + 1); }
      });
    });
    return { unreadByKey, statuses: Array.isArray(notesData?.project_statuses) ? notesData.project_statuses : [], tickets: Array.isArray(notesData?.handoff_tickets) ? notesData.handoff_tickets : [] };
  }

  function mergeSession(sessMap, s) {
    const cid = s && typeof s === "object" ? String(s.conversation_id || s.session_id || "").trim() : "";
    if (!cid) return;
    const merged = Object.assign({}, sessMap.get(cid) || {});
    Object.entries(s).forEach(([k, v]) => { if (v !== undefined && v !== null && (v !== "" || merged[k] == null)) merged[k] = v; });
    sessMap.set(cid, merged);
  }

  function ensureEntry(byId, pid, pname, slotHint) {
    let cur = byId.get(pid);
    if (!cur) {
      cur = { project_id: pid, project_name: pname || pid, slug: "", repo_slug: "", color_slot: slotHint != null ? Number(slotHint) : byId.size, window_steps: 0, running_count: 0, staged_count: 0, in_work_handoff_count: 0, explicit_active_staged: null, staged_handoffs: [], explicit_unread: null, explicit_capture_count: null, total_sessions: 0, last_updated_ts: 0, repo_provider: "", repo_label: "", repo_url: "", working_on_now: "", sessMap: new Map() };
      byId.set(pid, cur);
    }
    if (pname && (!cur.project_name || cur.project_name === cur.project_id)) cur.project_name = pname;
    return cur;
  }

  function mergeEntry(byId, src, slotHint) {
    if (!src || typeof src !== "object" || src.is_rollup || src.project_id === "__other_projects__") return;
    const pid = String(src.project_id || src.slug || "").trim();
    if (!pid) return;
    const dst = ensureEntry(byId, pid, src.project_name || src.name, slotHint);
    if (src.color_slot != null) dst.color_slot = Number(src.color_slot);
    if (src.slug) dst.slug = String(src.slug);
    if (src.repo_slug) dst.repo_slug = String(src.repo_slug);
    if (src.window_steps != null) dst.window_steps = Math.max(dst.window_steps, Number(src.window_steps || 0));
    if (src.running_count != null) dst.running_count = Math.max(dst.running_count, Number(src.running_count || 0));
    if (src.staged_count != null) dst.staged_count = Math.max(dst.staged_count, Number(src.staged_count || 0));
    const inW = src.in_work_handoff_count != null ? src.in_work_handoff_count : src.in_work_count;
    if (inW != null) dst.in_work_handoff_count = Math.max(dst.in_work_handoff_count, Number(inW || 0));
    if (src.active_staged_handoffs != null) dst.explicit_active_staged = Math.max(Number(dst.explicit_active_staged ?? 0), Number(src.active_staged_handoffs || 0));
    if (Array.isArray(src.staged_handoffs) && src.staged_handoffs.length) dst.staged_handoffs = src.staged_handoffs;
    const unreadVal = src.unread_relays != null ? src.unread_relays : src.unread_count;
    if (unreadVal != null) dst.explicit_unread = Math.max(Number(dst.explicit_unread ?? 0), Number(unreadVal || 0));
    if (src.capture_count != null) dst.explicit_capture_count = Math.max(Number(dst.explicit_capture_count ?? 0), Number(src.capture_count || 0));
    if (src.total_sessions != null) dst.total_sessions = Math.max(dst.total_sessions, Number(src.total_sessions || 0));
    if (src.repo_provider && !dst.repo_provider) dst.repo_provider = String(src.repo_provider);
    if (src.repo_label && !dst.repo_label) dst.repo_label = String(src.repo_label);
    if (src.repo_url && !dst.repo_url) dst.repo_url = String(src.repo_url);
    if (src.working_on_now) dst.working_on_now = String(src.working_on_now);
    dst.last_updated_ts = Math.max(dst.last_updated_ts, toTs(src.last_updated_ts ?? src.updated_ts ?? src.updated_at));
    (Array.isArray(src.sessions) ? src.sessions : []).forEach((s) => mergeSession(dst.sessMap, s));
  }

  function mergeOverflowSessions(byId, other) {
    if (!other || typeof other !== "object") return;
    if (Array.isArray(other.projects)) other.projects.forEach((p, idx) => mergeEntry(byId, p, 10 + idx));
    (Array.isArray(other.sessions) ? other.sessions : []).forEach((s) => {
      if (!s || !s.project_id || s.project_id === "__other_projects__") return;
      const pid = String(s.project_id).trim(), existed = byId.has(pid), dst = ensureEntry(byId, pid, s.project_name || pid, 10);
      if (!existed) dst.window_steps += Number(s.window_steps || 0);
      mergeSession(dst.sessMap, s);
      if (s.repo_provider && !dst.repo_provider) dst.repo_provider = String(s.repo_provider);
      if (s.repo_label && !dst.repo_label) dst.repo_label = String(s.repo_label);
      if (s.repo_url && !dst.repo_url) dst.repo_url = String(s.repo_url);
    });
  }

  function isSessionActiveRunning(s) {
    if (!s || typeof s !== "object" || s.is_retired) return false;
    const st = String(s.status || "").trim().toUpperCase();
    if (st === "RET" || st === "RETIRED" || st === "COMPLETED" || st === "KILLED" || st === "IDLE") return false;
    const running = Boolean(s.is_running || st === "RUNNING" || st === "STALLED_WAITING_APPROVAL");
    if (!running) return false;
    if (!s.has_active_job) {
      const ts = toTs(s.last_updated_ts ?? s.last_updated);
      if (ts > 0 && (Date.now() / 1000 - ts) > 1800) return false;
    }
    return true;
  }

  function finalizeProject(entry, sig, allTickets, capCounts) {
    const sessions = Array.from(entry.sessMap.values()).sort((a, z) => (toTs(z.last_updated_ts ?? z.last_updated) - toTs(a.last_updated_ts ?? a.last_updated)));
    const sessTs = sessions.reduce((mx, s) => Math.max(mx, toTs(s.last_updated_ts ?? s.last_updated)), 0);
    const sessRun = sessions.filter(isSessionActiveRunning).length;
    const runCount = sessions.length ? sessRun : Math.max(0, Number(entry.running_count || 0));
    const sessCap = sessions.reduce((acc, s) => acc + Math.max(0, Number((s.capture_count != null ? s.capture_count : capCounts[String(s.conversation_id || s.session_id || "")]) || 0)), 0);
    const pidLow = entry.project_id.toLowerCase(), slugLow = entry.slug.toLowerCase();
    const projTickets = allTickets.filter((t) => { const tp = String((t && (t.project_id || t.repo_slug)) || "").trim().toLowerCase(); return tp && (tp === pidLow || (slugLow && tp === slugLow)); });
    const tStaged = projTickets.filter((t) => String(t.status || "").toUpperCase() === "STAGED" && !t.claimed_by_conversation_id).length;
    const tInWork = projTickets.filter((t) => { const st = String(t.status || "").toUpperCase(); return st === "IN_WORK" || st === "CLAIMED"; }).length;
    const arrStaged = (entry.staged_handoffs || []).filter((ho) => String((ho && ho.status) || "STAGED").toUpperCase() === "STAGED" && ho.is_unclaimed !== false && !ho.claimed_by_conversation_id).length;
    const activeStaged = entry.explicit_active_staged != null ? entry.explicit_active_staged : Math.max(entry.staged_count, arrStaged, tStaged);
    const unreadSig = Math.max(sig.unreadByKey.get(pidLow) || 0, slugLow ? (sig.unreadByKey.get(slugLow) || 0) : 0);
    const unreadRelays = entry.explicit_unread != null ? Math.max(entry.explicit_unread, unreadSig) : unreadSig;
    const privacy = applyRepoPrivacy(entry);
    return {
      project_id: entry.project_id, project_name: entry.project_name || entry.project_id,
      slug: entry.slug || "", repo_slug: entry.repo_slug || entry.slug || "", color_slot: entry.color_slot,
      window_steps: entry.window_steps, running_count: runCount,
      staged_count: Math.max(entry.staged_count, activeStaged), in_work_handoff_count: Math.max(entry.in_work_handoff_count, tInWork),
      active_staged_handoffs: activeStaged, unread_relays: unreadRelays, capture_count: Math.max(Number(entry.explicit_capture_count || 0), sessCap),
      repo_provider: privacy.repo_provider, repo_label: privacy.repo_label, repo_url: privacy.repo_url,
      working_on_now: entry.working_on_now || "", sessions, total_sessions: Math.max(entry.total_sessions, sessions.length),
      last_updated_ts: Math.max(entry.last_updated_ts, sessTs),
    };
  }

  function collectProjects(bundle, wsTree, notesData) {
    const st = getSt(), b = bundle !== undefined ? bundle : st.bundle, tree = wsTree !== undefined ? wsTree : st.wsTree, notes = notesData !== undefined ? notesData : st.notesData;
    const h = (b && b.project_hierarchy) || {}, byId = new Map();
    if (b && b.project_scope && b.project_scope.project_id) mergeEntry(byId, b.project_scope, 0);
    (Array.isArray(h.top_projects) ? h.top_projects : []).forEach((p, i) => mergeEntry(byId, p, i));
    if (Array.isArray(h.other_projects)) h.other_projects.forEach((p, i) => mergeEntry(byId, p, 10 + i));
    else if (h.other_projects && typeof h.other_projects === "object") {
      if (h.other_projects.is_rollup || h.other_projects.project_id === "__other_projects__") mergeOverflowSessions(byId, h.other_projects);
      else mergeEntry(byId, h.other_projects, 10);
    }
    (Array.isArray(h.idle_projects) ? h.idle_projects : []).forEach((p, i) => mergeEntry(byId, p, 10 + i));
    (Array.isArray(tree?.projects) ? tree.projects : []).forEach((wp, i) => mergeEntry(byId, wp, i));
    const sig = computeNotesSignals(notes);
    sig.statuses.forEach((ps, i) => mergeEntry(byId, ps, byId.size + i));
    const allTickets = sig.tickets.length ? sig.tickets : (Array.isArray(tree?.queue?.tickets) ? tree.queue.tickets : []);
    return Array.from(byId.values()).map((entry) => finalizeProject(entry, sig, allTickets, st.projectCaptureCounts || {})).sort((a, z) => {
      const aRun = a.running_count > 0 ? 1 : 0, zRun = z.running_count > 0 ? 1 : 0;
      return (zRun - aRun) || (z.window_steps - a.window_steps) || (z.last_updated_ts - a.last_updated_ts) || String(a.project_id).localeCompare(String(z.project_id));
    });
  }

  function ensureDialog() {
    if (typeof document === "undefined") return { dlg: null, input: null, list: null };
    let dlg = document.getElementById("v9ProjectsDialog");
    if (!dlg && document.body && typeof document.createElement === "function") {
      const searchInp = el("input", { id: "v9ProjectsSearchInput", class: "v9-input v9-proj-search", type: "search", placeholder: "Filter projects...", "aria-label": "Filter projects", autocomplete: "off" });
      const closeBtn = el("button", { type: "button", id: "v9ProjectsCloseBtn", class: "v9-nav-btn", "aria-label": "Close projects" }, "Close");
      const listEl = el("div", { id: "v9ProjectsList", class: "v9-proj-list", role: "listbox", "aria-label": "Projects" });
      dlg = el("dialog", { id: "v9ProjectsDialog", class: "v9-dialog v9-projects-dialog", closedby: "any", "aria-labelledby": "v9ProjectsTitle" }, null, [
        el("div", "v9-dialog-hdr", null, [el("h2", { id: "v9ProjectsTitle", class: "v9-dialog-title" }, "Projects"), closeBtn]),
        el("div", "v9-dialog-body v9-proj-modal-body", null, [el("div", "v9-proj-search-wrap", null, [searchInp]), listEl]),
      ]);
      document.body.appendChild(dlg);
      V9.bindDialogLightDismiss?.();
    }
    const input = document.getElementById("v9ProjectsSearchInput") || dlg?.querySelector?.('input[type="search"], input[type="text"], input') || null;
    let list = document.getElementById("v9ProjectsList") || document.getElementById("v9ProjectsRows") || dlg?.querySelector?.(".v9-proj-list, [data-proj-list]") || null;
    if (!list && dlg) { list = el("div", { id: "v9ProjectsList", class: "v9-proj-list", role: "listbox", "aria-label": "Projects" }); (dlg.querySelector?.(".v9-dialog-body") || dlg).appendChild?.(list); }
    return { dlg, input, list };
  }

  function buildHomeRow(projects, activePid) {
    const st = getSt(), activeCnt = projects.filter((p) => p.window_steps > 0 || p.running_count > 0).length, idleCnt = Math.max(0, projects.length - activeCnt);
    const totalSteps = projects.reduce((s, p) => s + Number(p.window_steps || 0), 0), totalStaged = projects.reduce((s, p) => s + Number(p.active_staged_handoffs || 0), 0);
    const notesUnread = st.notesData?.counts?.unread_count, totalUnread = notesUnread != null ? Number(notesUnread) : projects.reduce((s, p) => s + Number(p.unread_relays || 0), 0);
    const fmt = (n) => (typeof V9.fmtNum === "function" ? V9.fmtNum(n) : String(n));
    return el("button", { type: "button", role: "option", class: "v9-proj-row is-home-row", "data-proj-pick": "", "aria-current": String(!activePid), "aria-selected": "false" }, null, [
      el("div", "v9-proj-row-main", null, [
        el("span", "v9-proj-row-head", null, [el("span", { class: "v9-proj-status-pill", "data-status": "home" }, "HOME"), el("span", "v9-proj-row-name", "Home \u2014 All Projects (Fleet Rollup)")]),
        el("span", "v9-proj-row-task", `${activeCnt} active \u00b7 ${idleCnt} idle projects`),
      ]),
      el("span", "v9-proj-row-stats", null, [el("span", { class: "v9-proj-stat-badge", "data-stat": "steps" }, `${fmt(totalSteps)} steps`), el("span", { class: "v9-proj-stat-badge", "data-stat": "staged" }, `${totalStaged} staged`), el("span", { class: "v9-proj-stat-badge", "data-stat": "unread" }, `${totalUnread} unread`)]),
    ]);
  }

  function buildProjectRow(p, activePid, bundle) {
    const sessions = Array.isArray(p.sessions) ? p.sessions : [];
    const hasRun = sessions.length ? sessions.some(isSessionActiveRunning) : Number(p.running_count || 0) > 0;
    const statusTxt = hasRun ? "RUNNING" : (Number(p.active_staged_handoffs || 0) > 0 ? "STAGED" : "IDLE");
    const b = bundle || getSt().bundle;
    const col = typeof V9.UiShared?.resolveProjectColor === "function"
      ? V9.UiShared.resolveProjectColor(p, b)
      : (typeof V9.getSeriesColor === "function" ? V9.getSeriesColor(p.color_slot) : "var(--accent-primary)");
    const dot = el("span", { class: "v9-swatch-dot", style: `background:${col}` });
    dot.style.background = col;
    const provBadge = p.repo_provider ? el("span", { class: "v9-proj-provider-badge", "data-provider": p.repo_provider }, p.repo_provider === "gitlab" ? "GitLab" : "GitHub") : null;
    const rawTask = p.working_on_now || (p.sessions && p.sessions[0] && p.sessions[0].title) || "";
    const taskTxt = typeof V9.UiShared?.cleanInlineCodeText === "function"
      ? V9.UiShared.cleanInlineCodeText(rawTask)
      : String(rawTask == null ? "" : rawTask).replace(/`([^`]*)`/g, "$1").replace(/`/g, "");
    return el("button", { type: "button", role: "option", class: "v9-proj-row", "data-proj-pick": p.project_id, "data-proj-id": p.project_id, "aria-current": String(p.project_id === activePid), "aria-selected": "false" }, null, [
      el("div", "v9-proj-row-main", null, [
        el("span", "v9-proj-row-head", null, [el("span", { class: "v9-proj-status-pill", "data-status": statusTxt.toLowerCase() }, statusTxt), dot, el("span", "v9-proj-row-name", p.project_name), provBadge]),
        taskTxt ? el("span", "v9-proj-row-task", taskTxt) : null,
      ]),
      el("span", "v9-proj-row-stats", null, [
        p.active_staged_handoffs > 0 ? el("span", { class: "v9-proj-stat-badge", "data-stat": "staged" }, `${p.active_staged_handoffs} staged`) : null,
        p.unread_relays > 0 ? el("span", { class: "v9-proj-stat-badge", "data-stat": "unread" }, `${p.unread_relays} unread`) : null,
        el("span", { class: "v9-proj-stat-badge", "data-stat": "sessions" }, `${p.total_sessions} sess`),
      ]),
    ]);
  }

  function applyHighlight(nextIdx) {
    if (!renderedRows.length) { highlightIdx = -1; return; }
    highlightIdx = ((nextIdx % renderedRows.length) + renderedRows.length) % renderedRows.length;
    renderedRows.forEach((row, i) => {
      const on = i === highlightIdx;
      row.classList?.toggle?.("is-highlighted", on);
      row.setAttribute?.("data-highlighted", String(on));
      row.setAttribute?.("aria-selected", String(on));
    });
    renderedRows[highlightIdx]?.scrollIntoView?.({ block: "nearest" });
  }

  function renderProjectRows(filterText, bundleArg) {
    const { input, list } = ensureDialog();
    if (!list) return [];
    const st = getSt(), b = bundleArg && typeof bundleArg === "object" && (bundleArg.project_hierarchy || bundleArg.home_billing) ? bundleArg : st.bundle;
    const q = String(filterText !== undefined ? filterText : (input?.value || "")).trim().toLowerCase(), activePid = String(st.soloProject || "");
    const projects = collectProjects(b, st.wsTree, st.notesData);
    const matches = q ? projects.filter((p) => [p.project_name, p.project_id, p.working_on_now, p.repo_label, p.repo_provider, ...(p.sessions || []).map((s) => s && s.title)].some((v) => String(v || "").toLowerCase().includes(q))) : projects;
    clearNode(list);
    renderedRows = [];
    if (!q || "home all projects fleet rollup".includes(q)) { const homeRow = buildHomeRow(projects, activePid); list.appendChild(homeRow); renderedRows.push(homeRow); }
    matches.forEach((p) => { const r = buildProjectRow(p, activePid, b); list.appendChild(r); renderedRows.push(r); });
    if (!renderedRows.length) list.appendChild(el("div", "v9-empty", "No matching projects."));
    applyHighlight(0);
    return renderedRows;
  }

  function close() {
    const dlg = typeof document !== "undefined" ? document.getElementById("v9ProjectsDialog") : null;
    if (!dlg) return;
    if (typeof dlg.close === "function" && dlg.open) dlg.close();
    else { dlg.open = false; dlg.removeAttribute?.("open"); }
  }

  function pickProject(pid) {
    const nextPid = String(pid || "");
    if (typeof V9.CockpitNav?.selectProjectScope === "function") V9.CockpitNav.selectProjectScope(nextPid);
    else if (typeof V9.openProjectAnalytics === "function") V9.openProjectAnalytics(nextPid);
    close();
  }

  function open(bundleArg) {
    const { dlg, input } = ensureDialog();
    bindEvents();
    const b = bundleArg && typeof bundleArg === "object" && (bundleArg.project_hierarchy || bundleArg.home_billing) ? bundleArg : undefined;
    if (b) getSt().bundle = b;
    if (input) input.value = "";
    renderProjectRows("", b);
    if (dlg) { if (typeof dlg.showModal === "function" && !dlg.open) dlg.showModal(); else { dlg.open = true; dlg.setAttribute?.("open", ""); } }
    input?.focus?.();
    input?.select?.();
  }

  function bindDialogEvents(dlg, input, list) {
    if (!dlg || (boundNodes && boundNodes.has(dlg))) return;
    boundNodes?.add(dlg);
    input?.addEventListener("input", () => renderProjectRows(input.value));
    list?.addEventListener("click", (e) => { const row = e.target?.closest?.("[data-proj-pick]"); if (row) pickProject(row.getAttribute("data-proj-pick") || ""); });
    dlg.querySelector?.("#v9ProjectsCloseBtn, [data-proj-close]")?.addEventListener("click", () => close());
    dlg.addEventListener("keydown", (e) => {
      if (e.key === "ArrowDown") { e.preventDefault?.(); applyHighlight(highlightIdx + 1); }
      else if (e.key === "ArrowUp") { e.preventDefault?.(); applyHighlight(highlightIdx - 1); }
      else if (e.key === "Enter" && renderedRows.length) {
        const target = renderedRows[Math.max(0, highlightIdx)] || renderedRows[0];
        if (target && (e.target === input || e.target?.closest?.("[data-proj-pick]"))) { e.preventDefault?.(); pickProject(target.getAttribute("data-proj-pick") || ""); }
      }
    });
  }

  function isEditableTarget(node) {
    if (!node) return false;
    if (typeof node.closest === "function" && node.closest('input, textarea, select, [contenteditable="true"]')) return true;
    const tag = String(node.tagName || "").toUpperCase();
    return tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || node.isContentEditable === true || node.getAttribute?.("contenteditable") === "true";
  }

  function bindEvents() {
    const { dlg, input, list } = ensureDialog();
    bindDialogEvents(dlg, input, list);
    if (globalBound || typeof document === "undefined" || typeof document.addEventListener !== "function") return;
    globalBound = true;
    document.addEventListener("keydown", (e) => {
      if (String(e.key || "").toLowerCase() !== "k") return;
      if (e.ctrlKey || e.metaKey) {
        if (!isUnlocked()) return;
        e.preventDefault?.();
        const cur = document.getElementById("v9ProjectsDialog");
        if (cur && cur.open) close(); else open();
        return;
      }
      if (e.altKey || e.shiftKey || !isUnlocked() || document.querySelector?.("dialog[open]") || isEditableTarget(e.target) || isEditableTarget(document.activeElement)) return;
      e.preventDefault?.();
      open();
    });
  }

  bindEvents();
  V9.ProjectsModal = { collectProjects, renderProjectRows, open, close, bindEvents, isSessionActiveRunning };
})(typeof globalThis !== "undefined" ? globalThis : (typeof window !== "undefined" ? window : {}));
