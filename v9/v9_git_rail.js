/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 -- Right-Edge Git Rail, 140ms Hover/Tap Slide-Out Drawer, Time Buckets & Branch Legend */
((global) => {
  "use strict";
  const root = global && global.window ? global.window : global;
  const V9 = (root.AgyV9 = root.AgyV9 || root.V9 || {});
  if (!root.V9) root.V9 = V9;

  const SVG_NS = "http://www.w3.org/2000/svg";
  const LANE_LIGHT = ["#2563EB", "#0D9488", "#6D28D9", "#0284C7", "#059669", "#B45309"];
  const LANE_DARK = ["#60A5FA", "#2DD4BF", "#A78BFA", "#38BDF8", "#34D399", "#FBBF24"];
  const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  const BOT_RE = /(?:^|\/)(?:dependabot|renovate|bot)\//i;
  const CORE_RE = /^(?:main|master|develop|HEAD)$/i;
  const BUCKETS = [["today", "Today"], ["yesterday", "Yesterday"], ["last_week", "Last Week"], ["last_month", "Last Month"], ["older", "Older"]];
  const DOM_REFS = ["keydownHandler", "docClickHandler", "resizeHandler", "insideClickEv", "railHost", "drawerHost", "mobileTriggerHost", "railPanelEl", "railHeaderBtnEl", "railCountEl", "mobileBtnEl", "scrimEl", "drawerEl", "pinBtnEl", "closeBtnEl", "countPillEl", "legendWrapEl", "listWrapEl", "searchInputEl", "branchSelectEl", "lastTriggerEl", "rowById"];
  const rs = {
    open: false, pinned: false, openSource: "", legendExpanded: false, hoverOpenTimer: 0, hoverCloseTimer: 0, lastTouchAt: 0, openedAt: 0,
    model: null, allRows: [], lanes: [], rawEdges: [], repoId: "", selectedId: "", selectedTarget: "",
    branchRef: "all", ownerMode: "all", statusFilter: "all", searchQuery: "", commitLimit: 15, filterMatches: null, dirtyLocalFilter: false, opts: {},
  };
  DOM_REFS.forEach((k) => { rs[k] = null; });

  const isDark = () => String((typeof document !== "undefined" && document.documentElement?.getAttribute("data-theme")) || V9.state?.theme || "").startsWith("dark");
  const laneColor = (idx) => typeof V9.GitGraph?.getLaneColor === "function" ? V9.GitGraph.getLaneColor(idx) : (isDark() ? LANE_DARK : LANE_LIGHT)[Math.abs(Math.trunc(Number(idx) || 0)) % 6];
  function isElVisible(el) {
    if (!el || el.isConnected === false) return false;
    if (typeof getComputedStyle !== "function") return true;
    for (let c = el; c && c.nodeType === 1; c = c.parentElement) { const s = getComputedStyle(c); if (s && (s.display === "none" || s.visibility === "hidden")) return false; }
    return true;
  }
  function parseTsMs(ts) {
    if (typeof V9.GitGraph?.parseTimestampMs === "function") return V9.GitGraph.parseTimestampMs(ts);
    if (ts == null || ts === "") return 0;
    if (typeof ts === "number") return Number.isFinite(ts) && ts > 0 ? (ts < 1e11 ? ts * 1000 : ts) : 0;
    if (ts instanceof Date) return Number.isFinite(ts.getTime()) ? ts.getTime() : 0;
    const s = String(ts).trim(), n = /^\d+(?:\.\d+)?$/.test(s) ? Number(s) : NaN, ms = Number.isFinite(n) && n > 0 ? (n < 1e11 ? n * 1000 : n) : Date.parse(s);
    return Number.isFinite(ms) ? ms : 0;
  }
  function relAge(ts) {
    if (typeof V9.GitGraph?.formatRelativeAge === "function") return V9.GitGraph.formatRelativeAge(ts);
    const ms = parseTsMs(ts); if (!ms) return "";
    const s = Math.floor((Date.now() - ms) / 1000);
    if (s > -60 && s < 60) return "just now";
    if (s >= 60 && s < 3600) return `${Math.floor(s / 60)}m ago`;
    if (s >= 3600 && s < 86400) return `${Math.floor(s / 3600)}h ago`;
    if (s >= 86400 && s < 604800) return `${Math.floor(s / 86400)}d ago`;
    const d = new Date(ms); return `${MONTHS[d.getMonth()]} ${d.getDate()}`;
  }
  function authorInitials(name) {
    if (typeof V9.GitGraph?.initialsFromName === "function") return V9.GitGraph.initialsFromName(name);
    const p = String(name || "").trim().split(/[\s._-]+/).filter(Boolean);
    return p.length ? `${p[0][0] || ""}${p.length > 1 ? p[p.length - 1][0] : (p[0][1] || "")}`.toUpperCase() : "??";
  }
  function domEl(ns, tag, attrs, text) {
    const el = ns ? document.createElementNS(ns, tag) : document.createElement(tag);
    if (attrs) Object.keys(attrs).forEach((k) => { if (attrs[k] != null && (!ns || attrs[k] !== "")) el.setAttribute(k, String(attrs[k])); });
    if (text != null) el.textContent = String(text);
    return el;
  }
  const svgEl = (tag, attrs, text) => domEl(SVG_NS, tag, attrs, text);
  const htmlEl = (tag, cls, text, attrs) => domEl(null, tag, Object.assign(cls ? { class: cls } : {}, attrs || {}), text);
  function groupEntriesByTimeBucket(entries, nowMs) {
    const d = new Date(parseTsMs(nowMs) || Date.now()), y = d.getFullYear(), m = d.getMonth(), day = d.getDate();
    const t0 = new Date(y, m, day).getTime(), t1 = new Date(y, m, day - 1).getTime(), t7 = new Date(y, m, day - 7).getTime(), t30 = new Date(y, m, day - 30).getTime();
    const groups = BUCKETS.map(([key, label]) => ({ key, label, items: [] })), byKey = new Map(groups.map((g) => [g.key, g]));
    (Array.isArray(entries) ? entries : []).forEach((item) => {
      if (!item || typeof item !== "object") return;
      const isTip = Boolean(item.isWorkingTip ?? item.is_working_tip ?? item.raw?.is_working_tip);
      const ts = item.tsMs > 0 ? item.tsMs : parseTsMs(item.authored_at || item.timestamp || item.committed_at || item.created_at || item.raw?.authored_at || item.raw?.timestamp || "");
      byKey.get(!ts ? (isTip ? "today" : "older") : (ts >= t0 ? "today" : (ts >= t1 ? "yesterday" : (ts >= t7 ? "last_week" : (ts >= t30 ? "last_month" : "older"))))).items.push(item);
    });
    return groups.filter((g) => g.items.length > 0);
  }
  function isTargetMatch(tgt, br, wt) {
    if (!tgt) return false;
    const s = typeof tgt === "object" ? (tgt.ref || tgt.branch || tgt.name || tgt.worktree_id || "") : String(tgt);
    if (!s) return false;
    return s.startsWith("wt:") ? Boolean((wt && wt.worktree_id === s.slice(3)) || br.worktree_id === s.slice(3)) : (s === br.name || Boolean(br.ref && s === br.ref) || Boolean(br.remote_ref && s === br.remote_ref) || Boolean(wt && s === wt.worktree_id));
  }
  function partitionBranchesForLegend(model, opts) {
    const rawBr = Array.isArray(model?.branches) ? model.branches : [], wts = Array.isArray(model?.worktrees) ? model.worktrees : [];
    const tgt = opts?.selectedTarget || (opts?.branchRef && opts.branchRef !== "all" ? opts.branchRef : ""), seen = new Set(), items = [];
    const pushItem = (br) => {
      if (!br || !br.name) return;
      const k = String(br.ref || br.name); if (seen.has(k)) return; seen.add(k);
      const isRemote = Boolean(br.is_remote || br.kind === "remote" || /^(?:refs\/remotes\/|origin\/)/i.test(br.ref || br.name));
      const wt = (!isRemote && wts.find((w) => (br.worktree_id && w.worktree_id === br.worktree_id) || (w.branch && w.branch === br.name))) || null;
      items.push(Object.assign({}, br, { isRemote, worktree: wt, isWorktree: Boolean(br.is_worktree || br.worktree_id || wt), dirtyCount: Number(wt ? (wt.dirty_count ?? wt.uncommitted?.dirty_files_total ?? 0) : 0), ahead: Number(br.ahead ?? br.ahead_vs_base ?? br.ahead_vs_upstream ?? 0), behind: Number(br.behind ?? br.behind_vs_base ?? br.behind_vs_upstream ?? 0), selected: isTargetMatch(tgt, br, wt) }));
    };
    rawBr.forEach(pushItem);
    wts.forEach((w) => { if (w?.branch && !items.some((b) => b.name === w.branch || b.worktree_id === w.worktree_id)) pushItem({ name: w.branch, lane: 0, is_worktree: true, worktree_id: w.worktree_id, is_active: Boolean(w.is_main) }); });
    const primary = [], localExtra = [], collapsed = [], headBr = String(model?.head_branch || ""), baseBr = String(model?.base_branch || model?.default_branch || "");
    items.forEach((b) => {
      const isBot = BOT_RE.test(b.name) || BOT_RE.test(b.remote_ref || "") || BOT_RE.test(b.ref || "");
      const isCore = Boolean(b.is_base || b.is_release || b.is_active || b.is_head || b.is_default || b.isWorktree || CORE_RE.test(b.name) || (headBr && b.name === headBr) || (baseBr && b.name === baseBr));
      if (b.selected || (!isBot && isCore && (!b.isRemote || b.is_active || b.is_head))) primary.push(b);
      else if (!isBot && !b.isRemote) localExtra.push(b);
      else collapsed.push(b);
    });
    localExtra.forEach((b) => (primary.length < 4 ? primary : collapsed).push(b));
    return { primary, collapsed };
  }

  function cleanSubject(raw, waveLabel, handoffId) {
    let s = String(raw || "").replace(/\s+/g, " ").trim();
    if (!s) return "";
    const esc = (v) => v.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"), wm = s.match(/\b(Wave\s+[0-9A-Za-z._-]+)\b/i);
    const joinSep = (a, b) => (!b ? "" : (/[:\-—–|]/.test(a) ? a : b));
    [...new Set([waveLabel, handoffId, wm?.[1]].map((v) => String(v || "").trim()).filter(Boolean))].forEach((lbl) => {
      const e = esc(lbl), dup = new RegExp(`^\\[?${e}\\]?(\\s*[:\\-—–|]\\s*|\\s+)\\[?${e}\\]?(\\s*[:\\-—–|]\\s*|\\s+|$)`, "i");
      while (dup.test(s)) s = s.replace(dup, (_, a, b) => `${lbl}${joinSep(a, b)}`);
      const trail = s.replace(new RegExp(`(?:\\s*[\\[(]${e}[\\])]|\\s*[:—–\\-|]\\s*${e})\\s*$`, "i"), "").trim();
      if (trail && new RegExp(`(?:^|[^A-Za-z0-9])${e}(?:$|[^A-Za-z0-9])`, "i").test(trail)) s = trail;
    });
    return s;
  }

  function buildRailData(model) {
    const branches = Array.isArray(model?.branches) ? model.branches : [], worktrees = Array.isArray(model?.worktrees) ? model.worktrees : [];
    const rawCommits = Array.isArray(model?.commits) ? model.commits : [], rawTips = Array.isArray(model?.uncommitted_nodes) ? model.uncommitted_nodes : [];
    const wtDirty = new Map(), brLane = new Map(), laneMap = new Map();
    worktrees.forEach((w) => { if (w?.worktree_id) wtDirty.set(w.worktree_id, Number(w.dirty_count ?? w.uncommitted?.dirty_files_total ?? 0)); });
    branches.forEach((b) => { if (b?.name) brLane.set(b.name, Number(b.lane ?? 0)); });
    const ensureLane = (id, name) => { const lid = Number.isFinite(Number(id)) ? Math.max(0, Math.trunc(Number(id))) : 0; if (!laneMap.has(lid)) laneMap.set(lid, { id: lid, name: name || `lane-${lid}` }); };
    (Array.isArray(model?.lanes) ? model.lanes : []).forEach((l) => ensureLane(l?.id ?? l?.lane ?? 0, l?.name));
    branches.forEach((b) => ensureLane(b?.lane ?? 0, b?.name));
    const norm = (item, isTip, ord) => {
      const attr = item?.attribution && typeof item.attribution === "object" ? item.attribution : {};
      const id = String(isTip ? (item.node_id || item.sha || item.worktree_id || `tip_${ord}`) : (item.sha || item.id || `c_${ord}`));
      const branch = String(item.branch || item.branch_hint || ""), lane = Number.isFinite(Number(item.lane)) ? Math.max(0, Math.trunc(Number(item.lane))) : (brLane.get(branch) ?? 0);
      ensureLane(lane, branch);
      const authorName = String(item.author_name || item.author?.name || attr.author?.name || ""), sid = String(item.session_id || attr.conversation_id || "");
      const explicitInit = item.author_initials || item.author?.initials || attr.author?.initials || "", tsMs = parseTsMs(item.authored_at || item.timestamp || item.committed_at || item.created_at || "");
      const unk = !authorName || /^unknown$/i.test(authorName) || authorName === "Local Worktree", handoffId = String(item.handoff_id || attr.handoff_id || ""), waveLabel = String(item.wave_label || attr.wave_label || "");
      const rawSubj = isTip ? (attr.title || item.subject || String(item.message || "").split("\n")[0] || (branch ? `Working tip (${branch})` : "Working tip")) : (item.subject || String(item.message || "").split("\n")[0] || id.slice(0, 8));
      return { id, shortSha: String(item.short_sha || (isTip ? "working" : id.slice(0, 8))), isWorkingTip: Boolean(isTip), worktreeId: String(item.worktree_id || ""), lane, branch, parents: isTip && (!Array.isArray(item.parents) || !item.parents.length) ? (item.head_sha ? [String(item.head_sha)] : []) : (Array.isArray(item.parents) ? item.parents.map(String) : []), tier: Number(item.attribution_tier ?? attr.tier ?? 3), sessionId: sid, shortSession: String(attr.short_id || (sid ? sid.slice(0, 8) : "")), handoffId, waveLabel, authorName, authorInitials: String(explicitInit || (unk ? "" : authorInitials(authorName))), tag: String(item.tag || ""), subject: cleanSubject(rawSubj, waveLabel, handoffId), dirtyCount: Number(item.dirty_files_total ?? (isTip ? (wtDirty.get(item.worktree_id) ?? item.files_changed ?? 0) : 0)), tsMs, ageText: relAge(tsMs), ord, raw: item };
    };
    const seen = new Set(), seenWt = new Set(), rows = [];
    rawTips.forEach((t, i) => { const r = norm(t, true, i); seen.add(r.id.toLowerCase()); if (r.worktreeId) seenWt.add(r.worktreeId); rows.push(r); });
    rawCommits.forEach((c, i) => { const isTip = Boolean(c?.is_working_tip), r = norm(c, isTip, rawTips.length + i); if (!seen.has(r.id.toLowerCase()) && !(isTip && r.worktreeId && seenWt.has(r.worktreeId))) { seen.add(r.id.toLowerCase()); rows.push(r); } });
    rows.sort((a, b) => (a.isWorkingTip !== b.isWorkingTip ? (a.isWorkingTip ? -1 : 1) : ((b.tsMs - a.tsMs) || (a.ord - b.ord))));
    if (!laneMap.size) ensureLane(0, model?.default_branch || "main");
    return { rows, lanes: Array.from(laneMap.values()).sort((a, b) => a.id - b.id), rawEdges: Array.isArray(model?.edges) ? model.edges : [] };
  }
  function evaluateMatches(model, rows, explicit) {
    if (!rs.dirtyLocalFilter && explicit != null) {
      const s = new Set();
      if (typeof explicit === "function") rows.forEach((r) => { if (explicit(r.raw, r)) s.add(r.id); });
      else if (typeof explicit.get === "function" || typeof explicit.has === "function") rows.forEach((r) => { const fn = explicit.get || explicit.has; if (fn.call(explicit, r.id) || fn.call(explicit, r.shortSha)) s.add(r.id); });
      else if (Array.isArray(explicit)) { const l = new Set(explicit.map(String)); rows.forEach((r) => { if (l.has(r.id) || l.has(r.shortSha)) s.add(r.id); }); }
      else if (typeof explicit === "object") rows.forEach((r) => { if (explicit[r.id] || explicit[r.shortSha]) s.add(r.id); });
      return s;
    }
    const sets = [], fg = V9.GitData?.filterGraphModel;
    if (rs.branchRef !== "all" && fg) sets.push(new Set(fg(model, { branchRef: rs.branchRef, ownerMode: "all" }).matched_node_ids));
    if (rs.ownerMode !== "all" && fg) sets.push(new Set(fg(model, { branchRef: "all", ownerMode: rs.ownerMode }).matched_node_ids));
    if ((rs.statusFilter === "active" || rs.statusFilter.startsWith("session:")) && fg) sets.push(new Set(fg(model, { branchRef: "all", ownerMode: rs.statusFilter }).matched_node_ids));
    else if (rs.statusFilter === "dirty") sets.push(new Set(rows.filter((r) => r.isWorkingTip && r.dirtyCount > 0).map((r) => r.id)));
    const q = String(rs.searchQuery || "").trim().toLowerCase();
    if (q) sets.push(new Set(rows.filter((r) => [r.id, r.shortSha, r.subject, r.branch, r.authorName, r.handoffId, r.waveLabel, r.shortSession, r.raw?.message].filter(Boolean).join(" ").toLowerCase().includes(q)).map((r) => r.id)));
    return sets.length ? new Set(rows.filter((r) => sets.every((st) => st.has(r.id))).map((r) => r.id)) : null;
  }
  function paginateRows(rows, limitVal, selectedId, matchedSet) {
    const lim = limitVal === Infinity || limitVal === 0 ? Infinity : (Number.isFinite(Number(limitVal)) && Number(limitVal) > 0 ? Math.trunc(Number(limitVal)) : 15);
    if (rows.length <= lim) return { visible: rows, remaining: 0 };
    const picked = new Set(), add = (r) => { if (picked.size < lim) picked.add(r.id); };
    rows.forEach((r) => { if (r.isWorkingTip || (selectedId && (r.id === selectedId || r.shortSha === selectedId))) add(r); });
    if (matchedSet) rows.forEach((r) => { if (matchedSet.has(r.id)) add(r); });
    rows.forEach(add);
    const visible = rows.filter((r) => picked.has(r.id));
    return { visible, remaining: Math.max(0, rows.length - visible.length) };
  }
  function drawDotGlyph(g, row, cx, cy, sel) {
    const color = laneColor(row.lane);
    g.appendChild(svgEl("circle", { class: `v9-git-node-halo${sel ? " is-active" : ""}`, cx, cy, r: sel ? 9 : 6, stroke: sel ? color : "" }));
    if (row.isWorkingTip) {
      g.appendChild(svgEl("circle", { class: "v9-git-tip-ring", cx, cy, r: 8, stroke: color }));
      g.appendChild(svgEl("circle", { cx, cy, r: 4.5, fill: row.dirtyCount > 0 ? color : "var(--bg-surface, #FFFFFF)", stroke: color, "stroke-width": 1.8 }));
    } else g.appendChild(svgEl("circle", { cx, cy, r: row.tier === 1 ? 4.5 : (row.tier === 2 ? 4 : 3.5), fill: row.tier === 3 ? "var(--v9-sunset-muted, #64748B)" : color }));
  }
  function buildRailSvg(rows, lanes, buckets, selectedId, matchedSet, rawEdges) {
    const laneX = new Map(), n = Math.max(1, lanes.length), step = Math.max(6, Math.min(14, 48 / Math.max(1, n - 1)));
    lanes.forEach((l, i) => laneX.set(l.id, n === 1 ? 38 : Math.round(((76 - step * (n - 1)) / 2 + i * step) * 10) / 10));
    const divList = [], bounds = new Map(), exact = new Map(), shaList = []; let curY = 8;
    buckets.forEach((b) => { divList.push({ label: b.label, y: curY }); curY += 24; b.items.forEach((r) => { r.railY = curY + 13; curY += 26; }); });
    rows.forEach((r) => {
      const low = r.id.toLowerCase(); exact.set(low, r); if (!r.isWorkingTip && low.length >= 7) shaList.push([low, r]);
      const b = bounds.get(r.lane); if (b) { b.minY = Math.min(b.minY, r.railY); b.maxY = Math.max(b.maxY, r.railY); } else bounds.set(r.lane, { minY: r.railY, maxY: r.railY });
    });
    const findRow = (t) => { const k = String(t || "").trim().toLowerCase(); return !k ? null : (exact.get(k) || (k.length >= 7 ? (shaList.find(([s]) => s.startsWith(k) || k.startsWith(s))?.[1] || null) : null)); };
    const svgH = Math.max(120, curY + 8), svg = svgEl("svg", { class: "v9-git-rail-svg", width: 76, height: svgH, viewBox: `0 0 76 ${svgH}`, role: "group", "aria-label": "Git commit topology rail" });
    const divLayer = svgEl("g", { class: "v9-git-rail-dividers", "aria-hidden": "true" }), railLayer = svgEl("g", { class: "v9-git-rails", "aria-hidden": "true" }), edgeLayer = svgEl("g", { class: "v9-git-edges", "aria-hidden": "true" }), nodeLayer = svgEl("g", { class: "v9-git-nodes" }), seenE = new Set();
    divList.forEach((d) => divLayer.append(svgEl("line", { class: "v9-git-rail-divider-line", x1: 2, y1: d.y + 11, x2: 74, y2: d.y + 11 }), svgEl("rect", { class: "v9-git-rail-divider-bg", x: 3, y: d.y + 3, width: 70, height: 16, rx: 5 }), svgEl("text", { class: "v9-git-rail-divider-label", x: 38, y: d.y + 14, "text-anchor": "middle" }, d.label)));
    lanes.forEach((l) => { const b = bounds.get(l.id); if (b) railLayer.appendChild(svgEl("line", { class: "v9-git-rail", x1: laneX.get(l.id) ?? 38, y1: b.minY, x2: laneX.get(l.id) ?? 38, y2: b.maxY, stroke: laneColor(l.id) })); });
    const emitEdge = (f, t, kind, laneHint, isCont) => {
      const k = `${f.id}->${t.id}`; if (seenE.has(k)) return; seenE.add(k);
      const x1 = laneX.get(f.lane) ?? 38, x2 = laneX.get(t.lane) ?? x1, y1 = f.railY, y2 = t.railY, mid = (y1 + y2) / 2, dim = matchedSet && (!matchedSet.has(f.id) || !matchedSet.has(t.id));
      const attrs = { class: `v9-git-edge${kind === "uncommitted" ? " is-uncommitted" : ""}${isCont ? " is-continuity" : ""}${dim ? " is-dimmed" : ""}`, d: x1 === x2 ? `M ${x1} ${y1} L ${x2} ${y2}` : `M ${x1} ${y1} C ${x1} ${mid}, ${x2} ${mid}, ${x2} ${y2}`, stroke: laneColor(laneHint != null ? laneHint : (kind === "merge_parent" ? t.lane : f.lane)) };
      if (isCont) { attrs["stroke-dasharray"] = "3 2"; attrs["stroke-opacity"] = "0.72"; }
      edgeLayer.appendChild(svgEl("path", attrs));
    };
    rows.forEach((r) => r.parents.forEach((p, idx) => { const to = findRow(p); if (to) emitEdge(r, to, idx > 0 ? "merge_parent" : (r.isWorkingTip ? "uncommitted" : "parent"), null, false); }));
    rawEdges.forEach((e) => { const f = e?.from ? findRow(e.from) : null, t = e?.to ? findRow(e.to) : null; if (f && t) emitEdge(f, t, e.kind || "parent", e.lane, Boolean(e.is_continuity || e.kind === "continuity")); });
    rows.forEach((r) => {
      const x = laneX.get(r.lane) ?? 38, sel = Boolean(selectedId && (selectedId === r.id || selectedId === r.shortSha)), dim = Boolean(matchedSet && !matchedSet.has(r.id));
      const aria = [r.isWorkingTip ? "Working tip" : `Commit ${r.shortSha}`, r.branch ? `on ${r.branch}` : "", r.ageText, r.subject, r.waveLabel || r.handoffId, r.authorName ? `by ${r.authorName}` : ""].filter(Boolean).join(", ");
      const g = svgEl("g", { class: `v9-git-node${r.isWorkingTip ? " is-tip" : ""}${sel ? " is-selected" : ""}${dim ? " is-dimmed" : ""}`, tabindex: "0", role: "button", "data-node-id": r.id, "aria-pressed": String(sel), "aria-label": aria });
      g.appendChild(svgEl("circle", { class: "v9-git-rail-hit", cx: x, cy: r.railY, r: 11, fill: "transparent" }));
      drawDotGlyph(g, r, x, r.railY, sel); nodeLayer.appendChild(g);
    });
    svg.append(railLayer, edgeLayer, divLayer, nodeLayer);
    return svg;
  }
  function clearHoverTimers() { if (rs.hoverOpenTimer) { clearTimeout(rs.hoverOpenTimer); rs.hoverOpenTimer = 0; } if (rs.hoverCloseTimer) { clearTimeout(rs.hoverCloseTimer); rs.hoverCloseTimer = 0; } }
  function scheduleHoverClose() { clearHoverTimers(); if (rs.open && !rs.pinned && rs.openSource === "hover") rs.hoverCloseTimer = setTimeout(() => { rs.hoverCloseTimer = 0; if (rs.open && !rs.pinned && rs.openSource === "hover") triggerToggleOpen(false, "hover-leave"); }, 220); }
  function triggerToggleOpen(nextOpen, source, extraOpts) {
    clearHoverTimers(); const isOpen = Boolean(nextOpen), src = source || (isOpen ? "tap" : "close"), uOpts = { source: src, ...(extraOpts && typeof extraOpts === "object" ? extraOpts : {}) };
    if (!isOpen && rs.pinned && (src === "close" || src === "tap" || src === "mobile-btn" || src === "escape")) { rs.pinned = false; uOpts.pinned = false; }
    if (isOpen && src !== "hover") { const trig = extraOpts?.triggerEl || rs.lastTriggerEl; if (trig) uOpts.triggerEl = trig; }
    updateDrawerOpen(isOpen, uOpts); if (typeof rs.opts?.onToggleOpen === "function") rs.opts.onToggleOpen(isOpen, src);
  }
  function selectRowNode(row, triggerEl, fromDrawer) {
    if (!row) return;
    if (!fromDrawer && triggerEl) rs.lastTriggerEl = triggerEl; rs.selectedId = row.id;
    const syncHalo = (el, hit) => { const halo = el.querySelector(".v9-git-node-halo"); if (!halo) return; halo.classList.toggle("is-active", hit); halo.setAttribute("r", hit ? "9" : "6"); if (hit) halo.setAttribute("stroke", laneColor(row.lane)); else halo.removeAttribute("stroke"); };
    rs.railHost?.querySelectorAll?.(".v9-git-node").forEach((g) => { const hit = g.getAttribute("data-node-id") === row.id; g.classList.toggle("is-selected", hit); g.setAttribute("aria-pressed", String(hit)); syncHalo(g, hit); });
    rs.listWrapEl?.querySelectorAll?.(".v9-git-commit-row").forEach((b) => { const hit = b.getAttribute("data-node-id") === row.id; b.classList.toggle("is-selected", hit); b.setAttribute("aria-pressed", String(hit)); syncHalo(b, hit); });
    if (typeof rs.opts?.onSelectNode === "function") rs.opts.onSelectNode(row.raw, row);
    if (fromDrawer && !rs.pinned) triggerToggleOpen(false, "select"); else if (!fromDrawer && !rs.open) triggerToggleOpen(true, "tap");
  }

  function bindRailEvents(panel, headerBtn) {
    const findRow = (el) => rs.rowById?.get(el?.getAttribute?.("data-node-id") || "") || null;
    panel.addEventListener("pointerenter", (ev) => { clearHoverTimers(); if (ev.pointerType === "mouse" && (root.innerWidth || 1024) >= 768 && !rs.open) rs.hoverOpenTimer = setTimeout(() => { rs.hoverOpenTimer = 0; if (!rs.open) triggerToggleOpen(true, "hover"); }, 140); });
    panel.addEventListener("pointerleave", (ev) => {
      clearHoverTimers(); if ((ev.pointerType && ev.pointerType !== "mouse") || !rs.open || rs.pinned || rs.openSource !== "hover") return;
      if (ev.relatedTarget && (rs.drawerEl?.contains?.(ev.relatedTarget) || rs.railHost?.contains?.(ev.relatedTarget))) return;
      const pr = typeof panel.getBoundingClientRect === "function" ? panel.getBoundingClientRect() : null;
      if (pr && pr.width > 0 && typeof ev.clientX === "number" && typeof ev.clientY === "number" && ev.clientX >= pr.left && ev.clientX <= pr.right && ev.clientY >= pr.top && ev.clientY <= pr.bottom) return;
      scheduleHoverClose();
    });
    panel.addEventListener("pointerup", (ev) => { if (ev.pointerType && ev.pointerType !== "mouse" && !ev.target?.closest?.(".v9-git-node, .v9-git-rail-header-btn")) { rs.lastTouchAt = Date.now(); rs.lastTriggerEl = headerBtn; triggerToggleOpen(true, "tap"); } });
    headerBtn.addEventListener("click", (ev) => { ev.stopPropagation(); if (Date.now() - rs.lastTouchAt < 250 && rs.open) return; rs.lastTriggerEl = headerBtn; triggerToggleOpen(!(rs.open && rs.openSource !== "hover"), "tap"); });
    panel.addEventListener("click", (ev) => {
      if (ev) rs.insideClickEv = ev;
      if (Date.now() - rs.lastTouchAt < 250 && rs.open) return;
      const nodeEl = ev.target?.closest?.(".v9-git-node");
      if (nodeEl) { ev.stopPropagation(); selectRowNode(findRow(nodeEl), nodeEl, false); return; }
      rs.lastTriggerEl = headerBtn; triggerToggleOpen(true, "tap");
    });
    panel.addEventListener("keydown", (ev) => {
      const nodeEl = ev.target?.closest?.(".v9-git-node"); if (!nodeEl) return;
      if (ev.key === "Enter" || ev.key === " ") { ev.preventDefault(); selectRowNode(findRow(nodeEl), nodeEl, false); return; }
      const svgEl = panel.querySelector?.(".v9-git-rail-svg") || panel;
      const nodes = Array.from(svgEl.querySelectorAll(".v9-git-node")), idx = nodes.indexOf(nodeEl);
      const next = ev.key === "ArrowDown" ? Math.min(nodes.length - 1, idx + 1) : (ev.key === "ArrowUp" ? Math.max(0, idx - 1) : (ev.key === "Home" ? 0 : (ev.key === "End" ? nodes.length - 1 : -1)));
      if (idx >= 0 && next >= 0 && next !== idx) { ev.preventDefault(); nodes[next].focus(); }
    });
  }

  function renderMobileTrigger(host, model, rows, selectedId, isOpen) {
    host.replaceChildren();
    const bar = htmlEl("div", "v9-git-mobile-triggerbar"), active = rows.find((r) => r.id === selectedId || r.shortSha === selectedId) || rows[0] || null;
    const br = active?.branch || model?.head_branch || model?.default_branch || "main";
    const sha = active?.isWorkingTip ? (active.dirtyCount > 0 ? `${active.dirtyCount} uncommitted` : "working") : (active?.shortSha || String(model?.head_sha || "").slice(0, 7) || "HEAD");
    const btn = htmlEl("button", "v9-git-mobile-timeline-btn", null, { type: "button", "aria-expanded": String(isOpen), "aria-label": `Timeline on ${br}` });
    btn.append(htmlEl("span", "v9-git-mobile-trigger-title", "Timeline"), htmlEl("span", "v9-git-pill is-branch", br), htmlEl("span", `v9-git-pill${active?.isWorkingTip && active.dirtyCount > 0 ? " is-dirty" : ""}`, sha), htmlEl("span", "v9-git-mobile-trigger-count", `${rows.length}`));
    btn.addEventListener("click", () => { rs.lastTriggerEl = btn; triggerToggleOpen(!rs.open, "mobile-btn"); });
    bar.appendChild(btn); host.appendChild(bar); rs.mobileBtnEl = btn;
  }
  function buildDrawerHeader(visibleCount, totalCount, isPinned, opts) {
    const head = htmlEl("div", "v9-git-drawer-head"), left = htmlEl("div", "v9-git-drawer-title-wrap"), right = htmlEl("div", "v9-git-drawer-actions");
    const countPill = htmlEl("span", "v9-git-pill v9-git-drawer-count", visibleCount !== totalCount ? `${visibleCount} / ${totalCount}` : `${totalCount}`);
    left.append(htmlEl("h2", "v9-git-drawer-title", "Timeline"), countPill);
    if (opts?.repoSelectorEl?.nodeType === 1) left.appendChild(opts.repoSelectorEl);
    const pinBtn = htmlEl("button", "v9-git-drawer-pin", isPinned ? "Pinned" : "Pin", { type: "button", "aria-pressed": String(isPinned) });
    pinBtn.addEventListener("click", () => { const next = !rs.pinned; rs.pinned = next; updateDrawerOpen(rs.open || next, { pinned: next, source: next ? "pin" : "unpin" }); if (typeof rs.opts?.onTogglePin === "function") rs.opts.onTogglePin(next); });
    const closeBtn = htmlEl("button", "v9-git-drawer-close", null, { type: "button", "aria-label": "Close Timeline" });
    const xSvg = svgEl("svg", { width: 12, height: 12, viewBox: "0 0 12 12", "aria-hidden": "true" });
    xSvg.append(svgEl("line", { x1: 2, y1: 2, x2: 10, y2: 10, stroke: "currentColor", "stroke-width": 1.6, "stroke-linecap": "round" }), svgEl("line", { x1: 10, y1: 2, x2: 2, y2: 10, stroke: "currentColor", "stroke-width": 1.6, "stroke-linecap": "round" }));
    closeBtn.append(xSvg, htmlEl("span", "v9-git-drawer-close-lbl", "Close"));
    closeBtn.addEventListener("click", () => triggerToggleOpen(false, "close"));
    right.append(pinBtn, closeBtn); head.append(left, right);
    rs.countPillEl = countPill; rs.pinBtnEl = pinBtn; rs.closeBtnEl = closeBtn; return head;
  }
  function makeSelect(options, val, ariaLabel, onChange) {
    const sel = htmlEl("select", "v9-git-select", null, { "aria-label": ariaLabel });
    options.forEach(([v, lbl]) => { const o = htmlEl("option", null, lbl, { value: v }); if (v === val) o.selected = true; sel.appendChild(o); });
    sel.value = val; sel.addEventListener("change", () => onChange(sel.value)); return sel;
  }
  function emitFilter(kind, value) { rs.dirtyLocalFilter = true; updateFilterResults(); if (typeof rs.opts?.onSelectFilter === "function") rs.opts.onSelectFilter({ kind, value, branchRef: rs.branchRef, ownerMode: rs.ownerMode, statusFilter: rs.statusFilter, searchQuery: rs.searchQuery }); }
  function buildDrawerFilters(model) {
    const row = htmlEl("div", "v9-git-drawer-filters");
    const brOpts = [["all", "All Branches"], ...(model?.branches || []).map((b) => [b.ref || b.name, b.tag ? `${b.name} (${b.tag})` : b.name]), ...(model?.worktrees || []).map((w) => [`wt:${w.worktree_id}`, `worktree: ${w.branch || w.label || w.worktree_id}`])];
    const auOpts = [["all", "All Authors"], ...(model?.collaborators || []).map((c) => [`author:${c.initials || c.name}`, `${c.name} (${c.initials})`])];
    const stOpts = [["all", "All Status"], ["active", "Active Only"], ["dirty", "Uncommitted / Working"], ...(model?.sessions || []).map((s) => [`session:${s.conversation_id}`, `Session ${s.short_id || s.conversation_id.slice(0, 8)}`])];
    const brSel = makeSelect(brOpts, rs.branchRef, "Branch or worktree", (v) => { rs.branchRef = v || "all"; rs.selectedTarget = rs.branchRef === "all" ? "" : rs.branchRef; emitFilter("branchRef", rs.branchRef); });
    const auSel = makeSelect(auOpts, rs.ownerMode.startsWith("author:") ? rs.ownerMode : "all", "Author filter", (v) => { rs.ownerMode = v || "all"; emitFilter("ownerMode", rs.ownerMode); });
    const stSel = makeSelect(stOpts, rs.statusFilter, "Status filter", (v) => { rs.statusFilter = v || "all"; emitFilter("statusFilter", rs.statusFilter); });
    const search = htmlEl("input", "v9-git-search v9-git-drawer-search", null, { type: "search", placeholder: "Search...", "aria-label": "Search commits", value: rs.searchQuery || "" });
    search.value = rs.searchQuery || ""; search.addEventListener("input", () => { rs.searchQuery = search.value; emitFilter("searchQuery", rs.searchQuery); });
    const resetBtn = htmlEl("button", "v9-git-reset-btn", "Reset", { type: "button", title: "Reset filters" });
    resetBtn.addEventListener("click", () => {
      Object.assign(rs, { branchRef: "all", ownerMode: "all", statusFilter: "all", searchQuery: "", selectedTarget: "", commitLimit: 15, dirtyLocalFilter: true });
      brSel.value = "all"; auSel.value = "all"; stSel.value = "all"; search.value = "";
      updateFilterResults(); if (typeof rs.opts?.onResetFilters === "function") rs.opts.onResetFilters();
    });
    row.append(brSel, auSel, stSel, search, resetBtn); rs.branchSelectEl = brSel; rs.searchInputEl = search; return row;
  }
  function makeLaneChip(b, extraCls) {
    const btn = htmlEl("button", `v9-git-lane-chip${b.selected ? " is-selected" : ""}${extraCls ? ` ${extraCls}` : ""}`, null, { type: "button", "data-lane": String(Math.abs(Math.trunc(Number(b.lane || 0))) % 6), "aria-pressed": String(Boolean(b.selected)) });
    btn.append(htmlEl("span", "v9-git-lane-dot"), htmlEl("span", "v9-git-lane-name", b.name));
    if (b.ahead > 0 || b.behind > 0) btn.appendChild(htmlEl("span", "v9-git-ab-pill", `+${b.ahead}/-${b.behind}`));
    else if (b.tag) btn.appendChild(htmlEl("span", "v9-git-ab-pill", b.tag));
    if (b.isWorktree) btn.appendChild(htmlEl("span", "v9-git-wt-tag", "worktree"));
    if (b.dirtyCount > 0) btn.appendChild(htmlEl("span", "v9-git-dirty-dot"));
    btn.addEventListener("click", () => {
      const next = b.ref || b.name || (b.worktree ? `wt:${b.worktree.worktree_id}` : "all"), toggled = rs.branchRef === next ? "all" : next;
      rs.branchRef = toggled; rs.selectedTarget = toggled === "all" ? "" : toggled; rs.dirtyLocalFilter = true;
      if (rs.branchSelectEl) rs.branchSelectEl.value = toggled;
      updateFilterResults(); if (typeof rs.opts?.onSelectBranch === "function") rs.opts.onSelectBranch({ branch: b, worktree: b.worktree || null, lane: { id: b.lane, name: b.name } });
    });
    return btn;
  }
  function renderDrawerLegend(wrap, model) {
    wrap.replaceChildren();
    const { primary, collapsed } = partitionBranchesForLegend(model, { selectedTarget: rs.selectedTarget, branchRef: rs.branchRef });
    primary.forEach((b) => wrap.appendChild(makeLaneChip(b, "")));
    if (collapsed.length) {
      const moreBtn = htmlEl("button", "v9-git-legend-more", rs.legendExpanded ? "Less" : `+${collapsed.length}`, { type: "button", "aria-expanded": String(rs.legendExpanded), "aria-label": `${rs.legendExpanded ? "Hide" : "Show"} ${collapsed.length} extra branches` });
      moreBtn.addEventListener("click", () => { rs.legendExpanded = !rs.legendExpanded; renderDrawerLegend(wrap, model); });
      wrap.appendChild(moreBtn);
      if (rs.legendExpanded) collapsed.forEach((b) => wrap.appendChild(makeLaneChip(b, "is-collapsed-item")));
    }
  }
  function buildCommitRowButton(row, idx, bounds, laneX, trackW) {
    const col = htmlEl("span", "v9-git-commit-track", null, { "aria-hidden": "true" }), topSvg = svgEl("svg", { class: "v9-git-row-track-svg", width: trackW, height: 28, viewBox: `0 0 ${trackW} 28` }), extSvg = svgEl("svg", { class: "v9-git-row-track-ext", width: trackW, viewBox: `0 0 ${trackW} 10`, preserveAspectRatio: "none" });
    laneX.forEach((x, lid) => {
      const b = bounds.get(lid); if (!b) return;
      const stroke = laneColor(lid), hasTop = idx > b.first, hasBot = idx < b.last;
      if (hasTop || hasBot) topSvg.appendChild(svgEl("line", { class: "v9-git-rail", x1: x, y1: hasTop ? 0 : 14, x2: x, y2: hasBot ? 28 : 14, stroke }));
      if (hasBot) extSvg.appendChild(svgEl("line", { class: "v9-git-rail", x1: x, y1: 0, x2: x, y2: 10, stroke }));
    });
    const sel = Boolean(rs.selectedId && (rs.selectedId === row.id || rs.selectedId === row.shortSha));
    drawDotGlyph(topSvg, row, laneX.get(row.lane) ?? (trackW / 2), 14, sel); col.append(topSvg, extSvg);
    const btn = htmlEl("button", `v9-git-commit-row${row.isWorkingTip ? " is-tip" : ""}${sel ? " is-selected" : ""}`, null, { type: "button", "data-node-id": row.id, "aria-pressed": String(sel) });
    const body = htmlEl("span", "v9-git-commit-body"), meta = htmlEl("span", "v9-git-commit-meta"), sep = () => (typeof document !== "undefined" && typeof document.createTextNode === "function" ? document.createTextNode(" \u00b7 ") : htmlEl("span", "v9-git-commit-meta-sep", " \u00b7 ", { "aria-hidden": "true" }));
    const unkAuthor = !row.authorName || /^unknown$/i.test(row.authorName) || row.authorName === "Local Worktree", metaItems = [row.isWorkingTip ? "working" : row.shortSha, row.shortSession, row.ageText, !unkAuthor ? row.authorName : row.authorInitials].filter(Boolean);
    metaItems.forEach((txt, i) => { if (i > 0) meta.appendChild(sep()); meta.appendChild(htmlEl("span", "v9-git-commit-meta-text", txt)); });
    if (row.isWorkingTip && row.dirtyCount > 0) { if (metaItems.length) meta.appendChild(sep()); meta.appendChild(htmlEl("span", "v9-git-commit-dirty", `${row.dirtyCount} uncommitted`)); }
    body.append(htmlEl("span", "v9-git-commit-subj", cleanSubject(row.subject, row.waveLabel, row.handoffId)), meta);
    btn.append(col, body); btn.addEventListener("click", () => selectRowNode(row, btn, true)); return btn;
  }
  function renderDrawerList(wrap, rows, totalCount, remainingCount, lanes) {
    wrap.replaceChildren();
    if (!rows.length) { wrap.appendChild(htmlEl("div", "v9-git-graph-empty", totalCount ? "No commits match the active filters." : "No commits or active worktrees available.")); return; }
    const buckets = groupEntriesByTimeBucket(rows), ordered = buckets.flatMap((b) => b.items), nLanes = Math.max(1, lanes.length);
    const dx = nLanes > 4 ? 8 : 11, pad = 9, trackW = Math.min(64, pad * 2 + Math.max(0, nLanes - 1) * dx), laneX = new Map(), bounds = new Map(), idxMap = new Map(ordered.map((r, i) => [r.id, i]));
    lanes.forEach((l, i) => laneX.set(l.id, nLanes === 1 ? trackW / 2 : pad + i * dx));
    ordered.forEach((r, idx) => { const b = bounds.get(r.lane); if (b) b.last = idx; else bounds.set(r.lane, { first: idx, last: idx }); });
    buckets.forEach((bucket) => {
      const grp = htmlEl("div", "v9-git-time-group"), div = htmlEl("div", "v9-git-time-divider", null, { "data-bucket": bucket.key });
      div.append(htmlEl("span", "v9-git-time-label", bucket.label), htmlEl("span", "v9-git-time-count", String(bucket.items.length)));
      grp.appendChild(div); bucket.items.forEach((r) => grp.appendChild(buildCommitRowButton(r, idxMap.get(r.id) ?? 0, bounds, laneX, trackW))); wrap.appendChild(grp);
    });
    if (Boolean(rs.opts?.hasMore || remainingCount > 0)) {
      const footer = htmlEl("div", "v9-git-graph-footer"), moreBtn = htmlEl("button", "v9-git-more-btn", remainingCount > 0 ? `Show older commits (${remainingCount} more)` : "Show older commits", { type: "button" });
      moreBtn.addEventListener("click", () => { const cur = Number.isFinite(Number(rs.commitLimit)) && Number(rs.commitLimit) > 0 ? Math.trunc(Number(rs.commitLimit)) : 15; const next = cur + 15; rs.commitLimit = next; updateFilterResults(); if (typeof rs.opts?.onShowOlderCommits === "function") rs.opts.onShowOlderCommits({ commitLimit: next, remainingCount }); });
      footer.appendChild(moreBtn); wrap.appendChild(footer);
    }
  }
  function syncLayoutGeometry() {
    if (typeof document === "undefined") return;
    const shell = (rs.drawerHost || rs.railHost)?.closest?.(".v9-git-scoped-shell") || document.querySelector?.(".v9-git-scoped-shell");
    if (!shell || typeof shell.style?.setProperty !== "function") return;
    const rectOf = (el) => (el && typeof el.getBoundingClientRect === "function" ? el.getBoundingClientRect() : null);
    const row2 = document.getElementById?.("v9Row2Bar"), r2 = row2 && isElVisible(row2) ? rectOf(row2) : null, tb = rectOf(document.getElementById?.("v9Topbar"));
    const hdrRect = r2 && r2.height > 0 ? r2 : (tb && tb.height > 0 ? tb : null), stickyTop = hdrRect ? Math.max(0, Math.round(hdrRect.bottom)) : 0;
    if (hdrRect) shell.style.setProperty("--v9-git-sticky-top", `${stickyTop}px`);
    const dcw = document.documentElement?.clientWidth || 0, bcw = document.body?.clientWidth || 0;
    const sr = rectOf(shell), cw = (dcw > 0 && bcw > 0) ? Math.min(dcw, bcw) : (bcw || dcw || root.innerWidth || 0);
    if (sr && sr.width > 0 && cw > 0) shell.style.setProperty("--v9-git-drawer-right", `${Math.max(0, Math.round(cw - sr.right))}px`);
    const workarea = shell.querySelector?.(".v9-git-workarea"), wr = rectOf(workarea), vh = root.innerHeight || 0;
    if ((root.innerWidth || 0) >= 768 && wr && wr.height > 0 && vh > 0 && typeof workarea.style?.setProperty === "function") {
      const docTop = Math.max(stickyTop, Math.round(wr.top + (root.scrollY || root.pageYOffset || 0)));
      workarea.style.setProperty("--v9-git-workarea-h", `${Math.max(320, Math.round(vh - docTop - 1))}px`);
    } else if ((root.innerWidth || 0) < 768 && typeof workarea?.style?.removeProperty === "function") workarea.style.removeProperty("--v9-git-workarea-h");
  }
  function updateFilterResults() {
    if (!rs.model) return;
    const matchedSet = evaluateMatches(rs.model, rs.allRows, rs.filterMatches), { visible, remaining } = paginateRows(rs.allRows, rs.commitLimit, rs.selectedId, matchedSet);
    const drawerRows = matchedSet ? visible.filter((r) => matchedSet.has(r.id)) : visible, filtered = Boolean(matchedSet && drawerRows.length !== rs.allRows.length);
    if (rs.countPillEl) rs.countPillEl.textContent = drawerRows.length !== rs.allRows.length ? `${drawerRows.length} / ${rs.allRows.length}` : `${rs.allRows.length}`;
    if (rs.railCountEl) rs.railCountEl.textContent = filtered ? `${drawerRows.length}/${rs.allRows.length}` : String(rs.allRows.length);
    if (rs.legendWrapEl) renderDrawerLegend(rs.legendWrapEl, rs.model);
    if (rs.listWrapEl) renderDrawerList(rs.listWrapEl, drawerRows, rs.allRows.length, remaining, rs.lanes);
    if (rs.railPanelEl) {
      const nextSvg = buildRailSvg(drawerRows, rs.lanes, groupEntriesByTimeBucket(drawerRows), rs.selectedId, matchedSet, rs.rawEdges);
      const oldSvg = rs.railPanelEl.querySelector?.(".v9-git-rail-svg");
      if (oldSvg) {
        if (typeof oldSvg.replaceWith === "function") oldSvg.replaceWith(nextSvg);
        else { rs.railPanelEl.removeChild(oldSvg); rs.railPanelEl.appendChild(nextSvg); }
      } else rs.railPanelEl.appendChild(nextSvg);
    } else rs.railHost?.querySelectorAll?.(".v9-git-node").forEach((g) => g.classList.toggle("is-dimmed", Boolean(matchedSet && !matchedSet.has(g.getAttribute("data-node-id") || ""))));
  }
  function updateDrawerOpen(openOrHost, opts) {
    const isEl = Boolean(openOrHost && typeof openOrHost === "object" && openOrHost.nodeType === 1), o = opts && typeof opts === "object" ? opts : {}, hostEl = isEl ? openOrHost : o.drawerHost;
    if (o.triggerEl) rs.lastTriggerEl = o.triggerEl; if (o.pinned !== undefined) rs.pinned = Boolean(o.pinned);
    const wasOpen = rs.open; rs.open = isEl ? Boolean(o.open) : Boolean(openOrHost);
    if (o.pinned === undefined && !rs.open && rs.pinned && (o.source === "close" || o.source === "tap" || o.source === "mobile-btn" || o.source === "escape")) rs.pinned = false;
    if (rs.open && !wasOpen) rs.openedAt = Date.now(); if (o.source !== undefined) rs.openSource = String(o.source || "");
    const findEl = (sel, cached) => (isEl ? (hostEl.classList?.contains?.(sel.slice(1)) ? hostEl : hostEl.querySelector?.(sel)) : cached) || hostEl?.querySelector?.(sel) || cached || (typeof document !== "undefined" ? document.querySelector(sel) : null);
    const drawerEl = findEl(".v9-git-drawer", rs.drawerEl), scrimEl = findEl(".v9-git-drawer-scrim", rs.scrimEl);
    const act = typeof document !== "undefined" ? document.activeElement : null, shellEl = (drawerEl || hostEl || rs.railHost)?.closest?.(".v9-git-scoped-shell") || null;
    if (drawerEl) { drawerEl.setAttribute("data-open", String(rs.open)); drawerEl.setAttribute("data-pinned", String(rs.pinned)); }
    if (shellEl) { shellEl.setAttribute("data-rail-open", String(Boolean(rs.open))); shellEl.setAttribute("data-drawer-pinned", String(Boolean(rs.pinned))); }
    if (rs.open) {
      if (drawerEl) { drawerEl.setAttribute("aria-hidden", "false"); drawerEl.inert = false; drawerEl.removeAttribute("inert"); }
      if (o.triggerEl && typeof rs.closeBtnEl?.focus === "function") rs.closeBtnEl.focus(); else if (rs.openSource === "hover" && act && rs.railPanelEl?.contains?.(act)) act?.blur?.();
    } else {
      if ((act && drawerEl && drawerEl.contains(act)) || ((o.source === "escape" || o.source === "close" || o.source === "scrim" || o.source === "tap" || o.source === "mobile-btn" || o.source === "select") && (!act || act === document.body || act.isConnected === false))) {
        const extTrig = rs.lastTriggerEl && (!drawerEl || !drawerEl.contains(rs.lastTriggerEl)) && isElVisible(rs.lastTriggerEl) ? rs.lastTriggerEl : null;
        const rawFb = typeof document !== "undefined" ? (typeof document.querySelectorAll === "function" ? Array.from(document.querySelectorAll("#v9GitView [data-git-toggle-timeline], [data-git-toggle-timeline]")).find(isElVisible) : document.querySelector?.("#v9GitView [data-git-toggle-timeline], [data-git-toggle-timeline]")) : null;
        const fallbackTrig = rawFb && isElVisible(rawFb) ? rawFb : null;
        const target = o.restoreFocus !== false ? (extTrig || (isElVisible(rs.railHeaderBtnEl) ? rs.railHeaderBtnEl : (isElVisible(rs.mobileBtnEl) ? rs.mobileBtnEl : fallbackTrig))) : null;
        if (typeof target?.focus === "function") target.focus(); else act?.blur?.();
      }
      if (drawerEl) { drawerEl.setAttribute("aria-hidden", "true"); drawerEl.inert = true; drawerEl.setAttribute("inert", ""); }
    }
    if (scrimEl) { const actScrim = rs.open && !rs.pinned; scrimEl.setAttribute("data-active", String(actScrim)); scrimEl.setAttribute("aria-hidden", String(!actScrim)); }
    if (rs.railHeaderBtnEl) rs.railHeaderBtnEl.setAttribute("aria-expanded", String(rs.open)); if (rs.mobileBtnEl) rs.mobileBtnEl.setAttribute("aria-expanded", String(rs.open));
    const pinEl = (isEl ? drawerEl?.querySelector?.(".v9-git-drawer-pin") : rs.pinBtnEl) || rs.pinBtnEl || drawerEl?.querySelector?.(".v9-git-drawer-pin");
    if (pinEl) { pinEl.setAttribute("aria-pressed", String(rs.pinned)); pinEl.textContent = rs.pinned ? "Pinned" : "Pin"; }
    syncLayoutGeometry();
  }
  function destroy() {
    clearHoverTimers();
    if (typeof document !== "undefined") {
      if (rs.keydownHandler) document.removeEventListener("keydown", rs.keydownHandler);
      if (rs.docClickHandler) document.removeEventListener("click", rs.docClickHandler);
    }
    if (rs.resizeHandler && typeof root?.removeEventListener === "function") root.removeEventListener("resize", rs.resizeHandler);
    DOM_REFS.forEach((k) => { rs[k] = null; });
  }
  function renderRailAndDrawer(hosts, opts) {
    const h = hosts && typeof hosts === "object" ? hosts : {}, o = opts && typeof opts === "object" ? opts : {};
    const prevHover = rs.open && rs.openSource === "hover", prevLeg = rs.legendExpanded && rs.repoId === String(o.model?.repo_id || ""), prevTrig = o.triggerEl || rs.lastTriggerEl || null;
    destroy();
    const { rows, lanes, rawEdges } = buildRailData(o.model || {}), bRef = String(o.branchRef || "all");
    const sTgt = String(o.selectedTarget ?? (bRef.startsWith("wt:") ? bRef.slice(3) : (bRef === "all" ? "" : bRef)));
    Object.assign(rs, {
      railHost: h.railHost || null, drawerHost: h.drawerHost || null, mobileTriggerHost: h.mobileTriggerHost || null, lastTriggerEl: prevTrig,
      model: o.model || {}, allRows: rows, lanes, rawEdges, rowById: new Map(rows.map((r) => [r.id, r])), repoId: String(o.model?.repo_id || ""),
      selectedId: String(o.selectedId || ""), selectedTarget: sTgt, branchRef: bRef, ownerMode: String(o.ownerMode || "all"),
      statusFilter: String(o.statusFilter || "all"), searchQuery: String(o.searchQuery || ""), commitLimit: o.commitLimit ?? 15,
      filterMatches: o.filterMatches ?? null, dirtyLocalFilter: false, pinned: Boolean(o.pinned), open: Boolean(o.open ?? o.pinned),
      openedAt: Boolean(o.open ?? o.pinned) ? Date.now() : 0, legendExpanded: prevLeg, openSource: o.openSource || (Boolean(o.open) && prevHover ? "hover" : ""), opts: o,
    });
    const matchedSet = evaluateMatches(rs.model, rows, rs.filterMatches), { visible, remaining } = paginateRows(rows, rs.commitLimit, rs.selectedId, matchedSet);
    const drawerRows = matchedSet ? visible.filter((r) => matchedSet.has(r.id)) : visible;
    if (rs.mobileTriggerHost) renderMobileTrigger(rs.mobileTriggerHost, rs.model, rows, rs.selectedId, rs.open);
    if (rs.railHost) {
      rs.railHost.replaceChildren();
      const panel = htmlEl("div", "v9-git-rail-panel"), hdrBtn = htmlEl("button", "v9-git-rail-header-btn", null, { type: "button", "aria-expanded": String(rs.open), "aria-label": `Toggle Timeline drawer (${rows.length} commits)` });
      const railRows = matchedSet ? drawerRows : visible, railFiltered = Boolean(matchedSet && drawerRows.length !== rows.length), railCountTxt = railFiltered ? `${drawerRows.length}/${rows.length}` : String(rows.length);
      const railCount = htmlEl("span", "v9-git-rail-count", railCountTxt); hdrBtn.append(htmlEl("span", "v9-git-rail-header-lbl", "Timeline"), railCount);
      const svg = buildRailSvg(railRows, lanes, groupEntriesByTimeBucket(railRows), rs.selectedId, matchedSet, rawEdges);
      bindRailEvents(panel, hdrBtn); panel.append(hdrBtn, svg); rs.railHost.appendChild(panel); rs.railPanelEl = panel; rs.railHeaderBtnEl = hdrBtn; rs.railCountEl = railCount;
    }
    if (rs.drawerHost) {
      rs.drawerHost.replaceChildren();
      const scrim = htmlEl("div", "v9-git-drawer-scrim", null, { "data-active": String(rs.open && !rs.pinned), "aria-hidden": String(!(rs.open && !rs.pinned)) });
      scrim.addEventListener("click", () => { if (rs.open && !rs.pinned) triggerToggleOpen(false, "scrim"); });
      const aside = htmlEl("aside", "v9-git-drawer", null, { "aria-label": "Git Timeline" });
      aside.addEventListener("pointerenter", () => clearHoverTimers()); aside.addEventListener("click", (ev) => { if (ev) rs.insideClickEv = ev; });
      aside.addEventListener("pointerleave", (ev) => { if ((!ev.pointerType || ev.pointerType === "mouse") && rs.open && !rs.pinned && rs.openSource === "hover") scheduleHoverClose(); });
      const legendWrap = htmlEl("div", "v9-git-drawer-legend"), listWrap = htmlEl("div", "v9-git-drawer-timeline");
      aside.append(buildDrawerHeader(drawerRows.length, rows.length, rs.pinned, o), buildDrawerFilters(rs.model), legendWrap, listWrap);
      rs.drawerHost.append(scrim, aside); rs.scrimEl = scrim; rs.drawerEl = aside; rs.legendWrapEl = legendWrap; rs.listWrapEl = listWrap;
      renderDrawerLegend(legendWrap, rs.model); renderDrawerList(listWrap, drawerRows, rows.length, remaining, lanes);
      updateDrawerOpen(rs.open, { pinned: rs.pinned, source: rs.openSource, restoreFocus: false });
    }
    const isHostHidden = () => Boolean((rs.drawerHost || rs.railHost)?.closest?.('.hidden, [hidden], [aria-hidden="true"], [inert]'));
    if (typeof document !== "undefined") {
      rs.keydownHandler = (ev) => { if (isHostHidden()) return; if (ev.key === "Escape" && rs.open && !rs.pinned) { ev.preventDefault(); triggerToggleOpen(false, "escape"); } };
      rs.docClickHandler = (ev) => {
        const wasInsideEv = Boolean(ev && ev === rs.insideClickEv); rs.insideClickEv = null;
        if (isHostHidden() || !rs.open || rs.pinned || (root.innerWidth || 1024) < 860 || Date.now() - (rs.openedAt || 0) <= 80 || wasInsideEv) return;
        if (typeof ev?.composedPath === "function" && ev.composedPath().some((n) => n?.matches?.(".v9-git-drawer, .v9-git-rail-panel, [data-git-toggle-timeline]"))) return;
        const t = ev?.target, el = t && t.nodeType === 1 ? t : t?.parentElement;
        if (!el?.closest?.(".v9-git-drawer, .v9-git-rail-panel, [data-git-toggle-timeline]")) triggerToggleOpen(false, "outside"); };
      document.addEventListener("keydown", rs.keydownHandler); document.addEventListener("click", rs.docClickHandler); }
    if (typeof root?.addEventListener === "function") { rs.resizeHandler = () => { if (!isHostHidden()) syncLayoutGeometry(); }; root.addEventListener("resize", rs.resizeHandler); }
    syncLayoutGeometry(); return { railEl: rs.railPanelEl, drawerEl: rs.drawerEl, rows: drawerRows, totalCount: rows.length, remainingCount: remaining };
  }

  V9.GitRail = { renderRailAndDrawer, updateDrawerOpen, syncLayoutGeometry, groupEntriesByTimeBucket, partitionBranchesForLegend, destroy };
})(typeof globalThis !== "undefined" ? globalThis : (typeof window !== "undefined" ? window : {}));
