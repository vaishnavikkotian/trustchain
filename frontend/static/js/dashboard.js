/* Tabs, stat cards, charts and hotspot map shared by both dashboards. */
let charts = [], maps = [];

function startDashboard(views) {
  const show = async () => {
    const name = views[location.hash.slice(1)] ? location.hash.slice(1) : Object.keys(views)[0];
    $$("[data-view]").forEach(b => b.classList.toggle("active", b.dataset.view === name));
    charts.forEach(c => c.destroy()); charts = [];
    maps.forEach(m => m.remove()); maps = [];
    const box = $("#view");
    box.innerHTML = spinner;
    try { await views[name](box); }
    catch (e) { box.innerHTML = `<div class="alert alert-danger">${esc(e.message)}</div>`; }
  };
  $$("[data-view]").forEach(b => b.onclick = () => location.hash === "#" + b.dataset.view ? show() : location.hash = b.dataset.view);
  window.addEventListener("hashchange", show);
  show();
  return show;
}

const stats = items => `<div class="row g-3 mb-3">${items.map(([label, value, tone]) =>
  `<div class="col-6 col-md-4 col-xl-3"><div class="panel stat lift h-100"><span class="text-muted">${label}</span><b class="${tone || ""}">${value}</b></div></div>`).join("")}</div>`;

const chartPanel = (id, title, wide) => `<div class="${wide ? "col-12" : "col-lg-6"}"><div class="panel h-100"><h2 class="h6">${title}</h2><div class="chart-box"><canvas id="${id}"></canvas></div></div></div>`;

function draw(id, type, labels, datasets, opts = {}) {
  Chart.defaults.color = "#a8b4c8"; Chart.defaults.borderColor = "#253452";
  charts.push(new Chart($("#" + id), { type, data: { labels, datasets }, options: { maintainAspectRatio: false, ...opts } }));
}

function chartsHtml(data) {
  return `<div class="row g-3 mb-3">${chartPanel("c-daily", "Daily verification activity (14 days, UTC)", true)}
    ${chartPanel("c-split", "Scan outcomes")}${chartPanel("c-top", "Most frequently scanned products")}
    ${chartPanel("c-mfr", "Manufacturer activity (units registered)", true)}</div>`;
}

function drawCharts(data) {
  const colors = { VERIFIED: "#22c55e", DUPLICATE: "#f59e0b", TAMPERED: "#ef4444" };
  draw("c-daily", "bar", data.daily.map(d => d.date.slice(5)), Object.keys(colors).map(k => ({ label: k, data: data.daily.map(d => d[k]), backgroundColor: colors[k] })),
    { scales: { x: { stacked: true }, y: { stacked: true, ticks: { precision: 0 } } } });
  const t = data.totals;
  draw("c-split", "doughnut", Object.keys(colors), [{ data: [t.verified, t.duplicates, t.tampered], backgroundColor: Object.values(colors), borderWidth: 0 }]);
  const bar = (id, rows) => draw(id, "bar", rows.map(r => r.label), [{ data: rows.map(r => r.value), backgroundColor: "#2dd4bf" }],
    { indexAxis: "y", plugins: { legend: { display: false } }, scales: { x: { ticks: { precision: 0 } } } });
  bar("c-top", data.top_products); bar("c-mfr", data.manufacturer_activity);
}

function hotspotView(box, data) {
  box.innerHTML = panel("Counterfeit hotspots", `<div id="map" class="map mb-3"></div>
    <p class="text-muted small">Places with duplicate or tampered scans, from locations that customers chose to share. Locations are self-reported and can be wrong. Map tiles need internet.</p>
    ${table(["Area", "Incidents", "Approx. position"], data.hotspots.map(h => [esc(h.city || "Unnamed area"), h.incidents,
      h.latitude == null ? "—" : `${h.latitude.toFixed(2)}, ${h.longitude.toFixed(2)}`]), "No suspicious scans with a location yet.")}`);
  const map = L.map("map").setView([17, 78], 5);
  maps.push(map);
  L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", { attribution: "© OpenStreetMap contributors", referrerPolicy: "strict-origin-when-cross-origin" }).addTo(map);
  const points = data.hotspots.filter(h => h.latitude != null);
  if (points.length) map.fitBounds(points.map(h => [h.latitude, h.longitude]), { padding: [40, 40], maxZoom: 7 });
  points.forEach(h =>
    L.circleMarker([h.latitude, h.longitude], { radius: 8 + 3 * Math.min(h.incidents, 8), color: "#ef4444", fillOpacity: .5 })
      .addTo(map).bindPopup(`${esc(h.city || "Area")}: ${h.incidents} incident(s)`));
}

const scanTable = rows => table(["Time", "Result", "Product", "Serial", "City", "Method"],
  rows.map(s => [when(s.scanned_at), tag(s.result), esc(s.product), `<span class="mono">${esc(s.serial_no)}</span>`, esc(s.city), esc(s.method)]), "No scans yet.");
