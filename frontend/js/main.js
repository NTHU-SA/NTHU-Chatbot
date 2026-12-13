import { applyLocale, changeLanguage, errorText, t, takeLanguageChat } from "./locale.js";

/* NTHU campus assistant — chat page (entry point).
 * Served by Firebase Hosting; talks only to our own Cloud Run API. Members use Auth0 in LINE and regular browsers. Guests use isolated trial tokens.
 * The backend verifies every token. No secrets live here.
 */

import { api, clearGuest, loadConfig, resumeGuest, startGuest } from "./api.js";
import { loginWithAuth0, logout, signIn, takeDeletedFlag } from "./auth.js";
import { createSession, loadSessions, openGuest, openSession, send } from "./chat.js";
import {
  deleteAllData, finishDeletion, requestConsent, setPolicyVersion,
} from "./consent.js";
import { openProfile } from "./profile.js";
import {
  autosize, bindMessageScrolling, closeSidebar, desktopLayout, el, hideOverlay, openSidebar,
  overlayRetryHandler, scrollToBottom, showOverlay, state, syncSidebarLayout, updateControls,
} from "./dom.js";
import { updateScrollHint, updateScrollHints } from "./markdown.js";

function bindUi() {
  document.getElementById("guestLogin").onclick = () => loginWithAuth0().catch(reportError);
  document.getElementById("languageSelect").addEventListener("change", (event) => {
    changeLanguage(event.target.value, state.current);
  });
  el.menuBtn.addEventListener("click", openSidebar);
  el.closeSidebar.addEventListener("click", closeSidebar);
  el.backdrop.addEventListener("click", closeSidebar);
  el.newBtn.addEventListener("click", () => createSession().catch(reportError));
  el.profileBtn.addEventListener("click", () => openProfile().catch(reportError));
  el.deleteDataBtn.addEventListener("click", () => deleteAllData().catch(reportError));
  el.logoutBtn.addEventListener("click", () => logout().catch(reportError));
  el.composer.addEventListener("submit", (e) => { e.preventDefault(); send(el.input.value); });
  el.input.addEventListener("input", () => { autosize(); updateControls(); });
  el.input.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); send(el.input.value); }
  });
  for (const chip of document.querySelectorAll(".chip")) {
    chip.addEventListener("click", () => send(chip.dataset.q));
  }
  document.addEventListener("keydown", (e) => {
    if (desktopLayout.matches || !el.sidebar.classList.contains("open") || el.app.inert || !el.overlay.hidden || document.querySelector("dialog[open]")) return;
    if (e.key === "Escape") closeSidebar();
    if (e.key !== "Tab") return;
    const controls = [...el.sidebar.querySelectorAll("button:not(:disabled), select:not(:disabled), a[href]")];
    const first = controls[0];
    const last = controls[controls.length - 1];
    if (!el.sidebar.contains(document.activeElement) || (e.shiftKey && document.activeElement === first)) {
      e.preventDefault();
      (e.shiftKey ? last : first).focus();
    } else if (!e.shiftKey && document.activeElement === last) {
      e.preventDefault();
      first.focus();
    }
  });
  new ResizeObserver(() => {
    el.app.style.setProperty("--composer-height", `${el.composerDock.getBoundingClientRect().height}px`);
  }).observe(el.composerDock);
  // scroll events don't bubble; capture phase catches every .scroll-x-inner
  el.messages.addEventListener("scroll", (e) => {
    if (e.target.classList && e.target.classList.contains("scroll-x-inner")) updateScrollHint(e.target);
  }, true);
  window.addEventListener("resize", () => updateScrollHints(el.messages));
  bindMessageScrolling();
  el.scrollBtn.addEventListener("click", scrollToBottom);
  syncSidebarLayout();
  desktopLayout.addEventListener("change", syncSidebarLayout);
}

function reportError(err) {
  if (err.message === "re-login") return;
  console.error(err);
  showOverlay(t("generic_error", { detail: errorText(err) }), true);
}

// Environment info for the backend's records only (never used for auth). Read from the
// user agent: the LIFF SDK is never initialised (see auth.js), so liff.getOS() and friends
// are unavailable, and the open context and friendship (which need a LIFF login) are not sent.
function clientInfo() {
  const info = {};
  const agent = navigator.userAgent;
  if (/iPhone|iPad|iPod/.test(agent)) info.os = "ios";
  else if (/Android/.test(agent)) info.os = "android";
  const version = /\bLine\/([\d.]+)/i.exec(agent);
  if (version) info.line_version = version[1].slice(0, 32);
  if (navigator.language) info.language = navigator.language.slice(0, 16);
  return info;
}

async function enterGuest(version) {
  let trial = await resumeGuest(version);
  if (!trial) {
    const choice = document.getElementById("entryChoice");
    const member = document.getElementById("memberLogin");
    el.app.inert = true;
    hideOverlay();
    choice.hidden = false;
    member.focus();
    const guest = await new Promise((resolve) => {
      member.onclick = () => resolve(false);
      document.getElementById("tryGuest").onclick = () => resolve(true);
    });
    choice.hidden = true;
    el.app.inert = false;
    if (!guest) {
      showOverlay(t("connecting"));
      await loginWithAuth0();
      return;
    }
    trial = await requestConsent(version, startGuest);
  }
  openGuest(trial);
  hideOverlay();
  const params = new URLSearchParams(location.search);
  const q = params.get("q");
  if (q) {
    params.delete("q");
    params.delete("s");
    history.replaceState(null, "", location.pathname + (params.size ? "?" + params : ""));
    if (trial.remaining) await send(q);
  }
}

async function boot() {
  showOverlay(t("connecting"));
  try {
    // liff.isInClient() works before liff.init(); see the safe-area note in style.css.
    // Inside the try so a failed LIFF SDK load still shows the error and retry button.
    if (liff.isInClient()) document.documentElement.classList.add("in-line-client");
    // Back from the sign-out after deleting the data: stay signed out until the user asks.
    if (takeDeletedFlag()) {
      showOverlay(t("data_deleted"), true);
      return;
    }
    const cfg = await loadConfig();
    setPolicyVersion(cfg.privacyPolicyVersion);
    const auth = await signIn(cfg);
    if (!auth) return; // redirecting inside LINE
    if (auth === "choose") return await enterGuest(cfg.privacyPolicyVersion);
    clearGuest();
    const line = liff.isInClient();
    el.logoutBtn.hidden = line; // inside LINE, leaving is closing the window

    // LIFF environment info is only meaningful inside the LINE app.
    const me = await (line
      ? api("/api/me", { method: "POST", body: clientInfo() })
      : api("/api/me")).then((res) => res.json());
    el.userBox.innerHTML = "";
    // Only https avatars (LINE's CDN); anything else is dropped rather than rendered.
    if (typeof me.picture_url === "string" && me.picture_url.startsWith("https://")) {
      const img = document.createElement("img");
      img.src = me.picture_url;
      img.alt = "";
      el.userBox.append(img);
    }
    el.userBox.append(document.createTextNode(me.display_name || t(line ? "line_user" : "user")));

    // AI chat needs consent to the current privacy policy (the backend enforces it too).
    hideOverlay();
    if (!me.consent.accepted) {
      await requestConsent(me.consent.version);
      // First run: optionally ask for a nickname and department (skippable, asked once).
      const profile = await (await api("/api/profile")).json();
      if (profile.onboarding == null && !profile.nickname && !profile.department) {
        await openProfile({ onboarding: true });
      }
    }

    await loadSessions();
    const params = new URLSearchParams(location.search);
    const q = params.get("q");
    const origin = params.get("s");
    const selectedChat = takeLanguageChat();
    hideOverlay();
    if (q || origin) {
      const result = await createSession(q ? q.slice(0, 30) : null, origin);
      if (!result) return;
      params.delete("q");
      params.delete("s");
      const query = params.toString();
      history.replaceState(null, "", location.pathname + (query ? "?" + query : ""));
      const { session, created } = result;
      // Only send the bubble's question the first time (or if the earlier send never landed).
      if (q && (created || session.message_count === 0)) await send(q);
    } else if (state.sessions.length) {
      await openSession(state.sessions.find((item) => item.id === selectedChat)?.id ?? state.sessions[0].id);
    } else {
      await createSession();
    }
  } catch (err) {
    if (err.message === "re-login") return;
    if (err.code === "account_deleting") {
      // An earlier deletion did not finish; let the user complete it.
      showOverlay(errorText(err), true, finishDeletion);
      return;
    }
    if (err.code === "account_deleted") {
      // Deleted moments ago: the same NTHUSA ID can start over after a short wait.
      showOverlay(errorText(err), true);
      return;
    }
    console.error(err);
    showOverlay(t("connect_error", { detail: errorText(err) }), true);
  }
}

el.overlayRetry.addEventListener("click", () => (overlayRetryHandler() || boot)());
applyLocale();
bindUi();
boot();
