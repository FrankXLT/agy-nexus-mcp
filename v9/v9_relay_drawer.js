/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 — Slide-Out Relay Reader Drawer & Keyboard/Focus Controller */
(() => {
  "use strict";
  const root = typeof window !== "undefined" ? window : globalThis;
  const V9 = (root.AgyV9 = root.AgyV9 || root.V9 || {});
  if (!root.V9) root.V9 = V9;

  const st = {
    open: false, selectedId: "", msg: null, messages: [], index: -1,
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
        else if (v !== undefined && v !== null && v !== "") node.setAttribute(k, String(v));
      });
    }
    if (text !== undefined && text !== null) node.textContent = String(text);
    if (Array.isArray(kids)) kids.forEach((k) => { if (k) node.appendChild(k); });
    return node;
  }

  const clearNode = (node) => { while (node && node.firstChild) node.removeChild(node.firstChild); };
  const setHidden = (node, hide) => { if (!node) return; node.hidden = Boolean(hide); if (hide) node.setAttribute("hidden", ""); else node.removeAttribute("hidden"); };
  const getNoteId = (msg, idx) => String((msg && msg.id) || `note-${idx}`);

  function isMobileViewport() {
    const w = Number(root.innerWidth || (typeof document !== "undefined" && document.documentElement?.clientWidth) || 0);
    if (Number.isFinite(w) && w > 0) return w < 820;
    const mql = typeof root.matchMedia === "function" ? root.matchMedia("(max-width: 819px)") : null;
    return Boolean(mql && mql.matches);
  }
  const isMobileSheet = isMobileViewport;

  const HIGHER_OVERLAY_SEL = "dialog[open], #v9PoolPopover:not(.hidden), #v9NoticePopover:not(.hidden), #v9PeriodPopover:not(.hidden)";
  function isHigherOverlayOpen() {
    if (typeof document === "undefined") return false;
    if (document.querySelector?.(HIGHER_OVERLAY_SEL)) return true;
    return ["v9PoolPopover", "v9NoticePopover", "v9PeriodPopover"].some((id) => {
      const node = document.getElementById?.(id);
      return Boolean(node && !node.hidden && !node.hasAttribute?.("hidden") && !node.classList?.contains?.("hidden"));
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
    if (typeof root.getComputedStyle === "function") {
      const cs = root.getComputedStyle(node);
      if (cs && (cs.display === "none" || cs.visibility === "hidden")) return false;
    } else if (node.offsetParent === null) {
      return false;
    }
    let cur = node.parentNode;
    while (cur && cur !== st.drawerEl) {
      if (cur.hidden || cur.hasAttribute?.("hidden") || cur.classList?.contains?.("hidden")) return false;
      if (String(cur.tagName || "").toUpperCase() === "DETAILS" && !cur.open && tag !== "SUMMARY") return false;
      cur = cur.parentNode;
    }
    return true;
  }

  function getDrawerFocusables() {
    if (!st.drawerEl || typeof st.drawerEl.querySelectorAll !== "function") return [];
    return Array.from(st.drawerEl.querySelectorAll(FOCUSABLE_QUERY) || []).filter(isFocusableNode);
  }

  function resolveShellAndMain(opts) {
    const o = opts && typeof opts === "object" ? opts : {};
    const hostEl = o.hostEl || (typeof document !== "undefined" ? (document.getElementById("v9RelaysHost") || document.getElementById("v9WsNotesPanel")) : null);
    const shellEl = o.shellEl || st.shellEl || hostEl?.querySelector?.(".v9-ws-relays-shell") || (typeof document !== "undefined" ? document.querySelector?.(".v9-ws-relays-shell") : null);
    const mainEl = o.mainEl || st.mainEl || shellEl?.querySelector?.(".v9-ws-relays-main") || null;
    return { shellEl, mainEl };
  }

  function syncViewportA11y() {
    const mobile = Boolean(st.open && isMobileViewport());
    if (st.drawerEl) st.drawerEl.setAttribute("aria-modal", mobile ? "true" : "false");
    if (st.mainEl) {
      st.mainEl.inert = mobile;
      if (mobile) st.mainEl.setAttribute("inert", ""); else st.mainEl.removeAttribute?.("inert");
    }
    if (st.scrimEl) {
      setHidden(st.scrimEl, !mobile);
      st.scrimEl.classList?.toggle?.("is-open", mobile);
    }
    if (mobile && st.drawerEl) {
      const act = typeof document !== "undefined" ? document.activeElement : null;
      const inMain = Boolean(act && st.mainEl && typeof st.mainEl.contains === "function" && st.mainEl.contains(act));
      const inDrawer = Boolean(act && typeof st.drawerEl.contains === "function" && st.drawerEl.contains(act));
      if (!act || inMain || !inDrawer) focusDrawerTarget("[data-relay-close]");
    }
  }

  function onGlobalKeyDown(ev) {
    if (!st.open || !ev) return;
    if (ev.key === "Escape") {
      if (isHigherOverlayOpen()) return;
      ev.preventDefault?.(); ev.stopPropagation?.(); close({ restoreFocus: true });
      return;
    }
    if (ev.key === "Tab" && isMobileSheet() && st.drawerEl) {
      const items = getDrawerFocusables();
      if (!items.length) { ev.preventDefault?.(); st.drawerEl.focus?.(); return; }
      const first = items[0], last = items[items.length - 1];
      const active = typeof document !== "undefined" ? document.activeElement : null;
      const inDrawer = Boolean(active && st.drawerEl.contains?.(active));
      if (ev.shiftKey) {
        if (!inDrawer || active === first || items.indexOf(active) < 0) { ev.preventDefault?.(); last.focus?.(); }
      } else if (!inDrawer || active === last || items.indexOf(active) < 0) {
        ev.preventDefault?.(); first.focus?.();
      }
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
      st.scrimEl = el("div", { class: "v9-ws-relay-scrim", "aria-hidden": "true" });
      setHidden(st.scrimEl, true);
      st.scrimEl.addEventListener("click", () => close({ restoreFocus: true }));
    }
    if (!st.drawerEl) {
      st.drawerEl = el("aside", { id: "v9RelayDrawer", class: "v9-ws-relay-drawer", role: "dialog", "aria-label": "Relay Reader", "aria-modal": "false", tabindex: "-1" });
      setHidden(st.drawerEl, true);
      st.drawerEl.addEventListener("keydown", (ev) => {
        if (ev && ev.key === "Escape") {
          if (isHigherOverlayOpen()) return;
          ev.preventDefault?.(); ev.stopPropagation?.(); close({ restoreFocus: true });
        }
      });
    }
    if (st.scrimEl.parentNode !== shellEl) shellEl.appendChild(st.scrimEl);
    if (st.drawerEl.parentNode !== shellEl) shellEl.appendChild(st.drawerEl);
  }

  function buildReferenceList(refs) {
    const items = (Array.isArray(refs) ? refs : []).filter((r) => r && typeof r === "object").map((r) => {
      const sym = String(r.symbol || "").trim(), status = String(r.symbol_status || "").trim();
      const isStale = Boolean(r.symbol_stale || status === "STALE SYMBOL" || status === "SYMBOL_MISSING");
      return el("li", "v9-ws-notes-ref-item", null, [
        el("div", "v9-ws-notes-ref-main", null, [
          r.repo_commit || r.commit ? el("code", "v9-ws-notes-code-chip", r.repo_commit || r.commit) : null,
          r.path_span || r.path ? el("code", "v9-ws-notes-code-chip", r.path_span || r.path) : null,
          sym ? el("code", "v9-ws-notes-badge", sym.startsWith("#") ? sym : `#${sym}`) : null,
          isStale ? el("span", { class: "v9-ws-notes-badge", "data-tone": "warn" }, String(r.stale_label || "").trim() || "[STALE SYMBOL]") : null,
          r.session_id ? el("span", { class: "v9-ws-notes-badge", "data-tone": "muted" }, r.session_id) : null,
        ]),
        r.note ? el("p", "v9-ws-notes-ref-note", r.note) : null,
      ]);
    });
    return el("section", "v9-ws-notes-sec", null, [el("h3", "v9-ws-notes-sec-lbl", "References"), el("ul", "v9-ws-notes-ref-list", null, items)]);
  }

  function buildReceiptSection(msg) {
    const rows = [], seen = new Set(), rd = msg.receipt_details && typeof msg.receipt_details === "object" ? msg.receipt_details : null;
    ["read", "accepted", "replied", "skipped", "unseen"].forEach((statusKey) => {
      (rd && Array.isArray(rd[statusKey]) ? rd[statusKey] : []).forEach((r) => {
        const pid = String(r?.project_id || r?.slug || r?.project_name || "");
        if (pid && !seen.has(pid)) { seen.add(pid); rows.push({ label: r.project_name || r.slug || pid, status: statusKey }); }
      });
    });
    if (!rows.length && msg.receipts && typeof msg.receipts === "object") {
      Object.entries(msg.receipts).forEach(([pid, r]) => {
        if (pid && !seen.has(pid)) { seen.add(pid); rows.push({ label: pid, status: String(r?.status || "unseen") }); }
      });
    }
    if (!rows.length) return null;
    let readCount = 0, skippedCount = 0, unseenCount = 0;
    rows.forEach((r) => {
      const val = String(r.status || "unseen").toLowerCase();
      if (val === "read" || val === "accepted" || val === "replied") readCount += 1;
      else if (val === "skipped") skippedCount += 1; else unseenCount += 1;
    });
    const disc = el("details", "v9-ws-relay-receipts v9-ws-notes-receipts-disc", null, [
      el("summary", "v9-ws-notes-receipts-summary", `Project Receipts (${rows.length}): ${readCount} read · ${skippedCount} skipped · ${unseenCount} unseen`),
      el("div", "v9-ws-notes-receipts", null, rows.map((r) => el("span", { class: "v9-ws-notes-receipt-chip", "data-receipt-status": r.status }, `${r.label}: ${r.status}`))),
    ]);
    disc.open = false;
    return el("section", "v9-ws-notes-sec", null, [disc]);
  }

  function buildDrawerHeader(msg) {
    const cb = st.callbacks, total = Array.isArray(st.messages) ? st.messages.length : 0;
    const isUnread = typeof cb.isUnreadNote === "function" ? cb.isUnreadNote(msg) : msg.my_status === "unseen";
    const isGemini = typeof cb.isGeminiRequest === "function" ? cb.isGeminiRequest(msg) : Boolean(msg.is_gemini_request);
    const routeTxt = typeof cb.formatRoute === "function" ? cb.formatRoute(msg) : String(msg.sender_tag || msg.sender_project_name || "");
    const tsTxt = typeof cb.fmtTs === "function" ? cb.fmtTs(msg.created_ts || msg.created_at, msg.age || "") : String(msg.age || "");
    const stateTxt = isUnread ? "Unread" : (String(msg.my_status || "").toLowerCase() === "skipped" ? "Skipped" : "Read");

    const prevBtn = el("button", { type: "button", class: "v9-card-action-btn", "data-relay-prev": "true", "aria-label": "Previous relay" }, "Previous");
    prevBtn.disabled = st.index <= 0; if (prevBtn.disabled) prevBtn.setAttribute("disabled", "");
    prevBtn.addEventListener("click", () => stepNote(-1, "[data-relay-prev]"));

    const nextBtn = el("button", { type: "button", class: "v9-card-action-btn", "data-relay-next": "true", "aria-label": "Next relay" }, "Next");
    nextBtn.disabled = st.index < 0 || st.index >= total - 1; if (nextBtn.disabled) nextBtn.setAttribute("disabled", "");
    nextBtn.addEventListener("click", () => stepNote(1, "[data-relay-next]"));

    const closeBtn = el("button", { type: "button", class: "v9-card-action-btn", "data-relay-close": "true", "aria-label": "Close Relay Reader" }, "Close");
    closeBtn.addEventListener("click", () => close({ restoreFocus: true }));

    const metaBadges = el("div", "v9-ws-notes-badges", null, [
      msg.kind ? el("span", { class: "v9-ws-notes-badge", "data-kind": msg.kind }, msg.kind) : null,
      msg.area ? el("span", "v9-ws-notes-badge", msg.area) : null,
      el("span", { class: "v9-ws-notes-badge", "data-tone": isUnread ? "neutral" : "muted" }, stateTxt),
      isGemini ? el("span", { class: "v9-ws-notes-badge", "data-tone": "gemini" }, "@gemini") : null,
      msg.is_stale ? el("span", { class: "v9-ws-notes-badge", "data-tone": "warn" }, "Stale") : null,
      msg.superseded_by ? el("span", { class: "v9-ws-notes-badge", "data-tone": "muted" }, `Superseded by ${msg.superseded_by}`) : null,
    ]);
    return el("header", "v9-ws-relay-drawer-hdr", null, [
      el("div", "v9-ws-relay-drawer-top", null, [
        el("h2", { id: "v9RelayDrawerTitle", class: "v9-ws-relay-drawer-title", tabindex: "-1" }, msg.summary || msg.header || st.selectedId || "Relay Note"),
        el("div", "v9-ws-relay-drawer-nav", null, [prevBtn, nextBtn, closeBtn]),
      ]),
      el("div", "v9-ws-relay-drawer-meta", null, [metaBadges, routeTxt ? el("span", "v9-ws-notes-route", routeTxt) : null, tsTxt ? el("span", "v9-ws-notes-age", tsTxt) : null]),
    ]);
  }

  function buildDrawerActionBar(msg) {
    const cb = st.callbacks, statusStr = String(msg.my_status || "").toLowerCase();
    const isUnread = typeof cb.isUnreadNote === "function" ? cb.isUnreadNote(msg) : msg.my_status === "unseen";
    const mkBtn = (act, label, handler) => { const b = el("button", { type: "button", class: "v9-card-action-btn", "data-relay-action": act }, label); b.addEventListener("click", handler); return b; };
    const btns = [];
    if (isUnread) { btns.push(mkBtn("mark-read", "Mark Read", () => cb.onMarkStatus?.(msg, "read")), mkBtn("skip", "Skip", () => cb.onMarkStatus?.(msg, "skipped"))); }
    else { btns.push(mkBtn("mark-unread", "Mark Unread", () => cb.onMarkStatus?.(msg, "unseen"))); if (statusStr !== "skipped") btns.push(mkBtn("skip", "Skip", () => cb.onMarkStatus?.(msg, "skipped"))); }
    const payload = typeof cb.buildCopyPayload === "function" ? cb.buildCopyPayload(msg) : String(msg.what_and_why || msg.summary || "");
    btns.push(mkBtn("copy-note", "Copy Note", () => cb.onCopy?.(payload, "Note copied")));
    return el("div", "v9-ws-relay-actions", null, btns);
  }

  function buildDrawerBody(msg) {
    const cb = st.callbacks, paras = String(msg.what_and_why || "No description provided.").split(/\n{2,}/).map((p) => el("p", "v9-ws-notes-prose", p.trim()));
    const secs = [el("section", "v9-ws-notes-sec", null, [el("h3", "v9-ws-notes-sec-lbl", "What & Why"), ...paras])];
    const nugget = String(msg.technical_nugget || "").trim();
    if (nugget) {
      const copyTechBtn = el("button", { type: "button", class: "v9-card-action-btn", "data-relay-action": "copy-tech" }, "Copy Technical Note");
      copyTechBtn.addEventListener("click", () => cb.onCopy?.(nugget, "Technical note copied"));
      secs.push(el("section", "v9-ws-notes-sec", null, [el("div", "v9-ws-notes-sec-hdr", null, [el("h3", "v9-ws-notes-sec-lbl", "Technical Note"), copyTechBtn]), el("pre", { class: "v9-ws-notes-code", tabindex: "0" }, null, [el("code", "", nugget)])]));
    }
    if (Array.isArray(msg.references) && msg.references.length) secs.push(buildReferenceList(msg.references));
    const receiptsSec = buildReceiptSection(msg);
    if (receiptsSec) secs.push(receiptsSec);
    return el("div", "v9-ws-relay-drawer-body", null, secs);
  }

  function buildFallbackSelectors(sel) {
    if (sel === '[data-relay-action="mark-read"]' || sel === '[data-relay-action="skip"]') {
      return [sel, '[data-relay-action="mark-unread"]', "[data-relay-close]", "#v9RelayDrawerTitle"];
    }
    if (sel === '[data-relay-action="mark-unread"]') {
      return [sel, '[data-relay-action="mark-read"]', "[data-relay-close]", "#v9RelayDrawerTitle"];
    }
    return [sel, "[data-relay-close]", "#v9RelayDrawerTitle"];
  }

  function focusDrawerTarget(preferredSelector) {
    if (!st.drawerEl) return;
    const list = Array.isArray(preferredSelector) ? preferredSelector : [preferredSelector, "[data-relay-close]", "#v9RelayDrawerTitle"];
    for (const sel of list.filter(Boolean)) {
      const target = st.drawerEl.querySelector?.(sel);
      if (target && !target.disabled && typeof target.focus === "function") { target.focus(); return; }
    }
    if (typeof st.drawerEl.focus === "function") st.drawerEl.focus();
  }

  function resolveFocusedSelector() {
    if (typeof document === "undefined" || !st.drawerEl) return "";
    const act = document.activeElement;
    if (!act || (typeof st.drawerEl.contains === "function" && !st.drawerEl.contains(act))) return "";
    if (act.getAttribute?.("data-relay-prev")) return "[data-relay-prev]";
    if (act.getAttribute?.("data-relay-next")) return "[data-relay-next]";
    if (act.getAttribute?.("data-relay-close")) return "[data-relay-close]";
    const relayAct = act.getAttribute?.("data-relay-action");
    return relayAct ? `[data-relay-action="${relayAct}"]` : "[data-relay-close]";
  }

  function renderDrawerContent(focusSelector, opts) {
    if (opts && (opts.inboxEmpty || opts.emptyInbox)) { close({ restoreFocus: "empty" }); return; }
    if (!st.drawerEl || !st.msg) return;
    const activeSelector = focusSelector || resolveFocusedSelector();
    clearNode(st.drawerEl);
    st.drawerEl.appendChild(buildDrawerHeader(st.msg));
    st.drawerEl.appendChild(buildDrawerActionBar(st.msg));
    st.drawerEl.appendChild(buildDrawerBody(st.msg));
    if (activeSelector) focusDrawerTarget(buildFallbackSelectors(activeSelector));
  }

  function stepNote(delta, focusSelector) {
    const nextIdx = st.index + delta;
    if (!Array.isArray(st.messages) || nextIdx < 0 || nextIdx >= st.messages.length) return;
    const nextMsg = st.messages[nextIdx], nextId = getNoteId(nextMsg, nextIdx);
    const nextTrigger = typeof st.callbacks.onSelect === "function" ? st.callbacks.onSelect(nextMsg, nextId, nextIdx) : null;
    st.msg = nextMsg; st.selectedId = nextId; st.index = nextIdx;
    if (nextTrigger) st.triggerEl = nextTrigger;
    renderDrawerContent(focusSelector || "[data-relay-close]");
  }

  function applyOpenOpts(opts) {
    const o = opts && typeof opts === "object" && ("msg" in opts || "messages" in opts) ? opts : { msg: opts, messages: opts ? [opts] : [], index: 0 };
    const { shellEl, mainEl } = resolveShellAndMain(o);
    st.shellEl = shellEl; st.mainEl = mainEl;
    st.messages = Array.isArray(o.messages) ? o.messages : (o.msg ? [o.msg] : []);
    st.index = typeof o.index === "number" ? o.index : st.messages.indexOf(o.msg);
    if (st.index < 0 && o.selectedId) st.index = st.messages.findIndex((m, i) => getNoteId(m, i) === String(o.selectedId));
    if (st.index < 0 && o.msg) st.index = 0;
    st.msg = o.msg || (st.index >= 0 ? st.messages[st.index] : null);
    st.selectedId = String(o.selectedId || (st.msg ? getNoteId(st.msg, Math.max(0, st.index)) : ""));
    if (o.triggerEl) st.triggerEl = o.triggerEl;
    ["onSelect", "onMarkStatus", "onCopy", "formatRoute", "fmtTs", "isUnreadNote", "isGeminiRequest", "buildCopyPayload"].forEach((k) => {
      if (o[k]) st.callbacks[k] = o[k];
    });
  }

  function open(opts) {
    applyOpenOpts(opts);
    if (!st.msg || !st.shellEl) return false;
    ensureShellNodes(st.shellEl);
    st.open = true;
    st.shellEl.classList?.add?.("is-drawer-open");
    st.shellEl.setAttribute?.("data-drawer-open", "true");
    setHidden(st.drawerEl, false);
    st.drawerEl.classList?.add?.("is-open");
    syncViewportA11y(); bindGlobalListeners(true);
    renderDrawerContent("[data-relay-close]");
    return true;
  }

  function sync(opts) {
    if (!st.open) {
      const resolved = resolveShellAndMain(opts);
      if (resolved.mainEl) { resolved.mainEl.inert = false; resolved.mainEl.removeAttribute?.("inert"); }
      return false;
    }
    const o = opts && typeof opts === "object" ? opts : {};
    const messages = Array.isArray(o.messages) ? o.messages : st.messages;
    const targetId = String(o.selectedId !== undefined ? o.selectedId : st.selectedId);
    const idx = targetId ? messages.findIndex((m, i) => getNoteId(m, i) === targetId) : -1;
    if (idx < 0) {
      close({ restoreFocus: (o.inboxEmpty || o.emptyInbox || o.restoreEmptyFocus) ? "empty" : false });
      return false;
    }
    applyOpenOpts(Object.assign({}, o, { msg: messages[idx], messages, index: idx, selectedId: targetId }));
    ensureShellNodes(st.shellEl);
    st.shellEl?.classList?.add?.("is-drawer-open");
    st.shellEl?.setAttribute?.("data-drawer-open", "true");
    setHidden(st.drawerEl, false);
    st.drawerEl?.classList?.add?.("is-open");
    syncViewportA11y(); renderDrawerContent("");
    return true;
  }

  function close(opts) {
    const restoreMode = opts && opts.restoreFocus;
    const restoreEmpty = Boolean(opts && (opts.inboxEmpty || opts.emptyInbox || opts.restoreEmptyFocus || restoreMode === "empty"));
    const restoreFocus = restoreEmpty || !(opts && restoreMode === false);
    const prevTrigger = st.triggerEl, shellEl = st.shellEl;
    st.open = false;
    if (shellEl) { shellEl.classList?.remove?.("is-drawer-open"); shellEl.setAttribute?.("data-drawer-open", "false"); }
    if (st.drawerEl) { st.drawerEl.classList?.remove?.("is-open"); setHidden(st.drawerEl, true); }
    syncViewportA11y(); bindGlobalListeners(false);
    if (restoreFocus) {
      const findEmptyBtn = () => shellEl?.querySelector?.(".va-empty-actions button")
        || (typeof document !== "undefined" ? document.querySelector?.(".va-empty-actions button") : null);
      const target = restoreEmpty ? findEmptyBtn() : (
        shellEl?.querySelector?.(".v9-ws-notes-row.is-selected")
        || (typeof document !== "undefined" ? document.querySelector?.(".v9-ws-notes-row.is-selected") : null)
        || (prevTrigger && prevTrigger.isConnected !== false ? prevTrigger : null)
        || findEmptyBtn()
      );
      if (target && typeof target.focus === "function") target.focus();
    }
  }

  function reset() {
    close({ restoreFocus: false }); clearNode(st.drawerEl);
    st.selectedId = ""; st.msg = null; st.messages = []; st.index = -1;
    st.triggerEl = null; st.shellEl = null; st.mainEl = null; st.drawerEl = null; st.scrimEl = null; st.callbacks = {};
  }

  V9.RelayDrawer = { open, close, isOpen: () => Boolean(st.open), sync, reset };
})();
