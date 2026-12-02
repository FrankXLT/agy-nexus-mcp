/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 — Analytics Orchestration, YTD Trim, Cadence Sync, Wire Schemas & Atomic Hydration */
(() => {
  const V9 = window.AgyV9;
  const SHORT_MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  const SERIES_ARRAYS = ["dates", "values", "token_values", "cost_values", "steps_series", "tokens_series", "cost_series"];
  const SERIES_LAYERS = ["layers", "token_layers", "cost_layers"];
  const hydrationMeta = new WeakMap();
  let hydrationState = { bundle: null, io: null, ioCtor: null, nodes: new Set() };

  function formatResetCountdown(bucket, kind) {
    if (!bucket || typeof bucket !== "object") return "No LS data";
    if (!bucket.has_active_reset || !bucket.reset_time) {
      return Number(bucket.used_pct || 0) > 0.05 ? "Active · no timer" : "Standby · 100% left";
    }
    const targetMs = Date.parse(String(bucket.reset_time));
    if (!Number.isFinite(targetMs)) return "Timer active";
    const diffMs = targetMs - Date.now();
    if (diffMs <= 0) return "Reset due";
    const totalMin = Math.max(1, Math.floor(diffMs / 60000));
    const totalHr = Math.floor(totalMin / 60), remMin = totalMin % 60;
    const days = Math.floor(totalHr / 24), remHr = totalHr % 24;
    const rel = days >= 1 ? `in ${days}d ${remHr}h` : (totalHr >= 1 ? `in ${totalHr}h ${remMin}m` : `in ${totalMin}m`);
    let clock = "";
    try {
      const fmtOpts = (kind === "weekly" || days >= 1)
        ? { weekday: "short", hour: "numeric", minute: "2-digit" }
        : { hour: "numeric", minute: "2-digit" };
      clock = new Intl.DateTimeFormat(undefined, fmtOpts).format(new Date(targetMs));
    } catch (_err) { clock = ""; }
    return clock ? `${rel} (${clock})` : rel;
  }

  function formatSnapshotAge(ageSec) {
    if (ageSec == null || !Number.isFinite(Number(ageSec))) return "offline";
    const s = Math.max(0, Number(ageSec));
    if (s < 90) return "live";
    if (s < 3600) return `${Math.round(s / 60)}m ago`;
    if (s < 86400) return `${Math.round(s / 3600)}h ago`;
    return `${Math.round(s / 86400)}d ago`;
  }

  function renderKpiCards(b) {
    const grid = document.getElementById("v9KpiGrid");
    if (!grid) return;
    if (b && b.project_scope && V9.ProjectView && V9.ProjectView.renderProjectKpis(b)) return;
    if (grid.classList) grid.classList.remove("is-two-up");
    const metric = (V9.state && V9.state.metric) || "steps";
    if (V9.QuotaCards && V9.QuotaCards.renderFourTileSummaryStrip) {
      V9.QuotaCards.renderFourTileSummaryStrip(b, metric);
    }
  }

  function renderBootSummary(bootDoc) {
    if (!bootDoc) return;
    if (V9.state && (V9.state.selectedProjectId || V9.state.soloProject)) return;
    const metric = (V9.state && V9.state.metric) || "steps";
    if (V9.QuotaCards && V9.QuotaCards.renderBootSummary) {
      V9.QuotaCards.renderBootSummary(bootDoc, metric);
    }
  }

  function sliceSeriesBlock(src, cutIdx) {
    if (!src || typeof src !== "object" || cutIdx <= 0) return src;
    const out = Object.assign({}, src);
    SERIES_ARRAYS.forEach((k) => { if (Array.isArray(src[k])) out[k] = src[k].slice(cutIdx); });
    SERIES_LAYERS.forEach((lk) => {
      if (src[lk] && typeof src[lk] === "object") {
        const m = {};
        Object.keys(src[lk]).forEach((sk) => { m[sk] = Array.isArray(src[lk][sk]) ? src[lk][sk].slice(cutIdx) : src[lk][sk]; });
        out[lk] = m;
      }
    });
    return out;
  }

  function findFirstNonZeroIndex(bundle) {
    const vel = bundle && bundle.velocity_series, mod = bundle && bundle.model_series;
    const dates = (vel && Array.isArray(vel.dates) && vel.dates) || (mod && Array.isArray(mod.dates) && mod.dates) || [];
    if (!dates.length) return { dates, idx: -1 };
    const layerArrays = [];
    if (mod) SERIES_LAYERS.forEach((lk) => {
      if (mod[lk] && typeof mod[lk] === "object") Object.values(mod[lk]).forEach((arr) => { if (Array.isArray(arr)) layerArrays.push(arr); });
    });
    for (let i = 0; i < dates.length; i += 1) {
      const hasVel = vel && (Number((vel.values && vel.values[i]) || 0) > 0 || Number((vel.token_values && vel.token_values[i]) || 0) > 0 || Number((vel.cost_values && vel.cost_values[i]) || 0) > 0);
      if (hasVel || layerArrays.some((arr) => Number(arr[i] || 0) > 0)) return { dates, idx: i };
    }
    return { dates, idx: -1 };
  }

  function applyYtdTrim(bundle) {
    if (!bundle || typeof bundle !== "object") return bundle;
    const p = bundle.period || {};
    const tf = String(p.timeframe || (V9.state && V9.state.timeframe) || "").toLowerCase();
    const hm = String(p.horizon_mode || (V9.state && V9.state.mode) || "").toLowerCase();
    const trimEnabled = V9.state ? V9.state.ytdTrimEmpty !== false : true;
    if (tf !== "year" || hm !== "to_date" || !trimEnabled) return bundle;
    const { dates, idx } = findFirstNonZeroIndex(bundle);
    if (idx <= 0 || !dates.length) return bundle;
    const monthPrefix = String(dates[idx] || "").slice(0, 7);
    let cutIdx = idx;
    if (/^\d{4}-\d{2}$/.test(monthPrefix)) {
      const monthStart = dates.findIndex((d) => String(d || "").startsWith(monthPrefix));
      if (monthStart >= 0) cutIdx = monthStart;
    }
    if (cutIdx <= 0) return bundle;
    const out = Object.assign({}, bundle);
    ["velocity_series", "model_series", "subagent_series", "workspace_series", "project_sessions_series"].forEach((key) => {
      if (bundle[key]) out[key] = sliceSeriesBlock(bundle[key], cutIdx);
    });
    if (bundle.project_hierarchy && typeof bundle.project_hierarchy === "object") {
      const ph = sliceSeriesBlock(bundle.project_hierarchy, cutIdx);
      if (Array.isArray(ph.top_projects)) {
        ph.top_projects = ph.top_projects.map((pr) => {
          const np = sliceSeriesBlock(pr, cutIdx);
          if (Array.isArray(np.sessions)) np.sessions = np.sessions.map((s) => sliceSeriesBlock(s, cutIdx));
          return np;
        });
      }
      if (ph.other_projects) {
        ph.other_projects = Array.isArray(ph.other_projects)
          ? ph.other_projects.map((pr) => sliceSeriesBlock(pr, cutIdx))
          : sliceSeriesBlock(ph.other_projects, cutIdx);
      }
      out.project_hierarchy = ph;
    }
    return out;
  }

  function syncYtdTrimButton(b, rerenderFn, actions) {
    const btn = document.getElementById("v9YtdTrimBtn");
    if (!btn) return;
    const p = (b && b.period) || {};
    const tf = String(p.timeframe || (V9.state && V9.state.timeframe) || "month").toLowerCase();
    const hm = String(p.horizon_mode || (V9.state && V9.state.mode) || "to_date").toLowerCase();
    const isYtd = tf === "year" && hm === "to_date";
    btn.classList?.toggle?.("hidden", !isYtd);
    const active = !(V9.state && V9.state.ytdTrimEmpty === false);
    btn.setAttribute?.("aria-pressed", active ? "true" : "false");
    if (!btn.dataset) btn.dataset = {};
    btn._v9YtdClick = () => {
      const cur = !(V9.state && V9.state.ytdTrimEmpty === false);
      const next = typeof V9.saveYtdTrim === "function" ? V9.saveYtdTrim(!cur) : !cur;
      if (V9.state) V9.state.ytdTrimEmpty = next;
      btn.setAttribute?.("aria-pressed", next ? "true" : "false");
      const raw = (V9.state && V9.state.bundle) || b;
      if (typeof rerenderFn === "function") rerenderFn();
      else if (raw) renderAnalytics(raw, rerenderFn, actions);
    };
    if (btn.dataset.v9YtdBound !== "1") {
      btn.dataset.v9YtdBound = "1";
      btn.addEventListener?.("click", () => btn._v9YtdClick && btn._v9YtdClick());
    }
  }

  function resolveCadenceTag(b) {
    const ms = (b && (b.model_series || b.velocity_series || b.subagent_series)) || {};
    const p = (b && b.period) || {};
    const msRes = String(ms.resolution || "").toLowerCase(), pRes = String(p.resolution || "").toLowerCase();
    const dates = Array.isArray(ms.dates) ? ms.dates : [];
    if (dates.length) {
      const daySet = new Set();
      let hasHours = false;
      dates.forEach((d) => {
        const s = String(d || "").trim();
        if (/(?:T|\s)\d{2}(?::\d{2})?$/.test(s)) hasHours = true;
        daySet.add(s.slice(0, 10));
      });
      if (daySet.size > 92 || msRes.includes("week") || pRes.includes("week") || Number(ms.step_hours || 0) >= 168) return "(Weekly)";
      if (daySet.size <= 3 && (hasHours || msRes === "1h" || msRes === "hourly" || pRes === "1h" || pRes === "hourly")) return "(Hourly)";
      return "(Daily)";
    }
    if (msRes.includes("week") || pRes.includes("week") || Number(ms.step_hours || 0) >= 168) return "(Weekly)";
    if (msRes === "1h" || msRes.includes("hour") || pRes === "1h" || pRes.includes("hour") || Number(ms.step_hours || 0) === 1) return "(Hourly)";
    const tf = String(p.timeframe || (V9.state && V9.state.timeframe) || "").toLowerCase();
    const days = Number(p.total_days || p.window_days || 0);
    return tf === "year" && (days === 0 || days > 92) ? "(Weekly)" : "(Daily)";
  }

  function syncCadenceTags(viewB) {
    const tagText = resolveCadenceTag(viewB);
    ["v9ModelCadenceTag", "v9SubCadenceTag"].forEach((id) => {
      const el = document.getElementById(id);
      if (el) el.textContent = tagText;
    });
    const projTag = document.getElementById("v9ProjCadenceTag"), projTitle = document.getElementById("v9ProjPlotTitle");
    if (projTag) {
      projTag.textContent = tagText;
    } else if (projTitle) {
      const base = String(projTitle.textContent || "").replace(/\s*\((?:Hourly|Daily|Weekly)\)\s*$/i, "").trim()
        || (viewB && viewB.project_scope ? "Project Sessions" : "Top Projects");
      if (typeof projTitle.innerHTML === "string" && typeof document.createElement === "function") {
        projTitle.innerHTML = `<span id="v9ProjPlotLabel">${V9.escHtml(base)}</span> <span id="v9ProjCadenceTag" class="v9-cadence-tag">${V9.escHtml(tagText)}</span>`;
      }
      if (!String(projTitle.textContent || "").includes(tagText)) projTitle.textContent = `${base} ${tagText}`;
    }
  }

  function formatWireServerStatus(s) {
    if (s && s.scope) return String(s.scope);
    if (s && s.disabled_in_config) return "Disabled (observed)";
    if (s && (s.measured_runtime || s.schema_source === "live_tools_list")) return "Enabled · Live";
    return "Enabled · Cached";
  }

  function renderWireSchemaHtml(wire, bundle) {
    const hs = (wire && wire.protocol_handshakes) || {};
    const servers = Array.isArray(hs.schema_servers) ? hs.schema_servers
      : (Array.isArray(wire && wire.schema_servers) ? wire.schema_servers : []);
    const totTok = Number(hs.total_schema_tokens || 0), totKb = Number(hs.total_schema_kb || 0);
    const totSrv = Number(hs.total_servers || servers.length || 0);
    const totTools = Number(hs.total_tools || servers.reduce((acc, s) => acc + Number((s && s.tool_count) || 0), 0) || 0);
    const other = hs.other_servers;
    if (!servers.length && totTok <= 0 && totKb <= 0) return "";

    const am = bundle?.quota_and_pools?.active_mainchat_model;
    const amStr = typeof am === "object" ? `${am?.pool || ""} ${am?.model_key || ""} ${am?.label || ""}` : String(am || "");
    const ctxTok = Number(hs.context_window || (/(claude|opus|sonnet|haiku|partner)/i.test(amStr) ? 200000 : 1048576));
    const ctxLbl = ctxTok >= 1000000 ? "1M ctx" : `${Math.round(ctxTok / 1000)}k ctx`;
    const ovhPct = hs.turn_overhead_pct != null ? Number(hs.turn_overhead_pct) : (ctxTok > 0 ? (totTok / ctxTok) * 100 : 0);
    const ovhStr = ovhPct > 0 && ovhPct < 0.1 ? "<0.1%" : `${ovhPct.toFixed(1)}%`;

    const summaryBar = `<div class="v9-wire-summary-bar">`
      + `<span><strong>${V9.fmtNum(totSrv)}</strong> enabled server${totSrv === 1 ? "" : "s"}</span>`
      + `<span><strong>${V9.fmtNum(totTools)}</strong> tools</span>`
      + `<span><strong>~${V9.fmtNum(totTok)}</strong> tokens (${totKb.toFixed(1)} KB)</span>`
      + `<span><strong>${V9.escHtml(ovhStr)}</strong> turn overhead (${V9.escHtml(ctxLbl)})</span>`
      + `</div>`;
    const rows = servers.map((s) => `<tr><td>${V9.escHtml((s && s.server) || "mcp")}</td>`
      + `<td class="num">${V9.fmtNum((s && s.tool_count) || 0)}</td>`
      + `<td class="num">~${V9.fmtNum((s && s.schema_tokens) || 0)} (${Number((s && s.schema_kb) || 0).toFixed(1)} KB)</td>`
      + `<td>${V9.escHtml(formatWireServerStatus(s))}</td></tr>`);
    if (other && Number(other.count || 0) > 0) {
      rows.push(`<tr><td>+${V9.fmtNum(other.count)} other</td><td class="num">${V9.fmtNum(other.tool_count || 0)}</td>`
        + `<td class="num">~${V9.fmtNum(other.schema_tokens || 0)} (${Number(other.schema_kb || 0).toFixed(1)} KB)</td><td>Enabled rollup</td></tr>`);
    }
    const detailsHtml = rows.length
      ? `<details class="v9-wire-details"><summary class="v9-wire-summary-toggle">Enabled MCP Servers (${V9.fmtNum(totSrv)}) · ~${V9.fmtNum(totTok)} tokens</summary>`
        + `<div class="va-table-wrap"><table class="va-data-table v9-wire-table"><thead><tr><th scope="col">Server</th><th scope="col" class="num">Tools</th><th scope="col" class="num">Est. Tokens</th><th scope="col">Scope / Status</th></tr></thead>`
        + `<tbody>${rows.join("")}</tbody></table></div></details>`
      : "";
    return `<div id="v9WireMeta" class="v9-wire-schemas">${summaryBar}${detailsHtml}</div>`;
  }

  function renderWireSection(b) {
    const wire = (b && b.wire_telemetry) || {};
    const subEl = document.getElementById("v9WireSub"), clientHost = document.getElementById("v9WireClientHost");
    const callsHost = document.getElementById("v9WireCallsHost"), callsDrawer = document.getElementById("v9WireCallsDrawer");
    const calls = Array.isArray(wire.recent_calls) ? wire.recent_calls : [];
    const totalCalls = Number(wire.total_recorded_calls || calls.length || 0);
    if (subEl) {
      const warmup = calls.length === 0 ? " · Warming up — 0 samples collected" : "";
      subEl.textContent = `${totalCalls} calls · avg ${(wire.avg_kb || 0).toFixed(2)} KB · max ${(wire.max_kb || 0).toFixed(2)} KB · ${wire.budget_compliance_pct != null ? `${wire.budget_compliance_pct}%` : "100%"} <= 20 KB${warmup}`;
    }
    if (clientHost) {
      const entries = Object.entries(wire.by_product || {}), hs = wire.protocol_handshakes || {};
      const items = entries.map(([name, info], idx) => `<span class="v9-wire-client-item"><span class="v9-swatch-dot" style="background:${V9.getSeriesColor(idx)}"></span><span>${V9.escHtml(name)}: ${V9.fmtNum(info.calls || 0)} (${V9.fmtNum(info.tokens || 0)} tok)</span></span>`).join("");
      clientHost.innerHTML = `<div class="v9-wire-clients">${items || `<span class="va-meta-inline">No client calls recorded yet.</span>`}</div>`
        + `<div class="va-meta-inline v9-wrap-anywhere">Protocol handshakes (excluded): ${hs.calls || 0} calls · ${V9.fmtBytes(hs.bytes || 0)} · tools/list ${(hs.tools_list_kb || 0).toFixed(1)} KB</div>`
        + `${renderWireSchemaHtml(wire, b)}`;
    }
    if (callsDrawer) {
      callsDrawer.hidden = !calls.length;
      if (!calls.length) { callsDrawer.open = false; callsDrawer.setAttribute?.("hidden", ""); }
      else callsDrawer.removeAttribute?.("hidden");
    }
    if (callsHost) {
      const recent = calls.slice(0, 15);
      callsHost.innerHTML = recent.length
        ? `<table class="v9-table booktabs"><thead><tr><th>Call &amp; Client</th><th class="num">Size / ms</th><th>Budget</th></tr></thead><tbody>${recent.map((c) => `<tr><td><div class="v9-cell-main v9-wrap-anywhere">${V9.escHtml(c.tool || c.rpc)}</div><div class="v9-cell-sub v9-wrap-anywhere">${V9.escHtml(String(c.ts || "").slice(11, 19))} · ${V9.escHtml(c.product || "—")}</div></td><td class="num"><div>${Number(c.kb || 0).toFixed(2)} KB</div><div class="v9-cell-sub">${Math.round(Number(c.duration_ms || 0))} ms</div></td><td><span class="va-pill" data-variant="status" data-state="${c.under_20kb_budget === false ? "fault" : "nominal"}">${c.under_20kb_budget === false ? "OVER 20KB" : "OK"}</span></td></tr>`).join("")}</tbody></table>`
        : "";
    }
  }

  function renderHealthSection(b) {
    if (b && b.project_scope && V9.ProjectView && V9.ProjectView.renderProjectHealthDrawer(b)) return;
    const titleEl = document.getElementById("v9HealthDrawerTitle");
    if (titleEl) titleEl.textContent = "Workstation Code Health, Routing & 3-2-1 Backup";
    const ch = (b && b.code_health) || {}, rt = (b && b.routing_telemetry) || {}, bk = (b && b.backup_321) || {};
    const mh = ch.modular_hygiene || {};
    const sumEl = document.getElementById("v9HealthSummary"), bodyEl = document.getElementById("v9HealthBody");
    const over650 = Number(mh.violations_over_650 || 0);
    if (sumEl) sumEl.textContent = `${mh.compliant_500 || 0}/${mh.total_modules || 0} <=500L · ${over650} >650L · Slots ${rt.active_slots || 0} · Backup ${bk.short_sha || "—"}`;
    if (!bodyEl) return;
    const watch = Array.isArray(mh.watchlist_and_exceptions) ? mh.watchlist_and_exceptions.slice(0, 12) : [];
    bodyEl.innerHTML = `<div class="v9-health-strip" style="padding-block:0.5rem">`
      + `<span>Release: ${V9.escHtml((ch.version && ch.version.status_label) || (b && b.version) || "4.9.0")}</span>`
      + `<span>Praxis Symbols: ${(ch.polyglot_health && ch.polyglot_health.total_symbols) || 0}</span>`
      + `<span>Pinned Slots: ${rt.active_slots || 0} (${rt.pinned_calls || 0} pinned / ${rt.auto_resolved_calls || 0} auto)</span>`
      + `<span>3-2-1 Backup: ${V9.escHtml(bk.status_label || "—")} (${V9.escHtml(bk.age || "—")})</span></div>`
      + `<div class="va-table-wrap v9-table-scroll" tabindex="0" role="region" aria-label="Module size watchlist"><table class="v9-table booktabs">`
      + `<thead><tr><th>Module</th><th class="num">Lines</th><th class="num">Symbols</th><th class="num">&gt;100L Fns</th><th>Status</th></tr></thead>`
      + `<tbody>${watch.map((m) => `<tr><td>${V9.escHtml(m.name)}</td><td class="num">${m.lines || 0}</td><td class="num">${m.symbols || 0}</td><td class="num">${m.long_functions || 0}</td>`
      + `<td><span class="va-pill" data-variant="status" data-state="${m.lines > 650 ? "fault" : (m.lines > 500 ? "warn" : "nominal")}">${V9.escHtml(m.status || "ok")}</span></td></tr>`).join("")}</tbody></table></div>`;
  }

  function isAboveOrNearFold(el) {
    if (!el || typeof el.getBoundingClientRect !== "function") return true;
    const r = el.getBoundingClientRect();
    if (!r || (r.top === 0 && r.bottom === 0 && r.height === 0)) return true;
    const vh = Number((typeof window !== "undefined" && window.innerHeight) || 900);
    return r.top <= vh + 240;
  }

  function getBelowFoldObserver() {
    const IO = typeof IntersectionObserver === "function" ? IntersectionObserver
      : (typeof window !== "undefined" && typeof window.IntersectionObserver === "function" ? window.IntersectionObserver : null);
    if (!IO) return null;
    if (hydrationState.io && hydrationState.ioCtor === IO) return hydrationState.io;
    hydrationState.ioCtor = IO;
    hydrationState.io = new IO((entries) => {
      const curB = hydrationState.bundle;
      if (!curB || (!(V9.isLiveAuthenticated ? V9.isLiveAuthenticated() : Boolean(V9.state && !V9.state.demoMode && (V9.state.sessionUnlocked || V9.state.passphrase))) && !V9.state?.demoMode)) return;
      let needsChartSync = false;
      (entries || []).forEach((entry) => {
        if (!entry || (!entry.isIntersecting && !(entry.intersectionRatio > 0))) return;
        const target = entry.target;
        hydrationState.io?.unobserve?.(target);
        const meta = hydrationMeta.get(target);
        if (!meta) return;
        meta.markHydrated();
        if (curB) meta.hydrate(curB);
        if (meta.hasChart) needsChartSync = true;
      });
      if (needsChartSync && curB && V9.Charts && typeof V9.Charts.renderAllCharts === "function") {
        V9.Charts.renderAllCharts(curB);
      }
    }, { rootMargin: "240px" });
    return hydrationState.io;
  }

  function resetHydration() {
    const clr = (n) => { if (!n) return; n.removeAttribute?.("data-v9-below-fold"); if (!n.dataset) n.dataset = {}; n.dataset.v9Hydrated = "0"; };
    hydrationState.bundle = null;
    hydrationState.io?.disconnect?.();
    hydrationState.io = null; hydrationState.ioCtor = null;
    hydrationState.nodes.forEach(clr); hydrationState.nodes.clear();
    if (typeof document !== "undefined") document.querySelectorAll?.("[data-v9-below-fold]")?.forEach(clr);
  }

  function scheduleBelowFoldGroup(spec, viewB, io) {
    const el = spec.getEl();
    if (el) hydrationState.nodes.add(el);
    spec.nodes().forEach((n) => { if (n) hydrationState.nodes.add(n); });
    const markHydrated = () => {
      spec.nodes().forEach((n) => {
        if (!n) return;
        if (!n.dataset) n.dataset = {};
        n.dataset.v9Hydrated = "1";
        n.removeAttribute?.("data-v9-below-fold");
      });
    };
    if (spec.forceSync && spec.forceSync(viewB)) {
      io?.unobserve?.(el);
      markHydrated();
      spec.hydrate(viewB);
      return;
    }
    if (spec.preShow) spec.preShow(el);
    const cleared = spec.isCleared ? spec.isCleared() : false;
    if (cleared && el && el.dataset) el.dataset.v9Hydrated = "0";
    const alreadyHydrated = Boolean(el && el.dataset && el.dataset.v9Hydrated === "1");
    if (!io || !el || alreadyHydrated || isAboveOrNearFold(el)) {
      io?.unobserve?.(el);
      markHydrated();
      spec.hydrate(viewB);
      return;
    }
    if (!el.dataset) el.dataset = {};
    el.dataset.v9Hydrated = "0";
    el.setAttribute?.("data-v9-below-fold", "1");
    hydrationMeta.set(el, { hydrate: spec.hydrate, markHydrated, hasChart: spec.hasChart });
    io.observe(el);
  }

  function hydrateBelowFoldSections(viewB) {
    hydrationState.bundle = viewB;
    const io = getBelowFoldObserver(), get = (id) => document.getElementById(id);
    const secPair = get("v9SecondaryPair"), cadCard = get("v9CadenceCard"), billCard = get("v9BillingCard");
    const wireCard = get("v9WireCard"), healthCard = get("v9HealthCard") || get("v9HealthDrawer"), errCard = get("v9ErrorsCard");
    [
      {
        getEl: () => errCard, nodes: () => [errCard], hasChart: true,
        forceSync: (b) => !b || !b.error_summary || Boolean(b.project_scope),
        preShow: (el) => el?.classList?.remove?.("hidden"),
        isCleared: () => Boolean(errCard && errCard.innerHTML === ""),
        hydrate: (b) => V9.ErrorsCard?.render?.(b),
      },
      {
        getEl: () => secPair || billCard || cadCard, nodes: () => [secPair, cadCard, billCard], hasChart: true,
        isCleared: () => Boolean(get("v9BillingBody")?.innerHTML === ""),
        hydrate: (b) => V9.Billing?.renderBillingCard?.(b),
      },
      {
        getEl: () => wireCard, nodes: () => [wireCard], hasChart: true,
        isCleared: () => Boolean(get("v9WireClientHost")?.innerHTML === ""),
        hydrate: (b) => renderWireSection(b),
      },
      {
        getEl: () => healthCard, nodes: () => [healthCard], hasChart: false,
        isCleared: () => Boolean(get("v9HealthBody")?.innerHTML === ""),
        hydrate: (b) => renderHealthSection(b),
      },
    ].forEach((spec) => scheduleBelowFoldGroup(spec, viewB, io));
  }

  function parseIsoParts(iso) {
    const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(iso || ""));
    return m ? { y: Number(m[1]), m: Number(m[2]), d: Number(m[3]) } : null;
  }

  function formatShortSpan(startIso, endIso) {
    const s = parseIsoParts(startIso), e = parseIsoParts(endIso);
    if (!s || !e) return "";
    const sm = SHORT_MONTHS[s.m - 1] || "", em = SHORT_MONTHS[e.m - 1] || "";
    if (s.y === e.y && s.m === e.m && s.d === e.d) return `${sm} ${s.d}`;
    return s.y === e.y && s.m === e.m ? `${sm} ${s.d}–${e.d}` : `${sm} ${s.d}–${em} ${e.d}`;
  }

  function formatPeriodLabels(p, bundle) {
    const period = p || {};
    const tf = period.timeframe || V9.state.timeframe || "month";
    const hm = period.horizon_mode || V9.state.mode || "to_date";
    const off = period.offset != null ? Number(period.offset) : Number(V9.state.offset || 0);
    const span = formatShortSpan(period.start_date, period.end_date);
    const lbl = String(period.label || "").trim();
    const spanTag = typeof V9.getActiveSpanTag === "function" ? V9.getActiveSpanTag({ period }) : "";
    let longPrefix = lbl || "Window", shortPrefix = longPrefix;
    if (hm === "rolling") {
      if (tf === "week") { longPrefix = off === 0 ? "Last 7d" : "7d"; shortPrefix = spanTag && spanTag !== "Span" ? spanTag : "7d"; }
      else if (tf === "month") { longPrefix = off === 0 ? "Last 30d" : "30d"; shortPrefix = spanTag && spanTag !== "Span" ? spanTag : "30d"; }
      else if (tf === "quarter") { longPrefix = off === 0 ? "Last 90d" : "90d"; shortPrefix = spanTag && spanTag !== "Span" ? spanTag : "90d"; }
      else { longPrefix = off === 0 ? "Last 52w" : "52w"; shortPrefix = spanTag && spanTag !== "Span" ? spanTag : "52w"; }
    } else if (tf === "week") {
      shortPrefix = off === 0 ? (spanTag && spanTag !== "Span" ? spanTag : "WTD") : (lbl.split(" ")[0] || "Wk");
    } else if (tf === "month") {
      shortPrefix = off === 0 ? (spanTag && spanTag !== "Span" ? spanTag : "MTD") : (lbl.split(" ")[0] || "Mon");
    } else if (tf === "quarter") {
      shortPrefix = off === 0 ? (spanTag && spanTag !== "Span" ? spanTag : "QTD") : (lbl.split(" ").pop() || "Qtr");
    } else if (tf === "year") {
      longPrefix = off === 0 ? `${lbl || "Year"} YTD` : (lbl || "Year");
      shortPrefix = off === 0 ? (spanTag && spanTag !== "Span" ? spanTag : "YTD") : (lbl || "Year");
    } else if (spanTag && spanTag !== "Span") {
      shortPrefix = spanTag;
    }
    const rawDays = period.active_days ?? bundle?.kpis?.active_days;
    const daysNum = rawDays != null && Number.isFinite(Number(rawDays)) ? Math.max(0, Math.round(Number(rawDays))) : null;
    const daysTxt = daysNum != null
      ? (typeof V9.formatActiveDaysText === "function" ? V9.formatActiveDaysText(daysNum) : `${daysNum} active ${daysNum === 1 ? "day" : "days"}`)
      : "";
    return {
      longText: span ? `${longPrefix} · ${span}` : longPrefix,
      shortText: span ? `${shortPrefix} · ${span}` : shortPrefix,
      fullTitle: `${lbl || longPrefix}${period.start_date ? ` (${period.start_date} .. ${period.end_date || ""})` : ""}${daysTxt ? ` · ${daysTxt}` : ""}`,
    };
  }

  function renderAnalytics(b, rerenderFn, actions) {
    const viewB = applyYtdTrim(b);
    syncYtdTrimButton(b, rerenderFn, actions);
    V9.CatalogBanner?.render?.(viewB, { onReload: actions && actions.reloadStats });
    renderKpiCards(viewB);
    V9.EfficiencyCard?.render?.(viewB);
    V9.WorkloadTables?.renderModelSection?.(viewB, rerenderFn);
    V9.WorkloadTables?.renderSubagentSection?.(viewB, rerenderFn);
    V9.ProjectView?.renderProjectsOrSessionsCard?.(viewB, actions || {});
    syncCadenceTags(viewB);
    V9.QuotaCaret?.bindCaretToggle?.(() => {
      const raw = (V9.state && V9.state.bundle) || b;
      V9.Charts?.renderAllCharts?.(applyYtdTrim(raw));
    });
    hydrateBelowFoldSections(viewB);
    const heatHdr = document.getElementById("v9HeatHeading");
    if (heatHdr) heatHdr.textContent = (viewB && viewB.project_scope) ? "Project Activity Heatmap" : "Activity Heatmap";
    const fmt = formatPeriodLabels((viewB && viewB.period) || {}, viewB);
    const trigLabel = document.getElementById("v9PeriodTriggerLabel"), trigBtn = document.getElementById("v9PeriodPickerBtn");
    if (trigLabel) {
      trigLabel.innerHTML = `<span class="v9-p-long">${V9.escHtml(fmt.longText)}</span><span class="v9-p-short" aria-hidden="true">${V9.escHtml(fmt.shortText)}</span>`;
    }
    if (trigBtn) trigBtn.title = fmt.fullTitle;
  }

  V9.Analytics = {
    renderAnalytics, renderKpiCards, renderBootSummary,
    formatResetCountdown, formatSnapshotAge, applyYtdTrim,
    formatShortSpan, formatPeriodLabels, resolveCadenceTag, syncCadenceTags,
    renderWireSection, renderHealthSection, resetHydration,
  };
})();
