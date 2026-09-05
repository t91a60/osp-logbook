const CACHE_NAME = "__SW_CACHE_NAME__";
const PRECACHE_URLS = [
<<<<<<< Updated upstream
  '/static/main.css',
  '/static/mobile.css',
  '/static/login.css',
  '/static/report.css',
  '/static/print_vehicle_log.css',
  '/static/app.js',
  '/static/manifest.json',
  '/static/offline.html'
=======
  "/static/main.css",
  "/static/app.js",
  "/static/manifest.json",
  "/static/icons/flame.svg",
  "/static/icons/apple-touch-icon.png",
  "/static/icons/icon-192.png",
  "/static/icons/icon-512.png",
>>>>>>> Stashed changes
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

<<<<<<< Updated upstream
// Empty-but-valid fallback for an offline CSS/JS/JSON asset (a missing file
// must never be replaced with a different MIME type such as the manifest).
function offlineAssetFallback(url) {
  const pathname = new URL(url).pathname;
  if (pathname.endsWith('.css')) {
    return new Response('', { status: 200, headers: { 'Content-Type': 'text/css' } });
  }
  if (pathname.endsWith('.js')) {
    return new Response('', { status: 200, headers: { 'Content-Type': 'application/javascript' } });
  }
  return new Response('{}', { status: 200, headers: { 'Content-Type': 'application/json' } });
}

self.addEventListener('fetch', (event) => {
  const req = event.request;

  // Static assets: cache-first strategy (match versionless precached copy
  // before hitting the network so ?v= cache-busting URLs work offline)
  if (req.url.includes('/static/') && (req.url.endsWith('.css') || req.url.endsWith('.js') || req.url.endsWith('.json'))) {
    event.respondWith(
      caches.match(req).then((cached) => {
        if (cached) return cached;
        const pathname = new URL(req.url).pathname;
        return caches.match(pathname).then((plain) => {
          if (plain) return plain;
          return fetch(req).then((res) => {
=======
self.addEventListener("fetch", (event) => {
  const req = event.request;

  // Static assets: cache-first strategy
  if (
    req.url.includes("/static/") &&
    (req.url.endsWith(".css") ||
      req.url.endsWith(".js") ||
      req.url.endsWith(".json") ||
      req.url.endsWith(".png") ||
      req.url.endsWith(".svg"))
  ) {
    event.respondWith(
      caches.match(req).then((cached) => {
        if (cached) return cached;
        return fetch(req)
          .then((res) => {
>>>>>>> Stashed changes
            if (res && res.ok) {
              const copy = res.clone();
              caches.open(CACHE_NAME).then((cache) => cache.put(req, copy));
            }
            return res;
<<<<<<< Updated upstream
          }).catch(() => offlineAssetFallback(req.url));
        });
      })
=======
          })
          .catch(() => caches.match("/static/manifest.json"));
      }),
>>>>>>> Stashed changes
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
<<<<<<< Updated upstream
        .catch(() => caches.match(req).then((cached) => cached || caches.match('/static/offline.html')))
=======
        .catch(() =>
          caches.match(req).then((cached) => cached || caches.match("/")),
        ),
>>>>>>> Stashed changes
    );
    return;
  }

  // Default: just try network then fallback to cache
  event.respondWith(fetch(req).catch(() => caches.match(req)));
});

// --- Background Sync / Offline Queue ---
function openDB() {
  return new Promise((resolve, reject) => {
    const request = indexedDB.open("osp-offline-db", 1);
    request.onupgradeneeded = (e) => {
      e.target.result.createObjectStore("sync-queue", {
        keyPath: "id",
        autoIncrement: true,
      });
    };
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => reject(request.error);
  });
}

<<<<<<< Updated upstream
async function notifyClients(type, message) {
  const clients = await self.clients.matchAll();
  clients.forEach((client) => client.postMessage({ type, message }));
}

self.addEventListener('sync', (event) => {
  if (event.tag === 'sync-logbook-entries') {
=======
self.addEventListener("sync", (event) => {
  if (event.tag === "sync-logbook-entries") {
>>>>>>> Stashed changes
    event.waitUntil(flushQueue());
  }
});

async function flushQueue() {
  const db = await openDB();
  const tx = db.transaction("sync-queue", "readwrite");
  const store = tx.objectStore("sync-queue");
  const getReq = store.getAll();

  return new Promise((resolve, reject) => {
    getReq.onsuccess = async () => {
      const items = getReq.result;
      if (!items || items.length === 0) return resolve();

      // Request fresh CSRF token from client before flushing
      var freshCsrfToken = "";
      try {
        const clients = await self.clients.matchAll();
        if (clients.length > 0) {
          const response = await new Promise((res) => {
            const channel = new MessageChannel();
            channel.port1.onmessage = (e) => res(e.data);
            clients[0].postMessage({ type: "REQUEST_CSRF_TOKEN" }, [
              channel.port2,
            ]);
            setTimeout(() => res(""), 2000); // timeout fallback
          });
          if (response) freshCsrfToken = response;
        }
      } catch (_e) {
        /* use stored token as fallback */
      }

      let allSuccess = true;
      let sessionExpiredNotified = false;
      for (const item of items) {
        try {
          // Use fresh token if available, fall back to stored token
          var csrfToken = freshCsrfToken || item.csrfToken;
          var bodyData = new URLSearchParams(item.payload).toString();
          const response = await fetch(item.endpoint, {
            method: "POST",
            headers: {
              "Content-Type": "application/x-www-form-urlencoded",
              Accept: "application/json",
              "X-CSRFToken": csrfToken,
            },
            body: bodyData,
          });

          if (response.ok) {
            await deleteQueueItem(db, item.id);
<<<<<<< Updated upstream
            // Notify client that the pending entry has been synced
            await notifyClients('SYNC_SUCCESS', 'Zsynchronizowano zaległy wpis z bazy offline.');
=======
            // Notify client if available
            self.clients.matchAll().then((clients) => {
              clients.forEach((client) =>
                client.postMessage({
                  type: "SYNC_SUCCESS",
                  message: "Zsynchronizowano zaległy wpis z bazy offline.",
                }),
              );
            });
>>>>>>> Stashed changes
          } else if (response.status === 403 || response.status === 401) {
            // B.5 — NIE kasujemy wpisu przy wygasłej sesji: dane czekają w kolejce,
            // a po ponownym logowaniu kolejna synchronizacja (manualna albo 'sync')
            // spróbuje ponownie. Kasowanie oznaczałoby utratę danych ratownika.
            if (!sessionExpiredNotified) {
              sessionExpiredNotified = true;
<<<<<<< Updated upstream
              await notifyClients(
                'SYNC_SESSION_EXPIRED',
                'Sesja wygasła. Zaloguj się ponownie, aby kontynuować synchronizację.'
              );
=======
              self.clients.matchAll().then((clients) => {
                clients.forEach((client) =>
                  client.postMessage({
                    type: "SYNC_SESSION_EXPIRED",
                    message:
                      "Sesja wygasła. Zaloguj się ponownie, aby kontynuować synchronizację.",
                  }),
                );
              });
>>>>>>> Stashed changes
            }
            allSuccess = false;
          } else {
            allSuccess = false;
          }
        } catch (e) {
          allSuccess = false;
        }
      }
      allSuccess ? resolve() : reject(new Error("Sync failed for some items"));
    };
    getReq.onerror = () => reject(getReq.error);
  });
}

function deleteQueueItem(db, itemId) {
  return new Promise((resolve, reject) => {
    const delTx = db.transaction("sync-queue", "readwrite");
    const deleteReq = delTx.objectStore("sync-queue").delete(itemId);
    deleteReq.onsuccess = () => resolve();
    deleteReq.onerror = () => reject(deleteReq.error);
  });
}
