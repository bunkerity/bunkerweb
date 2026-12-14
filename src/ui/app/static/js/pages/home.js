$(async function () {
  // Dynamic translation function that always uses the latest i18next state
  const t = (key, options = {}) => {
    if (typeof i18next !== "undefined" && i18next.isInitialized) {
      return i18next.t(key, options);
    }
    return key; // Fallback to key if i18next is not ready
  };

  var headingColor = config.colors.headingColor;
  var legendColor = config.colors.bodyColor;

  var theme = $("#theme").val();

  if (theme === "dark") {
    headingColor = config.colors.white;
    legendColor = config.colors.white;
  }

  // ======================= Async dashboard metrics =======================
  // The heavy world-map / blocked-IP donut / blocking-timeline series, the top-reasons
  // table and the unique-IP count are fetched from /home/metrics AFTER first paint (an
  // inline <script> in home.html kicks the request off into window.__homeMetricsPromise).
  // We await it here, at the very top of the ready handler, and write the JSON into the
  // hidden #*-data divs BEFORE the render code below reads them -- so every chart renders
  // exactly once, with real data, and no downstream renderer needs to change.
  function hideSpinner(wrapperId) {
    const wrapper = document.getElementById(wrapperId);
    if (wrapper) wrapper.classList.add("is-loaded");
  }

  // Read one hidden `#<id>` JSON island. A card the user hid is not rendered at all
  // (home.html gates it on `hidden_home_cards`), so the island is *absent*, and
  // `JSON.parse($("#missing").text())` is `JSON.parse("")` -> SyntaxError. Every read below
  // sits at the top level of this one `async function`, so a single throw takes every chart
  // after it with it and the surviving cards keep their spinners forever. Never parse an
  // island directly.
  function readIsland(id, fallback) {
    const el = document.getElementById(id);
    if (!el) return fallback;
    const raw = (el.textContent || "").trim();
    if (!raw) return fallback;
    try {
      return JSON.parse(raw);
    } catch (e) {
      console.warn(`Malformed data island #${id}:`, e);
      return fallback;
    }
  }

  const fmtCompact = (value) => {
    const n = Number(value) || 0;
    const compact = (value) =>
      window.bwChartLocale.number(value, { maximumFractionDigits: 1 });
    if (n >= 1e6) return compact(n / 1e6) + "M";
    if (n >= 1e3) return compact(n / 1e3) + "K";
    return String(n);
  };

  const i18nReady = () =>
    typeof i18next !== "undefined" && i18next.isInitialized;

  function updateHomeAsyncValues(metrics) {
    const uniqueIps = document.getElementById("home-unique-ips");
    if (uniqueIps)
      uniqueIps.textContent = fmtCompact(metrics.blocked_unique_ips || 0);

    // Country count caption: update data-i18n-options too so a later language switch
    // re-interpolates correctly via the global applyTranslations() pass.
    const countriesEl = document.getElementById("home-unique-ips-countries");
    if (countriesEl) {
      const count = metrics.countries_count || 0;
      countriesEl.setAttribute("data-i18n-options", JSON.stringify({ count }));
      countriesEl.textContent = i18nReady()
        ? i18next.t("dashboard.mini.across_countries", { count })
        : `across ${count} countries`;
    }

    // Top reasons as a ranked list. The reason string is the raw label the facet returned
    // (untrusted: top-table.js sets it as text); no plugin attribution is invented for it.
    const reasonsCard = document.getElementById("home-card-top-reasons");
    if (reasonsCard) {
      mountRanked(
        reasonsCard,
        (metrics.top_reasons || []).map((row) => ({
          label: String(row.reason),
          count: parseInt(row.count, 10) || 0,
        })),
        t("table.header.reason", "Reason"),
        t("dashboard.card.top_reasons.title"),
      );
      hideSpinner("requests-reasons-async");
    }
  }

  // One ranked-list card (components/ranked-list.html) drawn by top-table.js: the Top N
  // select and the Details dialog come with it; an empty list shows the shared empty state.
  function mountRanked(card, items, label, caption) {
    if (!window.BWTopTable) return;
    window.BWTopTable.mount(card, {
      items,
      head: {
        label,
        share: t("tables.top.share", "Share"),
        value: t("dashboard.chart.timeseries.series", "Blocked"),
      },
      caption,
      title: caption,
      closeLabel: t("button.close", "Close"),
      empty: window.BWEmptyState
        ? $(window.BWEmptyState.html({ kind: "items", size: "sm" }))
        : t("status.no_data", "No data"),
    });
  }

  let homeMetrics = null;
  try {
    homeMetrics = await (window.__homeMetricsPromise || Promise.resolve(null));
  } catch (e) {
    homeMetrics = null;
  }
  const homeMetricsOk = !!(homeMetrics && homeMetrics.status === "success");
  if (homeMetricsOk) {
    const setChartData = (id, value) => {
      const el = document.getElementById(id);
      if (el) el.textContent = JSON.stringify(value || {});
    };
    setChartData("requests-map-data", homeMetrics.request_countries);
    setChartData("requests-ips-data", homeMetrics.request_ips);
    setChartData("requests-blocking-data", homeMetrics.time_buckets);
  }
  updateHomeAsyncValues(homeMetricsOk ? homeMetrics : {});
  // =======================================================================

  // Requests countries map

  const requestsMapData = readIsland("requests-map-data", {});

  // Initialize the map — no tile layer, ocean is a flat brand-tinted surface
  // sourced from --bw-map-ocean in overrides.css.
  const baseUrl = window.location.href.split("/home")[0];
  // Absent when the user hid the world-map card. `L.map()` on a missing element throws, so
  // every leaflet call below is gated on this rather than re-checking the element each time.
  const mapMount = document.getElementById("requests-map");
  const map = !mapMount
    ? null
    : L.map("requests-map", {
        minZoom: 2,
        maxZoom: 4,
        center: [30, 10],
        zoom: 2,
        worldCopyJump: false,
        zoomControl: true,
        attributionControl: false,
        maxBounds: [
          [-85, -180],
          [85, 180],
        ],
        maxBoundsViscosity: 1.0,
      });

  // Read the brand-driven choropleth palette from CSS so the map flips with
  // data-bs-theme without any JS recompute.
  const mapCssVar = (name, fallback) => {
    const value = getComputedStyle(document.documentElement)
      .getPropertyValue(name)
      .trim();
    return value || fallback;
  };

  // Palette values are mutable so a data-bs-theme flip can hot-swap them
  // without a full page reload (see MutationObserver near the bottom).
  let noDataColor = mapCssVar("--bw-map-land", "#d9dfe4");
  let landBorderColor = mapCssVar("--bw-map-land-border", "#7c8890");
  let borderColor = mapCssVar("--bw-map-border", "#ffffff");
  let mapSteps = [
    mapCssVar("--bw-map-step-1", "#6a8999"),
    mapCssVar("--bw-map-step-2", "#3f6c88"),
    mapCssVar("--bw-map-step-3", "#215778"),
    mapCssVar("--bw-map-step-4", "#114360"),
    mapCssVar("--bw-map-step-5", "#0b354a"),
  ];

  function refreshPalette() {
    noDataColor = mapCssVar("--bw-map-land", "#d9dfe4");
    landBorderColor = mapCssVar("--bw-map-land-border", "#7c8890");
    borderColor = mapCssVar("--bw-map-border", "#ffffff");
    mapSteps = [
      mapCssVar("--bw-map-step-1", "#6a8999"),
      mapCssVar("--bw-map-step-2", "#3f6c88"),
      mapCssVar("--bw-map-step-3", "#215778"),
      mapCssVar("--bw-map-step-4", "#114360"),
      mapCssVar("--bw-map-step-5", "#0b354a"),
    ];
  }

  const blockedValues = Object.values(requestsMapData)
    .map((item) => parseInt(item?.blocked ?? 0, 10))
    .filter((value) => Number.isFinite(value) && value > 0);

  function niceStep(value) {
    const magnitude = Math.pow(10, Math.floor(Math.log10(value)));
    const residual = value / magnitude;
    if (residual <= 1) return 1 * magnitude;
    if (residual <= 2) return 2 * magnitude;
    if (residual <= 5) return 5 * magnitude;
    return 10 * magnitude;
  }

  function buildLegendGrades(values) {
    if (!values.length) {
      return [0, 1];
    }

    const maxValue = Math.max(...values);
    const targetBuckets = 5;
    const step = Math.max(1, Math.round(niceStep(maxValue / targetBuckets)));
    const grades = [0];

    for (let current = step; current < maxValue; current += step) {
      grades.push(current);
    }

    if (grades[grades.length - 1] !== maxValue) {
      grades.push(maxValue);
    }

    return grades;
  }

  const legendGrades = buildLegendGrades(blockedValues);

  // Country names come with the map geometry (ISO code -> name), filled as it loads.
  const countryNames = {};

  // Map Details: every country with blocked requests, its count and its share. Trend and
  // top ASN per country have no backend, so they are not shown.
  function openMapDetail() {
    if (!window.BWModalTable) return;
    const rows = Object.entries(requestsMapData)
      .map(([code, stats]) => ({
        code,
        blocked: parseInt(stats?.blocked ?? 0, 10) || 0,
      }))
      .filter((row) => row.blocked > 0)
      .sort((a, b) => b.blocked - a.blocked)
      .map((row, index) => ({
        ...row,
        rank: index + 1,
        name: countryNames[row.code] || row.code,
      }));
    const total = rows.reduce((sum, row) => sum + row.blocked, 0);
    const share = (row) => {
      const pct = total ? Math.round((row.blocked / total) * 1000) / 10 : 0;
      const wrap = document.createElement("div");
      wrap.className = "bw-share";
      const bar = document.createElement("div");
      bar.className = "bw-share-bar";
      const fill = document.createElement("i");
      fill.style.width = `${pct}%`;
      bar.appendChild(fill);
      const text = document.createElement("span");
      text.className = "bw-share-pct";
      text.textContent = `${window.bwChartLocale.number(pct)}%`;
      wrap.append(bar, text);
      return wrap;
    };
    // Flag or ISO code, as the user chose in Profile; the name is escaped by BWCountryFlag.html().
    // Without the component (a page that did not load it) the name alone is shown, as text.
    const countryCell = (row) => {
      if (!window.BWCountryFlag) return row.name;
      const host = document.createElement("span");
      host.innerHTML = window.BWCountryFlag.html(row.code, {
        name: row.name,
        tooltip: false,
      });
      return host.firstElementChild || row.name;
    };
    window.BWModalTable.open({
      title: t("dashboard.chart.blocked_request_countries.title"),
      rows,
      search: (row) => `${row.name} ${row.code}`,
      closeLabel: t("button.close", "Close"),
      columns: [
        {
          label: "#",
          width: "3.25rem",
          className: "bw-top-rank",
          cell: (row) => String(row.rank),
        },
        {
          label: t("table.header.country", "Country"),
          cell: countryCell,
        },
        {
          label: t("dashboard.chart.timeseries.series", "Blocked"),
          width: "8rem",
          className: "text-end font-monospace",
          cell: (row) => formatNumber(row.blocked),
        },
        { label: t("tables.top.share", "Share"), width: "36%", cell: share },
      ],
    });
  }

  const mapDetailButton = document.querySelector("[data-map-detail]");
  if (mapDetailButton && window.BWModalTable && blockedValues.length) {
    mapDetailButton.hidden = false;
    mapDetailButton.addEventListener("click", openMapDetail);
  }

  // One whole sentence per kind and number: the noun is part of the translation, never spliced in.
  function tooltipCount(kind, value) {
    const count = formatNumber(value);
    if (kind === "requests") {
      return value === 1
        ? t("dashboard.chart.tooltip.requests_one", {
            count,
            defaultValue: "{{count}} request",
          })
        : t("dashboard.chart.tooltip.requests_other", {
            count,
            defaultValue: "{{count}} requests",
          });
    }
    return value === 1
      ? t("dashboard.chart.tooltip.blocked_one", {
          count,
          defaultValue: "{{count}} blocked",
        })
      : t("dashboard.chart.tooltip.blocked_other", {
          count,
          defaultValue: "{{count}} blocked",
        });
  }

  function formatNumber(value) {
    return window.bwChartLocale.number(value);
  }

  function getChartGridBorderColor() {
    return theme === "dark"
      ? "rgba(181, 206, 226, 0.18)"
      : "rgba(92, 114, 137, 0.16)";
  }

  // Discrete 5-step brand ramp pulled from CSS. Bucket count tracks the grade
  // builder (max 5 buckets), so indexing never walks off the palette.
  function buildColorRamp(steps) {
    if (steps <= 1) return [mapSteps[mapSteps.length - 1]];
    if (steps >= mapSteps.length) return mapSteps.slice();
    // Even stride across the full palette so sparse datasets still span
    // light→dark rather than clustering at the light end.
    const stride = (mapSteps.length - 1) / (steps - 1);
    const ramp = [];
    for (let i = 0; i < steps; i++) {
      ramp.push(mapSteps[Math.round(i * stride)]);
    }
    return ramp;
  }

  let colorRamp = buildColorRamp(Math.max(legendGrades.length - 1, 1));

  // Function to get color based on blocked requests value
  function getColor(d) {
    if (d == null || d === 0) {
      return noDataColor;
    }

    for (let i = legendGrades.length - 1; i > 0; i--) {
      if (d >= legendGrades[i]) {
        return colorRamp[Math.min(i, colorRamp.length - 1)];
      }
    }

    return colorRamp[0];
  }

  // Function to style each feature
  function style(feature) {
    const blockedValue = feature.properties.value;
    const hasData = blockedValue > 0;

    return {
      fillColor: getColor(blockedValue),
      // Data countries get a bright hairline (brand border) so adjacent fills
      // don't bleed. No-data countries get a darker land-border that carries
      // the WCAG 1.4.11 shape cue for their subtle fill.
      weight: hasData ? 0.6 : 0.5,
      opacity: 1,
      color: hasData ? borderColor : landBorderColor,
      dashArray: "",
      fillOpacity: hasData ? 0.95 : 1,
      // No-data countries are visual-only: opt them out of Leaflet's pointer
      // events so the cursor stays default and no listeners fire.
      interactive: hasData,
    };
  }

  // Hover state — lift the country with a crisp brand-tinted outline rather
  // than the previous dashed white + grey stroke combo.
  function highlightFeature(e) {
    const layer = e.target;
    layer.setStyle({
      weight: 1.6,
      color: mapSteps[mapSteps.length - 1],
      fillOpacity: 1,
    });
    layer.bringToFront();
  }

  function resetHighlight(e) {
    geojson.resetStyle(e.target);
  }

  function zoomToFeature(e) {
    map.fitBounds(e.target.getBounds());
  }

  // Format the per-country tooltip. Only emitted for countries with blocks —
  // no-data countries stay silent on hover for a calmer cursor journey.
  function tooltipHtml(props) {
    const name = props?.ADMIN || props?.name || "—";
    const count = props?.blocked ?? 0;
    const countStr = Number.isFinite(count)
      ? window.bwChartLocale.number(count)
      : "0";
    return `
      <div class="bw-map-tooltip__name">${name}</div>
      <div class="bw-map-tooltip__row">
        <span class="bw-map-tooltip__label">${t("dashboard.map.blocked_requests")}</span>
        <span class="bw-map-tooltip__value">${countStr}</span>
      </div>`;
  }

  function onEachFeature(feature, layer) {
    // No-data countries are fully inert: no tooltip, no hover outline, no
    // click-to-zoom — hovering them shouldn't promise interactivity that
    // leads nowhere.
    if ((feature.properties.blocked ?? 0) <= 0) return;

    layer.bindTooltip(() => tooltipHtml(feature.properties), {
      sticky: true,
      direction: "top",
      offset: L.point(0, -6),
      className: "bw-map-tooltip",
      opacity: 1,
    });
    layer.on({
      mouseover: highlightFeature,
      mouseout: resetHighlight,
      click: zoomToFeature,
    });
  }

  let geojson;

  // Cache for geo data
  const geoDataCache = {
    topojson: null,
    geojson: null,
  };

  // IndexedDB helper functions
  const dbName = "BunkerWebGeoData";
  const dbVersion = 1;
  const storeName = "geoData";

  function openDB() {
    return new Promise((resolve, reject) => {
      const request = indexedDB.open(dbName, dbVersion);

      request.onerror = () => reject(request.error);
      request.onsuccess = () => resolve(request.result);

      request.onupgradeneeded = (event) => {
        const db = event.target.result;
        if (!db.objectStoreNames.contains(storeName)) {
          db.createObjectStore(storeName, { keyPath: "key" });
        }
      };
    });
  }

  async function getFromIndexedDB(key) {
    try {
      const db = await openDB();
      const transaction = db.transaction([storeName], "readonly");
      const store = transaction.objectStore(storeName);
      const request = store.get(key);

      return new Promise((resolve, reject) => {
        request.onerror = () => reject(request.error);
        request.onsuccess = () => resolve(request.result?.data);
      });
    } catch (e) {
      console.warn("IndexedDB get failed:", e);
      return null;
    }
  }

  async function setToIndexedDB(key, data) {
    try {
      const db = await openDB();
      const transaction = db.transaction([storeName], "readwrite");
      const store = transaction.objectStore(storeName);
      const request = store.put({ key, data });

      return new Promise((resolve, reject) => {
        request.onerror = () => reject(request.error);
        request.onsuccess = () => resolve(true);
      });
    } catch (e) {
      console.warn("IndexedDB set failed:", e);
      return false;
    }
  }

  async function getCachedData(key) {
    // Try localStorage first (faster)
    try {
      const cached = localStorage.getItem(key);
      if (cached) {
        return JSON.parse(cached);
      }
    } catch (e) {
      console.warn("localStorage get failed, trying IndexedDB:", e);
      localStorage.removeItem(key);
    }

    // Fallback to IndexedDB
    return await getFromIndexedDB(key);
  }

  async function setCachedData(key, data) {
    const dataString = JSON.stringify(data);
    const dataSize = new Blob([dataString]).size;

    // Try localStorage first for smaller data (< 1MB)
    if (dataSize < 1024 * 1024) {
      try {
        localStorage.setItem(key, dataString);
        return true;
      } catch (e) {
        console.warn("localStorage quota exceeded, using IndexedDB:", e);
      }
    }

    // Use IndexedDB for larger data or when localStorage fails
    return await setToIndexedDB(key, data);
  }

  // Generic helper function to load and cache geo data
  async function loadAndCacheGeoData(
    cacheKey,
    memoryCache,
    url,
    processFn,
    fallbackFn = null,
  ) {
    // Check if data is already in memory cache
    if (memoryCache) {
      processFn(memoryCache);
      return;
    }

    // Try to load from persistent cache first
    const cachedData = await getCachedData(cacheKey);
    if (cachedData) {
      try {
        // Update memory cache
        if (cacheKey.includes("topojson")) {
          geoDataCache.topojson = cachedData;
        } else {
          geoDataCache.geojson = cachedData;
        }
        processFn(cachedData);
        return;
      } catch (e) {
        console.warn(`Failed to parse cached ${cacheKey} data`);
      }
    }

    // Load data from server
    $.getJSON(url, async (data) => {
      // Update memory cache
      if (cacheKey.includes("topojson")) {
        geoDataCache.topojson = data;
      } else {
        geoDataCache.geojson = data;
      }

      // Cache the data
      const cached = await setCachedData(cacheKey, data);
      if (!cached) {
        console.warn(`Failed to cache ${cacheKey} data`);
      }
      processFn(data);
    }).fail(function () {
      if (fallbackFn) {
        fallbackFn();
      }
    });
  }

  // Function to load and cache geo data
  async function loadGeoData() {
    await loadAndCacheGeoData(
      "bunkerweb_topojson_data",
      geoDataCache.topojson,
      `${baseUrl}/json/countries.topojson`,
      processTopoJSONData,
      loadGeoJSONFallback,
    );
  }

  // Function to process TopoJSON data
  function processTopoJSONData(topojsonData) {
    // Convert TopoJSON to GeoJSON
    const geojsonData = topojson.feature(
      topojsonData,
      topojsonData.objects.countries,
    );

    // Assign value to each country from requestsMapData
    geojsonData.features.forEach((feature) => {
      const isoCode = feature.properties.ISO_A2;
      const requestStats = requestsMapData[isoCode] || {};
      feature.properties.value = requestStats["blocked"] || 0; // Assign 0 if not found
      feature.properties.blocked = requestStats["blocked"] || 0; // Assign 0 if not found
      countryNames[isoCode] = feature.properties.ADMIN || isoCode;
    });

    // Replace the previous layer so old geometry/event listeners can be GC'ed.
    if (geojson) {
      map.removeLayer(geojson);
      geojson = null;
    }

    // Add GeoJSON layer to the map once the file is loaded
    geojson = L.geoJson(geojsonData, {
      style: style,
      onEachFeature: onEachFeature,
    }).addTo(map);
    hideSpinner("requests-map-async");
  }

  // Function to load GeoJSON as fallback
  async function loadGeoJSONFallback() {
    console.warn("Failed to load TopoJSON, falling back to GeoJSON");
    await loadAndCacheGeoData(
      "bunkerweb_geojson_data",
      geoDataCache.geojson,
      `${baseUrl}/json/countries.geojson`,
      processGeoJSONData,
    );
  }

  // Function to process GeoJSON data
  function processGeoJSONData(geojsonData) {
    geojsonData.features.forEach((feature) => {
      const isoCode = feature.properties.ISO_A2;
      const requestStats = requestsMapData[isoCode] || {};
      feature.properties.value = requestStats["blocked"] || 0;
      feature.properties.blocked = requestStats["blocked"] || 0;
      countryNames[isoCode] = feature.properties.ADMIN || isoCode;
    });

    if (geojson) {
      map.removeLayer(geojson);
      geojson = null;
    }

    geojson = L.geoJson(geojsonData, {
      style: style,
      onEachFeature: onEachFeature,
    }).addTo(map);
    hideSpinner("requests-map-async");
  }

  // Initialize geo data loading
  if (map) loadGeoData();

  // Add a legend to the map
  const legend = L.control({ position: "bottomright" });

  legend.onAdd = function () {
    const div = L.DomUtil.create("div", "legend map-legend shadow-sm");
    const grades = legendGrades;
    const bucketRows = [];

    // When there's no blocked traffic the grade builder falls back to [0, 1],
    // which would render a meaningless "1–1" bucket. Skip the buckets entirely
    // in that case and show only the "No data" chip.
    const hasBlockedTraffic = blockedValues.length > 0;

    if (hasBlockedTraffic && grades.length > 1) {
      for (let i = 0; i < grades.length - 1; i++) {
        const from = grades[i];
        const to = grades[i + 1];
        const labelFrom = from === 0 ? 1 : from;
        const range = `${formatNumber(labelFrom)}–${formatNumber(to)}`;
        const swatch = colorRamp[Math.min(i, colorRamp.length - 1)];
        bucketRows.push(`
          <div class="map-legend__swatch">
            <span class="map-legend__chip" style="background:${swatch}"></span>
            <span class="map-legend__range">${range}</span>
          </div>
        `);
      }
    }

    // Emit data-i18n attributes so the global applyTranslations() pass
    // resolves labels even when the legend is built before i18next is ready.
    div.innerHTML = `
      <div class="map-legend__title" data-i18n="dashboard.map.legend">${t("dashboard.map.legend")}</div>
      <div class="map-legend__swatches">
        <div class="map-legend__swatch map-legend__swatch--muted">
          <span class="map-legend__chip" style="background:${noDataColor}"></span>
          <span class="map-legend__range" data-i18n="dashboard.map.no_data">${t("dashboard.map.no_data")}</span>
        </div>
        ${bucketRows.join("")}
      </div>
    `;

    return div;
  };

  if (map) legend.addTo(map);

  // Re-render the legend when i18next initializes later or the user switches
  // language — Leaflet controls don't participate in the global data-i18n walk
  // automatically when built before translations load.
  const rerenderLegend = () => {
    if (!map) return;
    legend.remove();
    legend.addTo(map);
  };
  if (typeof i18next !== "undefined") {
    if (!i18next.isInitialized) i18next.on("initialized", rerenderLegend);
    i18next.on("languageChanged", rerenderLegend);
  }

  // Re-theme the map when the user toggles light/dark. SVG fills are set
  // inline from CSS vars at build time, so a pure CSS switch leaves the paths
  // frozen in the previous palette until the page reloads. Re-reading the
  // tokens and calling setStyle() flushes fresh fills without a reload.
  const applyTheme = () => {
    refreshPalette();
    colorRamp = buildColorRamp(Math.max(legendGrades.length - 1, 1));
    if (geojson) geojson.setStyle(style);
    rerenderLegend();
  };
  new MutationObserver(applyTheme).observe(document.documentElement, {
    attributes: true,
    attributeFilter: ["data-bs-theme", "class"],
  });

  // Blocking timeline raw data.
  const blockingData = readIsland("requests-blocking-data", {});

  // Requests stats chart

  const requestsDataRaw = readIsland("requests-stats-data", {});
  const requestStatusEntries = Object.entries(requestsDataRaw)
    .map(([status, count]) => [String(status), parseInt(count, 10) || 0])
    .filter(([, count]) => count > 0);

  const requestsData = Object.fromEntries(requestStatusEntries);
  const requestStatusCodes = requestStatusEntries.map(([status]) => status);
  const requestStatusSeries = requestStatusEntries.map(([, count]) => count);

  const okColor = () => mapCssVar("--bs-bw-green", "#2eac68");

  function getStatusColor(statusCodeRaw) {
    const statusCode = parseInt(statusCodeRaw, 10);
    if (!Number.isFinite(statusCode)) {
      return "#8592a3"; // neutral
    }

    // Explicit mappings requested
    if (statusCode >= 200 && statusCode < 300) return okColor(); // allowed: brand green
    if (statusCode === 403) return "#ff3e1d"; // red
    if (statusCode === 429) return "#ffab00"; // yellow

    // Fallback by status class
    if (statusCode >= 500) return "#d7263d"; // dark red
    if (statusCode >= 400) return "#ff6b6b"; // light red
    if (statusCode >= 300) return "#03c3ec"; // blue
    if (statusCode >= 100) return "#8a8d93"; // gray
    return "#8592a3";
  }

  function getStatusLabel(statusCodeRaw) {
    const statusCode = parseInt(statusCodeRaw, 10);
    if (!Number.isFinite(statusCode)) {
      return String(statusCodeRaw);
    }
    // Every label is a catalog entry; the English text is the fallback beside it.
    const namedStatuses = {
      200: t("dashboard.chart.request_status.http_200", "200 OK"),
      301: t("dashboard.chart.request_status.http_301", "301 Moved"),
      302: t("dashboard.chart.request_status.http_302", "302 Redirect"),
      304: t("dashboard.chart.request_status.http_304", "304 Not Modified"),
      401: t("dashboard.chart.request_status.http_401", "401 Unauthorized"),
      403: t("dashboard.chart.request_status.http_403", "403 Blocked"),
      404: t("dashboard.chart.request_status.http_404", "404 Not Found"),
      429: t("dashboard.chart.request_status.http_429", "429 Rate Limited"),
    };
    if (namedStatuses[statusCode]) return namedStatuses[statusCode];
    const code = { code: statusCode };
    if (statusCode >= 500)
      return t("dashboard.chart.request_status.class_5xx", {
        defaultValue: "{{code}} Server Error",
        ...code,
      });
    if (statusCode >= 400)
      return t("dashboard.chart.request_status.class_4xx", {
        defaultValue: "{{code}} Client Error",
        ...code,
      });
    if (statusCode >= 300)
      return t("dashboard.chart.request_status.class_3xx", {
        defaultValue: "{{code}} Redirect",
        ...code,
      });
    if (statusCode >= 200)
      return t("dashboard.chart.request_status.class_2xx", {
        defaultValue: "{{code}} Success",
        ...code,
      });
    return t("dashboard.chart.request_status.class_other", {
      defaultValue: "HTTP {{code}}",
      ...code,
    });
  }

  const requestStatusLabels = requestStatusCodes.map((statusCode) =>
    getStatusLabel(statusCode),
  );

  const requestStatusColors = requestStatusCodes.map((statusCode) =>
    getStatusColor(statusCode),
  );

  // Ensure each value is properly converted to a number
  const totalRequests = requestStatusSeries.reduce(
    (acc, curr) => acc + parseInt(curr, 10), // Parse as integer
    0, // Initial value for the accumulator
  );

  const blockedRequests = Object.keys(requestsData).reduce((acc, key) => {
    if (["403", "429", "444"].includes(key)) {
      acc += parseInt(requestsData[key], 10); // Parse blocked requests as integer
    }
    return acc;
  }, 0); // Initial value for blocked requests accumulator

  // Request status distribution as one stacked bar: a headline (blocked share, the same
  // figure as the status band), one 100% bar and a key with each code's count and share.
  // Each code keeps its own segment and its raw count: nothing is regrouped or relabelled
  // as blocked. Built with DOM APIs only.
  function renderStatsChart() {
    // Absent when the status-code card is hidden.
    if (!document.querySelector("#requests-stats")) return;
    const host = document.getElementById("requests-stats");
    host.textContent = "";
    if (!totalRequests) {
      if (window.BWEmptyState) {
        host.innerHTML = window.BWEmptyState.html({
          kind: "chart",
          size: "sm",
          icon: "bx-bar-chart-alt-2",
        });
      } else {
        host.textContent = t("status.no_data", "No data");
      }
      return;
    }
    const share = (value) =>
      window.bwChartLocale.fixed((value / totalRequests) * 100) + "%";
    const node = (tag, className, text) => {
      const element = document.createElement(tag);
      if (className) element.className = className;
      if (text !== undefined) element.textContent = text;
      return element;
    };

    const head = node("div", "hc-stack-head");
    head.append(
      node("span", "hc-stack-val don-jose", share(blockedRequests)),
      node("span", "hc-stack-lbl", t("dashboard.chart.request_status.blocked")),
    );

    const bar = node("div", "hc-stack-bar");
    bar.setAttribute("aria-hidden", "true");
    const key = node("ul", "hc-stack-key");
    requestStatusCodes.forEach((code, index) => {
      const value = requestStatusSeries[index];
      const color = requestStatusColors[index];
      const label = requestStatusLabels[index];
      const segment = node("i");
      segment.style.flexGrow = String(value);
      segment.style.background = color;
      segment.title = `${label} · ${share(value)}`;
      bar.appendChild(segment);

      const item = node("li");
      const dot = node("span", "hc-dot");
      dot.style.background = color;
      dot.setAttribute("aria-hidden", "true");
      item.append(
        dot,
        node("span", "hc-k", label),
        node("span", "hc-v", formatNumber(value)),
        node("span", "hc-p", share(value)),
      );
      key.appendChild(item);
    });

    const stack = node("div", "hc-stack");
    stack.append(head, bar, key);
    host.appendChild(stack);
  }

  renderStatsChart();

  // Top blocked IPs as a ranked list (the backend already sends only the top blocked IPs;
  // the sort is a safety net).
  function renderIpsList() {
    const card = document.getElementById("home-card-top-ips");
    if (!card) return;
    const getBlockedCount = (entry) => {
      if (entry && typeof entry === "object") {
        return parseInt(entry.blocked || 0, 10) || 0;
      }
      return parseInt(entry || 0, 10) || 0;
    };
    const items = Object.entries(readIsland("requests-ips-data", {}))
      .map(([ip, entry]) => ({ label: ip, count: getBlockedCount(entry) }))
      .filter((item) => item.count > 0)
      .sort((a, b) => b.count - a.count);
    mountRanked(
      card,
      items,
      t("threatmap.col_ip", "IP address"),
      t("dashboard.chart.top_blocked_ips.title"),
    );
  }

  renderIpsList();

  // Requests Blocking status

  const blockingSeriesData = Object.entries(blockingData)
    .map(([timestamp, value]) => ({
      x: new Date(timestamp).getTime(),
      y: parseInt(value, 10) || 0,
    }))
    .filter((point) => Number.isFinite(point.x) && Number.isFinite(point.y))
    .sort((a, b) => a.x - b.x);

  const blockingSpan = blockingSeriesData.length
    ? blockingSeriesData[blockingSeriesData.length - 1].x -
      blockingSeriesData[0].x
    : 0;
  // Beyond two days the axis prints one day per label: one tick per day, so no day prints twice.
  const blockingTickAmount =
    blockingSpan > 2 * 86400000
      ? Math.max(2, Math.min(12, Math.round(blockingSpan / 86400000)))
      : blockingSeriesData.length > 96
        ? 12
        : Math.min(12, Math.max(4, Math.floor(blockingSeriesData.length / 8)));
  const blockingSeries = [
    {
      name: t("dashboard.chart.blocking_status.blocked_requests"),
      data: blockingSeriesData,
    },
  ];
  const blockingLineColor = getStatusColor(403);
  const peakBlockingPoint =
    blockingSeriesData.length > 0
      ? blockingSeriesData.reduce((maxPoint, currentPoint) =>
          currentPoint.y > maxPoint.y ? currentPoint : maxPoint,
        )
      : null;

  var blockingChart;

  function renderBlockingStatus() {
    // Absent when the blocking-timeline card is hidden.
    if (!document.querySelector("#requests-blocking")) return;
    const markerStrokeColor = theme === "dark" ? "#162430" : "#ffffff";
    const chartGridBorderColor = getChartGridBorderColor();

    const blockingOptions = {
      chart: {
        type: "line",
        width: "100%",
        height: 400,
        toolbar: {
          show: false,
        },
        zoom: {
          enabled: false,
        },
        animations: {
          enabled: !window.bwPrefersReducedMotion(),
          easing: "easeinout",
          speed: 520,
        },
        fontFamily: "Public Sans, sans-serif",
      },
      // No chart title: the card header already names this chart, and a second
      // "Blocked requests over time" made it read like the timeline card above.
      series: blockingSeries,
      colors: [blockingLineColor],
      stroke: {
        curve: "straight",
        width: 2.8,
        lineCap: "round",
      },
      markers: {
        size: 0,
        hover: {
          size: 6,
          sizeOffset: 2,
        },
      },
      dataLabels: {
        enabled: false,
      },
      tooltip: {
        theme: theme,
        fillSeriesColor: false,
        shared: false,
        intersect: false,
        custom: function ({ series, seriesIndex, dataPointIndex, w }) {
          const value = parseInt(series[seriesIndex][dataPointIndex], 10) || 0;
          const timestamp =
            w?.globals?.seriesX?.[seriesIndex]?.[dataPointIndex];
          const dateLabel = timestamp
            ? window.bwChartLocale.format(new Date(timestamp))
            : "";

          return `
            <div class="home-chart-tooltip">
              <div class="home-chart-tooltip__row">
                <span class="home-chart-tooltip__dot" style="background:${blockingLineColor}"></span>
                <strong>${dateLabel || t("dashboard.chart.blocking_status.time")}</strong>
              </div>
              <div class="home-chart-tooltip__metrics">
                <span>${tooltipCount("blocked", value)}</span>
              </div>
            </div>
          `;
        },
      },
      annotations: peakBlockingPoint
        ? {
            points: [
              {
                x: peakBlockingPoint.x,
                y: peakBlockingPoint.y,
                marker: {
                  size: 4,
                  fillColor: blockingLineColor,
                  strokeColor: markerStrokeColor,
                  strokeWidth: 2,
                },
              },
            ],
          }
        : undefined,
      xaxis: {
        type: "datetime",
        tickAmount: blockingTickAmount,
        tooltip: {
          enabled: false,
        },
        // At most ~12 short labels, never rotated (the bans timeline does the same): the hour
        // within two days, the day beyond. The tooltip keeps the full date and time.
        labels: {
          datetimeUTC: false,
          formatter: (_value, timestamp) =>
            window.bwChartLocale.format(
              new Date(timestamp),
              blockingSpan <= 2 * 86400000
                ? { hour: "2-digit", minute: "2-digit" }
                : { month: "short", day: "numeric" },
            ),
          rotate: 0,
          hideOverlappingLabels: true,
          style: {
            colors: headingColor,
            fontFamily: "Public Sans, sans-serif",
          },
        },
        title: {
          text: t("dashboard.chart.blocking_status.time"),
          style: {
            color: headingColor,
            fontFamily: "Public Sans, sans-serif",
          },
        },
      },
      yaxis: {
        min: 0,
        forceNiceScale: true,
        title: {
          text: t("dashboard.chart.blocking_status.count"),
          style: {
            color: headingColor,
            fontFamily: "Public Sans, sans-serif",
          },
        },
        labels: {
          formatter: function (value) {
            return formatNumber(Math.round(value || 0));
          },
          style: {
            colors: headingColor,
            fontFamily: "Public Sans, sans-serif",
          },
        },
      },
      legend: {
        show: false,
        fontFamily: "Public Sans, sans-serif",
      },
      noData: {
        text: t("status.no_data"),
      },
      grid: {
        borderColor: chartGridBorderColor,
        strokeDashArray: 4,
        padding: {
          top: 0,
          bottom: 0,
          right: 15,
        },
      },
      states: {
        hover: {
          filter: { type: "none" },
        },
        active: {
          filter: { type: "none" },
        },
      },
      responsive: [
        {
          breakpoint: 480,
          options: {
            chart: {
              width: "100%",
            },
            legend: {
              position: "bottom",
              labels: {
                color: legendColor,
              },
            },
          },
        },
      ],
    };

    blockingChart = new ApexCharts(
      document.querySelector("#requests-blocking"),
      blockingOptions,
    );
    blockingChart.render();
  }

  renderBlockingStatus();
  hideSpinner("requests-ips-async");
  hideSpinner("requests-blocking-async");

  // Handle theme changes and language changes for charts
  function updateChartsWithTranslations() {
    // Update theme colors first
    theme = $("#theme").val();
    headingColor = config.colors.headingColor;
    legendColor = config.colors.bodyColor;
    if (theme === "dark") {
      headingColor = config.colors.white;
      legendColor = config.colors.white;
    }

    // The stacked bar and the ranked list are plain DOM: redraw them with the new labels.
    try {
      renderStatsChart();
    } catch (error) {
      console.warn("Error updating requests chart:", error);
    }

    try {
      renderIpsList();
    } catch (error) {
      console.warn("Error updating IPs chart:", error);
    }

    try {
      if (blockingChart) {
        blockingChart.destroy();
        blockingChart = null;
      }
      renderBlockingStatus();
    } catch (error) {
      console.warn("Error updating blocking chart:", error);
    }

    // Update map labels
    if (map) {
      try {
        // Remove and re-add legend to update translations
        if (legend) {
          map.removeControl(legend);
          legend.addTo(map);
        }
      } catch (error) {
        console.warn("Error updating map labels:", error);
      }
    }
  }

  // Create debounced version of the update function
  const debouncedUpdateCharts = debounce(updateChartsWithTranslations, 100);

  $("#dark-mode-toggle").on("change", function () {
    setTimeout(() => {
      debouncedUpdateCharts();
    }, 30);
  });

  // Listen for language changes and update charts
  function setupLanguageChangeListener() {
    if (typeof i18next !== "undefined" && i18next.isInitialized) {
      i18next.off("languageChanged", debouncedUpdateCharts); // Remove existing listener to prevent duplicates
      i18next.on("languageChanged", () => {
        debouncedUpdateCharts();
      });
    }
  }

  setupLanguageChangeListener();
  debouncedUpdateCharts();
});
