/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 — Unified Git Cockpit Data Layer (Live API + Demo Normalization & Graph Filtering) */
((root) => {
  const V9 = (root.AgyV9 = root.AgyV9 || root.V9 || {});
  if (!root.V9) root.V9 = V9;
  const CACHE_TTL_MS = 10000, MAX_CACHE_ENTRIES = 64, ROLLOVER_SEAM_STEPS = 700, cache = new Map();

  const isDemo = () => Boolean(V9.state?.demoMode || (typeof root.AGY_STATIC_SHOWCASE !== "undefined" && root.AGY_STATIC_SHOWCASE) || V9.isStaticShowcase?.());
  const normSlug = (v) => String(v || "").trim().toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "");
  const cleanRefName = (raw) => String(raw || "").split("->").pop().replace(/^tag:\s*/i, "").trim();
  const authorInitials = (name) => {
    const p = String(name || "").trim().split(/[\s._-]+/).filter(Boolean);
    return !p.length ? "??" : (p.length === 1 ? p[0].slice(0, 2) : `${p[0][0]}${p[p.length - 1][0]}`).toUpperCase();
  };
  const clearCache = () => { cache.clear(); };
  function getCached(key, force) {
    if (force) return null;
    const hit = cache.get(key);
    if (!hit || (Date.now() - hit.ts) > CACHE_TTL_MS) { if (hit) cache.delete(key); return null; }
    return hit.value;
  }
  function setCached(key, value) {
    if (cache.size >= MAX_CACHE_ENTRIES) { const k = cache.keys().next().value; if (k !== undefined) cache.delete(k); }
    cache.set(key, { ts: Date.now(), value });
    return value;
  }
  function buildQuery(params) {
    const qs = new URLSearchParams();
    Object.keys(params || {}).forEach((k) => { const v = params[k]; if (v !== undefined && v !== null && v !== "") qs.set(k, String(v)); });
    const s = qs.toString(); return s ? `?${s}` : "";
  }
  async function liveFetchJson(path) {
    if (typeof V9.apiFetch !== "function") { const err = new Error("API client unavailable"); err.status = 503; throw err; }
    try {
      const res = await V9.apiFetch(path);
      if (res && res.ok === false && res.locked === true) {
        const err = new Error(res.error || "Authentication required."); err.status = 401; err.authRequired = true;
        V9.handleUnauthorized?.(err.message); throw err;
      }
      return res;
    } catch (err) {
      if (err && (err.status === 401 || err.status === 403)) { err.authRequired = true; if (err.status === 401) V9.handleUnauthorized?.("Session locked — sign in to view Git Cockpit."); }
      throw err;
    }
  }

  function normalizeWorktree(w) {
    const r = w && typeof w === "object" ? w : {}, branch = String(r.branch || ""), headSha = String(r.head_sha || "");
    const uncomm = r.uncommitted && typeof r.uncommitted === "object"
      ? Object.assign({ staged_count: 0, modified_count: 0, untracked_count: 0, conflicted_count: 0, dirty_files_total: 0 }, r.uncommitted)
      : { staged_count: 0, modified_count: 0, untracked_count: 0, conflicted_count: 0, dirty_files_total: Number(r.dirty_count || 0) };
    return {
      worktree_id: String(r.worktree_id || ""), label: String(r.label || branch || r.worktree_id || ""),
      display_path: String(r.display_path || r.path || ""), branch, ref: String(r.ref || (branch ? `refs/heads/${branch}` : "")),
      head_sha: headSha, short_sha: String(r.short_sha || headSha.slice(0, 8)), detached: Boolean(r.detached),
      is_primary: Boolean(r.is_primary ?? r.is_main), accessible: r.accessible !== false, locked: Boolean(r.locked), prunable: Boolean(r.prunable),
      dirty_count: Number(r.dirty_count ?? uncomm.dirty_files_total ?? 0), uncommitted: uncomm,
      numstat: r.numstat && typeof r.numstat === "object" ? r.numstat : { added: 0, deleted: 0 },
      session_id: String(r.session_id || ""), handoff_id: String(r.handoff_id || ""),
      owner_name: String(r.owner_name || ""), owner_initials: String(r.owner_initials || (r.owner_name ? authorInitials(r.owner_name) : "")),
    };
  }

  function normalizeRepo(raw) {
    const r = raw && typeof raw === "object" ? raw : {}, sum = r.summary && typeof r.summary === "object" ? r.summary : r;
    const headSha = String(sum.head_sha || r.head_sha || ""), defBranch = String(r.default_branch || sum.default_branch || "main");
    const repoId = String(r.repo_id || r.project_id || r.slug || r.repo_slug || "");
    return {
      repo_id: repoId, project_id: String(r.project_id || repoId), project_name: String(r.project_name || r.name || r.slug || repoId),
      slug: String(r.slug || r.repo_slug || normSlug(repoId)), display_path: String(r.display_path || r.repo_url || ""),
      worktree_accessible: r.worktree_accessible !== false, parity_mode: String(r.parity_mode || "primary"),
      is_registered: typeof r.is_registered === "boolean" ? r.is_registered : !String(r.project_id || repoId).startsWith("ws:"),
      unborn: Boolean(sum.unborn ?? r.unborn),
      default_branch: defBranch, release_branch: String(r.release_branch || ""), release_tag: String(r.release_tag || ""),
      worktrees: Array.isArray(r.worktrees) ? r.worktrees.map(normalizeWorktree) : [],
      branch_chips: Array.isArray(r.branch_chips) ? r.branch_chips : (Array.isArray(sum.branch_chips) ? sum.branch_chips : []),
      summary: {
        available: sum.available !== false, unborn: Boolean(sum.unborn ?? r.unborn), active_branch: String(sum.active_branch || r.active_branch || defBranch),
        dirty_count: Number(sum.dirty_count ?? r.dirty_count ?? 0), staged_count: Number(sum.staged_count ?? r.staged_count ?? 0),
        modified_count: Number(sum.modified_count ?? r.modified_count ?? 0), untracked_count: Number(sum.untracked_count ?? r.untracked_count ?? 0),
        conflicted_count: Number(sum.conflicted_count ?? r.conflicted_count ?? 0), branch_count: Number(sum.branch_count ?? r.branch_count ?? 1),
        additions: Number(sum.additions ?? r.additions ?? 0), deletions: Number(sum.deletions ?? r.deletions ?? 0),
        worktree_count: Number(sum.worktree_count ?? r.worktree_count ?? 1), ahead: Number(sum.ahead ?? r.ahead ?? 0), behind: Number(sum.behind ?? r.behind ?? 0),
        head_sha: headSha, short_sha: String(sum.short_sha || r.short_sha || sum.head_sha || r.head_sha || "").trim().slice(0, 7), head_at: String(sum.head_at || r.head_at || ""),
        active_sessions_count: Number(sum.active_sessions_count ?? r.active_sessions_count ?? 0),
      },
    };
  }

  function isPlaceholderAuthorName(n) { const s = String(n || "").trim(); return !s || /^unknown$/i.test(s) || s === "Local Worktree"; }

  function normalizeAuthor(item) {
    const c = item && typeof item === "object" ? item : {};
    const cands = [c.author, c.attribution?.author].filter((o) => o && typeof o === "object");
    const au = cands.find((o) => !isPlaceholderAuthorName(o.name)) || cands[0] || {};
    const rawName = (!isPlaceholderAuthorName(au.name) ? String(au.name) : String(c.author_name || c.owner_name || au.name || "")).trim();
    const isUnknown = isPlaceholderAuthorName(rawName);
    const explicitInit = au.initials !== undefined ? String(au.initials) : String(c.author_initials || c.owner_initials || "");
    const initials = (isUnknown && !explicitInit) ? "" : String(explicitInit || authorInitials(rawName)).toUpperCase();
    return { name: rawName || "Local Worktree", initials, handle_hash: String(au.handle_hash || c.handle_hash || normSlug(rawName || "local")) };
  }

  function normalizeAttribution(item, author) {
    const c = item && typeof item === "object" ? item : {}, a = c.attribution && typeof c.attribution === "object" ? c.attribution : {};
    const tier = Number(a.tier ?? c.attribution_tier ?? 3), cid = String(a.conversation_id || c.session_id || "").trim();
    const actorDefault = tier === 1 ? "local_agent" : (tier === 2 ? "collaborator_agent" : "human");
    return {
      tier, source: String(a.source || c.attribution_source || "git_author"), actor_type: String(a.actor_type || actorDefault),
      is_local: a.is_local !== undefined ? Boolean(a.is_local) : tier === 1, conversation_id: cid,
      short_id: String(a.short_id || (cid ? cid.slice(0, 8) : "")), handoff_id: String(a.handoff_id || c.handoff_id || ""),
      wave_label: String(a.wave_label || c.wave_label || ""), trailers: a.trailers && typeof a.trailers === "object" ? a.trailers : (c.trailers || {}),
      status: String(a.status || c.status || ""), title: String(a.title || ""), effort: a.effort || null, author,
    };
  }

  function normalizeCommit(rawCommit) {
    const c = rawCommit && typeof rawCommit === "object" ? rawCommit : {};
    const author = normalizeAuthor(c), attribution = normalizeAttribution(c, author), sha = String(c.sha || "");
    const parents = Array.isArray(c.parents) ? c.parents.map(String) : [];
    return Object.assign({}, c, {
      sha, short_sha: String(c.short_sha || sha.slice(0, 8)), parents, is_merge: Boolean(c.is_merge ?? parents.length > 1),
      lane: Number(c.lane ?? 0), branch: String(c.branch || c.branch_hint || ""), branch_hint: String(c.branch_hint || c.branch || ""),
      refs: Array.isArray(c.refs) ? c.refs.slice() : [], subject: String(c.subject || String(c.message || "").split("\n")[0] || ""),
      authored_at: String(c.authored_at || c.timestamp || ""), author, attribution, attribution_tier: attribution.tier,
      added: Number(c.added ?? c.authored_added ?? 0), deleted: Number(c.deleted ?? c.authored_deleted ?? 0),
      files_changed: Number(c.files_changed ?? 0), is_working_tip: false,
    });
  }

  function normalizeUncommittedNode(rawNode, fromCommit) {
    const n = rawNode && typeof rawNode === "object" ? rawNode : {};
    const author = normalizeAuthor(n), attribution = normalizeAttribution(n, author), wtId = String(n.worktree_id || "");
    const nodeId = String(n.node_id || (wtId ? `wt_tip:${wtId}` : n.sha || "wt_tip"));
    const headSha = fromCommit ? String((Array.isArray(n.parents) && n.parents[0]) || n.head_sha || "") : String(n.head_sha || "");
    const dirtyTotal = Number(n.dirty_files_total ?? n.files_changed ?? n.uncommitted?.dirty_files_total ?? 0);
    const numstat = n.numstat && typeof n.numstat === "object" ? n.numstat : { added: Number(n.added ?? n.authored_added ?? 0), deleted: Number(n.deleted ?? n.authored_deleted ?? 0) };
    return {
      node_id: nodeId, legacy_sha: fromCommit ? String(n.sha || "") : "", worktree_id: wtId,
      label: String(n.label || n.branch || wtId || "working"), branch: String(n.branch || ""), head_sha: headSha,
      lane: Number(n.lane ?? 0), dirty_files_total: dirtyTotal, uncommitted: n.uncommitted || { dirty_files_total: dirtyTotal },
      numstat, is_dirty: n.is_dirty !== undefined ? Boolean(n.is_dirty) : dirtyTotal > 0,
      subject: String(n.subject || String(n.message || "").split("\n")[0] || "Uncommitted changes"),
      authored_at: String(n.authored_at || n.timestamp || ""), author, attribution, is_working_tip: true,
    };
  }

  function normalizeTopologyGraph(topoRes, worktrees) {
    const commits = [], tipNodes = [], legacyTipMap = new Map();
    (Array.isArray(topoRes?.commits) ? topoRes.commits : []).forEach((c) => {
      if (c && c.is_working_tip) {
        const node = normalizeUncommittedNode(c, true); tipNodes.push(node);
        if (node.legacy_sha) legacyTipMap.set(node.legacy_sha, node.node_id);
      } else if (c) commits.push(normalizeCommit(c));
    });
    const seenTipKeys = new Set(tipNodes.map((n) => n.node_id || n.worktree_id));
    (Array.isArray(topoRes?.uncommitted_nodes) ? topoRes.uncommitted_nodes : []).forEach((n) => {
      const norm = normalizeUncommittedNode(n, false), key = norm.node_id || norm.worktree_id;
      if (!seenTipKeys.has(key)) { seenTipKeys.add(key); tipNodes.push(norm); }
    });
    tipNodes.forEach((n) => { if (!n.head_sha && n.worktree_id) { const wt = worktrees.find((w) => w.worktree_id === n.worktree_id); if (wt?.head_sha) n.head_sha = wt.head_sha; } });
    const edgeSet = new Set(), edges = [];
    const pushEdge = (from, to, kind, lane) => {
      if (!from || !to) return;
      const key = `${from}=>${to}:${kind}`;
      if (!edgeSet.has(key)) { edgeSet.add(key); edges.push({ from, to, kind, lane: Number(lane ?? 0), is_continuity: false }); }
    };
    (Array.isArray(topoRes?.edges) ? topoRes.edges : []).forEach((e) => pushEdge(legacyTipMap.get(e.from) || String(e.from || ""), legacyTipMap.get(e.to) || String(e.to || ""), String(e.kind || "parent"), e.lane));
    tipNodes.forEach((n) => pushEdge(n.node_id, n.head_sha, "uncommitted", n.lane));
    commits.forEach((c) => (c.parents || []).forEach((p, idx) => pushEdge(c.sha, p, idx > 0 ? "merge_parent" : "parent", c.lane)));
    return { commits, uncommitted_nodes: tipNodes, edges };
  }

  function mergeBranchesAndEffort(topoBranches, branchRollups, worktrees) {
    const byRef = new Map(), byName = new Map();
    (Array.isArray(branchRollups) ? branchRollups : []).forEach((b) => { if (b?.ref) byRef.set(b.ref, b); if (b?.name) byName.set(b.name, b); });
    const src = Array.isArray(topoBranches) && topoBranches.length ? topoBranches : (branchRollups || []);
    const merged = src.map((raw) => {
      const r = byRef.get(raw.ref) || byName.get(raw.name) || {}, b = Object.assign({}, raw, r);
      const isRemote = b.kind === "remote" || Boolean(b.is_remote), name = String(b.name || "");
      const ref = String(b.ref || (isRemote ? `refs/remotes/${b.remote_ref || name}` : `refs/heads/${name}`)), sha = String(b.sha || b.head_sha || "");
      const wt = !isRemote ? worktrees.find((w) => (b.worktree_id && w.worktree_id === b.worktree_id) || (name && w.branch === name)) : null;
      return Object.assign({}, b, {
        ref, name, kind: isRemote ? "remote" : "local", sha, short_sha: String(b.short_sha || sha.slice(0, 8)), lane: Number(b.lane ?? 0),
        is_head: Boolean(b.is_head ?? b.is_active), is_default: Boolean(b.is_default), is_base: Boolean(b.is_base), is_release: Boolean(b.is_release),
        worktree_id: String(b.worktree_id || wt?.worktree_id || ""), ahead_vs_base: Number(b.ahead_vs_base ?? b.ahead ?? 0),
        behind_vs_base: Number(b.behind_vs_base ?? b.behind ?? 0), ahead_vs_upstream: Number(b.ahead_vs_upstream ?? 0), behind_vs_upstream: Number(b.behind_vs_upstream ?? 0),
        commit_count: Number(b.commit_count ?? 0), tier_counts: b.tier_counts || { tier_1: 0, tier_2: 0, tier_3: 0 },
        unattributed_commits: Number(b.unattributed_commits ?? 0), sessions: Array.isArray(b.sessions) ? b.sessions : [],
        collaborators: Array.isArray(b.collaborators) ? b.collaborators : [], effort: b.effort || null,
      });
    });
    (Array.isArray(branchRollups) ? branchRollups : []).forEach((rb) => { if (!merged.some((m) => (rb.ref && m.ref === rb.ref) || m.name === rb.name)) merged.push(rb); });
    return merged;
  }

  function buildUniqueCollaborators(topoRes, branchesRes, commits) {
    const map = new Map();
    const ingest = (list) => (Array.isArray(list) ? list : []).forEach((c) => {
      if (!c || !c.name) return;
      const name = String(c.name).trim(), initials = String(c.initials || authorInitials(name)).toUpperCase(), handle_hash = String(c.handle_hash || normSlug(name));
      const key = handle_hash || name.toLowerCase();
      if (!map.has(key)) map.set(key, { name, initials, handle_hash, commits: Number(c.commits || 0), added: Number(c.added || 0), deleted: Number(c.deleted || 0), sessions_count: Number(c.sessions_count || 0) });
    });
    ingest(branchesRes?.collaborators); ingest(topoRes?.collaborators);
    commits.forEach((c) => {
      const au = c.author || {}, key = au.handle_hash || String(au.name || "").toLowerCase();
      if (key && !map.has(key)) map.set(key, { name: au.name, initials: au.initials, handle_hash: au.handle_hash, commits: 1, added: c.added || 0, deleted: c.deleted || 0, sessions_count: c.attribution?.conversation_id ? 1 : 0 });
    });
    return Array.from(map.values());
  }

  function buildUniqueSessions(branches, commits, uncommittedNodes) {
    const map = new Map();
    branches.forEach((b) => (b.sessions || []).forEach((s) => {
      const cid = String(s?.conversation_id || "").trim();
      if (cid && !map.has(cid)) map.set(cid, Object.assign({}, s, { conversation_id: cid, short_id: String(s.short_id || cid.slice(0, 8)), branch: String(s.branch || b.name || ""), worktree_id: String(s.worktree_id || b.worktree_id || "") }));
    }));
    [...uncommittedNodes, ...commits].forEach((item) => {
      const a = item?.attribution || {}, cid = String(a.conversation_id || "").trim();
      if (!cid || map.has(cid)) return;
      map.set(cid, {
        conversation_id: cid, short_id: cid.slice(0, 8), steps: Number(item.steps || a.effort?.steps || 0),
        context_budget: item.context_budget || a.effort?.context_budget || null, status: String(a.status || item.status || "COMPLETED"),
        handoff_id: String(a.handoff_id || ""), wave_label: String(a.wave_label || ""), title: String(a.title || item.subject || cid.slice(0, 8)),
        branch: String(item.branch || ""), worktree_id: String(item.worktree_id || ""), actor_type: String(a.actor_type || "local_agent"),
      });
    });
    return Array.from(map.values());
  }

  function normalizeStatusPayload(rawStatus, repoId, worktreeId) {
    const s = rawStatus && typeof rawStatus === "object" ? rawStatus : {};
    const staged = Array.isArray(s.staged) ? s.staged : [], modified = Array.isArray(s.modified) ? s.modified : [];
    const untracked = Array.isArray(s.untracked) ? s.untracked : [], conflicted = Array.isArray(s.conflicted) ? s.conflicted : [];
    const files = Array.isArray(s.files) ? s.files : [...staged, ...modified, ...untracked, ...conflicted];
    const counts = Object.assign({
      staged: staged.length, modified: modified.length, untracked: untracked.length, conflicted: conflicted.length,
      total: files.length, sensitive_redacted: files.filter((f) => f?.is_sensitive).length, binary_files: files.filter((f) => f?.is_binary).length,
    }, s.counts || {});
    return {
      ok: s.ok !== false, accessible: s.accessible !== false, repo_id: String(s.repo_id || repoId || ""),
      worktree_id: String(s.worktree_id || worktreeId || ""), display_path: String(s.display_path || ""),
      staged, modified, untracked, conflicted, files, counts, truncated: Boolean(s.truncated),
    };
  }

  function normalizeLanes(topoRes, branches) {
    if (Array.isArray(topoRes?.lanes) && topoRes.lanes.length) {
      return topoRes.lanes.map((ln) => ({ id: Number(ln.id ?? 0), name: String(ln.name || ""), label: String(ln.label || ln.name || ""), role: String(ln.role || "branch") }));
    }
    const byLane = new Map();
    branches.forEach((b) => {
      if (!byLane.has(b.lane)) {
        const role = b.is_release ? "release" : (b.is_base ? "base" : (b.worktree_id ? "worktree" : (b.kind === "remote" ? "remote" : "branch")));
        byLane.set(b.lane, { id: b.lane, name: b.name, label: b.tag ? `${b.name} (${b.tag})` : b.name, role });
      }
    });
    return Array.from(byLane.values()).sort((a, b) => a.id - b.id);
  }

  function normalizeCockpitPayload(topoRes, branchesRes, statusRes, opts) {
    const repo = normalizeRepo(topoRes?.repo || branchesRes?.repo || statusRes?.repo || { repo_id: opts.repo || opts.projectId || "" });
    const worktrees = Array.isArray(topoRes?.worktrees) && topoRes.worktrees.length ? topoRes.worktrees.map(normalizeWorktree) : (Array.isArray(branchesRes?.worktrees) && branchesRes.worktrees.length ? branchesRes.worktrees.map(normalizeWorktree) : repo.worktrees);
    const graph = normalizeTopologyGraph(topoRes, worktrees), branches = mergeBranchesAndEffort(topoRes?.branches, branchesRes?.branches, worktrees);
    const tierCounts = branchesRes?.tier_counts || topoRes?.attribution_summary || { tier_1: graph.commits.filter((c) => c.attribution?.tier === 1).length, tier_2: graph.commits.filter((c) => c.attribution?.tier === 2).length, tier_3: graph.commits.filter((c) => c.attribution?.tier === 3).length };
    return {
      ok: true, demo: Boolean(topoRes?.demo ?? opts.demo), repo_id: repo.repo_id, repo, unborn: Boolean(topoRes?.unborn),
      default_branch: String(topoRes?.default_branch || repo.default_branch || "main"), base_branch: String(topoRes?.base_branch || branchesRes?.base_branch || repo.default_branch || "main"),
      head_branch: String(topoRes?.head_branch || branchesRes?.active_branch || repo.summary.active_branch || ""), head_sha: String(topoRes?.head_sha || repo.summary.head_sha || ""),
      rollover_seam_steps: Number(branchesRes?.rollover_seam_steps || ROLLOVER_SEAM_STEPS), worktrees, lanes: normalizeLanes(topoRes, branches), branches,
      commits: graph.commits, uncommitted_nodes: graph.uncommitted_nodes, edges: graph.edges,
      collaborators: buildUniqueCollaborators(topoRes, branchesRes, graph.commits), sessions: buildUniqueSessions(branches, graph.commits, graph.uncommitted_nodes),
      attribution_summary: Object.assign({ total_commits: graph.commits.length }, tierCounts), status: normalizeStatusPayload(statusRes, repo.repo_id, opts.worktree),
    };
  }
  async function fetchRepos(projectId, opts) {
    const pid = String(projectId || "").trim(), demoMode = isDemo(), key = `repos:${demoMode ? "demo" : "live"}:${pid || "all"}`;
    const cached = getCached(key, opts?.force || opts?.refresh); if (cached) return cached;
    const raw = demoMode ? ((V9.DemoAdapter?.getDemoGitRepos || V9.DemoGit?.getDemoGitRepos)?.(pid) || { ok: true, demo: true, repos: [] }) : await liveFetchJson(`/web/api/git/repos${buildQuery({ project_id: pid })}`);
    return setCached(key, { ok: raw?.ok !== false, demo: Boolean(raw?.demo ?? demoMode), project_id: pid || "all", repos: Array.isArray(raw?.repos) ? raw.repos.map(normalizeRepo) : [] });
  }
  async function fetchProjectCockpit(arg1, arg2) {
    const opts = typeof arg1 === "string" ? Object.assign({ repo: arg1 }, arg2 || {}) : Object.assign({}, arg1 || {});
    const repo = String(opts.repo || opts.repo_id || "").trim(), projectId = String(opts.projectId || opts.project_id || "").trim();
    const worktree = String(opts.worktree || opts.worktree_id || "").trim(), base = String(opts.base || opts.base_branch || "").trim();
    const includeRemotes = opts.includeRemotes !== undefined ? Boolean(opts.includeRemotes) : (opts.include_remotes !== false);
    const limit = Math.max(1, Math.min(Number(opts.limit || 60), 120)), demoMode = isDemo();
    const key = `cockpit:${demoMode ? "demo" : "live"}:${repo}:${projectId}:${worktree}:${base}:${includeRemotes}:${limit}`;
    const cached = getCached(key, opts.force || opts.refresh); if (cached) return cached;
    let topoRes, branchesRes, statusRes;
    if (demoMode) {
      const target = repo || projectId, adapter = V9.DemoAdapter || V9.DemoGit || {};
      topoRes = adapter.getDemoGitTopology ? adapter.getDemoGitTopology(target, { include_remotes: includeRemotes, limit, base, worktree }) : { ok: true, branches: [], commits: [] };
      branchesRes = adapter.getDemoGitBranches ? adapter.getDemoGitBranches(target, { include_remotes: includeRemotes, limit, base, worktree }) : { ok: true, branches: [] };
      statusRes = adapter.getDemoGitStatus ? adapter.getDemoGitStatus(target, worktree) : { ok: true, files: [] };
    } else {
      const qsTopo = buildQuery({ repo, project_id: projectId, base, worktree, include_remotes: includeRemotes ? "true" : "false", limit }), qsStat = buildQuery({ repo, project_id: projectId, worktree, limit: 500 });
      [topoRes, statusRes] = await Promise.all([liveFetchJson(`/web/api/git/topology${qsTopo}`), liveFetchJson(`/web/api/git/status${qsStat}`)]);
      branchesRes = await liveFetchJson(`/web/api/git/branches${qsTopo}`);
    }
    return setCached(key, normalizeCockpitPayload(topoRes, branchesRes, statusRes, { repo, projectId, worktree, demo: demoMode }));
  }
  async function fetchDiff(params) {
    const o = params && typeof params === "object" ? params : {};
    const repo = String(o.repo || o.repo_id || "").trim(), projectId = String(o.projectId || o.project_id || "").trim(), worktree = String(o.worktree || o.worktree_id || "").trim();
    const commit = String(o.commit || o.sha || "").trim(), scope = String(o.scope || (commit ? "commit" : "unstaged")).trim().toLowerCase(), path = String(o.path || "").trim(), base = String(o.base || "").trim();
    const offsetLines = Math.max(0, Number(o.offset_lines ?? o.offsetLines ?? 0)), maxLines = Math.max(20, Math.min(Number(o.max_lines ?? o.maxLines ?? 300), 800));
    const maxBytes = Math.max(1024, Math.min(Number(o.max_bytes ?? o.maxBytes ?? 32768), 65536)), demoMode = isDemo();
    const key = `diff:${demoMode ? "demo" : "live"}:${repo}:${projectId}:${worktree}:${scope}:${commit}:${base}:${path}:${offsetLines}:${maxLines}:${maxBytes}`;
    const cached = getCached(key, o.force || o.refresh); if (cached) return cached;
    const raw = demoMode ? ((V9.DemoAdapter?.getDemoGitDiff || V9.DemoGit?.getDemoGitDiff)?.(repo || projectId, { worktree, scope, path, commit, base, offset_lines: offsetLines, max_lines: maxLines, max_bytes: maxBytes }) || { ok: false, files: [], diff_text: "" }) : await liveFetchJson(`/web/api/git/diff${buildQuery({ repo, project_id: projectId, worktree, scope, path, commit, base, offset_lines: offsetLines, max_lines: maxLines, max_bytes: maxBytes })}`);
    const files = Array.isArray(raw?.files) ? raw.files.map((f) => Object.assign({ path: String(f?.path || ""), status: String(f?.status || "modified"), added: Number(f?.added || 0), deleted: Number(f?.deleted || 0), is_sensitive: Boolean(f?.is_sensitive), is_binary: Boolean(f?.is_binary), redacted: Boolean(f?.redacted), diffable: f?.diffable !== false && !f?.is_binary && !f?.is_sensitive }, f)) : [];
    return setCached(key, {
      ok: raw?.ok !== false, demo: Boolean(raw?.demo ?? demoMode), accessible: raw?.accessible !== false, repo_id: String(raw?.repo_id || repo || projectId || ""),
      scope: String(raw?.scope || scope), path: String(raw?.path || path), commit: String(raw?.commit || commit), base: String(raw?.base || base),
      worktree_id: String(raw?.worktree_id || worktree), display_path: String(raw?.display_path || ""), files, offset_lines: Number(raw?.offset_lines ?? offsetLines),
      max_lines: Number(raw?.max_lines ?? maxLines), max_bytes: Number(raw?.max_bytes ?? maxBytes), diff_text: String(raw?.diff_text || ""),
      total_lines: Number(raw?.total_lines ?? 0), returned_lines: Number(raw?.returned_lines ?? 0), byte_length: Number(raw?.byte_length ?? 0),
      truncated: Boolean(raw?.truncated), next_offset_lines: raw?.next_offset_lines ?? null, redacted: Boolean(raw?.redacted),
      redaction_reason: String(raw?.redaction_reason || ""), secrets_scrubbed: Number(raw?.secrets_scrubbed ?? 0),
      is_binary: Boolean(raw?.is_binary || files.some((f) => f.is_binary)), is_sensitive: Boolean(raw?.is_sensitive || files.some((f) => f.is_sensitive)),
      diffable: raw?.diffable !== false, error: raw?.error ? String(raw.error) : "",
    });
  }

  function findBranchForCommit(model, commitOrSha) {
    const branches = Array.isArray(model?.branches) ? model.branches : [], commits = Array.isArray(model?.commits) ? model.commits : [];
    if (!branches.length) return null;
    const c = typeof commitOrSha === "string" ? commits.find((x) => x.sha === commitOrSha || x.short_sha === commitOrSha || (commitOrSha.length >= 7 && x.sha.startsWith(commitOrSha))) : commitOrSha;
    if (!c) return null;
    const byName = new Map(branches.map((b) => [b.name, b]));
    for (const cand of [c.branch, c.branch_hint, ...(c.refs || []).map(cleanRefName)]) if (cand && byName.has(cand)) return byName.get(cand);
    const shaMatch = branches.find((b) => c.sha && (b.sha === c.sha || b.head_sha === c.sha));
    if (shaMatch) return shaMatch;
    const laneMatches = branches.filter((b) => Number(b.lane) === Number(c.lane));
    if (laneMatches.length) return laneMatches.find((b) => b.kind !== "remote") || laneMatches[0];
    return byName.get(model.head_branch) || byName.get(model.base_branch) || byName.get(model.default_branch) || branches[0] || null;
  }

  function resolveNodeSelection(model, nodeOrId) {
    if (!model || !nodeOrId) return null;
    const rawId = typeof nodeOrId === "string" ? nodeOrId : (nodeOrId.node_id || nodeOrId.sha || nodeOrId.worktree_id || "");
    const worktrees = Array.isArray(model.worktrees) ? model.worktrees : [], branches = Array.isArray(model.branches) ? model.branches : [];
    const commits = Array.isArray(model.commits) ? model.commits : [], nodes = Array.isArray(model.uncommitted_nodes) ? model.uncommitted_nodes : [];
    const tip = nodes.find((n) => n === nodeOrId || n.node_id === rawId || n.worktree_id === rawId || (n.legacy_sha && n.legacy_sha === rawId));
    if (tip) {
      const wt = worktrees.find((w) => w.worktree_id === tip.worktree_id) || null;
      const br = branches.find((b) => (tip.branch && b.name === tip.branch) || (tip.worktree_id && b.worktree_id === tip.worktree_id)) || null;
      return { kind: "uncommitted", id: tip.node_id, node: tip, commit: null, worktree: wt, branch: br, branch_name: br?.name || tip.branch || "", diffParams: { repo: model.repo_id, worktree: tip.worktree_id, scope: "unstaged" } };
    }
    const commit = commits.find((c) => c === nodeOrId || c.sha === rawId || c.short_sha === rawId || (rawId.length >= 7 && c.sha.startsWith(rawId)));
    if (!commit) return null;
    const br = findBranchForCommit(model, commit);
    const wt = worktrees.find((w) => (commit.worktree_id && w.worktree_id === commit.worktree_id) || (br?.worktree_id && w.worktree_id === br.worktree_id)) || null;
    return { kind: "commit", id: commit.sha, node: commit, commit, worktree: wt, branch: br, branch_name: br?.name || commit.branch || commit.branch_hint || "", diffParams: { repo: model.repo_id, worktree: wt?.worktree_id || "", scope: "commit", commit: commit.sha } };
  }

  function buildContinuityEdges(model, visibleCommits, visibleTips) {
    const visibleIds = new Set([...visibleCommits.map((c) => c.sha), ...visibleTips.map((n) => n.node_id)]);
    const commitById = new Map((model.commits || []).map((c) => [c.sha, c])), outEdges = [], seen = new Set();
    let hasContinuity = false;
    const addEdge = (from, to, kind, lane, isCont, skipped) => {
      if (!from || !to) return;
      const k = `${from}=>${to}:${kind}`;
      if (!seen.has(k)) { seen.add(k); if (isCont) hasContinuity = true; outEdges.push({ from, to, kind, lane: Number(lane ?? 0), is_continuity: Boolean(isCont), skipped_count: Number(skipped || 0) }); }
    };
    const traceParents = (startId, directParents, lane, baseKind) => {
      let hidden = false;
      directParents.forEach((p, idx) => {
        const kind = baseKind || (idx > 0 ? "merge_parent" : "parent");
        if (visibleIds.has(p)) { addEdge(startId, p, kind, lane, false, 0); return; }
        hidden = true;
        const queue = [{ sha: p, dist: 1 }], visited = new Set([startId, p]);
        while (queue.length) {
          const cur = queue.shift(), pCommit = commitById.get(cur.sha);
          if (!pCommit) continue;
          (pCommit.parents || []).forEach((gp) => {
            if (visibleIds.has(gp)) addEdge(startId, gp, "continuity", lane, true, cur.dist);
            else if (!visited.has(gp)) { visited.add(gp); queue.push({ sha: gp, dist: cur.dist + 1 }); }
          });
        }
      });
      return hidden;
    };
    const uncommitted_nodes = visibleTips.map((n) => { const hidden = n.head_sha ? traceParents(n.node_id, [n.head_sha], n.lane, "uncommitted") : false; if (hidden) hasContinuity = true; return Object.assign({}, n, { has_hidden_parent: hidden }); });
    const commits = visibleCommits.map((c) => { const hidden = traceParents(c.sha, c.parents || [], c.lane, ""); if (hidden) hasContinuity = true; return Object.assign({}, c, { has_hidden_parent: hidden }); });
    return { commits, uncommitted_nodes, edges: outEdges, hasContinuity };
  }

  function filterGraphModel(model, filters) {
    if (!model || typeof model !== "object") return { branches: [], lanes: [], commits: [], uncommitted_nodes: [], edges: [], matched_node_ids: [], ancestor_continuity: false, filters: { branchRef: "all", ownerMode: "all" } };
    const f = filters && typeof filters === "object" ? filters : {};
    const branchRef = String(f.branchRef || f.branch || "all").trim() || "all", ownerMode = String(f.ownerMode || f.owner || "all").trim() || "all";
    const branches = Array.isArray(model.branches) ? model.branches : [], worktrees = Array.isArray(model.worktrees) ? model.worktrees : [];
    let targetBranches = branches, wtFilterId = "";
    if (branchRef.startsWith("wt:")) { wtFilterId = branchRef.slice(3); const wt = worktrees.find((w) => w.worktree_id === wtFilterId); targetBranches = branches.filter((b) => b.worktree_id === wtFilterId || (wt?.branch && b.name === wt.branch)); }
    else if (branchRef !== "all") targetBranches = branches.filter((b) => b.ref === branchRef || b.name === branchRef);
    const targetNames = new Set(targetBranches.map((b) => b.name));
    const activeSids = new Set((model.sessions || []).filter((s) => s && s.status !== "RETIRED" && s.status !== "COMPLETED").map((s) => s.conversation_id));
    const matchesOwner = (item) => {
      if (ownerMode === "all") return true;
      const attr = item?.attribution || {}, cid = String(attr.conversation_id || "");
      if (ownerMode === "active") { const st = String(attr.status || item?.status || "").toUpperCase(); return Boolean((cid && activeSids.has(cid)) || attr.source === "active_worktree" || (item?.is_working_tip && item?.is_dirty) || st === "RUNNING" || st === "IN_WORK" || st === "STAGED"); }
      if (ownerMode.startsWith("session:")) { const q = ownerMode.slice(8).trim(); return Boolean(cid && q && (cid === q || (q.length >= 8 && cid.startsWith(q)))); }
      if (ownerMode.startsWith("author:")) { const q = ownerMode.slice(7).trim().toLowerCase(), au = item?.author || {}; return [au.initials, au.name, au.handle_hash].some((v) => String(v || "").trim().toLowerCase() === q); }
      return true;
    };
    const matchBrC = (c) => branchRef === "all" || (wtFilterId && c.worktree_id === wtFilterId) || Boolean((c.branch && targetNames.has(c.branch)) || ((br) => br && targetNames.has(br.name))(findBranchForCommit(model, c)));
    const matchBrTip = (n) => branchRef === "all" || (wtFilterId ? n.worktree_id === wtFilterId : Boolean(n.branch && targetNames.has(n.branch)));
    const cont = buildContinuityEdges(model, (model.commits || []).filter((c) => matchBrC(c) && matchesOwner(c)), (model.uncommitted_nodes || []).filter((n) => matchBrTip(n) && matchesOwner(n)));
    const usedBranches = new Set();
    cont.commits.forEach((c) => { const br = findBranchForCommit(model, c); if (br) usedBranches.add(br.name); else if (c.branch) usedBranches.add(c.branch); });
    cont.uncommitted_nodes.forEach((n) => { if (n.branch) usedBranches.add(n.branch); });
    const visBranches = branchRef === "all" && ownerMode === "all" ? branches : (branchRef !== "all" ? targetBranches : branches.filter((b) => usedBranches.has(b.name)));
    const visLanes = new Set(visBranches.map((b) => Number(b.lane)));
    return {
      branches: visBranches, lanes: (model.lanes || []).filter((ln) => visLanes.has(Number(ln.id))), commits: cont.commits,
      uncommitted_nodes: cont.uncommitted_nodes, edges: cont.edges, matched_node_ids: [...cont.uncommitted_nodes.map((n) => n.node_id), ...cont.commits.map((c) => c.sha)],
      ancestor_continuity: cont.hasContinuity, filters: { branchRef, ownerMode },
    };
  }

  V9.GitData = { isDemo, fetchRepos, fetchProjectCockpit, fetchDiff, filterGraphModel, resolveNodeSelection, findBranchForCommit, clearCache };
})(typeof globalThis !== "undefined" ? globalThis : (typeof window !== "undefined" ? window : {}));
