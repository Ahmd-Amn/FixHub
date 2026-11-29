import { floatingFilter } from "../filter.js";

const $ = (id) => document.getElementById(id);
const tokenKey = "fixhub.admin-token";
let token = sessionStorage.getItem(tokenKey);
const page = location.pathname.split("/").at(-1);
const pageName = page === "admin" || !page ? "overview" : page;
const content = $("admin-content");
const money = new Intl.NumberFormat("en-MY", { style: "currency", currency: "MYR" });
const pages = {
  overview: ["Overview", "See which vehicles, orders, and workshop tasks need attention.", overview],
  "workshop-contact": ["Workshop contact", "Choose how customers can contact your workshop.", workshopContact],
  bookings: ["Bookings", "Review customer requests and confirm appointments.", bookings],
  repairs: ["Repairs", "Track workshop work and keep customers informed.", repairs],
  inventory: ["Inventory", "Manage spare part listings and available stock.", inventory],
  "stock-history": ["Stock history", "Review changes to spare part stock.", stockHistory],
  orders: ["Orders", "Prepare and complete orders once payment is confirmed.", orders],
  payments: ["Payments", "Review Billplz sandbox payments and their confirmation status.", payments],
  notifications: ["Notifications", "Choose when the workshop receives Telegram repair reminders.", notificationSettings],
};
let loadVersion = 0;
let initialOverview = null;
const repairFilters = { vehicle: "", date: "" };
let inventorySearch = "";
const stockStatuses = [["out_of_stock", "Out of stock"], ["low_stock", "Low stock"]];
let inventoryStock = new URLSearchParams(location.search).get("stock") ?? "";

function el(tag, text = "", className = "") {
  const node = document.createElement(tag);
  node.textContent = text;
  node.className = className;
  return node;
}

function card(title, state) {
  const section = el("section", "", "panel");
  const heading = el("h2", title);
  if (state) {
    const header = el("div", "", "admin-card-heading");
    header.append(heading, labelStatus(state));
    section.append(header);
  } else {
    section.append(heading);
  }
  return section;
}

function labelStatus(value) {
  return el("span", value.replaceAll("_", " "), `status-label status-${value}`);
}

function confirmAction(title, copy) {
  const dialog = $("admin-confirmation");
  if (dialog.open) return false;
  $("admin-confirmation-title").textContent = title;
  $("admin-confirmation-copy").textContent = copy;
  dialog.returnValue = "";
  return new Promise((resolve) => {
    dialog.addEventListener("close", () => resolve(dialog.returnValue === "confirm"), { once: true });
    dialog.showModal();
  });
}

function notice(text, kind = "danger") {
  const box = $("admin-notice");
  box.className = `alert alert-${kind}`;
  box.textContent = text;
  box.hidden = !text;
}

function signOut(text = "") {
  loadVersion += 1;
  token = null;
  repairFilters.vehicle = repairFilters.date = "";
  inventorySearch = "";
  sessionStorage.removeItem(tokenKey);
  for (const id of ["admin-menu", "inventory-nav", "admin-export", "admin-logout", "admin-work"]) $(id).hidden = true;
  $("add-part-dialog").close();
  $("admin-login").hidden = false;
  $("admin-startup").replaceChildren();
  content.replaceChildren();
  content.removeAttribute("aria-busy");
  notice(text);
}

async function api(path, method = "GET", data, credential = token) {
  const upload = data instanceof File;
  let response;
  try {
    response = await fetch(`/api${path}`, {
      method,
      headers: {
        ...(credential ? { Authorization: `Bearer ${credential}` } : {}),
        ...(data ? { "Content-Type": upload ? data.type : "application/json" } : {}),
      },
      body: upload ? data : data ? JSON.stringify(data) : undefined,
    });
  } catch {
    throw new Error("Could not reach FixHub. Check your connection and try again.");
  }
  if (response.status === 401 && credential && credential === token) signOut("Your session ended. Sign in again.");
  if (response.status === 204) return;
  if (response.ok && path === "/admin/report.xlsx") return response.blob();
  const result = await response.json().catch(() => null);
  if (!response.ok) {
    if (path === "/auth/login" && [401, 422].includes(response.status)) {
      throw new Error("Username or password incorrect. Try again with correct one.");
    }
    if (response.status >= 500) {
      throw new Error("FixHub is temporarily unavailable. Try again in a moment.");
    }
    const detail = result?.detail;
    if (Array.isArray(detail) && detail.length) {
      const location = detail[0].loc;
      const field = String(location.at(-1)).replaceAll("_", " ");
      const item = path === "/admin/spare-parts/bulk" && Number.isInteger(location[1]) ? `Item ${location[1] + 1}, ` : "";
      throw new Error(`${item}${field}: ${detail[0].msg}`);
    }
    throw new Error(typeof detail === "string" ? detail : "The request could not be completed. Try again.");
  }
  if (result === null) throw new Error("FixHub returned an unexpected response. Try again.");
  return result;
}

function field(title, name, value = "", attributes = {}) {
  const label = el("label", title);
  const control = el("input", "", "form-control");
  Object.assign(control, { name, value: value ?? "", ...attributes });
  label.append(control);
  return label;
}

function action(text, run, style = "btn-primary") {
  const button = el("button", text, `btn ${style}`);
  button.type = "button";
  button.onclick = () => runAction(button, run);
  return button;
}

async function runAction(button, run) {
  if (button.disabled) return;
  const errorBox = button.parentElement.querySelector(":scope > .admin-action-error");
  errorBox?.remove();
  const spinner = el("span", "", "spinner-border spinner-border-sm me-2");
  spinner.setAttribute("aria-hidden", "true");
  const label = button.textContent;
  const loadingLabel = button.dataset.loadingLabel;
  const waiting = el("span", loadingLabel || "Working…", "visually-hidden");
  waiting.setAttribute("role", "status");
  button.disabled = true;
  if (loadingLabel) button.textContent = loadingLabel;
  button.prepend(spinner);
  button.after(waiting);
  notice("");
  try { await run(); }
  catch (error) {
    if (token && button.isConnected) {
      const feedback = el("p", error.message, "admin-action-error alert alert-danger");
      feedback.setAttribute("role", "alert");
      button.parentElement.append(feedback);
    }
  } finally {
    spinner.remove();
    waiting.remove();
    if (loadingLabel) button.textContent = label;
    button.disabled = false;
  }
}

function editForm(fields, submitLabel, save) {
  const form = el("form", "", "admin-fields");
  const submit = el("button", submitLabel, "btn btn-primary");
  submit.type = "submit";
  form.append(...fields, submit);
  form.onsubmit = (event) => {
    event.preventDefault();
    runAction(submit, () => save(Object.fromEntries(new FormData(form))));
  };
  return form;
}

function details(title, load) {
  const area = el("details", "", "admin-details");
  const summary = el("summary", title);
  const items = el("div");
  area.append(summary, items);
  async function loadDetails() {
    items.replaceChildren($("admin-loading").content.cloneNode(true));
    try {
      const entries = await load();
      const list = el("ul", "", "admin-history");
      for (const entry of entries) list.append(el("li", entry));
      items.replaceChildren(entries.length ? list : el("p", "No changes recorded.", "secondary"));
    } catch (error) {
      const feedback = el("p", error.message, "secondary");
      feedback.setAttribute("role", "alert");
      items.replaceChildren(feedback, action("Retry", loadDetails, "btn-outline-secondary"));
    }
  }
  area.ontoggle = () => { if (area.open) loadDetails(); };
  return area;
}

async function bookings(target) {
  const rows = await api("/admin/bookings");
  if (!rows.length) target.append(card("No booking requests"));
  for (const row of rows) {
    const section = card(`${row.car_brand} ${row.car_model} · ${row.plate_number}`, row.booking_status);
    const appointment = el("p", "", "admin-key-details");
    appointment.append(el("strong", row.customer_name));
    const phone = row.customer_phone_number?.replace(/[\s().-]/g, "");
    if (phone && /^\+?[0-9]{7,15}$/.test(phone)) {
      const call = el("a", row.customer_phone_number, "admin-key-number");
      call.href = `tel:${phone}`;
      call.setAttribute("aria-label", `Call ${row.customer_name} at ${row.customer_phone_number}`);
      appointment.append(call);
    }
    appointment.append(el("span", `${row.appointment_date} at ${row.appointment_time.slice(0, 5)} MYT`, "admin-key-number"));
    section.append(appointment, el("p", row.problem_description));
    if (row.admin_note) section.append(el("p", `Workshop note: ${row.admin_note}`));
    if (row.booking_status === "pending") {
      const note = field("Workshop note (optional)", "note", "", { maxLength: 4000 });
      const actions = el("div", "", "actions");
      for (const [text, value] of [["Approve", "approved"], ["Reject", "rejected"]]) {
        actions.append(action(text, async () => {
          for (const control of actions.children) control.disabled = true;
          try {
            await api(`/admin/bookings/${row.id}/status`, "PATCH", {
              booking_status: value, admin_note: note.querySelector("input").value.trim() || null,
            });
            await refresh(`Booking ${value}.`);
          } finally {
            for (const control of actions.children) control.disabled = false;
          }
        }, value === "rejected" ? "btn-outline-danger" : "btn-primary"));
      }
      const controls = el("div", "", "admin-fields");
      controls.append(note, actions);
      section.append(controls);
    }
    target.append(section);
  }
}

const repairTransitions = {
  not_started: ["in_progress"],
  in_progress: ["waiting_for_parts", "completed"],
  waiting_for_parts: ["in_progress"],
  completed: ["collected"],
  collected: [],
};

async function repairs(target) {
  const [rows, requests] = await Promise.all([api("/admin/repairs"), api("/admin/bookings")]);
  const bookingsById = new Map(requests.map((booking) => [booking.id, booking]));
  const linked = new Set(rows.map((row) => row.booking_id));
  const approved = requests.filter((row) => row.booking_status === "approved" && !linked.has(row.id));
  const start = card("Create a repair");
  if (approved.length) {
    const booking = el("label", "Approved booking");
    const select = el("select", "", "form-select");
    select.name = "booking_id";
    select.setAttribute("aria-label", "Approved booking");
    for (const row of approved) select.add(new Option(`#${row.id} · ${row.car_brand} ${row.car_model} · ${row.plate_number}`, row.id));
    booking.append(select);
    start.append(editForm([booking], "Create repair", async (data) => {
      await api("/admin/repairs", "POST", { booking_id: Number(data.booking_id) });
      await refresh("Repair created.");
    }));
  } else start.append(el("p", "No approved bookings are waiting for a repair.", "secondary"));
  target.append(start);

  const cards = [];
  for (const row of rows) {
    const booking = bookingsById.get(row.booking_id);
    const section = card(booking ? `${booking.car_brand} ${booking.car_model} · ${booking.plate_number}` : "Vehicle unavailable", row.repair_status);
    section.id = `repair-${row.id}`;
    section.tabIndex = -1;
    if (booking) section.append(el("p", `Appointment date: ${booking.appointment_date}`, "secondary"));
    const label = el("label", "Status");
    const select = el("select", "", "form-select");
    select.name = "repair_status";
    select.setAttribute("aria-label", "Status");
    for (const value of [row.repair_status, ...(repairTransitions[row.repair_status] || [])]) {
      select.add(new Option(value.replaceAll("_", " "), value));
    }
    label.append(select);
    section.append(editForm([label, field("Workshop note", "repair_notes", row.repair_notes, { maxLength: 4000 })],
      "Save repair", async (data) => {
        await api(`/admin/repairs/${row.id}`, "PATCH", {
          ...data,
          progress_percentage: ["completed", "collected"].includes(data.repair_status) ? 100 : row.progress_percentage,
          repair_notes: data.repair_notes.trim() || null,
        });
        await refresh("Repair updated.");
      }));
    section.append(details("Update history", async () => (await api(`/admin/repairs/${row.id}/history`))
      .map((entry) => `${entry.new_status.replaceAll("_", " ")}${entry.note ? ` · ${entry.note}` : ""}`)));
    cards.push({ section, booking });
  }
  const search = card("Search repairs");
  const filters = el("form", "", "field-pair");
  filters.setAttribute("aria-label", "Search repairs");
  const vehicleField = field("Car brand, model, or plate", "vehicle", repairFilters.vehicle,
    { type: "search", placeholder: "e.g. Proton Saga or ABC1234" });
  const dateField = field("Appointment date", "appointment_date", repairFilters.date, { type: "date" });
  filters.append(vehicleField, dateField);
  const status = el("p", "", "secondary tw:mt-3");
  status.setAttribute("role", "status");
  const suggestions = el("ul", "", "list-group repair-suggestions");
  suggestions.setAttribute("aria-label", "Matching repairs");
  const results = el("div", "", "tw:grid tw:gap-4");
  search.append(filters, status, suggestions);
  target.append(search, results);

  const vehicle = vehicleField.querySelector("input");
  const date = dateField.querySelector("input");
  const searchText = (value) => value.toLowerCase().replace(/\s/g, "");
  function filterRepairs() {
    repairFilters.vehicle = vehicle.value;
    repairFilters.date = date.value;
    const query = searchText(vehicle.value);
    const matches = query || date.value ? cards.filter(({ booking }) => {
      if (!booking || (date.value && booking.appointment_date !== date.value)) return false;
      return searchText(`${booking.car_brand} ${booking.car_model} ${booking.plate_number}`).includes(query);
    }) : cards;
    results.replaceChildren(...matches.map(({ section }) => section));
    status.hidden = !query && !date.value;
    const count = matches.length;
    status.textContent = count ? `${count} ${count === 1 ? "repair" : "repairs"} found.`
      : "No repairs match your search.";
    suggestions.hidden = status.hidden || count === 0;
    suggestions.replaceChildren(...(suggestions.hidden ? [] : matches.map(({ section, booking }) => {
      const item = el("li", "", "list-group-item p-0");
      const label = `${section.firstElementChild.textContent} · ${booking.appointment_date}`;
      const link = el("a", label, "list-group-item-action d-block p-3 text-decoration-none");
      link.href = `#${section.id}`;
      link.onclick = (event) => {
        event.preventDefault();
        section.focus();
        suggestions.hidden = true;
      };
      item.append(link);
      return item;
    })));
  }
  filters.addEventListener("input", filterRepairs);
  vehicle.addEventListener("keydown", (event) => {
    const first = suggestions.querySelector("a");
    if (event.key !== "ArrowDown" || !first) return;
    event.preventDefault();
    suggestions.hidden = false;
    first.focus();
  });
  filters.addEventListener("submit", (event) => {
    event.preventDefault();
    if (!suggestions.hidden) suggestions.querySelector("a")?.click();
  });
  filterRepairs();
}

function partFields(part = {}) {
  return [
    field("Name", "name", part.name, { required: true, maxLength: 150 }),
    field("Category", "category", part.category, { required: true, maxLength: 100 }),
    field("Description", "description", part.description, { maxLength: 4000 }),
    field("Price (MYR)", "price", part.price, { type: "number", min: 0, step: "0.01", required: true }),
    field("Available units", "stock_quantity", part.stock_quantity, { type: "number", min: 0, step: 1, required: true }),
    field("Image URL", "image_url", part.image_url, { maxLength: 2048 }),
    field("Upload image (JPEG, PNG, or WebP, up to 5 MB)", "image", "",
      { type: "file", accept: "image/jpeg,image/png,image/webp" }),
  ];
}

async function preparePart({ image, ...data }) {
  let imageUrl = data.image_url.trim() || null;
  if (image?.name) {
    if (image.size > 5 * 1024 * 1024) throw new Error("Image must be 5 MB or smaller.");
    ({ image_url: imageUrl } = await api("/admin/spare-part-images", "POST", image));
  }
  return {
    ...data, stock_quantity: Number(data.stock_quantity),
    description: data.description.trim() || null, image_url: imageUrl,
  };
}

function partForm(part, submitLabel, save) {
  return editForm(partFields(part), submitLabel, async (data) => save(await preparePart(data)));
}

async function inventory(target) {
  const rows = await api("/admin/spare-parts");
  const search = el("form", "", "panel filter-form");
  const searchField = field("Item name or category", "inventory_search", inventorySearch, {
    type: "search", placeholder: "e.g. Brake pad",
  });
  const result = el("p", "", "secondary");
  result.setAttribute("role", "status");
  const stockField = el("label", "Stock status");
  const stock = el("select", "", "form-select");
  stock.name = "stock";
  stock.append(new Option("All stock statuses", ""));
  for (const [value, title] of stockStatuses) stock.append(new Option(title, value));
  stock.value = stockStatuses.some(([value]) => value === inventoryStock) ? inventoryStock : "";
  stockField.append(stock);
  search.append(el("h2", "Filter inventory"), searchField, stockField);
  search.addEventListener("submit", (event) => event.preventDefault());
  target.append(search, floatingFilter("Filter inventory", search), result);
  const listings = [];
  for (const part of rows) {
    const section = card(part.name, part.active ? part.availability_status : "inactive");
    const details = el("p", "", "admin-key-details");
    details.append(el("span", part.category, "secondary"), el("strong", money.format(part.price), "order-price"),
      el("strong", `${part.stock_quantity} available`, "admin-key-number"));
    section.append(details);
    if (part.active) {
      const edit = el("details", "", "admin-details");
      edit.append(el("summary", "Edit listing", "btn btn-outline-primary"), partForm(part, "Save part", async (data) => {
        await api(`/admin/spare-parts/${part.id}`, "PATCH", data);
        await refresh("Part updated.");
      }), action("Deactivate listing", async () => {
        if (!(await confirmAction("Deactivate this listing?", "The listing will be hidden from the customer catalog. Its history will be kept."))) return;
        await api(`/admin/spare-parts/${part.id}`, "DELETE");
        await refresh("Listing deactivated.");
      }, "btn-outline-danger mt-3"));
      section.append(edit);
    }
    listings.push({ section, status: part.active ? part.availability_status : "inactive", text: `${part.name} ${part.category}`.toLowerCase() });
    target.append(section);
  }
  const input = searchField.querySelector("input");
  function filterInventory() {
    inventorySearch = input.value;
    inventoryStock = stock.value;
    const query = inventorySearch.trim().toLowerCase();
    let count = 0;
    for (const { section, status, text } of listings) {
      section.hidden = !text.includes(query) || (inventoryStock && status !== inventoryStock);
      if (!section.hidden) count += 1;
    }
    result.hidden = !query && !inventoryStock && rows.length > 0;
    result.textContent = count ? `${count} ${count === 1 ? "item" : "items"} found.`
      : rows.length ? "No items match your search." : "No inventory items yet.";
  }
  search.addEventListener("input", filterInventory);
  filterInventory();
}

async function stockHistory(target) {
  const [parts, entries] = await Promise.all([api("/admin/spare-parts"), api("/admin/inventory-logs")]);
  const names = new Map((parts ?? []).map(({ id, name }) => [id, name]));
  const panel = el("section", "", "panel");
  const list = el("ul", "", "admin-history");
  for (const entry of entries) {
    const name = names.get(entry.spare_part_id) ?? "Unknown item";
    const unit = entry.new_quantity === 1 ? "unit" : "units";
    list.append(el("li", `${name} · ${entry.new_quantity} ${unit} available`));
  }
  panel.append(entries.length ? list : el("p", "No stock changes recorded.", "secondary"));
  target.append(panel);
}

async function orders(target) {
  const rows = await api("/admin/orders");
  if (!rows.length) target.append(card("No orders yet"));
  for (const row of rows) {
    const section = card(`Order #${row.id}`, row.order_status);
    section.id = `order-${row.id}`;
    section.tabIndex = -1;
    const summary = el("p", "", "admin-key-details");
    summary.append(el("span", `Customer #${row.customer_id}`, "secondary"),
      el("strong", money.format(row.total_price), "order-price"));
    section.append(summary);
    const list = el("ul", "", "tw:mt-3");
    for (const item of row.items) list.append(el("li", `${item.quantity} × ${item.name} · ${money.format(item.subtotal)}`));
    section.append(list);
    const next = { paid: "processing", processing: "completed" }[row.order_status];
    if (next) section.append(action(next === "processing" ? "Start processing" : "Complete order", async () => {
      await api(`/admin/orders/${row.id}/status`, "PATCH", { order_status: next });
      await refresh("Order updated.");
    }));
    target.append(section);
  }
}

async function payments(target) {
  const rows = await api("/payments/admin/list");
  if (!rows.length) target.append(card("No payment records yet"));
  for (const row of rows) {
    const section = card(`Payment for order #${row.order_id}`, row.status);
    if (row.paid_at) section.append(el("p", `Paid ${row.paid_at.replace("T", " ")} UTC`, "admin-key-number mb-0"));
    target.append(section);
  }
}

const workshopDate = new Intl.DateTimeFormat("en-CA", {
  year: "numeric", month: "2-digit", day: "2-digit", timeZone: "Asia/Kuala_Lumpur",
});
const weekday = new Intl.DateTimeFormat("en-MY", { weekday: "short", timeZone: "UTC" });

function workshopSummary(bookings, bookingsById, repairs, orders, parts) {
  const summary = el("div", "", "overview-summary");
  const volume = card("Repair volume");
  const today = new Date(`${workshopDate.format(new Date())}T00:00:00Z`);
  const counts = new Map();
  for (let offset = 6; offset >= 0; offset--) {
    const day = new Date(today.getTime());
    day.setUTCDate(day.getUTCDate() - offset);
    counts.set(day.toISOString().slice(0, 10), 0);
  }
  for (const repair of repairs ?? []) {
    const date = bookingsById.get(repair.booking_id)?.appointment_date;
    if (counts.has(date)) counts.set(date, counts.get(date) + 1);
  }
  const total = [...counts.values()].reduce((sum, count) => sum + count, 0);
  const max = Math.max(1, ...counts.values());
  const metrics = el("dl", "", "overview-metrics");
  for (const [label, value] of [["Total repairs", total], ["Daily average", (total / counts.size).toFixed(1)]]) {
    const metric = el("div");
    metric.append(el("dt", label), el("dd", value, "admin-key-number"));
    metrics.append(metric);
  }
  const columns = el("ul", "", "repair-volume-plot");
  for (const [date, count] of counts) {
    const column = el("li");
    const bar = el("div", "", "repair-volume-track");
    const fill = el("span");
    fill.style.height = `${count / max * 100}%`;
    bar.setAttribute("aria-hidden", "true");
    bar.append(fill);
    column.append(el("strong", count, "admin-key-number"), bar, el("span", weekday.format(new Date(date))));
    columns.append(column);
  }
  if (bookings && repairs) {
    volume.append(el("p", "Last 7 days by appointment date · MYT", "secondary"), metrics, columns);
  } else volume.append(el("p", "Could not load repair volume.", "secondary mb-0"));

  const bestSellers = card("Best-selling spare parts");
  const names = new Map(parts.map((part) => [part.id, part.name]));
  const sold = new Map();
  for (const order of orders ?? []) {
    if (!["paid", "processing", "completed"].includes(order.order_status)) continue;
    for (const item of order.items) {
      const part = sold.get(item.spare_part_id) ?? {
        name: names.get(item.spare_part_id) ?? item.name, quantity: 0,
      };
      part.quantity += item.quantity;
      sold.set(item.spare_part_id, part);
    }
  }
  const leaders = [...sold.values()].sort((a, b) => b.quantity - a.quantity || a.name.localeCompare(b.name)).slice(0, 5);
  if (orders) bestSellers.append(el("p", "Units sold across all paid orders", "secondary"));
  if (leaders.length) {
    const ranking = el("ol", "", "overview-chart best-seller-chart");
    for (const { name, quantity } of leaders) {
      const item = el("li", "", "overview-queue");
      const bar = el("div", "", "overview-bar");
      const fill = el("span");
      fill.style.width = `${quantity / leaders[0].quantity * 100}%`;
      bar.setAttribute("aria-hidden", "true");
      bar.append(fill);
      item.append(el("span", name), el("strong", quantity, "admin-key-number"), bar);
      ranking.append(item);
    }
    bestSellers.append(ranking);
  } else bestSellers.append(el("p", orders ? "No spare parts have been sold yet." : "Could not load best sellers.", "secondary mb-0"));
  bestSellers.append(Object.assign(el("a", "Open inventory", "overview-detail-link"), { href: "/admin/inventory" }));
  summary.append(volume, bestSellers);
  return summary;
}

function salesPlot(points) {
  const plot = el("div", "", "sales-plot");
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("viewBox", "0 0 1000 170");
  svg.setAttribute("preserveAspectRatio", "none");
  svg.setAttribute("aria-hidden", "true");
  const max = Math.max(1, ...points.map(({ amount }) => Number(amount)));
  const step = 1000 / points.length;
  const positions = points.map(({ amount }, index) => [
    (index + .5) * step, 166 - 146 * Number(amount) / max,
  ]);
  const curve = positions.map(([x, y], index) => {
    if (!index) return `M${x},${y}`;
    const [previousX, previousY] = positions[index - 1];
    const mid = (previousX + x) / 2;
    return `C${mid},${previousY} ${mid},${y} ${x},${y}`;
  }).join(" ");
  svg.innerHTML = `<defs><linearGradient id="sales-area-fill" x2="0" y2="1">
    <stop stop-color="#5fa78b" stop-opacity=".26"/>
    <stop offset="1" stop-color="#5fa78b" stop-opacity="0"/>
  </linearGradient></defs>`;
  const area = document.createElementNS(svg.namespaceURI, "path");
  area.setAttribute("d", `${curve} L${positions.at(-1)[0]},170 H${positions[0][0]} Z`);
  area.setAttribute("fill", "url(#sales-area-fill)");
  const line = document.createElementNS(svg.namespaceURI, "path");
  line.setAttribute("d", curve);
  line.setAttribute("class", "sales-trend");
  line.setAttribute("vector-effect", "non-scaling-stroke");
  svg.append(area, line);

  const graph = el("div", "", "sales-graph");
  const guide = el("div", "", "sales-guide");
  const marker = el("div", "", "sales-point");
  guide.append(marker);
  guide.hidden = true;
  guide.setAttribute("aria-hidden", "true");
  const tooltip = el("div", "", "sales-tooltip");
  const date = el("span", "", "secondary");
  const amount = el("strong");
  tooltip.append(date, amount);
  tooltip.setAttribute("role", "status");
  tooltip.hidden = true;
  const targets = el("div", "", "sales-targets");
  targets.setAttribute("role", "group");
  targets.setAttribute("aria-label", "Select a revenue point");
  const buttons = points.map((point, index) => {
    const button = el("button");
    button.type = "button";
    button.tabIndex = index === 0 ? 0 : -1;
    button.setAttribute("aria-label", `${point.label}, ${money.format(point.amount)}`);
    button.setAttribute("aria-pressed", "false");
    button.onclick = () => select(index);
    targets.append(button);
    return button;
  });
  function select(index) {
    const [x, y] = positions[index];
    const point = points[index];
    for (const [offset, button] of buttons.entries()) {
      button.tabIndex = offset === index ? 0 : -1;
      button.setAttribute("aria-pressed", String(offset === index));
    }
    guide.style.left = `${x / 10}%`;
    marker.style.top = `${y / 170 * 100}%`;
    const tooltipSide = x > 500 ? "-" : "+";
    tooltip.style.left = `clamp(70px, calc(${x / 10}% ${tooltipSide} 80px), calc(100% - 70px))`;
    date.textContent = point.label;
    amount.textContent = money.format(point.amount);
    guide.hidden = false;
    tooltip.hidden = false;
  }
  targets.addEventListener("keydown", (event) => {
    const index = buttons.indexOf(event.target);
    const offset = { ArrowLeft: -1, ArrowRight: 1 }[event.key];
    if (index < 0 || !offset) return;
    event.preventDefault();
    const next = Math.max(0, Math.min(buttons.length - 1, index + offset));
    select(next);
    buttons[next].focus();
  });
  graph.append(svg, guide, targets, tooltip);
  const axis = el("div", "", "sales-axis");
  axis.setAttribute("aria-hidden", "true");
  const ticks = [...new Set([0, Math.floor((points.length - 1) / 2), points.length - 1])];
  for (const index of ticks) {
    const label = el("span", points[index].label);
    label.style.left = `clamp(23px, ${positions[index][0] / 10}%, calc(100% - 23px))`;
    axis.append(label);
  }
  plot.append(graph, axis);
  return plot;
}

function salesCard() {
  const section = card("Paid sales revenue");
  section.classList.add("overview-sales");
  const filters = el("div", "", "sales-periods");
  filters.setAttribute("role", "group");
  filters.setAttribute("aria-label", "Sales period");
  const total = el("p", "", "sales-total");
  const totalLabel = el("p", "", "secondary sales-caption");
  const result = el("div", "", "sales-result");
  const feedback = el("p", "", "secondary mb-0");
  feedback.setAttribute("role", "status");
  const retry = el("button", "Retry", "btn btn-outline-secondary");
  retry.type = "button";
  retry.hidden = true;
  section.append(filters, total, totalLabel, feedback, retry, result);

  let period = "weekly";
  let version = 0;
  async function load() {
    const request = ++version;
    for (const button of filters.children) button.setAttribute("aria-pressed", String(button.value === period));
    total.textContent = "";
    totalLabel.textContent = "";
    feedback.textContent = "Loading sales…";
    retry.hidden = true;
    result.replaceChildren();
    try {
      const { total: amount, points } = await api(`/payments/admin/revenue?period=${period}`);
      if (request !== version) return;
      total.textContent = money.format(amount);
      totalLabel.textContent = "Confirmed order payments · Malaysian time";
      feedback.textContent = Number(amount) ? "" : "No confirmed payments in this period.";
      if (!Number(amount)) return;
      const values = el("details", "", "sales-values");
      const list = el("ul", "", "sales-value-list");
      for (const point of points) {
        const item = el("li");
        item.append(el("span", point.label), el("strong", money.format(point.amount), "admin-key-number"));
        list.append(item);
      }
      values.append(el("summary", "View amounts by period"), list);
      result.append(salesPlot(points), values);
    } catch (error) {
      if (request !== version) return;
      feedback.textContent = error.message;
      retry.hidden = false;
    }
  }
  for (const [value, label] of [["daily", "Daily"], ["weekly", "Weekly"], ["monthly", "Monthly"], ["yearly", "Yearly"]]) {
    const trigger = el("button", label, "btn btn-sm btn-outline-secondary");
    trigger.type = "button";
    trigger.value = value;
    trigger.onclick = () => {
      if (value === period) return;
      period = value;
      load();
    };
    filters.append(trigger);
  }
  retry.onclick = load;
  load();
  return section;
}

async function overview(target) {
  const sales = salesCard();
  const pending = initialOverview;
  initialOverview = null;
  const { bookings, repairs, orders, parts } = await (pending ?? api("/admin/overview"));
  const bookingsById = new Map((bookings ?? []).map((booking) => [booking.id, booking]));
  const linkedBookings = new Set((repairs ?? []).map((repair) => repair.booking_id));
  const openRepairs = (repairs ?? []).filter((repair) => repair.repair_status !== "collected");
  const fulfillment = (orders ?? []).filter((order) => ["paid", "processing"].includes(order.order_status));
  const stockAlerts = el("section", "", "overview-stock-alerts");
  stockAlerts.setAttribute("aria-label", "Inventory alerts");
  for (const [state, title] of stockStatuses) {
    const affected = (parts ?? []).filter((part) => part.active && part.availability_status === state);
    if (!affected.length) continue;
    const warning = el("a", "", `overview-stock-alert status-${state}`);
    warning.href = `/admin/inventory?stock=${state}`;
    const copy = el("span");
    copy.append(el("strong", title), el("small", affected.slice(0, 3).map((part) => part.name).join(", ")));
    warning.append(el("strong", affected.length, "overview-stock-count"), copy);
    stockAlerts.append(warning);
  }

  const queues = [
    ["Bookings to review", bookings?.filter((booking) => booking.booking_status === "pending").length, "bookings"],
    ["Approved bookings without a repair", bookings && repairs && bookings.filter((booking) => booking.booking_status === "approved" && !linkedBookings.has(booking.id)).length, "repairs"],
    ["Repairs in progress", repairs && openRepairs.filter((repair) => repair.repair_status === "in_progress").length, "repairs"],
    ["Repairs waiting for parts", repairs && openRepairs.filter((repair) => repair.repair_status === "waiting_for_parts").length, "repairs"],
    ["Vehicles ready for collection", repairs && openRepairs.filter((repair) => repair.repair_status === "completed").length, "repairs"],
    ["Orders to fulfill", orders && fulfillment.length, "orders"],
  ];
  const workload = card("Needs attention");
  const chart = el("ul", "", "overview-chart");
  const max = Math.max(1, ...queues.map(([, count]) => count ?? 0));
  for (const [label, count, page] of queues) {
    const item = el("li");
    const link = el("a", "", "overview-queue");
    link.href = `/admin/${page}`;
    const bar = el("div", "", "overview-bar");
    const fill = el("span");
    fill.style.width = `${(count ?? 0) / max * 100}%`;
    bar.setAttribute("aria-hidden", "true");
    bar.append(fill);
    link.append(el("span", label), el("strong", count ?? "Unavailable", "admin-key-number"));
    if (count != null) link.append(bar);
    item.append(link);
    chart.append(item);
  }
  workload.append(chart);

  const lists = el("div", "", "overview-lists");
  const vehicles = card("Vehicles in the workshop");
  const vehicleList = el("ul", "", "overview-records");
  for (const repair of openRepairs) {
    const booking = bookingsById.get(repair.booking_id);
    const title = booking ? `${booking.car_brand} ${booking.car_model} · ${booking.plate_number}` : `Repair #${repair.id}`;
    const item = el("li");
    const link = el("a", title);
    link.href = `/admin/repairs#repair-${repair.id}`;
    item.append(link, labelStatus(repair.repair_status));
    if (repair.repair_notes) item.append(el("p", repair.repair_notes, "secondary mb-0"));
    vehicleList.append(item);
  }
  vehicles.append(openRepairs.length ? vehicleList : el("p", repairs ? "No open repairs." : "Could not load repairs.", "secondary mb-0"));

  const orderSection = card("Orders to fulfill");
  const orderList = el("ul", "", "overview-records");
  for (const order of fulfillment) {
    const item = el("li");
    const link = el("a", `Order #${order.id}`);
    link.href = `/admin/orders#order-${order.id}`;
    const items = el("ul");
    for (const part of order.items) items.append(el("li", `${part.quantity} × ${part.name}`));
    item.append(link, labelStatus(order.order_status), items);
    orderList.append(item);
  }
  orderSection.append(fulfillment.length ? orderList : el("p", orders ? "No paid or processing orders." : "Could not load orders.", "secondary mb-0"));
  lists.append(vehicles, orderSection);
  const dashboard = el("div", "", "overview-layout");
  dashboard.append(workload, lists);
  target.append(sales);
  if (!parts) stockAlerts.append(el("p", "Could not load inventory alerts.", "secondary mb-0"));
  if (stockAlerts.childElementCount) target.append(stockAlerts);
  target.append(workshopSummary(bookings, bookingsById, repairs, orders, parts), dashboard);
  if ([bookings, repairs, orders, parts].includes(null)) {
    target.append(action("Retry unavailable sections", () => refresh(), "btn-outline-secondary"));
  }
}

async function workshopContact(target) {
  const contact = await api("/workshop-contact");
  const section = card("Public contact details");
  const summary = el("div");
  const details = el("dl", "", "workshop-contact-details");
  const fields = [
    ["Phone", "phone_number"],
    ["WhatsApp", "whatsapp"],
    ["Instagram", "instagram"],
    ["Facebook", "facebook"],
    ["Website", "website"],
  ];
  for (const [label, key] of fields) {
    const value = contact[key];
    details.append(el("dt", label), el("dd", value || "Not set", value ? "" : "secondary"));
  }
  const edit = el("button", "Edit contact", "btn btn-primary");
  edit.type = "button";
  summary.append(details, edit);

  const editor = el("div");
  editor.hidden = true;
  editor.append(el("p", "The call number comes from the linked admin account. Enter a local WhatsApp number and leave unused fields blank."));
  const whatsapp = field("WhatsApp number", "whatsapp", contact.whatsapp?.replace(/^\+60/, ""), {
    type: "tel", placeholder: "0123456789",
  });
  const number = whatsapp.querySelector("input");
  number.setAttribute("aria-label", "WhatsApp number, country code plus 60");
  const group = el("span", "", "input-group");
  group.append(el("span", "+60", "input-group-text"), number);
  whatsapp.append(group);
  const form = editForm([
    whatsapp,
    field("Instagram profile URL", "instagram", contact.instagram, {
      type: "url", placeholder: "https://www.instagram.com/yourworkshop/",
    }),
    field("Facebook page URL", "facebook", contact.facebook, {
      type: "url", placeholder: "https://www.facebook.com/yourworkshop/",
    }),
    field("Website URL", "website", contact.website, {
      type: "url", placeholder: "https://yourworkshop.example",
    }),
  ], "Save contact details", async (data) => {
    if (!(await confirmAction("Save contact changes?", "Customers will see the updated details in the workshop contact menu."))) return;
    const settings = Object.fromEntries(Object.entries(data).map(([key, value]) => [key, value.trim() || null]));
    const updated = await api("/admin/workshop-contact", "PUT", settings);
    Object.assign(contact, updated);
    for (const [index, [, key]] of fields.entries()) {
      if (key === "phone_number") continue;
      const value = updated[key];
      const item = details.children[index * 2 + 1];
      item.textContent = value || "Not set";
      item.classList.toggle("secondary", !value);
    }
    editor.hidden = true;
    summary.hidden = false;
    notice("Workshop contact details saved.", "success");
    edit.focus();
  });
  const submit = form.querySelector('button[type="submit"]');
  submit.dataset.loadingLabel = "Saving contact details…";
  const cancel = el("button", "Cancel", "btn btn-outline-secondary");
  cancel.type = "button";
  const buttons = el("div", "", "actions");
  buttons.append(submit, cancel);
  form.append(buttons);
  editor.append(form);
  edit.onclick = () => {
    for (const input of form.querySelectorAll("input")) {
      const value = contact[input.name] ?? "";
      input.defaultValue = input.value = input.name === "whatsapp" ? value.replace(/^\+60/, "") : value;
    }
    summary.hidden = true;
    editor.hidden = false;
    number.focus();
  };
  cancel.onclick = () => {
    if (submit.disabled) return;
    form.reset();
    form.querySelector(".admin-action-error")?.remove();
    editor.hidden = true;
    summary.hidden = false;
    edit.focus();
  };
  section.append(summary, editor);
  target.append(section);
}

async function notificationSettings(target) {
  const schedule = await api("/admin/notifications/schedule");
  const section = card("Telegram reminder schedule");
  const days = el("fieldset", "", "reminder-days");
  days.append(el("legend", "Reminder days"));
  const weekdays = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];
  const choices = el("div", "", "reminder-weekdays");
  const checkboxes = weekdays.map((weekday, index) => {
    const label = el("label", "");
    const checkbox = el("input", "", "form-check-input");
    Object.assign(checkbox, { type: "checkbox", value: index + 1, checked: schedule.days.includes(index + 1) });
    label.append(checkbox, weekday);
    choices.append(label);
    return checkbox;
  });
  days.append(choices, el("p", "Leave all days unchecked to pause reminders.", "secondary"));
  const timeField = field("Reminder time (MYT)", "send_time", schedule.send_time, { type: "time" });
  const time = timeField.querySelector("input");
  function selectedDays() {
    return checkboxes.filter((checkbox) => checkbox.checked).map((checkbox) => Number(checkbox.value));
  }
  function updateTimeRequirement() {
    time.required = selectedDays().length > 0;
  }
  days.addEventListener("change", updateTimeRequirement);
  updateTimeRequirement();
  section.append(editForm([days, timeField], "Save schedule", async ({ send_time }) => {
    const selected = selectedDays();
    await api("/admin/notifications/schedule", "PUT", { days: selected, send_time: send_time || null });
    await refresh(selected.length ? "Reminder schedule saved." : "Reminders paused.");
  }));
  target.append(section);
}

async function refresh(success = "") {
  if (success) notice(success, "success");
  const version = ++loadVersion;
  const target = document.createDocumentFragment();
  const loading = $("admin-loading").content.cloneNode(true);
  if (pageName === "workshop-contact") {
    const label = loading.querySelector(".visually-hidden");
    label.className = "secondary";
    label.textContent = "Loading workshop contact details…";
  }
  content.replaceChildren(loading);
  content.setAttribute("aria-busy", "true");
  try {
    await pages[pageName][2](target);
    if (version !== loadVersion) return;
    content.replaceChildren(target);
  } catch (error) {
    if (version !== loadVersion) return;
    const problem = card(pageName === "workshop-contact" ? "Could not load workshop contact details" : "Could not load this page");
    const feedback = el("p", error.message);
    feedback.setAttribute("role", "alert");
    problem.append(feedback, action("Retry", () => refresh(), "btn-outline-secondary"));
    content.replaceChildren(problem);
  } finally {
    if (version === loadVersion) content.setAttribute("aria-busy", "false");
  }
}

function openPortal() {
  $("admin-startup").replaceChildren();
  $("admin-login").hidden = true;
  for (const id of ["admin-menu", "admin-logout", "admin-work"]) $(id).hidden = false;
  $("admin-export").hidden = pageName !== "overview";
  const inInventory = pageName === "inventory" || pageName === "stock-history";
  $("inventory-nav").hidden = !inInventory;
  if (inInventory) $("inventory-nav").querySelector(`a[href="${location.pathname}"]`)?.setAttribute("aria-current", "page");
  const [title, intro] = pages[pageName];
  document.title = `${title} · Workshop Admin`;
  $("admin-title").textContent = title;
  $("admin-intro").textContent = intro;
  const navPage = inInventory ? "inventory" : pageName;
  $("admin-nav").querySelector(`a[href="/admin/${navPage}"]`).setAttribute("aria-current", "page");
  refresh().then(() => {
    document.getElementById(location.hash.slice(1))?.focus();
  });
}

const addPartDialog = $("add-part-dialog");
const addPartForms = $("add-part-form");
const partIsSaving = () => addPartForms.querySelector('button[type="submit"]:disabled');

function closeAddPart() {
  if (!partIsSaving()) addPartDialog.close();
}

function addListingFields() {
  const fields = partFields();
  const optional = el("details", "", "add-part-optional");
  optional.append(el("summary", "Description and image (optional)"));
  const required = [];
  const extra = el("div", "", "add-part-extra");
  for (const label of fields) {
    if (label.querySelector("input").required) required.push(label);
    else extra.append(label);
  }
  optional.append(extra);
  return [...required, optional];
}

function addPartActions(editor) {
  const submit = editor.querySelector('button[type="submit"]');
  submit.dataset.loadingLabel = "Saving…";
  const save = editor.onsubmit;
  editor.onsubmit = async (event) => {
    event.preventDefault();
    if (submit.disabled) return;
    const count = editor.querySelectorAll(".bulk-part").length || 1;
    const title = count === 1 ? "Add this spare part?" : `Add these ${count} spare parts?`;
    if (await confirmAction(title, "New parts will be added to the workshop inventory.")) {
      save(event);
    }
  };
  const cancel = el("button", "Cancel", "btn btn-outline-secondary");
  cancel.type = "button";
  cancel.onclick = closeAddPart;
  const actions = el("div", "", "actions add-part-actions");
  actions.append(cancel, submit);
  editor.append(actions);
}

function bulkPartForm() {
  const items = el("div", "", "bulk-part-list");
  const add = el("button", "Add another item", "btn btn-outline-primary bulk-add-item");
  add.type = "button";
  const editor = editForm([items, add], "Add parts", async () => {
    const entries = Array.from(items.children, (item) => Object.fromEntries(
      Array.from(item.querySelectorAll("input"), (input) => [input.name, input.type === "file" ? input.files[0] : input.value]),
    ));
    const data = [];
    for (const [index, entry] of entries.entries()) {
      try {
        data.push(await preparePart(entry));
      } catch (error) {
        throw new Error(`Item ${index + 1}: ${error.message}`);
      }
    }
    await api("/admin/spare-parts/bulk", "POST", data);
    addPartDialog.close();
    await refresh(`${data.length} ${data.length === 1 ? "part" : "parts"} added.`);
  });
  function updateItems() {
    Array.from(items.children).forEach((item, index) => {
      item.querySelector("legend").textContent = `Item ${index + 1}`;
      const remove = item.querySelector("button");
      remove.disabled = items.children.length === 1;
      remove.setAttribute("aria-label", `Remove item ${index + 1}`);
    });
    add.disabled = items.children.length >= 20;
  }
  function addItem() {
    const item = el("fieldset", "", "bulk-part");
    const remove = el("button", "Remove item", "btn btn-sm btn-outline-danger");
    remove.type = "button";
    remove.onclick = () => {
      if (partIsSaving()) return;
      const next = item.nextElementSibling ?? item.previousElementSibling;
      item.remove();
      updateItems();
      next?.querySelector("input").focus();
    };
    item.append(el("legend"), ...addListingFields(), remove);
    items.append(item);
    updateItems();
    return item.querySelector("input");
  }
  add.onclick = () => { if (!partIsSaving()) addItem().focus(); };
  addItem();
  addItem();
  addPartActions(editor);
  return editor;
}

$("close-add-part").onclick = closeAddPart;
$("add-spare-part").onclick = () => {
  const single = editForm(addListingFields(), "Add part", async (data) => {
    await api("/admin/spare-parts", "POST", await preparePart(data));
    addPartDialog.close();
    await refresh("Part added.");
  });
  addPartActions(single);
  const bulk = bulkPartForm();
  addPartForms.replaceChildren(single, bulk);
  const singleMode = $("single-part-mode");
  const bulkMode = $("bulk-part-mode");
  function showBulk(active) {
    if (partIsSaving()) return;
    single.hidden = active;
    bulk.hidden = !active;
    singleMode.setAttribute("aria-pressed", String(!active));
    bulkMode.setAttribute("aria-pressed", String(active));
    (active ? bulk : single).querySelector("input").focus();
  }
  singleMode.onclick = () => showBulk(false);
  bulkMode.onclick = () => showBulk(true);
  bulk.hidden = true;
  $("add-spare-part").focus();
  addPartDialog.showModal();
  showBulk(false);
};
addPartDialog.addEventListener("cancel", (event) => {
  if (partIsSaving()) event.preventDefault();
});

const form = $("admin-login-form");
const eye = $("admin-eye");
const password = $("admin-password");
eye.onclick = () => {
  const show = password.type === "password";
  password.type = show ? "text" : "password";
  eye.setAttribute("aria-pressed", String(show));
  eye.setAttribute("aria-label", show ? "Hide password" : "Show password");
};
form.onsubmit = async (event) => {
  event.preventDefault();
  if (form.hidden) return;
  const data = Object.fromEntries(new FormData(form));
  $("admin-login-error").hidden = true;
  form.hidden = true;
  $("admin-login-loading").hidden = false;
  notice("");
  try {
    const login = await api("/auth/login", "POST", data);
    const user = login.role ? login : await api("/auth/me", "GET", undefined, login.access_token);
    if (user.role !== "admin") throw new Error("Use a workshop admin account.");
    token = login.access_token;
    sessionStorage.setItem(tokenKey, token);
    form.reset();
    if (password.type === "text") eye.click();
    location.replace("/admin/overview");
  } catch (error) {
    const problem = $("admin-login-error");
    problem.textContent = error.message;
    problem.hidden = false;
    form.hidden = false;
    password.focus();
  } finally {
    $("admin-login-loading").hidden = true;
    form.hidden = false;
  }
};
const exportButton = $("admin-export");
exportButton.onclick = async () => {
  if (!(await confirmAction("Download Excel report?", "The workbook includes workshop records and customer contact details."))) return;
  await runAction(exportButton, async () => {
    const file = await api("/admin/report.xlsx");
    const url = URL.createObjectURL(file);
    const download = el("a");
    download.href = url;
    download.download = `fixhub-report-${workshopDate.format(new Date())}.xlsx`;
    download.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  });
};
$("admin-logout").onclick = () => signOut();
async function restorePortal() {
  const startup = $("admin-startup");
  startup.replaceChildren($("admin-loading").content.cloneNode(true));
  let user;
  try {
    if (pageName === "overview") {
      initialOverview = api("/admin/overview");
      user = (await initialOverview).user;
    } else user = await api("/auth/me");
  } catch (error) {
    if (!token) return;
    const problem = card("Could not verify your session");
    problem.append(el("p", error.message), action("Retry", restorePortal, "btn-outline-secondary"));
    startup.replaceChildren(problem);
    return;
  }
  if (user.role === "admin") openPortal();
  else signOut("Use a workshop admin account.");
}

if (token) restorePortal();
else signOut();
