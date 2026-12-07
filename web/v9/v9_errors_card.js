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
  let currentBundle = null;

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
    Object.keys(HOP_LABELS).forEach((key) => {
      const row = byHop[key];
      const cnt = num(row && row.count);
      if (cnt > 0 && (!best || cnt > best.count)) {
        best = { key, label: HOP_LABELS[key] || String((row && row.label) || key), count: cnt };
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
    (byCat || []).forEach((c) => { map[c.key] = c; });
    return CATS.map((c, i) => {
      const r = map[c.key] || {};
      const cnt = num(r.count);
      const top = (r.top_models || [])[0];
      const catCell = c.key === "timeout_stream_drop" && (cnt > 0 || dropsTotal > 0)
        ? `<button type="button" class="v9-err-row-btn" data-v9-open-drops="1" aria-haspopup="dialog" aria-controls="v9DropsDrawer"><span class="v9-err-chev" aria-hidden="true">▸</span><span>${esc(c.label)}</span></button>`
        : `<span class="v9-cell-main">${esc(c.label)}</span>`;
      return `<tr>
        <td><span class="v9-swatch-dot" style="background:${COLORS[i]}"></span>${catCell}</td>
        <td class="num v9-mono-num">${fmtN(cnt)} <span class="v9-cell-sub">(${num(r.pct_of_calls).toFixed(2)}%)</span></td>
        <td class="v9-col-secondary">${esc(cnt > 0 ? sourcesText(r.sources) : "—")}</td>
        <td class="v9-col-secondary">${esc(cnt > 0 && top ? top.label : "—")}</td>
        <td class="num v9-mono-num">${esc(cnt > 0 ? lastSeenText(r.last_seen_ts) : "—")}</td>
      </tr>`;
    }).join("");
  }

  function renderForensicsBar(sd, cancTotal) {
    const dropsTotal = num(sd && sd.total);
    const topHop = topHopInfo(sd);
    const hopHint = topHop
      ? `<span class="v9-adj-pill">${esc(topHop.label)}: ${fmtN(topHop.count)}</span>`
      : `<span class="v9-cell-sub">(0 in window)</span>`;
    const cancChip = cancTotal > 0
      ? `<span class="v9-err-canceled-chip" title="User Stop, Send Immediately, or interrupted local tools — excluded from genuine disconnect rates">Canceled / Interrupted: <strong class="v9-mono-num">${fmtN(cancTotal)}</strong> <span class="v9-cell-sub">(excluded from error rate)</span></span>`
      : "";
    return `<div class="v9-err-drops-bar">
      <button type="button" class="v9-ghost-btn v9-ghost-btn-sm v9-err-chip" data-v9-open-drops="1">Stream Drops: <strong class="v9-mono-num">${fmtN(dropsTotal)}</strong> ${hopHint}</button>
      ${cancChip}
    </div>`;
  }

  function bindDrawerTriggers(host) {
    if (!host || typeof host.querySelectorAll !== "function") return;
    host.querySelectorAll("#v9OpenDropsDrawerBtn, [data-v9-open-drops]").forEach((el) => {
      el.addEventListener?.("click", () => {
        V9.ErrorsDrawer?.open?.({ triggerEl: el, bundle: currentBundle });
      });
    });
  }

  function renderProbeStrip(activeCnt, failedTools, probeCnt, errTakeaway, modelLabel) {
    if (probeCnt <= 0 && failedTools <= 0 && !errTakeaway) return "";
    const parts = [`<span class="v9-err-active-pill">Active-Run Errors: <strong>${esc(fmtN(activeCnt))}</strong></span>`];
    if (failedTools > 0) parts.push(`<span>Failed Tool Steps: <strong>${esc(fmtN(failedTools))}</strong></span>`);
    if (probeCnt > 0) parts.push(`<span class="v9-err-probe-pill">Startup Auth Probes Separated: ${esc(fmtN(probeCnt))}</span>`);
    const metricsHtml = `<div class="v9-hotspot-row">${parts.join(" · ")}</div>`;
    const modelLbl = String(modelLabel || "Hydrogen 4").trim() || "Hydrogen 4";
    const takeawayHtml = errTakeaway
      ? `<p class="v9-insight-takeaway"><span class="v9-insight-model">${esc(modelLbl)}</span>${esc(errTakeaway)}</p>`
      : "";
    return `<div class="v9-err-probe-strip">${metricsHtml}${takeawayHtml}</div>`;
  }

  function render(bundle) {
    const host = typeof document !== "undefined" ? document.getElementById("v9ErrorsCard") : null;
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
    const ad = (bundle && bundle.api_digest && typeof bundle.api_digest === "object") ? bundle.api_digest : {};
    const activeInfo = es.active_run_errors && typeof es.active_run_errors === "object" ? es.active_run_errors : {};
    const probeInfo = es.startup_probes && typeof es.startup_probes === "object" ? es.startup_probes : {};
    const activeCnt = num(activeInfo.count ?? es.total_genuine_errors ?? es.total_errors ?? 0);
    const failedTools = num(activeInfo.failed_tool_steps ?? 0);
    const probeCnt = num(probeInfo.count ?? 0);
    const errTakeaway = (activeCnt > 0 || failedTools > 0) ? String(ad.error_takeaway || ad.top_error_pattern || "").trim() : "";
    const probeStrip = renderProbeStrip(activeCnt, failedTools, probeCnt, errTakeaway, ad.model_label);
    const showAction = total > 0 || dropsTotal > 0 || cancTotal > 0 || Boolean(es.demo);
    const btnLabel = dropsTotal > 0 ? "Disconnect Details" : `View Disconnects (${fmtN(dropsTotal)})`;
    const actionHtml = showAction
      ? `<button type="button" id="v9OpenDropsDrawerBtn" class="v9-nav-btn v9-err-drawer-btn" aria-haspopup="dialog" aria-controls="v9DropsDrawer">${btnLabel}</button>`
      : "";
    const head = `<div class="v9-card-head"><div><h2 id="v9ErrorsTitle" class="v9-card-title">Model &amp; Connection Errors</h2>`
      + ` <span class="v9-card-sub">${fmtN(total)} errors across ${fmtN(calls)} calls · ${esc(succ)}% success</span></div>`
      + `<div class="v9-err-head-right">${actionHtml}</div></div>`;
    if (total === 0 && dropsTotal === 0) {
      const bar = cancTotal > 0 ? renderForensicsBar(sd, cancTotal) : "";
      host.innerHTML = `${head}${bar}${probeStrip}<div class="v9-err-calm" role="status">0 model or connection errors across ${fmtN(calls)} calls in this window</div>`;
      bindDrawerTriggers(host);
      return;
    }
    host.innerHTML = `${head}${renderForensicsBar(sd, cancTotal)}${probeStrip}${total > 0 ? renderStrip(es.daily_stacked) : ""}
      <div class="va-table-wrap v9-table-scroll" tabindex="0" role="region" aria-label="Errors by category">
        <table class="v9-table booktabs">
          <thead><tr><th scope="col">Category</th><th scope="col" class="num">Count (% of calls)</th><th scope="col" class="v9-col-secondary">Source</th><th scope="col" class="v9-col-secondary">Top affected model</th><th scope="col" class="num">Last seen</th></tr></thead>
          <tbody>${renderRows(es.by_category, dropsTotal)}</tbody>
        </table>
      </div>`;
    bindDrawerTriggers(host);
  }

  V9.ErrorsCard = { render, sourceLabel, lastSeenText };
})();
