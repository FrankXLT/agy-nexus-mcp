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
  const VALID_COL_RE = /^(#[0-9a-fA-F]{3,8}|var\(--[a-zA-Z0-9_-]+\)|rgba?\([0-9.,\s%]+\)|hsl\([0-9.,\s%]+\))$/;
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

  /** Resolve deterministic Top-10 project color (or Slate for Other/Unallocated/rank>=10). */
  function resolveProjectColor(bundleOrSource, projectId, fallbackRow) {
    const { source, pid, row } = unpackColorArgs(bundleOrSource, projectId, fallbackRow);
    if (isExcludedProject(pid, row)) return slateColor();
    const palette = isDarkTheme() ? PROJECT_PALETTE_DARK : PROJECT_PALETTE_LIGHT;
    const rankMap = source ? resolveProjectRankMap(source) : new Map();
    if (rankMap.size > 0) {
      const rank = rankMap.get(pid);
      return rank != null && rank >= 0 && rank < 10 ? palette[rank] : slateColor();
    }
    const rawSlot = row && row.color_slot != null && row.color_slot !== "" ? Number(row.color_slot) : NaN;
    if (Number.isFinite(rawSlot)) {
      const slot = Math.trunc(rawSlot);
      return slot >= 0 && slot < 10 ? palette[slot] : slateColor();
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

  /** Sort stacked bar series descending by window sum (largest at stack baseline) and strip bar borders. */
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
      const itemStyle = Object.assign({}, s.itemStyle || {}, { borderWidth: 0, borderColor: "transparent" });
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

  /** Render quiet bottom-blended card footer legend markup (.v9-table-footer-legend). */
  function renderTableFooterLegend(kind, _metric, opts) {
    const o = opts && typeof opts === "object" ? opts : {};
    const swatchCol = safeCol(o.color, "var(--accent-primary, #2563EB)");
    const shareLbl = o.shareLabel ? String(o.shareLabel) : (o.spanTag ? `${String(o.spanTag).trim()} Share %` : "Period Share %");
    const item = (cls, lbl, inner = "") => `<span class="v9-lg-item"><span class="v9-lg-sw is-${cls}">${inner}</span>${esc(lbl)}</span>`;
    const swatch = (lbl) => `<span class="v9-lg-item"><span class="v9-lg-sw is-fill v9-lg-swatch" style="background:${esc(swatchCol)}"></span>${esc(lbl)}</span>`;
    let body = "";
    if (kind === "models") {
      body = `${swatch(shareLbl)}${item("avg", "Active Avg / Guide")}${item("cal5h", "5h share", CALIPER_5H_SVG)}${item("cal7d", "7d share", CALIPER_7D_SVG)}<span class="v9-lg-hint">Tap row to solo</span>`;
    } else if (kind === "subagents") {
      body = `${item("cal5h", "5h share", CALIPER_5H_SVG)}${item("cal7d", "7d share", CALIPER_7D_SVG)}<span class="v9-lg-hint">Avg / run per dispatch</span>`;
    } else if (kind === "projects") {
      body = `${item("cal5h", "5h share", CALIPER_5H_SVG)}${item("cal7d", "7d share", CALIPER_7D_SVG)}<span class="v9-lg-hint">Click project to inspect</span>`;
    } else if (kind === "billing_projects") {
      body = `${item("cal5h", "5h cost share", CALIPER_5H_SVG)}${item("cal7d", "7d cost share", CALIPER_7D_SVG)}<span class="v9-lg-hint">Click project for client billing</span>`;
    } else if (kind === "billing_models") {
      body = `${swatch("Cost share")}${item("cal5h", "5h", CALIPER_5H_SVG)}${item("cal7d", "7d", CALIPER_7D_SVG)}<span class="v9-lg-hint">Cost = Direct API only \u00b7 Value = IDE + API</span>`;
    } else if (kind === "model_breakdown") {
      body = `${swatch(shareLbl)}${item("cal5h", "5h share", CALIPER_5H_SVG)}${item("cal7d", "7d share", CALIPER_7D_SVG)}`;
    }
    return body ? `<div class="v9-table-footer-legend" role="note" aria-label="Table bar key">${body}</div>` : "";
  }

  const MODEL_LABEL_RULES = [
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

  V9.UiShared = {
    PROJECT_PALETTE_LIGHT,
    PROJECT_PALETTE_DARK,
    resolveProjectColor,
    resolveProjectRankMap,
    slateColor,
    sortStackedSeriesLargestAtBottom,
    renderTableFooterLegend,
    normalizeModelLabel,
  };
})(typeof globalThis !== "undefined" ? globalThis : (typeof window !== "undefined" ? window : {}));
