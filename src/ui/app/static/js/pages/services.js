// The New service dialog's server-name check, kept free of the DOM so it can be tested on its own.
// `names` arrive lower-cased; each one must match the SERVER_NAME setting's own pattern. A name
// another service already uses is refused from `taken` (every name the page was rendered with) and,
// for one created since, by the route. Returns the message to show, or "" when the names are fine.
window.bwServiceNameProblem = function (names, t, taken) {
  const pattern =
    /^(?:\b[^\s+\/:A-Z]{1,255}\b|(?:[0-9a-f]{0,4}:){2,7}[0-9a-f]{0,4})$/;
  if (!names.length) {
    return t(
      "services.new.error_empty",
      "Enter the domain the service answers to.",
    );
  }
  const invalid = names.find(
    (name) => name.includes("..") || !pattern.test(name),
  );
  if (invalid) {
    return t(
      "services.new.error_invalid",
      "{{name}} is not a valid server name, for example app.example.com.",
      { name: invalid },
    );
  }
  const clash = taken && names.find((name) => taken.has(name));
  if (clash) {
    return t(
      "services.new.error_taken",
      "{{name}} is already a service. Pick another name.",
      { name: clash },
    );
  }
  return "";
};

$(document).ready(function () {
  // Ensure i18next is loaded before using it
  const t =
    typeof i18next !== "undefined"
      ? i18next.t
      : (key, fallback, options) => {
          let translated = fallback || key;
          if (options) {
            for (const optKey in options) {
              translated = translated.replace(`{{${optKey}}}`, options[optKey]);
            }
          }
          return translated;
        };

  const BWSelectedList = window.BWSelectedList;
  let toastNum = 0;
  let actionLock = false;
  const serviceNumber = parseInt($("#services_number").val(), 10) || 0;
  const isReadOnly = $("#is-read-only").val().trim() === "True";
  const userReadOnly = $("#user-read-only").val().trim() === "True";
  const importDragArea = $("#services-drag-area");
  const importFileInput = $("#services-import-file");
  const importFileList = $("#services-import-file-list");

  // The row actions used to be rendered server-side for every service: ~4.8 KB of near-identical
  // markup per row, 73% of the page and 2.4 MB of it at 500 services. They are built here on
  // draw instead, so only the rows on the visible page exist. `services.html` passes the four
  // per-row facts as data attributes on the (now empty) cell; everything else is page-level.
  //
  // The markup is deliberately identical to what the template emitted, and every string in it is
  // resolved through `t()` as it is built — the catalog is loaded before this file runs, so there
  // is nothing to wait for and nothing to re-translate. The click handlers are delegated on
  // `document`, so nothing needs rebinding.
  const servicesUrl = ($("#services_url").val() || "/services").replace(
    /\/$/,
    "",
  );
  const templatesUrl = ($("#templates_url").val() || "/templates").replace(
    /\/$/,
    "",
  );
  // Which services would qualify as redirect-only. Read ONCE from the document rather than off
  // every table draw: the audit behind it is a whole-fleet read and `/services/fetch` runs per
  // keystroke. Advisory, so an empty set just means no badges.
  const redirectCandidates = new Set(
    ($("#redirect_candidates").val() || "").trim().split(/\s+/).filter(Boolean),
  );

  const escapeAttr = (value) =>
    String(value)
      .replace(/&/g, "&amp;")
      .replace(/"/g, "&quot;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/'/g, "&#39;");

  // The JSON of a `data-i18n-options='...'` attribute: stringified so a quote or a backslash in a
  // name stays valid JSON, then escaped as attribute text (the attribute is single-quoted).
  const i18nOptions = (options) => escapeAttr(JSON.stringify(options));

  // The name of a service is also an element id (`#type-<name>`, `#method-<name>`), and a dot is
  // not valid in one. Same substitution the template did. A colon (an IPv6 service name) would
  // also break the `#id` selectors, so it is replaced too.
  const idFor = (name) => String(name).replace(/[.:]/g, "-");

  function renderName(id, row) {
    const safeId = escapeAttr(id);
    const icon = isReadOnly ? "show" : "edit";
    const key = isReadOnly
      ? "tooltip.link.view_service"
      : "tooltip.link.edit_service";
    const link = `<a href="${servicesUrl}/${encodeURIComponent(id)}" class="d-flex align-items-center"
       data-bs-toggle="tooltip" data-bs-placement="bottom"
       data-bs-original-title="${escapeAttr(t(key, isReadOnly ? "View Service {{service}}" : "Edit Service {{service}}", { service: id }))}"><i class="bx bx-${icon} bx-xs"></i>&nbsp;${
         row && row.reserved
           ? escapeAttr(t("service.default_server.name", "Default server"))
           : `<span class="svc-code rounded-pill border-0">${safeId}</span>`
       }</a>`;
    // Advisory badge: this service carries nothing the redirect-only allowlist forbids, so
    // declaring it `redirect_only` WILL take it off the PRO billable count once that billing is
    // live (`EXEMPTION_ENABLED` is still False, so today it changes no number at all). It says a
    // saving is available, never that anything changed — a redirect-only service is still a full
    // service everywhere else. The declaration itself is made on the service's own page.
    const candidate = redirectCandidates.has(id)
      ? `&nbsp;<span data-value="redirect-candidate" class="badge rounded-pill bg-label-info d-inline-flex align-items-center"
       data-bs-toggle="tooltip" data-bs-placement="bottom"
       data-bs-original-title="${escapeAttr(t("tooltip.badge.redirect_candidate", "This service carries nothing but a redirect, so it can be declared redirect-only — which will take it off the PRO service count once redirect-only billing goes live."))}"><i class="bx bx-trending-down me-1" aria-hidden="true"></i><span>${escapeAttr(t("badge.redirect_candidate", "Redirect-only candidate"))}</span></span>`
      : "";
    // The reserved default server is not a hostname anybody typed, so it is shown by its label with
    // the one line that says what it answers — otherwise "default-server" in a list of real domains
    // reads like a service somebody created by mistake.
    if (!(row && row.reserved)) return link + candidate;
    // `text-wrap` + max-width: the table is `nowrap`, and Responsive measures this sentence on ONE line
    // (933px) as the Name column's minimum, which folded every data column away (Q8 F-2).
    // One line with an ellipsis, the whole sentence in its title: wrapped, it made this row seven
    // lines tall.
    const explainer = escapeAttr(
      t(
        "service.default_server.explainer",
        "Answers requests that match no configured service: unknown hostnames, raw IP access. Configure its certificate, TLS, headers and error pages here.",
      ),
    );
    return `${link}<small class="text-muted d-block text-truncate" style="max-width: min(16rem, 35vw)" title="${explainer}" data-i18n="service.default_server.explainer">${explainer}</small>`;
  }

  function renderType(type, name) {
    const draft = type === "draft";
    // `id` and `data-value` are both load-bearing: this file reads `#type-<name>`'s `data-value`
    // when it filters a bulk conversion, and clones the element into the confirm list.
    return `<span id="type-${escapeAttr(idFor(name))}" data-value="${draft ? "draft" : "online"}"
       data-status-cue="${draft ? "warn" : "ok"}"
       class="badge status-badge rounded-pill bg-label-${draft ? "warning" : "bw-green"} d-inline-flex align-items-center gap-1"><span class="status-dot" aria-hidden="true"></span><span>${escapeAttr(t(draft ? "status.draft" : "status.online", draft ? "Draft" : "Online"))}</span></span>`;
  }

  function renderSecurityMode(mode) {
    const detect = mode === "detect";
    return `<span data-value="${detect ? "detect" : "block"}"
       class="badge rounded-pill bg-label-${detect ? "warning" : "primary"} d-inline-flex align-items-center"><i class="bx ${detect ? "bx-show" : "bx-shield-alt-2"} me-1" aria-hidden="true"></i><span>${escapeAttr(t(detect ? "security_mode.detect" : "security_mode.block", detect ? "Detect" : "Block"))}</span></span>`;
  }

  function renderTemplate(template) {
    if (!template) {
      return `<span data-value="none" class="badge rounded-pill bg-label-secondary">${escapeAttr(t("badge.no_template", "No template"))}</span>`;
    }
    const safe = escapeAttr(template);
    const readOnlyTemplate =
      isReadOnly || ["low", "medium", "high", "ui", "api"].includes(template);
    const icon = readOnlyTemplate ? "show" : "edit";
    return `<a href="${templatesUrl}/${encodeURIComponent(template)}" class="tag-chip"
       data-bs-toggle="tooltip" data-bs-placement="bottom"
       data-bs-original-title="${escapeAttr(t(readOnlyTemplate ? "tooltip.link.view_template" : "tooltip.link.edit_template", readOnlyTemplate ? "View Template {{template}}" : "Edit Template {{template}}", { template: template }))}"><i class="bx bx-${icon} bx-xs"></i>&nbsp;${safe}</a>`;
  }

  function renderRowActions(row) {
    const id = row.name;
    if (!id) return "";
    const safeId = escapeAttr(id);
    const isDraft = row.type === "draft";
    const canDelete = row.deletable === true;
    const method = row.method || "";
    const editIcon = isReadOnly ? "show" : "cog";

    // Same precedence as the template it replaced: a readonly *user* outranks a readonly
    // database, which outranks a method that forbids deletion.
    let deleteKey = "tooltip.button.delete_service";
    let deleteOptions = i18nOptions({ name: id });
    if (userReadOnly) {
      deleteKey = "tooltip.disabled_readonly";
    } else if (isReadOnly) {
      deleteKey = "tooltip.disabled_db_readonly";
    } else if (!canDelete) {
      deleteKey = "tooltip.disabled_by_method";
      deleteOptions = i18nOptions({ method });
    }

    // The reserved default server gets ONE action, the one that means something for it. Access
    // (there is no https://default-server), clone, convert to draft and delete are all either
    // nonsense or refused by the API, and an icon that always answers 403 is worse than no icon.
    if (row.reserved === true) {
      return `
      <div class="row-actions">
        <a role="button" class="icon-btn" href="${servicesUrl}/${encodeURIComponent(id)}"
           data-bs-toggle="tooltip" data-bs-placement="bottom"
           data-bs-original-title="${t(
             isReadOnly
               ? "tooltip.link.view_default_server"
               : "tooltip.link.edit_default_server",
             isReadOnly ? "View the default server" : "Edit the default server",
           )}"
           data-i18n="${isReadOnly ? "tooltip.link.view_default_server" : "tooltip.link.edit_default_server"}"><i class="bx bx-${editIcon}"></i></a>
        <button type="button" class="icon-btn info export-service" data-service-id="${safeId}"
                data-bs-toggle="tooltip" data-bs-placement="bottom"
                data-bs-original-title="${t("tooltip.link.export_service", "Export service {{service}} configuration", { service: id })}"
                data-i18n="tooltip.link.export_service"
                data-i18n-options='${i18nOptions({ service: id })}'><i class="bx bx-export" aria-hidden="true"></i></button>
      </div>`;
    }

    const convertTo = isDraft ? "online" : "draft";
    // A service that listens where the fleet does keeps a bare https://<name> link: the rendered
    // port is not the published one there (the images publish 443:8443), so adding it would break
    // a link that works. `link_port` is only set when the service declared HTTPS ports of its own.
    const linkPort = row.link_port
      ? `:${escapeAttr(String(row.link_port))}`
      : "";

    return `
      <div class="row-actions">
        <div${
          isDraft
            ? ` data-bs-toggle="tooltip" data-bs-placement="bottom" data-bs-original-title="${t(
                "tooltip.disabled_draft",
                "Disabled by draft mode",
              )}" data-i18n="tooltip.disabled_draft"`
            : ""
        }>
          <a role="button" class="icon-btn${isDraft ? " disabled" : ""}" href="https://${safeId}${linkPort}"
             data-bs-toggle="tooltip" data-bs-placement="bottom"
             data-bs-original-title="${t("tooltip.link.access_service", "Access service {{name}}", { name: id })}"
             data-i18n="tooltip.link.access_service" data-i18n-options='${i18nOptions({ name: id })}'
             target="_blank" rel="noreferrer"><i class="bx bx-link-external"></i></a>
        </div>
        <a role="button" class="icon-btn" href="${servicesUrl}/${encodeURIComponent(id)}"
           data-bs-toggle="tooltip" data-bs-placement="bottom"
           data-bs-original-title="${t(
             isReadOnly
               ? "tooltip.link.view_service"
               : "tooltip.link.configure_service",
             isReadOnly
               ? "View service {{service}}"
               : "Configure service {{service}}",
             { service: id },
           )}"
           data-i18n="${isReadOnly ? "tooltip.link.view_service" : "tooltip.link.configure_service"}"
           data-i18n-options='${i18nOptions({ service: id })}'><i class="bx bx-${editIcon}"></i></a>
        <div${
          isReadOnly
            ? ` data-bs-toggle="tooltip" data-bs-placement="bottom" data-bs-original-title="${t(
                "tooltip.disabled_readonly",
                "Disabled by readonly",
              )}"`
            : ""
        }>
          <a role="button" class="icon-btn${isReadOnly ? " disabled" : ""}"
             href="${servicesUrl}/new?clone=${encodeURIComponent(id)}"
             data-bs-toggle="tooltip" data-bs-placement="bottom"
             data-bs-original-title="${t("tooltip.link.clone_service", "Clone service {{name}}", { name: id })}"
             data-i18n="tooltip.link.clone_service" data-i18n-options='${i18nOptions({ name: id })}'><i class="bx bx-copy-alt"></i></a>
        </div>
        <div${
          isReadOnly
            ? ` data-bs-toggle="tooltip" data-bs-placement="bottom" data-bs-original-title="${t(
                "tooltip.disabled_readonly",
                "Disabled by readonly",
              )}" data-i18n="tooltip.disabled_readonly"`
            : ""
        }>
          <button type="button" class="icon-btn convert-service${isReadOnly ? " disabled" : ""}"
                  data-service-id="${safeId}" data-value="${convertTo}"
                  data-bs-toggle="tooltip" data-bs-placement="bottom"
                  data-bs-original-title="${t(
                    `tooltip.button.convert_service_to_${convertTo}`,
                    `Convert service {{name}} to ${convertTo}`,
                    { name: id },
                  )}"
                  data-i18n="tooltip.button.convert_service_to_${convertTo}"
                  data-i18n-options='${i18nOptions({ name: id })}'><i class="bx bx-transfer"></i></button>
        </div>
        <button type="button" class="icon-btn info export-service" data-service-id="${safeId}"
                data-bs-toggle="tooltip" data-bs-placement="bottom"
                data-bs-original-title="${t("tooltip.link.export_service", "Export service {{service}} configuration", { service: id })}"
                data-i18n="tooltip.link.export_service"
                data-i18n-options='${i18nOptions({ service: id })}'><i class="bx bx-export" aria-hidden="true"></i></button>
        <div data-bs-toggle="tooltip" data-bs-placement="bottom"
             data-bs-original-title="${t(deleteKey, "Delete service {{name}}", { name: id, method: method })}"
             data-i18n="${deleteKey}" data-i18n-options='${deleteOptions}'>
          <button type="button" data-service-id="${safeId}"
                  aria-label="${t(deleteKey, "Delete service {{name}}", { name: id, method: method })}"
                  class="icon-btn danger delete-service${canDelete ? "" : " disabled"}"><i class="bx bx-trash"></i></button>
        </div>
      </div>`;
  }

  // components/selected-list.html "columns" mode -- id_key "name" + hidden_mode
  // "csv" reproduces the old services.join(",") hidden value verbatim.
  const serviceColumns = [
    { key: "name", i18n: "table.header.name", label: "Name", bold: true },
    { key: "type", i18n: "table.header.status", label: "Status", safe: true },
  ];

  // A `serverSide` table only holds the rows it is showing, so DataTables drops a selection the
  // moment the user turns the page — and the bulk actions are exactly the thing someone builds
  // across several pages. Keep the names here instead, with the type the confirm list shows: for
  // a service that is no longer in the DOM there is no badge left to clone.
  const selectedServices = new Map();

  const typeOf = (service) =>
    selectedServices.get(service) ||
    $(document.getElementById(`type-${idFor(service)}`)).data("value") ||
    "online";

  // The confirm list's "Type" column. An on-screen row's badge is cloned so it keeps any
  // search-highlight styling; anything off-page is rendered from the remembered type.
  const serviceRows = (services) =>
    services.map((service) => {
      // getElementById: a service name is not a valid selector
      const badge = $(document.getElementById(`type-${idFor(service)}`))
        .clone()
        .removeClass("highlight");
      return {
        name: service,
        type: badge.length
          ? badge[0].outerHTML
          : renderType(typeOf(service), service),
      };
    });

  const setupConversionModal = (services, conversionType = "draft") => {
    BWSelectedList.render("#selected-services-convert", serviceRows(services), {
      entity: "services",
      idKey: "name",
      hiddenMode: "csv",
      columns: serviceColumns,
    });

    const convertModal = $("#modal-convert-services");
    const alertKey = `modal.body.confirm_${
      services.length > 1 ? "services" : "service"
    }_conversion_${conversionType}`;
    convertModal
      .find(".alert")
      .text(
        t(
          alertKey,
          `Are you sure you want to convert the selected service${
            services.length > 1 ? "s" : ""
          } to ${conversionType}?`,
        ),
      );
    convertModal
      .find("button[type=submit]")
      .text(
        t(
          `button.convert_to_${conversionType}`,
          `Convert to ${conversionType}`,
        ),
      );
    $("#convertion-type").val(conversionType);

    const modalInstance = new bootstrap.Modal(convertModal);
    modalInstance.show();
  };

  const setupDeletionModal = (services) => {
    BWSelectedList.render("#selected-services-delete", serviceRows(services), {
      entity: "services",
      idKey: "name",
      hiddenMode: "csv",
      columns: serviceColumns,
    });

    const deleteModal = $("#modal-delete-services");
    // N-M5: this always overwrote the template's translated default
    // (`modal.body.services_deletion_confirmation`) with an English literal. That key has no
    // `_plural` suffix because 19 locale catalogs already translate it under this exact name
    // (fix lanes never rename a key), so it is kept as the plural form and a new singular key
    // covers the one-service case -- the plural/singular pattern `templates.js` already uses.
    const alertTextKey =
      services.length > 1
        ? "modal.body.services_deletion_confirmation"
        : "modal.body.service_deletion_confirmation";
    const defaultAlertText = `Are you sure you want to delete the selected service${
      services.length > 1 ? "s" : ""
    }?`;
    deleteModal.find(".alert").text(t(alertTextKey, defaultAlertText));
    const modalInstance = new bootstrap.Modal(deleteModal);
    modalInstance.show();
  };

  // DataTables' own `csv`/`excel` buttons write what the table holds, and a `serverSide` table
  // holds one page: they would have produced a ten-row file, with no error and no sign that 491
  // services were missing. The endpoint applies the same search, order and pane selections the
  // user is looking at — `getDataTableStateParams` is what forwards them.
  const buildServicesExportUrl = (dt, format) =>
    `${servicesUrl}/export/${format}?${$.param({
      ...getDataTableStateParams(dt),
      csrf_token: $("#csrf_token").val(),
    })}`;

  const layout = {
    top1: {
      searchPanes: {
        viewTotal: true,
        cascadePanes: true,
        collapse: false,
        columns: [3, 4, 5, 6, 7, 8],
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
      info: true,
    },
    bottomEnd: {},
  };

  if (serviceNumber > 10) {
    const menu = [10, 25, 50, 100];
    if (serviceNumber > 100) menu.push(500);
    if (serviceNumber > 500) menu.push(1000);
    layout.bottomStart = {
      pageLength: {
        menu: menu,
      },
      info: true,
    };
    layout.bottomEnd.paging = true;
  }

  layout.topStart.buttons = [
    {
      extend: "colvis",
      columns: "th:not(:nth-child(-n+3)):not(:last-child)",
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
          action: (e, dt) => {
            window.location.href = buildServicesExportUrl(dt, "csv");
          },
        },
        {
          text: `<span class="tf-icons bx bx-table bx-18px me-2"></span>Excel`,
          className: "buttons-excel",
          action: (e, dt) => {
            window.location.href = buildServicesExportUrl(dt, "excel");
          },
        },
      ],
    },
    {
      extend: "collection",
      text: `<span class="tf-icons bx bx-play bx-18px me-md-2"></span><span class="d-none d-md-inline" data-i18n="button.actions">${t(
        "button.actions",
        "Actions",
      )}</span>`,
      className: "btn btn-sm btn-outline-primary action-button disabled",
      buttons: [
        {
          extend: "convert_services",
          text: `<span class="tf-icons bx bx-globe bx-18px me-2"></span><span data-i18n="button.convert_to_online">${t(
            "button.convert_to_online",
            "Convert to online",
          )}</span>`,
          attr: { "data-convert-to": "online" },
        },
        {
          extend: "convert_services",
          text: `<span class="tf-icons bx bx-file-blank bx-18px me-2"></span><span data-i18n="button.convert_to_draft">${t(
            "button.convert_to_draft",
            "Convert to draft",
          )}</span>`,
          attr: { "data-convert-to": "draft" },
        },
        {
          extend: "export_services",
          text: `<span class="tf-icons bx bx-export bx-18px me-2"></span><span data-i18n="button.export">${t(
            "button.export",
            "Export",
          )}</span>`,
        },
        {
          extend: "delete_services",
          className: "text-danger",
        },
      ],
    },
  ];

  $(document).on("hidden.bs.toast", ".toast", function (event) {
    if (event.target.id.startsWith("feedback-toast")) {
      setTimeout(() => {
        $(this).remove();
      }, 100);
    }
  });

  // #selected-services-{convert,delete,export} rows + hidden input are
  // auto-cleared by static/js/components/selected-list.js's global
  // hidden.bs.modal listener (targets every [data-selected-host]).
  $("#modal-import-services").on("hidden.bs.modal", function () {
    importFileInput.val("");
    importFileList.empty();
    importDragArea.addClass("border-dashed");
    importDragArea.removeClass("bg-primary text-white");
    importDragArea.find("i").addClass("text-primary");
    $("#services-import-configs-options").addClass("d-none");
    $("#services-import-overwrite-configs").prop("checked", false);
  });

  $("#modal-export-services").on("hidden.bs.modal", function () {
    $("#services-export-include-configs").prop("checked", false);
  });

  $("#services-export-confirm").on("click", function () {
    const $modal = $("#modal-export-services");
    const services = BWSelectedList.getIds("#selected-services-export");
    if (services.length === 0) return;
    const includeConfigs = $("#services-export-include-configs").is(":checked");
    window.open(buildExportUrl(services, includeConfigs), "_blank");
    bootstrap.Modal.getInstance($modal[0]).hide();
  });

  const getSelectedServices = () => Array.from(selectedServices.keys());

  // `select`/`deselect` are the only place the two views of a selection meet: DataTables owns the
  // rows on screen, this map owns the rest.
  $("#services").on("select.dt deselect.dt", function (e, dt, type, indexes) {
    if (type !== "row") return;
    dt.rows(indexes)
      .data()
      .each((row) => {
        if (e.type === "select") {
          selectedServices.set(row.name, row.type);
        } else {
          selectedServices.delete(row.name);
        }
      });
  });

  // "New service" (#services-create-btn) opens #modal-new-service through Bootstrap's data API.
  // The dialog asks for a server name and a starting template, and posts to the full form's own
  // route (`/services/new`) as a draft. That route answers with the loading page, whose `next` is
  // the new service's configuration: kept when "Customize" is ticked, pointed back at this list
  // otherwise.
  const $newForm = $("#services-new-form");
  if ($newForm.length) {
    const $newName = $("#services-new-name");
    const $newErr = $("#services-new-name-err");
    const $newTpl = $("#services-new-template");
    const $newCustom = $("#services-new-customize");
    const $newSubmit = $("#services-new-submit");
    let nameTouched = false;

    const newNames = () =>
      String($newName.val() || "")
        .trim()
        .toLowerCase()
        .split(/\s+/)
        .filter(Boolean);

    let takenNames = new Set();
    try {
      takenNames = new Set(
        JSON.parse($("#services-taken-names").text() || "[]").map((name) =>
          String(name).toLowerCase(),
        ),
      );
    } catch (e) {
      // The route still refuses a taken name; the dialog just cannot say so before the round trip.
    }

    const newNameProblem = () =>
      window.bwServiceNameProblem(newNames(), t, takenNames);

    const checkNewName = () => {
      const problem = newNameProblem();
      const shown = nameTouched && $newName.val().trim() ? problem : "";
      $newErr.text(shown);
      $newName
        .toggleClass("is-invalid", Boolean(shown))
        .attr("aria-invalid", shown ? "true" : "false");
      $newSubmit.prop("disabled", Boolean(problem));
      return problem;
    };

    const syncNewSubmitLabel = () => {
      const custom = $newCustom.is(":checked");
      $newSubmit
        .find("i.bx")
        .toggleClass("bx-plus", !custom)
        .toggleClass("bx-slider-alt", custom);
      $newSubmit
        .find("span")
        .last()
        .text(
          custom
            ? t("button.create_and_customize", "Create and customize")
            : t("button.create", "Create"),
        );
    };

    const syncNewTemplate = () => {
      $("#services-new-template-hint").text(
        $newTpl.find("option:selected").attr("data-desc") || "",
      );
      // No template, nothing to customize.
      const none = !$newTpl.val();
      $newCustom.prop("disabled", none);
      if (none) $newCustom.prop("checked", false);
      $("#services-new-customize-card").toggleClass("opacity-50", none);
      syncNewSubmitLabel();
    };

    $newName.on("input", function () {
      if ($newName.val().trim().length > 3) nameTouched = true;
      checkNewName();
    });
    $newName.on("blur", function () {
      nameTouched = true;
      checkNewName();
    });
    $newTpl.on("change", syncNewTemplate);
    $newCustom.on("change", syncNewSubmitLabel);

    $("#modal-new-service")
      .on("show.bs.modal", function () {
        $newForm[0].reset();
        nameTouched = false;
        syncNewTemplate();
        checkNewName();
      })
      .on("shown.bs.modal", function () {
        $newName.trigger("focus");
      });

    $newForm.on("submit", function (event) {
      event.preventDefault();
      nameTouched = true;
      if (checkNewName()) {
        $newName.trigger("focus");
        return;
      }
      const form = this;
      $newName.val(newNames().join(" "));
      const custom = $newCustom.is(":checked");
      $newSubmit.prop("disabled", true);
      fetch(form.action, {
        method: "POST",
        body: new FormData(form),
        credentials: "same-origin",
        headers: { "X-Requested-With": "XMLHttpRequest" },
      })
        .then(async (response) => {
          if (response.status === 409) {
            // The route refused the name (created since this page was drawn): say so here, name kept.
            const body = await response.json().catch(() => ({}));
            const message =
              body.message ||
              t(
                "services.new.error_taken",
                "{{name}} is already a service. Pick another name.",
                { name: newNames().join(" ") },
              );
            takenNames = new Set([...takenNames, ...newNames()]);
            $newErr.text(message);
            $newName.addClass("is-invalid").attr("aria-invalid", "true");
            $newSubmit.prop("disabled", false);
            $newName.trigger("focus");
            return;
          }
          if (!response.ok) {
            HTMLFormElement.prototype.submit.call(form);
            return;
          }
          // A refusal lands on the list with its flash, which has no `next` to rewrite.
          const landed = new URL(response.url, window.location.href);
          if (!custom && landed.searchParams.has("next")) {
            landed.searchParams.set("next", servicesUrl);
          }
          window.location.assign(landed.toString());
        })
        .catch(() => HTMLFormElement.prototype.submit.call(form));
    });
  }

  // "Import services" moved to the page-head band (#services-import-btn); the action
  // itself is unchanged and reused as-is.
  $("#services-import-btn").on("click", function () {
    if (isReadOnly) {
      alert(
        t(
          "alert.readonly_mode",
          "This action is not allowed in read-only mode.",
        ),
      );
      return;
    }
    importFileInput.val("");
    importFileList.empty();
    const modalInstance = new bootstrap.Modal(
      document.getElementById("modal-import-services"),
    );
    modalInstance.show();
  });

  $.fn.dataTable.ext.buttons.convert_services = {
    action: function (e, dt, node) {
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

      const conversionType =
        $(node).data("convert-to") || $(node).text().trim().split(" ")[2];
      const services = getSelectedServices();
      if (services.length === 0) {
        actionLock = false;
        return;
      }

      const filteredServices = services.filter(
        (service) => typeOf(service) !== conversionType,
      );

      if (filteredServices.length === 0) {
        const feedbackToast = $("#feedback-toast")
          .clone()
          .attr("id", `feedback-toast-${toastNum++}`)
          .removeClass("d-none");
        feedbackToast
          .find("span")
          .text(t("toast.header.conversion_failed", "Conversion failed"));
        feedbackToast
          .find("div.toast-body")
          .text(
            t(
              "toast.body.selected_items_already_in_state",
              "The selected items are already in the requested state.",
            ),
          );
        feedbackToast.appendTo("#feedback-toast-container").toast("show");
        actionLock = false;
        return;
      }

      setupConversionModal(filteredServices, conversionType);
      actionLock = false;
    },
  };

  const servicesWithConfigs = new Set(
    ($("#services_with_configs").val() || "")
      .trim()
      .split(/\s+/)
      .filter(Boolean),
  );

  const buildExportUrl = (services, includeConfigs) => {
    const baseUrl = `${window.location.origin}${window.location.pathname}`;
    const params = new URLSearchParams({ services: services.join(",") });
    if (includeConfigs) params.set("include_configs", "1");
    return `${baseUrl}/export?${params.toString()}`;
  };

  const openExportModal = (services) => {
    if (!services || services.length === 0) return;
    const hasConfigs = services.some((service) =>
      servicesWithConfigs.has(service),
    );
    if (!hasConfigs) {
      // No attached custom configs — skip the modal and download the .env directly.
      window.open(buildExportUrl(services, false), "_blank");
      return;
    }
    BWSelectedList.render(
      "#selected-services-export",
      services.map((service) => ({ id: service, label: service })),
      { entity: "services", idKey: "id", hiddenMode: "csv" },
    );
    $("#services-export-include-configs").prop("checked", false);
    new bootstrap.Modal(
      document.getElementById("modal-export-services"),
    ).show();
  };

  $.fn.dataTable.ext.buttons.export_services = {
    action: function () {
      if (actionLock) return;
      actionLock = true;
      $(".dt-button-background").click();

      const services = getSelectedServices();
      if (services.length === 0) {
        actionLock = false;
        return;
      }

      openExportModal(services);
      actionLock = false;
    },
  };

  $(document).on("click", ".export-service", function () {
    const serviceId = $(this).attr("data-service-id");
    if (!serviceId) return;
    openExportModal([String(serviceId)]);
  });

  $.fn.dataTable.ext.buttons.delete_services = {
    text: '<span class="tf-icons bx bx-trash bx-18px me-2"></span>Delete',
    action: function () {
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

      const services = getSelectedServices();
      if (services.length === 0) {
        actionLock = false;
        return;
      }

      setupDeletionModal(services);
      actionLock = false;
    },
  };

  const services_config = {
    tableSelector: "#services",
    tableName: "services",
    columnVisibilityCondition: (column) => column > 2 && column < 9,
    dataTableOptions: {
      columnDefs: [
        // Priorities keep the select box, Name, Actions, Type and Method visible longest; the
        // other columns fold into the child row first (Q8 F-2).
        {
          orderable: false,
          className: "dtr-control",
          targets: 0,
        },
        {
          orderable: false,
          render: DataTable.render.select(),
          responsivePriority: 1,
          targets: 1,
        },
        {
          orderable: false,
          responsivePriority: 2,
          targets: -1,
          // `display` only: the row object must never reach the search index or the sort
          // comparator. Both run on the server now, but a client-side copy of either would still
          // match on fields this column shows no text for.
          render: (data, type, row) =>
            type === "display" ? renderRowActions(row) : "",
        },
        {
          targets: 2,
          responsivePriority: 1,
          render: (data, type, row) =>
            type === "display" ? renderName(data, row) : data,
        },
        {
          targets: 4,
          responsivePriority: 4,
        },
        {
          targets: [7, 8],
          render: function (data, type) {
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
          searchPanes: {
            show: true,
            header: t("searchpane.status", "Status"),
            combiner: "or",
            orderable: false,
          },
          responsivePriority: 3,
          targets: 3,
          render: (data, type, row) =>
            type === "display" ? renderType(data, row.name) : data,
        },
        {
          searchPanes: {
            show: true,
            header: t("searchpane.method", "Method"),
            combiner: "or",
            orderable: false,
          },
          targets: 4,
          render: (data, type) =>
            type === "display" && data
              ? `<span class="tag-chip">${escapeAttr(data)}</span>`
              : data,
          // A `<td>` id is not something a renderer can set — a renderer produces cell *content*.
          // `#method-<name>` is a hook into this table, so it needs the one callback DataTables
          // gives for the cell element itself.
          createdCell: function (td, cellData, rowData) {
            td.id = `method-${idFor(rowData.name)}`;
          },
        },
        {
          searchPanes: {
            show: true,
            header: t("searchpane.security_mode", "Security Mode"),
            combiner: "or",
            orderable: false,
          },
          targets: 5,
          render: (data, type) =>
            type === "display" ? renderSecurityMode(data) : data,
        },
        {
          searchPanes: {
            show: true,
            header: t("searchpane.template", "Template"),
            combiner: "or",
          },
          targets: 6,
          render: (data, type) =>
            type === "display" ? renderTemplate(data) : data,
        },
        {
          searchPanes: {
            show: true,
            header: t("searchpane.created", "Created"),
            combiner: "or",
            orderable: false,
          },
          targets: 7,
        },
        {
          searchPanes: {
            show: true,
            header: t("searchpane.last_update", "Last update"),
            combiner: "or",
            orderable: false,
          },
          targets: 8,
        },
      ],
      order: [[2, "asc"]],
      autoFill: false,
      responsive: true,
      processing: true,
      serverSide: true,
      ajax: {
        url: `${servicesUrl}/fetch`,
        type: "POST",
        data: function (d) {
          d.csrf_token = $("#csrf_token").val();
          return d;
        },
        error: function (jqXHR, textStatus, errorThrown) {
          console.error("DataTables AJAX error:", textStatus, errorThrown);
          $("#services").addClass("d-none");
          $("#services-waiting")
            .removeClass("visually-hidden")
            .addClass("text-danger")
            .text(t("status.error_loading_data", "Couldn't load data"));
        },
      },
      // The `<thead>` stays in the template — it carries the translated headers, their tooltips
      // and the colvis labels. These only name the field each column reads out of a row.
      columns: [
        { data: null, defaultContent: "", orderable: false },
        { data: null, defaultContent: "", orderable: false },
        { data: "name" },
        { data: "type" },
        { data: "method" },
        { data: "security_mode" },
        { data: "template" },
        { data: "creation_date" },
        { data: "last_update" },
        { data: null, defaultContent: "", orderable: false },
      ],
      select: {
        style: "multi+shift",
        selector: "td:nth-child(2)",
        headerCheckbox: "select-page",
      },
      layout: layout,
      // main.js initialises tooltips once over the whole document at load; rows drawn after that
      // — every page change, sort and filter — have to opt in or their buttons are silently
      // title-less.
      drawCallback: function () {
        $("#services tbody [data-bs-toggle='tooltip']").tooltip();
        // Rows arriving from a page change are new DOM: re-check the ones the user had already
        // picked, or turning the page and coming back would look like the selection was dropped.
        const api = this.api();
        api.rows().every(function () {
          if (selectedServices.has(this.data().name)) this.select();
        });
      },
      initComplete: function () {
        const $wrapper = $("#services_wrapper");
        $wrapper.find(".btn-secondary").removeClass("btn-secondary");
        if (isReadOnly) {
          $wrapper
            .find(".dt-buttons")
            .attr(
              "data-bs-original-title",
              userReadOnly
                ? t(
                    "tooltip.disabled_readonly",
                    "Disabled: Read-only mode is active.",
                  )
                : t(
                    "tooltip.disabled_db_readonly",
                    "Disabled: The database is in read-only mode.",
                  ),
            )
            .attr("data-bs-placement", "right")
            .tooltip();
        }
      },
    },
  };

  initializeDataTable(services_config);
  $(document).on("click", ".delete-service", function () {
    if (isReadOnly) {
      alert(
        t(
          "alert.readonly_mode",
          "This action is not allowed in read-only mode.",
        ),
      );
      return;
    }
    const service = $(this).attr("data-service-id");
    setupDeletionModal([service]);
  });

  $(document).on("click", ".convert-service", function () {
    if (isReadOnly) {
      alert(
        t(
          "alert.readonly_mode",
          "This action is not allowed in read-only mode.",
        ),
      );
      return;
    }
    const service = $(this).attr("data-service-id");
    const conversionType = $(this).data("value");
    setupConversionModal([service], conversionType);
  });

  const validateImportFile = (file) => {
    const fileName = file.name.toLowerCase();
    return (
      fileName.endsWith(".env") ||
      fileName.endsWith(".txt") ||
      fileName.endsWith(".zip")
    );
  };

  const toggleConfigsImportOptions = (file) => {
    const $options = $("#services-import-configs-options");
    if (file && file.name.toLowerCase().endsWith(".zip")) {
      $options.removeClass("d-none");
    } else {
      $options.addClass("d-none");
      $("#services-import-overwrite-configs").prop("checked", false);
    }
  };

  importDragArea.on("click", function () {
    importFileInput.click();
  });

  importDragArea.on("keydown", function (e) {
    if (e.key === "Enter" || e.key === " " || e.key === "Spacebar") {
      e.preventDefault();
      importFileInput.click();
    }
  });

  importDragArea.on("dragover", function (e) {
    e.preventDefault();
    importDragArea.removeClass("border-dashed");
    importDragArea.addClass("bg-primary text-white");
    importDragArea.find("i").removeClass("text-primary");
  });

  importDragArea.on("dragleave", function (e) {
    e.preventDefault();
    importDragArea.addClass("border-dashed");
    importDragArea.removeClass("bg-primary text-white");
    importDragArea.find("i").addClass("text-primary");
  });

  importFileInput.on("change", function () {
    const file = this.files && this.files[0];
    importFileList.empty();
    toggleConfigsImportOptions(file);
    if (!file) {
      return;
    }
    if (!validateImportFile(file)) {
      alert(
        t(
          "alert.services_import_invalid_file",
          "Please upload a valid services export file (.env or .zip).",
        ),
      );
      importFileInput.val("");
      toggleConfigsImportOptions(null);
      return;
    }
    const fileSize = (file.size / 1024).toFixed(2);
    importFileList.append(
      `<div class="file-item"><strong>${file.name}</strong> (${fileSize} KB)</div>`,
    );
  });

  importDragArea.on("drop", function (e) {
    e.preventDefault();
    importDragArea.addClass("border-dashed");
    importDragArea.removeClass("bg-primary text-white");
    importDragArea.find("i").addClass("text-primary");
    importFileInput.prop("files", e.originalEvent.dataTransfer.files);
    importFileInput.trigger("change");
  });
});
