/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 — Quota Pacer Mathematics (70/30 Trend Tail, Active Avg X-Intercept, 2-Window API Sync) */
(() => {
  const winRef = typeof window !== "undefined" ? window : globalThis;
  const gRef = typeof globalThis !== "undefined" ? globalThis : winRef;
  const V9 = (winRef.AgyV9 = winRef.AgyV9 || winRef.V9 || {});
  if (!winRef.V9 || typeof winRef.V9 !== "object") winRef.V9 = V9;
  if (gRef && typeof gRef === "object") {
    if (!gRef.AgyV9) gRef.AgyV9 = V9;
    if (!gRef.V9) gRef.V9 = V9;
  }

  /** Clamp percentage to [0, 100] rounded to 2 decimals. */
  const clampPct = (v) => (Number.isFinite(Number(v)) ? Math.round(Math.max(0, Math.min(100, Number(v))) * 100) / 100 : 0);
  /** Return finite number or null. */
  const numOrNull = (v) => (typeof v === "number" ? (Number.isFinite(v) ? v : null) : (typeof v === "string" && v.trim() !== "" && Number.isFinite(Number(v)) ? Number(v) : null));
  /** Normalize pool identifier to "google" or "claude". */
  const normPool = (p, id, lbl) => (/claude|partner|anthropic|gpt|openai/i.test(`${p || ""} ${id || ""} ${lbl || ""}`) ? "claude" : "google");
  /** Normalize window filter to "5h", "7d", or "all". */
  const normalizeWindowFilter = (win) => { const low = String(win || "all").trim().toLowerCase(); return low === "5h" ? "5h" : (/^(7d|wk|weekly)$/.test(low) ? "7d" : "all"); };

  /** Normalize pool filter into { google, partner, api } booleans. */
  function normalizePoolFilter(pf) {
    if (!pf || pf === "all") return { google: true, partner: true, api: true };
    if (typeof pf === "string") {
      const k = pf.trim().toLowerCase();
      return k === "google" ? { google: true, partner: false, api: false }
        : (k === "partner" || k === "claude" ? { google: false, partner: true, api: false }
          : (k === "api" ? { google: false, partner: false, api: true } : { google: true, partner: true, api: true }));
    }
    if (Array.isArray(pf) || pf instanceof Set) {
      const items = Array.from(pf).map((x) => String(x || "").toLowerCase());
      return items.includes("all") ? { google: true, partner: true, api: true }
        : { google: items.includes("google"), partner: items.includes("partner") || items.includes("claude"), api: items.includes("api") };
    }
    return typeof pf === "object" ? { google: Boolean(pf.google), partner: Boolean(pf.partner ?? pf.claude), api: Boolean(pf.api) } : { google: true, partner: true, api: true };
  }

  /** Resolve elapsed % from bucket elapsed_pct or reset_time countdown. */
  function resolveBucketElapsedPct(bk, defaultWinSec) {
    if (!bk || typeof bk !== "object") return 0;
    const el = numOrNull(bk.elapsed_pct);
    if (el !== null) return clampPct(el);
    if ((bk.has_active_reset === true || (bk.has_active_reset == null && !bk.standby && bk.cycle_state !== "STANDBY")) && bk.reset_time) {
      const rtMs = Date.parse(String(bk.reset_time)), winSec = Math.max(1, Number(bk.window_seconds || defaultWinSec));
      if (Number.isFinite(rtMs)) return clampPct(((winSec - Math.max(0, Math.min(winSec, (rtMs - Date.now()) / 1000))) / winSec) * 100);
    }
    return 0;
  }

  const parseIsoMs = (raw) => { if (raw == null || raw === "") return NaN; const ms = Date.parse(String(raw)); return Number.isFinite(ms) ? ms : NaN; };

  /** Pick effective min(5h, 7d) bottleneck percentage and window tag ("5h" | "7d"). */
  function resolvePoolBottleneck(rem5h, rem7d) {
    const r5 = numOrNull(rem5h) !== null ? clampPct(rem5h) : null, r7 = numOrNull(rem7d) !== null ? clampPct(rem7d) : null;
    if (r5 !== null && r7 !== null) return r7 < r5 - 0.05 ? { pct: r7, win: "7d", is7d: true } : { pct: r5, win: "5h", is7d: false };
    return r7 !== null ? { pct: r7, win: "7d", is7d: true } : (r5 !== null ? { pct: r5, win: "5h", is7d: false } : { pct: null, win: null, is7d: false });
  }

  /** Resolve shared API budget object from bundle or pacerDoc. */
  const resolveApiBudgetObj = (bundle, pacerDoc) => bundle?.gemini_api_budget || bundle?.quota_and_pools?.gemini_api_budget || pacerDoc?.gemini_api_budget || pacerDoc?.api_budget || null;

  /** Detect active provider spend-cap latch or exhausted 28d budget across bundle and pacerDoc. */
  function resolveApiCapInfo(bundle, pacerDoc) {
    const b = resolveApiBudgetObj(bundle, pacerDoc), qs = bundle?.quota_summary || pacerDoc?.quota_summary || null, st = String(b?.state || "").trim();
    const latch = b?.spend_cap_latch || pacerDoc?.spend_cap_latch || null, latched = Boolean(b?.spend_cap_reached || latch?.is_capped || latch?.active || /cap.?reached|spend.?cap/i.test(st) || bundle?.api_cap_reached || qs?.api_cap_reached || pacerDoc?.api_cap_reached || pacerDoc?.spend_cap_reached);
    const cfg = b && typeof b === "object" ? (b.configured !== false && !/^(not\s*configured|unconfigured)$/i.test(st)) : Boolean(pacerDoc?.api || qs?.api_configured || latched);
    if (!cfg) return { capped: false, configured: false, zeroLocalSpend: false, has28dExhausted: false, reason: "", shortTag: "", resetTime: "" };
    const w28 = b?.windows?.["28d"] || pacerDoc?.api?.["28d"] || bundle?.quota_and_pools?.pacer_summary?.api?.["28d"] || null, lim28 = numOrNull(w28?.limit_usd);
    const remU28 = numOrNull(w28?.headroom_usd) ?? numOrNull(w28?.remaining_usd), sp28 = numOrNull(w28?.spent_usd), remP28 = numOrNull(w28?.headroom_pct) ?? numOrNull(w28?.remaining_pct);
    const has28dExhausted = Boolean(w28 && typeof w28 === "object" && (w28.cap_reached === true || (lim28 !== null && lim28 > 0 && ((remU28 !== null && remU28 <= 0) || (sp28 !== null && sp28 >= lim28) || (remP28 !== null && remP28 <= 0)))));
    const capped = Boolean(latched || has28dExhausted);
    const s5 = numOrNull(b?.windows?.["5h"]?.spent_usd ?? pacerDoc?.api?.["5h"]?.spent_usd), s7 = numOrNull(b?.windows?.["7d"]?.spent_usd ?? pacerDoc?.api?.["7d"]?.spent_usd);
    const zeroLocalSpend = s5 !== null && s7 !== null && s5 <= 0 && s7 <= 0;
    const shortTag = !capped ? "" : (has28dExhausted && !latched ? "28d Cap" : "Provider Cap");
    const reason = !capped ? "" : (has28dExhausted && !latched ? "28d budget exhausted" : (zeroLocalSpend ? "Provider monthly spend cap latched (0% 5h/7d local spend)" : "Provider spend cap latched"));
    return { capped, configured: true, zeroLocalSpend, has28dExhausted, reason, shortTag, resetTime: String(latch?.reset_time || b?.reset_time || qs?.api_cap_reset_time || bundle?.api_cap_reset_time || "") };
  }

  /** Resolve valid mid-window early-refill X coordinate strictly prior to firstX, or 0. */
  function resolveRefillStartX(bkt, firstX, winHours, rstMs) {
    const expX = numOrNull(bkt?.refill_elapsed_pct) ?? numOrNull(bkt?.early_refill_elapsed_pct) ?? numOrNull(bkt?.started_elapsed_pct);
    if (expX !== null && expX >= 0 && expX < firstX - 0.05) return clampPct(expX);
    const hasWin = Number.isFinite(rstMs) && winHours > 0, winMs = hasWin ? winHours * 3600000 : 0, winStartMs = hasWin ? rstMs - winMs : NaN;
    if (hasWin) {
      const stMs = parseIsoMs(bkt?.started_at ?? bkt?.started_ts);
      if (Number.isFinite(stMs) && stMs > winStartMs && stMs < rstMs) { const el = clampPct(((stMs - winStartMs) / winMs) * 100); if (el < firstX - 0.05) return el; }
    }
    for (let i = (Array.isArray(bkt?.closed_cycles) ? bkt.closed_cycles.length : 0) - 1; i >= 0; i--) {
      const c = bkt.closed_cycles[i];
      if (!c || (!c.early_refill && c.closed_reason !== "early_refill")) continue;
      const cMs = parseIsoMs(c.closed_at ?? c.close_ts);
      const cEl = (hasWin && Number.isFinite(cMs) && cMs > winStartMs && cMs < rstMs) ? clampPct(((cMs - winStartMs) / winMs) * 100) : (!Number.isFinite(cMs) ? numOrNull(c.closed_elapsed_pct) : null);
      if (cEl !== null && cEl >= 0 && cEl < firstX - 0.05) return clampPct(cEl);
    }
    return 0;
  }

  /** Parse, sort, and trim genuine early-refill anchors while preserving flat 100% pre-spend plateaus. */
  function sanitizeCurvePairs(rawPts, meta) {
    if (!Array.isArray(rawPts)) return [];
    const pairs = [];
    rawPts.forEach((pt, idx) => {
      if (Array.isArray(pt) && pt.length >= 2) {
        const x = numOrNull(pt[0]), y = numOrNull(pt[1]);
        if (x !== null && y !== null) pairs.push([clampPct(x), clampPct(y), idx]);
        return;
      }
      if (!pt || typeof pt !== "object") return;
      const x = numOrNull(pt.elapsed_pct);
      const y = numOrNull(pt.remaining_pct !== undefined ? pt.remaining_pct : (pt.used_pct != null ? 100 - pt.used_pct : null));
      if (x === null || y === null) return;
      const tsMs = pt.ts ? Date.parse(String(pt.ts)) : NaN;
      pairs.push([clampPct(x), clampPct(y), Number.isFinite(tsMs) ? tsMs : idx]);
    });
    pairs.sort((a, b) => (a[0] !== b[0] ? a[0] - b[0] : a[2] - b[2]));
    const pts = pairs.map(([x, y]) => [x, y]);
    if (meta?.keepOrigin || pts.length < 2) return pts;
    const isEarly = meta?.earlyRefill === true || meta?.early_refill_detected === true;
    if (isEarly && pts.length >= 2 && pts[0][0] <= 0.5 && pts[0][1] >= 99.9 && pts[1][0] > 5 && pts[1][1] < 99.5) {
      return pts.slice(1);
    }
    return pts;
  }

  /** Resolve a pool/window bucket from pacerDoc or bundle summaries, rolling expired cycles to STANDBY. */
  function resolvePacerBucket(winKey, poolKey, pacerDoc, bundle) {
    const normWin = normalizeWindowFilter(winKey) === "7d" ? "7d" : "5h", normPk = poolKey === "partner" || poolKey === "claude" ? "claude" : "google";
    const bid = `${normPk}_${normWin === "7d" ? "weekly" : "5h"}`, qp = bundle?.quota_and_pools || {};
    const rawBk = qp.pools?.[normPk]?.[normWin === "7d" ? "bucket_weekly" : "bucket_5h"] || null;
    const isPastGrace = (rst) => { const ms = parseIsoMs(rst); return Number.isFinite(ms) && (ms + 60000) <= Date.now(); };
    const rollExpired = (b) => (!b || b.standby === true || b.cycle_state === "STANDBY" || !isPastGrace(b.reset_time ?? b.resetTime)) ? b : {
      id: b.id || bid, label: b.label || (normPk === "google" ? `Gemini ${normWin}` : `Partner ${normWin}`), pool: b.pool || normPk, window: b.window || normWin,
      cycle_state: "STANDBY", standby: true, cold_start: false, early_refill_detected: false, sample_count: 0, reset_time: null, elapsed_pct: 0, remaining_pct: 100,
      active_pace_pct_per_day: null, trailing_pace_pct_per_day: null, period_avg_pace_pct_per_day: numOrNull(b.period_avg_pace_pct_per_day),
      active_curve: [], closed_cycles: Array.isArray(b.closed_cycles) ? b.closed_cycles : [],
      ideal_curve: b.ideal_curve || [{ elapsed_pct: 0, remaining_pct: 100 }, { elapsed_pct: 100, remaining_pct: 0 }],
    };
    const ps = qp.pacer_summary?.buckets?.[bid] || null, bdWin = qp.burndown?.windows?.[normWin];
    const bdEntry = Array.isArray(bdWin) ? bdWin.find((e) => e && (e.id === `${normPk}_${normWin}` || normPool(e.pool, e.id, e.label) === normPk)) : null;
    const fromDoc = pacerDoc?.buckets?.[bid] || (Array.isArray(pacerDoc?.windows?.[normWin]) ? pacerDoc.windows[normWin].find((b) => b && (b.id === bid || normPool(b.pool, b.id, b.label) === normPk)) : null);
    const docObsMs = Math.max(parseIsoMs(fromDoc?.generated_at) || 0, parseIsoMs(pacerDoc?.live_quota?.captured_at) || 0, parseIsoMs(pacerDoc?.generated_at) || 0);
    const bndObsMs = Math.max(parseIsoMs(qp.live_quota?.captured_at) || 0, parseIsoMs(qp.pacer_summary?.generated_at) || 0);
    const fromDocSb = Boolean(fromDoc && (fromDoc.standby === true || fromDoc.cycle_state === "STANDBY"));
    const rawBkActive = Boolean(rawBk && rawBk.has_active_reset && !rawBk.standby && rawBk.reset_time && !isPastGrace(rawBk.reset_time));
    const docNewerThanBnd = docObsMs > 0 && bndObsMs > 0 && docObsMs > bndObsMs + 1000;
    const fromDocStale = Boolean(fromDoc && ((docObsMs > 0 && bndObsMs > docObsMs + 1000) || (fromDocSb && rawBkActive && !docNewerThanBnd)));
    if (fromDoc && typeof fromDoc === "object" && !fromDocStale) {
      return rollExpired(fromDoc.reset_time == null && rawBk?.reset_time && !isPastGrace(rawBk.reset_time) ? Object.assign({ reset_time: rawBk.reset_time }, fromDoc) : fromDoc);
    }
    if (!ps && !rawBk && !bdEntry) return fromDoc ? rollExpired(fromDoc) : null;
    const preferLiveBk = Boolean(fromDocStale && rawBk && !isPastGrace(rawBk.reset_time));
    const rawRem = numOrNull(preferLiveBk ? (rawBk?.remaining_pct ?? ps?.remaining_pct ?? bdEntry?.remaining_pct) : (ps?.remaining_pct ?? rawBk?.remaining_pct ?? bdEntry?.remaining_pct));
    const rem = rawRem !== null ? clampPct(rawRem) : (numOrNull(rawBk?.used_pct) !== null ? clampPct(100 - numOrNull(rawBk.used_pct)) : null);
    const winSec = normWin === "7d" ? 604800 : 18000;
    const el = preferLiveBk ? (rawBk ? resolveBucketElapsedPct(rawBk, winSec) : numOrNull(ps?.elapsed_pct) ?? 0) : (numOrNull(ps?.elapsed_pct) ?? (rawBk ? resolveBucketElapsedPct(rawBk, winSec) : numOrNull(bdEntry?.elapsed_pct) ?? 0));
    const standby = preferLiveBk ? (!rawBk?.has_active_reset && rem !== null && rem >= 99.9) : (ps ? ps.cycle_state === "STANDBY" : (!rawBk?.has_active_reset && rem !== null && rem >= 99.9));
    const isEarly = Boolean(ps?.early_refill_detected || bdEntry?.early_refill || rawBk?.early_refill_detected);
    const docRst = parseIsoMs(fromDoc?.reset_time), bkRst = parseIsoMs(rawBk?.reset_time);
    const sameCycle = Boolean(fromDocStale && !fromDocSb && !standby && Number.isFinite(docRst) && Number.isFinite(bkRst) && Math.abs(docRst - bkRst) < 60000);
    let curve = [];
    if (!standby) {
      if (sameCycle && Array.isArray(fromDoc?.active_curve) && fromDoc.active_curve.length) curve = fromDoc.active_curve;
      else if (!fromDocStale && Array.isArray(bdEntry?.points) && bdEntry.points.length) curve = bdEntry.points;
      else if (rem !== null) curve = !isEarly && el > 0.5 ? [{ elapsed_pct: 0, remaining_pct: 100 }, { elapsed_pct: el, remaining_pct: rem }] : [{ elapsed_pct: el, remaining_pct: rem }];
    }
    const coldStart = (!preferLiveBk && ps) ? ps.cycle_state === "COLD_START" : (!standby && curve.length < 2);
    return rollExpired({
      id: bid, label: normPk === "google" ? `Gemini ${normWin}` : `Partner ${normWin}`, pool: normPk, window: normWin,
      cycle_state: standby ? "STANDBY" : (coldStart ? "COLD_START" : (curve.length ? "ACTIVE" : "EMPTY")),
      standby, cold_start: coldStart, early_refill_detected: isEarly,
      sample_count: (!fromDocStale && ps?.sample_count != null) ? ps.sample_count : curve.length,
      reset_time: (preferLiveBk ? rawBk?.reset_time : null) || rawBk?.reset_time || ps?.reset_time || bdEntry?.reset_time || null,
      elapsed_pct: clampPct(el), remaining_pct: rem,
      active_pace_pct_per_day: fromDocStale ? null : numOrNull(ps?.active_pace_pct_per_day),
      trailing_pace_pct_per_day: fromDocStale ? null : numOrNull(ps?.trailing_pace_pct_per_day),
      period_avg_pace_pct_per_day: numOrNull(ps?.period_avg_pace_pct_per_day ?? fromDoc?.period_avg_pace_pct_per_day),
      period_sample_count: ps?.period_sample_count ?? fromDoc?.period_sample_count ?? 0,
      closed_cycles: Array.isArray(fromDoc?.closed_cycles) ? fromDoc.closed_cycles : [],
      active_curve: curve, ideal_curve: [{ elapsed_pct: 0, remaining_pct: 100 }, { elapsed_pct: 100, remaining_pct: 0 }],
    });
  }

  /** Linearly interpolate remaining % at targetX along sorted [x, y] pairs. */
  function interpRemainingAtX(pts, targetX) {
    if (targetX <= pts[0][0]) return pts[0][1];
    if (targetX >= pts[pts.length - 1][0]) return pts[pts.length - 1][1];
    for (let i = 0; i < pts.length - 1; i++) {
      const [x0, y0] = pts[i], [x1, y1] = pts[i + 1];
      if (x0 <= targetX && targetX <= x1) return x1 <= x0 ? y1 : y0 + ((targetX - x0) / (x1 - x0)) * (y1 - y0);
    }
    return pts[pts.length - 1][1];
  }

  /** Compute observed burn slope (% per 1% of window) across activePts. */
  function observeSlopePerPct(activePts) {
    const [curX, curY] = activePts[activePts.length - 1];
    if (activePts.length >= 2) {
      const [fX, fY] = activePts[0];
      return (curX - fX) >= 0.05 ? Math.max(0, (fY - curY) / (curX - fX)) : 0;
    }
    return (curX > 0.5 && curY < 99.95) ? (100 - curY) / curX : 0;
  }

  /** Compute fallback trailing burn rate (%/day) over trailing 1h (5h) or 24h (7d) from activePts. */
  function computeTrailingPaceFromPts(activePts, winHours) {
    if (!Array.isArray(activePts) || activePts.length < 2) return null;
    const wHrs = Math.max(1, Number(winHours || 5)), trailPct = (wHrs >= 100 ? 24 / 168 : 1 / 5) * 100;
    const [curX, curY] = activePts[activePts.length - 1], xStart = Math.max(activePts[0][0], Math.max(0, curX - trailPct));
    if ((curX - xStart) < 0.05) return null;
    const dtDays = ((curX - xStart) / 100) * (wHrs / 24);
    return dtDays > 0 ? Math.max(0, interpRemainingAtX(activePts, xStart) - curY) / dtDays : null;
  }

  /** Project continuous 70/30 trend-weighted tail with zero-trailing dampener and true 0% X-intercept. */
  function projectCurveTail(activePts, pacePctPerDay, winHours, opts) {
    if (!Array.isArray(activePts) || !activePts.length) return { projPts: [], expPct: null, exhaustX: null, exhaustHours: null };
    const [curX, curY] = activePts[activePts.length - 1], wHrs = Math.max(1, Number(winHours || 5));
    if (curX >= 99.95) return { projPts: [], expPct: curY, exhaustX: curY <= 0.05 ? curX : null, exhaustHours: curY <= 0.05 ? 0 : null };
    const pDay = numOrNull(pacePctPerDay), avgDay = pDay !== null && pDay > 0 ? pDay : null;
    const obsSlopeDay = observeSlopePerPct(activePts) * (24 / wHrs) * 100;
    const optTrail = numOrNull(opts?.trailingPacePctPerDay);
    const trailDay = optTrail !== null ? Math.max(0, optTrail) : computeTrailingPaceFromPts(activePts, wHrs);
    const trailHours = wHrs >= 100 ? 24 : 1, elapsedHours = (curX / 100) * wHrs;
    const observedSpanHours = activePts.length >= 2 ? Math.max(0, ((curX - activePts[0][0]) / 100) * wHrs) : elapsedHours;
    const cov = Math.max(0, Math.min(1, (activePts.length >= 2 ? Math.min(elapsedHours, observedSpanHours) : elapsedHours) / trailHours));
    const trailW = trailDay !== null ? 0.60 * cov : 0;
    const currentTrendDay = trailDay !== null ? (trailW * trailDay + (1 - trailW) * obsSlopeDay) : obsSlopeDay;
    let blendedDay = avgDay !== null ? (0.70 * currentTrendDay + 0.30 * avgDay) : currentTrendDay;

    if (curY >= 99.9 && obsSlopeDay <= 0.05 && (trailDay ?? 0) <= 0.05) blendedDay = 0;
    else if (trailDay !== null && trailDay <= 0.05) blendedDay *= (1 - cov);

    if (blendedDay <= 0.01) return { projPts: [[curX, curY], [100, curY]], expPct: curY, exhaustX: null, exhaustHours: null };
    const slope = (blendedDay * (wHrs / 24)) / 100, rawEnd = curY - slope * (100 - curX);
    if (rawEnd < 0) {
      const exhaustX = clampPct(Math.min(100, Math.max(curX, curX + curY / slope)));
      return { projPts: [[curX, curY], [exhaustX, 0]], expPct: 0, exhaustX, exhaustHours: Math.max(0, ((exhaustX - curX) / 100) * wHrs) };
    }
    const expPct = clampPct(rawEnd);
    return { projPts: [[curX, curY], [100, expPct]], expPct, exhaustX: null, exhaustHours: null };
  }

  /** Build Active Avg polyline with true early X-intercept when avg burn exceeds 100%. */
  function buildAvgCurvePts(paceDay, winHours) {
    const p = numOrNull(paceDay), wHrs = Math.max(1, Number(winHours || 5));
    if (p === null || p <= 0) return [];
    const totalAvgBurn = p * (wHrs / 24);
    if (totalAvgBurn > 100) return [[0, 100], [clampPct(100 * (100 / totalAvgBurn)), 0]];
    return [[0, 100], [100, clampPct(100 - totalAvgBurn)]];
  }

  /** Merge Gemini API window stats from budget window and pacer summary cleanly. */
  function mergeApiWindow(budgetWin, pacerApi) {
    const out = {};
    const clockKeys = ["clock_mode", "elapsed_pct", "reset_time", "reset_epoch", "window_start_epoch"];
    const clockSet = new Set(clockKeys);
    const copyDefined = (src, keys, skip) => {
      if (!src || typeof src !== "object") return;
      (keys || Object.keys(src)).forEach((k) => { if ((!skip || !skip.has(k)) && src[k] !== undefined && src[k] !== null) out[k] = src[k]; });
    };
    copyDefined(pacerApi, null, clockSet);
    copyDefined(budgetWin);
    ["period_avg_pace_pct_per_day", "trailing_pace_pct_per_day", "trailing_window_hours", "active_windows_count"].forEach((k) => {
      if (pacerApi && typeof pacerApi === "object" && k in pacerApi && pacerApi[k] !== undefined) out[k] = pacerApi[k];
    });
    const pLim = numOrNull(pacerApi?.limit_usd), bLim = numOrNull(budgetWin?.limit_usd);
    if (pLim !== null && bLim !== null && pLim > 0 && bLim > 0 && Math.abs(pLim - bLim) > 1e-6) {
      const scale = pLim / bLim;
      ["period_avg_pace_pct_per_day", "trailing_pace_pct_per_day"].forEach((k) => {
        const v = numOrNull(out[k]);
        if (v !== null && numOrNull(pacerApi?.[k]) !== null) out[k] = v * scale;
      });
    }
    if (budgetWin?.elapsed_pct == null || (!budgetWin?.reset_time && pacerApi?.clock_mode === "synced_google")) {
      copyDefined(pacerApi, clockKeys);
    }
    return Object.keys(out).length ? out : null;
  }

  /** Build monotonic activePts for Gemini API budget curve up to elPct and curRem with flat idle plateaus. */
  function buildApiActivePts(series, limitUsd, elPct, curRem) {
    const rawPts = [];
    (Array.isArray(series) ? series : []).forEach((pt) => {
      if (Array.isArray(pt) && pt.length >= 2) {
        const x = numOrNull(pt[0]), y = numOrNull(pt[1]);
        if (x !== null && y !== null && clampPct(x) <= elPct + 0.05) rawPts.push([clampPct(x), clampPct(y)]);
      } else if (pt && typeof pt === "object") {
        const x = numOrNull(pt.elapsed_pct), yP = numOrNull(pt.remaining_pct), yU = numOrNull(pt.remaining_usd);
        const y = yP !== null ? clampPct(yP) : (yU !== null ? clampPct((yU / limitUsd) * 100) : null);
        if (x !== null && y !== null && clampPct(x) <= elPct + 0.05) rawPts.push([clampPct(x), y]);
      }
    });
    rawPts.sort((a, b) => (a[0] !== b[0] ? a[0] - b[0] : b[1] - a[1]));
    const activePts = [[0, 100]];
    rawPts.forEach(([x, y]) => {
      const last = activePts[activePts.length - 1], prevY = last[1], nextY = Math.min(prevY, y);
      const sameX = Math.abs(x - last[0]) <= 0.01;
      if (nextY < prevY) {
        const prev2 = activePts.length >= 2 ? activePts[activePts.length - 2] : null;
        if (!sameX) activePts.push([x, prevY], [x, nextY]);
        else if (prev2 && Math.abs(prev2[0] - last[0]) <= 0.01) activePts[activePts.length - 1][1] = nextY;
        else activePts.push([last[0], nextY]);
      } else if (!sameX) {
        activePts.push([x, prevY]);
      }
    });
    const last = activePts[activePts.length - 1], endY = Math.min(last[1], curRem);
    if (endY < last[1]) {
      const prev2 = activePts.length >= 2 ? activePts[activePts.length - 2] : null;
      if (elPct > last[0] + 0.05) activePts.push([elPct, last[1]], [elPct, endY]);
      else if (prev2 && Math.abs(prev2[0] - last[0]) <= 0.01) activePts[activePts.length - 1] = [elPct, endY];
      else activePts.push([elPct > last[0] ? elPct : last[0], endY]);
    } else if (elPct > last[0] + 0.05) {
      activePts.push([elPct, endY]);
    }
    return activePts;
  }

  /** Compute Gemini API pacer model supporting (winKey, bundle) and (winKey, pacerDoc, bundle), ignoring 28d. */
  function computeApiPacerModel(winKey, pacerDocOrBundle, maybeBundle) {
    const rawWin = String(winKey || "").trim().toLowerCase();
    let pacerDoc = null, bundle = null;
    if (maybeBundle !== undefined) { pacerDoc = pacerDocOrBundle; bundle = maybeBundle; }
    else if (pacerDocOrBundle && (pacerDocOrBundle.gemini_api_budget || pacerDocOrBundle.quota_and_pools)) bundle = pacerDocOrBundle;
    else if (pacerDocOrBundle && (pacerDocOrBundle.api || pacerDocOrBundle.buckets)) pacerDoc = pacerDocOrBundle;
    else bundle = pacerDocOrBundle;
    const emptyRes = (state, limitUsd) => ({ poolKey: "api", label: "Gemini API", state, activePts: [], avgPts: [], projPts: [], curRem: null, actPct: null, expPct: null, exhaustX: null, exhaustHours: null, earlyRefill: false, hasData: false, elapsedPct: 0, limitUsd: limitUsd || 0, spentUsd: 0, headroomUsd: 0, resetTime: null, clockMode: "rolling_fallback" });
    if (rawWin === "28d") return emptyRes("UNCONFIGURED", 0);
    const normWin = normalizeWindowFilter(winKey) === "7d" ? "7d" : "5h", winHours = normWin === "7d" ? 168 : 5;
    const b = resolveApiBudgetObj(bundle, pacerDoc), pacerApi = pacerDoc?.api?.[normWin] || bundle?.quota_and_pools?.pacer_summary?.api?.[normWin] || null;
    const capInfo = resolveApiCapInfo(bundle, pacerDoc), configured = b ? Boolean(b.configured !== false && !/^(not\s*configured|unconfigured)$/i.test(String(b.state || "").trim())) : Boolean(pacerApi || capInfo.capped);
    const wb = configured ? mergeApiWindow(b?.windows?.[normWin] || null, pacerApi) : null, limitUsd = numOrNull(wb?.limit_usd);
    const isCapped = Boolean(configured && (capInfo.capped || wb?.cap_reached));
    if (isCapped) {
      const effLim = limitUsd || 0, elPct = numOrNull(wb?.elapsed_pct) !== null ? clampPct(wb.elapsed_pct) : 100;
      const spentUsd = wb ? Math.max(0, numOrNull(wb.spent_usd) ?? Math.max(0, effLim - (numOrNull(wb.headroom_usd) ?? effLim))) : 0;
      const hasDrop = Boolean(Array.isArray(wb?.series) && wb.series.some((pt) => { const xRaw = Array.isArray(pt) ? numOrNull(pt[0]) : numOrNull(pt?.elapsed_pct); if (xRaw !== null && clampPct(xRaw) > elPct + 0.05) return false; const yP = Array.isArray(pt) ? numOrNull(pt[1]) : numOrNull(pt?.remaining_pct), yU = !Array.isArray(pt) ? numOrNull(pt?.remaining_usd) : null; return (yP !== null && yP < 99.95) || (yU !== null && effLim > 0 && yU < effLim - 0.005); }));
      const activePts = (spentUsd > 0 || hasDrop) && effLim > 0 ? buildApiActivePts(wb?.series, effLim, elPct, 0) : [[0, 0], [elPct > 0.05 ? elPct : 0.1, 0]];
      const lastX = activePts[activePts.length - 1][0], projPts = lastX < 99.95 ? [[lastX, 0], [100, 0]] : [], apiAvgPace = numOrNull(wb?.period_avg_pace_pct_per_day);
      return {
        poolKey: "api", label: "Gemini API", state: "CAP_REACHED", apiCap: true,
        capReason: capInfo.capped ? (capInfo.reason || "API Cap reached") : `${normWin} API budget cap reached`, capTag: capInfo.capped ? (capInfo.shortTag || "Provider Cap") : `${normWin} Cap`,
        activePts, avgPts: buildAvgCurvePts(apiAvgPace, winHours), projPts, curRem: 0, actPct: 0, expPct: 0, exhaustX: lastX, exhaustHours: 0,
        earlyRefill: false, hasData: true, elapsedPct: elPct, limitUsd: effLim, spentUsd, headroomUsd: 0, resetTime: wb?.reset_time || capInfo.resetTime || null, clockMode: wb?.clock_mode || "rolling_fallback",
      };
    }
    if (!configured || !wb || limitUsd === null || limitUsd <= 0) return emptyRes(configured ? "EMPTY" : "UNCONFIGURED", limitUsd || 0);
    const spentUsd = Math.max(0, numOrNull(wb.spent_usd) ?? Math.max(0, limitUsd - (numOrNull(wb.headroom_usd) ?? limitUsd)));
    const curRem = clampPct(Math.max(0, 100 * (1 - spentUsd / limitUsd))), elPct = numOrNull(wb.elapsed_pct) !== null ? clampPct(wb.elapsed_pct) : 100;
    const activePts = buildApiActivePts(wb.series, limitUsd, elPct, curRem), apiAvgPace = numOrNull(wb.period_avg_pace_pct_per_day);
    const proj = projectCurveTail(activePts, apiAvgPace, winHours, { trailingPacePctPerDay: numOrNull(wb.trailing_pace_pct_per_day) });
    return {
      poolKey: "api", label: "Gemini API", state: "ACTIVE", apiCap: false, activePts, avgPts: buildAvgCurvePts(apiAvgPace, winHours), projPts: proj.projPts,
      curRem, actPct: curRem, expPct: proj.expPct, exhaustX: proj.exhaustX, exhaustHours: proj.exhaustHours,
      earlyRefill: false, hasData: true, elapsedPct: elPct, limitUsd, spentUsd, headroomUsd: Math.max(0, limitUsd - spentUsd),
      resetTime: wb.reset_time || null, clockMode: wb.clock_mode || "rolling_fallback",
    };
  }

  /** Compute IDE pool (Google/Partner) pacer model with period average and 70/30 tail projection. */
  function computeIdePacerModel(winKey, poolKey, pacerDoc, bundle) {
    const normWin = normalizeWindowFilter(winKey) === "7d" ? "7d" : "5h", label = poolKey === "google" ? "Google Pool" : "Partner Pool", winHours = normWin === "7d" ? 168 : 5;
    const bkt = resolvePacerBucket(normWin, poolKey, pacerDoc, bundle);
    if (!bkt) return { poolKey, label, state: "EMPTY", isStandby: false, activePts: [], avgPts: [], projPts: [], curRem: null, actPct: null, expPct: null, exhaustX: null, exhaustHours: null, earlyRefill: false, hasData: false, elapsedPct: 0, resetTime: null, sampleCount: 0 };
    const earlyRefill = Boolean(bkt.early_refill_detected);
    let activePts = sanitizeCurvePairs(bkt.active_curve, { earlyRefill, backfilled: Boolean(bkt.backfilled) });
    const rawRem = activePts.length ? activePts[activePts.length - 1][1] : numOrNull(bkt.remaining_pct);
    const isStandby = Boolean(bkt.standby === true || bkt.cycle_state === "STANDBY" || (rawRem !== null && rawRem >= 99.95 && bkt.cycle_state === "STANDBY"));
    const rstRaw = bkt.reset_time ?? bkt.resetTime, rstMs = parseIsoMs(rstRaw), isExpired = !isStandby && Number.isFinite(rstMs) && (rstMs + 60000) <= Date.now();
    if (isStandby || isExpired) {
      return { poolKey, label, state: "STANDBY", isStandby: true, standbyLabel: "Standby · 100%", activePts: [[0, 100], [100, 100]], avgPts: [], projPts: [], curRem: 100, actPct: 100, expPct: 100, exhaustX: null, exhaustHours: null, earlyRefill: false, hasData: true, elapsedPct: 0, resetTime: null, sampleCount: isExpired ? 0 : (bkt.sample_count ?? 0) };
    }
    const bktRem = numOrNull(bkt.remaining_pct), bktEl = numOrNull(bkt.elapsed_pct) !== null ? clampPct(bkt.elapsed_pct) : (Number.isFinite(rstMs) ? resolveBucketElapsedPct(bkt, winHours * 3600) : null);
    if (!activePts.length && bktRem !== null && bktEl !== null) {
      const sx = (earlyRefill && bktEl > 0.5) ? resolveRefillStartX(bkt, bktEl, winHours, rstMs) : 0, remC = clampPct(bktRem);
      activePts = bktEl > 0.5 ? [[sx, 100], [bktEl, remC]] : (remC < 99.95 ? [[0, 100], [bktEl, remC]] : [[0, 100], [Math.max(0.1, bktEl), 100]]);
    } else if (activePts.length) {
      if (activePts[0][0] > 0.5 && (activePts[0][1] < 99.95 || !earlyRefill)) activePts = [[earlyRefill ? resolveRefillStartX(bkt, activePts[0][0], winHours, rstMs) : 0, 100], ...activePts];
      const lastPt = activePts[activePts.length - 1], tailY = bktRem !== null ? clampPct(bktRem) : lastPt[1];
      if (bktEl !== null && bktEl > lastPt[0] + 0.05 && (tailY >= 99.95 || tailY < lastPt[1] - 0.05)) activePts = [...activePts, [bktEl, tailY]];
      if (activePts.length === 1) {
        const [x0, y0] = activePts[0];
        if (x0 > 0.05) activePts = [[(earlyRefill && y0 < 99.95) ? resolveRefillStartX(bkt, x0, winHours, rstMs) : 0, 100], [x0, y0]];
        else activePts = y0 < 99.95 ? [[0, 100], [x0, y0]] : [[x0, y0], [Math.max(0.1, bktEl ?? 0.1), y0]];
      }
    }
    const finalRem = activePts.length ? activePts[activePts.length - 1][1] : (bktRem !== null ? clampPct(bktRem) : null);
    const isCold = Boolean(bkt.cold_start === true || bkt.cycle_state === "COLD_START" || (activePts.length < 2 && finalRem !== null));
    const elPct = activePts.length ? activePts[activePts.length - 1][0] : clampPct(bktEl ?? 0), isEmpty = activePts.length === 0 && finalRem === null;
    const rawPace = numOrNull(bkt.active_pace_pct_per_day), periodAvg = numOrNull(bkt.period_avg_pace_pct_per_day);
    let closedWeightedSum = 0, closedWeightTotal = 0;
    if (periodAvg === null && Array.isArray(bkt.closed_cycles)) {
      for (const c of bkt.closed_cycles) {
        const cp = numOrNull(c?.active_pace_pct_per_day), rawDur = numOrNull(c?.closed_elapsed_hours), w = rawDur === null ? 1 : (rawDur > 0 ? rawDur : 0);
        if (cp !== null && cp > 0.05 && w > 0) { closedWeightedSum += cp * w; closedWeightTotal += w; }
      }
    }
    const histPace = periodAvg !== null ? (periodAvg > 0.05 ? periodAvg : null) : (closedWeightTotal > 0 ? closedWeightedSum / closedWeightTotal : null);
    const pace = histPace !== null ? histPace : (rawPace !== null && rawPace > 0.05 ? rawPace : null);
    const avgPts = buildAvgCurvePts(pace, winHours), proj = activePts.length ? projectCurveTail(activePts, pace, winHours, { trailingPacePctPerDay: numOrNull(bkt.trailing_pace_pct_per_day) }) : { projPts: [], expPct: null, exhaustX: null, exhaustHours: null };
    return {
      poolKey, label, state: isEmpty ? "EMPTY" : (isCold ? "COLD_START" : "ACTIVE"), isStandby: false, activePts, avgPts, projPts: proj.projPts,
      curRem: finalRem, actPct: finalRem, expPct: proj.expPct, exhaustX: proj.exhaustX, exhaustHours: proj.exhaustHours, earlyRefill, hasData: activePts.length > 0 || avgPts.length > 0,
      elapsedPct: elPct, resetTime: bkt.reset_time || null, sampleCount: bkt.sample_count ?? activePts.length,
    };
  }

  /** Format hours-until-0% label. */
  function formatExhaustDuration(hours) {
    if (hours === null || !Number.isFinite(hours)) return "";
    if (hours <= 0.02) return "0% now";
    const totMin = Math.max(1, Math.round(hours * 60)), hr = Math.floor(totMin / 60), min = totMin % 60, days = Math.floor(hr / 24);
    return days >= 1 ? `0% in ${days}d ${hr % 24}h` : (hr >= 1 ? `0% in ${hr}h ${min}m` : `0% in ${totMin}m`);
  }

  /** Format recorded Steps / Tokens / $ Cost header value (no future extrapolation). */
  function fmtMetricValue(val, metric) {
    const n = Number.isFinite(Number(val)) ? Math.max(0, Number(val)) : 0;
    if (metric === "cost") return V9.fmtUsd ? V9.fmtUsd(n) : `$${n.toFixed(2)}`;
    const numStr = V9.fmtNum ? V9.fmtNum(Math.round(n)) : Math.round(n).toLocaleString("en-US");
    return `${numStr} ${metric === "tokens" ? "tok" : "steps"}`;
  }

  /** Compute window summary and recorded burn metrics for header chips and chart series. */
  function computeWindowProjection(winKey, pacerDoc, bundle, metric, poolFilter) {
    const normWin = normalizeWindowFilter(winKey) === "7d" ? "7d" : "5h", filter = normalizePoolFilter(poolFilter);
    const mKey = metric === "cost" ? "cost" : (metric === "tokens" ? "tokens" : "steps");
    const metricLabel = mKey === "cost" ? "$ Cost" : (mKey === "tokens" ? "Tokens" : "Steps");
    const gM = computeIdePacerModel(normWin, "google", pacerDoc, bundle), pM = computeIdePacerModel(normWin, "partner", pacerDoc, bundle), aM = computeApiPacerModel(normWin, pacerDoc, bundle);
    const cands = [filter.google ? gM : null, filter.partner ? pM : null].filter((m) => m && m.expPct !== null && m.state !== "STANDBY" && m.state !== "EMPTY");
    if (filter.api && aM.hasData && aM.expPct !== null && !cands.length) cands.push(aM);
    cands.sort((a, b) => a.expPct - b.expPct);
    const ex = cands.filter((m) => m.exhaustHours !== null).sort((a, b) => a.exhaustHours - b.exhaustHours);
    const expPct = cands.length ? cands[0].expPct : (((filter.google && gM.state === "STANDBY") || (filter.partner && pM.state === "STANDBY")) ? 100 : null);
    const exhaustHours = ex.length ? ex[0].exhaustHours : null;
    const filteredMods = [filter.google ? gM : null, filter.partner ? pM : null, filter.api ? aM : null].filter((m) => m && m.state !== "EMPTY" && m.state !== "UNCONFIGURED");
    const activeFiltered = filteredMods.filter((m) => m.state !== "STANDBY");
    const activeNonIdle = activeFiltered.filter((m) => !(m.poolKey === "api" && (m.curRem ?? 100) >= 99.95 && !m.resetTime));
    const resetMod = cands.find((m) => m.resetTime) || activeFiltered.find((m) => m.resetTime) || null;
    const curRem = cands.length
      ? Math.min(...cands.map((m) => (m.curRem !== null && m.curRem !== undefined ? m.curRem : 100)))
      : (activeFiltered.length
        ? Math.min(...activeFiltered.map((m) => (m.curRem !== null && m.curRem !== undefined ? m.curRem : 100)))
        : (filteredMods.some((m) => m.state === "STANDBY") ? 100 : null));
    const pools = bundle?.quota_and_pools?.pools || {}, burnField = normWin === "7d" ? "burn_7d" : "burn_5h", prop = mKey === "cost" ? "cost_usd" : (mKey === "tokens" ? "tokens" : "steps");
    let curVal = 0;
    [[filter.google, pools.google?.[burnField]], [filter.partner, pools.claude?.[burnField]]].forEach(([on, burn]) => {
      if (!on || !burn) return;
      curVal += Math.max(0, numOrNull(burn[prop]) ?? 0);
    });
    if (filter.api && mKey === "cost" && aM.hasData) curVal += aM.spentUsd;
    const resetTime = resetMod ? resetMod.resetTime : null;
    const isStandby = Boolean(!resetTime && curVal === 0 && filteredMods.length > 0 && activeNonIdle.length === 0 && filteredMods.some((m) => m.state === "STANDBY"));
    return {
      winKey: normWin, curRem, resetTime, hasActiveReset: Boolean(resetTime), isStandby,
      expPct, exhaustHours, exhaustInLabel: formatExhaustDuration(exhaustHours), metric: mKey, metricLabel,
      metricValueFmt: fmtMetricValue(curVal, mKey), currentMetricValue: curVal, projectedMetricValue: curVal,
      states: { google: gM.state, partner: pM.state, api: aM.state, earlyRefill: Boolean((filter.google && gM.earlyRefill) || (filter.partner && pM.earlyRefill)), hasActiveData: Boolean((filter.google && gM.hasData) || (filter.partner && pM.hasData) || (filter.api && aM.hasData)) },
      pools: { google: gM, partner: pM, api: aM },
    };
  }

  /** Split projected tail at 20%, tagging belowPts as danger ONLY when descending toward zero. */
  function splitProjPointsAt20(projPts) {
    if (!Array.isArray(projPts) || projPts.length < 2) return { abovePts: [], belowPts: [] };
    let rawAbove = [], rawBelow = [];
    if (projPts[0][1] <= 20) { rawBelow = projPts.slice(); }
    else {
      rawAbove = [projPts[0]];
      for (let i = 1; i < projPts.length; i++) {
        const [x0, y0] = projPts[i - 1], [x1, y1] = projPts[i];
        if (!rawBelow.length && y0 > 20 && y1 < 20) {
          const x20 = clampPct(x0 + ((y0 - 20) / (y0 - y1)) * (x1 - x0));
          rawAbove.push([x20, 20]); rawBelow.push([x20, 20], [x1, y1]);
        } else if (!rawBelow.length && y0 === 20 && y1 < 20) rawBelow.push([x0, y0], [x1, y1]);
        else if (rawBelow.length) rawBelow.push([x1, y1]);
        else rawAbove.push([x1, y1]);
      }
    }
    if (rawBelow.length >= 2) {
      const b0 = rawBelow[0], bn = rawBelow[rawBelow.length - 1];
      const desc = ((b0[1] - bn[1]) / Math.max(1e-6, bn[0] - b0[0])) > 0.02 || (bn[1] <= 0.05 && b0[1] > 0.05);
      if (!desc) return { abovePts: projPts.slice(), belowPts: [] };
    }
    return { abovePts: rawAbove.length >= 2 ? rawAbove : [], belowPts: rawBelow.length >= 2 ? rawBelow : [] };
  }

  const api = {
    clampPct, numOrNull, normPool, normalizeWindowFilter, normalizePoolFilter,
    resolveBucketElapsedPct, resolvePoolBottleneck, resolveApiCapInfo, resolveRefillStartX, sanitizeCurvePairs, resolvePacerBucket,
    observeSlopePerPct, computeTrailingPaceFromPts, projectCurveTail, buildAvgCurvePts,
    computeApiPacerModel, computeIdePacerModel, formatExhaustDuration, fmtMetricValue,
    computeWindowProjection, splitProjPointsAt20,
  };
  V9.PacerMath = api;
  winRef.AgyV9.PacerMath = api;
  winRef.V9.PacerMath = api;
})();
