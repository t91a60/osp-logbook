/* Quick Trip uses the same trip outbox as the full form. */
(function () {
  "use strict";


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

  // Inline error inside the sheet: the toast sits behind the modal dialog,
  // so the message in the sheet is the primary channel.
  var errorField = null;

  function clearQuickTripError() {
    var box = document.getElementById("quickTripError");
    if (box) {
      box.textContent = "";
      box.classList.add("hidden");
    }
    if (errorField) {
      errorField.removeAttribute("aria-invalid");
      var ids = String(errorField.getAttribute("aria-describedby") || "")
        .split(/\s+/)
        .filter(function (id) {
          return id && id !== "quickTripError";
        });
      if (ids.length) errorField.setAttribute("aria-describedby", ids.join(" "));
      else errorField.removeAttribute("aria-describedby");
      errorField = null;
    }
  }

  function showQuickTripError(message, fieldId) {
    clearQuickTripError();
    var box = document.getElementById("quickTripError");
    if (box) {
      box.textContent = message;
      box.classList.remove("hidden");
    }
    var field = fieldId ? document.getElementById(fieldId) : null;
    if (!field) return;
    field.setAttribute("aria-invalid", "true");
    var ids = String(field.getAttribute("aria-describedby") || "")
      .split(/\s+/)
      .filter(Boolean);
    if (ids.indexOf("quickTripError") === -1) ids.push("quickTripError");
    field.setAttribute("aria-describedby", ids.join(" "));
    errorField = field;
    field.focus();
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
      showQuickTripError("Opisz cel wyjazdu.", "quickPurposeInput");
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
      showQuickTripError("Brak pojazdu do szybkiego wyjazdu.", "quickVehicleSelect");
      return null;
    }

    var driver = getCurrentDriver();
    if (!driver) {
      if (typeof showToast === "function")
        showToast("Podaj kierowcę.", "error", 3200);
      showQuickTripError("Podaj kierowcę.", "quickDriver");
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
      showQuickTripError("Podaj licznik start (km).", "quickOdoStart");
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

  var submitting = false;
  var sheetSession = 0;
  async function handleQuickTripConfirm() {
    if (submitting) return;
    var activeData = getQuickTripPayload();
    if (!activeData) return;
    var sheet = document.getElementById("quickTripSheet");
    var session = sheetSession;
    clearQuickTripError();
    submitting = true;
    try {
      var result = await window.OfflineQueue.submit("/api/trips", Object.entries(toRequestBody(activeData)));
      if (result.state === "rejected") throw new Error(result.message);
      if (session === sheetSession) {
        clearQuickTripError();
        if (!sheet || sheet.open) closeQuickSheet();
      }
      if (result.state === "saved") {
        showToast("Szybki wyjazd zapisany.", "success");
        window.ActiveTrip.syncFromServer();
      } else {
        showToast("Zapisano na urządzeniu. Wyjazd czeka na potwierdzenie serwera.", "info");
      }
    } catch (error) {
      var message = error.message || "Nie udało się zapisać wyjazdu.";
      showToast(message, "error");
      // Save error: no single field is at fault, so only show the message
      // while the same sheet opening is still active.
      if (session === sheetSession && (!sheet || sheet.open)) {
        showQuickTripError(message, null);
      }
    } finally {
      submitting = false;
    }
  }

  function bootstrapQuickTrip() {
    window._ospQuickTripConfirm = handleQuickTripConfirm;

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

    var errorSheet = document.getElementById("quickTripSheet");
    if (errorSheet) {
      var onFieldEdit = function (event) {
        if (errorField && event.target === errorField) clearQuickTripError();
        else if (!errorField && event.target && event.target.id) {
          // A save error has no field; any edit dismisses it.
          var box = document.getElementById("quickTripError");
          if (box && !box.classList.contains("hidden")) clearQuickTripError();
        }
      };
      errorSheet.addEventListener("input", onFieldEdit);
      errorSheet.addEventListener("change", onFieldEdit);
      // Clear a stale error whenever the sheet is opened again and
      // invalidate any in-flight save from a previous opening.
      new MutationObserver(function () {
        sheetSession += 1;
        if (errorSheet.open) clearQuickTripError();
      }).observe(errorSheet, { attributes: true, attributeFilter: ["open"] });
    }

    var confirmBtn = document.getElementById("quickTripConfirmBtn");
    if (confirmBtn) {
      confirmBtn.addEventListener("click", handleQuickTripConfirm);
    }

    document.addEventListener("keydown", function (event) {
      if (event.key !== "Escape") return;
      var sheet = document.getElementById("quickTripSheet");
      if (!sheet || !sheet.open) return;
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
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", bootstrapQuickTrip);
  } else {
    bootstrapQuickTrip();
  }
})();
