const form = document.getElementById("registration-form");
const password = form.elements.password;
const eye = document.getElementById("registration-eye");
const notice = document.getElementById("registration-notice");
const loading = document.getElementById("registration-loading");

function showPassword(show) {
  password.type = show ? "text" : "password";
  eye.setAttribute("aria-pressed", String(show));
  eye.setAttribute("aria-label", show ? "Hide password" : "Show password");
}

eye.onclick = () => showPassword(password.type === "password");

form.onsubmit = async (event) => {
  event.preventDefault();
  if (form.hidden) return;
  const data = Object.fromEntries(new FormData(form));
  form.hidden = notice.hidden = true;
  loading.hidden = false;
  try {
    const response = await fetch("/api/auth/register-admin", {
      method: "POST",
      credentials: "same-origin",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(data),
    });
    if (!response.ok) {
      const result = await response.json().catch(() => ({}));
      throw new Error(response.status === 401 || response.status === 404
        ? "Owner access is unavailable. Reopen /regAdmin and authenticate again."
        : typeof result.detail === "string" ? result.detail
          : result.detail?.[0]?.msg?.replace(/^Value error, /, "") || "Check the registration fields and try again.");
    }
    form.reset();
    showPassword(false);
    notice.className = "alert alert-success";
    notice.textContent = "Workshop admin account created.";
    const login = document.getElementById("registration-login");
    login.hidden = false;
    login.focus();
  } catch (error) {
    notice.className = "alert alert-danger";
    notice.textContent = error.message;
    form.hidden = false;
    form.elements.username.focus();
  } finally {
    loading.hidden = true;
    notice.hidden = false;
  }
};
