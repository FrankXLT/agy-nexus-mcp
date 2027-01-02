/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 — Offline & Static Showcase Session Bucket + Markdown Docs Helper */
(() => {
  const V9 = window.AgyV9;

  const DEMO_THUMBS_TUPLES = [
    ["demo_thumb_desktop.png", "desktop_analytics_1440x900.png", "desktop", 1440, 900],
    ["demo_thumb_workspace.png", "workspace_split_reader.png", "desktop", 1440, 900],
    ["demo_thumb_foldable.png", "foldable_unfolded_820x1080.png", "foldable", 820, 1080],
    ["demo_thumb_mobile.png", "mobile_viewport_390x844.png", "mobile", 390, 844],
  ];

  function assetUrl(rel) {
    if (V9 && typeof V9.toAssetUrl === "function") return V9.toAssetUrl(rel);
    const clean = String(rel || "").replace(/^\.?\/+/, "").replace(/^web\/+/, "");
    return `/web/${clean}`;
  }

  function findSessionInTree(tree, sessionId) {
    for (const proj of (tree && tree.projects) || []) {
      for (const s of proj.sessions || []) {
        if (s.conversation_id === sessionId) return { proj, session: s };
      }
    }
    return null;
  }

  function buildFallbackVisuals(cid, capCount) {
    const showCount = capCount > 0 ? Math.min(DEMO_THUMBS_TUPLES.length, capCount) : 0;
    return DEMO_THUMBS_TUPLES.slice(0, showCount).map((row) => ({
      name: row[1],
      scope: `demo-${cid}`,
      rel_path: row[1],
      category: row[2],
      size: 64000,
      width: row[3],
      height: row[4],
      signed_url: assetUrl(row[0]),
    }));
  }

  function mapVisualItem(it, cid) {
    const rel = it.asset_rel || it.signed_url || "demo_thumb_desktop.png";
    return Object.assign({}, it, {
      scope: it.scope || `demo-${cid}`,
      signed_url: assetUrl(rel),
    });
  }

  async function getDemoSessionBucket(sessionId, tree) {
    const hit = findSessionInTree(tree, sessionId);
    const sess = hit ? hit.session : null;
    const proj = hit ? hit.proj : null;
    const cid = (sess && sess.conversation_id) || sessionId || "demo-session";
    const snap = window.DEMO_SNAPSHOT || {};
    const bundled = snap.demo_sessions && snap.demo_sessions[cid];

    const capCount = sess ? Number(sess.capture_count || 0) : 0;
    const visual_artifacts = bundled && Array.isArray(bundled.visual_artifacts) && bundled.visual_artifacts.length
      ? bundled.visual_artifacts.map((it) => mapVisualItem(it, cid))
      : buildFallbackVisuals(cid, capCount);

    const repo_visual_assets = bundled && Array.isArray(bundled.repo_visual_assets) && bundled.repo_visual_assets.length
      ? bundled.repo_visual_assets.map((it) => mapVisualItem(it, cid))
      : [{
          name: "code-health-watchlist.png",
          scope: "repo-demo",
          rel_path: "docs/assets/code-health-watchlist.png",
          category: "repo_asset",
          size: 51200,
          width: 960,
          height: 600,
          signed_url: assetUrl("demo_thumb_health.png"),
        }];

    const artifacts = bundled && Array.isArray(bundled.artifacts) && bundled.artifacts.length
      ? bundled.artifacts.map((a) => Object.assign({}, a))
      : [{ name: "session-summary.md", rel_path: "session-summary.md", size: 220, type: "artifact" }];

    return {
      ok: true,
      conversation_id: cid,
      title: (sess && sess.title) || (proj && proj.project_name) || cid.slice(0, 8),
      project_id: (proj && proj.project_id) || "",
      project_name: (proj && proj.project_name) || "Demo Project",
      repo_slug: (bundled && bundled.repo_slug) || (proj && proj.project_id) || "agy-nexus-mcp",
      rollover: {
        posture: (sess && sess.rollover_posture) || "FRESH",
        reason: sess ? `${sess.step_count || 0} steps · ${sess.relative_age || "snapshot"}` : "snapshot",
        should_rollover: false,
      },
      artifacts,
      uploads: bundled && Array.isArray(bundled.uploads) ? bundled.uploads.map((u) => Object.assign({}, u)) : [],
      visual_artifacts,
      repo_visual_assets,
    };
  }

  function rewriteShowcaseImageLinks(mdText) {
    return String(mdText || "").replace(/(?:\/web\/|\.\/)(demo_thumb_[a-z0-9_]+\.png)/g, (_m, fname) => assetUrl(fname));
  }

  async function getDemoDocFile(relPath, bucket) {
    const cid = (bucket && bucket.conversation_id) || "";
    const snap = window.DEMO_SNAPSHOT || {};
    const bundled = cid && snap.demo_sessions ? snap.demo_sessions[cid] : null;
    const files = (bundled && bundled.files) || {};
    let chosenPath = String(relPath || "").trim();
    if (!chosenPath || !Object.prototype.hasOwnProperty.call(files, chosenPath)) {
      const base = chosenPath.split("/").pop();
      const alt = Object.keys(files).find((k) => k === base || k.endsWith(`/${base}`));
      chosenPath = alt || Object.keys(files)[0] || chosenPath || "session-summary.md";
    }
    if (Object.prototype.hasOwnProperty.call(files, chosenPath)) {
      const md = rewriteShowcaseImageLinks(files[chosenPath]);
      return { ok: true, rel_path: chosenPath, content: md, raw_content: md, size: md.length };
    }
    const title = (bucket && bucket.title) || "Showcase Session";
    const repo = (bucket && bucket.repo_slug) || (bucket && bucket.project_name) || "workspace";
    const reason = (bucket && bucket.rollover && bucket.rollover.reason) || "snapshot";
    const md = [
      `# ${title}`,
      "",
      `- **Repository**: \`${repo}\``,
      `- **Session Status**: ${reason}`,
      `- **Artifact Preview**: Select one of the top-listed bundled showcase sessions in the tree for full multi-tab \`task.md\`, \`implementation_plan.md\`, and \`walkthrough.md\` artifacts.`,
      "",
      "> Read-only depersonalized showcase — unlock a live workstation to browse full filesystem artifacts.",
      "",
    ].join("\n");
    return { ok: true, rel_path: relPath || "session-summary.md", content: md, raw_content: md, size: md.length };
  }

  function scrubNoteCopy(text) {
    if (typeof text !== "string" || !text) return text;
    return text
      .replace(/\brelay\s+room\b/gi, "Project Notes")
      .replace(/\brelay\b/gi, (m) => (m[0] === "R" ? "Note" : "note"));
  }

  const normalizeTagToken = (val) => String(val || "").trim().toLowerCase().replace(/^group:/, "").replace(/^@/, "");
  const cloneGroupEntry = (g) => (g && typeof g === "object" ? JSON.parse(JSON.stringify(g)) : g);

  function matchesNoteScope(note, scopeClean) {
    if (!scopeClean || scopeClean === "all") return true;
    if (!note || typeof note !== "object") return false;
    const msgScope = String(note.scope || "").trim().toLowerCase();
    if (scopeClean === "gemini") {
      return Boolean(note.is_gemini_request) || msgScope === "gemini"
        || (Array.isArray(note.target_project_ids) && note.target_project_ids.some((id) => String(id).toLowerCase() === "gemini"))
        || (Array.isArray(note.target_tags) && note.target_tags.some((t) => String(t).toLowerCase() === "@gemini"));
    }
    if (scopeClean === "group") return msgScope === "group" || msgScope === "oaw";
    if (scopeClean === "directed") return msgScope === "directed";
    const bare = normalizeTagToken(scopeClean);
    const tag = `@${bare}`;
    if (bare && (normalizeTagToken(note.group_tag) === bare
      || (Array.isArray(note.group_tags) && note.group_tags.some((g) => normalizeTagToken(g) === bare))
      || (bare === "oaw" && msgScope === "oaw"))) {
      return true;
    }
    const senderPid = String(note.sender_project_id || "").toLowerCase();
    return (note.target_project_ids || []).some((id) => { const v = String(id).toLowerCase(); return v === scopeClean || v === bare; })
      || (note.target_tags || []).some((t) => String(t).toLowerCase() === tag)
      || String(note.sender_slug || "").toLowerCase() === bare
      || senderPid === scopeClean || senderPid === bare
      || String(note.sender_tag || "").toLowerCase() === tag;
  }

  function getDemoWorkspaceNotesBundle(opts) {
    const o = opts && typeof opts === "object" ? opts : {};
    const snapRoot = window.DEMO_SNAPSHOT && typeof window.DEMO_SNAPSHOT === "object" ? window.DEMO_SNAPSHOT : null;
    const raw = snapRoot && (snapRoot.workspace_notes || snapRoot.relay_room);
    if (!raw || typeof raw !== "object") {
      const topGroups = snapRoot && Array.isArray(snapRoot.groups) ? snapRoot.groups.map(cloneGroupEntry) : [];
      return {
        ok: true, locked: false, demo: true,
        counts: { active_30d_count: 0, unread_count: 0, directed_count: 0, stale_count: 0, superseded_count: 0, active_projects_count: 0 },
        project_statuses: [], groups: topGroups, messages: [],
      };
    }
    const bundle = JSON.parse(JSON.stringify(raw));
    if (bundle.locked === true) {
      return {
        ok: bundle.ok !== false, locked: true, demo: bundle.demo !== false,
        counts: bundle.counts && typeof bundle.counts === "object" ? bundle.counts : {},
      };
    }
    const scopeClean = String(o.scope || "all").trim().toLowerCase() || "all";
    const unreadOnly = Boolean(o.unread_only), includeSuperseded = Boolean(o.include_superseded);
    if (Array.isArray(bundle.project_statuses)) {
      bundle.project_statuses.forEach((st) => {
        if (!st || typeof st !== "object") return;
        if (typeof st.working_on_now === "string") st.working_on_now = scrubNoteCopy(st.working_on_now);
        if (typeof st.up_next === "string") st.up_next = scrubNoteCopy(st.up_next);
      });
    }
    const srcGroups = Array.isArray(bundle.groups) ? bundle.groups : (snapRoot && Array.isArray(snapRoot.groups) ? snapRoot.groups : null);
    bundle.groups = Array.isArray(srcGroups) ? srcGroups.map(cloneGroupEntry) : [];
    const msgs = Array.isArray(bundle.messages) ? bundle.messages : [];
    bundle.messages = msgs.filter((msg) => {
      if (!msg || msg.retracted) return false;
      if (!includeSuperseded && msg.superseded_by) return false;
      if (!matchesNoteScope(msg, scopeClean)) return false;
      if (unreadOnly) {
        const unseen = Number((msg.counts && msg.counts.unseen) || 0);
        if (unseen <= 0 && msg.my_status !== "unseen") return false;
      }
      return true;
    }).map((msg) => {
      if (typeof msg.summary === "string") msg.summary = scrubNoteCopy(msg.summary);
      if (typeof msg.what_and_why === "string") msg.what_and_why = scrubNoteCopy(msg.what_and_why);
      return msg;
    });
    return bundle;
  }

  function getDemoHandoffDetail(ticket) {
    const t = ticket && typeof ticket === "object" ? ticket : {};
    const hid = String(t.handoff_id || t.ticket_id || t.id || "demo-01").trim();
    const title = String(t.title || hid).trim();
    const proj = String(t.project_name || t.repo_slug || t.project_id || "Showcase Project").trim();
    const status = String(t.status || "STAGED").trim().toUpperCase();
    const mode = String(t.execution_mode || "plan").trim().toLowerCase();
    const hMode = String(t.handoff_mode || "feature_update").trim().toLowerCase();
    const sid = String(t.claimed_by_conversation_id || t.target_conversation_id || t.conversation_id || t.session_id || "").trim();
    const wfs = Array.isArray(t.workflow_ids) && t.workflow_ids.length ? t.workflow_ids : ["WF-02", "WF-03"];
    const summary = String(t.summary || t.notes || t.wave_label || "").trim();
    const user_goal_and_why = [
      `- Advance **${title}** for **${proj}** (\`${hid}\`) inside a bounded execution wave.`,
      summary ? `- Scope note: ${summary}` : "- Preserve existing modular line budgets (`<= 500L` per module) and cross-theme parity before staging.",
    ].join("\n");
    const what_user_sees = [
      "- Clean two-line flush hairline inbox rows paired with a non-blocking right-edge Reader drawer on `860px` and `1440px` (`100dvh` sheet on `390px` mobile).",
      "- Action buttons remain neutral monochrome (`Copy Run Prompt`, `Copy Brief`, `Open Docs`) with quiet workflow references anchored below.",
    ].join("\n");
    const brief_markdown = `## User Goal & Why\n\n${user_goal_and_why}\n\n## What the User Sees, Taps & Expects\n\n${what_user_sees}`;
    const run_prompt = `Continue handoff ${hid}: ${title}\nProject: ${proj} | Status: ${status}\n\n${summary || `Review Goal & Why and verification gates for ${hid}.`}`;
    const launch_card = {
      model: mode === "fast" ? "Gemini 4 Hydrogen" : "Gemini 4 Carbon",
      effort: mode === "fast" ? "medium" : "high",
      execution_mode: mode,
      handoff_mode: hMode,
      pool: "Gemini IDE Pool",
      session_mode: sid ? `Resume session ${sid.slice(0, 8)}` : "Open a New IDE Chat",
      worktree_mode: "Keep Worktree OFF",
      headline: mode === "fast" ? "Fast surgical execution path" : "Plan mode with Dual-Review gate",
      reason: "Routes everyday implementation to Hydrogen/Flash on 20x Google pool while preserving weekly headroom.",
    };
    return {
      ok: true, handoff_id: hid, title, status, project_name: proj, conversation_id: sid,
      execution_mode: mode, handoff_mode: hMode, workflow_ids: wfs, launch_card,
      user_goal_and_why, what_user_sees, brief_markdown, run_prompt, has_docs: true,
    };
  }

  V9.DemoDocs = { DEMO_THUMBS_TUPLES, getDemoSessionBucket, getDemoDocFile, getDemoWorkspaceNotesBundle, getDemoHandoffDetail };
})();
