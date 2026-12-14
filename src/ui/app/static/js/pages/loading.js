$(document).ready(function () {
  // Retrieve targetEndpoint and nextEndpoint from server-side variables safely
  const $targetEndpoint = $("#target-endpoint");
  const targetEndpoint = $targetEndpoint.length
    ? $targetEndpoint.val().trim()
    : null;

  let nextEndpoint = $("#next-endpoint").val().trim();

  // Function to validate and sanitize the URL
  function sanitizeUrl(url) {
    try {
      if (!url) return null;
      // Disallow protocol-relative or scheme-specified values early
      if (/^\s*\/\//.test(url) || /:\/\//.test(url)) return null;
      // Ensure single leading slash path
      const rel = url.trim();
      if (!rel.startsWith("/") || rel.startsWith("//")) return null;
      // Construct URL relative to origin to normalize
      const validUrl = new URL(rel, window.location.origin);
      // Enforce same origin and that original was a simple path (no scheme injected)
      if (validUrl.origin !== window.location.origin) return null;
      // After normalization the pathname can still begin with "//" (e.g. "/..//evil"
      // collapses to "//evil"), which re-parses as a protocol-relative, cross-origin URL
      // when navigated; collapse leading slashes so the result stays strictly same-origin.
      const safePath = validUrl.pathname.replace(/^\/+/, "/");
      return safePath + validUrl.search + validUrl.hash;
    } catch (e) {
      console.error("Invalid URL detected:", url);
    }
    return null; // Return null if the URL is invalid
  }

  // Sanitize nextEndpoint
  nextEndpoint = sanitizeUrl(nextEndpoint);
  if (!nextEndpoint) {
    console.error("Invalid or missing nextEndpoint. Redirect aborted.");
    return; // Abort further execution if the endpoint is invalid
  }

  // Poll every 2 seconds, the next poll starting when the previous one has ended: a slow answer is
  // waited for instead of being piled up behind by new requests.
  var leaving = false;
  var reloadingTimer = setTimeout(check_reloading, 500); // Run after a brief delay

  function schedule_next_check() {
    reloadingTimer = setTimeout(check_reloading, 2000);
  }

  // Function to check if reloading is needed
  function check_reloading() {
    $.ajax({
      url: targetEndpoint
        ? targetEndpoint
        : location.href.replace("/loading", "/check_reloading"),
      method: "GET",
      dataType: "json",
      timeout: 10000, // the server answers in well under a second; this only bounds a hung connection
      success: function (response) {
        if (
          response &&
          (response.message === "ok" || response.reloading === false)
        ) {
          const redirectUrl = new URL(nextEndpoint, window.location.origin);
          // Belt-and-suspenders: never navigate cross-origin even if nextEndpoint slips through.
          if (redirectUrl.origin !== window.location.origin) return;
          if (window.location.hash) {
            redirectUrl.hash = window.location.hash;
          }
          leaving = true;
          window.location.href = redirectUrl.href;
        }
      },
      complete: function () {
        // Every outcome but a redirect, errors and timeouts included, keeps polling.
        if (!leaving) schedule_next_check();
      },
      error: function (jqXHR, textStatus, errorThrown) {
        if (textStatus === "timeout") {
          console.warn("Request timed out.");
        } else if (textStatus === "parsererror") {
          if (
            !$targetEndpoint.length &&
            !window.location.pathname.includes("/setup/loading")
          ) {
            const redirectUrl =
              jqXHR.getResponseHeader("Location") || nextEndpoint;
            const finalUrl = new URL(redirectUrl, window.location.origin);
            // Never follow a cross-origin Location (or next) value.
            if (finalUrl.origin !== window.location.origin) return;
            if (window.location.hash) {
              finalUrl.hash = window.location.hash;
            }
            leaving = true;
            window.location.href = finalUrl.href;
          }
        } else {
          console.error(
            "AJAX request failed:",
            jqXHR.status,
            textStatus,
            errorThrown,
          );
        }
      },
    });
  }
});
