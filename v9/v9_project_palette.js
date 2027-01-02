/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 -- Top-10 Most-Recent Project Palette, Card-Blended Grayscale & Entity Tab Icons */
((global) => {
  "use strict";
  const root = global && global.window ? global.window : global;
  const V9 = (root.AgyV9 = root.AgyV9 || root.V9 || {});
  if (!root.V9) root.V9 = V9;

  const SVG_NS = "http://www.w3.org/2000/svg";
  const TOP_COLOR_LIMIT = 10;
  const FALLBACK_LIGHT = Object.freeze(["#2563EB", "#0D9488", "#4F46E5", "#D97706", "#E11D48", "#7C3AED", "#059669", "#0284C7", "#EA580C", "#C026D3"]);
  const FALLBACK_DARK = Object.freeze(["#60A5FA", "#2DD4BF", "#818CF8", "#FBBF24", "#FB7185", "#A78BFA", "#34D399", "#38BDF8", "#FB923C", "#E879F9"]);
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

  const GRAY_BASE_DARK = Object.freeze({ r: 0x7b, g: 0x84, b: 0x94 }); // #7B8494
  const GRAY_BASE_LIGHT = Object.freeze({ r: 0x6e, g: 0x77, b: 0x85 }); // #6E7785
  const SURFACE_FB_DARK = Object.freeze({ r: 0x18, g: 0x1b, b: 0x20 });
  const SURFACE_FB_LIGHT = Object.freeze({ r: 0xff, g: 0xff, b: 0xff });
  const ESC_MAP = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" };
  const esc = (s) => (typeof V9.escHtml === "function" ? V9.escHtml(s) : String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ESC_MAP[c]));
  const VALID_COL_RE = /^(#[0-9a-fA-F]{3,8}|var\(--[a-zA-Z0-9_-]+(?:\s*,\s*(?:#[0-9a-fA-F]{3,8}|var\(--[a-zA-Z0-9_-]+\)|rgba?\([0-9.,\s%]+\)|hsla?\([0-9.,\s%]+\)))?\)|rgba?\([0-9.,\s%]+\)|hsla?\([0-9.,\s%]+\))$/;
  const OTHER_IDS = new Set(["__other__", "__other_projects__", "__other_sessions__", "__idle__"]);
  const UNATTRIBUTED_RE = new RegExp("(^|[:_\\s-])(?:un" + "assigned|un" + "attributed)($|[:_\\s-])|outside[\\s_-]of[\\s_-]project|^__other|^idle$", "i");
  const REL_AGE_RE = /^\s*(\d+(?:\.\d+)?)\s*(s|sec|secs|m|min|mins|h|hr|hrs|d|day|days|w|wk|wks|mo|mon|y|yr|yrs)(?:\s+ago)?\s*$/i;
  const UNIT_SECONDS = Object.freeze({
    s: 1, sec: 1, secs: 1, m: 60, min: 60, mins: 60, h: 3600, hr: 3600, hrs: 3600,
    d: 86400, day: 86400, days: 86400, w: 604800, wk: 604800, wks: 604800,
    mo: 2592000, mon: 2592000, y: 31536000, yr: 31536000, yrs: 31536000,
  });

  const FOLDER_TREE_SHAPES = Object.freeze([
    Object.freeze({ tag: "path", attrs: Object.freeze({ d: "M2 3.2C2 2.54 2.54 2 3.2 2H6.1L7.3 3.4H12.3C12.96 3.4 13.5 3.94 13.5 4.6V7.5C13.5 8.16 12.96 8.7 12.3 8.7H3.2C2.54 8.7 2 8.16 2 7.5V3.2Z" }) }),
    Object.freeze({ tag: "path", attrs: Object.freeze({ d: "M4.8 8.7V11.8C4.8 12.35 5.25 12.8 5.8 12.8H9.2" }) }),
    Object.freeze({ tag: "rect", attrs: Object.freeze({ x: "9.3", y: "10.9", width: "4", height: "3.4", rx: "0.9" }) }),
  ]);
  const ENTITY_ICON_PATHS = Object.freeze({
    models: Object.freeze([
      Object.freeze({ tag: "rect", attrs: Object.freeze({ x: "4", y: "4", width: "8", height: "8", rx: "1.6" }) }),
      Object.freeze({ tag: "rect", attrs: Object.freeze({ x: "6.5", y: "6.5", width: "3", height: "3", rx: "0.5" }) }),
      Object.freeze({ tag: "path", attrs: Object.freeze({ d: "M6.2 4V1.8M9.8 4V1.8M6.2 12V14.2M9.8 12V14.2M4 6.2H1.8M4 9.8H1.8M12 6.2H14.2M12 9.8H14.2" }) }),
    ]),
    subagents: Object.freeze([
      Object.freeze({ tag: "path", attrs: Object.freeze({ d: "M8 6.1V4.3M6.7 8.9L4.4 10.9M9.3 8.9L11.6 10.9" }) }),
      Object.freeze({ tag: "circle", attrs: Object.freeze({ cx: "8", cy: "7.8", r: "1.7", fill: "currentColor", stroke: "none" }) }),
      Object.freeze({ tag: "circle", attrs: Object.freeze({ cx: "8", cy: "2.7", r: "1.6" }) }),
      Object.freeze({ tag: "circle", attrs: Object.freeze({ cx: "3.2", cy: "11.9", r: "1.6" }) }),
      Object.freeze({ tag: "circle", attrs: Object.freeze({ cx: "12.8", cy: "11.9", r: "1.6" }) }),
    ]),
    projects: FOLDER_TREE_SHAPES,
    sessions: FOLDER_TREE_SHAPES,
  });

  const clampByte = (n) => Math.max(0, Math.min(255, Math.round(n)));
  const toHexByte = (n) => clampByte(n).toString(16).padStart(2, "0");

  function isDarkTheme() {
    const docEl = typeof document !== "undefined" ? document.documentElement : null;
    const raw = (docEl && (docEl.dataset?.theme || docEl.getAttribute?.("data-theme"))) || V9.state?.theme || "";
    const th = String(raw).trim().toLowerCase();
    return th.startsWith("dark") || th === "obsidian";
  }

  function activePaletteName() {
    const docEl = typeof document !== "undefined" ? document.documentElement : null;
    const raw = (docEl && (docEl.getAttribute?.("data-palette") || docEl.dataset?.palette)) || V9.state?.palette || "maritime";
    return String(raw).trim().toLowerCase() || "maritime";
  }

  function readCssVar(name, fallback) {
    if (typeof V9.cssVar === "function") {
      const v = V9.cssVar(name, fallback);
      if (v) return String(v).trim();
    }
    if (typeof document !== "undefined" && typeof getComputedStyle === "function" && document.documentElement) {
      const v = getComputedStyle(document.documentElement).getPropertyValue(name);
      if (v && v.trim()) return v.trim();
    }
    return fallback || "";
  }

  function maritimeSwatches(dark) {
    const list = dark ? V9.UiShared?.PROJECT_PALETTE_DARK : V9.UiShared?.PROJECT_PALETTE_LIGHT;
    return Array.isArray(list) && list.length >= TOP_COLOR_LIMIT ? list : (dark ? FALLBACK_DARK : FALLBACK_LIGHT);
  }

  function resolvePaletteSlotColor(slot, palName, dark) {
    const defPal = maritimeSwatches(dark);
    if (palName === "maritime") return defPal[slot];
    const fb = (Object.hasOwn(PALETTE_FALLBACKS, palName) ? PALETTE_FALLBACKS[palName][dark ? "dark" : "light"] : null) || defPal;
    const raw = readCssVar(`--v9-series-${slot}`, fb[slot]);
    return VALID_COL_RE.test(raw) ? raw : fb[slot];
  }

  function parseCssColorToRgb(str) {
    if (typeof str !== "string") return null;
    const s = str.trim();
    if (/^#[0-9a-fA-F]{3,8}$/.test(s)) {
      const h = s.slice(1);
      if (h.length === 3 || h.length === 4) {
        return { r: parseInt(h[0] + h[0], 16), g: parseInt(h[1] + h[1], 16), b: parseInt(h[2] + h[2], 16) };
      }
      if (h.length === 6 || h.length === 8) {
        return { r: parseInt(h.slice(0, 2), 16), g: parseInt(h.slice(2, 4), 16), b: parseInt(h.slice(4, 6), 16) };
      }
      return null;
    }
    const m = s.match(/^rgba?\(\s*([0-9.]+)\s*[,\s]\s*([0-9.]+)\s*[,\s]\s*([0-9.]+)(?:\s*[,/]\s*[0-9.%]+)?\s*\)$/i);
    return m ? { r: clampByte(Number(m[1])), g: clampByte(Number(m[2])), b: clampByte(Number(m[3])) } : null;
  }

  /** Blend neutral cool-slate gray toward card --bg-surface for rank >= 10 or rollup/unmapped rows. */
  function grayscaleColor(surfaceOverride, rank) {
    const dark = isDarkTheme();
    const base = dark ? GRAY_BASE_DARK : GRAY_BASE_LIGHT;
    const ov = typeof surfaceOverride === "string" ? surfaceOverride.trim() : "";
    const varMatch = ov.match(/^var\(\s*(--[a-zA-Z0-9_-]+)/);
    const rawSurface = ov ? (varMatch ? readCssVar(varMatch[1], "") : ov) : readCssVar("--bg-surface", "");
    const surf = parseCssColorToRgb(rawSurface) || (dark ? SURFACE_FB_DARK : SURFACE_FB_LIGHT);
    const baseWeight = dark ? 0.56 : 0.50;
    const numRank = Number(rank);
    const rankStep = Number.isFinite(numRank) && numRank > TOP_COLOR_LIMIT ? Math.min(0.12, (Math.trunc(numRank) - TOP_COLOR_LIMIT) * 0.02) : 0;
    const weight = Math.max(dark ? 0.42 : 0.38, Math.min(dark ? 0.72 : 0.68, baseWeight + rankStep));
    const keep = 1 - weight;
    return `#${toHexByte(base.r * keep + surf.r * weight)}${toHexByte(base.g * keep + surf.g * weight)}${toHexByte(base.b * keep + surf.b * weight)}`.toUpperCase();
  }

  function isGrayscaleRank(rank) {
    return typeof rank !== "number" || !Number.isFinite(rank) || rank < 0 || rank >= TOP_COLOR_LIMIT;
  }

  function isExcludedProject(pid, row) {
    if (!pid || OTHER_IDS.has(pid)) return true;
    if (row && typeof row === "object") {
      if (row.is_rollup === true || row.is_other === true || row.is_idle === true || Number(row.color_slot) === -1) return true;
    }
    const label = row && typeof row === "object" ? `${pid} ${row.project_name || row.name || row.label || ""}` : pid;
    return UNATTRIBUTED_RE.test(label);
  }

  function normalizeEpochSeconds(val) {
    if (val == null || val === "" || typeof val === "boolean") return 0;
    if (typeof val === "number") return Number.isFinite(val) && val > 0 ? (val > 1e12 ? val / 1000 : val) : 0;
    if (typeof val === "string") {
      const t = val.trim();
      if (!t) return 0;
      const n = Number(t);
      if (Number.isFinite(n) && n > 0) return n > 1e12 ? n / 1000 : n;
      const parsed = Date.parse(t);
      return Number.isFinite(parsed) && parsed > 0 ? parsed / 1000 : 0;
    }
    return 0;
  }

  function parseRelativeAgeSeconds(val) {
    if (typeof val !== "string") return null;
    const s = val.trim().toLowerCase();
    if (!s) return null;
    if (s === "now" || s === "just now") return 0;
    const m = s.match(REL_AGE_RE);
    if (!m) return null;
    const unit = UNIT_SECONDS[m[2].toLowerCase()];
    const qty = Number(m[1]);
    return unit && Number.isFinite(qty) && qty >= 0 ? qty * unit : null;
  }

  function fallbackTimestamp(row) {
    if (!row || typeof row !== "object") return -Infinity;
    const ageSec = parseRelativeAgeSeconds(row.relative_age);
    if (ageSec !== null) return ageSec <= 18000 ? 2e6 - ageSec : (ageSec <= 604800 ? 1e6 - ageSec : -ageSec);
    if (Number(row.last_5h?.steps) > 0) return 2e6;
    if (Number(row.last_7d?.steps) > 0) return 1e6;
    return -Infinity;
  }

  function rowStepsOrRuns(row) {
    if (!row || typeof row !== "object") return 0;
    const vals = [row.total_steps, row.steps, row.runs, row.run_count, row.count, row.last_7d?.steps, row.last_5h?.steps, row.all_time?.steps];
    let best = 0;
    for (let i = 0; i < vals.length; i += 1) {
      const n = Number(vals[i]);
      if (Number.isFinite(n) && n > best) best = n;
    }
    return best;
  }

  function indexRunTimestamps(bundle) {
    const map = new Map();
    const sp = bundle?.speed_first_pass;
    if (sp?.scatter_mode === "individual" && Array.isArray(sp.scatter_runs) && Array.isArray(sp.scatter_tables?.p)) {
      const hasCols = Array.isArray(sp.scatter_cols);
      const ciP = hasCols ? sp.scatter_cols.indexOf("p") : 17;
      const ciTs = hasCols ? sp.scatter_cols.indexOf("ts") : 4;
      if (ciP < 0 || ciTs < 0) return map;
      const tblP = sp.scatter_tables.p;
      const sRuns = sp.scatter_runs;
      for (let i = 0; i < sRuns.length; i += 1) {
        const row = sRuns[i];
        if (!Array.isArray(row)) continue;
        const rawP = row[ciP];
        const valP = typeof rawP === "number" ? (rawP >= 0 && rawP < tblP.length ? tblP[rawP] : "") : rawP;
        const pid = typeof valP === "string" ? valP.trim() : "";
        if (!pid) continue;
        const ts = normalizeEpochSeconds(row[ciTs]);
        if (ts > 0 && ts > (map.get(pid) || 0)) map.set(pid, ts);
      }
      return map;
    }
    const runs = sp?.project_runs;
    if (!Array.isArray(runs)) return map;
    for (let i = 0; i < runs.length; i += 1) {
      const r = runs[i];
      if (!r || typeof r !== "object") continue;
      const pid = String(r.p ?? r.project_id ?? "").trim();
      const ts = pid ? normalizeEpochSeconds(r.ts ?? r.last_ts ?? r.t) : 0;
      if (ts > 0 && ts > (map.get(pid) || 0)) map.set(pid, ts);
    }
    return map;
  }

  function collectSourceRows(bundle, extraRows) {
    const out = [];
    const ph = bundle?.project_hierarchy;
    if (Array.isArray(ph?.top_projects)) out.push(...ph.top_projects);
    if (Array.isArray(ph?.other_projects)) out.push(...ph.other_projects);
    else if (Array.isArray(ph?.other_projects?.projects)) out.push(...ph.other_projects.projects);
    const byProj = bundle?.speed_first_pass?.by_project;
    if (Array.isArray(byProj)) {
      out.push(...byProj);
    } else if (byProj && typeof byProj === "object") {
      Object.keys(byProj).forEach((k) => {
        const v = byProj[k];
        if (v && typeof v === "object") out.push(v.project_id || v.id ? v : Object.assign({ project_id: k }, v));
      });
    }
    if (Array.isArray(extraRows)) out.push(...extraRows);
    return out;
  }

  /** Gather, deduplicate, and recency-sort active non-rollup/non-idle/non-unmapped projects. */
  function extractProjectEntries(bundle, extraRows) {
    const src = bundle && typeof bundle === "object" ? bundle : null;
    const rows = collectSourceRows(src, extraRows);
    const runTsMap = indexRunTimestamps(src);
    const projLastMap = src?.difficulty_workload?.project_last_ts;
    const byId = new Map();

    for (let i = 0; i < rows.length; i += 1) {
      const item = rows[i];
      const isObj = Boolean(item && typeof item === "object");
      const pid = String(isObj ? (item.project_id ?? item.id ?? item.key ?? item.p ?? "") : (item ?? "")).trim();
      if (isExcludedProject(pid, isObj ? item : null)) continue;

      const explicitTs = isObj ? Math.max(normalizeEpochSeconds(item.last_updated_ts), normalizeEpochSeconds(item.last_ts), normalizeEpochSeconds(item.last_active_ts)) : 0;
      const mapTs = projLastMap && typeof projLastMap === "object" ? normalizeEpochSeconds(projLastMap[pid]) : 0;
      const numericTs = Math.max(explicitTs, mapTs, runTsMap.get(pid) || 0);
      const fbTs = numericTs > 0 ? -Infinity : fallbackTimestamp(isObj ? item : null);
      const stepsOrRuns = isObj ? rowStepsOrRuns(item) : 0;
      const prev = byId.get(pid);

      if (!prev) {
        byId.set(pid, {
          project_id: pid,
          label: isObj ? String(item.project_name || item.name || item.label || pid) : pid,
          numericTs, fbTs, ts: numericTs > 0 ? numericTs : fbTs,
          hasNumericTs: numericTs > 0, stepsOrRuns, row: isObj ? item : null,
        });
      } else {
        if (numericTs > prev.numericTs) { prev.numericTs = numericTs; prev.hasNumericTs = true; }
        if (fbTs > prev.fbTs) prev.fbTs = fbTs;
        prev.ts = prev.numericTs > 0 ? prev.numericTs : prev.fbTs;
        if (stepsOrRuns > prev.stepsOrRuns) prev.stepsOrRuns = stepsOrRuns;
        if (!prev.row && isObj) prev.row = item;
      }
    }

    return Array.from(byId.values()).sort((a, b) => {
      if (a.ts !== b.ts) return b.ts > a.ts ? 1 : -1;
      if (a.stepsOrRuns !== b.stepsOrRuns) return b.stepsOrRuns - a.stepsOrRuns;
      return a.project_id === b.project_id ? 0 : (a.project_id < b.project_id ? -1 : 1);
    });
  }

  function rankProjects(bundle, extraRows) {
    const entries = extractProjectEntries(bundle, extraRows);
    const map = new Map();
    for (let i = 0; i < entries.length; i += 1) map.set(entries[i].project_id, i);
    return map;
  }

  function getProjectRank(bundle, projectId, extraRows) {
    const pid = String(projectId == null ? "" : projectId).trim();
    if (!pid || OTHER_IDS.has(pid) || UNATTRIBUTED_RE.test(pid)) return -1;
    const rankMap = rankProjects(bundle, extraRows);
    return rankMap.has(pid) ? rankMap.get(pid) : -1;
  }

  /** Resolve chromatic swatch for Top-10 most-recent projects, or calm card-blended gray for rank >= 10 / rollup. */
  function resolveProjectColor(bundleOrSource, projectId, optionsOrRow, extraRowsArg) {
    const isRowObj = Boolean(projectId && typeof projectId === "object");
    const pid = String(isRowObj ? (projectId.project_id ?? projectId.id ?? projectId.key ?? projectId.p ?? "") : (projectId ?? "")).trim();
    const opts = optionsOrRow && typeof optionsOrRow === "object" ? optionsOrRow : {};
    const row = isRowObj ? projectId : (opts.row && typeof opts.row === "object" ? opts.row : opts);
    const source = bundleOrSource === null ? null : (bundleOrSource && typeof bundleOrSource === "object" ? bundleOrSource : (V9.state?.bundle || null));
    const surfaceOverride = opts.surfaceOverride;
    if (isExcludedProject(pid, row)) return grayscaleColor(surfaceOverride, -1);

    const dark = typeof opts.dark === "boolean" ? opts.dark : isDarkTheme();
    const palName = typeof opts.palette === "string" && opts.palette.trim() ? opts.palette.trim().toLowerCase() : activePaletteName();
    const extraRows = Array.isArray(extraRowsArg) ? extraRowsArg : opts.extraRows;
    const rankMap = source ? rankProjects(source, extraRows) : new Map();

    if (rankMap.size > 0) {
      const rank = rankMap.get(pid);
      if (rank == null || rank < 0 || rank >= TOP_COLOR_LIMIT) return grayscaleColor(surfaceOverride, rank == null ? TOP_COLOR_LIMIT : rank);
      return resolvePaletteSlotColor(rank, palName, dark);
    }
    const rawSlot = row && row.color_slot != null && row.color_slot !== "" ? Number(row.color_slot) : NaN;
    if (Number.isFinite(rawSlot)) {
      const slot = Math.trunc(rawSlot);
      if (slot >= 0 && slot < TOP_COLOR_LIMIT) return resolvePaletteSlotColor(slot, palName, dark);
    }
    return grayscaleColor(surfaceOverride, -1);
  }

  /** Return static hardcoded 13px inline SVG markup for an entity tab icon. */
  function getEntityTabIconMarkup(tabKey) {
    const key = typeof tabKey === "string" ? tabKey.trim().toLowerCase() : "";
    const shapes = Object.hasOwn(ENTITY_ICON_PATHS, key) ? ENTITY_ICON_PATHS[key] : null;
    if (!shapes) return "";
    let body = "";
    for (let i = 0; i < shapes.length; i += 1) {
      const sh = shapes[i];
      const attrStr = Object.keys(sh.attrs).map((k) => ` ${k}="${sh.attrs[k]}"`).join("");
      body += `<${sh.tag}${attrStr}/>`;
    }
    return `<svg class="v9-entity-tab-svg" width="13" height="13" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.35" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${body}</svg>`;
  }

  /** Build a 13px inline SVG icon element via DOM APIs only. */
  function createEntityTabIcon(tabKey) {
    const key = typeof tabKey === "string" ? tabKey.trim().toLowerCase() : "";
    const shapes = Object.hasOwn(ENTITY_ICON_PATHS, key) ? ENTITY_ICON_PATHS[key] : ENTITY_ICON_PATHS.projects;
    const svg = document.createElementNS(SVG_NS, "svg");
    const svgAttrs = {
      class: "v9-entity-tab-svg", width: "13", height: "13", viewBox: "0 0 16 16",
      fill: "none", stroke: "currentColor", "stroke-width": "1.35", "stroke-linecap": "round", "stroke-linejoin": "round", "aria-hidden": "true",
    };
    Object.keys(svgAttrs).forEach((k) => svg.setAttribute(k, svgAttrs[k]));
    for (let i = 0; i < shapes.length; i += 1) {
      const sh = shapes[i];
      const el = document.createElementNS(SVG_NS, sh.tag);
      Object.keys(sh.attrs).forEach((k) => el.setAttribute(k, sh.attrs[k]));
      svg.appendChild(el);
    }
    return svg;
  }

  /** Build a pure-DOM entity switcher button with icon + collapsible label and accessible aria-label/title. */
  function createEntityTabButton(opts) {
    const o = opts && typeof opts === "object" ? opts : {};
    const key = String(o.key || "projects").trim().toLowerCase();
    const label = String(o.label || key);
    const title = String(o.title || label);
    const active = Boolean(o.active);
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = ["v9-entity-tab", o.className ? String(o.className) : "", active ? String(o.activeClass || "is-active") : ""].filter(Boolean).join(" ");
    if (o.role !== null) {
      btn.setAttribute("role", String(o.role || "tab"));
      btn.setAttribute("aria-selected", active ? "true" : "false");
    } else {
      btn.setAttribute("aria-pressed", active ? "true" : "false");
    }
    btn.setAttribute("aria-label", title);
    btn.setAttribute("title", title);
    if (o.dataAttr) btn.setAttribute(String(o.dataAttr), String(o.dataValue != null ? o.dataValue : key));
    btn.appendChild(createEntityTabIcon(key));
    const span = document.createElement("span");
    span.className = "v9-entity-tab-lbl";
    span.textContent = label;
    btn.appendChild(span);
    if (typeof o.onClick === "function") btn.addEventListener("click", (ev) => o.onClick(key, ev));
    return btn;
  }

  /** Build static escaped HTML for an entity switcher tab bar reusing the constant SVG icon markup. */
  function buildEntitySwitcherHtml(tabs, activeKey, opts) {
    const o = opts && typeof opts === "object" ? opts : {};
    const list = Array.isArray(tabs) ? tabs : [];
    const active = String(activeKey || "").trim().toLowerCase();
    const groupCls = o.className ? `v9-entity-tabs ${esc(o.className)}` : "v9-entity-tabs";
    const btnBase = o.btnClass ? `v9-entity-tab ${esc(o.btnClass)}` : "v9-entity-tab";
    const activeCls = esc(o.activeClass || "is-active");
    const dataAttr = String(o.dataAttr || "data-tab").replace(/[^a-zA-Z0-9_-]/g, "");
    const role = o.role === null ? "" : ` role="${esc(o.role || "tablist")}"`;
    const ariaLbl = o.ariaLabel ? ` aria-label="${esc(o.ariaLabel)}"` : "";
    let btns = "";
    for (let i = 0; i < list.length; i += 1) {
      const t = list[i] || {};
      const key = String(t.key || "").trim().toLowerCase();
      const label = String(t.label || key);
      const title = String(t.title || label);
      const val = t.value != null ? String(t.value) : key;
      const isAct = key === active || val.toLowerCase() === active;
      const stateAttr = o.role === null ? ` aria-pressed="${isAct ? "true" : "false"}"` : ` role="tab" aria-selected="${isAct ? "true" : "false"}"`;
      btns += `<button type="button" class="${btnBase}${isAct ? ` ${activeCls}` : ""}" ${dataAttr}="${esc(val)}"${stateAttr} aria-label="${esc(title)}" title="${esc(title)}">${getEntityTabIconMarkup(key)}<span class="v9-entity-tab-lbl">${esc(label)}</span></button>`;
    }
    return `<div class="${groupCls}"${role}${ariaLbl}>${btns}</div>`;
  }

  V9.ProjectPalette = {
    extractProjectEntries, rankProjects, getProjectRank, isGrayscaleRank,
    resolveProjectColor, grayscaleColor, createEntityTabIcon, createEntityTabButton,
    buildEntitySwitcherHtml, getEntityTabIconMarkup, ENTITY_ICON_PATHS,
  };
})(typeof window !== "undefined" ? window : globalThis);
