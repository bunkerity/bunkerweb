/* Per-user comfort preferences (#3820): dismiss a repeating notice, hide a Home card,
 * restore every hidden card.
 *
 * One delegated listener on `document`, so it also catches controls injected after load --
 * the MFA reminder is a toast built by the flash machinery, not server-rendered markup.
 * Every action reloads the page: the preferences are read server-side (session-cached in
 * main.py's before_request) and the affected blocks are rendered conditionally, so a reload
 * is what makes the change visible, and it is also what proves it persisted.
 */
(function () {
  // The app is not necessarily mounted at the domain root: the documented production
  // topology puts the UI on a subpath behind BunkerWeb (REVERSE_PROXY_URL +
  // X-Forwarded-Prefix -> SCRIPT_NAME). A root-absolute "/preferences/..." would leave the
  // app there and 404 in a way this file used to swallow whole. base.html stamps the mount
  // point on <body>; empty string at the root, so the URLs are unchanged in that case.
  const appRoot = document.body?.getAttribute("data-app-root") || "";

  function post(path, payload, done) {
    fetch(`${appRoot}${path}`, {
      method: "POST",
      credentials: "same-origin",
      headers: {
        "Content-Type": "application/json",
        "X-Requested-With": "XMLHttpRequest",
        "X-CSRFToken": document.getElementById("csrf_token")?.value || "",
      },
      body: JSON.stringify(payload),
    })
      .then((response) => {
        if (!response.ok) {
          // Say so. The previous silence is how a whole feature can be dead in a supported
          // deployment while every page still looks fine.
          console.warn(
            `Preference update ${appRoot}${path} failed: ${response.status}`,
          );
          return null;
        }
        return response.json();
      })
      .then((data) => {
        // `saved: false` is the read-only database saying so out loud; reloading would just
        // put the notice straight back, which is honest but looks like the click did nothing.
        // Say why in the console, like the other two failure branches -- a dead click with no
        // trace anywhere is the shape of bug this file already shipped once.
        if (!data) return;
        if (data.status === "success" && !data.saved) {
          console.warn(`Preference not saved: ${data.message}`);
          return;
        }
        if (data.status === "success" && data.saved) done();
      })
      .catch((error) => {
        console.warn(`Preference update ${appRoot}${path} failed:`, error);
      });
  }

  document.addEventListener("click", (event) => {
    const notice = event.target.closest("[data-dismiss-notice]");
    if (notice) {
      event.preventDefault();
      post(
        "/preferences/notice",
        { notice: notice.getAttribute("data-dismiss-notice") },
        () => window.location.reload(),
      );
      return;
    }

    const hide = event.target.closest("[data-hide-card]");
    if (hide) {
      event.preventDefault();
      post(
        "/preferences/home-cards",
        { card: hide.getAttribute("data-hide-card"), hidden: true },
        () => window.location.reload(),
      );
      return;
    }

    const restore = event.target.closest("[data-restore-cards]");
    if (restore) {
      event.preventDefault();
      post("/preferences/home-cards", { restore: true }, () =>
        window.location.reload(),
      );
    }
  });
})();

/* Look preferences: contrast and density.
 *
 * Per-browser, localStorage only (no server round trip, no DB column). base.html applies the
 * stored value to <html> before the stylesheets load, so the first paint is already right;
 * this file wires the two topbar toggles and keeps the attribute, the stored value and the
 * button state in step. Defaults: high contrast, compact density.
 *
 *   data-contrast = "high" | "standard"      key: bw-contrast
 *   data-density  = "compact" | "comfortable"  key: bw-density
 */
(function () {
  const PREFS = {
    contrast: { key: "bw-contrast", on: "high", off: "standard" },
    density: { key: "bw-density", on: "compact", off: "comfortable" },
  };

  function read(name) {
    const pref = PREFS[name];
    const value = document.documentElement.getAttribute(`data-${name}`);
    return value === pref.off ? pref.off : pref.on;
  }

  function reflect(name) {
    const isOn = read(name) === PREFS[name].on;
    document.querySelectorAll(`[data-bw-pref="${name}"]`).forEach((button) => {
      button.setAttribute("aria-pressed", String(isOn));
      button.classList.toggle("is-on", isOn);
      if (name === "density") {
        const icon = button.querySelector(".bx");
        if (icon) {
          icon.classList.toggle("bx-collapse-vertical", isOn);
          icon.classList.toggle("bx-expand-vertical", !isOn);
        }
      }
    });
  }

  function set(name, value) {
    const pref = PREFS[name];
    document.documentElement.setAttribute(`data-${name}`, value);
    try {
      localStorage.setItem(pref.key, value);
    } catch (e) {
      // Storage unavailable (private mode): the choice holds for this page only.
    }
    reflect(name);
    // Charts and editors that read computed colours can listen for this.
    document.dispatchEvent(
      new CustomEvent("bw:ui-preference", { detail: { name, value } }),
    );
  }

  window.bwUiPreferences = {
    get: read,
    set,
    toggle: (name) =>
      set(
        name,
        read(name) === PREFS[name].on ? PREFS[name].off : PREFS[name].on,
      ),
  };

  document.addEventListener("click", (event) => {
    const button = event.target.closest("[data-bw-pref]");
    if (!button) return;
    const name = button.getAttribute("data-bw-pref");
    if (PREFS[name]) window.bwUiPreferences.toggle(name);
  });

  Object.keys(PREFS).forEach(reflect);
})();

/* Display preferences, per user: how a country shows in a table (flag or ISO code) and which
 * theme the code editors and log viewers use (auto follows the page theme).
 *
 * The server holds the truth (`/preferences/ui`, the `ui_display` blob of the user). A copy sits
 * in localStorage only so the first paint of the next page already has the right attributes:
 * once the server answers, its value wins and replaces the copy. Everything else reads two
 * attributes on <html>:
 *
 *   data-cc-style = "flag" | "code"            (country-flag.js hides the other mark)
 *   data-editor   = "light" | "dark"           (resolved: "auto" is the page theme)
 *
 * The code editors are Ace instances created by page scripts that know nothing of this, so the
 * Ace theme is switched here, for every editor on the page, when the preference or the page
 * theme changes and when an editor appears.
 */
(function () {
  const appRoot = document.body?.getAttribute("data-app-root") || "";
  const root = document.documentElement;
  const CHOICES = {
    country_style: ["flag", "code"],
    editor_theme: ["auto", "light", "dark"],
  };
  const MIRROR = {
    country_style: "bw-cc-style",
    editor_theme: "bw-editor-theme",
  };
  const ACE_THEMES = { light: "cloud9_day", dark: "cloud9_night" };

  const state = {};
  Object.keys(CHOICES).forEach((name) => {
    let stored = null;
    try {
      stored = localStorage.getItem(MIRROR[name]);
    } catch (e) {
      // Storage unavailable (private mode): the server value still applies.
    }
    state[name] = CHOICES[name].includes(stored) ? stored : CHOICES[name][0];
  });

  function pageTheme() {
    return root.getAttribute("data-bs-theme") === "dark" ? "dark" : "light";
  }

  function editorMode() {
    return state.editor_theme === "auto" ? pageTheme() : state.editor_theme;
  }

  function reflect() {
    root.setAttribute("data-cc-style", state.country_style);
    root.setAttribute("data-editor", editorMode());
  }

  function remember(name) {
    try {
      localStorage.setItem(MIRROR[name], state[name]);
    } catch (e) {
      // See above.
    }
  }

  // --- Ace -----------------------------------------------------------------------------
  const loading = {};

  // The page preloads only the theme matching the page theme, and Ace cannot fetch the other one
  // itself (its script tag carries no nonce, so the CSP refuses it). Load it the way the page
  // loaded the first one: next to ace.js, with ace.js's own nonce.
  function loadAceTheme(mode) {
    const name = ACE_THEMES[mode];
    if (!loading[name]) {
      loading[name] = new Promise((resolve) => {
        const base = document.querySelector(
          'script[src*="ace/src-min/ace.js"]',
        );
        if (!base) return resolve(false);
        const script = document.createElement("script");
        script.src = base.src.replace(/ace\.js(\?.*)?$/, `theme-${name}.js`);
        script.nonce = base.nonce || base.getAttribute("nonce") || "";
        script.onload = () => resolve(true);
        script.onerror = () => resolve(false);
        document.head.appendChild(script);
      });
    }
    return loading[name];
  }

  function aceHasTheme(id) {
    try {
      return !!window.ace.require(id);
    } catch (e) {
      return false;
    }
  }

  function applyEditor(editor, mode) {
    const id = `ace/theme/${ACE_THEMES[mode]}`;
    if (editor.getTheme && editor.getTheme() === id) return;
    if (aceHasTheme(id)) {
      editor.setTheme(id);
    } else {
      loadAceTheme(mode).then((ok) => ok && editor.setTheme(id));
    }
  }

  // Editors this file has moved off the page's own choice. "auto" gives them back to it.
  const overridden = new WeakSet();

  function applyEditors() {
    if (!window.ace) return;
    const explicit = state.editor_theme !== "auto";
    Array.from(document.querySelectorAll(".ace_editor")).forEach((el) => {
      const editor = el.env && el.env.editor;
      if (!editor) return;
      if (explicit) {
        overridden.add(editor);
        applyEditor(editor, state.editor_theme);
      } else if (overridden.has(editor)) {
        overridden.delete(editor);
        applyEditor(editor, pageTheme());
      }
    });
  }

  let queued = false;
  function queueEditors() {
    if (queued) return;
    queued = true;
    requestAnimationFrame(() => {
      queued = false;
      applyEditors();
    });
  }

  // --- state ---------------------------------------------------------------------------
  function announce(name) {
    document.dispatchEvent(
      new CustomEvent("bw:ui-preference", {
        detail: { name, value: state[name] },
      }),
    );
  }

  function adopt(name, value) {
    if (!CHOICES[name] || !CHOICES[name].includes(value)) return false;
    if (state[name] === value) return false;
    state[name] = value;
    remember(name);
    reflect();
    if (name === "editor_theme") queueEditors();
    announce(name);
    return true;
  }

  function send(name, value) {
    return fetch(`${appRoot}/preferences/ui`, {
      method: "POST",
      credentials: "same-origin",
      headers: {
        "Content-Type": "application/json",
        "X-Requested-With": "XMLHttpRequest",
        "X-CSRFToken": document.getElementById("csrf_token")?.value || "",
      },
      body: JSON.stringify({ name, value }),
    }).then((response) => {
      if (!response.ok) throw new Error(`status ${response.status}`);
      return response.json();
    });
  }

  // Resolves to true when the server stored it. The page shows the choice at once either way;
  // a refusal puts the previous value back, so what is on screen is what the account holds.
  function set(name, value) {
    const previous = state[name];
    if (!adopt(name, value)) return Promise.resolve(true);
    return send(name, value)
      .then((data) => {
        if (data.status === "success" && data.saved) return true;
        console.warn(`Display preference not saved: ${data.message}`);
        adopt(name, previous);
        return false;
      })
      .catch((error) => {
        console.warn("Display preference update failed:", error);
        adopt(name, previous);
        return false;
      });
  }

  window.bwUiDisplay = {
    choices: CHOICES,
    get: (name) => state[name],
    set,
  };

  reflect();

  // The page theme can change without a reload (navbar toggle, OS in system mode): "auto" then
  // follows it, and the page script that re-themes its editors runs in the same tick.
  new MutationObserver(() => {
    reflect();
    setTimeout(queueEditors, 0);
  }).observe(root, { attributes: true, attributeFilter: ["data-bs-theme"] });

  // Editors appear after load (templates, raw editor, logs). Cheap when nothing is overridden.
  if (document.body) {
    new MutationObserver(() => {
      if (state.editor_theme !== "auto" || window.ace) queueEditors();
    }).observe(document.body, {
      childList: true,
      subtree: true,
      attributes: true,
      attributeFilter: ["class"],
    });
  }

  window.addEventListener("load", queueEditors);

  if (document.body?.getAttribute("data-authenticated") === "true") {
    fetch(`${appRoot}/preferences/ui`, {
      credentials: "same-origin",
      headers: { "X-Requested-With": "XMLHttpRequest" },
    })
      .then((response) => (response.ok ? response.json() : null))
      .then((data) => {
        if (!data || data.status !== "success") return;
        Object.keys(CHOICES).forEach((name) => adopt(name, data.state[name]));
      })
      .catch((error) => {
        console.warn("Display preferences unavailable:", error);
      });
  }
})();
