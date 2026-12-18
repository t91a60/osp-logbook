const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const root = path.resolve(__dirname, "../..");
const reportHtml = fs.readFileSync(
  path.join(root, "backend/templates/report.html"),
  "utf8",
);
const scriptMatch = reportHtml.match(
  /<script[^>]*>([\s\S]*?copyShareLinkBtn[\s\S]*?)<\/script>/,
);
assert.ok(scriptMatch, "copyShareLinkBtn script not found in report.html");
const copyScript = scriptMatch[1];

function harness(clipboard) {
  let clickHandler = null;
  const timers = [];
  const btn = {
    textContent: "Kopiuj",
    addEventListener(event, fn) {
      if (event === "click") clickHandler = fn;
    },
  };
  let selected = 0;
  const input = {
    value: "https://osp.example/report?v=1",
    select() {
      selected += 1;
    },
    setSelectionRange() {},
  };
  const status = { textContent: "" };
  const elements = {
    copyShareLinkBtn: btn,
    reportShareUrl: input,
    copyStatus: status,
  };

  vm.runInNewContext(copyScript, {
    document: { getElementById: (id) => elements[id] || null },
    navigator: clipboard === undefined ? {} : { clipboard },
    Promise,
    setTimeout(fn) {
      timers.push(fn);
      return timers.length;
    },
    clearTimeout() {},
  });

  return {
    click: () => clickHandler(),
    btn,
    status,
    getSelected: () => selected,
  };
}

test("announces success only after clipboard.writeText resolves", async () => {
  let resolveWrite;
  const h = harness({
    writeText() {
      return new Promise((resolve) => {
        resolveWrite = resolve;
      });
    },
  });

  h.click();
  assert.equal(h.btn.textContent, "Kopiuj");
  assert.equal(h.status.textContent, "");

  resolveWrite();
  await new Promise((resolve) => setImmediate(resolve));

  assert.equal(h.btn.textContent, "Skopiowano");
  assert.equal(h.status.textContent, "Skopiowano");
});

test("announces failure when clipboard.writeText rejects and keeps URL selected", async () => {
  const h = harness({
    writeText: () => Promise.reject(new Error("Permission denied")),
  });

  h.click();
  await new Promise((resolve) => setImmediate(resolve));

  assert.equal(h.btn.textContent, "Skopiuj ręcznie");
  assert.match(h.status.textContent, /Nie udało się skopiować/);
  assert.ok(h.getSelected() >= 2);
});

test("announces failure when navigator.clipboard is unavailable", () => {
  const h = harness(undefined);
  h.click();
  assert.equal(h.btn.textContent, "Skopiuj ręcznie");
  assert.match(h.status.textContent, /Nie udało się skopiować/);
  assert.ok(h.getSelected() >= 2);
});
