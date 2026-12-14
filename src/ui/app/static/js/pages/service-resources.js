"use strict";

// Services › Configuration: the tab bar, the header card, the template layers, the execution order
// and the attached resources of one service. Template layers and the execution order are drafts
// saved with the compose form (their Save buttons submit it through the `form` attribute);
// attachments apply right away through their own routes.
$(function () {
  const band = $("#service-resources-band");

  // i18next is loaded by base.html but is not guaranteed to be (components/copy-button.js
  // guards the same way), so every message carries its own English defaultValue and the
  // fallback path interpolates it the way i18next would.
  const interpolate = (text, options) =>
    String(text).replace(/{{(\w+)}}/g, (_, key) =>
      options[key] === undefined ? "" : options[key],
    );
  const t = (key, options) =>
    typeof i18next !== "undefined"
      ? i18next.t(key, options)
      : interpolate(options.defaultValue || "", options);

  // -------------------------------------------------------------------------------------
  // Tabs. Client side: all four panels are rendered, one is shown. A save lands back on the
  // tab it was made from (the redirect after /loading carries no fragment, so the tab is
  // remembered for this page in sessionStorage, once).
  // -------------------------------------------------------------------------------------
  const tabButtons = $("[data-svcc-tab]");
  const tabMemory = `svcc-tab:${window.location.pathname}`;
  const remember = (name) => {
    try {
      sessionStorage.setItem(tabMemory, name);
    } catch (e) {
      // Storage refused (private window): the page opens on Plugins, nothing else changes.
    }
  };
  const showTab = (name, focus) => {
    const button = tabButtons.filter(function () {
      return this.getAttribute("data-svcc-tab") === name;
    });
    if (!button.length) return;
    tabButtons.each(function () {
      const on = this === button[0];
      this.classList.toggle("active", on);
      this.setAttribute("aria-selected", on ? "true" : "false");
      this.tabIndex = on ? 0 : -1;
    });
    $("[data-svcc-panel]").each(function () {
      this.hidden = this.getAttribute("data-svcc-panel") !== name;
    });
    if (focus) button.trigger("focus");
    // On a phone the tab bar scrolls sideways: keep the chosen tab in view.
    const bar = button[0].parentElement;
    if (bar && bar.scrollWidth > bar.clientWidth) {
      bar.scrollLeft = button[0].offsetLeft - bar.offsetLeft - 16;
    }
    if (window.history && window.history.replaceState) {
      const url = new URL(window.location.href);
      url.hash = name === "plugins" ? "" : name;
      window.history.replaceState(window.history.state, "", url);
    }
  };
  if (tabButtons.length) {
    tabButtons.on("click", function () {
      showTab(this.getAttribute("data-svcc-tab"));
    });
    tabButtons.on("keydown", function (event) {
      const keys = { ArrowRight: 1, ArrowLeft: -1 };
      if (!(event.key in keys)) return;
      event.preventDefault();
      const list = tabButtons.toArray();
      const next =
        list[
          (list.indexOf(this) + keys[event.key] + list.length) % list.length
        ];
      showTab(next.getAttribute("data-svcc-tab"), true);
    });
    let initial = window.location.hash.replace("#", "");
    try {
      initial = initial || sessionStorage.getItem(tabMemory) || "";
      sessionStorage.removeItem(tabMemory);
    } catch (e) {
      // See remember().
    }
    if (initial) showTab(initial);
    $("[data-svcc-save]").on("click", function () {
      remember(this.getAttribute("data-svcc-save"));
    });
  }
  const markDirty = (name, dirty) => {
    $(`[data-svcc-dirty="${name}"]`).toggleClass("d-none", !dirty);
  };

  // -------------------------------------------------------------------------------------
  // Shared by both ladders. Pure, and cut out and run by tests/unit/ui/test_service_config_design_port.py.
  // -------------------------------------------------------------------------------------
  // The index an item ends up at when it is dropped on the item at `to`: before it, or after it
  // when the pointer was in its lower half. The removal of the dragged item shifts what follows.
  const dropIndex = (from, to, after) => {
    const target = to + (after ? 1 : 0);
    return from < target ? target - 1 : target;
  };
  const moveItem = (list, from, to) => {
    const next = list.slice();
    if (from === to || from < 0 || to < 0) return next;
    if (from >= next.length || to >= next.length) return next;
    next.splice(to, 0, next.splice(from, 1)[0]);
    return next;
  };
  // How many settings two templates share, from the symmetric matrix of the page. hasOwnProperty,
  // not a bare lookup: template ids are user-created and one named "constructor" must not resolve.
  const pairShared = (overlaps, id, otherId) => {
    if (!Object.prototype.hasOwnProperty.call(overlaps, id)) return 0;
    const row = overlaps[id];
    return Object.prototype.hasOwnProperty.call(row, otherId)
      ? row[otherId]
      : 0;
  };
  // What the details panel of the layer at `index` says. Names, never a summed count: two later
  // layers can set the same key, so adding the pair counts would over-report (the "Overridden"
  // badge makes the same choice). Positions, not ids, identify a layer: repeats are legal.
  const layerFacts = (layers, index, overlaps) => {
    const id = layers[index];
    const others = [];
    layers.forEach((other, at) => {
      if (at !== index) {
        others.push({
          id: other,
          position: at + 1,
          later: at > index,
          shared: pairShared(overlaps, id, other),
        });
      }
    });
    return {
      position: index + 1,
      total: layers.length,
      before: index > 0 ? layers[index - 1] : null,
      overriddenBy: others.filter((row) => row.later && row.shared > 0),
      winsOver: others.filter((row) => !row.later && row.shared > 0),
      others: others,
    };
  };
  // Native drag and drop for a ladder, no library: the grip arms the drag (so a press on a button,
  // a badge or text never starts one), the pointer's half of the target picks before or after, and
  // `onMove(from, to)` is told the item's old and new place among `itemSelector`. The up and down
  // buttons stay: they are the keyboard and touch way to do the same.
  const makeSortable = (container, itemSelector, onMove) => {
    let dragged = null;
    const items = () => Array.from(container.querySelectorAll(itemSelector));
    const itemOf = (event) =>
      event.target && event.target.closest
        ? event.target.closest(itemSelector)
        : null;
    const clearMarks = () => {
      container
        .querySelectorAll(".is-dropbefore, .is-dropafter")
        .forEach((el) => el.classList.remove("is-dropbefore", "is-dropafter"));
    };
    const finish = () => {
      clearMarks();
      container
        .querySelectorAll(".is-dragging")
        .forEach((el) => el.classList.remove("is-dragging"));
      container
        .querySelectorAll("[draggable]")
        .forEach((el) => el.removeAttribute("draggable"));
      dragged = null;
    };
    container.addEventListener("pointerdown", (event) => {
      const grip =
        event.target && event.target.closest
          ? event.target.closest("[data-svcc-grip]")
          : null;
      const item = grip ? grip.closest(itemSelector) : null;
      if (item) item.setAttribute("draggable", "true");
    });
    container.addEventListener("dragstart", (event) => {
      const item = itemOf(event);
      if (!item || item.getAttribute("draggable") !== "true") return;
      dragged = item;
      item.classList.add("is-dragging");
      if (event.dataTransfer) {
        event.dataTransfer.effectAllowed = "move";
        event.dataTransfer.setData("text/plain", String(items().indexOf(item)));
      }
    });
    container.addEventListener("dragover", (event) => {
      const item = itemOf(event);
      if (!dragged || !item || item === dragged) return;
      event.preventDefault();
      const rect = item.getBoundingClientRect();
      clearMarks();
      item.classList.add(
        event.clientY > rect.top + rect.height / 2
          ? "is-dropafter"
          : "is-dropbefore",
      );
    });
    container.addEventListener("drop", (event) => {
      const item = itemOf(event);
      if (!dragged || !item || item === dragged) return;
      event.preventDefault();
      const list = items();
      const from = list.indexOf(dragged);
      const target = dropIndex(
        from,
        list.indexOf(item),
        item.classList.contains("is-dropafter"),
      );
      finish();
      if (from !== -1 && target !== from) onMove(from, target);
    });
    container.addEventListener("dragend", finish);
  };

  // -------------------------------------------------------------------------------------
  // Header card: the service picker navigates, the last update reads in the browser's locale.
  // -------------------------------------------------------------------------------------
  $("#svcc-pick").on("change", function () {
    if (this.value) window.location.href = this.value;
  });
  $("[data-svcc-time]").each(function () {
    const when = new Date(this.getAttribute("datetime"));
    if (!Number.isNaN(when.getTime())) {
      this.textContent = when.toLocaleString(
        document.documentElement.lang || undefined,
        {
          dateStyle: "medium",
          timeStyle: "short",
        },
      );
    }
  });

  // -------------------------------------------------------------------------------------
  // /services/new: the server name is checked before the form leaves, so a refusal keeps
  // every field the operator filled in. The route refuses the same names again.
  // -------------------------------------------------------------------------------------
  const nameInput = $("#compose-server-name");
  if (nameInput.length) {
    let taken = [];
    try {
      taken = JSON.parse($("#svcc-taken-names").text() || "[]");
    } catch (e) {
      taken = [];
    }
    let nameRx = null;
    try {
      // The SAME pattern check_variables applies; a Python-only construct simply skips this
      // half of the check (the server still applies it).
      nameRx = nameInput.attr("data-regex")
        ? new RegExp(nameInput.attr("data-regex"))
        : null;
    } catch (e) {
      nameRx = null;
    }
    const feedback = $("#compose-server-name-feedback");
    const nameProblem = () => {
      const value = String(nameInput.val() || "").trim();
      if (!value) {
        return t("services.new.error_empty", {
          defaultValue: "Enter the domain the service answers to.",
        });
      }
      const first = value.split(" ")[0];
      if (taken.indexOf(first) !== -1) {
        return t("services.new.error_taken", {
          name: first,
          defaultValue: "{{name}} is already a service. Pick another name.",
          interpolation: { escapeValue: false },
        });
      }
      if (nameRx && !nameRx.test(value)) {
        return t("services.new.error_invalid", {
          name: first,
          defaultValue:
            "{{name}} is not a valid server name, for example app.example.com.",
          interpolation: { escapeValue: false },
        });
      }
      return "";
    };
    const refuse = (message) => {
      feedback.text(message);
      nameInput.addClass("is-invalid").attr("aria-invalid", "true");
      nameInput.trigger("focus");
    };
    // The browser's own `required` check fires `invalid` instead of `submit`: answer it inline
    // rather than with a native bubble some browsers never show.
    nameInput.on("invalid", function (event) {
      event.preventDefault();
      refuse(nameProblem());
    });
    nameInput.on("input", function () {
      if (nameInput.hasClass("is-invalid") && !nameProblem()) {
        nameInput.removeClass("is-invalid").removeAttr("aria-invalid");
      }
    });
    const form = nameInput.closest("form")[0];
    if (form) {
      // Capture phase: refused before any other submit handler starts a save.
      form.addEventListener(
        "submit",
        function (event) {
          const message = nameProblem();
          if (!message) return;
          event.preventDefault();
          event.stopImmediatePropagation();
          refuse(message);
        },
        true,
      );
    }
  }

  // -------------------------------------------------------------------------------------
  // Template LAYERS -- a setting, not a resource, so it applies on Save instead of immediately.
  //
  // USE_TEMPLATE is an ORDERED LIST (multivalue, separator " "): layers apply left to right and
  // a later one overrides an earlier one. Nothing in this block has a `name`; it drives the ONE
  // input[name="USE_TEMPLATE"] the page already posts (models/compose_shelf.html). USE_TEMPLATE
  // sits in the service `restore_skip` (models/save_scope.py) and is therefore never restored,
  // so posting it twice and not posting it at all are both destructive. Hence: resolve the input
  // lazily, and write only when there is exactly one. A disabled control is a visible no-op; a
  // silent one is a lost layer.
  //
  // NO INTERACTION MAY SILENTLY DROP A LAYER. Three things enforce that:
  //   1. the rows are rendered SERVER-SIDE in stored order, so with this file broken the list
  //      is still correct on screen and the hidden input still carries the stored value;
  //   2. the only removal gesture is an explicit click on a row's remove button;
  //   3. every write goes through renderLayers(), which rebuilds the hidden input from the
  //      SAME array the rows are rendered from -- the two can never disagree.
  // -------------------------------------------------------------------------------------
  const layersRoot = $("#service-template-layers");
  const layerList = $("#service-template-layer-list");
  const layerEmpty = $("#service-template-empty");
  const picker = $("#service-template-picker");
  const addButton = $("#service-template-add");
  const templateWarning = $("#service-template-warning");
  const templatePending = $("#service-template-pending");
  const templateUndo = $('[data-svcc-undo="template"]');
  const templateReset = $('[data-svcc-reset="template"]');
  const templateSave = $('[data-svcc-save="template"]');
  const templateInputs = () => $('[name="USE_TEMPLATE"]');

  // Same contract as common_utils.split_templates: split on the literal separator, drop
  // empties. NOT a whitespace regex -- the storage contract (normalize_list_value) only ever
  // treats " " as a separator, so a tab is part of a (bogus) template id, not a break.
  const splitTemplates = (value) =>
    String(value || "")
      .split(" ")
      .map((item) => item.trim())
      .filter(Boolean);

  // What a layer row shows, read once from the server-rendered rows and the add list's options.
  // .filter() and not an interpolated attribute selector: a template id is user-created, so
  // building a selector from it would need CSS.escape (and the scanner in
  // tests/unit/ui/test_untranslated_js_literals.py walks the file lexically).
  const layerMeta = {};
  const readMeta = (element) => ({
    title: element.getAttribute("data-title") || "",
    desc: element.getAttribute("data-desc") || "",
    count: element.getAttribute("data-count") || "",
  });
  picker.find("option").each(function () {
    layerMeta[this.value] = readMeta(this);
  });
  layerList.children("li").each(function () {
    layerMeta[this.getAttribute("data-id")] = readMeta(this);
  });
  const templateLabel = (id) =>
    (Object.prototype.hasOwnProperty.call(layerMeta, id) &&
      layerMeta[id].title) ||
    id;

  const disableLayerControls = (message) => {
    picker.prop("disabled", true);
    addButton.prop("disabled", true);
    templateUndo.prop("disabled", true);
    templateReset.prop("disabled", true);
    templateSave.prop("disabled", true);
    layerList.find("button").prop("disabled", true);
    templateWarning.text(message).removeClass("d-none");
  };

  if (layersRoot.length) {
    // How many settings each PAIR of templates shares (routes/services.py:template_overlaps).
    // Symmetric, so it answers every order the user can build here.
    let overlaps = {};
    try {
      overlaps = JSON.parse(layersRoot.attr("data-overlaps") || "{}");
    } catch (e) {
      overlaps = {};
    }

    const stored = splitTemplates(layersRoot.attr("data-current"));
    // Seeded from the SERVER-RENDERED rows, not from the stored string, so the array and the
    // DOM start out identical by construction.
    let layers = layerList
      .children("li")
      .map(function () {
        return $(this).attr("data-id");
      })
      .get();
    // The layer whose details panel is open: a ROW POSITION (repeats are legal), or null.
    let selected = null;
    const drawer = $("#svcc-template-drawer");
    // Undo: the list as it was before each change, newest last.
    const history = [];
    const snapshot = () => {
      history.push(layers.slice());
      if (history.length > 50) history.shift();
    };

    const sharedWith = (id, otherId) => {
      // hasOwnProperty, not a bare lookup: template ids are user-created, and one named
      // "constructor" would otherwise resolve off Object.prototype.
      if (!Object.prototype.hasOwnProperty.call(overlaps, id)) return 0;
      const row = overlaps[id];
      return Object.prototype.hasOwnProperty.call(row, otherId)
        ? row[otherId]
        : 0;
    };

    // Which LATER layers override some of this one's settings. Names, not a summed count:
    // two later layers can override the same key, so adding the pairwise counts would
    // over-report. The pair counts go in the title attribute, where each one is honest.
    const overriddenBy = (index) =>
      layers
        .slice(index + 1)
        .filter((later) => sharedWith(layers[index], later) > 0)
        .map((later) => ({
          id: later,
          shared: sharedWith(layers[index], later),
        }));

    const iconButton = (className, label, icon, disabled) =>
      $("<button>", {
        type: "button",
        class: `btn btn-sm btn-icon ${className}`,
        "aria-label": label,
        title: label,
        disabled: disabled,
      }).append($("<i>", { class: `bx ${icon}`, "aria-hidden": "true" }));

    function renderLayers() {
      layerList.empty();
      layers.forEach((id, index) => {
        const meta = Object.prototype.hasOwnProperty.call(layerMeta, id)
          ? layerMeta[id]
          : { title: id, desc: "", count: "" };
        const shadowing = overriddenBy(index);
        const row = $("<li>", {
          class: "resource-chip svcc-node",
          "data-id": id,
        });
        row.append(
          $("<span>", { class: "svcc-rail" }).append(
            $("<span>", {
              class: "badge bg-secondary layer-position",
              text: index + 1,
            }),
          ),
        );
        const tools = $("<span>", { class: "svcc-node-tools" })
          .append(
            iconButton(
              "layer-details",
              t("service.config.drawer.details", {
                name: meta.title || id,
                defaultValue: "Show the details of {{name}}",
                interpolation: { escapeValue: false },
              }),
              selected === index ? "bx-x" : "bx-list-check",
              false,
            )
              .attr("aria-expanded", selected === index ? "true" : "false")
              .attr("aria-controls", "svcc-template-drawer"),
          )
          .append(
            iconButton(
              "layer-up",
              t("service.resources.template.move_up", {
                defaultValue: "Move this template earlier",
              }),
              "bx-up-arrow-alt",
              index === 0,
            ),
          )
          .append(
            iconButton(
              "layer-down",
              t("service.resources.template.move_down", {
                defaultValue: "Move this template later",
              }),
              "bx-down-arrow-alt",
              index === layers.length - 1,
            ),
          )
          .append(
            iconButton(
              "text-danger layer-remove",
              t("service.resources.template.remove", {
                defaultValue: "Remove this template",
              }),
              "bx-trash",
              false,
            ),
          );
        const head = $("<div>", { class: "svcc-node-head" })
          .append(
            $("<span>", {
              class: "svcc-grip",
              "data-svcc-grip": "",
              "aria-hidden": "true",
            }).append($("<i>", { class: "bx bx-grid-vertical" })),
          )
          .append(
            $("<i>", {
              class: "bx bx-layer svcc-node-ic",
              "aria-hidden": "true",
            }),
          )
          .append(
            $("<span>", { class: "svcc-node-name", text: meta.title || id }),
          )
          .append(tools);
        const foot = $("<div>", { class: "svcc-node-foot" });
        if (meta.count !== "") {
          foot.append(
            $("<span>", {
              class: "tag-chip",
              text: t("service.config.template.settings_count", {
                count: meta.count,
                defaultValue: "{{count}} settings",
              }),
            }),
          );
        }
        if (shadowing.length) {
          foot.append(
            $("<span>", {
              class: "badge rounded-pill bg-label-warning layer-overridden",
              tabindex: 0,
              text: t("service.config.template.overridden", {
                defaultValue: "Overridden",
              }),
              // Two things about the string below, both load-bearing:
              //  * the typographic apostrophe, not a straight one -- and NO apostrophe may
              //    appear in a comment INSIDE a t(...) call either: _translation_ranges in
              //    tests/unit/ui/test_untranslated_js_literals.py scans for the closing paren
              //    WITHOUT stripping comments, so one stray quote there swallows every later
              //    literal in the file into this call range. That is why these lines sit here,
              //    outside the call, rather than next to the property they describe.
              //  * escapeValue false, because jQuery .text()/attr already escape; leaving t()
              //    to escape as well would render a template named A&B as A&amp;B.
              title: shadowing
                .map((entry) =>
                  t("service.resources.template.overridden_by", {
                    count: entry.shared,
                    name: templateLabel(entry.id),
                    defaultValue:
                      "{{name}} overrides {{count}} of this template’s settings.",
                    interpolation: { escapeValue: false },
                  }),
                )
                .join(" "),
            }),
          );
        } else if (layers.length > 1) {
          foot.append(
            $("<span>", {
              class: "badge rounded-pill bg-label-bw-green",
              text: t("service.config.template.wins", { defaultValue: "Wins" }),
            }),
          );
        }
        if (stored.indexOf(id) === -1) {
          foot.append(
            $("<span>", {
              class: "badge rounded-pill bg-label-primary",
              text: t("service.config.template.new", { defaultValue: "New" }),
            }),
          );
        }
        const card = $("<div>", { class: "svcc-node-card" }).append(head);
        if (meta.desc) {
          card.append($("<p>", { class: "svcc-node-sum", text: meta.desc }));
        }
        card.append(foot);
        row.append(card);
        if (selected === index) row.addClass("is-selected");
        layerList.append(row);
      });
      renderDrawer();

      layerEmpty.toggleClass("d-none", layers.length > 0);
      // A template already attached is not an add candidate; keep it selectable nowhere rather
      // than letting a duplicate in (harmless to the merge, confusing on screen).
      picker.find("option").each(function () {
        $(this).prop("disabled", layers.indexOf(this.value) !== -1);
      });
      const firstFree = picker.find("option:not(:disabled)").first();
      addButton.prop("disabled", firstFree.length === 0);
      if (picker.find("option:selected").prop("disabled") && firstFree.length) {
        picker.val(firstFree.val());
      }

      commit();
    }

    // The details panel of the selected layer: where it sits, what it overrides and what overrides
    // it, from the same overlap matrix as the badges. Built with text nodes only.
    function renderDrawer() {
      const open = selected !== null && selected < layers.length;
      if (!open) selected = null;
      $("#svcc-template-canvas").toggleClass("is-open", open);
      drawer.prop("hidden", !open).empty();
      if (!open) return;
      const facts = layerFacts(layers, selected, overlaps);
      const id = layers[selected];
      const meta = Object.prototype.hasOwnProperty.call(layerMeta, id)
        ? layerMeta[id]
        : { title: id, desc: "", count: "" };
      const names = (rows) =>
        rows.map((row) => templateLabel(row.id)).join(", ");
      const cell = (label, value) =>
        $("<tr>")
          .append($("<th>", { scope: "row", text: label }))
          .append(
            value instanceof $
              ? $("<td>").append(value)
              : $("<td>", { text: value }),
          );
      const badge = (kind, text) =>
        $("<span>", {
          class: `badge rounded-pill bg-label-${kind}`,
          text: text,
        });
      drawer.append(
        $("<div>", { class: "svcc-drawer-hd" })
          .append($("<span>", { class: "svcc-mark", text: facts.position }))
          .append(
            $("<h3>", { class: "svcc-drawer-title", text: meta.title || id }),
          )
          .append(
            $("<button>", {
              type: "button",
              class: "btn-close layer-close",
              "aria-label": t("service.config.drawer.close", {
                defaultValue: "Close the details",
              }),
            }),
          ),
      );
      if (meta.desc) {
        drawer.append($("<p>", { class: "svcc-drawer-lead", text: meta.desc }));
      }
      const summary = $("<tbody>")
        .append(
          cell(
            t("service.config.drawer.position", { defaultValue: "Position" }),
            t("service.config.drawer.position_value", {
              position: facts.position,
              total: facts.total,
              defaultValue: "{{position}} of {{total}}",
            }),
          ),
        )
        .append(
          cell(
            t("service.config.drawer.settings", { defaultValue: "Settings" }),
            String(meta.count),
          ),
        )
        .append(
          cell(
            t("service.config.drawer.applied", { defaultValue: "Applied" }),
            facts.before === null
              ? t("service.config.drawer.applied_first", {
                  defaultValue: "First, right after the plugin defaults",
                })
              : t("service.config.drawer.applied_after", {
                  name: templateLabel(facts.before),
                  defaultValue: "After {{name}}",
                  interpolation: { escapeValue: false },
                }),
          ),
        )
        .append(
          cell(
            t("service.config.drawer.overridden", {
              defaultValue: "Overridden",
            }),
            facts.overriddenBy.length
              ? $("<span>")
                  .append(
                    badge(
                      "warning",
                      t("service.config.template.overridden", {
                        defaultValue: "Overridden",
                      }),
                    ),
                  )
                  .append(" ")
                  .append(
                    document.createTextNode(
                      t("service.config.drawer.overridden_by", {
                        names: names(facts.overriddenBy),
                        defaultValue:
                          "Some settings are set again by {{names}}",
                        interpolation: { escapeValue: false },
                      }),
                    ),
                  )
              : t("service.config.drawer.overridden_none", {
                  defaultValue:
                    "Nothing: no later layer sets the same settings",
                }),
          ),
        )
        .append(
          cell(
            t("service.config.drawer.wins", { defaultValue: "Wins over" }),
            facts.winsOver.length
              ? t("service.config.drawer.wins_over", {
                  names: names(facts.winsOver),
                  defaultValue: "{{names}}, on the settings they share",
                  interpolation: { escapeValue: false },
                })
              : t("service.config.drawer.wins_none", {
                  defaultValue: "Shares no setting with an earlier layer",
                }),
          ),
        );
      drawer.append(
        $("<table>", { class: "table svcc-kv mb-0" }).append(summary),
      );
      const shared = $("<section>", { class: "svcc-drawer-shared" }).append(
        $("<h4>", {
          class: "svcc-drawer-sub",
          text: t("service.config.drawer.shared", {
            defaultValue: "Shared settings",
          }),
        }),
      );
      if (facts.others.length) {
        const body = $("<tbody>");
        facts.others.forEach((row) => {
          const winner = !row.shared
            ? $("<span>", { class: "text-muted", text: "—" })
            : row.later
              ? badge("warning", templateLabel(row.id))
              : badge(
                  "bw-green",
                  t("service.config.drawer.this_layer", {
                    defaultValue: "This layer",
                  }),
                );
          body.append(
            $("<tr>")
              .append(
                $("<td>")
                  .append(
                    $("<span>", { class: "svcc-pos-mark", text: row.position }),
                  )
                  .append(" ")
                  .append(document.createTextNode(templateLabel(row.id))),
              )
              .append($("<td>", { text: row.shared }))
              .append($("<td>").append(winner)),
          );
        });
        shared.append(
          $("<table>", { class: "table svcc-ov-table mb-0" })
            .append(
              $("<thead>").append(
                $("<tr>")
                  .append(
                    $("<th>", {
                      scope: "col",
                      text: t("service.config.drawer.col_layer", {
                        defaultValue: "Layer",
                      }),
                    }),
                  )
                  .append(
                    $("<th>", {
                      scope: "col",
                      text: t("service.config.drawer.col_shared", {
                        defaultValue: "Shared",
                      }),
                    }),
                  )
                  .append(
                    $("<th>", {
                      scope: "col",
                      text: t("service.config.drawer.col_wins", {
                        defaultValue: "Wins",
                      }),
                    }),
                  ),
              ),
            )
            .append(body),
        );
      } else {
        shared.append(
          $("<p>", {
            class: "text-muted mb-0",
            text: t("service.config.drawer.alone", {
              defaultValue: "The only layer: nothing overrides it.",
            }),
          }),
        );
      }
      drawer.append(shared);
    }

    // The ONLY writer of the hidden input, and it always writes the whole list.
    function commit() {
      const target = templateInputs();
      if (target.length !== 1) {
        // The page does not post USE_TEMPLATE (or posts it twice): editing here would be a
        // silent no-op at best and a lost layer at worst. Freeze the controls and say so.
        disableLayerControls(
          t("service.resources.template.unwired", {
            defaultValue:
              "This page does not post USE_TEMPLATE, so the template cannot be changed from here.",
          }),
        );
        return;
      }

      const value = layers.join(" ");
      target.val(value);

      const changed = value !== stored.join(" ");
      templatePending.toggleClass("d-none", !changed);
      templateReset.prop("disabled", !changed);
      templateSave.prop("disabled", !changed);
      templateUndo.prop("disabled", history.length === 0);
      markDirty("template", changed);
      if (!changed) {
        templateWarning.addClass("d-none").text("");
        return;
      }

      const removed = stored.filter((id) => layers.indexOf(id) === -1);
      const added = layers.filter((id) => stored.indexOf(id) === -1);
      const messages = [];
      if (removed.length) {
        messages.push(
          t("service.resources.template.removing", {
            names: removed.map(templateLabel).join(", "),
            defaultValue:
              "Saving detaches {{names}}. The values those templates supplied are dropped.",
            interpolation: { escapeValue: false },
          }),
        );
      }
      if (added.length) {
        messages.push(
          t("service.resources.template.adding", {
            names: added.map(templateLabel).join(", "),
            defaultValue:
              "Saving applies {{names}}. Many settings can move at once.",
            interpolation: { escapeValue: false },
          }),
        );
      }
      if (!messages.length) {
        messages.push(
          t("service.resources.template.reordered", {
            defaultValue:
              "Saving changes the template order. Later templates override earlier ones, so the effective values change.",
          }),
        );
      }
      templateWarning.text(messages.join(" ")).removeClass("d-none");
    }

    if (templateInputs().length !== 1) {
      disableLayerControls(
        t("service.resources.template.unwired", {
          defaultValue:
            "This page does not post USE_TEMPLATE, so the template cannot be changed from here.",
        }),
      );
    } else {
      addButton.on("click", function () {
        const chosen = picker.val();
        if (!chosen || layers.indexOf(chosen) !== -1) return;
        snapshot();
        layers.push(chosen);
        renderLayers();
      });

      templateUndo.on("click", function () {
        if (!history.length) return;
        layers = history.pop();
        renderLayers();
      });

      templateReset.on("click", function () {
        history.length = 0;
        layers = stored.slice();
        renderLayers();
      });

      // Delegated: renderLayers() replaces every row, so per-row handlers would go stale.
      //
      // Both handlers key on the row's POSITION, never on its template id. Repeats are legal --
      // "low low high" is a valid stored value (spec: last-wins is idempotent under repetition,
      // so nothing rejects it from env vars, autoconf labels, the API or the raw pane) and
      // renderLayers() draws one row per layer including repeats. Keyed on the id instead,
      // `filter(layer !== id)` deleted EVERY copy on one click and the first-match lookup moved
      // the FIRST row when you clicked the second -- both silent drops of a layer, which is
      // exactly what the header invariant above forbids. `.index()` is the row's position among
      // its siblings, and renderLayers() builds the rows from `layers` in order, so the two
      // cannot disagree.
      layerList.on("click", ".layer-remove", function () {
        const index = $(this).closest("li").index();
        if (index < 0 || index >= layers.length) return;
        snapshot();
        layers.splice(index, 1);
        // The open panel follows its layer, and closes with it.
        selected =
          selected === null || selected === index
            ? null
            : selected > index
              ? selected - 1
              : selected;
        renderLayers();
      });

      layerList.on("click", ".layer-up, .layer-down", function () {
        const index = $(this).closest("li").index();
        const target = $(this).hasClass("layer-up") ? index - 1 : index + 1;
        if (
          index < 0 ||
          index >= layers.length ||
          target < 0 ||
          target >= layers.length
        )
          return;
        snapshot();
        const moved = layers[index];
        layers[index] = layers[target];
        layers[target] = moved;
        if (selected === index) selected = target;
        else if (selected === target) selected = index;
        renderLayers();
      });

      // Details: open or close the panel of one layer. Keyed on the row position, like the
      // handlers above; focus moves to the panel and comes back to the button on close.
      layerList.on("click", ".layer-details", function () {
        const index = $(this).closest("li").index();
        if (index < 0 || index >= layers.length) return;
        selected = selected === index ? null : index;
        renderLayers();
        if (selected === null) {
          layerList
            .children("li")
            .eq(index)
            .find(".layer-details")
            .trigger("focus");
        } else {
          drawer.trigger("focus");
        }
      });
      drawer.on("click", ".layer-close", function () {
        const index = selected;
        selected = null;
        renderLayers();
        if (index !== null) {
          layerList
            .children("li")
            .eq(index)
            .find(".layer-details")
            .trigger("focus");
        }
      });
      drawer.on("keydown", function (event) {
        if (event.key !== "Escape" || selected === null) return;
        drawer.find(".layer-close").trigger("click");
      });

      // Drag a layer by its grip: the same change as the up and down buttons, in one gesture.
      makeSortable(layerList[0], "li.svcc-node", (from, to) => {
        snapshot();
        layers = moveItem(layers, from, to);
        if (selected === from) selected = to;
        else if (selected !== null && from < selected && selected <= to)
          selected -= 1;
        else if (selected !== null && to <= selected && selected < from)
          selected += 1;
        renderLayers();
      });

      renderLayers();
    }
  }

  // -------------------------------------------------------------------------------------
  // Execution order: one `PLUGINS_ORDER_<PHASE>` list per phase, edited as a ladder. Only a
  // phase the operator changed gets an input, and it joins the compose form through the `form`
  // attribute, so it is saved by the same request as everything else. The runtime runs the
  // listed plugins first, then the others in their declared order (helpers.lua order_plugins).
  // -------------------------------------------------------------------------------------
  const orderRoot = $("#svcc-order");
  let orderPhases = [];
  try {
    orderPhases = JSON.parse($("#svcc-order-data").text() || "[]");
  } catch (e) {
    orderPhases = [];
  }
  if (orderRoot.length && orderPhases.length) {
    const readOnly = orderRoot.attr("data-readonly") === "yes";
    const phaseSelect = $("#svcc-order-phase");
    const ladder = $("#svcc-order-ladder");
    const keyLabel = $("#svcc-order-key");
    const sourceBadge = $("#svcc-order-source");
    const phaseSub = $("#svcc-order-sub");
    const orderInputs = $("#svcc-order-inputs");
    const orderUndo = $('[data-svcc-undo="order"]');
    const orderReset = $('[data-svcc-reset="order"]');
    const orderSave = $('[data-svcc-save="order"]');
    const useDefault = $("#svcc-order-default");
    const drafts = {};
    const histories = {};
    orderPhases.forEach((phase) => {
      drafts[phase.key] = phase.value.slice();
      histories[phase.key] = [];
    });
    const same = (a, b) => a.join(" ") === b.join(" ");
    // Opens on the phase that decides whether a request is let in (preread for a stream service).
    let current =
      orderPhases.find(
        (phase) => phase.phase === "access" || phase.phase === "preread",
      ) || orderPhases[0];
    phaseSelect.val(current.key);

    const changedPhases = () =>
      orderPhases.filter((phase) => !same(drafts[phase.key], phase.value));

    const syncInputs = () => {
      orderInputs.empty();
      changedPhases().forEach((phase) => {
        orderInputs.append(
          $("<input>", {
            type: "hidden",
            form: "compose-form",
            name: phase.key,
            value: drafts[phase.key].join(" "),
          }),
        );
      });
      const dirty = changedPhases().length > 0;
      orderSave.prop("disabled", !dirty || readOnly);
      orderReset.prop("disabled", !dirty || readOnly);
      markDirty("order", dirty);
      $("#svcc-order-pending").toggleClass("d-none", !dirty);
    };

    const node = (candidate, position, total, unordered) => {
      const row = $("<li>", {
        class: `svcc-node${candidate.active ? "" : " is-off"}${unordered ? " is-unordered" : ""}`,
      });
      row.append(
        $("<span>", { class: "svcc-rail" }).append(
          $("<span>", {
            class: `svcc-mark${unordered ? " is-none" : ""}`,
            text: unordered ? "" : position,
          }),
        ),
      );
      const head = $("<div>", { class: "svcc-node-head" });
      // Only a plugin that holds a place in the setting can be dragged; the rest follow it.
      if (!unordered && !readOnly && !current.locked) {
        head.append(
          $("<span>", {
            class: "svcc-grip",
            "data-svcc-grip": "",
            "aria-hidden": "true",
          }).append($("<i>", { class: "bx bx-grid-vertical" })),
        );
      }
      head
        .append(
          $("<i>", { class: "bx bx-plug svcc-node-ic", "aria-hidden": "true" }),
        )
        .append($("<span>", { class: "svcc-node-name", text: candidate.name }));
      if (!candidate.active) {
        head.append(
          $("<span>", {
            class: "badge rounded-pill bg-label-secondary",
            title: t("service.config.order.skipped_tip", {
              defaultValue:
                "Not running on this service, so this phase skips it.",
            }),
            text: t("service.config.order.skipped", {
              defaultValue: "Skipped",
            }),
          }),
        );
      }
      if (!readOnly && !current.locked) {
        const tools = $("<span>", { class: "svcc-node-tools" });
        const button = (action, label, icon, disabled, extra) =>
          $("<button>", {
            type: "button",
            class: `btn btn-sm btn-icon${extra || ""}`,
            "data-svcc-order": action,
            "data-plugin": candidate.id,
            "aria-label": label,
            title: label,
            disabled: disabled,
          }).append($("<i>", { class: `bx ${icon}`, "aria-hidden": "true" }));
        if (unordered) {
          tools.append(
            button(
              "in",
              t("service.config.order.add", {
                defaultValue: "Add to the order",
              }),
              "bx-plus-circle",
              false,
            ),
          );
        } else {
          tools
            .append(
              button(
                "up",
                t("service.config.order.up", { defaultValue: "Run earlier" }),
                "bx-up-arrow-alt",
                position === 1,
              ),
            )
            .append(
              button(
                "down",
                t("service.config.order.down", { defaultValue: "Run later" }),
                "bx-down-arrow-alt",
                position === total,
              ),
            )
            .append(
              button(
                "out",
                t("service.config.order.remove", {
                  defaultValue: "Remove from the order",
                }),
                "bx-minus-circle",
                false,
                " text-danger",
              ),
            );
        }
        head.append(tools);
      }
      const card = $("<div>", { class: "svcc-node-card" }).append(head);
      if (candidate.description) {
        card.append(
          $("<p>", { class: "svcc-node-sum", text: candidate.description }),
        );
      }
      const declared = current.default.indexOf(candidate.id);
      let where;
      if (unordered) {
        where = t("service.config.order.runs_after", {
          defaultValue: "Runs after the listed plugins",
        });
      } else if (declared === position - 1) {
        where = t("service.config.order.declared", {
          defaultValue: "Default position",
        });
      } else if (declared !== -1) {
        where = t("service.config.order.moved", {
          position: declared + 1,
          defaultValue: "Default position {{position}}, moved here",
        });
      } else {
        where = t("service.config.order.added", {
          defaultValue: "Added to the default list",
        });
      }
      card.append(
        $("<div>", { class: "svcc-node-foot" })
          .append($("<code>", { class: "svcc-key", text: candidate.id }))
          .append($("<span>", { class: "svcc-node-meta", text: where })),
      );
      row.append(card);
      return row;
    };

    const renderOrder = () => {
      const draft = drafts[current.key];
      const byId = {};
      current.candidates.forEach((candidate) => {
        byId[candidate.id] = candidate;
      });
      const ordered = draft.map(
        (id) =>
          byId[id] || { id: id, name: id, description: "", active: false },
      );
      const rest = current.candidates.filter((c) => draft.indexOf(c.id) === -1);

      keyLabel.text(current.key);
      phaseSub.text(phaseSelect.find("option:selected").attr("data-sub") || "");
      const custom = !same(draft, current.default);
      sourceBadge
        .text(
          custom
            ? t("service.config.order.custom", { defaultValue: "Custom" })
            : t("service.config.order.default", { defaultValue: "Default" }),
        )
        .toggleClass("bg-label-primary", custom)
        .toggleClass("bg-label-secondary", !custom);
      useDefault.prop("disabled", readOnly || current.locked || !custom);
      orderUndo.prop(
        "disabled",
        readOnly || current.locked || histories[current.key].length === 0,
      );
      $("#svcc-order-locked").toggleClass("d-none", !current.locked);

      ladder.empty();
      ordered.forEach((candidate, index) => {
        ladder.append(node(candidate, index + 1, ordered.length, false));
      });
      if (rest.length) {
        ladder.append(
          $("<li>", { class: "svcc-link-label" }).append(
            $("<span>", {
              text: t("service.config.order.unordered", {
                defaultValue:
                  "Not in the setting: these run after, in their default order",
              }),
            }),
          ),
        );
        rest.forEach((candidate) => {
          ladder.append(node(candidate, 0, 0, true));
        });
      }
      syncInputs();
    };

    const change = (mutate) => {
      const draft = drafts[current.key];
      histories[current.key].push(draft.slice());
      mutate(draft);
      renderOrder();
    };

    ladder.on("click", "[data-svcc-order]", function () {
      const action = this.getAttribute("data-svcc-order");
      const id = this.getAttribute("data-plugin");
      change((draft) => {
        const index = draft.indexOf(id);
        if (action === "in" && index === -1) draft.push(id);
        if (action === "out" && index !== -1) draft.splice(index, 1);
        if ((action === "up" || action === "down") && index !== -1) {
          const swap = action === "up" ? index - 1 : index + 1;
          if (swap < 0 || swap >= draft.length) return;
          draft[index] = draft[swap];
          draft[swap] = id;
        }
      });
    });
    // The same change as the up and down buttons, in one gesture.
    makeSortable(ladder[0], "li.svcc-node:not(.is-unordered)", (from, to) => {
      change((draft) => {
        draft.splice(0, draft.length, ...moveItem(draft, from, to));
      });
    });
    phaseSelect.on("change", function () {
      current =
        orderPhases.find((phase) => phase.key === this.value) || orderPhases[0];
      renderOrder();
    });
    useDefault.on("click", function () {
      change((draft) => {
        draft.splice(0, draft.length, ...current.default);
      });
    });
    orderUndo.on("click", function () {
      const previous = histories[current.key].pop();
      if (!previous) return;
      drafts[current.key] = previous;
      renderOrder();
    });
    orderReset.on("click", function () {
      orderPhases.forEach((phase) => {
        drafts[phase.key] = phase.value.slice();
        histories[phase.key] = [];
      });
      renderOrder();
    });
    renderOrder();
  }

  // -------------------------------------------------------------------------------------
  // Attachments: one family at a time, and the attach / detach actions.
  // -------------------------------------------------------------------------------------
  if (!band.length) return;

  const serviceId = band.attr("data-service-id");
  const csrf = $("#csrf_token").val();

  const attButtons = band.find("[data-svcc-att]");
  const showFamily = (family) => {
    attButtons.each(function () {
      const on = this.getAttribute("data-svcc-att") === family;
      this.classList.toggle("active", on);
      this.setAttribute("aria-selected", on ? "true" : "false");
      this.tabIndex = on ? 0 : -1;
    });
    band.find("[data-svcc-att-panel]").each(function () {
      this.hidden = this.getAttribute("data-svcc-att-panel") !== family;
    });
    // The plugin rows come from the compose shelf, which may have been edited since: read it again.
    if (family === "plugin" || family === "all") syncPlugins();
  };
  attButtons.on("click", function () {
    showFamily(this.getAttribute("data-svcc-att"));
  });
  // Arrow keys move along the view switch, like the tab bar above the page.
  attButtons.on("keydown", function (event) {
    const keys = { ArrowRight: 1, ArrowLeft: -1 };
    if (!(event.key in keys)) return;
    event.preventDefault();
    const list = attButtons.toArray();
    const next =
      list[(list.indexOf(this) + keys[event.key] + list.length) % list.length];
    showFamily(next.getAttribute("data-svcc-att"));
    $(next).trigger("focus");
  });

  // -------------------------------------------------------------------------------------
  // Plugins as attachments: a plugin is attached to a service when it is enabled on it, and
  // Detach disables it. The compose shelf owns that state and its save contract (every posted
  // key of a row, the OFF fallback, the multi-key siblings), so the rows here are READ off the
  // shelf and Detach flips the shelf's own switch and submits the compose form -- the same
  // request as ticking the switch and pressing Save. Nothing new is posted, no route added.
  // A plugin whose row has no switch (always on, a picker, an opener) has no Detach: only a
  // link to its settings.
  // -------------------------------------------------------------------------------------
  const readShelfPlugins = (form) =>
    Array.from(form.querySelectorAll("[data-shelf-row]"))
      .map((row) => {
        const box = row.querySelector(".shelf-switch");
        const name = row.querySelector(".shelf-name");
        const link = row.querySelector("a.shelf-chevron");
        return {
          id: row.getAttribute("data-plugin") || "",
          name: name ? name.textContent.trim() : "",
          on: box ? box.checked : row.getAttribute("data-shelf-on") === "true",
          box: box && !box.disabled ? box : null,
          href: link ? link.getAttribute("href") : "",
          glyph: row.querySelector(".shelf-glyph"),
        };
      })
      .filter((plugin) => plugin.on && plugin.id);

  const pluginButton = (className, label, icon, attr) => {
    const button = document.createElement("button");
    button.type = "button";
    button.className = `btn btn-sm ${className}`;
    button.setAttribute("aria-label", label);
    button.setAttribute("title", label);
    button.setAttribute("data-svcc-plugin", attr);
    const glyph = document.createElement("i");
    glyph.className = `bx ${icon}`;
    glyph.setAttribute("aria-hidden", "true");
    button.appendChild(glyph);
    return button;
  };

  const pluginActions = (plugin, cell) => {
    if (plugin.href) {
      const open = document.createElement("a");
      open.className = "btn btn-sm btn-light btn-icon me-1";
      open.href = plugin.href;
      const label = t("service.config.attach.plugin_settings", {
        name: plugin.name,
        defaultValue: "Settings of {{name}}",
        interpolation: { escapeValue: false },
      });
      open.setAttribute("aria-label", label);
      open.setAttribute("title", label);
      const glyph = document.createElement("i");
      glyph.className = "bx bx-slider-alt";
      glyph.setAttribute("aria-hidden", "true");
      open.appendChild(glyph);
      cell.appendChild(open);
    }
    if (plugin.box && band.attr("data-readonly") !== "yes") {
      const detach = pluginButton(
        "btn-outline-danger btn-icon",
        t("service.config.attach.plugin_detach", {
          name: plugin.name,
          defaultValue: "Detach {{name}}: disable it on this service",
          interpolation: { escapeValue: false },
        }),
        "bx-unlink",
        plugin.id,
      );
      cell.appendChild(detach);
    }
  };

  const pluginRow = (plugin, withKind) => {
    const row = document.createElement("tr");
    row.className = "svcc-att-row svcc-plugin-row";
    row.setAttribute("data-plugin", plugin.id);
    const first = document.createElement("td");
    if (withKind) {
      const kind = document.createElement("span");
      kind.className = "svcc-all-type";
      const glyph = document.createElement("i");
      glyph.className = "bx bx-plug";
      glyph.setAttribute("aria-hidden", "true");
      kind.appendChild(glyph);
      kind.appendChild(
        document.createTextNode(
          t("service.config.attach.kind.plugin", { defaultValue: "Plugin" }),
        ),
      );
      first.appendChild(kind);
    } else if (plugin.glyph) {
      first.appendChild(plugin.glyph.cloneNode(true));
    }
    const name = document.createElement("td");
    name.className = "fw-semibold";
    name.textContent = plugin.name;
    const state = document.createElement("td");
    const badge = document.createElement("span");
    badge.className = "badge rounded-pill bg-label-bw-green";
    badge.textContent = t("service.config.attach.plugin_enabled", {
      defaultValue: "Enabled",
    });
    state.appendChild(badge);
    const actions = document.createElement("td");
    actions.className = "text-end";
    pluginActions(plugin, actions);
    [first, name, state, actions].forEach((cell) => row.appendChild(cell));
    return row;
  };

  function syncPlugins() {
    const form = document.getElementById("compose-form");
    const body = band.find("[data-svcc-plugin-body]")[0];
    const allBody = band.find("[data-svcc-all-body]")[0];
    if (!body || !allBody) return;
    band.find(".svcc-plugin-row").remove();
    const plugins = form ? readShelfPlugins(form) : [];
    band
      .find("[data-svcc-plugin-unavailable]")
      .toggleClass("d-none", Boolean(form));
    band
      .find("[data-svcc-plugin-empty]")
      .toggleClass("d-none", !form || plugins.length > 0);
    band
      .find("[data-svcc-plugin-table]")
      .toggleClass("d-none", plugins.length === 0);
    plugins.forEach((plugin) => {
      body.appendChild(pluginRow(plugin, false));
      // The All view carries the plugin as one more attachment, but not its glyph column.
      allBody.appendChild(pluginRow(plugin, true));
    });
    const total = allBody.querySelectorAll("tr").length;
    band.find('[data-svcc-count="plugin"]').text(plugins.length);
    band.find('[data-svcc-count="all"]').text(total);
    band.find("[data-svcc-all-empty]").toggleClass("d-none", total > 0);
    band.find("[data-svcc-all-table]").toggleClass("d-none", total === 0);
  }

  band.on("click", "[data-svcc-plugin]", function () {
    const form = document.getElementById("compose-form");
    const id = this.getAttribute("data-svcc-plugin");
    const plugin = form
      ? readShelfPlugins(form).find((entry) => entry.id === id)
      : null;
    if (!plugin || !plugin.box) return;
    if (
      !window.confirm(
        t("service.resources.confirm_detach_plugin", {
          plugin: plugin.name,
          service: serviceId,
          defaultValue:
            "Disable {{plugin}} on {{service}}? The page is saved with it, with any other unsaved change.",
          interpolation: { escapeValue: false },
        }),
      )
    )
      return;
    plugin.box.checked = false;
    plugin.box.dispatchEvent(new window.Event("change", { bubbles: true }));
    if (form.requestSubmit) form.requestSubmit();
    else form.submit();
  });

  // -------------------------------------------------------------------------------------
  // Upstream servers: the chip of a row opens the pool's servers (host, weight, role).
  // -------------------------------------------------------------------------------------
  const serverRole = (server) =>
    server.down
      ? t("service.config.servers.role_down", { defaultValue: "Down" })
      : server.backup
        ? t("service.config.servers.role_backup", { defaultValue: "Backup" })
        : t("service.config.servers.role_active", { defaultValue: "Active" });
  band.on("click", ".svcc-servers-chip", function () {
    let servers = [];
    try {
      servers = JSON.parse(this.getAttribute("data-svcc-servers") || "[]");
    } catch (e) {
      servers = [];
    }
    $("#svcc-servers-title").text(
      t("service.config.servers.title", {
        name: this.getAttribute("data-svcc-pool") || "",
        defaultValue: "Servers of {{name}}",
        interpolation: { escapeValue: false },
      }),
    );
    const body = $("#svcc-servers-body").empty();
    if (!servers.length) {
      body.append(
        $("<tr>").append(
          $("<td>", {
            colspan: 3,
            class: "text-muted",
            text: t("service.config.servers.none", {
              defaultValue: "No server",
            }),
          }),
        ),
      );
    }
    servers.forEach((server) => {
      body.append(
        $("<tr>")
          .append($("<td>").append($("<code>", { text: server.host })))
          .append($("<td>", { text: server.weight }))
          .append($("<td>", { text: serverRole(server) })),
      );
    });
    new bootstrap.Modal(document.getElementById("svcc-servers-modal")).show();
  });

  // -------------------------------------------------------------------------------------
  // Redirects past eight rows: search, status filter, selection with a bulk Detach, pager.
  // The rows are already in the page; this only shows some of them. Without it all are shown.
  // -------------------------------------------------------------------------------------
  const RD_PAGE = 10;
  // Which of the rows pass the search and the filter, and the page of those to show.
  const filterRedirects = (rows, query, code, page) => {
    const q = String(query || "")
      .trim()
      .toLowerCase();
    const matching = rows.filter(
      (row) =>
        (!q || row.text.indexOf(q) !== -1) && (!code || row.code === code),
    );
    const pages = Math.max(1, Math.ceil(matching.length / RD_PAGE));
    const at = Math.min(Math.max(1, page), pages);
    return {
      matching: matching,
      page: at,
      pages: pages,
      shown: matching.slice((at - 1) * RD_PAGE, at * RD_PAGE),
    };
  };
  const rdTools = band.find("[data-svcc-rd-tools]");
  if (rdTools.length) {
    const panel = rdTools.closest("[data-svcc-att-panel]");
    const rdRows = panel.find("tbody").children("tr").toArray();
    const rdState = { q: "", code: "", page: 1 };
    const selectedIds = () =>
      panel
        .find("[data-svcc-rd-sel]:checked")
        .map(function () {
          return this.getAttribute("data-svcc-rd-sel");
        })
        .get();
    const paintRedirects = () => {
      const result = filterRedirects(
        rdRows.map((row) => ({
          el: row,
          text: row.getAttribute("data-rd-text") || "",
          code: row.getAttribute("data-rd-code") || "",
        })),
        rdState.q,
        rdState.code,
        rdState.page,
      );
      rdState.page = result.page;
      rdRows.forEach((row) => {
        row.hidden = true;
      });
      result.shown.forEach((row) => {
        row.el.hidden = false;
      });
      panel
        .find("[data-svcc-rd-none]")
        .toggleClass("d-none", result.matching.length > 0);
      panel
        .find(".table-responsive")
        .toggleClass("d-none", result.matching.length === 0);
      const pager = panel.find("[data-svcc-rd-pager]");
      pager.toggleClass("d-none", result.pages < 2).empty();
      if (result.pages > 1) {
        const step = (delta, icon, label) =>
          $("<button>", {
            type: "button",
            class: "btn btn-sm btn-light",
            "data-svcc-rd-page": rdState.page + delta,
            "aria-label": label,
            disabled:
              rdState.page + delta < 1 || rdState.page + delta > result.pages,
          }).append($("<i>", { class: `bx ${icon}`, "aria-hidden": "true" }));
        pager
          .append(
            step(
              -1,
              "bx-chevron-left",
              t("service.config.attach.rd.previous", {
                defaultValue: "Previous page",
              }),
            ),
          )
          .append(
            $("<span>", {
              class: "svcc-rd-page",
              text: t("service.config.attach.rd.page", {
                page: result.page,
                pages: result.pages,
                defaultValue: "Page {{page}} of {{pages}}",
              }),
            }),
          )
          .append(
            step(
              1,
              "bx-chevron-right",
              t("service.config.attach.rd.next", { defaultValue: "Next page" }),
            ),
          );
      }
    };
    const paintSelection = () => {
      const ids = selectedIds();
      const rows = panel.find("[data-svcc-rd-sel]");
      panel
        .find("[data-svcc-rd-all]")
        .prop("checked", rows.length > 0 && ids.length === rows.length)
        .prop("indeterminate", ids.length > 0 && ids.length < rows.length);
      panel
        .find("[data-svcc-rd-bulk]")
        .prop("disabled", ids.length === 0)
        .find("[data-svcc-rd-bulk-label]")
        .text(
          t("service.config.attach.rd.detach_selected", {
            count: ids.length,
            defaultValue: "Detach selected ({{count}})",
          }),
        );
    };
    panel.find("[data-svcc-rd-q]").on("input", function () {
      rdState.q = this.value;
      rdState.page = 1;
      paintRedirects();
    });
    panel.find("[data-svcc-rd-code]").on("change", function () {
      rdState.code = this.value;
      rdState.page = 1;
      paintRedirects();
    });
    panel.on("click", "[data-svcc-rd-page]", function () {
      rdState.page = Number(this.getAttribute("data-svcc-rd-page"));
      paintRedirects();
      panel.find("[data-svcc-rd-page]:not(:disabled)").first().trigger("focus");
    });
    // "Select all" takes the rows that pass the search and the filter, not the ones hidden by them.
    panel.find("[data-svcc-rd-all]").on("change", function () {
      const on = this.checked;
      panel.find("[data-svcc-rd-sel]").each(function () {
        const row = this.closest("tr");
        if (!row.hidden || !on) this.checked = on;
      });
      paintSelection();
    });
    panel.on("change", "[data-svcc-rd-sel]", paintSelection);
    panel.find("[data-svcc-rd-bulk]").on("click", function () {
      const ids = selectedIds();
      if (!ids.length) return;
      if (
        !window.confirm(
          t("service.resources.confirm_detach_redirects", {
            count: ids.length,
            service: serviceId,
            defaultValue:
              "Detach the selected redirects ({{count}}) from {{service}}?",
          }),
        )
      )
        return;
      const form = $("<form>", {
        method: "POST",
        action: `${window.location.pathname}/resources/detach`,
      })
        .append(
          $("<input>", { type: "hidden", name: "csrf_token", value: csrf }),
        )
        .append(
          $("<input>", { type: "hidden", name: "family", value: "redirect" }),
        );
      ids.forEach((id) => {
        form.append(
          $("<input>", { type: "hidden", name: "resource_id", value: id }),
        );
      });
      form.appendTo("body").trigger("submit");
    });
    paintRedirects();
    paintSelection();
  }

  if (attButtons.length) showFamily(attButtons.first().attr("data-svcc-att"));

  // One whole sentence per family, each with its own English default.
  const DETACH_CONFIRM = {
    certificate: {
      key: "service.resources.confirm_detach_certificate",
      text: "Detach this certificate from {{service}}?",
    },
    redirect: {
      key: "service.resources.confirm_detach_redirect",
      text: "Detach this redirect from {{service}}?",
    },
    upstream: {
      key: "service.resources.confirm_detach_upstream",
      text: "Detach this upstream from {{service}}?",
    },
    workflow: {
      key: "service.resources.confirm_detach_workflow",
      text: "Detach this workflow from {{service}}?",
    },
    template: {
      key: "service.resources.confirm_detach_template",
      text: "Detach this template from {{service}}?",
    },
    resource: {
      key: "service.resources.confirm_detach",
      text: "Detach this resource from {{service}}?",
    },
  };

  band.on("click", ".detach-resource", function () {
    const button = $(this);
    const family = button.data("family");
    // One whole sentence per family: the noun phrase (with its article) is part of the
    // translation, so gender and case never depend on a word spliced in from another key.
    const detach = DETACH_CONFIRM[family] || DETACH_CONFIRM.resource;
    if (
      !window.confirm(
        t(detach.key, { service: serviceId, defaultValue: detach.text }),
      )
    )
      return;

    $("<form>", {
      method: "POST",
      action: `${window.location.pathname}/resources/detach`,
    })
      .append($("<input>", { type: "hidden", name: "csrf_token", value: csrf }))
      .append($("<input>", { type: "hidden", name: "family", value: family }))
      .append(
        $("<input>", {
          type: "hidden",
          name: "resource_id",
          value: button.attr("data-resource-id"),
        }),
      )
      .append(
        $("<input>", {
          type: "hidden",
          name: "match_path",
          value: button.closest(".resource-chip").attr("data-match-path") || "",
        }),
      )
      .appendTo("body")
      .trigger("submit");
  });

  // -------------------------------------------------------------------------------------
  // Attach dialog, with the server-side conflict rules surfaced before the round trip.
  // -------------------------------------------------------------------------------------
  const candidates = JSON.parse($("#attach-candidates").text() || "{}");
  const conflicts = JSON.parse($("#attach-conflicts").text() || "{}");
  const claimedPaths = conflicts.paths || {};

  const candidateRow = (family, id) =>
    (candidates[family] || []).find((row) => String(row.id) === String(id));

  // db_methods/locations.py:96-108, both of its loops and in its order: an attached resource
  // first, then the service's own inline settings. The incoming resource's own claims are
  // skipped exactly as location_conflict skips them (:96 passes it as exclude_resource_id),
  // so re-attaching a pool onto the path it already holds is not reported as a conflict.
  function pathConflict(path, resourceId) {
    // hasOwnProperty, not a bare lookup: match_path is typed by hand, and "constructor" or
    // "toString" would otherwise resolve off Object.prototype and block a legal attach.
    const claim = Object.prototype.hasOwnProperty.call(claimedPaths, path)
      ? claimedPaths[path]
      : null;
    if (!claim) return "";
    if (claim.resource_id && claim.resource_id === String(resourceId))
      return "";
    if (claim.kind === "inline") {
      return t("service.resources.conflict.inline", {
        service: serviceId,
        path: path,
        family: claim.name,
        defaultValue:
          "{{service}} already serves {{path}} through its own “{{family}}” settings. Clear those settings for {{path}}, or use a different path.",
      });
    }
    return t(
      claim.kind === "redirect"
        ? "service.resources.conflict.resource_redirect"
        : "service.resources.conflict.resource_upstream",
      {
        service: serviceId,
        path: path,
        name: claim.name,
        defaultValue:
          claim.kind === "redirect"
            ? "{{service}} already serves {{path}} through the redirect “{{name}}”. Detach “{{name}}”, or give one of them a different path."
            : "{{service}} already serves {{path}} through the upstream “{{name}}”. Detach “{{name}}”, or give one of them a different path.",
      },
    );
  }

  function evaluateConflicts() {
    const family = $("#attach-family").val();
    const row = candidateRow(family, $("#attach-resource-id").val());
    let blocking = "";
    let warning = "";

    if (row && family === "upstream") {
      // A stream pool has no path at all (db_methods/upstreams.py:120-133), so the path box
      // would be a lie; what it can collide with is the one stream pool a service may carry.
      const isStream = row.protocol === "stream";
      $("#attach-match-path-row").toggleClass("d-none", isStream);
      if (isStream) {
        const held = conflicts.stream_upstream;
        if (held && String(held.id) !== String(row.id)) {
          blocking = t("service.resources.conflict.stream", {
            service: serviceId,
            name: held.name,
            defaultValue:
              "A stream service proxies every connection to a single backend, and {{service}} already uses the upstream “{{name}}”. Detach it first.",
          });
        } else if (
          // db_methods/upstreams.py:134-141 -- the pool would TAKE THE PLACE of an inline
          // REVERSE_PROXY_HOST on a stream service, so the attach is refused rather than
          // silently overriding it. Reverse proxy only: that branch consults
          // LOCATION_SETTINGS["reverse proxy"], not gRPC and not redirect.
          Object.values(claimedPaths).some(
            (claim) =>
              claim.kind === "inline" && claim.name === "reverse proxy",
          )
        ) {
          blocking = t("service.resources.conflict.stream_inline", {
            service: serviceId,
            defaultValue:
              "{{service}} already has its own backend in REVERSE_PROXY_HOST. Clear that setting to let the upstream take over.",
          });
        }
      } else {
        blocking = pathConflict($("#attach-match-path").val() || "/", row.id);
      }
    } else if (row && family === "redirect") {
      blocking = pathConflict(row.from_path, row.id);
    } else if (row && family === "certificate") {
      const primary = conflicts.primary_certificate;
      if (
        $("#attach-primary").is(":checked") &&
        primary &&
        String(primary.id) !== String(row.id)
      ) {
        warning = t("service.resources.conflict.primary", {
          name: primary.name,
          defaultValue:
            "“{{name}}” is currently the primary certificate for this service and will be demoted without further warning. The primary is the one actually deployed.",
        });
      }
    }

    $("#attach-conflict").text(blocking).toggleClass("d-none", !blocking);
    $("#attach-primary-warning").text(warning).toggleClass("d-none", !warning);
    // A blocking message is a refusal the API would issue anyway. The primary demotion is not
    // a refusal -- it succeeds and silently changes which certificate is served -- so it warns
    // and never disables Attach.
    $("#attach-submit").prop("disabled", Boolean(blocking));
  }

  $("#attach-resource-modal").on(
    "change input",
    "#attach-resource-id, #attach-match-path, #attach-primary",
    evaluateConflicts,
  );

  band.on("click", ".attach-resource", function () {
    const family = $(this).data("family");
    const rows = candidates[family] || [];

    $("#attach-family").val(family);
    // Reset state left over from a previous open -- d-none only hides the row, it
    // doesn't clear the input, so a stale path/checkbox would otherwise ride along
    // into an unrelated family's submission.
    $("#attach-match-path").val("/");
    $("#attach-primary").prop("checked", false);
    $("#attach-match-path-row").toggleClass("d-none", family !== "upstream");
    $("#attach-primary-row").toggleClass("d-none", family !== "certificate");

    const select = $("#attach-resource-id").empty();
    rows.forEach((row) => {
      select.append(
        $("<option>", {
          value: row.id,
          text: row.name || row.common_name || row.to_url || row.id,
        }),
      );
    });
    if (!rows.length) {
      select.append(
        $("<option>", {
          value: "",
          text: t("service.resources.nothing_available", {
            defaultValue: "Nothing available to attach.",
          }),
          disabled: true,
          selected: true,
        }),
      );
    }

    evaluateConflicts();

    new bootstrap.Modal(
      document.getElementById("attach-resource-modal"),
    ).show();
  });
});
