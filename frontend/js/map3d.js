// 3D map of Karachi on MapLibre GL + OpenFreeMap vector tiles (OpenStreetMap data).
// Modes: night (custom navy city), day (OSM Liberty), satellite (Esri imagery + labels).
const OFM = "https://tiles.openfreemap.org/styles/";
export const KARACHI_CENTER = [67.045, 24.905];
export const KARACHI_BOUNDS = [[66.55, 24.55], [67.75, 25.35]];
const FONT = ["Noto Sans Regular"];
const FONT_BOLD = ["Noto Sans Bold"];
export { FONT, FONT_BOLD };

const styleCache = {};
async function fetchStyle(name) {
  if (!styleCache[name]) {
    styleCache[name] = fetch(OFM + name).then((r) => {
      if (!r.ok) throw new Error("Map style could not be loaded");
      return r.json();
    });
  }
  return structuredClone(await styleCache[name]);
}

function layer(style, id) { return style.layers.find((l) => l.id === id); }

/** Index of the first label layer drawn after every road/area layer: our 3D buildings,
 *  routes and markers go right before it, so they sit above the roads but below place names. */
function labelAnchorIndex(layers) {
  let last = -1;
  layers.forEach((l, i) => {
    if (!l.id.startsWith("kems-") && (l.type === "line" || l.type === "fill" || l.type === "fill-extrusion")) last = i;
  });
  const j = layers.findIndex((l, i) => i > last && l.type === "symbol" && !l.id.startsWith("kems-"));
  return j === -1 ? layers.length : j;
}
export function anchorLayerId(map) {
  const layers = map.getStyle().layers;
  return layers[labelAnchorIndex(layers)]?.id;
}
function paint(style, id, prop, value) {
  const L = layer(style, id);
  if (L) { L.paint = L.paint || {}; L.paint[prop] = value; }
}

const BUILDINGS_NIGHT = {
  id: "kems-3d-buildings", type: "fill-extrusion", source: "openmaptiles", "source-layer": "building", minzoom: 13.2,
  paint: {
    "fill-extrusion-color": ["interpolate", ["linear"], ["coalesce", ["get", "render_height"], 6],
      0, "#1c2a47", 15, "#24375c", 40, "#2f4c7d", 100, "#4669a6"],
    "fill-extrusion-height": ["interpolate", ["linear"], ["zoom"], 13.2, 0, 14.6, ["coalesce", ["get", "render_height"], 6]],
    "fill-extrusion-base": ["coalesce", ["get", "render_min_height"], 0],
    "fill-extrusion-opacity": 0.93,
    "fill-extrusion-vertical-gradient": true,
  },
};

function nightStyle(s) {
  paint(s, "background", "background-color", "#08101f");
  paint(s, "water", "fill-color", "#0c2747");
  for (const L of s.layers) {
    const id = L.id;
    if (L.type === "fill" && id.startsWith("landuse_residential")) L.paint = { ...L.paint, "fill-color": "rgba(34,48,78,0.5)" };
    if (L.type === "fill" && (id.includes("park") || id.includes("wood") || id.includes("grass"))) {
      L.paint = { ...L.paint, "fill-color": "#0e2422" };
      delete L.paint["fill-pattern"];
    }
    if (id === "building") L.paint = { ...L.paint, "fill-color": "#121d33", "fill-outline-color": "#1b2a45" };
    if (L.type === "line" && L["source-layer"] === "transportation") {
      let c = "#2a3a5a";
      if (id.includes("casing")) c = "#0a1222";
      else if (id.includes("motorway")) c = "#5a7cb5";
      else if (id.includes("major")) c = "#40598a";
      else if (id.includes("minor")) c = "#2b3c5e";
      else if (id.includes("path") || id.includes("rail")) c = "#1d2a44";
      L.paint = { ...L.paint, "line-color": c };
    }
    if (L.type === "symbol") {
      L.paint = { ...L.paint, "text-color": id.startsWith("place") ? "#d3def2" : "#9fb2d3", "text-halo-color": "#08101f", "text-halo-width": 1.4 };
    }
  }
  s.layers.splice(labelAnchorIndex(s.layers), 0, structuredClone(BUILDINGS_NIGHT));
  s.sky = { "sky-color": "#142a55", "horizon-color": "#3a5a96", "fog-color": "#0f1d3a", "sky-horizon-blend": 0.55,
            "horizon-fog-blend": 0.6, "fog-ground-blend": 0.8, "atmosphere-blend": 0.5 };
  s.light = { anchor: "viewport", color: "#b9ccff", intensity: 0.4, position: [1.2, 200, 40] };
  return s;
}

function dayStyle(s) {
  const b = layer(s, "building-3d");
  if (b) {
    b.minzoom = 13.2;
    b.paint["fill-extrusion-color"] = ["interpolate", ["linear"], ["coalesce", ["get", "render_height"], 6], 0, "#e6e1d8", 40, "#d8d4ce", 100, "#c9cdd6"];
    b.paint["fill-extrusion-height"] = ["interpolate", ["linear"], ["zoom"], 13.2, 0, 14.6, ["coalesce", ["get", "render_height"], 6]];
    b.paint["fill-extrusion-opacity"] = 0.92;
    b.paint["fill-extrusion-vertical-gradient"] = true;
  }
  s.sky = { "sky-color": "#78b6f0", "horizon-color": "#eaf3ff", "fog-color": "#eef3f8", "sky-horizon-blend": 0.5,
            "horizon-fog-blend": 0.6, "fog-ground-blend": 0.7, "atmosphere-blend": 0.5 };
  s.light = { anchor: "viewport", color: "#ffffff", intensity: 0.3, position: [1.15, 210, 30] };
  return s;
}

function satelliteStyle(s) {
  s.sources.esri = {
    type: "raster", tileSize: 256, maxzoom: 19,
    tiles: ["https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}"],
    attribution: "Imagery © Esri, Maxar, Earthstar Geographics",
  };
  const idx = s.layers.findIndex((l) => l.id === "background") + 1;
  s.layers.splice(idx, 0, { id: "esri-imagery", type: "raster", source: "esri", paint: { "raster-fade-duration": 150 } });
  for (const L of s.layers) {
    if (L.type === "fill" || L.type === "fill-extrusion" || (L.type === "raster" && L.id !== "esri-imagery")) {
      L.layout = { ...(L.layout || {}), visibility: "none" };
    }
    if (L.type === "line" && L["source-layer"] === "transportation") L.paint = { ...L.paint, "line-opacity": 0.28 };
    if (L.type === "symbol") L.paint = { ...L.paint, "text-color": "#ffffff", "text-halo-color": "rgba(0,0,0,0.85)", "text-halo-width": 1.5 };
  }
  s.sky = { "sky-color": "#3b6ea8", "horizon-color": "#c8dcf0", "fog-color": "#a9bdd0", "sky-horizon-blend": 0.5,
            "horizon-fog-blend": 0.5, "fog-ground-blend": 0.6, "atmosphere-blend": 0.4 };
  return s;
}

export async function buildStyle(mode) {
  if (mode === "day") return dayStyle(await fetchStyle("liberty"));
  if (mode === "satellite") return satelliteStyle(await fetchStyle("liberty"));
  return nightStyle(await fetchStyle("dark"));
}

export async function createMap(container, { mode = "night", center = KARACHI_CENTER, zoom = 11.2, pitch = 50,
  bearing = -12, interactive = true } = {}) {
  const style = await buildStyle(mode);
  const map = new maplibregl.Map({
    container, style, center, zoom, pitch, bearing, interactive, maxPitch: 78, antialias: true,
    maxBounds: KARACHI_BOUNDS, attributionControl: { compact: true }, fadeDuration: 120, dragRotate: true,
  });
  map.kemsMode = mode;
  return map;
}

/** Switch map style and run `rebuild` once the new style is ready (custom layers must be re-added). */
export async function setMapMode(map, mode, rebuild) {
  const style = await buildStyle(mode);
  map.kemsMode = mode;
  map.once("style.load", () => rebuild && rebuild());
  map.setStyle(style, { diff: false });
}

export function toggle3DBuildings(map, on) {
  for (const id of ["kems-3d-buildings", "building-3d"]) {
    if (map.getLayer(id)) map.setLayoutProperty(id, "visibility", on ? "visible" : "none");
  }
}

/** A filled circle polygon (used for 3D beacons). */
export function circlePolygon([lng, lat], radiusM, steps = 40) {
  const coords = [];
  const dLat = radiusM / 110770;
  const dLng = radiusM / (111320 * Math.cos((lat * Math.PI) / 180));
  for (let i = 0; i <= steps; i++) {
    const a = (i / steps) * Math.PI * 2;
    coords.push([lng + Math.cos(a) * dLng, lat + Math.sin(a) * dLat]);
  }
  return { type: "Polygon", coordinates: [coords] };
}

/** Chevron arrow image for direction-of-travel symbols on routes. */
export function addArrowImage(map, id = "kems-arrow", color = "#ffffff") {
  if (map.hasImage(id)) return;
  const size = 48;
  const c = document.createElement("canvas");
  c.width = c.height = size;
  const g = c.getContext("2d");
  g.strokeStyle = color;
  g.lineWidth = 7;
  g.lineCap = "round";
  g.lineJoin = "round";
  g.beginPath();
  g.moveTo(16, 10); g.lineTo(32, 24); g.lineTo(16, 38);
  g.stroke();
  map.addImage(id, g.getImageData(0, 0, size, size), { pixelRatio: 2 });
}

export function bearingBetween(a, b) {
  const toR = Math.PI / 180;
  const y = Math.sin((b[0] - a[0]) * toR) * Math.cos(b[1] * toR);
  const x = Math.cos(a[1] * toR) * Math.sin(b[1] * toR) - Math.sin(a[1] * toR) * Math.cos(b[1] * toR) * Math.cos((b[0] - a[0]) * toR);
  return (Math.atan2(y, x) / toR + 360) % 360;
}
