const role = "manufacturer";
const call = (path, opts = {}) => api("/manufacturer" + path, { role, ...opts });

if (guard(role)) {
  const refresh = startDashboard({
    overview: async box => {
      const d = await call("/overview"), t = d.totals;
      $("#who").textContent = `${d.company.company_name} · ${d.company.ref_code}`;
      box.innerHTML = stats([["Products", t.products], ["Batches", t.batches], ["Units", t.units], ["Total scans", t.scans],
        ["Verified scans", t.verified, "tag-ok"], ["Duplicate alerts", t.duplicates, "tag-warn"], ["Tampered scans", t.tampered, "tag-bad"], ["Tampered units", t.tampered_units, "tag-bad"]]) + chartsHtml(d);
      drawCharts(d);
    },
    products: async box => {
      const rows = await call("/products");
      box.innerHTML = panel("Registered products", table(["Product ID", "Name", "Category", "Batches", "Units"],
        rows.map(p => [`<span class="mono">${esc(p.product_uid)}</span>`, esc(p.name), esc(p.category), p.batches, p.units])),
        '<a class="btn btn-teal btn-sm" href="/manufacturer/new-product"><i class="bi bi-plus-lg"></i> Register product</a>');
    },
    batches: async box => {
      const [rows, products] = await Promise.all([call("/batches"), call("/products")]);
      const today = new Date().toLocaleDateString("en-CA");
      box.innerHTML = panel("Create batch", `<form id="batch-form" class="row g-2" novalidate>
          <div class="col-md-4"><label class="form-label" for="b-p">Product</label><select class="form-select" id="b-p" name="product_id" required><option value="">Choose…</option>${products.map(p => `<option value="${p.id}">${esc(p.name)}</option>`).join("")}</select></div>
          <div class="col-md-2"><label class="form-label" for="b-n">Batch number</label><input class="form-control" id="b-n" name="batch_no" required minlength="2" maxlength="40"></div>
          <div class="col-md-2"><label class="form-label" for="b-m">Mfg date</label><input class="form-control" id="b-m" type="date" name="mfg_date" max="${today}" required></div>
          <div class="col-md-2"><label class="form-label" for="b-e">Expiry (optional)</label><input class="form-control" id="b-e" type="date" name="expiry_date"></div>
          <div class="col-md-2 d-flex align-items-end"><button class="btn btn-teal w-100">Create</button></div></form>`)
        + panel("Batch details", table(["Batch", "Product", "Mfg date", "Expiry", "Units", "Generate units", "QR codes"],
          rows.map(b => [esc(b.batch_no), esc(b.product), esc(b.mfg_date), esc(b.expiry_date), b.units,
            `<div class="input-group input-group-sm" style="min-width:150px"><input type="number" class="form-control" min="1" max="100" value="5" aria-label="Quantity" id="q-${b.id}"><button class="btn btn-teal" data-gen="${b.id}">Anchor</button></div>`,
            `<a class="btn btn-ghost btn-sm" href="/manufacturer/qr?batch=${b.id}">View</a>`])));
      onSubmit($("#batch-form"), async data => {
        data.product_id = Number(data.product_id);
        toast((await call("/batches", { method: "POST", body: data })).message);
        refresh();
      });
      $$("[data-gen]", box).forEach(btn => btn.onclick = async () => {
        const quantity = Number($("#q-" + btn.dataset.gen).value);
        if (!Number.isInteger(quantity) || quantity < 1 || quantity > 100) return toast("Quantity must be 1 to 100.", "danger");
        if (!await confirmDialog(`Create ${quantity} unit(s) and anchor their hashes? Ledger records cannot be edited or removed.`)) return;
        busy(btn, async () => {
          toast((await call(`/batches/${btn.dataset.gen}/units`, { method: "POST", body: { quantity } })).message);
          location.href = `/manufacturer/qr?batch=${btn.dataset.gen}`;
        });
      });
    },
    units: async box => {
      const rows = await call("/units");
      box.innerHTML = panel("Units and QR details", table(["Serial", "Product", "Batch", "SHA-256", "Transaction", "Block", "Scans", ""],
        rows.map(u => [`<span class="mono">${esc(u.serial_no)}</span>`, esc(u.product), esc(u.batch_no), short(u.sha256), short(u.tx_ref), u.block_number, u.scans,
          `<a class="btn btn-ghost btn-sm" href="/manufacturer/qr?unit=${u.id}">QR</a>`])));
    },
    scans: async box => box.innerHTML = panel("Verification history", scanTable(await call("/scans"))),
    hotspots: async box => hotspotView(box, await call("/overview")),
  });
}
