/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 -- Period-by-Resolution 3x7 Grid, DPI Muting, Re-Binner & Keyboard Nav */
((global) => {
  "use strict";
  const root = global && global.window ? global.window : global;
  const V9 = (root.AgyV9 = root.AgyV9 || root.V9 || {});
  if (!root.V9) root.V9 = V9;

  const COLUMNS = Object.freeze(["month", "quarter", "year"]);
  const ROWS = Object.freeze(["6h", "12h", "1d", "2d", "1w", "2w", "1mo"]);
  const COL_LABELS = Object.freeze({
    to_date: Object.freeze({ month: "MTD", quarter: "QTD", year: "YTD" }),
    rolling: Object.freeze({ month: "30d", quarter: "90d", year: "52w" }),
  });
  const ROW_LABELS = Object.freeze({ "6h": "6h", "12h": "12h", "1d": "1d", "2d": "2d", "1w": "1w", "2w": "2w", "1mo": "1mo" });
  const CADENCE_TAGS = Object.freeze({ "6h": "(6h)", "12h": "(12h)", "1d": "(Daily)", "2d": "(2-Day)", "1w": "(Weekly)", "2w": "(2-Week)", "1mo": "(Monthly)" });
  const CADENCE_LABELS = Object.freeze({ "6h": "6h", "12h": "12h", "1d": "Daily", "2d": "2-Day", "1w": "Weekly", "2w": "2-Week", "1mo": "Monthly" });
  const STEP_HOURS = Object.freeze({ "6h": 6, "12h": 12, "1d": 24, "2d": 48, "1w": 168, "2w": 336, "1mo": 720 });
  const MAX_RENDERABLE_BUCKETS = 420;

  const DAY_MS = 86400000;
  const MON_EPOCH = 4; // 1970-01-05 is the first UTC Monday (dayNum 4).
  const ISO_DAY_RE = /^(\d{4})-(\d{2})-(\d{2})/;
  const TS_RE = /^(\d{4}-\d{2}-\d{2})(?:[T\s](\d{1,2}):(\d{2}))?/;
  const HOUR_RE = /[T\s]\d{1,2}:\d{2}/;
  const popCtxMap = typeof WeakMap === "function" ? new WeakMap() : null;
  const popCbMap = typeof WeakMap === "function" ? new WeakMap() : null;
  const popBoundSet = typeof WeakSet === "function" ? new WeakSet() : null;

  const pad2 = (n) => String(Math.floor(n)).padStart(2, "0");
  const normMode = (m) => (m === "rolling" ? "rolling" : "to_date");
  const normRes = (r) => (ROWS.includes(r) ? r : "1d");
  const normTf = (t) => String(t || "month").trim().toLowerCase() || "month";
  const isLeapYear = (y) => (y % 4 === 0 && y % 100 !== 0) || y % 400 === 0;
  const daysInMonth = (y, m) => new Date(Date.UTC(y, m, 0)).getUTCDate();
  const dayNumFromYmd = (y, m, d) => Math.floor(Date.UTC(y, m - 1, d) / DAY_MS);
  const isoFromDayNum = (dn) => new Date(dn * DAY_MS).toISOString().slice(0, 10);

  function parseIsoDay(iso) {
    const m = ISO_DAY_RE.exec(String(iso || ""));
    return m ? { y: Number(m[1]), m: Number(m[2]), d: Number(m[3]) } : null;
  }

  function parseTimestamp(raw) {
    const m = TS_RE.exec(String(raw || "").trim());
    if (!m) return null;
    const hr = m[2] != null ? Math.min(23, Math.max(0, Number(m[2]))) : 0;
    return { day: m[1], hasHour: m[2] != null, hour: Number.isFinite(hr) ? hr : 0 };
  }

  function mondayDayNum(isoDay) {
    const p = parseIsoDay(isoDay);
    if (!p) return 0;
    const dn = dayNumFromYmd(p.y, p.m, p.d);
    return dn - ((new Date(dn * DAY_MS).getUTCDay() + 6) % 7);
  }

  function periodMatches(bundle, tf, mode, offset) {
    const bp = bundle && bundle.period;
    if (!bp || normTf(bp.timeframe) !== tf || normMode(bp.horizon_mode) !== mode) return false;
    if (offset == null) return true;
    const bpOff = bp.offset != null ? (Math.trunc(Number(bp.offset)) || 0) : 0;
    return bpOff === (Math.trunc(Number(offset)) || 0);
  }

  function computeElapsedDays(tf, mode, bundle, offset, nowDate) {
    const t = normTf(tf), hm = normMode(mode);
    if (hm === "rolling") return { year: 364, quarter: 91, week: 7, day: 1 }[t] || 30;
    const off = offset != null
      ? (Math.trunc(Number(offset)) || 0)
      : (bundle?.period?.offset != null ? (Math.trunc(Number(bundle.period.offset)) || 0) : 0);
    if (periodMatches(bundle, t, hm, off) && bundle.period.start_date && bundle.period.end_date) {
      const s = parseIsoDay(bundle.period.start_date), e = parseIsoDay(bundle.period.end_date);
      if (s && e) return Math.max(1, dayNumFromYmd(e.y, e.m, e.d) - dayNumFromYmd(s.y, s.m, s.d) + 1);
    }
    const cand = nowDate instanceof Date ? nowDate : (nowDate ? new Date(nowDate) : new Date());
    const now = Number.isFinite(cand.getTime()) ? cand : new Date();
    const y = now.getFullYear(), m = now.getMonth() + 1, d = now.getDate();
    if (t === "month") {
      if (off === 0) return Math.max(1, d);
      const idx = y * 12 + (m - 1) + off;
      return Math.max(1, daysInMonth(Math.floor(idx / 12), ((idx % 12) + 12) % 12 + 1));
    }
    if (t === "quarter") {
      const q0 = Math.floor((m - 1) / 3);
      if (off === 0) return Math.max(1, dayNumFromYmd(y, m, d) - dayNumFromYmd(y, q0 * 3 + 1, 1) + 1);
      const qIdx = y * 4 + q0 + off, ty = Math.floor(qIdx / 4), m1 = (((qIdx % 4) + 4) % 4) * 3 + 1;
      return Math.max(1, daysInMonth(ty, m1) + daysInMonth(ty, m1 + 1) + daysInMonth(ty, m1 + 2));
    }
    if (t === "year") {
      return off === 0 ? Math.max(1, dayNumFromYmd(y, m, d) - dayNumFromYmd(y, 1, 1) + 1) : (isLeapYear(y + off) ? 366 : 365);
    }
    if (t === "week") return off === 0 ? ((new Date(dayNumFromYmd(y, m, d) * DAY_MS).getUTCDay() + 6) % 7) + 1 : 7;
    return 1;
  }

  function estimateBucketCount(days, res) {
    const d = Math.max(1, Math.floor(Number(days) || 1));
    if (res === "6h") return d * 4;
    if (res === "12h") return d * 2;
    if (res === "2d") return Math.ceil(d / 2);
    if (res === "1w") return Math.ceil(d / 7);
    if (res === "2w") return Math.ceil(d / 14);
    if (res === "1mo") return d <= 31 ? 1 : Math.max(2, Math.round(d / 30.44));
    return d;
  }

  function isBillingViewActive() {
    if (V9.state && (V9.state.cockpitView === "billing" || V9.state.surfaceView === "billing")) return true;
    if (typeof document === "undefined") return false;
    const bv = document.getElementById("v9BillingView");
    return Boolean(bv && bv.classList && !bv.classList.contains("hidden"));
  }

  function containerToPlotWidth(containerW, rightPad = 16) {
    const cw = Number(containerW || 0);
    const rp = rightPad == null ? 16 : Number(rightPad);
    return cw > 0 ? Math.max(200, Math.round(cw - (52 + rp))) : 0;
  }

  function measureActivePlotWidth(fallbackW) {
    if (typeof document !== "undefined") {
      const ids = isBillingViewActive()
        ? ["v9DailyPoolCostChart", "v9ProjectCostOverTimeChart", "v9ModelChart"]
        : ["v9ModelChart", "v9DailyPoolCostChart", "v9ProjectCostOverTimeChart"];
      for (let i = 0; i < ids.length; i += 1) {
        const el = document.getElementById(ids[i]);
        const cw = el ? Number(el.clientWidth || 0) : 0;
        if (cw > 0) return containerToPlotWidth(cw, 16);
      }
    }
    const winW = typeof root.innerWidth === "number" && root.innerWidth > 0 ? root.innerWidth : 1024;
    return Math.max(200, Math.round(Number(fallbackW) > 0 ? Number(fallbackW) : (winW - 108)));
  }

  function detectSubDayAvailable(tf, mode, days, opts) {
    if (typeof opts.subDayAvailable === "boolean") return opts.subDayAvailable;
    if (days > 92) return false;
    const ms = opts.bundle && opts.bundle.model_series;
    if (periodMatches(opts.bundle, tf, mode, opts.offset) && ms && Array.isArray(ms.dates) && ms.dates.length) {
      if (ms.step_hours != null && Number.isFinite(Number(ms.step_hours)) && Number(ms.step_hours) < 24) return true;
      return ms.dates.some((dt) => HOUR_RE.test(String(dt || "")));
    }
    return days <= 92;
  }

  function shouldHideDotsForBars(barCount, widthPx) {
    const w = Number(widthPx || 0);
    return w > 0 && (w / Math.max(1, Number(barCount || 0))) < 8;
  }

  function evaluateCellState(tf, mode, res, plotWidth, opts) {
    const o = opts || {}, t = normTf(tf), hm = normMode(mode), r = normRes(res);
    const days = computeElapsedDays(t, hm, o.bundle, o.offset, o.nowDate);
    const w = Math.max(200, Number(plotWidth) > 0 ? Number(plotWidth) : measureActivePlotWidth());
    const subDayAvailable = detectSubDayAvailable(t, hm, days, o);
    const bucketCount = estimateBucketCount(days, r);
    const pitch = w / Math.max(1, bucketCount), barWidth = Math.min(28, pitch * 0.72);
    const allowCompactYearWeek = t === "year" && r === "1w" && pitch >= 5;
    const allowDenseHorizon = ((t === "year" && (r === "1d" || r === "2d")) || (t === "quarter" && (r === "6h" || r === "12h"))) && w >= 760 && bucketCount <= MAX_RENDERABLE_BUCKETS && pitch >= 2.0;
    let muted = false, reason = "";
    if (bucketCount < 2) { muted = true; reason = "Fewer than 2 bars"; }
    else if ((r === "6h" || r === "12h") && !subDayAvailable) { muted = true; reason = "Daily base slots only (>92d)"; }
    else if (bucketCount > MAX_RENDERABLE_BUCKETS) { muted = true; reason = `Exceeds ${MAX_RENDERABLE_BUCKETS}-bar cap`; }
    else if (barWidth < 6 && !allowCompactYearWeek && !allowDenseHorizon) { muted = true; reason = "Bars narrower than 6px"; }
    return { tf: t, mode: hm, res: r, days, bucketCount, pitch, barWidth, muted, hideDots: pitch < 8 || barWidth < 6, reason };
  }

  function evaluateGridMatrix(mode, plotWidth, opts) {
    const hm = normMode(mode);
    const w = Math.max(200, Number(plotWidth) > 0 ? Number(plotWidth) : measureActivePlotWidth());
    const cells = ROWS.map((res) => COLUMNS.map((tf) => evaluateCellState(tf, hm, res, w, opts)));
    return { mode: hm, plotWidth: w, cols: COLUMNS, rows: ROWS, cells };
  }

  function autoCoarsenResolution(tf, mode, res, plotWidth, opts) {
    const r = normRes(res);
    if (!evaluateCellState(tf, mode, r, plotWidth, opts).muted) return r;
    const idx = ROWS.indexOf(r);
    for (let i = idx + 1; i < ROWS.length; i += 1) {
      if (!evaluateCellState(tf, mode, ROWS[i], plotWidth, opts).muted) return ROWS[i];
    }
    for (let i = 0; i < idx; i += 1) {
      if (!evaluateCellState(tf, mode, ROWS[i], plotWidth, opts).muted) return ROWS[i];
    }
    return "1w";
  }

  function defaultResolutionFor(tf, mode, bundle, plotWidth, opts) {
    const o = Object.assign({ bundle }, opts || {}), t = normTf(tf), hm = normMode(mode);
    const days = computeElapsedDays(t, hm, bundle, o.offset, o.nowDate);
    const w = Number(plotWidth) > 0 ? Number(plotWidth) : measureActivePlotWidth();
    const isNarrowVp = (typeof root.innerWidth === "number" && root.innerWidth > 0 && root.innerWidth < 1024) || w < 900;
    // Default MTD/30d to "1d" daily bars on <1024px viewports (and >=1024px), auto-coarsened if narrow.
    let baseRes = "1d";
    if (t === "year") baseRes = days <= 92 ? "1d" : "1w";
    else if (t === "month" && isNarrowVp) baseRes = "1d";
    return autoCoarsenResolution(t, hm, baseRes, plotWidth, o);
  }

  function bucketKeyFor(ts, res) {
    if (res === "6h") return `${ts.day} ${pad2(Math.floor(ts.hour / 6) * 6)}:00`;
    if (res === "12h") return `${ts.day} ${pad2(Math.floor(ts.hour / 12) * 12)}:00`;
    if (res === "1d") return ts.day;
    if (res === "2d") {
      const p = parseIsoDay(ts.day);
      return p ? isoFromDayNum(Math.floor(dayNumFromYmd(p.y, p.m, p.d) / 2) * 2) : ts.day;
    }
    if (res === "1w") return isoFromDayNum(mondayDayNum(ts.day));
    if (res === "2w") return isoFromDayNum(Math.floor((mondayDayNum(ts.day) - MON_EPOCH) / 14) * 14 + MON_EPOCH);
    return `${ts.day.slice(0, 7)}-01`;
  }

  function binSeries(rawDates, layersObj, keys, targetRes, opts) {
    const o = opts || {}, dates = Array.isArray(rawDates) ? rawDates : [];
    const src = layersObj && typeof layersObj === "object" ? layersObj : {};
    const keyList = Array.isArray(keys) && keys.length ? keys : Object.keys(src);
    const hasHourly = dates.some((d) => HOUR_RE.test(String(d || "")));
    const req = normRes(targetRes);
    const effRes = (req === "6h" || req === "12h") && !hasHourly ? "1d" : req;
    const buckets = new Map();
    for (let i = 0; i < dates.length; i += 1) {
      const ts = parseTimestamp(dates[i]);
      if (!ts) continue;
      const bKey = bucketKeyFor(ts, effRes);
      let entry = buckets.get(bKey);
      if (!entry) { entry = keyList.map(() => 0); buckets.set(bKey, entry); }
      for (let k = 0; k < keyList.length; k += 1) {
        const arr = src[keyList[k]], v = Array.isArray(arr) ? Number(arr[i]) : 0;
        if (Number.isFinite(v)) entry[k] += v;
      }
    }
    const sortedKeys = Array.from(buckets.keys()).sort();
    let start = 0, end = sortedKeys.length - 1;
    if (!(o.keepEmpty && sortedKeys.length <= 35) && sortedKeys.length) {
      while (start <= end && !buckets.get(sortedKeys[start]).some((v) => v !== 0)) start += 1;
      while (end >= start && !buckets.get(sortedKeys[end]).some((v) => v !== 0)) end -= 1;
    }
    const outDates = start <= end ? sortedKeys.slice(start, end + 1) : [], layers = {};
    for (let k = 0; k < keyList.length; k += 1) layers[keyList[k]] = outDates.map((bk) => buckets.get(bk)[k]);
    return {
      dates: outDates, layers, stepHours: STEP_HOURS[effRes] || 24, binNote: effRes,
      cadenceTag: CADENCE_TAGS[effRes] || "(Daily)", cadenceLabel: CADENCE_LABELS[effRes] || "Daily",
      hideDots: shouldHideDotsForBars(outDates.length, o.plotWidth || 0),
    };
  }

  function formatTriggerLabels(baseFmt, res, period) {
    const fmt = baseFmt && typeof baseFmt === "object" ? baseFmt : {};
    const p = period && typeof period === "object" ? period : {};
    const effRes = ROWS.includes(res) ? res : (ROWS.includes(p.resolution) ? p.resolution : "");
    const rawLong = String(fmt.longText || "").trim(), rawShort = String(fmt.shortText || "").trim(), rawTitle = String(fmt.fullTitle || "").trim();
    if (!effRes) return { longText: rawLong, shortText: rawShort, fullTitle: rawTitle };
    const sep = " \u00b7 ", tok = `${sep}${effRes}`;
    const longParts = rawLong ? rawLong.split(sep) : [];
    const longText = longParts.length >= 2
      ? (longParts[1] === effRes ? rawLong : `${longParts[0]}${tok}${sep}${longParts.slice(1).join(sep)}`)
      : (rawLong ? `${rawLong}${tok}` : effRes);
    const shortHead = rawShort ? rawShort.split(sep)[0] : (COL_LABELS[normMode(p.horizon_mode)][normTf(p.timeframe)] || "");
    const shortText = shortHead ? `${shortHead}${tok}` : effRes;
    const lbl = CADENCE_LABELS[effRes] || effRes;
    const suffix = lbl !== effRes ? `${lbl} (${effRes})` : effRes;
    const fullTitle = rawTitle
      ? (rawTitle.includes(`(${effRes})`) || rawTitle.endsWith(tok) ? rawTitle : `${rawTitle}${sep}${suffix}`)
      : suffix;
    return { longText, shortText, fullTitle };
  }

  function createEl(doc, tag, cls, attrs, text) {
    const el = doc.createElement(tag);
    if (cls) el.className = cls;
    if (attrs) Object.keys(attrs).forEach((k) => { if (attrs[k] != null) el.setAttribute(k, String(attrs[k])); });
    if (text != null) el.textContent = text;
    return el;
  }

  function buildPopoverMarkup(popEl, initialMode) {
    const doc = popEl.ownerDocument || (typeof document !== "undefined" ? document : null);
    if (!doc) return;
    while (popEl.firstChild) popEl.removeChild(popEl.firstChild);
    const hm = normMode(initialMode);
    const sw = createEl(doc, "div", "v9-pgrid-mode-switch", { role: "group", "aria-label": "Window mode", "data-active-mode": hm });
    sw.appendChild(createEl(doc, "span", "v9-pgrid-mode-thumb", { "aria-hidden": "true" }));
    sw.appendChild(createEl(doc, "button", "v9-pgrid-mode-btn", { type: "button", "data-v9-mode-tab": "to_date", "aria-pressed": hm === "to_date" ? "true" : "false" }, "To Date"));
    sw.appendChild(createEl(doc, "button", "v9-pgrid-mode-btn", { type: "button", "data-v9-mode-tab": "rolling", "aria-pressed": hm === "rolling" ? "true" : "false" }, "Rolling"));
    popEl.appendChild(sw);
    const grid = createEl(doc, "div", "v9-pgrid-matrix", { role: "grid", "aria-label": "Period and resolution" });
    const headRow = createEl(doc, "div", "v9-pgrid-row v9-pgrid-head", { role: "row" });
    headRow.appendChild(createEl(doc, "span", "v9-pgrid-corner", { role: "columnheader", "aria-label": "Resolution" }, "Res"));
    COLUMNS.forEach((tf) => headRow.appendChild(createEl(doc, "span", "v9-pgrid-col-lbl", { role: "columnheader", "data-v9-pgrid-col": tf }, COL_LABELS[hm][tf])));
    grid.appendChild(headRow);
    ROWS.forEach((res) => {
      const row = createEl(doc, "div", "v9-pgrid-row", { role: "row" });
      row.appendChild(createEl(doc, "span", "v9-pgrid-row-lbl", { role: "rowheader" }, ROW_LABELS[res]));
      COLUMNS.forEach((tf) => row.appendChild(createEl(doc, "button", "v9-pgrid-cell", {
        type: "button", role: "gridcell", "data-v9-tf": tf, "data-v9-res": res,
        "data-v9-mode": hm, "data-v9-pgrid-auto": "1", "aria-pressed": "false",
      }, ROW_LABELS[res])));
      grid.appendChild(row);
    });
    popEl.appendChild(grid);
  }

  function clampPopoverToViewport(popEl) {
    if (!popEl || popEl.classList?.contains?.("hidden") || !popEl.style) return null;
    if (typeof popEl.getBoundingClientRect !== "function") return null;
    const doc = popEl.ownerDocument || (typeof document !== "undefined" ? document : null);
    const win = (doc && doc.defaultView) || root;
    const vw = Math.max(240, Math.min(
      Number(win?.innerWidth) || 1024,
      Number(doc?.documentElement?.clientWidth) || Infinity,
      Number(win?.visualViewport?.width) || Infinity
    ));
    const pad = 12, st = popEl.style;
    const clr = ["inset-inline-start", "inset-inline-end", "inset-block-start", "left", "right", "transform", "position", "inline-size", "max-block-size", "overflow-y"];
    if (typeof st.removeProperty === "function") clr.forEach((p) => st.removeProperty(p));
    else { st.insetInlineStart = ""; st.insetInlineEnd = ""; st.insetBlockStart = ""; st.left = ""; st.right = ""; st.transform = ""; st.position = ""; st.inlineSize = ""; st.maxBlockSize = ""; st.overflowY = ""; }
    const getCS = (win && typeof win.getComputedStyle === "function")
      ? win.getComputedStyle.bind(win)
      : (typeof getComputedStyle === "function" ? getComputedStyle : null);
    const isFixed = Boolean(getCS && getCS(popEl)?.position === "fixed");
    const rectW = (r) => (r.width > 0 ? r.width : Math.max(0, r.right - r.left));
    if (isFixed) {
      st.transform = "none";
      const r = popEl.getBoundingClientRect(), rw = rectW(r);
      if (rw > 0 && (r.left < pad || r.right > vw - pad)) {
        if (rw > vw - 2 * pad) { st.insetInlineStart = `${pad}px`; st.insetInlineEnd = "auto"; st.inlineSize = `${Math.max(216, Math.floor(vw - 2 * pad))}px`; }
        else { st.insetInlineEnd = "auto"; st.insetInlineStart = `${r.left < pad ? pad : Math.max(pad, Math.floor(vw - pad - rw))}px`; }
      }
      return popEl.getBoundingClientRect();
    }
    st.insetInlineEnd = "0";
    st.insetInlineStart = "auto";
    const r = popEl.getBoundingClientRect(), rw = rectW(r);
    if (rw <= 0) return r;
    if (rw > vw - 2 * pad) {
      const vh = Math.max(200, Number(win?.visualViewport?.height || win?.innerHeight || 720));
      const topPx = Math.max(pad, Math.min(Math.round(r.top || pad), vh - 120));
      st.position = "fixed"; st.transform = "none"; st.insetInlineStart = `${pad}px`; st.insetInlineEnd = "auto"; st.inlineSize = `${Math.max(216, Math.floor(vw - 2 * pad))}px`; st.insetBlockStart = `${topPx}px`; st.maxBlockSize = `${Math.max(120, vh - topPx - pad)}px`; st.overflowY = "auto";
      return popEl.getBoundingClientRect();
    }
    if (r.left < pad || r.right > vw - pad) {
      const op = popEl.offsetParent || popEl.parentElement;
      const opRect = op && typeof op.getBoundingClientRect === "function" ? op.getBoundingClientRect() : { left: 0, right: vw };
      if (r.right > vw - pad) {
        st.insetInlineStart = "auto"; st.insetInlineEnd = `${Math.ceil(opRect.right - (vw - pad))}px`;
        if (popEl.getBoundingClientRect().left < pad) { st.insetInlineEnd = "auto"; st.insetInlineStart = `${Math.ceil(pad - opRect.left)}px`; }
      } else {
        st.insetInlineEnd = "auto"; st.insetInlineStart = `${Math.ceil(pad - opRect.left)}px`;
        if (popEl.getBoundingClientRect().right > vw - pad) { st.insetInlineStart = "auto"; st.insetInlineEnd = `${Math.ceil(opRect.right - (vw - pad))}px`; }
      }
    }
    return popEl.getBoundingClientRect();
  }

  function syncPopover(opts) {
    const o = opts || {}, popEl = o.popEl || (typeof document !== "undefined" ? document.getElementById("v9PeriodPopover") : null);
    if (!popEl) return null;
    const prev = (popCtxMap && popCtxMap.get(popEl)) || {};
    const viewMode = normMode(o.mode != null ? o.mode : (prev.mode || V9.state?.mode || "to_date"));
    const selMode = normMode(o.selectedMode != null ? o.selectedMode : (o.mode != null && o.isPreview !== true ? o.mode : (prev.selectedMode || viewMode)));
    const selTf = normTf(o.tf != null ? o.tf : (prev.tf || V9.state?.timeframe || "month"));
    const selRes = normRes(o.res != null ? o.res : (prev.res || V9.state?.resolution || "1d"));
    const plotWidth = Math.max(200, Number(o.plotWidth) > 0 ? Number(o.plotWidth) : measureActivePlotWidth(prev.plotWidth));
    const evalOpts = {
      bundle: o.bundle !== undefined ? o.bundle : prev.bundle,
      offset: o.offset !== undefined ? o.offset : prev.offset,
      nowDate: o.nowDate !== undefined ? o.nowDate : prev.nowDate,
      subDayAvailable: o.subDayAvailable !== undefined ? o.subDayAvailable : prev.subDayAvailable,
    };
    if (popCtxMap) popCtxMap.set(popEl, Object.assign({ mode: viewMode, selectedMode: selMode, tf: selTf, res: selRes, plotWidth }, evalOpts));
    const sw = popEl.querySelector(".v9-pgrid-mode-switch");
    if (sw) sw.setAttribute("data-active-mode", viewMode);
    popEl.querySelectorAll("[data-v9-mode-tab]").forEach((tab) => tab.setAttribute("aria-pressed", tab.getAttribute("data-v9-mode-tab") === viewMode ? "true" : "false"));
    popEl.querySelectorAll("[data-v9-pgrid-col]").forEach((colEl) => {
      const col = colEl.getAttribute("data-v9-pgrid-col");
      if (COL_LABELS[viewMode][col]) colEl.textContent = COL_LABELS[viewMode][col];
    });
    const matrix = evaluateGridMatrix(viewMode, plotWidth, evalOpts), byKey = new Map();
    matrix.cells.forEach((row) => row.forEach((st) => byKey.set(`${st.tf}|${st.res}`, st)));
    popEl.querySelectorAll(".v9-pgrid-cell").forEach((btn) => {
      const tf = normTf(btn.getAttribute("data-v9-tf")), res = normRes(btn.getAttribute("data-v9-res"));
      const st = byKey.get(`${tf}|${res}`) || evaluateCellState(tf, viewMode, res, plotWidth, evalOpts);
      const active = !st.muted && tf === selTf && res === selRes && viewMode === selMode;
      const colLbl = COL_LABELS[viewMode][tf] || tf;
      const subMissing = (res === "6h" || res === "12h") && st.muted && st.reason.indexOf("Daily base") === 0;
      btn.setAttribute("data-v9-mode", viewMode);
      btn.setAttribute("data-hide-dots", st.hideDots ? "true" : "false");
      btn.setAttribute("aria-disabled", st.muted ? "true" : "false");
      btn.setAttribute("aria-pressed", active ? "true" : "false");
      btn.disabled = st.muted;
      btn.classList.toggle("is-active", active);
      btn.classList.toggle("is-muted", st.muted);
      btn.classList.toggle("is-hide-dots", !st.muted && st.hideDots);
      const barTxt = `${st.bucketCount} ${st.bucketCount === 1 ? "bar" : "bars"}`;
      const detail = st.muted ? st.reason : (st.hideDots ? `${barTxt}, dots hidden` : barTxt);
      btn.title = `${colLbl} \u00b7 ${CADENCE_LABELS[res] || res} \u00b7 ${detail}`;
      btn.setAttribute("aria-label", `${colLbl} ${res}, ${detail}`);
      if (btn.getAttribute("data-v9-pgrid-auto") === "1" || !btn.textContent.trim()) btn.textContent = subMissing ? "\u2014" : String(st.bucketCount);
    });
    if (!popEl.classList?.contains?.("hidden")) clampPopoverToViewport(popEl);
    return matrix;
  }

  function handleGridKeydown(e, popEl) {
    if (!e || !popEl) return false;
    const key = e.key, active = (typeof document !== "undefined" ? document.activeElement : null) || e.target;
    const tabs = Array.from(popEl.querySelectorAll("[data-v9-mode-tab]")), tabIdx = tabs.indexOf(active);
    if (tabIdx >= 0) {
      if (key === "ArrowLeft" || key === "ArrowRight") { e.preventDefault(); tabs[(tabIdx + 1) % tabs.length]?.focus?.(); return true; }
      if (key === "ArrowDown") {
        e.preventDefault();
        (popEl.querySelector(".v9-pgrid-cell.is-active:not(:disabled)") || popEl.querySelector(".v9-pgrid-cell:not(:disabled)"))?.focus?.();
        return true;
      }
      return false;
    }
    const cells = Array.from(popEl.querySelectorAll(".v9-pgrid-cell"));
    const enabled = cells.filter((el) => !el.disabled && el.getAttribute("aria-disabled") !== "true");
    if (!enabled.length) return false;
    if (key === "Home") { e.preventDefault(); enabled[0].focus?.(); return true; }
    if (key === "End") { e.preventDefault(); enabled[enabled.length - 1].focus?.(); return true; }
    const dirs = { ArrowUp: [-1, 0], ArrowDown: [1, 0], ArrowLeft: [0, -1], ArrowRight: [0, 1] };
    if (!dirs[key]) return false;
    const cur = cells.indexOf(active) >= 0 ? active : enabled[0];
    const r0 = ROWS.indexOf(cur.getAttribute("data-v9-res")), c0 = COLUMNS.indexOf(cur.getAttribute("data-v9-tf"));
    if (r0 < 0 || c0 < 0) return false;
    const [dr, dc] = dirs[key], grid = new Map();
    cells.forEach((el) => grid.set(`${ROWS.indexOf(el.getAttribute("data-v9-res"))}|${COLUMNS.indexOf(el.getAttribute("data-v9-tf"))}`, el));
    for (let r = r0 + dr, c = c0 + dc; r >= 0 && r < ROWS.length && c >= 0 && c < COLUMNS.length; r += dr, c += dc) {
      const cand = grid.get(`${r}|${c}`);
      if (cand && !cand.disabled && cand.getAttribute("aria-disabled") !== "true") { e.preventDefault(); cand.focus?.(); return true; }
    }
    e.preventDefault();
    return true;
  }

  function mount(popEl, callbacks) {
    if (!popEl) return null;
    if (popCbMap) popCbMap.set(popEl, callbacks || {});
    const hasValidMarkup = Boolean(
      popEl.querySelector(".v9-pgrid-mode-switch") &&
      popEl.querySelectorAll(".v9-pgrid-matrix .v9-pgrid-col-lbl").length === 3 &&
      popEl.querySelectorAll('.v9-pgrid-cell[data-v9-pgrid-auto="1"]').length === 21
    );
    if (!hasValidMarkup) {
      buildPopoverMarkup(popEl, V9.state?.mode || "to_date");
    }
    if (!popBoundSet || !popBoundSet.has(popEl)) {
      if (popBoundSet) popBoundSet.add(popEl);
      popEl.addEventListener("click", (e) => {
        const cbs = (popCbMap && popCbMap.get(popEl)) || callbacks || {};
        const tab = e.target && e.target.closest ? e.target.closest("[data-v9-mode-tab]") : null;
        if (tab && popEl.contains(tab)) {
          e.preventDefault(); e.stopPropagation();
          const nextMode = normMode(tab.getAttribute("data-v9-mode-tab"));
          syncPopover(Object.assign({}, (popCtxMap && popCtxMap.get(popEl)) || {}, { popEl, mode: nextMode, isPreview: true }));
          if (typeof cbs.onModePreview === "function") cbs.onModePreview(nextMode);
          else if (typeof cbs.onModeChange === "function") cbs.onModeChange(nextMode);
          return;
        }
        const cell = e.target && e.target.closest ? e.target.closest(".v9-pgrid-cell") : null;
        if (!cell || !popEl.contains(cell)) return;
        e.stopPropagation();
        if (cell.disabled || cell.getAttribute("aria-disabled") === "true") { e.preventDefault(); return; }
        const ctx = (popCtxMap && popCtxMap.get(popEl)) || {};
        const tf = normTf(cell.getAttribute("data-v9-tf")), res = normRes(cell.getAttribute("data-v9-res"));
        const mode = normMode(cell.getAttribute("data-v9-mode") || ctx.mode || V9.state?.mode);
        if (typeof cbs.onSelect === "function") cbs.onSelect({ tf, mode, res, state: evaluateCellState(tf, mode, res, ctx.plotWidth || measureActivePlotWidth(), ctx) });
      });
      popEl.addEventListener("keydown", (e) => handleGridKeydown(e, popEl));
      const doc = popEl.ownerDocument || (typeof document !== "undefined" ? document : null);
      const win = (doc && doc.defaultView) || root;
      const onViewportChange = () => {
        if (popEl && popEl.isConnected !== false && !popEl.classList?.contains?.("hidden")) clampPopoverToViewport(popEl);
      };
      if (win && typeof win.addEventListener === "function") win.addEventListener("resize", onViewportChange);
      const vv = win && win.visualViewport;
      if (vv && typeof vv.addEventListener === "function") {
        vv.addEventListener("resize", onViewportChange);
        vv.addEventListener("scroll", onViewportChange);
      }
    }
    return popEl;
  }

  function reset(popEl) {
    const target = popEl || (typeof document !== "undefined" ? document.getElementById("v9PeriodPopover") : null);
    if (popCtxMap && target) popCtxMap.delete(target);
  }

  V9.PeriodGrid = {
    COLUMNS, ROWS, COL_LABELS, ROW_LABELS, CADENCE_TAGS, CADENCE_LABELS, STEP_HOURS, MAX_RENDERABLE_BUCKETS,
    computeElapsedDays, estimateBucketCount, containerToPlotWidth, measureActivePlotWidth,
    evaluateCellState, evaluateGridMatrix, autoCoarsenResolution,
    defaultResolutionFor, shouldHideDotsForBars,
    binSeries, formatTriggerLabels, clampPopoverToViewport, mount, syncPopover, reset, handleGridKeydown,
  };
  if (typeof module !== "undefined" && module.exports) module.exports = V9.PeriodGrid;
})(typeof window !== "undefined" ? window : globalThis);
