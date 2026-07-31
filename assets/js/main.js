(() => {
  const root = document.documentElement;
  const header = document.querySelector("[data-header]");
  const menuButton = document.querySelector("[data-menu-button]");
  const navigation = document.querySelector("[data-navigation]");
  const themeButton = document.querySelector("[data-theme-toggle]");
  const heroVisual = document.querySelector("[data-hero-visual]");
  const directionButtons = document.querySelectorAll(".direction-button[data-direction]");
  const directionCaption = document.querySelector("[data-direction-caption]");
  const filterButtons = document.querySelectorAll("[data-filter]");
  const publications = document.querySelectorAll("[data-publication]");
  const year = document.querySelector("[data-current-year]");

  let savedTheme = null;
  try {
    savedTheme = localStorage.getItem("theme");
  } catch (error) {
    savedTheme = null;
  }
  const prefersDark = window.matchMedia("(prefers-color-scheme: dark)").matches;
  if (savedTheme === "dark" || (!savedTheme && prefersDark)) {
    root.dataset.theme = "dark";
  }

  const updateThemeLabel = () => {
    if (!themeButton) return;
    const isDark = root.dataset.theme === "dark";
    themeButton.setAttribute("aria-label", `Switch to ${isDark ? "light" : "dark"} theme`);
    themeButton.setAttribute("title", `Switch to ${isDark ? "light" : "dark"} theme`);
  };

  updateThemeLabel();

  themeButton?.addEventListener("click", () => {
    const nextTheme = root.dataset.theme === "dark" ? "light" : "dark";
    root.dataset.theme = nextTheme;
    try {
      localStorage.setItem("theme", nextTheme);
    } catch (error) {
      // Theme switching still works for the current page.
    }
    updateThemeLabel();
  });

  const closeMenu = (restoreFocus = false) => {
    if (!menuButton || !navigation) return;
    navigation.classList.remove("is-open");
    menuButton.setAttribute("aria-expanded", "false");
    menuButton.setAttribute("aria-label", "Open navigation");
    if (restoreFocus) menuButton.focus();
  };

  menuButton?.addEventListener("click", () => {
    const isOpen = navigation?.classList.toggle("is-open") ?? false;
    menuButton.setAttribute("aria-expanded", String(isOpen));
    menuButton.setAttribute("aria-label", isOpen ? "Close navigation" : "Open navigation");
    if (isOpen) navigation?.querySelector("a")?.focus();
  });

  navigation?.querySelectorAll("a").forEach((link) => link.addEventListener("click", () => closeMenu()));
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape") closeMenu(true);
  });

  document.addEventListener("click", (event) => {
    if (!navigation?.classList.contains("is-open")) return;
    if (navigation.contains(event.target) || menuButton?.contains(event.target)) return;
    closeMenu();
  });

  const updateHeader = () => header?.classList.toggle("is-scrolled", window.scrollY > 12);
  updateHeader();
  window.addEventListener("scroll", updateHeader, { passive: true });

  directionButtons.forEach((button) => {
    button.addEventListener("click", () => {
      const direction = button.dataset.direction;
      if (!direction || !heroVisual) return;
      heroVisual.dataset.direction = direction;
      directionButtons.forEach((item) => {
        item.setAttribute("aria-pressed", String(item === button));
      });
      if (directionCaption) {
        directionCaption.textContent = direction === "reverse"
          ? "Reverse pass: stepping the material state backward in time."
          : "Forward pass: advancing the material state in time.";
      }
    });
  });

  filterButtons.forEach((button) => {
    button.addEventListener("click", () => {
      const filter = button.dataset.filter ?? "all";
      filterButtons.forEach((item) => item.setAttribute("aria-pressed", String(item === button)));
      publications.forEach((item) => {
        const categories = (item.dataset.category ?? "").split(" ");
        item.hidden = filter !== "all" && !categories.includes(filter);
      });
    });
  });

  const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const revealItems = document.querySelectorAll(".reveal");
  if (reduceMotion || !("IntersectionObserver" in window)) {
    revealItems.forEach((item) => item.classList.add("is-visible"));
  } else {
    const revealObserver = new IntersectionObserver((entries, observer) => {
      entries.forEach((entry) => {
        if (!entry.isIntersecting) return;
        entry.target.classList.add("is-visible");
        observer.unobserve(entry.target);
      });
    }, { rootMargin: "0px 0px -8%", threshold: 0.08 });
    revealItems.forEach((item) => revealObserver.observe(item));
  }

  const sections = document.querySelectorAll("main section[id]");
  const navLinks = document.querySelectorAll("[data-navigation] a[href^='#']");
  if ("IntersectionObserver" in window && sections.length && navLinks.length) {
    const sectionObserver = new IntersectionObserver((entries) => {
      const visible = entries
        .filter((entry) => entry.isIntersecting)
        .sort((a, b) => b.intersectionRatio - a.intersectionRatio)[0];
      if (!visible) return;
      navLinks.forEach((link) => {
        link.setAttribute("aria-current", String(link.getAttribute("href") === `#${visible.target.id}`));
      });
    }, { rootMargin: "-20% 0px -65%", threshold: [0.05, 0.2, 0.5] });
    sections.forEach((section) => sectionObserver.observe(section));
  }

  if (year) year.textContent = String(new Date().getFullYear());
})();
