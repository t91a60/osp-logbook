const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");
const { webcrypto } = require("node:crypto");

const source = fs.readFileSync(
  path.resolve(__dirname, "../../backend/static/js/osp-import.js"),
  "utf8",
);

function node(extra = {}) {
  return {
    children: [],
    classList: { remove() {}, add() {} },
    attrs: {},
    setAttribute(k, v) {
      this.attrs[k] = v;
    },
    removeAttribute(k) {
      delete this.attrs[k];
    },
    appendChild(child) {
      this.children.push(child);
    },
    focus() {},
    ...extra,
  };
}

function memoryStorage() {
  const data = new Map();
  return {
    getItem: (k) => (data.has(k) ? data.get(k) : null),
    setItem: (k, v) => data.set(k, String(v)),
    removeItem: (k) => data.delete(k),
  };
}

// A page load. Pass the same storage to simulate closing and reopening the page.
function page(respond, { storage = memoryStorage(), subtle = webcrypto.subtle } = {}) {
  const handlers = {};
  const posts = [];
  const form = node({
    dataset: {
      limitBytes: "1000",
      limitLabel: "1 KB",
      replayDays: "7",
      endpoint: "/api/import/csv",
    },
    addEventListener: (type, fn) => (handlers[type] = fn),
    reset() {
      fileInput.files = [];
    },
  });
  const fileInput = node({ files: [], disabled: false });
  const btn = node({ disabled: false, textContent: "Importuj" });
  const result = node({ textContent: "" });
  const document = {
    getElementById: (id) =>
      ({ importForm: form, csvFile: fileInput, importBtn: btn, importResult: result })[id],
    createElement: () => node(),
    querySelector: () => ({ getAttribute: () => "csrf-1" }),
    addEventListener: (type, fn) => (handlers["doc:" + type] = fn),
  };
  class FormData {
    constructor() {
      this.fields = {};
    }
    append(k, v) {
      this.fields[k] = v;
    }
  }
  let uuid = 0;
  const crypto = { randomUUID: () => "key-" + Math.random().toString(36).slice(2) + ++uuid };
  if (subtle) crypto.subtle = subtle;
  const context = {
    document,
    FormData,
    window: { crypto, localStorage: storage },
    Uint8Array,
    Date,
    JSON,
    Object,
    Array,
    Promise,
    fetch: (url, opts) => {
      posts.push({ url, key: opts.body.fields.import_key, file: opts.body.fields.file });
      return respond(posts.length);
    },
  };
  vm.runInNewContext(source, context);
  handlers["doc:DOMContentLoaded"]();
  const submit = () => handlers.submit({ preventDefault() {} });
  const pick = (name, content = "a,b\n1,2\n", lastModified = 1) => {
    const bytes = Buffer.from(content);
    fileInput.files = [
      {
        name,
        size: bytes.length,
        lastModified,
        arrayBuffer: () =>
          Promise.resolve(bytes.buffer.slice(bytes.byteOffset, bytes.byteOffset + bytes.length)),
      },
    ];
  };
  return { fileInput, btn, result, posts, submit, pick, storage };
}

const json = (status, body) => () =>
  Promise.resolve({ status, json: () => Promise.resolve(body) });
const ok = json(200, { success: true, message: "OK" });
const lost = () => Promise.reject(new Error("network"));
const html413 = () =>
  Promise.resolve({ status: 413, json: () => Promise.reject(new SyntaxError("not json")) });
const text = (p) => p.result.children[0].textContent;

test("file input and button are disabled until the request settles", async () => {
  let release;
  const p = page(
    () => new Promise((resolve) => (release = () => resolve({ status: 200, json: () => Promise.resolve({ success: true }) }))),
  );
  p.pick("a.csv");
  const done = p.submit();
  assert.equal(p.fileInput.disabled, true);
  assert.equal(p.btn.disabled, true);
  while (!release) await new Promise((r) => setTimeout(r, 0));
  release();
  await done;
  assert.equal(p.fileInput.disabled, false);
  assert.equal(p.btn.disabled, false);
});

test("retrying the same content after an unknown outcome reuses its key", async () => {
  const p = page((n) => (n === 1 ? lost() : ok()));
  p.pick("a.csv");
  await p.submit();
  assert.match(text(p), /7 dni/);
  p.pick("a.csv"); // re-selected: a new File object with the same content
  await p.submit();
  assert.equal(p.posts.length, 2);
  assert.equal(p.posts[0].key, p.posts[1].key);
});

test("same name, size and mtime but different content gets a new key", async () => {
  const p = page(() => lost());
  p.pick("a.csv", "1,1\n");
  await p.submit();
  p.pick("a.csv", "2,2\n");
  await p.submit();
  assert.notEqual(p.posts[0].key, p.posts[1].key);
});

test("the pending key survives closing and reopening the page", async () => {
  const storage = memoryStorage();
  const first = page(() => lost(), { storage });
  first.pick("a.csv");
  await first.submit();

  const reopened = page(ok, { storage });
  reopened.pick("a.csv");
  await reopened.submit();
  assert.equal(reopened.posts[0].key, first.posts[0].key);

  // A definite answer removed it: importing the same file again is a new import.
  const later = page(ok, { storage });
  later.pick("a.csv");
  await later.submit();
  assert.notEqual(later.posts[0].key, first.posts[0].key);
});

test("pending keys expire with the replay window", async () => {
  const storage = memoryStorage();
  const first = page(() => lost(), { storage });
  first.pick("a.csv");
  await first.submit();
  const stored = JSON.parse(storage.getItem("osp-import-pending"));
  const sig = Object.keys(stored)[0];
  stored[sig].ts = Date.now() - 8 * 24 * 60 * 60 * 1000;
  storage.setItem("osp-import-pending", JSON.stringify(stored));

  const reopened = page(ok, { storage });
  reopened.pick("a.csv");
  await reopened.submit();
  assert.notEqual(reopened.posts[0].key, first.posts[0].key);
});

test("a rejection with a body (4xx) is definite and discards the key", async () => {
  const p = page(json(400, { success: false, message: "Zły plik" }));
  p.pick("a.csv");
  await p.submit();
  p.pick("a.csv");
  await p.submit();
  assert.notEqual(p.posts[0].key, p.posts[1].key);
  assert.equal(text(p), "Zły plik");
});

test("HTTP 413 is a definite size rejection, JSON or not", async () => {
  for (const respond of [html413, json(413, { success: false, code: "payload_too_large" })]) {
    const p = page(respond);
    p.pick("a.csv");
    await p.submit();
    assert.match(text(p), /za duży dla serwera.*Nic nie zaimportowano/);
    assert.doesNotMatch(text(p), /Nie wiadomo/);
    assert.equal(p.btn.disabled, false);
    p.pick("a.csv");
    await p.submit();
    assert.notEqual(p.posts[0].key, p.posts[1].key);
    assert.equal(p.storage.getItem("osp-import-pending"), null);
  }
});

test("without crypto.subtle the key is only kept in memory by name, size and mtime", async () => {
  const storage = memoryStorage();
  const p = page((n) => (n === 1 ? lost() : ok()), { storage, subtle: null });
  p.pick("a.csv");
  await p.submit();
  p.pick("a.csv");
  await p.submit();
  assert.equal(p.posts[0].key, p.posts[1].key);
  assert.equal(storage.getItem("osp-import-pending"), null);
});

test("oversized and non-csv files are rejected before any request", async () => {
  const p = page(() => ok());
  p.pick("a.csv", "x".repeat(5000));
  await p.submit();
  p.pick("a.txt");
  await p.submit();
  assert.equal(p.posts.length, 0);
});
