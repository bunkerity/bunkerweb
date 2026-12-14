/**
 * Main
 */

"use strict";

let menu, animate;

window.bwPrefersReducedMotion = () =>
  window.matchMedia?.("(prefers-reduced-motion: reduce)").matches ?? false;

if (window.bwPrefersReducedMotion()) {
  document.querySelectorAll("lottie-player[autoplay]").forEach((player) => {
    player.removeAttribute("autoplay");
  });
}

/* bw-shell-tokens:begin */
// Shell tokens from the design: charts that animate once per visit, tab panels that rise when they are
// first revealed (the CSS is `.bw-panel-enter` in overrides/main.css), and a 12 px floor under text.
(function () {
  "use strict";
  const reduced = () =>
    window.matchMedia?.("(prefers-reduced-motion: reduce)").matches ?? false;
  const shown = (el) =>
    !!el &&
    el.clientWidth !== 0 &&
    (!el.getClientRects || el.getClientRects().length > 0);

  // ApexCharts is loaded by the page after this file, so wrap it when it is assigned. A chart plays its
  // entrance on its first visible draw only: a host drawn again (range change, tab revisit) and every
  // later redraw stay still, and a chart built inside a hidden panel plays when the panel is revealed.
  const seen = new Set();
  const waiting = [];
  const still = (chart) => {
    try {
      chart.w.config.chart.animations.enabled = false;
    } catch (e) {}
    try {
      chart.opts.chart.animations = {
        ...chart.opts.chart.animations,
        enabled: false,
      };
    } catch (e) {}
  };
  const settle = (chart) => setTimeout(() => still(chart), 1500);
  const tune = (el, opts) => {
    const chart = (opts.chart = opts.chart || {});
    const hold = (state) => {
      chart.animations = { ...chart.animations, enabled: false };
      return state;
    };
    if (reduced() || (el && el.id && seen.has(el.id))) return hold("still");
    if (!shown(el)) return hold("hidden");
    if (el.id) seen.add(el.id);
    return "play";
  };
  const once = (Chart) => {
    if (typeof Chart !== "function" || Chart.__bwOnce) return Chart;
    class Once extends Chart {
      constructor(el, opts) {
        const state = opts ? tune(el, opts) : "play";
        super(el, opts);
        if (state === "play") settle(this);
        else if (state === "hidden") waiting.push(this);
      }
    }
    Once.__bwOnce = true;
    return Once;
  };
  const reveal = (root) => {
    waiting.slice().forEach((chart) => {
      if (!chart.el || !root.contains(chart.el) || !shown(chart.el)) return;
      waiting.splice(waiting.indexOf(chart), 1);
      if (chart.el.id) seen.add(chart.el.id);
      try {
        chart.updateOptions(
          { chart: { animations: { enabled: true, speed: 650 } } },
          true,
          true,
        );
      } catch (e) {}
      settle(chart);
    });
  };
  let current = once(window.ApexCharts);
  try {
    Object.defineProperty(window, "ApexCharts", {
      configurable: true,
      enumerable: true,
      get: () => current,
      set: (value) => {
        current = once(value);
      },
    });
  } catch (e) {}

  window.bwPanelEnter = (el) => {
    if (reduced() || !el || !el.isConnected || el.__bwRevealed) return;
    el.__bwRevealed = true;
    setTimeout(() => reveal(el), 30);
    el.classList.remove("bw-panel-enter");
    void el.offsetWidth;
    el.classList.add("bw-panel-enter");
    clearTimeout(el.__bwPe);
    el.__bwPe = setTimeout(() => el.classList.remove("bw-panel-enter"), 1400);
  };
  const PANEL = '[role="tabpanel"], .tab-pane';
  const watchPanels = () => {
    const root = document.querySelector(".bw-content");
    if (!root || root.__bwPw || typeof MutationObserver !== "function") return;
    root.__bwPw = true;
    new MutationObserver((records) =>
      records.forEach((m) => {
        const el = m.target;
        if (!el.matches || !el.matches(PANEL)) return;
        const before = m.oldValue || "";
        if (m.attributeName === "hidden") {
          if (!el.hidden) window.bwPanelEnter(el);
        } else if (
          (el.classList.contains("active") && !/\bactive\b/.test(before)) ||
          (!el.classList.contains("d-none") && /\bd-none\b/.test(before))
        ) {
          window.bwPanelEnter(el);
        }
      }),
    ).observe(root, {
      subtree: true,
      attributes: true,
      attributeFilter: ["hidden", "class"],
      attributeOldValue: true,
    });
  };
  document.readyState === "loading"
    ? document.addEventListener("DOMContentLoaded", watchPanels)
    : watchPanels();

  // Minimum text size (<html data-min-text="12">, set in base.html). Rather than measure every element,
  // read the stylesheets once: each rule that sets a font-size under 12 px is repeated with 12 px in a
  // constructed sheet that comes after them (so it also covers plugin and page sheets, and the rtl twins).
  // Relative sizes (em, %, keywords) and sizes set inline or by a script are left to their own rule.
  const px = (value) => {
    const m = /^\s*([\d.]+)(px|rem|pt)\s*$/.exec(value || "");
    return m ? Number(m[1]) * { px: 1, rem: 16, pt: 4 / 3 }[m[2]] : null;
  };
  const collect = (rules) => {
    let out = "";
    for (const r of Array.from(rules)) {
      if (r.type === 1) {
        const size = px(r.style.getPropertyValue("font-size"));
        if (size !== null && size < 12) {
          const important = r.style.getPropertyPriority("font-size")
            ? "!important"
            : "";
          out += `${r.selectorText}{font-size:12px${important}}`;
        }
      } else if (r.cssRules && r.cssRules.length) {
        const inner = collect(r.cssRules);
        if (inner)
          out += `${r.cssText.slice(0, r.cssText.indexOf("{")).trim()}{${inner}}`;
      }
    }
    return out;
  };
  const read = new WeakSet();
  let floor = "";
  let sheet = null;
  window.bwRaiseMinText = () => {
    if (
      document.documentElement.getAttribute("data-min-text") !== "12" ||
      !window.CSSStyleSheet ||
      !("adoptedStyleSheets" in document)
    )
      return;
    Array.from(document.styleSheets).forEach((s) => {
      if (read.has(s)) return;
      let rules;
      try {
        rules = s.cssRules;
      } catch (e) {
        return; // a sheet from another origin cannot be read
      }
      if (!rules) return; // still loading: the load handler comes back for it
      read.add(s);
      floor += collect(rules);
    });
    if (!floor) return;
    if (!sheet) {
      sheet = new window.CSSStyleSheet();
      document.adoptedStyleSheets = [...document.adoptedStyleSheets, sheet];
    }
    sheet.replaceSync(floor);
  };
  window.bwRaiseMinText();
  window.addEventListener("load", window.bwRaiseMinText);
})();
/* bw-shell-tokens:end */

(function () {
  // Initialize menu
  //-----------------

  let layoutMenuEl = document.querySelectorAll("#layout-menu");
  layoutMenuEl.forEach(function (element) {
    menu = new Menu(element, {
      orientation: "vertical",
      closeChildren: false,
    });
    // Change parameter to true if you want scroll animation
    window.Helpers.scrollToActive((animate = false));
    window.Helpers.mainMenu = menu;
  });

  // Initialize menu togglers and bind click on each
  let menuToggler = document.querySelectorAll(".layout-menu-toggle");
  menuToggler.forEach((item) => {
    item.addEventListener("click", (event) => {
      event.preventDefault();
      window.Helpers.toggleCollapsed();
    });
  });

  const syncMenuToggles = () => {
    const expanded = !window.Helpers.isCollapsed();
    document.querySelectorAll("button.layout-menu-toggle").forEach((toggle) => {
      toggle.setAttribute("aria-expanded", String(expanded));
      const desktopIcon = toggle.querySelector(
        ".bx-chevrons-left, .bx-chevrons-right",
      );
      if (desktopIcon) {
        desktopIcon.classList.toggle("bx-chevrons-left", expanded);
        desktopIcon.classList.toggle("bx-chevrons-right", !expanded);
      }
    });
  };
  window.Helpers.on("toggle.adminShell", syncMenuToggles);
  syncMenuToggles();

  // Display menu toggle (layout-menu-toggle) on hover with delay
  let delay = function (elem, callback) {
    let timeout = null;
    elem.onmouseenter = function () {
      // Set timeout to be a timer which will invoke callback after 300ms (not for small screen)
      if (!Helpers.isSmallScreen()) {
        timeout = setTimeout(callback, 300);
      } else {
        timeout = setTimeout(callback, 0);
      }
    };

    elem.onmouseleave = function () {
      // Clear any timers set to timeout
      document.querySelector(".layout-menu-toggle").classList.remove("d-block");
      clearTimeout(timeout);
    };
  };
  if (document.getElementById("layout-menu")) {
    delay(document.getElementById("layout-menu"), function () {
      // not for small screen
      if (!Helpers.isSmallScreen()) {
        document.querySelector(".layout-menu-toggle").classList.add("d-block");
      }
    });
  }

  // Display in main menu when menu scrolls
  let menuInnerContainer = document.getElementsByClassName("menu-inner"),
    menuInnerShadow = document.getElementsByClassName("menu-inner-shadow")[0];
  if (menuInnerContainer.length > 0 && menuInnerShadow) {
    menuInnerContainer[0].addEventListener("ps-scroll-y", function () {
      if (this.querySelector(".ps__thumb-y").offsetTop) {
        menuInnerShadow.style.display = "block";
      } else {
        menuInnerShadow.style.display = "none";
      }
    });
  }

  // Init helpers & misc
  // --------------------

  // Init BS Tooltip
  const tooltipTriggerList = [].slice.call(
    document.querySelectorAll('[data-bs-toggle="tooltip"]'),
  );
  tooltipTriggerList.map(function (tooltipTriggerEl) {
    return new bootstrap.Tooltip(tooltipTriggerEl);
  });

  // Accordion active class
  const accordionActiveFunction = function (e) {
    if (e.type == "show.bs.collapse" || e.type == "show.bs.collapse") {
      e.target.closest(".accordion-item").classList.add("active");
    } else {
      e.target.closest(".accordion-item").classList.remove("active");
    }
  };

  const accordionTriggerList = [].slice.call(
    document.querySelectorAll(".accordion"),
  );
  const accordionList = accordionTriggerList.map(function (accordionTriggerEl) {
    accordionTriggerEl.addEventListener(
      "show.bs.collapse",
      accordionActiveFunction,
    );
    accordionTriggerEl.addEventListener(
      "hide.bs.collapse",
      accordionActiveFunction,
    );
  });

  // Auto update layout based on screen size
  window.Helpers.setAutoUpdate(true);

  // Toggle Password Visibility
  window.Helpers.initPasswordToggle();

  // Speech To Text
  window.Helpers.initSpeechToText();

  // Manage menu expanded/collapsed with templateCustomizer & local storage
  //------------------------------------------------------------------

  // If current layout is horizontal OR current window screen is small (overlay menu) than return from here
  if (window.Helpers.isSmallScreen()) {
    return;
  }

  // If current layout is vertical and current window screen is > small

  // Keep the design-system default: expanded on desktop.
  window.Helpers.setCollapsed(false, false);
  syncMenuToggles();
})();

/**
 * Custom
 */

$(document).ready(function () {
  // Generic Copy to Clipboard with Tooltip
  $(".copy-to-clipboard").on("click", function () {
    const input = $(this).closest(".input-group").find("input")[0];

    // Use the Clipboard API
    navigator.clipboard
      .writeText(input.value)
      .then(() => {
        // Show tooltip
        const button = $(this);
        button.attr("data-bs-original-title", "Copied!").tooltip("show");

        // Hide tooltip after 2 seconds
        setTimeout(() => {
          button.tooltip("hide").attr("data-bs-original-title", "");
        }, 2000);
      })
      .catch((err) => {
        console.error("Failed to copy text: ", err);
      });
  });

  $("#pluginsCollapse").on("shown.bs.collapse", function () {
    $('[data-bs-target="#pluginsCollapse"] .chevron-icon')
      .addClass("chevron-rotate")
      .removeClass("chevron-rotate-back");
  });

  $("#pluginsCollapse").on("hidden.bs.collapse", function () {
    $('[data-bs-target="#pluginsCollapse"] .chevron-icon')
      .removeClass("chevron-rotate")
      .addClass("chevron-rotate-back");
  });

  $("#extraPagesCollapse").on("shown.bs.collapse", function () {
    $('[data-bs-target="#extraPagesCollapse"] .chevron-icon')
      .addClass("chevron-rotate")
      .removeClass("chevron-rotate-back");
  });

  $("#extraPagesCollapse").on("hidden.bs.collapse", function () {
    $('[data-bs-target="#extraPagesCollapse"] .chevron-icon')
      .removeClass("chevron-rotate")
      .addClass("chevron-rotate-back");
  });

  $(".toast-datetime").each(function () {
    const isoDateStr = $(this).text().trim();

    // Parse the ISO format date string
    const date = new Date(isoDateStr);

    // Check if the date is valid
    if (!isNaN(date)) {
      // Local date and time, in the shared format (utils.js)
      $(this).text(bwFormatDateTime(date));
    } else {
      // Handle invalid date
      console.error(`Invalid date string: ${isoDateStr}`);
      $(this).text(t("validation.invalid_date", "Invalid date"));
    }
  });
});

/**
 * Global search (Ctrl K): pages, plugins and services.
 *
 * Pages come from the sidebar links, plugins from the list navbar.html embeds (the shell already
 * has it), services from one request to /search/services, made the first time the field is
 * focused and cached for the life of the page. A page that never opens the search makes no call.
 * Listbox pattern: DOM focus stays in the input, aria-activedescendant names the active option.
 */
(function () {
  const input = document.getElementById("admin-nav-search");
  const list = document.getElementById("admin-nav-search-results");
  if (!input || !list) return;

  const status = document.getElementById("admin-nav-search-status");
  const wrap = document.getElementById("admin-nav-search-wrap");
  const kbd = document.getElementById("admin-nav-search-kbd");
  const appRoot = document.body.getAttribute("data-app-root") || "";
  const KIND_ICON = {
    page: "bx-file",
    plugin: "bx-plug",
    service: "bx-server",
  };
  const KIND_ORDER = { page: 0, plugin: 1, service: 2 };
  const MAX_RESULTS = 10;

  if (kbd && /Mac|iPhone|iPad/.test(navigator.platform || "")) {
    kbd.textContent = `${String.fromCharCode(0x2318)} K`;
  }

  let services = null;
  let servicesRequested = false;
  let results = [];
  let active = -1;

  const pageEntries = () => {
    const seen = new Set();
    return Array.from(
      document.querySelectorAll(
        "#layout-menu a.menu-link[href]:not(#menu-insights-list a)",
      ),
    )
      .map((link) => ({
        kind: "page",
        label: link.textContent.trim().replace(/\s+/g, " "),
        url: link.getAttribute("href"),
      }))
      .filter(
        (entry) =>
          entry.label &&
          entry.url &&
          !entry.url.startsWith("#") &&
          !/^https?:/.test(entry.url) &&
          !seen.has(entry.url) &&
          seen.add(entry.url),
      );
  };

  const pluginEntries = () => {
    try {
      return JSON.parse(
        document.getElementById("admin-nav-search-plugins")?.value || "[]",
      ).map((plugin) => ({
        kind: "plugin",
        label: plugin.name || plugin.id,
        id: plugin.id,
        url: plugin.url,
      }));
    } catch (e) {
      return [];
    }
  };

  const serviceEntries = () => {
    const base = (input.getAttribute("data-services-url") || "").replace(
      /\/+$/,
      "",
    );
    return (services || []).map((service) => ({
      kind: "service",
      label: service.id,
      url: `${base}/${encodeURIComponent(service.id)}`,
    }));
  };

  function loadServices() {
    if (servicesRequested) return;
    servicesRequested = true;
    fetch(`${appRoot}/search/services`, {
      credentials: "same-origin",
      headers: { "X-Requested-With": "XMLHttpRequest" },
    })
      .then((response) => {
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        return response.json();
      })
      .then((data) => {
        services = data.services || [];
        if (input.value.trim() && !list.hidden) render();
      })
      .catch((error) => {
        servicesRequested = false;
        console.warn(error);
      });
  }

  const escapeHtml = (text) =>
    String(text).replace(
      /[&<>"']/g,
      (c) =>
        ({
          "&": "&amp;",
          "<": "&lt;",
          ">": "&gt;",
          '"': "&quot;",
          "'": "&#39;",
        })[c],
    );

  const highlight = (label, query) => {
    const index = label.toLowerCase().indexOf(query);
    if (index < 0) return escapeHtml(label);
    return (
      escapeHtml(label.slice(0, index)) +
      "<mark>" +
      escapeHtml(label.slice(index, index + query.length)) +
      "</mark>" +
      escapeHtml(label.slice(index + query.length))
    );
  };

  function close() {
    list.hidden = true;
    input.setAttribute("aria-expanded", "false");
    input.removeAttribute("aria-activedescendant");
  }

  function setActive(index) {
    if (!results.length) return;
    active = (index + results.length) % results.length;
    list.querySelectorAll(".gs-opt").forEach((option, i) => {
      option.classList.toggle("is-active", i === active);
      option.setAttribute("aria-selected", String(i === active));
    });
    input.setAttribute(
      "aria-activedescendant",
      `admin-nav-search-opt-${active}`,
    );
    list
      .querySelector(`#admin-nav-search-opt-${active}`)
      ?.scrollIntoView({ block: "nearest" });
  }

  function render() {
    const raw = input.value.trim();
    const query = raw.toLowerCase();
    if (!query) {
      close();
      return;
    }
    results = [...pageEntries(), ...pluginEntries(), ...serviceEntries()]
      .map((entry) => ({
        entry,
        at: Math.min(
          ...[entry.label, entry.id]
            .filter(Boolean)
            .map((text) => String(text).toLowerCase().indexOf(query))
            .map((i) => (i < 0 ? Infinity : i)),
        ),
      }))
      .filter(({ at }) => at !== Infinity)
      .sort(
        (a, b) =>
          a.at - b.at ||
          KIND_ORDER[a.entry.kind] - KIND_ORDER[b.entry.kind] ||
          a.entry.label.localeCompare(b.entry.label),
      )
      .slice(0, MAX_RESULTS)
      .map(({ entry }) => entry);
    active = results.length ? 0 : -1;

    list.replaceChildren();
    if (results.length) {
      results.forEach((entry, i) => {
        const option = document.createElement("li");
        option.id = `admin-nav-search-opt-${i}`;
        option.className = `gs-opt${i === active ? " is-active" : ""}`;
        option.setAttribute("role", "option");
        option.setAttribute("aria-selected", String(i === active));
        option.dataset.index = String(i);
        option.innerHTML =
          `<i class="bx ${KIND_ICON[entry.kind]}" aria-hidden="true"></i>` +
          `<span class="gs-l">${highlight(entry.label, query)}</span>` +
          `<span class="gs-k">${escapeHtml(t(`shell.search.kind_${entry.kind}`))}</span>`;
        list.append(option);
      });
    } else {
      const empty = document.createElement("li");
      empty.className = "gs-empty";
      empty.setAttribute("role", "presentation");
      empty.textContent =
        typeof i18next === "undefined"
          ? "No items found."
          : i18next.t("status.no_search_results", {
              defaultValue: "No items found.",
            });
      list.append(empty);
    }
    list.hidden = false;
    input.setAttribute("aria-expanded", "true");
    if (active >= 0) {
      input.setAttribute(
        "aria-activedescendant",
        `admin-nav-search-opt-${active}`,
      );
    } else {
      input.removeAttribute("aria-activedescendant");
    }
    if (status) {
      status.textContent = results.length
        ? t("shell.search.status_results", {
            count: results.length,
            interpolation: { escapeValue: false },
          })
        : servicesRequested && services === null
          ? t("shell.search.loading_services")
          : t("shell.search.no_match", {
              query: raw,
              interpolation: { escapeValue: false },
            });
    }
  }

  const go = (index) => {
    const entry = results[index];
    if (!entry) return;
    close();
    window.location.assign(entry.url);
  };

  input.addEventListener("input", render);
  input.addEventListener("focus", () => {
    loadServices();
    if (input.value.trim()) render();
  });
  input.addEventListener("keydown", (event) => {
    if (event.key === "ArrowDown") {
      event.preventDefault();
      if (list.hidden) render();
      else setActive(active + 1);
    } else if (event.key === "ArrowUp") {
      event.preventDefault();
      setActive(active - 1);
    } else if (event.key === "Enter" && !list.hidden && active >= 0) {
      event.preventDefault();
      go(active);
    } else if (event.key === "Escape") {
      if (!list.hidden) {
        event.preventDefault();
        close();
      } else {
        // Second Escape: empty and leave the field (on a phone this folds it back to its icon).
        input.value = "";
        input.blur();
      }
    }
  });
  // Keep focus in the input while an option is pressed.
  list.addEventListener("mousedown", (event) => event.preventDefault());
  list.addEventListener("click", (event) => {
    const option = event.target.closest(".gs-opt");
    if (option) go(Number(option.dataset.index));
  });
  document.addEventListener("click", (event) => {
    if (!wrap.contains(event.target)) close();
  });
  document.addEventListener("keydown", (event) => {
    if (
      (event.key === "k" || event.key === "K") &&
      (event.ctrlKey || event.metaKey) &&
      !event.target.closest?.(".ace_editor")
    ) {
      event.preventDefault();
      input.focus();
      input.select();
    }
  });
})();

/**
 * Sidebar parents (Plugins, Plugin insights): open state is remembered per browser, and the
 * insights list filters as you type. Bootstrap's collapse plugin does the toggling.
 */
(function () {
  const storageKey = (name) => `bw-menu-open-${name}`;

  document.querySelectorAll("[data-menu-parent]").forEach((parent) => {
    const name = parent.getAttribute("data-menu-parent");
    const panel = parent.querySelector(".menu-subitems");
    const toggle = parent.querySelector(".menu-parent-toggle");
    if (!panel || !toggle) return;

    let stored = null;
    try {
      stored = localStorage.getItem(storageKey(name));
    } catch (e) {
      // Storage unavailable (private mode): keep the rendered state.
    }
    // The page the user is on keeps its parent open whatever was stored.
    if (stored !== null && !parent.classList.contains("has-active-child")) {
      const open = stored === "1";
      panel.classList.toggle("show", open);
      parent.classList.toggle("is-open", open);
      toggle.classList.toggle("collapsed", !open);
      toggle.setAttribute("aria-expanded", String(open));
    }

    const remember = (open) => {
      parent.classList.toggle("is-open", open);
      try {
        localStorage.setItem(storageKey(name), open ? "1" : "0");
      } catch (e) {
        // Storage unavailable (private mode): non-fatal.
      }
    };
    // The sidebar scrolls inside a PerfectScrollbar: it must re-measure when a parent opens or closes.
    const remeasure = () => window.Helpers?.menuPsScroll?.update();
    panel.addEventListener("shown.bs.collapse", () => {
      remember(true);
      remeasure();
    });
    panel.addEventListener("hidden.bs.collapse", () => {
      remember(false);
      remeasure();
    });
  });

  const filter = document.getElementById("menu-insights-filter");
  const items = document.querySelectorAll(
    "#menu-insights-list > li[data-label]",
  );
  const empty = document.getElementById("menu-insights-empty");
  if (filter) {
    filter.addEventListener("input", () => {
      const query = filter.value.trim().toLowerCase();
      let shown = 0;
      items.forEach((item) => {
        const match = !query || item.dataset.label.includes(query);
        item.hidden = !match;
        if (match) shown += 1;
      });
      if (empty) empty.hidden = shown > 0;
    });
  }

  // The skip link lands on <main>, which is not focusable by default.
  document.querySelector(".skip-link")?.addEventListener("click", () => {
    document.getElementById("main")?.focus({ preventScroll: false });
  });

  // Breadcrumb root = the sidebar group the current page sits in (a page template may name
  // another group, e.g. a plugin page reached from the insights list). Only a root crumb that
  // is itself a group name is replaced.
  const crumbRoot = document.querySelector(
    ".bw-page-head-crumbs > :first-child",
  );
  const activeItem = document.querySelector(
    "#layout-menu .menu-inner > .menu-item.active, #layout-menu .menu-subitem.active",
  );
  if (crumbRoot && activeItem) {
    const groups = Array.from(
      document.querySelectorAll("#layout-menu .menu-header-text"),
      (el) => el.textContent.trim(),
    );
    let row = activeItem.closest(".menu-inner > li");
    while (row && !row.classList.contains("menu-header")) {
      row = row.previousElementSibling;
    }
    const group = row?.textContent.trim();
    if (group && groups.includes(crumbRoot.textContent.trim())) {
      crumbRoot.textContent = group;
    }
  }
})();

/**
 * Floating tooltip for any [data-ftip] element (topbar buttons first): drawn on <body> with fixed
 * positioning so no clipped parent cuts it, shown on hover and keyboard focus, hidden on Escape,
 * click and scroll. The element keeps its own aria-label; the tip only repeats it visually.
 */
(function () {
  let tip = null;
  let owner = null;

  function hide() {
    tip?.remove();
    tip = null;
    owner = null;
  }

  function show(el) {
    const text = el.getAttribute("data-ftip");
    if (!text || el.getAttribute("aria-expanded") === "true") return;
    hide();
    owner = el;
    tip = document.createElement("div");
    tip.className = "bw-float-tip";
    tip.setAttribute("role", "tooltip");
    tip.setAttribute("aria-hidden", "true");
    tip.textContent = text;
    document.body.append(tip);
    const r = el.getBoundingClientRect();
    const left = Math.min(
      Math.max(8, r.left + r.width / 2 - tip.offsetWidth / 2),
      window.innerWidth - tip.offsetWidth - 8,
    );
    tip.style.left = `${left}px`;
    tip.style.top = `${r.bottom + 8}px`;
  }

  document.addEventListener("mouseover", (event) => {
    const el = event.target.closest?.("[data-ftip]");
    if (el && el !== owner) show(el);
    else if (!el && owner) hide();
  });
  document.addEventListener("focusin", (event) => {
    const el = event.target.closest?.("[data-ftip]");
    if (el && el.matches(":focus-visible")) show(el);
    else hide();
  });
  document.addEventListener("click", hide, true);
  document.addEventListener("scroll", hide, true);
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape") hide();
  });
})();
