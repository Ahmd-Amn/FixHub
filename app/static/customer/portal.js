import { signOutCustomer, tokenKey } from "./session.js?v=4";
import { floatingFilter } from "../filter.js";

const token = sessionStorage.getItem(tokenKey);
const page = location.pathname.split("/").at(-1);
const content = document.getElementById("portal-content");
const notice = document.getElementById("portal-notice");
const money = new Intl.NumberFormat("en-MY", { style: "currency", currency: "MYR" });
const pages = {
  repairs: ["Repairs", "Follow the workshop’s progress on your vehicle.", showRepairs],
  "spare-parts": ["Shop", "Search the catalog and choose parts for your order.", showShop],
  orders: ["Orders", "Review your previous orders and continue to checkout.", showOrders],
  payments: ["Payments", "Check the payment status of your orders.", showPayments],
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
    sessionStorage.removeItem(tokenKey);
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
  if (url.origin !== "https://checkout.stripe.com") throw new Error("Unexpected checkout address.");
  sessionStorage.setItem("fixhub.checkout-order", String(orderId));
  location.assign(url.href);
}

function canCheckout(order) {
  return order.order_status === "pending" && Number(order.total_price) > 0;
}

async function showRepairs() {
  const repairs = await api("/repairs/my");
  if (!repairs.length) {
    const empty = panel("No repairs yet");
    empty.append(node("p", "Repairs will appear here once the workshop starts work on a booking.", "secondary mb-0"));
    content.append(empty);
    return;
  }
  for (const repair of repairs) {
    const card = panel(`${repair.car_brand} ${repair.car_model}`);
    card.classList.add("customer-repair");
    const header = node("div", "", "customer-repair-header");
    const vehicle = node("div");
    vehicle.append(card.querySelector("h2"), node("p", repair.plate_number, "customer-repair-plate secondary"));
    const state = status(repair.repair_status);
    if (repair.repair_status === "completed") state.textContent = "Ready for collection";
    header.append(vehicle, state);
    card.append(header);
    if (repair.repair_notes) {
      const note = node("div", "", "customer-repair-note");
      note.append(node("h3", "Workshop note"), node("p", repair.repair_notes, "workshop-note"));
      card.append(note);
    }
    content.append(card);
  }
}

async function showShop(user) {
  const key = `fixhub.cart.${user.id}`;
  const cart = new Map(JSON.parse(localStorage.getItem(key) || "[]"));
  const save = () => localStorage.setItem(key, JSON.stringify([...cart]));
  const allParts = await api("/spare-parts");
  const available = new Map(allParts.map((part) => [part.id, part]));
  const filter = node("form", "", "panel filter-form");
  const searchLabel = node("label", "Search parts");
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
  const cartPanel = panel("Cart");
  cartPanel.classList.add("shop-cart");
  const cartRows = node("div");
  cartPanel.append(cartRows);
  const catalog = node("div", "", "part-grid");
  const catalogRegion = node("section", "", "shop-catalog");
  const catalogHeading = node("h2", "Spare parts");
  catalogHeading.id = "catalog-heading";
  catalogRegion.setAttribute("aria-labelledby", catalogHeading.id);
  const resultCount = node("p", "", "order-quantity");
  resultCount.setAttribute("role", "status");
  catalogRegion.append(catalogHeading, resultCount, catalog);
  const shop = node("div", "", "shop-layout");
  shop.append(cartPanel, catalogRegion);
  content.append(filter, floatingFilter("Filter shop", filter), shop);

  function renderCart() {
    cartRows.replaceChildren();
    if (!cart.size) {
      cartRows.append(node("p", "Your cart is empty.", "order-quantity"));
      return;
    }
    const footer = node("div", "", "order-footer");
    const total = node("p", "", "order-price-row order-total");
    const amount = node("strong", "", "order-price");
    amount.setAttribute("aria-live", "polite");
    total.append(node("strong", "Estimated total"), amount);
    function updateTotal() {
      amount.textContent = money.format([...cart].reduce((sum, [id, quantity]) =>
        sum + Number(available.get(id)?.price ?? 0) * quantity, 0));
    }
    for (const [id, qty] of cart) {
      const part = available.get(id);
      const row = node("div", "", "cart-row");
      const item = node("div", "", "cart-item");
      item.append(node("strong", part?.name || `Unavailable part #${id}`));
      if (part) item.append(node("p", `${money.format(part.price)} each`, "order-quantity"));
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
          cart.set(id, Number(input.value));
          save();
          updateTotal();
        };
        label.append(input);
        row.append(label);
      }
      row.append(button("Remove", () => { cart.delete(id); save(); renderCart(); }, "btn-outline-secondary"));
      cartRows.append(row);
    }
    updateTotal();
    footer.append(total, button("Create order", async () => {
      const order = await api("/orders", {
        items: [...cart].map(([spare_part_id, quantity]) => ({ spare_part_id, quantity })),
      });
      cart.clear();
      save();
      location.assign(`/customer/orders?order=${order.id}`);
    }));
    cartRows.append(footer);
  }

  function renderCatalog() {
    const query = search.value.trim().toLowerCase();
    const parts = allParts.filter((part) => part.name.toLowerCase().includes(query) &&
      (!category.value || part.category === category.value));
    catalog.replaceChildren();
    resultCount.textContent = parts.length ? `${parts.length} ${parts.length === 1 ? "part" : "parts"}` : "";
    if (!parts.length) catalog.append(node("p", "No parts match your search.", "panel secondary"));
    for (const part of parts) {
      const card = panel(part.name);
      card.classList.add("part-card");
      if (/^(https?:\/\/|\/api\/spare-part-images\/[a-f0-9]{64}\.(jpg|png|webp)$)/.test(part.image_url ?? "")) {
        const img = node("img", "", "part-image");
        img.alt = "";
        img.loading = "lazy";
        img.onerror = () => img.remove();
        img.src = part.image_url;
        card.prepend(img);
      }
      card.append(node("p", part.category, "part-category"));
      if (part.description) card.append(node("p", part.description, "part-description"));
      const purchase = node("div", "", "part-purchase");
      const price = node("div", "", "order-price-row part-price");
      price.append(node("strong", money.format(part.price), "order-price"), status(part.availability_status));
      const add = button("Add to cart", () => {
        const quantity = (cart.get(part.id) || 0) + 1;
        if (quantity > part.stock_quantity) throw new Error("The cart already contains all available units of this part.");
        if (!cart.has(part.id) && cart.size >= 100) throw new Error("The cart supports up to 100 different parts.");
        cart.set(part.id, quantity);
        save();
        renderCart();
        message(`${part.name} added to your cart.`, "success");
      });
      add.disabled = part.stock_quantity === 0;
      purchase.append(price, add);
      card.append(purchase);
      catalog.append(card);
    }
  }

  filter.onsubmit = (event) => { event.preventDefault(); renderCatalog(); };
  renderCart();
  renderCatalog();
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

async function showOrders() {
  const orders = await api("/orders/my");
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
  if (canCheckout(order)) actions.append(button("Pay with Stripe sandbox", () => checkout(order.id), "btn-primary", "Opening checkout…"));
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
      const updated = await checkPayment(order.id);
      if (updated.status !== "pending") {
        const replacement = paymentCard(order, updated);
        replacement.tabIndex = -1;
        card.replaceWith(replacement);
        replacement.focus();
      }
    }, checkingFirst ? "btn-primary" : "btn-outline-primary", "Checking payment…");
    actions.append(check);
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

async function checkPayment(orderId) {
  message("Checking payment with Stripe…", "info");
  notice.prepend(paymentSpinner());
  const payment = await api(`/payments/${orderId}/confirm`, {});
  if (payment.status === "paid") message("Payment complete. Your order is paid.", "success");
  else if (payment.status === "cancelled") message("Payment was cancelled.", "warning");
  else message("Stripe has not confirmed the payment yet. You can check again shortly.", "info");
  return payment;
}

async function showPayments() {
  const query = new URLSearchParams(location.search);
  const selected = query.get("order");
  const returned = query.get("checkout") === "returned";
  const orders = (await api("/orders/my")).filter((order) => !selected || String(order.id) === selected);
  if (!orders.length) {
    const empty = panel(selected ? "Order not found" : "No payments yet");
    empty.append(link("View your orders", "/customer/orders", "btn btn-primary"));
    content.append(empty);
  }
  for (const order of orders) {
    let payment = await api(`/payments/${order.id}`, undefined, { missing: true });
    if (returned && selected && payment) {
      if (payment.status === "paid") message("Payment complete. Your order is paid.", "success");
      else if (payment.status === "pending") {
        try {
          payment = await checkPayment(order.id);
        } catch (error) {
          message(error.message, "warning");
        }
      }
    }
    content.append(paymentCard(order, payment, returned && selected === String(order.id)));
  }
}

async function start() {
  const [title, intro, render] = pages[page];
  document.title = `${title} · FixHub`;
  document.getElementById("portal-title").textContent = title;
  document.getElementById("portal-intro").textContent = intro;
  document.querySelector(`.customer-nav a[href="/customer/${page}"]`).setAttribute("aria-current", "page");
  const controls = document.getElementById("customer-controls");
  const loading = document.getElementById("portal-loading");
  loading.classList.toggle("catalog-skeleton", page === "spare-parts");
  try {
    const user = token ? await api("/auth/me") : null;
    if (user?.role !== "customer") {
      content.replaceChildren(link("Sign in as a customer", "/customer?login=1", "btn btn-primary"));
      return;
    }
    controls.hidden = false;
    content.replaceChildren();
    await render(user);
  } catch (error) {
    content.replaceChildren();
    const problem = panel("Could not load this page");
    problem.append(node("p", error.message, "secondary"));
    problem.append(token && !sessionStorage.getItem(tokenKey)
      ? link("Sign in again", "/customer?login=1", "btn btn-primary")
      : button("Retry", () => location.reload(), "btn-outline-secondary"));
    content.append(problem);
  } finally {
    loading.remove();
    content.hidden = false;
    content.setAttribute("aria-busy", "false");
    content.querySelector('[tabindex="-1"]')?.focus();
  }
}

document.getElementById("sign-out").onclick = () => signOutCustomer();
start();
