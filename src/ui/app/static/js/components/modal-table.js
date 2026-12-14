/* Dialog table: a Bootstrap modal holding a searchable, paged table, shared by every dialog that lists rows
 * (the Details of a pie card or a ranked list, and any page dialog that needs the same toolbar and pager).
 *
 * Layout, top to bottom: toolbar band (count on the left, search on the right) · table · pager ("1–10 of 42" and
 * previous / next) · footer (optional meta text and the Close button).
 *
 *   BWModalTable.open({
 *     title,         // dialog title (text)
 *     caption,       // table caption for screen readers (default: title)
 *     columns,       // [{ label, className, width, cell(row) -> string | Node }]; a string is set as text, never as HTML
 *     rows,          // any array; `cell` reads each row
 *     search,        // row -> the text the search box matches (default: the string cells joined)
 *     placeholder,   // search placeholder
 *     size,          // rows per page (default 10)
 *     meta,          // text on the left of the footer, e.g. "128 active bans"
 *     closeLabel,    // Close button label
 *   }) -> { modal, setRows(rows) }
 *
 *   BWModalTable.slice(rows, { query, page, size, search }) -> { rows, total, page, pages, from, to }
 */
window.BWModalTable = (function () {
  const t = (key, fallback, options) =>
    typeof window.t === "function"
      ? window.t(key, fallback, options)
      : fallback;

  function slice(
    rows,
    { query = "", page = 0, size = 10, search = String } = {},
  ) {
    const needle = String(query).trim().toLowerCase();
    const matched = needle
      ? rows.filter((row) => String(search(row)).toLowerCase().includes(needle))
      : rows;
    const total = matched.length;
    const pages = Math.max(1, Math.ceil(total / size));
    const current = Math.min(Math.max(0, page), pages - 1);
    const from = current * size;
    return {
      rows: matched.slice(from, from + size),
      total,
      page: current,
      pages,
      from,
      to: Math.min(total, from + size),
    };
  }

  function fill($cell, value) {
    if (value instanceof Node || value instanceof $) $cell.append(value);
    else $cell.text(value == null ? "" : value);
    return $cell;
  }

  function open(options) {
    const id = "bw-modal-table";
    $(`#${id}`).remove();
    const columns = options.columns || [];
    const size = options.size || 10;
    const search =
      options.search ||
      ((row) =>
        columns
          .map((column) => column.cell(row))
          .filter((value) => typeof value === "string")
          .join(" "));
    const state = { rows: options.rows || [], query: "", page: 0 };

    const $count = $("<span>")
      .addClass("bw-mt-count")
      .attr("aria-live", "polite");
    const placeholder =
      options.placeholder || t("charts.modal.search", "Search…");
    const $search = $("<input>")
      .addClass("form-control form-control-sm")
      .attr({
        type: "search",
        placeholder,
        "aria-label": placeholder.replace(/…$/, ""),
      });
    const $toolbar = $("<div>")
      .addClass("bw-mt-toolbar")
      .append(
        $count,
        $("<div>")
          .addClass("bw-mt-search")
          .append(
            $("<i>").addClass("bx bx-search").attr("aria-hidden", "true"),
            $search,
          ),
      );

    const $table = $("<table>").addClass(
      "table table-sm align-middle mb-0 bw-mt-table",
    );
    $table.append(
      $("<caption>")
        .addClass("visually-hidden")
        .text(options.caption || options.title),
    );
    const $headRow = $("<tr>");
    columns.forEach((column) => {
      const $th = $("<th>")
        .attr("scope", "col")
        .addClass(column.className || "")
        .text(column.label);
      if (column.width) $th.css("width", column.width);
      $headRow.append($th);
    });
    const $body = $("<tbody>");
    $table.append($("<thead>").append($headRow), $body);

    const $range = $("<span>").addClass("bw-mt-range");
    const pagerButton = (icon, label, step) =>
      $("<button>")
        .attr({ type: "button", "aria-label": label, title: label })
        .addClass("btn btn-sm btn-outline-secondary bw-mt-step")
        .append($("<i>").addClass(`bx ${icon}`).attr("aria-hidden", "true"))
        .on("click", () => {
          state.page += step;
          draw();
        });
    const $prev = pagerButton(
      "bx-chevron-left",
      t("charts.pager.previous", "Previous page"),
      -1,
    );
    const $next = pagerButton(
      "bx-chevron-right",
      t("charts.pager.next", "Next page"),
      1,
    );
    const $pager = $("<div>")
      .addClass("bw-mt-pager")
      .append($range, $("<div>").addClass("d-flex gap-1").append($prev, $next));

    function draw() {
      const view = slice(state.rows, {
        query: state.query,
        page: state.page,
        size,
        search,
      });
      state.page = view.page;
      $body.empty();
      if (!view.total) {
        $body.append(
          $("<tr>").append(
            $("<td>")
              .attr("colspan", columns.length || 1)
              .addClass("text-center text-muted py-4")
              .text(t("charts.modal.no_match", "No matching rows")),
          ),
        );
      }
      view.rows.forEach((row) => {
        const $row = $("<tr>");
        columns.forEach((column) =>
          $row.append(
            fill($("<td>").addClass(column.className || ""), column.cell(row)),
          ),
        );
        $body.append($row);
      });
      $count.text(
        t("charts.modal.count", `${view.total} items`, { count: view.total }),
      );
      $range.text(
        t(
          "charts.pager.range",
          `${view.from + 1}–${view.to} of ${view.total}`,
          {
            from: view.from + 1,
            to: view.to,
            total: view.total,
          },
        ),
      );
      $pager.prop("hidden", view.total <= size);
      $prev.prop("disabled", view.page === 0);
      $next.prop("disabled", view.page >= view.pages - 1);
    }

    $search.on("input", () => {
      state.query = $search.val();
      state.page = 0;
      draw();
    });

    const titleId = `${id}-title`;
    const closeLabel = options.closeLabel || t("button.close", "Close");
    const $footer = $("<div>").addClass("modal-footer");
    if (options.meta)
      $footer.append(
        $("<span>").addClass("me-auto small text-muted").text(options.meta),
      );
    $footer.append(
      $("<button>")
        .attr({ type: "button", "data-bs-dismiss": "modal" })
        .addClass("btn btn-outline-secondary")
        .text(closeLabel),
    );
    const $modal = $("<div>")
      .addClass("modal fade bw-mt-modal")
      .attr({
        id,
        tabindex: -1,
        role: "dialog",
        "aria-labelledby": titleId,
        "aria-hidden": "true",
      })
      .append(
        $("<div>")
          .addClass(
            "modal-dialog modal-lg modal-dialog-centered modal-dialog-scrollable",
          )
          .append(
            $("<div>")
              .addClass("modal-content")
              .append(
                $("<div>")
                  .addClass("modal-header")
                  .append(
                    $("<h5>")
                      .addClass("modal-title")
                      .attr("id", titleId)
                      .text(options.title),
                    $("<button>")
                      .attr({
                        type: "button",
                        "data-bs-dismiss": "modal",
                        "aria-label": closeLabel,
                      })
                      .addClass("btn-close"),
                  ),
                $toolbar,
                $("<div>").addClass("modal-body bw-mt-body").append($table),
                $pager,
                $footer,
              ),
          ),
      );

    draw();
    $("body").append($modal);
    $modal.on("hidden.bs.modal", () => $modal.remove());
    new bootstrap.Modal($modal[0]).show();
    return {
      modal: $modal[0],
      setRows(rows) {
        state.rows = rows || [];
        draw();
      },
    };
  }

  return { open, slice };
})();
