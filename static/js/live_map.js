/* Admin Live Rider Map using Leaflet + OpenStreetMap */
document.addEventListener("DOMContentLoaded", () => {
  const mapEl = document.getElementById("rf-live-map");
  if (!mapEl || typeof L === "undefined") return;

  const map = L.map(mapEl).setView([20.5937, 78.9629], 5);
  L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
    maxZoom: 19,
    attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
  }).addTo(map);

  const markers = new Map();
  let firstFit = true;

  async function refreshLiveRiders() {
    try {
      const data = await window.RoadFerry.apiFetch("/api/v1/tracking/live/");
      const activeIds = new Set();
      const bounds = [];
      const listEl = document.getElementById("rf-live-riders-list");
      const countEl = document.getElementById("rf-online-count");
      if (countEl) countEl.textContent = data.count;

      const itemsHtml = [];
      for (const r of data.riders) {
        activeIds.add(r.session_id);
        const staleBadge = r.is_stale
          ? '<span class="rf-badge rf-badge-warning">Stale GPS</span>'
          : '<span class="rf-badge rf-badge-success">Live</span>';
        const coordsText =
          r.latitude !== null && r.longitude !== null
            ? `${r.latitude.toFixed(4)}, ${r.longitude.toFixed(4)}`
            : "Waiting for GPS lock";

        itemsHtml.push(`
          <div class="p-3 border-bottom d-flex justify-content-between align-items-start gap-2">
            <div>
              <div class="fw-semibold">${window.RoadFerry.escapeHtml(r.rider_name)}</div>
              <div class="small text-muted">${window.RoadFerry.escapeHtml(r.employee_code || "Rider")} · ${window.RoadFerry.escapeHtml(r.vehicle_number || "No vehicle")}</div>
              <div class="small text-muted tabular-nums mt-1">${coordsText} · ${r.total_distance_km} km</div>
            </div>
            <div class="text-end">
              ${staleBadge}
              <div class="mt-2">
                <a class="btn btn-sm btn-outline-secondary" href="/tracking/sessions/${r.session_id}/">Route</a>
              </div>
            </div>
          </div>
        `);

        if (r.latitude !== null && r.longitude !== null) {
          bounds.push([r.latitude, r.longitude]);
          const popupHtml = `
            <strong>${window.RoadFerry.escapeHtml(r.rider_name)}</strong><br/>
            ${window.RoadFerry.escapeHtml(r.rider_phone)}<br/>
            Distance: ${r.total_distance_km} km<br/>
            Accuracy: ±${Math.round(r.accuracy_m || 0)}m<br/>
            <a href="/tracking/sessions/${r.session_id}/">View route history</a>
          `;
          if (markers.has(r.session_id)) {
            const m = markers.get(r.session_id);
            m.setLatLng([r.latitude, r.longitude]).setPopupContent(popupHtml);
          } else {
            const color = r.is_stale ? "#d97706" : "#0d9488";
            const m = L.circleMarker([r.latitude, r.longitude], {
              radius: 9,
              fillColor: color,
              color: "#ffffff",
              weight: 2.5,
              opacity: 1,
              fillOpacity: 0.95,
            })
              .bindPopup(popupHtml)
              .addTo(map);
            markers.set(r.session_id, m);
          }
        }
      }

      // Remove offline rider markers
      for (const [sid, marker] of markers.entries()) {
        if (!activeIds.has(sid)) {
          map.removeLayer(marker);
          markers.delete(sid);
        }
      }

      if (listEl) {
        listEl.innerHTML =
          itemsHtml.join("") ||
          '<div class="rf-empty"><i class="bi bi-broadcast"></i><div>No riders are currently online.</div></div>';
      }

      if (firstFit && bounds.length) {
        map.fitBounds(bounds, { padding: [40, 40], maxZoom: 14 });
        firstFit = false;
      }

      const updatedEl = document.getElementById("rf-map-updated");
      if (updatedEl) updatedEl.textContent = `Updated ${new Date().toLocaleTimeString()}`;
    } catch (err) {
      window.RoadFerry.showToast(`Live map refresh failed: ${err.message}`, "danger");
    }
  }

  refreshLiveRiders();
  const refreshBtn = document.getElementById("rf-refresh-map");
  if (refreshBtn) refreshBtn.addEventListener("click", refreshLiveRiders);
  setInterval(refreshLiveRiders, 15000);
});
