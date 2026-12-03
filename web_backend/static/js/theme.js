// Aplica o tema salvo antes da renderização (evita "piscar" claro/escuro).
(function () {
  var saved = localStorage.getItem("cpa-theme");
  var dark = saved ? saved === "dark" : window.matchMedia("(prefers-color-scheme: dark)").matches;
  document.documentElement.setAttribute("data-theme", dark ? "dark" : "light");
})();
