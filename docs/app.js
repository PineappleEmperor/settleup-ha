import { initializeApp } from "https://www.gstatic.com/firebasejs/10.12.2/firebase-app.js";
import {
  getAuth, signInWithPopup, GoogleAuthProvider, OAuthProvider,
} from "https://www.gstatic.com/firebasejs/10.12.2/firebase-auth.js";

const keyInput = document.getElementById("key");
const result   = document.getElementById("result");
const buttons  = [document.getElementById("google"), document.getElementById("apple")];

// The API key arrives in the fragment so it is never sent to the host serving this page.
const params = new URLSearchParams(location.hash.slice(1));
if (params.get("apikey")) keyInput.value = params.get("apikey");

const escape = (s) => String(s).replace(/[&<>"']/g, (c) => ({
  "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
}[c]));

function showError(title, detail) {
  result.className = "shown";
  result.innerHTML = `<div class="box err"><strong>${escape(title)}</strong>
    <p class="hint">${escape(detail)}</p></div>`;
}

function showToken(email, token) {
  result.className = "shown";
  result.innerHTML = `<div class="box ok">
    <strong>Signed in as ${escape(email)}</strong>
    <p class="hint">Copy this token and paste it into Home Assistant.</p>
    <code class="token" id="tok">${escape(token)}</code>
    <div class="buttons"><button id="copy" class="primary">Copy token</button></div>
  </div>`;
  document.getElementById("copy").onclick = async (e) => {
    await navigator.clipboard.writeText(token);
    e.target.textContent = "Copied";
  };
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
