/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 — Dual-Pool Convergence Burndown Chart (5h & 7d) */
(() => {
  const winRef = typeof window !== "undefined" ? window : globalThis;
  const gRef = typeof globalThis !== "undefined" ? globalThis : winRef;
  const V9 = (winRef.AgyV9 = winRef.AgyV9 || winRef.V9 || {});
  if (!winRef.V9 || typeof winRef.V9 !== "object") winRef.V9 = V9;

  const POOL_HUE_ORDER = {
    google: ["cobalt", "amethyst", "cerulean", "viridian"],
    claude: ["vermilion", "gold", "crimson"],
  };
  // High-contrast Cool (Gemini) and Warm (Partner) palettes (>= 4.2:1 across all 4 themes)
  const THEMES = {
    white: { google: { cobalt: "#1D4ED8", amethyst: "#6D28D9", cerulean: "#0369A1", viridian: "#047857" }, claude: { vermilion: "#C2410C", gold: "#A16207", crimson: "#BE123C" } },
    paper: { google: { cobalt: "#1E40AF", amethyst: "#5B21B6", cerulean: "#0369A1", viridian: "#065F46" }, claude: { vermilion: "#C2410C", gold: "#92400E", crimson: "#9F1239" } },
    "dark-paper": { google: { cobalt: "#60A5FA", amethyst: "#C084FC", cerulean: "#38BDF8", viridian: "#34D399" }, claude: { vermilion: "#FB923C", gold: "#FBBF24", crimson: "#FB7185" } },
    dark: { google: { cobalt: "#60A5FA", amethyst: "#A78BFA", cerulean: "#38BDF8", viridian: "#2DD4BF" }, claude: { vermilion: "#FB923C", gold: "#FBBF24", crimson: "#FB7185" } },
  };
  const boundButtons = new WeakSet();
  let activeWin = "all", lastBundle = null, chartInstance = null, resizeCleanup = null, pendingCleanup = null, lastNarrow = null;

  const getDoc = () => (typeof document !== "undefined" ? document : (winRef.document || gRef.document || null));
  const esc = (s) => (V9.escHtml ? V9.escHtml(s) : String(s ?? "")
    .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;").replace(/'/g, "&#39;"));
  const clampPct = (v) => (Number.isFinite(Number(v)) ? Math.round(Math.max(0, Math.min(100, Number(v))) * 100) / 100 : 0);
  const fmtPct = (v) => clampPct(v).toFixed(1);
  const normPool = (p, id, lbl) => (/claude|partner|anthropic|gpt|openai/i.test(`${p || ""} ${id || ""} ${lbl || ""}`) ? "claude" : "google");

  function cssVar(name, fallback) {
    if (V9.cssVar) return V9.cssVar(name, fallback);
    try {
      const val = getDoc()?.documentElement && typeof getComputedStyle === "function"
        ? getComputedStyle(getDoc().documentElement).getPropertyValue(name).trim() : "";
      if (val) return val;
    } catch (_e) {}
    return fallback;
  }

  function numOrNull(v) {
    if (typeof v === "number") return Number.isFinite(v) ? v : null;
    if (typeof v === "string" && v.trim() !== "") { const n = Number(v); return Number.isFinite(n) ? n : null; }
    return null;
  }

  function normalizeWindowFilter(win) {
    const low = String(win || "all").trim().toLowerCase();
    return low === "5h" ? "5h" : (/^(7d|wk|weekly)$/.test(low) ? "7d" : "all");
  }

  function detectTheme(doc) {
    const raw = doc?.documentElement?.getAttribute ? String(doc.documentElement.getAttribute("data-theme") || "").trim().toLowerCase() : "";
    if (THEMES[raw]) return raw;
    const stTheme = V9.state && typeof V9.state.theme === "string" ? V9.state.theme.trim().toLowerCase() : "";
    return THEMES[stTheme] ? stTheme : "white";
  }

  function readThemeTokens(doc) {
    const theme = detectTheme(doc);
    const dark = theme === "dark" || theme === "dark-paper";
    return {
      theme, dark,
      text: cssVar("--text-primary", dark ? "#F1F5F9" : "#0F172A"),
      sub: cssVar("--text-secondary", dark ? "#CBD5E1" : "#334155"),
      muted: cssVar("--text-muted", dark ? "#94A3B8" : "#475569"),
      grid: cssVar("--v9-bd-grid", cssVar("--border-hairline", dark ? "#1E293B" : "#E2E8F0")),
      spine: cssVar("--border-strong", dark ? "#334155" : "#CBD5E1"),
      surface: cssVar("--bg-surface", dark ? "#0F1624" : "#FFFFFF"),
      elev: cssVar("--bg-elevated", dark ? "#172135" : "#F8FAFC"),
      guide: cssVar("--text-muted", dark ? "#94A3B8" : "#64748B"),
      fontMono: cssVar("--font-mono", "monospace"),
    };
  }

  function resolveBucketElapsedPct(bk, defaultWinSec) {
    if (!bk || typeof bk !== "object") return 0;
    const el = numOrNull(bk.elapsed_pct);
    if (el !== null) return clampPct(el);
    if (bk.has_active_reset && bk.reset_time) {
      const rtMs = Date.parse(String(bk.reset_time));
      const winSec = Math.max(1, Number(bk.window_seconds || defaultWinSec));
      if (Number.isFinite(rtMs)) return clampPct(((winSec - Math.max(0, Math.min(winSec, (rtMs - Date.now()) / 1000))) / winSec) * 100);
    }
    return 0;
  }

  function normalizePointList(rawPts, fallbackEl, fallbackRem) {
    const pts = [];
    if (Array.isArray(rawPts)) {
      rawPts.forEach((pt) => {
        if (!pt || typeof pt !== "object") return;
        const el = numOrNull(pt.elapsed_pct), rem = numOrNull(pt.remaining_pct);
        if (el === null || rem === null) return;
        const tsMs = pt.ts ? Date.parse(String(pt.ts)) : NaN;
        pts.push({ ts: pt.ts || null, tsMs: Number.isFinite(tsMs) ? tsMs : null, elapsed_pct: clampPct(el), remaining_pct: clampPct(rem) });
      });
    }
    pts.sort((a, b) => (a.elapsed_pct !== b.elapsed_pct ? a.elapsed_pct - b.elapsed_pct : (a.tsMs !== null && b.tsMs !== null ? a.tsMs - b.tsMs : 0)));
    if (!pts.length && fallbackRem !== null) pts.push({ ts: null, tsMs: null, elapsed_pct: clampPct(fallbackEl ?? 0), remaining_pct: clampPct(fallbackRem) });
    return pts;
  }

  function normalizeSeriesEntry(raw, fallbackWin) {
    if (!raw || typeof raw !== "object") return null;
    const pool = normPool(raw.pool, raw.id, raw.label);
    let win = normalizeWindowFilter(raw.window || fallbackWin) === "7d" ? "7d" : "5h";
    const resetTime = raw.reset_time || raw.resetTime || null;
    const rtMs = resetTime ? Date.parse(String(resetTime)) : NaN;
    const winSec = numOrNull(raw.window_seconds);
    if (win === "5h" && ((winSec !== null && winSec > 21600) || (Number.isFinite(rtMs) && (rtMs - Date.now()) > 21600e3))) win = "7d";
    const rawRem = numOrNull(raw.remaining_pct), rawUsed = numOrNull(raw.used_pct);
    const fallbackRem = rawRem !== null ? rawRem : (rawUsed !== null ? 100 - rawUsed : null);
    const fallbackEl = numOrNull(raw.elapsed_pct);
    const pts = normalizePointList(raw.points, fallbackEl, fallbackRem);
    if (!pts.length) return null;
    const lastPt = pts[pts.length - 1];
    const prevPct = "previous_remaining_pct" in raw ? numOrNull(raw.previous_remaining_pct) : (pts.length >= 2 ? pts[pts.length - 2].remaining_pct : null);
    const rawCount = numOrNull(raw.sample_count);
    const poolLabel = pool === "google" ? "Gemini" : "Partner";
    return {
      id: String(raw.id || `${pool}_${win}`), label: String(raw.label || `${poolLabel} ${win}`),
      pool, poolLabel, window: win, hue_key: String(raw.hue_key || POOL_HUE_ORDER[pool][0]),
      reset_time: resetTime,
      elapsed_pct: fallbackEl !== null ? clampPct(fallbackEl) : lastPt.elapsed_pct,
      remaining_pct: fallbackRem !== null ? clampPct(fallbackRem) : lastPt.remaining_pct,
      previous_remaining_pct: prevPct !== null ? clampPct(prevPct) : null,
      sample_count: rawCount !== null && rawCount > 0 ? Math.max(Math.round(rawCount), pts.length) : pts.length,
      points: pts,
    };
  }

  function deriveFallbackSeries(qp) {
    const out = { "5h": [], "7d": [] };
    if (!qp || typeof qp !== "object") return out;
    const winMap = qp.windows && typeof qp.windows === "object" ? qp.windows : null;
    if (winMap) {
      ["5h", "7d"].forEach((wk) => {
        if (Array.isArray(winMap[wk])) winMap[wk].forEach((item) => { const n = normalizeSeriesEntry(item, wk); if (n) out[n.window].push(n); });
      });
      if (!out["5h"].length && !out["7d"].length) {
        Object.entries(winMap).forEach(([k, v]) => {
          if (!v || typeof v !== "object" || Array.isArray(v)) return;
          const n = normalizeSeriesEntry(Object.assign({ id: k }, v), /7d|week|wk/i.test(k) ? "7d" : "5h");
          if (n) out[n.window].push(n);
        });
      }
      if (out["5h"].length || out["7d"].length) return out;
    }
    const pools = qp.pools && typeof qp.pools === "object" ? qp.pools : {};
    const ts = qp.live_quota?.captured_at || null;
    [
      ["google", ["google"], "5h", ["bucket_5h"], "Gemini 5h", 18000],
      ["google", ["google"], "7d", ["bucket_weekly", "bucket_7d"], "Gemini 7d", 604800],
      ["claude", ["claude", "partner"], "5h", ["bucket_5h"], "Partner 5h", 18000],
      ["claude", ["claude", "partner"], "7d", ["bucket_weekly", "bucket_7d"], "Partner 7d", 604800],
    ].forEach(([pool, pKeys, win, bKeys, label, defSec]) => {
      const pObj = pKeys.map((pk) => pools[pk]).find((x) => x && typeof x === "object");
      const bk = pObj ? bKeys.map((bkKey) => pObj[bkKey]).find((x) => x && typeof x === "object") : null;
      if (!bk || (numOrNull(bk.remaining_pct) === null && numOrNull(bk.used_pct) === null)) return;
      const rem = numOrNull(bk.remaining_pct) !== null ? clampPct(bk.remaining_pct) : clampPct(100 - numOrNull(bk.used_pct));
      const el = resolveBucketElapsedPct(bk, defSec);
      const n = normalizeSeriesEntry({
        id: `${pool}_${win}`, label, pool, window: win, hue_key: POOL_HUE_ORDER[pool][0], reset_time: bk.reset_time || null,
        elapsed_pct: el, remaining_pct: rem, previous_remaining_pct: numOrNull(bk.previous_remaining_pct),
        sample_count: 1, points: [{ ts, elapsed_pct: el, remaining_pct: rem }],
      }, win);
      if (n) out[win].push(n);
    });
    return out;
  }

  function extractBurndownWindows(bundle) {
    const qp = bundle && typeof bundle === "object" ? (bundle.quota_and_pools || {}) : {};
    const bd = (qp.burndown && typeof qp.burndown === "object") ? qp.burndown : (bundle?.burndown && typeof bundle.burndown === "object" ? bundle.burndown : null);
    const out = { "5h": [], "7d": [] };
    if (bd && bd.windows && typeof bd.windows === "object") {
      ["5h", "7d"].forEach((wk) => {
        (Array.isArray(bd.windows[wk]) ? bd.windows[wk] : []).forEach((item) => { const n = normalizeSeriesEntry(item, wk); if (n) out[n.window].push(n); });
      });
    } else if (bd && bd.series && typeof bd.series === "object") {
      Object.values(bd.series).forEach((item) => { const n = normalizeSeriesEntry(item, "5h"); if (n) out[n.window].push(n); });
    }
    return (out["5h"].length || out["7d"].length) ? out : deriveFallbackSeries(qp);
  }

  const CANONICAL_POOL_IDS = new Set(["google_5h", "google_7d", "claude_5h", "claude_7d"]);

  function collectVisibleSeries(windows, winFilter, themeName) {
    const pal = THEMES[themeName] || THEMES.white;
    const raw = winFilter === "5h" ? windows["5h"].slice() : (winFilter === "7d" ? windows["7d"].slice() : windows["5h"].concat(windows["7d"]));
    raw.sort((a, b) => {
      if (a.pool !== b.pool) return a.pool === "google" ? -1 : 1;
      if (a.window !== b.window) return a.window === "5h" ? -1 : 1;
      const ac = a.id === `${a.pool}_${a.window}` ? 0 : 1, bc = b.id === `${b.pool}_${b.window}` ? 0 : 1;
      return ac !== bc ? ac - bc : (b.points?.length || 0) - (a.points?.length || 0);
    });
    const poolParents = Object.create(null);
    raw.forEach((sr) => {
      const canonId = `${sr.pool}_${sr.window}`;
      if (sr.id === canonId && CANONICAL_POOL_IDS.has(canonId) && !poolParents[canonId]) poolParents[canonId] = sr;
    });
    const sameReset = (a, b) => {
      const ar = a.reset_time ? Date.parse(String(a.reset_time)) : NaN, br = b.reset_time ? Date.parse(String(b.reset_time)) : NaN;
      return (!Number.isFinite(ar) && !Number.isFinite(br)) || (Number.isFinite(ar) && Number.isFinite(br) && Math.abs(ar - br) <= 180e3);
    };
    const seenIds = new Set();
    const filtered = raw.filter((sr) => {
      const canonId = `${sr.pool}_${sr.window}`, parent = poolParents[canonId];
      if (sr.id !== canonId && parent && Math.abs(sr.remaining_pct - parent.remaining_pct) <= 0.6 && sameReset(sr, parent)) return false;
      if (seenIds.has(sr.id)) return false;
      seenIds.add(sr.id);
      return true;
    });
    const used = { google: new Set(), claude: new Set() };
    return filtered.map((sr) => {
      const order = POOL_HUE_ORDER[sr.pool] || POOL_HUE_ORDER.google;
      let hue = order.includes(sr.hue_key) ? sr.hue_key : order[0];
      if (used[sr.pool].has(hue)) hue = order.find((h) => !used[sr.pool].has(h)) || order[used[sr.pool].size % order.length];
      used[sr.pool].add(hue);
      return Object.assign({}, sr, { hue_key: hue, color: (pal[sr.pool] && pal[sr.pool][hue]) || pal.google.cobalt });
    });
  }

  function formatTooltipHtml(m) {
    if (!m) return "";
    const prevTxt = m.previous_remaining_pct !== null ? `${fmtPct(m.previous_remaining_pct)}%` : "--";
    return `<strong>${esc(m.label)}</strong> · ${esc(m.poolLabel)} · ${esc(m.window)}<br>`
      + `Remaining: <strong>${fmtPct(m.remaining_pct)}%</strong> · Prev: ${esc(prevTxt)}<br>`
      + `Elapsed: ${fmtPct(m.elapsed_pct)}% · Samples: ${esc(m.sample_count)}`;
  }

  function buildAxis(name, gap, t, narrow, showLine) {
    return {
      type: "value", min: 0, max: 100, interval: 25, name, nameLocation: "middle", nameGap: gap,
      nameTextStyle: { color: t.muted, fontSize: 11, fontFamily: t.fontMono },
      axisLine: showLine ? { lineStyle: { color: t.spine } } : { show: false }, axisTick: { show: false },
      axisLabel: { color: t.muted, fontSize: narrow ? 10 : 11, fontFamily: t.fontMono, margin: 6, formatter: (v) => `${v}%` },
      splitLine: { lineStyle: { color: t.grid, type: "dashed" } },
    };
  }

  function buildEChartsOption(visibleSeries, t, widthPx) {
    const narrow = Number(widthPx || 600) < 460;
    const series = [{
      id: "ideal_uniform_guide", name: "Ideal uniform guide", type: "line",
      data: [[0, 100], [100, 0]], symbol: "none", silent: true, tooltip: { show: false },
      lineStyle: { color: t.guide, width: 1.25, type: "dashed", opacity: 0.7 }, z: 1,
    }];
    visibleSeries.forEach((sr) => {
      series.push({
        id: `${sr.id}_obs`, name: sr.label, type: "line", showSymbol: true, symbol: "circle",
        symbolSize: sr.points.length <= 2 ? 7 : 5.5,
        itemStyle: { color: sr.color, borderColor: t.surface, borderWidth: 1.3 },
        lineStyle: { color: sr.color, width: 2.2, type: "solid" }, emphasis: { focus: "series", scale: 1.35 }, z: 3,
        data: sr.points.map((pt) => ({
          value: [pt.elapsed_pct, pt.remaining_pct],
          meta: {
            label: sr.label, poolLabel: sr.poolLabel, window: sr.window,
            remaining_pct: pt.remaining_pct, previous_remaining_pct: sr.previous_remaining_pct,
            elapsed_pct: pt.elapsed_pct, sample_count: sr.sample_count,
          },
        })),
      });
      const lastPt = sr.points[sr.points.length - 1];
      if (lastPt && lastPt.elapsed_pct < 100) {
        series.push({
          id: `${sr.id}_tail`, name: `${sr.label} target convergence`, type: "line",
          data: [[lastPt.elapsed_pct, lastPt.remaining_pct], [100, 0]],
          symbol: "none", silent: true, tooltip: { show: false },
          lineStyle: { color: sr.color, width: 1.5, type: "dashed", opacity: 0.72 }, z: 2,
        });
      }
    });
    return {
      animation: false, backgroundColor: "transparent", legend: { show: false },
      tooltip: {
        trigger: "item", confine: true, backgroundColor: t.elev, borderColor: t.spine, borderWidth: 1,
        extraCssText: "font-variant-numeric:tabular-nums;",
        textStyle: { color: t.text, fontSize: 12, fontFamily: t.fontMono },
        formatter: (p) => formatTooltipHtml(p?.data?.meta),
      },
      grid: { left: narrow ? 44 : 50, right: 16, top: 14, bottom: narrow ? 34 : 36, containLabel: false },
      xAxis: buildAxis("Window Elapsed %", 21, t, narrow, true),
      yAxis: buildAxis("Quota Remaining %", narrow ? 33 : 36, t, narrow, false),
      series,
    };
  }

  function renderFallbackSvg(host, visibleSeries, t) {
    const w = 640, h = 216, padL = 50, padR = 16, padT = 14, padB = 36, pw = w - padL - padR, ph = h - padT - padB;
    const px = (el) => (padL + (clampPct(el) / 100) * pw).toFixed(1);
    const py = (rem) => (padT + ((100 - clampPct(rem)) / 100) * ph).toFixed(1);
    const grid = [0, 25, 50, 75, 100].map((tk) => {
      const gx = px(tk), gy = py(tk);
      return `<line x1="${gx}" y1="${padT}" x2="${gx}" y2="${padT + ph}" stroke="${t.grid}" stroke-dasharray="3 3" />`
        + `<line x1="${padL}" y1="${gy}" x2="${padL + pw}" y2="${gy}" stroke="${t.grid}" stroke-dasharray="3 3" />`
        + `<text x="${gx}" y="${padT + ph + 14}" text-anchor="middle" fill="${t.muted}" font-size="10" font-family="${esc(t.fontMono)}">${tk}%</text>`
        + `<text x="${padL - 6}" y="${Number(gy) + 3}" text-anchor="end" fill="${t.muted}" font-size="10" font-family="${esc(t.fontMono)}">${tk}%</text>`;
    }).join("");
    const guide = `<line x1="${px(0)}" y1="${py(100)}" x2="${px(100)}" y2="${py(0)}" stroke="${t.guide}" stroke-width="1.25" stroke-dasharray="4 4" />`;
    const curves = visibleSeries.map((sr) => {
      const poly = sr.points.length >= 2
        ? `<polyline points="${sr.points.map((pt) => `${px(pt.elapsed_pct)},${py(pt.remaining_pct)}`).join(" ")}" fill="none" stroke="${sr.color}" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" />` : "";
      const last = sr.points[sr.points.length - 1];
      const tail = last && last.elapsed_pct < 100
        ? `<line x1="${px(last.elapsed_pct)}" y1="${py(last.remaining_pct)}" x2="${px(100)}" y2="${py(0)}" stroke="${sr.color}" stroke-width="1.5" stroke-dasharray="5 4" stroke-opacity="0.72" />` : "";
      const dots = sr.points.map((pt) => `<circle cx="${px(pt.elapsed_pct)}" cy="${py(pt.remaining_pct)}" r="${sr.points.length <= 2 ? 4 : 3}" fill="${sr.color}" stroke="${t.surface}" stroke-width="1.3"><title>${esc(sr.label)} (${esc(sr.window)}): ${fmtPct(pt.remaining_pct)}% left @ ${fmtPct(pt.elapsed_pct)}% elapsed</title></circle>`).join("");
      return `${tail}${poly}${dots}`;
    }).join("");
    host.innerHTML = `<svg viewBox="0 0 ${w} ${h}" role="img" aria-label="Dual-pool quota convergence burndown chart">`
      + `${grid}<line x1="${padL}" y1="${padT}" x2="${padL}" y2="${padT + ph}" stroke="${t.spine}" />`
      + `<line x1="${padL}" y1="${padT + ph}" x2="${padL + pw}" y2="${padT + ph}" stroke="${t.spine}" />`
      + `<text x="${padL + pw / 2}" y="${h - 4}" text-anchor="middle" fill="${t.muted}" font-size="11" font-family="${esc(t.fontMono)}">Window Elapsed %</text>`
      + `<text x="13" y="${padT + ph / 2}" text-anchor="middle" transform="rotate(-90 13 ${padT + ph / 2})" fill="${t.muted}" font-size="11" font-family="${esc(t.fontMono)}">Quota Remaining %</text>`
      + `${guide}${curves}</svg>`;
  }

  function renderLegend(legendEl, visibleSeries) {
    if (!legendEl) return;
    if (!visibleSeries.length) { legendEl.innerHTML = ""; return; }
    const itemsHtml = visibleSeries.map((sr) => {
      const hasPrev = sr.previous_remaining_pct !== null;
      const diff = hasPrev ? sr.remaining_pct - sr.previous_remaining_pct : null;
      const deltaTxt = diff === null ? "--" : (Math.abs(diff) < 0.05 ? "0.0%" : `${diff > 0 ? "+" : ""}${diff.toFixed(1)}%`);
      const deltaTip = hasPrev ? `Previous ${fmtPct(sr.previous_remaining_pct)}% -> ${fmtPct(sr.remaining_pct)}%` : "Awaiting next delta sample";
      return `<span class="v9-bd-leg-item" data-series-id="${esc(sr.id)}" data-pool="${esc(sr.pool)}">`
        + `<span class="v9-bd-swatch is-line" data-kind="line" style="--v9-bd-color:${esc(sr.color)}" aria-hidden="true"></span>`
        + `<span>${esc(sr.label)}</span><strong>${fmtPct(sr.remaining_pct)}%</strong>`
        + `<span class="va-pill v9-bd-delta" data-variant="tag" title="${esc(deltaTip)}">${esc(deltaTxt)}</span></span>`;
    }).join("");
    legendEl.innerHTML = `${itemsHtml}<span class="v9-bd-leg-item"><span class="v9-bd-swatch is-dashed" data-kind="dashed" aria-hidden="true"></span><span>Ideal uniform guide</span></span>`;
  }

  function renderMeta(metaEl, visibleSeries) {
    if (!metaEl) return;
    if (!visibleSeries.length) {
      metaEl.innerHTML = "0 samples · waiting for telemetry";
      return;
    }
    const maxSamples = visibleSeries.reduce((mx, sr) => Math.max(mx, sr.sample_count || 0), 0);
    const primary = visibleSeries.find((s) => s.elapsed_pct > 0 || s.remaining_pct < 99.95) || visibleSeries[0];
    const diff = primary.remaining_pct - clampPct(100 - primary.elapsed_pct);
    const sampleTxt = `${maxSamples} ${maxSamples === 1 ? "sample" : "samples"}`;
    const paceTxt = `${primary.label} ${diff >= 0 ? "+" : ""}${diff.toFixed(1)}% vs guide`;
    metaEl.innerHTML = esc(`${visibleSeries.length} series · ${sampleTxt} · ${paceTxt}`);
  }

  const readBtnWin = (btn) => (btn?.getAttribute ? btn.getAttribute("data-v9-bdwin") : btn?.dataset?.v9Bdwin) || "all";
  const getToggleButtons = (card, doc) => (card?.querySelectorAll ? Array.from(card.querySelectorAll("[data-v9-bdwin]")) : (doc?.querySelectorAll ? Array.from(doc.querySelectorAll("[data-v9-bdwin]")) : []));

  function syncToggleAndBind(card, doc, win) {
    getToggleButtons(card, doc).forEach((btn) => {
      if (!btn) return;
      if (!boundButtons.has(btn) && typeof btn.addEventListener === "function") {
        boundButtons.add(btn);
        btn.addEventListener("click", () => setWindowFilter(readBtnWin(btn)));
      }
      const on = normalizeWindowFilter(readBtnWin(btn)) === win;
      btn.setAttribute?.("aria-pressed", on ? "true" : "false");
      btn.classList?.toggle?.("is-active", on);
    });
  }

  function clearResizeWatchers() {
    if (typeof resizeCleanup === "function") resizeCleanup();
    if (typeof pendingCleanup === "function") pendingCleanup();
    resizeCleanup = pendingCleanup = null;
  }

  function disposeChartOnly() {
    clearResizeWatchers();
    if (chartInstance && (!chartInstance.isDisposed || !chartInstance.isDisposed())) chartInstance.dispose?.();
    chartInstance = lastNarrow = null;
  }

  function dispose() {
    disposeChartOnly();
    lastBundle = null;
    activeWin = "all";
    if (V9.state) V9.state.burndownWindow = "all";
    V9.LiveQuota?.dispose?.();
  }

  function isExplicitZeroHost(host) {
    if (!host) return true;
    const hasW = typeof host.clientWidth === "number", hasH = typeof host.clientHeight === "number";
    return (hasW || hasH) ? ((hasW && host.clientWidth <= 0) || (hasH && host.clientHeight <= 0)) : false;
  }

  function bindRoWatcher(host, handler) {
    const RO = winRef.ResizeObserver || gRef.ResizeObserver;
    const ro = typeof RO === "function" ? new RO(handler) : null;
    if (ro) ro.observe(host);
    winRef.addEventListener?.("resize", handler);
    return () => { ro?.disconnect(); winRef.removeEventListener?.("resize", handler); };
  }

  function attachResizeWatcher(host, chart) {
    clearResizeWatchers();
    const defaults = winRef.QuietEChartsDefaults || gRef.QuietEChartsDefaults;
    const onResize = () => {
      if (!chart || chart !== chartInstance || chart.isDisposed?.() || host.isConnected === false) { clearResizeWatchers(); return; }
      const w = Math.round(host.clientWidth || 0), h = Math.round(host.clientHeight || 0);
      if (w <= 0 || h <= 0) return;
      const cw = chart.getWidth ? Math.round(chart.getWidth() || 0) : 0, ch = chart.getHeight ? Math.round(chart.getHeight() || 0) : 0;
      if (Math.abs(cw - w) > 1 || Math.abs(ch - h) > 1) chart.resize({ width: w, height: h });
      if ((w < 460) !== lastNarrow && lastBundle) renderBurndown(lastBundle);
    };
    resizeCleanup = defaults?.observeChartResize ? defaults.observeChartResize(host, chart, { onResize }) : bindRoWatcher(host, onResize);
  }

  function renderBurndown(bundle) {
    const doc = getDoc();
    const lqCard = doc?.getElementById?.("v9LiveQuotaCard");
    if (lqCard && V9.LiveQuota?.render) {
      lastBundle = bundle || null;
      V9.LiveQuota.render(bundle);
      return;
    }
    const card = doc?.getElementById?.("v9BurndownCard"), host = doc?.getElementById?.("v9BurndownChart");
    if (!card || !host) return;
    if (V9.state?.burndownWindow) activeWin = normalizeWindowFilter(V9.state.burndownWindow);
    syncToggleAndBind(card, doc, activeWin);
    const summaryEl = doc.getElementById("v9BurndownSummary") || doc.getElementById("v9BurndownMeta");
    if (!bundle || typeof bundle !== "object") {
      disposeChartOnly(); lastBundle = null;
      host.innerHTML = '<div class="v9-warmup-box">Waiting for quota telemetry</div>';
      renderLegend(doc.getElementById("v9BurndownLegend"), []);
      renderMeta(summaryEl, []);
      return;
    }
    lastBundle = bundle;
    const tokens = readThemeTokens(doc);
    const visible = collectVisibleSeries(extractBurndownWindows(bundle), activeWin, tokens.theme);
    renderLegend(doc.getElementById("v9BurndownLegend"), visible);
    renderMeta(summaryEl, visible);
    if (!visible.length) { disposeChartOnly(); host.innerHTML = '<div class="v9-warmup-box">No active quota windows — waiting for telemetry poll</div>'; return; }
    const echartsLib = winRef.echarts || gRef.echarts;
    if (!echartsLib || typeof echartsLib.init !== "function") { disposeChartOnly(); renderFallbackSvg(host, visible, tokens); return; }
    if (isExplicitZeroHost(host)) {
      disposeChartOnly();
      pendingCleanup = bindRoWatcher(host, () => {
        if (host && host.isConnected !== false && !isExplicitZeroHost(host)) { clearResizeWatchers(); if (lastBundle) renderBurndown(lastBundle); }
      });
      return;
    }
    if (host.querySelector?.(".v9-warmup-box")) host.innerHTML = "";
    const w = Math.round(host.clientWidth || winRef.innerWidth || 640), h = Math.round(host.clientHeight || 220);
    const reuse = chartInstance && !chartInstance.isDisposed?.() && (!chartInstance.getDom || chartInstance.getDom() === host);
    if (!reuse) { disposeChartOnly(); chartInstance = echartsLib.init(host, null, { renderer: "svg" }); }
    const cw = chartInstance.getWidth ? Math.round(chartInstance.getWidth() || 0) : w, ch = chartInstance.getHeight ? Math.round(chartInstance.getHeight() || 0) : h;
    if (host.clientWidth && host.clientHeight && (Math.abs(cw - w) > 1 || Math.abs(ch - h) > 1)) chartInstance.resize?.({ width: w, height: h });
    lastNarrow = w < 460;
    chartInstance.setOption(buildEChartsOption(visible, tokens, w), true);
    if (!resizeCleanup) attachResizeWatcher(host, chartInstance);
  }

  function setWindowFilter(win) {
    activeWin = normalizeWindowFilter(win);
    if (V9.state) V9.state.burndownWindow = activeWin;
    const doc = getDoc();
    if (doc?.getElementById) syncToggleAndBind(doc.getElementById("v9BurndownCard"), doc, activeWin);
    const targetBundle = lastBundle || V9.state?.bundle || null;
    if (targetBundle) renderBurndown(targetBundle);
  }

  const api = {
    renderBurndown, setWindowFilter, dispose, extractBurndownWindows,
    collectVisibleSeries, readThemeTokens, THEMES, POOL_HUE_ORDER, clampPct, numOrNull,
  };
  V9.Burndown = api;
  winRef.V9.Burndown = api;
})();
