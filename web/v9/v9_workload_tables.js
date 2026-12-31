/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 -- Unified Opposing-Caliper Model & Subagent Workload Tables */
(() => {
  const V9 = (window.AgyV9 = window.AgyV9 || {});
  const ESC_MAP = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" };
  const esc = (s) => (V9.escHtml ? V9.escHtml(s) : String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ESC_MAP[c]));
  const VALID_COL_RE = /^(#[0-9a-fA-F]{3,8}|var\(--[a-zA-Z0-9_-]+(?:\s*,\s*(?:#[0-9a-fA-F]{3,8}|var\(--[a-zA-Z0-9_-]+\)|rgba?\([0-9.,\s%]+\)|hsla?\([0-9.,\s%]+\)|(?:Canvas|CanvasText|GrayText|Highlight|HighlightText|LinkText|ButtonText)))?\)|rgba?\([0-9.,\s%]+\)|hsla?\([0-9.,\s%]+\)|(?:Canvas|CanvasText|GrayText|Highlight|HighlightText|LinkText|ButtonText))$/;
  const safeCol = (c) => (typeof c === "string" && VALID_COL_RE.test(c.trim()) ? c.trim() : "var(--accent-primary, #2563EB)");
  const fmtNum = (n) => (V9.fmtNum ? V9.fmtNum(n) : String(Math.round(Number(n || 0))));
  const safeErrCnt = (v) => { const n = Number(v); return Number.isFinite(n) && n > 0 ? n : 0; };
  const SUBAGENT_PRIMARY_CAP = 12;
  const getDepColor = (m, idx) => safeCol(V9.getDeprecatedModelColor ? V9.getDeprecatedModelColor(m, idx) : (V9.cssVar ? V9.cssVar("--v9-dep-0", "rgba(15, 23, 42, 0.26)") : "rgba(15, 23, 42, 0.26)"));
  const isModelDep = (m) => Boolean(m && (m.is_deprecated || m.deprecated || m.is_sunset || m.is_retired));
  const colAt = (i, m) => (isModelDep(m) ? getDepColor(m, i) : (m && typeof V9.getModelColor === "function" ? V9.getModelColor(m, m.vendor_family || m.pool_key || m.pool, false) : (V9.getSeriesColor ? V9.getSeriesColor(i) : "#2563EB")));

  const normModelLabel = (raw, fb = "") => {
    if (V9.UiShared && typeof V9.UiShared.normalizeModelLabel === "function") return V9.UiShared.normalizeModelLabel(raw) || fb;
    const src = raw && typeof raw === "object" ? (raw.label || raw.short_label || raw.model_key || raw.key || "") : raw;
    return String(src == null ? "" : src).replace(/\s*\((?:inherit|inherited)\)\s*/gi, " ").replace(/\s+/g, " ").trim() || fb;
  };

  const LEGACY_ROLE_MAP = {
    "argon-architect": "lead-architect", "flash-scout": "repo-scout", "flash-auditor": "test-auditor", "hydrogen-surgeon": "gemini-surgeon",
    "flash-surgeon": "gemini-surgeon", "neon-surgeon": "gemini-specialist", "argon-surgeon": "gemini-specialist", "claude-specialist": "partner-specialist",
    "pool-failover": "partner-backup", "carbon-sentinel": "primary-sentinel", "argon-sentinel": "secondary-sentinel", "claude-sentinel": "partner-sentinel",
  };
  const REGISTERED_ROLES = new Set([
    "lead-architect", "repo-scout", "test-auditor", "gemini-surgeon", "gemini-specialist",
    "rapid-prototyper", "partner-specialist", "partner-backup", "primary-sentinel", "secondary-sentinel", "partner-sentinel",
  ]);
  const resolveCanonicalRole = (raw) => {
    const k = String(raw == null ? "" : raw).trim().toLowerCase();
    return !k ? "" : (typeof V9.resolveCanonicalRole === "function" ? String(V9.resolveCanonicalRole(k) || k).trim().toLowerCase() : (LEGACY_ROLE_MAP[k] || k));
  };
  const isRegisteredRole = (item) => (item && item.is_registered !== undefined ? Boolean(item.is_registered) : REGISTERED_ROLES.has(resolveCanonicalRole(item && item.role)));
  const isBundleLive = (b) => Boolean(b && b.live !== false && (!b.period || (b.period.live !== false && Number(b.period.offset ?? 0) >= 0)));
  const ROLE_EFF = { "lead-architect": "H", "swarm-orchestrator": "M", "repo-scout": "M", "test-auditor": "L", "gemini-surgeon": "H", "rapid-prototyper": "H", "gemini-specialist": "M", "partner-specialist": "M", "partner-backup": "M", "primary-sentinel": "H", "secondary-sentinel": "H", "partner-sentinel": "H" };
  const normalizeEffort = (raw) => {
    const s = String(raw == null ? "" : raw).trim().toLowerCase();
    return (s === "h" || s === "high") ? "H" : ((s === "m" || s === "med" || s === "medium") ? "M" : ((s === "l" || s === "low") ? "L" : ""));
  };
  const roleEffort = (item) => (
    normalizeEffort(item?.effort)
    || normalizeEffort(item?.effort_tier)
    || normalizeEffort(item?.dominant_effort)
    || normalizeEffort(V9.SubagentShared?.getRoleEffort?.(item?.role))
    || ROLE_EFF[resolveCanonicalRole(item?.role)]
    || ""
  );

  function sumLayer(layerMap, key, fallback) {
    const arr = layerMap && layerMap[key];
    return Array.isArray(arr) && arr.length ? arr.reduce((acc, v) => acc + Number(v || 0), 0) : Number(fallback || 0);
  }
  const parOf = (n) => (n && (n.parentElement || n.parentNode)) || null;
  function moveInto(parent, child) {
    if (!parent || !child || typeof parent.appendChild !== "function") return;
    const old = parOf(child);
    if (old === parent && parent.children && parent.children[parent.children.length - 1] === child) return;
    if (old && typeof old.removeChild === "function") old.removeChild(child);
    parent.appendChild(child);
  }
  function mountModelCaretToggle(tbody) {
    const stack = document.getElementById("v9DailyStack"), toggle = document.getElementById("v9ModelCaretToggle");
    if (stack?.classList?.contains?.("is-wlu-unified") || toggle?.closest?.(".v9-wlu-bridge") || parOf(toggle)?.classList?.contains?.("v9-wlu-bridge")) return;
    const card = (tbody && tbody.closest && tbody.closest("#v9ModelCard")) || document.getElementById("v9ModelCard");
    const head = card && card.querySelector ? card.querySelector(".v9-card-head") : null;
    if (!head || typeof head.appendChild !== "function") return;
    const grp = head.querySelector ? head.querySelector(".v9-analytics-bar-grp") : null, subEl = document.getElementById("v9ModelPlotSub");
    if (grp && subEl && parOf(subEl) !== grp) moveInto(grp, subEl);
    if (toggle && (parOf(toggle) !== head || (head.children && head.children[head.children.length - 1] !== toggle))) moveInto(head, toggle);
  }
  function mountTableFooterLegend(tbody, legendId, html) {
    const el = legendId ? document.getElementById(legendId) : null;
    if (!el) return;
    el.innerHTML = html || "";
    const wrap = tbody && tbody.closest ? tbody.closest(".v9-table-scroll, .va-table-wrap") : null;
    const card = (tbody && tbody.closest && tbody.closest(".v9-card, .va-card, article")) || parOf(wrap) || null;
    if (card && parOf(el) === card) moveInto(card, el);
  }

  function sortOpposingRows(items, tableId, extraExtractors) {
    const TS = V9.TableSort;
    if (!TS) return items;
    if (TS.getSort) {
      const sk = TS.getSort(tableId).key;
      if (["delta", "pool", "rate", "cost", "clean", "efficiency", "edits_file"].includes(sk)) TS.setSort(tableId, "tokens", "desc");
    }
    return TS.sortItems(items, tableId, Object.assign({
      label: { type: "text", get: (e) => String(e.label || "") },
      name: { type: "text", get: (e) => String(e.label || "") },
      share: (e) => Math.max(Number(e.tokens_pct || 0), Number(e.steps_pct || 0)) * 1e6 + Number(e.tokens_pct || 0) * 1e3 + Number(e.steps_pct || 0),
      tokens: (e) => Number(e.tokens || 0),
      steps: (e) => Number(e.steps || 0),
      tokens_pct: (e) => Number(e.tokens_pct || 0),
      steps_pct: (e) => Number(e.steps_pct || 0),
      tok_per_step: (e) => { const st = Number(e.steps || 0), tk = Number(e.tokens || 0); return st > 0 && tk > 0 ? (e.tok_per_step != null && Number.isFinite(Number(e.tok_per_step)) && Number(e.tok_per_step) > 0 ? Number(e.tok_per_step) : tk / st) : null; },
      cache_hit_pct: (e) => (e.has_real_cache_telemetry === true && e.cache_hit_pct != null && e.cache_hit_pct !== "" && Number.isFinite(Number(e.cache_hit_pct)) ? Number(e.cache_hit_pct) : null),
      calls: (e) => Number(e.calls ?? e.runs ?? 0),
      runs: (e) => Number(e.runs ?? e.calls ?? 0),
      errors: (e) => Number(e.errors || 0),
    }, extraExtractors || {}));
  }

  function resolveUiSortState(tableId) {
    const s = V9.TableSort?.getSort ? V9.TableSort.getSort(tableId) : null;
    if (!s || !s.key) return { key: "tokens", dir: "desc" };
    let mapped = s.key === "name" ? "label" : s.key;
    if (mapped === "runs" && tableId === "models") mapped = "calls";
    else if (mapped === "calls" && tableId === "subagents") mapped = "runs";
    return { key: mapped, dir: s.dir === "asc" ? "asc" : "desc" };
  }

  function buildFallbackTableHtml(cfg) {
    const rows = Array.isArray(cfg.rows) ? cfg.rows : [], solo = String(cfg.soloKey || ""), exp = Boolean(cfg.expandedDeprecated);
    const active = [], dep = []; let preAgg = null;
    rows.forEach((r) => {
      if (!r || typeof r !== "object") return;
      if (r.isDeprecatedGroup) preAgg = r;
      else if (r.deprecated || r.is_deprecated) dep.push(r);
      else active.push(r);
    });
    const entityLbl = cfg.kind === "subagents" ? "Subagent" : (cfg.kind === "projects" ? "Project" : (cfg.kind === "sessions" ? "Session" : "Model"));
    const th = `<th scope="col" data-col="label" class="v9-opp-col-entity">${esc(entityLbl)}</th><th scope="col" data-col="tok_per_step" class="v9-tps-col-bar v9-col-tps">Tok / Step</th><th scope="col" data-col="tokens" class="num v9-num v9-opp-col-tokens">Tokens</th><th scope="col" data-col="steps" class="num v9-num v9-opp-col-steps">Steps</th><th scope="col" data-col="calls" class="num v9-num v9-col-prog-740">Calls</th><th scope="col" data-col="errors" class="num v9-num v9-col-prog-740">Errors</th>`;
    const rowHtml = (r, extra) => {
      const k = String(r.solo_key ?? r.key ?? ""), isSolo = solo && k === solo, cls = `v9-opp-row${extra || ""}${isSolo ? " is-soloed" : (solo ? " is-solo-muted" : "")}`;
      const tps = Number(r.steps || 0) > 0 ? fmtNum(Number(r.tokens || 0) / Number(r.steps)) : "\u2014";
      return `<tr class="${cls}" data-solo-key="${esc(k)}"><td data-col="label" class="v9-opp-col-entity"><span class="v9-swatch-dot" style="background:${esc(safeCol(r.color))}"></span>${esc(r.label || k)}</td><td data-col="tok_per_step" class="v9-tps-col-bar v9-col-tps">${tps}</td><td data-col="tokens" class="num v9-num v9-opp-col-tokens">${fmtNum(r.tokens)}</td><td data-col="steps" class="num v9-num v9-opp-col-steps">${fmtNum(r.steps)}</td><td data-col="calls" class="num v9-num v9-col-prog-740">${fmtNum(r.calls)}</td><td data-col="errors" class="num v9-num v9-col-prog-740">${r.errors > 0 ? `<span class="v9-inline-err-pill">${fmtNum(r.errors)}</span>` : "\u2014"}</td></tr>`;
    };
    const parts = active.map((r) => rowHtml(r, ""));
    const depChildren = preAgg && Array.isArray(preAgg.children) ? preAgg.children : dep;
    const depGrp = preAgg || (dep.length ? Object.assign({ isDeprecatedGroup: true, label: `Deprecated (${dep.length})` }, aggregateDeprecatedModels(dep)) : null);
    if (depGrp) {
      parts.push(`<tr class="v9-opp-dep-row"><td colspan="6"><button type="button" class="v9-opp-dep-toggle" aria-expanded="${exp ? "true" : "false"}">${esc(depGrp.label)}</button></td></tr>`);
      if (exp) depChildren.forEach((r) => parts.push(rowHtml(r, " is-deprecated-child")));
    }
    const tbody = parts.length ? parts.join("") : `<tr class="v9-opp-empty"><td colspan="6">${esc(cfg.emptyText || "No rows available.")}</td></tr>`;
    return `<div class="v9-opp-table-wrap"><table class="v9-table v9-opp-table" data-v9-table="${esc(cfg.tableId)}" data-opp-kind="${esc(cfg.kind)}"><thead><tr>${th}</tr></thead><tbody>${tbody}</tbody></table></div>`;
  }

  const fallbackHandlers = new WeakMap();
  function bindFallbackEvents(root, opts) {
    if (!root || typeof root.addEventListener !== "function") return;
    fallbackHandlers.set(root, opts || {});
    if (root.dataset && root.dataset.oppFbBound === "1") return;
    if (root.dataset) root.dataset.oppFbBound = "1";
    root.addEventListener("click", (ev) => {
      const cur = fallbackHandlers.get(root) || {}, t = ev?.target;
      const depBtn = t?.closest?.(".v9-opp-dep-toggle");
      if (depBtn && root.contains(depBtn)) { ev.stopPropagation?.(); cur.onToggleDeprecated?.(depBtn); return; }
      const row = t?.closest?.(".v9-opp-row");
      if (row && root.contains(row)) {
        const k = row.getAttribute("data-solo-key") || "";
        if (k) cur.onSolo?.(k, row);
      }
    });
  }

  function renderOpposingTable(cfg) {
    const OC = V9.OpposingCaliper, TS = V9.TableSort, tableId = cfg.tableId || cfg.kind || "models";
    const bundleLive = cfg.bundleLive !== false && (!cfg.bundle || isBundleLive(cfg.bundle));
    const renderCfg = {
      kind: cfg.kind || "models", tableId, caption: cfg.caption, rows: cfg.rows || [],
      bundleLive, bundle: cfg.bundle || null, scoped: cfg.scoped === true, soloKey: cfg.soloKey || "",
      showDeprecated: cfg.showDeprecated !== false, expandedDeprecated: Boolean(cfg.expandedDeprecated),
      sortState: resolveUiSortState(tableId), emptyText: cfg.emptyText,
    };
    const tableHtml = OC?.renderTableHtml ? OC.renderTableHtml(renderCfg) : buildFallbackTableHtml(renderCfg);
    const theadMatch = /<thead>([\s\S]*?)<\/thead>/i.exec(tableHtml);
    const tbodyMatch = /<tbody>([\s\S]*?)<\/tbody>/i.exec(tableHtml);
    let tbl = cfg.table || (cfg.tbody && cfg.tbody.closest ? cfg.tbody.closest("table") : null);
    if (cfg.tbody) {
      if (tbl) {
        tbl.classList?.add?.("v9-opp-table");
        tbl.setAttribute?.("data-opp-kind", renderCfg.kind);
        const scrollWrap = tbl.closest?.(".v9-table-scroll, .va-table-wrap") || tbl.parentElement;
        if (scrollWrap && scrollWrap !== tbl) {
          scrollWrap.classList?.add?.("v9-opp-table-wrap");
          if (!scrollWrap.getAttribute?.("role")) scrollWrap.setAttribute?.("role", "region");
          if (scrollWrap.getAttribute?.("tabindex") == null) scrollWrap.setAttribute?.("tabindex", "0");
        }
        if (tbl.tHead && theadMatch) tbl.tHead.innerHTML = theadMatch[1];
      }
      cfg.tbody.innerHTML = tbodyMatch ? tbodyMatch[1] : "";
    } else if (cfg.wrap) {
      cfg.wrap.innerHTML = cfg.legendHtml ? `${tableHtml}<div class="v9-table-legend-host">${cfg.legendHtml}</div>` : tableHtml;
      tbl = cfg.wrap.querySelector?.(`table[data-v9-table="${tableId}"]`) || cfg.wrap.querySelector?.("table");
      const tb = tbl?.tBodies?.[0] || cfg.wrap.querySelector?.("tbody");
      if (tb && cfg.tbodyId) { tb.id = cfg.tbodyId; tb.setAttribute?.("id", cfg.tbodyId); }
    }
    const evHost = tbl || cfg.tbody || cfg.wrap;
    const onSort = () => cfg.onSort?.();
    const bindSortFallback = !TS || !tbl;
    if (OC?.bindTableEvents && evHost) {
      OC.bindTableEvents(evHost, {
        onSolo: cfg.onSolo,
        onToggleDeprecated: cfg.onToggleDeprecated,
        onSort: bindSortFallback ? (colKey) => { TS?.setSort?.(tableId, colKey, colKey === "label" ? "asc" : "desc"); onSort(); } : undefined,
      });
    } else if (evHost) {
      bindFallbackEvents(evHost, { onSolo: cfg.onSolo, onToggleDeprecated: cfg.onToggleDeprecated });
    }
    if (TS && tbl) TS.bindSortHeaders(tbl, tableId, onSort, () => cfg.primaryCount ?? 0);
    if (cfg.legendId && cfg.tbody) {
      const legendHtml = V9.UiShared?.renderTableFooterLegend ? V9.UiShared.renderTableFooterLegend(cfg.legendKind || cfg.kind, "both", { spanTag: cfg.spanTag }) : "";
      mountTableFooterLegend(cfg.tbody, cfg.legendId, legendHtml);
    }
    return tbl;
  }

  function normalizeModelRows(b) {
    const raw = (b.model_usage_vs_target?.length ? b.model_usage_vs_target : null)
      || (b.project_scope?.model_usage_vs_target?.length ? b.project_scope.model_usage_vs_target : null)
      || (Array.isArray(b.model_usage_vs_target) ? b.model_usage_vs_target : (Array.isArray(b.model_balance) ? b.model_balance : []));
    const ms = b.model_series || {};
    const items = raw.map((m, origIdx) => {
      const mk = m.model_key || m.key || "";
      const tokens = m.est_tokens != null ? Number(m.est_tokens) : (m.tokens != null ? Number(m.tokens) : sumLayer(ms.token_layers, mk, 0));
      const layerSteps = sumLayer(ms.layers, mk, 0);
      const steps = m.steps != null ? Number(m.steps) : (layerSteps > 0 ? layerSteps : Number(m.actual_steps ?? m.actual_calls ?? m.calls ?? 0));
      const calls = Number(m.actual_calls ?? m.calls ?? 0), costUsd = Number(m.est_cost_usd ?? m.api_retail_usd ?? 0);
      const rawTps = m.tok_per_step != null ? Number(m.tok_per_step) : (m.tokens_per_step != null ? Number(m.tokens_per_step) : NaN);
      const tok_per_step = Number.isFinite(rawTps) && rawTps > 0 ? rawTps : (steps > 0 && tokens > 0 ? tokens / steps : null);
      const hasRealCache = m.has_real_cache_telemetry === true;
      const rawCache = m.cache_hit_pct != null && m.cache_hit_pct !== "" ? Number(m.cache_hit_pct) : NaN;
      return {
        m, origIdx, model_key: mk, solo_key: mk, label: normModelLabel(m, mk),
        tokens, steps, tok_per_step, calls, errors: safeErrCnt(m.errors ?? m.error_count), costUsd,
        has_real_cache_telemetry: hasRealCache,
        cache_hit_pct: hasRealCache && Number.isFinite(rawCache) ? rawCache : null,
        deprecated: isModelDep(m), color: colAt(origIdx, m),
        last_5h: m.last_5h, last_7d: m.last_7d, prev_5h: m.prev_5h, prev_7d: m.prev_7d,
      };
    }).filter((e) => e.calls > 0 || e.steps > 0 || e.tokens > 0 || e.costUsd > 0);
    const totSteps = items.reduce((s, e) => s + e.steps, 0), totTokens = items.reduce((s, e) => s + e.tokens, 0);
    items.forEach((e) => {
      const m = e.m;
      e.steps_pct = m.steps_pct != null ? Number(m.steps_pct) : (m.actual_pct != null ? Number(m.actual_pct) : (totSteps > 0 ? (e.steps / totSteps) * 100 : 0));
      e.tokens_pct = m.tokens_pct != null ? Number(m.tokens_pct) : (m.token_share_pct != null ? Number(m.token_share_pct) : (totTokens > 0 ? (e.tokens / totTokens) * 100 : 0));
    });
    return items;
  }

  function aggregateDeprecatedModels(depRows, metric) {
    const pk = metric === "tokens" ? "tokens_pct" : "steps_pct";
    const acc = (depRows || []).reduce((a, e) => {
      const m = e.m || e || {}, tok = Number(e.tokens ?? e.tok ?? m.est_tokens ?? m.tokens ?? 0);
      const stp = Number(e.steps ?? m.steps ?? m.actual_calls ?? 0), calls = Number(e.calls ?? m.actual_calls ?? 0);
      a.calls += calls; a.tokens += tok; a.steps += stp;
      a.steps_pct += Number(e.steps_pct ?? m.steps_pct ?? m.actual_pct ?? 0);
      a.tokens_pct += Number(e.tokens_pct ?? m.tokens_pct ?? m.token_share_pct ?? 0);
      a.sharePct += Number(e.actualPct ?? (metric === "tokens" ? e.tokens_pct : e.steps_pct) ?? 0);
      a.targetPct += Number(e.targetPct ?? m.target_pct ?? 0);
      a.errors += safeErrCnt(e.errors ?? m.errors ?? m.error_count);
      if (m.last_5h && m.last_5h.live !== false) a.p5 += Number(m.last_5h[pk] ?? m.last_5h.share_pct ?? 0);
      if (m.last_7d && m.last_7d.live !== false) a.p7 += Number(m.last_7d[pk] ?? m.last_7d.share_pct ?? 0);
      return a;
    }, { calls: 0, tokens: 0, steps: 0, steps_pct: 0, tokens_pct: 0, sharePct: 0, targetPct: 0, errors: 0, p5: 0, p7: 0 });
    acc.tok_per_step = acc.steps > 0 && acc.tokens > 0 ? acc.tokens / acc.steps : null;
    acc.has_real_cache_telemetry = false;
    return acc;
  }

  function renderModelSection(b, rerenderFn) {
    const tbody = document.getElementById("v9ModelTableBody"), subEl = document.getElementById("v9ModelPlotSub");
    if (!tbody || !b) return;
    mountModelCaretToggle(tbody);
    const items = normalizeModelRows(b);
    if (V9.state?.soloModel && !items.some((e) => e.solo_key === V9.state.soloModel)) V9.state.soloModel = "";
    if (subEl) subEl.textContent = `${fmtNum(items.reduce((s, e) => s + e.calls, 0))} calls \u00b7 ${fmtNum(items.reduce((s, e) => s + e.tokens, 0))} tokens`;
    const sorted = sortOpposingRows(items, "models");
    const activeCount = sorted.filter((e) => !e.deprecated).length, depItems = sorted.filter((e) => e.deprecated);
    const isExp = Boolean((V9.state && V9.state.showDeprecatedModels) || (V9.state && V9.state.soloModel && depItems.some((e) => e.solo_key === V9.state.soloModel)));
    const isLive = isBundleLive(b);
    const spanTag = (typeof V9.getActiveSpanTag === "function" ? V9.getActiveSpanTag(b) : "") || "MTD";
    renderOpposingTable({
      kind: "models", tableId: "models", tbody, rows: sorted, bundleLive: isLive, bundle: b, scoped: Boolean(b.project_scope),
      soloKey: V9.state?.soloModel || "", expandedDeprecated: isExp, primaryCount: activeCount,
      legendId: "v9ModelTableLegend", legendKind: "models", spanTag,
      emptyText: b.project_scope ? "No model usage in this project window." : "No model usage in this window.",
      onSort: () => renderModelSection((V9.state && V9.state.bundle) || b, rerenderFn),
      onSolo: (key) => {
        if (V9.state) V9.state.soloModel = V9.state.soloModel === key ? "" : key;
        const cur = (V9.state && V9.state.bundle) || b;
        if (typeof rerenderFn === "function") rerenderFn(); else renderModelSection(cur, rerenderFn);
        V9.QuotaCaret?.bindCaretToggle?.(() => V9.Charts?.renderAllCharts?.((V9.state && V9.state.bundle) || cur));
        V9.Charts?.renderAllCharts?.(cur);
      },
      onToggleDeprecated: () => {
        if (!V9.state) V9.state = {};
        V9.state.showDeprecatedModels = !V9.state.showDeprecatedModels;
        renderModelSection((V9.state && V9.state.bundle) || b, rerenderFn);
        tbody.querySelector?.(".v9-opp-dep-toggle")?.focus?.();
      },
    });
  }

  const SUB_SUM_KEYS = ["runs", "steps", "tokens", "cost", "cost_usd", "est_cost_usd", "api_retail_usd", "errors", "error_count", "share_pct", "total_steps", "tool_calls", "edit_ops", "unique_files_edited", "rework_loops", "read_bytes", "failed_tool_steps", "sessions_with_edits"];
  const mergeRoleWin = (a, b) => (!a || !b) ? Object.assign({}, a || b) : ["steps_pct", "tokens_pct", "share_pct", "pct", "steps", "tokens", "runs"].reduce((o, k) => {
    const aL = a.live !== false, bL = b.live !== false;
    if ((aL && a[k] != null) || (bL && b[k] != null)) o[k] = (aL ? Number(a[k] || 0) : 0) + (bL ? Number(b[k] || 0) : 0);
    return o;
  }, Object.assign({}, a, { live: a.live !== false || b.live !== false }));
  function mergeSubagentItems(a, b) {
    const out = Object.assign({}, (Number(b.steps || 0) || Number(b.runs || 0)) > (Number(a.steps || 0) || Number(a.runs || 0)) ? b : a, { role: a.role });
    SUB_SUM_KEYS.forEach((k) => { if (a[k] != null || b[k] != null) { const fn = k === "errors" || k === "error_count" || k === "failed_tool_steps" ? safeErrCnt : (v) => Number(v || 0); out[k] = fn(a[k]) + fn(b[k]); } });
    const pickErr = (x) => x.error_count ?? x.errors ?? x.failed_tool_steps;
    if (pickErr(a) != null || pickErr(b) != null) out.error_count = safeErrCnt(pickErr(a)) + safeErrCnt(pickErr(b));
    if (a.max_steps_per_run != null || b.max_steps_per_run != null) out.max_steps_per_run = Math.max(Number(a.max_steps_per_run || 0), Number(b.max_steps_per_run || 0));
    out.avg_steps_per_run = Number(out.runs || 0) > 0 ? Number(out.steps || 0) / Number(out.runs || 0) : 0;
    if (a.is_registered !== undefined || b.is_registered !== undefined) out.is_registered = Boolean(a.is_registered || b.is_registered || REGISTERED_ROLES.has(out.role));
    if (a.is_read_only === false || b.is_read_only === false || String(a.role_mode || "").toUpperCase() === "RW" || String(b.role_mode || "").toUpperCase() === "RW") { out.is_read_only = false; out.role_mode = "RW"; }
    ["last_5h", "last_7d", "prev_5h", "prev_7d"].forEach((w) => { if (a[w] || b[w]) out[w] = mergeRoleWin(a[w], b[w]); });
    ["first_pass_clean_pct", "edits_per_file", "edits_per_file_per_session", "read_kb_per_edit", "read_kb_per_step", "tool_success_pct", "error_rate_pct"].forEach((k) => delete out[k]);
    return out;
  }
  const normalizeSubagentList = (rawList) => Array.from((Array.isArray(rawList) ? rawList : []).reduce((m, raw) => {
    if (!raw || typeof raw !== "object") return m;
    const role = resolveCanonicalRole(raw.role) || "unknown", item = raw.role === role ? raw : Object.assign({}, raw, { role });
    return m.set(role, m.has(role) ? mergeSubagentItems(m.get(role), item) : item);
  }, new Map()).values());

  function buildOtherRolesGroup(tailEntries, isLive) {
    const otherCol = safeCol(V9.cssVar ? V9.cssVar("--v9-role-other", "rgba(15, 23, 42, 0.12)") : "rgba(15, 23, 42, 0.12)");
    const agg = tailEntries.reduce((acc, e) => {
      acc.runs += Number(e.runs ?? e.calls ?? 0); acc.tokens += Number(e.tokens || 0); acc.steps += Number(e.steps || 0);
      acc.steps_pct += Number(e.steps_pct || 0); acc.tokens_pct += Number(e.tokens_pct || 0);
      acc.errors += Number(e.errors || 0);
      if (e.last_5h && e.last_5h.live !== false) {
        acc.live5 = true; acc.s5 += Number(e.last_5h.steps_pct ?? e.last_5h.share_pct ?? 0); acc.t5 += Number(e.last_5h.tokens_pct ?? 0);
        if (Number(e.last_5h.steps || 0) > 0 && Number(e.last_5h.tokens || 0) > 0) { acc.st5 += Number(e.last_5h.steps); acc.tok5 += Number(e.last_5h.tokens); }
      }
      if (e.last_7d && e.last_7d.live !== false) {
        acc.live7 = true; acc.s7 += Number(e.last_7d.steps_pct ?? e.last_7d.share_pct ?? 0); acc.t7 += Number(e.last_7d.tokens_pct ?? 0);
        if (Number(e.last_7d.steps || 0) > 0 && Number(e.last_7d.tokens || 0) > 0) { acc.st7 += Number(e.last_7d.steps); acc.tok7 += Number(e.last_7d.tokens); }
      }
      return acc;
    }, { runs: 0, tokens: 0, steps: 0, steps_pct: 0, tokens_pct: 0, errors: 0, s5: 0, t5: 0, s7: 0, t7: 0, st5: 0, tok5: 0, st7: 0, tok7: 0, live5: false, live7: false });
    return {
      isDeprecatedGroup: true, label: `Other Roles (${tailEntries.length})`, deprecated_count: tailEntries.length, color: otherCol,
      tokens: agg.tokens, steps: agg.steps, runs: agg.runs, calls: agg.runs, errors: agg.errors,
      avg_steps: agg.runs > 0 ? agg.steps / agg.runs : null,
      tok_per_step: agg.steps > 0 && agg.tokens > 0 ? agg.tokens / agg.steps : null,
      dominant_model: "", effort: "",
      steps_pct: Math.min(100, agg.steps_pct), tokens_pct: Math.min(100, agg.tokens_pct),
      last_5h: isLive && agg.live5 ? { live: true, steps_pct: Math.min(100, agg.s5), tokens_pct: Math.min(100, agg.t5), ...(agg.st5 > 0 && agg.tok5 > 0 ? { steps: agg.st5, tokens: agg.tok5 } : {}) } : null,
      last_7d: isLive && agg.live7 ? { live: true, steps_pct: Math.min(100, agg.s7), tokens_pct: Math.min(100, agg.t7), ...(agg.st7 > 0 && agg.tok7 > 0 ? { steps: agg.st7, tokens: agg.tok7 } : {}) } : null,
      children: tailEntries.map((e) => Object.assign({}, e, { deprecated: false })),
    };
  }

  function renderSubagentSection(b, rerenderFn) {
    const tbody = document.getElementById("v9SubagentTableBody"), subEl = document.getElementById("v9SubPlotSub");
    if (!tbody || !b) return;
    const isLive = isBundleLive(b);
    const list = normalizeSubagentList((b.subagent_list?.length ? b.subagent_list : null) || (b.project_scope?.subagent_list?.length ? b.project_scope.subagent_list : null) || []);
    if (V9.state?.soloSubagent) { const sc = resolveCanonicalRole(V9.state.soloSubagent); V9.state.soloSubagent = list.some((r) => r.role === sc) ? sc : ""; }
    const totalRuns = list.reduce((s, r) => s + Number(r.runs || 0), 0), totalSteps = list.reduce((s, r) => s + Number(r.steps || 0), 0), totalTok = list.reduce((s, r) => s + Number(r.tokens || 0), 0);
    const items = list.map((item, origIdx) => {
      const runs = Number(item.runs || 0), steps = Number(item.steps || 0), tokens = Number(item.tokens || 0);
      const rawAvg = item.avg_steps_per_run != null ? Number(item.avg_steps_per_run) : (item.avg_steps != null ? Number(item.avg_steps) : NaN);
      const avg_steps = Number.isFinite(rawAvg) && (rawAvg > 0 || runs > 0) ? rawAvg : (runs > 0 ? steps / runs : null);
      const rawTps = item.tok_per_step != null ? Number(item.tok_per_step) : (item.tokens_per_step != null ? Number(item.tokens_per_step) : NaN);
      const tok_per_step = Number.isFinite(rawTps) && rawTps > 0 ? rawTps : (steps > 0 && tokens > 0 ? tokens / steps : null);
      const eff = roleEffort(item), mdl = normModelLabel(item.dominant_model_label || item.dominant_model_key || item.dominant_model || "");
      return {
        item, origIdx, role: item.role, solo_key: item.role, deprecated: false,
        label: V9.SubagentShared?.formatRoleTitle ? V9.SubagentShared.formatRoleTitle(item.role) : item.role,
        color: typeof V9.getRolePoolColor === "function" ? V9.getRolePoolColor(item) : colAt(origIdx),
        tokens, steps, tok_per_step, runs, calls: runs,
        avg_steps, avgSteps: avg_steps != null ? avg_steps : 0,
        dominant_model: mdl, effort: eff,
        errors: safeErrCnt(item.errors ?? item.error_count ?? item.failed_tool_steps),
        steps_pct: item.steps_pct != null ? Number(item.steps_pct) : (totalSteps > 0 ? (steps / totalSteps) * 100 : Number(item.share_pct || 0)),
        tokens_pct: item.tokens_pct != null ? Number(item.tokens_pct) : (totalTok > 0 ? (tokens / totalTok) * 100 : 0),
        last_5h: item.last_5h, last_7d: item.last_7d, prev_5h: item.prev_5h, prev_7d: item.prev_7d,
      };
    });
    const avgStepsVal = (e) => (e.avg_steps != null && e.avg_steps !== "" && typeof e.avg_steps !== "boolean" && Number.isFinite(Number(e.avg_steps)) ? Number(e.avg_steps) : null);
    const sorted = sortOpposingRows(items, "subagents", {
      avg_steps: avgStepsVal,
      steps_per_run: avgStepsVal,
      steps_run: avgStepsVal,
      dominant_model: { type: "text", get: (e) => e.dominant_model || "" },
      model: { type: "text", get: (e) => e.dominant_model || "" },
      effort: (e) => ({ H: 3, M: 2, L: 1 }[e.effort] || 0),
    });
    const regByShare = sorted.filter((e) => isRegisteredRole(e.item)).slice().sort((a, b2) => (Math.max(b2.steps_pct, b2.tokens_pct) - Math.max(a.steps_pct, a.tokens_pct)) || ((b2.tokens + b2.steps) - (a.tokens + a.steps)));
    const primarySet = new Set(regByShare.slice(0, SUBAGENT_PRIMARY_CAP).map((e) => e.origIdx));
    const primaryEntries = [], tailEntries = [];
    sorted.forEach((e) => (primarySet.has(e.origIdx) ? primaryEntries : tailEntries).push(e));
    const hasSoloTail = Boolean(V9.state?.soloSubagent && tailEntries.some((e) => e.role === V9.state.soloSubagent));
    const isExpanded = Boolean(V9.state && (V9.state.showOtherSubagents || V9.state.showUnregSubagents || hasSoloTail));
    if (subEl) subEl.textContent = `${fmtNum(totalRuns)} runs \u00b7 ${V9.SubagentShared?.formatRoleCountText ? V9.SubagentShared.formatRoleCountText(primaryEntries.length, tailEntries.length, isExpanded) : (!isExpanded && tailEntries.length > 0 ? `${primaryEntries.length} ${primaryEntries.length === 1 ? "role" : "roles"} \u00b7 +${tailEntries.length} other` : `${list.length} ${list.length === 1 ? "role" : "roles"}`)}`;
    const rows = tailEntries.length > 0 ? primaryEntries.concat([buildOtherRolesGroup(tailEntries, isLive)]) : primaryEntries;
    renderOpposingTable({
      kind: "subagents", tableId: "subagents", tbody, rows, bundleLive: isLive, bundle: b, scoped: Boolean(b.project_scope),
      soloKey: V9.state?.soloSubagent || "", expandedDeprecated: isExpanded, primaryCount: primaryEntries.length,
      legendId: "v9SubagentTableLegend", legendKind: "subagents",
      emptyText: b.project_scope ? "No subagent activity in this project window." : "No subagent activity in this window.",
      onSort: () => renderSubagentSection((V9.state && V9.state.bundle) || b, rerenderFn),
      onSolo: (role) => {
        if (V9.state) V9.state.soloSubagent = V9.state.soloSubagent === role ? "" : role;
        const cur = (V9.state && V9.state.bundle) || b;
        if (typeof rerenderFn === "function") rerenderFn(); else renderSubagentSection(cur, rerenderFn);
        V9.Charts?.renderAllCharts?.(cur);
      },
      onToggleDeprecated: () => {
        const hadFocus = typeof document !== "undefined" && Boolean(document.activeElement?.closest?.(".v9-opp-dep-toggle"));
        if (V9.state) { const next = !(V9.state.showOtherSubagents || V9.state.showUnregSubagents); V9.state.showOtherSubagents = V9.state.showUnregSubagents = next; }
        renderSubagentSection((V9.state && V9.state.bundle) || b, rerenderFn);
        if (hadFocus) tbody.querySelector?.(".v9-opp-dep-toggle")?.focus?.();
      },
    });
  }

  V9.WorkloadTables = {
    renderModelSection, renderSubagentSection, renderModelTable: renderModelSection, renderSubagentTable: renderSubagentSection,
    renderOpposingTable, sortOpposingRows, isRegisteredRole, aggregateDeprecatedModels, resolveCanonicalRole, normalizeSubagentList,
  };
})();
