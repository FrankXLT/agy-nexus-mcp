/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 — Model & Connection Errors Card (daily stacked strip + 5-category table) */
(() => {
  const V9 = (window.AgyV9 = window.AgyV9 || {});
  const CATS = [
    { key: "rate_limit_429", label: "Rate Limit 429" },
    { key: "provider_overload_5xx", label: "Provider Overload 5xx" },
    { key: "timeout_stream_drop", label: "Timeout or Stream Drop" },
    { key: "context_token_limit", label: "Context or Token Limit" },
    { key: "auth_budget_offline", label: "Auth, Budget or Offline Gate" },
  ];
  const COLORS = ["var(--v9-chart-1, #2563EB)", "var(--v9-chart-2, #0F766E)", "var(--v9-chart-3, #7C3AED)", "var(--v9-chart-4, #B45309)", "var(--v9-chart-5, #BE123C)"];
  const esc = (s) => (V9.escHtml ? V9.escHtml(s) : String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c])));
  const num = (v) => (Number.isFinite(Number(v)) ? Number(v) : 0);
  const fmtN = (v) => (V9.fmtNum ? V9.fmtNum(v) : String(Math.round(num(v))));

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

  function renderStrip(daily) {
    const rows = Array.isArray(daily) ? daily.slice(-60) : [];
    const max = Math.max(1, ...rows.map((r) => num(r.total)));
    const w = 640, h = 90, padB = 14, padT = 4;
    const bw = rows.length ? w / rows.length : w;
    const ph = h - padB - padT;
    const bars = rows.map((r, i) => {
      let y = h - padB;
      return CATS.map((c, ci) => {
        const v = num(r[c.key]);
        if (v <= 0) return "";
        const bh = (v / max) * ph;
        y -= bh;
        return `<rect x="${(i * bw + bw * 0.14).toFixed(1)}" y="${y.toFixed(1)}" width="${(bw * 0.72).toFixed(1)}" height="${bh.toFixed(1)}" fill="${COLORS[ci]}"><title>${esc(r.date)} · ${esc(c.label)}: ${v}</title></rect>`;
      }).join("");
    }).join("");
    const first = rows[0] ? esc(String(rows[0].date).slice(5)) : "";
    const last = rows.length ? esc(String(rows[rows.length - 1].date).slice(5)) : "";
    return `<svg class="v9-err-strip" viewBox="0 0 ${w} ${h}" preserveAspectRatio="none" role="img" aria-label="Daily errors stacked by category, peak ${max} per day">`
      + `<line x1="0" y1="${h - padB}" x2="${w}" y2="${h - padB}" stroke="var(--border-strong)" />${bars}`
      + `<text x="0" y="${h - 3}" font-size="9" fill="var(--text-muted)" font-family="var(--font-mono)">${first}</text>`
      + `<text x="${w}" y="${h - 3}" text-anchor="end" font-size="9" fill="var(--text-muted)" font-family="var(--font-mono)">${last}</text></svg>`;
  }

  function renderRows(byCat) {
    const map = {};
    (byCat || []).forEach((c) => { map[c.key] = c; });
    return CATS.map((c, i) => {
      const r = map[c.key] || {};
      const cnt = num(r.count);
      const top = (r.top_models || [])[0];
      return `<tr>
        <td><span class="v9-swatch-dot" style="background:${COLORS[i]}"></span><span class="v9-cell-main">${esc(c.label)}</span></td>
        <td class="num v9-mono-num">${fmtN(cnt)} <span class="v9-cell-sub">(${num(r.pct_of_calls).toFixed(2)}%)</span></td>
        <td class="v9-col-secondary">${esc(cnt > 0 ? sourcesText(r.sources) : "—")}</td>
        <td class="v9-col-secondary">${esc(cnt > 0 && top ? top.label : "—")}</td>
        <td class="num v9-mono-num">${esc(cnt > 0 ? lastSeenText(r.last_seen_ts) : "—")}</td>
      </tr>`;
    }).join("");
  }

  function render(bundle) {
    const host = document.getElementById("v9ErrorsCard");
    if (!host) return;
    const es = bundle && bundle.error_summary;
    if (!es || bundle.project_scope) {
      host.classList.add("hidden");
      host.innerHTML = "";
      return;
    }
    host.classList.remove("hidden");
    const total = num(es.total_errors), calls = num(es.total_calls);
    const succ = num(es.success_rate_pct).toFixed(2);
    const head = `<div class="v9-card-head"><h2 id="v9ErrorsTitle" class="v9-card-title">Model &amp; Connection Errors</h2>`
      + `<span class="v9-card-sub">${fmtN(total)} errors across ${fmtN(calls)} calls · ${esc(succ)}% success</span></div>`;
    if (total === 0 && !es.demo) {
      host.innerHTML = `${head}<div class="v9-err-calm" role="status">0 model or connection errors across ${fmtN(calls)} calls in this window</div>`;
      return;
    }
    host.innerHTML = `${head}${renderStrip(es.daily_stacked)}
      <div class="va-table-wrap v9-table-scroll" tabindex="0" role="region" aria-label="Errors by category">
        <table class="v9-table booktabs">
          <thead><tr><th scope="col">Category</th><th scope="col" class="num">Count (% of calls)</th><th scope="col" class="v9-col-secondary">Source</th><th scope="col" class="v9-col-secondary">Top affected model</th><th scope="col" class="num">Last seen</th></tr></thead>
          <tbody>${renderRows(es.by_category)}</tbody>
        </table>
      </div>`;
  }

  V9.ErrorsCard = { render, sourceLabel, lastSeenText };
})();
