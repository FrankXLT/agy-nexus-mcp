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
  let poolFilter = "all", pacerPending = null, lastFetchedGenAt = "", lastFetchedPeriodSig = "", disposeGen = 0, pacerReqId = 0, densityRaf = 0;
  if (V9.state && V9.state.scopedPacerExpanded === undefined) V9.state.scopedPacerExpanded = false;
  const isScopedExp = () => Boolean(V9.state && V9.state.scopedPacerExpanded !== undefined ? V9.state.scopedPacerExpanded : scopedPacerExpanded);
  const setScopedExp = (v) => { scopedPacerExpanded = Boolean(v); if (V9.state) V9.state.scopedPacerExpanded = scopedPacerExpanded; };
  const boundCtrl = typeof WeakSet === "function" ? new WeakSet() : null;
  const chartSlots = { "5h": { chart: null, roCleanup: null, pendingCleanup: null, lastNarrow: null }, "7d": { chart: null, roCleanup: null, pendingCleanup: null, lastNarrow: null } };

  const getDoc = () => (typeof document !== "undefined" ? document : (winRef.document || gRef.document || null));
  const esc = (s) => (V9.escHtml ? V9.escHtml(s) : String(s ?? "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;").replace(/'/g, "&#39;"));
  const clampPct = (v) => (Number.isFinite(Number(v)) ? Math.round(Math.max(0, Math.min(100, Number(v))) * 100) / 100 : 0);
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
  const renderPacerLegendHtml = () => '<div class="v9-pacer-legend" aria-label="Pacer curve key"><span class="v9-pacer-leg-item"><span class="v9-line-key is-solid" aria-hidden="true"></span><span>Actual</span></span><span class="v9-pacer-leg-item"><span class="v9-line-key is-dotted" aria-hidden="true"></span><span>Active Avg</span></span><span class="v9-pacer-leg-item"><span class="v9-line-key is-dashed" aria-hidden="true"></span><span>Expected</span></span></div>';
  const formatCapResetShort = (raw) => {
    const ms = Date.parse(String(raw || ""));
    try { return Number.isFinite(ms) ? new Intl.DateTimeFormat("en-US", { month: "short", day: "numeric", timeZone: "UTC" }).format(new Date(ms)) : ""; } catch (_e) { return ""; }
  };
  function resolveFooterPoolMeta(poolKey, bundle, pacerDoc) {
    const b = bundle || lastBundle || V9.state?.bundle || null, PM = V9.PacerMath;
    if (!b || typeof b !== "object") return "";
    if (poolKey === "api") {
      const gab = b.gemini_api_budget || b.quota_and_pools?.gemini_api_budget || pacerDoc?.gemini_api_budget || pacerDoc?.api_budget || null, cap = PM?.resolveApiCapInfo ? PM.resolveApiCapInfo(b, pacerDoc) : null;
      if (cap ? cap.capped : Boolean(gab?.spend_cap_reached || gab?.spend_cap_latch?.is_capped || gab?.spend_cap_latch?.active || /cap.?reached|spend.?cap/i.test(String(gab?.state || "")) || b.api_cap_reached || b.quota_summary?.api_cap_reached)) {
        const lbl = String(gab?.cap_reset_label || gab?.spend_cap_latch?.cap_reset_label || formatCapResetShort(cap?.resetTime || gab?.spend_cap_latch?.reset_time || gab?.reset_time || b.api_cap_reset_time || "")).trim().replace(/^cap\s+/i, "").trim();
        return lbl ? (/cap/i.test(lbl) ? `0% \u00b7 ${lbl}` : `0% \u00b7 Cap ${lbl}`) : "0% \u00b7 Cap";
      }
      if (cap ? !cap.configured : (!gab || gab.configured === false || /^(not\s*configured|unconfigured)$/i.test(String(gab.state || "")))) return "";
      const rems = ["5h", "7d"].map((w) => gab?.windows?.[w]).filter(Boolean).map((w) => (w.headroom_pct ?? w.remaining_pct ?? (Number(w.limit_usd) > 0 && w.spent_usd != null ? clampPct((1 - Number(w.spent_usd) / Number(w.limit_usd)) * 100) : null))).filter((v) => v != null && Number.isFinite(Number(v))).map(clampPct);
      if (!rems.length && PM?.computeApiPacerModel) ["5h", "7d"].forEach((w) => { const m = PM.computeApiPacerModel(w, pacerDoc, b); if (m?.curRem != null && Number.isFinite(Number(m.curRem))) rems.push(clampPct(m.curRem)); });
      return rems.length ? `${Math.round(Math.min(...rems))}%` : (gab?.remaining_pct != null && Number.isFinite(Number(gab.remaining_pct)) ? `${Math.round(clampPct(gab.remaining_pct))}%` : "");
    }
    const pk = poolKey === "partner" ? "claude" : "google", mods = PM?.computeIdePacerModel ? ["5h", "7d"].map((w) => PM.computeIdePacerModel(w, poolKey === "partner" ? "partner" : "google", pacerDoc, b)).filter(Boolean) : [];
    const isSb = (m) => Boolean(m && (m.isStandby || m.state === "STANDBY"));
    if (mods.length) { const act = mods.filter((m) => !isSb(m) && m.state !== "EMPTY" && m.curRem != null && Number.isFinite(Number(m.curRem))).map((m) => clampPct(m.curRem)); return act.length ? `${Math.round(Math.min(...act))}%` : (mods.some(isSb) ? "100% \u00b7 Standby" : ""); }
    const po = b.quota_and_pools?.pools?.[pk] || {}, bks = [po.bucket_5h, po.bucket_weekly].filter((k) => k && typeof k === "object"), isRawSb = (k) => k.standby === true || k.cycle_state === "STANDBY" || (!k.has_active_reset && (k.remaining_pct != null || k.used_pct != null) && clampPct(k.remaining_pct ?? (100 - Number(k.used_pct))) >= 99.9);
    const act = bks.filter((k) => !isRawSb(k) && (k.remaining_pct != null || k.used_pct != null)).map((k) => clampPct(k.remaining_pct ?? (100 - Number(k.used_pct))));
    return act.length ? `${Math.round(Math.min(...act))}%` : (bks.some(isRawSb) ? "100% \u00b7 Standby" : "");
  }
  const renderPoolFooterLegendInner = (bundle, pacerDoc) => [["google", "is-gemini", "Gemini Pool"], ["partner", "is-partner", "Partner Pool"], ["api", "is-api", "Metered API"]].map(([pk, cls, lbl]) => { const m = resolveFooterPoolMeta(pk, bundle, pacerDoc); return `<span class="v9-lg-item v9-lq-pool-item" data-pool="${pk}"><span class="v9-pool-dot ${cls}" aria-hidden="true"></span><span>${lbl}${m ? ` <span style="color:var(--text-muted);font-variant-numeric:tabular-nums;">${esc(m)}</span>` : ""}</span></span>`; }).join("");
  const renderPoolFooterLegendHtml = (bundle, pacerDoc) => `<div id="v9LiveQuotaFooter" class="v9-lq-footer-legend v9-table-footer-legend" role="note" aria-label="Live quota 3-pool key">${renderPoolFooterLegendInner(bundle, pacerDoc)}</div>`;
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
      if ((w < 420) !== slot.lastNarrow && lastBundle) render(lastBundle);
    };
    slot.roCleanup = defaults?.observeChartResize ? defaults.observeChartResize(host, chart, { onResize }) : bindSlotRo(host, onResize);
  }

  function mountPacerChart(winKey, host, opt, tokens, hasNotice) {
    if (!host) return;
    const ec = winRef.echarts || gRef.echarts;
    if (!ec || typeof ec.init !== "function") { disposeSlotChart(winKey); V9.Burndown?.renderPacerFallbackSvg?.(host, winKey, opt, tokens, hasNotice); return; }
    if (!opt?.series?.length) { disposeSlotChart(winKey); host.innerHTML = hasNotice ? "" : '<div class="v9-warmup-box">No active cycle samples</div>'; return; }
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
    slot.lastNarrow = w < 420;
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
    Array.from(card.querySelectorAll("[data-v9-pool-filter], .v9-lq-pool-item[data-pool]")).forEach((el) => {
      if (!el || typeof el.addEventListener !== "function" || boundCtrl?.has(el)) return;
      boundCtrl?.add(el);
      const act = () => setPoolFilter(el.getAttribute?.("data-v9-pool-filter") || el.getAttribute?.("data-pool") || "all", true);
      el.addEventListener("click", act);
      el.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault?.(); if (e.key === "Enter") act(); } });
      el.addEventListener("keyup", (e) => { if (e.key === " ") { e.preventDefault?.(); act(); } });
    });
  }

  function resizePacerCharts() {
    if (!isPacerHostVisible()) return;
    const doc = getDoc();
    let needRerender = false;
    ["5h", "7d"].forEach((wk) => {
      const slot = chartSlots[wk], host = doc?.getElementById?.(`v9PacerHost${wk}`);
      if (!slot?.chart || slot.chart.isDisposed?.() || !host || host.isConnected === false) return;
      if (slot.chart.getDom && slot.chart.getDom() !== host) return;
      const w = Math.round(host.clientWidth || 0), h = Math.round(host.clientHeight || 0);
      if (w > 0 && h > 0) {
        try { slot.chart.resize?.({ width: w, height: h }); } catch (_e) {}
        if (slot.lastNarrow !== null && (w < 420) !== slot.lastNarrow) needRerender = true;
      }
    });
    if (needRerender && lastBundle) { try { render(lastBundle); } catch (_e) {} }
  }
  const renderScopedPacerHtml = () => [["google", "is-gemini", "Gemini Pool"], ["partner", "is-partner", "Partner Pool"], ["api", "is-api", "Metered API"]]
    .map(([pool, dotCls, label]) => `<span class="v9-spb-pill" data-pool="${pool}"><span class="v9-pool-dot ${dotCls}" aria-hidden="true"></span><span>${label}</span></span>`).join("");
  function rescueScopedToggleBtn(doc) {
    const bar = doc?.getElementById?.("v9ScopedPacerBar"), btn = doc?.getElementById?.("v9ScopedPacerToggleBtn");
    if (!bar || !btn || btn.parentElement === bar) return;
    if (btn.parentElement && typeof btn.parentElement.removeChild === "function") btn.parentElement.removeChild(btn);
    if (typeof bar.appendChild === "function") bar.appendChild(btn);
  }
  function bindScopedToggleBtn(btn) {
    if (!btn || typeof btn.addEventListener !== "function" || boundCtrl?.has(btn)) return;
    boundCtrl?.add(btn);
    btn.addEventListener("click", () => {
      setScopedExp(!isScopedExp());
      if (lastBundle) render(lastBundle);
      else syncScopedPacerUi(getDoc(), { project_scope: true });
      if (isScopedExp()) resizePacerCharts();
    });
  }
  function syncScopedPacerUi(doc, bundle, dockBtn = true) {
    const bar = doc?.getElementById?.("v9ScopedPacerBar"), host = doc?.getElementById?.("v9ScopedPacerHost");
    const btn = doc?.getElementById?.("v9ScopedPacerToggleBtn"), card = doc?.getElementById?.("v9LiveQuotaCard");
    const headRight = doc?.getElementById?.("v9LiveQuotaHeadRight"), hasCl = (el) => typeof el?.classList?.contains === "function";
    const scoped = Boolean(bundle?.project_scope), exp = isScopedExp();
    if (!scoped) {
      rescueScopedToggleBtn(doc);
      if (hasCl(bar)) { bar.classList.add("hidden"); bar.classList.remove("is-expanded"); }
      if (bar) bar.hidden = true;
      if (host) { host.innerHTML = ""; if (hasCl(host)) host.classList.add("hidden"); host.hidden = true; }
      if (btn) { btn.setAttribute?.("aria-expanded", "false"); btn.textContent = "5h & 7d Pacers"; }
      if (hasCl(card)) card.classList.remove("hidden");
      if (card) card.hidden = false;
      return;
    }
    if (exp) {
      if (host) { host.innerHTML = ""; if (hasCl(host)) host.classList.add("hidden"); host.hidden = true; }
      if (hasCl(bar)) { bar.classList.add("hidden"); bar.classList.remove("v9-card"); bar.classList.add("is-flat", "is-expanded"); }
      if (bar) bar.hidden = true;
      if (hasCl(card)) card.classList.remove("hidden");
      if (card) card.hidden = false;
      if (btn) {
        btn.setAttribute?.("aria-expanded", "true"); btn.textContent = "Hide Pacers"; bindScopedToggleBtn(btn);
        if (dockBtn && headRight && btn.parentElement !== headRight && typeof headRight.appendChild === "function") {
          if (btn.parentElement && typeof btn.parentElement.removeChild === "function") btn.parentElement.removeChild(btn);
          headRight.appendChild(btn);
        }
      }
      return;
    }
    rescueScopedToggleBtn(doc);
    if (hasCl(bar)) { bar.classList.remove("hidden", "v9-card", "is-expanded"); bar.classList.add("is-flat"); }
    if (bar) bar.hidden = false;
    if (host) { host.innerHTML = renderScopedPacerHtml(); if (hasCl(host)) host.classList.remove("hidden"); host.hidden = false; }
    if (btn) { btn.setAttribute?.("aria-expanded", "false"); btn.textContent = "5h & 7d Pacers"; bindScopedToggleBtn(btn); }
    if (hasCl(card)) card.classList.add("hidden");
    if (card) card.hidden = true;
  }
  function expandScopedPacer() {
    const doc = getDoc(), card = doc?.getElementById?.("v9LiveQuotaCard") || null;
    setScopedExp(true);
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
  const SAFE_COL_RE = /^(#[0-9a-fA-F]{3,8}|var\(--[a-zA-Z0-9_-]+\)|rgba?\([0-9.,\s%]+\)|hsl\([0-9.,\s%]+\))$/;
  function resolveThreePoolColors(doc, tokens) {
    const dark = isDarkTheme(doc), gFb = dark ? "#60A5FA" : "#2563EB", pFb = dark ? "#A78BFA" : "#6D28D9", aFb = dark ? "#F59E0B" : "#B45309";
    const safePool = (raw, fb) => (typeof raw === "string" && SAFE_COL_RE.test(raw.trim()) ? raw.trim() : fb);
    const rawG = safePool(readCssVar(doc, "--v9-pool-gemini", "") || (tokens?.poolGemini || ""), gFb);
    const rawP = safePool(readCssVar(doc, "--v9-pool-partner", "") || (tokens?.poolPartner || ""), pFb);
    const rawA = safePool(readCssVar(doc, "--v9-pool-api", "") || (tokens?.poolApi || ""), aFb);
    const badG = !rawG || /^(#b91c1c|#dc2626|#f87171)$/i.test(rawG), orangeP = !rawP || /^(#c2410c|#fb923c|#ea580c|#f97316)$/i.test(rawP);
    return { google: badG ? gFb : rawG, partner: orangeP ? pFb : rawP, api: rawA || aFb };
  }
  function tunePacerOption(opt, hostWidth, doc, tokens) {
    if (!opt || typeof opt !== "object") return { opt, tokens };
    const cols = resolveThreePoolColors(doc, tokens), narrow = Number(hostWidth || 440) < 420, fs = V9.UiShared?.scaleFontPx ? V9.UiShared.scaleFontPx(narrow ? 10 : 10.5, 11) : 11;
    const nextGrid = Object.assign({}, opt.grid || {}, { left: narrow ? 54 : 56, right: 16, top: 12, bottom: narrow ? 34 : 36, containLabel: false });
    const tuneAx = (ax, isX) => (Array.isArray(ax) ? ax.map((a) => tuneAx(a, isX)) : (!ax || typeof ax !== "object" ? ax : Object.assign({}, ax, {
      nameGap: isX ? (narrow ? 20 : 21) : (narrow ? 39 : 41), nameTextStyle: Object.assign({}, ax.nameTextStyle || {}, { fontSize: fs }), axisLabel: Object.assign({}, ax.axisLabel || {}, isX ? { fontSize: fs, margin: 8, alignMinLabel: ax.axisLabel?.alignMinLabel ?? "left", alignMaxLabel: ax.axisLabel?.alignMaxLabel ?? "right" } : { fontSize: fs, margin: 8 }),
    })));
    const series = Array.isArray(opt.series) ? opt.series.map((sr) => {
      if (!sr || typeof sr !== "object") return sr;
      const id = String(sr.id || "").toLowerCase(), nm = String(sr.name || "").toLowerCase();
      const isApi = id.startsWith("api_") || /\bapi\b/.test(nm), isDanger = id.endsWith("_proj_danger");
      const isPartner = id.startsWith("partner_") || id.startsWith("claude_") || /\bpartner\b|\bclaude\b/.test(nm);
      const col = isDanger ? null : (isApi ? cols.api : (isPartner ? cols.partner : (id.startsWith("google_") || /\bgoogle\b|\bgemini\b/.test(nm) ? cols.google : null)));
      if (!col) return sr;
      const next = Object.assign({}, sr, { lineStyle: sr.lineStyle ? Object.assign({}, sr.lineStyle, { color: col }) : sr.lineStyle, itemStyle: sr.itemStyle ? Object.assign({}, sr.itemStyle, { color: col }) : (isApi ? { color: col } : sr.itemStyle) });
      if (isApi && sr.markLine?.lineStyle && !sr.markLine.silent) next.markLine = Object.assign({}, sr.markLine, { lineStyle: Object.assign({}, sr.markLine.lineStyle, { color: col }) });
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
  const renderHeadLeftHtml = () => '<h2 id="v9LiveQuotaTitle" class="v9-card-title">Live Quota &amp; Burndown</h2>';
  const attachQuotaHelp = (card, doc) => V9.PlotHelp?.attach?.("quota", card?.querySelector?.("#v9LiveQuotaTitle") || doc?.getElementById?.("v9LiveQuotaTitle"));
  const NOTICE_WRAP_CSS = "position:absolute;top:38px;right:16px;bottom:34px;left:54px;display:flex;align-items:center;justify-content:center;pointer-events:none;z-index:2;padding:4px;";
  const NOTICE_PILL_CSS = "max-width:100%;padding:5px 10px;border:1px solid var(--border-subtle);border-radius:999px;background:var(--bg-surface);background:color-mix(in srgb,var(--bg-surface) 92%,transparent);color:var(--text-secondary);font-family:var(--font-mono);font-size:var(--ts-xs,11px);line-height:1.3;text-align:center;box-shadow:0 1px 2px rgba(0,0,0,0.06);";
  const renderCenterNoticeHtml = (n) => (!n?.text ? "" : `<div class="v9-pacer-notice" data-v9-pacer-notice="${esc(n.kind || "standby")}" role="status" aria-live="polite" style="${NOTICE_WRAP_CSS}"><span style="${NOTICE_PILL_CSS}">${esc(n.text)}</span></div>`);
  function syncPanelNotice(doc, host, notice) {
    const panel = host?.closest?.(".v9-pacer-panel");
    if (!panel || typeof panel.querySelector !== "function") return;
    if (panel.style) panel.style.position = "relative";
    let wrap = panel.querySelector("[data-v9-pacer-notice]");
    if (!notice?.text) { wrap?.remove?.(); return; }
    if (!wrap && typeof doc?.createElement === "function") {
      wrap = doc.createElement("div"); wrap.className = "v9-pacer-notice"; wrap.setAttribute?.("role", "status"); wrap.setAttribute?.("aria-live", "polite");
      if (wrap.style) wrap.style.cssText = NOTICE_WRAP_CSS;
      const pill = doc.createElement("span"); if (pill.style) pill.style.cssText = NOTICE_PILL_CSS;
      wrap.appendChild?.(pill); panel.appendChild?.(wrap);
    }
    if (!wrap) return;
    wrap.setAttribute?.("data-v9-pacer-notice", notice.kind || "standby");
    (wrap.querySelector?.("span") || wrap.firstChild || wrap).textContent = notice.text;
  }
  function syncExistingDom(doc, status, opt5, opt7, tokens, card, bundle, pacerDoc, n5, n7) {
    const leftEl = doc.getElementById("v9LiveQuotaHeadLeft"), stEl = doc.getElementById("v9LiveQuotaStatus"), rightEl = doc.getElementById("v9LiveQuotaHeadRight");
    if (leftEl) leftEl.innerHTML = renderHeadLeftHtml(); else if (stEl) stEl.remove?.();
    attachQuotaHelp(card, doc);
    if (rightEl) rightEl.innerHTML = renderPacerLegendHtml();
    [["5h", opt5, n5], ["7d", opt7, n7]].forEach(([wk, opt, notice]) => {
      const hEl = doc.getElementById(`v9PacerHead${wk}`), sEl = doc.getElementById(`v9PacerStatus${wk}`), host = doc.getElementById(`v9PacerHost${wk}`);
      if (hEl) hEl.innerHTML = renderPanelHeadHtml(wk); if (sEl) { sEl.innerHTML = ""; sEl.remove?.(); }
      host?.closest?.(".v9-pacer-panel")?.classList?.toggle?.("is-dimmed", Boolean(status.isDimmed));
      mountPacerChart(wk, host, opt, tokens, Boolean(notice?.text)); syncPanelNotice(doc, host, notice);
    });
    const footEl = doc.getElementById("v9LiveQuotaFooter") || card?.querySelector?.(".v9-lq-footer-legend");
    if (footEl) footEl.innerHTML = renderPoolFooterLegendInner(bundle, pacerDoc);
    else if (card?.appendChild && typeof doc.createElement === "function") {
      const f = doc.createElement("div"); f.id = "v9LiveQuotaFooter"; f.className = "v9-lq-footer-legend v9-table-footer-legend";
      f.setAttribute?.("role", "note"); f.setAttribute?.("aria-label", "Live quota 3-pool key"); f.innerHTML = renderPoolFooterLegendInner(bundle, pacerDoc); card.appendChild(f);
    }
  }
  function render(bundle) {
    bindGlobalListeners();
    const doc = getDoc(), card = getCardEl(doc); if (!card) return;
    if (!bundle || typeof bundle !== "object") {
      rescueScopedToggleBtn(doc); setScopedExp(false); disposeSlotChart("5h"); disposeSlotChart("7d"); lastBundle = null; lastScopeId = "";
      const bar = doc.getElementById?.("v9ScopedPacerBar");
      if (bar) { bar.classList?.add?.("hidden"); bar.classList?.remove?.("is-expanded"); bar.hidden = true; }
      card.innerHTML = `<div class="v9-lq-head" id="v9LiveQuotaHead"><div class="v9-lq-head-left" id="v9LiveQuotaHeadLeft">${renderHeadLeftHtml()}</div></div><div class="v9-warmup-box">Waiting for quota telemetry</div>`;
      attachQuotaHelp(card, doc); return;
    }
    const nextScopeId = bundle.project_scope ? String(bundle.project_scope.project_id || bundle.project_scope.slug || "__scoped__").trim() : "";
    if (!nextScopeId || (lastScopeId && nextScopeId !== lastScopeId)) setScopedExp(false);
    lastScopeId = nextScopeId; lastBundle = bundle;
    if (V9.state?.pacerPoolFilter) poolFilter = normalizeSelectedPool(V9.state.pacerPoolFilter);
    rescueScopedToggleBtn(doc); syncScopedPacerUi(doc, bundle, false);
    const BD = V9.Burndown || {}, QC = V9.QuotaCards || {}, metric = V9.state?.metric || "steps";
    let status = QC.computeOverallQuotaStatus ? QC.computeOverallQuotaStatus(bundle) : { gPool: {}, pPool: {}, isDimmed: false, isOff: false, hasG: false, pillHtml: "OK", pillAria: "", pillState: "nominal", cardState: "nominal" };
    if (V9.state?.demoMode) status = Object.assign({}, status, { isStale: false, isOff: false, isDimmed: false, pillHtml: "DEMO", pillAria: "Demo snapshot preview", pillState: "demo", cardState: "nominal" });
    const pacerDoc = resolvePacerDoc(bundle), tokens = BD.readThemeTokens ? BD.readThemeTokens(doc) : null;
    const host5El = doc.getElementById("v9PacerHost5h"), host7El = doc.getElementById("v9PacerHost7d"), w5 = host5El?.clientWidth || 440, w7 = host7El?.clientWidth || 440;
    const n5 = BD.resolvePacerCenterNotice?.("5h", pacerDoc, bundle, { metric, poolFilter }) || null, n7 = BD.resolvePacerCenterNotice?.("7d", pacerDoc, bundle, { metric, poolFilter }) || null;
    let t5 = buildTunedOpt("5h", pacerDoc, bundle, metric, w5, doc, tokens), t7 = buildTunedOpt("7d", pacerDoc, bundle, metric, w7, doc, tokens);
    card.setAttribute?.("data-state", status.cardState || "nominal");
    if (host5El && host7El && doc.getElementById("v9PacerHead5h") && doc.getElementById("v9PacerHead7d") && (!card.contains || (card.contains(host5El) && card.contains(host7El)))) {
      syncExistingDom(doc, status, t5.opt, t7.opt, t5.tokens, card, bundle, pacerDoc, n5, n7);
      if (bundle.project_scope && isScopedExp()) syncScopedPacerUi(doc, bundle); bindCardEvents(card); return;
    }
    disposeSlotChart("5h"); disposeSlotChart("7d");
    const dimCls = status.isDimmed ? " is-dimmed" : "";
    card.innerHTML = `<div class="v9-lq-head" id="v9LiveQuotaHead"><div class="v9-lq-head-left" id="v9LiveQuotaHeadLeft">${renderHeadLeftHtml()}</div><div class="v9-lq-head-right" id="v9LiveQuotaHeadRight">${renderPacerLegendHtml()}</div></div>
      <div class="v9-pacer-grid"><section class="v9-pacer-panel${dimCls}" data-pacer-win="5h" aria-labelledby="v9PacerHead5h" style="position:relative;"><div id="v9PacerHead5h" class="v9-pacer-panel-head">${renderPanelHeadHtml("5h")}</div><div id="v9PacerHost5h" class="v9-pacer-host"></div>${renderCenterNoticeHtml(n5)}</section><section class="v9-pacer-panel${dimCls}" data-pacer-win="7d" aria-labelledby="v9PacerHead7d" style="position:relative;"><div id="v9PacerHead7d" class="v9-pacer-panel-head">${renderPanelHeadHtml("7d")}</div><div id="v9PacerHost7d" class="v9-pacer-host"></div>${renderCenterNoticeHtml(n7)}</section></div>
      ${renderPoolFooterLegendHtml(bundle, pacerDoc)}`;
    const m5 = doc.getElementById("v9PacerHost5h"), m7 = doc.getElementById("v9PacerHost7d");
    if (m5 && m7) {
      if (m5.clientWidth > 0 && (m5.clientWidth < 420) !== (w5 < 420)) t5 = buildTunedOpt("5h", pacerDoc, bundle, metric, m5.clientWidth, doc, tokens);
      if (m7.clientWidth > 0 && (m7.clientWidth < 420) !== (w7 < 420)) t7 = buildTunedOpt("7d", pacerDoc, bundle, metric, m7.clientWidth, doc, tokens);
      mountPacerChart("5h", m5, t5.opt, t5.tokens, Boolean(n5?.text)); mountPacerChart("7d", m7, t7.opt, t7.tokens, Boolean(n7?.text));
    } else if (BD.renderPacerFallbackSvg) {
      const tmp5 = { innerHTML: "" }, tmp7 = { innerHTML: "" };
      BD.renderPacerFallbackSvg(tmp5, "5h", t5.opt, t5.tokens, Boolean(n5?.text)); BD.renderPacerFallbackSvg(tmp7, "7d", t7.opt, t7.tokens, Boolean(n7?.text));
      card.innerHTML = card.innerHTML.replace('<div id="v9PacerHost5h" class="v9-pacer-host"></div>', `<div id="v9PacerHost5h" class="v9-pacer-host">${tmp5.innerHTML}</div>`).replace('<div id="v9PacerHost7d" class="v9-pacer-host"></div>', `<div id="v9PacerHost7d" class="v9-pacer-host">${tmp7.innerHTML}</div>`);
    }
    attachQuotaHelp(card, doc); if (bundle.project_scope && isScopedExp()) syncScopedPacerUi(doc, bundle); bindCardEvents(card);
  }
  function dispose() {
    disposeSlotChart("5h"); disposeSlotChart("7d"); disposeGen += 1; pacerReqId += 1;
    lastBundle = null; pacerPending = null; lastFetchedGenAt = ""; lastFetchedPeriodSig = ""; poolFilter = "all"; lastScopeId = "";
    setScopedExp(false);
    if (V9.state) { V9.state.pacerPoolFilter = "all"; V9.state.pacerData = null; V9.state.liveQuotaSnap = null; }
    const doc = getDoc(), card = getCardEl(doc);
    rescueScopedToggleBtn(doc);
    if (card) card.innerHTML = "";
    const bar = doc?.getElementById?.("v9ScopedPacerBar");
    if (bar) { bar.classList?.add?.("hidden"); bar.classList?.remove?.("is-expanded"); bar.hidden = true; }
    V9.BudgetLimits?.closeDialog?.(false);
  }
  function isPacerHostVisible() {
    const doc = getDoc(), card = getCardEl(doc);
    if (!card || card.isConnected === false) return false;
    const h5 = doc?.getElementById?.("v9PacerHost5h"), h7 = doc?.getElementById?.("v9PacerHost7d");
    if (!h5 && !h7) return false;
    const isHiddenEl = (el) => {
      if (!el) return false;
      if (el.hidden || el.style?.display === "none" || el.classList?.contains?.("hidden") || el.closest?.(".hidden, [hidden]")) return true;
      try { return typeof winRef.getComputedStyle === "function" && winRef.getComputedStyle(el)?.display === "none"; } catch (_e) { return false; }
    };
    return !isHiddenEl(card) && !isHiddenEl(doc?.getElementById?.("v9AnalyticsView")) && !((!h5 || isHiddenEl(h5)) && (!h7 || isHiddenEl(h7)));
  }
  const scheduleDensityResize = () => {
    if (densityRaf) return;
    let ran = false;
    const run = () => { ran = true; densityRaf = 0; if (isPacerHostVisible()) resizePacerCharts(); };
    const raf = typeof winRef.requestAnimationFrame === "function" ? winRef.requestAnimationFrame.bind(winRef) : (typeof requestAnimationFrame === "function" ? requestAnimationFrame : null);
    if (!raf) { run(); return; }
    try { densityRaf = raf(run); if (ran) densityRaf = 0; } catch (_e) { densityRaf = 0; }
  };
  if (winRef && typeof winRef.addEventListener === "function" && V9._v9LiveQuotaDensityWin !== winRef) {
    V9._v9LiveQuotaDensityWin = winRef;
    winRef.addEventListener("v9-density-changed", scheduleDensityResize);
  }
  V9.LiveQuota = {
    render, dispose, resizePacerCharts, ensurePacerLoaded, resolvePacerDoc, buildPacerPeriodSpec, setAdvisorOpen, setPoolFilter, expandScopedPacer,
    getPoolFilter: () => poolFilter, isPoolActive, selectCellSeries, computeVelocityProjection, formatRunAdvisorModel, formatPacerResetText,
    formatPacerResetClock, renderFooterRowHtml, renderPanelFooterHtml, renderPoolFooterLegendHtml, renderScopedPacerHtml, tunePacerOption, getLastBundle: () => lastBundle,
  };
})();
