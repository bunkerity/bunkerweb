// Web cache: typed confirmation before "Purge all" and the instances search and filter.
(function () {
  const form = document.getElementById("web-cache-purge-all-form");
  if (form) {
    let confirmed = false;
    form.addEventListener("submit", async (event) => {
      if (confirmed) return;
      event.preventDefault();
      if (!window.BWTypedConfirm) return;
      const ok = await window.BWTypedConfirm.open({
        title: form.dataset.title,
        message: form.dataset.message,
        phrase: form.dataset.phrase,
        confirmLabel: form.dataset.confirm,
      });
      if (!ok) return;
      confirmed = true;
      form.requestSubmit();
    });
  }

  // Instances card: search (name, hostname, path) plus cache-state and type filters, client-side over the rendered rows.
  const search = document.getElementById("web-cache-instance-search");
  const state = document.getElementById("web-cache-instance-state");
  const type = document.getElementById("web-cache-instance-type");
  const none = document.getElementById("web-cache-instances-none");
  const rows = document.querySelectorAll(
    "#web-cache-instances tr[data-wc-state]",
  );
  const toggle = document.getElementById("web-cache-filters-toggle");
  const panel = document.getElementById("web-cache-filters");
  const badge = document.getElementById("web-cache-filters-count");
  const selects = [state, type];
  const filter = () => {
    const query = ((search && search.value) || "").trim().toLowerCase();
    const wanted = (state && state.value) || "";
    const wantedType = (type && type.value) || "";
    let shown = 0;
    rows.forEach((row) => {
      const show =
        (!wanted || row.dataset.wcState === wanted) &&
        (!wantedType || row.dataset.wcType === wantedType) &&
        (!query || row.dataset.wcQ.includes(query));
      row.hidden = !show;
      shown += show ? 1 : 0;
    });
    if (none) none.hidden = shown > 0;
    // The Filters button says how many filters are set while the panel is closed.
    const active = selects.filter((select) => select && select.value).length;
    if (badge) {
      badge.hidden = active === 0;
      badge.textContent = String(active);
    }
  };
  if (search) search.addEventListener("input", filter);
  selects.forEach((select) => {
    if (select) select.addEventListener("change", filter);
  });
  if (toggle && panel) {
    toggle.addEventListener("click", () => {
      panel.hidden = !panel.hidden;
      toggle.setAttribute("aria-expanded", String(!panel.hidden));
    });
  }
  const reset = document.getElementById("web-cache-filters-reset");
  if (reset) {
    reset.addEventListener("click", () => {
      selects.forEach((select) => {
        if (select) select.value = "";
      });
      filter();
    });
  }
})();
