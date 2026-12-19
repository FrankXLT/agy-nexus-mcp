/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 -- 52-Week Mon-Sun Heatmap: Grayscale Out-of-Window, Stepped Month Dividers & Selection */
(() => {
  const V9 = window.AgyV9;
  const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  const DOW_SUN_FIRST = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
  const IDLE_INSPECT_TEXT = "Hover or tap any day to inspect activity counts";

  const parseIsoUtc = (iso) => { const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(iso || "")); return m ? new Date(Date.UTC(Number(m[1]), Number(m[2]) - 1, Number(m[3]))) : null; };
  const shiftIsoDays = (iso, delta) => { const d = parseIsoUtc(iso); if (!d) return ""; d.setUTCDate(d.getUTCDate() + delta); return d.toISOString().slice(0, 10); };
  const alignWeekIso = (iso, toSun) => {
    const d = parseIsoUtc(iso); if (!d) return "";
    d.setUTCDate(d.getUTCDate() + (toSun ? (7 - d.getUTCDay()) % 7 : -((d.getUTCDay() + 6) % 7))); return d.toISOString().slice(0, 10);
  };

  function resolveHeatMode(b) {
    const p = (b && b.period) || {};
    const explicit = String(p.horizon_mode || p.mode || "").trim().toLowerCase();
    if (explicit) return explicit;
    return p.timeframe ? String(V9.state?.mode || V9.state?.horizonMode || "to_date").trim().toLowerCase() : "";
  }

  function normalizeHeatmapSeries(raw, b) {
    const list = Array.isArray(raw) ? raw : [];
    let hm = resolveHeatMode(b);
    if (!hm && list.length > 0 && list.length < 364) hm = "rolling";
    if (!hm || !list.length) return { series: list, hm, isCalendarYear: false, targetYear: 0 };
    const p = (b && b.period) || {}, byDate = new Map();
    let maxNonFuture = "";
    list.forEach((d) => {
      if (!d || !d.date) return;
      const iso = String(d.date).slice(0, 10);
      byDate.set(iso, d);
      if (!d.future && iso > maxNonFuture) maxNonFuture = iso;
    });
    const endIso = String(p.end_date || maxNonFuture || list[list.length - 1]?.date || "").slice(0, 10);
    const refToday = String(p.anchor_date || maxNonFuture || endIso || "").slice(0, 10);
    const winS = String(p.start_date || "").slice(0, 10), winE = String(p.end_date || "").slice(0, 10);
    const isCal = hm !== "rolling", targetYear = Number(endIso.slice(0, 4)) || new Date().getUTCFullYear();
    const gridS = isCal ? alignWeekIso(`${targetYear}-01-01`, false) : alignWeekIso(shiftIsoDays(alignWeekIso(refToday || endIso, true), -363), false);
    const gridE = isCal ? alignWeekIso(`${targetYear}-12-31`, true) : alignWeekIso(refToday || endIso, true);
    if (!gridS || !gridE) return { series: list, hm, isCalendarYear: isCal, targetYear };
    const rollS = isCal ? gridS : alignWeekIso(shiftIsoDays(refToday || endIso, -363), false);
    if (list[0]?.date && (isCal ? list[0].date === gridS : list[0].date <= rollS) && list[list.length - 1]?.date === gridE && list.length >= 364) {
      return { series: list, hm, isCalendarYear: isCal, targetYear };
    }
    const out = [];
    for (let cur = gridS, i = 0; cur && cur <= gridE && i < 380; cur = shiftIsoDays(cur, 1), i += 1) {
      const ex = byDate.get(cur), isFut = ex ? (ex.future === true || (refToday ? cur > refToday : false)) : (refToday ? cur > refToday : false);
      const inWin = !isFut && (ex && typeof ex.in_window === "boolean" ? ex.in_window : Boolean(winS && winE && cur >= winS && cur <= winE));
      if (ex && !isFut) out.push(Object.assign({}, ex, { date: cur, weekday: i % 7, future: false, in_window: inWin }));
      else if (isFut) out.push({ date: cur, weekday: i % 7, steps: 0, tokens: 0, sessions: 0, level: -1, future: true, in_window: false });
      else out.push({ date: cur, weekday: i % 7, steps: 0, tokens: 0, sessions: 0, level: 0, future: false, in_window: inWin });
    }
    return { series: out, hm, isCalendarYear: isCal, targetYear };
  }

  function buildWeeksMatrix(series, weeksCount, opts) {
    const list = Array.isArray(series) ? series : [], allCols = [];
    for (let i = 0; i < list.length; i += 7) allCols.push(list.slice(i, i + 7));
    if (!opts?.keepFutureCols) {
      while (allCols.length > 0 && allCols[allCols.length - 1].every((d) => !d || d.future === true)) allCols.pop();
    }
    const keepCols = Math.min(allCols.length, Math.max(52, Number(weeksCount || 53)));
    let endIdx = allCols.length;
    if (opts?.keepFutureCols && keepCols < allCols.length) {
      let lastActCol = -1;
      allCols.forEach((wk, idx) => { if (wk.some((d) => d && !d.future)) lastActCol = idx; });
      if (lastActCol >= 0) endIdx = Math.max(keepCols, lastActCol + 1);
    }
    const cols = allCols.slice(Math.max(0, endIdx - keepCols), endIdx);
    return { cols, keepCols: cols.length };
  }

  function buildMonthLabels(cols, opts) {
    const out = new Array(cols.length).fill("");
    let lastMonthKey = "", lastShownCol = -4;
    cols.forEach((week, colIdx) => {
      const mon = week[0] && week[0].date ? week[0] : week.find((d) => d && d.date);
      if (!mon || !mon.date || (!opts?.includeFuture && mon.future)) return;
      const mKey = String(mon.date).slice(0, 7);
      if (mKey === lastMonthKey) return;
      lastMonthKey = mKey;
      const lbl = MONTHS[Number(mKey.slice(5, 7)) - 1] || "";
      if (!lbl) return;
      if (colIdx > 0 && lastShownCol === 0 && colIdx < 2) { out[0] = ""; out[colIdx] = lbl; lastShownCol = colIdx; }
      else if (colIdx - lastShownCol >= 2 && (cols.length < 3 || cols.length - colIdx >= 2)) { out[colIdx] = lbl; lastShownCol = colIdx; }
    });
    return out;
  }

  function resolveGridGeometry(colsCount, host) {
    const count = Math.max(1, Number(colsCount || 52)), vw = Number(window.innerWidth || 1280), isNarrow = vw <= 639;
    const dowReserve = vw < 768 ? 24 : 74, rawHostW = host && Number(host.clientWidth) > 0 ? Number(host.clientWidth) : 0;
    const stageMaxW = vw >= 3200 ? 2180 : vw >= 2200 ? 1860 : 1380;
    const fallbackW = isNarrow ? Math.max(280, vw - 26) : Math.min(stageMaxW, Math.max(320, vw - 56));
    const availGridW = Math.max(160, (rawHostW || fallbackW) - dowReserve), isWide = vw >= 1100 || availGridW >= 1040;
    let gapPx = 3, cellPx = isNarrow ? 11 : 13;
    if (isWide) {
      let bestRem = Infinity;
      for (const g of [3, 4]) {
        const c = Math.max(11, Math.min(28, Math.floor((availGridW - Math.max(0, count - 1) * g) / count)));
        const rem = availGridW - (count * c + Math.max(0, count - 1) * g);
        if (rem >= 0 && rem < bestRem) { bestRem = rem; gapPx = g; cellPx = c; }
      }
    } else cellPx = Math.max(cellPx, Math.min(16, Math.floor((availGridW - Math.max(0, count - 1) * gapPx) / count)));
    const pitch = cellPx + gapPx, gridW = count * cellPx + Math.max(0, count - 1) * gapPx, gridH = 7 * cellPx + 6 * gapPx;
    return { cellPx, gapPx, pitch, gridW, gridH };
  }

  function stitchSegmentsToPath(segments) {
    const fmt = (n) => (Number.isInteger(n) ? String(n) : n.toFixed(2).replace(/\.?0+$/, ""));
    const key = (pt) => `${pt[0].toFixed(2)},${pt[1].toFixed(2)}`;
    const used = new Array(segments.length).fill(false);
    const adj = new Map();
    segments.forEach((seg, idx) => {
      [seg[0], seg[1]].forEach((pt) => {
        const k = key(pt);
        if (!adj.has(k)) adj.set(k, []);
        adj.get(k).push(idx);
      });
    });
    const nextAt = (pt) => (adj.get(key(pt)) || []).find((i) => !used[i]);
    const parts = [];
    for (let i = 0; i < segments.length; i += 1) {
      if (used[i]) continue;
      used[i] = true;
      const pts = [segments[i][0], segments[i][1]];
      let n;
      while ((n = nextAt(pts[pts.length - 1])) !== undefined) {
        used[n] = true;
        const [a, b] = segments[n];
        pts.push(key(a) === key(pts[pts.length - 1]) ? b : a);
      }
      while ((n = nextAt(pts[0])) !== undefined) {
        used[n] = true;
        const [a, b] = segments[n];
        pts.unshift(key(a) === key(pts[0]) ? b : a);
      }
      parts.push(`M${fmt(pts[0][0])} ${fmt(pts[0][1])}` + pts.slice(1).map((p) => `L${fmt(p[0])} ${fmt(p[1])}`).join(""));
    }
    return parts.join("");
  }

  function buildMonthDividerPath(cols, cellPx, gapPx, opts) {
    const C = Array.isArray(cols) ? cols.length : 0;
    if (!C) return "";
    const pitch = cellPx + gapPx;
    const gridW = C * cellPx + Math.max(0, C - 1) * gapPx;
    const gridH = 7 * cellPx + 6 * gapPx;
    const incFut = Boolean(opts && opts.includeFuture);
    const yearEnd = opts && opts.yearEndIso ? String(opts.yearEndIso) : "";
    const m = (c, r) => {
      if (c < 0 || c >= C || r < 0 || r >= 7) return "";
      const d = cols[c][r];
      if (!d || !d.date) return "";
      if (d.future && !(incFut && (!yearEnd || d.date <= yearEnd))) return "";
      return String(d.date).slice(0, 7);
    };
    const vOn = (c, r) => c > 0 && c < C && Boolean(m(c - 1, r) && m(c, r) && m(c - 1, r) !== m(c, r));
    const hOn = (c, r) => r > 0 && r < 7 && Boolean(m(c, r - 1) && m(c, r) && m(c, r - 1) !== m(c, r));
    const segs = [];
    for (let c = 1; c < C; c += 1) {
      for (let r = 0; r < 7; r += 1) {
        if (!vOn(c, r)) continue;
        let r1 = r;
        while (r1 + 1 < 7 && vOn(c, r1 + 1)) r1 += 1;
        const vx = c * pitch - gapPx / 2;
        const y0 = (hOn(c - 1, r) || hOn(c, r)) ? r * pitch - gapPx / 2 : (r === 0 ? 0 : r * pitch);
        const y1 = (r1 < 6 && (hOn(c - 1, r1 + 1) || hOn(c, r1 + 1))) ? (r1 + 1) * pitch - gapPx / 2 : (r1 === 6 ? gridH : r1 * pitch + cellPx);
        segs.push([[vx, y0], [vx, y1]]);
        r = r1;
      }
    }
    for (let r = 1; r < 7; r += 1) {
      for (let c = 0; c < C; c += 1) {
        if (!hOn(c, r)) continue;
        let c1 = c;
        while (c1 + 1 < C && hOn(c1 + 1, r)) c1 += 1;
        const hy = r * pitch - gapPx / 2;
        const x0 = (c > 0 && (vOn(c, r - 1) || vOn(c, r))) ? c * pitch - gapPx / 2 : (c === 0 ? 0 : c * pitch);
        const x1 = (c1 < C - 1 && (vOn(c1 + 1, r - 1) || vOn(c1 + 1, r))) ? (c1 + 1) * pitch - gapPx / 2 : (c1 === C - 1 ? gridW : c1 * pitch + cellPx);
        segs.push([[x0, hy], [x1, hy]]);
        c = c1;
      }
    }
    return stitchSegmentsToPath(segs);
  }

  function getMetricValue(cell, metric) {
    if (!cell) return 0;
    return metric === "cost" ? Number(cell.cost_usd || 0) : (metric === "tokens" ? Number(cell.tokens || 0) : Number(cell.steps || 0));
  }

  function computeQuartiles(vals) {
    const nz = (Array.isArray(vals) ? vals : []).map((v) => Number(v || 0)).filter((v) => Number.isFinite(v) && v > 0).sort((a, b) => a - b);
    if (!nz.length) return [0, 0, 0];
    const pick = (p) => nz[Math.max(0, Math.floor(nz.length * p) - 1)];
    return [pick(0.25), pick(0.5), pick(0.75)];
  }

  function computeMetricLevel(cell, metric, quartiles) {
    const val = getMetricValue(cell, metric);
    if (val <= 0) return 0;
    const q = Array.isArray(quartiles) && quartiles.length === 3 ? quartiles : [0, 0, 0];
    return q[2] <= 0 || val <= q[0] ? 1 : (val <= q[1] ? 2 : (val <= q[2] ? 3 : 4));
  }

  const fmtHeatNum = (n) => (typeof V9.fmtNum === "function" ? V9.fmtNum(n) : String(Math.round(Number(n || 0))));

  function formatCalendarDate(isoDate) {
    const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(isoDate || ""));
    if (!m) return String(isoDate || "");
    const y = Number(m[1]), mo = Number(m[2]), da = Number(m[3]);
    const dow = DOW_SUN_FIRST[new Date(Date.UTC(y, mo - 1, da)).getUTCDay()] || "";
    if (typeof V9.fmtDate === "function") {
      const fmt = String(V9.fmtDate(isoDate) || "").trim();
      if (fmt) return fmt.startsWith(dow) ? fmt : `${dow}, ${fmt}`;
    }
    return `${dow}, ${MONTHS[mo - 1] || ""} ${da}, ${y}`;
  }

  function resolveWindowTag(period) {
    if (!period || !period.timeframe) return "window";
    const tf = period.timeframe, hm = period.horizon_mode || "to_date", off = Number(period.offset || 0);
    if (hm === "rolling") return tf === "month" ? "30d" : (tf === "quarter" ? "90d" : "52w");
    if (off !== 0) return String(period.label || "window").trim() || "window";
    return tf === "month" ? "MTD" : (tf === "quarter" ? "QTD" : (tf === "year" ? "YTD" : "window"));
  }

  function resolvePeriodKey(b, raw) {
    const p = (b && b.period) || {}, scope = (b && b.project_scope && b.project_scope.project_id) || "";
    const endMarker = p.end_date || (raw.length && raw[raw.length - 1] ? raw[raw.length - 1].date : "");
    return `${p.key || ""}:${p.horizon_mode || ""}:${p.start_date || ""}:${endMarker}:${scope}`;
  }

  const isDayActive = (d) => Boolean(d && !d.future && (Number(d.steps || 0) > 0 || Number(d.tokens || 0) > 0 || Number(d.sessions || 0) > 0));

  function resolveSelectedAndTabAnchor(cols, periodKey) {
    if (V9.state.heatPeriodKey && V9.state.heatPeriodKey !== periodKey) V9.state.heatSelectedDate = "";
    V9.state.heatPeriodKey = periodKey;
    const visibleDays = [];
    cols.forEach((week) => { for (let r = 0; r < 7; r += 1) { const d = week[r]; if (d && d.date && !d.future) visibleDays.push(d); } });
    const pinned = V9.state.heatSelectedDate || "";
    let selectedDate = pinned && visibleDays.some((d) => d.date === pinned) ? pinned : "";
    if (!selectedDate) {
      const rev = [...visibleDays].reverse();
      const pick = rev.find((d) => d.in_window && isDayActive(d)) || rev.find((d) => isDayActive(d));
      selectedDate = pick ? pick.date : "";
    }
    V9.state.heatSelectedDate = selectedDate;
    const lastDay = visibleDays.length ? visibleDays[visibleDays.length - 1].date : "";
    return { selectedDate, tabAnchorDate: selectedDate || lastDay };
  }

  function formatReadoutText(d, metric, winTag) {
    const dateLabel = formatCalendarDate(d.date);
    const st = `${fmtHeatNum(d.steps || 0)} steps`, tk = `${fmtHeatNum(d.tokens || 0)} tokens`;
    const ordered = metric === "tokens" ? [tk, st] : [st, tk];
    const sess = Number(d.sessions || 0);
    const parts = [dateLabel, ...ordered, `${sess} ${sess === 1 ? "session" : "sessions"}`];
    if (!d.in_window && !d.future) parts.push(`Outside ${winTag}`);
    return parts.join(" \u00b7 ");
  }

  function buildCellHtml(d, ctx) {
    if (d && d.future && ctx?.isCalendarYear && d.date && ctx.yearEndIso && d.date <= ctx.yearEndIso) {
      return `<span class="v9-heat-cell is-future-day" data-date="${V9.escHtml(d.date)}" data-level="0" title="${V9.escHtml(formatCalendarDate(d.date) + " \u00b7 Upcoming")}"></span>`;
    }
    if (!d || d.future) return `<span class="v9-heat-cell is-future" data-level="0" aria-hidden="true"></span>`;
    const cls = ["v9-heat-cell"];
    if (!d.in_window) cls.push("is-out");
    const isSel = ctx.selectedDate === d.date;
    if (isSel) cls.push("is-selected");
    const lvl = computeMetricLevel(d, ctx.metric, ctx.quartiles), readout = formatReadoutText(d, ctx.metric, ctx.winTag), outTitle = d.in_window ? "" : " (outside window)";
    const sess = Number(d.sessions || 0);
    const titleTxt = `${formatCalendarDate(d.date)}: ${fmtHeatNum(d.steps || 0)} steps, ${fmtHeatNum(d.tokens || 0)} tokens, ${sess} ${sess === 1 ? "session" : "sessions"}${outTitle}`;
    return `<button type="button" role="gridcell" class="${cls.join(" ")}" data-level="${lvl}" data-date="${V9.escHtml(d.date)}" data-out="${d.in_window ? "0" : "1"}" data-readout="${V9.escHtml(readout)}" aria-selected="${isSel ? "true" : "false"}" aria-label="${V9.escHtml(readout)}" tabindex="${ctx.tabAnchorDate === d.date ? "0" : "-1"}" title="${V9.escHtml(titleTxt)}"></button>`;
  }

  function buildGridRowsHtml(cols, ctx) {
    let rowsHtml = "";
    for (let r = 0; r < 7; r += 1) {
      let rowCells = "";
      for (let colIdx = 0; colIdx < cols.length; colIdx += 1) rowCells += buildCellHtml(cols[colIdx][r], ctx);
      rowsHtml += `<div class="v9-heat-row" role="row">${rowCells}</div>`;
    }
    return rowsHtml;
  }

  function updateInspectReadout(inspectEl, cellEl, isPreview) {
    if (!inspectEl) return;
    if (!cellEl) { inspectEl.textContent = IDLE_INSPECT_TEXT; return; }
    const lvl = cellEl.getAttribute("data-level") || "0", isOut = cellEl.getAttribute("data-out") === "1", txt = cellEl.getAttribute("data-readout") || "";
    const swCls = ["v9-heat-inspect-swatch", isOut ? "is-out" : "", isPreview ? "is-preview" : ""].filter(Boolean).join(" ");
    inspectEl.innerHTML = `<span class="${swCls}" data-level="${V9.escHtml(lvl)}" aria-hidden="true"></span><span class="v9-heat-inspect-txt">${V9.escHtml(txt)}</span>`;
  }

  function findSpatialCandidate(gridEl, currentEl, key) {
    if (!gridEl || !currentEl || typeof currentEl.getBoundingClientRect !== "function") return null;
    const isHoriz = key === "ArrowLeft" || key === "ArrowRight";
    const cur = currentEl.getBoundingClientRect();
    const curCx = (cur.left + cur.right) / 2;
    const curCy = (cur.top + cur.bottom) / 2;
    const tol = 2;
    const all = Array.from(gridEl.querySelectorAll("button.v9-heat-cell"));
    const candidates = [];
    for (const el of all) {
      if (el === currentEl) continue;
      if (typeof el.checkVisibility === "function" && !el.checkVisibility()) continue;
      const r = el.getBoundingClientRect();
      if (!r || r.width <= 0 || r.height <= 0) continue;
      let gap = -1;
      if (key === "ArrowRight" && r.left >= cur.right - tol) gap = Math.max(0, r.left - cur.right);
      else if (key === "ArrowLeft" && r.right <= cur.left + tol) gap = Math.max(0, cur.left - r.right);
      else if (key === "ArrowDown" && r.top >= cur.bottom - tol) gap = Math.max(0, r.top - cur.bottom);
      else if (key === "ArrowUp" && r.bottom <= cur.top + tol) gap = Math.max(0, cur.top - r.bottom);
      if (gap < 0) continue;
      const overlaps = isHoriz ? (r.top < cur.bottom - 1 && r.bottom > cur.top + 1) : (r.left < cur.right - 1 && r.right > cur.left + 1);
      const perp = isHoriz ? Math.abs(((r.top + r.bottom) / 2) - curCy) : Math.abs(((r.left + r.right) / 2) - curCx);
      candidates.push({ el, gap, overlaps, perp });
    }
    if (!candidates.length) return null;
    const aligned = candidates.filter((c) => c.overlaps);
    if (!aligned.length) return null;
    aligned.sort((a, b) => a.gap - b.gap || a.perp - b.perp);
    return aligned[0].el;
  }

  function bindHeatmapEvents(gridEl, inspectEl) {
    const pinCell = (cellEl, shouldFocus) => {
      if (!cellEl) return;
      gridEl.querySelectorAll("button.v9-heat-cell[tabindex='0'], button.v9-heat-cell.is-selected").forEach((prev) => {
        prev.classList.remove("is-selected");
        prev.setAttribute("aria-selected", "false");
        prev.setAttribute("tabindex", "-1");
      });
      cellEl.classList.add("is-selected");
      cellEl.setAttribute("aria-selected", "true");
      cellEl.setAttribute("tabindex", "0");
      V9.state.heatSelectedDate = cellEl.getAttribute("data-date") || "";
      updateInspectReadout(inspectEl, cellEl, false);
      if (shouldFocus) {
        cellEl.focus();
        if (typeof cellEl.scrollIntoView === "function") cellEl.scrollIntoView({ block: "nearest", inline: "nearest" });
      }
    };
    gridEl.querySelectorAll("button.v9-heat-cell").forEach((cell) => {
      cell.addEventListener("mouseenter", () => updateInspectReadout(inspectEl, cell, (cell.getAttribute("data-date") || "") !== V9.state.heatSelectedDate));
      cell.addEventListener("click", () => pinCell(cell, false));
    });
    gridEl.addEventListener("mouseleave", () => updateInspectReadout(inspectEl, gridEl.querySelector("button.v9-heat-cell.is-selected"), false));
    gridEl.addEventListener("keydown", (ev) => {
      if (ev.altKey || ev.ctrlKey || ev.metaKey || ev.shiftKey) return;
      const target = ev.target && ev.target.closest ? ev.target.closest("button.v9-heat-cell") : null;
      if (!target || !gridEl.contains(target)) return;
      if (ev.key === "Home" || ev.key === "End") {
        const cells = Array.from(gridEl.querySelectorAll("button.v9-heat-cell"))
          .sort((a, b) => String(a.getAttribute("data-date") || "").localeCompare(String(b.getAttribute("data-date") || "")));
        const jump = ev.key === "Home" ? cells[0] : cells[cells.length - 1];
        if (!jump) return;
        ev.preventDefault();
        pinCell(jump, true);
        return;
      }
      if (!["ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight"].includes(ev.key)) return;
      const cand = findSpatialCandidate(gridEl, target, ev.key);
      if (!cand) return;
      ev.preventDefault();
      pinCell(cand, true);
    });
  }

  let lastHeatBundle = null;
  let lastHeatWidth = 0;
  let lastHeatVw = 0;
  let heatResizeTimer = null;
  let heatWinResizeBound = false;

  function scheduleHeatResize(host, entryW) {
    const activeBundle = (V9.state && V9.state.bundle) || lastHeatBundle;
    if (!activeBundle) return;
    const curW = Number((host && host.clientWidth) || entryW || 0), curVw = Number(window.innerWidth || 0);
    if ((!curW && !curVw) || (Math.abs(curW - lastHeatWidth) < 2 && Math.abs(curVw - lastHeatVw) < 2)) return;
    clearTimeout(heatResizeTimer);
    heatResizeTimer = setTimeout(() => {
      const targetHost = document.getElementById("v9HeatHost") || host;
      const nextBundle = (V9.state && V9.state.bundle) || lastHeatBundle;
      if (nextBundle && targetHost && (targetHost.clientWidth || curVw)) renderHeatmap(nextBundle);
    }, 80);
  }

  function ensureHeatResizeHook(host) {
    if (!host || !host.dataset) return;
    if (!host.dataset.v9HeatResizeBound) {
      host.dataset.v9HeatResizeBound = "1";
      if (typeof ResizeObserver === "function") {
        new ResizeObserver((entries) => {
          const ew = entries && entries[0] && entries[0].contentRect ? Number(entries[0].contentRect.width || 0) : 0;
          scheduleHeatResize(host, ew);
        }).observe(host);
      }
    }
    if (!heatWinResizeBound && typeof window.addEventListener === "function") {
      heatWinResizeBound = true;
      window.addEventListener("resize", () => scheduleHeatResize(document.getElementById("v9HeatHost") || host, 0));
    }
  }

  function reset() { clearTimeout(heatResizeTimer); heatResizeTimer = null; lastHeatBundle = null; lastHeatWidth = 0; lastHeatVw = 0; }

  function syncMonthClip(host) {
    const scroll = !host ? null : ((typeof host.querySelector === "function" && host.querySelector(".v9-heat-scroll")) || (host.classList?.contains?.("v9-heat-scroll") ? host : null));
    if (!scroll || !scroll.clientWidth) return;
    const sl = Number(scroll.scrollLeft || 0), vr = sl + Number(scroll.clientWidth || 0);
    const qRoot = typeof scroll.querySelectorAll === "function" ? scroll : host;
    const labels = qRoot && typeof qRoot.querySelectorAll === "function" ? qRoot.querySelectorAll(".v9-heat-month-lbl") : [];
    for (const lbl of labels || []) {
      const rawX = (lbl.dataset && lbl.dataset.x !== undefined && lbl.dataset.x !== "") ? lbl.dataset.x : lbl.getAttribute?.("data-x");
      const x = Number(rawX ?? 0) || 0, w = Number(lbl.offsetWidth || 0);
      const clipped = x < sl || (w > 0 && x + w > vr);
      lbl.hidden = clipped;
      if (lbl.style) lbl.style.visibility = clipped ? "hidden" : "";
    }
  }

  function snapScrollRight(host) {
    const scrollEl = host && typeof host.querySelector === "function" ? host.querySelector(".v9-heat-scroll") : null;
    if (!scrollEl) return;
    if (typeof scrollEl.addEventListener === "function" && !scrollEl.dataset?.monthClipBound) {
      if (scrollEl.dataset) scrollEl.dataset.monthClipBound = "1";
      scrollEl.addEventListener("scroll", () => syncMonthClip(host), { passive: true });
    }
    const apply = () => {
      const sw = Number(scrollEl.scrollWidth || 0), cw = Number(scrollEl.clientWidth || 0);
      if (sw > 0 && (!cw || sw > cw)) scrollEl.scrollLeft = Math.max(0, sw - cw);
      syncMonthClip(host);
    };
    apply();
    if (typeof window.requestAnimationFrame === "function") window.requestAnimationFrame(apply);
    else if (typeof requestAnimationFrame === "function") requestAnimationFrame(apply);
  }

  function renderHeatmap(b) {
    const host = document.getElementById("v9HeatHost"), summaryEl = document.getElementById("v9HeatSummary"), weeksBtn = document.getElementById("v9HeatWeeksBtn");
    if (!host) return;
    lastHeatBundle = b;
    lastHeatWidth = Number(host.clientWidth || 0); lastHeatVw = Number(window.innerWidth || 0);
    ensureHeatResizeHook(host);
    const raw = Array.isArray(b && b.heatmap_series) ? b.heatmap_series : [];
    if (!raw.length) {
      host.innerHTML = `<div class="v9-empty">No activity history recorded yet.</div>`;
      if (summaryEl) summaryEl.textContent = "";
      return;
    }
    if (V9.state) V9.state.heatWeeks = 53;
    if (weeksBtn) { weeksBtn.hidden = true; weeksBtn.classList?.add?.("hidden"); if (weeksBtn.style) weeksBtn.style.display = "none"; }
    const { series: normSeries, hm, isCalendarYear, targetYear } = normalizeHeatmapSeries(raw, b);
    const yearEndIso = isCalendarYear ? `${targetYear}-12-31` : "", reqWeeks = isCalendarYear ? Math.max(53, Math.ceil(normSeries.length / 7)) : 53;
    const { cols, keepCols } = buildWeeksMatrix(normSeries, reqWeeks, { keepFutureCols: isCalendarYear });
    const { cellPx, gapPx, pitch, gridW, gridH } = resolveGridGeometry(keepCols, host);
    const monthLabels = buildMonthLabels(cols, { includeFuture: isCalendarYear });
    const rawMetric = String(V9.state?.metric || "steps").toLowerCase();
    const metric = rawMetric === "tokens" ? "tokens" : "steps";
    const nonFuture = normSeries.filter((d) => d && !d.future), rawNonFuture = raw.filter((d) => d && !d.future);
    const winVals = nonFuture.filter((d) => d.in_window).map((d) => getMetricValue(d, metric)).filter((v) => v > 0);
    const fbSrc = nonFuture.some((d) => getMetricValue(d, metric) > 0) ? nonFuture : rawNonFuture;
    const quartiles = computeQuartiles(winVals.length >= 4 ? winVals : fbSrc.map((d) => getMetricValue(d, metric)).filter((v) => v > 0));
    const activeCount = nonFuture.filter((d) => d.in_window && Number(d.steps || 0) > 0).length;
    const spanLbl = isCalendarYear ? `${targetYear} calendar (${keepCols}w)` : (hm === "rolling" ? `Rolling ${keepCols}w` : `${keepCols}w view`);
    if (summaryEl) summaryEl.textContent = `${spanLbl} \u00b7 ${activeCount} active ${activeCount === 1 ? "day" : "days"} in window \u00b7 ${metric}`;

    const winTag = resolveWindowTag(b && b.period), periodKey = resolvePeriodKey(b, raw);
    const { selectedDate, tabAnchorDate } = resolveSelectedAndTabAnchor(cols, periodKey);
    const monthCellsHtml = monthLabels.map((lbl, idx) => (lbl && idx * pitch <= Math.max(0, gridW - 20) ? `<span class="v9-heat-month-lbl" data-x="${idx * pitch}" style="inset-inline-start:${idx * pitch}px">${V9.escHtml(lbl)}</span>` : "")).join("");
    const gridHtml = buildGridRowsHtml(cols, { metric, quartiles, winTag, selectedDate, tabAnchorDate, isCalendarYear, yearEndIso });
    const dividerPath = buildMonthDividerPath(cols, cellPx, gapPx, { includeFuture: isCalendarYear, yearEndIso }), svgPath = dividerPath ? `<path class="v9-heat-divider-path" d="${dividerPath}"></path>` : "";
    const keysHtml = [0, 1, 2, 3, 4].map((lv) => `<span class="v9-heat-key" style="background:var(--v9-heat-${lv})"></span>`).join("");
    const dowSpans = "<span>Mon</span><span>Tue</span><span>Wed</span><span>Thu</span><span>Fri</span><span>Sat</span><span>Sun</span>";
    const heatVars = `--v9-heat-cell:${cellPx}px;--v9-heat-gap:${gapPx}px`;

    host.innerHTML = `<div class="v9-heat-rails" style="${heatVars}"><div class="v9-heat-dow v9-heat-dow-left" aria-hidden="true">${dowSpans}</div><div class="v9-heat-scroll" style="display:flex;overflow-x:auto"><div class="v9-heat-layout" style="${heatVars};margin-inline:auto;max-inline-size:none;flex:0 0 auto"><div class="v9-heat-main"><div class="v9-heat-months" style="inline-size:${gridW}px">${monthCellsHtml}</div>
      <div class="v9-heat-grid-wrap" style="inline-size:${gridW}px;block-size:${gridH}px">
        <div class="v9-heat-grid" style="grid-template-columns:repeat(${keepCols},${cellPx}px)" role="grid" aria-label="Activity heatmap calendar">${gridHtml}</div>
        <svg class="v9-heat-divider-svg" viewBox="0 0 ${gridW} ${gridH}" width="${gridW}" height="${gridH}" aria-hidden="true">${svgPath}</svg>
      </div></div></div></div><div class="v9-heat-dow v9-heat-dow-right" aria-hidden="true">${dowSpans}</div></div>
      <div class="v9-heat-foot"><span id="v9HeatInspect" class="v9-heat-inspect">${V9.escHtml(IDLE_INSPECT_TEXT)}</span><span class="v9-heat-scale" style="color:var(--text-muted);opacity:0.88;font-size:var(--ts-xs);gap:4px">Less${keysHtml}More</span></div>`;

    const gridEl = typeof host.querySelector === "function" ? host.querySelector(".v9-heat-grid") : null, inspectEl = document.getElementById("v9HeatInspect");
    updateInspectReadout(inspectEl, gridEl ? gridEl.querySelector("button.v9-heat-cell.is-selected") : null, false);
    if (gridEl) bindHeatmapEvents(gridEl, inspectEl);
    snapScrollRight(host);
  }

  V9.Heatmap = {
    renderHeatmap, buildWeeksMatrix, buildMonthLabels, resolveGridGeometry, buildMonthDividerPath,
    computeQuartiles, computeMetricLevel, formatCalendarDate, resolveWindowTag, findSpatialCandidate,
    normalizeHeatmapSeries, resolveHeatMode, syncMonthClip, reset,
  };
})();
