import { errorText, t } from "./locale.js";

// Backend access. The page is served by Firebase Hosting and calls the Cloud Run
// API directly (CORS); identity comes from an Auth0 access token (see auth.js),
// which the backend verifies. No secrets live here —
// config.json only holds public IDs and the API base URL for this environment.

import { accessToken, authProvider, relogin } from "./auth.js";

let apiBase = "";

export async function loadConfig() {
  const res = await fetch("./config.json", { cache: "no-store" });
  if (!res.ok) throw new Error(t("config_failed"));
  const cfg = await res.json();
  apiBase = String(cfg.apiBase || "").replace(/\/+$/, "");
  return cfg;
}

export async function api(path, opts = {}) {
  // X-Auth-Provider tells the backend which authenticator verifies the token.
  const headers = Object.assign(
    { Authorization: `Bearer ${await accessToken()}`, "X-Auth-Provider": authProvider() },
    opts.headers || {});
  if (opts.body && typeof opts.body !== "string") {
    headers["Content-Type"] = "application/json";
    opts = Object.assign({}, opts, { body: JSON.stringify(opts.body) });
  }
  // credentials: "omit" — auth is the bearer token only, never cookies.
  const res = await fetch(apiBase + path, Object.assign({ credentials: "omit" }, opts, { headers }));
  // Token expired or revoked — log in again and come back (throws "re-login").
  if (res.status === 401) await relogin();
  if (!res.ok) {
    let detail = res.statusText;
    try { detail = (await res.json()).detail || detail; } catch (_) { /* ignore */ }
    // Structured errors look like {code, message}, e.g. {code: "consent_required"}.
    const structured = detail && typeof detail === "object" && !Array.isArray(detail);
    const raw = structured ? detail.message || "" : Array.isArray(detail) ? "" : detail;
    const err = new Error(raw);
    err.dailyQuota = res.status === 429 && /額度/.test(raw);
    err.status = res.status;
    if (structured) {
      err.code = detail.code;
      err.candidates = detail.candidates;
      err.version = detail.version;
    }
    err.message = errorText(err);
    throw err;
  }
  return res;
}

// Parse a text/event-stream body coming from fetch (EventSource is GET-only).
export async function readSse(res, onEvent) {
  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buf = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buf += decoder.decode(value, { stream: true });
    let idx;
    while ((idx = buf.indexOf("\n\n")) >= 0) {
      const chunk = buf.slice(0, idx);
      buf = buf.slice(idx + 2);
      let event = "message", data = "";
      for (const line of chunk.split("\n")) {
        if (line.startsWith("event:")) event = line.slice(6).trim();
        else if (line.startsWith("data:")) data += line.slice(5).trim();
      }
      if (data) onEvent(event, JSON.parse(data));
    }
  }
}
