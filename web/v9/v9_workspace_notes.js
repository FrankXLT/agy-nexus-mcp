/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 — Unified Workspace Project Notes, @gemini Requests & Handoff History */
(() => {
  "use strict";
  const root = typeof window !== "undefined" ? window : globalThis;
  const V9 = (root.AgyV9 = root.AgyV9 || root.V9 || {});
  if (!root.V9) root.V9 = V9;
  const isLiveAuth = (s = V9.state) => (typeof V9.isLiveAuthenticated === "function" ? V9.isLiveAuthenticated() : Boolean(s && !s.demoMode && (s.sessionUnlocked || s.passphrase)));

  const ns = { scope: "all", projectId: "", projectIds: [], unreadOnly: false, showHistory: false, selectedId: "", visibleMessages: [], rowById: new Map(), pendingAdvanceIdx: -1, shellEl: null, mainEl: null, bundle: null, reqSeq: 0, hostEl: null, lastSolo: "" };
  const noteId = (msg, idx) => String((msg && msg.id) || `note-${idx}`);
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

  const cloneMap = (o) => (o && typeof o === "object" ? Object.assign({}, o) : o);
  const cloneReceipts = (rd) => (!rd || typeof rd !== "object" ? rd : Object.assign({}, rd, Object.fromEntries(["read", "accepted", "replied", "skipped", "unseen"].filter((k) => Array.isArray(rd[k])).map((k) => [k, rd[k].map(cloneMap)]))));
  function snapshotNoteState(msg, bundle) {
    const receipts = msg.receipts && typeof msg.receipts === "object" ? Object.fromEntries(Object.entries(msg.receipts).map(([k, v]) => [k, cloneMap(v)])) : msg.receipts;
    const projUnread = Array.isArray(bundle?.project_statuses) ? bundle.project_statuses.map((p) => (p && typeof p === "object" && Object.prototype.hasOwnProperty.call(p, "unread_count") ? { p, v: p.unread_count } : null)).filter(Boolean) : [];
    return { hasSt: Object.prototype.hasOwnProperty.call(msg, "my_status"), st: msg.my_status, counts: cloneMap(msg.counts), bc: cloneMap(bundle?.counts), receipts, rd: cloneReceipts(msg.receipt_details), projUnread, adv: ns.pendingAdvanceIdx };
  }
  function restoreNoteState(msg, bundle, s) {
    if (!s) return;
    if (s.hasSt) msg.my_status = s.st; else delete msg.my_status;
    if (s.counts !== undefined) msg.counts = s.counts; if (s.receipts !== undefined) msg.receipts = s.receipts; if (s.rd !== undefined) msg.receipt_details = s.rd;
    if (bundle && s.bc !== undefined) bundle.counts = s.bc;
    s.projUnread.forEach((e) => { e.p.unread_count = e.v; }); ns.pendingAdvanceIdx = s.adv;
  }

  async function markNoteStatus(msg, status = "read") {
    if (!msg) return;
    const rawSt = String(status || "read").trim().toLowerCase(), mid = String(msg.id || "");
    const targetSt = rawSt === "skipped" ? "skipped" : (rawSt === "unseen" || rawSt === "unread" ? "unseen" : "read");
    const callerProj = String(V9.state?.soloProject || "").trim(), wasUnread = isUnreadNote(msg);
    const actor = callerProj || String(ns.projectId || ns.bundle?.caller_project_id || ns.bundle?.caller_project || "").trim();
    const prevSt = String(msg.my_status || (wasUnread ? "unseen" : "read")).toLowerCase(), seq = ns.reqSeq, origBundle = ns.bundle, snap = snapshotNoteState(msg, origBundle);
    const drawerEl = typeof document !== "undefined" ? (document.getElementById?.("v9RelayDrawer") || ns.shellEl?.querySelector?.("#v9RelayDrawer")) : null;
    const wasDrawerFocus = Boolean(V9.RelayDrawer?.isOpen?.() && typeof document !== "undefined" && document.activeElement && drawerEl?.contains?.(document.activeElement));
    if (ns.selectedId === mid && (targetSt === "read" || targetSt === "skipped")) { const idx = ns.visibleMessages.findIndex((m, i) => noteId(m, i) === mid); if (idx >= 0) ns.pendingAdvanceIdx = idx; }
    msg.my_status = targetSt;
    if (wasUnread && targetSt !== "unseen") {
      if (msg.counts && Number(msg.counts.unseen || 0) > 0) { msg.counts.unseen = Math.max(0, Number(msg.counts.unseen) - 1); msg.counts[targetSt] = Number(msg.counts[targetSt] || 0) + 1; }
      if (origBundle?.counts && Number(origBundle.counts.unread_count || 0) > 0) origBundle.counts.unread_count -= 1;
    } else if (!wasUnread && targetSt === "unseen") {
      if (msg.counts) { if (Number(msg.counts[prevSt] || 0) > 0) msg.counts[prevSt] = Math.max(0, Number(msg.counts[prevSt]) - 1); msg.counts.unseen = Number(msg.counts.unseen || 0) + 1; }
      if (origBundle?.counts) origBundle.counts.unread_count = Number(origBundle.counts.unread_count || 0) + 1;
    }
    reconcileNoteReceipts(msg, targetSt, actor, null);
    if (!V9.state?.demoMode && isLiveAuth() && typeof V9.apiFetch === "function" && msg.id) {
      const body = callerProj ? { note_id: msg.id, status: targetSt, caller_project: callerProj } : { note_id: msg.id, status: targetSt };
      const ep = targetSt === "read" ? "/web/api/workspace-notes/read" : "/web/api/workspace-notes/mark-status";
      let res = null, reqErr = null;
      try { res = await V9.apiFetch(ep, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }); } catch (err) { reqErr = err; }
      if (seq !== ns.reqSeq || origBundle !== ns.bundle) return;
      if (reqErr || (res && res.ok === false)) {
        restoreNoteState(msg, origBundle, snap);
        const stCode = reqErr?.status || res?.status;
        if (stCode === 401 || stCode === 403) { V9.handleUnauthorized?.("Session locked — enter passphrase to view Relays."); return; }
        if (typeof isLiveAuth === "function" && !isLiveAuth()) return;
        V9.showToast?.("Could not update relay status"); render(ns.hostEl, origBundle); V9.CockpitNav?.syncChrome?.(); return;
      }
      if (typeof isLiveAuth === "function" && !isLiveAuth()) return;
      if (res && typeof res === "object") reconcileNoteReceipts(msg, targetSt, actor, res);
    }
    if (seq !== ns.reqSeq || origBundle !== ns.bundle) return;
    V9.showToast?.(targetSt === "skipped" ? "Note skipped" : (targetSt === "unseen" ? "Marked unread" : "Marked read"));
    render(ns.hostEl, origBundle);
    if (wasDrawerFocus && ns.unreadOnly && ns.visibleMessages.length === 0) ns.hostEl?.querySelector?.(".va-empty-actions button")?.focus?.();
    V9.CockpitNav?.syncChrome?.();
  }

  function renderLockedPreview(containerEl, counts) {
    const host = containerEl || ns.hostEl || getDefaultHost();
    if (!host || typeof document.createElement !== "function") return null;
    V9.RelayDrawer?.close?.({ restoreFocus: false }); ns.shellEl = null; ns.mainEl = null; ns.rowById.clear();
    const c = counts && typeof counts === "object" ? counts : {};
    const stats = [["Active 30d", c.active_30d_count], ["Unread", c.unread_count], ["Directed", c.directed_count], ["Stale", c.stale_count], ["Superseded", c.superseded_count], ["Active Projects", c.active_projects_count]]
      .map(([lbl, val]) => el("div", "v9-ws-notes-locked-stat", null, [el("dt", "v9-ws-notes-locked-lbl", lbl), el("dd", "v9-ws-notes-locked-val", String(Math.max(0, Number(val) || 0)))]));
    const card = el("section", { class: "v9-ws-notes-locked-card", "aria-label": "Relays locked summary" }, null, [
      el("div", "v9-ws-notes-locked-hdr", null, [el("span", "va-kicker", "Relays · 30d Summary"), el("span", { class: "v9-ws-notes-badge", "data-tone": "warn" }, "Locked")]),
      el("dl", "v9-ws-notes-locked-grid", null, stats), el("p", "v9-ws-notes-locked-prompt", "Sign in to Studio to view relays, @gemini requests, and project status."),
    ]);
    clearNode(host); host.appendChild(card); return card;
  }

  function buildToolbar(bundle, unreadCount, visibleCount, scopedLabel) {
    const scopeBtns = [["all", "All"], ...collectBundleGroups(bundle).map((g) => [g.tag, g.label]), ["directed", "Directed"], ["gemini", "Gemini"]].map(([key, label]) => {
      const b = el("button", { type: "button", class: "va-tb-btn", "data-v9-notes-scope": key, "data-scope": key, "aria-pressed": ns.scope === key ? "true" : "false" }, label);
      b.addEventListener("click", () => { if (ns.scope !== key) { ns.scope = key; loadAndRender(ns.hostEl); } });
      return b;
    });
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
      el("div", "v9-ws-notes-toolbar-controls", null, [el("div", { class: "va-tb-group", role: "group", "aria-label": "Filter notes by scope" }, null, scopeBtns), mkSwitch("v9WsNotesUnreadChk", "Unread Only", ns.unreadOnly, (v) => { ns.unreadOnly = v; loadAndRender(ns.hostEl); }), mkSwitch("v9WsNotesHistoryChk", "History", ns.showHistory, (v) => { ns.showHistory = v; loadAndRender(ns.hostEl); }), refreshBtn]),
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

  function selectNoteInPlace(targetId) {
    const nextId = String(targetId || "");
    ns.selectedId = nextId; V9.WorkspacesState?.setNotesSelectedId?.(nextId);
    let hit = null;
    ns.rowById.forEach((btn, id) => {
      const active = Boolean(nextId && id === nextId);
      btn.classList?.toggle?.("is-selected", active);
      if (active) { btn.setAttribute("aria-current", "true"); hit = btn; } else btn.removeAttribute?.("aria-current");
    });
    return hit;
  }
  const buildDrawerOpts = (msg, messages, idx, triggerEl) => ({
    msg, messages, index: idx, selectedId: noteId(msg, idx), hostEl: ns.hostEl, shellEl: ns.shellEl, mainEl: ns.mainEl, triggerEl,
    onSelect: (_m, nextId) => selectNoteInPlace(nextId), onMarkStatus: (targetMsg, targetSt) => markNoteStatus(targetMsg, targetSt),
    onCopy: (txt, lbl) => copyString(txt, lbl), formatRoute, fmtTs, isUnreadNote, isGeminiRequest, buildCopyPayload,
  });
  const selectAndOpenNote = (msg, mid, idx, triggerEl) => V9.RelayDrawer?.open?.(buildDrawerOpts(msg, ns.visibleMessages, idx, selectNoteInPlace(mid) || triggerEl));

  function buildNotesList(messages) {
    ns.rowById.clear();
    const list = el("div", { class: "v9-ws-notes-list", role: "list", "aria-label": "Relay inbox" });
    messages.forEach((msg, idx) => {
      const mid = noteId(msg, idx), selected = Boolean(ns.selectedId && mid === ns.selectedId), unread = isUnreadNote(msg), tsStr = fmtTs(msg.created_ts || msg.created_at, msg.age || "");
      const unreadEl = unread ? el("span", "v9-ws-notes-unread", null, [el("span", { class: "v9-ws-notes-unread-dot", "aria-hidden": "true" }), el("span", "sr-only", "Unread")]) : null;
      const badgeNodes = [];
      if (msg.kind) badgeNodes.push(el("span", { class: "v9-ws-notes-badge", "data-kind": msg.kind }, msg.kind));
      if (isGeminiRequest(msg) && badgeNodes.length < 2) badgeNodes.push(el("span", { class: "v9-ws-notes-badge", "data-tone": "gemini" }, "@gemini"));
      else if (msg.is_stale && badgeNodes.length < 2) badgeNodes.push(el("span", { class: "v9-ws-notes-badge", "data-tone": "warn" }, "Stale"));
      const rowAttrs = { type: "button", class: selected ? "v9-ws-notes-row is-selected" : "v9-ws-notes-row", "data-note-id": mid, "data-unread": unread ? "true" : "false" };
      if (selected) rowAttrs["aria-current"] = "true";
      const rowBtn = el("button", rowAttrs, null, [
        el("div", "v9-ws-notes-row-top", null, [el("div", "v9-ws-notes-row-main", null, [unreadEl, el("span", "v9-ws-notes-summary", msg.summary || msg.header || mid)]), tsStr ? el("span", "v9-ws-notes-age", tsStr) : null]),
        el("div", "v9-ws-notes-row-meta", null, [badgeNodes.length ? el("div", "v9-ws-notes-badges", null, badgeNodes) : null, el("span", "v9-ws-notes-route", formatRoute(msg))]),
      ]);
      rowBtn.addEventListener("click", () => selectAndOpenNote(msg, mid, idx, rowBtn));
      rowBtn.addEventListener("keydown", (ev) => { if (ev && (ev.key === "Enter" || ev.key === " ")) { ev.preventDefault(); selectAndOpenNote(msg, mid, idx, rowBtn); } });
      ns.rowById.set(mid, rowBtn);
      list.appendChild(rowBtn);
    });
    return list;
  }

  function syncScopeState(opts) {
    const o = opts && typeof opts === "object" ? opts : {}, solo = String(V9.state?.soloProject || "").trim();
    if (o.scope) ns.scope = o.scope;
    ns.projectId = solo; ns.projectIds = solo ? [solo] : []; ns.lastSolo = solo;
  }

  function renderEmptyState(isError, errMsg) {
    const btn = el("button", { type: "button", class: "v9-nav-btn v9-btn-primary" }, isError ? "Retry" : "Reset filters");
    btn.addEventListener("click", () => { if (!isError) { ns.scope = "all"; ns.unreadOnly = false; ns.showHistory = false; } loadAndRender(ns.hostEl); });
    return el("section", { class: "va-empty-state", "data-kind": isError ? "stale" : "filtered" }, null, [
      el("h3", "va-empty-title", isError ? "Relays unavailable" : "No matching relays"),
      el("p", "va-empty-copy", isError ? (errMsg || "Could not load workspace relays.") : "Adjust scope, project, or history filters to view relays."),
      el("div", "va-empty-actions", null, [btn]),
    ]);
  }

  function ensureRelaysShell(host) {
    if (ns.shellEl && ns.mainEl && ns.shellEl.parentNode === host && ns.mainEl.parentNode === ns.shellEl) { clearNode(ns.mainEl); return { shell: ns.shellEl, main: ns.mainEl }; }
    clearNode(host); ns.shellEl = el("div", "v9-ws-relays-shell"); ns.mainEl = el("div", "v9-ws-relays-main");
    ns.shellEl.appendChild(ns.mainEl); host.appendChild(ns.shellEl); return { shell: ns.shellEl, main: ns.mainEl };
  }

  function reconcileSelection(messages) {
    const list = Array.isArray(messages) ? messages : [];
    let idx = ns.selectedId ? list.findIndex((m, i) => noteId(m, i) === ns.selectedId) : -1;
    if (idx < 0 && ns.pendingAdvanceIdx >= 0) {
      idx = list.length > 0 ? Math.min(ns.pendingAdvanceIdx, list.length - 1) : -1;
      ns.selectedId = idx >= 0 ? noteId(list[idx], idx) : "";
    } else if (idx < 0 && ns.selectedId) ns.selectedId = "";
    ns.pendingAdvanceIdx = -1;
    V9.WorkspacesState?.setNotesSelectedId?.(ns.selectedId);
    return idx;
  }

  function render(containerEl, data) {
    const host = containerEl || ns.hostEl || getDefaultHost();
    if (!host || typeof host.appendChild !== "function" || typeof document.createElement !== "function") return;
    ns.hostEl = host;
    const bundle = data && typeof data === "object" ? data : (ns.bundle || { ok: true, project_statuses: [], messages: [], counts: {} });
    if (bundle.locked === true) { renderLockedPreview(host, bundle.counts); return; }
    ns.bundle = bundle;
    if (V9.state) V9.state.notesData = bundle;
    syncScopeState();
    const groups = collectBundleGroups(bundle), rawSc = String(ns.scope || "all").trim().toLowerCase();
    const sc = ["all", "group", "directed", "gemini"].includes(rawSc) ? rawSc : (normGroupTag(rawSc) || "all");
    ns.scope = (["all", "group", "directed", "gemini"].includes(sc) || groups.some((g) => g.tag === sc)) ? sc : "all";
    const isScoped = Boolean(ns.projectId);
    const projChips = collectProjectChips(bundle), scopeInfo = resolveActiveScope(projChips, bundle), activeProjIds = scopeInfo.ids;
    const messages = filterNotesLocally(bundle.messages, { scope: ns.scope, project_id: activeProjIds, unread_only: ns.unreadOnly, include_superseded: ns.showHistory });
    ns.visibleMessages = messages;
    const selectedIdx = reconcileSelection(messages);
    const signals = countSignals(bundle, V9.state && V9.state.wsTree), unreadCount = messages.filter(isUnreadNote).length;
    const rawStatuses = Array.isArray(bundle.project_statuses) ? bundle.project_statuses : [], activeSet = new Set(normalizeProjectIds(activeProjIds));
    const statuses = isScoped ? rawStatuses.filter((s) => s && [s.project_id, s.slug, s.project_name].some((v) => activeSet.has(String(v || "").trim().toLowerCase()))) : rawStatuses;
    const { shell, main } = ensureRelaysShell(host);
    main.appendChild(buildToolbar(bundle, unreadCount, messages.length, isScoped ? scopeInfo.label : ""));
    if (statuses.length) main.appendChild(buildStatusStrip(statuses));
    if (host.id === "v9WsNotesPanel") main.appendChild(buildHandoffStrip(bundle, activeProjIds));
    if (messages.length) main.appendChild(buildNotesList(messages));
    else { ns.rowById.clear(); main.appendChild(renderEmptyState(false, "")); }
    if (V9.RelayDrawer?.isOpen?.()) {
      if (selectedIdx >= 0) V9.RelayDrawer.sync(buildDrawerOpts(messages[selectedIdx], messages, selectedIdx, ns.rowById.get(ns.selectedId) || null));
      else V9.RelayDrawer.close({ restoreFocus: false });
    }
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
      if (host) { V9.RelayDrawer?.close?.({ restoreFocus: false }); ns.shellEl = null; ns.mainEl = null; ns.rowById.clear(); clearNode(host); host.appendChild(renderEmptyState(true, err && err.message)); }
      return null;
    }
  }
  const refresh = () => loadAndRender(ns.hostEl), setSubView = (sub) => V9.Workspace?.setSubView?.(sub);
  function reset() {
    ns.reqSeq += 1; ns.scope = "all"; ns.projectId = ""; ns.projectIds = []; ns.unreadOnly = false; ns.showHistory = false;
    ns.selectedId = ""; ns.visibleMessages = []; ns.rowById.clear(); ns.pendingAdvanceIdx = -1; ns.shellEl = null; ns.mainEl = null; ns.bundle = null; ns.lastSolo = "";
    V9.RelayDrawer?.reset?.();
    clearNode(ns.hostEl || getDefaultHost());
  }
  V9.WorkspaceNotes = { loadAndRender, render, refresh, setSubView, reset, renderLockedPreview, filterNotesLocally, countSignals, collectProjectChips, normGroupTag, msgGroupTags, collectBundleGroups, formatRoute };
})();
