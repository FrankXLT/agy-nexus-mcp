/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus Public Docs — Grouped Accordion TOC, Single-Chapter Reader, Scroll-Spy & 28-Tool Filter */
(() => {
  const SVG_NS = "http://www.w3.org/2000/svg";
  const TOOL_GROUPS = [
    ["all", "All", []],
    ["Session & Access", "Session & Access", ["session", "session-access", "session_access", "session & access"]],
    ["Workspace & Media", "Workspace & Media", ["workspace", "workspace-media", "workspace_media", "workspace & media"]],
    ["Handoffs & Notes", "Handoffs & Notes", ["handoffs", "handoffs-notes", "handoffs_notes", "handoffs & notes", "notes"]],
    ["Telemetry & Cloud", "Telemetry & Cloud", ["telemetry", "telemetry-cloud", "telemetry_cloud", "telemetry & cloud", "cloud"]],
    ["Praxis Code Index", "Praxis Code Index", ["praxis", "praxis-code-index", "praxis_code_index", "praxis code index", "index"]],
  ];
  const BAD_TAGS = "script, iframe, object, embed, style, link, foreignObject, animate, animateTransform, animateMotion, set, use, base, meta, form";
  const URL_ATTRS = new Set(["href", "xlink:href", "src", "srcset", "ping", "formaction", "action", "data", "poster"]);
  const byId = (id) => document.getElementById(id);
  const reducedMotion = () => typeof window.matchMedia === "function" && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const desktopMql = typeof window.matchMedia === "function" ? window.matchMedia("(min-width: 960px)") : null;
  const copyTimers = new WeakMap();
  let lastCopyMsg = "", codeSeq = 0;

  function mk(tag, cls, text, attrs) {
    const n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text !== undefined && text !== null) n.textContent = String(text);
    if (attrs) for (const [k, v] of Object.entries(attrs)) if (v !== undefined && v !== null) n.setAttribute(k, String(v));
    return n;
  }

  function svgIcon(cls, shapes) {
    const svg = document.createElementNS(SVG_NS, "svg");
    for (const [k, v] of [["class", cls], ["viewBox", "0 0 24 24"], ["width", "16"], ["height", "16"], ["fill", "none"], ["stroke", "currentColor"], ["stroke-width", "2"], ["stroke-linecap", "round"], ["stroke-linejoin", "round"], ["aria-hidden", "true"]]) svg.setAttribute(k, v);
    for (const [tag, sAttrs] of shapes) { const s = document.createElementNS(SVG_NS, tag); for (const [k, v] of Object.entries(sAttrs)) s.setAttribute(k, v); svg.appendChild(s); }
    return svg;
  }

  function isEditableElement(el) {
    if (!el || el === document.body || el === document.documentElement) return false;
    if (el.isContentEditable || el.getAttribute?.("contenteditable") === "true" || el.getAttribute?.("contenteditable") === "") return true;
    return /^(INPUT|TEXTAREA|SELECT)$/i.test(String(el.tagName || ""));
  }

  function sanitizeFragment(htmlStr) {
    const raw = String(htmlStr || "");
    let frag;
    if (typeof DOMParser === "function") {
      const doc = new DOMParser().parseFromString(raw, "text/html");
      frag = document.createDocumentFragment();
      if (doc?.body) for (const c of Array.from(doc.body.childNodes || doc.body.children || [])) frag.appendChild(typeof document.adoptNode === "function" ? document.adoptNode(c) : c);
    } else {
      const tpl = document.createElement("template");
      tpl.innerHTML = raw;
      frag = tpl.content;
    }
    const isUnsafe = (v) => /^(?:javascript|vbscript|data):/i.test(String(v || "").replace(/[\u0000-\u0020\u007f]+/g, ""));
    for (const bad of Array.from(frag.querySelectorAll(BAD_TAGS))) bad.remove();
    const walk = (root) => {
      for (const el of Array.from(root.children || [])) {
        for (const attr of Array.from(el.attributes)) {
          const name = attr.name.toLowerCase();
          const badUrl = URL_ATTRS.has(name) && (name === "srcset" ? attr.value.split(",").some(isUnsafe) : name === "ping" ? attr.value.trim().split(/\s+/).some(isUnsafe) : isUnsafe(attr.value));
          if (name.startsWith("on") || name === "srcdoc" || name === "style" || badUrl) el.removeAttribute(attr.name);
        }
        walk(el);
      }
    };
    walk(frag);
    return frag;
  }

  function reportCopy(btn, ok) {
    const tip = btn.nextElementSibling?.getAttribute?.("role") === "status" ? btn.nextElementSibling : btn.parentElement?.querySelector('[role="status"]');
    clearTimeout(copyTimers.get(btn));
    btn.removeAttribute("data-copied"); btn.removeAttribute("data-failed");
    let msg = ok ? "Copied" : "Copy failed";
    if (msg === lastCopyMsg) msg += "\u00A0";
    lastCopyMsg = msg;
    if (tip) tip.textContent = "";
    void btn.offsetWidth;
    btn.setAttribute(ok ? "data-copied" : "data-failed", "true");
    requestAnimationFrame(() => { if (tip) tip.textContent = msg; });
    copyTimers.set(btn, setTimeout(() => { btn.removeAttribute("data-copied"); btn.removeAttribute("data-failed"); if (tip) tip.textContent = ""; }, 2000));
  }

  async function runCopy(btn, targetEl) {
    const target = targetEl || byId(btn?.getAttribute("commandfor") || "");
    const text = String(target ? (target.matches?.("input, textarea") ? target.value : (target.innerText || target.textContent || "")) : "").trim();
    if (!btn || !text) { if (btn) reportCopy(btn, false); return; }
    try { if (!navigator.clipboard?.writeText) throw new Error("Clipboard unavailable"); await navigator.clipboard.writeText(text); reportCopy(btn, true); }
    catch (_err) { reportCopy(btn, false); }
  }

  function bindCopyHandler() {
    if (window.AgySiteShell || document.documentElement.dataset.agyDocsCopyBound === "1") return;
    document.documentElement.dataset.agyDocsCopyBound = "1";
    document.addEventListener("command", (ev) => { if (ev.command === "--copy") runCopy(ev.source, ev.target); }, true);
    if (!("CommandEvent" in window)) {
      document.addEventListener("click", (ev) => {
        if (ev.defaultPrevented) return;
        const btn = (ev.target instanceof Element ? ev.target : ev.target?.parentElement)?.closest('button[command="--copy"]');
        if (btn) runCopy(btn, byId(btn.getAttribute("commandfor") || ""));
      });
    }
  }

  function enhanceChapterDom(root) {
    const wrapCodePunctuation = (el) => {
      if (typeof document.createElement !== "function" || typeof document.createTextNode !== "function" || String(el?.textContent || "").length <= 16) return;
      const walk = (node) => {
        for (const child of Array.from(node.childNodes || [])) {
          if (child.nodeType === 1 && child.tagName !== "WBR") { walk(child); continue; }
          if (child.nodeType !== 3) continue;
          const parts = String(child.nodeValue ?? child.textContent ?? "").split(/([/_.-])/);
          if (parts.length <= 1) continue;
          const frag = typeof document.createDocumentFragment === "function" ? document.createDocumentFragment() : mk("span");
          parts.forEach((p, i) => { if (!p) return; frag.appendChild(document.createTextNode(p)); if (i % 2 === 1 && parts.slice(i + 1).some(Boolean)) frag.appendChild(document.createElement("wbr")); });
          node.replaceChild?.(frag, child);
        }
      };
      walk(el);
    };
    for (const table of Array.from(root.querySelectorAll("table"))) {
      if (table.closest(".doc-table-wrap, .va-table-wrap")) continue;
      const wrap = mk("div", "doc-table-wrap", null, { tabindex: "0", role: "region", "aria-label": "Reference table" });
      table.parentNode.insertBefore(wrap, table); wrap.appendChild(table);
    }
    for (const code of Array.from(root.querySelectorAll(".doc-table-wrap td code"))) wrapCodePunctuation(code);
    for (const pre of Array.from(root.querySelectorAll("pre"))) {
      pre.classList.add("doc-pre");
      if (!pre.hasAttribute("tabindex")) pre.setAttribute("tabindex", "0");
      if (!pre.id) { codeSeq += 1; pre.id = `docs-code-${codeSeq}`; }
      let box = pre.closest(".copy-box");
      if (!box) { box = mk("div", "copy-box"); pre.parentNode.insertBefore(box, pre); box.appendChild(pre); }
      if (box.querySelector(".copy-btn")) continue;
      const btn = mk("button", "copy-btn", null, { type: "button", command: "--copy", commandfor: pre.id, "aria-label": "Copy code block" });
      btn.append(svgIcon("icon-copy", [["path", { d: "M11 9h9a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2h-9a2 2 0 0 1-2-2v-9a2 2 0 0 1 2-2Z" }], ["path", { d: "M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1" }]]), svgIcon("icon-check", [["polyline", { points: "20 6 9 17 4 12" }]]));
      const ctrl = mk("div", "copy-control");
      ctrl.append(btn, mk("span", "copy-tip", "", { role: "status", "aria-live": "polite" }));
      box.appendChild(ctrl);
    }
  }

  function resolveToolGroupKey(rawGroup) {
    const low = String(rawGroup || "").trim().toLowerCase();
    for (const [key, , aliases] of TOOL_GROUPS) if (key !== "all" && (key.toLowerCase() === low || aliases.includes(low))) return key;
    return String(rawGroup || "").trim();
  }

  function initToolsFilterBar(root) {
    const bar = root.querySelector("#docsToolFilterBar"), grid = root.querySelector("#docsToolGrid");
    if (!bar || !grid) return;
    const cards = Array.from(grid.querySelectorAll(".doc-tool-card[data-tool-group]")), counts = { all: cards.length }, map = new Map();
    for (const [key] of TOOL_GROUPS) if (key !== "all") counts[key] = 0;
    for (const card of cards) { const k = resolveToolGroupKey(card.getAttribute("data-tool-group")); map.set(card, k); if (Object.hasOwn(counts, k)) counts[k] += 1; }
    let status = root.querySelector("#docsToolFilterStatus");
    if (!status) { status = mk("div", "docs-tool-filter-status", "", { id: "docsToolFilterStatus" }); bar.insertAdjacentElement("afterend", status); }
    status.setAttribute("role", "status"); status.setAttribute("aria-live", "polite");
    bar.className = "doc-tool-filter-bar"; bar.setAttribute("role", "group"); bar.setAttribute("aria-label", `Filter ${cards.length} MCP tools by category`);
    const chips = TOOL_GROUPS.map(([key, label]) => mk("button", `doc-tool-chip${key === "all" ? " is-active" : ""}`, `${label} (${counts[key] || 0})`, { type: "button", "data-tool-filter": key, "aria-pressed": key === "all" ? "true" : "false" }));
    bar.replaceChildren(...chips);
    const apply = (groupKey) => {
      const key = groupKey || "all", entry = TOOL_GROUPS.find(([k]) => k === key);
      let shown = 0;
      for (const card of cards) { const ok = key === "all" || map.get(card) === key; card.hidden = !ok; if (ok) shown += 1; }
      for (const chip of chips) { const act = chip.getAttribute("data-tool-filter") === key; chip.classList.toggle("is-active", act); chip.setAttribute("aria-pressed", String(act)); }
      status.textContent = key === "all" ? `Showing ${shown} of ${cards.length} tools` : `Showing ${shown} of ${cards.length} tools · ${entry ? entry[1] : key}`;
    };
    chips.forEach((chip) => chip.addEventListener("click", () => apply(chip.getAttribute("data-tool-filter") || "all")));
    apply("all");
  }

  function prepareChapters(data) {
    return (Array.isArray(data?.chapters) ? data.chapters : []).map((ch, idx) => {
      const rawId = String(ch.id || `doc-${String(ch.slug || idx + 1).replace(/^doc-/, "")}`).trim();
      const id = rawId.startsWith("doc-") ? rawId : `doc-${rawId}`;
      const numPadded = ch.num != null && String(ch.num).trim() !== "" ? String(ch.num).trim().padStart(2, "0") : String(idx + 1).padStart(2, "0");
      const group = String(ch.group || "Documentation").trim(), title = String(ch.title || id).trim(), shortTitle = String(ch.shortTitle || title).trim();
      const kicker = String(ch.kicker || `${numPadded} · ${group}`).trim(), summary = String(ch.summary || "").trim();
      const frag = sanitizeFragment(ch.html || ""), allIds = new Set([id]);
      for (const node of Array.from(frag.querySelectorAll("[id]"))) if (node.id) allIds.add(String(node.id).trim());
      let subs = Array.isArray(ch.subsections) ? ch.subsections.map((s) => ({ id: String(s?.id || "").trim(), title: String(s?.title || "").trim() })).filter((s) => s.id && s.title) : [];
      if (!subs.length) subs = Array.from(frag.querySelectorAll("h2[id]")).map((h) => ({ id: String(h.id || "").trim(), title: String(h.textContent || "").trim() })).filter((s) => s.id && s.title);
      subs.forEach((s) => allIds.add(s.id));
      const kw = Array.isArray(ch.keywords) ? ch.keywords.join(" ") : String(ch.keywords || "");
      const subText = subs.map((s) => `${s.id} ${s.title}`).join(" "), searchText = String(ch.searchText || ch.plainText || "").trim();
      return { id, numPadded, group, title, shortTitle, kicker, summary, source: String(ch.source || "").trim(), html: String(ch.html || ""), subsections: subs, allIds, haystack: `${numPadded} ${title} ${shortTitle} ${kicker} ${group} ${summary} ${kw} ${subText} ${searchText}`.toLowerCase() };
    });
  }

  function resolveHashTarget(chapters, aliases, rawHash) {
    let clean = String(rawHash || "").replace(/^#/, "").trim();
    try { clean = decodeURIComponent(clean); } catch (_err) {}
    if (!clean || !chapters.length) return null;
    const direct = chapters.find((ch) => ch.id === clean);
    if (direct) return { chapter: direct, targetId: direct.id, isRoot: true };
    const aliasTarget = aliases[clean] || aliases[`doc-${clean}`];
    if (aliasTarget) { const aliased = chapters.find((ch) => ch.id === aliasTarget); if (aliased) return { chapter: aliased, targetId: aliased.id, isRoot: true }; }
    for (const ch of chapters) if (ch.subsections.some((s) => s.id === clean)) return { chapter: ch, targetId: clean, isRoot: false };
    for (const ch of chapters) if (ch.allIds.has(clean)) return { chapter: ch, targetId: clean, isRoot: false };
    const prefixed = chapters.find((ch) => ch.id === `doc-${clean}`);
    return prefixed ? { chapter: prefixed, targetId: prefixed.id, isRoot: true } : null;
  }

  function resolveSectionHeading(h2List, targetId, chapterId, rootEl) {
    if (!targetId || targetId === chapterId || !h2List.length) return null;
    const direct = h2List.find((h) => h.id === targetId);
    if (direct) return direct;
    const targetEl = byId(targetId);
    if (!targetEl) return null;
    if (typeof h2List[0].el?.compareDocumentPosition === "function") {
      for (let i = h2List.length - 1; i >= 0; i -= 1) if (h2List[i].el.compareDocumentPosition(targetEl) & 4) return h2List[i];
      return null;
    }
    let cur = null;
    for (const node of Array.from(rootEl?.querySelectorAll?.("[id]") || [])) { if (node === targetEl || node.id === targetId) return cur; const hit = h2List.find((h) => h.el === node || h.id === node.id); if (hit) cur = hit; }
    return null;
  }

  function buildTocContainer(listEl, chapters, groupsOrder) {
    if (!listEl) return [];
    const grouped = new Map();
    for (const g of groupsOrder) grouped.set(g, []);
    for (const ch of chapters) { if (!grouped.has(ch.group)) grouped.set(ch.group, []); grouped.get(ch.group).push(ch); }
    const frag = document.createDocumentFragment(), refs = [];
    for (const [groupName, items] of grouped.entries()) {
      if (!items.length) continue;
      const grpEl = mk("li", "docs-toc-group", null, { "data-group": groupName }), grpList = mk("ul", "docs-toc-group-list"), chRefs = [];
      grpEl.appendChild(mk("div", "docs-toc-group-label", groupName));
      for (const ch of items) {
        const itemLi = mk("li", "docs-toc-item", null, { "data-chapter-id": ch.id });
        const link = mk("a", "docs-rail-link", null, { href: `#${ch.id}`, "data-chapter-id": ch.id, "data-doc-jump": ch.id, "aria-expanded": "false" });
        link.append(mk("span", "docs-toc-num", ch.numPadded), mk("span", "docs-toc-label", ch.shortTitle));
        const subsWrap = mk("ul", "docs-rail-subs", null, { "data-subs-for": ch.id, hidden: "" });
        const subLinks = ch.subsections.map((sub) => {
          const subLi = mk("li", "docs-rail-sub-item"), a = mk("a", "docs-rail-link docs-rail-sub", sub.title, { href: `#${sub.id}`, "data-chapter-id": ch.id, "data-sub-id": sub.id, "data-doc-jump": sub.id });
          subLi.appendChild(a); subsWrap.appendChild(subLi);
          return { id: sub.id, titleLow: sub.title.toLowerCase(), subLi, el: a };
        });
        itemLi.append(link, subsWrap); grpList.appendChild(itemLi); chRefs.push({ ch, itemLi, link, subsWrap, subLinks });
      }
      grpEl.appendChild(grpList); frag.appendChild(grpEl); refs.push({ grpEl, chRefs });
    }
    listEl.replaceChildren(frag);
    return refs;
  }

  function syncTocTrees(railTrees, state) {
    const visibleIds = new Set(state.visible.map((c) => c.id)), hasTerms = state.terms.length > 0;
    for (const { grpEl, chRefs } of railTrees) {
      let grpVisible = false;
      for (const { ch, itemLi, link, subsWrap, subLinks } of chRefs) {
        const chMatch = visibleIds.has(ch.id), isActive = chMatch && ch.id === state.activeId;
        itemLi.hidden = !chMatch; if (chMatch) grpVisible = true;
        let matchingSubs = 0;
        for (const sub of subLinks) {
          const subHit = hasTerms && state.terms.every((t) => sub.titleLow.includes(t) || sub.id.toLowerCase().includes(t));
          if (subHit) matchingSubs += 1;
          sub.el.classList.toggle("is-search-match", Boolean(chMatch && subHit));
          const subAct = isActive && sub.id === state.activeSubId;
          sub.el.classList.toggle("is-active", subAct);
          if (subAct) sub.el.setAttribute("aria-current", "location"); else sub.el.removeAttribute("aria-current");
        }
        const expandSubs = Boolean(chMatch && subLinks.length && (isActive || (hasTerms && matchingSubs > 0)));
        for (const sub of subLinks) {
          const subVis = expandSubs && (!hasTerms || (isActive && matchingSubs === 0) || sub.el.classList.contains("is-search-match") || (isActive && sub.id === state.activeSubId));
          sub.subLi.hidden = !subVis; sub.el.hidden = !subVis;
        }
        subsWrap.hidden = !expandSubs; link.classList.toggle("is-active", isActive); link.setAttribute("aria-expanded", String(expandSubs));
        if (isActive) link.setAttribute("aria-current", "page"); else link.removeAttribute("aria-current");
      }
      grpEl.hidden = !grpVisible;
    }
  }

  function renderPagerDom(pagerEl, visible, activeCh) {
    if (!pagerEl) return;
    if (!visible.length || !activeCh) { pagerEl.hidden = true; pagerEl.replaceChildren(); return; }
    const idx = visible.findIndex((c) => c.id === activeCh.id);
    const prev = idx > 0 ? visible[idx - 1] : null, next = idx >= 0 && idx < visible.length - 1 ? visible[idx + 1] : null;
    const makeCard = (dir, label, ch) => {
      const card = mk(ch ? "a" : "span", "docs-pager-link", null, { "data-dir": dir, ...(ch ? { href: `#${ch.id}`, "data-chapter-id": ch.id, "data-doc-jump": ch.id } : { "aria-disabled": "true" }) });
      card.append(mk("span", "docs-pager-label", label), mk("span", "docs-pager-title", ch ? `${ch.numPadded} · ${ch.title}` : (dir === "prev" ? "Start of guide" : "End of guide")), mk("span", "docs-pager-kicker", ch ? ch.group : ""));
      return card;
    };
    pagerEl.hidden = false; pagerEl.replaceChildren(makeCard("prev", "Previous", prev), makeCard("next", "Next", next));
  }

  function syncBreadcrumb(dom, activeCh, sub) {
    const curEl = dom.currentChapterTitle, crumbEl = dom.sectionCrumbEl, secEl = dom.currentSectionTitle;
    const clearLink = (el, txt = "") => { if (el) { el.textContent = txt; el.removeAttribute("href"); el.removeAttribute("aria-current"); } };
    if (!activeCh) { clearLink(curEl, "No matching chapters"); if (crumbEl) crumbEl.hidden = true; clearLink(secEl); return; }
    if (curEl) {
      curEl.textContent = `${activeCh.numPadded} · ${activeCh.shortTitle}`;
      curEl.setAttribute("href", `#${activeCh.id}`);
      if (sub) curEl.removeAttribute("aria-current"); else curEl.setAttribute("aria-current", "page");
    }
    if (crumbEl) crumbEl.hidden = !sub;
    if (sub && secEl) { secEl.textContent = sub.title; secEl.setAttribute("href", `#${sub.id}`); secEl.setAttribute("aria-current", "location"); }
    else clearLink(secEl);
  }

  function renderChapterDom(dom, ch, state) {
    if (!ch) { dom.articleHost.hidden = true; dom.articleHost.replaceChildren(); renderPagerDom(dom.pagerEl, [], null); syncBreadcrumb(dom, null, null); return []; }
    dom.articleHost.hidden = false;
    const article = mk("article", "doc-chapter-article docs-chapter", null, { id: ch.id, "data-chapter-id": ch.id, tabindex: "-1" });
    if (state.terms.length) article.setAttribute("data-search-match", "true");
    const header = mk("header", "docs-chapter-header");
    if (ch.kicker) header.appendChild(mk("span", "docs-chapter-kicker", ch.kicker));
    header.appendChild(mk("h1", "docs-chapter-title", ch.title));
    if (ch.summary) header.appendChild(mk("p", "docs-chapter-summary", ch.summary));
    const prose = mk("div", "docs-prose"), frag = sanitizeFragment(ch.html), firstEl = frag.firstElementChild;
    if (firstEl && firstEl.tagName === "H1" && firstEl.textContent.trim().toLowerCase() === ch.title.toLowerCase()) firstEl.remove();
    prose.appendChild(frag); enhanceChapterDom(prose); article.append(header, prose);
    dom.articleHost.replaceChildren(article); initToolsFilterBar(article); renderPagerDom(dom.pagerEl, state.visible, ch);
    return Array.from(prose.querySelectorAll("h2[id]")).map((el) => ({ id: String(el.id || "").trim(), title: String(el.textContent || "").trim(), el })).filter((h) => h.id && h.title);
  }

  function findActiveH2(h2List) {
    if (!h2List.length || typeof h2List[0].el?.getBoundingClientRect !== "function") return null;
    const tb = byId("oawTopbar")?.getBoundingClientRect?.(), sb = byId("docsMobileSubbar")?.getBoundingClientRect?.();
    const threshold = Math.max(92, Math.round(Math.max(tb?.bottom || 0, sb?.bottom || 0) + 20));
    let hit = null;
    for (const h of h2List) if (h.el.getBoundingClientRect().top <= threshold) hit = h;
    const scrollY = typeof window.scrollY === "number" ? window.scrollY : 0, docH = document.documentElement?.scrollHeight || 0;
    if (!hit && scrollY > 40 && docH > 0 && window.innerHeight + scrollY >= docH - 4) hit = h2List[h2List.length - 1];
    return hit;
  }

  function bindModalSheet(dom) {
    const { tocDialog, tocToggle } = dom;
    if (!tocDialog) return () => {};
    tocDialog.setAttribute("closedby", "any");
    const isOpen = () => Boolean(tocDialog.open || tocDialog.hasAttribute("open")), syncExp = (open) => tocToggle?.setAttribute("aria-expanded", String(Boolean(open)));
    const openDialog = () => {
      if (isOpen()) return;
      if (typeof tocDialog.showModal === "function") { try { tocDialog.showModal(); } catch (_e) { tocDialog.setAttribute("open", ""); } } else tocDialog.setAttribute("open", "");
      syncExp(true);
      requestAnimationFrame(() => dom.modalList?.querySelector('[aria-current="page"]')?.scrollIntoView?.({ block: "nearest" }));
    };
    const closeDialog = (restoreFocus = false) => {
      if (isOpen()) { if (typeof tocDialog.close === "function") { try { tocDialog.close(); } catch (_e) { tocDialog.removeAttribute("open"); } } if (isOpen()) tocDialog.removeAttribute("open"); }
      syncExp(false);
      if (restoreFocus) tocToggle?.focus?.();
    };
    tocToggle?.addEventListener("click", () => (isOpen() ? closeDialog(false) : openDialog()));
    tocDialog.addEventListener("close", () => { if ("returnValue" in tocDialog) tocDialog.returnValue = ""; syncExp(false); });
    tocDialog.addEventListener("click", (ev) => { if ((ev.target instanceof Element ? ev.target : ev.target?.parentElement)?.closest("[data-close-dialog], #docsTocCloseBtn")) closeDialog(true); });
    if (typeof HTMLDialogElement === "undefined" || !("closedBy" in HTMLDialogElement.prototype)) {
      const out = (ev) => { const r = tocDialog.getBoundingClientRect(); return ev.clientX < r.left || ev.clientX > r.right || ev.clientY < r.top || ev.clientY > r.bottom; };
      let pressedOut = false;
      tocDialog.addEventListener("pointerdown", (ev) => { pressedOut = out(ev); });
      tocDialog.addEventListener("pointerup", (ev) => { if (pressedOut && out(ev)) closeDialog(true); pressedOut = false; });
      tocDialog.addEventListener("pointercancel", () => { pressedOut = false; });
    }
    desktopMql?.addEventListener?.("change", (ev) => { if (ev?.matches ?? desktopMql.matches) closeDialog(false); });
    syncExp(isOpen());
    return closeDialog;
  }

  function applyScrollAndFocus(dom, state, ch, targetId, opts) {
    if (opts.scroll === false) return;
    const behavior = opts.instant || reducedMotion() ? "auto" : "smooth";
    if (targetId && targetId !== ch.id) {
      const el = byId(targetId) || dom.articleHost.querySelector(`[id="${typeof CSS !== "undefined" && CSS.escape ? CSS.escape(targetId) : targetId}"]`);
      if (el) {
        state.scrollLockUntil = Date.now() + 650; el.scrollIntoView?.({ behavior, block: "start" });
        if (!opts.preserveFocus && typeof el.focus === "function") { if (!el.hasAttribute("tabindex")) el.setAttribute("tabindex", "-1"); el.focus({ preventScroll: true }); }
        return;
      }
    }
    if (!targetId || targetId === ch.id || opts.scrollTop) {
      state.scrollLockUntil = Date.now() + 500; window.scrollTo?.({ top: 0, behavior: "auto" });
      if (!opts.preserveFocus) dom.articleHost.firstElementChild?.focus?.({ preventScroll: true });
    }
  }

  function createReader(dom, chapters, groupsOrder, aliases) {
    const state = { visible: chapters.slice(), activeId: chapters[0]?.id || "", activeSubId: "", activeSectionTitle: "", terms: [], h2List: [], scrollLockUntil: 0 };
    const railTrees = [...buildTocContainer(dom.tocList, chapters, groupsOrder), ...buildTocContainer(dom.modalList, chapters, groupsOrder)];
    const syncSectionUi = (sub) => {
      state.activeSubId = sub ? sub.id : ""; state.activeSectionTitle = sub ? sub.title : "";
      const activeCh = state.visible.length ? (chapters.find((c) => c.id === state.activeId) || null) : null;
      syncBreadcrumb(dom, activeCh, sub); syncTocTrees(railTrees, state);
    };
    const selectChapter = (chapterId, targetId = null, opts = {}) => {
      const ch = chapters.find((c) => c.id === chapterId) || state.visible[0] || chapters[0];
      if (!ch) return false;
      const renderedId = dom.articleHost.firstElementChild?.getAttribute("data-chapter-id") || dom.articleHost.firstElementChild?.id || "";
      const changed = state.activeId !== ch.id || dom.articleHost.hidden || renderedId !== ch.id;
      state.activeId = ch.id;
      if (changed) state.h2List = renderChapterDom(dom, ch, state);
      else { renderPagerDom(dom.pagerEl, state.visible, ch); const art = dom.articleHost.firstElementChild; if (art) { if (state.terms.length) art.setAttribute("data-search-match", "true"); else art.removeAttribute("data-search-match"); } }
      syncSectionUi(resolveSectionHeading(state.h2List, targetId, ch.id, dom.articleHost));
      dom.closeTocDialog?.(false);
      const hashTarget = `#${targetId || ch.id}`;
      if (opts.updateHash && window.location.hash !== hashTarget) history.replaceState?.(null, "", hashTarget);
      applyScrollAndFocus(dom, state, ch, targetId, opts);
      return true;
    };
    const applyFilter = (rawQuery) => {
      const trimmed = String(rawQuery || "").trim(), norm = trimmed.toLowerCase().replace(/\s+/g, " ");
      state.terms = norm ? norm.split(" ") : [];
      state.visible = state.terms.length ? chapters.filter((ch) => state.terms.every((t) => ch.haystack.includes(t))) : chapters.slice();
      if (dom.clearBtn) dom.clearBtn.hidden = false;
      if (dom.statusEl) dom.statusEl.textContent = trimmed ? `${state.visible.length} of ${chapters.length} ${chapters.length === 1 ? "chapter" : "chapters"}` : `${chapters.length} ${chapters.length === 1 ? "chapter" : "chapters"}`;
      if (dom.emptyState) { const isEmpty = state.visible.length === 0; if (isEmpty && dom.emptyQuery) dom.emptyQuery.textContent = trimmed; dom.emptyState.hidden = !isEmpty; dom.emptyState.classList.toggle("hidden", !isEmpty); }
      if (!state.visible.length) { state.h2List = renderChapterDom(dom, null, state); syncSectionUi(null); return; }
      const kept = state.visible.find((c) => c.id === state.activeId);
      selectChapter((kept || state.visible[0]).id, kept ? (state.activeSubId || null) : null, { updateHash: false, scroll: false, preserveFocus: true });
    };
    const navigateHash = (rawHash, updateHash = false, instant = false) => {
      const hit = resolveHashTarget(chapters, aliases, rawHash);
      if (!hit) return false;
      if (!state.visible.some((c) => c.id === hit.chapter.id)) { if (dom.searchInput) dom.searchInput.value = ""; applyFilter(""); }
      return selectChapter(hit.chapter.id, hit.isRoot ? null : hit.targetId, { updateHash, scrollTop: hit.isRoot, instant });
    };
    const syncFromScroll = (respectLock = false) => {
      if ((respectLock && Date.now() < state.scrollLockUntil) || !state.visible.length || dom.articleHost.hidden) return false;
      const hit = findActiveH2(state.h2List);
      if ((hit ? hit.id : "") === state.activeSubId) return false;
      syncSectionUi(hit); return true;
    };
    const pinTopIfRoot = (bindLoad = false) => {
      if (state.activeSubId) return;
      if (typeof history !== "undefined" && history && "scrollRestoration" in history) history.scrollRestoration = "manual";
      const pin = () => { if (!state.activeSubId) window.scrollTo?.({ top: 0, behavior: "auto" }); };
      (typeof requestAnimationFrame === "function" ? requestAnimationFrame : window.requestAnimationFrame)?.(pin);
      if (bindLoad && document.readyState !== "complete") window.addEventListener("load", pin, { once: true });
    };
    return { selectChapter, applyFilter, navigateHash, syncFromScroll, pinTopIfRoot, getState: () => ({ activeId: state.activeId, activeSubId: state.activeSubId, activeSectionTitle: state.activeSectionTitle, visible: state.visible.length, total: chapters.length }) };
  }

  function bindReaderEvents(dom, chapters, aliases, reader) {
    const resetSearch = (focusInput = true) => { if (dom.searchInput) { dom.searchInput.value = ""; if (focusInput) dom.searchInput.focus(); } reader.applyFilter(""); };
    dom.searchInput?.addEventListener("input", () => reader.applyFilter(dom.searchInput.value));
    dom.searchInput?.addEventListener("keydown", (ev) => { if (ev.key === "Escape") { ev.preventDefault(); resetSearch(true); } });
    dom.clearBtn?.addEventListener("click", () => resetSearch(true));
    document.addEventListener("keydown", (ev) => {
      if (ev.key === "Escape" && (dom.tocDialog?.open || dom.tocDialog?.hasAttribute?.("open"))) { ev.preventDefault(); dom.closeTocDialog?.(true); return; }
      if (ev.key !== "/" || !dom.searchInput || ev.defaultPrevented || ev.ctrlKey || ev.metaKey || ev.altKey || ev.shiftKey || ev.isComposing) return;
      if (document.querySelector("dialog[open]") || isEditableElement(document.activeElement) || (ev.target instanceof Element && isEditableElement(ev.target))) return;
      ev.preventDefault(); dom.searchInput.focus();
    }, true);
    document.addEventListener("click", (ev) => {
      if (ev.defaultPrevented || ev.metaKey || ev.ctrlKey || ev.shiftKey || ev.altKey || (typeof ev.button === "number" && ev.button !== 0)) return;
      const origin = ev.target instanceof Element ? ev.target : ev.target?.parentElement;
      if (!origin) return;
      if (origin.closest("#docsResetSearchBtn, [data-docs-reset]")) { ev.preventDefault(); resetSearch(true); return; }
      const jumpEl = origin.closest("[data-doc-jump], [data-docs-jump], a[href^='#']");
      if (!jumpEl) return;
      const raw = jumpEl.getAttribute("data-doc-jump") || jumpEl.getAttribute("data-docs-jump") || jumpEl.getAttribute("href") || "";
      if (resolveHashTarget(chapters, aliases, raw)) { ev.preventDefault(); reader.navigateHash(raw, true, false); }
    });
    let scrollRaf = 0;
    const onScrollOrResize = () => { if (!scrollRaf) scrollRaf = (typeof window.requestAnimationFrame === "function" ? window.requestAnimationFrame : (fn) => setTimeout(fn, 16))(() => { scrollRaf = 0; reader.syncFromScroll(true); }); };
    window.addEventListener("scroll", onScrollOrResize, { passive: true });
    window.addEventListener("resize", onScrollOrResize, { passive: true });
    window.addEventListener("hashchange", () => { if (window.location.hash.length > 1) { reader.navigateHash(window.location.hash, false, false); reader.pinTopIfRoot(); } });
    window.addEventListener("v9-theme-changed", (ev) => { if (ev.detail?.theme) document.documentElement.dataset.docsTheme = ev.detail.theme; });
  }

  function boot() {
    bindCopyHandler();
    const tocList = byId("docsTocList"), articleHost = byId("docsArticleHost");
    if (!tocList || !articleHost) return;
    const data = window.AGY_DOCS_DATA || { chapters: [] }, chapters = prepareChapters(data);
    const aliases = data.aliases && typeof data.aliases === "object" ? data.aliases : {}, groupsOrder = Array.isArray(data.groups) ? data.groups : [];
    const dom = {
      articleHost, tocList, modalList: byId("docsTocModalList"), tocDialog: byId("docsTocDialog"),
      tocToggle: byId("docsTocToggle") || byId("docsTocToggleBtn") || byId("docsMobileMenuBtn"),
      searchInput: byId("docsSearchInput"), clearBtn: byId("docsSearchClearBtn"), statusEl: byId("docsSearchStatus"),
      emptyState: byId("docsEmptyState"), emptyQuery: byId("docsEmptyQuery"),
      currentChapterTitle: byId("docsCurrentChapterTitle"), sectionCrumbEl: byId("docsSectionCrumb"),
      currentSectionTitle: byId("docsCurrentSectionTitle"),
      pagerEl: byId("docsPager") || articleHost.insertAdjacentElement("afterend", mk("nav", "docs-pager", null, { id: "docsPager", "aria-label": "Chapter navigation" })),
    };
    if (byId("docsVersion") && data.version) byId("docsVersion").textContent = String(data.version);
    if (byId("docsGeneratedAt") && data.generatedAt) byId("docsGeneratedAt").textContent = String(data.generatedAt);
    const heroMeta = byId("docsHeroMeta");
    if (heroMeta && !heroMeta.children.length && (data.version || data.generatedAt || chapters.length)) {
      heroMeta.textContent = [data.version ? `v${data.version}` : "", chapters.length ? `${chapters.length} chapters` : "", data.generatedAt ? `Updated ${data.generatedAt}` : ""].filter(Boolean).join(" · ");
    }
    if (!chapters.length) {
      if (dom.statusEl) dom.statusEl.textContent = "0 chapters";
      syncBreadcrumb(dom, null, null);
      if (dom.currentChapterTitle) dom.currentChapterTitle.textContent = "Documentation unavailable";
      articleHost.replaceChildren(mk("div", "docs-callout", "Documentation payload (AGY_DOCS_DATA) is unavailable. Rebuild static docs assets or check docs_data.js.", { "data-tone": "warn" }));
      return;
    }
    dom.closeTocDialog = bindModalSheet(dom);
    const reader = createReader(dom, chapters, groupsOrder, aliases);
    bindReaderEvents(dom, chapters, aliases, reader);
    reader.applyFilter(dom.searchInput ? dom.searchInput.value : "");
    if (window.location.hash.length > 1) reader.navigateHash(window.location.hash, false, true);
    reader.pinTopIfRoot(true);
    window.AgyDocsApp = { selectChapter: reader.selectChapter, applyFilter: reader.applyFilter, navigateHash: reader.navigateHash, syncFromScroll: reader.syncFromScroll, getState: reader.getState };
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", boot, { once: true }); else boot();
})();
