/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 -- Slide-Aside Screen Capture, Redaction & Pin Markup */
(() => {
  const V9 = (window.AgyV9 = window.AgyV9 || window.V9 || {});
  if (!window.V9) window.V9 = V9;

  const REDACT_COLOR = "#0B0D12", MARKER_COLOR = "#F59E0B", MARKER_TEXT = "#0B0D12";
  const MAX_FILE_BYTES = 8 * 1024 * 1024, MAX_WORK_DIM = 1600, DRAG_THRESHOLD_PX = 8;
  const ALLOWED_MIMES = new Set(["image/png", "image/jpeg", "image/webp"]);
  const state = { sourceCanvas: null, tool: "redact", annotations: [], drag: null, onComplete: null, exporting: false, backdropDown: false, nextId: 1 };

  const clamp = (v, lo, hi) => Math.min(hi, Math.max(lo, v));
  const isVisColor = (c) => Boolean(c && c !== "transparent" && c !== "rgba(0, 0, 0, 0)");
  const resolveOnComplete = (v) => (typeof v === "function" ? v : (v && typeof v === "object" && typeof v.onComplete === "function" ? v.onComplete : null));
  const toast = (msg, kind) => { if (typeof V9.showToast === "function") V9.showToast(msg, kind); };
  const escHtml = (s) => (typeof V9.escHtml === "function"
    ? V9.escHtml(s)
    : String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", "\"": "&quot;", "'": "&#39;" }[c])));
  const announce = (msg) => { const el = document.getElementById("v9MarkupLive"); if (el) el.textContent = String(msg || ""); };

  function ensureStyles() {
    if (document.getElementById("v9IssueMarkupStyles")) return;
    const style = document.createElement("style");
    style.id = "v9IssueMarkupStyles";
    style.textContent = "@layer views{:where(html.v9-markup-tuck #v9ProfileDrawer,#v9ProfileDrawer.is-capture-tuck){transform:translateX(110%);opacity:0;pointer-events:none;visibility:hidden;}:where(.v9-markup-dialog[open]){display:flex;flex-direction:column;gap:10px;width:min(1060px,calc(100vw - 20px));max-height:calc(100dvh - 20px);margin:auto;padding:14px;border-radius:var(--r-xl,var(--radius-card,12px));border:1px solid var(--v9-drawer-border-strong,var(--border-strong,#cbd5e1));background:var(--v9-drawer-bg,var(--v9-surface,var(--bg-surface,#ffffff)));color:var(--v9-drawer-ink,var(--text-primary,#0f172a));box-sizing:border-box;overflow:hidden;}:where(.v9-markup-dialog)::backdrop{background:var(--v9-drawer-backdrop,rgba(9,13,22,0.52));}:where(.v9-markup-head,.v9-markup-toolbar,.v9-markup-foot,.v9-markup-side-head,.v9-markup-actions){display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:8px;}:where(.v9-markup-toolbar){gap:10px 8px;}:where(.v9-markup-actions){justify-content:flex-start;gap:6px;}:where(.v9-markup-tools){box-sizing:border-box;display:inline-flex;flex-wrap:nowrap;align-items:center;gap:2px;height:28px;min-height:28px;max-height:28px;min-block-size:28px;block-size:28px;max-block-size:28px;padding:2px;border-radius:999px;background:var(--v9-drawer-subtle,var(--bg-subtle,#f1f5f9));box-shadow:inset 0 0 0 1px var(--v9-drawer-border-strong,var(--border-strong,#cbd5e1));max-width:100%;overflow:visible;flex-shrink:0;}:where(.v9-markup-title){margin:0;font-size:var(--ts-sm,14px);font-weight:700;color:var(--v9-drawer-ink,var(--text-primary,#0f172a));}:where(.v9-markup-muted,.v9-markup-live){font-size:11.5px;color:var(--v9-drawer-muted,var(--text-muted,#475569));margin:0;}:where(.v9-markup-btn){position:relative;box-sizing:border-box;display:inline-flex;align-items:center;justify-content:center;gap:4px;height:28px;min-height:28px;max-height:28px;min-block-size:28px;block-size:28px;max-block-size:28px;min-width:28px;padding:0 11px;border-radius:var(--r-pill,var(--radius-pill,999px));border:1px solid var(--v9-drawer-border-strong,var(--border-strong,#cbd5e1));background:var(--v9-drawer-bg,var(--v9-surface,var(--bg-surface,#ffffff)));color:var(--v9-drawer-ink,var(--text-primary,#0f172a));font:600 11.5px/1 inherit;white-space:nowrap;cursor:pointer;}:where(.v9-markup-tools .v9-markup-btn){box-sizing:border-box;height:24px;min-height:24px;max-height:24px;min-block-size:24px;block-size:24px;max-block-size:24px;min-width:24px;border-radius:999px;padding:0 10px;line-height:22px;border-color:transparent;background:transparent;color:var(--v9-drawer-muted,var(--text-muted,#475569));font-weight:500;}:where(.v9-markup-tools .v9-markup-btn[aria-pressed='true']){background:var(--v9-drawer-bg,var(--v9-surface,var(--bg-surface,#ffffff)));border-color:color-mix(in oklab,var(--v9-drawer-accent,var(--accent-primary,#1d4ed8)) 46%,var(--v9-drawer-border-strong,var(--border-strong,#cbd5e1)));color:var(--v9-drawer-ink,var(--text-primary,#0f172a));font-weight:600;}:where([data-theme='dark'] .v9-markup-tools .v9-markup-btn[aria-pressed='true'],[data-theme='dark-paper'] .v9-markup-tools .v9-markup-btn[aria-pressed='true']){background:color-mix(in oklab,var(--v9-drawer-accent,var(--accent-primary,#38bdf8)) 18%,var(--v9-drawer-bg,var(--v9-surface,#0f1624)));border-color:color-mix(in oklab,var(--v9-drawer-accent,var(--accent-primary,#38bdf8)) 56%,var(--v9-drawer-border-strong,var(--border-strong,#334155)));}:where(.v9-markup-btn.is-primary){background:var(--v9-drawer-accent,var(--accent-primary,#1d4ed8));color:var(--v9-drawer-accent-ink,#ffffff);border-color:var(--v9-drawer-accent,var(--accent-primary,#1d4ed8));}:where(.v9-markup-body){display:grid;grid-template-columns:minmax(0,1fr);gap:10px;min-height:0;flex:1 1 auto;overflow:auto;}@media (min-width:860px){:where(.v9-markup-body){grid-template-columns:minmax(0,1fr) 280px;}}:where(.v9-markup-stage,.v9-markup-sidebar){padding:8px;border-radius:var(--r-xl,var(--radius-card,8px));background:var(--v9-drawer-subtle,var(--bg-subtle,#f1f5f9));border:1px solid var(--v9-drawer-border,var(--border-subtle,#e2e8f0));overflow:auto;max-height:58dvh;display:flex;flex-direction:column;gap:8px;min-width:0;}:where(.v9-markup-sidebar){background:var(--v9-drawer-elevated,var(--bg-elevated,#f8fafc));}:where(.v9-markup-stage){align-items:center;justify-content:center;}:where(.v9-markup-canvas){touch-action:none;display:block;max-width:100%;max-height:55dvh;width:auto;height:auto;cursor:crosshair;user-select:none;border-radius:var(--radius-sm,6px);border:1px solid var(--v9-drawer-border-strong,var(--border-strong,#cbd5e1));background:var(--v9-drawer-bg,var(--v9-surface,var(--bg-surface,#ffffff)));}:where(.v9-markup-notes){display:flex;flex-direction:column;gap:6px;}:where(.v9-markup-note-row){display:grid;grid-template-columns:auto minmax(0,1fr) auto;align-items:center;gap:6px;}:where(.v9-markup-note-badge){padding:3px 7px;border-radius:var(--r-pill,var(--radius-pill,999px));background:var(--v9-drawer-warn-bg,#fffbeb);border:1px solid color-mix(in oklab,var(--v9-drawer-warn,#b45309) 45%,var(--v9-drawer-border,#e2e8f0));color:var(--v9-drawer-warn,#b45309);font:700 10.5px/1.1 inherit;white-space:nowrap;}:where(.v9-markup-note-input,.v9-markup-note-del){box-sizing:border-box;min-height:28px;height:28px;border-radius:var(--radius-xs,4px);border:1px solid var(--v9-drawer-border-strong,var(--border-strong,#cbd5e1));background:var(--v9-drawer-bg,var(--v9-surface,var(--bg-surface,#ffffff)));color:var(--v9-drawer-ink,var(--text-primary,#0f172a));font:400 12px/1.2 inherit;padding:0 8px;min-width:0;}:where(.v9-markup-note-del){position:relative;min-width:28px;border-radius:var(--r-pill,var(--radius-pill,999px));background:var(--v9-drawer-elevated,var(--bg-elevated,#f8fafc));color:var(--v9-drawer-muted,var(--text-muted,#475569));font-weight:600;cursor:pointer;}:where(.v9-markup-dialog button,.v9-markup-dialog input,.v9-markup-canvas):focus-visible{outline:2px solid var(--v9-drawer-accent,var(--accent-primary,#1d4ed8));outline-offset:2px;}}" +
      "@layer utilities{[data-form-factor='touch'] dialog.v9-markup-dialog .v9-markup-head .v9-markup-btn,[data-form-factor='touch'] dialog.v9-markup-dialog .v9-markup-actions .v9-markup-btn,[data-form-factor='touch'] dialog.v9-markup-dialog .v9-markup-note-del{position:relative;height:28px;min-height:28px;max-height:28px;min-block-size:28px;block-size:28px;max-block-size:28px;}@media (pointer:coarse),(max-width:767px){dialog.v9-markup-dialog .v9-markup-tools{box-sizing:border-box;height:28px;min-height:28px;max-height:28px;min-block-size:28px;block-size:28px;max-block-size:28px;padding:2px;border-radius:999px;overflow:visible;}dialog.v9-markup-dialog .v9-markup-tools .v9-markup-btn{position:relative;box-sizing:border-box;height:24px;min-height:24px;max-height:24px;min-block-size:24px;block-size:24px;max-block-size:24px;min-width:24px;border-radius:999px;padding:0 10px;line-height:22px;}dialog.v9-markup-dialog .v9-markup-head .v9-markup-btn,dialog.v9-markup-dialog .v9-markup-actions .v9-markup-btn,dialog.v9-markup-dialog .v9-markup-note-del{position:relative;height:28px;min-height:28px;max-height:28px;min-block-size:28px;block-size:28px;max-block-size:28px;}}@media (pointer:coarse){dialog.v9-markup-dialog .v9-markup-btn::after,dialog.v9-markup-dialog .v9-markup-note-del::after{content:\"\";position:absolute;inset:-10px -2px;}dialog.v9-markup-dialog .v9-markup-tools .v9-markup-btn::after{content:\"\";position:absolute;inset:-11px 0;}}}";
    (document.head || document.documentElement).appendChild(style);
  }

  function buildDialogHtml() {
    return '<div class="v9-markup-head"><h2 id="v9MarkupDialogTitle" class="v9-markup-title">Redact &amp; Annotate Screenshot</h2><button type="button" id="v9MarkupCloseBtn" class="v9-markup-btn" aria-label="Close markup editor">Close</button></div>' +
      '<div class="v9-markup-toolbar" role="toolbar" aria-label="Markup tools"><div class="v9-markup-tools">' +
      '<button type="button" class="v9-markup-btn" data-markup-tool="redact" aria-pressed="true">Redact</button><button type="button" class="v9-markup-btn" data-markup-tool="pin" aria-pressed="false">Pin</button>' +
      '<button type="button" class="v9-markup-btn" data-markup-tool="box" aria-pressed="false">Box</button><button type="button" id="v9MarkupAddPinBtn" class="v9-markup-btn">+ Add Pin</button></div>' +
      '<div class="v9-markup-actions"><button type="button" id="v9MarkupUndoBtn" class="v9-markup-btn">Undo</button><button type="button" id="v9MarkupClearBtn" class="v9-markup-btn">Clear</button></div></div>' +
      '<div id="v9MarkupLive" class="v9-markup-live" aria-live="polite">Drag to redact sensitive areas with solid #0B0D12 masking.</div>' +
      '<div class="v9-markup-body"><div class="v9-markup-stage"><canvas id="v9MarkupCanvas" class="v9-markup-canvas" tabindex="0" aria-label="Screenshot markup canvas. Drag to redact or highlight, or use Add Pin."></canvas></div>' +
      '<aside class="v9-markup-sidebar" aria-label="Pin and highlight notes"><div class="v9-markup-side-head"><strong>Pin &amp; Box Notes</strong><span id="v9MarkupSummary" class="v9-markup-muted">0 items</span></div><div id="v9MarkupPinNotes" class="v9-markup-notes"></div></aside></div>' +
      '<div class="v9-markup-foot"><span class="v9-markup-muted">Redactions overwrite pixel data permanently before export.</span><div class="v9-markup-actions"><button type="button" id="v9MarkupCancelBtn" class="v9-markup-btn">Cancel</button><button type="button" id="v9MarkupConfirmBtn" class="v9-markup-btn is-primary">Attach Masked PNG</button></div></div>';
  }

  function traceRoundRect(ctx, x, y, w, h, rad) {
    ctx.beginPath();
    if (rad > 0 && typeof ctx.roundRect === "function") { ctx.roundRect(x, y, w, h, rad); return; }
    if (rad > 0) {
      const r = Math.min(rad, w / 2, h / 2);
      ctx.moveTo(x + r, y); ctx.arcTo(x + w, y, x + w, y + h, r); ctx.arcTo(x + w, y + h, x, y + h, r);
      ctx.arcTo(x, y + h, x, y, r); ctx.arcTo(x, y, x + w, y, r); ctx.closePath();
    } else ctx.rect(x, y, w, h);
  }

  function paintElementBox(ctx, el, cs, r) {
    const rad = Math.min(parseFloat(cs.borderTopLeftRadius) || 0, r.width / 2, r.height / 2);
    if (isVisColor(cs.backgroundColor)) {
      ctx.fillStyle = cs.backgroundColor;
      if (rad > 0) { traceRoundRect(ctx, r.left, r.top, r.width, r.height, rad); ctx.fill(); } else ctx.fillRect(r.left, r.top, r.width, r.height);
    }
    const bw = parseFloat(cs.borderTopWidth) || parseFloat(cs.borderLeftWidth) || 0, bc = cs.borderTopColor || cs.borderLeftColor;
    if (bw > 0 && isVisColor(bc)) {
      ctx.strokeStyle = bc; ctx.lineWidth = Math.min(bw, 4);
      const inset = ctx.lineWidth / 2;
      if (r.width > inset * 2 && r.height > inset * 2) { traceRoundRect(ctx, r.left + inset, r.top + inset, r.width - inset * 2, r.height - inset * 2, Math.max(0, rad - inset)); ctx.stroke(); }
    }
    if (el.tagName === "CANVAS" && el.width > 0 && el.height > 0) { try { ctx.drawImage(el, r.left, r.top, r.width, r.height); } catch (_e) {} }
    else if (el.tagName === "IMG" && el.complete && el.naturalWidth > 0) {
      try {
        const src = el.currentSrc || el.src || "";
        if ((src.startsWith("data:") || src.startsWith("blob:") || new URL(src, window.location.href).origin === window.location.origin) && !src.startsWith("data:image/svg+xml")) {
          ctx.drawImage(el, r.left, r.top, r.width, r.height);
        }
      } catch (_e) {}
    }
    return rad;
  }

  function drawLineBox(ctx, text, cs, rect, vw, vh) {
    if (!rect || rect.width <= 0 || rect.height <= 0 || rect.bottom < 0 || rect.top > vh || rect.right < 0 || rect.left > vw) return;
    let out = text.replace(/\s+/g, " ");
    if (cs.textTransform === "uppercase") out = out.toUpperCase(); else if (cs.textTransform === "lowercase") out = out.toLowerCase();
    if (!out) return;
    ctx.font = [cs.fontStyle || "normal", cs.fontWeight || "400", cs.fontSize || "13px", cs.fontFamily || "sans-serif"].join(" ");
    ctx.fillStyle = isVisColor(cs.color) ? cs.color : "#E6EDF3";
    ctx.textBaseline = "middle"; ctx.textAlign = "left";
    ctx.fillText(out, rect.left, rect.top + rect.height * 0.5);
  }

  function paintTextNode(ctx, node, cs, range, vw, vh) {
    const raw = node.nodeValue || "";
    let a = 0, b = raw.length;
    while (a < b && /\s/.test(raw[a])) a += 1;
    while (b > a && /\s/.test(raw[b - 1])) b -= 1;
    if (a >= b) return;
    if (!range) { const pr = node.parentElement?.getBoundingClientRect?.(); if (pr) drawLineBox(ctx, raw.slice(a, b), cs, pr, vw, vh); return; }
    range.setStart(node, a); range.setEnd(node, b);
    const rects = range.getClientRects();
    if (!rects.length) return;
    if (rects.length === 1) { drawLineBox(ctx, raw.slice(a, b), cs, rects[0], vw, vh); return; }
    for (let pos = a, guard = 0; pos < b && guard < 64; guard += 1) {
      while (pos < b && /\s/.test(raw[pos])) pos += 1;
      if (pos >= b) break;
      let lo = pos + 1, hi = b, best = pos + 1;
      while (lo <= hi) {
        const mid = (lo + hi) >> 1;
        range.setStart(node, pos); range.setEnd(node, mid);
        if (range.getClientRects().length <= 1) { best = mid; lo = mid + 1; } else hi = mid - 1;
      }
      let end = best;
      while (end > pos && /\s/.test(raw[end - 1])) end -= 1;
      range.setStart(node, pos); range.setEnd(node, Math.max(pos + 1, end));
      drawLineBox(ctx, raw.slice(pos, Math.max(pos + 1, end)), cs, range.getClientRects()[0], vw, vh);
      pos = best;
    }
  }

  const svgDim = (el, a, ref, fb = 0) => { const s = el.getAttribute(a); if (!s) return fb; const v = parseFloat(s); return Number.isFinite(v) ? (/%/.test(s) ? (v / 100) * ref : v) : fb; };
  const numOr = (s, fb) => { const n = parseFloat(s); return Number.isFinite(n) ? n : fb; };
  function isRotatedTransform(tf) {
    if (!tf || tf === "none") return false;
    const m = /^matrix\(([^)]+)\)/.exec(tf), m3 = !m && /^matrix3d\(([^)]+)\)/.exec(tf);
    if (m) { const p = m[1].split(",").map(Number); return Math.abs(p[1] || 0) > 1e-4 || Math.abs(p[2] || 0) > 1e-4; }
    if (m3) { const p = m3[1].split(",").map(Number); return Math.abs(p[1] || 0) > 1e-4 || Math.abs(p[2] || 0) > 1e-4 || Math.abs(p[4] || 0) > 1e-4 || Math.abs(p[6] || 0) > 1e-4; }
    return /rotate|skew/i.test(tf);
  }
  function resolveSvgPaint(raw, cs, inhCol) {
    const s = String(raw || "").trim();
    if (!s || s === "none" || s === "transparent" || s === "rgba(0, 0, 0, 0)" || s.startsWith("url(")) return "";
    return /^currentcolor$/i.test(s) ? (isVisColor(cs.color) ? cs.color : inhCol || "") : s;
  }
  function drawSvgStyled(ctx, node, ncs, fCol, sCol, sw, tag, p2) {
    const fo = clamp(numOr(ncs.fillOpacity || node.getAttribute("fill-opacity"), 1), 0, 1), so = clamp(numOr(ncs.strokeOpacity || node.getAttribute("stroke-opacity"), 1), 0, 1);
    if (fCol && fo > 0.01 && tag !== "line") { ctx.save(); if (fo < 1) ctx.globalAlpha *= fo; ctx.fillStyle = fCol; const rule = ncs.fillRule === "evenodd" ? "evenodd" : "nonzero"; if (p2) ctx.fill(p2, rule); else ctx.fill(rule); ctx.restore(); }
    if (!sCol || sw <= 0 || so <= 0.01) return;
    ctx.save(); if (so < 1) ctx.globalAlpha *= so; ctx.strokeStyle = sCol; ctx.lineWidth = sw;
    if (ncs.strokeLinecap) ctx.lineCap = ncs.strokeLinecap; if (ncs.strokeLinejoin) ctx.lineJoin = ncs.strokeLinejoin;
    const dash = ncs.strokeDasharray && ncs.strokeDasharray !== "none" ? ncs.strokeDasharray : (node.getAttribute("stroke-dasharray") || "");
    if (dash && dash !== "none") { const arr = dash.split(/[\s,]+/).map(Number).filter((n) => Number.isFinite(n) && n >= 0); if (arr.length) ctx.setLineDash(arr); }
    if (p2) ctx.stroke(p2); else ctx.stroke(); ctx.restore();
  }
  function paintSvgShape(ctx, node, inh, scaleMin) {
    if (!node || node.nodeType !== 1) return;
    const tag = (node.tagName || "").toLowerCase();
    if (/^(defs|style|script|title|desc|metadata|clippath|mask|pattern|lineargradient|radialgradient|text|tspan)$/.test(tag) || node.hasAttribute?.("hidden") || node.classList?.contains("hidden")) return;
    const ncs = getComputedStyle(node), op = parseFloat(ncs.opacity || "1");
    if (ncs.display === "none" || ncs.visibility === "hidden" || op <= 0.01) return;
    ctx.save(); if (op < 1) ctx.globalAlpha *= op;
    const baseTf = node.transform?.baseVal;
    if (baseTf?.numberOfItems > 0) { const m = baseTf.consolidate()?.matrix; if (m) ctx.transform(m.a, m.b, m.c, m.d, m.e, m.f); }
    else if (ncs.transform && ncs.transform !== "none" && typeof DOMMatrix === "function") { try { const dm = new DOMMatrix(ncs.transform); ctx.transform(dm.a, dm.b, dm.c, dm.d, dm.e, dm.f); } catch (_e) {} }
    const col = isVisColor(ncs.color) ? ncs.color : inh.color, fRaw = ncs.fill || node.getAttribute("fill") || inh.fill, sRaw = ncs.stroke || node.getAttribute("stroke") || inh.stroke, swRaw = numOr(ncs.strokeWidth || node.getAttribute("stroke-width") || inh.sw, 1), sw = ncs.vectorEffect === "non-scaling-stroke" ? swRaw / Math.max(0.01, scaleMin) : swRaw;
    if (tag === "g" || tag === "a" || tag === "svg") { for (const c of node.children) paintSvgShape(ctx, c, { color: col, fill: fRaw, stroke: sRaw, sw: String(sw), vw: inh.vw, vh: inh.vh }, scaleMin); ctx.restore(); return; }
    const fCol = resolveSvgPaint(fRaw, ncs, col), sCol = resolveSvgPaint(sRaw, ncs, col);
    let ok = false;
    if (tag === "rect") { const w = svgDim(node, "width", inh.vw), h = svgDim(node, "height", inh.vh); if (w > 0 && h > 0) { traceRoundRect(ctx, svgDim(node, "x", inh.vw), svgDim(node, "y", inh.vh), w, h, svgDim(node, "rx", inh.vw) || svgDim(node, "ry", inh.vh)); ok = true; } }
    else if (tag === "line") { ctx.beginPath(); ctx.moveTo(svgDim(node, "x1", inh.vw), svgDim(node, "y1", inh.vh)); ctx.lineTo(svgDim(node, "x2", inh.vw), svgDim(node, "y2", inh.vh)); ok = true; }
    else if (tag === "circle") { const cr = svgDim(node, "r", inh.vw); if (cr > 0) { ctx.beginPath(); ctx.arc(svgDim(node, "cx", inh.vw), svgDim(node, "cy", inh.vh), cr, 0, Math.PI * 2); ok = true; } }
    else if (tag === "ellipse") { const rx = svgDim(node, "rx", inh.vw), ry = svgDim(node, "ry", inh.vh); if (rx > 0 && ry > 0) { ctx.beginPath(); ctx.ellipse(svgDim(node, "cx", inh.vw), svgDim(node, "cy", inh.vh), rx, ry, 0, 0, Math.PI * 2); ok = true; } }
    else if (tag === "polyline" || tag === "polygon") { const pts = (node.getAttribute("points") || "").trim().split(/[\s,]+/).map(Number).filter(Number.isFinite); if (pts.length >= 4) { ctx.beginPath(); ctx.moveTo(pts[0], pts[1]); for (let i = 2; i + 1 < pts.length; i += 2) ctx.lineTo(pts[i], pts[i + 1]); if (tag === "polygon") ctx.closePath(); ok = true; } }
    else if (tag === "path") { const d = node.getAttribute("d"); if (d && typeof Path2D === "function") { try { drawSvgStyled(ctx, node, ncs, fCol, sCol, sw, tag, new Path2D(d)); } catch (_e) {} } }
    if (ok) drawSvgStyled(ctx, node, ncs, fCol, sCol, sw, tag, null);
    ctx.restore();
  }
  function paintSvgElement(ctx, svgEl, cs, r) {
    const vbRaw = (svgEl.getAttribute("viewBox") || "").trim().split(/[\s,]+/).map(Number), vbBase = svgEl.viewBox?.baseVal;
    let [vx, vy, vw, vh] = vbRaw.length === 4 && vbRaw.every(Number.isFinite) && vbRaw[2] > 0 && vbRaw[3] > 0 ? vbRaw : (vbBase?.width > 0 && vbBase?.height > 0 ? [vbBase.x, vbBase.y, vbBase.width, vbBase.height] : [0, 0, svgDim(svgEl, "width", r.width, r.width) || r.width, svgDim(svgEl, "height", r.height, r.height) || r.height]);
    if (vw <= 0 || vh <= 0) return;
    let sx = r.width / vw, sy = r.height / vh, ox = r.left - vx * sx, oy = r.top - vy * sy;
    if ((svgEl.getAttribute("preserveAspectRatio") || "").trim() !== "none") { const s = Math.min(sx, sy); sx = s; sy = s; ox = r.left + (r.width - vw * s) / 2 - vx * s; oy = r.top + (r.height - vh * s) / 2 - vy * s; }
    ctx.save(); ctx.translate(ox, oy); ctx.scale(sx, sy);
    const inh = { color: isVisColor(cs.color) ? cs.color : "#E6EDF3", fill: cs.fill || svgEl.getAttribute("fill") || "", stroke: cs.stroke || svgEl.getAttribute("stroke") || "", sw: cs.strokeWidth || svgEl.getAttribute("stroke-width") || "1", vw, vh };
    for (const child of svgEl.children) paintSvgShape(ctx, child, inh, Math.min(sx, sy));
    ctx.restore();
  }
  function walkNode(ctx, el, range, vw, vh, skipText) {
    if (!el || el.nodeType !== 1 || el.id === "v9ProfileDrawer" || el.id === "v9IssueMarkupDialog") return;
    const tag = (el.tagName || "").toUpperCase();
    if (tag === "SCRIPT" || tag === "STYLE" || tag === "NOSCRIPT" || tag === "TEMPLATE" || tag === "DIALOG" || el.hasAttribute?.("hidden") || el.classList?.contains("hidden")) return;
    const cs = getComputedStyle(el), op = parseFloat(cs.opacity || "1");
    if (cs.display === "none" || cs.visibility === "hidden" || op <= 0.01) return;
    const r = el.getBoundingClientRect(), isContents = cs.display === "contents", clips = cs.overflow === "hidden" || cs.overflow === "clip" || cs.overflowX === "hidden" || cs.overflowY === "hidden";
    if ((!isContents && (r.width <= 0 || r.height <= 0)) || (!isContents && clips && (r.bottom < 0 || r.top > vh || r.right < 0 || r.left > vw))) return;
    ctx.save(); if (op < 1) ctx.globalAlpha *= op;
    const rad = isContents ? 0 : paintElementBox(ctx, el, cs, r);
    if (!isContents && clips) { traceRoundRect(ctx, r.left, r.top, r.width, r.height, rad); ctx.clip(); }
    if (tag === "SVG") { paintSvgElement(ctx, el, cs, r); ctx.restore(); return; }
    const skipRot = Boolean(skipText) || isRotatedTransform(cs.transform) || /^(vertical|sideways)/i.test(cs.writingMode || "");
    if (!skipRot && (tag === "INPUT" || tag === "TEXTAREA") && el.type !== "hidden") {
      const val = el.type === "password" ? "*".repeat((el.value || "").length) : (el.value || el.placeholder || "");
      if (val) drawLineBox(ctx, val, cs, { left: r.left + 8, top: r.top, width: Math.max(1, r.width - 16), height: r.height }, vw, vh);
    }
    for (const child of el.childNodes) {
      if (child.nodeType === 1) walkNode(ctx, child, range, vw, vh, skipRot);
      else if (!skipRot && child.nodeType === 3 && child.nodeValue && child.nodeValue.trim()) paintTextNode(ctx, child, cs, range, vw, vh);
    }
    ctx.restore();
  }

  function snapshotViewportToCanvas() {
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    const vw = Math.max(1, window.innerWidth || document.documentElement?.clientWidth || 1280);
    const vh = Math.max(1, window.innerHeight || document.documentElement?.clientHeight || 800);
    const canvas = document.createElement("canvas");
    canvas.width = Math.round(vw * dpr); canvas.height = Math.round(vh * dpr);
    const ctx = canvas.getContext("2d");
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    const rootCs = getComputedStyle(document.documentElement), bodyCs = document.body ? getComputedStyle(document.body) : null;
    ctx.fillStyle = rootCs.getPropertyValue("--surface-0").trim() || (isVisColor(bodyCs?.backgroundColor) ? bodyCs.backgroundColor : isVisColor(rootCs.backgroundColor) ? rootCs.backgroundColor : REDACT_COLOR);
    ctx.fillRect(0, 0, vw, vh);
    const rawRoots = Array.from(document.querySelectorAll("main, header, .v9-shell, .va-topbar, .v9-view.active"));
    const topRoots = rawRoots.length ? rawRoots.filter((el) => !rawRoots.some((other) => other !== el && other.contains(el))) : (document.body ? Array.from(document.body.children) : []);
    const range = typeof document.createRange === "function" ? document.createRange() : null;
    for (const root of topRoots) walkNode(ctx, root, range, vw, vh);
    return canvas;
  }

  function resolveAnnotRect(ann, W, H) {
    const rw = ann.w ?? ann.width ?? 0, rh = ann.h ?? ann.height ?? 0;
    const isPx = ann.unit === "px" || ann.x > 1 || ann.y > 1 || rw > 1 || rh > 1;
    const x1 = clamp(isPx ? Math.floor(ann.x) : Math.floor(ann.x * W), 0, W), y1 = clamp(isPx ? Math.floor(ann.y) : Math.floor(ann.y * H), 0, H);
    const x2 = clamp(isPx ? Math.ceil(ann.x + rw) : Math.ceil((ann.x + rw) * W), 0, W), y2 = clamp(isPx ? Math.ceil(ann.y + rh) : Math.ceil((ann.y + rh) * H), 0, H);
    return { x: x1, y: y1, w: Math.max(0, x2 - x1), h: Math.max(0, y2 - y1) };
  }

  function paintPinBadge(ctx, cx, cy, text, k, isBoxTag) {
    const r = Math.round(13 * k);
    ctx.save(); ctx.font = `700 ${Math.round(12 * k)}px sans-serif`;
    const bw = isBoxTag ? Math.max(r * 2, Math.ceil((ctx.measureText?.(text)?.width || 18) + 12 * k)) : r * 2;
    if (isBoxTag) traceRoundRect(ctx, cx - bw / 2, cy - r, bw, r * 2, 6 * k); else { ctx.beginPath(); ctx.arc(cx, cy, r, 0, Math.PI * 2); }
    ctx.fillStyle = MARKER_COLOR; ctx.fill();
    ctx.lineWidth = Math.max(1.5, 2 * k); ctx.strokeStyle = MARKER_TEXT; ctx.stroke();
    if (typeof ctx.fillText === "function") { ctx.fillStyle = MARKER_TEXT; ctx.textAlign = "center"; ctx.textBaseline = "middle"; ctx.fillText(text, cx, cy); }
    ctx.restore();
  }

  function paintAnnotations(ctx, W, H, annotations, isPreview) {
    const list = Array.isArray(annotations) ? annotations : [];
    for (const ann of list) {
      if (ann?.type !== "redact") continue;
      const b = resolveAnnotRect(ann, W, H);
      if (b.w <= 0 || b.h <= 0) continue;
      ctx.save(); ctx.globalAlpha = 1; ctx.globalCompositeOperation = "source-over"; ctx.fillStyle = REDACT_COLOR; ctx.fillRect(b.x, b.y, b.w, b.h);
      if (isPreview) { ctx.setLineDash?.([5, 4]); ctx.strokeStyle = "rgba(148, 163, 184, 0.72)"; ctx.lineWidth = 1.5; ctx.strokeRect(b.x + 1, b.y + 1, Math.max(0, b.w - 2), Math.max(0, b.h - 2)); }
      ctx.restore();
    }
    const k = clamp(Math.min(W, H) / 720, 0.85, 2.2);
    let num = 0;
    for (const ann of list) {
      if (ann?.type !== "box" && ann?.type !== "pin") continue;
      num += 1;
      if (ann.type === "box") {
        const b = resolveAnnotRect(ann, W, H);
        ctx.save(); ctx.fillStyle = "rgba(245, 158, 11, 0.12)"; ctx.fillRect(b.x, b.y, b.w, b.h);
        ctx.strokeStyle = "rgba(11, 13, 18, 0.78)"; ctx.lineWidth = 4 * k; ctx.strokeRect(b.x, b.y, b.w, b.h);
        ctx.strokeStyle = MARKER_COLOR; ctx.lineWidth = 2 * k; ctx.strokeRect(b.x, b.y, b.w, b.h); ctx.restore();
        paintPinBadge(ctx, clamp(b.x + 16 * k, 16 * k, W - 16 * k), clamp(b.y, 14 * k, H - 14 * k), "#" + num, k, true);
      } else {
        const isPx = ann.unit === "px" || ann.x > 1 || ann.y > 1;
        paintPinBadge(ctx, clamp(isPx ? ann.x : ann.x * W, 14 * k, W - 14 * k), clamp(isPx ? ann.y : ann.y * H, 14 * k, H - 14 * k), String(num), k, false);
      }
    }
  }

  function flattenCanvasBuffer(sourceCanvas, annotations) {
    if (!sourceCanvas || !sourceCanvas.width || !sourceCanvas.height) throw new Error("Missing source canvas");
    const out = (sourceCanvas.ownerDocument || document).createElement("canvas");
    out.width = sourceCanvas.width; out.height = sourceCanvas.height;
    out.getContext("2d").drawImage(sourceCanvas, 0, 0, out.width, out.height);
    paintAnnotations(out.getContext("2d"), out.width, out.height, annotations, false);
    return out;
  }

  function renderPreview() {
    const canvas = document.getElementById("v9MarkupCanvas");
    if (!canvas || !state.sourceCanvas) return;
    if (canvas.width !== state.sourceCanvas.width || canvas.height !== state.sourceCanvas.height) { canvas.width = state.sourceCanvas.width; canvas.height = state.sourceCanvas.height; }
    const ctx = canvas.getContext("2d");
    ctx.clearRect(0, 0, canvas.width, canvas.height); ctx.drawImage(state.sourceCanvas, 0, 0, canvas.width, canvas.height);
    paintAnnotations(ctx, canvas.width, canvas.height, state.drag?.preview ? [...state.annotations, state.drag.preview] : state.annotations, true);
  }

  function renderPinNotes(focusIdx) {
    const wrap = document.getElementById("v9MarkupPinNotes"), sum = document.getElementById("v9MarkupSummary");
    const newRedacts = state.annotations.filter((a) => a.type === "redact").length, redacts = (Number(state.baseRedactionCount) || 0) + newRedacts, notesN = state.annotations.length - newRedacts;
    if (sum) sum.textContent = `${redacts} ${redacts === 1 ? "redaction" : "redactions"}, ${notesN} ${notesN === 1 ? "note" : "notes"}`;
    if (!wrap) return;
    const rows = [];
    let num = 0;
    state.annotations.forEach((ann, idx) => {
      if (ann.type !== "pin" && ann.type !== "box") return;
      const tag = (ann.type === "box" ? "Box #" : "Pin #") + (++num);
      rows.push(`<div class="v9-markup-note-row" data-ann-index="${idx}"><span class="v9-markup-note-badge">${escHtml(tag)}</span><input type="text" class="v9-markup-note-input" data-note-index="${idx}" value="${escHtml(ann.note || "")}" placeholder="${escHtml(tag + " note")}" aria-label="${escHtml(tag + " description")}" maxlength="180"><button type="button" class="v9-markup-note-del" data-del-index="${idx}" aria-label="${escHtml("Delete " + tag)}">Del</button></div>`);
    });
    wrap.innerHTML = rows.length ? rows.join("") : '<p class="v9-markup-muted">Add a Pin or Box to annotate details.</p>';
    if (typeof focusIdx === "number") wrap.querySelector(`[data-note-index="${focusIdx}"]`)?.focus?.();
  }

  function setTool(tool) {
    if (!["redact", "pin", "box"].includes(tool)) return;
    state.tool = tool;
    document.querySelectorAll("#v9IssueMarkupDialog [data-markup-tool]").forEach((b) => b.setAttribute("aria-pressed", String(b.getAttribute("data-markup-tool") === tool)));
    announce({ redact: "Redact tool active: drag to permanently cover sensitive text with #0B0D12.", pin: "Pin tool active: tap or drag to place a numbered pin.", box: "Box tool active: drag or tap to place a numbered highlight box." }[tool]);
  }
  function addPinAt(x, y, focusInput) {
    const idx = state.annotations.length;
    state.annotations.push({ id: state.nextId++, type: "pin", x: clamp(x, 0.02, 0.98), y: clamp(y, 0.02, 0.98), note: "" });
    renderPreview(); renderPinNotes(focusInput ? idx : undefined);
    announce(`Added Pin #${state.annotations.filter((a) => a.type === "pin" || a.type === "box").length}.`);
  }
  function undo() {
    if (!state.annotations.length) return;
    state.annotations.pop(); renderPreview(); renderPinNotes();
    announce(`Undid last annotation. ${state.annotations.length} remaining.`);
  }
  function purgeSourceCanvas() {
    if (state.sourceCanvas) { try { state.sourceCanvas.getContext?.("2d")?.clearRect?.(0, 0, state.sourceCanvas.width, state.sourceCanvas.height); state.sourceCanvas.width = 0; state.sourceCanvas.height = 0; } catch (_e) {} }
    state.sourceCanvas = null;
    const prev = document.getElementById("v9MarkupCanvas");
    if (prev) { try { prev.getContext?.("2d")?.clearRect?.(0, 0, prev.width, prev.height); prev.width = 0; prev.height = 0; } catch (_e) {} }
  }
  function closeDialog() {
    purgeSourceCanvas(); state.annotations = []; state.drag = null; state.onComplete = null;
    const dlg = document.getElementById("v9IssueMarkupDialog");
    if (dlg?.open) dlg.close?.(); else dlg?.removeAttribute?.("open");
  }
  const eventToNorm = (c, e) => { const r = c.getBoundingClientRect(); return { x: clamp((e.clientX - r.left) / Math.max(1, r.width), 0, 1), y: clamp((e.clientY - r.top) / Math.max(1, r.height), 0, 1), px: e.clientX - r.left, py: e.clientY - r.top }; };
  const buildDragPreview = (s, c, t) => t === "pin" ? { id: -1, type: "pin", x: c.x, y: c.y, note: "" } : { id: -1, type: t, x: Math.min(s.x, c.x), y: Math.min(s.y, c.y), w: Math.abs(c.x - s.x), h: Math.abs(c.y - s.y), note: "" };

  function onPointerDown(e) {
    if (e.button !== 0 || !state.sourceCanvas) return;
    try { e.currentTarget.setPointerCapture?.(e.pointerId); } catch (_e) {}
    const pt = eventToNorm(e.currentTarget, e);
    state.drag = { pointerId: e.pointerId, start: pt, preview: buildDragPreview(pt, pt, state.tool) };
    renderPreview();
  }
  function onPointerMove(e) {
    if (!state.drag || state.drag.pointerId !== e.pointerId) return;
    state.drag.preview = buildDragPreview(state.drag.start, eventToNorm(e.currentTarget, e), state.tool);
    renderPreview();
  }
  function onPointerUp(e) {
    if (!state.drag || state.drag.pointerId !== e.pointerId) return;
    const canvas = e.currentTarget, start = state.drag.start, cur = eventToNorm(canvas, e);
    state.drag = null;
    try { if (canvas.hasPointerCapture?.(e.pointerId)) canvas.releasePointerCapture(e.pointerId); } catch (_e) {}
    const movedPx = Math.hypot(cur.px - start.px, cur.py - start.py);
    if (state.tool === "pin") { addPinAt(cur.x, cur.y, false); return; }
    if (state.tool === "box") {
      const tap = movedPx < DRAG_THRESHOLD_PX, bw = tap ? 0.12 : Math.max(0.015, Math.abs(cur.x - start.x)), bh = tap ? 0.08 : Math.max(0.015, Math.abs(cur.y - start.y));
      state.annotations.push({ id: state.nextId++, type: "box", x: tap ? clamp(cur.x - bw / 2, 0, 1 - bw) : Math.min(start.x, cur.x), y: tap ? clamp(cur.y - bh / 2, 0, 1 - bh) : Math.min(start.y, cur.y), w: bw, h: bh, note: "" });
      renderPreview(); renderPinNotes(); announce(`Added Box #${state.annotations.filter((a) => a.type === "pin" || a.type === "box").length}.`);
      return;
    }
    if (movedPx < 6) { renderPreview(); announce("Drag across an area to redact sensitive content."); return; }
    state.annotations.push({ id: state.nextId++, type: "redact", x: Math.min(start.x, cur.x), y: Math.min(start.y, cur.y), w: Math.max(0.01, Math.abs(cur.x - start.x)), h: Math.max(0.01, Math.abs(cur.y - start.y)) });
    renderPreview(); renderPinNotes(); announce(`Added redaction box. Total redactions: ${state.annotations.filter((a) => a.type === "redact").length}.`);
  }

  async function flattenAndExport() {
    if (state.exporting || !state.sourceCanvas) return null;
    state.exporting = true;
    const cb = state.onComplete, anns = state.annotations.slice(), priorRedacts = Number(state.baseRedactionCount) || 0;
    const newRedacts = anns.filter((a) => a.type === "redact"), editableAnns = anns.filter((a) => a.type !== "redact").map((a) => ({ ...a }));
    try {
      const exportCanvas = flattenCanvasBuffer(state.sourceCanvas, anns);
      const preBaseUrl = newRedacts.length === anns.length ? "" : flattenCanvasBuffer(state.sourceCanvas, newRedacts).toDataURL("image/png");
      purgeSourceCanvas();
      let blob = await new Promise((res) => (typeof exportCanvas.toBlob === "function" ? exportCanvas.toBlob((b) => res(b), "image/png") : res(null)));
      const pngDataUrl = blob && typeof FileReader !== "undefined"
        ? await new Promise((res, rej) => { const fr = new FileReader(); fr.onload = () => res(String(fr.result || "")); fr.onerror = () => rej(new Error("Blob read failed")); fr.readAsDataURL(blob); })
        : exportCanvas.toDataURL("image/png");
      if (!blob && pngDataUrl && typeof Blob === "function" && typeof atob === "function") {
        const raw = atob(pngDataUrl.split(",")[1] || ""), bytes = new Uint8Array(raw.length);
        for (let i = 0; i < raw.length; i += 1) bytes[i] = raw.charCodeAt(i);
        blob = new Blob([bytes], { type: "image/png" });
      }
      const pins = [];
      let num = 0;
      for (const ann of anns) {
        if (ann.type !== "pin" && ann.type !== "box") continue;
        num += 1; const isBox = ann.type === "box";
        pins.push({ number: num, label: (isBox ? "Box #" : "Pin #") + num, note: String(ann.note || "").trim(), x: Number((isBox ? ann.x + ann.w / 2 : ann.x).toFixed(4)), y: Number((isBox ? ann.y + ann.h / 2 : ann.y).toFixed(4)) });
      }
      const payload = { pngBase64: pngDataUrl.replace(/^data:image\/png;base64,/, ""), pngDataUrl, baseDataUrl: preBaseUrl || pngDataUrl, annotations: editableAnns, width: exportCanvas.width, height: exportCanvas.height, redactionCount: priorRedacts + newRedacts.length, pins, blob };
      closeDialog();
      if (typeof cb === "function") cb(payload);
      return payload;
    } finally { state.exporting = false; }
  }

  function bindDialogEvents(dlg) {
    if (dlg.dataset.v9MarkupBound === "1") return;
    dlg.dataset.v9MarkupBound = "1";
    const isOutsideDlg = (e) => { if (e.target !== dlg) return false; const r = dlg.getBoundingClientRect(); return e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom; };
    dlg.addEventListener("pointerdown", (e) => { state.backdropDown = e.button === 0 && isOutsideDlg(e); });
    dlg.addEventListener("pointerup", (e) => { const hit = state.backdropDown && e.button === 0 && isOutsideDlg(e); state.backdropDown = false; if (hit) closeDialog(); });
    dlg.addEventListener("pointercancel", () => { state.backdropDown = false; });
    dlg.addEventListener("close", () => { if (!state.exporting && state.sourceCanvas) closeDialog(); });
    dlg.addEventListener("keydown", (e) => {
      const inInput = e.target && (e.target.tagName === "INPUT" || e.target.tagName === "TEXTAREA");
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "z") { e.preventDefault(); undo(); return; }
      if (!inInput && (e.key === "Delete" || e.key === "Backspace")) { e.preventDefault(); undo(); return; }
      if (!inInput && !e.ctrlKey && !e.metaKey && !e.altKey) {
        const map = { r: "redact", p: "pin", b: "box" };
        if (map[e.key.toLowerCase()]) setTool(map[e.key.toLowerCase()]);
      }
    });
    dlg.querySelectorAll("[data-markup-tool]").forEach((b) => b.addEventListener("click", () => setTool(b.getAttribute("data-markup-tool"))));
    [["#v9MarkupAddPinBtn", () => { const n = state.annotations.filter((a) => a.type === "pin" || a.type === "box").length; addPinAt(0.5 + ((n % 5) - 2) * 0.06, 0.5 + ((Math.floor(n / 5) % 3) - 1) * 0.06, true); }],
     ["#v9MarkupUndoBtn", undo], ["#v9MarkupCloseBtn", closeDialog], ["#v9MarkupCancelBtn", closeDialog], ["#v9MarkupConfirmBtn", () => { flattenAndExport(); }],
     ["#v9MarkupClearBtn", () => { state.annotations = []; state.drag = null; renderPreview(); renderPinNotes(); announce("Cleared all annotations."); }]].forEach(([sel, fn]) => dlg.querySelector(sel)?.addEventListener("click", fn));
    const notes = dlg.querySelector("#v9MarkupPinNotes"), canvas = dlg.querySelector("#v9MarkupCanvas");
    notes?.addEventListener("input", (e) => { const i = Number(e.target?.getAttribute?.("data-note-index")); if (Number.isInteger(i) && state.annotations[i]) state.annotations[i].note = e.target.value; });
    notes?.addEventListener("click", (e) => {
      const idx = Number(e.target?.closest?.("[data-del-index]")?.getAttribute?.("data-del-index"));
      if (Number.isInteger(idx) && state.annotations[idx]) { state.annotations.splice(idx, 1); renderPreview(); renderPinNotes(); announce("Removed annotation."); }
    });
    if (canvas) {
      [["pointerdown", onPointerDown], ["pointermove", onPointerMove], ["pointerup", onPointerUp], ["pointercancel", (e) => { if (state.drag?.pointerId === e.pointerId) { state.drag = null; renderPreview(); } }]].forEach(([ev, fn]) => canvas.addEventListener(ev, fn));
    }
  }

  function openWithCanvas(canvas, onCompleteOrOpts, initState) {
    purgeSourceCanvas(); state.sourceCanvas = canvas; state.drag = null;
    state.annotations = Array.isArray(initState?.annotations) ? initState.annotations.map((a) => ({ ...a })) : [];
    state.baseRedactionCount = Number(initState?.baseRedactionCount) || 0;
    state.onComplete = resolveOnComplete(onCompleteOrOpts);
    ensureStyles();
    let dlg = document.getElementById("v9IssueMarkupDialog");
    if (!dlg) {
      dlg = document.createElement("dialog");
      dlg.id = "v9IssueMarkupDialog"; dlg.className = "v9-dialog v9-markup-dialog";
      dlg.setAttribute("closedby", "any"); dlg.setAttribute("aria-labelledby", "v9MarkupDialogTitle");
      document.body.appendChild(dlg);
    }
    if (!dlg.getAttribute("closedby")) dlg.setAttribute("closedby", "any");
    if (!dlg.querySelector("#v9MarkupCanvas")) dlg.innerHTML = buildDialogHtml();
    bindDialogEvents(dlg); setTool("redact"); renderPreview(); renderPinNotes();
    if (!dlg.open) { if (typeof dlg.showModal === "function") dlg.showModal(); else dlg.setAttribute("open", ""); }
    return true;
  }

  async function captureAndTagScreen(onCompleteOrOpts) {
    const drawer = document.getElementById("v9ProfileDrawer"), root = document.documentElement;
    const savedX = window.scrollX || 0, savedY = window.scrollY || 0;
    const hadDrawer = Boolean(drawer?.classList.contains("is-capture-tuck")), hadRoot = Boolean(root?.classList.contains("v9-markup-tuck"));
    const raf = typeof requestAnimationFrame === "function" ? requestAnimationFrame : (fn) => setTimeout(fn, 16);
    let canvas = null;
    try {
      drawer?.classList.add("is-capture-tuck"); root?.classList.add("v9-markup-tuck");
      await new Promise((res) => raf(() => raf(res)));
      canvas = snapshotViewportToCanvas();
    } catch (_err) { toast("Unable to capture screen viewport.", "error"); return false; }
    finally {
      if (!hadDrawer) drawer?.classList.remove("is-capture-tuck");
      if (!hadRoot) root?.classList.remove("v9-markup-tuck");
      if ((window.scrollX || 0) !== savedX || (window.scrollY || 0) !== savedY) window.scrollTo?.(savedX, savedY);
    }
    return openWithCanvas(canvas, onCompleteOrOpts);
  }

  function sourceToCanvas(src, natW, natH) {
    const scale = Math.min(1, MAX_WORK_DIM / Math.max(natW || 1, natH || 1));
    const w = Math.max(1, Math.round((natW || 1) * scale)), h = Math.max(1, Math.round((natH || 1) * scale));
    const c = document.createElement("canvas"); c.width = w; c.height = h;
    c.getContext("2d").drawImage(src, 0, 0, w, h); return c;
  }

  async function loadImageUrlToCanvas(url) {
    const img = await new Promise((res, rej) => { const el = new Image(); el.onload = () => res(el); el.onerror = () => rej(new Error("Image decode failed")); el.src = url; });
    return sourceToCanvas(img, img.naturalWidth || img.width, img.naturalHeight || img.height);
  }

  async function attachAndTagFile(file, onCompleteOrOpts) {
    if (!file) return false;
    const mimeOk = ALLOWED_MIMES.has(file.type) || (!file.type && /\.(png|jpe?g|webp)$/i.test(String(file.name || "")));
    if (!mimeOk) { toast("Only PNG, JPEG, or WebP images are allowed.", "error"); return false; }
    if (file.size > MAX_FILE_BYTES) { toast("Image exceeds 8 MB maximum size.", "error"); return false; }
    let bmp = null;
    try {
      if (typeof createImageBitmap === "function") { try { bmp = await createImageBitmap(file); } catch (_e) {} }
      if (bmp) return openWithCanvas(sourceToCanvas(bmp, bmp.width, bmp.height), onCompleteOrOpts);
      const url = URL.createObjectURL(file);
      try { return openWithCanvas(await loadImageUrlToCanvas(url), onCompleteOrOpts); } finally { URL.revokeObjectURL(url); }
    } catch (_err) { toast("Failed to decode image file.", "error"); return false; }
    finally { bmp?.close?.(); }
  }

  async function reopenMarkup(staged, onCompleteOrOpts) {
    const url = String(staged?.baseDataUrl || staged?.dataUrl || "").trim();
    if (!url) return false;
    try {
      const initState = staged?.baseDataUrl ? { annotations: Array.isArray(staged.annotations) ? staged.annotations : [], baseRedactionCount: Number(staged.redactedCount) || 0 } : { annotations: [], baseRedactionCount: 0 };
      return openWithCanvas(await loadImageUrlToCanvas(url), onCompleteOrOpts, initState);
    } catch (_err) { toast("Failed to reopen attached screenshot.", "error"); return false; }
  }

  const api = { captureAndTagScreen, attachAndTagFile, reopenMarkup, flattenAndExport, flattenCanvasBuffer, snapshotViewportToCanvas, openWithCanvas, close: closeDialog };
  V9.IssueMarkup = api;
  if (window.V9 && window.V9 !== V9) window.V9.IssueMarkup = api;
})();
