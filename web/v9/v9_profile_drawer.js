/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 -- Right Slide-Over Profile, Settings, About, Newsfeed & Issue Drawer */
(() => {
  "use strict";
  const root = typeof window !== "undefined" ? window : globalThis;
  root.AgyV9 = root.AgyV9 || root.V9 || {};
  const V9 = root.AgyV9;
  if (!root.V9) root.V9 = V9;

  const DRAWER_SECTIONS = ["profile", "leases", "appearance", "security", "budget", "notifications", "updates", "newsfeed", "support"];
  const SETTINGS_SUBTABS = new Set(["appearance", "security", "budget", "quota", "notifications", "timeouts", "pricing", "alerts"]);
  const SECTION_ALIASES = { settings: "appearance", about: "updates", health: "updates", release: "updates", changelog: "updates", issue: "support", glossary: "support", account: "profile", passkeys: "profile", "active-leases": "leases", active_leases: "leases", timeouts: "security", pricing: "budget", quota: "budget", alerts: "notifications", news: "newsfeed", pulse: "newsfeed" };
  const LEGACY_ALIASES = { appearance: "settings", security: "settings", budget: "settings", quota: "settings", notifications: "settings", timeouts: "settings", pricing: "settings", alerts: "settings", updates: "about", health: "about", release: "about", changelog: "about", support: "issue", glossary: "issue", leases: "profile" };
  const ESC_MAP = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" };
  const boundEvts = new WeakMap();
  let activeSection = "profile", triggerRef = null, wantRestoreFocus = true, pointerDownInside = false, pendingGuideRaf = 0;

  const getEl = (id) => (typeof document !== "undefined" && typeof document.getElementById === "function" ? document.getElementById(id) : null);
  const qsa = (node, sel) => (node && typeof node.querySelectorAll === "function" ? Array.from(node.querySelectorAll(sel)) : []);
  const getDrawer = () => getEl("v9ProfileDrawer");
  const getTrigger = () => getEl("v9ProfileBtn");
  const esc = (v) => (typeof V9.escHtml === "function" ? V9.escHtml(v) : String(v == null ? "" : v).replace(/[&<>"']/g, (c) => ESC_MAP[c]));
  const asciiClean = (v, fb = "") => String(v == null ? "" : v).replace(/[^\x20-\x7E]/g, "").replace(/\s+/g, " ").trim() || fb;
  const fmtCount = (v) => (typeof V9.fmtNum === "function" ? V9.fmtNum(v) : Math.round(Number(v || 0)).toLocaleString("en-US"));
  const isHiddenEl = (el) => !el || el.hidden || el.classList?.contains?.("hidden") || (typeof el.closest === "function" && Boolean(el.closest("[hidden], .hidden")));
  const syncTriggerExpanded = (expanded) => { getTrigger()?.setAttribute?.("aria-expanded", expanded ? "true" : "false"); };

  function bindOnce(el, evt, handler) {
    if (!el || typeof el !== "object" || typeof el.addEventListener !== "function") return;
    let seen = boundEvts.get(el);
    if (!seen) { seen = new Set(); boundEvts.set(el, seen); }
    if (seen.has(evt)) return;
    seen.add(evt);
    el.addEventListener(evt, handler);
  }

  function isOpen() {
    const dlg = getDrawer();
    if (!dlg) return false;
    if (dlg.open) return true;
    const attr = typeof dlg.getAttribute === "function" ? dlg.getAttribute("open") : null;
    return attr !== null && attr !== undefined;
  }

  function resolveSection(sectionName, dlg) {
    const raw = String(sectionName || "").trim().toLowerCase();
    const panels = qsa(dlg, "[data-drawer-panel]").map((p) => String(p.getAttribute?.("data-drawer-panel") || "").trim().toLowerCase()).filter(Boolean);
    const tabs = qsa(dlg, "[data-drawer-tab]").map((t) => String(t.getAttribute?.("data-drawer-tab") || "").trim().toLowerCase()).filter(Boolean);
    const avail = panels.length ? panels : (tabs.length ? tabs : DRAWER_SECTIONS);
    if (avail.includes(raw)) return raw;
    const viaHelper = typeof V9.OverlayHelpers?.resolveSectionId === "function" ? V9.OverlayHelpers.resolveSectionId(raw) : "";
    const alias = (viaHelper && avail.includes(viaHelper)) ? viaHelper : SECTION_ALIASES[raw];
    if (alias && avail.includes(alias)) return alias;
    const legacy = LEGACY_ALIASES[raw];
    if (legacy && avail.includes(legacy)) return legacy;
    return avail.includes("profile") ? "profile" : (avail[0] || "profile");
  }

  function syncProfileHeader() {
    const st = (V9.state = V9.state || {});
    const statusEl = getEl("v9ProfileAuthStatus");
    if (statusEl) {
      const isDemo = Boolean(st.demoMode);
      const isLive = typeof V9.isLiveAuthenticated === "function" ? V9.isLiveAuthenticated() : Boolean(!isDemo && (st.sessionUnlocked || st.passphrase));
      statusEl.textContent = isDemo ? "Demo Snapshot" : (isLive ? (st.authMethod === "passkey" ? "Passkey Active" : "Session Unlocked") : "Locked");
    }
    const pillEl = getEl("v9ProfileReadinessPill");
    if (pillEl) {
      const rel = st.releaseInfo || st.bundle?.version_info || null;
      const ready = Boolean(st.bundle && !st.bundle.error);
      const hasUpdate = Boolean(rel && rel.update_available && !rel.opt_out);
      pillEl.textContent = hasUpdate ? "Update Ready" : (ready ? "GitHub Ready" : "Standby");
      pillEl.setAttribute?.("data-state", hasUpdate ? "warn" : (ready ? "nominal" : "muted"));
    }
    try { V9.GitHubAuth?.syncUI?.(); } catch (_err) {}
  }

  function scrollTabIntoView(btn) {
    const host = btn?.parentElement || btn?.parentNode;
    if (!host || typeof host.scrollLeft !== "number" || !(host.scrollWidth > host.clientWidth)) return;
    if (typeof btn.offsetLeft !== "number" || typeof btn.offsetWidth !== "number") return;
    const left = btn.offsetLeft - 16, right = btn.offsetLeft + btn.offsetWidth + 16;
    if (left < host.scrollLeft) host.scrollLeft = Math.max(0, left);
    else if (right > host.scrollLeft + host.clientWidth) host.scrollLeft = Math.max(0, right - host.clientWidth);
  }

  const getPlotGuide = () => (typeof window !== "undefined" ? window.AgyV9?.PlotGuide : null) || root.AgyV9?.PlotGuide || V9.PlotGuide;
  const anchorMatchesGuide = (anchor) => { const pg = getPlotGuide(); return Boolean(anchor && getEl("v9PlotGuideHost") && pg && (typeof pg.hasCard === "function" ? pg.hasCard(anchor) : typeof pg.scrollToCard === "function")); };
  function cancelPendingGuideRaf() {
    if (!pendingGuideRaf) return;
    const cancelRaf = typeof root.cancelAnimationFrame === "function" ? root.cancelAnimationFrame.bind(root) : (typeof cancelAnimationFrame === "function" ? cancelAnimationFrame : null);
    if (cancelRaf) cancelRaf(pendingGuideRaf); pendingGuideRaf = 0;
  }
  function scrollToGuideAnchor(anchor, dlg) {
    cancelPendingGuideRaf();
    const pg = getPlotGuide();
    if (!anchor || !getEl("v9PlotGuideHost") || typeof pg?.scrollToCard !== "function") return false;
    const run = () => {
      pendingGuideRaf = 0;
      if (!isOpen() || activeSection !== "support") return false;
      let ok = false; try { ok = Boolean(pg.scrollToCard(anchor)); } catch (_err) {}
      if (!ok && dlg) focusFirstInDrawer(dlg);
      return ok;
    };
    const raf = typeof root.requestAnimationFrame === "function" ? root.requestAnimationFrame.bind(root) : (typeof requestAnimationFrame === "function" ? requestAnimationFrame : null);
    if (raf) { if (!anchorMatchesGuide(anchor)) return false; pendingGuideRaf = raf(run); return true; }
    return run();
  }

  function runSectionHooks(next, opts) {
    const safe = (fn) => { try { fn?.(); } catch (_err) {} };
    if (next === "profile") { syncProfileHeader(); safe(() => V9.Passkeys?.syncSettingsSection?.()); }
    else if (next === "leases") safe(() => V9.Passkeys?.syncSettingsSection?.());
    else if (next === "appearance" || next === "budget") safe(() => { V9.Settings?.bindEvents?.(); V9.Settings?.syncUI?.(); });
    else if (next === "security") safe(() => { V9.Settings?.bindEvents?.(); V9.Passkeys?.syncSettingsSection?.(); });
    else if (next === "notifications") safe(() => { V9.Notifications?.syncSettingsSection?.(); V9.OverlayHelpers?.renderAutoDismissCard?.(getEl("v9NotificationsAutoDismissMount")); });
    else if (next === "updates" || next === "about") { safe(() => { V9.AboutModal?.render?.(); if (next === "updates") { V9.Settings?.bindEvents?.(); V9.Settings?.syncUI?.(); } }); if (V9.state?.bundle) renderHealthDrawer(V9.state.bundle); }
    else if (next === "newsfeed") renderNewsfeedCard();
    else if (next === "support" || next === "issue") { renderIssueCard(); if (next === "support") safe(() => { V9.AboutModal?.render?.(); getPlotGuide()?.render?.(); }); }
    else if (next === "settings") { safe(() => { V9.Settings?.bindEvents?.(); V9.Settings?.syncUI?.(); }); if (opts?.tab && typeof V9.Settings?.setActiveTab === "function") safe(() => V9.Settings.setActiveTab(opts.tab)); }
  }

  function switchSection(sectionName, opts) {
    cancelPendingGuideRaf();
    const dlg = getDrawer(), prevSection = activeSection, next = resolveSection(opts?.tab ? opts.tab : sectionName, dlg);
    activeSection = next;
    if (prevSection === "support" && next !== "support") { try { getPlotGuide()?.clearHighlights?.(); } catch (_err) {} }
    if (dlg) {
      if (prevSection && prevSection !== next && !opts?.anchor) { const body = dlg.querySelector?.(".v9-drawer-body"); if (body) body.scrollTop = 0; }
      qsa(dlg, "[data-drawer-tab]").forEach((btn) => {
        const isSel = String(btn.getAttribute?.("data-drawer-tab") || "").trim().toLowerCase() === next;
        btn.setAttribute?.("aria-selected", isSel ? "true" : "false");
        btn.setAttribute?.("tabindex", isSel ? "0" : "-1");
        btn.classList?.toggle?.("is-active", isSel);
        if (isSel) { btn.setAttribute?.("aria-current", "page"); scrollTabIntoView(btn); if (opts?.focusTab) btn.focus?.(); }
        else btn.removeAttribute?.("aria-current");
      });
      qsa(dlg, "[data-drawer-panel]").forEach((panel) => {
        const isMatch = String(panel.getAttribute?.("data-drawer-panel") || "").trim().toLowerCase() === next;
        panel.hidden = !isMatch;
        if (isMatch) { panel.removeAttribute?.("hidden"); panel.classList?.remove?.("hidden"); }
        else panel.setAttribute?.("hidden", "");
      });
    }
    if (next !== "leases") { try { V9.Passkeys?.stopLeaseTicker?.(); } catch (_err) {} }
    const picker = getEl("v9OverlaySectionPicker");
    if (picker) { if (typeof V9.OverlayHelpers?.syncPicker === "function") V9.OverlayHelpers.syncPicker(picker, next); else picker.value = next; }
    runSectionHooks(next, opts);
    if (next === "support" && opts?.anchor && !opts._deferScroll) scrollToGuideAnchor(opts.anchor, dlg);
    return next;
  }

  function focusFirstInDrawer(dlg) {
    if (!dlg) return;
    const focusables = qsa(dlg, 'button:not([disabled]), [href], input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])');
    const target = focusables.find((el) => !isHiddenEl(el)) || qsa(dlg, '[data-drawer-tab][aria-selected="true"]')[0] || dlg;
    target?.focus?.();
  }

  function openSection(sectionName, opts) {
    const dlg = getDrawer();
    if (!dlg) return false;
    init({ skipSwitch: true });
    wantRestoreFocus = true;
    const optObj = opts && typeof opts === "object" ? opts : {};
    triggerRef = optObj.triggerEl || getTrigger() || triggerRef || null;
    const rawLower = String(sectionName || "").trim().toLowerCase();
    const subTab = optObj.tab || (SETTINGS_SUBTABS.has(rawLower) ? rawLower : "");
    const switchOpts = subTab ? { ...optObj, tab: subTab } : (Object.keys(optObj).length ? optObj : undefined);
    switchSection(sectionName || activeSection || "profile", switchOpts ? { ...switchOpts, _deferScroll: true } : undefined);
    if (dlg.style) dlg.style.zIndex = "9500";
    if (!isOpen()) {
      if (typeof dlg.showModal === "function") { try { dlg.showModal(); } catch (_err) {} }
      if (!isOpen()) { dlg.open = true; dlg.setAttribute?.("open", ""); }
    }
    syncTriggerExpanded(true);
    const anchored = activeSection === "support" && optObj.anchor ? scrollToGuideAnchor(optObj.anchor, dlg) : false;
    if (!anchored) focusFirstInDrawer(dlg);
    try { const p = V9.GitHubAuth?.refreshStatus?.(); if (p && typeof p.catch === "function") p.catch(() => {}); } catch (_err) {}
    return true;
  }

  function close(restoreFocus) {
    pointerDownInside = false; cancelPendingGuideRaf(); try { getPlotGuide()?.clearHighlights?.(); } catch (_err) {}
    const dlg = getDrawer();
    const shouldRestore = restoreFocus !== false;
    wantRestoreFocus = shouldRestore;
    syncTriggerExpanded(false);
    if (!dlg) return false;
    if (isOpen()) {
      wantRestoreFocus = false;
      if (typeof dlg.close === "function") { try { dlg.close(); } catch (_err) {} }
      if (isOpen()) { dlg.open = false; dlg.removeAttribute?.("open"); }
    }
    if (shouldRestore) (triggerRef || getTrigger())?.focus?.();
    return true;
  }

  function buildHealthMetricsHtml(mh, ph, rt, bk, verText) {
    const comp = Number(mh.compliant_500 ?? 0), tot = Number(mh.total_modules ?? 0);
    const warn = Number(mh.warning_501_650 ?? 0), over = Number(mh.violations_over_650 ?? 0);
    const sym = Number(ph.total_symbols ?? mh.total_symbols ?? 0);
    const slots = Number(rt.active_slots ?? 0), pinned = Number(rt.pinned_calls ?? 0), auto = Number(rt.auto_resolved_calls ?? 0);
    const bkLbl = asciiClean(bk.status_label || (bk.ok ? "SYNCED" : "--"), "--");
    const bkMeta = [asciiClean(bk.age || bk.last_sync_age || ""), asciiClean(bk.short_sha || bk.sha || "")].filter(Boolean).join(" | ");
    return '<div class="v9-health-grid">'
      + `<div class="v9-health-metric"><span class="v9-health-lbl">Modular Hygiene</span><span class="v9-health-val v9-mono-num">${fmtCount(comp)}/${fmtCount(tot)} &lt;=500L</span><span class="v9-health-sub v9-mono-num">${fmtCount(warn)} warn | ${fmtCount(over)} &gt;650L</span></div>`
      + `<div class="v9-health-metric"><span class="v9-health-lbl">Praxis &amp; Release</span><span class="v9-health-val v9-mono-num">${fmtCount(sym)} symbols</span><span class="v9-health-sub v9-mono-num">${esc(verText)}</span></div>`
      + `<div class="v9-health-metric"><span class="v9-health-lbl">Routing Slots</span><span class="v9-health-val v9-mono-num">${fmtCount(slots)} active</span><span class="v9-health-sub v9-mono-num">${fmtCount(pinned)} pinned / ${fmtCount(auto)} auto</span></div>`
      + `<div class="v9-health-metric"><span class="v9-health-lbl">3-2-1 Backup</span><span class="v9-health-val v9-mono-num">${esc(bkLbl)}</span><span class="v9-health-sub v9-mono-num">${esc(bkMeta || "Snapshot current")}</span></div>`
      + "</div>";
  }

  function buildWatchlistHtml(watch) {
    if (!Array.isArray(watch) || !watch.length) return "";
    const rows = watch.slice(0, 10).map((m) => {
      const lines = Number(m?.lines || 0), state = lines > 650 ? "fault" : (lines > 500 ? "warn" : "nominal");
      const full = String(m?.name || "--");
      const shortName = full.replace(/^(?:src\/agy_nexus\/|web\/v9\/|tests\/|scripts\/)/, "");
      return `<tr><td class="v9-health-mod-name" title="${esc(full)}">${esc(shortName)}</td><td class="num v9-mono-num">${fmtCount(lines)}</td><td class="num v9-mono-num">${fmtCount(m?.symbols || 0)}</td><td><span class="va-pill v9-health-pill" data-variant="status" data-state="${state}">${esc(asciiClean(m?.status || "ok", "ok"))}</span></td></tr>`;
    }).join("");
    return '<div class="va-table-wrap v9-table-scroll v9-health-table-wrap" tabindex="0" role="region" aria-label="Module size watchlist">'
      + '<table class="v9-table booktabs"><thead><tr><th scope="col">Module</th><th scope="col" class="num">Lines</th><th scope="col" class="num">Sym</th><th scope="col">Status</th></tr></thead>'
      + `<tbody>${rows}</tbody></table></div>`;
  }

  function renderHealthDrawer(healthData) {
    const data = healthData === undefined ? (V9.state?.bundle || null) : healthData;
    const titleEl = getEl("v9HealthDrawerTitle");
    if (data && data.project_scope && typeof V9.ProjectView?.renderProjectHealthDrawer === "function") {
      const ok = V9.ProjectView.renderProjectHealthDrawer(data);
      const dSum = getEl("v9HealthDrawerSummary"), pSum = getEl("v9HealthSummary");
      if (dSum && pSum) dSum.textContent = pSum.textContent || "";
      if (ok) return true;
    }
    if (titleEl) titleEl.textContent = "Workstation Code Health, Routing & 3-2-1 Backup";
    const section = getEl("v9AboutHealthSection");
    let bodyEl = getEl("v9HealthBody");
    if (!bodyEl && section && typeof document !== "undefined" && typeof document.createElement === "function") {
      bodyEl = document.createElement("div");
      bodyEl.id = "v9HealthBody";
      section.appendChild(bodyEl);
    }
    const sumEls = [getEl("v9HealthDrawerSummary"), getEl("v9HealthSummary")].filter(Boolean);
    if (!data || typeof data !== "object") {
      const emptySum = healthData === null ? "" : "Awaiting health telemetry";
      sumEls.forEach((el) => { el.textContent = emptySum; });
      if (bodyEl) bodyEl.innerHTML = healthData === null ? "" : '<p class="v9-health-empty">Workstation health telemetry will populate after unlock.</p>';
      return false;
    }
    const ch = data.code_health || (data.modular_hygiene || data.polyglot_health ? data : {});
    const mh = ch.modular_hygiene || data.modular_hygiene || data || {};
    const ph = ch.polyglot_health || data.polyglot_health || {};
    const rt = data.routing_telemetry || data.routing || {}, bk = data.backup_321 || data.backup || {};
    const verText = asciiClean(ch.version?.status_label || ch.version?.installed || data.version || V9.state?.releaseInfo?.installed_version || "5.6.4", "5.6.4");
    const sumText = `${Number(mh.compliant_500 ?? 0)}/${Number(mh.total_modules ?? 0)} <=500L | ${Number(mh.violations_over_650 ?? 0)} >650L | Slots ${Number(rt.active_slots ?? 0)} | Backup ${asciiClean(bk.short_sha || bk.status_label || "--", "--")}`;
    sumEls.forEach((el) => { el.textContent = sumText; });
    if (bodyEl) bodyEl.innerHTML = buildHealthMetricsHtml(mh, ph, rt, bk, verText) + buildWatchlistHtml(mh.watchlist_and_exceptions);
    return true;
  }

  function setSlotContent(slotId, htmlOrNode) {
    const slot = getEl(slotId);
    if (!slot) return false;
    if (typeof slot.replaceChildren === "function") slot.replaceChildren();
    else while (slot.firstChild) slot.removeChild(slot.firstChild);
    if (htmlOrNode == null || htmlOrNode === "") return true;
    if (typeof htmlOrNode === "string") { slot.innerHTML = htmlOrNode; return true; }
    if (Array.isArray(htmlOrNode)) {
      htmlOrNode.forEach((item) => {
        if (item && typeof item === "object") slot.appendChild(item);
        else if (item != null && document?.createTextNode) slot.appendChild(document.createTextNode(String(item)));
      });
      return true;
    }
    if (typeof htmlOrNode === "object") { slot.appendChild(htmlOrNode); return true; }
    slot.textContent = String(htmlOrNode);
    return true;
  }

  const setNewsfeedSlot = (htmlOrNode) => setSlotContent("v9DrawerNewsfeedSlot", htmlOrNode);
  const setIssueSlot = (htmlOrNode) => setSlotContent("v9DrawerIssueSlot", htmlOrNode);

  function resolveCatalogSync() {
    const b = V9.state?.bundle;
    if (!b) return null;
    if (b.catalog_sync && typeof b.catalog_sync === "object") return b.catalog_sync;
    const gab = b.gemini_api_budget || {}, pc = b.pricing_catalog || {};
    const ver = String(gab.catalog_version || pc.catalog_version || pc.version || "").trim(), rev = pc.catalog_revision ?? 1;
    return { effective_revision: rev, upstream_revision: rev, local_version: ver || undefined, diff: { revision_from: rev, revision_to: rev, updated_at: ver || "bundled", summary_lines: [ver ? `Price Book ${ver}` : "Bundled Price Book"] } };
  }

  function safeHttpsUrl(raw) {
    const s = String(raw || "").trim();
    if (!/^https:\/\//i.test(s)) return "";
    try { const u = typeof URL === "function" ? new URL(s) : null; return !u || u.protocol === "https:" ? (u ? u.href : s) : ""; } catch (_) { return ""; }
  }

  function getReleaseSnapshot() {
    const st = V9.state || {};
    const fromAbout = typeof V9.AboutModal?.resolveReleaseInfo === "function" ? V9.AboutModal.resolveReleaseInfo() : null;
    const rel = st.releaseInfo || st.bundle?.version_info || fromAbout || {};
    const ch = st.bundle?.code_health || {};
    const verRaw = st.releaseInfo?.installed_version || st.bundle?.version_info?.installed_version || ch.version?.installed || st.bundle?.version || (fromAbout?.installed_version !== "5.0.0" ? fromAbout?.installed_version : "") || st.version || "5.6.4";
    const ver = asciiClean(String(verRaw).replace(/^v/i, ""), "5.6.4");
    const src = String(rel.source || rel.notes_source || (st.demoMode ? "demo" : "local_changelog")).toLowerCase();
    const srcLabel = src.includes("github") ? "GitHub Release" : (src.includes("demo") ? "Demo Snapshot" : "Local CHANGELOG");
    const rawNotes = String(rel.release_notes || rel.notes || fromAbout?.notes || "").trim();
    const highlights = rawNotes
      ? rawNotes.split(/\r?\n/).map((l) => l.replace(/^(?:[-*+]\s+|#+\s+)/, "").trim()).filter((l) => l && !/^current release$/i.test(l)).slice(0, 3)
      : ["Quiet UI metrology dashboard with live 5h/7d quota pacers and burn forensics.", "Studio-density profile drawer with code health watchlist and Price Book sync."];
    return { ver, srcLabel, highlights, updateReady: Boolean(rel.update_available && !rel.opt_out) };
  }

  function renderNewsfeedCard() {
    if (typeof V9.IssueTracker?.renderNewsfeed === "function") {
      try { return V9.IssueTracker.renderNewsfeed(); } catch (_err) {}
    }
    const rel = getReleaseSnapshot();
    const sync = resolveCatalogSync();
    const fmtMd = (v) => (typeof V9.UiShared?.formatInlineCodeHtml === "function" ? V9.UiShared.formatInlineCodeHtml(v, "v9-about-code") : String(v == null ? "" : v).split(/(`[^`]+`)/g).map((s, i) => (i % 2 === 1 ? `<code class="v9-about-code">${esc(s.slice(1, -1))}</code>` : esc(s.replace(/`/g, "")))).join(""));
    const effRev = sync?.effective_revision ?? 1, upRev = sync?.upstream_revision ?? effRev;
    const catVer = asciiClean(sync?.local_version || sync?.diff?.updated_at || "bundled", "bundled");
    const catStatus = sync ? (effRev < upRev ? `Update available (rev ${effRev} -> ${upRev})` : `Synced (rev ${effRev})`) : "Bundled baseline (rev 1)";
    const catLine = Array.isArray(sync?.diff?.summary_lines) && sync.diff.summary_lines.length ? asciiClean(sync.diff.summary_lines[0], `Price Book ${catVer}`) : `Price Book ${catVer}`;
    const cleanLines = rel.highlights.map((line) => asciiClean(line, "")).filter(Boolean);
    const split = typeof V9.OverlayHelpers?.splitProseAndTechnical === "function" ? V9.OverlayHelpers.splitProseAndTechnical(cleanLines) : { prose: cleanLines, technical: [] };
    const itemsHtml = split.prose.map((line) => `<li>${fmtMd(line)}</li>`).join("");
    const techHtml = split.technical.length && typeof V9.OverlayHelpers?.buildTechDetailsHtml === "function" ? V9.OverlayHelpers.buildTechDetailsHtml(split.technical) : "";
    const badgeState = rel.updateReady ? "warn" : "nominal", badgeText = rel.updateReady ? "Update Ready" : "Current";
    const html = '<div class="v9-drawer-feed-list"><article class="v9-drawer-feed-card">'
      + `<div class="v9-drawer-card-head"><h3>Release Highlights <span class="v9-mono-num">v${esc(rel.ver)}</span></h3><span class="va-pill" data-variant="status" data-state="${badgeState}">${esc(badgeText)}</span></div>`
      + `<p class="v9-drawer-card-meta">Source: ${esc(rel.srcLabel)}</p>${itemsHtml ? `<ul class="v9-drawer-card-list">${itemsHtml}</ul>` : ""}${techHtml}</article>`
      + `<article class="v9-drawer-feed-card"><div class="v9-drawer-card-head"><h3>Price Book Catalog</h3><span class="va-pill" data-variant="status" data-state="nominal">Active</span></div><p class="v9-drawer-card-meta">${esc(catStatus)} &middot; ${fmtMd(catLine)}</p></article>`
      + '<article class="v9-drawer-feed-card is-muted"><div class="v9-drawer-card-head"><h3>Community Pulse</h3><span class="va-pill" data-variant="status" data-state="muted">Standby</span></div><p class="v9-drawer-card-meta">Local release highlights and catalog sync active. Live Community Pulse syncs when connected.</p></article></div>';
    return setNewsfeedSlot(html);
  }

  function buildIssueDiagnostics() {
    const st = V9.state || {}, rel = getReleaseSnapshot();
    const docEl = typeof document !== "undefined" ? document.documentElement : null;
    const theme = asciiClean(docEl?.getAttribute?.("data-theme") || docEl?.dataset?.theme || st.theme || "auto", "auto");
    const density = asciiClean(docEl?.getAttribute?.("data-density") || docEl?.dataset?.density || st.density || "studio", "studio");
    const vw = Number(root.innerWidth || 0), vh = Number(root.innerHeight || 0);
    const viewport = vw > 0 && vh > 0 ? `${vw}x${vh}` : "unavailable";
    const scope = asciiClean(st.bundle?.project_scope?.project_name || st.soloProject || st.selectedProjectId || st.selectedProject || st.bundle?.project || "All Workspaces", "All Workspaces");
    const mh = st.bundle?.code_health?.modular_hygiene || null;
    const health = mh ? `${Number(mh.compliant_500 ?? 0)}/${Number(mh.total_modules ?? 0)} <=500L (${Number(mh.violations_over_650 ?? 0)} >650L)` : "Awaiting telemetry";
    const fields = [["App Version", `v${rel.ver}`], ["Release Source", rel.srcLabel], ["Theme / Density", `${theme} / ${density}`], ["Viewport", viewport], ["Active Scope", scope], ["Code Health Summary", health]];
    return { fields, text: fields.map(([k, v]) => `${k}: ${v}`).join("\n") };
  }

  async function copyDiagnosticsText(text, btn) {
    let copied = false;
    try { if (typeof navigator !== "undefined" && navigator.clipboard?.writeText) { await navigator.clipboard.writeText(text); copied = true; } } catch (_) {}
    if (!copied && typeof document !== "undefined" && document.body && typeof document.createElement === "function" && typeof document.execCommand === "function") {
      const ta = document.createElement("textarea"); ta.value = text; ta.setAttribute?.("readonly", "");
      if (ta.style) { ta.style.position = "fixed"; ta.style.opacity = "0"; }
      document.body.appendChild(ta); ta.select?.();
      try { copied = Boolean(document.execCommand("copy")); } catch (_) {}
      document.body.removeChild(ta);
    }
    if (btn) {
      if (btn.dataset && !btn.dataset.origLabel) btn.dataset.origLabel = btn.textContent || "Copy Diagnostics";
      btn.textContent = "Copied";
      if (typeof setTimeout === "function") setTimeout(() => { btn.textContent = btn.dataset?.origLabel || "Copy Diagnostics"; }, 1800);
    }
    V9.showToast?.("Copied diagnostics summary");
  }

  function renderIssueCard() {
    if (typeof V9.IssueTracker?.renderIssueHub === "function") { try { return V9.IssueTracker.renderIssueHub(); } catch (_err) {} }
    const diag = buildIssueDiagnostics(), ver = getReleaseSnapshot().ver;
    const rowsHtml = diag.fields.map(([k, v]) => `<div class="v9-diag-row"><dt>${esc(k)}</dt><dd class="v9-mono-num" data-diag-key="${esc(k.toLowerCase().replace(/[^a-z0-9]+/g, "-"))}">${esc(v)}</dd></div>`).join("");
    const titleParam = encodeURIComponent(`[${diag.fields[0][1]}] Issue Report`);
    const bodyParam = encodeURIComponent(`### Environment Diagnostics\n\`\`\`\n${diag.text}\n\`\`\`\n\n### Steps to Reproduce\n`);
    const issueUrl = safeHttpsUrl(`https://github.com/FrankXLT/agy-nexus-mcp/issues/new?title=${titleParam}&body=${bodyParam}`);
    const html = '<div class="v9-drawer-feed-list"><article class="v9-drawer-feed-card">'
      + `<div class="v9-drawer-card-head"><h3>Report New &middot; Issue Diagnostics</h3><span class="va-pill" data-variant="status" data-state="nominal">Ready</span></div><dl class="v9-drawer-diag-grid">${rowsHtml}</dl>`
      + `<div class="v9-drawer-actions"><button type="button" id="v9DrawerCopyDiagBtn" class="v9-nav-btn">Copy Diagnostics</button><a class="v9-nav-btn v9-btn-primary" href="${esc(issueUrl)}" target="_blank" rel="noopener noreferrer">Open GitHub Issue</a></div></article>`
      + `<article class="v9-drawer-feed-card is-muted"><div class="v9-drawer-card-head"><h3>Known on This Version</h3><span class="va-pill" data-variant="status" data-state="muted">v${esc(ver)}</span></div><p class="v9-drawer-card-meta">Connect issue tracker to check known issues on v${esc(ver)}.</p></article>`
      + '<article class="v9-drawer-feed-card is-muted"><div class="v9-drawer-card-head"><h3>My Issues</h3><span class="va-pill" data-variant="status" data-state="muted">Standby</span></div><p class="v9-drawer-card-meta">Sign in with GitHub to inspect your reported issues.</p></article></div>';
    const ok = setIssueSlot(html);
    const btn = getEl("v9DrawerCopyDiagBtn") || getEl("v9DrawerIssueSlot")?.querySelector?.("#v9DrawerCopyDiagBtn");
    bindOnce(btn, "click", () => copyDiagnosticsText(buildIssueDiagnostics().text, btn));
    return ok;
  }

  function handlePriceBookClick() {
    const banner = V9.CatalogBanner;
    if (!banner || typeof banner.openDiffModal !== "function") return;
    let sync = resolveCatalogSync();
    if (!sync && typeof banner.renderDiffHtml === "function") {
      sync = { effective_revision: 1, upstream_revision: 1, diff: { revision_from: 1, revision_to: 1, updated_at: "bundled", summary_lines: ["Bundled Price Book"] } };
    }
    if (sync) banner.openDiffModal(sync); else banner.openDiffModal();
  }

  async function handleLockClick() {
    close(false);
    if (typeof V9.Lock?.lockNow === "function") { await V9.Lock.lockNow(); return; }
    const st = V9.state || {};
    const isLive = typeof V9.isLiveAuthenticated === "function" ? V9.isLiveAuthenticated() : Boolean(!st.demoMode && (st.sessionUnlocked || st.passphrase));
    if (isLive && typeof V9.Passkeys?.logoutSession === "function") { await V9.Passkeys.logoutSession(true); return; }
    if (typeof V9.lockDashboard === "function") { V9.lockDashboard(""); V9.Passkeys?.probeAuthStatus?.(); return; }
    try {
      const base = typeof V9.getBasePath === "function" ? V9.getBasePath() : "";
      if (typeof root.fetch === "function") await root.fetch(`${base}/api/auth/lock`, { method: "POST", credentials: "same-origin" });
    } catch (_err) {}
    getEl("v9AppShell")?.classList?.add?.("hidden");
    getEl("v9AuthOverlay")?.classList?.remove?.("hidden");
  }

  function hasHigherOpenDialog(dlg) {
    return typeof document !== "undefined" && typeof document.querySelectorAll === "function"
      && Array.from(document.querySelectorAll("dialog[open]")).some((d) => d && d !== dlg);
  }

  function isBackdropEvent(dlg, ev) {
    if (!dlg || !ev || ev.target !== dlg) return false;
    const r = typeof dlg.getBoundingClientRect === "function" && Number.isFinite(ev.clientX) && Number.isFinite(ev.clientY) ? dlg.getBoundingClientRect() : null;
    const hasRect = Boolean(r && r.width > 0 && r.height > 0);
    const outside = hasRect && (ev.clientX < r.left || ev.clientX > r.right || ev.clientY < r.top || ev.clientY > r.bottom);
    return !hasRect || outside;
  }

  function handleBackdropClick(dlg, ev) {
    if (!isOpen() || !ev) return;
    if (pointerDownInside) { pointerDownInside = false; return; }
    if (isBackdropEvent(dlg, ev)) close(true);
  }

  function handleDrawerKeydown(dlg, ev) {
    if (!ev || !isOpen()) return;
    if (ev.key === "Escape") {
      if (hasHigherOpenDialog(dlg)) return;
      ev.preventDefault?.(); ev.stopPropagation?.(); close(true); return;
    }
    if (ev.key !== "Tab") return;
    const items = qsa(dlg, 'button:not([disabled]), [href], input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])').filter((el) => !isHiddenEl(el));
    if (!items.length) return;
    const first = items[0], last = items[items.length - 1], active = typeof document !== "undefined" ? document.activeElement : null;
    if (ev.shiftKey && (active === first || !dlg.contains?.(active))) { ev.preventDefault?.(); last.focus?.(); }
    else if (!ev.shiftKey && active === last) { ev.preventDefault?.(); first.focus?.(); }
  }

  function handleTablistKeydown(dlg, ev) {
    const key = ev?.key;
    if (!["ArrowRight", "ArrowLeft", "ArrowDown", "ArrowUp", "Home", "End"].includes(key)) return;
    const tabs = qsa(dlg, "[data-drawer-tab]");
    if (!tabs.length) return;
    ev.preventDefault?.();
    const active = typeof document !== "undefined" ? document.activeElement : null;
    let idx = tabs.indexOf(ev.target);
    if (idx < 0 && active) idx = tabs.indexOf(active);
    if (idx < 0) idx = Math.max(0, tabs.findIndex((t) => String(t.getAttribute?.("data-drawer-tab") || "").toLowerCase() === activeSection));
    const nextIdx = (key === "ArrowRight" || key === "ArrowDown") ? (idx + 1) % tabs.length : ((key === "ArrowLeft" || key === "ArrowUp") ? (idx - 1 + tabs.length) % tabs.length : (key === "Home" ? 0 : tabs.length - 1));
    const nextSection = tabs[nextIdx]?.getAttribute?.("data-drawer-tab");
    if (nextSection) switchSection(nextSection, { focusTab: true });
  }

  function init(opts) {
    const triggerBtn = getTrigger();
    bindOnce(triggerBtn, "click", () => { if (isOpen()) close(true); else openSection(activeSection || "profile", { triggerEl: triggerBtn }); });
    syncTriggerExpanded(isOpen());
    const dlg = getDrawer();
    if (!dlg) return false;
    [getEl("v9ProfileDrawerCloseBtn"), ...qsa(dlg, "[data-drawer-close], [data-close-drawer]")].forEach((b) => bindOnce(b, "click", () => close(true)));
    bindOnce(dlg, "cancel", (ev) => { ev.preventDefault?.(); close(true); });
    bindOnce(dlg, "close", () => { pointerDownInside = false; syncTriggerExpanded(false); if (wantRestoreFocus) (triggerRef || getTrigger())?.focus?.(); wantRestoreFocus = true; });
    bindOnce(dlg, "pointerdown", (ev) => { if (ev) pointerDownInside = !isBackdropEvent(dlg, ev); });
    bindOnce(dlg, "pointercancel", () => { pointerDownInside = false; });
    bindOnce(dlg, "click", (ev) => handleBackdropClick(dlg, ev));
    bindOnce(dlg, "keydown", (ev) => handleDrawerKeydown(dlg, ev));
    const tabs = qsa(dlg, "[data-drawer-tab]");
    tabs.forEach((btn) => bindOnce(btn, "click", () => switchSection(btn.getAttribute?.("data-drawer-tab"))));
    const navEl = getEl("v9DrawerNavTabs"), navHost = tabs[0]?.closest?.('[role="tablist"]') || tabs[0]?.parentElement || null;
    if (navEl) bindOnce(navEl, "keydown", (ev) => handleTablistKeydown(dlg, ev));
    if (navHost && navHost !== navEl && navHost.id !== "v9SettingsTablist") bindOnce(navHost, "keydown", (ev) => handleTablistKeydown(dlg, ev));
    const picker = getEl("v9OverlaySectionPicker");
    if (picker) bindOnce(picker, "change", (ev) => switchSection(ev?.target?.value || picker.value));
    bindOnce(getEl("v9SettingsPriceBookBtn"), "click", handlePriceBookClick);
    bindOnce(getEl("v9LockBtn"), "click", () => { handleLockClick(); });
    if (typeof document !== "undefined") bindOnce(document, "keydown", (ev) => { if (ev?.key === "Escape" && isOpen() && !hasHigherOpenDialog(dlg)) { ev.preventDefault?.(); close(true); } });
    try { V9.GitHubAuth?.init?.(); } catch (_err) {}
    try { V9.IssueTracker?.init?.(); } catch (_err) {}
    renderNewsfeedCard(); renderIssueCard();
    if (!opts?.skipSwitch) {
      const preSelected = tabs.find((t) => t.getAttribute?.("aria-selected") === "true")?.getAttribute?.("data-drawer-tab");
      switchSection(preSelected || activeSection || "profile");
    }
    return true;
  }

  V9.ProfileDrawer = { init, open: openSection, openSection, close, isOpen, switchSection, renderHealthDrawer, setNewsfeedSlot, setIssueSlot, renderNewsfeedCard, renderIssueCard };

  if (typeof document !== "undefined") { if (document.readyState && document.readyState !== "loading") init(); else if (typeof document.addEventListener === "function") document.addEventListener("DOMContentLoaded", () => init(), { once: true }); }
})();
