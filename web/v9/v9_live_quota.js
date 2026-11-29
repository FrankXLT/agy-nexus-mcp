/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 — Unified Row 2 Live Quota & Burndown Card */
(() => {
  const winRef = typeof window !== "undefined" ? window : globalThis;
  const V9 = (winRef.AgyV9 = winRef.AgyV9 || {});
  const MODEL_LABEL_MAP = {
    carbon: "Gemini 4 Carbon", gemini_4_carbon: "Gemini 4 Carbon",
    neon: "Gemini 4 Neon", gemini_4_neon: "Gemini 4 Neon",
    argon: "Gemini 4 Argon", gemini_4_argon: "Gemini 4 Argon",
    hydrogen: "Gemini 4 Hydrogen", gemini_4_hydrogen: "Gemini 4 Hydrogen",
    flash_3_8: "Gemini 3.8 Flash",
    claude_opus_5_5: "Claude Opus 5.5",
    claude_sonnet_5_5: "Claude Sonnet 5.5",
    gpt_oss_120b: "GPT-OSS 120B",
  };

  let outsideBound = false;
  let lastBundle = null;
  let advisorOpen = false;

  const getDoc = () => (typeof document !== "undefined" ? document : null);
  const esc = (s) => (V9.escHtml ? V9.escHtml(s) : String(s ?? "")
    .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;").replace(/'/g, "&#39;"));
  const clampPct = (v) => (Number.isFinite(Number(v)) ? Math.round(Math.max(0, Math.min(100, Number(v))) * 100) / 100 : 0);
  const numOrNull = (v) => {
    if (typeof v === "number") return Number.isFinite(v) ? v : null;
    if (typeof v === "string" && v.trim() !== "") { const n = Number(v); return Number.isFinite(n) ? n : null; }
    return null;
  };
  const fmtUsd = (v) => (V9.fmtUsd ? V9.fmtUsd(v) : `$${Number(v || 0).toFixed(2)}`);
  const fmtCompactUsd = (v) => {
    const n = Number(v || 0);
    if (!Number.isFinite(n)) return "$0";
    return Math.abs(n - Math.round(n)) < 0.005 ? `$${Math.round(n)}` : fmtUsd(n);
  };

  function formatRunAdvisorModel(rawModel) {
    const s = String(rawModel || "").trim();
    if (!s) return "Gemini 4 Carbon";
    const low = s.toLowerCase();
    if (MODEL_LABEL_MAP[low]) return MODEL_LABEL_MAP[low];
    return s.replace(/(\d)_(\d)/g, "$1.$2");
  }

  function formatDurationShort(sec) {
    const s = Math.max(60, Math.round(Number(sec || 0)));
    const totMin = Math.floor(s / 60);
    const hr = Math.floor(totMin / 60);
    const min = totMin % 60;
    const days = Math.floor(hr / 24);
    const remHr = hr % 24;
    if (days >= 1) return `${days}d ${remHr}h`;
    if (hr >= 1) return `${hr}h ${min}m`;
    return `${totMin}m`;
  }

  function sameResetWindow(a, b) {
    const ar = a.reset_time ? Date.parse(String(a.reset_time)) : NaN;
    const br = b.reset_time ? Date.parse(String(b.reset_time)) : NaN;
    return (!Number.isFinite(ar) && !Number.isFinite(br))
      || (Number.isFinite(ar) && Number.isFinite(br) && Math.abs(ar - br) <= 180e3);
  }

  function isStandbyGhostSeries(sr, canonId) {
    if (!sr || sr.id === canonId) return false;
    const rem = clampPct(sr.remaining_pct);
    const pts = Array.isArray(sr.points) ? sr.points : [];
    const allFull = pts.length === 0 || pts.every((pt) => clampPct(pt.remaining_pct) >= 99.95);
    const prevDrop = sr.previous_remaining_pct != null ? (clampPct(sr.previous_remaining_pct) - rem) : 0;
    return rem >= 99.95 && allFull && prevDrop <= 0.05;
  }

  function selectCellSeries(windows, poolKey, winKey) {
    const list = (windows && Array.isArray(windows[winKey]) ? windows[winKey] : [])
      .filter((sr) => sr && sr.pool === poolKey);
    const canonId = `${poolKey}_${winKey}`;
    const parent = list.find((sr) => sr.id === canonId) || null;
    const seen = new Set();
    return list.filter((sr) => {
      if (seen.has(sr.id)) return false;
      if (isStandbyGhostSeries(sr, canonId)) return false;
      if (sr.id !== canonId && parent && Math.abs(sr.remaining_pct - parent.remaining_pct) <= 0.6 && sameResetWindow(sr, parent)) {
        return false;
      }
      seen.add(sr.id);
      return true;
    }).sort((a, b) => (a.id === canonId ? -1 : (b.id === canonId ? 1 : 0)));
  }

  function estimateRecentSlope(pts, sr, nowEl, nowRem) {
    if (pts.length >= 2) {
      const last = pts[pts.length - 1];
      for (let i = pts.length - 2; i >= 0; i -= 1) {
        const prev = pts[i];
        const dt = last.elapsed_pct - prev.elapsed_pct;
        if (dt >= 0.05) {
          const dRem = prev.remaining_pct - last.remaining_pct;
          return dRem > 0.05 ? dRem / dt : 0;
        }
      }
    }
    const prevRem = numOrNull(sr && sr.previous_remaining_pct);
    if (prevRem !== null) {
      if (prevRem - nowRem <= 0.05) return 0;
      return nowEl > 0.5 ? (100 - nowRem) / nowEl : 0;
    }
    if (nowRem < 99.95 && nowEl > 0.5) return (100 - nowRem) / nowEl;
    return 0;
  }

  function computeVelocityProjection(sr, bucket, defWinSec) {
    const QC = V9.QuotaCards || {};
    const observedPts = Array.isArray(sr && sr.points) ? sr.points.slice() : [];
    const clockEl = bucket && bucket.has_active_reset && QC.computeClockPct
      ? QC.computeClockPct(bucket, defWinSec) : null;
    const nowEl = clampPct(clockEl !== null ? clockEl : (sr ? sr.elapsed_pct : 0));
    const bucketRem = bucket && QC.resolveRemainingPct ? QC.resolveRemainingPct(bucket) : null;
    const nowRem = clampPct(sr && sr.remaining_pct != null ? sr.remaining_pct : (bucketRem !== null ? bucketRem : 100));
    const slope = estimateRecentSlope(observedPts, sr, nowEl, nowRem);
    const pts = observedPts.slice();
    if (!pts.length) pts.push({ elapsed_pct: nowEl, remaining_pct: nowRem });
    else if (nowEl > pts[pts.length - 1].elapsed_pct + 0.4) pts.push({ elapsed_pct: nowEl, remaining_pct: nowRem });

    if (nowEl >= 99.9) {
      return { pts, nowEl, nowRem, status: "reset", tailEndEl: nowEl, tailEndRem: nowRem, etaSec: null };
    }
    if (slope <= 0.001) {
      return { pts, nowEl, nowRem, status: "paused", tailEndEl: 100, tailEndRem: nowRem, etaSec: null };
    }
    const remAtReset = nowRem - slope * (100 - nowEl);
    if (remAtReset < 0) {
      const hitZeroEl = Math.min(99.9, Math.max(nowEl + 0.2, nowEl + nowRem / slope));
      const winSec = Number((bucket && bucket.window_seconds) || defWinSec);
      const etaSec = ((hitZeroEl - nowEl) / 100) * winSec;
      return { pts, nowEl, nowRem, status: "runout", tailEndEl: hitZeroEl, tailEndRem: 0, etaSec };
    }
    return { pts, nowEl, nowRem, status: "projecting", tailEndEl: 100, tailEndRem: clampPct(remAtReset), etaSec: null };
  }

  function renderMiniBurndownSvg(seriesList, primaryProj, poolKey, winLabel, standby) {
    const w = 260, h = 84, padL = 24, padR = 8, padT = 8, padB = 18;
    const pw = w - padL - padR, ph = h - padT - padB;
    const px = (el) => (padL + (clampPct(el) / 100) * pw).toFixed(1);
    const py = (rem) => (padT + ((100 - clampPct(rem)) / 100) * ph).toFixed(1);
    const strokeTok = poolKey === "google" ? "var(--v9-pool-gemini)" : "var(--v9-pool-partner)";
    const gridLines = [0, 50, 100].map((val) => {
      const gy = py(val);
      const lbl = val === 50 ? "" : `<text x="${padL - 4}" y="${Number(gy) + 3}" text-anchor="end" fill="var(--text-muted)" font-size="8.5" font-family="var(--font-mono)">${val}%</text>`;
      return `<line x1="${padL}" y1="${gy}" x2="${padL + pw}" y2="${gy}" stroke="var(--border-hairline)" stroke-dasharray="2 2" />${lbl}`;
    }).join("");

    const nowX = Number(px(primaryProj.nowEl));
    const nowLine = `<line x1="${nowX}" y1="${padT}" x2="${nowX}" y2="${padT + ph}" stroke="var(--border-strong)" stroke-width="1" />`;
    const nowLblX = Math.max(padL + 38, Math.min(padL + pw - 40, nowX));
    const axisLabels = `<text x="${padL}" y="${h - 4}" text-anchor="start" fill="var(--text-muted)" font-size="8.5" font-family="var(--font-mono)">Start</text>`
      + `<text x="${nowLblX}" y="${h - 4}" text-anchor="middle" fill="var(--text-secondary)" font-size="8.5" font-weight="700" font-family="var(--font-mono)">Now</text>`
      + `<text x="${padL + pw}" y="${h - 4}" text-anchor="end" fill="var(--text-muted)" font-size="8.5" font-family="var(--font-mono)">Reset</text>`;

    const curves = (seriesList.length ? seriesList : [{ id: `${poolKey}_fallback`, points: primaryProj.pts }]).map((sr, idx) => {
      const proj = idx === 0 ? primaryProj : computeVelocityProjection(sr, null, winLabel === "7d" ? 604800 : 18000);
      const col = idx === 0 ? strokeTok : "var(--text-secondary)";
      const polyPts = proj.pts.map((pt) => `${px(pt.elapsed_pct)},${py(pt.remaining_pct)}`).join(" ");
      const obsHtml = proj.pts.length >= 2
        ? `<polyline points="${polyPts}" fill="none" stroke="${col}" stroke-width="${idx === 0 ? 1.8 : 1.2}" stroke-linecap="round" stroke-linejoin="round" />` : "";
      const tailColor = proj.status === "runout" ? "var(--v9-quota-near)" : (proj.status === "paused" ? "var(--text-muted)" : col);
      const tailHtml = proj.nowEl < 99.9
        ? `<line x1="${px(proj.nowEl)}" y1="${py(proj.nowRem)}" x2="${px(proj.tailEndEl)}" y2="${py(proj.tailEndRem)}" stroke="${tailColor}" stroke-width="1.4" stroke-dasharray="4 3" />` : "";
      const nowDot = `<circle cx="${px(proj.nowEl)}" cy="${py(proj.nowRem)}" r="2.8" fill="${col}" stroke="var(--bg-surface)" stroke-width="1.1" />`;
      const runoutDot = proj.status === "runout"
        ? `<circle cx="${px(proj.tailEndEl)}" cy="${py(0)}" r="3.2" fill="var(--v9-quota-near)" stroke="var(--bg-surface)" stroke-width="1" />` : "";
      return `${tailHtml}${obsHtml}${nowDot}${runoutDot}`;
    }).join("");

    let statusNote = "";
    if (primaryProj.status === "runout") {
      const runX = Math.max(padL + 18, Math.min(padL + pw - 4, Number(px(primaryProj.tailEndEl))));
      statusNote = `<text x="${runX}" y="${padT + ph - 5}" text-anchor="end" fill="var(--v9-quota-near)" font-size="8.5" font-weight="700" font-family="var(--font-mono)">0%</text>`;
    }
    const nowLabel = standby ? "" : `<text x="${nowLblX}" y="${h - 4}" text-anchor="middle" fill="var(--text-secondary)" font-size="8.5" font-weight="700" font-family="var(--font-mono)">Now</text>`;
    const axisFinal = axisLabels.replace(/<text[^>]*>Now<\/text>/, nowLabel);

    return `<svg class="v9-lq-spark" viewBox="0 0 ${w} ${h}" role="img" aria-label="${esc(winLabel)} ${poolKey === "google" ? "Gemini" : "Partner"} burndown on Start to Now to Reset timeline">`
      + `${gridLines}<line x1="${padL}" y1="${padT + ph}" x2="${padL + pw}" y2="${padT + ph}" stroke="var(--border-strong)" />`
      + `${standby ? "" : nowLine}${curves}${statusNote}${axisFinal}</svg>`;
  }

  function renderIdePoolCell({ poolKey, poolTitle, winKey, winLabel, bucket, poolObj, defWinSec, windows, isDimmed }) {
    const QC = V9.QuotaCards || {};
    const cellTitle = `${poolTitle} ${winKey === "7d" ? "7-Day" : "5-Hour"} IDE Pool`;
    const hasBucket = Boolean(bucket && (numOrNull(bucket.remaining_pct) !== null || numOrNull(bucket.used_pct) !== null));
    const cellSeries = selectCellSeries(windows, poolKey, winKey);
    if (!hasBucket && !cellSeries.length) {
      return `
        <section class="v9-lq-cell" data-lq-pool="${poolKey}" data-lq-win="${winKey}" aria-label="${esc(cellTitle)}">
          <div class="v9-lq-cell-head">
            <span class="v9-lq-cell-title">${esc(cellTitle)}</span>
          </div>
          <div class="v9-lq-empty">IDE Offline — waiting for quota sync</div>
        </section>`;
    }
    const bkt = bucket || { remaining_pct: cellSeries[0]?.remaining_pct ?? 100, has_active_reset: false };
    const isCd = Boolean(winKey === "5h" && poolObj && poolObj.status === "COOLDOWN_429");
    const rem = QC.resolveRemainingPct ? QC.resolveRemainingPct(bkt) : clampPct(bkt.remaining_pct);
    const hasReset = Boolean(bkt.has_active_reset);
    const standby = !hasReset && rem >= 99.95 && !isCd;
    const level = QC.classifyRemainingLevel ? QC.classifyRemainingLevel(rem, isCd) : "ok";
    const rst = QC.formatCompactReset ? QC.formatCompactReset(bkt) : { short: standby ? "Standby" : "Active" };
    const remTxt = QC.fmtRemText ? QC.fmtRemText(rem) : String(Math.round(rem));
    const rstLabel = standby ? "Standby"
      : (!hasReset && isCd ? "Cooldown"
        : (rst.short === "Due" ? "Due" : (hasReset && rst.short !== "Active" ? `resets in ${rst.short}` : "Active")));
    const proj = computeVelocityProjection(cellSeries[0] || { elapsed_pct: bkt.elapsed_pct ?? 0, remaining_pct: rem, previous_remaining_pct: bkt.previous_remaining_pct }, bkt, defWinSec);
    const alertBadge = proj.status === "runout"
      ? `<span class="va-pill v9-lq-alert" data-variant="status" data-state="fault" role="status">0% in ${esc(formatDurationShort(proj.etaSec))}</span>`
      : "";
    const dimCls = isDimmed ? " is-dimmed" : "";
    const statTxt = standby ? "100% left · Standby" : `${remTxt}% left · ${rstLabel}`;
    return `
      <section class="v9-lq-cell${dimCls}" data-lq-pool="${poolKey}" data-lq-win="${winKey}" data-level="${esc(level)}" data-proj-state="${esc(proj.status)}" aria-label="${esc(`${cellTitle}: ${statTxt}`)}">
        <div class="v9-lq-cell-head">
          <span class="v9-lq-cell-title">${esc(cellTitle)}</span>
          <span class="v9-lq-cell-right">${alertBadge}<span class="v9-lq-stat">${esc(statTxt)}</span></span>
        </div>
        <div class="v9-lq-chart-wrap">${renderMiniBurndownSvg(cellSeries, proj, poolKey, winKey, standby)}</div>
      </section>`;
  }

  function renderBudgetSvg(series, limit, winKey) {
    const w = 260, h = 84, padL = 24, padR = 8, padT = 8, padB = 18;
    const pw = w - padL - padR, ph = h - padT - padB;
    const top = limit > 0 ? limit : 1;
    const px = (el) => (padL + (clampPct(el) / 100) * pw).toFixed(1);
    const py = (usd) => (padT + ((top - Math.max(0, Math.min(top, usd))) / top) * ph).toFixed(1);
    const pts = (Array.isArray(series) && series.length ? series : [{ elapsed_pct: 0, remaining_usd: top }, { elapsed_pct: 100, remaining_usd: top }])
      .map((p) => ({ el: Number(p.elapsed_pct) || 0, usd: Number(p.remaining_usd) || 0 }));
    let d = `M${px(pts[0].el)},${py(pts[0].usd)}`;
    for (let i = 1; i < pts.length; i += 1) d += ` H${px(pts[i].el)} V${py(pts[i].usd)}`;
    const grid = [0, top].map((v) => `<line x1="${padL}" y1="${py(v)}" x2="${padL + pw}" y2="${py(v)}" stroke="var(--border-hairline)" stroke-dasharray="2 2" /><text x="${padL - 4}" y="${Number(py(v)) + 3}" text-anchor="end" fill="var(--text-muted)" font-size="8.5" font-family="var(--font-mono)">${esc(fmtCompactUsd(v))}</text>`).join("");
    const gate = top > 1 ? `<line x1="${padL}" y1="${py(1)}" x2="${padL + pw}" y2="${py(1)}" stroke="var(--v9-quota-low)" stroke-width="1" stroke-dasharray="3 3" opacity="0.75" />` : "";
    const last = pts[pts.length - 1];
    const dot = `<circle cx="${px(last.el)}" cy="${py(last.usd)}" r="2.8" fill="var(--accent-primary)" stroke="var(--bg-surface)" stroke-width="1.1" />`;
    const axis = `<text x="${padL}" y="${h - 4}" text-anchor="start" fill="var(--text-muted)" font-size="8.5" font-family="var(--font-mono)">${winKey === "7d" ? "-7d" : "-5h"}</text><text x="${padL + pw}" y="${h - 4}" text-anchor="end" fill="var(--text-secondary)" font-size="8.5" font-weight="700" font-family="var(--font-mono)">Now</text>`;
    return `<svg class="v9-lq-spark" viewBox="0 0 ${w} ${h}" role="img" aria-label="Gemini API budget ${winKey === "7d" ? "7-day" : "5-hour"} remaining dollars, $1 minimum gate dashed">${grid}${gate}<path d="${d}" fill="none" stroke="var(--accent-primary)" stroke-width="1.8" stroke-linejoin="round" />${dot}<line x1="${padL}" y1="${padT + ph}" x2="${padL + pw}" y2="${padT + ph}" stroke="var(--border-strong)" />${axis}</svg>`;
  }

  function renderApiBudgetCell(budget, winKey) {
    const is7d = winKey === "7d";
    const winText = is7d ? "7-Day" : "5-Hour";
    const cellTitle = `Gemini ${winText} API Budget`;
    const configured = Boolean(budget && budget.configured !== false && budget.state !== "Not Configured");
    if (!configured) {
      return `
        <section class="v9-lq-cell v9-lq-budget-cell is-unconfigured" data-lq-pool="api" data-lq-win="${winKey}" aria-label="${esc(cellTitle)}">
          <div class="v9-lq-cell-head">
            <span class="v9-lq-cell-title">${esc(cellTitle)}</span>
          </div>
          <div class="v9-lq-unconfigured">Not Configured — add GEMINI_API_KEY</div>
        </section>`;
    }
    const w = (budget.windows || {})[winKey] || {};
    const limit = Number(w.limit_usd != null ? w.limit_usd : (is7d ? 20 : 5));
    const spent = Number(w.spent_usd || 0);
    const headroom = Number(w.headroom_usd != null ? w.headroom_usd : Math.max(0, limit - spent));
    const statTxt = `${fmtUsd(headroom)} left of ${fmtCompactUsd(limit)}`;
    const w28 = (budget.windows || {})["28d"] || {};
    const pctLeft = limit > 0 ? clampPct((headroom / limit) * 100) : (spent > 0 ? 0 : 100);
    const isLow = w.headroom_ok === false || (is7d && w28.headroom_ok === false) || budget.state === "LOW HEADROOM";
    const level = pctLeft < 10 || headroom <= 0 ? "near" : (isLow || pctLeft < 25 ? "low" : "ok");
    return `
      <section class="v9-lq-cell v9-lq-budget-cell" data-lq-pool="api" data-lq-win="${winKey}" data-level="${level}" aria-label="${esc(`${cellTitle}: ${statTxt}`)}">
        <div class="v9-lq-cell-head">
          <span class="v9-lq-cell-title">${esc(cellTitle)}</span>
          <span class="v9-lq-cell-right"><span class="v9-lq-stat">${esc(statTxt)}</span></span>
        </div>
        <div class="v9-lq-chart-wrap">${renderBudgetSvg(w.series, limit, winKey)}</div>
      </section>`;
  }

  function fuelGaugeIcon(state) {
    if (state !== "warn" && state !== "fault") return "";
    const col = state === "fault" ? "var(--v9-quota-near)" : "var(--v9-quota-low)";
    const label = state === "fault" ? "Quota critically low" : "Quota running low";
    return `<svg class="v9-lq-gauge" width="14" height="14" viewBox="0 0 16 16" role="img" aria-label="${label}" fill="none" stroke="${col}" stroke-width="1.6" stroke-linecap="round"><path d="M2 12a6 6 0 1 1 12 0"/><path d="M8 12l3-4"/></svg>`;
  }

  function renderBudgetHeaderHtml(bundle) {
    const b = bundle && bundle.gemini_api_budget;
    const configured = Boolean(b && b.configured !== false && b.state !== "Not Configured");
    const w28 = (configured && b.windows && b.windows["28d"]) || {};
    const limit28 = w28.limit_usd != null ? w28.limit_usd : 70;
    const left28 = w28.headroom_usd != null ? w28.headroom_usd : (limit28 - Number(w28.spent_usd || 0));
    const txt = configured ? `4-wk API: ${fmtCompactUsd(left28)} left of ${fmtCompactUsd(limit28)}` : `4-wk API: — of ${fmtCompactUsd(limit28)}`;
    const btn = configured
      ? `<button type="button" id="v9BudgetLimitsBtn" class="v9-nav-btn v9-limits-btn" aria-haspopup="dialog" aria-controls="v9BudgetLimitsDialog">Limits</button>`
      : `<button type="button" id="v9BudgetLimitsBtn" class="v9-nav-btn v9-limits-btn" disabled aria-disabled="true">Limits</button>`;
    return `<span class="v9-lq-budget-4w">${esc(txt)}</span>${btn}`;
  }

  function renderAdvisorHeaderHtml(bundle) {
    const ra = bundle && bundle.run_advisor;
    if (!ra || !ra.recommended_setup) return "";
    const rec = ra.recommended_setup;
    const pool = String(rec.pool || "").trim();
    const model = formatRunAdvisorModel(rec.model || "");
    const launchCard = String(ra.launch_card || rec.why || "").trim();
    const pillLabel = pool ? `Use in IDE: ${model} · ${pool}` : `Use in IDE: ${model}`;
    const whyHtml = rec.why ? `<div class="v9-advisor-why">${esc(rec.why)}</div>` : "";
    const modeHtml = rec.ide_mode ? `<div class="v9-pop-label">${esc(rec.ide_mode)}</div>` : "";
    return `
      <div class="v9-advisor-wrap" id="v9RunAdvisorWrap">
        <button type="button" id="v9RunAdvisorBtn" class="v9-advisor-pill v9-advisor-text" aria-haspopup="dialog" aria-expanded="${advisorOpen ? "true" : "false"}" aria-controls="v9RunAdvisorPopover" title="${esc(launchCard)}">${esc(pillLabel)}</button>
        <div id="v9RunAdvisorPopover" class="v9-popover v9-advisor-popover${advisorOpen ? "" : " hidden"}" role="dialog" aria-label="Run Advisor Launch Card" tabindex="-1">
          <div class="v9-advisor-pop-hdr">
            <span class="v9-pop-label">Run Advisor</span>
            <button type="button" id="v9RunAdvisorCloseBtn" class="v9-ghost-btn v9-ghost-btn-sm" aria-label="Close Run Advisor">Close</button>
          </div>
          ${modeHtml}${whyHtml}
          <pre class="v9-advisor-launch">${esc(launchCard)}</pre>
          <div class="v9-advisor-pop-ftr">
            <button type="button" id="v9RunAdvisorCopyBtn" class="v9-nav-btn">Copy Launch Card</button>
          </div>
        </div>
      </div>`;
  }

  function setAdvisorOpen(open, restoreFocus) {
    advisorOpen = Boolean(open);
    const doc = getDoc();
    const btn = doc?.getElementById?.("v9RunAdvisorBtn");
    const pop = doc?.getElementById?.("v9RunAdvisorPopover");
    if (pop) pop.classList?.toggle?.("hidden", !advisorOpen);
    btn?.setAttribute?.("aria-expanded", String(advisorOpen));
    if (advisorOpen) pop?.focus?.();
    else if (restoreFocus) btn?.focus?.();
  }

  function bindCardEvents(card, bundle) {
    const doc = getDoc();
    const advBtn = doc?.getElementById?.("v9RunAdvisorBtn");
    const advClose = doc?.getElementById?.("v9RunAdvisorCloseBtn");
    const advCopy = doc?.getElementById?.("v9RunAdvisorCopyBtn");
    const limBtn = doc?.getElementById?.("v9BudgetLimitsBtn");
    advBtn?.addEventListener?.("click", (e) => {
      e.stopPropagation?.();
      setAdvisorOpen(!advisorOpen, false);
    });
    advClose?.addEventListener?.("click", () => setAdvisorOpen(false, true));
    advCopy?.addEventListener?.("click", () => {
      const txt = bundle?.run_advisor?.launch_card || "";
      if (txt && V9.copyText) V9.copyText(txt, "Launch card copied");
    });
    limBtn?.addEventListener?.("click", () => {
      V9.BudgetLimits?.openDialog?.({
        triggerEl: limBtn,
        budget: bundle?.gemini_api_budget || null,
        onSaved: () => { if (V9.state?.bundle) render(V9.state.bundle); },
      });
    });
    if (!outsideBound && doc && typeof doc.addEventListener === "function") {
      outsideBound = true;
      doc.addEventListener("click", (e) => {
        const wrap = doc.getElementById("v9RunAdvisorWrap");
        if (advisorOpen && wrap && typeof wrap.contains === "function" && !wrap.contains(e.target)) {
          setAdvisorOpen(false, false);
        }
      });
      doc.addEventListener("keydown", (e) => {
        if (e.key === "Escape" && advisorOpen && !doc.querySelector?.("dialog[open]")) {
          setAdvisorOpen(false, true);
        }
      });
    }
  }

  function render(bundle) {
    const doc = getDoc();
    const card = doc?.getElementById?.("v9LiveQuotaCard");
    if (!card) return;
    if (!bundle || typeof bundle !== "object") {
      lastBundle = null;
      advisorOpen = false;
      card.innerHTML = `<div class="v9-lq-head"><h2 id="v9LiveQuotaTitle" class="v9-card-title">Live Quota &amp; Burndown</h2></div><div class="v9-warmup-box">Waiting for quota telemetry</div>`;
      return;
    }
    lastBundle = bundle;
    const QC = V9.QuotaCards || {};
    const BD = V9.Burndown || {};
    const status = QC.computeOverallQuotaStatus ? QC.computeOverallQuotaStatus(bundle) : {
      gPool: {}, pPool: {}, g5: null, gw: null, p5: null, pw: null, isDimmed: false,
      pillHtml: "OK", pillAria: "", pillState: "nominal", pillCls: "v9-qr-pill is-ok", cardState: "nominal",
    };
    const windows = BD.extractBurndownWindows ? BD.extractBurndownWindows(bundle) : { "5h": [], "7d": [] };
    card.setAttribute?.("data-state", status.cardState || "nominal");

    const cells = [
      renderIdePoolCell({ poolKey: "google", poolTitle: "Gemini", winKey: "5h", winLabel: "5h", bucket: status.hasG ? status.g5 : null, poolObj: status.gPool, defWinSec: 18000, windows, isDimmed: status.isDimmed }),
      renderIdePoolCell({ poolKey: "claude", poolTitle: "Partner", winKey: "5h", winLabel: "5h", bucket: status.p5 || null, poolObj: status.pPool, defWinSec: 18000, windows, isDimmed: status.isDimmed }),
      renderApiBudgetCell(bundle.gemini_api_budget, "5h"),
      renderIdePoolCell({ poolKey: "google", poolTitle: "Gemini", winKey: "7d", winLabel: "7d", bucket: status.hasG ? status.gw : null, poolObj: status.gPool, defWinSec: 604800, windows, isDimmed: status.isDimmed }),
      renderIdePoolCell({ poolKey: "claude", poolTitle: "Partner", winKey: "7d", winLabel: "7d", bucket: status.pw || null, poolObj: status.pPool, defWinSec: 604800, windows, isDimmed: status.isDimmed }),
      renderApiBudgetCell(bundle.gemini_api_budget, "7d"),
    ].join("");

    card.innerHTML = `
      <div class="v9-lq-head">
        <div class="v9-lq-head-left">
          ${fuelGaugeIcon(status.pillState)}
          <h2 id="v9LiveQuotaTitle" class="v9-card-title">Live Quota &amp; Burndown</h2>
          <span class="v9-lq-status" data-state="${esc(status.pillState)}"${status.pillAria ? ` aria-label="${esc(status.pillAria)}"` : ""}>${status.pillHtml}</span>
        </div>
        <div class="v9-lq-head-right">
          ${renderAdvisorHeaderHtml(bundle)}
          ${renderBudgetHeaderHtml(bundle)}
        </div>
      </div>
      <div class="v9-lq-grid">${cells}</div>`;
    bindCardEvents(card, bundle);
  }

  function dispose() {
    lastBundle = null;
    advisorOpen = false;
    const card = getDoc()?.getElementById?.("v9LiveQuotaCard");
    if (card) card.innerHTML = "";
    V9.BudgetLimits?.closeDialog?.(false);
  }

  V9.LiveQuota = {
    render,
    dispose,
    setAdvisorOpen,
    selectCellSeries,
    computeVelocityProjection,
    formatRunAdvisorModel,
    getLastBundle: () => lastBundle,
  };
})();
