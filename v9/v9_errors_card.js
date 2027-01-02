/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 -- Model & Connection Errors Card (daily stacked strip, 5-category table & disconnect drawer trigger) */
(() => {
  const root = typeof window !== "undefined" ? window : globalThis;
  const V9 = (root.AgyV9 = root.AgyV9 || {});
  const CATS = [
    { key: "rate_limit_429", label: "Rate Limit 429" },
    { key: "provider_overload_5xx", label: "Provider Overload 5xx" },
    { key: "timeout_stream_drop", label: "Timeout or Stream Drop" },
    { key: "context_token_limit", label: "Context or Token Limit" },
    { key: "auth_budget_offline", label: "Auth, Budget or Offline Gate" },
  ];
  const HOP_LABELS = {
    ls_or_container_restart: "LS / Container Restart",
    idle_stream_cliff_30_120s: "Idle Stream Cliff (30\u2013120s)",
    headless_launcher_cap_240s: "Headless Cap (240s)",
    provider_stream_reset: "Provider Stream Reset",
  };
  const COLORS = ["var(--v9-chart-1, #2563EB)", "var(--v9-chart-2, #0F766E)", "var(--v9-chart-3, #7C3AED)", "var(--v9-chart-4, #B45309)", "var(--v9-chart-5, #BE123C)"];
  const esc = (s) => (V9.escHtml ? V9.escHtml(s) : String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c])));
  const num = (v) => (Number.isFinite(Number(v)) ? Number(v) : 0);
  const fmtN = (v) => (V9.fmtNum ? V9.fmtNum(v) : String(Math.round(num(v))));
  const ERR_TOKENS = {
    unused_mcps: "Unused MCPs", active_run_errors: "Active-Run Errors", timeout_stream_drop: "Timeout or Stream Drop",
    provider_overload_5xx: "Provider Overload 5xx", failed_tool_steps: "Failed Tool Steps", startup_probes: "Startup Probes",
    rate_limit_429: "Rate Limit 429", context_token_limit: "Context or Token Limit", auth_budget_offline: "Auth, Budget or Offline Gate",
    auth_budget_gate: "Auth, Budget or Offline Gate", provider_stream_reset: "Provider Stream Reset",
  };
  const ERR_ACRO = new Set(["mcp", "mcps", "kb", "mb", "gb", "api", "id", "ls", "ui", "rpc", "sse", "ide"]);
  let currentBundle = null;
  let lastErrArgs = null;
  let stripRo = null;
  let stripTarget = null;
  let stripHost = null;
  let stripRafId = 0;
  let lastStripW = 0;
  let lastStripH = 0;

  function humanizeSnakeCase(text) {
    const raw = String(text == null ? "" : text);
    if (!raw) return "";
    return raw.replace(/(?<![./])\b([a-z0-9]+(?:_[a-z0-9]+)+)\b(?!\.[a-z0-9]{1,6}\b)/gi, (tok) => {
      const low = tok.toLowerCase();
      return ERR_TOKENS[low] || low.split("_").filter(Boolean).map((w) => (ERR_ACRO.has(w) ? (w === "mcps" ? "MCPs" : w.toUpperCase()) : (/^\d+(?:xx|s|ms|kb)?$/i.test(w) ? w : w[0].toUpperCase() + w.slice(1)))).join(" ");
    });
  }

  function formatTopModelLabel(top) {
    if (!top) return "\u2014";
    const normFn = typeof V9.UiShared?.normalizeModelLabel === "function" ? V9.UiShared.normalizeModelLabel : null;
    const raw = typeof top === "object" ? (top.label || top.short_label || top.model_key || top.key || "") : String(top);
    const direct = normFn ? normFn(top) : "";
    if (direct && direct !== String(raw).trim()) return direct;
    const hum = humanizeSnakeCase(direct || raw);
    return (normFn ? normFn(hum) : "") || hum || "\u2014";
  }

  function sourceLabel(src) {
    const s = String(src || "").toLowerCase();
    if (s.includes("gemini_api") || s.includes("cloud_review") || s.includes("budget")) return "Gemini API";
    if (s.includes("launcher") || s.includes("host") || s.includes("bridge")) return "Launcher";
    return "IDE";
  }

  function sourcesText(sources) {
    const set = [];
    (sources || []).forEach((s) => { const l = sourceLabel(s); if (!set.includes(l)) set.push(l); });
    return set.length ? set.join(", ") : "\u2014";
  }

  function lastSeenText(ts) {
    const t = num(ts);
    if (t <= 0) return "\u2014";
    const sec = Math.max(0, Date.now() / 1000 - t);
    if (sec < 90) return "just now";
    if (sec < 3600) return `${Math.round(sec / 60)}m ago`;
    if (sec < 86400) return `${Math.round(sec / 3600)}h ago`;
    return `${Math.round(sec / 86400)}d ago`;
  }

  function topHopInfo(sd) {
    const byHop = sd && sd.by_hop && typeof sd.by_hop === "object" ? sd.by_hop : {};
    let best = null;
    Object.keys(byHop).forEach((key) => {
      const row = byHop[key];
      const cnt = num(row && row.count);
      if (cnt > 0 && (!best || cnt > best.count)) {
        best = { key, label: HOP_LABELS[key] || humanizeSnakeCase((row && row.label) || key), count: cnt };
      }
    });
    return best;
  }

  function formatStripRangeLabels(rows) {
    if (!rows.length) return { first: "", mid: "", last: "", isHourly: false };
    const sRaw = String(rows[0]?.date || ""), eRaw = String(rows[rows.length - 1]?.date || "");
    const mRaw = rows.length >= 3 ? String(rows[Math.floor(rows.length / 2)]?.date || "") : "";
    const isHourly = sRaw.includes(" ") || eRaw.includes(" ");
    if (isHourly) {
      const [sDate, sTime = "00:00"] = sRaw.split(" ");
      const [eDate, eTime = "23:00"] = eRaw.split(" ");
      const [mDate = "", mTime = ""] = mRaw ? mRaw.split(" ") : [];
      if (sDate === eDate) {
        if (sTime !== eTime) {
          const mid = mTime && mTime !== sTime && mTime !== eTime ? mTime : "";
          return { first: sTime, mid, last: eTime, isHourly: true };
        }
        return { first: `${sDate.slice(5)} ${sTime}`, mid: "", last: "", isHourly: true };
      }
      const first = `${sDate.slice(5)} ${sTime}`, last = `${eDate.slice(5)} ${eTime}`;
      const mLbl = mDate ? `${mDate.slice(5)} ${mTime || "00:00"}` : "";
      const mid = mLbl && mLbl !== first && mLbl !== last ? mLbl : "";
      return { first, mid, last, isHourly: true };
    }
    const sShort = sRaw.slice(5), eShort = eRaw.slice(5);
    if (rows.length === 1 || sShort === eShort) {
      return { first: `${sShort} 00:00`, mid: "", last: `${eShort} 23:59`, isHourly: false };
    }
    const mShort = mRaw ? mRaw.slice(5) : "";
    const mid = mShort && mShort !== sShort && mShort !== eShort ? mShort : "";
    return { first: sShort, mid, last: eShort, isHourly: false };
  }

  function formatYTick(val) {
    const n = num(val);
    if (n <= 0) return "0";
    return Number.isInteger(n) ? fmtN(n) : n.toFixed(1);
  }

  function measureStripCanvas(el) {
    if (!el) return { w: 640, h: 160, measured: false };
    const rect = typeof el.getBoundingClientRect === "function" ? el.getBoundingClientRect() : null;
    const rawW = Number(el.clientWidth || (rect && rect.width) || 0);
    const rawH = Number(el.clientHeight || (rect && rect.height) || 0);
    return {
      w: Math.max(280, Math.round(rawW || 640)),
      h: Math.max(88, Math.round(rawH || 160)),
      measured: rawW > 0 || rawH > 0,
    };
  }

  function disconnectStripObserver() {
    if (stripRafId) {
      const cancelRaf = typeof root.cancelAnimationFrame === "function" ? root.cancelAnimationFrame.bind(root) : clearTimeout;
      cancelRaf(stripRafId);
      stripRafId = 0;
    }
    if (stripRo) { stripRo.disconnect(); stripRo = null; }
    stripTarget = null;
    stripHost = null;
    lastErrArgs = null;
    lastStripW = 0;
    lastStripH = 0;
  }

  function renderStripBars(rows, maxTotal, w, h, padT, axisY) {
    const bw = rows.length ? w / rows.length : w;
    const maxBarW = Math.max(14, Math.min(24, Math.round(w / 64)));
    const barW = Math.min(maxBarW, Math.max(2, bw * 0.72));
    const ph = Math.max(1, axisY - padT);
    const rawCats = CATS.map((c, ci) => ({ key: c.key, label: c.label, color: COLORS[ci], type: "bar", stack: "err", data: rows.map((r) => num(r && r[c.key])) }));
    const orderedCats = typeof V9.UiShared?.sortStackedSeriesLargestAtBottom === "function"
      ? V9.UiShared.sortStackedSeriesLargestAtBottom(rawCats)
      : rawCats.slice().sort((a, b) => b.data.reduce((s, v) => s + v, 0) - a.data.reduce((s, v) => s + v, 0));
    return rows.map((r, i) => {
      let y = axisY;
      const x = (i * bw + (bw - barW) / 2).toFixed(1), total = num(r.total) || CATS.reduce((acc, c) => acc + num(r[c.key]), 0);
      const rects = orderedCats.map((c) => {
        const v = num(c.data[i]);
        if (v <= 0) return "";
        const bh = (v / maxTotal) * ph;
        y -= bh;
        return `<rect class="v9-err-plot-bar" x="${x}" y="${y.toFixed(1)}" width="${barW.toFixed(1)}" height="${bh.toFixed(1)}" fill="${c.color}" stroke="none" stroke-width="0"><title>${esc(r.date)} \u00b7 ${total} errors \u00b7 ${esc(c.label)}: ${v}</title></rect>`;
      }).join("");
      if (rects || total <= 0) return rects;
      const bh = (total / maxTotal) * ph;
      return `<rect class="v9-err-plot-bar" x="${x}" y="${(axisY - bh).toFixed(1)}" width="${barW.toFixed(1)}" height="${bh.toFixed(1)}" fill="${COLORS[0]}" stroke="none" stroke-width="0"><title>${esc(r.date)} \u00b7 ${total} errors</title></rect>`;
    }).join("");
  }

  function renderStrip(daily, dims) {
    const rows = Array.isArray(daily) ? daily.slice(-60) : [];
    const rowTotal = (r) => num(r && r.total) || CATS.reduce((acc, c) => acc + num(r && r[c.key]), 0);
    if (!rows.length || !rows.some((r) => rowTotal(r) > 0)) return "";
    const maxTotal = Math.max(1, ...rows.map(rowTotal));
    const midVal = (maxTotal % 2 === 1 && maxTotal < 20) ? maxTotal / 2 : Math.round(maxTotal / 2);
    const w = Math.max(280, Math.round(num(dims && dims.w) || 640));
    const h = Math.max(88, Math.round(num(dims && dims.h) || 160));
    const padT = Math.max(4, Math.round(h * 0.04));
    const padB = Math.max(2, Math.round(h * 0.02));
    const axisY = Math.round(h - padB) - 0.5;
    const ph = Math.max(1, axisY - padT);
    const dash = w < 420 ? "2 3" : "3 3";
    const gridLines = [0, 1, 2, 3].map((k) => {
      const gy = (Math.round(padT + (ph * k) / 4) + 0.5).toFixed(1);
      return `<line class="v9-err-plot-grid" x1="0" y1="${gy}" x2="${w}" y2="${gy}" stroke="var(--border-hairline)" stroke-width="1" stroke-dasharray="${dash}" />`;
    }).join("");
    const bars = renderStripBars(rows, maxTotal, w, h, padT, axisY);
    const { first, mid, last, isHourly } = formatStripRangeLabels(rows);
    const aria = `${isHourly ? "Hourly" : "Daily"} errors stacked by category, peak ${maxTotal} per ${isHourly ? "bucket" : "day"}`;
    const xItems = [`<span class="v9-err-plot-xlabel is-start">${esc(first)}</span>`, mid ? `<span class="v9-err-plot-xlabel is-mid">${esc(mid)}</span>` : "", last ? `<span class="v9-err-plot-xlabel is-end">${esc(last)}</span>` : ""].join("");
    return `<div class="v9-err-plot-wrap"><div class="v9-err-plot-y" aria-hidden="true">`
      + `<span class="v9-err-plot-ytick is-max">${esc(formatYTick(maxTotal))}</span><span class="v9-err-plot-ytick is-mid">${esc(formatYTick(midVal))}</span><span class="v9-err-plot-ytick is-zero">0</span></div>`
      + `<div class="v9-err-plot-canvas"><svg class="v9-err-strip" viewBox="0 0 ${w} ${h}" width="${w}" height="${h}" role="img" aria-label="${esc(aria)}">`
      + `${gridLines}<line class="v9-err-plot-axis" x1="0" y1="${axisY.toFixed(1)}" x2="${w}" y2="${axisY.toFixed(1)}" stroke="var(--border-strong)" stroke-width="1" />${bars}</svg></div>`
      + `<div class="v9-err-plot-x" aria-hidden="true">${xItems}</div></div>`;
  }

  function redrawStripIfResized() {
    if (!lastErrArgs || !stripTarget || !stripHost) { disconnectStripObserver(); return; }
    if (stripTarget.isConnected === false || stripHost.isConnected === false) { disconnectStripObserver(); return; }
    if (typeof stripHost.querySelector === "function") {
      const activeChart = stripHost.querySelector("#v9ErrorChart");
      if (!activeChart || activeChart !== stripTarget) { disconnectStripObserver(); return; }
    }
    const canvasEl = (typeof stripTarget.querySelector === "function" && stripTarget.querySelector(".v9-err-plot-canvas")) || stripTarget;
    const next = measureStripCanvas(canvasEl);
    if (!next.measured) return;
    if (Math.abs(next.w - lastStripW) < 2 && Math.abs(next.h - lastStripH) < 2) return;
    lastStripW = next.w;
    lastStripH = next.h;
    stripTarget.innerHTML = renderStrip(lastErrArgs.daily, next);
  }

  function attachStripObserver(host, chartEl) {
    if (!host || !chartEl || !lastErrArgs) { disconnectStripObserver(); return; }
    stripHost = host;
    stripTarget = chartEl;
    redrawStripIfResized();
    if (typeof root.ResizeObserver !== "function" || !stripTarget) return;
    const raf = typeof root.requestAnimationFrame === "function" ? root.requestAnimationFrame.bind(root) : (fn) => setTimeout(fn, 16);
    stripRo = new root.ResizeObserver(() => {
      if (stripRafId) return;
      stripRafId = raf(() => {
        stripRafId = 0;
        redrawStripIfResized();
      });
    });
    stripRo.observe(stripTarget);
  }

  function renderRows(byCat, dropsTotal) {
    const map = {};
    (byCat || []).forEach((c) => { if (c && c.key) map[c.key] = c; });
    if (!map.auth_budget_offline && map.auth_budget_gate) map.auth_budget_offline = map.auth_budget_gate;
    return CATS.map((c, i) => {
      const r = map[c.key] || {}, cnt = num(r.count), top = (r.top_models || [])[0], lbl = humanizeSnakeCase(c.label);
      const startupTag = c.key === "auth_budget_offline" ? ` <span class="v9-err-startup-tag">Startup probes</span>` : "";
      const isDropBtn = c.key === "timeout_stream_drop" && (cnt > 0 || dropsTotal > 0);
      const firstCell = isDropBtn
        ? `<span style="display:inline-flex;align-items:center;gap:0.35rem;"><span class="v9-swatch-dot" style="background:${COLORS[i]};margin-inline-end:0"></span><button type="button" class="v9-err-row-btn" data-v9-open-drops="1" aria-haspopup="dialog" aria-controls="v9DropsDrawer"><span>${esc(lbl)}</span></button></span>`
        : `<span class="v9-swatch-dot" style="background:${COLORS[i]}"></span><span class="v9-cell-main">${esc(lbl)}</span>${startupTag}`;
      return `<tr>`
        + `<td>${firstCell}</td>`
        + `<td class="num v9-mono-num">${fmtN(cnt)} <span class="v9-cell-sub">(${num(r.pct_of_calls).toFixed(2)}%)</span></td>`
        + `<td class="v9-col-secondary">${esc(cnt > 0 ? sourcesText(r.sources) : "\u2014")}</td>`
        + `<td class="v9-col-secondary">${esc(cnt > 0 && top ? formatTopModelLabel(top) : "\u2014")}</td>`
        + `<td class="num v9-mono-num">${esc(cnt > 0 ? lastSeenText(r.last_seen_ts) : "\u2014")}</td></tr>`;
    }).join("");
  }

  function renderSummaryStrip(activeRunCount, streamDropCount, topHop, startupProbeCount, canceledCount) {
    const dropSub = streamDropCount > 0 && topHop ? `<span class="v9-err-kpi-sub">${esc(humanizeSnakeCase(topHop.label))}</span>` : "";
    return `<div id="v9ErrorSummary" class="v9-err-summary-strip v9-err-stat-strip">`
      + `<div class="v9-err-kpi v9-err-stat-cell" data-err-kpi="active"><span class="v9-err-kpi-label">Active-Run Errors</span><strong class="v9-err-kpi-val v9-mono-num">${fmtN(activeRunCount)}</strong></div>`
      + `<button type="button" class="v9-err-kpi v9-err-kpi-btn v9-err-stat-cell" data-err-kpi="drops" data-v9-open-drops="1" aria-haspopup="dialog" aria-controls="v9DropsDrawer"><span class="v9-err-kpi-label">Stream Drops</span><strong class="v9-err-kpi-val v9-mono-num">${fmtN(streamDropCount)}</strong>${dropSub}</button>`
      + `<div class="v9-err-kpi v9-err-stat-cell" data-err-kpi="probes"><span class="v9-err-kpi-label">Startup Auth Probes (Excluded)</span><strong class="v9-err-kpi-val v9-mono-num">${fmtN(startupProbeCount)}</strong></div>`
      + `<div class="v9-err-kpi v9-err-stat-cell" data-err-kpi="canceled"><span class="v9-err-kpi-label">Canceled</span><strong class="v9-err-kpi-val v9-mono-num">${fmtN(canceledCount)}</strong></div>`
      + `</div>`;
  }

  function bindDrawerTriggers(host) {
    if (!host || typeof host.querySelectorAll !== "function") return;
    host.querySelectorAll("#v9OpenDropsDrawerBtn, [data-v9-open-drops]").forEach((el) => {
      el.addEventListener?.("click", () => {
        V9.ErrorsDrawer?.open?.({ triggerEl: el, bundle: currentBundle });
      });
    });
  }

  function hideErrorInsightEl() {
    const insightEl = typeof document !== "undefined" ? document.getElementById("v9ErrorInsight") : null;
    if (insightEl) { insightEl.innerHTML = ""; insightEl.classList?.add("hidden"); }
  }

  function render(bundle) {
    const host = typeof document !== "undefined" ? document.getElementById("v9ErrorsCard") : null;
    hideErrorInsightEl();
    if (!host) { disconnectStripObserver(); return; }
    const es = bundle && bundle.error_summary;
    if (!es) {
      disconnectStripObserver();
      currentBundle = null;
      host.classList.add("hidden");
      host.innerHTML = "";
      return;
    }
    currentBundle = bundle;
    host.classList.remove("hidden");
    const total = num(es.total_errors), calls = num(es.total_calls), succ = num(es.success_rate_pct).toFixed(2);
    const sd = es.stream_drops && typeof es.stream_drops === "object" ? es.stream_drops : {};
    const canc = es.canceled_interrupted && typeof es.canceled_interrupted === "object" ? es.canceled_interrupted : {};
    const dropsTotal = num(sd.total), cancTotal = num(canc.total);
    const activeInfo = es.active_run_errors && typeof es.active_run_errors === "object" ? es.active_run_errors : {};
    const probeInfo = es.startup_probes && typeof es.startup_probes === "object" ? es.startup_probes : {};
    const activeCnt = num(activeInfo.count ?? es.total_genuine_errors ?? es.total_errors ?? 0);
    const probeCnt = num(probeInfo.count ?? 0);
    const summaryHtml = renderSummaryStrip(activeCnt, dropsTotal, topHopInfo(sd), probeCnt, cancTotal);
    const showAction = total > 0 || dropsTotal > 0 || cancTotal > 0 || Boolean(es.demo);
    const btnLabel = dropsTotal > 0 ? "Disconnect Details" : `View Disconnects (${fmtN(dropsTotal)})`;
    const actionHtml = showAction
      ? `<button type="button" id="v9OpenDropsDrawerBtn" class="v9-nav-btn v9-err-drawer-btn" aria-haspopup="dialog" aria-controls="v9DropsDrawer">${btnLabel}</button>`
      : "";
    const head = `<div class="v9-card-head"><div><h2 id="v9ErrorsTitle" class="v9-card-title">Model &amp; Connection Errors</h2>`
      + ` <span class="v9-card-sub">${fmtN(total)} errors across ${fmtN(calls)} calls \u00b7 ${esc(succ)}% success</span></div>`
      + `<div class="v9-err-head-right">${actionHtml}</div></div>`;
    if (total === 0 && dropsTotal === 0) {
      disconnectStripObserver();
      host.innerHTML = `${head}${summaryHtml}<div class="v9-err-calm" role="status">0 model or connection errors across ${fmtN(calls)} calls in this window</div>`;
    } else {
      const prevCanvas = typeof host.querySelector === "function" ? host.querySelector("#v9ErrorChart .v9-err-plot-canvas") : null;
      const initialDims = prevCanvas ? measureStripCanvas(prevCanvas) : { w: 640, h: 160, measured: false };
      disconnectStripObserver();
      const initialStripHtml = total > 0 ? renderStrip(es.daily_stacked, initialDims) : "";
      const chartHtml = total > 0 ? `<div id="v9ErrorChart">${initialStripHtml}</div>` : "";
      host.innerHTML = `${head}${summaryHtml}${chartHtml}
      <div id="v9ErrorList" class="va-table-wrap v9-table-scroll" tabindex="0" role="region" aria-label="Errors by category">
        <table class="v9-table booktabs">
          <thead><tr><th scope="col">Category</th><th scope="col" class="num">Count (% of calls)</th><th scope="col" class="v9-col-secondary">Source</th><th scope="col" class="v9-col-secondary">Top affected model</th><th scope="col" class="num">Last seen</th></tr></thead>
          <tbody>${renderRows(es.by_category, dropsTotal)}</tbody>
        </table>
      </div>`;
      if (initialStripHtml) {
        lastErrArgs = { daily: es.daily_stacked };
        lastStripW = initialDims.w;
        lastStripH = initialDims.h;
        const chartEl = typeof host.querySelector === "function"
          ? host.querySelector("#v9ErrorChart")
          : (typeof document !== "undefined" ? document.getElementById("v9ErrorChart") : null);
        attachStripObserver(host, chartEl);
      }
    }
    bindDrawerTriggers(host);
    (typeof window !== "undefined" ? window : root).AgyV9?.PlotHelp?.attach?.("errors", host.querySelector?.("#v9ErrorsTitle"));
  }

  function reset() {
    disconnectStripObserver();
    currentBundle = null;
  }

  V9.ErrorsCard = { render, reset, dispose: reset, sourceLabel, lastSeenText, humanizeSnakeCase };
})();
