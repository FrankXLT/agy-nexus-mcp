/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 — Efficiency & Rework Card + Role-Aware Table Efficiency Helpers */
(() => {
  const root = typeof window !== "undefined" ? window : globalThis;
  const V9 = (root.AgyV9 = root.AgyV9 || {});
  const ESC_MAP = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" };
  const RO_ROLES = new Set([
    "flash-scout",
    "flash-auditor",
    "argon-sentinel",
    "carbon-sentinel",
    "claude-sentinel",
    "argon-architect",
    "pool-failover",
  ]);

  const esc = (s) => (
    V9.escHtml
      ? V9.escHtml(s)
      : String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ESC_MAP[c])
  );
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
    const rw = src && typeof src === "object" ? src : {};
    const ex = extra && typeof extra === "object" ? extra : {};
    const editOps = Math.max(0, num(rw.edit_ops));
    const uniqFiles = Math.max(0, num(rw.unique_files_edited));
    const loops = Math.max(0, num(rw.rework_loops));
    const readBytes = Math.max(0, num(rw.read_bytes));
    const grossLines = Math.max(0, num(rw.gross_edited_lines));
    const survLines = Math.max(0, num(rw.surviving_edited_lines));
    const failedSteps = Math.max(0, num(rw.failed_tool_steps));
    const sessEdits = Math.max(0, num(rw.sessions_with_edits));
    const steps = Math.max(0, num(rw.total_steps != null ? rw.total_steps : (rw.steps != null ? rw.steps : ex.steps)));
    const tools = Math.max(0, num(rw.tool_calls != null ? rw.tool_calls : ex.tools));

    const firstPassCleanPct = finiteOrNull(rw.first_pass_clean_pct)
      ?? (editOps > 0 ? clampPct(100 - (loops / editOps) * 100) : null);
    const editsPerFile = finiteOrNull(rw.edits_per_file)
      ?? (uniqFiles > 0 ? editOps / uniqFiles : null);
    const readKbPerEdit = finiteOrNull(rw.read_kb_per_edit)
      ?? (editOps > 0 ? (readBytes / 1024) / editOps : null);
    const readKbPerStep = finiteOrNull(rw.read_kb_per_step)
      ?? (steps > 0 ? (readBytes / 1024) / steps : null);

    const hasSurv = rw.has_survival_data === true || (rw.has_survival_data !== false && rw.surviving_edited_lines != null);
    const survClamped = Math.min(grossLines, survLines);
    const codeSurvivalPct = finiteOrNull(rw.code_survival_pct)
      ?? (grossLines > 0 && hasSurv ? clampPct((survClamped / grossLines) * 100) : null);

    const toolDenom = Math.max(tools, steps, failedSteps);
    const toolSuccessPct = finiteOrNull(rw.tool_success_pct)
      ?? (toolDenom > 0 ? clampPct(((toolDenom - failedSteps) / toolDenom) * 100) : null);

    return {
      editOps,
      uniqFiles,
      loops,
      readBytes,
      readKb: readBytes / 1024,
      grossLines,
      survLines: survClamped,
      failedSteps,
      sessEdits,
      steps,
      firstPassCleanPct,
      editsPerFile,
      readKbPerEdit,
      readKbPerStep,
      codeSurvivalPct,
      toolSuccessPct,
    };
  }

  function cleanStatus(pct) {
    if (pct == null) return { status: "muted", pill: "No data" };
    if (pct >= 80) return { status: "ok", pill: "Clean" };
    if (pct >= 60) return { status: "warn", pill: "Rework" };
    return { status: "danger", pill: "High Rework" };
  }

  function editsPerFileStatus(epf) {
    if (epf == null) return { status: "muted", pill: "No edits" };
    if (epf <= 1.5) return { status: "ok", pill: "Focused" };
    if (epf <= 2.5) return { status: "warn", pill: "Iterative" };
    return { status: "danger", pill: "Churn" };
  }

  function readKbStatus(kb) {
    if (kb == null) return { status: "muted", pill: "No edits" };
    if (kb <= 64) return { status: "ok", pill: "Lean" };
    if (kb <= 256) return { status: "warn", pill: "Heavy" };
    return { status: "danger", pill: "Dense" };
  }

  function survivalStatus(pct) {
    if (pct == null) return { status: "muted", pill: "No diff" };
    if (pct >= 75) return { status: "ok", pill: "Durable" };
    if (pct >= 50) return { status: "warn", pill: "Churn" };
    return { status: "danger", pill: "Volatile" };
  }

  function renderTile({ label, value, sub, status, pill, title }) {
    return `<div class="v9-eff-tile" title="${esc(title)}">
      <div class="v9-eff-tile-head">
        <span class="v9-eff-lbl">${esc(label)}</span>
        <span class="v9-eff-pill" data-status="${esc(status)}">${esc(pill)}</span>
      </div>
      <div class="v9-eff-val">${esc(value)}</div>
      <div class="v9-eff-sub">${esc(sub)}</div>
    </div>`;
  }

  function render(bundle) {
    const host = typeof document !== "undefined" ? document.getElementById("v9EfficiencyCard") : null;
    if (!host) return;
    if (!bundle || typeof bundle !== "object") {
      host.classList.add("hidden");
      host.innerHTML = "";
      return;
    }
    host.classList.remove("hidden");
    const rw = (bundle && bundle.rework_summary) || {};
    const kpis = (bundle && bundle.kpis) || {};
    const m = computeReworkMetrics(rw, {
      steps: kpis.window_steps,
      tools: kpis.window_tool_calls != null ? kpis.window_tool_calls : kpis.window_tools,
    });
    const spanTag = resolveSpanTag(bundle);
    const toolSuccTxt = m.toolSuccessPct != null ? `${m.toolSuccessPct.toFixed(1)}%` : "—";
    const isIdle = m.editOps <= 0;
    const subLine = !isIdle
      ? `${fmtN(m.sessEdits)} sessions with edits · Tool Success ${toolSuccTxt}`
      : "No file edits in selected period";

    const head = `<div class="v9-card-head">
      <div class="v9-eff-head-left">
        <h2 id="v9EfficiencyTitle" class="v9-card-title">Efficiency &amp; Rework</h2>
        <span class="v9-eff-span-tag">${esc(spanTag)}</span>
        <span class="v9-card-sub">${esc(subLine)}</span>
      </div>
    </div>`;

    const idleBadge = { status: "muted", pill: "Idle" };
    const cs = isIdle ? idleBadge : cleanStatus(m.firstPassCleanPct);
    const es = isIdle ? idleBadge : editsPerFileStatus(m.editsPerFile);
    const rs = isIdle ? idleBadge : readKbStatus(m.readKbPerEdit);
    const ss = isIdle ? idleBadge : survivalStatus(m.codeSurvivalPct);

    const tiles = [
      renderTile({
        label: "First-Pass Clean %",
        value: !isIdle && m.firstPassCleanPct != null ? `${m.firstPassCleanPct.toFixed(1)}%` : "—",
        sub: isIdle ? "0 edits · 0 loops" : `${fmtN(m.loops)} rework loops · ${fmtN(m.editOps)} edits`,
        status: cs.status,
        pill: cs.pill,
        title: isIdle
          ? "No file edits in selected period"
          : `Formula: 100% - (rework_loops / edit_ops) = 100% - (${m.loops} / ${m.editOps})`,
      }),
      renderTile({
        label: "Edits per File",
        value: !isIdle && m.editsPerFile != null ? m.editsPerFile.toFixed(2) : "—",
        sub: isIdle ? "0 unique files" : `${fmtN(m.uniqFiles)} unique files edited`,
        status: es.status,
        pill: es.pill,
        title: isIdle
          ? "No file edits in selected period"
          : `Formula: edit_ops / unique_files_edited = ${m.editOps} / ${m.uniqFiles}`,
      }),
      renderTile({
        label: "Read KB per Edit",
        value: !isIdle && m.readKbPerEdit != null ? `${m.readKbPerEdit.toFixed(1)} KB` : "—",
        sub: `${m.readKb.toFixed(1)} KB total read`,
        status: rs.status,
        pill: rs.pill,
        title: isIdle
          ? "No file edits in selected period"
          : `Formula: (read_bytes / 1024) / edit_ops = ${m.readKb.toFixed(1)} KB / ${m.editOps}`,
      }),
      renderTile({
        label: "Code Survival %",
        value: !isIdle && m.codeSurvivalPct != null ? `${m.codeSurvivalPct.toFixed(1)}%` : "—",
        sub: isIdle
          ? `Tool Success ${toolSuccTxt}`
          : (m.codeSurvivalPct != null
            ? `${fmtN(m.survLines)}/${fmtN(m.grossLines)} lines · Tool ${toolSuccTxt}`
            : `No survival diff · Tool ${toolSuccTxt}`),
        status: ss.status,
        pill: ss.pill,
        title: isIdle
          ? `No file edits in selected period · Tool Success: ${toolSuccTxt} (${fmtN(m.failedSteps)} failed steps)`
          : `Formula: surviving_edited_lines / gross_edited_lines = ${m.survLines} / ${m.grossLines} · Tool Success: ${toolSuccTxt} (${fmtN(m.failedSteps)} failed steps)`,
      }),
    ].join("");

    const emptyNotice = isIdle
      ? `<div class="v9-eff-empty" role="status">No file edits in selected period</div>`
      : "";

    host.innerHTML = `${head}<div class="v9-eff-grid">${tiles}</div>${emptyNotice}`;
  }

  function isReadOnlySubagentRole(item) {
    if (!item || typeof item !== "object") return false;
    if (item.is_read_only === true) return true;
    if (String(item.role_mode || "").toUpperCase() === "RO") return true;
    return RO_ROLES.has(String(item.role || "").toLowerCase());
  }

  function getSubagentSortMetrics(item) {
    const isRO = isReadOnlySubagentRole(item);
    const m = computeReworkMetrics(item);
    if (isRO) {
      return {
        isRO: true,
        cleanSortVal: -2,
        effSortVal: m.readKbPerStep != null ? m.readKbPerStep : -1,
      };
    }
    return {
      isRO: false,
      cleanSortVal: m.firstPassCleanPct != null ? m.firstPassCleanPct : -1,
      effSortVal: m.editsPerFile != null ? m.editsPerFile : -1,
    };
  }

  function renderSubagentEfficiencyCells(item) {
    const isRO = isReadOnlySubagentRole(item);
    const m = computeReworkMetrics(item);
    if (isRO) {
      const kbStr = m.readKbPerStep != null ? m.readKbPerStep.toFixed(2) : null;
      const roTip = `Read-only role · ${m.readKb.toFixed(1)} KB read across ${fmtN(m.steps)} steps${kbStr ? ` (${kbStr} KB/step)` : ""}`;
      const effInner = kbStr != null
        ? `<span class="v9-eff-cell-val">${esc(kbStr)}</span> <span class="v9-cell-sub">KB/step</span>`
        : `<span class="v9-eff-cell-val" data-tone="muted">—</span>`;
      return `<td data-col="clean" class="num v9-col-secondary v9-mono-num v9-cell-nowrap"><span class="v9-mini-pill" data-tone="ro" title="Read-only role (no file edits expected)">RO</span> <span class="v9-eff-cell-val" data-tone="muted">—</span></td>`
        + `<td data-col="efficiency" class="num v9-col-secondary v9-mono-num v9-cell-nowrap" title="${esc(roTip)}">${effInner}</td>`;
    }

    const cs = cleanStatus(m.firstPassCleanPct);
    const es = editsPerFileStatus(m.editsPerFile);
    const cleanStr = m.firstPassCleanPct != null ? `${m.firstPassCleanPct.toFixed(1)}%` : "—";
    const readEditTxt = m.readKbPerEdit != null ? `${m.readKbPerEdit.toFixed(1)} KB/edit` : "—";
    const rwTip = m.editOps > 0
      ? `edit_ops: ${fmtN(m.editOps)} · unique_files_edited: ${fmtN(m.uniqFiles)} · read_kb_per_edit: ${readEditTxt} · rework_loops: ${fmtN(m.loops)}`
      : "No file edits recorded in window";
    const effInner = m.editsPerFile != null
      ? `<span class="v9-eff-cell-val" data-tone="${esc(es.status)}">${esc(m.editsPerFile.toFixed(2))}</span> <span class="v9-cell-sub">/file</span>`
      : `<span class="v9-eff-cell-val" data-tone="muted">—</span>`;
    return `<td data-col="clean" class="num v9-col-secondary v9-mono-num v9-cell-nowrap" title="${esc(rwTip)}"><span class="v9-mini-pill" data-tone="rw">RW</span> <span class="v9-eff-cell-val" data-tone="${esc(cs.status)}">${esc(cleanStr)}</span></td>`
      + `<td data-col="efficiency" class="num v9-col-secondary v9-mono-num v9-cell-nowrap" title="${esc(rwTip)}">${effInner}</td>`;
  }

  function normalizeUnregAgg(unregAgg) {
    const rawList = Array.isArray(unregAgg)
      ? unregAgg
      : (unregAgg && Array.isArray(unregAgg.items || unregAgg.entries) ? (unregAgg.items || unregAgg.entries) : null);
    if (!rawList) return unregAgg || {};
    let editOps = 0, uniqFiles = 0, loops = 0, readBytes = 0, steps = 0, roSteps = 0, rwCount = 0, roCount = 0;
    rawList.forEach((entry) => {
      const it = entry && entry.item ? entry.item : (entry || {});
      const st = Math.max(0, num(it.steps));
      steps += st;
      readBytes += Math.max(0, num(it.read_bytes));
      if (isReadOnlySubagentRole(it)) {
        roCount += 1;
        roSteps += st;
      } else {
        rwCount += 1;
        editOps += Math.max(0, num(it.edit_ops));
        uniqFiles += Math.max(0, num(it.unique_files_edited));
        loops += Math.max(0, num(it.rework_loops));
      }
    });
    const allRO = roCount > 0 && rwCount === 0;
    return {
      edit_ops: editOps,
      unique_files_edited: uniqFiles,
      rework_loops: loops,
      read_bytes: readBytes,
      steps: allRO ? roSteps : steps,
      is_read_only: allRO,
      role_mode: allRO ? "RO" : "RW",
    };
  }

  function renderUnregEfficiencyCells(unregAgg) {
    return renderSubagentEfficiencyCells(normalizeUnregAgg(unregAgg));
  }

  function renderProjectEfficiencyCells(p) {
    const proj = p && typeof p === "object" ? p : {};
    const src = proj.rework_summary || proj.rework_counters || proj;
    const merged = {
      ...src,
      first_pass_clean_pct: proj.first_pass_clean_pct != null ? proj.first_pass_clean_pct : src.first_pass_clean_pct,
      edits_per_file: proj.edits_per_file != null ? proj.edits_per_file : src.edits_per_file,
      read_kb_per_edit: proj.read_kb_per_edit != null ? proj.read_kb_per_edit : src.read_kb_per_edit,
      code_survival_pct: proj.code_survival_pct != null ? proj.code_survival_pct : src.code_survival_pct,
      has_survival_data: proj.has_survival_data != null ? proj.has_survival_data : src.has_survival_data,
    };
    const m = computeReworkMetrics(merged, { steps: proj.window_steps });
    const cs = cleanStatus(m.firstPassCleanPct);
    const es = editsPerFileStatus(m.editsPerFile);
    const cleanStr = m.firstPassCleanPct != null ? `${m.firstPassCleanPct.toFixed(1)}%` : "—";
    const editsStr = m.editsPerFile != null ? m.editsPerFile.toFixed(2) : "—";
    const readTxt = m.readKbPerEdit != null ? `${m.readKbPerEdit.toFixed(1)} KB/edit` : "—";
    const survTxt = m.codeSurvivalPct != null ? `${m.codeSurvivalPct.toFixed(1)}%` : "—";
    const tip = m.editOps > 0
      ? `edit_ops: ${fmtN(m.editOps)} · rework_loops: ${fmtN(m.loops)} · read_kb_per_edit: ${readTxt} · code_survival_pct: ${survTxt}`
      : "No file edits in selected period";

    return `<td data-col="clean" class="v9-col-secondary num v9-mono-num v9-cell-nowrap" title="${esc(tip)}"><span class="v9-eff-cell-val" data-tone="${esc(cs.status)}">${esc(cleanStr)}</span></td>`
      + `<td data-col="edits_file" class="v9-col-secondary num v9-mono-num v9-cell-nowrap" title="${esc(tip)}"><span class="v9-eff-cell-val" data-tone="${esc(es.status)}">${esc(editsStr)}</span></td>`;
  }

  V9.EfficiencyCard = {
    render,
    isReadOnlySubagentRole,
    getSubagentSortMetrics,
    renderSubagentEfficiencyCells,
    renderUnregEfficiencyCells,
    renderProjectEfficiencyCells,
  };
})();
