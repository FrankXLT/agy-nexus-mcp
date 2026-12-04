/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 — Live Quota & Burndown Card (Dual 5-Hour & 7-Day Pacer Panels) */
(() => {
  const winRef = typeof window !== "undefined" ? window : globalThis;
  const gRef = typeof globalThis !== "undefined" ? globalThis : winRef;
  const V9 = (winRef.AgyV9 = winRef.AgyV9 || {});
  const isLiveAuth = (s = V9.state) => (typeof V9.isLiveAuthenticated === "function" ? V9.isLiveAuthenticated() : Boolean(s && !s.demoMode && (s.sessionUnlocked || s.passphrase)));
  const MODEL_LABEL_MAP = {
    carbon: "Gemini 4 Carbon", gemini_4_carbon: "Gemini 4 Carbon",
    neon: "Gemini 4 Neon", gemini_4_neon: "Gemini 4 Neon",
    argon: "Gemini 4 Argon", gemini_4_argon: "Gemini 4 Argon",
    hydrogen: "Gemini 4 Hydrogen", gemini_4_hydrogen: "Gemini 4 Hydrogen",
    flash_3_8: "Gemini 3.8 Flash", claude_opus_5_5: "Claude Opus 5.5",
    claude_sonnet_5_5: "Claude Sonnet 5.5", gpt_oss_120b: "GPT-OSS 120B",
  };
  let outsideBound = false, globalBound = false, advisorOpen = false, lastBundle = null;
  let poolFilter = "all", pacerPending = null, lastFetchedGenAt = "", lastFetchedPeriodSig = "", disposeGen = 0, pacerReqId = 0;
  const boundCtrl = typeof WeakSet === "function" ? new WeakSet() : null;
  const chartSlots = {
    "5h": { chart: null, roCleanup: null, pendingCleanup: null, lastNarrow: null },
    "7d": { chart: null, roCleanup: null, pendingCleanup: null, lastNarrow: null },
  };

  const getDoc = () => (typeof document !== "undefined" ? document : (winRef.document || gRef.document || null));
  const esc = (s) => (V9.escHtml ? V9.escHtml(s) : String(s ?? "")
    .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;").replace(/'/g, "&#39;"));
  const clampPct = (v) => (Number.isFinite(Number(v)) ? Math.round(Math.max(0, Math.min(100, Number(v))) * 100) / 100 : 0);
  const fmtBudgetUsd = (v) => {
    const n = Number(v || 0);
    if (!Number.isFinite(n)) return "$0";
    const cents = Math.round(n * 100);
    if (cents === 0) return "$0";
    const sign = cents < 0 ? "-" : "", abs = Math.abs(cents) / 100;
    return Math.abs(cents) % 100 === 0 ? `${sign}$${Math.round(abs)}` : `${sign}$${abs.toFixed(2)}`;
  };
  const fmtRem = (r) => (r > 0 && r < 10 ? clampPct(r).toFixed(1).replace(/\.0$/, "") : String(Math.round(clampPct(r))));

  function formatRunAdvisorModel(rawModel) {
    const s = String(rawModel || "").trim();
    if (!s) return "Gemini 4 Carbon";
    return MODEL_LABEL_MAP[s.toLowerCase()] || s.replace(/(\d)_(\d)/g, "$1.$2");
  }

  function selectCellSeries(windows, poolKey, winKey) {
    const list = (windows && Array.isArray(windows[winKey]) ? windows[winKey] : []).filter((sr) => sr && sr.pool === poolKey);
    const canonId = `${poolKey}_${winKey}`, seen = new Set();
    return list.filter((sr) => { if (seen.has(sr.id)) return false; seen.add(sr.id); return true; })
      .sort((a, b) => (a.id === canonId ? -1 : (b.id === canonId ? 1 : 0)));
  }

  function computeVelocityProjection(sr, bucket, defWinSec) {
    const nowEl = clampPct(sr?.elapsed_pct ?? bucket?.elapsed_pct ?? 0);
    const nowRem = clampPct(sr?.remaining_pct ?? bucket?.remaining_pct ?? 100);
    const pts = Array.isArray(sr?.points) && sr.points.length ? sr.points.slice() : [{ elapsed_pct: nowEl, remaining_pct: nowRem }];
    return { pts, nowEl, nowRem, status: nowEl >= 99.9 ? "reset" : "projecting", tailEndEl: 100, tailEndRem: nowRem, etaSec: null };
  }

  function fuelGaugeIcon(state) {
    if (state !== "warn") return "";
    return `<svg class="v9-lq-gauge" width="14" height="14" viewBox="0 0 16 16" role="img" aria-label="Quota running low" fill="none" stroke="var(--v9-quota-low)" stroke-width="1.6" stroke-linecap="round"><path d="M2 12a6 6 0 1 1 12 0"/><path d="M8 12l3-4"/></svg>`;
  }

  function renderAdvisorHeaderHtml(bundle) {
    const ra = bundle?.run_advisor;
    if (!ra?.recommended_setup) return "";
    const rec = ra.recommended_setup, pool = String(rec.pool || "").trim(), model = formatRunAdvisorModel(rec.model || "");
    const launchCard = String(ra.launch_card || rec.why || "").trim();
    const pillLabel = pool ? `Use in IDE: ${model} · ${pool}` : `Use in IDE: ${model}`;
    const modeHtml = rec.ide_mode ? `<div class="v9-pop-label">${esc(rec.ide_mode)}</div>` : "";
    const whyHtml = rec.why ? `<div class="v9-advisor-why">${esc(rec.why)}</div>` : "";
    return `<div class="v9-advisor-wrap" id="v9RunAdvisorWrap">
      <button type="button" id="v9RunAdvisorBtn" class="v9-advisor-pill v9-advisor-text" aria-haspopup="dialog" aria-expanded="${advisorOpen ? "true" : "false"}" aria-controls="v9RunAdvisorPopover" title="${esc(launchCard)}">${esc(pillLabel)}</button>
      <div id="v9RunAdvisorPopover" class="v9-popover v9-advisor-popover${advisorOpen ? "" : " hidden"}" role="dialog" aria-label="Run Advisor Launch Card" tabindex="-1">
        <div class="v9-advisor-pop-hdr"><span class="v9-pop-label">Run Advisor</span><button type="button" id="v9RunAdvisorCloseBtn" class="v9-ghost-btn v9-ghost-btn-sm" aria-label="Close Run Advisor">Close</button></div>
        ${modeHtml}${whyHtml}<pre class="v9-advisor-launch">${esc(launchCard)}</pre>
        <div class="v9-advisor-pop-ftr"><button type="button" id="v9RunAdvisorCopyBtn" class="v9-nav-btn">Copy Launch Card</button></div>
      </div></div>`;
  }

  function setAdvisorOpen(open, restoreFocus) {
    advisorOpen = Boolean(open);
    const doc = getDoc(), btn = doc?.getElementById?.("v9RunAdvisorBtn"), pop = doc?.getElementById?.("v9RunAdvisorPopover");
    if (pop) pop.classList?.toggle?.("hidden", !advisorOpen);
    btn?.setAttribute?.("aria-expanded", String(advisorOpen));
    if (advisorOpen) pop?.focus?.();
    else if (restoreFocus) btn?.focus?.();
  }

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

  function renderToolbarHtml(metric) {
    const metricLabel = metric === "cost" ? "$ Cost" : (metric === "tokens" ? "Tokens" : "Steps");
    return `<div class="v9-pacer-legend" aria-label="Pacer curve key">
        <span class="v9-pacer-leg-item"><span class="v9-line-key is-solid" aria-hidden="true"></span><span>Actual</span></span>
        <span class="v9-pacer-leg-item"><span class="v9-line-key is-dotted" aria-hidden="true"></span><span>Active Avg</span></span>
        <span class="v9-pacer-leg-item"><span class="v9-line-key is-dashed" aria-hidden="true"></span><span>Expected</span></span>
      </div>
      <span id="v9PacerMetricPill" class="v9-pacer-metric-pill" title="Synced with top metric toggle">${esc(metricLabel)}</span>`;
  }

  function renderPanelHeadHtml(winKey, proj) {
    const title = winKey === "7d" ? "7-Day Pacer" : "5-Hour Pacer";
    const chipPrefix = winKey === "7d" ? "Exp @ +7d" : "Exp @ +5h";
    const tone = proj.exhaustInLabel || (proj.expPct !== null && proj.expPct < 10) ? "fault"
      : (proj.expPct !== null && proj.expPct < 25 ? "warn" : "nominal");
    const allIdle = ["google", "partner", "api"].every((k) => {
      const st = proj.states[k];
      return st === "STANDBY" || st === "UNCONFIGURED" || st === "EMPTY" || (k === "api" && (proj.pools.api?.curRem ?? 100) >= 99.95);
    });
    const isStandby = !proj.exhaustInLabel && proj.expPct !== null && proj.expPct >= 99.95 && proj.currentMetricValue === 0 && allIdle;
    const valPart = proj.exhaustInLabel ? proj.exhaustInLabel
      : (proj.expPct !== null ? `${Math.round(proj.expPct)}%` : (proj.states.hasActiveData ? "--" : "Empty"));
    const chipTxt = isStandby ? `${chipPrefix}: 100% · Standby` : `${chipPrefix}: ${valPart} · ${proj.metricValueFmt}`;
    return `<h3 class="v9-pacer-title">${esc(title)}</h3>
      <span class="v9-pacer-exp-chip" data-tone="${tone}" title="${esc(`${title} projection synced to ${proj.metricLabel}`)}">${esc(chipTxt)}</span>`;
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

  function renderFooterRowHtml(pk, dotCls, label, pct, valTxt, isAll, isOn) {
    const active = !isAll && isOn, muted = !isAll && !isOn;
    const cls = `v9-pacer-bar-row${active ? " is-active" : ""}${muted ? " is-muted" : ""}`;
    const tip = active ? `Show all pools (currently soloing ${label})` : `Solo ${label} across both Pacers`;
    return `<div class="${cls}" role="button" tabindex="0" data-v9-pool-filter="${pk}" aria-pressed="${active ? "true" : "false"}" title="${esc(tip)}"><span class="v9-pacer-bar-lbl"><span class="v9-pool-dot ${dotCls}" aria-hidden="true"></span>${esc(label)}</span><span class="v9-pacer-bar-val">${esc(valTxt)}</span></div>`;
  }

  function renderPanelFooterHtml(winKey, proj, status, filter) {
    const BD = V9.Burndown;
    const f = BD?.normalizePoolFilter ? BD.normalizePoolFilter(filter) : { google: true, partner: true, api: true };
    const isAll = Boolean(f.google && f.partner && f.api), bars = [];
    [["google", "is-gemini", proj?.pools?.google], ["partner", "is-partner", proj?.pools?.partner]].forEach(([pk, dotCls, mod]) => {
      if (!mod || mod.curRem == null) return;
      const shortReset = formatPacerResetText(mod);
      const valTxt = shortReset ? `${fmtRem(mod.curRem)}% · ${shortReset}` : `${fmtRem(mod.curRem)}%`;
      bars.push(renderFooterRowHtml(pk, dotCls, mod.label, mod.curRem, valTxt, isAll, Boolean(f[pk])));
    });
    const apiMod = proj?.pools?.api;
    if (apiMod?.state === "ACTIVE") {
      const apiReset = formatPacerResetText(apiMod);
      const valTxt = `${fmtBudgetUsd(apiMod.headroomUsd)} of ${fmtBudgetUsd(apiMod.limitUsd)}${apiReset ? ` · ${apiReset}` : ""}`;
      bars.push(renderFooterRowHtml("api", "is-api", "Gemini API", apiMod.curRem, valTxt, isAll, Boolean(f.api)));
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
    if (typeof slot.roCleanup === "function") slot.roCleanup();
    if (typeof slot.pendingCleanup === "function") slot.pendingCleanup();
    slot.roCleanup = slot.pendingCleanup = null;
  }

  function disposeSlotChart(winKey) {
    clearSlotWatchers(winKey);
    const slot = chartSlots[winKey];
    if (slot.chart && (!slot.chart.isDisposed || !slot.chart.isDisposed())) slot.chart.dispose?.();
    slot.chart = slot.lastNarrow = null;
  }

  function bindSlotRo(host, handler) {
    const RO = winRef.ResizeObserver || gRef.ResizeObserver;
    const ro = typeof RO === "function" ? new RO(handler) : null;
    if (ro) ro.observe(host);
    winRef.addEventListener?.("resize", handler);
    return () => { ro?.disconnect(); winRef.removeEventListener?.("resize", handler); };
  }

  function isExplicitZero(host) {
    if (!host) return true;
    const hw = typeof host.clientWidth === "number", hh = typeof host.clientHeight === "number";
    return (hw || hh) ? ((hw && host.clientWidth <= 0) || (hh && host.clientHeight <= 0)) : false;
  }

  function attachSlotResize(winKey, host, chart) {
    clearSlotWatchers(winKey);
    const slot = chartSlots[winKey];
    const defaults = winRef.QuietEChartsDefaults || gRef.QuietEChartsDefaults;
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
    if (!ec || typeof ec.init !== "function") {
      disposeSlotChart(winKey);
      V9.Burndown?.renderPacerFallbackSvg?.(host, winKey, opt, tokens);
      return;
    }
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
    if (tf) pairs.push(["timeframe", tf]);
    if (hm) pairs.push(["horizon_mode", hm]);
    if (offRaw !== "" && Number.isFinite(Number(offRaw))) pairs.push(["offset", String(Math.trunc(Number(offRaw)))]);
    if (anc) pairs.push(["anchor_date", anc]);
    const qs = pairs.map(([k, v]) => `${k}=${encodeURIComponent(v)}`).join("&");
    return { url: qs ? `/web/api/quota/pacer?${qs}` : "/web/api/quota/pacer", periodSig: qs };
  }

  function ensurePacerLoaded(force, expectedGenAt, expectedPeriodSig, bundleArg) {
    if (!isLiveAuth() || V9.state?.demoMode || typeof V9.apiFetch !== "function") return null;
    const spec = buildPacerPeriodSpec(bundleArg || lastBundle);
    const periodSig = expectedPeriodSig != null ? String(expectedPeriodSig) : spec.periodSig;
    const sumGen = String(expectedGenAt || "");
    if (pacerPending && !force && periodSig === lastFetchedPeriodSig) return pacerPending;
    const activeDisposeGen = disposeGen, myReqId = ++pacerReqId;
    lastFetchedGenAt = sumGen || "__pending__";
    lastFetchedPeriodSig = periodSig;
    const req = V9.apiFetch(spec.url).then((res) => {
      if (activeDisposeGen !== disposeGen || myReqId !== pacerReqId || !isLiveAuth() || V9.state?.demoMode) return null;
      if (res && res.ok !== false && (res.buckets || res.windows)) {
        V9.state.pacerData = res;
        lastFetchedGenAt = sumGen || String(res.generated_at || "");
        lastFetchedPeriodSig = periodSig;
        if (lastBundle) render(lastBundle);
      } else if (myReqId === pacerReqId) { lastFetchedGenAt = ""; lastFetchedPeriodSig = ""; }
      return res;
    }).catch(() => {
      if (activeDisposeGen === disposeGen && myReqId === pacerReqId) { lastFetchedGenAt = ""; lastFetchedPeriodSig = ""; }
      return null;
    }).finally(() => { if (myReqId === pacerReqId) pacerPending = null; });
    pacerPending = req;
    return req;
  }

  function resolvePacerDoc(bundle) {
    if (V9.state?.demoMode) {
      const demoDoc = V9.DemoQuota?.buildDemoPacerPayload?.(bundle) || null;
      if (demoDoc && V9.state) V9.state.pacerData = demoDoc;
      return demoDoc;
    }
    const pd = V9.state?.pacerData;
    const sumGenAt = String(bundle?.quota_and_pools?.pacer_summary?.generated_at || "");
    const { periodSig } = buildPacerPeriodSpec(bundle);
    const needFetch = !pd || periodSig !== lastFetchedPeriodSig
      || (sumGenAt && sumGenAt !== lastFetchedGenAt && sumGenAt !== String(pd.generated_at || ""));
    if (needFetch) ensurePacerLoaded(false, sumGenAt, periodSig, bundle);
    return pd && typeof pd === "object" && (pd.buckets || pd.windows) ? pd : null;
  }

  function bindGlobalListeners() {
    if (globalBound) return;
    globalBound = true;
    const rerender = () => { if (lastBundle) render(lastBundle); };
    winRef.addEventListener?.("v9-theme-changed", rerender);
    winRef.addEventListener?.("v9-palette-changed", rerender);
    winRef.addEventListener?.("v9-pacer-updated", rerender);
    winRef.addEventListener?.("v9-pacer-pools-changed", (ev) => {
      const pp = ev?.detail?.pacerPools || V9.state?.pacerPools;
      if (pp && typeof pp === "object") {
        poolFilter = pp.google && pp.partner && pp.api ? "all" : normalizeSelectedPool(pp);
        if (V9.state) V9.state.pacerPoolFilter = poolFilter;
      }
      rerender();
    });
    winRef.addEventListener?.("v9-budget-changed", () => {
      if (V9.state) V9.state.pacerData = null;
      lastFetchedPeriodSig = "";
      winRef.V9AuthBoot?.clearWarmStats?.(); V9.AuthBoot?.clearWarmStats?.();
      if (isLiveAuth() && !V9.state?.demoMode) ensurePacerLoaded(true, lastFetchedGenAt === "__pending__" ? "" : lastFetchedGenAt, buildPacerPeriodSpec(lastBundle).periodSig, lastBundle);
      rerender();
    });
  }

  function bindCardEvents(card, bundle) {
    const doc = getDoc();
    if (!doc) return;
    const bindOnce = (el, fn) => {
      if (!el || typeof el.addEventListener !== "function" || boundCtrl?.has(el)) return;
      boundCtrl?.add(el);
      el.addEventListener("click", fn);
    };
    const bindPoolCtrl = (el) => {
      if (!el || typeof el.addEventListener !== "function" || boundCtrl?.has(el)) return;
      boundCtrl?.add(el);
      const activate = () => setPoolFilter(el.getAttribute?.("data-v9-pool-filter") || "all", true);
      el.addEventListener("click", activate);
      el.addEventListener("keydown", (e) => {
        if (e.key === "Enter") { e.preventDefault?.(); activate(); }
        else if (e.key === " ") { e.preventDefault?.(); }
      });
      el.addEventListener("keyup", (e) => {
        if (e.key === " ") { e.preventDefault?.(); activate(); }
      });
    };
    bindOnce(doc.getElementById("v9RunAdvisorBtn"), (e) => { e.stopPropagation?.(); setAdvisorOpen(!advisorOpen, false); });
    bindOnce(doc.getElementById("v9RunAdvisorCloseBtn"), () => setAdvisorOpen(false, true));
    bindOnce(doc.getElementById("v9RunAdvisorCopyBtn"), () => {
      const txt = lastBundle?.run_advisor?.launch_card || "";
      if (txt && V9.copyText) V9.copyText(txt, "Launch card copied");
    });
    if (card?.querySelectorAll) Array.from(card.querySelectorAll("[data-v9-pool-filter]")).forEach(bindPoolCtrl);
    if (!outsideBound && typeof doc.addEventListener === "function") {
      outsideBound = true;
      doc.addEventListener("click", (e) => {
        const wrap = doc.getElementById("v9RunAdvisorWrap");
        if (advisorOpen && wrap && typeof wrap.contains === "function" && !wrap.contains(e.target)) setAdvisorOpen(false, false);
      });
      doc.addEventListener("keydown", (e) => {
        if (e.key === "Escape" && advisorOpen && !doc.querySelector?.("dialog[open]")) setAdvisorOpen(false, true);
      });
    }
  }

  function renderHeadLeftHtml(status) {
    const showStatus = Boolean(status.pillHtml && status.pillHtml !== "NEAR LIMIT" && status.pillState !== "fault");
    const statusSpan = showStatus
      ? `<span id="v9LiveQuotaStatus" class="v9-lq-status" data-state="${esc(status.pillState)}"${status.pillAria ? ` aria-label="${esc(status.pillAria)}"` : ""}>${status.pillHtml}</span>`
      : `<span id="v9LiveQuotaStatus" class="v9-lq-status hidden" data-state="nominal"></span>`;
    return `${fuelGaugeIcon(status.pillState)}<h2 id="v9LiveQuotaTitle" class="v9-card-title">Live Quota &amp; Burndown</h2>${statusSpan}`;
  }

  function syncExistingDom(doc, bundle, status, metric, proj5, proj7, opt5, opt7, tokens) {
    const actEl = doc.activeElement;
    const focusPool = actEl?.getAttribute?.("data-v9-pool-filter") || "";
    const focusWin = focusPool ? (actEl?.closest?.("[data-pacer-win]")?.getAttribute?.("data-pacer-win") || "") : "";
    const leftEl = doc.getElementById("v9LiveQuotaHeadLeft");
    if (leftEl) leftEl.innerHTML = renderHeadLeftHtml(status);
    else {
      const stEl = doc.getElementById("v9LiveQuotaStatus");
      const showStatus = Boolean(status.pillHtml && status.pillHtml !== "NEAR LIMIT" && status.pillState !== "fault");
      if (stEl) {
        stEl.classList?.toggle?.("hidden", !showStatus);
        stEl.setAttribute("data-state", showStatus ? status.pillState : "nominal");
        if (showStatus && status.pillAria) stEl.setAttribute("aria-label", status.pillAria);
        else stEl.removeAttribute("aria-label");
        stEl.innerHTML = showStatus ? status.pillHtml : "";
      }
    }
    const rightEl = doc.getElementById("v9LiveQuotaHeadRight");
    if (rightEl && !advisorOpen) rightEl.innerHTML = renderAdvisorHeaderHtml(bundle);
    const mPill = doc.getElementById("v9PacerMetricPill");
    if (mPill) mPill.textContent = proj5.metricLabel;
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
      lastBundle = null; advisorOpen = false;
      card.innerHTML = `<div class="v9-lq-head"><h2 id="v9LiveQuotaTitle" class="v9-card-title">Live Quota &amp; Burndown</h2></div><div class="v9-warmup-box">Waiting for quota telemetry</div>`;
      return;
    }
    lastBundle = bundle;
    if (V9.state?.pacerPoolFilter) poolFilter = normalizeSelectedPool(V9.state.pacerPoolFilter);
    const BD = V9.Burndown || {}, QC = V9.QuotaCards || {};
    const metric = V9.state?.metric || "steps";
    let status = QC.computeOverallQuotaStatus ? QC.computeOverallQuotaStatus(bundle)
      : { gPool: {}, pPool: {}, isDimmed: false, isOff: false, hasG: false, pillHtml: "OK", pillAria: "", pillState: "nominal", cardState: "nominal" };
    if (V9.state?.demoMode) {
      status = Object.assign({}, status, { isStale: false, isOff: false, isDimmed: false, pillHtml: "DEMO", pillAria: "Demo snapshot preview", pillState: "demo", cardState: "nominal" });
    }
    const pacerDoc = resolvePacerDoc(bundle);
    const tokens = BD.readThemeTokens ? BD.readThemeTokens(doc) : null;
    const proj5 = BD.computeWindowProjection ? BD.computeWindowProjection("5h", pacerDoc, bundle, metric, poolFilter) : { expPct: null, exhaustInLabel: "", metricLabel: "Steps", metricValueFmt: "0 steps", states: {}, pools: { google: {}, partner: {}, api: {} } };
    const proj7 = BD.computeWindowProjection ? BD.computeWindowProjection("7d", pacerDoc, bundle, metric, poolFilter) : { expPct: null, exhaustInLabel: "", metricLabel: "Steps", metricValueFmt: "0 steps", states: {}, pools: { google: {}, partner: {}, api: {} } };
    const host5El = doc.getElementById("v9PacerHost5h"), host7El = doc.getElementById("v9PacerHost7d");
    const opt5 = BD.buildPacerChartOption ? BD.buildPacerChartOption("5h", pacerDoc, bundle, { metric, poolFilter, widthPx: host5El?.clientWidth || 440, themeDoc: doc }) : { series: [] };
    const opt7 = BD.buildPacerChartOption ? BD.buildPacerChartOption("7d", pacerDoc, bundle, { metric, poolFilter, widthPx: host7El?.clientWidth || 440, themeDoc: doc }) : { series: [] };
    card.setAttribute?.("data-state", status.cardState || "nominal");

    const canPatch = Boolean(host5El && host7El && doc.getElementById("v9PacerHead5h") && doc.getElementById("v9PacerHead7d") && (!card.contains || (card.contains(host5El) && card.contains(host7El))));
    if (canPatch) {
      const refoc = syncExistingDom(doc, bundle, status, metric, proj5, proj7, opt5, opt7, tokens);
      bindCardEvents(card, bundle);
      if (refoc?.focusPool && card.querySelector) {
        const sel = refoc.focusWin ? `[data-pacer-win="${refoc.focusWin}"] [data-v9-pool-filter="${refoc.focusPool}"]` : `[data-v9-pool-filter="${refoc.focusPool}"]`;
        card.querySelector(sel)?.focus?.();
      }
      return;
    }

    disposeSlotChart("5h"); disposeSlotChart("7d");
    const dimCls = status.isDimmed ? " is-dimmed" : "";
    card.innerHTML = `<div class="v9-lq-head" id="v9LiveQuotaHead">
        <div class="v9-lq-head-left" id="v9LiveQuotaHeadLeft">${renderHeadLeftHtml(status)}</div>
        <div class="v9-lq-head-right" id="v9LiveQuotaHeadRight">${renderAdvisorHeaderHtml(bundle)}</div>
      </div>
      <div class="v9-pacer-toolbar" id="v9PacerToolbar">${renderToolbarHtml(metric)}</div>
      <div class="v9-pacer-grid">
        <section class="v9-pacer-panel${dimCls}" data-pacer-win="5h" aria-labelledby="v9PacerHead5h">
          <div id="v9PacerHead5h" class="v9-pacer-panel-head">${renderPanelHeadHtml("5h", proj5)}</div>
          <div id="v9PacerHost5h" class="v9-pacer-host"></div>
          <div id="v9PacerStatus5h" class="v9-pacer-footer">${renderPanelFooterHtml("5h", proj5, status, poolFilter)}</div>
        </section>
        <section class="v9-pacer-panel${dimCls}" data-pacer-win="7d" aria-labelledby="v9PacerHead7d">
          <div id="v9PacerHead7d" class="v9-pacer-panel-head">${renderPanelHeadHtml("7d", proj7)}</div>
          <div id="v9PacerHost7d" class="v9-pacer-host"></div>
          <div id="v9PacerStatus7d" class="v9-pacer-footer">${renderPanelFooterHtml("7d", proj7, status, poolFilter)}</div>
        </section>
      </div>`;
    const m5 = doc.getElementById("v9PacerHost5h"), m7 = doc.getElementById("v9PacerHost7d");
    if (m5 && m7) {
      mountPacerChart("5h", m5, opt5, tokens);
      mountPacerChart("7d", m7, opt7, tokens);
    } else if (BD.renderPacerFallbackSvg) {
      const tmp5 = { innerHTML: "" }, tmp7 = { innerHTML: "" };
      BD.renderPacerFallbackSvg(tmp5, "5h", opt5, tokens);
      BD.renderPacerFallbackSvg(tmp7, "7d", opt7, tokens);
      card.innerHTML = card.innerHTML
        .replace('<div id="v9PacerHost5h" class="v9-pacer-host"></div>', `<div id="v9PacerHost5h" class="v9-pacer-host">${tmp5.innerHTML}</div>`)
        .replace('<div id="v9PacerHost7d" class="v9-pacer-host"></div>', `<div id="v9PacerHost7d" class="v9-pacer-host">${tmp7.innerHTML}</div>`);
    }
    bindCardEvents(card, bundle);
  }

  function dispose() {
    disposeSlotChart("5h"); disposeSlotChart("7d");
    disposeGen += 1; pacerReqId += 1;
    lastBundle = null; advisorOpen = false; pacerPending = null; lastFetchedGenAt = ""; lastFetchedPeriodSig = "";
    poolFilter = "all";
    if (V9.state) { V9.state.pacerPoolFilter = "all"; V9.state.pacerData = null; }
    const card = getDoc()?.getElementById?.("v9LiveQuotaCard");
    if (card) card.innerHTML = "";
    V9.BudgetLimits?.closeDialog?.(false);
  }

  V9.LiveQuota = {
    render, dispose, ensurePacerLoaded, resolvePacerDoc, buildPacerPeriodSpec, setAdvisorOpen, setPoolFilter,
    getPoolFilter: () => poolFilter, isPoolActive, selectCellSeries, computeVelocityProjection, formatRunAdvisorModel,
    formatPacerResetText, renderFooterRowHtml, renderPanelFooterHtml, getLastBundle: () => lastBundle,
  };
})();
