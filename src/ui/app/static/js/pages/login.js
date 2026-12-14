// Sign-in page (also loaded by the two-factor page for the shared helpers below).
//
// Passwordless login: the button asks the authenticator for a discoverable credential — no
// username is sent, so nothing here can be used to probe which accounts exist — and posts the
// assertion back for verification.
(function () {
  "use strict";

  const reducedMotion = () =>
    typeof window.bwPrefersReducedMotion === "function"
      ? window.bwPrefersReducedMotion()
      : window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  // Success state: the card's form gives way to a check mark and a redirect line. Only called
  // once the server has accepted the credential, never on submit.
  window.bwAuthDone = function (card, title, text) {
    if (!card) return;
    Array.from(card.children).forEach((child) => {
      if (!child.matches(".sw-brand, .sw-card-head")) child.hidden = true;
    });
    const done = document.createElement("div");
    done.className = "auth-done";
    done.setAttribute("role", "status");
    done.setAttribute("aria-live", "polite");
    const icon = document.createElement("span");
    icon.className = "auth-done-ic";
    icon.setAttribute("aria-hidden", "true");
    icon.innerHTML = '<i class="bx bx-check"></i>';
    const head = document.createElement("p");
    head.className = "auth-done-t";
    head.textContent = title;
    const line = document.createElement("p");
    line.className = "auth-done-s";
    line.innerHTML =
      '<i class="bx bx-loader-alt bx-spin" aria-hidden="true"></i>';
    line.append(document.createTextNode(text));
    done.append(icon, head, line);
    card.appendChild(done);
  };

  // Leave time to read the success state, less when motion is reduced.
  window.bwAuthRedirect = function (url) {
    setTimeout(
      () => {
        window.location.href = url;
      },
      reducedMotion() ? 300 : 900,
    );
  };

  // Pending state on a native form post: the button says what is happening and cannot be
  // pressed twice. Restored when the page comes back from the back/forward cache.
  window.bwAuthPending = function (button, label) {
    if (!button) return;
    if (!button.dataset.idleHtml) button.dataset.idleHtml = button.innerHTML;
    button.disabled = true;
    button.setAttribute("aria-busy", "true");
    button.innerHTML =
      '<i class="bx bx-loader-alt bx-spin" aria-hidden="true"></i>';
    button.append(document.createTextNode(label));
  };
  window.addEventListener("pageshow", (event) => {
    if (!event.persisted) return;
    document.querySelectorAll("[data-idle-html]").forEach((button) => {
      button.innerHTML = button.dataset.idleHtml;
      button.disabled = false;
      button.removeAttribute("aria-busy");
    });
  });

  function initPasswordForm() {
    const form = document.getElementById("login-form");
    if (!form) return;

    form.addEventListener("submit", () => {
      if (!form.checkValidity()) return;
      window.bwAuthPending(
        form.querySelector(".login-submit"),
        t("button.signing_in", "Signing in…"),
      );
    });

    // helpers.js swaps the input type on click; this keeps the button's state announced.
    const eye = form.querySelector(".sw-eye");
    const password = document.getElementById("password");
    if (eye && password) {
      eye.addEventListener("click", () => {
        setTimeout(() => {
          eye.setAttribute("aria-pressed", String(password.type === "text"));
        }, 0);
      });
    }
  }

  function initPasskey() {
    const button = document.getElementById("passkey-login");
    if (!button) return;

    const wrapper = document.getElementById("passkey-block");
    const status = document.getElementById("passkey-status");

    // The server only renders the block when a Relying Party is configured; the
    // browser still has to actually support the API.
    if (!window.BWWebAuthn || !window.BWWebAuthn.supported()) {
      if (wrapper) wrapper.remove();
      return;
    }
    if (wrapper) wrapper.classList.remove("d-none");

    function setStatus(message, isError) {
      if (!status) return;
      status.textContent = message || "";
      status.classList.toggle("err", !!isError); // .sw-key-status.err, see css/pages/login.css
    }

    button.addEventListener("click", async function () {
      button.disabled = true;
      setStatus("");

      try {
        // Relative to the current path so a reverse-proxy prefix is preserved.
        const base = window.location.pathname.replace(/\/$/, "");
        const options = await window.BWWebAuthn.postJSONOrThrow(
          `${base}/webauthn/options`,
          {},
        );
        const assertion = await window.BWWebAuthn.get(options);

        const nextField = document.querySelector("input[name='next']");
        const rememberField = document.getElementById("remember-me");
        assertion.next = nextField ? nextField.value : "";
        assertion.remember_me = !!(rememberField && rememberField.checked);

        const result = await window.BWWebAuthn.postJSONOrThrow(
          `${base}/webauthn/verify`,
          assertion,
        );
        window.bwAuthDone(
          button.closest(".login-card"),
          t("login.success.passkey", "Signed in with a passkey"),
          t("status.redirecting", "Redirecting…"),
        );
        window.bwAuthRedirect(result.redirect);
      } catch (error) {
        button.disabled = false;
        if (window.BWWebAuthn.isCancellation(error)) return;
        setStatus(
          error.message ||
            t(
              "error.passkey_sign_in_failed",
              "Couldn't sign you in with a passkey. Please try again.",
            ),
          true,
        );
      }
    });
  }

  function init() {
    initPasswordForm();
    initPasskey();
  }

  if (document.readyState !== "loading") init();
  else document.addEventListener("DOMContentLoaded", init);
})();
