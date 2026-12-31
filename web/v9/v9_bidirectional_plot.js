/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 -- Bidirectional Zero-Gap Tokens (up) & Steps (down) ECharts v5.6.0 Module */
(() => {
  const V9 = (window.AgyV9 = window.AgyV9 || {});
  const VALID_COL_RE = /^(#[0-9a-fA-F]{3,8}|var\(--[a-zA-Z0-9_-]+(?:\s*,\s*(?:#[0-9a-fA-F]{3,8}|var\(--[a-zA-Z0-9_-]+\)|rgba?\([0-9.,\s%]+\)|hsla?\([0-9.,\s%]+\)|(?:Canvas|CanvasText|GrayText|Highlight|HighlightText|LinkText|ButtonText)))?\)|rgba?\([0-9.,\s%]+\)|hsla?\([0-9.,\s%]+\)|(?:Canvas|CanvasText|GrayText|Highlight|HighlightText|LinkText|ButtonText))$/;
  const DIFF_TIERS = ["low", "mid", "high"];
  const DIFF_LABELS = { low: "Low", mid: "Mid", high: "High" };

  const readCss = (k, fb) => (typeof V9.cssVar === "function" ? V9.cssVar(k, fb) : fb);
  const safeCol = (c, fb = "#2563EB") => (typeof c === "string" && VALID_COL_RE.test(c.trim()) ? c.trim() : fb);
  const toPosNum = (v) => { const n = Number(v); return Number.isFinite(n) && n > 0 ? n : 0; };
  const toFiniteNum = (v) => {
    if (v === null || v === undefined || v === "") return null;
    const n = Number(v);
    return Number.isFinite(n) ? n : null;
  };
  const esc = (s) => (typeof V9.escHtml === "function"
    ? V9.escHtml(s)
    : String(s ?? "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;").replace(/'/g, "&#39;"));
  const isDarkTheme = (explicit) => {
    if (typeof explicit === "boolean") return explicit;
    const attr = typeof document !== "undefined" ? (document?.documentElement?.dataset?.theme || document?.documentElement?.getAttribute?.("data-theme")) : "";
    return String(attr || V9.state?.theme || "").startsWith("dark");
  };
  const prefersReducedMotion = () => Boolean(typeof window !== "undefined" && typeof window.matchMedia === "function" && window.matchMedia("(prefers-reduced-motion: reduce)").matches);
  const normValuationMode = (v) => {
    const s = String(v ?? "market").toLowerCase();
    return (s === "off" || s === "none") ? "off" : ((s === "direct" || s === "api" || s === "direct_api") ? "direct" : "market");
  };
  const isOverlaySeries = (s) => Boolean(s && (s._bidirRole === "overlay" || s.yAxisIndex === 2 || s.type === "line"));
  const isTokensSeries = (s) => !isOverlaySeries(s) && Boolean(s && (s._bidirRole === "tokens" || s.yAxisIndex === 0));
  const isStepsSeries = (s) => !isOverlaySeries(s) && Boolean(s && (s._bidirRole === "steps" || s.yAxisIndex === 1));
  const isDeprecatedSeries = (s) => Boolean(s && (s.deprecated || s.isDeprecated || s.is_deprecated));
  const padSeriesArray = (arr, len, allowNull = false) => Array.from({ length: len }, (_, i) => {
    const raw = Array.isArray(arr) ? arr[i] : undefined;
    return allowNull ? toFiniteNum(raw) : toPosNum(raw);
  });

  function resolveTokens(cfg) {
    const c = cfg?.cssTokens || {}, dark = isDarkTheme(cfg?.dark);
    const pick = (key, cssVar, fb) => safeCol(c[key] || readCss(cssVar, fb), fb);
    return {
      dark,
      surface: pick("surface", "--bg-surface", dark ? "#141820" : "#FFFFFF"),
      text: pick("text", "--text-primary", dark ? "#E8ECF2" : "#111827"),
      muted: pick("muted", "--text-muted", dark ? "#9AA5B4" : "#5F6B7A"),
      border: pick("border", "--border-subtle", dark ? "#2A3240" : "#E2E8F0"),
      gridLine: pick("gridLine", "--border-subtle", dark ? "rgba(148,163,184,0.14)" : "rgba(15,23,42,0.08)"),
      spine: pick("spine", "--border-strong", "#64748B"),
      accent: pick("accent", "--accent-primary", dark ? "#60A5FA" : "#2563EB"),
      accent2: pick("accent2", "--v9-chart-2", dark ? "#2DD4BF" : "#0D9488"),
      fontSans: String(c.fontSans || readCss("--font-sans", "system-ui, sans-serif")),
      fontMono: String(c.fontMono || readCss("--font-mono", "ui-monospace, monospace")),
      diff: {
        low: pick("diffLow", "--v9-diff-low", dark ? "#2DD4BF" : "#0D9488"),
        mid: pick("diffMid", "--v9-diff-mid", dark ? "#60A5FA" : "#2563EB"),
        high: pick("diffHigh", "--v9-diff-high", dark ? "#F59E0B" : "#D97706"),
      },
    };
  }

  function formatCompactPositive(v) {
    const n = toPosNum(v);
    if (n === 0) return "0";
    if (n < 999.5) return String(Math.round(n));
    const k = n / 1e3;
    if (k < 999.5) return `${k.toFixed(k >= 100 ? 0 : 1).replace(/\.0$/, "")}k`;
    const m = n / 1e6;
    if (m < 999.5) return `${m.toFixed(m >= 100 ? 0 : 1).replace(/\.0$/, "")}M`;
    const b = n / 1e9;
    return `${b.toFixed(b >= 100 ? 0 : 1).replace(/\.0$/, "")}B`;
  }

  const formatCompactTokens = (v) => formatCompactPositive(v);
  const formatCompactSteps = (v) => formatCompactPositive(v);

  function formatTokPerStep(tok, stp) {
    const t = toFiniteNum(tok), s = toFiniteNum(stp);
    if (t === null || s === null || s <= 0) return "\u2014";
    const ratio = Math.max(0, t) / s;
    return Number.isFinite(ratio) ? formatCompactPositive(ratio) : "\u2014";
  }

  function formatUsd(v) {
    const n = toFiniteNum(v);
    if (n === null || n < 0) return "\u2014";
    if (n === 0) return "$0";
    if (n < 10) return `$${n.toFixed(2)}`;
    if (n < 1000) return `$${n.toFixed(n >= 100 ? 0 : 1).replace(/\.0$/, "")}`;
    return `$${formatCompactPositive(n)}`;
  }

  function buildDirectionGraphics(left, g0Top, g1Top, g1H, tokens) {
    const font = `600 11px ${tokens.fontSans}`;
    const style = { fill: tokens.muted, font, textAlign: "left", textVerticalAlign: "top" };
    return [
      { id: "bidir-lbl-tokens", type: "text", silent: true, z: 10, left: left + 6, top: Math.max(2, g0Top - 16), style: { ...style, text: "\u2191 Tokens" } },
      {
        id: "bidir-lbl-steps", type: "group", silent: true, z: 10, left: left + 6, top: g1Top + g1H - 16,
        children: [
          { type: "rect", shape: { x: 0, y: 0, width: 54, height: 14, r: 2 }, style: { fill: tokens.surface, opacity: 0.86 } },
          { type: "text", x: 3, y: 1, style: { ...style, text: "\u2193 Steps" } },
        ],
      },
    ];
  }

  function syncBidirectionalGutters(opt, chartWidthPx) {
    if (!opt || !Array.isArray(opt.grid) || opt.grid.length < 2) return opt;
    const meta = opt._bidirMeta || {};
    const yAxes = Array.isArray(opt.yAxis) ? opt.yAxis : [];
    const hasOverlay = typeof meta.hasOverlay === "boolean" ? meta.hasOverlay : Boolean(yAxes.length > 2 && yAxes[2] && yAxes[2].show !== false);
    const width = Number(chartWidthPx || meta.chartWidthPx || 0), narrow = width > 0 && width <= 480;
    const left = narrow ? 42 : 54;
    const right = narrow ? (hasOverlay ? 48 : 12) : (hasOverlay ? 56 : 16);
    const rawH = Number(meta.heightPx || opt.quietStageHeight || 0);
    const totalH = rawH > 0 ? Math.round(rawH) : (narrow ? 280 : 320);
    const topPad = 20, bottomPad = Math.max(22, Math.round(totalH * 0.065));
    const usableH = Math.max(96, totalH - topPad - bottomPad);
    const g0H = Math.round(usableH * 0.53), g1Top = topPad + g0H, g1H = Math.max(40, usableH - g0H);

    const g0 = Object.assign({}, opt.grid[0], { containLabel: false, left, right, top: topPad, height: g0H });
    const g1 = Object.assign({}, opt.grid[1], { containLabel: false, left, right, top: g1Top, height: g1H });
    delete g0.bottom;
    delete g1.bottom;
    opt.grid[0] = g0;
    opt.grid[1] = g1;
    if (Array.isArray(opt.graphic)) {
      opt.graphic.forEach((g) => {
        if (!g) return;
        if (g.id === "bidir-lbl-tokens") { g.left = left + 6; g.top = Math.max(2, topPad - 16); }
        if (g.id === "bidir-lbl-steps") { g.left = left + 6; g.top = g1Top + g1H - 16; }
      });
    }
    return opt;
  }

  function makeBarSeries(name, role, key, stack, data, color, opacity, emphOpacity) {
    const yIdx = role === "tokens" ? 0 : 1;
    return {
      name, type: "bar", stack, xAxisIndex: yIdx, yAxisIndex: yIdx, data,
      barMaxWidth: 28, barCategoryGap: "24%",
      itemStyle: { color, opacity, borderRadius: 0 },
      emphasis: { focus: "none", itemStyle: { opacity: emphOpacity } },
      _bidirRole: role, _bidirKey: key,
    };
  }

  function buildCombinedSeries(tokSrc, stpSrc, len, tokens) {
    if (!tokSrc.length && !stpSrc.length) return [];
    const sum = (list) => {
      const out = new Array(len).fill(0);
      list.forEach((s) => { for (let i = 0; i < len; i += 1) out[i] += toPosNum(s?.data?.[i]); });
      return out;
    };
    return [
      makeBarSeries("All Tokens", "tokens", "all_tokens", "tokens_pos", sum(tokSrc), tokens.accent, 0.90, 1),
      makeBarSeries("All Steps", "steps", "all_steps", "steps_neg", sum(stpSrc), tokens.accent2, 0.65, 0.85),
    ];
  }

  function buildPerModelSeries(srcList, role, len, soloKey, tokens) {
    const isTok = role === "tokens", defaultStack = isTok ? "tokens_pos" : "steps_neg";
    const baseOp = isTok ? 0.90 : 0.65, mutedOp = isTok ? 0.16 : 0.10;
    const activeSolo = soloKey !== undefined && soloKey !== null && String(soloKey) !== "";
    return srcList.map((s, idx) => {
      const key = String(s?.key ?? s?.id ?? s?.name ?? `${role}_${idx}`);
      const isMuted = activeSolo && key !== String(soloKey);
      const col = safeCol(s?.color, isTok ? tokens.accent : tokens.accent2);
      const op = isMuted ? mutedOp : baseOp;
      return makeBarSeries(String(s?.name || s?.label || key), role, key, String(s?.stackGroup || defaultStack), padSeriesArray(s?.data, len), col, op, isMuted ? op + 0.14 : Math.min(1, op + 0.15));
    });
  }

  function buildAvgMarkLine(avgVal, role, tokens) {
    const isTok = role === "tokens", fmt = isTok ? formatCompactTokens : formatCompactSteps;
    return {
      symbol: ["none", "none"], silent: true, animation: false,
      lineStyle: { color: tokens.muted, width: 1.25, type: "dashed" },
      label: {
        show: true, position: isTok ? "insideEndTop" : "insideEndBottom",
        formatter: () => `Avg ${fmt(avgVal)}`, color: tokens.muted, fontFamily: tokens.fontMono, fontSize: 11,
        backgroundColor: tokens.surface, padding: [1, 3], borderRadius: 2,
      },
      data: [{ yAxis: avgVal }],
    };
  }

  function resolveOverlaySeries(overlayInput, valuationMode, len, tokens) {
    const mode = normValuationMode(valuationMode);
    if (mode === "off" || !overlayInput) return null;
    let picked = null;
    if (Array.isArray(overlayInput)) {
      picked = overlayInput.some((x) => typeof x === "object" && x !== null)
        ? (overlayInput.find((x) => x && typeof x === "object" && normValuationMode(x.mode ?? x.key ?? x.id) === mode) || null)
        : { data: overlayInput };
    } else if (typeof overlayInput === "object" && Array.isArray(overlayInput.data)) {
      picked = overlayInput;
    }
    if (!picked) return null;
    const data = padSeriesArray(picked.data, len, true);
    if (!data.some((v) => v !== null)) return null;
    const color = safeCol(picked.color, tokens.accent2);
    const defaultLabel = mode === "direct" ? "Direct API $" : "Market Value";
    return {
      name: String(picked.name || picked.label || defaultLabel),
      type: "line", xAxisIndex: 0, yAxisIndex: 2, data, smooth: 0.25, showSymbol: len <= 24, symbolSize: 5, z: 5,
      lineStyle: { color, width: 2 }, itemStyle: { color },
      _bidirRole: "overlay", _bidirKey: mode,
    };
  }

  function buildTooltipFormatter(opt) {
    return (params) => {
      const list = Array.isArray(params) ? params : (params ? [params] : []);
      if (!list.length) return "";
      const di = list[0].dataIndex, meta = opt._bidirMeta || {};
      const tokens = meta.tokens || resolveTokens({});
      const bucket = Array.isArray(meta.bucketMeta) ? meta.bucketMeta[di] : null;
      const heading = String(bucket?.label || meta.labels?.[di] || list[0].axisValueLabel || list[0].name || "");
      let tokTotal = 0, stpTotal = 0, overlayVal = null, overlayName = "";
      const byModel = new Map();

      (Array.isArray(opt.series) ? opt.series : []).forEach((s) => {
        if (!s || !Array.isArray(s.data)) return;
        const raw = s.data[di];
        if (isOverlaySeries(s)) {
          const ov = toFiniteNum(raw);
          if (ov !== null) { overlayVal = ov; overlayName = String(s.name || (meta.isBilling ? "Value" : "Quota")); }
          return;
        }
        const val = toPosNum(raw), isTok = isTokensSeries(s);
        if (isTok) tokTotal += val; else stpTotal += val;
        if (val <= 0 || s._bidirKey === "all_tokens" || s._bidirKey === "all_steps") return;
        const label = String(s.name || "Model");
        const prev = byModel.get(label) || { name: label, color: safeCol(s.itemStyle?.color, tokens.accent), tok: 0, stp: 0 };
        if (isTok) prev.tok += val; else prev.stp += val;
        byModel.set(label, prev);
      });

      const row = (lbl, val, strong = false) => `<div style="display:flex;justify-content:space-between;gap:14px;font-size:11px;line-height:1.45;"><span style="color:${tokens.muted};">${esc(lbl)}</span><span style="font-family:${esc(tokens.fontMono)};font-weight:${strong ? 600 : 500};color:${tokens.text};">${esc(val)}</span></div>`;
      const lines = [
        `<div style="font-weight:600;font-size:12px;margin-bottom:4px;color:${tokens.text};">${esc(heading)}</div>`,
        row("\u2191 Tokens", formatCompactTokens(tokTotal), true),
        row("\u2193 Steps", formatCompactSteps(stpTotal), true),
        row("Tok / Step", formatTokPerStep(tokTotal, stpTotal)),
      ];
      if (meta.isBilling && normValuationMode(meta.valuationMode) !== "off") {
        const mv = toFiniteNum(bucket?.marketValue ?? bucket?.market_value);
        const da = toFiniteNum(bucket?.directApi ?? bucket?.direct_api ?? bucket?.apiCost ?? bucket?.api_cost);
        if (mv !== null) lines.push(row("Market Value", formatUsd(mv)));
        if (da !== null) lines.push(row("Direct API $", formatUsd(da)));
        if (mv === null && da === null && overlayVal !== null) lines.push(row(overlayName || "Value", formatUsd(overlayVal)));
      } else if (!meta.isBilling && overlayVal !== null) {
        lines.push(row(overlayName || "Quota", `${overlayVal.toFixed(1)}%`));
      }
      const ranked = Array.from(byModel.values()).sort((a, b) => (b.tok - a.tok) || (b.stp - a.stp));
      if (ranked.length) {
        lines.push(`<div style="border-top:1px solid ${tokens.border};margin:5px 0 4px;"></div>`);
        ranked.slice(0, 8).forEach((m) => {
          lines.push(`<div style="display:flex;align-items:center;justify-content:space-between;gap:12px;font-size:11px;line-height:1.45;"><span style="display:inline-flex;align-items:center;gap:6px;min-width:0;color:${tokens.text};"><span style="width:7px;height:7px;flex:0 0 7px;background:${safeCol(m.color, tokens.accent)};display:inline-block;"></span><span style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap;max-width:150px;">${esc(m.name)}</span></span><span style="font-family:${esc(tokens.fontMono)};color:${tokens.muted};white-space:nowrap;">${esc(`${formatCompactTokens(m.tok)} / ${formatCompactSteps(m.stp)}`)}</span></div>`);
        });
        if (ranked.length > 8) lines.push(`<div style="font-size:11px;color:${tokens.muted};margin-top:2px;">+${ranked.length - 8} more</div>`);
      }
      return lines.join("");
    };
  }

  const seriesKey = (s, role, idx) => String(s?.key ?? s?.id ?? s?.name ?? `${role}_${idx}`);

  function orderByTokenTotal(tokSrc, stpSrc, len) {
    const meta = new Map();
    const add = (list, role, isTok) => list.forEach((s, idx) => {
      const key = seriesKey(s, role, idx);
      const e = meta.get(key) || { key, tok: 0, stp: 0, hasTok: false, dep: false, tokIdx: 1e9, stpIdx: 1e9 };
      let sum = 0;
      if (Array.isArray(s?.data)) for (let i = 0; i < len; i += 1) sum += toPosNum(s.data[i]);
      if (isTok) { e.hasTok = true; e.tok += sum; e.tokIdx = Math.min(e.tokIdx, idx); }
      else { e.stp += sum; e.stpIdx = Math.min(e.stpIdx, idx); }
      if (isDeprecatedSeries(s)) e.dep = true;
      meta.set(key, e);
    });
    add(tokSrc, "tokens", true);
    add(stpSrc, "steps", false);
    const rank = new Map();
    Array.from(meta.values())
      .sort((a, b) => (a.dep - b.dep) || (b.hasTok - a.hasTok) || (a.hasTok ? b.tok - a.tok : b.stp - a.stp) || (a.tokIdx - b.tokIdx) || (a.stpIdx - b.stpIdx))
      .forEach((e, i) => rank.set(e.key, i));
    const reorder = (list, role) => list
      .map((s, idx) => ({ s, idx, r: rank.get(seriesKey(s, role, idx)) ?? 1e9 }))
      .sort((a, b) => (a.r - b.r) || (a.idx - b.idx))
      .map((x) => x.s);
    return { tokOrdered: reorder(tokSrc, "tokens"), stpOrdered: reorder(stpSrc, "steps") };
  }

  function buildOption(cfg = {}) {
    const labels = Array.isArray(cfg.labels) ? cfg.labels.map((x) => String(x ?? "")) : [];
    const len = labels.length, tokens = resolveTokens(cfg), hideDep = Boolean(cfg.hideDeprecated);
    const combined = String(cfg.mode || "").toLowerCase() === "combined";
    const isBilling = Boolean(cfg.isBilling), valMode = normValuationMode(cfg.valuationMode);
    const filterSrc = (arr) => (Array.isArray(arr) ? arr.filter((s) => s && (!hideDep || !isDeprecatedSeries(s))) : []);
    const tokSrc = filterSrc(cfg.tokensSeries), stpSrc = filterSrc(cfg.stepsSeries);
    const { tokOrdered, stpOrdered } = combined ? { tokOrdered: tokSrc, stpOrdered: stpSrc } : orderByTokenTotal(tokSrc, stpSrc, len);
    const series = combined
      ? buildCombinedSeries(tokOrdered, stpOrdered, len, tokens)
      : [...buildPerModelSeries(tokOrdered, "tokens", len, cfg.soloKey, tokens), ...buildPerModelSeries(stpOrdered, "steps", len, cfg.soloKey, tokens)];

    const avgTok = toFiniteNum(cfg.activeAvgTokens), avgStp = toFiniteNum(cfg.activeAvgSteps);
    if (cfg.showAvg) {
      const firstTok = series.find((s) => s._bidirRole === "tokens"), firstStp = series.find((s) => s._bidirRole === "steps");
      if (firstTok && avgTok !== null && avgTok > 0) firstTok.markLine = buildAvgMarkLine(avgTok, "tokens", tokens);
      if (firstStp && avgStp !== null && avgStp > 0) firstStp.markLine = buildAvgMarkLine(avgStp, "steps", tokens);
    }

    const overlay = isBilling ? resolveOverlaySeries(cfg.overlaySeries, valMode, len, tokens) : null;
    if (overlay) series.push(overlay);

    const width = Number(cfg.chartWidthPx || 0), narrow = width > 0 && width <= 480, splitNum = narrow ? 3 : 4;
    const xBase = { type: "category", data: labels, boundaryGap: true, splitLine: { show: false } };
    const yAxis = [
      {
        type: "value", gridIndex: 0, min: 0, splitNumber: splitNum,
        axisLine: { show: false }, axisTick: { show: false }, splitLine: { show: true, lineStyle: { color: tokens.gridLine, width: 1 } },
        axisLabel: { color: tokens.muted, fontFamily: tokens.fontMono, fontSize: 11, margin: 6, formatter: (v) => (v === 0 ? "0" : formatCompactTokens(v)) },
      },
      {
        type: "value", gridIndex: 1, min: 0, inverse: true, splitNumber: splitNum,
        axisLine: { show: false }, axisTick: { show: false }, splitLine: { show: true, lineStyle: { color: tokens.gridLine, width: 1 } },
        axisLabel: { color: tokens.muted, fontFamily: tokens.fontMono, fontSize: 11, margin: 6, formatter: (v) => (v === 0 ? "" : formatCompactSteps(v)) },
      },
    ];
    if (overlay) {
      yAxis.push({
        type: "value", gridIndex: 0, position: "right", min: 0, splitNumber: splitNum,
        axisLine: { show: false }, axisTick: { show: false }, splitLine: { show: false },
        axisLabel: { color: safeCol(overlay.lineStyle?.color, tokens.accent2), fontFamily: tokens.fontMono, fontSize: 11, margin: 6, formatter: (v) => formatUsd(v) },
      });
    }

    const opt = {
      independentYSpan: true, yUnit: "bidirectional",
      animation: !prefersReducedMotion(), animationDuration: 260, animationDurationUpdate: 180,
      legend: { show: false },
      axisPointer: { link: [{ xAxisIndex: "all" }], lineStyle: { color: tokens.muted, width: 1, type: "dashed" } },
      grid: [{}, {}],
      xAxis: [
        { ...xBase, gridIndex: 0, position: "bottom", axisLine: { show: true, onZero: false, lineStyle: { color: tokens.spine, width: 1.5 } }, axisTick: { show: false }, axisLabel: { show: false } },
        { ...xBase, gridIndex: 1, position: "bottom", axisLine: { show: true, onZero: false, lineStyle: { color: tokens.border, width: 1 } }, axisTick: { show: false }, axisLabel: { show: true, hideOverlap: true, interval: "auto", color: tokens.muted, fontFamily: tokens.fontMono, fontSize: 11, margin: 6 } },
      ],
      yAxis, series,
      graphic: buildDirectionGraphics(narrow ? 42 : 54, 20, 160, 120, tokens),
      tooltip: {
        trigger: "axis", confine: true, axisPointer: { type: "line" },
        backgroundColor: tokens.surface, borderColor: tokens.border, borderWidth: 1, padding: [8, 10],
        textStyle: { color: tokens.text, fontFamily: tokens.fontSans, fontSize: 12 },
      },
      _bidirMeta: { chartWidthPx: width, heightPx: Number(cfg.heightPx || 0), hasOverlay: Boolean(overlay), isBilling, valuationMode: valMode, labels, bucketMeta: Array.isArray(cfg.bucketMeta) ? cfg.bucketMeta : [], dark: tokens.dark, tokens },
    };
    opt.tooltip.formatter = buildTooltipFormatter(opt);
    return syncBidirectionalGutters(opt, width);
  }

  function extractTierArrays(diffPayload, soloKey, len) {
    const empty = () => ({ low: new Array(len).fill(0), mid: new Array(len).fill(0), high: new Array(len).fill(0) });
    const addFrom = (target, src) => {
      if (!src || typeof src !== "object") return false;
      let found = false;
      DIFF_TIERS.forEach((tier) => {
        if (!Array.isArray(src[tier])) return;
        found = true;
        for (let i = 0; i < len; i += 1) target[tier][i] += toPosNum(src[tier][i]);
      });
      return found;
    };
    const tok = empty(), stp = empty();
    let hasTok = addFrom(tok, diffPayload.tokens || diffPayload.token_layers);
    let hasStp = addFrom(stp, diffPayload.steps || diffPayload.step_layers);
    const byModel = diffPayload.byModel || diffPayload.models;
    if (!hasTok && !hasStp && byModel && typeof byModel === "object") {
      const keys = soloKey && byModel[soloKey] ? [soloKey] : Object.keys(byModel);
      keys.forEach((k) => {
        const entry = byModel[k];
        if (!entry || typeof entry !== "object") return;
        if (addFrom(tok, entry.tokens || entry.token_layers)) hasTok = true;
        if (addFrom(stp, entry.steps || entry.step_layers)) hasStp = true;
      });
    }
    return { tok, stp, hasTok, hasStp };
  }

  function applyDifficultyStacks(baseOpt, diffPayload, soloKey, opts = {}) {
    if (!baseOpt || typeof baseOpt !== "object") return baseOpt;
    const cloned = {
      ...baseOpt,
      grid: Array.isArray(baseOpt.grid) ? baseOpt.grid.map((g) => ({ ...g })) : baseOpt.grid,
      xAxis: Array.isArray(baseOpt.xAxis) ? baseOpt.xAxis.map((x) => ({ ...x })) : baseOpt.xAxis,
      yAxis: Array.isArray(baseOpt.yAxis) ? baseOpt.yAxis.map((y) => ({ ...y })) : baseOpt.yAxis,
      series: Array.isArray(baseOpt.series) ? baseOpt.series.map((s) => ({ ...s })) : [],
      tooltip: baseOpt.tooltip ? { ...baseOpt.tooltip } : undefined,
      _bidirMeta: baseOpt._bidirMeta ? { ...baseOpt._bidirMeta } : {},
    };
    if (!diffPayload || typeof diffPayload !== "object") return cloned;
    const len = Array.isArray(cloned._bidirMeta.labels) ? cloned._bidirMeta.labels.length : (Array.isArray(cloned.xAxis?.[0]?.data) ? cloned.xAxis[0].data.length : 0);
    if (len <= 0) return cloned;

    const { tok, stp, hasTok, hasStp } = extractTierArrays(diffPayload, soloKey ? String(soloKey) : "", len);
    if (!hasTok && !hasStp) return cloned;

    const tokens = cloned._bidirMeta.tokens || resolveTokens({}), colors = opts.colors || tokens.diff;
    const prevTokMark = cloned.series.find((s) => isTokensSeries(s) && s.markLine)?.markLine;
    const prevStpMark = cloned.series.find((s) => isStepsSeries(s) && s.markLine)?.markLine;
    const overlays = cloned.series.filter(isOverlaySeries);
    const nextSeries = [];
    const pushDiff = (role, buckets, markLine, opacity, emphOp) => {
      const stack = role === "tokens" ? "tokens_pos" : "steps_neg";
      DIFF_TIERS.forEach((tier, idx) => {
        const s = makeBarSeries(String(opts.labels?.[tier] || DIFF_LABELS[tier]), role, `diff_${tier}`, stack, buckets[tier], safeCol(colors[tier], tokens.diff[tier]), opacity, emphOp);
        if (idx === 0 && markLine) s.markLine = markLine;
        nextSeries.push(s);
      });
    };
    if (hasTok) pushDiff("tokens", tok, prevTokMark, 0.90, 1);
    else cloned.series.forEach((s) => { if (isTokensSeries(s)) nextSeries.push(s); });
    if (hasStp) pushDiff("steps", stp, prevStpMark, 0.65, 0.85);
    else cloned.series.forEach((s) => { if (isStepsSeries(s)) nextSeries.push(s); });
    overlays.forEach((ov) => nextSeries.push(ov));
    cloned.series = nextSeries;
    if (cloned.tooltip) cloned.tooltip.formatter = buildTooltipFormatter(cloned);
    return cloned;
  }

  function makeSegGroup(label, items, activeValue, onSelect) {
    const grp = document.createElement("div");
    grp.className = "v9-speed-view-seg";
    grp.setAttribute("role", "group");
    grp.setAttribute("aria-label", label);
    items.forEach((item) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "v9-speed-seg-btn";
      const isActive = item.value === activeValue;
      btn.setAttribute("aria-pressed", isActive ? "true" : "false");
      btn.setAttribute("data-value", String(item.value));
      btn.textContent = item.text;
      if (isActive) btn.classList.add("is-active");
      btn.addEventListener("click", () => { if (typeof onSelect === "function") onSelect(item.value); });
      grp.appendChild(btn);
    });
    return grp;
  }

  function renderControlBar(hostEl, state = {}, handlers = {}) {
    if (!hostEl) return null;
    const st = state || {}, hd = handlers || {};
    while (hostEl.firstChild) hostEl.removeChild(hostEl.firstChild);
    const bar = document.createElement("div");
    bar.className = "v9-bidir-controls";
    bar.setAttribute("role", "toolbar");
    bar.setAttribute("aria-label", "Bidirectional chart controls");
    const canSplit = Boolean(st.canSplit);
    const modeVal = String(st.mode || "").toLowerCase() === "combined" ? "combined" : "by_model";
    const diffVal = String(st.difficulty || "").toLowerCase();
    const viewItems = [{ value: "by_model", text: "By Model" }, { value: "combined", text: "Combined" }];
    if (canSplit) viewItems.push({ value: "split", text: "L-M-H" });
    const onView = typeof hd.onViewMode === "function" ? hd.onViewMode : hd.onMode;
    bar.appendChild(makeSegGroup("Breakdown mode", viewItems, canSplit && diffVal === "split" ? "split" : modeVal, onView));
    bar.appendChild(makeSegGroup("Active average guide", [{ value: true, text: "Active Avg" }, { value: false, text: "Off" }], Boolean(st.showAvg), hd.onShowAvg));
    const extras = Array.isArray(hd.extraNodes) ? hd.extraNodes : (Array.isArray(st.extraNodes) ? st.extraNodes : []);
    extras.forEach((node) => { if (node && typeof node.nodeType === "number") bar.appendChild(node); });
    if (st.hasDeprecated !== false) {
      bar.appendChild(makeSegGroup("Deprecated models", [{ value: false, text: "Deprecated" }, { value: true, text: "Hide" }], Boolean(st.hideDeprecated), hd.onHideDeprecated));
    }
    if (st.isBilling) {
      bar.appendChild(makeSegGroup("Valuation overlay", [{ value: "market", text: "Market Value" }, { value: "direct", text: "Direct API $" }, { value: "off", text: "Off" }], normValuationMode(st.valuationMode), hd.onValuationMode));
    }
    if (diffVal === "split" && st.tierLegendNode && typeof st.tierLegendNode.nodeType === "number") bar.appendChild(st.tierLegendNode);
    const soloTxt = typeof st.soloLabel === "string" ? st.soloLabel.trim() : (st.soloLabel ? "Show All" : "");
    if (soloTxt) {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "v9-bidir-solo-reset";
      btn.textContent = "Show All";
      const isGeneric = soloTxt.toLowerCase() === "show all";
      btn.title = isGeneric ? "Clear solo filter" : `Clear solo filter for ${soloTxt}`;
      btn.setAttribute("aria-label", isGeneric ? "Show all models" : `Show all models (clear solo filter for ${soloTxt})`);
      if (!isGeneric) {
        const tag = document.createElement("span");
        tag.className = "v9-bidir-solo-name";
        tag.textContent = `\u00b7 ${soloTxt}`;
        btn.appendChild(tag);
      }
      btn.addEventListener("click", () => { if (typeof hd.onClearSolo === "function") hd.onClearSolo(); });
      bar.appendChild(btn);
    }
    hostEl.appendChild(bar);
    return bar;
  }

  V9.BidirectionalPlot = { formatCompactTokens, formatCompactSteps, formatTokPerStep, syncBidirectionalGutters, buildOption, applyDifficultyStacks, renderControlBar };
})();
