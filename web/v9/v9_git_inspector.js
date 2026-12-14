/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 -- Git Wave Inspector: Attribution, Phase Effort, File Tree & 4-Theme Diff Reader */
((global) => {
  "use strict";
  const root = global && global.window ? global.window : global;
  const V9 = (root.AgyV9 = root.AgyV9 || root.V9 || {});
  if (!root.V9) root.V9 = V9;

  const ROLLOVER_SEAM = 700, DEFAULT_FILE_LIMIT = 10;
  const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  const GENERATED_FILE_RE = /(?:^|\/)(?:demo_snapshot\.js|bundle_manifest\.json|.*(?:\.min\.(?:js|css)|_bundle\.\w+|\.map))$|\/dist\//i;
  const RAW_GIT_HDR_RE = /^(diff --(?:git|cc|combined) |index |--- |\+\+\+ |new file mode |deleted file mode |old mode |new mode |similarity index |rename from |rename to )/;
  const expandedFileLimits = new Map(), expandedGenKeys = new Set();
  let activeKeyHandler = null, docKeyListener = null, wrapLinesPref = false;

  const fmtNum = (n) => (typeof V9.fmtNum === "function" ? V9.fmtNum(n) : String(Math.round(Number(n || 0))));
  const int0 = (v) => Math.max(0, Math.round(Number(v || 0)));
  const MODEL_SHORT_MAP = { carbon: "Carbon 4", neon: "Neon 4", argon: "Argon 4", hydrogen: "Hydrogen 4", flash_3_8: "Flash 3.8", claude_opus_5_5: "Opus 5.5", claude_sonnet_5_5: "Sonnet 5.5", gpt_oss_120b: "GPT-OSS 120B" };
  const STATUS_BADGE_MAP = { added: "A", a: "A", staged: "A", deleted: "D", d: "D", renamed: "R", r: "R", untracked: "U", u: "U", "??": "U", conflicted: "C", c: "C", uu: "C", modified: "M", m: "M" };

  function fmtTok(val) {
    if (typeof V9.fmtTok === "function") return V9.fmtTok(val);
    const n = Number(val || 0);
    if (!Number.isFinite(n) || n === 0) return "0";
    if (Math.abs(n) >= 1e9) return `${(n / 1e9).toFixed(2).replace(/\.00$/, "")}B`;
    return Math.abs(n) >= 1e6 ? `${(n / 1e6).toFixed(1).replace(/\.0$/, "")}M` : (Math.abs(n) >= 1e3 ? `${(n / 1e3).toFixed(1).replace(/\.0$/, "")}K` : String(Math.round(n)));
  }

  function el(tag, cls, text, attrs) {
    const node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text != null) node.textContent = String(text);
    if (attrs && typeof attrs === "object") Object.keys(attrs).forEach((k) => { if (attrs[k] !== undefined && attrs[k] !== null) node.setAttribute(k, String(attrs[k])); });
    return node;
  }
  const btnEl = (cls, text, attrs, fn) => { const b = el("button", cls, text, Object.assign({ type: "button" }, attrs || {})); if (fn) b.addEventListener("click", fn); return b; };

  function clearEl(node) {
    if (!node) return;
    if (typeof node.replaceChildren === "function") node.replaceChildren();
    else while (node.firstChild) node.removeChild(node.firstChild);
  }

  function localFormatRelativeAge(ts) {
    if (ts == null || ts === "") return "";
    let ms = 0;
    if (typeof ts === "number") ms = Number.isFinite(ts) && ts > 0 ? (ts < 1e11 ? ts * 1000 : ts) : 0;
    else if (ts instanceof Date) ms = Number.isFinite(ts.getTime()) ? ts.getTime() : 0;
    else { const s = String(ts).trim(); ms = /^\d+(?:\.\d+)?$/.test(s) ? (Number(s) < 1e11 ? Number(s) * 1000 : Number(s)) : Date.parse(s); }
    if (!Number.isFinite(ms) || ms <= 0) return "";
    const sec = Math.floor((Date.now() - ms) / 1000);
    if (sec > -60 && sec < 60) return "just now";
    if (sec >= 60 && sec < 3600) return `${Math.floor(sec / 60)}m ago`;
    if (sec >= 3600 && sec < 86400) return `${Math.floor(sec / 3600)}h ago`;
    if (sec >= 86400 && sec < 604800) return `${Math.floor(sec / 86400)}d ago`;
    const d = new Date(ms);
    return `${MONTHS[d.getMonth()]} ${d.getDate()}`;
  }

  const formatRelativeAge = (ts) => (typeof V9.GitGraph?.formatRelativeAge === "function" ? V9.GitGraph.formatRelativeAge(ts) : localFormatRelativeAge(ts));

  function copySessionId(sid) {
    if (!sid) return;
    if (typeof V9.copyText === "function") V9.copyText(sid, "Copied Session ID");
    else root.navigator?.clipboard?.writeText?.(sid);
  }

  const isWorkingTipSelection = (selection) => Boolean(selection?.kind === "uncommitted" || selection?.node?.kind === "uncommitted_tip" || selection?.node?.is_working_tip);

  function resolveNodeStatus(selection, sessionEffort, model, isWorkingTip) {
    const node = selection?.node || {}, attr = node.attribution || {};
    const raw = String(sessionEffort?.status || attr.status || node.status || "").trim().toUpperCase();
    if (raw) return raw;
    if (isWorkingTip) {
      const cnt = model?.status?.counts || {};
      if (Number(cnt.staged || 0) > 0 && !Number(cnt.modified || 0) && !Number(cnt.untracked || 0) && !Number(cnt.conflicted || 0)) return "STAGED";
      return (node.is_dirty || Number(cnt.total || 0) > 0) ? "IN_WORK" : "IDLE";
    }
    return String(attr.conversation_id || node.session_id || "").trim() ? "COMPLETED" : "";
  }

  function shortModelLabel(obj, fallback) {
    if (!obj || typeof obj !== "object") return fallback;
    const rawKey = String(obj.dominant_model || obj.model_key || "").trim();
    const rawLbl = String(obj.dominant_model_label || obj.model_label || rawKey).trim();
    if (!rawKey && !rawLbl) return fallback;
    const norm = (typeof V9.UiShared?.normalizeModelLabel === "function" ? V9.UiShared.normalizeModelLabel(rawLbl) : "") || rawLbl;
    const g4 = /^Gemini\s+4\s+([A-Za-z]+)/i.exec(norm), gf = /^Gemini\s+([\d.]+)\s+Flash/i.exec(norm), cl = /^Claude\s+(Opus|Sonnet|Haiku)\s+([\d.]+)/i.exec(norm);
    if (g4) return `${g4[1]} 4`;
    if (gf) return `Flash ${gf[1]}`;
    if (cl) return `${cl[1]} ${cl[2]}`;
    return MODEL_SHORT_MAP[rawKey.toLowerCase().replace(/-/g, "_")] || norm || rawLbl || rawKey || fallback;
  }

  function formatPoolSplitText(split) {
    const s = split && typeof split === "object" ? split : {};
    let g = Math.max(0, Number(s.google_pct ?? s.gemini_pct ?? 0)) || 0;
    let p = Math.max(0, Number(s.partner_pct ?? 0)) || 0;
    let a = Math.max(0, Number(s.hosted_pct ?? s.api_pct ?? s.direct_api_pct ?? 0)) || 0;
    if (g + p + a <= 0) {
      const gt = Math.max(0, Number(s.google_tokens ?? s.google_steps ?? s.google_usd ?? s.google ?? 0)) || 0;
      const pt = Math.max(0, Number(s.partner_tokens ?? s.partner_steps ?? s.partner_usd ?? s.partner ?? 0)) || 0;
      const at = Math.max(0, Number(s.api_tokens ?? s.hosted_tokens ?? s.api_steps ?? s.api_usd ?? s.api ?? 0)) || 0;
      const sumT = gt + pt + at;
      if (sumT > 0) { g = (gt / sumT) * 100; p = (pt / sumT) * 100; a = (at / sumT) * 100; }
    }
    const tot = g + p + a;
    if (tot <= 0) return "Gemini 0% \u00b7 Partner 0% \u00b7 API 0%";
    const raw = [g, p, a].map((v) => (v / tot) * 100), floored = raw.map((v) => Math.floor(v));
    let rem = 100 - floored.reduce((acc, v) => acc + v, 0);
    raw.map((v, i) => [v - floored[i], i]).sort((x, y) => y[0] - x[0]).forEach(([, i]) => { if (rem > 0) { floored[i] += 1; rem -= 1; } });
    return `Gemini ${floored[0]}% \u00b7 Partner ${floored[1]}% \u00b7 API ${floored[2]}%`;
  }

  function resolveSessionEffort(model, selection) {
    const node = selection?.node || {}, attr = node.attribution || {}, sid = String(attr.conversation_id || node.session_id || "").trim();
    if (!sid && !attr.effort) return null;
    const brSess = sid ? (selection?.branch?.sessions || []).find((s) => s.conversation_id === sid) : null;
    const modSess = sid ? (model?.sessions || []).find((s) => s.conversation_id === sid) : null;
    const base = Object.assign({}, modSess || {}, brSess || {}, attr.effort || {});
    const pick = (k, fb) => (node[k] !== undefined && node[k] !== null && node[k] !== "" ? node[k] : (base[k] !== undefined ? base[k] : fb));
    const numAdd = Number(node.numstat?.added || 0), numDel = Number(node.numstat?.deleted || 0), hasNum = (numAdd + numDel) > 0;
    return {
      steps: Number(pick("steps", 0)), context_budget: node.context_budget || base.context_budget || null,
      tool_calls: Number(pick("tool_calls", 0)), tokens: Number(pick("tokens", 0)), cache_hit_pct: Number(pick("cache_hit_pct", 0)),
      dominant_model: pick("dominant_model", ""), dominant_model_label: pick("dominant_model_label", pick("dominant_model", "")),
      quota_pool_split: node.quota_pool_split || attr.quota_pool_split || base.quota_pool_split || node.pool_breakdown || base.pool_breakdown || null,
      authored_added: Number(node.authored_added ?? node.added ?? (hasNum ? numAdd : null) ?? base.authored_added ?? base.added ?? 0),
      authored_deleted: Number(node.authored_deleted ?? node.deleted ?? (hasNum ? numDel : null) ?? base.authored_deleted ?? base.deleted ?? 0),
      commits: base.commits ?? (isWorkingTipSelection(selection) ? 0 : 1), status: String(node.status || attr.status || base.status || ""),
    };
  }

  function renderHeader(selection, opts, sessionEffort) {
    const node = selection.node || {}, attr = node.attribution || {}, isWorkingTip = isWorkingTipSelection(selection);
    const sid = String(attr.conversation_id || node.session_id || "").trim(), author = node.author || attr.author || {};
    const head = el("div", "v9-git-insp-head"), topRow = el("div", "v9-git-insp-top-row"), headLeft = el("div", "v9-git-insp-head-left");
    const waveLabel = String(attr.wave_label || node.wave_label || "").trim();
    const subject = String(node.subject || String(node.message || "").split("\n")[0] || "").trim();
    const attrTitle = String(attr.title || node.title || node.label || selection.branch_name || (isWorkingTip ? "Working Tree" : "")).trim();
    const shortSha = isWorkingTip ? "working" : String(node.short_sha || String(node.sha || "").slice(0, 8)).trim();
    const st = resolveNodeStatus(selection, sessionEffort, opts.model, isWorkingTip);
    if (st) headLeft.appendChild(el("span", "v9-git-status-badge", st, { "data-status": st }));
    headLeft.appendChild(el("h3", "v9-git-insp-title", subject || attrTitle || waveLabel || shortSha || "Commit"));
    topRow.appendChild(headLeft);

    const actionsRow = el("div", "v9-git-actions-row");
    if (opts.repoSelectEl) actionsRow.appendChild(opts.repoSelectEl);
    if (sid) {
      actionsRow.append(
        btnEl("v9-git-action-btn", "Copy ID", { "data-git-copy-sid": sid }, () => copySessionId(sid)),
        btnEl("v9-git-action-btn", "Docs", { "data-git-open-docs": sid }, () => opts.onOpenDocs?.(sid)),
      );
    }
    const commitCount = Number(opts.commitCount ?? ((opts.model?.commits?.length || 0) + (opts.model?.uncommitted_nodes?.length || 0)));
    const timelineBtn = btnEl("v9-git-action-btn", `Timeline (${commitCount})`, { "data-git-toggle-timeline": "true", "aria-expanded": String(Boolean(opts.timelineOpen)) }, () => opts.onToggleTimeline?.(timelineBtn));
    actionsRow.appendChild(timelineBtn);
    topRow.appendChild(actionsRow);
    head.appendChild(topRow);

    const ts = node.authored_at || node.timestamp || node.created_at || "", relAge = formatRelativeAge(ts);
    const branchName = String(selection.branch_name || "").trim();
    const rawWt = selection.worktree ? String(selection.worktree.label || selection.worktree.worktree_id || "").trim() : "";
    const wtLabel = rawWt && rawWt !== branchName ? rawWt : "";
    let authorText = "";
    if (author.name && !/^unknown$/i.test(String(author.name)) && author.name !== "Local Worktree") authorText = author.initials ? `${author.initials} ${author.name}` : String(author.name);
    else if (isWorkingTip) authorText = "Local Worktree";
    const cnt = opts.model?.status?.counts || {};
    const dirtyCnt = int0(cnt.total ?? (int0(cnt.staged) + int0(cnt.modified) + int0(cnt.untracked) + int0(cnt.conflicted) || node.dirty_count || node.uncommitted_count || 0));
    const add = sessionEffort ? int0(sessionEffort.authored_added ?? sessionEffort.added) : int0(node.authored_added ?? node.added ?? node.numstat?.added ?? 0);
    const del = sessionEffort ? int0(sessionEffort.authored_deleted ?? sessionEffort.deleted) : int0(node.authored_deleted ?? node.deleted ?? node.numstat?.deleted ?? 0);
    const sidShort = sid ? sid.slice(0, 8) : "";
    const metaTxt = [branchName, wtLabel, authorText, (isWorkingTip && dirtyCnt > 0) ? `${dirtyCnt} uncommitted` : "", (add > 0 || del > 0) ? `+${add}/-${del}` : "", sidShort ? `Session ${sidShort}` : (isWorkingTip ? "Working tree" : "Unlinked commit"), relAge].filter(Boolean).join(" \u00b7 ");
    if (metaTxt) head.appendChild(el("div", "v9-git-meta-inline", metaTxt, ts ? { title: String(ts) } : null));
    return head;
  }

  function statusCodeBadge(file, fallbackCode) {
    const st = String(file?.status || "").trim().toLowerCase();
    return STATUS_BADGE_MAP[st] || (fallbackCode && fallbackCode !== "S" ? fallbackCode : "M");
  }

  function buildFileButton(file, groupScope, fallbackCode, selectedPath, activeScope, onSelectFile) {
    const p = String(file?.path || ""), isActive = Boolean(selectedPath && p === selectedPath && (!activeScope || activeScope === groupScope));
    const btn = btnEl(`v9-git-file-btn${isActive ? " is-active" : ""}`, null, { "aria-pressed": String(isActive), "data-file-path": p, "data-file-scope": groupScope }, () => onSelectFile?.(file, groupScope));
    btn.appendChild(el("span", "v9-git-file-path", p));
    const meta = el("span", "v9-git-file-meta"), code = statusCodeBadge(file, fallbackCode);
    const add = Number(file?.added || 0), del = Number(file?.deleted || 0);
    const omitZero = (groupScope === "untracked" || code === "U") && add === 0 && del === 0;
    meta.appendChild(el("span", "v9-git-status-letter", code, { "data-code": code }));
    if (file?.is_binary) meta.appendChild(el("span", "v9-git-file-flag", "[Binary]"));
    else if (file?.is_sensitive || (file?.redacted && file?.diffable === false)) meta.appendChild(el("span", "v9-git-file-flag is-dirty", "[Sensitive Redacted]"));
    else if (!omitZero) meta.appendChild(el("span", "v9-git-file-delta", `+${add}/-${del}`));
    btn.appendChild(meta);
    return btn;
  }

  function renderFileGroup(label, files, totalCount, groupScope, fallbackCode, selectedPath, activeScope, openByDefault, onSelectFile, moreBtn, flat) {
    if (!Array.isArray(files) || !files.length) return null;
    const list = el("div", "v9-git-tree-list");
    files.forEach((file) => list.appendChild(buildFileButton(file, groupScope, fallbackCode, selectedPath, activeScope, onSelectFile)));
    if (moreBtn) list.appendChild(moreBtn);
    if (flat) return list;
    const details = el("details", "v9-git-tree-group");
    if (openByDefault) details.open = true;
    const summary = el("summary", "v9-git-tree-summary");
    summary.append(el("span", null, label), el("span", "v9-git-pill", String(totalCount ?? files.length)));
    details.append(summary, list);
    return details;
  }

  function collectActiveFileEntries(model, selection, diff, diffScope, commitFiles, isWorkingTip) {
    const st = model?.status || {}, rawGroups = [];
    if (!isWorkingTip) {
      const cFiles = Array.isArray(commitFiles) && commitFiles.length ? commitFiles : (diffScope === "commit" && Array.isArray(diff?.files) ? diff.files : []);
      if (cFiles.length) rawGroups.push({ label: "Commit Files", files: cFiles, scope: "commit", code: "M", open: true, flat: true });
    } else {
      rawGroups.push(
        { label: "Staged", files: st.staged || [], scope: "staged", code: "A", open: true },
        { label: "Modified", files: st.modified || [], scope: "unstaged", code: "M", open: true },
        { label: "Untracked", files: st.untracked || [], scope: "untracked", code: "U", open: true },
        { label: "Conflicted", files: st.conflicted || [], scope: "unstaged", code: "C", open: true },
      );
    }
    const sourceGroups = [], generated = [], flat = [];
    rawGroups.forEach((g) => {
      const src = [];
      (g.files || []).forEach((f) => {
        if (GENERATED_FILE_RE.test(String(f?.path || ""))) generated.push({ file: f, scope: g.scope, code: g.code });
        else { src.push(f); flat.push({ file: f, scope: g.scope }); }
      });
      if (src.length) sourceGroups.push({ label: g.label, files: src, scope: g.scope, code: g.code, open: g.open, flat: Boolean(g.flat) });
    });
    generated.forEach((e) => flat.push({ file: e.file, scope: e.scope }));
    return { sourceGroups, generated, flat };
  }

  function renderFileTreeSection(treeHost, state, entries, selKey) {
    clearEl(treeHost);
    const { sourceGroups, generated } = entries;
    sourceGroups.forEach((g) => {
      const gKey = `${selKey}::${g.label}`;
      const gLimit = Math.max(1, Number(expandedFileLimits.get(gKey) ?? state.fileListLimit ?? DEFAULT_FILE_LIMIT));
      const slice = g.files.slice(0, gLimit);
      let moreBtn = null;
      if (g.files.length > gLimit) {
        moreBtn = el("button", "v9-git-files-more-btn", `Show ${g.files.length - slice.length} more ${g.label.toLowerCase()} files`, { type: "button" });
        moreBtn.addEventListener("click", () => {
          expandedFileLimits.set(gKey, g.files.length);
          state.onShowMoreFiles?.(g.files.length, g.label);
          renderFileTreeSection(treeHost, state, entries, selKey);
        });
      }
      const grp = renderFileGroup(g.label, slice, g.files.length, g.scope, g.code, state.selectedPath, state.diffScope, g.open, state.onSelectFile, moreBtn, g.flat);
      if (grp) treeHost.appendChild(grp);
    });
    if (!sourceGroups.length && !generated.length) treeHost.appendChild(el("div", "v9-git-meta-inline", "No changed files."));
    if (generated.length) {
      const disc = el("details", "v9-git-gen-disclosure");
      disc.open = expandedGenKeys.has(selKey);
      disc.addEventListener("toggle", () => { if (disc.open) expandedGenKeys.add(selKey); else expandedGenKeys.delete(selKey); });
      disc.appendChild(el("summary", null, `Generated & compiled files (${generated.length})`));
      const gList = el("div", "v9-git-tree-list");
      generated.forEach((e) => gList.appendChild(buildFileButton(e.file, e.scope, e.code, state.selectedPath, state.diffScope, state.onSelectFile)));
      disc.appendChild(gList);
      treeHost.appendChild(disc);
    }
  }

  function renderDiffLines(body, diffText, singleFile) {
    let oldLn = 0, newLn = 0, inHeader = false, seenHunk = false;
    String(diffText || "").split(/\r?\n/).forEach((line) => {
      if (/^diff --(?:git|cc|combined) /.test(line)) inHeader = true;
      else if (!inHeader && !seenHunk && (line.startsWith("index ") || line.startsWith("new file mode ") || line.startsWith("deleted file mode ") || line.startsWith("--- a/") || line === "--- /dev/null")) inHeader = true;
      else if (line.startsWith("@@")) { inHeader = false; seenHunk = true; }
      const isHdr = inHeader && RAW_GIT_HDR_RE.test(line);
      if (singleFile && isHdr) return;
      let cls = "is-ctx", lnText = "", codeText = line;
      if (isHdr || line.startsWith("\\ No newline")) cls = "is-meta";
      else if (line.startsWith("@@")) {
        cls = "is-hunk";
        const lnM = /^@@\s+-(\d+)(?:,\d+)?\s+\+(\d+)(?:,\d+)?\s+@@/.exec(line);
        if (lnM) { oldLn = Number(lnM[1]); newLn = Number(lnM[2]); }
        codeText = line;
      } else if (line.startsWith("+")) { cls = "is-add"; lnText = newLn > 0 ? String(newLn++) : "+"; }
      else if (line.startsWith("-")) { cls = "is-del"; lnText = oldLn > 0 ? String(oldLn++) : "-"; }
      else { if (oldLn > 0) oldLn += 1; lnText = newLn > 0 ? String(newLn++) : ""; }
      const row = el("div", `v9-git-diff-line ${cls}`);
      row.append(el("span", "v9-git-diff-ln", lnText), el("span", "v9-git-diff-code", codeText));
      body.appendChild(row);
    });
  }

  function renderDiffBanners(reader, diff, _onLoadMoreDiff) {
    if (diff.redacted && (diff.is_sensitive || diff.redaction_reason)) reader.appendChild(el("div", "v9-git-notice-banner is-sensitive", `Sensitive file content redacted${diff.redaction_reason ? `: ${diff.redaction_reason}` : ""}`));
    if (Number(diff.secrets_scrubbed || 0) > 0) reader.appendChild(el("div", "v9-git-notice-banner", `Sensitive patterns scrubbed (${diff.secrets_scrubbed})`));
    if (diff.is_binary) reader.appendChild(el("div", "v9-git-notice-banner is-binary", "Binary file \u2014 inline text diff unavailable."));
  }

  function renderDiffFooter(reader, diff, onLoadMoreDiff) {
    if (!diff?.truncated) return;
    const bar = el("div", "v9-git-diff-footer is-truncated");
    bar.appendChild(el("span", null, `Diff truncated (${fmtNum(diff.returned_lines || 0)} of ${fmtNum(diff.total_lines || 0)} lines shown)`));
    if (diff.next_offset_lines != null && typeof onLoadMoreDiff === "function") bar.appendChild(btnEl("v9-git-outer-btn", "Load More Lines", { "data-git-load-more": String(diff.next_offset_lines) }, () => onLoadMoreDiff(diff.next_offset_lines)));
    reader.appendChild(bar);
  }

  function renderDiffReader(state, isWorkingTip, fileCount) {
    const reader = el("div", "v9-git-diff-reader"), hdr = el("div", "v9-git-diff-hdr");
    hdr.appendChild(el("span", "v9-git-diff-path", state.selectedPath || state.diff?.path || state.diff?.files?.[0]?.path || "All Changes"));
    const controls = el("div", "v9-git-diff-controls v9-git-diff-toolbar");
    if (state.onToggleFiles && state.filesCollapsed) controls.appendChild(btnEl("v9-git-files-restore", `Show Files (${Number(fileCount || 0)})`, { "aria-expanded": "false" }, () => state.onToggleFiles?.()));
    if (isWorkingTip) {
      const scopeCtrl = el("div", "v9-git-filter-ctrl v9-git-diff-tabs", null, { role: "group", "aria-label": "Diff scope" });
      [["unstaged", "Working Tree"], ["staged", "Staged"]].forEach(([scope, label]) => {
        const active = state.diffScope === scope || (scope === "unstaged" && state.diffScope === "untracked");
        scopeCtrl.appendChild(btnEl(`v9-git-filter-pill${active ? " is-active" : ""}`, label, { "aria-pressed": String(active), "data-diff-scope": scope }, () => state.onSelectScope?.(scope)));
      });
      controls.appendChild(scopeCtrl);
    }
    const wrapSource = state.diffStateRef || state, isWrapped = state.wrapLines !== undefined ? Boolean(state.wrapLines) : wrapLinesPref;
    let bodyEl = null;
    const wrapBtn = el("button", `v9-git-wrap-btn${isWrapped ? " is-active" : ""}`, "Wrap Lines", { type: "button", "aria-pressed": String(isWrapped) });
    wrapBtn.addEventListener("click", () => {
      const next = !(wrapSource.wrapLines !== undefined ? Boolean(wrapSource.wrapLines) : wrapLinesPref);
      wrapSource.wrapLines = next; wrapLinesPref = next;
      wrapBtn.setAttribute("aria-pressed", String(next)); wrapBtn.classList.toggle("is-active", next);
      bodyEl?.classList?.toggle("is-wrapped", next); state.onToggleWrap?.(next);
    });
    controls.appendChild(wrapBtn); hdr.appendChild(controls); reader.appendChild(hdr);
    if (state.diffLoading) { reader.appendChild(el("div", "v9-git-diff-empty", "Loading diff...")); return reader; }
    if (state.diffError) { reader.appendChild(el("div", "v9-git-notice-banner is-sensitive", state.diffError)); return reader; }
    const diff = state.diff;
    if (!diff) { reader.appendChild(el("div", "v9-git-diff-empty", "Select a file or commit to inspect its unified diff.")); return reader; }
    renderDiffBanners(reader, diff, state.onLoadMoreDiff);
    if (!diff.diff_text) {
      if (!diff.is_binary && !(diff.redacted && diff.is_sensitive)) reader.appendChild(el("div", "v9-git-diff-empty", "No textual diff lines in this scope."));
      renderDiffFooter(reader, diff, state.onLoadMoreDiff);
      return reader;
    }
    bodyEl = el("div", `v9-git-diff-body${isWrapped ? " is-wrapped" : ""}`);
    const gitHdrCount = (String(diff.diff_text).match(/^diff --(?:git|cc|combined) /gm) || []).length;
    renderDiffLines(bodyEl, diff.diff_text, Boolean(state.selectedPath || diff.path || (Array.isArray(diff.files) && diff.files.length <= 1) || gitHdrCount <= 1));
    reader.appendChild(bodyEl);
    renderDiffFooter(reader, diff, state.onLoadMoreDiff);
    return reader;
  }

  function unbindBracketNav() {
    activeKeyHandler = null;
    if (docKeyListener && typeof document !== "undefined" && typeof document.removeEventListener === "function") document.removeEventListener("keydown", docKeyListener);
    docKeyListener = null;
  }

  function bindBracketNav(container, flatFiles, selectedPath, onSelectFile) {
    activeKeyHandler = (ev) => {
      if (!ev || ev.ctrlKey || ev.metaKey || ev.altKey || (ev.key !== "[" && ev.key !== "]")) return;
      const t = ev.target, tag = String(t?.tagName || "").toUpperCase();
      if (tag === "INPUT" || tag === "SELECT" || tag === "TEXTAREA" || t?.isContentEditable) return;
      if (!container.isConnected || container.closest?.('.hidden, [hidden], [aria-hidden="true"], [inert]') || !flatFiles.length) return;
      ev.preventDefault?.();
      const idx = flatFiles.findIndex((e) => e.file?.path === selectedPath), step = ev.key === "]" ? 1 : -1;
      const target = flatFiles[idx < 0 ? (step > 0 ? 0 : flatFiles.length - 1) : (idx + step + flatFiles.length) % flatFiles.length];
      if (target) onSelectFile?.(target.file, target.scope);
    };
    if (!docKeyListener && typeof document !== "undefined" && typeof document.addEventListener === "function") {
      docKeyListener = (ev) => { if (typeof activeKeyHandler === "function") activeKeyHandler(ev); };
      document.addEventListener("keydown", docKeyListener);
    }
  }

  function normalizeInspectorState(arg2, diffState, opts) {
    if (diffState === undefined && opts === undefined) {
      const s = arg2 && typeof arg2 === "object" ? arg2 : {};
      return Object.assign({}, s, { diffStateRef: s, diffContainer: s.diffContainer || null });
    }
    const o = opts && typeof opts === "object" ? opts : {}, ds = diffState && typeof diffState === "object" ? diffState : {};
    const merged = Object.assign({}, o, ds);
    if (arg2 && typeof arg2 === "object") {
      if (arg2.selection) Object.assign(merged, arg2, ds, o);
      else if (arg2.node && arg2.kind) merged.selection = arg2;
      else {
        const isTip = Boolean(arg2.kind === "uncommitted_tip" || arg2.is_working_tip);
        merged.selection = {
          kind: isTip ? "uncommitted" : "commit", id: String(arg2.node_id || arg2.sha || ""), node: arg2, commit: isTip ? null : arg2,
          branch: o.branch || ds.branch || null, worktree: o.worktree || ds.worktree || null, branch_name: String(arg2.branch || o.branch_name || o.branch?.name || ""),
        };
      }
    }
    merged.diffStateRef = ds !== null && typeof diffState === "object" ? ds : merged;
    merged.diffContainer = o.diffContainer || ds.diffContainer || null;
    return merged;
  }

  function buildKpiCard(opts) {
    const state = opts.state || "nominal";
    const card = el("div", "va-kpi-gauge-card v9-kpi-card va-kpi-card", null, { "data-tile": opts.tile, "data-state": state, "data-kpi-state": state === "fault" ? "warn" : state });
    const head = el("div", "va-kpi-gauge-head");
    head.appendChild(el("span", "va-kpi-gauge-label", opts.label));
    if (opts.pill != null && opts.pill !== "") {
      head.appendChild(el("span", `va-meta-inline v9-mono-num v9-kpi-head-pill${opts.pillOk ? " is-ok" : ""}`, opts.pill, {
        "data-state": opts.pillState || state, "data-mult-ok": opts.pillOk ? "true" : "false", title: opts.pillTitle || opts.pill,
      }));
    }
    const val = el("div", "va-kpi-gauge-val v9-mono-num", opts.value), foot = el("div", "va-kpi-gauge-stats v9-kpi-foot", null, { title: opts.sub });
    foot.appendChild(el("span", null, opts.sub));
    card.append(head, val, foot);
    return card;
  }

  function renderEffortCards(container, s, sessEffort) {
    const node = s.selection?.node || null, eff = sessEffort || node?.attribution?.effort || s.stats?.session || null;
    const seam = Math.max(1, int0(eff?.context_budget?.rollover_seam_steps || s.model?.rollover_seam_steps || ROLLOVER_SEAM));
    const steps = eff ? int0(eff.steps) : 0, tools = eff ? int0(eff.tool_calls) : 0;
    const add = eff ? int0(eff.authored_added ?? eff.added) : int0(Number(node?.authored_added ?? node?.added ?? 0));
    const del = eff ? int0(eff.authored_deleted ?? eff.deleted) : int0(Number(node?.authored_deleted ?? node?.deleted ?? 0));
    const rawCtx = eff?.context_budget?.budget_pct ?? eff?.context_budget?.pct ?? eff?.context_budget?.used_pct ?? eff?.ctx_pct ?? eff?.context_pct;
    const hasCtx = Boolean(eff && ((rawCtx != null && rawCtx !== "" && Number.isFinite(Number(rawCtx))) || eff.context_budget || steps > 0));
    const ctxPct = hasCtx ? Math.min(100, int0(rawCtx != null && rawCtx !== "" && Number.isFinite(Number(rawCtx)) ? Number(rawCtx) : (steps / seam) * 100)) : 0;
    const rawHealth = String(eff?.context_budget?.health || ""), atRisk = Boolean(eff?.context_budget?.at_risk ?? (ctxPct >= 80));
    const ctxState = !hasCtx ? "idle" : ((rawHealth === "rollover_due" || steps >= seam || ctxPct >= 100) ? "fault" : ((rawHealth === "warning" || atRisk || ctxPct >= 80) ? "warn" : "nominal"));

    const sessionTok = eff ? Math.max(0, Number(eff.tokens || 0)) : 0, sessModel = shortModelLabel(eff, "Unlinked");
    const splitTxt = formatPoolSplitText(eff?.quota_pool_split || eff?.pool_breakdown || s.selection?.node?.attribution?.quota_pool_split);
    const br = s.selection?.branch || s.branch || null, brEff = br?.effort || br?.totals || s.branchTotals || s.stats?.branch || null;
    const brName = String(s.selection?.branch_name || br?.name || s.selection?.node?.branch || s.model?.head_branch || "--").trim() || "--";
    const brSessCount = int0(br?.session_count ?? brEff?.session_count ?? (br?.sessions?.length || 0)), brCommitCount = int0(br?.commit_count ?? brEff?.commits);
    const brSteps = int0(brEff?.steps ?? br?.steps), brTokens = Math.max(0, Number(brEff?.tokens ?? br?.tokens ?? 0)), brModel = shortModelLabel(brEff || br, "--");
    const bAdd = int0(brEff?.authored_added ?? brEff?.added ?? br?.authored_added ?? br?.added), bDel = int0(brEff?.authored_deleted ?? brEff?.deleted ?? br?.authored_deleted ?? br?.deleted);

    let expanded = Boolean(s.metricsExpanded ?? s.opts?.metricsExpanded);
    const wrap = el("div", "v9-git-metrics-wrap"), strip = el("div", "v9-git-metrics-strip");
    const summaryEl = el("span", "v9-git-metrics-summary", `${fmtNum(steps)} steps \u00b7 ${fmtTok(sessionTok)} tokens \u00b7 ${fmtNum(brSessCount)} ${brSessCount === 1 ? "session" : "sessions"} \u00b7 ${fmtNum(brCommitCount)} ${brCommitCount === 1 ? "commit" : "commits"}`);
    const toggleBtn = el("button", "v9-git-action-btn v9-git-metrics-toggle", null, { type: "button", "aria-expanded": String(expanded), "aria-controls": "v9GitKpiGrid" });
    toggleBtn.appendChild(el("span", "v9-git-metrics-lbl", "Metrics"));
    if (typeof document.createElementNS === "function") {
      const svgNs = "http://www.w3.org/2000/svg", caret = document.createElementNS(svgNs, "svg"), path = document.createElementNS(svgNs, "path");
      [["class", "v9-git-metrics-caret"], ["width", "10"], ["height", "10"], ["viewBox", "0 0 16 16"], ["fill", "none"], ["aria-hidden", "true"]].forEach(([k, v]) => caret.setAttribute(k, v));
      [["d", "M4 6l4 4 4-4"], ["stroke", "currentColor"], ["stroke-width", "1.8"], ["stroke-linecap", "round"], ["stroke-linejoin", "round"]].forEach(([k, v]) => path.setAttribute(k, v));
      caret.appendChild(path); toggleBtn.appendChild(caret);
    }
    const grid = el("section", "va-kpi-gauge-grid v9-kpi-four-up v9-git-kpi-grid", null, { id: "v9GitKpiGrid", "aria-label": "Git session and branch telemetry", hidden: expanded ? undefined : "" });
    const syncOpen = () => {
      toggleBtn.setAttribute("aria-expanded", String(expanded));
      grid.hidden = !expanded; grid.classList.toggle("hidden", !expanded);
      summaryEl.hidden = expanded; summaryEl.classList.toggle("hidden", expanded);
      strip.classList.toggle("is-expanded", expanded);
    };
    syncOpen();
    toggleBtn.addEventListener("click", () => { expanded = !expanded; syncOpen(); s.onToggleMetrics?.(expanded); });
    strip.append(summaryEl, toggleBtn);
    grid.append(
      buildKpiCard({ tile: "session_effort", label: "Session Effort", state: eff ? ctxState : "idle", pill: hasCtx ? `Context ${ctxPct}%` : "Unlinked", pillState: ctxState, pillOk: ctxState === "nominal", value: `${fmtNum(steps)} steps`, sub: `${fmtNum(tools)} tool calls and +${fmtNum(add)} and -${fmtNum(del)} lines` }),
      buildKpiCard({ tile: "session_tokens", label: "Session Tokens", state: eff ? "nominal" : "idle", pill: sessModel, pillState: sessModel === "Unlinked" ? "idle" : "nominal", pillOk: false, value: fmtTok(sessionTok), sub: splitTxt }),
      buildKpiCard({ tile: "branch_activity", label: "Branch Activity", state: (brSessCount || brCommitCount) ? "nominal" : "idle", pill: brName, pillState: "nominal", pillOk: false, value: `${fmtNum(brSessCount)} sess \u00b7 ${fmtNum(brCommitCount)} commits`, sub: `${fmtNum(brSteps)} total steps` }),
      buildKpiCard({ tile: "branch_volume", label: "Branch Volume", state: (brTokens || bAdd || bDel) ? "nominal" : "idle", pill: brModel, pillState: brModel === "--" ? "idle" : "nominal", pillOk: false, value: fmtTok(brTokens), sub: `+${fmtNum(bAdd)} and -${fmtNum(bDel)} total lines` }),
    );
    wrap.append(strip, grid);
    container.appendChild(wrap);
  }

  function renderInspector(container, nodeOrState, diffState, opts) {
    if (!container) return null;
    const s = normalizeInspectorState(nodeOrState, diffState, opts), diffTarget = s.diffContainer || container;
    clearEl(container);
    if (diffTarget !== container) clearEl(diffTarget);
    if (!s.selection) {
      container.appendChild(el("div", "v9-git-diff-empty", "Select a commit or working tip in the timeline to inspect details."));
      unbindBracketNav();
      return container;
    }
    const isWorkingTip = isWorkingTipSelection(s.selection), sessEffort = resolveSessionEffort(s.model, s.selection);
    container.appendChild(renderHeader(s.selection, s, sessEffort));
    renderEffortCards(container, s, sessEffort);
    const entries = collectActiveFileEntries(s.model, s.selection, s.diff, s.diffScope, s.commitFiles, isWorkingTip);
    const fileCount = entries.flat.length;
    const workarea = el("div", "v9-git-workarea", null, { "data-files-collapsed": String(Boolean(s.filesCollapsed)) });
    const treeCard = el("section", "v9-git-tree-card"), treeHead = el("div", "v9-git-tree-head"), treeHost = el("div", "v9-git-file-tree v9-git-tree-body");
    treeHead.appendChild(el("h4", "v9-git-tree-title", `Changed Files (${fileCount})`));
    const hideBtn = el("button", "v9-git-files-toggle", "Hide Files", { type: "button", "aria-expanded": String(!s.filesCollapsed) });
    hideBtn.addEventListener("click", () => s.onToggleFiles?.());
    treeHead.appendChild(hideBtn);
    const selKey = String(s.selection.id || s.selection.node?.node_id || s.selection.node?.sha || "sel");
    renderFileTreeSection(treeHost, s, entries, selKey);
    treeCard.append(treeHead, treeHost);
    const reader = renderDiffReader(s, isWorkingTip, fileCount);
    workarea.append(treeCard);
    if (diffTarget === container) workarea.appendChild(reader);
    else diffTarget.appendChild(reader);
    container.appendChild(workarea);
    bindBracketNav(container, entries.flat, s.selectedPath, s.onSelectFile);
    return container;
  }

  V9.GitInspector = { renderInspector, unbindBracketNav, destroy: unbindBracketNav };
})(typeof globalThis !== "undefined" ? globalThis : (typeof window !== "undefined" ? window : {}));
