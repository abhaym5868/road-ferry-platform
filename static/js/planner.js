(() => {
  const el = (id) => document.getElementById(id);
  const config = JSON.parse(el("rf-map-config").textContent);
  const post = (method, values, signal) =>
    RoadFerry.apiFetch("/api/v1/tracking/" + method + "/", {
      method: "POST",
      body: JSON.stringify(values),
      signal,
    });
  // Keep text entry usable even with no geocoder or an interrupted connection.
  function complete(input, onChange, onPick) {
    const shell = document.createElement("div");
    shell.className = "suggestions";
    input.parentNode.insertBefore(shell, input);
    shell.append(input);
    const options = document.createElement("div");
    options.id = input.id + "-list";
    options.className = "place-list";
    options.setAttribute("role", "listbox");
    options.hidden = true;
    shell.append(options);
    input.autocomplete = "off";
    input.setAttribute("role", "combobox");
    input.setAttribute("aria-autocomplete", "list");
    input.setAttribute("aria-controls", options.id);
    input.setAttribute("aria-expanded", "false");
    let timer,
      controller,
      active = -1,
      places = [];
    const close = () => {
      clearTimeout(timer);
      controller?.abort();
      options.hidden = true;
      active = -1;
      input.setAttribute("aria-expanded", "false");
      input.removeAttribute("aria-activedescendant");
    };
    const choose = (i) => {
      const place = places[i];
      close();
      input.value = place.label;
      onPick(place);
    };
    const open = () => {
      options.hidden = false;
      input.setAttribute("aria-expanded", "true");
    };
    input.addEventListener("input", () => {
      close();
      onChange();
      const q = input.value.trim();
      if (q.length < 3 || (!config.preview && !config.search)) return;
      timer = setTimeout(async () => {
        const query = new AbortController();
        controller = query;
        try {
          const result = await post("places", { q }, query.signal);
          if (query.signal.aborted || input.value.trim() !== q) return;
          places = result.results;
          options.replaceChildren();
          if (!places.length) options.textContent = "No matching addresses.";
          places.forEach((place, i) => {
            const row = document.createElement("div");
            row.id = options.id + "-" + i;
            row.setAttribute("role", "option");
            row.textContent = place.label;
            row.onmousedown = (e) => e.preventDefault();
            row.onclick = () => choose(i);
            options.append(row);
          });
        } catch {
          if (query.signal.aborted) return;
          places = [];
          options.textContent = "Address search unavailable.";
        }
        open();
      }, 320);
    });
    input.onblur = close;
    input.onkeydown = (event) => {
      if (event.key === "Escape") close();
      if (options.hidden || !places.length) return;
      if (event.key === "Enter" && active >= 0) {
        event.preventDefault();
        choose(active);
        return;
      }
      if (!["ArrowUp", "ArrowDown"].includes(event.key)) return;
      event.preventDefault();
      active =
        event.key === "ArrowUp"
          ? active <= 0
            ? places.length - 1
            : active - 1
          : (active + 1) % places.length;
      [...options.children].forEach((node, i) =>
        node.setAttribute("aria-selected", String(i === active)),
      );
      input.setAttribute("aria-activedescendant", options.children[active].id);
    };
    return close;
  }

  const map = RFMap.create(el("plan-map"));
  const fields = [el("pickup"), el("dropoff")],
    pins = [null, null],
    stops = [null, null];
  const buttons = [...document.querySelectorAll("[data-pick]")];
  const state = el("route-state"),
    result = el("route-result"),
    submit = el("calculate");
  let picking = null,
    controller;
  function invalidate() {
    controller?.abort();
    submit.disabled = false;
    state.textContent = "";
    result.hidden = true;
    if (map?.getSource("itinerary")) RFMap.plot(map, []);
  }
  function put(i, stop) {
    invalidate();
    stops[i] = stop;
    pins[i]?.remove();
    if (!stop) return;
    fields[i].value = stop.label;
    if (map) {
      const marker = document.createElement("div");
      marker.textContent = i ? "B" : "A";
      marker.className = "stop-marker stop-" + i;
      pins[i] = new maplibregl.Marker({ element: marker }).setLngLat(stop.point).addTo(map);
      if (stops.every(Boolean))
        RFMap.frame(
          map,
          stops.map((s) => s.point),
        );
    }
  }
  const cancel = fields.map((input, i) =>
    complete(
      input,
      () => put(i, null),
      (place) => put(i, place),
    ),
  );
  function pick(next) {
    picking = next;
    buttons.forEach((button, i) => button.setAttribute("aria-pressed", String(i === next)));
    el("pick-hint").hidden = next === null;
    el("pick-hint").textContent = next === 0 ? "Tap to set pickup" : "Tap to set drop-off";
    if (map) map.getCanvas().style.cursor = next === null ? "" : "crosshair";
  }
  buttons.forEach((button, i) => {
    button.disabled = !map;
    button.onclick = () => {
      pick(picking === i ? null : i);
      if (picking !== null && innerWidth < 800) el("plan-map").scrollIntoView({ block: "center" });
    };
  });
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") pick(null);
  });
  map?.on("click", ({ lngLat }) => {
    if (picking === null) return;
    const point = lngLat
      .wrap()
      .toArray()
      .map((n) => +n.toFixed(6));
    put(picking, { point, label: point.slice().reverse().join(", "), city: "" });
    pick(null);
  });
  el("swap").onclick = () => {
    pick(null);
    cancel.forEach((close) => close());
    const [a, b] = stops;
    const [first, second] = fields.map((f) => f.value);
    fields[0].value = second;
    fields[1].value = first;
    put(0, b);
    put(1, a);
  };
  async function calculate() {
    pick(null);
    invalidate();
    if (stops.some((s) => !s)) {
      state.textContent = "Select a suggested address or set a map pin for each stop.";
      fields[stops[0] ? 1 : 0].focus();
      return;
    }
    const [a, b] = stops;
    const distance = maplibregl.LngLat.convert(a.point).distanceTo(maplibregl.LngLat.convert(b.point));
    if (distance < 1) {
      state.textContent = "Choose two different stops.";
      return;
    }
    const sample = config.preview && a.sample === "A" && b.sample === "B";
    if (!config.route && !sample) {
      const points = stops.map((stop) => stop.point);
      RFMap.plot(map, [points], "#596577", true);
      RFMap.frame(map, points);
      el("route-title").textContent = "Straight-line distance";
      el("route-source").textContent = "Offline";
      el("route-distance").textContent =
        distance < 1000 ? Math.round(distance) + " m" : (distance / 1000).toFixed(1) + " km";
      el("route-time").textContent = "—";
      el("route-eta").textContent = "—";
      el("route-caption").textContent = "Driving distance and arrival time require a road route.";
      result.hidden = false;
      return;
    }
    submit.disabled = true;
    const request = new AbortController();
    controller = request;
    state.textContent = "Finding a driving route…";
    try {
      const data = await post("route", { points: stops.map((s) => s.point) }, request.signal);
      if (request.signal.aborted) return;
      RFMap.plot(map, data.lines);
      RFMap.frame(map, data.lines.flat());
      el("route-distance").textContent = (data.distance_m / 1000).toFixed(1) + " km";
      el("route-time").textContent = Math.ceil(data.duration_s / 60) + " min";
      el("route-eta").textContent = new Date(Date.now() + 1000 * data.duration_s).toLocaleTimeString(
        "en-GB",
        { hour: "2-digit", minute: "2-digit" },
      );
      el("route-source").textContent = data.source;
      el("route-title").textContent = "Driving route";
      el("route-caption").textContent = "Leaving now, without live traffic.";
      result.hidden = false;
      state.textContent = "";
    } catch (error) {
      if (!request.signal.aborted) state.textContent = error.data?.detail?.detail || error.message;
    } finally {
      if (!request.signal.aborted) submit.disabled = false;
    }
  }
  submit.onclick = calculate;
})();
