// Behaviour for the compose shelf (templates/models/compose_shelf.html): the multi-key
// switch, the On/All/Changed filter and the "Show N more" fold.
//
// SAFE TO LOAD BESIDE EITHER settings-widgets.js OR pages/settings-raw.js. Every selector
// here is namespaced `[data-shelf-*]` / `.shelf-*` and exists only inside the shelf, so
// nothing here can double-fire through another module. (Those two share zero delegated
// selectors since T8 -- see settings-widgets.js's header.)
//
// Vanilla on purpose: it needs no jQuery, no bootstrap and no i18next, so it cannot be
// killed by a throw in another module's init. The shelf's correctness must not depend on
// this file loading at all -- with JS absent every row still posts its keys at their
// current stored value, which is a no-op save rather than a deletion.
(() => {
  const shelf = document.getElementById("compose-shelf");
  if (!shelf) return;

  const rows = Array.from(shelf.querySelectorAll("[data-shelf-row]"));

  // ---------------------------------------------------------------- multi-key switch
  // `limit` declares USE_LIMIT_REQ + USE_LIMIT_CONN and renders ONE switch: the first key
  // is the checkbox, the siblings are hidden inputs. OFF must write EVERY declared key to
  // its inactive value, or "off" leaves USE_LIMIT_CONN at "yes" and the connection limiter
  // keeps running. ON restores what was stored rather than forcing an active value, so a
  // toggle off-then-on is an exact undo.
  shelf.addEventListener("change", (event) => {
    const box = event.target;
    if (!box.classList || !box.classList.contains("shelf-switch")) return;
    const row = box.closest("[data-shelf-row]");
    if (!row) return;
    row.querySelectorAll("[data-shelf-sibling]").forEach((sibling) => {
      if (sibling.dataset.shelfCurrent === undefined) {
        sibling.dataset.shelfCurrent = sibling.value;
      }
      sibling.value = box.checked
        ? sibling.dataset.shelfCurrent
        : sibling.dataset.shelfInactive;
    });
  });

  // ---------------------------------------------------------------- filter + fold
  // Rows are hidden with `display:none` and NOTHING ELSE. Detaching or rebuilding a row
  // would stop its hidden inputs posting while its keys stay in scope, and
  // `Database.save_config` deletes any in-scope key the form did not post.
  let filter = "all";
  let typeFilter = "";
  let expanded = false;

  const matchesFilter = (row) => {
    if (typeFilter && row.dataset.shelfType !== typeFilter) return false;
    if (filter === "on") return row.dataset.shelfOn === "true";
    if (filter === "changed") return row.dataset.shelfChanged === "true";
    return true;
  };

  // "Changed" is the rendered provenance (`data-shelf-changed`, from the server) OR an edit made
  // on this page: a control whose live value differs from the one it was rendered with
  // (`defaultChecked` / `defaultValue` / `defaultSelected` are the rendered attributes). The
  // rendered verdict is kept in `data-shelf-changed-rendered`, so toggling back drops a row that
  // was only edited and keeps one that was already overridden.
  const isEdited = (input) => {
    if (input.type === "checkbox" || input.type === "radio")
      return input.checked !== input.defaultChecked;
    if (input.options)
      return Array.from(input.options).some(
        (option) => option.selected !== option.defaultSelected,
      );
    return input.value !== input.defaultValue;
  };

  rows.forEach((row) => {
    row.dataset.shelfChangedRendered = row.dataset.shelfChanged || "false";
  });

  const refreshChanged = (row) => {
    const edited = Array.from(row.querySelectorAll("[data-shelf-post]")).some(
      isEdited,
    );
    row.dataset.shelfChanged =
      edited || row.dataset.shelfChangedRendered === "true" ? "true" : "false";
  };

  const apply = () => {
    rows.forEach((row) => {
      const folded = row.hasAttribute("data-shelf-folded") && !expanded;
      row.style.display = !folded && matchesFilter(row) ? "" : "none";
    });
  };

  // Registered after the multi-key switch's own listener, so a switch's siblings already carry
  // their new values when the row is re-read.
  shelf.addEventListener("change", (event) => {
    const row =
      event.target.closest && event.target.closest("[data-shelf-row]");
    if (!row) return;
    refreshChanged(row);
    if (filter === "changed") apply();
  });

  shelf.querySelectorAll("[data-shelf-filter]").forEach((button) => {
    button.addEventListener("click", () => {
      filter = button.dataset.shelfFilter;
      // A browser that restores form state on reload fires no `change`: re-read every row.
      rows.forEach(refreshChanged);
      shelf
        .querySelectorAll("[data-shelf-filter]")
        .forEach((other) => other.classList.toggle("active", other === button));
      // "On" and "Changed" are explicit requests to see a subset, so they unfold: a folded
      // row that matches the filter would otherwise stay invisible with no way to reach it.
      if (filter !== "all") expanded = true;
      apply();
    });
  });

  // The Type select has no `name`: it narrows the view and never posts. A type is an explicit
  // request to see a subset, so it unfolds like "On" and "Changed".
  const typeSelect = document.getElementById("compose-shelf-type");
  if (typeSelect) {
    typeSelect.addEventListener("change", () => {
      typeFilter = typeSelect.value;
      if (typeFilter) expanded = true;
      apply();
    });
  }

  const showMore = document.getElementById("compose-shelf-show-more");
  if (showMore) {
    showMore.addEventListener("click", () => {
      expanded = true;
      showMore.style.display = "none";
      apply();
    });
  }

  apply();

  // The marketplace card links here per plugin (#shelf-row-<id>) instead of rendering its own
  // activation switch (S5). An inactive plugin's row is folded -- `display: none` -- and that is
  // exactly the row someone arrives wanting, so the fragment has to unfold before the browser can
  // scroll to it. Native anchor scrolling has already given up by the time this runs, hence the
  // explicit scrollIntoView.
  const targeted = location.hash.startsWith("#shelf-row-")
    ? document.getElementById(location.hash.slice(1))
    : null;
  if (targeted && targeted.hasAttribute("data-shelf-row")) {
    expanded = true;
    apply();
    targeted.scrollIntoView({ block: "center" });
  }
})();

// -------------------------------------------------------- unsaved-edit guard (S3.5)
// The mode pills stopped being tabs and became links (templates/models/mode_pills.html), so
// leaving Compose for Raw is a real navigation and every unsaved switch, control key and
// template choice on this form would go with it -- silently, because the server re-renders
// from the database. `beforeunload` is the native answer and it also covers the cases a click
// handler on the pills would miss: the browser Back button, closing the tab, and the resource
// band's own attach/detach form (which posts from OUTSIDE this form and would equally discard
// these edits -- warning there is correct, not a false positive).
//
// Separate IIFE from the shelf above on purpose: this guards the whole compose FORM, which
// also holds the draft toggle, /services/new's SERVER_NAME and the template picker's target --
// none of them inside `#compose-shelf`.
(() => {
  const form = document.getElementById("compose-form");
  if (!form) return;

  let dirty = false;
  // `input` alone misses checkbox/select/file; `change` alone misses typing. Both, capture
  // phase, so a handler that stops propagation (the shelf's own switch does not, but the
  // widgets module is free to) cannot hide an edit from this.
  // The shelf's Type filter is a view control, not an edit.
  const isEdit = (event) => event.target.id !== "compose-shelf-type";
  form.addEventListener(
    "input",
    (event) => (dirty = dirty || isEdit(event)),
    true,
  );
  form.addEventListener(
    "change",
    (event) => (dirty = dirty || isEdit(event)),
    true,
  );
  // Fires before `beforeunload` on a native submit, so a Save must never warn.
  form.addEventListener("submit", () => (dirty = false));

  // BWLeaveGuard owns the native `beforeunload` guard AND adds the in-app
  // "Leave without saving?" modal for same-tab links (the mode pills, the sidebar). Without the
  // module (a throw while it loads) the plain native guard below keeps the old behaviour.
  if (window.BWLeaveGuard) {
    window.BWLeaveGuard.create({ isDirty: () => dirty });
    return;
  }
  window.addEventListener("beforeunload", (event) => {
    if (!dirty) return;
    // Both halves are required: `preventDefault()` is the modern spec, `returnValue` is what
    // older engines read. The string itself is ignored -- every browser shows its own text.
    event.preventDefault();
    event.returnValue = "";
  });
})();
