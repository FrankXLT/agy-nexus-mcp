/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 -- Efficiency & Rework Card & Session Inspector Navigation */
(() => {
  const root = typeof window !== "undefined" ? window : globalThis;
  const V9 = (root.AgyV9 = root.AgyV9 || root.V9 || {});
  if (!root.V9) root.V9 = V9;
  const ESC_MAP = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" };
  const RO_ROLES = new Set([
    "lead-architect", "swarm-orchestrator", "repo-scout", "test-auditor",
    "partner-backup", "primary-sentinel", "secondary-sentinel", "partner-sentinel",
  ]);
  const LEGACY_RO_MAP = {
    "argon-architect": "lead-architect", "flash-scout": "repo-scout", "flash-auditor": "test-auditor",
    "pool-failover": "partner-backup", "argon-sentinel": "primary-sentinel",
    "carbon-sentinel": "secondary-sentinel", "claude-sentinel": "partner-sentinel",
  };
  const pulseTimers = new WeakMap();

  const esc = (s) => (V9.escHtml ? V9.escHtml(s) : String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ESC_MAP[c]));
  const num = (v) => (Number.isFinite(Number(v)) ? Number(v) : 0);
  const finiteOrNull = (v) => (v != null && Number.isFinite(Number(v)) ? Number(v) : null);
  const clampPct = (v) => Math.max(0, Math.min(100, v));
  const fmtN = (v) => (V9.fmtNum ? V9.fmtNum(v) : String(Math.round(num(v))));

  function resolveSpanTag(bundle) {
    if (typeof V9.getActiveSpanTag === "function") {
      const tag = V9.getActiveSpanTag(bundle);
      if (tag) return tag;
    }
    const p = (bundle && bundle.period) || {};
    return String(p.short_label || p.label || "Window").trim() || "Window";
  }

  function computeReworkMetrics(src, extra) {
    const rw = src && typeof src === "object" ? src : {}, ex = extra && typeof extra === "object" ? extra : {};
    const editOps = Math.max(0, num(rw.edit_ops)), uniqFiles = Math.max(0, num(rw.unique_files_edited));
    const loops = Math.max(0, num(rw.rework_loops)), readBytes = Math.max(0, num(rw.read_bytes));
    const failedSteps = Math.max(0, num(rw.failed_tool_steps)), sessEdits = Math.max(0, num(rw.sessions_with_edits));
    const steps = Math.max(0, num(rw.total_steps != null ? rw.total_steps : (rw.steps != null ? rw.steps : ex.steps)));
    const tools = Math.max(0, num(rw.tool_calls != null ? rw.tool_calls : ex.tools));
    const firstPassCleanPct = finiteOrNull(rw.first_pass_clean_pct) ?? (editOps > 0 ? clampPct(100 - (loops / editOps) * 100) : null);
    const editsPerFile = finiteOrNull(rw.edits_per_file_per_session) ?? finiteOrNull(rw.edits_per_file) ?? (uniqFiles > 0 ? editOps / uniqFiles : null);
    const readKbPerEdit = finiteOrNull(rw.read_kb_per_edit) ?? (editOps > 0 ? (readBytes / 1024) / editOps : null);
    const readKbPerStep = finiteOrNull(rw.read_kb_per_step) ?? (steps > 0 ? (readBytes / 1024) / steps : null);
    const toolSuccessPct = finiteOrNull(rw.tool_success_pct) ?? (tools > 0 ? clampPct(((tools - failedSteps) / tools) * 100) : null);
    return { editOps, uniqFiles, loops, readBytes, readKb: readBytes / 1024, failedSteps, sessEdits, steps, tools, firstPassCleanPct, editsPerFile, readKbPerEdit, readKbPerStep, toolSuccessPct };
  }

  function renderTile({ kpiKey, label, value, sub, title }) {
    return `<div class="v9-eff-tile v9-stat-cell" data-kpi-key="${esc(kpiKey)}" title="${esc(title)}"><div class="v9-eff-tile-head"><span class="v9-eff-lbl">${esc(label)}</span></div><div class="v9-eff-val v9-mono-num">${esc(value)}</div><div class="v9-eff-sub v9-mono-num">${esc(sub)}</div></div>`;
  }

  function prefersReducedMotion() {
    try { return Boolean(typeof root.matchMedia === "function" && root.matchMedia("(prefers-reduced-motion: reduce)").matches); } catch (_err) { return false; }
  }

  function scrollToEl(el) {
    if (!el || typeof el.scrollIntoView !== "function") return;
    try { el.scrollIntoView({ behavior: prefersReducedMotion() ? "auto" : "smooth", block: "nearest" }); } catch (_err) { try { el.scrollIntoView(); } catch (_err2) {} }
  }

  function focusPulse(target, opts) {
    const doc = typeof document !== "undefined" ? document : null;
    const el = typeof target === "string" ? (doc && doc.getElementById ? doc.getElementById(target.replace(/^#/, "")) : null) : target;
    if (!el || !el.classList) return false;
    if (opts && opts.scroll) scrollToEl(el);
    const prevTimer = pulseTimers.get(el);
    if (prevTimer) clearTimeout(prevTimer);
    if (el.classList.contains("v9-kpi-pulse")) {
      el.classList.remove("v9-kpi-pulse");
      if (typeof root.requestAnimationFrame === "function") root.requestAnimationFrame(() => el.classList?.add?.("v9-kpi-pulse"));
      else el.classList.add("v9-kpi-pulse");
    } else el.classList.add("v9-kpi-pulse");
    pulseTimers.set(el, setTimeout(() => { el.classList?.remove?.("v9-kpi-pulse"); pulseTimers.delete(el); }, 1800));
    return true;
  }

  function applyInspectorSelection(pidOrSid, maybeSid, _reason, _hotspotObj) {
    const hasPid = arguments.length >= 2, pid = hasPid ? String(pidOrSid || "").trim() : "", sid = hasPid ? String(maybeSid || "").trim() : String(pidOrSid || "").trim();
    const doc = typeof document !== "undefined" ? document : null;
    if (!doc || !doc.getElementById) return false;
    const sel = doc.getElementById("v9AnalyticsSessionSelect"), projWrap = doc.getElementById("v9ProjTableWrap"), projCard = doc.getElementById("v9ProjCard");
    if (sel) { sel.value = sid; if (typeof sel.dispatchEvent === "function") sel.dispatchEvent(typeof Event === "function" ? new Event("change", { bubbles: true }) : { type: "change", target: sel }); }
    if (projWrap && projWrap.querySelectorAll && pid) {
      const match = Array.from(projWrap.querySelectorAll("[data-project-id],[data-project]")).find((el) => (el.getAttribute("data-project-id") || el.getAttribute("data-project")) === pid);
      focusPulse(match || projWrap);
    } else if (projWrap) focusPulse(projWrap);
    if (projCard) { if (!doc.getElementById("v9SessionInspectorPanel")) scrollToEl(projCard); focusPulse(projCard); }
    return Boolean(sel || projWrap || projCard);
  }

  function notifySessionInspector(pid, sid, opts) {
    const o = opts && typeof opts === "object" ? opts : {};
    const payload = { projectId: pid, module: String(o.module || "").trim(), edits: num(o.edits), failed: num(o.failed), reason: String(o.reason || "rework_hotspot").trim() };
    if (typeof root.__v9OpenSessionInspector === "function") { try { root.__v9OpenSessionInspector(sid, payload); } catch (_err) {} }
    if (typeof root.dispatchEvent === "function" && typeof CustomEvent === "function") {
      try { root.dispatchEvent(new CustomEvent("v9:inspect-session", { detail: Object.assign({ sessionId: sid }, payload) })); } catch (_err2) {}
    }
  }

  function flushPendingInspectorFocus(bundle) {
    const st = V9.state, pending = st && st._pendingInspectorFocus;
    if (!pending || !pending.sid || !bundle || !bundle.project_scope) return;
    const bPid = String(bundle.project_scope.project_id || "").trim(), curPid = String(st.soloProject || "").trim();
    if (pending.pid && bPid !== pending.pid && curPid !== pending.pid) return;
    st.selectedSession = pending.sid;
    const sel = typeof document !== "undefined" && document.getElementById ? document.getElementById("v9AnalyticsSessionSelect") : null;
    const hasOpt = Boolean(sel && sel.options && Array.from(sel.options).some((o) => o && o.value === pending.sid));
    const runApply = () => {
      if (!st._pendingInspectorFocus || st._pendingInspectorFocus.sid !== pending.sid) return;
      const meta = st._pendingInspectorFocus.opts || {};
      st._pendingInspectorFocus = null;
      applyInspectorSelection(pending.pid, pending.sid, meta.reason, meta.hotspotObj);
      notifySessionInspector(pending.pid, pending.sid, meta);
    };
    if (hasOpt || !V9.ProjectView) runApply(); else Promise.resolve().then(runApply);
  }

  function openSessionInspector(projectId, sessionId, opts) {
    const st = (V9.state = V9.state || {}), pid = String(projectId || "").trim(), sid = String(sessionId || "").trim();
    if (!sid) return false;
    const meta = opts && typeof opts === "object" ? opts : {};
    st.selectedSession = sid;
    const curPid = String(st.soloProject || "").trim(), curView = String(st.cockpitView || "analytics").trim();
    const ok = applyInspectorSelection(pid, sid, meta.reason, meta.hotspotObj);
    notifySessionInspector(pid, sid, meta);
    if ((pid && pid !== curPid) || curView !== "analytics") {
      const targetPid = pid || curPid;
      st._pendingInspectorFocus = { pid: targetPid, sid, opts: meta };
      if (typeof V9.openProjectAnalytics === "function") V9.openProjectAnalytics(targetPid);
      else if (typeof V9.openProjectScope === "function") V9.openProjectScope(targetPid, "analytics");
      return true;
    }
    st._pendingInspectorFocus = null;
    return ok;
  }

  function render(bundle) {
    const host = typeof document !== "undefined" ? document.getElementById("v9EfficiencyCard") : null;
    if (!host) return;
    if (!bundle || typeof bundle !== "object") { host.classList.add("hidden"); host.innerHTML = ""; return; }
    host.classList.remove("hidden");
    const rw = bundle.rework_summary || {}, kpis = bundle.kpis || {};
    const m = computeReworkMetrics(rw, { steps: kpis.window_steps, tools: kpis.window_tool_calls != null ? kpis.window_tool_calls : kpis.window_tools });
    const spanTag = resolveSpanTag(bundle), isIdle = m.editOps <= 0;
    const subLine = !isIdle ? `${fmtN(m.sessEdits)} sessions with edits \u00b7 ${fmtN(m.tools)} tool calls` : (m.tools > 0 ? `${fmtN(m.tools)} tool calls \u00b7 0 file edits` : "No file edits in selected period");
    const head = `<div class="v9-card-head"><div class="v9-eff-head-left"><h2 id="v9EfficiencyTitle" class="v9-card-title">Efficiency &amp; Rework</h2><span class="v9-eff-span-tag v9-mono-num">${esc(spanTag)}</span><span class="v9-card-sub">${esc(subLine)}</span></div></div>`;
    const readMb = m.readBytes / (1024 * 1024), readMbTxt = m.readBytes > 0 && readMb < 0.1 ? readMb.toFixed(2) : readMb.toFixed(1);
    const tiles = [
      renderTile({ kpiKey: "first_pass_clean", label: "First-Pass Clean %", value: !isIdle && m.firstPassCleanPct != null ? `${m.firstPassCleanPct.toFixed(1)}%` : "\u2014", sub: isIdle ? "0 edits \u00b7 0 loops" : `${fmtN(m.editOps)} edits \u00b7 ${fmtN(m.loops)} loops`, title: isIdle ? "No file edits in selected period" : `Formula: 100% - (rework_loops / edit_ops) = 100% - (${m.loops} / ${m.editOps})` }),
      renderTile({ kpiKey: "edits_per_file", label: "Edits per File per Session", value: !isIdle && m.editsPerFile != null ? m.editsPerFile.toFixed(2) : "\u2014", sub: isIdle ? "0 files \u00b7 0 sessions" : `${fmtN(m.uniqFiles)} files \u00b7 ${fmtN(m.sessEdits)} sessions`, title: isIdle ? "No file edits in selected period" : `Mean edits per unique file per session (${m.uniqFiles} files across ${m.sessEdits} sessions)` }),
      renderTile({ kpiKey: "read_kb_per_edit", label: "KB Read per Edit", value: !isIdle && m.readKbPerEdit != null ? `${m.readKbPerEdit.toFixed(1)} KB` : "\u2014", sub: `${readMbTxt} MB read`, title: isIdle ? "No file edits in selected period" : `Formula: (read_bytes / 1024) / edit_ops = ${m.readKb.toFixed(1)} KB / ${m.editOps}` }),
      renderTile({ kpiKey: "tool_success", label: "Tool Success %", value: m.toolSuccessPct != null ? `${m.toolSuccessPct.toFixed(1)}%` : "\u2014", sub: `${fmtN(m.tools)} calls \u00b7 ${fmtN(m.failedSteps)} failed ${m.failedSteps === 1 ? "step" : "steps"}`, title: m.tools > 0 ? `Tool call success rate: ${fmtN(m.tools)} calls \u00b7 ${fmtN(m.failedSteps)} failed steps` : "No tool calls recorded in selected period" }),
    ].join("");
    const emptyNotice = isIdle && m.tools <= 0 ? `<div class="v9-eff-empty" role="status">No file edits in selected period</div>` : "";
    host.innerHTML = `${head}<div class="v9-eff-grid v9-eff-strip v9-stat-strip-4">${tiles}</div>${emptyNotice}`;
    flushPendingInspectorFocus(bundle);
  }

  function isReadOnlySubagentRole(item) {
    if (!item || typeof item !== "object") return false;
    if (item.is_read_only === true || String(item.role_mode || "").toUpperCase() === "RO") return true;
    const raw = String(item.role || "").trim().toLowerCase();
    const role = typeof V9.resolveCanonicalRole === "function"
      ? String(V9.resolveCanonicalRole(raw) || raw).trim().toLowerCase()
      : (LEGACY_RO_MAP[raw] || raw);
    return RO_ROLES.has(role);
  }

  function getSubagentSortMetrics(item) {
    const isRO = isReadOnlySubagentRole(item), m = computeReworkMetrics(item);
    if (isRO) { const eff = m.readKbPerStep != null ? m.readKbPerStep : -1; return { isRO: true, cleanSortVal: -2, effSortVal: eff, clean: -2, efficiency: eff }; }
    const cl = m.firstPassCleanPct != null ? m.firstPassCleanPct : -1, eff = m.editsPerFile != null ? m.editsPerFile : -1;
    return { isRO: false, cleanSortVal: cl, effSortVal: eff, clean: cl, efficiency: eff };
  }

  function renderSubagentEfficiencyCells(item) {
    const isRO = isReadOnlySubagentRole(item), m = computeReworkMetrics(item);
    if (isRO) {
      const kbStr = m.readKbPerStep != null ? m.readKbPerStep.toFixed(2) : null;
      const roTip = `Read-only role \u00b7 ${m.readKb.toFixed(1)} KB read across ${fmtN(m.steps)} steps${kbStr ? ` (${kbStr} KB/step)` : ""}`;
      const effInner = kbStr != null ? `<span class="v9-eff-cell-val">${esc(kbStr)}</span> <span class="v9-cell-sub">KB/step</span>` : `<span class="v9-eff-cell-val" data-tone="muted">\u2014</span>`;
      return `<td data-col="clean" class="num v9-col-secondary v9-mono-num v9-cell-nowrap"><span class="v9-mini-pill" data-tone="ro" title="Read-only role (no file edits expected)">RO</span> <span class="v9-eff-cell-val" data-tone="muted">\u2014</span></td><td data-col="efficiency" class="num v9-col-secondary v9-mono-num v9-cell-nowrap" title="${esc(roTip)}">${effInner}</td>`;
    }
    const cleanStr = m.firstPassCleanPct != null ? `${m.firstPassCleanPct.toFixed(1)}%` : "\u2014", readEditTxt = m.readKbPerEdit != null ? `${m.readKbPerEdit.toFixed(1)} KB/edit` : "\u2014";
    const rwTip = m.editOps > 0 ? `edit_ops: ${fmtN(m.editOps)} \u00b7 unique_files_edited: ${fmtN(m.uniqFiles)} \u00b7 read_kb_per_edit: ${readEditTxt} \u00b7 rework_loops: ${fmtN(m.loops)}` : "No file edits recorded in window";
    const effInner = m.editsPerFile != null ? `<span class="v9-eff-cell-val">${esc(m.editsPerFile.toFixed(2))}</span> <span class="v9-cell-sub">/file</span>` : `<span class="v9-eff-cell-val" data-tone="muted">\u2014</span>`;
    return `<td data-col="clean" class="num v9-col-secondary v9-mono-num v9-cell-nowrap" title="${esc(rwTip)}"><span class="v9-mini-pill" data-tone="rw">RW</span> <span class="v9-eff-cell-val"${m.firstPassCleanPct == null ? ' data-tone="muted"' : ""}>${esc(cleanStr)}</span></td><td data-col="efficiency" class="num v9-col-secondary v9-mono-num v9-cell-nowrap" title="${esc(rwTip)}">${effInner}</td>`;
  }

  function normalizeUnregAgg(unregAgg) {
    const rawList = Array.isArray(unregAgg) ? unregAgg : (unregAgg && Array.isArray(unregAgg.items || unregAgg.entries) ? (unregAgg.items || unregAgg.entries) : null);
    if (!rawList) return unregAgg || {};
    let editOps = 0, uniqFiles = 0, loops = 0, readBytes = 0, steps = 0, roSteps = 0, rwCount = 0, roCount = 0;
    rawList.forEach((entry) => {
      const it = entry && entry.item ? entry.item : (entry || {}), st = Math.max(0, num(it.steps));
      steps += st; readBytes += Math.max(0, num(it.read_bytes));
      if (isReadOnlySubagentRole(it)) { roCount += 1; roSteps += st; }
      else { rwCount += 1; editOps += Math.max(0, num(it.edit_ops)); uniqFiles += Math.max(0, num(it.unique_files_edited)); loops += Math.max(0, num(it.rework_loops)); }
    });
    const allRO = roCount > 0 && rwCount === 0;
    return { edit_ops: editOps, unique_files_edited: uniqFiles, rework_loops: loops, read_bytes: readBytes, steps: allRO ? roSteps : steps, is_read_only: allRO, role_mode: allRO ? "RO" : "RW" };
  }

  const renderUnregEfficiencyCells = (unregAgg) => renderSubagentEfficiencyCells(normalizeUnregAgg(unregAgg));

  function renderProjectEfficiencyCells(p) {
    const proj = p && typeof p === "object" ? p : {}, src = proj.rework_summary || proj.rework_counters || proj;
    const m = computeReworkMetrics({
      ...src,
      first_pass_clean_pct: proj.first_pass_clean_pct != null ? proj.first_pass_clean_pct : src.first_pass_clean_pct,
      edits_per_file_per_session: proj.edits_per_file_per_session != null ? proj.edits_per_file_per_session : src.edits_per_file_per_session,
      edits_per_file: proj.edits_per_file != null ? proj.edits_per_file : src.edits_per_file,
      read_kb_per_edit: proj.read_kb_per_edit != null ? proj.read_kb_per_edit : src.read_kb_per_edit,
      tool_success_pct: proj.tool_success_pct != null ? proj.tool_success_pct : src.tool_success_pct,
    }, { steps: proj.window_steps });
    const cleanStr = m.firstPassCleanPct != null ? `${m.firstPassCleanPct.toFixed(1)}%` : "\u2014", editsStr = m.editsPerFile != null ? m.editsPerFile.toFixed(2) : "\u2014";
    const readTxt = m.readKbPerEdit != null ? `${m.readKbPerEdit.toFixed(1)} KB/edit` : "\u2014";
    const tip = m.editOps > 0 ? `edit_ops: ${fmtN(m.editOps)} \u00b7 rework_loops: ${fmtN(m.loops)} \u00b7 read_kb_per_edit: ${readTxt}` : "No file edits in selected period";
    return `<td data-col="clean" class="v9-col-secondary num v9-mono-num v9-cell-nowrap" title="${esc(tip)}"><span class="v9-eff-cell-val"${m.firstPassCleanPct == null ? ' data-tone="muted"' : ""}>${esc(cleanStr)}</span></td><td data-col="edits_file" class="v9-col-secondary num v9-mono-num v9-cell-nowrap" title="${esc(tip)}"><span class="v9-eff-cell-val"${m.editsPerFile == null ? ' data-tone="muted"' : ""}>${esc(editsStr)}</span></td>`;
  }

  V9.openSessionInspector = openSessionInspector;
  if (root.V9 && root.V9 !== V9) root.V9.openSessionInspector = openSessionInspector;
  V9.EfficiencyCard = { render, focusPulse, openSessionInspector, isReadOnlySubagentRole, getSubagentSortMetrics, renderSubagentEfficiencyCells, renderUnregEfficiencyCells, renderProjectEfficiencyCells };
})();
