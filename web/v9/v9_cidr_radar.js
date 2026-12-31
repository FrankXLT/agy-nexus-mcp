/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 -- Doorway CIDR Radar & Recency Map (Safe DOM, 4-theme Quiet UI) */
(() => {
  "use strict";
  const root = typeof window !== "undefined" ? window : globalThis;
  const V9 = (root.AgyV9 = root.AgyV9 || root.V9 || {});
  if (!root.V9) root.V9 = V9;

  const SVG_NS = "http://www.w3.org/2000/svg";
  const Y_MIN = 0.3, Y_MAX = 43200, LOG_MIN = Math.log10(Y_MIN), LOG_MAX = Math.log10(Y_MAX);
  const Y_TICKS = [[0.3, "<1m", 0], [5, "5m", 0], [15, "15m", 0], [60, "1h", 0], [300, "5h", 1], [1440, "24h", 0], [10080, "7d", 1], [43200, "30d", 0]];
  const DOORWAYS = [["all", "All Doorways"], ["nexus", "External /mcp"], ["praxis", "Local /praxis"], ["web", "Studio /web"]];
  const ORDERS = [["ips", "Detected IPs"], ["traffic", "Traffic"], ["newest", "Newest Seen"], ["suspect", "Suspect First"]];
  const EXP_TABS = [
    ["nexus_env", "Nexus MCP Router (.env + JSON)", "nexus-cidr-allowlist.txt"],
    ["cf_block", "Cloudflare Block Rule + API", "cloudflare-block-rule.txt"],
    ["cf_allow", "Cloudflare Allowlist", "cloudflare-allowlist.txt"],
    ["nginx", "NPM Nginx", "nginx-cidr-rules.conf"],
  ];
  const COLS = [
    ["cidr", "CIDR Block", 0, 0], ["origin", "Origin \u00b7 ASN", 0, 1], ["ips", "IPs", 1, 0], ["ratio", "Approval Ratio", 0, 0],
    ["hits", "Hits", 1, 1], ["doorway", "Doorway & Caller", 0, 1], ["last_seen", "Last Seen", 1, 1], ["edge", "Edge & Router", 0, 0],
  ];
  const COLLATOR = new Intl.Collator(undefined, { numeric: true, sensitivity: "base" });
  const EMPTY_MSG = "No doorway connections recorded yet. Live traffic populates automatically.";
  const num = (v, fb = 0) => (v != null && Number.isFinite(Number(v)) ? Number(v) : fb);
  const clamp = (v, lo, hi) => Math.max(lo, Math.min(hi, v));
  const state = {
    radar: null, widthMode: "proportional", masked: false, doorway: "all", order: "ips", yDir: "live_top",
    soloCidr: "", sortCol: "ips", sortDir: "desc", statusMsg: "", statusTone: "info", selected: null,
    lastAnchor: null, lastBlock: null, expData: null, expTab: "nexus_env", expSeq: 0, actionSeq: 0,
    blockInFlight: false, observer: null, resizeTimer: 0, lastPlotW: 0, docBound: false, copyTick: false,
    card: null, pop: null, dlg: null, tbody: null, thead: null, sortSr: null,
  };

  const el = (tag, props, kids) => {
    const n = document.createElement(tag);
    if (props) for (const [k, v] of Object.entries(props)) {
      if (v == null || v === false) continue;
      if (k === "class") n.className = v;
      else if (k === "text") n.textContent = String(v);
      else if (k === "on") for (const [ev, fn] of Object.entries(v)) n.addEventListener(ev, fn);
      else n.setAttribute(k, v === true ? "" : String(v));
    }
    if (kids) for (const c of kids) if (c != null && c !== false) n.appendChild(typeof c === "string" ? document.createTextNode(c) : c);
    return n;
  };
  const svgEl = (tag, attrs, kids) => {
    const n = document.createElementNS(SVG_NS, tag);
    if (attrs) for (const [k, v] of Object.entries(attrs)) if (v != null) n.setAttribute(k, String(v));
    if (kids) for (const c of kids) if (c) n.appendChild(c);
    return n;
  };
  const btn = (text, cls, fn, attrs) => el("button", Object.assign({ type: "button", class: cls, text, on: { click: fn } }, attrs || {}));
  const seg = (aria, prefix, items, active, cls, onPick) => el("div", { class: "v9-cidr-seg", role: "group", "aria-label": aria }, [
    prefix ? el("span", { class: "v9-cidr-seg-lbl", text: prefix }) : null,
    ...items.map(([k, lbl]) => btn(lbl, cls, () => onPick(k), { "aria-pressed": String(active === k) })),
  ]);

  const maskAddr = (val, isCidr) => {
    const [ip, pfx] = String(val || "").split("/");
    if (!ip) return "";
    if (ip.includes(":")) {
      const p = ip.split(":").filter(Boolean);
      return `${p.slice(0, 2).join(":") || "0"}:\u2022\u2022\u2022${isCidr && pfx ? `:/${pfx}` : `:${p[p.length - 1] || ""}`}`;
    }
    const o = ip.split(".");
    return o.length === 4 ? `${o[0]}.${o[1]}.\u2022\u2022\u2022.${isCidr ? `0${pfx ? `/${pfx}` : ""}` : o[3]}` : String(val);
  };
  const fmtCidr = (c) => (state.masked ? (c.masked_cidr || maskAddr(c.cidr, true)) : String(c.cidr || ""));
  const fmtIp = (p) => (state.masked ? (p.masked_ip || maskAddr(p.ip, false)) : String(p.ip || ""));
  const fmtAgo = (m) => { const v = num(m); return v < 1 ? "<1m" : v < 60 ? `${Math.round(v)}m` : v < 1440 ? `${(v / 60).toFixed(v < 600 ? 1 : 0)}h` : `${Math.round(v / 1440)}d`; };
  const fmtOutcome = (o) => ({ blocked: "Blocked", denied: "Denied", handshake: "Handshake" }[o] || "Approved");
  const shortCidr = (txt, max = 18) => (txt.length > max ? `${txt.slice(0, max - 1)}\u2026` : txt);
  const slotRange = (n) => (n > 1 ? `#1..${n}` : "#1");
  const toggleSolo = (cidr) => { state.soloCidr = state.soloCidr === cidr ? "" : cidr; closePopover(false); renderCard(); };
  const isDeniedCidr = (c) => Boolean(c && !c.cf_blocked && (c.outcome === "denied" || Boolean(c.is_suspect)));
  const yForMin = (m, h, padT) => {
    const t = (Math.log10(clamp(num(m, Y_MAX), Y_MIN, Y_MAX)) - LOG_MIN) / (LOG_MAX - LOG_MIN);
    return padT + (state.yDir === "live_bottom" ? 1 - t : t) * h;
  };

  const parseTs = (v) => {
    if (v == null || v === "") return 0;
    const n = Number(v); if (Number.isFinite(n)) return n > 0 ? (n > 1e12 ? n / 1000 : n) : 0;
    const ms = Date.parse(String(v)); return Number.isFinite(ms) && ms > 0 ? ms / 1000 : 0;
  };
  const apiJson = async (subPath, init) => {
    if (typeof V9.apiFetch === "function") return V9.apiFetch(subPath, init);
    const base = typeof V9.getBasePath === "function" ? String(V9.getBasePath() || "").replace(/\/+$/, "") : "";
    const opts = Object.assign({ credentials: "same-origin" }, init || {});
    opts.headers = typeof V9.authHeaders === "function" ? V9.authHeaders(opts.headers) : Object.assign({}, opts.headers || {});
    const res = await fetch(`${base}${subPath}`, opts), data = await res.json().catch(() => ({}));
    if (!res.ok) throw Object.assign(new Error((data && data.error) || `HTTP ${res.status}`), { status: res.status });
    return data;
  };

  const normalizeRadar = (bundle) => {
    const raw = bundle && (bundle.doorway_cidr_radar || (Array.isArray(bundle.cidrs) ? bundle : null));
    if (!raw || typeof raw !== "object") return null;
    const cidrs = Array.isArray(raw.cidrs) ? raw.cidrs.filter((c) => c && c.cidr) : [];
    const s = raw.summary || {};
    return {
      schema_version: num(raw.schema_version, 1), generated_at: parseTs(raw.generated_at),
      cf_configured: Boolean(raw.cf_configured), is_demo: Boolean(raw.is_demo), cidrs,
      proxy_setup_hints: Array.isArray(raw.proxy_setup_hints) ? raw.proxy_setup_hints.map((h) => (h == null ? "" : String(h).trim())).filter(Boolean) : [],
      summary: {
        observed_cidrs: num(s.observed_cidrs, cidrs.length),
        unique_ips: num(s.unique_ips, cidrs.reduce((a, c) => a + num(c.ip_count, (c.ips || []).length), 0)),
        approval_ratio_pct: num(s.approval_ratio_pct, 0),
        new_external_24h: num(s.new_external_24h, cidrs.filter((c) => c.is_new_24h && !c.is_lan).length),
        unblocked_denied_cidrs: num(s.unblocked_denied_cidrs, cidrs.filter(isDeniedCidr).length),
        blocked_cidrs_count: num(s.blocked_cidrs_count, cidrs.filter((c) => c.cf_blocked).length),
      },
    };
  };

  const filteredCidrs = () => {
    if (!state.radar) return [];
    let list = state.radar.cidrs.slice();
    if (state.soloCidr && !list.some((c) => c.cidr === state.soloCidr)) state.soloCidr = "";
    if (state.doorway !== "all") list = list.filter((c) => num(c.doorways && c.doorways[state.doorway]) > 0 || c.primary_doorway === state.doorway);
    if (state.soloCidr) list = list.filter((c) => c.cidr === state.soloCidr);
    const sc = (x) => (isDeniedCidr(x) ? 1 : 0);
    return list.sort((a, b) => {
      if (state.order === "traffic") return (num(b.total_hits) - num(a.total_hits)) || (num(b.ip_count) - num(a.ip_count));
      if (state.order === "newest") return num(a.minutes_ago, Y_MAX) - num(b.minutes_ago, Y_MAX);
      if (state.order === "suspect") return (sc(b) - sc(a)) || (sc(a) ? num(b.denied) - num(a.denied) : 0) || (num(a.minutes_ago, Y_MAX) - num(b.minutes_ago, Y_MAX));
      return (num(b.ip_count) - num(a.ip_count)) || (num(b.total_hits) - num(a.total_hits));
    });
  };

  const computeLanes = (items, availW) => {
    const minW = 32;
    if (!items.length) return { lanes: [], plotW: Math.max(120, availW), overflow: false };
    if (items.length * minW > availW) {
      return { lanes: items.map((c, i) => ({ c, w: minW, x: i * minW, pct: 100 / items.length })), plotW: items.length * minW, overflow: true };
    }
    const wt = items.map((c) => (state.widthMode === "equal" ? 1 : Math.max(1, num(c.ip_count, (c.ips || []).length || 1))));
    const ws = new Array(items.length).fill(0), lk = new Array(items.length).fill(false);
    let remW = availW;
    for (let pass = 0; pass < items.length; pass++) {
      let remWt = 0, chg = false;
      for (let i = 0; i < items.length; i++) if (!lk[i]) remWt += wt[i];
      if (!remWt) break;
      for (let i = 0; i < items.length; i++) if (!lk[i] && (wt[i] / remWt) * remW < minW) { ws[i] = minW; lk[i] = true; remW -= minW; chg = true; }
      if (!chg) { for (let i = 0; i < items.length; i++) if (!lk[i]) ws[i] = (wt[i] / remWt) * remW; break; }
    }
    const sumW = ws.reduce((a, b) => a + b, 0) || 1;
    let cur = 0;
    return { lanes: items.map((c, i) => { const w = ws[i], x = cur; cur += w; return { c, w, x, pct: (w / sumW) * 100 }; }), plotW: cur, overflow: false };
  };

  const buildHeader = () => {
    const titleEl = el("h2", { id: "v9CidrRadarTitle", class: "v9-card-title", text: "Doorway CIDR Radar & Recency Map" });
    const leftKids = [el("div", { class: "v9-cidr-title-row" }, [titleEl, state.radar && state.radar.is_demo && el("span", { class: "v9-cidr-demo-chip", text: "Demo Preview" })])];
    root.V9?.PlotHelp?.attach?.("cidr_radar", titleEl);
    if (state.radar && state.radar.cidrs.length) {
      const s = state.radar.summary, pct = Number.isInteger(s.approval_ratio_pct) ? s.approval_ratio_pct.toFixed(0) : s.approval_ratio_pct.toFixed(1);
      const pill = (n, cls, lbl) => n > 0 && el("span", { class: `v9-cidr-stat-pill is-${cls}`, text: `${n} ${lbl}` });
      leftKids.push(el("div", { class: "v9-cidr-sub-row" }, [
        el("span", { class: "v9-card-sub v9-cidr-sub", text: `${s.observed_cidrs} CIDRs \u00b7 ${s.unique_ips} IPs \u00b7 ${pct}% approved` }),
        pill(s.new_external_24h, "warn", "new external"), pill(s.unblocked_denied_cidrs, "danger", "denied"), pill(s.blocked_cidrs_count, "muted", "blocked"),
      ]));
    }
    const hints = state.radar && Array.isArray(state.radar.proxy_setup_hints) ? state.radar.proxy_setup_hints : [];
    const dispHints = state.masked ? hints.map((h) => maskAddr(h, true)) : hints;
    if (dispHints.length) leftKids.push(el("div", { class: "v9-cidr-proxy-hint", text: `Cloudflare header seen from untrusted LAN peer ${dispHints.join(", ")} \u2014 add to AGY_TRUSTED_PROXIES to unwrap caller CIDRs.` }));
    return el("div", { class: "v9-card-head v9-cidr-head" }, [
      el("div", { class: "v9-cidr-head-left" }, leftKids),
      el("div", { class: "v9-cidr-head-right" }, [
        seg("Lane width scaling", "Width:", [["proportional", "Proportional IPs"], ["equal", "Equal Lanes"]], state.widthMode, "v9-cidr-seg-btn", (k) => { state.widthMode = k; renderCard(); }),
        btn(state.masked ? "CIDRs Masked" : "Mask CIDRs", "v9-cidr-btn", () => setMasked(!state.masked), { "aria-pressed": String(state.masked) }),
        btn("Export Verified CIDRs", "v9-cidr-btn", () => openExportModal()),
      ]),
    ]);
  };

  const buildBridge = () => {
    const ordMap = { ips: ["ips", "desc"], traffic: ["hits", "desc"], newest: ["last_seen", "asc"] };
    const kids = [
      seg("Filter by doorway", "", DOORWAYS, state.doorway, "v9-cidr-pill", (k) => { state.doorway = k; closePopover(false); renderCard(); }),
      seg("Order CIDR lanes", "", ORDERS, state.order, "v9-cidr-pill", (k) => { state.order = k; if (ordMap[k]) [state.sortCol, state.sortDir] = ordMap[k]; closePopover(false); renderCard(); }),
      seg("Vertical recency direction", "Y:", [["live_top", "Live Now Top"], ["live_bottom", "Live Bottom"]], state.yDir, "v9-cidr-seg-btn", (k) => { state.yDir = k; renderCard(); }),
    ];
    if (state.soloCidr) {
      const hit = state.radar.cidrs.find((c) => c.cidr === state.soloCidr);
      const lbl = hit ? fmtCidr(hit) : maskAddr(state.soloCidr, true);
      kids.push(btn("Show All", "v9-cidr-solo-pill", () => { state.soloCidr = ""; closePopover(false); renderCard(); }, { "aria-label": `Show all CIDRs, clear solo filter for ${lbl}`, title: `Clear solo filter: ${lbl}` }));
    }
    return el("div", { class: "v9-cidr-bridge-bar" }, kids);
  };

  const drawLaneHeader = (g, ln, x, padT) => {
    const c = ln.c, bw = Math.max(4, ln.w - 4), bx = x + 2, by = padT - 12, tx = x + ln.w / 2;
    const ipCnt = num(c.ip_count, (c.ips || []).length), cc = c.is_lan ? "LAN" : (c.country || "--");
    const fullHdr = `${cc} \u00b7 ${ipCnt} IPs`, hdrTxt = ln.w >= fullHdr.length * 6.8 + 4 ? fullHdr : ln.w >= 46 ? `${cc}\u00b7${ipCnt}` : cc;
    const hdr = svgEl("text", { x: tx.toFixed(1), y: (padT - 20).toFixed(1), "text-anchor": "middle", class: "v9-cidr-lane-hdr" }, [svgEl("title", null, [document.createTextNode(fullHdr)]), document.createTextNode(hdrTxt)]);
    hdr.addEventListener("click", () => toggleSolo(c.cidr));
    g.appendChild(hdr);
    const hasDn = isDeniedCidr(c);
    const [fl, shFl, flCls] = c.cf_blocked ? ["BLOCKED", "BLK", "is-blocked"] : hasDn ? [c.is_new_24h && ln.w >= 114 ? "NEW] [DENIED" : "DENIED", "DEN", "is-danger"] : c.is_new_24h ? ["NEW", "NEW", "is-warn"] : ["", "", ""];
    if (fl) {
      const fullTag = `[${fl}]`, tagTxt = ln.w >= fullTag.length * 6.8 + 2 ? fullTag : ln.w >= 38 ? `[${shFl}]` : shFl;
      g.appendChild(svgEl("text", { x: tx.toFixed(1), y: (padT - 34).toFixed(1), "text-anchor": "middle", class: `v9-cidr-lane-flag ${flCls}` }, [svgEl("title", null, [document.createTextNode(fullTag)]), document.createTextNode(tagTxt)]));
    }
    if (c.cf_blocked) { g.appendChild(svgEl("rect", { x: bx.toFixed(1), y: by, width: bw.toFixed(1), height: 5, rx: 1, class: "v9-cidr-bar-blk" })); return; }
    const ok = Math.max(0, num(c.approved)), hs = Math.max(0, num(c.handshake)), dn = Math.max(0, num(c.denied));
    const tot = (ok + hs + dn) || Math.max(1, num(c.total_hits, 1));
    let cur = bx;
    for (const [val, cls] of [[ok, "v9-cidr-bar-ok"], [hs, "v9-cidr-bar-hs"], [dn, "v9-cidr-bar-dn"]]) {
      if (!val) continue;
      const w = (val / tot) * bw;
      g.appendChild(svgEl("rect", { x: cur.toFixed(1), y: by, width: Math.max(1, w).toFixed(1), height: 5, class: cls }));
      cur += w;
    }
  };

  const buildPlot = (items, hostW, wrap) => {
    if (!items.length) { wrap.classList?.remove?.("is-scrollable"); wrap.appendChild(el("div", { class: "v9-cidr-empty", text: "No CIDRs match the active doorway or solo filter." })); return []; }
    const availW = Math.max(240, (wrap.clientWidth || hostW || 720) - 2), prelim = computeLanes(items, Math.max(120, availW - 60));
    const minLW = prelim.lanes.reduce((mn, l) => Math.min(mn, l.w), Infinity), rot = minLW < 112 || availW < 760;
    const estLen = (l) => (l.w >= 64 ? shortCidr(fmtCidr(l.c), 18) : `${shortCidr(fmtCidr(l.c), 15)} ${slotRange(num(l.c.ip_count, (l.c.ips || []).length))}`).length;
    const needL = rot ? Math.max(44, ...prelim.lanes.map((l) => Math.ceil(estLen(l) * 6.2 + 12 - (l.x + l.w / 2)))) : 44;
    const padL = rot ? clamp(needL, 44, Math.min(138, Math.max(44, availW - 136))) : 44, padR = 16, padT = 48, padB = rot ? 92 : 46, plotH = 244;
    const laneRes = computeLanes(items, Math.max(120, availW - padL - padR)), { lanes, plotW } = laneRes, needsScroll = Boolean(laneRes.overflow);
    wrap.classList?.toggle?.("is-scrollable", needsScroll);
    const totalW = needsScroll ? Math.ceil(padL + plotW + padR) : Math.floor(padL + plotW + padR), totalH = padT + plotH + padB;
    const svg = svgEl("svg", { class: "v9-cidr-svg", width: totalW, height: totalH, viewBox: `0 0 ${totalW} ${totalH}`, role: "img", "aria-label": `Doorway CIDR scatter map showing ${items.length} CIDR blocks` });
    const gG = svgEl("g"), gL = svgEl("g"), gT = svgEl("g"), gD = svgEl("g");
    for (const [m, lbl, hz] of Y_TICKS) {
      const y = yForMin(m, plotH, padT);
      gG.append(svgEl("line", { x1: padL, y1: y.toFixed(1), x2: (padL + plotW).toFixed(1), y2: y.toFixed(1), class: hz ? "v9-cidr-horizon" : "v9-cidr-grid-line" }),
        svgEl("text", { x: padL - 7, y: (y + 3.5).toFixed(1), "text-anchor": "end", class: "v9-cidr-axis-lbl" }, [document.createTextNode(lbl)]));
    }
    lanes.forEach((ln, idx) => {
      const lx = padL + ln.x, c = ln.c, ipCnt = num(c.ip_count, (c.ips || []).length), disp = fmtCidr(c), tx = lx + ln.w / 2, ty = padT + plotH + (rot ? 14 : 17);
      const bg = svgEl("rect", { x: lx.toFixed(1), y: padT, width: ln.w.toFixed(1), height: plotH, class: `v9-cidr-lane-bg${idx % 2 ? " is-alt" : ""}${state.soloCidr === c.cidr ? " is-solo" : ""}` });
      bg.addEventListener("click", () => toggleSolo(c.cidr));
      gL.appendChild(bg);
      if (idx > 0) gL.appendChild(svgEl("line", { x1: lx.toFixed(1), y1: padT, x2: lx.toFixed(1), y2: padT + plotH, class: "v9-cidr-lane-sep" }));
      drawLaneHeader(gL, ln, lx, padT);
      const twoLine = !rot || ln.w >= 54, range = slotRange(ipCnt);
      const tKids = [svgEl("title", null, [document.createTextNode(`${disp} (${range}, ${ipCnt} IPs, ${ln.pct.toFixed(0)}% width)`)])];
      if (twoLine) tKids.push(svgEl("tspan", { x: tx.toFixed(1), dy: "0" }, [document.createTextNode(shortCidr(disp, 18))]), svgEl("tspan", { x: tx.toFixed(1), dy: rot ? "13" : "14", class: "v9-cidr-x-sub" }, [document.createTextNode(`${range} (${ln.pct.toFixed(0)}%)`)]));
      else tKids.push(document.createTextNode(`${shortCidr(disp, 15)} ${range}`));
      const tNode = svgEl("text", { x: tx.toFixed(1), y: ty.toFixed(1), class: "v9-cidr-x-lbl", "text-anchor": rot ? "end" : "middle", transform: rot ? `rotate(-28 ${tx.toFixed(1)} ${ty.toFixed(1)})` : null, tabindex: "0", role: "button", "aria-label": `Solo lane ${disp}` }, tKids);
      tNode.addEventListener("click", () => toggleSolo(c.cidr));
      tNode.addEventListener("keydown", (ev) => { if (ev.key === "Enter" || ev.key === " ") { ev.preventDefault(); toggleSolo(c.cidr); } });
      gT.appendChild(tNode);
      const ips = (Array.isArray(c.ips) ? c.ips.slice() : []).sort((a, b) => num(a.slot) - num(b.slot)), ipPad = Math.min(10, Math.max(6, ln.w * 0.14));
      ips.forEach((p, pi) => {
        const cx = (ips.length <= 1 ? tx : lx + ipPad + (pi / (ips.length - 1)) * Math.max(0, ln.w - ipPad * 2)).toFixed(1), cy = yForMin(p.minutes_ago, plotH, padT).toFixed(1);
        const r = clamp(2.8 + 0.8 * Math.log10(Math.max(0, num(p.hits)) + 1), 2.8, 5.2), oc = c.cf_blocked ? "blocked" : (p.outcome || c.outcome || "approved");
        const dim = state.selected && !(state.selected.cidr === c.cidr && state.selected.ip === p.ip);
        const lbl = `${fmtIp(p)} in ${disp}, slot ${p.slot || pi + 1} of ${ipCnt}, ${fmtOutcome(oc)}, ${num(p.hits)} hits, seen ${fmtAgo(p.minutes_ago)} ago`;
        const dot = svgEl("circle", { cx, cy, r: r.toFixed(1), class: `v9-cidr-dot is-${oc}${dim ? " is-dim" : ""}` });
        const halo = svgEl("circle", { class: "v9-cidr-dot-hit", cx, cy, r: "11", fill: "transparent", stroke: "none", "pointer-events": "all" });
        const dotG = svgEl("g", { class: "v9-cidr-dot-g", tabindex: "0", role: "button", "aria-label": lbl }, [svgEl("title", null, [document.createTextNode(lbl)]), halo, dot]);
        const open = (ev) => { ev.stopPropagation(); openPopover(c, p, pi + 1, ipCnt, dot, dotG); };
        dotG.addEventListener("click", open);
        dotG.addEventListener("keydown", (ev) => { if (ev.key === "Enter" || ev.key === " ") { ev.preventDefault(); open(ev); } });
        gD.appendChild(dotG);
      });
    });
    svg.append(gG, gL, gT, gD); wrap.appendChild(svg);
    return lanes;
  };

  const buildLegend = () => {
    const it = (cls, txt) => el("span", { class: "v9-cidr-lg-item" }, [el("span", { class: `v9-cidr-swatch is-${cls}`, "aria-hidden": "true" }), el("span", { text: txt })]);
    return el("div", { class: "v9-cidr-foot" }, [
      it("approved", "Lease Success"), it("handshake", "Handshake / Re-Auth"), it("denied", "Denied / Probe"),
      it("blocked", "CF Blocked"), el("span", { class: "v9-cidr-foot-note", text: "1 dot = 1 IP (#1..#N) \u00b7 Tap lane or row to solo" }),
    ]);
  };

  const closePopover = (restore) => {
    state.selected = null;
    if (state.pop) state.pop.hidden = true;
    if (state.card) state.card.querySelectorAll(".v9-cidr-dot.is-dim").forEach((d) => d.classList.remove("is-dim"));
    if (restore && state.lastAnchor && state.lastAnchor.focus) state.lastAnchor.focus();
    state.lastAnchor = null;
  };

  const openPopover = (c, p, slotIdx, ipCnt, anchor, focusEl) => {
    state.selected = { cidr: c.cidr, ip: p.ip }; state.lastAnchor = focusEl || anchor;
    if (!state.pop) { state.pop = el("div", { id: "v9CidrPopover", hidden: true, role: "region", "aria-label": "Endpoint details" }); document.body.appendChild(state.pop); }
    const pop = state.pop, isDemo = Boolean(state.radar && state.radar.is_demo), act = c.cf_blocked ? "unblock" : "block";
    const row = (k, v) => [el("dt", { text: k }), el("dd", { text: v })];
    pop.textContent = "";
    pop.append(
      el("div", { class: "v9-cidr-pop-head" }, [el("span", { class: "v9-cidr-pop-title", text: `IP #${p.slot || slotIdx} of ${ipCnt}` }), btn("\u00d7", "v9-cidr-btn v9-cidr-btn-sm", () => closePopover(true), { "aria-label": "Close details" })]),
      el("dl", { class: "v9-cidr-pop-grid" }, [
        ...row("IP Address", fmtIp(p)), ...row("CIDR Block", fmtCidr(c)), ...row("Origin", `${c.country || "--"} \u00b7 ${c.asn || "Unknown"}`),
        ...row("Counts", `${num(p.approved)} ok / ${num(p.handshake)} hs / ${num(p.denied)} den`),
        ...row("Outcome", `${fmtOutcome(c.cf_blocked ? "blocked" : p.outcome)} (${p.outcome_code || "OK"})`), ...row("Lease ID", p.lease_id || "No valid lease"),
      ]),
      el("div", { class: "v9-cidr-pop-actions" }, [
        btn("Solo CIDR Lane", "v9-cidr-btn v9-cidr-btn-sm", () => { state.soloCidr = c.cidr; closePopover(false); renderCard(); }),
        btn(act === "unblock" ? "Unblock" : "Block CIDR at Cloudflare", `v9-cidr-btn v9-cidr-btn-sm${act === "block" ? " v9-cidr-btn-danger" : ""}`, () => runBlockAction(c, act), {
          disabled: isDemo || Boolean(c.is_lan), title: isDemo ? "Unavailable in demo preview" : c.is_lan ? "LAN CIDR blocks cannot be blocked at edge" : null,
        }),
      ]),
    );
    pop.hidden = false;
    const r = anchor.getBoundingClientRect(), pr = pop.getBoundingClientRect();
    pop.style.left = `${Math.round(clamp(r.right + 10, 8, Math.max(8, window.innerWidth - pr.width - 8)))}px`;
    pop.style.top = `${Math.round(clamp(r.top - 8, 8, Math.max(8, window.innerHeight - pr.height - 8)))}px`;
  };

  const runBlockAction = async (c, action) => {
    if (!state.radar || state.radar.is_demo || c.is_lan || state.blockInFlight) return;
    const seq = ++state.actionSeq; state.blockInFlight = true;
    try {
      const data = (await apiJson("/web/api/security/cidr/block", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ cidr: c.cidr, action }) })) || {};
      if (seq !== state.actionSeq) return;
      if (data.radar) state.radar = normalizeRadar(data.radar) || state.radar;
      state.statusTone = data.mode === "local_flagged" ? "warn" : "ok";
      state.statusMsg = data.message || `${action === "unblock" ? "Unblocked" : "Blocked"} ${fmtCidr(c)}.`;
      closePopover(false); renderCard();
      if (action === "block" && data.mode === "local_flagged") { state.lastBlock = { cidr: c.cidr, waf_expression: data.waf_expression || "", curl_command: data.curl_command || "" }; openExportModal("cf_block"); }
      else if (state.lastBlock && state.lastBlock.cidr === c.cidr) state.lastBlock = null;
    } catch (err) {
      if (seq !== state.actionSeq) return;
      state.statusTone = "danger"; state.statusMsg = `Cloudflare action failed: ${err && err.message ? err.message : "request error"}.`; renderCard();
    } finally { if (seq === state.actionSeq) state.blockInFlight = false; }
  };

  const applyTableSort = (announce) => {
    if (!state.tbody || !state.thead) return;
    const col = state.sortCol, dir = state.sortDir === "asc" ? 1 : -1, isNum = /^(ips|ratio|hits|last_seen)$/.test(col);
    const val = (tr) => (tr.querySelector(`td[data-col="${col}"]`) || {}).getAttribute?.("data-value") || "";
    const rows = Array.from(state.tbody.querySelectorAll("tr")).sort((a, b) => (isNum ? num(val(a)) - num(val(b)) : COLLATOR.compare(val(a), val(b))) * dir);
    for (const tr of rows) {
      if (typeof state.tbody.moveBefore === "function") { try { state.tbody.moveBefore(tr, null); continue; } catch (_e) { /* fallback */ } }
      state.tbody.appendChild(tr);
    }
    let activeLbl = col;
    state.thead.querySelectorAll("th[data-col]").forEach((th) => {
      const ind = th.querySelector(".v9-cidr-sort-ind");
      if (th.getAttribute("data-col") === col) {
        th.setAttribute("aria-sort", state.sortDir === "asc" ? "ascending" : "descending");
        if (ind) ind.textContent = state.sortDir === "asc" ? "\u2191" : "\u2193";
        activeLbl = (th.querySelector("span") || {}).textContent || col;
      } else { th.removeAttribute("aria-sort"); if (ind) ind.textContent = "\u2195"; }
    });
    if (announce && state.sortSr) state.sortSr.textContent = `Sorted by ${activeLbl}, ${state.sortDir === "asc" ? "ascending" : "descending"}`;
  };

  const buildTable = (lanes) => {
    const wrap = el("div", { class: "va-table-wrap v9-cidr-table-wrap", role: "region", tabindex: "0", "aria-labelledby": "v9CidrTableCap" });
    const colCls = (isNum, isProg) => [isNum && "num", isProg && "v9-cidr-col-prog"].filter(Boolean).join(" ") || null;
    const thead = el("thead", null, [el("tr", null, COLS.map(([k, lbl, isNum, isProg]) => el("th", { scope: "col", class: colCls(isNum, isProg), "data-col": k }, [
      el("button", { type: "button", class: "v9-cidr-sort-btn", "aria-description": "Sortable", on: { click: () => {
        state.sortDir = state.sortCol === k ? (state.sortDir === "asc" ? "desc" : "asc") : (isNum || k === "ratio" ? "desc" : "asc");
        state.sortCol = k; applyTableSort(true);
      } } }, [el("span", { text: lbl }), el("span", { class: "v9-cidr-sort-ind", "aria-hidden": "true", text: "\u2195" })]),
    ])))]);
    const tbody = el("tbody"), isDemo = Boolean(state.radar && state.radar.is_demo);
    const td = (col, val, kids, cls) => el("td", { "data-col": col, "data-value": val, class: cls || null }, kids);
    for (const ln of lanes) {
      const c = ln.c, disp = fmtCidr(c), ipCnt = num(c.ip_count, (c.ips || []).length), ratio = clamp(num(c.approval_ratio_pct), 0, 100);
      const tone = c.cf_blocked ? "blocked" : ratio < 70 ? "danger" : ratio < 90 ? "warn" : "";
      const badges = [c.is_new_24h && el("span", { class: "v9-cidr-badge is-new", text: "New CIDR" }), isDeniedCidr(c) && el("span", { class: "v9-cidr-badge is-denied", text: "Denied" }), c.cf_blocked && el("span", { class: "v9-cidr-badge is-blocked", text: "CF Blocked" })].filter(Boolean);
      const originTxt = c.is_lan ? "LAN \u00b7 Local" : `${c.country || "--"} \u00b7 ${c.asn || "Unknown"}`, edgeTxt = c.is_lan ? "LAN" : (c.cf_blocked ? "Unblock" : "Block at CF");
      const edgeCell = c.is_lan ? el("span", { class: "v9-cidr-badge is-lan", text: "LAN" }) : btn(isDemo ? (c.cf_blocked ? "Blocked (Demo)" : "Demo") : edgeTxt, `v9-cidr-btn v9-cidr-btn-sm${c.cf_blocked ? "" : " v9-cidr-btn-danger"}`, () => runBlockAction(c, c.cf_blocked ? "unblock" : "block"), { disabled: isDemo, title: isDemo ? "Cloudflare actions are disabled in demo mode" : null });
      const cal = el("div", { class: "v9-cidr-cal" }, [el("div", { class: "v9-cidr-cal-rail", "aria-hidden": "true" }, [el("div", { class: `v9-cidr-cal-fill${tone ? ` is-${tone}` : ""}`, style: `inline-size:${ratio.toFixed(1)}%` })]), el("span", { class: "v9-cidr-cal-txt", text: `${ratio.toFixed(1)}%` })]);
      tbody.appendChild(el("tr", { class: state.soloCidr === c.cidr ? "is-solo" : null, on: { click: (ev) => { if (ev.target && ev.target.closest && ev.target.closest("button, a")) return; toggleSolo(c.cidr); } } }, [
        td("cidr", disp, [el("div", { class: "v9-cidr-cell-stack" }, [el("span", { text: disp }), badges.length ? el("div", { class: "v9-cidr-badges" }, badges) : null])]),
        td("origin", originTxt, [originTxt], "v9-cidr-col-prog"), td("ips", ipCnt, [String(ipCnt), el("span", { class: "v9-cidr-ips-pct", text: ` \u00b7 ${ln.pct.toFixed(0)}%` })], "num"), td("ratio", ratio, [cal]),
        td("hits", num(c.total_hits), [el("span", { title: `${num(c.approved)} ok / ${num(c.handshake)} hs / ${num(c.denied)} den`, text: String(num(c.total_hits)) })], "num v9-cidr-col-prog"),
        td("doorway", `${c.primary_doorway || "nexus"} ${c.primary_caller || ""}`, [`${c.primary_doorway || "nexus"} \u00b7 ${c.primary_caller || "Client"}`], "v9-cidr-col-prog"),
        td("last_seen", num(c.minutes_ago, Y_MAX), [fmtAgo(c.minutes_ago)], "num v9-cidr-col-prog"), td("edge", edgeTxt, [edgeCell]),
      ]));
    }
    state.thead = thead; state.tbody = tbody;
    wrap.appendChild(el("table", { class: "v9-cidr-table" }, [el("caption", { id: "v9CidrTableCap", text: "Observed Doorway CIDR Blocks" }), thead, tbody]));
    applyTableSort(false);
    return wrap;
  };

  const buildDemoExport = () => {
    const ext = (state.radar ? state.radar.cidrs : []).filter((c) => !c.is_lan);
    const verified = ext.filter((c) => !c.cf_blocked && c.outcome === "approved").map((c) => fmtCidr(c));
    const denied = ext.filter((c) => c.cf_blocked || c.outcome === "denied").map((c) => fmtCidr(c));
    const extra = !state.masked && state.lastBlock ? `\n\n# Latest local_flagged rule (${state.lastBlock.cidr})\n${state.lastBlock.waf_expression}\n${state.lastBlock.curl_command}` : "";
    return {
      nexus_env: `# .env\n# Set AGY_TRUSTED_PROXIES=<proxy_ip>/32\nTRUSTED_PROXIES=\nTRUSTED_CALLER_CIDRS=${verified.join(",")}\n\n# JSON\n${JSON.stringify({ trusted_proxies: [], trusted_caller_cidrs: verified }, null, 2)}`,
      cf_block: `# Cloudflare WAF expression\n${denied.length ? `(ip.src in {${denied.join(" ")}})` : "# No denied CIDRs queued"}\n\n# API snippet\ncurl -X POST https://api.cloudflare.com/client/v4/zones/$ZONE_ID/rulesets/...${extra}`,
      cf_allow: verified.length ? `# Cloudflare WAF expression\n(ip.src in {${verified.join(" ")}})` : "# No verified external CIDRs",
      nginx: ["# verified clean", ...verified.map((c) => `allow ${c};`), "# blocked", ...denied.map((c) => `deny ${c};`)].join("\n"),
    };
  };

  const ensureDialog = () => {
    if (state.dlg) return state.dlg;
    const dlg = el("dialog", { class: "v9-cidr-dialog", closedby: "any", "aria-labelledby": "v9CidrDlgTitle" });
    let downOut = false;
    const out = (ev) => { const r = dlg.getBoundingClientRect(); return ev.clientX < r.left || ev.clientX > r.right || ev.clientY < r.top || ev.clientY > r.bottom; };
    dlg.addEventListener("pointerdown", (ev) => { downOut = ev.target === dlg && out(ev); });
    dlg.addEventListener("pointerup", (ev) => { if (downOut && ev.target === dlg && out(ev)) dlg.close(); downOut = false; });
    dlg.addEventListener("close", () => { downOut = false; });
    state.dlg = dlg; document.body.appendChild(dlg); return dlg;
  };
  const copyText = (txt, statusNode) => {
    const done = (ok) => { state.copyTick = !state.copyTick; statusNode.textContent = (ok ? "Copied" : "Copy failed") + (state.copyTick ? "\u00a0" : ""); };
    const fb = () => {
      const ta = el("textarea", { class: "v9-cidr-sr", "aria-hidden": "true" }); ta.value = txt; document.body.appendChild(ta); ta.select();
      let ok = false; try { ok = document.execCommand("copy"); } catch (_e) { ok = false; } ta.remove(); done(ok);
    };
    if (navigator.clipboard && navigator.clipboard.writeText) navigator.clipboard.writeText(txt).then(() => done(true), fb); else fb();
  };

  const renderDialog = () => {
    const dlg = ensureDialog(), cur = EXP_TABS.find((t) => t[0] === state.expTab) || EXP_TABS[0];
    const bodyTxt = (state.expData && state.expData[state.expTab]) || "Loading export preview...";
    const copySr = el("span", { class: "v9-cidr-copy-msg", role: "status", "aria-live": "polite" });
    dlg.textContent = "";
    dlg.appendChild(el("div", { class: "v9-cidr-dlg-body" }, [
      el("div", { class: "v9-cidr-dlg-head" }, [el("h3", { id: "v9CidrDlgTitle", class: "v9-cidr-dlg-title", text: "Export Verified CIDRs" }), el("form", { method: "dialog" }, [el("button", { type: "submit", class: "v9-cidr-btn v9-cidr-btn-sm", text: "Close" })])]),
      el("div", { class: "v9-cidr-tabs", role: "tablist", "aria-label": "Export formats" }, EXP_TABS.map(([k, lbl]) => btn(lbl, "v9-cidr-pill", () => { state.expTab = k; renderDialog(); }, { role: "tab", "aria-selected": String(state.expTab === k) }))),
      el("pre", { class: "v9-cidr-pre", tabindex: "0", text: bodyTxt }),
      el("div", { class: "v9-cidr-dlg-foot" }, [copySr, el("div", { class: "v9-cidr-dlg-actions" }, [
        btn("Copy", "v9-cidr-btn", () => copyText(bodyTxt, copySr)),
        btn("Download", "v9-cidr-btn", () => {
          const url = URL.createObjectURL(new Blob([bodyTxt], { type: "text/plain;charset=utf-8" }));
          const a = el("a", { href: url, download: cur[2] });
          document.body.appendChild(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(url), 1000);
        }),
      ])]),
    ]));
  };

  const openExportModal = async (initialTab) => {
    if (initialTab && EXP_TABS.some((t) => t[0] === initialTab)) state.expTab = initialTab;
    const dlg = ensureDialog(), maskKey = state.masked ? 1 : 0, seq = ++state.expSeq;
    state.expData = (state.radar && state.radar.is_demo) ? buildDemoExport() : null;
    renderDialog(); if (!dlg.open) dlg.showModal();
    if (!state.radar || state.radar.is_demo) return;
    try {
      const d = (await apiJson(`/web/api/security/cidr/export?mask=${maskKey}`)) || {};
      if (seq !== state.expSeq || !dlg.open) return;
      const t = d.tabs && typeof d.tabs === "object" ? d.tabs : {}, nr = d.nexus_env || d.nexus_router || t.nexus_router, nx = d.nginx || d.npm_nginx || t.npm_nginx;
      const pair = (v, ks) => (typeof v === "string" ? v : v && typeof v === "object" ? ks.map(([k, h]) => v[k] && `${h}\n${typeof v[k] === "string" ? v[k] : JSON.stringify(v[k], null, 2)}`).filter(Boolean).join("\n\n") : "");
      const cfK = [["waf_expression", "# Cloudflare WAF expression"], ["curl_command", "# API snippet"]], extra = !maskKey && state.lastBlock ? `# Latest local_flagged rule (${state.lastBlock.cidr})\n${state.lastBlock.waf_expression}\n${state.lastBlock.curl_command}` : "";
      const envRaw = pair(nr, [["env", "# .env"], ["json", "# JSON"]]), envTxt = envRaw && !/#\s*Set AGY_TRUSTED_PROXIES=/.test(envRaw) ? envRaw.replace(/^(TRUSTED_PROXIES=)[ \t]*$/m, "# Set AGY_TRUSTED_PROXIES=<proxy_ip>/32\n$1") : envRaw;
      state.expData = { nexus_env: envTxt || JSON.stringify(d, null, 2), cf_block: [pair(d.cf_block || d.cloudflare_block || t.cloudflare_block, cfK), extra].filter(Boolean).join("\n\n") || "# No blocked CIDRs queued", cf_allow: pair(d.cf_allow || d.cloudflare_allow || d.cloudflare_allowlist || t.cloudflare_allow || t.cloudflare_allowlist, cfK) || "# No verified external CIDRs", nginx: (typeof nx === "string" ? nx : nx && typeof nx === "object" && typeof nx.allow_deny === "string" ? nx.allow_deny : "") || "# No CIDR rules generated" };
    } catch (err) {
      if (seq !== state.expSeq || !dlg.open) return;
      const m = `# Export unavailable (${err && err.message ? err.message : "request error"}). Re-authenticate and retry.`; state.expData = { nexus_env: m, cf_block: m, cf_allow: m, nginx: m };
    }
    renderDialog();
  };

  const renderCard = () => {
    const card = state.card; if (!card) return;
    card.textContent = ""; state.sortSr = el("div", { class: "v9-cidr-sr", role: "status", "aria-live": "polite" });
    card.appendChild(buildHeader());
    if (state.statusMsg) card.appendChild(el("div", { class: `v9-cidr-banner is-${state.statusTone}`, role: "status" }, [el("span", { text: state.statusMsg }), btn("Dismiss", "v9-cidr-btn v9-cidr-btn-sm", () => { state.statusMsg = ""; renderCard(); })]));
    if (!state.radar || !state.radar.cidrs.length) { card.append(el("div", { class: "v9-cidr-empty", text: EMPTY_MSG }), state.sortSr); return; }
    const hostW = Math.max(300, card.clientWidth ? card.clientWidth - 28 : 720); state.lastPlotW = hostW;
    const wrap = el("div", { class: "v9-cidr-plot-wrap" }), shell = el("div", { class: "v9-cidr-plot-shell" }, [wrap]);
    card.appendChild(shell);
    const lanes = buildPlot(filteredCidrs(), hostW, wrap);
    card.append(buildBridge(), buildTable(lanes), buildLegend(), state.sortSr);
  };
  const render = (bundle) => {
    const card = document.getElementById("v9CidrRadarCard"); if (!card) return;
    state.card = card;
    if (!state.docBound) {
      state.docBound = true;
      document.addEventListener("keydown", (ev) => { if (ev.key === "Escape" && state.pop && !state.pop.hidden) closePopover(true); });
      document.addEventListener("click", (ev) => { if (state.pop && !state.pop.hidden && !state.pop.contains(ev.target)) closePopover(false); });
    }
    state.radar = normalizeRadar(bundle); renderCard();
    if (state.observer) state.observer.disconnect();
    if (typeof ResizeObserver !== "undefined") {
      state.observer = new ResizeObserver(() => {
        clearTimeout(state.resizeTimer);
        state.resizeTimer = setTimeout(() => {
          if (!state.card || !state.radar) return;
          const nextW = Math.max(300, state.card.clientWidth ? state.card.clientWidth - 28 : 720);
          if (Math.abs(nextW - state.lastPlotW) >= 8) renderCard();
        }, 90);
      });
      state.observer.observe(card);
    }
  };
  const reset = () => {
    clearTimeout(state.resizeTimer); if (state.observer) { state.observer.disconnect(); state.observer = null; }
    state.expSeq += 1; state.actionSeq += 1; closePopover(false); if (state.dlg && state.dlg.open) state.dlg.close();
    Object.assign(state, { radar: null, soloCidr: "", doorway: "all", order: "ips", yDir: "live_top", widthMode: "proportional", statusMsg: "", lastBlock: null, expData: null, blockInFlight: false, sortCol: "ips", sortDir: "desc", lastPlotW: 0 });
    if (state.card) state.card.textContent = "";
  };
  const setMasked = (bool) => { state.masked = Boolean(bool); closePopover(false); renderCard(); if (state.dlg && state.dlg.open) openExportModal(state.expTab); };
  V9.CidrRadar = { render, reset, openExportModal, isMasked: () => state.masked, setMasked };
})();
