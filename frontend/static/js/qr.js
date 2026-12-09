const call = (path, opts = {}) => api("/manufacturer" + path, { role: "manufacturer", ...opts });

async function load() {
  const query = new URLSearchParams(location.search);
  const batch = Number(query.get("batch")) || 0, unit = Number(query.get("unit")) || 0;
  const box = $("#codes");
  box.innerHTML = spinner;
  let units = await call("/units" + (batch ? `?batch_id=${batch}` : ""));
  if (unit) units = units.filter(u => u.id === unit);
  const shown = units.slice(0, 100);
  box.innerHTML = shown.length ? shown.map(u => `<div class="col-sm-6 col-lg-3"><div class="panel qr-card text-center h-100">
      <img data-img="${u.id}" alt="QR code for ${esc(u.serial_no)}">
      <div class="fw-semibold mt-2">${esc(u.product)}</div><div class="mono">${esc(u.serial_no)}</div>
      <div class="mono mt-1">${esc(u.manual_code)}</div>
      <div class="d-flex gap-2 justify-content-center mt-2 no-print">
        <button class="btn btn-teal btn-sm" data-dl="${u.id}" data-name="${esc(u.serial_no)}"><i class="bi bi-download"></i> PNG</button>
        <button class="btn btn-ghost btn-sm" data-info="${u.id}">Details</button></div></div></div>`).join("")
    : '<p class="text-muted">No units yet. Anchor units from the Batches tab.</p>';

  for (const u of shown) {
    const blob = await call(`/units/${u.id}/qr.png`, { blob: true });
    $(`[data-img="${u.id}"]`).src = URL.createObjectURL(blob);
  }
  $$("[data-dl]").forEach(b => b.onclick = () => busy(b, async () => download(await call(`/units/${b.dataset.dl}/qr.png`, { blob: true }), b.dataset.name + ".png")));
  $$("[data-info]").forEach(b => b.onclick = () => busy(b, async () => {
    const d = await call(`/units/${b.dataset.info}`);
    $("#details").innerHTML = panel(`Unit ${esc(d.serial_no)}`, `<dl class="facts mono">
      <dt>Canonical payload</dt><dd>${esc(JSON.stringify(d.canonical_payload))}</dd><dt>SHA-256</dt><dd>${esc(d.sha256)}</dd>
      <dt>Signed QR token</dt><dd>${esc(d.token)}</dd><dt>Ledger record</dt><dd>${esc(JSON.stringify(d.ledger_record))}</dd></dl>`);
    $("#details").scrollIntoView({ behavior: "smooth" });
  }));
  const zip = $("#zip");
  zip.classList.toggle("d-none", !batch || !shown.length);
  zip.onclick = () => busy(zip, async () => download(await call(`/batches/${batch}/qr.zip`, { blob: true }), `batch-${batch}-qr.zip`));
  $("#print").onclick = () => window.print();
}

if (guard("manufacturer")) busy(null, load);
