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
  for (const group of groups) {
    const tab = document.createElement("a");
    tab.href = group.querySelector("a").href;
    tab.textContent = group.getAttribute("aria-label");
    if (group === currentGroup) tab.setAttribute("aria-current", "true");
    tabs.append(tab);
  }
  document.body.append(tabs);
}

const workspaceNav = document.querySelector(".rail .workspace-navigation > nav");
if (workspaceNav) addMobileNavigation(workspaceNav);
