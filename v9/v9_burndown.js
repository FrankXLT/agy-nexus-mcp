/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 -- 5-Hour & 7-Day Quota Pacer Option Builder + Legacy Burndown */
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
  const sfs = (px) => (V9.UiShared?.scaleFontPx ? V9.UiShared.scaleFontPx(px, 11) : Math.max(11, Math.round(px)));
  const normalizeSeriesLabel = (raw) => {
    const txt = String(raw ?? "").trim();
    if (!txt) return "";
    const normFn = V9.UiShared?.normalizeModelLabel || winRef.AgyV9?.UiShared?.normalizeModelLabel;
    return typeof normFn === "function" ? normFn(txt) : txt;
  };
  const getPM = () => winRef.AgyV9?.PacerMath || winRef.V9?.PacerMath || V9.PacerMath || null;
  const pmCall = (fnName, fallback) => (...args) => {
    const pm = getPM();
    if (pm && typeof pm[fnName] === "function") return pm[fnName](...args);
    return typeof fallback === "function" ? fallback(...args) : undefined;
  };
  const clampPct = pmCall("clampPct", (v) => (Number.isFinite(Number(v)) ? Math.round(Math.max(0, Math.min(100, Number(v))) * 100) / 100 : 0));
  const fmtPct = (v) => clampPct(v).toFixed(1);
  const normPool = pmCall("normPool", (p, id, lbl) => (/claude|partner|anthropic|gpt|openai/i.test(`${p || ""} ${id || ""} ${lbl || ""}`) ? "claude" : "google"));
  const numOrNull = pmCall("numOrNull", (v) => (typeof v === "number" ? (Number.isFinite(v) ? v : null) : (typeof v === "string" && v.trim() !== "" && Number.isFinite(Number(v)) ? Number(v) : null)));
  function cssVar(name, fallback) {
    if (V9.cssVar) return V9.cssVar(name, fallback);
    try { const d = getDoc(), val = d?.documentElement && typeof getComputedStyle === "function" ? getComputedStyle(d.documentElement).getPropertyValue(name).trim() : ""; if (val) return val; } catch (_e) {}
    return fallback;
  }
  const normalizeWindowFilter = pmCall("normalizeWindowFilter", (win) => { const low = String(win || "all").trim().toLowerCase(); return low === "5h" ? "5h" : (/^(7d|wk|weekly)$/.test(low) ? "7d" : "all"); });
  function detectTheme(doc) {
    const d = doc || getDoc();
    const raw = d?.documentElement?.getAttribute ? String(d.documentElement.getAttribute("data-theme") || "").trim().toLowerCase() : "";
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
      poolPartner: cssVar("--v9-pool-partner", dark ? "#FB923C" : "#C2410C"), poolApi: cssVar("--v9-pool-api", cssVar("--v9-api-1", dark ? "#FBBF24" : "#B45309")),
      sunsetMuted: cssVar("--v9-sunset-muted", cssVar("--text-muted", dark ? "#94A3B8" : "#64748B")), alertOchre: cssVar("--v9-alert-ochre", cssVar("--v9-quota-low", dark ? "#FBBF24" : "#B45309")),
      danger: cssVar("--status-danger", cssVar("--v9-alert-brick", dark ? "#F87171" : "#B91C1C")),
    };
  }
  const normalizePoolFilter = pmCall("normalizePoolFilter", (pf) => {
    if (!pf || pf === "all") return { google: true, partner: true, api: true };
    if (typeof pf === "string") {
      const k = pf.trim().toLowerCase();
      return k === "google" ? { google: true, partner: false, api: false } : (k === "partner" || k === "claude" ? { google: false, partner: true, api: false } : (k === "api" ? { google: false, partner: false, api: true } : { google: true, partner: true, api: true }));
    }
    return typeof pf === "object" ? { google: Boolean(pf.google), partner: Boolean(pf.partner ?? pf.claude), api: Boolean(pf.api) } : { google: true, partner: true, api: true };
  });
  const resolveBucketElapsedPct = pmCall("resolveBucketElapsedPct", () => 0);
  const sanitizeCurvePairs = pmCall("sanitizeCurvePairs", () => []);
  const resolvePacerBucket = pmCall("resolvePacerBucket", () => null);
  const projectCurveTail = pmCall("projectCurveTail", () => ({ projPts: [], expPct: null, exhaustX: null, exhaustHours: null }));
  const buildAvgCurvePts = pmCall("buildAvgCurvePts", () => []);
  const computeApiPacerModel = pmCall("computeApiPacerModel", () => ({
    poolKey: "api", label: "Gemini API", state: "UNCONFIGURED", activePts: [], avgPts: [], projPts: [],
    curRem: null, actPct: null, expPct: null, exhaustX: null, exhaustHours: null, earlyRefill: false, hasData: false,
    elapsedPct: 0, limitUsd: 0, spentUsd: 0, headroomUsd: 0, resetTime: null, clockMode: "rolling_fallback",
  }));
  const computeIdePacerModel = pmCall("computeIdePacerModel", (_w, poolKey) => ({
    poolKey, label: poolKey === "google" ? "Google Pool" : "Partner Pool", state: "EMPTY", isStandby: false,
    activePts: [], avgPts: [], projPts: [], curRem: null, actPct: null, expPct: null, exhaustX: null, exhaustHours: null,
    earlyRefill: false, hasData: false, elapsedPct: 0, resetTime: null, sampleCount: 0,
  }));
  const formatExhaustDuration = pmCall("formatExhaustDuration", () => "");
  const fmtMetricValue = pmCall("fmtMetricValue", (_v, m) => (m === "cost" ? "$0.00" : (m === "tokens" ? "0 tok" : "0 steps")));
  const computeWindowProjection = pmCall("computeWindowProjection", (winKey, _p, _b, metric) => {
    const normWin = normalizeWindowFilter(winKey) === "7d" ? "7d" : "5h";
    const mKey = metric === "cost" ? "cost" : (metric === "tokens" ? "tokens" : "steps");
    return {
      winKey: normWin, expPct: null, exhaustHours: null, exhaustInLabel: "", metric: mKey,
      metricLabel: mKey === "cost" ? "$ Cost" : (mKey === "tokens" ? "Tokens" : "Steps"),
      metricValueFmt: mKey === "cost" ? "$0.00" : (mKey === "tokens" ? "0 tok" : "0 steps"),
      currentMetricValue: 0, projectedMetricValue: 0,
      states: { google: "EMPTY", partner: "EMPTY", api: "UNCONFIGURED", earlyRefill: false, hasActiveData: false },
      pools: { google: {}, partner: {}, api: {} },
    };
  });
  const splitProjPointsAt20 = pmCall("splitProjPointsAt20", () => ({ abovePts: [], belowPts: [] }));

  const PACER_Y_TICKS = [0, 25, 50, 75, 100];
  function buildPacerAxis(isX, winKey, t, narrow) {
    const name = isX ? (winKey === "7d" ? "Elapsed (0d .. 7d)" : "Elapsed (0h .. 5h)") : "Remaining %";
    return {
      type: "value", min: isX ? 0 : -4, max: isX ? 100 : 104, interval: isX ? (narrow ? 50 : (winKey === "7d" ? 25 : 20)) : 25,
      name, nameLocation: "middle", nameGap: isX ? (narrow ? 20 : 21) : (narrow ? 39 : 41), nameTextStyle: { color: t.muted, fontSize: sfs(11), fontFamily: t.fontMono },
      axisLine: isX ? { onZero: false, lineStyle: { color: t.spine } } : { show: false }, axisTick: isX ? { show: false } : { show: false, customValues: PACER_Y_TICKS },
      axisLabel: {
        color: t.muted, fontSize: sfs(narrow ? 10 : 10.5), fontFamily: t.fontMono, margin: 8,
        ...(isX ? { alignMinLabel: "left", alignMaxLabel: "right" } : { customValues: PACER_Y_TICKS }),
        formatter: (v) => (!isX ? (PACER_Y_TICKS.includes(v) ? `${v}%` : "") : (winKey === "7d" ? (v === 0 ? "0d" : (v === 100 ? "7d" : `${((v * 7) / 100).toFixed(1)}d`)) : `${Math.round((v * 5) / 10) / 10}h`)),
      },
      splitLine: isX ? { lineStyle: { color: t.grid, type: "dashed" } } : { show: false },
    };
  }

  function pushPacerPoolSeries(series, mod, color, t, winKey, flatRank) {
    if (!mod) return;
    const lbl = normalizeSeriesLabel(mod.label || (mod.poolKey === "google" ? "Google Pool" : (mod.poolKey === "api" ? "Gemini API" : "Partner Pool")));
    const isSb = Boolean(mod.isStandby || mod.state === "STANDBY"), rank = Number.isInteger(flatRank) ? flatRank : -1;
    const sbTag = "Standby \u00b7 100%";
    const mapPts = (pts, kind) => pts.map(([x, y]) => ({ value: [x, y], meta: { label: lbl, kind, isStandby: isSb && kind === sbTag, x, y } }));
    const halo = t.cardBg || t.surface, danger = t.danger || (t.dark ? "#F87171" : "#B91C1C");
    if (Array.isArray(mod.avgPts) && mod.avgPts.length >= 2) series.push({ id: `${mod.poolKey}_${winKey}_avg`, name: `${lbl} Active Avg`, type: "line", smooth: false, symbol: "none", lineStyle: { color, width: 1.5, type: "dotted", opacity: mod.poolKey === "api" ? 0.72 : 0.56 }, z: 1, data: mapPts(mod.avgPts, "Active-Period Avg") });
    if (Array.isArray(mod.projPts) && mod.projPts.length >= 2) {
      const { abovePts, belowPts } = splitProjPointsAt20(mod.projPts);
      if (abovePts.length >= 2) series.push({ id: `${mod.poolKey}_${winKey}_proj`, name: `${lbl} Expected`, type: "line", smooth: false, showSymbol: false, symbol: "none", lineStyle: { color, width: 1.7, type: "dashed", opacity: 0.94 }, z: 2, data: mapPts(abovePts, "Expected at Reset") });
      if (belowPts.length >= 2) series.push({
        id: `${mod.poolKey}_${winKey}_proj_danger`, name: `${lbl} Expected`, type: "line", smooth: false, showSymbol: mod.exhaustX !== null, symbol: "circle",
        symbolSize: (_, p) => (p.dataIndex === belowPts.length - 1 && mod.exhaustX !== null ? 5.5 : 0),
        itemStyle: { color: danger, borderColor: halo, borderWidth: 1.2 }, lineStyle: { color: danger, width: 1.7, type: "dashed", opacity: 0.92 }, z: 2, data: mapPts(belowPts, "Expected at Reset"),
      });
    }
    if (Array.isArray(mod.activePts) && mod.activePts.length >= 1) {
      const ls = rank === 0 ? { color, width: 2.3, type: "solid", opacity: 0.92 }
        : (rank === 1 ? { color, width: 2.3, type: [7, 5], opacity: 1 }
          : (rank >= 2 ? { color, width: 2.3, type: [4, 4], dashOffset: 3, opacity: 1 }
            : { color, width: isSb ? 2.0 : 2.4, type: "solid", opacity: isSb ? 0.88 : 1 }));
      const zVal = rank === 0 ? 2 : (rank === 1 ? 4 : (rank >= 2 ? 5 : (isSb ? 2 : 3)));
      series.push({
        id: `${mod.poolKey}_${winKey}_actual`, name: isSb ? `${lbl} \u00b7 ${sbTag}` : `${lbl} Actual`, type: "line", showSymbol: true, showAllSymbol: true, symbol: "circle",
        symbolSize: (_, p) => (p.dataIndex === mod.activePts.length - 1 ? (isSb ? 5.5 : 7) : 0), itemStyle: { color, borderColor: halo, borderWidth: 1.5, opacity: rank === 0 ? 0.92 : (rank >= 1 ? 1 : (isSb ? 0.9 : 1)) },
        lineStyle: ls, smooth: false,
        emphasis: { focus: "series", scale: 1.3 }, z: zVal, data: mapPts(mod.activePts, isSb ? sbTag : "Actual"),
      });
    }
  }

  function resolvePacerCenterNotice(winKey, pacerDoc, bundle, stateOpts) {
    const opts = stateOpts && typeof stateOpts === "object" ? stateOpts : {}, filter = normalizePoolFilter(opts.poolFilter);
    if (!(filter.google || filter.partner)) return null;
    const lq = bundle?.quota_and_pools?.live_quota || {}, isDemo = Boolean(V9.state?.demoMode || bundle?.demo_mode), hasLq = Boolean(lq.state || typeof lq.ls_alive === "boolean");
    if (!isDemo && hasLq && (String(lq.state || "").toUpperCase() === "IDE_OFFLINE" || lq.ls_alive === false) && !lq.is_fresh) return { kind: "offline", text: "IDE offline \u2014 open Antigravity IDE to refresh live quota" };
    const proj = opts.proj || computeWindowProjection(normalizeWindowFilter(winKey) === "7d" ? "7d" : "5h", pacerDoc, bundle, opts.metric || V9.state?.metric || "steps", filter);
    const isSb100 = (m) => Boolean(m && (m.isStandby || m.state === "STANDBY") && (m.curRem == null || m.curRem >= 99.95));
    return isSb100(proj?.pools?.google) && isSb100(proj?.pools?.partner) ? { kind: "standby", text: "All IDE pools at 100% standby \u2014 run an IDE prompt to start window" } : null;
  }
  function buildPacerChartOption(winKey, pacerDoc, bundle, stateOpts) {
    const opts = stateOpts && typeof stateOpts === "object" ? stateOpts : {};
    const normWin = normalizeWindowFilter(winKey) === "7d" ? "7d" : "5h", t = readThemeTokens(opts.themeDoc || getDoc());
    const narrow = Number(opts.widthPx || 440) < 420, filter = normalizePoolFilter(opts.poolFilter);
    const proj = computeWindowProjection(normWin, pacerDoc, bundle, opts.metric || V9.state?.metric || "steps", filter), series = [];
    const visible = [filter.google ? [proj.pools.google, t.poolGemini] : null, filter.partner ? [proj.pools.partner, t.poolPartner] : null, filter.api ? [proj.pools.api, t.poolApi] : null].filter(Boolean);
    const flat100 = visible.map(([m]) => m).filter((m) => Boolean(m && m.activePts?.length >= 2 && m.activePts.every(([, y]) => y >= 99.95)));
    visible.forEach(([m, col]) => pushPacerPoolSeries(series, m, col, t, normWin, flat100.length >= 2 ? flat100.indexOf(m) : -1));
    if (series.length) series[0].markLine = { silent: true, symbol: "none", animation: false, z: 0, tooltip: { show: false }, label: { show: false }, lineStyle: { color: t.grid, type: "dashed", width: 1 }, data: PACER_Y_TICKS.map((yAxis) => ({ yAxis })) };
    return {
      animation: false, backgroundColor: "transparent", legend: { show: false },
      tooltip: {
        trigger: "item", confine: true, backgroundColor: t.elev, borderColor: t.spine, borderWidth: 1,
        extraCssText: "font-variant-numeric:tabular-nums;", textStyle: { color: t.text, fontSize: sfs(12), fontFamily: t.fontMono },
        formatter: (p) => {
          const m = p?.data?.meta; if (!m) return "";
          const lbl = normalizeSeriesLabel(m.label);
          if (m.isStandby) return `<strong>${esc(lbl)}</strong> \u00b7 Standby \u00b7 100%`;
          const sp = normWin === "7d" ? `${((m.x * 7) / 100).toFixed(1)}d` : `${((m.x * 5) / 100).toFixed(1)}h`;
          return `<strong>${esc(lbl)}</strong> \u00b7 ${esc(m.kind)}<br>Remaining: <strong>${fmtPct(m.y)}%</strong><br>Elapsed: ${esc(sp)} (${fmtPct(m.x)}%)`;
        },
      },
      grid: { left: narrow ? 54 : 56, right: 16, top: 12, bottom: narrow ? 34 : 36, containLabel: false },
      xAxis: buildPacerAxis(true, normWin, t, narrow), yAxis: buildPacerAxis(false, normWin, t, narrow), series,
    };
  }
  const buildPacerSvgPath = (xy) => `M${xy.map(([x, y]) => `${x.toFixed(1)},${y.toFixed(1)}`).join(" L")}`;
  function renderPacerFallbackSvg(host, winKey, opt, tokens, hasNotice) {
    if (!host) return;
    const t = tokens || readThemeTokens(getDoc()), normWin = normalizeWindowFilter(winKey) === "7d" ? "7d" : "5h";
    const w = 480, h = 208, padL = 54, padR = 16, padT = 14, padB = 36, pw = w - padL - padR, ph = h - padT - padB;
    const pxN = (x) => padL + (clampPct(x) / 100) * pw, pyN = (y) => padT + ((104 - (Number.isFinite(Number(y)) ? Math.max(-4, Math.min(104, Number(y))) : 0)) / 108) * ph;
    const px = (x) => pxN(x).toFixed(1), py = (y) => pyN(y).toFixed(1);
    const xTicks = normWin === "7d" ? [0, 25, 50, 75, 100] : [0, 20, 40, 60, 80, 100];
    const xGrid = xTicks.map((tk) => `<line x1="${px(tk)}" y1="${padT}" x2="${px(tk)}" y2="${padT + ph}" stroke="${esc(t.grid)}" stroke-dasharray="3 3" /><text x="${px(tk)}" y="${padT + ph + 16}" text-anchor="${tk === 0 ? "start" : (tk === 100 ? "end" : "middle")}" fill="${esc(t.muted)}" font-size="${sfs(10)}" font-family="${esc(t.fontMono)}">${normWin === "7d" ? (tk === 0 ? "0d" : (tk === 100 ? "7d" : `${((tk * 7) / 100).toFixed(1)}d`)) : `${Math.round((tk * 5) / 100)}h`}</text>`).join("");
    const yGrid = PACER_Y_TICKS.map((tk) => `<line x1="${padL}" y1="${py(tk)}" x2="${padL + pw}" y2="${py(tk)}" stroke="${esc(t.grid)}" stroke-dasharray="3 3" /><text x="${padL - 8}" y="${Number(py(tk)) + 3}" text-anchor="end" fill="${esc(t.muted)}" font-size="${sfs(10)}" font-family="${esc(t.fontMono)}">${tk}%</text>`).join("");
    const ordered = (opt?.series || []).slice().sort((a, b) => (a.z ?? 0) - (b.z ?? 0));
    const sHtml = ordered.map((sr) => {
      const col = esc(sr.lineStyle?.color || t.poolGemini), lt = sr.lineStyle?.type || "solid", op = sr.lineStyle?.opacity ?? 1;
      const dashArr = lt === "dotted" ? "2 3" : (Array.isArray(lt) ? lt.join(" ") : (lt === "dashed" ? "5 4" : ""));
      const dashOff = numOrNull(sr.lineStyle?.dashOffset);
      const dash = `${dashArr ? ` stroke-dasharray="${esc(dashArr)}"` : ""}${dashOff !== null ? ` stroke-dashoffset="${dashOff}"` : ""}`;
      const pts = (sr.data || []).map((d) => (Array.isArray(d) ? d : d?.value)).filter((v) => Array.isArray(v) && v.length >= 2);
      const dAttr = pts.length >= 2 ? buildPacerSvgPath(pts.map(([x, y]) => [pxN(x), pyN(y)])) : "";
      const pathEl = dAttr ? `<path d="${dAttr}" fill="none" stroke="${col}" stroke-width="${sr.lineStyle?.width || 2}" stroke-opacity="${op}"${dash} stroke-linecap="round" stroke-linejoin="round" />` : "";
      const dotPt = (lt === "solid" || sr.showSymbol) && pts.length ? pts[pts.length - 1] : null;
      const dotCol = esc(sr.itemStyle?.color || col), dotR = lt === "solid" ? "3.5" : "2.8", dotBw = lt === "solid" ? "1.5" : "1.2";
      const dotEl = dotPt ? `<circle cx="${px(dotPt[0])}" cy="${py(dotPt[1])}" r="${dotR}" fill="${dotCol}" stroke="var(--bg-card, ${esc(t.surface)})" stroke-width="${dotBw}" />` : "";
      return `${pathEl}${dotEl}`;
    }).join("");
    const emptyMsg = !ordered.length && !hasNotice ? `<text x="${padL + pw / 2}" y="${padT + ph / 2}" text-anchor="middle" fill="${esc(t.sunsetMuted)}" font-size="${sfs(11)}" font-family="${esc(t.fontMono)}">No active cycle samples</text>` : "";
    host.innerHTML = `<svg class="v9-pacer-svg" style="font-variant-numeric:tabular-nums;" viewBox="0 0 ${w} ${h}" role="img" aria-label="${normWin === "7d" ? "7-Day Pacer" : "5-Hour Pacer"} chart">${xGrid}${yGrid}<line x1="${padL}" y1="${padT}" x2="${padL}" y2="${padT + ph}" stroke="${esc(t.spine)}" /><line x1="${padL}" y1="${padT + ph}" x2="${padL + pw}" y2="${padT + ph}" stroke="${esc(t.spine)}" />${sHtml}${emptyMsg}</svg>`;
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
      id: String(raw.id || `${pool}_${win}`), label: normalizeSeriesLabel(raw.label || `${poolLabel} ${win}`), pool, poolLabel, window: win, hue_key: String(raw.hue_key || POOL_HUE_ORDER[pool][0]),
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
    if (!doc || typeof doc.getElementById !== "function") return;
    const legEl = doc.getElementById("v9BurndownLegend"), sumEl = doc.getElementById("v9BurndownSummary") || doc.getElementById("v9BurndownMeta");
    if (legEl) legEl.innerHTML = visible.length ? visible.map((sr) => {
      const lbl = normalizeSeriesLabel(sr.label);
      const d = sr.previous_remaining_pct !== null ? sr.remaining_pct - sr.previous_remaining_pct : null, dTxt = d === null ? "--" : (Math.abs(d) < 0.05 ? "0.0%" : `${d > 0 ? "+" : ""}${d.toFixed(1)}%`);
      return `<span class="v9-bd-leg-item" style="font-variant-numeric:tabular-nums;" data-series-id="${esc(sr.id)}" data-pool="${esc(sr.pool)}"><span class="v9-bd-swatch is-line" style="--v9-bd-color:${esc(sr.color)}"></span><span>${esc(lbl)}</span><strong>${fmtPct(sr.remaining_pct)}%</strong><span class="va-pill v9-bd-delta" data-variant="tag">${esc(dTxt)}</span></span>`;
    }).join("") + '<span class="v9-bd-leg-item"><span class="v9-bd-swatch is-dashed"></span><span>Ideal uniform guide</span></span>' : "";
    if (!sumEl) return;
    if (!visible.length) { sumEl.innerHTML = "0 samples \u00b7 waiting for telemetry"; return; }
    const mx = visible.reduce((m, s) => Math.max(m, s.sample_count || 0), 0), pr = visible.find((s) => s.elapsed_pct > 0 || s.remaining_pct < 99.95) || visible[0], df = pr.remaining_pct - clampPct(100 - pr.elapsed_pct);
    const prLbl = normalizeSeriesLabel(pr.label);
    sumEl.innerHTML = esc(`${visible.length} series \u00b7 ${mx} ${mx === 1 ? "sample" : "samples"} \u00b7 ${prLbl} ${df >= 0 ? "+" : ""}${df.toFixed(1)}% vs guide`);
  }
  function renderLegacyFallbackSvg(host, visible, t) {
    if (!host) return;
    const w = 640, h = 216, padL = 50, padR = 16, padT = 14, padB = 36, pw = w - padL - padR, ph = h - padT - padB;
    const px = (el) => (padL + (clampPct(el) / 100) * pw).toFixed(1), py = (rem) => (padT + ((100 - clampPct(rem)) / 100) * ph).toFixed(1);
    const grid = [0, 25, 50, 75, 100].map((tk) => `<line x1="${px(tk)}" y1="${padT}" x2="${px(tk)}" y2="${padT + ph}" stroke="${t.grid}" stroke-dasharray="3 3" /><line x1="${padL}" y1="${py(tk)}" x2="${padL + pw}" y2="${py(tk)}" stroke="${t.grid}" stroke-dasharray="3 3" />`).join("");
    const curves = visible.map((sr) => {
      const poly = sr.points.length >= 2 ? `<polyline points="${sr.points.map((p) => `${px(p.elapsed_pct)},${py(p.remaining_pct)}`).join(" ")}" fill="none" stroke="${sr.color}" stroke-width="2.2" />` : "";
      const last = sr.points[sr.points.length - 1], tail = last && last.elapsed_pct < 100 ? `<line x1="${px(last.elapsed_pct)}" y1="${py(last.remaining_pct)}" x2="${px(100)}" y2="${py(0)}" stroke="${sr.color}" stroke-width="1.5" stroke-dasharray="5 4" />` : "";
      return `${tail}${poly}${sr.points.map((p) => `<circle cx="${px(p.elapsed_pct)}" cy="${py(p.remaining_pct)}" r="3.5" fill="${sr.color}" stroke="${t.surface}" />`).join("")}`;
    }).join("");
    host.innerHTML = `<svg style="font-variant-numeric:tabular-nums;" viewBox="0 0 ${w} ${h}" role="img" aria-label="Dual-pool quota convergence burndown chart">${grid}<line x1="${px(0)}" y1="${py(100)}" x2="${px(100)}" y2="${py(0)}" stroke="${t.guide}" stroke-dasharray="4 4" />${curves}</svg>`;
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
    if (!chartInstance) { renderLegacyFallbackSvg(host, visible, t); return; }
    lastNarrow = Math.round(host.clientWidth || 640) < 460;
    const ax = { type: "value", min: 0, max: 100, interval: 25, axisLabel: { color: t.muted, formatter: (v) => `${v}%` }, splitLine: { lineStyle: { color: t.grid, type: "dashed" } } };
    chartInstance.setOption({ animation: false, backgroundColor: "transparent", legend: { show: false }, tooltip: { extraCssText: "font-variant-numeric:tabular-nums;" }, grid: { left: 48, right: 16, top: 14, bottom: 36, containLabel: false }, xAxis: ax, yAxis: ax, series: visible.map((sr) => ({ id: sr.id, name: normalizeSeriesLabel(sr.label), type: "line", smooth: false, lineStyle: { color: sr.color, width: 2 }, data: sr.points.map((p) => [p.elapsed_pct, p.remaining_pct]) })) }, true);
  }
  function setWindowFilter(win) {
    activeWin = normalizeWindowFilter(win); if (V9.state) V9.state.burndownWindow = activeWin;
    const doc = getDoc(), tb = lastBundle || V9.state?.bundle || null;
    if (doc?.getElementById) syncLegacyButtons(doc.getElementById("v9BurndownCard"), doc, activeWin);
    if (tb) renderBurndown(tb);
  }
  const parseObsMs = (raw) => { if (raw == null || raw === "") return 0; const ms = Date.parse(String(raw)); return Number.isFinite(ms) ? ms : 0; };
  const cloneJson = (v) => (v && typeof v === "object" ? JSON.parse(JSON.stringify(v)) : null);
  const PACER_BKT_META = [["google_5h", "google", "bucket_5h"], ["google_weekly", "google", "bucket_weekly"], ["claude_5h", "claude", "bucket_5h"], ["claude_weekly", "claude", "bucket_weekly"]];

  function extractQuotaObsMs(src) {
    if (!src || typeof src !== "object") return 0;
    if (Number.isFinite(Number(src.obsMs)) && Number(src.obsMs) > 0) return Number(src.obsMs);
    const qp = src.quota_and_pools && typeof src.quota_and_pools === "object" ? src.quota_and_pools : null;
    if (qp) {
      const capMs = parseObsMs(qp.live_quota?.captured_at);
      const genMs = Math.max(parseObsMs(qp.pacer_summary?.generated_at), (Number(qp.pacer_summary?.generated_epoch || 0) * 1000) || 0);
      return Math.max(capMs, genMs) || parseObsMs(src.generated_at);
    }
    return Math.max(parseObsMs(src.live_quota?.captured_at), (Number(src.generated_epoch || 0) * 1000) || 0, parseObsMs(src.generated_at));
  }

  function buildSnapFromBundle(bundle, obsMs) {
    const qp = bundle.quota_and_pools || {};
    return {
      obsMs, pools: cloneJson(qp.pools), live_quota: cloneJson(qp.live_quota), burndown: cloneJson(qp.burndown),
      pacer_buckets: cloneJson(qp.pacer_summary?.buckets), pacer_gen_at: String(qp.pacer_summary?.generated_at || bundle.generated_at || ""),
      api: cloneJson(qp.pacer_summary?.api || bundle.gemini_api_budget?.windows), api_budget: cloneJson(bundle.gemini_api_budget),
    };
  }

  function applySnapFieldsToBundle(bundle, snap) {
    const qp = bundle.quota_and_pools && typeof bundle.quota_and_pools === "object" ? { ...bundle.quota_and_pools } : {};
    if (snap.pools) qp.pools = cloneJson(snap.pools);
    if (snap.live_quota) qp.live_quota = cloneJson(snap.live_quota);
    if (snap.burndown) qp.burndown = cloneJson(snap.burndown);
    const stripKeys = (obj, keys) => {
      const c = cloneJson(obj);
      if (!c || typeof c !== "object") return c;
      keys.forEach((k) => { delete c[k]; });
      return c;
    };
    const bktPeriodKeys = ["period_avg_pace_pct_per_day", "period_sample_count", "cumulative_used_pct", "period_cumulative_used_pct", "active_cycle_count", "bridged_cycles_count", "closed_cycle_count", "closed_cycles"];
    const apiPeriodKeys = ["period_avg_pace_pct_per_day", "trailing_pace_pct_per_day", "trailing_window_hours", "active_windows_count"];
    if (qp.pacer_summary && typeof qp.pacer_summary === "object") {
      const nextPs = { ...qp.pacer_summary };
      if (snap.pacer_gen_at) nextPs.generated_at = snap.pacer_gen_at;
      if (snap.pacer_buckets && nextPs.buckets && typeof nextPs.buckets === "object") {
        const nb = {};
        Object.keys(nextPs.buckets).forEach((bid) => {
          const ob = nextPs.buckets[bid] || {}, sb = snap.pacer_buckets[bid];
          nb[bid] = sb ? { ...ob, ...stripKeys(sb, bktPeriodKeys), period_avg_pace_pct_per_day: ob.period_avg_pace_pct_per_day ?? null, period_sample_count: ob.period_sample_count ?? 0, cumulative_used_pct: ob.cumulative_used_pct ?? null, period_cumulative_used_pct: ob.period_cumulative_used_pct ?? null, active_cycle_count: ob.active_cycle_count ?? 0, bridged_cycles_count: ob.bridged_cycles_count ?? 0, closed_cycle_count: ob.closed_cycle_count ?? 0, closed_cycles: Array.isArray(ob.closed_cycles) ? ob.closed_cycles : [] } : ob;
        });
        Object.keys(snap.pacer_buckets).forEach((bid) => { if (!(bid in nb)) nb[bid] = stripKeys(snap.pacer_buckets[bid], bktPeriodKeys); });
        nextPs.buckets = nb;
      } else if (snap.pacer_buckets) {
        const nb = {};
        Object.keys(snap.pacer_buckets).forEach((bid) => { nb[bid] = stripKeys(snap.pacer_buckets[bid], bktPeriodKeys); });
        nextPs.buckets = nb;
      }
      if (snap.api && nextPs.api && typeof nextPs.api === "object") {
        const na = {};
        ["5h", "7d"].forEach((wk) => {
          const oa = nextPs.api[wk], sa = snap.api[wk];
          if (oa && sa) na[wk] = { ...oa, ...stripKeys(sa, apiPeriodKeys), period_avg_pace_pct_per_day: oa.period_avg_pace_pct_per_day ?? null, active_windows_count: oa.active_windows_count ?? 0 };
          else if (sa || oa) na[wk] = oa ? cloneJson(oa) : stripKeys(sa, apiPeriodKeys);
        });
        nextPs.api = na;
      }
      qp.pacer_summary = nextPs;
    }
    const out = { ...bundle, quota_and_pools: qp };
    const origAb = out.gemini_api_budget;
    if (snap.api_budget && typeof snap.api_budget === "object") {
      const nextAb = cloneJson(snap.api_budget);
      if (nextAb && nextAb.windows && origAb?.windows) {
        ["5h", "7d"].forEach((wk) => {
          const ow = origAb.windows[wk], sw = nextAb.windows[wk];
          if (ow && sw) nextAb.windows[wk] = { ...ow, ...stripKeys(sw, apiPeriodKeys), period_avg_pace_pct_per_day: ow.period_avg_pace_pct_per_day ?? null, active_windows_count: ow.active_windows_count ?? 0 };
        });
      }
      out.gemini_api_budget = nextAb;
    } else if (snap.api && origAb && origAb.windows && typeof origAb.windows === "object") {
      const nw = { ...origAb.windows };
      ["5h", "7d"].forEach((wk) => { if (snap.api[wk]) nw[wk] = { ...(nw[wk] || {}), ...stripKeys(snap.api[wk], apiPeriodKeys) }; });
      out.gemini_api_budget = { ...origAb, windows: nw };
    }
    return out;
  }

  function syncLiveQuotaOnBundle(bundle, stateArg) {
    const st = stateArg || V9.state;
    if (!bundle || typeof bundle !== "object" || st?.demoMode || bundle.demo_mode || !bundle.quota_and_pools) return bundle;
    const bndMs = extractQuotaObsMs(bundle), snap = st?.liveQuotaSnap, snapMs = Number(snap?.obsMs || 0);
    if (snap && snapMs > bndMs) return applySnapFieldsToBundle(bundle, snap);
    if (st && bndMs > 0 && bndMs >= snapMs) st.liveQuotaSnap = buildSnapFromBundle(bundle, bndMs);
    return bundle;
  }

  function applyPacerSnapshotToBundle(pacerRes, bundle, stateArg) {
    const st = stateArg || V9.state;
    if (!pacerRes || typeof pacerRes !== "object" || st?.demoMode) return null;
    const pMs = extractQuotaObsMs(pacerRes), snap = st?.liveQuotaSnap, prevMs = Number(snap?.obsMs || 0);
    if (pMs > 0 && pMs < prevMs) return bundle && pMs < extractQuotaObsMs(bundle) ? bundle : syncLiveQuotaOnBundle(bundle, st);
    const basePools = cloneJson(snap?.pools || bundle?.quota_and_pools?.pools || {}) || {};
    PACER_BKT_META.forEach(([bid, pk, bk]) => {
      const b = pacerRes.buckets?.[bid]; if (!b || typeof b !== "object") return;
      const po = basePools[pk] && typeof basePools[pk] === "object" ? basePools[pk] : (basePools[pk] = {}), prev = po[bk] && typeof po[bk] === "object" ? po[bk] : {};
      const isSb = Boolean(b.standby === true || b.cycle_state === "STANDBY"), rem = isSb ? 100 : clampPct(numOrNull(b.remaining_pct) ?? numOrNull(prev.remaining_pct) ?? 100);
      const rt = isSb ? null : (b.reset_time || null), rtMs = parseObsMs(rt);
      po[bk] = { ...prev, remaining_pct: rem, used_pct: Number((100 - rem).toFixed(2)), reset_time: rt, reset_epoch: rtMs > 0 ? rtMs / 1000 : null, has_active_reset: !isSb && Boolean(rt), standby: isSb, early_refill_detected: Boolean(b.early_refill_detected), elapsed_pct: clampPct(numOrNull(b.elapsed_pct) ?? 0), previous_remaining_pct: isSb ? null : prev.previous_remaining_pct };
    });
    const baseAb = cloneJson(snap?.api_budget || bundle?.gemini_api_budget) || null;
    if (baseAb && baseAb.windows && typeof baseAb.windows === "object" && pacerRes.api) {
      ["5h", "7d"].forEach((wk) => {
        if (!pacerRes.api[wk]) return;
        const ap = cloneJson(pacerRes.api[wk]);
        ["period_avg_pace_pct_per_day", "trailing_pace_pct_per_day", "trailing_window_hours", "active_windows_count"].forEach((k) => { if (ap) delete ap[k]; });
        baseAb.windows[wk] = { ...(baseAb.windows[wk] || {}), ...ap };
      });
    }
    const baseLq = cloneJson(snap?.live_quota || bundle?.quota_and_pools?.live_quota) || (pacerRes.live_quota ? cloneJson(pacerRes.live_quota) : null);
    if (baseLq && (pacerRes.live_quota?.captured_at || pacerRes.generated_at)) baseLq.captured_at = String(pacerRes.live_quota?.captured_at || pacerRes.generated_at);
    const nextSnap = {
      obsMs: pMs || prevMs || Date.now(), pools: Object.keys(basePools).length ? basePools : snap?.pools || null,
      live_quota: baseLq, burndown: snap?.burndown || cloneJson(bundle?.quota_and_pools?.burndown) || null,
      pacer_buckets: cloneJson(pacerRes.buckets) || snap?.pacer_buckets || null, pacer_gen_at: String(pacerRes.generated_at || snap?.pacer_gen_at || ""),
      api: cloneJson(pacerRes.api) || snap?.api || null, api_budget: baseAb,
    };
    if (st && nextSnap.obsMs >= prevMs) st.liveQuotaSnap = nextSnap;
    return bundle && typeof bundle === "object" && !bundle.demo_mode ? applySnapFieldsToBundle(bundle, nextSnap) : null;
  }

  function mergePacerPeriodView(pacerDoc, bundle) {
    if (!pacerDoc || typeof pacerDoc !== "object" || !bundle?.quota_and_pools?.pacer_summary) return pacerDoc;
    const ps = bundle.quota_and_pools.pacer_summary, out = { ...pacerDoc };
    if (ps.period && typeof ps.period === "object") out.period = ps.period;
    if (ps.buckets && pacerDoc.buckets && typeof pacerDoc.buckets === "object") {
      const nb = {};
      Object.keys(pacerDoc.buckets).forEach((bid) => {
        const db = pacerDoc.buckets[bid], sb = ps.buckets[bid];
        nb[bid] = (db && sb) ? { ...db, period_avg_pace_pct_per_day: sb.period_avg_pace_pct_per_day ?? null, period_sample_count: sb.period_sample_count ?? 0, cumulative_used_pct: sb.cumulative_used_pct ?? null, period_cumulative_used_pct: sb.period_cumulative_used_pct ?? null, active_cycle_count: sb.active_cycle_count ?? 0, bridged_cycles_count: sb.bridged_cycles_count ?? 0, closed_cycle_count: sb.closed_cycle_count ?? 0, closed_cycles: Array.isArray(sb.closed_cycles) ? sb.closed_cycles : [] } : db;
      });
      out.buckets = nb;
      if (pacerDoc.windows && typeof pacerDoc.windows === "object") {
        out.windows = {
          "5h": (Array.isArray(pacerDoc.windows["5h"]) ? pacerDoc.windows["5h"] : []).map((b) => (b?.id && nb[b.id]) || b),
          "7d": (Array.isArray(pacerDoc.windows["7d"]) ? pacerDoc.windows["7d"] : []).map((b) => (b?.id && nb[b.id]) || b),
        };
      }
    }
    if (ps.api && pacerDoc.api && typeof pacerDoc.api === "object") {
      const na = {};
      ["5h", "7d"].forEach((wk) => {
        const da = pacerDoc.api[wk], sa = ps.api[wk];
        if (da && sa) na[wk] = { ...da, period_avg_pace_pct_per_day: sa.period_avg_pace_pct_per_day ?? null, active_windows_count: sa.active_windows_count ?? 0 };
        else if (da) na[wk] = da;
      });
      out.api = na;
    }
    return out;
  }

  const syncApis = { parseObsMs, extractQuotaObsMs, syncLiveQuotaOnBundle, applyPacerSnapshotToBundle, mergePacerPeriodView };
  if (V9.PacerMath && typeof V9.PacerMath === "object") Object.assign(V9.PacerMath, syncApis);
  const api = {
    renderBurndown, setWindowFilter, dispose, extractBurndownWindows, collectVisibleSeries, splitProjPointsAt20,
    readThemeTokens, THEMES, POOL_HUE_ORDER, clampPct, numOrNull, normalizePoolFilter, computeApiPacerModel, computeIdePacerModel,
    sanitizeCurvePairs, projectCurveTail, buildAvgCurvePts, resolvePacerBucket, formatExhaustDuration, fmtMetricValue,
    buildPacerChartOption, computeWindowProjection, renderPacerFallbackSvg, resolvePacerCenterNotice,
    ...syncApis,
  };
  V9.Burndown = api;
  winRef.AgyV9.Burndown = api;
  winRef.V9.Burndown = api;
})();
