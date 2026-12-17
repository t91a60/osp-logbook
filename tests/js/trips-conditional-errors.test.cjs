const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const root = path.resolve(__dirname, "../..");
const appJs = fs.readFileSync(path.join(root, "backend/static/app.js"), "utf8");
const tripsHtml = fs.readFileSync(
  path.join(root, "backend/templates/trips.html"),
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

function makeNode(id, tag = "div") {
  const attrs = new Map();
  const node = {
    id,
    tag,
    value: "",
    required: false,
    hidden: false,
    style: {},
    className: "",
    classList: makeClassList(),
    children: [],
    parentNode: null,
    listeners: {},
    setAttribute(k, v) {
      attrs.set(k, String(v));
    },
    getAttribute(k) {
      return attrs.has(k) ? attrs.get(k) : null;
    },
    hasAttribute(k) {
      return attrs.has(k);
    },
    removeAttribute(k) {
      attrs.delete(k);
    },
    addEventListener(evt, fn) {
      (this.listeners[evt] ||= []).push(fn);
    },
    dispatch(evt) {
      (this.listeners[evt] || []).forEach((fn) => fn({ target: this }));
    },
    appendChild(child) {
      child.parentNode = this;
      this.children.push(child);
      if (this.tag === "select" && child.selected) this.value = child.value;
      return child;
    },
    insertAdjacentElement(pos, el) {
      if (pos === "afterend" && this.parentNode) {
        const idx = this.parentNode.children.indexOf(this);
        el.parentNode = this.parentNode;
        this.parentNode.children.splice(idx + 1, 0, el);
      }
      return el;
    },
    querySelector(sel) {
      if (sel.startsWith("#")) {
        const targetId = sel.slice(1);
        return this.children.find((c) => c.id === targetId) || null;
      }
      return null;
    },
    remove() {
      if (!this.parentNode) return;
      const idx = this.parentNode.children.indexOf(this);
      if (idx !== -1) this.parentNode.children.splice(idx, 1);
      this.parentNode = null;
    },
    closest() {
      return null;
    },
    focus() {},
  };
  return node;
}

test("onPurposeChange clears inline error on purposeCustom when hiding the custom-purpose field", () => {
  const form = makeNode("tripForm", "form");
  const wrap = makeNode("purposeCustomWrap", "div");
  const input = makeNode("purposeCustom", "input");
  wrap.appendChild(input);
  form.appendChild(wrap);
  input.closest = (sel) => (sel === ".form-field" ? wrap : null);

  const byId = { purposeCustomWrap: wrap, purposeCustom: input };
  const document = {
    body: makeNode("body", "body"),
    documentElement: makeNode("html", "html"),
    createElement: (tag) => makeNode("", tag),
    getElementById(id) {
      if (byId[id]) return byId[id];
      return form.children.find((c) => c.id === id) || null;
    },
    querySelector: () => null,
    querySelectorAll: () => [],
    addEventListener() {},
  };

  const ctx = vm.createContext({
    window: { addEventListener() {}, location: { pathname: "/trips" } },
    document,
    CSS: { escape: (s) => s },
    navigator: {},
    localStorage: { getItem: () => null, setItem() {}, removeItem() {} },
    sessionStorage: { getItem: () => null, setItem() {}, removeItem() {} },
    setTimeout,
    clearTimeout,
  });
  vm.runInContext(appJs, ctx);

  ctx.setFieldError(input, "Opisz cel wyjazdu.", false);
  assert.equal(input.getAttribute("aria-invalid"), "true");
  assert.ok(form.children.find((c) => c.id === "purposeCustom-error"));

  ctx.onPurposeChange({ value: "Transport" });
  assert.equal(wrap.classList.contains("hidden"), true);
  assert.equal(input.value, "");
  assert.equal(input.hasAttribute("aria-invalid"), false);
  assert.equal(form.children.find((c) => c.id === "purposeCustom-error"), undefined);
});

test("updateLimits in trips.html clears inline error on minutesInput when hiding runtime minutes", () => {
  const fnMatch = tripsHtml.match(
    /function addEquipmentUsageRow\([\s\S]*?\n  \}/,
  );
  assert.ok(fnMatch, "addEquipmentUsageRow not found in trips.html");

  const list = makeNode("equipmentList", "div");
  const cleared = [];
  const document = {
    createElement: (tag) => makeNode("", tag),
    getElementById: (id) => (id === "equipmentList" ? list : null),
    querySelectorAll: () => [],
  };

  const ctx = vm.createContext({
    document,
    tripEquipmentOptions: [
      { id: 1, name: "Pompa", track_runtime: true, quantity: 2 },
      { id: 2, name: "Wąż", track_runtime: false, quantity: 5 },
    ],
    updateEquipmentHint() {},
    clearFieldError(field) {
      cleared.push(field);
    },
  });
  vm.runInContext(fnMatch[0], ctx);
  ctx.addEquipmentUsageRow(1, 15);

  const row = list.children[0];
  const select = row.children[0];
  const minutesInput = row.children[1];
  assert.equal(minutesInput.hidden, false);
  assert.equal(minutesInput.value, "15");

  // Switch to equipment that does not track runtime
  select.value = "2";
  select.dispatch("change");
  assert.equal(minutesInput.hidden, true);
  assert.equal(minutesInput.value, "");
  assert.equal(cleared.includes(minutesInput), true);
});
