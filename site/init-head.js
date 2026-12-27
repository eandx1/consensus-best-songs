(function () {
  var mode = "auto";
  try {
    var stored = window.localStorage.getItem("stereo-record-theme");
    if (stored === "light" || stored === "dark") mode = stored;
  } catch {
    // Ignore storage access errors in strict privacy modes.
  }
  var skin =
    mode === "light" || mode === "dark"
      ? mode
      : window.matchMedia &&
          window.matchMedia("(prefers-color-scheme: light)").matches
        ? "light"
        : "dark";
  document.documentElement.setAttribute("data-skin", skin);
  var themeMeta = document.querySelector('meta[name="theme-color"]');
  if (themeMeta) {
    themeMeta.setAttribute("content", skin === "light" ? "#f3f2ed" : "#0a0f17");
  }
  var schemeMeta = document.querySelector('meta[name="color-scheme"]');
  if (schemeMeta) {
    schemeMeta.setAttribute("content", skin);
  }

  window.va =
    window.va ||
    function () {
      (window.vaq = window.vaq || []).push(arguments);
    };
  var host = window.location.hostname;
  var isProd =
    host === "thestereorecord.com" || host.endsWith(".thestereorecord.com");
  var isOptedOut = false;
  try {
    isOptedOut = window.localStorage.getItem("va-disable") === "true";
  } catch {
    // Ignore storage access errors in strict privacy modes.
  }
  if (isProd && !isOptedOut) {
    var script = document.createElement("script");
    script.src = "/_vercel/insights/script.js";
    script.defer = true;
    document.head.appendChild(script);
  }
})();
