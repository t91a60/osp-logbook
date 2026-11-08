/* osp-offline.js
   Unified offline operation queue (P1).

   One IndexedDB-backed queue for all mutations. Each operation is an
   OfflineOperation with a client-generated UUID (client_mutation_id) so
   retries are idempotent on the server.
*/
(function () {
  "use strict";

  var DB_NAME = "osp-offline";
  var DB_VERSION = 1;
  var STORE = "operations";

  function openDb() {
    return new Promise(function (resolve, reject) {
      var req = indexedDB.open(DB_NAME, DB_VERSION);
      req.onupgradeneeded = function (e) {
        var db = e.target.result;
        if (!db.objectStoreNames.contains(STORE)) {
          var store = db.createObjectStore(STORE, { keyPath: "id" });
          store.createIndex("status", "status", { unique: false });
          store.createIndex("createdAt", "createdAt", { unique: false });
        }
      };
      req.onsuccess = function () {
        resolve(req.result);
      };
      req.onerror = function () {
        reject(req.error);
      };
    });
  }

  function uuid() {
    if (window.crypto && typeof window.crypto.randomUUID === "function") {
      return window.crypto.randomUUID();
    }
    // Fallback (not cryptographically strong, but unique enough offline).
    return "op-" + Date.now() + "-" + Math.random().toString(36).slice(2, 10);
  }

  function tx(mode) {
    return openDb().then(function (db) {
      var transaction = db.transaction(STORE, mode);
      var store = transaction.objectStore(STORE);
      return { db: db, tx: transaction, store: store };
    });
  }

  function requestToPromise(req) {
    return new Promise(function (resolve, reject) {
      req.onsuccess = function () {
        resolve(req.result);
      };
      req.onerror = function () {
        reject(req.error);
      };
    });
  }

  var OfflineQueue = {
    enqueue: function (operation) {
      var op = operation || {};
      if (!op.id) op.id = uuid();
      if (!op.type) op.type = "unknown";
      if (!op.payload) op.payload = {};
      if (!op.createdAt) op.createdAt = Date.now();
      if (!op.status) op.status = "pending";
      if (typeof op.retryCount !== "number") op.retryCount = 0;
      if (typeof op.lastError !== "string" && op.lastError !== null)
        op.lastError = null;
      if (!op.actor)
        op.actor = (window.ospConfig && window.ospConfig.currentUser) || "";

      return tx("readwrite").then(function (ctx) {
        return requestToPromise(ctx.store.put(op)).then(function () {
          ctx.db.close();
          OfflineQueue.notify();
          return op.id;
        });
      });
    },

    getAll: function () {
      return tx("readonly").then(function (ctx) {
        return requestToPromise(ctx.store.getAll()).then(function (rows) {
          ctx.db.close();
          return rows || [];
        });
      });
    },

    get: function (id) {
      return tx("readonly").then(function (ctx) {
        return requestToPromise(ctx.store.get(id)).then(function (row) {
          ctx.db.close();
          return row || null;
        });
      });
    },

    remove: function (id) {
      return tx("readwrite").then(function (ctx) {
        return requestToPromise(ctx.store.delete(id)).then(function () {
          ctx.db.close();
          OfflineQueue.notify();
        });
      });
    },

    update: function (id, patch) {
      return OfflineQueue.get(id).then(function (existing) {
        if (!existing) return null;
        var merged = Object.assign({}, existing, patch || {});
        return tx("readwrite").then(function (ctx) {
          return requestToPromise(ctx.store.put(merged)).then(function () {
            ctx.db.close();
            OfflineQueue.notify();
            return merged;
          });
        });
      });
    },

    countPending: function () {
      return OfflineQueue.getAll().then(function (rows) {
        return rows.filter(function (r) {
          return (
            r.status === "pending" ||
            r.status === "failed" ||
            r.status === "requires_auth"
          );
        }).length;
      });
    },

    _listeners: [],
    onStatusChange: function (cb) {
      if (typeof cb === "function") OfflineQueue._listeners.push(cb);
    },
    notify: function () {
      OfflineQueue.countPending().then(function (n) {
        OfflineQueue._listeners.forEach(function (cb) {
          try {
            cb(n);
          } catch (e) {
            /* ignore */
          }
        });
        // Update a default status element if present.
        var el = document.getElementById("syncStatus");
        if (el) {
          if (n === 0) {
            el.textContent = "Online — zsynchronizowano";
            el.className = "sync-status sync-ok";
          } else {
            el.textContent = "Offline — " + n + " oczekuje";
            el.className = "sync-status sync-pending";
          }
        }
      });
    },

    // Migrate legacy localStorage queues into IndexedDB (best effort, once).
    migrateLegacy: function () {
      var keys = [
        "osp_quick_queue_v2",
        "osp_quicktrip_queue_v2",
        "osp_quick_queue_v1",
      ];
      var migrated = 0;
      keys.forEach(function (key) {
        var raw = null;
        try {
          raw = localStorage.getItem(key);
        } catch (e) {
          raw = null;
        }
        if (!raw) return;
        var parsed = null;
        try {
          parsed = JSON.parse(raw);
        } catch (e) {
          parsed = null;
        }
        if (!Array.isArray(parsed)) return;
        parsed.forEach(function (item) {
          if (!item || !item.payload) return;
          var op = {
            id: item.localId || item._localId || item._local_id || uuid(),
            type: "trip.start",
            payload: item.payload,
            createdAt: item.queuedAt || Date.now(),
            status: "pending",
          };
          OfflineQueue.enqueue(op)
            .then(function () {
              migrated += 1;
            })
            .catch(function () {});
        });
        try {
          localStorage.removeItem(key);
        } catch (e) {
          /* ignore */
        }
      });
      return migrated;
    },
  };

  window.OfflineQueue = OfflineQueue;

  // Auto-migrate on load.
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", function () {
      OfflineQueue.migrateLegacy();
      OfflineQueue.notify();
    });
  } else {
    OfflineQueue.migrateLegacy();
    OfflineQueue.notify();
  }
})();
