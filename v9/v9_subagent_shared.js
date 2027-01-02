/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 -- Shared Subagent Role, Model Badge & Run Cap Helpers */
((global) => {
  "use strict";

  const CANONICAL_11_ROLES = new Set([
    "lead-architect",
    "repo-scout",
    "test-auditor",
    "gemini-surgeon",
    "rapid-prototyper",
    "gemini-specialist",
    "partner-specialist",
    "partner-backup",
    "primary-sentinel",
    "secondary-sentinel",
    "partner-sentinel",
  ]);

  function defaultEsc(val) {
    return String(val == null ? "" : val)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function normRole(raw) {
    return String(raw == null ? "" : raw)
      .replace(/@/g, "")
      .trim()
      .toLowerCase()
      .replace(/\.md$/i, "")
      .trim()
      .replace(/[\s_]+/g, "-");
  }

  function isRegisteredRole(roleOrItem) {
    if (roleOrItem && typeof roleOrItem === "object") {
      return Boolean(
        roleOrItem.is_registered === true ||
          (roleOrItem.is_registered !== false &&
            CANONICAL_11_ROLES.has(normRole(roleOrItem.role || roleOrItem.key)))
      );
    }
    return CANONICAL_11_ROLES.has(normRole(roleOrItem));
  }

  function formatRoleTitle(rawRole) {
    const slug = normRole(rawRole);
    if (!slug) return "";
    return slug
      .split("-")
      .filter(Boolean)
      .map((word) => word.charAt(0).toUpperCase() + word.slice(1))
      .join(" ");
  }

  function splitOtherRoles(rows) {
    const primaryRows = [];
    const otherRows = [];
    const list = Array.isArray(rows) ? rows : [];
    for (let i = 0; i < list.length; i += 1) {
      const row = list[i];
      if (row == null) continue;
      if (isRegisteredRole(row)) primaryRows.push(row);
      else otherRows.push(row);
    }
    return { primaryRows, otherRows };
  }

  function formatModelEntry(item, normFn) {
    if (item == null) return "";
    if (typeof item !== "object") {
      const rawStr = String(item).trim();
      return normFn ? normFn(rawStr, rawStr) : rawStr;
    }
    const rawName = item.label || item.model_label || item.model_key || item.key || "";
    const fallbackName = String(rawName || "").trim();
    const name = normFn ? normFn(rawName, fallbackName) : fallbackName;
    if (!name) return "";
    const hasRuns = item.runs != null && item.runs !== "" && Number.isFinite(Number(item.runs));
    const runsVal = hasRuns ? Math.max(0, Math.round(Number(item.runs))) : null;
    const hasPct = item.pct != null && item.pct !== "" && Number.isFinite(Number(item.pct));
    const pctVal = hasPct ? Math.round(Number(item.pct) * 10) / 10 : null;
    if (runsVal !== null && pctVal !== null) {
      return name + ": " + runsVal + (runsVal === 1 ? " run" : " runs") + " (" + pctVal + "%)";
    }
    if (runsVal !== null) {
      return name + ": " + runsVal + (runsVal === 1 ? " run" : " runs");
    }
    if (pctVal !== null) {
      return name + ": " + pctVal + "%";
    }
    return name;
  }

  function buildModelTooltip(row, primaryLbl, normFn) {
    const fallback = String(primaryLbl == null ? "" : primaryLbl).trim();
    const recent = row && typeof row === "object" ? row.recent_models : null;
    if (Array.isArray(recent)) {
      const lines = recent.map((entry) => formatModelEntry(entry, normFn)).filter(Boolean);
      return lines.length ? lines.join("\n") : fallback;
    }
    if (recent && typeof recent === "object") {
      const keys = Object.keys(recent);
      const blocks = [];
      for (let i = 0; i < keys.length; i += 1) {
        const winKey = keys[i];
        const arr = recent[winKey];
        if (!Array.isArray(arr) || !arr.length) continue;
        const parts = arr.map((entry) => formatModelEntry(entry, normFn)).filter(Boolean);
        if (parts.length) blocks.push(winKey + ": " + parts.join(", "));
      }
      return blocks.length ? blocks.join("\n") : fallback;
    }
    return fallback;
  }

  function buildModelBadgeHtml(row, escFn, normFn) {
    const r = row && typeof row === "object" ? row : {};
    const esc = typeof escFn === "function" ? escFn : defaultEsc;
    const primaryRaw =
      r.target_model_label ||
      r.dominant_model_label ||
      r.model_label ||
      r.target_model_key ||
      r.model_key ||
      "";
    const primaryText = normFn ? normFn(primaryRaw, "\u2014") : String(primaryRaw || "").trim() || "\u2014";
    const extra = Number.isFinite(Number(r.extra_model_count))
      ? Math.max(0, Math.round(Number(r.extra_model_count)))
      : 0;
    const tip = buildModelTooltip(r, primaryText, normFn);
    const plusHtml = extra > 0 ? '<span class="v9-sub-more" title="' + esc(tip) + '">+' + extra + "</span>" : "";
    const html =
      '<span class="v9-sub-primary v9-cell-nowrap" title="' +
      esc(tip) +
      '">' +
      esc(primaryText) +
      "</span>" +
      (plusHtml ? " " + plusHtml : "");
    return { html, text: primaryText, tip, extra };
  }

  function buildOtherRolesRowHtml(opts) {
    const o = opts && typeof opts === "object" ? opts : {};
    const expanded = Boolean(o.expanded);
    const count = Number.isFinite(Number(o.count)) ? Math.max(0, Math.round(Number(o.count))) : 0;
    const chev = expanded ? "&#9662;" : "&#9656;";
    const cellsHtml = typeof o.cellsHtml === "string" ? o.cellsHtml : "";
    return (
      '<tr class="va-row-compact v9-expand-rollup-row v9-sub-rollup-row" data-sub-rollup="other">' +
      '<td><button type="button" class="v9-sub-rollup-btn" data-sub-other-toggle="1" aria-expanded="' +
      (expanded ? "true" : "false") +
      '">' +
      chev +
      "<span>Other Roles (" +
      count +
      ")</span></button></td>" +
      cellsHtml +
      "</tr>"
    );
  }

  function resolveCap(cap) {
    const n = Number(cap);
    return Number.isFinite(n) && n > 0 ? Math.max(1, Math.round(n)) : 10000;
  }

  function capViewRuns(runs, cap) {
    if (!Array.isArray(runs)) return [];
    const lim = resolveCap(cap);
    return runs.length > lim ? runs.slice(0, lim) : runs;
  }

  function formatAvgSteps(val, fmtNumFn) {
    if (val == null || val === "" || typeof val === "boolean" || !Number.isFinite(Number(val))) return "\u2014";
    const n = Number(val);
    if (n >= 100) return typeof fmtNumFn === "function" ? fmtNumFn(n) : String(Math.round(n));
    return Number.isInteger(n) ? String(n) : n.toFixed(1);
  }

  function formatRoleCountText(primaryCount, otherCount, expanded, unit1 = "role", unitN = "roles") {
    const primary = Math.max(0, Math.round(Number(primaryCount) || 0));
    const other = Math.max(0, Math.round(Number(otherCount) || 0));
    if (!expanded && other > 0) {
      return `${primary} ${primary === 1 ? unit1 : unitN} \u00b7 +${other} other`;
    }
    const tot = expanded ? primary + other : primary;
    return `${tot} ${tot === 1 ? unit1 : unitN}`;
  }

  function summarizeOtherModels(rows, normFn) {
    const list = Array.isArray(rows) ? rows : [];
    const counts = new Map();
    const order = [];
    for (let i = 0; i < list.length; i += 1) {
      const r = list[i];
      if (!r || typeof r !== "object") continue;
      const raw =
        r.target_model_label ||
        r.dominant_model_label ||
        r.model_label ||
        r.target_model_key ||
        r.dominant_model_key ||
        r.model_key ||
        "";
      const clean = String((normFn ? normFn(raw, "") : String(raw || "").trim()) || "").trim();
      if (!clean || clean === "\u2014") continue;
      const runs = Math.max(0, Number(r.runs) || 0);
      if (!counts.has(clean)) {
        counts.set(clean, { runs: 0, idx: order.length });
        order.push(clean);
      }
      counts.get(clean).runs += runs;
    }
    if (!order.length) return { label: "\u2014", extraCount: 0, tip: "\u2014" };
    if (order.length === 1) return { label: order[0], extraCount: 0, tip: order[0] };
    const models = order
      .slice()
      .sort((a, b) => (counts.get(b).runs - counts.get(a).runs) || (counts.get(a).idx - counts.get(b).idx));
    return { label: models[0], extraCount: models.length - 1, tip: models.join(", ") };
  }

  const api = {
    CANONICAL_11_ROLES,
    normRole,
    isRegisteredRole,
    formatRoleTitle,
    splitOtherRoles,
    buildModelTooltip,
    buildModelBadgeHtml,
    summarizeOtherModels,
    buildOtherRolesRowHtml,
    formatAvgSteps,
    formatRoleCountText,
    resolveCap,
    capViewRuns,
  };

  const root = global && global.window ? global.window : global || globalThis;
  const AgyV9 = (root.AgyV9 = root.AgyV9 || root.V9 || {});
  const V9 = (root.V9 = root.V9 || AgyV9);
  AgyV9.SubagentShared = api;
  V9.SubagentShared = api;
  if (typeof globalThis !== "undefined") {
    if (!globalThis.V9) globalThis.V9 = V9;
    globalThis.V9.SubagentShared = api;
  }
})(typeof window !== "undefined" ? window : globalThis);
