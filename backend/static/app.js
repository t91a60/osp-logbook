// OSP Logbook - Core JS (iOS-style interactions)

const Haptics = {
  light: () => {
    if (navigator.vibrate) navigator.vibrate(5);
  },
  success: () => {
    if (navigator.vibrate) navigator.vibrate([10, 30, 20]);
  },
  error: () => {
    if (navigator.vibrate) navigator.vibrate([20, 40, 20, 40, 30]);
  },
  longPress: () => {
    if (navigator.vibrate) navigator.vibrate(40);
  },
};
window.Haptics = Haptics;

function _hapticSuccess() {
  Haptics.success();
}
function _hapticError() {
  Haptics.error();
}

function _spinnerArcSVG() {
  return '<svg class="spinner-arc" viewBox="0 0 16 16" aria-hidden="true"><circle cx="8" cy="8" r="6"></circle></svg>';
}

function _checkmarkSVG() {
  return '<svg class="checkmark-svg" viewBox="0 0 20 20" aria-hidden="true"><path d="M4 10.5l4 4L16 6.5"></path></svg>';
}

function _toastIcon(type) {
  var map = {
    success:
      '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M20 6L9 17l-5-5"></path></svg>',
    error:
      '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" aria-hidden="true"><path d="M18 6L6 18"></path><path d="M6 6l12 12"></path></svg>',
    info: '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" aria-hidden="true"><circle cx="12" cy="12" r="9"></circle><path d="M12 10v6"></path><path d="M12 7h.01"></path></svg>',
  };
  return map[type] || map.info;
}

// Toast System
var _toastQueue = [];
var _toastActive = 0;
var _TOAST_MAX_VISIBLE = 3;
var _TOAST_DISMISS_MS = 220;

function showToast(message, type, duration) {
  if (duration === undefined) duration = type === "error" ? 3800 : 2600;
  _toastQueue.push({
    message: message,
    type: type || "info",
    duration: duration,
  });
  _drainToastQueue();
}

function _drainToastQueue() {
  var container = document.getElementById("toastContainer");
  if (!container) return;
  while (_toastActive < _TOAST_MAX_VISIBLE && _toastQueue.length > 0) {
    var item = _toastQueue.shift();
    _showToastItem(container, item.message, item.type, item.duration);
  }
}

// Toasts live in the top layer (Popover API) so they stay visible above a
// showModal() dialog. Without popover support the container keeps its
// fixed positioning and z-index.
function _toastPopoverSupported(container) {
  return (
    typeof container.showPopover === "function" &&
    container.hasAttribute("popover")
  );
}

function _raiseToastLayer() {
  var container = document.getElementById("toastContainer");
  if (!container || !_toastPopoverSupported(container)) return;
  try {
    // Re-showing moves the popover to the top of the top layer.
    if (container.matches(":popover-open")) container.hidePopover();
    container.showPopover();
  } catch (_) {
    // Fall back to the plain fixed container instead of hiding the toasts.
    container.removeAttribute("popover");
  }
}

function _hideToastLayer(container) {
  if (!container || !_toastPopoverSupported(container)) return;
  try {
    if (container.matches(":popover-open")) container.hidePopover();
  } catch (_) {}
}

// A dialog opened after a toast would cover it; move the toasts back on top.
document.addEventListener(
  "toggle",
  function (event) {
    var target = event.target;
    if (
      target &&
      target.tagName === "DIALOG" &&
      target.open &&
      document.querySelector("#toastContainer .toast")
    ) {
      _raiseToastLayer();
    }
  },
  true,
);

function _showToastItem(container, message, type, duration) {
  _toastActive += 1;
  var toast = document.createElement("div");
  toast.className = "toast " + type;
  toast.setAttribute("role", "alert");
  var iconSpan = document.createElement("span");
  iconSpan.className = "toast-icon";
  iconSpan.innerHTML = _toastIcon(type || "info");
  var msgSpan = document.createElement("span");
  msgSpan.className = "toast-message";
  msgSpan.textContent = String(message || "");
  var progress = document.createElement("div");
  progress.className = "toast-progress";
  toast.textContent = "";
  toast.appendChild(iconSpan);
  toast.appendChild(msgSpan);
  toast.appendChild(progress);

  container.appendChild(toast);
  if (
    !_toastPopoverSupported(container) ||
    !container.matches(":popover-open")
  ) {
    _raiseToastLayer();
  }

  var progress = toast.querySelector(".toast-progress");
  if (progress && duration) {
    progress.style.setProperty("--toast-duration", duration + "ms");
    requestAnimationFrame(function () {
      progress.classList.add("running");
    });
  }

  var startY = 0;
  var deltaY = 0;
  toast.addEventListener(
    "touchstart",
    function (e) {
      startY = e.touches[0].clientY;
      deltaY = 0;
    },
    { passive: true },
  );

  toast.addEventListener(
    "touchmove",
    function (e) {
      deltaY = e.touches[0].clientY - startY;
      if (deltaY < 0) {
        toast.style.transform = "translateY(" + deltaY + "px)";
        toast.style.opacity = String(Math.max(0.25, 1 + deltaY / 120));
      }
    },
    { passive: true },
  );

  toast.addEventListener(
    "touchend",
    function () {
      if (deltaY < -36) {
        _removeToast(toast);
        return;
      }
      toast.style.transform = "";
      toast.style.opacity = "";
    },
    { passive: true },
  );

  if (duration) {
    setTimeout(function () {
      _removeToast(toast);
    }, duration);
  }
}

function _removeToast(toast) {
  if (toast.__dismissing) return;
  toast.__dismissing = true;
  toast.classList.add("dismiss");
  setTimeout(function () {
    var container = toast.parentElement;
    if (container) container.removeChild(toast);
    _toastActive = Math.max(0, _toastActive - 1);
    _drainToastQueue();
    if (_toastActive === 0 && _toastQueue.length === 0) {
      _hideToastLayer(container || document.getElementById("toastContainer"));
    }
  }, _TOAST_DISMISS_MS);
}

// Inline form errors (audit #5): toasts disappear, so the message stays next
// to the field (or above the submit button for save errors) and the field
// gets aria-invalid + aria-describedby.
var _inlineErrorFields = [];

function _describedByIds(field) {
  return String(field.getAttribute("aria-describedby") || "")
    .split(/\s+/)
    .filter(Boolean);
}

function clearFieldError(field) {
  if (!field || !field.hasAttribute("data-inline-error")) return;
  var hintId = field.getAttribute("data-inline-error");
  field.removeAttribute("data-inline-error");
  field.removeAttribute("aria-invalid");
  var ids = _describedByIds(field).filter(function (id) {
    return id !== hintId;
  });
  if (ids.length) field.setAttribute("aria-describedby", ids.join(" "));
  else field.removeAttribute("aria-describedby");
  var hint = document.getElementById(hintId);
  if (hint) hint.remove();
  _inlineErrorFields = _inlineErrorFields.filter(function (f) {
    return f !== field;
  });
}

function setFieldError(field, message, moveFocus) {
  if (!field) return;
  clearFieldError(field);
  if (!field.id) field.id = "field-" + Math.random().toString(36).slice(2, 9);
  var hintId = field.id + "-error";
  var hint = document.createElement("div");
  hint.id = hintId;
  hint.className = "form-hint error";
  hint.textContent = message;
  var anchor = field.closest(".form-field") || field;
  var existing = anchor.parentNode && anchor.parentNode.querySelector("#" + CSS.escape(hintId));
  if (existing) existing.remove();
  anchor.insertAdjacentElement("afterend", hint);
  field.setAttribute("data-inline-error", hintId);
  field.setAttribute("aria-invalid", "true");
  var ids = _describedByIds(field);
  if (ids.indexOf(hintId) === -1) ids.push(hintId);
  field.setAttribute("aria-describedby", ids.join(" "));
  _inlineErrorFields.push(field);
  if (moveFocus !== false) field.focus();
}

function clearFormErrors(form) {
  if (!form) return;
  _inlineErrorFields.slice().forEach(function (field) {
    if (form.contains(field)) clearFieldError(field);
  });
  var alert = form.querySelector(".form-save-error");
  if (alert) {
    alert.textContent = "";
    alert.classList.add("hidden");
  }
}

function showFormSaveError(form, message) {
  if (!form) return;
  var alert = form.querySelector(".form-save-error");
  if (!alert) {
    alert = document.createElement("div");
    alert.className = "alert alert-warning form-save-error";
    alert.setAttribute("role", "alert");
    var button = form.querySelector('button[type="submit"]');
    if (button) button.insertAdjacentElement("beforebegin", alert);
    else form.appendChild(alert);
  }
  alert.textContent = message;
  alert.classList.remove("hidden");
}

document.addEventListener("input", function (event) {
  clearFieldError(event.target);
});
document.addEventListener("change", function (event) {
  clearFieldError(event.target);
});
// Native constraint validation (required fields etc.): keep the browser
// bubble, but also mark the field and leave a persistent inline message.
document.addEventListener(
  "invalid",
  function (event) {
    var field = event.target;
    if (field && field.form && field.validationMessage) {
      setFieldError(field, field.validationMessage, false);
    }
  },
  true,
);

function _setButtonLoading(btn) {
  if (!btn) return "";
  var orig = btn.innerHTML;
  btn.disabled = true;
  btn.classList.add("loading");
  btn.innerHTML = _spinnerArcSVG() + " Zapisywanie...";
  return orig;
}

function _flashButtonSuccess(btn, done) {
  if (!btn) {
    if (typeof done === "function") done();
    return;
  }
  btn.classList.remove("loading");
  btn.classList.add("btn-success-flash");
  btn.innerHTML = _checkmarkSVG() + " Zapisano";
  _hapticSuccess();
  setTimeout(function () {
    if (typeof done === "function") done();
  }, 1500);
}

function _resetSubmitButton(btn, original) {
  if (!btn) return;
  btn.disabled = false;
  btn.classList.remove("loading", "btn-success-flash");
  btn.innerHTML = original;
}

function pageAccountId() {
  var node = document.querySelector('meta[name="osp-account-id"]');
  return node ? node.content : "";
}

var _submitFormLocks = {};

function submitForm(formId, endpoint, onSuccess) {
  var form = document.getElementById(formId);
  if (!form || _submitFormLocks[formId]) return false;
  clearFormErrors(form);
  var button = form.querySelector('button[type="submit"]');
  var original = _setButtonLoading(button);
  var fields = new FormData(form);
  _submitFormLocks[formId] = true;

  (async function () {
    try {
      if (endpoint === "/api/trips") {
        fields.set("trip_mode", "completed");
        var result = await window.OfflineQueue.submit(endpoint, fields);
        if (result.state === "rejected") throw new Error(result.message);
        if (result.state === "queued") {
          showToast("Zapisano na urządzeniu. Wyjazd oczekuje na potwierdzenie serwera.", "info");
        } else {
          showToast(result.data.message || "Zapisano wyjazd.", "success");
        }
      } else {
        if (!navigator.onLine) throw new Error("Zapis wymaga połączenia. Formularz nie został wyczyszczony.");
        var response;
        try {
          response = await fetch(endpoint, {
            method: "POST", body: fields, redirect: "error",
            headers: { Accept: "application/json", "X-OSP-Actor": pageAccountId() },
            signal: AbortSignal.timeout(15000),
          });
        } catch (_) {
          throw new Error("Nieznany wynik zapisu. Sprawdź listę wpisów przed ponowieniem.");
        }
        var data = await response.json().catch(function () { return null; });
        if (!response.ok || !data || data.success !== true) {
          throw new Error(data && data.message || "Nie potwierdzono zapisu. Sprawdź listę wpisów.");
        }
        showToast(data.message || "Zapisano.", "success");
      }
      clearFormAutosave(formId);
      form.reset();
      if (typeof onSuccess === "function") onSuccess();
    } catch (err) {
      _hapticError();
      showToast(err.message || "Nie udało się zapisać.", "error");
      showFormSaveError(form, err.message || "Nie udało się zapisać.");
    } finally {
      _resetSubmitButton(button, original);
      _submitFormLocks[formId] = false;
    }
  })();
  return false;
}

async function submitTripCompletion(formId) {
  if (_submitFormLocks[formId]) return false;
  var active = window.ActiveTrip.load();
  var selectedVehicle = new URLSearchParams(window.location.search).get("vehicle_id");
  var form = document.getElementById(formId);
  if (!form || !active || !active.tripId || (selectedVehicle && selectedVehicle !== active.vehicleId)) {
    showToast("Brak potwierdzonego aktywnego wyjazdu dla tego pojazdu.", "error");
    showFormSaveError(form, "Brak potwierdzonego aktywnego wyjazdu dla tego pojazdu.");
    return false;
  }
  clearFormErrors(form);
  var fields = new FormData(form);
  if (!/^[1-9]\d*$/.test(fields.get("odo_end") || "") || !fields.get("time_end")) {
    showToast("Podaj licznik końcowy i godzinę powrotu.", "error");
    var odoEnd = document.getElementById("odo_end");
    var timeEnd = document.getElementById("trip_time_end");
    var badOdo = !/^[1-9]\d*$/.test(fields.get("odo_end") || "");
    var badTime = !fields.get("time_end");
    if (badTime && timeEnd) setFieldError(timeEnd, "Podaj godzinę powrotu.", !badOdo);
    if (badOdo && odoEnd) setFieldError(odoEnd, "Podaj licznik końcowy (km).", true);
    return false;
  }
  var payload = Array.from(fields).filter(function (item) {
    return ["odo_end", "time_end", "notes"].includes(item[0]) || item[0].startsWith("eq_");
  });
  var button = form.querySelector('button[type="submit"]');
  var original = _setButtonLoading(button);
  _submitFormLocks[formId] = true;
  try {
    var result = await window.OfflineQueue.submit("/api/trips/" + active.tripId + "/finish", payload);
    if (result.state === "rejected") throw new Error(result.message);
    if (result.state === "queued") {
      showToast("Zapisano powrót na urządzeniu. Oczekuje na potwierdzenie serwera.", "info");
    } else {
      showToast("Wyjazd zakończony.", "success");
      window.ActiveTrip.clear();
    }
    clearFormAutosave(formId);
    if (result.state === "saved") {
      window.location.assign("/wyjazdy?vehicle_id=" + encodeURIComponent(active.vehicleId));
    }
    return true;
  } catch (err) {
    showToast(err.message || "Nie udało się zapisać powrotu.", "error");
    showFormSaveError(form, err.message || "Nie udało się zapisać powrotu.");
    return false;
  } finally {
    _resetSubmitButton(button, original);
    _submitFormLocks[formId] = false;
  }
}

function draftKey(formId) {
  var actor = pageAccountId();
  return actor ? "osp-form-v2:" + actor + ":" + formId : "";
}

// Auto-save
function setupAutoSave(formId) {
  var form = document.getElementById(formId);
  if (!form) return;
  var key = draftKey(formId);
  if (!key) return;

  try {
    var saved = JSON.parse(localStorage.getItem(key));
    if (saved) {
      Object.entries(saved).forEach(function (entry) {
        var name = entry[0];
        var value = entry[1];
        var field = form.elements[name];
        if (!field) return;
        if (
          field.type === "date" ||
          field.type === "hidden" ||
          String(name).startsWith("_")
        )
          return;
        field.value = value;
      });
    }
  } catch (e) {}

  form.addEventListener("change", function () {
    var obj = {};
    for (var row of new FormData(form)) {
      var k = row[0];
      var v = row[1];
      var f = form.elements[k];
      if (!f) continue;
      if (f.type === "date" || f.type === "hidden" || String(k).startsWith("_"))
        continue;
      obj[k] = v;
    }
    try {
      localStorage.setItem(key, JSON.stringify(obj));
    } catch (e) {}
  });
}

function clearFormAutosave(formId) {
  try {
    var key = draftKey(formId);
    if (key) localStorage.removeItem(key);
  } catch (e) {}
}

// Odometer calc
function calculateKm() {
  var start = parseInt(
    (document.getElementById("odo_start") || {}).value || 0,
    10,
  );
  var end = parseInt((document.getElementById("odo_end") || {}).value || 0, 10);
  var hint = document.getElementById("kmHint");
  if (hint && start > 0 && end > 0) {
    if (end < start) {
      hint.textContent = "Uwaga: km końcowy mniejszy niż startowy";
      hint.className = "form-hint error";
    } else if (end === start) {
      hint.textContent = "0 km";
      hint.className = "form-hint";
    } else {
      hint.textContent = end - start + " km";
      hint.className = "form-hint success";
    }
  } else if (hint) {
    hint.textContent = "";
    hint.className = "form-hint";
  }
}

function _skeletonLine() {
  return '<span class="skeleton skeleton-line"></span>';
}

// Last-km hint
function loadLastKm(vehicleId, hintId) {
  var hint = document.getElementById(hintId);
  if (!hint || !vehicleId) {
    if (hint) hint.textContent = "";
    return;
  }

  hint.innerHTML = _skeletonLine();

  fetch("/api/vehicle/" + vehicleId + "/last_km")
    .then(function (r) {
      return r.json();
    })
    .then(function (d) {
      if (d.km !== null && d.km !== undefined) {
        var kmFmt = Number(d.km).toLocaleString("pl-PL");
        var daysTxt =
          d.days_ago === 0
            ? "dzisiaj"
            : d.days_ago === 1
              ? "wczoraj"
              : d.days_ago + " dni temu";
        hint.textContent = "Ostatni odczyt: " + kmFmt + " km - " + daysTxt;
        hint.className = "form-hint info";
      } else {
        hint.textContent = "Brak danych o przebiegu";
        hint.className = "form-hint";
      }
    })
    .catch(function () {
      hint.textContent = "";
      hint.className = "form-hint";
    });
}

// Driver datalist
function loadDrivers(datalistId) {
  var dl = document.getElementById(datalistId);
  if (!dl) return;

  dl.innerHTML = '<option class="skeleton" value="Ladowanie..."></option>';

  fetch("/api/drivers")
    .then(function (r) {
      return r.json();
    })
    .then(function (names) {
      dl.innerHTML = "";
      names.forEach(function (name) {
        var opt = document.createElement("option");
        opt.value = name;
        dl.appendChild(opt);
      });
    })
    .catch(function () {
      dl.innerHTML = "";
    });
}

// Purpose combo
function onPurposeChange(sel) {
  var wrap = document.getElementById("purposeCustomWrap");
  var input = document.getElementById("purposeCustom");
  if (!wrap) return;

  if (sel.value === "__inne__") {
    wrap.classList.remove("hidden");
    if (input) input.required = true;
  } else {
    wrap.classList.add("hidden");
    if (input) {
      clearFieldError(input);
      input.required = false;
      input.value = "";
    }
  }
}

// Vehicle memory
function rememberVehicle(vehicleId, section) {
  try {
    sessionStorage.setItem("vehicle_" + section, vehicleId);
  } catch (e) {}
}

function restoreVehicle(selectId, section) {
  var select = document.getElementById(selectId);
  if (!select) return;
  var saved = sessionStorage.getItem("vehicle_" + section);
  if (saved) select.value = saved;
}

// Keyboard shortcuts
function setupFormKeyboardShortcuts(formId) {
  var form = document.getElementById(formId);
  if (!form) return;

  form.addEventListener("keydown", function (e) {
    if ((e.ctrlKey || e.metaKey) && e.key === "Enter") {
      e.preventDefault();
      var submitBtn = form.querySelector('button[type="submit"]');
      if (submitBtn) submitBtn.click();
    }
  });
}

// Flash -> Toast
document.addEventListener("DOMContentLoaded", function () {
  var el = document.getElementById("flashMessages");
  if (!el || !el.textContent.trim() || el.textContent.trim() === "[]") return;

  try {
    JSON.parse(el.textContent).forEach(function (pair) {
      var type =
        pair[0] === "error"
          ? "error"
          : pair[0] === "success"
            ? "success"
            : "info";
      showToast(pair[1], type);
    });
  } catch (e) {}
});

function _setupNavBarState() {
  var navBar = document.querySelector(".nav-bar");
  if (!navBar) return;

  window.addEventListener(
    "scroll",
    function () {
      navBar.classList.toggle("scrolled", window.scrollY > 6);
    },
    { passive: true },
  );
}

function _setupSheetDrag() {
  var sheet = document.getElementById("quickTripSheet");
  if (!sheet) return;

  var startY = 0;
  var deltaY = 0;
  var dragging = false;
  var threshold = 104;
  var DRAG_SCALE = 0.5;

  function endDrag() {
    if (!dragging) return;
    dragging = false;
    sheet.classList.remove("dragging");
    if (deltaY > threshold && typeof closeQuickSheet === "function") {
      closeQuickSheet();
    } else {
      sheet.style.transform = "";
    }
    startY = 0;
    deltaY = 0;
  }

  sheet.addEventListener(
    "touchstart",
    function (e) {
      if (sheet.scrollTop > 0) return;
      startY = e.touches[0].clientY;
      deltaY = 0;
      dragging = true;
      sheet.classList.add("dragging");
    },
    { passive: true },
  );

  sheet.addEventListener(
    "touchmove",
    function (e) {
      if (!dragging) return;
      deltaY = Math.max(0, e.touches[0].clientY - startY);
      sheet.style.transform = "translateY(" + deltaY * DRAG_SCALE + "px)";
    },
    { passive: true },
  );

  sheet.addEventListener("touchend", endDrag, { passive: true });
  sheet.addEventListener("touchcancel", endDrag, { passive: true });
}

function _setupNavHaptics() {
  var links = document.querySelectorAll(".nav-link");
  links.forEach(function (link) {
    link.addEventListener(
      "click",
      function () {
        _hapticSuccess();
      },
      { passive: true },
    );
  });
}

function _setupCountUp() {
  var candidates = document.querySelectorAll(".stat-value");
  if (!candidates.length) return;

  var animate = function (el) {
    var target = parseInt(
      String(el.textContent || "")
        .replace(/\s+/g, "")
        .replace(/[^0-9-]/g, ""),
      10,
    );
    if (!Number.isFinite(target) || target < 0) return;

    var start = performance.now();
    var duration = 600;

    var tick = function (now) {
      var p = Math.min(1, (now - start) / duration);
      var eased = 1 - Math.pow(1 - p, 3);
      var value = Math.round(target * eased);
      el.textContent = value.toLocaleString("pl-PL");
      if (p < 1) requestAnimationFrame(tick);
    };

    requestAnimationFrame(tick);
  };

  var observer = new IntersectionObserver(
    function (entries, obs) {
      entries.forEach(function (entry) {
        if (entry.isIntersecting) {
          animate(entry.target);
          obs.unobserve(entry.target);
        }
      });
    },
    { threshold: 0.35 },
  );

  candidates.forEach(function (el) {
    observer.observe(el);
  });
}

function _setupPullToRefresh() {
  var refreshTarget =
    document.querySelector("main.container") ||
    document.querySelector(".page") ||
    document.body;

  var indicator = document.createElement("div");
  indicator.className = "pull-indicator";
  indicator.innerHTML = _spinnerArcSVG();
  document.body.appendChild(indicator);

  var startY = 0;
  var pull = 0;
  var armed = false;

  document.body.addEventListener(
    "touchstart",
    function (e) {
      if (window.scrollY <= 0) {
        startY = e.touches[0].clientY;
        pull = 0;
        armed = false;
        refreshTarget.classList.add("pull-dragging");
      }
    },
    { passive: true },
  );

  document.body.addEventListener(
    "touchmove",
    function (e) {
      if (window.scrollY > 0 || !startY) return;
      pull = (e.touches[0].clientY - startY) * 0.45; // Spring resistance
      if (pull > 0) {
        refreshTarget.style.transform = "translateY(" + pull + "px)";
      }
      if (pull > 8) indicator.classList.add("visible");
      if (pull > 65) armed = true;
    },
    { passive: false },
  );

  document.body.addEventListener(
    "touchend",
    function () {
      if (!startY) return;
      refreshTarget.classList.remove("pull-dragging");
      refreshTarget.classList.add("pull-snap-back");
      refreshTarget.style.transform = "";

      if (armed) {
        indicator.classList.add("visible");
        Haptics.success();
        setTimeout(function () {
          window.location.reload();
        }, 500);
      } else {
        indicator.classList.remove("visible");
      }
      startY = 0;
      pull = 0;
      armed = false;
    },
    { passive: true },
  );
}

function _setupSwipeToDelete() {
  var activeEntry = null;
  var startX = 0;
  var deltaX = 0;

  document.addEventListener(
    "touchstart",
    function (e) {
      var entry = e.target.closest(".entry");
      if (!entry) return;
      var deleteBtn = entry.querySelector(".btn-danger");
      if (!deleteBtn) return;
      activeEntry = entry;
      startX = e.touches[0].clientX;
      deltaX = 0;
      entry.classList.add("swiping");
    },
    { passive: true },
  );

  document.addEventListener(
    "touchmove",
    function (e) {
      if (!activeEntry) return;
      deltaX = e.touches[0].clientX - startX;
      if (deltaX < 0) {
        var x = Math.max(-88, deltaX);
        activeEntry.style.transform = "translateX(" + x + "px)";
      }
    },
    { passive: true },
  );

  document.addEventListener(
    "touchend",
    function () {
      if (!activeEntry) return;
      activeEntry.classList.remove("swiping");
      if (deltaX < -80) {
        activeEntry.classList.add("swiped");
        _hapticError();
      } else {
        activeEntry.classList.remove("swiped");
      }
      activeEntry.style.transform = "";
      activeEntry = null;
      startX = 0;
      deltaX = 0;
    },
    { passive: true },
  );
}

function _formatLocalTime(now) {
  return (
    String(now.getHours()).padStart(2, "0") +
    ":" +
    String(now.getMinutes()).padStart(2, "0")
  );
}

function _formatLocalDate(now) {
  return (
    now.getFullYear() +
    "-" +
    String(now.getMonth() + 1).padStart(2, "0") +
    "-" +
    String(now.getDate()).padStart(2, "0")
  );
}

function _formatElapsedHMS(totalSeconds) {
  var elapsed = Math.max(0, Math.floor(totalSeconds || 0));
  var h = Math.floor(elapsed / 3600);
  var m = Math.floor((elapsed % 3600) / 60);
  var s = elapsed % 60;
  return (
    String(h).padStart(2, "0") +
    ":" +
    String(m).padStart(2, "0") +
    ":" +
    String(s).padStart(2, "0")
  );
}

var CUSTOM_PURPOSE_VALUE = "__inne__";

// Active Trip Module
var ActiveTrip = (window.ActiveTrip = {
  _timerInterval: null,
  storageKey: function () {
    var actor = pageAccountId();
    return actor ? "osp-active-trip-v2:" + actor : "";
  },

  save: function (data) {
    try {
      if (this.storageKey()) localStorage.setItem(this.storageKey(), JSON.stringify(data));
    } catch (e) {}
  },

  load: function () {
    try {
      if (!this.storageKey()) return null;
      var raw = localStorage.getItem(this.storageKey());
      if (!raw) return null;
      var parsed = JSON.parse(raw);
      if (parsed && typeof parsed === "object") return parsed;
      // Corrupted data — clean up
      localStorage.removeItem(this.storageKey());
      return null;
    } catch (e) {
      // Corrupted data — clean up
      try {
        if (this.storageKey()) localStorage.removeItem(this.storageKey());
      } catch (_e) {}
      return null;
    }
  },

  clear: function () {
    try {
      if (this.storageKey()) localStorage.removeItem(this.storageKey());
    } catch (e) {}
    clearInterval(this._timerInterval);
    this._timerInterval = null;
    this.renderCard();
    resetQuickTripPrefillState();
  },

  renderCard: function () {
    var data = this.load();
    var card = document.getElementById("activeTripCard");
    if (!card) return;
    if (!data) {
      card.classList.add("hidden");
      clearInterval(this._timerInterval);
      this._timerInterval = null;
      return;
    }

    var vehicleEl = document.getElementById("activeTripVehicle");
    var driverEl = document.getElementById("activeTripDriver");
    var purposeEl = document.getElementById("activeTripPurpose");
    if (vehicleEl) vehicleEl.textContent = data.vehicleName || "—";
    if (driverEl) driverEl.textContent = data.driver || "—";
    if (purposeEl) purposeEl.textContent = data.purpose || "—";
    card.classList.remove("hidden");
    var link = "/wyjazdy?complete=1&vehicle_id=" + encodeURIComponent(data.vehicleId);
    var complete = document.getElementById("activeTripCompleteLink");
    var finish = document.getElementById("activeTripFinishLink");
    if (complete) complete.href = link;
    if (finish) finish.href = link + "#trip_time_end";
    this._startTimer(data.timeStartMs);
  },

  _startTimer: function (startMs) {
    var el = document.getElementById("activeTripTimer");
    if (!el || !startMs) return;
    clearInterval(this._timerInterval);

    var tick = function () {
      var elapsed = Math.max(0, Math.floor((Date.now() - startMs) / 1000));
      el.textContent = _formatElapsedHMS(elapsed);
    };
    tick();
    this._timerInterval = setInterval(tick, 1000);
  },

  isCompleteMode: function () {
    var params = new URLSearchParams(window.location.search);
    return params.has("complete");
  },

  syncFromServer: function (callback) {
    var self = this;
    if (!pageAccountId()) return;
    var vehicle = this.isCompleteMode() && new URLSearchParams(window.location.search).get("vehicle_id");
    var url = "/api/trips/active" + (vehicle ? "?vehicle_id=" + encodeURIComponent(vehicle) : "");
    fetch(url, { headers: { Accept: "application/json", "X-OSP-Actor": pageAccountId() } })
      .then(function (res) {
        return res.ok ? res.json() : null;
      })
      .then(function (data) {
        if (data && data.active) {
          var active = data.active;
          var started = new Date(
            String(active.date || "") +
              "T" +
              String(active.time_start || "00:00") +
              ":00",
          );
          var ms = started.getTime();
          if (isNaN(ms)) ms = Date.now();
          self.save({
            vehicleId: String(active.vehicle_id || ""),
            vehicleName: active.vehicle_name || "—",
            driver: active.driver || "—",
            odoStart: active.odo_start,
            purpose: active.purpose || "—",
            dateStr: active.date || "",
            timeStartStr: active.time_start || "",
            timeStartMs: ms,
            tripId: active.id,
          });
        } else if (data) {
          self.clear();
        }
        self.renderCard();
        if (typeof callback === "function") callback();
        if (self.isCompleteMode()) prefillFromActiveTrip();
      })
      .catch(function () {
        self.renderCard();
        if (typeof callback === "function") callback();
      });
  },

  bootstrap: function () {
    this.syncFromServer();
    this._bindQuickTripChips();
  },

  _bindQuickTripChips: function () {
    var chipContainer =
      document.querySelector(".purpose-grid") ||
      document.getElementById("quickTripSheet");
    if (!chipContainer) return;
    chipContainer.addEventListener("click", function (e) {
      var chip = e.target.closest(".purpose-chip");
      if (!chip) return;
      chipContainer.querySelectorAll(".purpose-chip").forEach(function (item) {
        item.classList.remove("selected");
      });
      chip.classList.add("selected");
      var wrap = document.getElementById("quickPurposeCustomWrap");
      var input = document.getElementById("quickPurposeCustom");
      if (chip.dataset.value === CUSTOM_PURPOSE_VALUE) {
        if (wrap) wrap.classList.remove("hidden");
        if (input) input.focus();
      } else {
        if (wrap) wrap.classList.add("hidden");
        if (input) input.value = "";
      }
    });
  },
});

function resetQuickTripPrefillState() {
  var banner = document.getElementById("activeTripRestoreBanner");
  if (banner) banner.classList.add("hidden");

  [
    "quickTagVehicle",
    "quickTagDate",
    "quickTagTimeStart",
    "quickTagDriver",
    "quickTagOdoStart",
    "quickTagPurpose",
  ].forEach(function (id) {
    var tag = document.getElementById(id);
    if (tag) tag.classList.add("hidden");
  });

  [
    "vehicle_id",
    "trip_date",
    "trip_time_start",
    "driver",
    "odo_start",
    "purposeSelect",
  ].forEach(function (id) {
    var el = document.getElementById(id);
    if (!el) return;
    el.readOnly = false;
    el.classList.remove("quick-trip-readonly");
    if (el.dataset && el.dataset.lockValue) delete el.dataset.lockValue;
  });
}

function startQuickTrip(btn) {
  var vehicleId = btn && btn.dataset ? btn.dataset.vehicleId : "";
  var vehicleName = btn && btn.dataset ? btn.dataset.vehicleName : "";
  var sheet = document.getElementById("quickTripSheet");
  if (!sheet) return;

  var vehicleSelect = document.getElementById("quickVehicleSelect");
  if (vehicleSelect) {
    if (vehicleId) {
      vehicleSelect.value = vehicleId;
    }
    var selected = vehicleSelect.options[vehicleSelect.selectedIndex];
    vehicleId = selected ? selected.value : vehicleId || "";
    vehicleName = selected
      ? selected.dataset.name || selected.textContent || ""
      : vehicleName || "";
  }

  sheet.dataset.vehicleId = vehicleId || "";
  sheet.dataset.vehicleName = vehicleName || "";
  var vehicleLabel = document.getElementById("quickVehicleLabel");
  if (vehicleLabel) vehicleLabel.textContent = vehicleName || "—";

  var purposeInput = document.getElementById("quickPurposeInput");
  var quickDriverInput = document.getElementById("quickDriver");
  var quickDriverSelect = document.getElementById("quickDriverSelect");
  if (quickDriverInput && !quickDriverInput.value.trim()) {
    var metaUser = document.querySelector('meta[name="current-user"]');
    var userName = metaUser ? metaUser.getAttribute("content") : "";
    quickDriverInput.value = userName || "";
  }
  if (quickDriverSelect && quickDriverInput && quickDriverInput.value.trim()) {
    var inputValue = String(quickDriverInput.value || "").trim();
    var inputValueLower = inputValue.toLowerCase();
    var matchingOption = null;
    for (var i = 0; i < quickDriverSelect.options.length; i++) {
      var option = quickDriverSelect.options[i];
      if (
        String(option.value || "")
          .trim()
          .toLowerCase() === inputValueLower
      ) {
        matchingOption = option;
        break;
      }
    }
    quickDriverSelect.value = matchingOption
      ? String(matchingOption.value || "").trim()
      : "__manual__";
    quickDriverSelect.dispatchEvent(new Event("change"));
  }
  if (purposeInput) purposeInput.value = "";

  if (sheet.open && quickSheetClosing) {
    // Reopened while the close animation was still running: keep it open.
    clearTimeout(quickSheetCloseTimer);
    quickSheetClosing = false;
  }
  if (!sheet.open) {
    // Remember the opener so focus can return to it after the dialog closes.
    var active = document.activeElement;
    quickSheetOpener =
      active && active !== document.body && typeof active.focus === "function"
        ? active
        : btn && typeof btn.focus === "function"
          ? btn
          : null;
    quickSheetClosing = false;
    clearTimeout(quickSheetCloseTimer);
    sheet.classList.remove("open");
    sheet.showModal();
    var firstField = document.getElementById("quickVehicleSelect");
    if (firstField) firstField.focus();
  }
  requestAnimationFrame(function () {
    sheet.classList.add("open");
  });
  if (window.Haptics && typeof window.Haptics.longPress === "function") {
    window.Haptics.longPress();
  }
}

var quickSheetOpener = null;
var quickSheetClosing = false;
var quickSheetCloseTimer = null;

function closeQuickSheet() {
  var sheet = document.getElementById("quickTripSheet");
  if (!sheet || !sheet.open || quickSheetClosing) return;
  quickSheetClosing = true;
  sheet.classList.remove("open");
  // Let the slide-down transition finish before the dialog leaves the top layer.
  quickSheetCloseTimer = setTimeout(function () {
    quickSheetClosing = false;
    if (sheet.open) sheet.close();
    var opener = quickSheetOpener;
    quickSheetOpener = null;
    if (opener && opener.isConnected) opener.focus();
  }, 420);
}

function _setupSheetDialog() {
  var sheet = document.getElementById("quickTripSheet");
  if (!sheet || sheet.tagName !== "DIALOG") return;
  // Esc fires "cancel", which would close the dialog instantly; route it
  // through the animated close instead.
  sheet.addEventListener("cancel", function (e) {
    e.preventDefault();
    closeQuickSheet();
  });
  // A click on ::backdrop targets the dialog itself, outside its box.
  sheet.addEventListener("click", function (e) {
    if (e.target !== sheet) return;
    var rect = sheet.getBoundingClientRect();
    var inside =
      e.clientX >= rect.left &&
      e.clientX <= rect.right &&
      e.clientY >= rect.top &&
      e.clientY <= rect.bottom;
    if (!inside) closeQuickSheet();
  });
}
window.startQuickTrip = startQuickTrip;
window.closeQuickSheet = closeQuickSheet;

// confirmQuickTrip is provided by osp-quicktrip.js (loaded via extra_js block).
// A stub is defined here so the onclick attribute never throws a ReferenceError
// on pages where the dedicated script has not yet executed.
function confirmQuickTrip() {
  if (typeof window._ospQuickTripConfirm === "function") {
    window._ospQuickTripConfirm();
  }
}

function prefillFromActiveTrip() {
  var data = ActiveTrip.load();
  if (!data) return;
  if (!ActiveTrip.isCompleteMode()) return;
  var selectedVehicle = new URLSearchParams(window.location.search).get("vehicle_id");
  if (selectedVehicle && selectedVehicle !== data.vehicleId) return;

  var banner = document.getElementById("activeTripRestoreBanner");
  if (banner) {
    var startedEl = document.getElementById("activeTripStartedAt");
    var elapsedEl = document.getElementById("activeTripElapsed");
    var started = data.timeStartStr || "—";
    var elapsedSec = Math.max(
      0,
      Math.floor((Date.now() - (data.timeStartMs || Date.now())) / 1000),
    );
    if (startedEl) startedEl.textContent = started;
    if (elapsedEl) elapsedEl.textContent = _formatElapsedHMS(elapsedSec);
    banner.classList.remove("hidden");
  }

  var fields = {
    vehicle_id: data.vehicleId,
    trip_date: data.dateStr,
    trip_time_start: data.timeStartStr,
    driver: data.driver,
    odo_start: data.odoStart,
  };

  Object.keys(fields).forEach(function (id) {
    var val = fields[id];
    var el = document.getElementById(id);
    if (!el || !val) return;
    el.value = val;
    if (el.tagName !== "SELECT") {
      el.readOnly = true;
    } else {
      el.dataset.lockValue = String(val);
      if (!el.dataset.lockBound) {
        el.addEventListener("change", function () {
          this.value = this.dataset.lockValue || this.value;
        });
        el.dataset.lockBound = "1";
      }
    }
    el.classList.add("quick-trip-readonly");
  });

  var timeEndEl = document.getElementById("trip_time_end");
  if (timeEndEl && !timeEndEl.value)
    timeEndEl.value = _formatLocalTime(new Date());

  var purposeSelect = document.getElementById("purposeSelect");
  if (purposeSelect && data.purpose) {
    var found = false;
    for (var i = 0; i < purposeSelect.options.length; i++) {
      if (purposeSelect.options[i].value === data.purpose) {
        purposeSelect.value = data.purpose;
        found = true;
        break;
      }
    }
    if (!found) {
      purposeSelect.value = CUSTOM_PURPOSE_VALUE;
      onPurposeChange(purposeSelect);
      var purposeCustom = document.getElementById("purposeCustom");
      if (purposeCustom) purposeCustom.value = data.purpose;
    }
    purposeSelect.dataset.lockValue = purposeSelect.value;
    if (!purposeSelect.dataset.lockBound) {
      purposeSelect.addEventListener("change", function () {
        this.value = this.dataset.lockValue || this.value;
        onPurposeChange(this);
      });
      purposeSelect.dataset.lockBound = "1";
    }
    purposeSelect.classList.add("quick-trip-readonly");
  }

  [
    "quickTagVehicle",
    "quickTagDate",
    "quickTagTimeStart",
    "quickTagDriver",
    "quickTagOdoStart",
    "quickTagPurpose",
  ].forEach(function (id) {
    var tag = document.getElementById(id);
    if (tag) tag.classList.remove("hidden");
  });

  var endField = document.getElementById("odo_end");
  var endWrap = endField ? endField.closest(".form-field") : null;
  var grid = endWrap ? endWrap.parentElement : null;
  if (grid && endWrap && grid.firstElementChild !== endWrap)
    grid.insertBefore(endWrap, grid.firstElementChild);
  if (endField) endField.classList.add("xl");

  loadLastKm(data.vehicleId, "lastKmHint");
  if (typeof loadEquipment === "function") loadEquipment(data.vehicleId);
}

// Page init
document.addEventListener("DOMContentLoaded", function () {
  var vp = document.querySelector('meta[name="viewport"]');
  if (vp && vp.content.indexOf("viewport-fit") === -1)
    vp.content += ", viewport-fit=cover";

  var wantsRefresh = document.body.getAttribute("data-autorefresh") === "true";
  var lastHidden = null;

  document.addEventListener("visibilitychange", function () {
    if (document.visibilityState === "hidden") {
      lastHidden = Date.now();
    } else if (
      document.visibilityState === "visible" &&
      wantsRefresh &&
      lastHidden
    ) {
      if (Date.now() - lastHidden > 10000) window.location.reload();
    }
  });

  _setupNavBarState();
  _setupNavHaptics();
  _setupCountUp();
  _setupPullToRefresh();
  _setupSwipeToDelete();
  ActiveTrip.bootstrap();
  _setupSheetDrag();
  _setupSheetDialog();
  document.addEventListener("keydown", function (e) {
    if (e.key === "Escape" && typeof closeQuickSheet === "function")
      closeQuickSheet();
  });
  var QUICK_TRIP_SHORTCUT_DELAY_MS = 300;
  if (
    new URLSearchParams(location.search).has("quick") &&
    typeof startQuickTrip === "function"
  ) {
    var fab = document.getElementById("quickTripFab");
    if (fab)
      setTimeout(function () {
        startQuickTrip(fab);
      }, QUICK_TRIP_SHORTCUT_DELAY_MS);
  }
  prefillFromActiveTrip();

  if ("serviceWorker" in navigator) {
    navigator.serviceWorker.addEventListener("message", function (event) {
      if (event.data && event.data.type === "SYNC_SUCCESS") {
        showToast(event.data.message, "success", 5000);
        Haptics.success();
        // Optional: reload to show new entries
        setTimeout(() => window.location.reload(), 2000);
      } else if (event.data && event.data.type === "SYNC_SESSION_EXPIRED") {
        showToast(
          event.data.message || "Sesja wygasła. Zaloguj się ponownie.",
          "error",
          7000,
        );
        Haptics.error();
      }
    });
  }
});
