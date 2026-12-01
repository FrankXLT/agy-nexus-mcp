/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 — About Modal, Release Checker, Safe Changelog, Links & Metric Glossary */
(() => {
  const root = typeof window !== "undefined" ? window : globalThis;
  const V9 = (root.AgyV9 = root.AgyV9 || {});
  const UPGRADE_CMD = "docker compose pull && docker compose up -d && docker restart ag-bridge-mcp";
  const DEMO_OPT_OUT_KEY = "nexus_v9_demo_opt_out";
  const boundEls = new WeakSet();
  let triggerRef = null, refreshing = false, closingInternally = false, copyTimer = null;

  const getEl = (id) => (typeof document !== "undefined" && typeof document.getElementById === "function" ? document.getElementById(id) : null);
  const qsa = (node, sel) => (node && typeof node.querySelectorAll === "function" ? Array.from(node.querySelectorAll(sel)) : []);
  const getState = () => (V9.state = V9.state || {});
  const readStore = (k) => { try { return typeof localStorage !== "undefined" ? localStorage.getItem(k) : null; } catch (_) { return null; } };
  const clearNode = (el) => { if (!el) return; if (typeof el.replaceChildren === "function") el.replaceChildren(); else while (el.firstChild) el.removeChild(el.firstChild); };
  const makeEl = (tag, cls, text) => { const el = document.createElement(tag); if (cls) el.className = cls; if (text != null) el.textContent = String(text); return el; };
  const makeSvgEl = (tag, attrs) => {
    const el = typeof document.createElementNS === "function" ? document.createElementNS("http://www.w3.org/2000/svg", tag) : document.createElement(tag);
    if (attrs && typeof el.setAttribute === "function") Object.entries(attrs).forEach(([k, v]) => el.setAttribute(k, String(v)));
    return el;
  };
  const safeHttpsUrl = (raw) => {
    const s = String(raw || "").trim();
    if (!/^https:\/\//i.test(s)) return "";
    try { const u = typeof URL === "function" ? new URL(s) : null; return !u || u.protocol === "https:" ? (u ? u.href : s) : ""; } catch (_) { return ""; }
  };

  function unwrapVersion(val, fallback) {
    if (typeof val === "string" && val.trim()) return val.trim();
    if (val && typeof val === "object") {
      const inner = val.installed_version || val.installed || val.current || val.version || val.latest_version || val.latest_tag || val.remote;
      if (typeof inner === "string" && inner.trim()) return inner.trim();
    }
    return fallback || "4.4.0";
  }

  function buildFallbackRelease() {
    const st = getState(), ch = st.bundle && st.bundle.code_health ? st.bundle.code_health : null;
    const rawVer = ch && (ch.version || ch.github_version || ch.server_version);
    const ver = unwrapVersion(rawVer, "4.4.0").replace(/^v/i, "");
    const rawLatest = (rawVer && typeof rawVer === "object" && (rawVer.latest_tag || rawVer.latest_version || rawVer.remote)) || ver;
    const latestStr = String(rawLatest).trim();
    return {
      installed_version: ver, latest_version: latestStr.replace(/^v/i, ""), latest_tag: /^v/i.test(latestStr) ? latestStr : `v${latestStr}`,
      update_available: Boolean(rawVer && typeof rawVer === "object" && rawVer.update_available),
      opt_out: Boolean(st.demoMode && readStore(DEMO_OPT_OUT_KEY) === "1"),
      source: st.demoMode ? "demo" : "local_changelog",
      notes: "## Current Release\n- Quiet UI metrology dashboard with live 5h/7d quota pacers, burn forensics, and session replay.\n- Local CHANGELOG fallback active when offline or in Demo snapshot mode.",
      contributors: Array.isArray(ch && ch.contributors) ? ch.contributors : [],
    };
  }

  function extractReleaseMeta(input) {
    if (!input || typeof input !== "object") return null;
    if (input.version_info && typeof input.version_info === "object") return input.version_info;
    return ("installed_version" in input || "latest_tag" in input || "latest_version" in input || "update_available" in input || "opt_out" in input) ? input : null;
  }

  function resolveReleaseInfo() {
    const st = getState();
    const merged = Object.assign({}, buildFallbackRelease(), st.releaseInfo || (st.bundle && st.bundle.version_info) || {});
    if (st.demoMode && readStore(DEMO_OPT_OUT_KEY) === "1") merged.opt_out = true;
    return merged;
  }

  function applyReleaseState(meta) {
    if (!meta || typeof meta !== "object") return null;
    const st = getState(), next = Object.assign({}, buildFallbackRelease(), st.releaseInfo || {}, meta);
    if (st.demoMode) next.opt_out = readStore(DEMO_OPT_OUT_KEY) === "1" ? true : Boolean(meta.opt_out);
    st.releaseInfo = next;
    const dot = getEl("v9UpdateDot"), showDot = Boolean(next.update_available === true && !next.opt_out);
    dot?.classList?.toggle?.("hidden", !showDot);
    dot?.setAttribute?.("aria-hidden", String(!showDot));
    if (typeof V9.Settings?.syncUI === "function") V9.Settings.syncUI();
    const dlg = getEl("v9AboutDialog");
    if (dlg && dlg.open) render(next);
    return next;
  }

  async function syncUpdateDot(releaseMeta) {
    const direct = extractReleaseMeta(releaseMeta);
    if (direct) return applyReleaseState(direct);
    const st = getState();
    const localMeta = extractReleaseMeta(st.bundle && st.bundle.version_info) || extractReleaseMeta(st.releaseInfo);
    if (localMeta) return applyReleaseState(localMeta);
    if (st.demoMode || typeof V9.apiFetch !== "function") return applyReleaseState(buildFallbackRelease());
    try {
      const res = await V9.apiFetch("/web/api/release/metadata");
      if (res && !res.error && !res.locked) return applyReleaseState(res);
    } catch (_) {}
    return applyReleaseState(buildFallbackRelease());
  }

  function appendInlineMarkdown(parent, line) {
    const tokenRe = /(`[^`]+`|\*\*[^*]+\*\*|\[[^\]]+\]\([^)\s]+\))/g;
    let last = 0, m;
    while ((m = tokenRe.exec(line)) !== null) {
      if (m.index > last) parent.appendChild(document.createTextNode(line.slice(last, m.index)));
      const tok = m[0];
      if (tok.startsWith("`")) parent.appendChild(makeEl("code", "v9-about-code", tok.slice(1, -1)));
      else if (tok.startsWith("**")) parent.appendChild(makeEl("strong", "", tok.slice(2, -2)));
      else if (tok.startsWith("[")) {
        const splitIdx = tok.indexOf("]("), label = tok.slice(1, splitIdx), url = safeHttpsUrl(tok.slice(splitIdx + 2, -1));
        if (url) {
          const a = makeEl("a", "v9-about-md-link", label);
          a.setAttribute("href", url); a.setAttribute("target", "_blank"); a.setAttribute("rel", "noopener noreferrer");
          parent.appendChild(a);
        } else parent.appendChild(document.createTextNode(label));
      }
      last = tokenRe.lastIndex;
    }
    if (last < line.length) parent.appendChild(document.createTextNode(line.slice(last)));
  }

  function renderMarkdownNotes(meta) {
    const container = getEl("v9AboutNotes");
    if (!container || typeof document === "undefined") return;
    clearNode(container);
    const rawSrc = String(meta.source || meta.notes_source || "").toLowerCase();
    const srcLabel = rawSrc.includes("github") ? "GitHub Release" : (rawSrc.includes("demo") ? "Demo Snapshot" : "Local CHANGELOG Fallback");
    const srcEl = getEl("v9AboutNotesSource") || getEl("v9AboutSource");
    if (srcEl) srcEl.textContent = srcLabel;
    else container.appendChild(makeEl("div", "v9-about-notes-source", `Source: ${srcLabel}`));

    const rawNotes = String(meta.release_notes || meta.notes || meta.body || meta.changelog || "").trim();
    if (!rawNotes) { container.appendChild(makeEl("p", "v9-about-md-p", "Release notes are unavailable offline. Inspect CHANGELOG.md in the repository for details.")); return; }
    let ul = null;
    rawNotes.split(/\r?\n/).slice(0, 240).forEach((rawLine) => {
      const line = rawLine.trim();
      if (!line) { ul = null; return; }
      const heading = line.match(/^#{1,4}\s+(.+)$/);
      if (heading) { ul = null; const h = makeEl("h4", "v9-about-md-h"); appendInlineMarkdown(h, heading[1]); container.appendChild(h); return; }
      const bullet = line.match(/^[-*+]\s+(.+)$/);
      if (bullet) {
        if (!ul) { ul = makeEl("ul", "v9-about-md-list"); container.appendChild(ul); }
        const li = makeEl("li", "v9-about-md-li"); appendInlineMarkdown(li, bullet[1]); ul.appendChild(li);
        return;
      }
      ul = null;
      const p = makeEl("p", "v9-about-md-p"); appendInlineMarkdown(p, line); container.appendChild(p);
    });
  }

  function applyBadgeStyle(badgeEl, meta) {
    if (!badgeEl) return;
    const isPaused = Boolean(meta.opt_out), isUpdate = !isPaused && meta.update_available === true;
    const statusKey = isPaused ? "paused" : (isUpdate ? "update-available" : "up-to-date");
    badgeEl.textContent = isPaused ? "Update Checks Paused" : (isUpdate ? "Update Available" : "Up to Date");
    badgeEl.className = `v9-about-badge v9-about-badge--${statusKey}`;
    if (badgeEl.dataset) badgeEl.dataset.status = statusKey;
    if (!badgeEl.style) return;
    badgeEl.style.color = isUpdate ? "var(--v9-alert-ochre, #b45309)" : "";
    badgeEl.style.borderColor = isUpdate ? "color-mix(in oklab, var(--v9-alert-ochre, #b45309) 45%, transparent)" : "";
    badgeEl.style.backgroundColor = isUpdate ? "color-mix(in oklab, var(--v9-alert-ochre, #b45309) 12%, transparent)" : "";
  }

  function renderVersionSummary(meta) {
    const installed = unwrapVersion(meta && meta.installed_version, "4.4.0").replace(/^v/i, "");
    const rawLatest = (meta && (meta.latest_tag || meta.latest_version)) ? unwrapVersion(meta.latest_tag || meta.latest_version, installed) : installed;
    const latest = /^v/i.test(rawLatest) ? rawLatest : `v${rawLatest}`;
    const instEl = getEl("v9AboutInstalled") || getEl("v9AboutInstalledVersion");
    const latestEl = getEl("v9AboutLatest") || getEl("v9AboutLatestVersion");
    const badgeEl = getEl("v9AboutBadge") || getEl("v9AboutStatusBadge");
    if (instEl) instEl.textContent = installed;
    if (latestEl) latestEl.textContent = latest;
    if (badgeEl) applyBadgeStyle(badgeEl, meta);
    if (instEl || badgeEl || typeof document === "undefined") return;
    const notesEl = getEl("v9AboutNotes"), parent = notesEl?.parentNode || getEl("v9AboutDialog");
    if (!parent) return;
    let summary = getEl("v9AboutVersionSummary");
    if (!summary) {
      summary = makeEl("div", "v9-about-version-summary");
      summary.id = "v9AboutVersionSummary";
      summary.setAttribute?.("id", "v9AboutVersionSummary");
      if (notesEl && notesEl.parentNode === parent) parent.insertBefore(summary, notesEl); else parent.appendChild(summary);
    }
    clearNode(summary);
    summary.appendChild(makeEl("span", "v9-about-ver-item", `Installed: ${installed}`));
    summary.appendChild(makeEl("span", "v9-about-ver-item", `Latest: ${latest}`));
    const badge = makeEl("span", "v9-about-badge");
    applyBadgeStyle(badge, meta);
    summary.appendChild(badge);
  }

  function buildContributorChip(entry) {
    const raw = typeof entry === "string" ? entry : (entry && (entry.login || entry.handle || entry.username || entry.name)) || "";
    const handle = String(raw).replace(/[^a-zA-Z0-9._-]/g, "").slice(0, 40);
    if (!handle) return null;
    const commits = Number(entry && typeof entry === "object" ? (entry.contributions ?? entry.commits ?? entry.count ?? 0) : 0);
    const label = Number.isFinite(commits) && commits > 0 ? `@${handle} (${Math.floor(commits)})` : `@${handle}`;
    const url = safeHttpsUrl(entry && typeof entry === "object" ? (entry.html_url || entry.url) : "");
    const chip = makeEl(url ? "a" : "span", "v9-about-contrib-chip", label);
    if (url) { chip.setAttribute("href", url); chip.setAttribute("target", "_blank"); chip.setAttribute("rel", "noopener noreferrer"); }
    return chip;
  }

  function renderLinksAndContributors(meta) {
    const linksEl = getEl("v9AboutLinks");
    if (linksEl && typeof document !== "undefined") {
      clearNode(linksEl);
      const showcase = Boolean(root.AGY_STATIC_SHOWCASE || V9.isStaticShowcase?.());
      [["Docs", showcase ? "../docs/" : "https://projects.oaworkbench.org/agy-nexus-mcp/docs/", !showcase], ["Live Demo", showcase ? "./" : "?demo=1", false], ["GitHub Repo", "https://github.com/FrankXLT/agy-nexus-mcp", true], ["GitHub Sponsors", "https://github.com/sponsors/FrankXLT", true]].forEach(([label, href, ext]) => {
        const a = makeEl("a", "v9-about-link-btn", label);
        a.setAttribute("href", href);
        if (ext) { a.setAttribute("target", "_blank"); a.setAttribute("rel", "noopener noreferrer"); }
        linksEl.appendChild(a);
      });
    }
    const list = Array.isArray(meta.contributors) ? meta.contributors.slice(0, 8) : [], target = getEl("v9AboutContributors");
    if (target) {
      clearNode(target);
      list.forEach((c) => { const chip = buildContributorChip(c); if (chip) target.appendChild(chip); });
    } else if (linksEl && list.length && typeof document !== "undefined") {
      const wrap = makeEl("div", "v9-about-contributors");
      wrap.appendChild(makeEl("span", "v9-about-contrib-label", "Top Contributors:"));
      list.forEach((c) => { const chip = buildContributorChip(c); if (chip) wrap.appendChild(chip); });
      linksEl.appendChild(wrap);
    }
  }

  const GLOSSARY_CARDS = [
    ["Caliper Carets", "5h downward filled vs 7d upward hollow caret plotted against the 90/10 target.", [
      ["line", { x1: 6, y1: 14, x2: 90, y2: 14, stroke: "currentColor", "stroke-opacity": "0.35", "stroke-width": 1.5 }],
      ["line", { x1: 80, y1: 4, x2: 80, y2: 24, stroke: "var(--v9-alert-ochre, #d97706)", "stroke-width": 1.5, "stroke-dasharray": "2 2" }],
      ["polygon", { points: "54,12 49,4 59,4", fill: "var(--v9-accent, #2563eb)" }],
      ["polygon", { points: "68,16 63,24 73,24", fill: "none", stroke: "var(--v9-accent, #2563eb)", "stroke-width": 1.5 }],
    ]],
    ["Quota Pacer Curves", "Solid Actual, dotted Active-Period Avg (excluding idle windows), and dashed Expected at Reset.", [
      ["path", { d: "M6,22 L38,16 L88,8", fill: "none", stroke: "var(--v9-accent, #2563eb)", "stroke-width": 2 }],
      ["line", { x1: 6, y1: 20, x2: 88, y2: 11, stroke: "currentColor", "stroke-width": 1.5, "stroke-dasharray": "2 3" }],
      ["line", { x1: 6, y1: 24, x2: 88, y2: 15, stroke: "var(--v9-ink-muted, #64748b)", "stroke-width": 1.5, "stroke-dasharray": "5 3" }],
    ]],
    ["Early-Refill Boundaries", "A > 2% quota jump or > 15m reset jump starts a clean cycle without distorting burn rate.", [
      ["polyline", { points: "6,18 42,23 44,6 88,12", fill: "none", stroke: "var(--v9-accent, #2563eb)", "stroke-width": 2 }],
      ["line", { x1: 43, y1: 3, x2: 43, y2: 25, stroke: "var(--v9-alert-ochre, #d97706)", "stroke-width": 1.5, "stroke-dasharray": "3 2" }],
    ]],
    ["Disconnect Hop Forensics", "Classifies drops across Local LS Restart, 30-120s Idle Cliff, Provider Reset, and 240s Headless Cap.", [
      ["line", { x1: 6, y1: 14, x2: 90, y2: 14, stroke: "currentColor", "stroke-opacity": "0.3", "stroke-width": 1.5 }],
      ["circle", { cx: 18, cy: 14, r: 3.5, fill: "var(--v9-accent, #2563eb)" }],
      ["rect", { x: 37, y: 10, width: 8, height: 8, rx: 1.5, fill: "var(--v9-alert-ochre, #d97706)" }],
      ["circle", { cx: 61, cy: 14, r: 3.5, fill: "none", stroke: "currentColor", "stroke-width": 1.5 }],
      ["rect", { x: 78, y: 10, width: 8, height: 8, rx: 1.5, fill: "currentColor", "fill-opacity": "0.65" }],
    ]],
  ];

  function renderGlossary() {
    const glossary = getEl("v9MetricGlossary");
    if (!glossary || typeof document === "undefined") return;
    clearNode(glossary);
    GLOSSARY_CARDS.forEach(([title, desc, shapes]) => {
      const box = makeEl("article", "v9-glossary-card");
      const svg = makeSvgEl("svg", { class: "v9-glossary-key", viewBox: "0 0 96 28", width: 96, height: 28, "aria-hidden": "true" });
      shapes.forEach(([tag, attrs]) => svg.appendChild(makeSvgEl(tag, attrs)));
      box.appendChild(svg);
      box.appendChild(makeEl("h5", "v9-glossary-title", title));
      box.appendChild(makeEl("p", "v9-glossary-desc", desc));
      glossary.appendChild(box);
    });
  }

  function render(releaseMeta) {
    const meta = extractReleaseMeta(releaseMeta) || resolveReleaseInfo();
    renderVersionSummary(meta);
    renderMarkdownNotes(meta);
    const cmdEl = getEl("v9AboutUpgradeCmd");
    if (cmdEl) { if (cmdEl.tagName === "INPUT" || cmdEl.tagName === "TEXTAREA") cmdEl.value = UPGRADE_CMD; else cmdEl.textContent = UPGRADE_CMD; }
    renderLinksAndContributors(meta);
    renderGlossary();
  }

  function setStatusMsg(msg) { const el = getEl("v9AboutStatus") || getEl("v9AboutRefreshStatus"); if (el) el.textContent = String(msg || ""); }

  async function handleRefresh() {
    if (refreshing) return;
    if (getState().demoMode) { setStatusMsg("Demo mode: showing local release snapshot."); render(resolveReleaseInfo()); V9.showToast?.("Demo mode: showing local release snapshot"); return; }
    if (typeof V9.apiFetch !== "function") return;
    const btn = getEl("v9AboutRefreshBtn");
    refreshing = true;
    if (btn) { btn.disabled = true; btn.setAttribute?.("aria-busy", "true"); btn.textContent = "Checking..."; }
    try {
      const res = await V9.apiFetch("/web/api/release/metadata", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ force_refresh: true }) });
      if (res && (res.locked || res.error)) { setStatusMsg(res.locked ? "Session locked — unlock to check GitHub for updates." : String(res.error)); return; }
      const next = applyReleaseState(res || buildFallbackRelease());
      render(next);
      setStatusMsg(next && next.update_available && !next.opt_out ? "New release available on GitHub." : "Checked GitHub Releases.");
      V9.showToast?.("Release metadata refreshed");
    } catch (err) { setStatusMsg((err && err.message) || "Unable to refresh release metadata."); }
    finally { refreshing = false; if (btn) { btn.disabled = false; btn.setAttribute?.("aria-busy", "false"); btn.textContent = "Check for Updates"; } }
  }

  async function handleCopyCmd() {
    const btn = getEl("v9AboutCopyCmdBtn");
    let copied = false;
    try { if (typeof navigator !== "undefined" && navigator.clipboard?.writeText) { await navigator.clipboard.writeText(UPGRADE_CMD); copied = true; } } catch (_) {}
    if (!copied && typeof document !== "undefined" && document.body && typeof document.execCommand === "function") {
      const ta = makeEl("textarea");
      ta.value = UPGRADE_CMD; ta.setAttribute("readonly", ""); ta.style.position = "fixed"; ta.style.opacity = "0";
      document.body.appendChild(ta); ta.select?.();
      try { copied = Boolean(document.execCommand("copy")); } catch (_) {}
      document.body.removeChild(ta);
    }
    if (btn) {
      if (!btn.dataset.origLabel) btn.dataset.origLabel = btn.textContent || "Copy";
      btn.textContent = "Copied";
      if (copyTimer) clearTimeout(copyTimer);
      copyTimer = setTimeout(() => { btn.textContent = btn.dataset.origLabel || "Copy"; }, 1800);
    }
    V9.showToast?.("Copied container upgrade command");
  }

  let wantRestoreFocus = true;

  function closeDialog(restoreFocus) {
    const dlg = getEl("v9AboutDialog");
    if (!dlg) return;
    wantRestoreFocus = restoreFocus !== false;
    closingInternally = true;
    if (dlg.open && typeof dlg.close === "function") dlg.close();
    else { dlg.open = false; dlg.removeAttribute?.("open"); if (wantRestoreFocus && triggerRef?.focus) triggerRef.focus(); }
    closingInternally = false;
  }

  function openDialog(triggerArg) {
    const dlg = getEl("v9AboutDialog");
    if (!dlg) return;
    bindEvents();
    wantRestoreFocus = true;
    triggerRef = (triggerArg && typeof triggerArg.focus === "function" ? triggerArg : triggerArg?.triggerEl) || getEl("v9AboutBtn") || null;
    render(resolveReleaseInfo());
    if (!dlg.open) { if (typeof dlg.showModal === "function") dlg.showModal(); else { dlg.open = true; dlg.setAttribute?.("open", ""); } }
    qsa(dlg, 'button:not([disabled]), a[href], [tabindex]:not([tabindex="-1"])')[0]?.focus?.();
  }

  function bindOnce(el, evt, handler) {
    if (!el || typeof el !== "object" || boundEls.has(el)) return;
    boundEls.add(el);
    el.addEventListener?.(evt, handler);
  }

  function bindEvents() {
    const openBtn = getEl("v9AboutBtn");
    bindOnce(openBtn, "click", () => openDialog(openBtn));
    const dlg = getEl("v9AboutDialog");
    if (!dlg) return;
    [getEl("v9AboutCloseBtn"), getEl("v9AboutDoneBtn"), ...qsa(dlg, "[data-v9-close-about], [data-close-dialog]")].forEach((b) => bindOnce(b, "click", () => closeDialog(true)));
    bindOnce(getEl("v9AboutRefreshBtn"), "click", handleRefresh);
    bindOnce(getEl("v9AboutCopyCmdBtn"), "click", handleCopyCmd);
    if (boundEls.has(dlg)) return;
    boundEls.add(dlg);
    dlg.addEventListener?.("cancel", (ev) => { ev.preventDefault?.(); closeDialog(true); });
    dlg.addEventListener?.("close", () => { if (wantRestoreFocus && triggerRef?.focus) triggerRef.focus(); wantRestoreFocus = true; });
    dlg.addEventListener?.("click", (ev) => {
      if (ev.target !== dlg || typeof dlg.getBoundingClientRect !== "function") return;
      const r = dlg.getBoundingClientRect();
      if (ev.clientX < r.left || ev.clientX > r.right || ev.clientY < r.top || ev.clientY > r.bottom) closeDialog(true);
    });
    dlg.addEventListener?.("keydown", (ev) => {
      if (ev.key === "Escape") { ev.preventDefault?.(); ev.stopPropagation?.(); closeDialog(true); return; }
      if (ev.key !== "Tab") return;
      const items = qsa(dlg, 'button:not([disabled]), a[href], input:not([disabled]), [tabindex]:not([tabindex="-1"])');
      if (!items.length) return;
      const first = items[0], last = items[items.length - 1], active = typeof document !== "undefined" ? document.activeElement : null;
      if (ev.shiftKey && (active === first || !dlg.contains?.(active))) { ev.preventDefault?.(); last.focus?.(); }
      else if (!ev.shiftKey && active === last) { ev.preventDefault?.(); first.focus?.(); }
    });
  }

  V9.AboutModal = { openDialog, closeDialog, bindEvents, syncUpdateDot, render };
})();
