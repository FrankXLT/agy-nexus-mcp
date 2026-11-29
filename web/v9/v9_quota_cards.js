/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 — Card 3 Pool Split & Card 4 Quota & Resets */
(() => {
  const V9 = (window.AgyV9 = window.AgyV9 || {});
  const CARET_SVG = '<svg width="8" height="5" viewBox="0 0 8 6" aria-hidden="true"><path d="M4 6L0.4 0.5H7.6L4 6Z" fill="currentColor"/></svg>';
  const TETHER_CARET_FILLED_SVG = '<svg width="8" height="6" viewBox="0 0 8 6" aria-hidden="true"><polygon points="1,1 7,1 4,5" fill="currentColor"/></svg>';
  const TETHER_CARET_HOLLOW_SVG = '<svg width="8" height="6" viewBox="0 0 8 6" aria-hidden="true"><polygon points="1,1 7,1 4,5" fill="var(--bg-surface, var(--bg-card))" stroke="currentColor" stroke-width="1.3" stroke-linejoin="round"/></svg>';
  const MODEL_SHORT_MAP = {
    carbon: "Carbon 4", neon: "Neon 4", argon: "Argon 4", hydrogen: "Hydrogen 4",
    flash_3_8: "Flash 3.8", claude_opus_5_5: "Opus 5.5", claude_sonnet_5_5: "Sonnet 5.5", gpt_oss_120b: "GPT-OSS 120B",
  };

  const numOrNull = (v) => {
    if (typeof v === "number") return Number.isFinite(v) ? v : null;
    if (typeof v === "string" && v.trim() !== "") {
      const n = Number(v);
      return Number.isFinite(n) ? n : null;
    }
    return null;
  };
  const clampPct = (v) => Math.max(0, Math.min(100, Number.isFinite(Number(v)) ? Number(v) : 0));
  const clampCaretPct = (v) => Math.max(2, Math.min(98, clampPct(v)));
  const fmtRemText = (remPct) => {
    const r = clampPct(remPct);
    return r > 0 && r < 10 ? r.toFixed(1).replace(/\.0$/, "") : String(Math.round(r));
  };
  function resolveWindowKind(bucket, defaultWinSec, shortPrefix, fullPrefix, winType) {
    const raw = String(winType || (bucket && bucket.window) || shortPrefix || fullPrefix || "").toLowerCase();
    if (raw.includes("wk") || raw.includes("week") || raw.includes("7d")) return "wk";
    if (raw.includes("5h")) return "5h";
    return Number(defaultWinSec) >= 86400 ? "wk" : "5h";
  }
  function resolveRemainingPct(bucket) {
    if (!bucket || typeof bucket !== "object") return 100;
    const rawRem = numOrNull(bucket.remaining_pct);
    if (rawRem !== null) return clampPct(rawRem);
    const used = numOrNull(bucket.used_pct);
    return clampPct(100 - (used !== null ? used : 0));
  }
  function classifyRemainingLevel(remPct, isCooldown) {
    const rem = Number(remPct);
    if (isCooldown || (Number.isFinite(rem) && rem < 10)) return "near";
    if (Number.isFinite(rem) && rem < 25) return "low";
    return "ok";
  }
  const fmtSplitPair = (g, p) => {
    const f = (n) => (Math.abs(n - Math.round(n)) < 0.05 ? String(Math.round(n)) : n.toFixed(1));
    return `${f(g)}/${f(p)}`;
  };
  const isGoogle = (m) => {
    const pk = String(m?.pool_key || "").toLowerCase();
    return pk ? pk === "google" : String(m?.pool || "").toLowerCase().includes("google");
  };

  function shortModelName(mainObj) {
    if (mainObj && typeof mainObj === "object") {
      if (mainObj.short_label) return String(mainObj.short_label);
      if (mainObj.model_key && MODEL_SHORT_MAP[mainObj.model_key]) return MODEL_SHORT_MAP[mainObj.model_key];
      const lbl = String(mainObj.label || "").trim();
      if (/^Gemini\s+4\s+([A-Za-z]+)/i.test(lbl)) return `${lbl.replace(/^Gemini\s+4\s+/i, "")} 4`;
      if (/^Gemini\s+([\d.]+)\s+Flash/i.test(lbl)) return lbl.replace(/^Gemini\s+([\d.]+)\s+Flash.*/i, "Flash $1");
      if (lbl) return lbl;
    }
    return "Carbon 4";
  }

  function formatCompactReset(bucket) {
    if (!bucket || typeof bucket !== "object" || !bucket.has_active_reset || !bucket.reset_time) {
      return { short: resolveRemainingPct(bucket) < 99.95 ? "Active" : "Standby", clock: "" };
    }
    const ms = Date.parse(String(bucket.reset_time));
    if (!Number.isFinite(ms)) return { short: "Active", clock: "" };
    const diff = ms - Date.now();
    if (diff <= 0) return { short: "Due", clock: "" };
    const totMin = Math.max(1, Math.floor(diff / 60000));
    const totHr = Math.floor(totMin / 60);
    const remMin = totMin % 60;
    const days = Math.floor(totHr / 24);
    const remHr = totHr % 24;
    const short = days >= 1 ? `${days}d ${remHr}h` : (totHr >= 1 ? `${totHr}h ${remMin}m` : `${totMin}m`);
    let clock = "";
    try {
      const opts = days >= 1 ? { weekday: "short", hour: "numeric", minute: "2-digit" } : { hour: "numeric", minute: "2-digit" };
      clock = new Intl.DateTimeFormat(undefined, opts).format(new Date(ms));
    } catch (_err) { clock = ""; }
    return { short, clock };
  }

  function computeClockPct(bucket, defaultWinSec) {
    if (!bucket || typeof bucket !== "object" || !bucket.has_active_reset) return 0;
    const winSec = Math.max(1, Number(bucket.window_seconds || defaultWinSec));
    const rtMs = bucket.reset_time ? Date.parse(String(bucket.reset_time)) : NaN;
    if (Number.isFinite(rtMs)) {
      const remSec = Math.max(0, Math.min(winSec, (rtMs - Date.now()) / 1000));
      return clampPct(Number((((winSec - remSec) / winSec) * 100).toFixed(1)));
    }
    return bucket.elapsed_pct != null ? clampPct(bucket.elapsed_pct) : 0;
  }

  function derivePoolSplit(bundle, metric) {
    const qp = bundle.quota_and_pools || {};
    const pools = qp.pools || {};
    const gPool = pools.google || {};
    const pPool = pools.claude || {};
    const models = Array.isArray(bundle.model_usage_vs_target) ? bundle.model_usage_vs_target : [];
    const computed = (V9.SparkBars && V9.SparkBars.computeModelRows && models.length)
      ? V9.SparkBars.computeModelRows(models, metric || "steps", bundle.model_series)
      : null;

    let gPct = 0, pPct = 0, gTgt = 0, pTgt = 0, g24 = null, p24 = null, has24 = false;
    if (computed && computed.length) {
      let gAct = 0, pAct = 0, gL = 0, pL = 0, anyL = false;
      computed.forEach((r) => {
        const g = isGoogle(r.m);
        if (g) { gAct += r.actualPct; gTgt += r.targetPct; } else { pAct += r.actualPct; pTgt += r.targetPct; }
        if (r.last24hPct != null) { anyL = true; if (g) gL += r.last24hPct; else pL += r.last24hPct; }
      });
      const sumAct = gAct + pAct;
      if (sumAct > 0.01) { gPct = Number(((gAct / sumAct) * 100).toFixed(1)); pPct = Number((100 - gPct).toFixed(1)); }
      has24 = models.some((m) => m.has_last_24h !== false);
      if (anyL && (gL + pL) > 0.01) { g24 = Number(((gL / (gL + pL)) * 100).toFixed(1)); p24 = Number((100 - g24).toFixed(1)); }
    } else if (gPool.call_share_pct != null || pPool.call_share_pct != null) {
      const gRaw = Number(gPool.call_share_pct || 0), pRaw = Number(pPool.call_share_pct || 0);
      if ((gRaw + pRaw) > 0.01) { gPct = Number(((gRaw / (gRaw + pRaw)) * 100).toFixed(1)); pPct = Number((100 - gPct).toFixed(1)); }
    }
    const tts = qp.tier_target_split;
    if ((gTgt + pTgt) < 0.5 && tts && Number.isFinite(Number(tts.google_target_pct))) {
      gTgt = clampPct(Number(tts.google_target_pct));
      pTgt = clampPct(Number(tts.partner_target_pct != null ? tts.partner_target_pct : (100 - gTgt)));
    } else if ((gTgt + pTgt) < 0.5) {
      const is5x = String(qp.active_tier_profile || "").toLowerCase() === "ultra-5x";
      gTgt = is5x ? 75 : 90; pTgt = is5x ? 25 : 10;
    } else {
      const sumT = gTgt + pTgt;
      gTgt = Number(((gTgt / sumT) * 100).toFixed(1));
      pTgt = Number((100 - gTgt).toFixed(1));
    }
    return { gPct, pPct, gTgt, pTgt, targetLabel: fmtSplitPair(gTgt, pTgt), g24, p24, has24, isZero: (gPct + pPct) < 0.05 };
  }

  function renderPoolSplitCard(bundle, metric) {
    const qp = bundle.quota_and_pools || {};
    const pools = qp.pools || {};
    const sp = derivePoolSplit(bundle, metric);
    const tier = String(qp.active_tier_profile || "ultra-20x");
    const tierHtml = tier.startsWith("ultra-")
      ? `<span class="v9-tier-pfx">ultra-</span>${V9.escHtml(tier.slice(6))}` : V9.escHtml(tier);
    const tot429 = Number((pools.google && pools.google.total_429_count) || 0) + Number((pools.claude && pools.claude.total_429_count) || 0);
    const mainShort = shortModelName(qp.active_mainchat_model);
    const metricLbl = metric === "cost" ? "$ Cost" : (metric === "tokens" ? "Tokens" : "Steps");
    const sub24hText = sp.g24 != null ? `24h: ${sp.g24.toFixed(1)}% G · ${sp.p24.toFixed(1)}% P` : (sp.has24 ? "24h: 0% activity" : "");
    const tip = `${metricLbl} Pool Split: ${sp.gPct.toFixed(1)}% Gemini / ${sp.pPct.toFixed(1)}% Partner · Target ${sp.targetLabel} (${tier})${sub24hText ? ` · Last ${sub24hText}` : ""}`;

    let fillsHtml = "";
    if (!sp.isZero) {
      if (sp.gPct > 0.01 && sp.pPct > 0.01) {
        fillsHtml = `<span class="v9-split-fill-g" style="flex:${sp.gPct.toFixed(2)} 1 0;min-inline-size:3px"></span><span class="v9-split-fill-p" style="flex:${sp.pPct.toFixed(2)} 1 0;min-inline-size:3px"></span>`;
      } else if (sp.gPct > 0.01) {
        fillsHtml = `<span class="v9-split-fill-g" style="inline-size:${sp.gPct.toFixed(2)}%"></span>`;
      } else {
        fillsHtml = `<span class="v9-split-fill-p" style="inline-size:${sp.pPct.toFixed(2)}%"></span>`;
      }
    }
    const cap24Html = sub24hText
      ? `<div class="v9-split-24h"><span class="v9-24h-word">Last </span>${V9.escHtml(sub24hText)}</div>` : "";
    return `
      <div class="va-kpi-gauge-card" data-state="nominal" title="${V9.escHtml(tip)}">
        <div class="va-kpi-gauge-head">
          <span class="va-kpi-gauge-label">Pool Split</span>
          <span class="va-meta-inline v9-mono-num">Target ${V9.escHtml(sp.targetLabel)}</span>
        </div>
        <div class="v9-split-hero">
          <span class="v9-split-side is-gemini"><strong class="v9-split-pct">${sp.gPct.toFixed(1)}%</strong> <span class="v9-split-lbl">Gemini</span></span>
          <span class="v9-split-side is-partner"><strong class="v9-split-pct">${sp.pPct.toFixed(1)}%</strong> <span class="v9-split-lbl">Partner</span></span>
        </div>
        <div class="v9-split-bar-wrap" role="img" aria-label="${V9.escHtml(tip)}">
          <span class="v9-split-caret" style="inset-inline-start:${sp.gTgt.toFixed(1)}%">${CARET_SVG}</span>
          <div class="v9-split-track">${fillsHtml}</div>
          <span class="v9-split-guide" style="inset-inline-start:${sp.gTgt.toFixed(1)}%"></span>
        </div>
        ${cap24Html}
        <div class="va-kpi-gauge-stats v9-kpi-foot">
          <span>${V9.escHtml(mainShort)} · ${tierHtml} · 429s: ${tot429}</span>
        </div>
      </div>`;
  }

  function renderTetherTrackHtml(winKind, rem, bucket) {
    const hasQuotaVal = Boolean(bucket && (numOrNull(bucket.remaining_pct) !== null || numOrNull(bucket.used_pct) !== null));
    if (!hasQuotaVal) return { html: "", hasDelta: false, prevPct: null };
    const rawPrev = numOrNull(bucket.previous_remaining_pct);
    const prevPct = rawPrev !== null ? clampPct(rawPrev) : null;
    const hasDelta = prevPct !== null && Math.abs(prevPct - rem) >= 0.1;
    const caretSvg = winKind === "wk" ? TETHER_CARET_HOLLOW_SVG : TETHER_CARET_FILLED_SVG;
    const currPos = clampCaretPct(rem);
    let lineHtml = "";
    let prevHtml = "";
    if (hasDelta) {
      const prevPos = clampCaretPct(prevPct);
      const leftPct = Math.min(prevPos, currPos);
      const widthPct = Math.abs(currPos - prevPos);
      lineHtml = `<span class="v9-tether-line" style="inset-inline-start:${leftPct.toFixed(1)}%;width:${widthPct.toFixed(1)}%"></span>`;
      prevHtml = `<span class="v9-tether-caret" data-caret="prev" style="inset-inline-start:${prevPos.toFixed(1)}%">${caretSvg}</span>`;
    }
    const currHtml = `<span class="v9-tether-caret" data-caret="curr" style="inset-inline-start:${currPos.toFixed(1)}%">${caretSvg}</span>`;
    return { html: `${lineHtml}${prevHtml}${currHtml}`, hasDelta, prevPct };
  }

  function renderQuotaWindowRow({ fullPrefix, shortPrefix, fullName, bucket, defaultWinSec, burn, isCooldown, winType }) {
    const rem = resolveRemainingPct(bucket);
    const hasReset = Boolean(bucket && bucket.has_active_reset);
    const standby = !hasReset && rem >= 99.95 && !isCooldown;
    const level = classifyRemainingLevel(rem, isCooldown);
    const rst = formatCompactReset(bucket);
    const winKind = resolveWindowKind(bucket, defaultWinSec, shortPrefix, fullPrefix, winType);
    const tether = renderTetherTrackHtml(winKind, rem, bucket);
    const elapsedPct = numOrNull(bucket && bucket.elapsed_pct);
    const guidePct = elapsedPct !== null ? clampPct(100 - elapsedPct) : null;
    const showGuide = guidePct !== null && (!standby || elapsedPct > 0);
    const guideHtml = showGuide
      ? `<span class="v9-qr-guide" style="inset-inline-start:${guidePct.toFixed(1)}%" aria-hidden="true"></span>` : "";
    const burnTxt = burn && Number(burn.steps || 0) > 0
      ? ` · Burn: ${V9.fmtNum(burn.steps)}s · ${V9.fmtUsd(burn.cost_usd || 0)}` : "";
    const reason = standby
      ? "100% left · Standby"
      : (hasReset
        ? `Resets in ${rst.short}${rst.clock ? ` (${rst.clock})` : ""}`
        : (isCooldown ? "Cooldown active" : "Active window"));
    const tip = `${fullName}: ${rem.toFixed(1)}% remaining (${(100 - rem).toFixed(1)}% used) · ${reason}${burnTxt}`;
    const deltaNote = tether.hasDelta ? ` · ${tether.prevPct.toFixed(1)}% -> ${rem.toFixed(1)}%` : "";
    const wrapTip = showGuide
      ? `Quota guide: ${guidePct.toFixed(1)}% target remaining (${elapsedPct.toFixed(1)}% elapsed)${deltaNote}`
      : `Quota guide: ${rem.toFixed(1)}% remaining${deltaNote}`;
    const prefixHtml = `<span class="v9-qr-prefix-full">${V9.escHtml(fullPrefix)}</span><span class="v9-qr-prefix-short">${V9.escHtml(shortPrefix)}</span>`;
    const lblHtml = standby
      ? `<strong>${prefixHtml}</strong>`
      : `<strong>${prefixHtml}</strong> · ${V9.escHtml(fmtRemText(rem))}% left`;
    const rstHtml = standby
      ? "100% left · Standby"
      : (!hasReset && isCooldown
        ? "Cooldown"
        : (rst.short === "Due"
          ? "Due"
          : (hasReset && rst.short !== "Active" && rst.short !== "Standby"
            ? `<span class="v9-qr-rst-pfx">resets in </span>${V9.escHtml(rst.short)}`
            : "Active")));
    return `
      <div class="v9-qr-row" title="${V9.escHtml(tip)}">
        <div class="v9-qr-lbl-row">
          <span class="v9-qr-lbl">${lblHtml}</span>
          <span class="v9-qr-rst">${rstHtml}</span>
        </div>
        <div class="v9-qr-prog-wrap" data-window="${winKind}" title="${V9.escHtml(wrapTip)}">
          <div class="v9-tether-track" data-window="${winKind}" aria-hidden="true">${tether.html}</div>
          <progress class="v9-qr-prog" data-level="${level}" value="${rem.toFixed(1)}" max="100" aria-label="${V9.escHtml(tip)}"></progress>
          ${guideHtml}
        </div>
      </div>`;
  }

  function renderQuotaResetsCard(bundle) {
    const qp = (bundle && bundle.quota_and_pools) || {};
    const pools = qp.pools || {};
    const gPool = pools.google || {};
    const pPool = pools.claude || {};
    const lq = qp.live_quota || {};
    const stateCode = String(lq.state || (lq.ls_alive ? "LIVE" : "IDE_OFFLINE"));
    const ageFmt = (V9.Analytics && V9.Analytics.formatSnapshotAge) ? V9.Analytics.formatSnapshotAge(lq.snapshot_age_seconds) : "";
    const ageShort = (ageFmt && ageFmt !== "live" && ageFmt !== "offline") ? ageFmt.replace(" ago", "") : "";
    const hasBucket = (b) => Boolean(b && (b.remaining_pct != null || b.used_pct != null));
    const hasG = hasBucket(gPool.bucket_5h) || hasBucket(gPool.bucket_weekly);
    if (!hasG) {
      return `
        <div class="va-kpi-gauge-card" data-state="nominal">
          <div class="va-kpi-gauge-head">
            <span class="va-kpi-gauge-label">Quota &amp; Resets</span>
            <span class="va-pill v9-qr-pill" data-variant="status" data-state="muted" aria-label="IDE OFFLINE"><span class="v9-off-pfx">IDE </span>OFFLINE</span>
          </div>
          <div class="va-kpi-gauge-val v9-quota-main"><span>IDE Offline</span></div>
          <div class="v9-qr-offline-note">Run IDE or quota sync for 5h/Wk reset windows</div>
          <div class="va-kpi-gauge-stats v9-kpi-foot"><span>Partner: 100% left · Standby</span></div>
        </div>`;
    }
    const g5 = gPool.bucket_5h || { remaining_pct: 100, used_pct: 0, has_active_reset: false };
    const gw = gPool.bucket_weekly || { remaining_pct: 100, used_pct: 0, has_active_reset: false };
    const p5 = pPool.bucket_5h || { remaining_pct: 100, used_pct: 0, has_active_reset: false };
    const pw = pPool.bucket_weekly || { remaining_pct: 100, used_pct: 0, has_active_reset: false };
    const p5Rem = resolveRemainingPct(p5);
    const pWkRem = resolveRemainingPct(pw);
    const rows = [
      { fullPrefix: "Google 5h", shortPrefix: "G 5h", fullName: "Google 5h", bucket: g5, defaultWinSec: 18000, burn: gPool.burn_5h, isCooldown: gPool.status === "COOLDOWN_429" },
      { fullPrefix: "Google Wk", shortPrefix: "G Wk", fullName: "Google Weekly", bucket: gw, defaultWinSec: 604800, burn: gPool.burn_7d, isCooldown: false },
      { fullPrefix: "Partner 5h", shortPrefix: "P 5h", fullName: "Partner 5h", bucket: p5, defaultWinSec: 18000, burn: pPool.burn_5h, isCooldown: pPool.status === "COOLDOWN_429" },
      { fullPrefix: "Partner Wk", shortPrefix: "P Wk", fullName: "Partner Weekly", bucket: pw, defaultWinSec: 604800, burn: pPool.burn_7d, isCooldown: false },
    ];

    const levels = rows.map((r) => classifyRemainingLevel(resolveRemainingPct(r.bucket), r.isCooldown));
    const isStale = stateCode === "STALE";
    const isOff = stateCode === "IDE_OFFLINE" || lq.ls_alive === false;
    let pillHtml = "OK", pillAria = "", pillState = "nominal", pillCls = "v9-qr-pill is-ok", cardState = "nominal";
    if (isStale) {
      pillHtml = ageShort ? `STALE · ${V9.escHtml(ageShort)}` : "STALE";
      pillState = "warn"; pillCls = "v9-qr-pill"; cardState = "warn";
    } else if (isOff && !lq.is_fresh) {
      pillAria = ageShort ? `IDE OFFLINE · ${ageShort}` : "IDE OFFLINE";
      pillHtml = ageShort ? `<span class="v9-off-pfx">IDE </span>OFFLINE · ${V9.escHtml(ageShort)}` : `<span class="v9-off-pfx">IDE </span>OFFLINE`;
      pillState = "muted"; pillCls = "v9-qr-pill";
    } else if (levels.includes("near") || gPool.status === "COOLDOWN_429" || pPool.status === "COOLDOWN_429") {
      pillHtml = "NEAR LIMIT"; pillState = "fault"; pillCls = "v9-qr-pill"; cardState = "warn";
    } else if (levels.includes("low")) {
      pillHtml = "LOW LEFT"; pillState = "warn"; pillCls = "v9-qr-pill"; cardState = "warn";
    }
    const partnerStandby = p5Rem >= 99.95 && !p5.has_active_reset && pPool.status !== "COOLDOWN_429"
      && pWkRem >= 99.95 && !pw.has_active_reset;
    const burn7dUsd = V9.fmtUsd(Number(gPool.burn_7d?.cost_usd || 0) + Number(pPool.burn_7d?.cost_usd || 0));
    const pFootText = `7d burn ${burn7dUsd}`;
    const pFootTip = partnerStandby
      ? `7d estimated pool burn ${burn7dUsd} · Partner pool Standby`
      : `7d estimated pool burn ${burn7dUsd}`;
    return `
      <div class="va-kpi-gauge-card" data-state="${cardState}">
        <div class="va-kpi-gauge-head">
          <span class="va-kpi-gauge-label">Quota &amp; Resets</span>
          <span class="va-pill ${pillCls}" data-variant="status" data-state="${pillState}"${pillAria ? ` aria-label="${V9.escHtml(pillAria)}"` : ""}>${pillHtml}</span>
        </div>
        <div class="v9-qr-list${(isStale || (isOff && !lq.is_fresh)) ? " is-dimmed" : ""}">
          ${rows.map((r) => renderQuotaWindowRow(r)).join("")}
        </div>
        <div class="va-kpi-gauge-stats v9-kpi-foot" title="${V9.escHtml(pFootTip)}"><span>${V9.escHtml(pFootText)}</span></div>
      </div>`;
  }

  V9.QuotaCards = { renderPoolSplitCard, renderQuotaResetsCard, renderQuotaWindowRow, derivePoolSplit, resolveRemainingPct, classifyRemainingLevel, formatCompactReset, computeClockPct, numOrNull, clampCaretPct, resolveWindowKind };
})();
