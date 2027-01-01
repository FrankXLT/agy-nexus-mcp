/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 -- Step Scale & Pace Deviation Card Controller */
(() => {
  "use strict";
  const root = typeof window !== "undefined" ? window : globalThis;
  const V9 = (root.AgyV9 = root.AgyV9 || root.V9 || {});
  if (!root.V9) root.V9 = V9;

  const CARD_ID = "v9TaskSizeCard", TITLE_ID = "v9TaskSizeTitle", STORAGE_KEY = "agy_v9_task_size_card";
  const VALID_DIMS = new Set(["models", "subagents", "projects", "sessions"]);
  const VALID_EFFORTS = new Set(["combined", "split"]), VALID_DEV_MODES = new Set(["ratio", "seconds"]);
  const DIM_META = Object.freeze({
    subagents: ["role", "roles", "No subagent dispatch runs in this window."], models: ["model", "models", "No model dispatch runs in this window."],
    projects: ["project", "projects", "No project dispatch runs in this window."], sessions: ["session", "sessions", "No session dispatch runs in this window."],
  });

  const ZONE_LEGEND = Object.freeze([
    ["Cap / Stall", "is-high"],
    ["Tier Overlap", "is-medium"],
    ["Dispatch Wait", "is-info"],
  ]);

  const defaults = () => ({ v: 2, dim: "subagents", effortMode: "combined", devMode: "ratio", showZones: true, showEnvelope: false, showTrajectories: true, showRework: false, showLimits: true, showDeprecated: false });
  function sanitize(raw) {
    const d = defaults();
    if (!raw || typeof raw !== "object") return d;
    const isV2 = raw.v === 2;
    return {
      v: 2, dim: VALID_DIMS.has(raw.dim) ? raw.dim : d.dim, effortMode: VALID_EFFORTS.has(raw.effortMode) ? raw.effortMode : d.effortMode,
      devMode: VALID_DEV_MODES.has(raw.devMode) ? raw.devMode : d.devMode, showZones: isV2 ? raw.showZones !== false : true,
      showEnvelope: isV2 ? raw.showEnvelope === true : false, showTrajectories: isV2 ? raw.showTrajectories !== false : true,
      showRework: raw.showRework === true, showLimits: raw.showLimits !== false, showDeprecated: raw.showDeprecated === true,
    };
  }
  function loadState() {
    try {
      const r = typeof localStorage !== "undefined" ? localStorage.getItem(STORAGE_KEY) : null;
      if (!r) return defaults();
      const parsed = JSON.parse(r), next = sanitize(parsed);
      if (!parsed || parsed.v !== 2) localStorage.setItem(STORAGE_KEY, JSON.stringify(next));
      return next;
    } catch (_e) { return defaults(); }
  }
  const persistState = () => { try { if (typeof localStorage !== "undefined") localStorage.setItem(STORAGE_KEY, JSON.stringify(state)); } catch (_e) {} };

  let state = loadState(), lastBundle = null, lastActions = null, lastHydratedSfp = null;
  let focusedKey = "", expandedOther = false, cachedCtx = null, domRefs = null, observedEl = null, ro = null, rafId = 0, lastPlotW = 0;
  const pendingCohortReq = new Set();

  const getCard = () => (typeof document !== "undefined" ? document.getElementById(CARD_ID) : null);
  const fmtNum = (n) => (typeof V9.fmtNum === "function" ? V9.fmtNum(Math.max(0, Math.round(Number(n) || 0))) : Math.max(0, Math.round(Number(n) || 0)).toLocaleString("en-US"));
  const getState = () => Object.assign({}, state, { focusedKey });
  const el = (tag, cls, text) => { const n = document.createElement(tag); if (cls) n.className = cls; if (text != null) n.textContent = String(text); return n; };
  const setChildren = (p, ...ns) => { if (typeof p.replaceChildren === "function") p.replaceChildren(...ns.filter(Boolean)); else { p.textContent = ""; ns.forEach((n) => { if (n) p.appendChild(n); }); } };
  const parseDom = (html) => { if (typeof DOMParser !== "function" || !html) return null; const b = new DOMParser().parseFromString(html, "text/html")?.body; return b?.firstElementChild || b?.children?.[0] || null; };
  const isGlobalStr = (v) => { const s = String(v == null ? "" : v).trim().toLowerCase(); return !s || s === "all" || s === "global"; };

  function resolveTargetPid(bundle, actions) {
    if (typeof actions?.projectId === "string" && !isGlobalStr(actions.projectId)) return actions.projectId.trim();
    const sc = bundle?.project_scope;
    if (typeof sc === "string") return isGlobalStr(sc) ? "" : sc.trim();
    if (sc && typeof sc === "object") {
      const m = String(sc.mode || "").trim().toLowerCase();
      if (m === "all" || m === "global") return "";
      const pid = String(sc.project_id || sc.id || "").trim();
      if (!isGlobalStr(pid)) return pid;
    }
    const fb = [bundle?.active_project_id, bundle?.selected_project_id].find((v) => typeof v === "string" && !isGlobalStr(v));
    return fb ? fb.trim() : "";
  }
  const resolveDim = (scoped) => (state.dim === "projects" && scoped ? "sessions" : (state.dim === "sessions" && !scoped ? "projects" : state.dim));

  function updateState(patch, focusSel) {
    state = sanitize(Object.assign({}, state, patch)); persistState(); render(lastBundle, lastActions);
    if (focusSel) getCard()?.querySelector?.(focusSel)?.focus?.({ preventScroll: true });
  }
  function syncClearSoloBtn() {
    const bar = domRefs?.bridgeBar; if (!bar) return;
    const prev = bar.querySelector(".v9-speed-reset-btn");
    if (!focusedKey) { if (prev) prev.remove(); return; }
    if (prev) return;
    const btn = el("button", "v9-ghost-btn v9-ghost-btn-sm v9-speed-reset-btn", "Clear solo");
    btn.type = "button"; btn.setAttribute("data-ts-reset", "1");
    btn.addEventListener("click", () => { focusedKey = ""; syncFocus(); });
    bar.appendChild(btn);
  }
  function getSortCur(tableId) {
    const st = (V9.state = V9.state || {});
    if (!st.tableSort || typeof st.tableSort !== "object") st.tableSort = {};
    if (!st.tableSort[tableId]) st.tableSort[tableId] = { key: "runs", dir: "desc" };
    return V9.TableSort?.getSort?.(tableId) || st.tableSort[tableId];
  }
  function getOrderedSplit(tableRows, effDim, baseRowByKey) {
    const D = V9.TaskSizeData, sortCur = getSortCur(`ts_${effDim}`);
    const ordered = typeof D?.orderRowsForView === "function" ? D.orderRowsForView(tableRows, sortCur, state.effortMode, baseRowByKey) : tableRows.slice();
    const rawSplit = typeof D?.splitTailRows === "function"
      ? D.splitTailRows(ordered, effDim, state.effortMode)
      : (effDim === "subagents" && V9.SubagentShared?.splitOtherRoles ? V9.SubagentShared.splitOtherRoles(ordered) : null);
    return { primaryRows: Array.isArray(rawSplit?.primaryRows) ? rawSplit.primaryRows : ordered, otherRows: Array.isArray(rawSplit?.otherRows) ? rawSplit.otherRows : [] };
  }
  function getSwimlaneRows(tableRows, effDim, baseRowByKey) {
    const split = getOrderedSplit(tableRows, effDim, baseRowByKey);
    return expandedOther ? split.primaryRows.concat(split.otherRows) : split.primaryRows;
  }
  function syncFocus() { if (!domRefs || !cachedCtx) return; syncClearSoloBtn(); renderPlot(false); V9.TaskSizeTable?.updateFocus?.(domRefs.tableHost, focusedKey); }
  function handleFocus(key) { const k = String(key || "").trim(); if (!k) return; focusedKey = focusedKey === k ? "" : k; syncFocus(); }

  function formatSubText(totalRuns, rowCount, effDim) {
    if (totalRuns <= 0) return "0 runs";
    const meta = DIM_META[effDim] || DIM_META.subagents, u1 = state.effortMode === "split" ? "tier" : meta[0], uN = state.effortMode === "split" ? "tiers" : meta[1];
    const split = getOrderedSplit(cachedCtx?.tableRows || [], effDim, cachedCtx?.baseRowByKey);
    const cnt = (split.otherRows.length > 0 || effDim === "subagents") && V9.SubagentShared?.formatRoleCountText
      ? V9.SubagentShared.formatRoleCountText(split.primaryRows.length, split.otherRows.length, expandedOther, u1, uN) : `${rowCount} ${rowCount === 1 ? u1 : uN}`;
    return `${fmtNum(totalRuns)} runs \u00b7 ${cnt}`;
  }

  function buildHeader(totalRuns, rowCount, effDim, scoped) {
    const head = el("div", "v9-card-head v9-speed-head"), left = el("div", "v9-speed-head-left"), right = el("div", "v9-speed-head-right");
    const title = el("h2", "v9-card-title"); title.id = TITLE_ID;
    title.appendChild(el("span", "v9-title-full", "Step Scale & Pace Deviation")); title.appendChild(el("span", "v9-title-short", "Step Scale"));
    const sub = el("span", "v9-card-sub", formatSubText(totalRuns, rowCount, effDim)); sub.id = "v9TaskSizeSub";
    left.appendChild(title); left.appendChild(sub);
    const tabs = [{ key: "models", value: "models", label: "Models", title: "Models" }, { key: "subagents", value: "subagents", label: "Subagents", title: "Subagents" }, { key: scoped ? "sessions" : "projects", value: scoped ? "sessions" : "projects", label: scoped ? "Sessions" : "Projects", title: scoped ? "Sessions" : "Projects" }];
    let sw = parseDom(V9.ProjectPalette?.buildEntitySwitcherHtml?.(tabs, effDim, { className: "v9-caret-seg v9-speed-view-seg", btnClass: "v9-seg-btn", activeClass: "active", dataAttr: "data-ts-dim", role: null, ariaLabel: "Breakdown view" }));
    if (sw) sw.setAttribute("role", "group");
    else {
      sw = el("div", "v9-entity-tabs v9-caret-seg v9-speed-view-seg"); sw.setAttribute("role", "group"); sw.setAttribute("aria-label", "Breakdown view");
      tabs.forEach((t) => {
        const act = t.value === effDim, b = el("button", `v9-entity-tab v9-seg-btn${act ? " active" : ""}`);
        b.type = "button"; b.setAttribute("data-ts-dim", t.value); b.setAttribute("aria-pressed", act ? "true" : "false"); b.setAttribute("aria-label", t.title); b.title = t.title;
        b.appendChild(el("span", "v9-entity-tab-lbl", t.label)); sw.appendChild(b);
      });
    }
    sw.querySelectorAll("[data-ts-dim]").forEach((b) => b.addEventListener("click", () => {
      const next = b.getAttribute("data-ts-dim"); if (!VALID_DIMS.has(next) || next === effDim) return;
      focusedKey = ""; expandedOther = false; updateState({ dim: next }, `[data-ts-dim="${next}"]`);
    }));
    right.appendChild(sw); head.appendChild(left); head.appendChild(right);
    return { head, title, sub };
  }

  function makeSegGroup(label, attr, options, activeVal, onSelect) {
    const grp = el("div", "v9-caret-seg v9-speed-overlay-seg"); grp.setAttribute("role", "group"); grp.setAttribute("aria-label", label);
    options.forEach(([val, txt]) => {
      const act = activeVal === val, b = el("button", `v9-seg-btn v9-speed-seg-btn${act ? " active" : ""}`, txt);
      b.type = "button"; b.setAttribute(attr, val); b.setAttribute("aria-pressed", act ? "true" : "false");
      b.addEventListener("click", () => { if (activeVal !== val) onSelect(val, `[${attr}="${val}"]`); });
      grp.appendChild(b);
    });
    return grp;
  }
  function makeToggleBtn(key, txt, active, onClick, title) {
    const b = el("button", `v9-speed-dep-btn v9-ts-toggle-btn${active ? " active" : ""}`, txt);
    b.type = "button"; b.setAttribute("data-ts-toggle", key); b.setAttribute("aria-pressed", active ? "true" : "false");
    if (title) b.title = title; b.addEventListener("click", () => onClick(`[data-ts-toggle="${key}"]`));
    return b;
  }
  const resolveSpanLetter = (bundle) => (typeof V9.SpeedTrends?.resolveSpanLetter === "function" ? V9.SpeedTrends.resolveSpanLetter(bundle) : "") || "S";
  function buildBridgeBar(effDim, depCount, sl) {
    const bar = el("div", "v9-speed-bridge-bar");
    bar.setAttribute("role", "toolbar"); bar.setAttribute("aria-label", "Plot controls"); bar.setAttribute("aria-controls", "v9TsPlotShell");
    bar.appendChild(makeSegGroup("Difficulty breakout", "data-ts-effort", [["combined", "Combined"], ["split", "L-M-H"]], state.effortMode, (v, s) => { focusedKey = v === "combined" ? focusedKey.split("::")[0] : ""; updateState({ effortMode: v }, s); }));
    bar.appendChild(makeSegGroup("Pace deviation mode", "data-ts-dev", [["ratio", "Ratio"], ["seconds", "Seconds"]], state.devMode, (v, s) => updateState({ devMode: v }, s)));
    bar.appendChild(makeToggleBtn("zones", "Zones", state.showZones, (s) => updateState({ showZones: !state.showZones }, s), "Show optimization zones (Cap / Stall, Tier Overlap, Dispatch Wait)"));
    bar.appendChild(makeToggleBtn("envelope", "Envelope", state.showEnvelope, (s) => updateState({ showEnvelope: !state.showEnvelope }, s), "Show P25\u2013P75 envelope and median anchor"));
    bar.appendChild(makeToggleBtn("trajectories", "Trajectories", state.showTrajectories, (s) => updateState({ showTrajectories: !state.showTrajectories }, s), `Toggle ${sl} \u2192 7d \u2192 5h trajectory pucks on swimlanes`));
    bar.appendChild(makeToggleBtn("rework", "Rework Rings", state.showRework, (s) => updateState({ showRework: !state.showRework }, s), "Highlight runs with mechanical rework loops"));
    if (effDim === "subagents") bar.appendChild(makeToggleBtn("limits", "Limits", state.showLimits, (s) => updateState({ showLimits: !state.showLimits }, s), "Show target step limits per role"));
    if (effDim === "models" && depCount > 0) bar.appendChild(makeToggleBtn("deprecated", `Deprecated (${depCount})`, state.showDeprecated, (s) => updateState({ showDeprecated: !state.showDeprecated }, s), `${state.showDeprecated ? "Hide" : "Show"} ${depCount} deprecated ${depCount === 1 ? "model" : "models"}`));
    return bar;
  }

  function hasUntimedRuns(viewData, tableRows, runsMap) {
    const tot = Number(viewData?.total_runs) || 0, timed = viewData?.timed_runs != null ? Number(viewData.timed_runs) : null;
    if (timed != null && tot > timed) return true;
    if (Array.isArray(tableRows) && tableRows.some((r) => r && Number(r.runs) > 0 && r.median_sps == null && r.sps_q == null && r.sps == null)) return true;
    if (runsMap && typeof runsMap.values === "function") {
      for (const arr of runsMap.values()) if (Array.isArray(arr) && arr.some((x) => x && x.sps == null && (x.st || 0) > 0)) return true;
    }
    return false;
  }

  function buildFooterLegend(effDim, depCount, untimedPresent, sl) {
    const foot = el("div", "v9-speed-foot-legend"); foot.setAttribute("role", "note"); foot.setAttribute("aria-label", "Step scale legend");
    const addItem = (sw, lbl) => { const it = el("span", "v9-speed-leg-item"); it.appendChild(sw); it.appendChild(document.createTextNode(lbl)); foot.appendChild(it); };
    const addSw = (st, lbl) => { const sw = el("span", ""); sw.setAttribute("aria-hidden", "true"); Object.assign(sw.style, st); addItem(sw, lbl); };
    const addSep = () => foot.appendChild(el("span", "v9-speed-leg-sep")).setAttribute("aria-hidden", "true");
    const makePuck = (cls, txt) => { const p = el("span", `v9-ts-leg-puck ${cls}`, txt); p.setAttribute("aria-hidden", "true"); return p; };
    if (state.showZones) {
      const zg = el("span", "v9-ts-zone-legend"), zl = el("span", "v9-speed-leg-item", "Optimization Zones:");
      zl.style.fontWeight = "600"; zg.appendChild(zl);
      ZONE_LEGEND.forEach(([lbl, cls]) => {
        const it = el("span", "v9-speed-leg-item"), sw = el("span", `v9-ts-legend-hatch ${cls}`);
        sw.setAttribute("aria-hidden", "true"); it.appendChild(sw); it.appendChild(document.createTextNode(lbl)); zg.appendChild(it);
      });
      foot.appendChild(zg); addSep();
    }
    if (state.showEnvelope) {
      addSw({ display: "inline-block", inlineSize: "14px", blockSize: "8px", borderRadius: "2px", background: "color-mix(in oklab, var(--ts-usual, #1D4ED8) 24%, transparent)", border: "1px solid var(--ts-usual, #1D4ED8)" }, "Envelope P25\u2013P75");
      addSw({ display: "inline-block", inlineSize: "8px", blockSize: "8px", borderRadius: "999px", background: "var(--bg-surface)", border: "2px solid var(--text-primary)" }, "Median anchor");
      addSep();
    }
    [["is-5h", "0\u20135h"], ["is-7d", "5h\u20137d"], ["is-old", "older"]].forEach(([cls, lbl]) => { const d = el("span", `v9-speed-leg-dot ${cls}`); d.setAttribute("aria-hidden", "true"); addItem(d, lbl); });
    addSep();
    const sc = el("span", "v9-speed-leg-item v9-ts-leg-item");
    sc.appendChild(makePuck("is-span-center", sl)); sc.appendChild(document.createTextNode("span center")); foot.appendChild(sc);
    const lmh = el("span", "v9-speed-leg-item v9-ts-leg-item");
    [["is-low", "L"], ["is-med", "M"], ["is-high", "H"]].forEach(([cls, lbl]) => lmh.appendChild(makePuck(cls, lbl)));
    lmh.appendChild(document.createTextNode("L-M-H")); foot.appendChild(lmh);
    if (state.showTrajectories) {
      addSep();
      const tr = el("span", "v9-speed-leg-item v9-ts-leg-item v9-ts-leg-trend"); tr.title = `Trajectory pucks from ${sl} to 7d to 5h`;
      tr.appendChild(makePuck("is-span", sl));
      tr.appendChild(el("span", "v9-ts-leg-dash")).setAttribute("aria-hidden", "true");
      tr.appendChild(makePuck("is-7d", "7d"));
      tr.appendChild(el("span", "v9-ts-leg-arrow")).setAttribute("aria-hidden", "true");
      tr.appendChild(makePuck("is-5h", "5h"));
      tr.appendChild(el("span", "v9-ts-leg-lbl", `${sl} \u2192 7d \u2192 5h`)); foot.appendChild(tr);
    }
    if (untimedPresent) { addSep(); addSw({ display: "inline-block", inlineSize: "7px", blockSize: "7px", borderRadius: "999px", background: "var(--bg-surface)", border: "1.4px solid var(--text-muted)" }, "Untimed (bottom rail)"); }
    if (state.showRework) { addSep(); addSw({ display: "inline-block", inlineSize: "8px", blockSize: "8px", borderRadius: "999px", background: "transparent", border: "1.8px solid var(--ts-retry, #C2410C)" }, "Rework"); }
    if (effDim === "subagents" && state.showLimits) { addSep(); addSw({ display: "inline-block", inlineSize: "8px", blockSize: "8px", clipPath: "polygon(50% 0%, 0% 100%, 100% 100%)", background: "var(--ts-limit, #334155)" }, "Target limit"); }
    if (effDim === "models" && state.showDeprecated && depCount > 0) { addSep(); const b = el("span", "v9-speed-dep-badge", "dep"); b.setAttribute("aria-hidden", "true"); addItem(b, "deprecated"); }
    foot.appendChild(el("span", "v9-lg-hint", "Tap row or lane to solo"));
    return foot;
  }

  function renderPlot(onlyOnResize) {
    if (!domRefs || !cachedCtx) return;
    const { shell } = domRefs, { tableRows, baseRowByKey, effDim, bundle, depCtx, colorByKey, runsMap, scatterPending, zones } = cachedCtx;
    const rawW = shell.clientWidth || shell.getBoundingClientRect?.().width || 0;
    const cs = rawW > 0 && typeof root.getComputedStyle === "function" ? root.getComputedStyle(shell) : null;
    const padX = cs ? (parseFloat(cs.paddingLeft) || 0) + (parseFloat(cs.paddingRight) || 0) : 0;
    const w = Math.max(0, Math.round(rawW - padX));
    if (onlyOnResize && Math.abs(w - lastPlotW) < 2) return;
    lastPlotW = w;
    const swimlaneRows = getSwimlaneRows(tableRows, effDim, baseRowByKey);
    const drawPlot = V9.TaskSizeTypical?.renderSwimlaneScatter || V9.TaskSizeTypical?.render;
    drawPlot?.(shell, swimlaneRows, {
      dim: effDim, effortMode: state.effortMode, bundle, depCtx, colorByKey, runsMap, devMode: state.devMode,
      showZones: state.showZones, showEnvelope: state.showEnvelope, showTrajectories: state.showTrajectories, showRework: state.showRework, showLimits: state.showLimits,
      zones, focusedKey, onFocus: handleFocus, containerWidth: w || undefined, scatterPending,
    });
  }
  function ensureResizeObserver(cardEl) {
    if (typeof ResizeObserver !== "function" || !cardEl || (observedEl === cardEl && ro)) return;
    if (ro) ro.disconnect();
    observedEl = cardEl;
    ro = new ResizeObserver(() => { if (rafId) cancelAnimationFrame(rafId); rafId = requestAnimationFrame(() => { rafId = 0; renderPlot(true); }); });
    ro.observe(cardEl);
  }

  function render(bundle, actions) {
    lastBundle = bundle; if (actions !== undefined) lastActions = actions;
    const cardEl = getCard(); if (!cardEl || typeof document === "undefined") return;
    const targetPid = resolveTargetPid(bundle, lastActions), scoped = Boolean(targetPid), effDim = resolveDim(scoped);
    const D = V9.TaskSizeData, B = V9.TaskSizeBuckets, sfp = bundle?.speed_first_pass;
    if (sfp !== lastHydratedSfp) { pendingCohortReq.clear(); lastHydratedSfp = sfp || null; }
    const viewData = D?.resolveEnrichedView ? D.resolveEnrichedView(bundle, effDim, { targetPid }) : (B?.resolveViewData ? B.resolveViewData(bundle, effDim, { targetPid }) : { total_runs: 0, rows: [] });
    const allBaseRows = Array.isArray(viewData.rows) ? viewData.rows : [], depCtx = viewData.depCtx || D?.buildDepContext?.(sfp || bundle) || { depCount: 0 };
    const baseRows = D?.filterDeprecated ? D.filterDeprecated(allBaseRows, depCtx, state.showDeprecated, effDim) : allBaseRows;
    const depCount = effDim === "models" ? (D?.filterDeprecated ? allBaseRows.length - D.filterDeprecated(allBaseRows, depCtx, false, effDim).length : allBaseRows.filter((r) => Boolean(r && (r.deprecated || r.is_deprecated || r.is_sunset || r.is_retired || depCtx?.isDepKey?.(r.model_key || r.baseKey || r.key)))).length) : 0;
    const colorByKey = Object.create(null), baseRowByKey = new Map();
    allBaseRows.forEach((r, i) => { const c = D?.getEntityColor ? D.getEntityColor(r, effDim, bundle, depCtx, i) : ""; if (c) { if (r.key) colorByKey[r.key] = c; if (r.baseKey) colorByKey[r.baseKey] = c; } });
    baseRows.forEach((r) => { const bk = String(r?.baseKey || r?.key || "").split("::")[0]; if (bk && !baseRowByKey.has(bk)) baseRowByKey.set(bk, r); });
    const expanded = D?.expandEffortRows ? D.expandEffortRows(baseRows, state.effortMode) : (B?.expandEffortRows ? B.expandEffortRows(baseRows, state.effortMode) : baseRows);
    const tableRows = expanded.map((r, i) => { const c = colorByKey[r.key] || colorByKey[r.baseKey] || (D?.getEntityColor ? D.getEntityColor(r, effDim, bundle, depCtx, i) : ""); if (c && r.key) colorByKey[r.key] = c; return c ? Object.assign({}, r, { color: c }) : r; });
    const totalRuns = effDim === "models" && allBaseRows.length > baseRows.length ? baseRows.reduce((s, r) => s + (Number(r.runs) || 0), 0) : (Number(viewData.total_runs) || 0);
    if (focusedKey && !tableRows.some((r) => r.key === focusedKey || r.baseKey === focusedKey)) focusedKey = "";
    const runsMap = D?.buildCohortRunsMap?.(bundle, effDim, { targetPid: scoped ? targetPid : "", depFilter: effDim === "models" && !state.showDeprecated ? depCtx : null, effortMode: state.effortMode });
    const scatterPending = Boolean(sfp && (!runsMap || runsMap.size === 0) && (sfp.scatter_deferred || sfp.cohortSlices) && (!Array.isArray(sfp.scatter_runs) || sfp.scatter_runs.length === 0) && totalRuns > 0 && !sfp._scatter_loaded);
    const zones = Array.isArray(viewData.zones) ? viewData.zones : [];
    cachedCtx = { tableRows, baseRowByKey, colorByKey, effDim, scoped, bundle, depCtx, runsMap, scatterPending, zones };

    const { head, title, sub } = buildHeader(totalRuns, tableRows.length, effDim, scoped);
    if (totalRuns <= 0 && allBaseRows.length === 0) {
      domRefs = null; const empty = el("div", "v9-speed-empty", (DIM_META[effDim] || DIM_META.subagents)[2]); empty.setAttribute("role", "status");
      setChildren(cardEl, head, empty); V9.PlotHelp?.attach?.("task_size", title); ensureResizeObserver(cardEl); return;
    }
    const sl = resolveSpanLetter(bundle);
    const shell = el("div", "v9-speed-plot-shell"), bridgeBar = buildBridgeBar(effDim, depCount, sl), tableHost = el("div", "v9-ts-table-host");
    shell.id = "v9TsPlotShell"; domRefs = { shell, bridgeBar, tableHost, sub }; syncClearSoloBtn();
    setChildren(cardEl, head, shell, bridgeBar, tableHost, buildFooterLegend(effDim, depCount, hasUntimedRuns(viewData, tableRows, runsMap), sl));
    V9.PlotHelp?.attach?.("task_size", title); renderPlot(false);

    const onOtherChanged = (next) => {
      expandedOther = typeof next === "boolean" ? next : !expandedOther; sub.textContent = formatSubText(totalRuns, tableRows.length, effDim);
      if (!expandedOther && focusedKey && !getSwimlaneRows(tableRows, effDim, baseRowByKey).some((r) => r.key === focusedKey || r.baseKey === focusedKey)) { focusedKey = ""; syncClearSoloBtn(); V9.TaskSizeTable?.updateFocus?.(tableHost, focusedKey); }
      renderPlot(false);
    };
    let cbRan = false;
    V9.TaskSizeTable?.renderTable?.(tableHost, tableRows, {
      dim: effDim, effortMode: state.effortMode, showDeprecated: state.showDeprecated, expandedOther, baseRows, baseRowByKey,
      onToggleOther: (next) => { cbRan = true; onOtherChanged(next); }, onSortChange: () => renderPlot(false),
      focusedKey, onFocus: handleFocus, colorByKey, actions: lastActions, bundle, depCtx,
    });
    tableHost.addEventListener("click", (ev) => {
      if (!ev.target?.closest?.("[data-sub-other-toggle], [data-proj-other-toggle]")) return;
      cbRan = false;
      queueMicrotask(() => { if (!cbRan) { const b = tableHost.querySelector("[data-sub-other-toggle], [data-proj-other-toggle]"); if (b) onOtherChanged(b.getAttribute("aria-expanded") === "true"); } });
    }, true);
    if (scatterPending && typeof V9.hydrateScatterCohort === "function" && !pendingCohortReq.has(effDim)) {
      pendingCohortReq.add(effDim);
      try { Promise.resolve(V9.hydrateScatterCohort(effDim)).catch(() => { pendingCohortReq.delete(effDim); }); } catch (_e) { pendingCohortReq.delete(effDim); }
    }
    ensureResizeObserver(cardEl);
  }

  function onScatterHydrated(cohort) {
    if (typeof cohort === "string" && cohort.trim() === "billing") return;
    const b = (V9.state && V9.state.bundle) || lastBundle;
    if (b && getCard()) render(b, lastActions);
  }
  function reset() {
    if (ro) { ro.disconnect(); ro = null; }
    if (rafId) { cancelAnimationFrame(rafId); rafId = 0; }
    observedEl = null; domRefs = null; cachedCtx = null; lastBundle = null; lastActions = null; lastHydratedSfp = null;
    pendingCohortReq.clear(); focusedKey = ""; expandedOther = false; lastPlotW = 0;
    V9.TaskSizeTypical?.hideTooltip?.(); V9.TaskSizeLanes?.hideTooltip?.();
    const cardEl = getCard(); if (cardEl) cardEl.textContent = "";
  }

  V9.TaskSizeCard = { render, reset, getState, onScatterHydrated };
})();
