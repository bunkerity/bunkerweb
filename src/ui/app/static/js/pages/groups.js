// Same rules as the server's validate_resource_value (common/utils/resource_validation.py), so a
// value the API would refuse is flagged where it is typed instead of failing the whole save.
function bwResourceValueValid(kind, value) {
  if (!value || /\s/.test(value)) return false;
  if (kind === "ip") {
    const [address, prefix, extra] = value.split("/");
    if (
      extra !== undefined ||
      (prefix !== undefined && !/^\d{1,3}$/.test(prefix))
    )
      return false;
    const octet = "(25[0-5]|2[0-4]\\d|1\\d\\d|[1-9]?\\d)";
    if (new RegExp(`^${octet}(\\.${octet}){3}$`).test(address))
      return prefix === undefined || Number(prefix) <= 32;
    if (!address.includes(":") || !/^[0-9a-fA-F:.]+$/.test(address))
      return false;
    try {
      new URL(`http://[${address}]/`);
    } catch (_error) {
      return false;
    }
    return prefix === undefined || Number(prefix) <= 128;
  }
  if (kind === "country") return /^[A-Za-z]{2}$/.test(value);
  if (kind === "asn") return /^(as)?\d+$/i.test(value);
  return true; // rdns, user_agent, uri: any whitespace-free token
}

// Columns menu for a static table: `data-columns-hidden` lists the column indexes hidden until
// the operator picks columns, `data-columns-key` the localStorage key that keeps the choice.
function bwStaticTableColumns(table, menu, translate) {
  if (!table || !menu) return;
  const key = table.dataset.columnsKey;
  const headCells = Array.from(table.querySelectorAll("thead th"));
  const toggleable = headCells
    .map((cell, index) => index)
    .filter((index) => index < headCells.length - 1);
  const defaults = (table.dataset.columnsHidden || "")
    .split(/\s+/)
    .filter(Boolean)
    .map(Number);
  let hidden;
  try {
    const stored = localStorage.getItem(key);
    hidden = new Set(
      (stored === null ? defaults : JSON.parse(stored)).filter((index) =>
        toggleable.includes(index),
      ),
    );
  } catch (_error) {
    hidden = new Set(defaults);
  }
  const list = menu.querySelector(".res-columns-list");
  const apply = () => {
    table
      .querySelectorAll("tr")
      .forEach((row) =>
        toggleable.forEach((index) =>
          row.cells[index]?.classList.toggle("d-none", hidden.has(index)),
        ),
      );
    try {
      localStorage.setItem(key, JSON.stringify([...hidden]));
    } catch (_error) {
      // Private mode: the choice just does not persist.
    }
    const visible = toggleable.length - hidden.size;
    const count = menu.querySelector(".res-columns-count");
    if (count)
      count.textContent = translate(
        "table_system.column_count",
        `${visible} of ${toggleable.length}`,
        { visible, total: toggleable.length },
      );
    list?.replaceChildren(
      ...toggleable.map((index) => {
        const label = document.createElement("label");
        label.className = "dropdown-item d-flex align-items-center gap-2";
        const box = document.createElement("input");
        box.type = "checkbox";
        box.checked = !hidden.has(index);
        // At least one column always stays visible.
        box.disabled = box.checked && visible === 1;
        box.addEventListener("change", () => {
          if (box.checked) hidden.delete(index);
          else hidden.add(index);
          apply();
        });
        const text = document.createElement("span");
        text.textContent = headCells[index].textContent.trim();
        label.append(box, text);
        return label;
      }),
    );
  };
  menu.querySelector(".res-columns-all")?.addEventListener("click", () => {
    hidden.clear();
    apply();
  });
  apply();
}

document.addEventListener("DOMContentLoaded", () => {
  const dataElement = document.getElementById("resource-groups-data");
  const groups = new Map(
    JSON.parse(dataElement?.value || "[]").map((group) => [group.id, group]),
  );
  const compat = JSON.parse(
    document.getElementById("resource-groups-compat")?.value || "{}",
  );
  const kindPlugins = compat.kinds || {};
  const pluginLabels = compat.labels || {};
  const rows = Array.from(document.querySelectorAll(".resource-group-row"));
  const editor = document.getElementById("resource-group-editor");
  const editorModal = editor
    ? bootstrap.Modal.getOrCreateInstance(editor)
    : null;
  const kindCards = document.getElementById("resource-group-kind-cards");
  const kindTemplate = document.getElementById("resource-group-kind-template");
  const emptyKinds = document.getElementById("resource-group-entry-empty");
  const kindsError = document.getElementById("resource-group-kinds-error");
  const entriesInput = document.getElementById("resource-group-entries");
  const aliasInput = document.getElementById("resource-group-alias");
  const descriptionInput = document.getElementById(
    "resource-group-description",
  );
  const groupIdInput = document.getElementById("resource-group-id");
  const maxEntries = 5000;
  let cardSequence = 0;
  const translate = (key, fallback, options = {}) =>
    typeof i18next === "undefined"
      ? fallback
      : i18next.t(key, { defaultValue: fallback, ...options });

  function showModal(modal, element, trigger) {
    if (!modal || !element) return;
    if (trigger instanceof HTMLElement) {
      element.addEventListener(
        "hidden.bs.modal",
        () => {
          if (trigger.isConnected) trigger.focus();
        },
        { once: true },
      );
    }
    modal.show(trigger);
  }

  // Kinds and values editor: one card per kind (a kind picker, a values field, a chip per value). The
  // API keeps one flat entries list, so the cards are built from it here and flattened again on save.
  const resourceKinds = Array.from(
    kindTemplate?.content.querySelectorAll(".resource-entry-kind option") || [],
  ).map((option) => option.value);
  const cardList = () =>
    Array.from(kindCards?.querySelectorAll("[data-kind-card]") || []);
  const chipsOf = (card) =>
    Array.from(card.querySelectorAll(".resource-value-chip"));
  const cardKind = (card) => card.querySelector(".resource-entry-kind").value;
  const totalValues = () =>
    cardList().reduce((count, card) => count + chipsOf(card).length, 0);

  function syncKinds() {
    if (emptyKinds) emptyKinds.hidden = cardList().length > 0;
    if (kindsError && totalValues()) kindsError.hidden = true;
  }

  function setCardError(card, message = "") {
    const error = card.querySelector(".resource-kind-error");
    error.textContent = message;
    error.hidden = !message;
  }

  const invalidMessage = (kind, values) =>
    translate(
      `resource_groups.invalid_values_${kind}`,
      `Not a valid ${kind} value, not added: ${values.join(", ")}`,
      { values: values.join(", ") },
    );

  // The icon and the "Used by" line follow the picked kind.
  function syncKindCard(card) {
    const select = card.querySelector(".resource-entry-kind");
    const option = Array.from(select.options).find(
      (candidate) => candidate.value === select.value,
    );
    card.querySelector(".resource-kind-icon").className =
      `bx ${option?.getAttribute("data-icon") || "bx-layer"} resource-kind-icon`;
    const plugins = (kindPlugins[select.value] || [])
      .map((plugin) => pluginLabels[plugin] || plugin)
      .join(", ");
    card.querySelector(".resource-kind-uses").textContent = plugins
      ? translate("resource_groups.kind_used_by", `Used by ${plugins}`, {
          plugins,
        })
      : "";
  }

  function addChip(card, value, comment = "") {
    const chip = document.createElement("span");
    chip.className = "tag-chip resource-value-chip";
    chip.setAttribute("role", "listitem");
    chip.dataset.value = value;
    chip.dataset.comment = comment;
    if (comment) chip.setAttribute("title", comment);
    const text = document.createElement("code");
    text.textContent = value;
    const remove = document.createElement("button");
    remove.type = "button";
    remove.className = "resource-value-remove";
    remove.setAttribute(
      "aria-label",
      translate("resource_groups.remove_value", `Remove ${value}`, { value }),
    );
    const icon = document.createElement("i");
    icon.className = "bx bx-x";
    icon.setAttribute("aria-hidden", "true");
    remove.append(icon);
    chip.append(text, remove);
    card.querySelector(".resource-kind-tags").append(chip);
    return chip;
  }

  function addKindCard(kind = null) {
    if (!kindCards || !kindTemplate) return null;
    const used = new Set(cardList().map(cardKind));
    const card = kindTemplate.content.firstElementChild.cloneNode(true);
    const select = card.querySelector(".resource-entry-kind");
    select.value =
      kind || resourceKinds.find((name) => !used.has(name)) || "ip";
    const number = cardSequence++;
    const input = card.querySelector(".resource-kind-input");
    select.id = `resource-kind-${number}`;
    input.id = `resource-kind-values-${number}`;
    card
      .querySelector(".resource-kind-head label")
      .setAttribute("for", select.id);
    card
      .querySelector(".resource-kind-values label")
      .setAttribute("for", input.id);
    kindCards.append(card);
    syncKindCard(card);
    syncKinds();
    return card;
  }

  // Values typed or imported: split on comma, semicolon, tab and newline. A value the server would
  // refuse is named and left in the box, never dropped; a duplicate only flashes its chip.
  // Returns what is left for the box.
  function addValues(card, raw) {
    const kind = cardKind(card);
    const parsed = String(raw || "")
      .split(/[\r\n,;\t]+/)
      .map((value) => value.trim())
      .filter(Boolean);
    const invalid = parsed.filter(
      (value) => !bwResourceValueValid(kind, value),
    );
    const present = new Map(
      chipsOf(card).map((chip) => [chip.dataset.value, chip]),
    );
    const fresh = [
      ...new Set(
        parsed.filter(
          (value) => bwResourceValueValid(kind, value) && !present.has(value),
        ),
      ),
    ];
    if (totalValues() + fresh.length > maxEntries) {
      setCardError(
        card,
        translate(
          "resource_groups.max_entries",
          `A resource group cannot contain more than ${maxEntries} entries.`,
          { max: maxEntries },
        ),
      );
      return parsed;
    }
    parsed.forEach((value) => {
      const chip = present.get(value);
      if (!chip) return;
      chip.classList.remove("is-flash");
      void chip.offsetWidth;
      chip.classList.add("is-flash");
    });
    fresh.forEach((value) => addChip(card, value));
    setCardError(card, invalid.length ? invalidMessage(kind, invalid) : "");
    syncKinds();
    return invalid;
  }

  function commitInput(card) {
    const input = card.querySelector(".resource-kind-input");
    const left = addValues(card, input.value);
    input.value = left.join("\n");
    return left;
  }

  // Cards from a flat entries list: one card per kind, first appearance first; a comment rides on its chip.
  function fillCards(entries) {
    kindCards.replaceChildren();
    const byKind = new Map();
    (Array.isArray(entries) ? entries : []).forEach((entry) => {
      if (!resourceKinds.includes(entry?.kind)) return;
      if (!byKind.has(entry.kind)) byKind.set(entry.kind, []);
      byKind.get(entry.kind).push(entry);
    });
    byKind.forEach((list, kind) => {
      const card = addKindCard(kind);
      list.forEach((entry) =>
        addChip(card, String(entry.value ?? ""), String(entry.comment || "")),
      );
    });
    syncKinds();
  }

  function setEditorTitle(group) {
    const title = document.getElementById("resource-group-editor-title");
    if (title)
      title.textContent = group
        ? translate("resource_groups.editor_edit", `Edit @${group.name}`, {
            name: group.name,
          })
        : translate("resource_groups.editor_new", "New resource group");
  }

  function openEditor(groupId = null, trigger = null) {
    const group = groupId ? groups.get(groupId) : null;
    if (!editorModal || !kindCards) return;
    groupIdInput.value = group?.id || "";
    aliasInput.value = group?.name || "";
    aliasInput.readOnly = Boolean(group);
    descriptionInput.value = group?.description || "";
    fillCards(group?.entries || []);
    if (!group || !cardList().length) addKindCard("ip");
    kindsError.hidden = true;
    setEditorTitle(group);
    showModal(editorModal, editor, trigger);
  }

  // Values dialog: every entry of the group, one tab per kind, with its comment. Built from the
  // same data the editor reads, with text nodes only (values are operator input).
  const valuesModalElement = document.getElementById(
    "resource-group-values-modal",
  );
  const valuesState = { group: null, kind: "all", query: "" };
  // One whole sentence per kind (`resource_groups.invalid_values_<kind>`), never a spliced noun.
  const kindLabel = (kind) =>
    translate(`resource_groups.kind_label.${kind}`, kind);

  function renderValues() {
    const { group, kind, query } = valuesState;
    const list = document.getElementById("resource-values-list");
    const entries = (group?.entries || []).filter(
      (entry) =>
        (kind === "all" || entry.kind === kind) &&
        (!query ||
          `${entry.value} ${entry.comment || ""}`
            .toLocaleLowerCase()
            .includes(query)),
    );
    list.replaceChildren();
    entries.forEach((entry) => {
      const item = document.createElement("li");
      item.className = "d-flex flex-wrap align-items-baseline gap-2";
      const value = document.createElement("code");
      value.textContent = entry.value;
      item.append(value);
      if (kind === "all") {
        const chip = document.createElement("span");
        chip.className = "tag-chip";
        chip.textContent = kindLabel(entry.kind);
        item.append(chip);
      }
      if (entry.comment) {
        const comment = document.createElement("span");
        comment.className = "text-muted small";
        comment.textContent = `— ${entry.comment}`;
        item.append(comment);
      }
      list.append(item);
    });
    document.getElementById("resource-values-empty").hidden =
      entries.length > 0;
    const plugins = (kind === "all" ? kindsOf(group) : [kind]).flatMap(
      (name) => kindPlugins[name] || [],
    );
    document.getElementById("resource-values-compat").textContent =
      plugins.length
        ? translate(
            "resource_groups.values_compat",
            `Compatible with: ${[...new Set(plugins)].join(", ")}`,
            {
              plugins: [...new Set(plugins)]
                .map((plugin) => pluginLabels[plugin] || plugin)
                .join(", "),
            },
          )
        : "";
  }

  const kindsOf = (group) => [
    ...new Set((group?.entries || []).map((entry) => entry.kind)),
  ];

  function renderKindTabs() {
    const tabs = document.getElementById("resource-values-kinds");
    tabs.replaceChildren();
    const make = (kind, label, total) => {
      const button = document.createElement("button");
      button.type = "button";
      button.className = `nav-link d-flex justify-content-between gap-3${valuesState.kind === kind ? " active" : ""}`;
      button.setAttribute("role", "tab");
      button.setAttribute("aria-selected", String(valuesState.kind === kind));
      const text = document.createElement("span");
      text.textContent = label;
      const number = document.createElement("span");
      number.textContent = String(total);
      button.append(text, number);
      button.addEventListener("click", () => {
        valuesState.kind = kind;
        renderKindTabs();
        renderValues();
      });
      tabs.append(button);
    };
    const entries = valuesState.group?.entries || [];
    make("all", translate("resource_groups.all_kinds", "All"), entries.length);
    kindsOf(valuesState.group).forEach((kind) =>
      make(
        kind,
        kindLabel(kind),
        entries.filter((entry) => entry.kind === kind).length,
      ),
    );
  }

  function openValues(groupId, trigger) {
    const group = groups.get(groupId);
    if (!group || !valuesModalElement) return;
    valuesState.group = group;
    valuesState.kind = "all";
    valuesState.query = "";
    document.getElementById("resource-values-filter").value = "";
    document.getElementById("resource-group-values-modal-title").textContent =
      translate("resource_groups.values_title", `Values of @${group.name}`, {
        name: `@${group.name}`,
      });
    renderKindTabs();
    renderValues();
    showModal(
      bootstrap.Modal.getOrCreateInstance(valuesModalElement),
      valuesModalElement,
      trigger,
    );
  }

  document
    .getElementById("resource-values-filter")
    ?.addEventListener("input", (event) => {
      valuesState.query = event.target.value.trim().toLocaleLowerCase();
      renderValues();
    });
  document
    .getElementById("resource-values-copy")
    ?.addEventListener("click", async (event) => {
      const { group, kind, query } = valuesState;
      const text = (group?.entries || [])
        .filter(
          (entry) =>
            (kind === "all" || entry.kind === kind) &&
            (!query || entry.value.toLocaleLowerCase().includes(query)),
        )
        .map((entry) => entry.value)
        .join("\n");
      const button = event.currentTarget;
      try {
        await navigator.clipboard.writeText(text);
        const label = button.querySelector("span");
        const previous = label?.textContent;
        if (label)
          label.textContent = translate(
            "resource_groups.values_copied",
            "Copied",
          );
        setTimeout(() => {
          if (label && previous) label.textContent = previous;
        }, 1500);
      } catch (error) {
        // Clipboard refused (insecure context): nothing to copy into, nothing to report.
      }
    });

  rows.forEach((row) => {
    row
      .querySelectorAll(".resource-group-values-open")
      .forEach((button) =>
        button.addEventListener("click", (event) =>
          openValues(row.dataset.groupId, event.currentTarget),
        ),
      );
    row
      .querySelector(".resource-group-edit")
      ?.addEventListener("click", (event) =>
        openEditor(row.dataset.groupId, event.currentTarget),
      );
    row
      .querySelector(".resource-group-clone")
      ?.addEventListener("click", (event) => {
        const group = groups.get(row.dataset.groupId);
        document.getElementById("resource-group-clone-source").value = group.id;
        document.getElementById("resource-group-clone-alias").value =
          `${group.name}-copy`.slice(0, 64);
        document.getElementById("resource-group-clone-copy").textContent =
          translate(
            "resource_groups.clone_copy",
            `Create an editable copy of @${group.name}.`,
            { name: group.name },
          );
        const modalElement = document.getElementById(
          "resource-group-clone-modal",
        );
        showModal(
          bootstrap.Modal.getOrCreateInstance(modalElement),
          modalElement,
          event.currentTarget,
        );
      });
    row
      .querySelector(".resource-group-delete")
      ?.addEventListener("click", (event) => {
        const group = groups.get(row.dataset.groupId);
        document.getElementById("resource-group-delete-id").value = group.id;
        document.getElementById("resource-group-delete-copy").textContent =
          translate(
            "resource_groups.delete_confirm",
            `Delete @${group.name}? This cannot be undone.`,
            { name: group.name },
          );
        const modalElement = document.getElementById(
          "resource-group-delete-modal",
        );
        showModal(
          bootstrap.Modal.getOrCreateInstance(modalElement),
          modalElement,
          event.currentTarget,
        );
      });
    row
      .querySelector(".resource-group-usage")
      ?.addEventListener("click", async (event) => {
        const modalElement = document.getElementById(
          "resource-group-usage-modal",
        );
        const modal = bootstrap.Modal.getOrCreateInstance(modalElement);
        const loading = document.getElementById("resource-group-usage-loading");
        const error = document.getElementById("resource-group-usage-error");
        const empty = document.getElementById("resource-group-usage-empty");
        const list = document.getElementById("resource-group-reference-list");
        loading.hidden = false;
        error.hidden = true;
        empty.hidden = true;
        list.hidden = true;
        list.replaceChildren();
        showModal(modal, modalElement, event.currentTarget);
        try {
          const response = await fetch(row.dataset.referencesUrl, {
            headers: { "X-Requested-With": "XMLHttpRequest" },
          });
          const payload = await response.json();
          if (!response.ok)
            throw new Error(
              payload.message ||
                translate(
                  "resource_groups.references_error",
                  "Could not load references",
                ),
            );
          payload.references.forEach((reference) => {
            const item = document.createElement("li");
            item.className =
              "list-group-item px-0 d-flex flex-wrap align-items-center gap-2";
            // Scope first (a service, a template or the global configuration), then the setting.
            const scope = document.createElement("span");
            if (reference.scope === "service") {
              scope.className = "svc-code";
              scope.textContent = reference.service_id;
            } else if (reference.scope === "template") {
              scope.className = "svc-scope";
              scope.textContent = translate(
                "resource_groups.template_configuration",
                `Template ${reference.template_id}`,
                { template: reference.template_id },
              );
            } else {
              scope.className = "svc-scope";
              scope.textContent = translate(
                "resource_groups.global_configuration",
                "Global configuration",
              );
            }
            const setting = document.createElement("code");
            setting.textContent =
              reference.setting_id +
              (reference.suffix ? `_${reference.suffix}` : "");
            item.append(scope, setting);
            list.appendChild(item);
          });
          empty.hidden = Boolean(payload.references.length);
          list.hidden = !payload.references.length;
        } catch (exception) {
          error.textContent = exception.message;
          error.hidden = false;
        } finally {
          loading.hidden = true;
        }
      });
  });

  document
    .getElementById("resource-group-new")
    ?.addEventListener("click", (event) =>
      openEditor(null, event.currentTarget),
    );
  document
    .getElementById("resource-group-empty-new")
    ?.addEventListener("click", (event) =>
      openEditor(null, event.currentTarget),
    );
  document
    .getElementById("resource-group-add-kind")
    ?.addEventListener("click", () =>
      addKindCard()?.querySelector(".resource-entry-kind").focus(),
    );

  kindCards?.addEventListener("click", (event) => {
    const card = event.target.closest("[data-kind-card]");
    if (!card) return;
    if (event.target.closest("[data-remove-kind]")) {
      card.remove();
      syncKinds();
      document.getElementById("resource-group-add-kind")?.focus();
    } else if (event.target.closest(".resource-value-remove")) {
      event.target.closest(".resource-value-chip").remove();
      card.querySelector(".resource-kind-input").focus();
    } else if (event.target.closest(".resource-kind-add")) {
      commitInput(card);
      card.querySelector(".resource-kind-input").focus();
    } else if (event.target.closest(".resource-kind-import")) {
      card.querySelector(".resource-kind-file").click();
    }
  });

  kindCards?.addEventListener("keydown", (event) => {
    if (event.key !== "Enter" || !event.target.closest(".resource-kind-input"))
      return;
    // Enter adds the typed values; it must not submit the editor behind them.
    event.preventDefault();
    commitInput(event.target.closest("[data-kind-card]"));
  });

  kindCards?.addEventListener("change", async (event) => {
    const card = event.target.closest("[data-kind-card]");
    if (!card) return;
    if (event.target.closest(".resource-entry-kind")) {
      syncKindCard(card);
      setCardError(card);
      return;
    }
    const picker = event.target.closest(".resource-kind-file");
    if (!picker) return;
    const file = picker.files?.[0];
    picker.value = "";
    if (!file) return;
    if (file.size > 256 * 1024) {
      setCardError(
        card,
        translate(
          "resource_groups.import_size",
          "TXT/CSV imports are limited to 256 KiB.",
        ),
      );
      return;
    }
    if (!/\.(txt|csv)$/i.test(file.name)) {
      setCardError(
        card,
        translate(
          "resource_groups.import_extension",
          "Choose a .txt or .csv file.",
        ),
      );
      return;
    }
    addValues(card, await file.text());
  });

  // On save: values still in a box are added first, every chip is checked against its kind, and the
  // cards are flattened into the entries the API keeps (grouped by kind, in card order).
  document
    .getElementById("resource-group-form")
    ?.addEventListener("submit", (event) => {
      let blocked = null;
      cardList().forEach((card) => {
        const input = card.querySelector(".resource-kind-input");
        const pending = input.value.trim() ? commitInput(card) : [];
        const wrong = chipsOf(card)
          .map((chip) => chip.dataset.value)
          .filter((value) => !bwResourceValueValid(cardKind(card), value));
        if (wrong.length)
          setCardError(card, invalidMessage(cardKind(card), wrong));
        if ((pending.length || wrong.length) && !blocked) blocked = input;
      });
      if (blocked) {
        event.preventDefault();
        blocked.focus();
        return;
      }
      const byKind = new Map();
      cardList().forEach((card) => {
        const kind = cardKind(card);
        if (!byKind.has(kind)) byKind.set(kind, new Map());
        chipsOf(card).forEach((chip) => {
          if (!byKind.get(kind).has(chip.dataset.value))
            byKind
              .get(kind)
              .set(chip.dataset.value, chip.dataset.comment || "");
        });
      });
      const entries = [];
      byKind.forEach((values, kind) =>
        values.forEach((comment, value) =>
          entries.push({ kind, value, comment, order: entries.length + 1 }),
        ),
      );
      if (!entries.length) {
        event.preventDefault();
        kindsError.hidden = false;
        (
          cardList()[0]?.querySelector(".resource-kind-input") ||
          document.getElementById("resource-group-add-kind")
        )?.focus();
        return;
      }
      entriesInput.value = JSON.stringify(entries);
    });

  // A refused save comes back with what was posted (js/components/form-retry.js refills the plain
  // fields and reopens the modal); the cards are built here, so this rebuilds them from the posted
  // JSON and puts the editor back in the create/edit state it was posted from (QA-UI M28).
  document
    .getElementById("resource-group-form")
    ?.addEventListener("bw:form-retry", (event) => {
      const fields = event.detail?.fields || {};
      const group = fields.group_id ? groups.get(fields.group_id) : null;
      let entries = [];
      try {
        entries = JSON.parse(fields.entries || "[]");
      } catch (_error) {
        entries = [];
      }
      aliasInput.readOnly = Boolean(group);
      fillCards(entries);
      if (!cardList().length) addKindCard("ip");
      setEditorTitle(group);
    });

  const search = document.getElementById("resource-groups-search");
  const count = document.getElementById("resource-groups-count");
  function filterRows() {
    const query = search.value.trim().toLocaleLowerCase();
    let visible = 0;
    rows.forEach((row) => {
      const group = groups.get(row.dataset.groupId);
      // Name, description and kinds are in the row; the values only live in the data.
      const values = (group?.entries || [])
        .map((entry) => `${entry.value} ${entry.comment || ""}`)
        .join(" ");
      const matches = `${row.textContent} ${values}`
        .toLocaleLowerCase()
        .includes(query);
      row.hidden = !matches;
      if (matches) visible += 1;
    });
    if (count)
      count.textContent = translate(
        "resource_groups.showing_count",
        `Showing ${visible} of ${rows.length} groups`,
        { visible, total: rows.length },
      );
  }
  bwStaticTableColumns(
    document.querySelector(".resource-groups-table"),
    document.querySelector(".res-columns-menu"),
    translate,
  );
  search?.addEventListener("input", filterRows);
  document
    .getElementById("resource-groups-search-clear")
    ?.addEventListener("click", () => {
      search.value = "";
      filterRows();
      search.focus();
    });
});
