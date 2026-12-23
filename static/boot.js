/* The look this window was left in, before the first paint. */
try {
  const root = document.documentElement.dataset, z = localStorage.getItem("hr.text");
  root.theme = localStorage.getItem("hr.theme") || "styx";
  root.style = localStorage.getItem("hr.style") || "clay";
  if (z) root.text = z;
} catch { /* no storage: the defaults */ }
