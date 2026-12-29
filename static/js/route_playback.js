/* Historical Route Playback using Leaflet + OpenStreetMap */
document.addEventListener("DOMContentLoaded", async () => {
  const mapEl = document.getElementById("rf-playback-map");
  if (!mapEl || typeof L === "undefined") return;
  const sessionId = mapEl.dataset.sessionId;
  if (!sessionId) return;

  const map = L.map(mapEl).setView([20.5937, 78.9629], 5);
  L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
    maxZoom: 19,
    attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
  }).addTo(map);

  let points = [];
  let timer = null;
  let idx = 0;
  let replayMarker = null;

  const playBtn = document.getElementById("rf-playback-play");
  const pauseBtn = document.getElementById("rf-playback-pause");
  const slider = document.getElementById("rf-playback-slider");
  const timeLabel = document.getElementById("rf-playback-time");
  const metaLabel = document.getElementById("rf-playback-meta");

  function renderPoint(i) {
    if (!points.length) return;
    const p = points[i];
    if (!replayMarker) {
      replayMarker = L.circleMarker([p.lat, p.lng], {
        radius: 9,
        fillColor: "#2563eb",
        color: "#ffffff",
        weight: 3,
        fillOpacity: 1,
      }).addTo(map);
    } else {
      replayMarker.setLatLng([p.lat, p.lng]);
    }
    if (slider) slider.value = i;
    if (timeLabel) timeLabel.textContent = new Date(p.recorded_at).toLocaleString();
    if (metaLabel) metaLabel.textContent = `Point ${i + 1}/${points.length} · ±${Math.round(p.accuracy_m)}m`;
  }

  function stopPlayback() {
    if (timer) {
      clearInterval(timer);
      timer = null;
    }
  }

  try {
    const data = await window.RoadFerry.apiFetch(`/api/v1/tracking/sessions/${sessionId}/route/`);
    points = data.points || [];
    if (!points.length) {
      const emptyBanner = document.getElementById("rf-playback-empty");
      if (emptyBanner) emptyBanner.classList.remove("d-none");
      return;
    }

    const latLngs = points.map((p) => [p.lat, p.lng]);
    const poly = L.polyline(latLngs, { color: "#0d9488", weight: 4, opacity: 0.85 }).addTo(map);
    L.circleMarker(latLngs[0], { radius: 7, fillColor: "#16a34a", color: "#fff", weight: 2, fillOpacity: 1 })
      .bindPopup("Session Start")
      .addTo(map);
    L.circleMarker(latLngs[latLngs.length - 1], { radius: 7, fillColor: "#dc2626", color: "#fff", weight: 2, fillOpacity: 1 })
      .bindPopup("Session End / Latest")
      .addTo(map);
    map.fitBounds(poly.getBounds(), { padding: [35, 35], maxZoom: 15 });

    if (slider) {
      slider.max = Math.max(0, points.length - 1);
      slider.disabled = false;
      slider.addEventListener("input", () => {
        stopPlayback();
        idx = Number(slider.value);
        renderPoint(idx);
      });
    }
    renderPoint(0);

    if (playBtn) {
      playBtn.disabled = false;
      playBtn.addEventListener("click", () => {
        stopPlayback();
        if (idx >= points.length - 1) idx = 0;
        timer = setInterval(() => {
          renderPoint(idx);
          idx += 1;
          if (idx >= points.length) stopPlayback();
        }, 650);
      });
    }
    if (pauseBtn) {
      pauseBtn.disabled = false;
      pauseBtn.addEventListener("click", stopPlayback);
    }
  } catch (err) {
    window.RoadFerry.showToast(`Failed to load route history: ${err.message}`, "danger");
  }
});
