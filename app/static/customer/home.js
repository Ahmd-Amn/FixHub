import { addMobileNavigation } from "../navigation.js?v=1";
import { signOutCustomer, tokenKey } from "./session.js?v=4";

const token = sessionStorage.getItem(tokenKey);
const signOutButton = document.getElementById("sign-out");
signOutButton.onclick = () => signOutCustomer();
let customer = false;
const cartLink = document.querySelector(".customer-cart-link");
const loginRequest = new URLSearchParams(location.search).get("login");
let destination = loginRequest === "cart" ? cartLink.getAttribute("href") : "/customer/dashboard";
if (token) {
  const nav = document.querySelector(".home-nav");
  const navLoading = document.getElementById("home-nav-loading");
  const controls = document.getElementById("customer-controls");
  controls.hidden = true;
  navLoading.hidden = false;
  fetch("/api/auth/me", { headers: { Authorization: `Bearer ${token}` } })
    .then(async (response) => {
      if (response.status === 401) {
        signOutCustomer(loginRequest === "cart" ? "/customer?login=cart" : "/customer?login=1");
        return;
      }
      if (response.ok && (await response.json()).role === "customer") {
        customer = true;
        const brand = document.querySelector(".home-header .brand");
        brand.href = "/customer/dashboard";
        brand.setAttribute("aria-label", "FixHub dashboard");
        signOutButton.hidden = false;
        const groups = [
          ["Workshop", [["Dashboard", "dashboard"], ["Bookings", "bookings"], ["Repairs", "repairs"]]],
          ["Shopping", [["Shop", "spare-parts"], ["Orders", "orders"], ["Payments", "payments"]]],
          ["Account", [["Profile", "profile"]]],
        ];
        nav.replaceChildren(...groups.map(([name, links]) => {
          const group = document.createElement("div");
          group.className = "nav-group";
          group.setAttribute("role", "group");
          group.setAttribute("aria-label", name);
          for (const [label, page] of links) {
            const link = document.createElement("a");
            link.href = `/customer/${page}`;
            link.textContent = label;
            group.append(link);
            if (page === "spare-parts") {
              const shop = document.createElement("div");
              shop.className = "customer-shop-nav";
              link.before(shop);
              shop.append(link, cartLink);
            }
          }
          return group;
        }));
        const actions = document.createElement("div");
        actions.className = "customer-menu-actions";
        actions.append(controls.querySelector(".theme-toggle"), signOutButton);
        nav.lastElementChild.append(actions);
        const portalNav = document.createElement("div");
        portalNav.className = "home-portal-nav";
        const mobileCart = cartLink.cloneNode(true);
        mobileCart.classList.add("home-mobile-cart");
        mobileCart.removeAttribute("data-customer-entry");
        nav.before(portalNav);
        portalNav.append(nav, mobileCart);
        addMobileNavigation(nav);
      }
    })
    .catch(() => {})
    .finally(() => {
      navLoading.hidden = true;
      controls.hidden = false;
    });
}

const checkout = new URLSearchParams(location.search).get("checkout");
if (token && ["returned", "cancelled"].includes(checkout)) {
  const order = sessionStorage.getItem("fixhub.checkout-order");
  if (order && /^\d+$/.test(order)) location.replace(`/customer/payments?order=${order}&checkout=${checkout}`);
  else location.replace("/customer/payments");
}

const dialog = document.getElementById("account-dialog");
const form = document.getElementById("account-form");
const registration = document.getElementById("account-registration");
const errorMessage = document.getElementById("account-error");
const loading = document.getElementById("account-loading");
const success = document.getElementById("account-success");
const close = document.getElementById("account-close");
const password = form.elements.password;
const eye = document.getElementById("password-toggle");
let registering = false;
let busy = false;

function setPasswordVisibility(visible) {
  password.type = visible ? "text" : "password";
  eye.setAttribute("aria-pressed", String(visible));
  eye.setAttribute("aria-label", visible ? "Hide password" : "Show password");
}

function setMode(create) {
  registering = create;
  dialog.querySelector("h2").textContent = create ? "Create a customer account" : "Sign in to FixHub";
  document.getElementById("account-identifier").textContent = create ? "Username" : "Username or email";
  document.getElementById("account-submit").textContent = create ? "Register" : "Log in";
  document.getElementById("account-mode").textContent = create ? "Back to login" : "Create an account";
  registration.hidden = !create;
  document.getElementById("account-register-hint").hidden = create;
  for (const field of [form.elements.name, form.elements.email, form.elements.phone_number]) {
    field.disabled = !create;
    field.required = create;
  }
  form.elements.username.maxLength = create ? 80 : 255;
  form.elements.username.placeholder = create ? "e.g. aisyah" : "e.g. aisyah or aisyah@example.com";
  if (create) form.elements.username.pattern = "[A-Za-z0-9_.\\-]+";
  else form.elements.username.removeAttribute("pattern");
  password.minLength = create ? 12 : 1;
  password.placeholder = create ? "At least 12 characters" : "Enter your password";
  password.autocomplete = create ? "new-password" : "current-password";
  setPasswordVisibility(false);
  errorMessage.hidden = true;
  success.hidden = true;
  loading.hidden = true;
  form.hidden = false;
}

function openLogin() {
  form.reset();
  setMode(false);
  if (!dialog.open) {
    dialog.append(document.querySelector(".floating-call"));
    dialog.showModal();
  }
  form.elements.username.focus();
}

for (const link of document.querySelectorAll("[data-customer-entry]")) {
  link.addEventListener("click", (event) => {
    if (customer || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    destination = link.getAttribute("href");
    openLogin();
  });
}
close.onclick = () => dialog.close();
dialog.addEventListener("cancel", (event) => { if (busy) event.preventDefault(); });
dialog.addEventListener("close", () => {
  const contact = dialog.querySelector(".floating-call");
  contact.open = false;
  document.body.append(contact);
  form.reset();
  setPasswordVisibility(false);
});
eye.onclick = () => setPasswordVisibility(password.type === "password");
document.getElementById("account-mode").onclick = () => {
  setMode(!registering);
  password.value = "";
  (registering ? form.elements.name : form.elements.username).focus();
};
document.getElementById("account-continue").onclick = openLogin;

form.onsubmit = async (event) => {
  event.preventDefault();
  if (busy) return;
  const data = Object.fromEntries(new FormData(form));
  data.username = data.username.trim();
  busy = close.disabled = true;
  form.hidden = errorMessage.hidden = true;
  loading.hidden = false;
  document.getElementById("account-loading-text").textContent = registering ? "Registering..." : "Logging in...";
  loading.focus();
  try {
    const response = await fetch(`/api/auth/${registering ? "register" : "login"}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(data),
    });
    const result = await response.json();
    if (!response.ok) {
      if (!registering && [401, 422].includes(response.status)) {
        throw new Error("Username or password incorrect. Try again with correct one.");
      }
      const detail = result.detail;
      if (Array.isArray(detail) && detail.length) {
        throw new Error(`${detail[0].loc.at(-1)}: ${detail[0].msg}`);
      }
      throw new Error(typeof detail === "string" ? detail : "Could not complete the request. Try again.");
    }
    form.reset();
    if (registering) {
      dialog.querySelector("h2").textContent = "Registration complete";
      success.hidden = false;
      document.getElementById("account-continue").focus();
      return;
    }
    let role = result.role;
    if (!role) {
      const profile = await fetch("/api/auth/me", { headers: { Authorization: `Bearer ${result.access_token}` } });
      if (profile.ok) role = (await profile.json()).role;
    }
    if (role !== "customer") {
      throw new Error("Sign in with a customer account to open this dashboard.");
    }
    sessionStorage.setItem(tokenKey, result.access_token);
    location.assign(destination);
    return;
  } catch (error) {
    errorMessage.textContent = error.message;
    errorMessage.hidden = false;
    form.hidden = false;
    (registering ? form.elements.username : password).focus();
  } finally {
    busy = close.disabled = false;
    loading.hidden = true;
  }
};

if (loginRequest !== null) {
  history.replaceState(null, "", "/customer");
  openLogin();
}
