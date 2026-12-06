/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 — Efficiency & Rework Card, Scheduled API Digest Strip & Neutral Table Helpers */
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
  const boundHosts = new WeakSet();
  let lastBundle = null;
  let digestBusy = false;
  let digestHint = "";
  let digestEvtBound = false;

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

  function fmtDigestClock(iso) {
    const raw = String(iso || "").trim();
    if (!raw) return "";
    if (typeof V9.fmtClock === "function") {
      try {
        const out = String(V9.fmtClock(raw) || "").trim();
        if (out) return out;
      } catch (_err) { /* fallback below */ }
    }
    const m = /T(\d{2}:\d{2})/.exec(raw);
    return m ? m[1] : raw.slice(0, 16);
  }

  function computeReworkMetrics(src, extra) {
    const rw = src && typeof src === "object" ? src : {};
    const ex = extra && typeof extra === "object" ? extra : {};
    const editOps = Math.max(0, num(rw.edit_ops));
    const uniqFiles = Math.max(0, num(rw.unique_files_edited));
    const loops = Math.max(0, num(rw.rework_loops));
    const readBytes = Math.max(0, num(rw.read_bytes));
    const failedSteps = Math.max(0, num(rw.failed_tool_steps));
    const sessEdits = Math.max(0, num(rw.sessions_with_edits));
    const steps = Math.max(0, num(rw.total_steps != null ? rw.total_steps : (rw.steps != null ? rw.steps : ex.steps)));
    const tools = Math.max(0, num(rw.tool_calls != null ? rw.tool_calls : ex.tools));

    const firstPassCleanPct = finiteOrNull(rw.first_pass_clean_pct)
      ?? (editOps > 0 ? clampPct(100 - (loops / editOps) * 100) : null);
    const editsPerFile = finiteOrNull(rw.edits_per_file_per_session)
      ?? finiteOrNull(rw.edits_per_file)
      ?? (uniqFiles > 0 ? editOps / uniqFiles : null);
    const readKbPerEdit = finiteOrNull(rw.read_kb_per_edit)
      ?? (editOps > 0 ? (readBytes / 1024) / editOps : null);
    const readKbPerStep = finiteOrNull(rw.read_kb_per_step)
      ?? (steps > 0 ? (readBytes / 1024) / steps : null);
    const toolSuccessPct = finiteOrNull(rw.tool_success_pct)
      ?? (tools > 0 ? clampPct(((tools - failedSteps) / tools) * 100) : null);

    return {
      editOps,
      uniqFiles,
      loops,
      readBytes,
      readKb: readBytes / 1024,
      failedSteps,
      sessEdits,
      steps,
      tools,
      firstPassCleanPct,
      editsPerFile,
      readKbPerEdit,
      readKbPerStep,
      toolSuccessPct,
    };
  }

  function renderTile({ label, value, sub, title }) {
    return `<div class="v9-eff-tile" title="${esc(title)}">
      <div class="v9-eff-tile-head"><span class="v9-eff-lbl">${esc(label)}</span></div>
      <div class="v9-eff-val">${esc(value)}</div>
      <div class="v9-eff-sub">${esc(sub)}</div>
    </div>`;
  }

  function formatTopErrorPattern(raw) {
    if (!raw) return "None observed";
    if (typeof raw === "string") return raw.trim() || "None observed";
    if (typeof raw === "object") {
      const cnt = raw.count != null ? `${fmtN(raw.count)}x` : "";
      return [raw.category, cnt, raw.sample || raw.message || raw.detail].filter(Boolean).join(" · ") || "None observed";
    }
    return String(raw);
  }

  function renderDigestStripHtml(bundle, busy, hint) {
    const d = (bundle && bundle.api_digest && typeof bundle.api_digest === "object") ? bundle.api_digest : {};
    const cadenceHrs = d.cadence_hours != null && Number.isFinite(Number(d.cadence_hours)) ? Number(d.cadence_hours) : 12;
    const cadenceLabel = String(d.cadence_label || (cadenceHrs === 0 ? "Off" : `${cadenceHrs}h`)).trim();
    const checkedIso = d.last_checked_at || d.last_evaluated_at || d.evaluated_at || "";
    const checkedClk = fmtDigestClock(checkedIso);
    const lastStatus = String(d.last_status || "").trim();
    const isIdleSkipped = Boolean(d.skipped_idle) || lastStatus === "skipped_idle";
    const statusLabel = cadenceHrs === 0 ? "Off" : (isIdleSkipped ? "Idle skipped ($0)" : cadenceLabel);
    const badgeParts = ["Hydrogen 4", checkedClk ? `Checked ${checkedClk}` : "Not checked", statusLabel];
    const evalAt = d.evaluated_at || d.last_evaluated_at || "";
    const noteText = String(d.idle_note || "").trim();
    const showStatusNote = Boolean(noteText) && (isIdleSkipped || lastStatus === "skipped_budget" || lastStatus === "error" || lastStatus === "skipped_no_key");
    const statusNoteHtml = showStatusNote ? `<div class="v9-digest-status">${esc(noteText)}</div>` : "";
    const bodyHtml = (evalAt || d.rework_verdict)
      ? `<div class="v9-digest-line"><span class="v9-digest-k">Rework Verdict:</span> <span class="v9-digest-v">${esc(d.rework_verdict || "No verdict recorded")}</span></div>`
        + `<div class="v9-digest-line"><span class="v9-digest-k">Top Error Pattern:</span> <span class="v9-digest-v">${esc(formatTopErrorPattern(d.top_error_pattern))}</span></div>`
        + `<div class="v9-digest-line"><span class="v9-digest-k">Idle MCPs:</span> <span class="v9-digest-v">${esc(d.idle_mcp_summary || "All enabled MCPs used")}</span></div>`
        + statusNoteHtml
      : `<div class="v9-digest-status">${esc(
        isIdleSkipped
          ? (noteText || "Idle interval skipped ($0.00)")
          : (noteText || (cadenceHrs === 0 ? "Cadence: Off · Scheduled digest paused" : `Cadence: ${cadenceLabel} · Awaiting first run`))
      )}</div>`;
    const hintHtml = hint ? `<div id="v9DigestHint" class="v9-digest-hint" role="status">${esc(hint)}</div>` : "";
    return `<div id="v9EfficiencyDigestBox" class="v9-digest-strip">
      <div class="v9-digest-head">
        <div class="v9-digest-head-left">
          <span class="v9-digest-title">Scheduled API Digest</span>
          <span class="v9-digest-badge">${esc(badgeParts.join(" · "))}</span>
        </div>
        <button type="button" id="v9DigestRunNowBtn" class="v9-digest-btn"${busy ? ' disabled aria-busy="true"' : ""}>${busy ? "Running..." : "Run Now"}</button>
      </div>
      <div class="v9-digest-body">${bodyHtml}${hintHtml}</div>
    </div>`;
  }

  function updateDigestStrip(bundle) {
    const box = typeof document !== "undefined" ? document.getElementById("v9EfficiencyDigestBox") : null;
    if (!box) return;
    box.outerHTML = renderDigestStripHtml(bundle || lastBundle, digestBusy, digestHint);
  }

  async function postDigestRunNow() {
    if (typeof V9.apiFetch === "function") {
      return V9.apiFetch("/web/api/digest", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ action: "run_now" }),
      });
    }
    const base = typeof V9.getBasePath === "function" ? V9.getBasePath() : "";
    const res = await fetch(`${base}/web/api/digest`, {
      method: "POST",
      credentials: "same-origin",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ action: "run_now" }),
    });
    const data = await res.json().catch(() => ({}));
    if (res.status === 401 || data?.locked) return { ok: false, locked: true };
    if (!res.ok) throw new Error(data?.error || `HTTP ${res.status}`);
    return data;
  }

  async function handleRunNowClick() {
    if (digestBusy) return;
    const activeB = (V9.state && V9.state.bundle) || lastBundle;
    if (V9.state && V9.state.demoMode) {
      digestHint = "Demo mode — live server required to run digest.";
      updateDigestStrip(activeB);
      V9.showToast?.("Demo mode — live server required");
      return;
    }
    digestBusy = true;
    digestHint = "";
    updateDigestStrip(activeB);
    try {
      const res = await postDigestRunNow();
      if (res && res.locked) {
        digestHint = "Unlock to run digest";
        V9.showToast?.("Unlock to run digest");
      } else if (!res || res.ok === false || res.error) {
        const msg = String((res && res.error) || "Digest run failed");
        digestHint = msg;
        V9.showToast?.(msg);
      } else {
        if (lastBundle && typeof lastBundle === "object") lastBundle.api_digest = res;
        if (V9.state && V9.state.bundle && typeof V9.state.bundle === "object") V9.state.bundle.api_digest = res;
        digestHint = "";
        V9.showToast?.(res.skipped_idle || res.skipped ? (res.idle_note || "Digest checked ($0.00)") : "Scheduled API digest updated");
      }
    } catch (err) {
      const isLocked = Boolean(err && err.status === 401);
      digestHint = isLocked ? "Unlock to run digest" : String((err && err.message) || "Digest run failed");
      V9.showToast?.(digestHint);
    } finally {
      digestBusy = false;
      updateDigestStrip((V9.state && V9.state.bundle) || lastBundle);
    }
  }

  function bindHostEvents(host) {
    if (host && !boundHosts.has(host) && typeof host.addEventListener === "function") {
      boundHosts.add(host);
      host.addEventListener("click", (ev) => {
        const btn = ev && ev.target && ev.target.closest ? ev.target.closest("#v9DigestRunNowBtn") : null;
        if (btn && host.contains(btn)) handleRunNowClick();
      });
    }
    if (!digestEvtBound && typeof root.addEventListener === "function") {
      digestEvtBound = true;
      root.addEventListener("v9-digest-changed", (ev) => {
        const det = ev && ev.detail;
        const nextD = det && (det.api_digest || det.digest || (det.cadence_hours != null ? det : null));
        const curB = (V9.state && V9.state.bundle) || lastBundle;
        if (curB && nextD && typeof nextD === "object") {
          curB.api_digest = Object.assign({}, curB.api_digest || {}, nextD);
        }
        if (lastBundle && lastBundle !== curB && nextD && typeof nextD === "object") {
          lastBundle.api_digest = Object.assign({}, lastBundle.api_digest || {}, nextD);
        }
        digestHint = "";
        updateDigestStrip(curB);
      });
    }
  }

  function render(bundle) {
    const host = typeof document !== "undefined" ? document.getElementById("v9EfficiencyCard") : null;
    if (!host) return;
    if (!bundle || typeof bundle !== "object") {
      lastBundle = null;
      host.classList.add("hidden");
      host.innerHTML = "";
      return;
    }
    lastBundle = bundle;
    host.classList.remove("hidden");
    const rw = bundle.rework_summary || {};
    const kpis = bundle.kpis || {};
    const m = computeReworkMetrics(rw, {
      steps: kpis.window_steps,
      tools: kpis.window_tool_calls != null ? kpis.window_tool_calls : kpis.window_tools,
    });
    const spanTag = resolveSpanTag(bundle);
    const isIdle = m.editOps <= 0;
    const subLine = !isIdle
      ? `${fmtN(m.sessEdits)} sessions with edits · ${fmtN(m.tools)} tool calls`
      : (m.tools > 0 ? `${fmtN(m.tools)} tool calls · 0 file edits` : "No file edits in selected period");

    const head = `<div class="v9-card-head">
      <div class="v9-eff-head-left">
        <h2 id="v9EfficiencyTitle" class="v9-card-title">Efficiency &amp; Rework</h2>
        <span class="v9-eff-span-tag">${esc(spanTag)}</span>
        <span class="v9-card-sub">${esc(subLine)}</span>
      </div>
    </div>`;

    const readMb = m.readBytes / (1024 * 1024);
    const readMbTxt = m.readBytes > 0 && readMb < 0.1 ? readMb.toFixed(2) : readMb.toFixed(1);
    const tiles = [
      renderTile({
        label: "First-Pass Clean %",
        value: !isIdle && m.firstPassCleanPct != null ? `${m.firstPassCleanPct.toFixed(1)}%` : "—",
        sub: isIdle ? "0 edits · 0 loops" : `${fmtN(m.editOps)} edits · ${fmtN(m.loops)} loops`,
        title: isIdle
          ? "No file edits in selected period"
          : `Formula: 100% - (rework_loops / edit_ops) = 100% - (${m.loops} / ${m.editOps})`,
      }),
      renderTile({
        label: "Edits per File per Session",
        value: !isIdle && m.editsPerFile != null ? m.editsPerFile.toFixed(2) : "—",
        sub: isIdle ? "0 files · 0 sessions" : `${fmtN(m.uniqFiles)} files · ${fmtN(m.sessEdits)} sessions`,
        title: isIdle
          ? "No file edits in selected period"
          : `Mean edits per unique file per session (${m.uniqFiles} files across ${m.sessEdits} sessions)`,
      }),
      renderTile({
        label: "KB Read per Edit",
        value: !isIdle && m.readKbPerEdit != null ? `${m.readKbPerEdit.toFixed(1)} KB` : "—",
        sub: `${readMbTxt} MB read`,
        title: isIdle
          ? "No file edits in selected period"
          : `Formula: (read_bytes / 1024) / edit_ops = ${m.readKb.toFixed(1)} KB / ${m.editOps}`,
      }),
      renderTile({
        label: "Tool Success %",
        value: m.toolSuccessPct != null ? `${m.toolSuccessPct.toFixed(1)}%` : "—",
        sub: `${fmtN(m.tools)} calls · ${fmtN(m.failedSteps)} failed ${m.failedSteps === 1 ? "step" : "steps"}`,
        title: m.tools > 0
          ? `Tool call success rate: ${fmtN(m.tools)} calls · ${fmtN(m.failedSteps)} failed steps`
          : "No tool calls recorded in selected period",
      }),
    ].join("");

    const emptyNotice = isIdle && m.tools <= 0
      ? `<div class="v9-eff-empty" role="status">No file edits in selected period</div>`
      : "";

    host.innerHTML = `${head}<div class="v9-eff-grid">${tiles}</div>${emptyNotice}${renderDigestStripHtml(bundle, digestBusy, digestHint)}`;
    bindHostEvents(host);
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
      const eff = m.readKbPerStep != null ? m.readKbPerStep : -1;
      return { isRO: true, cleanSortVal: -2, effSortVal: eff, clean: -2, efficiency: eff };
    }
    const cl = m.firstPassCleanPct != null ? m.firstPassCleanPct : -1;
    const eff = m.editsPerFile != null ? m.editsPerFile : -1;
    return { isRO: false, cleanSortVal: cl, effSortVal: eff, clean: cl, efficiency: eff };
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

    const cleanStr = m.firstPassCleanPct != null ? `${m.firstPassCleanPct.toFixed(1)}%` : "—";
    const readEditTxt = m.readKbPerEdit != null ? `${m.readKbPerEdit.toFixed(1)} KB/edit` : "—";
    const rwTip = m.editOps > 0
      ? `edit_ops: ${fmtN(m.editOps)} · unique_files_edited: ${fmtN(m.uniqFiles)} · read_kb_per_edit: ${readEditTxt} · rework_loops: ${fmtN(m.loops)}`
      : "No file edits recorded in window";
    const effInner = m.editsPerFile != null
      ? `<span class="v9-eff-cell-val">${esc(m.editsPerFile.toFixed(2))}</span> <span class="v9-cell-sub">/file</span>`
      : `<span class="v9-eff-cell-val" data-tone="muted">—</span>`;
    const cleanTone = m.firstPassCleanPct == null ? ' data-tone="muted"' : "";
    return `<td data-col="clean" class="num v9-col-secondary v9-mono-num v9-cell-nowrap" title="${esc(rwTip)}"><span class="v9-mini-pill" data-tone="rw">RW</span> <span class="v9-eff-cell-val"${cleanTone}>${esc(cleanStr)}</span></td>`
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
      edits_per_file_per_session: proj.edits_per_file_per_session != null ? proj.edits_per_file_per_session : src.edits_per_file_per_session,
      edits_per_file: proj.edits_per_file != null ? proj.edits_per_file : src.edits_per_file,
      read_kb_per_edit: proj.read_kb_per_edit != null ? proj.read_kb_per_edit : src.read_kb_per_edit,
      tool_success_pct: proj.tool_success_pct != null ? proj.tool_success_pct : src.tool_success_pct,
    };
    const m = computeReworkMetrics(merged, { steps: proj.window_steps });
    const cleanStr = m.firstPassCleanPct != null ? `${m.firstPassCleanPct.toFixed(1)}%` : "—";
    const editsStr = m.editsPerFile != null ? m.editsPerFile.toFixed(2) : "—";
    const readTxt = m.readKbPerEdit != null ? `${m.readKbPerEdit.toFixed(1)} KB/edit` : "—";
    const tip = m.editOps > 0
      ? `edit_ops: ${fmtN(m.editOps)} · rework_loops: ${fmtN(m.loops)} · read_kb_per_edit: ${readTxt}`
      : "No file edits in selected period";
    const cleanTone = m.firstPassCleanPct == null ? ' data-tone="muted"' : "";
    const editsTone = m.editsPerFile == null ? ' data-tone="muted"' : "";

    return `<td data-col="clean" class="v9-col-secondary num v9-mono-num v9-cell-nowrap" title="${esc(tip)}"><span class="v9-eff-cell-val"${cleanTone}>${esc(cleanStr)}</span></td>`
      + `<td data-col="edits_file" class="v9-col-secondary num v9-mono-num v9-cell-nowrap" title="${esc(tip)}"><span class="v9-eff-cell-val"${editsTone}>${esc(editsStr)}</span></td>`;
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
