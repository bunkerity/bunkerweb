/* Pie card: a donut with a light legend under it (a head row, then one line per slice), at most `max` named slices
 * then "others", and a Details dialog with the whole list whenever "others" shows. Draws into the mount point that
 * components/chart-donut.html renders with `pie=true`; needs ApexCharts, and modal-table.js for Details.
 *
 *   BWPieCard.mount("bans-pie-reason", {
 *     labels, series,   // parallel arrays; a label "other" / "others" is folded into the "others" slice
 *     title,            // dialog title and legend caption
 *     head,             // what the keys are ("Reason"); legend head row and dialog column
 *     valueHead,        // what the values are (default "Value")
 *     unit,             // "%" when the series are already shares; otherwise counts
 *     max,              // named slices before "others" (default 5)
 *     center,           // optional { value, label } written inside the ring
 *     meta,             // optional dialog footer text
 *   })
 *   BWPieCard.aggregate(labels, series, max) -> { labels, series, slots, others }
 *
 * Labels are untrusted (IPs, ban reasons, user agents): the legend and the dialog are built with textContent and the
 * ApexCharts tooltip is replaced by one that escapes. Slice colours are the `--bw-donut-*` tokens of charts.css.
 */
window.BWPieCard = (function () {
  const t = (key, fallback, options) =>
    typeof window.t === "function"
      ? window.t(key, fallback, options)
      : fallback;
  // Order the ramp is used in: navy first, the warm tones last (they read as alerts).
  const RAMP = [9, 7, 6, 5, 3, 8, 4, 2, 1];
  const OTHERS = 10;
  const charts = new Set();

  function aggregate(labels, series, max = 5) {
    const named = [];
    let rest = 0;
    let folded = false;
    labels.forEach((label, index) => {
      const value = Number(series[index]) || 0;
      if (/^others?$/i.test(String(label).trim())) {
        rest += value;
        folded = true;
      } else named.push([label, value]);
    });
    named.sort((a, b) => b[1] - a[1]);
    const top = named.slice(0, max);
    named.slice(max).forEach(([, value]) => (rest += value));
    const others = folded || named.length > max;
    const out = {
      labels: top.map(([label]) => label),
      series: top.map(([, value]) => value),
      slots: top.map((_, index) => RAMP[index % RAMP.length]),
      others,
    };
    if (others) {
      out.labels.push(t("charts.others", "others"));
      out.series.push(Math.round(rest * 100) / 100);
      out.slots.push(OTHERS);
    }
    return out;
  }

  const cssVar = (name, fallback) =>
    getComputedStyle(document.documentElement).getPropertyValue(name).trim() ||
    fallback;
  const colorsOf = (slots) =>
    slots.map((slot) => cssVar(`--bw-donut-${slot}`, "#8a96a3"));
  const surface = () => cssVar("--bw-bg-card", "#fff");

  function formatter(unit) {
    const number = (value) =>
      window.bwChartLocale
        ? window.bwChartLocale.number(value)
        : Number(value).toLocaleString();
    return (value) => (unit === "%" ? `${number(value)}%` : number(value));
  }

  function legend(o, A, format) {
    const table = document.createElement("table");
    table.className = "bw-pie-legend";
    table.createCaption().textContent = o.title || "";
    const headRow = table.createTHead().insertRow();
    const heads = [
      o.head || t("charts.legend.item", "Item"),
      o.valueHead || t("charts.legend.value", "Value"),
    ];
    // The legend runs in two pairs of columns: the second pair repeats the head, hidden from screen readers.
    [...heads, ...heads].forEach((text, index) => {
      const th = document.createElement("th");
      th.textContent = text;
      if (index < 2) th.scope = "col";
      else th.setAttribute("aria-hidden", "true");
      headRow.appendChild(th);
    });
    const body = table.createTBody();
    A.labels.forEach((label, index) => {
      const row = body.insertRow();
      row.style.setProperty("--sw", `var(--bw-donut-${A.slots[index]})`);
      const name = document.createElement("th");
      name.scope = "row";
      name.textContent = label;
      name.title = label;
      row.appendChild(name);
      row.insertCell().textContent = format(A.series[index]);
    });
    return table;
  }

  function openDetail(o, format) {
    if (!window.BWModalTable) return;
    const total = o.series.reduce(
      (sum, value) => sum + (Number(value) || 0),
      0,
    );
    const rows = o.labels
      .map((label, index) => ({ label, value: Number(o.series[index]) || 0 }))
      .sort((a, b) => b.value - a.value)
      .map((row, index) => ({ ...row, rank: index + 1 }));
    const share = (row) => {
      const pct = total ? (row.value / total) * 100 : 0;
      const pctText = window.bwChartLocale
        ? window.bwChartLocale.fixed(pct)
        : pct.toFixed(1);
      const bar = $("<span>")
        .addClass("bw-share-bar")
        .append($("<i>").css("width", `${pct.toFixed(1)}%`));
      return $("<span>")
        .addClass("bw-share")
        .append(bar, $("<span>").addClass("bw-share-pct").text(`${pctText}%`));
    };
    window.BWModalTable.open({
      title: o.title,
      meta: o.meta,
      rows,
      search: (row) => row.label,
      columns: [
        {
          label: "#",
          width: "3.25rem",
          className: "bw-mt-rank",
          cell: (row) => String(row.rank),
        },
        {
          label: o.head || t("charts.legend.item", "Item"),
          cell: (row) => String(row.label),
        },
        {
          label: o.valueHead || t("charts.legend.value", "Value"),
          className: "text-end font-monospace",
          width: "8rem",
          cell: (row) => format(row.value),
        },
        { label: t("tables.top.share", "Share"), width: "36%", cell: share },
      ],
    });
  }

  function draw(host, o) {
    const card = host.closest(".card");
    const A = aggregate(o.labels || [], o.series || [], o.max ?? 5);
    const format = formatter(o.unit);
    const well = host.closest(".bw-pie-well") || host.parentElement;
    well
      .querySelectorAll(".bw-pie-legend, .bw-pie-center")
      .forEach((node) => node.remove());

    if (o.center) {
      const center = document.createElement("div");
      center.className = "bw-pie-center";
      center.setAttribute("aria-hidden", "true");
      center.textContent = o.center.value;
      const small = document.createElement("small");
      small.textContent = o.center.label || "";
      center.appendChild(small);
      host.after(center);
    }
    well.appendChild(legend(o, A, format));

    const detail =
      card && card.querySelector(`[data-pie-detail="${CSS.escape(host.id)}"]`);
    if (detail) {
      detail.hidden = !A.others || !window.BWModalTable;
      detail.onclick = () => openDetail(o, format);
    }

    if (!window.ApexCharts || !A.series.length) return;
    const escape = (text) => $("<span>").text(text).html();
    const chart = new ApexCharts(host, {
      chart: {
        type: "donut",
        height: 240,
        animations: {
          enabled: !(
            window.bwPrefersReducedMotion && window.bwPrefersReducedMotion()
          ),
        },
      },
      series: A.series,
      labels: A.labels,
      colors: colorsOf(A.slots),
      legend: { show: false },
      dataLabels: { enabled: false },
      stroke: { width: 2, colors: [surface()] },
      states: {
        hover: { filter: { type: "none" } },
        active: { filter: { type: "none" } },
      },
      plotOptions: {
        pie: {
          expandOnClick: false,
          donut: { size: "72%", labels: { show: false } },
        },
      },
      tooltip: {
        custom: ({ seriesIndex }) =>
          `<div class="bw-pie-tip"><span>${escape(A.labels[seriesIndex])}</span> <b>${escape(format(A.series[seriesIndex]))}</b></div>`,
      },
    });
    chart.render();
    charts.add({ chart, slots: A.slots });
  }

  // Draw once the host has a width: a card inside a hidden tab waits until it is shown.
  function mount(target, options) {
    const host =
      typeof target === "string" ? document.getElementById(target) : target;
    if (!host) return;
    const go = () => {
      if (host.dataset.pieDrawn || !host.clientWidth) return false;
      host.dataset.pieDrawn = "1";
      draw(host, options || {});
      return true;
    };
    if (go() || !window.ResizeObserver) return;
    const observer = new ResizeObserver(() => go() && observer.disconnect());
    observer.observe(host);
  }

  // A theme or contrast switch changes the tokens without a reload: repaint the slices and their separators.
  if (window.MutationObserver) {
    new MutationObserver(() =>
      charts.forEach(({ chart, slots }) =>
        chart.updateOptions(
          { colors: colorsOf(slots), stroke: { colors: [surface()] } },
          false,
          false,
        ),
      ),
    ).observe(document.documentElement, {
      attributes: true,
      attributeFilter: ["class", "data-bs-theme", "data-contrast"],
    });
  }

  return { mount, aggregate };
})();
