const CACHE_NAME = "agy-nexus-v5.6.3";
const SHELL_ASSETS = [
  /* AGY_SW_ASSETS_START */
  "/web/v9/dist/v9_studio_css.151913fe.min.css?v=5.6.3",
  "/web/v9/dist/v9_auth_boot.72153900.min.js?v=5.6.3",
  "/web/v9/dist/v9_vendor.514f18d2.min.js?v=5.6.3",
  "/web/v9/dist/v9_gallery_tools.cc494492.min.js?v=5.6.3",
  "/web/v9/dist/v9_studio_js.c62085c9.min.js?v=5.6.3",
  "/web/gallery_page.css?v=5.6.3",
  "/web/gallery_page.js?v=5.6.3",
  "/web/manifest.webmanifest",
  "/web/icon.svg",
  "/web/icon-192.png",
  "/web/icon-512.png",
  "/web/demo_thumb_desktop.png",
  "/web/demo_thumb_workspace.png",
  "/web/demo_thumb_foldable.png",
  "/web/demo_thumb_mobile.png",
  "/web/demo_thumb_health.png",
  /* AGY_SW_ASSETS_END */
];
const SHELL_NAMES = new Set([
  /* AGY_SW_NAMES_START */
  "v9/dist/v9_studio_css.151913fe.min.css",
  "v9/dist/v9_auth_boot.72153900.min.js",
  "v9/dist/v9_vendor.514f18d2.min.js",
  "v9/dist/v9_gallery_tools.cc494492.min.js",
  "v9/dist/v9_studio_js.c62085c9.min.js",
  "gallery_page.css",
  "gallery_page.js",
  "manifest.webmanifest",
  "icon.svg",
  "icon-192.png",
  "icon-512.png",
  "demo_thumb_desktop.png",
  "demo_thumb_workspace.png",
  "demo_thumb_foldable.png",
  "demo_thumb_mobile.png",
  "demo_thumb_health.png",
  /* AGY_SW_NAMES_END */
]);
const IMMUTABLE_DIST_RE = /(?:^|\/)v9\/dist\/.+\.[0-9a-f]{8}\.min\.(?:js|css)$/i;
const ALLOWED_LEASE_DURATIONS = new Set([1, 2, 4, 8, 12]);
const NETWORK_ONLY_HTML_PATHS = new Set([
  "/web", "/web/", "/web/index.html",
  "/web/v9", "/web/v9/", "/web/v9/index.html",
  "/web/approve", "/web/approve/", "/web/approve.html",
]);

function getAcceptHeader(req) {
  if (!req || !req.headers || typeof req.headers.get !== "function") return "";
  return String(req.headers.get("accept") || req.headers.get("Accept") || "").toLowerCase();
}

function isNetworkOnlyRequest(req, url) {
  if (!req || (req.method && req.method !== "GET")) return true;
  if (req.mode === "navigate" || req.destination === "document") return true;
  if (getAcceptHeader(req).includes("text/html")) return true;
  if (!url) return true;
  const pn = url.pathname || "";
  if (pn.includes("/web/api/") || NETWORK_ONLY_HTML_PATHS.has(pn)) return true;
  const webIdx = pn.indexOf("/web");
  return webIdx !== -1 && NETWORK_ONLY_HTML_PATHS.has(pn.slice(webIdx));
}

function isCacheableShellAsset(url, req) {
  if (isNetworkOnlyRequest(req, url) || url.origin !== self.location.origin || req.headers?.has?.("X-Nexus-Passphrase")) return false;
  const webIdx = url.pathname.indexOf("/web/");
  if (webIdx === -1) return false;
  return SHELL_NAMES.has(url.pathname.slice(webIdx + 5));
}

function canonicalCacheKey(url) {
  const webIdx = url.pathname.indexOf("/web/");
  if (webIdx === -1) return url.href;
  return new URL(`${url.pathname.slice(webIdx)}${url.search || ""}`, self.location.origin).href;
}

self.addEventListener("install", (event) => {
  self.skipWaiting();
  const swPath = (self.location && self.location.pathname) || "/web/sw.js";
  const webBase = swPath.replace(/\/sw\.js$/, "") || "/web";
  event.waitUntil(
    caches.open(CACHE_NAME).then((cache) =>
      Promise.allSettled(
        SHELL_ASSETS.map((asset) => {
          const fetchUrl = new URL(`${webBase}${asset.slice(4)}`, self.location.origin).href;
          const canonUrl = new URL(asset, self.location.origin).href;
          return fetch(fetchUrl).then((resp) => (resp && resp.status === 200 ? cache.put(canonUrl, resp) : undefined));
        })
      )
    )
  );
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys().then((keys) =>
      Promise.all(keys.filter((k) => k !== CACHE_NAME).map((k) => caches.delete(k)))
    ).then(() => self.clients.claim())
  );
});

self.addEventListener("fetch", (event) => {
  const req = event.request;
  if (!req || req.method !== "GET" || req.mode === "navigate" || req.destination === "document") return;
  if (getAcceptHeader(req).includes("text/html")) return;
  let url;
  try {
    url = new URL(req.url);
  } catch (_e) {
    return;
  }
  if (isNetworkOnlyRequest(req, url) || !isCacheableShellAsset(url, req)) return;
  const cacheKey = canonicalCacheKey(url);
  if (IMMUTABLE_DIST_RE.test(url.pathname)) {
    event.respondWith(
      caches.match(cacheKey).then((cached) => cached || fetch(req).then((resp) => {
        if (resp && resp.status === 200) {
          const copy = resp.clone();
          caches.open(CACHE_NAME).then((cache) => cache.put(cacheKey, copy)).catch(() => {});
        }
        return resp;
      }))
    );
    return;
  }
  event.respondWith(
    fetch(req)
      .then((resp) => {
        if (resp && resp.status === 200) {
          const copy = resp.clone();
          caches.open(CACHE_NAME).then((cache) => cache.put(cacheKey, copy)).catch(() => {});
        }
        return resp;
      })
      .catch(() => caches.match(cacheKey))
  );
});

function getWebBase() {
  const swPath = (self.location && self.location.pathname) || "/web/sw.js";
  return swPath.replace(/\/sw\.js$/, "") || "/web";
}

function resolveDefaultDuration(data) {
  const raw = data && typeof data.default_duration_hours !== "boolean" ? Number(data.default_duration_hours) : NaN;
  return ALLOWED_LEASE_DURATIONS.has(raw) ? raw : 4;
}

function resolveSafeTargetUrl(data) {
  const webBase = getWebBase();
  const reqId = data && data.request_id ? String(data.request_id) : "";
  if (reqId) return webBase + "/approve?lease_request=" + encodeURIComponent(reqId);
  const raw = data && typeof data.url === "string" ? data.url.trim() : "";
  if (!raw) return webBase;
  try {
    const parsed = new URL(raw, self.location.origin);
    if (parsed.origin === self.location.origin) {
      let pn = parsed.pathname;
      if (pn === "/web" || pn.startsWith("/web/")) pn = webBase + pn.slice(4);
      return pn + parsed.search + parsed.hash;
    }
  } catch (_e) {}
  return webBase;
}

const RESOLVED_404_CODES = new Set([
  "REQUEST_NOT_FOUND",
  "REQUEST_ALREADY_RESOLVED",
  "REQUEST_EXPIRED",
]);
const SAFE_LEASE_REQ_RE = /^lreq_[A-Za-z0-9_-]+$/;
const SAFE_LEASE_TAG_RE = /^nexus-lreq_[A-Za-z0-9_-]+$/;

function isWebClientUrl(rawUrl) {
  if (typeof rawUrl !== "string" || !rawUrl) return false;
  try {
    const wb = getWebBase();
    const u = new URL(rawUrl);
    return u.origin === self.location.origin && (u.pathname === wb || u.pathname.startsWith(wb + "/") || u.pathname === "/web" || u.pathname.startsWith("/web/"));
  } catch (_e) {
    return false;
  }
}

async function focusOrOpenWindow(targetUrl, msg) {
  const list = await self.clients.matchAll({ type: "window", includeUncontrolled: true });
  const webClient = list.find((c) => c && isWebClientUrl(c.url));
  if (webClient) {
    let focused = true;
    if (typeof webClient.focus === "function") {
      try { await webClient.focus(); } catch (_e) { focused = false; }
    }
    if (msg && typeof webClient.postMessage === "function") webClient.postMessage(msg);
    return focused;
  }
  if (typeof self.clients.openWindow === "function") {
    try {
      const opened = await self.clients.openWindow(targetUrl);
      if (opened && msg && typeof opened.postMessage === "function") opened.postMessage(msg);
      return Boolean(opened);
    } catch (_e) {
      return false;
    }
  }
  return false;
}

self.addEventListener("push", (event) => {
  const webBase = getWebBase();
  let payload = {};
  try {
    payload = event.data ? event.data.json() : {};
  } catch (_e) {
    let txt = "";
    try { txt = event.data ? event.data.text() : ""; } catch (_e2) {}
    payload = { title: "AGY-Nexus", body: txt };
  }
  if (!payload || typeof payload !== "object") payload = {};
  const data = (payload.data && typeof payload.data === "object") ? payload.data : payload;
  const isLease = (data.event || payload.event) === "lease_approval";
  const title = String(payload.title || (isLease ? "Remote Lease Request" : "AGY-Nexus"));
  const body = String(
    payload.body || (isLease ? [data.caller_project, data.session_title, data.match_code ? "Code: " + data.match_code : ""].filter(Boolean).join(" | ") : "")
  );
  const leaseReqId = isLease && data.request_id != null ? String(data.request_id).trim() : "";
  const leaseTag = leaseReqId && SAFE_LEASE_REQ_RE.test(leaseReqId) ? "nexus-" + leaseReqId : "";
  const fallbackTag = isLease ? "" : (payload.tag || data.tag || ("nexus-" + (data.request_id || data.notice_id || data.event || payload.event || "notice")));
  const options = {
    body,
    icon: webBase + "/icon-192.png",
    badge: webBase + "/icon-192.png",
    tag: leaseTag || fallbackTag || "nexus-lease",
    requireInteraction: isLease,
    data: payload.data || payload,
  };
  if (isLease) {
    const dur = resolveDefaultDuration(data);
    options.actions = data.standing === true
      ? [{ action: "approve_standing", title: "Approve Standing" }, { action: "deny", title: "Deny" }]
      : [{ action: "approve_" + dur + "h", title: "Approve (" + dur + "h)" }, { action: "deny", title: "Deny" }];
  }
  event.waitUntil(self.registration.showNotification(title, options));
});

function buildLeaseActionBody(action, data) {
  if (action === "deny") return { action: "deny" };
  if (action === "approve_standing") return { action: "approve", scope: "read_only", standing: true };
  const m = /^approve_(\d+)h$/.exec(action);
  if (!m && action !== "approve_default") return null;
  const parsed = m ? Number(m[1]) : 0;
  const dur = parsed > 0 ? parsed : resolveDefaultDuration(data);
  const body = { action: "approve", duration_hours: dur };
  if (data && data.standing === true) body.standing = false;
  const rawRev = data && typeof data.default_revisit_seconds !== "boolean" && data.default_revisit_seconds !== "" && data.default_revisit_seconds != null
    ? Number(data.default_revisit_seconds)
    : NaN;
  if (Number.isInteger(rawRev) && rawRev > 0) body.revisit_seconds = Math.min(rawRev, dur * 3600);
  return body;
}

async function closeLeaseNotifications(requestId, explicitTag) {
  const rawRid = requestId != null ? String(requestId).trim() : "";
  const rid = SAFE_LEASE_REQ_RE.test(rawRid) ? rawRid : "";
  const rawTag = typeof explicitTag === "string" ? explicitTag.trim() : "";
  const tag = SAFE_LEASE_TAG_RE.test(rawTag) ? rawTag : "";
  const tags = new Set();
  if (tag) tags.add(tag);
  if (rid) tags.add("nexus-" + rid);
  if (!tags.size && !rid) return 0;
  if (!self.registration || typeof self.registration.getNotifications !== "function") return 0;
  try {
    const list = await self.registration.getNotifications();
    let closed = 0;
    for (const n of Array.isArray(list) ? list : []) {
      if (!n || typeof n.close !== "function") continue;
      const nTag = typeof n.tag === "string" ? n.tag : "";
      const nRid = n.data && n.data.request_id != null ? String(n.data.request_id) : "";
      if ((nTag && tags.has(nTag)) || (rid && nRid === rid)) {
        n.close();
        closed += 1;
      }
    }
    return closed;
  } catch (_e) {
    return 0;
  }
}

self.addEventListener("message", (event) => {
  if (!event) return;
  if (event.origin !== self.location.origin) return;
  if (!event.source || !isWebClientUrl(event.source.url)) return;
  const msg = event.data;
  if (!msg || typeof msg !== "object") return;
  if (msg.type !== "nexus:close_notification" && msg.type !== "nexus:lease_resolved") return;
  const rawRid = typeof msg.request_id === "string" ? msg.request_id.trim() : "";
  const rid = SAFE_LEASE_REQ_RE.test(rawRid) ? rawRid : "";
  const canonTag = rid ? "nexus-" + rid : "";
  const rawTag = typeof msg.tag === "string" ? msg.tag.trim() : "";
  const safeTag = SAFE_LEASE_TAG_RE.test(rawTag) && (!canonTag || rawTag === canonTag) ? rawTag : "";
  if (!canonTag && !safeTag) return;
  const p = closeLeaseNotifications(rid, safeTag);
  if (typeof event.waitUntil === "function") event.waitUntil(p);
});

self.addEventListener("notificationclick", (event) => {
  const webBase = getWebBase();
  const action = event.action || "";
  const data = (event.notification && event.notification.data && typeof event.notification.data === "object") ? event.notification.data : {};
  const notifTag = event.notification && typeof event.notification.tag === "string" ? event.notification.tag : "";
  const targetUrl = resolveSafeTargetUrl(data);
  event.waitUntil((async () => {
    const safeRid = data.request_id != null && SAFE_LEASE_REQ_RE.test(String(data.request_id).trim()) ? String(data.request_id).trim() : "";
    const reqBody = safeRid ? buildLeaseActionBody(action, data) : null;
    if (reqBody) {
      let respOk = false;
      let resolved = false;
      let authRequired = false;
      try {
        const resp = await fetch(webBase + "/api/leases/requests/" + encodeURIComponent(safeRid) + "/respond", {
          method: "POST",
          credentials: "include",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(reqBody),
        });
        respOk = Boolean(resp && resp.ok);
        if (resp && (resp.ok || resp.status === 409 || resp.status === 410)) {
          resolved = true;
        } else if (resp && resp.status === 401) {
          authRequired = true;
          resolved = false;
        } else if (resp && resp.status === 404) {
          const body = typeof resp.json === "function" ? await resp.json().catch(() => ({})) : {};
          resolved = Boolean(body && RESOLVED_404_CODES.has(body.code));
        }
      } catch (_e) {
        respOk = false;
        resolved = false;
      }
      if (resolved) {
        if (event.notification && typeof event.notification.close === "function") event.notification.close();
        await closeLeaseNotifications(safeRid, SAFE_LEASE_TAG_RE.test(notifTag) ? notifTag : "");
        const list = await self.clients.matchAll({ type: "window", includeUncontrolled: true });
        const msg = {
          type: "nexus:lease_resolved",
          request_id: safeRid,
          status: respOk ? (action === "deny" ? "DENIED" : "APPROVED") : "RESOLVED",
        };
        list.forEach((c) => {
          if (c && c.url && isWebClientUrl(c.url) && typeof c.postMessage === "function") c.postMessage(msg);
        });
        return;
      }
      if (authRequired) {
        const focused = await focusOrOpenWindow(targetUrl, {
          type: "nexus:open_lease_request",
          request_id: safeRid,
          auth_required: true,
          requested_action: reqBody,
          payload: data,
        });
        const rawCode = data.match_code != null ? String(data.match_code).replace(/[\x00-\x1f\x7f<>]/g, "").trim().slice(0, 16) : "";
        const codeLabel = rawCode ? "[" + rawCode + "]" : "";
        if (self.registration && typeof self.registration.showNotification === "function") {
          const nextTag = SAFE_LEASE_TAG_RE.test(notifTag) ? notifTag : ("nexus-" + safeRid);
          try {
            await self.registration.showNotification(
              "Sign in required to approve lease" + (codeLabel ? " " + codeLabel : ""),
              {
                body: "Session expired — tap to sign in with Passkey and open this request.",
                icon: webBase + "/icon-192.png",
                badge: webBase + "/icon-192.png",
                tag: nextTag,
                requireInteraction: true,
                data: Object.assign({}, data, { request_id: safeRid }),
              }
            );
            if (notifTag && notifTag !== nextTag && event.notification && typeof event.notification.close === "function") {
              event.notification.close();
            }
          } catch (_e) {}
        } else if (focused && event.notification && typeof event.notification.close === "function") {
          event.notification.close();
        }
        return;
      }
      if (event.notification && typeof event.notification.close === "function") event.notification.close();
      await focusOrOpenWindow(targetUrl, { type: "nexus:open_lease_request", request_id: safeRid, payload: data });
      return;
    }
    if (event.notification && typeof event.notification.close === "function") event.notification.close();
    await focusOrOpenWindow(targetUrl, { type: "nexus:notification_click", payload: data });
  })());
});

