/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 -- Live Community Pulse & Issue Tracker Hub */
(() => {
  window.V9 = window.V9 || {};
  const V9 = window.V9;
  const DEFAULT_REPO = "FrankXLT/agy-nexus-mcp", TAB_KEYS = ["known", "mine", "report"];
  const PULSE_THEMES = new Set(["white", "paper", "dark-paper", "dark"]);
  let pulseCache = null, pulseLoading = false, knownCache = null, knownVersion = "", knownLoading = false;
  let mineCache = null, mineLoading = false, authCache = null, activeTab = "known";
  let draftTitle = "", draftBody = "", stagedMarkup = null, submitState = null, submitting = false;
  let initialized = false, lastHandledEv = null, pulseThemeObserver = null, pulseFailTimer = null, boundPulseEl = null, pulseLoaded = false;

  const getEl = (id) => (typeof document !== "undefined" ? document.getElementById(id) : null);
  const esc = (v) => (typeof V9.escHtml === "function" ? V9.escHtml(v) : String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c] || c)));
  const asciiClean = (v, fb) => String(v ?? "").replace(/[^\x20-\x7E]/g, " ").replace(/\s+/g, " ").trim() || (fb || "");
  const isDemoMode = () => Boolean(V9.state?.demoMode || (typeof window !== "undefined" && window.AGY_STATIC_SHOWCASE));
  const canFetchLive = () => isDemoMode() || (typeof V9.isLiveAuthenticated === "function" ? Boolean(V9.isLiveAuthenticated())
    : Boolean(!V9.state?.demoMode && (V9.state?.unlocked || V9.state?.sessionUnlocked || V9.state?.passphrase || (typeof document !== "undefined" && document.documentElement?.classList?.contains("v9-unlocked")) || (typeof window !== "undefined" && window.__V9_EARLY_AUTH?.unlocked))));
  function safeHttpsUrl(raw) { const s = String(raw || "").trim(); if (!/^https:\/\//i.test(s)) return ""; try { const u = typeof URL === "function" ? new URL(s) : null; return !u || u.protocol === "https:" ? (u ? u.href : s) : ""; } catch (_err) { return ""; } }
  function getInstalledVersion() { const st = V9.state || {}; return asciiClean(String(st.version || st.releaseInfo?.installed_version || st.bundle?.version_info?.installed_version || st.bundle?.code_health?.version?.installed || st.bundle?.version || "5.6.1").replace(/^v/i, ""), "5.6.1"); }
  function relativeTime(isoOrMs) {
    const raw = typeof isoOrMs === "string" ? isoOrMs.trim() : isoOrMs;
    const rawTs = typeof raw === "number" ? raw : (/^-?\d+(\.\d+)?$/.test(String(raw || "")) ? Number(raw) : Date.parse(String(raw || "")));
    if (!Number.isFinite(rawTs)) return "recently";
    let ts = rawTs;
    if (Number.isFinite(rawTs) && Math.abs(rawTs) < 1e11) ts = rawTs * 1000;
    const s = Math.max(0, Math.floor((Date.now() - ts) / 1000));
    if (s < 60) return "just now";
    if (s < 3600) return `${Math.floor(s / 60)}m ago`;
    if (s < 86400) return `${Math.floor(s / 3600)}h ago`;
    return s < 2592000 ? `${Math.floor(s / 86400)}d ago` : `${Math.floor(s / 2592000)}mo ago`;
  }
  async function apiRequest(path, opts) {
    try {
      if (typeof V9.apiFetch === "function") {
        const res = await V9.apiFetch(path, opts);
        if (res && typeof res.json === "function") return { ok: Boolean(res.ok), status: Number(res.status || 0), data: await res.json().catch(() => null) };
        return { ok: Boolean(res && res.ok !== false && !res.error), status: Number(res?.status || (res?.ok === false ? 400 : 200)), data: res };
      }
      const base = typeof V9.getBasePath === "function" ? V9.getBasePath() : "";
      const res = await fetch(`${base}${path}`, Object.assign({ credentials: "same-origin" }, opts));
      return { ok: Boolean(res.ok), status: Number(res.status || 0), data: await res.json().catch(() => null) };
    } catch (err) {
      return { ok: false, status: Number(err?.status || 0), data: err?.data || (err?.message ? { error: err.message } : null), error: err?.message || "Network unavailable" };
    }
  }
  function setSlotHtml(slotId, drawerMethod, html) {
    if (typeof V9.ProfileDrawer?.[drawerMethod] === "function") return V9.ProfileDrawer[drawerMethod](html);
    const el = getEl(slotId);
    if (!el) return false;
    el.innerHTML = html; return true;
  }
  const OCTOCAT_SVG = '<svg width="14" height="14" viewBox="0 0 16 16" fill="currentColor" aria-hidden="true">'
    + '<path d="M8 0C3.58 0 0 3.58 0 8c0 3.54 2.29 6.53 5.47 7.59.4.07.55-.17.55-.38 0-.19-.01-.82-.01-1.49-2.01.37-2.53-.49-2.69-.94-.09-.23-.48-.94-.82-1.13-.28-.15-.68-.52-.01-.53.63-.01 1.08.58 1.23.82.72 1.21 1.87.87 2.33.66.07-.52.28-.87.51-1.07-1.78-.2-3.64-.89-3.64-3.95 0-.87.31-1.59.82-2.15-.08-.2-.36-1.02.08-2.12 0 0 .67-.21 2.2.82.64-.18 1.32-.27 2-.27.68 0 1.36.09 2 .27 1.53-1.04 2.2-.82 2.2-.82.44 1.1.16 1.92.08 2.12.51.56.82 1.27.82 2.15 0 3.07-1.87 3.75-3.65 3.95.29.25.54.73.54 1.48 0 1.07-.01 1.93-.01 2.2 0 .21.15.46.55.38A8.01 8.01 0 0 0 16 8c0-4.42-3.58-8-8-8Z"/></svg>';
  function buildDiagnostics() {
    const st = V9.state || {}, docEl = typeof document !== "undefined" ? document.documentElement : null;
    const ver = getInstalledVersion();
    const relSrc = asciiClean(st.releaseInfo?.source || st.releaseInfo?.notes_source || (isDemoMode() ? "Demo Snapshot" : "Local CHANGELOG"), "Local CHANGELOG");
    const theme = asciiClean(docEl?.getAttribute?.("data-theme") || docEl?.dataset?.theme || st.theme || "auto", "auto");
    const density = asciiClean(docEl?.getAttribute?.("data-density") || docEl?.dataset?.density || st.density || "studio", "studio");
    const vw = Number(typeof window !== "undefined" ? window.innerWidth : 0), vh = Number(typeof window !== "undefined" ? window.innerHeight : 0);
    const viewport = vw > 0 && vh > 0 ? `${vw}x${vh}` : "unavailable";
    const scope = asciiClean(st.bundle?.project_scope?.project_name || st.soloProject || st.selectedProjectId || st.bundle?.project || "All Workspaces", "All Workspaces");
    const mh = st.bundle?.code_health?.modular_hygiene || null;
    const health = mh ? `${Number(mh.compliant_500 ?? 0)}/${Number(mh.total_modules ?? 0)} <=500L (${Number(mh.violations_over_650 ?? 0)} >650L)` : "Awaiting telemetry";
    const fields = [["App Version", `v${ver}`], ["Release Source", relSrc], ["Theme / Density", `${theme} / ${density}`], ["Viewport", viewport], ["Active Scope", scope], ["Code Health Summary", health]];
    return { fields, viewport, text: fields.map(([k, v]) => `${k}: ${v}`).join("\n") };
  }
  function syncLiveDiagnostics() {
    if (typeof document === "undefined") return;
    const diag = buildDiagnostics();
    diag.fields.forEach(([k, v]) => {
      const key = k.toLowerCase().replace(/[^a-z0-9]+/g, "-");
      document.querySelectorAll(`[data-diag-key="${key}"]`).forEach((el) => { el.textContent = v; });
    });
  }
  function flashBtnCopied(btn, fallbackLabel) {
    if (!btn) return;
    if (btn.dataset && !btn.dataset.origLabel) btn.dataset.origLabel = btn.textContent || fallbackLabel;
    btn.textContent = "Copied";
    setTimeout(() => { btn.textContent = btn.dataset?.origLabel || fallbackLabel; }, 1800);
  }
  async function copyText(text, btn, toastMsg) {
    let copied = false;
    try { if (navigator.clipboard?.writeText) { await navigator.clipboard.writeText(text); copied = true; } } catch (_err) {}
    if (!copied && typeof document !== "undefined" && document.body && typeof document.execCommand === "function") {
      const ta = document.createElement("textarea");
      ta.value = text; ta.setAttribute("readonly", ""); ta.style.position = "fixed"; ta.style.opacity = "0";
      document.body.appendChild(ta); ta.select();
      try { copied = Boolean(document.execCommand("copy")); } catch (_err) {}
      document.body.removeChild(ta);
    }
    if (copied) flashBtnCopied(btn, "Copy Diagnostics");
    V9.showToast?.(copied ? (toastMsg || "Copied to clipboard") : "Clipboard unavailable");
  }
  async function copyStagedImage(dataUrl, btn) {
    try {
      if (!navigator.clipboard?.write || typeof ClipboardItem === "undefined") throw new Error("unsupported");
      const bin = atob(String(dataUrl || "").split(",")[1] || ""), bytes = new Uint8Array(bin.length);
      for (let i = 0; i < bin.length; i += 1) bytes[i] = bin.charCodeAt(i);
      await navigator.clipboard.write([new ClipboardItem({ "image/png": new Blob([bytes], { type: "image/png" }) })]);
      flashBtnCopied(btn, "Copy Image"); V9.showToast?.("Copied PNG image to clipboard");
    } catch (_err) { V9.showToast?.("Clipboard image copy unsupported here; use Download PNG"); }
  }
  function downloadStagedImage(dataUrl) {
    if (!dataUrl || typeof document === "undefined") return;
    const a = document.createElement("a");
    a.href = dataUrl; a.download = `agy-nexus-issue-${Date.now()}.png`;
    document.body.appendChild(a); a.click(); document.body.removeChild(a);
    V9.showToast?.("Downloading redacted PNG");
  }
  function normalizePulse(raw) {
    const st = V9.state || {}, d = raw && typeof raw === "object" ? raw : {};
    const rel = d.release || d.latest_release || st.releaseInfo || {};
    const ver = asciiClean(String(rel.version || rel.tag_name || rel.latest_version || getInstalledVersion()).replace(/^v/i, ""), getInstalledVersion());
    const rawNotes = String(rel.release_notes || rel.notes || rel.body || "").trim();
    const relHighlights = Array.isArray(rel.highlights) && rel.highlights.length
      ? rel.highlights.map((l) => asciiClean(l, "")).filter(Boolean).slice(0, 3)
      : (rawNotes
        ? rawNotes.split(/\r?\n/).map((l) => asciiClean(l.replace(/^(?:[-*+]\s+|#+\s+)/, ""), "")).filter((l) => l && !/^current release$/i.test(l)).slice(0, 3)
        : ["Quiet UI metrology dashboard with live 5h/7d quota pacers and burn forensics.", "Studio-density profile drawer with code health watchlist and Price Book sync."]);
    const repo = asciiClean(d.repo || rel.repo || DEFAULT_REPO, DEFAULT_REPO), srcRaw = String(d.source || d.status || (d.live ? "github_live" : "cached")).toLowerCase();
    const isLive = Boolean(d.live === true || d.is_live === true || srcRaw.includes("live") || (srcRaw === "github" && !d.stale));
    const fallbackItems = [
      { title: `v${ver} Studio Drawer & Quota Pacer`, summary: "Live 5h/7d quota burndown, scoped rate cards, and modular hygiene checks.", url: `https://github.com/${repo}/releases/tag/v${ver}`, updatedAt: "" },
      { title: "v5.3 Roadmap: OAW GitHub Identity & Visual Issue Tagging", summary: "In-drawer GitHub identity, redacted screen capture markup, and version-scoped issue tracking.", url: `https://github.com/${repo}/releases`, updatedAt: "" },
      { title: "v5.4 Roadmap: Live Git Tree Integration Inside Overwatch Workspaces", summary: "Native branch and linked worktree switching, commit lineage inspection, staged vs. modified and untracked file trees, and clean inline diffs alongside documents and visual captures.", url: `https://github.com/${repo}/releases`, updatedAt: "" },
    ];
    const rawItems = d.announcements || d.items || d.pinned || d.highlights || [];
    const parsedItems = (Array.isArray(rawItems) ? rawItems : []).map((it) => (typeof it === "string"
      ? { title: "Announcement", summary: asciiClean(it, ""), url: "", updatedAt: "" }
      : { title: asciiClean(it.title || it.heading || "Community Update", "Community Update"), summary: asciiClean(it.summary || it.body || it.description || "", ""), url: safeHttpsUrl(it.html_url || it.url), updatedAt: it.updated_at || it.published_at || it.created_at || "" }
    )).filter((it) => it.title || it.summary).slice(0, 5);
    const items = parsedItems.length ? parsedItems : (!isLive ? fallbackItems : []);
    return {
      isLive, badgeText: isLive ? "GitHub Live" : "Cached", fetchedAt: d.fetched_at || d.cached_at || new Date().toISOString(), repo,
      knownIssues: Array.isArray(d.known_issues) ? d.known_issues : null,
      release: { ver, updateReady: Boolean(rel.update_available && !rel.opt_out), url: safeHttpsUrl(rel.html_url || rel.release_url || rel.url), highlights: relHighlights, sourceLabel: asciiClean(rel.source || (isLive ? "GitHub Release" : "Local Snapshot"), "Local Snapshot") },
      catalog: d.price_book || d.catalog || st.bundle?.catalog_sync || st.catalogSync || null, items,
    };
  }

  async function fetchPulse(forceRefresh) {
    if (isDemoMode() && typeof V9.Demo?.getCommunityPulse === "function") {
      try { pulseCache = normalizePulse(await V9.Demo.getCommunityPulse(getInstalledVersion())); return pulseCache; } catch (_err) {}
    }
    if (!canFetchLive()) return pulseCache || normalizePulse({ live: false, source: "cached" });
    const res = await apiRequest(`/web/api/github/pulse${forceRefresh ? "?refresh=1" : ""}`);
    if (res.ok && res.data) { pulseCache = normalizePulse(res.data); return pulseCache; }
    return pulseCache || normalizePulse({ live: false, source: "cached" });
  }

  function renderNewsfeedHtml(pulse) {
    const rel = pulse.release, sync = pulse.catalog, helpers = V9.OverlayHelpers;
    const fmtMd = (v) => (typeof V9.UiShared?.formatInlineCodeHtml === "function" ? V9.UiShared.formatInlineCodeHtml(v, "v9-about-code") : String(v == null ? "" : v).split(/(`[^`]+`)/g).map((s, i) => (i % 2 === 1 ? `<code class="v9-about-code">${esc(s.slice(1, -1))}</code>` : esc(s.replace(/`/g, "")))).join(""));
    const splitTech = (val) => (typeof helpers?.splitProseAndTechnical === "function" ? helpers.splitProseAndTechnical(val) : { prose: (Array.isArray(val) ? val : [val]).map((s) => String(s ?? "").trim()).filter(Boolean), technical: [] });
    const techHtml = (arr) => (arr.length && typeof helpers?.buildTechDetailsHtml === "function" ? helpers.buildTechDetailsHtml(arr) : "");
    const effRev = sync?.effective_revision ?? 1, upRev = sync?.upstream_revision ?? effRev;
    const catVer = asciiClean(sync?.local_version || sync?.diff?.updated_at || "bundled", "bundled");
    const catStatus = sync ? (effRev < upRev ? `Update available (rev ${effRev} -> ${upRev})` : `Synced (rev ${effRev})`) : "Bundled baseline (rev 1)";
    const catLines = Array.isArray(sync?.diff?.summary_lines) && sync.diff.summary_lines.length ? sync.diff.summary_lines.map((l) => asciiClean(l, "")).filter(Boolean) : [`Price Book ${catVer}`];
    const relSplit = splitTech(rel.highlights), catSplit = splitTech(catLines.length ? catLines : [`Price Book ${catVer}`]), pulseTech = [];
    const relList = relSplit.prose.length ? `<ul class="v9-drawer-card-list">${relSplit.prose.map((l) => `<li>${fmtMd(l)}</li>`).join("")}</ul>` : "";
    const catProse = catSplit.prose[0] || (catSplit.technical.length ? `Price Book ${catVer}` : "");
    const relBtn = rel.url ? `<a class="v9-card-action-btn" href="${esc(rel.url)}" target="_blank" rel="noopener noreferrer">Release Notes</a>` : "";
    const catUrl = safeHttpsUrl(sync?.html_url || sync?.url), catBtn = catUrl ? `<a class="v9-card-action-btn" href="${esc(catUrl)}" target="_blank" rel="noopener noreferrer">Catalog</a>` : "";
    const pulseRows = pulse.items.length ? pulse.items.map((it) => {
      const tSplit = splitTech(it.title), sSplit = it.summary ? splitTech(it.summary) : { prose: [], technical: [] };
      pulseTech.push(...tSplit.technical, ...sSplit.technical);
      const titleTxt = tSplit.prose.join(" ") || asciiClean(it.title.replace(/`([^`]+)`/g, "").replace(/(?:^|\s)(?:src|web|tests|scripts)\/\S+/gi, ""), "Community Update");
      const sumTxt = sSplit.prose.join(" "), age = it.updatedAt ? esc(relativeTime(it.updatedAt)) : "";
      const metaHtml = sumTxt || age ? `<p class="v9-drawer-card-meta">${sumTxt ? fmtMd(sumTxt) : ""}${sumTxt && age ? " &middot; " : ""}${age}</p>` : "";
      const link = it.url ? `<a class="v9-card-action-btn" href="${esc(it.url)}" target="_blank" rel="noopener noreferrer">Open</a>` : "";
      return `<div class="v9-drawer-card-head"><div><strong>${fmtMd(titleTxt)}</strong>${metaHtml}</div>${link}</div>`;
    }).join("") : '<p class="v9-drawer-card-meta">No pinned announcements posted right now.</p>';
    return '<div class="v9-drawer-feed-list">'
      + `<article class="v9-drawer-feed-card"><div class="v9-drawer-card-head"><h3>Live Release <span class="v9-mono-num">v${esc(rel.ver)}</span></h3><span class="va-pill" data-variant="status" data-state="${rel.updateReady ? "warn" : "nominal"}">${esc(rel.updateReady ? "Update Ready" : "Current")}</span></div><div class="v9-drawer-card-head"><p class="v9-drawer-card-meta">Source: ${esc(rel.sourceLabel)}</p>${relBtn}</div>${relList}${techHtml(relSplit.technical)}</article>`
      + `<article class="v9-drawer-feed-card"><div class="v9-drawer-card-head"><h3>Price Book Catalog</h3><span class="va-pill" data-variant="status" data-state="nominal">Active</span></div><div class="v9-drawer-card-head"><p class="v9-drawer-card-meta">${esc(catStatus)}${catProse ? ` &middot; ${fmtMd(catProse)}` : ""}</p>${catBtn}</div>${techHtml(catSplit.technical)}</article>`
      + `<article class="v9-drawer-feed-card v9-drawer-pulse-fallback"><div class="v9-drawer-card-head"><h3>Community Pulse</h3><span class="va-pill" data-variant="status" data-state="${pulse.isLive ? "nominal" : "muted"}">${esc(pulse.badgeText)}</span></div><div class="v9-drawer-card-head"><p class="v9-drawer-card-meta">Updated ${esc(relativeTime(pulse.fetchedAt))}</p><button type="button" id="v9PulseRefreshBtn" class="v9-card-action-btn"${pulseLoading ? " disabled" : ""}>${pulseLoading ? "Refreshing..." : "Refresh"}</button></div>${pulseRows}${techHtml(pulseTech)}</article></div>`;
  }
  const clearPulseTimer = () => { if (pulseFailTimer) { clearTimeout(pulseFailTimer); pulseFailTimer = null; } };
  function setOawPulseState(live) {
    const mount = getEl("v9OawPulseMount"), panel = getEl("v9DrawerPanelNewsfeed");
    if (mount) mount.hidden = !live;
    if (panel?.classList) { live ? panel.classList.add("has-live-oaw-pulse") : panel.classList.remove("has-live-oaw-pulse"); }
  }
  const onPulseLoaded = () => { pulseLoaded = true; clearPulseTimer(); V9.UiShared?.enhanceShadowCode?.(getEl("v9DrawerOawPulse")?.shadowRoot, ".pulse-title, .pulse-summary", "v9-about-code"); setOawPulseState(true); };
  const onPulseOffline = () => { pulseLoaded = false; clearPulseTimer(); setOawPulseState(false); };
  function syncOawPulseTheme() {
    const pulseEl = getEl("v9DrawerOawPulse");
    if (!pulseEl || typeof document === "undefined") return;
    const raw = String(document.documentElement?.getAttribute?.("data-theme") || document.documentElement?.dataset?.theme || V9.state?.theme || "").trim().toLowerCase();
    const mapped = raw === "hc-light" ? "white" : (raw === "hc-dark" ? "dark" : raw);
    const next = PULSE_THEMES.has(mapped) ? mapped : "auto";
    if (pulseEl.getAttribute?.("theme") !== next) pulseEl.setAttribute?.("theme", next);
  }
  function armOawPulseTimer() {
    const pulseEl = getEl("v9DrawerOawPulse"), panel = getEl("v9DrawerPanelNewsfeed");
    if (!pulseEl || (panel && panel.hidden)) return;
    if (pulseEl.shadowRoot?.querySelector?.(".pulse-card, .pulse-empty") && !pulseEl.hidden) { onPulseLoaded(); return; }
    if (!pulseLoaded && !pulseFailTimer) pulseFailTimer = setTimeout(onPulseOffline, 3500);
  }
  function initOawPulseBridge(armTimer) {
    syncOawPulseTheme();
    if (!pulseThemeObserver && typeof MutationObserver === "function" && typeof document !== "undefined" && document.documentElement) {
      pulseThemeObserver = new MutationObserver(syncOawPulseTheme);
      pulseThemeObserver.observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
    }
    const pulseEl = getEl("v9DrawerOawPulse");
    if (!pulseEl) return;
    if (boundPulseEl !== pulseEl) {
      boundPulseEl = pulseEl; pulseLoaded = false;
      pulseEl.removeEventListener?.("pulse:loaded", onPulseLoaded); pulseEl.removeEventListener?.("pulse:offline", onPulseOffline);
      pulseEl.addEventListener?.("pulse:loaded", onPulseLoaded); pulseEl.addEventListener?.("pulse:offline", onPulseOffline);
      if (pulseEl.shadowRoot?.querySelector?.(".pulse-card, .pulse-empty") && !pulseEl.hidden) { onPulseLoaded(); return; }
    }
    if (armTimer) armOawPulseTimer();
  }
  function paintNewsfeed(pulse) {
    setSlotHtml("v9DrawerNewsfeedSlot", "setNewsfeedSlot", renderNewsfeedHtml(pulse));
    getEl("v9PulseRefreshBtn")?.addEventListener("click", () => renderNewsfeed({ forceRefresh: true }));
    initOawPulseBridge(true); return pulse;
  }
  async function renderNewsfeed(opts) {
    const force = Boolean(opts?.forceRefresh);
    initOawPulseBridge(true);
    if (pulseCache && !force) return paintNewsfeed(pulseCache);
    pulseLoading = true; if (pulseCache) paintNewsfeed(pulseCache);
    const pulse = await fetchPulse(force);
    pulseLoading = false; return paintNewsfeed(pulse);
  }
  function parseAuthPayload(d) {
    const src = d && typeof d === "object" ? d : {}, uname = asciiClean(src.username || src.login || src.user?.login || "", "");
    return { signedIn: Boolean(src.authenticated || src.signed_in || src.connected || uname), username: uname, repo: asciiClean(src.repo || DEFAULT_REPO, DEFAULT_REPO) };
  }
  async function resolveGitHubAuth(force) {
    if (!force && authCache) return authCache;
    const local = typeof V9.GitHubAuth?.getStatus === "function" ? V9.GitHubAuth.getStatus() : V9.GitHubAuth?.status;
    if (local && !force) { authCache = parseAuthPayload(local); return authCache; }
    const demoAuthFn = isDemoMode() ? (V9.Demo?.getGitHubAuthStatus || V9.Demo?.getGitHubStatus) : null;
    if (typeof demoAuthFn === "function") { const d = await Promise.resolve(demoAuthFn()).catch(() => null); if (d) { authCache = parseAuthPayload(d); return authCache; } }
    if (!canFetchLive()) return authCache || parseAuthPayload(local || {});
    const res = await apiRequest("/web/api/github/status");
    if (res.ok && res.data) authCache = parseAuthPayload(res.data);
    return authCache || parseAuthPayload(local || {});
  }
  async function fetchIssueList(demoFn, demoArg, endpoint, fallbackList) {
    let items = isDemoMode() && typeof V9.Demo?.[demoFn] === "function" ? await Promise.resolve(demoArg !== undefined ? V9.Demo[demoFn](demoArg) : V9.Demo[demoFn]()).catch(() => null) : null;
    let ok = Boolean(items);
    if (!items) { const res = await apiRequest(endpoint); ok = Boolean(res.ok && res.data); items = ok ? res.data : (fallbackList || []); }
    return { ok, list: Array.isArray(items) ? items : (Array.isArray(items?.items) ? items.items : (Array.isArray(items?.issues) ? items.issues : [])) };
  }
  async function fetchKnownIssues(ver, force) {
    if (!force && knownCache && knownVersion === ver) return knownCache;
    if (!canFetchLive()) return knownCache || (Array.isArray(pulseCache?.knownIssues) ? pulseCache.knownIssues : []);
    knownLoading = true;
    const r = await fetchIssueList("getKnownIssues", ver, `/web/api/github/issues?scope=known&version=${encodeURIComponent(ver)}${force ? "&refresh=1" : ""}`, pulseCache?.knownIssues);
    knownLoading = false;
    if (r.ok) { knownCache = r.list; knownVersion = ver; return knownCache; }
    return knownCache || r.list;
  }
  async function fetchMyIssues(force) {
    if (!force && mineCache) return mineCache;
    if (!canFetchLive()) return mineCache || [];
    mineLoading = true;
    const r = await fetchIssueList("getMyIssues", undefined, `/web/api/github/issues?scope=mine${force ? "&refresh=1" : ""}`, []);
    mineLoading = false;
    return r.ok ? (mineCache = r.list) : (mineCache || r.list);
  }
  function mapStatusPill(raw, mode) {
    const s = String(raw || "open").toLowerCase().replace(/[_-]+/g, " ").trim();
    if (mode === "known") {
      if (s.includes("fixed")) return { label: "Fixed in Next Release", state: "nominal" };
      if (s.includes("progress") || s.includes("triaged") || s.includes("wip")) return { label: "In Progress", state: "warn" };
      return { label: "Open", state: "muted" };
    }
    if (s.includes("fixed") || s.includes("closed") || s.includes("resolved")) return { label: "Fixed", state: "nominal" };
    if (s.includes("triaged") || s.includes("progress")) return { label: "Triaged", state: "warn" };
    return { label: "Open", state: "muted" };
  }
  function renderKnownTab(ver) {
    const header = `<div class="v9-drawer-card-head"><span class="va-pill v9-mono-num" data-variant="status" data-state="nominal">v${esc(ver)}</span><button type="button" id="v9KnownRefreshBtn" class="v9-card-action-btn"${knownLoading ? " disabled" : ""}>${knownLoading ? "Refreshing..." : "Refresh"}</button></div>`;
    if (knownLoading && !knownCache) return `${header}<article class="v9-drawer-feed-card is-muted"><p class="v9-drawer-card-meta">Checking known issues for v${esc(ver)}...</p></article>`;
    const list = knownCache || [];
    if (!list.length) return `${header}<article class="v9-drawer-feed-card is-muted"><p class="v9-drawer-card-meta">No open known issues reported for v${esc(ver)}.</p></article>`;
    return header + list.map((it) => {
      const pill = mapStatusPill(it.status || it.state, "known");
      const count = Number(it.comments ?? it.comment_count ?? 0);
      const summary = asciiClean(it.update_summary || it.summary || "", "");
      const meta = `${count} ${count === 1 ? "comment" : "comments"} &middot; Updated ${relativeTime(it.updated_at || it.created_at)}${summary ? ` &middot; ${esc(summary)}` : ""}`;
      const url = safeHttpsUrl(it.html_url || it.url);
      const action = url ? `<a class="v9-card-action-btn" href="${esc(url)}" target="_blank" rel="noopener noreferrer">Open on GitHub</a>` : "";
      return `<article class="v9-drawer-feed-card"><div class="v9-drawer-card-head"><h3>${esc(asciiClean(it.title, "Untitled Issue"))}</h3><span class="va-pill" data-variant="status" data-state="${pill.state}">${esc(pill.label)}</span></div><p class="v9-drawer-card-meta">Workaround: ${esc(asciiClean(it.workaround || "None listed yet.", "None listed yet."))}</p><div class="v9-drawer-card-head"><p class="v9-drawer-card-meta">${meta}</p>${action}</div></article>`;
    }).join("");
  }
  function renderMineTab(auth) {
    if (!auth?.signedIn) {
      return '<article class="v9-drawer-feed-card"><div class="v9-drawer-card-head"><h3>My Issues</h3><span class="va-pill" data-variant="status" data-state="muted">Signed Out</span></div>'
        + '<p class="v9-drawer-card-meta">Sign in with GitHub to track issues you have filed and view thread updates.</p>'
        + `<div class="v9-drawer-actions"><button type="button" id="v9MineSignInBtn" class="v9-card-action-btn v9-btn-primary">${OCTOCAT_SVG} <span>Sign in with GitHub</span></button></div></article>`;
    }
    const header = `<div class="v9-drawer-card-head"><span class="va-pill" data-variant="status" data-state="nominal">@${esc(auth.username || "github")}</span><button type="button" id="v9MineRefreshBtn" class="v9-card-action-btn"${mineLoading ? " disabled" : ""}>${mineLoading ? "Refreshing..." : "Refresh"}</button></div>`;
    if (mineLoading && !mineCache) return `${header}<article class="v9-drawer-feed-card is-muted"><p class="v9-drawer-card-meta">Loading issues for @${esc(auth.username || "github")}...</p></article>`;
    const list = mineCache || [];
    if (!list.length) return `${header}<article class="v9-drawer-feed-card is-muted"><p class="v9-drawer-card-meta">No issues found for @${esc(auth.username || "github")}.</p></article>`;
    return header + list.map((it) => {
      const pill = mapStatusPill(it.status || it.state, "mine");
      const count = Number(it.comments ?? it.comment_count ?? 0);
      const numTag = it.number ? `<span class="v9-mono-num">#${esc(it.number)}</span> ` : "";
      const url = safeHttpsUrl(it.html_url || it.url);
      const action = url ? `<a class="v9-card-action-btn" href="${esc(url)}" target="_blank" rel="noopener noreferrer">View Thread</a>` : "";
      return `<article class="v9-drawer-feed-card"><div class="v9-drawer-card-head"><h3>${numTag}${esc(asciiClean(it.title, "Untitled Issue"))}</h3><span class="va-pill" data-variant="status" data-state="${pill.state}">${esc(pill.label)}</span></div><div class="v9-drawer-card-head"><p class="v9-drawer-card-meta">${count} comments &middot; ${esc(relativeTime(it.updated_at || it.created_at))}</p>${action}</div></article>`;
    }).join("");
  }
  function renderSubmitOutcomeHtml() {
    if (!submitState) return "";
    if (submitState.kind === "created") {
      const url = safeHttpsUrl(submitState.url);
      const link = url ? `<a class="v9-card-action-btn" href="${esc(url)}" target="_blank" rel="noopener noreferrer">Open #${esc(submitState.number)}</a>` : "";
      return `<article class="v9-drawer-feed-card"><div class="v9-drawer-card-head"><h3>Issue #${esc(submitState.number)} Created</h3><span class="va-pill" data-variant="status" data-state="nominal">Submitted</span></div><div class="v9-drawer-card-head"><p class="v9-drawer-card-meta">${esc(submitState.title || "Your report has been posted to GitHub.")}</p>${link}</div></article>`;
    }
    const prefilled = safeHttpsUrl(submitState.prefilledUrl);
    const imgBtns = submitState.hasImage
      ? '<button type="button" id="v9FallbackDownloadBtn" class="v9-card-action-btn">Download PNG</button><button type="button" id="v9FallbackCopyImgBtn" class="v9-card-action-btn">Copy Image</button>'
      : "";
    const openLink = prefilled ? `<a class="v9-card-action-btn v9-btn-primary" href="${esc(prefilled)}" target="_blank" rel="noopener noreferrer">Open Pre-filled GitHub Issue</a>` : "";
    return `<article class="v9-drawer-feed-card"><div class="v9-drawer-card-head"><h3>Fallback Transfer</h3><span class="va-pill" data-variant="status" data-state="warn">Manual Transfer</span></div><p class="v9-drawer-card-meta">${esc(submitState.message || "Direct upload unavailable. Transfer your redacted PNG and pre-filled report to GitHub:")}</p><div class="v9-drawer-actions">${imgBtns}${openLink}</div></article>`;
  }
  function renderReportTab(diag) {
    const mode = stagedMarkup ? (stagedMarkup.mode === "attach" ? "attach" : "capture") : "text";
    const mCls = (k) => `v9-card-action-btn${mode === k ? " is-active" : ""}`;
    const modeBar = '<div class="v9-capture-mode-bar">'
      + `<button type="button" id="v9CaptureScreenBtn" class="${mCls("capture")}" aria-pressed="${mode === "capture"}">Capture and Tag Current Screen</button>`
      + `<button type="button" id="v9AttachImageBtn" class="${mCls("attach")}" aria-pressed="${mode === "attach"}">Attach Existing Image</button>`
      + `<button type="button" id="v9TextOnlyBtn" class="${mCls("text")}" aria-pressed="${mode === "text"}">Submit Text Only</button>`
      + '<input type="file" id="v9IssueFileInput" accept="image/png,image/jpeg,image/webp" hidden></div>';
    let stagedHtml = "";
    if (stagedMarkup?.dataUrl) {
      const rTxt = `${stagedMarkup.redactedCount} ${stagedMarkup.redactedCount === 1 ? "region" : "regions"} redacted`;
      const pTxt = `${stagedMarkup.pinCount} ${stagedMarkup.pinCount === 1 ? "pin note" : "pin notes"}`;
      const pinsHtml = stagedMarkup.pins.length ? `<ul class="v9-markup-pin-list">${stagedMarkup.pins.map((p, i) => `<li class="v9-markup-pin-item"><span class="v9-markup-note-badge">${esc(p.kind)} ${i + 1}</span> <span>${esc(p.note)}</span></li>`).join("")}</ul>` : "";
      const thumbActs = '<div class="v9-drawer-actions"><button type="button" id="v9IssueEditMarkupBtn" class="v9-card-action-btn">Edit Markup</button><button type="button" id="v9IssueRemoveImageBtn" class="v9-card-action-btn">Remove</button></div>';
      stagedHtml = `<article class="v9-drawer-feed-card"><div class="v9-drawer-card-head"><img class="v9-issue-thumb-preview" src="${esc(stagedMarkup.dataUrl)}" alt="Redacted issue preview"><span class="v9-drawer-card-meta">${rTxt} &middot; ${pTxt}</span></div>${pinsHtml}${thumbActs}</article>`;
    }
    const diagRows = diag.fields.map(([k, v]) => `<div class="v9-diag-row"><dt>${esc(k)}</dt><dd class="v9-mono-num" data-diag-key="${esc(k.toLowerCase().replace(/[^a-z0-9]+/g, "-"))}">${esc(v)}</dd></div>`).join("");
    const formHtml = '<article class="v9-drawer-feed-card"><div class="v9-drawer-card-head"><h3>Report New Issue</h3><span class="va-pill" data-variant="status" data-state="nominal">Diagnostics Ready</span></div>'
      + `<label class="v9-drawer-card-meta" for="v9IssueTitleInput">Title</label><input type="text" id="v9IssueTitleInput" class="v9-input" value="${esc(draftTitle)}" placeholder="Concise summary of the issue">`
      + `<label class="v9-drawer-card-meta" for="v9IssueBodyInput">Details &amp; Steps to Reproduce</label><textarea id="v9IssueBodyInput" class="v9-textarea" rows="3" placeholder="What happened and how to reproduce it...">${esc(draftBody)}</textarea>`
      + `<dl class="v9-drawer-diag-grid">${diagRows}</dl>`
      + `<div class="v9-drawer-actions"><button type="button" id="v9IssueCopyDiagBtn" class="v9-card-action-btn">Copy Diagnostics</button><button type="button" id="v9IssueSubmitBtn" class="v9-card-action-btn v9-btn-primary"${submitting ? " disabled" : ""}>${submitting ? "Submitting..." : "Submit Issue"}</button></div></article>`;
    return modeBar + stagedHtml + formHtml + renderSubmitOutcomeHtml();
  }

  function applyStagedMarkup(res, mode) {
    if (!res || typeof res !== "object") return;
    const rawImg = String(res.dataUrl || res.data_url || res.pngDataUrl || res.image_data_url || res.image_base64 || res.imageBase64 || res.pngBase64 || "").trim();
    if (!rawImg) return;
    const isData = /^data:image\//i.test(rawImg), dataUrl = isData ? rawImg : `data:image/png;base64,${rawImg}`;
    const imageBase64 = isData ? rawImg.replace(/^data:image\/[a-z0-9.+-]+;base64,/i, "") : rawImg;
    const rawPins = Array.isArray(res.pins) ? res.pins : (Array.isArray(res.annotations) ? res.annotations : (Array.isArray(res.notes) ? res.notes : []));
    const pins = rawPins.map((p) => {
      const k = String(p?.kind || p?.type || p?.shape || p?.label || "pin").toLowerCase();
      return { kind: k.includes("box") || k.includes("rect") ? "Box" : "Pin", note: asciiClean(p?.note || p?.text || p?.label || p?.description || "", "Annotation") };
    });
    const redactedCount = Number(res.redactionCount ?? res.redactedCount ?? res.redacted_count ?? res.regionsRedacted ?? (Array.isArray(res.redactions) ? res.redactions.length : 0)) || 0;
    const pinCount = Number(res.pinCount ?? res.pin_count ?? pins.length) || pins.length;
    const baseDataUrl = String(res.baseDataUrl || dataUrl), anns = Array.isArray(res.annotations) ? res.annotations.map((a) => ({ ...a })) : [];
    stagedMarkup = { mode: mode === "attach" ? "attach" : "capture", dataUrl, baseDataUrl, annotations: anns, imageBase64, redactedCount, pinCount, pins };
    submitState = null; renderIssueHub();
  }

  async function invokeMarkup(method, arg, unavailableMsg, mode) {
    if (typeof V9.IssueMarkup?.[method] !== "function") { V9.showToast?.(unavailableMsg); return; }
    let applied = false;
    const isPayload = (r) => Boolean(r && typeof r === "object" && (r.pngDataUrl || r.dataUrl || r.data_url || r.image_data_url || r.image_base64 || r.imageBase64 || r.pngBase64));
    const applyOnce = (res) => { if (!applied && isPayload(res)) { applied = true; applyStagedMarkup(res, mode || stagedMarkup?.mode || "capture"); } };
    try {
      const opts = { onComplete: applyOnce };
      const res = arg !== undefined ? await V9.IssueMarkup[method](arg, opts) : await V9.IssueMarkup[method](opts);
      if (isPayload(res)) applyOnce(res);
    } catch (err) { V9.showToast?.(err?.message || "Markup cancelled."); }
  }

  function buildCombinedBody(diag) {
    const parts = [];
    if (draftBody.trim()) parts.push(draftBody.trim());
    if (stagedMarkup?.pins?.length) {
      const list = stagedMarkup.pins.map((p, idx) => `${idx + 1}. ${p.kind} ${idx + 1}: ${p.note}`).join("\n");
      parts.push(`### Screenshot Notes (${stagedMarkup.redactedCount} redacted, ${stagedMarkup.pinCount} ${stagedMarkup.pinCount === 1 ? "pin" : "pins"})\n${list}`);
    }
    parts.push(`### Environment Diagnostics\n\`\`\`\n${diag.text}\n\`\`\``);
    return parts.join("\n\n");
  }

  async function handleSubmitIssue() {
    draftTitle = getEl("v9IssueTitleInput")?.value ?? draftTitle; draftBody = getEl("v9IssueBodyInput")?.value ?? draftBody;
    const title = draftTitle.trim();
    if (!title) { V9.showToast?.("Please enter an issue title."); getEl("v9IssueTitleInput")?.focus?.(); return; }
    const body = buildCombinedBody(buildDiagnostics()), payload = { title, body, image_base64: stagedMarkup?.imageBase64 || null };
    submitting = true; renderIssueHub();
    const demoSubmit = isDemoMode() ? (V9.Demo?.submitDemoIssue || V9.Demo?.submitIssue) : null;
    const res = typeof demoSubmit === "function"
      ? await Promise.resolve(demoSubmit(payload)).then((d) => ({ ok: true, status: 200, data: d })).catch((e) => ({ ok: false, status: 0, data: null, error: e?.message }))
      : await apiRequest("/web/api/github/issues/submit", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload) });
    submitting = false;
    const d = res.data || {}, issueObj = d.issue && typeof d.issue === "object" ? d.issue : d;
    const hasFallback = Boolean(d.offline_fallback || d.prefilled_url || d.fallback_url || d.fallback === "prefilled_url" || d.method === "prefilled_url");
    const isCreated = Boolean(d.submitted === true || d.created === true || (d.demo && d.mode === "preview" && issueObj.number));
    const fallbackMode = Boolean(!isCreated || d.fallback === "prefilled_url" || d.method === "prefilled_url");
    if (!res.ok && !hasFallback) {
      if (res.status === 401 || res.status === 403) V9.handleUnauthorized?.(res.status);
      V9.showToast?.(d.error || d.detail || res.error || "Unable to submit issue.");
    } else if (!fallbackMode) {
      const number = issueObj.number ?? d.number ?? d.issue_number ?? "", url = issueObj.html_url ?? d.html_url ?? issueObj.url ?? d.url ?? "";
      submitState = { kind: "created", number, url, title };
      mineCache = null; stagedMarkup = null; draftTitle = ""; draftBody = "";
      V9.showToast?.(`Issue #${submitState.number || ""} created`.trim());
    } else {
      const repo = asciiClean(d.repo || pulseCache?.repo || authCache?.repo || DEFAULT_REPO, DEFAULT_REPO);
      const clipped = body.length > 5000 ? `${body.slice(0, 5000)}\n\n...(truncated for URL transfer)` : body;
      const fallbackUrl = safeHttpsUrl(d.prefilled_url || d.fallback_url || issueObj.html_url || d.html_url || issueObj.url || d.url) || `https://github.com/${repo}/issues/new?title=${encodeURIComponent(title)}&body=${encodeURIComponent(clipped)}`;
      submitState = { kind: "fallback", hasImage: Boolean(stagedMarkup?.dataUrl), imageDataUrl: stagedMarkup?.dataUrl || "", prefilledUrl: fallbackUrl, message: asciiClean(d.message || d.reason || "", "") };
    }
    renderIssueHub();
  }
  function bindTabEvents(ver) {
    const on = (id, evName, fn) => getEl(id)?.addEventListener(evName, fn);
    on("v9KnownRefreshBtn", "click", async () => { await fetchKnownIssues(ver, true); renderIssueHub(); });
    on("v9MineRefreshBtn", "click", async () => { await fetchMyIssues(true); renderIssueHub(); });
    on("v9MineSignInBtn", "click", () => V9.GitHubAuth?.openSignInPrompt?.("profile"));
    on("v9CaptureScreenBtn", "click", () => invokeMarkup("captureAndTagScreen", undefined, "Screen markup tool is unavailable.", "capture"));
    on("v9AttachImageBtn", "click", () => getEl("v9IssueFileInput")?.click?.());
    on("v9IssueFileInput", "change", (ev) => { const f = ev.target?.files?.[0]; if (ev.target) ev.target.value = ""; if (f) invokeMarkup("attachAndTagFile", f, "Image markup tool is unavailable.", "attach"); });
    on("v9IssueEditMarkupBtn", "click", () => invokeMarkup("reopenMarkup", stagedMarkup, "Image markup tool is unavailable.", stagedMarkup?.mode || "capture"));
    on("v9IssueRemoveImageBtn", "click", () => { stagedMarkup = null; submitState = null; renderIssueHub(); });
    on("v9TextOnlyBtn", "click", () => { stagedMarkup = null; submitState = null; renderIssueHub(); });
    on("v9IssueTitleInput", "input", (ev) => { draftTitle = ev.target?.value || ""; });
    on("v9IssueBodyInput", "input", (ev) => { draftBody = ev.target?.value || ""; });
    on("v9IssueCopyDiagBtn", "click", (ev) => copyText(buildDiagnostics().text, ev.currentTarget, "Copied diagnostics summary"));
    on("v9IssueSubmitBtn", "click", () => handleSubmitIssue());
    on("v9FallbackDownloadBtn", "click", () => downloadStagedImage(submitState?.imageDataUrl || stagedMarkup?.dataUrl));
    on("v9FallbackCopyImgBtn", "click", (ev) => copyStagedImage(submitState?.imageDataUrl || stagedMarkup?.dataUrl, ev.currentTarget));
  }
  function handleSubnavKeydown(ev) {
    const key = ev?.key;
    if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(key)) return;
    ev.preventDefault?.();
    const idx = Math.max(0, TAB_KEYS.indexOf(activeTab));
    const nextIdx = key === "ArrowRight" ? (idx + 1) % TAB_KEYS.length : (key === "ArrowLeft" ? (idx - 1 + TAB_KEYS.length) % TAB_KEYS.length : (key === "Home" ? 0 : TAB_KEYS.length - 1));
    switchIssueTab(TAB_KEYS[nextIdx], { focusTab: true });
  }
  async function renderIssueHub(opts) {
    const ver = getInstalledVersion(), auth = await resolveGitHubAuth(Boolean(opts?.refreshAuth));
    if (canFetchLive() && !opts?.skipAutoFetch) {
      if (activeTab === "known" && (!knownCache || knownVersion !== ver) && !knownLoading) fetchKnownIssues(ver, false).then(() => { if (activeTab === "known") renderIssueHub({ skipAutoFetch: true }); });
      else if (activeTab === "mine" && auth?.signedIn && !mineCache && !mineLoading) fetchMyIssues(false).then(() => { if (activeTab === "mine") renderIssueHub({ skipAutoFetch: true }); });
    }
    const tabs = [["known", "v9IssueTabKnown", "Known on This Version"], ["mine", "v9IssueTabMine", "My Issues"], ["report", "v9IssueTabReport", "Report New"]];
    const subnavHtml = `<div id="v9IssueSubnav" class="va-tb-group v9-caret-seg v9-issue-subnav" role="tablist" aria-label="Issue tracker sections">${tabs.map(([k, id, lbl]) => `<button type="button" id="${id}" class="v9-caret-seg-btn" role="tab" data-issue-tab="${k}" aria-selected="${activeTab === k ? "true" : "false"}" tabindex="${activeTab === k ? "0" : "-1"}">${esc(lbl)}</button>`).join("")}</div>`;
    const diag = buildDiagnostics(), bodyHtml = activeTab === "known" ? renderKnownTab(ver) : (activeTab === "mine" ? renderMineTab(auth) : renderReportTab(diag));
    const activeTabId = tabs.find(([k]) => k === activeTab)?.[1] || "v9IssueTabKnown";
    setSlotHtml("v9DrawerIssueSlot", "setIssueSlot", `<div class="v9-drawer-feed-list">${subnavHtml}<div id="v9IssuePanel" role="tabpanel" aria-labelledby="${activeTabId}">${bodyHtml}</div></div>`);
    const subnav = getEl("v9IssueSubnav");
    if (subnav) { subnav.addEventListener("keydown", handleSubnavKeydown); subnav.querySelectorAll("[data-issue-tab]").forEach((b) => b.addEventListener("click", () => switchIssueTab(b.getAttribute("data-issue-tab")))); }
    bindTabEvents(ver); syncLiveDiagnostics();
    if (opts?.focusTab) getEl(activeTabId)?.focus?.();
  }
  function switchIssueTab(tab, opts) { const next = String(tab || "").toLowerCase(); if (TAB_KEYS.includes(next)) { activeTab = next; renderIssueHub(opts); } }
  function onGitHubStatusChanged(ev) {
    if (!ev || ev === lastHandledEv || (ev.currentTarget === window && ev.target === document)) return;
    lastHandledEv = ev; authCache = null; mineCache = null;
    if (getEl("v9DrawerIssueSlot")) renderIssueHub({ refreshAuth: true });
  }
  function reset() {
    clearPulseTimer(); pulseLoaded = false; boundPulseEl = null; setOawPulseState(false);
    pulseCache = null; pulseLoading = false; knownCache = null; knownVersion = ""; knownLoading = false; mineCache = null; mineLoading = false; authCache = null;
    activeTab = "known"; draftTitle = ""; draftBody = ""; stagedMarkup = null; submitState = null; submitting = false;
    ["v9DrawerNewsfeedSlot", "v9DrawerIssueSlot"].forEach((id, i) => { setSlotHtml(id, i ? "setIssueSlot" : "setNewsfeedSlot", ""); const el = getEl(id); if (el) el.innerHTML = ""; });
  }
  function init() {
    const refreshUnlocked = initialized && canFetchLive();
    if (!initialized && typeof document !== "undefined") {
      initialized = true; document.addEventListener("agy:github-status-changed", onGitHubStatusChanged);
      getEl("v9ProfileBtn")?.addEventListener?.("click", syncLiveDiagnostics);
      if (typeof window !== "undefined") { window.addEventListener("agy:github-status-changed", onGitHubStatusChanged); window.addEventListener("resize", syncLiveDiagnostics); window.addEventListener("orientationchange", syncLiveDiagnostics); }
    }
    if (refreshUnlocked) { authCache = null; knownCache = null; mineCache = null; }
    initOawPulseBridge(false);
    if (getEl("v9DrawerNewsfeedSlot")) renderNewsfeed(refreshUnlocked ? { forceRefresh: true } : undefined);
    if (getEl("v9DrawerIssueSlot")) renderIssueHub(refreshUnlocked ? { refreshAuth: true } : undefined);
  }
  V9.IssueTracker = { init, reset, renderNewsfeed, renderIssueHub, switchIssueTab, syncLiveDiagnostics, syncOawPulseTheme, refreshPulse: () => renderNewsfeed({ forceRefresh: true }), refreshKnownIssues: () => fetchKnownIssues(getInstalledVersion(), true).then(() => renderIssueHub()), refreshMyIssues: () => fetchMyIssues(true).then(() => renderIssueHub()), getState: () => ({ activeTab, pulseCache, knownCache, mineCache, authCache, stagedMarkup }) };
  if (typeof document !== "undefined") { if (document.readyState && document.readyState !== "loading") init(); else if (typeof document.addEventListener === "function") document.addEventListener("DOMContentLoaded", () => init(), { once: true }); }
})();
