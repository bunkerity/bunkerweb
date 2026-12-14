// Plugins usage page (templates/plugin_usage.html). The page is server-rendered and every link works without this
// file; it only submits a filter as soon as it changes, and a search once it is cleared. The plugin list is
// js/components/plugin-settings-nav.js.
(() => {
  "use strict";

  // `field.form` follows the `form` attribute in a browser; the lookup by id is the same answer where it does not.
  const formOf = (field) =>
    field.form || document.getElementById(field.getAttribute("form") || "");

  const submit = (form) => {
    if (!form) return;
    if (typeof form.requestSubmit === "function") form.requestSubmit();
    else form.submit();
  };

  // Filters and the page size: the field names its form (`form="pu-filters"` for the size, which sits in the footer).
  document.querySelectorAll("[data-pu-auto]").forEach((field) => {
    field.addEventListener("change", () => submit(formOf(field)));
  });

  // The clear button of a search field fires `search` with an empty value: that is a request to show everything again.
  document.querySelectorAll("[data-pu-search]").forEach((field) => {
    field.addEventListener("search", () => {
      if (field.value === "") submit(formOf(field));
    });
  });
})();
