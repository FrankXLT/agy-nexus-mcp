/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 -- About Drawer Panel, Release Checker, Safe Changelog, Links & Metric Glossary */
(() => {
  const root = typeof window !== "undefined" ? window : globalThis;
  const V9 = (root.AgyV9 = root.AgyV9 || root.V9 || {});
  root.V9 = root.V9 || V9;
  const UPGRADE_CMD = "docker compose pull && docker compose up -d && docker restart ag-bridge-mcp";
  const DEMO_OPT_OUT_KEY = "nexus_v9_demo_opt_out";
  const boundEls = new WeakSet();
  let triggerRef = null, refreshing = false, copyTimer = null, metaSeq = 0, bgRefreshPromise = null, openingDrawer = false;

  const getEl = (id) => (typeof document !== "undefined" && typeof document.getElementById === "function" ? document.getElementById(id) : null);
  const qsa = (node, sel) => (node && typeof node.querySelectorAll === "function" ? Array.from(node.querySelectorAll(sel)) : []);
  const getDrawer = () => getEl("v9ProfileDrawer");
  const getAboutHost = () => { const d = getDrawer(); return d ? (d.querySelector?.('[data-drawer-panel="updates"], [data-drawer-panel="about"]') || getEl("v9DrawerPanelAbout") || d) : getEl("v9AboutDialog"); };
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

  const isUnknownVer = (s) => !s || /^(?:v?unknown|none|null|n\/a|\u2014|-)$/i.test(String(s).trim());

  function unwrapVersion(val, fallback = "5.0.0") {
    if (typeof val === "string") { const t = val.trim(); return isUnknownVer(t) ? fallback : t; }
    if (val && typeof val === "object") {
      if (val.version_info && typeof val.version_info === "object") { const n = unwrapVersion(val.version_info, ""); if (!isUnknownVer(n)) return n; }
      for (const k of ["installed_version", "installed", "current", "version", "latest_version", "latest_tag", "remote"]) {
        if (typeof val[k] === "string" && !isUnknownVer(val[k])) return val[k].trim();
      }
    }
    return fallback;
  }

  function buildFallbackRelease() {
    const st = getState(), ch = st.bundle && st.bundle.code_health ? st.bundle.code_health : null;
    const rawVer = ch && (ch.version || ch.github_version || ch.server_version), ver = unwrapVersion(rawVer, "5.0.0").replace(/^v/i, "");
    const rawLatest = (rawVer && typeof rawVer === "object") ? [rawVer.latest_tag, rawVer.latest_version, rawVer.remote].find((x) => typeof x === "string" && !isUnknownVer(x)) || "" : "";
    const latestClean = isUnknownVer(rawLatest) ? "" : String(rawLatest).trim().replace(/^v/i, "");
    return {
      installed_version: ver, latest_version: latestClean, latest_tag: latestClean ? `v${latestClean}` : "",
      update_available: Boolean(rawVer && typeof rawVer === "object" && rawVer.update_available),
      opt_out: Boolean(st.demoMode && readStore(DEMO_OPT_OUT_KEY) === "1"), source: st.demoMode ? "demo" : "local_changelog",
      notes: "## Current Release\n- Quiet UI metrology dashboard with live 5h/7d quota pacers, burn forensics, and session replay.\n- Local CHANGELOG fallback active when offline or in Demo snapshot mode.",
      contributors: Array.isArray(ch && ch.contributors) ? ch.contributors : [],
    };
  }

  function extractReleaseMeta(input) {
    if (!input || typeof input !== "object") return null;
    if (input.version_info && typeof input.version_info === "object") return input.version_info;
    return ("installed_version" in input || "latest_tag" in input || "latest_version" in input || "update_available" in input || "opt_out" in input) ? input : null;
  }

  const isBootSummaryPayload = (input) => Boolean(input && typeof input === "object" && input.version_info && ("top_tiles" in input || "payload_version" in input || "kpis_summary" in input));

  function resolveReleaseInfo() {
    const st = getState();
    const merged = Object.assign({}, buildFallbackRelease(), st.releaseInfo || (st.bundle && st.bundle.version_info) || {});
    if (st.demoMode && readStore(DEMO_OPT_OUT_KEY) === "1") merged.opt_out = true;
    return merged;
  }

  function applyReleaseState(meta, fromBootSummary) {
    if (!meta || typeof meta !== "object") return null;
    const st = getState(), next = Object.assign({}, buildFallbackRelease(), st.releaseInfo || {}, meta);
    next._fromBootSummary = fromBootSummary !== undefined ? Boolean(fromBootSummary) : Boolean(meta._fromBootSummary);
    next.notes_truncated = Boolean(meta.notes_truncated);
    if (st.demoMode) next.opt_out = readStore(DEMO_OPT_OUT_KEY) === "1" ? true : Boolean(meta.opt_out);
    st.releaseInfo = next;
    const dot = getEl("v9UpdateDot"), showDot = Boolean(next.update_available === true && !next.opt_out);
    dot?.classList?.toggle?.("hidden", !showDot);
    dot?.setAttribute?.("aria-hidden", String(!showDot));
    if (typeof V9.Settings?.syncUI === "function") V9.Settings.syncUI();
    const dlg = getDrawer() || getEl("v9AboutDialog");
    if (dlg && dlg.open) render(next);
    else if (getEl("v9HealthBody")) renderHealth(st.bundle);
    return next;
  }

  async function syncUpdateDot(releaseMeta) {
    const direct = extractReleaseMeta(releaseMeta);
    if (direct) return applyReleaseState(direct, isBootSummaryPayload(releaseMeta) || Boolean(direct._fromBootSummary));
    const st = getState(), bundleMeta = extractReleaseMeta(st.bundle && st.bundle.version_info);
    if (bundleMeta) return applyReleaseState(bundleMeta, Boolean(bundleMeta._fromBootSummary));
    const cachedMeta = extractReleaseMeta(st.releaseInfo);
    if (cachedMeta) return applyReleaseState(cachedMeta, Boolean(cachedMeta._fromBootSummary));
    if (st.demoMode || typeof V9.apiFetch !== "function") return applyReleaseState(buildFallbackRelease(), false);
    try { const res = await V9.apiFetch("/web/api/release/metadata"); if (res && !res.error && !res.locked) return applyReleaseState(res, false); } catch (_) {}
    return applyReleaseState(buildFallbackRelease(), false);
  }

  function sanitizeInlineMarkdown(raw) {
    const src = String(raw || "");
    if (!src) return "";
    const dropTick = new Set();
    let openTick = -1;
    for (let i = 0; i < src.length; i += 1) {
      if (src[i] !== "`") continue;
      if (openTick === -1) openTick = i;
      else if (i === openTick + 1) { dropTick.add(openTick); dropTick.add(i); openTick = -1; }
      else openTick = -1;
    }
    if (openTick !== -1) dropTick.add(openTick);
    let step1 = "";
    for (let i = 0; i < src.length; i += 1) { if (!dropTick.has(i)) step1 += src[i]; }
    const segs = step1.split(/(`[^`]+`)/g);
    for (let idx = 0; idx < segs.length; idx += 1) {
      if (segs[idx].startsWith("`")) continue;
      segs[idx] = segs[idx].replace(/\[([^\]]*)\]\([^)]*$/, "$1");
      if (idx === segs.length - 1) segs[idx] = segs[idx].replace(/\[([^\[\]]*)$/, "$1");
    }
    const step2 = segs.join(""), out = [], boldMarks = [];
    let inCode = false;
    for (let i = 0; i < step2.length; i += 1) {
      const ch = step2[i];
      if (ch === "`") { inCode = !inCode; out.push(ch); continue; }
      if (!inCode && ch === "*" && step2[i + 1] === "*") {
        const prev = boldMarks[boldMarks.length - 1];
        if (prev && prev.idx === out.length - 2 && boldMarks.length % 2 === 1) { out.length -= 2; boldMarks.pop(); }
        else { boldMarks.push({ idx: out.length }); out.push("*", "*"); }
        i += 1; continue;
      }
      out.push(ch);
    }
    if (boldMarks.length % 2 === 1) out.splice(boldMarks[boldMarks.length - 1].idx, 2);
    return out.join("");
  }

  function appendInlineMarkdown(parent, line, allowBold = true) {
    const clean = allowBold ? sanitizeInlineMarkdown(line) : String(line || "");
    const tokenRe = allowBold ? /(`[^`]+`|\*\*(?:[^*`]|`[^`]+`|\*(?!\*))+\*\*|\[[^\]]+\]\([^)\s]+\))/g : /(`[^`]+`|\[[^\]]+\]\([^)\s]+\))/g;
    let last = 0, m;
    while ((m = tokenRe.exec(clean)) !== null) {
      if (m.index > last) parent.appendChild(document.createTextNode(clean.slice(last, m.index)));
      const tok = m[0];
      if (tok.startsWith("`")) parent.appendChild(makeEl("code", "v9-about-code", tok.slice(1, -1)));
      else if (allowBold && tok.startsWith("**")) {
        const inner = tok.slice(2, -2);
        if (inner.includes("`") || inner.includes("](")) { const strong = makeEl("strong", ""); appendInlineMarkdown(strong, inner, false); parent.appendChild(strong); }
        else parent.appendChild(makeEl("strong", "", inner));
      } else if (tok.startsWith("[")) {
        const splitIdx = tok.indexOf("]("), label = tok.slice(1, splitIdx), url = safeHttpsUrl(tok.slice(splitIdx + 2, -1));
        if (url) { const a = makeEl("a", "v9-about-md-link", label); a.setAttribute("href", url); a.setAttribute("target", "_blank"); a.setAttribute("rel", "noopener noreferrer"); parent.appendChild(a); }
        else parent.appendChild(document.createTextNode(label));
      }
      last = tokenRe.lastIndex;
    }
    if (last < clean.length) parent.appendChild(document.createTextNode(clean.slice(last)));
  }

  function appendCodeFence(container, fenceLines) {
    if (!fenceLines.length) return;
    const pre = makeEl("pre", "v9-about-pre"), code = makeEl("code", "v9-about-pre-code", fenceLines.join("\n"));
    if (pre.style) Object.assign(pre.style, { margin: "0.25rem 0 0.45rem", padding: "0.45rem 0.6rem", overflowX: "auto", borderRadius: "4px", border: "1px solid var(--border-hairline)", background: "var(--bg-elevated)" });
    if (code.style) { code.style.fontFamily = "var(--font-mono)"; code.style.fontSize = "var(--ts-xs)"; }
    pre.appendChild(code); container.appendChild(pre);
  }

  function appendListItem(container, listStack, tag, indent, text) {
    while (listStack.length > 1 && indent < listStack[listStack.length - 1].indent) listStack.pop();
    const top = listStack[listStack.length - 1];
    if (top && indent <= top.indent && top.tag !== tag) listStack.pop();
    const active = listStack[listStack.length - 1];
    if (!active) {
      const rootList = makeEl(tag, tag === "ol" ? "v9-about-md-list v9-about-md-ol" : "v9-about-md-list");
      if (tag === "ol" && rootList.style) rootList.style.listStyleType = "decimal";
      container.appendChild(rootList); listStack.push({ tag, indent, listEl: rootList, lastLi: null });
    } else if (indent > active.indent) {
      const subList = makeEl(tag, tag === "ol" ? "v9-about-md-list v9-about-md-ol v9-about-md-sublist" : "v9-about-md-list v9-about-md-sublist");
      if (subList.style) { Object.assign(subList.style, { margin: "0.2rem 0 0.1rem", paddingInlineStart: "1.1rem" }); if (tag === "ol") subList.style.listStyleType = "decimal"; }
      (active.lastLi || active.listEl).appendChild(subList); listStack.push({ tag, indent, listEl: subList, lastLi: null });
    }
    const frame = listStack[listStack.length - 1], li = makeEl("li", "v9-about-md-li");
    appendInlineMarkdown(li, text); frame.listEl.appendChild(li); frame.lastLi = li;
  }

  function renderMarkdownNotes(meta) {
    const container = getEl("v9AboutNotes");
    if (!container || typeof document === "undefined") return;
    clearNode(container);
    const rawSrc = String(meta.source || meta.notes_source || "").toLowerCase();
    const srcLabel = rawSrc.includes("github") ? "GitHub Release" : (rawSrc.includes("demo") ? "Demo Snapshot" : "Local CHANGELOG Fallback");
    const srcEl = getEl("v9AboutNotesSource") || getEl("v9AboutSource");
    if (srcEl) srcEl.textContent = srcLabel; else container.appendChild(makeEl("div", "v9-about-notes-source", `Source: ${srcLabel}`));
    const rawNotes = String(meta.release_notes || meta.notes || meta.body || meta.changelog || "").trim();
    if (!rawNotes) { container.appendChild(makeEl("p", "v9-about-md-p", "Release notes are unavailable offline. Inspect CHANGELOG.md in the repository for details.")); return; }
    const listStack = []; let inFence = false, fenceLines = [];
    rawNotes.split(/\r?\n/).forEach((rawLine) => {
      const line = rawLine.trim();
      if (inFence) { if (line.startsWith("```")) { appendCodeFence(container, fenceLines); inFence = false; fenceLines = []; } else fenceLines.push(rawLine); return; }
      if (line.startsWith("```")) { listStack.length = 0; if (line.length > 6 && line.endsWith("```")) { appendCodeFence(container, [line.slice(3, -3).trim()]); return; } inFence = true; fenceLines = []; return; }
      if (!line) { listStack.length = 0; return; }
      const heading = line.match(/^#{1,6}\s+(.+)$/);
      if (heading) { listStack.length = 0; const h = makeEl("h4", "v9-about-md-h"); appendInlineMarkdown(h, heading[1]); container.appendChild(h); return; }
      const bullet = rawLine.match(/^(\s*)[-*+]\s+(.+)$/), numItem = !bullet && rawLine.match(/^(\s*)\d+\.\s+(.+)$/);
      if (bullet) { appendListItem(container, listStack, "ul", bullet[1].replace(/\t/g, "  ").length, bullet[2]); return; }
      if (numItem) { appendListItem(container, listStack, "ol", numItem[1].replace(/\t/g, "  ").length, numItem[2]); return; }
      listStack.length = 0; const p = makeEl("p", "v9-about-md-p"); appendInlineMarkdown(p, line); container.appendChild(p);
    });
    if (inFence) appendCodeFence(container, fenceLines);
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
    const src = meta && meta.version_info && typeof meta.version_info === "object" ? meta.version_info : (meta || {});
    const installed = unwrapVersion(src.installed_version || src.installed || src.version, "5.0.0").replace(/^v/i, "");
    const rawLatest = [src.latest_tag, src.latest_version, meta?.latest_tag, meta?.latest_version]
      .map((v) => (v && typeof v === "object" ? unwrapVersion(v, "") : String(v || "").trim()))
      .find((v) => !isUnknownVer(v)) || "";
    const latest = rawLatest ? `v${rawLatest.replace(/^v/i, "")}` : "\u2014";
    const instEl = getEl("v9AboutInstalled") || getEl("v9AboutInstalledVersion");
    const latestEl = getEl("v9AboutLatest") || getEl("v9AboutLatestVersion");
    const badgeEl = getEl("v9AboutBadge") || getEl("v9AboutStatusBadge");
    if (instEl) instEl.textContent = installed;
    if (latestEl) latestEl.textContent = latest;
    if (badgeEl) applyBadgeStyle(badgeEl, src);
    if (instEl || badgeEl || typeof document === "undefined") return;
    const notesEl = getEl("v9AboutNotes"), parent = notesEl?.parentNode || getAboutHost();
    if (!parent) return;
    let summary = getEl("v9AboutVersionSummary");
    if (!summary) {
      summary = makeEl("div", "v9-about-version-summary"); summary.id = "v9AboutVersionSummary";
      summary.setAttribute?.("id", "v9AboutVersionSummary");
      if (notesEl && notesEl.parentNode === parent) parent.insertBefore(summary, notesEl); else parent.appendChild(summary);
    }
    clearNode(summary);
    summary.appendChild(makeEl("span", "v9-about-ver-item", `Installed: ${installed}`));
    summary.appendChild(makeEl("span", "v9-about-ver-item", `Latest: ${latest}`));
    const badge = makeEl("span", "v9-about-badge");
    applyBadgeStyle(badge, src); summary.appendChild(badge);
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
    if (target) { clearNode(target); list.forEach((c) => { const chip = buildContributorChip(c); if (chip) target.appendChild(chip); }); }
    else if (linksEl && list.length && typeof document !== "undefined") {
      const wrap = makeEl("div", "v9-about-contributors");
      wrap.appendChild(makeEl("span", "v9-about-contrib-label", "Top Contributors:"));
      list.forEach((c) => { const chip = buildContributorChip(c); if (chip) wrap.appendChild(chip); });
      linksEl.appendChild(wrap);
    }
  }

  const GLOSSARY_CARDS = [
    ["Caliper Carets", "5h downward filled vs 7d upward hollow caret plotted against the 90/10 target.", [["line", { x1: 6, y1: 14, x2: 90, y2: 14, stroke: "currentColor", "stroke-opacity": "0.35", "stroke-width": 1.5 }], ["line", { x1: 80, y1: 4, x2: 80, y2: 24, stroke: "var(--v9-alert-ochre, #d97706)", "stroke-width": 1.5, "stroke-dasharray": "2 2" }], ["polygon", { points: "54,12 49,4 59,4", fill: "var(--v9-accent, #2563eb)" }], ["polygon", { points: "68,16 63,24 73,24", fill: "none", stroke: "var(--v9-accent, #2563eb)", "stroke-width": 1.5 }]]],
    ["Quota Pacer Curves", "Solid Actual, dotted Active-Period Avg (excluding idle windows), and dashed Expected at Reset.", [["path", { d: "M6,22 L38,16 L88,8", fill: "none", stroke: "var(--v9-accent, #2563eb)", "stroke-width": 2 }], ["line", { x1: 6, y1: 20, x2: 88, y2: 11, stroke: "currentColor", "stroke-width": 1.5, "stroke-dasharray": "2 3" }], ["line", { x1: 6, y1: 24, x2: 88, y2: 15, stroke: "var(--v9-ink-muted, #64748b)", "stroke-width": 1.5, "stroke-dasharray": "5 3" }]]],
    ["Early-Refill Boundaries", "A > 2% quota jump or > 15m reset jump starts a clean cycle without distorting burn rate.", [["polyline", { points: "6,18 42,23 44,6 88,12", fill: "none", stroke: "var(--v9-accent, #2563eb)", "stroke-width": 2 }], ["line", { x1: 43, y1: 3, x2: 43, y2: 25, stroke: "var(--v9-alert-ochre, #d97706)", "stroke-width": 1.5, "stroke-dasharray": "3 2" }]]],
    ["Disconnect Hop Forensics", "Classifies drops across Local LS Restart, 30-120s Idle Cliff, Provider Reset, and 240s Headless Cap.", [["line", { x1: 6, y1: 14, x2: 90, y2: 14, stroke: "currentColor", "stroke-opacity": "0.3", "stroke-width": 1.5 }], ["circle", { cx: 18, cy: 14, r: 3.5, fill: "var(--v9-accent, #2563eb)" }], ["rect", { x: 37, y: 10, width: 8, height: 8, rx: 1.5, fill: "var(--v9-alert-ochre, #d97706)" }], ["circle", { cx: 61, cy: 14, r: 3.5, fill: "none", stroke: "currentColor", "stroke-width": 1.5 }], ["rect", { x: 78, y: 10, width: 8, height: 8, rx: 1.5, fill: "currentColor", "fill-opacity": "0.65" }]]],
  ];

  function renderGlossary() {
    const glossary = getEl("v9MetricGlossary");
    if (!glossary || typeof document === "undefined") return;
    clearNode(glossary);
    GLOSSARY_CARDS.forEach(([title, desc, shapes]) => {
      const box = makeEl("article", "v9-glossary-card"), svg = makeSvgEl("svg", { class: "v9-glossary-key", viewBox: "0 0 96 28", width: 96, height: 28, "aria-hidden": "true" });
      shapes.forEach(([tag, attrs]) => svg.appendChild(makeSvgEl(tag, attrs)));
      box.appendChild(svg); box.appendChild(makeEl("h5", "v9-glossary-title", title)); box.appendChild(makeEl("p", "v9-glossary-desc", desc));
      glossary.appendChild(box);
    });
  }

  function buildHealthWatchTable(watch) {
    const wrap = makeEl("div", "va-table-wrap v9-table-scroll");
    wrap.setAttribute("tabindex", "0"); wrap.setAttribute("role", "region"); wrap.setAttribute("aria-label", "Module size watchlist");
    const tbl = makeEl("table", "v9-table booktabs"), thead = makeEl("thead"), hdr = makeEl("tr"), tbody = makeEl("tbody");
    [["Module", ""], ["Lines", "num"], ["Sym", "num"], ["Status", ""]].forEach(([lbl, cls]) => hdr.appendChild(makeEl("th", cls, lbl)));
    thead.appendChild(hdr); tbl.appendChild(thead);
    watch.forEach((m) => {
      const tr = makeEl("tr"), lines = Number(m.lines || 0), pill = makeEl("span", "va-pill", m.status || "ok"), tdSt = makeEl("td");
      pill.setAttribute("data-variant", "status"); pill.setAttribute("data-state", lines > 650 ? "fault" : (lines > 500 ? "warn" : "nominal"));
      tdSt.appendChild(pill);
      const full = String(m.name || ""), tdMod = makeEl("td", "v9-health-mod-name", full.replace(/^(?:src\/agy_nexus\/|web\/v9\/|tests\/|scripts\/)/, ""));
      if (full) tdMod.setAttribute("title", full);
      tr.appendChild(tdMod); tr.appendChild(makeEl("td", "num", lines));
      tr.appendChild(makeEl("td", "num", Number(m.symbols || 0))); tr.appendChild(tdSt); tbody.appendChild(tr);
    });
    tbl.appendChild(tbody); wrap.appendChild(tbl); return wrap;
  }

  function renderHealth(bundleArg) {
    const b = bundleArg || getState().bundle || null, bodyEl = getEl("v9HealthBody");
    if (typeof V9.ProfileDrawer?.renderHealthDrawer === "function") {
      const ok = V9.ProfileDrawer.renderHealthDrawer(b), hasBody = bodyEl && ((bodyEl.children && bodyEl.children.length) || (bodyEl.childNodes && bodyEl.childNodes.length) || String(bodyEl.textContent || "").trim());
      if (ok === true || (ok !== false && hasBody)) return true;
    }
    if (b && b.project_scope && V9.ProjectView?.renderProjectHealthDrawer?.(b)) return true;
    const titleEl = getEl("v9HealthDrawerTitle"), sumEls = [getEl("v9HealthDrawerSummary"), getEl("v9HealthSummary")].filter(Boolean);
    if (!titleEl && !sumEls.length && !bodyEl) return false;
    if (titleEl) titleEl.textContent = "Workstation Code Health, Routing & 3-2-1 Backup";
    const ch = (b && b.code_health) || {}, rt = (b && b.routing_telemetry) || {}, bk = (b && b.backup_321) || {}, mh = ch.modular_hygiene || {};
    const sumText = b ? `${mh.compliant_500 || 0}/${mh.total_modules || 0} <=500L | ${Number(mh.violations_over_650 || 0)} >650L | Slots ${rt.active_slots || 0} | Backup ${bk.short_sha || "-"}` : "Workstation health summary loads after telemetry sync.";
    sumEls.forEach((el) => { el.textContent = sumText; });
    if (!bodyEl || typeof document === "undefined") return true;
    clearNode(bodyEl);
    const strip = makeEl("div", "v9-health-strip"), rel = (ch.version && ch.version.status_label) || (b && b.version) || resolveReleaseInfo().installed_version || "5.6.1";
    [`Release: ${rel}`, `Praxis Symbols: ${(ch.polyglot_health && ch.polyglot_health.total_symbols) || 0}`, `Pinned Slots: ${rt.active_slots || 0} (${rt.pinned_calls || 0} pinned / ${rt.auto_resolved_calls || 0} auto)`, `3-2-1 Backup: ${bk.status_label || "-"} (${bk.age || "-"})`].forEach((t) => strip.appendChild(makeEl("span", "", t)));
    bodyEl.appendChild(strip);
    const watch = Array.isArray(mh.watchlist_and_exceptions) ? mh.watchlist_and_exceptions.slice(0, 12) : [];
    if (watch.length) bodyEl.appendChild(buildHealthWatchTable(watch));
    return true;
  }

  function render(releaseMeta) {
    const meta = extractReleaseMeta(releaseMeta) || resolveReleaseInfo(), cmdEl = getEl("v9AboutUpgradeCmd");
    renderVersionSummary(meta); renderMarkdownNotes(meta);
    if (cmdEl) { if (cmdEl.tagName === "INPUT" || cmdEl.tagName === "TEXTAREA") cmdEl.value = UPGRADE_CMD; else cmdEl.textContent = UPGRADE_CMD; }
    renderLinksAndContributors(meta); renderGlossary(); renderHealth(getState().bundle);
  }

  function setStatusMsg(msg) { const el = getEl("v9AboutStatus") || getEl("v9AboutRefreshStatus"); if (el) el.textContent = String(msg || ""); }

  async function refreshReleaseMetadata(forceRefresh = false) {
    const st = getState(), isForce = Boolean(forceRefresh);
    if (st.demoMode) { if (isForce) { setStatusMsg("Demo mode: showing local release snapshot."); render(resolveReleaseInfo()); V9.showToast?.("Demo mode: showing local release snapshot"); } return null; }
    if (typeof V9.apiFetch !== "function") return null;
    if (isForce ? refreshing : (refreshing || bgRefreshPromise)) return isForce ? null : bgRefreshPromise;
    const seq = ++metaSeq, btn = isForce ? getEl("v9AboutRefreshBtn") : null;
    if (isForce) { refreshing = true; if (btn) { btn.disabled = true; btn.setAttribute?.("aria-busy", "true"); btn.textContent = "Checking..."; } }
    const run = (async () => {
      try {
        const res = isForce
          ? await V9.apiFetch("/web/api/release/metadata", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ force_refresh: true }) })
          : await V9.apiFetch("/web/api/release/metadata");
        if (!isForce && seq !== metaSeq) return null;
        if (res && (res.locked || res.error)) { if (isForce) setStatusMsg(res.locked ? "Session locked -- unlock to check GitHub for updates." : String(res.error)); return null; }
        if (!res || typeof res !== "object") { if (!isForce) return null; const fb = applyReleaseState(buildFallbackRelease(), false); render(fb); setStatusMsg("Checked GitHub Releases."); V9.showToast?.("Release metadata refreshed"); return fb; }
        const next = applyReleaseState(res, false);
        if (isForce) { render(next); setStatusMsg(next && next.update_available && !next.opt_out ? "New release available on GitHub." : "Checked GitHub Releases."); V9.showToast?.("Release metadata refreshed"); }
        return next;
      } catch (err) { if (isForce) setStatusMsg((err && err.message) || "Unable to refresh release metadata."); return null; }
      finally {
        if (isForce) { refreshing = false; if (btn) { btn.disabled = false; btn.setAttribute?.("aria-busy", "false"); btn.textContent = "Check for Updates"; } }
        else bgRefreshPromise = null;
      }
    })();
    if (!isForce) bgRefreshPromise = run;
    return run;
  }

  function handleRefresh() { return refreshReleaseMetadata(true); }

  async function handleCopyCmd() {
    const btn = getEl("v9AboutCopyCmdBtn");
    let copied = false;
    try { if (typeof navigator !== "undefined" && navigator.clipboard?.writeText) { await navigator.clipboard.writeText(UPGRADE_CMD); copied = true; } } catch (_) {}
    if (!copied && typeof document !== "undefined" && document.body && typeof document.execCommand === "function") {
      const ta = makeEl("textarea"); ta.value = UPGRADE_CMD; ta.setAttribute("readonly", ""); ta.style.position = "fixed"; ta.style.opacity = "0";
      document.body.appendChild(ta); ta.select?.(); try { copied = Boolean(document.execCommand("copy")); } catch (_) {} document.body.removeChild(ta);
    }
    if (btn) {
      if (!btn.dataset.origLabel) btn.dataset.origLabel = btn.textContent || "Copy";
      btn.textContent = "Copied"; if (copyTimer) clearTimeout(copyTimer);
      copyTimer = setTimeout(() => { btn.textContent = btn.dataset.origLabel || "Copy"; }, 1800);
    }
    V9.showToast?.("Copied container upgrade command");
  }

  let wantRestoreFocus = true;

  function resolveDrawerTarget(tab) {
    const raw = String(tab || "").trim().toLowerCase(), d = getDrawer(), has = (p) => Boolean(d?.querySelector?.(`[data-drawer-panel="${p}"]`));
    if (["support", "glossary", "issue"].includes(raw)) return (has("support") || !has("about")) ? (raw === "issue" && has("issue") && !has("support") ? "issue" : "support") : "about";
    return (!raw || ["about", "updates", "health", "release", "changelog"].includes(raw)) ? ((has("updates") || !has("about")) ? "updates" : "about") : raw;
  }

  function setAboutSubtab(tab) {
    const next = String(tab || "").trim().toLowerCase(), host = getAboutHost();
    if (!next) return "";
    if (typeof V9.ProfileDrawer?.setAboutSubtab === "function") V9.ProfileDrawer.setAboutSubtab(next);
    if (!openingDrawer && typeof V9.ProfileDrawer?.openSection === "function" && ["about", "updates", "health", "release", "changelog", "support", "glossary", "issue"].includes(next)) {
      openingDrawer = true; try { V9.ProfileDrawer.openSection(resolveDrawerTarget(next)); } finally { openingDrawer = false; }
    }
    if (!host) return next;
    qsa(host, "[data-v9-about-tab], [data-about-tab], [data-subtab]").forEach((btn) => {
      const key = String(btn.getAttribute?.("data-v9-about-tab") || btn.getAttribute?.("data-about-tab") || btn.getAttribute?.("data-subtab") || "").toLowerCase(), sel = key === next;
      btn.setAttribute?.("aria-selected", String(sel)); btn.setAttribute?.("tabindex", sel ? "0" : "-1"); btn.classList?.toggle?.("active", sel);
      const ctrl = btn.getAttribute?.("aria-controls"), panel = ctrl ? getEl(ctrl) : null;
      if (panel) panel.hidden = !sel;
    });
    qsa(host, "[data-v9-about-panel], [data-about-panel]").forEach((p) => { p.hidden = String(p.getAttribute?.("data-v9-about-panel") || p.getAttribute?.("data-about-panel") || "").toLowerCase() !== next; });
    return next;
  }

  const parseOpenArgs = (a1, a2) => typeof a1 === "string" ? { tab: a1, trigger: a2 || null } : (a1 && typeof a1 === "object" && typeof a1.focus !== "function" ? { tab: typeof a1.tab === "string" ? a1.tab : "", trigger: a1.triggerEl || a2 || null } : { tab: "", trigger: a1 || a2 || null });

  function closeDialog(restoreFocus) {
    if (typeof V9.ProfileDrawer?.close === "function" && (getDrawer() || !getEl("v9AboutDialog"))) { V9.ProfileDrawer.close(restoreFocus); return; }
    const dlg = getDrawer() || getEl("v9AboutDialog"); if (!dlg) return;
    wantRestoreFocus = restoreFocus !== false;
    if (dlg.open && typeof dlg.close === "function") dlg.close();
    else { dlg.open = false; dlg.removeAttribute?.("open"); if (wantRestoreFocus && triggerRef?.focus) triggerRef.focus(); }
  }

  function openDialog(tabOrTrigger, maybeTrigger) {
    const { tab, trigger } = parseOpenArgs(tabOrTrigger, maybeTrigger), drawer = getDrawer(), legacyDlg = getEl("v9AboutDialog"), host = getAboutHost();
    if (!drawer && !legacyDlg && typeof V9.ProfileDrawer?.openSection !== "function") return;
    bindEvents(); wantRestoreFocus = true;
    triggerRef = (trigger && typeof trigger.focus === "function" ? trigger : null) || getEl("v9ProfileBtn") || getEl("v9AboutBtn") || null;
    const sec = resolveDrawerTarget(tab || "updates");
    render(resolveReleaseInfo());
    if ((drawer || !legacyDlg) && typeof V9.ProfileDrawer?.openSection === "function") {
      if (!openingDrawer) { openingDrawer = true; try { if (tab) setAboutSubtab(tab); V9.ProfileDrawer.openSection(sec, { tab: sec, triggerEl: triggerRef }); } finally { openingDrawer = false; } }
    } else {
      if (tab) setAboutSubtab(tab);
      const dlg = drawer || legacyDlg;
      if (drawer) qsa(drawer, "[data-drawer-panel]").forEach((p) => { p.hidden = p.getAttribute?.("data-drawer-panel") !== sec; });
      if (dlg && !dlg.open) { if (typeof dlg.showModal === "function") dlg.showModal(); else { dlg.open = true; dlg.setAttribute?.("open", ""); } }
      qsa(host || dlg, 'button:not([disabled]), a[href], [tabindex]:not([tabindex="-1"])')[0]?.focus?.();
    }
    const st = getState();
    if (!st.demoMode && (!st.releaseInfo || !st.releaseInfo.release_notes || st.releaseInfo.notes_truncated || st.releaseInfo._fromBootSummary)) refreshReleaseMetadata(false);
  }

  function bindOnce(el, evt, handler) { if (!el || typeof el !== "object" || boundEls.has(el)) return; boundEls.add(el); el.addEventListener?.(evt, handler); }

  function bindLegacyDialogChrome(dlg) {
    if (!dlg || boundEls.has(dlg)) return;
    boundEls.add(dlg);
    dlg.addEventListener?.("cancel", (ev) => { ev.preventDefault?.(); closeDialog(true); });
    dlg.addEventListener?.("close", () => { if (wantRestoreFocus && triggerRef?.focus) triggerRef.focus(); wantRestoreFocus = true; });
    dlg.addEventListener?.("click", (ev) => { if (ev.target !== dlg || typeof dlg.getBoundingClientRect !== "function") return; const r = dlg.getBoundingClientRect(); if (ev.clientX < r.left || ev.clientX > r.right || ev.clientY < r.top || ev.clientY > r.bottom) closeDialog(true); });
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

  function bindEvents() {
    const openBtn = getEl("v9AboutBtn");
    if (openBtn) bindOnce(openBtn, "click", () => openDialog(openBtn));
    const drawer = getDrawer(), legacyDlg = getEl("v9AboutDialog"), host = getAboutHost();
    if (!host && !legacyDlg) return;
    bindOnce(getEl("v9AboutRefreshBtn"), "click", handleRefresh);
    bindOnce(getEl("v9AboutCopyCmdBtn"), "click", handleCopyCmd);
    qsa(host, "[data-v9-about-tab], [data-about-tab], [data-subtab]").forEach((b) => bindOnce(b, "click", () => setAboutSubtab(b.getAttribute?.("data-v9-about-tab") || b.getAttribute?.("data-about-tab") || b.getAttribute?.("data-subtab") || "")));
    if (drawer) { qsa(drawer, "[data-v9-close-about]").forEach((b) => bindOnce(b, "click", () => closeDialog(true))); return; }
    if (!legacyDlg) return;
    [getEl("v9AboutCloseBtn"), ...qsa(legacyDlg, "[data-v9-close-about], [data-close-dialog]")].forEach((b) => bindOnce(b, "click", () => closeDialog(true)));
    bindLegacyDialogChrome(legacyDlg);
  }

  V9.AboutModal = { openDialog, open: openDialog, closeDialog, close: closeDialog, bindEvents, syncUpdateDot, render, renderHealth, resolveReleaseInfo, setActiveSubtab: setAboutSubtab, refreshReleaseMetadata };
})();
