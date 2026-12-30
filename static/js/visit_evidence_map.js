(() => {
  const element = document.getElementById("rf-visit-evidence-map");
  if (!element || !window.maplibregl) return;

  const latitude = Number(element.dataset.lat);
  const longitude = Number(element.dataset.lng);
  if (!Number.isFinite(latitude) || !Number.isFinite(longitude)) return;

  const map = new maplibregl.Map({
    container: element,
    center: [longitude, latitude],
    zoom: 16,
    style: "https://tiles.openfreemap.org/styles/positron",
    attributionControl: true,
  });
  new maplibregl.Marker({ color: "#f25832" }).setLngLat([longitude, latitude]).addTo(map);
  new ResizeObserver(() => map.resize()).observe(element);
})();
