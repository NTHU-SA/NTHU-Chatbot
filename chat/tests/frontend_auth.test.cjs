const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const { join } = require("node:path");
const test = require("node:test");
const { runInNewContext } = require("node:vm");

// auth.js with the Auth0 SDK import swapped for a fake one.
const frontend = join(__dirname, "..", "frontend", "js");
const localeSource = readFileSync(join(frontend, "locale.js"), "utf8").replaceAll("export ", "");
const source = readFileSync(join(frontend, "auth.js"), "utf8")
  .replace(/^import .* from "\.\/locale\.js";$/m, "")
  .replaceAll("export ", "")
  .replace("await import(AUTH0_SDK)", "await importSdk()");

const CONFIG = {
  liffId: "liff-id",
  auth0: { domain: "auth.example", clientId: "client", audience: "api", lineConnection: "line" },
};

function storage() {
  const items = new Map();
  return {
    getItem: (key) => (items.has(key) ? items.get(key) : null),
    setItem: (key, value) => items.set(key, String(value)),
    removeItem: (key) => items.delete(key),
  };
}

// silent: what getTokenSilently does ("ok" or an Auth0 error code).
// callback: what handleRedirectCallback does ("ok" or an Auth0 error code).
function setup({ url = "https://chat.example/", silent = "ok", callback = "ok", inClient = false, returnTo = "/?s=abc", saved, languages = [] } = {}) {
  const calls = { logins: [], liffInit: 0 };
  const location = new URL(url);
  class Auth0Client {
    async handleRedirectCallback() {
      if (callback !== "ok") throw Object.assign(new Error("Invalid state"), { error: callback });
      return { appState: { returnTo } };
    }
    async getTokenSilently() {
      if (silent !== "ok") throw Object.assign(new Error(silent), { error: silent });
      return "token";
    }
    async loginWithRedirect(options) {
      calls.logins.push(options);
    }
  }
  const context = {
    URL,
    URLSearchParams,
    Date,
    location,
    history: { replaceState: (_state, _title, path) => { location.href = new URL(path, location.origin).href; } },
    sessionStorage: storage(),
    localStorage: storage(),
    navigator: { languages },
    document: { documentElement: {}, querySelectorAll: () => [], getElementById: () => null },
    liff: { isInClient: () => inClient, init: async () => { calls.liffInit += 1; } },
    importSdk: async () => ({ Auth0Client }),
  };
  if (saved) context.localStorage.setItem("nthu-chatbot-language", saved);
  runInNewContext(localeSource + "\n" + source, context);
  return { context, calls, location };
}

test("a first visit offers guest access before redirecting", async () => {
  const { context, calls } = setup({ silent: "login_required" });
  assert.equal(await context.signIn(CONFIG), "choose");
  assert.equal(calls.logins.length, 0);
  await context.loginWithAuth0();
  assert.equal(calls.logins.length, 1);
  assert.equal(calls.logins[0].authorizationParams.connection, undefined);
});

test("a signed-in visit needs no redirect", async () => {
  const { context, calls } = setup();
  assert.equal(await context.signIn(CONFIG), true);
  assert.equal(calls.logins.length, 0);
});

test("a finished callback cleans the address bar and restores the page", async () => {
  const { context, calls, location } = setup({ url: "https://chat.example/?code=c&state=s" });
  assert.equal(await context.signIn(CONFIG), true);
  assert.equal(location.pathname + location.search, "/?s=abc");
  assert.equal(calls.logins.length, 0);
});

test("a callback that matches no pending login is reported, not retried", async () => {
  const { context, calls, location } = setup({
    url: "https://chat.example/?code=c&state=s", callback: "missing_transaction", inClient: true,
  });
  await assert.rejects(context.signIn(CONFIG), /Invalid state/);
  assert.equal(location.search, "");
  assert.equal(calls.logins.length, 0);
});

test("other callback errors are not swallowed", async () => {
  const { context } = setup({ url: "https://chat.example/?error=access_denied&state=s", callback: "access_denied" });
  await assert.rejects(context.signIn(CONFIG), /Invalid state/);
});

test("inside LINE the login goes straight to the LINE connection", async () => {
  const { context, calls } = setup({ silent: "login_required", inClient: true });
  assert.equal(await context.signIn(CONFIG), false);
  assert.equal(calls.logins[0].authorizationParams.connection, "line");
});

test("LIFF is never initialised, so it never runs a second LINE login", async () => {
  for (const url of ["https://chat.example/", "https://chat.example/?code=c&state=s"]) {
    const { context, calls } = setup({ url, inClient: true });
    assert.equal(await context.signIn(CONFIG), true);
    assert.equal(calls.liffInit, 0);
  }
});

test("LIFF's tokens in the fragment are dropped inside LINE", async () => {
  const { context, location } = setup({ url: "https://chat.example/?s=abc#access_token=t", inClient: true });
  assert.equal(await context.signIn(CONFIG), true);
  assert.equal(location.href, "https://chat.example/?s=abc");
});

test("a liff.line.me link restores its path and query", async () => {
  const { context, location } = setup({
    url: "https://chat.example/?liff.state=%2F%3Fq%3Dbus", inClient: true,
  });
  assert.equal(await context.signIn(CONFIG), true);
  assert.equal(location.pathname + location.search, "/?q=bus");
});


test("LIFF language, question and existing chat key survive an Auth0 round trip", async () => {
  const original = "/?lang=en&s=event-123&q=" + encodeURIComponent("Food at 南大 & cafés?");
  const first = setup({
    url: "https://chat.example/?liff.state=" + encodeURIComponent(original),
    silent: "login_required", inClient: true, saved: "zh", languages: ["zh-TW"],
  });
  assert.equal(await first.context.signIn(CONFIG), false);
  assert.equal(first.calls.logins[0].authorizationParams.ui_locales, "en");
  const state = first.calls.logins[0].appState.returnTo;
  const last = setup({ url: "https://chat.example/?code=c&state=s", returnTo: state, saved: "zh" });
  assert.equal(await last.context.signIn(CONFIG), true);
  assert.equal(last.location.searchParams.get("lang"), "en");
  assert.equal(last.location.searchParams.get("s"), "event-123");
  assert.equal(last.location.searchParams.get("q"), "Food at 南大 & cafés?");
  assert.equal(last.context.document.documentElement.lang, "en");
  assert.equal(last.context.document.title, "NTHU Campus Assistant");
  assert.equal(last.context.localStorage.getItem("nthu-chatbot-language"), "zh");
});

test("language uses explicit URL, device selection, supported browser language and fallback", () => {
  const { context } = setup({ url: "https://chat.example/?lang=zh&liff.state=%2F%3Flang%3Den" });
  assert.equal(context.getLocale(), "zh");
  const noLanguage = new URL("https://chat.example/");
  assert.equal(context.getLocale(noLanguage, { getItem: () => "en" }, ["zh-Hant"]), "en");
  assert.equal(context.getLocale(noLanguage, { getItem: () => "invalid" }, ["ja", "en-US"]), "en");
  assert.equal(context.getLocale(noLanguage, { getItem() { throw new Error(); } }, ["ko"]), "zh");
});

test("LIFF preserves direct entry parameters when restoring a wrapped URL", () => {
  const { context } = setup();
  const path = context.entryPath(new URL("https://chat.example/?lang=en&q=bus&s=session&liff.state=%2F%3Fx%3D1"));
  assert.deepEqual(Object.fromEntries(new URL(path, "https://chat.example").searchParams),
    { x: "1", lang: "en", q: "bus", s: "session" });
});

test("cross-origin LIFF and Auth0 paths cannot redirect the chat", async () => {
  const { context, location } = setup({
    url: "https://chat.example/?code=c&state=s", returnTo: "https://elsewhere.example/?lang=en",
  });
  await context.signIn(CONFIG);
  assert.equal(location.href, "https://chat.example/");
  assert.equal(context.entryPath(new URL("https://chat.example/?liff.state=%2F%2Felsewhere.example%2F")), "/");
  assert.equal(context.samePath("https://chat.example//elsewhere.example/"), "/");
});

test("silent SSO timeout still offers sign-in and a trial on the web", async () => {
  const { context, calls } = setup({ silent: "timeout" });
  assert.equal(await context.signIn(CONFIG), "choose");
  assert.equal(calls.logins.length, 0);
});

test("guest requests use only the tab credential, never a member token", async () => {
  const apiSource = readFileSync(join(frontend, "api.js"), "utf8")
    .replace(/^import .*;$/gm, "").replaceAll("export ", "");
  const requests = [];
  const sessionStorage = storage();
  const open = () => {
    const context = {
      sessionStorage,
      accessToken: async () => "member",
      authProvider: () => "auth0",
      async fetch(path, opts) {
        requests.push({ path, headers: opts.headers });
        return { ok: true, status: 200, json: async () => ({ token: "trial", remaining: 4, version: "1" }) };
      },
    };
    runInNewContext(apiSource, context);
    return context;
  };
  const tab = open();
  assert.equal(await tab.resumeGuest("1"), null);
  await tab.startGuest("1");
  assert.equal(requests.at(-1).headers.Authorization, undefined);
  const reload = open();
  assert.equal((await reload.resumeGuest("1")).remaining, 4);
  await reload.api("/api/guest/messages", { method: "POST", body: { text: "Hi" } });
  assert.equal(requests.at(-1).headers.Authorization, "Bearer trial");
  await reload.api("/api/me");
  assert.equal(requests.at(-1).headers.Authorization, "Bearer member");
  reload.clearGuest();
  assert.equal(await open().resumeGuest("1"), null);
});
