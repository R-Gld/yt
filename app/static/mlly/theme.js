(() => {
  const root = document.documentElement, KEY = "mlly-theme";
  const auto = () => { const h = new Date().getHours(); return h >= 6 && h < 18 ? "jour" : "nuit"; };
  const next = () => {
    const date = new Date(), h = date.getHours();
    date.setHours(h < 6 ? 6 : h < 18 ? 18 : 30, 0, 0, 0);
    return date.getTime();
  };
  const read = () => {
    try {
      const saved = JSON.parse(localStorage.getItem(KEY));
      return saved && saved.until > Date.now() && ["jour", "nuit"].includes(saved.t) ? saved.t : null;
    } catch { return null; }
  };
  const apply = theme => {
    root.dataset.theme = theme;
    document.querySelector("meta[name=theme-color]").content = theme === "jour" ? "#efe6d6" : "#040504";
  };
  const refresh = () => apply(read() || auto());
  refresh();
  setInterval(refresh, 60000);
  document.addEventListener("visibilitychange", () => { if (!document.hidden) refresh(); });
  document.addEventListener("click", event => {
    if (!event.target.closest("#theme")) return;
    const theme = root.dataset.theme === "jour" ? "nuit" : "jour";
    apply(theme);
    try { localStorage.setItem(KEY, JSON.stringify({ t: theme, until: next() })); } catch {}
  });
})();
