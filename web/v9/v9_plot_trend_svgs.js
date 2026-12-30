/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 -- Annotated Fluid SVG Trend-Explainer Diagrams (DOM-only) */
((global) => {
  "use strict";
  const root = global && global.window ? global.window : global;
  const V9 = (root.AgyV9 = root.AgyV9 || root.V9 || {});
  if (!root.V9) root.V9 = V9;

  const SVG_NS = "http://www.w3.org/2000/svg";
  const FONT_SANS = "var(--font-sans, ui-sans-serif, system-ui, -apple-system, sans-serif)";
  const FONT_MONO = "var(--font-mono, ui-monospace, SFMono-Regular, Menlo, monospace)";
  const DIAGRAM_KEYS = Object.freeze(["scatter_contours", "share_triangles", "quota_pacer", "wire_ceiling"]);
  const CARD_TO_DIAGRAM = Object.freeze({
    speed: "scatter_contours",
    billing_scatter: "scatter_contours",
    workload: "share_triangles",
    billing: "share_triangles",
    quota: "quota_pacer",
    wire: "wire_ceiling",
  });
  const C = Object.freeze({
    fg: "var(--text-primary)", fg2: "var(--text-secondary)", muted: "var(--text-muted)",
    line: "var(--border-subtle)", strong: "var(--border-strong)", bg: "var(--bg-elevated)",
    accent: "var(--accent-primary)", danger: "var(--status-danger, #dc2626)", ok: "var(--status-ok, #0d9488)",
  });

  let markerSeq = 0;

  function hasOwn(obj, key) {
    return Object.prototype.hasOwnProperty.call(obj, key);
  }

  function diagramKeyForCard(cardKey) {
    let key = String(cardKey || "").trim().toLowerCase();
    if (key.startsWith("#")) key = key.slice(1);
    if (key.startsWith("plot-guide-")) key = key.slice(11);
    return hasOwn(CARD_TO_DIAGRAM, key) ? CARD_TO_DIAGRAM[key] : null;
  }

  function svgEl(doc, tag, attrs, text) {
    const node = doc.createElementNS(SVG_NS, tag);
    if (attrs) {
      const keys = Object.keys(attrs);
      for (let i = 0; i < keys.length; i += 1) {
        const k = keys[i];
        if (attrs[k] !== undefined && attrs[k] !== null) node.setAttribute(k, String(attrs[k]));
      }
    }
    if (text !== undefined && text !== null) node.textContent = String(text);
    return node;
  }

  const addAll = (p, nodes) => { nodes.forEach((n) => { if (n) p.appendChild(n); }); return p; };
  const line = (d, x1, y1, x2, y2, a) => svgEl(d, "line", Object.assign({ x1, y1, x2, y2 }, a));
  const circ = (d, cx, cy, r, a) => svgEl(d, "circle", Object.assign({ cx, cy, r }, a));
  const rect = (d, x, y, w, h, a) => svgEl(d, "rect", Object.assign({ x, y, width: w, height: h }, a));
  const txt = (d, x, y, s, a) => svgEl(d, "text", Object.assign({ x, y }, a), s);
  const haloTxt = (d, x, y, s, a) => txt(d, x, y, s, Object.assign({
    stroke: C.bg, "stroke-width": 5, "stroke-linejoin": "round", "paint-order": "stroke",
  }, a));

  function tri(d, cx, tipY, half, dir, attrs) {
    const baseY = dir === "down" ? tipY - half * 1.65 : tipY + half * 1.65;
    return svgEl(d, "polygon", Object.assign({ points: `${cx},${tipY} ${cx - half},${baseY} ${cx + half},${baseY}` }, attrs));
  }

  function addMarker(d, defs, id, color) {
    const m = svgEl(d, "marker", { id, viewBox: "0 0 10 10", refX: 7.5, refY: 5, markerWidth: 4.4, markerHeight: 4.4, orient: "auto-start-reverse" });
    m.appendChild(svgEl(d, "path", { d: "M 0 1 L 9 5 L 0 9 z", fill: color }));
    defs.appendChild(m);
    return `url(#${id})`;
  }

  function createFrame(d, titleText, ariaLabel) {
    markerSeq += 1;
    const uid = `v9ts-${markerSeq}`;
    const titleId = `${uid}-t`;
    const svg = svgEl(d, "svg", {
      viewBox: "0 0 640 220", width: "100%", preserveAspectRatio: "xMidYMid meet",
      class: "v9-pg-trend-svg", role: "img", "aria-labelledby": titleId, "aria-label": ariaLabel, "font-family": FONT_SANS,
    });
    const defs = svgEl(d, "defs");
    addAll(svg, [
      svgEl(d, "title", { id: titleId }, titleText),
      defs,
      rect(d, 1, 1, 638, 218, { rx: 12, fill: C.bg, stroke: C.line, "stroke-width": 1.6 }),
    ]);
    return { svg, defs, uid };
  }

  function addCard(d, parent, x, y, w, h, accent, lines) {
    const g = svgEl(d, "g");
    addAll(g, [
      rect(d, x, y, w, h, { rx: 8, fill: accent, "fill-opacity": 0.06, stroke: C.line, "stroke-width": 1.4 }),
      rect(d, x, y + 8, 4.5, h - 16, { rx: 2.25, fill: accent }),
    ]);
    lines.forEach(([dy, text, size, weight, fill]) => {
      g.appendChild(txt(d, x + 14, y + dy, text, { "font-size": size, "font-weight": weight, fill }));
    });
    parent.appendChild(g);
  }

  function buildScatterContours(d) {
    const { svg, defs, uid } = createFrame(
      d, "Scatter Contours Trend Guide",
      "Scatter guide showing 1 dot per run, dashed contours, Y to 7d to 5h arrow path, down and left leaner burn, and cache leak dot below guide."
    );
    const mAcc = addMarker(d, defs, `${uid}-acc`, C.accent);
    const mOk = addMarker(d, defs, `${uid}-ok`, C.ok);
    const mErr = addMarker(d, defs, `${uid}-err`, C.danger);
    const oldDots = [
      [96, 118, 4.9], [116, 152, 4.8], [122, 92, 5.1], [150, 74, 4.9], [166, 148, 5.2],
      [194, 140, 4.9], [218, 116, 5.1], [234, 96, 4.8], [268, 108, 5.2], [298, 92, 4.9],
    ];
    const chain = [
      [258, 70, 14.5, C.bg, C.fg2, "Y", C.fg, 2.4],
      [196, 100, 14.5, C.bg, C.accent, "7d", C.accent, 2.6],
      [134, 132, 15, C.accent, C.bg, "5h", C.bg, 2.6],
    ];
    addAll(svg, [
      txt(d, 56, 26, "1 dot = 1 run", { "font-size": 15, "font-weight": 700, fill: C.fg }),
      circ(d, 230, 21, 5.5, { fill: C.accent }),
      txt(d, 240, 26, "0\u20135h", { "font-size": 13.5, fill: C.fg2 }),
      circ(d, 295, 21, 5, { fill: C.muted, "fill-opacity": 0.45 }),
      txt(d, 305, 26, "Older", { "font-size": 13.5, fill: C.muted }),
      svgEl(d, "path", { d: "M 56 38 L 56 178 L 362 178", fill: "none", stroke: C.strong, "stroke-width": 1.8 }),
      txt(d, 209, 203, "Fresh / Uncached Load \u2192", { "text-anchor": "middle", "font-size": 13.5, fill: C.fg2 }),
      txt(d, 22, 108, "Cached Tokens \u2191", { "text-anchor": "middle", "font-size": 13.5, fill: C.fg2, transform: "rotate(-90 22 108)" }),
      svgEl(d, "path", { d: "M 72 134 Q 124 140 166 176", fill: "none", stroke: C.strong, "stroke-width": 1.5, "stroke-dasharray": "5 4", "stroke-opacity": 0.72 }),
      svgEl(d, "path", { d: "M 82 78 Q 178 88 262 176", fill: "none", stroke: C.strong, "stroke-width": 1.5, "stroke-dasharray": "5 4", "stroke-opacity": 0.8 }),
      svgEl(d, "path", { d: "M 142 40 Q 250 56 346 150", fill: "none", stroke: C.strong, "stroke-width": 1.6, "stroke-dasharray": "5 4" }),
      haloTxt(d, 194, 54, "guide", { "text-anchor": "middle", "font-size": 13, fill: C.muted }),
    ]);
    oldDots.forEach(([cx, cy, r]) => svg.appendChild(circ(d, cx, cy, r, { fill: C.muted, "fill-opacity": 0.34 })));
    addAll(svg, [
      line(d, 242, 78, 213, 92, { stroke: C.accent, "stroke-width": 2.8, "marker-end": mAcc }),
      line(d, 180, 108, 151, 123, { stroke: C.accent, "stroke-width": 2.8, "marker-end": mAcc }),
      circ(d, 134, 132, 20.5, { fill: C.accent, "fill-opacity": 0.16 }),
      line(d, 113, 144, 74, 165, { stroke: C.ok, "stroke-width": 3, "marker-end": mOk }),
      line(d, 306, 112, 306, 146, { stroke: C.danger, "stroke-width": 2.2, "stroke-dasharray": "4 3", "marker-end": mErr }),
      circ(d, 306, 158, 11.5, { fill: C.danger, "fill-opacity": 0.16 }),
      circ(d, 306, 158, 6, { fill: C.danger, stroke: C.bg, "stroke-width": 2.2 }),
      svgEl(d, "path", { d: "M 318 158 L 366 148 L 386 148", fill: "none", stroke: C.danger, "stroke-width": 2, "stroke-dasharray": "4 3" }),
      line(d, 374, 22, 374, 196, { stroke: C.line, "stroke-width": 1.4 }),
    ]);
    chain.forEach(([cx, cy, r, fill, stroke, label, tfill, sw]) => {
      svg.appendChild(circ(d, cx, cy, r, { fill, stroke, "stroke-width": sw }));
      svg.appendChild(txt(d, cx, cy + 4.8, label, { "text-anchor": "middle", "font-size": 13.5, "font-weight": 700, fill: tfill }));
    });
    addCard(d, svg, 386, 22, 242, 84, C.ok, [
      [25, "Down & left =", 15.5, 700, C.fg], [49, "leaner / lower burn", 15, 700, C.ok], [71, "Solo: Y \u2192 7d \u2192 5h", 13.5, 500, C.muted],
    ]);
    addCard(d, svg, 386, 118, 242, 84, C.danger, [
      [25, "Below guide =", 15.5, 700, C.fg], [49, "cache leak / high $/1M", 14.5, 700, C.danger], [71, "Uncached spikes cost", 13.5, 500, C.muted],
    ]);
    return svg;
  }

  function buildShareTriangles(d) {
    const { svg, defs, uid } = createFrame(
      d, "Share Bar Triangles Guide",
      "Horizontal share bars comparing filled top Last 5h triangle, hollow bottom Last 7d triangle, and 94 percent target tick for heating up versus cooling off."
    );
    const mAcc = addMarker(d, defs, `${uid}-acc`, C.accent);
    const mMut = addMarker(d, defs, `${uid}-mut`, C.fg2);
    addAll(svg, [
      txt(d, 20, 23, "Share Bar Zoom", { "font-size": 15.5, "font-weight": 700, fill: C.fg }),
      tri(d, 326, 23, 6.2, "down", { fill: C.accent }),
      txt(d, 338, 23, "Last 5h", { "font-size": 13.5, fill: C.fg2 }),
      tri(d, 420, 12, 6.2, "up", { fill: C.bg, stroke: C.fg, "stroke-width": 2.1 }),
      txt(d, 432, 23, "Last 7d", { "font-size": 13.5, fill: C.fg2 }),
      line(d, 516, 10, 516, 26, { stroke: C.ok, "stroke-width": 3 }),
      txt(d, 525, 23, "94% target", { "font-size": 13.5, "font-weight": 600, fill: C.ok }),
      line(d, 345, 52, 345, 186, { stroke: C.ok, "stroke-width": 2, "stroke-dasharray": "5 3" }),
      // Row 1: heating up (7d=43% @ 170, span=51%, 5h=76% @ 282)
      rect(d, 20, 62, 346, 20, { rx: 5, fill: C.line, "fill-opacity": 0.55, stroke: C.line, "stroke-width": 1.4 }),
      rect(d, 20, 62, 178, 20, { rx: 5, fill: C.accent, "fill-opacity": 0.28 }),
      line(d, 198, 62, 198, 82, { stroke: C.accent, "stroke-width": 2.5 }),
      line(d, 176, 72, 274, 72, { stroke: C.accent, "stroke-width": 2.4, "stroke-dasharray": "5 3", "marker-end": mAcc }),
      line(d, 345, 57, 345, 87, { stroke: C.ok, "stroke-width": 3 }),
      txt(d, 282, 44, "Last 5h", { "text-anchor": "middle", "font-size": 13.5, "font-weight": 700, fill: C.accent }),
      tri(d, 282, 60, 7.7, "down", { fill: C.accent, stroke: C.bg, "stroke-width": 1.4 }),
      tri(d, 170, 84, 7.7, "up", { fill: C.bg, stroke: C.fg, "stroke-width": 2.4 }),
      txt(d, 170, 111, "Last 7d", { "text-anchor": "middle", "font-size": 13.5, "font-weight": 600, fill: C.fg2 }),
      line(d, 20, 120, 366, 120, { stroke: C.line, "stroke-width": 1.4, "stroke-opacity": 0.85 }),
      // Row 2: cooling off (5h=30% @ 122, span=58%, 7d=66% @ 250)
      rect(d, 20, 156, 346, 20, { rx: 5, fill: C.line, "fill-opacity": 0.55, stroke: C.line, "stroke-width": 1.4 }),
      rect(d, 20, 156, 200, 20, { rx: 5, fill: C.muted, "fill-opacity": 0.24 }),
      line(d, 220, 156, 220, 176, { stroke: C.strong, "stroke-width": 2.5 }),
      line(d, 244, 166, 130, 166, { stroke: C.fg2, "stroke-width": 2.4, "stroke-dasharray": "5 3", "marker-end": mMut }),
      line(d, 345, 151, 345, 181, { stroke: C.ok, "stroke-width": 3 }),
      txt(d, 122, 138, "Last 5h", { "text-anchor": "middle", "font-size": 13.5, "font-weight": 700, fill: C.fg2 }),
      tri(d, 122, 154, 7.7, "down", { fill: C.fg2, stroke: C.bg, "stroke-width": 1.4 }),
      tri(d, 250, 178, 7.7, "up", { fill: C.bg, stroke: C.fg, "stroke-width": 2.4 }),
      txt(d, 250, 205, "Last 7d", { "text-anchor": "middle", "font-size": 13.5, "font-weight": 600, fill: C.fg2 }),
      txt(d, 20, 205, "0%", { "font-size": 13, "font-family": FONT_MONO, fill: C.muted }),
      txt(d, 345, 205, "94%", { "text-anchor": "middle", "font-size": 13, "font-family": FONT_MONO, "font-weight": 700, fill: C.ok }),
    ]);
    addCard(d, svg, 382, 38, 244, 76, C.accent, [
      [23, "\u25bc ahead of \u25b3 =", 15, 700, C.fg], [45, "heating up right now", 15, 700, C.accent], [65, "Short burst vs. 7d avg", 13.5, 500, C.muted],
    ]);
    addCard(d, svg, 382, 128, 244, 76, C.fg2, [
      [23, "\u25bc left of \u25b3 =", 15, 700, C.fg], [45, "cooling off", 15, 700, C.fg2], [65, "Easing vs. 7d average", 13.5, 500, C.muted],
    ]);
    return svg;
  }

  function buildQuotaPacer(d) {
    const { svg } = createFrame(
      d, "Quota Pacer Burn-Down Guide",
      "Quota remaining line chart with actual solid line, dotted recent-pace projection, dashed steady pace to reset, 20 percent alert threshold, and red warning tail before reset."
    );
    const rows = [
      [48, C.accent, 3.6, null, "Actual remaining", 700, C.fg2, false],
      [78, C.accent, 3.2, "2 6", "Recent-pace proj.", 500, C.fg2, false],
      [108, C.muted, 2.6, "7 5", "Steady to reset", 500, C.fg2, false],
      [138, C.danger, 2.2, "6 4", "20% alert line", 500, C.danger, false],
      [168, C.danger, 3.6, "2 5.5", "< 20% warn tail", 700, C.danger, true],
    ];
    addAll(svg, [
      txt(d, 54, 26, "Remaining Quota vs. Reset Clock", { "font-size": 15.5, "font-weight": 700, fill: C.fg }),
      rect(d, 54, 150, 352, 28, { fill: C.danger, "fill-opacity": 0.09 }),
      svgEl(d, "path", { d: "M 54 38 L 54 178 L 406 178", fill: "none", stroke: C.strong, "stroke-width": 1.8 }),
      line(d, 54, 108, 406, 108, { stroke: C.line, "stroke-width": 1.4 }),
      line(d, 218, 38, 218, 178, { stroke: C.line, "stroke-width": 1.6, "stroke-dasharray": "3 4" }),
      line(d, 54, 150, 406, 150, { stroke: C.danger, "stroke-width": 2, "stroke-dasharray": "6 4" }),
      txt(d, 48, 42, "100%", { "text-anchor": "end", "font-size": 13, "font-family": FONT_MONO, fill: C.muted }),
      txt(d, 48, 112, "50%", { "text-anchor": "end", "font-size": 13, "font-family": FONT_MONO, fill: C.muted }),
      txt(d, 48, 154, "20%", { "text-anchor": "end", "font-size": 13, "font-family": FONT_MONO, "font-weight": 700, fill: C.danger }),
      txt(d, 48, 182, "0%", { "text-anchor": "end", "font-size": 13, "font-family": FONT_MONO, fill: C.muted }),
      txt(d, 54, 202, "Start", { "font-size": 13.5, fill: C.fg2 }),
      txt(d, 218, 202, "Now", { "text-anchor": "middle", "font-size": 13.5, "font-weight": 700, fill: C.fg }),
      txt(d, 406, 202, "Reset clock", { "text-anchor": "end", "font-size": 13.5, "font-weight": 600, fill: C.fg2 }),
      line(d, 54, 38, 406, 178, { stroke: C.muted, "stroke-width": 2.6, "stroke-dasharray": "8 6" }),
      svgEl(d, "path", { d: "M 54 38 L 90 50 L 124 60 L 154 78 L 188 94 L 218 116", fill: "none", stroke: C.accent, "stroke-width": 3.6, "stroke-linecap": "round", "stroke-linejoin": "round" }),
      line(d, 218, 116, 296, 150, { stroke: C.accent, "stroke-width": 3.2, "stroke-dasharray": "2 6.5", "stroke-linecap": "round" }),
      line(d, 296, 150, 356, 178, { stroke: C.danger, "stroke-width": 3.6, "stroke-dasharray": "2 6", "stroke-linecap": "round" }),
      line(d, 356, 178, 406, 178, { stroke: C.danger, "stroke-width": 5, "stroke-opacity": 0.48 }),
      circ(d, 218, 116, 5.8, { fill: C.accent, stroke: C.bg, "stroke-width": 2.4 }),
      circ(d, 296, 150, 5.5, { fill: C.danger, stroke: C.bg, "stroke-width": 2 }),
      haloTxt(d, 310, 140, "< 20% tail", { "font-size": 13.5, "font-weight": 700, fill: C.danger }),
      line(d, 420, 22, 420, 200, { stroke: C.line, "stroke-width": 1.4 }),
    ]);
    rows.forEach(([y, color, w, dash, label, fw, lfill, dot]) => {
      svg.appendChild(line(d, 432, y - 5, 460, y - 5, { stroke: color, "stroke-width": w, "stroke-dasharray": dash || undefined, "stroke-linecap": "round" }));
      if (dot) svg.appendChild(circ(d, 432, y - 5, 4.8, { fill: C.danger }));
      svg.appendChild(txt(d, 468, y, label, { "font-size": 14, "font-weight": fw, fill: lfill }));
    });
    svg.appendChild(txt(d, 468, 189, "Runs out pre-reset", { "font-size": 13, fill: C.muted }));
    return svg;
  }

  function buildWireCeiling(d) {
    const { svg, defs, uid } = createFrame(
      d, "Wire Ceiling Tool Payload Guide",
      "Tool call payload sizes across active date span with dashed 20 KB ceiling line, healthy cluster at or under 18.5 KB, and outlier flagged Trim output."
    );
    const mErr = addMarker(d, defs, `${uid}-err`, C.danger);
    const okDots = [
      [76, 152], [92, 134], [104, 164], [116, 120], [128, 146], [140, 108], [150, 82], [162, 156], [174, 128],
      [186, 98], [198, 142], [210, 160], [224, 118], [238, 136], [250, 102], [262, 150], [274, 124], [286, 86],
      [300, 140], [314, 114], [332, 158], [346, 132], [360, 104], [374, 148], [388, 122],
    ];
    addAll(svg, [
      txt(d, 60, 26, "1 dot = 1 tool call", { "font-size": 15.5, "font-weight": 700, fill: C.fg }),
      rect(d, 60, 38, 342, 24, { fill: C.danger, "fill-opacity": 0.08 }),
      rect(d, 60, 72, 342, 106, { fill: C.ok, "fill-opacity": 0.06 }),
      svgEl(d, "path", { d: "M 60 38 L 60 178 L 402 178", fill: "none", stroke: C.strong, "stroke-width": 1.8 }),
      line(d, 60, 62, 402, 62, { stroke: C.danger, "stroke-width": 2.5, "stroke-dasharray": "7 5" }),
      line(d, 60, 72, 402, 72, { stroke: C.ok, "stroke-width": 1.4, "stroke-dasharray": "3 4", "stroke-opacity": 0.5 }),
      txt(d, 68, 55, "20 KB ceiling", { "font-size": 13.5, "font-weight": 700, fill: C.danger }),
      txt(d, 54, 42, "24 KB", { "text-anchor": "end", "font-size": 13, "font-family": FONT_MONO, fill: C.muted }),
      txt(d, 54, 66, "20 KB", { "text-anchor": "end", "font-size": 13, "font-family": FONT_MONO, "font-weight": 700, fill: C.danger }),
      txt(d, 54, 126, "10 KB", { "text-anchor": "end", "font-size": 13, "font-family": FONT_MONO, fill: C.muted }),
      txt(d, 54, 182, "0 KB", { "text-anchor": "end", "font-size": 13, "font-family": FONT_MONO, fill: C.muted }),
      txt(d, 60, 202, "Day 1", { "font-size": 13.5, fill: C.fg2 }),
      txt(d, 231, 202, "Active date span", { "text-anchor": "middle", "font-size": 13.5, fill: C.muted }),
      txt(d, 402, 202, "Today", { "text-anchor": "end", "font-size": 13.5, fill: C.fg2 }),
    ]);
    okDots.forEach(([cx, cy]) => svg.appendChild(circ(d, cx, cy, 5, { fill: C.ok, "fill-opacity": 0.78, stroke: C.bg, "stroke-width": 1.1 })));
    addAll(svg, [
      circ(d, 216, 65, 5.4, { fill: C.danger, "fill-opacity": 0.76, stroke: C.bg, "stroke-width": 1.4 }),
      circ(d, 326, 48, 12.5, { fill: C.danger, "fill-opacity": 0.17 }),
      circ(d, 326, 48, 6.2, { fill: C.danger, stroke: C.bg, "stroke-width": 2.2 }),
      line(d, 340, 48, 418, 48, { stroke: C.danger, "stroke-width": 2.2, "stroke-dasharray": "5 3", "marker-end": mErr }),
    ]);
    addCard(d, svg, 422, 26, 206, 80, C.danger, [
      [25, "Trim output", 15.5, 700, C.danger], [48, "Near or over 20 KB", 14, 500, C.fg], [69, "Paginate or filter", 13.5, 500, C.muted],
    ]);
    addCard(d, svg, 422, 118, 206, 80, C.ok, [
      [25, "Healthy cluster", 15.5, 700, C.ok], [48, "Compact <= 18.5 KB", 14, 500, C.fg], [69, "Under ceiling line", 13.5, 500, C.muted],
    ]);
    return svg;
  }

  const BUILDERS = Object.freeze({
    scatter_contours: buildScatterContours,
    share_triangles: buildShareTriangles,
    quota_pacer: buildQuotaPacer,
    wire_ceiling: buildWireCeiling,
  });

  function buildDiagram(diagramKey) {
    const raw = String(diagramKey || "").trim().toLowerCase();
    const key = hasOwn(BUILDERS, raw) ? raw : diagramKeyForCard(raw);
    if (!key || !hasOwn(BUILDERS, key)) return null;
    const doc = typeof document !== "undefined" ? document : root.document;
    if (!doc || typeof doc.createElementNS !== "function") return null;
    return BUILDERS[key](doc);
  }

  V9.PlotTrendSvgs = Object.freeze({ buildDiagram, diagramKeyForCard, DIAGRAM_KEYS });
})(typeof globalThis !== "undefined" ? globalThis : this);
