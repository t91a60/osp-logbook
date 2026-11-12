const CACHE_NAME = "__SW_CACHE_NAME__";
const PRECACHE_URLS = [
  "/static/main.css",
  "/static/mobile.css",
  "/static/login.css",
  "/static/report.css",
  "/static/print_vehicle_log.css",
  "/static/app.js",
  "/static/manifest.json",
  "/static/offline.html",
  "/static/icons/flame.svg",
  "/static/icons/apple-touch-icon.png",
  "/static/icons/icon-192.png",
  "/static/icons/icon-512.png",
];

self.addEventListener("install", (event) => {
  // Pre-cache the app shell (CSS/JS/manifest)
  event.waitUntil(
    caches.open(CACHE_NAME).then((cache) => cache.addAll(PRECACHE_URLS)),
  );
  self.skipWaiting();
});

self.addEventListener("activate", (event) => {
  // Clean up old caches
  event.waitUntil(
    caches
      .keys()
      .then((keys) =>
        Promise.all(
          keys.filter((k) => k !== CACHE_NAME).map((k) => caches.delete(k)),
        ),
      )
      .then(() => clients.claim()),
  );
});

function isNavigationRequest(request) {
  return (
    request.mode === "navigate" ||
    request.destination === "" ||
    request.headers.get("accept")?.includes("text/html")
  );
}

function offlineAssetFallback(url) {
  const pathname = new URL(url).pathname;
  if (pathname.endsWith(".css")) {
    return new Response("", { headers: { "Content-Type": "text/css" } });
  }
  if (pathname.endsWith(".js")) {
    return new Response("", {
      headers: { "Content-Type": "application/javascript" },
    });
  }
  if (pathname.endsWith(".json")) {
    return new Response("{}", {
      headers: { "Content-Type": "application/json" },
    });
  }
  return Response.error();
}

self.addEventListener("fetch", (event) => {
  const req = event.request;
  const pathname = new URL(req.url).pathname;

  // Static assets: cache-first strategy
  if (
    pathname.startsWith("/static/") &&
    (pathname.endsWith(".css") ||
      pathname.endsWith(".js") ||
      pathname.endsWith(".json") ||
      pathname.endsWith(".png") ||
      pathname.endsWith(".svg"))
  ) {
    event.respondWith(
      caches.match(req).then((cached) => {
        if (cached) return cached;
        return caches.match(pathname).then((plain) => {
          if (plain) return plain;
          return fetch(req).then((res) => {
            if (res && res.ok) {
              const copy = res.clone();
              caches.open(CACHE_NAME).then((cache) => cache.put(req, copy));
            }
            return res;
          });
        }).catch(() => offlineAssetFallback(req.url));
      }),
    );
    return;
  }

  // HTML/navigation: network-first with cache fallback
  if (isNavigationRequest(req)) {
    event.respondWith(
      fetch(req)
        .then((networkResp) => {
          // Optionally cache navigations
          if (networkResp && networkResp.ok) {
            const copy = networkResp.clone();
            caches.open(CACHE_NAME).then((cache) => cache.put(req, copy));
          }
          return networkResp;
        })
        .catch(() =>
          caches
            .match(req)
            .then((cached) => cached || caches.match("/static/offline.html")),
        ),
    );
    return;
  }

  // Default: just try network then fallback to cache
  event.respondWith(fetch(req).catch(() => caches.match(req)));
});
