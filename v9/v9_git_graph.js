/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 -- Accessible SVG Git Wave Subway Graph & Interactive Lane Headers */
((global) => {
  "use strict";
  const root = global && global.window ? global.window : global;
  const V9 = (root.AgyV9 = root.AgyV9 || root.V9 || {});
  if (!root.V9) root.V9 = V9;

  const SVG_NS = "http://www.w3.org/2000/svg";
  const LANE_FALLBACK_LIGHT = ["#2563EB", "#0D9488", "#6D28D9", "#0284C7", "#059669", "#B45309"];
  const LANE_FALLBACK_DARK = ["#60A5FA", "#2DD4BF", "#A78BFA", "#38BDF8", "#34D399", "#FBBF24"];
  const LANE_SERIES_IDX = [0, 1, 2, 4, 5, 3];
  const PAD_X = 20, LANE_STEP = 24, TOP_PAD = 14, ROW_H = 48;

  const isDarkMode = () => String(
    (typeof document !== "undefined" && document.documentElement?.getAttribute("data-theme")) || V9.state?.theme || ""
  ).startsWith("dark");

  function getLaneColor(laneIndex) {
    const num = Number(laneIndex);
    const slot = Number.isFinite(num) ? Math.abs(Math.trunc(num)) % 6 : 0;
    const fb = (isDarkMode() ? LANE_FALLBACK_DARK : LANE_FALLBACK_LIGHT)[slot];
    if (typeof V9.cssVar === "function") {
      const resolved = V9.cssVar(`--v9-lane-${slot}`, "");
      if (resolved) return resolved;
      if (slot === 5) return V9.cssVar("--v9-chart-4", fb);
    }
    return typeof V9.getSeriesColor === "function" && slot < 5 ? V9.getSeriesColor(LANE_SERIES_IDX[slot]) : fb;
  }

  function svgEl(tag, attrs, text) {
    const el = document.createElementNS(SVG_NS, tag);
    if (attrs) Object.keys(attrs).forEach((k) => { if (attrs[k] != null && attrs[k] !== "") el.setAttribute(k, String(attrs[k])); });
    if (text != null) el.textContent = String(text);
    return el;
  }

  function htmlEl(tag, cls, text) {
    const el = document.createElement(tag);
    if (cls) el.className = cls;
    if (text != null) el.textContent = String(text);
    return el;
  }

  const truncText = (str, maxChars) => {
    const s = String(str || "").trim();
    return !s || maxChars <= 3 || s.length <= maxChars ? s : `${s.slice(0, maxChars - 3).trimEnd()}...`;
  };

  const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

  function parseTimestampMs(ts) {
    if (ts == null || ts === "") return 0;
    if (typeof ts === "number") return Number.isFinite(ts) && ts > 0 ? (ts < 1e11 ? ts * 1000 : ts) : 0;
    if (ts instanceof Date) return Number.isFinite(ts.getTime()) ? ts.getTime() : 0;
    const s = String(ts).trim();
    if (!s) return 0;
    if (/^\d+(?:\.\d+)?$/.test(s)) { const n = Number(s); return Number.isFinite(n) && n > 0 ? (n < 1e11 ? n * 1000 : n) : 0; }
    const ms = Date.parse(s);
    return Number.isFinite(ms) ? ms : 0;
  }

  function formatRelativeAge(ts) {
    const ms = parseTimestampMs(ts);
    if (!ms) return "";
    const s = Math.floor((Date.now() - ms) / 1000);
    if (s > -60 && s < 60) return "just now";
    if (s >= 60 && s < 3600) return `${Math.floor(s / 60)}m ago`;
    if (s >= 3600 && s < 86400) return `${Math.floor(s / 3600)}h ago`;
    if (s >= 86400 && s < 604800) return `${Math.floor(s / 86400)}d ago`;
    const d = new Date(ms);
    return `${MONTHS[d.getMonth()]} ${d.getDate()}`;
  }

  function initialsFromName(name) {
    const parts = String(name || "").trim().split(/[\s._-]+/).filter(Boolean);
    if (!parts.length) return "??";
    return `${parts[0][0] || ""}${parts.length > 1 ? parts[parts.length - 1][0] : (parts[0][1] || "")}`.toUpperCase();
  }

  function tagFromRefs(refs) {
    if (!Array.isArray(refs)) return "";
    const hit = refs.find((r) => String(r || "").trim().startsWith("tag:"));
    return hit ? String(hit).trim().slice(4).trim() : "";
  }

  function resolveBranchForRow(c, branchLanes) {
    if (c.branch) return String(c.branch);
    if (c.branch_hint) return String(c.branch_hint);
    if (Array.isArray(c.refs)) {
      for (let i = 0; i < c.refs.length; i += 1) {
        const clean = String(c.refs[i] || "").split("->").pop().replace(/^tag:/, "").trim();
        if (clean && branchLanes.has(clean)) return clean;
      }
    }
    return "";
  }

  function buildLaneMap(rawModel, branches, rawCommits, rawTips) {
    const byId = new Map();
    const ensure = (id, name, label, role) => {
      const lid = Number.isFinite(Number(id)) ? Math.max(0, Math.trunc(Number(id))) : 0;
      if (!byId.has(lid)) byId.set(lid, { id: lid, name: name || `lane-${lid}`, label: label || name || `lane-${lid}`, role: role || "" });
    };
    (Array.isArray(rawModel?.lanes) ? rawModel.lanes : []).forEach((l) => ensure(l?.id ?? l?.lane ?? 0, l?.name, l?.label, l?.role));
    branches.forEach((b) => ensure(b?.lane ?? 0, b?.name, b?.label || b?.name, b?.kind));
    rawCommits.forEach((c) => ensure(c?.lane ?? 0, c?.branch || c?.branch_hint, "", ""));
    rawTips.forEach((t) => ensure(t?.lane ?? 0, t?.branch || t?.label, "", "worktree"));
    if (!byId.size) ensure(0, rawModel?.default_branch || "main", rawModel?.default_branch || "main", "base");
    const lanes = Array.from(byId.values()).sort((a, b) => a.id - b.id);
    const laneXMap = new Map();
    lanes.forEach((l, idx) => laneXMap.set(l.id, PAD_X + idx * LANE_STEP));
    return { lanes, laneXMap, railsEndX: PAD_X + Math.max(1, lanes.length) * LANE_STEP + 14 };
  }

  function normalizeRow(item, isTip, ord, wtDirtyById, branchLanes) {
    const attr = item?.attribution && typeof item.attribution === "object" ? item.attribution : {};
    const id = String(isTip ? (item.node_id || item.sha || item.worktree_id || `tip_${ord}`) : (item.sha || item.id || `c_${ord}`));
    const branch = resolveBranchForRow(item, branchLanes);
    const sessionId = String(item.session_id || attr.conversation_id || "");
    const authorName = String(item.author_name || item.author?.name || attr.author?.name || "");
    const unknownAuthor = !authorName || /^unknown$/i.test(authorName) || authorName === "Local Worktree";
    const explicitInit = item.author_initials || item.author?.initials || attr.author?.initials || "";
    const dirtyCount = Number(item.dirty_files_total ?? (isTip ? (wtDirtyById.get(item.worktree_id) ?? item.files_changed ?? 0) : 0));
    const subjectRaw = isTip
      ? (attr.title || item.subject || (item.message ? String(item.message).split("\n")[0] : "") || (branch ? `Working tip (${branch})` : "Working tip"))
      : (item.subject || (item.message ? String(item.message).split("\n")[0] : "") || id.slice(0, 8));
    const parents = isTip && (!Array.isArray(item.parents) || !item.parents.length)
      ? (item.head_sha ? [String(item.head_sha)] : [])
      : (Array.isArray(item.parents) ? item.parents.map(String) : []);
    const tsMs = parseTimestampMs(item.authored_at || item.timestamp || item.committed_at || item.created_at || "");
    return {
      id, shortSha: String(item.short_sha || (isTip ? "working" : id.slice(0, 8))), isWorkingTip: Boolean(isTip),
      worktreeId: String(item.worktree_id || ""), lane: Number.isFinite(Number(item.lane)) ? Math.max(0, Math.trunc(Number(item.lane))) : 0,
      branch, parents, tier: Number(item.attribution_tier ?? attr.tier ?? 3), sessionId,
      shortSession: String(attr.short_id || (sessionId ? sessionId.slice(0, 8) : "")),
      handoffId: String(item.handoff_id || attr.handoff_id || ""), waveLabel: String(item.wave_label || attr.wave_label || ""),
      authorName, authorInitials: String(explicitInit || (unknownAuthor ? "" : initialsFromName(authorName))),
      subject: String(subjectRaw), tag: String(item.tag || tagFromRefs(item.refs)), dirtyCount,
      status: String(item.status || attr.status || (isTip ? "IDLE" : "")),
      tsMs, ageText: formatRelativeAge(tsMs), ord, raw: item,
    };
  }

  function buildLayoutModel(rawModel, hostWidth) {
    const branches = Array.isArray(rawModel?.branches) ? rawModel.branches : [];
    const worktrees = Array.isArray(rawModel?.worktrees) ? rawModel.worktrees : [];
    const rawCommits = Array.isArray(rawModel?.commits) ? rawModel.commits : [];
    const rawTips = Array.isArray(rawModel?.uncommitted_nodes) ? rawModel.uncommitted_nodes : [];
    const wtDirtyById = new Map(), branchLanes = new Map();
    worktrees.forEach((w) => { if (w?.worktree_id) wtDirtyById.set(w.worktree_id, Number(w.dirty_count ?? w.uncommitted?.dirty_files_total ?? 0)); });
    branches.forEach((b) => { if (b?.name) branchLanes.set(b.name, Number(b.lane ?? 0)); });
    const { lanes, laneXMap, railsEndX } = buildLaneMap(rawModel, branches, rawCommits, rawTips);
    const mainBr = branches.find((b) => /^(main|master)$/i.test(String(b?.name || "")))
      || branches.find((b) => b?.is_default || b?.is_base || b?.name === rawModel?.default_branch || b?.name === rawModel?.base_branch) || null;
    const mainLane = mainBr ? Math.max(0, Math.trunc(Number(mainBr.lane ?? 0))) : (laneXMap.has(0) ? 0 : (lanes[0]?.id ?? 0));
    const mainBranch = String(mainBr?.name || rawModel?.default_branch || "main");
    const seen = new Set(), seenTipWts = new Set(), rows = [];
    rawTips.forEach((t, i) => {
      const r = normalizeRow(t, true, i, wtDirtyById, branchLanes);
      seen.add(r.id.toLowerCase());
      if (r.worktreeId) seenTipWts.add(r.worktreeId);
      rows.push(r);
    });
    rawCommits.forEach((c, i) => {
      const isTip = Boolean(c?.is_working_tip), r = normalizeRow(c, isTip, rawTips.length + i, wtDirtyById, branchLanes);
      if (seen.has(r.id.toLowerCase()) || (isTip && r.worktreeId && seenTipWts.has(r.worktreeId))) return;
      seen.add(r.id.toLowerCase());
      rows.push(r);
    });
    rows.sort((a, b) => (a.isWorkingTip !== b.isWorkingTip ? (a.isWorkingTip ? -1 : 1) : ((b.tsMs - a.tsMs) || (a.ord - b.ord))));
    const minMsgW = hostWidth < 520 ? 150 : 185;
    const svgW = hostWidth >= 260 ? Math.max(hostWidth, railsEndX + minMsgW) : Math.max(640, railsEndX + 240);
    const svgH = TOP_PAD + Math.max(1, rows.length) * ROW_H + 12;
    rows.forEach((r, idx) => { r.y = TOP_PAD + idx * ROW_H + ROW_H / 2; });
    return { lanes, branches, worktrees, laneXMap, railsEndX, mainLane, mainBranch, rows, allRows: rows, svgW, svgH, rawEdges: Array.isArray(rawModel?.edges) ? rawModel.edges : [] };
  }

  function resolveShaMap(rows) {
    const exact = new Map(), list = [];
    rows.forEach((r) => { const low = r.id.toLowerCase(); exact.set(low, r); if (!r.isWorkingTip && low.length >= 7) list.push([low, r]); });
    return (target) => {
      const key = String(target || "").trim().toLowerCase();
      if (!key) return null;
      if (exact.has(key)) return exact.get(key);
      const match = key.length >= 7 ? list.find(([sha]) => sha.startsWith(key) || key.startsWith(sha)) : null;
      return match ? match[1] : null;
    };
  }

  function evaluateFilter(rows, filterMatches) {
    if (filterMatches == null) return { matchedSet: null, matchedCount: rows.length };
    const matchedSet = new Set();
    if (typeof filterMatches === "function") rows.forEach((r) => { if (filterMatches(r.raw, r)) matchedSet.add(r.id); });
    else if (typeof filterMatches.get === "function") rows.forEach((r) => { if (filterMatches.get(r.id) || filterMatches.get(r.shortSha)) matchedSet.add(r.id); });
    else if (typeof filterMatches.has === "function") rows.forEach((r) => { if (filterMatches.has(r.id) || filterMatches.has(r.shortSha)) matchedSet.add(r.id); });
    else if (Array.isArray(filterMatches)) {
      const s = new Set(filterMatches.map(String));
      rows.forEach((r) => { if (s.has(r.id) || s.has(r.shortSha)) matchedSet.add(r.id); });
    } else if (typeof filterMatches === "object") {
      rows.forEach((r) => { if (filterMatches[r.id] || filterMatches[r.shortSha]) matchedSet.add(r.id); });
    }
    return { matchedSet, matchedCount: matchedSet.size };
  }

  function pickLaneBranch(lane, branches) {
    const matches = (branches || []).filter((b) => Number(b?.lane ?? 0) === Number(lane.id));
    if (!matches.length) return { name: lane.label || lane.name, lane: lane.id };
    return matches.find((b) => (b.kind !== "remote" && !b.is_remote) && (b.is_active || b.is_head))
      || matches.find((b) => b.kind !== "remote" && !b.is_remote) || matches[0];
  }

  function isTargetSelected(selectedTarget, branch, wt) {
    if (!selectedTarget) return false;
    const tgt = typeof selectedTarget === "object" ? (selectedTarget.ref || selectedTarget.branch || selectedTarget.name || selectedTarget.worktree_id || "") : String(selectedTarget);
    return Boolean(tgt) && (tgt === branch.name || Boolean(branch.ref && tgt === branch.ref) || Boolean(wt && tgt === wt.worktree_id));
  }

  function renderLaneHeaders(wrap, lanes, branches, worktrees, selectedTarget, onSelectBranch) {
    if (!wrap) return;
    wrap.replaceChildren();
    const wtList = Array.isArray(worktrees) ? worktrees : [];
    (Array.isArray(lanes) ? lanes : []).forEach((lane) => {
      const br = pickLaneBranch(lane, branches);
      const isRemote = Boolean(br.is_remote || br.kind === "remote");
      const wt = (!isRemote && wtList.find((w) => (br.worktree_id && w.worktree_id === br.worktree_id) || (w.branch && w.branch === br.name))) || null;
      const ahead = Number(br.ahead ?? br.ahead_vs_base ?? br.ahead_vs_upstream ?? 0);
      const behind = Number(br.behind ?? br.behind_vs_base ?? br.behind_vs_upstream ?? 0);
      const dirty = Number(wt ? (wt.dirty_count ?? wt.uncommitted?.dirty_files_total ?? 0) : 0);
      const selected = isTargetSelected(selectedTarget, br, wt);
      const btn = htmlEl("button", `v9-git-lane-pill${selected ? " is-selected" : ""}`);
      btn.type = "button";
      btn.setAttribute("data-lane", String(Math.abs(Math.trunc(Number(lane.id || 0))) % 6));
      btn.setAttribute("aria-pressed", selected ? "true" : "false");
      btn.setAttribute("aria-label", `${br.name}${ahead || behind ? `, +${ahead}/-${behind}` : ""}${wt ? `, worktree ${wt.label || wt.worktree_id}` : ""}${dirty > 0 ? `, ${dirty} uncommitted` : ""}`);
      btn.append(htmlEl("span", "v9-git-lane-dot"), htmlEl("span", "v9-git-lane-name", br.name));
      if (ahead > 0 || behind > 0) btn.appendChild(htmlEl("span", "v9-git-ab-pill", `+${ahead}/-${behind}`));
      else if (br.tag) btn.appendChild(htmlEl("span", "v9-git-ab-pill", br.tag));
      if (wt) btn.appendChild(htmlEl("span", "v9-git-wt-tag", wt.is_main || wt.is_primary ? "main worktree" : "worktree"));
      if (dirty > 0) {
        const dot = htmlEl("span", "v9-git-dirty-dot");
        dot.setAttribute("title", `${dirty} uncommitted changes`);
        btn.appendChild(dot);
      }
      if (typeof onSelectBranch === "function") btn.addEventListener("click", () => onSelectBranch({ lane, branch: br, worktree: wt }));
      wrap.appendChild(btn);
    });
  }

  function drawSvgPill(parent, x, y, text, extraCls) {
    const label = String(text || "").trim();
    if (!label) return x;
    const w = Math.max(24, Math.ceil(label.length * 6.7 + 12));
    const g = svgEl("g", { class: `v9-git-svg-pill${extraCls ? ` ${extraCls}` : ""}` });
    g.appendChild(svgEl("rect", { class: "v9-git-svg-pill-bg", x, y: y - 9, width: w, height: 18, rx: 9 }));
    g.appendChild(svgEl("text", { class: "v9-git-svg-pill-txt", x: x + w / 2, y: y + 3.5, "text-anchor": "middle" }, label));
    parent.appendChild(g);
    return x + w + 6;
  }

  function drawNodeGlyph(g, row, x, y, color) {
    if (row.isWorkingTip) {
      g.appendChild(svgEl("circle", { class: "v9-git-tip-ring", cx: x, cy: y, r: 10, stroke: color }));
      g.appendChild(svgEl("circle", { class: "v9-git-node-halo", cx: x, cy: y, r: 6.5 }));
      g.appendChild(svgEl("circle", { cx: x, cy: y, r: 5, fill: row.dirtyCount > 0 ? color : "var(--bg-surface, #FFFFFF)", stroke: color, "stroke-width": 2 }));
      return;
    }
    if (row.tier === 1) {
      g.appendChild(svgEl("circle", { class: "v9-git-node-halo", cx: x, cy: y, r: 7 }));
      g.appendChild(svgEl("circle", { cx: x, cy: y, r: 5.5, fill: color }));
    } else if (row.tier === 2) {
      g.appendChild(svgEl("circle", { class: "v9-git-node-halo", cx: x, cy: y, r: 8 }));
      g.appendChild(svgEl("circle", { cx: x, cy: y, r: 6.8, fill: "none", stroke: color, "stroke-width": 1.8 }));
      g.appendChild(svgEl("circle", { cx: x, cy: y, r: 3.4, fill: color }));
    } else {
      g.appendChild(svgEl("circle", { class: "v9-git-node-halo", cx: x, cy: y, r: 6 }));
      g.appendChild(svgEl("circle", { cx: x, cy: y, r: 4.5, fill: "var(--v9-sunset-muted, #64748B)" }));
    }
  }

  function buildNodeAriaLabel(row) {
    const parts = [row.isWorkingTip ? "Working tip" : `Commit ${row.shortSha}`];
    if (row.branch) parts.push(`on ${row.branch}`);
    if (row.ageText) parts.push(row.ageText);
    parts.push(row.subject, row.isWorkingTip ? (row.dirtyCount > 0 ? `${row.dirtyCount} uncommitted files` : "clean") : (row.shortSession ? `session ${row.shortSession}` : "unlinked commit"));
    if (row.isWorkingTip && row.shortSession) parts.push(`session ${row.shortSession}`);
    if (row.waveLabel || row.handoffId) parts.push(row.waveLabel || row.handoffId);
    if (row.authorName) parts.push(`by ${row.authorName}`);
    return parts.join(", ");
  }

  function drawCommitRow(svg, row, laneXMap, railsEndX, svgW, selectedId, isDimmed) {
    const laneX = laneXMap.get(row.lane) ?? PAD_X;
    const isSelected = Boolean(selectedId && (selectedId === row.id || selectedId === row.shortSha));
    const cls = `v9-git-node${row.isWorkingTip ? " is-tip" : ""}${isSelected ? " is-selected" : ""}${isDimmed ? " is-dimmed" : ""}`;
    const g = svgEl("g", {
      class: cls, role: "button", tabindex: "0",
      "data-node-id": row.id, "aria-pressed": isSelected ? "true" : "false", "aria-label": buildNodeAriaLabel(row),
    });
    g.appendChild(svgEl("rect", { class: "v9-git-node-row-bg", x: 2, y: row.y - 21, width: svgW - 4, height: 42, rx: 6 }));
    drawNodeGlyph(g, row, laneX, row.y, getLaneColor(row.lane));
    const ageText = row.ageText || (row.tsMs ? formatRelativeAge(row.tsMs) : "");
    const ageReserve = ageText ? Math.ceil(ageText.length * 6.6 + 14) : 0;
    const maxChars = Math.max(12, Math.floor((svgW - railsEndX - ageReserve - 16) / 7));
    g.appendChild(svgEl("text", { class: "v9-git-node-subj", x: railsEndX, y: row.y - 5 }, truncText(row.subject, maxChars)));
    if (ageText) {
      g.appendChild(svgEl("text", {
        class: "v9-git-commit-age", x: svgW - 10, y: row.y - 5, "text-anchor": "end",
        fill: "var(--text-muted, #64748B)", "font-family": "var(--font-mono, monospace)", "font-size": "11",
      }, ageText));
    }
    g.appendChild(svgEl("text", { class: "v9-git-node-sha", x: railsEndX, y: row.y + 13 }, row.shortSha));
    let px = railsEndX + Math.max(46, Math.ceil(row.shortSha.length * 6.8 + 10));
    const pillFits = (txt) => Boolean(txt) && (px + Math.max(24, Math.ceil(String(txt).length * 6.7 + 12)) + 4 <= svgW - 4);
    if (row.isWorkingTip && pillFits(row.dirtyCount > 0 ? `${row.dirtyCount} uncommitted` : "clean")) px = drawSvgPill(g, px, row.y + 9.5, row.dirtyCount > 0 ? `${row.dirtyCount} uncommitted` : "clean", row.dirtyCount > 0 ? "is-dirty" : "");
    if (row.tag && pillFits(row.tag)) px = drawSvgPill(g, px, row.y + 9.5, row.tag, "");
    if (row.shortSession && (row.tier <= 2 || row.isWorkingTip) && pillFits(row.shortSession)) px = drawSvgPill(g, px, row.y + 9.5, row.shortSession, "is-session");
    if ((row.waveLabel || row.handoffId) && row.tier <= 2 && pillFits(row.waveLabel || row.handoffId)) px = drawSvgPill(g, px, row.y + 9.5, row.waveLabel || row.handoffId, "is-wave");
    if (row.authorInitials && pillFits(row.authorInitials)) drawSvgPill(g, px, row.y + 9.5, row.authorInitials, "");
    svg.appendChild(g);
    return g;
  }

  function drawTopologyEdges(edgeLayer, layout, isDimmedFn) {
    const findRow = resolveShaMap(layout.rows), findAllRow = resolveShaMap(layout.allRows || layout.rows);
    const mainLane = Number.isFinite(layout.mainLane) ? layout.mainLane : 0;
    const mainBranch = String(layout.mainBranch || "main").toLowerCase();
    const isMainRow = (r) => r.lane === mainLane || (r.branch && String(r.branch).trim().toLowerCase() === mainBranch);
    const seen = new Set(), anchoredFrom = new Set(), hasIncoming = new Set(), hasRawCont = new Set();

    const emitCurve = (x1, y1, x2, y2, cls, stroke, isCont) => {
      const midY = (y1 + y2) / 2;
      const d = x1 === x2 ? `M ${x1} ${y1} L ${x2} ${y2}` : `M ${x1} ${y1} C ${x1} ${midY}, ${x2} ${midY}, ${x2} ${y2}`;
      const attrs = { class: cls, d, stroke };
      if (isCont) { attrs["stroke-dasharray"] = "4 3"; attrs["stroke-opacity"] = "0.72"; }
      edgeLayer.appendChild(svgEl("path", attrs));
    };
    const drawDirect = (fromRow, toRow, kind, laneHint, isCont) => {
      const key = `${fromRow.id}->${toRow.id}`;
      if (seen.has(key)) return;
      seen.add(key); anchoredFrom.add(fromRow.id); hasIncoming.add(toRow.id);
      if (isCont) hasRawCont.add(fromRow.id);
      const x1 = layout.laneXMap.get(fromRow.lane) ?? PAD_X, x2 = layout.laneXMap.get(toRow.lane) ?? x1;
      const stroke = getLaneColor(laneHint != null ? laneHint : (kind === "merge_parent" ? toRow.lane : fromRow.lane));
      const dimmed = isDimmedFn(fromRow) || isDimmedFn(toRow);
      const cls = `v9-git-edge${kind === "uncommitted" ? " is-uncommitted" : ""}${kind === "merge_parent" ? " is-merge" : ""}${isCont ? " is-continuity" : ""}${dimmed ? " is-dimmed" : ""}`;
      emitCurve(x1, fromRow.y, x2, toRow.y, cls, stroke, isCont);
    };
    const drawAnchor = (fromRow, targetLane, keySuffix, kind) => {
      const key = `${fromRow.id}->${keySuffix}`;
      if (seen.has(key)) return;
      seen.add(key); anchoredFrom.add(fromRow.id);
      const isStub = keySuffix === "__branch_anchor__" || keySuffix === "__trunk_anchor__";
      const x1 = layout.laneXMap.get(fromRow.lane) ?? PAD_X, x2 = isStub ? x1 : (layout.laneXMap.get(targetLane) ?? x1);
      const endY = Math.min(layout.svgH - (isStub ? 4 : 6), fromRow.y + (isStub ? 12 : ROW_H * 0.52));
      const cls = `v9-git-edge is-continuity${kind === "uncommitted" ? " is-uncommitted" : ""}${isDimmedFn(fromRow) ? " is-dimmed" : ""}`;
      emitCurve(x1, fromRow.y, x2, endY, cls, getLaneColor(fromRow.lane), true);
    };

    layout.rows.forEach((r) => r.parents.forEach((pSha, idx) => {
      const toRow = findRow(pSha);
      if (toRow) drawDirect(r, toRow, idx > 0 ? "merge_parent" : (r.isWorkingTip ? "uncommitted" : "parent"), null, false);
    }));
    layout.rawEdges.forEach((e) => {
      const fromRow = e?.from ? findRow(e.from) : null, toRow = e?.to ? findRow(e.to) : null;
      if (fromRow && toRow) drawDirect(fromRow, toRow, e.kind || "parent", e.lane, Boolean(e.is_continuity || e.kind === "continuity"));
    });
    layout.rows.forEach((r) => {
      if (!hasRawCont.has(r.id)) {
        r.parents.forEach((pSha, idx) => {
          if (!pSha || findRow(pSha)) return;
          const offRow = findAllRow(pSha);
          drawAnchor(r, offRow ? offRow.lane : (!isMainRow(r) ? mainLane : r.lane), pSha, idx > 0 ? "merge_parent" : (r.isWorkingTip ? "uncommitted" : "continuity"));
        });
      }
      if (!anchoredFrom.has(r.id)) {
        if (!isMainRow(r)) drawAnchor(r, r.lane, "__branch_anchor__", r.isWorkingTip ? "uncommitted" : "continuity");
        else if (!hasIncoming.has(r.id)) drawAnchor(r, r.lane, "__trunk_anchor__", r.isWorkingTip ? "uncommitted" : "continuity");
      }
    });
  }

  function renderSvgTopology(model, laneXMap, selectedId, filterMatches) {
    const layout = model && Array.isArray(model.rows) ? model : buildLayoutModel(model, 640);
    const activeMap = laneXMap && typeof laneXMap.get === "function" ? laneXMap : layout.laneXMap;
    layout.laneXMap = activeMap;
    const { matchedSet, matchedCount } = evaluateFilter(layout.rows, filterMatches);
    const isDimmed = (row) => Boolean(matchedSet && !matchedSet.has(row.id));

    const svg = svgEl("svg", {
      class: "v9-git-svg", width: layout.svgW, height: layout.svgH,
      viewBox: `0 0 ${layout.svgW} ${layout.svgH}`, role: "group", "aria-label": "Git branch topology subway graph",
    });
    svg.style.width = `${layout.svgW}px`; svg.style.height = `${layout.svgH}px`;

    const laneBounds = new Map();
    layout.rows.forEach((r) => {
      const b = laneBounds.get(r.lane);
      if (b) { b.minY = Math.min(b.minY, r.y); b.maxY = Math.max(b.maxY, r.y); }
      else laneBounds.set(r.lane, { minY: r.y, maxY: r.y });
    });
    const railLayer = svgEl("g", { class: "v9-git-rails", "aria-hidden": "true" });
    layout.lanes.forEach((l) => {
      const b = laneBounds.get(l.id);
      if (!b) return;
      const x = activeMap.get(l.id) ?? PAD_X;
      railLayer.appendChild(svgEl("line", { class: "v9-git-rail", x1: x, y1: b.minY, x2: x, y2: b.maxY, stroke: getLaneColor(l.id) }));
    });
    const edgeLayer = svgEl("g", { class: "v9-git-edges", "aria-hidden": "true" });
    drawTopologyEdges(edgeLayer, layout, isDimmed);
    const nodeLayer = svgEl("g", { class: "v9-git-nodes" });
    layout.rows.forEach((r) => drawCommitRow(nodeLayer, r, activeMap, layout.railsEndX, layout.svgW, selectedId, isDimmed(r)));
    svg.append(railLayer, edgeLayer, nodeLayer);
    return { svg, rows: layout.rows, matchedCount };
  }

  function bindGraphEvents(svg, rows, onSelectNode) {
    const byId = new Map(rows.map((r) => [r.id, r]));
    const selectFromTarget = (target) => {
      const nodeEl = target?.closest?.(".v9-git-node");
      const row = nodeEl ? byId.get(nodeEl.getAttribute("data-node-id") || "") : null;
      if (!row) return;
      svg.querySelectorAll(".v9-git-node").forEach((n) => {
        const active = n === nodeEl;
        n.classList.toggle("is-selected", active);
        n.setAttribute("aria-pressed", active ? "true" : "false");
      });
      if (typeof onSelectNode === "function") onSelectNode(row.raw, row);
    };
    svg.addEventListener("click", (ev) => selectFromTarget(ev.target));
    svg.addEventListener("keydown", (ev) => {
      const nodeEl = ev.target?.closest?.(".v9-git-node");
      if (!nodeEl) return;
      if (ev.key === "Enter" || ev.key === " ") { ev.preventDefault(); selectFromTarget(nodeEl); return; }
      const nodes = Array.from(svg.querySelectorAll(".v9-git-node")).filter((n) => !n.hasAttribute("hidden"));
      const idx = nodes.indexOf(nodeEl);
      if (idx < 0 || !nodes.length) return;
      const next = ev.key === "ArrowDown" ? Math.min(nodes.length - 1, idx + 1)
        : (ev.key === "ArrowUp" ? Math.max(0, idx - 1) : (ev.key === "Home" ? 0 : (ev.key === "End" ? nodes.length - 1 : -1)));
      if (next >= 0 && next !== idx) { ev.preventDefault(); nodes[next].focus(); }
    });
  }

  function paginateLayout(layout, opts) {
    const allRows = layout.rows, rawLim = opts?.commitLimit ?? 15;
    const limit = rawLim === Infinity || rawLim === 0 ? Infinity : (Number.isFinite(Number(rawLim)) && Number(rawLim) > 0 ? Math.trunc(Number(rawLim)) : 15);
    let visibleRows = allRows;
    if (allRows.length > limit) {
      const selId = String(opts?.selectedId || ""), { matchedSet } = evaluateFilter(allRows, opts?.filterMatches ?? null), picked = new Set();
      const add = (r) => { if (picked.size < limit) picked.add(r.id); };
      allRows.forEach((r) => { if (r.isWorkingTip || (selId && (r.id === selId || r.shortSha === selId))) add(r); });
      if (matchedSet) allRows.forEach((r) => { if (matchedSet.has(r.id)) add(r); });
      allRows.forEach(add);
      visibleRows = allRows.filter((r) => picked.has(r.id));
    }
    const svgH = TOP_PAD + Math.max(1, visibleRows.length) * ROW_H + 12;
    visibleRows.forEach((r, idx) => { r.y = TOP_PAD + idx * ROW_H + ROW_H / 2; });
    return Object.assign({}, layout, { rows: visibleRows, allRows, svgH, remainingCount: Math.max(0, allRows.length - visibleRows.length) });
  }

  function renderGraph(container, model, opts) {
    if (!container) return null;
    const o = opts && typeof opts === "object" ? opts : {};
    container.replaceChildren();
    const hdrWrap = htmlEl("div", "v9-git-lane-headers v9-git-lane-strip");
    hdrWrap.setAttribute("role", "group"); hdrWrap.setAttribute("aria-label", "Branch lane filters");
    const graphWrap = htmlEl("div", "v9-git-graph-wrap");
    container.append(hdrWrap, graphWrap);
    const wrapW = graphWrap.clientWidth > 120 ? Math.max(260, Math.floor(graphWrap.clientWidth - 14)) : 0;
    const hostW = wrapW || (container.clientWidth > 120 ? Math.max(260, Math.floor(container.clientWidth - 18)) : 640);
    const paged = paginateLayout(buildLayoutModel(model || {}, hostW), o);
    renderLaneHeaders(hdrWrap, paged.lanes, paged.branches, paged.worktrees, o.selectedTarget ?? o.selectedBranch, o.onSelectBranch);
    const { svg, rows, matchedCount } = renderSvgTopology(paged, paged.laneXMap, o.selectedId || "", o.filterMatches ?? null);
    if (!rows.length || matchedCount === 0) {
      const msg = !rows.length ? "No commits or active worktrees available for this repository." : "No commits match the active owner, session, or branch filters.";
      graphWrap.appendChild(htmlEl("div", "v9-git-graph-empty", msg));
      return { svg: null, rows: [], matchedCount: 0, remainingCount: 0, totalCount: paged.allRows.length };
    }
    bindGraphEvents(svg, rows, o.onSelectNode || o.onSelect);
    graphWrap.appendChild(svg);
    if (paged.remainingCount > 0) {
      const footer = htmlEl("div", "v9-git-graph-footer");
      const moreBtn = htmlEl("button", "v9-git-more-btn", `Show older commits (${paged.remainingCount} more)`);
      moreBtn.type = "button";
      moreBtn.addEventListener("click", () => {
        if (typeof o.onShowOlderCommits === "function") o.onShowOlderCommits({ commitLimit: rows.length + paged.remainingCount, remainingCount: paged.remainingCount });
        else renderGraph(container, model, Object.assign({}, o, { commitLimit: rows.length + 15 }));
      });
      footer.appendChild(moreBtn);
      container.appendChild(footer);
    }
    return { svg, rows, matchedCount, remainingCount: paged.remainingCount, totalCount: paged.allRows.length };
  }

  V9.GitGraph = { renderGraph, getLaneColor, formatRelativeAge };
})(typeof window !== "undefined" ? window : globalThis);
