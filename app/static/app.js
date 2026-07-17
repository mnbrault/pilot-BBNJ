"use strict";

const form = document.getElementById("sample-form");
const resultEl = document.getElementById("result");
const submitBtn = document.getElementById("submit-btn");
const statsLink = document.getElementById("stats-link");
const statsEl = document.getElementById("stats");
const gateEl = document.getElementById("gate");
const gateForm = document.getElementById("gate-form");
const gateToken = document.getElementById("gate-token");
const gateError = document.getElementById("gate-error");

// Auth gate — only appears if the server is running with an access token.
// Cookies are set by /api/login and sent automatically on later requests
// (fetch + QR <img>), so nothing else needs to carry the token.
function showGate() {
  gateEl.classList.remove("hidden");
  gateToken.focus();
}

gateForm.addEventListener("submit", async (e) => {
  e.preventDefault();
  gateError.classList.add("hidden");
  try {
    const r = await fetch("/api/login", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ token: gateToken.value }),
    });
    if (!r.ok) throw new Error("bad token");
    gateEl.classList.add("hidden");
    refreshStats();
  } catch (_) {
    gateError.classList.remove("hidden");
  }
});

// Try to grab the browser's geolocation as a *secondary* source. The server
// decides whether to use it (ALLOW_CLIENT_POSITION_FALLBACK). Never blocks.
function getClientPosition(timeoutMs = 4000) {
  return new Promise((resolve) => {
    if (!("geolocation" in navigator)) return resolve(null);
    navigator.geolocation.getCurrentPosition(
      (pos) => resolve({ lat: pos.coords.latitude, lon: pos.coords.longitude }),
      () => resolve(null),
      { enableHighAccuracy: true, timeout: timeoutMs, maximumAge: 0 }
    );
  });
}

form.addEventListener("submit", async (e) => {
  e.preventDefault();
  submitBtn.disabled = true;
  submitBtn.textContent = "Enregistrement…";

  const fd = new FormData(form);
  const client = await getClientPosition();

  const payload = {
    sample_type: (fd.get("sample_type") || "").trim(),
    depth_m: fd.get("depth_m") ? Number(fd.get("depth_m")) : null,
    notes: (fd.get("notes") || "").trim(),
    client_lat: client ? client.lat : null,
    client_lon: client ? client.lon : null,
  };

  try {
    const resp = await fetch("/api/samples", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    if (resp.status === 401) { showGate(); throw new Error("accès protégé"); }
    if (!resp.ok) throw new Error("HTTP " + resp.status);
    const data = await resp.json();
    showResult(data);
    form.reset();
  } catch (err) {
    resultEl.classList.remove("hidden", "ok");
    resultEl.classList.add("err");
    resultEl.innerHTML = `<strong>Échec de l'enregistrement.</strong><br>` +
      `Réessayez. (${err.message})`;
  } finally {
    submitBtn.disabled = false;
    submitBtn.textContent = "Enregistrer l'échantillon";
  }
});

function fmtCoord(v) {
  return v === null || v === undefined ? "—" : Number(v).toFixed(5);
}

function showResult(d) {
  const gps = d.gps_lat === null
    ? `<span class="warn">GPS indisponible (source : ${d.position_source})</span>`
    : `${fmtCoord(d.gps_lat)}, ${fmtCoord(d.gps_lon)} <span class="muted">(${d.position_source})</span>`;
  resultEl.classList.remove("hidden", "err");
  resultEl.classList.add("ok");
  resultEl.innerHTML = `
    <strong>✓ Échantillon enregistré</strong>
    <img class="qr" src="${d.qr_url}" alt="QR ${d.uuid}" />
    <dl>
      <dt>UUID</dt><dd class="mono">${d.uuid}</dd>
      <dt>Empreinte</dt><dd class="mono short">${d.cert_hash}</dd>
      <dt>Position</dt><dd>${gps}</dd>
      <dt>Horodatage</dt><dd class="mono">${d.timestamp_utc}</dd>
      <dt>Sync</dt><dd>${d.sync_status}</dd>
    </dl>`;
  refreshStats();
}

async function refreshStats() {
  try {
    const r = await fetch("/api/stats");
    if (r.status === 401) { showGate(); return; }
    const s = await r.json();
    const c = s.counts;
    statsEl.innerHTML =
      `<span>Total : <b>${c.total}</b></span>` +
      `<span>En attente : <b>${c.pending}</b></span>` +
      `<span>Synchronisés : <b>${c.synced}</b></span>` +
      (c.error ? `<span class="warn">Erreurs : <b>${c.error}</b></span>` : "");
  } catch (_) {
    statsEl.textContent = "Suivi indisponible.";
  }
}

statsLink.addEventListener("click", (e) => {
  e.preventDefault();
  refreshStats();
});

refreshStats();
