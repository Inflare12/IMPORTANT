const cards = [...document.querySelectorAll(".loop-card")];
let index = 0;

if (cards.length) {
  setInterval(() => {
    cards.forEach((card) => card.classList.remove("active"));
    if (cards[index]) cards[index].classList.add("active");
    index = (index + 1) % cards.length;
  }, 2400);
}

document.querySelectorAll('a[href^="#"]').forEach((anchor) => {
  anchor.addEventListener("click", (event) => {
    const target = anchor.getAttribute("href");
    const element = target ? document.querySelector(target) : null;
    if (element) {
      event.preventDefault();
      element.scrollIntoView({ behavior: "smooth", block: "start" });
    }
  });
});

const THEME_KEY = "rox-theme";
const themeMedia = window.matchMedia("(prefers-color-scheme: dark)");

function getThemePreference() {
  try {
    return localStorage.getItem(THEME_KEY) || "system";
  } catch {
    return "system";
  }
}

function applyTheme(preference = getThemePreference()) {
  const resolved = preference === "system"
    ? (themeMedia.matches ? "dark" : "light")
    : preference;

  document.documentElement.dataset.theme = resolved;
  document.documentElement.dataset.themePreference = preference;

  const meta = document.querySelector("#theme-color");
  if (meta) meta.content = resolved === "dark" ? "#080a0f" : "#f3f1eb";

  const status = document.querySelector("#theme-status");
  if (status) status.textContent = preference === "system"
    ? "SYSTEM"
    : preference.toUpperCase();
}

function setThemePreference(preference) {
  const value = ["system", "light", "dark"].includes(preference) ? preference : "system";
  try {
    if (value === "system") localStorage.removeItem(THEME_KEY);
    else localStorage.setItem(THEME_KEY, value);
  } catch {
    // Theme still works for the current page if storage is unavailable.
  }
  applyTheme(value);
}

function addThemeControl() {
  if (document.querySelector(".theme-control")) return;

  const wrapper = document.createElement("label");
  wrapper.className = "theme-control";
  wrapper.setAttribute("aria-label", "Website theme");

  const select = document.createElement("select");
  select.id = "theme-select";
  select.setAttribute("aria-label", "Theme");
  for (const value of ["system", "light", "dark"]) {
    const option = document.createElement("option");
    option.value = value;
    option.textContent = value === "system" ? "System" : value[0].toUpperCase() + value.slice(1);
    select.appendChild(option);
  }
  select.value = getThemePreference();
  select.addEventListener("change", () => setThemePreference(select.value));

  wrapper.appendChild(select);

  const nav = document.querySelector(".nav");
  const navCta = document.querySelector(".nav-cta");
  if (nav && navCta) nav.insertBefore(wrapper, navCta);
  else document.body.appendChild(wrapper);
}

applyTheme();
addThemeControl();

const onSystemThemeChange = () => {
  if (getThemePreference() === "system") applyTheme("system");
};

if (themeMedia.addEventListener) themeMedia.addEventListener("change", onSystemThemeChange);
else if (themeMedia.addListener) themeMedia.addListener(onSystemThemeChange);
