/* The theme of the site: the one of the system ("Auto"), or the one the reader chose
   in the footer. Loaded in the head, so that a page is not drawn in the wrong colours
   first. Without scripts there is no switcher and the site follows the system. */
(function () {
  "use strict";

  var KEY = "theme";
  var CHOICES = [["auto", "Auto"], ["light", "Light"], ["dark", "Dark"]];
  var root = document.documentElement;

  function remembered() {
    // The storage of the browser may be closed: the site follows the system then.
    try {
      var value = localStorage.getItem(KEY);
      return value === "light" || value === "dark" ? value : "auto";
    } catch (error) {
      return "auto";
    }
  }

  function remember(choice) {
    try {
      if (choice === "auto") localStorage.removeItem(KEY);
      else localStorage.setItem(KEY, choice);
    } catch (error) {
      // The choice lasts for this page only.
    }
  }

  function apply(choice) {
    if (choice === "auto") root.removeAttribute("data-theme");
    else root.setAttribute("data-theme", choice);
  }

  var current = remembered();
  apply(current);

  document.addEventListener("DOMContentLoaded", function () {
    var place = document.querySelector(".footer .wrap");
    if (!place) return;
    var group = document.createElement("div");
    group.className = "theme";
    group.setAttribute("role", "group");
    group.setAttribute("aria-label", "Theme");
    var buttons = CHOICES.map(function (choice) {
      var button = document.createElement("button");
      button.type = "button";
      button.textContent = choice[1];
      button.addEventListener("click", function () {
        current = choice[0];
        apply(current);
        remember(current);
        show();
      });
      group.appendChild(button);
      return button;
    });
    function show() {
      buttons.forEach(function (button, index) {
        button.setAttribute("aria-pressed", String(CHOICES[index][0] === current));
      });
    }
    show();
    place.appendChild(group);
  });
})();
