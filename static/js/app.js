/* Road Ferry global helpers */
window.RoadFerry = (function () {
  function getCookie(name) {
    const value = `; ${document.cookie}`;
    const parts = value.split(`; ${name}=`);
    if (parts.length === 2) return parts.pop().split(";").shift();
    return "";
  }

  function csrfToken() {
    const meta = document.querySelector('meta[name="csrf-token"]');
    return (meta && meta.content) || getCookie("csrftoken") || "";
  }

  async function apiFetch(url, options = {}) {
    const headers = Object.assign(
      {
        "Content-Type": "application/json",
        "X-CSRFToken": csrfToken(),
      },
      options.headers || {}
    );
    const response = await fetch(url, Object.assign({ credentials: "same-origin" }, options, { headers }));
    let data = null;
    try {
      data = await response.json();
    } catch (_err) {
      data = null;
    }
    if (!response.ok) {
      const msg = (data && (data.detail || data.message)) || `Request failed (${response.status})`;
      const err = new Error(typeof msg === "string" ? msg : JSON.stringify(msg));
      err.status = response.status;
      err.data = data;
      throw err;
    }
    return data;
  }

  function showToast(message, type = "info") {
    let container = document.getElementById("rf-toast-container");
    if (!container) {
      container = document.createElement("div");
      container.id = "rf-toast-container";
      container.className = "toast-container position-fixed bottom-0 end-0 p-3";
      container.style.zIndex = "1080";
      document.body.appendChild(container);
    }
    const bg = {
      success: "text-bg-success",
      danger: "text-bg-danger",
      warning: "text-bg-warning",
      info: "text-bg-dark",
    }[type] || "text-bg-dark";
    const el = document.createElement("div");
    el.className = `toast align-items-center ${bg} border-0`;
    el.setAttribute("role", "alert");
    el.innerHTML = `<div class="d-flex"><div class="toast-body">${escapeHtml(message)}</div>
      <button type="button" class="btn-close btn-close-white me-2 m-auto" data-bs-dismiss="toast" aria-label="Close"></button></div>`;
    container.appendChild(el);
    if (window.bootstrap) {
      const toast = new window.bootstrap.Toast(el, { delay: 4000 });
      el.addEventListener("hidden.bs.toast", () => el.remove());
      toast.show();
    }
  }

  function escapeHtml(str) {
    const div = document.createElement("div");
    div.textContent = String(str ?? "");
    return div.innerHTML;
  }

  function generatePingId() {
    if (window.crypto && window.crypto.randomUUID) return window.crypto.randomUUID();
    return `${Date.now()}-${Math.random().toString(36).slice(2, 12)}`;
  }

  // Mobile sidebar drawer toggle
  document.addEventListener("DOMContentLoaded", () => {
    const toggle = document.getElementById("rf-sidebar-toggle");
    const sidebar = document.getElementById("rf-sidebar");
    const backdrop = document.getElementById("rf-sidebar-backdrop");
    if (toggle && sidebar && backdrop) {
      const close = () => {
        sidebar.classList.remove("open");
        backdrop.classList.remove("open");
      };
      toggle.addEventListener("click", () => {
        sidebar.classList.toggle("open");
        backdrop.classList.toggle("open");
      });
      backdrop.addEventListener("click", close);
    }

    // Loading spinner on forms marked data-loading-submit
    document.querySelectorAll("form[data-loading-submit]").forEach((form) => {
      form.addEventListener("submit", () => {
        const btn = form.querySelector('button[type="submit"]');
        if (btn && !btn.disabled) {
          btn.disabled = true;
          const orig = btn.innerHTML;
          btn.dataset.originalHtml = orig;
          btn.innerHTML = `<span class="spinner-border spinner-border-sm me-2" aria-hidden="true"></span>Working...`;
        }
      });
    });

    // Global banner offline button
    const bannerStop = document.getElementById("rf-banner-go-offline");
    if (bannerStop) {
      bannerStop.addEventListener("click", async () => {
        try {
          if (window.RoadFerryTracker) {
            await window.RoadFerryTracker.goOffline();
          } else {
            await apiFetch("/api/v1/tracking/session/stop/", { method: "POST", body: JSON.stringify({}) });
            window.location.reload();
          }
        } catch (err) {
          showToast(err.message, "danger");
        }
      });
    }
  });

  return { apiFetch, csrfToken, showToast, escapeHtml, generatePingId };
})();
