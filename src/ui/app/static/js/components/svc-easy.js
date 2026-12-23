// Behaviour for the Easy mode of a service (templates/models/service_easy_pane.html): the template picker,
// the step navigation, the "Overridden" badge with its "Reset to template" action, and the save payload.
//
// WHO DECIDES WHAT. The server decides which template wins a setting (models/service_easy.py, `layer_value`);
// every field arrives carrying the value the layers give (`data-svce-base`) and the value it holds now
// (`data-svce-orig`). This file only compares the two. Nothing here knows how several templates combine, so the
// rule can change in one place.
//
// HOW IT SAVES. The form posts to `?mode=easy`, the branch of the page's ordinary save that keeps every stored
// value the payload omits. The inputs have no `name`: on submit one hidden input per setting whose value moved is
// appended, so a setting listed in two templates' steps is posted once. A value that goes back to the layers'
// value is posted as that value, and a value equal to the layers' is not stored as an override: that is the whole
// of "Reset to template".
//
// Vanilla on purpose, like components/compose-shelf.js: no jQuery, no bootstrap.
(() => {
  "use strict";

  const root = document.getElementById("svce");
  const form = document.getElementById("svce-form");
  if (!root || !form) return;

  const interpolate = (text, vars) =>
    String(text).replace(/{{\s*(\w+)\s*}}/g, (_, name) =>
      vars && vars[name] !== undefined ? vars[name] : "",
    );
  // Same three-argument shape as js/i18n.js (`t(key, fallback, vars)`); the page's catalog wins when it is loaded.
  const t = (key, fallback, vars) =>
    typeof window.t === "function"
      ? window.t(key, fallback, vars)
      : interpolate(fallback, vars);

  const fields = Array.from(root.querySelectorAll("[data-svce-field]"));
  const panes = Array.from(root.querySelectorAll("[data-svce-pane]"));
  const lists = Array.from(root.querySelectorAll("[data-svce-nav]"));
  const picker = root.querySelector("[data-svce-picker]");
  const live = root.querySelector("[data-svce-live]");
  const dirtyBadge = root.querySelector("[data-svce-dirty]");

  // Attributes, not `dataset`: the same code runs under the unit tests' DOM, which has none.
  const attr = (node, name) => node.getAttribute(`data-svce-${name}`);
  const setHidden = (node, hidden) => {
    if (hidden) node.setAttribute("hidden", "");
    else node.removeAttribute("hidden");
  };
  const inputOf = (field) => field.querySelector("[data-svce-input]");
  const keyOf = (field) => attr(field, "key");
  const read = (field) => {
    const input = inputOf(field);
    if (!input) return attr(field, "orig");
    return input.type === "checkbox"
      ? input.checked
        ? "yes"
        : "no"
      : input.value;
  };
  const write = (field, value) => {
    const input = inputOf(field);
    if (!input) return;
    if (input.type === "checkbox") input.checked = value === "yes";
    else input.value = value;
  };

  // The server trims a list's items and drops the empty ones before its regex sees them
  // (normalize_list_value): check, and post, that same value.
  const tidyList = (field) => {
    const input = inputOf(field);
    const separator = attr(field, "separator");
    if (!input || !separator) return;
    const tidy = input.value
      .split(separator)
      .map((item) => item.trim())
      .filter(Boolean)
      .join(separator);
    if (tidy !== input.value) input.value = tidy;
  };

  const byKey = new Map();
  fields.forEach((field) => {
    const key = keyOf(field);
    if (!byKey.has(key)) byKey.set(key, []);
    byKey.get(key).push(field);
  });

  const announce = (message) => {
    if (live) live.textContent = message;
  };

  // ------------------------------------------------------------------ badge, reset, counters
  // Overridden = the service holds a value other than the layers' one. A setting no layer sets has no
  // value to go back to (`has-base` is 0): it never carries the badge.
  const isOwn = (field) =>
    attr(field, "has-base") === "1" && read(field) !== attr(field, "base");

  const refresh = (field) => {
    const own = isOwn(field);
    const toggle = (selector, show) => {
      const node = field.querySelector(selector);
      if (node) setHidden(node, !show);
    };
    toggle("[data-svce-tag-own]", own);
    toggle("[data-svce-tag-tpl]", !own);
    toggle("[data-svce-reset]", own);
    toggle("[data-svce-was]", own);
    field.classList.toggle("is-own", own);
    field.classList.toggle("is-moved", read(field) !== attr(field, "orig"));
  };

  const validOf = (field) => {
    const input = inputOf(field);
    return (
      !input ||
      typeof input.checkValidity !== "function" ||
      input.checkValidity()
    );
  };

  const settingsFor = (pane) =>
    Array.from(pane.querySelectorAll("[data-svce-field]"));

  const refreshChips = () => {
    panes.forEach((pane) => {
      const [ti, si] = attr(pane, "pane").split(":");
      const button = root.querySelector(
        `[data-svce-nav="${ti}"] [data-svce-step="${si}"]`,
      );
      const chip = button && button.querySelector("[data-svce-chg]");
      if (!chip) return;
      const count = settingsFor(pane).filter(isOwn).length;
      setHidden(chip, count === 0);
      chip.textContent = t("service.easy.changed_count", "{{count}} changed", {
        count,
      });
    });
  };

  const moved = () =>
    fields.filter((field) => read(field) !== attr(field, "orig"));
  let submitting = false;
  const isDirty = () => !submitting && moved().length > 0;
  const refreshDirty = () => {
    if (dirtyBadge) dirtyBadge.classList.toggle("d-none", !isDirty());
  };

  const update = (field) => {
    // The same setting can sit in the steps of two templates: keep every copy equal.
    const value = read(field);
    (byKey.get(keyOf(field)) || []).forEach((other) => {
      if (other !== field && read(other) !== value) write(other, value);
    });
    (byKey.get(keyOf(field)) || []).forEach(refresh);
    const input = inputOf(field);
    if (input && input.type !== "checkbox") {
      input.setAttribute("aria-invalid", String(!validOf(field)));
    }
    refreshChips();
    refreshDirty();
  };

  root.addEventListener("input", (event) => {
    const field =
      event.target.closest && event.target.closest("[data-svce-field]");
    if (field && event.target.matches("[data-svce-input]")) update(field);
  });
  root.addEventListener("change", (event) => {
    const field =
      event.target.closest && event.target.closest("[data-svce-field]");
    if (field && event.target.matches("[data-svce-input]")) {
      tidyList(field);
      update(field);
    }
  });

  root.addEventListener("click", (event) => {
    const reset =
      event.target.closest && event.target.closest("[data-svce-reset]");
    if (reset && !reset.disabled) {
      const field = reset.closest("[data-svce-field]");
      write(field, attr(field, "base"));
      update(field);
      const input = inputOf(field);
      if (input) input.focus();
      announce(
        t(
          "service.easy.reset_done",
          "{{setting}} is back to the template value.",
          { setting: keyOf(field) },
        ),
      );
    }
  });

  // ------------------------------------------------------------------ template picker and steps
  let current = { ti: 0, si: 0 };
  const paneOf = (ti, si) =>
    root.querySelector(`[data-svce-pane="${ti}:${si}"]`);
  const stepCount = (ti) =>
    root.querySelectorAll(`[data-svce-pane^="${ti}:"]`).length;

  const show = (ti, si, focusTitle) => {
    const target = paneOf(ti, si);
    if (!target) return;
    panes.forEach((pane) => setHidden(pane, pane !== target));
    lists.forEach((list) => setHidden(list, attr(list, "nav") !== String(ti)));
    root
      .querySelectorAll(`[data-svce-nav="${ti}"] [data-svce-step]`)
      .forEach((button) => {
        const on = attr(button, "step") === String(si);
        button.classList.toggle("active", on);
        if (on) button.setAttribute("aria-current", "step");
        else button.removeAttribute("aria-current");
      });
    current = { ti, si };
    if (picker && picker.value !== String(ti)) picker.value = String(ti);
    const title = target.querySelector(".svce-head-title");
    if (title) {
      if (focusTitle) {
        title.setAttribute("tabindex", "-1");
        title.focus();
      }
      announce(
        t(
          "service.easy.step_announce",
          "Step {{current}} of {{total}}: {{title}}",
          {
            current: si + 1,
            total: stepCount(ti),
            title: title.textContent.trim(),
          },
        ),
      );
    }
  };

  root.addEventListener("click", (event) => {
    const step =
      event.target.closest && event.target.closest("[data-svce-step]");
    if (step) {
      show(current.ti, Number(attr(step, "step")), false);
      return;
    }
    const go = event.target.closest && event.target.closest("[data-svce-go]");
    if (go && !go.disabled) show(current.ti, Number(attr(go, "go")), true);
  });

  if (picker) {
    picker.addEventListener("change", () =>
      show(Number(picker.value), 0, false),
    );
  }

  // ------------------------------------------------------------------ save
  // Only the settings that moved are posted, once each. The first one the browser refuses stops the save and
  // is brought on screen: the form has no native validation (`novalidate`) because a refused control in a
  // hidden step could not be focused and the click would do nothing.
  form.addEventListener("submit", (event) => {
    const changed = moved();
    const refused = changed.find((field) => !validOf(field));
    if (refused) {
      event.preventDefault();
      const pane = refused.closest("[data-svce-pane]");
      const [ti, si] = attr(pane, "pane").split(":").map(Number);
      show(ti, si, false);
      const input = inputOf(refused);
      input.setAttribute("aria-invalid", "true");
      if (typeof input.reportValidity === "function") input.reportValidity();
      input.focus();
      announce(
        t(
          "service.easy.invalid",
          "{{setting}} has a value the setting does not accept.",
          { setting: keyOf(refused) },
        ),
      );
      return;
    }
    form.querySelectorAll("[data-svce-post]").forEach((node) => node.remove());
    const posted = new Set();
    changed.forEach((field) => {
      const key = keyOf(field);
      if (posted.has(key)) return;
      posted.add(key);
      const hidden = document.createElement("input");
      hidden.type = "hidden";
      hidden.name = key;
      hidden.value = read(field);
      hidden.setAttribute("data-svce-post", "");
      form.appendChild(hidden);
    });
    // Fires before `beforeunload`, so a Save never warns.
    submitting = true;
  });

  // ------------------------------------------------------------------ unsaved-edit guard
  // The mode pills are links: leaving for Compose or Raw drops what was typed. BWLeaveGuard owns the native
  // `beforeunload` and the in-app "Leave without saving?" modal (components/leave-guard.js).
  if (window.BWLeaveGuard) {
    window.BWLeaveGuard.create({ isDirty });
  } else {
    window.addEventListener("beforeunload", (event) => {
      if (!isDirty()) return;
      event.preventDefault();
      event.returnValue = "";
    });
  }

  fields.forEach(refresh);
  refreshChips();
})();
