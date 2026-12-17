const assert = require("node:assert/strict");
const { randomUUID } = require("node:crypto");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const root = path.resolve(__dirname, "../..");
const queueJs = fs.readFileSync(
  path.join(root, "backend/static/js/osp-offline.js"),
  "utf8",
);
const workerJs = fs
  .readFileSync(path.join(root, "backend/static/sw.js"), "utf8")
  .replace("__SW_CACHE_NAME__", "osp-logbook-test");

function harness() {
  const rows = new Map();
  const state = {
    account: "1",
    serverAccount: "1",
    cs: "fresh-token",
    abort: false,
    calls: [],
  };
  const handlers = {};
  function element(tag) {
    return {
      tag,
      children: [],
      attributes: {},
      setAttribute(name, value) {
        this.attributes[name] = value;
      },
      append(...nodes) {
        this.children.push(...nodes);
      },
      appendChild(node) {
        this.append(node);
      },
      replaceChildren() {
        this.children = [];
      },
      showModal() {
        this.open = true;
      },
      addEventListener(name, callback) {
        handlers[name] = callback;
      },
    };
  }
  const body = element("body");
  const status = element("button");
  const navigator = { onLine: false };
  const indexedDB = {
    open() {
      const open = {};
      queueMicrotask(() => {
        open.result = {
          close() {},
          transaction() {
            const tx = {
              objectStore() {
                function task(mutation) {
                  const req = {};
                  queueMicrotask(() => {
                    if (state.abort) {
                      tx.error = new Error("QuotaExceededError");
                      tx.onabort();
                    } else {
                      req.result = mutation();
                      tx.oncomplete();
                    }
                  });
                  return req;
                }
                return {
                  getAll: () =>
                    task(() =>
                      Array.from(rows.values(), (row) => structuredClone(row)),
                    ),
                  put: (row) =>
                    task(() => rows.set(row.id, structuredClone(row))),
                  delete: (id) => task(() => rows.delete(id)),
                };
              },
            };
            return tx;
          },
        };
        open.onsuccess();
      });
      return open;
    },
  };
  const toasts = [];
  const window = {
    crypto: { randomUUID },
    addEventListener() {},
    confirm: () => state.confirm,
    showToast(message, type) {
      toasts.push({ message, type });
    },
  };
  const cssVars = new Map();
  const document = {
    body,
    documentElement: {
      style: {
        setProperty: (k, v) => cssVars.set(k, v),
        removeProperty: (k) => cssVars.delete(k),
      },
    },
    createElement: element,
    addEventListener(name, callback) {
      handlers[name] = callback;
    },
    querySelector: () => ({ content: state.account }),
    getElementById: (id) =>
      id === "syncStatus"
        ? status
        : body.children.find((node) => node.id === id),
  };
  const fetch = async (url, req) => {
    if (url === "/api/session") {
      return state.serverAccount
        ? Response.json({ user_id: state.serverAccount, csrf_token: state.cs })
        : Response.json({ success: false }, { status: 401 });
    }
    state.calls.push(req);
    return state.response
      ? state.response()
      : Response.json({ success: true, trip_id: 42 });
  };
  vm.runInNewContext(queueJs, {
    window,
    document,
    indexedDB,
    navigator,
    fetch,
    FormData,
    AbortController,
    setTimeout,
    clearTimeout,
    setInterval: () => {},
  });
  return { queue: window.OfflineQueue, rows, navigator, state, body, handlers, toasts, status, cssVars };
}

test("a rejected record is inspectable by its owner and requires confirmation to discard", async () => {
  const { queue, rows, navigator, state, body, handlers } = harness();
  await queue.submit("/api/trips/42/finish", [
    ["odo_end", "110"],
    ["notes", "<próba>"],
  ]);
  navigator.onLine = true;
  state.response = () =>
    Response.json({ success: false, message: "Konflikt" }, { status: 409 });
  await queue.flush();
  handlers.DOMContentLoaded();
  function find(node, text) {
    if (node.textContent === text) return node;
    return node.children?.map((child) => find(child, text)).find(Boolean);
  }
  state.account = "2";
  await handlers.click();
  assert.equal(find(body, "Licznik końcowy: 110"), undefined);
  state.account = "1";
  await handlers.click();
  assert.ok(find(body, "Licznik końcowy: 110"));
  assert.ok(find(body, "Uwagi: <próba>"));
  const discard = find(body, "Usuń lokalny wpis");
  assert.ok(discard);
  await discard.onclick();
  assert.equal(rows.size, 1);
  state.confirm = true;
  await discard.onclick();
  assert.equal(rows.size, 0);
});

test("outbox retains an uncertain write and retries with identical UUID and fresh CSRF", async () => {
  const { queue, rows, navigator, state } = harness();
  navigator.onLine = true;
  state.response = () => {
    throw new Error("lost reply");
  };
  assert.equal(
    (
      await queue.submit("/api/trips/42/finish", [
        ["eq_id[]", "2"],
        ["eq_id[]", "3"],
        ["_csrf_token", "obsolete"],
      ])
    ).state,
    "queued",
  );
  assert.equal(rows.size, 1);
  const id = state.calls[0].body.get("client_mutation_id");
  assert.equal(rows.get(id).fields.length, 2);
  state.cs = "after-relogin";
  delete state.response;
  await queue.flush();
  assert.equal(rows.size, 0);
  assert.equal(state.calls[1].body.get("client_mutation_id"), id);
  assert.deepEqual(state.calls[1].body.getAll("eq_id[]"), ["2", "3"]);
  assert.equal(state.calls[1].headers["X-CSRFToken"], "after-relogin");
  assert.equal(state.calls[1].headers["X-OSP-Actor"], "1");
});

test("account switch, missing session and legacy records do not trigger sending", async () => {
  const { queue, rows, navigator, state } = harness();
  await queue.submit("/api/trips", [["vehicle_id", "1"]]);
  rows.set("legacy", {
    id: "legacy",
    actor: "1",
    endpoint: "/api/trips",
    status: "pending",
  });
  navigator.onLine = true;
  state.serverAccount = state.account = "2";
  await queue.flush();
  state.account = "1";
  await queue.flush(); // stale tab from account 1, cookie belongs to account 2
  state.serverAccount = "";
  await queue.flush();
  assert.equal(state.calls.length, 0);
  assert.equal(rows.size, 2);
  state.serverAccount = "1";
  await queue.flush();
  assert.equal(state.calls.length, 1);
  assert.equal(rows.size, 1);
  assert.ok(rows.has("legacy"));
});

test("a permanent forbidden refusal is marked failed so flushing continues", async () => {
  const { queue, rows, navigator, state } = harness();
  await queue.submit("/api/trips/1/finish", [["odo_end", "110"]]);
  await queue.submit("/api/trips/2/finish", [["odo_end", "220"]]);
  navigator.onLine = true;
  state.response = () =>
    state.calls.length === 1
      ? Response.json(
          { success: false, message: "Brak uprawnień", code: "forbidden" },
          { status: 403 },
        )
      : Response.json({ success: true, trip_id: 43 });
  await queue.flush();
  assert.equal(state.calls.length, 2); // drugi wpis przetworzony mimo odmowy pierwszego
  assert.equal(rows.size, 1);
  assert.equal([...rows.values()][0].status, "failed");
});

test("retryable 403 responses stay pending", async () => {
  const { queue, rows, navigator, state } = harness();
  await queue.submit("/api/trips/1/finish", [["odo_end", "110"]]);
  navigator.onLine = true;
  for (const code of ["csrf_invalid", undefined]) {
    state.response = () =>
      Response.json({ success: false, code }, { status: 403 });
    await queue.flush();
    assert.equal(rows.size, 1);
    assert.equal([...rows.values()][0].status, "pending");
  }
});

test("HTML 200, denial and a malformed success are not confirmations", async () => {
  const { queue, rows, navigator, state } = harness();
  await queue.submit("/api/trips", [["vehicle_id", "1"]]);
  navigator.onLine = true;
  for (const make of [
    () => new Response("<form>Log in</form>"),
    () => Response.json({ success: false }, { status: 403 }),
    () => Response.json({ success: true }),
  ]) {
    state.response = make;
    await queue.flush();
    assert.equal(rows.size, 1);
  }
});

test("unsupported endpoints and transaction failures cannot look like local saves", async () => {
  const { queue, rows, state } = harness();
  await assert.rejects(queue.submit("/api/fuel", []));
  state.abort = true;
  await assert.rejects(queue.submit("/api/trips", []), /QuotaExceededError/);
  assert.equal(rows.size, 0);
});

test("worker handles static and navigation only, never retaining a private response", async () => {
  const listeners = {};
  const deleted = [];
  const match = [];
  const cache = {
    match: async (request) => {
      match.push(request);
      return "static";
    },
  };
  const caches = {
    keys: async () => ["unrelated-app", "osp-logbook-old", "osp-logbook-test"],
    open: async () => cache,
    delete: async (key) => {
      deleted.push(key);
    },
  };
  const self = {
    location: { origin: "https://osp.example" },
    clients: { claim: async () => {} },
    addEventListener: (name, cb) => {
      listeners[name] = cb;
    },
  };
  let offline = false;
  vm.runInNewContext(workerJs, {
    self,
    caches,
    URL,
    Response,
    fetch: () =>
      offline ? Promise.reject(new Error()) : Promise.resolve("private"),
  });
  let result;
  listeners.activate({
    waitUntil: (promise) => {
      result = promise;
    },
  });
  await result;
  assert.deepEqual(deleted, ["osp-logbook-old"]);

  function request(path, method, mode) {
    let reply;
    listeners.fetch({
      request: { url: "https://osp.example" + path, method, mode },
      respondWith: (promise) => {
        reply = promise;
      },
    });
    return reply;
  }
  assert.equal(request("/api/session", "GET", "cors"), undefined);
  assert.equal(request("/api/trips", "POST", "cors"), undefined);
  assert.equal(request("/static/app.js?v=other", "GET", "cors"), undefined);
  assert.equal(await request("/raport", "GET", "navigate"), "private");
  assert.deepEqual(match, []);
  offline = true;
  assert.equal(await request("/raport", "GET", "navigate"), "static");
  assert.deepEqual(match, ["/static/offline.html"]);
});

test("synchronization feedback is announced inside pendingOpsDialog live region", async () => {
  const { queue, navigator, body, handlers, toasts } = harness();
  await queue.submit("/api/trips", [["vehicle_id", "1"]]);
  handlers.DOMContentLoaded();
  function findText(node, text) {
    if (node.textContent === text) return node;
    return node.children?.map((child) => findText(child, text)).find(Boolean);
  }
  function findId(node, id) {
    if (node.id === id) return node;
    return node.children?.map((child) => findId(child, id)).find(Boolean);
  }
  await handlers.click();
  const dialog = findId(body, "pendingOpsDialog");
  const live = findId(dialog, "pendingOpsStatus");
  assert.ok(live);
  assert.equal(live.attributes.role, "status");
  assert.equal(live.attributes["aria-live"], "polite");

  // Offline click on "Synchronizuj" announces inside the modal dialog and via toast
  const syncBtn = findText(dialog, "Synchronizuj");
  syncBtn.onclick();
  assert.match(live.textContent, /Brak połączenia/);
  assert.equal(toasts.at(-1).type, "info");

  // Online sync announces result inside the modal dialog and survives showPending() rebuild
  navigator.onLine = true;
  await findText(dialog, "Synchronizuj").onclick();
  await new Promise((resolve) => setTimeout(resolve, 10));
  assert.equal(live.textContent, "Zsynchronizowano zapisany wyjazd.");
  assert.equal(toasts.at(-1).type, "success");
});

test("tall wrapped sync status updates --sync-status-offset and clears when sync-ok", async () => {
  const { queue, navigator, status, cssVars } = harness();
  status.getBoundingClientRect = () => ({ height: 68 });
  await queue.submit("/api/trips", [["vehicle_id", "1"]]);
  assert.equal(cssVars.get("--sync-status-offset"), "84px");

  navigator.onLine = true;
  await queue.flush();
  assert.equal(cssVars.has("--sync-status-offset"), false);
});
