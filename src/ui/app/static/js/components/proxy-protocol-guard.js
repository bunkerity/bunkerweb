/* PROXY protocol makes NGINX refuse every connection that does not start with a PROXY header, the
   web UI included, so switching it on from Global Settings or the setup wizard asks first. The posted value is compared
   with what applies now, asked from the server at save time: never with a draft, never with the page
   as it was first rendered. Inert without #proxy-protocol-guard (models/proxy_protocol_guard.html). */
(() => {
  "use strict";
  const KEY = "USE_PROXY_PROTOCOL";
  const marker = document.getElementById("proxy-protocol-guard");
  if (!marker) return;
  let pending = false;

  // Resolves true when the save may go on. `keepsDraft(state)`: this save stores the value without applying it.
  const confirm = async (value, keepsDraft) => {
    if (value !== "yes") return true;
    if (pending) return false;
    pending = true;
    try {
      let state = {};
      try {
        const response = await fetch(marker.getAttribute("data-state-url"), {
          credentials: "same-origin",
          headers: { "X-Requested-With": "XMLHttpRequest" },
        });
        if (response.ok) state = await response.json();
      } catch (_error) {
        // What applies is unknown: ask.
      }
      if (state.applied === "yes" || keepsDraft(state)) return true;
      return await window.BWConfirm.open({
        title: marker.getAttribute("data-title"),
        message: marker.getAttribute("data-message"),
        confirmLabel: marker.getAttribute("data-confirm-label"),
      });
    } finally {
      pending = false;
    }
  };
  window.BWProxyProtocolGuard = { confirm };

  // The plugin page posts a real form (the raw editor and the wizard call `confirm` themselves). Held in the capture
  // phase, so the form's own submit listeners never see a submit that does not happen.
  let confirmed = false;
  document.addEventListener(
    "submit",
    (event) => {
      const form = event.target;
      if (confirmed || !form.hasAttribute("data-plugin-settings-form")) return;
      const box = form.querySelector(`input[type="checkbox"][name="${KEY}"]`);
      if (!box || box.disabled || !box.checked) return;
      event.preventDefault();
      event.stopImmediatePropagation();
      const submitter = event.submitter;
      // A draft is read-only outside the raw editor: the server discards the edit.
      confirm("yes", (state) => state.drafted === true).then((ok) => {
        if (!ok) return;
        confirmed = true;
        form.requestSubmit(submitter);
        confirmed = false;
      });
    },
    true,
  );
})();
