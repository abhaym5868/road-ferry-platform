/* Active-session-only GPS tracker for Road Ferry Riders.
 * - Never collects location outside an explicitly active online session.
 * - Requires explicit user consent before starting.
 * - Handles permission denial, stale coordinates, lost connectivity, and duplicate pings.
 * - Automatically clears queued pings and stops watchPosition on offline/logout.
 */
(function () {
  const QUEUE_KEY = "rf_pending_gps_pings";
  let watchId = null;
  let activeSessionId = null;
  let flushing = false;
  let lastSentAt = 0;
  const MIN_INTERVAL_MS = 8000;

  function loadQueue() {
    try {
      return JSON.parse(sessionStorage.getItem(QUEUE_KEY) || "[]");
    } catch (_e) {
      return [];
    }
  }

  function saveQueue(q) {
    try {
      sessionStorage.setItem(QUEUE_KEY, JSON.stringify(q.slice(-40)));
    } catch (_e) {
      // ignore storage quota errors
    }
  }

  function clearQueue() {
    sessionStorage.removeItem(QUEUE_KEY);
  }

  function setStatusText(text, tone = "muted") {
    const el = document.getElementById("rf-tracker-status");
    if (el) {
      el.textContent = text;
      el.className = `small fw-medium text-${tone}`;
    }
  }

  function updateMetrics(data) {
    const dist = document.getElementById("rf-metric-distance");
    const acc = document.getElementById("rf-metric-accepted");
    const rej = document.getElementById("rf-metric-rejected");
    const coords = document.getElementById("rf-metric-coords");
    if (dist && data.total_distance_km !== undefined) dist.textContent = `${data.total_distance_km} km`;
    if (acc && data.accepted_points_count !== undefined) acc.textContent = data.accepted_points_count;
    if (rej && data.rejected_points_count !== undefined) rej.textContent = data.rejected_points_count;
    if (coords && data.latitude !== undefined && data.longitude !== undefined) {
      coords.textContent = `${Number(data.latitude).toFixed(5)}, ${Number(data.longitude).toFixed(5)}`;
    }
  }

  async function flushQueue() {
    if (flushing || !activeSessionId || !navigator.onLine) return;
    const queue = loadQueue();
    if (!queue.length) return;
    flushing = true;
    const remaining = [];
    for (const ping of queue) {
      if (!activeSessionId) break;
      try {
        const res = await window.RoadFerry.apiFetch("/api/v1/tracking/ping/", {
          method: "POST",
          body: JSON.stringify(ping),
        });
        updateMetrics(Object.assign({}, ping, res));
      } catch (err) {
        if (err.status === 409) {
          // Session was closed server-side -> stop local tracking immediately!
          stopWatch();
          activeSessionId = null;
          clearQueue();
          setStatusText("Tracking stopped: session is no longer active.", "warning");
          return;
        }
        remaining.push(ping);
      }
    }
    saveQueue(remaining);
    flushing = false;
  }

  function stopWatch() {
    if (watchId !== null && navigator.geolocation) {
      navigator.geolocation.clearWatch(watchId);
      watchId = null;
    }
  }

  function onPosition(pos) {
    if (!activeSessionId) {
      stopWatch();
      return;
    }
    const now = Date.now();
    if (now - lastSentAt < MIN_INTERVAL_MS) return;
    lastSentAt = now;

    const c = pos.coords;
    const ping = {
      session_id: activeSessionId,
      client_ping_id: window.RoadFerry.generatePingId(),
      latitude: c.latitude,
      longitude: c.longitude,
      accuracy_m: c.accuracy || 0,
      speed_mps: c.speed !== null && c.speed >= 0 ? c.speed : null,
      heading_deg: c.heading !== null && c.heading >= 0 ? c.heading : null,
      recorded_at: new Date(pos.timestamp || now).toISOString(),
    };

    if (!navigator.onLine) {
      const q = loadQueue();
      q.push(ping);
      saveQueue(q);
      setStatusText(`Offline — queued ${q.length} location update(s).`, "warning");
      return;
    }

    window.RoadFerry.apiFetch("/api/v1/tracking/ping/", {
      method: "POST",
      body: JSON.stringify(ping),
    })
      .then((res) => {
        updateMetrics(Object.assign({}, ping, res));
        if (res.accepted) {
          setStatusText(`Sharing live GPS (±${Math.round(ping.accuracy_m)}m accuracy).`, "success");
        } else if (res.duplicate) {
          setStatusText("Duplicate ping ignored safely.", "muted");
        } else {
          setStatusText(`Point stored but filtered (${res.filter_reason}).`, "warning");
        }
        flushQueue();
      })
      .catch((err) => {
        if (err.status === 409) {
          stopWatch();
          activeSessionId = null;
          clearQueue();
          setStatusText("Session ended on server. Tracking stopped.", "warning");
          return;
        }
        const q = loadQueue();
        q.push(ping);
        saveQueue(q);
        setStatusText("Connection interrupted — ping queued for retry.", "warning");
      });
  }

  function onGeoError(err) {
    if (err.code === 1) {
      setStatusText("Location permission denied. Enable GPS access in browser settings.", "danger");
    } else if (err.code === 2) {
      setStatusText("GPS signal unavailable right now. Move outdoors or check device location.", "warning");
    } else if (err.code === 3) {
      setStatusText("Location request timed out. Retrying automatically...", "warning");
    } else {
      setStatusText("Unable to read GPS location.", "danger");
    }
  }

  function startWatch(sessionId) {
    activeSessionId = sessionId;
    if (!navigator.geolocation) {
      setStatusText("Geolocation is not supported on this device/browser.", "danger");
      return;
    }
    stopWatch();
    setStatusText("Waiting for GPS lock...", "info");
    watchId = navigator.geolocation.watchPosition(onPosition, onGeoError, {
      enableHighAccuracy: true,
      maximumAge: 5000,
      timeout: 15000,
    });
  }

  async function goOnline() {
    const consentBox = document.getElementById("rf-gps-consent");
    if (consentBox && !consentBox.checked) {
      window.RoadFerry.showToast("Please confirm GPS tracking consent before going online.", "warning");
      return;
    }
    try {
      const res = await window.RoadFerry.apiFetch("/api/v1/tracking/session/start/", {
        method: "POST",
        body: JSON.stringify({ consent_granted: true }),
      });
      startWatch(res.session_id);
      window.RoadFerry.showToast("You are now online. Location sharing is active.", "success");
      setTimeout(() => window.location.reload(), 600);
    } catch (err) {
      window.RoadFerry.showToast(err.message, "danger");
    }
  }

  async function goOffline() {
    stopWatch();
    clearQueue();
    activeSessionId = null;
    try {
      await window.RoadFerry.apiFetch("/api/v1/tracking/session/stop/", {
        method: "POST",
        body: JSON.stringify({}),
      });
      window.RoadFerry.showToast("You are offline. Location collection stopped.", "info");
      window.location.reload();
    } catch (err) {
      window.RoadFerry.showToast(err.message, "danger");
    }
  }

  window.addEventListener("online", flushQueue);

  document.addEventListener("DOMContentLoaded", () => {
    const container = document.getElementById("rf-tracker-root");
    const onlineBtn = document.getElementById("rf-btn-go-online");
    const offlineBtn = document.getElementById("rf-btn-go-offline");
    if (onlineBtn) onlineBtn.addEventListener("click", goOnline);
    if (offlineBtn) offlineBtn.addEventListener("click", goOffline);

    if (container && container.dataset.sessionId) {
      startWatch(Number(container.dataset.sessionId));
    }
    // Always stop GPS watch when logout form is submitted
    document.querySelectorAll('form[action*="logout"]').forEach((form) => {
      form.addEventListener("submit", () => {
        stopWatch();
        clearQueue();
        activeSessionId = null;
      });
    });
  });

  window.RoadFerryTracker = { goOnline, goOffline, stopWatch };
})();
