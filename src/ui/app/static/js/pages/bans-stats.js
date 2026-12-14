window.BWBansStats = window.BWBansStats || {};

(function () {
  const t =
    typeof i18next !== "undefined"
      ? i18next.t
      : (key, fallback) => fallback || key;

  function fetchStats() {
    return $.ajax({
      url: `${window.location.pathname}/stats`,
      type: "POST",
      data: {
        csrf_token: $("#csrf_token").val(),
        // Set by bans.js once the instances report CrowdSec leases the database does not hold yet.
        ...(window.BWBansStats.runtimeLeases ? { runtime_leases: "1" } : {}),
      },
    });
  }

  // A field the server did not send reads "—", never a made-up 0
  const number = (value) =>
    value === undefined || value === null
      ? "—"
      : Number(value || 0).toLocaleString();

  function setTile(id, value, caption) {
    const $tile = $(`#${id}`);
    $tile.find(".bw-kpi-value").text(value);
    if (caption !== undefined) $tile.find(".bw-kpi-caption").text(caption);
  }

  const countryName = (code) =>
    t(`country.${String(code).toUpperCase()}`, String(code).toUpperCase());

  // Pie options are kept per card and updated in place: a card in the hidden Trends tab draws on
  // first show, with whatever the last refresh brought.
  const pies = {};
  function pie(id, data, options) {
    const host = document.getElementById(id);
    if (!host || !window.BWPieCard) return;
    const body = host.closest(".card-body");
    if (
      window.BWEmptyState &&
      body &&
      window.BWEmptyState.render(body, data.labels.length ? data : null, {
        kind: "chart",
        icon: "bx-pie-chart-alt-2",
        title: t("bans.empty.title", "No active bans"),
        message: options.empty,
      })
    )
      return;
    if (pies[id]) {
      Object.assign(pies[id], data);
      return;
    }
    pies[id] = { ...options, ...data };
    window.BWPieCard.mount(host, pies[id]);
  }

  // Labels are untrusted free text (operator/rule/UA-derived): the pie card and its Details
  // dialog set every label with textContent, never as HTML.
  function renderReasons(reasons, active) {
    const labels = reasons.map((r) => String(r.reason));
    const series = reasons.map((r) => Number(r.count) || 0);
    // The route sends the top 5: the remainder becomes the "others" slice.
    const rest = active - series.reduce((sum, value) => sum + value, 0);
    if (rest > 0) {
      labels.push("others");
      series.push(rest);
    }
    pie(
      "bans-reason-breakdown",
      {
        labels,
        series,
        center: {
          value: number(active),
          label: t("bans.stats.center.active", "active bans"),
        },
        meta: t("bans.stats.reasons.meta", "{{count}} active bans", {
          count: active,
        }),
      },
      {
        title: t("bans.stats.card.by_reason", "Bans by reason"),
        head: t("bans.stats.reasons.head_reason", "Reason"),
        valueHead: t("bans.stats.head.bans", "Bans"),
        empty: t(
          "bans.empty.reasons_text",
          "Each ban is counted under the rule or plugin that triggered it.",
        ),
      },
    );
  }

  function renderCountries(countries) {
    pie(
      "bans-country-breakdown",
      {
        labels: countries.map((c) => countryName(c.country)),
        series: countries.map((c) => Number(c.count) || 0),
        center: {
          value: number(countries.length),
          label: t("bans.stats.center.countries", "countries"),
        },
      },
      {
        title: t("bans.stats.card.by_country", "Bans by country"),
        head: t("table.header.country", "Country"),
        valueHead: t("bans.stats.head.bans", "Bans"),
        empty: t(
          "bans.empty.countries_text",
          "Bans whose IP has a known location are counted by country.",
        ),
      },
    );
  }

  // Closed set of buckets, so a stacked bar and a legend rather than a pie with "others".
  function renderTimeLeft(buckets, active) {
    const host = document.getElementById("bans-time-left");
    if (!host) return;
    const body = host.closest(".card-body") || host;
    if (
      window.BWEmptyState &&
      window.BWEmptyState.render(body, active ? buckets : null, {
        kind: "chart",
        icon: "bx-time-five",
        title: t("bans.empty.title", "No active bans"),
      })
    )
      return;
    // Colours from the theme tokens (the donut ramp has its own dark and high-contrast values)
    const parts = [
      ["le_1h", t("bans.stats.time_left.le_1h", "≤ 1 h"), "var(--bw-donut-1)"],
      [
        "le_24h",
        t("bans.stats.time_left.le_24h", "1 – 24 h"),
        "var(--bw-donut-3)",
      ],
      [
        "le_7d",
        t("bans.stats.time_left.le_7d", "1 – 7 d"),
        "var(--bw-donut-6)",
      ],
      ["gt_7d", t("bans.stats.time_left.gt_7d", "> 7 d"), "var(--bw-donut-8)"],
      [
        "permanent",
        t("bans.stats.time_left.permanent", "Permanent"),
        "var(--bw-donut-9)",
      ],
    ];
    const soon = active ? Math.round(((buckets.le_1h || 0) / active) * 100) : 0;
    const $head = $("<div>")
      .addClass("d-flex align-items-baseline gap-2 mb-2")
      .append(
        $("<span>").addClass("don-jose fs-3").text(`${soon}%`),
        $("<span>")
          .addClass("small text-uppercase text-muted fw-semibold")
          .text(t("bans.stats.time_left.soon", "lift within 1 h")),
      );
    const $bar = $("<div>")
      .addClass("progress mb-3")
      .css("height", "14px")
      .attr("role", "img")
      .attr("aria-label", t("bans.stats.card.time_left", "Time left"));
    const $legend = $("<ul>").addClass(
      "list-inline small mb-0 d-flex flex-wrap gap-3",
    );
    parts.forEach(([key, label, color]) => {
      const count = Number(buckets[key] || 0);
      if (count)
        $bar.append(
          $("<div>")
            .addClass("progress-bar")
            .css({
              width: `${(count / active) * 100}%`,
              "background-color": color,
            })
            .attr("title", `${label}: ${number(count)}`),
        );
      $legend.append(
        $("<li>")
          .addClass("list-inline-item m-0 d-flex align-items-center gap-1")
          .append(
            $("<span>")
              .addClass("d-inline-block rounded-circle")
              .css({ width: "8px", height: "8px", "background-color": color })
              .attr("aria-hidden", "true"),
            $("<span>").text(label),
            $("<span>").addClass("text-muted").text(number(count)),
          ),
      );
    });
    $(host).empty().append($head, $bar, $legend);
  }

  function renderStats(data) {
    if (!data) return;
    const active = Number(data.active || 0);
    const reasons = data.reason_breakdown || [];
    const countries = data.country_breakdown || [];

    setTile("bans-tile-active", number(active));
    setTile("bans-tile-expiring", number(data.expiring_1h));
    setTile(
      "bans-tile-global",
      number(data.global_scope),
      data.global_scope === undefined
        ? "—"
        : t("bans.stats.tile.global_caption", "{{count}} on one service", {
            count: number(active - Number(data.global_scope)),
          }),
    );
    setTile("bans-tile-manual", number(data.manual));
    setTile(
      "bans-tile-countries",
      number(data.countries),
      countries.length
        ? t("bans.stats.tile.countries_caption", "Top: {{list}}", {
            list: countries
              .slice(0, 3)
              .map((c) => String(c.country).toUpperCase())
              .join(" · "),
          })
        : "—",
    );
    setTile("bans-tile-permanent", number(data.permanent));
    setTile(
      "bans-tile-single",
      number(active),
      data.ipv4 === undefined
        ? "—"
        : t("bans.stats.tile.single_ips_caption", "IPv4 {{v4}} · IPv6 {{v6}}", {
            v4: number(data.ipv4),
            v6: number(data.ipv6),
          }),
    );
    const top = reasons[0];
    setTile(
      "bans-tile-top-reason",
      top ? `${top.pct}%` : "—",
      top
        ? t(
            "bans.stats.tile.top_reason_caption",
            "{{reason}} · {{count}} of {{total}}",
            {
              reason: String(top.reason),
              count: number(top.count),
              total: number(active),
            },
          )
        : "—",
    );

    renderReasons(reasons, active);
    if (data.country_breakdown) renderCountries(countries);
    if (data.time_left) renderTimeLeft(data.time_left, active);
  }

  function refresh() {
    return fetchStats().done((data) => renderStats(data));
  }

  window.BWBansStats.refresh = refresh;

  $(document).ready(function () {
    refresh();
    // Charts drawn in a hidden pane have no width: let them size themselves once Trends shows
    $(document).on("shown.bs.tab", "#bans-tabs [data-bs-toggle='tab']", () =>
      window.dispatchEvent(new Event("resize")),
    );
    // Deep link: /bans#trends opens the Trends tab
    if (window.location.hash === "#trends") {
      const tab = document.getElementById("bans-tabs-tab-trends");
      if (tab && window.bootstrap)
        bootstrap.Tab.getOrCreateInstance(tab).show();
    }
  });
})();
