/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 — Unified Workspace Project Notes, @gemini Requests & Handoff History */
(() => {
  "use strict";
  const V9 = (window.AgyV9 = window.AgyV9 || {});
  const isLiveAuth = (s = V9.state) => (typeof V9.isLiveAuthenticated === "function" ? V9.isLiveAuthenticated() : Boolean(s && !s.demoMode && (s.sessionUnlocked || s.passphrase)));

  const ns = { scope: "all", projectId: "", projectIds: [], unreadOnly: false, showHistory: false, selectedId: "", expandedIds: new Set(), expandedSeeded: false, bundle: null, reqSeq: 0, hostEl: null, lastSolo: "" };
  const setHidden = (node, hide) => { if (!node) return; node.hidden = Boolean(hide); if (hide) node.setAttribute("hidden", ""); else node.removeAttribute("hidden"); };
  const getDefaultHost = () => (typeof document !== "undefined" && typeof document.getElementById === "function" ? (document.getElementById("v9RelaysHost") || document.getElementById("v9WsNotesPanel")) : null);

  function el(tag, clsOrAttrs, text, kids) {
    const node = document.createElement(tag);
    if (typeof clsOrAttrs === "string") { if (clsOrAttrs) node.className = clsOrAttrs; }
    else if (clsOrAttrs && typeof clsOrAttrs === "object") {
      Object.keys(clsOrAttrs).forEach((k) => {
        const v = clsOrAttrs[k];
        if (k === "class") node.className = String(v || "");
        else if (k === "value") node.setAttribute(k, String(v ?? ""));
        else if (v !== undefined && v !== null && v !== "") node.setAttribute(k, String(v));
      });
    }
    if (text !== undefined && text !== null) node.textContent = String(text);
    if (Array.isArray(kids)) kids.forEach((k) => { if (k) node.appendChild(k); });
    return node;
  }

  const clearNode = (node) => { while (node && node.firstChild) node.removeChild(node.firstChild); };
  function fmtTs(input, fallback) {
    if (input !== undefined && input !== null && input !== "" && typeof V9.fmtDateTime === "function") { const out = V9.fmtDateTime(input); if (out) return out; }
    return fallback ? String(fallback) : "";
  }
  function isGeminiRequest(msg) {
    return Boolean(msg && (msg.is_gemini_request || String(msg.scope || "").toLowerCase() === "gemini"
      || (Array.isArray(msg.target_project_ids) && msg.target_project_ids.some((id) => String(id).toLowerCase() === "gemini"))
      || (Array.isArray(msg.target_tags) && msg.target_tags.some((t) => String(t).toLowerCase() === "@gemini"))));
  }
  const normalizeProjectIds = (projectFilter) => (Array.isArray(projectFilter) ? projectFilter : String(projectFilter || "").split(",")).map((id) => String(id || "").trim().toLowerCase()).filter(Boolean);

  function matchesProject(msg, projectFilter) {
    const targets = normalizeProjectIds(projectFilter);
    if (!targets.length) return true;
    if (!msg || typeof msg !== "object") return false;
    const vals = [
      msg.sender_project_id, msg.sender_slug, msg.sender_tag, msg.sender_project_name,
      ...(Array.isArray(msg.target_project_ids) ? msg.target_project_ids : []),
      ...(Array.isArray(msg.target_tags) ? msg.target_tags : []),
      ...(msg.target_names && typeof msg.target_names === "object" ? Object.values(msg.target_names) : []),
    ].map((x) => String(x || "").trim().toLowerCase()).filter(Boolean);
    return targets.some((target) => {
      const bare = target.replace(/^@/, ""), tag = `@${bare}`;
      return vals.includes(target) || vals.includes(bare) || vals.includes(tag);
    });
  }

  function isUnreadNote(msg) {
    if (!msg || typeof msg !== "object") return false;
    if (msg.my_status === "unseen") return true;
    const resolved = msg.my_status === "read" || msg.my_status === "skipped" || msg.my_status === "accepted" || msg.my_status === "replied";
    return Number((msg.counts && msg.counts.unseen) || 0) > 0 && !resolved;
  }

  const GROUP_TAG_RE = /^[a-z0-9][a-z0-9_-]{0,47}$/;
  function normGroupTag(raw) {
    const s = String(raw || "").trim().toLowerCase().replace(/^(?:@|group:)+/, "").trim();
    const tag = GROUP_TAG_RE.test(s) ? s : "";
    if (!tag || ["all", "group", "directed", "gemini"].includes(tag)) return "";
    return tag;
  }
  function msgGroupTags(msg) {
    if (!msg || typeof msg !== "object") return [];
    const sc = String(msg.scope || "").toLowerCase();
    if (sc === "oaw") return ["oaw"];
    if (sc !== "group") return [];
    const raw = [msg.group_tag, ...(Array.isArray(msg.group_tags) ? msg.group_tags : [])];
    if (!raw.some((v) => normGroupTag(v)) && msg.to_raw) raw.push(msg.to_raw);
    const out = [], seen = new Set();
    raw.forEach((v) => { const t = normGroupTag(v); if (t && !seen.has(t)) { seen.add(t); out.push(t); } });
    return out;
  }
  function collectBundleGroups(bundle) {
    const b = bundle && typeof bundle === "object" ? bundle : {}, byTag = new Map();
    const fmt = (tag, lbl) => String(lbl || "").trim() || (tag.length <= 3 && /^[a-z]+$/.test(tag) ? tag.toUpperCase() : tag.replace(/[-_]+/g, " ").replace(/\b\w/g, (c) => c.toUpperCase()));
    (Array.isArray(b.groups) ? b.groups : []).forEach((g) => {
      const tag = normGroupTag(typeof g === "string" ? g : (g?.tag || g?.group_tag || g?.id || g?.slug || ""));
      if (tag && !byTag.has(tag)) byTag.set(tag, { tag, label: fmt(tag, typeof g === "object" && g ? (g.label || g.group_label || g.name) : "") });
    });
    (Array.isArray(b.messages) ? b.messages : []).forEach((m) => {
      if (!m || m.retracted || m.superseded_by) return;
      const sc = String(m.scope || "").toLowerCase();
      if (sc !== "group" && sc !== "oaw") return;
      msgGroupTags(m).forEach((t) => { if (!byTag.has(t)) byTag.set(t, { tag: t, label: fmt(t, m.group_label) }); });
    });
    return Array.from(byTag.values());
  }

  function filterNotesLocally(messages, opts) {
    const o = opts && typeof opts === "object" ? opts : {};
    const rawScope = String(o.scope || "all").trim().toLowerCase();
    const isStd = rawScope === "all" || rawScope === "group" || rawScope === "directed" || rawScope === "gemini";
    const customTag = !isStd && rawScope ? normGroupTag(rawScope) : "";
    const projFilter = (Array.isArray(o.project_ids) && o.project_ids.length) ? o.project_ids : (o.project_id || o.solo_project);
    const hasProjFilter = normalizeProjectIds(projFilter).length > 0;
    return (Array.isArray(messages) ? messages : []).filter((msg) => {
      if (!msg || typeof msg !== "object" || msg.retracted) return false;
      if (!o.include_superseded && msg.superseded_by) return false;
      const msgScope = String(msg.scope || "directed").toLowerCase();
      if (rawScope === "group" && msgScope !== "group" && msgScope !== "oaw") return false;
      if (rawScope === "directed" && msgScope !== "directed") return false;
      if (rawScope === "gemini" && !isGeminiRequest(msg)) return false;
      if (!isStd && rawScope && (!customTag || !msgGroupTags(msg).includes(customTag))) return false;
      const isBcast = msgScope === "all";
      if (hasProjFilter && !matchesProject(msg, projFilter) && !(o.include_broadcast !== false && isBcast)) return false;
      if (o.unread_only && !isUnreadNote(msg)) return false;
      return true;
    });
  }

  function countSignals(bundle, tree) {
    const msgs = Array.isArray(bundle?.messages) ? bundle.messages : [], tickets = Array.isArray(bundle?.handoff_tickets) ? bundle.handoff_tickets : (Array.isArray(tree?.queue?.tickets) ? tree.queue.tickets : []);
    const byProject = {}, bump = (pid, key) => { if (pid && pid !== "gemini") { byProject[pid] = byProject[pid] || { gemini: 0, handoffs: 0, unread: 0 }; byProject[pid][key] += 1; } };
    let geminiCount = 0, unreadCount = 0, stagedHandoffs = 0;
    msgs.forEach((m) => {
      if (!m || m.retracted || m.superseded_by) return;
      const g = isGeminiRequest(m), u = isUnreadNote(m);
      if (g) geminiCount += 1;
      if (u) unreadCount += 1;
      new Set([m.sender_project_id, ...(Array.isArray(m.target_project_ids) ? m.target_project_ids : [])].filter(Boolean)).forEach((pid) => { if (g) bump(pid, "gemini"); if (u) bump(pid, "unread"); });
    });
    tickets.forEach((t) => { const st = String(t?.status || "").toUpperCase(); if (st === "STAGED" || st === "CLAIMED") { stagedHandoffs += 1; bump(t.project_id || t.repo_slug || "", "handoffs"); } });
    return { geminiCount, unreadCount, totalNotes: msgs.filter((m) => m && !m.retracted).length, stagedHandoffs, totalTickets: tickets.length, byProject };
  }

  function collectProjectChips(bundle) {
    const byLabel = new Map(), seenIds = new Set();
    const addProj = (id, rawLabel) => {
      const pid = String(id || "").trim(), pidLow = pid.toLowerCase();
      if (!pid || pidLow === "gemini" || seenIds.has(pidLow)) return;
      const display = String(rawLabel || "").trim() || pid, normKey = display.toLowerCase(), existing = byLabel.get(normKey);
      seenIds.add(pidLow);
      if (existing) { if (!existing.projectIds.some((x) => x.toLowerCase() === pidLow)) existing.projectIds.push(pid); return; }
      byLabel.set(normKey, { id: pid, projectIds: [pid], label: display });
    };
    (bundle?.project_statuses || []).forEach((s) => addProj(s?.project_id, s?.project_name || s?.slug || ""));
    (V9.state?.wsTree?.projects || []).forEach((p) => addProj(p?.project_id, p?.project_name));
    (bundle?.messages || []).forEach((m) => { if (m?.sender_project_id) addProj(m.sender_project_id, m.sender_project_name || m.sender_slug); });
    return Array.from(byLabel.values());
  }

  function resolveActiveScope(chips, bundle) {
    const wanted = normalizeProjectIds(ns.projectIds?.length ? ns.projectIds : ns.projectId);
    if (!wanted.length) return { ids: [], label: "" };
    const out = new Set(wanted), wantSet = new Set(wanted);
    let label = "";
    const addKeys = (vals, name) => {
      const clean = vals.map((x) => String(x || "").trim()).filter(Boolean);
      if (clean.some((x) => wantSet.has(x.toLowerCase()))) { clean.forEach((x) => out.add(x)); if (!label && name) label = String(name); }
    };
    const st = V9.state || {}, h = st.bundle?.project_hierarchy || {}, list = (x) => (Array.isArray(x) ? x : []);
    const extraProjs = [...(typeof V9.ProjectsModal?.collectProjects === "function" ? V9.ProjectsModal.collectProjects(st.bundle, st.wsTree, bundle) : []),
      ...list(bundle?.project_statuses), ...list(st.wsTree?.projects), ...list(h.top_projects), ...list(h.idle_projects), ...list(Array.isArray(h.other_projects) ? h.other_projects : h.other_projects?.projects)];
    extraProjs.forEach((p) => p && addKeys([p.project_id, p.slug, p.repo_slug, p.project_name], p.project_name || p.slug));
    out.forEach((v) => wantSet.add(String(v).toLowerCase()));
    (Array.isArray(chips) ? chips : []).forEach((c) => addKeys([...(c.projectIds || [c.id]), c.label], c.label));
    return { ids: Array.from(out), label: label || String(ns.projectId || "") };
  }

  function formatRoute(msg) {
    const m = msg && typeof msg === "object" ? msg : {}, scope = String(m.scope || "").toLowerCase();
    const sender = m.sender_tag || (m.sender_slug ? `@${m.sender_slug}` : m.sender_project_name || m.sender_project_id || "—");
    const n = Number(m.recipient_count) || (Array.isArray(m.target_project_ids) ? m.target_project_ids.length : 0);
    if (scope === "all") return `${sender} -> @all (${n})`;
    if (scope === "group" || scope === "oaw") {
      const gt = msgGroupTags(m)[0];
      return gt ? `${sender} -> @${gt} (${n})` : `${sender} -> group (${n})`;
    }
    return `${sender} -> ${Array.isArray(m.target_tags) && m.target_tags.length ? m.target_tags.join(", ") : (m.to_raw || "—")}`;
  }

  async function copyString(text, label) {
    if (!text) return false;
    if (typeof V9.copyText === "function" && await V9.copyText(text, label)) return true;
    if (typeof navigator !== "undefined" && navigator.clipboard && typeof navigator.clipboard.writeText === "function") {
      try { await navigator.clipboard.writeText(String(text)); V9.showToast?.(label || "Copied"); return true; } catch (_e) {}
    }
    return false;
  }

  const buildCopyPayload = (msg) => [
    msg.header || msg.summary || "Project Note", `Route: ${formatRoute(msg)}`,
    msg.created_ts || msg.created_at ? `Time: ${fmtTs(msg.created_ts || msg.created_at, msg.age)}` : "",
    "", msg.what_and_why || "", msg.technical_nugget ? `\nTechnical Note:\n${msg.technical_nugget}` : "",
  ].filter((l, i) => l !== "" || i === 3).join("\n").trim();

  function reconcileNoteReceipts(msg, targetSt, actorRaw, res) {
    const mid = String(msg.id || ""), resMsg = Array.isArray(res?.messages) ? (res.messages.find((m) => m && String(m.id || "") === mid) || res.messages[0]) : null;
    const src = resMsg && typeof resMsg === "object" ? resMsg : (res && typeof res === "object" ? res : null);
    if (src) {
      if (src.receipts && typeof src.receipts === "object") msg.receipts = Object.assign({}, msg.receipts || {}, src.receipts);
      if (src.counts && typeof src.counts === "object") msg.counts = Object.assign({}, msg.counts || {}, src.counts);
      if (src.receipt_details && typeof src.receipt_details === "object") { msg.receipt_details = src.receipt_details; return; }
    }
    const cp = res?.caller_project && typeof res.caller_project === "object" ? res.caller_project : null;
    const norm = (v) => String(v || "").trim().toLowerCase().replace(/^@/, "");
    let actorKey = norm(actorRaw || cp?.project_id || cp?.slug || cp?.project_name);
    const rd = msg.receipt_details && typeof msg.receipt_details === "object" ? msg.receipt_details : null;
    if (!actorKey && rd && Array.isArray(rd.unseen) && rd.unseen.length === 1) actorKey = norm(rd.unseen[0]?.project_id || rd.unseen[0]?.slug || rd.unseen[0]?.project_name);
    if (!actorKey && msg.receipts && typeof msg.receipts === "object") {
      const uns = Object.entries(msg.receipts).filter(([, r]) => !r?.status || String(r.status).toLowerCase() === "unseen").map(([k]) => k);
      if (uns.length === 1) actorKey = norm(uns[0]);
    }
    if (!actorKey) return;
    let moved = null;
    if (rd) {
      ["read", "accepted", "replied", "skipped", "unseen"].forEach((bk) => {
        if (!Array.isArray(rd[bk])) return;
        rd[bk] = rd[bk].filter((r) => { const hit = r && [r.project_id, r.slug, r.project_name, r.tag].some((v) => norm(v) === actorKey); if (hit && !moved) moved = r; return !hit; });
      });
      if (!moved && cp && norm(cp.project_id || cp.slug) === actorKey) moved = { project_id: cp.project_id || actorKey, project_name: cp.project_name || cp.slug || actorKey, slug: cp.slug || "", tag: cp.tag || "" };
      if (moved) { moved.status = targetSt; (rd[targetSt] = Array.isArray(rd[targetSt]) ? rd[targetSt] : []).push(moved); }
    }
    if (msg.receipts && typeof msg.receipts === "object") {
      const rKey = Object.keys(msg.receipts).find((k) => norm(k) === actorKey) || moved?.project_id || (cp?.project_id && norm(cp.project_id) === actorKey ? cp.project_id : "");
      if (rKey) msg.receipts[rKey] = Object.assign({}, msg.receipts[rKey] || {}, { status: targetSt });
    } else if (moved?.project_id) msg.receipts = { [moved.project_id]: { status: targetSt } };
  }

  async function markNoteStatus(msg, status = "read") {
    if (!msg) return;
    const targetSt = String(status || "read").trim().toLowerCase() === "skipped" ? "skipped" : "read", mid = String(msg.id || "");
    const callerProj = String(V9.state?.soloProject || "").trim(), actor = callerProj || String(ns.projectId || ns.bundle?.caller_project_id || ns.bundle?.caller_project || "").trim();
    if (mid) ns.expandedIds.add(mid);
    msg.my_status = targetSt;
    if (msg.counts && Number(msg.counts.unseen || 0) > 0) { msg.counts.unseen = Math.max(0, Number(msg.counts.unseen) - 1); msg.counts[targetSt] = Number(msg.counts[targetSt] || 0) + 1; }
    if (ns.bundle?.counts && Number(ns.bundle.counts.unread_count || 0) > 0) ns.bundle.counts.unread_count -= 1;
    reconcileNoteReceipts(msg, targetSt, actor, null);
    if (!V9.state?.demoMode && isLiveAuth() && typeof V9.apiFetch === "function" && msg.id) {
      const body = { note_id: msg.id, status: targetSt };
      if (callerProj) body.caller_project = callerProj;
      const ep = targetSt === "skipped" ? "/web/api/workspace-notes/mark-status" : "/web/api/workspace-notes/read";
      try { const res = await V9.apiFetch(ep, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }); if (res && typeof res === "object") reconcileNoteReceipts(msg, targetSt, actor, res); } catch (_err) {}
    }
    V9.showToast?.(targetSt === "skipped" ? "Note skipped" : "Marked read");
    render(ns.hostEl, ns.bundle); V9.CockpitNav?.syncChrome?.();
  }

  function renderLockedPreview(containerEl, counts) {
    const host = containerEl || ns.hostEl || getDefaultHost();
    if (!host || typeof document.createElement !== "function") return null;
    const c = counts && typeof counts === "object" ? counts : {};
    const stats = [["Active 30d", c.active_30d_count], ["Unread", c.unread_count], ["Directed", c.directed_count], ["Stale", c.stale_count], ["Superseded", c.superseded_count], ["Active Projects", c.active_projects_count]]
      .map(([lbl, val]) => el("div", "v9-ws-notes-locked-stat", null, [el("dt", "v9-ws-notes-locked-lbl", lbl), el("dd", "v9-ws-notes-locked-val", String(Math.max(0, Number(val) || 0)))]));
    const card = el("section", { class: "v9-ws-notes-locked-card", "aria-label": "Relays locked summary" }, null, [
      el("div", "v9-ws-notes-locked-hdr", null, [el("span", "va-kicker", "Relays · 30d Summary"), el("span", { class: "v9-ws-notes-badge", "data-tone": "warn" }, "Locked")]),
      el("dl", "v9-ws-notes-locked-grid", null, stats), el("p", "v9-ws-notes-locked-prompt", "Sign in to Studio to view relays, @gemini requests, and project status."),
    ]);
    clearNode(host); host.appendChild(card); return card;
  }

  function buildToolbar(bundle, unreadCount, visibleCount, precomputedChips, activeProjIds, isScoped, scopedLabel) {
    const scopeBtns = [["all", "All"], ...collectBundleGroups(bundle).map((g) => [g.tag, g.label]), ["directed", "Directed"], ["gemini", "Gemini"]].map(([key, label]) => {
      const b = el("button", { type: "button", class: "va-tb-btn", "data-v9-notes-scope": key, "data-scope": key, "aria-pressed": ns.scope === key ? "true" : "false" }, label);
      b.addEventListener("click", () => { if (ns.scope !== key) { ns.scope = key; loadAndRender(ns.hostEl); } });
      return b;
    });
    const chips = isScoped ? [] : (Array.isArray(precomputedChips) ? precomputedChips : collectProjectChips(bundle));
    const activeSet = new Set(normalizeProjectIds(Array.isArray(activeProjIds) ? activeProjIds : resolveActiveScope(chips, bundle).ids));
    let projSelect = null, selectedVal = "";
    if (!isScoped) {
      const opts = [el("option", { value: "" }, "All Projects"), ...chips.map((p) => {
        const ids = Array.isArray(p.projectIds) && p.projectIds.length ? p.projectIds : [p.id], opt = el("option", { value: p.id }, p.label);
        if (ids.some((pid) => activeSet.has(String(pid || "").trim().toLowerCase()))) { opt.selected = true; selectedVal = p.id; }
        return opt;
      })];
      if (!selectedVal && opts.length) opts[0].selected = true;
      projSelect = el("select", { id: "v9WsNotesProjSelect", class: "v9-select", "aria-label": "Filter relays by project" }, null, opts);
      projSelect.value = selectedVal;
      projSelect.addEventListener("change", () => {
        const val = String(projSelect.value || "").trim(), hit = val ? chips.find((c) => c.id === val) : null;
        ns.projectId = val; ns.projectIds = hit?.projectIds?.length ? hit.projectIds.slice() : (val ? [val] : []);
        loadAndRender(ns.hostEl);
      });
    }
    const mkSwitch = (id, text, checked, onChange) => {
      const chk = el("input", { id, class: "v9-sr-only", type: "checkbox" });
      chk.checked = Boolean(checked); if (checked) chk.setAttribute("checked", "");
      chk.addEventListener("change", () => onChange(Boolean(chk.checked)));
      return el("label", { class: "v9-switch-pill", for: id, "data-active": checked ? "true" : "false" }, null, [chk, el("span", "", text)]);
    };
    const refreshBtn = el("button", { id: "v9WsNotesRefreshBtn", type: "button", class: "v9-card-action-btn" }, "Refresh");
    refreshBtn.addEventListener("click", () => refresh());
    return el("div", "v9-ws-notes-toolbar", null, [
      el("div", "v9-ws-notes-toolbar-brand", null, [el("h2", "v9-ws-notes-title", scopedLabel ? `${scopedLabel} · Relays` : "Relays"), el("span", "v9-ws-notes-count", null, [el("span", "v9-ws-notes-unread-meta", `${unreadCount} unread · `), el("span", "v9-meta-inline", `${visibleCount} ${visibleCount === 1 ? "note" : "notes"}`)])]),
      el("div", "v9-ws-notes-toolbar-controls", null, [el("div", { class: "va-tb-group", role: "group", "aria-label": "Filter notes by scope" }, null, scopeBtns), projSelect, mkSwitch("v9WsNotesUnreadChk", "Unread Only", ns.unreadOnly, (v) => { ns.unreadOnly = v; loadAndRender(ns.hostEl); }), mkSwitch("v9WsNotesHistoryChk", "History", ns.showHistory, (v) => { ns.showHistory = v; loadAndRender(ns.hostEl); }), refreshBtn]),
    ]);
  }
  function buildStatusStrip(statuses) {
    const cards = (Array.isArray(statuses) ? statuses : []).filter((s) => s && typeof s === "object").map((item) => {
      const tsStr = fmtTs(item.updated_ts || item.updated_at, item.age);
      return el("article", { class: item.is_stale ? "v9-ws-notes-status-card is-stale" : "v9-ws-notes-status-card" }, null, [
        el("div", "v9-ws-notes-status-top", null, [el("span", "v9-ws-notes-status-name", item.project_name || item.slug || item.project_id || "Project"), tsStr ? el("span", "v9-ws-notes-age", tsStr) : null]),
        el("div", "v9-ws-notes-status-line", `Working: ${item.working_on_now || "—"}`), el("div", "v9-ws-notes-status-line", `Up Next: ${item.up_next || "—"}`),
      ]);
    });
    const board = el("details", "v9-ws-notes-status-board", null, [el("summary", "v9-ws-notes-section-summary", `Project Status (${cards.length})`), el("div", "v9-ws-notes-status-strip", null, cards)]);
    board.open = false; return board;
  }

  function buildHandoffStrip(bundle, activeProjIds) {
    const raw = Array.isArray(bundle?.handoff_tickets) ? bundle.handoff_tickets : (Array.isArray(V9.state?.wsTree?.queue?.tickets) ? V9.state.wsTree.queue.tickets : []);
    const activeSet = new Set(normalizeProjectIds(Array.isArray(activeProjIds) ? activeProjIds : (ns.projectIds.length ? ns.projectIds : ns.projectId)));
    const filtered = raw.filter((t) => t && typeof t === "object" && (ns.showHistory || String(t.status || "").toUpperCase() !== "SUPERSEDED")
      && (!activeSet.size || !String(t.project_id || t.repo_slug || "").trim() || activeSet.has(String(t.project_id || t.repo_slug || "").trim().toLowerCase())));
    const stagedCount = filtered.filter((t) => String(t.status || "").toUpperCase() === "STAGED").length;
    const list = (ns.showHistory ? filtered : filtered.slice(0, 6)).map((t) => {
      const statusTxt = String(t.status || "STAGED").toUpperCase(), titleTxt = t.title || t.summary || t.task || t.ticket_id || t.id || "Handoff Ticket";
      const timeTxt = fmtTs(t.updated_at || t.created_at || t.ts, t.age || ""), sid = t.conversation_id || t.session_id || "";
      const copyBtn = el("button", { type: "button", class: "v9-ghost-btn v9-ghost-btn-sm" }, "Copy Note"), openBtn = sid ? el("button", { type: "button", class: "v9-ghost-btn v9-ghost-btn-sm" }, "Open") : null;
      copyBtn.addEventListener("click", () => copyString(`${titleTxt} (${statusTxt})${t.summary ? `\n${t.summary}` : ""}`, "Copied handoff note"));
      if (openBtn) openBtn.addEventListener("click", () => { V9.Workspace?.setSubView?.("files"); V9.Workspace?.selectSession?.(sid); });
      return el("li", "v9-ws-notes-handoff-row", null, [el("span", { class: "v9-ws-notes-badge", "data-tone": statusTxt === "STAGED" ? "accent" : "muted" }, statusTxt), el("span", "v9-ws-notes-handoff-title", titleTxt), timeTxt ? el("span", "v9-ws-notes-age", timeTxt) : null, el("span", "v9-ws-notes-handoff-actions", null, [openBtn, copyBtn])]);
    });
    const wrap = el("details", "v9-ws-notes-handoffs", null, [el("summary", "v9-ws-notes-section-summary", `Handoff Queue · ${stagedCount} staged · ${filtered.length} shown`), list.length ? el("ul", "v9-ws-notes-handoff-list", null, list) : el("p", "v9-meta-inline", "No handoff tickets recorded.")]);
    wrap.open = stagedCount > 0 || (ns.showHistory && list.length > 0); return wrap;
  }

  function buildReferenceList(refs) {
    const items = (Array.isArray(refs) ? refs : []).filter((r) => r && typeof r === "object").map((r) => {
      const sym = String(r.symbol || "").trim(), status = String(r.symbol_status || "").trim(), isStale = Boolean(r.symbol_stale || status === "STALE SYMBOL" || status === "SYMBOL_MISSING");
      return el("li", "v9-ws-notes-ref-item", null, [
        el("div", "v9-ws-notes-ref-main", null, [
          r.repo_commit || r.commit ? el("code", "v9-ws-notes-code-chip", r.repo_commit || r.commit) : null, r.path_span || r.path ? el("code", "v9-ws-notes-code-chip", r.path_span || r.path) : null,
          sym ? el("code", "v9-ws-notes-badge", sym.startsWith("#") ? sym : `#${sym}`) : null,
          isStale ? el("span", { class: "v9-ws-notes-badge", "data-tone": "warn" }, String(r.stale_label || "").trim() || "[STALE SYMBOL]") : null,
          r.session_id ? el("span", { class: "v9-ws-notes-badge", "data-tone": "muted" }, r.session_id) : null,
        ]),
        r.note ? el("p", "v9-ws-notes-ref-note", r.note) : null,
      ]);
    });
    return el("section", "v9-ws-notes-sec", null, [el("h4", "v9-ws-notes-sec-lbl", "References"), el("ul", "v9-ws-notes-ref-list", null, items)]);
  }

  function buildReceiptSection(msg) {
    const rows = [], seen = new Set(), rd = msg.receipt_details && typeof msg.receipt_details === "object" ? msg.receipt_details : null;
    ["read", "accepted", "replied", "skipped", "unseen"].forEach((st) => (rd && Array.isArray(rd[st]) ? rd[st] : []).forEach((r) => {
      const pid = String(r?.project_id || r?.slug || r?.project_name || "");
      if (pid && !seen.has(pid)) { seen.add(pid); rows.push({ label: r.project_name || r.slug || pid, status: st }); }
    }));
    if (!rows.length && msg.receipts && typeof msg.receipts === "object") Object.entries(msg.receipts).forEach(([pid, r]) => {
      if (pid && !seen.has(pid)) { seen.add(pid); rows.push({ label: pid, status: String(r?.status || "unseen") }); }
    });
    if (!rows.length) return null;
    let readCount = 0, skippedCount = 0, unseenCount = 0;
    rows.forEach((r) => { const st = String(r.status || "unseen").toLowerCase(); if (st === "read" || st === "accepted" || st === "replied") readCount += 1; else if (st === "skipped") skippedCount += 1; else unseenCount += 1; });
    const disc = el("details", "v9-ws-notes-receipts-disc", null, [
      el("summary", "v9-ws-notes-receipts-summary", `Project Receipts (${rows.length}): ${readCount} read · ${skippedCount} skipped · ${unseenCount} unseen`),
      el("div", "v9-ws-notes-receipts", null, rows.map((r) => el("span", { class: "v9-ws-notes-receipt-chip", "data-receipt-status": r.status }, `${r.label}: ${r.status}`))),
    ]);
    disc.open = false; return el("section", "v9-ws-notes-sec", null, [disc]);
  }

  function buildNoteActionsBar(msg, expanded) {
    const unread = isUnreadNote(msg), btn = (act, label, extra) => el("button", Object.assign({ type: "button", class: "v9-card-action-btn", "data-relay-action": act }, extra || {}), label);
    const markBtn = unread ? btn("mark-read", "Mark Read") : null;
    const skipBtn = unread ? btn("skip", "Skip") : null, copyNoteBtn = btn("copy-note", "Copy Note");
    if (markBtn) markBtn.addEventListener("click", () => markNoteStatus(msg, "read"));
    if (skipBtn) skipBtn.addEventListener("click", () => markNoteStatus(msg, "skipped"));
    copyNoteBtn.addEventListener("click", () => copyString(buildCopyPayload(msg), "Note copied"));
    const metaBadges = el("div", "v9-ws-notes-badges", null, [msg.area ? el("span", "v9-ws-notes-badge", msg.area) : null, isGeminiRequest(msg) ? el("span", { class: "v9-ws-notes-badge", "data-tone": "gemini" }, "@gemini Requests") : null, msg.superseded_by ? el("span", { class: "v9-ws-notes-badge", "data-tone": "muted" }, `Superseded by ${msg.superseded_by}`) : null]);
    const bar = el("div", "v9-ws-notes-card-actions-bar", null, [metaBadges, el("div", "v9-ws-notes-actions", null, [markBtn, skipBtn, copyNoteBtn])]);
    setHidden(bar, !expanded); return bar;
  }

  function buildNoteBody(msg, bodyId, hdrId, expanded) {
    const secs = [el("section", "v9-ws-notes-sec", null, [el("h4", "v9-ws-notes-sec-lbl", "What & Why"), ...String(msg.what_and_why || "No description provided.").split(/\n{2,}/).map((p) => el("p", "v9-ws-notes-prose", p.trim()))])];
    const nugget = String(msg.technical_nugget || "").trim();
    if (nugget) {
      const copyTechBtn = el("button", { type: "button", class: "v9-card-action-btn", "data-relay-action": "copy-tech" }, "Copy Technical Note");
      copyTechBtn.addEventListener("click", () => copyString(nugget, "Technical note copied"));
      secs.push(el("section", "v9-ws-notes-sec", null, [el("div", "v9-ws-notes-sec-hdr", null, [el("h4", "v9-ws-notes-sec-lbl", "Technical Note"), copyTechBtn]), el("pre", { class: "v9-ws-notes-code", tabindex: "0" }, null, [el("code", "", nugget)])]));
    }
    const receiptsSec = buildReceiptSection(msg); if (receiptsSec) secs.push(receiptsSec);
    if (Array.isArray(msg.references) && msg.references.length) secs.push(buildReferenceList(msg.references));
    const body = el("div", { id: bodyId, class: "v9-ws-notes-card-body", role: "region", "aria-labelledby": hdrId }, null, [el("div", "v9-ws-notes-card-body-inner", null, secs)]);
    setHidden(body, !expanded); return body;
  }

  function buildNotesAccordion(messages) {
    if (!ns.expandedSeeded) {
      const dm = ns.selectedId && messages.find((m, i) => String(m.id || `note-${i}`) === ns.selectedId), seed = dm || messages.find((m) => isUnreadNote(m));
      if (seed) { const sid = String(seed.id || `note-${messages.indexOf(seed)}`); ns.expandedIds.add(sid); ns.selectedId = sid; V9.WorkspacesState?.setNotesSelectedId?.(sid); }
    }
    const list = el("div", "v9-ws-notes-list");
    messages.forEach((msg, idx) => {
      const mid = String(msg.id || `note-${idx}`), expanded = ns.expandedIds.has(mid), unread = isUnreadNote(msg), tsStr = fmtTs(msg.created_ts || msg.created_at, msg.age || "");
      const hasStale = Array.isArray(msg.references) && msg.references.some((r) => r && (r.symbol_stale || r.symbol_status === "STALE SYMBOL" || r.symbol_status === "SYMBOL_MISSING"));
      const k = `${mid.replace(/[^a-zA-Z0-9_-]/g, "-")}-${idx}`, hdrId = `v9RelayHdr-${k}`, bodyId = `v9RelayBody-${k}`;
      const unreadEl = unread ? el("span", "v9-ws-notes-unread", null, [el("span", { class: "v9-ws-notes-unread-dot", "aria-hidden": "true" }), el("span", "sr-only", "Unread")]) : null;
      const metaBadges = el("div", "v9-ws-notes-badges", null, [msg.kind ? el("span", { class: "v9-ws-notes-badge", "data-kind": msg.kind }, msg.kind) : null, isGeminiRequest(msg) ? el("span", { class: "v9-ws-notes-badge", "data-tone": "gemini" }, "@gemini") : null, hasStale ? el("span", { class: "v9-ws-notes-badge", "data-tone": "warn" }, "[STALE SYMBOL]") : null, msg.is_stale ? el("span", { class: "v9-ws-notes-badge", "data-tone": "warn" }, "Stale") : null]);
      const hdrBtn = el("button", { type: "button", id: hdrId, class: "v9-ws-notes-row v9-ws-notes-card-hdr", "aria-expanded": expanded ? "true" : "false", "aria-controls": bodyId }, null, [
        el("div", "v9-ws-notes-row-top", null, [el("div", "v9-ws-notes-row-main", null, [unreadEl, el("span", "v9-ws-notes-summary", msg.summary || msg.header || mid)]), el("span", "v9-ws-notes-card-hdr-right", null, [tsStr ? el("span", "v9-ws-notes-age", tsStr) : null, el("span", { class: "v9-ws-notes-chevron", "aria-hidden": "true" })])]),
        el("div", "v9-ws-notes-row-meta", null, [metaBadges, el("span", "v9-ws-notes-route", formatRoute(msg))]),
      ]);
      const actionsBar = buildNoteActionsBar(msg, expanded), bodyEl = buildNoteBody(msg, bodyId, hdrId, expanded);
      const card = el("article", { class: "v9-ws-notes-card", "data-note-id": mid, "data-expanded": expanded ? "true" : "false", "data-unread": unread ? "true" : "false" }, null, [el("header", "v9-ws-notes-card-top", null, [hdrBtn, actionsBar]), bodyEl]);
      hdrBtn.addEventListener("click", () => {
        const nextOpen = !ns.expandedIds.has(mid); ns.expandedSeeded = true;
        if (nextOpen) { ns.expandedIds.add(mid); ns.selectedId = mid; } else { ns.expandedIds.delete(mid); if (ns.selectedId === mid) ns.selectedId = ""; }
        V9.WorkspacesState?.setNotesSelectedId?.(ns.selectedId);
        card.setAttribute("data-expanded", nextOpen ? "true" : "false"); hdrBtn.setAttribute("aria-expanded", nextOpen ? "true" : "false");
        setHidden(actionsBar, !nextOpen); setHidden(bodyEl, !nextOpen);
      });
      list.appendChild(card);
    });
    return list;
  }

  function syncScopeState(opts) {
    const o = opts && typeof opts === "object" ? opts : {}, solo = String(V9.state?.soloProject || "").trim();
    if (o.scope) ns.scope = o.scope;
    if ("projectId" in o) { ns.projectId = String(o.projectId || ""); ns.projectIds = Array.isArray(o.projectIds) ? o.projectIds.filter(Boolean) : (ns.projectId ? [ns.projectId] : []); }
    else if (Array.isArray(o.projectIds)) { ns.projectIds = o.projectIds.filter(Boolean); ns.projectId = ns.projectIds[0] || ""; }
    else if (solo) { if (ns.lastSolo !== solo || !ns.projectId) { ns.projectId = solo; ns.projectIds = []; } }
    else if (ns.lastSolo) { ns.projectId = ""; ns.projectIds = []; }
    ns.lastSolo = solo;
  }
  function renderEmptyState(isError, errMsg) {
    const btn = el("button", { type: "button", class: "v9-nav-btn v9-btn-primary" }, isError ? "Retry" : "Reset filters");
    btn.addEventListener("click", () => { if (!isError) { ns.scope = "all"; ns.unreadOnly = false; ns.showHistory = false; if (!String(V9.state?.soloProject || "").trim()) { ns.projectId = ""; ns.projectIds = []; } } loadAndRender(ns.hostEl); });
    return el("section", { class: "va-empty-state", "data-kind": isError ? "stale" : "filtered" }, null, [
      el("h3", "va-empty-title", isError ? "Relays unavailable" : "No matching relays"),
      el("p", "va-empty-copy", isError ? (errMsg || "Could not load workspace relays.") : "Adjust scope, project, or history filters to view relays."),
      el("div", "va-empty-actions", null, [btn]),
    ]);
  }
  function render(containerEl, data) {
    const host = containerEl || ns.hostEl || getDefaultHost();
    if (!host || typeof host.appendChild !== "function" || typeof document.createElement !== "function") return;
    ns.hostEl = host;
    const bundle = data && typeof data === "object" ? data : (ns.bundle || { ok: true, project_statuses: [], messages: [], counts: {} });
    if (bundle.locked === true) { renderLockedPreview(host, bundle.counts); return; }
    ns.bundle = bundle; if (V9.state) V9.state.notesData = bundle;
    syncScopeState();
    const groups = collectBundleGroups(bundle), rawSc = String(ns.scope || "all").trim().toLowerCase();
    const sc = ["all", "group", "directed", "gemini"].includes(rawSc) ? rawSc : (normGroupTag(rawSc) || "all");
    ns.scope = (["all", "group", "directed", "gemini"].includes(sc) || groups.some((g) => g.tag === sc)) ? sc : "all";
    const isScoped = Boolean(String(V9.state?.soloProject || "").trim());
    const projChips = collectProjectChips(bundle), scopeInfo = resolveActiveScope(projChips, bundle), activeProjIds = scopeInfo.ids;
    const messages = filterNotesLocally(bundle.messages, { scope: ns.scope, project_id: activeProjIds, unread_only: ns.unreadOnly, include_superseded: ns.showHistory });
    const signals = countSignals(bundle, V9.state && V9.state.wsTree), unreadCount = messages.filter(isUnreadNote).length;
    const rawStatuses = Array.isArray(bundle.project_statuses) ? bundle.project_statuses : [], activeSet = new Set(normalizeProjectIds(activeProjIds));
    const statuses = isScoped ? rawStatuses.filter((s) => s && [s.project_id, s.slug, s.project_name].some((v) => activeSet.has(String(v || "").trim().toLowerCase()))) : rawStatuses;
    clearNode(host);
    host.appendChild(buildToolbar(bundle, unreadCount, messages.length, projChips, activeProjIds, isScoped, isScoped ? scopeInfo.label : ""));
    if (statuses.length) host.appendChild(buildStatusStrip(statuses));
    if (host.id === "v9WsNotesPanel") host.appendChild(buildHandoffStrip(bundle, activeProjIds));
    host.appendChild(messages.length ? buildNotesAccordion(messages) : renderEmptyState(false, ""));
    V9.Workspace?.updateSignals?.(bundle, signals);
  }
  const fetchLiveNotes = (qs) => V9.apiFetch(`/web/api/workspace-notes?${qs}`);
  async function fetchLockedPreview() { const base = typeof V9.getBasePath === "function" ? V9.getBasePath() : ""; const res = await fetch(`${base}/web/api/workspace-notes`, { headers: { Accept: "application/json" } }); return res && res.ok ? res.json() : null; }
  async function loadAndRender(containerEl, opts) {
    const host = containerEl || ns.hostEl || getDefaultHost();
    if (host) ns.hostEl = host;
    syncScopeState(opts);
    const seq = ++ns.reqSeq;
    try {
      let data = null;
      if (V9.state && V9.state.demoMode) {
        const fn = V9.DemoDocs && V9.DemoDocs.getDemoWorkspaceNotesBundle;
        data = typeof fn === "function" ? await Promise.resolve(fn({ scope: "all", unread_only: false, days: 30, include_superseded: true })) : { ok: true, messages: [], project_statuses: [], counts: {} };
      } else if (isLiveAuth()) {
        const qs = new URLSearchParams({ scope: "all", unread_only: "0", days: "30", include_superseded: "1" });
        if (ns.projectId) qs.set("caller_project", ns.projectId);
        data = await fetchLiveNotes(qs.toString());
      } else data = await fetchLockedPreview();
      if (seq !== ns.reqSeq) return null;
      if (!data || data.locked === true) { renderLockedPreview(host, data && data.counts); return data; }
      render(host, data); return data;
    } catch (err) {
      if (seq !== ns.reqSeq) return null;
      if (err && (err.status === 401 || err.status === 403)) { V9.handleUnauthorized?.("Session locked — enter passphrase to view Relays."); return null; }
      if (host) { clearNode(host); host.appendChild(renderEmptyState(true, err && err.message)); }
      return null;
    }
  }
  const refresh = () => loadAndRender(ns.hostEl), setSubView = (sub) => V9.Workspace?.setSubView?.(sub);
  function reset() { ns.reqSeq += 1; ns.scope = "all"; ns.projectId = ""; ns.projectIds = []; ns.unreadOnly = false; ns.showHistory = false; ns.selectedId = ""; ns.expandedIds.clear(); ns.expandedSeeded = false; ns.bundle = null; ns.lastSolo = ""; clearNode(ns.hostEl || getDefaultHost()); }
  V9.WorkspaceNotes = { loadAndRender, render, refresh, setSubView, reset, renderLockedPreview, filterNotesLocally, countSignals, collectProjectChips, normGroupTag, msgGroupTags, collectBundleGroups, formatRoute };
})();
