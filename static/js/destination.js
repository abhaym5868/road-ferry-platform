(() => {
  const lat = document.querySelector('[name="lead-destination_lat"]');
  const lng = document.querySelector('[name="lead-destination_lng"]');
  const tip = document.getElementById("pin-tip");
  let map, pin;
  function update(center) {
    const a = lat.valueAsNumber, b = lng.valueAsNumber;
    if (!(Math.abs(a) <= 90 && Math.abs(b) <= 180)) {
      pin?.remove();
      tip.textContent = "Select a point on the map or fill in both coordinates.";
      return;
    }
    tip.textContent = "Destination · " + a.toFixed(6) + ", " + b.toFixed(6);
    if (!map) return;
    if (!pin) {
      pin = new maplibregl.Marker({draggable:true, color:"#e85024"});
      pin.on("dragend", () => place(pin.getLngLat()));
    }
    pin.setLngLat([b,a]).addTo(map);
    if (center) map.jumpTo({center:[b,a], zoom:16});
  }
  function place(point) {
    lat.value = point.lat.toFixed(6);
    lng.value = point.wrap().lng.toFixed(6);
    update(false);
  }
  document.getElementById("clear-pin").onclick = () => {
    lat.value = lng.value = "";
    update(false);
  };
  for (const input of [lat,lng]) input.onchange = () => update(true);
  try {
    map = new maplibregl.Map({
      container:"pin-map", center:[72.831,21.17], zoom:11, maxZoom:19,
      style:"https://tiles.openfreemap.org/styles/liberty"
    });
    map.addControl(new maplibregl.NavigationControl({showCompass:false}));
    map.on("click", e => place(e.lngLat));
    map.on("error", () => {
      if (!map.getStyle()?.layers?.length) tip.textContent = "Tiles unavailable. Enter coordinates below.";
    });
    update(true);
  } catch {
    tip.textContent = "Map unavailable. Enter coordinates below.";
  }
})();
