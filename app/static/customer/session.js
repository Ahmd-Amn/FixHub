export const tokenKey = "fixhub.customer-token";

async function loadContactOptions(links, status) {
  try {
    const response = await fetch("/api/workshop-contact");
    if (!response.ok) throw new Error("Contact information unavailable");
    const { phone_number, whatsapp, instagram, facebook, website } = await response.json();
    const options = [
      [phone_number && `Call ${phone_number}`, phone_number && `tel:${phone_number}`],
      ["WhatsApp", whatsapp && `https://wa.me/${whatsapp.slice(1)}`],
      ["Instagram", instagram],
      ["Facebook", facebook],
      ["Website", website],
    ];
    for (const [label, href] of options) {
      if (!href) continue;
      const link = document.createElement("a");
      link.textContent = label;
      link.href = href;
      links.append(link);
    }
    if (links.childElementCount) status.hidden = true;
    else status.textContent = "The workshop hasn’t added contact details yet.";
  } catch {
    status.textContent = "Couldn’t load workshop contact details.";
    return false;
  }
  return true;
}

function showWorkshopContact() {
  const details = document.querySelector(".floating-call");
  if (!details) return;
  const trigger = details.querySelector("summary");
  const panel = details.querySelector(".call-options");
  const status = panel.querySelector('[role="status"]');

  const links = panel.querySelector(".call-links");
  const retry = panel.querySelector(".call-retry");
  const close = panel.querySelector(".call-close");
  close.hidden = false;
  close.onclick = () => {
    details.open = false;
    trigger.focus();
  };

  let loaded = false;
  let loading = false;
  async function load() {
    if (!details.open || loaded || loading) return;
    loading = true;
    retry.hidden = true;
    status.textContent = "Loading contact options…";
    loaded = await loadContactOptions(links, status);
    retry.hidden = loaded;
    loading = false;
  }
  details.addEventListener("toggle", load);
  retry.onclick = async () => {
    close.focus();
    await load();
    if (details.open && !loaded) retry.focus();
  };
  document.addEventListener("click", (event) => {
    if (details.open && !details.contains(event.target)) details.open = false;
  });
  details.addEventListener("keydown", (event) => {
    if (event.key !== "Escape" || !details.open) return;
    event.preventDefault();
    close.click();
  });
}

showWorkshopContact();

export function signOutCustomer(destination = "/customer") {
  sessionStorage.removeItem(tokenKey);
  sessionStorage.removeItem("fixhub.checkout-order");
  location.replace(destination);
}
