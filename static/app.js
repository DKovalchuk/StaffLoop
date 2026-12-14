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

  function applyTheme(theme) {
    var root = document.documentElement;
    root.setAttribute("data-theme", theme);
    root.style.colorScheme = theme;
    var meta = document.querySelector('meta[name="theme-color"]');
    if (meta) meta.setAttribute("content", theme === "dark" ? "#101713" : "#fffdfa");
    document.querySelectorAll("[data-theme-toggle]").forEach(function (button) {
      var dark = theme === "dark";
      button.setAttribute("aria-pressed", dark ? "true" : "false");
      button.setAttribute("aria-label", dark ? button.dataset.labelLight : button.dataset.labelDark);
    });
  }

  function initTheme() {
    var root = document.documentElement;
    applyTheme(root.getAttribute("data-theme") || "light");
    document.querySelectorAll("[data-theme-toggle]").forEach(function (button) {
      button.addEventListener("click", function () {
        var next = root.getAttribute("data-theme") === "dark" ? "light" : "dark";
        try { window.localStorage.setItem("staffloop.theme", next); } catch (error) {}
        applyTheme(next);
      });
    });
    window.addEventListener("storage", function (event) {
      if (event.key === "staffloop.theme" && (event.newValue === "dark" || event.newValue === "light")) {
        applyTheme(event.newValue);
      }
    });
  }

  function persistLocale(locale) {
    try { window.localStorage.setItem("staffloop.locale", locale); } catch (error) {}
  }

  function initLocale() {
    var form = document.querySelector("[data-locale-form]");
    var select = document.getElementById("locale-select");
    if (!form || !select) return;
    select.addEventListener("change", function () {
      var locale = select.value;
      persistLocale(locale);
      var csrf = form.querySelector('input[name="_csrf"]');
      var body = new URLSearchParams({ locale: locale });
      if (csrf && csrf.value) body.append("_csrf", csrf.value);
      select.setAttribute("aria-busy", "true");
      window.fetch("/ui/locale", {
        method: "POST",
        credentials: "same-origin",
        headers: {
          "Content-Type": "application/x-www-form-urlencoded;charset=UTF-8",
          "X-Requested-With": "fetch"
        },
        body: body.toString()
      }).then(function (response) {
        if (response.ok) {
          window.location.reload();
        } else {
          form.submit();
        }
      }).catch(function () {
        form.submit();
      });
    });

    // A stored browser choice follows the user across tabs and devices when the
    // server has no explicit cookie yet. One guarded reload prevents loops.
    var stored = null;
    try { stored = window.localStorage.getItem("staffloop.locale"); } catch (error) {}
    var current = document.documentElement.getAttribute("lang");
    var explicit = window.location.search.indexOf("lang=") !== -1;
    var syncKey = "staffloop.locale.synced";
    if (stored && stored !== current && !explicit && !window.sessionStorage.getItem(syncKey)) {
      document.cookie = "sl_locale=" + encodeURIComponent(stored) + "; path=/; max-age=31536000; SameSite=Lax";
      window.sessionStorage.setItem(syncKey, "1");
      window.location.reload();
    } else if (explicit || stored === current) {
      window.sessionStorage.removeItem(syncKey);
    }
  }

  // Copy-to-clipboard for one-time links (CSP forbids inline handlers).
  function initCopyButtons() {
    document.addEventListener("click", function (event) {
      var button = event.target && event.target.closest ? event.target.closest("[data-copy]") : null;
      if (!button) return;
      var source = document.querySelector(button.getAttribute("data-copy"));
      if (!source) return;
      var value = source.value || source.textContent || "";
      var done = button.getAttribute("data-copy-done");
      var original = button.textContent;
      function feedback() {
        if (!done) return;
        button.textContent = done;
        window.setTimeout(function () { button.textContent = original; }, 2000);
      }
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(value).then(feedback).catch(function () {});
      }
    });
  }

  document.addEventListener("DOMContentLoaded", function () {
    dismissToasts();
    focusFirstError();
    initTheme();
    initLocale();
    initCopyButtons();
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

  // Calendar keyboard navigation: arrows move between day links, Enter opens the day.
  document.addEventListener("keydown", function (event) {
    var target = event.target;
    if (!target || !target.closest || !target.closest("[data-calendar-day]")) return;
    var links = Array.prototype.slice.call(document.querySelectorAll("[data-calendar-day]"));
    var index = links.indexOf(target.closest("[data-calendar-day]"));
    var delta = { ArrowLeft: -1, ArrowRight: 1, ArrowUp: -7, ArrowDown: 7 }[event.key];
    if (index === -1 || delta === undefined) return;
    var next = links[index + delta];
    if (next) {
      event.preventDefault();
      next.focus();
    }
  });
})();
