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
})();
