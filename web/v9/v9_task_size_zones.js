/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 -- Task-Size Approved Target Zone Runway, Centerline Bracket & Safe Tooltips */
(function () {
  "use strict";

  var ns = (window.AgyV9 = window.AgyV9 || {});
  var SVG_NS = "http://www.w3.org/2000/svg";
  var DEFAULT_PREFIX = "v9-ts-pat-";
  var MIN_ZONE_PX = 2;
  var DEFAULT_Y_MIN_S = -2.0;
  var DEFAULT_Y_MAX_S = 1.5;
  var DEFAULT_Y_MIN_RATIO = 0.5;
  var DEFAULT_Y_MAX_RATIO = 1.35;
  var BRACKET_HALF_TICK = 5;
  var BRACKET_HIT_H = 12;

  function isFiniteNum(v) { return typeof v === "number" && Number.isFinite(v); }
  function pickNumber(a, b) { return isFiniteNum(a) ? a : (isFiniteNum(b) ? b : null); }
  function clamp(v, lo, hi) { return v < lo ? lo : (v > hi ? hi : v); }
  function cleanText(v) { return (v === null || v === undefined) ? "" : String(v).replace(/\s+/g, " ").trim(); }
  function sanitizePrefix(prefix) { return cleanText(prefix).replace(/[^A-Za-z0-9_-]/g, "") || DEFAULT_PREFIX; }

  function formatPct(val) {
    return Number(val).toFixed(1) + "%";
  }

  function formatStep(val) {
    return Math.abs(val - Math.round(val)) < 0.05 ? String(Math.round(val)) : val.toFixed(1);
  }

  function formatRatio(val) {
    return String(Math.round(val * 100) / 100) + "\u00d7";
  }

  function formatSignedSec(val) {
    return (val > 0 ? "+" : "") + val.toFixed(1) + "s";
  }

  function makeSvgEl(mkEl, tag, attrs, parent) {
    var el = typeof mkEl === "function" ? mkEl(tag, attrs || {}) : document.createElementNS(SVG_NS, tag);
    if (el && attrs && typeof mkEl !== "function") {
      Object.keys(attrs).forEach(function (k) { el.setAttribute(k, String(attrs[k])); });
    }
    if (parent && el && el.parentNode !== parent) parent.appendChild(el);
    return el;
  }

  function ensureHatchDefs(svg, _mkEl, prefix) {
    if (!svg || typeof svg.querySelector !== "function") return null;
    return { prefix: sanitizePrefix(prefix), ids: {} };
  }

  function isUntimedZone(z, cfg) {
    if (cfg.isUntimed === true) return true;
    if (z && (z.y_band === "centerline" || z.is_untimed === true)) return true;
    var hasTimedKey = Object.prototype.hasOwnProperty.call(cfg, "hasTimed");
    var hasBaseKey = Object.prototype.hasOwnProperty.call(cfg, "baseSps");
    if (hasTimedKey && !cfg.hasTimed) return true;
    if (hasBaseKey && !(isFiniteNum(cfg.baseSps) && cfg.baseSps > 0)) return true;
    return false;
  }

  function resolvePaceBounds(z, devMode) {
    if (devMode === "seconds") {
      return {
        yMin: isFiniteNum(z.y_min_s) ? z.y_min_s : DEFAULT_Y_MIN_S,
        yMax: isFiniteNum(z.y_max_s) ? z.y_max_s : DEFAULT_Y_MAX_S,
      };
    }
    var rMin = isFiniteNum(z.y_min_ratio) && z.y_min_ratio > 0 ? z.y_min_ratio : DEFAULT_Y_MIN_RATIO;
    var rMax = isFiniteNum(z.y_max_ratio) && z.y_max_ratio > 0 ? z.y_max_ratio : DEFAULT_Y_MAX_RATIO;
    return { yMin: rMin, yMax: rMax };
  }

  function mapPaceY(val, devMode, cy, halfSpan, cfg) {
    if (devMode === "seconds") {
      if (typeof cfg.yForDelta === "function") return cfg.yForDelta(val);
      var md = isFiniteNum(cfg.maxDelta) && cfg.maxDelta > 0 ? cfg.maxDelta : 2.0;
      return cy - (clamp(val, -md, md) / md) * halfSpan;
    }
    if (typeof cfg.yForRatio === "function") return cfg.yForRatio(val);
    var logClamp = isFiniteNum(cfg.ratioClamp) && cfg.ratioClamp > 0 ? cfg.ratioClamp : 1.0;
    return cy - (clamp(Math.log2(val), -logClamp, logClamp) / logClamp) * halfSpan;
  }

  function resolveZoneGeometry(z, bounds, xScale, opts) {
    if (!z || typeof z !== "object" || typeof xScale !== "function") return null;
    if (!isFiniteNum(z.x_min) || !isFiniteNum(z.x_max) || z.x_max < z.x_min) return null;
    var cfg = opts && typeof opts === "object" ? opts : {};
    var b = bounds && typeof bounds === "object" ? bounds : {};
    var left = pickNumber(b.plotLeft, cfg.plotLeft);
    var right = pickNumber(b.plotRight, cfg.plotRight);
    var laneTop = pickNumber(b.laneTop, cfg.laneTop);
    var laneBottom = pickNumber(b.laneBottom, cfg.laneBottom);
    var cy = pickNumber(b.cy, cfg.cy);
    if (left === null || right === null || laneTop === null || laneBottom === null || cy === null) return null;
    if (right <= left || laneBottom <= laneTop) return null;

    var rawA = xScale(z.x_min);
    var rawB = xScale(z.x_max);
    if (!isFiniteNum(rawA) || !isFiniteNum(rawB)) return null;
    var lo = Math.min(rawA, rawB);
    var hi = Math.max(rawA, rawB);
    if (hi < left || lo > right) return null;

    var x1 = Math.max(left, lo);
    var x2 = Math.min(right, hi);
    var w = x2 - x1;
    if (w < MIN_ZONE_PX) {
      var midX = (x1 + x2) / 2;
      x1 = Math.max(left, Math.min(right - MIN_ZONE_PX, midX - MIN_ZONE_PX / 2));
      w = Math.max(0, Math.min(MIN_ZONE_PX, right - x1));
    }
    if (w <= 0) return null;

    if (isUntimedZone(z, cfg)) {
      return {
        mode: "centerline",
        isUntimed: true,
        x: x1,
        x2: x1 + w,
        y: cy - BRACKET_HIT_H / 2,
        width: w,
        height: BRACKET_HIT_H,
        cy: cy,
        tickTop: cy - BRACKET_HALF_TICK,
        tickBot: cy + BRACKET_HALF_TICK,
      };
    }

    var devMode = cfg.devMode === "seconds" ? "seconds" : "ratio";
    var halfSpan = isFiniteNum(cfg.halfSpan) && cfg.halfSpan > 0
      ? cfg.halfSpan
      : Math.max(4, (laneBottom - laneTop) / 2 - 7);
    var pace = resolvePaceBounds(z, devMode);
    var yTopRaw = mapPaceY(pace.yMax, devMode, cy, halfSpan, cfg);
    if (!isFiniteNum(yTopRaw)) return null;

    var minY = laneTop + 1;
    var maxY = laneBottom - 1;
    var yTop = clamp(yTopRaw, minY, maxY);
    var railTop = isFiniteNum(cfg.untimedY) ? cfg.untimedY - 4 : laneBottom - 9.5;
    var yBot = cfg.hasUntimed === true ? Math.min(laneBottom - 9.5, railTop) : laneBottom - 3;
    if (yTop > yBot - 4) yTop = Math.max(minY, yBot - 4);
    var h = Math.max(4, yBot - yTop);

    return {
      mode: devMode,
      isUntimed: false,
      x: x1,
      x2: x1 + w,
      y: yTop,
      y2: yTop + h,
      width: w,
      height: h,
      cy: cy,
      yMin: pace.yMin,
      yMax: pace.yMax,
    };
  }

  function runPaceOf(r, st) {
    if (isFiniteNum(r.sps) && r.sps > 0) return r.sps;
    var dur = pickNumber(r.dur_s, r.dur);
    if (dur === null && isFiniteNum(r._active_s)) dur = r._active_s;
    if (dur === null && isFiniteNum(r.dm)) dur = r.dm * 60;
    return (dur !== null && dur > 0 && st > 0) ? (dur / st) : null;
  }

  function computeRunStats(runs, xMin, xMax, devMode, untimed, baseSps, pace) {
    var stats = { inBounds: 0, total: 0, left: 0, right: 0, above: 0 };
    if (!Array.isArray(runs) || !runs.length) return null;
    for (var i = 0; i < runs.length; i += 1) {
      var r = runs[i];
      if (!r || typeof r !== "object") continue;
      var st = pickNumber(r.st, r.steps);
      if (st === null || st <= 0) continue;
      stats.total += 1;
      var isSmall = xMin !== null && st < xMin;
      var isOver = xMax !== null && st > xMax;
      if (isSmall) stats.left += 1;
      if (isOver) stats.right += 1;

      if (untimed) {
        if (!isSmall && !isOver) stats.inBounds += 1;
        continue;
      }
      var sps = runPaceOf(r, st);
      if (!(baseSps > 0) || sps === null) continue;
      var metric = devMode === "seconds" ? (sps - baseSps) : (sps / baseSps);
      var isSlow = metric > pace.yMax;
      if (isSlow) stats.above += 1;
      if (!isSmall && !isOver && !isSlow) stats.inBounds += 1;
    }
    return stats.total > 0 ? stats : null;
  }

  function readBackendOob(zone, devMode, untimed) {
    var box = (zone.out_of_bounds && typeof zone.out_of_bounds === "object") ? zone.out_of_bounds : {};
    var left = pickNumber(zone.left_runs, pickNumber(zone.oob_left, box.left));
    var right = pickNumber(zone.right_runs, pickNumber(zone.oob_right, box.right));
    var above = null;
    if (!untimed) {
      above = devMode === "seconds"
        ? pickNumber(zone.above_s, pickNumber(zone.oob_above_s, pickNumber(zone.slow_s, pickNumber(box.above_s, box.above))))
        : pickNumber(zone.above_ratio, pickNumber(zone.oob_above_ratio, pickNumber(zone.slow_ratio, pickNumber(box.above_ratio, box.above))));
    }
    var hasAny = left !== null || right !== null || above !== null;
    return hasAny ? { left: left || 0, right: right || 0, above: above || 0 } : null;
  }

  function resolveShareAndOob(zone, devMode, untimed, baseSps, pace, rowRuns) {
    var total = pickNumber(zone.total_runs, zone.total);
    var inBounds = null;
    if (untimed) {
      inBounds = pickNumber(zone.in_bounds_steps, pickNumber(zone.in_bounds_runs, pickNumber(zone.in_bounds_s, zone.in_bounds_ratio)));
    } else if (devMode === "seconds") {
      inBounds = pickNumber(zone.in_bounds_s, zone.in_bounds_runs);
    } else {
      inBounds = pickNumber(zone.in_bounds_ratio, zone.in_bounds_runs);
    }
    var live = null;
    var backendOob = readBackendOob(zone, devMode, untimed);
    if ((inBounds === null || total === null || backendOob === null) && Array.isArray(rowRuns)) {
      live = computeRunStats(rowRuns, pickNumber(zone.x_min, null), pickNumber(zone.x_max, null), devMode, untimed, baseSps, pace);
    }
    if ((inBounds === null || total === null) && live !== null) {
      inBounds = live.inBounds;
      total = live.total;
    }
    if (inBounds === null) {
      inBounds = pickNumber(zone.affected_runs, zone.affected);
    }
    var pctVal = null;
    if (inBounds !== null && total !== null && total > 0) {
      pctVal = (inBounds / total) * 100;
    } else if (isFiniteNum(zone.share_pct)) {
      pctVal = zone.share_pct;
    } else if (isFiniteNum(zone.share)) {
      var isUnitRatio = zone.share >= 0 && zone.share <= 1 && inBounds !== null && total !== null
        && total > 0 && Math.abs(zone.share - inBounds / total) < 0.05;
      pctVal = isUnitRatio ? zone.share * 100 : zone.share;
    }

    var shareText = "";
    if (pctVal !== null && inBounds !== null && total !== null) {
      shareText = formatPct(pctVal) + " (" + inBounds + "/" + total + " runs in zone)";
    } else if (pctVal !== null) {
      shareText = formatPct(pctVal) + " in zone";
    } else if (inBounds !== null && total !== null) {
      shareText = inBounds + "/" + total + " runs in zone";
    }

    var oob = backendOob || (live ? { left: live.left, right: live.right, above: live.above } : null);
    var oobParts = [];
    if (oob) {
      if (oob.left > 0) oobParts.push("Left (small): " + oob.left);
      if (oob.right > 0) oobParts.push("Right (over cap): " + oob.right);
      if (!untimed && oob.above > 0) oobParts.push("Above (slow): " + oob.above);
    }
    return { share: shareText, oob: oobParts.join(" \u00b7 ") };
  }

  function buildCorridorText(devMode, untimed, baseSps, pace) {
    if (untimed) return "Step range only (no step timer)";
    if (devMode === "seconds") {
      var secText = "<= " + formatSignedSec(pace.yMax) + " vs median (fast runs included)";
      return baseSps !== null ? secText + " \u00b7 <= " + Math.max(0, baseSps + pace.yMax).toFixed(2) + "s/st" : secText;
    }
    var ratioText = "<= " + formatRatio(pace.yMax) + " base pace (fast runs included)";
    return baseSps !== null ? ratioText + " \u00b7 <= " + (baseSps * pace.yMax).toFixed(2) + "s/st" : ratioText;
  }

  function buildZoneTooltip(z, opts) {
    var zone = z && typeof z === "object" ? z : {};
    var cfg = opts && typeof opts === "object" ? opts : {};
    var devMode = cfg.devMode === "seconds" ? "seconds" : "ratio";
    var untimed = isUntimedZone(zone, cfg);
    var baseSps = isFiniteNum(cfg.baseSps) && cfg.baseSps > 0
      ? cfg.baseSps
      : (isFiniteNum(zone.base_sps) && zone.base_sps > 0 ? zone.base_sps : null);
    var pace = resolvePaceBounds(zone, devMode);
    var rawRowLbl = cleanText(cfg.rowLabel || zone.entity_label || zone.row_label);
    var rawZoneLbl = cleanText(zone.label);
    var title = "Approved target zone";
    if (rawRowLbl && rawZoneLbl && /target zone/i.test(rawZoneLbl) && rawZoneLbl.toLowerCase().indexOf(rawRowLbl.toLowerCase()) !== -1) {
      title = rawZoneLbl;
    } else if (rawRowLbl) {
      title = rawRowLbl + " \u00b7 Approved target zone";
    } else if (rawZoneLbl && !/^flagged zone$/i.test(rawZoneLbl)) {
      title = /target zone/i.test(rawZoneLbl) ? rawZoneLbl : rawZoneLbl + " \u00b7 Approved target zone";
    }

    var xMin = pickNumber(zone.x_min, null);
    var xMax = pickNumber(zone.x_max, null);
    var rangeText = (xMin !== null && xMax !== null) ? formatStep(xMin) + "\u2013" + formatStep(xMax) + " steps" : "";
    var stats = resolveShareAndOob(zone, devMode, untimed, baseSps, pace, cfg.rowRuns);

    return {
      severity: "target",
      title: title,
      badge: "Target",
      range: rangeText,
      corridor: buildCorridorText(devMode, untimed, baseSps, pace),
      share: stats.share,
      oob: stats.oob,
      evidence: cleanText(zone.evidence),
      lever: cleanText(zone.lever),
    };
  }

  function buildZoneTooltipText(z, opts) {
    var info = buildZoneTooltip(z, opts);
    var parts = [info.title];
    if (info.range) parts.push(info.range);
    if (info.corridor) parts.push(info.corridor);
    if (info.share) parts.push(info.share);
    if (info.oob) parts.push(info.oob);
    return parts.join(". ");
  }

  function appendTextLine(parent, tag, cls, text) {
    if (!text) return;
    var el = document.createElement(tag);
    el.className = cls;
    el.textContent = text;
    parent.appendChild(el);
  }

  function renderZoneTooltip(tipEl, z, opts) {
    var info = buildZoneTooltip(z, opts);
    if (!tipEl || typeof tipEl.appendChild !== "function") return info;
    while (tipEl.firstChild) tipEl.removeChild(tipEl.firstChild);
    var head = document.createElement("div");
    head.className = "v9-ts-zone-tip-head";
    appendTextLine(head, "strong", "v9-ts-zone-tip-title", info.title);
    appendTextLine(head, "span", "v9-ts-zone-tip-badge is-target", info.badge);
    tipEl.appendChild(head);
    appendTextLine(tipEl, "div", "v9-ts-zone-tip-range", info.range);
    appendTextLine(tipEl, "div", "v9-ts-zone-tip-corridor", info.corridor);
    appendTextLine(tipEl, "div", "v9-ts-zone-tip-share", info.share);
    appendTextLine(tipEl, "div", "v9-ts-zone-tip-oob", info.oob);
    appendTextLine(tipEl, "div", "v9-ts-zone-tip-evidence", info.evidence);
    if (info.lever) appendTextLine(tipEl, "div", "v9-ts-zone-tip-lever", info.lever);
    return info;
  }

  function toggleUnderlayHover(underlayLayer, zoneKey, active, fallbackRect) {
    var matched = false;
    if (underlayLayer && zoneKey && typeof underlayLayer.querySelectorAll === "function") {
      var fills = underlayLayer.querySelectorAll("rect.v9-ts-zone-fill");
      for (var i = 0; i < fills.length; i += 1) {
        if (fills[i].getAttribute("data-zone-key") === zoneKey && fills[i].classList) {
          fills[i].classList.toggle("is-hovered", !!active);
          matched = true;
        }
      }
    }
    if (!matched && fallbackRect && fallbackRect.classList) {
      fallbackRect.classList.toggle("is-hovered", !!active);
    }
  }

  function bindZoneEvents(el, z, row, opts, onHoverState, peer) {
    var showTip = typeof opts.onTip === "function" ? opts.onTip : (typeof opts.onHover === "function" ? opts.onHover : null);
    var hideTip = typeof opts.onHideTip === "function" ? opts.onHideTip : (typeof opts.onLeave === "function" ? opts.onLeave : null);
    if (showTip || onHoverState) {
      ["pointerenter", "pointermove", "focus"].forEach(function (evt) {
        el.addEventListener(evt, function (ev) {
          if (evt !== "pointermove" && onHoverState) onHoverState(true);
          if (showTip) showTip(ev, z, row);
        });
      });
    }
    if (hideTip || onHoverState) {
      ["pointerleave", "blur"].forEach(function (evt) {
        el.addEventListener(evt, function (ev) {
          if (evt === "pointerleave" && peer && ev && ev.relatedTarget === peer) return;
          if (onHoverState) onHoverState(false);
          if (hideTip) hideTip();
        });
      });
    }
    if (typeof opts.onClick === "function") {
      el.addEventListener("click", function (ev) { opts.onClick(ev, z, row); });
    }
    el.addEventListener("keydown", function (ev) {
      if (ev.key === "Escape") {
        if (onHoverState) onHoverState(false);
        if (hideTip) hideTip();
        return;
      }
      if (ev.key === "Enter" || ev.key === " ") {
        ev.preventDefault();
        if (typeof opts.onClick === "function") opts.onClick(ev, z, row);
        else if (showTip) showTip(ev, z, row);
      }
    });
  }

  function buildZoneRectAttrs(geom, cls, entityKeyText, extra) {
    var r = geom.isUntimed ? 3 : 4;
    var attrs = {
      class: cls,
      x: geom.x.toFixed(1),
      y: geom.y.toFixed(1),
      width: geom.width.toFixed(1),
      height: geom.height.toFixed(1),
      rx: r,
      ry: r,
      "data-rule": "target_zone",
    };
    if (entityKeyText) attrs["data-zone-key"] = entityKeyText;
    if (extra) Object.keys(extra).forEach(function (k) { attrs[k] = extra[k]; });
    return attrs;
  }

  function renderZones(layerG, mkEl, row, bounds, zonesForRow, xScale, opts) {
    var rendered = [];
    if (!layerG || !row || !bounds || !Array.isArray(zonesForRow) || typeof xScale !== "function") return rendered;
    var cfg = opts && typeof opts === "object" ? opts : {};
    var underlay = (cfg.underlayLayer && typeof cfg.underlayLayer.appendChild === "function") ? cfg.underlayLayer : null;

    for (var i = 0; i < zonesForRow.length; i += 1) {
      var z = zonesForRow[i];
      if (!z || typeof z !== "object" || z.entity_key !== row.key) continue;
      if (z.rule && z.rule !== "target_zone") continue;
      var geom = resolveZoneGeometry(z, bounds, xScale, cfg);
      if (!geom) continue;

      var tipOpts = {
        devMode: cfg.devMode,
        baseSps: cfg.baseSps,
        isUntimed: geom.isUntimed,
        rowLabel: cleanText(cfg.rowLabel || row.label || row.name),
        rowRuns: cfg.rowRuns,
      };
      if (Object.prototype.hasOwnProperty.call(cfg, "hasTimed")) tipOpts.hasTimed = cfg.hasTimed;
      var entityKeyText = cleanText(z.entity_key);
      var keyExtra = entityKeyText ? { "data-entity-key": entityKeyText } : {};

      if (geom.isUntimed) {
        var br = makeSvgEl(mkEl, "g", { class: "v9-ts-zone-bracket", "pointer-events": "none", "aria-hidden": "true" }, layerG);
        makeSvgEl(mkEl, "line", { x1: geom.x.toFixed(1), y1: geom.cy.toFixed(1), x2: geom.x2.toFixed(1), y2: geom.cy.toFixed(1) }, br);
        makeSvgEl(mkEl, "line", { x1: geom.x.toFixed(1), y1: geom.tickTop.toFixed(1), x2: geom.x.toFixed(1), y2: geom.tickBot.toFixed(1) }, br);
        makeSvgEl(mkEl, "line", { x1: geom.x2.toFixed(1), y1: geom.tickTop.toFixed(1), x2: geom.x2.toFixed(1), y2: geom.tickBot.toFixed(1) }, br);
      } else if (underlay) {
        var fillRect = makeSvgEl(mkEl, "rect", buildZoneRectAttrs(geom, "v9-ts-zone-fill v9-ts-zone-target", entityKeyText, { "pointer-events": "none" }), underlay);
        var hitAttrs = buildZoneRectAttrs(geom, "v9-ts-zone-hit", entityKeyText, Object.assign({ fill: "none", stroke: "transparent", "stroke-width": 7, "pointer-events": "stroke", "aria-hidden": "true" }, keyExtra));
        var frameCls = "v9-ts-zone-rect v9-ts-zone-frame v9-ts-zone-target" + (cfg.isNarrow ? " is-narrow" : "");
        var frameAttrs = buildZoneRectAttrs(geom, frameCls, entityKeyText, Object.assign({ fill: "none", "pointer-events": "stroke", "data-severity": "target", tabindex: 0, role: "img", "aria-label": buildZoneTooltipText(z, tipOpts) }, keyExtra));
        var hitRect = makeSvgEl(mkEl, "rect", hitAttrs, layerG);
        var frameRect = makeSvgEl(mkEl, "rect", frameAttrs, layerG);
        var setSplitHover = function (active) {
          if (frameRect && frameRect.classList) frameRect.classList.toggle("is-hovered", !!active);
          toggleUnderlayHover(underlay, entityKeyText, active, fillRect);
        };
        bindZoneEvents(hitRect, z, row, cfg, setSplitHover, frameRect);
        bindZoneEvents(frameRect, z, row, cfg, setSplitHover, hitRect);
        rendered.push(frameRect);
        break;
      }

      var cls = "v9-ts-zone-rect v9-ts-zone-target" + (geom.isUntimed ? " is-centerline" : "") + (cfg.isNarrow ? " is-narrow" : "");
      var rectAttrs = buildZoneRectAttrs(geom, cls, entityKeyText, Object.assign({ "data-severity": "target", tabindex: 0, role: "img", "aria-label": buildZoneTooltipText(z, tipOpts) }, keyExtra));
      var rect = makeSvgEl(mkEl, "rect", rectAttrs, layerG);
      bindZoneEvents(rect, z, row, cfg);
      rendered.push(rect);
      break;
    }
    return rendered;
  }

  function getLegendHtml() {
    return (
      '<span class="v9-ts-zone-legend" aria-label="Target zone legend">'
      + '<span class="v9-ts-rework-legend"><span class="v9-ts-legend-target-swatch" aria-hidden="true"></span><span>Target zone</span></span>'
      + "</span>"
    );
  }

  ns.TaskSizeZones = {
    ensureHatchDefs: ensureHatchDefs,
    resolveZoneGeometry: resolveZoneGeometry,
    renderZones: renderZones,
    buildZoneTooltip: buildZoneTooltip,
    buildZoneTooltipText: buildZoneTooltipText,
    renderZoneTooltip: renderZoneTooltip,
    getLegendHtml: getLegendHtml,
  };
})();
