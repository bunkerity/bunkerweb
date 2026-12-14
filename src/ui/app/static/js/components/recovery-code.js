/**
 * Copy-all wiring for components/recovery-code.html.
 *
 * Generalizes the inline <script> block that used to live in profile.html's
 * #modal-recovery-codes (hardcoded to #copy-codes-button / .recovery-code).
 * Delegated on document + idempotent, so it works no matter how many
 * recovery-code macro instances are on the page (or injected later, e.g. a
 * modal shown after DOMContentLoaded) -- same pattern as the generic
 * ".copy-to-clipboard" handler in main.js.
 *
 * Include once (nonce script tag) on any page that renders the macro with
 * copyable=true.
 */
// A masked code draws dots and keeps the real one in data-code: copy and download read that.
function recoveryCodes(wrapper) {
  return Array.from(wrapper.querySelectorAll(".recovery-code")).map((el) =>
    (el.getAttribute("data-code") || el.textContent).trim(),
  );
}

$(document).on("click", "[data-recovery-reveal]", function () {
  const button = $(this);
  const wrapper = document.getElementById(button.attr("data-recovery-reveal"));
  if (!wrapper) {
    return;
  }
  const show = button.attr("aria-pressed") !== "true";
  wrapper.querySelectorAll(".recovery-code[data-code]").forEach((el) => {
    const code = el.getAttribute("data-code");
    el.textContent = show ? code : code.replace(/[^-]/g, "\u2022");
    el.classList.toggle("is-masked", !show);
    if (show) {
      el.removeAttribute("aria-label");
    } else {
      el.setAttribute("aria-label", button.attr("data-label-hidden") || "");
    }
  });
  button.attr("aria-pressed", String(show));
  button
    .find("span")
    .text(button.attr(show ? "data-label-hide" : "data-label-show"));
  button.find("i").toggleClass("bx-show", !show).toggleClass("bx-hide", show);
});

$(document).on("click", "[data-recovery-download]", function () {
  const button = $(this);
  const wrapper = document.getElementById(
    button.attr("data-recovery-download"),
  );
  if (!wrapper) {
    return;
  }
  const link = document.createElement("a");
  link.href = URL.createObjectURL(
    new Blob([recoveryCodes(wrapper).join("\n") + "\n"], {
      type: "text/plain",
    }),
  );
  link.download = button.attr("data-recovery-filename") || "recovery-codes.txt";
  document.body.appendChild(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(link.href), 1000);
});

$(document).on("click", "[data-recovery-copy-target]", function () {
  const button = $(this);
  const wrapper = document.getElementById(
    button.attr("data-recovery-copy-target"),
  );
  if (!wrapper) {
    return;
  }

  const codes = recoveryCodes(wrapper).join("\n");

  navigator.clipboard
    .writeText(codes)
    .then(() => {
      const copiedLabel =
        typeof i18next !== "undefined"
          ? i18next.t("tooltip.copied")
          : "Copied!";
      button.attr("data-bs-original-title", copiedLabel).tooltip("show");
      setTimeout(() => {
        button.tooltip("hide").attr("data-bs-original-title", "");
      }, 2000);
    })
    .catch((err) => {
      console.error("Failed to copy recovery codes: ", err);
      const failedLabel =
        typeof i18next !== "undefined"
          ? i18next.t("tooltip.copy_failed")
          : "Copy failed";
      button.attr("data-bs-original-title", failedLabel).tooltip("show");
      setTimeout(() => {
        button.tooltip("hide").attr("data-bs-original-title", "");
      }, 2000);
    });
});
