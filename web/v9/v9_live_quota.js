/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 — Live Quota & Burndown Card (Dual 5-Hour & 7-Day Pacer Panels) */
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
    const n = Number(v || 0);
    if (!Number.isFinite(n)) return "$0";
    const cents = Math.round(n * 100);
    if (cents === 0) return "$0";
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

  const renderPacerLegendHtml = () => '<div class="v9-pacer-legend" aria-label="Pacer curve key"><span class="v9-pacer-leg-item"><span class="v9-line-key is-solid" aria-hidden="true"></span><span>Actual</span></span><span class="v9-pacer-leg-item"><span class="v9-line-key is-dotted" aria-hidden="true"></span><span>Active Avg</span></span><span class="v9-pacer-leg-item"><span class="v9-line-key is-dashed" aria-hidden="true"></span><span>Expected</span></span></div>';

  function renderPanelHeadHtml(winKey, proj) {
    const title = winKey === "7d" ? "7-Day Pacer" : "5-Hour Pacer";
    const gM = proj?.pools?.google, pM = proj?.pools?.partner, aM = proj?.pools?.api;
    const poolMods = [gM, pM, aM].filter((m) => m && m.state !== "EMPTY" && m.state !== "UNCONFIGURED");
    const activeMods = poolMods.filter((m) => m.state !== "STANDBY");
    const resetMod = proj?.resetTime ? { resetTime: proj.resetTime, curRem: proj.curRem, state: "ACTIVE" } : (activeMods.find((m) => m.resetTime) || null);
    const resetShort = resetMod ? formatPacerResetText(resetMod) : "", resetClock = resetMod ? formatPacerResetClock(resetMod) : "";
    const hasReset = Boolean(resetShort);
    const curRem = proj?.curRem != null ? proj.curRem : (activeMods.length ? Math.min(...activeMods.map((m) => (m.curRem != null ? m.curRem : 100))) : (poolMods.some((m) => m.state === "STANDBY") ? 100 : null));
    const allIdle = ["google", "partner", "api"].every((k) => { const st = proj?.states?.[k]; return st === "STANDBY" || st === "UNCONFIGURED" || st === "EMPTY" || (k === "api" && (aM?.curRem ?? 100) >= 99.95); });
    const isStandby = Boolean(proj?.isStandby ?? (!hasReset && (proj?.expPct == null || proj.expPct >= 99.95) && (proj?.currentMetricValue || 0) === 0 && allIdle && curRem !== null));
    const tone = (hasReset && (proj?.exhaustInLabel || (proj?.expPct != null && proj.expPct < 10))) || (curRem !== null && curRem < 10)
      ? "fault" : ((hasReset && proj?.expPct != null && proj.expPct < 25) || (curRem !== null && curRem < 25) ? "warn" : "nominal");
    let chipTxt = "Empty";
    if (isStandby) chipTxt = "Standby";
    else if (curRem !== null) {
      if (hasReset) {
        const atReset = proj?.exhaustInLabel ? proj.exhaustInLabel : (proj?.expPct != null ? `Est ${Math.round(proj.expPct)}% at reset` : "");
        chipTxt = [atReset, proj?.metricValueFmt].filter(Boolean).join(" · ") || "Active";
      } else {
        const isCold = activeMods.length > 0 && activeMods.every((m) => m.state === "COLD_START");
        chipTxt = isCold && !(proj?.currentMetricValue > 0) ? "Cold start" : (proj?.metricValueFmt || "Active");
      }
    } else if (proj?.states?.hasActiveData) chipTxt = proj?.metricValueFmt ? `-- · ${proj.metricValueFmt}` : "--";
    const tipParts = [`${title} synced to ${proj?.metricLabel || "Steps"}`];
    if (resetShort) tipParts.push(`Resets in ${resetShort}${resetClock ? ` (${resetClock})` : ""}`);
    return `<h3 class="v9-pacer-title">${esc(title)}</h3><span class="v9-pacer-exp-chip" data-tone="${tone}" title="${esc(tipParts.join(" · "))}">${esc(chipTxt)}</span>`;
  }

  function formatPacerResetText(mod) {
    if (!mod || mod.state === "STANDBY" || !mod.resetTime) return "";
    const QC = V9.QuotaCards;
    const rst = QC?.formatCompactReset ? QC.formatCompactReset({ has_active_reset: true, reset_time: mod.resetTime, remaining_pct: mod.curRem }) : null;
    if (rst) return (!rst.short || rst.short === "Active" || rst.short === "Standby" || rst.short === "Due" || rst.short === "100%") ? "" : rst.short;
    const ms = Date.parse(String(mod.resetTime));
    if (!Number.isFinite(ms)) return "";
    const diff = ms - Date.now();
    if (diff <= 0) return diff > -60000 ? "soon" : "";
    const totMin = Math.max(1, Math.floor(diff / 60000)), totHr = Math.floor(totMin / 60), remMin = totMin % 60;
    const days = Math.floor(totHr / 24), remHr = totHr % 24;
    return days >= 1 ? `${days}d ${remHr}h` : (totHr >= 1 ? `${totHr}h ${remMin}m` : `${totMin}m`);
  }

  function formatPacerResetClock(mod) {
    if (!mod || mod.state === "STANDBY" || !mod.resetTime) return "";
    const ms = Date.parse(String(mod.resetTime));
    if (!Number.isFinite(ms) || (ms + 60000) <= Date.now()) return "";
    if (typeof V9.fmtClock === "function") return String(V9.fmtClock(mod.resetTime) || "");
    const QC = V9.QuotaCards;
    const rst = QC?.formatCompactReset ? QC.formatCompactReset({ has_active_reset: true, reset_time: mod.resetTime, remaining_pct: mod.curRem }) : null;
    return rst?.clock ? String(rst.clock) : "";
  }

  function renderFooterRowHtml(pk, dotCls, label, pct, valTxt, isAll, isOn, extraTip) {
    const active = !isAll && isOn, muted = !isAll && !isOn;
    const cls = `v9-pacer-bar-row${active ? " is-active" : ""}${muted ? " is-muted" : ""}`;
    const baseTip = active ? `Show all pools (currently soloing ${label})` : `Solo ${label} across both Pacers`;
    const tip = extraTip ? `${baseTip}${extraTip}` : baseTip;
    const fillPct = (pct != null && pct !== "" && Number.isFinite(Number(pct))) ? clampPct(pct) : (pk === "all" ? 100 : 0);
    const fillCls = dotCls ? ` ${esc(dotCls)}` : (pk === "all" ? " is-all" : "");
    const dotHtml = dotCls ? `<span class="v9-pool-dot ${esc(dotCls)}" aria-hidden="true"></span>` : "";
    return `<div class="${cls}" role="button" tabindex="0" data-v9-pool-filter="${esc(pk)}" aria-pressed="${active ? "true" : "false"}" title="${esc(tip)}"><span class="v9-pacer-bar-lbl">${dotHtml}${esc(label)}</span><span class="v9-pacer-track" aria-hidden="true"><span class="v9-pacer-track-fill${fillCls}" style="inline-size:${fillPct.toFixed(1)}%"></span></span><span class="v9-pacer-bar-val">${esc(valTxt)}</span></div>`;
  }

  function renderPanelFooterHtml(winKey, proj, status, filter) {
    const BD = V9.Burndown;
    const f = BD?.normalizePoolFilter ? BD.normalizePoolFilter(filter) : { google: true, partner: true, api: true };
    const isAll = Boolean(f.google && f.partner && f.api), bars = [];
    const resetMeta = (mod) => { const s = formatPacerResetText(mod), c = s ? formatPacerResetClock(mod) : ""; return { short: s, tip: s ? ` · Resets in ${s}${c ? ` (${c})` : ""}` : "" }; };
    [["google", "is-gemini", proj?.pools?.google], ["partner", "is-partner", proj?.pools?.partner]].forEach(([pk, dotCls, mod]) => {
      if (!mod || mod.curRem == null) return;
      const rm = resetMeta(mod);
      const valTxt = rm.short ? `${fmtRem(mod.curRem)}% · ${rm.short}` : `${fmtRem(mod.curRem)}%`;
      bars.push(renderFooterRowHtml(pk, dotCls, mod.label, mod.curRem, valTxt, isAll, Boolean(f[pk]), rm.tip));
    });
    const apiMod = proj?.pools?.api;
    if (apiMod?.state === "ACTIVE") {
      const rm = resetMeta(apiMod);
      const apiPct = apiMod.curRem != null ? apiMod.curRem : (apiMod.limitUsd > 0 ? ((apiMod.headroomUsd ?? (apiMod.limitUsd - (apiMod.spentUsd || 0))) / apiMod.limitUsd) * 100 : 100);
      const valTxt = `${fmtBudgetUsd(apiMod.headroomUsd)} of ${fmtBudgetUsd(apiMod.limitUsd)}${rm.short ? ` · ${rm.short}` : ""}`;
      bars.push(renderFooterRowHtml("api", "is-api", "Gemini API", apiPct, valTxt, isAll, Boolean(f.api), rm.tip));
    }
    if (!bars.length) {
      const emptyTxt = (f.api && !f.google && !f.partner && apiMod?.state === "UNCONFIGURED")
        ? "Gemini API key not configured"
        : (status.isOff && !status.hasG ? "IDE Offline — waiting for quota sync" : "Awaiting cycle samples");
      return `<div class="v9-pacer-badges"><span class="v9-pacer-badge" data-tone="empty">${esc(emptyTxt)}</span></div>`;
    }
    return `<div class="v9-pacer-bars">${bars.join("")}</div>`;
  }

  function clearSlotWatchers(winKey) {
    const slot = chartSlots[winKey];
    slot.roCleanup?.(); slot.pendingCleanup?.(); slot.roCleanup = slot.pendingCleanup = null;
  }

  function disposeSlotChart(winKey) {
    clearSlotWatchers(winKey);
    const slot = chartSlots[winKey];
    if (slot.chart && (!slot.chart.isDisposed || !slot.chart.isDisposed())) slot.chart.dispose?.();
    slot.chart = slot.lastNarrow = null;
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
    const w = Math.round(host.clientWidth || winRef.innerWidth || 440), h = Math.round(host.clientHeight || 216);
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
        V9.state.pacerData = res; lastFetchedGenAt = sumGen || String(res.generated_at || ""); lastFetchedPeriodSig = periodSig;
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
    const needFetch = !pd || periodSig !== lastFetchedPeriodSig || (sumGenAt && sumGenAt !== lastFetchedGenAt && sumGenAt !== String(pd.generated_at || ""));
    if (needFetch) ensurePacerLoaded(false, sumGenAt, periodSig, bundle);
    return pd && typeof pd === "object" && (pd.buckets || pd.windows) ? pd : null;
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

  function resolveScopedApiMeta(bundle) {
    const b = bundle?.gemini_api_budget, pApi = bundle?.quota_and_pools?.pacer_summary?.api;
    const rawSt = String(b?.state || "").trim(), upSt = rawSt.toUpperCase();
    if (b ? (b.configured === false || upSt === "NOT CONFIGURED" || upSt === "UNCONFIGURED") : !pApi) return { text: "Not configured", tone: "muted", title: "Gemini API key not configured" };
    const fin = (v, fb) => (v != null && Number.isFinite(Number(v)) ? Number(v) : fb);
    const wins = ["5h", "7d"].map((wk) => {
      const w = b?.windows?.[wk] || pApi?.[wk], lim = fin(w?.limit_usd, 0);
      if (!w || lim <= 0) return null;
      const spent = Math.max(0, fin(w.spent_usd, lim - fin(w.headroom_usd, lim)));
      const remUsd = Math.max(0, fin(w.headroom_usd, fin(w.remaining_usd, lim - spent))), remPct = clampPct((remUsd / lim) * 100);
      return { wk, lim, spent, remUsd, remPct, over: spent >= lim || remUsd <= 0, low: w.headroom_ok === false || remPct < 25 };
    }).filter(Boolean);
    if (!wins.length) return { text: rawSt || "Not configured", tone: "muted", title: "Gemini API budget telemetry unavailable" };
    const text = wins.map((w) => `${w.wk} ${fmtBudgetUsd(w.spent)}/${fmtBudgetUsd(w.lim)}`).join(" · ");
    const title = `Gemini API Budget · ${wins.map((w) => `${w.wk} ${fmtBudgetUsd(w.remUsd)} of ${fmtBudgetUsd(w.lim)} left (${fmtRem(w.remPct)}%)`).join(" · ")}`;
    const fault = /^(OVER|BLOCKED|BUDGET_LOW)$/.test(upSt) || wins.some((w) => w.over || w.remPct < 10);
    const warn = /^(WARN|CAUTION|LOW HEADROOM)$/.test(upSt) || wins.some((w) => w.low);
    return { text, tone: fault ? "fault" : (warn ? "warn" : "nominal"), title };
  }

  function renderScopedPacerHtml(bundle) {
    const pools = bundle?.quota_and_pools?.pools || {}, QC = V9.QuotaCards || {}, now = Date.now();
    const remOf = (bk) => (!bk || typeof bk !== "object" ? null : (typeof QC.resolveRemainingPct === "function" && (bk.remaining_pct != null || bk.used_pct != null)
      ? QC.resolveRemainingPct(bk) : (bk.remaining_pct != null ? clampPct(bk.remaining_pct) : (bk.used_pct != null ? clampPct(100 - Number(bk.used_pct)) : null))));
    const fmtV = (v) => (v != null && Number.isFinite(Number(v)) ? `${fmtRem(v)}%` : "--");
    const toneOf = (vals) => { const n = vals.filter((v) => v != null && Number.isFinite(Number(v))).map(Number), mn = n.length ? Math.min(...n) : 100; return mn < 10 ? "fault" : (mn < 25 ? "warn" : "nominal"); };
    const pill = (pool, dotCls, tone, txt, tip) => `<span class="v9-spb-pill" data-pool="${pool}" data-tone="${esc(tone)}"${tip ? ` title="${esc(tip)}"` : ""}><span class="v9-scoped-pool-item"><span class="v9-pool-dot ${dotCls}" aria-hidden="true"></span><span>${esc(txt)}</span></span></span>`;
    let bestBk = null, bestMs = Infinity;
    const idePills = [["google", "is-gemini", "G", pools.google], ["partner", "is-partner", "P", pools.claude || pools.partner]].map(([pk, dot, tag, po]) => {
      const b5 = po?.bucket_5h, b7 = po?.bucket_weekly || po?.bucket_7d, r5 = remOf(b5), r7 = remOf(b7);
      [b5, b7].forEach((bk) => { const ms = bk && bk.has_active_reset !== false && bk.reset_time ? Date.parse(String(bk.reset_time)) : NaN; if (Number.isFinite(ms) && ms > now - 60000 && ms < bestMs) { bestMs = ms; bestBk = bk; } });
      return pill(pk, dot, toneOf([r5, r7]), `${tag} 5h ${fmtV(r5)} · 7d ${fmtV(r7)}`);
    });
    const rstShort = bestBk ? formatPacerResetText({ resetTime: bestBk.reset_time, curRem: remOf(bestBk), state: "ACTIVE" }) : "";
    const api = resolveScopedApiMeta(bundle);
    return idePills.join("") + pill("api", "is-api", api.tone, `API ${api.text}`, api.title) + (rstShort ? `<span class="v9-spb-reset">Reset ${esc(rstShort)}</span>` : "");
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
    if (hasCl(bar)) bar.classList.remove("hidden");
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

  function renderHeadLeftHtml(status) {
    const show = Boolean(status.pillHtml && status.pillHtml !== "NEAR LIMIT" && status.pillState !== "fault");
    const span = show ? `<span id="v9LiveQuotaStatus" class="v9-lq-status" data-state="${esc(status.pillState)}"${status.pillAria ? ` aria-label="${esc(status.pillAria)}"` : ""}>${status.pillHtml}</span>`
      : '<span id="v9LiveQuotaStatus" class="v9-lq-status hidden" data-state="nominal"></span>';
    return `${fuelGaugeIcon(status.pillState)}<h2 id="v9LiveQuotaTitle" class="v9-card-title">Live Quota &amp; Burndown</h2>${span}`;
  }

  function syncExistingDom(doc, status, proj5, proj7, opt5, opt7, tokens) {
    const actEl = doc.activeElement, focusPool = actEl?.getAttribute?.("data-v9-pool-filter") || "";
    const focusWin = focusPool ? (actEl?.closest?.("[data-pacer-win]")?.getAttribute?.("data-pacer-win") || "") : "";
    const leftEl = doc.getElementById("v9LiveQuotaHeadLeft");
    if (leftEl) leftEl.innerHTML = renderHeadLeftHtml(status);
    else {
      const stEl = doc.getElementById("v9LiveQuotaStatus"), show = Boolean(status.pillHtml && status.pillHtml !== "NEAR LIMIT" && status.pillState !== "fault");
      if (stEl) {
        stEl.classList?.toggle?.("hidden", !show);
        stEl.setAttribute("data-state", show ? status.pillState : "nominal");
        if (show && status.pillAria) stEl.setAttribute("aria-label", status.pillAria); else stEl.removeAttribute("aria-label");
        stEl.innerHTML = show ? status.pillHtml : "";
      }
    }
    const rightEl = doc.getElementById("v9LiveQuotaHeadRight");
    if (rightEl) rightEl.innerHTML = renderPacerLegendHtml();
    [["5h", proj5, opt5], ["7d", proj7, opt7]].forEach(([wk, pr, opt]) => {
      const cap = wk === "7d" ? "7d" : "5h";
      const hEl = doc.getElementById(`v9PacerHead${cap}`), sEl = doc.getElementById(`v9PacerStatus${cap}`), host = doc.getElementById(`v9PacerHost${cap}`);
      if (hEl) hEl.innerHTML = renderPanelHeadHtml(wk, pr);
      if (sEl) sEl.innerHTML = renderPanelFooterHtml(wk, pr, status, poolFilter);
      host?.closest?.(".v9-pacer-panel")?.classList?.toggle?.("is-dimmed", Boolean(status.isDimmed));
      mountPacerChart(wk, host, opt, tokens);
    });
    return focusPool ? { focusWin, focusPool } : null;
  }

  function render(bundle) {
    bindGlobalListeners();
    const doc = getDoc(), card = doc?.getElementById?.("v9LiveQuotaCard");
    if (!card) return;
    if (!bundle || typeof bundle !== "object") {
      disposeSlotChart("5h"); disposeSlotChart("7d");
      lastBundle = null; lastScopeId = "";
      doc.getElementById?.("v9ScopedPacerBar")?.classList?.add?.("hidden");
      card.innerHTML = '<div class="v9-lq-head" id="v9LiveQuotaHead"><div class="v9-lq-head-left" id="v9LiveQuotaHeadLeft"><h2 id="v9LiveQuotaTitle" class="v9-card-title">Live Quota &amp; Burndown</h2></div></div><div class="v9-warmup-box">Waiting for quota telemetry</div>';
      return;
    }
    const nextScopeId = bundle.project_scope ? String(bundle.project_scope.project_id || bundle.project_scope.slug || "__scoped__").trim() : "";
    if (!nextScopeId || (lastScopeId && nextScopeId !== lastScopeId)) scopedPacerExpanded = false;
    lastScopeId = nextScopeId;
    lastBundle = bundle;
    if (V9.state?.pacerPoolFilter) poolFilter = normalizeSelectedPool(V9.state.pacerPoolFilter);
    syncScopedPacerUi(doc, bundle);
    const BD = V9.Burndown || {}, QC = V9.QuotaCards || {}, metric = V9.state?.metric || "steps";
    let status = QC.computeOverallQuotaStatus ? QC.computeOverallQuotaStatus(bundle) : { gPool: {}, pPool: {}, isDimmed: false, isOff: false, hasG: false, pillHtml: "OK", pillAria: "", pillState: "nominal", cardState: "nominal" };
    if (V9.state?.demoMode) status = Object.assign({}, status, { isStale: false, isOff: false, isDimmed: false, pillHtml: "DEMO", pillAria: "Demo snapshot preview", pillState: "demo", cardState: "nominal" });
    const pacerDoc = resolvePacerDoc(bundle), tokens = BD.readThemeTokens ? BD.readThemeTokens(doc) : null;
    const emptyProj = { curRem: null, resetTime: null, hasActiveReset: false, expPct: null, exhaustInLabel: "", metricLabel: "Steps", metricValueFmt: "0 steps", currentMetricValue: 0, states: {}, pools: { google: {}, partner: {}, api: {} } };
    const proj5 = BD.computeWindowProjection ? BD.computeWindowProjection("5h", pacerDoc, bundle, metric, poolFilter) : emptyProj;
    const proj7 = BD.computeWindowProjection ? BD.computeWindowProjection("7d", pacerDoc, bundle, metric, poolFilter) : emptyProj;
    const host5El = doc.getElementById("v9PacerHost5h"), host7El = doc.getElementById("v9PacerHost7d");
    const opt5 = BD.buildPacerChartOption ? BD.buildPacerChartOption("5h", pacerDoc, bundle, { metric, poolFilter, widthPx: host5El?.clientWidth || 440, themeDoc: doc }) : { series: [] };
    const opt7 = BD.buildPacerChartOption ? BD.buildPacerChartOption("7d", pacerDoc, bundle, { metric, poolFilter, widthPx: host7El?.clientWidth || 440, themeDoc: doc }) : { series: [] };
    card.setAttribute?.("data-state", status.cardState || "nominal");

    if (host5El && host7El && doc.getElementById("v9PacerHead5h") && doc.getElementById("v9PacerHead7d") && (!card.contains || (card.contains(host5El) && card.contains(host7El)))) {
      const refoc = syncExistingDom(doc, status, proj5, proj7, opt5, opt7, tokens);
      bindCardEvents(card);
      if (refoc?.focusPool && card.querySelector) {
        const sel = refoc.focusWin ? `[data-pacer-win="${refoc.focusWin}"] [data-v9-pool-filter="${refoc.focusPool}"]` : `[data-v9-pool-filter="${refoc.focusPool}"]`;
        card.querySelector(sel)?.focus?.();
      }
      return;
    }

    disposeSlotChart("5h"); disposeSlotChart("7d");
    const dimCls = status.isDimmed ? " is-dimmed" : "";
    card.innerHTML = `<div class="v9-lq-head" id="v9LiveQuotaHead"><div class="v9-lq-head-left" id="v9LiveQuotaHeadLeft">${renderHeadLeftHtml(status)}</div><div class="v9-lq-head-right" id="v9LiveQuotaHeadRight">${renderPacerLegendHtml()}</div></div>
      <div class="v9-pacer-grid">
        <section class="v9-pacer-panel${dimCls}" data-pacer-win="5h" aria-labelledby="v9PacerHead5h"><div id="v9PacerHead5h" class="v9-pacer-panel-head">${renderPanelHeadHtml("5h", proj5)}</div><div id="v9PacerHost5h" class="v9-pacer-host"></div><div id="v9PacerStatus5h" class="v9-pacer-footer">${renderPanelFooterHtml("5h", proj5, status, poolFilter)}</div></section>
        <section class="v9-pacer-panel${dimCls}" data-pacer-win="7d" aria-labelledby="v9PacerHead7d"><div id="v9PacerHead7d" class="v9-pacer-panel-head">${renderPanelHeadHtml("7d", proj7)}</div><div id="v9PacerHost7d" class="v9-pacer-host"></div><div id="v9PacerStatus7d" class="v9-pacer-footer">${renderPanelFooterHtml("7d", proj7, status, poolFilter)}</div></section>
      </div>`;
    const m5 = doc.getElementById("v9PacerHost5h"), m7 = doc.getElementById("v9PacerHost7d");
    if (m5 && m7) { mountPacerChart("5h", m5, opt5, tokens); mountPacerChart("7d", m7, opt7, tokens); }
    else if (BD.renderPacerFallbackSvg) {
      const tmp5 = { innerHTML: "" }, tmp7 = { innerHTML: "" };
      BD.renderPacerFallbackSvg(tmp5, "5h", opt5, tokens); BD.renderPacerFallbackSvg(tmp7, "7d", opt7, tokens);
      card.innerHTML = card.innerHTML.replace('<div id="v9PacerHost5h" class="v9-pacer-host"></div>', `<div id="v9PacerHost5h" class="v9-pacer-host">${tmp5.innerHTML}</div>`).replace('<div id="v9PacerHost7d" class="v9-pacer-host"></div>', `<div id="v9PacerHost7d" class="v9-pacer-host">${tmp7.innerHTML}</div>`);
    }
    bindCardEvents(card);
  }

  function dispose() {
    disposeSlotChart("5h"); disposeSlotChart("7d");
    disposeGen += 1; pacerReqId += 1;
    lastBundle = null; pacerPending = null; lastFetchedGenAt = ""; lastFetchedPeriodSig = "";
    poolFilter = "all"; scopedPacerExpanded = false; lastScopeId = "";
    if (V9.state) { V9.state.pacerPoolFilter = "all"; V9.state.pacerData = null; }
    const doc = getDoc(), card = doc?.getElementById?.("v9LiveQuotaCard");
    if (card) card.innerHTML = "";
    doc?.getElementById?.("v9ScopedPacerBar")?.classList?.add?.("hidden");
    V9.BudgetLimits?.closeDialog?.(false);
  }

  V9.LiveQuota = {
    render, dispose, ensurePacerLoaded, resolvePacerDoc, buildPacerPeriodSpec, setAdvisorOpen, setPoolFilter, expandScopedPacer,
    getPoolFilter: () => poolFilter, isPoolActive, selectCellSeries, computeVelocityProjection, formatRunAdvisorModel,
    formatPacerResetText, formatPacerResetClock, renderFooterRowHtml, renderPanelFooterHtml, renderScopedPacerHtml, getLastBundle: () => lastBundle,
  };
})();
