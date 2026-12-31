/* Progressive enhancement only: every page is complete without this file. */
(() => {
  const root = document.documentElement;
  const header = document.querySelector("[data-header]");
  const navigation = document.querySelector("[data-navigation]");
  const menuButton = document.querySelector("[data-menu-button]");
  const themeButton = document.querySelector("[data-theme-toggle]");
  const yearField = document.querySelector("[data-current-year]");

  /* Theme ---------------------------------------------------------------- */

  const describeTheme = () => {
    if (!themeButton) return;
    const nextTheme = root.dataset.theme === "dark" ? "light" : "dark";
    themeButton.setAttribute("aria-label", `Switch to ${nextTheme} theme`);
    themeButton.setAttribute("title", `Switch to ${nextTheme} theme`);
  };

  describeTheme();

  themeButton?.addEventListener("click", () => {
    root.dataset.theme = root.dataset.theme === "dark" ? "light" : "dark";
    try {
      localStorage.setItem("theme", root.dataset.theme);
    } catch (error) {
      // Switching still works for this page when storage is blocked.
    }
    describeTheme();
  });

  /* Navigation ----------------------------------------------------------- */

  const setMenu = (open, restoreFocus = false) => {
    if (!navigation || !menuButton) return;
    navigation.classList.toggle("is-open", open);
    menuButton.setAttribute("aria-expanded", String(open));
    menuButton.setAttribute("aria-label", open ? "Close menu" : "Open menu");
    if (open) navigation.querySelector("a")?.focus();
    else if (restoreFocus) menuButton.focus();
  };

  menuButton?.addEventListener("click", () => {
    setMenu(!navigation?.classList.contains("is-open"));
  });

  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && navigation?.classList.contains("is-open")) {
      setMenu(false, true);
    }
  });

  document.addEventListener("click", (event) => {
    if (!navigation?.classList.contains("is-open")) return;
    if (navigation.contains(event.target) || menuButton?.contains(event.target)) return;
    setMenu(false);
  });

  /* On the home page the name joins the header once the large one is gone. */
  const brand = document.querySelector("[data-brand]");
  const title = document.querySelector(".hello-name");
  if (brand && title) {
    const watch = () => {
      const { bottom } = title.getBoundingClientRect();
      brand.classList.toggle("is-shown", bottom < 40 || scrollY > 0.4 * innerHeight);
    };
    watch();
    window.addEventListener("scroll", watch, { passive: true });
  }

  /* Titles ---------------------------------------------------------------- */

  /* Measure each line of a stretched title, so that all of them end flush. */
  const measure = () => {
    for (const line of document.querySelectorAll(".lockup-line")) {
      const size = parseFloat(getComputedStyle(line).fontSize);
      const em = line.offsetWidth / size;
      if (em > 1) line.style.setProperty("--em", (em + 0.04).toFixed(3));
    }
  };
  document.fonts?.load('820 40px "Mona Sans"').then(measure).catch(() => {});

  /* Footer --------------------------------------------------------------- */

  if (yearField) yearField.textContent = String(new Date().getFullYear());
})();
