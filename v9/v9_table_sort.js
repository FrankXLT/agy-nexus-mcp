/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 — Multi-Column Analytics Table Sorting, Age Parsing & Accessible Headers */
(() => {
  const V9 = (window.AgyV9 = window.AgyV9 || {});
  const collator = new Intl.Collator(undefined, { numeric: true, sensitivity: "base" });

  const DEFAULT_SORTS = {
    projects: { key: "tokens", dir: "desc" },
    sessions: { key: "tokens", dir: "desc" },
    models: { key: "tokens", dir: "desc" },
    subagents: { key: "tokens", dir: "desc" },
    model_breakdown: { key: "tokens", dir: "desc" },
    daily_cost_models: { key: "tokens", dir: "desc" },
    billing_models: { key: "tokens", dir: "desc" },
  };

  function resolveDefaultSort(tableId) {
    if (DEFAULT_SORTS[tableId]) return DEFAULT_SORTS[tableId];
    const base = String(tableId || "").replace(/^opp_/, "");
    return DEFAULT_SORTS[base] || null;
  }

  function ensureSortState() {
    const st = (V9.state = V9.state || {});
    if (!st.tableSort || typeof st.tableSort !== "object") st.tableSort = {};
    for (const [tid, def] of Object.entries(DEFAULT_SORTS)) {
      if (!st.tableSort[tid]) st.tableSort[tid] = { key: def.key, dir: def.dir };
    }
    return st.tableSort;
  }

  function getSort(tableId) {
    const map = ensureSortState();
    return map[tableId] || resolveDefaultSort(tableId) || { key: "steps", dir: "desc" };
  }

  function setSort(tableId, colKey, defaultDir) {
    const map = ensureSortState();
    const base = map[tableId] || resolveDefaultSort(tableId);
    const cur = base ? { key: base.key, dir: base.dir } : { key: colKey, dir: "desc" };
    if (cur.key === colKey) {
      cur.dir = cur.dir === "asc" ? "desc" : "asc";
    } else {
      cur.key = colKey;
      cur.dir = defaultDir === "asc" ? "asc" : "desc";
    }
    map[tableId] = cur;
    return cur;
  }

  function parseRelativeAgeSeconds(raw) {
    const s = String(raw || "").trim().toLowerCase();
    if (!s) return null;
    if (s === "just now" || s === "now") return 0;
    const m = /(\d+(?:\.\d+)?)\s*(s|sec|secs|m|min|mins|h|hr|hrs|d|day|days|w|wk|wks|mo|y)\b/.exec(s);
    if (!m) return null;
    const n = Number(m[1]);
    const u = m[2];
    if (!Number.isFinite(n)) return null;
    if (u.startsWith("s")) return n;
    if (u === "mo") return n * 2592000;
    if (u.startsWith("m")) return n * 60;
    if (u.startsWith("h")) return n * 3600;
    if (u.startsWith("d")) return n * 86400;
    if (u.startsWith("w")) return n * 604800;
    if (u === "y") return n * 31536000;
    return null;
  }

  function formatAgeFromTs(ts) {
    const t = Number(ts || 0);
    if (!Number.isFinite(t) || t <= 0) return "";
    const diff = Math.max(0, Math.floor(Date.now() / 1000 - t));
    if (diff < 60) return `${diff}s ago`;
    if (diff < 3600) return `${Math.floor(diff / 60)}m ago`;
    if (diff < 86400) return `${Math.floor(diff / 3600)}h ago`;
    return `${Math.floor(diff / 86400)}d ago`;
  }

  function recencyEpoch(item, nowRef) {
    if (!item || typeof item !== "object") return 0;
    const rawTs = Number(item.last_updated_ts || 0);
    if (Number.isFinite(rawTs) && rawTs > 0) return rawTs;
    if (item.last_updated) {
      const ms = Date.parse(item.last_updated);
      if (Number.isFinite(ms) && ms > 0) return ms / 1000;
    }
    if (Array.isArray(item.sessions) && item.sessions.length) {
      let best = 0;
      for (const s of item.sessions) {
        const stTs = recencyEpoch(s, nowRef);
        if (stTs > best) best = stTs;
      }
      if (best > 0) return best;
    }
    const ageSec = parseRelativeAgeSeconds(item.relative_age);
    if (ageSec != null) return Math.max(1, (nowRef || Date.now() / 1000) - ageSec);
    return 0;
  }

  function getAgeLabel(item) {
    if (!item || typeof item !== "object") return "—";
    if (item.relative_age) return String(item.relative_age);
    const ts = recencyEpoch(item, Date.now() / 1000);
    return formatAgeFromTs(ts) || "recent";
  }

  function statusRank(item) {
    const st = String((item && item.status) || "").trim().toUpperCase();
    if (st === "STALLED_WAITING_APPROVAL") return 5;
    if ((item && item.is_running) || st === "RUNNING") return 4;
    if (st === "IDLE" || !st) return 3;
    if (st === "COMPLETED") return 2;
    if (st === "RETIRED") return 1;
    return 0;
  }

  const optNum = (v) => (v != null && v !== "" && typeof v !== "boolean" && !Array.isArray(v) && Number.isFinite(Number(v)) ? Number(v) : null);

  function pickDeepNum(item, keys) {
    if (!item || typeof item !== "object") return null;
    const srcs = [item, item.m, item.p, item.s, item.item, item.raw];
    for (const src of srcs) {
      if (!src || typeof src !== "object") continue;
      for (const k of keys) {
        const n = optNum(src[k]);
        if (n != null) return n;
      }
    }
    return null;
  }

  function pickDeepStr(item, keys) {
    if (!item || typeof item !== "object") return "";
    const srcs = [item, item.m, item.p, item.s, item.item, item.raw];
    for (const src of srcs) {
      if (!src || typeof src !== "object") continue;
      for (const k of keys) {
        const v = src[k];
        if (v != null && String(v).trim() !== "") return String(v).trim();
      }
    }
    return "";
  }

  const tokVal = (r) => pickDeepNum(r, ["tokens", "total_tokens", "window_tokens", "est_tokens", "token_count", "tok"]);
  const stepVal = (r) => pickDeepNum(r, ["steps", "total_steps", "window_steps", "step_count"]);

  function tokPerStepVal(item) {
    const s = stepVal(item);
    if (s != null && s <= 0) return null;
    const explicit = pickDeepNum(item, ["tok_per_step", "tokPerStep", "tokens_per_step"]);
    if (explicit != null && explicit > 0) return explicit;
    const t = tokVal(item);
    return t != null && s != null && s > 0 && t > 0 ? t / s : null;
  }

  function inputTokensVal(item) {
    const direct = pickDeepNum(item, ["input_tokens", "total_input_tokens"]);
    if (direct != null) return direct;
    const u = pickDeepNum(item, ["uncached_input_tokens"]);
    const c = pickDeepNum(item, ["cached_input_tokens"]);
    return u != null || c != null ? (u || 0) + (c || 0) : 0;
  }

  function avgStepsVal(item) {
    const avg = pickDeepNum(item, ["avg_steps", "avgSteps", "avg_steps_per_run", "steps_per_run"]);
    if (avg != null && avg > 0) return avg;
    const runs = pickDeepNum(item, ["runs", "calls"]) || 0;
    const st = stepVal(item) || 0;
    return runs > 0 ? st / runs : null;
  }

  function effortRank(item) {
    const ch = pickDeepStr(item, ["effort", "effort_tier", "tier"]).toUpperCase().charAt(0);
    if (ch === "H") return 3;
    if (ch === "M") return 2;
    if (ch === "L") return 1;
    return 0;
  }

  function ageVal(item) {
    const direct = pickDeepNum(item, ["age_ts", "ageTs", "last_updated_ts"]);
    if (direct != null && direct > 0) return direct;
    return recencyEpoch((item && (item.p || item.s || item.raw)) || item, Date.now() / 1000);
  }

  function sessionsVal(item) {
    const cnt = pickDeepNum(item, ["actSess", "active_sessions_count", "total_sessions", "sessions"]);
    if (cnt != null) return cnt;
    if (item && (item.rank != null || item.status != null || item.is_running != null || item.s?.status != null || item.s?.is_running != null)) {
      return item.rank != null ? Number(item.rank || 0) : statusRank((item && item.s) || item);
    }
    return Array.isArray(item?.sessions) ? item.sessions.length : 0;
  }

  function shareVal(item) {
    const pct = pickDeepNum(item, ["cost_share_pct", "actualPct", "share_pct", "sharePct", "pct"]);
    const tPct = pickDeepNum(item, ["tokens_pct", "tokens_share_pct", "token_pct"]);
    const sPct = pickDeepNum(item, ["steps_pct", "steps_share_pct"]);
    const base = pct != null ? pct : ((tPct || 0) + (sPct || 0));
    const tie = pickDeepNum(item, ["market_value_usd", "market_usd", "tokens", "window_tokens", "steps", "window_steps", "calls", "actual_calls"]) || 0;
    const normTie = tie > 0 ? tie / (tie + 1e6) : 0;
    return Math.round(base * 1e4) + normTie;
  }

  function cacheHitPctVal(r) {
    if (!r || typeof r !== "object" || r.has_real_cache_telemetry === false) return null;
    for (const src of [r, r.m, r.p, r.s, r.item, r.raw]) {
      if (!src || typeof src !== "object" || src.has_real_cache_telemetry !== true) continue;
      for (const k of ["cache_hit_pct", "cached_pct", "cache_pct"]) {
        const n = optNum(src[k]);
        if (n != null) return n;
      }
    }
    return null;
  }

  const LABEL_KEYS = ["label", "display_name", "name", "title", "model_label", "project_name", "role", "model_key", "subagent_key", "project_id", "session_id", "id"];
  const DEFAULT_EXTRACTORS = {
    label: { type: "text", get: (r) => pickDeepStr(r, LABEL_KEYS) },
    name: { type: "text", get: (r) => pickDeepStr(r, LABEL_KEYS) },
    model: { type: "text", get: (r) => pickDeepStr(r, ["model_label", "dominant_model_label", "dominant_model", "dominant_model_key", ...LABEL_KEYS]) },
    dominant_model: { type: "text", get: (r) => pickDeepStr(r, ["dominant_model_label", "dominant_model", "dominant_model_key", "model_label", "model", "model_key"]) },
    effort: effortRank,
    share: shareVal,
    tokens: (r) => tokVal(r) ?? 0,
    total_tokens: (r) => tokVal(r) ?? 0,
    tokens_pct: (r) => pickDeepNum(r, ["tokens_pct", "token_share_pct", "tokens_share_pct", "token_pct"]) ?? 0,
    steps: (r) => stepVal(r) ?? 0,
    steps_pct: (r) => pickDeepNum(r, ["steps_pct", "actual_pct", "steps_share_pct"]) ?? 0,
    tok_per_step: tokPerStepVal,
    input_tokens: inputTokensVal,
    output_tokens: (r) => pickDeepNum(r, ["output_tokens"]) ?? 0,
    cached_input_tokens: (r) => pickDeepNum(r, ["cached_input_tokens", "cached_tokens"]) ?? 0,
    rate: (r) => pickDeepNum(r, ["input_usd_per_1m", "rate", "usd_per_1m"]) ?? 0,
    cache_hit_pct: cacheHitPctVal,
    calls: (r) => pickDeepNum(r, ["calls", "actual_calls", "call_count", "tool_calls", "window_tool_calls", "runs"]) ?? 0,
    runs: (r) => pickDeepNum(r, ["runs", "calls", "actual_calls", "call_count"]) ?? 0,
    errors: (r) => pickDeepNum(r, ["errors", "error_count", "failed_tool_steps", "errCnt"]) ?? 0,
    market_value_usd: (r) => pickDeepNum(r, ["market_value_usd", "market_usd", "value_usd", "api_retail_value_usd", "api_retail_usd", "ide_retail_usd"]) ?? 0,
    market: (r) => pickDeepNum(r, ["market_value_usd", "market_usd", "value_usd", "api_retail_value_usd", "api_retail_usd", "ide_retail_usd"]) ?? 0,
    direct_api_usd: (r) => pickDeepNum(r, ["direct_api_usd", "direct_usd", "api_cost_usd", "cost_usd"]) ?? 0,
    direct: (r) => pickDeepNum(r, ["direct_api_usd", "direct_usd", "api_cost_usd", "cost_usd"]) ?? 0,
    cost: (r) => pickDeepNum(r, ["direct_api_usd", "direct_usd", "api_cost_usd", "cost_usd"]) ?? 0,
    age: ageVal,
    relative_age: ageVal,
    status: (r) => (r && r.rank != null ? Number(r.rank || 0) : statusRank((r && r.s) || r)),
    sessions: sessionsVal,
    avg_steps: avgStepsVal,
    steps_per_run: avgStepsVal,
  };

  const TABLE_EXTRACTORS = {
    models: DEFAULT_EXTRACTORS,
    subagents: DEFAULT_EXTRACTORS,
    projects: DEFAULT_EXTRACTORS,
    sessions: DEFAULT_EXTRACTORS,
    model_breakdown: DEFAULT_EXTRACTORS,
    daily_cost_models: DEFAULT_EXTRACTORS,
    billing_models: DEFAULT_EXTRACTORS,
  };

  function getExtractors(tableId) {
    const base = String(tableId || "").replace(/^opp_/, "");
    return TABLE_EXTRACTORS[tableId] || TABLE_EXTRACTORS[base] || DEFAULT_EXTRACTORS;
  }

  function sortItems(items, tableId, extractorMap) {
    const list = Array.isArray(items) ? items.slice() : [];
    const cur = getSort(tableId);
    const tableFallback = getExtractors(tableId);
    const spec = (extractorMap && extractorMap[cur.key]) || (tableFallback && tableFallback[cur.key]) || {};
    const getVal = typeof spec === "function" ? spec : spec.get;
    if (typeof getVal !== "function") return list;
    const isText = spec.type === "text";
    const factor = cur.dir === "asc" ? 1 : -1;
    const indexed = list.map((item, idx) => ({ item, idx, val: getVal(item) }));
    indexed.sort((a, b) => {
      let cmp = 0;
      if (isText) {
        cmp = collator.compare(String(a.val || ""), String(b.val || ""));
      } else {
        const aBlank = a.val == null || a.val === "" || typeof a.val === "boolean" || Array.isArray(a.val);
        const bBlank = b.val == null || b.val === "" || typeof b.val === "boolean" || Array.isArray(b.val);
        const na = aBlank ? NaN : Number(a.val);
        const nb = bBlank ? NaN : Number(b.val);
        const aMiss = !Number.isFinite(na);
        const bMiss = !Number.isFinite(nb);
        if (aMiss !== bMiss) return aMiss ? 1 : -1;
        cmp = aMiss ? 0 : (na < nb ? -1 : (na > nb ? 1 : 0));
      }
      if (cmp !== 0) return cmp * factor;
      return a.idx - b.idx;
    });
    return indexed.map((entry) => entry.item);
  }

  function thHtml(tableId, colKey, label, opts, extraHtml) {
    const o = opts && typeof opts === "object" ? opts : {};
    const cur = getSort(tableId);
    const isActive = cur.key === colKey;
    const ariaSort = isActive ? (cur.dir === "asc" ? "ascending" : "descending") : "";
    const defDir = o.defaultDir || (o.type === "text" ? "asc" : "desc");
    const clsAttr = o.cls ? ` class="${V9.escHtml(o.cls)}"` : "";
    const ariaAttr = ariaSort ? ` aria-sort="${ariaSort}"` : "";
    const labelHtml = o.rawLabel ? label : V9.escHtml(label);
    const rawExtra = typeof o.extraHtml === "string"
      ? o.extraHtml
      : (typeof o.scaleHtml === "string" ? o.scaleHtml : (typeof extraHtml === "string" ? extraHtml : ""));
    const scaleHtml = !rawExtra && o.scale ? `<span class="v9-th-scale">${V9.escHtml(o.scale)}</span>` : "";
    const innerExtra = rawExtra || scaleHtml;
    return `<th scope="col"${clsAttr}${ariaAttr}><button type="button" class="v9-th-sort" data-sort-table="${V9.escHtml(tableId)}" data-sort-key="${V9.escHtml(colKey)}" data-default-dir="${V9.escHtml(defDir)}"><span class="v9-th-lbl">${labelHtml}</span>${innerExtra}<svg class="v9-sort-ind" width="10" height="10" viewBox="0 0 12 12" fill="none" aria-hidden="true"><path class="v9-sort-up" d="M3 4.8L6 2L9 4.8" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/><path class="v9-sort-dn" d="M3 7.2L6 10L9 7.2" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/></svg></button></th>`;
  }

  function syncTheadSort(thead, tableId) {
    if (!thead) return;
    const cur = getSort(tableId);
    thead.querySelectorAll("th").forEach((th) => {
      const btn = th.querySelector(`[data-sort-table="${tableId}"]`);
      if (!btn) return;
      const key = btn.getAttribute("data-sort-key");
      if (key === cur.key) th.setAttribute("aria-sort", cur.dir === "asc" ? "ascending" : "descending");
      else th.removeAttribute("aria-sort");
    });
  }

  function announceSort(label, dir, rowCount) {
    const el = document.getElementById("v9SortStatus");
    if (!el) return;
    const dirWord = dir === "asc" ? "ascending" : "descending";
    el.textContent = `Sorted by ${String(label || "").replace(/\s+/g, " ").trim()}, ${dirWord}${rowCount != null ? `, ${rowCount} rows` : ""}`;
  }

  const sortHandlers = new WeakMap();

  function bindSortHeaders(root, tableId, onSort, rowCountFn) {
    if (!root) return;
    sortHandlers.set(root, { tableId, onSort, rowCountFn });
    if (root.dataset.v9SortBound === tableId) return;
    root.dataset.v9SortBound = tableId;
    root.addEventListener("click", (ev) => {
      const reg = sortHandlers.get(root);
      if (!reg) return;
      const tgt = ev.target && ev.target.nodeType === 3 ? ev.target.parentElement : ev.target;
      let btn = tgt && tgt.closest ? tgt.closest(`button[data-sort-table="${reg.tableId}"]`) : null;
      if (!btn && tgt && tgt.closest) {
        const scaleEl = tgt.closest(".v9-th-scale");
        const th = scaleEl && scaleEl.closest ? scaleEl.closest("th") : null;
        if (th && root.contains(th)) btn = th.querySelector(`button[data-sort-table="${reg.tableId}"]`);
      }
      if (!btn || !root.contains(btn)) return;
      ev.stopPropagation();
      const key = btn.getAttribute("data-sort-key") || "";
      const defDir = btn.getAttribute("data-default-dir") || "desc";
      const next = setSort(reg.tableId, key, defDir);
      const lbl = btn.querySelector(".v9-th-lbl")?.textContent || key;
      if (typeof reg.onSort === "function") reg.onSort(next, key);
      const count = typeof reg.rowCountFn === "function" ? reg.rowCountFn() : null;
      announceSort(lbl, next.dir, count);
    });
  }

  ensureSortState();
  V9.TableSort = {
    DEFAULT_SORTS,
    DEFAULT_EXTRACTORS,
    TABLE_EXTRACTORS,
    getExtractors,
    tokPerStepVal,
    getSort,
    setSort,
    parseRelativeAgeSeconds,
    recencyEpoch,
    getAgeLabel,
    statusRank,
    sortItems,
    thHtml,
    syncTheadSort,
    bindSortHeaders,
  };
})();
