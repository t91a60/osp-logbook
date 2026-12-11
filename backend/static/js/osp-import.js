/* CSV import page: upload with a per-file idempotency key. */
(function () {
  "use strict";

  function signature(file) {
    return [file.name, file.size, file.lastModified].join("|");
  }

  function init() {
    var form = document.getElementById("importForm");
    if (!form) return;
    var fileInput = document.getElementById("csvFile");
    var btn = document.getElementById("importBtn");
    var result = document.getElementById("importResult");
    var limitBytes = parseInt(form.dataset.limitBytes, 10) || 0;
    var limitLabel = form.dataset.limitLabel || "";
    var replayDays = form.dataset.replayDays || "7";
    var endpoint = form.dataset.endpoint;

    // The file and key of the last upload that was sent. Re-selecting the same
    // file (same name, size and modified time) reuses its key, so a retry after
    // a lost response is recognised by the server; any other file gets a new key.
    var attempt = null;

    function newKey() {
      if (window.crypto && window.crypto.randomUUID) return window.crypto.randomUUID();
      return "k" + Date.now().toString(36) + Math.random().toString(36).slice(2, 12);
    }

    function keyFor(file) {
      var sig = signature(file);
      if (!attempt || attempt.signature !== sig) {
        attempt = { signature: sig, key: newKey() };
      }
      return attempt.key;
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
          "wyślij ten sam plik ponownie: serwer rozpozna powtórzenie i nie doda " +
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

      var key = keyFor(file);
      setBusy(true);

      var formData = new FormData();
      formData.append("file", file);
      formData.append("import_key", key);
      var csrfMeta = document.querySelector('meta[name="csrf-token"]');
      var csrfToken = csrfMeta ? csrfMeta.getAttribute("content") : "";

      fetch(endpoint, {
        method: "POST",
        headers: { "X-CSRFToken": csrfToken },
        body: formData,
        credentials: "same-origin",
      })
        .then(function (r) {
          return r.json().then(
            function (data) {
              return { status: r.status, data: data };
            },
            function () {
              return { status: r.status, data: null };
            },
          );
        })
        .then(function (res) {
          var data = res.data;
          if (!data || res.status >= 500) {
            // Unknown outcome: the batch may have been committed. Keep the key.
            showUnknown();
            return;
          }
          var ok = !!data.success;
          var message = data.message || (ok ? "Import zakończony." : "Błąd importu.");
          showResult(ok && !data.errors, message);
          if (ok) {
            form.reset();
            attempt = null;
          }
        })
        .catch(showUnknown)
        .then(function () {
          setBusy(false);
        });
    });
  }

  document.addEventListener("DOMContentLoaded", init);
})();
