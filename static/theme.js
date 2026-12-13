/* Apply the stored/system theme before paint; no business logic. */
(function () {
  "use strict";
  var root = document.documentElement;
  var stored = null;
  try { stored = window.localStorage.getItem("staffloop.theme"); } catch (error) {}
  var prefersDark = window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches;
  var theme = stored === "dark" || stored === "light" ? stored : prefersDark ? "dark" : "light";
  root.setAttribute("data-theme", theme);
  root.style.colorScheme = theme;
  root.classList.add("js");
  function syncMeta() {
    var meta = document.querySelector('meta[name="theme-color"]');
    if (meta) meta.setAttribute("content", theme === "dark" ? "#101713" : "#fffdfa");
  }
  syncMeta();
  document.addEventListener("DOMContentLoaded", syncMeta);
})();
