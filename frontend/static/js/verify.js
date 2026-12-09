/* Camera, image upload and manual entry. Decoding happens in the browser; the verdict comes from the server. */
let stream = null;

function stopCamera() {
  stream?.getTracks().forEach(t => t.stop());
  stream = null;
  $("#camera-box").classList.add("d-none");
  $("#camera-start").classList.remove("d-none");
}

function decode(source, width, height) {
  const scale = Math.min(1, 1200 / Math.max(width, height));
  const c = document.createElement("canvas");
  c.width = Math.round(width * scale); c.height = Math.round(height * scale);
  const ctx = c.getContext("2d", { willReadFrequently: true });
  ctx.drawImage(source, 0, 0, c.width, c.height);
  return jsQR(ctx.getImageData(0, 0, c.width, c.height).data, c.width, c.height)?.data;
}

function location_() {
  const data = {};
  const city = $("#city").value.trim();
  if (city) data.city = city;
  if (!$("#share").checked || !navigator.geolocation) return Promise.resolve(data);
  return new Promise(resolve => navigator.geolocation.getCurrentPosition(
    p => resolve({ ...data, latitude: p.coords.latitude, longitude: p.coords.longitude }),
    () => resolve(data), { timeout: 5000 }));
}

async function submit(value) {
  $("#working").classList.remove("d-none");
  try {
    const result = await api("/verify", { method: "POST", role: "customer", body: { value, ...await location_() } });
    sessionStorage.setItem("tc_result", JSON.stringify(result));
    location.href = "/result";
  } finally { $("#working").classList.add("d-none"); }
}

$("#camera-start").onclick = e => busy(e.currentTarget, async () => {
  if (!navigator.mediaDevices?.getUserMedia) throw new Error("Live camera needs http://localhost or HTTPS. Use image upload instead.");
  try { stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: "environment" } }); }
  catch { throw new Error("Camera unavailable or permission denied. Use image upload instead."); }
  const video = $("#video");
  video.srcObject = stream;
  await video.play();
  $("#camera-box").classList.remove("d-none");
  $("#camera-start").classList.add("d-none");
  const tick = () => {
    if (!stream) return;
    const found = video.videoWidth && decode(video, video.videoWidth, video.videoHeight);
    if (found) { stopCamera(); busy(null, () => submit(found)); }
    else setTimeout(tick, 250);
  };
  tick();
});
$("#camera-stop").onclick = stopCamera;

onSubmit($("#upload-form"), async () => {
  const file = $("#file").files[0];
  let image;
  try { image = await createImageBitmap(file); } catch { throw new Error("That file is not a readable image."); }
  const value = decode(image, image.width, image.height);
  if (!value) throw new Error("No QR code found in the image. Try a sharper, closer picture.");
  await submit(value);
});

onSubmit($("#manual-form"), data => submit(data.value));
