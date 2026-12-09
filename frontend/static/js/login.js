/* Login (all roles) and registration (manufacturer, customer). */
const form = $("#login-form");
const role = form.dataset.role;
const home = { admin: "/admin", manufacturer: "/manufacturer", customer: "/account" }[role];

onSubmit(form, async data => {
  session.set(role, await api("/auth/login", { method: "POST", body: { ...data, portal: role } }));
  if (role === "customer") location.reload(); else location.href = home;
});

const register = $("#register-form");
if (register) onSubmit(register, async data => {
  const res = await api("/auth/register", { method: "POST", body: { ...data, role } });
  toast(res.message);
  register.reset();
  register.classList.remove("was-validated");
});

if (role === "customer" && session.get(role)) {
  $("#auth-box").classList.add("d-none");
  $("#history-box").classList.remove("d-none");
  $$("[data-logout]").forEach(b => b.onclick = () => logout(role));
  api("/my/scans", { role }).then(rows => $("#history").innerHTML = scanTable(rows)).catch(e => toast(e.message, "danger"));
}
