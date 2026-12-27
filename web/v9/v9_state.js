/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 — Slim Core Utilities, Shared State & Standalone VM Fallback */
((global) => {
  const lsGet = (k) => { try { return localStorage.getItem(k); } catch (_e) { return null; } }, lsSet = (k, v) => { try { localStorage.setItem(k, String(v)); } catch (_e) {} }, lsDel = (k) => { try { localStorage.removeItem(k); } catch (_e) {} };
  const VALID_PALETTES = new Set(["maritime", "fjord", "jade", "telemetry"]), VALID_APPEARANCES = new Set(["light", "dark", "auto"]), VALID_CARET_MODES = new Set(["avg", "lowest", "off"]), VALID_CORNERS = new Set(["sharp", "subtle", "rounded"]), VALID_RES = new Set(["6h", "12h", "1d", "2d", "1w", "2w", "1mo"]);
  const MARITIME_LIGHT = ["#2563EB", "#0D9488", "#6D28D9", "#4F46E5", "#0284C7", "#059669", "#0891B2", "#8B5CF6"], MARITIME_DARK = ["#60A5FA", "#2DD4BF", "#A78BFA", "#818CF8", "#38BDF8", "#34D399", "#22D3EE", "#C4B5FD"], GEMINI_SESSION_LIGHT = ["#2563EB", "#0284C7", "#0D9488", "#3B82F6", "#64748B"], GEMINI_SESSION_DARK = ["#60A5FA", "#38BDF8", "#2DD4BF", "#93C5FD", "#94A3B8"];
  const THEME_COLORS = { white: "#FFFFFF", paper: "#F6F4EF", "dark-paper": "#161513", dark: "#090D16" };
  const rawParams = new URLSearchParams(window.location.search), urlDemo = rawParams.get("demo") === "1", urlPass = rawParams.get("pass") || "";
  if (urlPass && window.history && typeof window.history.replaceState === "function") { rawParams.delete("pass"); const qs = rawParams.toString(); window.history.replaceState(null, "", `${window.location.pathname}${qs ? `?${qs}` : ""}${window.location.hash}`); }
  const urlParams = new URLSearchParams(window.location.search);
  const isStaticShowcase = () => Boolean(window.AGY_STATIC_SHOWCASE) || window.location.hostname.endsWith(".github.io");
  lsDel("nexus_passphrase"); try { sessionStorage.removeItem("nexus_passphrase"); } catch (_e) {}
  const rawBoot = (global && global.window && global.window.__AGY_BOOT_AUTH) || (global && global.__AGY_BOOT_AUTH), bootAuth = rawBoot && typeof rawBoot === "object" ? rawBoot : {};
  const LEGACY_RL = "re" + "lay", VALID_COCKPIT = new Set(["analytics", "billing", "handoffs", "relays", "docs", "git"]);
  const normalizeCockpitHash = (rawHash) => { const h = String(rawHash || "").trim().toLowerCase().replace(/^#/, ""); return (h === "pools" || h === "pools_billing" || h === "pools-billing" || h === "billing-metrics" || h === "billing_metrics" || h === "billing") ? "billing" : (h === "workspace" || h === "workspaces" || h === "files" || h === "captures") ? "docs" : (h === "notes" || h === LEGACY_RL || h === "relays") ? "relays" : (h === "handoff" || h === "handoffs") ? "handoffs" : (h === "git" || h === "git-cockpit" || h === "git_cockpit" || h === "branches") ? "git" : (VALID_COCKPIT.has(h) ? h : "analytics"); };
  const urlProj = (urlParams.get("project") || "").trim(), urlSess = (urlParams.get("session") || "").trim(), urlView = (urlParams.get("view") || "").trim();
  const safeSess = /^[a-zA-Z0-9_-]{1,64}$/.test(urlSess) ? urlSess : null;
  const initCockpit = window.location.hash ? normalizeCockpitHash(window.location.hash) : (urlView ? normalizeCockpitHash(urlView) : (safeSess ? "docs" : "analytics"));
  const initSurface = (initCockpit === "docs" || initCockpit === "relays") ? "workspace" : (initCockpit === "billing" ? "billing" : "analytics");
  const loadPools = () => { try { const p = JSON.parse(lsGet("nexus_v9_pacer_pools") || "null"); if (p && typeof p === "object") return { google: p.google !== false, partner: p.partner !== false, api: p.api === true }; } catch (_e) {} return { google: true, partner: true, api: false }; };
  const state = {
    theme: lsGet("nexus_v9_theme") || "white",
    palette: VALID_PALETTES.has(lsGet("nexus_v9_palette")) ? lsGet("nexus_v9_palette") : "maritime",
    appearance: VALID_APPEARANCES.has(lsGet("nexus_v9_appearance")) ? lsGet("nexus_v9_appearance") : "light",
    density: (lsGet("nexus_v9_density") === "d3" || lsGet("nexus_v9_density") === "d4") ? "d3" : "d2", corners: VALID_CORNERS.has(lsGet("nexus_v9_corners")) ? lsGet("nexus_v9_corners") : "sharp",
    cockpitView: initCockpit, surfaceView: initSurface, wsSubView: initCockpit === "relays" ? "notes" : "docs",
    metric: "steps", timeframe: "month", mode: "to_date", horizonMode: "to_date", offset: 0, anchorDate: (urlParams.get("anchor_date") || "").trim(),
    clockFormat: "auto", dateFormat: "auto", usdStyle: "auto", creditsPurchasedUsd: null, effectivePlanCostUsd: null,
    demoMode: isStaticShowcase() || urlDemo || (!urlPass && lsGet("nexus_demo_mode") === "1"), passphrase: "", authBoot: bootAuth,
    sessionUnlocked: Boolean(bootAuth.unlocked || bootAuth.session_unlocked || global?.window?.__V9_EARLY_AUTH?.unlocked),
    hasPasskeys: Boolean(bootAuth.has_passkeys), authMethod: "", bundle: null, releaseMeta: null, releaseInfo: null, updateOptOut: null,
    pacerPools: loadPools(), modelCaretMode: VALID_CARET_MODES.has(lsGet("nexus_v9_model_caret")) ? lsGet("nexus_v9_model_caret") : "avg",
    soloModel: "", soloSubagent: "", soloProject: urlProj, selectedProjectId: urlProj,
    heatWeeks: window.innerWidth <= 560 ? 26 : 53, heatPinned: false, heatSelectedDate: "", heatPeriodKey: "",
    wsMode: "split", docMode: "rendered", railOpen: false, railPinned: lsGet("nexus_v9_rail_pinned") === "1",
    openProjects: new Set(), showAllSessionsForProject: new Set(), projectCapturesLoaded: new Set(), projectCapturesPending: new Set(), projectCaptureCounts: {},
    wsTree: null, wsTreePending: null, selectedSession: safeSess, bucket: null,
    currentDocPath: "", comparePair: null, pendingArtifact: "", notesData: null, notesFilter: "all", notesSelectedId: "",
  };
  const getBasePath = () => window.location.pathname.replace(/\/web(?:\/v9)?(?:\/index\.html)?\/?$/, "");
  const toAssetUrl = (rel) => { const c = String(rel || "").replace(/^\.?\/+/, "").replace(/^web\/+/, ""); return isStaticShowcase() ? `./${c}` : `${getBasePath()}/web/${c}`; };
  function toAbsUrl(u) {
    const s = String(u || "").replace(/[\u0000-\u0020\u007f]+/g, "").trim();
    if (!s || s.startsWith("//") || s.includes("\\")) return "";
    const isHttp = (x) => /^https?:\/\//i.test(x);
    if (/^[a-zA-Z][a-zA-Z0-9+.-]*:/.test(s)) return isHttp(s) ? s : "";
    const href = window.location && typeof window.location.href === "string" ? window.location.href : "";
    if (typeof URL === "function" && href) { try { const r = new URL(s, href).href; return isHttp(r) ? r : ""; } catch (_e) {} }
    if (s.startsWith("./") && href) return `${href.split(/[?#]/)[0].replace(/[^/]*$/, "")}${s.slice(2)}`;
    const origin = window.location && typeof window.location.origin === "string" ? window.location.origin : "";
    return origin ? `${origin}${s.startsWith("/") ? "" : "/"}${s}` : "";
  }
  function syncUrlState(extra) {
    if (!window.history || typeof window.history.replaceState !== "function") return;
    const p = new URLSearchParams(window.location.search);
    if (state.demoMode && !isStaticShowcase()) p.set("demo", "1"); else p.delete("demo");
    if (state.soloProject) p.set("project", state.soloProject); else p.delete("project");
    if (state.anchorDate) p.set("anchor_date", state.anchorDate); else p.delete("anchor_date");
    const rawRes = String((extra?.res !== undefined ? extra.res : (state.preferredResolution !== undefined ? state.preferredResolution : state.resolution)) || "").trim().toLowerCase();
    if (VALID_RES.has(rawRes)) p.set("res", rawRes); else p.delete("res");
    p.delete("resolution");
    const rawView = state.cockpitView || (state.surfaceView === "workspace" ? (state.wsSubView === "notes" ? "relays" : "docs") : state.surfaceView);
    const view = normalizeCockpitHash(rawView);
    state.cockpitView = view;
    if (view === "docs" && state.selectedSession) p.set("session", state.selectedSession); else p.delete("session");
    const qs = p.toString();
    window.history.replaceState(null, "", `${window.location.pathname}${qs ? `?${qs}` : ""}#${view}`);
  }
  const escHtml = (v) => String(v == null ? "" : v).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;").replace(/'/g, "&#39;");
  const fmtNum = (v) => { const n = Number(v || 0); if (!Number.isFinite(n)) return "0"; const a = Math.abs(n); return a >= 1e9 ? `${(n / 1e9).toFixed(2)}B` : a >= 1e6 ? `${(n / 1e6).toFixed(2)}M` : a >= 1e4 ? `${(n / 1e3).toFixed(1)}k` : Math.round(n).toLocaleString(); };
  function fmtUsd(v) { const n = Number(v || 0); if (!Number.isFinite(n)) return "$0.00"; const abs = Math.abs(n), cents = Math.round(abs * 100), sign = n < 0 && cents > 0 ? "-" : ""; return abs >= 100 ? (cents % 100 === 0 ? `${sign}$${(cents / 100).toLocaleString()}` : `${sign}$${(cents / 100).toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`) : `${sign}$${(cents / 100).toFixed(2)}`; }
  const fmtBudgetUsd = (v) => { const n = Number(v || 0); if (!Number.isFinite(n)) return "$0"; const c = Math.round(Math.abs(n) * 100), s = n < 0 && c > 0 ? "-" : ""; return c % 100 === 0 ? `${s}$${Math.round(c / 100)}` : `${s}$${(c / 100).toFixed(2)}`; };
  const fmtBytes = (b) => { const n = Number(b || 0); return n >= 1048576 ? `${(n / 1048576).toFixed(1)} MB` : n >= 1024 ? `${(n / 1024).toFixed(1)} KB` : `${n} B`; };
  const parseDt = (x) => { if (x == null || x === "") return null; if (x instanceof Date) return Number.isNaN(x.getTime()) ? null : x; if (typeof x === "number") { const d = new Date(Math.abs(x) < 1e11 ? x * 1000 : x); return Number.isNaN(d.getTime()) ? null : d; } const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(String(x).trim()); const d = m ? new Date(+m[1], +m[2] - 1, +m[3], 12) : new Date(String(x).trim()); return Number.isNaN(d.getTime()) ? null : d; };
  const fmtClock = (x) => { const d = parseDt(x); return d ? `${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}` : ""; }, fmtDate = (x) => { const d = parseDt(x); return d ? `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}` : ""; }, fmtDateTime = (x) => { const d = parseDt(x); return d ? `${fmtDate(d)} ${fmtClock(d)}` : ""; };
  const cssVar = (name, fb) => { try { if (typeof getComputedStyle === "function" && typeof document !== "undefined" && document.documentElement) { const v = getComputedStyle(document.documentElement).getPropertyValue(name).trim(); if (v) return v; } } catch (_e) {} return fb; };
  const isDarkActive = () => String((typeof document !== "undefined" && document?.documentElement?.dataset?.theme) || state.theme || "").startsWith("dark"), getRampColors = () => (isDarkActive() ? MARITIME_DARK : MARITIME_LIGHT).map((def, i) => cssVar(`--v9-series-${i}`, def)), getPalette = () => getRampColors(), getSeriesColor = (idx) => { const r = Number(idx || 0), i = Number.isFinite(r) ? Math.abs(Math.trunc(r)) % 8 : 0; return cssVar(`--v9-series-${i}`, (isDarkActive() ? MARITIME_DARK : MARITIME_LIGHT)[i]); };
  const mutedColor = () => cssVar("--v9-sunset-muted", isDarkActive() ? "#94A3B8" : "#64748B"), normTok = (s) => String(s || "").trim().replace(/^@+/, "").toLowerCase().replace(/[\s.-]+/g, "_"), RETIRED_RE = /(^|_)(deprecated|retired|sunset|exp|experimental|gemini_1_5|gemini_2_0|gemini_2_5|gemini_3_0|claude_3_5|claude_3_7|1_5|2_0|2_5|3_0)($|_)/;
  const MODEL_RULES = [[/(^|_)orchestrator_?\(?neon\)?($|_)/, "--v9-g-2", "#0284C7", "#38BDF8"], [/(^|_)carbon($|_)|(^|_)m4(27|37|38)($|_)|(^|_)orchestrator(?:_?\(?carbon\)?)?($|_)/, "--v9-g-1", "#3B82F6", "#60A5FA"], [/(^|_)neon($|_)|(^|_)m53[2-5]($|_)/, "--v9-g-2", "#0284C7", "#38BDF8"], [/(^|_)helium($|_)|(^|_)m55[6-9]($|_)|\bhelium\b/i, "--v9-g-3", "#0D9488", "#2DD4BF"], [/(^|_)argon($|_)|(^|_)argon_pro($|_)|(^|_)m41[7-9]($|_)/, "--v9-series-3", "#4F46E5", "#818CF8"], [/(^|_)hydrogen($|_)|(^|_)m(52[5-8]|530|531|578)($|_)/, "--v9-series-5", "#059669", "#34D399"], [/(^|_)(?:gemini_)?nano_banana(?:_3)?($|_)/, "--v9-series-6", "#0891B2", "#22D3EE"], [/(^|_)(flash_3_8|3_8_flash|gemini_3_8_flash|flash)($|_)|(^|_)m(31[89]|320|322|18|50|198)($|_)/, "--v9-series-6", "#0891B2", "#22D3EE"], [/(^|_)(claude_opus_5_5|claude_opus|opus_5_5|opus)($|_)|(^|_)m40[0-2]($|_)/, "--v9-p-1", "#6D28D9", "#A78BFA"], [/(^|_)(claude_sonnet_5_5|claude_sonnet|sonnet_5_5|sonnet)($|_)|(^|_)m40[3-5]($|_)/, "--v9-p-2", "#8B5CF6", "#C4B5FD"], [/(^|_)(api|direct_api|gemini_api|metered_api|gpt_oss_120b|gpt_oss|gpt|openai)($|_)|gpt_oss|gpt_120/, "--v9-pool-api", "#D97706", "#FBBF24"]];
  const ROLE_ALIASES = Object.freeze({ "lead-architect": "lead-architect", "swarm-orchestrator": "swarm-orchestrator", "repo-scout": "repo-scout", "test-auditor": "test-auditor", "gemini-surgeon": "gemini-surgeon", "rapid-prototyper": "rapid-prototyper", "gemini-specialist": "gemini-specialist", "partner-specialist": "partner-specialist", "partner-backup": "partner-backup", "primary-sentinel": "primary-sentinel", "secondary-sentinel": "secondary-sentinel", "partner-sentinel": "partner-sentinel", "argon-architect": "lead-architect", "flash-scout": "repo-scout", "flash-auditor": "test-auditor", "flash-surgeon": "gemini-surgeon", "hydrogen-surgeon": "gemini-surgeon", "neon-surgeon": "gemini-specialist", "argon-surgeon": "gemini-specialist", "claude-specialist": "partner-specialist", "pool-failover": "partner-backup", "carbon-sentinel": "primary-sentinel", "argon-sentinel": "secondary-sentinel", "claude-sentinel": "partner-sentinel" });
  const CANON_ROLE_MODEL = { "lead-architect": "carbon", "swarm-orchestrator": "carbon", "primary-sentinel": "carbon", "gemini-specialist": "neon", "secondary-sentinel": "neon", "repo-scout": "helium", "test-auditor": "hydrogen", "gemini-surgeon": "hydrogen", "rapid-prototyper": "helium", "partner-specialist": "claude_sonnet_5_5", "partner-backup": "claude_sonnet_5_5", "partner-sentinel": "claude_sonnet_5_5" };
  function resolveCanonicalRole(raw) {
    const s = String(raw && typeof raw === "object" ? (raw.role || raw.name || "") : (raw == null ? "" : raw)).trim().replace(/^@+/, "").toLowerCase().replace(/[\s_]+/g, "-").replace(/\.md$/, "");
    if (!s) return ""; if (Object.prototype.hasOwnProperty.call(ROLE_ALIASES, s)) return ROLE_ALIASES[s]; const hp = /(claude|partner|anthropic|opus|sonnet)/.test(s); if (s === "research" || s.endsWith("-scout") || s.includes("flash-scout")) return "repo-scout"; if (s.endsWith("-argon-sentinel") || s.endsWith("-neon-sentinel") || s.endsWith("-secondary-sentinel")) return "secondary-sentinel"; if (s.endsWith("-claude-sentinel") || s.endsWith("-partner-sentinel")) return "partner-sentinel"; if (s.endsWith("-carbon-sentinel") || s.endsWith("-primary-sentinel") || (!hp && s.endsWith("-sentinel"))) return "primary-sentinel"; if (!hp && s.endsWith("-architect")) return "lead-architect"; if (!hp && s.endsWith("-auditor")) return "test-auditor"; if (s.endsWith("-claude-specialist") || s.endsWith("-partner-specialist")) return "partner-specialist"; if (s.endsWith("-failover") || s.endsWith("-partner-backup")) return "partner-backup"; if (s.endsWith("-neon-surgeon") || s.endsWith("-argon-surgeon") || s.endsWith("-gemini-specialist")) return "gemini-specialist"; if (s.endsWith("-prototyper") || s.includes("helium-proto")) return "rapid-prototyper"; if (!hp && s.endsWith("-surgeon")) return "gemini-surgeon"; return s;
  }
  const ROLE_COMPLEXITY_VARS = Object.freeze({ "lead-architect": ["--v9-role-lead-architect", "#991B1B", "#DC2626"], "swarm-orchestrator": ["--v9-role-swarm-orchestrator", "#D9480F", "#F97316"], "primary-sentinel": ["--v9-role-primary-sentinel", "#BE123C", "#FB7185"], "gemini-specialist": ["--v9-role-gemini-specialist", "#1D4ED8", "#3B82F6"], "secondary-sentinel": ["--v9-role-secondary-sentinel", "#3B6998", "#6495C6"], "partner-sentinel": ["--v9-role-partner-sentinel", "#4338CA", "#6366F1"], "partner-specialist": ["--v9-role-partner-specialist", "#0284C7", "#38BDF8"], "partner-backup": ["--v9-role-partner-backup", "#5B7CFA", "#93A8FF"], "gemini-surgeon": ["--v9-role-gemini-surgeon", "#0D9488", "#2DD4BF"], "rapid-prototyper": ["--v9-role-rapid-prototyper", "rgba(15, 23, 42, 0.34)", "rgba(226, 232, 240, 0.34)"], "test-auditor": ["--v9-role-test-auditor", "rgba(15, 23, 42, 0.24)", "rgba(226, 232, 240, 0.24)"], "repo-scout": ["--v9-role-repo-scout", "rgba(15, 23, 42, 0.16)", "rgba(226, 232, 240, 0.16)"], "other-subagents": ["--v9-role-other", "rgba(15, 23, 42, 0.12)", "rgba(226, 232, 240, 0.12)"] });
  const DEP_MODEL_STEPS = Object.freeze({ argon: 0, flash_3_8: 1, gemini_3_8_flash: 1, "3_8_flash": 1, gpt_oss_120b: 2, gpt_oss: 2 }), DEP_LIGHT_FB = ["rgba(15, 23, 42, 0.26)", "rgba(15, 23, 42, 0.19)", "rgba(15, 23, 42, 0.14)", "rgba(15, 23, 42, 0.10)"], DEP_DARK_FB = ["rgba(203, 213, 225, 0.22)", "rgba(203, 213, 225, 0.16)", "rgba(203, 213, 225, 0.11)", "rgba(203, 213, 225, 0.08)"];
  const getDeprecatedGroupColor = () => cssVar("--v9-dep-group", isDarkActive() ? "rgba(203, 213, 225, 0.18)" : "rgba(15, 23, 42, 0.22)");
  function getDeprecatedModelColor(modelOrKey, stepIdx) { const obj = modelOrKey && typeof modelOrKey === "object" ? modelOrKey : null, raw = obj ? [obj.model_key, obj.key, obj.id, obj.model_id, obj.label, obj.short_label].filter(Boolean).join(" ") : String(modelOrKey || ""), norm = normTok(raw); let idx = Object.prototype.hasOwnProperty.call(DEP_MODEL_STEPS, norm) ? DEP_MODEL_STEPS[norm] : -1; if (idx < 0) for (const [k, v] of Object.entries(DEP_MODEL_STEPS)) if (new RegExp(`(?:^|[^a-z0-9])${k}(?:$|[^a-z0-9])`).test(norm)) { idx = v; break; } if (idx < 0) idx = Number.isFinite(stepIdx) ? Math.abs(Math.trunc(stepIdx)) % 4 : 3; return cssVar(`--v9-dep-${idx}`, (isDarkActive() ? DEP_DARK_FB : DEP_LIGHT_FB)[idx]); }
  const resolvePoolKey = (v) => { const s = normTok(v && typeof v === "object" ? (v.pool_key ?? v.pool ?? v.vendor_family ?? v.key ?? v.id ?? "") : v); if (!s) return ""; if (/(^|_)(api|direct_api|gemini_api|metered_api|pool_failover|openai|gpt|gpt_oss|gpt_oss_120b)($|_)|gpt_oss|gemini_api|metered_api|direct_api/.test(s)) return "api"; return /(partner|claude|anthropic)/.test(s) ? "partner" : (/(google|gemini)/.test(s) ? "google" : ""); };
  const getPoolColor = (poolKey) => { const pk = resolvePoolKey(poolKey), dk = isDarkActive(); return pk === "google" ? cssVar("--v9-pool-gemini", dk ? "#60A5FA" : "#2563EB") : pk === "partner" ? cssVar("--v9-pool-partner", dk ? "#A78BFA" : "#6D28D9") : pk === "api" ? cssVar("--v9-pool-api", dk ? "#FBBF24" : "#D97706") : mutedColor(); };
  const matchModelRule = (keyNorm, vendorStr) => { const dk = isDarkActive(); for (const [re, v, lFb, dFb] of MODEL_RULES) if (re.test(keyNorm)) return cssVar(v, dk ? dFb : lFb); return /(^|_)(api|direct_api|gemini_api|metered_api|openai|gpt)($|_)/.test(vendorStr) ? cssVar("--v9-pool-api", dk ? "#FBBF24" : "#D97706") : ((/(partner|claude|anthropic)/.test(vendorStr) || /(claude|opus|sonnet|haiku|anthropic|partner)/.test(keyNorm)) ? cssVar("--v9-p-1", dk ? "#A78BFA" : "#6D28D9") : ((/(google|gemini)/.test(vendorStr) || /(gemini|google|pro|ultra)/.test(keyNorm)) ? cssVar("--v9-g-1", dk ? "#60A5FA" : "#3B82F6") : "")); };
  function getModelColor(modelOrKey, familyHint, isDepFlag) { const obj = modelOrKey && typeof modelOrKey === "object" ? modelOrKey : null, rawKey = obj ? [obj.model_key, obj.key, obj.id, obj.model_id, obj.label, obj.short_label].filter(Boolean).join(" ") : String(modelOrKey || ""), dep = isDepFlag !== undefined && isDepFlag !== null ? Boolean(isDepFlag) : Boolean(obj?.is_deprecated || obj?.deprecated || obj?.is_sunset || obj?.is_retired); if (!dep && !rawKey && obj?.role) return getRolePoolColor(obj, familyHint); const keyNorm = normTok(rawKey), vendorStr = normTok(familyHint ?? obj?.vendor_family ?? obj?.pool_key ?? obj?.pool ?? ""), isRoleKey = /(^|_)(architect|surgeon|sentinel|scout|auditor|specialist|orchestrator|failover|prototyper)$/.test(keyNorm); return (dep || (!isRoleKey && RETIRED_RE.test(keyNorm))) ? getDeprecatedModelColor(rawKey) : (matchModelRule(keyNorm, vendorStr) || mutedColor()); }
  function getRolePoolColor(roleOrItem, poolHint) { const otherFb = () => cssVar("--v9-role-other", isDarkActive() ? "rgba(226, 232, 240, 0.12)" : "rgba(15, 23, 42, 0.12)"), obj = roleOrItem && typeof roleOrItem === "object" ? roleOrItem : null; if (obj && obj.is_registered === false) return otherFb(); const rawRole = obj ? (obj.role || obj.name || "") : roleOrItem, canonRole = resolveCanonicalRole(rawRole), entry = canonRole && Object.prototype.hasOwnProperty.call(ROLE_COMPLEXITY_VARS, canonRole) ? ROLE_COMPLEXITY_VARS[canonRole] : null; return entry ? cssVar(entry[0], isDarkActive() ? entry[2] : entry[1]) : otherFb(); }
  function getProjectPoolColor(proj) {
    if (!proj || typeof proj !== "object") return mutedColor();
    const pb = proj.pool_breakdown && typeof proj.pool_breakdown === "object" ? proj.pool_breakdown : {};
    const g = Number(pb.google_pct ?? proj.google_pct ?? 0) || 0, p = Number(pb.partner_pct ?? proj.partner_pct ?? 0) || 0, a = Number(pb.api_pct ?? proj.api_pct ?? 0) || 0;
    if (g + p + a <= 0) { const idName = `${proj.project_id || ""} ${proj.project_name || ""}`.toLowerCase(), act = [proj.window_steps ?? proj.steps, proj.window_tokens ?? proj.tokens, proj.api_retail_value_usd ?? proj.window_cost_usd, proj.direct_api_usd].reduce((s, v) => s + (Number(v) || 0), 0); return (new RegExp("(^|[:_\\s-])una" + "ssig" + "ned($|[:_\\s-])|outside[\\s_-]of[\\s_-]project").test(idName) || act <= 0) ? mutedColor() : getPoolColor(resolvePoolKey(proj.dominant_pool || proj.pool_key || proj.pool) || "google"); }
    return (p > g && p >= a) ? getPoolColor("partner") : ((a > g && a > p) ? getPoolColor("api") : getPoolColor("google"));
  }
  function getSessionPoolColor(sessOrPool, idx) {
    const isObj = Boolean(sessOrPool && typeof sessOrPool === "object");
    if (sessOrPool === "__other_sessions__" || (isObj && (sessOrPool.dominant_pool === "other" || sessOrPool.color_slot === -1 || Number(sessOrPool.window_steps ?? sessOrPool.step_count ?? 1) <= 0))) return mutedColor();
    const mHint = isObj ? (sessOrPool.dominant_model_key || sessOrPool.model_key || "") : "", pk = resolvePoolKey(isObj ? (sessOrPool.dominant_pool || "") : "") || resolvePoolKey(mHint || (isObj ? (sessOrPool.pool_key || sessOrPool.pool || "") : sessOrPool)) || (/(^|_)(opus|sonnet|haiku)($|_)/.test(normTok(isObj ? mHint : sessOrPool)) ? "partner" : "");
    if (pk === "partner" || pk === "api") return getPoolColor(pk); const si = Number.isFinite(Number(idx || 0)) ? Math.abs(Math.trunc(Number(idx || 0))) % 5 : 0; return cssVar(["--v9-g-1", "--v9-g-2", "--v9-g-3", "--v9-series-6", "--v9-series-3"][si], (isDarkActive() ? GEMINI_SESSION_DARK : GEMINI_SESSION_LIGHT)[si]);
  }
  const SPAN_TOK = { wtd: "WTD", mtd: "MTD", qtd: "QTD", ytd: "YTD", "7d": "7d", "last 7d": "7d", "30d": "30d", "last 30d": "30d", "90d": "90d", "last 90d": "90d", "1d": "Today", today: "Today" };
  function getActiveSpanTag(bundleOrPeriod) {
    if (typeof bundleOrPeriod === "string") { const s = bundleOrPeriod.trim().toLowerCase(); return SPAN_TOK[s] || (s === "custom" ? "Custom" : s === "window" ? "Span" : (bundleOrPeriod.trim() || "Span")); }
    const p = (bundleOrPeriod && typeof bundleOrPeriod === "object" ? bundleOrPeriod.period || bundleOrPeriod : null) || state;
    const rawP = String(p.preset || p.kind || "").trim().toLowerCase(), rawL = String(p.label || "").trim(), lowL = rawL.toLowerCase(), tok = rawP || lowL;
    if (SPAN_TOK[tok]) return SPAN_TOK[tok];
    if (rawP === "custom" || lowL === "custom") return String(p.short_label || rawL || "Custom").trim() || "Custom";
    const tf = String(p.timeframe || "").trim().toLowerCase(), hm = String(p.horizon_mode || p.mode || "").trim().toLowerCase(), dTag = { 1: "Today", 7: "7d", 30: "30d", 90: "90d" }[Number(p.days)];
    if ((hm === "rolling" || (!tf && hm !== "to_date")) && dTag) return dTag;
    if (hm === "rolling") return { week: "7d", month: "30d", quarter: "90d", year: "52w" }[tf] || "Span";
    if (tf && Number(p.offset || 0) !== 0) return String(p.short_label || rawL || "Span").trim() || "Span";
    return { week: "WTD", month: "MTD", quarter: "QTD", year: "YTD" }[tf] || (String(p.short_label || rawL || "").trim() || "Span");
  }
  const formatActiveDaysText = (c) => { const n = Number.isFinite(Number(c || 0)) ? Math.max(0, Math.round(Number(c || 0))) : 0; return `${n} active ${n === 1 ? "day" : "days"}`; };
  const syncPressed = (attr, val) => { if (typeof document !== "undefined" && document.querySelectorAll) document.querySelectorAll(`[${attr}]`).forEach((b) => b.setAttribute("aria-pressed", String(b.getAttribute(attr) === val))); }, dispatchEv = (name, detail) => { if (typeof window.dispatchEvent === "function" && typeof CustomEvent === "function") window.dispatchEvent(new CustomEvent(name, { detail })); }, setRootAttr = (a, v) => { if (typeof document !== "undefined" && document?.documentElement?.setAttribute) document.documentElement.setAttribute(a, v); };
  function applyTheme(theme) {
    const next = THEME_COLORS[theme] ? theme : "white", isDark = next.startsWith("dark");
    state.theme = next; setRootAttr("data-theme", next); lsSet("nexus_v9_theme", next);
    if (typeof document !== "undefined" && document.querySelector) {
      document.querySelector('meta[name="theme-color"]')?.setAttribute("content", THEME_COLORS[next] || (isDark ? "#090D16" : "#FFFFFF"));
      document.querySelector('meta[name="color-scheme"]')?.setAttribute("content", isDark ? "dark" : "light");
    }
    syncPressed("data-v9-theme", next);
    if (typeof document !== "undefined" && document.querySelectorAll) document.querySelectorAll("[data-v9-paper]").forEach((b) => b.setAttribute("aria-pressed", String(next === "paper" || next === "dark-paper")));
    dispatchEv("v9-theme-changed", { theme: next });
  }
  function applyPalette(pal) { const next = VALID_PALETTES.has(pal) ? pal : "maritime"; state.palette = next; setRootAttr("data-palette", next); lsSet("nexus_v9_palette", next); syncPressed("data-v9-palette", next); dispatchEv("v9-palette-changed", { palette: next }); }
  let mqlRef = null, mqlHandler = null;
  function applyAppearance(mode, surfaceVariant) {
    const next = VALID_APPEARANCES.has(mode) ? mode : "light", isPaper = surfaceVariant === undefined ? (state.theme === "paper" || state.theme === "dark-paper") : (surfaceVariant === true || surfaceVariant === "paper" || surfaceVariant === "dark-paper");
    state.appearance = next; lsSet("nexus_v9_appearance", next); syncPressed("data-v9-appearance", next);
    if (mqlRef && mqlHandler) { mqlRef.removeEventListener?.("change", mqlHandler); mqlRef.removeListener?.(mqlHandler); }
    mqlRef = null; mqlHandler = null;
    const mql = typeof window.matchMedia === "function" ? window.matchMedia("(prefers-color-scheme: dark)") : null;
    const isDark = next === "dark" || (next === "auto" && Boolean(mql && mql.matches));
    if (next === "auto" && mql) {
      mqlRef = mql; mqlHandler = (ev) => { const p = state.theme === "paper" || state.theme === "dark-paper"; applyTheme(ev?.matches ? (p ? "dark-paper" : "dark") : (p ? "paper" : "white")); };
      mql.addEventListener ? mql.addEventListener("change", mqlHandler) : mql.addListener?.(mqlHandler);
    }
    applyTheme(isDark ? (isPaper ? "dark-paper" : "dark") : (isPaper ? "paper" : "white"));
  }
  function applyDensity(d) { const next = (d === "d3" || d === "d4") ? "d3" : "d2"; state.density = next; setRootAttr("data-density", next); lsSet("nexus_v9_density", next); syncPressed("data-v9-density", next); dispatchEv("v9-density-changed", { density: next }); } function applyCorners(c) { const next = VALID_CORNERS.has(c) ? c : "sharp"; state.corners = next; setRootAttr("data-corners", next); lsSet("nexus_v9_corners", next); syncPressed("data-v9-corners", next); dispatchEv("v9-corners-changed", { corners: next }); }
  function setPacerPoolState(poolOrPatch, enabled) {
    const next = Object.assign({}, state.pacerPools || { google: true, partner: true, api: false });
    if (poolOrPatch && typeof poolOrPatch === "object") ["google", "partner", "api"].forEach((k) => { if (typeof poolOrPatch[k] === "boolean") next[k] = poolOrPatch[k]; });
    else if (poolOrPatch === "google" || poolOrPatch === "partner" || poolOrPatch === "api") next[poolOrPatch] = Boolean(enabled);
    state.pacerPools = next; lsSet("nexus_v9_pacer_pools", JSON.stringify(next)); dispatchEv("v9-pacer-pools-changed", { pacerPools: Object.assign({}, next) }); return state.pacerPools;
  }
  const loadModelCaretMode = () => { const m = lsGet("nexus_v9_model_caret"); return VALID_CARET_MODES.has(m) ? m : "avg"; }, saveModelCaretMode = (m) => { const next = VALID_CARET_MODES.has(m) ? m : "avg"; state.modelCaretMode = next; lsSet("nexus_v9_model_caret", next); return next; }; let toastTimer = null;
  function showToast(msg) { const el = document.getElementById("v9Toast"); if (!el || !msg) return; el.textContent = msg; el.classList.remove("hidden"); clearTimeout(toastTimer); toastTimer = setTimeout(() => el.classList.add("hidden"), 2400); }
  async function copyText(text, label) { if (!text) return false; try { await navigator.clipboard.writeText(String(text)); showToast(label || "Copied to clipboard"); return true; } catch (_e) { return false; } }
  function authHeaders(extra) { const out = extra && typeof extra === "object" && !(extra instanceof Headers) && !Array.isArray(extra) ? Object.assign({}, extra) : {}; if (state.passphrase && !("X-Nexus-Passphrase" in out) && !("x-nexus-passphrase" in out)) out["X-Nexus-Passphrase"] = state.passphrase; return out; }
  async function apiFetch(subPath, init) {
    const opts = Object.assign({ credentials: "same-origin" }, init || {}), hdrs = new Headers(opts.headers || {});
    if (state.passphrase && !hdrs.has("X-Nexus-Passphrase")) hdrs.set("X-Nexus-Passphrase", state.passphrase);
    opts.headers = hdrs;
    const res = await fetch(`${getBasePath()}${subPath.startsWith("/") ? subPath : `/${subPath}`}`, opts);
    if (!res.ok) { let d = `HTTP ${res.status}`, code = ""; try { const j = await res.json(); if (j?.error) d = j.error; if (j?.code) code = j.code; } catch (_e) {} const e = new Error(d); e.status = res.status; if (code) e.code = code; throw e; }
    return res.json();
  }
  function bindDialogLightDismiss() {
    if ("closedBy" in HTMLDialogElement.prototype) return;
    document.querySelectorAll('dialog[closedby="any"]').forEach((dlg) => {
      let downOut = false; const out = (ev) => { const r = dlg.getBoundingClientRect(); return ev.clientX < r.left || ev.clientX > r.right || ev.clientY < r.top || ev.clientY > r.bottom; };
      dlg.addEventListener("pointerdown", (ev) => { downOut = ev.target === dlg && out(ev); });
      dlg.addEventListener("pointerup", (ev) => { if (downOut && ev.target === dlg && out(ev)) dlg.close(); });
    });
  }
  const tablistHandlers = new WeakMap();
  function initTabsA11y(tablist, onSelect) {
    if (!tablist) return; tablistHandlers.set(tablist, onSelect); if (tablist.dataset.v9TabsBound === "1") return; tablist.dataset.v9TabsBound = "1";
    tablist.addEventListener("keydown", (ev) => {
      const tabs = Array.from(tablist.querySelectorAll('[role="tab"]')), idx = tabs.indexOf(document.activeElement);
      if (idx < 0 || !tabs.length) return;
      const n = ev.key === "ArrowRight" ? (idx + 1) % tabs.length : ev.key === "ArrowLeft" ? (idx - 1 + tabs.length) % tabs.length : ev.key === "Home" ? 0 : ev.key === "End" ? tabs.length - 1 : -1;
      if (n < 0) return; ev.preventDefault(); tabs[n].focus(); const cb = tablistHandlers.get(tablist); if (typeof cb === "function") cb(tabs[n]);
    });
  }
  function registerServiceWorker() {
    if (isStaticShowcase() || !("serviceWorker" in navigator)) return;
    const hadController = Boolean(navigator.serviceWorker.controller);
    navigator.serviceWorker.register(`${getBasePath()}/web/sw.js`, { scope: `${getBasePath() || ""}/` }).then((reg) => { try { reg?.update?.()?.catch?.(() => {}); } catch (_e) {} }).catch(() => {});
    const tag = document.querySelector('meta[name="agy-asset-tag"]')?.getAttribute("content") || "5.6.1"; let swReload = false;
    navigator.serviceWorker.addEventListener("controllerchange", () => { if (!hadController || swReload || sessionStorage.getItem("nexus_sw_reloaded") === tag) return; swReload = true; sessionStorage.setItem("nexus_sw_reloaded", tag); window.location.reload(); });
  }
  function syncShowcaseBar() { const el = typeof document !== "undefined" && document.getElementById ? document.getElementById("v9ShowcaseBar") : null; el?.classList?.toggle?.("hidden", !isStaticShowcase()); } const isLiveAuthenticated = () => Boolean(!state.demoMode && (state.sessionUnlocked || state.passphrase));
  const V9 = Object.assign(window.AgyV9 || window.V9 || {}, {
    state, urlParams, isStaticShowcase, isLiveAuthenticated, syncShowcaseBar, syncUrlState, normalizeCockpitHash, getBasePath, toAssetUrl, toAbsUrl, escHtml, fmtNum, fmtUsd, fmtBudgetUsd, fmtBytes, fmtClock, fmtDate, fmtDateTime,
    cssVar, getPalette, getRampColors, getSeriesColor, getPoolColor, getModelColor, getRolePoolColor, getProjectPoolColor, getSessionPoolColor, getActiveSpanTag, formatActiveDaysText, ROLE_ALIASES, ROLE_COMPLEXITY_VARS, resolveCanonicalRole, getDeprecatedGroupColor, getDeprecatedModelColor,
    applyTheme, applyPalette, applyAppearance, applyDensity, applyCorners, setPacerPoolState, loadModelCaretMode, saveModelCaretMode, showToast, copyText, authHeaders, apiFetch, registerServiceWorker, bindDialogLightDismiss, initTabsA11y,
  });
  window.AgyV9 = V9; window.V9 = V9; setRootAttr("data-palette", state.palette); setRootAttr("data-corners", state.corners); if (state.appearance === "auto" && typeof window.matchMedia === "function") applyAppearance("auto"); syncShowcaseBar(); if (typeof document !== "undefined" && document.readyState === "loading" && document.addEventListener) document.addEventListener("DOMContentLoaded", syncShowcaseBar, { once: true });
})(typeof globalThis !== "undefined" ? globalThis : (typeof window !== "undefined" ? window : {}));
