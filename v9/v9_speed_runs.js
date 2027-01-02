/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 -- Individual Scatter Run Packing, Unpacking & Delegated Marks */
((global) => {
  "use strict";
  const root = global && global.window ? global.window : global;
  const V9 = (root.AgyV9 = root.AgyV9 || root.V9 || {});
  if (!root.V9) root.V9 = V9;

  const SCATTER_COLS = Object.freeze(["r", "m", "e", "b", "ts", "st", "sps", "dm", "rw", "fp", "sv", "sf", "rl", "fs", "eo", "ch", "tk", "p", "c", "mn", "cu", "cs"]);
  const BUCKET_NAMES = Object.freeze(["5h", "7d", "older"]);
  const BUCKET_CODES = Object.freeze({ "5h": 0, "7d": 1, "older": 2 });
  const DEFAULT_CAP = 10000;
  const MARK_SEL = "[data-speed-idx], [data-speed-pop-id]";
  const MONTHS = Object.freeze(["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]);
  const UNPACK_CACHE = new WeakMap();
  let cachedDtf;

  const normKey = (v) => String(v == null ? "" : v).trim().toLowerCase().replace(/[\s.-]+/g, "_");
  const isDepRow = (o) => Boolean(o && (o.deprecated === true || o.dep === true || o.is_deprecated === true || o.is_sunset === true || o.is_retired === true));
  const strAt = (tbl, raw) => (typeof raw === "number" ? (raw >= 0 && raw < tbl.length ? String(tbl[raw] ?? "") : "") : (typeof raw === "string" ? raw : ""));
  const idxOf = (tbl, raw) => (typeof raw === "number" && raw >= 0 && raw < tbl.length ? raw : -1);
  const valAt = (row, ci) => (ci >= 0 && ci < row.length && row[ci] !== undefined ? row[ci] : null);
  const finOrNull = (v) => (typeof v === "number" ? (Number.isFinite(v) ? v : null) : (typeof v === "string" && v.trim() !== "" && Number.isFinite(Number(v)) ? Number(v) : null));
  const round6OrNull = (v) => { const n = finOrNull(v); return n === null ? null : (Math.round(n * 1e6) / 1e6 || 0); };
  const pad2 = (v) => (v < 10 ? "0" + v : String(v));

  function isIndividualMode(data) {
    return Boolean(data && data.scatter_mode === "individual" && Array.isArray(data.scatter_runs) && data.scatter_tables && typeof data.scatter_tables === "object");
  }

  function indexRows(list, keyFn, valFn) {
    const map = new Map();
    if (!Array.isArray(list)) return map;
    for (let i = 0; i < list.length; i += 1) {
      const it = list[i];
      if (!it || typeof it !== "object") continue;
      const k = String(keyFn(it) ?? "");
      if (k && !map.has(k)) map.set(k, valFn(it, k));
    }
    return map;
  }

  const mKey = (m) => m.key ?? m.model_key ?? m.id ?? m.m ?? "", mLbl = (m, k) => String(m.label || m.model_label || m.name || k);
  const pKey = (p) => p.key ?? p.project_id ?? p.id ?? p.p ?? "", pLbl = (p, k) => String(p.label || p.project_name || p.name || k);
  const sKey = (s) => s.key ?? s.conversation_id ?? s.session_id ?? s.id ?? s.cid ?? "", sLbl = (s, k) => String(s.label || s.title || s.short_id || k.slice(0, 8));
  const listSig = (list, keyFn, valFn) => {
    if (!Array.isArray(list) || !list.length) return "0";
    let s = String(list.length);
    for (let i = 0; i < list.length; i += 1) { const it = list[i]; if (it && typeof it === "object") s += "|" + String(keyFn(it) ?? "") + ":" + valFn(it); }
    return s;
  };
  const buildMetaSig = (d) => listSig(d.by_model, mKey, (m) => mLbl(m, "") + ":" + (isDepRow(m) ? 1 : 0)) + "#" + listSig(d.by_project, pKey, (p) => pLbl(p, "")) + "#" + listSig(d.by_session, sKey, (s) => sLbl(s, ""));
  const buildLookupMaps = (d) => ({
    byModel: indexRows(d.by_model, mKey, (m, k) => ({ ml: mLbl(m, k), dep: isDepRow(m) })),
    byProj: indexRows(d.by_project, pKey, pLbl),
    bySess: indexRows(d.by_session, sKey, sLbl),
  });

  function buildColIndex(cols) {
    const c = {};
    for (let i = 0; i < cols.length; i += 1) c[cols[i]] = i;
    const g = (k) => (Object.hasOwn(c, k) ? c[k] : -1);
    return { r: g("r"), m: g("m"), e: g("e"), b: g("b"), ts: g("ts"), st: g("st"), sps: g("sps"), dm: g("dm"), rw: g("rw"), fp: g("fp"), sv: g("sv"), sf: g("sf"), rl: g("rl"), fs: g("fs"), eo: g("eo"), ch: g("ch"), tk: g("tk"), p: g("p"), c: g("c"), mn: g("mn"), cu: g("cu"), cs: g("cs") };
  }

  function applyMeta(entry, data, metaSig) {
    const { byModel, byProj, bySess } = buildLookupMaps(data), { tblM, tblP, tblC, baseRows, mIdx, pIdx, cIdx } = entry;
    const mTbl = tblM.map((mk) => byModel.get(String(mk ?? "")) || null);
    const pTbl = tblP.map((pk) => { const s = String(pk ?? ""); return byProj.get(s) || s; });
    const sTbl = tblC.map((ck) => { const s = String(ck ?? ""); return bySess.get(s) || (s ? s.slice(0, 8) : ""); });
    const rows = new Array(baseRows.length); let changed = false;
    for (let i = 0; i < baseRows.length; i += 1) {
      const b = baseRows[i], mi = mIdx[i], pi = pIdx[i], ci = cIdx[i];
      const mInfo = mi >= 0 ? mTbl[mi] : (byModel.get(b.m) || null), ml = mInfo ? mInfo.ml : b.m, dep = Boolean(mInfo && mInfo.dep);
      const pl = pi >= 0 ? pTbl[pi] : (byProj.get(b.p) || b.p), sl = ci >= 0 ? sTbl[ci] : (bySess.get(b.cid) || (b.cid ? b.cid.slice(0, 8) : ""));
      if (ml !== b.ml || dep !== b.dep || pl !== b.pl || sl !== b.sl) { rows[i] = Object.assign({}, b, { ml, dep, pl, sl }); changed = true; }
      else rows[i] = b;
    }
    entry.byModel = byModel; entry.byProj = byProj; entry.bySess = bySess; entry.metaSig = metaSig; entry.rows = changed ? rows : baseRows;
  }

  function decodeCached(data) {
    const colsRef = Array.isArray(data.scatter_cols) ? data.scatter_cols : SCATTER_COLS;
    const raw = data.scatter_runs, tables = data.scatter_tables;
    const tblR = Array.isArray(tables.r) ? tables.r : [], tblM = Array.isArray(tables.m) ? tables.m : [];
    const tblP = Array.isArray(tables.p) ? tables.p : [], tblC = Array.isArray(tables.c) ? tables.c : [];
    let entry = UNPACK_CACHE.get(raw);
    if (!entry || entry.runsLen !== raw.length || entry.tablesRef !== tables || entry.colsRef !== colsRef || entry.rLen !== tblR.length || entry.mLen !== tblM.length || entry.pLen !== tblP.length || entry.cLen !== tblC.length) {
      const ci = buildColIndex(colsRef), n = raw.length, baseRows = new Array(n);
      const rIdx = new Int32Array(n), mIdx = new Int32Array(n), pIdx = new Int32Array(n), cIdx = new Int32Array(n);
      let outLen = 0;
      for (let i = 0; i < n; i += 1) {
        const t = raw[i]; if (!Array.isArray(t)) continue;
        const rr = ci.r >= 0 ? t[ci.r] : -1, mm = ci.m >= 0 ? t[ci.m] : -1, pp = ci.p >= 0 ? t[ci.p] : -1, cc = ci.c >= 0 ? t[ci.c] : -1;
        const r = strAt(tblR, rr), m = strAt(tblM, mm), p = strAt(tblP, pp), cid = strAt(tblC, cc);
        const rawB = ci.b >= 0 ? t[ci.b] : 2, rawE = ci.e >= 0 ? t[ci.e] : "";
        rIdx[outLen] = idxOf(tblR, rr); mIdx[outLen] = idxOf(tblM, mm); pIdx[outLen] = idxOf(tblP, pp); cIdx[outLen] = idxOf(tblC, cc);
        const cu = finOrNull(valAt(t, ci.cu)), cs = finOrNull(valAt(t, ci.cs));
        baseRows[outLen] = {
          id: "run:" + outLen, r, m, ml: m, e: rawE == null ? "" : String(rawE),
          b: typeof rawB === "string" ? (rawB || "older") : (BUCKET_NAMES[rawB] || "older"),
          ts: valAt(t, ci.ts), st: valAt(t, ci.st), sps: valAt(t, ci.sps), dm: valAt(t, ci.dm),
          rw: valAt(t, ci.rw), fp: valAt(t, ci.fp), sv: valAt(t, ci.sv), sf: Boolean(ci.sf >= 0 && t[ci.sf]),
          rl: valAt(t, ci.rl), fs: valAt(t, ci.fs), eo: valAt(t, ci.eo), ch: valAt(t, ci.ch), tk: valAt(t, ci.tk),
          p, pl: p, cid, sl: cid ? cid.slice(0, 8) : "", n: 1, dep: false, mn: ci.mn >= 0 && t[ci.mn] ? 1 : 0,
          cu, costUsd: cu, cs, cacheSavedUsd: cs,
        };
        outLen += 1;
      }
      baseRows.length = outLen;
      entry = { runsLen: raw.length, tablesRef: tables, colsRef, rLen: tblR.length, mLen: tblM.length, pLen: tblP.length, cLen: tblC.length, tblR, tblM, tblP, tblC, baseRows, rIdx, mIdx, pIdx, cIdx, metaSig: "", rows: baseRows, byModel: null, byProj: null, bySess: null };
      UNPACK_CACHE.set(raw, entry);
    }
    const metaSig = buildMetaSig(data);
    if (entry.metaSig !== metaSig || !entry.byModel) applyMeta(entry, data, metaSig);
    return entry;
  }

  function buildBadSets(entry, hasBad, checkDepKey, isDepModel, includeDepRole, depRoleMap) {
    const badM = new Set(), badR = new Set();
    if (!hasBad && !checkDepKey && !isDepModel) return { badM, badR };
    for (let i = 0; i < entry.tblM.length; i += 1) {
      const mk = String(entry.tblM[i] ?? ""), mInfo = entry.byModel.get(mk);
      if ((mInfo && mInfo.dep) || (checkDepKey && checkDepKey(mk)) || (isDepModel && isDepModel(mk))) badM.add(i);
    }
    if (includeDepRole && depRoleMap) {
      for (let i = 0; i < entry.tblR.length; i += 1) { if (depRoleMap.has(normKey(entry.tblR[i]))) badR.add(i); }
    }
    return { badM, badR };
  }

  function legacyRuns(data, view) {
    if (view === "models" && Array.isArray(data.model_runs)) return data.model_runs;
    if (view === "projects" && Array.isArray(data.project_runs)) return data.project_runs;
    if (view === "sessions" && Array.isArray(data.session_runs)) return data.session_runs;
    return Array.isArray(data.runs) ? data.runs : [];
  }

  function unpackScatterRuns(data, view, opts) {
    if (!data || typeof data !== "object") return [];
    const v = typeof view === "string" ? view : "subagents";
    if (!isIndividualMode(data)) return legacyRuns(data, v);
    const o = opts && typeof opts === "object" ? opts : {};
    const entry = decodeCached(data), rows = entry.rows, len = rows.length;
    const isDepModel = typeof o.isDepModel === "function" ? o.isDepModel : null;
    const depFilter = o.depFilter || data._hideDepCtx || null, hasBad = Boolean(depFilter && v === "models");
    const checkDepKey = depFilter && typeof depFilter.isDepKey === "function" ? depFilter.isDepKey : null;
    const includeDepRole = hasBad && (depFilter.includeDepRole !== undefined ? Boolean(depFilter.includeDepRole) : v === "subagents");
    const depRoleMap = includeDepRole && depFilter.depRoleMap && typeof depFilter.depRoleMap.has === "function" ? depFilter.depRoleMap : null;
    const pk = v === "projects" ? o.plotCohortKeys : null;
    const allowProj = pk instanceof Set && pk.size ? pk : (Array.isArray(pk) && pk.length ? new Set(pk.map(String)) : null);
    const targetPid = v === "sessions" && o.targetPid ? String(o.targetPid) : "";
    if (v === "models" && !hasBad && !isDepModel) return rows;

    const { badM, badR } = buildBadSets(entry, hasBad, checkDepKey, isDepModel, includeDepRole, depRoleMap);
    const out = [], rIdx = entry.rIdx, mIdx = entry.mIdx;
    for (let i = 0; i < len; i += 1) {
      const row = rows[i];
      if (v === "subagents" && row.mn !== 0) continue;
      if (v === "sessions" && (!row.cid || (targetPid && row.p !== targetPid))) continue;
      if (allowProj && !allowProj.has(row.p)) continue;
      const mi = mIdx[i], ri = rIdx[i];
      const isDepM = mi >= 0 ? badM.has(mi) : Boolean(row.dep || (checkDepKey && checkDepKey(row.m)) || (isDepModel && isDepModel(row.m)));
      if (hasBad && (isDepM || (depRoleMap && (ri >= 0 ? badR.has(ri) : depRoleMap.has(normKey(row.r)))))) continue;
      out.push(!hasBad && !row.dep && isDepM ? Object.assign({}, row, { dep: true }) : row);
    }
    return out;
  }

  function packIndividualRuns(runObjs, cap) {
    const lim = Number.isFinite(Number(cap)) && Number(cap) > 0 ? Math.max(1, Math.round(Number(cap))) : DEFAULT_CAP;
    const valid = Array.isArray(runObjs) ? runObjs.filter((x) => x && typeof x === "object") : [];
    valid.sort((a, b) => (Number(b.ts) || 0) - (Number(a.ts) || 0));
    const chosen = valid.length > lim ? valid.slice(0, lim) : valid;
    const tblR = [], tblM = [], tblP = [], tblC = [];
    const mapR = new Map(), mapM = new Map(), mapP = new Map(), mapC = new Map();
    const intern = (val, tbl, map, allowEmpty) => {
      const s = val == null ? "" : String(val);
      if (!s && !allowEmpty) return -1;
      if (map.has(s)) return map.get(s);
      const idx = tbl.length; tbl.push(s); map.set(s, idx); return idx;
    };
    const pv = (v) => (v === undefined ? null : v), scatterRuns = new Array(chosen.length);
    for (let i = 0; i < chosen.length; i += 1) {
      const o = chosen[i];
      const b = typeof o.b === "number" && o.b >= 0 && o.b <= 2 ? o.b : (Object.hasOwn(BUCKET_CODES, o.b) ? BUCKET_CODES[o.b] : 2);
      const mn = o.mn != null ? (o.mn ? 1 : 0) : (o._main ? 1 : 0);
      const cu = round6OrNull(o.cu ?? o.costUsd), cs = round6OrNull(o.cs ?? o.cacheSavedUsd);
      scatterRuns[i] = [intern(o.r, tblR, mapR, true), intern(o.m, tblM, mapM, true), o.e == null ? "" : String(o.e), b, pv(o.ts), pv(o.st), pv(o.sps), pv(o.dm), pv(o.rw), pv(o.fp), pv(o.sv), o.sf ? 1 : 0, pv(o.rl), pv(o.fs), pv(o.eo), pv(o.ch), pv(o.tk), intern(o.p, tblP, mapP, true), intern(o.cid, tblC, mapC, false), mn, cu, cs];
    }
    return { scatter_mode: "individual", scatter_cap: lim, scatter_tables: { r: tblR, m: tblM, p: tblP, c: tblC }, scatter_cols: SCATTER_COLS.slice(), scatter_runs: scatterRuns };
  }

  function formatRunTimestamp(tsSec) {
    const n = typeof tsSec === "number" ? tsSec : (tsSec != null && tsSec !== "" && typeof tsSec !== "boolean" ? Number(tsSec) : NaN);
    if (!Number.isFinite(n) || n <= 0) return "";
    const dt = new Date(n * 1000);
    if (!Number.isFinite(dt.getTime())) return "";
    if (cachedDtf === undefined) {
      try {
        cachedDtf = typeof Intl !== "undefined" && typeof Intl.DateTimeFormat === "function"
          ? new Intl.DateTimeFormat(undefined, { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit", hour12: false })
          : null;
      } catch (_err) { cachedDtf = null; }
    }
    if (cachedDtf) {
      try { const out = cachedDtf.format(dt); if (out) return out.replace(/\b24:/, "00:"); } catch (_err) {}
    }
    return MONTHS[dt.getUTCMonth()] + " " + dt.getUTCDate() + ", " + pad2(dt.getUTCHours()) + ":" + pad2(dt.getUTCMinutes());
  }

  function findMarkTarget(target) {
    if (!target) return null;
    if (typeof target.closest === "function") return target.closest(MARK_SEL);
    let cur = target;
    while (cur && typeof cur.getAttribute === "function") {
      if (cur.getAttribute("data-speed-idx") != null || cur.getAttribute("data-speed-pop-id") != null) return cur;
      cur = cur.parentNode || null;
    }
    return null;
  }

  function bindDelegatedPlotMarks(svg, hostEl, resolveEntryFn, opts, token) {
    if (!svg || typeof svg.addEventListener !== "function" || !hostEl || typeof resolveEntryFn !== "function") return;
    const o = opts && typeof opts === "object" ? opts : {};
    const open = (ev, targetEl) => {
      if (!targetEl || hostEl._speedRenderToken !== token) return;
      const entry = resolveEntryFn(targetEl);
      if (!entry) return;
      if (ev && typeof ev.stopPropagation === "function") ev.stopPropagation();
      const isRing = entry.kind === "effort" || entry.kind === "cohort";
      if (isRing && typeof o.onRingSolo === "function" && entry.soloTarget && entry.soloTarget !== o.soloKey && !(ev && (ev.altKey || ev.shiftKey))) {
        o.onRingSolo(entry.soloTarget);
        return;
      }
      if (typeof o.onOpenPopover === "function") o.onOpenPopover(entry.id, entry);
      if (hostEl._speedRenderToken === token && typeof o.mountPopover === "function") o.mountPopover(hostEl, entry, o);
    };
    svg.addEventListener("click", (ev) => { open(ev, findMarkTarget(ev && ev.target)); });
    svg.addEventListener("keydown", (ev) => {
      if (!ev || (ev.key !== "Enter" && ev.key !== " ")) return;
      const targetEl = findMarkTarget(ev.target);
      if (!targetEl || hostEl._speedRenderToken !== token) return;
      if (typeof ev.preventDefault === "function") ev.preventDefault();
      open(ev, targetEl);
    });
  }

  const api = { SCATTER_COLS, BUCKET_NAMES, BUCKET_CODES, isIndividualMode, unpackScatterRuns, packIndividualRuns, formatRunTimestamp, bindDelegatedPlotMarks };
  root.V9SpeedRuns = api;
  V9.SpeedRuns = api;
})(typeof window !== "undefined" ? window : globalThis);
