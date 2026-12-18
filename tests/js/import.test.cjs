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

const PREFIX = "osp-import-pending:";

function memoryStorage() {
  const data = new Map();
  return {
    data,
    get length() {
      return data.size;
    },
    key: (i) => [...data.keys()][i] ?? null,
    getItem: (k) => (data.has(k) ? data.get(k) : null),
    setItem: (k, v) => data.set(k, String(v)),
    removeItem: (k) => data.delete(k),
  };
}

const entryNames = (storage) => [...storage.data.keys()].filter((k) => k.startsWith(PREFIX));
const isSettled = (storage, name) => JSON.parse(storage.getItem(name)).settled === true;
// Unresolved operations versus records of confirmed ones.
const pendingNames = (storage) => entryNames(storage).filter((n) => !isSettled(storage, n));
const settledNames = (storage) => entryNames(storage).filter((n) => isSettled(storage, n));

// Storage that runs "another tab's" writes right after the next read, which is the
// window between a read-modify-write's read and its write.
function racingStorage() {
  const inner = memoryStorage();
  let hook = null;
  return {
    inner,
    onNextRead(fn) {
      hook = fn;
    },
    get length() {
      return inner.length;
    },
    key: (i) => inner.key(i),
    getItem(k) {
      const value = inner.getItem(k);
      if (hook) {
        const run = hook;
        hook = null;
        run();
      }
      return value;
    },
    setItem: (k, v) => inner.setItem(k, v),
    removeItem: (k) => inner.removeItem(k),
  };
}

// A minimal Web Locks mock shared by all "tabs": exclusive, FIFO per name.
function lockManager() {
  const queues = new Map();
  const held = new Set();
  return {
    held,
    request(name, cb) {
      const prev = queues.get(name) || Promise.resolve();
      const run = prev.then(async () => {
        held.add(name);
        try {
          return await cb({ name });
        } finally {
          held.delete(name);
        }
      });
      queues.set(name, run.catch(() => {}));
      return run;
    },
    // The test plays another tab that is inside its own critical section.
    acquire(name) {
      let release;
      const gate = new Promise((resolve) => (release = resolve));
      const prev = queues.get(name) || Promise.resolve();
      const got = prev.then(() => {
        held.add(name);
      });
      queues.set(
        name,
        got.then(() => gate).then(() => held.delete(name)),
      );
      return got.then(() => release);
    },
  };
}

// Storage that records any access to a pending entry made without its lock.
function guardedStorage(inner, locks) {
  const violations = [];
  let accesses = 0;
  const check = (k) => {
    if (k.startsWith(PREFIX)) {
      accesses++;
      if (!locks.held.has(k)) violations.push(k);
    }
  };
  return {
    violations,
    get accesses() {
      return accesses;
    },
    get length() {
      return inner.length;
    },
    key: (i) => inner.key(i),
    getItem: (k) => (check(k), inner.getItem(k)),
    setItem: (k, v) => (check(k), inner.setItem(k, v)),
    removeItem: (k) => (check(k), inner.removeItem(k)),
  };
}

const sha256Hex = async (content) =>
  [...new Uint8Array(await webcrypto.subtle.digest("SHA-256", Buffer.from(content)))]
    .map((b) => b.toString(16).padStart(2, "0"))
    .join("");
const lockName = async (content, account = "1") =>
  PREFIX + account + ":sha256:" + (await sha256Hex(content));
const settle = () => new Promise((resolve) => setTimeout(resolve, 5));

const copyInto = (from, to) => from.data.forEach((v, k) => to.setItem(k, v));

function throwingStorage() {
  const boom = () => {
    throw new Error("storage blocked");
  };
  return { getItem: boom, setItem: boom, removeItem: boom };
}

// A page load. Pass the same storage to simulate closing and reopening the page.
function page(
  respond,
  {
    storage = memoryStorage(),
    subtle = webcrypto.subtle,
    account = "1",
    locks = null,
    confirm = false, // answer to the "already imported, import again?" prompt
  } = {},
) {
  const confirms = [];
  const handlers = {};
  const posts = [];
  const form = node({
    dataset: {
      limitBytes: "1000",
      limitLabel: "1 KB",
      replayDays: "7",
      endpoint: "/api/import/csv",
      accountId: account,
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
    window: {
      crypto,
      localStorage: storage,
      confirm: (message) => {
        confirms.push(message);
        return typeof confirm === "function" ? confirm(message) : confirm;
      },
    },
    navigator: locks ? { locks } : undefined,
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
  return { fileInput, btn, result, posts, submit, pick, storage, confirms };
}

const json = (status, body) => () =>
  Promise.resolve({ status, json: () => Promise.resolve(body) });
const ok = json(200, { success: true, message: "OK", outcome: "imported" });
const lost = () => Promise.reject(new Error("network"));
const html413 = () =>
  Promise.resolve({ status: 413, json: () => Promise.reject(new SyntaxError("not json")) });
const text = (p) => p.result.children[p.result.children.length - 1].textContent;
const sequence = (...responses) => (n) => responses[Math.min(n, responses.length) - 1]();

test("file input and button are disabled until the request settles", async () => {
  let release;
  const p = page(
    () => new Promise((resolve) => (release = () => resolve({ status: 200, json: () => Promise.resolve({ success: true, outcome: "imported" }) }))),
  );
  p.pick("a.csv");
  const done = p.submit();
  assert.equal(p.fileInput.disabled, true);
  assert.equal(p.btn.disabled, true);
  await bounded(() => release, "the upload request");
  release();
  await done;
  assert.equal(p.fileInput.disabled, false);
  assert.equal(p.btn.disabled, false);
});

test("retrying the same content after an unknown outcome reuses its key", async () => {
  const p = page(sequence(lost, ok));
  p.pick("a.csv");
  await p.submit();
  assert.match(text(p), /7 dni/);
  p.pick("a.csv");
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

  // The established outcome left a settled record: importing the same file again
  // is a new import, but only after the user confirms it.
  const later = page(ok, { storage, confirm: true });
  later.pick("a.csv");
  await later.submit();
  assert.equal(later.confirms.length, 1);
  assert.notEqual(later.posts[0].key, first.posts[0].key);
});

test("pending keys expire with the replay window", async () => {
  const storage = memoryStorage();
  const first = page(() => lost(), { storage });
  first.pick("a.csv");
  await first.submit();
  const [name] = pendingNames(storage);
  const stored = JSON.parse(storage.getItem(name));
  stored.ts = Date.now() - 8 * 24 * 60 * 60 * 1000;
  storage.setItem(name, JSON.stringify(stored));

  const other = page(() => lost(), { storage });
  other.pick("b.csv", "b,b\n");
  await other.submit();
  const [otherName] = pendingNames(storage).filter((n) => n !== name);
  const otherStored = JSON.parse(storage.getItem(otherName));
  otherStored.ts = Date.now() - 8 * 24 * 60 * 60 * 1000;
  storage.setItem(otherName, JSON.stringify(otherStored));

  // Loading a page does not clean up; an expired entry is only replaced when the
  // same file is imported again.
  const reopened = page(() => lost(), { storage });
  assert.equal(pendingNames(storage).length, 2);
  reopened.pick("a.csv");
  await reopened.submit();
  assert.notEqual(reopened.posts[0].key, first.posts[0].key);
  assert.equal(JSON.parse(storage.getItem(name)).key, reopened.posts[0].key);
  assert.equal(JSON.parse(storage.getItem(otherName)).key, other.posts[0].key); // untouched
});

test("a tab retrying its own remembered key does not republish it to storage", async () => {
  const storage = memoryStorage();
  const tabA = page(sequence(lost, lost), { storage });
  tabA.pick("a.csv");
  await tabA.submit(); // K1 stored, unresolved

  const tabB = page(ok, { storage });
  tabB.pick("a.csv");
  await tabB.submit(); // tab B adopts K1 and confirms it; the slot is empty
  assert.equal(pendingNames(storage).length, 0);
  assert.equal(settledNames(storage).length, 1);

  tabA.pick("a.csv");
  await tabA.submit(); // A retries K1 (replay), response interrupted
  assert.equal(tabA.posts[1].key, tabA.posts[0].key);
  assert.equal(pendingNames(storage).length, 0); // K1 was not written back
  assert.equal(tabA.confirms.length, 0); // a retry of its own key is not a new import

  const reopened = page(() => lost(), { storage, confirm: true });
  reopened.pick("a.csv");
  await reopened.submit(); // an intended new import, confirmed by the user
  assert.equal(reopened.confirms.length, 1);
  assert.notEqual(reopened.posts[0].key, tabA.posts[0].key);
});

test("an established success settles the key, so importing the file again asks first", async () => {
  const p = page(ok, { confirm: true });
  p.pick("a.csv");
  await p.submit();
  p.pick("a.csv");
  await p.submit();
  assert.equal(p.confirms.length, 1);
  assert.match(p.confirms[0], /został już zaimportowany/);
  assert.notEqual(p.posts[0].key, p.posts[1].key);
  assert.equal(text(p), "OK");
});

test("declining the prompt aborts: no request, and the settled record stays", async () => {
  const storage = memoryStorage();
  const first = page(ok, { storage });
  first.pick("a.csv");
  await first.submit();

  const again = page(ok, { storage, confirm: false });
  again.pick("a.csv");
  await again.submit();
  assert.equal(again.confirms.length, 1);
  assert.equal(again.posts.length, 0);
  assert.match(text(again), /anulowany/);
  assert.equal(again.btn.disabled, false);
  assert.equal(settledNames(storage).length, 1);
});

test("the prompt shows when and how much was imported", async () => {
  const storage = memoryStorage();
  const first = page(json(200, { success: true, message: "OK", outcome: "imported", imported: 5, errors: 2 }), { storage });
  first.pick("a.csv");
  await first.submit();
  const again = page(ok, { storage, confirm: false });
  again.pick("a.csv");
  await again.submit();
  assert.match(again.confirms[0], /5 wpisów, 2 błędów/);
});

test("a settled record expires with the replay window", async () => {
  const storage = memoryStorage();
  const first = page(ok, { storage });
  first.pick("a.csv");
  await first.submit();
  const [name] = settledNames(storage);
  const rec = JSON.parse(storage.getItem(name));
  rec.ts = Date.now() - 8 * 24 * 60 * 60 * 1000;
  storage.setItem(name, JSON.stringify(rec));

  const later = page(ok, { storage });
  later.pick("a.csv");
  await later.submit();
  assert.equal(later.confirms.length, 0);
  assert.equal(later.posts.length, 1);
});

test("tab B with an unknown result, reopened after tab A confirmed, is warned instead of silently re-importing", async () => {
  const storage = memoryStorage();
  const tabB = page(() => lost(), { storage });
  tabB.pick("a.csv");
  await tabB.submit(); // K1 unknown in tab B
  assert.match(text(tabB), /tego samego klucza importu/);

  const tabA = page(ok, { storage });
  tabA.pick("a.csv");
  await tabA.submit(); // tab A adopts K1 and confirms it

  const reopenedB = page(ok, { storage, confirm: false });
  reopenedB.pick("a.csv");
  await reopenedB.submit();
  assert.equal(reopenedB.confirms.length, 1);
  assert.equal(reopenedB.posts.length, 0);
});

test("the unknown-result guidance depends on whether the key was really stored", async () => {
  const blocked = {
    getItem: () => null,
    setItem() {
      throw new Error("quota");
    },
    removeItem() {},
    length: 0,
    key: () => null,
  };
  const p = page(() => lost(), { storage: blocked });
  p.pick("a.csv");
  await p.submit(); // hashing and (no) locks work, the write fails
  assert.match(text(p), /Nie udało się zapisać klucza importu/);
  assert.doesNotMatch(text(p), /także po zamknięciu i ponownym otwarciu/);

  const stored = page(() => lost(), { locks: lockManager() });
  stored.pick("a.csv");
  await stored.submit();
  assert.match(text(stored), /także po zamknięciu i ponownym otwarciu/);

  // A page that adopted a stored entry also counts as durable.
  const storage = memoryStorage();
  const first = page(() => lost(), { storage });
  first.pick("a.csv");
  await first.submit();
  const reopened = page(() => lost(), { storage, locks: lockManager() });
  reopened.pick("a.csv");
  await reopened.submit();
  assert.match(text(reopened), /także po zamknięciu i ponownym otwarciu/);

  // An unreadable storage (every access throws) is not durable either.
  const unreadable = page(() => lost(), { storage: throwingStorage() });
  unreadable.pick("a.csv");
  await unreadable.submit();
  assert.match(text(unreadable), /Nie udało się zapisać klucza importu/);
});

test("a JSON rejection from the route keeps an earlier unresolved key", async () => {
  const refusals = [
    json(400, { success: false, message: "Plik musi mieć rozszerzenie .csv." }),
    json(403, { success: false, message: "CSRF", code: "csrf_invalid" }),
    json(400, { success: false, message: "CSRF", code: "csrf_invalid" }),
    json(429, { success: false, message: "Za dużo" }),
    json(401, { success: false, message: "Zaloguj się" }),
  ];
  for (const refusal of refusals) {
    const p = page(sequence(lost, refusal, lost));
    p.pick("a.csv");
    await p.submit();
    p.pick("a.csv");
    await p.submit();
    p.pick("a.csv");
    await p.submit();
    assert.equal(p.posts[1].key, p.posts[0].key);
    assert.equal(p.posts[2].key, p.posts[0].key);
  }
});

test("unknown outcome, then 401, keeps the key across reopening and re-login", async () => {
  const storage = memoryStorage();
  const first = page(sequence(lost, json(401, { success: false, message: "Zaloguj się" })), {
    storage,
  });
  first.pick("a.csv");
  await first.submit();
  first.pick("a.csv");
  await first.submit();

  const relogged = page(ok, { storage });
  relogged.pick("a.csv");
  await relogged.submit();
  assert.equal(relogged.posts[0].key, first.posts[0].key);
});

test("HTTP 413 is a definite size rejection of this attempt but keeps the key", async () => {
  for (const respond of [html413, json(413, { success: false, code: "payload_too_large" })]) {
    const storage = memoryStorage();
    const p = page(sequence(lost, respond, lost), { storage });
    p.pick("a.csv");
    await p.submit();
    p.pick("a.csv");
    await p.submit();
    assert.match(text(p), /za duży.*W tej próbie nic nie zaimportowano/);
    assert.doesNotMatch(text(p), /limit 1 KB/); // the page's own label is not quoted
    assert.doesNotMatch(text(p), /Nie wiadomo/);
    assert.equal(p.btn.disabled, false);
    p.pick("a.csv");
    await p.submit();
    p.pick("a.csv");
    assert.equal(p.posts[1].key, p.posts[0].key);
    assert.equal(p.posts[2].key, p.posts[0].key);
    assert.equal(pendingNames(storage).length, 1);
  }
});

test("a 200 without the outcome marker does not clear the key", async () => {
  const p = page(sequence(lost, json(200, { success: true, message: "OK" }), lost));
  p.pick("a.csv");
  await p.submit();
  p.pick("a.csv");
  await p.submit();
  p.pick("a.csv");
  await p.submit();
  assert.equal(p.posts[2].key, p.posts[0].key);
});

test("accounts sharing a browser do not reuse or clear each other's key", async () => {
  const storage = memoryStorage();
  const a = page(() => lost(), { storage, account: "1" });
  a.pick("a.csv");
  await a.submit();

  const b = page(ok, { storage, account: "2" });
  b.pick("a.csv");
  await b.submit();
  assert.notEqual(b.posts[0].key, a.posts[0].key);

  const aBack = page(ok, { storage, account: "1" });
  aBack.pick("a.csv");
  await aBack.submit();
  assert.equal(aBack.posts[0].key, a.posts[0].key);
});

const delayed = () => {
  const control = {};
  control.respond = () =>
    new Promise((resolve) => {
      control.release = (body) => resolve({ status: 200, json: () => Promise.resolve(body) });
    });
  return control;
};
const confirmed = { success: true, message: "OK", outcome: "imported" };
// Bounded wait: fails with an assertion naming what never happened.
const bounded = async (cond, what) => {
  for (let i = 0; i < 2000; i++) {
    if (cond()) return;
    await new Promise((r) => setTimeout(r, 1));
  }
  assert.fail("timed out waiting for " + what + " to start");
};
const until = (cond) => bounded(cond, "the delayed request");

test("a delayed success for an old key does not delete a newer key from another tab", async () => {
  const storage = memoryStorage();
  const tabA = page(sequence(lost, ok, lost), { storage, confirm: true });
  const slow = delayed();
  const tabB = page(slow.respond, { storage });

  tabA.pick("a.csv");
  await tabA.submit(); // K1, outcome unknown
  tabB.pick("a.csv");
  const bDone = tabB.submit(); // same pending K1, response still in flight
  await until(() => slow.release);
  assert.equal(tabB.posts[0].key, tabA.posts[0].key);

  tabA.pick("a.csv");
  await tabA.submit(); // K1 confirmed in tab A
  tabA.pick("a.csv");
  await tabA.submit(); // intentional re-import: fresh K2, response lost
  const k2 = tabA.posts[2].key;
  assert.notEqual(k2, tabA.posts[0].key);

  slow.release(confirmed); // tab B's delayed success for K1
  await bDone;

  const reopened = page(ok, { storage });
  reopened.pick("a.csv");
  await reopened.submit();
  assert.equal(reopened.posts[0].key, k2);
});

test("a tab retries its own unresolved key and never adopts a successor's key", async () => {
  const storage = memoryStorage();
  const tabA = page(sequence(lost, json(200, { success: true, message: "stary wynik", outcome: "replayed" })), { storage });
  tabA.pick("a.csv");
  await tabA.submit(); // tab A: K1 unresolved

  const tabB = page(sequence(ok, lost), { storage, confirm: true });
  tabB.pick("a.csv");
  await tabB.submit(); // tab B adopts K1 and confirms it
  tabB.pick("a.csv");
  await tabB.submit(); // intentional re-import: K2 stored, response lost
  const k1 = tabA.posts[0].key;
  const k2 = tabB.posts[1].key;
  assert.equal(tabB.posts[0].key, k1);
  assert.notEqual(k2, k1);

  tabA.pick("a.csv");
  await tabA.submit(); // A retries ITS operation
  assert.equal(tabA.posts[1].key, k1);
  assert.equal(text(tabA), "stary wynik");

  // A's answer for K1 neither replaced nor removed K2: a reopened page adopts it.
  const reopened = page(ok, { storage });
  reopened.pick("a.csv");
  await reopened.submit();
  assert.equal(reopened.posts[0].key, k2);
});

test("a reopened page adopts the stored pending key", async () => {
  const storage = memoryStorage();
  const first = page(() => lost(), { storage });
  first.pick("a.csv");
  await first.submit();
  const reopened = page(() => lost(), { storage });
  reopened.pick("a.csv");
  await reopened.submit();
  assert.equal(reopened.posts[0].key, first.posts[0].key);
});

test("tabs importing different files do not overwrite each other's entries", async () => {
  // Tab B's unresolved file b.csv is written between tab A's read and write.
  const tabBStorage = memoryStorage();
  const tabB = page(() => lost(), { storage: tabBStorage });
  tabB.pick("b.csv", "b,b\n");
  await tabB.submit();

  const shared = racingStorage();
  const tabA = page(() => lost(), { storage: shared });
  shared.onNextRead(() => copyInto(tabBStorage, shared));
  tabA.pick("a.csv", "a,a\n");
  await tabA.submit();

  const reopened = page(() => lost(), { storage: shared });
  reopened.pick("b.csv", "b,b\n");
  await reopened.submit();
  reopened.pick("a.csv", "a,a\n");
  await reopened.submit();
  assert.equal(reopened.posts[0].key, tabB.posts[0].key);
  assert.equal(reopened.posts[1].key, tabA.posts[0].key);
});

test("cleanup in one tab does not remove another tab's entry for a different file", async () => {
  const tabBStorage = memoryStorage();
  const tabB = page(() => lost(), { storage: tabBStorage });
  tabB.pick("b.csv", "b,b\n");
  await tabB.submit();

  const shared = racingStorage();
  const successAfterRetrySelected = () => {
    // The retry key is already chosen: the next storage read is forget's.
    shared.onNextRead(() => copyInto(tabBStorage, shared)); // B stores b.csv mid-cleanup
    return ok();
  };
  const tabA = page(sequence(lost, successAfterRetrySelected), { storage: shared });
  tabA.pick("a.csv", "a,a\n");
  await tabA.submit(); // a.csv unresolved
  tabA.pick("a.csv", "a,a\n");
  await tabA.submit(); // a.csv confirmed, its entry is removed

  const reopened = page(() => lost(), { storage: shared, confirm: true });
  reopened.pick("b.csv", "b,b\n");
  await reopened.submit();
  assert.equal(reopened.posts[0].key, tabB.posts[0].key);
  reopened.pick("a.csv", "a,a\n");
  await reopened.submit();
  assert.equal(reopened.confirms.length, 1); // only a.csv was already imported
  assert.notEqual(reopened.posts[1].key, tabA.posts[0].key);
});

test("a throwing localStorage keeps the key in memory for an in-page retry", async () => {
  const p = page(sequence(lost, ok), { storage: throwingStorage() });
  p.pick("a.csv");
  await p.submit();
  p.pick("a.csv");
  await p.submit();
  assert.equal(p.posts.length, 2);
  assert.equal(p.posts[0].key, p.posts[1].key);
});

test("without crypto.subtle the same selection keeps its key, in memory only", async () => {
  const storage = memoryStorage();
  const p = page(sequence(lost, ok), { storage, subtle: null });
  p.pick("a.csv");
  await p.submit();
  await p.submit(); // retry of the same selected file
  assert.equal(p.posts[0].key, p.posts[1].key);
  assert.equal(pendingNames(storage).length, 0);
});

test("metadata fallback: a newly selected file with equal metadata gets a new key", async () => {
  const p = page(() => lost(), { subtle: null });
  p.pick("a.csv", "1,1\n", 5);
  await p.submit();
  p.pick("a.csv", "2,2\n", 5); // different file, same name, size and mtime
  await p.submit();
  assert.notEqual(p.posts[0].key, p.posts[1].key);
});

test("when hashing fails the fallback does not reuse a key across selections", async () => {
  const failing = { digest: () => Promise.reject(new Error("no hash")) };
  const p = page(() => lost(), { subtle: failing });
  p.pick("a.csv", "1,1\n", 5);
  await p.submit();
  await p.submit(); // same selection: same key
  p.pick("a.csv", "2,2\n", 5);
  await p.submit();
  assert.equal(p.posts[0].key, p.posts[1].key);
  assert.notEqual(p.posts[1].key, p.posts[2].key);
});

test("oversized and non-csv files are rejected before any request", async () => {
  const p = page(() => ok());
  p.pick("a.csv", "x".repeat(5000));
  await p.submit();
  p.pick("a.txt");
  await p.submit();
  assert.equal(p.posts.length, 0);
});

test("publish and cleanup touch the shared entry only while holding its lock", async () => {
  const locks = lockManager();
  const storage = guardedStorage(memoryStorage(), locks);
  const p = page(sequence(lost, ok), { storage, locks });
  p.pick("a.csv");
  await p.submit(); // publishes K1
  p.pick("a.csv");
  await p.submit(); // retries K1, confirmed: cleanup
  assert.equal(p.posts[0].key, p.posts[1].key);
  assert.ok(storage.accesses > 0);
  assert.deepEqual(storage.violations, []);
});

test("two tabs starting with an empty slot end with one published key", async () => {
  const locks = lockManager();
  const storage = memoryStorage();
  const tabA = page(() => lost(), { storage, locks });
  const tabB = page(() => lost(), { storage, locks });
  tabA.pick("a.csv");
  tabB.pick("a.csv");
  await Promise.all([tabA.submit(), tabB.submit()]);
  assert.equal(tabA.posts[0].key, tabB.posts[0].key);
  const names = pendingNames(storage);
  assert.equal(names.length, 1);
  assert.equal(JSON.parse(storage.getItem(names[0])).key, tabA.posts[0].key);
});

test("a tab waiting for the lock adopts the key another tab published meanwhile", async () => {
  const locks = lockManager();
  const storage = memoryStorage();
  const content = "a,b\n1,2\n";
  const name = await lockName(content);
  const release = await locks.acquire(name); // another tab is inside its critical section

  const tabA = page(() => lost(), { storage, locks });
  tabA.pick("a.csv", content);
  const done = tabA.submit();
  await settle();
  assert.equal(tabA.posts.length, 0); // A has not decided on a key yet

  storage.setItem(name, JSON.stringify({ key: "key-from-tab-b", ts: Date.now() }));
  release();
  await done;
  assert.equal(tabA.posts[0].key, "key-from-tab-b");
  assert.equal(JSON.parse(storage.getItem(name)).key, "key-from-tab-b");
});

test("a delayed acknowledgement cannot delete the key a successor published", async () => {
  const locks = lockManager();
  const storage = memoryStorage();
  const content = "a,b\n1,2\n";
  const name = await lockName(content);
  const slow = delayed();
  const tabA = page(sequence(lost, slow.respond), { storage, locks });
  tabA.pick("a.csv", content);
  await tabA.submit(); // K1 stored, unresolved
  tabA.pick("a.csv", content);
  const done = tabA.submit(); // retry of K1, answer still in flight
  await until(() => slow.release);

  const release = await locks.acquire(name); // another tab clears K1 and publishes K2
  slow.release(confirmed); // A's answer for K1 arrives; its cleanup must wait for the lock
  await settle();
  storage.setItem(name, JSON.stringify({ key: "successor-key-k2", ts: Date.now() }));
  release();
  await done;

  assert.equal(JSON.parse(storage.getItem(name)).key, "successor-key-k2");
});

test("without navigator.locks the page still works (best effort)", async () => {
  const p = page(sequence(lost, ok), { locks: null });
  p.pick("a.csv");
  await p.submit();
  p.pick("a.csv");
  await p.submit();
  assert.equal(p.posts[0].key, p.posts[1].key);
});

test("an indeterminate write (500 with outcome unknown) keeps the key and says to check", async () => {
  const unknown = json(500, {
    success: false,
    outcome: "unknown",
    code: "import_outcome_unknown",
    message: "Nie wiadomo, czy import został zapisany.",
  });
  const storage = memoryStorage();
  const p = page(sequence(unknown, ok), { storage });
  p.pick("a.csv");
  await p.submit();
  assert.match(text(p), /Nie wiadomo, czy import się udał/);
  assert.match(text(p), /Sprawdź listę tankowań/);
  assert.equal(pendingNames(storage).length, 1);
  p.pick("a.csv");
  await p.submit();
  assert.equal(p.posts[1].key, p.posts[0].key);
});

test("metadata-fallback message requires keeping the selection and the page open", async () => {
  const p = page(() => lost(), { subtle: null });
  p.pick("a.csv");
  await p.submit();
  assert.match(text(p), /obecnego wyboru pliku i otwartej tej strony/);
  assert.match(text(p), /zanim wybierzesz plik ponownie lub odświeżysz stronę/);
  assert.doesNotMatch(text(p), /także po zamknięciu i ponownym otwarciu/);

  const hashed = page(() => lost(), { locks: lockManager() });
  hashed.pick("a.csv");
  await hashed.submit();
  assert.match(text(hashed), /także po zamknięciu i ponownym otwarciu/);
});

test("a confirmation only authorizes the settled record that was shown", async () => {
  const storage = memoryStorage();
  const first = page(ok, { storage });
  first.pick("a.csv");
  await first.submit(); // settled record R1
  const [name] = settledNames(storage);
  const r1 = JSON.parse(storage.getItem(name));

  // While the prompt is open, another tab imports the file again and settles R2.
  let changed = false;
  const again = page(ok, {
    storage,
    confirm: () => {
      if (!changed) {
        changed = true;
        storage.setItem(
          name,
          JSON.stringify({ ...r1, key: "repeat-key-r2", ts: r1.ts + 1000, at: Date.now() }),
        );
      }
      return true;
    },
  });
  again.pick("a.csv");
  await again.submit();
  assert.equal(again.confirms.length, 1);
  assert.equal(again.posts.length, 0); // nothing sent on the stale confirmation
  assert.match(text(again), /zmienił się w innej karcie/);
  assert.equal(JSON.parse(storage.getItem(name)).key, "repeat-key-r2");

  // Trying again shows the current record and, confirmed unchanged, proceeds.
  const retry = page(ok, { storage, confirm: true });
  retry.pick("a.csv");
  await retry.submit();
  assert.equal(retry.confirms.length, 1);
  assert.equal(retry.posts.length, 1);
  assert.notEqual(retry.posts[0].key, "repeat-key-r2");
});

const zero = json(200, {
  success: true,
  message: "Zaimportowano 0 wpisów, 3 błędów.",
  outcome: "imported",
  imported: 0,
  errors: 3,
});

test("a zero-row import keeps the pending key unsettled, and a retry reuses it", async () => {
  const storage = memoryStorage();
  const p = page(sequence(lost, zero, ok), { storage });
  p.pick("a.csv");
  await p.submit(); // unknown, key pending
  p.pick("a.csv");
  await p.submit(); // zero rows
  assert.equal(pendingNames(storage).length, 1); // kept: another request may have committed
  assert.equal(settledNames(storage).length, 0);

  // A reopened page adopts the same key: if another request committed it, the
  // server replays that receipt; if not, the batch is processed again.
  const reopened = page(ok, { storage });
  reopened.pick("a.csv");
  await reopened.submit();
  assert.equal(reopened.confirms.length, 0); // not framed as a duplicate
  assert.equal(reopened.posts[0].key, p.posts[0].key);
  assert.equal(settledNames(storage).length, 1); // this time rows were written
});

test("a zero-row confirmed repeat keeps its pending key, and a later attempt reuses it", async () => {
  const storage = memoryStorage();
  const first = page(ok, { storage });
  first.pick("a.csv");
  await first.submit(); // settled record R1
  const [name] = settledNames(storage);
  const r1 = JSON.parse(storage.getItem(name));

  const repeat = page(zero, { storage, confirm: true });
  repeat.pick("a.csv");
  await repeat.submit(); // confirmed repeat, writes nothing
  const repeatKey = repeat.posts[0].key;
  assert.equal(repeat.confirms.length, 1);
  assert.notEqual(repeatKey, r1.key);
  assert.equal(pendingNames(storage).length, 1); // the repeat key stays pending
  assert.equal(settledNames(storage).length, 0);
  assert.equal(JSON.parse(storage.getItem(pendingNames(storage)[0])).key, repeatKey);

  // A reopened page adopts the pending repeat key without a new prompt: the
  // server replays the receipt if another request committed it, else reprocesses.
  const reopened = page(lost, { storage, confirm: false });
  reopened.pick("a.csv");
  await reopened.submit();
  assert.equal(reopened.confirms.length, 0);
  assert.equal(reopened.posts[0].key, repeatKey);

  const done = page(json(200, { success: true, message: "OK", outcome: "imported", imported: 2 }), {
    storage,
  });
  done.pick("a.csv");
  await done.submit();
  assert.equal(done.posts[0].key, repeatKey);
  assert.equal(settledNames(storage).length, 1);
  assert.equal(JSON.parse(storage.getItem(settledNames(storage)[0])).key, repeatKey);
});

test("a confirmed repeat that writes rows settles its own key", async () => {
  const storage = memoryStorage();
  const first = page(ok, { storage });
  first.pick("a.csv");
  await first.submit();
  const repeat = page(json(200, { success: true, message: "OK", outcome: "imported", imported: 2 }), {
    storage,
    confirm: true,
  });
  repeat.pick("a.csv");
  await repeat.submit();
  const [name] = settledNames(storage);
  const rec = JSON.parse(storage.getItem(name));
  assert.equal(rec.key, repeat.posts[0].key);
});

test("an unreadable storage after a reimport confirmation stops the import", async () => {
  const inner = memoryStorage();
  let blocked = false;
  const storage = {
    get length() {
      return inner.length;
    },
    key: (i) => inner.key(i),
    getItem: (k) => {
      if (blocked) throw new Error("blocked");
      return inner.getItem(k);
    },
    setItem: (k, v) => inner.setItem(k, v),
    removeItem: (k) => inner.removeItem(k),
  };
  const first = page(ok, { storage });
  first.pick("a.csv");
  await first.submit();

  const again = page(ok, {
    storage,
    confirm: () => {
      blocked = true; // storage becomes unreadable while the prompt is open
      return true;
    },
  });
  again.pick("a.csv");
  await again.submit();
  assert.equal(again.confirms.length, 1);
  assert.equal(again.posts.length, 0);
  assert.match(text(again), /zmienił się w innej karcie|Nie wysłano|Nic nie wysłano/);
});

test("a settled result that could not be saved is remembered in memory and asks before a repeat", async () => {
  const inner = memoryStorage();
  let failWrites = false;
  const storage = {
    get length() {
      return inner.length;
    },
    key: (i) => inner.key(i),
    getItem: (k) => inner.getItem(k),
    setItem: (k, v) => {
      if (failWrites && JSON.parse(v).settled) throw new Error("quota");
      inner.setItem(k, v);
    },
    removeItem: (k) => inner.removeItem(k),
  };
  const p = page(sequence(lost, ok, ok), { storage, confirm: false });
  p.pick("a.csv");
  await p.submit(); // unknown: pending key stored
  failWrites = true;
  p.pick("a.csv");
  await p.submit(); // success, but the settled record cannot be written
  assert.equal(p.posts[1].key, p.posts[0].key);
  assert.equal(pendingNames(inner).length, 1); // the pending key is still there

  p.pick("a.csv");
  await p.submit(); // same page, same file: must ask, and declining sends nothing
  assert.equal(p.confirms.length, 1);
  assert.equal(p.posts.length, 2);
});

test("confirming a repeat whose settled result is only in memory proceeds with a new key", async () => {
  const inner = memoryStorage();
  let failWrites = false;
  const storage = {
    get length() {
      return inner.length;
    },
    key: (i) => inner.key(i),
    getItem: (k) => inner.getItem(k),
    setItem: (k, v) => {
      if (failWrites && JSON.parse(v).settled) throw new Error("quota");
      inner.setItem(k, v);
    },
    removeItem: (k) => inner.removeItem(k),
  };
  const p = page(ok, { storage, confirm: true });
  failWrites = true;
  p.pick("a.csv");
  await p.submit();
  p.pick("a.csv");
  await p.submit();
  assert.equal(p.confirms.length, 1);
  assert.equal(p.posts.length, 2);
  assert.notEqual(p.posts[1].key, p.posts[0].key);
});

test("outcome no_rows shows the counts, keeps the pending key, and a retry reuses it", async () => {
  const storage = memoryStorage();
  const noRows = json(200, {
    success: true,
    message: "Zaimportowano 0 wpisów, 1 błędów.",
    outcome: "no_rows",
    imported: 0,
    errors: 1,
  });
  const p = page(sequence(lost, noRows, ok), { storage });
  p.pick("a.csv");
  await p.submit();
  p.pick("a.csv");
  await p.submit();
  assert.equal(text(p), "Zaimportowano 0 wpisów, 1 błędów.");
  assert.equal(p.posts[1].key, p.posts[0].key);
  assert.equal(pendingNames(storage).length, 1);
  assert.equal(settledNames(storage).length, 0);
  p.pick("a.csv");
  await p.submit();
  assert.equal(p.posts[2].key, p.posts[0].key);
  assert.equal(p.confirms.length, 0);
});

// Storage whose readability and settled-write success the test controls.
function controllableStorage() {
  const inner = memoryStorage();
  const ctl = { unreadable: false, failSettledWrites: false };
  ctl.storage = {
    get length() {
      return inner.length;
    },
    key: (i) => inner.key(i),
    getItem: (k) => {
      if (ctl.unreadable) throw new Error("blocked");
      return inner.getItem(k);
    },
    setItem: (k, v) => {
      if (ctl.unreadable) throw new Error("blocked");
      if (ctl.failSettledWrites && JSON.parse(v).settled) throw new Error("quota");
      inner.setItem(k, v);
    },
    removeItem: (k) => inner.removeItem(k),
  };
  ctl.inner = inner;
  return ctl;
}

test("readable stored operation data takes precedence over a stale settled result in memory", async () => {
  const ctl = controllableStorage();
  const p = page(sequence(ok, lost, ok), { storage: ctl.storage, confirm: false });
  ctl.failSettledWrites = true;
  p.pick("a.csv");
  await p.submit(); // settled only in memory (K1); pending K1 stays stored
  ctl.failSettledWrites = false;

  // Another tab replaced the slot with its own unresolved operation K2.
  const [name] = pendingNames(ctl.inner);
  ctl.inner.setItem(name, JSON.stringify({ key: "other-tab-key-k2", ts: Date.now() }));

  p.pick("a.csv");
  await p.submit();
  assert.equal(p.confirms.length, 0); // not the stale memory prompt
  assert.equal(p.posts[1].key, "other-tab-key-k2"); // adopts the current stored operation
});

test("storage unreadable from the start: a confirmed repeat of the memory-only result proceeds", async () => {
  const ctl = controllableStorage();
  ctl.unreadable = true;
  const p = page(ok, { storage: ctl.storage, confirm: true });
  p.pick("a.csv");
  await p.submit(); // settled in memory only, storage never readable
  p.pick("a.csv");
  await p.submit(); // prompt, confirmed
  assert.equal(p.confirms.length, 1);
  assert.equal(p.posts.length, 2);
  assert.notEqual(p.posts[1].key, p.posts[0].key);
});

test("a shared settled record that becomes unreadable during confirmation is still refused", async () => {
  const ctl = controllableStorage();
  const p = page(ok, {
    storage: ctl.storage,
    confirm: () => {
      ctl.unreadable = true;
      return true;
    },
  });
  p.pick("a.csv");
  await p.submit(); // settled record saved in storage
  p.pick("a.csv");
  await p.submit();
  assert.equal(p.confirms.length, 1);
  assert.equal(p.posts.length, 1);
  assert.match(text(p), /Nic nie wysłano/);
});

test("a key that was shared stays non-private when storage is unreadable at success", async () => {
  const ctl = controllableStorage();
  const p = page(sequence(lost, ok, ok), { storage: ctl.storage, confirm: true });
  p.pick("a.csv");
  await p.submit(); // unknown outcome: key published to storage (shared)
  assert.equal(pendingNames(ctl.inner).length, 1);
  ctl.unreadable = true; // storage becomes unreadable before the success arrives
  p.pick("a.csv");
  await p.submit(); // success acknowledged, settled result kept in memory only

  p.pick("a.csv");
  await p.submit(); // storage still unreadable: cannot recheck the shared slot
  assert.equal(p.confirms.length, 1);
  assert.equal(p.posts.length, 2); // refused, nothing sent
  assert.match(text(p), /Nic nie wys/);
});

test("a key adopted from storage stays shared when storage is unreadable at success", async () => {
  const ctl = controllableStorage();
  const first = page(() => lost(), { storage: ctl.storage });
  first.pick("a.csv");
  await first.submit(); // publishes K1

  const reopened = page(
    () => {
      ctl.unreadable = true; // storage becomes unreadable while the request is in flight
      return Promise.resolve({ status: 200, json: () => Promise.resolve(confirmed) });
    },
    { storage: ctl.storage, confirm: true },
  );
  reopened.pick("a.csv");
  await reopened.submit(); // adopts K1 and succeeds
  assert.equal(reopened.posts[0].key, first.posts[0].key);

  reopened.pick("a.csv");
  await reopened.submit();
  assert.equal(reopened.confirms.length, 1);
  assert.equal(reopened.posts.length, 1);
  assert.match(text(reopened), /Nic nie wys/);
});

for (const answer of [true, false]) {
  test("durably settled, then storage unreadable: the same tab still asks, and " + (answer ? "confirming is refused" : "declining sends nothing"), async () => {
    const ctl = controllableStorage();
    const p = page(ok, { storage: ctl.storage, confirm: answer });
    p.pick("a.csv");
    await p.submit(); // settled record saved durably
    assert.equal(settledNames(ctl.inner).length, 1);
    ctl.unreadable = true;

    p.pick("a.csv");
    await p.submit();
    assert.equal(p.confirms.length, 1); // prompted from the in-memory copy
    assert.equal(p.posts.length, 1); // no fresh key sent
    if (answer) assert.match(text(p), /Nic nie wys/);
  });
}

test("the in-memory copy of a settled result expires with the replay window", async () => {
  const ctl = controllableStorage();
  const p = page(ok, { storage: ctl.storage, confirm: false });
  const realNow = Date.now;
  p.pick("a.csv");
  await p.submit();
  ctl.unreadable = true;
  Date.now = () => realNow() + 8 * 24 * 60 * 60 * 1000;
  try {
    p.pick("a.csv");
    await p.submit();
  } finally {
    Date.now = realNow;
  }
  assert.equal(p.confirms.length, 0);
  assert.equal(p.posts.length, 2);
});

test("a selected File keeps its pending key when the signature method changes between attempts", async () => {
  let calls = 0;
  const flaky = {
    digest: (...args) => {
      calls++;
      if (calls === 1) return Promise.reject(new Error("hashing failed once"));
      return webcrypto.subtle.digest(...args);
    },
  };
  const p = page(sequence(lost, lost), { subtle: flaky });
  p.pick("a.csv");
  const file = p.fileInput.files[0];
  await p.submit(); // metadata fallback: key K1
  p.fileInput.files = [file]; // same selection retried
  await p.submit(); // hashing works now, but the File's pending key is reused
  assert.equal(p.posts.length, 2);
  assert.equal(p.posts[1].key, p.posts[0].key);
});

test("413: the server JSON message is shown, an HTML 413 shows no limit and suggests refreshing", async () => {
  const p = page(
    sequence(
      json(413, { success: false, code: "payload_too_large", message: "Plik za duzy (limit 2 MB)." }),
      html413,
    ),
  );
  p.pick("a.csv");
  await p.submit();
  assert.match(text(p), /Plik za duzy \(limit 2 MB\)/);
  p.pick("a.csv");
  await p.submit();
  assert.match(text(p), /Odśwież stronę/);
  assert.doesNotMatch(text(p), /limit 1 KB/);
});

test("a confirmed replay is remembered when storage holds a settled version of the same key", async () => {
  const ctl = controllableStorage();
  const p = page(sequence(lost, json(200, { success: true, message: "stary", outcome: "replayed", imported: 2 })), {
    storage: ctl.storage,
    confirm: true,
  });
  p.pick("a.csv");
  await p.submit(); // K1 pending
  // Another tab already settled K1.
  const [name] = pendingNames(ctl.inner);
  const pending = JSON.parse(ctl.inner.getItem(name));
  ctl.inner.setItem(name, JSON.stringify({ ...pending, settled: true, at: Date.now(), imported: 2, errors: 0 }));
  p.pick("a.csv");
  await p.submit(); // replay confirmed; storage left alone
  ctl.unreadable = true;
  p.pick("a.csv");
  await p.submit();
  assert.equal(p.confirms.length, 1); // remembered in memory
  assert.equal(p.posts.length, 2); // confirmation refused while unreadable
});

test("without Web Locks the unknown-result message does not promise recovery after reopening", async () => {
  const p = page(() => lost()); // stored durably, but no navigator.locks
  p.pick("a.csv");
  await p.submit();
  assert.doesNotMatch(text(p), /także po zamknięciu i ponownym otwarciu/);
  assert.match(text(p), /nie gwarantuje/);
  assert.match(text(p), /najpierw sprawdź listę tankowań/);

  const locked = page(() => lost(), { locks: lockManager() });
  locked.pick("a.csv");
  await locked.submit();
  assert.match(text(locked), /także po zamknięciu i ponownym otwarciu/);
});

test("413 fallback advises refreshing only when the retry key survives a reload", async () => {
  const durable = page(html413);
  durable.pick("a.csv");
  await durable.submit();
  assert.match(text(durable), /Odśwież stronę/);

  const memoryOnly = page(html413, { storage: throwingStorage() });
  memoryOnly.pick("a.csv");
  await memoryOnly.submit();
  assert.doesNotMatch(text(memoryOnly), /Odśwież stronę, aby/);
  assert.match(text(memoryOnly), /tylko w pamięci tej strony/);
  assert.match(text(memoryOnly), /sprawdź listę tankowań/);

  const meta = page(html413, { subtle: null });
  meta.pick("a.csv");
  await meta.submit();
  assert.match(text(meta), /tylko w pamięci tej strony/);
});

test("413 advice re-checks storage: a key removed while the upload was in flight gets the reconcile advice", async () => {
  const storage = memoryStorage();
  let release;
  const p = page(
    () => new Promise((resolve) => (release = () => resolve({ status: 413, json: () => Promise.reject(new SyntaxError("not json")) }))),
    { storage },
  );
  p.pick("a.csv");
  const done = p.submit();
  await bounded(() => release, "the upload request");
  assert.equal(pendingNames(storage).length, 1); // key stored durably at start
  for (const name of pendingNames(storage)) storage.removeItem(name); // another tab removed it
  release();
  await done;
  assert.doesNotMatch(text(p), /Odśwież stronę, aby/);
  assert.match(text(p), /tylko w pamięci tej strony/);
});
