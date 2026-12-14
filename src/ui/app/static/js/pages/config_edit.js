// Shared by the console preview and the full editor; advisory, never a save gate.
window.BWConfigLint = (code, configType) => {
  if (/^(MODSEC|CRS)/i.test(configType)) return [];
  const t = window.i18next?.t || ((key) => key);
  const annotations = [];
  const add = (row, key) =>
    annotations.push({
      row,
      column: 0,
      type: "warning",
      text: t(`configs.console.lint_${key}`),
    });
  const braces = [];
  let quote = "",
    escaped = false,
    quoteRow = 0;
  code.split("\n").forEach((raw, row) => {
    let line = "";
    for (let i = 0; i < raw.length; i++) {
      const char = raw[i];
      if (escaped) {
        escaped = false;
        line += "x";
        continue;
      }
      if (char === "\\") {
        escaped = true;
        continue;
      }
      if (quote) {
        if (char === quote) quote = "";
        continue;
      }
      if (char === "#") break;
      if (char === '"' || char === "'") {
        quote = char;
        quoteRow = row;
        line += "x";
        continue;
      }
      if (char === "$" && raw[i + 1] === "{") {
        const end = raw.indexOf("}", i + 2);
        if (end !== -1) {
          line += "x";
          i = end;
          continue;
        }
      }
      line += char;
      if (char === "{") braces.push(row);
      if (char === "}") {
        if (braces.length) braces.pop();
        else add(row, "unexpected_brace");
      }
    }
    // shortcut: line-ending heuristic, use nginx -t for authoritative multiline syntax checks.
    if (line.trim() && !quote && !escaped && !/[;{}]$/.test(line.trim()))
      add(row, "semicolon");
    escaped = false;
  });
  if (quote) add(quoteRow, "quote");
  braces.forEach((row) => add(row, "brace"));
  return annotations;
};

$(document).ready(function () {
  if (!$("#config-value").length) return;
  const isReadOnly = $("#is-read-only").val().trim() === "True";
  let selectedService = $("#selected-service").val().trim();
  const originalService = selectedService;
  let selectedType = $("#selected-type").val().trim();
  const originalType = selectedType;
  const useModsecurityGlobalCrs =
    ($("#use-modsecurity-global-crs").val() || "no").trim().toLowerCase() ===
    "yes";
  const globalCrsServiceScopedModsecCrsError = $(
    "#global-crs-service-scoped-modsec-crs-error",
  )
    .val()
    .trim();
  const originalName = $("#config-name").val().trim();
  let isDraft =
    ($("#config-is-draft").val() || "no").trim().toLowerCase() === "yes";
  const originalDraft = isDraft;
  const editorElement = $("#config-value");
  const initialContent = editorElement.text().trim();
  const editor = ace.edit(editorElement[0]);
  // Screen readers land on ACE's hidden textarea, not the container: give it the same name.
  editor.textInput
    .getElement()
    .setAttribute("aria-label", editorElement.attr("aria-label"));
  const triggerConfigSave = () => {
    const $saveBtn = $(".save-config").not(".disabled");
    if ($saveBtn.length) {
      $saveBtn.first().trigger("click");
      return true;
    }
    return false;
  };

  var theme = $("#theme").val();

  function setEditorTheme() {
    if (theme === "dark") {
      editor.setTheme("ace/theme/cloud9_night");
    } else {
      editor.setTheme("ace/theme/cloud9_day");
    }
  }

  setEditorTheme();

  $("#dark-mode-toggle").on("change", function () {
    setTimeout(() => {
      theme = $("#theme").val();
      setEditorTheme();
    }, 30);
  });

  if (isReadOnly && window.location.pathname.endsWith("/new"))
    window.location.href = window.location.href.split("/new")[0];

  const language = editorElement.data("language"); // TODO: Support ModSecurity
  if (language === "NGINX") {
    editor.session.setMode("ace/mode/nginx");
  } else {
    editor.session.setMode("ace/mode/text"); // Default mode if language is unrecognized
  }

  if (editorElement.attr("data-editable") === "no") {
    editor.setReadOnly(true);
  }

  // Set the editor's initial content
  editor.setValue(initialContent, -1); // The second parameter moves the cursor to the start

  editor.setOptions({
    fontSize: "14px",
    showPrintMargin: false,
    tabSize: 2,
    useSoftTabs: true,
    wrap: true,
  });

  editor.renderer.setScrollMargin(10, 10);

  editor.commands.addCommand({
    name: "saveCustomConfigShortcut",
    bindKey: { win: "Ctrl-S", mac: "Command-S" },
    exec: () => {
      triggerConfigSave();
    },
    readOnly: false,
  });

  editorElement.removeClass("visually-hidden");
  $("#config-waiting").addClass("visually-hidden");

  const lintConfig = () => {
    const skipped = /^(MODSEC|CRS)/i.test(selectedType);
    const annotations = window.BWConfigLint(editor.getValue(), selectedType);
    editor.session.setAnnotations(annotations);
    $("#config-lint-result").text(
      t(
        skipped
          ? "configs.console.lint_skipped"
          : annotations.length
            ? "configs.console.lint_warnings"
            : "configs.console.lint_clean",
        { count: annotations.length },
      ),
    );
  };
  $("#config-lint").on("click", lintConfig);
  editor.session.on("change", () => {
    editor.session.clearAnnotations();
    $("#config-lint-result").empty();
  });
  if (window.location.hash === "#lint") lintConfig();

  const $serviceSearch = $("#service-search");
  const $serviceDropdownMenu = $("#services-dropdown-menu");
  const $serviceDropdownItems = $(
    "#services-dropdown-menu button.dropdown-item",
  );
  const $typeDropdownItems = $("#types-dropdown-menu li.nav-item");

  const showFeedbackToast = (title, body, level = "warning") => {
    const borderClass =
      level === "error"
        ? "border-danger"
        : level === "warning"
          ? "border-warning"
          : "border-primary";
    const textClass =
      level === "error"
        ? "text-danger"
        : level === "warning"
          ? "text-warning"
          : "text-primary";
    const toastId = `config-edit-feedback-${Date.now()}`;
    const bgClass = theme === "light" ? "bg-white" : "bg-dark";
    const toast = $(`
      <div id="${toastId}" class="bs-toast toast fade ${bgClass} border ${borderClass}" role="alert" aria-live="polite" aria-atomic="true" data-bs-autohide="false">
        <div class="toast-header d-flex align-items-center ${textClass}">
          <i class="d-block h-auto rounded tf-icons bx bx-xs bx-bell bx-tada me-2"></i>
          <span class="fw-medium me-auto">${title}</span>
          <small class="text-body-secondary">just now</small>
          <button type="button" class="btn-close" data-bs-dismiss="toast" aria-label="Close"></button>
        </div>
        <div class="toast-body">${body}</div>
      </div>
    `);

    toast.appendTo("#feedback-toast-container");
    const instance = new bootstrap.Toast(toast[0]);
    toast.on("hidden.bs.toast", function () {
      $(this).remove();
    });
    instance.show();
  };

  const showTemporaryTooltip = ($target, message, level = "warning") => {
    $target
      .attr("data-bs-custom-class", `${level}-tooltip`)
      .attr("data-bs-original-title", message)
      .tooltip("show");

    setTimeout(() => {
      $target.tooltip("hide").attr("data-bs-original-title", "");
    }, 2000);
  };

  const updateServiceDropdownState = (serviceName) => {
    $serviceDropdownItems.each(function () {
      const item = $(this);
      const isActive =
        String(item.attr("data-service")).toLowerCase() === serviceName;
      item.toggleClass("active", isActive);
      item.attr("aria-selected", isActive ? "true" : "false");
    });
  };

  const changeTypesVisibility = () => {
    const isGlobal = selectedService.toLowerCase() === "global";
    $typeDropdownItems.each(function () {
      const item = $(this);
      item.toggle(isGlobal || item.data("context") === "multisite");
    });
  };

  const setSelectedService = (serviceName) => {
    selectedService = serviceName;
    const label =
      serviceName.toLowerCase() === "global"
        ? t("scope.global", "Global")
        : $serviceDropdownItems
            .filter((_, item) => {
              return (
                String($(item).attr("data-service")).toLowerCase() ===
                serviceName.toLowerCase()
              );
            })
            .first()
            .text()
            .trim() || serviceName;
    $("#service-display").text(label);
    updateServiceDropdownState(serviceName.toLowerCase());
    changeTypesVisibility();
  };

  const enforceGlobalServiceForModsecCrs = () => {
    if (
      !useModsecurityGlobalCrs ||
      selectedType !== "MODSEC_CRS" ||
      selectedService.toLowerCase() === "global"
    ) {
      return false;
    }

    setSelectedService("global");
    showFeedbackToast(
      t("flash.warning", "Warning"),
      `${globalCrsServiceScopedModsecCrsError} The service was switched to Global.`,
      "warning",
    );
    return true;
  };

  $("#select-service").on("click", () => $serviceSearch.focus());

  $serviceSearch.on(
    "input",
    debounce((e) => {
      const inputValue = e.target.value.toLowerCase();
      let visibleItems = 0;

      $serviceDropdownItems.each(function () {
        const item = $(this);
        const matches = item.text().toLowerCase().includes(inputValue);

        item.parent().toggle(matches);

        if (matches) {
          visibleItems++; // Increment when an item is shown
        }
      });

      if (visibleItems === 0) {
        if ($serviceDropdownMenu.find(".no-service-items").length === 0) {
          $serviceDropdownMenu.append(
            '<li class="no-service-items dropdown-item text-muted" data-i18n="status.no_item">No Item</li>',
          );
        }
      } else {
        $serviceDropdownMenu.find(".no-service-items").remove();
      }
    }, 50),
  );

  $(document).on("hidden.bs.dropdown", "#select-service", function () {
    $("#service-search").val("").trigger("input");
  });

  $serviceDropdownItems.on("click", function () {
    const previousService = selectedService;
    const requestedService = String($(this).attr("data-service"));
    setSelectedService(requestedService);
    if (enforceGlobalServiceForModsecCrs()) {
      return;
    }
    if (
      selectedService.toLowerCase() === "global" &&
      previousService.toLowerCase() !== "global"
    ) {
      showTemporaryTooltip(
        $("#select-type").parent(),
        t(
          "tooltip.config_global_types_available",
          "You can now select global types for your custom configuration.",
        ),
        "info",
      );
    } else if (
      selectedService.toLowerCase() !== "global" &&
      $(`#config-type-${selectedType}`).data("context") !== "multisite"
    ) {
      const firstMultisiteType = $(
        `#types-dropdown-menu li.nav-item[data-context="multisite"]`,
      ).first();
      const newTypeName = firstMultisiteType.text().trim();
      showTemporaryTooltip(
        $("#select-type").parent(),
        `Switched to ${newTypeName} as ${selectedType} is not a valid multisite type.`,
        "warning",
      );

      firstMultisiteType.find("button").tab("show");
      selectedType = newTypeName;
      $("#type-display").text(newTypeName);
    }
  });

  $typeDropdownItems.on("click", function () {
    editor.session.setMode("ace/mode/nginx");
    selectedType = $(this).text().trim();
    $("#type-display").text(selectedType);
    enforceGlobalServiceForModsecCrs();
    editor.session.clearAnnotations();
    $("#config-lint-result").empty();
    // if (selectedType.startsWith("CRS") || selectedType.startsWith("MODSEC")) {
    //   editor.session.setMode("ace/mode/text"); // TODO: Support ModSecurity
    // } else {
    //   editor.session.setMode("ace/mode/nginx");
    // }
  });

  const $draftToggle = $(".toggle-draft");
  const syncDraftToggle = () => {
    const icon = $draftToggle.find("i");
    const label = $draftToggle.find(".draft-label");
    if (isDraft) {
      icon.attr("class", "bx bx-sm bx-file-blank");
      label.attr("data-i18n", "status.draft").text(t("status.draft", "Draft"));
    } else {
      icon.attr("class", "bx bx-sm bx-globe");
      label
        .attr("data-i18n", "status.online")
        .text(t("status.online", "Online"));
    }
  };

  syncDraftToggle();

  $draftToggle.on("click", function () {
    if ($(this).hasClass("disabled")) return;
    isDraft = !isDraft;
    $("#config-is-draft").val(isDraft ? "yes" : "no");
    syncDraftToggle();
    $(this).blur();
  });

  $("#config-name").on("input", function () {
    $(this).removeClass("is-invalid").removeAttr("aria-invalid");
  });

  $(".save-config").on("click", function () {
    if (isReadOnly || editorElement.attr("data-editable") === "no") {
      alert(
        t("alert.readonly_mode", "This action is disabled in read-only mode."),
      );
      return;
    }
    const value = editor.getValue().trim();
    $("#config-is-draft").val(isDraft ? "yes" : "no");

    // The name is checked FIRST: an empty new config used to answer "No changes detected." instead
    // of saying the name is required, and a bad name only got a tooltip that vanished after 2 s
    // with the field never marked (QA-UI M9). The mark stays until the name is edited.
    const $configInput = $("#config-name");
    const configName = $configInput.val().trim();
    const pattern = $configInput.attr("pattern");
    let errorMessage = "";
    // Same shape as template-settings-page.js: the generic validation messages take the field
    // name, so the label has to be translated before it is interpolated into them.
    const fieldLabel = t("form.label.configuration_name", "Configuration Name");

    if (!configName) {
      errorMessage = t("validation.required", "{{field}} is required.", {
        field: fieldLabel,
      });
    } else if (pattern && !new RegExp(`^(?:${pattern})$`).test(configName)) {
      errorMessage = t(
        "validation.pattern",
        "Please enter a valid value for {{field}}.",
        { field: fieldLabel },
      );
    }

    if (errorMessage) {
      let $feedback = $configInput.siblings(".invalid-feedback");
      if (!$feedback.length)
        $feedback = $('<div class="invalid-feedback"></div>').insertAfter(
          $configInput,
        );
      $feedback.text(errorMessage);
      $configInput
        .addClass("is-invalid")
        .attr("aria-invalid", "true")
        .trigger("focus");
      return;
    }

    const noChanges =
      value === initialContent &&
      selectedService === originalService &&
      selectedType === originalType &&
      configName === originalName &&
      isDraft === originalDraft;

    if (noChanges) {
      alert(t("alert.no_changes_detected", "No changes detected."));
      return;
    }

    const form = $("<form>", {
      method: "POST",
      action: window.location.href,
      class: "visually-hidden",
    });

    form.append(
      $("<input>", {
        type: "hidden",
        name: "service",
      }).val(selectedService),
    );
    form.append(
      $("<input>", {
        type: "hidden",
        name: "type",
      }).val(selectedType),
    );
    form.append(
      $("<input>", {
        type: "hidden",
        name: "name",
      }).val(configName),
    );
    form.append(
      $("<input>", {
        type: "hidden",
        name: "value",
      }).val(value),
    );
    form.append(
      $("<input>", {
        type: "hidden",
        name: "is_draft",
      }).val(isDraft ? "yes" : "no"),
    );
    form.append(
      $("<input>", {
        type: "hidden",
        name: "csrf_token",
      }).val($("#csrf_token").val()),
    );

    $(window).off("beforeunload");
    form.appendTo("body").submit();
  });

  changeTypesVisibility();

  $(document).on("keydown.configEditSave", function (e) {
    if (!(e.ctrlKey || e.metaKey)) return;
    if (e.key.toLowerCase() !== "s") return;
    if (!$(".save-config").length) return;

    if ($(e.target).hasClass("ace_text-input")) return;

    e.preventDefault();
    triggerConfigSave();
  });

  // Leave prompt only when something was edited. The baseline is taken once the page has finished
  // its own setup, so an untouched page (an empty new config included) never prompts.
  const editState = () =>
    JSON.stringify([
      editor.getValue().trim(),
      selectedService,
      selectedType,
      $("#config-name").val().trim(),
      isDraft,
    ]);
  let editBaseline = null;
  setTimeout(() => (editBaseline = editState()), 0);

  $(window).on("beforeunload", function (e) {
    if (isReadOnly) return;
    if (editBaseline === null || editState() === editBaseline) return;

    // Cross-browser compatibility (for older browsers)
    var message =
      "Are you sure you want to leave? Changes you made may not be saved.";
    e.returnValue = message; // Standard for most browsers
    return message; // Required for some browsers
  });
});
