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
      OfflineQueue.getAll().then(function (rows) {
        var pending = (rows || []).filter(function (r) {
          return r.status === "pending" || r.status === "syncing";
        });
        var attention = (rows || []).filter(function (r) {
          return r.status === "failed" || r.status === "requires_auth";
        });
        var n = pending.length + attention.length;
        OfflineQueue._listeners.forEach(function (cb) {
          try {
            cb(n);
          } catch (e) {
            /* ignore */
          }
        });
        var el = document.getElementById("syncStatus");
        if (el) {
          if (n === 0) {
            el.textContent = "Online - zsynchronizowano";
            el.className = "sync-status sync-ok";
          } else if (attention.length > 0) {
            el.textContent = "Blad - " + attention.length + " wymaga uwagi";
            el.className = "sync-status sync-error";
          } else {
            el.textContent = "Offline - " + n + " oczekuje";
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

  OfflineQueue.showPending = function () {
    var modal = document.getElementById("pendingOpsModal");
    if (!modal) {
      modal = document.createElement("div");
      modal.id = "pendingOpsModal";
      modal.style.cssText =
        "display:none;position:fixed;inset:0;z-index:10000;align-items:center;justify-content:center;background:rgba(0,0,0,0.5);";
      modal.innerHTML =
        '<div style="background:#fff;max-width:480px;width:90%;max-height:80vh;overflow:auto;border-radius:12px;padding:16px;margin:auto;margin-top:10vh;">' +
        '<h3 style="margin:0 0 12px;">Oczekujące operacje</h3>' +
        '<div id="pendingOpsList"></div>' +
        '<div style="margin-top:12px;display:flex;gap:8px;justify-content:flex-end;">' +
        '<button type="button" id="pendingOpsRetryAll" class="btn btn-primary btn-sm">Ponów wszystkie</button>' +
        '<button type="button" id="pendingOpsClose" class="btn btn-secondary btn-sm">Zamknij</button>' +
        "</div></div>";
      document.body.appendChild(modal);
    }
    var list = document.getElementById("pendingOpsList");
    OfflineQueue.getAll().then(function (rows) {
      if (!list) return;
      if (!rows || !rows.length) {
        list.textContent = "";
        var empty = document.createElement("p");
        empty.textContent = "Brak oczekujących operacji.";
        list.appendChild(empty);
        return;
      }
      list.textContent = "";
      rows.forEach(function (op) {
        var div = document.createElement("div");
        div.style.cssText = "border-bottom:1px solid #eee;padding:8px 0;";
        var strong = document.createElement("strong");
        strong.textContent = op.type || "operacja";
        div.appendChild(strong);
        div.appendChild(document.createTextNode(" "));
        var status = document.createElement("span");
        status.style.cssText = "font-size:12px;color:#666;";
        status.textContent = op.status || "";
        div.appendChild(status);
        div.appendChild(document.createElement("br"));
        var err = document.createElement("span");
        err.style.cssText = "font-size:12px;";
        err.textContent = op.lastError || "";
        div.appendChild(err);
        if (op.status === "requires_auth" || op.status === "failed") {
          var btn = document.createElement("button");
          btn.type = "button";
          btn.className = "btn btn-sm";
          btn.setAttribute("data-retry", op.id);
          btn.textContent = "Ponów";
          div.appendChild(document.createTextNode(" "));
          div.appendChild(btn);
        }
        list.appendChild(div);
      });

      list.querySelectorAll("[data-retry]").forEach(function (btn) {
        btn.addEventListener("click", function () {
          var id = btn.getAttribute("data-retry");
          OfflineQueue.update(id, { status: "pending", lastError: null }).then(
            function () {
              if (typeof window.ospFlushQueue === "function")
                window.ospFlushQueue();
            },
          );
        });
      });
    });

    modal.style.display = "flex";
    var closeBtn = document.getElementById("pendingOpsClose");
    if (closeBtn)
      closeBtn.onclick = function () {
        modal.style.display = "none";
      };
    var retryAll = document.getElementById("pendingOpsRetryAll");
    if (retryAll)
      retryAll.onclick = function () {
        OfflineQueue.getAll().then(function (rows) {
          (rows || []).forEach(function (op) {
            if (op.status === "failed" || op.status === "requires_auth") {
              OfflineQueue.update(op.id, {
                status: "pending",
                lastError: null,
              });
            }
          });
          setTimeout(function () {
            if (typeof window.ospFlushQueue === "function")
              window.ospFlushQueue();
          }, 50);
        });
      };
  };

  // Wire syncStatus click to show pending list.
  document.addEventListener("DOMContentLoaded", function () {
    var el = document.getElementById("syncStatus");
    if (el) {
      var openPending = function () {
        if (
          window.OfflineQueue &&
          typeof window.OfflineQueue.showPending === "function"
        ) {
          window.OfflineQueue.showPending();
        }
      };
      el.addEventListener("click", openPending);
      el.addEventListener("keydown", function (e) {
        if (e.key === "Enter" || e.key === " ") {
          e.preventDefault();
          openPending();
        }
      });
    }
    document.addEventListener("keydown", function (e) {
      if (e.key !== "Escape") return;
      var modal = document.getElementById("pendingOpsModal");
      if (modal && modal.style.display !== "none") {
        modal.style.display = "none";
      }
    });
  });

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
