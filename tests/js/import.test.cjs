const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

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

function page(respond) {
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
  const context = {
    document,
    FormData,
    window: { crypto: { randomUUID: () => "key-" + ++uuid } },
    fetch: (url, opts) => {
      posts.push({ url, key: opts.body.fields.import_key, file: opts.body.fields.file });
      return respond(posts.length);
    },
  };
  vm.runInNewContext(source, context);
  handlers["doc:DOMContentLoaded"]();
  const submit = () => handlers.submit({ preventDefault() {} });
  const pick = (name, size = 10, lastModified = 1) => {
    fileInput.files = [{ name, size, lastModified }];
  };
  return { fileInput, btn, result, posts, submit, pick };
}

const ok = () => Promise.resolve({ status: 200, json: () => Promise.resolve({ success: true, message: "OK" }) });
const lost = () => Promise.reject(new Error("network"));
const tick = () => new Promise((resolve) => setTimeout(resolve, 0));

test("file input and button are disabled until the request settles", async () => {
  let release;
  const p = page(
    () => new Promise((resolve) => (release = () => resolve({ status: 200, json: () => Promise.resolve({ success: true }) }))),
  );
  p.pick("a.csv");
  p.submit();
  assert.equal(p.fileInput.disabled, true);
  assert.equal(p.btn.disabled, true);
  release();
  await tick();
  assert.equal(p.fileInput.disabled, false);
  assert.equal(p.btn.disabled, false);
});

test("retrying the same file after an unknown outcome reuses its key", async () => {
  const p = page((n) => (n === 1 ? lost() : ok()));
  p.pick("a.csv");
  p.submit();
  await tick();
  assert.match(p.result.children[0].textContent, /7 dni/);
  p.pick("a.csv"); // re-selected: a new File object with the same name/size/mtime
  p.submit();
  await tick();
  assert.equal(p.posts.length, 2);
  assert.equal(p.posts[0].key, p.posts[1].key);
});

test("a different file gets a new key, and success discards the key", async () => {
  const p = page(() => ok());
  p.pick("a.csv");
  p.submit();
  await tick();
  p.pick("b.csv");
  p.submit();
  await tick();
  p.pick("b.csv");
  p.submit();
  await tick();
  assert.notEqual(p.posts[0].key, p.posts[1].key);
  assert.notEqual(p.posts[1].key, p.posts[2].key); // success cleared the pair
});

test("oversized and non-csv files are rejected before any request", async () => {
  const p = page(() => ok());
  p.pick("a.csv", 5000);
  p.submit();
  p.pick("a.txt");
  p.submit();
  assert.equal(p.posts.length, 0);
});
