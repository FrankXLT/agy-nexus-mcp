/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 — Overwatch Relay Room Pure DOM & Filtering Helpers */
(() => {
  "use strict";
  const V9 = (window.AgyV9 = window.AgyV9 || {});
  const COPY_FEEDBACK_MS = 2000;
  const copyTimers = new WeakMap();
  let lastCopyAnnouncement = "";
  const statusBoardMq = typeof window !== "undefined" && typeof window.matchMedia === "function" ? window.matchMedia("(max-width: 639px)") : null;
  if (statusBoardMq && typeof statusBoardMq.addEventListener === "function") {
    statusBoardMq.addEventListener("change", () => {
      const open = !statusBoardMq.matches;
      if (typeof document !== "undefined") document.querySelectorAll(".v9-relay-status-board").forEach((b) => { b.open = open; });
    });
  }

  function el(tag, clsOrAttrs, text, kids) {
    const node = document.createElement(tag);
    if (typeof clsOrAttrs === "string") {
      if (clsOrAttrs) node.className = clsOrAttrs;
    } else if (clsOrAttrs && typeof clsOrAttrs === "object") {
      Object.keys(clsOrAttrs).forEach((k) => {
        const v = clsOrAttrs[k];
        if (k === "class") node.className = String(v || "");
        else if (v !== undefined && v !== null && v !== "") node.setAttribute(k, String(v));
      });
    }
    if (text !== undefined && text !== null) node.textContent = String(text);
    if (Array.isArray(kids)) kids.forEach((k) => { if (k) node.appendChild(k); });
    return node;
  }

  function clearNode(node) {
    if (!node) return;
    while (node.firstChild) node.removeChild(node.firstChild);
  }

  function supportsUntilFound() {
    return typeof HTMLElement === "undefined" || ("onbeforematch" in HTMLElement.prototype);
  }

  function isCompactViewport() {
    if (typeof window !== "undefined" && typeof window.matchMedia === "function") {
      return window.matchMedia("(max-width: 1023px)").matches;
    }
    return typeof window !== "undefined" && Number(window.innerWidth || 1440) < 1024;
  }

  function isGeminiMessage(msg) {
    return Boolean(
      msg &&
      (msg.is_gemini_request ||
        msg.scope === "gemini" ||
        (Array.isArray(msg.target_project_ids) && msg.target_project_ids.includes("gemini")) ||
        (Array.isArray(msg.target_tags) && msg.target_tags.some((t) => String(t).toLowerCase() === "@gemini")))
    );
  }

  function filterMessagesLocally(messages, opts) {
    const o = opts && typeof opts === "object" ? opts : {};
    return (Array.isArray(messages) ? messages : []).filter((msg) => {
      if (!msg || typeof msg !== "object" || msg.retracted) return false;
      if (!o.include_superseded && msg.superseded_by) return false;
      if (o.scope === "oaw" && msg.scope !== "oaw") return false;
      if (o.scope === "directed" && msg.scope !== "directed") return false;
      if (o.scope === "gemini" && !isGeminiMessage(msg)) return false;
      if (o.unread_only) {
        const unseen = Number((msg.counts && msg.counts.unseen) || 0);
        if (unseen <= 0 && msg.my_status !== "unseen") return false;
      }
      return true;
    });
  }

  function legacyCopy(text) {
    if (!document.body) return false;
    const prevFocus = document.activeElement;
    const ta = el("textarea", { readonly: "" });
    ta.value = String(text || "");
    Object.assign(ta.style, { position: "fixed", insetBlockStart: "0", opacity: "0", pointerEvents: "none" });
    document.body.appendChild(ta);
    ta.select();
    let ok = false;
    try { ok = typeof document.execCommand === "function" ? Boolean(document.execCommand("copy")) : false; } catch (_err) { ok = false; }
    finally {
      if (ta.parentNode) ta.parentNode.removeChild(ta);
      if (prevFocus && typeof prevFocus.focus === "function") { try { prevFocus.focus({ preventScroll: true }); } catch (_e) {} }
    }
    return ok;
  }

  function reportCopyState(btn, tipEl, ok) {
    if (!btn) return;
    const tip = tipEl || btn.nextElementSibling;
    const prev = copyTimers.get(btn);
    if (prev) clearTimeout(prev);
    btn.removeAttribute("data-copied");
    btn.removeAttribute("data-failed");
    void btn.offsetWidth;
    btn.setAttribute(ok ? "data-copied" : "data-failed", "");
    let msg = ok ? "Copied" : "Copy failed";
    if (msg === lastCopyAnnouncement) msg += "\u00A0";
    lastCopyAnnouncement = msg;
    if (tip) tip.textContent = msg;
    copyTimers.set(btn, setTimeout(() => {
      btn.removeAttribute("data-copied");
      btn.removeAttribute("data-failed");
      if (tip) tip.textContent = "";
    }, COPY_FEEDBACK_MS));
  }

  async function handleCopyNugget(btn, tipEl, text) {
    if (!text) return;
    let ok = false;
    if (typeof navigator !== "undefined" && navigator.clipboard && typeof navigator.clipboard.writeText === "function") {
      try { await navigator.clipboard.writeText(text); ok = true; } catch (_err) { ok = legacyCopy(text); }
    } else ok = legacyCopy(text);
    reportCopyState(btn, tipEl, ok);
  }

  function buildLockedCardNode(counts) {
    const c = counts && typeof counts === "object" ? counts : {};
    const stats = [
      ["Active 30d", c.active_30d_count], ["Unread", c.unread_count], ["Directed", c.directed_count],
      ["Stale", c.stale_count], ["Superseded", c.superseded_count], ["Active Projects", c.active_projects_count],
    ].map(([lbl, val]) => el("div", "v9-relay-locked-stat", null, [
      el("dt", "v9-relay-locked-lbl", lbl),
      el("dd", "v9-relay-locked-val", String(Math.max(0, Number(val) || 0))),
    ]));
    return el("section", { class: "v9-relay-locked-card", "aria-label": "Relay Room 30-day locked summary" }, null, [
      el("div", "v9-relay-locked-hdr", null, [
        el("span", "va-kicker", "Relay Room · 30d Summary"),
        el("span", { class: "v9-relay-badge", "data-tone": "warn" }, "Locked"),
      ]),
      el("dl", "v9-relay-locked-grid", null, stats),
      el("p", "v9-relay-locked-prompt", "Unlock the deadbolt with your workstation passphrase to view project status lines and relay notes."),
    ]);
  }

  const STALE_STATUS_SECONDS = 4 * 3600;

  function formatRouteLabel(msg) {
    const m = msg && typeof msg === "object" ? msg : {};
    const sender = m.sender_tag || (m.sender_slug ? `@${m.sender_slug}` : m.sender_project_id || m.sender_project_name || "—");
    const scope = String(m.scope || "").trim().toLowerCase();
    const n = Number(m.recipient_count)
      || (Array.isArray(m.target_project_ids) ? m.target_project_ids.length : 0)
      || (Array.isArray(m.target_tags) ? m.target_tags.length : 0)
      || (m.counts && Number(m.counts.total))
      || 0;
    if (scope === "all") return `${sender} -> all (${n} project${n === 1 ? "" : "s"})`;
    if (scope === "oaw") return `${sender} -> oaw (${n} OAW project${n === 1 ? "" : "s"})`;
    const targets = Array.isArray(m.target_tags) && m.target_tags.length ? m.target_tags.join(", ") : (m.to_raw || "—");
    return `${sender} -> ${targets}`;
  }

  function parseAgeSeconds(ageText) {
    const raw = String(ageText || "").trim().toLowerCase();
    if (!raw) return null;
    const m = raw.match(/^(\d+(?:\.\d+)?)\s*(s|m|h|d|w)\b(\+)?/);
    if (!m) return null;
    const val = Number(m[1]);
    if (!Number.isFinite(val)) return null;
    const mult = { s: 1, m: 60, h: 3600, d: 86400, w: 604800 }[m[2]] || 1;
    return val * mult + (m[3] ? 1 : 0);
  }

  function isStatusStale(item, opts) {
    if (!item || typeof item !== "object") return false;
    if (item.is_stale === true) return true;
    const o = opts && typeof opts === "object" ? opts : {};
    const isDemo = Boolean(o.isDemo);
    const nowSec = Number.isFinite(Number(o.nowTs)) ? Number(o.nowTs) : (Date.now() / 1000);
    const updatedTs = Number(item.updated_ts || 0);
    const ageSec = parseAgeSeconds(item.age);
    if (!isDemo && Number.isFinite(updatedTs) && updatedTs > 0) {
      return (nowSec - updatedTs) > STALE_STATUS_SECONDS;
    }
    if (ageSec !== null) return ageSec > STALE_STATUS_SECONDS;
    if (Number.isFinite(updatedTs) && updatedTs > 0) {
      return (nowSec - updatedTs) > STALE_STATUS_SECONDS;
    }
    return false;
  }

  function renderStatusStrip(statuses, opts) {
    const cards = (Array.isArray(statuses) ? statuses : []).filter((s) => s && typeof s === "object").map((item) => {
      const slugTag = item.tag || (item.slug ? `@${item.slug}` : "");
      const stale = isStatusStale(item, opts);
      const workTxt = item.working_on_now || "—";
      const nextTxt = item.up_next || "—";
      const cls = stale ? "v9-relay-status-card is-stale-status" : "v9-relay-status-card";
      return el("article", { class: cls, "data-stale": stale ? "true" : "false" }, null, [
        el("div", "v9-relay-status-top", null, [
          el("span", "v9-relay-status-name", item.project_name || item.slug || item.project_id || "Project"),
          el("span", "v9-relay-status-meta", null, [
            slugTag ? el("span", "v9-relay-slug", slugTag) : null,
            item.age ? el("span", "v9-relay-age", item.age) : null,
          ]),
        ]),
        el("div", "v9-relay-status-line", null, [el("span", "v9-relay-status-lbl", "Working"), el("span", { class: "v9-relay-status-txt", title: workTxt }, workTxt)]),
        el("div", "v9-relay-status-line", null, [el("span", "v9-relay-status-lbl", "Up Next"), el("span", { class: "v9-relay-status-txt", title: nextTxt }, nextTxt)]),
      ]);
    });
    const strip = el("section", { class: "v9-relay-status-strip", "aria-label": "Project status board" }, null, cards);
    const staleCount = cards.filter((c) => c.getAttribute("data-stale") === "true").length;
    const activeCount = cards.length - staleCount;
    const summaryTxt = `Project status · ${activeCount} active${staleCount ? ` · ${staleCount} stale` : ""}`;
    const board = el("details", { class: "v9-relay-status-board" }, null, [
      el("summary", "v9-relay-status-summary", summaryTxt),
      strip,
    ]);
    board.open = !(statusBoardMq && statusBoardMq.matches);
    return board;
  }

  function buildMetaTopRow(msg, fullSuperseded) {
    const m = msg && typeof msg === "object" ? msg : {};
    return el("div", "v9-relay-row-top", null, [
      el("div", "v9-relay-badges", null, [
        m.kind ? el("span", { class: "v9-relay-badge is-kind", "data-kind": m.kind }, m.kind) : null,
        m.area ? el("span", "v9-relay-badge", m.area) : null,
        isGeminiMessage(m) ? el("span", { class: "v9-relay-badge is-target", "data-tone": "gemini" }, "@gemini") : null,
        m.is_stale ? el("span", { class: "v9-relay-badge", "data-tone": "warn" }, "Stale") : null,
        m.superseded_by ? el("span", { class: "v9-relay-badge", "data-tone": "muted" }, fullSuperseded ? `Superseded by ${m.superseded_by}` : "Superseded") : null,
      ]),
      m.age ? el("span", "v9-relay-age", m.age) : null,
    ]);
  }

  function markerInfo(tok) {
    if (tok.startsWith("(") && tok.endsWith(")")) return { kind: "wrap", num: Number(tok.slice(1, -1)) };
    return { kind: tok.endsWith(")") ? "rparen" : "dot", num: Number(tok.slice(0, -1)) };
  }

  function splitInlineNumbered(paraText) {
    const re = /(^|[\s:;(—-])((?:\d+[.)]|\(\d+\)))\s+/g;
    const hits = [];
    let match;
    while ((match = re.exec(paraText)) !== null) {
      const info = markerInfo(match[2]);
      if (Number.isInteger(info.num) && info.num >= 1) hits.push({ mStart: match.index + match[1].length, cStart: re.lastIndex, num: info.num, kind: info.kind });
    }
    let bestRun = null;
    for (let i = 0; i < hits.length; i++) {
      if (hits[i].num !== 1) continue;
      const run = [hits[i]];
      for (let j = i + 1; j < hits.length; j++) {
        const prev = run[run.length - 1];
        if (hits[j].kind === prev.kind && hits[j].num === prev.num + 1) run.push(hits[j]);
      }
      if (run.length >= 2) { bestRun = run; break; }
    }
    if (!bestRun) return null;
    const intro = paraText.slice(0, bestRun[0].mStart).trim();
    const introPunct = !intro || /[:;.!?—-]$/.test(intro);
    const items = [];
    for (let k = 0; k < bestRun.length; k++) {
      const end = k + 1 < bestRun.length ? bestRun[k + 1].mStart : paraText.length;
      if (bestRun[0].kind === "dot" && k > 0 && !introPunct && !/[.!?;,:)—-]\s+$/.test(paraText.slice(bestRun[k - 1].cStart, bestRun[k].mStart))) return null;
      const txt = paraText.slice(bestRun[k].cStart, end).trim();
      if (!txt) return null;
      items.push(txt);
    }
    return { intro, items };
  }

  function appendProseParagraph(host, paraText) {
    const split = splitInlineNumbered(paraText);
    if (!split) { host.appendChild(el("p", "v9-relay-prose", paraText)); return; }
    if (split.intro) host.appendChild(el("p", "v9-relay-prose", split.intro));
    host.appendChild(el("ol", "v9-relay-list", null, split.items.map((txt) => el("li", "", txt))));
  }

  function appendFormattedProse(host, text) {
    if (!host) return;
    const raw = String(text == null ? "" : text).replace(/\r\n?/g, "\n").trim();
    if (!raw) { host.appendChild(el("p", "v9-relay-prose", "No description provided.")); return; }
    const numLineRe = /^\s*((?:\d+[.)]|\(\d+\)))\s+(.+)$/;
    const bulLineRe = /^\s*[-*]\s+(.+)$/;
    raw.split(/\n{2,}/).forEach((block) => {
      let paraLines = [], listTag = "", listItems = [], listStart = 1;
      const flushPara = () => { if (paraLines.length) { appendProseParagraph(host, paraLines.join(" ")); paraLines = []; } };
      const flushList = () => {
        if (!listItems.length) return;
        const attrs = listTag === "ol" && listStart > 1 ? { class: "v9-relay-list", start: String(listStart) } : "v9-relay-list";
        host.appendChild(el(listTag, attrs, null, listItems.map((txt) => el("li", "", txt))));
        listTag = ""; listItems = []; listStart = 1;
      };
      block.split("\n").forEach((rawLine) => {
        const line = rawLine.trim();
        if (!line) return;
        const nm = line.match(numLineRe);
        if (nm) { flushPara(); if (listTag !== "ol") { flushList(); listTag = "ol"; listStart = markerInfo(nm[1]).num || 1; } listItems.push(nm[2].trim()); return; }
        const bm = line.match(bulLineRe);
        if (bm) { flushPara(); if (listTag !== "ul") { flushList(); listTag = "ul"; } listItems.push(bm[1].trim()); return; }
        flushList(); paraLines.push(line);
      });
      flushPara(); flushList();
    });
  }

  function buildNuggetSection(nuggetText) {
    const copyBtn = el("button", { type: "button", class: "v9-nav-btn v9-relay-copy-btn", "aria-label": "Copy technical nugget" }, "Copy");
    const copyTip = el("span", { class: "v9-relay-copy-tip", role: "status" });
    copyBtn.addEventListener("click", () => { handleCopyNugget(copyBtn, copyTip, nuggetText); });
    return el("section", "v9-relay-sec v9-relay-nugget-wrap", null, [
      el("div", "v9-relay-sec-hdr", null, [
        el("h3", "v9-relay-sec-lbl", "Technical Nugget"),
        el("span", "v9-relay-copy-wrap", null, [copyBtn, copyTip]),
      ]),
      el("pre", { class: "v9-relay-code", tabindex: "0" }, null, [el("code", "", nuggetText)]),
    ]);
  }

  function buildReferencesSection(refs) {
    const items = (Array.isArray(refs) ? refs : []).filter((r) => r && typeof r === "object").map((r) => {
      const commitTxt = r.repo_commit || r.commit || r.repo_sha || "";
      const spanTxt = r.path_span || r.path || r.span || "";
      const symTxt = String(r.symbol || "").trim();
      const symStatus = String(r.symbol_status || "").trim();
      const isSymStale = Boolean(r.symbol_stale || symStatus === "STALE SYMBOL" || symStatus === "SYMBOL_MISSING");
      const staleLabel = isSymStale ? (String(r.stale_label || "").trim() || "[STALE SYMBOL]") : "";
      return el("li", "v9-relay-ref-item", null, [
        el("div", "v9-relay-ref-main", null, [
          commitTxt ? el("code", "v9-relay-ref-commit", commitTxt) : null,
          spanTxt ? el("code", "v9-relay-ref-path", spanTxt) : null,
          symTxt ? el("code", "v9-relay-badge v9-relay-ref-symbol", symTxt.startsWith("#") ? symTxt : `#${symTxt}`) : null,
          isSymStale ? el("span", { class: "v9-relay-badge", "data-tone": "warn" }, staleLabel) : null,
          r.session_id ? el("span", { class: "v9-relay-badge", "data-tone": "muted" }, r.session_id) : null,
        ]),
        r.note ? el("p", "v9-relay-ref-note", r.note) : null,
      ]);
    });
    return el("section", "v9-relay-sec", null, [el("h3", "v9-relay-sec-lbl", "References"), el("ul", "v9-relay-ref-list", null, items)]);
  }

  function normalizeReceiptEntry(entry, names) {
    if (!entry || typeof entry !== "object") return entry;
    const pid = entry.project_id || "";
    const tag = entry.tag || (pid === "gemini" ? "@gemini" : "");
    const projectName = entry.project_name || (names && pid && names[pid]) || (pid === "gemini" ? "Google Gemini" : pid);
    const out = Object.assign({}, entry);
    if (projectName) out.project_name = projectName;
    if (tag) out.tag = tag;
    return out;
  }

  function normalizeReceiptBuckets(msg) {
    const m = msg && typeof msg === "object" ? msg : {};
    const names = m.target_names && typeof m.target_names === "object" ? m.target_names : {};
    const rd = m.receipt_details && typeof m.receipt_details === "object" ? m.receipt_details : null;
    if (rd) {
      const norm = (arr) => (Array.isArray(arr) ? arr : []).map((e) => normalizeReceiptEntry(e, names));
      const readOnly = norm(rd.read), accepted = norm(rd.accepted), replied = norm(rd.replied);
      return { read: [...readOnly, ...accepted, ...replied], read_only: readOnly, accepted, replied, skipped: norm(rd.skipped), unseen: norm(rd.unseen) };
    }
    const out = { read: [], read_only: [], accepted: [], replied: [], skipped: [], unseen: [] };
    const receipts = m.receipts && typeof m.receipts === "object" ? m.receipts : {};
    (Array.isArray(m.target_project_ids) ? m.target_project_ids : []).forEach((pid) => {
      const st = String((receipts[pid] && receipts[pid].status) || "unseen").toLowerCase();
      const entry = normalizeReceiptEntry({ project_id: pid, status: st }, names);
      if (st === "skipped") out.skipped.push(entry);
      else if (st === "accepted") { out.accepted.push(entry); out.read.push(entry); }
      else if (st === "replied") { out.replied.push(entry); out.read.push(entry); }
      else if (st === "read") { out.read_only.push(entry); out.read.push(entry); }
      else out.unseen.push(entry);
    });
    return out;
  }

  function formatRollupText(msg, buckets) {
    const b = buckets || normalizeReceiptBuckets(msg);
    const c = msg && msg.counts && typeof msg.counts === "object" ? msg.counts : {};
    const r = c.read != null ? Number(c.read) || 0 : b.read.length;
    const s = c.skipped != null ? Number(c.skipped) || 0 : b.skipped.length;
    const u = c.unseen != null ? Number(c.unseen) || 0 : b.unseen.length;
    return `Read ${r} · Skipped ${s} · Unseen ${u}`;
  }

  function buildReceiptGroupsNode(msg, opts) {
    const b = normalizeReceiptBuckets(msg);
    const compact = Boolean(opts && opts.compact);
    const defs = [["read", "Read", b.read_only], ["accepted", "Accepted", b.accepted], ["replied", "Replied", b.replied], ["skipped", "Skipped", b.skipped], ["unseen", "Unseen", b.unseen]];
    const groups = defs.filter(([, , items]) => items.length > 0).map(([key, label, items]) => {
      const chips = items.map((entry) => el("span", { class: "v9-relay-chip", "data-receipt": key }, entry.project_name || entry.tag || entry.slug || entry.project_id || "Project"));
      return el("div", "v9-relay-receipt-grp", null, [el("span", "v9-relay-receipt-lbl", `${label} (${items.length})`), ...chips]);
    });
    if (!groups.length) groups.push(el("span", "v9-meta-inline", "No recipient receipts recorded."));
    return el("div", compact ? "v9-relay-receipt-groups is-compact" : "v9-relay-receipt-groups", null, groups);
  }

  function buildReceiptDisclosure(msg, opts) {
    const o = opts && typeof opts === "object" ? opts : {};
    const rollup = o.summaryText || formatRollupText(msg);
    const cls = o.variant === "header" ? "v9-relay-rcpt-disclosure is-header" : "v9-relay-rcpt-disclosure";
    const summary = el("summary", "v9-relay-rcpt-summary", null, [el("span", { class: "v9-relay-rcpt-caret", "aria-hidden": "true" }), el("span", "v9-relay-rollup", rollup)]);
    summary.addEventListener("click", (ev) => { ev.stopPropagation(); });
    const details = el("details", { class: cls }, null, [summary, el("div", "v9-relay-rcpt-body", null, [buildReceiptGroupsNode(msg, { compact: true })])]);
    if (o.open) details.open = true;
    if (typeof o.onToggle === "function") details.addEventListener("toggle", () => { o.onToggle(Boolean(details.open)); });
    return details;
  }

  function buildReceiptsSection(msg) {
    const b = normalizeReceiptBuckets(msg);
    const total = b.read.length + b.skipped.length + b.unseen.length;
    const content = total > 6 ? buildReceiptDisclosure(msg, { summaryText: `All ${total} recipients · ${formatRollupText(msg, b)}` }) : buildReceiptGroupsNode(msg, { compact: false });
    return el("section", "v9-relay-sec", null, [el("h3", "v9-relay-sec-lbl", "Receipts"), content]);
  }

  function appendDetailContent(host, msg, includeHeader) {
    if (!host || !msg) return;
    if (includeHeader) {
      host.appendChild(el("header", "v9-relay-reader-hdr", null, [
        buildMetaTopRow(msg, true),
        el("h2", "v9-relay-reader-title", msg.summary || msg.header || "Relay Note"),
        el("div", "v9-relay-reader-meta", null, [el("div", "v9-relay-route", formatRouteLabel(msg)), buildReceiptDisclosure(msg, { variant: "header" })]),
      ]));
    }
    const proseWrap = el("div", "v9-relay-prose-wrap");
    appendFormattedProse(proseWrap, msg.what_and_why);
    host.appendChild(el("section", "v9-relay-sec", null, [el("h3", "v9-relay-sec-lbl", "What & Why"), proseWrap]));
    const nugget = String(msg.technical_nugget || "").trim();
    if (nugget) host.appendChild(buildNuggetSection(nugget));
    const refs = Array.isArray(msg.references) ? msg.references : [];
    if (refs.length) host.appendChild(buildReferencesSection(refs));
    host.appendChild(buildReceiptsSection(msg));
  }

  V9.RelayHelpers = {
    el, clearNode, supportsUntilFound, isCompactViewport, isGeminiMessage, filterMessagesLocally,
    legacyCopy, reportCopyState, handleCopyNugget, buildLockedCardNode, formatRouteLabel,
    parseAgeSeconds, isStatusStale, renderStatusStrip, buildMetaTopRow, appendFormattedProse,
    buildNuggetSection, buildReferencesSection, normalizeReceiptBuckets, buildReceiptGroupsNode,
    buildReceiptDisclosure, buildReceiptsSection, appendDetailContent,
  };
})();
