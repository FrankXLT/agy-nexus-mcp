/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 -- Shared UI Primitives: Project Color Domain, Series Stacking, Footer Legends & Model Labels */
((global) => {
  "use strict";
  const root = global && global.window ? global.window : global;
  const V9 = (root.AgyV9 = root.AgyV9 || root.V9 || {});
  if (!root.V9) root.V9 = V9;

  const PROJECT_PALETTE_LIGHT = Object.freeze([
    "#2563EB", // 0: Blue
    "#0D9488", // 1: Teal
    "#4F46E5", // 2: Indigo
    "#D97706", // 3: Amber
    "#E11D48", // 4: Crimson / Rose
    "#7C3AED", // 5: Violet
    "#059669", // 6: Emerald
    "#0284C7", // 7: Sky / Cyan
    "#EA580C", // 8: Terracotta
    "#C026D3", // 9: Magenta / Fuchsia
  ]);

  const PROJECT_PALETTE_DARK = Object.freeze([
    "#60A5FA", // 0: Blue
    "#2DD4BF", // 1: Teal
    "#818CF8", // 2: Indigo
    "#FBBF24", // 3: Amber
    "#FB7185", // 4: Crimson / Rose
    "#A78BFA", // 5: Violet
    "#34D399", // 6: Emerald
    "#38BDF8", // 7: Sky / Cyan
    "#FB923C", // 8: Terracotta
    "#E879F9", // 9: Magenta / Fuchsia
  ]);

  const CALIPER_5H_SVG = '<svg width="8" height="6" viewBox="0 0 8 6" aria-hidden="true"><path d="M4 5.5L0.5 0.5H7.5L4 5.5Z" fill="currentColor"/></svg>';
  const CALIPER_7D_SVG = '<svg width="8" height="6" viewBox="0 0 8 6" aria-hidden="true"><path d="M4 0.7L7.3 5.3H0.7L4 0.7Z" fill="var(--bg-surface)" stroke="currentColor" stroke-width="1.2" stroke-linejoin="round"/></svg>';

  const ESC_MAP = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" };
  const esc = (s) => (typeof V9.escHtml === "function" ? V9.escHtml(s) : String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ESC_MAP[c]));
  const VALID_COL_RE = /^(#[0-9a-fA-F]{3,8}|var\(--[a-zA-Z0-9_-]+(?:\s*,\s*(?:#[0-9a-fA-F]{3,8}|var\(--[a-zA-Z0-9_-]+\)|rgba?\([0-9.,\s%]+\)|hsla?\([0-9.,\s%]+\)|(?:Canvas|CanvasText|GrayText|Highlight|HighlightText|LinkText|ButtonText)))?\)|rgba?\([0-9.,\s%]+\)|hsla?\([0-9.,\s%]+\)|(?:Canvas|CanvasText|GrayText|Highlight|HighlightText|LinkText|ButtonText))$/;
  const safeCol = (c, fb = "var(--accent-primary, #2563EB)") => (typeof c === "string" && VALID_COL_RE.test(c.trim()) ? c.trim() : fb);

  function isDarkTheme() {
    const th = String(
      (typeof document !== "undefined" && (document.documentElement?.dataset?.theme || document.documentElement?.getAttribute?.("data-theme")))
      || V9.state?.theme || ""
    ).trim().toLowerCase();
    return th.startsWith("dark");
  }

  /** Return muted Slate color for Other/Unallocated/Overflow (>=10) projects. */
  function slateColor() {
    const fb = isDarkTheme() ? "#94A3B8" : "#64748B";
    const resolved = typeof V9.cssVar === "function" ? V9.cssVar("--v9-sunset-muted", fb) : fb;
    return safeCol(resolved, fb);
  }

  const OTHER_IDS = new Set(["__other__", "__other_projects__", "__other_sessions__"]);
  const UNATTRIBUTED_RE = new RegExp("(^|[:_\\s-])(?:un" + "assigned|unattributed)($|[:_\\s-])|outside[\\s_-]of[\\s_-]project", "i");

  function isExcludedProject(pid, row) {
    if (!pid || OTHER_IDS.has(pid)) return true;
    if (row && typeof row === "object") {
      if (row.is_rollup === true || row.is_other === true || row.is_idle === true) return true;
      if (Number(row.color_slot) === -1) return true;
    }
    const label = row && typeof row === "object" ? `${pid} ${row.project_name || row.name || row.label || ""}` : pid;
    return UNATTRIBUTED_RE.test(label);
  }

  function extractProjectSourceList(bundleOrSource) {
    if (Array.isArray(bundleOrSource)) return bundleOrSource;
    if (!bundleOrSource || typeof bundleOrSource !== "object") return [];
    const phTop = bundleOrSource.project_hierarchy?.top_projects;
    if (Array.isArray(phTop) && phTop.length) return phTop;
    const billRows = bundleOrSource.home_billing?.project_cost_rows;
    if (Array.isArray(billRows) && billRows.length) return billRows;
    const dcpSeries = bundleOrSource.home_billing?.daily_cost_by_project?.series || bundleOrSource.daily_cost_by_project?.series;
    if (Array.isArray(dcpSeries) && dcpSeries.length) return dcpSeries;
    if (Array.isArray(bundleOrSource.series) && bundleOrSource.series.length) return bundleOrSource.series;
    if (Array.isArray(bundleOrSource.projects) && bundleOrSource.projects.length) return bundleOrSource.projects;
    return [];
  }

  /** Build canonical project_id -> 0-based active rank Map from bundle or project list. */
  function resolveProjectRankMap(bundleOrSource) {
    const list = extractProjectSourceList(bundleOrSource);
    const rankMap = new Map();
    let rank = 0;
    for (let i = 0; i < list.length; i += 1) {
      const item = list[i];
      const isObj = Boolean(item && typeof item === "object");
      const pid = String(isObj ? (item.project_id ?? item.id ?? item.key ?? "") : (item ?? "")).trim();
      if (isExcludedProject(pid, isObj ? item : null) || rankMap.has(pid)) continue;
      rankMap.set(pid, rank);
      rank += 1;
    }
    return rankMap;
  }

  function isBundleOrList(val) {
    if (Array.isArray(val)) return true;
    if (!val || typeof val !== "object") return false;
    return Boolean(
      val.project_hierarchy || val.home_billing || val.daily_cost_by_project
      || (Array.isArray(val.series) && Array.isArray(val.dates))
      || Array.isArray(val.projects)
    );
  }

  function unpackColorArgs(bundleOrSource, projectId, fallbackRow) {
    if (isBundleOrList(bundleOrSource)) {
      const isRowArg = Boolean(projectId && typeof projectId === "object");
      return {
        source: bundleOrSource,
        pid: String(isRowArg ? (projectId.project_id ?? projectId.id ?? projectId.key ?? "") : (projectId ?? "")).trim(),
        row: isRowArg ? projectId : (fallbackRow && typeof fallbackRow === "object" ? fallbackRow : null),
      };
    }
    if (isBundleOrList(projectId)) {
      const isRowFirst = Boolean(bundleOrSource && typeof bundleOrSource === "object");
      return {
        source: projectId,
        pid: String(isRowFirst ? (bundleOrSource.project_id ?? bundleOrSource.id ?? bundleOrSource.key ?? "") : (bundleOrSource ?? "")).trim(),
        row: isRowFirst ? bundleOrSource : (fallbackRow && typeof fallbackRow === "object" ? fallbackRow : null),
      };
    }
    const isRowFirst = Boolean(bundleOrSource && typeof bundleOrSource === "object");
    const source = bundleOrSource === null ? null : (V9.state?.bundle || null);
    if (isRowFirst) {
      return { source, pid: String(bundleOrSource.project_id ?? bundleOrSource.id ?? bundleOrSource.key ?? "").trim(), row: bundleOrSource };
    }
    const hasSecondId = projectId !== undefined && typeof projectId !== "object";
    const rowObj = fallbackRow && typeof fallbackRow === "object" ? fallbackRow : (projectId && typeof projectId === "object" ? projectId : null);
    const pid = String((hasSecondId ? projectId : (rowObj?.project_id ?? bundleOrSource)) ?? "").trim();
    return { source, pid, row: rowObj };
  }

  const PALETTE_FALLBACKS = Object.freeze({
    fjord: Object.freeze({
      light: Object.freeze(["#355C7D", "#2E7D6B", "#6E4A8E", "#445394", "#5E7599", "#9A5B13", "#1F7478", "#9568A8", "#8C4A5E", "#4D7C5F"]),
      dark: Object.freeze(["#7FA5CC", "#64B59A", "#CBB2F0", "#8B93E0", "#9EB4D4", "#E6B35A", "#56BFB8", "#E8BCE6", "#E096A8", "#7FD19C"]),
    }),
    jade: Object.freeze({
      light: Object.freeze(["#047857", "#4D7C0F", "#701A75", "#4338CA", "#0D9488", "#B45309", "#0369A1", "#9333EA", "#BE185D", "#0F766E"]),
      dark: Object.freeze(["#34D399", "#A3E635", "#E879F9", "#818CF8", "#129D90", "#FB923C", "#38BDF8", "#C084FC", "#FB7185", "#60A5FA"]),
    }),
    telemetry: Object.freeze({
      light: Object.freeze(["#0072B2", "#008A64", "#5B4B8A", "#4338CA", "#D55E00", "#0084A8", "#882255", "#AA4499", "#6D28D9", "#3F6212"]),
      dark: Object.freeze(["#56B4E9", "#34D399", "#9B89D9", "#22D3EE", "#FB713A", "#E69F00", "#FDE047", "#E07AC7", "#F472B6", "#A3E635"]),
    }),
  });

  function activePaletteName() {
    const docPal = typeof document !== "undefined" ? (document.documentElement?.getAttribute?.("data-palette") || document.documentElement?.dataset?.palette) : "";
    return String(docPal || V9.state?.palette || "maritime").trim().toLowerCase() || "maritime";
  }

  function resolvePaletteSlotColor(slot, palName, dark) {
    const defaultPal = dark ? PROJECT_PALETTE_DARK : PROJECT_PALETTE_LIGHT;
    if (palName === "maritime") return defaultPal[slot];
    const entry = Object.hasOwn(PALETTE_FALLBACKS, palName) ? PALETTE_FALLBACKS[palName] : null;
    const fb = entry?.[dark ? "dark" : "light"] || defaultPal;
    const raw = typeof V9.cssVar === "function" ? V9.cssVar(`--v9-series-${slot}`, fb[slot]) : fb[slot];
    const col = safeCol(raw, fb[slot]);
    const sl = slateColor().toLowerCase();
    if (col.toLowerCase() !== sl) return col;
    return fb[slot].toLowerCase() !== sl ? fb[slot] : defaultPal[slot];
  }

  /** Resolve deterministic Top-10 project color (or Slate for Other/Unallocated/rank>=10). */
  function resolveProjectColor(bundleOrSource, projectId, fallbackRow) {
    const { source, pid, row } = unpackColorArgs(bundleOrSource, projectId, fallbackRow);
    if (isExcludedProject(pid, row)) return slateColor();
    const dark = isDarkTheme(), palName = activePaletteName();
    const rankMap = source ? resolveProjectRankMap(source) : new Map();
    if (rankMap.size > 0) {
      const rank = rankMap.get(pid);
      return rank != null && rank >= 0 && rank < 10 ? resolvePaletteSlotColor(rank, palName, dark) : slateColor();
    }
    const rawSlot = row && row.color_slot != null && row.color_slot !== "" ? Number(row.color_slot) : NaN;
    if (Number.isFinite(rawSlot)) {
      const slot = Math.trunc(rawSlot);
      return slot >= 0 && slot < 10 ? resolvePaletteSlotColor(slot, palName, dark) : slateColor();
    }
    return slateColor();
  }

  function sumSeriesPoints(series) {
    if (!series || !Array.isArray(series.data)) return 0;
    let sum = 0;
    for (let i = 0; i < series.data.length; i += 1) {
      const pt = series.data[i];
      const raw = pt && typeof pt === "object" && !Array.isArray(pt) ? pt.value : (Array.isArray(pt) ? pt[1] : pt);
      const n = Number(raw);
      if (Number.isFinite(n)) sum += n;
    }
    return sum;
  }

  /** Sort stacked bar series descending by window sum (largest at stack baseline) and preserve caller bar borders. */
  function sortStackedSeriesLargestAtBottom(seriesList, getTotalFn) {
    if (!Array.isArray(seriesList)) return [];
    const barEntries = [];
    const barIndices = [];
    for (let i = 0; i < seriesList.length; i += 1) {
      const s = seriesList[i];
      const isBar = Boolean(s && typeof s === "object" && (s.type === "bar" || (!s.type && s.stack != null)));
      if (!isBar) continue;
      const totRaw = typeof getTotalFn === "function" ? Number(getTotalFn(s)) : sumSeriesPoints(s);
      const total = Number.isFinite(totRaw) ? totRaw : 0;
      const itemStyle = Object.assign({}, s.itemStyle || {}, {
        borderWidth: s.itemStyle?.borderWidth !== undefined ? s.itemStyle.borderWidth : 0,
        borderColor: s.itemStyle?.borderColor !== undefined ? s.itemStyle.borderColor : "transparent",
      });
      barEntries.push({ idx: i, total, series: Object.assign({}, s, { itemStyle }) });
      barIndices.push(i);
    }
    barEntries.sort((a, b) => (b.total - a.total) || (a.idx - b.idx));
    const out = seriesList.slice();
    for (let k = 0; k < barIndices.length; k += 1) {
      out[barIndices[k]] = barEntries[k].series;
    }
    return out;
  }

  /** Scale base ECharts font size against root computed fontSize (16px baseline), floored at minPx. */
  function scaleFontPx(basePx, minPx) {
    const rootPx = parseFloat(typeof document !== "undefined" && document.documentElement && typeof getComputedStyle === "function" ? getComputedStyle(document.documentElement).fontSize : "") || 16;
    const floorPx = Number(minPx) || 11;
    const base = Number(basePx);
    return Math.max(floorPx, Math.round((Number.isFinite(base) ? base : floorPx) * (rootPx / 16)));
  }

  /** Read normalized active UI density token ("d2", "d3", "d4"), defaulting to "d2". */
  function resolveActiveDensity() {
    const rawDensity =
      root.AgyV9?.state?.density
      || (typeof document !== "undefined" && (document.documentElement?.getAttribute?.("data-density") || document.documentElement?.dataset?.density))
      || "d2";
    return String(rawDensity).trim().toLowerCase() || "d2";
  }

  /** Resolve stacked bar seam border style by active UI density (hairline in d2, borderless in d3/d4). */
  function resolveBarSeamStyle(seamCol) {
    const density = resolveActiveDensity();
    if (density === "d3" || density === "d4") {
      return { borderWidth: 0, borderColor: "transparent" };
    }
    return { borderWidth: 1, borderColor: seamCol };
  }

  /** Resolve stacked bar seam, gap, radius, and max-width style by active UI density (compact d3/d4 or >120 bins vs comfortable d2). */
  function resolveBarDensityStyle(seamCol, binCount, defaultMaxW = 28) {
    const density = resolveActiveDensity();
    const n = Number(binCount || 0);
    if (density === "d3" || density === "d4" || n > 120) {
      const barCategoryGap = n > 120 ? "0%" : n > 95 ? "6%" : "12%";
      return { borderColor: "transparent", borderWidth: 0, barCategoryGap, barGap: "0%", borderRadius: 0, barMaxWidth: null };
    }
    const maxW = Number(defaultMaxW);
    return {
      borderColor: seamCol,
      borderWidth: 1,
      barCategoryGap: n <= 36 ? "22%" : n <= 95 ? "16%" : "12%",
      barMaxWidth: maxW > 0 ? maxW : 28,
      borderRadius: n > 31 ? 0 : [1, 1, 0, 0],
    };
  }

  /** Render quiet bottom-blended card footer legend markup (.v9-table-footer-legend). */
  function renderTableFooterLegend(kind, metric, opts) {
    const o = opts && typeof opts === "object" ? opts : {};
    const mStr = typeof metric === "string" ? metric.trim().toLowerCase() : "";
    const isLegacy = Boolean(
      o.legacy === true || o.singleMetric === true || o.single_metric === true || o.opposing === false
      || o.mode === "legacy" || o.mode === "single" || o.mode === "single_metric"
      || mStr === "legacy" || mStr === "single" || mStr === "single_metric"
    );
    const swatchCol = safeCol(o.color, "var(--accent-primary, #2563EB)");
    const shareLbl = o.shareLabel ? String(o.shareLabel) : (o.spanTag ? `${String(o.spanTag).trim()} Share %` : "Period Share %");
    const item = (cls, lbl, inner = "") => `<span class="v9-lg-item"><span class="v9-lg-sw is-${cls}" aria-hidden="true">${inner}</span>${esc(lbl)}</span>`;
    const swatch = (lbl, op = 1) => `<span class="v9-lg-item"><span class="v9-lg-sw is-fill v9-lg-swatch" style="background:${esc(swatchCol)}${op < 1 ? `;opacity:${op}` : ""}" aria-hidden="true"></span>${esc(lbl)}</span>`;
    const hintSplit = (full, short) => `<span class="v9-lg-hint"><span class="v9-lg-full">${esc(full)}</span><span class="v9-lg-short">${esc(short)}</span></span>`;
    const oppKinds = kind === "models" || kind === "subagents" || kind === "projects" || kind === "sessions" || kind === "billing_models" || kind === "daily_cost_models" || kind === "model_breakdown";
    let body = "";
    if (!isLegacy && (oppKinds || o.opposing === true)) {
      const oppBase = `${item("tps-fill", "Window Tok / Step")}${item("cal-avg", "Overall Avg")}${item("cal5h", "5h caret", CALIPER_5H_SVG)}${item("cal7d", "7d caret", CALIPER_7D_SVG)}`;
      if (kind === "billing_models" || kind === "daily_cost_models") body = `${oppBase}${hintSplit("Cost = Metered API \u00b7 Value = Market \u00b7 Tap to solo", "API \u00b7 Market \u00b7 Tap to solo")}`;
      else if (kind === "subagents") body = `${oppBase}<span class="v9-lg-hint">Tap row to solo \u00b7 Avg / run</span>`;
      else if (kind === "sessions") body = `${oppBase}<span class="v9-lg-hint">Tap row to inspect</span>`;
      else if (kind === "model_breakdown") body = oppBase;
      else body = `${oppBase}<span class="v9-lg-hint">Tap row to solo</span>`;
    } else if (kind === "models") {
      body = `${swatch(shareLbl)}${item("avg", "Active Avg / Guide")}${item("cal5h", "5h share", CALIPER_5H_SVG)}${item("cal7d", "7d share", CALIPER_7D_SVG)}<span class="v9-lg-hint">Tap row to solo</span>`;
    } else if (kind === "subagents") {
      body = `${item("cal5h", "5h share", CALIPER_5H_SVG)}${item("cal7d", "7d share", CALIPER_7D_SVG)}<span class="v9-lg-hint">Avg / run per dispatch</span>`;
    } else if (kind === "projects") {
      body = `${item("cal5h", "5h share", CALIPER_5H_SVG)}${item("cal7d", "7d share", CALIPER_7D_SVG)}<span class="v9-lg-hint">Click project to inspect</span>`;
    } else if (kind === "sessions") {
      body = mStr === "steps" ? `${swatch("Session steps")}${item("avg", "320 clean seam")}${item("cal5h", "700 rollover limit", CALIPER_5H_SVG)}` : `${swatch("Session total")}${item("avg", "Project avg")}${item("cal5h", "Last 24h", CALIPER_5H_SVG)}`;
    } else if (kind === "billing_projects") {
      body = `${item("cal5h", "5h market share", CALIPER_5H_SVG)}${item("cal7d", "7d market share", CALIPER_7D_SVG)}${hintSplit("Click project for client billing", "Tap project for billing")}`;
    } else if (kind === "billing_models" || kind === "daily_cost_models") {
      body = `${swatch("Market Share")}${item("cal5h", "5h", CALIPER_5H_SVG)}${item("cal7d", "7d", CALIPER_7D_SVG)}${hintSplit("Cost = Metered API only \u00b7 Value = Market Value (IDE + API)", "Metered API \u00b7 Value = Market Value")}`;
    } else if (kind === "model_breakdown") {
      body = `${swatch(shareLbl)}${item("cal5h", "5h share", CALIPER_5H_SVG)}${item("cal7d", "7d share", CALIPER_7D_SVG)}`;
    }
    return body ? `<div class="v9-table-footer-legend" role="note" aria-label="Table bar key">${body}</div>` : "";
  }

  const MODEL_LABEL_RULES = [
    [/^orchestrator[\s_.-]*\(?neon\)?$/i, "Orchestrator (Neon)"],
    [/^orchestrator[\s_.-]*\(?carbon\)?$/i, "Orchestrator (Carbon)"],
    [/^(?:gemini[\s_.-]*pro[\s_.-]*)?orchestrator$/i, "Orchestrator"],
    [/^(?:gemini[\s_.-]*(?:4[\s_.-]*)?)?helium(?:[\s_.-]*(?:4|low|medium|high|xhigh))?$|^(?:model[\s_.-]*placeholder[\s_.-]*)?m55[6-9]$/i, "Gemini Helium"],
    [/^(?:gemini[\s_.-]*)?nano[\s_.-]*banana(?:[\s_.-]*3)?$/i, "Nano Banana 3"],
    [/^(?:gemini[\s_.-]*4[\s_.-]*)?hydrogen(?:\s*4)?$/i, "Gemini 4 Hydrogen"],
    [/^(?:gemini[\s_.-]*4[\s_.-]*)?carbon(?:\s*4)?$/i, "Gemini 4 Carbon"],
    [/^(?:gemini[\s_.-]*4[\s_.-]*)?neon(?:\s*4)?$/i, "Gemini 4 Neon"],
    [/^(?:gemini[\s_.-]*4[\s_.-]*)?argon(?:\s*(?:4|pro))?$/i, "Gemini 4 Argon"],
    [/^(?:gemini[\s_.-]*3[\s_.-]*8[\s_.-]*flash|flash[\s_.-]*3[\s_.-]*8|flash)$/i, "Gemini 3.8 Flash"],
    [/^(?:claude[\s_.-]*)?(?:sonnet[\s_.-]*5[\s_.-]*5|5[\s_.-]*5[\s_.-]*sonnet|sonnet)$/i, "Claude Sonnet 5.5"],
    [/^(?:claude[\s_.-]*)?(?:opus[\s_.-]*5[\s_.-]*5|5[\s_.-]*5[\s_.-]*opus|opus)$/i, "Claude Opus 5.5"],
    [/^(?:gpt[\s_.-]*oss(?:[\s_.-]*120b)?|gpt[\s_.-]*120b)$/i, "GPT-OSS 120B"],
  ];

  /** Normalize short or inherited model labels into canonical full model names. */
  function normalizeModelLabel(raw) {
    const src = raw && typeof raw === "object" ? (raw.label || raw.short_label || raw.model_key || raw.key || "") : raw;
    const cleaned = String(src == null ? "" : src)
      .replace(/\s*\((?:inherit|inherited)\)\s*/gi, " ")
      .replace(/\s+/g, " ")
      .trim();
    if (!cleaned) return "";
    for (let i = 0; i < MODEL_LABEL_RULES.length; i += 1) {
      if (MODEL_LABEL_RULES[i][0].test(cleaned)) return MODEL_LABEL_RULES[i][1];
    }
    return cleaned;
  }

  function scanBacktickPairs(str) {
    const re = /`+/g;
    const runs = [];
    let m;
    while ((m = re.exec(str)) !== null) {
      runs.push({ start: m.index, end: m.index + m[0].length, len: m[0].length });
    }
    const pairs = [];
    let i = 0;
    while (i < runs.length) {
      const open = runs[i];
      let matchIdx = -1;
      let emptyCloseIdx = -1;
      for (let j = i + 1; j < runs.length; j += 1) {
        if (runs[j].len === open.len) {
          if (str.slice(open.end, runs[j].start).trim().length > 0) matchIdx = j;
          else emptyCloseIdx = j;
          break;
        }
      }
      if (matchIdx !== -1) {
        const close = runs[matchIdx];
        pairs.push({ openStart: open.start, openEnd: open.end, closeStart: close.start, closeEnd: close.end });
        i = matchIdx + 1;
      } else if (emptyCloseIdx !== -1) {
        i = emptyCloseIdx + 1;
      } else {
        i += 1;
      }
    }
    return { runs, pairs };
  }

  /** Strip unpaired or empty backtick runs while preserving paired inline-code delimiters. */
  function stripUnpairedBackticks(raw) {
    const src = String(raw == null ? "" : raw);
    if (!src.includes("`")) return src;
    const { runs, pairs } = scanBacktickPairs(src);
    if (!runs.length) return src;
    const unmatched = runs.filter((r) => !pairs.some((p) => r.start >= p.openStart && r.end <= p.closeEnd));
    if (!unmatched.length) return src;
    let out = "";
    let cursor = 0;
    for (let i = 0; i < unmatched.length; i += 1) {
      const r = unmatched[i];
      out += src.slice(cursor, r.start);
      cursor = out.endsWith(" ") && src[r.end] === " " ? r.end + 1 : r.end;
    }
    out += src.slice(cursor);
    return out.trim();
  }

  /** Strip unpaired backticks and unwrap paired inline-code delimiters into clean plain text. */
  function cleanInlineCodeText(raw) {
    const stripped = stripUnpairedBackticks(raw);
    if (!stripped) return "";
    if (!stripped.includes("`")) return stripped.replace(/\s+/g, " ").trim();
    const { pairs } = scanBacktickPairs(stripped);
    let out = "";
    let cursor = 0;
    for (let i = 0; i < pairs.length; i += 1) {
      const p = pairs[i];
      out += stripped.slice(cursor, p.openStart);
      out += stripped.slice(p.openEnd, p.closeStart).replace(/`+/g, "").trim();
      cursor = p.closeEnd;
    }
    out += stripped.slice(cursor);
    return out.replace(/`+/g, "").replace(/\s+/g, " ").trim();
  }

  /** Format paired inline code (`...` / ``...``) and bold (**...**) into safe escaped HTML. */
  function formatInlineCodeHtml(raw, codeClass = "v9-about-code") {
    const cleaned = stripUnpairedBackticks(raw);
    if (!cleaned) return "";
    const cls = esc(codeClass == null ? "v9-about-code" : codeClass);
    const { pairs } = cleaned.includes("`") ? scanBacktickPairs(cleaned) : { pairs: [] };
    const tokens = [];
    let stashed = "";
    let cursor = 0;
    for (let i = 0; i < pairs.length; i += 1) {
      const p = pairs[i];
      stashed += cleaned.slice(cursor, p.openStart);
      const inner = cleaned.slice(p.openEnd, p.closeStart).trim();
      const idx = tokens.length;
      tokens.push(`<code class="${cls}">${esc(inner)}</code>`);
      stashed += `\uE000V9C${idx}\uE001`;
      cursor = p.closeEnd;
    }
    stashed += cleaned.slice(cursor);
    let html = esc(stashed);
    html = html.replace(/\*\*([\s\S]+?)\*\*/g, (_m, inner) => (inner.trim() ? `<strong>${inner}</strong>` : ""));
    html = html.replace(/\*\*/g, "");
    if (tokens.length) {
      html = html.replace(/\uE000V9C(\d+)\uE001/g, (_m, idx) => tokens[Number(idx)] || "");
    }
    return html;
  }

  const PULSE_SHADOW_CSS = [
    "code.v9-about-code { padding: 0.06rem 0.28rem; border: 1px solid var(--_border-hairline, #CBD5E1); border-radius: 3px; background: var(--_bg-elevated, #F8FAFC); color: var(--_text-primary, inherit); font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace; font-size: 0.9em; font-weight: 500; overflow-wrap: anywhere; word-break: break-word; box-decoration-break: clone; -webkit-box-decoration-break: clone; }",
    "@media (forced-colors: active) { code.v9-about-code { border-color: CanvasText; } }",
  ].join("\n");

  /** Format paired inline-code backticks and **bold** inside an open ShadowRoot once per node. */
  function enhanceShadowCode(shadowRoot, selector = ".pulse-title, .pulse-summary", codeClass = "v9-about-code") {
    if (!shadowRoot || typeof shadowRoot.querySelectorAll !== "function") return 0;
    if (typeof shadowRoot.querySelector === "function" && !shadowRoot.querySelector('style[data-v9-pulse-code="1"]')) {
      const doc = shadowRoot.ownerDocument || (typeof document !== "undefined" ? document : null);
      if (doc && typeof doc.createElement === "function" && typeof shadowRoot.appendChild === "function") {
        const style = doc.createElement("style");
        if (typeof style.setAttribute === "function") style.setAttribute("data-v9-pulse-code", "1");
        else if (style.dataset) style.dataset.v9PulseCode = "1";
        style.textContent = PULSE_SHADOW_CSS;
        shadowRoot.appendChild(style);
      }
    }
    const nodes = shadowRoot.querySelectorAll(selector || ".pulse-title, .pulse-summary");
    let updated = 0;
    for (let i = 0; i < nodes.length; i += 1) {
      const node = nodes[i];
      if (!node || node.dataset?.v9CodeDone === "1") continue;
      const raw = String(node.textContent || "");
      if (node.dataset) node.dataset.v9CodeDone = "1";
      if (raw.includes("`") || raw.includes("**")) {
        const nextHtml = formatInlineCodeHtml(raw, codeClass);
        if (nextHtml && nextHtml !== esc(raw)) {
          node.innerHTML = nextHtml;
          updated += 1;
        }
      }
    }
    return updated;
  }

  V9.UiShared = {
    PROJECT_PALETTE_LIGHT,
    PROJECT_PALETTE_DARK,
    resolveProjectColor,
    resolveProjectRankMap,
    slateColor,
    sortStackedSeriesLargestAtBottom,
    scaleFontPx,
    resolveBarSeamStyle,
    resolveBarDensityStyle,
    renderTableFooterLegend,
    normalizeModelLabel,
    stripUnpairedBackticks,
    cleanInlineCodeText,
    formatInlineCodeHtml,
    enhanceShadowCode,
  };
})(typeof globalThis !== "undefined" ? globalThis : (typeof window !== "undefined" ? window : {}));
