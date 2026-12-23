$(document).ready(function () {
  // Ensure i18next is loaded before using it
  const t =
    typeof i18next !== "undefined"
      ? i18next.t
      : (key, fallback, options) => {
          // Basic fallback supporting simple interpolation
          let translated = fallback || key;
          if (options) {
            for (const optKey in options) {
              translated = translated.replace(`{{${optKey}}}`, options[optKey]);
            }
          }
          return translated;
        };

  var toastNum = 0;
  var actionLock = false;
  var showLoadingModal = false;
  const instanceNumber = parseInt($("#instances_number").val());
  const isReadOnly = $("#is-read-only").val().trim() === "True";
  const userReadOnly = $("#user-read-only").val().trim() === "True";

  const pingInstances = (instances) => {
    showLoadingModal = true;

    setTimeout(() => {
      if (actionLock && showLoadingModal) {
        $(".dt-button-background").click();
        $("#loadingModal").modal("show");
      }
    }, 500);

    // Create a FormData object
    const formData = new FormData();
    formData.append("csrf_token", $("#csrf_token").val());
    formData.append("instances", instances.join(","));

    // Send the form data using $.ajax
    $.ajax({
      url: `${window.location.pathname}/ping`,
      type: "POST",
      data: formData,
      processData: false,
      contentType: false,
      success: function (data) {
        data.failed.forEach((instance) => {
          var feedbackToastFailed = $("#feedback-toast").clone();
          feedbackToastFailed.attr("id", `feedback-toast-${toastNum++}`);
          feedbackToastFailed.addClass("border-danger");
          feedbackToastFailed.find(".toast-header").addClass("text-danger");
          // Translate toast header and body
          feedbackToastFailed
            .find("span")
            .text(t("toast.header.ping_failed", "Ping failed"));
          feedbackToastFailed.find("div.toast-body").text(instance.message);
          feedbackToastFailed.appendTo("#feedback-toast-container");
          feedbackToastFailed.toast("show");
        });

        if (data.succeed.length > 0) {
          var feedbackToastSucceed = $("#feedback-toast").clone();
          feedbackToastSucceed.attr("id", `feedback-toast-${toastNum++}`);
          feedbackToastSucceed.addClass("border-primary");
          feedbackToastSucceed.find(".toast-header").addClass("text-primary");
          feedbackToastSucceed
            .find("span")
            .text(t("toast.header.ping_succeed", "Ping successful"));
          feedbackToastSucceed.find("div.toast-body").text(
            t("toast.body.ping_succeed", "Instances: {{instances}}", {
              instances: data.succeed.join(", "),
            }),
          );
          feedbackToastSucceed.appendTo("#feedback-toast-container");
          feedbackToastSucceed.toast("show");
        }
      },
      error: function (xhr, status, error) {
        console.error("AJAX request failed:", status, error);
        // Translate error alert
        alert(
          t(
            "alert.ping_error",
            "An error occurred while pinging the instances.",
          ),
        );
      },
      complete: function () {
        actionLock = false;
        showLoadingModal = false;
        $("#loadingModal").modal("hide");
      },
    });
  };

  const setupDeletionModal = (instances) => {
    const delete_modal = $("#modal-delete-instances");
    const $modalBody = $("#selected-instances");
    $modalBody.empty(); // Clear previous content

    $("#selected-instances-input").val(instances.join(","));

    const $header = $(`
      <ul class="list-group list-group-horizontal w-100">
        <li class="list-group-item bg-secondary text-white" style="flex: 1 0;">
          <div class="ms-2 me-auto">
            <div class="fw-bold" data-i18n="table.header.hostname">${t(
              "table.header.hostname",
              "Hostname",
            )}</div>
          </div>
        </li>
        <li class="list-group-item bg-secondary text-white" style="flex: 1 0;">
          <div class="fw-bold" data-i18n="table.header.health">${t(
            "table.header.health",
            "Health",
          )}</div>
        </li>
      </ul>`);
    $modalBody.append($header);

    instances.forEach((instance) => {
      const $row = $(
        `<ul class="list-group list-group-horizontal w-100"></ul>`,
      );

      // Hostname item
      const $hostnameItem = $(`<li class="list-group-item" style="flex: 1 0;">
          <div class="ms-2 me-auto">
            <div class="fw-bold"></div>
          </div>
        </li>`);
      // A hostname is user-controlled: insert it as text, never as markup.
      $hostnameItem.find(".fw-bold").text(instance);
      $row.append($hostnameItem);

      // Clone the status element and append it
      // getElementById: the hostname is not a valid selector. The template keeps the dots in the id.
      const statusClone = $(
        document.getElementById("status-" + instance),
      ).clone();
      const $statusListItem = $(
        `<li class="list-group-item" style="flex: 1 0;"></li>`,
      );
      $statusListItem.append(statusClone.removeClass("highlight")); // Remove highlight if present
      $row.append($statusListItem);

      $modalBody.append($row);
    });

    // Use plural/singular i18n key for alert
    const alertTextKey =
      instances.length > 1
        ? "modal.body.delete_confirmation_alert_plural"
        : "modal.body.delete_confirmation_alert";
    const defaultAlertText = `Are you sure you want to delete the selected instance${
      instances.length > 1 ? "s" : ""
    }?`;
    delete_modal.find(".alert").text(t(alertTextKey, defaultAlertText));

    const modalInstance = new bootstrap.Modal(delete_modal[0]);
    modalInstance.show();
  };

  const execForm = (instances, action) => {
    // Create a form element using jQuery and set its attributes
    const form = $("<form>", {
      method: "POST",
      action: `${window.location.pathname}/${action}`, // Action like 'reload', 'stop'
      class: "visually-hidden",
    });

    // Add CSRF token and instances as hidden inputs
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
        name: "instances",
        value: instances.join(","),
      }),
    );

    // Append the form to the body and submit it
    form.appendTo("body").submit();
  };

  // DataTable Layout and Buttons
  const layout = {
    top1: {
      searchPanes: {
        viewTotal: true,
        cascadePanes: true,
        collapse: false,
        columns: [4, 5, 6, 7, 8], // Adjust if columns change: Version, Status, Type, First Seen, Last Seen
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

  if (instanceNumber > 10) {
    const menu = [10, 25, 50, 100];
    if (instanceNumber > 100) menu.push(500);
    if (instanceNumber > 500) menu.push(1000);
    layout.bottomStart = {
      pageLength: { menu: menu },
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
      // L2: the header is already server-translated (native i18n Lot D dropped the client-side
      // `data-i18n` attribute this used to look for), so every column landed in the "not found"
      // branch and logged a console warning on load. The header text is the translation.
      columnText: function (dt, idx, title) {
        const headerCell = dt.column(idx).header();
        const translatedTitle = $(headerCell).text().trim() || title;
        return `${idx + 1}. <span>${translatedTitle}</span>`;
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
          extend: "csv",
          text: `<span class="tf-icons bx bx-table bx-18px me-2"></span>CSV`,
          bom: true,
          filename: "bw_instances",
          exportOptions: {
            modifier: { search: "none" },
            columns: ":not(:nth-child(-n+2)):not(:last-child)",
          },
        },
        {
          extend: "excel",
          text: `<span class="tf-icons bx bx-table bx-18px me-2"></span>Excel`,
          filename: "bw_instances",
          exportOptions: {
            modifier: { search: "none" },
            columns: ":not(:nth-child(-n+2)):not(:last-child)",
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
          extend: "ping_instances", // Text defined in custom button below
        },
        {
          extend: "exec_form",
          text: `<span class="tf-icons bx bx-refresh bx-18px me-2"></span><span data-i18n="button.reload">${t(
            "button.reload",
            "Reload",
          )}</span>`,
        },
        {
          extend: "exec_form",
          text: `<span class="tf-icons bx bx-stop-circle bx-18px me-2"></span><span data-i18n="button.stop">${t(
            "button.stop",
            "Stop",
          )}</span>`,
        },
        {
          extend: "delete_instances", // Text defined in custom button below
          className: "text-danger",
        },
      ],
    },
  ];

  // Modal cleanup
  $("#modal-delete-instances").on("hidden.bs.modal", function () {
    $("#selected-instances").empty();
    $("#selected-instances-input").val("");
  });

  // Function to get selected instance hostnames
  const getSelectedInstances = () => {
    const instances = [];
    if (!$.fn.dataTable.isDataTable("#instances")) return instances;
    $("#instances")
      .DataTable()
      .rows({ selected: true })
      .nodes()
      .to$()
      .each(function () {
        // The hostname cell also holds the enrollment and TLS badges: read the row's data-instance instead
        const hostname = $(this)
          .find("[data-instance]")
          .first()
          .attr("data-instance");
        if (hostname) instances.push(hostname);
      });
    return instances;
  };

  // Custom Button Definitions
  // "Create instance" moved from the DataTables toolbar to the page-head band
  // (#instances-create-btn); the action itself is unchanged and reused as-is.
  const createInstanceAction = function () {
    if (isReadOnly) {
      alert(
        t(
          "alert.readonly_mode",
          "This action is not allowed in read-only mode.",
        ),
      );
      return;
    }
    const modal = new bootstrap.Modal($("#modal-create-instance"));
    modal.show();

    $("#modal-create-instance").on("shown.bs.modal", function () {
      $(this).find("#hostname").focus();
    });
  };
  $("#instances-create-btn").on("click", createInstanceAction);

  $.fn.dataTable.ext.buttons.ping_instances = {
    text: `<span class="tf-icons bx bx-broadcast bx-18px me-2"></span><span data-i18n="button.ping">${t(
      "button.ping",
      "Ping",
    )}</span>`,
    action: function (e, dt, node, config) {
      if (actionLock) return;
      actionLock = true;

      const instances = getSelectedInstances();
      if (instances.length === 0) {
        actionLock = false;
        return;
      }
      pingInstances(instances);
    },
  };

  $.fn.dataTable.ext.buttons.exec_form = {
    action: function (e, dt, node, config) {
      if (actionLock) return;
      actionLock = true;

      const instances = getSelectedInstances();
      if (instances.length === 0) {
        actionLock = false;
        return;
      }

      // Determine action based on icon class in the button's text definition
      const bxIconClass = node.find("span.bx").attr("class");
      let action;
      if (bxIconClass && bxIconClass.includes("bx-refresh")) {
        action = "reload";
      } else if (bxIconClass && bxIconClass.includes("bx-stop")) {
        action = "stop";
      } else {
        console.warn("Could not determine action for exec_form button.");
        actionLock = false;
        return;
      }

      execForm(instances, action);
      // actionLock will be released by page reload/navigation
    },
  };

  $.fn.dataTable.ext.buttons.delete_instances = {
    text: `<span class="tf-icons bx bx-trash bx-18px me-2"></span><span data-i18n="button.delete">${t(
      "button.delete",
      "Delete",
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
      $(".dt-button-background").click(); // Close collection dropdown

      const instances = getSelectedInstances();
      if (instances.length === 0) {
        actionLock = false;
        return;
      }
      setupDeletionModal(instances);
      actionLock = false; // Release lock after modal setup
    },
  };

  const instances_config = {
    tableSelector: "#instances",
    tableName: "instances",
    columnVisibilityCondition: (column) => column > 2 && column < 10,
    dataTableOptions: {
      columnDefs: [
        { orderable: false, className: "dtr-control", targets: 0 },
        { orderable: false, render: DataTable.render.select(), targets: 1 },
        { orderable: false, targets: -1 },
        { visible: false, targets: [3, 4] },
        {
          targets: [7, 8],
          render: function (data, type, row) {
            if (type === "display" || type === "filter") {
              const date = new Date(data);
              if (data && !isNaN(date.getTime())) {
                return date.toLocaleString();
              }
            }
            return data || "";
          },
        },
        {
          searchPanes: {
            show: true,
            header: t("searchpane.method", "Method"),
            combiner: "or",
          },
          targets: 4,
        },
        {
          searchPanes: {
            show: true,
            header: t("searchpane.health", "Health"),
            options: [
              {
                label: `<i class="bx bx-xs bx-up-arrow-alt text-success"></i> <span data-i18n="status.up">${t(
                  "status.up",
                  "Up",
                )}</span>`,
                value: function (rowData, rowIdx) {
                  return rowData[5].includes('data-value="up"');
                },
              },
              {
                label: `<i class="bx bx-xs bx-down-arrow-alt text-danger"></i> <span data-i18n="status.down">${t(
                  "status.down",
                  "Down",
                )}</span>`,
                value: function (rowData, rowIdx) {
                  return rowData[5].includes('data-value="down"');
                },
              },
              {
                label: `<i class="bx bx-xs bxs-hourglass text-warning"></i> <span data-i18n="status.loading">${t(
                  "status.loading",
                  "Loading",
                )}</span>`,
                value: function (rowData, rowIdx) {
                  return rowData[5].includes('data-value="loading"');
                },
              },
            ],
            combiner: "or",
            orderable: false,
          },
          targets: 5,
        },
        {
          searchPanes: {
            show: true,
            header: t("searchpane.type", "Type"),
            options: [
              {
                label: `<i class="bx bx-xs bx-microchip"></i> <span data-i18n="instance.type.static">${t(
                  "instance.type.static",
                  "Static",
                )}</span>`,
                value: (rowData) => rowData[6].includes('data-value="static"'),
              },
              {
                label: `<i class="bx bx-xs bxl-docker"></i> <span data-i18n="instance.type.container">${t(
                  "instance.type.container",
                  "Container",
                )}</span>`,
                value: (rowData) =>
                  rowData[6].includes('data-value="container"'),
              },
              {
                label: `<i class="bx bx-xs bxl-kubernetes"></i> <span data-i18n="instance.type.pod">${t(
                  "instance.type.pod",
                  "Pod",
                )}</span>`,
                value: (rowData) => rowData[6].includes('data-value="pod"'),
              },
            ],
            combiner: "or",
            orderable: false,
          },
          targets: 6,
        },
        {
          searchPanes: {
            show: true,
            header: t("searchpane.first_seen", "First Seen"),
            options: [
              {
                label: `<span data-i18n="searchpane.last_24h">${t(
                  "searchpane.last_24h",
                  "Last 24 hours",
                )}</span>`,
                value: (rowData) =>
                  rowData[7] && new Date() - new Date(rowData[7]) < 86400000, // 24h
              },
              {
                label: `<span data-i18n="searchpane.last_7d">${t(
                  "searchpane.last_7d",
                  "Last 7 days",
                )}</span>`,
                value: (rowData) =>
                  rowData[7] && new Date() - new Date(rowData[7]) < 604800000, // 7d
              },
              {
                label: `<span data-i18n="searchpane.last_30d">${t(
                  "searchpane.last_30d",
                  "Last 30 days",
                )}</span>`,
                value: (rowData) =>
                  rowData[7] && new Date() - new Date(rowData[7]) < 2592000000, // 30d
              },
              {
                label: `<span data-i18n="searchpane.older_30d">${t(
                  "searchpane.older_30d",
                  "More than 30 days",
                )}</span>`,
                value: (rowData) =>
                  rowData[7] && new Date() - new Date(rowData[7]) >= 2592000000,
              },
            ],
            combiner: "or",
            orderable: false,
          },
          targets: 7,
        },
        {
          searchPanes: {
            show: true,
            header: t("searchpane.last_seen", "Last Seen"),
            options: [
              {
                label: `<span data-i18n="searchpane.last_24h">${t(
                  "searchpane.last_24h",
                  "Last 24 hours",
                )}</span>`,
                value: (rowData) =>
                  rowData[8] && new Date() - new Date(rowData[8]) < 86400000,
              },
              {
                label: `<span data-i18n="searchpane.last_7d">${t(
                  "searchpane.last_7d",
                  "Last 7 days",
                )}</span>`,
                value: (rowData) =>
                  rowData[8] && new Date() - new Date(rowData[8]) < 604800000,
              },
              {
                label: `<span data-i18n="searchpane.last_30d">${t(
                  "searchpane.last_30d",
                  "Last 30 days",
                )}</span>`,
                value: (rowData) =>
                  rowData[8] && new Date() - new Date(rowData[8]) < 2592000000,
              },
              {
                label: `<span data-i18n="searchpane.older_30d">${t(
                  "searchpane.older_30d",
                  "More than 30 days",
                )}</span>`,
                value: (rowData) =>
                  rowData[8] && new Date() - new Date(rowData[8]) >= 2592000000,
              },
            ],
            combiner: "or",
            orderable: false,
          },
          targets: 8,
        },
      ],
      order: [[8, "desc"]],
      autoFill: false,
      responsive: true,
      select: {
        style: "multi+shift",
        selector: "td:nth-child(2)",
        headerCheckbox: "select-page",
      },
      layout: layout,
      initComplete: function (settings, json) {
        $("#instances_wrapper .btn-secondary").removeClass("btn-secondary");
        if (isReadOnly) {
          const titleKey = userReadOnly
            ? "tooltip.readonly_user_action_disabled"
            : "tooltip.readonly_db_action_disabled"; // Assuming DB read-only prevents creation
          const defaultTitle = userReadOnly
            ? "Your account is readonly, action disabled."
            : "The database is in readonly, action disabled.";
          $("#instances_wrapper .dt-buttons")
            .attr(
              "data-bs-original-title",
              t(titleKey, defaultTitle, {
                action: t("button.create_instance"),
              }), // Pass action name
            )
            .attr("data-bs-placement", "right")
            .tooltip();
        }
      },
    },
  };

  initializeDataTable(instances_config);
  // Event handlers for individual row actions
  $(document).on("click", ".ping-instance", function () {
    if (actionLock) return;
    actionLock = true;
    const instance = $(this).attr("data-instance");
    pingInstances([instance]);
  });

  $(document).on("click", ".reload-instance, .stop-instance", function () {
    // The server refuses both without the write permission (routes/instances.py). The template's
    // `disabled` is a class, not the attribute, so the click still reaches this handler.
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
    actionLock = true; // Lock action

    const instance = $(this).attr("data-instance");
    const action = $(this).hasClass("reload-instance") ? "reload" : "stop";
    execForm([instance], action);
    // actionLock released by page navigation
  });

  // Credential lifecycle. The enrollment code is rendered into the modal and never into a flash
  // message or a URL: it is shown once and must not survive in history or the server log.
  function credentialAction(hostname, action) {
    return $.post(`${window.location.pathname}/${hostname}/${action}`, {
      csrf_token: $("#csrf_token").val(),
    });
  }

  $(document).on("click", ".enroll-instance", function () {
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
    const instance = $(this).attr("data-instance");
    credentialAction(instance, "enroll")
      .done(function (data) {
        const code = data.code || "";
        $("#enroll-code").val(code);
        // The -v is not optional: the credential lives under /var/lib/bunkerweb (symlinked to
        // /data), and the code is single-use -- recreate the container without a volume and the
        // instance comes back with no credential and no way to redeem one.
        const quote = (value) =>
          `'${String(value).replaceAll("'", "'\"'\"'")}'`;
        const api = "API_URL='<control-plane-api-url>'";
        const host = `INSTANCE_ENROLLMENT_HOSTNAME=${quote(instance)}`;
        const token = `INSTANCE_ENROLLMENT_CODE=${quote(code)}`;
        $("#enroll-docker").val(
          `docker run -v bw-data:/data -e ${api} -e ${host} -e ${token} ...`,
        );
        $("#enroll-linux").val(
          `printf '%s\\n' ${api} ${host} ${token} >> /etc/bunkerweb/variables.env && systemctl restart bunkerweb`,
        );
        $("#modal-enroll-instance").modal("show");
      })
      .fail(function (xhr) {
        alert(
          (xhr.responseJSON && xhr.responseJSON.message) ||
            t("alert.enroll_failed", "Could not issue an enrollment code."),
        );
      })
      .always(function () {
        actionLock = false;
      });
  });

  $(document).on(
    "click",
    ".rotate-credential, .revoke-credential",
    function () {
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
      const action = $(this).hasClass("rotate-credential")
        ? "rotate"
        : "revoke";
      if (
        !confirm(
          action === "rotate"
            ? t(
                "confirm.rotate_credential",
                "Rotate this instance's credential? It fails if the instance is unreachable.",
              )
            : t(
                "confirm.revoke_credential",
                "Revoke this instance's credential? The control plane will stop being able to reach it.",
              ),
        )
      )
        return;
      actionLock = true;
      const instance = $(this).attr("data-instance");
      credentialAction(instance, action)
        .done(function () {
          window.location.reload();
        })
        .fail(function (xhr) {
          alert(
            (xhr.responseJSON && xhr.responseJSON.message) ||
              t("alert.credential_action_failed", "The action failed."),
          );
          actionLock = false;
        });
    },
  );

  $(document).on("click", ".delete-instance", function () {
    if (isReadOnly) {
      alert(
        t(
          "alert.readonly_mode",
          "This action is not allowed in read-only mode.",
        ),
      );
      return;
    }
    if (actionLock) return; // Prevent overlapping actions
    actionLock = true; // Lock action

    const instance = $(this).attr("data-instance");
    setupDeletionModal([instance]);
    actionLock = false; // Unlock after modal setup
  });
});
