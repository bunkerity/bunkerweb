window.BWReportsDashboard = window.BWReportsDashboard || {};

(function () {
  const t =
    typeof i18next !== "undefined"
      ? i18next.t
      : (key, fallback) => fallback || key;
  let currentRange = {
    startEpoch: Math.floor(Date.now() / 1000) - 86400,
    endEpoch: Math.floor(Date.now() / 1000),
  };
  const listeners = [];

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

  function onRangeChange(cb) {
    listeners.push(cb);
  }

  function refresh(range) {
    currentRange = range || currentRange;
    fetchDashboard(currentRange).done((data) =>
      listeners.forEach((cb) => cb(data, currentRange)),
    );
  }

  window.BWReportsDashboard.onRangeChange = onRangeChange;
  window.BWReportsDashboard.refresh = refresh;
  window.BWReportsDashboard.currentRange = () => currentRange;

  let timeseriesChart = null;

  // ponytail: no relative-time helper/lib exists in static/js (checked reports.js, bans.js,
  // home.js, static/libs -- no dayjs/luxon/moment vendored); this minimal version covers the
  // card's needs. Upgrade to a shared util if a second page needs the same formatting.
  function relativeTime(epochSeconds) {
    if (!epochSeconds) return "—";
    const diffSec = Math.max(0, Math.floor(Date.now() / 1000) - epochSeconds);
    if (diffSec < 60) return t("flash.time.just_now", "just now");
    if (diffSec < 7 * 86400) return window.bwChartLocale.ago(diffSec);
    return window.bwChartLocale.format(new Date(epochSeconds * 1000), {
      dateStyle: "medium",
    });
  }

  // The empty state of a card, built outside renderOverview on purpose: its title is always one
  // of this file's own catalog strings, never request data, and BWEmptyState.html escapes it.
  function emptyStateNode(title) {
    if (window.BWEmptyState) {
      return $(
        window.BWEmptyState.html({
          kind: "items",
          size: "sm",
          icon: "bx-shield",
          title: title,
        }),
      );
    }
    return $("<p>")
      .addClass("text-muted mb-0")
      .text(t("status.no_data", "No data"));
  }

  function renderOverview(data) {
    if (!data || data.status !== "success") return;
    const ts = data.timeseries || {};
    const blocked = ts.total || 0;
    // trend_pct is the % change of blocked count vs the previous equal-length window
    // (get_metrics_timeseries), rounded to 1 decimal; null when the previous window had
    // no data to compare against. More blocked requests = more attack pressure, so an
    // increase is colored as a bad-news signal (danger) and a decrease as good news
    // (success) -- the reverse of a typical "up is green" metric.
    const trendPct = ts.trend_pct;
    const $rate = $("#reports-tile-rate .bw-kpi-value");
    $rate
      .text(
        typeof trendPct === "number"
          ? `${trendPct > 0 ? "+" : ""}${trendPct}%`
          : "—",
      )
      .toggleClass("text-danger", typeof trendPct === "number" && trendPct > 0)
      .toggleClass(
        "text-success",
        typeof trendPct === "number" && trendPct < 0,
      );

    $("#reports-tile-blocked .bw-kpi-value").text(blocked);
    $("#reports-tile-unique .bw-kpi-value").text(
      new Set((data.offenders || []).map((o) => o.ip)).size,
    );

    const counts = ts.counts || [];
    const buckets = ts.buckets || [];
    let peakIdx = 0;
    counts.forEach((c, i) => {
      if (c > (counts[peakIdx] || 0)) peakIdx = i;
    });
    // blocked === 0 means every bucket is zero; peakIdx would default to bucket 0 (a real,
    // truthy epoch) and render a bogus "HH:00" instead of the empty-state placeholder.
    const peakLabel =
      blocked && buckets[peakIdx]
        ? new Date(buckets[peakIdx] * 1000).getHours() + ":00"
        : "—";
    $("#reports-tile-peak .bw-kpi-value").text(peakLabel);

    const host = document.getElementById("reports-timeseries-chart");
    // Nothing blocked in the period: the card shows its empty state instead of bare axes, and
    // the chart is dropped -- ApexCharts sizes itself from a hidden host as zero-wide, so it is
    // rebuilt on the next range that has data.
    const chartEmpty =
      !!host &&
      !!window.BWEmptyState &&
      window.BWEmptyState.render(host.parentElement, blocked ? counts : [], {
        kind: "chart",
        icon: "bx-line-chart",
        title: t("reports.empty.chart", "Nothing blocked in this period"),
      });
    if (chartEmpty && timeseriesChart) {
      timeseriesChart.destroy();
      timeseriesChart = null;
    }
    if (window.ApexCharts && !chartEmpty) {
      if (host) {
        const series = [
          {
            name: t("reports.chart.timeseries.series", "Blocked"),
            data: counts,
          },
        ];
        const categories = buckets.map((b) =>
          window.bwChartLocale.format(new Date(b * 1000), { hour: "2-digit" }),
        );
        if (timeseriesChart) {
          timeseriesChart.updateOptions({ series, xaxis: { categories } });
        } else {
          timeseriesChart = new ApexCharts(host, {
            chart: {
              type: "bar",
              height: 280,
              // ApexCharts ships English menu entries; name them from the catalog.
              defaultLocale: "bw",
              locales: [
                {
                  name: "bw",
                  options: {
                    toolbar: {
                      menu: t("charts.toolbar.menu", "Chart menu"),
                      exportToSVG: t(
                        "charts.toolbar.export_svg",
                        "Download SVG",
                      ),
                      exportToPNG: t(
                        "charts.toolbar.export_png",
                        "Download PNG",
                      ),
                      exportToCSV: t(
                        "charts.toolbar.export_csv",
                        "Download CSV",
                      ),
                    },
                  },
                },
              ],
            },
            series,
            xaxis: { categories },
          });
          timeseriesChart.render();
        }
      }
    }

    // Build rows as DOM nodes (jQuery .text()) rather than HTML-string interpolation --
    // ip/top_reason/asn_org are request-derived data (ASN org names come from a MaxMind/DB-IP
    // lookup on attacker-controlled IPs) round-tripped through the DB, so they're untrusted at
    // this sink even though they're typically well-formed. A raw-HTML setter fed a template
    // literal built from these fields would be a stored-XSS hole; .text()/DOM-append escapes
    // at the sink instead.
    // Copy before sorting -- offenders is volume-sorted by the API and other consumers
    // (e.g. the "Top offender ASNs" aggregation below) rely on that original order.
    const recent = [...(data.offenders || [])]
      .sort((a, b) => (b.last_seen || 0) - (a.last_seen || 0))
      .slice(0, 5);
    const $incidents = $("#reports-recent-incidents").empty();
    if (recent.length) {
      const $tbody = $("<tbody>");
      recent.forEach((o) => {
        $tbody.append(
          $("<tr>").append(
            $("<td>").append(
              $("<span>").addClass("cell-ip font-monospace").text(o.ip),
            ),
            $("<td>").append(
              $("<span>")
                .addClass("tag-chip plugin-chip")
                .append(
                  $("<i>")
                    .addClass("bx bx-shield-quarter")
                    .attr("aria-hidden", "true"),
                  $("<span>").text(o.top_reason),
                ),
            ),
            $("<td>").addClass("font-monospace").text(o.blocks),
            $("<td>")
              .addClass("text-muted small")
              .text(relativeTime(o.last_seen)),
          ),
        );
      });
      const $thead = $("<thead>").append(
        $("<tr>").append(
          $("<th>").attr("scope", "col").text(t("reports.table.ip", "IP")),
          $("<th>")
            .attr("scope", "col")
            .text(t("reports.table.top_reason", "Top reason")),
          $("<th>")
            .attr("scope", "col")
            .text(t("reports.table.blocks", "Blocks")),
          $("<th>")
            .attr("scope", "col")
            .text(t("reports.table.last_seen", "Last seen")),
        ),
      );
      $incidents.append(
        $("<div>")
          .addClass("table-responsive")
          .append(
            $("<table>")
              .addClass("table table-sm align-middle mb-0 reports-recent-table")
              .append(
                $("<caption>")
                  .addClass("visually-hidden")
                  .text(
                    t("reports.card.recent.title", "Most recent incidents"),
                  ),
                $thead,
                $tbody,
              ),
          ),
      );
    } else {
      $incidents.append(
        emptyStateNode(
          t("reports.empty.incidents", "No incident in this period"),
        ),
      );
    }

    const byOrg = {};
    (data.offenders || []).forEach((o) => {
      if (!o.asn_org) return;
      byOrg[o.asn_org] = (byOrg[o.asn_org] || 0) + o.blocks;
    });
    // Every ASN of the period as a ranked list: the card shows the top N and its Details dialog
    // the rest. Shares are of the blocks the listed offenders account for.
    const topOrgs = Object.entries(byOrg).sort((a, b) => b[1] - a[1]);
    const orgTotal = topOrgs.reduce((sum, [, count]) => sum + count, 0) || 1;
    if (window.BWTopTable) {
      window.BWTopTable.mount("reports-top-asns-card", {
        items: topOrgs.map(([org, count]) => ({
          label: org,
          count,
          pct: (count / orgTotal) * 100,
        })),
        head: {
          label: t("reports.table.asn", "ASN"),
          share: t("tables.top.share", "Share"),
          value: t("reports.table.blocks", "Blocks"),
        },
        caption: t("reports.card.top_asn.title", "Top offender ASNs"),
        empty: emptyStateNode(
          t("reports.empty.asns", "No offender ASN in this period"),
        ),
      });
    }
  }

  onRangeChange((data) => renderOverview(data));

  $(document).ready(function () {
    window.BWRangePicker.init("reports-range");
    document.getElementById("reports-range").addEventListener("change", (e) => {
      refresh({ startEpoch: e.detail.startEpoch, endEpoch: e.detail.endEpoch });
    });
    refresh(currentRange);
  });
})();
