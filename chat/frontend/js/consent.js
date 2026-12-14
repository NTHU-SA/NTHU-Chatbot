import { errorText, t } from "./locale.js";

// Privacy-policy consent and deleting all of the user's data.
// The backend enforces consent (403 consent_required); this module only shows
// the screen and records the user's choice.

import { api, clearGuest } from "./api.js";
import { logoutAfterDeletion } from "./auth.js";
import { closeSidebar, confirmDialog, el, showOverlay, state } from "./dom.js";

// The version privacy.html shows in this deployment (config.json, stamped at build
// time from the same source as the backend). Consent is always recorded for the
// version the user could actually read.
let shownVersion = null;
let pending = null;
let returnFocus = null;

export function setPolicyVersion(version) {
  shownVersion = version ? String(version) : null;
}

function openScreen() {
  returnFocus = document.activeElement;
  // Modal: nothing behind the screen can be focused or read while it is open.
  el.app.inert = true;
  el.consent.hidden = false;
}

function closeScreen() {
  el.consent.hidden = true;
  el.app.inert = false;
  if (returnFocus && returnFocus.isConnected) returnFocus.focus();
  returnFocus = null;
}

// The frontend and backend are deployed separately; for a moment they may
// disagree on the version. Never record consent to a version not on screen.
function showStale() {
  el.consentStale.hidden = false;
  el.consentAccept.disabled = true;
}

// Show the consent screen and resolve once the user accepts. `required` is the
// version the backend asks for (from /api/me or a 403 consent_required).
export function requestConsent(required, onAccept = null) {
  if (pending) return pending;
  const version = shownVersion || (required ? String(required) : null);
  document.querySelector("[data-i18n=consent_records]").textContent = t(onAccept ? "guest_records" : "consent_records");
  document.querySelector("[data-i18n=consent_cloud_end]").textContent = t(onAccept ? "guest_retention" : "consent_cloud_end");
  openScreen();
  el.consentStale.hidden = true;
  el.consentAccept.disabled = false;
  if (required && version !== String(required)) showStale();
  else el.consentAccept.focus();
  pending = new Promise((resolve, reject) => {
    el.consentAccept.onclick = async () => {
      el.consentAccept.disabled = true;
      try {
        const result = onAccept ? await onAccept(version)
          : await api("/api/consents/privacy_policy", { method: "POST", body: { version } });
        closeScreen();
        pending = null;
        resolve(result);
      } catch (err) {
        if (err.status === 409) showStale(); // the policy changed on the server
        else if (onAccept) {
          closeScreen();
          pending = null;
          reject(err);
        } else el.consentAccept.disabled = false;
      }
    };
  });
  return pending;
}

export async function deleteAllData() {
  closeSidebar();
  const ok = await confirmDialog(
    t("confirm_delete_data"), t("delete_forever"));
  if (!ok) return;
  await finishDeletion();
}

// Also used when the page opens on an account whose earlier deletion did not
// finish (403 account_deleting): the backend only accepts DELETE /api/me then.
export async function finishDeletion() {
  showOverlay(t("deleting"));
  try {
    if (state.guest) {
      await api("/api/guest", { method: "DELETE" });
      clearGuest();
      location.reload();
      return;
    }
    await api("/api/me", { method: "DELETE" });
  } catch (err) {
    if (err.message === "re-login") return;
    showOverlay(errorText(err, "deletion_incomplete"), true, finishDeletion);
    return;
  }
  showOverlay(t("deletion_logout"));
  await logoutAfterDeletion();
}
