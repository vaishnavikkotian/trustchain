/* Shared helpers: API calls, sessions, messages, dialogs, tables. */
const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const esc = v => String(v ?? "—").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const when = iso => iso ? new Date(iso).toLocaleString() : "—";
const short = h => h ? `<span class="mono" title="${esc(h)}">${esc(h.slice(0, 14))}…</span>` : "—";
const TONE = { VERIFIED: "ok", DUPLICATE: "warn", TAMPERED: "bad", approved: "ok", pending: "warn", rejected: "bad", open: "warn", resolved: "ok" };
const tag = (v, tone) => `<span class="tag tag-${tone || TONE[v] || "info"}">${esc(v)}</span>`;

const session = {
  get: role => { try { return JSON.parse(sessionStorage.getItem("tc_" + role)); } catch { return null; } },
  set: (role, v) => sessionStorage.setItem("tc_" + role, JSON.stringify(v)),
  clear: role => sessionStorage.removeItem("tc_" + role),
};

async function api(path, { method = "GET", body, role, blob } = {}) {
  const headers = {};
  const s = role && session.get(role);
  if (s) headers.Authorization = "Bearer " + s.token;
  if (body) headers["Content-Type"] = "application/json";
  let res;
  try { res = await fetch("/api" + path, { method, headers, body: body && JSON.stringify(body) }); }
  catch { throw new Error("Cannot reach the server. Is run.py still running?"); }
  if (res.ok && blob) return res.blob();
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    if (res.status === 401 && s && !path.startsWith("/auth/login")) {
      session.clear(role);
      location.href = role === "customer" ? "/account" : `/${role}/login`;
    }
    throw new Error(data.error || "Request failed.");
  }
  return data;
}

function toast(message, tone = "success") {
  const box = $("#toasts"), el = document.createElement("div");
  el.className = `alert alert-${tone} shadow fade-in mb-2`;
  el.setAttribute("role", "status");
  el.textContent = message;
  box.append(el);
  setTimeout(() => el.remove(), 5000);
}

function confirmDialog(message) {
  return new Promise(resolve => {
    const el = $("#confirm"), modal = bootstrap.Modal.getOrCreateInstance(el);
    $("#confirm-text").textContent = message;
    let answer = false;
    $("#confirm-yes").onclick = () => { answer = true; modal.hide(); };
    el.addEventListener("hidden.bs.modal", () => resolve(answer), { once: true });
    modal.show();
  });
}

/* Run an async action with a spinner on its button; errors become messages. */
async function busy(button, action) {
  const html = button?.innerHTML;
  if (button) { button.disabled = true; button.innerHTML = '<span class="spinner-border spinner-border-sm"></span> Working…'; }
  try { return await action(); }
  catch (e) { toast(e.message, "danger"); }
  finally { if (button) { button.disabled = false; button.innerHTML = html; } }
}

/* Form submit with built-in HTML validation. Empty fields are omitted. */
function onSubmit(form, handler) {
  form.addEventListener("submit", e => {
    e.preventDefault();
    if (!form.checkValidity()) { form.classList.add("was-validated"); return; }
    const data = Object.fromEntries([...new FormData(form)].filter(([, v]) => v !== ""));
    busy(e.submitter, () => handler(data));
  });
}

const table = (heads, rows, empty = "Nothing to show yet.") => rows.length
  ? `<div class="table-responsive"><table class="table table-hover align-middle"><thead><tr>${heads.map(h => `<th>${h}</th>`).join("")}</tr></thead><tbody>${rows.map(r => `<tr>${r.map(c => `<td>${c}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`
  : `<p class="text-muted mb-0">${empty}</p>`;
const panel = (title, body, extra = "") => `<div class="panel mb-3 fade-in"><div class="d-flex justify-content-between gap-2 flex-wrap mb-3"><h2 class="h5 mb-0">${title}</h2>${extra}</div>${body}</div>`;
const spinner = '<div class="text-center py-5"><div class="spinner-border text-info" role="status"><span class="visually-hidden">Loading</span></div></div>';

function download(blob, name) {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob); a.download = name; a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
}

async function logout(role) {
  if (!await confirmDialog("Log out of TRUSTCHAIN?")) return;
  await api("/auth/logout", { method: "POST", role }).catch(() => {});
  session.clear(role);
  location.href = "/";
}

/* Redirect to login unless a session exists. The server enforces the real check. */
function guard(role) {
  if (!session.get(role)) { location.replace(`/${role}/login`); return false; }
  $$("[data-logout]").forEach(b => b.onclick = () => logout(role));
  return true;
}

document.addEventListener("DOMContentLoaded", () => {
  $$(".navbar .nav-link").forEach(a => { if (a.getAttribute("href") === location.pathname) a.classList.add("active"); });
});
