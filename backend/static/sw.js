const CACHE_NAME = "__SW_CACHE_NAME__";
const ASSETS = [
  "/static/offline.html", "/static/main.css", "/static/mobile.css",
  "/static/login.css", "/static/report.css", "/static/print_vehicle_log.css",
  "/static/app.js", "/static/js/osp-offline.js", "/static/js/osp-quicktrip.js",
  "/static/manifest.json", "/static/icons/flame.svg",
  "/static/icons/apple-touch-icon.png", "/static/icons/icon-192.png",
  "/static/icons/icon-512.png",
];
const REVISION = CACHE_NAME.slice("osp-logbook-".length);

self.addEventListener("install", (event) => {
  event.waitUntil((async () => {
    const cache = await caches.open(CACHE_NAME);
    await cache.addAll(ASSETS.flatMap((path) => [path, `${path}?v=${REVISION}`])
      .map((url) => new Request(url, { cache: "reload" })));
    await self.skipWaiting();
  })());
});

self.addEventListener("activate", (event) => {
  event.waitUntil((async () => {
    const keys = await caches.keys();
    await Promise.all(keys.filter((key) => key.startsWith("osp-logbook-") && key !== CACHE_NAME)
      .map((key) => caches.delete(key)));
    await self.clients.claim();
  })());
});

self.addEventListener("fetch", (event) => {
  const req = event.request;
  const url = new URL(req.url);
  if (req.method !== "GET" || url.origin !== self.location.origin) return;
  if (req.mode === "navigate") {
    event.respondWith(fetch(req).catch(async () =>
      (await (await caches.open(CACHE_NAME)).match("/static/offline.html")) || Response.error()));
  } else if (ASSETS.includes(url.pathname) && (!url.search || url.search === `?v=${REVISION}`)) {
    event.respondWith((async () =>
      (await (await caches.open(CACHE_NAME)).match(req)) || fetch(req))());
  }
  // API calls and mutations never reach Cache Storage.
});
