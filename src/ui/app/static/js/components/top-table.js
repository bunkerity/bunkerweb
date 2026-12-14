/* Ranked "top N" list: one line per item (name, value, a bar on a shared scale), a column head and a scale under
 * the bars; the same rows stay in the page as a visually hidden table for screen readers. A Detail dialog holds
 * the full list (the searchable, paged one of modal-table.js when the page loads it).
 *
 * Shared by /bans (bans by reason), /certificates (top issuers) and every card built with
 * components/ranked-list.html. Labels are untrusted free text, so every node is built with jQuery `.text()`,
 * never through an HTML string.
 *
 *   BWTopTable.render($container, { items, head, caption, detailLabel, onDetail, n })
 *   BWTopTable.openDetail({ title, head, caption, items, meta, closeLabel })
 *   BWTopTable.mount(cardOrId, { items, head, caption, title, meta, empty })   // a ranked-list.html card
 *   BWTopTable.scaleMax(value)                                                   // the rounded top of the scale
 *
 * `items` is [{ label, pct, count? }]; pct is a 0-100 number. When every item has a `count`, the values and the
 * scale are counts; otherwise they are the shares in %. `n` caps the rows drawn.
 */
window.BWTopTable = (function () {
  const t = (key, fallback, options) =>
    typeof window.t === "function"
      ? window.t(key, fallback, options)
      : fallback;

  // Rounds the largest value up to 1, 2, 2.5 or 5 times a power of ten, so the scale ticks read as round numbers.
  function scaleMax(value) {
    if (!(value > 0)) return 1;
    const power = Math.pow(10, Math.floor(Math.log10(value)));
    const step = [1, 2, 2.5, 5, 10].find((factor) => value / power <= factor);
    return step * power;
  }

  const useCounts = (items) =>
    items.length > 0 && items.every((item) => Number.isFinite(item.count));
  const pctOf = (item) => (Number.isFinite(item.pct) ? item.pct : 0);

  function formatter(counts) {
    return (value) => {
      const rounded = Math.round(value * 10) / 10;
      const text = window.bwChartLocale
        ? window.bwChartLocale.number(rounded)
        : rounded.toLocaleString();
      return counts ? text : `${text}%`;
    };
  }

  // The share as text: "29,7" in French. The bar width and aria-valuenow keep the plain number.
  const shown = (value) =>
    window.bwChartLocale ? window.bwChartLocale.number(value) : String(value);

  function table({ items, head, caption }) {
    const counts = useCounts(items);
    const format = formatter(counts);
    const $table = $("<table>").addClass(
      "table table-sm align-middle mb-0 bw-top-table",
    );
    $table.append($("<caption>").addClass("visually-hidden").text(caption));
    const $head = $("<tr>").append(
      $("<th>").attr("scope", "col").addClass("bw-top-rank").text("#"),
      $("<th>").attr("scope", "col").text(head.label),
    );
    if (counts)
      $head.append(
        $("<th>")
          .attr("scope", "col")
          .addClass("text-end")
          .text(head.value || t("charts.legend.value", "Value")),
      );
    $head.append(
      $("<th>").attr({ scope: "col", style: "width: 42%" }).text(head.share),
    );
    $table.append($("<thead>").append($head));
    const total = counts ? items.reduce((sum, item) => sum + item.count, 0) : 0;
    const $body = $("<tbody>");
    items.forEach((item, index) => {
      const pct = counts
        ? total
          ? Math.round((item.count / total) * 1000) / 10
          : 0
        : pctOf(item);
      const $row = $("<tr>").append(
        $("<td>")
          .addClass("bw-top-rank")
          .text(item.rank || index + 1),
        $("<td>").append($("<span>").addClass("fw-medium").text(item.label)),
      );
      if (counts)
        $row.append(
          $("<td>")
            .addClass("text-end font-monospace")
            .text(format(item.count)),
        );
      $row.append(
        $("<td>").append(
          $("<div>")
            .addClass("bw-share")
            .append(
              $("<div>")
                .addClass("bw-share-bar")
                .attr({
                  role: "progressbar",
                  "aria-valuenow": pct,
                  "aria-valuemin": 0,
                  "aria-valuemax": 100,
                })
                .append($("<i>").css("width", `${pct}%`)),
              $("<span>")
                .addClass("bw-share-pct")
                .text(`${shown(pct)}%`),
            ),
        ),
      );
      $body.append($row);
    });
    return $table.append($body);
  }

  function ranked({ items, head }) {
    const counts = useCounts(items);
    const value = counts ? (item) => item.count : pctOf;
    const format = formatter(counts);
    const max = scaleMax(Math.max(0, ...items.map(value)));
    const $rows = $("<div>").addClass("bw-rank-rows");
    items.forEach((item) => {
      const amount = value(item);
      const text = format(amount);
      const width = Math.min(
        100,
        Math.max(amount > 0 ? 0.6 : 0, (amount / max) * 100),
      );
      $rows.append(
        $("<div>")
          .addClass("bw-rank-row")
          .attr("title", `${item.label} · ${text}`)
          .append(
            $("<div>")
              .addClass("bw-rank-head")
              .append(
                $("<span>").addClass("bw-rank-name").text(item.label),
                $("<span>").addClass("bw-rank-val").text(text),
              ),
            $("<div>")
              .addClass("bw-rank-track")
              .append($("<i>").css("width", `${width.toFixed(2)}%`)),
          ),
      );
    });
    const $scale = $("<div>").addClass("bw-rank-scale");
    [0, 0.25, 0.5, 0.75, 1].forEach((step) =>
      $scale.append(
        $("<span>")
          .css("left", `${step * 100}%`)
          .text(format(step * max)),
      ),
    );
    return $("<div>")
      .addClass("bw-rank")
      .attr("aria-hidden", "true")
      .append(
        $("<div>")
          .addClass("bw-rank-colhead")
          .append(
            $("<span>").text(head.label),
            $("<span>").text(
              counts
                ? head.value || t("charts.legend.value", "Value")
                : head.share,
            ),
          ),
        $rows,
        $scale,
      );
  }

  function render($container, options) {
    const items = options.n ? options.items.slice(0, options.n) : options.items;
    const shown = { ...options, items };
    $container
      .empty()
      .append(ranked(shown), table(shown).addClass("visually-hidden"));
    if (options.onDetail) {
      $container.append(
        $("<div>")
          .addClass("d-flex justify-content-end mt-3")
          .append(
            $("<button>")
              .attr("type", "button")
              .addClass("btn btn-sm btn-outline-secondary")
              .text(options.detailLabel)
              .on("click", options.onDetail),
          ),
      );
    }
  }

  function openDetail(options) {
    if (window.BWModalTable) {
      const counts = useCounts(options.items);
      const format = formatter(counts);
      const total = counts
        ? options.items.reduce((sum, item) => sum + item.count, 0)
        : 0;
      const share = (item) => {
        const pct = counts
          ? total
            ? Math.round((item.count / total) * 1000) / 10
            : 0
          : pctOf(item);
        return $("<div>")
          .addClass("bw-share")
          .append(
            $("<div>")
              .addClass("bw-share-bar")
              .append($("<i>").css("width", `${pct}%`)),
            $("<span>")
              .addClass("bw-share-pct")
              .text(`${shown(pct)}%`),
          );
      };
      const columns = [
        {
          label: "#",
          width: "3.25rem",
          className: "bw-top-rank",
          cell: (item) => String(item.rank),
        },
        { label: options.head.label, cell: (item) => String(item.label) },
      ];
      if (counts)
        columns.push({
          label: options.head.value || t("charts.legend.value", "Value"),
          width: "8rem",
          className: "text-end font-monospace",
          cell: (item) => format(item.count),
        });
      columns.push({ label: options.head.share, width: "36%", cell: share });
      window.BWModalTable.open({
        title: options.title,
        caption: options.caption,
        meta: options.meta,
        closeLabel: options.closeLabel,
        rows: options.items.map((item, index) => ({
          ...item,
          rank: index + 1,
        })),
        search: (item) => item.label,
        columns,
      });
      return;
    }

    const id = "bw-top-detail-modal";
    $(`#${id}`).remove();
    const titleId = `${id}-title`;
    const $footer = $("<div>").addClass("modal-footer");
    if (options.meta) {
      $footer.append(
        $("<span>").addClass("me-auto small text-muted").text(options.meta),
      );
    }
    $footer.append(
      $("<button>")
        .attr({ type: "button", "data-bs-dismiss": "modal" })
        .addClass("btn btn-outline-secondary")
        .text(options.closeLabel),
    );
    const $modal = $("<div>")
      .addClass("modal")
      .addClass("fade")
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
            "modal-dialog modal-dialog-scrollable modal-dialog-centered",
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
                        "aria-label": options.closeLabel,
                      })
                      .addClass("btn-close"),
                  ),
                $("<div>").addClass("modal-body p-0").append(table(options)),
                $footer,
              ),
          ),
      );
    $("body").append($modal);
    $modal.on("hidden.bs.modal", () => $modal.remove());
    new bootstrap.Modal($modal[0]).show();
  }

  // Wires a card rendered by components/ranked-list.html: its Top N select redraws the list, its Details button
  // opens the full list. Both are hidden when they would add nothing (empty list, list shorter than the smallest N).
  function mount(card, options) {
    const $card = $(
      typeof card === "string" ? document.getElementById(card) : card,
    );
    const $body = $card.find("[data-rank-body]");
    const $pick = $card.find("[data-rank-topn]");
    const $detail = $card.find("[data-rank-detail]");
    const items = options.items || [];
    const smallest = Math.min(
      ...$pick
        .find("option")
        .map((_, option) => Number(option.value))
        .get(),
    );
    $pick.prop("hidden", items.length <= smallest);
    $detail.prop("hidden", !items.length);
    if (!items.length) {
      $body.empty().append(options.empty || "");
      return;
    }
    const draw = () =>
      render($body, { ...options, n: Number($pick.val()) || options.n || 5 });
    $pick.off("change.bwRank").on("change.bwRank", draw);
    $detail.off("click.bwRank").on("click.bwRank", () =>
      openDetail({
        ...options,
        title: options.title || options.caption,
        closeLabel: options.closeLabel || t("button.close", "Close"),
      }),
    );
    draw();
  }

  return { render, openDetail, mount, scaleMax };
})();
