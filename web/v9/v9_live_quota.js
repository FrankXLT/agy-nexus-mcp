/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 -- Live Quota & Burndown Card (Dual 5-Hour & 7-Day Pacer Panels) */
(() => {
  const winRef = typeof window !== "undefined" ? window : globalThis;
  const gRef = typeof globalThis !== "undefined" ? globalThis : winRef;
  const V9 = (winRef.AgyV9 = winRef.AgyV9 || {});
  const isLiveAuth = (s = V9.state) => (typeof V9.isLiveAuthenticated === "function" ? V9.isLiveAuthenticated() : Boolean(s && !s.demoMode && (s.sessionUnlocked || s.passphrase)));
  const MODEL_LABEL_MAP = {
    carbon: "Gemini 4 Carbon", gemini_4_carbon: "Gemini 4 Carbon", neon: "Gemini 4 Neon", gemini_4_neon: "Gemini 4 Neon",
    argon: "Gemini 4 Argon", gemini_4_argon: "Gemini 4 Argon", hydrogen: "Gemini 4 Hydrogen", gemini_4_hydrogen: "Gemini 4 Hydrogen",
    flash_3_8: "Gemini 3.8 Flash", claude_opus_5_5: "Claude Opus 5.5", claude_sonnet_5_5: "Claude Sonnet 5.5", gpt_oss_120b: "GPT-OSS 120B",
  };
  let globalBound = false, lastBundle = null, scopedPacerExpanded = false, lastScopeId = "";
  let poolFilter = "all", pacerPending = null, lastFetchedGenAt = "", lastFetchedPeriodSig = "", disposeGen = 0, pacerReqId = 0;
  const boundCtrl = typeof WeakSet === "function" ? new WeakSet() : null;
  const chartSlots = { "5h": { chart: null, roCleanup: null, pendingCleanup: null, lastNarrow: null }, "7d": { chart: null, roCleanup: null, pendingCleanup: null, lastNarrow: null } };

  const getDoc = () => (typeof document !== "undefined" ? document : (winRef.document || gRef.document || null));
  const esc = (s) => (V9.escHtml ? V9.escHtml(s) : String(s ?? "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;").replace(/'/g, "&#39;"));
  const clampPct = (v) => (Number.isFinite(Number(v)) ? Math.round(Math.max(0, Math.min(100, Number(v))) * 100) / 100 : 0);
  const fmtBudgetUsd = (v) => {
    if (typeof V9.fmtUsd === "function") {
      const s = String(V9.fmtUsd(v) ?? "");
      return (!V9.state?.usdStyle || V9.state.usdStyle === "auto") ? s.replace(/^(-?\$[\d,]+)\.00$/, "$1") : s;
    }
    if (typeof V9.fmtBudgetUsd === "function") return V9.fmtBudgetUsd(v);
    const n = Number(v || 0), cents = Number.isFinite(n) ? Math.round(n * 100) : 0;
    if (!Number.isFinite(n) || cents === 0) return "$0";
    const sign = cents < 0 ? "-" : "", abs = Math.abs(cents) / 100;
    return Math.abs(cents) % 100 === 0 ? `${sign}$${Math.round(abs)}` : `${sign}$${abs.toFixed(2)}`;
  };
  const fmtRem = (r) => (r > 0 && r < 10 ? clampPct(r).toFixed(1).replace(/\.0$/, "") : String(Math.round(clampPct(r))));
  const formatRunAdvisorModel = (rawModel) => {
    const s = String(rawModel || "").trim();
    return !s ? "Gemini 4 Carbon" : (MODEL_LABEL_MAP[s.toLowerCase()] || s.replace(/(\d)_(\d)/g, "$1.$2"));
  };
  function selectCellSeries(windows, poolKey, winKey) {
    const list = (windows && Array.isArray(windows[winKey]) ? windows[winKey] : []).filter((sr) => sr && sr.pool === poolKey);
    const canonId = `${poolKey}_${winKey}`, seen = new Set();
    return list.filter((sr) => { if (seen.has(sr.id)) return false; seen.add(sr.id); return true; }).sort((a, b) => (a.id === canonId ? -1 : (b.id === canonId ? 1 : 0)));
  }
  function computeVelocityProjection(sr, bucket) {
    const nowEl = clampPct(sr?.elapsed_pct ?? bucket?.elapsed_pct ?? 0), nowRem = clampPct(sr?.remaining_pct ?? bucket?.remaining_pct ?? 100);
    const pts = Array.isArray(sr?.points) && sr.points.length ? sr.points.slice() : [{ elapsed_pct: nowEl, remaining_pct: nowRem }];
    return { pts, nowEl, nowRem, status: nowEl >= 99.9 ? "reset" : "projecting", tailEndEl: 100, tailEndRem: nowRem, etaSec: null };
  }
  const fuelGaugeIcon = (state) => (state !== "warn" ? "" : '<svg class="v9-lq-gauge" width="14" height="14" viewBox="0 0 16 16" role="img" aria-label="Quota running low" fill="none" stroke="var(--v9-quota-low)" stroke-width="1.6" stroke-linecap="round"><path d="M2 12a6 6 0 1 1 12 0"/><path d="M8 12l3-4"/></svg>');
  const setAdvisorOpen = () => {};
  function normalizeSelectedPool(next) {
    if (next && typeof next === "object") return { google: Boolean(next.google), partner: Boolean(next.partner), api: Boolean(next.api) };
    const k = String(next || "all").trim().toLowerCase();
    return k === "google" || k === "partner" || k === "api" ? k : "all";
  }
  function isPoolActive(pf, key) {
    if (pf && typeof pf === "object") return key === "all" ? Boolean(pf.google && pf.partner && pf.api) : Boolean(pf[key]);
    return pf === key;
  }
  function setPoolFilter(next, toggleSolo) {
    const norm = normalizeSelectedPool(next);
    poolFilter = toggleSolo && typeof norm === "string" && norm !== "all" && poolFilter === norm ? "all" : norm;
    if (V9.state) V9.state.pacerPoolFilter = poolFilter;
    if (lastBundle) render(lastBundle);
  }
  function resolveBucketRemPct(bk) {
    if (!bk || typeof bk !== "object") return null;
    const QC = V9.QuotaCards || {};
    if (typeof QC.resolveRemainingPct === "function" && (bk.remaining_pct != null || bk.used_pct != null)) {
      const val = QC.resolveRemainingPct(bk);
      return val != null && Number.isFinite(Number(val)) ? Number(val) : null;
    }
    if (bk.remaining_pct != null && Number.isFinite(Number(bk.remaining_pct))) return clampPct(bk.remaining_pct);
    if (bk.used_pct != null && Number.isFinite(Number(bk.used_pct))) return clampPct(100 - Number(bk.used_pct));
    return null;
  }
  const formatBucketPct = (bk) => {
    const v = resolveBucketRemPct(bk);
    return v != null && Number.isFinite(Number(v)) ? `${fmtRem(v)}%` : "--";
  };
  function formatApiFooterSummary(bundle) {
    const fin = (v, fb) => (v != null && Number.isFinite(Number(v)) ? Number(v) : fb);
    const fmtSpent = (v) => `$${Math.max(0, fin(v, 0)).toFixed(2)}`;
    const fmtLim = (v) => {
      const cents = Math.round(Math.max(0, fin(v, 0)) * 100);
      return cents % 100 === 0 ? `$${Math.round(cents / 100)}` : `$${(cents / 100).toFixed(2)}`;
    };
    const b = bundle?.gemini_api_budget, pApi = bundle?.quota_and_pools?.pacer_summary?.api;
    const poolApi = bundle?.quota_and_pools?.pools?.api;
    const rawWins = [
      ["5h", b?.windows?.["5h"] || pApi?.["5h"] || poolApi?.bucket_5h],
      ["7d", b?.windows?.["7d"] || pApi?.["7d"] || poolApi?.bucket_weekly || poolApi?.bucket_7d],
    ].map(([wk, w]) => {
      const limit = w ? Math.max(0, fin(w.limit_usd, fin(w.limit, 0))) : 0;
      const spent = w ? Math.max(0, fin(w.spent_usd, fin(w.spent, limit > 0 ? limit - fin(w.headroom_usd, fin(w.remaining_usd, limit)) : 0))) : 0;
      return { wk, limit, spent };
    });
    const capped = Boolean(b?.spend_cap_reached || /cap.?reached/i.test(String(b?.state || "")));
    const limWins = rawWins.filter((w) => w.limit > 0);
    const spentSummary = limWins.length
      ? limWins.map((w) => `${fmtSpent(w.spent)}/${fmtLim(w.limit)} ${w.wk}`).join(" &middot; ")
      : (rawWins.some((w) => w.spent > 0) ? rawWins.map((w) => `${fmtSpent(w.spent)} ${w.wk}`).join(" &middot; ") : "");
    if (capped) return spentSummary ? `${spentSummary} &middot; 0% Cap Reached` : "0% Cap Reached";
    return spentSummary || "Unconfigured";
  }
  const renderPacerLegendHtml = () => '<div class="v9-pacer-legend" aria-label="Pacer curve key"><span class="v9-pacer-leg-item"><span class="v9-line-key is-solid" aria-hidden="true"></span><span>Actual</span></span><span class="v9-pacer-leg-item"><span class="v9-line-key is-dotted" aria-hidden="true"></span><span>Active Avg</span></span><span class="v9-pacer-leg-item"><span class="v9-line-key is-dashed" aria-hidden="true"></span><span>Expected</span></span></div>';
  function renderPoolFooterLegendInner(bundle = lastBundle) {
    const pools = bundle?.quota_and_pools?.pools || {};
    const items = [
      ["google", "is-gemini", "Gemini Pool", pools.google],
      ["partner", "is-partner", "Partner Pool", pools.claude || pools.partner],
    ].map(([poolKey, dotCls, label, pool]) => {
      const r5 = formatBucketPct(pool?.bucket_5h), r7 = formatBucketPct(pool?.bucket_weekly || pool?.bucket_7d);
      return `<span class="v9-lg-item v9-lq-pool-item" data-pool="${poolKey}"><span class="v9-pool-dot ${dotCls}" aria-hidden="true"></span><span>${label} &middot; ${r5} 5h &middot; ${r7} 7d</span></span>`;
    });
    items.push(`<span class="v9-lg-item v9-lq-pool-item" data-pool="api"><span class="v9-pool-dot is-api" aria-hidden="true"></span><span>Metered API &middot; ${formatApiFooterSummary(bundle)}</span></span>`);
    return items.join("");
  }
  const renderPoolFooterLegendHtml = (bundle = lastBundle) => `<div id="v9LiveQuotaFooter" class="v9-lq-footer-legend v9-table-footer-legend" role="note" aria-label="Live quota 3-pool key">${renderPoolFooterLegendInner(bundle)}</div>`;
  const renderPanelHeadHtml = (winKey) => `<h3 class="v9-pacer-title">${esc(winKey === "7d" ? "7-Day Pacer" : "5-Hour Pacer")}</h3>`;

  function formatPacerResetText(mod) {
    if (!mod || mod.state === "STANDBY" || !mod.resetTime) return "";
    const QC = V9.QuotaCards, rst = QC?.formatCompactReset ? QC.formatCompactReset({ has_active_reset: true, reset_time: mod.resetTime, remaining_pct: mod.curRem }) : null;
    if (rst) return (!rst.short || rst.short === "Active" || rst.short === "Standby" || rst.short === "Due" || rst.short === "100%") ? "" : rst.short;
    const ms = Date.parse(String(mod.resetTime));
    if (!Number.isFinite(ms)) return "";
    const diff = ms - Date.now();
    if (diff <= 0) return diff > -60000 ? "soon" : "";
    const totMin = Math.max(1, Math.floor(diff / 60000)), totHr = Math.floor(totMin / 60), remMin = totMin % 60, days = Math.floor(totHr / 24);
    return days >= 1 ? `${days}d ${totHr % 24}h` : (totHr >= 1 ? `${totHr}h ${remMin}m` : `${totMin}m`);
  }
  function formatPacerResetClock(mod) {
    if (!mod || mod.state === "STANDBY" || !mod.resetTime) return "";
    const ms = Date.parse(String(mod.resetTime));
    if (!Number.isFinite(ms) || (ms + 60000) <= Date.now()) return "";
    if (typeof V9.fmtClock === "function") return String(V9.fmtClock(mod.resetTime) || "");
    const QC = V9.QuotaCards, rst = QC?.formatCompactReset ? QC.formatCompactReset({ has_active_reset: true, reset_time: mod.resetTime, remaining_pct: mod.curRem }) : null;
    return rst?.clock ? String(rst.clock) : "";
  }
  const renderFooterRowHtml = () => "";
  const renderPanelFooterHtml = () => "";
  function clearSlotWatchers(winKey) { const s = chartSlots[winKey]; s.roCleanup?.(); s.pendingCleanup?.(); s.roCleanup = s.pendingCleanup = null; }
  function disposeSlotChart(winKey) {
    clearSlotWatchers(winKey);
    const s = chartSlots[winKey];
    if (s.chart && (!s.chart.isDisposed || !s.chart.isDisposed())) s.chart.dispose?.();
    s.chart = s.lastNarrow = null;
  }
  function bindSlotRo(host, handler) {
    const RO = winRef.ResizeObserver || gRef.ResizeObserver, ro = typeof RO === "function" ? new RO(handler) : null;
    if (ro) ro.observe(host); winRef.addEventListener?.("resize", handler);
    return () => { ro?.disconnect(); winRef.removeEventListener?.("resize", handler); };
  }
  function isExplicitZero(host) {
    if (!host) return true;
    const hw = typeof host.clientWidth === "number", hh = typeof host.clientHeight === "number";
    return (hw || hh) ? ((hw && host.clientWidth <= 0) || (hh && host.clientHeight <= 0)) : false;
  }
  function attachSlotResize(winKey, host, chart) {
    clearSlotWatchers(winKey);
    const slot = chartSlots[winKey], defaults = winRef.QuietEChartsDefaults || gRef.QuietEChartsDefaults;
    const onResize = () => {
      if (!chart || chart !== slot.chart || chart.isDisposed?.() || host.isConnected === false) { clearSlotWatchers(winKey); return; }
      const w = Math.round(host.clientWidth || 0), h = Math.round(host.clientHeight || 0);
      if (w <= 0 || h <= 0) return;
      const cw = chart.getWidth ? Math.round(chart.getWidth() || 0) : 0, ch = chart.getHeight ? Math.round(chart.getHeight() || 0) : 0;
      if (Math.abs(cw - w) > 1 || Math.abs(ch - h) > 1) chart.resize?.({ width: w, height: h });
      if ((w < 380) !== slot.lastNarrow && lastBundle) render(lastBundle);
    };
    slot.roCleanup = defaults?.observeChartResize ? defaults.observeChartResize(host, chart, { onResize }) : bindSlotRo(host, onResize);
  }

  function mountPacerChart(winKey, host, opt, tokens) {
    if (!host) return;
    const ec = winRef.echarts || gRef.echarts;
    if (!ec || typeof ec.init !== "function") { disposeSlotChart(winKey); V9.Burndown?.renderPacerFallbackSvg?.(host, winKey, opt, tokens); return; }
    if (!opt?.series?.length) { disposeSlotChart(winKey); host.innerHTML = '<div class="v9-warmup-box">No active cycle samples</div>'; return; }
    if (isExplicitZero(host)) {
      disposeSlotChart(winKey);
      chartSlots[winKey].pendingCleanup = bindSlotRo(host, () => {
        if (host && host.isConnected !== false && !isExplicitZero(host)) { clearSlotWatchers(winKey); if (lastBundle) render(lastBundle); }
      });
      return;
    }
    if (host.querySelector?.(".v9-pacer-svg, .v9-warmup-box")) host.innerHTML = "";
    const slot = chartSlots[winKey];
    const reuse = slot.chart && !slot.chart.isDisposed?.() && (!slot.chart.getDom || slot.chart.getDom() === host);
    if (!reuse) { disposeSlotChart(winKey); slot.chart = ec.init(host, null, { renderer: "svg" }); }
    const w = Math.round(host.clientWidth || winRef.innerWidth || 440), h = Math.round(host.clientHeight || 162);
    const cw = slot.chart.getWidth ? Math.round(slot.chart.getWidth() || 0) : w, ch = slot.chart.getHeight ? Math.round(slot.chart.getHeight() || 0) : h;
    if (host.clientWidth && host.clientHeight && (Math.abs(cw - w) > 1 || Math.abs(ch - h) > 1)) slot.chart.resize?.({ width: w, height: h });
    slot.lastNarrow = w < 380;
    slot.chart.setOption(opt, true);
    if (!slot.roCleanup) attachSlotResize(winKey, host, slot.chart);
  }

  const firstStr = (...vals) => { for (const v of vals) { if (v != null && String(v).trim() !== "") return String(v).trim(); } return ""; };

  function buildPacerPeriodSpec(bundle) {
    const s = V9.state || {}, p = bundle?.period || {}, pairs = [];
    const tf = firstStr(s.timeframe, p.timeframe), hm = firstStr(s.mode, s.horizonMode, s.horizon_mode, p.horizon_mode, p.horizonMode);
    const offRaw = firstStr(s.offset, p.offset), anc = firstStr(s.anchorDate, s.anchor_date);
    if (tf) pairs.push(["timeframe", tf]); if (hm) pairs.push(["horizon_mode", hm]);
    if (offRaw !== "" && Number.isFinite(Number(offRaw))) pairs.push(["offset", String(Math.trunc(Number(offRaw)))]);
    if (anc) pairs.push(["anchor_date", anc]);
    const qs = pairs.map(([k, v]) => `${k}=${encodeURIComponent(v)}`).join("&");
    return { url: qs ? `/web/api/quota/pacer?${qs}` : "/web/api/quota/pacer", periodSig: qs };
  }

  function ensurePacerLoaded(force, expectedGenAt, expectedPeriodSig, bundleArg) {
    if (!isLiveAuth() || V9.state?.demoMode || typeof V9.apiFetch !== "function") return null;
    const spec = buildPacerPeriodSpec(bundleArg || lastBundle), sumGen = String(expectedGenAt || "");
    const periodSig = expectedPeriodSig != null ? String(expectedPeriodSig) : spec.periodSig;
    if (pacerPending && !force && periodSig === lastFetchedPeriodSig) return pacerPending;
    const activeDisposeGen = disposeGen, myReqId = ++pacerReqId;
    lastFetchedGenAt = sumGen || "__pending__"; lastFetchedPeriodSig = periodSig;
    pacerPending = V9.apiFetch(spec.url).then((res) => {
      if (activeDisposeGen !== disposeGen || myReqId !== pacerReqId || !isLiveAuth() || V9.state?.demoMode) return null;
      if (res && res.ok !== false && (res.buckets || res.windows)) {
        const resMs = V9.Burndown?.extractQuotaObsMs ? V9.Burndown.extractQuotaObsMs(res) : 0;
        const snapMs = Number(V9.state?.liveQuotaSnap?.obsMs || 0);
        if (resMs > 0 && snapMs > 0 && resMs < snapMs) {
          if (myReqId === pacerReqId) lastFetchedGenAt = "";
          return res;
        }
        res._periodSig = periodSig;
        V9.state.pacerData = res; lastFetchedGenAt = sumGen || String(res.generated_at || ""); lastFetchedPeriodSig = periodSig;
        const curB = lastBundle || V9.state?.bundle;
        const updB = curB && V9.Burndown?.applyPacerSnapshotToBundle ? V9.Burndown.applyPacerSnapshotToBundle(res, curB, V9.state) : null;
        if (updB) { if (V9.state) V9.state.bundle = updB; lastBundle = updB; V9.Analytics?.renderKpiCards?.(updB); V9.CockpitNav?.syncChrome?.(); V9.ApiBudget?.render?.(updB); }
        if (lastBundle) render(lastBundle);
      } else if (myReqId === pacerReqId) { lastFetchedGenAt = ""; lastFetchedPeriodSig = ""; }
      return res;
    }).catch(() => { if (activeDisposeGen === disposeGen && myReqId === pacerReqId) { lastFetchedGenAt = ""; lastFetchedPeriodSig = ""; } return null; })
      .finally(() => { if (myReqId === pacerReqId) pacerPending = null; });
    return pacerPending;
  }

  function resolvePacerDoc(bundle) {
    if (V9.state?.demoMode) {
      const demoDoc = V9.DemoQuota?.buildDemoPacerPayload?.(bundle) || null;
      if (demoDoc && V9.state) V9.state.pacerData = demoDoc;
      return demoDoc;
    }
    const pd = V9.state?.pacerData, sumGenAt = String(bundle?.quota_and_pools?.pacer_summary?.generated_at || "");
    const { periodSig } = buildPacerPeriodSpec(bundle);
    const pdMs = V9.Burndown?.extractQuotaObsMs ? V9.Burndown.extractQuotaObsMs(pd) : (Date.parse(String(pd?.generated_at || "")) || 0);
    const sumMs = Date.parse(sumGenAt);
    const sumNewer = pdMs > 0 ? (Boolean(sumGenAt) && Number.isFinite(sumMs) && sumMs > pdMs + 1000) : Boolean(sumGenAt && sumGenAt !== lastFetchedGenAt && sumGenAt !== String(pd?.generated_at || ""));
    const needFetch = !pd || periodSig !== lastFetchedPeriodSig || (sumNewer && sumGenAt !== lastFetchedGenAt);
    if (needFetch) ensurePacerLoaded(false, sumGenAt, periodSig, bundle);
    if (!(pd && typeof pd === "object" && (pd.buckets || pd.windows))) return null;
    return (pd._periodSig != null && pd._periodSig !== periodSig && V9.Burndown?.mergePacerPeriodView) ? V9.Burndown.mergePacerPeriodView(pd, bundle) : pd;
  }

  function bindGlobalListeners() {
    if (globalBound) return;
    globalBound = true;
    const rerender = () => { if (lastBundle) render(lastBundle); };
    ["v9-theme-changed", "v9-palette-changed", "v9-pacer-updated"].forEach((ev) => winRef.addEventListener?.(ev, rerender));
    winRef.addEventListener?.("v9-pacer-pools-changed", (ev) => {
      const pp = ev?.detail?.pacerPools || V9.state?.pacerPools;
      if (pp && typeof pp === "object") { poolFilter = pp.google && pp.partner && pp.api ? "all" : normalizeSelectedPool(pp); if (V9.state) V9.state.pacerPoolFilter = poolFilter; }
      rerender();
    });
    winRef.addEventListener?.("v9-budget-changed", () => {
      if (V9.state) V9.state.pacerData = null;
      lastFetchedPeriodSig = ""; winRef.V9AuthBoot?.clearWarmStats?.(); V9.AuthBoot?.clearWarmStats?.();
      if (isLiveAuth() && !V9.state?.demoMode) ensurePacerLoaded(true, lastFetchedGenAt === "__pending__" ? "" : lastFetchedGenAt, buildPacerPeriodSpec(lastBundle).periodSig, lastBundle);
      rerender();
    });
  }

  function bindCardEvents(card) {
    if (!getDoc() || !card?.querySelectorAll) return;
    Array.from(card.querySelectorAll("[data-v9-pool-filter]")).forEach((el) => {
      if (!el || typeof el.addEventListener !== "function" || boundCtrl?.has(el)) return;
      boundCtrl?.add(el);
      const act = () => setPoolFilter(el.getAttribute?.("data-v9-pool-filter") || "all", true);
      el.addEventListener("click", act);
      el.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault?.(); if (e.key === "Enter") act(); } });
      el.addEventListener("keyup", (e) => { if (e.key === " ") { e.preventDefault?.(); act(); } });
    });
  }

  function resizePacerCharts() {
    const doc = getDoc();
    ["5h", "7d"].forEach((wk) => {
      const slot = chartSlots[wk], host = doc?.getElementById?.(`v9PacerHost${wk}`);
      if (!slot?.chart || slot.chart.isDisposed?.() || !host) return;
      const w = Math.round(host.clientWidth || 0), h = Math.round(host.clientHeight || 0);
      if (w > 0 && h > 0) slot.chart.resize?.({ width: w, height: h });
      else slot.chart.resize?.();
    });
  }
  function fmtCapResetShort(iso) {
    const s = String(iso || "").trim(), ms = s ? Date.parse(s) : NaN;
    if (!Number.isFinite(ms)) return "";
    try { return new Intl.DateTimeFormat("en-US", { timeZone: "America/Los_Angeles", month: "short", day: "numeric" }).format(new Date(ms)); } catch (_e) { return ""; }
  }
  function resolveScopedApiMeta(bundle) {
    const b = bundle?.gemini_api_budget, pApi = bundle?.quota_and_pools?.pacer_summary?.api;
    const rawSt = String(b?.state || "").trim(), upSt = rawSt.toUpperCase();
    if (b ? (b.configured === false || upSt === "NOT CONFIGURED" || upSt === "UNCONFIGURED") : !pApi) return { text: "Not configured", tone: "muted", title: "Gemini API key not configured" };
    const capped = b?.spend_cap_reached === true || b?.spend_cap_latch?.is_capped === true || /^(CAP REACHED|CAP_REACHED|SPEND_CAP_REACHED)$/i.test(rawSt) || bundle?.quota_summary?.api_cap_reached === true;
    const capResetShort = capped ? fmtCapResetShort(b?.spend_cap_latch?.reset_time || b?.reset_time || bundle?.quota_summary?.api_cap_reset_time || bundle?.api_cap_reset_time) : "";
    if (capped) return { text: "0% Cap Reached", tone: "fault", capped: true, capResetShort, title: `Gemini API monthly spend cap reached${capResetShort ? ` \u00b7 resets ${capResetShort}` : ""}` };
    const fin = (v, fb) => (v != null && Number.isFinite(Number(v)) ? Number(v) : fb);
    const wins = ["5h", "7d"].map((wk) => {
      const w = b?.windows?.[wk] || pApi?.[wk], lim = fin(w?.limit_usd, 0);
      if (!w || lim <= 0) return null;
      const spent = Math.max(0, fin(w.spent_usd, lim - fin(w.headroom_usd, lim)));
      const remUsd = Math.max(0, fin(w.headroom_usd, fin(w.remaining_usd, lim - spent))), remPct = clampPct((remUsd / lim) * 100);
      return { wk, lim, spent, remUsd, remPct, over: spent >= lim || remUsd <= 0, low: w.headroom_ok === false || remPct < 25 };
    }).filter(Boolean);
    if (!wins.length) return { text: rawSt || "Not configured", tone: "muted", title: "Gemini API budget telemetry unavailable" };
    const text = wins.map((w) => `${w.wk} ${fmtBudgetUsd(w.spent)}/${fmtBudgetUsd(w.lim)}`).join(" \u00b7 ");
    const title = `Gemini API Budget \u00b7 ${wins.map((w) => `${w.wk} ${fmtBudgetUsd(w.remUsd)} of ${fmtBudgetUsd(w.lim)} left (${fmtRem(w.remPct)}%)`).join(" \u00b7 ")}`;
    const fault = /^(OVER|BLOCKED|BUDGET_LOW)$/.test(upSt) || wins.some((w) => w.over || w.remPct < 10);
    const warn = /^(WARN|CAUTION|LOW HEADROOM)$/.test(upSt) || wins.some((w) => w.low);
    return { text, tone: fault ? "fault" : (warn ? "warn" : "nominal"), title };
  }
  function renderScopedPacerHtml(bundle) {
    const pools = bundle?.quota_and_pools?.pools || {}, now = Date.now();
    const toneOf = (vals) => { const n = vals.filter((v) => v != null && Number.isFinite(Number(v))).map(Number), mn = n.length ? Math.min(...n) : 100; return mn < 10 ? "fault" : (mn < 25 ? "warn" : "nominal"); };
    const pill = (pool, dotCls, tone, txt, tip, extraCls) => `<span class="v9-spb-pill${extraCls ? ` ${extraCls}` : ""}" data-pool="${pool}" data-tone="${esc(tone)}"${tip ? ` title="${esc(tip)}"` : ""}><span class="v9-pool-dot ${dotCls}" aria-hidden="true"></span><span>${esc(txt)}</span></span>`;
    let bestBk = null, bestMs = Infinity, bestWin = "5h";
    const parts = [["google", "is-gemini", "Gemini", pools.google], ["partner", "is-partner", "Partner", pools.claude || pools.partner]].map(([pk, dot, tag, po]) => {
      const b5 = po?.bucket_5h, b7 = po?.bucket_weekly || po?.bucket_7d, r5 = resolveBucketRemPct(b5), r7 = resolveBucketRemPct(b7);
      [["5h", b5], ["7d", b7]].forEach(([wk, bk]) => { const ms = bk && bk.has_active_reset !== false && bk.reset_time ? Date.parse(String(bk.reset_time)) : NaN; if (Number.isFinite(ms) && ms > now - 60000 && ms < bestMs) { bestMs = ms; bestBk = bk; bestWin = wk; } });
      return pill(pk, dot, toneOf([r5, r7]), `${tag} 5h ${formatBucketPct(b5)} \u00b7 7d ${formatBucketPct(b7)}`);
    });
    const rstShort = bestBk ? formatPacerResetText({ resetTime: bestBk.reset_time, curRem: resolveBucketRemPct(bestBk), state: "ACTIVE" }) : "", apiMeta = resolveScopedApiMeta(bundle);
    if (rstShort) parts.push(`<span class="v9-spb-reset">${bestWin} reset in ${esc(rstShort)}</span>`);
    parts.push(apiMeta.capped ? `<span class="v9-pacer-api-chip is-capped" data-pool="api" data-tone="fault" title="${esc(apiMeta.title)}"><span class="v9-pool-cap-dot" aria-hidden="true"></span>${apiMeta.capResetShort ? `API Cap resets ${esc(apiMeta.capResetShort)}` : "API Cap reached"}</span>` : pill("api", "is-api", apiMeta.tone, `API ${apiMeta.text}`, apiMeta.title, apiMeta.tone === "fault" ? "is-quiet-cap" : ""));
    return parts.join("");
  }
  function bindScopedToggleBtn(btn) {
    if (!btn || typeof btn.addEventListener !== "function" || boundCtrl?.has(btn)) return;
    boundCtrl?.add(btn);
    btn.addEventListener("click", () => {
      scopedPacerExpanded = !scopedPacerExpanded;
      if (lastBundle) render(lastBundle);
      else syncScopedPacerUi(getDoc(), { project_scope: true });
      if (scopedPacerExpanded) resizePacerCharts();
    });
  }
  function syncScopedPacerUi(doc, bundle) {
    const bar = doc?.getElementById?.("v9ScopedPacerBar"), host = doc?.getElementById?.("v9ScopedPacerHost");
    const btn = doc?.getElementById?.("v9ScopedPacerToggleBtn"), card = doc?.getElementById?.("v9LiveQuotaCard");
    const hasCl = (el) => typeof el?.classList?.contains === "function";
    if (!bundle?.project_scope) {
      if (hasCl(card)) card.classList.remove("hidden");
      if (hasCl(bar)) bar.classList.add("hidden");
      return;
    }
    if (hasCl(bar)) { bar.classList.remove("hidden"); bar.classList.remove("v9-card"); bar.classList.add("is-flat"); }
    if (host) host.innerHTML = renderScopedPacerHtml(bundle);
    if (btn) {
      btn.setAttribute?.("aria-expanded", scopedPacerExpanded ? "true" : "false");
      btn.textContent = scopedPacerExpanded ? "Hide Pacers" : "5h & 7d Pacers";
      bindScopedToggleBtn(btn);
    }
    if (hasCl(card)) card.classList.toggle("hidden", !scopedPacerExpanded);
  }
  function expandScopedPacer() {
    const doc = getDoc(), card = doc?.getElementById?.("v9LiveQuotaCard") || null;
    scopedPacerExpanded = true;
    if (lastBundle) render(lastBundle);
    else if (doc) syncScopedPacerUi(doc, { project_scope: true });
    resizePacerCharts();
    return card;
  }
  const getCardEl = (doc) => doc?.getElementById?.("v9LiveQuotaCard") || doc?.getElementById?.("v9LiveQuotaHost") || null;
  const isDarkTheme = (doc) => String(doc?.documentElement?.getAttribute?.("data-theme") || doc?.documentElement?.dataset?.theme || V9.state?.theme || "").trim().toLowerCase().startsWith("dark");
  const readCssVar = (doc, name, fb) => {
    if (typeof V9.cssVar === "function") { const v = V9.cssVar(name, ""); if (v) return v; }
    try { const v = doc?.documentElement && typeof getComputedStyle === "function" ? getComputedStyle(doc.documentElement).getPropertyValue(name).trim() : ""; if (v) return v; } catch (_e) {}
    return fb;
  };
  function resolveThreePoolColors(doc, tokens) {
    const dark = isDarkTheme(doc), gFb = dark ? "#60A5FA" : "#2563EB", pFb = dark ? "#A78BFA" : "#6D28D9", aFb = dark ? "#F59E0B" : "#D97706";
    const rawG = readCssVar(doc, "--v9-pool-gemini", "") || (tokens?.poolGemini || ""), rawP = readCssVar(doc, "--v9-pool-partner", "") || (tokens?.poolPartner || "");
    const badG = !rawG || /^(#0d9488|#059669|#10b981|#34d399|#b91c1c|#dc2626|#f87171)$/i.test(rawG.trim()), orangeP = !rawP || /^(#c2410c|#fb923c|#ea580c|#f97316)$/i.test(rawP.trim());
    return { google: badG ? gFb : rawG, partner: orangeP ? pFb : rawP, api: aFb };
  }
  function tunePacerOption(opt, hostWidth, doc, tokens) {
    if (!opt || typeof opt !== "object") return { opt, tokens };
    const cols = resolveThreePoolColors(doc, tokens), narrow = Number(hostWidth || 440) < 380, fs = narrow ? 10 : 10.5;
    const nextGrid = Object.assign({}, opt.grid || {}, { left: narrow ? 47 : 50, right: narrow ? 10 : 12, top: 10, bottom: narrow ? 28 : 30, containLabel: false });
    const tuneAx = (ax, isX) => (Array.isArray(ax) ? ax.map((a) => tuneAx(a, isX)) : (!ax || typeof ax !== "object" ? ax : Object.assign({}, ax, {
      nameGap: isX ? (narrow ? 17 : 18) : (narrow ? 32 : 34), nameTextStyle: Object.assign({}, ax.nameTextStyle || {}, { fontSize: fs }), axisLabel: Object.assign({}, ax.axisLabel || {}, { fontSize: fs, margin: 4 }),
    })));
    const series = Array.isArray(opt.series) ? opt.series.map((sr) => {
      if (!sr || typeof sr !== "object") return sr;
      const id = String(sr.id || "").toLowerCase(), nm = String(sr.name || "").toLowerCase();
      const isApi = id.startsWith("api_") || /\bapi\b/.test(nm), isDanger = id.endsWith("_proj_danger");
      const isPartner = id.startsWith("partner_") || id.startsWith("claude_") || /\bpartner\b|\bclaude\b/.test(nm);
      const col = isApi ? cols.api : (isDanger ? null : (isPartner ? cols.partner : (id.startsWith("google_") || /\bgoogle\b|\bgemini\b/.test(nm) ? cols.google : null)));
      if (!col) return sr;
      const next = Object.assign({}, sr, { lineStyle: sr.lineStyle ? Object.assign({}, sr.lineStyle, { color: col }) : sr.lineStyle, itemStyle: sr.itemStyle ? Object.assign({}, sr.itemStyle, { color: col }) : (isApi ? { color: col } : sr.itemStyle) });
      if (isApi && sr.markLine?.lineStyle) next.markLine = Object.assign({}, sr.markLine, { lineStyle: Object.assign({}, sr.markLine.lineStyle, { color: col }) });
      if (isApi && sr.markPoint?.itemStyle) next.markPoint = Object.assign({}, sr.markPoint, { itemStyle: Object.assign({}, sr.markPoint.itemStyle, { color: col }) });
      return next;
    }) : [];
    const nextTok = tokens && typeof tokens === "object" ? Object.assign({}, tokens, { poolGemini: cols.google, poolPartner: cols.partner, poolApi: cols.api }) : tokens;
    return { opt: Object.assign({}, opt, { grid: nextGrid, xAxis: tuneAx(opt.xAxis, true), yAxis: tuneAx(opt.yAxis, false), series }), tokens: nextTok };
  }
  const buildTunedOpt = (winKey, pacerDoc, bundle, metric, widthPx, doc, tokens) => {
    const BD = V9.Burndown || {};
    return tunePacerOption(BD.buildPacerChartOption ? BD.buildPacerChartOption(winKey, pacerDoc, bundle, { metric, poolFilter, widthPx, themeDoc: doc }) : { series: [] }, widthPx, doc, tokens);
  };
  function renderHeadLeftHtml(status) {
    const show = Boolean(status.pillHtml && status.pillHtml !== "NEAR LIMIT" && status.pillState !== "fault");
    const span = show ? `<span id="v9LiveQuotaStatus" class="v9-lq-status" data-state="${esc(status.pillState)}"${status.pillAria ? ` aria-label="${esc(status.pillAria)}"` : ""}>${status.pillHtml}</span>` : '<span id="v9LiveQuotaStatus" class="v9-lq-status hidden" data-state="nominal"></span>';
    return `${fuelGaugeIcon(status.pillState)}<h2 id="v9LiveQuotaTitle" class="v9-card-title">Live Quota &amp; Burndown</h2>${span}`;
  }
  function syncExistingDom(doc, status, opt5, opt7, tokens, card, bundle = lastBundle) {
    const leftEl = doc.getElementById("v9LiveQuotaHeadLeft"), stEl = !leftEl ? doc.getElementById("v9LiveQuotaStatus") : null;
    if (leftEl) leftEl.innerHTML = renderHeadLeftHtml(status);
    else if (stEl) {
      const show = Boolean(status.pillHtml && status.pillHtml !== "NEAR LIMIT" && status.pillState !== "fault");
      stEl.classList?.toggle?.("hidden", !show); stEl.setAttribute("data-state", show ? status.pillState : "nominal");
      if (show && status.pillAria) stEl.setAttribute("aria-label", status.pillAria); else stEl.removeAttribute("aria-label");
      stEl.innerHTML = show ? status.pillHtml : "";
    }
    const rightEl = doc.getElementById("v9LiveQuotaHeadRight");
    if (rightEl) rightEl.innerHTML = renderPacerLegendHtml();
    [["5h", opt5], ["7d", opt7]].forEach(([wk, opt]) => {
      const cap = wk === "7d" ? "7d" : "5h", hEl = doc.getElementById(`v9PacerHead${cap}`), sEl = doc.getElementById(`v9PacerStatus${cap}`), host = doc.getElementById(`v9PacerHost${cap}`);
      if (hEl) hEl.innerHTML = renderPanelHeadHtml(wk);
      if (sEl) { sEl.innerHTML = ""; sEl.remove?.(); }
      host?.closest?.(".v9-pacer-panel")?.classList?.toggle?.("is-dimmed", Boolean(status.isDimmed));
      mountPacerChart(wk, host, opt, tokens);
    });
    const footEl = doc.getElementById("v9LiveQuotaFooter") || card?.querySelector?.(".v9-lq-footer-legend");
    if (footEl) footEl.innerHTML = renderPoolFooterLegendInner(bundle);
    else if (card?.appendChild && typeof doc.createElement === "function") {
      const f = doc.createElement("div"); f.id = "v9LiveQuotaFooter"; f.className = "v9-lq-footer-legend v9-table-footer-legend";
      f.setAttribute?.("role", "note"); f.setAttribute?.("aria-label", "Live quota 3-pool key");
      f.innerHTML = renderPoolFooterLegendInner(bundle); card.appendChild(f);
    }
  }
  function render(bundle) {
    bindGlobalListeners();
    const doc = getDoc(), card = getCardEl(doc);
    if (!card) return;
    if (!bundle || typeof bundle !== "object") {
      disposeSlotChart("5h"); disposeSlotChart("7d"); lastBundle = null; lastScopeId = "";
      doc.getElementById?.("v9ScopedPacerBar")?.classList?.add?.("hidden");
      card.innerHTML = '<div class="v9-lq-head" id="v9LiveQuotaHead"><div class="v9-lq-head-left" id="v9LiveQuotaHeadLeft"><h2 id="v9LiveQuotaTitle" class="v9-card-title">Live Quota &amp; Burndown</h2></div></div><div class="v9-warmup-box">Waiting for quota telemetry</div>';
      return;
    }
    const nextScopeId = bundle.project_scope ? String(bundle.project_scope.project_id || bundle.project_scope.slug || "__scoped__").trim() : "";
    if (!nextScopeId || (lastScopeId && nextScopeId !== lastScopeId)) scopedPacerExpanded = false;
    lastScopeId = nextScopeId; lastBundle = bundle;
    if (V9.state?.pacerPoolFilter) poolFilter = normalizeSelectedPool(V9.state.pacerPoolFilter);
    syncScopedPacerUi(doc, bundle);
    const BD = V9.Burndown || {}, QC = V9.QuotaCards || {}, metric = V9.state?.metric || "steps";
    let status = QC.computeOverallQuotaStatus ? QC.computeOverallQuotaStatus(bundle) : { gPool: {}, pPool: {}, isDimmed: false, isOff: false, hasG: false, pillHtml: "OK", pillAria: "", pillState: "nominal", cardState: "nominal" };
    if (V9.state?.demoMode) status = Object.assign({}, status, { isStale: false, isOff: false, isDimmed: false, pillHtml: "DEMO", pillAria: "Demo snapshot preview", pillState: "demo", cardState: "nominal" });
    const pacerDoc = resolvePacerDoc(bundle), tokens = BD.readThemeTokens ? BD.readThemeTokens(doc) : null;
    const host5El = doc.getElementById("v9PacerHost5h"), host7El = doc.getElementById("v9PacerHost7d"), w5 = host5El?.clientWidth || 440, w7 = host7El?.clientWidth || 440;
    let t5 = buildTunedOpt("5h", pacerDoc, bundle, metric, w5, doc, tokens), t7 = buildTunedOpt("7d", pacerDoc, bundle, metric, w7, doc, tokens);
    card.setAttribute?.("data-state", status.cardState || "nominal");
    if (host5El && host7El && doc.getElementById("v9PacerHead5h") && doc.getElementById("v9PacerHead7d") && (!card.contains || (card.contains(host5El) && card.contains(host7El)))) {
      syncExistingDom(doc, status, t5.opt, t7.opt, t5.tokens, card, bundle); bindCardEvents(card); return;
    }
    disposeSlotChart("5h"); disposeSlotChart("7d");
    const dimCls = status.isDimmed ? " is-dimmed" : "";
    card.innerHTML = `<div class="v9-lq-head" id="v9LiveQuotaHead"><div class="v9-lq-head-left" id="v9LiveQuotaHeadLeft">${renderHeadLeftHtml(status)}</div><div class="v9-lq-head-right" id="v9LiveQuotaHeadRight">${renderPacerLegendHtml()}</div></div>
      <div class="v9-pacer-grid"><section class="v9-pacer-panel${dimCls}" data-pacer-win="5h" aria-labelledby="v9PacerHead5h"><div id="v9PacerHead5h" class="v9-pacer-panel-head">${renderPanelHeadHtml("5h")}</div><div id="v9PacerHost5h" class="v9-pacer-host"></div></section><section class="v9-pacer-panel${dimCls}" data-pacer-win="7d" aria-labelledby="v9PacerHead7d"><div id="v9PacerHead7d" class="v9-pacer-panel-head">${renderPanelHeadHtml("7d")}</div><div id="v9PacerHost7d" class="v9-pacer-host"></div></section></div>
      ${renderPoolFooterLegendHtml(bundle)}`;
    const m5 = doc.getElementById("v9PacerHost5h"), m7 = doc.getElementById("v9PacerHost7d");
    if (m5 && m7) {
      if (m5.clientWidth > 0 && (m5.clientWidth < 380) !== (w5 < 380)) t5 = buildTunedOpt("5h", pacerDoc, bundle, metric, m5.clientWidth, doc, tokens);
      if (m7.clientWidth > 0 && (m7.clientWidth < 380) !== (w7 < 380)) t7 = buildTunedOpt("7d", pacerDoc, bundle, metric, m7.clientWidth, doc, tokens);
      mountPacerChart("5h", m5, t5.opt, t5.tokens); mountPacerChart("7d", m7, t7.opt, t7.tokens);
    } else if (BD.renderPacerFallbackSvg) {
      const tmp5 = { innerHTML: "" }, tmp7 = { innerHTML: "" };
      BD.renderPacerFallbackSvg(tmp5, "5h", t5.opt, t5.tokens); BD.renderPacerFallbackSvg(tmp7, "7d", t7.opt, t7.tokens);
      card.innerHTML = card.innerHTML.replace('<div id="v9PacerHost5h" class="v9-pacer-host"></div>', `<div id="v9PacerHost5h" class="v9-pacer-host">${tmp5.innerHTML}</div>`).replace('<div id="v9PacerHost7d" class="v9-pacer-host"></div>', `<div id="v9PacerHost7d" class="v9-pacer-host">${tmp7.innerHTML}</div>`);
    }
    bindCardEvents(card);
  }
  function dispose() {
    disposeSlotChart("5h"); disposeSlotChart("7d"); disposeGen += 1; pacerReqId += 1;
    lastBundle = null; pacerPending = null; lastFetchedGenAt = ""; lastFetchedPeriodSig = ""; poolFilter = "all"; scopedPacerExpanded = false; lastScopeId = "";
    if (V9.state) { V9.state.pacerPoolFilter = "all"; V9.state.pacerData = null; V9.state.liveQuotaSnap = null; }
    const doc = getDoc(), card = getCardEl(doc);
    if (card) card.innerHTML = "";
    doc?.getElementById?.("v9ScopedPacerBar")?.classList?.add?.("hidden");
    V9.BudgetLimits?.closeDialog?.(false);
  }
  V9.LiveQuota = {
    render, dispose, ensurePacerLoaded, resolvePacerDoc, buildPacerPeriodSpec, setAdvisorOpen, setPoolFilter, expandScopedPacer,
    getPoolFilter: () => poolFilter, isPoolActive, selectCellSeries, computeVelocityProjection, formatRunAdvisorModel, formatPacerResetText,
    formatPacerResetClock, renderFooterRowHtml, renderPanelFooterHtml, renderPoolFooterLegendHtml, renderScopedPacerHtml, tunePacerOption, getLastBundle: () => lastBundle,
  };
})();
