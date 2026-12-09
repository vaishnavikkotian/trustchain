const r = JSON.parse(sessionStorage.getItem("tc_result") || "null");
const box = $("#result");
if (!r) {
  box.innerHTML = '<div class="panel text-center">No verification yet. <a href="/verify">Verify a product</a>.</div>';
} else {
  const view = {
    VERIFIED: ["ok", "bi-patch-check-fill", "GENUINE / VERIFIED"],
    DUPLICATE: ["warn", "bi-exclamation-triangle-fill", "DUPLICATE ALERT"],
    TAMPERED: ["bad", "bi-x-octagon-fill", "TAMPERED / INVALID"],
  }[r.status];
  const check = (label, v) => `<li class="d-flex justify-content-between py-1"><span>${label}</span>${v === null ? tag("Not checked", "info") : v ? tag("Passed", "ok") : tag("Failed", "bad")}</li>`;
  const p = r.product;
  box.innerHTML = `
    <div class="panel verdict ${view[0]} mb-3 fade-in" role="status">
      <i class="bi ${view[1]} accent bi-big"></i>
      <h1 class="h2 accent fw-bold mt-2">${view[2]}</h1>
      <p class="mb-2">${esc(r.message)}</p>
      ${r.status === "TAMPERED" ? '<p class="fw-bold mb-0">Security warning: do not treat this product as genuine. Do not use it; report it to the seller or manufacturer.</p>' : ""}
      ${r.status === "DUPLICATE" ? `<p class="fw-bold mb-0">Scan count: ${r.total_scans}. This product requires further inspection.</p>` : ""}
      <p class="text-muted small mb-0 mt-2">Checked ${when(r.scanned_at)}</p>
    </div>
    <div class="row g-3">
      <div class="col-md-6"><div class="panel h-100"><h2 class="h6">Security checks</h2><ul class="list-unstyled mb-2">
        ${check("QR digital signature", r.checks.signature)}${check("Blockchain record found", r.checks.ledger)}${check("SHA-256 hash match", r.checks.hash)}</ul>
        <p class="text-muted small mb-0">${esc(r.ledger_label)}</p></div></div>
      ${p ? `<div class="col-md-6"><div class="panel h-100"><h2 class="h6">Product</h2><dl class="facts">
        ${[["Product name", p.name], ["Manufacturer", p.manufacturer], ["Category", p.category], ["Product ID", p.product_uid], ["Unit serial", p.serial_no],
           ["Batch number", p.batch_no], ["Manufactured", p.mfg_date], ["Expiry", p.expiry_date], ["Previous scans", r.previous_scans],
           ...(r.first_scan ? [["First verified", `${when(r.first_scan.scanned_at)}${r.first_scan.city ? ", " + r.first_scan.city : ""}`]] : [])]
          .map(([k, v]) => `<dt>${k}</dt><dd>${esc(v)}</dd>`).join("")}</dl></div></div>
      <div class="col-12"><div class="panel"><h2 class="h6">Blockchain evidence</h2><dl class="facts mono">
        <dt>Computed SHA-256</dt><dd>${esc(r.computed_sha256)}</dd><dt>Ledger SHA-256</dt><dd>${esc(r.ledger_record.sha256)}</dd>
        <dt>Transaction</dt><dd>${esc(r.ledger_record.tx_ref)}</dd><dt>Block</dt><dd>${esc(r.ledger_record.block_number)}</dd>
        <dt>Anchored</dt><dd>${when(r.ledger_record.timestamp)}</dd></dl></div></div>`
      : '<div class="col-md-6"><div class="panel h-100"><h2 class="h6">Product details withheld</h2><p class="text-muted mb-0">Details are not shown because they could not be authenticated.</p></div></div>'}
    </div>`;
}
