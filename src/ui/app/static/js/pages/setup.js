$(document).ready(() => {
  // Initialize variables
  let toastNum = 1;
  let currentStep = 1;
  const CHECK_STEP = 4;
  const uiUser = $("#ui_user").val() === "yes";
  const uiReverseProxy = $("#ui_reverse_proxy").val() === "yes";
  const translate = (key, defaultValue, options = {}) => {
    if (typeof i18next !== "undefined" && typeof i18next.t === "function") {
      return i18next.t(key, { defaultValue, ...options });
    }
    return defaultValue || key;
  };

  // Cache jQuery selectors for performance
  const $window = $(window);
  const $passwordInput = $("#password");
  // const $2faInput = $("#2fa_code");
  const $confirmPasswordInput = $("#confirm_password");
  const $serverNameInput = $("#SERVER_NAME");
  // const $overview2faEnabled = $("#overview-2fa-enabled");
  const $overviewUniqueServerName = $("#overview-unique-server-name");
  const $saveSettingsButton = $(".save-settings");
  const $previousStepButton = $(".previous-step");
  const $nextStepButton = $(".next-step");
  const $csrfTokenInput = $("#csrf_token");

  // PRO unlock effect state
  const $proLicenseKey = $("#PRO_LICENSE_KEY");
  const $proCard = $(".pro-card");
  let proUnlocked = false;

  // Utility Functions

  // Under `v`, as the browser compiles `pattern`; one it refuses is no check, as in the browser.
  const patternAccepts = (pattern, flags, value) => {
    try {
      return new RegExp(pattern, `${flags}v`).test(value);
    } catch (_error) {
      return true;
    }
  };

  /**
   * Validates a password based on multiple conditions.
   * @returns {boolean} True if the password is valid, else false.
   */
  const validatePassword = () => {
    const password = $passwordInput.val();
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
  };

  /**
   * Updates the UI based on a validation condition.
   * @param {boolean} condition - The validation condition.
   * @param {string} selector - The selector for the UI element to update.
   * @param {boolean} currentValidity - The current validity state.
   * @returns {boolean} Updated validity state.
   */
  const validateCondition = (condition, selector, currentValidity) => {
    const $element = $(selector);
    if (condition) {
      $element
        .removeClass("bx-x text-danger")
        .addClass("bx-check text-success");
    } else {
      $element
        .removeClass("bx-check text-success")
        .addClass("bx-x text-danger");
    }
    return currentValidity && condition;
  };

  /**
   * Toggles validation classes based on the validity of an input.
   * @param {string} selector - The selector for the input element.
   * @param {boolean} isValid - The validity state.
   */
  const updateValidationState = (selector, isValid) => {
    $(selector)
      .toggleClass("is-valid", isValid)
      .toggleClass("is-invalid", !isValid);
  };

  /**
   * Extracts and encodes the server name from the input.
   * @returns {string} Encoded server name.
   */
  const getServerName = () => {
    const serverName = $serverNameInput.val().trim().split(/\s+/)[0];
    return encodeURIComponent(serverName); // Encode to prevent injection
  };

  /**
   * Returns every server name typed, space-separated and not encoded, as the server stores them.
   * @returns {string} The server names.
   */
  const getServerNames = () =>
    $serverNameInput.val().trim().split(/\s+/).join(" ");

  /**
   * Resolves the element invalid-feedback should be appended to/found in:
   * the closest .input-group root when the field has one (wrapping-tolerant
   * -- walks ancestors instead of assuming $input.parent() IS the group),
   * otherwise the field's own parent.
   * @param {jQuery} $input - The form field.
   * @returns {jQuery} The feedback container.
   */
  const feedbackContainer = ($input) => {
    const $group = $input.closest(".input-group");
    return $group.length ? $group : $input.parent();
  };

  /**
   * Sets (or clears) the Bootstrap invalid-feedback message for a field,
   * creating the .invalid-feedback element on first use.
   * @param {jQuery} $input - The form field.
   * @param {string} msg - Feedback text ("" clears it).
   * @returns {jQuery} The feedback element.
   */
  const setFeedback = ($input, msg) => {
    const $container = feedbackContainer($input);
    let $feedback = $container.children(".invalid-feedback");
    if (!$feedback.length) {
      $feedback = $('<div class="invalid-feedback"></div>').appendTo(
        $container,
      );
    }
    $feedback.text(msg);
    return $feedback;
  };

  /**
   * Performs a DNS check by fetching the given URL.
   * @param {string} url - The URL to fetch.
   * @returns {Promise<boolean>} True if the check is successful, else false.
   */
  const fetchCheck = async (url) => {
    try {
      const response = await fetch(url, { cache: "no-store" }); // Prevent caching
      const text = (await response.text()).trim().toLowerCase();
      if (response.status === 200 && text === "ok") {
        return true;
      } else if (text === "error") {
        const checkFailed = t(
          "validation.server_name_check_failed",
          "Server name check failed",
        );
        return checkFailed;
      } else if (response.status !== 200) {
        // No verdict, not a refusal: /setup/check only exists behind BunkerWeb, so a wizard
        // opened straight on the UI port gets a 404 here.
        return t(
          "validation.server_name_check_unavailable",
          "The server name could not be checked from here.",
        );
      }
      return false;
    } catch (error) {
      return error.message;
    }
  };

  /**
   * Handles the DNS checking logic with primary and fallback URLs.
   */
  const checkDNS = async () => {
    $overviewUniqueServerName
      .find("i")
      .toggleClass("bx-check text-success bx-x text-danger", false)
      .toggleClass("bx-question-mark text-warning", true);

    const serverName = getServerName();
    if (!serverName) {
      $checkResultSpan.text(
        t("validation.server_name_invalid", "Invalid server name."),
      );
      return;
    }

    const primaryURL = `https://${serverName}/setup/check`;
    const fallbackURL = `${window.location.origin}/setup/check?server_name=${serverName}`;

    let result = await fetchCheck(primaryURL);

    if (!result || typeof result === "string") {
      result = await fetchCheck(fallbackURL);
    }

    const $input = $("#SERVER_NAME");
    const isValid = result && typeof result !== "string";
    const unchecked = typeof result === "string";

    // Toggle valid/invalid classes: a check that could not run proves nothing about the name
    $input.toggleClass("is-invalid", !isValid && !unchecked);

    const feedbackToast = $("#feedback-toast").clone(); // Clone the feedback toast
    feedbackToast.attr("id", `feedback-toast-${toastNum++}`); // Corrected to set the ID for the toast
    if (unchecked) {
      setFeedback($input, "");
      feedbackToast.addClass("border-warning");
      feedbackToast.find(".toast-header").addClass("text-warning");
      feedbackToast
        .find("span")
        .text(
          t("validation.server_name_not_checked", "Server name not checked"),
        );
      feedbackToast.find("div.toast-body").text(result);
    } else if (!isValid) {
      setFeedback(
        $input,
        t("validation.server_name_not_unique", "Server name is not unique."),
      );
      feedbackToast.addClass("border-danger");
      feedbackToast.find(".toast-header").addClass("text-danger");
      feedbackToast
        .find("span")
        .text(
          t("validation.server_name_not_unique", "Server name is not unique."),
        );
      feedbackToast
        .find("div.toast-body")
        .text(
          t(
            "validation.server_name_choose_different",
            "Please choose a different server name.",
          ),
        );
      if (typeof result !== "string")
        $overviewUniqueServerName
          .find("i")
          .toggleClass(
            "bx-question-mark text-warning bx-check text-success",
            false,
          )
          .toggleClass("bx-x text-danger", true);
    } else {
      setFeedback($input, "");
      feedbackToast.addClass("border-primary");
      feedbackToast.find(".toast-header").addClass("text-primary");
      feedbackToast
        .find("span")
        .text(t("validation.server_name_unique", "Server name is unique."));
      feedbackToast
        .find("div.toast-body")
        .text(
          t(
            "validation.server_name_proceed",
            "You can proceed with the setup.",
          ),
        );
      $overviewUniqueServerName
        .find("i")
        .toggleClass("bx-check text-success", true)
        .toggleClass("bx-question-mark text-warning bx-x text-danger", false);
    }

    feedbackToast.appendTo("#feedback-toast-container"); // Ensure the toast is appended to the container
    feedbackToast.toast("show");

    return result;
  };

  const storeTooltipAttributes = ($element) => {
    if (!$element.length || $element.data("tooltip-cached")) return;
    $element.data("orig-toggle", $element.attr("data-bs-toggle") || null);
    $element.data("orig-placement", $element.attr("data-bs-placement") || null);
    $element.data("orig-title", $element.attr("data-bs-original-title") || "");
    $element.data("orig-i18n", $element.attr("data-i18n") || "");
    $element.data("tooltip-cached", true);
  };

  const applyTooltipState = ($element, title, i18nKey = "") => {
    if (!$element.length) return;
    storeTooltipAttributes($element);
    $element
      .attr("data-bs-toggle", "tooltip")
      .attr("data-bs-placement", "top")
      .attr("data-bs-original-title", title)
      .attr("data-i18n", i18nKey)
      .tooltip("dispose")
      .tooltip();
  };

  const resetTooltipState = ($element) => {
    if (!$element.length) return;
    storeTooltipAttributes($element);
    $element
      .attr("data-bs-toggle", $element.data("orig-toggle"))
      .attr("data-bs-placement", $element.data("orig-placement"))
      .attr("data-bs-original-title", $element.data("orig-title"))
      .attr("data-i18n", $element.data("orig-i18n"))
      .tooltip("dispose");
  };

  const setAcmeServerPane = (server) => {
    const selectedServer = server === "zerossl" ? "zerossl" : "letsencrypt";
    const $serverSelect = $("#LETS_ENCRYPT_SERVER");
    const $letsencryptPane = $("#acme-pane-letsencrypt");
    const $zerosslPane = $("#acme-pane-zerossl");
    const $stagingField = $("#USE_LETS_ENCRYPT_STAGING");
    const $stagingWrapper = $stagingField.closest("[data-le-field='staging']");

    $serverSelect.val(selectedServer);
    $("#acme-server-tabs [data-acme-server]").each(function () {
      const isActive = $(this).data("acme-server") === selectedServer;
      $(this).toggleClass("active", isActive).attr("aria-selected", isActive);
    });

    $letsencryptPane.toggleClass(
      "show active",
      selectedServer === "letsencrypt",
    );
    $zerosslPane.toggleClass("show active", selectedServer === "zerossl");

    if (selectedServer === "zerossl") {
      $stagingField.prop("disabled", true);
      applyTooltipState(
        $stagingWrapper,
        translate(
          "tooltip.use_lets_encrypt_staging_letsencrypt_only",
          "Let's Encrypt staging is only available when using the Let's Encrypt server.",
        ),
        "tooltip.use_lets_encrypt_staging_letsencrypt_only",
      );
    } else {
      $stagingField.prop("disabled", false);
      resetTooltipState($stagingWrapper);
    }
  };

  /**
   * Opens one of the step 2 accordions (General / Advanced) and closes the other.
   * Panes use `hidden`, which hides a field without ever removing it: the final submit reads
   * every value by id, so a collapsed pane still posts what it holds.
   * @param {string|null} name - "general", "advanced" or null to close both.
   */
  const openAccordion = (name) => {
    $(".sw-acc-head").each(function () {
      const on = $(this).data("acc") === name;
      $(this).toggleClass("open", on).attr("aria-expanded", String(on));
    });
    $(".sw-acc-body").each(function () {
      $(this).prop("hidden", $(this).data("pane") !== name);
    });
  };

  /**
   * Makes a field visible before it is focused: an invalid field inside a collapsed
   * accordion pane would otherwise be flagged where nobody can see it.
   * @param {jQuery} $field - The field to reveal.
   */
  const revealField = ($field) => {
    const $pane = $field.closest(".sw-acc-body");
    if ($pane.length && $pane.prop("hidden")) openAccordion($pane.data("pane"));
  };

  /**
   * Keeps the Enabled / Disabled cue next to each switch in step with its state.
   * The state also changes through `.prop("checked", ...)`, which fires no event, so the
   * handlers that do that call this explicitly.
   */
  const syncSwitchText = () => {
    $(".sw-toggle .form-check-input").each(function () {
      let $text = $(this).siblings(".sw-switch-text");
      if (!$text.length) {
        $text = $('<span class="sw-switch-text" aria-hidden="true"></span>');
        $(this).after($text);
      }
      $text.text(
        this.checked
          ? t("setup.switch.enabled", "Enabled")
          : t("setup.switch.disabled", "Disabled"),
      );
    });
  };

  /**
   * Validates all inputs within the current step.
   * @param {jQuery} $currentStepContainer - The container of the current step.
   * @returns {boolean} True if the step is valid, else false.
   */
  const validateCurrentStepInputs = ($currentStepContainer) => {
    let isStepValid = true;

    $currentStepContainer.find(".plugin-setting").each(function () {
      const $input = $(this);
      const value = $input.val();
      const isRequired = $input.prop("required");
      const pattern = $input.attr("pattern");
      // The visible (translated) label, never the setting key or the input name.
      const fieldName =
        $input.data("field-name") ||
        $(`#label-${$input.attr("id")} > span`)
          .first()
          .text()
          .trim() ||
        t("validation.default_field_name", "This field");

      let errorMessage = "";
      let isValid = true;

      // Custom error messages; setFeedback() writes them with .text(), so no HTML escaping here.
      const requiredMessage =
        $input.data("required-message") ||
        t("validation.required", "{{field}} is required.", {
          field: fieldName,
          interpolation: { escapeValue: false },
        });
      const patternMessage =
        $input.data("pattern-message") ||
        t("validation.pattern", "Please enter a valid value for {{field}}.", {
          field: fieldName,
          interpolation: { escapeValue: false },
        });

      // Check if the field is required and not empty
      if (isRequired && value === "") {
        errorMessage = requiredMessage;
        isValid = false;
      }

      // Validate based on pattern if the input is not empty
      if (isValid && pattern && value !== "") {
        // File settings may contain multiline payloads (PEM/base64 blocks)
        const flags = $input.hasClass("plugin-setting-file-text") ? "s" : "";
        if (!patternAccepts(pattern, flags, value)) {
          errorMessage = patternMessage;
          isValid = false;
        }
      }

      // Toggle valid/invalid classes
      $input.toggleClass("is-invalid", !isValid);

      setFeedback($input, isValid ? "" : errorMessage);
      if (!isValid) isStepValid = false;
    });

    if (!isStepValid) {
      // Focus the first invalid input, opening its accordion pane first if it is folded
      const $firstInvalid = $currentStepContainer.find(".is-invalid").first();
      revealField($firstInvalid);
      $firstInvalid.focus();
    }

    return isStepValid;
  };

  /**
   * Navigates to the specified step.
   * @param {number} newStep - The step number to navigate to.
   */
  const navigateToStep = (newStep) => {
    const $newTabTrigger = $(`button[data-bs-target="#navs-steps-${newStep}"]`);

    // Activate the new tab
    const newTab = new bootstrap.Tab($newTabTrigger[0]);
    newTab.show();

    // Stepper state: active, done (with a check) and not-yet-reachable steps
    $(".sw-step").each(function (index) {
      const number = index + 1;
      const isActive = number === newStep;
      const isDone = number < newStep;
      $(this)
        .toggleClass("active", isActive)
        .toggleClass("done", isDone)
        .attr("aria-selected", String(isActive));
      if (isActive || isDone) $(this).removeAttr("aria-disabled");
      else $(this).attr("aria-disabled", "true");
      $(this)
        .find(".sw-step-num")
        .html(
          isDone ? '<i class="bx bx-check" aria-hidden="true"></i>' : number,
        );
    });

    // Scroll into view
    $newTabTrigger[0].scrollIntoView({
      behavior: window.bwPrefersReducedMotion() ? "auto" : "smooth",
      block: "nearest",
      inline: "center",
    });

    currentStep = newStep;

    // The newsletter box belongs to the first step only
    $(".join-newsletter").toggleClass("visually-hidden", newStep !== 1);

    // Toggle button states based on the new step
    toggleButtonStates();
  };

  /**
   * Toggles the visibility and state of navigation buttons based on the current step.
   */
  const toggleButtonStates = () => {
    $previousStepButton
      .toggleClass("disabled", currentStep === 1)
      .attr("aria-disabled", String(currentStep === 1));

    if (currentStep === 4) {
      $nextStepButton.addClass("d-none");
      $saveSettingsButton.removeClass("d-none");
      populateOverview();
    } else {
      if (
        !uiUser &&
        currentStep === 2 &&
        $("#EMAIL_LETS_ENCRYPT").length &&
        $("#EMAIL_LETS_ENCRYPT").val().trim() === ""
      ) {
        $("#EMAIL_LETS_ENCRYPT").val($("#email").val().trim());
      }
      $nextStepButton.removeClass("d-none");
      $saveSettingsButton.addClass("d-none");
    }
  };

  /**
   * Populates the overview fields with the entered data.
   */
  const populateOverview = () => {
    if (!uiUser) {
      const $overviewEmail = $("#overview_email");
      const $overviewUsername = $("#overview_username");
      const $overviewPassword = $("#overview_password");
      const adminEmail = $("#email").val();

      if (adminEmail) {
        $overviewEmail.val(adminEmail);
        $overviewEmail.closest(".sw-field").removeClass("d-none");
      } else {
        $overviewEmail.closest(".sw-field").addClass("d-none");
      }
      $overviewUsername.val($("#username").val());
      $overviewPassword.val($("#password").val());
    }
    if (!uiReverseProxy) {
      $("#overview_service_url").val(
        `https://${getServerName()}${$("#REVERSE_PROXY_URL").val()}`,
      );
    }
  };

  /**
   * Handles navigation to the next or previous step.
   * @param {boolean} isNext - True if navigating forward, false if backward.
   */
  const handleStepNavigation = async (isNext, force = false) => {
    const newStep = isNext ? currentStep + 1 : currentStep - 1;
    const $currentStepContainer = $(`#navs-steps-${currentStep}`);

    if (!force && isNext) {
      let isStepValid = validateCurrentStepInputs($currentStepContainer);

      // Additional validation for step 1 (password confirmation)
      if (!uiUser && currentStep === 1) {
        const password = $passwordInput.val();
        const confirmPassword = $confirmPasswordInput.val();

        if (password !== confirmPassword) {
          $confirmPasswordInput.addClass("is-invalid");
          setFeedback(
            $confirmPasswordInput,
            t(
              "form.validation.confirm_password_match",
              "Passwords do not match.",
            ),
          );
          isStepValid = false;
        } else {
          $confirmPasswordInput.removeClass("is-invalid");
          setFeedback($confirmPasswordInput, "");
        }

        const $subscribeNewsletter = $("#setup-subscribe-newsletter");
        const $email = $("#email");
        // Optional, but a value that is there must be an address: it becomes the admin's
        // email and the default Let's Encrypt contact on the next step.
        if ($email.val() && !$email.get(0).checkValidity()) {
          $email.addClass("is-invalid");
          setFeedback(
            $email,
            t("validation.email_invalid", "Enter a valid email address."),
          );
          isStepValid = false;
        } else if (
          $subscribeNewsletter.prop("checked") &&
          (!$email.val() || !$email.get(0).checkValidity())
        ) {
          $email.addClass("is-invalid");
          setFeedback(
            $email,
            t(
              "validation.newsletter_email_required",
              "This field is required if you want to subscribe to the newsletter.",
            ),
          );
          isStepValid = false;
        }
        if (!isStepValid)
          $currentStepContainer.find(".is-invalid").first().trigger("focus");
      } else if (!uiReverseProxy && currentStep === 2) {
        const autoLetsEncrypt = $("#AUTO_LETS_ENCRYPT").prop("checked");
        const letsEncryptServer = $("#LETS_ENCRYPT_SERVER").val();
        const letsEncryptChallenge = $("#LETS_ENCRYPT_CHALLENGE")
          .find(":selected")
          .val();
        if (autoLetsEncrypt && letsEncryptServer === "zerossl") {
          const $email = $("#EMAIL_LETS_ENCRYPT");
          const $zerosslApiKey = $("#LETS_ENCRYPT_ZEROSSL_API_KEY");
          const zerosslValidationMessage = translate(
            "validation.zerossl_email_or_api_key_required",
            "ZeroSSL requires either an email or a ZeroSSL API key.",
          );
          if (!$email.val().trim() && !$zerosslApiKey.val().trim()) {
            $zerosslApiKey.addClass("is-invalid");
            setFeedback($zerosslApiKey, zerosslValidationMessage);
            revealField($zerosslApiKey);
            $zerosslApiKey.focus();
            return;
          }
        }

        if (autoLetsEncrypt && letsEncryptChallenge === "dns") {
          const $letsEncryptProvider = $("#LETS_ENCRYPT_DNS_PROVIDER");
          const dnsRequiredMessage = t(
            "validation.dns_challenge_field_required",
            "This field is required when using DNS challenge.",
          );
          if (!$letsEncryptProvider.find(":selected").val()) {
            $letsEncryptProvider.addClass("is-invalid");
            setFeedback($letsEncryptProvider, dnsRequiredMessage);
            revealField($letsEncryptProvider);
            $letsEncryptProvider.focus();
            return;
          }

          const $letsEncryptCredentialItems = $(
            "#LETS_ENCRYPT_DNS_CREDENTIAL_ITEMS",
          );
          if (!$letsEncryptCredentialItems.val()) {
            $letsEncryptCredentialItems.addClass("is-invalid");
            setFeedback($letsEncryptCredentialItems, dnsRequiredMessage);
            revealField($letsEncryptCredentialItems);
            $letsEncryptCredentialItems.focus();
            return;
          }
        }

        const $customSslCert = $("#CUSTOM_SSL_CERT");
        const $customSslKey = $("#CUSTOM_SSL_KEY");
        const $customSslCertData = $("#CUSTOM_SSL_CERT_DATA");
        const $customSslKeyData = $("#CUSTOM_SSL_KEY_DATA");
        if ($("#USE_CUSTOM_SSL").prop("checked")) {
          const hasPathCert = !!$customSslCert.val();
          const hasPathKey = !!$customSslKey.val();
          const hasDataCert = !!$customSslCertData.val();
          const hasDataKey = !!$customSslKeyData.val();
          const hasValidPaths = hasPathCert && hasPathKey;
          const hasValidData = hasDataCert && hasDataKey;

          if (!hasValidPaths && !hasValidData) {
            const errorMsg = t(
              "validation.custom_ssl_pair_required",
              "When using custom SSL, you must set both the certificate and the key (via file path or data upload).",
            );
            if (!hasPathCert) {
              $customSslCert.addClass("is-invalid");
              setFeedback($customSslCert, errorMsg);
            }
            if (!hasPathKey) {
              $customSslKey.addClass("is-invalid");
              setFeedback($customSslKey, errorMsg);
            }
            // Open the folded pane that holds the first refused field, then focus it
            // Open the folded pane that holds the first refused field, then focus it
            const $firstInvalid = $currentStepContainer
              .find(".is-invalid")
              .first();
            revealField($firstInvalid);
            $firstInvalid.trigger("focus");
            return;
          }
        }

        // A field the pattern check already refused must not be waved through by a
        // unique server name: the DNS answer used to overwrite that verdict.
        if (!isStepValid) return;

        const result = await checkDNS();
        const modal = $("#modal-confirm-dns");
        const $checkUrl = $("#check-url");
        const serverName = getServerName();
        $checkUrl.attr("href", `https://${serverName}/setup/check`);
        isStepValid = false;

        // Built as text nodes: `result` can be a browser error message and the name is user input.
        const confirmText = t(
          "modal.body.confirm_next_step",
          "Are you sure you want to proceed to the next step?",
        );
        if (typeof result === "string") {
          $("#modal-confirm-dns-title").text(
            t("validation.server_name_not_checked", "Server name not checked"),
          );
          $("#dns-check-result")
            .removeClass("alert-danger")
            .addClass("alert-warning")
            .empty()
            .append(document.createTextNode(confirmText), "<br/>")
            .append(document.createTextNode(result));
          modal.modal("show");
        } else if (!result) {
          $("#modal-confirm-dns-title").text(
            t(
              "modal.title.server_name_not_unique",
              "Server Name Is Not Unique",
            ),
          );
          $("#dns-check-result")
            .removeClass("alert-warning")
            .addClass("alert-danger")
            .empty()
            .append(document.createTextNode(confirmText), "<br/>")
            .append(
              document.createTextNode(
                t(
                  "validation.server_name_named_not_unique",
                  'Server name "{{name}}" is not unique.',
                  {
                    name: decodeURIComponent(serverName),
                    interpolation: { escapeValue: false },
                  },
                ),
              ),
            );
          modal.modal("show");
        } else {
          isStepValid = true;
        }
      }

      if (!isStepValid) return;

      currentStep = newStep;
      navigateToStep(newStep);
    } else {
      currentStep = newStep;
      navigateToStep(newStep);
    }
  };

  // Event Handlers

  // Real-time password validation
  $passwordInput.on(
    "input",
    debounce(function () {
      const isValid = validatePassword();
      updateValidationState(this, isValid);
    }, 100),
  );

  // Real-time validation for other plugin settings
  $(document).on(
    "input",
    ".plugin-setting",
    debounce(function (event) {
      const $this = $(event.target);
      const pattern = $this.attr("pattern");
      const value = $this.val();
      const flags = $this.hasClass("plugin-setting-file-text") ? "s" : "";
      const isValid = pattern ? patternAccepts(pattern, flags, value) : true;
      $this
        .toggleClass("is-valid", isValid)
        .toggleClass("is-invalid", !isValid);
    }, 100),
  );

  // Remove validation state on focus out
  $(document).on("focusout", ".plugin-setting", function () {
    $(this).removeClass("is-valid");
    $(".invalid-feedback").remove();
  });

  // Save Settings Button Click
  $saveSettingsButton.on("click", async function (e) {
    e.preventDefault();
    if (currentStep !== 4) return;
    // PROXY protocol makes NGINX refuse this wizard's own connection too: ask before switching it on.
    // `defaultChecked` is what the server rendered, a value that already applies.
    const proxyProtocol = document.getElementById("USE_PROXY_PROTOCOL");
    if (
      !uiReverseProxy &&
      proxyProtocol?.checked &&
      !proxyProtocol.defaultChecked &&
      !(await window.BWProxyProtocolGuard.confirm("yes", () => false))
    )
      return;
    const $subscribeNewsletter = $("#setup-subscribe-newsletter");
    if ($subscribeNewsletter.prop("checked")) {
      const $email = $("#email");

      if (!$email.length || !$email.val() || !$email.get(0).checkValidity()) {
        // Show toast notification instead of validation error
        const feedbackToast = $("#feedback-toast").clone();
        feedbackToast.attr("id", `feedback-toast-${toastNum++}`);
        feedbackToast.addClass("border-warning");
        feedbackToast.find(".toast-header").addClass("text-warning");
        feedbackToast
          .find("span")
          .text(t("newsletter.title", "Join the Newsletter"));
        feedbackToast
          .find("div.toast-body")
          .text(
            t(
              "validation.newsletter_email_invalid",
              "Please enter a valid email address to subscribe to the newsletter.",
            ),
          );
        feedbackToast.appendTo("#feedback-toast-container");
        feedbackToast.toast("show");
        return;
      }

      $("#newsletter-email").val($email.val());
      $("#setup-newsletter-form").submit();
    }

    $("#loadingModal").modal("show");

    // Create a new FormData object
    const formData = new FormData();

    // Append the CSRF token
    formData.append("csrf_token", $csrfTokenInput.val() || "");

    // Append the Theme
    formData.append("theme", $("[name='theme']").val());

    // Append the PRO License Key
    formData.append("pro_license_key", $("#PRO_LICENSE_KEY").val());

    const server_name = getServerName();
    const ui_url = $("#REVERSE_PROXY_URL").val();

    if (!uiUser) {
      formData.append("admin_username", $("#username").val());
      formData.append("admin_email", $("#email").val());
      formData.append("admin_password", $("#password").val());
      formData.append("admin_password_check", $("#confirm_password").val());
      // formData.append("2fa_code", $("#2fa_code").val());
    }

    if (!uiReverseProxy) {
      formData.append("server_name", getServerNames());
      formData.append("ui_host", $("#REVERSE_PROXY_HOST").val());
      formData.append("ui_url", ui_url);
      formData.append(
        "auto_lets_encrypt",
        $("#AUTO_LETS_ENCRYPT").prop("checked") ? "yes" : "no",
      );
      formData.append(
        "lets_encrypt_staging",
        $("#LETS_ENCRYPT_SERVER").val() === "letsencrypt" &&
          $("#USE_LETS_ENCRYPT_STAGING").prop("checked")
          ? "yes"
          : "no",
      );
      formData.append(
        "lets_encrypt_wildcard",
        $("#USE_LETS_ENCRYPT_WILDCARD").prop("checked") ? "yes" : "no",
      );
      formData.append("email_lets_encrypt", $("#EMAIL_LETS_ENCRYPT").val());
      formData.append("lets_encrypt_server", $("#LETS_ENCRYPT_SERVER").val());
      formData.append(
        "lets_encrypt_zerossl_api_key",
        $("#LETS_ENCRYPT_ZEROSSL_API_KEY").val(),
      );
      formData.append(
        "lets_encrypt_zerossl_api_retry",
        $("#LETS_ENCRYPT_ZEROSSL_API_RETRY").val(),
      );
      formData.append(
        "lets_encrypt_zerossl_api_retry_delay",
        $("#LETS_ENCRYPT_ZEROSSL_API_RETRY_DELAY").val(),
      );
      formData.append(
        "lets_encrypt_zerossl_api_connect_timeout",
        $("#LETS_ENCRYPT_ZEROSSL_API_CONNECT_TIMEOUT").val(),
      );
      formData.append(
        "lets_encrypt_zerossl_api_max_time",
        $("#LETS_ENCRYPT_ZEROSSL_API_MAX_TIME").val(),
      );
      formData.append(
        "lets_encrypt_challenge",
        $("#LETS_ENCRYPT_CHALLENGE").find(":selected").val(),
      );
      formData.append(
        "lets_encrypt_profile",
        $("#LETS_ENCRYPT_PROFILE").find(":selected").val(),
      );
      formData.append(
        "lets_encrypt_custom_profile",
        $("#LETS_ENCRYPT_CUSTOM_PROFILE").val(),
      );
      formData.append(
        "lets_encrypt_disable_public_suffixes",
        $("#LETS_ENCRYPT_DISABLE_PUBLIC_SUFFIXES").prop("checked")
          ? "yes"
          : "no",
      );
      formData.append(
        "lets_encrypt_dns_provider",
        $("#LETS_ENCRYPT_DNS_PROVIDER").find(":selected").val(),
      );
      formData.append(
        "lets_encrypt_dns_propagation",
        $("#LETS_ENCRYPT_DNS_PROPAGATION").val(),
      );

      // Fix: Process credentials items as separate entries
      const credentialItems = $("#LETS_ENCRYPT_DNS_CREDENTIAL_ITEMS")
        .val()
        .split(/\r?\n/)
        .map((item) => item.trim())
        .filter((item) => item !== "");

      credentialItems.forEach((item) => {
        formData.append("lets_encrypt_dns_credential_items", item);
      });

      formData.append(
        "use_custom_ssl",
        $("#USE_CUSTOM_SSL").prop("checked") ? "yes" : "no",
      );
      formData.append(
        "custom_ssl_cert_priority",
        $("#CUSTOM_SSL_CERT_PRIORITY").find(":selected").val(),
      );
      formData.append("custom_ssl_cert", $("#CUSTOM_SSL_CERT").val());
      formData.append("custom_ssl_key", $("#CUSTOM_SSL_KEY").val());
      formData.append("custom_ssl_cert_data", $("#CUSTOM_SSL_CERT_DATA").val());
      formData.append("custom_ssl_key_data", $("#CUSTOM_SSL_KEY_DATA").val());

      // Real IP settings
      formData.append(
        "use_real_ip",
        $("#USE_REAL_IP").prop("checked") ? "yes" : "no",
      );
      formData.append(
        "use_proxy_protocol",
        $("#USE_PROXY_PROTOCOL").prop("checked") ? "yes" : "no",
      );
      formData.append("real_ip_from", $("#REAL_IP_FROM").val());
      formData.append("real_ip_header", $("#REAL_IP_HEADER").val());
      formData.append(
        "real_ip_recursive",
        $("#REAL_IP_RECURSIVE").prop("checked") ? "yes" : "no",
      );
      formData.append("real_ip_from_urls", $("#REAL_IP_FROM_URLS").val());
    }

    // Remove beforeunload event to prevent prompt on form submission
    $window.off("beforeunload");

    if (!uiReverseProxy) {
      var api = `https://${server_name}`;
      if (!ui_url.startsWith("/")) {
        api = `${api}/`;
      }
      api = `${api}${ui_url}${ui_url !== "/" ? "/" : ""}check`;
      var redirect = `https://${server_name}/setup/loading?target_endpoint=${api}`;
    } else {
      var redirect = window.location.href.replace("setup", "login");
    }

    // `reload` is false for a refusal: the server answered, so the form still holds what the user
    // typed and a reload would empty it. It stays for a request that got no answer at all.
    const setupFailed = (reload = true) => {
      $("#loadingModal").modal("hide");
      setTimeout(() => {
        const feedbackToast = $("#feedback-toast").clone(); // Clone the feedback toast
        feedbackToast.attr("id", `feedback-toast-${toastNum++}`); // Corrected to set the ID for the failed toast
        feedbackToast.addClass("border-danger");
        feedbackToast.find(".toast-header").addClass("text-danger");
        feedbackToast.find("span").text(t("flash.error", "Error"));
        feedbackToast
          .find("div.toast-body")
          .text(
            t(
              "setup.error.web_ui_setup_failed",
              "Error while setting up web UI. Please try again.",
            ),
          );
        feedbackToast.appendTo("#feedback-toast-container"); // Ensure the toast is appended to the container
        feedbackToast.toast("show");
      }, 400);
      if (reload) {
        setTimeout(() => {
          location.reload();
        }, 2500);
      }
    };

    // Submit the form
    fetch(window.location.href, {
      method: "POST",
      body: formData,
      redirect: "error",
    })
      .then((res) => {
        // This POST waits for the scheduler to finish applying, which can take longer than the
        // reverse proxy's own read timeout (REVERSE_PROXY_READ_TIMEOUT, 60s by default) — and
        // BunkerWeb is proxying this very request. A gateway error therefore does not mean the
        // setup failed, only that we stopped listening: the work carries on server-side and
        // /setup/loading polls until the service is there. Anything else non-2xx is a real
        // refusal and must say so, instead of leaving the spinner up for good, which is what
        // "only act on 200" used to do.
        if (res.ok || res.status >= 500) {
          setTimeout(() => {
            window.location.href = redirect;
          }, 1000);
          return;
        }
        setupFailed(false);
      })
      .catch(() => {
        setupFailed();
      });
  });

  // Next and Previous Step Buttons Click
  $(document).on("click", ".next-step, .previous-step", function (e) {
    e.preventDefault();

    const isNext = $(this).hasClass("next-step");
    const confirmDNS = this.id === "confirm-dns";
    handleStepNavigation(isNext, confirmDNS);
  });

  // General / Advanced accordions: exclusive, both can be folded
  $(".sw-acc-head").on("click", function () {
    const wasOpen = $(this).hasClass("open");
    openAccordion(wasOpen ? null : $(this).data("acc"));
  });

  // Steps already completed stay reachable from the stepper; later ones only through Next
  $(document).on("click", ".sw-step.done", function (e) {
    e.preventDefault();
    const target = parseInt($(this).attr("aria-controls").split("-").pop(), 10);
    if (target < currentStep) navigateToStep(target);
  });

  $(document).on("change", ".sw-toggle .form-check-input", syncSwitchText);

  $(document).on("keydown", ".plugin-setting", function (e) {
    if (e.key === "Enter" || e.keyCode === 13) {
      if ($("#LETS_ENCRYPT_DNS_CREDENTIAL_ITEMS").is(":focus")) return;
      $("#next-step").trigger("click");
    }
  });

  // $2faInput.on("input", function () {
  //   if (uiUser) return;

  //   const $this = $(this);
  //   const value = $this.val();
  //   const isValid = /^[0-9]{6}$/.test(value);
  //   updateValidationState(this, isValid);

  //   $overview2faEnabled
  //     .find("i")
  //     .toggleClass("bx-x text-danger bx-check text-success", false)
  //     .toggleClass("bx-question-mark text-warning", value === "");
  //   $overview2faEnabled.tooltip("enable");
  //   if (value) {
  //     if (isValid) {
  //       $overview2faEnabled
  //         .find("i")
  //         .toggleClass("bx-x text-danger", false)
  //         .toggleClass("bx-check text-success", true);
  //       $overview2faEnabled.tooltip("disable");
  //     } else {
  //       $overview2faEnabled
  //         .find("i")
  //         .toggleClass("bx-check text-success", false)
  //         .toggleClass("bx-x text-danger", true);
  //     }
  //   }
  // });

  $("#LETS_ENCRYPT_CHALLENGE").on("change", function () {
    const challenge = $(this).find(":selected").val();
    const $wildcardCheckbox = $("#USE_LETS_ENCRYPT_WILDCARD");
    const $wildcardCol = $wildcardCheckbox.closest(
      "[data-le-field='wildcard']",
    );
    const $dnsProvider = $("#LETS_ENCRYPT_DNS_PROVIDER");
    const $dnsProviderParent = $dnsProvider.closest(
      "[data-le-field='dns-provider']",
    );
    const $dnsPropagation = $("#LETS_ENCRYPT_DNS_PROPAGATION");
    const $dnsPropagationParent = $dnsPropagation.closest(
      "[data-le-field='dns-propagation']",
    );
    const $dnsCredentialItems = $("#LETS_ENCRYPT_DNS_CREDENTIAL_ITEMS");
    const $dnsCredentialItemsParent = $dnsCredentialItems.closest(
      "[data-le-field='dns-credentials']",
    );

    if (challenge === "http") {
      $wildcardCheckbox.prop("checked", false).prop("disabled", true);
      applyTooltipState(
        $wildcardCol,
        t(
          "tooltip.wildcard_dns_only",
          "Wildcard certificates are only supported with the DNS challenge type.",
        ),
        "tooltip.wildcard_dns_only",
      );

      $dnsProvider.prop("disabled", true);
      applyTooltipState(
        $dnsProviderParent,
        t(
          "tooltip.dns_provider_dns_only",
          "DNS provider selection is only applicable for DNS challenges.",
        ),
        "tooltip.dns_provider_dns_only",
      );

      $dnsPropagation.prop("disabled", true);
      applyTooltipState(
        $dnsPropagationParent,
        t(
          "tooltip.dns_propagation_dns_only",
          "DNS propagation delay is only applicable for DNS challenges.",
        ),
        "tooltip.dns_propagation_dns_only",
      );

      $dnsCredentialItems.prop("disabled", true);
      applyTooltipState(
        $dnsCredentialItemsParent,
        t(
          "tooltip.dns_credentials_dns_only",
          "Credentials are only applicable for DNS challenges.",
        ),
        "tooltip.dns_credentials_dns_only",
      );
    } else {
      $wildcardCheckbox.prop("disabled", false);
      resetTooltipState($wildcardCol);

      $dnsProvider.prop("disabled", false);
      resetTooltipState($dnsProviderParent);

      $dnsPropagation.prop("disabled", false);
      resetTooltipState($dnsPropagationParent);

      $dnsCredentialItems.prop("disabled", false);
      resetTooltipState($dnsCredentialItemsParent);
    }
    syncSwitchText();
  });

  $("#acme-server-tabs").on("click", "[data-acme-server]", function () {
    setAcmeServerPane($(this).data("acme-server"));
  });

  $("#LETS_ENCRYPT_SERVER").on("change", function () {
    setAcmeServerPane($(this).val());
  });

  $("#USE_CUSTOM_SSL").on("change", function () {
    const isChecked = $(this).prop("checked");
    const $certPriority = $("#CUSTOM_SSL_CERT_PRIORITY");
    const $cert = $("#CUSTOM_SSL_CERT");
    const $key = $("#CUSTOM_SSL_KEY");
    const $certData = $("#CUSTOM_SSL_CERT_DATA");
    const $keyData = $("#CUSTOM_SSL_KEY_DATA");

    $certPriority.prop("disabled", !isChecked);
    $cert.prop("disabled", !isChecked);
    $key.prop("disabled", !isChecked);
    $certData.prop("disabled", !isChecked);
    $keyData.prop("disabled", !isChecked);

    // Also disable/enable file upload sub-elements
    $("#custom-ssl-cert-data-upload, #custom-ssl-key-data-upload").prop(
      "disabled",
      !isChecked,
    );
    $("#custom-ssl-cert-data-manual, #custom-ssl-key-data-manual").prop(
      "disabled",
      !isChecked,
    );
    $(
      '.plugin-setting-file-mode-toggle[data-file-input="#CUSTOM_SSL_CERT_DATA"], .plugin-setting-file-mode-toggle[data-file-input="#CUSTOM_SSL_KEY_DATA"]',
    ).prop("disabled", !isChecked);
  });

  // Fixed: Modify the newsletter form click handler to prevent interference with checkbox
  $("#setup-newsletter-form").on("click", function (e) {
    // Don't handle clicks on the checkbox itself or its label
    if (
      $(e.target).is(
        '#setup-subscribe-newsletter, label[for="setup-subscribe-newsletter"]',
      )
    ) {
      return true;
    }
    e.preventDefault();
    const $checkbox = $("#setup-subscribe-newsletter");
    $checkbox.prop("checked", !$checkbox.prop("checked"));
    $checkbox.trigger("change");
  });

  $("#setup-subscribe-newsletter").on("change", function () {
    $("#email-optional").toggleClass("d-none", this.checked);
  });

  // File setting: read uploaded file content into the hidden input
  $(document).on("change", ".plugin-setting-file-upload", function () {
    const $uploadInput = $(this);
    const hiddenSelector = $uploadInput.data("fileInput");
    const $hidden = $(hiddenSelector);
    if (!$hidden.length) return;

    const file = this.files && this.files[0];
    if (!file) return;

    const reader = new FileReader();
    reader.onload = function (e) {
      const content = e.target.result
        .replace(/\r\n/g, "\n")
        .replace(/\r/g, "\n");
      $hidden.val(content);
      const $wrapper = $hidden.closest(".plugin-file-setting-wrapper");
      const $status = $wrapper.find(".plugin-setting-file-status");
      if ($status.length) {
        $status.text(
          t(
            "setup.file.loaded_from",
            "Loaded from {{name}} \u00b7 characters: {{count}}",
            {
              name: file.name,
              count: content.length,
              interpolation: { escapeValue: false },
            },
          ),
        );
      }
      const $manual = $wrapper.find(".plugin-setting-file-manual");
      if ($manual.length) $manual.val(content);
    };
    reader.onerror = function () {
      const $wrapper = $hidden.closest(".plugin-file-setting-wrapper");
      const $status = $wrapper.find(".plugin-setting-file-status");
      if ($status.length)
        $status.text(t("setup.file.read_error", "Error reading file"));
    };
    reader.readAsText(file);
  });

  // File setting: toggle between upload and manual text entry
  $(document).on("click", ".plugin-setting-file-mode-toggle", function () {
    const $toggle = $(this);
    const hiddenSelector = $toggle.data("fileInput");
    const $hidden = $(hiddenSelector);
    if (!$hidden.length) return;

    const $wrapper = $hidden.closest(".plugin-file-setting-wrapper");
    const $uploadInput = $wrapper.find(".plugin-setting-file-upload");
    const $manual = $wrapper.find(".plugin-setting-file-manual");
    const $icon = $toggle.find("i");
    const currentMode = $toggle.data("mode");

    if (currentMode === "upload") {
      $uploadInput.addClass("d-none");
      $manual.removeClass("d-none");
      $toggle.data("mode", "manual");
      $toggle.attr("data-bs-original-title", $toggle.data("manualLabel"));
      $icon.removeClass("bx-edit-alt").addClass("bx-upload");
    } else {
      $uploadInput.removeClass("d-none");
      $manual.addClass("d-none");
      $toggle.data("mode", "upload");
      $toggle.attr("data-bs-original-title", $toggle.data("uploadLabel"));
      $icon.removeClass("bx-upload").addClass("bx-edit-alt");
    }
  });

  // File setting: sync manual textarea edits back to the hidden input
  $(document).on("input", ".plugin-setting-file-manual", function () {
    const $manual = $(this);
    const hiddenSelector = $manual.data("fileInput");
    const $hidden = $(hiddenSelector);
    if (!$hidden.length) return;

    const content = $manual.val().replace(/\r\n/g, "\n").replace(/\r/g, "\n");
    $hidden.val(content);

    const $wrapper = $hidden.closest(".plugin-file-setting-wrapper");
    const $status = $wrapper.find(".plugin-setting-file-status");
    if ($status.length) {
      $status.text(
        content
          ? t("setup.file.content_entered", "Entered characters: {{count}}", {
              count: content.length,
              interpolation: { escapeValue: false },
            })
          : $status.data("emptyText") ||
              t("status.no_file_selected", "No file selected"),
      );
    }
  });

  // Before Unload Event to Warn Users About Unsaved Changes, once the user has typed or
  // toggled something in the wizard. Only real user events count: the init code below
  // fires `change` itself, and the topbar (language, theme) is outside `.sw-wizard`.
  let wizardDirty = false;
  $(document).on("input change", ".sw-wizard", function (e) {
    if (e.originalEvent && e.originalEvent.isTrusted) wizardDirty = true;
  });
  $window.on("beforeunload", function (e) {
    if (!wizardDirty) return undefined;
    const message =
      "Are you sure you want to leave? Changes you made may not be saved.";
    e.returnValue = message; // Standard for most browsers
    return message; // Required for some browsers
  });

  setAcmeServerPane($("#LETS_ENCRYPT_SERVER").val());
  $("#LETS_ENCRYPT_CHALLENGE").trigger("change");
  $("#USE_CUSTOM_SSL").trigger("change");

  // PRO License Key unlock effect
  if ($proLicenseKey.length && $proCard.length) {
    /**
     * Loads the canvas-confetti library on demand.
     * @returns {Promise} Resolves with the confetti function.
     */
    const loadConfetti = () => {
      return new Promise((resolve, reject) => {
        if (window.confetti) {
          resolve(window.confetti);
          return;
        }
        const src = $proLicenseKey.data("confetti-src");
        if (!src) {
          reject(new Error("No confetti source URL"));
          return;
        }
        const script = document.createElement("script");
        script.src = src;
        script.onload = () => resolve(window.confetti);
        script.onerror = () => reject(new Error("Failed to load confetti"));
        document.head.appendChild(script);
      });
    };

    /**
     * Fires a confetti burst from the pro-card's position.
     */
    const fireProConfetti = async () => {
      try {
        const confettiFn = await loadConfetti();
        const cardRect = $proCard[0].getBoundingClientRect();
        const x = (cardRect.left + cardRect.width / 2) / window.innerWidth;
        const y = (cardRect.top + cardRect.height / 4) / window.innerHeight;

        // Main burst — BunkerWeb brand colors
        confettiFn({
          particleCount: 60,
          spread: 70,
          origin: { x, y },
          colors: ["#2eac68", "#0b5577", "#0b354a", "#35728e", "#ffffff"],
          ticks: 120,
          gravity: 1.2,
          scalar: 0.9,
          disableForReducedMotion: true,
        });

        // Secondary burst slightly delayed for a layered feel
        setTimeout(() => {
          confettiFn({
            particleCount: 30,
            spread: 100,
            origin: { x, y: y + 0.05 },
            colors: ["#2eac68", "#0b5577", "#ffffff"],
            ticks: 100,
            gravity: 1.5,
            scalar: 0.7,
            disableForReducedMotion: true,
          });
        }, 150);
      } catch (e) {
        // Confetti is purely decorative — fail silently
        console.warn("Confetti effect unavailable:", e.message);
      }
    };

    $proLicenseKey.on(
      "input",
      debounce(function () {
        const hasValue = $(this).val().length > 0;

        if (hasValue && !proUnlocked) {
          proUnlocked = true;
          $(this).addClass("pro-unlocked");
          $proCard.addClass("pro-card-unlocked");
          fireProConfetti();
        } else if (!hasValue && proUnlocked) {
          proUnlocked = false;
          $(this).removeClass("pro-unlocked");
          $proCard.removeClass("pro-card-unlocked");
        }
      }, 50),
    );
  }

  // Initialize the UI based on the initial step
  syncSwitchText();
  toggleButtonStates();
});
