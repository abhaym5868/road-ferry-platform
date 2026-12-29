/* Active-session-only GPS tracker for Road Ferry Riders.
 * - Never collects location outside an explicitly active online session.
 * - Requires explicit user consent before starting.
 * - Handles permission denial, stale coordinates, lost connectivity, and duplicate pings.
 * - Automatically clears queued pings and stops watchPosition on offline/logout.
 */
(function () {
  const QUEUE_KEY = "rf_pending_gps_pings";
  const channel = window.BroadcastChannel ? new BroadcastChannel("rf-gps") : null;
  const ending = "rf_stop_pending";
  channel?.addEventListener("message", event => {
    if (event.data?.closed === activeSessionId && activeSessionId) {
      stopWatch();
      activeSessionId = null;
      clearQueue();
      setStatusText("Sharing stopped from another tab.", "warning");
    }
  });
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
    if (data.session_id !== activeSessionId) return;
    if (data.accepted && !data.duplicate) {
      window.dispatchEvent(new CustomEvent("rf:accepted", {detail:data}));
    }
    if (coords && data.accepted && data.latitude !== undefined && data.longitude !== undefined) {
      coords.textContent = `${Number(data.latitude).toFixed(5)}, ${Number(data.longitude).toFixed(5)}`;
    }
  }

  async function flushQueue() {
    if (flushing || !activeSessionId || !navigator.onLine) return;
    const queue = loadQueue().filter(p => p.session_id === activeSessionId);
    if (!queue.length) return;
    flushing = true;
    const remaining = [];
    for (const ping of queue) {
      if (ping.session_id !== activeSessionId) break;
      try {
        const res = await window.RoadFerry.apiFetch("/api/v1/tracking/ping/", {
          method: "POST",
          body: JSON.stringify(ping),
        });
        updateMetrics(Object.assign({}, ping, res));
      } catch (err) {
        if (ping.session_id !== activeSessionId) { flushing = false; return; }
        if ([401,403,409].includes(err.status)) {
          // Session was closed server-side -> stop local tracking immediately!
          stopWatch();
          activeSessionId = null;
          clearQueue();
          flushing = false;
          setStatusText("Tracking stopped: session is no longer active.", "warning");
          return;
        }
        remaining.push(ping);
      }
    }
    if (activeSessionId) saveQueue(remaining);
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
        if (ping.session_id !== activeSessionId) return;
        updateMetrics(Object.assign({}, ping, res));
        if (res.accepted) {
          setStatusText(`Sharing live GPS (±${Math.round(ping.accuracy_m)}m accuracy).`, "success");
        } else if (res.duplicate) {
          setStatusText("Duplicate ping ignored safely.", "muted");
        } else {
          if (res.filter_reason === "TINY_MOVE") {
            setStatusText("GPS connected. Waiting for movement.", "success");
          } else {
            setStatusText("Location skipped. Waiting for a more accurate fix.", "warning");
          }
        }
        flushQueue();
      })
      .catch((err) => {
        if (ping.session_id !== activeSessionId) return;
        if ([401,403,409].includes(err.status)) {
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
      setStatusText("GPS permission denied. No live position. Enable location and reload, or go offline.", "danger");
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
    if (!consentBox?.checked) {
      window.RoadFerry.showToast("Please confirm GPS tracking consent before going online.", "warning");
      return;
    }
    try {
      if (!navigator.geolocation || !window.isSecureContext) {
        setStatusText("GPS needs HTTPS or localhost and a supported browser.", "danger");
        return;
      }
      document.getElementById("rf-btn-go-online").disabled = true;
      const res = await window.RoadFerry.apiFetch("/api/v1/tracking/session/start/", {
        method: "POST",
        body: JSON.stringify({ consent_granted: true }),
      });
      if(!res?.active) throw Error("Sign in again to start your session.");
      clearQueue();
      window.RoadFerry.showToast("Session opened. Waiting for GPS permission.", "success");
      setTimeout(() => window.location.reload(), 600);
    } catch (err) {
      document.getElementById("rf-btn-go-online").disabled = false;
      window.RoadFerry.showToast(err.message, "danger");
    }
  }

  async function goOffline() {
    if (activeSessionId) {
      sessionStorage.setItem(ending, String(activeSessionId));
      channel?.postMessage({closed:activeSessionId});
    }
    stopWatch();
    clearQueue();
    activeSessionId = null;
    try {
      const response = await window.RoadFerry.apiFetch("/api/v1/tracking/session/stop/", {
        method: "POST",
        body: JSON.stringify({}),
      });
      if (response?.active !== false) throw Error("Unable to confirm stop");
      sessionStorage.removeItem(ending);
      window.RoadFerry.showToast("You are offline. Location collection stopped.", "info");
      window.location.reload();
    } catch (err) {
      setStatusText("Stopped on this device. Reconnect and press Go offline again to close the session.", "danger");
    }
  }

  window.addEventListener("online", flushQueue);
  window.addEventListener("pagehide", stopWatch);
  window.addEventListener("pageshow", e => { if (e.persisted) window.location.reload(); });

  document.addEventListener("DOMContentLoaded", () => {
    const container = document.getElementById("rf-tracker-root");
    const onlineBtn = document.getElementById("rf-btn-go-online");
    const offlineBtn = document.getElementById("rf-btn-go-offline");
    if (onlineBtn) onlineBtn.addEventListener("click", goOnline);
    if (offlineBtn) offlineBtn.addEventListener("click", goOffline);

    if (container && container.dataset.sessionId) {
      if (sessionStorage.getItem(ending) === container.dataset.sessionId) {
        setStatusText("Sharing paused. Press Go offline to finish closing this session.", "warning");
      } else {
        startWatch(Number(container.dataset.sessionId));
        flushQueue();
      }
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
