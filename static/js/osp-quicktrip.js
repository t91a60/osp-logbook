/* osp-quicktrip.js
   Quick Trip: optimistic active-trip UI, server sync with CSRF,
   offline queue (localStorage), and undo toast.
*/
(function () {
  "use strict";

  var QUEUE_KEY = "osp_quick_queue_v2";
  var INTERMEDIATE_QUEUE_KEY = "osp_quicktrip_queue_v2";
  // Legacy key kept for backwards-compatible localStorage migration.
  var LEGACY_QUEUE_KEY = "osp_quick_queue_v1";
  var PENDING_UNDO_ID = null;

  function formatLocalTime(now) {
    return (
      String(now.getHours()).padStart(2, "0") +
      ":" +
      String(now.getMinutes()).padStart(2, "0")
    );
  }

  function formatLocalDate(now) {
    return (
      now.getFullYear() +
      "-" +
      String(now.getMonth() + 1).padStart(2, "0") +
      "-" +
      String(now.getDate()).padStart(2, "0")
    );
  }

  function buildLocalId() {
    return "quick-" + Date.now() + "-" + Math.random().toString(36).slice(2, 8);
  }

  function getCsrfToken() {
    if (window.ospConfig && window.ospConfig.csrfToken) {
      var fromConfig = String(window.ospConfig.csrfToken || "").trim();
      if (fromConfig) return fromConfig;
    }

    var meta = document.querySelector('meta[name="csrf-token"]');
    var fromMeta = meta ? (meta.getAttribute("content") || "").trim() : "";
    if (fromMeta) return fromMeta;

    var hidden = document.querySelector('input[name="_csrf_token"]');
    return hidden ? (hidden.value || "").trim() : "";
  }

  function getCurrentDriver() {
    var quickDriverSelect = document.getElementById("quickDriverSelect");
    if (quickDriverSelect) {
      var selected = String(quickDriverSelect.value || "").trim();
      if (selected && selected !== "__manual__") return selected;
    }

    var quickDriverInput = document.getElementById("quickDriver");
    if (quickDriverInput) {
      var fromInput = String(quickDriverInput.value || "").trim();
      if (fromInput) return fromInput;
    }

    if (window.ospConfig && window.ospConfig.currentUser) {
      return String(window.ospConfig.currentUser).trim();
    }
    var topbarName = document.querySelector(".topbar-user span");
    return topbarName ? String(topbarName.textContent || "").trim() : "";
  }

  function getApiEndpoint() {
    if (window.ospConfig && window.ospConfig.apiAddTrip) {
      return window.ospConfig.apiAddTrip;
    }
    return "/api/trips";
  }

  function loadQueue() {
    try {
      var parsed = JSON.parse(localStorage.getItem(QUEUE_KEY) || "[]");
      return Array.isArray(parsed) ? parsed : [];
    } catch (_err) {
      // Corrupted data — clear and return empty
      try {
        localStorage.removeItem(QUEUE_KEY);
      } catch (_e) {
        /* ignore */
      }
      return [];
    }
  }

  function saveQueue(queue) {
    // Simple optimistic locking: check and set a lock flag
    var lockKey = QUEUE_KEY + "_lock";
    var lockExpire = QUEUE_KEY + "_lock_expire";
    var now = Date.now();

    // Clean stale locks (older than 5 seconds)
    var lockTime = parseInt(localStorage.getItem(lockExpire) || "0", 10);
    if (lockTime && now - lockTime > 5000) {
      localStorage.removeItem(lockKey);
      localStorage.removeItem(lockExpire);
    }

    // Try to acquire lock
    if (localStorage.getItem(lockKey)) {
      // Another tab has the lock — schedule a retry
      setTimeout(function () {
        saveQueue(queue);
      }, 50);
      return;
    }

    localStorage.setItem(lockKey, "1");
    localStorage.setItem(lockExpire, String(now));

    try {
      localStorage.setItem(QUEUE_KEY, JSON.stringify(queue));
    } finally {
      localStorage.removeItem(lockKey);
      localStorage.removeItem(lockExpire);
    }
  }

  function migrateLegacyQueue() {
    if (localStorage.getItem(QUEUE_KEY)) return;

    var legacy;
    try {
      legacy = JSON.parse(
        localStorage.getItem(INTERMEDIATE_QUEUE_KEY) ||
          localStorage.getItem(LEGACY_QUEUE_KEY) ||
          "[]",
      );
    } catch (_err) {
      legacy = [];
    }
    if (!Array.isArray(legacy) || !legacy.length) return;

    var migrated = legacy
      .map(function (item, index) {
        var payload = item && item.payload ? item.payload : item;
        // Legacy payloads may contain `_local_id` from older quick-trip drafts.
        var localId = item && (item.localId || item._localId || item._local_id);
        return {
          localId: localId || "legacy-" + Date.now() + "-" + index,
          payload: payload || {},
          queuedAt: item && item.queuedAt ? item.queuedAt : Date.now(),
        };
      })
      .filter(function (item) {
        return item && item.payload && Object.keys(item.payload).length;
      });

    if (!migrated.length) return;
    saveQueue(migrated);
    localStorage.removeItem(INTERMEDIATE_QUEUE_KEY);
    localStorage.removeItem(LEGACY_QUEUE_KEY);
  }

  function withQueueLock(mutator) {
    // B.6 — Web Locks API: atomowy read-modify-write kolejki współdzielonej
    // między zakładkami. Chroni przed utratą wpisu przy jednoczesnym zapisie
    // w dwóch kartach (np. list + quick-trip). Brak wolnych karabinków →
    // sekwencyjna obietnica + lokalny lock w saveQueue() (fallback dla Safari).
    if (navigator.locks && typeof navigator.locks.request === "function") {
      return navigator.locks.request(
        "osp_quick_queue_lock",
        { mode: "exclusive" },
        function () {
          var queue = loadQueue();
          mutator(queue);
          saveQueue(queue);
        },
      );
    }
    return Promise.resolve().then(function () {
      var queue = loadQueue();
      mutator(queue);
      saveQueue(queue);
    });
  }

  function enqueue(payload) {
    return withQueueLock(function (queue) {
      queue.push(payload);
    });
  }

  function removeFromQueueById(localId) {
    return withQueueLock(function (queue) {
      var idx = 0;
      while (idx < queue.length) {
        if (queue[idx] && queue[idx].localId === localId) {
          queue.splice(idx, 1);
        } else {
          idx += 1;
        }
      }
    });
  }

  function showUndoToast(localId) {
    var container = document.getElementById("toastContainer");
    if (!container) {
      if (typeof showToast === "function")
        showToast("Wyjazd rozpoczęty.", "success", 2600);
      return;
    }

    var toast = document.createElement("div");
    toast.className = "toast success";
    toast.setAttribute("role", "status");

    var text = document.createElement("span");
    text.className = "toast-message";
    text.textContent = "Wyjazd rozpoczęty.";

    var undoBtn = document.createElement("button");
    undoBtn.type = "button";
    undoBtn.className = "btn btn-sm";
    undoBtn.style.minHeight = "36px";
    undoBtn.style.marginLeft = "6px";
    undoBtn.style.width = "auto";
    undoBtn.style.padding = "0 12px";
    undoBtn.textContent = "Cofnij";

    undoBtn.addEventListener("click", function () {
      removeFromQueueById(localId);
      if (window.ActiveTrip && typeof window.ActiveTrip.clear === "function") {
        window.ActiveTrip.clear();
      }
      if (toast.parentElement) toast.remove();
      PENDING_UNDO_ID = null;
      if (typeof showToast === "function")
        showToast("Cofnięto szybki wyjazd.", "info", 2400);
    });

    toast.appendChild(text);
    toast.appendChild(undoBtn);
    container.appendChild(toast);

    PENDING_UNDO_ID = localId;
    setTimeout(function () {
      if (PENDING_UNDO_ID === localId) PENDING_UNDO_ID = null;
      if (toast.parentElement) {
        toast.classList.add("dismiss");
        setTimeout(function () {
          if (toast.parentElement) toast.remove();
        }, 220);
      }
    }, 7000);
  }

  function syncCardActions(activeData) {
    var completeLink = document.getElementById("activeTripCompleteLink");
    var finishLink = document.getElementById("activeTripFinishLink");
    if (!completeLink && !finishLink) return;

    var vehicleId =
      activeData && activeData.vehicleId ? String(activeData.vehicleId) : "";
    var base = "/wyjazdy?complete=1";
    var href = vehicleId
      ? base + "&vehicle_id=" + encodeURIComponent(vehicleId)
      : base;

    if (completeLink) completeLink.setAttribute("href", href);
    if (finishLink) finishLink.setAttribute("href", href + "#trip_time_end");
  }

  function getQuickTripPayload() {
    var sheet = document.getElementById("quickTripSheet");
    if (!sheet) return null;

    var purposeInput = document.getElementById("quickPurposeInput");
    var purposeCustom = purposeInput
      ? String(purposeInput.value || "").trim()
      : "";
    if (!purposeCustom) {
      if (typeof showToast === "function")
        showToast("Opisz cel wyjazdu.", "error", 3200);
      if (window.Haptics && typeof window.Haptics.error === "function")
        window.Haptics.error();
      return null;
    }
    var purpose = purposeCustom;

    var now = new Date();
    var vehicleId = String(sheet.dataset.vehicleId || "").trim();
    var vehicleName = String(sheet.dataset.vehicleName || "—");
    var quickVehicleSelect = document.getElementById("quickVehicleSelect");
    if (quickVehicleSelect) {
      var selectedOption =
        quickVehicleSelect.options[quickVehicleSelect.selectedIndex];
      vehicleId = String(quickVehicleSelect.value || "").trim();
      vehicleName = selectedOption
        ? String(
            selectedOption.dataset.name || selectedOption.textContent || "—",
          ).trim()
        : vehicleName;
    }

    if (!vehicleId) {
      if (typeof showToast === "function")
        showToast("Brak pojazdu do szybkiego wyjazdu.", "error", 3200);
      return null;
    }

    var driver = getCurrentDriver();
    if (!driver) {
      if (typeof showToast === "function")
        showToast("Podaj kierowcę.", "error", 3200);
      if (window.Haptics && typeof window.Haptics.error === "function")
        window.Haptics.error();
      return null;
    }

    var odoStartInput = document.getElementById("quickOdoStart");
    var odoStartValue = odoStartInput
      ? String(odoStartInput.value || "").trim()
      : "";
    var odoStartNumber = parseInt(odoStartValue, 10);
    if (!odoStartValue || isNaN(odoStartNumber) || odoStartNumber <= 0) {
      if (typeof showToast === "function")
        showToast("Podaj licznik start (km).", "error", 3200);
      if (window.Haptics && typeof window.Haptics.error === "function")
        window.Haptics.error();
      return null;
    }

    // Honour the user-supplied start time; fall back to current time.
    var timeStartInput = document.getElementById("quickTimeStart");
    var timeStartStr =
      timeStartInput && timeStartInput.value.trim()
        ? timeStartInput.value.trim()
        : formatLocalTime(now);
    var timeStartMs = now.getTime();
    if (/^\d{2}:\d{2}$/.test(timeStartStr)) {
      var parts = timeStartStr.split(":");
      var parsedHour = parseInt(parts[0], 10);
      var parsedMinute = parseInt(parts[1], 10);
      var isValidHour =
        !isNaN(parsedHour) && parsedHour >= 0 && parsedHour <= 23;
      var isValidMinute =
        !isNaN(parsedMinute) && parsedMinute >= 0 && parsedMinute <= 59;
      if (isValidHour && isValidMinute) {
        var parsedStart = new Date(
          now.getFullYear(),
          now.getMonth(),
          now.getDate(),
          parsedHour,
          parsedMinute,
          0,
          0,
        );
        // Future start time would produce a negative elapsed timer, so clamp to "now".
        var effectiveStartDate =
          parsedStart.getTime() > now.getTime() ? now : parsedStart;
        timeStartMs = effectiveStartDate.getTime();
      }
    }

    return {
      localId: buildLocalId(),
      vehicleId: vehicleId,
      vehicleName: vehicleName,
      purpose: purpose,
      // Keep backend compatibility: minimal UI always maps to custom purpose flow.
      purpose_select: "__inne__",
      purpose_custom: purposeCustom,
      odoStart: String(odoStartNumber),
      driver: driver,
      dateStr: formatLocalDate(now),
      timeStartStr: timeStartStr,
      timeStartMs: timeStartMs,
    };
  }

  function toRequestBody(activeData) {
    return {
      vehicle_id: activeData.vehicleId,
      date: activeData.dateStr,
      time_start: activeData.timeStartStr,
      driver: activeData.driver || "",
      odo_start: activeData.odoStart || "",
      purpose_select: activeData.purpose_select || "",
      purpose_custom: activeData.purpose_custom || "",
    };
  }

  async function postQuickTrip(payload) {
    var csrf = getCsrfToken();
    var form = new FormData();
    Object.keys(payload).forEach(function (key) {
      var value = payload[key];
      if (value !== undefined && value !== null) form.append(key, value);
    });
    form.append("_csrf_token", csrf);

    var controller = new AbortController();
    var timeoutId = setTimeout(function () {
      controller.abort();
    }, 15000);

    var response;
    try {
      response = await fetch(getApiEndpoint(), {
        method: "POST",
        body: form,
        headers: {
          Accept: "application/json",
          "X-CSRFToken": csrf,
        },
        signal: controller.signal,
      });
    } finally {
      clearTimeout(timeoutId);
    }

    var data = {};
    try {
      data = await response.json();
    } catch (_err) {
      data = {};
    }

    if (!response.ok || data.success === false) {
      throw new Error(data.message || "Nie udało się zapisać wyjazdu.");
    }

    return data;
  }

  async function flushQueue() {
    if (!navigator.onLine) return;

    var queue = loadQueue();
    if (!queue.length) return;

    var remaining = [];
    for (var i = 0; i < queue.length; i++) {
      var item = queue[i];
      if (!item || !item.payload) continue;

      if (PENDING_UNDO_ID && item.localId === PENDING_UNDO_ID) {
        remaining.push(item);
        continue;
      }

      try {
        await postQuickTrip(item.payload);
      } catch (_err) {
        remaining.push(item);
      }
    }

    // Atomic merge pod lockiem (B.6): bierzemy wpisy DODANE podczas flusha
    // (nieobecne w snapshotcie `queue`) + wpisy, których nie udało się wysłać.
    // Celowo pomijamy wpisy ze snapshotu wysłane pomyślnie — bez tego po
    // ponownym enqueue spuściłyby się zduplikowane.
    var snapshotIds = {};
    queue.forEach(function (item) {
      if (item && item.localId) snapshotIds[item.localId] = true;
    });
    await withQueueLock(function (current) {
      var kept = {};
      current.forEach(function (item) {
        if (item && item.localId && !snapshotIds[item.localId]) {
          kept[item.localId] = item;
        }
      });
      remaining.forEach(function (item) {
        if (item && item.localId) kept[item.localId] = item;
      });
      saveQueue(
        Object.keys(kept).map(function (key) {
          return kept[key];
        }),
      );
    });
  }

  function queueForRetry(localId, payload) {
    enqueue({
      localId: localId,
      payload: payload,
      queuedAt: Date.now(),
    });
  }

  function loadRecentDrivers() {
    var select = document.getElementById("quickDriverSelect");
    if (!select) return;

    var currentUser =
      window.ospConfig && window.ospConfig.currentUser
        ? String(window.ospConfig.currentUser).trim()
        : "";

    fetch("/api/drivers", {
      headers: { Accept: "application/json" },
    })
      .then(function (res) {
        return res.ok
          ? res.json()
          : Promise.reject(new Error("Failed to fetch drivers"));
      })
      .then(function (drivers) {
        if (!Array.isArray(drivers) || !drivers.length) return;

        // Deduplicate, always placing the current user first.
        var seen = {};
        var ordered = [];

        // Current user goes first (if known)
        if (currentUser) {
          seen[currentUser] = true;
          ordered.push(currentUser);
        }

        drivers.forEach(function (name) {
          var val = String(name || "").trim();
          if (!val || seen[val]) return;
          seen[val] = true;
          ordered.push(val);
        });

        // Rebuild option list
        var fragment = document.createDocumentFragment();
        ordered.forEach(function (val, index) {
          var opt = document.createElement("option");
          opt.value = val;
          opt.textContent = val;
          if (index === 0) opt.selected = true;
          fragment.appendChild(opt);
        });

        var manualOpt = document.createElement("option");
        manualOpt.value = "__manual__";
        manualOpt.textContent = "Inny — wpisz ręcznie";
        fragment.appendChild(manualOpt);

        // Replace children, keeping the select otherwise intact
        while (select.firstChild) select.removeChild(select.firstChild);
        select.appendChild(fragment);

        // Trigger sync so the text input reflects the new selection
        select.dispatchEvent(new Event("change"));
      })
      .catch(function () {
        /* silently keep existing options on network error */
      });
  }

  async function handleQuickTripConfirm() {
    var activeData = getQuickTripPayload();
    if (!activeData) return;

    var requestPayload = toRequestBody(activeData);

    if (window.ActiveTrip && typeof window.ActiveTrip.save === "function") {
      window.ActiveTrip.save(activeData);
      window.ActiveTrip.renderCard();
    }
    syncCardActions(activeData);

    if (typeof closeQuickSheet === "function") closeQuickSheet();
    if (window.Haptics && typeof window.Haptics.success === "function")
      window.Haptics.success();

    showUndoToast(activeData.localId);

    try {
      await postQuickTrip(requestPayload);
      if (typeof showToast === "function") {
        showToast("Szybki wyjazd zapisany.", "success", 2600);
      }
      await flushQueue();
      if (
        window.ActiveTrip &&
        typeof window.ActiveTrip.syncFromServer === "function"
      ) {
        window.ActiveTrip.syncFromServer();
      }
    } catch (_err) {
      // Rollback optimistic UI — clear the active trip card
      if (window.ActiveTrip && typeof window.ActiveTrip.clear === "function") {
        window.ActiveTrip.clear();
      }
      queueForRetry(activeData.localId, requestPayload);
      if (typeof showToast === "function") {
        showToast(
          "Brak połączenia — zapisano do kolejki offline.",
          "info",
          4200,
        );
      }
    }
  }

  function bootstrapQuickTrip() {
    window.confirmQuickTrip = handleQuickTripConfirm;
    window._ospQuickTripConfirm = handleQuickTripConfirm;
    migrateLegacyQueue();

    document.addEventListener("click", function (e) {
      var btn = e.target.closest('[data-quick-trip-trigger="1"]');
      if (!btn) return;
      if (typeof window.startQuickTrip === "function") {
        window.startQuickTrip(btn);
      }
    });

    var closeBtn = document.getElementById("quickTripCloseBtn");
    if (closeBtn) {
      closeBtn.addEventListener("click", function () {
        if (typeof window.closeQuickSheet === "function") {
          window.closeQuickSheet();
        }
      });
    }

    var backdrop = document.getElementById("quickTripBackdrop");
    if (backdrop) {
      backdrop.addEventListener("click", function () {
        if (typeof window.closeQuickSheet === "function") {
          window.closeQuickSheet();
        }
      });
    }

    var confirmBtn = document.getElementById("quickTripConfirmBtn");
    if (confirmBtn) {
      confirmBtn.addEventListener("click", handleQuickTripConfirm);
    }

    document.addEventListener("keydown", function (event) {
      if (event.key !== "Escape") return;
      var sheet = document.getElementById("quickTripSheet");
      if (!sheet || sheet.classList.contains("hidden")) return;
      if (typeof window.closeQuickSheet === "function") {
        window.closeQuickSheet();
      }
    });

    var quickVehicleSelect = document.getElementById("quickVehicleSelect");
    if (quickVehicleSelect) {
      quickVehicleSelect.addEventListener("change", function () {
        var selected =
          quickVehicleSelect.options[quickVehicleSelect.selectedIndex];
        var nextId = String(quickVehicleSelect.value || "").trim();
        var nextName = selected
          ? String(selected.dataset.name || selected.textContent || "").trim()
          : "";
        var sheet = document.getElementById("quickTripSheet");
        if (sheet) {
          sheet.dataset.vehicleId = nextId;
          sheet.dataset.vehicleName = nextName;
        }
        var label = document.getElementById("quickVehicleLabel");
        if (label) label.textContent = nextName || "—";
      });
      quickVehicleSelect.dispatchEvent(new Event("change"));
    }

    var quickDriverSelect = document.getElementById("quickDriverSelect");
    var quickDriver = document.getElementById("quickDriver");
    if (quickDriverSelect && quickDriver) {
      var syncDriverInput = function () {
        var selectedValue = String(quickDriverSelect.value || "").trim();
        if (selectedValue && selectedValue !== "__manual__") {
          quickDriver.value = selectedValue;
          quickDriver.readOnly = true;
          quickDriver.setAttribute("aria-readonly", "true");
          quickDriver.classList.add("quick-trip-readonly");
          return;
        }
        quickDriver.readOnly = false;
        quickDriver.removeAttribute("aria-readonly");
        quickDriver.classList.remove("quick-trip-readonly");
        if (!quickDriver.value.trim()) quickDriver.focus();
      };
      quickDriverSelect.addEventListener("change", syncDriverInput);
      syncDriverInput();
    }

    // Pre-fill start time with current local time
    var quickTimeStart = document.getElementById("quickTimeStart");
    if (quickTimeStart && !quickTimeStart.value) {
      var now = new Date();
      quickTimeStart.value = formatLocalTime(now);
    }

    // Fetch recent drivers and populate the driver select
    loadRecentDrivers();

    var active =
      window.ActiveTrip && typeof window.ActiveTrip.load === "function"
        ? window.ActiveTrip.load()
        : null;
    syncCardActions(active);

    flushQueue();
    window.addEventListener("online", flushQueue);
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", bootstrapQuickTrip);
  } else {
    bootstrapQuickTrip();
  }
})();
