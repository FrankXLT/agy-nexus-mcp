/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 — Caliper 5h/7d Share Bars, Subagent Recent Models & Project Pool Split */
(() => {
  const V9 = (window.AgyV9 = window.AgyV9 || {});
  const CALIPER_5H_SVG = '<svg width="8" height="6" viewBox="0 0 8 6" aria-hidden="true"><path d="M4 5.5L0.5 0.5H7.5L4 5.5Z" fill="currentColor"/></svg>';
  const CALIPER_7D_SVG = '<svg width="8" height="6" viewBox="0 0 8 6" aria-hidden="true"><path d="M4 0.7L7.3 5.3H0.7L4 0.7Z" fill="var(--bg-surface)" stroke="currentColor" stroke-width="1.2" stroke-linejoin="round"/></svg>';

  const clampPct = (v) => Math.max(0, Math.min(100, Number.isFinite(v) ? v : 0));
  const fin = (v, fb = 0) => (v != null && Number.isFinite(Number(v)) ? Number(v) : fb);
  const ESC_MAP = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" };
  const esc = (s) => (V9.escHtml ? V9.escHtml(s) : String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ESC_MAP[c]));
  const safeCol = (c) => (typeof c === "string" && /^(#[0-9a-fA-F]{3,8}|var\(--[a-zA-Z0-9_-]+\)|rgba?\([0-9.,\s%]+\))$/.test(c.trim()) ? c.trim() : "var(--accent)");

  function metricPctKey(metric) {
    return metric === "cost" ? "cost_pct" : (metric === "tokens" ? "tokens_pct" : "steps_pct");
  }

  function resolveCaliperShares(row, metric, bundleLive) {
    const pk = metricPctKey(metric);
    const l5 = row && row.last_5h;
    const l7 = row && row.last_7d;
    const live5 = bundleLive !== false && (!l5 || l5.live !== false);
    const live7 = bundleLive !== false && (!l7 || l7.live !== false);
    const pct5 = l5 && live5 ? fin(l5[pk] != null ? l5[pk] : l5.share_pct, 0) : 0;
    const pct7 = l7 && live7 ? fin(l7[pk] != null ? l7[pk] : l7.share_pct, 0) : 0;
    return { live5, live7, pct5, pct7 };
  }

  function renderCaliperShareBar({ sharePct, targetPct, last5hPct, last7dPct, live5h, live7d, color, guideLabel, extraTip }) {
    const actPct = fin(sharePct, 0);
    const actP = clampPct(actPct);
    const hasTgt = targetPct != null && Number.isFinite(Number(targetPct));
    const tgtPct = hasTgt ? fin(targetPct, 0) : 0;
    const tgtPin = hasTgt ? `<span class="v9-whisk-avg" style="inset-inline-start:${clampPct(tgtPct).toFixed(1)}%"></span>` : "";
    const p5 = fin(last5hPct, 0), p7 = fin(last7dPct, 0);
    const show5 = live5h !== false && p5 > 0;
    const show7 = live7d !== false && p7 > 0;
    const lbl5 = `5h share ${p5.toFixed(1)}%`;
    const lbl7 = `7d share ${p7.toFixed(1)}%`;
    const cal5 = show5 ? `<span class="v9-caliper-5h" style="inset-inline-start:${clampPct(p5).toFixed(1)}%" role="img" aria-label="${esc(lbl5)}" title="${esc(lbl5)}">${CALIPER_5H_SVG}</span>` : "";
    const cal7 = show7 ? `<span class="v9-caliper-7d" style="inset-inline-start:${clampPct(p7).toFixed(1)}%" role="img" aria-label="${esc(lbl7)}" title="${esc(lbl7)}">${CALIPER_7D_SVG}</span>` : "";
    const parts = [`Window: ${actPct.toFixed(1)}%`];
    if (live5h !== false) parts.push(`5h: ${p5.toFixed(1)}%`);
    if (live7d !== false) parts.push(`7d: ${p7.toFixed(1)}%`);
    if (hasTgt) parts.push(`${guideLabel || "Guide"}: ${tgtPct.toFixed(0)}%`);
    if (extraTip) parts.push(extraTip);
    const tip = parts.join(" · ");
    return `<div class="v9-spk v9-spk-inline" data-caliper="1" title="${esc(tip)}"><span class="v9-spk-track" role="img" aria-label="${esc(tip)}"><span class="v9-spk-rail"><span class="v9-caret-fill" style="inline-size:${actP.toFixed(1)}%;background:${esc(safeCol(color))}"></span>${tgtPin}${cal5}${cal7}</span></span><span class="v9-spk-val">${actPct.toFixed(1)}%</span></div>`;
  }

  function formatSubagentRecentModels(item, bundleLive) {
    const adjStatus = String((item && (item.adjudication_status || (item.model_diverged ? "diverged" : "aligned"))) || "aligned").toLowerCase();
    const fallbackText = (item && (item.adjudication_text || item.dominant_model_label || item.dominant_model_key)) || "—";
    const liveOk = bundleLive !== false && (!item || !item.last_5h || item.last_5h.live !== false);
    const rm = item && item.recent_models;
    if (!rm || typeof rm !== "object" || !liveOk) {
      return { text: fallbackText, fullTip: fallbackText, adjStatus, hasRecent: false };
    }
    const uniq = (arr) => {
      const seen = new Set();
      const out = [];
      (arr || []).forEach((x) => {
        const lbl = String((x && (x.label || x.model_key)) || "").trim();
        if (lbl && !seen.has(lbl)) { seen.add(lbl); out.push(lbl); }
      });
      return out;
    };
    const l5 = uniq(rm["5h"]), l7 = uniq(rm["7d"]);
    const capList = (arr, mx) => (!arr.length ? "—" : (arr.length <= mx ? arr.join(", ") : `${arr.slice(0, mx).join(", ")} +${arr.length - mx}`));
    const text = (l5.length === 0 && l7.length === 0) ? "5h: — · 7d: —" : `5h: ${capList(l5, 2)} · 7d: ${capList(l7, 2)}`;
    const fullTip = `5h: ${l5.length ? l5.join(", ") : "—"} · 7d: ${l7.length ? l7.join(", ") : "—"}${item.adjudication_text ? ` (${item.adjudication_text})` : ""}`;
    return { text, fullTip, adjStatus, hasRecent: true };
  }

  function renderProjectPoolSplitHtml(proj, bundleLive) {
    const rps = proj && proj.recent_pool_split;
    const liveOk = bundleLive !== false && (!proj || !proj.last_5h || proj.last_5h.live !== false);
    if (!rps || typeof rps !== "object" || !liveOk) return "";
    const w5 = rps["5h"], w7 = rps["7d"];
    const hasAct = (w) => w && ((fin(w.google_steps, 0) + fin(w.partner_steps, 0)) > 0 || (fin(w.google_pct, 0) + fin(w.partner_pct, 0)) > 0 || (Array.isArray(w.top_models) && w.top_models.length > 0));
    const use5 = hasAct(w5), use7 = !use5 && hasAct(w7);
    if (!use5 && !use7) return "";
    const activeW = use5 ? w5 : w7;
    const descW = (lbl, w) => (hasAct(w) ? `${lbl}: G ${Math.round(fin(w.google_pct, 0))}% · P ${Math.round(fin(w.partner_pct, 0))}%${(w.top_models || []).length ? ` (${w.top_models.map((m) => m.label || m.model_key).join(", ")})` : ""}` : `${lbl}: idle`);
    const tip = `${descW("5h", w5)} | ${descW("7d", w7)}`;
    const gP = Math.round(fin(activeW.google_pct, 0)), pP = Math.round(fin(activeW.partner_pct, 0));
    const winPrefix = use5 ? "" : '<span class="v9-pool-win-tag">7d</span> ';
    const pill = `<span class="v9-pool-split-pill" title="${esc(tip)}">${winPrefix}G ${gP}% · P ${pP}%</span>`;
    const tags = (activeW.top_models || []).slice(0, 3).map((m) => {
      const pk = String(m.pool_key || m.pool || "google").toLowerCase().includes("partner") ? "partner" : "google";
      return `<span class="v9-model-tag" data-pool="${pk}">${esc(m.label || m.model_key)}</span>`;
    }).join("");
    return `<div class="v9-proj-recent-strip" title="${esc(tip)}">${pill}${tags}</div>`;
  }

  const exports = { resolveCaliperShares, renderCaliperShareBar, formatSubagentRecentModels, renderProjectPoolSplitHtml };
  V9.CaliperBars = exports;
  V9.SparkBars = Object.assign(V9.SparkBars || {}, exports);
})();
