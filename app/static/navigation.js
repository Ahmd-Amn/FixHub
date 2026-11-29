export function addMobileNavigation(nav) {
  const groups = [...nav.querySelectorAll(".nav-group")];
  const currentPath = location.pathname === "/admin" ? "/admin/overview"
    : location.pathname === "/workspace" ? "/customer/bookings" : location.pathname;
  const currentGroup = groups.find((group) => [...group.querySelectorAll("a")].some((link) =>
    currentPath === link.pathname || currentPath.startsWith(link.pathname + "/"))) ?? groups[0];
  currentGroup.dataset.mobileActive = "";

  const tabs = document.createElement("nav");
  tabs.className = "mobile-group-nav";
  tabs.setAttribute("aria-label", nav.getAttribute("aria-label") + " groups");
  if (nav.closest(".customer-workspace, .customer-home")) {
    tabs.classList.add("customer-mobile-nav");
    tabs.setAttribute("aria-label", "Customer quick links");
    const destinations = [
      ["Home", "dashboard", "M3 10l9-7 9 7v10H3z M9 20v-6h6v6", ["bookings", "repairs"]],
      ["Shop", "spare-parts", "M4 9h16l-1 12H5z M8 9V7a4 4 0 0 1 8 0v2", []],
      ["Cart", "cart", "M2 3h3l3 12h11l2-8H6 M9 20h.01 M18 20h.01", []],
      ["Orders", "orders", "M6 3h12v18l-3-2-3 2-3-2-3 2z M9 8h6 M9 12h6", ["payments"]],
      ["Account", "profile", "M20 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2 M16 7a4 4 0 1 1-8 0 4 4 0 0 1 8 0", []],
    ];
    for (const [label, page, icon, related] of destinations) {
      const path = `/customer/${page}`;
      const tab = document.createElement("a");
      tab.href = path;
      tab.innerHTML = `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="${icon}"/></svg>${label}`;
      if (currentPath === path) tab.setAttribute("aria-current", "page");
      else if (related.some((section) => currentPath === `/customer/${section}`) || (page === "dashboard" && currentPath === "/customer")) {
        tab.setAttribute("aria-current", "true");
      }
      nav.querySelector(`a[href="${path}"]`).dataset.mobileDestination = "";
      tabs.append(tab);
    }
    nav.dataset.mobileQuickLinks = "";
    if (["/customer/spare-parts", "/customer/cart"].includes(currentPath)) nav.dataset.mobileNoContext = "";
  } else {
    for (const group of groups) {
      const tab = document.createElement("a");
      tab.href = group.querySelector("a").href;
      tab.textContent = group.getAttribute("aria-label");
      if (group === currentGroup) tab.setAttribute("aria-current", "true");
      tabs.append(tab);
    }
  }
  document.body.append(tabs);
}

const workspaceNav = document.querySelector(".rail .workspace-navigation > nav");
if (workspaceNav) addMobileNavigation(workspaceNav);
