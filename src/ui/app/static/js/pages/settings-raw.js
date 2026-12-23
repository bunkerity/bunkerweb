// The raw settings editor for /services/<svc> and /global-settings, plus the page chrome that
// used to live in the dying advanced pane.
//
// This is `js/plugins-settings.js` (4149 lines) with the easy and advanced panes removed. Of
// what is gone, ~1,570 lines were already duplicated -- the widget bucket in
// `js/components/settings-widgets.js` (which carries three fixes this copy never had, the
// jQuery-4 `data-default` coercion among them) and the stepper in
// `js/pages/template-settings-page.js` -- and the rest was nav, search and pane switching for
// panes no page renders any more.
//
// SAFE BESIDE `settings-widgets.js`, and that is deliberate: the two share ZERO delegated
// selectors. This file touches `.ace-editor`, `.copy-settings`, `.save-settings`,
// `.toggle-draft`, `.toggle-override-non-global`; the widgets module touches `.plugin-setting*`,
// `.multi*`, `.add-multiple`, `.remove-multiple`, `.show-multiple`, `.reset-setting`. The old
// monolith could not make that claim -- it duplicated 17 of them, so a page loading both
// double-fired every one.
//
// `ace.require` at the ace block below is TOP-LEVEL and unguarded, which is why this file may
// only be loaded by a page that also loads `libs/ace` BEFORE it (both callers do, and
// `ace-mode-bunkerweb_settings.js` must sit between the two -- it reads `session.$bwRawFold`,
// stashed by the editor init here, and silently stops folding if that ordering breaks).
$(document).ready(() => {
  // Ensure i18next is loaded before using it
  const t = typeof i18next !== "undefined" ? i18next.t : (key) => key; // Fallback

  let toastNum = 0;

  const isReadOnlyValue = $("#is-read-only").val() || "";
  const isReadOnly = isReadOnlyValue.trim() === "True";

  if (isReadOnly && window.location.pathname.endsWith("/new"))
    window.location.href = window.location.href.split("/new")[0];

  // Canonical RAW-editor key universe emitted by the server (#raw-known-keys).
  // Shared by the raw-config parser (issue #3651) and the settings fold mode.
  // Returns {keys, bases, multiline, multilineBases} (all arrays).
  const parseRawKeySpec = () => {
    try {
      const parsed = JSON.parse($("#raw-known-keys").val() || "{}") || {};
      return {
        keys: parsed.keys || [],
        bases: parsed.bases || [],
        multiline: parsed.multiline || [],
        multilineBases: parsed.multilineBases || [],
      };
    } catch (_e) {
      return { keys: [], bases: [], multiline: [], multilineBases: [] };
    }
  };

  // Build the shared RAW key predicates from #raw-known-keys. Single source of
  // truth for the raw-config parser, the locked-line highlighter, and the
  // settings fold mode, so "what is a setting key" / "what can be multiline" is
  // decided identically everywhere (issue #3651).
  const makeRawKeyPredicates = () => {
    const spec = parseRawKeySpec();
    const knownKeys = new Set(spec.keys);
    const multilineKeys = new Set(spec.multiline);
    const matchesKeySet = (token, keySet, baseList) => {
      if (!token) return false;
      if (keySet.has(token)) return true;
      for (let i = 0; i < baseList.length; i++) {
        const base = baseList[i];
        if (
          base &&
          token.indexOf(base + "_") === 0 &&
          /^\d+$/.test(token.slice(base.length + 1))
        ) {
          return true;
        }
      }
      return false;
    };
    return {
      spec,
      // The setting key a physical line declares, or null if it is not a
      // `KEY=...` line at all.
      keyOfLine: (line) => {
        const eq = line.indexOf("=");
        return eq === -1 ? null : line.slice(0, eq).trim();
      },
      isKnownSettingKey: (token) => matchesKeySet(token, knownKeys, spec.bases),
      isMultilineKey: (token) =>
        matchesKeySet(token, multilineKeys, spec.multilineBases),
    };
  };

  // Parse env-style raw config into ordered {key, value, start, end} entries (start/end are the
  // entry's first and last editor rows). A physical line begins a new entry only when the token
  // before its first "=" is a known setting key; any other line is a continuation that is folded
  // back into the current value -- but ONLY when the current key is multiline capable, so
  // ordinary single-line settings can never absorb stray lines. Split once on the first "="
  // (indexOf, not split) so base64 "==" padding and "=" inside values survive untouched. Shared by
  // the save, the draft toggle and the draft highlight so all three agree on where a setting is.
  // BEGIN raw-parse
  const parseRawSettings = (rawText, { isKnownSettingKey, isMultilineKey }) => {
    const entries = [];
    if (!rawText) return entries;
    let current = null;
    const flush = () => {
      if (!current) return;
      // Single-line values keep the historical trim(); multiline (file)
      // values are preserved verbatim because PEM/base64 are byte-sensitive.
      if (!isMultilineKey(current.key)) current.value = current.value.trim();
      entries.push(current);
      current = null;
    };
    rawText
      .replace(/\r\n?/g, "\n")
      .split("\n")
      .forEach((line, row) => {
        const eq = line.indexOf("=");
        const candidateKey = eq === -1 ? null : line.slice(0, eq).trim();
        if (candidateKey !== null && isKnownSettingKey(candidateKey)) {
          flush();
          current = {
            key: candidateKey,
            value: line.slice(eq + 1),
            start: row,
            end: row,
          };
        } else if (current && isMultilineKey(current.key)) {
          current.value += "\n" + line;
          current.end = row;
        }
        // Otherwise: a stray/blank/comment line under a single-line setting,
        // or content before the first key -> ignore (generated config never
        // produces these).
      });
    flush();
    return entries;
  };
  // END raw-parse

  // BEGIN raw-line-check
  // The lines of a raw config the save would silently drop, as {line (1-based), reason, key}.
  // `entries` is parseRawSettings' result for the same text, so a line inside a multiline value
  // (PEM, base64) is covered and never reported. Blank lines and `#` comments stay accepted;
  // anything else is either not `KEY=value` or carries a key that is not a known setting.
  const findRawLineProblems = (rawText, entries) => {
    const covered = new Set();
    entries.forEach(({ start, end }) => {
      for (let row = start; row <= end; row++) covered.add(row);
    });
    const problems = [];
    String(rawText || "")
      .replace(/\r\n?/g, "\n")
      .split("\n")
      .forEach((line, row) => {
        const text = line.trim();
        if (!text || text.startsWith("#") || covered.has(row)) return;
        const key =
          line.indexOf("=") === -1
            ? ""
            : line.slice(0, line.indexOf("=")).trim();
        problems.push(
          key
            ? { line: row + 1, reason: "unknown_setting", key }
            : { line: row + 1, reason: "not_pair", key: "" },
        );
      });
    return problems;
  };
  // END raw-line-check

  // BEGIN raw-duplicates
  // A key written twice: the form keeps the last value and the first line silently loses, so the
  // editor calls the repeat a problem (design global-raw.js: "KEY is already set on line N").
  // Kept apart from findRawLineProblems, whose contract (what the save has always refused) is pinned.
  const findRawDuplicateLines = (entries) => {
    const first = new Map();
    const problems = [];
    entries.forEach(({ key, start }) => {
      if (first.has(key))
        problems.push({
          line: start + 1,
          reason: "duplicate",
          key,
          first: first.get(key),
        });
      else first.set(key, start + 1);
    });
    return problems;
  };
  // END raw-duplicates

  // BEGIN raw-search-count
  // "3 / 12" for the search box: `index` is where the current match starts (the editor's selection).
  // The current match is the last one starting at or before it; a cursor before the first match
  // reads 1, because the next match is the first one.
  const rawSearchCount = (text, needle, index) => {
    if (!needle) return { total: 0, current: 0 };
    const haystack = String(text).toLowerCase();
    const wanted = needle.toLowerCase();
    let total = 0;
    let atOrBefore = 0;
    let from = haystack.indexOf(wanted);
    while (from !== -1) {
      total += 1;
      if (from <= index) atOrBefore += 1;
      from = haystack.indexOf(wanted, from + wanted.length);
    }
    return { total, current: total ? Math.max(1, atOrBefore) : 0 };
  };
  // END raw-search-count

  // RAW-editor setting drafts: the keys whose value is stored but not applied. Seeded from the
  // server (#raw-draft-settings), toggled with `#` / Backspace at the start of a line, posted
  // with the save as RAW_DRAFT_SETTINGS. Absent on a page without the raw pane.
  const $rawDraftSettings = $("#raw-draft-settings");
  const rawDraftSettings = new Set(
    (() => {
      try {
        return JSON.parse($rawDraftSettings.val() || "[]");
      } catch (_e) {
        return [];
      }
    })(),
  );
  // The keys that describe the service or the database rather than configure it, never drafts:
  // app/raw_drafts.py STRUCTURAL_SETTINGS, emitted by the template so there is one list.
  const RAW_DRAFT_CONTROL_KEYS = new Set(
    (() => {
      try {
        return JSON.parse($rawDraftSettings.attr("data-control-keys") || "[]");
      } catch (_e) {
        return [];
      }
    })(),
  );

  const isOverrideNonGlobalEnabled = () =>
    ($("#override-non-global-settings").val() || "no")
      .toString()
      .trim()
      .toLowerCase() === "yes";

  const setOverrideNonGlobalEnabled = (enabled) => {
    const value = enabled ? "yes" : "no";

    const $hidden = $("#override-non-global-settings");
    if ($hidden.length) {
      $hidden.val(value);
    }

    const $buttons = $(
      "#override-non-global-settings-toggle, #override-non-global-settings-toggle-mobile",
    );
    $buttons
      .toggleClass("btn-outline-secondary", !enabled)
      .toggleClass("btn-primary", enabled)
      .attr("aria-pressed", enabled ? "true" : "false");

    $buttons.find("i").each(function () {
      $(this)
        .toggleClass("bx-toggle-left", !enabled)
        .toggleClass("bx-toggle-right", enabled);
    });
  };

  if ($("#override-non-global-settings").length) {
    setOverrideNonGlobalEnabled(isOverrideNonGlobalEnabled());
  }

  $(document).on("click", ".toggle-override-non-global", () => {
    setOverrideNonGlobalEnabled(!isOverrideNonGlobalEnabled());
  });

  // BEGIN override-confirm
  // "Apply to all services" pushes the global settings changed in THIS save onto every service
  // (routes/global_settings.py `changed_variables`), replacing what a service or its template
  // set. Turning it on and saving therefore asks first, listing the services
  // (#modal-apply-all-services, rendered by models/compose_pane.html only when there are any).
  const OVERRIDE_CONTROL_KEYS = new Set([
    "csrf_token",
    "OVERRIDE_NON_GLOBAL_SERVICES",
  ]);

  // `posted` and `originals` are Maps of key -> value; true when a posted setting differs from the
  // value the page loaded with. An untouched save overrides nothing, so it never asks. A drafted
  // value is never applied, and a saved draft that leaves the draft state in this save is.
  const hasChangedGlobalSetting = (
    posted,
    originals,
    {
      isSetting = () => true,
      drafted = new Set(),
      savedDrafts = new Set(),
    } = {},
  ) => {
    for (const [key, value] of posted) {
      if (OVERRIDE_CONTROL_KEYS.has(key) || !isSetting(key)) continue;
      if (drafted.has(key)) continue;
      if (savedDrafts.has(key) || originals.get(key) !== value) return true;
    }
    return false;
  };

  // Resolves true on confirm, false on cancel, Esc or close. Always moved to <body>: its home is
  // inside a `.tab-pane`, which is display:none while the Raw pane is the active one.
  const confirmGlobalOverride = (trigger) =>
    new Promise((resolve) => {
      const modalElement = document.getElementById("modal-apply-all-services");
      const confirmButton = document.getElementById(
        "confirm-apply-all-services",
      );
      if (!modalElement || !confirmButton) return resolve(true);
      document.body.appendChild(modalElement);
      const modal = bootstrap.Modal.getOrCreateInstance(modalElement);
      let confirmed = false;
      // Bootstrap ignores hide() during the fade-in: a click then would leave the modal open with
      // the save already accepted, whatever the user does next.
      let shown = false;
      modalElement.addEventListener(
        "shown.bs.modal",
        () => {
          shown = true;
        },
        { once: true },
      );
      const onConfirm = () => {
        if (!shown) return;
        confirmed = true;
        modal.hide();
      };
      confirmButton.addEventListener("click", onConfirm);
      modalElement.addEventListener(
        "hidden.bs.modal",
        () => {
          confirmButton.removeEventListener("click", onConfirm);
          if (trigger && trigger.focus) trigger.focus();
          resolve(confirmed);
        },
        { once: true },
      );
      modal.show();
    });
  // END override-confirm
  // The drafts the page loaded with: toggling one in the editor later must not move this.
  const savedRawDrafts = new Set(rawDraftSettings);

  // BEGIN compose-override-confirm
  // The compose pane saves through a real native form (models/compose_pane.html). A capture
  // listener holds that submit, asks, and re-submits on confirm. Capture + stopImmediatePropagation
  // so compose-shelf.js's own submit listener, which clears its unsaved-edit guard, does not run
  // for a submit that did not happen.
  const composeForm = document.getElementById("compose-form");
  if (composeForm && $("#override-non-global-settings").length) {
    // First value wins, like `request.form.to_dict()`: a switch's checked box beats the hidden
    // fallback that follows it.
    const firstValues = (entries) => {
      const values = new Map();
      entries.forEach((value, key) => {
        if (!values.has(key)) values.set(key, String(value));
      });
      return values;
    };
    const composeOriginals = firstValues(new FormData(composeForm));
    let composeConfirmed = false;
    composeForm.addEventListener(
      "submit",
      (event) => {
        if (composeConfirmed) {
          composeConfirmed = false;
          return;
        }
        if (
          !isOverrideNonGlobalEnabled() ||
          !document.getElementById("modal-apply-all-services") ||
          !hasChangedGlobalSetting(
            firstValues(new FormData(composeForm)),
            composeOriginals,
          )
        )
          return;
        event.preventDefault();
        event.stopImmediatePropagation();
        const submitter = event.submitter;
        confirmGlobalOverride(submitter).then((confirmed) => {
          if (!confirmed) return;
          composeConfirmed = true;
          composeForm.requestSubmit(submitter);
        });
      },
      true,
    );
  }
  // END compose-override-confirm

  const $serviceMethodInput = $("#service-method");

  // The raw editor's serialiser. Was `getFormFromSettings(elem)` with easy / advanced / raw
  // branches; only the raw one survives, and `elem` was never read even then.
  const buildRawForm = () => {
    const form = $("<form>", {
      method: "POST",
      action: window.location.href,
      class: "visually-hidden",
    });

    // Helper function to append hidden inputs
    const appendHiddenInput = (form, name, value, asTextarea = false) => {
      if (asTextarea) {
        const $textarea = $("<textarea>", {
          name: name,
          class: "visually-hidden",
        });
        $textarea.val(value ?? "");
        form.append($textarea);
        return;
      }

      form.append(
        $("<input>", {
          type: "hidden",
          name: name,
          value: value,
        }),
      );
    };

    // Handle missing CSRF token gracefully
    const csrfToken = $("#csrf_token").val() || "";
    appendHiddenInput(form, "csrf_token", csrfToken);

    // Key universe emitted by the RAW template (#raw-known-keys): every valid
    // setting key, the base-prefixes of "multiple" settings, and the subset of
    // keys that hold multiline values (type:"file" settings such as
    // CUSTOM_SSL_CERT_DATA / CUSTOM_SSL_KEY_DATA / *_TRUSTED_CERTIFICATE_DATA).
    // The parser below uses it so a PEM/base64 block is reassembled instead of
    // being shattered into bogus variables on save (issue #3651).
    const predicates = makeRawKeyPredicates();
    const parseRawConfig = (rawText) => parseRawSettings(rawText, predicates);

    // Helper to fold a raw config blob into a {key: value} object.
    const parseConfig = (selector) => {
      const acc = {};
      parseRawConfig($(selector).val()).forEach(({ key, value }) => {
        if (key) acc[key] = value;
      });
      return acc;
    };

    // Parse original and default configurations
    const entireconfigOriginals = parseConfig("#raw-entire-config");
    const configDefaults = parseConfig("#raw-config-defaults");

    // Sets to keep track of processed keys
    const formKeys = new Set();
    const skippedKeys = new Set();

    // Process the current configuration
    const rawEditor = editorRegistry["raw-config-editor"];
    const rawConfigSource = rawEditor
      ? rawEditor.getValue()
      : $("#raw-config").val();
    const rawEntries = parseRawConfig(rawConfigSource);
    // Which lines the editor holds, and which of those are drafts. A saved draft missing from
    // the first list is a line the operator deleted, which the server turns into a row deletion.
    if ($rawDraftSettings.length) {
      const presentKeys = [...new Set(rawEntries.map(({ key }) => key))];
      appendHiddenInput(
        form,
        "RAW_PRESENT_SETTINGS",
        JSON.stringify(presentKeys),
      );
      appendHiddenInput(
        form,
        "RAW_DRAFT_SETTINGS",
        JSON.stringify(presentKeys.filter((key) => rawDraftSettings.has(key))),
      );
    }
    rawEntries.forEach(({ key, value }) => {
      if (!key) return;
      if (key === "IS_DRAFT") {
        skippedKeys.add(key);
        return;
      }
      appendHiddenInput(form, key, value, String(value).indexOf("\n") !== -1);
      formKeys.add(key);
    });

    // Append default values if they are not already in the form and not skipped
    Object.entries(configDefaults).forEach(([key, value]) => {
      if (!formKeys.has(key) && !skippedKeys.has(key)) {
        appendHiddenInput(form, key, value, String(value).indexOf("\n") !== -1);
        formKeys.add(key);
      }
    });

    // Append original values if they are not already in the form and not skipped
    Object.entries(entireconfigOriginals).forEach(([key, value]) => {
      if (!formKeys.has(key) && !skippedKeys.has(key)) {
        appendHiddenInput(form, key, value, String(value).indexOf("\n") !== -1);
        formKeys.add(key);
      }
    });

    // Always post current draft state, including in raw mode.
    const $draftInput = $("#is-draft");
    if ($draftInput.length) {
      appendHiddenInput(form, "IS_DRAFT", $draftInput.val());
    }

    // OLD_SERVER_NAME, by NAME rather than by the old `#old-server-name` id.
    //
    // That id was emitted by models/plugin_settings_body.html, i.e. only inside the
    // `general` plugin's body -- which reached the service page only through the advanced
    // pane. With the pane gone the id no longer exists anywhere, and an unposted
    // OLD_SERVER_NAME is not a cosmetic loss: routes/services.py pops it to "",
    // Config.edit_service then reads `old_server_name.split()[0]` and raises IndexError
    // inside CONFIG_TASKS_EXECUTOR, which never clears DATA["RELOADING"] -- the save is lost
    // and the loading page spins forever. The compose shelf emits the key as a plain
    // control-key input (models/compose_shelf.html), so match on the name and take the first
    // in document order, which is the same one `request.form.to_dict()` would keep.
    const $oldServerName = $('[name="OLD_SERVER_NAME"]').first();
    if ($oldServerName.length) {
      appendHiddenInput(form, "OLD_SERVER_NAME", $oldServerName.val());
    }

    const hasOverrideNonGlobalSetting =
      $("#override-non-global-settings").length > 0;
    if (hasOverrideNonGlobalSetting) {
      const overrideNonGlobalServices = isOverrideNonGlobalEnabled();
      appendHiddenInput(
        form,
        "OVERRIDE_NON_GLOBAL_SERVICES",
        overrideNonGlobalServices ? "yes" : "no",
      );
    }

    return form;
  };

  // `.save-settings` is now the RAW pane's button and nothing else: the compose pane submits
  // its own real form with a plain `type="submit"` (models/compose_pane.html), deliberately
  // without this class, because this handler serialises the raw editor and would post neither
  // the shelf nor its control keys. The old `currentMode` branch is gone with the modes.
  $(".save-settings").on("click", async function () {
    if (isReadOnly) {
      alert(t("alert.readonly_mode"));
      return;
    }

    // Refuse before posting: a line the parser cannot read would be dropped and the save would
    // report "no values were changed". The editor keeps its content, so the operator can fix it.
    const rawEditorNow = editorRegistry["raw-config-editor"];
    const rawText = rawEditorNow
      ? rawEditorNow.getValue()
      : $("#raw-config").val();
    const entriesNow = parseRawSettings(rawText, makeRawKeyPredicates());
    const lineProblems = findRawLineProblems(rawText, entriesNow)
      .concat(findRawDuplicateLines(entriesNow))
      .sort((a, b) => a.line - b.line);
    if (lineProblems.length) {
      const shown = lineProblems
        .slice(0, 10)
        .map(({ line, reason, key, first }) =>
          reason === "unknown_setting"
            ? t(
                "raw.invalid_lines.unknown_setting",
                "Line {{line}}: {{key}} is not a known setting",
                { line, key, interpolation: { escapeValue: false } },
              )
            : reason === "duplicate"
              ? t(
                  "raw.invalid_lines.duplicate",
                  "Line {{line}}: {{key}} is already set on line {{first}}",
                  { line, key, first, interpolation: { escapeValue: false } },
                )
              : t(
                  "raw.invalid_lines.not_pair",
                  "Line {{line}}: not in KEY=value form",
                  { line },
                ),
        );
      if (lineProblems.length > shown.length)
        shown.push(
          t("raw.invalid_lines.more", "...and {{count}} more", {
            count: lineProblems.length - shown.length,
          }),
        );
      if (rawEditorNow) rawEditorNow.gotoLine(lineProblems[0].line, 0, true);
      alert(
        t(
          "raw.invalid_lines.title",
          "Nothing was saved. Fix these lines first:",
        ) +
          "\n" +
          shown.join("\n"),
      );
      return;
    }

    const form = buildRawForm();

    const draftInput = $("#is-draft");
    const wasDraft = draftInput.data("original") === "yes";
    const isDraft = form.find("input[name='IS_DRAFT']").val() === "yes";

    if (form.children().length < 2 && isDraft === wasDraft) {
      alert(t("alert.no_changes_detected"));
      return;
    }

    // Global settings only: the guard is absent elsewhere (models/proxy_protocol_guard.html).
    if (
      window.BWProxyProtocolGuard &&
      !(await window.BWProxyProtocolGuard.confirm(
        form.find("[name='USE_PROXY_PROTOCOL']").val(),
        () => rawDraftSettings.has("USE_PROXY_PROTOCOL"),
      ))
    )
      return;

    if (isOverrideNonGlobalEnabled() && $("#modal-apply-all-services").length) {
      const predicates = makeRawKeyPredicates();
      const changed = hasChangedGlobalSetting(
        new Map(
          form
            .find("input")
            .add(form.find("textarea"))
            .toArray()
            .map(({ name, value }) => [name, value]),
        ),
        new Map(
          parseRawSettings($("#raw-entire-config").val(), predicates).map(
            ({ key, value }) => [key, value],
          ),
        ),
        {
          isSetting: predicates.isKnownSettingKey,
          drafted: rawDraftSettings,
          savedDrafts: savedRawDrafts,
        },
      );
      if (changed && !(await confirmGlobalOverride(this))) return;
    }

    form.appendTo("body").submit();
  });

  $(".toggle-draft").on("click", function () {
    const draftInput = $("#is-draft");
    const isDraft = draftInput.val() === "yes";
    const newValue = isDraft ? "no" : "yes";

    draftInput.val(newValue);
    const newStatusKey = isDraft ? "status.online" : "status.draft";
    $(".toggle-draft").html(
      `<i class="bx bx-sm bx-${
        isDraft ? "globe" : "file-blank"
      }"></i>&nbsp; <span data-i18n="${newStatusKey}">${t(newStatusKey)}</span>`,
    );

    // Keep the raw editor's IS_DRAFT line in sync with the toggle button. Without
    // this the raw editor would still display the previous IS_DRAFT value after
    // toggling, and a subsequent direct edit in the editor (which is the source
    // of truth in raw mode through the editor->#is-draft change handler) would
    // overwrite the toggle's new value with the stale editor line.
    const rawEditor = editorRegistry["raw-config-editor"];
    if (rawEditor) {
      const lines = rawEditor.getValue().split("\n");
      let mutated = false;
      for (let i = 0; i < lines.length; i++) {
        if (/^\s*IS_DRAFT\s*=/.test(lines[i])) {
          const replacement = `IS_DRAFT=${newValue}`;
          if (lines[i] !== replacement) {
            lines[i] = replacement;
            mutated = true;
          }
          break;
        }
      }
      if (mutated) {
        rawEditor.setValue(lines.join("\n"), -1);
      }
    }
  });

  $(".copy-settings").on("click", function () {
    const rawEditor = editorRegistry["raw-config-editor"];
    const config = rawEditor ? rawEditor.getValue() : $("#raw-config").val();

    // Use the Clipboard API
    navigator.clipboard
      .writeText(config)
      .then(() => {
        // Show tooltip
        const button = $(this);
        button
          .attr("data-bs-original-title", t("tooltip.copied"))
          .tooltip("show");

        // Hide tooltip after 2 seconds
        setTimeout(() => {
          button.tooltip("hide").attr("data-bs-original-title", "");
        }, 2000);
      })
      .catch((err) => {
        console.error("Failed to copy text: ", err);
      });
  });

  if ($serviceMethodInput.length) {
    if ($serviceMethodInput.val() === "autoconf") {
      const feedbackToast = $("#feedback-toast").clone(); // Clone the feedback toast
      feedbackToast.attr("id", `feedback-toast-${toastNum++}`); // Corrected to set the ID for the failed toast
      feedbackToast.find("span").text("Disclaimer");
      feedbackToast
        .find(".fw-medium")
        .text(t("toast.disclaimer_title"))
        .attr("data-i18n", "toast.disclaimer_title");
      feedbackToast
        .find("div.toast-body")
        .html(
          `<div class='fw-bolder' data-i18n="toast.autoconf_disclaimer_bold">${t(
            "toast.autoconf_disclaimer_bold",
          )}</div><span data-i18n="toast.autoconf_disclaimer_detail">${t(
            "toast.autoconf_disclaimer_detail",
          )}</span>`,
        );
      feedbackToast.attr("data-bs-autohide", "false");
      feedbackToast.appendTo("#feedback-toast-container"); // Ensure the toast is appended to the container
      feedbackToast.toast("show");
    }
  }

  const AceRange = ace.require("ace/range").Range;
  var editors = [];
  var editorRegistry = {};
  const triggerRawConfigSave = () => {
    const $saveBtn = $(".raw-config-save-btn").not(".disabled");
    if ($saveBtn.length) {
      $saveBtn.first().trigger("click");
      return true;
    }
    return false;
  };
  let rawDisabledMarkers = [];
  let rawDisabledGutterRows = [];

  const setupRawDisabledHighlight = (editor) => {
    const disabledRaw = $("#raw-config-disabled").val();
    if (!disabledRaw) {
      rawDisabledMarkers.forEach((id) => editor.session.removeMarker(id));
      rawDisabledMarkers = [];
      rawDisabledGutterRows.forEach((row) =>
        editor.session.removeGutterDecoration(row, "raw-disabled-gutter"),
      );
      rawDisabledGutterRows = [];
      const remainingAnnotations = editor.session
        .getAnnotations()
        .filter((annotation) => !annotation.rawDisabled);
      editor.session.setAnnotations(remainingAnnotations);
      return;
    }

    const disabledMap = new Map(
      disabledRaw
        .split(/\r?\n/)
        .map((entry) => entry.trim())
        .filter(Boolean)
        .map((entry) => {
          const [key, reason] = entry.split("::");
          return [key.trim(), (reason || "locked").trim()];
        }),
    );

    // Same key predicates as the raw parser, so a locked MULTILINE setting
    // (e.g. a method-managed CUSTOM_SSL_CERT_DATA) highlights its whole
    // PEM/base64 block, not just the header row.
    const { keyOfLine, isKnownSettingKey, isMultilineKey } =
      makeRawKeyPredicates();

    const refreshDisabledIndicators = () => {
      rawDisabledMarkers.forEach((id) => editor.session.removeMarker(id));
      rawDisabledMarkers = [];
      rawDisabledGutterRows.forEach((row) =>
        editor.session.removeGutterDecoration(row, "raw-disabled-gutter"),
      );
      rawDisabledGutterRows = [];

      const baseAnnotations = editor.session
        .getAnnotations()
        .filter((annotation) => !annotation.rawDisabled);
      const disabledAnnotations = [];

      const lines = editor.session.getDocument().getAllLines();
      let row = 0;
      while (row < lines.length) {
        const key = keyOfLine(lines[row]);
        if (!key || !isKnownSettingKey(key) || !disabledMap.has(key)) {
          row++;
          continue;
        }

        // A locked multiline setting spans its continuation rows too, up to the
        // next real KEY= line.
        let endRow = row;
        if (isMultilineKey(key)) {
          while (
            endRow + 1 < lines.length &&
            !isKnownSettingKey(keyOfLine(lines[endRow + 1]) || "")
          ) {
            endRow++;
          }
        }

        const methodKey = disabledMap.get(key);
        const methodLabel = methodKey
          .replace(/_/g, " ")
          .replace(/\b\w/g, (char) => char.toUpperCase());
        for (let r = row; r <= endRow; r++) {
          const range = new AceRange(r, 0, r, Infinity);
          rawDisabledMarkers.push(
            editor.session.addMarker(range, "raw-disabled-line", "fullLine"),
          );
          editor.session.addGutterDecoration(r, "raw-disabled-gutter");
          rawDisabledGutterRows.push(r);
        }

        disabledAnnotations.push({
          row,
          column: 0,
          rawDisabled: true,
          type: "info",
          className: " raw-disabled-annotation",
          text: t("legend.locked_settings_annotation", {
            defaultValue: `Locked (${methodLabel})`,
            method: methodLabel,
            rawMethod: methodKey,
          }),
        });
        row = endRow + 1;
      }

      editor.session.setAnnotations(
        baseAnnotations.concat(disabledAnnotations),
      );
    };

    refreshDisabledIndicators();
    editor.on("change", refreshDisabledIndicators);
  };

  // `#` at the start of a setting's first line toggles its draft state, Backspace there activates
  // a draft. The `#` is never written into the text -- it would become part of the key -- so the
  // state lives in `rawDraftSettings` and is drawn as a marker (css: .raw-draft-line).
  const setupRawDraftActions = (editor) => {
    if (!$rawDraftSettings.length) return;
    editor.renderer.setPadding(24);
    const predicates = makeRawKeyPredicates();
    const locked = new Set(
      ($("#raw-config-disabled").val() || "")
        .split(/\r?\n/)
        .map((line) => line.split("::")[0].trim())
        .filter(Boolean),
    );
    let markers = [];
    const refresh = () => {
      markers.forEach((id) => editor.session.removeMarker(id));
      markers = parseRawSettings(editor.getValue(), predicates)
        .filter((entry) => rawDraftSettings.has(entry.key))
        .map((entry) =>
          editor.session.addMarker(
            new AceRange(entry.start, 0, entry.end, Infinity),
            "raw-draft-line",
            "fullLine",
            true,
          ),
        );
    };
    editor.commands.on("exec", (event) => {
      if (
        editor.getReadOnly() ||
        !editor.selection.isEmpty() ||
        editor.getCursorPosition().column !== 0
      )
        return;
      const row = editor.getCursorPosition().row;
      const entry = parseRawSettings(editor.getValue(), predicates).find(
        (candidate) => candidate.start === row,
      );
      if (!entry) return;
      const toggle =
        event.command.name === "insertstring" && event.args === "#";
      const activate =
        event.command.name === "backspace" && rawDraftSettings.has(entry.key);
      if (!toggle && !activate) return;
      event.preventDefault();
      if (locked.has(entry.key) || RAW_DRAFT_CONTROL_KEYS.has(entry.key))
        return;
      if (rawDraftSettings.has(entry.key)) rawDraftSettings.delete(entry.key);
      else rawDraftSettings.add(entry.key);
      refresh();
    });
    editor.on("change", refresh);
    refresh();
  };

  // Raw editor tiles (templates/models/plugins_settings_raw.html): Modified follows the editor text with
  // the save-time parser (`parseRawSettings`), so what counts is what the save would read: a line whose
  // key is a known setting. The Problems tile is `setupRawProblems`'s. Display only, nothing here is posted.
  const setupRawTiles = (editor) => {
    const modified = document.getElementById("raw-tile-modified");
    if (!modified) return;
    const predicates = makeRawKeyPredicates();
    const refresh = () => {
      modified.textContent = parseRawSettings(
        editor.getValue(),
        predicates,
      ).filter((entry) => entry.key !== "IS_DRAFT").length;
    };
    editor.on("change", refresh);
    refresh();
  };

  // BEGIN raw-problems
  // Live lint (design global-raw.js): the lines the save would refuse get a gutter mark and a tinted row in the
  // editor, a "Line N" jump link in the list under it, and the Problems tile says whether the text can be
  // saved. Save carries aria-disabled while a problem stands; it stays clickable on purpose, because its
  // refusal names the lines (and Ctrl+S, which skips a Save button with the Bootstrap disabled class, still reaches it).
  // The text of a problem holds the operator's own key, so the list is built with textContent, never markup.
  const RAW_PROBLEMS_SHOWN = 6;
  const rawProblemMessage = ({ reason, key, first }) =>
    reason === "unknown_setting"
      ? t("raw_page.problem_unknown", "Unknown setting {{key}}", {
          key,
          interpolation: { escapeValue: false },
        })
      : reason === "duplicate"
        ? t(
            "raw_page.problem_duplicate",
            "{{key}} is already set on line {{first}}",
            { key, first, interpolation: { escapeValue: false } },
          )
        : t(
            "raw_page.problem_not_pair",
            "Missing = between the key and the value",
          );
  const setupRawProblems = (editor) => {
    const tile = document.getElementById("raw-tile-problems");
    const tileWrap = document.getElementById("raw-tile-problems-wrap");
    const cap = document.getElementById("raw-tile-problems-cap");
    const list = document.getElementById("raw-config-problems");
    if (!tile && !list) return;
    const predicates = makeRawKeyPredicates();
    const saveButtons = Array.from(
      document.querySelectorAll(".raw-config-save-btn"),
    );
    let markerIds = [];
    let gutterRows = [];
    const refresh = () => {
      const text = editor.getValue();
      const entries = parseRawSettings(text, predicates);
      const problems = findRawLineProblems(text, entries)
        .concat(findRawDuplicateLines(entries))
        .sort((a, b) => a.line - b.line);

      markerIds.forEach((id) => editor.session.removeMarker(id));
      gutterRows.forEach((row) =>
        editor.session.removeGutterDecoration(row, "raw-problem-gutter"),
      );
      markerIds = [];
      gutterRows = [];
      problems.forEach((problem) => {
        const row = problem.line - 1;
        markerIds.push(
          editor.session.addMarker(
            new AceRange(row, 0, row, Infinity),
            "raw-problem-line",
            "fullLine",
          ),
        );
        editor.session.addGutterDecoration(row, "raw-problem-gutter");
        gutterRows.push(row);
      });
      editor.session.setAnnotations(
        editor.session
          .getAnnotations()
          .filter((annotation) => !annotation.rawProblem)
          .concat(
            problems.map((problem) => ({
              row: problem.line - 1,
              column: 0,
              type: "error",
              rawProblem: true,
              text: rawProblemMessage(problem),
            })),
          ),
      );

      const count = problems.length;
      if (tile) tile.textContent = count;
      if (tileWrap) {
        tileWrap.classList.toggle("has-problems", count > 0);
        tileWrap.classList.toggle("is-red", count > 0);
        tileWrap.classList.toggle("is-green", count === 0);
      }
      if (cap)
        cap.textContent = count
          ? t("raw_page.tile_problems_cap_bad", "Fix them before saving")
          : t("raw_page.tile_problems_cap_ok", "Ready to save");
      saveButtons.forEach((button) => {
        button.setAttribute("aria-disabled", String(count > 0));
        if (count)
          button.setAttribute(
            "title",
            t("raw_page.save_blocked", "Fix the problems first"),
          );
        else button.removeAttribute("title");
      });

      if (!list) return;
      list.textContent = "";
      if (!count) return;
      const box = document.createElement("div");
      box.className = "alert alert-danger raw-problems-alert";
      box.setAttribute("role", "alert");
      const heading = document.createElement("strong");
      heading.textContent =
        count === 1
          ? t(
              "raw_page.problems_one",
              "{{count}} problem to fix before saving.",
              { count },
            )
          : t("raw_page.problems", "{{count}} problems to fix before saving.", {
              count,
            });
      const items = document.createElement("ul");
      problems.slice(0, RAW_PROBLEMS_SHOWN).forEach((problem) => {
        const item = document.createElement("li");
        const jump = document.createElement("button");
        jump.type = "button";
        jump.className = "btn btn-link btn-sm p-0 raw-problem-goto";
        jump.setAttribute("data-raw-line", String(problem.line));
        jump.textContent = t("raw_page.problem_line", "Line {{line}}", {
          line: problem.line,
        });
        item.appendChild(jump);
        item.appendChild(
          document.createTextNode(" " + rawProblemMessage(problem)),
        );
        items.appendChild(item);
      });
      if (count > RAW_PROBLEMS_SHOWN) {
        const more = document.createElement("li");
        more.textContent = t("raw_page.problem_more", "...and {{count}} more", {
          count: count - RAW_PROBLEMS_SHOWN,
        });
        items.appendChild(more);
      }
      box.appendChild(heading);
      box.appendChild(items);
      list.appendChild(box);
    };
    if (list)
      list.addEventListener("click", (event) => {
        const jump =
          event.target.closest && event.target.closest("[data-raw-line]");
        if (!jump) return;
        editor.gotoLine(Number(jump.getAttribute("data-raw-line")), 0, true);
        editor.focus();
      });
    editor.on("change", refresh);
    refresh();
  };
  // END raw-problems

  // Raw editor search: the design's in-card search with previous / next, on top of ACE's own finder.
  const setupRawSearch = (editor) => {
    const input = document.getElementById("raw-config-search");
    if (!input) return;
    const prev = document.getElementById("raw-config-search-prev");
    const next = document.getElementById("raw-config-search-next");
    const find = (backwards, skipCurrent) => {
      const needle = input.value;
      if (!needle) return;
      editor.find(needle, {
        backwards,
        wrap: true,
        caseSensitive: false,
        skipCurrent,
      });
    };
    const hitn = document.getElementById("raw-config-hitn");
    const showCount = () => {
      if (!hitn) return;
      const needle = input.value;
      const { total, current } = rawSearchCount(
        editor.getValue(),
        needle,
        editor.session.doc.positionToIndex(editor.getSelectionRange().start),
      );
      hitn.textContent = !needle
        ? ""
        : total
          ? t("raw_page.hit_count", "{{current}} / {{total}}", {
              current,
              total,
            })
          : t("raw_page.hit_none", "No match");
      hitn.classList.toggle("is-none", Boolean(needle) && !total);
    };
    const findAndCount = (backwards, skipCurrent) => {
      find(backwards, skipCurrent);
      showCount();
    };
    input.addEventListener("input", () => findAndCount(false, false));
    input.addEventListener("keydown", (event) => {
      if (event.key !== "Enter") return;
      event.preventDefault();
      findAndCount(event.shiftKey, true);
    });
    if (prev) prev.addEventListener("click", () => findAndCount(true, true));
    if (next) next.addEventListener("click", () => findAndCount(false, true));
  };

  $(".ace-editor").each(function () {
    const $editorElement = $(this);
    const sourceSelector = $editorElement.data("source");
    const $source = sourceSelector ? $(sourceSelector) : null;
    let initialContent = "";

    if ($source && $source.length) {
      if ($source.is("textarea, input")) {
        initialContent = $source.val() || "";
      } else {
        initialContent = ($source.text() || "").trim();
      }
    } else {
      initialContent = $editorElement.text().trim();
    }

    const editor = ace.edit(this);

    editor.session.setMode("ace/mode/nginx");
    // const language = $(this).data("language"); // TODO: Support ModSecurity
    // if (language === "NGINX") {
    //   editor.session.setMode("ace/mode/nginx");
    // } else {
    //   editor.session.setMode("ace/mode/text"); // Default mode if language is unrecognized
    // }

    const method = $editorElement.data("method");
    const explicitReadOnly = $editorElement.data("readonly");
    if (typeof explicitReadOnly !== "undefined") {
      editor.setReadOnly(
        explicitReadOnly === true || explicitReadOnly === "true",
      );
    } else if (
      method !== "ui" &&
      method !== "api" &&
      method !== "wizard" &&
      method !== "default"
    ) {
      editor.setReadOnly(true);
    }

    // Set the editor's initial content
    editor.setValue(initialContent, -1); // The second parameter moves the cursor to the start

    editor.setOptions({
      fontSize: "13px",
      showPrintMargin: false,
      tabSize: 2,
      useSoftTabs: true,
      wrap: true,
    });

    editor.renderer.setPadding(12);
    editor.renderer.setScrollMargin(16, 16);
    editors.push(editor);

    const elementId = $editorElement.attr("id");
    if (elementId) {
      editorRegistry[elementId] = editor;
    }

    if (elementId === "raw-config-editor") {
      // Env-style settings get their own fold-aware mode instead of the generic
      // nginx grammar: multiline file values (PEM/base64) collapse under their
      // KEY= header. The fold predicates come from the SAME #raw-known-keys the
      // save-time parser uses (issue #3651) and are stashed on the session so
      // the (schema-agnostic) FoldMode can read them.
      const rawFoldPreds = makeRawKeyPredicates();
      const lineKeyMatches = (line, test) => {
        const key = rawFoldPreds.keyOfLine(line || "");
        return key !== null && test(key);
      };
      editor.session.$bwRawFold = {
        isKnownKeyLine: (line) =>
          lineKeyMatches(line, rawFoldPreds.isKnownSettingKey),
        isMultilineKeyLine: (line) =>
          lineKeyMatches(line, rawFoldPreds.isMultilineKey),
      };
      editor.session.setMode("ace/mode/bunkerweb_settings");

      // foldAll()/the gutter chevron create folds with the default "..."
      // placeholder; copy back the FoldMode's "⋯ N lines" label (same trick as
      // the logs viewer).
      editor.session.on("changeFold", (e) => {
        const fold = e.data;
        if (
          e.action === "add" &&
          fold &&
          fold.placeholder === "..." &&
          fold.range &&
          fold.range.placeholder
        ) {
          fold.placeholder = fold.range.placeholder;
        }
      });

      // Collapse-all / expand-all toggle in the raw toolbar (default expanded).
      const $foldToggle = $(".raw-config-fold-toggle");
      if ($foldToggle.length) {
        let collapsed = false;
        $foldToggle.on("click", function () {
          collapsed = !collapsed;
          $(this)
            .toggleClass("active", collapsed)
            .attr("aria-pressed", String(collapsed));
          if (collapsed) editor.session.foldAll();
          else editor.session.unfold();
        });
      }

      editor.commands.addCommand({
        name: "saveRawConfigShortcut",
        bindKey: { win: "Ctrl-S", mac: "Command-S" },
        exec: () => {
          triggerRawConfigSave();
        },
        readOnly: false,
      });

      const $rawConfigHidden = $("#raw-config");
      if ($rawConfigHidden.length) {
        $rawConfigHidden.val(editor.getValue());
        editor.on("change", () => {
          $rawConfigHidden.val(editor.getValue());
        });
      }

      // Mirror direct edits to the IS_DRAFT line back into the canonical
      // #is-draft hidden input (and the visible toggle button). The form-build
      // path posts IS_DRAFT from #is-draft, so without this sync a user typing
      // IS_DRAFT=yes directly in the raw editor would never reach the route.
      const syncDraftFromEditor = () => {
        const $draftInput = $("#is-draft");
        if (!$draftInput.length) return;
        const draftLine = editor
          .getValue()
          .split("\n")
          .map((l) => l.trim())
          .find((l) => /^IS_DRAFT\s*=/.test(l));
        if (!draftLine) return;
        const value = draftLine.split("=").slice(1).join("=").trim();
        if (value !== "yes" && value !== "no") return;
        if ($draftInput.val() === value) return;
        $draftInput.val(value);
        const statusKey = value === "yes" ? "status.draft" : "status.online";
        $(".toggle-draft").html(
          `<i class="bx bx-sm bx-${
            value === "yes" ? "file-blank" : "globe"
          }"></i>&nbsp; <span data-i18n="${statusKey}">${t(statusKey)}</span>`,
        );
      };
      syncDraftFromEditor();
      editor.on("change", syncDraftFromEditor);

      setupRawDisabledHighlight(editor);
      setupRawDraftActions(editor);
      setupRawTiles(editor);
      setupRawProblems(editor);
      setupRawSearch(editor);

      // Reset: back to the text the page was loaded with, enabled only once it differs.
      const resetBtn = document.getElementById("raw-config-reset");
      if (resetBtn) {
        const loaded = editor.getValue();
        const sync = () => {
          resetBtn.disabled = editor.getValue() === loaded;
        };
        editor.on("change", sync);
        resetBtn.addEventListener("click", () => {
          editor.setValue(loaded, -1);
          editor.focus();
        });
        sync();
      }
    }

    if ($source && $source.length && $source.is("textarea, input")) {
      $source.val(editor.getValue());
      editor.on("change", () => {
        $source.val(editor.getValue());
      });
    }
  });

  var theme = $("#theme").val();

  function setEditorTheme() {
    editors.forEach((editor) => {
      if (theme === "dark") {
        editor.setTheme("ace/theme/cloud9_night");
      } else {
        editor.setTheme("ace/theme/cloud9_day");
      }
    });
  }

  setEditorTheme();

  $("#dark-mode-toggle").on("change", function () {
    setTimeout(() => {
      theme = $("#theme").val();
      setEditorTheme();
    }, 30);
  });

  $(document).on("keydown.rawConfigShortcut", function (e) {
    if (!(e.ctrlKey || e.metaKey)) return;
    if (e.key.toLowerCase() !== "s") return;
    if (!$(".raw-config-container").length) return;

    if ($(e.target).hasClass("ace_text-input")) return;

    // Was `currentMode === "raw"`, a module variable the mode machinery kept in sync. The
    // pane's own state is the honest source now, and the gate is not optional: the raw text
    // is server-rendered once and never re-derived from the compose pane, so a Ctrl-S while
    // compose is showing would submit the ORIGINAL config and silently discard every compose
    // edit. Regenerating raw on tab-show is S3.5's job; refusing here is this slice's.
    if ($("#navs-modes-raw").hasClass("active")) {
      e.preventDefault();
      triggerRawConfigSave();
    }
  });
});
