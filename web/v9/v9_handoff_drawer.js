/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 — Slide-Out Handoff Reader Drawer & Keyboard/Focus Controller */
(() => {
  "use strict";
  const root = typeof window !== "undefined" ? window : globalThis;
  const V9 = (root.AgyV9 = root.AgyV9 || root.V9 || {});
  if (!root.V9) root.V9 = V9;

  const detailCache = new Map(), inflightKeys = new Set(), failedKeys = new Set();
  let fetchGen = 0;
  const st = {
    open: false, selectedId: "", ticket: null, tickets: [], index: -1,
    shellEl: null, mainEl: null, drawerEl: null, scrimEl: null, triggerEl: null,
    callbacks: {}, keyBound: false, resizeBound: false,
  };

  function el(tag, clsOrAttrs, text, kids) {
    const node = document.createElement(tag);
    if (typeof clsOrAttrs === "string") { if (clsOrAttrs) node.className = clsOrAttrs; }
    else if (clsOrAttrs && typeof clsOrAttrs === "object") {
      Object.keys(clsOrAttrs).forEach((k) => {
        const v = clsOrAttrs[k];
        if (k === "class") node.className = String(v || "");
        else if (k === "value") node.setAttribute(k, String(v ?? ""));
        else if (v !== undefined && v !== null && v !== false && v !== "") node.setAttribute(k, v === true ? "" : String(v));
      });
    }
    if (text !== undefined && text !== null) node.textContent = String(text);
    if (Array.isArray(kids)) kids.forEach((k) => { if (k) node.appendChild(k); });
    return node;
  }

  const clearNode = (node) => { while (node && node.firstChild) node.removeChild(node.firstChild); };
  const setHidden = (node, hide) => { if (!node) return; node.hidden = Boolean(hide); if (hide) node.setAttribute("hidden", ""); else node.removeAttribute("hidden"); };
  const getTicketId = (t, idx = 0) => String((t && (t.handoff_id || t.ticket_id || t.id)) || `handoff-${idx}`).trim();
  const normalizeStatus = (raw) => String(raw || "STAGED").trim().toUpperCase();
  const formatStatusLabel = (raw) => normalizeStatus(raw).replace(/_/g, " ");
  const getSessionId = (t, d) => String(d?.conversation_id || t?.claimed_by_conversation_id || t?.conversation_id || t?.session_id || t?.target_conversation_id || "").trim();
  const getAuthScope = (appSt = V9.state || {}) => (appSt.demoMode ? "demo" : ((typeof V9.isLiveAuthenticated === "function" ? V9.isLiveAuthenticated() : Boolean(appSt.sessionUnlocked || appSt.passphrase)) ? "live" : "anon"));
  const getCacheKey = (t, hid) => `${getAuthScope()}:${fetchGen}|${hid}|${String(t?.updated_at || "")}`;

  function isMobileViewport() {
    const w = Number(root.innerWidth || (typeof document !== "undefined" && document.documentElement?.clientWidth) || 0);
    if (Number.isFinite(w) && w > 0) return w < 820;
    const mql = typeof root.matchMedia === "function" ? root.matchMedia("(max-width: 819px)") : null;
    return Boolean(mql && mql.matches);
  }

  const HIGHER_OVERLAY_SEL = "dialog[open], #v9PoolPopover:not(.hidden), #v9NoticePopover:not(.hidden), #v9PeriodPopover:not(.hidden)";
  function isHigherOverlayOpen() {
    if (typeof document === "undefined") return false;
    if (document.querySelector?.(HIGHER_OVERLAY_SEL)) return true;
    return ["v9PoolPopover", "v9NoticePopover", "v9PeriodPopover"].some((id) => {
      const n = document.getElementById?.(id);
      return Boolean(n && !n.hidden && !n.hasAttribute?.("hidden") && !n.classList?.contains?.("hidden"));
    });
  }

  const FOCUSABLE_QUERY = "button, a[href], input, select, textarea, summary, [tabindex]";
  function isFocusableNode(node) {
    if (!node) return false;
    const tag = String(node.tagName || "").toUpperCase();
    if (node.disabled || node.hasAttribute?.("disabled")) return false;
    if (tag === "INPUT" && String(node.getAttribute?.("type") || "").toLowerCase() === "hidden") return false;
    if (node.getAttribute?.("tabindex") === "-1") return false;
    if (node.hidden || node.hasAttribute?.("hidden") || node.classList?.contains?.("hidden")) return false;
    if (typeof root.getComputedStyle === "function") { const cs = root.getComputedStyle(node); if (cs && (cs.display === "none" || cs.visibility === "hidden")) return false; }
    else if (node.offsetParent === null) return false;
    let cur = node.parentNode;
    while (cur && cur !== st.drawerEl) {
      if (cur.hidden || cur.hasAttribute?.("hidden") || cur.classList?.contains?.("hidden")) return false;
      if (String(cur.tagName || "").toUpperCase() === "DETAILS" && !cur.open && tag !== "SUMMARY") return false;
      cur = cur.parentNode;
    }
    return true;
  }
  const getDrawerFocusables = () => (!st.drawerEl || typeof st.drawerEl.querySelectorAll !== "function")
    ? [] : Array.from(st.drawerEl.querySelectorAll(FOCUSABLE_QUERY) || []).filter(isFocusableNode);

  function resolveShellAndMain(opts) {
    const o = opts && typeof opts === "object" ? opts : {};
    const hostEl = o.hostEl || (typeof document !== "undefined" ? document.getElementById("v9HandoffsHost") : null);
    const shellEl = o.shellEl || st.shellEl || hostEl?.querySelector?.(".v9-ws-relays-shell") || (typeof document !== "undefined" ? document.querySelector?.(".v9-handoffs-shell") : null);
    const mainEl = o.mainEl || st.mainEl || shellEl?.querySelector?.(".v9-ws-relays-main") || null;
    return { shellEl, mainEl };
  }

  function focusDrawerTarget(preferredSelector) {
    if (!st.drawerEl) return;
    const list = Array.isArray(preferredSelector) ? preferredSelector : [preferredSelector, "[data-handoff-close]", "#v9HandoffDrawerTitle"];
    for (const sel of list.filter(Boolean)) {
      const target = st.drawerEl.querySelector?.(sel);
      if (target && !target.disabled && typeof target.focus === "function") { target.focus(); return; }
    }
    st.drawerEl.focus?.();
  }

  function syncViewportA11y() {
    const mobile = Boolean(st.open && isMobileViewport());
    if (st.drawerEl) st.drawerEl.setAttribute("aria-modal", mobile ? "true" : "false");
    if (st.mainEl) { st.mainEl.inert = mobile; if (mobile) st.mainEl.setAttribute("inert", ""); else st.mainEl.removeAttribute?.("inert"); }
    if (st.scrimEl) { setHidden(st.scrimEl, !mobile); st.scrimEl.classList?.toggle?.("is-open", mobile); }
    if (mobile && st.drawerEl) {
      const act = typeof document !== "undefined" ? document.activeElement : null;
      const inMain = Boolean(act && st.mainEl && typeof st.mainEl.contains === "function" && st.mainEl.contains(act));
      const inDrawer = Boolean(act && typeof st.drawerEl.contains === "function" && st.drawerEl.contains(act));
      if (!act || inMain || !inDrawer) focusDrawerTarget("[data-handoff-close]");
    }
  }

  function onGlobalKeyDown(ev) {
    if (!st.open || !ev) return;
    if (ev.key === "Escape") { if (isHigherOverlayOpen()) return; ev.preventDefault?.(); ev.stopPropagation?.(); close({ restoreFocus: true }); return; }
    if (ev.key === "Tab" && isMobileViewport() && st.drawerEl) {
      const items = getDrawerFocusables();
      if (!items.length) { ev.preventDefault?.(); st.drawerEl.focus?.(); return; }
      const first = items[0], last = items[items.length - 1], active = typeof document !== "undefined" ? document.activeElement : null;
      const inDrawer = Boolean(active && st.drawerEl.contains?.(active));
      if (ev.shiftKey) { if (!inDrawer || active === first || items.indexOf(active) < 0) { ev.preventDefault?.(); last.focus?.(); } }
      else if (!inDrawer || active === last || items.indexOf(active) < 0) { ev.preventDefault?.(); first.focus?.(); }
    }
  }
  function onViewportResize() { if (st.open) syncViewportA11y(); }

  function bindGlobalListeners(bind) {
    if (typeof document !== "undefined" && typeof document.addEventListener === "function") {
      if (bind && !st.keyBound) { document.addEventListener("keydown", onGlobalKeyDown); st.keyBound = true; }
      else if (!bind && st.keyBound) { document.removeEventListener("keydown", onGlobalKeyDown); st.keyBound = false; }
    }
    if (typeof root.addEventListener === "function") {
      if (bind && !st.resizeBound) { root.addEventListener("resize", onViewportResize); st.resizeBound = true; }
      else if (!bind && st.resizeBound) { root.removeEventListener("resize", onViewportResize); st.resizeBound = false; }
    }
  }

  function ensureShellNodes(shellEl) {
    if (!shellEl || typeof document === "undefined" || typeof document.createElement !== "function") return;
    if (!st.scrimEl) {
      st.scrimEl = el("div", { class: "v9-ws-relay-scrim v9-ho-scrim", "aria-hidden": "true" });
      setHidden(st.scrimEl, true); st.scrimEl.addEventListener("click", () => close({ restoreFocus: true }));
    }
    if (!st.drawerEl) {
      st.drawerEl = el("aside", { id: "v9HandoffDrawer", class: "v9-ws-relay-drawer v9-ho-drawer", role: "dialog", "aria-labelledby": "v9HandoffDrawerTitle", "aria-modal": "false", tabindex: "-1" });
      setHidden(st.drawerEl, true);
      st.drawerEl.addEventListener("keydown", (ev) => { if (ev && ev.key === "Escape") { if (isHigherOverlayOpen()) return; ev.preventDefault?.(); ev.stopPropagation?.(); close({ restoreFocus: true }); } });
    }
    if (st.scrimEl.parentNode !== shellEl) shellEl.appendChild(st.scrimEl);
    if (st.drawerEl.parentNode !== shellEl) shellEl.appendChild(st.drawerEl);
  }

  async function copyString(text, label) {
    const val = String(text || ""); if (!val) return false;
    if (typeof V9.copyText === "function" && await V9.copyText(val, label || "Copied")) return true;
    try { await root.navigator?.clipboard?.writeText?.(val); V9.showToast?.(label || "Copied"); return true; } catch (_e) { return false; }
  }

  function buildFallbackRunPrompt(ticket) {
    const hid = getTicketId(ticket, 0), title = String(ticket?.title || hid).trim(), status = normalizeStatus(ticket?.status);
    const ws = String(ticket?.project_name || ticket?.repo_slug || ticket?.project_id || "workspace").trim();
    const summary = String(ticket?.summary || ticket?.notes || ticket?.wave_label || ticket?.task || ticket?.gotchas || "").trim();
    return `Continue handoff ${hid}: ${title} (workspace: ${ws})\nStatus: ${status}${summary ? `\n\n${summary}` : ""}`;
  }

  function buildDetailSkeleton(ticket, opts) {
    const isDemo = Boolean(opts?.demoMode), isFailed = Boolean(opts?.failed);
    const hid = getTicketId(ticket, 0), title = String(ticket?.title || hid || "Handoff Ticket").trim(), status = normalizeStatus(ticket?.status);
    const projName = String(ticket?.project_name || ticket?.repo_slug || ticket?.project_id || "workspace").trim();
    const execMode = String(ticket?.execution_mode || "plan").trim().toLowerCase(), handoffMode = String(ticket?.handoff_mode || "intent").trim().toLowerCase();
    const effort = String(ticket?.effort || (execMode === "fast" ? "medium" : "high")).trim().toLowerCase();
    const model = String(ticket?.model || (execMode === "fast" ? "Gemini 4 Hydrogen" : "Gemini 4 Carbon")).trim();
    const ownGoal = String(ticket?.user_goal_and_why || ticket?.summary || ticket?.task || ticket?.wave_label || "").trim();
    const ownSees = String(ticket?.what_user_sees || ticket?.gotchas || ticket?.notes || "").trim();
    const goal = ownGoal || (isDemo ? `Complete handoff ${hid} for ${projName}.` : (isFailed ? "Detailed brief unavailable right now." : "Loading handoff brief\u2026"));
    const sees = ownSees || (isDemo ? `Review ${title} in ${projName} (${formatStatusLabel(status)}).` : "");
    return {
      handoff_id: hid, title, status, project_id: String(ticket?.project_id || "").trim(), project_name: projName,
      repo_slug: String(ticket?.repo_slug || "").trim(), conversation_id: getSessionId(ticket),
      workflow_ids: Array.isArray(ticket?.workflow_ids) ? ticket.workflow_ids : [],
      launch_card: {
        model, effort, execution_mode: execMode, handoff_mode: handoffMode, pool: String(ticket?.pool || "Gemini IDE Pool").trim(),
        posture: String(ticket?.posture || ticket?.session_mode || "Open a New IDE Chat").trim(),
        headline: String(ticket?.wave_label || ticket?.priority || `${execMode.toUpperCase()} \u00b7 ${handoffMode}`).trim(),
        reason: String(ticket?.launch_reason || ticket?.notes || "").trim(),
      },
      user_goal_and_why: goal, what_user_sees: sees,
      brief_markdown: (ownGoal || ownSees) ? `## User Goal & Why\n\n${goal}${sees ? `\n\n## What the User Sees\n\n${sees}` : ""}` : "",
      run_prompt: buildFallbackRunPrompt(ticket),
    };
  }

  function triggerLiveDetailFetch(ticket, hid, cacheKey) {
    if (inflightKeys.has(cacheKey) || typeof V9.apiFetch !== "function") return;
    const reqGen = fetchGen;
    inflightKeys.add(cacheKey);
    Promise.resolve(V9.apiFetch(`/web/api/handoffs/detail?handoff_id=${encodeURIComponent(hid)}`)).then((res) => {
      if (reqGen !== fetchGen || V9.state?.demoMode) return;
      const d = (res && res.detail && typeof res.detail === "object") ? res.detail : (res && typeof res === "object" && res.handoff_id ? res : null);
      if (d) { failedKeys.delete(cacheKey); detailCache.set(cacheKey, d); }
      else failedKeys.add(cacheKey);
    }).catch((err) => {
      if (reqGen !== fetchGen || V9.state?.demoMode) return;
      if (err && (err.status === 401 || err.status === 403)) { V9.handleUnauthorized?.(err.message || "Unlock Studio to inspect handoff details."); return; }
      failedKeys.add(cacheKey);
    }).finally(() => {
      if (reqGen !== fetchGen) return;
      inflightKeys.delete(cacheKey);
      if (st.open && st.selectedId === hid && getCacheKey(st.ticket, st.selectedId) === cacheKey) renderDrawerContent("");
    });
  }

  function resolveDetailState(ticket) {
    const hid = getTicketId(ticket, Math.max(0, st.index)), cacheKey = getCacheKey(ticket, hid), appSt = V9.state || {};
    if (!appSt.demoMode && typeof V9.apiFetch === "function") {
      if (detailCache.has(cacheKey)) return { loading: false, detail: detailCache.get(cacheKey) };
      if (failedKeys.has(cacheKey)) return { loading: false, detail: buildDetailSkeleton(ticket, { demoMode: false, failed: true }) };
      triggerLiveDetailFetch(ticket, hid, cacheKey);
      return { loading: true, detail: buildDetailSkeleton(ticket, { demoMode: false, failed: false }) };
    }
    if (detailCache.has(cacheKey)) return { loading: false, detail: detailCache.get(cacheKey) };
    const synth = buildDetailSkeleton(ticket, { demoMode: Boolean(appSt.demoMode) });
    if (!appSt.demoMode) return { loading: false, detail: synth };
    const demoFn = V9.DemoDocs?.getDemoHandoffDetail, out = typeof demoFn === "function" ? demoFn(ticket) : null;
    if (out && typeof out.then === "function" && !inflightKeys.has(cacheKey)) {
      const reqGen = fetchGen;
      inflightKeys.add(cacheKey);
      out.then((res) => {
        if (reqGen === fetchGen && V9.state?.demoMode && res && typeof res === "object") {
          detailCache.set(cacheKey, Object.assign({}, synth, res, { launch_card: Object.assign({}, synth.launch_card, res.launch_card || {}) }));
        }
      }).catch(() => {}).finally(() => {
        if (reqGen !== fetchGen) return;
        inflightKeys.delete(cacheKey);
        if (st.open && st.selectedId === hid && getCacheKey(st.ticket, st.selectedId) === cacheKey) renderDrawerContent("");
      });
    } else if (out && typeof out === "object" && typeof out.then !== "function") {
      const merged = Object.assign({}, synth, out, { launch_card: Object.assign({}, synth.launch_card, out.launch_card || {}) });
      detailCache.set(cacheKey, merged);
      return { loading: false, detail: merged };
    }
    return { loading: false, detail: synth };
  }

  function appendInlineNodes(parent, text) {
    const raw = String(text || ""), re = /(`[^`]+`|\*\*[^*]+\*\*)/g;
    let last = 0, m;
    while ((m = re.exec(raw)) !== null) {
      if (m.index > last) parent.appendChild(document.createTextNode(raw.slice(last, m.index)));
      const tok = m[0];
      if (tok.startsWith("`") && tok.endsWith("`")) parent.appendChild(el("code", "v9-ws-notes-code-chip v9-ho-inline-code", tok.slice(1, -1)));
      else if (tok.startsWith("**") && tok.endsWith("**")) parent.appendChild(el("strong", "", tok.slice(2, -2)));
      else parent.appendChild(document.createTextNode(tok));
      last = re.lastIndex;
    }
    if (last < raw.length) parent.appendChild(document.createTextNode(raw.slice(last)));
  }

  function renderMarkdownBlocks(mdText) {
    const frag = document.createDocumentFragment(), lines = String(mdText || "").replace(/\r\n?/g, "\n").split("\n");
    let i = 0;
    while (i < lines.length) {
      const trimmed = lines[i].trim();
      if (!trimmed) { i += 1; continue; }
      if (/^(```|~~~)/.test(trimmed)) {
        const fence = trimmed.slice(0, 3), codeLines = []; i += 1;
        while (i < lines.length && !lines[i].trim().startsWith(fence)) { codeLines.push(lines[i]); i += 1; }
        if (i < lines.length) i += 1;
        frag.appendChild(el("pre", { class: "v9-ws-notes-code", tabindex: "0" }, null, [el("code", "", codeLines.join("\n"))])); continue;
      }
      const hm = /^(#{1,6})\s+(.+?)\s*#*$/.exec(trimmed);
      if (hm) { const hNode = el(hm[1].length >= 4 ? "h5" : "h4", "v9-ho-md-h"); appendInlineNodes(hNode, hm[2]); frag.appendChild(hNode); i += 1; continue; }
      if (/^[-*+]\s+/.test(trimmed) || /^\d+[.)]\s+/.test(trimmed)) {
        const ordered = /^\d+[.)]\s+/.test(trimmed), listEl = el(ordered ? "ol" : "ul", "v9-ho-md-list"), itemRe = ordered ? /^\d+[.)]\s+(.*)$/ : /^[-*+]\s+(.*)$/;
        while (i < lines.length) {
          const im = itemRe.exec(lines[i].trim()); if (!im) break;
          const li = el("li", "v9-ho-md-li"); appendInlineNodes(li, im[1]); listEl.appendChild(li); i += 1;
        }
        frag.appendChild(listEl); continue;
      }
      const paraLines = [];
      while (i < lines.length) {
        const t = lines[i].trim();
        if (!t || /^(```|~~~)/.test(t) || /^#{1,6}\s+/.test(t) || /^[-*+]\s+/.test(t) || /^\d+[.)]\s+/.test(t)) break;
        paraLines.push(t); i += 1;
      }
      const pNode = el("p", "v9-ws-notes-prose"); appendInlineNodes(pNode, paraLines.join(" ")); frag.appendChild(pNode);
    }
    return frag;
  }

  function buildDrawerHeader(ticket, detail) {
    const total = Array.isArray(st.tickets) ? st.tickets.length : 0, hid = getTicketId(ticket, Math.max(0, st.index));
    const status = normalizeStatus(detail?.status || ticket.status), projName = String(detail?.project_name || ticket.project_name || ticket.repo_slug || ticket.project_id || "").trim();
    const tsTxt = typeof st.callbacks.fmtTs === "function"
      ? st.callbacks.fmtTs(ticket.updated_ts || detail?.updated_at || ticket.updated_at || ticket.created_at || ticket.ts, detail?.relative_age || ticket.relative_age || ticket.age || "")
      : String(detail?.relative_age || ticket.relative_age || ticket.age || "");
    const prevBtn = el("button", { type: "button", class: "v9-card-action-btn", "data-handoff-prev": "true", "aria-label": "Previous handoff" }, "Previous");
    prevBtn.disabled = st.index <= 0; if (prevBtn.disabled) prevBtn.setAttribute("disabled", ""); prevBtn.addEventListener("click", () => stepTicket(-1, "[data-handoff-prev]"));
    const nextBtn = el("button", { type: "button", class: "v9-card-action-btn", "data-handoff-next": "true", "aria-label": "Next handoff" }, "Next");
    nextBtn.disabled = st.index < 0 || st.index >= total - 1; if (nextBtn.disabled) nextBtn.setAttribute("disabled", ""); nextBtn.addEventListener("click", () => stepTicket(1, "[data-handoff-next]"));
    const closeBtn = el("button", { type: "button", class: "v9-card-action-btn", "data-handoff-close": "true", "aria-label": "Close Handoff Reader" }, "Close");
    closeBtn.addEventListener("click", () => close({ restoreFocus: true }));
    const statusBadge = el("span", { class: "v9-ws-notes-badge v9-ho-status-tag", "data-status": status, "data-tone": /^(COMPLETED|SUPERSEDED)$/.test(status) ? "muted" : "neutral" }, formatStatusLabel(status));
    return el("header", "v9-ws-relay-drawer-hdr", null, [
      el("div", "v9-ws-relay-drawer-top", null, [
        el("h2", { id: "v9HandoffDrawerTitle", class: "v9-ws-relay-drawer-title", tabindex: "-1" }, detail?.title || ticket.title || hid || "Handoff Ticket"),
        el("div", "v9-ws-relay-drawer-nav", null, [prevBtn, nextBtn, closeBtn]),
      ]),
      el("div", "v9-ws-relay-drawer-meta", null, [
        statusBadge, hid ? el("code", "v9-ws-notes-code-chip v9-ho-id-chip", hid) : null,
        projName ? el("span", "v9-ws-notes-route v9-ho-proj-name", projName) : null, tsTxt ? el("span", "v9-ws-notes-age", tsTxt) : null,
      ]),
    ]);
  }

  function buildDrawerActionBar(ticket, detail) {
    const cb = st.callbacks, sid = getSessionId(ticket, detail);
    const hasProj = Boolean(String(detail?.project_id || ticket.project_id || ticket.repo_slug || ticket.project_name || "").trim());
    const promptTxt = String(detail?.run_prompt || ticket.run_prompt || "").trim() || buildFallbackRunPrompt(ticket);
    const briefTxt = String(detail?.brief_markdown || "").trim()
      || [detail?.user_goal_and_why, detail?.what_user_sees].filter(Boolean).join("\n\n") || String(ticket.summary || ticket.notes || ticket.title || "").trim();
    const copyPromptBtn = el("button", { type: "button", class: "v9-card-action-btn", "data-handoff-action": "copy-prompt" }, "Copy Run Prompt");
    copyPromptBtn.addEventListener("click", () => { if (detail?.run_prompt) copyString(promptTxt, "Copied run prompt"); else if (typeof cb.onCopyPrompt === "function") cb.onCopyPrompt(ticket); else copyString(promptTxt, "Copied run prompt"); });
    const copyBriefBtn = el("button", { type: "button", class: "v9-card-action-btn", "data-handoff-action": "copy-brief" }, "Copy Brief");
    copyBriefBtn.addEventListener("click", () => { if (typeof cb.onCopyBrief === "function") cb.onCopyBrief(briefTxt); else copyString(briefTxt, "Copied brief"); });
    const openDocsBtn = el("button", { type: "button", class: "v9-card-action-btn", "data-handoff-action": "open-docs" }, "Open Docs");
    if (!sid && !hasProj) { openDocsBtn.disabled = true; openDocsBtn.setAttribute("disabled", ""); }
    else openDocsBtn.addEventListener("click", () => { if (typeof cb.onOpenDocs === "function") cb.onOpenDocs(ticket, sid); else V9.HandoffsView?.openTicketDocs?.(ticket, sid); });
    return el("div", "v9-ws-relay-actions", null, [copyPromptBtn, copyBriefBtn, openDocsBtn]);
  }

  function buildLaunchCardSection(ticket, detail, loading) {
    const lc = detail?.launch_card && typeof detail.launch_card === "object" ? detail.launch_card : {};
    const modeParts = [lc.ide_mode || lc.execution_mode || ticket.execution_mode, lc.handoff_mode || ticket.handoff_mode].filter(Boolean);
    const kvItems = [
      ["Model", String(lc.model || "Gemini 4 Carbon")], ["Effort", String(lc.effort || "high")],
      ["Mode", modeParts.join(" \u00b7 ") || "plan"], ["Pool", String(lc.pool || "Gemini IDE Pool")],
      ["Posture", String(lc.posture || lc.session_mode || lc.worktree_mode || "New IDE Chat")],
    ].map(([k, v]) => el("div", "v9-ho-launch-kv", null, [el("dt", "v9-ho-launch-k", k), el("dd", "v9-ho-launch-v", v)]));
    const noteText = String(lc.reason || lc.text || "").trim();
    return el("section", "v9-ws-notes-sec v9-ho-launch-card", null, [
      el("div", "v9-ws-notes-sec-hdr", null, [el("h3", "v9-ws-notes-sec-lbl", "Launch Card"), lc.headline ? el("span", "v9-ws-notes-age", String(lc.headline)) : null]),
      loading ? el("p", "v9-ho-launch-loading v9-ws-notes-age", "Loading handoff details\u2026") : null,
      el("dl", "v9-ho-launch-grid", null, kvItems),
      noteText ? el("p", "v9-ws-notes-prose v9-ho-launch-note", noteText) : null,
    ]);
  }

  function buildDrawerBody(ticket, detail, loading) {
    const goalText = String(detail?.user_goal_and_why || ticket.summary || ticket.task || "No goal details recorded.").trim();
    const seesText = String(detail?.what_user_sees || ticket.gotchas || ticket.notes || "No preview notes recorded.").trim();
    const wfIds = (Array.isArray(detail?.workflow_ids) && detail.workflow_ids.length ? detail.workflow_ids : (Array.isArray(ticket.workflow_ids) ? ticket.workflow_ids : [])).map((w) => String(w || "").trim()).filter(Boolean);
    const goalSec = el("section", "v9-ws-notes-sec v9-ho-sec", null, [el("h3", "v9-ws-notes-sec-lbl", "User Goal & Why")]);
    goalSec.appendChild(renderMarkdownBlocks(goalText));
    const seesSec = el("section", "v9-ws-notes-sec v9-ho-sec", null, [el("h3", "v9-ws-notes-sec-lbl", "What the User Sees")]);
    seesSec.appendChild(renderMarkdownBlocks(seesText));
    const secs = [buildLaunchCardSection(ticket, detail, loading), goalSec, seesSec];
    if (wfIds.length) {
      secs.push(el("section", "v9-ws-notes-sec v9-ho-wf-footer", null, [
        el("h3", "v9-ws-notes-sec-lbl", "Workflows"),
        el("div", "v9-ws-notes-badges", null, wfIds.map((wf) => el("span", { class: "v9-ws-notes-badge", "data-tone": "muted" }, wf))),
      ]));
    }
    return el("div", "v9-ws-relay-drawer-body", null, secs);
  }

  function resolveFocusedSelector() {
    if (typeof document === "undefined" || !st.drawerEl) return "";
    const act = document.activeElement;
    if (!act || (typeof st.drawerEl.contains === "function" && !st.drawerEl.contains(act))) return "";
    if (act.getAttribute?.("data-handoff-prev")) return "[data-handoff-prev]";
    if (act.getAttribute?.("data-handoff-next")) return "[data-handoff-next]";
    if (act.getAttribute?.("data-handoff-close")) return "[data-handoff-close]";
    const hoAct = act.getAttribute?.("data-handoff-action");
    return hoAct ? `[data-handoff-action="${hoAct}"]` : "[data-handoff-close]";
  }

  function renderDrawerContent(focusSelector, opts) {
    if (opts && (opts.inboxEmpty || opts.emptyInbox)) { close({ restoreFocus: "empty" }); return; }
    if (!st.drawerEl || !st.ticket) return;
    const activeSelector = focusSelector || resolveFocusedSelector(), { loading, detail } = resolveDetailState(st.ticket);
    clearNode(st.drawerEl);
    st.drawerEl.appendChild(buildDrawerHeader(st.ticket, detail));
    st.drawerEl.appendChild(buildDrawerActionBar(st.ticket, detail));
    st.drawerEl.appendChild(buildDrawerBody(st.ticket, detail, loading));
    if (activeSelector) focusDrawerTarget([activeSelector, "[data-handoff-close]", "#v9HandoffDrawerTitle"]);
  }

  function stepTicket(delta, focusSelector) {
    const nextIdx = st.index + delta;
    if (!Array.isArray(st.tickets) || nextIdx < 0 || nextIdx >= st.tickets.length) return;
    const nextTicket = st.tickets[nextIdx], nextId = getTicketId(nextTicket, nextIdx);
    const nextTrigger = typeof st.callbacks.onSelect === "function" ? st.callbacks.onSelect(nextTicket, nextId, nextIdx) : null;
    st.ticket = nextTicket; st.selectedId = nextId; st.index = nextIdx;
    if (nextTrigger) st.triggerEl = nextTrigger;
    renderDrawerContent(focusSelector || "[data-handoff-close]");
  }

  function applyOpenOpts(opts) {
    const o = opts && typeof opts === "object" && ("ticket" in opts || "tickets" in opts) ? opts : { ticket: opts, tickets: opts ? [opts] : [], index: 0 };
    const { shellEl, mainEl } = resolveShellAndMain(o);
    st.shellEl = shellEl; st.mainEl = mainEl;
    st.tickets = Array.isArray(o.tickets) ? o.tickets : (o.ticket ? [o.ticket] : []);
    st.index = typeof o.index === "number" ? o.index : st.tickets.indexOf(o.ticket);
    if (st.index < 0 && o.selectedId) st.index = st.tickets.findIndex((t, i) => getTicketId(t, i) === String(o.selectedId));
    if (st.index < 0 && o.ticket) st.index = 0;
    st.ticket = o.ticket || (st.index >= 0 ? st.tickets[st.index] : null);
    st.selectedId = String(o.selectedId || (st.ticket ? getTicketId(st.ticket, Math.max(0, st.index)) : ""));
    if (o.triggerEl) st.triggerEl = o.triggerEl;
    ["onSelect", "onCopyPrompt", "onCopyBrief", "onOpenDocs", "onCopy", "fmtTs"].forEach((k) => { if (o[k]) st.callbacks[k] = o[k]; });
  }

  function open(opts) {
    applyOpenOpts(opts);
    if (!st.ticket || !st.shellEl) return false;
    failedKeys.delete(getCacheKey(st.ticket, st.selectedId));
    ensureShellNodes(st.shellEl); st.open = true;
    st.shellEl.classList?.add?.("is-drawer-open"); st.shellEl.setAttribute?.("data-drawer-open", "true");
    setHidden(st.drawerEl, false); st.drawerEl.classList?.add?.("is-open");
    syncViewportA11y(); bindGlobalListeners(true); renderDrawerContent("[data-handoff-close]");
    return true;
  }

  function render(optsOrSelector, extraOpts) {
    if (optsOrSelector && typeof optsOrSelector === "object" && ("tickets" in optsOrSelector || "selectedId" in optsOrSelector || "ticket" in optsOrSelector)) {
      if (!st.open) { const r = resolveShellAndMain(optsOrSelector); if (r.mainEl) { r.mainEl.inert = false; r.mainEl.removeAttribute?.("inert"); } return false; }
      const tickets = Array.isArray(optsOrSelector.tickets) ? optsOrSelector.tickets : st.tickets;
      const targetId = String(optsOrSelector.selectedId !== undefined ? optsOrSelector.selectedId : st.selectedId);
      const idx = targetId ? tickets.findIndex((t, i) => getTicketId(t, i) === targetId) : -1;
      if (idx < 0) { close({ restoreFocus: false }); return false; }
      applyOpenOpts(Object.assign({}, optsOrSelector, { ticket: tickets[idx], tickets, index: idx, selectedId: targetId }));
      ensureShellNodes(st.shellEl); syncViewportA11y(); renderDrawerContent("");
      return true;
    }
    renderDrawerContent(typeof optsOrSelector === "string" ? optsOrSelector : "", extraOpts);
    return Boolean(st.open);
  }

  function close(opts) {
    const restoreFocus = !(opts && opts.restoreFocus === false), prevTrigger = st.triggerEl, shellEl = st.shellEl;
    st.open = false;
    if (shellEl) { shellEl.classList?.remove?.("is-drawer-open"); shellEl.setAttribute?.("data-drawer-open", "false"); }
    if (st.drawerEl) { st.drawerEl.classList?.remove?.("is-open"); setHidden(st.drawerEl, true); }
    syncViewportA11y(); bindGlobalListeners(false);
    if (restoreFocus) {
      const target = shellEl?.querySelector?.(".v9-ho-row.is-selected")
        || (typeof document !== "undefined" ? document.querySelector?.(".v9-ho-row.is-selected") : null)
        || (prevTrigger && prevTrigger.isConnected !== false ? prevTrigger : null);
      target?.focus?.();
    }
  }

  function destroy() {
    fetchGen += 1; close({ restoreFocus: false }); clearNode(st.drawerEl);
    st.drawerEl?.parentNode?.removeChild?.(st.drawerEl); st.scrimEl?.parentNode?.removeChild?.(st.scrimEl);
    detailCache.clear(); inflightKeys.clear(); failedKeys.clear();
    st.selectedId = ""; st.ticket = null; st.tickets = []; st.index = -1;
    st.triggerEl = null; st.shellEl = null; st.mainEl = null; st.drawerEl = null; st.scrimEl = null; st.callbacks = {};
  }

  V9.HandoffDrawer = { open, close, isOpen: () => Boolean(st.open), render, destroy, clearFailed: () => failedKeys.clear() };
})();
