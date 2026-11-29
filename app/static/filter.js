export function floatingFilter(label, form) {
  const details = document.createElement("details");
  details.className = "floating-filter";
  const trigger = document.createElement("summary");
  trigger.className = "btn btn-primary filter-trigger";
  trigger.setAttribute("aria-label", label);
  const popup = form.cloneNode(true);
  const fields = [...form.querySelectorAll("input, select")];
  const popupFields = [...popup.querySelectorAll("input, select")];
  if (!popup.querySelector("button")) {
    const done = document.createElement("button");
    done.className = "btn btn-primary";
    done.textContent = "Done";
    popup.append(done);
  }
  details.append(trigger, popup);

  function syncPopup() {
    fields.forEach((field, index) => { popupFields[index].value = field.value; });
  }
  form.addEventListener("input", syncPopup);
  popupFields.forEach((field, index) => {
    field.addEventListener("input", () => {
      fields[index].value = field.value;
      fields[index].dispatchEvent(new Event("input", { bubbles: true }));
    });
  });

  function close() {
    details.open = false;
    trigger.focus();
  }

  details.addEventListener("toggle", () => {
    if (!details.open) return;
    syncPopup();
    popup.querySelector('input[type="search"]').focus();
  });
  details.addEventListener("keydown", (event) => {
    if (event.key !== "Escape" || !details.open) return;
    event.preventDefault();
    close();
  });
  popup.addEventListener("submit", (event) => {
    event.preventDefault();
    form.requestSubmit();
    close();
  });
  return details;
}
