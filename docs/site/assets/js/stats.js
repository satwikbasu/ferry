/* Home page banner: visitors, downloads, last update.
   The numbers come from assets/stats.json, which is written while the site is built
   (.github/scripts/site_stats.py). A tile is only shown when its number exists. */
(function () {
  "use strict";
  var box = document.getElementById("stats");
  if (!box || !window.fetch) return;

  var reduce = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  var nf = new Intl.NumberFormat(document.documentElement.lang || "en");

  function tile(name) { return box.querySelector('[data-stat="' + name + '"]'); }

  // Counts up to the number (a short, eased run), or just shows it for people who asked for less motion.
  function countUp(el, to) {
    if (reduce || to < 3 || !window.requestAnimationFrame) { el.textContent = nf.format(to); return; }
    var start = null, ms = 900;
    function step(now) {
      if (start === null) start = now;
      var p = Math.min(1, (now - start) / ms), eased = 1 - Math.pow(1 - p, 3);
      el.textContent = nf.format(Math.round(to * eased));
      if (p < 1) window.requestAnimationFrame(step);
    }
    window.requestAnimationFrame(step);
  }

  function showNumber(name, value) {
    if (typeof value !== "number" || !isFinite(value) || value < 0) return false;
    var t = tile(name);
    if (!t) return false;
    t.hidden = false;
    countUp(t.querySelector(".num"), value);
    return true;
  }

  fetch("assets/stats.json", { cache: "no-cache" })
    .then(function (r) { return r.ok ? r.json() : Promise.reject(new Error("no stats")); })
    .then(function (d) {
      var shown = showNumber("visitors", d.visitors);
      shown = showNumber("downloads", d.downloads) || shown;
      var last = d.last_update, when = last && new Date(last.date);
      if (when && !isNaN(when.getTime())) {
        var t = tile("update");
        t.hidden = false;
        t.querySelector(".num").textContent = when.toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" });
        t.querySelector(".sub").textContent = last.version ? "Version " + last.version : "";
        shown = true;
      }
      if (shown) box.hidden = false;
    })
    .catch(function () { /* no numbers yet: the banner simply stays hidden */ });
})();
