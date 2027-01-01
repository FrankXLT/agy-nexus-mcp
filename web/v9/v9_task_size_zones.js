/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 -- Task-Size Friction Zones, Hatch Defs & Safe Tooltips */
(function () {
  "use strict";

  var ns = (window.AgyV9 = window.AgyV9 || {});
  var SVG_NS = "http://www.w3.org/2000/svg";
  var DEFAULT_PREFIX = "v9-ts-pat-";
  var MIN_ZONE_PX = 8;

  var SEVERITY_META = {
    high: { label: "High", width: 7, height: 7, stem: "high", cap: "square", path: "M0 7 L7 0 M-1 1 L1 -1 M6 8 L8 6 M0 0 L7 7 M-1 6 L1 8 M6 -1 L8 1" },
    medium: { label: "Medium", width: 7, height: 7, stem: "med", cap: "square", path: "M0 7 L7 0 M-1 1 L1 -1 M6 8 L8 6" },
    info: { label: "Info", width: 7, height: 5, stem: "info", cap: "butt", path: "M0 2.5 L7 2.5" },
  };

  function isFiniteNum(v) { return typeof v === "number" && Number.isFinite(v); }
  function pickNumber(a, b) { return isFiniteNum(a) ? a : (isFiniteNum(b) ? b : null); }
  function cleanText(v) { return (v === null || v === undefined) ? "" : String(v).replace(/\s+/g, " ").trim(); }
  function sanitizePrefix(prefix) { return cleanText(prefix).replace(/[^A-Za-z0-9_-]/g, "") || DEFAULT_PREFIX; }

  function normalizeSeverity(sev) {
    var s = cleanText(sev).toLowerCase();
    if (s === "high" || s === "critical" || s === "severe") return "high";
    if (s === "medium" || s === "med" || s === "warn" || s === "warning") return "medium";
    return "info";
  }

  function makeSvgEl(mkEl, tag, attrs, parent) {
    var el = typeof mkEl === "function" ? mkEl(tag, attrs || {}) : document.createElementNS(SVG_NS, tag);
    if (el && attrs && typeof mkEl !== "function") {
      Object.keys(attrs).forEach(function (k) { el.setAttribute(k, String(attrs[k])); });
    }
    if (parent && el && el.parentNode !== parent) parent.appendChild(el);
    return el;
  }

  function ensureHatchDefs(svg, mkEl, prefix) {
    if (!svg || typeof svg.querySelector !== "function") return null;
    var p = sanitizePrefix(prefix);
    var defs = svg.querySelector("defs");
    if (!defs) {
      defs = makeSvgEl(mkEl, "defs", {}, null);
      if (svg.firstChild) svg.insertBefore(defs, svg.firstChild);
      else svg.appendChild(defs);
    }

    var ids = {};
    ["high", "medium", "info"].forEach(function (sev) {
      var meta = SEVERITY_META[sev];
      var id = p + sev;
      ids[sev] = id;
      if (defs.querySelector('[id="' + id + '"]')) return;
      var pat = makeSvgEl(mkEl, "pattern", {
        id: id, patternUnits: "userSpaceOnUse", width: meta.width, height: meta.height,
      }, defs);
      makeSvgEl(mkEl, "rect", {
        x: 0, y: 0, width: meta.width, height: meta.height,
        fill: "var(--v9-ts-zone-" + meta.stem + "-bg)",
      }, pat);
      makeSvgEl(mkEl, "path", {
        d: meta.path, stroke: "var(--v9-ts-zone-" + meta.stem + "-stroke)",
        "stroke-width": 1, "stroke-linecap": meta.cap, fill: "none",
      }, pat);
    });
    return { prefix: p, ids: ids };
  }

  function formatPct(val) {
    var rounded = Math.round(val * 10) / 10;
    return (rounded % 1 === 0 || Math.abs(rounded) >= 10) ? String(Math.round(val)) : rounded.toFixed(1);
  }

  function formatContributors(z) {
    var raw = z.top_contributors !== undefined ? z.top_contributors : z.contributors;
    if (typeof raw === "string") {
      var s = cleanText(raw);
      return s ? (/^top:/i.test(s) ? s : "Top: " + s) : "";
    }
    if (!Array.isArray(raw) || !raw.length) return "";
    var parts = [];
    for (var i = 0; i < Math.min(raw.length, 3); i += 1) {
      var item = raw[i];
      if (typeof item === "string") {
        var str = cleanText(item);
        if (str) parts.push(str);
      } else if (item && typeof item === "object") {
        var name = cleanText(item.name || item.label || item.key || item.project);
        if (!name) continue;
        var cnt = pickNumber(item.runs, item.count);
        parts.push(cnt !== null ? name + " (" + cnt + ")" : name);
      }
    }
    return parts.length ? "Top: " + parts.join(", ") : "";
  }

  function buildZoneTooltip(z) {
    var zone = z && typeof z === "object" ? z : {};
    var sev = normalizeSeverity(zone.severity);
    var affected = pickNumber(zone.affected_runs, zone.affected);
    var total = pickNumber(zone.total_runs, zone.total);
    var pctVal = null;
    if (isFiniteNum(zone.share_pct)) {
      pctVal = zone.share_pct;
    } else if (isFiniteNum(zone.share)) {
      var isRatio = zone.share >= 0 && zone.share <= 1 && affected !== null && total !== null
        && total > 0 && Math.abs(zone.share - affected / total) < 0.05;
      pctVal = isRatio ? zone.share * 100 : zone.share;
    } else if (affected !== null && total !== null && total > 0) {
      pctVal = (affected / total) * 100;
    }
    var shareText = "";
    if (pctVal !== null && affected !== null && total !== null) {
      shareText = formatPct(pctVal) + "% (" + affected + "/" + total + " runs)";
    } else if (pctVal !== null) {
      shareText = formatPct(pctVal) + "%";
    } else if (affected !== null && total !== null) {
      shareText = affected + "/" + total + " runs";
    }
    return {
      severity: sev,
      title: cleanText(zone.label) || "Flagged zone",
      badge: SEVERITY_META[sev].label,
      evidence: cleanText(zone.evidence),
      share: shareText,
      contributors: formatContributors(zone),
      lever: cleanText(zone.lever),
    };
  }

  function buildZoneTooltipText(z) {
    var info = buildZoneTooltip(z);
    var parts = [info.badge + ": " + info.title];
    if (info.share) parts.push(info.share);
    if (info.evidence) parts.push(info.evidence);
    if (info.contributors) parts.push(info.contributors);
    if (info.lever) parts.push("Try: " + info.lever);
    return parts.join(". ");
  }

  function appendTextLine(parent, tag, cls, text) {
    if (!text) return;
    var el = document.createElement(tag);
    el.className = cls;
    el.textContent = text;
    parent.appendChild(el);
  }

  function renderZoneTooltip(tipEl, z) {
    var info = buildZoneTooltip(z);
    if (!tipEl || typeof tipEl.appendChild !== "function") return info;
    while (tipEl.firstChild) tipEl.removeChild(tipEl.firstChild);
    var head = document.createElement("div");
    head.className = "v9-ts-zone-tip-head";
    appendTextLine(head, "strong", "v9-ts-zone-tip-title", info.title);
    appendTextLine(head, "span", "v9-ts-zone-tip-badge is-" + info.severity, info.badge);
    tipEl.appendChild(head);
    appendTextLine(tipEl, "div", "v9-ts-zone-tip-share", info.share);
    appendTextLine(tipEl, "div", "v9-ts-zone-tip-evidence", info.evidence);
    appendTextLine(tipEl, "div", "v9-ts-zone-tip-contrib", info.contributors);
    if (info.lever) appendTextLine(tipEl, "div", "v9-ts-zone-tip-lever", "Try: " + info.lever);
    return info;
  }

  function resolveZoneGeometry(z, bounds, xScale) {
    if (!isFiniteNum(z.x_min) || !isFiniteNum(z.x_max) || z.x_max < z.x_min) return null;
    var rawA = xScale(z.x_min);
    var rawB = xScale(z.x_max);
    if (!isFiniteNum(rawA) || !isFiniteNum(rawB)) return null;
    var left = bounds.plotLeft;
    var right = bounds.plotRight;
    var lo = Math.min(rawA, rawB);
    var hi = Math.max(rawA, rawB);
    if (hi < left || lo > right) return null;
    var x1 = Math.max(left, lo);
    var x2 = Math.min(right, hi);
    var w = x2 - x1;
    if (w < MIN_ZONE_PX) {
      x1 = Math.max(left, Math.min(right - MIN_ZONE_PX, (x1 + x2 - MIN_ZONE_PX) / 2));
      w = Math.max(0, Math.min(MIN_ZONE_PX, right - x1));
    }
    var y1 = z.y_band === "lower" ? bounds.cy + 1 : bounds.laneTop + 2;
    var y2 = z.y_band === "upper" ? bounds.cy - 1 : bounds.laneBottom - 2;
    var h = y2 - y1;
    return (w > 0 && h > 0) ? { x: x1, y: y1, width: w, height: h } : null;
  }

  function bindZoneEvents(rect, z, row, opts) {
    if (typeof opts.onHover === "function") {
      ["pointerenter", "pointermove", "focus"].forEach(function (evt) {
        rect.addEventListener(evt, function (ev) { opts.onHover(ev, z, row); });
      });
    }
    if (typeof opts.onLeave === "function") {
      ["pointerleave", "blur"].forEach(function (evt) {
        rect.addEventListener(evt, function () { opts.onLeave(); });
      });
    }
    if (typeof opts.onClick === "function") {
      rect.addEventListener("click", function (ev) { opts.onClick(ev, z, row); });
      rect.addEventListener("keydown", function (ev) {
        if (ev.key === "Enter" || ev.key === " ") { ev.preventDefault(); opts.onClick(ev, z, row); }
      });
    }
  }

  function renderZones(layerG, mkEl, row, bounds, zonesForRow, xScale, opts) {
    var rendered = [];
    if (!layerG || !row || !bounds || !Array.isArray(zonesForRow) || typeof xScale !== "function") return rendered;
    if (!isFiniteNum(bounds.laneTop) || !isFiniteNum(bounds.laneBottom)
      || !isFiniteNum(bounds.cy) || !isFiniteNum(bounds.plotLeft) || !isFiniteNum(bounds.plotRight)) return rendered;
    var cfg = opts && typeof opts === "object" ? opts : {};
    var prefix = sanitizePrefix(cfg.patternPrefix);

    for (var i = 0; i < zonesForRow.length; i += 1) {
      var z = zonesForRow[i];
      if (!z || typeof z !== "object" || z.entity_key !== row.key) continue;
      var geom = resolveZoneGeometry(z, bounds, xScale);
      if (!geom) continue;
      var sev = normalizeSeverity(z.severity);
      var rect = makeSvgEl(mkEl, "rect", {
        class: "v9-ts-zone-rect v9-ts-zone-" + sev + (cfg.isNarrow ? " is-narrow" : ""),
        x: geom.x.toFixed(1), y: geom.y.toFixed(1),
        width: geom.width.toFixed(1), height: geom.height.toFixed(1),
        rx: 2, fill: "url(#" + prefix + sev + ")", "data-severity": sev,
        tabindex: 0, role: "img", "aria-label": buildZoneTooltipText(z),
      }, layerG);
      bindZoneEvents(rect, z, row, cfg);
      rendered.push(rect);
    }
    return rendered;
  }

  function getLegendHtml() {
    return (
      '<span class="v9-ts-zone-legend" aria-label="Zone patterns">'
      + '<span class="v9-ts-rework-legend"><span class="v9-ts-legend-hatch is-high" aria-hidden="true"></span><span>High friction</span></span>'
      + '<span class="v9-ts-rework-legend"><span class="v9-ts-legend-hatch is-medium" aria-hidden="true"></span><span>Watch</span></span>'
      + '<span class="v9-ts-rework-legend"><span class="v9-ts-legend-hatch is-info" aria-hidden="true"></span><span>Note</span></span>'
      + "</span>"
    );
  }

  ns.TaskSizeZones = {
    ensureHatchDefs: ensureHatchDefs,
    renderZones: renderZones,
    buildZoneTooltip: buildZoneTooltip,
    buildZoneTooltipText: buildZoneTooltipText,
    renderZoneTooltip: renderZoneTooltip,
    getLegendHtml: getLegendHtml,
  };
})();
