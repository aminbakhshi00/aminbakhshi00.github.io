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

  /* Masthead ------------------------------------------------------------- */

  const markScroll = () => header?.classList.toggle("is-scrolled", window.scrollY > 8);
  markScroll();
  window.addEventListener("scroll", markScroll, { passive: true });

  /* Reveals -------------------------------------------------------------- */

  const revealable =
    ".band .section-title, .band .prose > p, .band-tint .interest-list li, .news-list li, " +
    ".area, .project, .publication, .entry, .skill-group, .next-page";

  if ("IntersectionObserver" in window && !matchMedia("(prefers-reduced-motion: reduce)").matches) {
    const observer = new IntersectionObserver(
      (entries) => {
        const arriving = entries.filter((entry) => entry.isIntersecting);
        arriving.forEach(({ target }, index) => {
          observer.unobserve(target);
          target.style.setProperty("--wait", `${index * 70}ms`);
          target.classList.add("is-shown");
          target.addEventListener(
            "transitionend",
            () => target.classList.remove("reveal", "is-shown"),
            { once: true },
          );
        });
      },
      { rootMargin: "0px 0px -8% 0px" },
    );
    for (const element of document.querySelectorAll(revealable)) {
      // Anything already on screen stays put, so nothing flashes on load.
      if (element.getBoundingClientRect().top < window.innerHeight) continue;
      element.classList.add("reveal");
      observer.observe(element);
    }
  }

  /* Footer --------------------------------------------------------------- */

  if (yearField) yearField.textContent = String(new Date().getFullYear());
})();
