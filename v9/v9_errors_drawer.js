/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 — Four-Hop Stream Disconnect & Token Waste Forensics Drawer */
(() => {
  const root = typeof window !== "undefined" ? window : globalThis;
  const V9 = (root.AgyV9 = root.AgyV9 || {});
  const HOPS = [
    { key: "ls_or_container_restart", label: "LS / Container Restart" },
    { key: "idle_stream_cliff_30_120s", label: "Idle Stream Cliff (30–120s)" },
    { key: "headless_launcher_cap_240s", label: "Headless Cap (240s)" },
    { key: "provider_stream_reset", label: "Provider Stream Reset" },
  ];
  const HOP_LABELS = Object.fromEntries(HOPS.map((h) => [h.key, h.label]));
  const boundDlgs = new WeakSet();
  let triggerRef = null, focusRestored = false, reqSeq = 0, activeAbort = null;

  const num = (v) => (Number.isFinite(Number(v)) ? Number(v) : 0);
  const esc = (s) => (V9.escHtml ? V9.escHtml(s) : String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c])));
  const fmtN = (v) => (V9.fmtNum ? V9.fmtNum(v) : String(Math.round(num(v))));
  const getState = () => (V9.state = V9.state || {});
  const lastSeen = (ts) => {
    if (V9.ErrorsCard?.lastSeenText) return V9.ErrorsCard.lastSeenText(ts);
    const t = num(ts);
    if (t <= 0) return "—";
    const sec = Math.max(0, Date.now() / 1000 - t);
    if (sec < 90) return "just now";
    if (sec < 3600) return `${Math.round(sec / 60)}m ago`;
    if (sec < 86400) return `${Math.round(sec / 3600)}h ago`;
    return `${Math.round(sec / 86400)}d ago`;
  };
  const srcLabel = (src) => {
    if (V9.ErrorsCard?.sourceLabel) return V9.ErrorsCard.sourceLabel(src);
    const s = String(src || "").toLowerCase();
    if (s.includes("gemini_api") || s.includes("cloud_review") || s.includes("budget")) return "Gemini API";
    if (s.includes("launcher") || s.includes("host") || s.includes("bridge")) return "Launcher";
    return "IDE";
  };

  function formatErrorRate(input, es) {
    if (input?.error_rate_pct === null || es?.error_rate_pct === null) return "—";
    const raw = input?.error_rate_pct ?? es?.error_rate_pct;
    if (raw != null && Number.isFinite(Number(raw))) {
      return `${Math.max(0, Math.min(100, Number(raw))).toFixed(1)}%`;
    }
    const succ = es?.success_rate_pct;
    if (succ != null && Number.isFinite(Number(succ))) {
      return `${Math.max(0, Math.min(100, 100 - Number(succ))).toFixed(1)}%`;
    }
    return "—";
  }

  function normalizePayload(input, meta) {
    const es = input && input.error_summary && typeof input.error_summary === "object" ? input.error_summary : (input || {});
    const sd = (es.stream_drops && typeof es.stream_drops === "object") ? es.stream_drops : ((input && input.stream_drops) || {});
    const canc = (es.canceled_interrupted && typeof es.canceled_interrupted === "object") ? es.canceled_interrupted : ((input && input.canceled_interrupted) || {});
    const tf = (input && input.timeframe) || (input && input.period) || (meta && meta.timeframe) || {};
    const dropsTotal = num(sd.total), byHopRaw = (sd.by_hop && typeof sd.by_hop === "object") ? sd.by_hop : {};
    const hops = HOPS.map((h) => {
      const r = byHopRaw[h.key] || {}, cnt = num(r.count);
      const pct = r.pct != null ? num(r.pct) : (dropsTotal > 0 ? (cnt / dropsTotal) * 100 : 0);
      return { key: h.key, label: h.label, count: cnt, pct: Math.max(0, Math.min(100, pct)) };
    });
    const wb = (sd.waste_breakdown && typeof sd.waste_breakdown === "object") ? sd.waste_breakdown : {};
    return {
      tf,
      totalErrors: num(input?.total_genuine_errors ?? es.total_genuine_errors ?? es.total_errors),
      errRateText: formatErrorRate(input, es),
      dropsTotal,
      hops,
      zeroWaste: num(wb.zero_waste_pre_token),
      midWaste: num(wb.mid_stream_prefix_waste),
      wastedPrompt: num(wb.wasted_prompt_tokens),
      wastedOutput: num(wb.wasted_output_tokens),
      recentDrops: Array.isArray(sd.recent_drops) ? sd.recent_drops.slice(0, 25) : [],
      canc: {
        total: num(canc.total), stop: num(canc.stop_or_abort), tool: num(canc.tool_failures), other: num(canc.other),
        recent: Array.isArray(canc.recent) ? canc.recent.slice(0, 5) : [],
      },
    };
  }

  function renderDropRow(d) {
    const title = String(d.title || (d.conv_id ? String(d.conv_id).slice(0, 8) : "Session"));
    const step = d.step_index != null ? ` · step #${num(d.step_index)}` : "";
    const model = String(d.model_label || d.model_key || "");
    const hopLbl = HOP_LABELS[d.hop] || String(d.hop_label || d.hop || "Stream Drop");
    const elapsed = d.elapsed_sec != null && Number.isFinite(Number(d.elapsed_sec)) ? `${num(d.elapsed_sec).toFixed(1)}s` : "";
    const isMid = d.waste_class === "mid_stream_prefix_waste" || num(d.wasted_output_tokens) > 0 || num(d.partial_chars) > 0;
    const tokLine = isMid
      ? `Wasted: ${fmtN(d.wasted_prompt_tokens)} prompt · ${fmtN(d.wasted_output_tokens)} output tok`
      : `0 wasted tokens (${fmtN(d.prompt_tokens)} prompt pre-token)`;
    const detail = String(d.detail || "").trim().slice(0, 180);
    return `<li class="v9-drops-item">
      <div class="v9-drops-item-top"><span class="v9-drops-item-title">${esc(title)}${esc(step)}</span><span class="v9-drops-item-when">${esc(lastSeen(d.ts))}${model ? ` · ${esc(model)}` : ""}</span></div>
      <div class="v9-drops-item-badges">
        <span class="v9-drops-badge">${esc(hopLbl)}</span>
        <span class="v9-drops-badge">${esc(srcLabel(d.source))}</span>
        ${elapsed ? `<span class="v9-drops-badge">${esc(elapsed)}</span>` : ""}
        <span class="v9-drops-badge ${isMid ? "is-mid" : "is-zero"}">${isMid ? "Mid-Stream Waste" : "Zero-Waste Pre-Token"}</span>
      </div>
      <div class="v9-drops-item-tok">${esc(tokLine)}</div>
      ${detail ? `<p class="v9-drops-item-detail">${esc(detail)}</p>` : ""}
    </li>`;
  }

  function renderHopBars(hops) {
    const maxCnt = Math.max(1, ...hops.map((h) => h.count));
    return hops.map((h) => {
      const w = h.count > 0 ? Math.max(4, (h.count / maxCnt) * 100) : 0;
      return `<div class="v9-drops-hop-row" data-hop="${esc(h.key)}">
        <div class="v9-drops-hop-meta"><span class="v9-drops-hop-lbl">${esc(h.label)}</span><span class="v9-drops-hop-val">${fmtN(h.count)} (${h.pct.toFixed(1)}%)</span></div>
        <div class="v9-drops-bar-track" aria-hidden="true"><span class="v9-drops-bar-fill" style="width:${w.toFixed(1)}%"></span></div>
      </div>`;
    }).join("");
  }

  function renderCanceledPanel(canc) {
    const recentHtml = canc.recent.length
      ? `<ul class="v9-drops-canc-list">${canc.recent.map((c) => {
          const kind = c.sub_kind === "stop_or_abort" ? "User stop" : (c.sub_kind === "tool_failure" ? "Tool cancel" : "Interrupted");
          const msg = String(c.detail || "").trim().slice(0, 110);
          return `<li>${esc(kind)} · ${esc(lastSeen(c.ts))}${msg ? ` — ${esc(msg)}` : ""}</li>`;
        }).join("")}</ul>`
      : "";
    return `<section class="v9-drops-canceled" aria-label="Canceled or interrupted sessions">
      <div class="v9-drops-sec-head"><h3 class="v9-drops-sec-title">Canceled or Interrupted</h3><span class="v9-drops-sec-note">${fmtN(canc.total)} total</span></div>
      <div class="v9-drops-canc-row"><span>User Stop / Send Immediately: ${fmtN(canc.stop)}</span><span>Local Tool / Killed: ${fmtN(canc.tool)}${canc.other > 0 ? ` · Other: ${fmtN(canc.other)}` : ""}</span></div>
      <p class="v9-drops-item-detail">User Stop, Send Immediately, and killed sessions are separated here with zero impact on genuine disconnect or error rates.</p>
      ${recentHtml}
    </section>`;
  }

  function buildDrawerHtml(payload, meta) {
    const d = normalizePayload(payload, meta), opts = meta || {};
    const span = d.tf.start_date && d.tf.end_date ? `${d.tf.start_date} .. ${d.tf.end_date}` : "";
    const subParts = [d.tf.label || "Active Window", span, opts.loading ? "Refreshing..." : (opts.statusNote || "")].filter(Boolean);
    const listHtml = d.recentDrops.length
      ? `<ul class="v9-drops-list">${d.recentDrops.map(renderDropRow).join("")}</ul>`
      : `<div class="v9-drops-item"><p class="v9-drops-item-detail">0 genuine four-hop stream drops recorded in this window.</p></div>`;
    return `<header class="v9-drops-hdr">
        <div class="v9-drops-hdr-meta"><h2 id="v9DropsDrawerTitle" class="v9-drops-title">Stream Disconnect Forensics</h2><p class="v9-drops-sub">${esc(subParts.join(" · "))}</p></div>
        <button type="button" id="v9DropsDrawerCloseBtn" class="v9-drops-close" aria-label="Close stream disconnect drawer">&times;</button>
      </header>
      <div class="v9-drops-body">
        <section class="v9-drops-kpis" aria-label="Disconnect summary metrics">
          <div class="v9-drops-kpi"><span class="v9-drops-kpi-lbl">Genuine Drops</span><span class="v9-drops-kpi-val">${fmtN(d.dropsTotal)}</span><span class="v9-drops-kpi-sub">${fmtN(d.totalErrors)} genuine errors · ${esc(d.errRateText)}</span></div>
          <div class="v9-drops-kpi" data-tone="ok"><span class="v9-drops-kpi-lbl">Zero-Waste Pre-Token</span><span class="v9-drops-kpi-val">${fmtN(d.zeroWaste)}</span><span class="v9-drops-kpi-sub">Failed before output</span></div>
          <div class="v9-drops-kpi" data-tone="warn"><span class="v9-drops-kpi-lbl">Mid-Stream Waste</span><span class="v9-drops-kpi-val">${fmtN(d.midWaste)}</span><span class="v9-drops-kpi-sub">${fmtN(d.wastedPrompt)} prompt tok</span></div>
          <div class="v9-drops-kpi" data-tone="muted"><span class="v9-drops-kpi-lbl">Canceled / Interrupted</span><span class="v9-drops-kpi-val">${fmtN(d.canc.total)}</span><span class="v9-drops-kpi-sub">Zero impact on drop rate</span></div>
        </section>
        <div class="v9-drops-waste-strip" aria-label="Token waste totals">
          <div class="v9-drops-waste-item"><span class="v9-drops-kpi-lbl">Wasted Prompt-Prefix Tokens</span><span class="v9-drops-waste-num">${fmtN(d.wastedPrompt)}</span></div>
          <div class="v9-drops-waste-item"><span class="v9-drops-kpi-lbl">Wasted Partial Output Tokens</span><span class="v9-drops-waste-num">${fmtN(d.wastedOutput)}</span></div>
        </div>
        <section class="v9-drops-sec" aria-label="Four-hop disconnect breakdown">
          <div class="v9-drops-sec-head"><h3 class="v9-drops-sec-title">Four-Hop Classification</h3><span class="v9-drops-sec-note">${fmtN(d.dropsTotal)} genuine drops</span></div>
          <div class="v9-drops-hops">${renderHopBars(d.hops)}</div>
        </section>
        <section class="v9-drops-sec" aria-label="Recent stream drops">
          <div class="v9-drops-sec-head"><h3 class="v9-drops-sec-title">Recent Drops</h3><span class="v9-drops-sec-note">Latest ${d.recentDrops.length} (up to 25)</span></div>
          <div class="v9-drops-list-wrap" tabindex="0" role="region" aria-label="Scrollable recent stream drops">${listHtml}</div>
        </section>
        ${renderCanceledPanel(d.canc)}
      </div>
      <footer class="v9-drops-footer">Canceled or interrupted sessions (user Stop, Send Immediately, killed tools) never count toward genuine disconnect rates.</footer>`;
  }

  function restoreFocus() {
    if (focusRestored) return;
    focusRestored = true;
    const ref = triggerRef;
    triggerRef = null;
    if (ref && typeof ref.focus === "function") ref.focus();
  }

  function abortPendingFetch() {
    reqSeq += 1;
    if (activeAbort) { try { activeAbort.abort(); } catch (_e) {} activeAbort = null; }
  }

  function close() {
    abortPendingFetch();
    const dlg = typeof document !== "undefined" ? document.getElementById("v9DropsDrawer") : null;
    if (!dlg) { restoreFocus(); return; }
    if (dlg.open && typeof dlg.close === "function") dlg.close();
    else if (dlg.open) { dlg.open = false; dlg.removeAttribute?.("open"); }
    restoreFocus();
  }

  function bindDialog(dlg) {
    if (!dlg || boundDlgs.has(dlg) || typeof dlg.addEventListener !== "function") return;
    boundDlgs.add(dlg);
    dlg.addEventListener("cancel", (ev) => { ev.preventDefault?.(); close(); });
    dlg.addEventListener("close", () => { abortPendingFetch(); restoreFocus(); });
    dlg.addEventListener("click", (ev) => {
      if ("closedBy" in (root.HTMLDialogElement?.prototype || {})) return;
      if (ev.target !== dlg || typeof dlg.getBoundingClientRect !== "function") return;
      const r = dlg.getBoundingClientRect();
      if (ev.clientX < r.left || ev.clientX > r.right || ev.clientY < r.top || ev.clientY > r.bottom) close();
    });
    dlg.addEventListener("keydown", (ev) => {
      if (ev.key === "Escape") { ev.preventDefault?.(); ev.stopPropagation?.(); close(); }
    });
  }

  function ensureDialog() {
    if (typeof document === "undefined") return null;
    let dlg = document.getElementById?.("v9DropsDrawer") || null;
    if (!dlg && typeof document.createElement === "function") {
      dlg = document.createElement("dialog");
      dlg.id = "v9DropsDrawer";
      dlg.className = "v9-drops-drawer";
      dlg.setAttribute?.("closedby", "any");
      dlg.setAttribute?.("aria-labelledby", "v9DropsDrawerTitle");
      document.body?.appendChild?.(dlg);
    }
    bindDialog(dlg);
    return dlg;
  }

  function renderIntoDialog(dlg, payload, meta) {
    if (!dlg) return;
    const hadFocus = typeof document !== "undefined" && dlg.contains?.(document.activeElement);
    dlg.innerHTML = buildDrawerHtml(payload, meta);
    const closeBtn = dlg.querySelector?.("#v9DropsDrawerCloseBtn") || document.getElementById?.("v9DropsDrawerCloseBtn");
    closeBtn?.addEventListener?.("click", () => close());
    if (hadFocus && dlg.open) closeBtn?.focus?.();
  }

  function resolvePreview(bundle) {
    const st = getState();
    if (st.demoMode && V9.DemoQuota?.getDemoDrops) {
      const demo = V9.DemoQuota.getDemoDrops(bundle);
      if (bundle?.error_summary?.stream_drops) return Object.assign({}, demo, { stream_drops: bundle.error_summary.stream_drops, canceled_interrupted: bundle.error_summary.canceled_interrupted || demo.canceled_interrupted });
      return demo;
    }
    return bundle || {};
  }

  const isLiveAuthenticated = (st) => (V9.isLiveAuthenticated
    ? V9.isLiveAuthenticated()
    : Boolean(st && !st.demoMode && (st.sessionUnlocked || st.passphrase)));

  function open(opts = {}) {
    const st = getState(), bundle = opts.bundle || st.bundle || null;
    const dlg = ensureDialog();
    if (!dlg) return null;
    abortPendingFetch();
    const seq = reqSeq;
    triggerRef = (opts.triggerEl && typeof opts.triggerEl.focus === "function") ? opts.triggerEl : (typeof document !== "undefined" ? document.activeElement : null);
    focusRestored = false;
    const tf = opts.timeframe ?? st.timeframe ?? "month", hm = opts.mode ?? st.mode ?? "to_date";
    const off = opts.offset ?? st.offset ?? 0, pid = opts.projectId ?? st.soloProject ?? "";
    const live = !st.demoMode && typeof V9.apiFetch === "function";
    renderIntoDialog(dlg, resolvePreview(bundle), { loading: live, timeframe: bundle?.period });
    if (!dlg.open) {
      if (typeof dlg.showModal === "function") dlg.showModal();
      else { dlg.open = true; dlg.setAttribute?.("open", ""); }
    }
    (dlg.querySelector?.("#v9DropsDrawerCloseBtn") || document.getElementById?.("v9DropsDrawerCloseBtn"))?.focus?.();
    if (!live) return dlg;
    const ctrl = typeof AbortController === "function" ? new AbortController() : null;
    activeAbort = ctrl;
    const q = new URLSearchParams({ timeframe: String(tf), horizon_mode: String(hm), offset: String(off) });
    if (pid) q.set("project_id", String(pid));
    V9.apiFetch(`/web/api/errors/drops?${q.toString()}`, ctrl ? { signal: ctrl.signal } : undefined)
      .then((res) => {
        if (seq !== reqSeq || !dlg.open) return;
        activeAbort = null;
        const curSt = getState();
        if (!isLiveAuthenticated(curSt) && !curSt.demoMode) { close(); return; }
        if (res?.locked) { close(); V9.handleUnauthorized?.("Session locked — unlock to inspect live drops."); return; }
        if (!res || res.error) {
          renderIntoDialog(dlg, resolvePreview(bundle), { loading: false, statusNote: "Cached preview" });
          return;
        }
        renderIntoDialog(dlg, res, { loading: false });
      })
      .catch((err) => {
        if (seq !== reqSeq || !dlg.open || (err && err.name === "AbortError")) return;
        activeAbort = null;
        const curSt = getState();
        if (!isLiveAuthenticated(curSt) && !curSt.demoMode) { close(); return; }
        if (err && (err.status === 401 || err.status === 403)) {
          close(); V9.handleUnauthorized?.("Invalid or locked passphrase."); return;
        }
        renderIntoDialog(dlg, resolvePreview(bundle), { loading: false, statusNote: "Cached preview" });
      });
    return dlg;
  }

  V9.ErrorsDrawer = { open, close, buildDrawerHtml };
})();
