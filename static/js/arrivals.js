(() => {
  const badge = document.getElementById("rf-unread");
  const list = document.getElementById("stop-list");
  const summary = document.getElementById("stop-summary");
  const labels = document.querySelectorAll("[data-arrival]");
  const get = url => RoadFerry.apiFetch(url, {cache:"no-store",signal:AbortSignal.timeout?.(12000)});
  function item(tag, text, cls) {
    const el = document.createElement(tag);
    el.className = cls;
    el.textContent = text;
    return el;
  }
  function describe(stop) {
    const d = stop.distance;
    return stop.status + (stop.reached || d == null ? "" :
      " · " + (d < 1000 ? d + " m" : (d/1000).toFixed(1) + " km") + " away");
  }
  let previous = "";
  async function destinations() {
    if (!list && !labels.length) return;
    const {stops} = await get("/tracking/destinations/");
    const signature = JSON.stringify(stops);
    if (list) summary.textContent = stops.length ?
      stops.filter(s=>s.reached).length + " of " + stops.length + " reached · Direct distance" :
      "No open leads with a pin";
    if (signature === previous) return;
    previous = signature;
    for (const label of labels) {
      const stop = stops.find(s=>String(s.id) === label.dataset.arrival);
      if (stop) {
        label.textContent = describe(stop);
        label.classList.toggle("text-success",stop.reached);
      }
    }
    if (!list) return;
    list.replaceChildren();
    for (const s of stops) {
      const row = item("div", "", "stop-row" + (s.reached ? " reached" : ""));
      const title = item("a",s.title,"stop-title");
      title.href = s.url;
      const sub = item("span",s.employee,"stop-employee");
      const info = item("div","","stop-info");
      info.append(title,sub);
      row.append(info,item("span",describe(s),"stop-state"));
      if (document.querySelector("#rf-live-map,#rf-personal-map") && window.maplibregl) {
        const locate = item("button","View map","btn btn-sm btn-outline-secondary");
        locate.type = "button";
        locate.onclick = () => window.dispatchEvent(new CustomEvent("rf:locate",{detail:s}));
        row.append(locate);
      }
      const nav = item("a","Navigate ↗","btn btn-sm btn-rf-primary");
      nav.target="_blank";
      nav.rel="noopener noreferrer";
      nav.href="https://www.google.com/maps/dir/?api=1&destination="+s.lat+","+s.lng+"&travelmode=driving&dir_action=navigate";
      row.append(nav);
      list.append(row);
    }
    window.dispatchEvent(new CustomEvent("rf:stops",{detail:stops}));
  }
  async function notifications() {
    if (!badge) return;
    const data = await get("/api/v1/notifications/");
    badge.textContent = data.unread_count;
    badge.hidden = !data.unread_count;
    const key = "rf-arrival-" + badge.dataset.owner;
    let newest = Number(sessionStorage.getItem(key)) || 0;
    for (const n of data.results.slice().reverse()) {
      if (n.id > newest && !n.is_read && n.title.startsWith("Destination reached")) {
        RoadFerry.showToast(n.message,"success");
        newest = n.id;
        sessionStorage.setItem(key,String(newest));
      }
    }
  }
  let busy = false;
  async function refresh() {
    if (busy || document.hidden) return;
    busy = true;
    const [feed] = await Promise.allSettled([destinations(), notifications()]);
    if (feed.status === "rejected") {
      if (summary) summary.textContent = "Update delayed · Last known status";
      for (const label of labels) label.textContent = "Status unavailable";
      previous = "";
    }
    busy = false;
  }
  document.addEventListener("visibilitychange",refresh);
  window.addEventListener("rf:accepted",refresh);
  window.addEventListener("DOMContentLoaded",refresh);
  setInterval(refresh,10000);
})();
