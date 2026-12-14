$(document).ready(function () {
  // Password validation functions
  function validatePassword() {
    const password = $("#new_password").val();
    let isValid = true;

    isValid = validateCondition(
      password.length >= 8,
      "#length-check i",
      isValid,
    );
    isValid = validateCondition(
      /[A-Z]/.test(password),
      "#uppercase-check i",
      isValid,
    );
    isValid = validateCondition(
      /\d/.test(password),
      "#number-check i",
      isValid,
    );
    isValid = validateCondition(
      /[^a-zA-Z0-9]/.test(password),
      "#special-check i",
      isValid,
    ); // Check for special characters

    return isValid;
  }

  function validateCondition(condition, selector, currentValidity) {
    if (condition) {
      $(selector)
        .removeClass("bx-x text-danger")
        .addClass("bx-check text-success");
    } else {
      $(selector)
        .removeClass("bx-check text-success")
        .addClass("bx-x text-danger");
      return false;
    }
    return currentValidity;
  }

  function matchPassword() {
    const newPassword = $("#new_password").val();
    const confirmPassword = $("#new_password_confirm").val();
    const match = newPassword === confirmPassword;
    updateValidationState("#new_password_confirm", match);
    return match;
  }

  function updateValidationState(selector, isValid) {
    $(selector)
      .toggleClass("is-valid", isValid)
      .toggleClass("is-invalid", !isValid);
  }

  // Live strength under the new password: one step per rule the server enforces (length,
  // upper case, digit, symbol), so "Strong" means the password will be accepted. One whole
  // sentence per level: an adjective spliced into "Strength: {{level}}" cannot agree in gender.
  const STRENGTH_LEVELS = [
    [
      () =>
        t("profile.password.strength_line_too_short", "Strength: Too short"),
      "is-weak",
    ],
    [
      () => t("profile.password.strength_line_weak", "Strength: Weak"),
      "is-weak",
    ],
    [
      () => t("profile.password.strength_line_fair", "Strength: Fair"),
      "is-fair",
    ],
    [
      () => t("profile.password.strength_line_good", "Strength: Good"),
      "is-good",
    ],
    [
      () => t("profile.password.strength_line_strong", "Strength: Strong"),
      "is-strong",
    ],
  ];

  function passwordScore(password) {
    return [
      password.length >= 8,
      /[A-Z]/.test(password) && /[a-z]/.test(password),
      /\d/.test(password),
      /[^a-zA-Z0-9]/.test(password),
    ].filter(Boolean).length;
  }

  function updateStrength() {
    const $box = $("#pf-pwd-strength");
    if (!$box.length) return;
    const password = $("#new_password").val() || "";
    const score = passwordScore(password);
    const level = !password
      ? null
      : password.length < 8
        ? STRENGTH_LEVELS[0]
        : STRENGTH_LEVELS[score];
    $box
      .removeClass("is-weak is-fair is-good is-strong")
      .addClass(level ? level[1] : "");
    $box
      .find(".pwd-bar > span")
      .css("width", level ? `${Math.max(score, 1) * 25}%` : "0%");
    $("#pf-pwd-strength-text").text(level ? level[0]() : "");
  }

  // Real-time validation as user types
  $("#new_password").on("input", function () {
    const isValid = validatePassword();
    updateValidationState(this, isValid);
    updateStrength();
  });
  $("#new_password")
    .closest("form")
    .on("reset", () => {
      setTimeout(updateStrength, 0);
    });

  $("#new_password_confirm").on("input", matchPassword);

  // Form submission validation
  $("#formPasswordSettings").on("submit", function (e) {
    const isValidPassword = validatePassword();
    const isMatchingPassword = matchPassword();

    if (!isValidPassword || !isMatchingPassword) {
      e.preventDefault();
    }
  });

  // Tab change handling
  $('button[data-bs-toggle="tab"]').on("shown.bs.tab", function (e) {
    handleTabChange($(e.target).data("bs-target"));
  });

  function handleTabChange(targetClass) {
    const target = targetClass.substring(1).replace("navs-pills-pane-", "");
    const isProfileTab = target === "profile";
    const isSessionsTab = target === "sessions";
    // The pager lives inside the sessions card: shown with that tab only
    const sessionsPagination = $("#navs-pills-sessions-pagination");
    sessionsPagination.parent().toggleClass("d-none", !isSessionsTab);
    // The narrow-screen section select follows the tabs
    $("#pf-tab-select").val(target);

    if (isProfileTab && window.location.hash) {
      history.pushState(
        "",
        document.title,
        window.location.pathname + window.location.search,
      );
    } else {
      window.location.hash = target;
    }
  }

  $("#pf-tab-select").on("change", function () {
    $(`button[data-bs-target="#navs-pills-pane-${this.value}"]`).tab("show");
  });

  // Session dates arrive as ISO 8601; show them in the browser's locale and zone like the
  // rest of the UI, and give each browser its logo.
  const BROWSER_ICONS = [
    [/edge/i, "bxl-edge"],
    [/opera/i, "bxl-opera"],
    [/firefox/i, "bxl-firefox"],
    [/chrom/i, "bxl-chrome"],
    [/safari/i, "bxl-apple"],
  ];

  function browserIcon(browser) {
    const match = BROWSER_ICONS.find(([rx]) => rx.test(browser || ""));
    return match ? match[1] : "bx-globe";
  }

  function decorateSessions(root) {
    $(root)
      .find("time[datetime]")
      .each(function () {
        this.textContent = bwFormatDateTime(this.getAttribute("datetime"));
      });
    $(root)
      .find("[data-browser-icon]")
      .each(function () {
        this.className = `bx ${browserIcon(this.dataset.browserIcon)}`;
      });
  }

  decorateSessions("#sessions-page-content");

  // On page load, activate the tab based on the URL fragment
  const hash = window.location.hash;
  if (hash) {
    const targetTab = $(
      `button[data-bs-target="#navs-pills-pane-${hash.substring(1)}"]`,
    );
    if (targetTab.length) {
      targetTab.tab("show");
    }
  }

  // Pagination and session content handling: the sessions table is swapped row by row,
  // 3 sessions per page, from the JSON `/profile/sessions?page=N` already serves.
  const totalPages = $(".page-item").length - 2;

  let clickLock = false;

  $(".page-item").on("click", function () {
    if (clickLock) return;
    clickLock = true;

    const currentPage = parseInt($("#sessions-current-page").text().trim());
    let page = $(this).hasClass("prev")
      ? currentPage - 1
      : $(this).hasClass("next")
        ? currentPage + 1
        : parseInt($(this).text().trim());

    if (page === currentPage || page < 1 || page > totalPages) {
      clickLock = false;
      return;
    }

    updatePagination(page, currentPage);
    setPlaceholders(3);

    setTimeout(() => {
      fadeInPlaceholders();
      setTimeout(() => {
        loadSessionData(page);
      }, 200);
    }, 50);
  });

  function updatePagination(newPage, oldPage) {
    $("#sessions-current-page").text(newPage);
    $(`.page-item[data-page=${oldPage}]`).removeClass("active");
    $(`.page-item[data-page=${newPage}]`).addClass("active");

    $(".page-item.prev").toggleClass("disabled", newPage === 1);
    $(".page-item.next").toggleClass("disabled", newPage === totalPages);
    windowPages(newPage);
  }

  // A busy account has dozens of pages: show the first, the last and the ones around the
  // current page, so the pager never runs past the card.
  function windowPages(current) {
    $(".page-item[data-page]").each(function () {
      const page = parseInt(this.dataset.page, 10);
      const shown =
        page === 1 || page === totalPages || Math.abs(page - current) <= 1;
      $(this).toggleClass("d-none", !shown);
    });
  }

  windowPages(1);

  function setPlaceholders(numPlaceholders) {
    const cells = '<td><span class="placeholder col-8"></span></td>'.repeat(7);
    const rows = Array.from(
      { length: numPlaceholders },
      (_, i) =>
        `<tr id="session-placeholder-${i}" class="placeholder-glow placeholder-transition">${cells}</tr>`,
    ).join("");

    $("#sessions-page-content").html(rows);
  }

  function fadeInPlaceholders() {
    $(".placeholder-transition").addClass("fade-in");
  }

  function loadSessionData(page) {
    const url = `${window.location.pathname}/sessions?page=${page}`;

    fetch(url)
      .then((response) => {
        // Check if the response is OK (status code 200-299)
        if (!response.ok) {
          throw new Error("Network response was not ok");
        }
        return response.json(); // Parse the JSON data from the response
      })
      .then((data) => {
        updateSessionContent(data); // Update the session rows with the data
        removeExtraPlaceholders(data.length); // Remove any extra placeholders
        clickLock = false; // Unlock the clickLock variable
      })
      .catch((error) => {
        handleError(); // Handle any errors that occurred during the fetch
        clickLock = false; // Ensure clickLock is unlocked even in case of error
        console.error("Fetch error:", error); // Log the error to the console
      });
  }

  function updateSessionContent(sessions) {
    sessions.forEach((session, index) => {
      $(`#session-placeholder-${index}`)
        .empty()
        .append(generateSessionCells(session, index))
        .removeClass("placeholder-transition fade-in placeholder-glow")
        .addClass("card-transition")
        .toggleClass("session-current", !!session.current);
    });
  }

  // Mirrors the server-rendered row in profile.html. Values go in through `.text()` and
  // `.attr()`, never as markup, so a hostile User-Agent string stays inert.
  function generateSessionCells(session, index) {
    const $cell = $('<span class="device-cell">').append(
      $('<span class="device-icon" aria-hidden="true">').append(
        $("<i>").attr("class", "bx bx-devices"),
      ),
      $("<span>").text(session.device),
    );
    if (session.current) {
      $cell.append(
        $(
          '<span class="badge rounded-pill bg-label-bw-green d-inline-flex align-items-center ms-1"><i class="bx bx-user-check me-1" aria-hidden="true"></i></span>',
        ).append(
          $("<span>").text(
            t("profile.session.current_session", "Current Session"),
          ),
        ),
      );
    }
    const dateCell = (value) =>
      $('<td class="cell-date">').append(
        $("<time>").attr("datetime", value).text(bwFormatDateTime(value)),
      );
    const sessCell = (icon, text) =>
      $("<td>").append(
        $('<span class="sess-cell">').append(
          $("<i>").attr({ class: `bx ${icon}`, "aria-hidden": "true" }),
          " ",
          $("<span>").text(text),
        ),
      );
    return [
      $("<td>").append($cell),
      sessCell("bx-chip", session.os),
      sessCell(browserIcon(session.browser), session.browser),
      $('<td class="cell-ip">').append(generateIpItem(session, index)),
      dateCell(session.creation_date),
      dateCell(session.last_activity),
      $('<td class="cell-actions">').append(revokeButton(session)),
    ];
  }

  // The same button the server renders; it opens #revoke-session-confirm like that one.
  function revokeButton(session) {
    if (session.current || !session.id) return null;
    const label = `${session.browser} \u00b7 ${session.os}`;
    const text = t("profile.session.revoke", "Revoke");
    return $(
      '<button type="button" class="btn btn-sm btn-outline-danger p-1 lh-1" data-bs-toggle="modal" data-bs-target="#revoke-session-confirm"><i class="bx bx-log-out bx-xs" aria-hidden="true"></i></button>',
    )
      .attr({
        "data-sess-revoke": session.id,
        "data-sess-label": label,
        "aria-label": `${text}: ${label}`,
        title: text,
      })
      .prop("disabled", $("#revoke-session-password").prop("disabled"));
  }

  // Mirrors components/secret-field.html's masked-value markup (fixed-length mask,
  // reveal/copy buttons) -- static/js/components/secret-field.js is document-delegated
  // and idempotent, so it wires these buttons the same way whether rendered by Jinja
  // on first load or injected here on pagination.
  function generateIpItem(session, index) {
    const id = `ip-${index}`;
    const $code = $(
      '<code class="secret-field courier-prime" data-secret-shown="0" data-mask-count="16"></code>',
    )
      .attr("id", id)
      .attr("data-secret", session.ip)
      .attr("data-secret-label", t("aria.label.secret_value", "Secret value"))
      .attr(
        "aria-label",
        t("aria.label.value_hidden", "{{name}} (hidden)", {
          name: t("aria.label.secret_value", "Secret value"),
        }),
      )
      .text("\u2022".repeat(16));
    const $reveal = $(
      '<button type="button" class="btn btn-sm btn-outline-secondary p-1 lh-1 secret-toggle" aria-pressed="false"><i class="bx bx-show bx-xs" aria-hidden="true"></i></button>',
    )
      .attr("data-secret-toggle", id)
      .attr("aria-controls", id)
      .attr("aria-label", t("aria.label.reveal_value", "Reveal value"));
    const $copy = $(
      '<button type="button" class="btn btn-sm btn-outline-secondary p-1 lh-1 secret-copy"><i class="bx bx-copy-alt bx-xs" aria-hidden="true"></i></button>',
    )
      .attr("data-secret-copy", id)
      .attr("aria-label", t("button.copy", "Copy"));
    return $('<div class="d-flex align-items-center gap-2">').append(
      $code,
      $reveal,
      $copy,
    );
  }

  function removeExtraPlaceholders(sessionCount) {
    $(`#sessions-page-content tr:gt(${sessionCount - 1})`).remove();
  }

  function handleError() {
    $("#sessions-page-content").html(
      $("<tr>").append(
        $('<td colspan="4" class="text-center text-muted">').text(
          t(
            "profile.session.load_error",
            "Error loading data. Please try again.",
          ),
        ),
      ),
    );
  }

  // Revoke one session: the row's button names it, the shared dialog posts it.
  $(document).on("click", "[data-sess-revoke]", function () {
    $("#revoke-session-id").val(this.dataset.sessRevoke);
    $("#revoke-session-label").text(this.dataset.sessLabel || "");
    $("#revoke-session-password").val("");
  });

  // --- Preferences ---------------------------------------------------------------------
  const status = $("#pf-pref-status");

  function say(message, failed) {
    status
      .text(message)
      .toggleClass("text-danger", !!failed)
      .toggleClass("text-muted", !failed);
  }

  // Shows the stored value on the group: the choice is on screen before the server answers and
  // is taken back here when it refuses, so what is drawn is what the account holds.
  function syncGroup(name) {
    const value = window.bwUiDisplay?.get(name);
    $(`[data-pf-pref="${name}"]`).each(function () {
      const on = this.dataset.pfValue === value;
      $(this)
        .toggleClass("active", on)
        .attr({ "aria-checked": String(on), tabindex: on ? 0 : -1 });
    });
  }

  // The example country in the page language, from the browser's own CLDR data.
  function regionName(code) {
    try {
      return new Intl.DisplayNames([document.documentElement.lang || "en"], {
        type: "region",
      }).of(code);
    } catch (e) {
      return code;
    }
  }

  function renderCountryExample() {
    const example = document.getElementById("pf-cc-example");
    if (!example || !window.BWCountryFlag) return;
    example.innerHTML = window.BWCountryFlag.html("FR", {
      name: regionName("FR"),
      tooltip: false,
      flagBase: example.dataset.flagBase,
    });
  }
  renderCountryExample();

  function choose(button) {
    const name = button.dataset.pfPref;
    if (!window.bwUiDisplay) return;
    const wanted = button.dataset.pfValue;
    window.bwUiDisplay.set(name, wanted).then((saved) => {
      syncGroup(name);
      say(
        saved
          ? t("profile.pref.saved", "Preference saved.")
          : t("profile.pref.not_saved", "This could not be saved."),
        !saved,
      );
    });
    syncGroup(name);
  }

  $(document).on("click", "[data-pf-pref]", function () {
    choose(this);
  });

  // A radio group moves with the arrow keys; the one that is on holds the tab stop.
  $(document).on("keydown", "[data-pf-pref]", function (event) {
    const group = $(this)
      .closest("[role=radiogroup]")
      .find("[data-pf-pref]")
      .toArray();
    const rtl = getComputedStyle(this).direction === "rtl";
    const step = {
      ArrowRight: rtl ? -1 : 1,
      ArrowDown: 1,
      ArrowLeft: rtl ? 1 : -1,
      ArrowUp: -1,
    }[event.key];
    let next = null;
    if (step)
      next = group[(group.indexOf(this) + step + group.length) % group.length];
    else if (event.key === "Home") next = group[0];
    else if (event.key === "End") next = group[group.length - 1];
    if (!next) return;
    event.preventDefault();
    next.focus();
    choose(next);
  });

  $("#pf-language").on("change", function () {
    if (typeof changeLanguage === "function") changeLanguage(this.value);
  });
});
