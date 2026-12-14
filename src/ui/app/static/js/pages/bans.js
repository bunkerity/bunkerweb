$(document).ready(function () {
  // Ensure i18next is loaded before using it
  const t =
    typeof i18next !== "undefined"
      ? i18next.t
      : (key, fallback) => fallback || key; // Fallback

  var actionLock = false;
  // Set once the runtime probe found a service with CROWDSEC_BAN_REFRESH above 0: every later draw and
  // export then merges the live CrowdSec leases the database has not learned yet.
  let runtimeLeases = false;
  let addBanNumber = 1;
  const baseFlagsUrl = $("#base_flags_url").val().trim();
  const esc = (value) =>
    String(value ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  const crowdsecUrl = $("#crowdsec-url").val().trim();
  const isReadOnly = $("#is-read-only").val().trim() === "True";
  const userReadOnly = $("#user-read-only").val().trim() === "True";

  // Build the server-side export URL, forwarding the current search,
  // ordering, and any active SearchPanes selections so the file matches
  // what the user sees in the table (all columns, all matching rows).
  const buildBansExportUrl = (dt, format) => {
    const exportParams = {
      ...getDataTableStateParams(dt),
      csrf_token: $("#csrf_token").val(),
      ...(runtimeLeases ? { runtime_leases: "1" } : {}),
    };

    return `${window.location.pathname}/export/${format}?${$.param(
      exportParams,
    )}`;
  };

  const headers = [
    {
      title: "Date",
      tooltip: "The date and time when the Ban was created",
      i18n: "tooltip.table.bans.date",
    },
    {
      title: "IP Address",
      tooltip: "The banned IP address",
      i18n: "tooltip.table.bans.ip_address",
    },
    {
      title: "Country",
      tooltip: "The banned IP country",
      i18n: "tooltip.table.bans.country",
    },
    {
      title: "Reason",
      tooltip: "The reason why the Report was created",
      i18n: "tooltip.table.bans.reason",
    },
    {
      title: "Scope",
      tooltip: "The scope of the ban (global or service-specific)",
      i18n: "tooltip.table.bans.scope",
    },
    {
      title: "Service",
      tooltip: "The service that created the ban",
      i18n: "tooltip.table.bans.service",
    },
    {
      title: "End date",
      tooltip: "The end date of the Ban",
      i18n: "tooltip.table.bans.end_date",
    },
    {
      title: "Time left",
      tooltip: "The time left until the Ban expires",
      i18n: "tooltip.table.bans.time_left",
    },
    {
      title: "Actions",
      tooltip: "Actions that can be performed on the ban",
      i18n: "tooltip.table.bans.actions",
    },
  ];

  // Country-flag cell rendering lives in the shared components/country-flag.html /
  // static/js/components/country-flag.js helper (window.BWCountryFlag) -- see that
  // file's doc comment.

  // The delegated tooltip reads data-bs-original-title when it opens, so the country
  // titles are rewritten in place: BWCountryFlag.updateTooltips() would also dispose
  // and rebuild every tooltip of the page.
  const updateCountryTitles = () => {
    $("#bans [data-country]").each(function () {
      const $elem = $(this);
      const countryCode = $elem.attr("data-country");
      const countryName = t(
        countryCode === "unknown"
          ? "country.not_applicable"
          : `country.${countryCode}`,
        "Unknown",
      );
      if (countryName && countryName !== "country.not_applicable") {
        $elem.attr("data-bs-original-title", countryName);
      }
    });
  };

  // Utility functions
  function addDays(date, days) {
    const result = new Date(date);
    result.setDate(result.getDate() + days);
    return result;
  }

  function addHours(date, hours) {
    const result = new Date(date);
    result.setHours(result.getHours() + hours);
    return result;
  }

  function formatDate(date) {
    const year = date.getFullYear();
    let month = date.getMonth() + 1; // Months are zero-based in JavaScript
    let day = date.getDate();

    // Pad month and day with leading zeros if needed
    month = month < 10 ? "0" + month : month;
    day = day < 10 ? "0" + day : day;

    return `${year}-${month}-${day}`;
  }

  function formatTime(date) {
    let hours = date.getHours();
    let minutes = date.getMinutes();

    // Pad hours and minutes with leading zeros if needed
    hours = hours < 10 ? "0" + hours : hours;
    minutes = minutes < 10 ? "0" + minutes : minutes;

    return `${hours}:${minutes}`;
  }

  // Select the Flatpickr input elements
  const flatpickrDatetime = $("[type='flatpickr-datetime']");

  // Get the current date and times
  const currentDatetime = new Date();
  const minDatetime = addHours(currentDatetime, 1);
  const defaultDatetime = addDays(currentDatetime, 1);

  // Format dates and times
  const minDateStr = formatDate(minDatetime);
  const minTimeStr = formatTime(minDatetime);

  // Create the minMaxTime table
  const minMaxTable = {
    [minDateStr]: {
      minTime: minTimeStr,
    },
  };

  const getTimeZoneOffset = () => {
    const offset = -currentDatetime.getTimezoneOffset(); // getTimezoneOffset returns minutes behind UTC
    const sign = offset >= 0 ? "+" : "-";
    const absOffset = Math.abs(offset);
    const hours = String(Math.floor(absOffset / 60)).padStart(2, "0");
    const minutes = String(absOffset % 60).padStart(2, "0");
    return `${sign}${hours}:${minutes}`;
  };

  // Initialize Flatpickr with altInput and altFormat
  const originalFlatpickr = flatpickrDatetime.flatpickr({
    ...window.bwFlatpickr.options(),
    enableTime: true,
    dateFormat: "Y-m-d\\TH:i:S", // ISO format
    altInput: true,
    altFormat: "F j, Y h:i K", // User-friendly display format
    time_24hr: true,
    defaultDate: defaultDatetime,
    minDate: minDatetime,
    plugins: [
      new minMaxTimePlugin({
        table: minMaxTable,
      }),
    ],
  });

  const destroyBanFlatpickr = ($banItem) => {
    if (!$banItem || !$banItem.length) return;
    const seenInputs = new Set();

    $banItem.find("input").each(function () {
      if (!this || seenInputs.has(this)) return;
      seenInputs.add(this);

      const flatpickrInstance = this._flatpickr;
      if (
        flatpickrInstance &&
        typeof flatpickrInstance.destroy === "function"
      ) {
        flatpickrInstance.destroy();
      }
    });
  };

  // Function to set up the unban modal
  const setupUnbanModal = (bans, filteredState = null) => {
    const $modalBody = $("#selected-ips-unban");
    $modalBody.empty(); // Clear previous content

    // Create and append the header row
    const $header = $(`
      <ul class="list-group list-group-horizontal w-100">
        <li class="list-group-item bg-secondary text-white" style="flex: 1 0;">
          <div class="ms-2 me-auto">
            <div class="fw-bold" data-i18n="table.header.ip_address">${t(
              "table.header.ip_address",
            )}</div>
          </div>
        </li>
        <li class="list-group-item bg-secondary text-white" style="flex: 1 0;">
          <div class="fw-bold" data-i18n="table.header.scope">${t(
            "table.header.scope",
          )}</div>
        </li>
        <li class="list-group-item bg-secondary text-white" style="flex: 1 0;">
          <div class="fw-bold" data-i18n="table.header.time_left">${t(
            "table.header.time_left",
          )}</div>
        </li>
      </ul>
    `);
    $modalBody.append($header);

    // Iterate over bans and append list items
    bans.forEach((ban) => {
      const scopeText =
        ban.ban_scope === "global"
          ? t("scope.global", "Global")
          : t("scope.service_specific", "Service-specific");
      const serviceText =
        ban.ban_scope === "service"
          ? ` (${ban.service || t("status.default_server", "default server")})`
          : "";

      const $row = $(`
        <ul class="list-group list-group-horizontal w-100">
          <li class="list-group-item" style="flex: 1 0;">
            <div class="ms-2 me-auto">
              <div class="fw-bold ban-ip-label"></div>
            </div>
          </li>
          <li class="list-group-item" style="flex: 1 0;">
            <div class="ms-2 me-auto ban-scope-label"></div>
          </li>
          <li class="list-group-item" style="flex: 1 0;">
            <div class="ms-2 me-auto ban-time-label"></div>
          </li>
        </ul>
      `);
      // The service name is user-controlled: insert every value as text, never as markup.
      $row.find(".ban-ip-label").text(ban.ip);
      $row.find(".ban-scope-label").text(`${scopeText}${serviceText}`);
      $row.find(".ban-time-label").text(ban.time_remaining);
      $modalBody.append($row);
    });

    // Show the modal
    const $unbanModal = $("#modal-unban-ips");
    const $form = $unbanModal.find("form");
    $form.find(".filtered-selection-input").remove();
    if (filteredState) {
      $modalBody.empty();
      appendDataTableParamsInputs(
        $form,
        filteredState.params,
        "filtered-selection-input",
      );
      appendDataTableParamsInputs(
        $form,
        { selection_mode: "filtered", source: "bans" },
        "filtered-selection-input",
      );
    }
    const modalInstance = new bootstrap.Modal($unbanModal[0]);

    const alertTextKey = filteredState
      ? "modal.body.unban_filtered_confirmation"
      : bans.length > 1
        ? "modal.body.unban_confirmation_alert_plural"
        : "modal.body.unban_confirmation_alert";
    const alertFallback = filteredState
      ? "Are you sure you want to unban all {{count}} matching bans?"
      : "Are you sure you want to unban the selected IP address(es)?";
    $unbanModal
      .find(".alert")
      .attr("data-i18n", alertTextKey)
      .text(t(alertTextKey, alertFallback, { count: filteredState?.count }));

    modalInstance.show();

    // Set the hidden input value
    $("#selected-ips-input-unban").val(
      filteredState ? "" : JSON.stringify(bans),
    );
  };

  // Function to set up the update duration modal
  const setupUpdateDurationModal = (bans, filteredState = null) => {
    const $modalBody = $("#selected-ips-update-duration");
    $modalBody.empty(); // Clear previous content

    // Create and append the header row
    const $header = $(`
      <ul class="list-group list-group-horizontal w-100">
        <li class="list-group-item bg-secondary text-white" style="flex: 1 0;">
          <div class="ms-2 me-auto">
            <div class="fw-bold" data-i18n="table.header.ip_address">${t(
              "table.header.ip_address",
            )}</div>
          </div>
        </li>
        <li class="list-group-item bg-secondary text-white" style="flex: 1 0;">
          <div class="fw-bold" data-i18n="table.header.scope">${t(
            "table.header.scope",
          )}</div>
        </li>
        <li class="list-group-item bg-secondary text-white" style="flex: 1 0;">
          <div class="fw-bold" data-i18n="table.header.current_time_left">${t(
            "table.header.current_time_left",
          )}</div>
        </li>
      </ul>
    `);
    $modalBody.append($header);

    // Iterate over bans and append list items
    bans.forEach((ban) => {
      const scopeText =
        ban.ban_scope === "global"
          ? t("scope.global", "Global")
          : t("scope.service_specific", "Service-specific");
      const serviceText =
        ban.ban_scope === "service"
          ? ` (${ban.service || t("status.default_server", "default server")})`
          : "";

      const $row = $(`
        <ul class="list-group list-group-horizontal w-100">
          <li class="list-group-item" style="flex: 1 0;">
            <div class="ms-2 me-auto">
              <div class="fw-bold ban-ip-label"></div>
            </div>
          </li>
          <li class="list-group-item" style="flex: 1 0;">
            <div class="ms-2 me-auto ban-scope-label"></div>
          </li>
          <li class="list-group-item" style="flex: 1 0;">
            <div class="ms-2 me-auto ban-time-label"></div>
          </li>
        </ul>
      `);
      // The service name is user-controlled: insert every value as text, never as markup.
      $row.find(".ban-ip-label").text(ban.ip);
      $row.find(".ban-scope-label").text(`${scopeText}${serviceText}`);
      $row.find(".ban-time-label").text(ban.time_remaining);
      $modalBody.append($row);
    });

    // Show the modal
    const $updateDurationModal = $("#modal-update-duration");
    if (filteredState) {
      $modalBody.empty();
    }
    $updateDurationModal.data("filtered-state", filteredState);
    const alertTextKey = filteredState
      ? "modal.body.update_filtered_duration_alert"
      : "modal.body.update_duration_alert";
    const alertFallback = filteredState
      ? "Select a new duration for all {{count}} matching bans:"
      : "Select a new duration for the selected bans:";
    $updateDurationModal
      .find(".alert")
      .attr("data-i18n", alertTextKey)
      .text(t(alertTextKey, alertFallback, { count: filteredState?.count }));
    const modalInstance = new bootstrap.Modal($updateDurationModal[0]);
    modalInstance.show();

    // Set the hidden input value
    $("#selected-ips-input-update-duration").val(
      filteredState ? "" : JSON.stringify(bans),
    );

    // Initialize flatpickr for custom duration after modal is shown
    const customEndDateInput = $("#custom-end-date");
    if (!customEndDateInput[0]._flatpickr) {
      customEndDateInput.flatpickr({
        ...window.bwFlatpickr.options(),
        enableTime: true,
        dateFormat: "Y-m-d\\TH:i:S",
        altInput: true,
        altFormat: "F j, Y h:i K",
        time_24hr: true,
        defaultDate: defaultDatetime,
        minDate: minDatetime,
        plugins: [new minMaxTimePlugin({ table: minMaxTable })],
      });
    }
  };

  // Handle duration select change to show/hide custom fields
  $(document).on("change", "#duration-select", function () {
    const $customFields = $("#custom-duration-fields");
    const $customEndDate = $("#custom-end-date");

    if ($(this).val() === "custom") {
      $customFields.show();
      $customEndDate.prop("required", true);
    } else {
      $customFields.hide();
      $customEndDate.prop("required", false);
    }
  });

  // Handle update duration form submission
  $(document).on("submit", "#modal-update-duration form", function (e) {
    e.preventDefault();

    const duration = $("#duration-select").val();
    const filteredState = $("#modal-update-duration").data("filtered-state");
    const customEndDate = $("#custom-end-date").val();
    if (duration === "custom" && !customEndDate) {
      alert(
        t("alert.custom_end_date_required", "Please select a custom end date."),
      );
      return;
    }

    // Computed once, at submit time: the flatpickr `minDate` was set when the modal was built
    // and does not age, so a tab left open can let a "valid" pick be in the past by the time the
    // form is actually submitted. `exp <= 0` collides with the PERMANENT-ban sentinel elsewhere,
    // so it must be refused here instead of silently clamped to 0 (QA-UI M30).
    let customEndDateWithOffset = null;
    let customExp = null;
    if (duration === "custom") {
      customEndDateWithOffset = `${customEndDate}${getTimeZoneOffset()}`;
      customExp = Math.floor(
        new Date(customEndDateWithOffset).getTime() / 1000 - Date.now() / 1000,
      );
      if (customExp <= 0) {
        alert(
          t(
            "alert.custom_end_date_past",
            "The custom end date must be in the future.",
          ),
        );
        return;
      }
    }

    if (filteredState) {
      const form = $("<form>", {
        method: "POST",
        action: `${window.location.pathname}/update_duration`,
        class: "visually-hidden",
      });
      appendDataTableParamsInputs(form, filteredState.params);
      appendDataTableParamsInputs(form, {
        csrf_token: $("#csrf_token").val(),
        selection_mode: "filtered",
        source: "bans",
        duration: duration,
      });
      if (duration === "custom") {
        appendDataTableParamsInputs(form, {
          end_date: customEndDateWithOffset,
          custom_exp: customExp,
        });
      }
      form.appendTo("body").submit();
      return;
    }

    const bansData = JSON.parse($("#selected-ips-input-update-duration").val());

    // Prepare updates array
    const updates = bansData
      .map((ban) => {
        const update = {
          ip: ban.ip,
          duration: duration,
          ban_scope: ban.ban_scope,
          service: ban.service,
        };

        // Add custom duration data if applicable
        if (duration === "custom") {
          update.end_date = customEndDateWithOffset;
          update.custom_exp = customExp;
        }

        return update;
      })
      .filter((update) => update !== null);

    if (updates.length === 0) {
      return;
    }

    // Create and submit the form
    const form = $("<form>", {
      method: "POST",
      action: `${window.location.pathname}/update_duration`,
      class: "visually-hidden",
    });
    form.append(
      $("<input>", {
        type: "hidden",
        name: "csrf_token",
        value: $("#csrf_token").val(),
      }),
    );
    form.append(
      $("<input>", {
        type: "hidden",
        name: "updates",
        value: JSON.stringify(updates),
      }),
    );
    form.appendTo("body").submit();
  });

  // DataTable Layout and Buttons
  const layout = {
    top1: {
      searchPanes: {
        viewTotal: true,
        cascadePanes: true,
        collapse: false,
        columns: [2, 4, 6, 7, 8],
      },
    },
    topStart: {},
    topEnd: {
      search: true,
      buttons: [
        {
          extend: "toggle_filters",
          className: "btn btn-sm btn-outline-primary toggle-filters",
        },
      ],
    },
    bottomStart: {
      pageLength: {
        menu: [10, 25, 50, 100, 500, 1000],
      },
      info: true,
    },
  };

  // Scope menu (toolbar): All / Global / Services. The table is `serverSide` and /bans/fetch already
  // filters on the Scope search pane, so the menu asks the server through that same parameter,
  // `searchPanes[scope][0]`. The filtered actions and the exports read it back from the last
  // request (getDataTableStateParams), so they follow the menu with nothing else wired. The pane's
  // value for service bans is "service", not the menu's "services".
  let banScope = "all";
  const BAN_SCOPES = {
    all: { icon: "bx-layer", pane: null },
    global: { icon: "bx-globe", pane: "global" },
    services: { icon: "bx-server", pane: "service" },
  };
  // The texts are written out per scope, with their English fallback beside the key.
  const banScopeLabel = (scope) =>
    ({
      all: t("bans.scope_menu.all", "All scopes"),
      global: t("bans.scope_menu.global", "Global"),
      services: t("bans.scope_menu.services", "Services"),
    })[scope];
  const banScopeHint = (scope) =>
    ({
      all: t("bans.scope_menu.hint_all", "all bans"),
      global: t("bans.scope_menu.hint_global", "global bans only"),
      services: t("bans.scope_menu.hint_services", "service bans only"),
    })[scope];
  // Runs on `preXhr` after the SearchPanes handler, so the menu wins over a selection made in the
  // Scope pane; the other panes keep theirs.
  const banScopeRequest = (data) => {
    const pane = BAN_SCOPES[banScope].pane;
    if (!pane) return data;
    data.searchPanes = data.searchPanes || {};
    data.searchPanes.scope = { 0: pane };
    return data;
  };
  const syncBanScopeButton = () => {
    const scope = BAN_SCOPES[banScope];
    const allIcons = Object.values(BAN_SCOPES)
      .map((entry) => entry.icon)
      .join(" ");
    const hint = banScopeHint(banScope);
    const $button = $(".bans-scope-btn");
    $button.find(".bx").removeClass(allIcons).addClass(scope.icon);
    $button.find(".bans-scope-label").text(banScopeLabel(banScope));
    $button
      .toggleClass("is-active", banScope !== "all")
      .attr(
        "aria-label",
        t("bans.scope_menu.aria", "Scope: {{hint}}", { hint }),
      );
  };
  const setBanScope = (key, dt) => {
    if (!BAN_SCOPES[key] || key === banScope) return;
    banScope = key;
    syncBanScopeButton();
    const hint = banScopeHint(key);
    const live = document.getElementById("bans-live-status");
    if (live) {
      live.textContent = t("bans.scope_menu.showing", "Showing {{hint}}.", {
        hint,
      });
    }
    // a user change, so the paging goes back to the first page (and the live-update flash stays off)
    dt.ajax.reload();
  };

  layout.topStart.buttons = [
    {
      extend: "colvis",
      columns: "th:not(:nth-child(-n+3))",
      text: `<span class="tf-icons bx bx-columns bx-18px me-md-2"></span><span class="d-none d-md-inline" data-i18n="button.columns">${t(
        "button.columns",
        "Columns",
      )}</span>`,
      className: "btn btn-sm btn-outline-primary rounded-start",
      columnText: function (dt, idx, title) {
        const headerCell = dt.column(idx).header();
        const $header = $(headerCell);
        const $translatableElement = $header.find("[data-i18n]");
        let i18nKey = $translatableElement.data("i18n");
        let translatedTitle = title;
        if (i18nKey) {
          translatedTitle = t(i18nKey, title);
        } else {
          translatedTitle = $header.text().trim() || title;
        }
        return `${idx + 1}. <span data-i18n="${
          i18nKey || ""
        }">${translatedTitle}</span>`;
      },
    },
    {
      extend: "colvisRestore",
      text: `<span class="tf-icons bx bx-reset bx-18px me-2"></span><span class="d-none d-md-inline" data-i18n="button.reset_columns">${t(
        "button.reset_columns",
        "Reset columns",
      )}</span>`,
      className: "btn btn-sm btn-outline-primary d-none d-md-inline",
    },
    {
      extend: "collection",
      text: `<span class="tf-icons bx bx-export bx-18px me-md-2"></span><span class="d-none d-md-inline" data-i18n="button.export">${t(
        "button.export",
        "Export",
      )}</span>`,
      className: "btn btn-sm btn-outline-primary",
      buttons: [
        {
          extend: "copy",
          text: `<span class="tf-icons bx bx-copy bx-18px me-2"></span><span data-i18n="button.copy_visible">${t(
            "button.copy_visible",
            "Copy visible",
          )}</span>`,
          exportOptions: {
            columns: ":visible:not(:nth-child(-n+2)):not(:last-child)",
          },
        },
        {
          text: `<span class="tf-icons bx bx-table bx-18px me-2"></span>CSV`,
          className: "buttons-csv",
          action: function (e, dt, button, config) {
            window.location.href = buildBansExportUrl(dt, "csv");
          },
        },
        {
          text: `<span class="tf-icons bx bx-table bx-18px me-2"></span>Excel`,
          className: "buttons-excel",
          action: function (e, dt, button, config) {
            window.location.href = buildBansExportUrl(dt, "excel");
          },
        },
      ],
    },
    {
      extend: "auto_refresh",
      className: "btn btn-sm btn-outline-primary ar-btn",
    },
    {
      extend: "collection",
      text: `<span class="tf-icons bx bx-layer bx-18px me-md-2" aria-hidden="true"></span><span class="d-none d-md-inline bans-scope-label">${t(
        "bans.scope_menu.all",
        "All scopes",
      )}</span>`,
      className: "btn btn-sm btn-outline-primary bans-scope-btn",
      buttons: Object.keys(BAN_SCOPES).map((key) => ({
        text: `<span class="tf-icons bx ${BAN_SCOPES[key].icon} bx-18px me-2" aria-hidden="true"></span><span>${banScopeLabel(
          key,
        )}</span>`,
        className: "bans-scope-item",
        // the items are built each time the menu opens: mark the current one then
        init: function (dt, node) {
          $(node)
            .toggleClass("active dt-button-active", key === banScope)
            .attr("aria-current", key === banScope ? "true" : null);
        },
        action: (e, dt) => setBanScope(key, dt),
      })),
    },
    {
      extend: "collection",
      text: `<span class="tf-icons bx bx-play bx-18px me-md-2"></span><span class="d-none d-md-inline" data-i18n="button.actions">${t(
        "button.actions",
        "Actions",
      )}</span>`,
      className: "btn btn-sm btn-outline-primary action-button disabled",
      buttons: [
        { extend: "unban_ips", className: "text-danger" },
        {
          text: `<span class="tf-icons bx bx-timer bx-18px me-2"></span><span data-i18n="button.update_duration">${t(
            "button.update_duration",
            "Update Duration",
          )}</span>`,
          className: "text-warning",
          action: function (e, dt, node, config) {
            if (isReadOnly) {
              alert(
                t(
                  "alert.readonly_mode",
                  "This action is not allowed in read-only mode.",
                ),
              );
              return;
            }
            if (actionLock) return;
            actionLock = true;
            $(".dt-button-background").click();

            const bans = getSelectedBans();
            if (bans.length === 0) {
              actionLock = false;
              return;
            }
            setupUpdateDurationModal(bans);
            actionLock = false;
          },
        },
        { extend: "spacer", style: "dropdown-divider" },
        {
          text: `<span class="tf-icons bx bx-time-five bx-18px me-2"></span><span data-i18n="button.set_1h">${t(
            "button.set_1h",
            "Set 1 Hour",
          )}</span>`,
          action: (e, dt, node, config) => {
            updateSelectedBansDuration("1h");
          },
        },
        {
          text: `<span class="tf-icons bx bx-time bx-18px me-2"></span><span data-i18n="button.set_24h">${t(
            "button.set_24h",
            "Set 24 Hours",
          )}</span>`,
          action: (e, dt, node, config) => {
            updateSelectedBansDuration("24h");
          },
        },
        {
          text: `<span class="tf-icons bx bx-calendar-week bx-18px me-2"></span><span data-i18n="button.set_1w">${t(
            "button.set_1w",
            "Set 1 Week",
          )}</span>`,
          action: (e, dt, node, config) => {
            updateSelectedBansDuration("1w");
          },
        },
        {
          text: `<span class="tf-icons bx bx-infinite bx-18px me-2"></span><span data-i18n="button.set_permanent">${t(
            "button.set_permanent",
            "Set Permanent",
          )}</span>`,
          className: "text-danger",
          action: (e, dt, node, config) => {
            updateSelectedBansDuration("permanent");
          },
        },
      ],
    },
    {
      extend: "collection",
      text: `<span class="tf-icons bx bx-filter-alt bx-18px me-md-2" aria-hidden="true"></span><span class="d-none d-md-inline" data-i18n="button.filtered_actions">${t(
        "button.filtered_actions",
        "Filtered actions",
      )}</span>`,
      className: "btn btn-sm btn-outline-primary filtered-action-button",
      buttons: [
        { extend: "unban_filtered_bans", className: "text-danger" },
        { extend: "update_filtered_bans", className: "text-warning" },
      ],
      init: function (dt, node) {
        const updateState = () => {
          const hasMatches = dt.page.info().recordsDisplay > 0;
          $(node)
            .toggleClass("disabled", isReadOnly || !hasMatches)
            .prop("disabled", isReadOnly || !hasMatches);
        };
        dt.on("draw.filteredBanActions", updateState);
        updateState();
      },
    },
  ];

  let autoRefresh = false;
  let autoRefreshInterval = null;
  const sessionAutoRefresh = sessionStorage.getItem("bansAutoRefresh");

  // The toggle button is rendered by DataTables after this file runs, so its state is applied
  // from here whenever it may have appeared (after init and on every draw).
  const liveRegion = document.getElementById("bans-live-status");
  let live = null;
  function syncAutoRefreshButton() {
    $(".ar-btn")
      .toggleClass("is-on", autoRefresh)
      .attr("aria-pressed", autoRefresh ? "true" : "false");
  }

  function toggleAutoRefresh(silent = false) {
    autoRefresh = !autoRefresh;
    sessionStorage.setItem("bansAutoRefresh", autoRefresh);
    syncAutoRefreshButton();
    if (autoRefresh) {
      if (autoRefreshInterval) clearInterval(autoRefreshInterval);
      autoRefreshInterval = setInterval(() => {
        if (!autoRefresh) {
          clearInterval(autoRefreshInterval);
          autoRefreshInterval = null;
        } else {
          if (live) live.arm();
          $(".ar-btn").removeClass("is-tick");
          $("#bans").DataTable().ajax.reload(null, false);
          $(".ar-btn").addClass("is-tick");
        }
      }, 10000); // 10 seconds (TBL-U15: the shipped interval stays)
    } else if (autoRefreshInterval) {
      clearInterval(autoRefreshInterval);
      autoRefreshInterval = null;
    }
    if (liveRegion && !silent) {
      liveRegion.textContent = autoRefresh
        ? t("bans.live.on", "Auto-refresh on, every 10 seconds.")
        : t("bans.live.off", "Auto-refresh paused.");
    }
  }

  if (sessionAutoRefresh === "true") {
    toggleAutoRefresh(true);
  }

  $("#modal-unban-ips").on("hidden.bs.modal", function () {
    $("#selected-ips-unban").empty();
    $("#selected-ips-input-unban").val("");
    $(this).find(".filtered-selection-input").remove();
  });

  $("#modal-update-duration").on("hidden.bs.modal", function () {
    $("#selected-ips-update-duration").empty();
    $("#selected-ips-input-update-duration").val("");
    $(this).removeData("filtered-state");
    // Reset form
    $("#duration-select").val("1h");
    $("#custom-duration-fields").hide();
    $("#custom-end-date").val("");
  });

  // Function to update selected bans duration
  const updateSelectedBansDuration = (duration) => {
    if (isReadOnly) {
      alert(
        t(
          "alert.readonly_mode",
          "This action is not allowed in read-only mode.",
        ),
      );
      return;
    }
    if (actionLock) return;
    actionLock = true;
    $(".dt-button-background").click();

    const bans = getSelectedBans();
    if (bans.length === 0) {
      actionLock = false;
      return;
    }

    // Map ban data to update format
    const updates = bans.map((ban) => ({
      ip: ban.ip,
      duration: duration,
      ban_scope: ban.ban_scope,
      service: ban.service,
    }));

    // Create and submit the form
    const form = $("<form>", {
      method: "POST",
      action: `${window.location.pathname}/update_duration`,
      class: "visually-hidden",
    });
    form.append(
      $("<input>", {
        type: "hidden",
        name: "csrf_token",
        value: $("#csrf_token").val(),
      }),
    );
    form.append(
      $("<input>", {
        type: "hidden",
        name: "updates",
        value: JSON.stringify(updates),
      }),
    );
    form.appendTo("body").submit();
    actionLock = false;
  };

  // The server escapes these fields with markupsafe, which only writes these five entities.
  const decodeEntities = (value) => {
    const entities = {
      "&amp;": "&",
      "&lt;": "<",
      "&gt;": ">",
      "&#34;": '"',
      "&#39;": "'",
    };
    return String(value ?? "").replace(
      /&(?:amp|lt|gt|#34|#39);/g,
      (e) => entities[e],
    );
  };

  // Read a ban from its row data: unlike the cells, it does not move when a column is hidden.
  const banFromRowData = (rowData) => {
    const isService = rowData.scope === "service";
    const service = decodeEntities(rowData.service).trim();
    return {
      ip: decodeEntities(rowData.ip).trim(),
      time_remaining:
        rowData.permanent === true
          ? t("scope.permanent", "Permanent")
          : window.BWBansTimeLeft.text(rowData),
      ban_scope: isService ? "service" : "global",
      // The default server is no service name: nothing is sent, which the routes read as such
      service: !isService || service === "_" || service === "" ? null : service,
      kind: rowData.kind || "ban",
    };
  };

  const getSelectedBans = () => {
    const bans = [];
    if (!$.fn.dataTable.isDataTable("#bans")) return bans;
    $("#bans")
      .DataTable()
      .rows({ selected: true })
      .every(function () {
        bans.push(banFromRowData(this.data() || {}));
      });
    return bans;
  };

  $.fn.dataTable.ext.buttons.auto_refresh = {
    text: `<span class="ar-dot" aria-hidden="true"></span><span data-i18n="button.auto_refresh">${t(
      "button.auto_refresh",
      "Auto refresh",
    )}</span>`,
    action: (e, dt, node, config) => {
      toggleAutoRefresh();
    },
  };

  // Custom Button Definitions
  // "Add ban(s)" moved from the DataTables toolbar to the page-head band
  // (#bans-add-btn); the action itself is unchanged and reused as-is.
  const addBanAction = function () {
    if (isReadOnly) {
      alert(
        t(
          "alert.readonly_mode",
          "This action is not allowed in read-only mode.",
        ),
      );
      return;
    }
    const ban_modal = $("#modal-ban-ips");
    const modal = new bootstrap.Modal(ban_modal);
    modal.show();
  };
  $("#bans-add-btn").on("click", addBanAction);

  const readOnlyAlert = () =>
    alert(
      t("alert.readonly_mode", "This action is not allowed in read-only mode."),
    );

  const postForm = (action, fields) => {
    const form = $("<form>", {
      method: "POST",
      action: `${window.location.pathname}/${action}`,
      class: "visually-hidden",
    });
    Object.entries({ csrf_token: $("#csrf_token").val(), ...fields }).forEach(
      ([name, value]) =>
        form.append($("<input>", { type: "hidden", name, value })),
    );
    form.appendTo("body").submit();
  };

  // Unban all (was Clear all): the filtered unban of /bans/unban with no filter, so it removes every ban the table
  // can list. The typed phrase is the guard; the server keeps its own permission checks.
  $("#bans-clear-all-btn").on("click", async function () {
    if (isReadOnly) return readOnlyAlert();
    if (actionLock) return;
    actionLock = true;
    const confirmed = await window.BWTypedConfirm.open({
      title: t("bans.unban_all.title", "Unban all clients"),
      message: t(
        "bans.unban_all.message",
        "This removes every ban, on every service and instance. A CrowdSec ban is unbanned from its own row.",
      ),
      phrase: t("bans.unban_all.phrase", "unban all"),
      confirmLabel: t("bans.unban_all.confirm", "Unban all"),
    });
    if (!confirmed) {
      actionLock = false;
      return;
    }
    // actionLock is released by the page navigation
    postForm("unban", { selection_mode: "filtered", source: "bans" });
  });

  // Import: one ban per line, `IP[,scope[,duration[,reason]]]`, or a JSON list of the same objects.
  // `scope` is "global" (or empty) or a service name; `duration` is `permanent`, or a number plus
  // s, m, h, d or w (default 24h). Parsed here, then posted to /bans/ban like the Add form.
  const IMPORT_MAX_BANS = 1000;
  const DURATION_UNITS = { s: 1, m: 60, h: 3600, d: 86400, w: 604800 };
  const parseDuration = (raw) => {
    const value = String(raw ?? "")
      .trim()
      .toLowerCase();
    if (!value) return 86400;
    if (value === "permanent" || value === "0") return 0;
    const match = value.match(/^(\d+)\s*([smhdw])$/);
    return match ? Number(match[1]) * DURATION_UNITS[match[2]] : null;
  };
  const toBan = (ip, scope, duration, reason) => {
    const exp = parseDuration(duration);
    const address = String(ip ?? "").trim();
    if (!address || exp === null) return null;
    const target = String(scope ?? "").trim();
    const isGlobal = !target || target.toLowerCase() === "global";
    return {
      ip: address,
      exp,
      reason: String(reason ?? "").trim() || "ui",
      ban_scope: isGlobal ? "global" : "service",
      service: isGlobal ? null : target,
    };
  };
  const parseImport = (text) => {
    const bans = [];
    let skipped = 0;
    const trimmed = text.trim();
    if (trimmed.startsWith("[") || trimmed.startsWith("{")) {
      let list;
      try {
        list = JSON.parse(trimmed);
      } catch (error) {
        return { bans, skipped: 1 };
      }
      (Array.isArray(list) ? list : [list]).forEach((item) => {
        const ban =
          typeof item === "string"
            ? toBan(item)
            : item && typeof item === "object"
              ? toBan(
                  item.ip,
                  item.service || item.scope,
                  item.duration ?? item.exp,
                  item.reason,
                )
              : null;
        if (ban) bans.push(ban);
        else skipped++;
      });
      return { bans, skipped };
    }
    text.split(/\r?\n/).forEach((line) => {
      const clean = line.trim();
      if (!clean || clean.startsWith("#")) return;
      const [ip, scope, duration, ...reason] = clean.split(",");
      const ban = toBan(ip, scope, duration, reason.join(","));
      if (ban) bans.push(ban);
      else skipped++;
    });
    return { bans, skipped };
  };

  $("#bans-import-btn").on("click", function () {
    if (isReadOnly) return readOnlyAlert();
    $("#bans-import-file").val("").trigger("click");
  });

  $("#bans-import-file").on("change", async function () {
    const file = this.files && this.files[0];
    if (!file) return;
    let text;
    try {
      text = await file.text();
    } catch (error) {
      alert(t("bans.import.read_failed", "The file could not be read."));
      return;
    }
    const { bans, skipped } = parseImport(text);
    if (!bans.length) {
      alert(
        t(
          "bans.import.empty",
          "No valid ban found in this file. Expected one ban per line, IP[,scope[,duration[,reason]]], or a JSON list.",
        ),
      );
      return;
    }
    if (bans.length > IMPORT_MAX_BANS) {
      alert(
        t(
          "bans.import.too_many",
          "This file holds more than {{max}} bans. Split it and import it in parts.",
          { max: IMPORT_MAX_BANS },
        ),
      );
      return;
    }
    const message = [
      t(
        "bans.import.confirm_message",
        "Bans found in this file: {{count}}. Import them?",
        {
          count: bans.length,
        },
      ),
      skipped
        ? t(
            "bans.import.confirm_skipped",
            "Unreadable lines ignored: {{skipped}}.",
            { skipped },
          )
        : "",
    ]
      .filter(Boolean)
      .join(" ");
    const confirmed = await window.BWConfirm.open({
      title: t("bans.import.confirm_title", "Import bans"),
      message,
      confirmLabel: t("bans.import.confirm_button", "Import"),
      destructive: false,
    });
    if (!confirmed) return;
    postForm("ban", { bans: JSON.stringify(bans) });
  });

  $.fn.dataTable.ext.buttons.unban_ips = {
    text: `<span class="tf-icons bx bxs-buoy bx-18px me-2"></span><span data-i18n="button.unban">${t(
      "button.unban",
      "Unban",
    )}</span>`,
    action: function (e, dt, node, config) {
      if (isReadOnly) {
        alert(
          t(
            "alert.readonly_mode",
            "This action is not allowed in read-only mode.",
          ),
        );
        return;
      }
      if (actionLock) return;
      actionLock = true;
      $(".dt-button-background").click();

      const bans = getSelectedBans();
      if (bans.length === 0) {
        actionLock = false;
        return;
      }
      // A CrowdSec ban also has decisions to delete: it goes through the preview, the rest through the form
      if (bans.some((ban) => ban.kind === "crowdsec_lease")) {
        startCrowdsecUnban(bans);
      } else {
        setupUnbanModal(bans);
      }
      actionLock = false;
    },
  };

  $.fn.dataTable.ext.buttons.unban_filtered_bans = {
    text: `<span class="tf-icons bx bxs-buoy bx-18px me-2" aria-hidden="true"></span><span data-i18n="button.unban_all_filtered">${t(
      "button.unban_all_filtered",
      "Unban all matching bans",
    )}</span>`,
    action: function (e, dt) {
      if (isReadOnly) {
        alert(
          t(
            "alert.readonly_mode",
            "This action is not allowed in read-only mode.",
          ),
        );
        return;
      }
      const count = dt.page.info().recordsDisplay;
      if (count === 0) return;
      $(".dt-button-background").click();
      setupUnbanModal([], { count, params: getDataTableStateParams(dt) });
    },
  };

  $.fn.dataTable.ext.buttons.update_filtered_bans = {
    text: `<span class="tf-icons bx bx-timer bx-18px me-2" aria-hidden="true"></span><span data-i18n="button.update_duration_all_filtered">${t(
      "button.update_duration_all_filtered",
      "Update duration for all matching bans",
    )}</span>`,
    action: function (e, dt) {
      if (isReadOnly) {
        alert(
          t(
            "alert.readonly_mode",
            "This action is not allowed in read-only mode.",
          ),
        );
        return;
      }
      const count = dt.page.info().recordsDisplay;
      if (count === 0) return;
      $(".dt-button-background").click();
      setupUpdateDurationModal([], {
        count,
        params: getDataTableStateParams(dt),
      });
    },
  };

  const bans_config = {
    tableSelector: "#bans",
    tableName: "bans",
    delegatedTooltips: true,
    columnVisibilityCondition: (column) => column > 2 && column < 11,
    dataTableOptions: {
      columnDefs: [
        { orderable: false, className: "dtr-control", targets: 0 },
        { orderable: false, render: DataTable.render.select(), targets: 1 },
        { orderable: false, targets: -1 },
        {
          searchPanes: {
            show: true,
            header: t("searchpane.date", "Date"),
            combiner: "or",
            orderable: false,
          },
          targets: 2,
          render: function (data, type, row) {
            if (type === "display" || type === "filter") {
              const date = new Date(data);
              if (!isNaN(date.getTime())) {
                return date.toLocaleString();
              }
            }
            return data;
          },
        },
        {
          type: "ip-address",
          targets: 3,
          render: (data, type) =>
            type === "display" && data
              ? `<span class="cell-ip">${esc(data)}</span>`
              : data,
        },
        {
          searchPanes: {
            show: true,
            combiner: "or",
            header: t("searchpane.country", "Country"),
          },
          targets: 4,
          // This cell is rendered client-side by DataTables via the shared
          // window.BWCountryFlag helper (static/js/components/country-flag.js). Its
          // markup keeps data-country so BWCountryFlag.updateTooltips() can retranslate
          // it after each redraw.
          render: function (data) {
            return window.BWCountryFlag.html(data, { flagBase: baseFlagsUrl });
          },
        },
        {
          searchPanes: {
            show: true,
            header: t("searchpane.scope", "Scope"),
            combiner: "or",
            orderable: false,
          },
          targets: 6,
          render: function (data, type, row) {
            if (data === "service") {
              return `<span class="badge bg-info">
                <i class="bx bx-server me-1"></i>
                <span data-i18n="scope.service_specific">${t(
                  "scope.service_specific",
                  "Service",
                )}</span>
              </span>`;
            } else {
              return `<span class="badge bg-primary">
                <i class="bx bx-globe me-1"></i>
                <span data-i18n="scope.global">${t(
                  "scope.global",
                  "Global",
                )}</span>
              </span>`;
            }
          },
        },
        {
          searchPanes: {
            show: true,
            header: t("searchpane.service", "Service"),
          },
          targets: 7,
          render: function (data, type, row) {
            const scope = row["scope"];
            const service = data;
            if (scope === "service") {
              const serviceLabel =
                service === "_" || !service
                  ? t("status.default_server", "default server")
                  : service;
              return `<span class="svc-code">${esc(serviceLabel)}</span>`;
            } else {
              return `<span class="svc-scope">${t("scope.global", "Global")}</span>`;
            }
          },
        },
        {
          searchPanes: {
            show: true,
            header: t("searchpane.end_date", "End Date"),
            combiner: "or",
            orderable: false,
          },
          targets: 8,
          render: function (data, type, row) {
            if (data === "permanent" || row["permanent"] === true) {
              return `<span class="badge bg-danger">
                <i class="bx bx-time-five me-1"></i>
                <span data-i18n="scope.permanent">${t(
                  "scope.permanent",
                  "Permanent",
                )}</span>
              </span>`;
            }
            const date = new Date(data);
            if (!isNaN(date.getTime())) {
              return date.toLocaleString();
            }
            return data;
          },
        },
        {
          targets: 9,
          render: function (data, type, row) {
            if (data === "permanent" || row["permanent"] === true) {
              return `<span class="badge bg-danger">
              <i class="bx bx-infinite me-1"></i>
              <span data-i18n="scope.permanent">${t(
                "scope.permanent",
                "Permanent",
              )}</span>
              </span>`;
            }
            const date = new Date(data);
            if (!isNaN(date.getTime())) {
              return date.toLocaleString();
            }
            // The remaining time, worded in the page's language (the server text is English)
            return window.BWBansTimeLeft.text(row);
          },
        },
        {
          targets: 10, // Actions column
          render: function (data, type, row) {
            if (type === "display") {
              const readOnlyClass = isReadOnly ? " disabled" : "";
              const unbanTooltip = isReadOnly
                ? t(
                    "tooltip.readonly_mode",
                    "This action is not allowed in read-only mode.",
                  )
                : t("tooltip.button.unban_ip", "Unban {{ip}}", {
                    ip: row.ip,
                  });
              const editTooltip = isReadOnly
                ? t(
                    "tooltip.readonly_mode",
                    "This action is not allowed in read-only mode.",
                  )
                : t("tooltip.button.edit_ban", "Edit reason or expiration");
              // A CrowdSec lease is renewed from its decision: editing it would turn it into a manual ban
              const editButton =
                row.kind === "crowdsec_lease"
                  ? ""
                  : `<button type="button"
                          class="icon-btn edit-ban-single${readOnlyClass}"
                          data-ip="${row.ip}"
                          data-scope="${row.scope}"
                          data-service="${row.service}"
                          data-permanent="${row.permanent}"
                          data-time-left="${window.BWBansTimeLeft.text(row)}"
                          data-reason="${row.reason}"
                          aria-label="${esc(editTooltip)}"
                          aria-haspopup="dialog"
                          data-bs-toggle="tooltip"
                          data-bs-placement="bottom"
                          data-bs-original-title="${esc(editTooltip)}">
                    <i class="bx bx-edit-alt" aria-hidden="true"></i>
                  </button>`;
              const investigateUrl = `${crowdsecUrl}?ip=${encodeURIComponent(
                String(row.ip || ""),
              )}`;

              // Only a CrowdSec ban has CrowdSec evidence to investigate
              const isCrowdsecBan =
                String(row.reason || "")
                  .trim()
                  .toLowerCase() === "crowdsec";
              const investigateLink = isCrowdsecBan
                ? `<a class="icon-btn info"
                     href="${investigateUrl}"
                     aria-label="${esc(t("crowdsec.investigation.submit", "Investigate"))}"
                     data-bs-toggle="tooltip"
                     data-bs-placement="bottom"
                     data-bs-original-title="${esc(t("crowdsec.investigation.submit", "Investigate"))}">
                    <i class="bx bx-search-alt" aria-hidden="true"></i>
                  </a>`
                : "";

              return `
                <div class="row-actions">
                  ${investigateLink}
                  ${editButton}
                  <button type="button"
                          class="icon-btn danger unban-single${readOnlyClass}"
                          data-ip="${row.ip}"
                          data-scope="${row.scope}"
                          data-service="${row.service}"
                          data-permanent="${row.permanent}"
                          data-time-left="${window.BWBansTimeLeft.text(row)}"
                          data-kind="${row.kind}"
                          aria-label="${esc(unbanTooltip)}"
                          data-bs-toggle="tooltip"
                          data-bs-placement="bottom"
                          data-bs-original-title="${esc(unbanTooltip)}">
                    <i class="bx bx-trash" aria-hidden="true"></i>
                  </button>
                </div>
              `;
            }
            return "";
          },
        },
      ],
      order: [[2, "desc"]],
      autoFill: false,
      responsive: true,
      select: {
        style: "multi+shift",
        selector: "td:nth-child(2)",
        headerCheckbox: "select-page",
      },
      layout: layout,
      processing: true,
      serverSide: true,
      ajax: {
        url: `${window.location.pathname}/fetch`,
        type: "POST",
        data: function (d) {
          d.csrf_token = $("#csrf_token").val(); // Add CSRF token if needed
          if (runtimeLeases) d.runtime_leases = "1";
          return d;
        },
        // Add error handling for ajax requests
        error: function (jqXHR, textStatus, errorThrown) {
          console.error("DataTables AJAX error:", textStatus, errorThrown);
          $("#bans").addClass("d-none");
          $("#bans-waiting")
            .removeClass("visually-hidden")
            .addClass("text-danger")
            .text(
              t(
                "status.error_loading_bans",
                "Error loading bans. Please try refreshing the page.",
              ),
            );
          // Remove any loading indicators
          $(".dataTables_processing").hide();
        },
      },
      // responsivePriority: when the row is too wide, the end date and the scope (the Service
      // column already says "Global") fold into the child row first; the IP, its time left and
      // the row actions stay visible at laptop width.
      columns: [
        {
          data: null,
          defaultContent: "",
          orderable: false,
          className: "dtr-control",
          responsivePriority: 1,
        },
        {
          data: null,
          defaultContent: "",
          orderable: false,
          responsivePriority: 1,
        },
        {
          data: "date",
          title: "<span data-i18n='table.header.date'>Date</span>",
          responsivePriority: 7,
        },
        {
          data: "ip",
          title: "<span data-i18n='table.header.ip_address'>IP Address</span>",
          responsivePriority: 1,
        },
        {
          data: "country",
          title: "<span data-i18n='table.header.country'>Country</span>",
          responsivePriority: 6,
        },
        {
          data: "reason",
          responsivePriority: 4,
          title: "<span data-i18n='table.header.reason'>Reason</span>",
          // Same sentence as the Reports table when the ban carries a security verdict in
          // `reason_data`; the plain reason token otherwise. Only `display` is replaced, so
          // sorting and the search pane keep working on the token.
          render: function (data, type, row) {
            if (type !== "display") return data;
            const sentence =
              typeof window.formatSecurityReason === "function"
                ? window.formatSecurityReason(data, row && row.reason_data)
                : null;
            // A lease is a short ban renewed from a CrowdSec decision; unbanning it works differently
            const chip = `<span class="tag-chip plugin-chip"><i class="bx bx-shield-quarter" aria-hidden="true"></i>${sentence || esc(data)}</span>`;
            if (row && row.kind === "crowdsec_lease") {
              return `${chip} <span class="badge bg-warning text-dark ms-1">${t(
                "bans.kind.crowdsec_lease",
                "CrowdSec lease",
              )}</span>`;
            }
            return chip;
          },
        },
        {
          data: "scope",
          title: "<span data-i18n='table.header.scope'>Scope</span>",
          responsivePriority: 9,
        },
        {
          data: "service",
          title: "<span data-i18n='table.header.service'>Service</span>",
          responsivePriority: 3,
        },
        {
          data: "end_date",
          title: "<span data-i18n='table.header.end_date'>End Date</span>",
          responsivePriority: 8,
        },
        {
          data: "time_left",
          title: "<span data-i18n='table.header.time_left'>Time Left</span>",
          responsivePriority: 2,
        },
        {
          data: "actions",
          title: "<span data-i18n='table.header.actions'>Actions</span>",
          orderable: false,
          responsivePriority: 1,
        },
      ],
      initComplete: function (settings, json) {
        $("#bans_wrapper .btn-secondary").removeClass("btn-secondary");
        if (isReadOnly) {
          const titleKey = userReadOnly
            ? "tooltip.readonly_user_action_disabled"
            : "tooltip.readonly_db_action_disabled";
          const defaultTitle = userReadOnly
            ? "Your account is readonly, action disabled."
            : "The database is in readonly, action disabled.";
          $("#bans_wrapper .dt-buttons")
            .attr(
              "data-bs-original-title",
              t(titleKey, defaultTitle, {
                action: t("button.add_ban_plural"),
              }),
            )
            .attr("data-bs-placement", "right")
            .tooltip();
        }
      },
      headerCallback: function (thead) {
        updateHeaderTooltips(thead, headers);
      },
    },
  };

  // Add a fallback timeout to prevent infinite loading
  setTimeout(function () {
    if ($("#bans").hasClass("d-none")) {
      $("#bans-waiting")
        .removeClass("visually-hidden")
        .addClass("text-danger")
        .text(
          t(
            "status.error_loading_bans",
            "Error loading bans. Please try refreshing the page.",
          ),
        );
      $("#bans").addClass("d-none");
    }
  }, 5000); // 5 seconds fallback

  const dt = initializeDataTable(bans_config);
  dt.on("preXhr.dt", (e, settings, data) => banScopeRequest(data));
  live = window.BWTableLive.attach(dt, {
    rowKey: (row) => `${row.ip}|${row.scope}|${row.service}`,
    liveRegion,
    message: (added, removed) =>
      t(
        "bans.live.updated",
        "Bans updated: {{added}} new, {{removed}} expired.",
        {
          added,
          removed,
        },
      ),
  });
  syncAutoRefreshButton();
  dt.on("draw.dt", function () {
    syncAutoRefreshButton();
    syncBanScopeButton();
    // The rows are new: translate their [data-i18n] (country names)
    applyTranslations();
    updateCountryTitles();
    updateHeaderTooltips(dt.table().header(), headers);
    // Hide waiting message and show table
    $("#bans-waiting").addClass("visually-hidden");
    $("#bans").removeClass("d-none");
  });
  // Once the table is up, ask whether the instances hold CrowdSec leases the database has not learned yet
  // (sync-bans runs once a minute, a lease lives 30 seconds). A separate request: the page never waits for it.
  dt.one("draw.dt", function () {
    $.ajax({
      url: `${window.location.pathname}/runtime_leases`,
      type: "POST",
      data: { csrf_token: $("#csrf_token").val() },
    }).done((answer) => {
      if (!answer || !answer.enabled) return;
      runtimeLeases = true;
      if (window.BWBansStats) window.BWBansStats.runtimeLeases = true;
      if (answer.count > 0) {
        dt.ajax.reload(null, false);
        if (window.BWBansStats) window.BWBansStats.refresh();
      }
    });
  });
  dt.on("column-visibility.dt", function (e, settings, column, state) {
    updateHeaderTooltips(dt.table().header(), headers);
  });
  // Ensure tooltips are set after initialization
  updateHeaderTooltips(dt.table().header(), headers);
  // Hide waiting message and show table
  $("#bans-waiting").addClass("visually-hidden");
  $("#bans").removeClass("d-none");
  // Utility function to manage header tooltips
  function updateHeaderTooltips(selector, headers) {
    let changed = false;
    $(selector)
      .find("th")
      .each((index, element) => {
        const $th = $(element);
        if ($th.attr("data-bs-toggle") === "tooltip") return;
        // Try to get the data-i18n attribute from the header's span
        const i18nKey =
          $th.find("[data-i18n]").data("i18n") || $th.data("i18n");
        if (i18nKey) {
          const header = headers.find(
            (h) =>
              h.i18n ===
              i18nKey.replace("table.header.", "tooltip.table.bans."),
          );
          if (header) {
            $th.attr({
              "data-bs-toggle": "tooltip",
              "data-bs-placement": "bottom",
              "data-i18n": header.i18n,
              "data-bs-original-title": header.tooltip,
            });
            changed = true;
          }
        }
      });
    if (changed) applyTranslations();
  }

  $("#add-ban").on("click", function () {
    const originalBan = $("#ban-1");
    const lastBan = $("#bans-container").find("li.ban-item:last");
    const banClone = originalBan.clone();
    banClone.attr("id", `ban-${++addBanNumber}`);

    banClone
      .find("input[name='ip']")
      .removeClass("is-valid is-invalid")
      .val("");

    banClone.find("[readonly='readonly']").remove();

    const lastReason = lastBan.find("input[name='reason']").val();
    banClone.find("input[name='reason']").val(lastReason || "ui");

    const lastScope = lastBan.find("select[name='ban_scope']").val();
    banClone.find("select[name='ban_scope']").val(lastScope || "global");

    if (lastScope === "service") {
      const lastService = lastBan.find("select[name='service']").val();
      banClone.find("select[name='service']").val(lastService || "");
      banClone.find(".service-field").addClass("show");
    } else {
      banClone.find(".service-field").removeClass("show");
    }

    const isPermanent = lastBan.find(".permanent-ban-checkbox").is(":checked");
    banClone.find(".permanent-ban-checkbox").prop("checked", isPermanent);
    banClone.find(".permanent-ban-warning").toggleClass("d-none", !isPermanent);

    let defaultDate;
    if (!isPermanent) {
      const lastBanFlatpickr = lastBan.find(".flatpickr-input")[0]._flatpickr;
      defaultDate = lastBanFlatpickr
        ? lastBanFlatpickr.selectedDates[0]
        : defaultDatetime;
    } else {
      defaultDate = defaultDatetime;
    }

    banClone.find(".flatpickr-input").flatpickr({
      ...window.bwFlatpickr.options(),
      enableTime: true,
      dateFormat: "Y-m-d\\TH:i:S", // ISO format
      altInput: true,
      altFormat: "F j, Y h:i K",
      time_24hr: true,
      defaultDate: defaultDate,
      minDate: minDatetime,
      plugins: [new minMaxTimePlugin({ table: minMaxTable })],
    });

    banClone.find("[type='flatpickr-datetime']").prop("disabled", isPermanent);
    if (isPermanent) {
      banClone.find(".input-group").addClass("opacity-50");
    }

    const deleteButtonContainer = banClone.find(".col-12.col-md-1");
    deleteButtonContainer.html(`
      <button type="button"
              class="btn btn-outline-danger btn-sm delete-ban"
              data-bs-toggle="tooltip"
              data-bs-placement="right"
              data-i18n="tooltip.remove_ban_entry"
              title="${t("tooltip.remove_ban_entry", "Remove this ban entry")}">
        <i class="bx bx-trash bx-xs"></i>
      </button>
    `);

    // Initialize ban scope handlers for the cloned item
    initializeBanScopeHandlers(banClone);

    $("#bans-container").append(banClone);

    // Initialize tooltip for the new delete button
    banClone.find('[data-bs-toggle="tooltip"]').tooltip();
  });

  $("#clear-bans").on("click", function () {
    $("#bans-container")
      .find("li.ban-item")
      .each(function () {
        if ($(this).attr("id") !== "ban-1") {
          destroyBanFlatpickr($(this));
          $(this).remove();
        }
      });
  });

  $(document).on("click", ".delete-ban", function () {
    if (isReadOnly) {
      alert(
        t(
          "alert.readonly_mode",
          "This action is not allowed in read-only mode.",
        ),
      );
      return;
    }
    const banContainer = $(this).closest("li.ban-item");
    if (banContainer.attr("id") === "ban-1") return;
    banContainer.fadeOut(300, function () {
      destroyBanFlatpickr($(this));
      $(this).remove();
    });
  });

  $("#modal-ban-ips").on("hidden.bs.modal", function () {
    $("#clear-bans").trigger("click");
    const firstBan = $("#ban-1");
    firstBan
      .find("input[name='ip']")
      .val("")
      .removeClass("is-invalid is-valid");
    firstBan.find("input[name='reason']").val("ui");
    firstBan.find(".invalid-feedback").remove();
    originalFlatpickr.setDate(defaultDatetime);
    firstBan.find(".ban-scope-select").val("global").trigger("change");
    // Reset permanent checkbox
    firstBan.find(".permanent-ban-checkbox").prop("checked", false);
    firstBan.find(".permanent-ban-warning").addClass("d-none");
    // Re-enable datetime field
    firstBan.find("[type='flatpickr-datetime']").prop("disabled", false);
  });

  // Use ipaddr.js for robust IP validation
  // Use ipaddr.js if available, fallback to a basic check
  const isIp = (v) => {
    if (
      typeof window !== "undefined" &&
      window.ipaddr &&
      window.ipaddr.isValid
    ) {
      try {
        return window.ipaddr.isValid(v);
      } catch (_) {
        return false;
      }
    }
    // Fallback (very permissive minimal check): contains ':' for v6 or 3 dots for v4
    return /:/.test(v) || (v.match(/\./g) || []).length === 3;
  };

  const validateBan = (banIpInput, ipServiceMap) => {
    const value = banIpInput.val().trim();
    let errorMessageKey = "";
    let isValid = true;
    const banContainer = banIpInput.closest("li.ban-item");

    if (value === "") {
      errorMessageKey = "validation.ip_required";
      isValid = false;
    } else if (!isIp(value)) {
      errorMessageKey = "validation.ip_invalid";
      isValid = false;
    } else {
      const banScope = banContainer.find('select[name="ban_scope"]').val();

      if (banScope === "global") {
        if (ipServiceMap.has(`${value}:global`)) {
          errorMessageKey = "validation.ip_global_duplicate";
          isValid = false;
        }
      } else if (banScope === "service") {
        const service = banContainer.find('select[name="service"]').val();
        if (!service) {
          errorMessageKey = "validation.service_required_for_ban";
          isValid = false;
        } else if (ipServiceMap.has(`${value}:service:${service}`)) {
          errorMessageKey = "validation.ip_service_duplicate";
          isValid = false;
        }
      }
    }

    banIpInput
      .toggleClass("is-valid", isValid)
      .toggleClass("is-invalid", !isValid);

    let $feedback = banIpInput.next(".invalid-feedback");
    if (!$feedback.length && !isValid) {
      $feedback = $('<div class="invalid-feedback"></div>').insertAfter(
        banIpInput,
      );
    }

    if (!isValid) {
      const service = banContainer.find('select[name="service"]').val();
      $feedback.text(t(errorMessageKey, { service: service }));
    } else if ($feedback.length) {
      $feedback.text("");
    }

    return isValid;
  };

  $("#bans-container").on("input", "input[name='ip']", function () {
    debounce(() => {
      const $input = $(this);
      const ipServiceMap = new Map();

      $("#bans-container")
        .find("li.ban-item")
        .not($input.closest("li.ban-item"))
        .each(function () {
          const $li = $(this);
          const ip = $li.find("input[name='ip']").val().trim();
          if (!ip) return;

          const banScope = $li.find("select[name='ban_scope']").val();
          if (banScope === "global") {
            ipServiceMap.set(`${ip}:global`, true);
          } else if (banScope === "service") {
            const service = $li.find("select[name='service']").val();
            if (service) ipServiceMap.set(`${ip}:service:${service}`, true);
          }
        });
      validateBan($input, ipServiceMap);
    }, 200)();
  });

  // Handle the permanent ban checkbox change
  $(document).on("change", ".permanent-ban-checkbox", function () {
    const $checkbox = $(this);
    const $banItem = $checkbox.closest("li.ban-item");
    const $datetimeInput = $banItem.find(".flatpickr-input");
    const flatpickrInstance = $datetimeInput[0]._flatpickr;

    if ($checkbox.is(":checked")) {
      // If checked, disable the date/time picker
      if (flatpickrInstance) {
        flatpickrInstance.set("clickOpens", false);
        flatpickrInstance.altInput.disabled = true;
        flatpickrInstance.input.disabled = true;
      }
      $datetimeInput.prop("disabled", true);
      $datetimeInput.parent().addClass("opacity-50");
    } else {
      // If unchecked, enable the date/time picker
      if (flatpickrInstance) {
        flatpickrInstance.set("clickOpens", true);
        flatpickrInstance.altInput.disabled = false;
        flatpickrInstance.input.disabled = false;
      }
      $datetimeInput.prop("disabled", false);
      $datetimeInput.parent().removeClass("opacity-50");
    }
  });

  $("#bans-form").on("submit", function (e) {
    e.preventDefault();
    let allValid = true;
    const ipServiceMap = new Map();

    $("#bans-container")
      .find("li.ban-item")
      .each(function () {
        const $li = $(this);
        const $input = $li.find("input[name='ip']");
        if (!validateBan($input, ipServiceMap)) {
          allValid = false;
        } else {
          const ip = $input.val().trim();
          const banScope = $li.find("select[name='ban_scope']").val();
          if (banScope === "global") {
            ipServiceMap.set(`${ip}:global`, true);
          } else if (banScope === "service") {
            const service = $li.find("select[name='service']").val();
            if (service) ipServiceMap.set(`${ip}:service:${service}`, true);
          }
        }
      });

    if (!allValid) return;

    // Collect valid ban data
    const bans = [];
    $("#bans-container")
      .find("li.ban-item")
      .each(function () {
        const $this = $(this);
        const ip = $this.find("input[name='ip']").val().trim();
        const isPermanent = $this
          .find(".permanent-ban-checkbox")
          .is(":checked");
        const end_date = $this.find(".flatpickr-input").val();
        const reason = $this.find("input[name='reason']").val().trim();
        const ban_scope = $this.find("select[name='ban_scope']").val();
        const service =
          ban_scope === "service"
            ? $this.find("select[name='service']").val()
            : null;

        // Convert end_date to duration in seconds (exp)
        let exp = 0;
        if (!isPermanent && end_date) {
          exp = Math.max(
            0,
            Math.floor(new Date(end_date).getTime() / 1000 - Date.now() / 1000),
          );
        }
        if (isPermanent) {
          exp = 0;
        }

        bans.push({
          ip: ip,
          end_date: isPermanent ? "0" : `${end_date}${getTimeZoneOffset()}`,
          exp: exp,
          reason: reason,
          ban_scope: ban_scope,
          service: service,
        });
      });

    // Create and submit the form
    const form = $("<form>", {
      method: "POST",
      action: `${window.location.pathname}/ban`,
      class: "visually-hidden",
    });
    form.append(
      $("<input>", {
        type: "hidden",
        name: "csrf_token",
        value: $("#csrf_token").val(),
      }),
    );
    form.append(
      $("<input>", {
        type: "hidden",
        name: "bans",
        value: JSON.stringify(bans),
      }),
    );
    form.appendTo("body").submit();
  });

  // Re-validate IP when service selection changes
  $("#bans-container").on("change", "select[name='service']", function () {
    const $ipInput = $(this).closest("li.ban-item").find("input[name='ip']");
    if ($ipInput.val().trim()) $ipInput.trigger("input");
  });

  // Initialize handlers for the initial ban item
  initializeBanScopeHandlers($("#ban-1"));

  // Function to show/hide service selection based on scope
  function initializeBanScopeHandlers($banItem) {
    const $banScopeSelect = $banItem.find(".ban-scope-select");
    const $serviceField = $banItem.find(".service-field");
    const $serviceSelect = $serviceField.find('select[name="service"]');

    toggleServiceField($banScopeSelect.val(), $serviceField, $serviceSelect); // Initial state

    $banScopeSelect.on("change", function () {
      const newScope = $(this).val();
      toggleServiceField(newScope, $serviceField, $serviceSelect);
      // Re-validate IP on scope change
      const $ipInput = $banItem.find("input[name='ip']");
      if ($ipInput.val().trim())
        setTimeout(() => $ipInput.trigger("input"), 50);
    });
  }

  // Helper to toggle service field visibility and requirement
  function toggleServiceField(scopeValue, $serviceField, $serviceSelect) {
    const showService = scopeValue === "service";
    $serviceField.toggleClass("show", showService); // Use 'show' class for visibility
    if (showService) {
      $serviceSelect.attr("required", true);
    } else {
      $serviceSelect.removeAttr("required");
      $serviceSelect.val(""); // Clear selection when hiding
      // Clear potential validation errors on the service select itself
      $serviceSelect.removeClass("is-invalid");
      const $serviceFeedback = $serviceSelect.next(".invalid-feedback");
      if ($serviceFeedback.length) $serviceFeedback.remove();
    }
  }

  // Event handlers for individual row actions
  // The Time Left the row shows, read off the action button -- the confirm modals used to print a
  // hard-coded "N/A" for every live ban. `time_left` arrives HTML-escaped from /bans/fetch.
  const rowTimeLeft = ($button) => {
    if ($button.data("permanent") === true)
      return t("scope.permanent", "Permanent");
    const timeLeft = String($button.attr("data-time-left") || "").trim();
    return timeLeft || t("status.not_applicable", "N/A");
  };

  // ── Unban of a CrowdSec ban ───────────────────────────────────────────
  // The API answers the first request with 409 and the decisions it is about to delete. The operator
  // reviews them here, then the same request goes again with the three flags. 403, 502 and "changed"
  // are reported per IP; nothing is assumed done until the API said so.
  let crowdsecItems = [];
  let crowdsecPreviews = [];
  let crowdsecChanged = false;

  const postCrowdsecUnban = (unbans) =>
    $.ajax({
      url: `${window.location.pathname}/crowdsec_unban`,
      type: "POST",
      contentType: "application/json",
      dataType: "json",
      headers: { "X-CSRFToken": $("#csrf_token").val() },
      data: JSON.stringify({ unbans: unbans }),
    });

  const sameIdentity = (a, b) =>
    a.ip === b.ip &&
    a.ban_scope === b.ban_scope &&
    (a.service || null) === (b.service || null);

  const crowdsecError = (message) =>
    $("#crowdsec-unban-error").removeClass("d-none").text(message);

  const crowdsecTable = (decisions) => {
    const $table = $(
      '<table class="table table-sm table-bordered mb-2"><thead><tr></tr></thead><tbody></tbody></table>',
    );
    [
      t("crowdsec.decision.target", "Target"),
      t("crowdsec.decision.type", "Type"),
      t("crowdsec.decision.origin", "Origin"),
      t("crowdsec.decision.scenario", "Scenario"),
    ].forEach((title) => $table.find("tr").append($("<th>").text(title)));
    decisions.forEach((decision) => {
      $("<tr>")
        .append(
          $("<td>").text(`${decision.scope || ""} ${decision.value || ""}`),
          $("<td>").text(decision.type || ""),
          $("<td>").text(decision.origin || ""),
          $("<td>").text(decision.scenario || ""),
        )
        .appendTo($table.find("tbody"));
    });
    return $table;
  };

  const renderCrowdsecPreviews = (previews) => {
    const $items = $("#crowdsec-unban-items").empty();
    previews.forEach((entry) => {
      const preview = entry.preview || {};
      const where =
        entry.ban_scope === "service"
          ? `${t("scope.service_specific", "Service")}: ${entry.service}`
          : t("scope.global", "Global");
      const $card = $('<div class="border rounded p-3 mb-3"></div>');
      $card.append(
        $('<div class="fw-bold mb-2"></div>').text(`${entry.ip} (${where})`),
      );
      if ((preview.decisions || []).length) {
        $card.append(crowdsecTable(preview.decisions));
      } else {
        $card.append(
          $('<p class="text-muted mb-2"></p>').text(
            t(
              "bans.crowdsec.no_decisions",
              "No active CrowdSec ban decision: only the BunkerWeb ban is removed.",
            ),
          ),
        );
      }
      const warnings = preview.warnings || {};
      if (warnings.list_origin) {
        $card.append(
          $(
            '<div class="alert alert-warning py-2 mb-2" role="alert"></div>',
          ).text(
            t(
              "bans.crowdsec.warning.list_origin",
              "Some decisions come from a CrowdSec list or the community blocklist and may come back when the list refreshes. Add the IP to a CrowdSec allowlist to keep it unblocked.",
            ),
          ),
        );
      }
      if (warnings.range) {
        $card.append(
          $(
            '<div class="alert alert-warning py-2 mb-2" role="alert"></div>',
          ).text(
            t(
              "bans.crowdsec.warning.range",
              "A decision covers a whole range: deleting it unblocks every IP of that range.",
            ),
          ),
        );
      }
      if ((preview.unavailable || []).length) {
        $card.append(
          $(
            '<div class="alert alert-warning py-2 mb-0" role="alert"></div>',
          ).text(
            t(
              "bans.crowdsec.warning.unavailable",
              "Unavailable, the result will be partial: {{list}}",
              { list: preview.unavailable.join(", ") },
            ),
          ),
        );
      }
      $items.append($card);
    });
  };

  const crowdsecResultText = (result) => {
    if (result.status === "success") {
      return t(
        "bans.crowdsec.result.success",
        "{{ip}}: unbanned, CrowdSec decisions deleted: {{count}}.",
        {
          ip: result.ip,
          count:
            (result.deleted || []).length +
            (result.already_absent || []).length,
        },
      );
    }
    if (result.status === "changed") {
      return t(
        "bans.crowdsec.result.changed",
        "{{ip}}: the ban was renewed or replaced while the request ran, nothing was removed. Unban it again.",
        { ip: result.ip },
      );
    }
    const details = [
      ...(result.failed || []).map((f) => f.error),
      ...(result.lease_failed || []).map((f) => `${f.instance}: ${f.error}`),
      ...(result.db_failed || []).map((f) => f.error),
      ...(result.down || []),
      ...(result.unavailable || []),
    ];
    return t(
      "bans.crowdsec.result.partial",
      "{{ip}}: partly done. Run the unban again to finish: {{details}}",
      { ip: result.ip, details: details.join("; ") || result.status },
    );
  };

  const showCrowdsecResults = (results) => {
    crowdsecChanged = true;
    if (!results.length) {
      // Nothing was left to report (the lease expired meanwhile): close, the table reloads on hide
      bootstrap.Modal.getOrCreateInstance($("#modal-crowdsec-unban")[0]).hide();
      return;
    }
    const $items = $("#crowdsec-unban-items").empty();
    results.forEach((result) => {
      $items.append(
        $(
          `<div class="alert ${
            result.status === "success" ? "alert-success" : "alert-danger"
          } py-2 mb-2" role="alert"></div>`,
        ).text(crowdsecResultText(result)),
      );
    });
    $("#crowdsec-unban-confirm").addClass("d-none");
    $('#modal-crowdsec-unban .modal-footer [data-bs-dismiss="modal"]').text(
      t("button.close", "Close"),
    );
  };

  const handleCrowdsecFailure = (xhr) => {
    const body = xhr.responseJSON || {};
    $("#crowdsec-unban-confirm").addClass("d-none");
    if (xhr.status === 409 && (body.previews || body.preview)) {
      $("#crowdsec-unban-confirm")
        .removeClass("d-none")
        .prop("disabled", false);
      // The decisions changed since the preview, or this is the first answer: show what is current
      crowdsecPreviews =
        body.previews ||
        crowdsecItems.map((item) => ({ ...item, preview: body.preview }));
      renderCrowdsecPreviews(crowdsecPreviews);
      return;
    }
    if (
      xhr.status === 502 &&
      Array.isArray(body.results) &&
      body.results.length
    ) {
      showCrowdsecResults(body.results);
      return;
    }
    crowdsecError(
      body.message ||
        t("bans.crowdsec.error", "The unban failed: {{error}}", {
          error: xhr.statusText || xhr.status,
        }),
    );
  };

  function startCrowdsecUnban(bans) {
    crowdsecItems = bans.map((ban) => ({
      ip: ban.ip,
      ban_scope: ban.ban_scope,
      service: ban.service,
    }));
    crowdsecPreviews = [];
    crowdsecChanged = false;
    $("#crowdsec-unban-items").empty();
    $("#crowdsec-unban-error").addClass("d-none").text("");
    $("#crowdsec-unban-confirm").addClass("d-none").prop("disabled", true);
    $('#modal-crowdsec-unban .modal-footer [data-bs-dismiss="modal"]').text(
      t("button.cancel", "Cancel"),
    );
    postCrowdsecUnban(crowdsecItems)
      .done((body) => {
        // No lease was left to preview (it expired meanwhile): the API unbanned everything
        bootstrap.Modal.getOrCreateInstance(
          $("#modal-crowdsec-unban")[0],
        ).show();
        showCrowdsecResults(body.results || []);
      })
      .fail((xhr) => {
        bootstrap.Modal.getOrCreateInstance(
          $("#modal-crowdsec-unban")[0],
        ).show();
        handleCrowdsecFailure(xhr);
      });
  }

  $("#crowdsec-unban-confirm").on("click", function () {
    $("#crowdsec-unban-error").addClass("d-none").text("");
    const unbans = crowdsecItems.map((item) => {
      const entry = crowdsecPreviews.find((p) => sameIdentity(p, item));
      if (!entry) return item;
      return {
        ...item,
        remove_crowdsec_decisions: true,
        confirmed: true,
        decision_keys: ((entry.preview || {}).decisions || []).map(
          (d) => d.key,
        ),
      };
    });
    $(this).prop("disabled", true);
    postCrowdsecUnban(unbans)
      .done((body) => showCrowdsecResults(body.results || []))
      .fail(handleCrowdsecFailure);
  });

  $("#modal-crowdsec-unban").on("hidden.bs.modal", function () {
    if (crowdsecChanged) {
      crowdsecChanged = false;
      $("#bans").DataTable().ajax.reload(null, false);
      if (window.BWBansStats) window.BWBansStats.refresh();
    }
  });

  $(document).on("click", ".unban-single", function () {
    if (isReadOnly) {
      alert(
        t(
          "alert.readonly_mode",
          "This action is not allowed in read-only mode.",
        ),
      );
      return;
    }
    if (actionLock) return;
    actionLock = true;

    const ip = $(this).attr("data-ip");
    const scope = $(this).data("scope");
    const service = $(this).attr("data-service");

    const ban = {
      ip: ip,
      ban_scope: scope,
      service: service === "_" ? null : service,
      time_remaining: rowTimeLeft($(this)),
      kind: $(this).attr("data-kind"),
    };

    if (ban.kind === "crowdsec_lease") {
      startCrowdsecUnban([ban]);
    } else {
      setupUnbanModal([ban]);
    }
    actionLock = false;
  });

  // ── Edit one ban: reason and expiration ──────────────────────────────
  // There is no PATCH: /bans/update_duration re-bans the same identity with the new reason and
  // expiry ("keep" reuses the time the ban has left).
  const $editModal = $("#modal-edit-ban");
  const editState = { reason: "" };

  const syncEditModal = () => {
    const duration = $("#edit-ban-duration").val();
    const reason = String($("#edit-ban-reason").val() || "").trim();
    $("#edit-ban-custom").toggleClass("d-none", duration !== "custom");
    $("#edit-ban-permanent-warning").toggleClass(
      "d-none",
      duration !== "permanent",
    );
    $("#edit-ban-submit").prop(
      "disabled",
      !reason || (reason === editState.reason && duration === "keep"),
    );
  };

  $(document).on("click", ".edit-ban-single", function () {
    if (isReadOnly || !$editModal.length) return;
    const $btn = $(this);
    const service = $btn.attr("data-service");
    const scope = $btn.data("scope");
    editState.ban = {
      ip: $btn.attr("data-ip"),
      ban_scope: scope,
      service: service === "_" ? null : service,
    };
    editState.reason = String($btn.attr("data-reason") || "").trim();
    $("#edit-ban-ip").text(editState.ban.ip);
    $("#edit-ban-where").text(
      scope === "service" && editState.ban.service
        ? editState.ban.service
        : t("scope.global", "Global"),
    );
    $("#edit-ban-current").text(rowTimeLeft($btn));
    $("#edit-ban-reason").val(editState.reason);
    $("#edit-ban-duration").val("keep");
    const $custom = $("#edit-ban-custom-date");
    if (!$custom[0]._flatpickr) {
      $custom.flatpickr({
        ...window.bwFlatpickr.options(),
        enableTime: true,
        dateFormat: "Y-m-d\\TH:i:S",
        altInput: true,
        altFormat: "F j, Y h:i K",
        time_24hr: true,
        defaultDate: defaultDatetime,
        minDate: minDatetime,
        plugins: [new minMaxTimePlugin({ table: minMaxTable })],
      });
    }
    syncEditModal();
    bootstrap.Modal.getOrCreateInstance($editModal[0]).show();
  });

  $editModal.on("input change", "input, select", syncEditModal);
  $editModal.on("shown.bs.modal", () => $("#edit-ban-reason").trigger("focus"));

  $(document).on("submit", "#modal-edit-ban form", function (e) {
    const duration = $("#edit-ban-duration").val();
    const reason = String($("#edit-ban-reason").val() || "").trim();
    if (!editState.ban || !reason) {
      e.preventDefault();
      return;
    }
    const update = { ...editState.ban, duration, reason };
    if (duration === "custom") {
      const picked = $("#edit-ban-custom-date").val();
      const endDate = picked ? `${picked}${getTimeZoneOffset()}` : "";
      const customExp = endDate
        ? Math.floor(new Date(endDate).getTime() / 1000 - Date.now() / 1000)
        : 0;
      if (customExp <= 0) {
        e.preventDefault();
        $("#edit-ban-custom-date").addClass("is-invalid");
        return;
      }
      update.end_date = endDate;
      update.custom_exp = customExp;
    }
    $("#edit-ban-updates").val(JSON.stringify([update]));
  });

  // A permanent ban never expires: say so wherever one is chosen
  $(document).on("change", ".permanent-ban-checkbox", function () {
    $(this)
      .closest(".ban-item")
      .find(".permanent-ban-warning")
      .toggleClass("d-none", !this.checked);
  });
  $(document).on("change", "#duration-select", function () {
    $("#update-duration-permanent-warning").toggleClass(
      "d-none",
      $(this).val() !== "permanent",
    );
  });
});
