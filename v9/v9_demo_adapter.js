/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 -- Snapshot Demo Adapter (Uses DEMO_SNAPSHOT & Existing Static Thumbs Only) */
(() => {
  const V9 = window.AgyV9;
  const cloneJson = (obj) => JSON.parse(JSON.stringify(obj));
  const getSnap = () => (typeof window !== "undefined" ? (window.AgyDemoSnapshot || window.DEMO_SNAPSHOT || null) : null);
  const PUBLIC_DEMO_REPOS = new Set(["agy-nexus-mcp", "quiet-ui-skills"]);
  const PUBLIC_DEMO_URLS = new Set(["https://github.com/FrankXLT/agy-nexus-mcp", "https://github.com/FrankXLT/quiet-ui-skills"].map((s) => s.toLowerCase()));
  const REDACTED_REPO = { redacted: true, repo_provider: "", repo_label: "", repo_url: "" };
  const normSlug = (v) => String(v || "").trim().toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "");
  const demoAppVersion = () => (typeof document !== "undefined" && document.querySelector?.('meta[name="agy-asset-tag"]')?.getAttribute("content")) || "5.4.1";
  const isOldDemoVersion = (v) => !v || /^[0-4]\.|^5\.[01]\.|^5\.2\.[01](?:$|[.-])/.test(String(v).trim());
  const roundUsd = (val, digits = 2) => { const f = 10 ** digits; return Math.round(Number(val || 0) * f) / f; };
  const numOk = (v) => v != null && typeof v !== "boolean" && Number.isFinite(Number(v));
  const canonLabel = (raw, mk) => (V9.DemoQuota?.canonModelLabel ? V9.DemoQuota.canonModelLabel(raw, mk) : String(raw || mk || ""));
  const distInts = (w, tgt) => {
    if (V9.DemoQuota?.distributeInts) return V9.DemoQuota.distributeInts(w, tgt);
    const n = w.length, out = new Array(n).fill(0), tot = w.reduce((s, x) => s + Math.max(0, Number(x || 0)), 0);
    if (!n || tgt <= 0) return out;
    if (tot <= 0) { out[0] = Math.round(tgt); return out; }
    let acc = 0;
    for (let i = 0; i < n; i += 1) { out[i] = Math.floor(tgt * (Math.max(0, Number(w[i] || 0)) / tot)); acc += out[i]; }
    out[0] += Math.round(tgt) - acc;
    return out;
  };
  const distCents = (w, usd) => (V9.DemoQuota?.distributeCents ? V9.DemoQuota.distributeCents(w, usd) : distInts(w, Math.round(Number(usd || 0) * 100)).map((c) => roundUsd(c / 100, 2)));

  function redactDemoRepo(proj) {
    if (!proj || typeof proj !== "object") return Object.assign({}, REDACTED_REPO);
    const isPub = [proj.project_id, proj.slug, proj.repo_slug, proj.project_name].some((x) => PUBLIC_DEMO_REPOS.has(normSlug(x)));
    const raw = String(proj.repo_url || "").replace(/[\u0000-\u0020\u007f]+/g, "").trim();
    if (!isPub || !/^https?:\/\//i.test(raw) || raw.includes("\\")) return Object.assign({}, REDACTED_REPO);
    try {
      const u = new URL(raw), host = u.hostname.toLowerCase(), cleanPath = u.pathname.replace(/\/+$/, "").replace(/\.git$/i, "").toLowerCase();
      if ((u.protocol !== "http:" && u.protocol !== "https:") || !(host === "github.com" && PUBLIC_DEMO_URLS.has("https://github.com" + cleanPath))) return Object.assign({}, REDACTED_REPO);
      u.username = ""; u.password = ""; const rawLbl = String(proj.repo_label || "").trim();
      return { redacted: false, repo_provider: "github", repo_label: rawLbl && !rawLbl.includes("@") ? rawLbl : "GitHub", repo_url: u.href };
    } catch (_e) { return Object.assign({}, REDACTED_REPO); }
  }

  function normalizeDemoProject(p, wsProj, wsById) {
    if (!p || typeof p !== "object") return p;
    const src = wsProj ? Object.assign({ slug: wsProj.slug, repo_slug: wsProj.repo_slug, repo_provider: wsProj.repo_provider, repo_label: wsProj.repo_label, repo_url: wsProj.repo_url }, p) : p;
    const repo = redactDemoRepo(src);
    p.repo_provider = repo.repo_provider; p.repo_label = repo.repo_label; p.repo_url = repo.repo_url;
    if (wsProj?.slug && !p.slug) p.slug = wsProj.slug; if (wsProj?.repo_slug && !p.repo_slug) p.repo_slug = wsProj.repo_slug;
    const list = Array.isArray(p.sessions) ? p.sessions : [];
    list.forEach((s) => {
      if (!s || typeof s !== "object") return;
      if (!s.short_id && s.conversation_id) s.short_id = String(s.conversation_id).slice(0, 8);
      if (s.repo_url != null || s.repo_provider != null || s.repo_label != null) {
        const sr = redactDemoRepo(p.is_rollup ? s : Object.assign({ project_id: p.project_id, project_name: p.project_name, slug: p.slug, repo_slug: p.repo_slug }, s));
        s.repo_provider = sr.repo_provider; s.repo_label = sr.repo_label; s.repo_url = sr.repo_url;
      }
    });
    if (Array.isArray(p.projects)) p.projects.forEach((sub) => normalizeDemoProject(sub, wsById?.get(sub?.project_id), wsById));
    const staged = Number(p.staged_count ?? wsProj?.staged_count ?? 0), inWork = Number(p.in_work_handoff_count ?? p.in_work_count ?? wsProj?.in_work_handoff_count ?? wsProj?.in_work_count ?? 0);
    if (p.active_staged_handoffs == null) p.active_staged_handoffs = staged + inWork;
    if (p.unread_relays == null) p.unread_relays = Number(p.unread_count ?? wsProj?.unread_relays ?? wsProj?.unread_count ?? 0);
    if (p.capture_count == null) p.capture_count = Math.max(list.reduce((a, s) => a + Number(s?.capture_count || 0), 0), (wsProj?.sessions || []).reduce((a, s) => a + Number(s?.capture_count || 0), 0));
    if (!p.working_on_now) {
      const pick = (arr) => (arr || []).find((s) => s && (s.is_running || String(s.status || "").toUpperCase() === "RUNNING")) || (arr && arr[0]);
      p.working_on_now = wsProj?.working_on_now || pick(list)?.title || pick(wsProj?.sessions)?.title || "";
    }
    return p;
  }

  const SNAP_SPECS = { "month:to_date": { key: "current_month", canPrev: true, canNext: false }, "month:rolling": { key: "last_30d", canPrev: false, canNext: false }, "quarter:to_date": { key: "qtd", canPrev: false, canNext: false }, "quarter:rolling": { key: "last_90d", canPrev: false, canNext: false }, "year:to_date": { key: "ytd", canPrev: false, canNext: false }, "year:rolling": { key: "last_year", canPrev: false, canNext: false } };
  function resolveDemoSnapshotSpec(timeframe, mode, offset) {
    const tf = timeframe || "month", hm = mode || "to_date";
    if (tf === "month" && hm === "to_date" && Number(offset || 0) < 0) return { key: "last_month", canPrev: false, canNext: true };
    return SNAP_SPECS[`${tf}:${hm}`] || { key: "current_month", canPrev: false, canNext: false };
  }
  const isPresetAvailable = (timeframe, mode) => Boolean(getSnap()?.bundles?.[resolveDemoSnapshotSpec(timeframe, mode, 0).key]);

  function buildDemoBurndownPoints(el, rem, prevRem, winSec, resetIso) {
    const r = Number(Math.max(0, Math.min(100, rem)).toFixed(1)), e = Number(Math.max(0, Math.min(100, el)).toFixed(1));
    const endMs = resetIso ? Date.parse(resetIso) - ((100 - e) / 100) * winSec * 1000 : Date.now(), isoAt = (pEl) => new Date(endMs - ((e - pEl) / 100) * winSec * 1000).toISOString();
    if (e <= 0.1) return [{ ts: isoAt(0), elapsed_pct: 0, remaining_pct: r >= 99.9 ? 100 : r }];
    if (r >= 99.9 || (e > 5 && r >= 99.5)) return e > 0.5 ? [{ ts: isoAt(0), elapsed_pct: 0, remaining_pct: 100 }, { ts: isoAt(e), elapsed_pct: e, remaining_pct: r }] : [{ ts: isoAt(e), elapsed_pct: e, remaining_pct: r }];
    const rawPv = prevRem != null && Number.isFinite(Number(prevRem)) ? Math.max(r, Math.min(100, Number(prevRem))) : r + (100 - r) * 0.22;
    const pv = 100 - rawPv < (100 - r) * 0.2 ? r + (100 - r) * 0.25 : rawPv, x0 = e <= 5 ? 0 : Math.max(0, e * 0.15), y0 = e <= 5 ? 100 : pv + (100 - pv) * 0.85, span = e - x0;
    return [[x0, y0], [x0 + span * 0.25, pv + (100 - pv) * 0.62], [x0 + span * 0.54, pv + (100 - pv) * 0.3], [x0 + span * 0.82, pv], [e, r]].map(([px, py]) => ({ ts: isoAt(Number(px.toFixed(1))), elapsed_pct: Number(px.toFixed(1)), remaining_pct: Number(Math.max(r, Math.min(100, py)).toFixed(1)) }));
  }
  function enrichDemoQuotaAndBurndown(bundle) {
    const qp = bundle?.quota_and_pools; if (!qp?.pools) return;
    const bdWin = { "5h": [], "7d": [] };
    [["google", "bucket_5h", "5h", 18000, "cobalt", "Gemini 5h", 8.4], ["google", "bucket_weekly", "7d", 604800, "cerulean", "Gemini 7d", 6.8], ["claude", "bucket_5h", "5h", 18000, "vermilion", "Partner 5h", 5.2], ["claude", "bucket_weekly", "7d", 604800, "gold", "Partner 7d", 4.6]].forEach(([pk, bkKey, winKey, defSec, hueKey, label, defDelta]) => {
      const bkt = qp.pools[pk]?.[bkKey]; if (!bkt) return;
      const winSec = Number(bkt.window_seconds || defSec); bkt.window_seconds = winSec;
      if (bkt.has_active_reset && bkt.offset_seconds) { bkt.reset_time = new Date(Date.now() + Number(bkt.offset_seconds) * 1000).toISOString(); bkt.elapsed_pct = Number((((winSec - Math.max(0, Math.min(winSec, Number(bkt.offset_seconds)))) / winSec) * 100).toFixed(1)); }
      else if (!bkt.has_active_reset) bkt.elapsed_pct = 0;
      const rem = bkt.remaining_pct != null ? Number(bkt.remaining_pct) : Number((100 - Number(bkt.used_pct || 0)).toFixed(1));
      bkt.remaining_pct = Number(Math.max(0, Math.min(100, rem)).toFixed(1));
      if (bkt.previous_remaining_pct == null) bkt.previous_remaining_pct = bkt.remaining_pct < 99.9 ? Number(Math.min(100, bkt.remaining_pct + defDelta).toFixed(1)) : bkt.remaining_pct;
      const pts = buildDemoBurndownPoints(bkt.elapsed_pct || 0, bkt.remaining_pct, bkt.previous_remaining_pct, winSec, bkt.reset_time);
      bdWin[winKey].push({ id: `${pk}_${winKey}`, label, pool: pk, window: winKey, hue_key: hueKey, reset_time: bkt.reset_time || null, elapsed_pct: Number((bkt.elapsed_pct || 0).toFixed(1)), remaining_pct: bkt.remaining_pct, previous_remaining_pct: bkt.previous_remaining_pct, sample_count: pts.length, points: pts, convergence_target: [100.0, 0.0] });
    });
    const exBd = qp.burndown?.windows;
    if (!(exBd && (exBd["5h"]?.length || exBd["7d"]?.length))) qp.burndown = { schema_version: 1, windows: bdWin, palette_contract: { google: ["cobalt", "amethyst", "cerulean", "viridian"], claude: ["vermilion", "gold", "crimson"] } };
  }
  function ensureDemoCalibratorAlerts(bundle) {
    const uc = bundle.usage_calibrator && typeof bundle.usage_calibrator === "object" ? bundle.usage_calibrator : (bundle.usage_calibrator = { schema_version: 1 });
    delete uc.clean_seam_steps;
    if (uc.fleet_session_averages && typeof uc.fleet_session_averages === "object") { delete uc.fleet_session_averages.clean_seam_steps; delete uc.fleet_session_averages.clean_seam_pct; }
    uc.alerts = (Array.isArray(uc.alerts) ? uc.alerts : []).map((al, i) => { const code = String(al?.code || "MODEL_SUNSET").trim(); return Object.assign({}, al, { code, cycle_key: String(al?.cycle_key || al?.sunset_date || al?.reset_time || `demo:${code.toLowerCase()}:${i + 1}`).trim() }); });
    uc.alert_count = uc.alerts.length;
  }

  const cleanDemoPool = (p) => { const s = String(p || "").trim(); return /^partner\b/i.test(s) ? "Partner" : (/^google\b/i.test(s) ? "Google" : s); };
  const RO_SUBAGENTS = new Set(["lead-architect", "swarm-orchestrator", "repo-scout", "test-auditor", "partner-backup", "primary-sentinel", "secondary-sentinel", "partner-sentinel"]);
  const ZERO_EFF_RS = { edit_ops: 0, unique_files_edited: 0, rework_loops: 0, read_bytes: 0, sessions_with_edits: 0, rework_rate_pct: null, first_pass_clean_pct: null, edits_per_file: null, edits_per_file_per_session: null, read_kb_per_edit: null };
  function normalizeEfficiencyRow(o, tCallsHint) {
    if (!o || typeof o !== "object") return o;
    delete o.code_survival_pct; delete o.has_survival_data;
    const editOps = Math.max(0, Number(o.edit_ops || 0)), uniqFiles = Math.max(0, Number(o.unique_files_edited || 0)), loops = Math.max(0, Number(o.rework_loops || 0)), readBytes = Math.max(0, Number(o.read_bytes || 0)), failed = Math.max(0, Number(o.failed_tool_steps || 0));
    const effTools = numOk(o.tool_calls) ? Math.max(0, Number(o.tool_calls)) : Math.max(0, Number(tCallsHint || 0)), toolDenom = effTools > 0 ? effTools : failed;
    if (!numOk(o.tool_success_pct)) o.tool_success_pct = toolDenom > 0 ? Number(Math.max(0, Math.min(100, ((toolDenom - failed) / toolDenom) * 100)).toFixed(1)) : null;
    const epf = numOk(o.edits_per_file_per_session) ? Number(o.edits_per_file_per_session) : (numOk(o.edits_per_file) ? Number(o.edits_per_file) : (uniqFiles > 0 ? Number((editOps / uniqFiles).toFixed(2)) : null));
    o.edits_per_file_per_session = epf; o.edits_per_file = epf;
    if (!numOk(o.rework_rate_pct)) o.rework_rate_pct = editOps > 0 ? Number(((loops / editOps) * 100).toFixed(1)) : 0;
    if (!numOk(o.first_pass_clean_pct)) o.first_pass_clean_pct = editOps > 0 ? Number(Math.max(0, Math.min(100, 100 - o.rework_rate_pct)).toFixed(1)) : null;
    if (!numOk(o.read_kb_per_edit)) o.read_kb_per_edit = editOps > 0 ? Number(((readBytes / 1024) / editOps).toFixed(1)) : null;
    return o;
  }
  function ensureDemoEfficiencyData(bundle) {
    if (!bundle) return;
    const k = bundle.kpis || {}, tCalls = numOk(k.window_tool_calls ?? k.period_tool_calls) ? Number(k.window_tool_calls ?? k.period_tool_calls) : 0;
    const rs = (bundle.rework_summary && typeof bundle.rework_summary === "object") ? bundle.rework_summary : (bundle.rework_summary = {});
    if (rs.edit_ops == null) Object.assign(rs, ZERO_EFF_RS, { failed_tool_steps: Number(rs.failed_tool_steps || 0) });
    normalizeEfficiencyRow(rs, tCalls);
    (Array.isArray(bundle.subagent_list) ? bundle.subagent_list : []).forEach((r) => {
      if (!r) return;
      const isRo = r.is_read_only != null ? Boolean(r.is_read_only) : (r.role_mode ? String(r.role_mode).toUpperCase() === "RO" : RO_SUBAGENTS.has(String(r.role || r.subagent || r.agent || r.name || r.id || "").toLowerCase()));
      r.is_read_only = isRo; if (!r.role_mode) r.role_mode = isRo ? "RO" : "RW";
      const rSteps = Number(r.steps || 0);
      if (isRo && !numOk(r.read_kb_per_step) && rSteps > 0 && numOk(r.read_bytes)) r.read_kb_per_step = Number(((Number(r.read_bytes) / 1024) / rSteps).toFixed(1));
      normalizeEfficiencyRow(r, numOk(r.tool_calls) ? Number(r.tool_calls) : rSteps);
    });
    (bundle.project_hierarchy?.top_projects || []).forEach((p) => {
      if (!p) return;
      normalizeEfficiencyRow(p, Number(p.tool_calls ?? p.window_tool_calls ?? 0));
      if (p.rework_summary && typeof p.rework_summary === "object") normalizeEfficiencyRow(p.rework_summary, Number(p.tool_calls ?? p.window_tool_calls ?? 0));
    });
  }
  function preserveMcpSummariesAndDigest(bundle, raw, snap) {
    if (!bundle.api_digest) { const ad = raw?.api_digest || snap?.api_digest || null; if (ad && typeof ad === "object") bundle.api_digest = cloneJson(ad); }
    const hs = bundle.wire_telemetry?.protocol_handshakes;
    ["global_mcp_summary", "workspace_mcp_summary"].forEach((key) => {
      const val = raw?.[key] || hs?.[key] || snap?.[key] || null;
      if (val && typeof val === "object") { if (hs && !hs[key]) hs[key] = cloneJson(val); if (!bundle[key]) bundle[key] = cloneJson(val); }
    });
  }

  function getDemoStatsBundle(timeframe, mode, offset, res, skipSpeed) {
    const snap = getSnap(); if (!snap?.bundles) return null;
    const spec = resolveDemoSnapshotSpec(timeframe, mode, offset), raw = snap.bundles[spec.key] || snap.bundles.current_month || Object.values(snap.bundles)[0];
    if (!raw) return null;
    const bundle = cloneJson(raw);
    [bundle.model_usage_vs_target, bundle.model_balance].forEach((rows) => { if (Array.isArray(rows)) rows.forEach((m) => { if (m && m.pool != null) m.pool = cleanDemoPool(m.pool); }); });
    preserveMcpSummariesAndDigest(bundle, raw, snap); enrichDemoQuotaAndBurndown(bundle); ensureDemoCalibratorAlerts(bundle); ensureDemoEfficiencyData(bundle);
    if (bundle.subagent_series && Array.isArray(bundle.model_series?.dates)) bundle.subagent_series.dates = bundle.model_series.dates.slice();
    if (V9.DemoQuota?.decorate) V9.DemoQuota.decorate(bundle);
    if (window.V9DemoRecent?.decorate) window.V9DemoRecent.decorate(bundle);
    if (!skipSpeed) (V9.DemoSpeed || window.V9DemoSpeed)?.decorateSpeed?.(bundle, res);
    if (!bundle.code_health && snap.code_health) bundle.code_health = cloneJson(snap.code_health);
    const ver = demoAppVersion();
    if (isOldDemoVersion(bundle.version)) bundle.version = ver;
    if (bundle.code_health?.version && typeof bundle.code_health.version === "object" && isOldDemoVersion(bundle.code_health.version.installed)) {
      bundle.code_health.version.installed = ver;
      if (bundle.code_health.version.status === "up_to_date") { bundle.code_health.version.remote = `v${ver}`; bundle.code_health.version.status_label = `Up to Date (v${ver})`; }
    }
    enrichHierarchy(bundle.project_hierarchy, snap);
    if (bundle.home_billing && typeof bundle.home_billing === "object" && V9.DemoQuota?.buildDailyCostByProject) bundle.home_billing.daily_cost_by_project = V9.DemoQuota.buildDailyCostByProject(bundle);
    if (bundle.project_scope) normalizeDemoProject(bundle.project_scope, null, null);
    if (V9.DemoGit?.decorateHierarchyWithGit) V9.DemoGit.decorateHierarchyWithGit(bundle.project_hierarchy, bundle.project_scope);
    return bundle;
  }

  const getDemoBounds = (timeframe, mode, offset) => resolveDemoSnapshotSpec(timeframe, mode, offset);
  function getDemoWorkspaceTree() {
    const raw = getSnap()?.workspace_tree, tree = raw ? cloneJson(raw) : { ok: true, version: demoAppVersion(), queue: { staged_count: 0, tickets: [] }, projects: [] };
    if (isOldDemoVersion(tree.version)) tree.version = demoAppVersion();
    if (Array.isArray(tree.projects)) tree.projects.forEach((p) => normalizeDemoProject(p, null, null));
    return tree;
  }
  const getDemoSessionBucket = (sessionId) => (V9.DemoDocs ? V9.DemoDocs.getDemoSessionBucket(sessionId, V9.state.wsTree || getDemoWorkspaceTree()) : Promise.resolve({ ok: true, conversation_id: sessionId || "demo-session", artifacts: [], uploads: [], visual_artifacts: [], repo_visual_assets: [] }));
  const getDemoDocFile = (relPath, bucket) => (V9.DemoDocs ? V9.DemoDocs.getDemoDocFile(relPath, bucket) : Promise.resolve({ ok: true, rel_path: relPath || "session-summary.md", content: "", raw_content: "", size: 0 }));

  const hierarchyProjects = (h) => (!h ? [] : [
    ...(h.top_projects || []),
    ...(Array.isArray(h.other_projects) ? h.other_projects : (h.other_projects && typeof h.other_projects === "object" ? [h.other_projects, ...(Array.isArray(h.other_projects.projects) ? h.other_projects.projects : [])] : [])),
    ...(h.idle_projects || []),
  ]);
  function enrichHierarchy(h, snap) {
    if (!h) return;
    const snapProjs = (snap || getSnap())?.workspace_tree?.projects || [], wsById = new Map(snapProjs.filter((p) => p?.project_id).map((p) => [p.project_id, p]));
    let total = 0, bestId = "", bestTs = -1;
    for (const p of hierarchyProjects(h)) {
      normalizeDemoProject(p, wsById.get(p?.project_id), wsById);
      const list = p.sessions || []; if (!p.is_rollup) total += list.length;
      for (const s of list) {
        if (!s.last_updated_ts && s.last_updated) { const parsed = Date.parse(s.last_updated); if (Number.isFinite(parsed)) s.last_updated_ts = parsed / 1000; }
        const ts = Number(s.last_updated_ts || 0);
        if (s.conversation_id && (!bestId || ts >= bestTs)) { bestTs = ts; bestId = s.conversation_id; }
      }
    }
    if (!h.total_sessions_count) h.total_sessions_count = snapProjs.reduce((sum, p) => sum + (p.sessions?.length || 0), 0) || total;
    if (!h.latest_session_id && bestId) h.latest_session_id = bestId;
  }

  function sessionPoolMeta(s) {
    let mk = String(s?.dominant_model_key || s?.model_key || s?.model || "");
    if (!mk && (s?.model_cost_micros || s?.model_splits)) {
      let bestV = -1;
      Object.entries(s.model_cost_micros || s.model_splits).forEach(([k, v]) => { const amt = typeof v === "object" ? Number(v?.cost_micros || v?.est_cost_usd || v?.tokens || v?.steps || 0) : Number(v || 0); if (amt > bestV) { bestV = amt; mk = k; } });
    }
    const hint = String(s?.dominant_pool || s?.pool_key || s?.pool || "").toLowerCase(), isApiMk = /gpt[_-]?oss|\bapi\b/i.test(mk);
    const pool = (hint === "partner" || hint === "claude" || (!isApiMk && /partner|claude|opus|sonnet|anthropic|gpt|o1|o3/i.test(mk))) ? "partner" : ((hint === "api" || isApiMk || Number(s?.direct_api_usd || 0) > 0) ? "api" : "google");
    return { mk, pool };
  }
  function buildScopedProjectSeries(proj, dates) {
    const winStepsOf = (s) => Number(s?.window_steps != null ? s.window_steps : (proj.is_idle ? 0 : s?.step_count || 0));
    const list = [...(proj.sessions || [])].sort((a, b) => winStepsOf(b) - winStepsOf(a) || Number(b?.step_count || 0) - Number(a?.step_count || 0));
    const n = dates.length, keys = [], labels = {}, colors = {}, layers = {}, tokenLayers = {}, roster = [], sessionPools = {}, pTotal = list.reduce((acc, s) => acc + winStepsOf(s), 0) || 1;
    const pSeriesSteps = Array.isArray(proj.steps_series) ? proj.steps_series : [], pSeriesToks = Array.isArray(proj.tokens_series) ? proj.tokens_series : [], overflowSteps = new Array(n).fill(0), overflowTok = new Array(n).fill(0);
    let otherCount = 0, activeIdx = 0;
    list.forEach((s, idx) => {
      const cid = s.conversation_id || `sess-${idx}`, steps = winStepsOf(s), isAct = steps > 0, share = isAct ? Number(((steps / pTotal) * 100).toFixed(1)) : 0;
      const slot = isAct ? (activeIdx < 11 ? activeIdx : 11) : 11, tokens = Number(s.window_tokens != null ? s.window_tokens : (proj.is_idle ? 0 : s.tokens || 0)), status = s.status || (s.is_running ? "RUNNING" : "IDLE");
      const { mk: domMk, pool: domPool } = sessionPoolMeta(s); sessionPools[cid] = domPool;
      roster.push(Object.assign({}, s, { short_id: cid.slice(0, 8), share_pct: share, color_slot: slot, window_steps: steps, window_tokens: tokens, window_cost_usd: Number(s.window_cost_usd || 0), status, is_retired: Boolean(s.is_retired) || String(status).toUpperCase() === "RETIRED", dominant_model_key: domMk, dominant_pool: domPool }));
      if (!isAct) return;
      const weight = steps / pTotal, ss = Array.isArray(s.steps_series) && s.steps_series.length ? s.steps_series : pSeriesSteps.map((v) => Math.round(Number(v || 0) * weight)), ts = Array.isArray(s.tokens_series) && s.tokens_series.length ? s.tokens_series : pSeriesToks.map((v) => Math.round(Number(v || 0) * weight));
      if (activeIdx < 11) {
        keys.push(cid); labels[cid] = s.title || cid.slice(0, 8); colors[cid] = activeIdx;
        layers[cid] = Array.from({ length: n }, (_, i) => Number(ss[i] || 0)); tokenLayers[cid] = Array.from({ length: n }, (_, i) => Number(ts[i] || 0));
      } else { otherCount += 1; for (let i = 0; i < n; i += 1) { overflowSteps[i] += Number(ss[i] || 0); overflowTok[i] += Number(ts[i] || 0); } }
      activeIdx += 1;
    });
    const { costLayers } = finalizeScopedSessionLayers(proj, list, dates, keys, labels, colors, layers, tokenLayers, roster, overflowSteps, overflowTok, otherCount);
    return { dates, step_hours: String(dates[0] || "").length > 10 ? 1 : 24, resolution: String(dates[0] || "").length > 10 ? "1h base slots" : "24h daily", keys, layers, token_layers: tokenLayers, cost_layers: costLayers, labels, colors, sessions: roster, session_pools: sessionPools };
  }
  function finalizeScopedSessionLayers(proj, list, dates, keys, labels, _colors, layers, tokenLayers, roster, overflowSteps, overflowTok, otherCount) {
    const n = dates.length, pCostTotal = Number(proj.window_cost_usd || 0), pTokTotal = list.reduce((a, s) => a + Number(s?.window_tokens ?? s?.tokens ?? 0), 0) || Number(proj.window_tokens || 0);
    const pSeriesToks = Array.isArray(proj.tokens_series) ? proj.tokens_series : [], pSeriesCost = Array.isArray(proj.cost_series) ? proj.cost_series : [];
    const costPerTok = pTokTotal > 0 && pCostTotal > 0 ? pCostTotal / pTokTotal : 0, costLayers = {};
    for (const cid of keys) if (cid !== "__other_sessions__") costLayers[cid] = (tokenLayers[cid] || []).map((tv, i) => costPerTok > 0 ? Number((Number(tv || 0) * costPerTok).toFixed(4)) : Number((Number(pSeriesCost[i] || 0) * (Number(pSeriesToks[i] || 0) > 0 ? Number(tv || 0) / Number(pSeriesToks[i]) : 0)).toFixed(4)));
    const slotW = String(dates[0] || "").length > 10 ? Math.min(n, 24) : 1, tailSum = (arr) => (Array.isArray(arr) && arr.length ? arr.slice(-slotW).reduce((a, b) => a + Number(b || 0), 0) : 0);
    roster.forEach((r) => {
      if (r.has_last_24h == null) r.has_last_24h = proj.has_last_24h !== false;
      if (r.has_last_24h && r.last_24h_steps == null) { r.last_24h_steps = tailSum(layers[r.conversation_id]); r.last_24h_tokens = tailSum(tokenLayers[r.conversation_id]); r.last_24h_cost_usd = Number(tailSum(costLayers[r.conversation_id]).toFixed(4)); }
    });
    if (otherCount > 0) {
      const ovf = proj.overflow_sessions_series || {}, hasOvfSteps = overflowSteps.some((v) => v > 0);
      keys.push("__other_sessions__"); labels.__other_sessions__ = `Other (${otherCount} sessions)`;
      layers.__other_sessions__ = (hasOvfSteps || !Array.isArray(ovf.steps_series)) ? overflowSteps : ovf.steps_series.slice(0, n);
      tokenLayers.__other_sessions__ = (hasOvfSteps || !Array.isArray(ovf.tokens_series)) ? overflowTok : ovf.tokens_series.slice(0, n);
      costLayers.__other_sessions__ = Array.from({ length: n }, (_, i) => Number((Number(tokenLayers.__other_sessions__[i] || 0) * costPerTok).toFixed(4)));
    }
    return { costLayers };
  }

  function scaleLayerMap(dates, fleetSteps, pStepsArr, srcLayers, floatDigits = 0) {
    const out = {}, fleetSum = fleetSteps.reduce((a, b) => a + Number(b || 0), 0) || 1, ratio = pStepsArr.reduce((a, b) => a + Number(b || 0), 0) / fleetSum;
    for (const [k, arr] of Object.entries(srcLayers || {})) out[k] = (arr || []).map((v, i) => {
      const fs = Number(fleetSteps[i] || 0), scaled = Number(v || 0) * Math.max(0, Math.min(1, fs > 0 && i < pStepsArr.length ? Number(pStepsArr[i] || 0) / fs : ratio));
      return floatDigits > 0 ? roundUsd(scaled, floatDigits) : Math.round(scaled);
    });
    return out;
  }
  function scopeHeatmapForProject(raw, dates, pStepsArr, pTokArr, sessCount, projCostUsd, pTokTotal) {
    const dayMap = {};
    dates.forEach((d, i) => { const day = String(d || "").slice(0, 10); if (!day) return; if (!dayMap[day]) dayMap[day] = { steps: 0, tokens: 0 }; dayMap[day].steps += Number(pStepsArr[i] || 0); dayMap[day].tokens += Number(pTokArr[i] || 0); });
    const maxDaySteps = Math.max(1, ...Object.values(dayMap).map((x) => x.steps)), costPerTok = pTokTotal > 0 ? Number(projCostUsd || 0) / pTokTotal : 0;
    let activeDays = 0, peakDay = { date: "", steps: 0 };
    if (Array.isArray(raw.heatmap_series)) raw.heatmap_series.forEach((cell) => {
      const d = dayMap[cell.date] || { steps: 0, tokens: 0 };
      cell.steps = d.steps; cell.tokens = d.tokens; cell.cost_usd = roundUsd(d.tokens * costPerTok, 4);
      cell.tools = Math.round(d.steps * 0.62); cell.sessions = d.steps > 0 ? Math.max(1, sessCount) : 0;
      cell.level = d.steps <= 0 ? 0 : Math.min(4, Math.max(1, Math.ceil((d.steps / maxDaySteps) * 4)));
      if (d.steps > 0 && cell.in_window) activeDays += 1;
      if (cell.in_window && d.steps >= peakDay.steps) peakDay = { date: cell.date, steps: d.steps };
    });
    return { activeDays, peakDay };
  }
  function buildDemoProjectScope(proj, wsProj, snap, opts) {
    const sessions = proj.sessions || [], ch = snap?.code_health?.modular_hygiene || {};
    const maxSess = sessions.reduce((best, s) => (Number(s.step_count || s.window_steps || 0) > Number(best.step_count || best.window_steps || 0) ? s : best), sessions[0] || {});
    const maxSteps = Number(maxSess.step_count || maxSess.window_steps || 0), runCnt = sessions.filter((s) => s.is_running).length;
    const repo = redactDemoRepo(Object.assign({}, wsProj ? { slug: wsProj.slug, repo_slug: wsProj.repo_slug, repo_provider: wsProj.repo_provider, repo_label: wsProj.repo_label, repo_url: wsProj.repo_url } : {}, proj));
    const scopeSessions = (Array.isArray(opts?.scopedSessions) ? opts.scopedSessions : sessions).map((s) => {
      const sr = (s && (s.repo_url || s.repo_provider || s.repo_label)) ? redactDemoRepo(Object.assign({ project_id: proj.project_id, project_name: proj.project_name }, s)) : null;
      return Object.assign({}, s, { short_id: s?.short_id || String(s?.conversation_id || "").slice(0, 8) }, sr ? { repo_provider: sr.repo_provider, repo_label: sr.repo_label, repo_url: sr.repo_url } : {});
    });
    const staged = Number(proj.staged_count || wsProj?.staged_count || 0), inWork = Number(proj.in_work_handoff_count || wsProj?.in_work_handoff_count || wsProj?.in_work_count || 0);
    const capSum = Number(proj.capture_count ?? wsProj?.capture_count ?? sessions.reduce((a, s) => a + Number(s?.capture_count || 0), 0));
    const actSess = sessions.find((s) => s && (s.is_running || String(s.status || "").toUpperCase() === "RUNNING")) || sessions[0];
    return {
      project_id: proj.project_id, project_name: proj.project_name, slug: proj.slug || wsProj?.slug || "", color_slot: proj.color_slot || 0,
      repo_provider: repo.repo_provider, repo_label: repo.repo_label, repo_url: repo.repo_url, workspace_path: sessions[0]?.workspace_path || `/workspace/${proj.project_name}`,
      fleet_window_steps: opts.fleetSteps, share_of_workstation_pct: Number((proj.share_pct != null ? proj.share_pct : opts.shareRatio * 100).toFixed(1)),
      total_sessions: sessions.length, running_count: runCnt, idle_count: Math.max(0, sessions.length - runCnt),
      active_sessions_count: Number(proj.active_sessions_count != null ? proj.active_sessions_count : (proj.is_idle ? 0 : sessions.filter((s) => Number(s?.window_steps || 0) > 0).length)),
      window_cost_usd: roundUsd(opts.pCost, 2), avg_cost_per_session: roundUsd(opts.pCost / Math.max(1, sessions.length), 2), avg_tokens_per_session: Math.round(opts.pTok / Math.max(1, sessions.length)),
      active_days: opts.activeDays, staged_count: staged, in_work_handoff_count: inWork, active_staged_handoffs: Number(proj.active_staged_handoffs ?? (staged + inWork)),
      unread_relays: Number(proj.unread_relays ?? proj.unread_count ?? wsProj?.unread_relays ?? wsProj?.unread_count ?? 0), capture_count: capSum,
      working_on_now: proj.working_on_now || wsProj?.working_on_now || actSess?.title || "", completed_count: Number(wsProj?.completed_count || 0),
      staged_handoffs: proj.staged_handoffs || wsProj?.staged_handoffs || [], sessions: scopeSessions,
      context_budget: { max_session_steps: maxSteps, rollover_seam_steps: 700, budget_pct: Math.min(100, Number(((maxSteps / 700) * 100).toFixed(1))), top_session_id: maxSess.conversation_id || "", top_session_title: maxSess.title || "", running_count: runCnt, idle_count: Math.max(0, sessions.length - runCnt) },
      code_health: { available: true, workspace_path: `/workspace/${proj.project_name}`, target_lines: 500, ceiling_lines: 650, total_modules: ch.total_modules || 24, compliant_500: ch.compliant_500 || 24, warning_501_650: ch.warning_501_650 || 0, violations_over_650: ch.violations_over_650 || 0, total_lines: ch.total_lines || 6400, modules: (ch.modules || []).slice(0, 14) },
    };
  }
  function synthesizeWsFallbackProject(projectId, wsProj, otherProjects) {
    if (!wsProj) return null;
    const ovfStepsArr = Array.isArray(otherProjects?.steps_series) ? otherProjects.steps_series : [], ovfTokArr = Array.isArray(otherProjects?.tokens_series) ? otherProjects.tokens_series : [];
    const ovfSess = Array.isArray(otherProjects?.sessions) ? otherProjects.sessions : [], wsIds = new Set((wsProj.sessions || []).map((s) => s.conversation_id));
    const matched = ovfSess.filter((s) => s && wsIds.has(s.conversation_id)), ovfTotal = Math.max(1, Number(otherProjects?.window_steps || ovfStepsArr.reduce((a, b) => a + b, 0) || 1));
    const mSteps = matched.reduce((a, s) => a + Number(s.window_steps || 0), 0), mTok = matched.reduce((a, s) => a + Number(s.window_tokens || 0), 0), mCost = matched.reduce((a, s) => a + Number(s.window_cost_usd || 0), 0), mRatio = mSteps > 0 ? mSteps / ovfTotal : 0;
    return { project_id: projectId, project_name: wsProj.project_name || projectId, color_slot: 10, window_steps: mSteps, window_tokens: mTok, window_cost_usd: roundUsd(mCost, 2), sessions: matched.length ? matched : (wsProj.sessions || []).map((s) => Object.assign({}, s, { window_steps: 0, window_tokens: 0, window_cost_usd: 0 })), active_sessions_count: matched.filter((s) => Number(s?.window_steps || 0) > 0).length, steps_series: mSteps > 0 && ovfStepsArr.length ? ovfStepsArr.map((v) => Math.round(Number(v || 0) * mRatio)) : [], tokens_series: mSteps > 0 && ovfTokArr.length ? ovfTokArr.map((v) => Math.round(Number(v || 0) * mRatio)) : [], is_idle: mSteps <= 0 };
  }
  const matchesProjKey = (p, key) => { const low = String(key || "").trim().toLowerCase(); return Boolean(p && low && [p.project_id, p.slug, p.repo_slug].some((v) => String(v || "").trim().toLowerCase() === low)); };
  function resolveScopedProject(projectId, snap, h, wsProj) {
    const match = (p) => matchesProjKey(p, projectId) || (wsProj ? matchesProjKey(p, wsProj.project_id) : false);
    const direct = hierarchyProjects(h).find((p) => p && !p.is_rollup && match(p));
    if (direct) return direct;
    const mSess = Array.isArray(h.other_projects?.sessions) ? h.other_projects.sessions.filter((s) => s && match(s)) : [];
    if (mSess.length) {
      const mPid = mSess[0].project_id || wsProj?.project_id || projectId;
      return { project_id: mPid, project_name: mSess[0].project_name || wsProj?.project_name || mPid, sessions: mSess, color_slot: 10, window_steps: mSess.reduce((a, s) => a + Number(s.window_steps || 0), 0), window_tokens: mSess.reduce((a, s) => a + Number(s.window_tokens || 0), 0), window_cost_usd: roundUsd(mSess.reduce((a, s) => a + Number(s.window_cost_usd || 0), 0), 2), active_sessions_count: mSess.filter((s) => Number(s?.window_steps || 0) > 0).length };
    }
    const fallbackProj = wsProj || Object.values(snap?.bundles || {}).reduce((hit, b) => hit || hierarchyProjects(b?.project_hierarchy || {}).find((p) => p && !p.is_rollup && match(p)), null);
    const rId = fallbackProj?.project_id || projectId;
    return synthesizeWsFallbackProject(rId, fallbackProj, h.other_projects) || { project_id: rId, project_name: fallbackProj?.project_name || rId, sessions: [], color_slot: 10, window_steps: 0, window_tokens: 0, active_sessions_count: 0, is_idle: true };
  }

  function scopeCalibratorAndBilling(raw, _proj, sessions, pSteps, pTok, pCost, pForeUsd, hm, costRatio) {
    const avgCostDay = roundUsd(pCost / Math.max(1, hm.activeDays), 2), deltaUsd = roundUsd(pForeUsd - pCost, 2), deltaPct = pCost > 0 ? Number((((pForeUsd - pCost) / pCost) * 100).toFixed(1)) : 0, tokPerStd = pForeUsd > 0 ? Number((pTok / pForeUsd).toFixed(1)) : 0;
    if (raw.billing_comparison) {
      const bc = raw.billing_comparison, pApi = roundUsd(Number(bc.api_metered_usd || 0) * costRatio, 2), pEstApi = roundUsd(Math.max(pCost, pForeUsd) + pApi, 2);
      const nextTiers = (bc.tiers || []).map((t) => { const sw = Number(t.grand_total_usd != null ? t.grand_total_usd : (t.window_cost_usd || t.monthly_usd || 0)); return Object.assign({}, t, { net_savings_usd: roundUsd(pEstApi - sw, 2), value_multiplier: sw > 0 ? roundUsd(pEstApi / sw, 2) : 0 }); });
      const curT = nextTiers.find((t) => t.is_current) || nextTiers[0] || {}, pActSpend = roundUsd(curT.grand_total_usd ?? bc.actual_spend_usd ?? 0, 2);
      raw.billing_comparison = Object.assign({}, bc, { historical_usd: pCost, forecast_usd: pForeUsd, promo_usd: pCost, standard_usd: pForeUsd, est_api_only_usd: pEstApi, market_value_usd: roundUsd(pCost + pApi, 2), actual_spend_usd: pActSpend, net_savings_usd: roundUsd(pEstApi - pActSpend, 2), avg_usd_per_active_day: avgCostDay, active_days: Math.max(1, hm.activeDays), forecast_delta_usd: deltaUsd, forecast_delta_pct: deltaPct, standard_delta_usd: deltaUsd, standard_delta_pct: deltaPct, tokens_per_standard_dollar: tokPerStd, tiers: nextTiers });
    }
    const uc = raw.usage_calibrator && typeof raw.usage_calibrator === "object" ? raw.usage_calibrator : {}, fa = uc.fleet_session_averages && typeof uc.fleet_session_averages === "object" ? uc.fleet_session_averages : {};
    const sessCnt = sessions.length, avgSteps = sessCnt > 0 ? Number((pSteps / sessCnt).toFixed(1)) : 0, prevAlerts = Array.isArray(uc.alerts) ? uc.alerts : [], qProj = uc.quota_projection && typeof uc.quota_projection === "object" ? uc.quota_projection : { calibration_status: "UNINITIALIZED", windows: {}, samples_total: 0 };
    raw.usage_calibrator = {
      schema_version: 1, standard_rate_comparison: { promo_usd: pCost, standard_usd: pForeUsd, standard_delta_usd: deltaUsd, standard_delta_pct: deltaPct, tokens_per_standard_dollar: tokPerStd, total_tokens: pTok },
      fleet_session_averages: { sessions_count: sessCnt, total_steps: pSteps, total_tokens: pTok, avg_steps: avgSteps, avg_tokens: sessCnt > 0 ? Number((pTok / sessCnt).toFixed(1)) : 0, avg_touched_files: sessCnt > 0 ? Number(Number(fa.avg_touched_files || 0).toFixed(1)) : 0, avg_diff_lines: sessCnt > 0 ? Number(Number(fa.avg_diff_lines || 0).toFixed(1)) : 0 },
      quota_projection: qProj, alerts: prevAlerts, alert_count: prevAlerts.length, relay_notices: { ok: true, emitted_count: 0 },
    };
    ensureDemoCalibratorAlerts(raw);
  }
  function scopeReworkSummary(raw, proj, pSteps, shareRatio) {
    const rs = raw.rework_summary || {}, pr = proj?.rework_summary && typeof proj.rework_summary === "object" ? proj.rework_summary : null, tCalls = Number(raw.kpis?.window_tool_calls || 0);
    if (pSteps <= 0) { raw.rework_summary = normalizeEfficiencyRow(Object.assign({}, rs, ZERO_EFF_RS, { failed_tool_steps: 0, tool_success_pct: null }), 0); return; }
    const pick = (k, d) => (pr?.[k] != null ? Number(pr[k]) : (proj?.[k] != null ? Number(proj[k]) : d)), failedSteps = pick("failed_tool_steps", Math.round(Number(rs.failed_tool_steps || 0) * shareRatio)), editOps = pick("edit_ops", Number(rs.edit_ops || 0) > 0 ? Math.max(1, Math.round(Number(rs.edit_ops) * shareRatio)) : 0);
    if (editOps <= 0) { raw.rework_summary = normalizeEfficiencyRow(Object.assign({}, rs, ZERO_EFF_RS, { failed_tool_steps: failedSteps, tool_success_pct: null }), tCalls); return; }
    const epfRaw = pr?.edits_per_file_per_session ?? pr?.edits_per_file ?? proj?.edits_per_file_per_session ?? proj?.edits_per_file ?? null;
    raw.rework_summary = normalizeEfficiencyRow(Object.assign({}, rs, {
      edit_ops: editOps, unique_files_edited: pick("unique_files_edited", Math.max(1, Math.round(Number(rs.unique_files_edited || 1) * shareRatio))), rework_loops: pick("rework_loops", Math.round(Number(rs.rework_loops || 0) * shareRatio)), read_bytes: pick("read_bytes", Math.round(Number(rs.read_bytes || 0) * shareRatio)), failed_tool_steps: failedSteps, sessions_with_edits: pick("sessions_with_edits", Math.max(1, Math.round(Number(rs.sessions_with_edits || 1) * shareRatio))),
      first_pass_clean_pct: pr?.first_pass_clean_pct != null ? Number(pr.first_pass_clean_pct) : null, edits_per_file: epfRaw != null ? Number(epfRaw) : null, edits_per_file_per_session: epfRaw != null ? Number(epfRaw) : null, rework_rate_pct: null, read_kb_per_edit: null, tool_success_pct: null,
    }), tCalls);
  }
  function scopeSubagentsForProject(raw, dates, fleetSeries, pStepsArr, sessions, pSteps, shareRatio) {
    if (raw.subagent_series) raw.subagent_series.dates = Array.isArray(raw.model_series?.dates) ? raw.model_series.dates.slice() : dates.slice();
    const subRuns = sessions.reduce((acc, s) => acc + Number(s?.subagent_runs || 0), 0), hasAct = subRuns > 0 || pSteps > 0 || sessions.some((s) => Number(s?.window_steps || s?.step_count || 0) > 0);
    if (!hasAct) { if (raw.subagent_series) { raw.subagent_series.keys = []; raw.subagent_series.layers = {}; raw.subagent_series.token_layers = {}; raw.subagent_series.cost_layers = {}; } raw.subagent_list = []; return 0; }
    const fleetSub = Math.max(1, Number(raw.kpis?.total_subagents_spawned || subRuns || 1)), subRatio = subRuns > 0 ? Math.min(1, subRuns / fleetSub) : Math.max(shareRatio, 1 / fleetSub);
    if (raw.subagent_series) {
      raw.subagent_series.layers = scaleLayerMap(dates, fleetSeries, pStepsArr, raw.subagent_series.layers);
      raw.subagent_series.token_layers = scaleLayerMap(dates, fleetSeries, pStepsArr, raw.subagent_series.token_layers);
      if (raw.subagent_series.cost_layers) raw.subagent_series.cost_layers = scaleLayerMap(dates, fleetSeries, pStepsArr, raw.subagent_series.cost_layers, 4);
    }
    const origList = Array.isArray(raw.subagent_list) ? raw.subagent_list : [], sc = (v) => Math.max(0, Math.round((v || 0) * subRatio));
    const scaleRow = (r, forceMin) => {
      const newSteps = forceMin ? Math.max(1, sc(r.steps)) : sc(r.steps), minRuns = newSteps > 0 ? Math.ceil(newSteps / 74) : 0;
      const newRuns = Math.max(forceMin ? 1 : 0, sc(r.runs), minRuns);
      const scaled = { runs: newRuns, steps: newSteps, tokens: forceMin ? Math.max(1, sc(r.tokens)) : sc(r.tokens), est_cost_usd: roundUsd((r.est_cost_usd || 0) * subRatio, 2), over_120_runs: 0, read_bytes: r.read_bytes != null ? sc(r.read_bytes) : 0, last_24h_steps: r.last_24h_steps != null ? sc(r.last_24h_steps) : null, last_24h_tokens: r.last_24h_tokens != null ? sc(r.last_24h_tokens) : null, last_24h_cost_usd: r.last_24h_cost_usd != null ? roundUsd(r.last_24h_cost_usd * subRatio, 4) : null };
      if (!r.is_read_only || r.edit_ops != null) Object.assign(scaled, { edit_ops: sc(r.edit_ops), unique_files_edited: sc(r.unique_files_edited), rework_loops: sc(r.rework_loops) });
      return Object.assign({}, r, scaled);
    };
    let nextList = origList.map((r) => scaleRow(r, false)).filter((r) => r.runs > 0);
    if (!nextList.length && origList.length) nextList = origList.slice(0, Math.min(3, origList.length)).map((r) => scaleRow(r, true));
    V9.DemoQuota?.normalizeSubagentList?.(nextList);
    raw.subagent_list = nextList;
    return subRuns > 0 ? subRuns : (nextList.reduce((a, r) => a + (r.runs || 0), 0) || Math.max(1, Math.round(fleetSub * shareRatio)));
  }

  function scopeModelsAndRateCard(raw, pSteps, pTok, pCost, shareRatio, costRatio, projDirectApi) {
    const src = (Array.isArray(raw.model_usage_vs_target) && raw.model_usage_vs_target.length ? raw.model_usage_vs_target : (Array.isArray(raw.model_rate_card) ? raw.model_rate_card : [])).filter((m) => m && !/metered/i.test(String(m.model_key || "")));
    const tgtTok = Math.max(0, Math.round(Number(pTok || 0))), callR = pSteps <= 0 ? 0 : shareRatio;
    const fleetIde = src.reduce((s, r) => s + Number(r?.ide_retail_usd ?? r?.est_cost_usd ?? r?.api_retail_usd ?? 0), 0) || Number(raw.kpis?.window_cost_usd || 0);
    const tgtIdeUsd = roundUsd(projDirectApi > 0 && pCost <= projDirectApi + 0.01 && fleetIde > 0 ? 0 : Math.max(0, pCost - (projDirectApi > 0 && pCost > projDirectApi ? 0 : 0)), 2);
    const tokAlloc = distInts(src.map((m) => Math.max(0, Number(m.est_tokens ?? m.tokens ?? 0))), tgtTok);
    const ideWeights = src.map((m) => Math.max(0, Math.round(Number(m.ide_retail_usd ?? m.est_cost_usd ?? m.api_retail_usd ?? 0) * 100)));
    const apiWeights = src.map((m) => Math.max(0, Math.round(Number(m.direct_api_usd || 0) * 100)));
    const ideAlloc = distCents(ideWeights, tgtIdeUsd), apiAlloc = distCents(apiWeights, projDirectApi);
    const scoped = src.map((m, idx) => {
      const actual_calls = Math.round(Number(m.actual_calls ?? m.calls ?? 0) * callR), est_tokens = tokAlloc[idx];
      const u0 = Number(m.uncached_input_tokens || 0), c0 = Number(m.cached_input_tokens || 0), o0 = Number(m.output_tokens || 0);
      const [uIn, cIn, outT] = distInts((u0 + c0 + o0) > 0 ? [u0, c0, o0] : [22, 72, 6], est_tokens);
      const ideU = ideAlloc[idx], apiU = apiAlloc[idx], mktU = roundUsd(ideU + apiU, 2), foreCost = roundUsd(Number(m.forecast_cost_usd ?? ideU) * costRatio, 2);
      const lbl = canonLabel(m.label || m.short_label || m.model_key, m.model_key);
      return Object.assign({}, m, {
        label: lbl, short_label: lbl, calls: actual_calls, actual_calls, tokens: est_tokens, est_tokens,
        uncached_input_tokens: uIn, cached_input_tokens: cIn, output_tokens: outT, input_tokens: uIn + cIn, total_input_tokens: uIn + cIn,
        cache_hit_pct: (uIn + cIn) > 0 ? Number(((cIn / (uIn + cIn)) * 100).toFixed(1)) : 0,
        ide_retail_usd: ideU, est_cost_usd: ideU, api_retail_usd: ideU, direct_api_usd: apiU, cost_usd: apiU, market_value_usd: mktU,
        cost_usd_micros: Math.round(ideU * 1e6), forecast_cost_usd: foreCost, forecast_cost_micros: Math.round(foreCost * 1e6),
        cache_savings_usd: roundUsd(Number(m.cache_savings_usd || 0) * costRatio, 2),
        last_24h_steps: m.last_24h_steps != null ? Math.round(m.last_24h_steps * callR) : null,
        last_24h_tokens: m.last_24h_tokens != null ? Math.round(m.last_24h_tokens * (tgtTok > 0 ? shareRatio : 0)) : null,
        last_24h_cost_usd: m.last_24h_cost_usd != null ? roundUsd(m.last_24h_cost_usd * costRatio, 4) : null,
      });
    });
    const normPct = (key, valFn) => {
      const tot = scoped.reduce((s, r) => s + Math.max(0, valFn(r)), 0);
      if (tot <= 0) { scoped.forEach((r) => { r[key] = 0; }); return; }
      const pcts = scoped.map((r) => Math.round((Math.max(0, valFn(r)) / tot) * 1000) / 10), diff = Math.round((100 - pcts.reduce((a, x) => a + x, 0)) * 10) / 10;
      if (Math.abs(diff) >= 0.05) { let best = 0; for (let i = 1; i < scoped.length; i += 1) if (valFn(scoped[i]) > valFn(scoped[best])) best = i; pcts[best] = Math.round(Math.max(0, pcts[best] + diff) * 10) / 10; }
      scoped.forEach((r, i) => { r[key] = pcts[i]; });
    };
    normPct("cost_share_pct", (r) => r.market_value_usd); normPct("actual_pct", (r) => r.actual_calls); normPct("token_share_pct", (r) => r.est_tokens);
    scoped.forEach((r) => { r.share_pct = r.actual_pct; r.delta_pct = Number((r.actual_pct - Number(r.target_pct || 0)).toFixed(1)); });
    const rateCard = cloneJson(scoped).sort((a, b) => (b.market_value_usd - a.market_value_usd) || (b.est_tokens - a.est_tokens) || String(a.model_key || "").localeCompare(String(b.model_key || "")));
    raw.model_usage_vs_target = scoped; raw.model_rate_card = cloneJson(rateCard);
    return rateCard;
  }

  function getScopedDemoStatsBundle(timeframe, mode, offset, projectId, opts) {
    const p = timeframe && typeof timeframe === "object" ? timeframe : null, tf = p ? (p.timeframe || p.tf || "month") : timeframe, hMode = p ? (p.mode || p.horizon_mode || "to_date") : mode, off = p ? (p.offset || 0) : offset;
    const pid = p ? String(p.project_id || p.projectId || "") : (projectId && typeof projectId === "object" ? String(projectId.project_id || projectId.projectId || "") : String(projectId || ""));
    const o = p || (projectId && typeof projectId === "object" ? projectId : opts), hasRes = Boolean((o && typeof o === "object" && ("res" in o || "resolution" in o)) || typeof opts === "string");
    const res = String(hasRes ? (typeof o === "string" ? o : (o?.res ?? o?.resolution ?? "")) : (V9?.state?.resolution || V9?.state?.preferredResolution || "")).trim();
    const raw = getDemoStatsBundle(tf, hMode, off, res, Boolean(pid));
    if (!raw) return raw;
    const snap = getSnap(); enrichHierarchy(raw.project_hierarchy, snap);
    if (!pid) return raw;
    const unfilteredHome = cloneJson(raw), wsProjs = snap?.workspace_tree?.projects || [], h = raw.project_hierarchy || {};
    let wsProj = wsProjs.find((x) => matchesProjKey(x, pid)) || null;
    const resolved = resolveScopedProject(pid, snap, h, wsProj);
    if (!wsProj && resolved?.project_id) wsProj = wsProjs.find((p) => matchesProjKey(p, resolved.project_id)) || null;
    const proj = normalizeDemoProject(resolved, wsProj, null), dates = h.dates || raw.velocity_series?.dates || [];
    const pStepsArr = Array.isArray(proj.steps_series) && proj.steps_series.length ? proj.steps_series : dates.map(() => 0), pTokArr = Array.isArray(proj.tokens_series) && proj.tokens_series.length ? proj.tokens_series : dates.map(() => 0);
    const sessions = proj.sessions || [], fleetSteps = Number(raw.kpis?.window_steps || raw.kpis?.period_steps || 1), fleetSeries = raw.velocity_series?.values || [];
    const pSteps = Number(proj.window_steps != null ? proj.window_steps : pStepsArr.reduce((a, b) => a + b, 0)), pTok = Math.max(0, Math.round(Number(proj.window_tokens != null ? proj.window_tokens : pTokArr.reduce((a, b) => a + b, 0)))), shareRatio = fleetSteps > 0 ? pSteps / fleetSteps : 0;
    const allocRow = unfilteredHome?.home_billing?.fleet_alloc_index?.[proj.project_id] || (unfilteredHome?.home_billing?.project_cost_rows || []).find((r) => matchesProjKey(r, proj.project_id)) || null;
    const projApiUsd = roundUsd(allocRow?.direct_api_usd ?? proj.direct_api_usd ?? 0, 2);
    const pCost = roundUsd(allocRow?.ide_retail_usd ?? proj.ide_retail_usd ?? (proj.window_cost_usd != null ? Math.max(0, Number(proj.window_cost_usd) - (proj.ide_retail_usd === 0 ? projApiUsd : 0)) : Number(raw.kpis?.window_cost_usd || 0) * shareRatio), 2);
    const fleetCost = Number(raw.kpis?.window_cost_usd || 0), costRatio = fleetCost > 0 ? pCost / fleetCost : shareRatio;
    const pForeUsd = roundUsd(Number(raw.kpis?.forecast_cost_usd || fleetCost) * costRatio, 2), hm = scopeHeatmapForProject(raw, dates, pStepsArr, pTokArr, sessions.length, pCost, pTok), costPerTok = pTok > 0 ? pCost / pTok : 0;
    if (raw.velocity_series) { const vLen = (raw.velocity_series.dates || []).length; raw.velocity_series.values = pStepsArr.slice(0, vLen); raw.velocity_series.token_values = pTokArr.slice(0, vLen); raw.velocity_series.cost_values = pTokArr.slice(0, vLen).map((tk) => roundUsd(Number(tk || 0) * costPerTok, 4)); }
    if (raw.model_series) { raw.model_series.layers = scaleLayerMap(dates, fleetSeries, pStepsArr, raw.model_series.layers); raw.model_series.token_layers = scaleLayerMap(dates, fleetSeries, pStepsArr, raw.model_series.token_layers); if (raw.model_series.cost_layers) raw.model_series.cost_layers = scaleLayerMap(dates, fleetSeries, pStepsArr, raw.model_series.cost_layers, 4); }
    const scopedRateCard = scopeModelsAndRateCard(raw, pSteps, pTok, pCost, shareRatio, costRatio, projApiUsd);
    V9.DemoQuota?.reconcileTokenLayers?.(raw.model_series, raw.model_usage_vs_target, raw.velocity_series);
    const effSubRuns = scopeSubagentsForProject(raw, dates, fleetSeries, pStepsArr, sessions, pSteps, shareRatio);
    raw.project_sessions_series = buildScopedProjectSeries(proj, dates);
    raw.kpis = Object.assign({}, raw.kpis, { total_conversations: sessions.length, total_subagents_spawned: effSubRuns, window_steps: pSteps, period_steps: pSteps, window_tool_calls: Math.round(Number(raw.kpis?.window_tool_calls || 0) * shareRatio), window_tokens: pTok, window_cost_usd: pCost, forecast_cost_usd: pForeUsd, cost_per_day_usd: roundUsd(pCost / Math.max(1, hm.activeDays), 2), active_days: hm.activeDays, avg_daily_steps: Number((pSteps / Math.max(1, hm.activeDays)).toFixed(1)), tok_per_day: Math.round(pTok / Math.max(1, hm.activeDays)), peak_day: hm.peakDay });
    scopeCalibratorAndBilling(raw, proj, sessions, pSteps, pTok, pCost, pForeUsd, hm, costRatio); scopeReworkSummary(raw, proj, pSteps, shareRatio);
    V9.DemoRecent?.scopeInsights?.(raw, proj, sessions, pSteps, shareRatio);
    raw.hourly_whiskers = null; raw.hourly_horizons = null; raw.project_scope = buildDemoProjectScope(proj, wsProj, snap, { fleetSteps, pTok, pCost, shareRatio, activeDays: hm.activeDays, scopedSessions: raw.project_sessions_series.sessions });
    if (unfilteredHome.home_billing) raw.home_billing = unfilteredHome.home_billing;
    raw.project_billing = V9.BillingClient?.buildScopedFallback ? V9.BillingClient.buildScopedFallback(raw, unfilteredHome || raw) : raw.project_billing;
    const scopedPool = V9.DemoQuota?.buildDailyCostByPool ? V9.DemoQuota.buildDailyCostByPool(raw, { apiTotalUsd: projApiUsd }) : raw.daily_cost_by_pool;
    raw.daily_cost_by_pool = scopedPool;
    const scopedDcm = V9.DemoQuota?.buildDailyCostByModel ? V9.DemoQuota.buildDailyCostByModel(raw, scopedRateCard) : null;
    if (scopedDcm) raw.daily_cost_by_model = scopedDcm;
    if (!raw.project_billing || typeof raw.project_billing !== "object") raw.project_billing = { project_id: proj.project_id, project_name: proj.project_name };
    const scopedMktUsd = roundUsd(scopedRateCard.reduce((s, r) => s + Number(r.market_value_usd || 0), 0), 2);
    const pBd = proj?.pool_breakdown || raw.project_billing.pool_breakdown || { google_usd: pCost, partner_usd: 0, api_usd: projApiUsd, google_pct: pCost + projApiUsd > 0 ? roundUsd((pCost / (pCost + projApiUsd)) * 100, 1) : 100, partner_pct: 0, api_pct: pCost + projApiUsd > 0 ? roundUsd((projApiUsd / (pCost + projApiUsd)) * 100, 1) : 0, total_usd: roundUsd(pCost + projApiUsd, 2) };
    Object.assign(raw.project_billing, { model_rate_card: cloneJson(scopedRateCard), market_value_usd: scopedMktUsd, api_retail_value_usd: scopedMktUsd, direct_api_usd: projApiUsd, pool_breakdown: cloneJson(pBd), daily_cost_by_pool: cloneJson(scopedPool), ...(scopedDcm ? { daily_cost_by_model: cloneJson(scopedDcm) } : {}) });
    Object.assign(raw.project_scope, { pool_breakdown: cloneJson(pBd), google_pct: Number(pBd.google_pct || 0), partner_pct: Number(pBd.partner_pct || 0), api_pct: Number(pBd.api_pct || 0), daily_cost_by_pool: cloneJson(scopedPool), billing: cloneJson(raw.project_billing) });
    if (V9.DemoGit?.decorateHierarchyWithGit) V9.DemoGit.decorateHierarchyWithGit(raw.project_hierarchy, raw.project_scope); delete raw.speed_first_pass;
    if (V9.DemoSpeed?.decorateSpeed || window.V9DemoSpeed?.decorateSpeed) (V9.DemoSpeed || window.V9DemoSpeed).decorateSpeed(raw, res); else if (window.V9DemoRecent?.decorateSpeed) window.V9DemoRecent.decorateSpeed(raw);
    return raw;
  }
  const DEMO_GH_AVATAR = "https://avatars.githubusercontent.com/u/583231?v=4", DEMO_REPO_BASE = "https://github.com/FrankXLT/agy-nexus-mcp", demoIsoAgo = (h) => new Date(Date.now() - Number(h || 0) * 3600000).toISOString(); let demoGhSignedIn = false;
  const getGitHubStatus = () => (demoGhSignedIn ? { ok: true, connected: true, authenticated: true, signed_in: true, demo: true, login: "octo-demo", handle: "@octo-demo", name: "Octo Demo", avatar_url: DEMO_GH_AVATAR, scopes: ["read:user", "public_repo"], repo: "octo-demo/agy-nexus-mcp", mode: "demo" } : { ok: true, connected: false, authenticated: false, signed_in: false, demo: true, login: "", handle: "", name: "", avatar_url: "", scopes: [], repo: "octo-demo/agy-nexus-mcp", mode: "demo" });
  const toggleGitHubDemoSignIn = (signedIn) => { demoGhSignedIn = typeof signedIn === "boolean" ? signedIn : !demoGhSignedIn; return getGitHubStatus(); };
  const getKnownIssues = (version) => { const ver = String(version || demoAppVersion()).replace(/^v/i, "") || "5.4.1"; return [
    [142, "Quota burndown tooltip clips on narrow split-pane viewports", "Open", "open", "Widen panel past 720px or use Compact density in Appearance.", 9],
    [139, "Manual Price Book sync toast stays visible after closing Settings", "In Progress", "open", "Click the toast close icon or reopen Settings > Budget.", 26],
    [134, "Scoped subagent table resets sort order after timeframe switch", "Fixed in Next Release", "closed", "Re-click the Steps column header after changing the timeframe.", 64],
  ].map(([n, title, status, state, workaround, h]) => ({ id: n, number: n, title, status, state, version: ver, affected_version: ver, workaround, url: `${DEMO_REPO_BASE}/issues/${n}`, updated_at: demoIsoAgo(h) })); };
  const getMyIssues = (login) => { const who = String(login || "").replace(/^@/, "").trim() || "octo-demo"; return [
    [145, "Export scoped billing summary as CSV from Project View", "Triaged", "open", 3, 30, 18],
    [128, "Passkey unlock prompt retains focus after drawer Esc close", "Fixed", "closed", 5, 144, 96],
  ].map(([n, title, status, state, comments, ch, uh]) => ({ id: n, number: n, title, status, state, author: who, handle: `@${who}`, comments, created_at: demoIsoAgo(ch), updated_at: demoIsoAgo(uh), url: `${DEMO_REPO_BASE}/issues/${n}` })); };
  const getCommunityPulse = (version) => { const ver = String(version || demoAppVersion()).replace(/^v/i, "") || "5.4.1"; return {
    release: { version: ver, tag: `v${ver}`, title: `AGY-Nexus v${ver}`, published_at: demoIsoAgo(48), url: `${DEMO_REPO_BASE}/releases/tag/v${ver}` }, source: "github", stale: false,
    items: [["pulse-530", `v${ver}`, "release", `v${ver} GitHub Identity, Issue Tagging & Unsmoothed 7d Pacers`, "GitHub sign-in, visual redaction/pin issue reporter, inline Relay cards, unsmoothed 5h/7d pacers, and full 7d gap recovery.", `${DEMO_REPO_BASE}/releases/tag/v${ver}`, 12], ["pulse-540", "v5.4", "roadmap", "v5.4 Roadmap: Live Git Tree Integration Inside Overwatch Workspaces", "Native branch and linked worktree switching, commit lineage inspection, staged vs. modified and untracked file trees, and clean inline diffs alongside documents and visual captures.", `${DEMO_REPO_BASE}/releases`, 4]].map(([id, tag, kind, title, summary, url, h]) => ({ id, tag, kind, title, summary, url, published_at: demoIsoAgo(h) })) }; };
  function submitDemoIssue(payload) {
    const p = payload && typeof payload === "object" ? payload : {}, ver = String(p.version || demoAppVersion()).replace(/^v/i, "") || "5.4.1", title = String(p.title || `[v${ver}] Issue Report`).trim(), body = String(p.body || p.diagnostics || "Demo issue report preview.").trim(), fallback_url = `${DEMO_REPO_BASE}/issues/new?title=${encodeURIComponent(title)}&body=${encodeURIComponent(body)}`, labels = Array.isArray(p.labels) && p.labels.length ? p.labels.slice(0, 4) : ["triage"], now = new Date().toISOString();
    return (demoGhSignedIn || p.authenticated) ? { ok: true, mode: "preview", demo: true, status: "Preview Ready", fallback_url, issue: { number: 148, title, body, labels, author: "octo-demo", handle: "@octo-demo", state: "preview", url: `${DEMO_REPO_BASE}/issues/148`, created_at: now }, message: "Demo issue preview created for @octo-demo." } : { ok: true, mode: "offline_fallback", demo: true, status: "Offline Fallback", fallback_url, issue: { title, body, labels, state: "draft", url: fallback_url, created_at: now }, message: "Demo offline fallback ready. Open GitHub link to file directly." };
  }
  const demoGitApi = { getDemoGitRepos: (pid) => (V9.DemoGit ? V9.DemoGit.getDemoGitRepos(pid) : { ok: true, demo: true, repos: [] }), getDemoGitTopology: (rid, opts) => (V9.DemoGit ? V9.DemoGit.getDemoGitTopology(rid, opts) : { ok: false }), getDemoGitBranches: (rid, opts) => (V9.DemoGit ? V9.DemoGit.getDemoGitBranches(rid, opts) : { ok: false }), getDemoGitStatus: (rid, wtId) => (V9.DemoGit ? V9.DemoGit.getDemoGitStatus(rid, wtId) : { ok: false }), getDemoGitDiff: (rid, opts) => (V9.DemoGit ? V9.DemoGit.getDemoGitDiff(rid, opts) : { ok: false }) };
  const demoCommunityApi = { getGitHubStatus, toggleGitHubDemoSignIn, getKnownIssues, getMyIssues, getCommunityPulse, submitDemoIssue }; V9.DemoAdapter = Object.assign({ getDemoStatsBundle: getScopedDemoStatsBundle, getDemoBounds, isPresetAvailable, getDemoWorkspaceTree, getDemoSessionBucket, getDemoDocFile, redactDemoRepo }, demoCommunityApi, demoGitApi); V9.Demo = Object.assign(V9.Demo || {}, demoCommunityApi);
})();
