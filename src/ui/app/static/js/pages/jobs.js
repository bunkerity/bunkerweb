$(document).ready(function () {
  // Ensure i18next is loaded before using it
  const t =
    typeof i18next !== "undefined"
      ? i18next.t
      : (key, fallback) => fallback || key; // Fallback
  // The resolved BCP-47 tag the server renders in <html lang>: weekday names and dates follow the
  // UI language, not the browser's (the same source as chart-locale.js).
  const pageLanguage = document.documentElement.lang || undefined;

  let actionLock = false;
  const jobNumber = parseInt($("#job_number").val());
  const isReadOnly = $("#is-read-only").val().trim() === "True";

  const layout = {
    top1: {
      searchPanes: {
        viewTotal: true,
        cascadePanes: true,
        collapse: false,
        columns: [3, 4, 5, 6, 7],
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

  if (jobNumber > 10) {
    const menu = [10, 25, 50, 100];
    if (jobNumber > 100) menu.push(500);
    if (jobNumber > 500) menu.push(1000);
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
      text: `<span class="tf-icons bx bx-columns bx-18px me-2"></span><span class="d-none d-md-inline" data-i18n="button.columns">${t(
        "button.columns",
        "Columns",
      )}</span>`,
      className: "btn btn-sm btn-outline-primary",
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
      text: `<span class="tf-icons bx bx-reset bx-18px me-md-2"></span><span class="d-none d-md-inline" data-i18n="button.reset_columns">${t(
        "button.reset_columns",
        "Reset columns",
      )}</span>`,
      className: "btn btn-sm btn-outline-primary",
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
          filename: "bw_jobs",
          exportOptions: {
            modifier: {
              search: "none",
            },
            columns: ":not(:nth-child(-n+2)):not(:last-child)",
          },
        },
        {
          extend: "excel",
          text: `<span class="tf-icons bx bx-table bx-18px me-2"></span>Excel`,
          filename: "bw_jobs",
          exportOptions: {
            modifier: {
              search: "none",
            },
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
          extend: "run_jobs",
        },
      ],
    },
  ];

  const getSelectedJobs = () => {
    const jobs = [];
    if (!$.fn.dataTable.isDataTable("#jobs")) return jobs;
    $("#jobs")
      .DataTable()
      .rows({ selected: true })
      .nodes()
      .to$()
      .each(function () {
        const $this = $(this);
        const name = $this.find("td:eq(1)").text().trim();
        const plugin = $this.find("td:eq(2)").text().trim();
        jobs.push({ name: name, plugin: plugin });
      });
    return jobs;
  };

  const executeForm = (jobs) => {
    const form = $("<form>", {
      method: "POST",
      action: `${window.location.pathname}/run`,
      class: "visually-hidden",
    });

    // Add CSRF token and jobs as hidden inputs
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
        name: "jobs",
        value: JSON.stringify(jobs),
      }),
    );

    // Append the form to the body and submit it
    form.appendTo("body").submit();
  };

  // Duration is derived from the stored start and end, before the cells are turned into local
  // date strings. Intl formats the unit, so there is no English suffix to translate.
  const formatDuration = (milliseconds) => {
    const seconds = milliseconds / 1000;
    const minutes = seconds >= 60;
    return new Intl.NumberFormat(undefined, {
      style: "unit",
      unit: minutes ? "minute" : "second",
      unitDisplay: "narrow",
      maximumFractionDigits: 1,
    }).format(minutes ? seconds / 60 : seconds);
  };
  $(".history-start-date").each(function () {
    const start = new Date($(this).text().trim());
    const end = new Date($(this).siblings(".history-end-date").text().trim());
    const cell = $(this).siblings(".history-duration");
    if (!isNaN(start) && !isNaN(end) && end >= start) {
      cell.text(formatDuration(end - start));
    }
  });

  $(".history-start-date, .history-end-date").each(function () {
    const isoDateStr = $(this).text().trim();

    // Parse the ISO format date string
    const date = new Date(isoDateStr);

    // Check if the date is valid
    if (!isNaN(date)) {
      // Convert to local date and time string
      const localDateStr = date.toLocaleString(pageLanguage);

      // Update the text content with the local date string
      $(this).text(localDateStr);
    } else {
      // Handle invalid date
      console.error(`Invalid date string: ${isoDateStr}`);
      $(this).text(t("validation.invalid_date", "Invalid date"));
    }
  });

  $.fn.dataTable.ext.buttons.run_jobs = {
    text: `<span class="tf-icons bx bx-play bx-18px me-2"></span><span data-i18n="button.run_selected_jobs">${t(
      "button.run_selected_jobs",
      "Run selected jobs",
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
      if (actionLock) {
        return;
      }
      actionLock = true;
      $(".dt-button-background").click();

      const jobs = getSelectedJobs();
      if (jobs.length === 0) {
        actionLock = false;
        return;
      }

      confirmRun(jobs);

      actionLock = false;
    },
  };

  // Every run, from a row or from the selection, is confirmed first: it starts real work on the scheduler.
  let pendingRun = [];
  const confirmRun = (jobs) => {
    pendingRun = jobs;
    const $list = $("#run-jobs-list").empty();
    jobs.forEach((job) =>
      $list.append($("<li>").text(`${job.name} · ${job.plugin}`)),
    );
    bootstrap.Modal.getOrCreateInstance($("#modal-run-jobs")[0]).show();
  };
  $("#run-jobs-confirm").on("click", function () {
    if (!pendingRun.length) return;
    $(this).prop("disabled", true);
    executeForm(pendingRun);
  });

  // Failures card: failed runs of the stored history, per local day, over the last 7 days.
  const failedRuns = (() => {
    try {
      return JSON.parse($("#jobs-failed-runs-data").text() || "[]");
    } catch (e) {
      return [];
    }
  })();
  const dayKey = (d) => `${d.getFullYear()}-${d.getMonth()}-${d.getDate()}`;
  const $bars = $("#jobs-failures-bars");
  if ($bars.length) {
    const days = [];
    const today = new Date();
    for (let i = 6; i >= 0; i--) {
      const d = new Date(
        today.getFullYear(),
        today.getMonth(),
        today.getDate() - i,
      );
      days.push({ key: dayKey(d), date: d, count: 0 });
    }
    failedRuns.forEach((run) => {
      const d = new Date(run.start);
      if (isNaN(d)) return;
      const day = days.find((x) => x.key === dayKey(d));
      if (day) day.count += 1;
    });
    const max = Math.max(1, ...days.map((d) => d.count));
    const fmt = new Intl.DateTimeFormat(pageLanguage, { weekday: "short" });
    days.forEach((day) => {
      const $col = $("<div>")
        .addClass("ops-bar-col")
        .attr(
          "title",
          `${day.date.toLocaleDateString(pageLanguage)}: ${day.count}`,
        );
      $col.append(
        $("<span>").addClass("ops-bar-val").text(day.count),
        $("<span>")
          .addClass("ops-bar-track")
          .append(
            $("<span>")
              .addClass("ops-bar-fill")
              .css("height", `${(day.count / max) * 100}%`),
          ),
        $("<span>").addClass("ops-bar-day").text(fmt.format(day.date)),
      );
      $bars.append($col);
    });
  }
  $("#jobs-failures-details").on("click", function () {
    if (!window.BWModalTable) return;
    const when = (v) => {
      const d = new Date(v);
      return isNaN(d) ? String(v || "") : d.toLocaleString(pageLanguage);
    };
    const duration = (r) => {
      const s = new Date(r.start);
      const e = new Date(r.end);
      return !isNaN(s) && !isNaN(e) && e >= s ? formatDuration(e - s) : "—";
    };
    BWModalTable.open({
      title: t("jobs.card.failures_details", "Failed runs"),
      rows: failedRuns
        .slice()
        .sort((a, b) => new Date(b.start) - new Date(a.start)),
      search: (r) => `${r.job} ${r.plugin} ${r.error}`,
      columns: [
        {
          label: t("job.history.start_date", "Start date"),
          cell: (r) => when(r.start),
        },
        { label: t("table.header.name", "Name"), cell: (r) => r.job },
        { label: t("table.header.plugin", "Plugin"), cell: (r) => r.plugin },
        { label: t("job.history.error", "Error"), cell: (r) => r.error },
        { label: t("job.history.duration", "Duration"), cell: duration },
      ],
    });
  });

  const jobs_config = {
    tableSelector: "#jobs",
    tableName: "jobs",
    columnVisibilityCondition: (column) => column > 2 && column < 8,
    dataTableOptions: {
      columnDefs: [
        {
          orderable: false,
          className: "dtr-control",
          targets: 0,
        },
        {
          orderable: false,
          render: DataTable.render.select(),
          targets: 1,
        },
        {
          orderable: false,
          targets: -1,
        },
        {
          // The chip is display-only: filtering, sorting and the pane keep the plain plugin id.
          render: (data, type) =>
            type === "display"
              ? `<span class="tag-chip plugin-chip"><i class="bx bx-plug" aria-hidden="true"></i>${$("<div>").text(data).html()}</span>`
              : data,
          searchPanes: {
            show: true,
            header: t("searchpane.plugin", "Plugin"),
            combiner: "or",
          },
          targets: 3,
        },
        {
          searchPanes: {
            show: true,
            header: t("searchpane.interval", "Interval"),
            options: [
              {
                label: `<span data-i18n="interval.day">${t(
                  "interval.day",
                  "Every day",
                )}</span>`,
                value: (rowData) => rowData[4].includes('data-value="day"'),
              },
              {
                label: `<span data-i18n="interval.hour">${t(
                  "interval.hour",
                  "Every hour",
                )}</span>`,
                value: (rowData) => rowData[4].includes('data-value="hour"'),
              },
              {
                label: `<span data-i18n="interval.week">${t(
                  "interval.week",
                  "Every week",
                )}</span>`,
                value: (rowData) => rowData[4].includes('data-value="week"'),
              },
              {
                label: `<span data-i18n="interval.minute">${t(
                  "interval.minute",
                  "Every minute",
                )}</span>`,
                value: (rowData) => rowData[4].includes('data-value="minute"'),
              },
              {
                label: `<span data-i18n="interval.once">${t(
                  "interval.once",
                  "Once",
                )}</span>`,
                value: (rowData) => rowData[4].includes('data-value="once"'),
              },
            ],
            combiner: "or",
            orderable: false,
          },
          targets: 4,
        },
        {
          searchPanes: {
            show: true,
            header: t("searchpane.reload", "Reload"),
            options: [
              {
                label: `<i class=\"bx bx-xs bx-minus text-secondary\"></i>&nbsp;<span data-i18n="status.no">${t(
                  "status.no",
                  "No",
                )}</span>`,
                value: (rowData) => rowData[5].includes("bx-minus"),
              },
              {
                label: `<i class=\"bx bx-xs bx-check text-success\"></i>&nbsp;<span data-i18n="status.yes">${t(
                  "status.yes",
                  "Yes",
                )}</span>`,
                value: (rowData) => rowData[5].includes("bx-check"),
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
            header: t("searchpane.async", "Async"),
            options: [
              {
                label: `<i class=\"bx bx-xs bx-minus text-secondary\"></i>&nbsp;<span data-i18n="status.no">${t(
                  "status.no",
                  "No",
                )}</span>`,
                value: (rowData) => rowData[6].includes("bx-minus"),
              },
              {
                label: `<i class=\"bx bx-xs bx-check text-success\"></i>&nbsp;<span data-i18n="status.yes">${t(
                  "status.yes",
                  "Yes",
                )}</span>`,
                value: (rowData) => rowData[6].includes("bx-check"),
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
            header: t("searchpane.last_run", "Last run state"),
            options: [
              {
                label: `<i class=\"bx bx-xs bx-x text-danger\"></i>&nbsp;<span data-i18n="status.failed">${t(
                  "status.failed",
                  "Failed",
                )}</span>`,
                value: (rowData) => rowData[7].includes("bx-x"),
              },
              {
                label: `<i class=\"bx bx-xs bx-check text-success\"></i>&nbsp;<span data-i18n="status.success">${t(
                  "status.success",
                  "Success",
                )}</span>`,
                value: (rowData) => rowData[7].includes("bx-check"),
              },
              {
                label: `<i class=\"bx bx-xs bx-time text-warning\"></i>&nbsp;<span data-i18n="status.deferred">${t(
                  "status.deferred",
                  "Deferred",
                )}</span>`,
                value: (rowData) => rowData[7].includes("bx-time"),
              },
            ],
            combiner: "or",
            orderable: false,
          },
          targets: 7,
        },
      ],
      order: [[3, "asc"]],
      autoFill: false,
      responsive: true,
      select: {
        style: "multi+shift",
        selector: "td:nth-child(2)",
        headerCheckbox: "select-page",
      },
      layout: layout,
      initComplete: function (settings, json) {
        $("#jobs_wrapper .btn-secondary").removeClass("btn-secondary");
      },
    },
  };

  initializeDataTable(jobs_config);
  $(document).on("click", ".show-history", function () {
    const historyModal = $("#modal-job-history");
    const job = $(this).attr("data-job");
    const plugin = $(this).attr("data-plugin");

    const history = $(
      document.getElementById(`job-${job}-${plugin}-history`),
    ).clone();
    const historyCount = history.find("ul").length - 1;
    historyModal
      .find(".modal-title")
      .html(
        `${t("modal.title.job_history", "Last 10 Job's executions")}<br>` +
          `${t(
            "modal.title.job_history_count",
            "Last{{count}} execution(s) of Job",
            { count: historyCount > 1 ? " " + historyCount : "" },
          )} <span class="fw-bold fst-italic">${$("<div>").text(job).html()}</span> ${t(
            "modal.title.from_plugin",
            "from plugin",
          )} <span class="fw-bold fst-italic">${$("<div>").text(plugin).html()}</span>`,
      );
    history.removeClass("visually-hidden");
    historyModal.find(".modal-body").html(history);

    const modal = new bootstrap.Modal(historyModal);
    modal.show();
  });

  $(document).on("click", ".run-job", function () {
    if (isReadOnly) {
      alert(
        t(
          "alert.readonly_mode",
          "This action is not allowed in read-only mode.",
        ),
      );
      return;
    }
    const job = {
      name: $(this).attr("data-job"),
      plugin: $(this).attr("data-plugin"),
    };
    confirmRun([job]);
  });
});
