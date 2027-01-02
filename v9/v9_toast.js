/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 — Sticky Live Refresh Toast & Reduced-Motion Scroll-Focus Helper */
(() => {
  "use strict";
  const root = typeof window !== "undefined" ? window : globalThis;
  const boundNodes = typeof WeakSet === "function" ? new WeakSet() : null;
  let autoTimer = null, scrollFallbackTimer = null, pulseTimer = null, scrollCleanup = null;
  let isHovered = false, isFocused = false, currentOpts = null, currentDurationMs = 8000;

  const getV9 = () => { const v9 = root.AgyV9 || root.V9 || {}; if (!root.AgyV9) root.AgyV9 = v9; if (!root.V9) root.V9 = v9; return v9; };
  const getDoc = () => (typeof document !== "undefined" ? document : null);
  function mkEl(tag, className, text, attrs) {
    const doc = getDoc(); if (!doc || typeof doc.createElement !== "function") return null;
    const node = doc.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null) node.textContent = String(text);
    if (attrs) Object.entries(attrs).forEach(([k, v]) => (k === "role" || k.startsWith("aria-") || k.startsWith("data-") ? node.setAttribute?.(k, String(v)) : (node[k] = v)));
    return node;
  }

  function resolveDismissMs(opts) {
    if (opts && opts.durationMs !== undefined && opts.durationMs !== null && opts.durationMs !== "" && typeof opts.durationMs !== "boolean") {
      const explicit = Number(opts.durationMs);
      if (Number.isFinite(explicit)) return explicit <= 0 ? 0 : Math.max(8000, explicit);
    }
    let secs = 8;
    const getSecs = getV9().OverlayHelpers?.getToastDismissSeconds;
    if (typeof getSecs === "function") {
      secs = Number(getSecs());
    } else {
      try {
        const raw = root.localStorage?.getItem?.("agy_v9_toast_dismiss_s");
        secs = raw == null || raw === "" ? 8 : Number.parseInt(String(raw), 10);
      } catch (_err) { secs = 8; }
    }
    if (![0, 8, 15, 30].includes(secs)) secs = 8;
    return secs === 0 ? 0 : Math.max(8000, secs * 1000);
  }

  function clearAutoTimer() { if (autoTimer) { clearTimeout(autoTimer); autoTimer = null; } }
  function scheduleAutoDismiss() {
    clearAutoTimer();
    if (!currentOpts || isHovered || isFocused || currentDurationMs === 0) return;
    const delay = Math.max(8000, Number(currentDurationMs) || 8000);
    autoTimer = setTimeout(() => { autoTimer = null; if (!isHovered && !isFocused) hide(false); }, delay);
  }

  function hide(invokeDismiss = false) {
    clearAutoTimer();
    const opts = currentOpts;
    currentOpts = null; isHovered = false; isFocused = false;
    const node = getDoc()?.getElementById?.("v9LiveToast") || null;
    if (node) { node.classList?.add?.("hidden"); node.setAttribute?.("aria-hidden", "true"); node.textContent = ""; }
    if (invokeDismiss && typeof opts?.onDismiss === "function") opts.onDismiss();
  }

  function bindStickyListeners(node) {
    if (!node || typeof node.addEventListener !== "function" || (boundNodes && boundNodes.has(node)) || node.dataset?.v9LiveToastBound === "1") return;
    if (boundNodes) boundNodes.add(node);
    if (node.dataset) node.dataset.v9LiveToastBound = "1";
    node.addEventListener("mouseenter", () => { isHovered = true; clearAutoTimer(); });
    node.addEventListener("mouseleave", () => { isHovered = false; scheduleAutoDismiss(); });
    node.addEventListener("focusin", () => { isFocused = true; clearAutoTimer(); });
    node.addEventListener("focusout", (ev) => {
      if (ev?.relatedTarget && typeof node.contains === "function" && node.contains(ev.relatedTarget)) return;
      isFocused = false; scheduleAutoDismiss();
    });
  }

  function ensureToastEl() {
    const doc = getDoc(); if (!doc) return null;
    let node = doc.getElementById?.("v9LiveToast") || null;
    if (!node) {
      node = mkEl("div", "v9-live-toast hidden", null, { id: "v9LiveToast" });
      if (!node) return null;
      doc.body?.appendChild?.(node);
    } else node.classList?.add?.("v9-live-toast");
    node.setAttribute?.("role", "status");
    node.setAttribute?.("aria-live", "polite");
    node.setAttribute?.("aria-atomic", "true");
    bindStickyListeners(node);
    return node;
  }

  function show(opts = {}) {
    const node = ensureToastEl(); if (!node) return null;
    clearAutoTimer();
    currentOpts = opts && typeof opts === "object" ? opts : {};
    currentDurationMs = resolveDismissMs(currentOpts);
    node.textContent = "";
    const body = mkEl("div", "v9-live-toast-body");
    body.appendChild(mkEl("div", "v9-live-toast-title", String(currentOpts.title || "Analytics & KPI card details updated")));
    const detailTxt = String(currentOpts.detail || "").trim();
    if (detailTxt) body.appendChild(mkEl("div", "v9-live-toast-detail", detailTxt));
    const actions = mkEl("div", "v9-live-toast-actions");
    const actionBtn = mkEl("button", "v9-live-toast-action", String(currentOpts.actionLabel || "View"), { type: "button" });
    actionBtn.addEventListener?.("click", () => { const fn = currentOpts?.onAction; hide(false); if (typeof fn === "function") fn(); });
    const dismissBtn = mkEl("button", "v9-live-toast-dismiss", "×", { type: "button", "aria-label": "Dismiss alert" });
    dismissBtn.addEventListener?.("click", () => hide(true));
    actions.appendChild(actionBtn); actions.appendChild(dismissBtn);
    node.appendChild(body); node.appendChild(actions);
    node.classList?.remove?.("hidden"); node.removeAttribute?.("aria-hidden");
    scheduleAutoDismiss();
    return node;
  }

  function scrollAndFocusTarget(targetId) {
    const doc = getDoc(), id = String(targetId || "v9EfficiencyCard").replace(/^#/, "") || "v9EfficiencyCard";
    const target = doc?.getElementById?.(id) || null;
    if (!target) return false;
    if (scrollCleanup) { scrollCleanup(); scrollCleanup = null; }
    if (scrollFallbackTimer) { clearTimeout(scrollFallbackTimer); scrollFallbackTimer = null; }
    if (pulseTimer) { clearTimeout(pulseTimer); pulseTimer = null; }
    let reduced = false;
    try { reduced = Boolean(root.matchMedia?.("(prefers-reduced-motion: reduce)")?.matches); } catch (_e) {}
    const behavior = reduced ? "auto" : "smooth";
    let settled = false;
    const applyPulse = () => {
      if (target.classList?.contains?.("v9-kpi-pulse")) {
        target.classList.remove("v9-kpi-pulse");
        if (typeof root.requestAnimationFrame === "function") root.requestAnimationFrame(() => target.classList?.add?.("v9-kpi-pulse"));
        else target.classList.add("v9-kpi-pulse");
      } else target.classList?.add?.("v9-kpi-pulse");
      pulseTimer = setTimeout(() => { target.classList?.remove?.("v9-kpi-pulse"); pulseTimer = null; }, 1800);
    };
    const settle = () => {
      if (settled) return; settled = true;
      if (scrollCleanup) { scrollCleanup(); scrollCleanup = null; }
      if (scrollFallbackTimer) { clearTimeout(scrollFallbackTimer); scrollFallbackTimer = null; }
      applyPulse();
    };
    const scrollTargets = [root, doc].filter((t, i, arr) => t && arr.indexOf(t) === i && typeof t.addEventListener === "function");
    scrollTargets.forEach((t) => t.addEventListener("scrollend", settle, { once: true }));
    scrollCleanup = () => scrollTargets.forEach((t) => t.removeEventListener?.("scrollend", settle));
    scrollFallbackTimer = setTimeout(settle, reduced ? 30 : 520);
    if (typeof target.scrollIntoView === "function") {
      try { target.scrollIntoView({ behavior, block: "nearest" }); } catch (_e) { try { target.scrollIntoView(); } catch (_e2) {} }
    }
    return true;
  }

  const api = { show, hide: () => hide(false), dismiss: () => hide(true), scrollAndFocusTarget };
  const V9 = getV9(); V9.LiveToast = api; root.AgyV9.LiveToast = api; root.V9.LiveToast = api;
})();
