/* Empty, loading and error states built client-side, for cards whose data arrives after the
 * page renders. Same markup and classes as the components/empty-state.html macro; styles in
 * css/overrides/states.css. Load it from the page template that uses it:
 *
 *   <script src="{{ url_for('static', filename='js/components/empty-states.js') }}"
 *           nonce="{{ script_nonce }}" defer></script>
 *
 *   BWEmptyState.isEmpty(value)              true for null, undefined, "", NaN, [] and {};
 *                                            false for 0 -- a real zero is data, not "no data".
 *   BWEmptyState.html(opts)                  the markup, as a string (every text escaped).
 *   BWEmptyState.fill(cardBody, opts)        the card body shows only the empty state; header
 *                                            controls marked [data-empty-hide] are hidden.
 *   BWEmptyState.clear(cardBody)             undoes fill() once data arrives.
 *   BWEmptyState.render(cardBody, data, opts) fill() when isEmpty(data), clear() otherwise;
 *                                            returns true when the empty state is shown.
 *   BWEmptyState.row(tbody, opts)            one row spanning every column of the table.
 *   BWEmptyState.overlay(mapHost, opts)      the message over a map that keeps its outline.
 *   BWEmptyState.unknown(valueEl, noteEl)    a KPI value reads "?" and its caption "Nothing
 *                                            recorded yet". Call it only when the API returned
 *                                            no data for that figure, never for a zero.
 *
 * opts: { state: "empty" | "loading" | "error", kind: "chart" | "items", title, titleKey,
 *         message, messageKey, icon, size: "sm" | "md" | "lg",
 *         action: { label, labelKey, icon, href, id } }
 * `kind` picks a default explanatory line when no message is given. Keys resolve through
 * t(key, fallback), so a key missing from the catalog shows its English fallback.
 */
window.BWEmptyState = (function () {
  // Bare t(key, "English") calls: the English text is the fallback until the key is in the catalog.
  function stateDefaults(state) {
    if (state === "error")
      return {
        icon: "bx-error-circle",
        title: t("status.error_loading_data", "Couldn't load data"),
      };
    if (state === "loading")
      return { icon: null, title: t("status.loading", "Loading...") };
    return { icon: "bx-folder-open", title: t("status.no_data", "No data") };
  }

  function kindText(kind) {
    if (kind === "chart")
      return t(
        "states.empty.chart",
        "The chart fills in once traffic is recorded.",
      );
    if (kind === "items")
      return t(
        "states.empty.items",
        "Items appear here as soon as BunkerWeb records them.",
      );
    return "";
  }

  function esc(value) {
    return String(value).replace(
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
  }

  function el(host) {
    return host && host.jquery ? host[0] : host;
  }

  function isEmpty(value) {
    if (value === null || value === undefined || value === "") return true;
    if (typeof value === "number") return Number.isNaN(value);
    if (Array.isArray(value)) return value.length === 0;
    if (typeof value === "object") return Object.keys(value).length === 0;
    return false;
  }

  function html(opts) {
    const o = opts || {};
    const state =
      o.state === "error" || o.state === "loading" ? o.state : "empty";
    const d = stateDefaults(state);
    const size = o.size === "sm" || o.size === "lg" ? ` is-${o.size}` : "";
    const title = o.titleKey
      ? t(o.titleKey, o.title || d.title)
      : o.title || d.title;
    const message = o.messageKey
      ? t(o.messageKey, o.message || "")
      : o.message || (state === "empty" ? kindText(o.kind) : "");
    const role =
      state === "error"
        ? ' role="alert"'
        : state === "loading"
          ? ' role="status" aria-live="polite" aria-busy="true"'
          : ' role="status"';
    const icon = o.icon || d.icon;
    let out = `<div class="bw-empty is-${state}${size} text-center" data-state="${state}"${role}>`;
    if (state === "loading") {
      out += `<span class="bw-empty-icon" aria-hidden="true"><span class="spinner-border${o.size === "sm" ? " spinner-border-sm" : ""} text-primary"></span></span>`;
    } else if (icon !== "none") {
      out += `<span class="bw-empty-icon" aria-hidden="true"><i class="bx ${esc(icon)}"></i></span>`;
    }
    out += `<p class="bw-empty-title">${esc(title)}</p>`;
    if (message) out += `<p class="bw-empty-text">${esc(message)}</p>`;
    const a = o.action;
    if (a && (a.label || a.labelKey)) {
      const label = esc(a.labelKey ? t(a.labelKey, a.label || "") : a.label);
      const iconHtml = a.icon
        ? `<i class="bx ${esc(a.icon)}" aria-hidden="true"></i>`
        : "";
      const id = a.id ? ` id="${esc(a.id)}"` : "";
      out += '<div class="bw-empty-act">';
      out += a.href
        ? `<a${id} class="btn btn-primary" role="button" href="${esc(a.href)}">${iconHtml}<span>${label}</span></a>`
        : `<button${id} type="button" class="btn btn-primary">${iconHtml}<span>${label}</span></button>`;
      out += "</div>";
    }
    return out + "</div>";
  }

  // Direct children carrying a class (no ":scope >" selector string).
  function childrenWith(parent, cls) {
    return [...parent.children].filter((n) => n.classList.contains(cls));
  }

  function headerControls(body) {
    const card = body.closest(".card");
    const head = card && childrenWith(card, "card-header")[0];
    return head ? head.querySelectorAll("[data-empty-hide]") : [];
  }

  function fill(host, opts) {
    const body = el(host);
    if (!body) return null;
    childrenWith(body, "bw-empty").forEach((n) => n.remove());
    body.classList.add("bw-empty-center");
    body.insertAdjacentHTML("beforeend", html(opts));
    headerControls(body).forEach((n) => n.classList.add("bw-empty-hidden"));
    return body.lastElementChild;
  }

  function clear(host) {
    const body = el(host);
    if (!body) return;
    childrenWith(body, "bw-empty").forEach((n) => n.remove());
    body.classList.remove("bw-empty-center");
    headerControls(body).forEach((n) => n.classList.remove("bw-empty-hidden"));
  }

  function render(host, data, opts) {
    if (isEmpty(data)) {
      fill(host, opts);
      return true;
    }
    clear(host);
    return false;
  }

  function row(host, opts) {
    const tbody = el(host);
    if (!tbody) return null;
    const table = tbody.closest("table");
    const head = table && table.tHead && table.tHead.rows[0];
    const cols = head
      ? [...head.cells].reduce((n, c) => n + (c.colSpan || 1), 0)
      : 1;
    childrenWith(tbody, "bw-empty-row").forEach((r) => r.remove());
    const tr_ = document.createElement("tr");
    tr_.className = "bw-empty-row";
    const td = document.createElement("td");
    td.colSpan = cols || 1;
    td.innerHTML = html(Object.assign({ size: "sm" }, opts));
    tr_.appendChild(td);
    tbody.appendChild(tr_);
    return tr_;
  }

  function overlay(host, opts) {
    const map = el(host);
    if (!map) return null;
    childrenWith(map, "bw-empty-overlay").forEach((n) => n.remove());
    map.insertAdjacentHTML(
      "beforeend",
      `<div class="bw-empty-overlay">${html(Object.assign({ size: "sm" }, opts))}</div>`,
    );
    return map.lastElementChild;
  }

  function unknown(valueEl, noteEl) {
    const v = el(valueEl);
    const n = el(noteEl);
    if (v) {
      v.textContent = "?";
      v.setAttribute(
        "aria-label",
        t("states.unknown_aria", "Unknown, no data yet"),
      );
    }
    if (n) {
      n.textContent = t("states.nothing_recorded", "Nothing recorded yet");
      n.classList.add("bw-unknown-note");
    }
  }

  return { isEmpty, html, fill, clear, render, row, overlay, unknown };
})();
