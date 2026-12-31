/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 -- Tok / Step Trend Bar & Per-Kind Progressive Tables */
(() => {
  const V9 = (window.AgyV9 = window.AgyV9 || {});
  const SORT_IND_SVG = '<svg class="v9-sort-ind" width="10" height="10" viewBox="0 0 12 12" fill="none" aria-hidden="true"><path class="v9-sort-up" d="M3 4.8L6 2L9 4.8" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/><path class="v9-sort-dn" d="M3 7.2L6 10L9 7.2" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/></svg>';
  const CHEVRON_SVG = '<svg class="v9-opp-dep-chev" width="10" height="10" viewBox="0 0 12 12" fill="none" aria-hidden="true"><path d="M4 2.5L8 6L4 9.5" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/></svg>';
  const CALIPER_5H_SVG = '<svg width="8" height="6" viewBox="0 0 8 6" aria-hidden="true"><path d="M4 5.5L0.5 0.5H7.5L4 5.5Z" fill="currentColor"/></svg>';
  const CALIPER_7D_SVG = '<svg width="8" height="6" viewBox="0 0 8 6" aria-hidden="true"><path d="M4 0.7L7.3 5.3H0.7L4 0.7Z" fill="var(--bg-surface)" stroke="currentColor" stroke-width="1.2" stroke-linejoin="round"/></svg>';
  const NICE_CEILINGS = Object.freeze([10000, 25000, 50000, 100000, 150000, 200000, 250000, 300000, 400000, 500000, 750000, 1000000, 1500000, 2000000, 5000000, 10000000]);
  const DEFAULT_TREND_MAX = 100000;
  const ESC_MAP = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" };
  const esc = (s) => (V9.escHtml ? V9.escHtml(s) : String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ESC_MAP[c]));
  const VALID_COL_RE = /^(#[0-9a-fA-F]{3,8}|var\(--[a-zA-Z0-9_-]+(?:\s*,\s*(?:#[0-9a-fA-F]{3,8}|var\(--[a-zA-Z0-9_-]+\)|rgba?\([0-9.,\s%]+\)|hsla?\([0-9.,\s%]+\)|(?:Canvas|CanvasText|GrayText|Highlight|HighlightText|LinkText|ButtonText)))?\)|rgba?\([0-9.,\s%]+\)|hsla?\([0-9.,\s%]+\)|(?:Canvas|CanvasText|GrayText|Highlight|HighlightText|LinkText|ButtonText))$/;
  const optSafeCol = (c) => (typeof c === "string" && VALID_COL_RE.test(c.trim()) ? c.trim() : "");
  const safeCol = (c) => optSafeCol(c) || "var(--accent-primary, #2563EB)";
  const clampPct = (v) => Math.max(0, Math.min(100, Number.isFinite(v) ? v : 0));
  const optNum = (v) => (v != null && v !== "" && typeof v !== "boolean" && Number.isFinite(Number(v)) ? Number(v) : null);

  const KIND_META = {
    models: { entity: "Model", region: "Models trend table", caption: "Models tokens per step trend breakdown", norm: "models" },
    subagents: { entity: "Role", region: "Subagents trend table", caption: "Subagents tokens per step trend breakdown", norm: "subagents" },
    projects: { entity: "Project", region: "Projects trend table", caption: "Projects tokens per step trend breakdown", norm: "projects" },
    sessions: { entity: "Session", region: "Sessions trend table", caption: "Sessions tokens per step trend breakdown", norm: "sessions" },
    billing: { entity: "Model", region: "Model billing trend table", caption: "Model billing tokens per step and cost breakdown", norm: "billing" },
    billing_models: { entity: "Model", region: "Model billing trend table", caption: "Model billing tokens per step and cost breakdown", norm: "billing" },
  };

  function formatCompact(raw) {
    const n = optNum(raw);
    if (n == null || n < 0) return "\u2014";
    if (n === 0) return "0";
    if (n < 999.5) return String(Math.round(n));
    const units = [[1e3, "k"], [1e6, "M"], [1e9, "B"]];
    for (let i = 0; i < units.length; i += 1) {
      const scaled = n / units[i][0];
      if (scaled < 999.5 || i === units.length - 1) {
        return `${scaled >= 100 ? Math.round(scaled) : scaled.toFixed(1).replace(/\.0$/, "")}${units[i][1]}`;
      }
    }
    return String(Math.round(n));
  }

  function formatTokPerStep(val, steps) {
    const ratio = arguments.length === 2
      ? (() => { const t = optNum(val), s = optNum(steps); return t != null && s != null && s > 0 && t > 0 ? t / s : null; })()
      : optNum(val);
    if (ratio == null || ratio <= 0) return "\u2014";
    return ratio < 0.5 ? "<1" : formatCompact(ratio);
  }

  const formatInt = (raw) => { const n = optNum(raw); return n == null ? "\u2014" : Math.round(n).toLocaleString("en-US"); };
  const formatPct = (raw) => { const n = optNum(raw); return n == null ? "\u2014" : `${clampPct(n).toFixed(1)}%`; };
  const formatUsd = (raw) => {
    const n = optNum(raw);
    if (n == null || n < 0) return "\u2014";
    if (n === 0) return "$0.00";
    return n < 0.01 ? "<$0.01" : `$${n.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
  };
  const formatRatePart = (raw) => {
    const n = optNum(raw);
    if (n == null || n < 0) return "\u2014";
    if (n === 0) return "$0";
    return n < 0.01 ? `$${n.toFixed(4).replace(/0+$/, "").replace(/\.$/, "")}` : `$${n.toFixed(2).replace(/\.00$/, "")}`;
  };

  function formatRate(row) {
    const r = row && typeof row === "object" ? row : {};
    if (typeof r.rate_label === "string" && r.rate_label.trim()) return { text: r.rate_label.trim(), sort: optNum(r.rate_out ?? r.output_rate) ?? "" };
    const p = r.pricing && typeof r.pricing === "object" ? r.pricing : (r.rate && typeof r.rate === "object" ? r.rate : {});
    const rIn = optNum(r.rate_in ?? r.input_rate ?? r.market_rate_in ?? p.input ?? p.in);
    const rCache = optNum(r.rate_cache ?? r.cache_rate ?? r.cached_rate ?? r.market_rate_cache ?? p.cache ?? p.cached);
    const rOut = optNum(r.rate_out ?? r.output_rate ?? r.market_rate_out ?? p.output ?? p.out);
    if (rIn == null && rCache == null && rOut == null) return { text: "\u2014", sort: "" };
    return { text: `${formatRatePart(rIn)} / ${formatRatePart(rCache)} / ${formatRatePart(rOut)}`, sort: rOut ?? rIn ?? rCache ?? "" };
  }

  function formatAge(row) {
    const r = row && typeof row === "object" ? row : {};
    const direct = r.age_label ?? r.last_active_label ?? (typeof r.age === "string" ? r.age : null);
    let secs = optNum(r.age_seconds ?? r.age_sec) ?? (optNum(r.age_ms) != null && optNum(r.age_ms) >= 0 ? optNum(r.age_ms) / 1000 : null);
    if (secs == null) {
      const rawTs = r.last_active_ms ?? r.updated_at_ms ?? r.last_active_at ?? r.updated_at ?? r.timestamp;
      const ms = optNum(rawTs) ?? (typeof rawTs === "string" ? Date.parse(rawTs) : NaN);
      if (Number.isFinite(ms) && ms > 0) secs = Math.max(0, (Date.now() - (ms < 1e12 ? ms * 1000 : ms)) / 1000);
    }
    const sort = secs != null ? Math.round(secs) : (typeof direct === "string" ? direct.trim() : "");
    if (typeof direct === "string" && direct.trim()) return { text: direct.trim(), sort };
    if (secs == null || secs < 0) return { text: "\u2014", sort: "" };
    const text = secs < 60 ? `${Math.max(1, Math.round(secs))}s` : (secs < 3600 ? `${Math.round(secs / 60)}m` : (secs < 86400 ? `${Math.round(secs / 3600)}h` : `${Math.round(secs / 86400)}d`));
    return { text, sort };
  }

  const isDepGroup = (r) => Boolean(r && typeof r === "object" && (r.isDeprecatedGroup || r.is_deprecated_group || r.isDeprecatedSummary || r.is_deprecated_summary || r.deprecatedSummary));
  const isCollapsedDepGroup = (r) => !r || typeof r !== "object" || r.collapsed === true || r.is_collapsed === true || (isDepGroup(r) && r.expanded !== true && r.is_expanded !== true && r.collapsed !== false);
  const isDepRow = (r) => Boolean(r && typeof r === "object" && (r.deprecated === true || r.is_deprecated === true) && !isDepGroup(r));

  function resolveExplicitColor(row, opts) {
    const o = opts && typeof opts === "object" ? opts : {};
    const explicit = optSafeCol(o.color || (row && (row.color || row.accent_color || row.bar_color)));
    if (explicit) return explicit;
    if (row && row.project_id && typeof V9.UiShared?.resolveProjectColor === "function") {
      return optSafeCol(V9.UiShared.resolveProjectColor(o.bundle || V9.state?.bundle || null, row));
    }
    return "";
  }

  function extractMetrics(row) {
    const r = row && typeof row === "object" ? row : {};
    const inputTokens = optNum(r.input_tokens ?? r.prompt_tokens ?? r.tokens_input), outputTokens = optNum(r.output_tokens ?? r.completion_tokens ?? r.tokens_output);
    const ioSum = inputTokens != null || outputTokens != null ? Math.max(0, inputTokens || 0) + Math.max(0, outputTokens || 0) : null;
    const tokens = optNum(r.tokens ?? r.total_tokens ?? r.token_count ?? r.window_tokens ?? r.est_tokens) ?? (ioSum != null && ioSum > 0 ? ioSum : null);
    return {
      tokens, steps: optNum(r.steps ?? r.total_steps ?? r.step_count ?? r.window_steps ?? r.actual_calls),
      calls: optNum(r.calls ?? r.call_count ?? r.tool_calls), errors: optNum(r.errors ?? r.error_count),
      tokensPct: optNum(r.tokens_pct ?? r.tokens_share_pct ?? r.token_pct), stepsPct: optNum(r.steps_pct ?? r.steps_share_pct ?? r.share_pct ?? r.sharePct),
      runs: optNum(r.runs ?? r.run_count ?? r.invocations), avgSteps: optNum(r.avg_steps ?? r.mean_steps), sessions: optNum(r.sessions ?? r.session_count),
      inputTokens, outputTokens, cacheHitPct: r.has_real_cache_telemetry === true ? optNum(r.cache_hit_pct) : null,
      marketUsd: optNum(r.market_value_usd ?? r.market_usd ?? r.value_usd), directUsd: optNum(r.direct_api_usd ?? r.direct_usd ?? r.api_cost_usd),
    };
  }

  function extractSubTps(sub, bundleLive) {
    if (bundleLive === false || !sub || typeof sub !== "object" || sub.live === false) return null;
    if (typeof sub.steps === "boolean" || typeof sub.tokens === "boolean") return null;
    const steps = Number(sub.steps), tokens = Number(sub.tokens);
    if (!Number.isFinite(steps) || steps <= 0 || !Number.isFinite(tokens) || tokens <= 0) return null;
    const tps = tokens / steps;
    return Number.isFinite(tps) && tps > 0 ? tps : null;
  }

  function extractSpanTps(row) {
    if (!row || typeof row !== "object") return 0;
    const direct = optNum(row.tok_per_step ?? row.tokens_per_step);
    if (direct != null && direct > 0) return direct;
    if (isDepGroup(row) && row.tok_per_step === null) return 0;
    const m = extractMetrics(row);
    const ratio = m.tokens != null && m.tokens > 0 && m.steps != null && m.steps > 0 ? m.tokens / m.steps : 0;
    return Number.isFinite(ratio) && ratio > 0 ? ratio : 0;
  }

  const pickNiceMax = (maxVal) => {
    if (!Number.isFinite(maxVal) || maxVal <= 0) return DEFAULT_TREND_MAX;
    for (let i = 0; i < NICE_CEILINGS.length; i += 1) if (maxVal <= NICE_CEILINGS[i]) return NICE_CEILINGS[i];
    return Math.ceil(maxVal / 5000000) * 5000000;
  };
  const normalizeScale = (scale) => {
    const s = scale && typeof scale === "object" ? scale : {};
    const n = optNum(s.max ?? s.tpsMax ?? s.tokensMax ?? s.stepsMax);
    return { max: n != null && n > 0 ? n : DEFAULT_TREND_MAX };
  };

  function computeOverallAvg(rows) {
    const list = (Array.isArray(rows) ? rows : []).filter((r) => r && typeof r === "object");
    let totTok = 0, totSteps = 0;
    list.filter((r) => !isCollapsedDepGroup(r) && !isDepGroup(r)).forEach((row) => {
      const m = extractMetrics(row);
      if (m.tokens != null && m.tokens > 0 && m.steps != null && m.steps > 0) { totTok += m.tokens; totSteps += m.steps; }
    });
    return totSteps > 0 && totTok > 0 ? totTok / totSteps : null;
  }

  function computeTrendScale(rows, bundleLive) {
    const list = (Array.isArray(rows) ? rows : []).filter((r) => r && typeof r === "object");
    const active = list.filter((r) => !isCollapsedDepGroup(r) && !isDepGroup(r));
    let maxVal = computeOverallAvg(rows) || 0;
    (active.length ? active : list).forEach((row) => {
      maxVal = Math.max(maxVal, extractSpanTps(row), extractSubTps(row.last_7d, bundleLive) || 0, extractSubTps(row.last_5h, bundleLive) || 0, extractSubTps(row.prev_7d, bundleLive) || 0, extractSubTps(row.prev_5h, bundleLive) || 0);
    });
    return { max: pickNiceMax(maxVal) };
  }

  const toCaretPct = (tps, max) => Number(Math.max(1.5, Math.min(98.5, (tps / max) * 100)).toFixed(1));
  function makePrevDrift(kind, prevTps, curTps, max) {
    if (prevTps == null || curTps == null || prevTps <= 0 || curTps <= 0 || Math.abs(prevTps - curTps) / max < 0.015) return null;
    const prevPct = toCaretPct(prevTps, max), curPct = toCaretPct(curTps, max);
    const lo = Number(Math.min(prevPct, curPct).toFixed(1)), span = Number((Math.max(prevPct, curPct) - lo).toFixed(1));
    return span > 0 ? { kind, tps: prevTps, prevPct, lo, span } : null;
  }

  function computeTrendBarState(row, scale, bundleLive, opts) {
    const o = opts && typeof opts === "object" ? opts : {};
    const max = normalizeScale(scale).max, tpsSpan = extractSpanTps(row), hasSpan = tpsSpan > 0;
    const tps5h = extractSubTps(row && row.last_5h, bundleLive), tps7d = extractSubTps(row && row.last_7d, bundleLive);
    const prev5 = makePrevDrift("5h", extractSubTps(row && row.prev_5h, bundleLive), tps5h, max);
    const prev7 = makePrevDrift("7d", extractSubTps(row && row.prev_7d, bundleLive), tps7d, max);
    const avgOpt = optNum(o.overallAvg), overallAvg = avgOpt != null && avgOpt > 0 ? avgOpt : null;
    const avgPct = overallAvg != null ? Number(Math.max(1, Math.min(99, (overallAvg / max) * 100)).toFixed(1)) : null;
    const fillPct = hasSpan ? Number(clampPct((tpsSpan / max) * 100).toFixed(1)) : 0;
    const caret5Pct = tps5h != null ? toCaretPct(tps5h, max) : null, caret7Pct = tps7d != null ? toCaretPct(tps7d, max) : null;
    const fmtVal = hasSpan ? formatTokPerStep(tpsSpan) : "\u2014";
    const parts = hasSpan ? [`Span: ${fmtVal} tok/step`] : ["No tok/step data"];
    if (tps5h != null) parts.push(`5h: ${formatTokPerStep(tps5h)}${prev5 ? ` (prev 5h: ${formatTokPerStep(prev5.tps)})` : ""}`);
    if (tps7d != null) parts.push(`7d: ${formatTokPerStep(tps7d)}${prev7 ? ` (prev 7d: ${formatTokPerStep(prev7.tps)})` : ""}`);
    if (hasSpan && overallAvg != null) parts.push(`Overall Avg: ${formatTokPerStep(overallAvg)}`);
    const title = parts.join(" \u00b7 ");
    const color = safeCol(Object.prototype.hasOwnProperty.call(o, "color") ? o.color : (row && (row.color || row.accent_color || row.bar_color)));
    return { max, tpsSpan, hasSpan, roundedTps: hasSpan ? Math.round(tpsSpan) : 0, fillPct, avgPct, caret5Pct, caret7Pct, prev5, prev7, fmtVal, title, ariaLabel: `${title}, scale 0 to ${formatCompact(max)}`, color };
  }

  const renderPrevHtml = (p) => (p ? `<span class="v9-caliper-tether is-${p.kind}" style="inset-inline-start:${p.lo}%;inline-size:${p.span}%" aria-hidden="true"></span><span class="v9-caliper-prev is-${p.kind}" style="inset-inline-start:${p.prevPct}%" aria-hidden="true">${p.kind === "5h" ? CALIPER_5H_SVG : CALIPER_7D_SVG}</span>` : "");
  function renderTrendBarHtml(row, scale, bundleLive, opts) {
    const st = computeTrendBarState(row, scale, bundleLive, opts);
    const fill = st.hasSpan && st.fillPct > 0 ? `<span class="v9-caret-fill v9-spk-fill" style="inline-size:${st.fillPct}%;background:${esc(st.color)}"></span>` : "";
    const avg = st.avgPct != null ? `<span class="v9-whisk-avg v9-spk-pin" style="inset-inline-start:${st.avgPct}%" aria-hidden="true"></span>` : "";
    const c5 = st.caret5Pct != null ? `<span class="v9-caliper-5h" style="inset-inline-start:${st.caret5Pct}%" aria-hidden="true">${CALIPER_5H_SVG}</span>` : "";
    const c7 = st.caret7Pct != null ? `<span class="v9-caliper-7d" style="inset-inline-start:${st.caret7Pct}%" aria-hidden="true">${CALIPER_7D_SVG}</span>` : "";
    return `<div class="v9-spk v9-spk-inline" data-caliper="1" title="${esc(st.title)}"><span class="v9-spk-track" role="meter" aria-valuemin="0" aria-valuemax="${st.max}" aria-valuenow="${st.roundedTps}" aria-label="${esc(st.ariaLabel)}"><span class="v9-spk-rail is-scaled" data-scale-max="${st.max}">${fill}<span class="v9-caliper-midtick" aria-hidden="true"></span><span class="v9-caliper-endcap" aria-hidden="true"></span>${avg}${renderPrevHtml(st.prev5)}${renderPrevHtml(st.prev7)}${c5}${c7}</span></span><span class="v9-spk-val v9-mono-num">${esc(st.fmtVal)}</span></div>`;
  }

  function buildCaretSvg(kind) {
    if (typeof document === "undefined" || typeof document.createElementNS !== "function") return null;
    const ns = "http://www.w3.org/2000/svg", svg = document.createElementNS(ns, "svg"), p = document.createElementNS(ns, "path");
    svg.setAttribute("width", "8"); svg.setAttribute("height", "6"); svg.setAttribute("viewBox", "0 0 8 6"); svg.setAttribute("aria-hidden", "true");
    if (kind === "5h") { p.setAttribute("d", "M4 5.5L0.5 0.5H7.5L4 5.5Z"); p.setAttribute("fill", "currentColor"); }
    else { p.setAttribute("d", "M4 0.7L7.3 5.3H0.7L4 0.7Z"); p.setAttribute("fill", "var(--bg-surface)"); p.setAttribute("stroke", "currentColor"); p.setAttribute("stroke-width", "1.2"); p.setAttribute("stroke-linejoin", "round"); }
    svg.appendChild(p);
    return svg;
  }

  function buildTrendBarDom(row, scale, bundleLive, opts) {
    const st = computeTrendBarState(row, scale, bundleLive, opts);
    const mk = (tag, cls, hidden) => { const el = document.createElement(tag); if (cls) el.className = cls; if (hidden) el.setAttribute("aria-hidden", "true"); return el; };
    const cell = mk("div", "v9-spk v9-spk-inline"), track = mk("span", "v9-spk-track"), rail = mk("span", "v9-spk-rail is-scaled");
    cell.setAttribute("data-caliper", "1"); cell.setAttribute("title", st.title);
    track.setAttribute("role", "meter"); track.setAttribute("aria-valuemin", "0"); track.setAttribute("aria-valuemax", String(st.max));
    track.setAttribute("aria-valuenow", String(st.roundedTps)); track.setAttribute("aria-label", st.ariaLabel);
    rail.setAttribute("data-scale-max", String(st.max));
    if (st.hasSpan && st.fillPct > 0) { const f = mk("span", "v9-caret-fill v9-spk-fill"); f.style.inlineSize = `${st.fillPct}%`; f.style.background = st.color; rail.appendChild(f); }
    rail.appendChild(mk("span", "v9-caliper-midtick", true)); rail.appendChild(mk("span", "v9-caliper-endcap", true));
    if (st.avgPct != null) { const a = mk("span", "v9-whisk-avg v9-spk-pin", true); a.style.insetInlineStart = `${st.avgPct}%`; rail.appendChild(a); }
    const addCaret = (cls, pct, kind) => { const c = mk("span", cls, true); c.style.insetInlineStart = `${pct}%`; const svg = buildCaretSvg(kind); if (svg) c.appendChild(svg); rail.appendChild(c); };
    [st.prev5, st.prev7].forEach((p) => { if (!p) return; const t = mk("span", `v9-caliper-tether is-${p.kind}`, true); t.style.insetInlineStart = `${p.lo}%`; t.style.inlineSize = `${p.span}%`; rail.appendChild(t); addCaret(`v9-caliper-prev is-${p.kind}`, p.prevPct, p.kind); });
    if (st.caret5Pct != null) addCaret("v9-caliper-5h", st.caret5Pct, "5h");
    if (st.caret7Pct != null) addCaret("v9-caliper-7d", st.caret7Pct, "7d");
    const val = mk("span", "v9-spk-val v9-mono-num"); val.textContent = st.fmtVal;
    track.appendChild(rail); cell.appendChild(track); cell.appendChild(val);
    return cell;
  }

  function parseModelAndEffort(row) {
    const r = row && typeof row === "object" ? row : {};
    const model = String(r.dominant_model ?? r.dominant_model_label ?? r.top_model ?? r.primary_model ?? "").trim();
    if (!model) return { model: "", effort: "" };
    let raw = String(r.dominant_effort ?? r.effort ?? r.reasoning_effort ?? "").trim().toLowerCase();
    if (!raw) { const m = model.match(/[\[(](high|medium|med|low)[\])]\s*$/i); if (m) raw = m[1].toLowerCase(); }
    const effort = raw === "high" || raw === "h" ? "H" : (raw === "medium" || raw === "med" || raw === "m" ? "M" : (raw === "low" || raw === "l" ? "L" : ""));
    return { model, effort };
  }

  const colDef = (key, label, cls, defaultDir = "desc", sortable = true) => ({ key, label, cls, defaultDir, sortable });
  function getColumns(kind, rows, opts) {
    const o = opts && typeof opts === "object" ? opts : {};
    const meta = Object.prototype.hasOwnProperty.call(KIND_META, kind) ? KIND_META[kind] : KIND_META.models;
    const base = [colDef("label", meta.entity, "v9-opp-col-entity", "asc"), colDef("tok_per_step", "Tok / Step", "v9-tps-col-bar v9-col-tps"), colDef("tokens", "Tokens", "v9-num v9-opp-col-tokens")];
    if (meta.norm === "models") {
      const cols = base.concat([
        colDef("steps", "Steps", "v9-num v9-opp-col-steps"), colDef("tokens_pct", "Tok %", "v9-num v9-col-prog-740"), colDef("steps_pct", "Step %", "v9-num v9-col-prog-740"),
        colDef("calls", "Calls", "v9-num v9-col-prog-740"), colDef("errors", "Errors", "v9-num v9-col-prog-740"),
      ]);
      if ((Array.isArray(rows) ? rows : []).some((r) => r && r.has_real_cache_telemetry === true)) cols.push(colDef("cache_hit_pct", "Cache %", "v9-num v9-col-prog-1024"));
      return cols;
    }
    if (meta.norm === "subagents") return base.concat([
      colDef("steps", "Steps", "v9-num v9-opp-col-steps"), colDef("runs", "Runs", "v9-num v9-col-prog-740"), colDef("avg_steps", "Avg Steps", "v9-num v9-col-prog-740"),
      colDef("dominant_model", "Model", "v9-col-prog-740 v9-opp-col-model", "asc"), colDef("errors", "Errors", "v9-num v9-col-prog-740"),
    ]);
    if (meta.norm === "projects" || meta.norm === "sessions") {
      const mid = meta.norm === "sessions" || o.scoped === true ? colDef("status", "Status", "v9-col-prog-740", "asc") : colDef("sessions", "Sessions", "v9-num v9-col-prog-740");
      return base.concat([
        colDef("steps", "Steps", "v9-num v9-opp-col-steps"), mid, colDef("age", "Age", "v9-num v9-col-prog-740", "asc"),
        colDef("errors", "Errors", "v9-num v9-col-prog-740"), colDef("tokens_pct", "Tok %", "v9-num v9-col-prog-1024"), colDef("actions", "Actions", "v9-col-actions v9-col-prog-1024", "asc", false),
      ]);
    }
    return base.concat([
      colDef("steps", "Steps", "v9-num v9-col-prog-740"), colDef("input_tokens", "Input", "v9-num v9-col-prog-1024"), colDef("output_tokens", "Output", "v9-num v9-col-prog-1024"),
      colDef("rate", "Market Rate", "v9-num v9-col-prog-1024"), colDef("direct_api_usd", "Direct API $", "v9-num v9-col-prog-740"), colDef("market_value_usd", "Market Value", "v9-num"),
    ]);
  }

  function aggregateDeprecatedRows(depRows, bundleLive) {
    const keys = ["tokens", "steps", "calls", "errors", "runs", "sessions", "inputTokens", "outputTokens", "marketUsd", "directUsd"];
    const sum = Object.fromEntries(keys.map((k) => [k, 0])), seen = Object.fromEntries(keys.map((k) => [k, false]));
    let stepsPct = 0, tokensPct = 0, seenPctS = false, seenPctT = false, tpsTok = 0, tpsSteps = 0;
    const w5 = { t: 0, s: 0, live: false }, w7 = { t: 0, s: 0, live: false }, p5 = { t: 0, s: 0, live: false }, p7 = { t: 0, s: 0, live: false };
    const addWin = (sub, acc) => {
      if (bundleLive === false || !sub || typeof sub !== "object" || sub.live === false) return;
      const t = optNum(sub.tokens), s = optNum(sub.steps);
      if (t != null && t > 0 && s != null && s > 0) { acc.t += t; acc.s += s; acc.live = true; }
    };
    depRows.forEach((row) => {
      const m = extractMetrics(row);
      keys.forEach((k) => { if (m[k] != null) { sum[k] += m[k]; seen[k] = true; } });
      if (m.stepsPct != null) { stepsPct += m.stepsPct; seenPctS = true; } if (m.tokensPct != null) { tokensPct += m.tokensPct; seenPctT = true; }
      if (m.tokens != null && m.tokens > 0 && m.steps != null && m.steps > 0) { tpsTok += m.tokens; tpsSteps += m.steps; }
      addWin(row.last_5h, w5); addWin(row.last_7d, w7); addWin(row.prev_5h, p5); addWin(row.prev_7d, p7);
    });
    const pick = (k) => (seen[k] ? sum[k] : null), win = (a) => (a.live ? { live: true, tokens: a.t, steps: a.s } : null);
    return {
      isDeprecatedGroup: true, label: `Deprecated (${depRows.length})`, deprecated_count: depRows.length, color: "var(--text-muted, #64748B)", has_real_cache_telemetry: false,
      tokens: pick("tokens"), steps: pick("steps"), tok_per_step: tpsSteps > 0 && tpsTok > 0 ? tpsTok / tpsSteps : null,
      calls: pick("calls"), errors: pick("errors"), runs: pick("runs"), sessions: pick("sessions"),
      input_tokens: pick("inputTokens"), output_tokens: pick("outputTokens"), market_value_usd: pick("marketUsd"), direct_api_usd: pick("directUsd"),
      steps_pct: seenPctS ? clampPct(stepsPct) : null, tokens_pct: seenPctT ? clampPct(tokensPct) : null,
      last_5h: win(w5), last_7d: win(w7), prev_5h: win(p5), prev_7d: win(p7),
    };
  }

  function resolveEntityLabels(row) {
    const r = row && typeof row === "object" ? row : {};
    const full = String(r.label ?? r.display_name ?? r.name ?? r.title ?? r.model_label ?? r.model_key ?? r.subagent_key ?? r.project_name ?? r.project_id ?? r.session_id ?? r.id ?? "\u2014");
    const shortRaw = String(r.short_label ?? r.shortLabel ?? r.abbr ?? "").trim();
    return { full, short: shortRaw && shortRaw !== full ? shortRaw : "", sub: String(r.sublabel ?? r.meta ?? "").trim() };
  }
  const resolveSoloKey = (r) => String((r && (r.solo_key ?? r.soloKey ?? r.key ?? r.model_key ?? r.subagent_key ?? r.project_id ?? r.session_id ?? r.id ?? r.label ?? r.name)) ?? "").trim();

  function renderActionsHtml(row, key, ctx) {
    if (ctx.isDepSummary) return "\u2014";
    const list = row && Array.isArray(row.actions) ? row.actions : null;
    if (list && list.length) {
      return list.filter((a) => a && typeof a === "object" && a.label).map((a) => {
        const cls = `v9-row-action-btn${a.cls ? ` ${String(a.cls).replace(/[^a-zA-Z0-9_\-\s]/g, "")}` : ""}`;
        const aria = a.ariaLabel || a.title || `${a.label} ${resolveEntityLabels(row).full}`;
        return `<button type="button" class="${esc(cls)}" data-row-action="${esc(a.action || a.id || "open")}" data-action-key="${esc(a.key || key || "")}" title="${esc(a.title || aria)}" aria-label="${esc(aria)}">${esc(a.label)}</button>`;
      }).join("");
    }
    if (key && (ctx.hasActionHandler || row.can_scope || row.can_inspect)) {
      const act = ctx.norm === "projects" && !ctx.scoped ? "scope" : "inspect", lbl = act === "scope" ? "Scope" : "Open";
      return `<button type="button" class="v9-row-action-btn" data-row-action="${act}" data-action-key="${esc(key)}" aria-label="${esc(`${lbl} ${resolveEntityLabels(row).full}`)}">${lbl}</button>`;
    }
    return "\u2014";
  }

  const td = (cls, val, body, title, colKey) => {
    const v = val == null ? "" : String(val);
    return `<td class="${esc(cls)}"${colKey ? ` data-col="${esc(colKey)}"` : ""} data-value="${esc(v)}" data-sort-val="${esc(v)}"${title ? ` title="${esc(title)}"` : ""}>${body}</td>`;
  };
  const intTd = (cls, n) => td(cls, n != null ? Math.round(n) : "", esc(formatInt(n)));
  const cmpTd = (cls, n, unit) => td(cls, n != null ? Math.round(n) : "", esc(formatCompact(n)), n != null ? `${formatInt(n)} ${unit}` : "");
  const pctTd = (cls, n) => td(cls, n != null ? n.toFixed(2) : "", esc(formatPct(n)));
  const usdTd = (cls, n) => td(cls, n != null ? n.toFixed(4) : "", esc(formatUsd(n)));

  function renderColCellHtml(col, row, m, scale, bundleLive, ctx) {
    const k = col.key, c = col.cls;
    if (k === "tok_per_step") { const tps = extractSpanTps(row); return td(c, tps > 0 ? tps.toFixed(2) : "", renderTrendBarHtml(row, scale, bundleLive, { color: ctx.color, overallAvg: ctx.overallAvg })); }
    if (k === "tokens") return cmpTd(c, m.tokens, "tokens");
    if (k === "steps") return cmpTd(c, m.steps, "steps");
    if (k === "tokens_pct") return pctTd(c, m.tokensPct);
    if (k === "steps_pct") return pctTd(c, m.stepsPct);
    if (k === "calls") return intTd(c, m.calls);
    if (k === "errors") return intTd(c, m.errors);
    if (k === "cache_hit_pct") return pctTd(c, m.cacheHitPct);
    if (k === "runs") return intTd(c, m.runs);
    if (k === "sessions") return intTd(c, m.sessions);
    if (k === "input_tokens") return cmpTd(c, m.inputTokens, "input tokens");
    if (k === "output_tokens") return cmpTd(c, m.outputTokens, "output tokens");
    if (k === "direct_api_usd") return usdTd(c, m.directUsd);
    if (k === "market_value_usd") return usdTd(c, m.marketUsd);
    if (k === "avg_steps") {
      const avg = m.avgSteps != null ? m.avgSteps : (m.runs != null && m.runs > 0 && m.steps != null ? m.steps / m.runs : null);
      return td(c, avg != null ? avg.toFixed(2) : "", esc(avg != null ? avg.toFixed(1).replace(/\.0$/, "") : "\u2014"));
    }
    if (k === "dominant_model") {
      const dm = parseModelAndEffort(row);
      if (!dm.model) return td(c, "", "\u2014", "", "dominant_model");
      const effCls = { H: "high", M: "mid", L: "low" }[dm.effort] || "", effLbl = { H: "High", M: "Medium", L: "Low" }[dm.effort] || "";
      const pill = effCls ? `<span class="v9-effort-pill is-${effCls}" data-effort="${effCls}" aria-label="Effort ${effLbl}">${dm.effort}</span>` : "";
      return td(c, dm.model, `${pill}<span class="v9-dom-model">${esc(dm.model)}</span>`, dm.model, "dominant_model");
    }
    if (k === "status") {
      const st = String(row.status ?? (row.live === true ? "Live" : row.archived === true ? "Archived" : "")).trim();
      return td(c, st, st ? `<span class="v9-row-status">${esc(st)}</span>` : "\u2014");
    }
    if (k === "age") { const ag = formatAge(row); return td(c, ag.sort, esc(ag.text)); }
    if (k === "rate") { const rt = formatRate(row); return td(c, rt.sort, esc(rt.text)); }
    if (k === "actions") return td(c, "", renderActionsHtml(row, ctx.key, ctx));
    return td(c, "", "\u2014");
  }

  function resolveSortState(cfg, tableId) {
    if (cfg && cfg.sortState && cfg.sortState.key) return { key: String(cfg.sortState.key), dir: cfg.sortState.dir === "asc" ? "asc" : "desc" };
    const s = V9.TableSort && typeof V9.TableSort.getSort === "function" ? V9.TableSort.getSort(tableId) : null;
    return s && s.key ? { key: String(s.key), dir: s.dir === "asc" ? "asc" : "desc" } : { key: "tokens", dir: "desc" };
  }

  function renderTableHeadHtml(tableId, cols, scale, sortState) {
    const scaleLbl = formatCompact(scale.max);
    const ths = cols.map((col) => {
      const clsAttr = col.cls ? ` class="${esc(col.cls)}"` : "";
      if (!col.sortable) return `<th scope="col" data-col="${esc(col.key)}"${clsAttr}>${esc(col.label)}</th>`;
      const ariaSort = sortState && sortState.key === col.key ? (sortState.dir === "asc" ? "ascending" : "descending") : "";
      const isTps = col.key === "tok_per_step";
      const lblHtml = isTps ? `${esc(col.label)} <span class="v9-th-scale">0\u2013${esc(scaleLbl)}</span>` : esc(col.label);
      const btnAria = isTps ? ` aria-label="${esc(`Sort by tokens per step, scale 0 to ${scaleLbl}`)}"` : "";
      return `<th scope="col"${clsAttr}${ariaSort ? ` aria-sort="${ariaSort}"` : ""}><button type="button" class="v9-sort-btn v9-th-sort-btn v9-th-sort" data-sort-table="${esc(tableId)}" data-sort-key="${esc(col.key)}" data-default-dir="${esc(col.defaultDir)}" aria-description="Sortable"${btnAria}><span class="v9-th-lbl">${lblHtml}</span>${SORT_IND_SVG}</button></th>`;
    });
    return `<thead><tr>${ths.join("")}</tr></thead>`;
  }

  function renderDataRowHtml(row, scale, bundleLive, cols, ctx, soloKey, isDepChild, depGroupId) {
    const lbls = resolveEntityLabels(row), key = resolveSoloKey(row);
    const explicitCol = resolveExplicitColor(row, { bundle: ctx.bundle }), swatchCol = safeCol(explicitCol);
    const hasSolo = soloKey !== "", isSoloed = hasSolo && key !== "" && key === soloKey, isMuted = hasSolo && !isSoloed;
    const cls = `v9-opp-row${isSoloed ? " is-soloed" : ""}${isMuted ? " is-solo-muted" : ""}${isDepChild ? " is-deprecated-child" : ""}`;
    const nameHtml = lbls.short ? `<span class="v9-opp-lbl-short">${esc(lbls.short)}</span><span class="v9-opp-lbl-full">${esc(lbls.full)}</span>` : `<span class="v9-opp-lbl">${esc(lbls.full)}</span>`;
    const rowCtx = Object.assign({}, ctx, { color: explicitCol, key, isDepSummary: false }), m = extractMetrics(row);
    const first = td(cols[0].cls, lbls.full, `<div class="v9-opp-entity" title="${esc(lbls.full)}"><span class="v9-opp-swatch" style="background:${swatchCol}" aria-hidden="true"></span><span class="v9-opp-entity-txt">${nameHtml}${lbls.sub ? `<span class="v9-opp-sub">${esc(lbls.sub)}</span>` : ""}</span></div>`);
    return `<tr class="${cls}" data-solo-key="${esc(key)}"${isDepChild && depGroupId ? ` data-dep-group="${esc(depGroupId)}"` : ""} tabindex="0" data-soloed="${isSoloed ? "true" : "false"}">${first}${cols.slice(1).map((c) => renderColCellHtml(c, row, m, scale, bundleLive, rowCtx)).join("")}</tr>`;
  }

  function renderDepToggleRowHtml(summaryRow, scale, bundleLive, cols, ctx, expanded, depGroupId) {
    const lbls = resolveEntityLabels(summaryRow), col = optSafeCol(summaryRow.color) || "var(--text-muted, #64748B)";
    const count = optNum(summaryRow.deprecated_count) ?? optNum(summaryRow.count);
    const text = lbls.full !== "\u2014" ? lbls.full : `Deprecated${count != null ? ` (${Math.round(count)})` : ""}`;
    const rowCtx = Object.assign({}, ctx, { color: col, key: "", isDepSummary: true }), m = extractMetrics(summaryRow);
    const first = td(cols[0].cls, text, `<button type="button" class="v9-opp-dep-toggle" aria-expanded="${expanded ? "true" : "false"}" data-dep-target="${esc(depGroupId)}">${CHEVRON_SVG}<span class="v9-opp-swatch is-deprecated" style="background:${col}" aria-hidden="true"></span><span class="v9-opp-lbl">${esc(text)}</span></button>`);
    return `<tr class="v9-opp-dep-row${expanded ? " is-expanded" : ""}">${first}${cols.slice(1).map((c) => renderColCellHtml(c, summaryRow, m, scale, bundleLive, rowCtx)).join("")}</tr>`;
  }

  function renderTableHtml(cfg) {
    const c = cfg && typeof cfg === "object" ? cfg : {};
    const kind = Object.prototype.hasOwnProperty.call(KIND_META, c.kind) ? c.kind : "models";
    const meta = KIND_META[kind], tableId = String(c.tableId || `opp_${kind}`), caption = String(c.caption || meta.caption);
    const bundleLive = c.bundleLive !== false, soloKey = typeof c.soloKey === "string" ? c.soloKey.trim() : "";
    const showDep = c.showDeprecated !== false, expDep = c.expandedDeprecated === true, depGroupId = `${tableId}-dep-rows`;
    const activeRows = [], depRows = [];
    let preAggDep = null;
    (Array.isArray(c.rows) ? c.rows : []).forEach((row) => {
      if (!row || typeof row !== "object") return;
      if (isDepGroup(row)) preAggDep = row; else if (isDepRow(row)) depRows.push(row); else activeRows.push(row);
    });
    const depSummary = showDep ? (preAggDep || (depRows.length ? aggregateDeprecatedRows(depRows, bundleLive) : null)) : null;
    const depChildren = preAggDep && Array.isArray(preAggDep.children) ? preAggDep.children : depRows;
    const ov = optNum(c.overallAvg), overallAvg = c.overallAvg !== undefined ? (ov != null && ov > 0 ? ov : null) : computeOverallAvg(activeRows.length ? activeRows : depChildren);
    const scaleRows = activeRows.concat(depSummary ? (expDep ? depChildren : [Object.assign({}, depSummary, { expanded: false })]) : []);
    const baseScale = c.scale ? normalizeScale(c.scale) : computeTrendScale(scaleRows, bundleLive);
    const scale = !c.scale && overallAvg != null && overallAvg > baseScale.max ? { max: pickNiceMax(overallAvg) } : baseScale;
    const cols = getColumns(kind, activeRows.concat(depChildren), { scoped: c.scoped === true });
    const ctx = { norm: meta.norm, scoped: c.scoped === true, bundle: c.bundle || null, overallAvg, hasActionHandler: typeof c.onAction === "function" || c.showActions === true };
    const bodyParts = activeRows.map((row) => renderDataRowHtml(row, scale, bundleLive, cols, ctx, soloKey, false, ""));
    if (depSummary) {
      bodyParts.push(renderDepToggleRowHtml(depSummary, scale, bundleLive, cols, ctx, expDep, depGroupId));
      if (expDep) depChildren.forEach((row) => bodyParts.push(renderDataRowHtml(row, scale, bundleLive, cols, ctx, soloKey, true, depGroupId)));
    }
    const tbody = bodyParts.length ? bodyParts.join("") : `<tr class="v9-opp-empty"><td colspan="${cols.length}">${esc(String(c.emptyText || "No rows available."))}</td></tr>`;
    return `<div class="v9-opp-table-wrap" role="region" aria-label="${esc(caption || meta.region)}" tabindex="0"><table class="v9-table v9-opp-table" data-v9-table="${esc(tableId)}" data-opp-kind="${esc(kind)}"><caption class="v9-sr-only">${esc(caption)}</caption>${renderTableHeadHtml(tableId, cols, scale, resolveSortState(c, tableId))}<tbody>${tbody}</tbody></table></div>`;
  }

  const boundOpts = new WeakMap();
  const eventEl = (ev) => (ev && ev.target ? (ev.target.nodeType === 3 ? ev.target.parentElement : ev.target) : null);

  function bindTableEvents(containerEl, opts) {
    if (!containerEl || typeof containerEl.addEventListener !== "function") return;
    boundOpts.set(containerEl, opts && typeof opts === "object" ? opts : {});
    if (containerEl.dataset && containerEl.dataset.oppBound === "1") return;
    if (containerEl.dataset) containerEl.dataset.oppBound = "1";
    containerEl.addEventListener("click", (ev) => {
      const cur = boundOpts.get(containerEl) || {}, target = eventEl(ev);
      if (!target || typeof target.closest !== "function") return;
      const sortBtn = target.closest(".v9-sort-btn, .v9-th-sort-btn, button[data-sort-key]");
      if (sortBtn && containerEl.contains(sortBtn)) {
        const colKey = sortBtn.getAttribute("data-sort-key") || "";
        if (colKey && typeof cur.onSort === "function") { ev.stopPropagation(); cur.onSort(colKey, sortBtn); }
        return;
      }
      const depBtn = target.closest(".v9-opp-dep-toggle");
      if (depBtn && containerEl.contains(depBtn)) { ev.stopPropagation(); if (typeof cur.onToggleDeprecated === "function") cur.onToggleDeprecated(depBtn); return; }
      const actBtn = target.closest(".v9-row-action-btn, [data-row-action]");
      if (actBtn && containerEl.contains(actBtn)) {
        ev.stopPropagation();
        if (typeof cur.onAction === "function") cur.onAction(actBtn.getAttribute("data-row-action") || "", actBtn.getAttribute("data-action-key") || "", actBtn, ev);
        return;
      }
      const rowEl = target.closest(".v9-opp-row");
      if (rowEl && containerEl.contains(rowEl)) {
        const interactive = target.closest("a, button, input, select, textarea");
        if (interactive && interactive !== rowEl && rowEl.contains(interactive)) return;
        const key = rowEl.getAttribute("data-solo-key") || "";
        if (key && typeof cur.onSolo === "function") cur.onSolo(key, rowEl);
      }
    });
    containerEl.addEventListener("keydown", (ev) => {
      const cur = boundOpts.get(containerEl) || {}, target = eventEl(ev);
      if (!ev || (ev.key !== "Enter" && ev.key !== " " && ev.key !== "Spacebar")) return;
      if (!target || typeof target.closest !== "function" || (target.matches && target.matches("button, a, input, select, textarea"))) return;
      const rowEl = target.closest(".v9-opp-row");
      if (rowEl && target === rowEl && containerEl.contains(rowEl)) {
        ev.preventDefault();
        const key = rowEl.getAttribute("data-solo-key") || "";
        if (key && typeof cur.onSolo === "function") cur.onSolo(key, rowEl);
      }
    });
  }

  V9.OpposingCaliper = {
    NICE_CEILINGS, extractSubTps, computeOverallAvg, computeTrendScale, formatCompact, formatTokPerStep,
    renderTrendBarHtml, buildTrendBarDom, getColumns, renderTableHtml, bindTableEvents,
    computeOpposingScale: computeTrendScale, renderCellHtml: renderTrendBarHtml,
  };
})();
