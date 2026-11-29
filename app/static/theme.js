(() => {
  const key = "fixhub.theme";
  const root = document.documentElement;
  let mode = "light";
  try {
    if (localStorage.getItem(key) === "dark") mode = "dark";
  } catch {
    // The switch still works for the current page when storage is unavailable.
  }
  root.dataset.bsTheme = mode;

  document.addEventListener("DOMContentLoaded", () => {
    const toggle = document.querySelector("[data-theme-toggle]");
    if (!toggle) return;
    function render() {
      root.dataset.bsTheme = mode;
      toggle.setAttribute("aria-checked", String(mode === "dark"));
      toggle.textContent = mode === "dark" ? "Dark" : "Light";
      toggle.hidden = false;
    }
    toggle.onclick = () => {
      mode = mode === "dark" ? "light" : "dark";
      try {
        localStorage.setItem(key, mode);
      } catch {}
      render();
    };
    render();
  });
})();
