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
    // Signature a selected File was imported under while its outcome is
    // unresolved, so a retry of the same File keeps its key even if the
    // signature method changes (metadata one time, SHA-256 the next).
    var fileSignatures = typeof WeakMap === "function" ? new WeakMap() : null;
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

    // True only when the write went through; false when storage is blocked or
    // full (memory still holds the key for this page, but a reopened page cannot
    // recover it).
    function writeStored(id, entry) {
      var store = storage();
      if (!store) return false;
      try {
        store.setItem(STORAGE_PREFIX + id, JSON.stringify(entry));
        return true;
      } catch (e) {
        return false;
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

    // Resolves to { key, durable } (durable: the key is in localStorage, so a
    // reopened page can recover it), or to { settled } when another tab already
    // confirmed an import of this file and this page has no unresolved key of its
    // own: the caller must ask before starting a new import. force, if set, is
    // { key, ts } of the settled record the user was shown: the confirmation only
    // counts for that record, so if the slot changed meanwhile (another tab
    // settled a repeat) nothing is sent and the user is asked to try again.
    // A page that already has its own operation for the file retries it (never
    // adopts another key, never republishes it). Else it adopts the key another
    // tab published, or publishes a new one into the empty slot; under the lock
    // two tabs starting together end up with one key.
    function keyFor(sig, force) {
      var id = registryId(sig);
      return withLock(sig, function () {
        var entry = memory[id];
        if (!fresh(entry)) {
          delete memory[id];
          entry = null;
        }
        var stored = sig.persistent ? readStored(id) : undefined;
        if (entry && !entry.settled) {
          // This page's own unresolved key: retried, never replaced.
          return { key: entry.key, durable: entry.durable };
        }
        // Readable stored operation data takes precedence over a settled result
        // this page only remembers in memory (it may be stale).
        var memSettled = entry && entry.settled ? entry : null;
        if (memSettled && !stored && !force) return { settled: memSettled };
        // Unreadable storage (undefined) cannot confirm the shown record, unless
        // that record was created without readable storage (owned by this page
        // only, never shared).
        if (
          force &&
          !(
            (stored && stored.settled && stored.key === force.key && stored.ts === force.ts) ||
            // The settled result lives only in this page's memory, and the slot
            // still holds this operation's pending key (or nothing).
            (memSettled &&
              memSettled.key === force.key &&
              memSettled.ts === force.ts &&
              (stored === null ||
                (stored === undefined && memSettled.memoryOnly) ||
                (stored && !stored.settled && stored.key === force.key)))
          )
        ) {
          // The slot no longer holds the settled record the user was shown.
          return { changed: true };
        }
        if (stored && stored.settled) {
          if (!force) return { settled: stored };
        }
        if (stored && !stored.settled && !(force && memSettled)) {
          if (memSettled && memSettled.key === stored.key && !force) {
            return { settled: entry }; // settled here, not saved to storage
          }
          entry = { key: stored.key, ts: stored.ts, durable: true };
        } else {
          entry = { key: newKey(), ts: Date.now(), durable: false };
          // Readable storage: publish. Unreadable (undefined): memory only.
          if (stored !== undefined) {
            entry.durable = writeStored(id, { key: entry.key, ts: entry.ts });
          }
        }
        memory[id] = entry;
        return { key: entry.key, durable: entry.durable };
      });
    }

    // Only call when the import route established the outcome of this exact key.
    // The pending entry is not deleted but turned into a settled record (key,
    // outcome, counts, time): it proves this operation committed, so another tab
    // that still has an unknown result for it, once reopened, asks before it
    // starts a second import. It expires with the replay window. A different key
    // stored for the same file (by another tab) is left alone; the compare and the
    // write run under the same lock as publication.

    function forget(sig, key, data) {
      var id = registryId(sig);
      // Nothing was written (no valid rows): not proof of an import, and not
      // proof that no other request with this key committed. Leave the pending
      // key as it is (also for a confirmed repeat), so a retry reuses it.
      var wrote = data.imported !== 0; // a zero-row batch wrote nothing
      return withLock(sig, function () {
        var own = memory[id] && memory[id].key === key ? memory[id] : null;
        var ts = own ? own.ts : Date.now();
        if (!wrote) return; // pending key stays, in memory and in storage
        if (own) delete memory[id];
        var record = {
          key: key,
          ts: ts,
          settled: true,
          outcome: data.outcome,
          at: Date.now(),
          imported: data.imported,
          errors: data.errors,
        };
        // If the settled result cannot be saved, remember it in this page's
        // memory, so selecting the same file again still asks before repeating.
        function keepInMemory(memoryOnly) {
          record.memoryOnly = memoryOnly;
          memory[id] = record;
        }
        if (!sig.persistent) return keepInMemory(true);
        var current = readStored(id);
        // Storage unreadable now: the result is private to this page only if the
        // key itself was never published to or adopted from storage.
        if (current === undefined) return keepInMemory(!(own && own.durable));
        if (current && (current.key !== key || current.settled)) {
          // Storage holds a settled version of this key or another operation's
          // pending key: leave storage alone, but remember this confirmed
          // result here, so this page still asks if storage later becomes
          // unreadable. A settled record of a different key is not overridden.
          if (current.key === key || !current.settled) keepInMemory(false);
          return;
        }
        record.ts = current ? current.ts : ts;
        writeStored(id, record);
        // Keep a copy in memory even after a durable save: if storage later
        // becomes unreadable, this page still asks before repeating the import.
        // Readable storage still takes precedence over this copy.
        keepInMemory(false);
      });
    }

    function showResult(ok, message) {
      result.textContent = "";
      var alertDiv = document.createElement("div");
      alertDiv.className = ok ? "alert alert-success" : "alert alert-warning";
      alertDiv.textContent = message;
      result.appendChild(alertDiv);
    }

    var OTHER_TAB =
      " Sukces w innej karcie potwierdza zapis tylko wtedy, gdy dotyczył tego samego " +
      "klucza importu; w przeciwnym razie wynik tej próby pozostaje nieznany, więc " +
      "sprawdź listę tankowań.";

    function showUnknown(sig) {
      if (sig && sig.persistent && !sig.durable) {
        // The content hash works, but the key could not be saved in localStorage.
        showResult(
          false,
          "Nie wiadomo, czy import się udał (brak odpowiedzi serwera). " +
            "Nie udało się zapisać klucza importu w tej przeglądarce (pamięć lokalna " +
            "jest zablokowana lub pełna), więc zabezpieczone ponowienie działa tylko, " +
            "dopóki ta strona jest otwarta. Najpierw sprawdź listę tankowań albo logi " +
            "systemowe, czy wpisy zostały zapisane, zanim zamkniesz lub odświeżysz " +
            "stronę; po ponownym otwarciu import byłby nową operacją i mógłby dodać " +
            "wpisy drugi raz." +
            OTHER_TAB,
        );
        return;
      }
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
            "mógłby dodać wpisy drugi raz." +
            OTHER_TAB,
        );
        return;
      }
      var locksApi = typeof navigator !== "undefined" ? navigator.locks : null;
      if (!locksApi || typeof locksApi.request !== "function") {
        // Without Web Locks another tab can replace the stored key, so a
        // reopened page may adopt a different operation's key.
        showResult(
          false,
          "Nie wiadomo, czy import się udał (brak odpowiedzi serwera). " +
            "Sprawdź listę tankowań albo logi systemowe. Ponowienie na tej samej, " +
            "otwartej stronie użyje tego samego klucza. Po zamknięciu lub ponownym " +
            "otwarciu strony najpierw sprawdź listę tankowań: ta przeglądarka nie " +
            "gwarantuje, że zapisany klucz należy do tej próby. Wysyłaj plik ponownie " +
            "tylko wtedy, gdy wpisów nie ma, i tylko w ciągu " +
            replayDays +
            " dni od pierwszej próby." +
            OTHER_TAB,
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
          "wpisy już są na liście." +
          OTHER_TAB,
      );
    }

    var refocusButton = false;

    function setBusy(busy) {
      // The file cannot change while a request is in flight.
      if (busy) {
        refocusButton =
          document.activeElement === btn || document.activeElement === document.body;
      }
      fileInput.disabled = busy;
      btn.disabled = busy;
      if (busy) {
        btn.setAttribute("aria-busy", "true");
        btn.textContent = "Importowanie…";
      } else {
        btn.removeAttribute("aria-busy");
        btn.textContent = "Importuj";
        // Disabling the button drops focus to <body>; give it back.
        if (
          refocusButton &&
          (document.activeElement === document.body || document.activeElement === btn)
        ) {
          btn.focus();
        }
        refocusButton = false;
      }
    }

    function settledMessage(rec) {
      var when = new Date(rec.at || rec.ts).toLocaleString("pl-PL");
      var counts =
        typeof rec.imported === "number"
          ? " (" + rec.imported + " wpisów, " + (rec.errors || 0) + " błędów)"
          : "";
      return (
        "Według zapisu w tej przeglądarce ten plik został już zaimportowany " +
        when + counts + ". Jeśli baza była odtwarzana z kopii, sprawdź listę " +
        "tankowań. Czy zaimportować go ponownie? Wpisy mogą zostać dodane drugi raz."
      );
    }

    function upload(file, sig) {
      function go(res) {
        sig.durable = res.durable;
        return send(file, sig, res.key);
      }
      return keyFor(sig, false).then(function (res) {
        if (!res.settled) return go(res);
        var again =
          typeof window.confirm === "function" && window.confirm(settledMessage(res.settled));
        if (!again) {
          showResult(false, "Import anulowany: ten plik był już wcześniej zaimportowany.");
          return;
        }
        return keyFor(sig, { key: res.settled.key, ts: res.settled.ts }).then(function (next) {
          if (next.changed) {
            showResult(
              false,
              "Stan importu tego pliku zmienił się w innej karcie od czasu " +
                "potwierdzenia. Nic nie wysłano: wyślij plik jeszcze raz i sprawdź nowe " +
                "informacje.",
            );
            return;
          }
          return go(next);
        });
      });
    }

    // Refreshing is safe for the retry only if the key survives a reload.
    // Checked when the 413 arrives, not only at upload start: the stored key
    // may have been removed or replaced by another tab meanwhile.
    function tooLargeAdvice(sig, key) {
      var stored = sig && sig.persistent ? readStored(registryId(sig)) : undefined;
      if (sig && sig.persistent && sig.durable && stored && stored.key === key) {
        return "Odśwież stronę, aby zobaczyć aktualny limit. ";
      }
      return (
        "Klucz ponowienia jest tylko w pamięci tej strony: zanim ją odświeżysz, " +
        "sprawdź listę tankowań, czy wcześniejsza próba nie zapisała wpisów. "
      );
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
          // 413 comes from nginx (HTML) or Flask (JSON) and means this request
          // was refused before any import ran. It says nothing about an earlier
          // attempt with the same key, so the key is kept. The page's own limit
          // label may be stale, so only the server's JSON message is quoted.
          return r.json().then(
            function (data) {
              var serverMessage =
                data && data.code === "payload_too_large" && typeof data.message === "string"
                  ? data.message + " "
                  : "";
              showResult(
                false,
                (serverMessage || "Serwer odrzucił plik jako za duży. ") +
                  tooLargeAdvice(sig, key) +
                  "W tej próbie nic nie zaimportowano.",
              );
            },
            function () {
              showResult(
                false,
                "Serwer odrzucił plik jako za duży. " +
                  tooLargeAdvice(sig, key) +
                  "W tej próbie nic nie zaimportowano.",
              );
            },
          );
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
            if (data && res.status === 200 && data.success === true && data.outcome === "no_rows") {
              // Nothing written by this request, key outcome not established:
              // show the counts and keep the pending key for a retry.
              showResult(!data.errors, data.message || "Nie zaimportowano żadnych wpisów.");
            } else if (data && data.message && res.status < 500 && data.outcome !== "unknown") {
              showResult(false, data.message);
            } else {
              // Unknown outcome (5xx, or the route says the write is indeterminate):
              // the batch may have been committed. Keep the key.
              showUnknown(sig);
            }
            return;
          }
          return forget(sig, key, data).then(function () {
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
          var pinned = fileSignatures && fileSignatures.get(file);
          if (pinned) {
            var pinnedEntry = memory[registryId(pinned)];
            if (fresh(pinnedEntry) && !pinnedEntry.settled) sig = pinned;
            else fileSignatures.delete(file);
          }
          if (fileSignatures) fileSignatures.set(file, sig);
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
