/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 -- Settings Support & Glossary Overwatch Plot Guide Renderer */
((global) => {
  "use strict";
  const root = global && global.window ? global.window : global;
  const V9 = (root.AgyV9 = root.AgyV9 || root.V9 || {});
  if (!root.V9) root.V9 = V9;

  const HOST_ID = "v9PlotGuideHost";
  const ANCHOR_PREFIX = "plot-guide-";
  const HIGHLIGHT_CLASS = "is-guide-highlighted";
  const HIGHLIGHT_MS = 2600;
  const STUDIO_TOUR_URL = "https://github.com/FrankXLT/agy-nexus-mcp/blob/main/docs/STUDIO_TOUR.md";

  let highlightTimer = null;
  let activeCardEl = null;

  function el(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null) node.textContent = String(text);
    return node;
  }

  function normalizeKey(anchorOrKey) {
    let s = String(anchorOrKey || "").trim().toLowerCase();
    if (!s) return "";
    if (s.startsWith("#")) s = s.slice(1);
    if (s.startsWith(ANCHOR_PREFIX)) s = s.slice(ANCHOR_PREFIX.length);
    return s;
  }

  function hasCard(anchorOrKey) {
    const key = normalizeKey(anchorOrKey);
    const entries = V9.PlotGuideData && V9.PlotGuideData.ENTRIES;
    return Boolean(key && entries && Object.hasOwn(entries, key));
  }

  function buildBulletSection(label, items) {
    const sec = el("div", "v9-pg-sec");
    sec.appendChild(el("h6", "v9-pg-sec-label", label));
    const list = el("ul", "v9-pg-bullets");
    const rows = Array.isArray(items) ? items : [];
    for (let i = 0; i < rows.length; i += 1) {
      const item = rows[i] || {};
      const li = document.createElement("li");
      if (item.lead) {
        const strong = el("strong", "v9-pg-lead", `${item.lead}:`);
        li.appendChild(strong);
        li.appendChild(document.createTextNode(` ${String(item.text || "")}`));
      } else {
        li.textContent = String(item.text || "");
      }
      list.appendChild(li);
    }
    sec.appendChild(list);
    return sec;
  }

  function buildControlsSection(controls) {
    const sec = el("div", "v9-pg-sec");
    sec.appendChild(el("h6", "v9-pg-sec-label", "What to Try When It Shifts"));
    const list = el("ul", "v9-pg-controls");
    const rows = Array.isArray(controls) ? controls : [];
    for (let i = 0; i < rows.length; i += 1) list.appendChild(el("li", "", rows[i]));
    sec.appendChild(list);
    return sec;
  }

  function buildFormulaChip(formula) {
    if (!formula || !formula.expr) return null;
    const wrap = el("div", "v9-pg-formula");
    wrap.appendChild(el("span", "v9-pg-formula-label", formula.label || "Formula"));
    wrap.appendChild(el("code", "v9-pg-formula-expr", formula.expr));
    return wrap;
  }

  function buildVariantsDetails(variants) {
    if (!variants || typeof variants !== "object") return null;
    const keys = Object.keys(variants);
    if (!keys.length) return null;
    const details = el("details", "v9-pg-variants");
    details.appendChild(el("summary", "v9-pg-variants-sum", `Tabs & Views (${keys.length})`));
    const list = el("ul", "v9-pg-variant-list");
    for (let i = 0; i < keys.length; i += 1) {
      const v = variants[keys[i]];
      if (!v) continue;
      const li = el("li", "v9-pg-variant-item");
      const head = el("span", "v9-pg-variant-head");
      head.appendChild(el("strong", "v9-pg-variant-name", v.label || keys[i]));
      if (v.defaultTab && v.defaultTab !== v.label) head.appendChild(el("span", "v9-pg-variant-tab", v.defaultTab));
      li.appendChild(head);
      const primary = (v.whatItAnswers && v.whatItAnswers[0]) || (v.healthyZone && v.healthyZone[0]);
      if (primary && primary.text) li.appendChild(el("span", "v9-pg-variant-desc", primary.text));
      if (v.formula && v.formula.expr) li.appendChild(el("code", "v9-pg-variant-formula", `${v.formula.label}: ${v.formula.expr}`));
      list.appendChild(li);
    }
    details.appendChild(list);
    return details;
  }

  function buildCard(entry) {
    const anchorId = entry.anchorId || `${ANCHOR_PREFIX}${entry.cardKey}`;
    const titleId = `${anchorId}-title`;
    const card = el("article", "v9-pg-card");
    card.id = anchorId;
    card.setAttribute("data-plot-guide-card", entry.cardKey);
    card.setAttribute("aria-labelledby", titleId);
    card.tabIndex = -1;

    const head = el("div", "v9-pg-card-head");
    const title = el("h5", "v9-pg-card-title", entry.title);
    title.id = titleId;
    head.appendChild(title);
    const badges = el("div", "v9-pg-badges");
    if (entry.family) badges.appendChild(el("span", "v9-pg-family-pill", entry.family));
    if (entry.defaultTab) badges.appendChild(el("span", "v9-pg-tab-pill", entry.defaultTab));
    head.appendChild(badges);
    card.appendChild(head);

    card.appendChild(buildBulletSection("What You Are Looking At", entry.whatItAnswers));
    card.appendChild(buildBulletSection("How to Read Trends in 3 Seconds", entry.healthyZone));
    const diagramSvg = V9.PlotTrendSvgs?.buildDiagram?.(entry.cardKey);
    if (diagramSvg) {
      if (diagramSvg.classList && !diagramSvg.classList.contains("v9-pg-trend-svg")) diagramSvg.classList.add("v9-pg-trend-svg");
      const fig = el("figure", "v9-pg-diagram");
      fig.appendChild(diagramSvg);
      card.appendChild(fig);
    }
    const formulaChip = buildFormulaChip(entry.formula);
    if (formulaChip) card.appendChild(formulaChip);
    card.appendChild(buildControlsSection(entry.quickControls));
    const variantsEl = buildVariantsDetails(entry.variants);
    if (variantsEl) card.appendChild(variantsEl);
    return card;
  }

  function buildHeader(entries, order) {
    const head = el("div", "v9-pg-head");
    const top = el("div", "v9-pg-head-row");
    top.appendChild(el("h4", "v9-settings-label v9-pg-title", "Chart Types & Metrics Guide"));
    const firstDoc = order.length && entries[order[0]] ? entries[order[0]].docAnchor : "#guide-to-overwatch-plot-types";
    const docLink = el("a", "v9-pg-doc-link", "Studio Tour Reference");
    docLink.href = `${STUDIO_TOUR_URL}${firstDoc || "#guide-to-overwatch-plot-types"}`;
    docLink.target = "_blank";
    docLink.rel = "noopener noreferrer";
    top.appendChild(docLink);
    head.appendChild(top);
    head.appendChild(el("p", "v9-settings-hint v9-pg-sub", "What each chart shows, how to read trends in 3 seconds, and what to try when numbers shift."));
    return head;
  }

  function buildJumpBar(entries, order) {
    const nav = el("nav", "v9-pg-pills");
    nav.setAttribute("role", "navigation");
    nav.setAttribute("aria-label", "Plot guide sections");
    for (let i = 0; i < order.length; i += 1) {
      const entry = entries[order[i]];
      if (!entry) continue;
      const btn = el("button", "v9-pg-pill", entry.shortLabel || entry.title);
      btn.type = "button";
      btn.setAttribute("data-plot-guide-jump", entry.cardKey);
      btn.addEventListener("click", () => scrollToCard(entry.anchorId || entry.cardKey));
      nav.appendChild(btn);
    }
    return nav;
  }

  function render(hostEl) {
    if (typeof document === "undefined") return null;
    const target = hostEl || document.getElementById(HOST_ID);
    const data = V9.PlotGuideData;
    if (!target || !data || !Array.isArray(data.ORDER) || !data.ENTRIES) return null;
    while (target.firstChild) target.removeChild(target.firstChild);
    target.appendChild(buildHeader(data.ENTRIES, data.ORDER));
    target.appendChild(buildJumpBar(data.ENTRIES, data.ORDER));
    const list = el("div", "v9-pg-list");
    for (let i = 0; i < data.ORDER.length; i += 1) {
      const entry = data.ENTRIES[data.ORDER[i]];
      if (entry) list.appendChild(buildCard(entry));
    }
    target.appendChild(list);
    return target;
  }

  function clearHighlights() {
    if (highlightTimer) { clearTimeout(highlightTimer); highlightTimer = null; }
    if (activeCardEl && activeCardEl.classList) activeCardEl.classList.remove(HIGHLIGHT_CLASS);
    activeCardEl = null;
    if (typeof document === "undefined") return;
    const stale = document.querySelectorAll(`.v9-pg-card.${HIGHLIGHT_CLASS}`);
    for (let i = 0; i < stale.length; i += 1) stale[i].classList.remove(HIGHLIGHT_CLASS);
  }

  function updateActivePill(key) {
    if (typeof document === "undefined") return;
    const pills = document.querySelectorAll("[data-plot-guide-jump]");
    for (let i = 0; i < pills.length; i += 1) {
      const isMatch = pills[i].getAttribute("data-plot-guide-jump") === key;
      pills[i].classList.toggle("is-active", isMatch);
      if (isMatch) pills[i].setAttribute("aria-current", "true");
      else pills[i].removeAttribute("aria-current");
    }
  }

  function scrollToCard(anchorOrKey) {
    if (typeof document === "undefined") return false;
    const key = normalizeKey(anchorOrKey);
    if (!hasCard(key)) return false;
    const anchorId = `${ANCHOR_PREFIX}${key}`;
    let card = document.getElementById(anchorId);
    if (!card) {
      const host = document.getElementById(HOST_ID);
      if (host) render(host);
      card = document.getElementById(anchorId) || document.querySelector(`[data-plot-guide-card="${key}"]`);
    }
    if (!card) return false;
    const prefersReduced = Boolean(root.matchMedia && root.matchMedia("(prefers-reduced-motion: reduce)").matches);
    try { card.scrollIntoView({ behavior: prefersReduced ? "auto" : "smooth", block: "start" }); } catch (_err) { card.scrollIntoView(true); }
    try { card.focus({ preventScroll: true }); } catch (_err) { if (typeof card.focus === "function") card.focus(); }
    clearHighlights();
    void card.offsetWidth;
    card.classList.add(HIGHLIGHT_CLASS);
    activeCardEl = card;
    updateActivePill(key);
    highlightTimer = setTimeout(() => {
      card.classList.remove(HIGHLIGHT_CLASS);
      if (activeCardEl === card) activeCardEl = null;
      highlightTimer = null;
    }, HIGHLIGHT_MS);
    return true;
  }

  V9.PlotGuide = { render, scrollToCard, hasCard, clearHighlights };
})(typeof window !== "undefined" ? window : globalThis);
