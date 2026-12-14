/* "Active bans per interval" panel on /bans (#3820).
 *
 * Mirrors home-dashboard.js: the range picker dispatches a `change` CustomEvent, we POST the
 * window to /bans/timeseries and repaint one ApexCharts area chart. BWRangePicker.init() does
 * not fire for the preset that is already active on load, so the first fetch computes the same
 * 24h window the template renders as active itself.
 */
(function () {
  const t =
    typeof i18next !== "undefined"
      ? i18next.t
      : (key, fallback) => fallback || key;

  let currentRange = {
    startEpoch: Math.floor(Date.now() / 1000) - 86400,
    endEpoch: Math.floor(Date.now() / 1000),
  };
  let chart = null;

  function fetchSeries(range) {
    return $.ajax({
      url: `${window.location.pathname}/timeseries`,
      type: "POST",
      data: {
        csrf_token: $("#csrf_token").val(),
        start: range.startEpoch,
        end: range.endEpoch,
        bucket: range.endEpoch - range.startEpoch > 7 * 86400 ? "day" : "hour",
      },
    });
  }

  // Axis caption (design `.ts-axis-cap`): what the y scale counts, written just above its highest
  // label. The design's chart has a second axis (new bans) with its own caption; this chart has one
  // series on purpose (see the note under it), so there is one caption. Positioned from the labels'
  // measured rectangles, which are physical (the SVG does not mirror in a right-to-left page), so
  // the offset is set as `left`, relative to `.bans-chart-wrap` (css/pages/bans.css).
  function placeAxisCaption(host, text) {
    const wrap = host && host.parentElement;
    if (!wrap) return;
    Array.from(wrap.children)
      .filter((child) => child.classList.contains("ts-axis-cap"))
      .forEach((caption) => caption.remove());
    const axis = host.querySelector(".apexcharts-yaxis");
    if (!axis) return;
    const labels = Array.from(axis.querySelectorAll(".apexcharts-yaxis-label"))
      .map((label) => label.getBoundingClientRect())
      .filter((rect) => rect.width);
    if (!labels.length) return;
    const top = labels.reduce((best, rect) =>
      rect.top < best.top ? rect : best,
    );
    const box = wrap.getBoundingClientRect();
    const caption = document.createElement("span");
    caption.className = "ts-axis-cap";
    caption.setAttribute("aria-hidden", "true");
    caption.textContent = text;
    caption.style.top = `${Math.max(0, top.top - box.top - 20)}px`;
    caption.style.left = `${Math.max(0, top.left - box.left)}px`;
    wrap.appendChild(caption);
  }

  function renderChart(timeseries) {
    if (!window.ApexCharts) return;
    const host = document.getElementById("bans-timeseries-chart");
    if (!host) return;

    const series = [
      {
        name: t("bans.chart.timeseries.series", "Active bans"),
        data: timeseries.counts || [],
      },
    ];
    const buckets = timeseries.buckets || [];
    const at = (bucketEpoch, options) =>
      window.bwChartLocale.format(new Date(bucketEpoch * 1000), options);
    // The axis gets a short label (the hour within two days, the day beyond), the tooltip the full one
    const span = buckets.length ? buckets[buckets.length - 1] - buckets[0] : 0;
    const short =
      span <= 2 * 86400
        ? { hour: "2-digit", minute: "2-digit" }
        : { month: "short", day: "numeric" };
    const categories = buckets.map((bucketEpoch) => at(bucketEpoch, short));
    const full = buckets.map((bucketEpoch) =>
      at(bucketEpoch, { month: "short", day: "numeric", hour: "2-digit" }),
    );

    // At most ~12 labels, never rotated: a label per hourly bucket made ApexCharts rotate them,
    // and the first rotated label ran past the left edge of the plot ("/16, 07 PM").
    const caption = () =>
      placeAxisCaption(host, t("bans.chart.timeseries.series", "Active bans"));
    const tickAmount = Math.min(categories.length, 12) || undefined;
    const tooltip = {
      x: { formatter: (_value, { dataPointIndex }) => full[dataPointIndex] },
    };
    if (chart) {
      chart.updateOptions({
        series,
        xaxis: { categories, tickAmount },
        tooltip,
      });
      return;
    }
    chart = new ApexCharts(host, {
      chart: {
        type: "area",
        height: 260,
        toolbar: { show: false },
        zoom: { enabled: false },
        // the caption follows every paint, resize included
        events: { mounted: caption, updated: caption },
      },
      series,
      colors: [
        getComputedStyle(document.documentElement)
          .getPropertyValue("--bs-primary")
          .trim() || "#0b354a",
      ],
      xaxis: {
        categories,
        tickAmount,
        labels: { rotate: 0, hideOverlappingLabels: true },
      },
      tooltip,
      yaxis: {
        min: 0,
        forceNiceScale: true,
        labels: { formatter: (value) => Math.round(value) },
      },
      // the top padding is the room the axis caption sits in
      grid: { padding: { left: 12, right: 12, top: 24 } },
      dataLabels: { enabled: false },
      stroke: { curve: "smooth", width: 2 },
      fill: {
        type: "gradient",
        gradient: { opacityFrom: 0.35, opacityTo: 0.02 },
      },
      noData: { text: t("status.no_data", "No data") },
    });
    chart.render();
  }

  function refresh(range) {
    currentRange = range || currentRange;
    fetchSeries(currentRange).done((data) => {
      if (!data || data.status !== "success") return;
      renderChart(data.timeseries || {});
    });
  }

  $(document).ready(() => {
    const picker = document.getElementById("bans-range");
    if (picker && window.BWRangePicker) {
      window.BWRangePicker.init("bans-range");
      picker.addEventListener("change", (event) => {
        refresh({
          startEpoch: event.detail.startEpoch,
          endEpoch: event.detail.endEpoch,
        });
      });
    }
    refresh(currentRange);
  });
})();
