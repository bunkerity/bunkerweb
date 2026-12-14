(function () {
  const t =
    typeof i18next !== "undefined"
      ? i18next.t
      : (key, fallback) => fallback || key;

  // rule_id is DB round-tripped ModSecurity data (see get_metrics_top_rules in
  // db_methods/metrics.py) -- in practice always a numeric CRS id, but treated as
  // untrusted at the render sink per the Task 9 XSS discipline (reports-overview.js).
  // Object.create(null) drops the prototype chain so a lookup keyed on an
  // attacker-influenced prefix can never resolve to an inherited property
  // (constructor/toString/__proto__/...) instead of undefined.
  //
  // A CRS 4 rule id is NNNxxx: the first three digits name the rule file, so a family is a
  // range, never a list of single ids. Every REQUEST-9xx / RESPONSE-9xx file is mapped.
  // Only six-digit ids belong to the CRS: a CRS plugin (9500xxx...) or a custom rule must not
  // inherit the family its first digits happen to spell.
  const RULE_FAMILY = Object.create(null);
  [
    ["911", "method"],
    ["913", "scanner"],
    ["920", "protocol"],
    ["921", "protocol"],
    ["922", "protocol"],
    ["930", "lfi"],
    ["931", "rfi"],
    ["932", "rce"],
    ["933", "php"],
    ["934", "generic"],
    ["941", "xss"],
    ["942", "sqli"],
    ["943", "session"],
    ["944", "java"],
    ["950", "leakage"],
    ["951", "leakage"],
    ["952", "leakage"],
    ["953", "leakage"],
    ["954", "leakage"],
    ["949", "anomaly"],
    ["959", "anomaly"],
    ["980", "anomaly"],
  ].forEach(([prefix, family]) => {
    RULE_FAMILY[prefix] = family;
  });

  // The label of each family, as a literal t() call so the catalog guards see its key (the sqli/rce
  // ones are the KPI tile labels, so the family shown here always matches the tile above it).
  // `evaluation` marks the CRS blocking evaluation: it fires once more for every request the
  // other rules blocked, so it names a rule in the table but is not an attack family and stays
  // out of the family shares.
  const FAMILY = Object.create(null);
  FAMILY.sqli = { label: () => t("reports.tile.sqli", "SQL injection") };
  FAMILY.rce = { label: () => t("reports.tile.rce", "RCE / command") };
  FAMILY.xss = {
    label: () => t("reports.family.xss", "Cross-site scripting (XSS)"),
  };
  FAMILY.lfi = {
    label: () => t("reports.family.lfi", "Path traversal / LFI"),
  };
  FAMILY.rfi = {
    label: () => t("reports.family.rfi", "Remote file inclusion"),
  };
  FAMILY.php = { label: () => t("reports.family.php", "PHP injection") };
  FAMILY.generic = {
    label: () => t("reports.family.generic", "Generic application attack"),
  };
  FAMILY.java = { label: () => t("reports.family.java", "Java attack") };
  FAMILY.session = {
    label: () => t("reports.family.session", "Session fixation"),
  };
  FAMILY.scanner = {
    label: () => t("reports.family.scanner", "Scanner detection"),
  };
  FAMILY.protocol = {
    label: () => t("reports.family.protocol", "HTTP protocol violation"),
  };
  FAMILY.method = {
    label: () => t("reports.family.method", "Method enforcement"),
  };
  FAMILY.leakage = {
    label: () => t("reports.family.leakage", "Data leakage"),
  };
  FAMILY.anomaly = {
    label: () => t("reports.family.anomaly", "Anomaly score"),
    evaluation: true,
  };

  function familyFor(ruleId) {
    const id = String(ruleId);
    if (!/^\d{6}$/.test(id)) return null;
    return RULE_FAMILY[id.slice(0, 3)] || null;
  }

  function familyLabel(family) {
    return FAMILY[family].label();
  }

  // One tally for the KPI tiles and the Attack families table, so they cannot disagree:
  // fires per attack family, and the total those shares are read against (every top rule but
  // the blocking evaluation).
  function tally(rules) {
    const counts = {};
    let total = 0;
    rules.forEach((r) => {
      const family = familyFor(r.rule_id);
      if (family && FAMILY[family].evaluation) return;
      total += r.count;
      if (family) counts[family] = (counts[family] || 0) + r.count;
    });
    return { counts, total };
  }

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

  // Named segments before the rest are folded into "others", like the pie cards.
  const SHARE_SLICES = 6;

  // Pure: the segments of the Rules share bar, biggest first, the tail folded into one
  // "others" segment. Each segment is { label, count, pct } with pct of the whole total.
  function shareSegments(rules, max) {
    const sorted = [...rules].sort((a, b) => b.count - a.count);
    const total = sorted.reduce((sum, r) => sum + r.count, 0);
    if (!total) return [];
    const named = sorted.slice(0, max).map((r) => ({
      label: `CRS ${r.rule_id}`,
      count: r.count,
      pct: (r.count / total) * 100,
    }));
    const rest = sorted.slice(max).reduce((sum, r) => sum + r.count, 0);
    if (rest)
      named.push({
        label: t("charts.others", "others"),
        count: rest,
        pct: (rest / total) * 100,
        others: true,
      });
    return named;
  }

  // A 100 % stacked bar with a legend under it: the share each rule takes of the fires.
  function renderShare($host, rules) {
    $host.empty();
    const segments = shareSegments(rules, SHARE_SLICES);
    if (!segments.length) {
      $host.append(
        emptyStateNode(
          t("reports.empty.rules", "No rule fired in this period"),
        ),
      );
      return;
    }
    const colour = (segment, index) =>
      segment.others ? "var(--bw-donut-10)" : `var(--bw-donut-${index + 1})`;
    const $bar = $("<div>")
      .addClass("progress-stacked reports-share-bar")
      .attr("aria-hidden", "true");
    segments.forEach((segment, index) => {
      const $part = $("<div>")
        .addClass("progress")
        .css({
          width: `${segment.pct}%`,
          height: "0.875rem",
        });
      $part.append(
        $("<div>")
          .addClass("progress-bar")
          .css("background", colour(segment, index)),
      );
      $part.attr(
        "title",
        `${segment.label} · ${window.bwChartLocale.fixed(segment.pct)}%`,
      );
      $bar.append($part);
    });
    const $legend = $("<ul>").addClass(
      "list-unstyled d-flex flex-wrap gap-3 mt-3 mb-0 small reports-share-legend",
    );
    segments.forEach((segment, index) => {
      $legend.append(
        $("<li>")
          .addClass("d-inline-flex align-items-center gap-2")
          .append(
            $("<span>")
              .attr("aria-hidden", "true")
              .addClass("rounded-1 d-inline-block")
              .css({
                width: "0.75rem",
                height: "0.75rem",
                background: colour(segment, index),
              }),
            $("<span>").text(segment.label),
            $("<span>")
              .addClass("font-monospace text-muted")
              .text(
                `${segment.count} · ${window.bwChartLocale.fixed(segment.pct)}%`,
              ),
          ),
      );
    });
    $host.append($bar, $legend);
  }

  function render(data) {
    if (!data || data.status !== "success") return;
    const rules = data.rules || [];
    const offenders = data.offenders || [];

    // Families are tallied from the top-10 most-fired rule IDs (get_metrics_top_rules'
    // API-side limit) -- an undercount if other rules crowd out the top 10, acceptable
    // for a v1 KPI without a dedicated endpoint.
    const { counts: familyCounts, total: totalRuleFires } = tally(rules);
    // Distinct offender IPs whose most common block reason is antibot -- a different unit
    // than familyCounts (rule fires), so kept separate and out of the percentage bars below.
    const botCount = offenders.filter((o) =>
      String(o.top_reason).toLowerCase().includes("antibot"),
    ).length;

    $("#reports-tile-sqli .bw-kpi-value").text(familyCounts.sqli || 0);
    $("#reports-tile-rce .bw-kpi-value").text(familyCounts.rce || 0);
    $("#reports-tile-bot .bw-kpi-value").text(botCount);

    // Top ModSecurity rules table -- built as DOM nodes with jQuery .text() only.
    // rule_id is untrusted (see RULE_FAMILY comment above): no raw-HTML sink or
    // template-literal markup interpolation, matching reports-overview.js's
    // established discipline.
    renderShare($("#reports-rules-share"), rules);

    const $rulesHost = $("#reports-top-rules").empty();
    if (rules.length) {
      const $thead = $("<thead>").append(
        $("<tr>").append(
          $("<th>").attr("scope", "col").text(t("reports.table.rule", "Rule")),
          $("<th>")
            .attr("scope", "col")
            .text(t("reports.table.category", "Category")),
          $("<th>")
            .attr("scope", "col")
            .text(t("reports.table.fires", "Fires")),
        ),
      );
      const $tbody = $("<tbody>");
      rules.forEach((r) => {
        const fam = familyFor(r.rule_id);
        $tbody.append(
          $("<tr>").append(
            $("<td>").append(
              $("<span>").addClass("badge bg-danger").text(`CRS ${r.rule_id}`),
            ),
            $("<td>")
              .addClass(fam ? "" : "text-muted")
              .text(fam ? familyLabel(fam) : "—"),
            $("<td>").addClass("font-monospace").text(r.count),
          ),
        );
      });
      $rulesHost.append(
        $("<div>")
          .addClass("table-responsive")
          .append(
            $("<table>")
              .addClass("table table-sm align-middle mb-0")
              .append(
                $("<caption>")
                  .addClass("visually-hidden")
                  .text(
                    t(
                      "reports.card.top_rules.title",
                      "Top ModSecurity rules fired",
                    ),
                  ),
                $thead,
                $tbody,
              ),
          ),
      );
    } else {
      $rulesHost.append(
        emptyStateNode(
          t("reports.empty.rules", "No rule fired in this period"),
        ),
      );
    }

    // Attack families -- share of top-rule fires per family (see botCount comment above for
    // why bot activity isn't mixed into this rule-fire-based percentage).
    const present = Object.entries(familyCounts).filter(
      ([, count]) => count > 0,
    );
    if (window.BWTopTable) {
      window.BWTopTable.mount("reports-attack-families", {
        items: present
          .sort((a, b) => b[1] - a[1])
          .map(([fam, count]) => ({
            label: familyLabel(fam),
            count,
            pct: (count / (totalRuleFires || 1)) * 100,
          })),
        head: {
          label: t("reports.table.family", "Family"),
          share: t("tables.top.share", "Share"),
          value: t("reports.table.fires", "Fires"),
        },
        caption: t("reports.card.attack_families.title", "Attack families"),
        empty: emptyStateNode(
          t("reports.empty.families", "No known attack family in this period"),
        ),
      });
    }
  }

  // Exposed for the unit test that runs the slice logic under node.
  window.BWReportsPatterns = {
    shareSegments,
    familyFor,
    familyLabel,
    familyKeys: () => Object.keys(FAMILY),
    tally,
  };

  $(document).ready(function () {
    if (window.BWReportsDashboard) {
      window.BWReportsDashboard.onRangeChange(render);
    }
  });
})();
