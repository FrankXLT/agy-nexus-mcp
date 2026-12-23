/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 — Model Workload Quota Caret Overlay & /web/api/quota/bins Cache */
(() => {
  const winRef = typeof window !== "undefined" ? window : globalThis;
  const V9 = (winRef.AgyV9 = winRef.AgyV9 || {});
  const CARET_PATH = "path://M0 0 L7 0 L3.5 6 Z";
  const PARTNER_RE = /claude|partner|sonnet|opus|gpt|anthropic|openai/i;
  const GOOGLE_RE = /google|gemini|carbon|neon|hydrogen|argon|flash/i;

  let testBins = null, pendingReq = null, cacheEpoch = 0, reqSeq = 0, toggleCb = null;
  const pendingCbs = new Set();
  const boundButtons = typeof WeakSet === "function" ? new WeakSet() : null;
  const normMode = (m) => (m === "lowest" || m === "off" ? m : "avg");
  const round2 = (v) => Math.round(Number(v) * 100) / 100;
  const getDoc = () => (typeof document !== "undefined" ? document : (winRef.document || null));
  const isLiveAuth = (st = V9.state) => V9.isLiveAuthenticated?.() ?? Boolean(st && !st.demoMode && (st.sessionUnlocked || st.passphrase));
  const sfs = (px) => (V9.UiShared?.scaleFontPx ? V9.UiShared.scaleFontPx(px, 11) : Math.max(11, Math.round(px)));

  function isDarkTheme() {
    const root = getDoc()?.documentElement;
    const dt = root?.dataset?.theme || root?.getAttribute?.("data-theme") || V9.state?.theme || "";
    return String(dt).startsWith("dark");
  }

  function readCssProp(name) {
    const root = getDoc()?.documentElement;
    try {
      if (typeof getComputedStyle === "function" && root) {
        const val = getComputedStyle(root).getPropertyValue(name).trim();
        if (val) return val;
      }
    } catch (_e) {}
    return typeof V9.cssVar === "function" ? String(V9.cssVar(name, "") || "").trim() : "";
  }

  function readCardBg(themeTokens) {
    const t = themeTokens || {};
    const cssBg = readCssProp("--bg-surface") || readCssProp("--v9-surface");
    if (cssBg) return cssBg;
    const dark = isDarkTheme();
    const tok = String(t.surface || t.cardBg || t.barSeam || "").trim();
    if (tok && !(dark && /^#fff(?:fff)?$/i.test(tok))) return tok;
    return dark ? "#0f172a" : "#ffffff";
  }

  function setBinsForTest(data) {
    testBins = data && typeof data === "object" ? data : null;
    if (V9.state) V9.state.quotaBinsCache = testBins;
    return testBins;
  }

  function clearCache() {
    cacheEpoch += 1; reqSeq += 1; pendingReq = null;
    pendingCbs.clear(); testBins = null;
    if (V9.state) V9.state.quotaBinsCache = null;
  }

  function getEffectiveBins() {
    if (testBins) return testBins;
    if (!V9.state?.demoMode) return V9.state?.quotaBinsCache || null;
    const demo = V9.DemoQuota?.getQuotaBins?.() || null;
    if (demo && V9.state) V9.state.quotaBinsCache = demo;
    return demo;
  }

  function fetchQuotaBins(force, onFetched) {
    if ((!force && testBins) || V9.state?.demoMode) {
      const syncBins = getEffectiveBins();
      if (typeof onFetched === "function") onFetched(syncBins);
      return syncBins;
    }
    if (!force && V9.state?.quotaBinsCache) {
      if (typeof onFetched === "function") onFetched(V9.state.quotaBinsCache);
      return Promise.resolve(V9.state.quotaBinsCache);
    }
    if (!isLiveAuth(V9.state) || typeof V9.apiFetch !== "function") return Promise.resolve(null);
    if (typeof onFetched === "function") pendingCbs.add(onFetched);
    if (pendingReq && !force) return pendingReq;
    const myEpoch = cacheEpoch, myReq = ++reqSeq;
    const req = Promise.resolve(V9.apiFetch("/web/api/quota/bins")).then((res) => {
      if (myEpoch !== cacheEpoch || myReq !== reqSeq || !isLiveAuth(V9.state) || V9.state?.demoMode) return null;
      if (!res || res.ok === false || !res.pools) return null;
      V9.state.quotaBinsCache = res;
      const cbs = Array.from(pendingCbs);
      pendingCbs.clear();
      cbs.forEach((fn) => { try { fn(res); } catch (_e) {} });
      return res;
    }).catch(() => null).finally(() => {
      if (myEpoch === cacheEpoch && myReq === reqSeq) { pendingReq = null; pendingCbs.clear(); }
    });
    pendingReq = req;
    return req;
  }

  function syncToggleButtons(mode) {
    const wrap = getDoc()?.getElementById?.("v9ModelCaretToggle");
    if (!wrap || typeof wrap.querySelectorAll !== "function") return [];
    const btns = Array.from(wrap.querySelectorAll("button[data-caret-mode]"));
    btns.forEach((btn) => {
      const active = btn.getAttribute("data-caret-mode") === mode;
      btn.classList?.toggle?.("active", active);
      btn.setAttribute?.("aria-pressed", String(active));
    });
    return btns;
  }

  function bindCaretToggle(onChange) {
    if (typeof onChange === "function") toggleCb = onChange;
    syncToggleButtons(normMode(V9.state?.modelCaretMode)).forEach((btn) => {
      if ((boundButtons && boundButtons.has(btn)) || btn.dataset?.v9CaretBound === "1") return;
      if (boundButtons) boundButtons.add(btn);
      else if (btn.dataset) btn.dataset.v9CaretBound = "1";
      btn.addEventListener?.("click", () => {
        const raw = btn.getAttribute("data-caret-mode") || "avg";
        const saved = typeof V9.saveModelCaretMode === "function" ? V9.saveModelCaretMode(raw) : normMode(raw);
        if (V9.state) V9.state.modelCaretMode = saved;
        syncToggleButtons(saved);
        if (typeof toggleCb === "function") toggleCb(saved);
      });
    });
  }

  function resolveTargetPool(soloModelKey, opts) {
    const raw = String(soloModelKey || "").trim();
    if (!raw) return Array.isArray(opts?.activePools) && opts.activePools.length ? opts.activePools.slice() : ["google", "claude"];
    if (PARTNER_RE.test(raw)) return "claude";
    if (GOOGLE_RE.test(raw)) return "google";
    const rows = (opts?.bundle || V9.state?.bundle)?.model_usage_vs_target, low = raw.toLowerCase();
    const hit = Array.isArray(rows) && rows.find((r) => r && (String(r.model_key || "").toLowerCase() === low || String(r.label || "").toLowerCase() === low));
    return (hit && PARTNER_RE.test(`${hit.pool_key || ""} ${hit.pool || ""}`)) ? "claude" : "google";
  }

  const pad2 = (n) => String(n).padStart(2, "0");

  function formatLocalDayKey(ms) {
    if (!Number.isFinite(ms)) return "";
    const d = new Date(ms);
    return `${String(d.getFullYear()).padStart(4, "0")}-${pad2(d.getMonth() + 1)}-${pad2(d.getDate())}`;
  }

  function formatLocalHourKey(ms) {
    if (!Number.isFinite(ms)) return "";
    const d = new Date(ms);
    return `${String(d.getFullYear()).padStart(4, "0")}-${pad2(d.getMonth() + 1)}-${pad2(d.getDate())} ${pad2(d.getHours())}`;
  }

  function parseStampMs(raw) {
    if (typeof raw === "number") return Number.isFinite(raw) ? (raw < 1e12 ? raw * 1000 : raw) : NaN;
    const s = typeof raw === "string" ? raw.trim() : "";
    if (!s) return NaN;
    if (/^\d+(?:\.\d+)?$/.test(s)) { const n = Number(s); return n < 1e12 ? n * 1000 : n; }
    const dm = /^(\d{4})-(\d{2})-(\d{2})$/.exec(s);
    if (dm) return new Date(+dm[1], +dm[2] - 1, +dm[3], 0, 0, 0).getTime();
    const dtm = /^(\d{4})-(\d{2})-(\d{2})[T\s](\d{2})(?::(\d{2})(?::(\d{2}))?)?$/.exec(s);
    if (dtm) return new Date(+dtm[1], +dtm[2] - 1, +dtm[3], +dtm[4], +(dtm[5] || 0), +(dtm[6] || 0)).getTime();
    return Date.parse(s);
  }

  function buildSlotMetas(dates, opts) {
    const rawTimes = dates.map((d) => {
      const s = String(d || "").trim();
      if (/^(\d{4})-(\d{2})-(\d{2})$/.test(s)) return { isSub: false, day: s, hour: "", startMs: parseStampMs(s) };
      const startMs = parseStampMs(s);
      const isSub = /^(\d{4})-(\d{2})-(\d{2})[T\s](\d{2})(?::(\d{2})(?::(\d{2}))?)?$/.test(s) || s.includes(":") || /^\d{4}-\d{2}-\d{2}[T\s]\d{2}/.test(s);
      if (isSub) {
        return {
          isSub: true,
          day: Number.isFinite(startMs) ? formatLocalDayKey(startMs) : s.slice(0, 10),
          hour: Number.isFinite(startMs) ? formatLocalHourKey(startMs) : s.slice(0, 13).replace("T", " "),
          startMs,
        };
      }
      return { isSub: false, day: Number.isFinite(startMs) ? formatLocalDayKey(startMs) : s.slice(0, 10), hour: "", startMs };
    });
    const diffs = [];
    for (let i = 1; i < rawTimes.length; i += 1) { const dt = rawTimes[i].startMs - rawTimes[i - 1].startMs; if (Number.isFinite(dt) && dt > 0) diffs.push(dt); }
    diffs.sort((a, b) => a - b);
    const hasSub = rawTimes.some((r) => r.isSub);
    const fbGap = opts?.stepHours != null && Number(opts.stepHours) <= 12 ? Number(opts.stepHours) * 3600000 : (hasSub ? 3600000 : 86400000);
    const gapMs = diffs.length ? diffs[Math.floor(diffs.length / 2)] : fbGap;
    const isWeekly = !hasSub && gapMs >= 5 * 86400000;
    const spanMs = isWeekly ? 7 * 86400000 : (hasSub && gapMs <= 12 * 3600000 ? gapMs : 86400000);
    return {
      isWeekly, spanMs,
      slots: rawTimes.map((r, i) => {
        const nxt = i + 1 < rawTimes.length ? rawTimes[i + 1].startMs : NaN;
        const endMs = Number.isFinite(r.startMs)
          ? (Number.isFinite(nxt) && nxt > r.startMs && (nxt - r.startMs) <= 1.5 * spanMs ? nxt : r.startMs + spanMs)
          : NaN;
        return { ...r, isWeekly, endMs };
      }),
    };
  }

  const hasExplicitStamp = (tb) => Boolean(tb && typeof tb === "object" && (
    tb.start_iso != null || tb.end_iso != null || tb.bucket != null || tb.date != null
    || tb.ts != null || tb.epoch != null || tb.start_ts != null || tb.start_epoch != null || tb.end_epoch != null
  ));

  function extractBinVal(tb, mode) {
    if (!tb || typeof tb !== "object" || (tb.sample_count != null && Number(tb.sample_count) <= 0)) return null;
    const raw = mode === "lowest" ? tb.min_remaining_pct : tb.avg_remaining_pct;
    const n = (raw === null || raw === undefined || raw === "") ? NaN : Number(raw);
    return Number.isFinite(n) ? Math.max(0, Math.min(100, n)) : null;
  }

  function doesBinMatchSlot(tb, slot) {
    if (!tb || typeof tb !== "object" || !slot) return false;
    const sMs = parseStampMs(tb.start_epoch ?? tb.epoch ?? tb.start_ts ?? tb.ts ?? tb.start_iso ?? tb.bucket ?? tb.date);
    const eMs = parseStampMs(tb.end_epoch ?? tb.end_ts ?? tb.end_iso);
    const binSpan = (Number.isFinite(sMs) && Number.isFinite(eMs) && eMs > sMs) ? (eMs - sMs) : 0;
    const slotSpan = (Number.isFinite(slot.startMs) && Number.isFinite(slot.endMs) && slot.endMs > slot.startMs) ? (slot.endMs - slot.startMs) : NaN;
    if (Number.isFinite(sMs)) {
      if (Number.isFinite(slot.startMs) && Number.isFinite(slot.endMs)) {
        const overlap = binSpan > 0 ? (sMs < slot.endMs && eMs > slot.startMs) : (sMs >= slot.startMs && sMs < slot.endMs);
        if (overlap) return true;
      }
      if (!Number.isFinite(slotSpan) || binSpan <= slotSpan) {
        if (slot.isSub && slot.hour && formatLocalHourKey(sMs) === slot.hour) return true;
        if (!slot.isSub && !slot.isWeekly && slot.day && formatLocalDayKey(sMs) === slot.day) return true;
      }
      return false;
    }
    for (const cand of [tb.bucket, tb.date, tb.start_iso, typeof tb.ts === "string" ? tb.ts : ""]) {
      const cs = String(cand || "").trim();
      if (!cs || /(?:Z|[+-]\d{2}:?\d{2})$/i.test(cs)) continue;
      if (slot.isSub && cs.slice(0, 13).replace("T", " ") === slot.hour) return true;
      if (!slot.isSub && !slot.isWeekly && cs.slice(0, 10) === slot.day) return true;
    }
    return false;
  }

  function aggValues(items, mode) {
    if (!items.length) return null;
    if (mode === "lowest") return round2(Math.min(...items.map((x) => x.val)));
    let wSum = 0, wTot = 0, uSum = 0;
    items.forEach((x) => { const w = x.cnt > 0 ? x.cnt : 0; if (w > 0) { wSum += x.val * w; wTot += w; } uSum += x.val; });
    return round2(wTot > 0 ? wSum / wTot : uSum / items.length);
  }

  function resolvePoolElapsedHours(pool, winKey, opts) {
    const pd = V9.state?.pacerData, pBid = `${pool}_${winKey === "5h" ? "5h" : "weekly"}`;
    const pBkt = pd?.buckets?.[pBid] || (Array.isArray(pd?.windows?.[winKey]) ? pd.windows[winKey].find((x) => x?.pool === pool) : null);
    if (pBkt && Number.isFinite(Number(pBkt.elapsed_hours))) return Number(pBkt.elapsed_hours);
    const bBkt = (opts?.bundle || V9.state?.bundle)?.quota_and_pools?.pools?.[pool]?.[winKey === "5h" ? "bucket_5h" : "bucket_weekly"];
    return (bBkt && Number.isFinite(Number(bBkt.elapsed_pct))) ? (Number(bBkt.elapsed_pct) / 100) * (winKey === "5h" ? 5 : 168) : null;
  }

  function alignPoolToSlots(bins, slotInfo, pool, winKey, mode, opts) {
    const n = slotInfo.slots.length, out = new Array(n).fill(null);
    if (!Array.isArray(bins) || !bins.length || !n) return out;
    if (bins.some(hasExplicitStamp)) {
      for (let i = 0; i < n; i += 1) {
        const hits = [];
        bins.forEach((tb) => { const v = extractBinVal(tb, mode); if (v !== null && doesBinMatchSlot(tb, slotInfo.slots[i])) hits.push({ val: v, cnt: Number(tb.sample_count || 0) }); });
        out[i] = aggValues(hits, mode);
      }
      return out;
    }
    const pop = bins.map((tb, idx) => ({ idx: Number.isFinite(Number(tb?.bin_index)) ? Number(tb.bin_index) : idx, val: extractBinVal(tb, mode), cnt: Number(tb?.sample_count || 0) })).filter((x) => x.val !== null);
    if (!pop.length) return out;
    if (slotInfo.isWeekly) { out[n - 1] = aggValues(pop, mode); return out; }
    const elH = resolvePoolElapsedHours(pool, winKey, opts), len = bins.length;
    const curBin = elH != null ? Math.min(len - 1, Math.max(0, Math.floor(elH / (winKey === "5h" ? 1 : 24)))) : pop[pop.length - 1].idx;
    const buckets = new Map();
    pop.forEach((p) => {
      const sIdx = elH != null ? (n - 1) - (p.idx <= curBin ? (curBin - p.idx) : (curBin + len - p.idx)) : (n - 1) - (curBin - p.idx);
      if (sIdx >= 0 && sIdx < n) { if (!buckets.has(sIdx)) buckets.set(sIdx, []); buckets.get(sIdx).push(p); }
    });
    buckets.forEach((items, sIdx) => { out[sIdx] = aggValues(items, mode); });
    return out;
  }

  function resolvePoolTimeBins(binsPayload, pool, winKey, isSub) {
    const pk = binsPayload?.pools?.[pool] ? pool : (pool === "partner" && binsPayload?.pools?.claude ? "claude" : pool);
    const pick = (e) => {
      if (!e || typeof e !== "object") return null;
      if (Array.isArray(e.hourly_timeline) && e.hourly_timeline.length) return e.hourly_timeline;
      if (!isSub && Array.isArray(e.daily_timeline) && e.daily_timeline.length) return e.daily_timeline;
      return Array.isArray(e.time_bins) ? e.time_bins : null;
    };
    const direct = pick(binsPayload?.pools?.[pk]?.[winKey]);
    if (direct && direct.length) return direct;
    const winArr = Array.isArray(binsPayload?.windows?.[winKey]) ? binsPayload.windows[winKey] : null;
    const hit = winArr ? winArr.find((w) => (w?.pool === pool || w?.pool === pk) && pick(w)?.length) : null;
    if (hit) return pick(hit);
    return direct || (winArr ? pick(winArr.find((w) => w?.pool === pool || w?.pool === pk)) : null);
  }

  const readPoolWeight = (wObj, p) => {
    if (!wObj || typeof wObj !== "object") return 0;
    const raw = (p === "claude" || p === "partner") ? (wObj.claude ?? wObj.partner ?? 0) : (wObj[p] ?? 0);
    const n = Number(raw);
    return Number.isFinite(n) && n > 0 ? n : 0;
  };

  function blendSlotValues(avail, mode, wSlot, wPeriod) {
    if (!avail.length) return null;
    if (mode === "lowest") return round2(Math.min(...avail.map((x) => x.val)));
    if (avail.length === 1) return round2(avail[0].val);
    for (const wObj of [wSlot, wPeriod]) {
      if (!wObj || typeof wObj !== "object") continue;
      let sum = 0, wTot = 0;
      avail.forEach((x) => { const w = readPoolWeight(wObj, x.pool); if (w > 0) { sum += x.val * w; wTot += w; } });
      if (wTot > 0) return round2(sum / wTot);
    }
    return round2(avail.reduce((a, b) => a + b.val, 0) / avail.length);
  }

  function alignCaretSeries(dates, binsPayload, opts) {
    const mode = normMode(opts?.mode !== undefined ? opts.mode : V9.state?.modelCaretMode);
    if (mode === "off" || !Array.isArray(dates) || !dates.length || !binsPayload || typeof binsPayload !== "object") return null;
    const slotInfo = buildSlotMetas(dates, opts);
    const isSub = (opts?.stepHours != null && Number(opts.stepHours) <= 12) || slotInfo.slots.some((s) => s.isSub);
    const winKey = opts?.windowKey === "5h" || opts?.windowKey === "7d" ? opts.windowKey : (isSub ? "5h" : "7d");
    const target = resolveTargetPool(opts?.soloModel !== undefined ? opts.soloModel : (V9.state?.soloModel || ""), opts);
    const poolEntries = (Array.isArray(target) ? target : [target]).map((p) => {
      const tb = resolvePoolTimeBins(binsPayload, p, winKey, isSub);
      const vals = Array.isArray(tb) && tb.length ? alignPoolToSlots(tb, slotInfo, p, winKey, mode, opts) : null;
      return vals ? { pool: p, vals } : null;
    }).filter(Boolean);
    if (!poolEntries.length) return null;
    const suppressZero = Boolean((isSub || opts?.omitZeroSlots) && Array.isArray(opts?.slotTotals));
    return dates.map((_d, i) => {
      if (suppressZero && Number(opts.slotTotals[i] || 0) <= 0) return null;
      const avail = poolEntries.map((pe) => ({ pool: pe.pool, val: pe.vals[i] })).filter((x) => x.val !== null && Number.isFinite(x.val));
      return blendSlotValues(avail, mode, opts?.slotPoolWeights?.[i], opts?.poolWeights);
    });
  }

  function buildChartOverlay(dates, themeTokens, opts) {
    const binsPayload = opts?.binsPayload !== undefined ? opts.binsPayload : getEffectiveBins();
    const points = alignCaretSeries(dates, binsPayload, opts);
    if (!points || !points.some((v) => v !== null)) return null;
    const mode = normMode(opts?.mode !== undefined ? opts.mode : V9.state?.modelCaretMode);
    const target = resolveTargetPool(opts?.soloModel !== undefined ? opts.soloModel : (V9.state?.soloModel || ""), opts);
    const single = Array.isArray(target) ? (target.length === 1 ? target[0] : "") : target;
    const poolLabel = single === "claude" ? "Partner" : (single === "google" ? "Google" : "Active Pools");
    const modeLabel = mode === "lowest" ? "Lowest Quota" : "Avg Quota", t = themeTokens || {}, hideDots = Boolean(opts?.hideDots);
    const cardBg = readCardBg(t), dark = isDarkTheme();
    const axisColor = t.muted || t.sub || readCssProp("--text-muted") || (dark ? "#94a3b8" : "#475569");
    const accentColor = t.accent || t.chart1 || readCssProp("--v9-accent-focus") || readCssProp("--accent-primary") || (dark ? "#60a5fa" : "#2563eb");
    const axisFont = readCssProp("--font-mono") || "monospace";
    return {
      rightYAxis: {
        type: "value", min: 0, max: 100, interval: 25, position: "right", name: "",
        axisLine: { show: false }, axisTick: { show: false }, splitLine: { show: false },
        axisLabel: { formatter: "{value}%", fontSize: sfs(10), color: axisColor, fontFamily: axisFont, margin: 8 },
      },
      scatterSeries: {
        id: "v9ModelQuotaCaret", name: modeLabel, type: "line", yAxisIndex: 1,
        connectNulls: true, showSymbol: !hideDots, showAllSymbol: !hideDots, symbol: CARET_PATH, symbolSize: hideDots ? 0 : 7, z: 10,
        lineStyle: { color: accentColor, width: 1, type: "dashed", opacity: 0.35 },
        itemStyle: { color: accentColor, borderColor: cardBg, borderWidth: 1, borderJoin: "round", opacity: 1 },
        emphasis: {
          scale: 1.2, focus: "series",
          lineStyle: { color: accentColor, width: 1.2, type: "dashed", opacity: 0.5 },
          itemStyle: { color: accentColor, borderColor: cardBg, borderWidth: 1, borderJoin: "round", opacity: 1 },
        },
        tooltip: {
          valueFormatter: (v) => {
            const raw = Array.isArray(v) ? v[1] : v;
            const n = (raw === null || raw === undefined || raw === "") ? NaN : Number(raw);
            return Number.isFinite(n) ? `${n.toFixed(1)}% remaining (${modeLabel} · ${poolLabel})` : "-";
          },
        },
        data: points,
      },
    };
  }

  V9.QuotaCaret = {
    fetchQuotaBins, setBinsForTest, clearCache, bindCaretToggle, resolveTargetPool, alignCaretSeries, buildChartOverlay,
    readCardBg, parseStampMs, buildSlotMetas, doesBinMatchSlot, resolvePoolTimeBins, formatLocalDayKey, formatLocalHourKey,
  };
})();
