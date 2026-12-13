/* StaffLoop UI: small progressive enhancements only; no business rules. */
(function () {
  "use strict";

  function dismissToasts() {
    var region = document.getElementById("toast-region");
    if (!region) return;
    region.querySelectorAll(".toast").forEach(function (toast) {
      window.setTimeout(function () {
        toast.remove();
      }, 6000);
    });
  }

  function focusFirstError() {
    var summary = document.querySelector("[data-error-summary]");
    if (summary) {
      summary.focus();
    }
  }

  document.addEventListener("DOMContentLoaded", function () {
    dismissToasts();
    focusFirstError();
  });

  // Form validation errors must be swapped in, not dropped: HTMX skips 4xx bodies
  // by default, but the server returns the form fragment for 422.
  document.addEventListener("htmx:beforeSwap", function (event) {
    if (event.detail.xhr.status === 422) {
      event.detail.shouldSwap = true;
      event.detail.isError = false;
    }
  });

  document.addEventListener("htmx:afterSwap", function () {
    focusFirstError();
  });
})();
