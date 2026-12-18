/* IndexedDB outbox for idempotent trip operations only. */
(function () {
  "use strict";

  var VERSION = 2; // Envelope version, not the IndexedDB schema version.
  var LEGACY_KEYS = [
    "osp_quick_queue_v1",
    "osp_quick_queue_v2",
    "osp_quicktrip_queue_v2",
  ];
  var running = Promise.resolve();

  function currentActor() {
    var node = document.querySelector('meta[name="osp-account-id"]');
    return node ? node.content : "";
  }

  function isTripEndpoint(path) {
    return (
      path === "/api/trips" || /^\/api\/trips\/[1-9]\d*\/finish$/.test(path)
    );
  }

  function storeRequest(mode, run) {
    return new Promise(function (resolve, reject) {
      var open = indexedDB.open("osp-offline", 1);
      open.onupgradeneeded = function () {
        open.result.createObjectStore("operations", { keyPath: "id" });
      };
      open.onerror = function () {
        reject(open.error);
      };
      open.onsuccess = function () {
        var db = open.result;
        var tx = db.transaction("operations", mode);
        var req = run(tx.objectStore("operations"));
        tx.oncomplete = function () {
          db.close();
          resolve(req.result);
        };
        tx.onabort = function () {
          db.close();
          reject(tx.error || req.error);
        };
      };
    });
  }

  function all() {
    return storeRequest("readonly", function (store) {
      return store.getAll();
    });
  }
  function put(op) {
    return storeRequest("readwrite", function (store) {
      return store.put(op);
    });
  }
  function remove(id) {
    return storeRequest("readwrite", function (store) {
      return store.delete(id);
    });
  }

  function owned(op) {
    var actor = currentActor();
    return (
      actor &&
      op.version === VERSION &&
      op.actor === actor &&
      isTripEndpoint(op.endpoint)
    );
  }

  function hasLegacy(rows) {
    if (
      rows.some(function (op) {
        return op.version !== VERSION;
      })
    )
      return true;
    try {
      return LEGACY_KEYS.some(function (key) {
        return !!localStorage.getItem(key);
      });
    } catch (_) {
      return false;
    }
  }

  async function notify() {
    var status = document.getElementById("syncStatus");
    if (!status || !currentActor()) return;
    try {
      var rows = await all();
      var mine = rows.filter(owned);
      var errors = mine.filter(function (op) {
        return op.status === "failed";
      }).length;
      var legacy = hasLegacy(rows);
      status.className =
        "sync-status " +
        (errors || legacy
          ? "sync-error"
          : mine.length || !navigator.onLine
            ? "sync-pending"
            : "sync-ok");
      status.textContent =
        (mine.length
          ? "Do synchronizacji: " + mine.length
          : !navigator.onLine
            ? "Brak połączenia"
            : "Brak oczekujących wyjazdów") +
        (errors ? " · Do sprawdzenia: " + errors : "") +
        (legacy ? " · Starsze zapisy wymagają weryfikacji" : "");
    } catch (_) {
      status.textContent = "Pamięć offline niedostępna.";
      status.className = "sync-status sync-error";
    }
    updateSyncOffset(status);
  }

  function updateSyncOffset(status) {
    var root = document.documentElement;
    if (!root || !root.style) return;
    if (!status || String(status.className || "").indexOf("sync-ok") !== -1) {
      root.style.removeProperty("--sync-status-offset");
      return;
    }
    if (typeof status.getBoundingClientRect !== "function") return;
    var height = Math.ceil(status.getBoundingClientRect().height);
    if (height > 0) {
      root.style.setProperty(
        "--sync-status-offset",
        Math.max(48, height + 16) + "px",
      );
    }
  }

  async function jsonFetch(path, options) {
    var controller = new AbortController();
    var timer = setTimeout(function () {
      controller.abort();
    }, 15000);
    try {
      var response = await fetch(
        path,
        Object.assign(
          {
            redirect: "error",
            cache: "no-store",
            signal: controller.signal,
          },
          options,
        ),
      );
      var data = await response.json().catch(function () {
        return null;
      });
      return { ok: response.ok, status: response.status, data: data };
    } finally {
      clearTimeout(timer);
    }
  }

  async function credentials() {
    var reply = await jsonFetch("/api/session", {
      headers: { Accept: "application/json" },
    });
    return reply.ok &&
      reply.data &&
      reply.data.user_id === currentActor() &&
      reply.data.csrf_token
      ? reply.data
      : null;
  }

  async function send(op, auth) {
    if (!owned(op) || auth.user_id !== op.actor) return { state: "queued" };
    var form = new FormData();
    op.fields.forEach(function (item) {
      form.append(item[0], item[1]);
    });
    form.set("client_mutation_id", op.id);
    var reply = await jsonFetch(op.endpoint, {
      method: "POST",
      body: form,
      headers: {
        Accept: "application/json",
        "X-CSRFToken": auth.csrf_token,
        "X-OSP-Actor": op.actor,
      },
    });
    if (
      reply.ok &&
      reply.data &&
      reply.data.success === true &&
      Number.isInteger(reply.data.trip_id) &&
      reply.data.trip_id > 0
    ) {
      await remove(op.id);
      return { state: "saved", data: reply.data };
    }
    // Terminal rejections: validation/conflict responses and the stable
    // "forbidden" code (e.g. finishing someone else's trip). Retryable 403s
    // (csrf_invalid, account change) must stay pending.
    var terminal =
      [400, 404, 409, 422].includes(reply.status) ||
      (reply.status === 403 && reply.data && reply.data.code === "forbidden");
    if (terminal && reply.data) {
      op.status = "failed";
      op.lastError = reply.data.message || "Serwer odrzucił zapis.";
      await put(op);
      return { state: "rejected", message: op.lastError };
    }
    // Expired session, server error or unexpected response: never drop the record.
    return { state: "queued" };
  }

  function locked(work) {
    // Serial in this tab; Web Locks also coordinate tabs where available.
    var execute = function () {
      return navigator.locks
        ? navigator.locks.request("osp-trip-outbox-v2", work)
        : work();
    };
    var next = running.then(execute, execute);
    running = next.catch(function () {});
    return next;
  }

  async function submit(path, form) {
    if (!currentActor() || !isTripEndpoint(path))
      throw new Error("Nie można zapisać operacji.");
    var op = {
      id: window.crypto.randomUUID(),
      version: VERSION,
      actor: currentActor(),
      endpoint: path,
      createdAt: Date.now(),
      status: "pending",
      fields: Array.from(form).filter(function (item) {
        return (
          typeof item[1] === "string" &&
          ![
            "_csrf_token",
            "csrf_token",
            "client_mutation_id",
            "_client_mutation_id",
          ].includes(item[0])
        );
      }),
    };
    return locked(async function () {
      var existing = (await all()).find(function (row) {
        return (
          owned(row) &&
          row.endpoint === path &&
          row.status === "pending" &&
          (path.endsWith("/finish") ||
            JSON.stringify(row.fields) === JSON.stringify(op.fields))
        );
      });
      if (existing) {
        throw new Error(
          "Ten zapis już oczekuje. Sprawdź kolejkę synchronizacji.",
        );
      }
      await put(op); // Success only after the write transaction commits.
      var result = { state: "queued" };
      if (navigator.onLine) {
        try {
          var auth = await credentials();
          if (auth) result = await send(op, auth);
          // For an immediate validation error the form remains editable.
          if (result.state === "rejected") await remove(op.id);
        } catch (_) {
          // Outcome uncertain: preserve the same id and payload for retry.
          result = { state: "queued" };
        }
      }
      await notify();
      return result;
    });
  }

  var pendingBody = null;
  var pendingStatus = null;

  function syncToast(message, type) {
    if (typeof window.showToast === "function") window.showToast(message, type);
    var dialog = document.getElementById("pendingOpsDialog");
    if (dialog && dialog.open && pendingStatus) {
      pendingStatus.textContent = "";
      pendingStatus.textContent = message;
    }
  }

  function flush(options) {
    var announce = !!(options && options.announce);
    if (!navigator.onLine || !currentActor()) return Promise.resolve();
    return locked(async function () {
      var changed = false;
      var saved = 0;
      var rejected = 0;
      try {
        var pending = (await all())
          .filter(function (op) {
            return owned(op) && op.status === "pending";
          })
          .sort(function (a, b) {
            return a.createdAt - b.createdAt;
          });
        if (!pending.length) return;
        var auth = await credentials();
        if (!auth) return;
        for (var op of pending) {
          var result = await send(op, auth);
          if (result.state === "queued") break;
          if (result.state === "saved") {
            changed = true;
            saved += 1;
          }
          if (result.state === "rejected") rejected += 1;
        }
      } catch (_) {
        // Preserve the outbox and retry when the next network/page event fires.
      } finally {
        await notify();
        if (changed && window.ActiveTrip) window.ActiveTrip.syncFromServer();
        if (announce && rejected) {
          syncToast(
            "Część zapisanych wyjazdów została odrzucona przez serwer. Sprawdź kolejkę synchronizacji.",
            "error",
          );
        } else if (announce && saved) {
          syncToast(
            saved === 1
              ? "Zsynchronizowano zapisany wyjazd."
              : "Zsynchronizowano zapisane wyjazdy: " + saved + ".",
            "success",
          );
        }
      }
    });
  }

  async function showPending() {
    var rows;
    try {
      rows = await all();
    } catch (_) {
      return;
    }
    var dialog = document.getElementById("pendingOpsDialog");
    if (!dialog) {
      dialog = document.createElement("dialog");
      dialog.id = "pendingOpsDialog";
      dialog.className = "pending-ops-dialog";
      pendingBody = document.createElement("div");
      pendingStatus = document.createElement("p");
      pendingStatus.id = "pendingOpsStatus";
      pendingStatus.className = "sr-only";
      pendingStatus.setAttribute("role", "status");
      pendingStatus.setAttribute("aria-live", "polite");
      dialog.append(pendingBody, pendingStatus);
      document.body.appendChild(dialog);
    }
    if (!dialog.open && pendingStatus) pendingStatus.textContent = "";
    pendingBody.replaceChildren();
    var title = document.createElement("h2");
    title.textContent = "Wyjazdy oczekujące na synchronizację";
    title.id = "pendingOpsTitle";
    dialog.setAttribute("aria-labelledby", "pendingOpsTitle");
    pendingBody.appendChild(title);
    var mine = rows.filter(owned);
    if (!mine.length) pendingBody.append("Brak oczekujących operacji tego konta.");
    if (hasLegacy(rows)) {
      var warning = document.createElement("p");
      warning.textContent =
        "Starsze wpisy pozostają na urządzeniu. Nie będą wysłane automatycznie; skontaktuj się z administratorem.";
      pendingBody.appendChild(warning);
    }
    mine.forEach(function (op) {
      var line = document.createElement("p");
      var label = op.endpoint.endsWith("/finish")
        ? "Zakończenie wyjazdu"
        : "Zapis wyjazdu";
      line.textContent =
        label +
        " · " +
        new Date(op.createdAt).toLocaleString("pl-PL") +
        " · " +
        (op.lastError || "oczekuje");
      var details = document.createElement("details");
      var summary = document.createElement("summary");
      summary.textContent = "Dane do sprawdzenia";
      details.appendChild(summary);
      var fieldLabels = {
        vehicle_id: "Pojazd (ID)",
        date: "Data",
        driver: "Kierowca",
        time_start: "Godzina wyjazdu",
        time_end: "Godzina powrotu",
        odo_start: "Licznik początkowy",
        odo_end: "Licznik końcowy",
        purpose: "Cel",
        purpose_select: "Cel",
        purpose_custom: "Cel",
        notes: "Uwagi",
        "eq_id[]": "Sprzęt (ID)",
        "eq_qty[]": "Ilość",
        "eq_min[]": "Minuty",
      };
      if (op.endpoint.endsWith("/finish"))
        details.append("ID wyjazdu: " + op.endpoint.split("/")[3]);
      var values = document.createElement("ul");
      op.fields.forEach(function (item) {
        if (
          !Object.hasOwn(fieldLabels, item[0]) ||
          !item[1] ||
          item[1] === "__inne__"
        )
          return;
        var li = document.createElement("li");
        li.textContent = fieldLabels[item[0]] + ": " + item[1];
        values.appendChild(li);
      });
      details.appendChild(values);
      if (op.status === "failed") {
        var retry = document.createElement("button");
        retry.type = "button";
        retry.className = "btn btn-secondary btn-sm";
        retry.textContent = "Ponów";
        retry.onclick = function () {
          locked(async function () {
            var current = (await all()).find(function (row) {
              return row.id === op.id;
            });
            if (current && owned(current) && current.status === "failed") {
              current.status = "pending";
              await put(current);
            }
          })
            .then(flush)
            .then(showPending)
            .catch(notify);
        };
        var discard = document.createElement("button");
        discard.type = "button";
        discard.className = "btn btn-danger btn-sm";
        discard.textContent = "Usuń lokalny wpis";
        discard.onclick = function () {
          if (
            !window.confirm(
              "Usuń tylko po sprawdzeniu wpisu w ewidencji. Kontynuować?",
            )
          )
            return;
          return locked(async function () {
            var current = (await all()).find(function (row) {
              return row.id === op.id;
            });
            if (current && owned(current) && current.status === "failed")
              await remove(op.id);
          })
            .then(notify)
            .then(showPending)
            .catch(notify);
        };
        details.append(retry, " ", discard);
      }
      pendingBody.append(line, details);
    });
    var actions = document.createElement("div");
    actions.className = "pending-ops-actions";
    var refresh = document.createElement("button");
    refresh.type = "button";
    refresh.className = "btn btn-primary";
    refresh.textContent = "Synchronizuj";
    refresh.onclick = function () {
      if (!navigator.onLine) {
        syncToast(
          "Brak połączenia. Wyjazdy zostaną wysłane po ponownym połączeniu.",
          "info",
        );
        return;
      }
      flush({ announce: true }).then(showPending);
    };
    var close = document.createElement("button");
    close.type = "button";
    close.className = "btn btn-secondary";
    close.textContent = "Zamknij";
    close.onclick = function () {
      dialog.close();
    };
    actions.append(refresh, close);
    pendingBody.appendChild(actions);
    if (!dialog.open) dialog.showModal();
  }

  window.OfflineQueue = { submit: submit, flush: flush, notify: notify };
  window.addEventListener("online", function () {
    flush({ announce: true });
  });
  window.addEventListener("offline", notify);
  window.addEventListener("resize", function () {
    updateSyncOffset(document.getElementById("syncStatus"));
  });
  document.addEventListener("DOMContentLoaded", function () {
    var status = document.getElementById("syncStatus");
    if (status && currentActor()) {
      status.addEventListener("click", showPending);
      notify();
      flush();
      setInterval(function () {
        if (!document.hidden) flush();
      }, 30000);
    }
  });
})();
