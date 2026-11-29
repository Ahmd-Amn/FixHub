import { signOutCustomer, tokenKey } from "./session.js?v=4";
import { floatingFilter } from "../filter.js";

const token = sessionStorage.getItem(tokenKey);
const page = location.pathname.split("/").at(-1);
const login = page === "cart" ? "/customer?login=cart" : "/customer?login=1";
const content = document.getElementById("portal-content");
const notice = document.getElementById("portal-notice");
const money = new Intl.NumberFormat("en-MY", { style: "currency", currency: "MYR" });
const pages = {
  dashboard: ["Dashboard", "Check your appointments, repair updates, and orders.", showDashboard,
    "/bookings/my", "/repairs/my", "/orders/my"],
  repairs: ["Repairs", "Follow the workshop’s progress on your vehicle.", showRepairs, "/repairs/my"],
  "spare-parts": ["Shop", "Search the catalog and choose parts for your order.", showShop, "/spare-parts"],
  cart: ["Cart", "Review your items before placing an order.", showCart, "/spare-parts"],
  orders: ["Orders", "Review your previous orders and continue to checkout.", showOrders, "/orders/my"],
  payments: ["Payments", "Check the payment status of your orders.", showPayments, "/orders/my", "/payments/my"],
  profile: ["Profile", "Update your name and sign-in details.", showProfile],
};

function node(tag, text, className) {
  const element = document.createElement(tag);
  if (text) element.textContent = text;
  if (className) element.className = className;
  return element;
}

function link(text, href, className) {
  const element = node("a", text, className);
  element.href = href;
  return element;
}

function panel(title) {
  const element = node("section", "", "panel");
  element.append(node("h2", title));
  return element;
}

function status(value) {
  const label = value.replaceAll("_", " ");
  return node("span", label[0].toUpperCase() + label.slice(1), `status-label status-${value}`);
}

function message(text, kind = "danger") {
  notice.className = `alert alert-${kind}`;
  notice.textContent = text;
  notice.hidden = !text;
}

function button(text, action, style = "btn-primary", loading = "") {
  const element = node("button", text, `btn ${style}`);
  element.type = "button";
  element.onclick = async () => {
    element.disabled = true;
    message("");
    if (loading) element.replaceChildren(paymentSpinner(), loading);
    try { await action(); }
    catch (error) { message(error.message); }
    finally {
      element.disabled = false;
      if (loading) element.textContent = text;
    }
  };
  return element;
}

function paymentSpinner() {
  const spinner = node("span", "", "spinner-border spinner-border-sm me-2 align-middle");
  spinner.setAttribute("aria-hidden", "true");
  return spinner;
}

async function api(path, body, { missing = false, method = body === undefined ? "GET" : "POST" } = {}) {
  const response = await fetch(`/api${path}`, {
    method,
    headers: {
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
      ...(body === undefined ? {} : { "Content-Type": "application/json" }),
    },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (response.status === 401) {
    if (sessionStorage.getItem(tokenKey)) signOutCustomer(login);
    throw new Error("Your session has ended. Sign in again to continue.");
  }
  if (missing && response.status === 404) return null;
  const payload = await response.json().catch(() => null);
  if (!response.ok) {
    const detail = payload?.detail;
    if (path === "/auth/me" && method === "PUT" && Array.isArray(detail) && detail[0]?.msg) {
      throw new Error(detail[0].msg.replace(/^Value error, /, ""));
    }
    throw new Error(typeof detail === "string" ? detail : "The request failed. Check the information and try again.");
  }
  if (payload === null) throw new Error("The server returned an unexpected response. Try again.");
  return payload;
}

function showProfile(user) {
  const fragment = document.getElementById("profile-form").content.cloneNode(true);
  const summary = fragment.querySelector("[data-profile-summary]");
  const edit = summary.querySelector("[data-profile-edit-button]");
  const form = fragment.querySelector("[data-profile-edit]");
  const fields = ["name", "username", "email", "phone_number"];
  const openPassword = fragment.querySelector("#change-password");
  const dialog = fragment.querySelector("#profile-password");
  const title = dialog.querySelector("h2");
  const passwordForm = dialog.querySelector("[data-password-edit]");
  const confirmation = dialog.querySelector("[data-confirm-save]");
  const profileAuth = dialog.querySelector("[data-profile-auth]");
  const success = dialog.querySelector("[data-password-success]");
  const back = confirmation.querySelector("[data-confirm-back]");
  let profileEdits;

  function fill(profile) {
    user = profile;
    for (const field of fields) {
      summary.querySelector(`[data-profile-value="${field}"]`).textContent = profile[field] || "Not set";
      form.elements.namedItem(field).value = profile[field] ?? "";
    }
    const phone = form.elements.namedItem("phone_number");
    phone.value = phone.value.replace(/^\+60|^0/, "");
    phone.required = Boolean(profile.phone_number);
  }

  function showStep(step, heading, focus) {
    title.textContent = heading;
    for (const section of [passwordForm, confirmation, profileAuth, success]) {
      section.hidden = section !== step;
    }
    const error = step.querySelector('[role="alert"]');
    if (error) error.hidden = true;
    if (!dialog.open) dialog.showModal();
    focus.focus();
  }

  function confirmSave() {
    const isProfile = Boolean(profileEdits);
    const heading = isProfile ? "Save profile changes?" : "Update your password?";
    confirmation.querySelector("[data-confirm-copy]").textContent = isProfile
      ? "Confirm that you want to save your profile changes."
      : "Confirm that you want to use the new password for future sign-ins.";
    back.textContent = isProfile ? "Cancel" : "Back";
    showStep(confirmation, heading, back);
  }

  function onSave(editForm, save) {
    const submit = editForm.querySelector("button[type=submit], button:not([type])");
    const error = editForm.querySelector('[role="alert"]');
    const label = submit.textContent;
    editForm.addEventListener("submit", async (event) => {
      event.preventDefault();
      if (submit.disabled) return;
      error.hidden = true;
      message("");
      const data = Object.fromEntries(new FormData(editForm));
      const inputs = editForm.querySelectorAll("input");
      const spinner = node("span", "", "spinner-border spinner-border-sm tw:me-2");
      spinner.setAttribute("aria-hidden", "true");
      const buttons = editForm.querySelectorAll("button");
      for (const button of buttons) button.disabled = true;
      editForm.setAttribute("aria-busy", "true");
      for (const input of inputs) input.readOnly = true;
      submit.replaceChildren(spinner, "Saving…");
      try {
        await save(data);
      } catch (failure) {
        error.className = "alert alert-danger";
        error.textContent = failure instanceof TypeError ? "Could not connect. Try again." : failure.message;
        error.hidden = false;
      } finally {
        for (const input of inputs) input.readOnly = false;
        editForm.removeAttribute("aria-busy");
        for (const button of buttons) button.disabled = false;
        submit.textContent = label;
      }
    });
  }

  fill(user);
  function stopEditing() {
    fill(user);
    form.hidden = true;
    summary.hidden = false;
    edit.focus();
  }
  edit.onclick = () => {
    summary.hidden = true;
    form.hidden = false;
    form.elements.namedItem("name").focus();
  };
  form.querySelector("[data-profile-cancel]").onclick = stopEditing;
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    profileEdits = Object.fromEntries(new FormData(form));
    form.querySelector("button").focus();
    confirmSave();
  });
  openPassword.onclick = () => {
    profileEdits = null;
    passwordForm.reset();
    openPassword.focus();
    showStep(passwordForm, "Change password", passwordForm.elements.namedItem("current_password"));
  };
  function closeDialog() {
    passwordForm.reset();
    profileAuth.reset();
    profileEdits = null;
    dialog.close();
  }
  for (const button of dialog.querySelectorAll("[data-close-dialog]")) {
    button.onclick = closeDialog;
  }
  back.onclick = () => {
    if (profileEdits) closeDialog();
    else showStep(passwordForm, "Change password", passwordForm.querySelector("button"));
  };
  dialog.addEventListener("cancel", (event) => {
    event.preventDefault();
    if (!dialog.querySelector('[aria-busy="true"]')) closeDialog();
  });

  passwordForm.addEventListener("submit", (event) => {
    event.preventDefault();
    const data = new FormData(passwordForm);
    if (data.get("new_password") !== data.get("confirm_password")) {
      const error = passwordForm.querySelector('[role="alert"]');
      error.className = "alert alert-danger";
      error.textContent = "New passwords do not match.";
      error.hidden = false;
      passwordForm.elements.namedItem("confirm_password").focus();
      return;
    }
    confirmSave();
  });
  onSave(confirmation, async () => {
    if (profileEdits) {
      showStep(profileAuth, "Confirm your password", profileAuth.elements.namedItem("current_password"));
      return;
    }
    await api("/auth/me/password", Object.fromEntries(new FormData(passwordForm)));
    passwordForm.reset();
    showStep(success, "Password changed", success.querySelector("button"));
  });
  onSave(profileAuth, async (data) => {
    user = await api("/auth/me", { ...profileEdits, ...data }, { method: "PUT" });
    closeDialog();
    stopEditing();
    message("Profile saved.", "success");
  });
  content.append(fragment);
}

async function checkout(orderId) {
  const result = await api("/payments/create-checkout-session", { order_id: orderId });
  const url = new URL(result.checkout_url);
  if (url.origin !== "https://www.billplz-sandbox.com") throw new Error("Unexpected checkout address.");
  sessionStorage.setItem("fixhub.checkout-order", String(orderId));
  location.assign(url.href);
}

function canCheckout(order) {
  return order.order_status === "pending" && Number(order.total_price) > 0;
}

function repairStatus(value) {
  const state = status(value);
  if (value === "completed") state.textContent = "Ready for collection";
  return state;
}

function showDashboard(user, bookings, repairs, orders) {
  const date = new Intl.DateTimeFormat("en-MY", {
    dateStyle: "medium", timeStyle: "short", timeZone: "Asia/Kuala_Lumpur",
  });
  const now = Date.now();
  const upcoming = (bookings ?? []).filter((booking) => booking.booking_status === "approved")
    .map((booking) => ({ ...booking, start: new Date(`${booking.appointment_date}T${booking.appointment_time}+08:00`) }))
    .filter((booking) => booking.start.getTime() >= now)
    .sort((a, b) => a.start - b.start);
  const pendingBookings = (bookings ?? []).filter((booking) => booking.booking_status === "pending").length;
  const openRepairs = (repairs ?? []).filter((repair) => repair.repair_status !== "collected")
    .sort((a, b) => b.last_updated_at.localeCompare(a.last_updated_at));
  const openOrders = (orders ?? []).filter((order) => ["pending", "paid", "processing"].includes(order.order_status));
  const unpaid = openOrders.filter(canCheckout);
  const ready = openRepairs.find((repair) => repair.repair_status === "completed");

  const metrics = node("ul", "", "customer-dashboard-metrics");
  for (const [label, count, page] of [
    ["Upcoming bookings", bookings && upcoming.length, "bookings"],
    ["Open repairs", repairs && openRepairs.length, "repairs"],
    ["Orders awaiting payment", orders && unpaid.length, "orders"],
  ]) {
    const item = node("li");
    const shortcut = link("", `/customer/${page}`, "panel customer-dashboard-metric");
    shortcut.append(node("strong", count === null ? "Unavailable" : String(count), count === null ? "dashboard-unavailable" : ""), node("span", label));
    item.append(shortcut);
    metrics.append(item);
  }

  const appointments = panel("Next appointment");
  const next = upcoming[0];
  if (next) {
    const time = node("time", `${date.format(next.start)} MYT`, "dashboard-appointment-time");
    time.dateTime = next.start.toISOString();
    appointments.append(time, node("p", `${next.car_brand} ${next.car_model} · ${next.plate_number}`, "secondary mb-0"));
    if (next.admin_note) appointments.append(node("p", next.admin_note, "workshop-note"));
  } else {
    appointments.append(node("p", bookings ? "No upcoming confirmed appointments." : "Could not load appointments.", "secondary mb-0"));
  }
  if (pendingBookings) appointments.append(node("p", `${pendingBookings} awaiting workshop review`, "secondary mb-0"));
  appointments.append(link(next || !bookings ? "View bookings" : "Book an appointment", "/customer/bookings",
    ready || unpaid.length ? "btn btn-outline-primary" : "btn btn-primary"));

  const repairPanel = panel("Repair updates");
  const repairList = node("ul", "", "customer-dashboard-list");
  for (const repair of openRepairs.slice(0, 3)) {
    const item = node("li");
    item.append(node("strong", `${repair.car_brand} ${repair.car_model} · ${repair.plate_number}`), repairStatus(repair.repair_status));
    repairList.append(item);
  }
  repairPanel.append(openRepairs.length ? repairList : node("p", repairs ? "No open repairs." : "Could not load repairs.", "secondary mb-0"));
  repairPanel.append(link("View repairs", "/customer/repairs", "btn btn-outline-primary"));

  const orderPanel = panel("Current orders");
  const orderList = node("ul", "", "customer-dashboard-list");
  for (const order of openOrders.slice(0, 3)) {
    const item = node("li");
    const details = node("div");
    details.append(link(`Order #${order.id}`, `/customer/orders?order=${order.id}`),
      node("p", money.format(order.total_price), "secondary mb-0"));
    item.append(details, status(order.order_status));
    orderList.append(item);
  }
  orderPanel.append(openOrders.length ? orderList : node("p", orders ? "No current orders." : "Could not load orders.", "secondary mb-0"));
  orderPanel.append(link("View orders", "/customer/orders", "btn btn-outline-primary"));

  const dashboard = node("div", "", "customer-dashboard-panels");
  dashboard.append(appointments, repairPanel, orderPanel);
  if (ready || unpaid.length) {
    const nextStep = panel(ready ? "Collect your vehicle" : "Payment due");
    nextStep.classList.add("customer-dashboard-next");
    nextStep.append(ready
      ? link(`View repair for ${ready.plate_number}`, `/customer/repairs#repair-${ready.id}`, "btn btn-primary")
      : link(`Pay for order #${unpaid[0].id}`, `/customer/orders?order=${unpaid[0].id}`, "btn btn-primary"));
    content.append(nextStep);
  }
  content.append(metrics, dashboard);
  if ([bookings, repairs, orders].includes(null)) {
    content.append(button("Retry unavailable sections", () => location.reload(), "btn-outline-secondary"));
  }
}

function showRepairs(user, repairs) {
  if (!repairs.length) {
    const empty = panel("No repairs yet");
    empty.append(node("p", "Repairs will appear here once the workshop starts work on a booking.", "secondary mb-0"));
    content.append(empty);
    return;
  }
  for (const repair of repairs) {
    const card = panel(`${repair.car_brand} ${repair.car_model}`);
    card.classList.add("customer-repair");
    card.id = `repair-${repair.id}`;
    card.tabIndex = -1;
    const header = node("div", "", "customer-repair-header");
    const vehicle = node("div");
    vehicle.append(card.querySelector("h2"), node("p", repair.plate_number, "customer-repair-plate secondary"));
    header.append(vehicle, repairStatus(repair.repair_status));
    card.append(header);
    if (repair.repair_notes) {
      const note = node("div", "", "customer-repair-note");
      note.append(node("h3", "Workshop note"), node("p", repair.repair_notes, "workshop-note"));
      card.append(note);
    }
    content.append(card);
  }
}

function loadCart(userId) {
  const key = `fixhub.cart.${userId}`;
  const cart = new Map(JSON.parse(localStorage.getItem(key) || "[]"));
  return { cart, save: () => localStorage.setItem(key, JSON.stringify([...cart])) };
}

function showShop(user, allParts) {
  const { cart, save } = loadCart(user.id);
  const filter = node("form", "", "panel filter-form");
  const searchLabel = node("label", "Search parts", "shop-search-label");
  const search = node("input", "", "form-control");
  search.type = "search";
  search.placeholder = "Search by part name";
  searchLabel.append(search);
  const categoryLabel = node("label", "Category");
  const category = node("select", "", "form-select");
  const any = new Option("All categories", "");
  category.add(any);
  for (const value of [...new Set(allParts.map((part) => part.category))].sort()) category.add(new Option(value, value));
  categoryLabel.append(category);
  const submit = node("button", "Apply filters", "btn btn-primary");
  filter.append(searchLabel, categoryLabel, submit);
  const partDialog = node("dialog", "", "account-dialog");
  partDialog.setAttribute("aria-labelledby", "shop-part-title");
  const partTitle = node("h2");
  partTitle.id = "shop-part-title";
  const partHeader = node("div", "", "shop-dialog-header");
  partHeader.append(partTitle, button("Close", () => partDialog.close(), "btn-outline-secondary"));
  const partCategory = node("p", "", "part-category");
  const partDescription = node("p", "", "mb-0");
  partDialog.append(partHeader, partCategory, partDescription);
  const catalog = node("div", "", "part-grid");
  const catalogRegion = node("section", "", "shop-catalog");
  catalogRegion.setAttribute("aria-labelledby", "portal-title");
  const resultCount = node("p", "", "order-quantity");
  resultCount.setAttribute("role", "status");
  catalogRegion.append(resultCount, catalog);
  content.append(filter, floatingFilter("Filter shop", filter), catalogRegion, partDialog);

  let cartFlight;
  function flyToCart(card) {
    if (matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    const target = [...document.querySelectorAll(".rail .customer-cart-link, .customer-mobile-nav a[href='/customer/cart']")]
      .map((link) => link.getBoundingClientRect())
      .find(({ width, height, top, bottom }) => width && height && top >= 0 && bottom <= innerHeight);
    if (!target) return;

    cartFlight?.cancel();
    const { left, top, width, height } = card.getBoundingClientRect();
    const diameter = Math.min(width, height);
    const circle = `inset(${(height - diameter) / 2}px ${(width - diameter) / 2}px round ${diameter / 2}px)`;
    const x = target.left + target.width / 2 - left - width / 2;
    const y = target.top + target.height / 2 - top - height / 2;
    const copy = card.cloneNode(true);
    copy.inert = true;
    copy.setAttribute("aria-hidden", "true");
    copy.dataset.cartFlight = "";
    Object.assign(copy.style, {
      position: "fixed", zIndex: "8", pointerEvents: "none", overflow: "hidden",
      left: `${left}px`, top: `${top}px`, width: `${width}px`, height: `${height}px`,
    });
    document.body.append(copy);
    cartFlight = copy.animate([
      { clipPath: "inset(0px 0px round 12px)", transform: "translate(0, 0) scale(1)", opacity: 1 },
      { clipPath: circle, transform: "translate(0, 0) scale(.48)", opacity: 1, offset: .32 },
      { clipPath: circle, transform: `translate(${x}px, ${y}px) scale(${16 / diameter})`, opacity: 0 },
    ], { duration: 480, easing: "ease-in-out" });
    cartFlight.onfinish = cartFlight.oncancel = () => copy.remove();
  }

  function renderCatalog() {
    const query = search.value.trim().toLowerCase();
    const parts = allParts.filter((part) => part.name.toLowerCase().includes(query) &&
      (!category.value || part.category === category.value));
    catalog.replaceChildren();
    resultCount.textContent = parts.length ? `${parts.length} ${parts.length === 1 ? "part" : "parts"}` : "";
    if (!parts.length) catalog.append(node("p", "No parts match your search.", "panel secondary part-empty"));
    for (const [index, part] of parts.entries()) {
      const card = node("article", "", "panel part-card");
      const media = node("div", "", "part-media");
      if (/^(https?:\/\/|\/api\/spare-part-images\/[a-f0-9]{64}\.(jpg|png|webp)$)/.test(part.image_url ?? "")) {
        const img = node("img", "", "part-image");
        img.alt = "";
        img.loading = index < 2 ? "eager" : "lazy";
        img.decoding = "async";
        img.onerror = () => img.remove();
        img.src = part.image_url;
        media.append(img);
      }
      const name = node("h3");
      const open = node("button", part.name, "part-name");
      open.title = part.name;
      open.type = "button";
      open.onclick = () => {
        partTitle.textContent = part.name;
        partCategory.textContent = part.category;
        partDescription.textContent = part.description || "";
        partDialog.showModal();
      };
      name.append(open);
      card.append(media, node("p", part.category, "part-category"), name);
      const purchase = node("div", "", "part-purchase");
      const price = node("div", "", "order-price-row part-price");
      price.append(node("strong", money.format(part.price), "order-price"), status(part.availability_status));
      let resetLabel;
      function showAddLabel(label) {
        add.textContent = label;
        add.setAttribute("aria-label", `${label}: ${part.name}`);
      }
      const add = button(part.stock_quantity === 0 ? "Unavailable" : "Add to cart", () => {
        clearTimeout(resetLabel);
        showAddLabel("Add to cart");
        const previousQuantity = cart.get(part.id);
        const quantity = (previousQuantity ?? 0) + 1;
        if (quantity > part.stock_quantity) throw new Error("The cart already contains all available units of this part.");
        if (!cart.has(part.id) && cart.size >= 100) throw new Error("The cart supports up to 100 different parts.");
        cart.set(part.id, quantity);
        try {
          save();
        } catch (error) {
          if (previousQuantity === undefined) cart.delete(part.id);
          else cart.set(part.id, previousQuantity);
          throw error;
        }
        message(`${part.name} added to your cart.`, "success");
        showAddLabel("Added to cart");
        resetLabel = setTimeout(() => showAddLabel("Add to cart"), 1000);
        flyToCart(card);
      });
      add.disabled = part.stock_quantity === 0;
      if (part.stock_quantity) showAddLabel("Add to cart");
      purchase.append(price, add);
      card.append(purchase);
      catalog.append(card);
    }
  }

  let searchDelay;
  search.addEventListener("input", () => {
    clearTimeout(searchDelay);
    searchDelay = setTimeout(renderCatalog, 120);
  });
  filter.onsubmit = (event) => {
    event.preventDefault();
    clearTimeout(searchDelay);
    renderCatalog();
  };
  renderCatalog();
}

function showCart(user, allParts) {
  const { cart, save } = loadCart(user.id);
  const available = new Map(allParts.map((part) => [part.id, part]));
  const cartPanel = panel("Items in your cart");
  cartPanel.classList.add("customer-cart-panel");
  const cartRows = node("div");
  const browse = link("Continue shopping", "/customer/spare-parts", "btn btn-outline-primary");
  cartPanel.append(cartRows, browse);

  function renderCart() {
    cartRows.replaceChildren();
    message("");
    if (!cart.size) {
      cartRows.append(node("p", "Your cart is empty.", "order-quantity"));
      return;
    }
    const footer = node("div", "", "order-footer");
    const total = node("p", "", "order-price-row order-total");
    const amount = node("strong", "", "order-price");
    amount.setAttribute("aria-live", "polite");
    total.append(node("strong", "Estimated total"), amount);
    const footerMessage = node("p", "", "secondary mb-0");
    footerMessage.setAttribute("role", "status");
    const warnings = new Map();
    function updateTotal() {
      let invalid = false;
      for (const [id, quantity] of cart) {
        const stock = available.get(id)?.stock_quantity ?? 0;
        const warning = warnings.get(id);
        warning.textContent = stock === 0 ? "Currently unavailable"
          : quantity > stock ? `Only ${stock} available` : "";
        warning.hidden = !warning.textContent;
        invalid ||= quantity > stock;
      }
      checkout.disabled = invalid;
      footerMessage.textContent = invalid ? "Update or remove unavailable quantities to create an order." : "";
      footerMessage.hidden = !invalid;
      amount.textContent = invalid ? "Unavailable" : money.format([...cart].reduce((sum, [id, quantity]) =>
        sum + Number(available.get(id)?.price ?? 0) * quantity, 0));
    }
    for (const [id, qty] of cart) {
      const part = available.get(id);
      const row = node("div", "", "cart-row");
      const item = node("div", "", "cart-item");
      item.append(node("strong", part?.name || `Unavailable part #${id}`));
      if (part?.stock_quantity) item.append(node("p", `${money.format(part.price)} each`, "order-quantity"));
      const warning = node("p", "", "cart-stock-warning mb-0");
      warnings.set(id, warning);
      item.append(warning);
      row.append(item);
      if (part && part.stock_quantity) {
        const label = node("label", "Quantity");
        const input = node("input", "", "form-control");
        input.type = "number";
        input.min = 1;
        input.max = part.stock_quantity;
        input.value = qty;
        input.setAttribute("aria-label", `Quantity for ${part.name}`);
        input.onchange = () => {
          if (!input.checkValidity() || !input.value) {
            input.value = cart.get(id);
            message(`Enter a quantity between 1 and ${part.stock_quantity} for ${part.name}.`);
            return;
          }
          message("");
          cart.set(id, Number(input.value));
          save();
          updateTotal();
        };
        label.append(input);
        row.append(label);
      }
      const remove = button("Remove", () => {
        const nextIndex = [...cart.keys()].indexOf(id);
        cart.delete(id);
        save();
        renderCart();
        (cartRows.querySelectorAll(".cart-row button")[nextIndex] ?? browse).focus();
      }, "btn-outline-secondary");
      remove.setAttribute("aria-label", `Remove ${part?.name ?? `part #${id}`}`);
      row.append(remove);
      cartRows.append(row);
    }
    const checkout = button("Create order", async () => {
      for (const row of cartRows.querySelectorAll(".cart-row")) row.inert = true;
      try {
        const order = await api("/orders", {
          items: [...cart].map(([spare_part_id, quantity]) => ({ spare_part_id, quantity })),
        });
        cart.clear();
        save();
        location.assign(`/customer/orders?order=${order.id}`);
      } finally {
        for (const row of cartRows.querySelectorAll(".cart-row")) row.inert = false;
      }
    }, "btn-primary", "Creating order…");
    updateTotal();
    footer.append(total, footerMessage, checkout);
    cartRows.append(footer);
  }

  renderCart();
  content.append(cartPanel);
}

function orderItems(items) {
  const list = node("ul", "", "order-items");
  for (const item of items) {
    const line = node("li", "", "order-price-row");
    const itemDetails = node("div");
    itemDetails.append(node("strong", item.name),
      node("p", `${item.quantity} × ${money.format(item.price)} each`, "order-quantity"));
    line.append(itemDetails, node("strong", money.format(item.subtotal), "order-price"));
    list.append(line);
  }
  return list;
}

function showOrders(user, orders) {
  const selected = new URLSearchParams(location.search).get("order");
  if (!orders.length) {
    const empty = panel("No orders yet");
    empty.append(link("Browse the shop", "/customer/spare-parts", "btn btn-primary"));
    content.append(empty);
  }
  for (const order of orders) content.append(orderCard(order, String(order.id) === selected));
}

function orderCard(order, selected = false) {
  const card = panel(`Order #${order.id}`);
  card.classList.add("order-card");
  card.id = `order-${order.id}`;
  const header = node("div", "", "order-price-row order-heading");
  header.append(card.querySelector("h2"), status(order.order_status));
  card.append(header);
  if (order.items.length) card.append(orderItems(order.items));
  const total = node("p", "", "order-price-row order-total");
  total.append(node("strong", "Order total"), node("strong", money.format(order.total_price), "order-price"));
  const actions = node("div", "", "actions order-actions");
  if (canCheckout(order)) actions.append(button("Pay", () => checkout(order.id), "btn-primary", "Opening checkout…"));
  if (order.order_status === "pending") {
    const edit = button("Edit order", () => editOrder(order, card), "btn-outline-primary");
    edit.dataset.editOrder = "";
    actions.append(edit);
  }
  actions.append(link("Payment status", `/customer/payments?order=${order.id}`, "btn btn-outline-secondary"));
  const footer = node("footer", "", "order-footer");
  footer.append(total, actions);
  card.append(footer);
  if (selected) card.tabIndex = -1;
  return card;
}

async function editOrder(order, card) {
  if (await api(`/payments/${order.id}`, undefined, { missing: true })) {
    throw new Error("This order can no longer be edited because checkout has started.");
  }
  const parts = await api("/spare-parts");
  const available = new Map(parts.map((part) => [part.id, part]));
  const existing = new Map(order.items.map((item) => [item.spare_part_id, item]));
  const quantities = new Map(order.items.map((item) => [item.spare_part_id, item.quantity]));

  const dialog = node("dialog", "", "account-dialog");
  const heading = node("h2", `Edit order #${order.id}`);
  heading.id = "edit-order-title";
  dialog.setAttribute("aria-labelledby", heading.id);
  const form = node("form", "", "order-editor");
  const rows = node("div", "", "order-editor-rows");
  const label = node("label", "Spare part");
  const picker = node("select", "", "form-select");
  label.append(picker);
  const add = node("button", "Add item", "btn btn-outline-primary");
  add.type = "button";
  const addRow = node("div", "", "order-editor-add");
  addRow.append(label, add);
  const error = node("p", "", "alert alert-danger");
  error.setAttribute("role", "alert");
  error.hidden = true;
  const save = node("button", "Save changes", "btn btn-primary");
  const cancel = node("button", "Cancel", "btn btn-outline-secondary");
  cancel.type = "button";
  const actions = node("div", "", "actions order-actions");
  actions.append(save, cancel);
  form.append(rows, addRow, error, actions);
  dialog.append(heading, form);
  card.append(dialog);

  function renderItems() {
    rows.replaceChildren();
    if (!quantities.size) rows.append(node("p", "Add at least one item to save this order.", "order-quantity"));
    for (const [id, quantity] of quantities) {
      const part = available.get(id);
      const item = existing.get(id) ?? part;
      const row = node("div", "", "order-editor-row");
      const name = node("div");
      name.append(node("strong", item.name), node("p", `${money.format(item.price)} each`, "order-quantity"));
      const stock = part?.stock_quantity ?? 0;
      if (quantity > stock) name.append(node("p", stock ? `Only ${stock} available.` : "Unavailable. Remove this item to save.", "text-danger order-quantity"));
      const quantityLabel = node("label", "Quantity");
      const input = node("input", "", "form-control");
      Object.assign(input, { type: "number", min: 1, max: stock, value: quantity, required: true });
      input.setAttribute("aria-label", `Quantity for ${item.name}`);
      input.oninput = () => quantities.set(id, Number(input.value));
      quantityLabel.append(input);
      const remove = node("button", "Remove", "btn btn-outline-secondary");
      remove.type = "button";
      remove.setAttribute("aria-label", `Remove ${item.name}`);
      remove.onclick = () => { quantities.delete(id); renderItems(); picker.focus(); };
      row.append(name, quantityLabel, remove);
      rows.append(row);
    }
    picker.replaceChildren(new Option("Choose a spare part", ""));
    for (const part of parts) {
      if (part.stock_quantity > 0 && !quantities.has(part.id)) {
        picker.add(new Option(`${part.name} · ${money.format(existing.get(part.id)?.price ?? part.price)}`, part.id));
      }
    }
    picker.disabled = picker.options.length === 1 || quantities.size >= 100;
    add.disabled = true;
    save.disabled = !quantities.size;
  }
  picker.onchange = () => { add.disabled = !picker.value; };
  add.onclick = () => {
    quantities.set(Number(picker.value), 1);
    renderItems();
    picker.focus();
  };
  let saving = false;
  cancel.onclick = () => dialog.close();
  dialog.addEventListener("cancel", (event) => { if (saving) event.preventDefault(); });
  dialog.addEventListener("close", () => {
    dialog.remove();
    card.querySelector('[data-edit-order]')?.focus();
  }, { once: true });
  form.onsubmit = async (event) => {
    event.preventDefault();
    if (saving || !quantities.size) return;
    saving = true;
    const controls = Array.from(form.elements).filter((control) => !control.disabled);
    for (const control of controls) control.disabled = true;
    error.hidden = true;
    save.textContent = "Saving…";
    try {
      const items = [...quantities].map(([spare_part_id, quantity]) => ({ spare_part_id, quantity }));
      const updated = await api(`/orders/${order.id}`, { items }, { method: "PUT" });
      const replacement = orderCard(updated, true);
      dialog.close();
      card.replaceWith(replacement);
      replacement.focus();
      message("Order updated.", "success");
    } catch (failure) {
      error.textContent = failure.message;
      error.hidden = false;
    } finally {
      saving = false;
      for (const control of controls) control.disabled = false;
      save.textContent = "Save changes";
    }
  };
  renderItems();
  dialog.showModal();
  (picker.disabled ? rows.querySelector("input") : picker)?.focus();
}

function paymentCard(order, payment, returned = false) {
  const card = panel(payment ? `Payment #${payment.order_id}` : `Order #${order.id}`);
  card.classList.add("order-card", "payment-card");
  const header = node("div", "", "order-price-row order-heading");
  header.append(card.querySelector("h2"), status(payment?.status ?? order.order_status));
  card.append(header);
  if (order.items.length) card.append(orderItems(order.items));
  if (!payment && order.order_status === "pending") card.append(node("p", "Checkout has not started.", "order-quantity"));
  if (payment?.status === "pending") card.append(node("p", "Payment has not been confirmed yet.", "order-quantity"));
  const footer = node("footer", "", "order-footer");
  const total = node("p", "", "order-price-row order-total");
  total.append(node("strong", "Order total"), node("strong", money.format(order.total_price), "order-price"));
  const actions = node("div", "", "actions order-actions");
  const checkingFirst = returned && payment?.status === "pending";
  if (payment?.status === "pending") {
    const check = button("Check payment status", async () => {
      message("Checking payment with Billplz…", "info");
      notice.prepend(paymentSpinner());
      const updated = await api(`/payments/${order.id}/confirm`, {});
      if (updated.status !== "pending") {
        const replacement = paymentCard(order, updated);
        replacement.tabIndex = -1;
        const hasFocus = card.contains(document.activeElement);
        card.replaceWith(replacement);
        if (hasFocus) replacement.focus();
      }
      showPaymentResult(updated);
    }, checkingFirst ? "btn-primary" : "btn-outline-primary", "Checking payment…");
    actions.append(check);
    if (checkingFirst) requestAnimationFrame(() => { if (check.isConnected) check.click(); });
  }
  if (canCheckout(order) && (!payment || payment.status === "pending")) {
    const pay = button("Continue payment", () => checkout(order.id),
      checkingFirst ? "btn-outline-primary" : "btn-primary", "Opening checkout…");
    if (checkingFirst) actions.append(pay);
    else actions.prepend(pay);
  }
  actions.append(link("View order", `/customer/orders?order=${order.id}`, "btn btn-outline-secondary"));
  footer.append(total, actions);
  card.append(footer);
  return card;
}

function showPaymentResult(payment) {
  const paid = payment.status === "paid";
  const cancelled = payment.status === "cancelled";
  if (!paid && !cancelled && !payment.failed_attempt) {
    message("Billplz has not confirmed the payment yet. You can check again shortly.", "info");
    return;
  }

  const title = paid ? "Payment successful" : cancelled ? "Payment cancelled" : "Payment failed";
  const detail = paid ? "Your order is paid." : cancelled ? "This payment was cancelled."
    : "You can retry this payment.";
  message("", "info");
  const dialog = node("dialog", "", "account-dialog");
  dialog.setAttribute("aria-labelledby", "payment-result-title");
  dialog.setAttribute("aria-describedby", "payment-result-detail");

  const icon = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  icon.setAttribute("viewBox", "0 0 24 24");
  icon.setAttribute("width", "32");
  icon.setAttribute("height", "32");
  icon.setAttribute("aria-hidden", "true");
  icon.setAttribute("class", paid ? "text-success mb-2" : "text-danger mb-2");
  const path = document.createElementNS(icon.namespaceURI, "path");
  path.setAttribute("d", paid ? "M5 12l4 4L19 6" : "M6 6l12 12M18 6L6 18");
  path.setAttribute("fill", "none");
  path.setAttribute("stroke", "currentColor");
  path.setAttribute("stroke-width", "2.5");
  path.setAttribute("stroke-linecap", "round");
  icon.append(path);

  const heading = node("h2", title);
  heading.id = "payment-result-title";
  const description = node("p", detail);
  description.id = "payment-result-detail";
  const actions = node("div", "", "actions");
  const close = button("Close", () => dialog.close(), paid || cancelled ? "btn-primary" : "btn-outline-secondary");
  close.autofocus = true;
  dialog.append(icon, heading, description);
  if (payment.status === "pending" && payment.failed_attempt) {
    const errorNotice = node("p", "", "alert alert-danger");
    errorNotice.setAttribute("role", "alert");
    errorNotice.hidden = true;
    dialog.append(errorNotice);
    actions.append(button("Retry payment", async () => {
      errorNotice.hidden = true;
      try {
        await checkout(payment.order_id);
      } catch (error) {
        errorNotice.textContent = error.message;
        errorNotice.hidden = false;
      }
    }, "btn-primary", "Opening checkout…"));
  }
  actions.append(close);
  dialog.append(actions);
  dialog.addEventListener("close", () => dialog.remove(), { once: true });
  document.body.append(dialog);
  dialog.showModal();
}

function showPayments(user, allOrders, payments) {
  const query = new URLSearchParams(location.search);
  const selected = query.get("order");
  const returned = query.get("checkout") === "returned";
  const byOrder = new Map(payments.map((payment) => [payment.order_id, payment]));
  const orders = allOrders.filter((order) => !selected || String(order.id) === selected);
  if (!orders.length) {
    const empty = panel(selected ? "Order not found" : "No payments yet");
    empty.append(link("View your orders", "/customer/orders", "btn btn-primary"));
    content.append(empty);
  }
  for (const order of orders) {
    const payment = byOrder.get(order.id);
    const matchedReturn = returned && selected === String(order.id);
    content.append(paymentCard(order, payment, matchedReturn));
    if (matchedReturn && (payment?.status === "paid" || payment?.status === "cancelled")) {
      showPaymentResult(payment);
    }
  }
}

async function start() {
  const [title, intro, render, ...paths] = pages[page];
  document.title = `${title} · FixHub`;
  document.getElementById("portal-title").textContent = title;
  document.getElementById("portal-intro").textContent = intro;
  for (const navLink of document.querySelectorAll(`.rail a[href="/customer/${page}"]`)) {
    navLink.setAttribute("aria-current", "page");
  }
  const controls = document.getElementById("customer-controls");
  const loading = document.getElementById("portal-loading");
  loading.classList.toggle("catalog-skeleton", page === "spare-parts");
  try {
    let user;
    let data = [];
    if (token && page === "dashboard") {
      const dashboard = await api("/customer/dashboard");
      user = dashboard.user;
      data = [dashboard.bookings, dashboard.repairs, dashboard.orders];
    } else if (token) {
      [user, ...data] = await Promise.all([api("/auth/me"), ...paths.map((path) => api(path))]);
    }
    if (user && !sessionStorage.getItem(tokenKey)) throw new Error("Your session has ended.");
    if (user?.role !== "customer") {
      signOutCustomer(login);
      return;
    }
    controls.hidden = false;
    content.replaceChildren();
    await render(user, ...data);
  } catch (error) {
    if (token && !sessionStorage.getItem(tokenKey)) return;
    content.replaceChildren();
    const problem = panel("Could not load this page");
    problem.append(node("p", error.message, "secondary"));
    problem.append(button("Retry", () => location.reload(), "btn-outline-secondary"));
    content.append(problem);
  } finally {
    loading.remove();
    content.hidden = false;
    content.setAttribute("aria-busy", "false");
    if (location.hash) document.getElementById(location.hash.slice(1))?.focus();
    else if (page === "orders") content.querySelector('[tabindex="-1"]')?.focus();
  }
}

document.getElementById("sign-out").onclick = () => signOutCustomer();
if (page === "spare-parts" && location.hash === "#cart") location.replace("/customer/cart");
else start();
