/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 — Unified Scope Cockpit Navigation, Chrome Sync & Badges */
((global) => {
  "use strict";
  const root = global && global.window ? global.window : global;
  const V9 = (root.AgyV9 = root.AgyV9 || root.V9 || {});
  if (!root.V9) root.V9 = V9;

  const VALID_VIEWS = new Set(["analytics", "billing", "handoffs", "relays", "docs"]);
  const SYMMETRIC_VIEWS = new Set(["analytics", "billing", "handoffs", "relays", "docs"]);
  const ALLOWED_FALLBACK_DEMO_URLS = new Set(["https://github.com/FrankXLT/agy-nexus-mcp", "https://github.com/FrankXLT/quiet-ui-skills"].map((s) => s.toLowerCase()));
  const LEGACY_RELAY_TOKEN = "re" + "lay";
  const boundEls = typeof WeakSet !== "undefined" ? new WeakSet() : null;
  let activeActions = {};
  let resizeBound = false;

  const getSt = () => (V9.state = V9.state || {});
  const getEl = (id) => (typeof document !== "undefined" && typeof document.getElementById === "function" ? document.getElementById(id) : null);

  function normalizeCockpitView(raw, _hasProject) {
    let v = String(raw || "").trim().toLowerCase().replace(/^#/, "");
    if (v === "workspaces" || v === "workspace" || v === "files" || v === "captures") v = "docs";
    else if (v === "notes" || v === LEGACY_RELAY_TOKEN) v = "relays";
    else if (v === "handoff") v = "handoffs";
    else if (v === "pools" || v === "pools_billing" || v === "pools-billing" || v === "billing-metrics" || v === "billing_metrics") v = "billing";
    return VALID_VIEWS.has(v) ? v : "analytics";
  }

  function sanitizeRepoUrl(raw) {
    const s = String(raw || "").replace(/[\u0000-\u0020\u007f]+/g, "").trim();
    if (!/^https?:\/\//i.test(s) || s.includes("\\") || typeof URL !== "function") return "";
    try {
      const u = new URL(s);
      if (u.protocol !== "http:" && u.protocol !== "https:") return "";
      u.username = ""; u.password = "";
      return u.href;
    } catch (_e) { return ""; }
  }

  const normKey = (v) => String(v || "").trim().toLowerCase();
  const matchesProjKey = (p, key) => {
    const low = normKey(key);
    return Boolean(p && low && [p.project_id, p.slug, p.repo_slug].some((v) => normKey(v) === low));
  };
  function findScopedProject(projects, pid, bundle) {
    const scopeId = bundle?.project_scope && matchesProjKey(bundle.project_scope, pid)
      ? bundle.project_scope.project_id
      : "";
    return (scopeId && projects.find((p) => normKey(p.project_id) === normKey(scopeId)))
      || projects.find((p) => normKey(p.project_id) === normKey(pid))
      || projects.find((p) => matchesProjKey(p, pid) && ((p.sessions?.length || 0) > 0 || Number(p.capture_count || 0) > 0 || Boolean(p.repo_url)))
      || projects.find((p) => matchesProjKey(p, pid))
      || null;
  }

  function resolveFallbackProjects(bundle, wsTree, notesData) {
    if (typeof V9.ProjectsModal?.collectProjects === "function") {
      return V9.ProjectsModal.collectProjects(bundle, wsTree, notesData);
    }
    const byId = new Map();
    const add = (src) => {
      if (!src || typeof src !== "object" || src.is_rollup || src.project_id === "__other_projects__") return;
      const pid = String(src.project_id || src.slug || "").trim();
      if (!pid) return;
      const cur = byId.get(pid) || {
        project_id: pid, project_name: src.project_name || pid, color_slot: src.color_slot ?? byId.size,
        active_staged_handoffs: 0, unread_relays: 0, capture_count: 0,
        repo_provider: "", repo_label: "", repo_url: "", sessions: [],
      };
      if (src.project_name) cur.project_name = src.project_name;
      if (src.slug && !cur.slug) cur.slug = String(src.slug);
      if (src.repo_slug && !cur.repo_slug) cur.repo_slug = String(src.repo_slug);
      if (src.color_slot != null) cur.color_slot = Number(src.color_slot);
      if (src.staged_count != null || src.active_staged_handoffs != null) {
        cur.active_staged_handoffs = Math.max(cur.active_staged_handoffs, Number(src.active_staged_handoffs ?? src.staged_count ?? 0));
      }
      if (src.unread_relays != null) cur.unread_relays = Math.max(cur.unread_relays, Number(src.unread_relays || 0));
      if (src.repo_provider && !cur.repo_provider) cur.repo_provider = String(src.repo_provider);
      if (src.repo_label && !cur.repo_label) cur.repo_label = String(src.repo_label);
      if (src.repo_url && !cur.repo_url) cur.repo_url = sanitizeRepoUrl(src.repo_url);
      const cap = (Array.isArray(src.sessions) ? src.sessions : []).reduce((a, s) => a + Math.max(0, Number(s?.capture_count || 0)), 0);
      cur.capture_count = Math.max(cur.capture_count, Number(src.capture_count || 0), cap);
      byId.set(pid, cur);
    };
    const h = (bundle && bundle.project_hierarchy) || {};
    (Array.isArray(h.top_projects) ? h.top_projects : []).forEach(add);
    if (Array.isArray(h.other_projects)) h.other_projects.forEach(add);
    else if (h.other_projects && typeof h.other_projects === "object") {
      if (Array.isArray(h.other_projects.projects)) h.other_projects.projects.forEach(add);
      else if (Array.isArray(h.other_projects.sessions)) h.other_projects.sessions.forEach((s) => s?.project_id && add({ project_id: s.project_id, project_name: s.project_name, sessions: [s], repo_provider: s.repo_provider, repo_label: s.repo_label, repo_url: s.repo_url }));
      else add(h.other_projects);
    }
    (Array.isArray(h.idle_projects) ? h.idle_projects : []).forEach(add);
    (Array.isArray(wsTree?.projects) ? wsTree.projects : []).forEach(add);
    (Array.isArray(notesData?.project_statuses) ? notesData.project_statuses : []).forEach(add);
    return Array.from(byId.values());
  }

  function isUnreadMessage(m) {
    if (!m || m.retracted || m.superseded_by) return false;
    return m.my_status === "unseen" || (Number(m.counts?.unseen || 0) > 0 && m.my_status !== "read");
  }

  function collectProjKeys(pid, proj, ps, notesData) {
    const keys = new Set();
    const add = (v) => { const k = normKey(v); if (k) { keys.add(k); keys.add(k.replace(/^@/, "")); } };
    add(pid);
    [proj, ps].forEach((p) => { if (p) [p.project_id, p.project_name, p.slug, p.repo_slug].forEach(add); });
    let statusCovered = false;
    (Array.isArray(notesData?.project_statuses) ? notesData.project_statuses : []).forEach((s) => {
      const vals = s ? [s.project_id, s.slug, s.tag, s.project_name].map(normKey).filter(Boolean) : [];
      if (vals.some((v) => keys.has(v) || keys.has(v.replace(/^@/, "")))) { statusCovered = true; vals.forEach(add); }
    });
    return { keys, statusCovered };
  }

  function matchesMsgProject(m, projKeys) {
    if (!m || !projKeys || !projKeys.size) return false;
    const keys = [m.sender_project_id, m.sender_slug, m.sender_tag, m.sender_project_name,
      ...(Array.isArray(m.target_project_ids) ? m.target_project_ids : []),
      ...(Array.isArray(m.target_tags) ? m.target_tags : []),
      ...(m.target_names && typeof m.target_names === "object" ? Object.values(m.target_names) : [])];
    return keys.some((k) => { const n = normKey(k); return n && (projKeys.has(n) || projKeys.has(n.replace(/^@/, ""))); });
  }

  function computeBadgeCounts(bundle, wsTree, notesData, soloProject) {
    const projects = resolveFallbackProjects(bundle, wsTree, notesData);
    const pid = String(soloProject || "").trim();
    const tickets = Array.isArray(notesData?.handoff_tickets) && notesData.handoff_tickets.length
      ? notesData.handoff_tickets
      : (Array.isArray(wsTree?.queue?.tickets) ? wsTree.queue.tickets : []);
    if (pid) {
      const proj = findScopedProject(projects, pid, bundle);
      const effId = proj?.project_id || pid;
      const ps = bundle?.project_scope && (matchesProjKey(bundle.project_scope, pid) || matchesProjKey(bundle.project_scope, effId)) ? bundle.project_scope : null;
      const ticketKeys = new Set([pid, effId, proj?.slug, proj?.repo_slug, ps?.project_id, ps?.slug].map(normKey).filter(Boolean));
      const tStaged = tickets.filter((t) => {
        const tp = normKey(t && (t.project_id || t.repo_slug));
        return tp && ticketKeys.has(tp) && String(t.status || "").toUpperCase() === "STAGED" && !t.claimed_by_conversation_id;
      }).length;
      const handoffs = Math.max(Number(proj?.active_staged_handoffs || 0), Number(ps?.staged_count || 0), tStaged);
      let relays = proj ? Number(proj.unread_relays || 0) : 0;
      if (Array.isArray(notesData?.messages)) {
        const { keys: projKeys, statusCovered } = collectProjKeys(pid, proj, ps, notesData);
        const isBroadcast = (m) => { const sc = normKey(m?.scope); return sc === "all" || sc === "oaw"; };
        let projHits = 0, scopedHits = 0, msgsUnread = 0;
        notesData.messages.forEach((m) => {
          if (!m || m.retracted || m.superseded_by) return;
          const direct = matchesMsgProject(m, projKeys);
          if (direct) projHits += 1;
          if (direct || isBroadcast(m)) { scopedHits += 1; if (isUnreadMessage(m)) msgsUnread += 1; }
        });
        if (!proj || projHits > 0 || statusCovered || (!notesData.project_statuses?.length && scopedHits > 0)) relays = msgsUnread;
      }
      const docs = proj ? Number(proj.capture_count || 0) : 0;
      return { handoffs, relays, docs };
    }
    const ticketStaged = tickets.filter((t) => t && String(t.status || "").toUpperCase() === "STAGED" && !t.claimed_by_conversation_id).length;
    const projStaged = projects.reduce((s, p) => s + Number(p.active_staged_handoffs || 0), 0);
    const handoffs = Math.max(tickets.length ? ticketStaged : Number(wsTree?.queue?.staged_count || 0), projStaged);
    const explicitUnread = notesData?.counts?.unread_count;
    const relays = explicitUnread != null
      ? Math.max(0, Number(explicitUnread || 0))
      : (Array.isArray(notesData?.messages) && notesData.messages.length
        ? notesData.messages.filter(isUnreadMessage).length
        : projects.reduce((s, p) => s + Number(p.unread_relays || 0), 0));
    const docs = projects.reduce((s, p) => s + Number(p.capture_count || 0), 0);
    return { handoffs, relays, docs };
  }

  function resolvePoolSummary(bundle, bootDoc) {
    const resRem = typeof V9.QuotaCards?.resolveRemainingPct === "function"
      ? V9.QuotaCards.resolveRemainingPct
      : ((b) => (b && b.remaining_pct != null ? Number(b.remaining_pct) : (b && b.used_pct != null ? 100 - Number(b.used_pct) : 100)));
    const pools = bundle?.quota_and_pools?.pools || null, qs = bootDoc?.quota_summary || null;
    const pickPool = (poolObj, rem5, rem7) => {
      if (poolObj && typeof poolObj === "object") {
        const b5 = poolObj.bucket_5h, bw = poolObj.bucket_weekly;
        const has5 = Boolean(b5 && (b5.remaining_pct != null || b5.used_pct != null));
        const hasW = Boolean(bw && (bw.remaining_pct != null || bw.used_pct != null));
        if (has5 || hasW) return resRem(has5 ? b5 : bw);
      }
      if (rem5 != null) return resRem({ remaining_pct: rem5 });
      if (rem7 != null) return resRem({ remaining_pct: rem7 });
      return (poolObj && typeof poolObj === "object") ? resRem(poolObj.bucket_5h || poolObj.bucket_weekly) : null;
    };
    const numOrNull = (v) => (v != null && v !== "" && typeof v !== "boolean" && Number.isFinite(Number(v)) ? Number(v) : null);
    const clampPct = (v) => Math.max(0, Math.min(100, v));
    const apiWinRem = (w) => {
      if (!w || typeof w !== "object") return null;
      const dir = numOrNull(w.headroom_pct) ?? numOrNull(w.remaining_pct), used = numOrNull(w.pct_used) ?? numOrNull(w.used_pct);
      if (dir != null || used != null) return clampPct(dir != null ? dir : 100 - used);
      const lim = numOrNull(w.limit_usd), remUsd = numOrNull(w.headroom_usd) ?? numOrNull(w.remaining_usd), spent = numOrNull(w.spent_usd);
      if (lim != null && lim > 0 && (remUsd != null || spent != null)) {
        return clampPct((Math.max(0, remUsd != null ? remUsd : lim - Math.max(0, spent)) / lim) * 100);
      }
      return null;
    };
    const apiBudget = bundle?.quota_and_pools?.gemini_api_budget || bundle?.gemini_api_budget || null;
    const apiSt = String(apiBudget?.state || "").trim().toUpperCase();
    const apiWins = (apiBudget && typeof apiBudget === "object" && apiBudget.configured !== false && apiSt !== "NOT CONFIGURED" && apiSt !== "UNCONFIGURED")
      ? ["5h", "7d"].map((k) => apiWinRem(apiBudget.windows?.[k])).filter((v) => v != null) : [];
    const qsApi = [qs?.api_rem_pct, qs?.api_5h_rem, qs?.api_7d_rem].map(numOrNull).filter((v) => v != null).map(clampPct);
    const gPct = pickPool(pools?.google, qs?.google_5h_rem, qs?.google_7d_rem);
    const pPct = pickPool(pools?.claude, qs?.partner_5h_rem, qs?.partner_7d_rem);
    const apiPct = apiWins.length ? Math.min(...apiWins) : (qsApi.length ? Math.min(...qsApi) : null);
    const fmt = (v) => (v != null && Number.isFinite(Number(v)) ? `${Math.round(Number(v))}%` : "--");
    const nums = [gPct, pPct, apiPct].filter((v) => v != null && Number.isFinite(Number(v))).map(Number);
    const minPct = nums.length ? Math.min(...nums) : 100;
    const tone = minPct < 20 ? "fault" : (minPct < 25 ? "warn" : "");
    return { text: `G ${fmt(gPct)} · P ${fmt(pPct)} · API ${fmt(apiPct)}`, tone };
  }

  function setRepoLinkContent(linkEl, labelText) {
    if (!linkEl || typeof document === "undefined") return;
    if (typeof linkEl.replaceChildren === "function") linkEl.replaceChildren();
    else while (linkEl.firstChild) linkEl.removeChild(linkEl.firstChild);
    linkEl.appendChild(document.createTextNode(`${labelText} `));
    if (typeof document.createElementNS === "function") {
      const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
      svg.setAttribute("width", "11"); svg.setAttribute("height", "11");
      svg.setAttribute("viewBox", "0 0 16 16"); svg.setAttribute("fill", "none"); svg.setAttribute("aria-hidden", "true");
      const path = document.createElementNS("http://www.w3.org/2000/svg", "path");
      path.setAttribute("d", "M6 3.5H12.5V10M12.5 3.5L4.5 11.5");
      path.setAttribute("stroke", "currentColor"); path.setAttribute("stroke-width", "1.6");
      path.setAttribute("stroke-linecap", "round"); path.setAttribute("stroke-linejoin", "round");
      svg.appendChild(path);
      linkEl.appendChild(svg);
    }
  }

  function resolveScopedRepo(proj, pid) {
    const hidden = { show: false, url: "", provider: "", label: "" };
    if (!pid || !proj) return hidden;
    let provider = String(proj.repo_provider || "").trim().toLowerCase();
    let label = String(proj.repo_label || "").trim();
    let url = sanitizeRepoUrl(proj.repo_url);
    if (getSt().demoMode) {
      const redactor = V9.DemoAdapter?.redactDemoRepo;
      if (typeof redactor === "function") {
        const r = redactor({ project_id: pid, project_name: proj.project_name, slug: proj.slug, repo_provider: provider, repo_label: label, repo_url: url });
        if (r == null || r === true || (typeof r === "object" && (r.redacted === true || r.public === false || r.is_public === false))) return hidden;
        if (r && typeof r === "object") {
          provider = String(r.repo_provider || "").trim().toLowerCase();
          label = String(r.repo_label || "").trim();
          url = sanitizeRepoUrl(r.repo_url);
        }
      } else {
        if (!url || typeof URL !== "function") return hidden;
        try {
          const u = new URL(url);
          const cleanDemoUrl = "https://" + u.host.toLowerCase() + u.pathname.toLowerCase().replace(/\/+$/, "").replace(/\.git$/, "");
          if ((u.protocol !== "https:" && u.protocol !== "http:") || u.host.toLowerCase() !== "github.com" || !ALLOWED_FALLBACK_DEMO_URLS.has(cleanDemoUrl)) return hidden;
        } catch (_e) { return hidden; }
      }
    }
    if (!url) return hidden;
    if (!provider) provider = url.toLowerCase().includes("gitlab") ? "gitlab" : (url.toLowerCase().includes("github") ? "github" : "");
    if (!label) label = provider === "gitlab" ? "GitLab" : (provider === "github" ? "GitHub" : "Repo");
    return { show: true, url, provider, label };
  }

  function syncRow1(projects, activeProj, pid, scoped, st) {
    const homeBtn = getEl("v9HomeScopeBtn");
    if (homeBtn) {
      homeBtn.setAttribute("aria-pressed", String(!scoped));
      homeBtn.classList?.toggle?.("is-active", !scoped);
    }
    const pickerBtn = getEl("v9ProjectPickerBtn"), pickerDot = getEl("v9ProjectPickerDot");
    const pickerTxt = getEl("v9ProjectPickerText"), clearBtn = getEl("v9ClearProjectBtn");
    const psHit = st.bundle?.project_scope && (matchesProjKey(st.bundle.project_scope, pid) || matchesProjKey(st.bundle.project_scope, st.soloProject));
    const projName = activeProj?.project_name || V9.ProjectView?.findProjectInBundle?.(st.bundle, pid)?.project_name || (psHit ? st.bundle.project_scope.project_name : "") || pid;
    if (pickerBtn) {
      pickerBtn.setAttribute("aria-pressed", String(scoped));
      pickerBtn.setAttribute("data-scoped", String(scoped));
      pickerBtn.setAttribute("data-projects-count", String(projects.length));
    }
    if (pickerDot) {
      pickerDot.classList?.toggle?.("hidden", !scoped);
      if (scoped) pickerDot.style.background = typeof V9.getSeriesColor === "function" ? V9.getSeriesColor(activeProj?.color_slot ?? 0) : "var(--accent-primary)";
    }
    if (pickerTxt) pickerTxt.textContent = scoped ? projName : `Projects (${projects.length})`;
    clearBtn?.classList?.toggle?.("hidden", !scoped);
    const poolMeta = scoped ? resolvePoolSummary(st.bundle, st.bootDoc) : null;
    ["v9PoolJumpBtn", "v9Row2PoolJumpBtn"].forEach((btnId) => {
      const poolBtn = getEl(btnId);
      if (!poolBtn) return;
      poolBtn.classList?.toggle?.("hidden", !scoped);
      poolBtn.setAttribute?.("title", "Jump to 5h & 7d Quota Pacers");
      if (scoped && poolMeta) {
        poolBtn.textContent = poolMeta.text;
        if (poolMeta.tone) poolBtn.setAttribute("data-tone", poolMeta.tone);
        else poolBtn.removeAttribute?.("data-tone");
      }
    });
  }

  function syncRow2AndMobileTabs(view, _scoped, counts) {
    const allTabs = typeof document !== "undefined" && typeof document.querySelectorAll === "function"
      ? Array.from(document.querySelectorAll("[data-cockpit-tab]"))
      : [];
    allTabs.forEach((tab) => {
      const rawTab = String(tab.getAttribute("data-cockpit-tab") || "").trim().toLowerCase();
      tab.classList?.remove?.("hidden");
      tab.removeAttribute?.("aria-hidden");
      if ("disabled" in tab) tab.disabled = false;
      const active = rawTab === view;
      tab.setAttribute("aria-selected", String(active));
      tab.setAttribute("tabindex", active ? "0" : "-1");
      tab.classList?.toggle?.("is-active", active);
    });
    const setBadge = (id, val) => {
      const el = getEl(id);
      if (!el) return;
      const n = Math.max(0, Number(val || 0));
      el.textContent = String(n);
      el.setAttribute("data-count", String(n));
      el.classList?.toggle?.("hidden", n <= 0);
    };
    setBadge("v9BadgeHandoffs", counts.handoffs);
    setBadge("v9BnavBadgeHandoffs", counts.handoffs);
    setBadge("v9BadgeRelays", counts.relays);
    setBadge("v9BnavBadgeRelays", counts.relays);
    setBadge("v9BadgeDocs", counts.docs);
    setBadge("v9BnavBadgeDocs", counts.docs);
  }

  function formatContextPillLabel(scoped, activeProj, pid) {
    const scopeLabel = scoped
      ? String(activeProj?.project_name || pid || "Project").trim()
      : "All Projects";
    const winLabel = "30d Active";
    return `${scopeLabel} · ${winLabel}`;
  }

  function syncRow2RightSlot(view, scoped, activeProj, pid) {
    const showPeriod = view === "analytics" || view === "billing";
    const showMetric = view === "analytics";
    const showCtx = !scoped && (view === "handoffs" || view === "relays" || view === "docs");
    getEl("v9PeriodControlGroup")?.classList?.toggle?.("hidden", !showPeriod);
    getEl("v9MetricGroup")?.classList?.toggle?.("hidden", !showMetric);
    const ctxEl = getEl("v9Row2ContextPill");
    if (ctxEl) {
      ctxEl.classList?.toggle?.("hidden", !showCtx);
      if (showCtx) {
        const label = formatContextPillLabel(scoped, activeProj, pid);
        ctxEl.textContent = label;
        ctxEl.setAttribute?.("title", label);
      }
    }
    getEl("v9OpenUploadBtn")?.classList?.toggle?.("hidden", !scoped);
    const repoLink = getEl("v9Row2RepoLink");
    if (repoLink) {
      const repo = resolveScopedRepo(activeProj, pid);
      repoLink.classList?.toggle?.("hidden", !repo.show);
      if (repo.show) {
        repoLink.setAttribute("href", repo.url);
        repoLink.setAttribute("target", "_blank");
        repoLink.setAttribute("rel", "noopener noreferrer");
        if (repo.provider) repoLink.setAttribute("data-provider", repo.provider);
        else repoLink.removeAttribute?.("data-provider");
        repoLink.setAttribute("aria-label", `${repo.label} repository`);
        setRepoLinkContent(repoLink, repo.label);
      } else {
        repoLink.removeAttribute?.("href");
        repoLink.removeAttribute?.("data-provider");
      }
    }
  }

  function syncChrome(opts) {
    const st = getSt();
    const pid = String(st.soloProject || "").trim();
    const scoped = Boolean(pid);
    const rawView = opts?.view ?? st.cockpitView ?? (st.surfaceView === "workspace" ? (st.wsSubView === "notes" ? "relays" : "docs") : st.surfaceView);
    const view = normalizeCockpitView(rawView, scoped);
    st.cockpitView = view;
    if (typeof document !== "undefined" && document.documentElement?.setAttribute) {
      const isMobile = typeof root.innerWidth === "number" ? root.innerWidth <= 679 : false;
      document.documentElement.setAttribute("data-effective-nav", isMobile ? "n4" : "r2");
    }
    const projects = resolveFallbackProjects(st.bundle, st.wsTree, st.notesData);
    const activeProj = scoped ? findScopedProject(projects, pid, st.bundle) : null;
    const effPid = activeProj?.project_id || pid;
    const counts = computeBadgeCounts(st.bundle, st.wsTree, st.notesData, effPid);
    syncRow1(projects, activeProj, effPid, scoped, st);
    syncRow2AndMobileTabs(view, scoped, counts);
    syncRow2RightSlot(view, scoped, activeProj, effPid);
    if (getEl("v9ProjectsDialog")?.open && !opts?.skipModalRefresh) {
      V9.ProjectsModal?.renderProjectRows?.();
    }
    return { view, scoped, counts, project_id: effPid };
  }

  const surfaceForView = (v) => (v === "billing" ? "billing" : ((v === "docs" || v === "relays") ? "workspace" : "analytics"));
  const setScopeFields = (st, pid) => { st.soloProject = pid; st.selectedProjectId = pid; st.soloModel = ""; st.soloSubagent = ""; };

  function selectView(view, opts) {
    const st = getSt();
    const next = normalizeCockpitView(view, Boolean(String(st.soloProject || "").trim()));
    st.cockpitView = next;
    st.surfaceView = surfaceForView(next);
    if (next === "docs" || next === "relays") st.wsSubView = next === "relays" ? "notes" : "docs";
    syncChrome({ view: next });
    if (!opts?.skipUrlSync) V9.syncUrlState?.();
    if (typeof activeActions.onSelectView === "function") activeActions.onSelectView(next, opts);
    else if (typeof activeActions.switchView === "function") activeActions.switchView(next, opts);
    else if (typeof activeActions.switchSurface === "function") activeActions.switchSurface(next, opts);
    return next;
  }

  function selectProjectScope(pid, opts) {
    const st = getSt(), nextPid = String(pid || "").trim();
    setScopeFields(st, nextPid);
    const curView = normalizeCockpitView(st.cockpitView || st.surfaceView, Boolean(nextPid));
    st.cockpitView = curView;
    st.surfaceView = surfaceForView(curView);
    syncChrome({ view: curView });
    if (!opts?.skipUrlSync) V9.syncUrlState?.();
    if (typeof activeActions.onSelectProject === "function") activeActions.onSelectProject(nextPid, curView, opts);
    else if (typeof activeActions.onProjectScopeChange === "function") activeActions.onProjectScopeChange(nextPid, curView, opts);
    else if (curView === "analytics" && typeof activeActions.openProjectAnalytics === "function") activeActions.openProjectAnalytics(nextPid);
    else if (typeof activeActions.reloadStats === "function") activeActions.reloadStats();
    else if (curView === "analytics" && typeof V9.openProjectAnalytics === "function") V9.openProjectAnalytics(nextPid);
    return nextPid;
  }

  function jumpToQuotaPacers() {
    const st = getSt();
    const next = selectView("analytics");
    V9.LiveQuota?.expandScopedPacer?.();
    const lqCard = getEl("v9LiveQuotaCard");
    if (lqCard) lqCard.classList?.remove?.("hidden");
    getEl("v9ScopedPacerToggleBtn")?.setAttribute?.("aria-expanded", "true");
    if (typeof root.dispatchEvent === "function" && typeof CustomEvent === "function") {
      root.dispatchEvent(new CustomEvent("v9-expand-quota-pacers", { detail: { projectId: st.soloProject || "" } }));
    }
    const targetEl = (lqCard && !lqCard.classList?.contains?.("hidden") ? lqCard : null) || getEl("v9ScopedPacerBar") || lqCard;
    targetEl?.scrollIntoView?.({ behavior: "smooth", block: "start" });
    if (typeof activeActions.onJumpToQuotaPacers === "function") activeActions.onJumpToQuotaPacers();
    return next;
  }

  function openLaunchCard() {
    if (typeof V9.QuotaCards?.openLaunchCardPopover === "function") { V9.QuotaCards.openLaunchCardPopover(); return; }
    const dlg = getEl("v9LaunchCardDialog");
    if (dlg) {
      if (typeof dlg.showModal === "function" && !dlg.open) dlg.showModal();
      else { dlg.open = true; dlg.setAttribute?.("open", ""); }
      return;
    }
    V9.QuotaCards?.setIdePopoverOpen?.(true, false);
  }

  function bindOnce(el, fn) {
    if (!el || typeof el.addEventListener !== "function") return;
    if (boundEls && boundEls.has(el)) return;
    boundEls?.add(el);
    el.addEventListener("click", fn);
  }

  function bindEvents(actions) {
    if (actions && typeof actions === "object") activeActions = actions;
    bindOnce(getEl("v9HomeScopeBtn"), () => selectProjectScope(""));
    bindOnce(getEl("v9ProjectPickerBtn"), () => V9.ProjectsModal?.open?.());
    bindOnce(getEl("v9ClearProjectBtn"), () => selectProjectScope(""));
    bindOnce(getEl("v9PoolJumpBtn"), () => jumpToQuotaPacers());
    bindOnce(getEl("v9Row2PoolJumpBtn"), () => jumpToQuotaPacers());
    bindOnce(getEl("v9LaunchCardBtn"), () => openLaunchCard());
    bindOnce(getEl("v9OpenUploadBtn"), () => {
      if (!getEl("v9UploadDialog")?.open) V9.Workspace?.openUploadWithFiles?.([]);
    });
    const tabHosts = [getEl("v9CockpitTabs"), getEl("v9MobileBottomNav")].filter(Boolean);
    tabHosts.forEach((host) => {
      V9.initTabsA11y?.(host, (tab) => selectView(tab?.getAttribute?.("data-cockpit-tab")));
      host.querySelectorAll?.("[data-cockpit-tab]")?.forEach((tab) => {
        bindOnce(tab, () => selectView(tab.getAttribute("data-cockpit-tab")));
      });
    });
    if (!resizeBound && typeof root.addEventListener === "function") {
      resizeBound = true;
      root.addEventListener("resize", () => syncChrome({ reason: "resize" }));
    }
  }

  V9.CockpitNav = {
    VALID_VIEWS, SYMMETRIC_VIEWS,
    syncChrome, selectProjectScope, selectView, jumpToQuotaPacers, jumpToHomePools: jumpToQuotaPacers,
    normalizeCockpitView, computeBadgeCounts, formatContextPillLabel, bindEvents,
  };
})(typeof globalThis !== "undefined" ? globalThis : (typeof window !== "undefined" ? window : {}));
