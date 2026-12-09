const role = "admin";
const call = (path, opts = {}) => api("/admin" + path, { role, ...opts });
const integrity = (i, name) => i.valid ? tag(`${name} integrity: OK`, "ok") : tag(`${name} BROKEN at #${i.broken_at}`, "bad");
const action = (label, path, extra = "", question = `${label}?`, tone = "btn-ghost") =>
  `<button class="btn ${tone} btn-sm me-1" data-post="${path}" data-body='${extra}' data-ask="${esc(question)}">${label}</button>`;

if (guard(role)) {
  let refresh;
  const wire = box => $$("[data-post]", box).forEach(b => b.onclick = async () => {
    if (!await confirmDialog(b.dataset.ask)) return;
    busy(b, async () => {
      const res = await call(b.dataset.post, { method: "POST", body: b.dataset.body ? JSON.parse(b.dataset.body) : undefined });
      toast(res.message);
      refresh();
    });
  });

  refresh = startDashboard({
    overview: async box => {
      const d = await call("/overview"), t = d.totals, a = d.admin;
      box.innerHTML = stats([["Manufacturers", a.manufacturers], ["Pending approval", a.pending, "tag-warn"], ["Products registered", t.products], ["Units", t.units],
        ["Verified scans", t.verified, "tag-ok"], ["Duplicate alerts", t.duplicates, "tag-warn"], ["Tampered scans", t.tampered, "tag-bad"], ["Tampered units", t.tampered_units, "tag-bad"],
        ["Open alerts", a.open_alerts, "tag-warn"], ["Failed logins", a.failed_logins]]) + chartsHtml(d);
      drawCharts(d);
    },
    manufacturers: async box => {
      const rows = await call("/manufacturers");
      box.innerHTML = panel("Manufacturers", table(["Company", "Ref", "Licence", "City", "Contact", "Products", "Status", "Review"],
        rows.map(m => [esc(m.company_name), esc(m.ref_code), esc(m.license_no), esc(m.city), `${esc(m.contact)}<br><span class="text-muted">${esc(m.email)}</span>`, m.products, tag(m.status),
          (m.status !== "approved" ? action("Approve", `/manufacturers/${m.id}/review`, '{"decision":"approved"}', `Approve ${m.company_name}?`, "btn-teal") : "")
          + (m.status !== "rejected" ? action("Reject", `/manufacturers/${m.id}/review`, '{"decision":"rejected"}', `Reject ${m.company_name}? They will lose access.`) : "")])));
      wire(box);
    },
    users: async box => {
      const rows = await call("/users");
      box.innerHTML = panel("User accounts", table(["Name", "Email", "Role", "State", "Actions"],
        rows.map(u => [esc(u.name) + (u.is_demo ? " " + tag("DEMO", "info") : ""), esc(u.email), esc(u.role),
          u.locked ? tag("Locked", "warn") : u.is_active ? tag("Active", "ok") : tag("Disabled", "bad"),
          (u.is_active ? action("Disable", `/users/${u.id}/disable`, "", `Disable ${u.email}?`) : action("Enable", `/users/${u.id}/enable`, "", `Enable ${u.email}?`, "btn-teal"))
          + (u.locked ? action("Unlock", `/users/${u.id}/unlock`, "", `Unlock ${u.email}?`) : "")])));
      wire(box);
    },
    products: async box => {
      const rows = await call("/products");
      box.innerHTML = panel("Registered products", table(["Product ID", "Name", "Category", "Manufacturer", "Batches", "Units"],
        rows.map(p => [`<span class="mono">${esc(p.product_uid)}</span>`, esc(p.name), esc(p.category), esc(p.manufacturer), p.batches, p.units])));
    },
    ledger: async box => {
      const d = await call("/ledger");
      box.innerHTML = panel("Blockchain transactions", `<p class="text-muted">${esc(d.label)}</p>` + table(["Block", "Unit serial", "Product ID", "Manufacturer", "SHA-256", "Transaction", "Time"],
        d.records.map(r => [r.block_number, `<span class="mono">${esc(r.serial_no)}</span>`, esc(r.product_uid), esc(r.manufacturer_ref), short(r.sha256), short(r.tx_ref), when(r.timestamp)])), integrity(d.integrity, "Chain"));
    },
    alerts: async box => {
      const rows = await call("/alerts");
      box.innerHTML = panel("Counterfeit and security alerts", table(["Type", "Message", "Count", "Last seen", "Status", ""],
        rows.map(a => [tag(a.type, a.type === "TAMPERED" ? "bad" : "warn"), esc(a.message), a.occurrences, when(a.updated_at), tag(a.status),
          a.status === "open" ? action("Resolve", `/alerts/${a.id}/resolve`, "", "Mark this alert as resolved?") : ""])));
      wire(box);
    },
    scans: async box => box.innerHTML = panel("All verification scans", scanTable(await call("/scans"))),
    hotspots: async box => hotspotView(box, await call("/overview")),
    logins: async box => {
      const rows = await call("/failed-logins");
      box.innerHTML = panel("Failed login attempts", table(["Time", "Email tried", "Detail", "IP"], rows.map(r => [when(r.created_at), esc(r.actor), esc(r.details), esc(r.ip)]), "No failed logins."));
    },
    audit: async box => {
      const d = await call("/audit");
      box.innerHTML = panel("Audit log (latest 500)", `<input class="form-control mb-3" id="filter" placeholder="Filter by actor, action or detail" aria-label="Filter audit log">` +
        table(["#", "Time", "Actor", "Action", "Details", "IP", "Entry hash"], d.entries.map(e => [e.id, when(e.created_at), esc(e.actor), esc(e.action), esc(e.details), esc(e.ip), short(e.entry_hash)])), integrity(d.integrity, "Log"));
      $("#filter").oninput = e => $$("tbody tr", box).forEach(tr => tr.hidden = !tr.textContent.toLowerCase().includes(e.target.value.toLowerCase()));
    },
  });
}
