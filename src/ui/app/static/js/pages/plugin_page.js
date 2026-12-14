(async function waitForDependencies() {
  // Wait for jQuery
  while (typeof jQuery === "undefined") {
    await new Promise((resolve) => setTimeout(resolve, 100));
  }

  // Wait for $ to be available (in case of jQuery.noConflict())
  while (typeof $ === "undefined") {
    await new Promise((resolve) => setTimeout(resolve, 100));
  }

  // Wait for DataTable to be available
  while (typeof $.fn.DataTable === "undefined") {
    await new Promise((resolve) => setTimeout(resolve, 100));
  }

  $(document).ready(function () {
    const t =
      typeof i18next !== "undefined"
        ? i18next.t
        : (key, fallback) => fallback || key;
    const baseFlagsUrl = $("#base_flags_url").val()
      ? $("#base_flags_url").val().trim()
      : "";

    // Secret fields (e.g. the BunkerNet instance ID) are masked by default to
    // avoid leaking them in screenshots; the eye button toggles visibility.
    // Delegated so it works even when the card is rendered after ready fires.
    $(document).on("click", ".secret-toggle", function () {
      const $field = $(this).closest("div").find(".secret-field");
      const $icon = $(this).find("i");
      if ($field.data("revealed")) {
        $field.text("••••••••••••");
        $icon.removeClass("bx-hide").addClass("bx-show");
        $field.data("revealed", false);
      } else {
        // attr() (not data()) so the raw string is used verbatim -- data()
        // would coerce a numeric/JSON-like id into a number/object.
        $field.text($field.attr("data-secret"));
        $icon.removeClass("bx-show").addClass("bx-hide");
        $field.data("revealed", true);
      }
    });

    $(".date-field").each(function () {
      const $cell = $(this);
      const isoAttr = $cell.data("date-iso");
      const isoDateStr =
        typeof isoAttr !== "undefined" &&
        isoAttr !== null &&
        String(isoAttr).trim() !== ""
          ? String(isoAttr).trim()
          : $cell.text().trim();

      if (!isoDateStr || isoDateStr === "N/A") return;

      const date = new Date(isoDateStr);

      if (!Number.isNaN(date)) {
        $cell.text(
          date.toLocaleString(document.documentElement.lang || undefined),
        );
      } else {
        console.error(`Invalid date string: ${isoDateStr}`);
      }
    });

    // Two-column tops (label, count) render as ranked lists (components/ranked-list.html): the JSON
    // next to each card feeds BWTopTable.mount, and an empty top shows the shared empty state.
    const capitalize = (s) => {
      const text = String(s || "").replace(/_/g, " ");
      return text.charAt(0).toUpperCase() + text.slice(1);
    };
    // The heading of a ranked list's column: `plugin.page.column.<id>` in the catalog, else the id.
    const columnLabel = (id) =>
      t(
        `plugin.page.column.${String(id || "")
          .trim()
          .toLowerCase()
          .replace(/\s+/g, "_")}`,
        capitalize(id),
      );
    const emptyText = (key) => {
      if (/_ips?(_|$)/.test(key))
        return t(
          "plugin.page.empty.top_ips",
          "Addresses appear here once requests from them are blocked.",
        );
      if (/_(country|countries)(_|$)/.test(key))
        return t(
          "plugin.page.empty.top_countries",
          "Countries appear here once requests from them are blocked.",
        );
      if (/_urls?(_|$)/.test(key))
        return t(
          "plugin.page.empty.top_urls",
          "Paths appear here once requests to them are blocked.",
        );
      return t(
        "states.empty.items",
        "Items appear here as soon as BunkerWeb records them.",
      );
    };
    $("[data-rank-card]").each(function () {
      const card = document.getElementById(this.dataset.rankCard);
      if (!card || typeof BWTopTable === "undefined") return;
      let data = {};
      try {
        data = JSON.parse(this.textContent || "{}") || {};
      } catch (e) {
        data = {};
      }
      const labelKey = this.dataset.rankLabel;
      const valueKey = this.dataset.rankValue;
      const labels = (labelKey && data[labelKey]) || [];
      const values = (valueKey && data[valueKey]) || [];
      const counts = labels.map((_, i) => Number(values[i]) || 0);
      const total = counts.reduce((sum, n) => sum + n, 0);
      const items = labels.map((label, i) => ({
        label: String(label),
        count: counts[i],
        pct: total ? (counts[i] / total) * 100 : 0,
      }));
      const title = this.dataset.rankTitle || "";
      BWTopTable.mount(card, {
        items,
        head: {
          label: columnLabel(labelKey),
          share: t("tables.top.share", "Share"),
          value: columnLabel(valueKey),
        },
        caption: title,
        title,
      });
      const body = card.querySelector("[data-rank-body]");
      if (body && typeof BWEmptyState !== "undefined")
        BWEmptyState.render(body, items, {
          kind: "items",
          icon: "bx-bar-chart-alt-2",
          title: t("states.nothing_recorded", "Nothing recorded yet"),
          message: emptyText(this.dataset.rankKey || ""),
        });
    });

    $("table[data-table-key]").each(function () {
      const $table = $(this);
      const tableKey = ($table.data("table-key") || "").toString();
      const normalizedTableKey = tableKey.toLowerCase();
      const tableId = this.id;
      let tableLength = parseInt($(`#${tableId}-length`).val().trim(), 10);
      if (Number.isNaN(tableLength)) {
        tableLength = 0;
      }

      var tableOrder;
      const $tableOrder = $(`#${tableId}-order`);
      if ($tableOrder.length) {
        tableOrder = JSON.parse($tableOrder.text().trim());
      } else {
        tableOrder = { column: 0, dir: "desc" };
      }

      var tableTypes;
      const $tableTypes = $(`#${tableId}-types`);
      if ($tableTypes.length) {
        tableTypes = JSON.parse($tableTypes.text().trim());
      }

      const layout = {
        top1: {},
        topStart: {},
        topEnd: {},
        bottomStart: {},
        bottomEnd: {},
      };

      if (tableLength > 10) {
        const menu = [10, 25, 50, 100];
        if (tableLength > 100) menu.push(500);
        if (tableLength > 500) menu.push(1000);
        layout.topStart.pageLength = {
          menu: menu,
        };
        layout.bottomEnd.paging = true;
      }

      const columnDefs = [];
      const columnCount = $table.find("thead th").length;
      if (tableTypes) {
        Object.entries(tableTypes).forEach(([column, type]) => {
          columnDefs.push({
            type: type,
            targets: parseInt(column),
          });
        });
      }

      const columnNameToIndex = {};
      $table.find("thead th").each(function (index) {
        // `data-column` is the raw id; the visible text may be translated.
        const headerText = ($(this).attr("data-column") || $(this).text())
          .trim()
          .toLowerCase()
          .replace(/\s+/g, "_");
        columnNameToIndex[headerText] = index;
      });

      const isHistoryTable =
        normalizedTableKey === "list_bad_behavior_history" ||
        tableId.includes("list-bad-behavior-history");
      let searchPaneColumns = [];
      if (isHistoryTable) {
        const paneTargets = [];
        const paneDefs = [
          {
            matchKeys: ["date"],
            headerKey: "searchpane.date",
            fallback: "Date",
          },
          {
            matchKeys: ["ip", "ip_address"],
            headerKey: "searchpane.ip_address",
            fallback: "IP Address",
          },
          {
            matchKeys: ["country"],
            headerKey: "searchpane.country",
            fallback: "Country",
          },
          {
            matchKeys: ["server_name", "server"],
            headerKey: "searchpane.server_name",
            fallback: "Server",
          },
          {
            matchKeys: ["method"],
            headerKey: "searchpane.method",
            fallback: "Method",
          },
          {
            matchKeys: ["url"],
            headerKey: "searchpane.url",
            fallback: "URL",
          },
          {
            matchKeys: ["status", "status_code"],
            headerKey: "searchpane.status_code",
            fallback: "Status Code",
          },
          {
            matchKeys: ["security_mode"],
            headerKey: "searchpane.security_mode",
            fallback: "Security Mode",
          },
          {
            matchKeys: ["ban_scope"],
            headerKey: "searchpane.ban_scope",
            fallback: "Ban Scope",
          },
        ];

        paneDefs.forEach(({ matchKeys, headerKey, fallback }) => {
          const targetIndex = matchKeys
            .map((key) => columnNameToIndex[key])
            .find((value) => value !== undefined);
          if (targetIndex !== undefined && targetIndex < columnCount) {
            paneTargets.push(targetIndex);
            const columnDef = {
              searchPanes: {
                show: true,
                header: t(headerKey, fallback),
                combiner: "or",
              },
              targets: targetIndex,
            };

            if (headerKey === "searchpane.country") {
              // The shared helper draws the flag, the ISO-code chip and the name; the Profile preference
              // (`data-cc-style` on <html>) decides which of the first two shows.
              columnDef.render = function (data, type) {
                const rawValue = (data || "").toString().trim();
                if (type !== "display")
                  return BWCountryFlag.isNA(rawValue) ? "N/A" : rawValue;
                return BWCountryFlag.html(rawValue, { flagBase: baseFlagsUrl });
              };
            }

            columnDefs.push(columnDef);
          }
        });

        searchPaneColumns = paneTargets;
        layout.top1.searchPanes = {
          viewTotal: true,
          cascadePanes: true,
          collapse: false,
          columns: searchPaneColumns,
        };
        layout.topEnd = layout.topEnd || {};
        layout.topEnd.search = true;
        const hasToggleButton =
          layout.topEnd.buttons &&
          layout.topEnd.buttons.some((btn) => btn.extend === "toggle_filters");
        if (!hasToggleButton) {
          layout.topEnd.buttons = [
            ...(layout.topEnd.buttons || []),
            {
              extend: "toggle_filters",
              className: "btn btn-sm btn-outline-primary toggle-filters",
            },
          ];
        }
        layout.bottomStart = layout.bottomStart || {};
        layout.bottomStart.info = true;
      }

      initializeDataTable({
        tableSelector: this,
        tableName: tableKey || tableId,
        columnVisibilityCondition: (column) => false, // Ignore all columns
        dataTableOptions: {
          columnDefs: columnDefs,
          autoFill: false,
          responsive: true,
          layout: layout,
          order: [[parseInt(tableOrder.column), tableOrder.dir]],
          searchPanes:
            searchPaneColumns.length > 0
              ? {
                  cascadePanes: true,
                  viewTotal: true,
                  collapse: false,
                  columns: searchPaneColumns,
                }
              : undefined,
        },
      });

      $table.removeClass("d-none");
    });

    $(".dt-type-numeric").removeClass("dt-type-numeric");
  });
})();
