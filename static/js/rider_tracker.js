/* Active-session-only GPS tracker for Road Ferry Riders.
 * - Discards the permission probe. Watches and uploads only during an active session.
 * - Requires explicit user consent before starting.
 * - Handles permission denial, stale coordinates, lost connectivity, and duplicate pings.
 * - Retains ordered samples on network loss. Explicit stop/logout clears pending fixes.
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
  let previousFix;

  function loadQueue() {
    try {
      return JSON.parse(sessionStorage.getItem(QUEUE_KEY) || "[]");
    } catch (_e) {
      return [];
    }
  }

  function saveQueue(q) {
    try {
      sessionStorage.setItem(QUEUE_KEY, JSON.stringify(q));
    } catch (_e) {
      setStatusText("Storage full. GPS readings may be lost.", "danger");
    }
  }

  function clearQueue() {
    try { sessionStorage.removeItem(QUEUE_KEY); } catch { /* Storage may be disabled. */ }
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
    flushing = true;
    try {
      while (activeSessionId && navigator.onLine) {
        const ping = loadQueue().find(p => p.session_id === activeSessionId);
        if (!ping) break;
        try {
          const res = await window.RoadFerry.apiFetch("/api/v1/tracking/ping/", {
            method: "POST",
            body: JSON.stringify(ping),
          });
          if (ping.session_id !== activeSessionId) return;
          if (!res?.stored && !res?.duplicate) throw Error("Unconfirmed upload");
          // Re-read after awaiting so fixes captured during upload survive.
          saveQueue(loadQueue().filter(p => p.client_ping_id !== ping.client_ping_id));
          updateMetrics({...ping, ...res});
          setStatusText(res.accepted ? "GPS synced" : "GPS connected · " + res.filter_reason, "success");
        } catch (err) {
          if (ping.session_id !== activeSessionId) return;
          if (err.status === 400) {
            saveQueue(loadQueue().filter(p => p.client_ping_id !== ping.client_ping_id));
            setStatusText("A malformed reading was skipped.", "warning");
            await new Promise(resolve => setTimeout(resolve, 600));
            continue;
          }
          if ([401,403,409].includes(err.status)) {
            stopWatch();
            activeSessionId = null;
            clearQueue();
            setStatusText("Tracking stopped: session is no longer active.", "warning");
            return;
          }
          setStatusText("Upload paused. Retrying in order.", "warning");
          setTimeout(flushQueue, 10000);
          break;
        }
        // Stay below the GPS endpoint's 120 requests per minute.
        await new Promise(resolve => setTimeout(resolve, 600));
      }
    } finally {
      flushing = false;
    }
  }

  function stopWatch() {
    if (watchId !== null && navigator.geolocation) {
      navigator.geolocation.clearWatch(watchId);
      watchId = null;
      window.dispatchEvent(new CustomEvent("rf:sharing-ended"));
    }
  }

  function onPosition(pos) {
    if (!activeSessionId || watchId === null) {
      stopWatch();
      return;
    }
    const now = Date.now();
    const c = pos.coords;
    const time = pos.timestamp || now;
    if (time <= lastSentAt || time > now + 5000 || !Number.isFinite(c.accuracy) || c.accuracy <= 0) return;
    const still = previousFix && (c.speed == null || c.speed < 0.6) &&
      Math.hypot(c.latitude - previousFix.latitude,
        (c.longitude - previousFix.longitude) * Math.cos(c.latitude * Math.PI / 180)) * 111195 < 5;
    if (time - lastSentAt < (still ? 15000 : 2900)) return;
    lastSentAt = time;
    previousFix = c;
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

    const queue = loadQueue();
    queue.push(ping);
    saveQueue(queue);
    if (!navigator.onLine) setStatusText("Offline · queued " + queue.length, "warning");
    flushQueue();
  }

  function onGeoError(err) {
    if (err.code === 1) {
      stopWatch();
      activeSessionId = null;
      clearQueue();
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
      maximumAge: 0,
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
      // Ask for device permission before opening a session. Discard this pre-session fix.
      await new Promise((resolve,reject)=>navigator.geolocation.getCurrentPosition(
        ()=>resolve(), reject, {maximumAge:0, timeout:15000}
      ));
      const res = await window.RoadFerry.apiFetch("/api/v1/tracking/session/start/", {
        method: "POST",
        body: JSON.stringify({ consent_granted: true }),
      });
      if(!res?.active) throw Error("Sign in again to start your session.");
      clearQueue();
      window.RoadFerry.showToast("Session opened. Starting GPS.", "success");
      setTimeout(() => window.location.reload(), 600);
    } catch (err) {
      document.getElementById("rf-btn-go-online").disabled = false;
      window.RoadFerry.showToast(err.message, "danger");
    }
  }

  async function goOffline() {
    if (activeSessionId) {
      stopWatch();
      try {
        sessionStorage.setItem(ending, String(activeSessionId));
      } catch {
        setStatusText("Device storage unavailable. Confirm the session closes before reloading.", "warning");
      }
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
      try { sessionStorage.removeItem(ending); } catch { /* The server confirmed closure. */ }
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
      let pending;
      try {
        pending = sessionStorage.getItem(ending);
        sessionStorage.setItem(QUEUE_KEY, JSON.stringify(loadQueue()));
      } catch {
        setStatusText("Storage unavailable. Enable session storage to resume GPS.", "danger");
        return;
      }
      if (pending === container.dataset.sessionId) {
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
