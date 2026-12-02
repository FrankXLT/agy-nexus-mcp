/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 — Overwatch Relay Room Controller, Locked Summary & Responsive Split */
(() => {
  "use strict";
  const V9 = (window.AgyV9 = window.AgyV9 || {});
  const isLiveAuth = (s = V9.state) => (typeof V9.isLiveAuthenticated === "function" ? V9.isLiveAuthenticated() : Boolean(s && !s.demoMode && (s.sessionUnlocked || s.passphrase)));
  const H = () => V9.RelayHelpers || {};
  const el = (...args) => H().el(...args);
  const clearNode = (node) => (H().clearNode ? H().clearNode(node) : (node && (node.textContent = "")));
  const supportsUntilFound = () => (H().supportsUntilFound ? H().supportsUntilFound() : false);
  const isCompactViewport = () => {
    if (H().isCompactViewport) return H().isCompactViewport();
    return typeof window !== "undefined" && Number(window.innerWidth || 1440) < 1024;
  };

  const relayState = {
    filterKey: "all", hideSuperseded: true, selectedId: "", expandedIds: new Set(), expandedReceiptIds: new Set(),
    bundle: null, lockedCounts: null, reqSeq: 0, initialized: false,
  };

  function setPanelExpanded(btn, panel, expanded) {
    if (btn && panel) {
      if (isCompactViewport()) { btn.setAttribute("aria-controls", panel.id); btn.setAttribute("aria-expanded", expanded ? "true" : "false"); }
      else { btn.removeAttribute("aria-controls"); btn.removeAttribute("aria-expanded"); }
    }
    if (!panel) return;
    if (expanded) { panel.removeAttribute("hidden"); panel.hidden = false; }
    else if (supportsUntilFound()) panel.setAttribute("hidden", "until-found");
    else { panel.setAttribute("hidden", ""); panel.hidden = true; }
  }

  function syncFeedAriaForViewport() {
    const viewEl = document.getElementById("v9RelayView");
    if (!viewEl) return;
    Array.from(viewEl.querySelectorAll(".v9-relay-item")).forEach((it) => setPanelExpanded(it.querySelector(".v9-relay-row"), it.querySelector(".v9-relay-inline-body"), relayState.expandedIds.has(it.getAttribute("data-msg-id") || "")));
  }

  if (typeof window !== "undefined" && typeof window.matchMedia === "function" && !relayState.mqBound) {
    relayState.mqBound = true;
    const mq = window.matchMedia("(max-width: 1023px)");
    if (typeof mq.addEventListener === "function") mq.addEventListener("change", syncFeedAriaForViewport);
  }

  function emptyBundle() {
    return { ok: true, locked: false, project_statuses: [], messages: [], counts: { active_30d_count: 0, unread_count: 0, directed_count: 0, stale_count: 0, superseded_count: 0, active_projects_count: 0 } };
  }

  function currentQueryOpts(overrides) {
    const o = overrides && typeof overrides === "object" ? overrides : {};
    if (typeof o.include_superseded === "boolean") relayState.hideSuperseded = !o.include_superseded;
    if (o.unread_only === true) relayState.filterKey = "unread";
    else if (o.scope === "oaw" || o.scope === "directed" || o.scope === "gemini") relayState.filterKey = o.scope;
    else if (o.scope === "all" && o.unread_only === false) relayState.filterKey = "all";
    const scope = (relayState.filterKey === "oaw" || relayState.filterKey === "directed" || relayState.filterKey === "gemini") ? relayState.filterKey : "all";
    return { scope, unread_only: relayState.filterKey === "unread", days: 30, include_superseded: !relayState.hideSuperseded };
  }

  function updateCountBadge(countsOrVal) {
    const badge = document.getElementById("v9RelayCount");
    if (!badge) return;
    let count = 0; let title = "";
    if (typeof countsOrVal === "number" || typeof countsOrVal === "string") count = Math.max(0, Number(countsOrVal) || 0);
    else if (countsOrVal && typeof countsOrVal === "object") {
      const c = countsOrVal.counts && typeof countsOrVal.counts === "object" ? countsOrVal.counts : countsOrVal;
      const unread = c.unread_count != null ? Number(c.unread_count) : null;
      const active = c.active_30d_count != null ? Number(c.active_30d_count) : 0;
      count = Math.max(0, unread != null && Number.isFinite(unread) ? unread : (Number.isFinite(active) ? active : 0));
      title = `${count} unread · ${Math.max(0, active)} active in 30d`;
    }
    badge.textContent = String(count);
    if (title) badge.title = title;
  }

  function renderLockedCard(counts, targetHost) {
    relayState.lockedCounts = counts && typeof counts === "object" ? counts : {};
    const host = targetHost || document.getElementById("v9RelayLockedCard") || document.getElementById("v9RelayView");
    const card = H().buildLockedCardNode ? H().buildLockedCardNode(relayState.lockedCounts) : el("section", "v9-relay-locked-card");
    if (host) { clearNode(host); host.appendChild(card); }
    return card;
  }

  function renderFilterBar(visibleCount) {
    const pills = [
      ["all", "All"],
      ["oaw", "OAW"],
      ["directed", "Directed"],
      ["gemini", "@gemini · Needs Gemini"],
      ["unread", "Unread"],
    ].map(([key, label]) => {
      const btn = el("button", { type: "button", class: "va-tb-btn", "data-v9-relay-filter": key, "aria-pressed": String(relayState.filterKey === key) }, label);
      btn.addEventListener("click", () => { if (relayState.filterKey !== key) { relayState.filterKey = key; loadRelay(); } });
      return btn;
    });
    const chk = el("input", { type: "checkbox", id: "v9RelayHideSup" });
    chk.checked = Boolean(relayState.hideSuperseded);
    chk.addEventListener("change", () => { relayState.hideSuperseded = Boolean(chk.checked); loadRelay(); });
    return el("div", "v9-relay-filters", null, [
      el("div", { class: "va-tb-group", role: "group", "aria-label": "Filter relay notes" }, null, pills),
      el("div", "v9-relay-filter-right", null, [
        el("span", "v9-meta-inline", `${visibleCount} ${visibleCount === 1 ? "note" : "notes"}`),
        el("label", "v9-relay-toggle", null, [chk, el("span", "", "Hide Superseded")]),
      ]),
    ]);
  }

  function buildFeedCard(msg, idx, isSelected, isExpanded, onSelectOrToggle) {
    const msgId = String(msg.id || `row-${idx}`);
    const panelId = `v9RelayPanel-${msgId.replace(/[^A-Za-z0-9_-]/g, "_")}`;
    const routeTxt = H().formatRouteLabel ? H().formatRouteLabel(msg) : `${msg.sender_tag || "—"} -> ${msg.to_raw || "—"}`;
    const c = msg.counts && typeof msg.counts === "object" ? msg.counts : {};
    const btnAttrs = { type: "button", class: "v9-relay-row" };
    if (isSelected) btnAttrs["aria-current"] = "true";

    const btn = el("button", btnAttrs, null, [
      H().buildMetaTopRow ? H().buildMetaTopRow(msg, false) : null,
      el("span", "v9-relay-summary", msg.summary || msg.header || msgId),
      el("div", "v9-relay-meta-row", null, [el("span", "v9-relay-route", routeTxt)]),
    ]);
    const rcptNode = H().buildReceiptDisclosure
      ? H().buildReceiptDisclosure(msg, {
        open: relayState.expandedReceiptIds.has(msgId),
        onToggle: (isOpen) => {
          if (isOpen) relayState.expandedReceiptIds.add(msgId);
          else relayState.expandedReceiptIds.delete(msgId);
        },
      })
      : el("span", "v9-relay-rollup", `Read ${Number(c.read) || 0} · Skipped ${Number(c.skipped) || 0} · Unseen ${Number(c.unseen) || 0}`);
    const rcptBar = el("div", "v9-relay-card-rcpts", null, [rcptNode]);
    const inner = el("div", "v9-relay-inline-inner");
    if (H().appendDetailContent) H().appendDetailContent(inner, msg, false);
    const panel = el("div", { id: panelId, class: "v9-relay-inline-body", "data-msg-id": msgId }, null, [inner]);
    setPanelExpanded(btn, panel, isExpanded);
    btn.addEventListener("click", () => onSelectOrToggle(msg, btn, panel));
    return el("article", { class: "v9-relay-item", "data-msg-id": msgId, "data-selected": isSelected ? "true" : "false" }, null, [btn, rcptBar, panel]);
  }

  function renderEmptyState(totalInStore, isError, errMsg) {
    const kind = isError ? "stale" : (totalInStore > 0 ? "filtered" : "first-run");
    const title = isError ? "Relay Room unavailable" : (totalInStore > 0 ? "No matching relay notes" : "No relay notes in the last 30 days");
    const copy = isError
      ? (errMsg || "Could not load relay status and notes.")
      : (totalInStore > 0 ? "Active scope or superseded filters excluded all notes in the 30-day window." : "Project agents can publish cross-repo handoffs, style updates, and status lines through the Relay tools.");
    let actions = null;
    if (isError || totalInStore > 0) {
      const btn = el("button", { type: "button", class: "v9-nav-btn v9-btn-primary" }, isError ? "Retry" : "Reset filters");
      btn.addEventListener("click", () => {
        if (!isError) {
          relayState.filterKey = "all";
          const c = relayState.bundle && relayState.bundle.counts;
          relayState.hideSuperseded = !(c && Number(c.active_30d_count || 0) === 0 && Number(c.superseded_count || 0) > 0);
        }
        loadRelay();
      });
      actions = el("div", "va-empty-actions", null, [btn]);
    }
    return el("section", { class: "va-empty-state", "data-kind": kind }, null, [el("h3", "va-empty-title", title), el("p", "va-empty-copy", copy), actions]);
  }

  function buildRelaySplit(messages) {
    if (!messages.some((m) => String(m.id || "") === relayState.selectedId)) relayState.selectedId = String(messages[0].id || "");
    const feed = el("div", "v9-relay-feed");
    const reader = el("aside", { class: "v9-relay-reader", "aria-label": "Selected relay note details" });
    const updateReader = (msg) => { clearNode(reader); if (H().appendDetailContent) H().appendDetailContent(reader, msg, true); };

    feed.addEventListener("beforematch", (ev) => {
      const tgt = ev && ev.target;
      const panel = tgt && typeof tgt.closest === "function" ? tgt.closest(".v9-relay-inline-body") : tgt;
      const mid = panel && panel.getAttribute ? panel.getAttribute("data-msg-id") : "";
      if (!mid) return;
      relayState.expandedIds.add(mid); relayState.selectedId = mid;
      if (panel.previousElementSibling && isCompactViewport()) panel.previousElementSibling.setAttribute("aria-expanded", "true");
      const matched = messages.find((m) => String(m.id || "") === mid);
      if (matched) updateReader(matched);
    });

    messages.forEach((msg, idx) => {
      const mid = String(msg.id || `row-${idx}`);
      feed.appendChild(buildFeedCard(msg, idx, mid === relayState.selectedId, relayState.expandedIds.has(mid), (clickedMsg, btn, panel) => {
        relayState.selectedId = mid;
        Array.from(feed.querySelectorAll(".v9-relay-item")).forEach((node) => {
          const on = node.getAttribute("data-msg-id") === mid;
          node.setAttribute("data-selected", on ? "true" : "false");
          const rBtn = node.querySelector(".v9-relay-row");
          if (rBtn) { if (on) rBtn.setAttribute("aria-current", "true"); else rBtn.removeAttribute("aria-current"); }
        });
        updateReader(clickedMsg);
        if (isCompactViewport()) {
          const nextExp = !relayState.expandedIds.has(mid);
          if (nextExp) relayState.expandedIds.add(mid); else relayState.expandedIds.delete(mid);
          setPanelExpanded(btn, panel, nextExp);
        }
      }));
    });
    updateReader(messages.find((m) => String(m.id || "") === relayState.selectedId) || messages[0]);
    return el("div", "v9-relay-split", null, [feed, reader]);
  }

  function renderRelayView(data) {
    const viewEl = document.getElementById("v9RelayView");
    if (!viewEl) return;
    const prevFocus = document.activeElement;
    const focusFilter = prevFocus && prevFocus.getAttribute ? prevFocus.getAttribute("data-v9-relay-filter") : "";
    const focusHideSup = Boolean(prevFocus && prevFocus.id === "v9RelayHideSup");
    clearNode(viewEl);
    const statuses = Array.isArray(data.project_statuses) ? data.project_statuses : [];
    const messages = Array.isArray(data.messages) ? data.messages : [];
    const counts = data.counts && typeof data.counts === "object" ? data.counts : {};
    const totalInStore = Math.max(0, Number(counts.active_30d_count || 0)) + Math.max(0, Number(counts.superseded_count || 0));
    const isDemo = Boolean((V9.state && V9.state.demoMode) || data.demo);
    if (statuses.length && H().renderStatusStrip) viewEl.appendChild(H().renderStatusStrip(statuses, { isDemo }));
    viewEl.appendChild(renderFilterBar(messages.length));
    viewEl.appendChild(messages.length ? buildRelaySplit(messages) : renderEmptyState(totalInStore, false, ""));
    const restore = focusFilter ? viewEl.querySelector(`[data-v9-relay-filter="${focusFilter}"]`) : (focusHideSup ? document.getElementById("v9RelayHideSup") : null);
    if (restore && typeof restore.focus === "function") restore.focus({ preventScroll: true });
  }

  function syncLockedContainers(counts, forceView) {
    const c = counts && typeof counts === "object" ? counts : {};
    updateCountBadge(c);
    const lockedHost = document.getElementById("v9RelayLockedCard");
    if (lockedHost) renderLockedCard(c, lockedHost);
    const viewEl = document.getElementById("v9RelayView");
    if (viewEl && (forceView || !(V9.state && (isLiveAuth() || V9.state.demoMode)))) renderLockedCard(c, viewEl);
  }

  async function loadLockedCounts() {
    const seq = ++relayState.reqSeq;
    const base = typeof V9.getBasePath === "function" ? V9.getBasePath() : "";
    try {
      const res = await fetch(`${base}/web/api/relay`, { method: "GET", headers: { Accept: "application/json" } });
      if (!res || !res.ok) return null;
      const data = await res.json();
      if (seq !== relayState.reqSeq || !data || data.locked !== true) return null;
      syncLockedContainers(data.counts, false);
      return data;
    } catch (_err) { return null; }
  }

  async function refreshCountBadge() {
    if (V9.state && V9.state.surfaceView === "relay") return null;
    if (V9.state && V9.state.demoMode && V9.DemoDocs && typeof V9.DemoDocs.getDemoRelayBundle === "function") {
      const raw = await Promise.resolve(V9.DemoDocs.getDemoRelayBundle({ unread_only: false, days: 30, include_superseded: true }));
      if (raw && raw.counts) updateCountBadge(raw.counts);
      return raw;
    }
    if (!V9.state || !isLiveAuth()) return loadLockedCounts();
    try {
      const data = await V9.apiFetch("/web/api/relay?unread_only=0&days=30");
      if (data && data.locked === true) {
        if (typeof V9.handleUnauthorized === "function") V9.handleUnauthorized("Session locked — enter passphrase to continue.");
        return null;
      }
      if (data && data.counts) updateCountBadge(data.counts);
      return data;
    } catch (_err) { return null; }
  }

  async function loadRelay(opts) {
    const seq = ++relayState.reqSeq;
    const query = currentQueryOpts(opts);
    const viewEl = document.getElementById("v9RelayView");
    let data = null;
    try {
      if (V9.state && V9.state.demoMode) {
        const raw = V9.DemoDocs && typeof V9.DemoDocs.getDemoRelayBundle === "function" ? await Promise.resolve(V9.DemoDocs.getDemoRelayBundle(query)) : null;
        if (seq !== relayState.reqSeq) return null;
        const filterFn = H().filterMessagesLocally;
        const filtered = typeof filterFn === "function" ? filterFn(raw && raw.messages, query) : (raw && Array.isArray(raw.messages) ? raw.messages : []);
        data = raw && typeof raw === "object" ? Object.assign({}, raw, raw.locked !== true ? { messages: filtered } : {}) : emptyBundle();
      } else {
        const qs = new URLSearchParams({ scope: query.scope, unread_only: query.unread_only ? "1" : "0", days: String(query.days), include_superseded: query.include_superseded ? "1" : "0" });
        data = await V9.apiFetch(`/web/api/relay?${qs.toString()}`);
        if (seq !== relayState.reqSeq) return null;
      }
    } catch (err) {
      if (seq !== relayState.reqSeq) return null;
      if (err && (err.status === 401 || err.status === 403) && typeof V9.handleUnauthorized === "function") { V9.handleUnauthorized("Session locked — enter passphrase to view Relay Room."); return null; }
      if (viewEl) { clearNode(viewEl); viewEl.appendChild(renderEmptyState(0, true, err && err.message ? err.message : "")); }
      return null;
    }
    if (!data || data.locked === true) {
      relayState.bundle = null;
      if (data && data.locked === true && V9.state && isLiveAuth() && !V9.state.demoMode && typeof V9.handleUnauthorized === "function") {
        syncLockedContainers(data.counts, false); V9.handleUnauthorized("Session locked — enter passphrase to view Relay Room."); return data;
      }
      syncLockedContainers(data && data.counts, true); return data;
    }
    relayState.bundle = data; updateCountBadge(data.counts || { active_30d_count: (data.messages || []).length }); renderRelayView(data);
    return data;
  }

  function initRelay(opts) { relayState.initialized = true; return loadRelay(opts); }
  function reset() {
    relayState.reqSeq += 1; relayState.filterKey = "all"; relayState.hideSuperseded = true;
    relayState.selectedId = ""; relayState.expandedIds.clear(); relayState.expandedReceiptIds.clear();
    relayState.bundle = null; relayState.lockedCounts = null;
    clearNode(document.getElementById("v9RelayView")); clearNode(document.getElementById("v9RelayLockedCard")); updateCountBadge(0);
  }
  V9.Relay = { initRelay, loadRelay, loadLockedCounts, renderLockedCard, updateCountBadge, refreshCountBadge, reset };
})();
