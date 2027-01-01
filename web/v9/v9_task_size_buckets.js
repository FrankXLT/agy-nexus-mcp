/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 -- Task Size Buckets, Group Adapter & Plain-Language Formatters */
((global) => {
  "use strict";

  const BUCKET_DEFS = Object.freeze([
    Object.freeze({ id: "1-5", label: "1\u20135", tag: "Tiny", min: 1, max: 5 }), Object.freeze({ id: "6-15", label: "6\u201315", tag: "Short", min: 6, max: 15 }),
    Object.freeze({ id: "16-35", label: "16\u201335", tag: "Normal", min: 16, max: 35 }), Object.freeze({ id: "36-75", label: "36\u201375", tag: "Large", min: 36, max: 75 }),
    Object.freeze({ id: "76-150", label: "76\u2013150", tag: "Deep", min: 76, max: 150 }), Object.freeze({ id: "150+", label: "150+", tag: "Huge", min: 151, max: null }),
  ]);
  const VALID_DIMS = new Set(["models", "subagents", "projects", "sessions"]);
  const EFFORT_ORDER = ["L", "M", "H"], EFFORT_LABELS = { L: "Low", M: "Med", H: "High" }, Q_PROBS = [0.1, 0.25, 0.5, 0.75, 0.9];
  const MAX_ENTITY_ROWS = 80, MAX_BUCKET_HANDLERS = 8, MAX_BUCKET_BY_KEY = 12, MAX_RETRY_SAMPLES = 8;

  const fin = (v) => (v === null || v === undefined || v === "" || typeof v === "boolean" ? null : (Number.isFinite(Number(v)) ? Number(v) : null));
  const int0 = (v) => { const n = fin(v); return n === null ? 0 : Math.max(0, Math.round(n)); };
  const rnd = (v, d) => { const p = 10 ** d; return Math.round(v * p) / p; };
  const pad2 = (v) => (v < 10 ? "0" + v : String(v));
  const pctOf = (cl, ed) => (ed > 0 ? rnd((cl / ed) * 100, 1) : null);

  function formatTimePerStep(sps) { const n = fin(sps); return n === null || n <= 0 ? "\u2014" : (n < 1 ? n.toFixed(2) + "s" : n.toFixed(1) + "s"); }
  function formatRunTime(sec) {
    const n = fin(sec);
    if (n === null || n <= 0) return "\u2014";
    if (n < 1) return "<1s";
    const t = Math.round(n);
    if (t < 60) return t + "s";
    if (t < 3600) { const m = Math.floor(t / 60), s = t % 60; return s === 0 ? m + "m" : m + "m " + pad2(s) + "s"; }
    return Math.floor(t / 3600) + "h " + pad2(Math.floor((t % 3600) / 60)) + "m";
  }
  function formatStepsRange(stepsQ) {
    if (!Array.isArray(stepsQ) || stepsQ.length < 4) return "\u2014";
    const p25 = fin(stepsQ[1]), p75 = fin(stepsQ[3]);
    if (p25 === null || p75 === null) return "\u2014";
    const lo = Math.round(p25), hi = Math.round(p75);
    return lo === hi ? String(lo) : lo + "\u2013" + hi;
  }
  function formatPaceRange(spsQ) {
    if (!Array.isArray(spsQ) || spsQ.length < 4) return "\u2014";
    const lo = formatTimePerStep(spsQ[1]), hi = formatTimePerStep(spsQ[3]);
    if (lo === "\u2014" || hi === "\u2014") return "\u2014";
    return lo === hi ? lo : lo.replace(/s$/, "") + "\u2013" + hi;
  }

  function qAt(sorted, q, d = 1) {
    if (!sorted.length) return null;
    if (sorted.length === 1) return rnd(sorted[0], d);
    const pos = Math.max(0, Math.min(1, q)) * (sorted.length - 1), lo = Math.floor(pos), hi = Math.min(sorted.length - 1, lo + 1);
    const val = sorted[lo] + (sorted[hi] - sorted[lo]) * (pos - lo);
    return Number.isFinite(val) ? rnd(val, d) : null;
  }
  function quantiles(sortedVals, d = 1) {
    if (!Array.isArray(sortedVals) || !sortedVals.length) return null;
    const vals = [];
    for (let i = 0; i < sortedVals.length; i += 1) { const n = fin(sortedVals[i]); if (n !== null) vals.push(n); }
    return vals.length ? (vals.sort((a, b) => a - b), Q_PROBS.map((q) => qAt(vals, q, d))) : null;
  }

  function normalizeRow(raw) {
    const r = raw && typeof raw === "object" ? raw : {}, key = String(r.key || ""), baseKey = String(r.baseKey || key);
    const spsQ = Array.isArray(r.sps_q) && r.sps_q.length >= 5 ? r.sps_q.slice(0, 5) : null;
    const tl = fin(r.target_limit);
    return {
      key, baseKey, label: String(r.label || key), effort: String(r.effort || ""), effortKey: String(r.effortKey || ""),
      runs: int0(r.runs), editable_runs: int0(r.editable_runs), clean_runs: int0(r.clean_runs), retry_runs: int0(r.retry_runs),
      clean_pct: fin(r.clean_pct), timed_runs: int0(r.timed_runs), avg_steps: fin(r.avg_steps) ?? 0,
      steps_q: Array.isArray(r.steps_q) && r.steps_q.length >= 5 ? r.steps_q.slice(0, 5) : null,
      dur_s_q: Array.isArray(r.dur_s_q) && r.dur_s_q.length >= 5 ? r.dur_s_q.slice(0, 5) : null,
      sps_q: spsQ, p25_sps: fin(r.p25_sps ?? (spsQ ? spsQ[1] : null)), p75_sps: fin(r.p75_sps ?? (spsQ ? spsQ[3] : null)),
      median_sps: fin(r.median_sps ?? (spsQ ? spsQ[2] : null)),
      active_peers: String(r.active_peers || ""), peer_keys: Array.isArray(r.peer_keys) ? r.peer_keys.slice() : [],
      target_limit: tl !== null && tl > 0 ? tl : null, cap_source: r.cap_source != null ? String(r.cap_source) : null,
      is_dispatcher: Boolean(r.is_dispatcher), spawned_children: Array.isArray(r.spawned_children) ? r.spawned_children.slice() : fin(r.spawned_children),
      retry_steps: Array.isArray(r.retry_steps) ? r.retry_steps.slice() : [], retry_dur_s: Array.isArray(r.retry_dur_s) ? r.retry_dur_s.slice() : [],
      horizons: r.horizons && typeof r.horizons === "object" ? r.horizons : { span: null, "7d": null, "5h": null },
      efforts: r.efforts && typeof r.efforts === "object" ? r.efforts : null,
    };
  }

  const mkH = () => ({ runs: 0, ed: 0, cl: 0, st: [], dur: [], sps: [] });
  const mkAcc = () => ({ runs: 0, ed: 0, cl: 0, rt: 0, td: 0, sumSt: 0, pSt: [], pDur: [], pSps: [], rSt: [], rDur: [], h7: mkH(), h5: mkH() });
  const addH = (h, st, actS, sps, ms, rt) => { h.runs += 1; if (st > 0) h.st.push(st); if (actS > 0) h.dur.push(actS); if (sps !== null && sps > 0) h.sps.push(sps); if (ms) { h.ed += 1; if (!rt) h.cl += 1; } };
  const finH = (h) => ({ runs: h.runs, p50_steps: qAt(h.st.slice().sort((a, b) => a - b), 0.5, 1), p50_dur_s: qAt(h.dur.slice().sort((a, b) => a - b), 0.5, 1), p50_sps: qAt(h.sps.slice().sort((a, b) => a - b), 0.5, 3), clean_pct: pctOf(h.cl, h.ed) });
  const sampleN = (v) => { const o = v.slice().sort((a, b) => a - b); return o.length <= MAX_RETRY_SAMPLES ? o : Array.from({ length: MAX_RETRY_SAMPLES }, (_, i) => o[Math.round((i * (o.length - 1)) / (MAX_RETRY_SAMPLES - 1))]); };

  function addAcc(acc, st, actS, sps, ms, rt, in7d, in5h) {
    acc.runs += 1; acc.sumSt += st; if (st > 0) acc.pSt.push(st); if (actS > 0) { acc.td += 1; acc.pDur.push(actS); } if (sps !== null && sps > 0) acc.pSps.push(sps);
    if (ms) { acc.ed += 1; if (rt) { acc.rt += 1; acc.rSt.push(st); if (actS > 0) acc.rDur.push(rnd(actS, 1)); } else acc.cl += 1; }
    if (in7d) addH(acc.h7, st, actS, sps, ms, rt); if (in5h) addH(acc.h5, st, actS, sps, ms, rt);
  }
  function finAcc(acc) {
    const sQ = quantiles(acc.pSt), dQ = quantiles(acc.pDur), spsQ = quantiles(acc.pSps, 3), pct = pctOf(acc.cl, acc.ed), medSps = spsQ ? spsQ[2] : null;
    return {
      runs: acc.runs, editable_runs: acc.ed, clean_runs: acc.cl, retry_runs: acc.rt, clean_pct: pct, timed_runs: acc.td, avg_steps: acc.runs > 0 ? rnd(acc.sumSt / acc.runs, 1) : 0,
      steps_q: sQ, dur_s_q: dQ, sps_q: spsQ, p25_sps: spsQ ? spsQ[1] : null, p75_sps: spsQ ? spsQ[3] : null, median_sps: medSps,
      retry_steps: sampleN(acc.rSt), retry_dur_s: sampleN(acc.rDur),
      horizons: { span: { runs: acc.runs, p50_steps: sQ ? sQ[2] : null, p50_dur_s: dQ ? dQ[2] : null, p50_sps: medSps, clean_pct: pct }, "7d": finH(acc.h7), "5h": finH(acc.h5) },
    };
  }

  const bucketIdx = (st) => (st <= 0 ? -1 : st <= 5 ? 0 : st <= 15 ? 1 : st <= 35 ? 2 : st <= 75 ? 3 : st <= 150 ? 4 : 5);
  const normEff = (v) => ({ L: "L", LOW: "L", M: "M", MED: "M", MEDIUM: "M", H: "H", HIGH: "H", XHIGH: "H" }[String(v == null ? "" : v).trim().toUpperCase()] || "");

  function buildLookup(list, idKeys, lblKeys) {
    const map = new Map();
    if (!Array.isArray(list)) return map;
    for (let i = 0; i < list.length; i += 1) {
      const it = list[i]; if (!it || typeof it !== "object") continue;
      const lbl = lblKeys.map((k) => String(it[k] || "").trim()).find(Boolean) || "";
      if (!lbl) continue;
      for (let j = 0; j < idKeys.length; j += 1) { const k = String(it[idKeys[j]] || "").trim(); if (k && !map.has(k)) map.set(k, lbl); }
    }
    return map;
  }
  function extractId(x, dim, mLbl, pLbl, sLbl) {
    if (dim === "subagents") {
      const k = String(x.r || "").trim();
      return { key: k, peer: String(x.m || "").trim(), lbl: k ? k.split("-").filter(Boolean).map((w) => w[0].toUpperCase() + w.slice(1)).join(" ") : "" };
    }
    if (dim === "models") { const k = String(x.m || "").trim(); return { key: k, peer: String(x.r || "").trim(), lbl: mLbl.get(k) || String(x.ml || k) }; }
    if (dim === "projects") { const k = String(x._pid || x.p || "").trim(); return { key: k, peer: String(x.r || "").trim(), lbl: pLbl.get(k) || String(x._pname || x.pl || k) }; }
    const k = String(x._cid || x.cid || x.c || "").trim();
    return { key: k, peer: String(x.r || "").trim(), lbl: sLbl.get(k) || String(x._stitle || x.sl || k.slice(0, 8)) };
  }

  function accumulateRuns(rawRuns, dim, mLbl, pLbl, sLbl) {
    const labels = new Map(), entStats = new Map(), entEfforts = new Map(), entEffCnt = new Map(), entPeerCnt = new Map();
    const bAccs = BUCKET_DEFS.map(() => ({ runs: 0, ed: 0, cl: 0, rt: 0, dur: [], sps: [], byH: new Map() }));
    let total = 0, editable = 0, timed = 0, zeroStep = 0;
    for (let i = 0; i < rawRuns.length; i += 1) {
      const x = rawRuns[i];
      if (!x || typeof x !== "object" || (dim === "subagents" && x.mn != null && Number(x.mn) !== 0)) continue;
      const { key, peer, lbl } = extractId(x, dim, mLbl, pLbl, sLbl);
      if (!key) continue;
      const st = Math.max(0, Math.round(fin(x.st) || 0)), dm = fin(x.dm), act = fin(x._active_s);
      const actS = Object.prototype.hasOwnProperty.call(x, "_active_s") ? Math.max(0, act || 0) : (dm !== null && dm > 0 ? dm * 60 : 0);
      const hasSps = Object.hasOwn(x, "sps") && x.sps != null, spsR = hasSps ? fin(x.sps) : null;
      const rawSps = hasSps ? (spsR !== null && spsR > 0 ? spsR : null) : (st > 0 && actS > 0 ? actS / st : null);
      const sps = rawSps !== null && rawSps > 0 ? (Math.round(rawSps * 1000) / 1000 || rawSps) : null;
      const eff = normEff(x.e), ms = !x._no_rw && !(Object.prototype.hasOwnProperty.call(x, "fp") && x.fp === null), rt = ms && (fin(x.rw) || 0) > 0;
      const bStr = String(x.b || "").trim(), in7d = bStr === "5h" || bStr === "7d", in5h = bStr === "5h";
      total += 1; if (ms) editable += 1; if (actS > 0) timed += 1;
      if (!labels.has(key)) labels.set(key, lbl || key);
      if (!entStats.has(key)) { entStats.set(key, mkAcc()); entEfforts.set(key, new Map()); entEffCnt.set(key, new Map()); entPeerCnt.set(key, new Map()); }
      addAcc(entStats.get(key), st, actS, sps, ms, rt, in7d, in5h);
      if (eff) {
        entEffCnt.get(key).set(eff, (entEffCnt.get(key).get(eff) || 0) + 1);
        if (!entEfforts.get(key).has(eff)) entEfforts.get(key).set(eff, mkAcc());
        addAcc(entEfforts.get(key).get(eff), st, actS, sps, ms, rt, in7d, in5h);
      }
      if (peer) entPeerCnt.get(key).set(peer, (entPeerCnt.get(key).get(peer) || 0) + 1);
      const bi = bucketIdx(st);
      if (bi < 0) { zeroStep += 1; continue; }
      const ba = bAccs[bi]; ba.runs += 1; if (actS > 0) ba.dur.push(actS); if (sps !== null && sps > 0) ba.sps.push(sps);
      let hc = ba.byH.get(key); if (!hc) { hc = [0, 0, 0, 0]; ba.byH.set(key, hc); }
      hc[0] += 1; if (ms) { ba.ed += 1; hc[1] += 1; if (rt) { ba.rt += 1; hc[3] += 1; } else { ba.cl += 1; hc[2] += 1; } }
    }
    return { labels, entStats, entEfforts, entEffCnt, entPeerCnt, bAccs, total, editable, timed, zeroStep };
  }

  function buildFallbackView(bundle, dim, opts) {
    const sfp = (bundle && bundle.speed_first_pass) || bundle || {};
    const SR = (global.AgyV9 && global.AgyV9.SpeedRuns) || (global.V9 && global.V9.SpeedRuns);
    const rawRuns = SR && typeof SR.unpackScatterRuns === "function" ? SR.unpackScatterRuns(sfp, dim, opts) : (Array.isArray(sfp.runs) ? sfp.runs : []);
    const mLbl = buildLookup(sfp.by_model, ["key", "model_key", "id", "m"], ["label", "model_label", "name"]);
    const pLbl = buildLookup(sfp.by_project || (bundle && bundle.by_project), ["key", "project_id", "id", "p"], ["label", "project_name", "name"]);
    const sLbl = buildLookup(sfp.by_session || (bundle && bundle.by_session), ["key", "conversation_id", "session_id", "id", "cid"], ["label", "title", "short_id"]);
    const rMeta = new Map();
    if (dim === "subagents" && Array.isArray(sfp.by_role)) {
      for (let i = 0; i < sfp.by_role.length; i += 1) {
        const it = sfp.by_role[i], rk = it && typeof it === "object" ? String(it.role || it.key || it.id || "").trim() : "";
        if (rk && !rMeta.has(rk)) rMeta.set(rk, it);
      }
    }
    const acc = accumulateRuns(rawRuns, dim, mLbl, pLbl, sLbl);
    const orderedKeys = Array.from(acc.entStats.keys()).sort((a, b) => (acc.entStats.get(b).runs - acc.entStats.get(a).runs) || a.localeCompare(b));
    const selected = orderedKeys.slice(0, dim === "projects" || dim === "sessions" ? MAX_ENTITY_ROWS : orderedKeys.length);
    const rows = selected.map((key) => {
      const ec = Array.from(acc.entEffCnt.get(key).entries()).sort((a, b) => (b[1] - a[1]) || a[0].localeCompare(b[0]));
      const peers = Array.from(acc.entPeerCnt.get(key).entries()).sort((a, b) => (b[1] - a[1]) || a[0].localeCompare(b[0])).map((e) => e[0]);
      const disp = dim === "subagents" ? peers.slice(0, 3).map((pk) => mLbl.get(pk) || pk) : peers.slice(0, 3);
      const em = acc.entEfforts.get(key), effMap = {}, rm = rMeta.get(key) || null, rmLim = rm ? fin(rm.target_limit) : null;
      EFFORT_ORDER.forEach((ek) => { if (em.has(ek)) effMap[ek] = finAcc(em.get(ek)); });
      return normalizeRow({
        key, baseKey: key, label: acc.labels.get(key) || key, effort: ec.length ? ec[0][0] : "", effortKey: "", ...finAcc(acc.entStats.get(key)),
        active_peers: disp.join(", ") + (peers.length > 3 ? " +" + (peers.length - 3) : ""), peer_keys: peers.slice(0, 6),
        target_limit: dim === "subagents" && rmLim !== null && rmLim > 0 ? rmLim : null,
        cap_source: rm && rm.cap_source != null ? String(rm.cap_source) : null, is_dispatcher: Boolean(rm && rm.is_dispatcher),
        spawned_children: rm ? rm.spawned_children : null, efforts: effMap,
      });
    });
    const topKeys = orderedKeys.slice(0, 3), sumIdx = (arr, k) => arr.reduce((s, e) => s + e[1][k], 0);
    const buckets = BUCKET_DEFS.map((bDef, idx) => {
      const ba = acc.bAccs[idx], ord = Array.from(ba.byH.entries()).sort((a, b) => (b[1][0] - a[1][0]) || a[0].localeCompare(b[0]));
      const topH = ord.slice(0, MAX_BUCKET_HANDLERS), restH = ord.slice(MAX_BUCKET_HANDLERS), byKey = {};
      for (let i = 0; i < Math.min(ord.length, MAX_BUCKET_BY_KEY); i += 1) byKey[ord[i][0]] = ord[i][1].slice();
      for (let i = 0; i < topKeys.length; i += 1) { if (!Object.prototype.hasOwnProperty.call(byKey, topKeys[i]) && ba.byH.has(topKeys[i])) byKey[topKeys[i]] = ba.byH.get(topKeys[i]).slice(); }
      return {
        id: bDef.id, label: bDef.label, tag: bDef.tag, runs: ba.runs, editable_runs: ba.ed, clean_runs: ba.cl, retry_runs: ba.rt,
        clean_pct: pctOf(ba.cl, ba.ed), median_dur_s: qAt(ba.dur.slice().sort((a, b) => a - b), 0.5, 1), median_sps: qAt(ba.sps.slice().sort((a, b) => a - b), 0.5, 3),
        handlers: topH.map(([hk, c]) => ({ key: hk, label: acc.labels.get(hk) || hk, runs: c[0], share_pct: ba.runs > 0 ? rnd((c[0] / ba.runs) * 100, 1) : 0, editable_runs: c[1], clean_runs: c[2], retry_runs: c[3], clean_pct: pctOf(c[2], c[1]) })),
        other_runs: sumIdx(restH, 0), other_editable_runs: sumIdx(restH, 1), other_clean_runs: sumIdx(restH, 2), other_retry_runs: sumIdx(restH, 3), by_key: byKey,
      };
    });
    return { total_runs: acc.total, editable_runs: acc.editable, timed_runs: acc.timed, excluded_zero_step: acc.zeroStep, rows: sortRows(rows, "midpoint", "steps"), buckets, top_handler_keys: topKeys, zones: [] };
  }

  function resolveViewData(bundle, dim, opts) {
    const viewDim = VALID_DIMS.has(dim) ? dim : "subagents";
    const sv = bundle && bundle.speed_first_pass && bundle.speed_first_pass.task_size_summary && bundle.speed_first_pass.task_size_summary.views && bundle.speed_first_pass.task_size_summary.views[viewDim];
    if (sv && typeof sv === "object" && Array.isArray(sv.rows)) {
      return { total_runs: int0(sv.total_runs), editable_runs: int0(sv.editable_runs), timed_runs: int0(sv.timed_runs), excluded_zero_step: int0(sv.excluded_zero_step), rows: sv.rows.map(normalizeRow), buckets: Array.isArray(sv.buckets) ? sv.buckets.slice() : [], top_handler_keys: Array.isArray(sv.top_handler_keys) ? sv.top_handler_keys.slice() : [], zones: Array.isArray(sv.zones) ? sv.zones.slice() : [] };
    }
    return buildFallbackView(bundle, viewDim, opts);
  }
  function expandEffortRows(rows, effortMode) {
    const list = Array.isArray(rows) ? rows : [];
    if (effortMode !== "split") return list.map(normalizeRow);
    const out = [];
    for (let i = 0; i < list.length; i += 1) {
      const row = normalizeRow(list[i]);
      let added = 0;
      if (row.efforts && typeof row.efforts === "object") {
        for (let j = 0; j < EFFORT_ORDER.length; j += 1) {
          const ek = EFFORT_ORDER[j], sub = row.efforts[ek];
          if (!sub || typeof sub !== "object" || int0(sub.runs) <= 0) continue;
          added += 1;
          out.push(normalizeRow({ ...row, steps_q: null, dur_s_q: null, sps_q: null, p25_sps: null, p75_sps: null, median_sps: null, horizons: null, ...sub, key: row.baseKey + "::" + ek, baseKey: row.baseKey, label: row.label + " \u00b7 " + EFFORT_LABELS[ek], effort: ek, effortKey: ek, efforts: null }));
        }
      }
      if (!added) out.push(row);
    }
    return out;
  }

  const cmpNullable = (a, b, asc) => { const fa = fin(a), fb = fin(b); return fa === null && fb === null ? 0 : (fa === null ? 1 : (fb === null ? -1 : (asc ? fa - fb : fb - fa))); };
  function sortRows(rows, sortBy, metric) {
    const list = Array.isArray(rows) ? rows.slice() : [], mode = sortBy || "midpoint";
    return list.sort((a, b) => {
      if (mode === "runs") return (b.runs - a.runs) || cmpNullable(a.clean_pct, b.clean_pct, false) || String(a.key).localeCompare(String(b.key));
      if (mode === "success") return cmpNullable(a.clean_pct, b.clean_pct, false) || (b.runs - a.runs) || String(a.key).localeCompare(String(b.key));
      return cmpNullable(metric === "time" ? (a.dur_s_q && a.dur_s_q[2]) : (a.steps_q && a.steps_q[2]), metric === "time" ? (b.dur_s_q && b.dur_s_q[2]) : (b.steps_q && b.steps_q[2]), true) || (b.runs - a.runs) || String(a.key).localeCompare(String(b.key));
    });
  }
  function buildTypicalSummary(rows, metric) {
    const list = Array.isArray(rows) ? rows : [], isTime = metric === "time", getVal = (r) => (isTime ? (r.dur_s_q && r.dur_s_q[2]) : (r.steps_q && r.steps_q[2]));
    const valid = list.filter((r) => (fin(getVal(r)) ?? 0) > 0).sort((a, b) => fin(getVal(a)) - fin(getVal(b)));
    if (!valid.length) return "At a glance: No runs with enough data to compare typical sizes yet.";
    const small = valid[0], large = valid[valid.length - 1], fmt = (v) => (isTime ? formatRunTime(v) : Math.round(v) + " steps");
    let msg = valid.length === 1 ? `At a glance: ${small.label} typically takes ${fmt(getVal(small))}.` : `At a glance: Smallest typical run is ${small.label} (${fmt(getVal(small))}), largest is ${large.label} (${fmt(getVal(large))}).`;
    if (!isTime) {
      const over = list.filter((r) => { const lim = fin(r && r.target_limit); return lim !== null && lim > 0 && Array.isArray(r.steps_q) && (fin(r.steps_q[2]) > lim || fin(r.steps_q[3]) > lim); }).length;
      if (over > 0) msg += ` ${over} ${over === 1 ? "role runs" : "roles run"} above their target limit.`;
    }
    return msg;
  }
  function buildBucketsSummary(buckets) {
    const measured = (Array.isArray(buckets) ? buckets : []).filter((b) => int0(b.editable_runs) >= 5 && fin(b.clean_pct) !== null);
    if (!measured.length) return "Where retries start: Need at least 5 measured runs in a size group to spot a retry pattern.";
    const base = measured[0], dip = measured.slice(1).find((c) => base.clean_pct - c.clean_pct >= 10 || (base.clean_pct >= 85 && c.clean_pct < 80));
    if (dip) return `Where retries start: Clean runs dip at ${dip.label} steps (${dip.clean_pct.toFixed(1)}% vs ${base.clean_pct.toFixed(1)}% at ${base.label}).`;
    const lowest = measured.slice().sort((a, b) => a.clean_pct - b.clean_pct)[0];
    return `Where retries start: Lowest clean-run share is at ${lowest.label} steps (${lowest.clean_pct.toFixed(1)}%, ${lowest.editable_runs} measured runs).`;
  }

  const api = { BUCKET_DEFS, formatTimePerStep, formatRunTime, formatStepsRange, formatPaceRange, resolveViewData, expandEffortRows, sortRows, buildTypicalSummary, buildBucketsSummary, quantiles };
  const root = global && global.window ? global.window : global || globalThis, AgyV9 = (root.AgyV9 = root.AgyV9 || root.V9 || {}), V9 = (root.V9 = root.V9 || AgyV9);
  AgyV9.TaskSizeBuckets = api; V9.TaskSizeBuckets = api;
})(typeof window !== "undefined" ? window : globalThis);
