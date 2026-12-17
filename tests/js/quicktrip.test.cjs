const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const root = path.resolve(__dirname, "../..");
const quicktripJs = fs.readFileSync(
  path.join(root, "backend/static/js/osp-quicktrip.js"),
  "utf8",
);

function makeClassList(initial = []) {
  const set = new Set(initial);
  return {
    add: (...c) => c.forEach((x) => set.add(x)),
    remove: (...c) => c.forEach((x) => set.delete(x)),
    contains: (c) => set.has(c),
  };
}

function harness() {
  const toasts = [];
  let closed = 0;
  let observerCb = null;

  const sheet = {
    id: "quickTripSheet",
    open: true,
    dataset: { vehicleId: "1", vehicleName: "GBA" },
    addEventListener() {},
  };
  const errorBox = {
    id: "quickTripError",
    textContent: "",
    classList: makeClassList(["hidden"]),
  };
  const purposeInput = {
    id: "quickPurposeInput",
    value: "Pożar",
    getAttribute: () => "",
    setAttribute() {},
    removeAttribute() {},
    focus() {},
  };
  const driverInput = { id: "quickDriver", value: "Jan Kowalski" };
  const odoStartInput = {
    id: "quickOdoStart",
    value: "1200",
    getAttribute: () => "",
    setAttribute() {},
    removeAttribute() {},
    focus() {},
  };
  const elements = {
    quickTripSheet: sheet,
    quickTripError: errorBox,
    quickPurposeInput: purposeInput,
    quickDriver: driverInput,
    quickOdoStart: odoStartInput,
  };

  let pendingResolve = null;
  const window = {
    ospConfig: { currentUser: "Jan Kowalski" },
    OfflineQueue: {
      submit() {
        return new Promise((resolve) => {
          pendingResolve = resolve;
        });
      },
    },
    ActiveTrip: { syncFromServer() {} },
    addEventListener() {},
  };
  const document = {
    readyState: "complete",
    getElementById: (id) => elements[id] || null,
    querySelector: () => null,
    addEventListener() {},
  };

  class MutationObserver {
    constructor(cb) {
      observerCb = cb;
    }
    observe() {}
  }

  vm.runInNewContext(quicktripJs, {
    window,
    document,
    MutationObserver,
    showToast(message, type) {
      toasts.push({ message, type });
    },
    closeQuickSheet() {
      closed += 1;
      sheet.open = false;
      if (observerCb) observerCb();
    },
  });

  function setSheetOpen(isOpen) {
    sheet.open = isOpen;
    if (observerCb) observerCb();
  }

  return {
    confirm: () => window._ospQuickTripConfirm(),
    resolveSubmit: (val) => pendingResolve(val),
    setSheetOpen,
    errorBox,
    toasts,
    getClosed: () => closed,
  };
}

test("late rejection after closing and reopening the sheet does not show inline error in new session", async () => {
  const h = harness();
  const inFlight = h.confirm();

  // User closes trip A and reopens the sheet for trip B before A settles.
  h.setSheetOpen(false);
  h.setSheetOpen(true);

  h.resolveSubmit({ state: "rejected", message: "Błąd wyjazdu A" });
  await inFlight;

  assert.equal(h.toasts.at(-1).message, "Błąd wyjazdu A");
  assert.equal(h.toasts.at(-1).type, "error");
  assert.equal(h.errorBox.textContent, "");
  assert.equal(h.errorBox.classList.contains("hidden"), true);
});

test("rejection during the same open sheet session shows inline error and toast", async () => {
  const h = harness();
  const inFlight = h.confirm();

  h.resolveSubmit({ state: "rejected", message: "Błąd walidacji" });
  await inFlight;

  assert.equal(h.toasts.at(-1).message, "Błąd walidacji");
  assert.equal(h.errorBox.textContent, "Błąd walidacji");
  assert.equal(h.errorBox.classList.contains("hidden"), false);
});
