/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 — Offline & Static Showcase Git Wave Topology + Diff Fixtures */
(() => {
  const V9 = window.AgyV9;
  const ROLLOVER_SEAM = 700;
  const cloneJson = (v) => (v == null ? v : JSON.parse(JSON.stringify(v)));
  const normSlug = (v) => String(v || "").trim().toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "");
  const getSnap = () => (typeof window !== "undefined" ? (window.AgyDemoSnapshot || window.DEMO_SNAPSHOT || null) : null);

  function mkBudget(used) {
    const steps = Number(used || 0);
    return {
      steps,
      rollover_seam_steps: ROLLOVER_SEAM,
      budget_pct: Math.round((steps / ROLLOVER_SEAM) * 1000) / 10,
      at_risk: steps >= 560,
      health: steps >= 700 ? "rollover_due" : (steps >= 560 ? "warning" : "healthy"),
    };
  }

  function mkTier1(source, sid, hid, steps, tools, tokens, cache, model, modelLabel, split, status, add, del, wave) {
    return {
      attribution_tier: 1, attribution_source: source, session_id: sid, handoff_id: hid, wave_label: wave || "",
      steps, context_budget: mkBudget(steps), tool_calls: tools, tokens, cache_hit_pct: cache,
      dominant_model: model, dominant_model_label: modelLabel || model,
      quota_pool_split: { google_pct: split[0], partner_pct: split[1], api_pct: split[2] },
      status, authored_added: add, authored_deleted: del, added: add, deleted: del,
      attribution: { tier: 1, source, actor_type: "local_agent", conversation_id: sid, handoff_id: hid, wave_label: wave || "" },
    };
  }

  function mkCommit(base, extra) {
    const msg = String(base.message || "");
    const add = Number(base.authored_added || 0), del = Number(base.authored_deleted || 0);
    const tier = Number((extra && extra.attribution_tier) || base.attribution_tier || 3);
    const src = (extra && extra.attribution_source) || base.attribution_source || "git_author";
    return Object.assign({
      short_sha: base.is_working_tip ? "working" : String(base.sha || "").slice(0, 7),
      subject: msg.split("\n")[0], authored_at: base.timestamp || "", parents: [],
      is_working_tip: false, trailers: {}, files_changed: 2, added: add, deleted: del,
      attribution: { tier, source: src, actor_type: tier === 2 ? "collaborator_agent" : (tier === 1 ? "local_agent" : "human"), conversation_id: base.session_id || "", handoff_id: base.handoff_id || "", wave_label: base.wave_label || "", trailers: base.trailers || {} },
    }, base, extra || {});
  }

  function buildAgyNexusRepo() {
    const wtMain = {
      worktree_id: "wt_develop", path: "/home/dev/agentic_workspace/projects/agy-nexus-mcp", branch: "develop", is_main: true,
      dirty_count: 5, session_id: "10000000-0000-4000-8000-000000000060", handoff_id: "agy-nexus-mcp-60", owner_name: "Maya Lin", owner_initials: "ML",
    };
    const wtLanes = {
      worktree_id: "wt_feat_lanes", path: "/home/dev/.gemini/antigravity/worktrees/agy-nexus-mcp/feat-git-lanes", branch: "feat/git-lanes", is_main: false,
      dirty_count: 3, session_id: "10000000-0000-4000-8000-000000000061", session_label: "Session ID", handoff_id: "agy-nexus-mcp-61", owner_name: "Maya Lin", owner_initials: "ML",
    };
    const branches = [
      { name: "main", lane: 0, tag: "v5.3.2", is_release: true, ahead: 0, behind: 0, head_sha: "a10c532e", is_active: false, is_worktree: false, owner_initials: "ML" },
      { name: "develop", lane: 1, is_base: true, is_active: true, ahead: 3, behind: 0, head_sha: "d40f91e2", is_worktree: true, worktree_id: "wt_develop", has_working_tip: true, owner_initials: "ML" },
      { name: "feat/git-lanes", lane: 2, ahead: 2, behind: 0, head_sha: "f20b84c1", is_active: false, is_worktree: true, worktree_id: "wt_feat_lanes", worktree_path: wtLanes.path, session_id: wtLanes.session_id, session_label: "Session ID", handoff_id: "agy-nexus-mcp-61", owner_name: "Maya Lin", owner_initials: "ML" },
      { name: "feat/collab-diff-pins", lane: 3, remote_ref: "origin/feat/collab-diff-pins", is_remote: true, ahead: 2, behind: 1, head_sha: "c30e71a8", is_active: false, is_worktree: false, owner_name: "Devon Park", owner_initials: "DP", session_id: "10000000-0000-4000-8000-000000000204", handoff_id: "agy-nexus-mcp-59" },
    ];
    return {
      repo_id: "agy-nexus-mcp", project_id: "agy-nexus-mcp", name: "agy-nexus-mcp", repo_slug: "agy-nexus-mcp",
      repo_url: "https://github.com/FrankXLT/agy-nexus-mcp", default_branch: "develop", release_branch: "main", release_tag: "v5.3.2",
      active_branch: "develop", available: true, ahead: 3, behind: 0, dirty_count: 5, staged_count: 1, modified_count: 2,
      untracked_count: 1, conflicted_count: 1, branch_count: 4, worktree_count: 2, active_sessions_count: 2,
      head_sha: "d40f91e2", short_sha: "d40f91e2", latest_commit_sha: "d40f91e2", head_at: "2026-12-12T12:10:00Z",
      detached: false, worktree_accessible: true, parity_mode: "primary", worktrees: [wtMain, wtLanes], branch_chips: branches,
    };
  }

  function buildAgyNexusCommits() {
    const ml = { author_name: "Maya Lin", author_initials: "ML", author_email: "maya.lin@example.com" };
    const dp = { author_name: "Devon Park", author_initials: "DP", author_email: "devon.park@example.com" };
    return [
      mkCommit(Object.assign({ sha: "a10c532e", lane: 0, branch: "main", tag: "v5.3.2", message: "release: tag v5.3.2 showcase baseline", timestamp: "2026-12-10T18:10:00Z", attribution_tier: 3, attribution_source: "git_author", authored_added: 38, authored_deleted: 11 }, ml)),
      mkCommit(Object.assign({ sha: "d40a11b4", parents: ["a10c532e"], lane: 1, branch: "develop", message: "feat(quota): calibrate pool rollover telemetry", timestamp: "2026-12-11T09:15:00Z" }, ml),
        mkTier1("retired_sha", "10000000-0000-4000-8000-000000000055", "agy-nexus-mcp-55", 682, 94, 418200, 84, "gemini_3_1_pro", "Gemini 3.1 Pro", [72, 20, 8], "RETIRED", 184, 42, "Wave 1")),
      mkCommit(Object.assign({ sha: "d40d44c9", parents: ["d40a11b4"], lane: 1, branch: "develop", message: "feat(adapter): isolate showcase git fixtures", timestamp: "2026-12-11T15:40:00Z" }, ml),
        mkTier1("handoff_bounds", "10000000-0000-4000-8000-000000000058", "agy-nexus-mcp-58", 415, 61, 265400, 88, "claude_4_6_sonnet", "Claude 4.6 Sonnet", [24, 68, 8], "COMPLETED", 142, 29, "Wave 1")),
      mkCommit(Object.assign({ sha: "d40f91e2", parents: ["d40d44c9"], lane: 1, branch: "develop", message: "chore(demo): refresh v5.3.2 snapshot manifest", timestamp: "2026-12-12T08:05:00Z", attribution_tier: 3, attribution_source: "git_author", authored_added: 24, authored_deleted: 8 }, ml)),
      mkCommit(Object.assign({ sha: "wt_develop_tip", short_sha: "working", parents: ["d40f91e2"], lane: 1, branch: "develop", is_working_tip: true, worktree_id: "wt_develop", message: "wip(develop): uncommitted lease scrubber & env guard", timestamp: "2026-12-12T12:10:00Z", files_changed: 5 }, ml),
        mkTier1("active_worktree", "10000000-0000-4000-8000-000000000060", "agy-nexus-mcp-60", 196, 28, 118500, 91, "gemini_3_1_flash", "Gemini 3.1 Flash", [82, 12, 6], "RUNNING", 64, 12, "Wave 1A")),
      mkCommit(Object.assign({ sha: "f20a31b7", parents: ["d40f91e2"], lane: 2, branch: "feat/git-lanes", worktree_id: "wt_feat_lanes", message: "feat(git): render wave lane topology rails", timestamp: "2026-12-12T09:50:00Z", files_changed: 4 }, ml),
        mkTier1("handoff_bounds", "10000000-0000-4000-8000-000000000061", "agy-nexus-mcp-61", 310, 47, 194000, 86, "gemini_3_1_pro", "Gemini 3.1 Pro", [78, 18, 4], "RUNNING", 215, 31, "Wave 1B")),
      mkCommit(Object.assign({ sha: "f20b84c1", parents: ["f20a31b7"], lane: 2, branch: "feat/git-lanes", worktree_id: "wt_feat_lanes", message: "feat(git): bind session step budget pills to nodes", timestamp: "2026-12-12T11:45:00Z", files_changed: 3 }, ml),
        mkTier1("active_worktree", "10000000-0000-4000-8000-000000000061", "agy-nexus-mcp-61", 348, 53, 218900, 89, "gemini_3_1_pro", "Gemini 3.1 Pro", [80, 15, 5], "RUNNING", 128, 19, "Wave 1B")),
      mkCommit(Object.assign({ sha: "c30a19d5", parents: ["d40d44c9"], lane: 3, branch: "feat/collab-diff-pins", remote_ref: "origin/feat/collab-diff-pins", message: "feat(diff): scaffold inline pin anchor model", timestamp: "2026-12-11T20:15:00Z", attribution_tier: 3, attribution_source: "git_author", authored_added: 74, authored_deleted: 9 }, dp)),
      mkCommit(Object.assign({
        sha: "c30e71a8", parents: ["c30a19d5"], lane: 3, branch: "feat/collab-diff-pins", remote_ref: "origin/feat/collab-diff-pins",
        message: "feat(diff): persist collaborator pin comments\n\nAgy-Session: 10000000-0000-4000-8000-000000000204\nAgy-Handoff: agy-nexus-mcp-59",
        timestamp: "2026-12-12T10:30:00Z", attribution_tier: 2, attribution_source: "git_trailers",
        session_id: "10000000-0000-4000-8000-000000000204", handoff_id: "agy-nexus-mcp-59", wave_label: "Wave 1C",
        steps: 212, context_budget: mkBudget(212), tool_calls: 34, tokens: 138000, cache_hit_pct: 85.5,
        dominant_model: "claude_4_6_sonnet", dominant_model_label: "Claude 4.6 Sonnet", quota_pool_split: { google_pct: 18, partner_pct: 74, api_pct: 8 },
        trailers: { "Agy-Session": "10000000-0000-4000-8000-000000000204", "Agy-Handoff": "agy-nexus-mcp-59" },
        status: "COMPLETED", authored_added: 96, authored_deleted: 14, files_changed: 3,
      }, dp)),
    ];
  }

  function buildAgyNexusStatusByWorktree() {
    const mainFiles = [
      { path: "web/v9/v9_demo_git.js", status: "staged", section: "staged", added: 32, deleted: 4, diffable: true, is_sensitive: false, is_binary: false, handoff_id: "agy-nexus-mcp-60" },
      { path: "src/git_lease_scrubber.py", status: "modified", section: "modified", added: 24, deleted: 6, diffable: true, is_sensitive: false, is_binary: false, secrets_scrubbed: 2 },
      { path: "docs/assets/code-health-watchlist.png", status: "modified", section: "modified", added: 0, deleted: 0, diffable: false, is_sensitive: false, is_binary: true },
      { path: ".env.local", status: "untracked", section: "untracked", added: 0, deleted: 0, diffable: false, is_sensitive: true, is_binary: false, redacted: true, redaction_reason: "sensitive_filename" },
      { path: "web/v9/v9_git_panel.js", status: "conflicted", section: "conflicted", added: 8, deleted: 2, diffable: true, is_sensitive: false, is_binary: false },
    ];
    const lanesFiles = [
      { path: "web/v9/v9_git_wave.js", status: "staged", section: "staged", added: 88, deleted: 12, diffable: true, is_sensitive: false, is_binary: false, handoff_id: "agy-nexus-mcp-61" },
      { path: "web/v9/v9_git_wave.css", status: "modified", section: "modified", added: 40, deleted: 7, diffable: true, is_sensitive: false, is_binary: false, handoff_id: "agy-nexus-mcp-61" },
      { path: "docs/assets/git-wave-preview.png", status: "untracked", section: "untracked", added: 0, deleted: 0, diffable: false, is_sensitive: false, is_binary: true },
    ];
    return { wt_develop: mainFiles, wt_feat_lanes: lanesFiles };
  }

  function buildAgyNexusDiffs() {
    const scrubDiff = [
      "diff --git a/src/git_lease_scrubber.py b/src/git_lease_scrubber.py",
      "index 4c18a11..9b22d04 100644", "--- a/src/git_lease_scrubber.py", "+++ b/src/git_lease_scrubber.py",
      "@@ -14,6 +14,8 @@ def sanitize_git_header(headers: dict) -> dict:", "     cleaned = dict(headers)",
      "-    cleaned[\"X-Lease-Token\"] = \"demo_raw_token\"",
      "+    cleaned[\"X-Lease-Token\"] = \"[REDACTED_LEASE_TOKEN]\"",
      "+    cleaned[\"Authorization\"] = \"Bearer [REDACTED_SECRET]\"", "     return cleaned",
    ].join("\n");
    const waveDiff = [
      "diff --git a/web/v9/v9_git_wave.js b/web/v9/v9_git_wave.js",
      "index 1120aa4..83f41d2 100644", "--- a/web/v9/v9_git_wave.js", "+++ b/web/v9/v9_git_wave.js",
      "@@ -22,4 +22,7 @@ function renderWaveNode(node) {", "   const tier = Number(node.attribution_tier || 3);",
      "+  const badge = tier === 1 ? \"overwatch\" : (tier === 2 ? \"trailer\" : \"author\");",
      "+  return `<button class=\"git-node tier-${tier}\" data-tier=\"${badge}\">${node.short_sha}</button>`;", " }",
    ].join("\n");
    const scrubFile = { path: "src/git_lease_scrubber.py", status: "modified", added: 2, deleted: 1, is_binary: false, is_sensitive: false, redacted: true, secrets_scrubbed: 2, diff_text: scrubDiff };
    const waveFile = { path: "web/v9/v9_git_wave.js", status: "staged", added: 3, deleted: 0, is_binary: false, is_sensitive: false, redacted: false, secrets_scrubbed: 0, diff_text: waveDiff };
    return {
      default_diff: { diff_text: scrubDiff, secrets_scrubbed: 2, is_binary: false, redacted: true, redaction_reason: "", files: [scrubFile] },
      by_path: {
        "src/git_lease_scrubber.py": { diff_text: scrubDiff, secrets_scrubbed: 2, is_binary: false, redacted: true, redaction_reason: "", files: [scrubFile] },
        "web/v9/v9_git_wave.js": { diff_text: waveDiff, secrets_scrubbed: 0, is_binary: false, redacted: false, redaction_reason: "", files: [waveFile] },
        ".env.local": { diff_text: "", secrets_scrubbed: 0, is_binary: false, redacted: true, is_sensitive: true, diffable: false, redaction_reason: "sensitive_filename", files: [{ path: ".env.local", status: "untracked", added: 0, deleted: 0, is_binary: false, is_sensitive: true, redacted: true, diffable: false, redaction_reason: "sensitive_filename", diff_text: "" }] },
        "docs/assets/code-health-watchlist.png": { diff_text: "", secrets_scrubbed: 0, is_binary: true, redacted: false, redaction_reason: "", diffable: false, files: [{ path: "docs/assets/code-health-watchlist.png", status: "modified", added: 0, deleted: 0, is_binary: true, is_sensitive: false, redacted: false, diffable: false, diff_text: "" }] },
      },
    };
  }

  function buildSecondaryRepoBundle() {
    const ml = { author_name: "Maya Lin", author_initials: "ML", author_email: "maya.lin@example.com" };
    const branches = [
      { name: "main", lane: 0, tag: "v1.4.0", is_base: true, is_active: true, ahead: 0, behind: 0, head_sha: "q140a11b", is_worktree: true, worktree_id: "wt_quiet_main", owner_initials: "ML" },
      { name: "feat/token-contrast", lane: 1, ahead: 1, behind: 0, head_sha: "q141c20e", is_active: false, is_worktree: false, owner_name: "Devon Park", owner_initials: "DP" },
    ];
    const repo = {
      repo_id: "quiet-ui-skills", project_id: "quiet-ui-skills", name: "quiet-ui-skills", repo_slug: "quiet-ui-skills",
      repo_url: "https://github.com/FrankXLT/quiet-ui-skills", default_branch: "main", release_branch: "main", release_tag: "v1.4.0",
      active_branch: "main", available: true, ahead: 1, behind: 0, dirty_count: 1, staged_count: 0, modified_count: 1,
      untracked_count: 0, conflicted_count: 0, branch_count: 2, worktree_count: 1, active_sessions_count: 1,
      head_sha: "q140a11b", short_sha: "q140a11b", latest_commit_sha: "q140a11b", head_at: "2026-12-11T14:20:00Z",
      detached: false, worktree_accessible: true, parity_mode: "primary",
      worktrees: [{ worktree_id: "wt_quiet_main", path: "/home/dev/agentic_workspace/projects/quiet-ui-skills", branch: "main", is_main: true, dirty_count: 1, owner_name: "Maya Lin", owner_initials: "ML" }],
      branch_chips: branches,
    };
    const commits = [
      mkCommit(Object.assign({ sha: "q140a11b", lane: 0, branch: "main", tag: "v1.4.0", message: "release: quiet-ui-skills v1.4.0", timestamp: "2026-12-09T17:00:00Z", attribution_tier: 3, attribution_source: "git_author", authored_added: 18, authored_deleted: 4 }, ml)),
      mkCommit(Object.assign({ sha: "q141c20e", parents: ["q140a11b"], lane: 1, branch: "feat/token-contrast", message: "feat(tokens): refine dark surface contrast", timestamp: "2026-12-11T14:20:00Z" }, ml),
        mkTier1("handoff_bounds", "10000000-0000-4000-8000-000000000301", "quiet-ui-skills-12", 180, 24, 92400, 90, "gemini_3_1_flash", "Gemini 3.1 Flash", [85, 10, 5], "COMPLETED", 46, 11, "Wave 1")),
    ];
    const diff = "diff --git a/tokens/surfaces.css b/tokens/surfaces.css\n--- a/tokens/surfaces.css\n+++ b/tokens/surfaces.css\n@@ -4,3 +4,4 @@ :root {\n   --surface-card: #141821;\n+  --surface-elevated: #1b2130;\n }";
    return {
      repo,
      topology: { lanes: [{ id: 0, name: "main", label: "main (v1.4.0)", role: "release" }, { id: 1, name: "feat/token-contrast", label: "feat/token-contrast", role: "feature" }], branches, commits },
      status_by_worktree: { wt_quiet_main: [{ path: "tokens/surfaces.css", status: "modified", section: "modified", added: 1, deleted: 0, diffable: true, is_sensitive: false, is_binary: false }] },
      diffs: { default_diff: { diff_text: diff, secrets_scrubbed: 0, is_binary: false, redacted: false, redaction_reason: "", files: [{ path: "tokens/surfaces.css", status: "modified", added: 1, deleted: 0, is_binary: false, is_sensitive: false, redacted: false, secrets_scrubbed: 0, diff_text: diff }] }, by_path: {} },
    };
  }

  function collabsFromCommits(commits) {
    const map = {};
    (commits || []).forEach((c) => {
      const name = c.author_name || (c.author && c.author.name) || "Unknown";
      const initials = c.author_initials || (c.author && c.author.initials) || name.slice(0, 2).toUpperCase();
      const ent = map[name] || (map[name] = { name, initials, handle_hash: (c.author && c.author.handle_hash) || normSlug(name), commits: 0, added: 0, deleted: 0, _sids: {} });
      ent.commits += 1; ent.added += Number(c.added || c.authored_added || 0); ent.deleted += Number(c.deleted || c.authored_deleted || 0);
      if (c.session_id) ent._sids[c.session_id] = true;
    });
    return Object.keys(map).map((k) => {
      const e = map[k];
      return { name: e.name, initials: e.initials, handle_hash: e.handle_hash, commits: e.commits, added: e.added, deleted: e.deleted, sessions_count: Object.keys(e._sids).length };
    });
  }

  function buildBranchRollups(repo, branches, commits, baseBranch) {
    const allCommits = Array.isArray(commits) ? commits : [];
    const brOut = (branches || []).map((b) => {
      const bc = allCommits.filter((c) => c.branch === b.name);
      const tiers = { tier_1: 0, tier_2: 0, tier_3: 0 };
      const bySid = {}, hids = {};
      let t3Add = 0, t3Del = 0;
      bc.forEach((c) => {
        const t = Number(c.attribution_tier || (c.attribution && c.attribution.tier) || 3);
        tiers[`tier_${t}`] = (tiers[`tier_${t}`] || 0) + 1;
        if (c.handoff_id) hids[c.handoff_id] = true;
        if (c.session_id) (bySid[c.session_id] || (bySid[c.session_id] = [])).push(c);
        else { t3Add += Number(c.added || c.authored_added || 0); t3Del += Number(c.deleted || c.authored_deleted || 0); }
      });
      const sessions = Object.keys(bySid).map((sid) => {
        const sc = bySid[sid], last = sc[sc.length - 1];
        const addS = sc.reduce((a, x) => a + Number(x.added || x.authored_added || 0), 0);
        const delS = sc.reduce((a, x) => a + Number(x.deleted || x.authored_deleted || 0), 0);
        return {
          conversation_id: sid, short_id: sid.slice(0, 8), steps: Number(last.steps || 0), context_budget: last.context_budget || mkBudget(last.steps || 0),
          tool_calls: Number(last.tool_calls || 0), tokens: Number(last.tokens || 0), cache_hit_pct: Number(last.cache_hit_pct || 0),
          dominant_model: last.dominant_model || "", dominant_model_label: last.dominant_model_label || last.dominant_model || "",
          quota_pool_split: cloneJson(last.quota_pool_split || { google_pct: 0, partner_pct: 0, api_pct: 0 }),
          status: last.status || "COMPLETED", authored_added: addS, authored_deleted: delS,
          handoff_id: last.handoff_id || "", wave_label: last.wave_label || "", title: last.subject || sid.slice(0, 8),
          commits: sc.length, added: addS, deleted: delS,
          tiers: Array.from(new Set(sc.map((x) => Number(x.attribution_tier || 3)))).sort(),
          actor_type: (last.attribution && last.attribution.actor_type) || "local_agent",
        };
      });
      const active = sessions.filter((s) => s.status !== "RETIRED" && s.status !== "COMPLETED");
      const retiredCnt = sessions.filter((s) => s.status === "RETIRED").length;
      const maxSteps = (active.length ? active : sessions).reduce((m, s) => Math.max(m, s.steps), 0);
      const dom = (active.length ? active : sessions)[0] || {};
      const brStatus = ["RUNNING", "IN_WORK", "STAGED", "IDLE"].find((st) => sessions.some((s) => s.status === st)) || (retiredCnt && !active.length ? "RETIRED" : (sessions.length ? "COMPLETED" : "IDLE"));
      const effort = {
        steps: sessions.reduce((a, s) => a + s.steps, 0), context_budget: mkBudget(maxSteps),
        tool_calls: sessions.reduce((a, s) => a + s.tool_calls, 0), tokens: sessions.reduce((a, s) => a + s.tokens, 0),
        cache_hit_pct: sessions.length ? Math.round((sessions.reduce((a, s) => a + s.cache_hit_pct, 0) / sessions.length) * 10) / 10 : 0,
        dominant_model: dom.dominant_model || "", dominant_model_label: dom.dominant_model_label || "",
        quota_pool_split: cloneJson(dom.quota_pool_split || { google_pct: 0, partner_pct: 0, api_pct: 0 }),
        authored_added: sessions.reduce((a, s) => a + s.authored_added, 0) + t3Add,
        authored_deleted: sessions.reduce((a, s) => a + s.authored_deleted, 0) + t3Del,
        session_count: sessions.length, active_session_count: active.length, retired_session_count: retiredCnt,
        handoff_count: Object.keys(hids).length, status: brStatus,
      };
      return Object.assign({}, b, { commit_count: bc.length, tier_counts: tiers, unattributed_commits: tiers.tier_3, sessions, collaborators: collabsFromCommits(bc), effort });
    });
    const allTiers = { tier_1: 0, tier_2: 0, tier_3: 0 };
    allCommits.forEach((c) => { const t = Number(c.attribution_tier || 3); allTiers[`tier_${t}`] = (allTiers[`tier_${t}`] || 0) + 1; });
    return {
      ok: true, demo: true, repo_id: repo ? repo.repo_id : "", repo: cloneJson(repo), base_branch: baseBranch || (repo && repo.default_branch) || "main",
      active_branch: (repo && repo.active_branch) || baseBranch || "main", rollover_seam_steps: ROLLOVER_SEAM,
      branches: brOut, worktrees: cloneJson((repo && repo.worktrees) || []), collaborators: collabsFromCommits(allCommits),
      tier_counts: allTiers, unattributed_commits: allTiers.tier_3,
    };
  }

  function buildDefaultFixtures() {
    const agyRepo = buildAgyNexusRepo(), quietBundle = buildSecondaryRepoBundle();
    const agyCommits = buildAgyNexusCommits();
    const agyTopo = {
      lanes: [{ id: 0, name: "main", label: "main (v5.3.2)", role: "release" }, { id: 1, name: "develop", label: "develop", role: "base" }, { id: 2, name: "feat/git-lanes", label: "feat/git-lanes", role: "worktree" }, { id: 3, name: "feat/collab-diff-pins", label: "origin/feat/collab-diff-pins", role: "remote" }],
      branches: agyRepo.branch_chips, commits: agyCommits,
    };
    return {
      repos: [agyRepo, quietBundle.repo],
      topologies: { "agy-nexus-mcp": agyTopo, "quiet-ui-skills": quietBundle.topology },
      branches: { "agy-nexus-mcp": buildBranchRollups(agyRepo, agyRepo.branch_chips, agyCommits, "develop"), "quiet-ui-skills": buildBranchRollups(quietBundle.repo, quietBundle.repo.branch_chips, quietBundle.topology.commits, "main") },
      statuses: { "agy-nexus-mcp": buildAgyNexusStatusByWorktree(), "quiet-ui-skills": quietBundle.status_by_worktree },
      diffs: { "agy-nexus-mcp": buildAgyNexusDiffs(), "quiet-ui-skills": quietBundle.diffs },
    };
  }

  function resolveFixtures() {
    const snap = getSnap(), fb = buildDefaultFixtures();
    const c = snap && snap.git_fixtures && typeof snap.git_fixtures === "object" ? snap.git_fixtures : null;
    if (!c) return fb;
    const pickObj = (a, b, def) => (a && typeof a === "object" ? a : (b && typeof b === "object" ? b : def));
    return {
      repos: Array.isArray(c.repos) && c.repos.length ? c.repos : fb.repos,
      topologies: pickObj(c.topology_by_repo, c.topologies, fb.topologies),
      branches: pickObj(c.branches_by_repo, c.branches, fb.branches),
      statuses: pickObj(c.status_by_repo, c.statuses, fb.statuses),
      diffs: pickObj(c.diffs_by_repo, c.diffs, fb.diffs),
    };
  }

  function pickRepo(fx, repoId) {
    const key = normSlug(repoId);
    if (!key || key === "all") return fx.repos[0] || null;
    return fx.repos.find((r) => normSlug(r.repo_id) === key || normSlug(r.project_id) === key || normSlug(r.name) === key) || fx.repos[0] || null;
  }

  function getDemoGitRepos(projectId) {
    const fx = resolveFixtures(), key = normSlug(projectId);
    const list = !key || key === "all" ? fx.repos : fx.repos.filter((r) => normSlug(r.project_id) === key || normSlug(r.repo_id) === key || normSlug(r.name) === key);
    return { ok: true, demo: true, project_id: projectId || "all", repos: cloneJson(list) };
  }

  function getDemoGitTopology(repoId, opts) {
    const fx = resolveFixtures(), repo = pickRepo(fx, repoId), rid = repo ? repo.repo_id : "agy-nexus-mcp";
    const raw = (fx.topologies && fx.topologies[rid]) || { lanes: [], branches: [], commits: [] };
    const o = opts && typeof opts === "object" ? opts : {};
    let commits = cloneJson(raw.commits || []);
    if (o.branch) commits = commits.filter((c) => c.branch === o.branch || (o.include_base !== false && c.lane <= 1));
    if (o.tier != null) commits = commits.filter((c) => Number(c.attribution_tier) === Number(o.tier));
    return { ok: true, demo: true, repo_id: rid, repo: cloneJson(repo), lanes: cloneJson(raw.lanes || []), branches: cloneJson(raw.branches || []), commits };
  }

  function getDemoGitBranches(repoId, opts) {
    const fx = resolveFixtures(), repo = pickRepo(fx, repoId), rid = repo ? repo.repo_id : "agy-nexus-mcp";
    const pre = fx.branches && fx.branches[rid];
    const topo = (fx.topologies && fx.topologies[rid]) || {};
    const payload = pre && Array.isArray(pre.branches) ? cloneJson(pre) : buildBranchRollups(repo, topo.branches || [], topo.commits || [], repo ? repo.default_branch : "develop");
    const o = opts && typeof opts === "object" ? opts : {};
    if (o.worktree_only) payload.branches = (payload.branches || []).filter((b) => Boolean(b.worktree_id));
    return Object.assign({ ok: true, demo: true, repo_id: rid, repo: cloneJson(repo), rollover_seam_steps: ROLLOVER_SEAM }, payload);
  }

  function getDemoGitStatus(repoId, worktreeId) {
    const fx = resolveFixtures(), repo = pickRepo(fx, repoId), rid = repo ? repo.repo_id : "agy-nexus-mcp";
    const raw = (fx.statuses && fx.statuses[rid]) || {};
    const byWt = raw.by_worktree && typeof raw.by_worktree === "object" ? raw.by_worktree : raw;
    const wtList = (repo && repo.worktrees) || [];
    const chosenWt = (worktreeId && byWt[worktreeId] ? worktreeId : (raw.worktree_id && byWt[raw.worktree_id] ? raw.worktree_id : Object.keys(byWt)[0])) || "";
    const files = cloneJson(Array.isArray(byWt[chosenWt]) ? byWt[chosenWt] : (Array.isArray(raw.files) ? raw.files : []));
    const staged = [], modified = [], untracked = [], conflicted = [];
    files.forEach((f) => {
      if (f.section === "staged") staged.push(f);
      else if (f.section === "modified") modified.push(f);
      else if (f.section === "untracked") untracked.push(f);
      else if (f.section === "conflicted") conflicted.push(f);
    });
    const wtMeta = wtList.find((w) => w.worktree_id === chosenWt) || wtList[0] || null;
    const displayPath = (wtMeta && wtMeta.path) || raw.display_path || "";
    return {
      ok: true, demo: true, accessible: true, repo_id: rid, repo: cloneJson(repo), worktree_id: chosenWt, display_path: displayPath, worktree: cloneJson(wtMeta),
      staged, modified, untracked, conflicted, files,
      counts: {
        staged: staged.length, modified: modified.length, untracked: untracked.length, conflicted: conflicted.length,
        total: files.length, sensitive_redacted: files.filter((f) => f.is_sensitive).length, binary_files: files.filter((f) => f.is_binary).length,
      },
      truncated: false,
    };
  }

  function paginateDiffText(text, off, maxLines, maxBytes) {
    const raw = String(text || "");
    if (!raw) return { diff_text: "", total_lines: 0, returned_lines: 0, byte_length: 0, truncated: false, next_offset_lines: null };
    const lines = raw.split(/\r?\n/);
    const total = lines.length, slice = lines.slice(off, off + maxLines);
    const out = [];
    let bytes = 0;
    for (let i = 0; i < slice.length; i += 1) {
      const ln = slice[i] + (off + i < total - 1 ? "\n" : "");
      if (bytes + ln.length > maxBytes && out.length > 0) break;
      out.push(ln); bytes += ln.length;
    }
    const diff_text = out.join("");
    const trunc = (off + out.length) < total;
    return { diff_text, total_lines: total, returned_lines: out.length, byte_length: bytes, truncated: trunc, next_offset_lines: trunc ? off + out.length : null };
  }

  function getDemoGitDiff(repoId, opts) {
    const fx = resolveFixtures(), repo = pickRepo(fx, repoId), rid = repo ? repo.repo_id : "agy-nexus-mcp";
    const bundle = (fx.diffs && fx.diffs[rid]) || { default_diff: { diff_text: "", files: [], secrets_scrubbed: 0, is_binary: false, redacted: false, redaction_reason: "" }, by_path: {} };
    const o = opts && typeof opts === "object" ? opts : {};
    const reqPath = String(o.path || o.file_path || "").trim();
    const reqCommit = String(o.commit || o.commit_sha || o.sha || "").trim();
    const effScope = String(o.scope || (reqCommit ? "commit" : "unstaged")).trim().toLowerCase();
    const reqWt = String(o.worktree || o.worktree_id || ((repo && repo.worktrees && repo.worktrees[0] && repo.worktrees[0].worktree_id) || "")).trim();
    const wtMeta = ((repo && repo.worktrees) || []).find((w) => w.worktree_id === reqWt) || (repo && repo.worktrees && repo.worktrees[0]) || null;
    const off = Math.max(0, Number(o.offset_lines || 0)), maxL = Math.max(20, Math.min(Number(o.max_lines || 300), 800)), maxB = Math.max(1024, Math.min(Number(o.max_bytes || 32768), 65536));
    let src = reqPath && bundle.by_path && bundle.by_path[reqPath] ? cloneJson(bundle.by_path[reqPath]) : null;
    if (!src && reqPath && /\.(png|jpg|jpeg|webp|gif|ico)$/i.test(reqPath)) {
      src = { diff_text: "", secrets_scrubbed: 0, is_binary: true, redacted: false, redaction_reason: "", diffable: false, files: [{ path: reqPath, status: "modified", added: 0, deleted: 0, is_binary: true, is_sensitive: false, redacted: false, diffable: false, diff_text: "" }] };
    }
    if (!src) src = cloneJson(bundle.default_diff || {});
    const paged = paginateDiffText(src.diff_text, off, maxL, maxB);
    const out = Object.assign({
      ok: true, demo: true, accessible: true, repo_id: rid, scope: effScope, path: reqPath, commit: reqCommit, base: String(o.base || ""),
      worktree_id: reqWt, display_path: (wtMeta && wtMeta.path) || "", redacted: Boolean(src.redacted), redaction_reason: src.redaction_reason || "",
      is_binary: Boolean(src.is_binary), files: src.files || [], offset_lines: off, max_lines: maxL, max_bytes: maxB,
      secrets_scrubbed: Number(src.secrets_scrubbed || 0),
    }, paged);
    if (src.is_sensitive) out.is_sensitive = true;
    if (src.diffable === false) out.diffable = false;
    return out;
  }

  function summaryFromRepo(repo) {
    return {
      available: repo.available !== false, repo_id: repo.repo_id || "", repo_slug: repo.repo_slug || repo.repo_id || "",
      default_branch: repo.default_branch || "main", active_branch: repo.active_branch || repo.default_branch || "main",
      dirty_count: Number(repo.dirty_count || 0), staged_count: Number(repo.staged_count || 0),
      modified_count: Number(repo.modified_count || 0), untracked_count: Number(repo.untracked_count || 0),
      branch_count: Number(repo.branch_count || 1), worktree_count: Number(repo.worktree_count || 1),
      ahead: Number(repo.ahead != null ? repo.ahead : (repo.ahead_count || 0)),
      behind: Number(repo.behind != null ? repo.behind : (repo.behind_count || 0)),
      active_sessions_count: Number(repo.active_sessions_count != null ? repo.active_sessions_count : (repo.active_git_sessions_count || 0)),
      head_sha: repo.head_sha || "", short_sha: repo.short_sha || String(repo.head_sha || "").slice(0, 8),
      head_at: repo.head_at || "", branch_chips: cloneJson(repo.branch_chips || []),
    };
  }

  const MERGE_KEYS = ["dirty_count", "staged_count", "modified_count", "untracked_count", "branch_count", "worktree_count", "ahead", "behind", "active_sessions_count"];

  function mergeGitSummaries(summaries) {
    const avail = (summaries || []).filter((s) => s && typeof s === "object" && s.available !== false);
    const out = { available: avail.length > 0, repo_count: 0, dirty_repo_count: 0, head_at: "", active_branches: [] };
    MERGE_KEYS.forEach((k) => { out[k] = 0; });
    avail.forEach((s) => {
      const rc = Number(s.repo_count || 0);
      out.repo_count += rc > 0 ? rc : 1;
      out.dirty_repo_count += (rc > 1 || ("repo_count" in s && "dirty_repo_count" in s && rc > 0)) ? Number(s.dirty_repo_count || 0) : (Number(s.dirty_count || 0) > 0 ? 1 : 0);
      MERGE_KEYS.forEach((k) => { out[k] += Number(s[k] || 0); });
      if (String(s.head_at || "") > out.head_at) out.head_at = String(s.head_at || "");
      if (s.active_branch && s.repo_id) out.active_branches.push({ repo_id: s.repo_id, branch: s.active_branch });
    });
    return out;
  }

  function decorateHierarchyWithGit(projectHierarchy, projectScope) {
    if (!projectHierarchy || typeof projectHierarchy !== "object") return projectHierarchy;
    const fx = resolveFixtures(), seen = [];
    const attachProj = (p) => {
      if (!p || typeof p !== "object") return;
      if (!p.git_summary) {
        const pid = normSlug(p.project_id || p.slug || p.repo_slug || p.project_name);
        const repo = fx.repos.find((r) => normSlug(r.project_id) === pid || normSlug(r.repo_id) === pid);
        if (repo) p.git_summary = summaryFromRepo(repo);
      }
      if (p.git_summary) seen.push(p.git_summary);
    };
    ["top_projects", "idle_projects", "projects"].forEach((k) => { if (Array.isArray(projectHierarchy[k])) projectHierarchy[k].forEach(attachProj); });
    const op = projectHierarchy.other_projects;
    if (Array.isArray(op)) op.forEach(attachProj);
    else if (op && typeof op === "object" && Array.isArray(op.projects)) {
      op.projects.forEach(attachProj);
      if (!op.git_summary) op.git_summary = mergeGitSummaries(op.projects.map((p) => p && p.git_summary));
    }
    const rollup = projectHierarchy.git_rollup || mergeGitSummaries(seen.length ? seen : fx.repos.map(summaryFromRepo));
    if (!projectHierarchy.git_rollup) projectHierarchy.git_rollup = rollup;
    [projectScope, projectHierarchy.project_scope].forEach((sc) => {
      if (!sc || typeof sc !== "object") return;
      attachProj(sc);
      if (!sc.git_summary && (sc.is_rollup || normSlug(sc.project_id) === "all")) sc.git_summary = cloneJson(rollup);
    });
    return projectHierarchy;
  }

  V9.DemoGit = { getDemoGitRepos, getDemoGitTopology, getDemoGitBranches, getDemoGitStatus, getDemoGitDiff, decorateHierarchyWithGit };
})();
