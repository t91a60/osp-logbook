/* CSV import page: upload with a per-file idempotency key. */
(function () {
  "use strict";

  // One localStorage item per account+file ("<prefix><account>:<signature>"), so a
  // write or a cleanup in one tab can never touch another file's entry.
  var STORAGE_PREFIX = "osp-import-pending:";

  function init() {
    var form = document.getElementById("importForm");
    if (!form) return;
    var fileInput = document.getElementById("csvFile");
    var btn = document.getElementById("importBtn");
    var result = document.getElementById("importResult");
    var limitBytes = parseInt(form.dataset.limitBytes, 10) || 0;
    var limitLabel = form.dataset.limitLabel || "";
    var replayDays = parseInt(form.dataset.replayDays, 10) || 7;
    var endpoint = form.dataset.endpoint;
    var accountId = form.dataset.accountId || "";
    var windowMs = replayDays * 24 * 60 * 60 * 1000;

    // Attempts whose outcome is unknown: { "<account>:<signature>": { key, ts } }.
    // The registry is always kept in memory, so a retry on this page reuses the
    // key even when localStorage fails. localStorage is only an extra copy that
    // lets a retry after closing and reopening the page send the original key;
    // entries expire with the server's replay window. The account is part of the
    // registry key, so one account never reuses or clears another's entry.
    //
    // Retrying versus adopting: a page that already holds an unresolved key for
    // the file (memory) always retries THAT key, even if another tab has since
    // stored a different one; it never switches to another operation. Only a page
    // with no key of its own for the file (e.g. after reopening) adopts the stored
    // pending key. Memory never overwrites a stored entry. A key is published to
    // storage only when this page creates a NEW operation (and the slot is empty),
    // never when it merely retries its remembered key: an empty slot may mean
    // another tab already confirmed that batch. A cleanup removes an entry only if
    // it still holds the exact key that was answered. Expired entries are ignored
    // when read and overwritten when the same file is imported again; entries of
    // files that are never imported again are simply left in storage.
    var memory = {};
    // Publish and cleanup are read-check-write sequences on one shared storage
    // item, so they run under a Web Lock named after that item (same account and
    // file): one tab at a time. Without navigator.locks they stay best effort.
    // File objects seen so far, so the metadata fallback can tell selections apart.
    var selections = typeof WeakMap === "function" ? new WeakMap() : null;
    var selectionCount = 0;

    function storage() {
      try {
        return window.localStorage || null;
      } catch (e) {
        return null;
      }
    }

    function fresh(entry) {
      return !!entry && typeof entry.key === "string" && Date.now() - entry.ts < windowMs;
    }

    // The stored entry for one registry id: an entry, null when there is none (or
    // it expired), or undefined when localStorage cannot be read.
    function readStored(id) {
      var store = storage();
      if (!store) return undefined;
      var raw;
      try {
        raw = store.getItem(STORAGE_PREFIX + id);
      } catch (e) {
        return undefined;
      }
      if (!raw) return null;
      var entry = null;
      try {
        entry = JSON.parse(raw);
      } catch (e) {
        entry = null;
      }
      return fresh(entry) ? entry : null;
    }

    function writeStored(id, entry) {
      var store = storage();
      if (!store) return;
      try {
        store.setItem(STORAGE_PREFIX + id, JSON.stringify(entry));
      } catch (e) {
        /* storage full or blocked: memory still holds the key for this page */
      }
    }

    // Compare-and-delete on the exact key; other entries are never touched.
    function removeStored(id, key) {
      var current = readStored(id);
      if (!current || current.key !== key) return;
      try {
        storage().removeItem(STORAGE_PREFIX + id);
      } catch (e) {
        /* blocked */
      }
    }

    function newKey() {
      if (window.crypto && window.crypto.randomUUID) return window.crypto.randomUUID();
      return "k" + Date.now().toString(36) + Math.random().toString(36).slice(2, 12);
    }

    // Resolves to { signature, persistent }.
    function signatureOf(file) {
      var subtle = window.crypto && window.crypto.subtle;
      if (subtle && file.arrayBuffer) {
        return file
          .arrayBuffer()
          .then(function (buf) {
            return subtle.digest("SHA-256", buf);
          })
          .then(function (digest) {
            var hex = Array.prototype.map
              .call(new Uint8Array(digest), function (b) {
                return ("0" + b.toString(16)).slice(-2);
              })
              .join("");
            return { signature: "sha256:" + hex, persistent: true };
          })
          .catch(function () {
            return metaSignature(file);
          });
      }
      return Promise.resolve(metaSignature(file));
    }

    // Fallback without a content hash. Matching metadata does not prove two files
    // are the same, so the signature includes the identity of the selected File
    // object: the same selection (retry without choosing again) keeps its key, a
    // newly selected file gets a new one. Never persisted.
    function metaSignature(file) {
      var id;
      if (selections) {
        id = selections.get(file);
        if (!id) {
          id = ++selectionCount;
          selections.set(file, id);
        }
      } else {
        id = "u" + ++selectionCount; // no WeakMap: never reuse a key by metadata
      }
      return {
        signature: "meta:" + id + "|" + [file.name, file.size, file.lastModified].join("|"),
        persistent: false,
      };
    }

    function registryId(sig) {
      return accountId + ":" + sig.signature;
    }

    function withLock(sig, fn) {
      var locks = typeof navigator !== "undefined" ? navigator.locks : null;
      if (sig.persistent && locks && typeof locks.request === "function") {
        return locks.request(STORAGE_PREFIX + registryId(sig), function () {
          return fn();
        });
      }
      return Promise.resolve().then(fn);
    }

    // Resolves to the key to send. A page that already has its own operation for
    // the file retries it (never adopts another key, never republishes it). Else
    // it adopts the key another tab published, or publishes a new one into the
    // empty slot; under the lock two tabs starting together end up with one key.
    function keyFor(sig) {
      var id = registryId(sig);
      return withLock(sig, function () {
        var entry = memory[id];
        if (!fresh(entry)) {
          delete memory[id];
          entry = null;
        }
        if (entry) return entry.key;
        var stored = sig.persistent ? readStored(id) : undefined;
        if (stored) {
          entry = stored;
        } else {
          entry = { key: newKey(), ts: Date.now() };
          if (stored === null) writeStored(id, entry);
        }
        memory[id] = entry;
        return entry.key;
      });
    }

    // Only call when the import route established the outcome of this exact key.
    // A different key stored for the same file (by another tab) is left alone; the
    // compare and the delete run under the same lock as publication.
    function forget(sig, key) {
      var id = registryId(sig);
      return withLock(sig, function () {
        if (memory[id] && memory[id].key === key) delete memory[id];
        if (sig.persistent) removeStored(id, key);
      });
    }

    function showResult(ok, message) {
      result.classList.remove("hidden");
      result.textContent = "";
      var alertDiv = document.createElement("div");
      alertDiv.className = ok ? "alert alert-success" : "alert alert-warning";
      alertDiv.setAttribute("role", ok ? "status" : "alert");
      alertDiv.textContent = message;
      result.appendChild(alertDiv);
    }

    function showUnknown(sig) {
      if (sig && !sig.persistent) {
        // Metadata fingerprint: the key lives only in this page's memory.
        showResult(
          false,
          "Nie wiadomo, czy import się udał (brak odpowiedzi serwera). " +
            "Nie można trwale rozpoznać tego pliku: zabezpieczone ponowienie działa " +
            "tylko przy zachowaniu obecnego wyboru pliku i otwartej tej strony. " +
            "Najpierw sprawdź listę tankowań albo logi systemowe, czy wpisy zostały " +
            "zapisane, zanim wybierzesz plik ponownie lub odświeżysz stronę; po " +
            "ponownym wyborze pliku albo otwarciu strony import byłby nową operacją i " +
            "mógłby dodać wpisy drugi raz.",
        );
        return;
      }
      showResult(
        false,
        "Nie wiadomo, czy import się udał (brak odpowiedzi serwera). " +
          "Sprawdź listę tankowań albo logi systemowe. Jeśli wpisów nie ma, " +
          "wyślij ten sam plik ponownie, także po zamknięciu i ponownym otwarciu tej " +
          "strony w tej samej przeglądarce: serwer rozpozna powtórzenie i nie doda " +
          "wpisów drugi raz, ale tylko w ciągu " +
          replayDays +
          " dni od pierwszej próby. Po tym czasie nie wysyłaj pliku, jeśli " +
          "wpisy już są na liście.",
      );
    }

    function setBusy(busy) {
      // The file cannot change while a request is in flight.
      fileInput.disabled = busy;
      btn.disabled = busy;
      if (busy) {
        btn.setAttribute("aria-busy", "true");
        btn.textContent = "Importowanie…";
      } else {
        btn.removeAttribute("aria-busy");
        btn.textContent = "Importuj";
      }
    }

    function upload(file, sig) {
      return keyFor(sig).then(function (key) {
        return send(file, sig, key);
      });
    }

    function send(file, sig, key) {
      var formData = new FormData();
      formData.append("file", file);
      formData.append("import_key", key);
      var csrfMeta = document.querySelector('meta[name="csrf-token"]');
      var csrfToken = csrfMeta ? csrfMeta.getAttribute("content") : "";

      return fetch(endpoint, {
        method: "POST",
        headers: { "X-CSRFToken": csrfToken },
        body: formData,
        credentials: "same-origin",
      }).then(function (r) {
        // 413 comes from nginx (HTML) or Flask (JSON) and means this request was
        // refused before any import ran. It says nothing about an earlier
        // attempt with the same key, so the key is kept.
        if (r.status === 413) {
          showResult(
            false,
            "Plik jest za duży dla serwera (limit " + limitLabel + "). " +
              "W tej próbie nic nie zaimportowano.",
          );
          return;
        }
        return r.json().then(
          function (data) {
            return { status: r.status, data: data };
          },
          function () {
            return { status: r.status, data: null };
          },
        ).then(function (res) {
          var data = res.data;
          // Only the import route's own success answer carries the marker.
          var established =
            !!data &&
            res.status === 200 &&
            data.success === true &&
            (data.outcome === "imported" || data.outcome === "replayed");
          if (!established) {
            if (data && data.message && res.status < 500 && data.outcome !== "unknown") {
              showResult(false, data.message);
            } else {
              // Unknown outcome (5xx, or the route says the write is indeterminate):
              // the batch may have been committed. Keep the key.
              showUnknown(sig);
            }
            return;
          }
          return forget(sig, key).then(function () {
            var message = data.message || "Import zakończony.";
            showResult(!data.errors, message);
            form.reset();
          });
        });
      });
    }

    form.addEventListener("submit", function (e) {
      e.preventDefault();
      if (btn.disabled) return;
      var file = fileInput.files[0];
      if (!file) {
        showResult(false, "Wybierz plik CSV do importu.");
        fileInput.focus();
        return;
      }
      if (!/\.csv$/i.test(file.name)) {
        showResult(false, "Plik musi mieć rozszerzenie .csv.");
        return;
      }
      if (limitBytes && file.size > limitBytes) {
        showResult(false, "Plik CSV jest zbyt duży (limit " + limitLabel + ").");
        return;
      }

      setBusy(true);
      return signatureOf(file)
        .then(function (sig) {
          return upload(file, sig).catch(function () {
            showUnknown(sig);
          });
        })
        .catch(function () {
          showUnknown(null);
        })
        .then(function () {
          setBusy(false);
        });
    });
  }

  document.addEventListener("DOMContentLoaded", init);
})();
