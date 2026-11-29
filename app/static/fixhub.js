import { signOutCustomer, tokenKey } from "./customer/session.js?v=4";

const $ = (id) => document.getElementById(id);
let token = sessionStorage.getItem(tokenKey);
let view = 0;

function notice(message, kind = "danger") {
  $("notice").className = `alert alert-${kind}`;
  $("notice").textContent = message;
  $("notice").hidden = !message;
}

function signOut(reopen = false) {
  token = null;
  view += 1;
  signOutCustomer(reopen ? "/customer?login=1" : "/customer");
}

async function api(path, data) {
  const requestToken = token;
  const response = await fetch(`/api${path}`, {
    method: data === undefined ? "GET" : "POST",
    headers: {
      ...(requestToken ? { Authorization: `Bearer ${requestToken}` } : {}),
      ...(data === undefined ? {} : { "Content-Type": "application/json" }),
    },
    body: data === undefined ? undefined : JSON.stringify(data),
  });
  if (response.status === 401 && requestToken && token === requestToken) signOut(true);
  if (!response.ok) {
    const payload = await response.json().catch(() => ({}));
    if (response.status === 401) throw new Error("Check your username and password.");
    if (Array.isArray(payload.detail)) {
      const first = payload.detail[0];
      const field = first?.loc?.at(-1)?.replaceAll("_", " ");
      throw new Error(field && first.msg ? `${field}: ${first.msg}` : "Check the information you entered.");
    }
    throw new Error(typeof payload.detail === "string" ? payload.detail : "Request failed. Try again.");
  }
  return response.json();
}

function text(tag, value, className) {
  const element = document.createElement(tag);
  element.textContent = value;
  if (className) element.className = className;
  return element;
}

async function loadBookings(pending = api("/bookings/my")) {
  const currentView = view;
  $("refresh").disabled = true;
  $("booking-list-loading").hidden = false;
  $("booking-list").hidden = true;
  $("booking-list").setAttribute("aria-busy", "true");
  try {
    const bookings = await pending;
    if (view !== currentView) return;
    const date = new Intl.DateTimeFormat("en-MY", { dateStyle: "medium", timeZone: "UTC" });
    $("booking-list").replaceChildren(...bookings.map((booking) => {
      const item = document.createElement("article");
      item.className = "booking-item";
      const heading = document.createElement("div");
      heading.className = "booking-item-heading";
      heading.append(
        text("h3", `${booking.car_brand} ${booking.car_model} · ${booking.plate_number}`),
        text("span", booking.booking_status, `status-label status-${booking.booking_status}`),
      );
      item.append(
        heading,
        text("p", `${date.format(new Date(booking.appointment_date))} at ${booking.appointment_time.slice(0, 5)} MYT`, "booking-time"),
        text("p", booking.problem_description),
      );
      if (booking.admin_note) item.append(text("p", `Workshop note: ${booking.admin_note}`, "workshop-note"));
      return item;
    }));
    if (!bookings.length) $("booking-list").append(text("p", "No bookings yet. Submit a request to get started.", "empty"));
  } catch (error) {
    if (view === currentView) $("booking-list").replaceChildren(text("p", `${error.message} Use Refresh to retry.`, "empty"));
  } finally {
    $("booking-list-loading").hidden = true;
    $("booking-list").hidden = false;
    $("booking-list").setAttribute("aria-busy", "false");
    $("refresh").disabled = false;
  }
}

async function openWorkspace() {
  const bookings = api("/bookings/my");
  bookings.catch(() => {});
  const user = await api("/auth/me");
  if (user.role !== "customer") {
    signOut(true);
    return;
  }
  view += 1;
  $("customer-controls").hidden = false;
  $("booking-loading").remove();
  $("booking-workspace").hidden = false;
  await loadBookings(bookings);
}

const modelsByBrand = new Map([
  ["Proton", ["Saga", "Persona", "Iriz", "S70", "X50", "X70", "X90"]],
  ["Perodua", ["Axia", "Bezza", "Myvi", "Ativa", "Alza", "Aruz"]],
  ["Toyota", ["Vios", "Yaris", "Corolla", "Corolla Cross", "Camry", "Hilux"]],
  ["Honda", ["City", "City Hatchback", "Civic", "HR-V", "CR-V", "WR-V"]],
  ["Nissan", ["Almera", "Serena", "X-Trail", "Navara"]],
  ["Mazda", ["Mazda2", "Mazda3", "CX-3", "CX-5", "CX-30"]],
  ["Mitsubishi", ["Xpander", "Triton", "Outlander"]],
]);
const brandInput = $("booking-form").elements.namedItem("car_brand");
const modelInput = $("booking-form").elements.namedItem("car_model");
const brandPicker = $("car-brands");
const modelPicker = $("car-models");
brandPicker.append(...Array.from(modelsByBrand.keys(), (brand) => new Option(brand)));

function updateModelPicker() {
  const brand = Array.from(modelsByBrand.keys()).find(
    (name) => name.toLowerCase() === brandInput.value.trim().toLowerCase(),
  );
  const models = modelsByBrand.get(brand) ?? [];
  brandPicker.value = brand ?? "";
  modelPicker.disabled = models.length === 0;
  const prompt = models.length ? "Choose a model" : brandInput.value.trim() ? "No suggested models" : "Choose a brand first";
  modelPicker.replaceChildren(new Option(prompt, ""), ...models.map((model) => new Option(model)));
  if (models.includes(modelInput.value)) modelPicker.value = modelInput.value;
}

brandInput.addEventListener("input", updateModelPicker);
brandPicker.addEventListener("change", () => {
  if (brandPicker.value) brandInput.value = brandPicker.value;
  updateModelPicker();
});
modelInput.addEventListener("input", () => { modelPicker.selectedIndex = 0; });
modelPicker.addEventListener("change", () => {
  if (modelPicker.value) modelInput.value = modelPicker.value;
});

$("sign-out").addEventListener("click", () => signOut());
$("refresh").addEventListener("click", () => loadBookings());
$("booking-form").elements.namedItem("plate_number").addEventListener("input", ({ currentTarget: input }) => {
  const normalized = input.value.replace(/\s/g, "").toUpperCase();
  if (input.value === normalized) return;
  const cursor = input.value.slice(0, input.selectionStart).replace(/\s/g, "").toUpperCase().length;
  input.value = normalized;
  input.setSelectionRange(cursor, cursor);
});
$("booking-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  const button = form.querySelector("button");
  const currentView = view;
  button.disabled = true;
  notice("");
  try {
    await api("/bookings", Object.fromEntries(new FormData(form)));
    if (view !== currentView) return;
    form.reset();
    updateModelPicker();
    notice("Booking request sent. The workshop will review it.", "success");
    await loadBookings();
  } catch (error) {
    if (view === currentView) notice(error.message);
  } finally {
    button.disabled = false;
  }
});
if (token) openWorkspace().catch(() => signOut(true));
else signOut(true);
