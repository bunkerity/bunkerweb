// Live multi-source log dashboard (the /logs landing when no file is selected).
// One merged EventSource → /logs/stream/multi. All DOM is built with
// textContent (log lines carry attacker-influenced content — never innerHTML).
import {
  levelOf,
  classifyLine,
  parseLeadingTs,
  leadingTimestampLength,
  levelTagSpan,
} from "./logs-classify.js";

(function () {
  const stream = document.getElementById("log-stream");
  if (!stream) return; // ACE viewer mode (a file is selected) — nothing to do.

  const t =
    typeof i18next !== "undefined"
      ? i18next.t
      : (key, fallback, options) => {
          let translated = fallback || key;
          if (options) {
            for (const k in options) {
              translated = translated.replace(`{{${k}}}`, options[k]);
            }
          }
          return translated;
        };

  // Bound both DOM work per tick and retained history on busy debug streams.
  const MAX_LOG_LINES = 1000;
  const sources = (stream.dataset.sources || "")
    .split(",")
    .map((s) => s.trim())
    .filter(Boolean);

  // Model: {text, ts} records. Backfill is timestamp-sorted once; live appends
  // land on the end in arrival order.
  let lines = [];
  let levelFilter = "all"; // all | errors | security
  let grepQuery = "";
  let paused = false;
  let eventSource = null;
  let dropped = 0;
  let renderTimer = null;
  let forceBottom = false;
  // Order drawn: "asc" is oldest first with the view following the bottom (how this page always
  // behaved), "desc" is newest first with the view following the top. The model above never
  // changes: only what renderAll() draws, and the choice sticks for the session.
  let order = "asc";
  try {
    if (window.sessionStorage.getItem("bw_log_order") === "desc")
      order = "desc";
  } catch (e) {
    /* storage blocked: the default order */
  }

  // Whole line is tinted by its detected level (kit .lg-* palette). levelOf's
  // pre-quote-prefix guard means an injected "[ERROR]" in a URL can't spoof it.
  function levelClass(text) {
    const lv = levelOf(text);
    if (lv === "critical" || lv === "error") return "lg-err";
    if (lv === "warning") return "lg-warn";
    if (lv === "notice" || lv === "info") return "lg-info";
    if (lv === "debug") return "lg-dim";
    return "";
  }

  function passesFilter(text) {
    if (levelFilter !== "all") {
      const sev = classifyLine(text); // "error" | "warning" | null
      if (levelFilter === "security" && sev !== "error") return false;
      if (levelFilter === "errors" && sev === null) return false;
    }
    if (grepQuery && !text.toLowerCase().includes(grepQuery)) return false;
    return true;
  }

  // The timestamp and the level tag get their own spans so the terminal can dim the
  // first and weigh the second. A line the classifiers cannot split stays one plain text node:
  // every unknown format keeps rendering exactly as before. Text is only ever a text node.
  function lineEl(text) {
    const div = document.createElement("div");
    const cls = levelClass(text);
    if (cls) div.className = cls;
    const stampLength = leadingTimestampLength(text);
    const tag = levelTagSpan(text);
    const cuts = [];
    if (stampLength) cuts.push([0, stampLength, "lg-time"]);
    if (tag && tag[0] >= stampLength) cuts.push([tag[0], tag[1], "lg-level"]);
    if (!cuts.length) {
      div.textContent = text; // NEVER innerHTML.
      return div;
    }
    let at = 0;
    for (const [start, length, name] of cuts) {
      if (start > at)
        div.append(document.createTextNode(text.slice(at, start)));
      const span = document.createElement("span");
      span.className = name;
      span.textContent = text.slice(start, start + length);
      div.append(span);
      at = start + length;
    }
    if (at < text.length) div.append(document.createTextNode(text.slice(at)));
    return div;
  }

  function atBottom() {
    return stream.scrollHeight - stream.scrollTop - stream.clientHeight < 40;
  }
  function toBottom() {
    stream.scrollTop = stream.scrollHeight;
  }
  // The edge where new lines arrive: the top when newest comes first, the bottom otherwise.
  function atEdge() {
    return order === "desc" ? stream.scrollTop < 40 : atBottom();
  }
  function toEdge() {
    if (order === "desc") stream.scrollTop = 0;
    else toBottom();
  }

  function splitLines(content) {
    if (!content) return [];
    const parts = content.split("\n");
    if (parts[parts.length - 1] === "") parts.pop();
    const excess = Math.max(0, parts.length - MAX_LOG_LINES);
    dropped += excess;
    return parts.slice(excess);
  }

  function trimLines() {
    const excess = Math.max(0, lines.length - MAX_LOG_LINES);
    dropped += excess;
    if (excess) lines.splice(0, excess);
  }

  // Coalesce network frames without postponing the tick on a continuous stream.
  function scheduleRender(toEnd = false) {
    forceBottom = forceBottom || toEnd;
    if (renderTimer !== null) return;
    renderTimer = setTimeout(renderAll, 100);
  }

  function renderAll() {
    renderTimer = null;
    // Read geometry before DOM writes, never once per appended line.
    const follow = forceBottom || atEdge();
    forceBottom = false;
    const frag = document.createDocumentFragment();
    const draw = (rec) => {
      if (passesFilter(rec.text)) frag.appendChild(lineEl(rec.text));
    };
    if (order === "desc") {
      for (let i = lines.length - 1; i >= 0; i--) draw(lines[i]);
    } else {
      for (const rec of lines) draw(rec);
    }
    stream.replaceChildren(frag);
    if (follow) toEdge();
    const notice = document.getElementById("log-trimmed-notice");
    if (notice) {
      notice.hidden = dropped === 0;
      notice.textContent = dropped
        ? t(
            "logs.live_trimmed_notice",
            "{{count}} older lines dropped; showing the latest {{limit}} lines. Select a file to view or download older logs.",
            {
              count: dropped.toLocaleString(),
              limit: MAX_LOG_LINES.toLocaleString(),
            },
          )
        : "";
    }
  }

  // ---- Backfill: one `refresh` frame per source at stream start ----
  let backfill = new Map();
  let pending = new Set(sources);
  let backfilled = false;
  let backfillTimer = null;

  function resetBackfill() {
    if (backfillTimer) clearTimeout(backfillTimer);
    if (renderTimer !== null) clearTimeout(renderTimer);
    renderTimer = null;
    forceBottom = false;
    backfill = new Map();
    pending = new Set(sources);
    backfilled = false;
    lines = [];
    dropped = 0;
    stream.replaceChildren();
    scheduleRender(true);
    // Flush even if a source was dropped server-side or logs are quiet.
    backfillTimer = setTimeout(() => {
      if (!backfilled) flushBackfill();
    }, 1500);
  }

  function flushBackfill() {
    if (backfillTimer) {
      clearTimeout(backfillTimer);
      backfillTimer = null;
    }
    const all = [];
    for (const src of sources) {
      let lastTs = 0;
      for (const text of backfill.get(src) || []) {
        let ts = parseLeadingTs(text);
        // A continuation line (no leading timestamp) inherits its header's ts
        // so it stays grouped through the sort.
        if (isNaN(ts)) ts = lastTs;
        else lastTs = ts;
        all.push({ text, ts });
      }
    }
    all.sort((a, b) => a.ts - b.ts); // stable: equal ts keeps insertion order
    lines = all;
    trimLines();
    backfill = new Map();
    backfilled = true;
    scheduleRender(true);
  }

  function onFrame(data) {
    if (data.type === "error") return; // over-limit / server error — leave view as-is
    if (data.type === "refresh" && !backfilled) {
      backfill.set(data.source, splitLines(data.content));
      pending.delete(data.source);
      if (!pending.size) flushBackfill();
      return;
    }
    // append / rotated / stray-refresh — live, arrival order. Drain any pending
    // backfill first so the sorted history renders before live lines pile on.
    if (!backfilled) flushBackfill();
    for (const text of splitLines(data.content)) lines.push({ text, ts: 0 });
    trimLines();
    scheduleRender();
  }

  function connect() {
    if (!sources.length || eventSource || document.readyState !== "complete")
      return;
    const base = window.location.pathname.replace(/\/$/, "");
    const url = `${base}/stream/multi?sources=${encodeURIComponent(sources.join(","))}`;
    eventSource = new EventSource(url);
    eventSource.onopen = resetBackfill; // fresh (re)connect => re-backfill
    eventSource.onmessage = (event) => {
      try {
        onFrame(JSON.parse(event.data));
      } catch (e) {
        /* ignore a malformed frame; wait for the next */
      }
    };
    eventSource.onerror = () => {
      // EventSource auto-reconnects on transient drops; only surface a dead
      // stream (CLOSED) in the UI.
      if (eventSource && eventSource.readyState === EventSource.CLOSED) {
        eventSource = null;
        if (!paused) setPause(true);
      }
    };
  }

  // ---- Controls ----
  const pauseBtn = document.getElementById("log-pause");
  function setPause(state) {
    paused = state;
    if (paused) {
      if (eventSource) {
        eventSource.close();
        eventSource = null;
      }
    } else if (!eventSource) {
      connect();
    }
    if (pauseBtn) {
      const icon = pauseBtn.querySelector("i");
      const label = pauseBtn.querySelector(".log-pause-label");
      if (icon) icon.className = "bx " + (paused ? "bx-play" : "bx-pause");
      if (label) {
        label.textContent = paused
          ? t("logs.resume", "Resume")
          : t("logs.pause", "Pause");
      }
      pauseBtn.setAttribute("aria-pressed", String(paused));
    }
  }
  if (pauseBtn) pauseBtn.addEventListener("click", () => setPause(!paused));

  const levelSel = document.getElementById("log-level-filter");
  if (levelSel) {
    levelSel.addEventListener("change", () => {
      levelFilter = levelSel.value;
      scheduleRender(true);
    });
  }

  const grepInput = document.getElementById("log-grep");
  if (grepInput) {
    let grepTimer = null;
    grepInput.addEventListener("input", () => {
      if (grepTimer) clearTimeout(grepTimer);
      grepTimer = setTimeout(() => {
        grepQuery = (grepInput.value || "").trim().toLowerCase();
        scheduleRender(true);
      }, 150);
    });
  }

  // Order toggle (design row LG1): newest first or oldest first. The button names the order
  // shown now and is "pressed" when it is not the default one.
  const orderBtn = document.getElementById("log-order");
  function paintOrder() {
    if (!orderBtn) return;
    const desc = order === "desc";
    const tip = desc
      ? t(
          "logs.order_tip_oldest",
          "Newest first: new lines arrive at the top. Click for oldest first.",
        )
      : t(
          "logs.order_tip_newest",
          "Oldest first: new lines arrive at the bottom. Click for newest first.",
        );
    const icon = document.createElement("i");
    icon.className = "bx " + (desc ? "bx-sort-down" : "bx-sort-up");
    icon.setAttribute("aria-hidden", "true");
    orderBtn.replaceChildren(
      icon,
      document.createTextNode(
        " " +
          (desc
            ? t("logs.order_newest", "Newest first")
            : t("logs.order_oldest", "Oldest first")),
      ),
    );
    orderBtn.classList.toggle("active", desc);
    orderBtn.setAttribute("aria-pressed", String(desc));
    orderBtn.setAttribute("aria-label", tip);
    orderBtn.setAttribute("data-ftip", tip);
  }
  if (orderBtn) {
    paintOrder();
    orderBtn.addEventListener("click", () => {
      order = order === "desc" ? "asc" : "desc";
      try {
        window.sessionStorage.setItem("bw_log_order", order);
      } catch (e) {
        /* storage blocked: the choice lasts until the next load */
      }
      paintOrder();
      scheduleRender(true);
    });
  }

  // 3-state Expand (ported from the design kit operate.js).
  const expandBtn = document.getElementById("log-expand");
  if (expandBtn) {
    let expandState = 0; // 0 default, 1 tall, 2 full
    expandBtn.addEventListener("click", () => {
      expandState = (expandState + 1) % 3;
      stream.classList.toggle("tall", expandState === 1);
      stream.classList.toggle("fullview", expandState === 2);
      const icon =
        expandState === 0
          ? "bx-expand"
          : expandState === 1
            ? "bx-expand-alt"
            : "bx-collapse";
      const lbl =
        expandState === 0
          ? t("logs.expand", "Expand")
          : expandState === 1
            ? t("logs.taller", "Taller")
            : t("logs.collapse", "Collapse");
      const i = document.createElement("i");
      i.className = "bx " + icon;
      i.setAttribute("aria-hidden", "true");
      expandBtn.replaceChildren(i, document.createTextNode(" " + lbl));
      if (expandState !== 0) toEdge();
    });
  }

  const countEl = document.getElementById("log-source-count");
  if (countEl) {
    countEl.textContent = t(
      "logs.tailing_sources",
      "Tailing · {{count}} sources",
      {
        count: sources.length,
      },
    );
  }

  // An indefinitely open SSE request must not hold up the page's load event.
  if (document.readyState === "complete") connect();
  else
    window.addEventListener(
      "load",
      () => {
        if (!paused) connect();
      },
      { once: true },
    );

  const teardown = () => {
    if (eventSource) eventSource.close();
    if (renderTimer !== null) clearTimeout(renderTimer);
    if (backfillTimer) clearTimeout(backfillTimer);
  };
  window.addEventListener("beforeunload", teardown);
  window.addEventListener("pagehide", teardown);
})();
