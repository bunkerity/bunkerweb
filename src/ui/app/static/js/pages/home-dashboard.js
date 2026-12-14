(function () {
  const t =
    typeof i18next !== "undefined"
      ? i18next.t
      : (key, fallback) => fallback || key;

  // Default window matches the range-picker's server-rendered active="7d" preset
  // (home.html) -- BWRangePicker.init() doesn't fire a synthetic change event for
  // the preset that's already active on load, so the initial fetch below has to
  // compute the same window itself (mirrors reports-overview.js's identical
  // 24h-default pattern for the "24h" reports picker).
  let currentRange = {
    startEpoch: Math.floor(Date.now() / 1000) - 7 * 86400,
    endEpoch: Math.floor(Date.now() / 1000),
  };

  function fetchDashboard(range) {
    return $.ajax({
      url: `${window.location.pathname}/dashboard`,
      type: "POST",
      data: {
        csrf_token: $("#csrf_token").val(),
        start: range.startEpoch,
        end: range.endEpoch,
        bucket: "hour",
      },
    });
  }

  let timeseriesChart = null;

  function renderTrendTile(trendPct) {
    // trend_pct is the % change of blocked count vs. the previous equal-length window
    // (get_metrics_timeseries) -- more blocked requests is bad news, so an increase is
    // colored danger and a decrease success (see reports-overview.js's identical tile).
    // Feeds the status band's "Blocked Requests" trend chip (#home-blocked-trend).
    const $chip = $("#home-blocked-trend");
    if (!$chip.length) return;
    const hasVal = typeof trendPct === "number";
    const up = hasVal && trendPct > 0;
    const down = hasVal && trendPct < 0;
    const suffix = t("dashboard.status.vs_prev", "vs prev.");
    $chip
      .removeClass("sb-chip-green sb-chip-danger sb-chip-muted")
      .addClass(
        up ? "sb-chip-danger" : down ? "sb-chip-green" : "sb-chip-muted",
      )
      .removeAttr("data-i18n")
      .empty();
    if (up || down) {
      $chip.append(
        $("<i>", {
          class: `bx ${up ? "bx-up-arrow-alt" : "bx-down-arrow-alt"}`,
          "aria-hidden": "true",
        }),
      );
    }
    $chip.append(
      document.createTextNode(
        `${hasVal ? `${trendPct > 0 ? "+" : ""}${trendPct}% ` : ""}${suffix}`,
      ),
    );
  }

  function renderChart(timeseries) {
    if (!window.ApexCharts) return;
    const host = document.getElementById("home-timeseries-chart");
    if (!host) return;

    const counts = timeseries.counts || [];
    const buckets = timeseries.buckets || [];
    // A datetime axis, like the blocking timeline: on a category axis the ticks land on arbitrary
    // hourly buckets, so a day printed twice (the bucket before and after midnight, or two ticks
    // inside one day) and no tick count could prevent it.
    const series = [
      {
        name: t("dashboard.chart.timeseries.series", "Blocked"),
        data: buckets.map((bucketEpoch, index) => ({
          x: bucketEpoch * 1000,
          y: counts[index] || 0,
        })),
      },
    ];
    // The axis gets a short label (the hour within two days, the day beyond) and at most ~12 of
    // them, never rotated: one label per hourly bucket printed 168 rotated labels on a week.
    // Beyond two days one tick per day, so no day prints twice. The tooltip keeps the full label.
    const at = (epochMs, options) =>
      window.bwChartLocale.format(new Date(epochMs), options);
    const span = buckets.length ? buckets[buckets.length - 1] - buckets[0] : 0;
    const axisLabel = (_value, timestamp) =>
      at(
        timestamp,
        span <= 2 * 86400
          ? { hour: "2-digit", minute: "2-digit" }
          : { month: "short", day: "numeric" },
      );
    const tickAmount =
      Math.min(
        buckets.length,
        span > 2 * 86400 ? Math.max(2, Math.round(span / 86400)) : 12,
        12,
      ) || undefined;
    const tooltip = {
      x: {
        formatter: (value) =>
          at(value, { month: "short", day: "numeric", hour: "2-digit" }),
      },
    };

    if (timeseriesChart) {
      timeseriesChart.updateOptions({
        series,
        // The label rule depends on the span of the new range, so it is renewed with the ticks.
        xaxis: { tickAmount, labels: { formatter: axisLabel } },
        tooltip,
      });
      return;
    }
    // Blocked is drawn in the danger colour, as on the blocking timeline and the status bar.
    const blockedColor =
      getComputedStyle(document.documentElement)
        .getPropertyValue("--bs-danger")
        .trim() || "#a5230f";
    timeseriesChart = new ApexCharts(host, {
      chart: { type: "area", height: 280, toolbar: { show: false } },
      colors: [blockedColor],
      series,
      xaxis: {
        type: "datetime",
        tickAmount,
        labels: {
          datetimeUTC: false,
          formatter: axisLabel,
          rotate: 0,
          hideOverlappingLabels: true,
        },
      },
      tooltip,
      dataLabels: { enabled: false },
      stroke: { curve: "smooth", width: 2 },
      fill: {
        type: "gradient",
        gradient: { opacityFrom: 0.35, opacityTo: 0.02 },
      },
      noData: { text: t("status.no_data", "No data") },
    });
    timeseriesChart.render();
  }

  function render(data) {
    if (!data || data.status !== "success") return;
    const timeseries = data.timeseries || {};
    renderTrendTile(timeseries.trend_pct);
    renderChart(timeseries);
  }

  function refresh(range) {
    currentRange = range || currentRange;
    fetchDashboard(currentRange).done(render);
  }

  $(document).ready(function () {
    window.BWRangePicker.init("home-range");
    document.getElementById("home-range").addEventListener("change", (e) => {
      refresh({ startEpoch: e.detail.startEpoch, endEpoch: e.detail.endEpoch });
    });
    refresh(currentRange);
  });
})();
