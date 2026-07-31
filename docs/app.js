import { initializeApp } from "https://www.gstatic.com/firebasejs/10.12.2/firebase-app.js";
import {
  getAuth, signInWithPopup, GoogleAuthProvider, OAuthProvider,
} from "https://www.gstatic.com/firebasejs/10.12.2/firebase-auth.js";

const keyInput = document.getElementById("key");
const result   = document.getElementById("result");
const buttons  = [document.getElementById("google"), document.getElementById("apple")];

// The API key arrives in the fragment so it is never sent to the host serving this page.
// Strip it from the address bar straight away: otherwise it lingers in browser history,
// in screenshots, and in anything that shares the current URL.
const params = new URLSearchParams(location.hash.slice(1));
if (params.get("apikey")) {
  keyInput.value = params.get("apikey");
  history.replaceState(null, "", location.pathname + location.search);
}

// How long a token stays on screen before it is wiped from the DOM and from memory.
const TOKEN_TTL_MS = 3 * 60 * 1000;

const escape = (s) => String(s).replace(/[&<>"']/g, (c) => ({
  "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
}[c]));

function showError(title, detail) {
  result.className = "shown";
  result.innerHTML = `<div class="box err"><strong>${escape(title)}</strong>
    <p class="hint">${escape(detail)}</p></div>`;
}

function showToken(email, token) {
  // Held in a mutable cell so the expiry timer can drop the only reference to it.
  let held = token;

  result.className = "shown";
  result.innerHTML = `<div class="box ok">
    <strong>Signed in as ${escape(email)}</strong>
    <p class="hint">Copy this token and paste it into Home Assistant. It is hidden to keep it off
      your screen, and clears automatically after three minutes.</p>
    <code class="token" id="tok">••••••••••••••••••••••••••••••••</code>
    <div class="buttons">
      <button id="copy" class="primary">Copy token</button>
      <button id="reveal">Show</button>
    </div>
    <p class="hint" id="note"></p>
  </div>`;

  const tok    = document.getElementById("tok");
  const copy   = document.getElementById("copy");
  const reveal = document.getElementById("reveal");
  const note   = document.getElementById("note");

  reveal.onclick = () => {
    if (!held) return;
    const shown = tok.dataset.shown === "1";
    tok.textContent   = shown ? "••••••••••••••••••••••••••••••••" : held;
    tok.dataset.shown = shown ? "0" : "1";
    reveal.textContent = shown ? "Show" : "Hide";
  };

  copy.onclick = async () => {
    if (!held) return;
    await navigator.clipboard.writeText(held);
    copy.textContent = "Copied";
    // Only offered as a button: clearing the clipboard needs this page to be focused, so
    // doing it on a timer would silently fail the moment the user switches to Home Assistant.
    note.innerHTML = `Paste it into Home Assistant, then
      <button id="wipe" class="link">clear your clipboard</button>.`;
    document.getElementById("wipe").onclick = async (e) => {
      try {
        await navigator.clipboard.writeText("");
        e.target.replaceWith(document.createTextNode("clipboard cleared"));
      } catch {
        e.target.replaceWith(
          document.createTextNode("couldn't clear it — clear it manually"),
        );
      }
    };
  };

  setTimeout(() => {
    held = "";
    tok.textContent    = "expired";
    tok.dataset.shown  = "0";
    reveal.disabled    = true;
    copy.disabled      = true;
    note.textContent   = "Token cleared. Sign in again if you still need it.";
  }, TOKEN_TTL_MS);
}

const MESSAGES = {
  "auth/unauthorized-domain":
    "This page's address is not authorised for Settle Up sign-in. Please report this on GitHub.",
  "auth/operation-not-allowed":
    "Settle Up has not enabled this sign-in method for web clients.",
  "auth/popup-blocked":
    "Your browser blocked the sign-in popup. Allow popups for this page and try again.",
  "auth/popup-closed-by-user":
    "The sign-in window was closed before finishing.",
  "auth/invalid-api-key":
    "That API key was not accepted. Check it matches the one in Home Assistant.",
};

async function signIn(providerId) {
  const apiKey = keyInput.value.trim();
  if (!apiKey) return showError("Enter your API key first", "The field above is empty.");

  buttons.forEach((b) => (b.disabled = true));
  try {
    const auth = getAuth(initializeApp({ apiKey, authDomain: "settleup.app" }));
    const provider = providerId === "google"
      ? new GoogleAuthProvider()
      : new OAuthProvider("apple.com");
    const cred = await signInWithPopup(auth, provider);
    showToken(cred.user.email ?? cred.user.uid, cred.user.refreshToken);
  } catch (err) {
    showError(
      "Sign-in failed",
      MESSAGES[err.code] ?? `${err.code ?? "error"}: ${err.message}`,
    );
  } finally {
    buttons.forEach((b) => (b.disabled = false));
  }
}

document.getElementById("google").onclick = () => signIn("google");
document.getElementById("apple").onclick  = () => signIn("apple");
