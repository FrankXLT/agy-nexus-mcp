/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 — Offline & Static Showcase Git Wave Topology + Diff Fixtures */
(() => {
  const V9 = window.AgyV9;
  const ROLLOVER_SEAM = 700;
  const cloneJson = (v) => (v == null ? v : JSON.parse(JSON.stringify(v)));
  const normSlug = (v) => String(v || "").trim().toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "");
  const getSnap = () => (typeof window !== "undefined" ? (window.AgyDemoSnapshot || window.DEMO_SNAPSHOT || null) : null);
  const isoAgo = (h) => new Date(Date.now() - Number(h || 0) * 3600000).toISOString();
  const USERS = {
    ML: { name: "Maya Lin", initials: "ML", email: "maya.lin@example.com" },
    DP: { name: "Devon Park", initials: "DP", email: "devon.park@example.com" },
    PN: { name: "Priya Nair", initials: "PN", email: "priya.nair@example.com" },
    SP: { name: "Samira Patel", initials: "SP", email: "samira.patel@example.com" },
    LV: { name: "Leo Vance", initials: "LV", email: "leo.vance@example.com" },
  };
  const getUser = (k) => USERS[k] || USERS.ML;

  function mkBudget(used) {
    const steps = Number(used || 0);
    return {
      steps, rollover_seam_steps: ROLLOVER_SEAM, budget_pct: Math.round((steps / ROLLOVER_SEAM) * 1000) / 10,
      at_risk: steps >= 560, health: steps >= 700 ? "rollover_due" : (steps >= 560 ? "warning" : "healthy"),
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

  function mkNode(sha, lane, branch, msg, hrsAgo, userKey, opts) {
    const o = opts || {}, u = getUser(userKey), ts = isoAgo(hrsAgo), isTip = Boolean(o.is_working_tip);
    const add = Number(o.add ?? 24), del = Number(o.del ?? 6), tier = Number(o.tier || (o.t1 ? 1 : 3));
    const src = o.source || (o.t1 ? o.t1[0] : (tier === 2 ? "git_trailers" : "git_author"));
    const base = {
      sha, short_sha: isTip ? "working" : String(sha || "").slice(0, 7), parents: o.parents || [], lane, branch,
      message: msg, subject: String(msg || "").split("\n")[0], timestamp: ts, authored_at: ts, is_working_tip: isTip,
      author: { name: u.name, initials: u.initials }, author_name: u.name, author_initials: u.initials, author_email: u.email,
      files_changed: Number(o.files || 2), trailers: o.trailers || {}, authored_added: add, authored_deleted: del, added: add, deleted: del,
      attribution_tier: tier, attribution_source: src,
    };
    if (o.tag) base.tag = o.tag;
    if (o.worktree_id) base.worktree_id = o.worktree_id;
    if (o.remote_ref) base.remote_ref = o.remote_ref;
    if (o.t1) return Object.assign(base, mkTier1(...o.t1));
    base.attribution = { tier, source: src, actor_type: tier === 2 ? "collaborator_agent" : "human", conversation_id: o.sid || "", handoff_id: o.hid || "", wave_label: o.wave || "", trailers: o.trailers || {} };
    if (o.sid) Object.assign(base, { session_id: o.sid, handoff_id: o.hid || "", wave_label: o.wave || "", steps: o.steps || 180, context_budget: mkBudget(o.steps || 180), tool_calls: o.tools || 24, tokens: o.tokens || 110000, cache_hit_pct: o.cache || 86, dominant_model: o.model || "hydrogen", dominant_model_label: o.model_label || "Gemini 4 Hydrogen", quota_pool_split: { google_pct: o.split?.[0] ?? 80, partner_pct: o.split?.[1] ?? 15, api_pct: o.split?.[2] ?? 5 }, status: o.status || "COMPLETED" });
    return base;
  }

  function mkRepo(s) {
    const slug = s.slug, sha = String(s.head_sha || "a10c532e");
    return {
      repo_id: slug, project_id: slug, project_name: s.project_name, name: slug, slug, repo_slug: slug,
      repo_url: s.url || "", display_path: `/home/dev/agentic_workspace/projects/${slug}`,
      default_branch: s.defBr || "main", release_branch: s.relBr || "main", release_tag: s.tag || "v1.0.0",
      active_branch: s.actBr || s.defBr || "main", available: true, unborn: false,
      ahead: Number(s.ahead || 0), behind: Number(s.behind || 0), dirty_count: Number(s.dirty || 0),
      staged_count: Number(s.staged || 0), modified_count: Number(s.modified || 0), untracked_count: Number(s.untracked || 0), conflicted_count: Number(s.conflicted || 0),
      additions: Number(s.add || 0), deletions: Number(s.del || 0),
      branch_count: Number(s.branches.length), worktree_count: Number(s.worktrees.length), active_sessions_count: Number(s.activeSess || 0),
      head_sha: sha, short_sha: sha.slice(0, 7), latest_commit_sha: sha, head_at: isoAgo(s.headAgo ?? 2),
      detached: false, worktree_accessible: true, parity_mode: "primary", worktrees: s.worktrees, branch_chips: s.branches,
    };
  }

  function buildAgyNexusBundle() {
    const s60 = "e82b4d90-51a4-4c7e-b39f-8a62d1070160", s61 = "b61d90f3-3a8c-4b21-9e4d-7c30f58a0161", s59 = "c39f72e1-64b8-4d09-a2c5-9e81b4700204";
    const wtMain = { worktree_id: "wt_develop", path: "/home/dev/agentic_workspace/projects/agy-nexus-mcp", branch: "develop", is_main: true, dirty_count: 5, session_id: s60, handoff_id: "agy-nexus-mcp-60", owner_name: "Maya Lin", owner_initials: "ML" };
    const wtLanes = { worktree_id: "wt_feat_lanes", path: "/home/dev/.gemini/antigravity/worktrees/agy-nexus-mcp/feat-git-lanes", branch: "feat/git-lanes", is_main: false, dirty_count: 3, session_id: s61, session_label: "Session ID", handoff_id: "agy-nexus-mcp-61", owner_name: "Maya Lin", owner_initials: "ML" };
    const branches = [
      { name: "main", lane: 0, tag: "v5.4.4", is_release: true, ahead: 0, behind: 0, head_sha: "a10c532e", is_active: false, is_worktree: false, owner_initials: "ML" },
      { name: "develop", lane: 1, is_base: true, is_active: true, ahead: 3, behind: 0, head_sha: "d40f91e2", is_worktree: true, worktree_id: "wt_develop", has_working_tip: true, owner_initials: "ML" },
      { name: "feat/git-lanes", lane: 2, ahead: 2, behind: 0, head_sha: "f20b84c1", is_active: false, is_worktree: true, worktree_id: "wt_feat_lanes", worktree_path: wtLanes.path, session_id: s61, session_label: "Session ID", handoff_id: "agy-nexus-mcp-61", owner_name: "Maya Lin", owner_initials: "ML" },
      { name: "feat/collab-diff-pins", lane: 3, remote_ref: "origin/feat/collab-diff-pins", is_remote: true, ahead: 2, behind: 1, head_sha: "c30e71a8", is_active: false, is_worktree: false, owner_name: "Devon Park", owner_initials: "DP", session_id: s59, handoff_id: "agy-nexus-mcp-59" },
    ];
    const repo = mkRepo({
      slug: "agy-nexus-mcp", project_name: "AGY Nexus MCP", url: "https://github.com/FrankXLT/agy-nexus-mcp",
      defBr: "develop", relBr: "main", tag: "v5.4.4", actBr: "develop", ahead: 3, dirty: 5, staged: 1, modified: 2, untracked: 1, conflicted: 1,
      add: 64, del: 12, activeSess: 1, head_sha: "d40f91e2", headAgo: 0.25, worktrees: [wtMain, wtLanes], branches,
    });
    const commits = [
      mkNode("a10c532e", 0, "main", "release: tag v5.4.4 showcase baseline", 52, "ML", { tag: "v5.4.4", add: 38, del: 11 }),
      mkNode("d40a11b4", 1, "develop", "feat(quota): calibrate pool rollover telemetry", 30, "ML", { parents: ["a10c532e"], t1: ["retired_sha", "f49e210a-7c3b-4a8e-91b2-5d04a8c30155", "agy-nexus-mcp-55", 682, 94, 418200, 84, "argon", "Gemini 4 Argon", [72, 20, 8], "RETIRED", 184, 42, "Wave 1"] }),
      mkNode("d40d44c9", 1, "develop", "feat(adapter): isolate showcase git fixtures", 18, "ML", { parents: ["d40a11b4"], t1: ["handoff_bounds", "a73c8b14-2e91-4f50-8d6a-3b19c04e0158", "agy-nexus-mcp-58", 415, 61, 265400, 88, "claude_sonnet_5_5", "Claude Sonnet 5.5", [24, 68, 8], "COMPLETED", 142, 29, "Wave 1"] }),
      mkNode("d40f91e2", 1, "develop", "chore(demo): refresh v5.4.4 snapshot manifest", 6, "ML", { parents: ["d40d44c9"], add: 24, del: 8 }),
      mkNode("wt_develop_tip", 1, "develop", "wip(develop): uncommitted lease scrubber & env guard", 0.25, "ML", { is_working_tip: true, worktree_id: "wt_develop", parents: ["d40f91e2"], files: 5, t1: ["active_worktree", s60, "agy-nexus-mcp-60", 196, 28, 118500, 91, "carbon", "Gemini 4 Carbon", [82, 12, 6], "RUNNING", 64, 12, "Wave 1A"] }),
      mkNode("f20a31b7", 2, "feat/git-lanes", "feat(git): render wave lane topology rails", 4.5, "ML", { worktree_id: "wt_feat_lanes", parents: ["d40f91e2"], files: 4, t1: ["handoff_bounds", s61, "agy-nexus-mcp-61", 310, 47, 194000, 86, "hydrogen", "Gemini 4 Hydrogen", [78, 18, 4], "COMPLETED", 215, 31, "Wave 1B"] }),
      mkNode("f20b84c1", 2, "feat/git-lanes", "feat(git): bind session step budget pills to nodes", 1.5, "ML", { worktree_id: "wt_feat_lanes", parents: ["f20a31b7"], files: 3, t1: ["active_worktree", s61, "agy-nexus-mcp-61", 348, 53, 218900, 89, "hydrogen", "Gemini 4 Hydrogen", [80, 15, 5], "IDLE", 128, 19, "Wave 1B"] }),
      mkNode("c30a19d5", 3, "feat/collab-diff-pins", "feat(diff): scaffold inline pin anchor model", 14, "DP", { remote_ref: "origin/feat/collab-diff-pins", parents: ["d40d44c9"], add: 74, del: 9 }),
      mkNode("c30e71a8", 3, "feat/collab-diff-pins", `feat(diff): persist collaborator pin comments\n\nAgy-Session: ${s59}\nAgy-Handoff: agy-nexus-mcp-59`, 3, "DP", {
        remote_ref: "origin/feat/collab-diff-pins", parents: ["c30a19d5"], tier: 2, source: "git_trailers", sid: s59, hid: "agy-nexus-mcp-59", wave: "Wave 1C",
        steps: 212, tools: 34, tokens: 138000, cache: 85.5, model: "claude_sonnet_5_5", model_label: "Claude Sonnet 5.5", split: [18, 74, 8],
        trailers: { "Agy-Session": s59, "Agy-Handoff": "agy-nexus-mcp-59" }, status: "COMPLETED", add: 96, del: 14, files: 3,
      }),
    ];
    const scrubDiff = [
      "diff --git a/src/git_lease_scrubber.py b/src/git_lease_scrubber.py",
      "index 4c18a11..9b22d04 100644", "--- a/src/git_lease_scrubber.py", "+++ b/src/git_lease_scrubber.py",
      "@@ -14,6 +14,8 @@ def sanitize_git_header(headers: dict) -> dict:", "     cleaned = dict(headers)",
      '-    cleaned["X-Lease-Token"] = "demo_raw_token"', '+    cleaned["X-Lease-Token"] = "[REDACTED_LEASE_TOKEN]"',
      '+    cleaned["Authorization"] = "Bearer [REDACTED_SECRET]"', "     return cleaned",
    ].join("\n");
    const waveDiff = [
      "diff --git a/web/v9/v9_git_wave.js b/web/v9/v9_git_wave.js",
      "index 1120aa4..83f41d2 100644", "--- a/web/v9/v9_git_wave.js", "+++ b/web/v9/v9_git_wave.js",
      "@@ -22,4 +22,7 @@ function renderWaveNode(node) {", "   const tier = Number(node.attribution_tier || 3);",
      '+  const badge = tier === 1 ? "overwatch" : (tier === 2 ? "trailer" : "author");',
      '+  return `<button class="git-node tier-${tier}" data-tier="${badge}">${node.short_sha}</button>`;', " }",
    ].join("\n");
    const scrubFile = { path: "src/git_lease_scrubber.py", status: "modified", added: 2, deleted: 1, is_binary: false, is_sensitive: false, redacted: true, secrets_scrubbed: 2, diff_text: scrubDiff };
    const waveFile = { path: "web/v9/v9_git_wave.js", status: "staged", added: 3, deleted: 0, is_binary: false, is_sensitive: false, redacted: false, secrets_scrubbed: 0, diff_text: waveDiff };
    const statusByWt = {
      wt_develop: [
        { path: "web/v9/v9_demo_git.js", status: "staged", section: "staged", added: 32, deleted: 4, diffable: true, is_sensitive: false, is_binary: false, handoff_id: "agy-nexus-mcp-60" },
        { path: "src/git_lease_scrubber.py", status: "modified", section: "modified", added: 24, deleted: 6, diffable: true, is_sensitive: false, is_binary: false, secrets_scrubbed: 2 },
        { path: "docs/assets/code-health-watchlist.png", status: "modified", section: "modified", added: 0, deleted: 0, diffable: false, is_sensitive: false, is_binary: true },
        { path: ".env.local", status: "untracked", section: "untracked", added: 0, deleted: 0, diffable: false, is_sensitive: true, is_binary: false, redacted: true, redaction_reason: "sensitive_filename" },
        { path: "web/v9/v9_git_panel.js", status: "conflicted", section: "conflicted", added: 8, deleted: 2, diffable: true, is_sensitive: false, is_binary: false },
      ],
      wt_feat_lanes: [
        { path: "web/v9/v9_git_wave.js", status: "staged", section: "staged", added: 88, deleted: 12, diffable: true, is_sensitive: false, is_binary: false, handoff_id: "agy-nexus-mcp-61" },
        { path: "web/v9/v9_git_wave.css", status: "modified", section: "modified", added: 40, deleted: 7, diffable: true, is_sensitive: false, is_binary: false, handoff_id: "agy-nexus-mcp-61" },
        { path: "docs/assets/git-wave-preview.png", status: "untracked", section: "untracked", added: 0, deleted: 0, diffable: false, is_sensitive: false, is_binary: true },
      ],
    };
    const diffs = {
      default_diff: { diff_text: scrubDiff, secrets_scrubbed: 2, is_binary: false, redacted: true, redaction_reason: "", files: [scrubFile] },
      by_path: {
        "src/git_lease_scrubber.py": { diff_text: scrubDiff, secrets_scrubbed: 2, is_binary: false, redacted: true, redaction_reason: "", files: [scrubFile] },
        "web/v9/v9_git_wave.js": { diff_text: waveDiff, secrets_scrubbed: 0, is_binary: false, redacted: false, redaction_reason: "", files: [waveFile] },
        ".env.local": { diff_text: "", secrets_scrubbed: 0, is_binary: false, redacted: true, is_sensitive: true, diffable: false, redaction_reason: "sensitive_filename", files: [{ path: ".env.local", status: "untracked", added: 0, deleted: 0, is_binary: false, is_sensitive: true, redacted: true, diffable: false, redaction_reason: "sensitive_filename", diff_text: "" }] },
        "docs/assets/code-health-watchlist.png": { diff_text: "", secrets_scrubbed: 0, is_binary: true, redacted: false, redaction_reason: "", diffable: false, files: [{ path: "docs/assets/code-health-watchlist.png", status: "modified", added: 0, deleted: 0, is_binary: true, is_sensitive: false, redacted: false, diffable: false, diff_text: "" }] },
      },
    };
    const lanes = [{ id: 0, name: "main", label: "main (v5.4.4)", role: "release" }, { id: 1, name: "develop", label: "develop", role: "base" }, { id: 2, name: "feat/git-lanes", label: "feat/git-lanes", role: "worktree" }, { id: 3, name: "feat/collab-diff-pins", label: "origin/feat/collab-diff-pins", role: "remote" }];
    return { repo, topology: { unborn: false, lanes, branches, commits }, status_by_worktree: statusByWt, diffs };
  }

  const PROJECT_SPECS = [
    ["telemetry-ingestor", "Telemetry Ingestor", "1b0117e2", "v2.4.1", "main", "feat/batch-backpressure", 2, 0, 2, 1, 1, 48, 11, 0.4, "PN", "RUNNING", "src/ingestor/ring_buffer.py", "feat(ingest): bound ring buffer backpressure", [
      ["1b0117e2", 0, "main", "release: telemetry-ingestor v2.4.1", 42, "ML", "RETIRED", 540, 110, 28],
      ["1b04a9c3", 1, "develop", "perf(ingest): coalesce span batch writes", 11, "ML", "COMPLETED", 390, 92, 21],
      ["1b09e2d4", 2, "feat/batch-backpressure", "feat(ingest): emit queue high-watermark alerts", 2.2, "PN", "IDLE", 284, 68, 14],
    ]],
    ["task-dispatcher", "Task Dispatcher", "6232c2ee", "v1.8.0", "main", "main", 0, 0, 0, 0, 0, 36, 9, 9.5, "SP", "COMPLETED", "src/dispatcher/lease.py", "feat(lease): enforce idempotent worker claim", [
      ["6232c2ee", 0, "main", "release: task-dispatcher v1.8.0", 28, "ML", "RETIRED", 480, 62, 18],
      ["6239b4a1", 1, "feat/lease-ttl", "fix(lease): align retry backoff jitter", 9.5, "SP", "COMPLETED", 210, 36, 9],
    ]],
    ["edge-proxy-rs", "Edge Proxy", "4c489c5c", "v0.9.4", "main", "main", 1, 0, 0, 0, 0, 52, 14, 16, "LV", "IDLE", "src/proxy/upstream.rs", "feat(tls): rotate ALPN session tickets", [
      ["4c489c5c", 0, "main", "release: edge-proxy-rs v0.9.4", 64, "LV", "RETIRED", 590, 88, 22],
      ["4c4d10a2", 1, "feat/alpn-rotation", "perf(http3): zero-copy header framing", 16, "DP", "IDLE", 265, 52, 14],
    ]],
    ["quiet-ui-skills", "Quiet UI Skills", "q140a11b", "v1.4.0", "main", "main", 1, 0, 0, 0, 0, 46, 11, 14, "DP", "COMPLETED", "tokens/surfaces.css", "feat(tokens): refine dark surface contrast", [
      ["q140a11b", 0, "main", "release: quiet-ui-skills v1.4.0", 48, "ML", "COMPLETED", 120, 18, 4],
      ["q141c20e", 1, "feat/token-contrast", "feat(tokens): refine dark surface contrast", 14, "DP", "COMPLETED", 180, 46, 11],
    ], "https://github.com/FrankXLT/quiet-ui-skills"],
    ["billing-ledger", "Billing Ledger", "6486a211", "v3.1.0", "main", "develop", 2, 1, 0, 0, 0, 74, 19, 5.5, "PN", "IDLE", "src/ledger/reconcile.py", "fix(ledger): clamp micro-cent rounding drift", [
      ["6486a211", 0, "main", "release: billing-ledger v3.1.0", 72, "ML", "RETIRED", 610, 105, 31],
      ["6489c0e4", 1, "develop", "feat(ledger): split partner quota invoices", 22, "PN", "COMPLETED", 320, 74, 19],
      ["648b77d9", 2, "feat/rounding-guard", "fix(ledger): clamp micro-cent rounding drift", 5.5, "PN", "IDLE", 195, 42, 12],
    ]],
    ["mail-triage-ui", "Mail Triage UI", "8d915606", "v7.2.0", "main", "feat/sankey-filter", 1, 0, 1, 0, 1, 29, 7, 3.2, "SP", "IDLE", "src/views/sankey_filter.js", "feat(ui): filter vendor consolidation lanes", [
      ["8d915606", 0, "main", "release: mail-triage-ui v7.2.0", 54, "SP", "RETIRED", 512, 82, 24],
      ["8d94f3c1", 1, "feat/sankey-filter", "feat(ui): filter vendor consolidation lanes", 3.2, "SP", "IDLE", 164, 29, 7],
    ]],
    ["cache-shard-kv", "Cache Shard KV", "0765943d", "v1.2.3", "main", "main", 0, 0, 0, 0, 0, 41, 8, 26, "LV", "COMPLETED", "src/shard/consistent_ring.go", "perf(ring): rebalance vnode weights", [
      ["0765943d", 0, "main", "release: cache-shard-kv v1.2.3", 84, "LV", "RETIRED", 440, 58, 16],
      ["0768a1b9", 1, "feat/vnode-balance", "perf(ring): rebalance vnode weights", 26, "ML", "COMPLETED", 230, 41, 8],
    ]],
    ["sensor-fusion-py", "Sensor Fusion", "fdf21e38", "v0.6.1", "main", "main", 0, 1, 0, 0, 0, 33, 12, 38, "DP", "COMPLETED", "src/fusion/kalman_step.py", "fix(kalman): stabilize covariance matrix", [
      ["fdf21e38", 0, "main", "release: sensor-fusion-py v0.6.1", 96, "DP", "RETIRED", 380, 49, 15],
      ["fdf5c410", 1, "feat/kalman-guard", "fix(kalman): stabilize covariance matrix", 38, "DP", "COMPLETED", 190, 33, 12],
    ]],
    ["auth-broker-oidc", "Auth Broker OIDC", "2c599f76", "v2.0.2", "main", "main", 1, 0, 0, 0, 0, 58, 15, 7.5, "PN", "IDLE", "src/oidc/jwks_cache.py", "feat(oidc): add JWKS key rollover grace window", [
      ["2c599f76", 0, "main", "release: auth-broker-oidc v2.0.2", 58, "ML", "RETIRED", 495, 71, 20],
      ["2c5c88e1", 1, "feat/jwks-grace", "feat(oidc): add JWKS key rollover grace window", 7.5, "PN", "IDLE", 248, 58, 15],
    ]],
  ];

  function mkProjectBundle(spec) {
    const [slug, pname, headSha, tag, defBr, actBr, ahead, behind, dirty, staged, modified, add, del, headAgo, ownerKey, tipSt, filePath, subj, cSpecs, url] = spec;
    const owner = getUser(ownerKey), wtId = `wt_${slug.replace(/-/g, "_")}_main`;
    const wtList = [{ worktree_id: wtId, path: `/home/dev/agentic_workspace/projects/${slug}`, branch: defBr, is_main: true, dirty_count: dirty, owner_name: owner.name, owner_initials: owner.initials }];
    if (slug === "telemetry-ingestor") wtList.push({ worktree_id: "wt_tel_bp", path: `/home/dev/.gemini/antigravity/worktrees/${slug}/batch-backpressure`, branch: actBr, is_main: false, dirty_count: dirty, session_id: "b72e4109-4c2a-4d18-9e3f-1b09e2d40102", handoff_id: `${slug}-14`, owner_name: owner.name, owner_initials: owner.initials });
    const branchMap = new Map();
    cSpecs.forEach(([sha, lane, br, msg, hrs, uk, st, steps, ca, cd], idx) => {
      if (!branchMap.has(br)) branchMap.set(br, { name: br, lane, tag: lane === 0 ? tag : "", is_base: br === defBr, is_release: lane === 0, is_active: br === actBr, ahead: br === defBr ? 0 : ahead, behind: br === defBr ? 0 : behind, head_sha: sha, is_worktree: br === defBr || (slug === "telemetry-ingestor" && br === actBr), worktree_id: br === defBr ? wtId : (slug === "telemetry-ingestor" && br === actBr ? "wt_tel_bp" : ""), owner_name: getUser(uk).name, owner_initials: getUser(uk).initials });
      else branchMap.get(br).head_sha = sha;
      cSpecs[idx]._sha = sha;
    });
    const branches = Array.from(branchMap.values());
    const commits = cSpecs.map(([sha, lane, br, msg, hrs, uk, st, steps, ca, cd], i) => {
      const sid = `${sha.slice(0, 8)}-4a2c-4e17-b6d3-${sha.slice(0, 4)}0301${i}a00`;
      const parents = i === 0 ? [] : [cSpecs[i - 1][0]];
      const tier = i === 0 && st === "COMPLETED" ? 3 : 1;
      const t1 = tier === 1 ? [st === "RETIRED" ? "retired_sha" : "handoff_bounds", sid, `${slug}-${10 + i}`, steps, Math.max(12, Math.round(steps / 7)), steps * 580, 88, st === "RETIRED" ? "argon" : "hydrogen", st === "RETIRED" ? "Gemini 4 Argon" : "Gemini 4 Hydrogen", [80, 15, 5], st, ca, cd, `Wave ${i + 1}`] : null;
      return mkNode(sha, lane, br, msg, hrs, uk, { parents, tag: lane === 0 ? tag : "", add: ca, del: cd, t1 });
    });
    if (tipSt === "RUNNING") {
      const last = cSpecs[cSpecs.length - 1];
      commits.push(mkNode("wt_tel_tip", last[1], actBr, `wip(${actBr}): ${subj}`, headAgo, ownerKey, { is_working_tip: true, worktree_id: "wt_tel_bp", parents: [last[0]], files: dirty, t1: ["active_worktree", "b72e4109-4c2a-4d18-9e3f-1b09e2d40102", `${slug}-15`, 142, 22, 86400, 91, "carbon", "Gemini 4 Carbon", [82, 12, 6], "RUNNING", add, del, "Wave 2A"] }));
    }
    const repo = mkRepo({ slug, project_name: pname, url: url || "", defBr, relBr: defBr, tag, actBr, ahead, behind, dirty, staged, modified, add, del, activeSess: tipSt === "RUNNING" ? 1 : 0, head_sha: headSha, headAgo, worktrees: wtList, branches });
    const diff = `diff --git a/${filePath} b/${filePath}\n--- a/${filePath}\n+++ b/${filePath}\n@@ -4,2 +4,4 @@\n+// ${subj}\n+const activeRevision = "${headSha.slice(0, 7)}";`;
    const fItem = { path: filePath, status: staged ? "staged" : "modified", section: staged ? "staged" : "modified", added: add, deleted: del, diffable: true, is_sensitive: false, is_binary: false };
    const statusByWt = { [wtId]: dirty ? [fItem] : [] };
    if (slug === "telemetry-ingestor") statusByWt.wt_tel_bp = [fItem, { path: "tests/test_backpressure.py", status: "modified", section: "modified", added: 18, deleted: 4, diffable: true, is_sensitive: false, is_binary: false }];
    const lanes = branches.map((b) => ({ id: b.lane, name: b.name, label: b.tag ? `${b.name} (${b.tag})` : b.name, role: b.is_release ? "release" : (b.is_base ? "base" : "feature") }));
    return { repo, topology: { unborn: false, lanes, branches, commits }, status_by_worktree: statusByWt, diffs: { default_diff: { diff_text: diff, secrets_scrubbed: 0, is_binary: false, redacted: false, redaction_reason: "", files: [Object.assign({}, fItem, { redacted: false, secrets_scrubbed: 0, diff_text: diff })] }, by_path: {} } };
  }

  function collabsFromCommits(commits) {
    const map = {};
    (commits || []).forEach((c) => {
      const name = (c.author_name && !/^unknown$/i.test(c.author_name)) ? c.author_name : ((c.author && c.author.name && !/^unknown$/i.test(c.author.name)) ? c.author.name : "Maya Lin");
      const initials = (c.author_initials || (c.author && c.author.initials) || name.split(/\s+/).map((w) => w[0]).join("").slice(0, 2) || "ML").toUpperCase();
      const ent = map[name] || (map[name] = { name, initials, handle_hash: (c.author && c.author.handle_hash) || normSlug(name), commits: 0, added: 0, deleted: 0, _sids: {} });
      ent.commits += 1; ent.added += Number(c.added || c.authored_added || 0); ent.deleted += Number(c.deleted || c.authored_deleted || 0);
      if (c.session_id) ent._sids[c.session_id] = true;
    });
    return Object.keys(map).map((k) => { const e = map[k]; return { name: e.name, initials: e.initials, handle_hash: e.handle_hash, commits: e.commits, added: e.added, deleted: e.deleted, sessions_count: Object.keys(e._sids).length }; });
  }

  function buildBranchRollups(repo, branches, commits, baseBranch) {
    const allCommits = Array.isArray(commits) ? commits : [];
    const brOut = (branches || []).map((b) => {
      const bc = allCommits.filter((c) => c.branch === b.name), tiers = { tier_1: 0, tier_2: 0, tier_3: 0 }, bySid = {}, hids = {};
      let t3Add = 0, t3Del = 0;
      bc.forEach((c) => {
        const t = Number(c.attribution_tier || (c.attribution && c.attribution.tier) || 3);
        tiers[`tier_${t}`] = (tiers[`tier_${t}`] || 0) + 1;
        if (c.handoff_id) hids[c.handoff_id] = true;
        if (c.session_id) (bySid[c.session_id] || (bySid[c.session_id] = [])).push(c);
        else { t3Add += Number(c.added || c.authored_added || 0); t3Del += Number(c.deleted || c.authored_deleted || 0); }
      });
      const sessions = Object.keys(bySid).map((sid) => {
        const sc = bySid[sid], last = sc[sc.length - 1], addS = sc.reduce((a, x) => a + Number(x.added || x.authored_added || 0), 0), delS = sc.reduce((a, x) => a + Number(x.deleted || x.authored_deleted || 0), 0);
        return {
          conversation_id: sid, short_id: sid.slice(0, 8), steps: Number(last.steps || 0), context_budget: last.context_budget || mkBudget(last.steps || 0),
          tool_calls: Number(last.tool_calls || 0), tokens: Number(last.tokens || 0), cache_hit_pct: Number(last.cache_hit_pct || 0),
          dominant_model: last.dominant_model || "", dominant_model_label: last.dominant_model_label || last.dominant_model || "",
          quota_pool_split: cloneJson(last.quota_pool_split || { google_pct: 0, partner_pct: 0, api_pct: 0 }),
          status: last.status || "COMPLETED", authored_added: addS, authored_deleted: delS, handoff_id: last.handoff_id || "", wave_label: last.wave_label || "",
          title: last.subject || sid.slice(0, 8), commits: sc.length, added: addS, deleted: delS,
          tiers: Array.from(new Set(sc.map((x) => Number(x.attribution_tier || 3)))).sort(), actor_type: (last.attribution && last.attribution.actor_type) || "local_agent",
        };
      });
      const active = sessions.filter((s) => s.status !== "RETIRED" && s.status !== "COMPLETED"), retiredCnt = sessions.filter((s) => s.status === "RETIRED").length;
      const maxSteps = (active.length ? active : sessions).reduce((m, s) => Math.max(m, s.steps), 0), dom = (active.length ? active : sessions)[0] || {};
      const brStatus = ["RUNNING", "IN_WORK", "STAGED", "IDLE"].find((st) => sessions.some((s) => s.status === st)) || (retiredCnt && !active.length ? "RETIRED" : (sessions.length ? "COMPLETED" : "IDLE"));
      const effort = {
        steps: sessions.reduce((a, s) => a + s.steps, 0), context_budget: mkBudget(maxSteps), tool_calls: sessions.reduce((a, s) => a + s.tool_calls, 0), tokens: sessions.reduce((a, s) => a + s.tokens, 0),
        cache_hit_pct: sessions.length ? Math.round((sessions.reduce((a, s) => a + s.cache_hit_pct, 0) / sessions.length) * 10) / 10 : 0,
        dominant_model: dom.dominant_model || "", dominant_model_label: dom.dominant_model_label || "", quota_pool_split: cloneJson(dom.quota_pool_split || { google_pct: 0, partner_pct: 0, api_pct: 0 }),
        authored_added: sessions.reduce((a, s) => a + s.authored_added, 0) + t3Add, authored_deleted: sessions.reduce((a, s) => a + s.authored_deleted, 0) + t3Del,
        session_count: sessions.length, active_session_count: active.length, retired_session_count: retiredCnt, handoff_count: Object.keys(hids).length, status: brStatus,
      };
      return Object.assign({}, b, { commit_count: bc.length, tier_counts: tiers, unattributed_commits: tiers.tier_3, sessions, collaborators: collabsFromCommits(bc), effort });
    });
    const allTiers = { tier_1: 0, tier_2: 0, tier_3: 0 };
    allCommits.forEach((c) => { const t = Number(c.attribution_tier || 3); allTiers[`tier_${t}`] = (allTiers[`tier_${t}`] || 0) + 1; });
    return {
      ok: true, demo: true, repo_id: repo ? repo.repo_id : "", repo: cloneJson(repo), base_branch: baseBranch || (repo && repo.default_branch) || "main",
      active_branch: (repo && repo.active_branch) || baseBranch || "main", rollover_seam_steps: ROLLOVER_SEAM, branches: brOut,
      worktrees: cloneJson((repo && repo.worktrees) || []), collaborators: collabsFromCommits(allCommits), tier_counts: allTiers, unattributed_commits: allTiers.tier_3,
    };
  }

  function buildDefaultFixtures() {
    const bundles = [buildAgyNexusBundle(), ...PROJECT_SPECS.map(mkProjectBundle)];
    const repos = [], topologies = {}, branches = {}, statuses = {}, diffs = {};
    bundles.forEach((b) => {
      const rid = b.repo.repo_id;
      repos.push(b.repo); topologies[rid] = b.topology;
      branches[rid] = buildBranchRollups(b.repo, b.repo.branch_chips, b.topology.commits, b.repo.default_branch);
      statuses[rid] = b.status_by_worktree; diffs[rid] = b.diffs;
    });
    return { repos, topologies, branches, statuses, diffs };
  }

  function resolveFixtures() {
    const snap = getSnap(), fb = buildDefaultFixtures();
    const c = snap && snap.git_fixtures && typeof snap.git_fixtures === "object" ? snap.git_fixtures : null;
    if (!c) return fb;
    const pickObj = (a, b) => (a && typeof a === "object" ? a : (b && typeof b === "object" ? b : {}));
    const snapRepos = Array.isArray(c.repos) ? c.repos : [], isFullSnap = snapRepos.length >= fb.repos.length;
    const fbMap = new Map(fb.repos.map((r) => [r.repo_id, r]));
    const normSnapRepo = (r) => Object.assign({}, fbMap.get(r.repo_id) || {}, r, { unborn: Boolean(r.unborn), short_sha: String(r.short_sha || r.head_sha || "").slice(0, 7) });
    const repos = isFullSnap ? snapRepos.map(normSnapRepo) : fb.repos;
    return {
      repos,
      topologies: isFullSnap ? Object.assign({}, fb.topologies, pickObj(c.topology_by_repo, c.topologies)) : fb.topologies,
      branches: isFullSnap ? Object.assign({}, fb.branches, pickObj(c.branches_by_repo, c.branches)) : fb.branches,
      statuses: Object.assign({}, fb.statuses, pickObj(c.status_by_repo, c.statuses)),
      diffs: Object.assign({}, fb.diffs, pickObj(c.diffs_by_repo, c.diffs)),
    };
  }

  const matchRepo = (r, key) => [r.repo_id, r.project_id, r.name, r.project_name].some((v) => normSlug(v) === key);
  function pickRepo(fx, repoId) {
    const key = normSlug(repoId);
    return (!key || key === "all") ? (fx.repos[0] || null) : (fx.repos.find((r) => matchRepo(r, key)) || fx.repos[0] || null);
  }
  function getDemoGitRepos(projectId) {
    const fx = resolveFixtures(), key = normSlug(projectId);
    const list = !key || key === "all" ? fx.repos : fx.repos.filter((r) => matchRepo(r, key));
    return { ok: true, demo: true, project_id: projectId || "all", repos: cloneJson(list) };
  }
  function getDemoGitTopology(repoId, opts) {
    const fx = resolveFixtures(), repo = pickRepo(fx, repoId), rid = repo ? repo.repo_id : "agy-nexus-mcp";
    const raw = (fx.topologies && fx.topologies[rid]) || { lanes: [], branches: [], commits: [] }, o = opts && typeof opts === "object" ? opts : {};
    let commits = cloneJson(raw.commits || []);
    if (o.branch) commits = commits.filter((c) => c.branch === o.branch || (o.include_base !== false && c.lane <= 1));
    if (o.tier != null) commits = commits.filter((c) => Number(c.attribution_tier) === Number(o.tier));
    return { ok: true, demo: true, repo_id: rid, repo: cloneJson(repo), unborn: Boolean(raw.unborn || repo?.unborn), lanes: cloneJson(raw.lanes || []), branches: cloneJson(raw.branches || []), commits };
  }
  function getDemoGitBranches(repoId, opts) {
    const fx = resolveFixtures(), repo = pickRepo(fx, repoId), rid = repo ? repo.repo_id : "agy-nexus-mcp", pre = fx.branches && fx.branches[rid], topo = (fx.topologies && fx.topologies[rid]) || {};
    const payload = pre && Array.isArray(pre.branches) ? cloneJson(pre) : buildBranchRollups(repo, topo.branches || [], topo.commits || [], repo ? repo.default_branch : "develop"), o = opts && typeof opts === "object" ? opts : {};
    if (o.worktree_only) payload.branches = (payload.branches || []).filter((b) => Boolean(b.worktree_id));
    return Object.assign({ ok: true, demo: true, repo_id: rid, repo: cloneJson(repo), rollover_seam_steps: ROLLOVER_SEAM }, payload);
  }
  function getDemoGitStatus(repoId, worktreeId) {
    const fx = resolveFixtures(), repo = pickRepo(fx, repoId), rid = repo ? repo.repo_id : "agy-nexus-mcp", raw = (fx.statuses && fx.statuses[rid]) || {};
    const byWt = raw.by_worktree && typeof raw.by_worktree === "object" ? raw.by_worktree : raw, wtList = (repo && repo.worktrees) || [];
    const chosenWt = (worktreeId && byWt[worktreeId] ? worktreeId : (raw.worktree_id && byWt[raw.worktree_id] ? raw.worktree_id : Object.keys(byWt)[0])) || "";
    const files = cloneJson(Array.isArray(byWt[chosenWt]) ? byWt[chosenWt] : (Array.isArray(raw.files) ? raw.files : [])), staged = [], modified = [], untracked = [], conflicted = [];
    files.forEach((f) => { if (f.section === "staged") staged.push(f); else if (f.section === "modified") modified.push(f); else if (f.section === "untracked") untracked.push(f); else if (f.section === "conflicted") conflicted.push(f); });
    const wtMeta = wtList.find((w) => w.worktree_id === chosenWt) || wtList[0] || null;
    return {
      ok: true, demo: true, accessible: true, repo_id: rid, repo: cloneJson(repo), worktree_id: chosenWt, display_path: (wtMeta && wtMeta.path) || raw.display_path || "", worktree: cloneJson(wtMeta),
      staged, modified, untracked, conflicted, files, truncated: false,
      counts: { staged: staged.length, modified: modified.length, untracked: untracked.length, conflicted: conflicted.length, total: files.length, sensitive_redacted: files.filter((f) => f.is_sensitive).length, binary_files: files.filter((f) => f.is_binary).length },
    };
  }
  function paginateDiffText(text, off, maxLines, maxBytes) {
    const raw = String(text || "");
    if (!raw) return { diff_text: "", total_lines: 0, returned_lines: 0, byte_length: 0, truncated: false, next_offset_lines: null };
    const lines = raw.split(/\r?\n/), total = lines.length, slice = lines.slice(off, off + maxLines), out = [];
    let bytes = 0;
    for (let i = 0; i < slice.length; i += 1) {
      const ln = slice[i] + (off + i < total - 1 ? "\n" : "");
      if (bytes + ln.length > maxBytes && out.length > 0) break;
      out.push(ln); bytes += ln.length;
    }
    const diff_text = out.join(""), trunc = (off + out.length) < total;
    return { diff_text, total_lines: total, returned_lines: out.length, byte_length: bytes, truncated: trunc, next_offset_lines: trunc ? off + out.length : null };
  }
  const COMMIT_DIFF_SPECS = {
    a7713de: [false, 0, [["web/v9/v9_git_data.js", "added", 48, 0, false, 0, "@@ -0,0 +1,4 @@\n+/* Wave 1 Git Cockpit data normalizer (Maya Lin) */\n+export function normalizeTopologyGraph(topo) {\n+  return { commits: topo.commits || [], uncommitted_nodes: topo.uncommitted_nodes || [] };\n+}"], ["src/agy_nexus/git_topology.py", "modified", 14, 4, false, 0, "@@ -340,4 +340,6 @@ def scan_repo_topology(repo_root):\n     edges = []\n+    for n in uncommitted_nodes:\n+        edges.append({'from': n['node_id'], 'to': n['head_sha'], 'kind': 'uncommitted'})\n     return {'commits': commits, 'edges': edges}"]]],
    f20b84c1: [false, 0, [["web/v9/v9_git_wave.js", "modified", 48, 9, false, 0, "@@ -22,4 +22,7 @@ function renderWaveNode(node) {\n   const pct = Math.min(100, Math.round((Number(node.steps || 0) / 700) * 100));\n+  const cls = pct >= 100 ? 'rollover' : (pct >= 80 ? 'warn' : 'ok');\n+  return `<span class=\"budget-pill ${cls}\">${node.steps}/700</span>`;\n }"], ["web/v9/v9_git_wave.css", "modified", 28, 4, false, 0, "@@ -18,3 +18,6 @@\n .budget-pill { font-size: 11px; border-radius: 999px; }\n+.budget-pill.warn { color: var(--v9-amber); }\n+.budget-pill.rollover { color: var(--v9-rose); }"]]],
    c30e71a8: [false, 0, [["web/v9/v9_diff_pins.js", "modified", 62, 8, false, 0, "@@ -41,4 +41,8 @@ export function createCollabPin(anchor, author) {\n   // Devon Park (Tier 2 trailer attribution)\n+  return { anchor, author: author || 'Devon Park', handoff_id: 'agy-nexus-mcp-59', persisted: true };\n }"], ["src/agy_nexus/git_attribution.py", "modified", 34, 6, false, 0, "@@ -323,4 +323,6 @@ def _resolve_commit_attribution(c, ...):\n     if t_cid or t_hid:\n+        # Tier 2 collaborator trailer attribution\n         return _make_attr(2, 'git_trailers', 'collaborator_agent', False, eff_cid, t_hid)\n     return _make_attr(3, 'git_author', 'human', False)"]]],
    d40d44c9: [true, 1, [["web/v9/v9_demo_git.js", "modified", 86, 18, true, 1, "@@ -118,4 +118,6 @@ function buildAgyNexusDiffs() {\n-  const token = 'demo_raw_token';\n+  // Wave 1 fixture isolation (Maya Lin)\n+  const token = '[REDACTED_TOKEN]';\n   return { default_diff: { redacted: true, secrets_scrubbed: 1 } };"], ["web/v9/v9_demo_adapter.js", "modified", 56, 11, false, 0, "@@ -491,3 +491,5 @@\n const demoGitApi = {\n+  getDemoGitDiff: (rid, opts) => V9.DemoGit.getDemoGitDiff(rid, opts),\n };"]]],
    d40a11b4: [true, 1, [["src/agy_nexus/quota_telemetry.py", "modified", 120, 28, true, 1, "@@ -88,4 +88,6 @@ def calibrate_pool_rollover(sample):\n-    api_key = 'sk-live-raw-demo'\n+    api_key = '[REDACTED_API_KEY]'\n+    return {'seam_steps': 700, 'sample': sample}"], ["src/agy_nexus/git_attribution.py", "modified", 64, 14, false, 0, "@@ -109,3 +109,5 @@ def _scan_retired_manifests(brain_dir):\n+    # Match RETIRED.json final_commit_sha for Wave 1 Tier 1 attribution\n     return retired_cids, exact, prefix"]]],
    d40f91e2: [false, 0, [["web/demo_snapshot.js", "modified", 18, 6, false, 0, "@@ -1,3 +1,4 @@\n+// Refreshed v5.4.1 snapshot manifest (Maya Lin)\n window.DEMO_SNAPSHOT_META = { version: '5.4.1' };"], ["web/v9/v9_demo_git.js", "modified", 6, 2, false, 0, "@@ -62,2 +62,2 @@\n-  release_tag: 'v5.3.1'\n+  release_tag: 'v5.4.1'"]]],
    a10c532e: [false, 0, [["CHANGELOG.md", "modified", 26, 4, false, 0, "@@ -1,2 +1,5 @@\n+## v5.4.1 Showcase Baseline\n+- Git wave topology baseline tag"], ["pyproject.toml", "modified", 12, 7, false, 0, "@@ -3,2 +3,2 @@\n-version = \"5.3.1\"\n+version = \"5.4.1\""]]],
    q141c20e: [false, 0, [["tokens/surfaces.css", "modified", 46, 11, false, 0, "@@ -4,3 +4,5 @@ :root {\n   --surface-card: #141821;\n+  /* Devon Park surface contrast refinement */\n+  --surface-elevated: #1b2130;\n }"]]],
  };
  COMMIT_DIFF_SPECS.f20a31b7 = COMMIT_DIFF_SPECS.f20b84c1; COMMIT_DIFF_SPECS.c30a19d5 = COMMIT_DIFF_SPECS.c30e71a8; COMMIT_DIFF_SPECS.q140a11b = COMMIT_DIFF_SPECS.a10c532e;
  function buildCommitDiffPayload(fx, rid, reqCommit) {
    const key = Object.keys(COMMIT_DIFF_SPECS).find((k) => k === reqCommit || (reqCommit.length >= 6 && k.startsWith(reqCommit)) || reqCommit.startsWith(k)), spec = key ? COMMIT_DIFF_SPECS[key] : null;
    if (spec) {
      const files = spec[2].map(([p, status, added, deleted, redacted, scrubbed, body]) => ({ path: p, status, added, deleted, is_sensitive: false, is_binary: false, diffable: true, redacted, secrets_scrubbed: scrubbed, diff_text: `diff --git a/${p} b/${p}\n--- a/${p}\n+++ b/${p}\n${body}` }));
      return { diff_text: files.map((f) => f.diff_text).join("\n"), files, redacted: spec[0], redaction_reason: "", is_binary: false, secrets_scrubbed: spec[1] };
    }
    const meta = ((fx.topologies?.[rid]?.commits) || []).find((c) => c.sha === reqCommit || c.short_sha === reqCommit) || {}, fPath = meta.branch && meta.branch !== "main" ? `src/${normSlug(meta.branch)}.js` : "README.md", author = meta.author_name || meta.author?.name || "Maya Lin";
    const dText = `diff --git a/${fPath} b/${fPath}\n--- a/${fPath}\n+++ b/${fPath}\n@@ -1,2 +1,4 @@\n+// ${meta.subject || "Commit snapshot"} (${author})\n+export const commitSha = "${reqCommit}";`;
    return { diff_text: dText, files: [{ path: fPath, status: "modified", added: Number(meta.added || 2), deleted: Number(meta.deleted || 0), is_sensitive: false, is_binary: false, diffable: true, redacted: false, secrets_scrubbed: 0, diff_text: dText }], redacted: false, redaction_reason: "", is_binary: false, secrets_scrubbed: 0 };
  }
  function getDemoGitDiff(repoId, opts) {
    const fx = resolveFixtures(), repo = pickRepo(fx, repoId), rid = repo ? repo.repo_id : "agy-nexus-mcp";
    const bundle = (fx.diffs && fx.diffs[rid]) || { default_diff: { diff_text: "", files: [], secrets_scrubbed: 0, is_binary: false, redacted: false, redaction_reason: "" }, by_path: {} };
    const o = opts && typeof opts === "object" ? opts : {}, reqPath = String(o.path || o.file_path || "").trim(), reqCommit = String(o.commit || o.commit_sha || o.sha || "").trim();
    const effScope = String(o.scope || (reqCommit ? "commit" : "unstaged")).trim().toLowerCase(), reqWt = String(o.worktree || o.worktree_id || ((repo && repo.worktrees && repo.worktrees[0] && repo.worktrees[0].worktree_id) || "")).trim();
    const wtMeta = ((repo && repo.worktrees) || []).find((w) => w.worktree_id === reqWt) || (repo && repo.worktrees && repo.worktrees[0]) || null;
    const off = Math.max(0, Number(o.offset_lines || 0)), maxL = Math.max(20, Math.min(Number(o.max_lines || 300), 800)), maxB = Math.max(1024, Math.min(Number(o.max_bytes || 32768), 65536));
    let src = null;
    if ((effScope === "commit" || reqCommit) && reqCommit) {
      const cPayload = (bundle.by_commit && bundle.by_commit[reqCommit]) ? cloneJson(bundle.by_commit[reqCommit]) : buildCommitDiffPayload(fx, rid, reqCommit);
      if (reqPath) { const hit = (cPayload.files || []).find((f) => f.path === reqPath); if (hit) src = Object.assign({}, cPayload, { files: [hit], diff_text: hit.diff_text || cPayload.diff_text, redacted: Boolean(hit.redacted), secrets_scrubbed: Number(hit.secrets_scrubbed || 0) }); }
      else src = cPayload;
    }
    if (!src && reqPath && bundle.by_path && bundle.by_path[reqPath]) src = cloneJson(bundle.by_path[reqPath]);
    if (!src && reqPath && /(^|\/)\.env(\.|$)|\.(pem|key)$/i.test(reqPath)) src = { diff_text: "", secrets_scrubbed: 0, is_binary: false, redacted: true, is_sensitive: true, diffable: false, redaction_reason: "sensitive_filename", files: [{ path: reqPath, status: "untracked", added: 0, deleted: 0, is_binary: false, is_sensitive: true, redacted: true, diffable: false, redaction_reason: "sensitive_filename", diff_text: "" }] };
    if (!src && reqPath && /\.(png|jpg|jpeg|webp|gif|ico)$/i.test(reqPath)) src = { diff_text: "", secrets_scrubbed: 0, is_binary: true, redacted: false, redaction_reason: "", diffable: false, files: [{ path: reqPath, status: "modified", added: 0, deleted: 0, is_binary: true, is_sensitive: false, redacted: false, diffable: false, diff_text: "" }] };
    if (!src && effScope === "staged" && !reqPath && bundle.by_path && bundle.by_path["web/v9/v9_git_wave.js"]) src = cloneJson(bundle.by_path["web/v9/v9_git_wave.js"]);
    if (!src) src = cloneJson(bundle.default_diff || {});
    const paged = paginateDiffText(src.diff_text, off, maxL, maxB);
    const out = Object.assign({ ok: true, demo: true, accessible: true, repo_id: rid, scope: effScope, path: reqPath, commit: reqCommit, base: String(o.base || ""), worktree_id: reqWt, display_path: (wtMeta && wtMeta.path) || "", redacted: Boolean(src.redacted), redaction_reason: src.redaction_reason || "", is_binary: Boolean(src.is_binary), files: src.files || [], offset_lines: off, max_lines: maxL, max_bytes: maxB, secrets_scrubbed: Number(src.secrets_scrubbed || 0) }, paged);
    if (src.is_sensitive) out.is_sensitive = true; if (src.diffable === false) out.diffable = false;
    return out;
  }
  function summaryFromRepo(repo) {
    return {
      available: repo.available !== false, unborn: Boolean(repo.unborn), repo_id: repo.repo_id || "", repo_slug: repo.repo_slug || repo.repo_id || "",
      default_branch: repo.default_branch || "main", active_branch: repo.active_branch || repo.default_branch || "main",
      dirty_count: Number(repo.dirty_count || 0), staged_count: Number(repo.staged_count || 0), modified_count: Number(repo.modified_count || 0), untracked_count: Number(repo.untracked_count || 0),
      additions: Number(repo.additions || 0), deletions: Number(repo.deletions || 0), branch_count: Number(repo.branch_count || 1), worktree_count: Number(repo.worktree_count || 1),
      ahead: Number(repo.ahead != null ? repo.ahead : (repo.ahead_count || 0)), behind: Number(repo.behind != null ? repo.behind : (repo.behind_count || 0)),
      active_sessions_count: Number(repo.active_sessions_count != null ? repo.active_sessions_count : (repo.active_git_sessions_count || 0)),
      head_sha: repo.head_sha || "", short_sha: String(repo.short_sha || repo.head_sha || "").slice(0, 7), head_at: repo.head_at || "", branch_chips: cloneJson(repo.branch_chips || []),
    };
  }
  const MERGE_KEYS = ["dirty_count", "staged_count", "modified_count", "untracked_count", "additions", "deletions", "branch_count", "worktree_count", "ahead", "behind", "active_sessions_count"];
  function mergeGitSummaries(summaries) {
    const avail = (summaries || []).filter((s) => s && typeof s === "object" && s.available !== false);
    const out = { available: avail.length > 0, repo_count: 0, dirty_repo_count: 0, active_repo_count: 0, head_at: "", active_branches: [] };
    MERGE_KEYS.forEach((k) => { out[k] = 0; });
    avail.forEach((s) => {
      const rc = Number(s.repo_count || 0), isRollup = rc > 1 || ("repo_count" in s && "dirty_repo_count" in s && rc > 0);
      out.repo_count += rc > 0 ? rc : 1;
      out.dirty_repo_count += isRollup ? Number(s.dirty_repo_count || 0) : (Number(s.dirty_count || 0) > 0 ? 1 : 0);
      out.active_repo_count += isRollup ? Number(s.active_repo_count ?? s.dirty_repo_count ?? 0) : (Number(s.dirty_count || 0) > 0 || Number(s.active_sessions_count || 0) > 0 ? 1 : 0);
      MERGE_KEYS.forEach((k) => { out[k] += Number(s[k] || 0); });
      if (String(s.head_at || "") > out.head_at) out.head_at = String(s.head_at || "");
      if (s.active_branch && s.repo_id) out.active_branches.push({ repo_id: s.repo_id, branch: s.active_branch });
    });
    return out;
  }
  function decorateHierarchyWithGit(projectHierarchy, projectScope) {
    if (!projectHierarchy || typeof projectHierarchy !== "object") return projectHierarchy;
    const fx = resolveFixtures(), seen = [], seenKeys = new Set(), seenRepoKeys = new Set();
    const recordSeen = (s, p) => {
      if (!s || typeof s !== "object") return;
      const pid = p && !String(p.project_id || "").startsWith("ws:") ? p.project_id : "";
      const k = normSlug(s.repo_id || s.repo_slug || (p && (p.repo_slug || p.slug || pid || p.project_name || p.project_id)) || "");
      if (k && seenKeys.has(k)) return;
      if (k) seenKeys.add(k);
      [s.repo_id, s.repo_slug, p && p.slug, p && p.repo_slug, pid, p && p.project_name].map(normSlug).filter(Boolean).forEach((ak) => seenRepoKeys.add(ak));
      seen.push(s);
    };
    const attachProj = (p) => {
      if (!p || typeof p !== "object") return;
      if (!p.git_summary) {
        const keys = [p.slug, p.repo_slug, p.project_id, p.project_name].map(normSlug).filter(Boolean);
        const repo = fx.repos.find((r) => keys.some((k) => matchRepo(r, k)));
        if (repo) p.git_summary = summaryFromRepo(repo);
      }
      if (p.git_summary) recordSeen(p.git_summary, p);
    };
    ["top_projects", "idle_projects", "projects"].forEach((k) => { if (Array.isArray(projectHierarchy[k])) projectHierarchy[k].forEach(attachProj); });
    const op = projectHierarchy.other_projects;
    if (Array.isArray(op)) op.forEach(attachProj);
    else if (op && typeof op === "object" && Array.isArray(op.projects)) { op.projects.forEach(attachProj); if (!op.git_summary) op.git_summary = mergeGitSummaries(op.projects.map((p) => p && p.git_summary)); }
    if (!projectHierarchy.git_rollup) {
      const regRepos = fx.repos.filter((r) => r && r.is_registered !== false && !String(r.project_id || "").startsWith("ws:"));
      regRepos.forEach((r) => {
        const keys = [r.repo_id, r.repo_slug, r.slug, r.project_id, r.name, r.project_name].map(normSlug).filter(Boolean);
        if (!keys.some((k) => seenRepoKeys.has(k))) recordSeen(summaryFromRepo(r), r);
      });
      projectHierarchy.git_rollup = mergeGitSummaries(seen);
    }
    const rollup = projectHierarchy.git_rollup;
    [projectScope, projectHierarchy.project_scope].forEach((sc) => {
      if (!sc || typeof sc !== "object") return;
      attachProj(sc);
      if (!sc.git_summary && (sc.is_rollup || normSlug(sc.project_id) === "all")) sc.git_summary = cloneJson(rollup);
    });
    return projectHierarchy;
  }
  V9.DemoGit = { getDemoGitRepos, getDemoGitTopology, getDemoGitBranches, getDemoGitStatus, getDemoGitDiff, decorateHierarchyWithGit };
})();

