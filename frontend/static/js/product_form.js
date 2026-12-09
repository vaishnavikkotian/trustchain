const call = (path, opts = {}) => api("/manufacturer" + path, { role: "manufacturer", ...opts });
if (guard("manufacturer")) {
  const form = $("#product-form");
  $("#mfg").max = new Date().toLocaleDateString("en-CA");
  call("/overview").then(d => $("#category").insertAdjacentHTML("beforeend", d.categories.map(c => `<option>${esc(c)}</option>`).join("")))
    .catch(e => toast(e.message, "danger"));
  onSubmit(form, async data => {
    const { name, category, description, batch_no, mfg_date, expiry_date } = data;
    const quantity = Number(data.quantity);
    if (expiry_date && expiry_date <= mfg_date) throw new Error("Expiry date must be after the manufacturing date.");
    if (!await confirmDialog(`Register "${name}" and anchor ${quantity} unit(s)? Registered data cannot be edited.`)) return;
    const product = await call("/products", { method: "POST", body: { name, category, description } });
    const batch = await call("/batches", { method: "POST", body: { product_id: product.id, batch_no, mfg_date, expiry_date } });
    await call(`/batches/${batch.id}/units`, { method: "POST", body: { quantity } });
    location.href = `/manufacturer/qr?batch=${batch.id}`;
  });
}
