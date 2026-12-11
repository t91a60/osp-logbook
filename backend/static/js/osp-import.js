/* CSV import page: upload with a per-file idempotency key. */
(function () {
  "use strict";

  var STORAGE_KEY = "osp-import-pending";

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
    var windowMs = replayDays * 24 * 60 * 60 * 1000;

    // Attempts whose outcome is unknown, keyed by the SHA-256 of the file
    // content: { signature: { key, ts } }. They live in localStorage so a retry
    // after closing and reopening the page still sends the original key, and
    // they expire with the server's replay window. A definite answer (success,
    // rejection, 413) removes the entry. Without crypto.subtle (plain HTTP) the
    // signature falls back to name+size+mtime and is only kept in memory.
    var memory = {};

    function storage() {
      try {
        return window.localStorage || null;
      } catch (e) {
        return null;
      }
    }

    function loadPending() {
      var store = storage();
      var pending = {};
      try {
        pending = JSON.parse((store && store.getItem(STORAGE_KEY)) || "{}") || {};
      } catch (e) {
        pending = {};
      }
      var now = Date.now();
      Object.keys(pending).forEach(function (sig) {
        var entry = pending[sig];
        if (!entry || typeof entry.key !== "string" || !(now - entry.ts < windowMs)) {
          delete pending[sig];
        }
      });
      return pending;
    }

    function savePending(pending) {
      var store = storage();
      if (!store) return;
      try {
        if (Object.keys(pending).length) {
          store.setItem(STORAGE_KEY, JSON.stringify(pending));
        } else {
          store.removeItem(STORAGE_KEY);
        }
      } catch (e) {
        /* storage full or blocked: the key still works within this page */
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

    function keyFor(sig) {
      var pending = sig.persistent ? loadPending() : memory;
      var entry = pending[sig.signature];
      if (!entry) {
        entry = { key: newKey(), ts: Date.now() };
        pending[sig.signature] = entry;
      }
      if (sig.persistent) savePending(pending);
      return entry.key;
    }

    function forget(sig) {
      if (sig.persistent) {
        var pending = loadPending();
        delete pending[sig.signature];
        savePending(pending);
      } else {
        delete memory[sig.signature];
      }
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
      formData.append("import_key", keyFor(sig));
      var csrfMeta = document.querySelector('meta[name="csrf-token"]');
      var csrfToken = csrfMeta ? csrfMeta.getAttribute("content") : "";

      return fetch(endpoint, {
        method: "POST",
        headers: { "X-CSRFToken": csrfToken },
        body: formData,
        credentials: "same-origin",
      }).then(function (r) {
        // 413 comes from nginx (HTML) or Flask (JSON) and means the request was
        // refused before any import ran: a definite answer either way.
        if (r.status === 413) {
          forget(sig);
          showResult(
            false,
            "Plik jest za duży dla serwera (limit " + limitLabel + "). Nic nie zaimportowano.",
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
          if (!data || res.status >= 500) {
            // Unknown outcome: the batch may have been committed. Keep the key.
            showUnknown();
            return;
          }
          forget(sig);
          var ok = !!data.success;
          var message = data.message || (ok ? "Import zakończony." : "Błąd importu.");
          showResult(ok && !data.errors, message);
          if (ok) form.reset();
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
