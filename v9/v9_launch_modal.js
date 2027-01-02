/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 — Scope-Aware Launch Card Dialog Renderer & Candidate Picker */
((root) => {
  const V9 = (root.AgyV9 = root.AgyV9 || root.V9 || {});
  root.V9 = root.V9 || V9;
  const COPY_RESET_MS = 1800;
  const copyTimers = typeof WeakMap !== "undefined" ? new WeakMap() : null;

  const clean = (v) => String(v || "").replace(/[\u{1F300}-\u{1FAFF}\u2600-\u27BF\uFE0F\u200D]/gu, "").replace(/\*\*|`/g, "").replace(/\s+/g, " ").trim();
  const clearEl = (el) => { if (!el) return; if (typeof el.replaceChildren === "function") el.replaceChildren(); else while (el.firstChild) el.removeChild(el.firstChild); };
  const fmtWk = (v) => (v !== null && v !== undefined && v !== "" && Number.isFinite(Number(v)) ? `${Math.round(Number(v))}%` : "n/a");
  const normalizeRole = (raw) => {
    const r = clean(raw);
    if (!r) return "";
    return typeof V9.resolveCanonicalRole === "function" ? (clean(V9.resolveCanonicalRole(r)) || r) : r;
  };
  const normalizeModelModeLine = (rawLine) => {
    const parts = clean(rawLine).split(/\s*\u00b7\s*/).filter(Boolean);
    if (parts.length >= 3) parts[parts.length - 1] = normalizeRole(parts[parts.length - 1]);
    return parts.join(" \u00b7 ");
  };

  function parseCardLines(rawCard, launchLines) {
    const out = {};
    const assign = (rawK, rawV) => {
      const k = clean(rawK).toLowerCase().replace(/\s+/g, ""), v = clean(rawV);
      if (!v) return;
      if (k === "project" && !out.project) out.project = v;
      else if (k.startsWith("session") && !out.sessionBranch) out.sessionBranch = v;
      else if (k.startsWith("model") && !out.modelMode) out.modelMode = v;
      else if (k.startsWith("quota") && !out.quotaPools) out.quotaPools = v;
      else if (k === "prompt" && !out.prompt) out.prompt = v;
    };
    if (Array.isArray(launchLines)) launchLines.forEach((ln) => { if (ln && typeof ln === "object") assign(ln.label, ln.value); });
    String(rawCard || "").split(/\r?\n/).forEach((line) => {
      const m = clean(line).match(/^(Project|Session\s*&\s*Branch|Model\s*&\s*Mode|Quota\s*Pools|Prompt)\s*:\s*(.+)$/i);
      if (m) assign(m[1], m[2]);
    });
    return out;
  }

  function buildSummaryRows(entry, fallbackProjectLabel) {
    const e = entry && typeof entry === "object" ? entry : {};
    const rec = e.recommended_setup && typeof e.recommended_setup === "object" ? e.recommended_setup : e;
    const parsed = parseCardLines(e.launch_card || e.launchCard || rec.launch_card, e.launchLines);
    const projectLabel = clean(parsed.project || e.projectName || e.project_name || rec.project_name || e.repo_slug || e.projectId || e.project_id || fallbackProjectLabel) || "General New IDE Session";
    const handoffId = clean(e.handoff_id || e.handoffId || rec.handoff_id);
    const branch = clean(rec.branch || e.default_branch) || "develop";
    const sessionBranch = parsed.sessionBranch || `${clean(rec.session_recommendation) || "Open a New IDE Chat"} · ${clean(rec.worktree_recommendation) || "Keep Worktree OFF"} · ${branch}`;
    const ideModeRaw = clean(rec.ide_mode || e.ideMode), isCompact = ideModeRaw.toLowerCase() === "fast" || clean(rec.task_size) === "small_fix";
    const poolStr = clean(rec.pool || e.poolLabel || e.poolKey || e.pool), rawModel = clean(rec.model || e.modelName);
    const isPartner = /partner|claude|opus|sonnet|anthropic/i.test(poolStr) || /claude|opus|sonnet/i.test(rawModel);
    const modelLabel = rawModel || (isPartner ? "Claude Sonnet 5.5" : (isCompact ? "Gemini Helium" : "Gemini 4 Carbon"));
    const ideMode = ideModeRaw || (isCompact ? "Fast" : "Plan");
    const roleLabel = normalizeRole(rec.surgeon_role || rec.agent_role || e.surgeon_role || e.agent_role) || (isPartner ? "partner-specialist" : "gemini-surgeon");
    const modelMode = parsed.modelMode ? normalizeModelModeLine(parsed.modelMode) : [modelLabel, ideMode, roleLabel].filter(Boolean).join(" · ");
    const qParts = [`Google ${fmtWk(rec.gemini_weekly_remaining_pct)} wk`, `Partner ${fmtWk(rec.partner_weekly_remaining_pct)} wk`];
    if (rec.background_api_run_eligible) qParts.push("Bg API Eligible"); else if (rec.api_budget_ok) qParts.push("API Budget OK");
    if (rec.path_label) qParts.push(clean(rec.path_label));
    const quotaPools = parsed.quotaPools || clean(e.poolLabel) || qParts.join(" · ");
    const neutralPrompt = projectLabel !== "General New IDE Session" ? `Continue ${projectLabel} in a New IDE Chat` : "Open a New IDE Chat";
    const prompt = parsed.prompt || clean(rec.paste_prompt || e.prompt) || (handoffId ? `Run handoff ${handoffId}` : neutralPrompt);
    return [
      { label: "Project", value: projectLabel },
      { label: "Session & Branch", value: sessionBranch },
      { label: "Model & Mode", value: modelMode },
      { label: "Quota Pools", value: quotaPools },
      { label: "Prompt", value: prompt },
    ];
  }

  function buildCardText(rows) {
    const list = Array.isArray(rows) ? rows : buildSummaryRows(rows);
    return list.map((r) => `${r.label}: ${r.value}`).join("\n");
  }

  function filterCandidates(rawList, isHome, projectId, projectName) {
    const list = (Array.isArray(rawList) ? rawList : []).filter((c) => c && typeof c === "object");
    if (isHome) return list;
    const pidLow = projectId.toLowerCase(), pnameLow = projectName.toLowerCase();
    return list.filter((c) => {
      const cp = clean(c.project_id || c.recommended_setup?.project_id).toLowerCase();
      const cn = clean(c.project_name || c.recommended_setup?.project_name || c.repo_slug).toLowerCase();
      if (pidLow && cp) return cp === pidLow;
      if (pnameLow && cn) return cn === pnameLow;
      return Boolean(pidLow && cn && cn === pidLow);
    });
  }

  const candidateName = (cand) => clean(cand?.project_name || cand?.recommended_setup?.project_name || cand?.repo_slug || cand?.project_id) || "Project";

  function formatCandidateLabel(cand) {
    const pName = candidateName(cand), hid = clean(cand?.handoff_id) || "handoff", rawTitle = clean(cand?.title);
    const shortTitle = rawTitle.length > 42 ? `${rawTitle.slice(0, 39).trim()}...` : rawTitle;
    return shortTitle ? `${pName} · ${hid} — ${shortTitle}` : `${pName} · ${hid}`;
  }

  function resolveHintText(isHome, selectedCand, candidateCount) {
    if (selectedCand) return `Scoped to ${candidateName(selectedCand)} (${clean(selectedCand.handoff_id) || "handoff"})`;
    return isHome && candidateCount === 0 ? "No active staged project handoffs in queue." : "Neutral new IDE session guidance (no project ticket selected).";
  }

  function renderSummaryLines(doc, wrap, rows) {
    clearEl(wrap);
    rows.forEach((ln) => {
      const row = doc.createElement("div"), k = doc.createElement("span"), v = doc.createElement("span");
      row.className = "v9-ide-pop-line"; k.className = "v9-ide-pop-k"; k.textContent = String(ln.label || "");
      v.className = `v9-ide-pop-v${ln.label === "Prompt" ? " is-prompt" : ""}`; v.textContent = String(ln.value || "");
      row.appendChild(k); row.appendChild(v); wrap.appendChild(row);
    });
  }

  function resetCopyButton(btn, origText) {
    if (!btn) return;
    const prev = copyTimers?.get(btn);
    if (prev) clearTimeout(prev);
    copyTimers?.delete(btn);
    btn.classList?.remove("is-copied");
    btn.textContent = origText;
  }

  function flashCopied(btn, origText) {
    if (!btn) return;
    resetCopyButton(btn, origText);
    btn.classList?.add("is-copied");
    btn.textContent = "Copied";
    if (typeof setTimeout === "function") {
      const tid = setTimeout(() => { btn.classList?.remove("is-copied"); btn.textContent = origText; copyTimers?.delete(btn); }, COPY_RESET_MS);
      if (tid && typeof tid.unref === "function") tid.unref();
      copyTimers?.set(btn, tid);
    }
  }

  function buildTargetPicker(doc, isHome, candidates) {
    const row = doc.createElement("div"), lbl = doc.createElement("label");
    const sel = doc.createElement("select"), hint = doc.createElement("div");
    row.className = "v9-launch-target-row";
    lbl.className = "v9-launch-target-lbl";
    lbl.setAttribute("for", "v9LaunchTargetSelect");
    lbl.textContent = "Target Project & Handoff";
    sel.id = "v9LaunchTargetSelect"; sel.className = "v9-select";
    hint.id = "v9LaunchTargetHint"; hint.className = "v9-launch-target-hint";
    if (isHome) {
      const defOpt = doc.createElement("option");
      defOpt.value = "__general__"; defOpt.textContent = "General New IDE Session";
      sel.appendChild(defOpt);
    }
    const candMap = new Map();
    candidates.forEach((cand, idx) => {
      const opt = doc.createElement("option"), baseVal = clean(cand.handoff_id) || `cand_${idx}`;
      const val = candMap.has(baseVal) ? `${baseVal}_${idx}` : baseVal;
      opt.value = val; opt.textContent = formatCandidateLabel(cand);
      candMap.set(val, cand); sel.appendChild(opt);
    });
    row.appendChild(lbl); row.appendChild(sel); row.appendChild(hint);
    return { row, sel, hint, candMap };
  }

  function render(ide, dlgRef, deps) {
    const d = deps && typeof deps === "object" ? deps : {};
    const doc = d.document || (typeof document !== "undefined" ? document : null);
    const dlg = dlgRef || doc?.getElementById?.("v9LaunchCardDialog");
    const body = doc?.getElementById?.("v9LaunchCardBody") || dlg?.querySelector?.("#v9LaunchCardBody");
    if (!doc || !body || typeof doc.createElement !== "function") return false;
    clearEl(body);
    const projectId = clean(ide?.projectId || ide?.project_id), projectName = clean(ide?.projectName || ide?.project_name);
    const scopeRaw = clean(ide?.scopeMode || ide?.scope_mode).toLowerCase();
    const isHome = scopeRaw === "home" || (scopeRaw !== "project" && !projectId);
    const candidates = filterCandidates(Array.isArray(ide?.launchCandidates) ? ide.launchCandidates : ide?.launch_candidates, isHome, projectId, projectName);
    const fallbackProj = isHome ? "General New IDE Session" : (projectName || projectId || "Project");
    const resolveFor = (cand) => {
      if (cand) return buildSummaryRows(cand, fallbackProj);
      if (isHome) return buildSummaryRows(ide, "General New IDE Session");
      const neutralPrompt = clean(ide?.prompt) || (projectName ? `Continue ${projectName} in a New IDE Chat` : "Open a New IDE Chat");
      return buildSummaryRows(Object.assign({}, ide, { prompt: neutralPrompt }), fallbackProj);
    };
    let activeRows = resolveFor(isHome ? null : (candidates[0] || null));
    const linesWrap = doc.createElement("div"); linesWrap.className = "v9-ide-pop-lines";
    renderSummaryLines(doc, linesWrap, activeRows);
    const ftr = doc.createElement("div"); ftr.className = "v9-ide-pop-ftr";
    const mkBtn = (id, cls, txt) => { const b = doc.createElement("button"); b.type = "button"; b.id = id; b.className = cls; b.textContent = txt; return b; };
    const copyCardBtn = mkBtn("v9LaunchCardCopyBtn", "v9-nav-btn", "Copy Launch Card");
    const copyPromptBtn = mkBtn("v9LaunchCardCopyPromptBtn", "v9-nav-btn v9-btn-primary", "Copy Prompt");
    const copyFn = typeof d.copyText === "function" ? d.copyText : (typeof V9.copyText === "function" ? V9.copyText : null);
    copyCardBtn.addEventListener("click", (e) => { e?.stopPropagation?.(); copyFn?.(buildCardText(activeRows), "Launch card copied"); flashCopied(copyCardBtn, "Copy Launch Card"); });
    copyPromptBtn.addEventListener("click", (e) => { e?.stopPropagation?.(); const pt = activeRows[4]?.value || ""; if (pt) copyFn?.(pt, "Prompt copied"); flashCopied(copyPromptBtn, "Copy Prompt"); });
    ftr.appendChild(copyCardBtn); ftr.appendChild(copyPromptBtn);
    if (isHome || candidates.length > 1) {
      const picker = buildTargetPicker(doc, isHome, candidates);
      picker.sel.value = isHome ? "__general__" : (picker.sel.options?.[0]?.value || "");
      picker.hint.textContent = resolveHintText(isHome, isHome ? null : (candidates[0] || null), candidates.length);
      picker.sel.addEventListener("change", () => {
        const picked = picker.sel.value === "__general__" ? null : (picker.candMap.get(picker.sel.value) || null);
        activeRows = resolveFor(picked); renderSummaryLines(doc, linesWrap, activeRows);
        picker.hint.textContent = resolveHintText(isHome, picked, candidates.length);
        resetCopyButton(copyCardBtn, "Copy Launch Card"); resetCopyButton(copyPromptBtn, "Copy Prompt");
      });
      body.appendChild(picker.row);
    }
    body.appendChild(linesWrap); body.appendChild(ftr);
    return true;
  }

  V9.LaunchModal = { buildSummaryRows, buildCardText, render };
})(typeof window !== "undefined" ? window : globalThis);
