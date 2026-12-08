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
    const p5 = row && row.prev_5h;
    const p7 = row && row.prev_7d;
    const prev5 = p5 && live5 ? fin(p5[pk] != null ? p5[pk] : p5.share_pct, 0) : 0;
    const prev7 = p7 && live7 ? fin(p7[pk] != null ? p7[pk] : p7.share_pct, 0) : 0;
    return { live5, live7, pct5, pct7, prev5, prev7 };
  }

  function computeTableScaleMax(items) {
    let maxVal = 0;
    const push = (v) => {
      if (v == null || v === "" || typeof v === "boolean") return;
      const n = typeof v === "number" ? v : Number(v);
      if (Number.isFinite(n) && n >= 0 && n > maxVal) maxVal = n;
    };
    (Array.isArray(items) ? items : []).forEach((it) => {
      if (it == null) return;
      if (typeof it !== "object") { push(it); return; }
      if (it.collapsed === true || it.is_collapsed === true) return;
      const isDepGroup = Boolean(
        it.isDeprecatedGroup || it.is_deprecated_group
        || it.isDeprecatedSummary || it.is_deprecated_summary || it.deprecatedSummary
      );
      if (isDepGroup && it.expanded !== true && it.is_expanded !== true && it.collapsed !== false) return;
      const rec = it.recent && typeof it.recent === "object" ? it.recent : null;
      [
        it.sharePct, it.share_pct, it.actual_pct, it.targetPct, it.target_pct,
        it.last5hPct, it.last_5h_pct, rec?.last_5h?.pct, it.last_5h?.pct, it.last_5h?.share_pct,
        it.last7dPct, it.last_7d_pct, rec?.last_7d?.pct, it.last_7d?.pct, it.last_7d?.share_pct,
        it.prev5hPct, it.prev_5h_pct, rec?.prev_5h?.pct, it.prev_5h?.pct, it.prev_5h?.share_pct,
        it.prev7dPct, it.prev_7d_pct, rec?.prev_7d?.pct, it.prev_7d?.pct, it.prev_7d?.share_pct,
      ].forEach(push);
    });
    return maxVal <= 50 ? 50 : (maxVal <= 75 ? 75 : 100);
  }

  function formatShareHeaderHtml(baseLabel, scaleMax) {
    const rawLabel = String(baseLabel == null ? "" : baseLabel);
    const s = Number(scaleMax);
    if (Number.isFinite(s) && s > 0 && s < 100) {
      const compactLabel = rawLabel.replace(/\s*(?:\u00b7|\u2022|\|)?\s*5h\s*\/\s*7d\s*$/i, "").trim() || rawLabel;
      return `<span class="v9-th-lbl">${esc(compactLabel)}</span> <span class="v9-th-scale">\u00b7 0\u2013${Math.round(s)}%</span>`;
    }
    return `<span class="v9-th-lbl">${esc(rawLabel)}</span>`;
  }

  // Muted gray previous caret joined to the current caret by a gray dashed tether (skipped for 0% -> 0% idle pairs).
  function renderPrevTether(kind, prevPct, curPct, enabled, scaleFn) {
    const p = fin(prevPct, 0), c = fin(curPct, 0);
    if (!enabled || (p <= 0 && c <= 0) || Math.abs(p - c) < 0.05) return "";
    const mapPos = typeof scaleFn === "function" ? scaleFn : clampPct;
    const sp = mapPos(p), sc = mapPos(c);
    const lo = Math.min(sp, sc), hi = Math.max(sp, sc);
    const svg = kind === "5h" ? CALIPER_5H_SVG : CALIPER_7D_SVG;
    const lbl = `${kind} share was ${p.toFixed(1)}%, now ${c.toFixed(1)}%`;
    return `<span class="v9-caliper-tether is-${kind}" style="inset-inline-start:${lo.toFixed(1)}%;inline-size:${(hi - lo).toFixed(1)}%" aria-hidden="true"></span>`
      + `<span class="v9-caliper-prev is-${kind}" style="inset-inline-start:${sp.toFixed(1)}%" role="img" aria-label="${esc(lbl)}" title="${esc(lbl)}">${svg}</span>`;
  }

  const POOL_SPECS = [
    ["gemini", "Gemini", "--v9-pool-gemini", "#2563EB"],
    ["partner", "Partner", "--v9-pool-partner", "#6D28D9"],
    ["api", "API", "--v9-pool-api", "#D97706"],
  ];

  function resolveProjectPoolSplit(row) {
    if (!row || typeof row !== "object") return { hasPool: false, g: 0, p: 0, a: 0, gRound: 0, pRound: 0, aRound: 0, label: "" };
    const pb = row.pool_breakdown && typeof row.pool_breakdown === "object" ? row.pool_breakdown : null;
    const rps = row.recent_pool_split && typeof row.recent_pool_split === "object" ? (row.recent_pool_split["5h"] || row.recent_pool_split["7d"]) : null;
    let g = fin(pb?.google_pct ?? row.google_pct ?? row.gemini_pct, -1);
    let p = fin(pb?.partner_pct ?? row.partner_pct, -1);
    let a = fin(pb?.api_pct ?? row.api_pct ?? row.direct_api_pct, -1);
    if (g < 0 && p < 0 && a < 0 && pb) {
      const gU = Math.max(0, fin(pb.google_usd, 0)), pU = Math.max(0, fin(pb.partner_usd, 0)), aU = Math.max(0, fin(pb.api_usd, 0));
      if (gU + pU + aU > 0) { const s = gU + pU + aU; g = (gU / s) * 100; p = (pU / s) * 100; a = (aU / s) * 100; }
    }
    if (g <= 0 && p <= 0 && a <= 0 && rps) {
      const rg = Math.max(0, fin(rps.google_pct, 0)), rp = Math.max(0, fin(rps.partner_pct, 0)), ra = Math.max(0, fin(rps.api_pct, 0));
      if (rg + rp + ra > 0) { g = rg; p = rp; a = ra; }
    }
    g = Math.max(0, g); p = Math.max(0, p); a = Math.max(0, a);
    const sum = g + p + a;
    if (sum <= 0) return { hasPool: false, g: 0, p: 0, a: 0, gRound: 0, pRound: 0, aRound: 0, label: "" };
    const raw = [(g / sum) * 100, (p / sum) * 100, (a / sum) * 100], fl = raw.map((v) => Math.floor(v));
    const ord = [0, 1, 2].sort((i, j) => (raw[j] - fl[j]) - (raw[i] - fl[i]));
    for (let k = 0; k < 100 - (fl[0] + fl[1] + fl[2]); k += 1) fl[ord[k]] += 1;
    const [gRound, pRound, aRound] = fl;
    return { hasPool: true, g: raw[0], p: raw[1], a: raw[2], gRound, pRound, aRound, label: `Gemini ${gRound}% · Partner ${pRound}% · API ${aRound}%` };
  }

  function renderPoolSplitSegmentsHtml(split) {
    if (!split || !split.hasPool) return "";
    const vals = [split.g, split.p, split.a], rnds = [split.gRound, split.pRound, split.aRound];
    return POOL_SPECS.map(([key, name, cssVar, fb], i) => {
      if (vals[i] <= 0) return "";
      const pctStr = vals[i].toFixed(1);
      return `<span class="v9-pool-seg is-${key}" data-pool="${key}" style="inline-size:${pctStr}%;flex:1 1 ${pctStr}%;background:var(${cssVar}, ${fb});block-size:100%" title="${esc(`${name} ${rnds[i]}%`)}"></span>`;
    }).join("");
  }

  function renderProjectPoolSplitHtml(row, opts) {
    const split = resolveProjectPoolSplit(row);
    if (!split.hasPool) return "";
    const bar = `<span class="v9-pool-split-bar" role="img" aria-label="${esc(split.label)}" title="${esc(split.label)}" style="display:inline-flex;align-items:stretch;gap:1px;inline-size:100%;block-size:6px;border-radius:var(--radius-pill,999px);overflow:hidden;background:var(--bg-elevated)">${renderPoolSplitSegmentsHtml(split)}</span>`;
    if (opts && typeof opts === "object" && opts.withRepoTag) {
      const tag = renderQuietRepoTag(row);
      return tag ? `<span class="v9-proj-pool-wrap">${bar}${tag}</span>` : bar;
    }
    return bar;
  }

  function renderQuietRepoTag(row) {
    if (!row || typeof row !== "object") return "";
    let prov = String(row.repo_provider || "").trim().toLowerCase();
    let lbl = String(row.repo_label || "").trim(), url = String(row.repo_url || "").trim();
    if (V9.state?.demoMode && typeof V9.DemoAdapter?.redactDemoRepo === "function") {
      const r = V9.DemoAdapter.redactDemoRepo({ project_id: row.project_id, project_name: row.project_name, slug: row.slug, repo_provider: prov, repo_label: lbl, repo_url: url });
      if (!r || r === true || r.redacted === true || r.public === false || r.is_public === false) { prov = ""; lbl = ""; url = ""; }
      else { prov = String(r.repo_provider || "").trim().toLowerCase(); lbl = String(r.repo_label || "").trim(); url = String(r.repo_url || "").trim(); }
    }
    if (!prov && url) prov = url.toLowerCase().includes("gitlab") ? "gitlab" : (url.toLowerCase().includes("github") ? "github" : "");
    const hostTxt = prov === "gitlab" ? "GitLab" : (prov === "github" ? "GitHub" : lbl);
    const modeRaw = String(row.mode || row.ownership_mode || row.wave_label || "").trim();
    const sharedTxt = /shared|read-?only/i.test(modeRaw) ? modeRaw : "";
    const parts = [hostTxt, sharedTxt].filter(Boolean);
    if (!parts.length) return "";
    const txt = parts.join(" · ");
    return `<span class="v9-repo-tag-quiet" data-quiet-tag="true"${prov ? ` data-provider="${esc(prov)}"` : ""} style="color:var(--text-muted);font-size:11px;font-weight:500;white-space:nowrap">${esc(txt)}</span>`;
  }

  function renderCaliperShareBar(opts = {}) {
    const { sharePct, targetPct, last5hPct, last7dPct, prev5hPct, prev7dPct, live5h, live7d, color, guideLabel, extraTip, poolSplit } = opts || {};
    const rawSpan = opts?.spanTag != null ? String(opts.spanTag).trim() : "";
    const spanTag = rawSpan || String(V9.getActiveSpanTag?.(opts?.bundle || V9.state) || "").trim() || "Span";
    const rawScale = Number(opts?.scaleMax);
    const sMax = [50, 75, 100].includes(rawScale)
      ? rawScale
      : (Number.isFinite(rawScale) && rawScale > 0 && rawScale < 100 ? (rawScale <= 50 ? 50 : rawScale <= 75 ? 75 : 100) : 100);
    const toScalePos = (pct) => Math.max(0, Math.min(100, (clampPct(fin(pct, 0)) / sMax) * 100));
    const toScaleCaretPos = (pct) => Math.max(1.5, Math.min(98.5, toScalePos(pct)));
    const share = fin(sharePct, 0), fillPos = toScalePos(share);
    const hasTgt = targetPct != null && targetPct !== "" && Number.isFinite(Number(targetPct)), tgtPct = hasTgt ? fin(targetPct, 0) : 0;
    const tgtPin = hasTgt ? `<span class="v9-whisk-avg v9-spk-pin" style="inset-inline-start:${toScalePos(tgtPct).toFixed(1)}%"></span>` : "";
    const optNum = (v) => (v != null && v !== "" && typeof v !== "boolean" && Number.isFinite(Number(v)) ? Number(v) : null);
    const l5 = optNum(last5hPct), l7 = optNum(last7dPct), p5Prev = optNum(prev5hPct), p7Prev = optNum(prev7dPct);
    const p5 = l5 ?? 0, p7 = l7 ?? 0, show5 = live5h !== false && p5 > 0, show7 = live7d !== false && p7 > 0;
    const lbl5 = `5h share ${p5.toFixed(1)}%`, lbl7 = `7d share ${p7.toFixed(1)}%`;
    const cal5 = show5 ? `<span class="v9-caliper-5h" style="inset-inline-start:${toScaleCaretPos(p5).toFixed(1)}%" role="img" aria-label="${esc(lbl5)}" title="${esc(lbl5)}">${CALIPER_5H_SVG}</span>` : "";
    const cal7 = show7 ? `<span class="v9-caliper-7d" style="inset-inline-start:${toScaleCaretPos(p7).toFixed(1)}%" role="img" aria-label="${esc(lbl7)}" title="${esc(lbl7)}">${CALIPER_7D_SVG}</span>` : "";
    const split = poolSplit && poolSplit.hasPool ? poolSplit : null;
    const parts = [`${spanTag}: ${share.toFixed(1)}%`];
    if (split) parts.push(split.label);
    if (live5h !== false) parts.push(`5h: ${p5.toFixed(1)}%`);
    if (live7d !== false) parts.push(`7d: ${p7.toFixed(1)}%`);
    if (hasTgt) parts.push(`${guideLabel || "Guide"}: ${tgtPct.toFixed(0)}%`);
    if (extraTip) parts.push(extraTip);
    const tip = parts.join(" · ");
    const showPrev5h = live5h !== false && l5 !== null && p5Prev !== null && !(share < 12 && Math.abs(l5 - p5Prev) < 2);
    const showPrev7d = live7d !== false && l7 !== null && p7Prev !== null && !(share < 12 && Math.abs(l7 - p7Prev) < 2);
    const prevT5 = renderPrevTether("5h", p5Prev, p5, showPrev5h, toScaleCaretPos);
    const prevT7 = renderPrevTether("7d", p7Prev, p7, showPrev7d, toScaleCaretPos);
    const railCls = sMax < 100 ? "v9-spk-rail is-scaled" : "v9-spk-rail";
    const railAttrs = sMax < 100 ? ` data-scale-max="${sMax}"` : "";
    const scaleTicks = sMax < 100 ? '<span class="v9-caliper-midtick" aria-hidden="true"></span><span class="v9-caliper-endcap" aria-hidden="true"></span>' : "";
    const fillHtml = split
      ? `<span class="v9-caret-fill v9-spk-fill v9-pool-split-bar" style="inline-size:${fillPos.toFixed(1)}%;display:inline-flex;align-items:stretch;gap:1px;background:transparent;overflow:hidden" title="${esc(split.label)}" aria-label="${esc(split.label)}">${renderPoolSplitSegmentsHtml(split)}</span>`
      : `<span class="v9-caret-fill v9-spk-fill" style="inline-size:${fillPos.toFixed(1)}%;background:${esc(safeCol(color))}"></span>`;
    return `<div class="v9-spk v9-spk-inline" data-caliper="1" title="${esc(tip)}"><span class="v9-spk-track" role="img" aria-label="${esc(tip)}"><span class="${railCls}"${railAttrs}>${fillHtml}${scaleTicks}${tgtPin}${prevT5}${prevT7}${cal5}${cal7}</span></span><span class="v9-spk-val">${share.toFixed(1)}%</span></div>`;
  }

  function renderThreePoolShareBar(row, opts = {}) {
    const metric = opts?.metric || "steps", isLive = opts?.isLive !== false;
    const cal = resolveCaliperShares(row, metric, isLive), split = resolveProjectPoolSplit(row);
    return renderCaliperShareBar({
      sharePct: opts?.sharePct, targetPct: opts?.targetPct ?? row?.target_pct,
      last5hPct: opts?.last5hPct ?? cal.pct5, last7dPct: opts?.last7dPct ?? cal.pct7,
      prev5hPct: opts?.prev5hPct ?? cal.prev5, prev7dPct: opts?.prev7dPct ?? cal.prev7,
      live5h: opts?.live5h ?? cal.live5, live7d: opts?.live7d ?? cal.live7,
      color: opts?.color || "var(--v9-pool-gemini, var(--accent-primary, #2563EB))",
      guideLabel: opts?.guideLabel, extraTip: opts?.extraTip, scaleMax: opts?.scaleMax,
      spanTag: opts?.spanTag, bundle: opts?.bundle, poolSplit: split,
    });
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

  // One clean primary model per subagent role; "+N" badge (with full tooltip) only when more than one model ran.
  function formatPrimaryModel(item, bundleLive) {
    const rm = formatSubagentRecentModels(item, bundleLive);
    const labels = [];
    const recent = item && item.recent_models;
    if (recent && typeof recent === "object") {
      ["5h", "7d"].forEach((w) => (recent[w] || []).forEach((x) => {
        const l = String((x && (x.label || x.model_key)) || "").trim();
        if (l && !labels.includes(l)) labels.push(l);
      }));
    }
    const primary = String((item && (item.dominant_model_label || item.dominant_model_key)) || labels[0] || "").trim() || "—";
    const extra = Math.max(0, labels.filter((l) => l !== primary).length);
    const badge = extra > 0 ? ` <span class="v9-sub-more" title="${esc(rm.fullTip)}">+${extra}</span>` : "";
    return { html: `<span class="v9-sub-primary" title="${esc(rm.fullTip)}">${esc(primary)}</span>${badge}`, text: primary, adjStatus: rm.adjStatus, fullTip: rm.fullTip };
  }

  function renderOverCapNote(count, fallbackOver) {
    const n = Number(count || 0);
    if (n <= 0 && !fallbackOver) return "";
    const txt = n > 0 ? `${n} over cap` : "over cap";
    const tip = n > 0 ? `${n} run(s) over the >120-step cap` : "A run went over the >120-step cap";
    return ` <span class="v9-cap-note" title="${esc(tip)}"><svg width="10" height="10" viewBox="0 0 16 16" fill="none" aria-hidden="true"><path d="M8 2.2L14.4 13.4H1.6L8 2.2Z" stroke="currentColor" stroke-width="1.5" stroke-linejoin="round"/><path d="M8 6.6v3M8 11.6v.1" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"/></svg>${esc(txt)}</span>`;
  }

  // Plain muted second line for Top Projects cells: "59 sess · Gemini 63% · Partner 37% · API 0%" (no bordered pills).
  function renderProjectSummaryLine(proj, actSess, totSess, bundleLive, avgTxt) {
    const base = `${actSess}/${totSess} sess`;
    const split = resolveProjectPoolSplit(proj);
    if (split.hasPool) return `${base} · ${split.label}`;
    const rps = proj && proj.recent_pool_split, liveOk = bundleLive !== false && (!proj || !proj.last_5h || proj.last_5h.live !== false);
    const w = rps && liveOk ? (rps["5h"] || rps["7d"] || null) : null;
    if (!w) return `${base} · ${avgTxt}/d avg`;
    const top = (w.top_models || [])[0];
    const topLbl = top ? String(top.label || top.model_key || "").replace(/^(Claude|Gemini 4)\s+/i, "").replace(/\s+\d(\.\d)*$/, "").trim() : "";
    return `${base} · Gemini ${Math.round(fin(w.google_pct, 0))}% · Partner ${Math.round(fin(w.partner_pct, 0))}%${topLbl ? ` · Top: ${topLbl}` : ""}`;
  }

  const exports = {
    computeTableScaleMax, formatShareHeaderHtml, resolveCaliperShares, renderCaliperShareBar,
    resolveProjectPoolSplit, renderProjectPoolSplitHtml, renderThreePoolShareBar, renderProjectThreePoolBar: renderThreePoolShareBar,
    renderQuietRepoTag, formatSubagentRecentModels, formatPrimaryModel, renderOverCapNote, renderProjectSummaryLine,
  };
  V9.CaliperBars = exports;
  V9.SparkBars = Object.assign(V9.SparkBars || {}, exports);
  V9.computeTableScaleMax = computeTableScaleMax;
  V9.formatShareHeaderHtml = formatShareHeaderHtml;
})();
