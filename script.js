const menuButton = document.querySelector("[data-menu-toggle]");
const siteNavigation = document.querySelector("#site-navigation");

if (menuButton && siteNavigation) {
  const closeMenu = () => {
    siteNavigation.classList.remove("is-open");
    menuButton.setAttribute("aria-expanded", "false");
    menuButton.setAttribute("aria-label", "Open navigation menu");
  };

  menuButton.addEventListener("click", () => {
    const isOpen = menuButton.getAttribute("aria-expanded") === "true";
    siteNavigation.classList.toggle("is-open", !isOpen);
    menuButton.setAttribute("aria-expanded", String(!isOpen));
    menuButton.setAttribute("aria-label", isOpen ? "Open navigation menu" : "Close navigation menu");
  });

  siteNavigation.addEventListener("click", (event) => {
    if (event.target.closest("a")) {
      closeMenu();
    }
  });

  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && menuButton.getAttribute("aria-expanded") === "true") {
      closeMenu();
      menuButton.focus();
    }
  });
}

const themeToggle = document.querySelector("[data-theme-toggle]");

if (themeToggle) {
  themeToggle.addEventListener("click", () => {
    const isDark = document.documentElement.dataset.theme !== "dark";
    document.documentElement.dataset.theme = isDark ? "dark" : "light";
    themeToggle.setAttribute("aria-pressed", String(isDark));
    themeToggle.querySelector("[data-theme-label]").textContent = isDark ? "Light mode" : "Dark mode";
  });
}

document.querySelectorAll("[data-current-year]").forEach((element) => {
  element.textContent = new Date().getFullYear();
});

const contactForm = document.querySelector("[data-contact-form]");

if (contactForm) {
  const status = contactForm.querySelector("[data-form-status]");
  const submitButton = contactForm.querySelector('button[type="submit"]');

  contactForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    status.textContent = "Sending...";
    submitButton.disabled = true;

    try {
      const response = await fetch("/api/contact", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(Object.fromEntries(new FormData(contactForm))),
      });
      const responseBody = await response.text();
      let result;

      try {
        result = JSON.parse(responseBody);
      } catch {
        if (!response.ok) {
          throw new Error(
            `The contact server returned HTTP ${response.status}. Open this page at http://127.0.0.1:8000/contact.html and make sure the backend is running.`,
          );
        }
        throw new Error("The contact server returned an invalid response. Please try again.");
      }

      if (!response.ok) {
        throw new Error(result.error || "Unable to send your message.");
      }

      contactForm.reset();
      status.textContent = result.message;
    } catch (error) {
      status.textContent = error.message || "Unable to send your message. Please try again.";
    } finally {
      submitButton.disabled = false;
    }
  });
}
