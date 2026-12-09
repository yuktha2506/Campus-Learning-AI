const themeRoot = document.documentElement;
const systemTheme = window.matchMedia("(prefers-color-scheme: dark)");
const themeKey = "campus-theme";

try {
  const savedTheme = localStorage.getItem(themeKey);
  if (savedTheme === "light" || savedTheme === "dark") themeRoot.dataset.theme = savedTheme;
} catch {
  // The system theme still applies when browser storage is unavailable.
}

document.addEventListener("DOMContentLoaded", () => {
  const toggle = document.querySelector("#theme-toggle");
  const icon = toggle.querySelector("use");
  const currentTheme = () => themeRoot.dataset.theme || (systemTheme.matches ? "dark" : "light");

  function updateToggle() {
    const dark = currentTheme() === "dark";
    const label = dark ? "Switch to light theme" : "Switch to dark theme";
    toggle.setAttribute("aria-label", label);
    toggle.title = label;
    icon.setAttribute("href", dark ? "#i-sun" : "#i-moon");
  }

  toggle.addEventListener("click", () => {
    const theme = currentTheme() === "dark" ? "light" : "dark";
    themeRoot.dataset.theme = theme;
    updateToggle();
    try {
      localStorage.setItem(themeKey, theme);
    } catch {
      // The selected theme still applies to the current page.
    }
  });
  systemTheme.addEventListener("change", updateToggle);
  updateToggle();
});
