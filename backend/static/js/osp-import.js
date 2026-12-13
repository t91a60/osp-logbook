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
    // pending key. Memory never overwrites a stored entry: it is written only when
    // absent, and a cleanup removes an entry only if it still holds the exact key
    // that was answered.
    var memory = {};
    pruneExpired();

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

    // Best effort: drop entries of this app that are past the replay window.
    function pruneExpired() {
      var store = storage();
      if (!store || typeof store.length !== "number" || typeof store.key !== "function") return;
      try {
        var names = [];
        for (var i = 0; i < store.length; i++) names.push(store.key(i));
        names.forEach(function (name) {
          if (!name || name.indexOf(STORAGE_PREFIX) !== 0) return;
          var entry = null;
          try {
            entry = JSON.parse(store.getItem(name));
          } catch (e) {
            entry = null;
          }
          if (!fresh(entry)) store.removeItem(name);
        });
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

    function metaSignature(file) {
      return {
        signature: "meta:" + [file.name, file.size, file.lastModified].join("|"),
        persistent: false,
      };
    }

    function registryId(sig) {
      return accountId + ":" + sig.signature;
    }

    function keyFor(sig) {
      var id = registryId(sig);
      var entry = memory[id];
      if (!fresh(entry)) {
        delete memory[id];
        entry = null;
      }
      var stored = sig.persistent ? readStored(id) : undefined;
      if (!entry) {
        // No operation of our own for this file: adopt the shared pending one.
        entry = stored || { key: newKey(), ts: Date.now() };
      }
      memory[id] = entry;
      // Never replace what another tab stored; fill the slot only when empty.
      if (stored === null) writeStored(id, entry);
      return entry.key;
    }

    // Only call when the import route established the outcome of this exact key.
    // A different key stored for the same file (by another tab) is left alone.
    function forget(sig, key) {
      var id = registryId(sig);
      if (memory[id] && memory[id].key === key) delete memory[id];
      if (sig.persistent) removeStored(id, key);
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

    function showUnknown() {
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
      var formData = new FormData();
      formData.append("file", file);
      var key = keyFor(sig);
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
            if (data && data.message && res.status < 500) {
              showResult(false, data.message);
            } else {
              // Unknown outcome: the batch may have been committed. Keep the key.
              showUnknown();
            }
            return;
          }
          forget(sig, key);
          var message = data.message || "Import zakończony.";
          showResult(!data.errors, message);
          form.reset();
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
          return upload(file, sig);
        })
        .catch(showUnknown)
        .then(function () {
          setBusy(false);
        });
    });
  }

  document.addEventListener("DOMContentLoaded", init);
})();
