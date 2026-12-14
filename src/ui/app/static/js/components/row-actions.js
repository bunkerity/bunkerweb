/* Row actions: at most two buttons plus a "⋯" menu.
 *
 * In every DataTables row with three or more actions, the first two that are neither destructive
 * nor an on/off toggle stay visible; the others move into the row's "⋯" menu, destructive ones
 * last. The moved controls stay in the row, hidden, and the menu item clicks them (or follows the
 * same link), so the dialogs and handlers each page binds to them are unchanged. Disabled controls
 * become disabled menu items carrying the reason their wrapper's tooltip gave.
 *
 * Loaded by dataTableInit.js. Rows that build their own menu (a Bootstrap dropdown) are left alone.
 */
(function () {
  if (window.bwRowActions) return;

  const translate = (key, fallback) =>
    typeof t === "function" ? t(key, fallback) : fallback;
  const DANGER =
    ".danger, [class*='delete-'], [class*='remove-'], [class*='unban']";
  const TOGGLE = "[class*='enable-'], [class*='disable-'], [class*='toggle-']";
  const CONTROL = ":is(a,button):is(.icon-btn,.btn)";

  // Each direct child of `.row-actions` is one slot: the control itself, or a tooltip wrapper
  // (used on disabled controls, which cannot show a tooltip of their own) around it.
  const controlOf = (slot) =>
    slot.matches(CONTROL) ? slot : slot.querySelector(CONTROL);

  const labelOf = (control, slot) =>
    (
      control.getAttribute("data-bs-original-title") ||
      control.getAttribute("aria-label") ||
      control.getAttribute("title") ||
      (slot !== control && slot.getAttribute("data-bs-original-title")) ||
      ""
    ).trim();

  const isDisabled = (control) =>
    control.classList.contains("disabled") ||
    control.hasAttribute("disabled") ||
    control.getAttribute("aria-disabled") === "true";

  function buildItem(slot) {
    const control = controlOf(slot);
    const li = document.createElement("li");
    const disabled = isDisabled(control);
    const danger = control.matches(DANGER);
    const isLink = control.tagName === "A" && control.getAttribute("href");
    const item = document.createElement(isLink && !disabled ? "a" : "button");
    item.className = `dropdown-item bw-ra-item${danger ? " text-danger" : ""}`;
    if (item.tagName === "A") {
      item.href = control.getAttribute("href");
      ["target", "rel", "download"].forEach((name) => {
        if (control.hasAttribute(name))
          item.setAttribute(name, control.getAttribute(name));
      });
    } else {
      item.type = "button";
      if (disabled) {
        item.disabled = true;
        item.setAttribute("aria-disabled", "true");
      } else {
        item.addEventListener("click", () => control.click());
      }
    }
    // A disabled control's wrapper says why ("Disabled by readonly"): keep that as the item's hint.
    const reason =
      disabled && slot !== control
        ? slot.getAttribute("data-bs-original-title")
        : "";
    if (reason) li.title = reason;
    const icon = control.querySelector(".bx");
    if (icon) {
      const clone = icon.cloneNode();
      clone.setAttribute("aria-hidden", "true");
      clone.classList.add("me-2");
      item.append(clone);
    }
    item.append(document.createTextNode(labelOf(control, slot)));
    li.append(item);
    return { li, danger };
  }

  function compact(group) {
    if (group.dataset.raDone !== undefined) return;
    group.dataset.raDone = "";
    if (group.querySelector("[data-bs-toggle='dropdown'], .dropdown")) return;
    const slots = Array.from(group.children).filter(
      (slot) => !slot.hidden && controlOf(slot),
    );
    if (slots.length < 3) return;
    const kept = slots
      .filter((slot) => !controlOf(slot).matches(`${DANGER}, ${TOGGLE}`))
      .slice(0, 2);
    const moved = slots.filter((slot) => !kept.includes(slot));
    // A menu holding a single action is no menu: keep that action as a button.
    if (moved.length < 2) return;
    moved.forEach((slot) => {
      slot.dataset.raHidden = "";
    });

    const label = translate("table_system.more_actions", "More actions");
    const wrap = document.createElement("div");
    wrap.className = "dropdown bw-ra-more";
    const toggle = document.createElement("button");
    toggle.type = "button";
    toggle.className = "icon-btn row-more";
    toggle.setAttribute("data-bs-toggle", "dropdown");
    toggle.setAttribute("aria-expanded", "false");
    toggle.setAttribute("aria-haspopup", "menu");
    toggle.setAttribute("aria-label", label);
    toggle.title = label;
    toggle.innerHTML =
      '<i class="bx bx-dots-horizontal-rounded" aria-hidden="true"></i>';
    const menu = document.createElement("ul");
    menu.className = "dropdown-menu dropdown-menu-end bw-ra-menu";
    wrap.append(toggle, menu);
    group.append(wrap);

    // Rebuilt on every open, so a label or a disabled state that changed since is current.
    wrap.addEventListener("show.bs.dropdown", () => {
      const items = moved.map(buildItem);
      const safe = items.filter((item) => !item.danger);
      const risky = items.filter((item) => item.danger);
      const children = safe.map((item) => item.li);
      if (safe.length && risky.length) {
        const divider = document.createElement("li");
        divider.innerHTML = '<hr class="dropdown-divider" />';
        children.push(divider);
      }
      risky.forEach((item) => children.push(item.li));
      menu.replaceChildren(...children);
    });
    if (typeof bootstrap !== "undefined" && bootstrap.Dropdown) {
      // Fixed positioning: the table scrolls inside its own box, which would clip the menu.
      bootstrap.Dropdown.getOrCreateInstance(toggle, {
        popperConfig: (config) => ({ ...config, strategy: "fixed" }),
      });
    }
  }

  function scan(root) {
    (root || document)
      .querySelectorAll(".dataTable .row-actions")
      .forEach(compact);
  }

  let timer = 0;
  const kick = () => {
    clearTimeout(timer);
    timer = setTimeout(() => scan(document), 60);
  };
  const start = () => {
    new MutationObserver(kick).observe(document.body, {
      childList: true,
      subtree: true,
    });
    kick();
  };
  if (document.body) start();
  else document.addEventListener("DOMContentLoaded", start);

  window.bwRowActions = scan;
})();
