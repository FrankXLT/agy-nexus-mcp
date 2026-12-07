/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 — Model & Connection Errors Card (daily stacked strip, 5-category table & disconnect drawer trigger) */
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
    idle_stream_cliff_30_120s: "Idle Stream Cliff (30–120s)",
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

  function humanizeSnakeCase(text) {
    const raw = String(text == null ? "" : text);
    if (!raw) return "";
    return raw.replace(/(?<![./])\b([a-z0-9]+(?:_[a-z0-9]+)+)\b(?!\.[a-z0-9]{1,6}\b)/gi, (tok) => {
      const low = tok.toLowerCase();
      return ERR_TOKENS[low] || low.split("_").filter(Boolean).map((w) => (ERR_ACRO.has(w) ? (w === "mcps" ? "MCPs" : w.toUpperCase()) : (/^\d+(?:xx|s|ms|kb)?$/i.test(w) ? w : w[0].toUpperCase() + w.slice(1)))).join(" ");
    });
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
    return set.length ? set.join(", ") : "—";
  }

  function lastSeenText(ts) {
    const t = num(ts);
    if (t <= 0) return "—";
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
    if (!rows.length) return { first: "", last: "", isHourly: false };
    const sRaw = String(rows[0]?.date || ""), eRaw = String(rows[rows.length - 1]?.date || "");
    const isHourly = sRaw.includes(" ") || eRaw.includes(" ");
    if (isHourly) {
      const [sDate, sTime = "00:00"] = sRaw.split(" ");
      const [eDate, eTime = "23:00"] = eRaw.split(" ");
      if (sDate === eDate) {
        if (sTime !== eTime) return { first: sTime, last: eTime, isHourly: true };
        return { first: `${sDate.slice(5)} ${sTime}`, last: "", isHourly: true };
      }
      return { first: `${sDate.slice(5)} ${sTime}`, last: `${eDate.slice(5)} ${eTime}`, isHourly: true };
    }
    const sShort = sRaw.slice(5), eShort = eRaw.slice(5);
    if (rows.length === 1 || sShort === eShort) {
      return { first: `${sShort} 00:00`, last: `${eShort} 23:59`, isHourly: false };
    }
    return { first: sShort, last: eShort, isHourly: false };
  }

  function renderStrip(daily) {
    const rows = Array.isArray(daily) ? daily.slice(-60) : [];
    const hasBars = rows.some((r) => (num(r.total) || CATS.reduce((acc, c) => acc + num(r[c.key]), 0)) > 0);
    if (!rows.length || !hasBars) return "";
    const max = Math.max(1, ...rows.map((r) => num(r.total)));
    const w = 1280, h = 90, padB = 14, padT = 4;
    const bw = rows.length ? w / rows.length : w;
    const barW = Math.min(18, Math.max(2, bw * 0.72));
    const ph = h - padB - padT;
    const bars = rows.map((r, i) => {
      let y = h - padB;
      const x = (i * bw + (bw - barW) / 2).toFixed(1);
      const total = num(r.total) || CATS.reduce((acc, c) => acc + num(r[c.key]), 0);
      const rects = CATS.map((c, ci) => {
        const v = num(r[c.key]);
        if (v <= 0) return "";
        const bh = (v / max) * ph;
        y -= bh;
        return `<rect x="${x}" y="${y.toFixed(1)}" width="${barW.toFixed(1)}" height="${bh.toFixed(1)}" style="max-inline-size:20px" fill="${COLORS[ci]}"><title>${esc(r.date)} · ${total} errors · ${esc(c.label)}: ${v}</title></rect>`;
      }).join("");
      if (rects || total <= 0) return rects;
      const bh = (total / max) * ph;
      return `<rect x="${x}" y="${(h - padB - bh).toFixed(1)}" width="${barW.toFixed(1)}" height="${bh.toFixed(1)}" style="max-inline-size:20px" fill="${COLORS[0]}"><title>${esc(r.date)} · ${total} errors</title></rect>`;
    }).join("");
    const { first, last, isHourly } = formatStripRangeLabels(rows);
    const aria = `${isHourly ? "Hourly" : "Daily"} errors stacked by category, peak ${max} per ${isHourly ? "bucket" : "day"}`;
    return `<svg class="v9-err-strip" viewBox="0 0 ${w} ${h}" preserveAspectRatio="none" role="img" aria-label="${esc(aria)}">`
      + `<line x1="0" y1="${h - padB}" x2="${w}" y2="${h - padB}" stroke="var(--border-strong)" />${bars}`
      + `<text x="0" y="${h - 3}" font-size="9" fill="var(--text-muted)" font-family="var(--font-mono)">${esc(first)}</text>`
      + `<text x="${w}" y="${h - 3}" text-anchor="end" font-size="9" fill="var(--text-muted)" font-family="var(--font-mono)">${esc(last)}</text></svg>`;
  }

  function renderRows(byCat, dropsTotal) {
    const map = {};
    (byCat || []).forEach((c) => { if (c && c.key) map[c.key] = c; });
    if (!map.auth_budget_offline && map.auth_budget_gate) map.auth_budget_offline = map.auth_budget_gate;
    return CATS.map((c, i) => {
      const r = map[c.key] || {};
      const cnt = num(r.count);
      const top = (r.top_models || [])[0];
      const lbl = humanizeSnakeCase(c.label);
      const startupTag = c.key === "auth_budget_offline" ? ` <span class="v9-err-startup-tag">Startup probes</span>` : "";
      const catCell = c.key === "timeout_stream_drop" && (cnt > 0 || dropsTotal > 0)
        ? `<button type="button" class="v9-err-row-btn" data-v9-open-drops="1" aria-haspopup="dialog" aria-controls="v9DropsDrawer"><span class="v9-err-chev" aria-hidden="true">▸</span><span>${esc(lbl)}</span></button>`
        : `<span class="v9-cell-main">${esc(lbl)}</span>${startupTag}`;
      return `<tr>
        <td><span class="v9-swatch-dot" style="background:${COLORS[i]}"></span>${catCell}</td>
        <td class="num v9-mono-num">${fmtN(cnt)} <span class="v9-cell-sub">(${num(r.pct_of_calls).toFixed(2)}%)</span></td>
        <td class="v9-col-secondary">${esc(cnt > 0 ? sourcesText(r.sources) : "—")}</td>
        <td class="v9-col-secondary">${esc(cnt > 0 && top ? humanizeSnakeCase(top.label) : "—")}</td>
        <td class="num v9-mono-num">${esc(cnt > 0 ? lastSeenText(r.last_seen_ts) : "—")}</td>
      </tr>`;
    }).join("");
  }

  function renderSummaryStrip(activeRunCount, streamDropCount, topHop, startupProbeCount, canceledCount) {
    const dropSub = streamDropCount > 0 && topHop ? `<span class="v9-err-kpi-sub">${esc(humanizeSnakeCase(topHop.label))}</span>` : "";
    return `<div id="v9ErrorSummary" class="v9-err-summary-strip">`
      + `<div class="v9-err-kpi"><span class="v9-err-kpi-label">Active-Run Errors</span><strong class="v9-err-kpi-val v9-mono-num">${fmtN(activeRunCount)}</strong></div>`
      + `<button type="button" class="v9-err-kpi v9-err-kpi-btn" data-v9-open-drops="1" aria-haspopup="dialog" aria-controls="v9DropsDrawer"><span class="v9-err-kpi-label">Stream Drops</span><strong class="v9-err-kpi-val v9-mono-num">${fmtN(streamDropCount)}</strong>${dropSub}</button>`
      + `<div class="v9-err-kpi"><span class="v9-err-kpi-label">Startup Auth Probes (Excluded)</span><strong class="v9-err-kpi-val v9-mono-num">${fmtN(startupProbeCount)}</strong></div>`
      + `<div class="v9-err-kpi"><span class="v9-err-kpi-label">Canceled</span><strong class="v9-err-kpi-val v9-mono-num">${fmtN(canceledCount)}</strong></div>`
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
    if (!host) return;
    const es = bundle && bundle.error_summary;
    if (!es) {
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
      + ` <span class="v9-card-sub">${fmtN(total)} errors across ${fmtN(calls)} calls · ${esc(succ)}% success</span></div>`
      + `<div class="v9-err-head-right">${actionHtml}</div></div>`;
    if (total === 0 && dropsTotal === 0) {
      host.innerHTML = `${head}${summaryHtml}<div class="v9-err-calm" role="status">0 model or connection errors across ${fmtN(calls)} calls in this window</div>`;
      bindDrawerTriggers(host);
      return;
    }
    const chartHtml = total > 0 ? `<div id="v9ErrorChart">${renderStrip(es.daily_stacked)}</div>` : "";
    host.innerHTML = `${head}${summaryHtml}${chartHtml}
      <div id="v9ErrorList" class="va-table-wrap v9-table-scroll" tabindex="0" role="region" aria-label="Errors by category">
        <table class="v9-table booktabs">
          <thead><tr><th scope="col">Category</th><th scope="col" class="num">Count (% of calls)</th><th scope="col" class="v9-col-secondary">Source</th><th scope="col" class="v9-col-secondary">Top affected model</th><th scope="col" class="num">Last seen</th></tr></thead>
          <tbody>${renderRows(es.by_category, dropsTotal)}</tbody>
        </table>
      </div>`;
    bindDrawerTriggers(host);
  }

  V9.ErrorsCard = { render, sourceLabel, lastSeenText, humanizeSnakeCase };
})();
