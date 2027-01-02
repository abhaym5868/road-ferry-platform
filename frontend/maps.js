import { Protocol } from "pmtiles";
import { layers, LIGHT } from "@protomaps/basemaps";

const gl = window.maplibregl;
const cfg = JSON.parse(document.getElementById("rf-map-config").textContent);
const reduce = matchMedia("(prefers-reduced-motion: reduce)");
const duration = () => (reduce.matches ? 0 : 620);
const coords = (p) => [p.longitude, p.latitude];
function style() {
  if (!cfg.archive) return cfg.style;
  const url = new URL(cfg.archive, location.href);
  gl.addProtocol("pmtiles", new Protocol().tile);
  const theme = {
    ...LIGHT,
    earth: "#edece7",
    water: "#9ed4f3",
    park_a: "#c5e4c4",
    park_b: "#acdbbb",
    industrial: "#e8e6e0",
    school: "#efe6dd",
    buildings: "#e0dfd9",
    highway: "#fffdf6",
    major: "#ffffff",
    major_casing_early: "#d9d5c9",
    major_casing_late: "#d6d3c7",
    highway_casing_early: "#d6cdbb",
    highway_casing_late: "#cdc7b8",
    subplace_label: "#697688",
    city_label: "#415265",
    city_label_halo: "#ffffff",
    minor_a: "#fff",
    minor_b: "#fff",
    roads_label_major: "#6e7481",
    roads_label_minor: "#7c8795",
    regular: "Inter",
    bold: "Manrope",
    italic: "Inter",
    pois: undefined,
  };
  const base = layers("osm", theme, { lang: "en" });
  for (const l of base) {
    if (l.type !== "symbol") continue;
    l.layout["text-font"] = ["Inter"];
    if (l["source-layer"] === "places") {
      l.layout["text-field"] = ["coalesce", ["get", "name:en"], ["get", "name"]];
      l.layout["text-letter-spacing"] = 0.035;
    }
  }
  return {
    version: 8,
    sources: {
      osm: {
        type: "vector",
        url: "pmtiles://" + url.href,
        attribution:
          '<a href="https://protomaps.com">Protomaps</a> · © <a href="https://openstreetmap.org/copyright">OpenStreetMap</a>',
      },
    },
    layers: base,
  };
}
function create(target, compact = false) {
  try {
    const map = new gl.Map({
      container: target,
      style: style(),
      center: [72.819, 21.19],
      zoom: 11.9,
      maxZoom: 18,
      minZoom: cfg.preview ? 10 : 1,
      attributionControl: false,
      scrollZoom: !compact,
      fadeDuration: reduce.matches ? 0 : 180,
    });
    map.addControl(new gl.AttributionControl({ compact: false }), "bottom-left");
    map.addControl(new gl.NavigationControl({ showCompass: false }), "bottom-right");
    const observer = new ResizeObserver(() => map.resize());
    observer.observe(target);
    map.on("remove", () => observer.disconnect());
    map.on("rotate", () => target.style.setProperty("--map-north", -map.getBearing() + "deg"));
    let notified = false;
    map.on("error", (e) => {
      console.warn("Map resource error", e.error?.message);
      if (!notified && (!map.getStyle()?.layers?.length || e.sourceId === "osm")) {
        notified = true;
        RoadFerry.showToast(
          "Map data could not load. Check your map configuration or connection.",
          "warning",
        );
      }
    });
    return map;
  } catch (error) {
    console.warn("Map failed", error);
    target.textContent = "Map unavailable. Check WebGL and reload.";
    target.classList.add("map-error");
    return null;
  }
}
function frame(map, points, animate = true, padding = 56) {
  if (!map || !points.length) return;
  const bounds = new gl.LngLatBounds();
  for (const p of points) bounds.extend(p);
  map.fitBounds(bounds, { padding, maxZoom: 15, duration: animate ? duration() : 0 });
}
function plot(map, lines, color = "#f65a21", dashed = false) {
  if (!map) return;
  const data = {
    type: "FeatureCollection",
    features: lines.map((coordinates) => ({
      type: "Feature",
      properties: {},
      geometry: { type: "LineString", coordinates },
    })),
  };
  const draw = () => {
    if (map.getSource("itinerary")) {
      map.getSource("itinerary").setData(data);
      map.setPaintProperty("path", "line-color", color);
      for (const layer of ["edge", "path"])
        map.setPaintProperty(layer, "line-dasharray", dashed ? [1, 2] : null);
      return;
    }
    map.addSource("itinerary", { type: "geojson", data });
    for (const [id, width, ink] of [
      ["edge", 8, "#ffffff"],
      ["path", 4.5, color],
    ]) {
      map.addLayer({
        id,
        type: "line",
        source: "itinerary",
        layout: { "line-cap": "round", "line-join": "round" },
        paint: {
          "line-width": width,
          "line-color": ink,
          ...(dashed ? { "line-dasharray": [1, 2] } : {}),
        },
      });
    }
  };
  if (map.isStyleLoaded() || map.getSource("itinerary")) draw();
  else map.once("idle", draw);
}
function pin(map, point, label, onClick) {
  const el = document.createElement(onClick ? "button" : "div");
  el.className = "fleet-pin";
  el.innerHTML =
    '<span class="pin-body"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M11 2.9Q12 .9 13 2.9L21 20q.4 1.7-1.6 1L12 17.4 4.6 21Q2.6 21.7 3 20Z"/></svg></span><span class="pin-name"></span>';
  el.lastElementChild.textContent = label;
  el.setAttribute("aria-label", label);
  if (onClick) {
    el.type = "button";
    el.onclick = onClick;
  }
  return new gl.Marker({ element: el }).setLngLat(point).addTo(map);
}
function move(m, point, heading) {
  const from = m.getLngLat(),
    start = performance.now();
  cancelAnimationFrame(m.raf);
  const arrow = m.getElement().querySelector("svg");
  const current = m.angle ?? heading ?? 0,
    delta = (((heading ?? current) - current + 540) % 360) - 180;
  const travel = from.distanceTo(point);
  const ms = reduce.matches || travel > 1000 || (!travel && !delta) ? 0 : 1300;
  function step(now) {
    const t = ms ? Math.min(1, Math.max(0, (now - start) / ms)) : 1;
    const ease = t * t * (3 - 2 * t);
    m.setLngLat([from.lng + (point[0] - from.lng) * ease, from.lat + (point[1] - from.lat) * ease]);
    m.angle = (current + delta * ease + 360) % 360;
    arrow.style.rotate = m.angle + "deg";
    if (t < 1) m.raf = requestAnimationFrame(step);
  }
  step(start);
}
window.RFMap = { create, frame, pin, move, plot, coords, cfg, duration };
