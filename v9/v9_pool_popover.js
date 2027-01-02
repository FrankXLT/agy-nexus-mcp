/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 -- Calm Monochrome Topbar Quota Pill & Pool Status Popover */
((global) => {
  "use strict";
  const root = global && global.window ? global.window : global;
  const V9 = (root.AgyV9 = root.AgyV9 || root.V9 || {});
  if (!root.V9) root.V9 = V9;

  let lastBundle = null, lastBootDoc = null, eventsBound = false, resizeBound = false, hasSynced = false, lastCompact = null, resizeRaf = 0, resizeTimer = 0;
  const isNarrowViewport = () => typeof root !== "undefined" && typeof root.innerWidth === "number" && root.innerWidth > 0 && root.innerWidth <= 430;
  const getEl = (id) => (typeof document !== "undefined" && typeof document.getElementById === "function" ? document.getElementById(id) : null);
  const esc = (s) => (typeof V9.escHtml === "function" ? V9.escHtml(s)
    : String(s ?? "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;").replace(/'/g, "&#39;"));
  const numOrNull = (v) => (v != null && v !== "" && typeof v !== "boolean" && Number.isFinite(Number(v)) ? Number(v) : null);
  const clampPct = (v) => Math.max(0, Math.min(100, Number(v)));
  const fmtPct = (v) => (v != null && Number.isFinite(Number(v)) ? `${Math.round(clampPct(v))}%` : "--");

  function resolveBucketRem(bucket) {
    if (!bucket || typeof bucket !== "object") return null;
    if (typeof V9.QuotaCards?.resolveActualRemainingPct === "function") return V9.QuotaCards.resolveActualRemainingPct(bucket);
    if (bucket.has_active_reset && bucket.reset_time) {
      const rtMs = Date.parse(String(bucket.reset_time));
      if (Number.isFinite(rtMs) && rtMs + 60000 <= Date.now()) return 100;
    }
    const rawRem = numOrNull(bucket.remaining_pct);
    if (rawRem !== null) return clampPct(rawRem);
    const used = numOrNull(bucket.used_pct);
    return used !== null ? clampPct(100 - used) : null;
  }

  function fmtCompactDur(sec) {
    const s = Math.max(1, Math.ceil(Number(sec || 0)));
    if (s >= 86400) { const d = Math.floor(s / 86400), h = Math.floor((s % 86400) / 3600); return h > 0 ? `${d}d ${h}h` : `${d}d`; }
    if (s >= 3600) { const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60); return m > 0 ? `${h}h ${m}m` : `${h}h`; }
    return s >= 60 ? `${Math.ceil(s / 60)}m` : `${s}s`;
  }

  function resolveResetShort(bucket, qsResetTime) {
    if (bucket && typeof bucket === "object") {
      if (!bucket.has_active_reset || !bucket.reset_time) return "";
      if (typeof V9.QuotaCards?.formatCompactReset === "function") {
        const rst = V9.QuotaCards.formatCompactReset(bucket);
        return rst?.short && rst.short !== "100%" && rst.short !== "Active" ? rst.short : "";
      }
      const ms = Date.parse(String(bucket.reset_time));
      return Number.isFinite(ms) && ms > Date.now() ? fmtCompactDur((ms - Date.now()) / 1000) : "";
    }
    if (!qsResetTime) return "";
    const ms = Date.parse(String(qsResetTime));
    return Number.isFinite(ms) && ms > Date.now() ? fmtCompactDur((ms - Date.now()) / 1000) : "";
  }

  function formatCapResetShort(raw) {
    const txt = String(raw || "").trim();
    if (!txt) return "";
    const ms = Date.parse(txt);
    if (!Number.isFinite(ms)) return /^[A-Za-z]{3}\s+\d{1,2}$/.test(txt) ? txt : "";
    try { return new Intl.DateTimeFormat("en-US", { timeZone: "America/Los_Angeles", month: "short", day: "numeric" }).format(new Date(ms)); }
    catch (_err) { return ""; }
  }

  function isAppUnlocked() {
    const s = V9.state;
    return Boolean(s && (s.passphrase || s.sessionUnlocked || s.demoMode || s.bundle || s.bootDoc));
  }

  function tsEpochMs(tsRaw) {
    const n = numOrNull(tsRaw);
    if (n !== null && n > 0) return n > 1e12 ? n : n * 1000;
    const ms = typeof tsRaw === "string" && tsRaw.trim() ? Date.parse(tsRaw.trim()) : NaN;
    return Number.isFinite(ms) && ms > 0 ? ms : null;
  }

  function fmtRelAge(tsRaw) {
    const ms = tsEpochMs(tsRaw);
    if (ms === null) return "";
    const diffSec = Math.max(0, Math.floor((Date.now() - ms) / 1000));
    if (diffSec < 60) return "just now";
    if (diffSec < 3600) return `${Math.round(diffSec / 60)}m ago`;
    return diffSec < 86400 ? `${Math.round(diffSec / 3600)}h ago` : `${Math.round(diffSec / 86400)}d ago`;
  }

  function apiWinRem(w) {
    if (!w || typeof w !== "object") return null;
    const dir = numOrNull(w.headroom_pct) ?? numOrNull(w.remaining_pct), used = numOrNull(w.pct_used) ?? numOrNull(w.used_pct);
    if (dir != null || used != null) return clampPct(dir != null ? dir : 100 - used);
    const lim = numOrNull(w.limit_usd), remUsd = numOrNull(w.headroom_usd) ?? numOrNull(w.remaining_usd), spent = numOrNull(w.spent_usd);
    return lim != null && lim > 0 && (remUsd != null || spent != null) ? clampPct((Math.max(0, remUsd != null ? remUsd : lim - Math.max(0, spent)) / lim) * 100) : null;
  }

  function pickBottleneck(rem5h, rem7d) {
    if (typeof V9.PacerMath?.resolvePoolBottleneck === "function") return V9.PacerMath.resolvePoolBottleneck(rem5h, rem7d);
    const r5 = numOrNull(rem5h) !== null ? clampPct(rem5h) : null, r7 = numOrNull(rem7d) !== null ? clampPct(rem7d) : null;
    if (r5 !== null && r7 !== null) return r7 < r5 - 0.05 ? { pct: r7, win: "7d", is7d: true } : { pct: r5, win: "5h", is7d: false };
    return r7 !== null ? { pct: r7, win: "7d", is7d: true } : (r5 !== null ? { pct: r5, win: "5h", is7d: false } : { pct: null, win: null, is7d: false });
  }
  const fmtBot = (bn, compact) => (bn.pct != null ? `${Math.round(clampPct(bn.pct))}%${bn.is7d ? (compact ? " wk" : " (7d)") : ""}` : "--");

  function resolvePoolSummary(bundle, bootDoc) {
    const bun = bundle && typeof bundle === "object" ? bundle : null, boot = bootDoc && typeof bootDoc === "object" ? bootDoc : null;
    const pools = bun?.quota_and_pools?.pools || null, qs = bun?.quota_summary || boot?.quota_summary || null;
    const gPool = pools?.google || null, pPool = pools?.claude || pools?.partner || null;
    const g5hRem = resolveBucketRem(gPool?.bucket_5h) ?? numOrNull(qs?.google_5h_rem), g7dRem = resolveBucketRem(gPool?.bucket_weekly) ?? numOrNull(qs?.google_7d_rem);
    const p5hRem = resolveBucketRem(pPool?.bucket_5h) ?? numOrNull(qs?.partner_5h_rem), p7dRem = resolveBucketRem(pPool?.bucket_weekly) ?? numOrNull(qs?.partner_7d_rem);
    const gBn = pickBottleneck(g5hRem, g7dRem), pBn = pickBottleneck(p5hRem, p7dRem);
    const gPct = gBn.pct, pPct = pBn.pct, gTxt = fmtBot(gBn, false), pTxt = fmtBot(pBn, false), gShort = fmtBot(gBn, true), pShort = fmtBot(pBn, true);
    const g5Txt = fmtPct(g5hRem ?? gPct), g7Txt = fmtPct(g7dRem), p5Txt = fmtPct(p5hRem ?? pPct), p7Txt = fmtPct(p7dRem);

    const apiBudget = bun?.quota_and_pools?.gemini_api_budget || bun?.gemini_api_budget || bun?.api_budget || boot?.gemini_api_budget || null;
    const apiSt = String(apiBudget?.state || "").trim().toUpperCase();
    const capInfo = typeof V9.PacerMath?.resolveApiCapInfo === "function" ? V9.PacerMath.resolveApiCapInfo(bun || boot, boot) : null;
    const apiCfg = apiBudget && typeof apiBudget === "object"
      ? (apiBudget.configured !== false && apiSt !== "NOT CONFIGURED" && apiSt !== "UNCONFIGURED")
      : Boolean(capInfo?.configured || bun?.api_cap_reached || (qs && (qs.api_configured === true || qs.api_cap_reached || qs.api_rem_pct != null || qs.api_5h_rem != null || qs.api_7d_rem != null)));
    const capLatched = typeof V9.BudgetLimits?.isCapLatched === "function"
      ? V9.BudgetLimits.isCapLatched(apiBudget) : Boolean(apiCfg && (apiBudget?.spend_cap_reached || /cap.?reached/i.test(apiSt)));
    const apiCap = capInfo ? (apiCfg && capInfo.capped) : Boolean(apiCfg && (apiBudget?.spend_cap_latch?.is_capped || apiBudget?.spend_cap_latch?.active || capLatched || qs?.api_cap_reached || bun?.api_cap_reached));
    const apiCapScope = !apiCap ? "" : (capInfo?.shortTag || "Provider Cap");
    const apiCapReason = !apiCap ? "" : (capInfo?.reason || ((numOrNull(apiBudget?.windows?.["5h"]?.spent_usd) ?? 0) <= 0 && (numOrNull(apiBudget?.windows?.["7d"]?.spent_usd) ?? 0) <= 0 && apiBudget?.windows ? "Provider monthly spend cap latched (0% 5h/7d local spend)" : "Provider spend cap latched"));
    let apiRemPct = null;
    if (!apiCap && apiCfg) {
      const wins = apiBudget?.windows ? ["5h", "7d"].map((k) => apiWinRem(apiBudget.windows[k])).filter((v) => v != null) : [];
      const directApi = numOrNull(apiBudget?.headroom_pct) ?? numOrNull(apiBudget?.remaining_pct);
      const qsApi = [qs?.api_rem_pct, qs?.api_5h_rem, qs?.api_7d_rem].map(numOrNull).filter((v) => v != null).map(clampPct);
      apiRemPct = wins.length ? Math.min(...wins) : (directApi != null ? clampPct(directApi) : (qsApi.length ? Math.min(...qsApi) : null));
    }

    const g5hReset = resolveResetShort(gPool?.bucket_5h, qs?.google_5h_reset_time || qs?.google_reset_time);
    const g7dReset = resolveResetShort(gPool?.bucket_weekly, qs?.google_7d_reset_time);
    const p5hReset = resolveResetShort(pPool?.bucket_5h, qs?.partner_5h_reset_time || qs?.partner_reset_time);
    const p7dReset = resolveResetShort(pPool?.bucket_weekly, qs?.partner_7d_reset_time);
    const apiCapReset = formatCapResetShort(capInfo?.resetTime || apiBudget?.spend_cap_latch?.reset_time || apiBudget?.reset_time || qs?.api_cap_reset_time || bun?.api_cap_reset_time || "");

    const cat429 = (Array.isArray(bun?.error_summary?.by_category) ? bun.error_summary.by_category : []).find((c) => c && c.key === "rate_limit_429");
    const errTel = bun?.error_telemetry && typeof bun.error_telemetry === "object" ? bun.error_telemetry : null;
    const cooldownSec = Math.max(numOrNull(gPool?.cooldown_remaining_seconds) || 0, numOrNull(pPool?.cooldown_remaining_seconds) || 0, numOrNull(errTel?.cooldown_remaining_seconds) || 0, numOrNull(qs?.cooldown_remaining_seconds) || 0);
    const isCooldown = cooldownSec > 0 || String(gPool?.status || "").toUpperCase() === "COOLDOWN_429" || String(pPool?.status || "").toUpperCase() === "COOLDOWN_429";
    let last429Ts = null, best429Ms = -1;
    [cat429?.last_seen_ts, errTel?.last_429_ts, errTel?.rate_limit_429?.last_seen_ts, gPool?.last_429_ts, pPool?.last_429_ts, qs?.last_429_ts].forEach((c) => {
      const m = tsEpochMs(c); if (m !== null && m > best429Ms) { best429Ms = m; last429Ts = c; }
    });
    const total429Count = Math.max(0, Number(cat429?.count ?? errTel?.total_429_count ?? errTel?.rate_limit_429?.count ?? qs?.total_429_count ?? ((Number(gPool?.total_429_count || 0)) + (Number(pPool?.total_429_count || 0)))) || 0);

    const ideNums = [gPct, pPct].filter((v) => v != null && Number.isFinite(Number(v)));
    const ideState = (isCooldown || (ideNums.length ? Math.min(...ideNums) : 100) <= 10) ? "warn" : "nominal";
    const fullIdeText = `Gemini ${gTxt} \u00b7 Partner ${pTxt}`, shortIdeText = `Gem ${gShort} \u00b7 Prt ${pShort}`, microIdeText = `G ${gShort} \u00b7 P ${pShort}`;
    const showApiRem = !apiCap && apiRemPct != null && apiRemPct < 100, apiRemTxt = showApiRem ? `API ${Math.round(apiRemPct)}%` : "";
    const fullText = apiCap ? `${fullIdeText} \u00b7 API Cap` : (showApiRem ? `${fullIdeText} \u00b7 ${apiRemTxt}` : fullIdeText);
    const shortText = apiCap ? `${shortIdeText} \u00b7 Cap` : (showApiRem ? `${shortIdeText} \u00b7 ${apiRemTxt}` : shortIdeText);
    return { gPct, pPct, g5hRem, g7dRem, p5hRem, p7dRem, gTxt, pTxt, g5Txt, g7Txt, p5Txt, p7Txt, apiCap, apiCapScope, apiCapReason, apiCfg, apiRemPct, g5hReset, g7dReset, p5hReset, p7dReset, apiCapReset, cooldownSec, isCooldown, last429Ts, total429Count, ideState, fullIdeText, shortIdeText, microIdeText, apiRemTxt, fullText, shortText, text: fullText };
  }

  function renderPopoverHtml(bundle, bootDoc) {
    const s = resolvePoolSummary(bundle, bootDoc);
    const gVal = s.g7dRem != null ? `${s.g5hRem != null ? `${s.g5Txt} 5h` : "-- 5h"} \u00b7 ${s.g7Txt} 7d` : s.g5Txt;
    const pVal = s.p7dRem != null ? `${s.p5hRem != null ? `${s.p5Txt} 5h` : "-- 5h"} \u00b7 ${s.p7Txt} 7d` : s.p5Txt;
    const fmtMeta = (r5, r7, has5, has7) => [r5 ? `5h reset in ${r5}` : "", r7 ? `7d reset in ${r7}` : ""].filter(Boolean).join(" \u00b7 ") || (has5 === null && has7 === null ? "Waiting for telemetry" : (has5 === null && has7 !== null ? "7d window active" : "5h window ready"));
    const gMeta = fmtMeta(s.g5hReset, s.g7dReset, s.g5hRem, s.g7dRem), pMeta = fmtMeta(s.p5hReset, s.p7dReset, s.p5hRem, s.p7dRem);
    const apiValHtml = s.apiCap ? `<span class="v9-pool-cap-wrap"><span class="v9-pool-cap-dot" aria-hidden="true"></span>API Cap</span>`
      : esc(!s.apiCfg ? "Not configured" : (s.apiRemPct != null ? `${Math.round(s.apiRemPct)}% headroom` : "Active"));
    const apiMeta = s.apiCap ? (s.apiCapReset ? `${s.apiCapReason} \u00b7 Resets ${s.apiCapReset}` : s.apiCapReason) : (s.apiCfg ? "Within budget limits" : "No API key configured");
    let rateRowHtml = "";
    if (s.isCooldown || s.last429Ts || s.total429Count > 0) {
      const age = fmtRelAge(s.last429Ts);
      const rateVal = s.cooldownSec > 0 ? `Cooldown ${fmtCompactDur(s.cooldownSec)}` : (s.isCooldown ? "Cooldown active" : (age ? `Last 429: ${age}` : `${s.total429Count} in window`));
      const rateMeta = s.isCooldown ? "IDE rate limit active" : (s.total429Count > 0 ? `${s.total429Count} rate limit${s.total429Count === 1 ? "" : "s"}` : "Recovered");
      rateRowHtml = `<div class="v9-pool-pop-row" data-pool-row="rate"><div class="v9-pool-pop-main"><span class="v9-pool-pop-lbl">Recent IDE Rate Limit</span><span class="v9-pool-pop-val">${esc(rateVal)}</span></div><div class="v9-pool-pop-meta">${esc(rateMeta)}</div></div>`;
    }
    return `<div class="v9-pool-pop-hdr"><span class="v9-pop-label">Pool Status &amp; Resets</span></div><div class="v9-pool-pop-list">`
      + `<div class="v9-pool-pop-row" data-pool-row="google"><div class="v9-pool-pop-main"><span class="v9-pool-pop-lbl">Gemini IDE</span><span class="v9-pool-pop-val">${esc(gVal)}</span></div><div class="v9-pool-pop-meta">${esc(gMeta)}</div></div>`
      + `<div class="v9-pool-pop-row" data-pool-row="partner"><div class="v9-pool-pop-main"><span class="v9-pool-pop-lbl">Partner IDE</span><span class="v9-pool-pop-val">${esc(pVal)}</span></div><div class="v9-pool-pop-meta">${esc(pMeta)}</div></div>`
      + `<div class="v9-pool-pop-row" data-pool-row="api"><div class="v9-pool-pop-main"><span class="v9-pool-pop-lbl">Metered Gemini API</span><span class="v9-pool-pop-val">${apiValHtml}</span></div><div class="v9-pool-pop-meta">${esc(apiMeta)}</div></div>`
      + `${rateRowHtml}</div><div class="v9-pool-pop-foot"><button type="button" id="v9PoolPopJumpBtn" class="v9-pool-pop-jump">View Quota Pacers</button></div>`;
  }

  function ensurePopoverEl() {
    let pop = getEl("v9PoolPopover");
    if (pop || typeof document === "undefined" || typeof document.createElement !== "function") return pop;
    pop = document.createElement("div");
    pop.id = "v9PoolPopover";
    pop.className = "v9-popover v9-pool-popover hidden";
    pop.classList?.add?.("v9-popover", "v9-pool-popover", "hidden");
    pop.setAttribute("role", "dialog");
    pop.setAttribute("aria-label", "Pool Status and Resets");
    const btn = getEl("v9PoolJumpBtn"), parent = btn?.parentNode || getEl("v9TopbarRight") || document.body;
    if (parent) {
      if (btn && typeof parent.insertBefore === "function") parent.insertBefore(pop, btn.nextSibling || null);
      else if (typeof parent.appendChild === "function") parent.appendChild(pop);
    }
    return pop;
  }

  function positionPopover() {
    const pop = getEl("v9PoolPopover");
    if (!pop || pop.classList?.contains?.("hidden")) return;
    const vw = typeof root.innerWidth === "number" && root.innerWidth > 0 ? root.innerWidth : 1024, pad = 8;
    const isFixed = vw <= 580 || (typeof root.getComputedStyle === "function" && root.getComputedStyle(pop)?.position === "fixed");
    if (pop.style) {
      pop.style.removeProperty?.("inset-inline-start"); pop.style.removeProperty?.("inset-inline-end");
      if (isFixed) { pop.style.removeProperty?.("max-inline-size"); return; }
      pop.style.maxInlineSize = `${Math.max(240, Math.min(340, vw - pad * 2))}px`;
    }
    if (isFixed || typeof pop.getBoundingClientRect !== "function" || !pop.style) return;
    const btn = getEl("v9PoolJumpBtn"), br = btn?.getBoundingClientRect?.(), pr = pop.parentElement?.getBoundingClientRect?.();
    if (br && pr && br.width > 0) pop.style.insetInlineStart = `${Math.max(0, Math.round(br.left - pr.left))}px`;
    const r = pop.getBoundingClientRect();
    if (r.right > vw - pad) { pop.style.insetInlineStart = "auto"; pop.style.insetInlineEnd = `${pad}px`; }
    else if (r.left < pad && pr) pop.style.insetInlineStart = `${Math.ceil(pad - pr.left)}px`;
  }

  function closeSiblingPopovers() {
    V9.CatalogBanner?.closePopover?.(false);
    V9._periodPopover?.closePeriodPopover?.(false);
    [["v9NoticePopover", "v9NoticeBtn"], ["v9PeriodPopover", "v9PeriodPickerBtn"], ["v9ProjectPopover", "v9ProjectPickerBtn"]].forEach(([pid, bid]) => {
      getEl(pid)?.classList?.add?.("hidden");
      getEl(bid)?.setAttribute?.("aria-expanded", "false");
    });
  }

  function bindPopoverHandlers(pop) {
    if (!pop || pop.dataset?.v9PopBound === "1" || typeof pop.addEventListener !== "function") return;
    if (pop.dataset) pop.dataset.v9PopBound = "1";
    pop.addEventListener("click", (e) => {
      e?.stopPropagation?.();
      const hit = e?.target?.closest ? e.target.closest("#v9PoolPopJumpBtn") : (e?.target?.id === "v9PoolPopJumpBtn" ? e.target : null);
      if (hit) { closePopover(false); V9.CockpitNav?.jumpToQuotaPacers?.(); }
    });
  }

  function reset() {
    lastBundle = null; lastBootDoc = null; hasSynced = false; lastCompact = null;
    if (resizeTimer) { clearTimeout(resizeTimer); resizeTimer = 0; }
    if (resizeRaf && typeof root.cancelAnimationFrame === "function") { root.cancelAnimationFrame(resizeRaf); resizeRaf = 0; }
    closePopover(false);
    const pop = getEl("v9PoolPopover"), btn = getEl("v9PoolJumpBtn");
    if (pop) { pop.classList?.add?.("hidden"); pop.innerHTML = ""; }
    if (btn) {
      btn.classList?.add?.("hidden"); btn.innerHTML = "Gemini -- &middot; Partner --";
      btn.removeAttribute?.("data-ide-state"); btn.removeAttribute?.("data-api-cap"); btn.removeAttribute?.("data-tone");
      btn.setAttribute?.("aria-expanded", "false"); btn.setAttribute?.("aria-label", "Pool status and resets");
    }
  }

  function openPopover(focusFirst) {
    if (!isAppUnlocked()) { reset(); return; }
    const pop = ensurePopoverEl();
    if (!pop) return;
    bindEvents(); bindPopoverHandlers(pop); closeSiblingPopovers();
    pop.innerHTML = renderPopoverHtml(lastBundle ?? V9.state?.bundle, lastBootDoc ?? V9.state?.bootDoc);
    pop.classList?.remove?.("hidden");
    getEl("v9PoolJumpBtn")?.setAttribute?.("aria-expanded", "true");
    getEl("v9Topbar")?.classList?.add?.("is-popover-open");
    positionPopover();
    if (focusFirst) getEl("v9PoolPopJumpBtn")?.focus?.();
  }

  function closePopover(restoreFocus) {
    const pop = getEl("v9PoolPopover"), btn = getEl("v9PoolJumpBtn"), wasOpen = Boolean(pop && !pop.classList?.contains?.("hidden"));
    if (wasOpen) { pop.classList?.add?.("hidden"); pop.style?.removeProperty?.("inset-inline-start"); pop.style?.removeProperty?.("inset-inline-end"); }
    if (getEl("v9NoticePopover")?.classList?.contains?.("hidden") !== false) getEl("v9Topbar")?.classList?.remove?.("is-popover-open");
    btn?.setAttribute?.("aria-expanded", "false");
    if (wasOpen && restoreFocus && typeof btn?.focus === "function") btn.focus();
  }

  function togglePopover(e) {
    e?.stopPropagation?.();
    if (!isAppUnlocked()) { reset(); return; }
    const pop = ensurePopoverEl();
    if (!pop) return;
    if (pop.classList?.contains?.("hidden")) openPopover(e?.detail === 0);
    else closePopover(false);
  }

  function syncPill(bundle, bootDoc, opts) {
    if (opts?.unlocked === false || (opts?.unlocked === undefined && !isAppUnlocked())) { reset(); return null; }
    lastBundle = bundle !== undefined ? bundle : lastBundle;
    lastBootDoc = bootDoc !== undefined ? bootDoc : lastBootDoc;
    hasSynced = true;
    const compact = isNarrowViewport();
    lastCompact = compact;
    bindResize();
    const summary = resolvePoolSummary(lastBundle, lastBootDoc), btn = getEl("v9PoolJumpBtn");
    if (btn) {
      btn.classList?.remove?.("hidden");
      const capFull = ` \u00b7 <span class="v9-pool-cap-wrap"><span class="v9-pool-cap-dot" aria-hidden="true"></span>API Cap</span>`;
      const capShort = ` \u00b7 <span class="v9-pool-cap-wrap"><span class="v9-pool-cap-dot" aria-hidden="true"></span>Cap</span>`;
      const remSuffix = summary.apiRemTxt ? ` \u00b7 ${esc(summary.apiRemTxt)}` : "";
      btn.innerHTML = compact
        ? `<span class="v9-pool-pill-short">${esc(summary.microIdeText)}</span>`
        : `<span class="v9-pool-pill-full">${esc(summary.fullIdeText)}${summary.apiCap ? capFull : remSuffix}</span>`
          + `<span class="v9-pool-pill-short" aria-hidden="true">${esc(summary.shortIdeText)}${summary.apiCap ? capShort : remSuffix}</span>`;
      const fullLabel = `${summary.fullText}${summary.apiCap && summary.apiCapReason ? ` (${summary.apiCapReason})` : ""} \u2014 Pool status and resets`;
      btn.setAttribute?.("data-ide-state", summary.ideState);
      btn.setAttribute?.("data-api-cap", summary.apiCap ? "true" : "false");
      btn.removeAttribute?.("data-tone");
      btn.setAttribute?.("aria-label", fullLabel);
      btn.setAttribute?.("title", fullLabel);
      btn.setAttribute?.("aria-haspopup", "dialog");
      btn.setAttribute?.("aria-controls", "v9PoolPopover");
      const pop = getEl("v9PoolPopover");
      btn.setAttribute?.("aria-expanded", pop && !pop.classList?.contains?.("hidden") ? "true" : "false");
    }
    const pop = getEl("v9PoolPopover");
    if (pop && !pop.classList?.contains?.("hidden")) { pop.innerHTML = renderPopoverHtml(lastBundle, lastBootDoc); positionPopover(); }
    return summary;
  }

  function onViewportResize() {
    positionPopover();
    const compact = isNarrowViewport();
    if (compact !== lastCompact && hasSynced && isAppUnlocked()) syncPill(lastBundle, lastBootDoc);
  }

  function scheduleResizeSync() {
    if (typeof root.requestAnimationFrame === "function") {
      if (resizeRaf) return;
      resizeRaf = root.requestAnimationFrame(() => { resizeRaf = 0; onViewportResize(); });
      return;
    }
    if (resizeTimer) clearTimeout(resizeTimer);
    resizeTimer = setTimeout(() => { resizeTimer = 0; onViewportResize(); }, 80);
  }

  function bindResize() {
    if (resizeBound || typeof root.addEventListener !== "function") return;
    resizeBound = true;
    root.addEventListener("resize", scheduleResizeSync, { passive: true });
  }

  function bindEvents() {
    const pop = getEl("v9PoolPopover");
    if (pop) bindPopoverHandlers(pop);
    bindResize();
    if (eventsBound) return;
    eventsBound = true;
    if (typeof document !== "undefined" && typeof document.addEventListener === "function") {
      document.addEventListener("click", (e) => {
        const p = getEl("v9PoolPopover"), btn = getEl("v9PoolJumpBtn");
        if (!p || p.classList?.contains?.("hidden")) return;
        const inPop = typeof p.contains === "function" && p.contains(e?.target);
        const inBtn = btn && (e?.target === btn || (typeof btn.contains === "function" && btn.contains(e?.target)));
        if (!inPop && !inBtn) closePopover(false);
      });
      document.addEventListener("keydown", (e) => { if (!document.querySelector?.("dialog[open]") && e?.key === "Escape") closePopover(true); });
    }
  }

  V9.PoolPopover = { resolvePoolSummary, syncPill, renderPopoverHtml, togglePopover, openPopover, closePopover, reset, bindEvents };
})(typeof globalThis !== "undefined" ? globalThis : (typeof window !== "undefined" ? window : {}));
