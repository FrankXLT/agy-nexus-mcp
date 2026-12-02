/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 — 5-Hour & 7-Day Quota Pacer Option Builder + Legacy Burndown */
(() => {
  const winRef = typeof window !== "undefined" ? window : globalThis;
  const gRef = typeof globalThis !== "undefined" ? globalThis : winRef;
  const V9 = (winRef.AgyV9 = winRef.AgyV9 || winRef.V9 || {});
  if (!winRef.V9 || typeof winRef.V9 !== "object") winRef.V9 = V9;

  const POOL_HUE_ORDER = { google: ["cobalt", "amethyst", "cerulean", "viridian"], claude: ["vermilion", "gold", "crimson"] };
  const THEMES = {
    white: { google: { cobalt: "#1D4ED8", amethyst: "#6D28D9", cerulean: "#0369A1", viridian: "#047857" }, claude: { vermilion: "#C2410C", gold: "#A16207", crimson: "#BE123C" } },
    paper: { google: { cobalt: "#1E40AF", amethyst: "#5B21B6", cerulean: "#0369A1", viridian: "#065F46" }, claude: { vermilion: "#C2410C", gold: "#92400E", crimson: "#9F1239" } },
    "dark-paper": { google: { cobalt: "#60A5FA", amethyst: "#C084FC", cerulean: "#38BDF8", viridian: "#34D399" }, claude: { vermilion: "#FB923C", gold: "#FBBF24", crimson: "#FB7185" } },
    dark: { google: { cobalt: "#60A5FA", amethyst: "#A78BFA", cerulean: "#38BDF8", viridian: "#2DD4BF" }, claude: { vermilion: "#FB923C", gold: "#FBBF24", crimson: "#FB7185" } },
  };
  const CANONICAL_POOL_IDS = new Set(["google_5h", "google_7d", "claude_5h", "claude_7d"]);
  const boundButtons = new WeakSet();
  let activeWin = "all", lastBundle = null, chartInstance = null, resizeCleanup = null, pendingCleanup = null, lastNarrow = null;

  const getDoc = () => (typeof document !== "undefined" ? document : (winRef.document || gRef.document || null));
  const esc = (s) => (V9.escHtml ? V9.escHtml(s) : String(s ?? "")
    .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;").replace(/'/g, "&#39;"));
  const clampPct = (v) => (Number.isFinite(Number(v)) ? Math.round(Math.max(0, Math.min(100, Number(v))) * 100) / 100 : 0);
  const fmtPct = (v) => clampPct(v).toFixed(1);
  const normPool = (p, id, lbl) => (/claude|partner|anthropic|gpt|openai/i.test(`${p || ""} ${id || ""} ${lbl || ""}`) ? "claude" : "google");

  const numOrNull = (v) => (typeof v === "number" ? (Number.isFinite(v) ? v : null) : (typeof v === "string" && v.trim() !== "" && Number.isFinite(Number(v)) ? Number(v) : null));
  function cssVar(name, fallback) {
    if (V9.cssVar) return V9.cssVar(name, fallback);
    try { const d = getDoc(), val = d?.documentElement && typeof getComputedStyle === "function" ? getComputedStyle(d.documentElement).getPropertyValue(name).trim() : ""; if (val) return val; } catch (_e) {}
    return fallback;
  }
  const normalizeWindowFilter = (win) => { const low = String(win || "all").trim().toLowerCase(); return low === "5h" ? "5h" : (/^(7d|wk|weekly)$/.test(low) ? "7d" : "all"); };
  function detectTheme(doc) {
    const raw = doc?.documentElement?.getAttribute ? String(doc.documentElement.getAttribute("data-theme") || "").trim().toLowerCase() : "";
    if (THEMES[raw]) return raw;
    const stTheme = V9.state && typeof V9.state.theme === "string" ? V9.state.theme.trim().toLowerCase() : "";
    return THEMES[stTheme] ? stTheme : "white";
  }

  function readThemeTokens(doc) {
    const theme = detectTheme(doc), dark = theme === "dark" || theme === "dark-paper";
    return {
      theme, dark, fontMono: cssVar("--font-mono", "monospace"),
      text: cssVar("--text-primary", dark ? "#F1F5F9" : "#0F172A"), sub: cssVar("--text-secondary", dark ? "#CBD5E1" : "#334155"),
      muted: cssVar("--text-muted", dark ? "#94A3B8" : "#475569"), spine: cssVar("--border-strong", dark ? "#334155" : "#CBD5E1"),
      grid: cssVar("--v9-bd-grid", cssVar("--border-hairline", dark ? "#1E293B" : "#E2E8F0")),
      cardBg: cssVar("--bg-card", cssVar("--bg-surface", dark ? "#0F1624" : "#FFFFFF")),
      surface: cssVar("--bg-surface", dark ? "#0F1624" : "#FFFFFF"), elev: cssVar("--bg-elevated", dark ? "#172135" : "#F8FAFC"),
      guide: cssVar("--text-muted", dark ? "#94A3B8" : "#64748B"), poolGemini: cssVar("--v9-pool-gemini", dark ? "#60A5FA" : "#1D4ED8"),
      poolPartner: cssVar("--v9-pool-partner", dark ? "#FB923C" : "#C2410C"), poolApi: cssVar("--v9-pool-api", cssVar("--tint-emerald-fg", dark ? "#34D399" : "#047857")),
      sunsetMuted: cssVar("--v9-sunset-muted", cssVar("--text-muted", dark ? "#94A3B8" : "#64748B")), alertOchre: cssVar("--v9-alert-ochre", cssVar("--v9-quota-low", dark ? "#FBBF24" : "#B45309")),
      danger: cssVar("--status-danger", cssVar("--v9-alert-brick", dark ? "#F87171" : "#B91C1C")),
    };
  }
  function normalizePoolFilter(pf) {
    if (!pf || pf === "all") return { google: true, partner: true, api: true };
    if (typeof pf === "string") {
      const k = pf.trim().toLowerCase();
      return k === "google" ? { google: true, partner: false, api: false } : (k === "partner" || k === "claude" ? { google: false, partner: true, api: false } : (k === "api" ? { google: false, partner: false, api: true } : { google: true, partner: true, api: true }));
    }
    if (Array.isArray(pf) || pf instanceof Set) {
      const items = Array.from(pf).map((x) => String(x || "").toLowerCase());
      return items.includes("all") ? { google: true, partner: true, api: true } : { google: items.includes("google"), partner: items.includes("partner") || items.includes("claude"), api: items.includes("api") };
    }
    return typeof pf === "object" ? { google: Boolean(pf.google), partner: Boolean(pf.partner ?? pf.claude), api: Boolean(pf.api) } : { google: true, partner: true, api: true };
  }

  function resolveBucketElapsedPct(bk, defaultWinSec) {
    if (!bk || typeof bk !== "object") return 0;
    const el = numOrNull(bk.elapsed_pct);
    if (el !== null) return clampPct(el);
    if (bk.has_active_reset && bk.reset_time) {
      const rtMs = Date.parse(String(bk.reset_time)), winSec = Math.max(1, Number(bk.window_seconds || defaultWinSec));
      if (Number.isFinite(rtMs)) return clampPct(((winSec - Math.max(0, Math.min(winSec, (rtMs - Date.now()) / 1000))) / winSec) * 100);
    }
    return 0;
  }

  function sanitizeCurvePairs(rawPts, meta) {
    if (!Array.isArray(rawPts)) return [];
    const pairs = [];
    rawPts.forEach((pt, idx) => {
      if (Array.isArray(pt) && pt.length >= 2) {
        const x = numOrNull(pt[0]), y = numOrNull(pt[1]);
        if (x !== null && y !== null) pairs.push([clampPct(x), clampPct(y), idx, false]);
        return;
      }
      if (!pt || typeof pt !== "object") return;
      const x = numOrNull(pt.elapsed_pct);
      const y = numOrNull(pt.remaining_pct !== undefined ? pt.remaining_pct : (pt.used_pct != null ? 100 - pt.used_pct : null));
      if (x === null || y === null) return;
      const tsMs = pt.ts ? Date.parse(String(pt.ts)) : NaN;
      pairs.push([clampPct(x), clampPct(y), Number.isFinite(tsMs) ? tsMs : idx, Boolean(pt.is_backfilled)]);
    });
    pairs.sort((a, b) => (a[0] !== b[0] ? a[0] - b[0] : a[2] - b[2]));
    const pts = pairs.map(([x, y]) => [x, y]);
    if (meta?.keepOrigin || pts.length < 2) return pts;
    const anyBf = Boolean(meta?.backfilled) || pairs.some((p) => p[3]);
    let leadEnd = 0;
    while (!anyBf && leadEnd + 1 < pts.length && pts[leadEnd][1] >= 99.95 && pts[leadEnd + 1][1] >= 99.95) leadEnd += 1;
    const trimmed = leadEnd > 0 && (pts[leadEnd][0] - pts[0][0]) > 5 ? pts.slice(leadEnd) : pts;
    const isEarly = meta?.earlyRefill === true || meta?.early_refill_detected === true;
    if (isEarly && trimmed.length >= 2 && trimmed[0][0] <= 0.5 && trimmed[0][1] >= 99.9 && trimmed[1][0] > 5 && trimmed[1][1] < 99.5) {
      return trimmed.slice(1);
    }
    return trimmed;
  }

  function resolvePacerBucket(winKey, poolKey, pacerDoc, bundle) {
    const normWin = normalizeWindowFilter(winKey) === "7d" ? "7d" : "5h", normPk = poolKey === "partner" || poolKey === "claude" ? "claude" : "google";
    const bid = `${normPk}_${normWin === "7d" ? "weekly" : "5h"}`, qp = bundle?.quota_and_pools || {};
    const rawBk = qp.pools?.[normPk]?.[normWin === "7d" ? "bucket_weekly" : "bucket_5h"] || null;
    const isPastGrace = (rst) => { const ms = rst != null && rst !== "" ? Date.parse(String(rst)) : NaN; return Number.isFinite(ms) && (ms + 60000) <= Date.now(); };
    const rollExpired = (b) => (!b || b.standby === true || b.cycle_state === "STANDBY" || !isPastGrace(b.reset_time ?? b.resetTime)) ? b : { id: b.id || bid, label: b.label || (normPk === "google" ? `Gemini ${normWin}` : `Partner ${normWin}`), pool: b.pool || normPk, window: b.window || normWin, cycle_state: "STANDBY", standby: true, cold_start: false, early_refill_detected: false, sample_count: 0, reset_time: null, elapsed_pct: 0, remaining_pct: 100, active_pace_pct_per_day: null, active_curve: [], ideal_curve: b.ideal_curve || [{ elapsed_pct: 0, remaining_pct: 100 }, { elapsed_pct: 100, remaining_pct: 0 }] };
    const fromDoc = pacerDoc?.buckets?.[bid] || (Array.isArray(pacerDoc?.windows?.[normWin]) ? pacerDoc.windows[normWin].find((b) => b && (b.id === bid || normPool(b.pool, b.id, b.label) === normPk)) : null);
    if (fromDoc && typeof fromDoc === "object") return rollExpired(fromDoc.reset_time == null && rawBk?.reset_time && !isPastGrace(rawBk.reset_time) ? Object.assign({ reset_time: rawBk.reset_time }, fromDoc) : fromDoc);
    const ps = qp.pacer_summary?.buckets?.[bid] || null, bdWin = qp.burndown?.windows?.[normWin];
    const bdEntry = Array.isArray(bdWin) ? bdWin.find((e) => e && (e.id === `${normPk}_${normWin}` || normPool(e.pool, e.id, e.label) === normPk)) : null;
    if (!ps && !rawBk && !bdEntry) return null;
    const rawRem = numOrNull(ps?.remaining_pct ?? rawBk?.remaining_pct ?? bdEntry?.remaining_pct);
    const rem = rawRem !== null ? clampPct(rawRem) : (numOrNull(rawBk?.used_pct) !== null ? clampPct(100 - numOrNull(rawBk.used_pct)) : null);
    const el = numOrNull(ps?.elapsed_pct) ?? (rawBk ? resolveBucketElapsedPct(rawBk, normWin === "7d" ? 604800 : 18000) : numOrNull(bdEntry?.elapsed_pct) ?? 0);
    const standby = ps ? ps.cycle_state === "STANDBY" : (!rawBk?.has_active_reset && rem !== null && rem >= 99.9);
    const curve = standby ? [] : (Array.isArray(bdEntry?.points) && bdEntry.points.length ? bdEntry.points : (rem !== null ? (el > 0.5 && el <= 5 && rem < 99.9 ? [{ elapsed_pct: 0, remaining_pct: 100 }, { elapsed_pct: el, remaining_pct: rem }] : [{ elapsed_pct: el, remaining_pct: rem }]) : []));
    const coldStart = ps ? ps.cycle_state === "COLD_START" : (!standby && curve.length < 2);
    return rollExpired({
      id: bid, label: normPk === "google" ? `Gemini ${normWin}` : `Partner ${normWin}`, pool: normPk, window: normWin,
      cycle_state: standby ? "STANDBY" : (coldStart ? "COLD_START" : (curve.length ? "ACTIVE" : "EMPTY")),
      standby, cold_start: coldStart, early_refill_detected: Boolean(ps?.early_refill_detected || rawBk?.early_refill_detected),
      sample_count: ps?.sample_count ?? curve.length, reset_time: rawBk?.reset_time || ps?.reset_time || bdEntry?.reset_time || null,
      elapsed_pct: clampPct(el), remaining_pct: rem, active_pace_pct_per_day: numOrNull(ps?.active_pace_pct_per_day),
      active_curve: curve, ideal_curve: [{ elapsed_pct: 0, remaining_pct: 100 }, { elapsed_pct: 100, remaining_pct: 0 }],
    });
  }
  function observeSlopePerPct(activePts) {
    const [curX, curY] = activePts[activePts.length - 1];
    if (activePts.length >= 2) { const [fX, fY] = activePts[0]; return (curX - fX) >= 0.05 ? Math.max(0, (fY - curY) / (curX - fX)) : 0; }
    return (curX > 0.5 && curY < 99.95) ? (100 - curY) / curX : 0;
  }
  function projectCurveTail(activePts, pacePctPerDay, winHours, opts) {
    if (!activePts.length) return { projPts: [], expPct: null, exhaustX: null, exhaustHours: null };
    const [curX, curY] = activePts[activePts.length - 1], wHrs = Math.max(1, Number(winHours || 5)), pDay = numOrNull(pacePctPerDay);
    const elapsedHours = (curX / 100) * wHrs, obsSlopePerPct = observeSlopePerPct(activePts);
    let slope = pDay !== null && pDay >= 0 ? (pDay * (wHrs / 24)) / 100 : obsSlopePerPct;
    if (wHrs >= 100 && elapsedHours < 36.0) {
      const dRem = activePts.length >= 2 ? Math.max(0, activePts[0][1] - curY) : Math.max(0, 100 - curY), dHrs = activePts.length >= 2 ? ((curX - activePts[0][0]) / 100) * wHrs : elapsedHours;
      const obsHr = dRem / Math.max(dHrs, 36.0), baseDay = pDay !== null && pDay >= 0 ? (opts?.calibrated ? pDay : Math.min(pDay, 14.3)) : null;
      const avgHr = baseDay !== null ? (baseDay / 24) : Math.min(obsHr * 0.25, 14.3 / 24), blendW = Math.max(0, Math.min(1, elapsedHours / 36.0));
      slope = (blendW * obsHr + (1 - blendW) * avgHr) * (wHrs / 100);
    }
    if (curX >= 99.95) return { projPts: [], expPct: curY, exhaustX: curY <= 0.05 ? curX : null, exhaustHours: curY <= 0.05 ? 0 : null };
    if (slope <= 0.0005) return { projPts: [[curX, curY], [100, curY]], expPct: curY, exhaustX: null, exhaustHours: null };
    const rawEnd = curY - slope * (100 - curX);
    if (rawEnd < 0) { const exhaustX = clampPct(Math.min(100, Math.max(curX, curX + curY / slope))); return { projPts: [[curX, curY], [exhaustX, 0]], expPct: 0, exhaustX, exhaustHours: Math.max(0, ((exhaustX - curX) / 100) * wHrs) }; }
    const expPct = clampPct(rawEnd);
    return { projPts: [[curX, curY], [100, expPct]], expPct, exhaustX: null, exhaustHours: null };
  }
  function computeApiPacerModel(winKey, bundle) {
    const b = bundle?.gemini_api_budget, configured = Boolean(b && b.configured !== false && b.state !== "Not Configured");
    const wb = configured ? b?.windows?.[winKey] : null, limitUsd = numOrNull(wb?.limit_usd);
    if (!configured || !wb || limitUsd === null || limitUsd <= 0) {
      return { poolKey: "api", label: "Gemini API", state: configured ? "EMPTY" : "UNCONFIGURED", activePts: [], avgPts: [], projPts: [], curRem: null, actPct: null, expPct: null, exhaustX: null, exhaustHours: null, earlyRefill: false, hasData: false, elapsedPct: 0, limitUsd: limitUsd || 0, spentUsd: 0, headroomUsd: 0 };
    }
    const spentUsd = Math.max(0, numOrNull(wb.spent_usd) ?? Math.max(0, limitUsd - (numOrNull(wb.headroom_usd) ?? limitUsd)));
    const curRem = clampPct(Math.max(0, 100 * (1 - spentUsd / limitUsd))), elPct = numOrNull(wb.elapsed_pct) !== null ? clampPct(wb.elapsed_pct) : 100, rawPts = [];
    (Array.isArray(wb.series) ? wb.series : []).forEach((pt) => {
      if (Array.isArray(pt) && pt.length >= 2) { const x = numOrNull(pt[0]), y = numOrNull(pt[1]); if (x !== null && y !== null && clampPct(x) <= elPct + 0.05) rawPts.push([clampPct(x), clampPct(y)]); }
      else if (pt && typeof pt === "object") { const x = numOrNull(pt.elapsed_pct), yP = numOrNull(pt.remaining_pct), yU = numOrNull(pt.remaining_usd), y = yP !== null ? clampPct(yP) : (yU !== null ? clampPct((yU / limitUsd) * 100) : null); if (x !== null && y !== null && clampPct(x) <= elPct + 0.05) rawPts.push([clampPct(x), y]); }
    });
    rawPts.sort((a, b) => a[0] - b[0]);
    const pts = [];
    rawPts.forEach(([x, y]) => { if (pts.length && Math.abs(pts[pts.length - 1][0] - x) <= 0.01) pts[pts.length - 1][1] = Math.min(pts[pts.length - 1][1], y); else pts.push([x, y]); });
    if (!pts.length || pts[0][0] > 0.05 || pts[0][1] < 99.9) pts.unshift([0, 100]);
    let prevY = 100;
    const activePts = pts.map(([x, y]) => { prevY = Math.min(prevY, y); return [x, prevY]; });
    const last = activePts[activePts.length - 1], endY = Math.min(prevY, curRem);
    if (elPct > last[0] + 0.05 || (activePts.length === 1 && endY < last[1] - 0.05)) activePts.push([elPct, endY]);
    else if (elPct >= last[0] - 0.05 && activePts.length > 1) activePts[activePts.length - 1] = [elPct, endY];
    const finalRem = activePts[activePts.length - 1][1];
    const proj = elPct < 99.95 && elPct > 0.5 && finalRem < 100 ? projectCurveTail(activePts, null, winKey === "7d" ? 168 : 5) : { projPts: [], expPct: finalRem, exhaustX: finalRem <= 0.05 ? elPct : null, exhaustHours: null };
    return {
      poolKey: "api", label: "Gemini API", state: "ACTIVE", activePts, avgPts: [], projPts: proj.projPts, curRem, actPct: curRem, expPct: proj.expPct,
      exhaustX: proj.exhaustX, exhaustHours: proj.exhaustHours, earlyRefill: false, hasData: true, elapsedPct: elPct, limitUsd, spentUsd, headroomUsd: Math.max(0, limitUsd - spentUsd),
    };
  }
  function computeIdePacerModel(winKey, poolKey, pacerDoc, bundle) {
    const label = poolKey === "google" ? "Google Pool" : "Partner Pool", winHours = winKey === "7d" ? 168 : 5, bkt = resolvePacerBucket(winKey, poolKey, pacerDoc, bundle);
    if (!bkt) return { poolKey, label, state: "EMPTY", isStandby: false, activePts: [], avgPts: [], projPts: [], curRem: null, actPct: null, expPct: null, exhaustX: null, exhaustHours: null, earlyRefill: false, hasData: false, elapsedPct: 0, resetTime: null, sampleCount: 0 };
    const earlyRefill = Boolean(bkt.early_refill_detected), activePts = sanitizeCurvePairs(bkt.active_curve, { earlyRefill, backfilled: Boolean(bkt.backfilled) });
    const rawRem = activePts.length ? activePts[activePts.length - 1][1] : numOrNull(bkt.remaining_pct);
    const isStandby = Boolean(bkt.standby === true || bkt.cycle_state === "STANDBY" || (rawRem !== null && rawRem >= 99.95 && bkt.cycle_state === "STANDBY"));
    const rstRaw = bkt.reset_time ?? bkt.resetTime, rstMs = rstRaw != null && rstRaw !== "" ? Date.parse(String(rstRaw)) : NaN;
    const isExpired = !isStandby && Number.isFinite(rstMs) && (rstMs + 60000) <= Date.now();
    if (isStandby || isExpired) {
      return {
        poolKey, label, state: "STANDBY", isStandby: true, standbyLabel: "Standby · 100%", activePts: [[0, 100], [100, 100]], avgPts: [], projPts: [],
        curRem: 100, actPct: 100, expPct: 100, exhaustX: null, exhaustHours: null, earlyRefill: false, hasData: true, elapsedPct: 0, resetTime: null, sampleCount: isExpired ? 0 : (bkt.sample_count ?? 0),
      };
    }
    const isCold = Boolean(bkt.cold_start === true || bkt.cycle_state === "COLD_START" || (activePts.length < 2 && bkt.remaining_pct != null));
    const elPct = activePts.length ? activePts[activePts.length - 1][0] : clampPct(bkt.elapsed_pct ?? 0);
    const isEmpty = activePts.length === 0 && rawRem === null, rawPace = numOrNull(bkt.active_pace_pct_per_day);
    const closedPaces = Array.isArray(bkt.closed_cycles) ? bkt.closed_cycles.map((c) => numOrNull(c?.active_pace_pct_per_day)).filter((v) => v !== null && v >= 0) : [];
    const histPace = closedPaces.length ? closedPaces.reduce((a, b) => a + b, 0) / closedPaces.length : null, early7d = winHours >= 100 && ((elPct / 100) * winHours) < 36.0;
    const pace = early7d ? (histPace !== null ? histPace : (rawPace !== null && rawPace >= 0 ? Math.min(rawPace, 14.3) : null)) : rawPace;
    let avgPts = [];
    if (pace !== null && pace >= 0) avgPts = [[0, 100], [100, clampPct(100 - pace * (winHours / 24))]];
    else if (!isEmpty && Array.isArray(bkt.ideal_curve) && bkt.ideal_curve.length >= 2) avgPts = sanitizeCurvePairs(bkt.ideal_curve, { keepOrigin: true });
    const proj = activePts.length ? projectCurveTail(activePts, pace, winHours, { calibrated: histPace !== null }) : { projPts: [], expPct: null, exhaustX: null, exhaustHours: null };
    const curRem = rawRem !== null ? clampPct(rawRem) : null;
    return {
      poolKey, label, state: isEmpty ? "EMPTY" : (isCold ? "COLD_START" : "ACTIVE"), isStandby: false, activePts, avgPts, projPts: proj.projPts,
      curRem, actPct: curRem, expPct: proj.expPct, exhaustX: proj.exhaustX, exhaustHours: proj.exhaustHours, earlyRefill, hasData: activePts.length > 0 || avgPts.length > 0,
      elapsedPct: elPct, resetTime: bkt.reset_time || null, sampleCount: bkt.sample_count ?? activePts.length,
    };
  }

  function formatExhaustDuration(hours) {
    if (hours === null || !Number.isFinite(hours)) return "";
    if (hours <= 0.02) return "0% now";
    const totMin = Math.max(1, Math.round(hours * 60)), hr = Math.floor(totMin / 60), min = totMin % 60, days = Math.floor(hr / 24);
    return days >= 1 ? `0% in ${days}d ${hr % 24}h` : (hr >= 1 ? `0% in ${hr}h ${min}m` : `0% in ${totMin}m`);
  }

  function fmtMetricValue(val, metric) {
    const n = Number.isFinite(Number(val)) ? Math.max(0, Number(val)) : 0, pfx = n > 0 ? "~" : "";
    if (metric === "cost") return `${pfx}${V9.fmtUsd ? V9.fmtUsd(n) : `$${n.toFixed(2)}`}`;
    const numStr = V9.fmtNum ? V9.fmtNum(Math.round(n)) : Math.round(n).toLocaleString("en-US");
    return `${pfx}${numStr} ${metric === "tokens" ? "tok" : "steps"}`;
  }

  function computeWindowProjection(winKey, pacerDoc, bundle, metric, poolFilter) {
    const normWin = normalizeWindowFilter(winKey) === "7d" ? "7d" : "5h", filter = normalizePoolFilter(poolFilter);
    const mKey = metric === "cost" ? "cost" : (metric === "tokens" ? "tokens" : "steps");
    const metricLabel = mKey === "cost" ? "$ Cost" : (mKey === "tokens" ? "Tokens" : "Steps");
    const gM = computeIdePacerModel(normWin, "google", pacerDoc, bundle), pM = computeIdePacerModel(normWin, "partner", pacerDoc, bundle), aM = computeApiPacerModel(normWin, bundle);
    const cands = [filter.google ? gM : null, filter.partner ? pM : null].filter((m) => m && m.expPct !== null && m.state !== "STANDBY" && m.state !== "EMPTY");
    if (filter.api && aM.hasData && aM.expPct !== null && !cands.length) cands.push(aM);
    cands.sort((a, b) => a.expPct - b.expPct);
    const ex = cands.filter((m) => m.exhaustHours !== null).sort((a, b) => a.exhaustHours - b.exhaustHours);
    const expPct = cands.length ? cands[0].expPct : (((filter.google && gM.state === "STANDBY") || (filter.partner && pM.state === "STANDBY")) ? 100 : null);
    const exhaustHours = ex.length ? ex[0].exhaustHours : null;
    const pools = bundle?.quota_and_pools?.pools || {}, burnField = normWin === "7d" ? "burn_7d" : "burn_5h", prop = mKey === "cost" ? "cost_usd" : (mKey === "tokens" ? "tokens" : "steps");
    let curVal = 0, projVal = 0;
    [[filter.google, pools.google?.[burnField], gM], [filter.partner, pools.claude?.[burnField], pM]].forEach(([on, burn, mod]) => {
      if (!on || !burn) return;
      const v = Math.max(0, numOrNull(burn[prop]) ?? 0);
      curVal += v; projVal += v * (mod.elapsedPct >= 5 && mod.elapsedPct < 100 ? 100 / mod.elapsedPct : 1);
    });
    if (filter.api && mKey === "cost" && aM.hasData) {
      curVal += aM.spentUsd; projVal += aM.elapsedPct >= 5 && aM.elapsedPct < 100 ? aM.spentUsd * (100 / aM.elapsedPct) : aM.spentUsd;
    }
    return {
      winKey: normWin, expPct, exhaustHours, exhaustInLabel: formatExhaustDuration(exhaustHours), metric: mKey, metricLabel,
      metricValueFmt: fmtMetricValue(projVal, mKey), currentMetricValue: curVal, projectedMetricValue: projVal,
      states: { google: gM.state, partner: pM.state, api: aM.state, earlyRefill: Boolean((filter.google && gM.earlyRefill) || (filter.partner && pM.earlyRefill)), hasActiveData: Boolean((filter.google && gM.hasData) || (filter.partner && pM.hasData) || (filter.api && aM.hasData)) },
      pools: { google: gM, partner: pM, api: aM },
    };
  }

  function buildPacerAxis(isX, winKey, t, narrow) {
    const name = isX ? (winKey === "7d" ? "Elapsed (0d .. 7d)" : "Elapsed (0h .. 5h)") : "Remaining %";
    return {
      type: "value", min: 0, max: 100, interval: isX ? (narrow ? 50 : (winKey === "7d" ? 25 : 20)) : 25,
      name, nameLocation: "middle", nameGap: isX ? 21 : (narrow ? 31 : 35), nameTextStyle: { color: t.muted, fontSize: 11, fontFamily: t.fontMono },
      axisLine: isX ? { lineStyle: { color: t.spine } } : { show: false }, axisTick: { show: false },
      axisLabel: {
        color: t.muted, fontSize: narrow ? 10 : 11, fontFamily: t.fontMono, margin: 6,
        formatter: (v) => (!isX ? `${v}%` : (winKey === "7d" ? (v === 0 ? "0d" : (v === 100 ? "7d" : `${((v * 7) / 100).toFixed(1)}d`)) : `${Math.round((v * 5) / 10) / 10}h`)),
      },
      splitLine: { lineStyle: { color: t.grid, type: "dashed" } },
    };
  }

  function splitProjPointsAt20(projPts) {
    if (!Array.isArray(projPts) || projPts.length < 2) return { abovePts: [], belowPts: [] };
    if (projPts[0][1] <= 20) return { abovePts: [], belowPts: projPts.slice() };
    const abovePts = [projPts[0]], belowPts = [];
    for (let i = 1; i < projPts.length; i++) {
      const [x0, y0] = projPts[i - 1], [x1, y1] = projPts[i];
      if (!belowPts.length && y0 > 20 && y1 < 20) {
        const x20 = clampPct(x0 + ((y0 - 20) / (y0 - y1)) * (x1 - x0));
        abovePts.push([x20, 20]); belowPts.push([x20, 20], [x1, y1]);
      } else if (!belowPts.length && y0 === 20 && y1 < 20) belowPts.push([x0, y0], [x1, y1]);
      else if (belowPts.length) belowPts.push([x1, y1]);
      else abovePts.push([x1, y1]);
    }
    return { abovePts: abovePts.length >= 2 ? abovePts : [], belowPts: belowPts.length >= 2 ? belowPts : [] };
  }

  function pushPacerPoolSeries(series, mod, color, t, winKey, flatRank) {
    const isSb = Boolean(mod.isStandby || mod.state === "STANDBY"), rank = Number.isInteger(flatRank) ? flatRank : -1;
    const mapPts = (pts, kind) => pts.map(([x, y]) => ({ value: [x, y], meta: { label: mod.label, kind, isStandby: isSb && kind === "Standby · 100%", x, y } }));
    const halo = t.cardBg || t.surface, danger = t.danger || (t.dark ? "#F87171" : "#B91C1C");
    if (mod.avgPts.length >= 2) series.push({ id: `${mod.poolKey}_${winKey}_avg`, name: `${mod.label} Active Avg`, type: "line", symbol: "none", lineStyle: { color, width: 1.4, type: "dotted", opacity: 0.45 }, z: 1, data: mapPts(mod.avgPts, "Active-Period Avg") });
    if (mod.projPts.length >= 2) {
      const { abovePts, belowPts } = splitProjPointsAt20(mod.projPts);
      if (abovePts.length >= 2) series.push({ id: `${mod.poolKey}_${winKey}_proj`, name: `${mod.label} Expected`, type: "line", showSymbol: false, symbol: "none", lineStyle: { color, width: 1.7, type: "dashed", opacity: 0.85 }, z: 2, data: mapPts(abovePts, "Expected at Reset") });
      if (belowPts.length >= 2) series.push({
        id: `${mod.poolKey}_${winKey}_proj_danger`, name: `${mod.label} Expected`, type: "line", showSymbol: mod.exhaustX !== null, symbol: "circle",
        symbolSize: (_, p) => (p.dataIndex === belowPts.length - 1 && mod.exhaustX !== null ? 5.5 : 0),
        itemStyle: { color: danger, borderColor: halo, borderWidth: 1.2 }, lineStyle: { color: danger, width: 1.7, type: "dashed", opacity: 0.92 }, z: 2, data: mapPts(belowPts, "Expected at Reset"),
      });
    }
    if (mod.activePts.length >= 1) {
      const ls = rank === 0 ? { color, width: 2.2, type: "solid", opacity: 0.72 }
        : (rank === 1 ? { color, width: 2.2, type: [7, 5], opacity: 0.95 }
          : (rank >= 2 ? { color, width: 2.2, type: [4, 4], dashOffset: 3, opacity: 0.95 }
            : { color, width: isSb ? 1.8 : 2.3, type: "solid", opacity: isSb ? 0.65 : 1 }));
      const zVal = rank === 0 ? 2 : (rank === 1 ? 4 : (rank >= 2 ? 5 : (isSb ? 2 : 3)));
      series.push({
        id: `${mod.poolKey}_${winKey}_actual`, name: isSb ? `${mod.label} · Standby · 100%` : `${mod.label} Actual`, type: "line", showSymbol: true, showAllSymbol: true, symbol: "circle",
        symbolSize: (_, p) => (p.dataIndex === mod.activePts.length - 1 ? (isSb ? 5.5 : 7) : 0), itemStyle: { color, borderColor: halo, borderWidth: 1.5, opacity: rank === 0 ? 0.72 : (rank >= 1 ? 0.95 : (isSb ? 0.75 : 1)) },
        lineStyle: ls, smooth: isSb || rank >= 0 ? false : 0.25, smoothMonotone: "x",
        emphasis: { focus: "series", scale: 1.3 }, z: zVal, data: mapPts(mod.activePts, isSb ? "Standby · 100%" : "Actual"),
      });
    }
  }

  function buildPacerChartOption(winKey, pacerDoc, bundle, stateOpts) {
    const opts = stateOpts && typeof stateOpts === "object" ? stateOpts : {};
    const normWin = normalizeWindowFilter(winKey) === "7d" ? "7d" : "5h", t = readThemeTokens(opts.themeDoc || getDoc());
    const narrow = Number(opts.widthPx || 440) < 380, filter = normalizePoolFilter(opts.poolFilter);
    const proj = computeWindowProjection(normWin, pacerDoc, bundle, opts.metric || V9.state?.metric || "steps", filter), series = [];
    const visible = [filter.google ? [proj.pools.google, t.poolGemini] : null, filter.partner ? [proj.pools.partner, t.poolPartner] : null, filter.api ? [proj.pools.api, t.poolApi] : null].filter(Boolean);
    const flat100 = visible.map(([m]) => m).filter((m) => Boolean(m && m.activePts?.length >= 2 && m.activePts.every(([, y]) => y >= 99.95) && (m.isStandby || m.poolKey === "api")));
    visible.forEach(([m, col]) => pushPacerPoolSeries(series, m, col, t, normWin, flat100.length >= 2 ? flat100.indexOf(m) : -1));
    return {
      animation: false, backgroundColor: "transparent", legend: { show: false },
      tooltip: {
        trigger: "item", confine: true, backgroundColor: t.elev, borderColor: t.spine, borderWidth: 1,
        extraCssText: "font-variant-numeric:tabular-nums;", textStyle: { color: t.text, fontSize: 12, fontFamily: t.fontMono },
        formatter: (p) => {
          const m = p?.data?.meta; if (!m) return "";
          if (m.isStandby) return `<strong>${esc(m.label)}</strong> · Standby · 100%`;
          const sp = normWin === "7d" ? `${((m.x * 7) / 100).toFixed(1)}d` : `${((m.x * 5) / 100).toFixed(1)}h`;
          return `<strong>${esc(m.label)}</strong> · ${esc(m.kind)}<br>Remaining: <strong>${fmtPct(m.y)}%</strong><br>Elapsed: ${esc(sp)} (${fmtPct(m.x)}%)`;
        },
      },
      grid: { left: narrow ? 40 : 46, right: 14, top: 14, bottom: narrow ? 32 : 34, containLabel: false },
      xAxis: buildPacerAxis(true, normWin, t, narrow), yAxis: buildPacerAxis(false, normWin, t, narrow), series,
    };
  }

  function buildSmoothSvgPath(xy, smooth) {
    if (!smooth || xy.length < 3) return `M${xy.map(([x, y]) => `${x.toFixed(1)},${y.toFixed(1)}`).join(" L")}`;
    const n = xy.length, d = [], m = new Array(n).fill(0);
    for (let i = 0; i < n - 1; i++) { const dx = xy[i + 1][0] - xy[i][0]; d.push(dx > 0.05 ? (xy[i + 1][1] - xy[i][1]) / dx : 0); }
    m[0] = d[0]; m[n - 1] = d[n - 2];
    for (let i = 1; i < n - 1; i++) m[i] = d[i - 1] * d[i] > 0 ? (2 * d[i - 1] * d[i]) / (d[i - 1] + d[i]) : 0;
    let out = `M${xy[0][0].toFixed(1)},${xy[0][1].toFixed(1)}`;
    for (let i = 0; i < n - 1; i++) {
      const [x0, y0] = xy[i], [x1, y1] = xy[i + 1], t3 = (x1 - x0) / 3;
      out += ` C${(x0 + t3).toFixed(1)},${(y0 + t3 * m[i]).toFixed(1)} ${(x1 - t3).toFixed(1)},${(y1 - t3 * m[i + 1]).toFixed(1)} ${x1.toFixed(1)},${y1.toFixed(1)}`;
    }
    return out;
  }

  function renderPacerFallbackSvg(host, winKey, opt, tokens) {
    if (!host) return;
    const t = tokens || readThemeTokens(getDoc()), normWin = normalizeWindowFilter(winKey) === "7d" ? "7d" : "5h";
    const w = 480, h = 208, padL = 44, padR = 14, padT = 14, padB = 34, pw = w - padL - padR, ph = h - padT - padB;
    const pxN = (x) => padL + (clampPct(x) / 100) * pw, pyN = (y) => padT + ((100 - clampPct(y)) / 100) * ph;
    const px = (x) => pxN(x).toFixed(1), py = (y) => pyN(y).toFixed(1);
    const xTicks = normWin === "7d" ? [0, 25, 50, 75, 100] : [0, 20, 40, 60, 80, 100];
    const xGrid = xTicks.map((tk) => `<line x1="${px(tk)}" y1="${padT}" x2="${px(tk)}" y2="${padT + ph}" stroke="${t.grid}" stroke-dasharray="3 3" /><text x="${px(tk)}" y="${padT + ph + 14}" text-anchor="middle" fill="${t.muted}" font-size="10" font-family="${esc(t.fontMono)}">${normWin === "7d" ? (tk === 0 ? "0d" : (tk === 100 ? "7d" : `${((tk * 7) / 100).toFixed(1)}d`)) : `${Math.round((tk * 5) / 100)}h`}</text>`).join("");
    const yGrid = [0, 25, 50, 75, 100].map((tk) => `<line x1="${padL}" y1="${py(tk)}" x2="${padL + pw}" y2="${py(tk)}" stroke="${t.grid}" stroke-dasharray="3 3" /><text x="${padL - 6}" y="${Number(py(tk)) + 3}" text-anchor="end" fill="${t.muted}" font-size="10" font-family="${esc(t.fontMono)}">${tk}%</text>`).join("");
    const ordered = (opt?.series || []).slice().sort((a, b) => (a.z ?? 0) - (b.z ?? 0));
    const sHtml = ordered.map((sr) => {
      const col = esc(sr.lineStyle?.color || t.poolGemini), lt = sr.lineStyle?.type || "solid", op = sr.lineStyle?.opacity ?? 1;
      const dashArr = lt === "dotted" ? "2 3" : (Array.isArray(lt) ? lt.join(" ") : (lt === "dashed" ? "5 4" : ""));
      const dashOff = numOrNull(sr.lineStyle?.dashOffset);
      const dash = `${dashArr ? ` stroke-dasharray="${esc(dashArr)}"` : ""}${dashOff !== null ? ` stroke-dashoffset="${dashOff}"` : ""}`;
      const pts = (sr.data || []).map((d) => (Array.isArray(d) ? d : d?.value)).filter((v) => Array.isArray(v) && v.length >= 2);
      const dAttr = pts.length >= 2 ? buildSmoothSvgPath(pts.map(([x, y]) => [pxN(x), pyN(y)]), lt === "solid") : "";
      const pathEl = dAttr ? `<path d="${dAttr}" fill="none" stroke="${col}" stroke-width="${sr.lineStyle?.width || 2}" stroke-opacity="${op}"${dash} stroke-linecap="round" stroke-linejoin="round" />` : "";
      const dotPt = (lt === "solid" || sr.showSymbol) && pts.length ? pts[pts.length - 1] : null;
      const dotCol = esc(sr.itemStyle?.color || col), dotR = lt === "solid" ? "3.5" : "2.8", dotBw = lt === "solid" ? "1.5" : "1.2";
      const dotEl = dotPt ? `<circle cx="${px(dotPt[0])}" cy="${py(dotPt[1])}" r="${dotR}" fill="${dotCol}" stroke="var(--bg-card, ${esc(t.surface)})" stroke-width="${dotBw}" />` : "";
      return `${pathEl}${dotEl}`;
    }).join("");
    const emptyMsg = !ordered.length ? `<text x="${padL + pw / 2}" y="${padT + ph / 2}" text-anchor="middle" fill="${t.sunsetMuted}" font-size="11" font-family="${esc(t.fontMono)}">No active cycle samples</text>` : "";
    host.innerHTML = `<svg class="v9-pacer-svg" viewBox="0 0 ${w} ${h}" role="img" aria-label="${normWin === "7d" ? "7-Day Pacer" : "5-Hour Pacer"} chart">${xGrid}${yGrid}<line x1="${padL}" y1="${padT}" x2="${padL}" y2="${padT + ph}" stroke="${t.spine}" /><line x1="${padL}" y1="${padT + ph}" x2="${padL + pw}" y2="${padT + ph}" stroke="${t.spine}" />${sHtml}${emptyMsg}</svg>`;
  }

  // --- Legacy #v9BurndownCard Support & Exported Burndown Helpers ---
  function normalizeSeriesEntry(raw, fallbackWin) {
    if (!raw || typeof raw !== "object") return null;
    const pool = normPool(raw.pool, raw.id, raw.label);
    let win = normalizeWindowFilter(raw.window || fallbackWin) === "7d" ? "7d" : "5h";
    const rt = raw.reset_time || raw.resetTime || null, rtMs = rt ? Date.parse(String(rt)) : NaN, winSec = numOrNull(raw.window_seconds);
    if (win === "5h" && ((winSec !== null && winSec > 21600) || (Number.isFinite(rtMs) && (rtMs - Date.now()) > 21600e3))) win = "7d";
    const rawRem = numOrNull(raw.remaining_pct), rawUsed = numOrNull(raw.used_pct), fbEl = numOrNull(raw.elapsed_pct);
    const fbRem = rawRem !== null ? rawRem : (rawUsed !== null ? 100 - rawUsed : null);
    const pts = sanitizeCurvePairs(raw.points, { earlyRefill: Boolean(raw.early_refill || raw.early_refill_detected) }).map(([elapsed_pct, remaining_pct]) => ({ elapsed_pct, remaining_pct }));
    if (!pts.length && fbRem !== null) pts.push({ elapsed_pct: clampPct(fbEl ?? 0), remaining_pct: clampPct(fbRem) });
    if (!pts.length) return null;
    const lastPt = pts[pts.length - 1], prevPct = "previous_remaining_pct" in raw ? numOrNull(raw.previous_remaining_pct) : (pts.length >= 2 ? pts[pts.length - 2].remaining_pct : null);
    const rawCnt = numOrNull(raw.sample_count), poolLabel = pool === "google" ? "Gemini" : "Partner";
    return {
      id: String(raw.id || `${pool}_${win}`), label: String(raw.label || `${poolLabel} ${win}`), pool, poolLabel, window: win, hue_key: String(raw.hue_key || POOL_HUE_ORDER[pool][0]),
      reset_time: rt, elapsed_pct: fbEl !== null ? clampPct(fbEl) : lastPt.elapsed_pct, remaining_pct: fbRem !== null ? clampPct(fbRem) : lastPt.remaining_pct,
      previous_remaining_pct: prevPct !== null ? clampPct(prevPct) : null, sample_count: rawCnt !== null && rawCnt > 0 ? Math.max(Math.round(rawCnt), pts.length) : pts.length, points: pts,
    };
  }
  function extractBurndownWindows(bundle) {
    const qp = bundle?.quota_and_pools || {}, bd = qp.burndown || bundle?.burndown || null, out = { "5h": [], "7d": [] };
    if (bd?.windows && typeof bd.windows === "object") ["5h", "7d"].forEach((wk) => (Array.isArray(bd.windows[wk]) ? bd.windows[wk] : []).forEach((it) => { const n = normalizeSeriesEntry(it, wk); if (n) out[n.window].push(n); }));
    else if (bd?.series && typeof bd.series === "object") Object.values(bd.series).forEach((it) => { const n = normalizeSeriesEntry(it, "5h"); if (n) out[n.window].push(n); });
    if (out["5h"].length || out["7d"].length) return out;
    const pools = qp.pools || {};
    [["google", "5h", "bucket_5h", "Gemini 5h", 18000], ["google", "7d", "bucket_weekly", "Gemini 7d", 604800], ["claude", "5h", "bucket_5h", "Partner 5h", 18000], ["claude", "7d", "bucket_weekly", "Partner 7d", 604800]].forEach(([pk, win, bkKey, lbl, defSec]) => {
      const bk = pools[pk]?.[bkKey];
      if (!bk || (numOrNull(bk.remaining_pct) === null && numOrNull(bk.used_pct) === null)) return;
      const rem = numOrNull(bk.remaining_pct) !== null ? clampPct(bk.remaining_pct) : clampPct(100 - numOrNull(bk.used_pct)), el = resolveBucketElapsedPct(bk, defSec);
      const n = normalizeSeriesEntry({ id: `${pk}_${win}`, label: lbl, pool: pk, window: win, hue_key: POOL_HUE_ORDER[pk][0], reset_time: bk.reset_time || null, elapsed_pct: el, remaining_pct: rem, previous_remaining_pct: numOrNull(bk.previous_remaining_pct), sample_count: 1, points: [{ elapsed_pct: el, remaining_pct: rem }] }, win);
      if (n) out[win].push(n);
    });
    return out;
  }
  function collectVisibleSeries(windows, winFilter, themeName) {
    const pal = THEMES[themeName] || THEMES.white, raw = (winFilter === "5h" ? windows["5h"] : (winFilter === "7d" ? windows["7d"] : windows["5h"].concat(windows["7d"]))).slice();
    raw.sort((a, b) => (a.pool !== b.pool ? (a.pool === "google" ? -1 : 1) : (a.window !== b.window ? (a.window === "5h" ? -1 : 1) : (a.id === `${a.pool}_${a.window}` ? 0 : 1) - (b.id === `${b.pool}_${b.window}` ? 0 : 1))));
    const parents = Object.create(null), seen = new Set(), used = { google: new Set(), claude: new Set() };
    raw.forEach((sr) => { const cid = `${sr.pool}_${sr.window}`; if (sr.id === cid && CANONICAL_POOL_IDS.has(cid) && !parents[cid]) parents[cid] = sr; });
    const sameRst = (a, b) => { const ar = a.reset_time ? Date.parse(String(a.reset_time)) : NaN, br = b.reset_time ? Date.parse(String(b.reset_time)) : NaN; return (!Number.isFinite(ar) && !Number.isFinite(br)) || (Number.isFinite(ar) && Number.isFinite(br) && Math.abs(ar - br) <= 180e3); };
    return raw.filter((sr) => { const cid = `${sr.pool}_${sr.window}`, p = parents[cid]; if ((sr.id !== cid && p && Math.abs(sr.remaining_pct - p.remaining_pct) <= 0.6 && sameRst(sr, p)) || seen.has(sr.id)) return false; seen.add(sr.id); return true; }).map((sr) => {
      const order = POOL_HUE_ORDER[sr.pool] || POOL_HUE_ORDER.google;
      let hue = order.includes(sr.hue_key) ? sr.hue_key : order[0];
      if (used[sr.pool].has(hue)) hue = order.find((h) => !used[sr.pool].has(h)) || order[used[sr.pool].size % order.length];
      used[sr.pool].add(hue); return Object.assign({}, sr, { hue_key: hue, color: pal[sr.pool]?.[hue] || pal.google.cobalt });
    });
  }
  function renderLegacyLegendMeta(doc, visible) {
    const legEl = doc.getElementById("v9BurndownLegend"), sumEl = doc.getElementById("v9BurndownSummary") || doc.getElementById("v9BurndownMeta");
    if (legEl) legEl.innerHTML = visible.length ? visible.map((sr) => {
      const d = sr.previous_remaining_pct !== null ? sr.remaining_pct - sr.previous_remaining_pct : null, dTxt = d === null ? "--" : (Math.abs(d) < 0.05 ? "0.0%" : `${d > 0 ? "+" : ""}${d.toFixed(1)}%`);
      return `<span class="v9-bd-leg-item" data-series-id="${esc(sr.id)}" data-pool="${esc(sr.pool)}"><span class="v9-bd-swatch is-line" style="--v9-bd-color:${esc(sr.color)}"></span><span>${esc(sr.label)}</span><strong>${fmtPct(sr.remaining_pct)}%</strong><span class="va-pill v9-bd-delta" data-variant="tag">${esc(dTxt)}</span></span>`;
    }).join("") + '<span class="v9-bd-leg-item"><span class="v9-bd-swatch is-dashed"></span><span>Ideal uniform guide</span></span>' : "";
    if (!sumEl) return;
    if (!visible.length) { sumEl.innerHTML = "0 samples · waiting for telemetry"; return; }
    const mx = visible.reduce((m, s) => Math.max(m, s.sample_count || 0), 0), pr = visible.find((s) => s.elapsed_pct > 0 || s.remaining_pct < 99.95) || visible[0], df = pr.remaining_pct - clampPct(100 - pr.elapsed_pct);
    sumEl.innerHTML = esc(`${visible.length} series · ${mx} ${mx === 1 ? "sample" : "samples"} · ${pr.label} ${df >= 0 ? "+" : ""}${df.toFixed(1)}% vs guide`);
  }
  function renderLegacyFallbackSvg(host, visible, t) {
    const w = 640, h = 216, padL = 50, padR = 16, padT = 14, padB = 36, pw = w - padL - padR, ph = h - padT - padB;
    const px = (el) => (padL + (clampPct(el) / 100) * pw).toFixed(1), py = (rem) => (padT + ((100 - clampPct(rem)) / 100) * ph).toFixed(1);
    const grid = [0, 25, 50, 75, 100].map((tk) => `<line x1="${px(tk)}" y1="${padT}" x2="${px(tk)}" y2="${padT + ph}" stroke="${t.grid}" stroke-dasharray="3 3" /><line x1="${padL}" y1="${py(tk)}" x2="${padL + pw}" y2="${py(tk)}" stroke="${t.grid}" stroke-dasharray="3 3" />`).join("");
    const curves = visible.map((sr) => {
      const poly = sr.points.length >= 2 ? `<polyline points="${sr.points.map((p) => `${px(p.elapsed_pct)},${py(p.remaining_pct)}`).join(" ")}" fill="none" stroke="${sr.color}" stroke-width="2.2" />` : "";
      const last = sr.points[sr.points.length - 1], tail = last && last.elapsed_pct < 100 ? `<line x1="${px(last.elapsed_pct)}" y1="${py(last.remaining_pct)}" x2="${px(100)}" y2="${py(0)}" stroke="${sr.color}" stroke-width="1.5" stroke-dasharray="5 4" />` : "";
      return `${tail}${poly}${sr.points.map((p) => `<circle cx="${px(p.elapsed_pct)}" cy="${py(p.remaining_pct)}" r="3.5" fill="${sr.color}" stroke="${t.surface}" />`).join("")}`;
    }).join("");
    host.innerHTML = `<svg viewBox="0 0 ${w} ${h}" role="img" aria-label="Dual-pool quota convergence burndown chart">${grid}<line x1="${px(0)}" y1="${py(100)}" x2="${px(100)}" y2="${py(0)}" stroke="${t.guide}" stroke-dasharray="4 4" />${curves}</svg>`;
  }
  function clearResizeWatchers() { if (typeof resizeCleanup === "function") resizeCleanup(); if (typeof pendingCleanup === "function") pendingCleanup(); resizeCleanup = pendingCleanup = null; }
  function disposeChartOnly() { clearResizeWatchers(); if (chartInstance && !chartInstance.isDisposed?.()) chartInstance.dispose?.(); chartInstance = lastNarrow = null; }
  function dispose() { disposeChartOnly(); lastBundle = null; activeWin = "all"; if (V9.state) V9.state.burndownWindow = "all"; V9.LiveQuota?.dispose?.(); }
  function syncLegacyButtons(card, doc, win) {
    const btns = card?.querySelectorAll ? Array.from(card.querySelectorAll("[data-v9-bdwin]")) : (doc?.querySelectorAll ? Array.from(doc.querySelectorAll("[data-v9-bdwin]")) : []);
    btns.forEach((b) => { if (!b) return; if (!boundButtons.has(b) && b.addEventListener) { boundButtons.add(b); b.addEventListener("click", () => setWindowFilter(b.getAttribute?.("data-v9-bdwin") || "all")); } const on = normalizeWindowFilter(b.getAttribute?.("data-v9-bdwin") || "all") === win; b.setAttribute?.("aria-pressed", on ? "true" : "false"); b.classList?.toggle?.("is-active", on); });
  }
  function renderBurndown(bundle) {
    const doc = getDoc(), lqCard = doc?.getElementById?.("v9LiveQuotaCard");
    if (lqCard && V9.LiveQuota?.render) { lastBundle = bundle || null; V9.LiveQuota.render(bundle); return; }
    const card = doc?.getElementById?.("v9BurndownCard"), host = doc?.getElementById?.("v9BurndownChart");
    if (!card || !host) return;
    if (V9.state?.burndownWindow) activeWin = normalizeWindowFilter(V9.state.burndownWindow);
    syncLegacyButtons(card, doc, activeWin);
    if (!bundle || typeof bundle !== "object") { disposeChartOnly(); lastBundle = null; host.innerHTML = '<div class="v9-warmup-box">Waiting for quota telemetry</div>'; renderLegacyLegendMeta(doc, []); return; }
    lastBundle = bundle;
    const t = readThemeTokens(doc), visible = collectVisibleSeries(extractBurndownWindows(bundle), activeWin, t.theme);
    renderLegacyLegendMeta(doc, visible);
    if (!visible.length) { disposeChartOnly(); host.innerHTML = '<div class="v9-warmup-box">No active quota windows</div>'; return; }
    const ec = winRef.echarts || gRef.echarts;
    if (!ec?.init) { disposeChartOnly(); renderLegacyFallbackSvg(host, visible, t); return; }
    if (!chartInstance || chartInstance.isDisposed?.()) { disposeChartOnly(); chartInstance = ec.init(host, null, { renderer: "svg" }); }
    lastNarrow = Math.round(host.clientWidth || 640) < 460;
    const ax = { type: "value", min: 0, max: 100, interval: 25, axisLabel: { color: t.muted, formatter: (v) => `${v}%` }, splitLine: { lineStyle: { color: t.grid, type: "dashed" } } };
    chartInstance.setOption({ animation: false, backgroundColor: "transparent", legend: { show: false }, grid: { left: 48, right: 16, top: 14, bottom: 36, containLabel: false }, xAxis: ax, yAxis: ax, series: visible.map((sr) => ({ id: sr.id, name: sr.label, type: "line", lineStyle: { color: sr.color, width: 2 }, data: sr.points.map((p) => [p.elapsed_pct, p.remaining_pct]) })) }, true);
  }
  function setWindowFilter(win) {
    activeWin = normalizeWindowFilter(win); if (V9.state) V9.state.burndownWindow = activeWin;
    const doc = getDoc(), tb = lastBundle || V9.state?.bundle || null;
    if (doc?.getElementById) syncLegacyButtons(doc.getElementById("v9BurndownCard"), doc, activeWin);
    if (tb) renderBurndown(tb);
  }
  const api = {
    renderBurndown, setWindowFilter, dispose, extractBurndownWindows, collectVisibleSeries, splitProjPointsAt20,
    readThemeTokens, THEMES, POOL_HUE_ORDER, clampPct, numOrNull, normalizePoolFilter, computeApiPacerModel, computeIdePacerModel,
    sanitizeCurvePairs, projectCurveTail, resolvePacerBucket, buildPacerChartOption, computeWindowProjection, renderPacerFallbackSvg,
  };
  V9.Burndown = api;
  winRef.V9.Burndown = api;
})();
