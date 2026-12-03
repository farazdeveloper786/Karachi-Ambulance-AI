// Live dispatch dashboard - Karachi Emergency AI
import { get, post } from "./api.js";
import { $, $$, h, esc, toast, initTheme, getTheme, fmtMin, fmtKm, fmtClock, fmtNum, TOPBAR_HTML, markActiveNav,
  debounce, priorityBadge } from "./ui.js";
import { createMap, setMapMode, toggle3DBuildings, circlePolygon, addArrowImage, anchorLayerId, KARACHI_CENTER, FONT_BOLD } from "./map3d.js";
import { FleetLayer } from "./ambulance3d.js";
import { RouteMotion, lerpAngle, angleDiff, stepIcon } from "./motion.js";

const SPEEDS = [1, 2, 5, 10, 20, 30, 60, 120];
const LEG_COLOR = ["#2f8bff", "#ff3b4f"];
const DONE_COLOR = "rgba(130,140,160,0.55)";
const ALG_COLOR = { bfs: "#f59e0b", ucs: "#a78bfa", astar: "#22c55e", greedy: "#ec4899" };
const PICKUP_REAL_S = 3.2;       // seconds (real time) the crew spends loading the patient
const PICKUP_SIM_S = 150;        // what that represents in simulated time
const HANDOVER_REAL_S = 2.6;

const S = {
  meta: null, hospitals: [], guide: [], stats: null, heat: [],
  loc: null, type: null, flags: new Set(), alg: "astar", opt: "time", traffic: "live",
  missions: new Map(), selected: null, speedIdx: 3, paused: false,
  cam: "chase", camEaseUntil: 0, mode: null, show3d: true, showHosp: true, showHeat: false, blockTool: false,
  blocks: [], compare: new Map(), compareLeg: "to_hospital", showAlgPaths: false, tab: "agents", showSearch: true,
};
let map, fleet, mini = null, pickMarker = null;
const blockMarkers = new Map();
const cam = { lng: 0, lat: 0, bearing: 0, ready: false };

// ======================================================================= boot
init().catch((e) => { console.error(e); toast("Startup failed", e.message, "error", 9000); hideSplash(); });

async function init() {
  $("#topbar").innerHTML = TOPBAR_HTML(`
    <div class="stat-chip" title="Emergencies handled"><i class="ti ti-urgent" style="color:var(--accent)"></i><div><div class="v" id="stTotal">–</div><div class="l">Emergencies</div></div></div>
    <div class="stat-chip opt" title="Ambulances on missions"><i class="ti ti-ambulance" style="color:var(--blue)"></i><div><div class="v" id="stActive">–</div><div class="l">Active</div></div></div>
    <div class="stat-chip" title="Free ambulances / fleet"><i class="ti ti-steering-wheel" style="color:var(--green)"></i><div><div class="v" id="stFree">–</div><div class="l">Free fleet</div></div></div>
    <div class="stat-chip opt" title="Average response time (dispatch to patient)"><i class="ti ti-clock-bolt" style="color:var(--amber)"></i><div><div class="v" id="stResp">–</div><div class="l">Avg response</div></div></div>
    <div class="stat-chip opt" id="trafficChip" title="Traffic model"><i class="ti ti-traffic-lights"></i><div><div class="v" id="stTraffic" style="font-size:14px">–</div><div class="l" id="stClock">Karachi</div></div></div>`);
  initTheme();
  markActiveNav();
  bindUI();

  S.mode = getTheme() === "light" ? "day" : "night";
  setTimeout(hideSplash, 6000); // never block the UI for long, even on a slow connection
  map = await createMap("map", { mode: S.mode, zoom: 10.4, pitch: 0, bearing: 0 });
  fleet = new FleetLayer();
  window.kems = { map, S, fleet };  // handy for debugging in the browser console
  map.on("load", () => {
    step("map", true);
    addAppLayers();
    if (!S.missions.size) map.flyTo({ center: KARACHI_CENTER, zoom: 11.7, pitch: 55, bearing: -17, duration: 3800, essential: true });
    else if (S.selected) introCamera(S.selected);
    maybeHideSplash();
  });
  map.on("error", (e) => console.warn("map:", e?.error?.message || e));
  bindMap();
  setModeButtons();

  try {
    S.meta = await get("/api/meta");
    step("server", true);
    renderMeta();
    if (!S.meta.db.ok) showDbBanner(S.meta.db.error);
  } catch (e) {
    step("server", false);
    toast("Server not reachable", e.message, "error", 10000);
  }
  await loadData();
  step("data", true);
  maybeHideSplash();
  setInterval(refreshStats, 7000);
  setInterval(syncMissions, 8000);
  requestAnimationFrame(frame);
}

function step(name, ok) {
  const el = $(`#splashSteps [data-step="${name}"]`);
  if (!el) return;
  el.querySelector("span").outerHTML = ok ? '<i class="ti ti-circle-check ok"></i>' : '<i class="ti ti-alert-triangle" style="color:#f59e0b"></i>';
  el.dataset.done = "1";
}
function maybeHideSplash() {
  if ($$("#splashSteps [data-done]").length >= 3 || (map?.loaded() && S.meta)) setTimeout(hideSplash, 500);
}
function hideSplash() { $("#splash")?.classList.add("gone"); }

function showDbBanner(msg) {
  const b = h("div", { class: "banner" }, h("i", { class: "ti ti-database-off" }),
    h("div", {}, h("b", {}, "Database not connected. "), "Run ", h("b", {}, "setup.bat"), " once, then restart. ",
      h("span", { class: "muted" }, msg || "")));
  document.body.append(b);
}

async function loadData() {
  if (!S.meta?.db?.ok) return;
  try {
    const [hosp, guide, blocks, active] = await Promise.all([
      get("/api/hospitals"), get("/api/guide"), get("/api/roadblocks"), get("/api/missions/active")]);
    S.hospitals = hosp; S.guide = guide; S.blocks = blocks;
    renderGuide();
    renderSpecBox();
    updateHospitalSource();
    updateBlocks();
    for (const m of active.missions) addMission(m, null);
    if (active.missions.length) selectMission(active.missions[active.missions.length - 1].dispatch_id, true);
  } catch (e) {
    toast("Could not load data", e.message, "error");
  }
  refreshStats();
}

// ================================================================ map layers
function addAppLayers() {
  addArrowImage(map, "kems-arrow", "#ffffff");
  const before = anchorLayerId(map);
  const empty = { type: "FeatureCollection", features: [] };
  const src = (id, extra = {}) => { if (!map.getSource(id)) map.addSource(id, { type: "geojson", data: empty, ...extra }); };
  src("kems-heat"); src("kems-algpaths"); src("kems-blocks"); src("kems-beacons"); src("kems-hosp"); src("kems-pick"); src("kems-search");
  map.addLayer({ id: "kems-search-glow", type: "circle", source: "kems-search", filter: ["<=", ["get", "k"], -1],
    paint: { "circle-radius": ["interpolate", ["linear"], ["zoom"], 10, 4, 15, 10], "circle-color": "#22c55e", "circle-opacity": 0.16, "circle-blur": 1 } }, before);
  map.addLayer({ id: "kems-search", type: "circle", source: "kems-search", filter: ["<=", ["get", "k"], -1],
    paint: { "circle-radius": ["interpolate", ["linear"], ["zoom"], 10, 1.4, 15, 3.6], "circle-color": "#22c55e", "circle-opacity": 0.85 } }, before);

  map.addLayer({ id: "kems-heat", type: "heatmap", source: "kems-heat", maxzoom: 16,
    layout: { visibility: S.showHeat ? "visible" : "none" },
    paint: { "heatmap-weight": ["get", "w"], "heatmap-intensity": ["interpolate", ["linear"], ["zoom"], 9, 0.8, 15, 2.2],
      "heatmap-radius": ["interpolate", ["linear"], ["zoom"], 9, 14, 15, 40], "heatmap-opacity": 0.8,
      "heatmap-color": ["interpolate", ["linear"], ["heatmap-density"], 0, "rgba(0,0,0,0)", 0.2, "#2563eb", 0.45, "#22d3ee",
        0.65, "#facc15", 0.85, "#f97316", 1, "#ef4444"] } }, before);
  map.addLayer({ id: "kems-algpaths", type: "line", source: "kems-algpaths", layout: { "line-cap": "round", "line-join": "round" },
    paint: { "line-color": ["get", "color"], "line-width": ["interpolate", ["linear"], ["zoom"], 10, 2.5, 16, 6],
      "line-dasharray": [1.2, 1.4], "line-opacity": 0.95 } }, before);
  map.addLayer({ id: "kems-pick", type: "line", source: "kems-pick",
    paint: { "line-color": "#ff3b4f", "line-width": 2.5, "line-dasharray": [1, 1.2] } }, before);
  map.addLayer({ id: "kems-blocks-glow", type: "line", source: "kems-blocks", layout: { "line-cap": "round" },
    paint: { "line-color": "#ef4444", "line-width": ["interpolate", ["linear"], ["zoom"], 11, 8, 17, 26], "line-blur": 6, "line-opacity": 0.55 } }, before);
  map.addLayer({ id: "kems-blocks", type: "line", source: "kems-blocks", layout: { "line-cap": "butt" },
    paint: { "line-color": "#ffffff", "line-width": ["interpolate", ["linear"], ["zoom"], 11, 3, 17, 10], "line-dasharray": [1, 1] } }, before);
  map.addLayer({ id: "kems-beacons", type: "fill-extrusion", source: "kems-beacons",
    paint: { "fill-extrusion-color": ["get", "color"], "fill-extrusion-height": ["get", "height"], "fill-extrusion-base": 0,
      "fill-extrusion-opacity": 0.42 } }, before);

  for (const m of S.missions.values()) addMissionLayers(m);

  map.addLayer({ id: "kems-hosp-halo", type: "circle", source: "kems-hosp",
    layout: { visibility: S.showHosp ? "visible" : "none" },
    paint: { "circle-radius": ["interpolate", ["linear"], ["zoom"], 9, 7, 14, 20], "circle-color": ["get", "color"],
      "circle-opacity": 0.18, "circle-blur": 0.4 } });
  map.addLayer({ id: "kems-hosp-dot", type: "circle", source: "kems-hosp",
    layout: { visibility: S.showHosp ? "visible" : "none" },
    paint: { "circle-radius": ["interpolate", ["linear"], ["zoom"], 9, 4.5, 14, 11], "circle-color": ["get", "color"],
      "circle-stroke-color": "#ffffff", "circle-stroke-width": ["interpolate", ["linear"], ["zoom"], 9, 1, 14, 2.2] } });
  map.addLayer({ id: "kems-hosp-h", type: "symbol", source: "kems-hosp", minzoom: 11.5,
    layout: { visibility: S.showHosp ? "visible" : "none", "text-field": "H", "text-font": FONT_BOLD,
      "text-size": ["interpolate", ["linear"], ["zoom"], 11.5, 8, 14, 13], "text-allow-overlap": true, "text-ignore-placement": true },
    paint: { "text-color": "#ffffff" } });
  map.addLayer({ id: "kems-hosp-label", type: "symbol", source: "kems-hosp", minzoom: 12.3,
    layout: { visibility: S.showHosp ? "visible" : "none", "text-field": ["format", ["get", "short"], { "font-scale": 1 }, "\n", {},
      ["get", "avail_txt"], { "font-scale": 0.85 }], "text-font": FONT_BOLD, "text-size": 11.5, "text-offset": [0, 1.5],
      "text-anchor": "top", "text-optional": true },
    paint: { "text-color": getTheme() === "light" || S.mode === "day" ? "#0f172a" : "#e6edf8",
      "text-halo-color": S.mode === "day" ? "#ffffff" : "rgba(5,9,17,0.9)", "text-halo-width": 1.6 } });

  if (!map.getLayer(fleet.id)) map.addLayer(fleet);
  toggle3DBuildings(map, S.show3d);
  updateHospitalSource();
  updateBlocks();
  updateHeat();
  updateBeacons();
  updateAlgPaths();
}

function updateHospitalSource() {
  const s = map?.getSource("kems-hosp");
  if (!s) return;
  s.setData({ type: "FeatureCollection", features: S.hospitals.map((x) => ({
    type: "Feature", geometry: { type: "Point", coordinates: [x.lng, x.lat] },
    properties: { id: x.id, short: x.short_name, avail_txt: `${x.available}/${x.total} free`,
      color: x.available === 0 ? "#ef4444" : x.available <= 1 ? "#f59e0b" : "#22c55e" } })) });
}

function updateHeat() {
  const s = map?.getSource("kems-heat");
  if (s) s.setData({ type: "FeatureCollection", features: (S.heat || []).map(([x, y, w]) => ({ type: "Feature", geometry: { type: "Point", coordinates: [x, y] }, properties: { w } })) });
}

function updateBeacons() {
  const s = map?.getSource("kems-beacons");
  if (!s) return;
  const feats = [];
  for (const m of S.missions.values()) {
    const e = m.data.emergency;
    if (m.phase === 0 || m.phase === "pickup") feats.push({ type: "Feature", geometry: circlePolygon([e.lng, e.lat], 7), properties: { color: e.color, height: 95 } });
    const d = m.data.destination;
    if (d) feats.push({ type: "Feature", geometry: circlePolygon([d.lng, d.lat], 7), properties: { color: "#22c55e", height: 80 } });
  }
  s.setData({ type: "FeatureCollection", features: feats });
}

// ================================================================= map events
function bindMap() {
  map.on("click", async (e) => {
    const hit = map.getLayer("kems-hosp-dot") && S.showHosp ? map.queryRenderedFeatures(e.point, { layers: ["kems-hosp-dot"] }) : [];
    if (S.blockTool) { addRoadBlock(e.lngLat); return; }
    if (hit.length) { hospitalPopup(hit[0].properties.id); return; }
    setLocation(e.lngLat.lat, e.lngLat.lng);
  });
  map.on("mouseenter", "kems-hosp-dot", () => { map.getCanvas().style.cursor = "pointer"; });
  map.on("mouseleave", "kems-hosp-dot", () => { map.getCanvas().style.cursor = S.blockTool ? "crosshair" : ""; });
  const toFree = (e) => { if (e.originalEvent && S.cam !== "free" && S.cam !== "overview" && S.selected) setCam("free"); };
  map.on("dragstart", toFree);
  map.on("rotatestart", toFree);
  map.on("pitchstart", (e) => { if (e.originalEvent && S.cam === "follow") setCam("free"); });
  // mouse wheel while following = move the camera closer / further (instead of breaking the follow)
  map.on("wheel", (e) => {
    if ((S.cam === "chase" || S.cam === "follow") && S.selected) {
      e.preventDefault();
      cam.zoomTarget = Math.max(14.2, Math.min(19.6, (cam.zoomTarget || map.getZoom()) - e.originalEvent.deltaY * 0.0025));
    }
  });
  map.on("zoom", () => {
    const low = map.getZoom() < fleet.minZoom3D;
    document.body.classList.toggle("lowzoom", low);
    for (const m of S.missions.values()) m.icon2d && (m.icon2d.style.display = low ? "grid" : "none");
  });
}

function hospitalPopup(id) {
  const x = S.hospitals.find((q) => q.id === id);
  if (!x) return;
  const sp = [...x.centres.map((s) => `<span class="c">${esc(S.meta.specialties[s] || s)} ★</span>`),
    ...x.departments.map((s) => `<span>${esc(S.meta.specialties[s] || s)}</span>`)].join("");
  new maplibregl.Popup({ offset: 14, maxWidth: "300px" }).setLngLat([x.lng, x.lat]).setHTML(`
    <div class="hosp-pop"><div class="t">${esc(x.name)}</div><div class="a">${esc(x.area || "")} · ${esc(x.category || "")}</div>
    <div>${x.available > 0 ? `<span class="badge green">${x.available}/${x.total} ambulances free</span>` : `<span class="badge red">All ${x.total} ambulances busy</span>`}
    ${x.general_er ? '<span class="badge blue">24/7 ER</span>' : '<span class="badge gray">Specialist only</span>'}</div>
    <div class="sp">${sp || '<span>General emergency</span>'}</div></div>`).addTo(map);
}

// ============================================================ location picking
async function setLocation(lat, lng, label) {
  S.loc = { lat, lng };
  if (!pickMarker) {
    const el = h("div", { class: "pick-marker" }, h("div", { class: "pin" }, h("i", { class: "ti ti-urgent" })), h("div", { class: "shadow" }));
    pickMarker = new maplibregl.Marker({ element: el, anchor: "bottom" });
  } else {
    const pin = pickMarker.getElement().querySelector(".pin");
    pin.style.animation = "none"; void pin.offsetWidth; pin.style.animation = "";
  }
  pickMarker.setLngLat([lng, lat]).addTo(map);
  const card = $("#locCard");
  card.className = "loc-card set";
  card.innerHTML = `<i class="ti ti-map-pin-filled"></i><div><b>${esc(label || "Locating…")}</b><span class="muted">${lat.toFixed(5)}, ${lng.toFixed(5)}</span></div>`;
  try {
    const r = await get(`/api/places/reverse?lat=${lat}&lng=${lng}`);
    if (S.loc?.lat !== lat) return;
    S.loc.area = [r.road, r.area].filter(Boolean).join(", ");
    card.innerHTML = `<i class="ti ti-map-pin-filled"></i><div><b>${esc(label || S.loc.area || "Karachi")}</b>
      <span class="muted">${r.road ? `On ${esc(r.road)} · ` : ""}${r.snap_m !== null ? `${Math.round(r.snap_m)} m from road` : ""}</span></div>`;
    map.getSource("kems-pick")?.setData(r.point ? { type: "Feature", geometry: { type: "LineString", coordinates: [[lng, lat], r.point] } }
      : { type: "FeatureCollection", features: [] });
    if (r.snap_m > 600) toast("Far from a road", `Nearest drivable road is ${Math.round(r.snap_m)} m away - the ambulance will stop there.`, "warn");
  } catch { /* offline */ }
}

function clearPick() {
  pickMarker?.remove();
  map.getSource("kems-pick")?.setData({ type: "FeatureCollection", features: [] });
  S.loc = null;
  const card = $("#locCard");
  card.className = "loc-card";
  card.innerHTML = '<i class="ti ti-hand-click"></i><div>Click anywhere on the map of Karachi to mark the accident.</div>';
}

// ============================================================ left panel UI
function bindUI() {
  $("#collapseLeft").onclick = () => { $("#panelLeft").classList.add("collapsed"); $("#openLeft").classList.remove("hidden"); };
  $("#openLeft").onclick = () => { $("#panelLeft").classList.remove("collapsed"); $("#openLeft").classList.add("hidden"); };
  $("#collapseRight").onclick = () => { $("#panelRight").classList.add("collapsed"); $("#openRight").classList.remove("hidden"); };
  $("#openRight").onclick = () => { $("#panelRight").classList.remove("collapsed"); $("#openRight").classList.add("hidden"); };

  const seg = (id, key) => $$(`#${id} button`).forEach((b) => b.addEventListener("click", () => {
    $$(`#${id} button`).forEach((x) => x.classList.toggle("on", x === b));
    S[key] = b.dataset.v;
  }));
  seg("algSeg", "alg"); seg("optSeg", "opt"); seg("trafficSeg", "traffic");

  $("#dispatchBtn").onclick = dispatch;
  $("#showSearch").onchange = (e) => { S.showSearch = e.target.checked; };
  $("#spSkip").onclick = () => { if (search.active) search.skip = true; };
  $("#randomLoc").onclick = randomLocation;
  $("#myLoc").onclick = () => {
    if (!navigator.geolocation) return toast("Location not available", "", "warn");
    navigator.geolocation.getCurrentPosition((p) => {
      const { latitude: lat, longitude: lng } = p.coords;
      if (lat < 24.74 || lat > 25.16 || lng < 66.82 || lng > 67.48) return toast("You are outside Karachi", "Pick a point on the map instead.", "warn");
      setLocation(lat, lng, "My location");
      map.flyTo({ center: [lng, lat], zoom: 15.5, pitch: 55 });
    }, () => toast("Location permission denied", "", "warn"));
  };

  const input = $("#placeSearch"), box = $("#searchResults");
  let results = [], active = -1;
  const run = debounce(async () => {
    const q = input.value.trim();
    if (q.length < 2) { box.classList.add("hidden"); return; }
    try { results = await get(`/api/places/search?q=${encodeURIComponent(q)}`); } catch { results = []; }
    active = -1;
    box.innerHTML = results.length ? "" : '<div class="empty" style="padding:14px">No place found</div>';
    results.forEach((r, i) => box.append(h("button", { type: "button", onclick: () => pick(i) },
      h("i", { class: "ti ti-map-pin" }), h("div", { class: "grow" }, h("div", {}, r.name),
        h("div", { class: "k" }, `${r.kind}${r.near ? " · near " + r.near : ""}`)))));
    box.classList.remove("hidden");
  }, 220);
  const pick = (i) => {
    const r = results[i];
    if (!r) return;
    box.classList.add("hidden");
    input.value = r.name;
    setLocation(r.lat, r.lng, r.name);
    map.flyTo({ center: [r.lng, r.lat], zoom: 15.2, pitch: 58, bearing: map.getBearing(), duration: 2200 });
  };
  input.addEventListener("input", run);
  input.addEventListener("keydown", (e) => {
    const btns = $$("button", box);
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      active = (active + (e.key === "ArrowDown" ? 1 : -1) + btns.length) % Math.max(btns.length, 1);
      btns.forEach((b, i) => b.classList.toggle("on", i === active));
    } else if (e.key === "Enter") { pick(active >= 0 ? active : 0); }
    else if (e.key === "Escape") box.classList.add("hidden");
  });
  document.addEventListener("click", (e) => { if (!e.target.closest(".search-wrap")) box.classList.add("hidden"); });

  const desc = $("#desc");
  desc.addEventListener("input", debounce(async () => {
    const text = desc.value.trim();
    const hint = $("#aiHint");
    if (text.length < 6) { hint.classList.add("hidden"); return; }
    try {
      const r = await post("/api/triage", { text });
      if (!r.ai) { hint.classList.add("hidden"); return; }
      const t = S.meta.types.find((x) => x.key === r.ai.type);
      hint.innerHTML = "";
      hint.append(h("i", { class: "ti ti-sparkles" }),
        h("div", {}, h("b", {}, `AI: ${t.label}`), ` · ${Math.round(r.ai.confidence * 100)}% sure`,
          r.flags.length ? h("div", { class: "muted" }, "Danger signs: " + r.flags.map((f) => S.meta.flags[f]).join(", ")) : null),
        S.type !== r.ai.type ? h("button", { class: "btn btn-sm", onclick: () => { selectType(r.ai.type); r.flags.forEach((f) => setFlag(f, true)); } }, "Use") : null);
      hint.classList.remove("hidden");
      r.flags.forEach((f) => setFlag(f, true));
    } catch { /* ignore */ }
  }, 380));

  // HUD controls
  $("#playBtn").onclick = togglePause;
  $("#speedRange").addEventListener("input", (e) => setSpeed(+e.target.value));
  $$("#camSeg button").forEach((b) => b.addEventListener("click", () => setCam(b.dataset.cam)));
  $("#cancelBtn").onclick = cancelSelected;

  // map tools
  $$("#mapTools [data-mode]").forEach((b) => b.addEventListener("click", () => switchMode(b.dataset.mode)));
  $("#btn3d").onclick = () => {
    S.show3d = !S.show3d;
    $("#btn3d").classList.toggle("on", S.show3d);
    toggle3DBuildings(map, S.show3d);
    if (!S.show3d) map.easeTo({ pitch: 0, bearing: 0, duration: 900 }); else map.easeTo({ pitch: 55, duration: 900 });
  };
  $("#btnHosp").onclick = () => {
    S.showHosp = !S.showHosp;
    $("#btnHosp").classList.toggle("on", S.showHosp);
    for (const id of ["kems-hosp-halo", "kems-hosp-dot", "kems-hosp-h", "kems-hosp-label"]) map.getLayer(id) && map.setLayoutProperty(id, "visibility", S.showHosp ? "visible" : "none");
  };
  $("#btnHeat").onclick = () => {
    S.showHeat = !S.showHeat;
    $("#btnHeat").classList.toggle("on", S.showHeat);
    map.getLayer("kems-heat") && map.setLayoutProperty("kems-heat", "visibility", S.showHeat ? "visible" : "none");
    if (S.showHeat && !S.heat.length) toast("Heatmap is empty", "It fills up as emergencies are reported (Admin → demo data adds history).", "info");
  };
  $("#btnBlock").onclick = () => setBlockTool(!S.blockTool);
  $("#btnHome").onclick = () => { setCam("free"); map.flyTo({ center: KARACHI_CENTER, zoom: 11.4, pitch: 50, bearing: -17, duration: 2000, padding: noPad() }); };

  $$("#tabs button").forEach((b) => b.addEventListener("click", () => showTab(b.dataset.tab)));

  document.addEventListener("keydown", (e) => {
    if (e.target.closest("input, textarea")) return;
    if (e.code === "Space") { e.preventDefault(); togglePause(); }
    if (e.key === "Escape") setBlockTool(false);
  });
  window.addEventListener("themechange", (e) => {
    if (S.mode !== "satellite") switchMode(e.detail === "light" ? "day" : "night");
    renderCharts();
  });
}

function renderMeta() {
  const m = S.meta;
  const grid = $("#typeGrid");
  grid.innerHTML = "";
  for (const t of m.types) {
    grid.append(h("button", { class: "type-tile", type: "button", style: `--c:${t.color}`, title: `${t.label} → ${t.specialty_label}`,
      "data-type": t.key, onclick: () => selectType(S.type === t.key ? null : t.key) }, h("i", { class: `ti ti-${t.icon}` }), t.label.split(" / ")[0]));
  }
  const fr = $("#flagRow");
  fr.innerHTML = "";
  const icons = { unconscious: "zzz", not_breathing: "lungs-off", heavy_bleeding: "droplet-filled" };
  for (const [k, label] of Object.entries(m.flags)) {
    fr.append(h("button", { class: "chip", type: "button", "data-flag": k, onclick: () => setFlag(k, !S.flags.has(k)) },
      h("i", { class: `ti ti-${icons[k] || "alert-triangle"}` }), label));
  }
  $("#numbers").innerHTML = m.emergency_numbers.map((n) => `<span>${esc(n.name)} <b>${esc(n.number)}</b></span>`).join("");
  const tr = m.traffic;
  $("#stTraffic").textContent = tr.label;
  $("#stClock").textContent = `Karachi ${tr.karachi_time}`;
  renderAgentsEmpty();
  for (const [tab, html] of Object.entries(EMPTY_TABS)) if (!S.selected) $(`#tab-${tab}`).innerHTML = html;
}

function selectType(key) {
  S.type = key;
  $$("#typeGrid .type-tile").forEach((b) => b.classList.toggle("on", b.dataset.type === key));
  renderSpecBox();
}
function setFlag(k, on) {
  on ? S.flags.add(k) : S.flags.delete(k);
  $$("#flagRow .chip").forEach((b) => b.classList.toggle("on", S.flags.has(b.dataset.flag)));
}

function renderSpecBox() {
  const box = $("#specBox");
  const g = S.guide.find((x) => x.key === S.type);
  if (!g) { box.classList.add("hidden"); return; }
  const centres = g.centres.map((c) => `<span title="${esc(c.name)}">${esc(c.short_name)}</span>`).join("");
  const deps = g.specialty === "emergency" ? "" : g.departments.slice(0, 6).map((c) => `<span class="dep">${esc(c.short_name)}</span>`).join("");
  box.innerHTML = `<div class="t"><i class="ti ti-${g.icon}" style="color:${g.color}"></i>${esc(g.label)} → ${esc(g.specialty_label)}</div>
    ${g.specialty === "emergency" ? '<div class="muted">Any 24/7 emergency department - the agent picks the nearest by road.</div>'
      : `<div class="hs">${centres || '<span class="dep">No dedicated centre - departments only</span>'}${deps}</div>`}
    <div class="why">${esc(g.why)} · Priority ${esc(g.priority)} · golden time ${g.golden_min} min</div>`;
  box.classList.remove("hidden");
}

async function randomLocation() {
  for (let i = 0; i < 6; i++) {
    const lat = 24.84 + Math.random() * 0.15, lng = 66.98 + Math.random() * 0.22;
    try {
      const r = await get(`/api/places/reverse?lat=${lat}&lng=${lng}`);
      if (r.snap_m !== null && r.snap_m < 120) {
        setLocation(lat, lng);
        map.flyTo({ center: [lng, lat], zoom: 15, pitch: 58, bearing: Math.random() * 60 - 30, duration: 2400, padding: noPad() });
        return;
      }
    } catch { break; }
  }
  toast("Try again", "Could not find a street there.", "warn");
}

// ================================================================== dispatch
async function dispatch() {
  if (!S.meta?.db?.ok) return toast("Database not connected", "Run setup.bat first.", "error");
  if (!S.loc) return toast("Where is the emergency?", "Click on the map or search an area first.", "warn");
  const description = $("#desc").value.trim();
  if (!S.type && !description) return toast("What happened?", "Choose an emergency type or describe it.", "warn");
  const btn = $("#dispatchBtn");
  btn.disabled = true;
  btn.classList.add("busy");
  btn.querySelector("span").textContent = "AI agents are deciding…";
  showTab("agents");
  $("#tab-agents").innerHTML = `<div class="empty"><div class="spinner dark" style="margin:0 auto 12px;width:28px;height:28px"></div>
    Triage, hospital and dispatch agents are working…</div>`;
  try {
    const res = await post("/api/emergencies", {
      lat: S.loc.lat, lng: S.loc.lng, type: S.type, description, flags: [...S.flags],
      algorithm: S.alg, optimize: S.opt, traffic: S.traffic === "live" ? null : S.traffic });
    clearPick();
    $("#desc").value = "";
    $("#aiHint").classList.add("hidden");
    setFlag("unconscious", false); setFlag("not_breathing", false); setFlag("heavy_bleeding", false);
    if (res.queued) {
      renderAgents({ trace: res.trace, triage: res.triage, data: null });
      toast("All ambulances are busy", "The emergency is queued and will be dispatched automatically.", "warn", 7000);
    } else {
      const m = addMission(res.mission, res);
      if (S.showSearch && res.search?.to_scene) {
        selectMission(m.id, false);
        playSearch(m, 0, () => setCam("chase"));
      } else selectMission(m.id, true);
      const t = res.triage;
      toast(`${m.data.ambulance.code} dispatched`, `${t.label} · ${m.data.destination.short_name} · ETA ${fmtMin(m.data.eta_to_scene_s)} to patient`, "success");
    }
    refreshStats();
    reloadHospitals();
  } catch (e) {
    toast("Dispatch failed", e.message, "error", 7000);
    renderAgentsEmpty();
  } finally {
    btn.disabled = false;
    btn.classList.remove("busy");
    btn.querySelector("span").textContent = "Dispatch ambulance";
  }
}

async function reloadHospitals() {
  try { S.hospitals = await get("/api/hospitals"); updateHospitalSource(); } catch { /* ignore */ }
}

// ================================================================= missions
function legId(m, leg) { return `kems-m${m.id}-l${leg}`; }

function addMission(data, extra) {
  if (S.missions.has(data.dispatch_id)) return S.missions.get(data.dispatch_id);
  const m = {
    id: data.dispatch_id, data, legs: data.legs.map((r) => new RouteMotion(r)),
    phase: data.status === "transporting" ? 1 : data.sim.phase === 1 ? 1 : 0,
    t: data.sim.progress_s || 0, wait: 0, heading: 0, roll: 0, wheel: 0, lastDist: 0, lastSpeed: 0,
    extra, lastReport: 0, gradAt: 0, rerouting: false, sample: null, legDone: [0, 0],
  };
  if (data.status === "on_scene") { m.phase = "pickup"; m.wait = PICKUP_REAL_S; }
  const legIdx = m.phase === 1 ? 1 : 0;
  const leg = m.legs[legIdx];
  m.t = Math.min(m.t, leg.T - 0.1);
  const s = leg.sample(m.t);
  m.heading = leg.headingAt(s.dist) ?? 0;
  m.lastDist = s.dist;
  m.sample = s;

  const e = data.emergency;
  const accEl = h("div", { class: "acc-marker", style: `--c:${e.color}`, title: e.label },
    h("div", { class: "ring" }), h("div", { class: "ring r2" }), h("div", { class: "core" }, h("i", { class: `ti ti-${e.icon}` })),
    h("div", { class: "tag" }, `${e.label.split(" / ")[0]} · ${e.priority}`));
  accEl.addEventListener("click", (ev) => { ev.stopPropagation(); selectMission(m.id, true); });
  m.accMarker = new maplibregl.Marker({ element: accEl, anchor: "center" }).setLngLat([e.lng, e.lat]).addTo(map);
  if (data.destination) {
    const dEl = h("div", { class: "dest-marker" }, h("div", { class: "core" }, "H"), h("div", { class: "tag" }, data.destination.short_name));
    m.destMarker = new maplibregl.Marker({ element: dEl, anchor: "center" }).setLngLat([data.destination.lng, data.destination.lat]).addTo(map);
  }
  const icon2d = h("div", { class: "veh-2d", html: AMB_SVG });
  icon2d.style.display = map.getZoom() < fleet.minZoom3D ? "grid" : "none";
  const label = h("div", { class: "veh-label" }, h("span", { class: "lights" }), data.ambulance?.code || "AMB", h("span", { class: "sp" }, ""));
  const wrap = h("div", { style: "display:flex;flex-direction:column;align-items:center" }, label, icon2d);
  wrap.addEventListener("click", (ev) => { ev.stopPropagation(); selectMission(m.id, true); });
  m.label = label; m.icon2d = icon2d;
  m.vehMarker = new maplibregl.Marker({ element: wrap, anchor: "center", offset: [0, -10] }).setLngLat([s.lng, s.lat]).addTo(map);

  S.missions.set(m.id, m);
  if (map.isStyleLoaded()) addMissionLayers(m);
  fleet.upsert(m.id, { lng: s.lng, lat: s.lat, heading: m.heading });
  updateBeacons();
  renderDock();
  return m;
}

function addMissionLayers(m) {
  const before = anchorLayerId(map);
  m.legs.forEach((leg, i) => {
    const id = legId(m, i);
    if (map.getSource(id)) return;
    map.addSource(id, { type: "geojson", lineMetrics: true, data: { type: "Feature", geometry: { type: "LineString", coordinates: leg.c } } });
    map.addLayer({ id: `${id}-casing`, type: "line", source: id, layout: { "line-cap": "round", "line-join": "round" },
      paint: { "line-color": "#050a14", "line-opacity": 0.55, "line-width": ["interpolate", ["linear"], ["zoom"], 10, 6, 16, 17, 19, 34] } }, before);
    map.addLayer({ id: `${id}-glow`, type: "line", source: id, layout: { "line-cap": "round", "line-join": "round" },
      paint: { "line-color": LEG_COLOR[i], "line-opacity": 0.32, "line-blur": 7, "line-width": ["interpolate", ["linear"], ["zoom"], 10, 12, 16, 26, 19, 46] } }, before);
    map.addLayer({ id: `${id}-main`, type: "line", source: id, layout: { "line-cap": "round", "line-join": "round" },
      paint: { "line-width": ["interpolate", ["linear"], ["zoom"], 10, 3.2, 16, 9, 19, 20], "line-gradient": gradient(LEG_COLOR[i], 0) } }, before);
    map.addLayer({ id: `${id}-arrows`, type: "symbol", source: id, minzoom: 13,
      layout: { "symbol-placement": "line", "symbol-spacing": 70, "icon-image": "kems-arrow", "icon-size": ["interpolate", ["linear"], ["zoom"], 13, 0.45, 18, 0.9],
        "icon-allow-overlap": true, "icon-ignore-placement": true, "icon-rotation-alignment": "map" },
      paint: { "icon-opacity": 0.85 } }, before);
  });
  styleLegs(m);
}

function gradient(color, p) {
  if (p <= 0.0005) return ["interpolate", ["linear"], ["line-progress"], 0, color, 1, color];
  if (p >= 0.9995) return ["interpolate", ["linear"], ["line-progress"], 0, DONE_COLOR, 1, DONE_COLOR];
  return ["step", ["line-progress"], DONE_COLOR, p, color];
}

function styleLegs(m) {
  const cur = m.phase === 1 || m.phase === "handover" ? 1 : 0;
  for (let i = 0; i < 2; i++) {
    const id = legId(m, i);
    if (!map.getLayer(`${id}-main`)) continue;
    const future = i > cur, past = i < cur;
    const op = future ? 0.38 : 1;
    map.setPaintProperty(`${id}-main`, "line-opacity", op);
    map.setPaintProperty(`${id}-glow`, "line-opacity", future || past ? 0.06 : 0.32);
    map.setPaintProperty(`${id}-arrows`, "icon-opacity", future || past ? 0.0 : 0.85);
    map.setPaintProperty(`${id}-main`, "line-gradient", gradient(LEG_COLOR[i], past ? 1 : future ? 0 : m.legs[i].D ? m.lastDist / m.legs[i].D : 0));
  }
}

function removeMission(id) {
  const m = S.missions.get(id);
  if (!m) return;
  for (let i = 0; i < 2; i++) {
    const lid = legId(m, i);
    for (const suf of ["-arrows", "-main", "-glow", "-casing"]) map.getLayer(lid + suf) && map.removeLayer(lid + suf);
    map.getSource(lid) && map.removeSource(lid);
  }
  m.accMarker?.remove(); m.destMarker?.remove(); m.vehMarker?.remove();
  fleet.remove(id);
  S.missions.delete(id);
  S.compare.delete(id);
  if (S.selected === id) {
    const next = [...S.missions.keys()].pop();
    if (next) selectMission(next, false); else { S.selected = null; $("#hud").classList.add("hidden"); $("#minimapBox").classList.add("hidden"); setCam("free"); updateAlgPaths(); }
  }
  updateBeacons();
  renderDock();
}

function selectMission(id, moveCamera = true) {
  const m = S.missions.get(id);
  if (!m) return;
  S.selected = id;
  $("#hud").classList.remove("hidden");
  renderDock();
  renderAgents(m);
  renderHospitals(m);
  renderSteps(m, true);
  if (S.tab === "routes") renderRoutes(m);
  updateAlgPaths();
  ensureMinimap(m);
  if (moveCamera) introCamera(id);
}

/** Show the whole route first, then drop into the game chase camera. */
function introCamera(id) {
  setCam("overview");
  clearTimeout(S.chaseTimer);
  S.chaseTimer = setTimeout(() => { if (S.selected === id && S.cam === "overview") setCam("chase"); }, 2800);
}

function renderDock() {
  const dock = $("#missionsDock");
  dock.innerHTML = "";
  for (const m of S.missions.values()) {
    const e = m.data.emergency;
    const ph = m.phase === 0 ? "→ patient" : m.phase === "pickup" ? "on scene" : m.phase === 1 ? `→ ${m.data.destination?.short_name}` : "arrived";
    dock.append(h("div", { class: `mchip ${S.selected === m.id ? "on" : ""}`, onclick: () => selectMission(m.id, true) },
      h("div", { class: "ic", style: `background:${e.color}` }, h("i", { class: `ti ti-${e.icon}` })),
      h("div", {}, h("b", {}, m.data.ambulance?.code || "AMB"), h("div", { class: "ph" }, ph))));
  }
}

// ======================================================= animation main loop
let last = performance.now(), hudAt = 0, stepsAt = 0, miniAt = 0;
function frame(now) {
  const dt = Math.min(0.1, (now - last) / 1000);
  last = now;
  const simDt = S.paused ? 0 : dt * SPEEDS[S.speedIdx];
  for (const m of [...S.missions.values()]) advance(m, dt, simDt, now);
  updateCamera(dt, now);
  if (now - hudAt > 90) { hudAt = now; updateHUD(); }
  if (now - stepsAt > 600) { stepsAt = now; const m = S.missions.get(S.selected); if (m && S.tab === "steps") renderSteps(m, false); }
  if (now - miniAt > 200) { miniAt = now; updateMinimap(); }
  requestAnimationFrame(frame);
}

function advance(m, dt, simDt, now) {
  if (m.searching) return;  // the route search animation is still running
  if (m.rerouting) simDt = 0;
  if (m.phase === "pickup" || m.phase === "handover") {
    if (!S.paused) m.wait -= dt;
    if (m.wait <= 0) {
      if (m.phase === "pickup") {
        m.phase = 1; m.t = 0; m.lastDist = 0;
        styleLegs(m); updateBeacons(); renderDock();
        reportStatus(m, "transporting", null);
        if (S.selected === m.id) renderSteps(m, true);
      } else {
        m.phase = "done";
        reportStatus(m, "completed", m.legDone[1]);
        const total = m.legDone[0] + PICKUP_SIM_S + m.legDone[1];
        toast(`Patient delivered · ${m.data.destination?.short_name}`, `${m.data.ambulance?.code} completed the mission in ${fmtMin(total)} (simulated). Ambulance is free again.`, "success", 6000);
        setTimeout(() => removeMission(m.id), 1800);
      }
    }
    return;
  }
  if (m.phase !== 0 && m.phase !== 1) return;
  const leg = m.legs[m.phase];
  m.t += simDt;
  const s = leg.sample(m.t);
  const hd = leg.headingAt(s.dist);
  const prev = m.heading;
  if (hd !== null) m.heading = lerpAngle(m.heading, hd, 1 - Math.exp(-(dt * 5 + simDt * 2.2)));
  const turnRate = simDt > 0 ? angleDiff(prev, m.heading) / simDt : 0;
  const targetRoll = Math.max(-0.07, Math.min(0.07, -turnRate * s.speed * 0.00045));
  m.roll += (targetRoll - m.roll) * Math.min(1, dt * 6);
  m.wheel += (s.dist - m.lastDist) / 0.44;
  const braking = simDt > 0 && (m.lastSpeed - s.speed) / simDt > 0.25;
  m.lastDist = s.dist;
  m.lastSpeed = s.speed;
  m.sample = s;
  fleet.upsert(m.id, { lng: s.lng, lat: s.lat, heading: m.heading, roll: m.roll, wheel: m.wheel, braking, visible: true });
  m.vehMarker.setLngLat([s.lng, s.lat]);
  if (m.icon2d.style.display !== "none") m.icon2d.firstChild.style.transform = `rotate(${m.heading - map.getBearing()}deg)`;
  if (now - m.gradAt > 70) {
    m.gradAt = now;
    const id = `${legId(m, m.phase)}-main`;
    map.getLayer(id) && map.setPaintProperty(id, "line-gradient", gradient(LEG_COLOR[m.phase], leg.D ? s.dist / leg.D : 1));
    m.label.lastChild.textContent = `${Math.round(s.speed * 3.6)} km/h`;
  }
  if (now - m.lastReport > 3000 && !S.paused) {
    m.lastReport = now;
    post(`/api/dispatches/${m.id}/progress`, { phase: m.phase, progress_s: m.t }).catch(() => {});
  }
  if (s.done) {
    m.legDone[m.phase] = leg.T;
    if (m.phase === 0) {
      m.phase = "pickup"; m.wait = PICKUP_REAL_S;
      reportStatus(m, "on_scene", leg.T);
      toast(`${m.data.ambulance?.code} reached the patient`, `${m.data.emergency.area || ""} · response time ${fmtMin(leg.T)}`, "info");
      styleLegs(m); renderDock();
      // while paramedics load the patient, show the search for the nearest route to the hospital
      if (S.showSearch && S.selected === m.id && m.extra?.search?.to_hospital) {
        const back = S.cam;
        playSearch(m, 1, () => { if (back === "chase" || back === "follow") setCam(back); });
      }
    } else {
      m.phase = "handover"; m.wait = HANDOVER_REAL_S;
      styleLegs(m); updateBeacons(); renderDock();
    }
  }
}

// ====================================================== live route search
const ALG_INFO = {
  astar: { title: "A* route search", formula: "f(n) = g(n) + h(n) · g = travel time so far · h = straight-line distance ÷ max speed", color: "#22c55e" },
  ucs: { title: "Uniform Cost Search", formula: "f(n) = g(n) · always expand the cheapest travel time so far", color: "#a78bfa" },
  bfs: { title: "Breadth-First Search", formula: "FIFO queue · expand by number of road segments, ignores time", color: "#f59e0b" },
  greedy: { title: "Greedy Best-First", formula: "f(n) = h(n) · always expand the intersection closest to the goal", color: "#ec4899" },
};
const search = { active: false, skip: false };
const CLEAR = "rgba(0,0,0,0)";

/** Animate how the algorithm explored Karachi's roads, then draw the route it found (parent pointers). */
function playSearch(m, legIdx, done) {
  const data = m.extra?.search?.[legIdx ? "to_hospital" : "to_scene"];
  const src = map.getSource("kems-search");
  if (!data?.explored?.length || !src) { done && done(); return; }
  const info = ALG_INFO[data.algorithm] || ALG_INFO.astar;
  const color = info.color;
  const id = legId(m, legIdx);
  const leg = m.legs[legIdx];
  m.searching = true;
  search.active = true;
  search.skip = false;

  const stride = data.total / data.explored.length;
  src.setData({ type: "FeatureCollection", features: data.explored.map((p, j) => ({
    type: "Feature", geometry: { type: "Point", coordinates: p }, properties: { k: Math.round(j * stride) } })) });
  for (const l of ["kems-search", "kems-search-glow"]) map.setPaintProperty(l, "circle-color", color);
  const hideRoute = () => {
    if (!map.getLayer(`${id}-main`)) return;
    map.setPaintProperty(`${id}-main`, "line-gradient", ["interpolate", ["linear"], ["line-progress"], 0, CLEAR, 1, CLEAR]);
    map.setPaintProperty(`${id}-main`, "line-opacity", 1);
    map.setPaintProperty(`${id}-glow`, "line-opacity", 0);
    map.setPaintProperty(`${id}-arrows`, "icon-opacity", 0);
  };
  hideRoute();

  // camera: show the whole area the search covered
  const pts = [...data.explored, leg.c[0], leg.c[leg.c.length - 1]];
  const b = pts.reduce((bb, p) => bb.extend(p), new maplibregl.LngLatBounds(pts[0], pts[0]));
  setCam("free");
  map.fitBounds(b, { padding: sidePad(), pitch: 38, bearing: map.getBearing(), duration: 1100, maxZoom: 15.2 });

  // panel
  const panel = $("#searchPanel");
  panel.style.setProperty("--sp", color);
  $("#spTitle").textContent = info.title;
  $("#spSub").textContent = legIdx ? `Patient → ${m.data.destination?.short_name || "hospital"} · nearest route to hospital`
    : `${m.data.base?.short_name || "Ambulance base"} → patient · nearest route for the ambulance`;
  $("#spFormula").textContent = info.formula;
  $("#spBadge").textContent = "SEARCHING";
  $("#spBadge").classList.remove("done");
  $("#spRoute").textContent = "—";
  panel.classList.remove("hidden");
  const stepsEl = $$("#spSteps div");
  const setStep = (s) => stepsEl.forEach((el, i) => { el.classList.toggle("on", i === s); el.classList.toggle("ok", i < s); });
  setStep(0);

  const EXPLORE = 3800, REVEAL = 1300, HOLD = 900;
  const t0 = performance.now() + 700;  // let the camera settle first
  let phase = "explore", tReveal = 0;
  const tick = (now) => {
    if (search.skip && phase === "explore") { phase = "reveal"; tReveal = now - REVEAL; }
    if (phase === "explore") {
      const f = Math.max(0, Math.min(1, (now - t0) / EXPLORE));
      const e = f * f * (3 - 2 * f);
      const K = Math.round(data.total * e);
      for (const l of ["kems-search", "kems-search-glow"]) map.setFilter(l, ["<=", ["get", "k"], K]);
      $("#spNodes").textContent = fmtNum(K);
      $("#spFrontier").textContent = fmtNum(Math.round(data.max_frontier * Math.min(1, e * 1.6)));
      $("#spMs").textContent = `${Math.round(data.runtime_ms * e)} ms`;
      $("#spBar").style.width = `${e * 100}%`;
      if (f > 0) setStep(1);
      if (f >= 1) { phase = "reveal"; tReveal = now; setStep(2); $("#spBadge").textContent = "GOAL FOUND"; }
    } else if (phase === "reveal") {
      const r = Math.min(1, (now - tReveal) / REVEAL);
      setStep(3);
      for (const l of ["kems-search", "kems-search-glow"]) map.setFilter(l, ["<=", ["get", "k"], data.total]);
      $("#spNodes").textContent = fmtNum(data.total);
      $("#spMs").textContent = `${Math.round(data.runtime_ms)} ms`;
      $("#spFrontier").textContent = fmtNum(data.max_frontier);
      $("#spBar").style.width = "100%";
      // the path is traced backwards from the goal using parent pointers
      if (map.getLayer(`${id}-main`)) map.setPaintProperty(`${id}-main`, "line-gradient",
        r >= 1 ? ["interpolate", ["linear"], ["line-progress"], 0, LEG_COLOR[legIdx], 1, LEG_COLOR[legIdx]]
          : ["step", ["line-progress"], CLEAR, Math.max(0.0001, 1 - r), LEG_COLOR[legIdx]]);
      if (r >= 1) {
        phase = "hold"; tReveal = now;
        $("#spRoute").textContent = `${fmtKm(data.distance_m)} · ${fmtMin(data.duration_s)}`;
        $("#spBadge").textContent = "ROUTE READY";
        $("#spBadge").classList.add("done");
        stepsEl.forEach((el) => { el.classList.remove("on"); el.classList.add("ok"); });
      }
    } else if (now - tReveal > HOLD) {
      src.setData({ type: "FeatureCollection", features: [] });
      panel.classList.add("hidden");
      m.searching = false;
      search.active = false;
      styleLegs(m);
      done && done();
      return;
    }
    requestAnimationFrame(tick);
  };
  requestAnimationFrame(tick);
}

async function reportStatus(m, status, simSeconds) {
  try {
    const r = await post(`/api/dispatches/${m.id}/status`, { status, sim_seconds: simSeconds });
    for (const nm of r.new_missions || []) {
      addMission(nm, null);
      toast("Queued emergency dispatched", `${nm.ambulance?.code} is now going to ${nm.emergency.area || "the patient"}.`, "info");
    }
    if (status === "completed") { refreshStats(); reloadHospitals(); }
  } catch { /* network hiccup - fleet monitor will fix */ }
}

// ===================================================================== HUD
function remaining(m) {
  const T0 = m.legs[0].T, T1 = m.legs[1].T;
  if (m.phase === 0) return { leg: T0 - m.t, total: T0 - m.t + PICKUP_SIM_S + T1, elapsed: m.t };
  if (m.phase === "pickup") return { leg: 0, total: PICKUP_SIM_S * Math.max(0, m.wait / PICKUP_REAL_S) + T1, elapsed: m.legDone[0] + PICKUP_SIM_S * (1 - m.wait / PICKUP_REAL_S) };
  if (m.phase === 1) return { leg: T1 - m.t, total: T1 - m.t, elapsed: m.legDone[0] + PICKUP_SIM_S + m.t };
  return { leg: 0, total: 0, elapsed: m.legDone[0] + PICKUP_SIM_S + m.legDone[1] };
}

function updateHUD() {
  const m = S.missions.get(S.selected);
  if (!m) return;
  const legIdx = m.phase === 1 || m.phase === "handover" ? 1 : 0;
  const leg = m.legs[legIdx];
  const s = m.sample || leg.sample(0);
  const steps = leg.route.steps || [];
  const k = leg.stepIndex(s.dist);
  const st = steps[k];
  const phaseEl = $("#hudPhase");
  phaseEl.className = "phase" + (m.phase === "pickup" ? " pickup" : legIdx ? " leg1" : "");
  $("#hudTurnIcon").className = "turn-icon" + (legIdx ? " leg1" : "");
  if (m.phase === "pickup") {
    $("#hudPhaseTxt").textContent = "On scene · paramedics stabilising patient";
    $("#hudTurnIcon").innerHTML = '<i class="ti ti-first-aid-kit"></i>';
    $("#hudTurnDist").textContent = "Loading patient";
    $("#hudInstr").textContent = `${m.data.emergency.label} · ${m.data.emergency.area || ""}`;
    $("#hudThen").textContent = `Next: drive to ${m.data.destination?.name || "hospital"}`;
  } else if (m.phase === "handover" || m.phase === "done") {
    $("#hudPhaseTxt").textContent = `Arrived at ${m.data.destination?.short_name}`;
    $("#hudTurnIcon").innerHTML = '<i class="ti ti-building-hospital"></i>';
    $("#hudTurnDist").textContent = "Handing over";
    $("#hudInstr").textContent = `Patient handed to ${m.data.destination?.name} emergency team`;
    $("#hudThen").textContent = "";
  } else {
    $("#hudPhaseTxt").textContent = legIdx ? `To ${m.data.destination?.short_name} · 2/2` : "To patient · 1/2";
    $("#hudTurnIcon").innerHTML = `<i class="ti ti-${stepIcon(st)}"></i>`;
    $("#hudTurnDist").textContent = st ? fmtKm(Math.max(0, st.at_m - s.dist)) : "—";
    $("#hudInstr").textContent = st ? st.text : "—";
    const nx = steps[k + 1];
    $("#hudThen").textContent = nx ? `Then ${nx.text.charAt(0).toLowerCase()}${nx.text.slice(1)}` : leg.route.summary || "";
  }
  const r = remaining(m);
  $("#hudEta").textContent = fmtClock(r.leg);
  $("#hudDist").textContent = fmtKm(m.phase === 0 || m.phase === 1 ? leg.D - s.dist : 0);
  $("#hudTotal").textContent = fmtClock(r.total);
  const speed = m.phase === 0 || m.phase === 1 ? s.speed * 3.6 : 0;
  $("#hudSpeed").textContent = Math.round(S.paused ? 0 : speed);
  $("#speedArc").setAttribute("stroke-dasharray", `${Math.min(146, (speed / 90) * 146)} 195`);
  const golden = m.data.emergency.golden_min * 60 - r.elapsed;
  const gb = $("#hudGoldenBox");
  gb.classList.toggle("hidden", m.data.emergency.priority !== "P1");
  $("#hudGolden").textContent = golden > 0 ? fmtClock(golden) : "passed";
  const T0 = m.legs[0].T, T1 = m.legs[1].T, tot = T0 + T1;
  const p0 = m.phase === 0 ? m.t : T0, p1 = m.phase === 1 ? m.t : (m.phase === "handover" || m.phase === "done") ? T1 : 0;
  $("#hudBar").style.width = `${(p0 / tot) * 100}%`;
  $("#hudBar2").style.width = `${(p1 / tot) * 100}%`;
  $("#playBtn").innerHTML = `<i class="ti ti-player-${S.paused ? "play" : "pause"}"></i>`;
}

function togglePause() { S.paused = !S.paused; updateHUD(); }
function setSpeed(i) { S.speedIdx = i; $("#speedLbl").textContent = `${SPEEDS[i]}×`; }

async function cancelSelected() {
  const m = S.missions.get(S.selected);
  if (!m || !confirm(`Cancel mission of ${m.data.ambulance?.code}? The ambulance becomes free.`)) return;
  try {
    const r = await post(`/api/dispatches/${m.id}/cancel`, {});
    removeMission(m.id);
    for (const nm of r.new_missions || []) addMission(nm, null);
    toast("Mission cancelled", "Ambulance released.", "info");
    refreshStats(); reloadHospitals();
  } catch (e) { toast("Cancel failed", e.message, "error"); }
}

// ================================================================== camera
function noPad() { return { top: 0, bottom: 0, left: 0, right: 0 }; }
function sidePad() {
  const W = innerWidth;
  const left = $("#panelLeft").classList.contains("collapsed") || W < 980 ? 40 : $("#panelLeft").offsetWidth + 40;
  const right = $("#panelRight").classList.contains("collapsed") || W < 980 ? 60 : $("#panelRight").offsetWidth + 90;
  return { left, right, top: 120, bottom: $("#hud").classList.contains("hidden") ? 60 : 230 };
}

function setCam(mode) {
  S.cam = mode;
  $$("#camSeg button").forEach((b) => b.classList.toggle("on", b.dataset.cam === mode));
  const m = S.missions.get(S.selected);
  if (mode === "free") { map.setPadding(noPad()); return; }
  if (!m) return;
  const s = m.sample;
  if (mode === "overview") {
    const pts = [...m.legs[0].c, ...m.legs[1].c];
    const b = pts.reduce((bb, p) => bb.extend(p), new maplibregl.LngLatBounds(pts[0], pts[0]));
    map.setPadding(noPad());
    map.fitBounds(b, { padding: sidePad(), pitch: 48, bearing: -12, duration: 1800, maxZoom: 15.5 });
  } else if (mode === "chase" || mode === "follow") {
    const chase = mode === "chase";
    S.camEaseUntil = performance.now() + 1700;
    cam.lng = s.lng; cam.lat = s.lat; cam.bearing = chase ? m.heading : map.getBearing();
    cam.zoomTarget = chase ? 17.4 : 15.8;
    map.easeTo({ center: [s.lng, s.lat], zoom: cam.zoomTarget, pitch: chase ? 66 : 48, bearing: cam.bearing, duration: 1600,
      padding: chase ? { top: innerHeight * 0.36, bottom: 0, left: 0, right: 0 } : noPad() });
  }
}

function updateCamera(dt, now) {
  if (S.cam !== "chase" && S.cam !== "follow") return;
  if (now < S.camEaseUntil) return;
  const m = S.missions.get(S.selected);
  if (!m?.sample) return;
  const s = m.sample;
  if (!cam.lng) { cam.lng = s.lng; cam.lat = s.lat; cam.bearing = map.getBearing(); }
  const f = 1 - Math.exp(-dt * 7);
  cam.lng += (s.lng - cam.lng) * f;
  cam.lat += (s.lat - cam.lat) * f;
  const z = map.getZoom();
  const zoom = cam.zoomTarget ? z + (cam.zoomTarget - z) * (1 - Math.exp(-dt * 5)) : z;
  if (S.cam === "chase") {
    cam.bearing = lerpAngle(cam.bearing, m.heading, 1 - Math.exp(-dt * 2.6));
    map.jumpTo({ center: [cam.lng, cam.lat], bearing: cam.bearing, zoom, pitch: Math.max(map.getPitch(), 60) });
  } else {
    map.jumpTo({ center: [cam.lng, cam.lat], zoom });
  }
}

// ================================================================ minimap
async function ensureMinimap(m) {
  $("#minimapBox").classList.remove("hidden");
  if (!mini) {
    try {
      const { buildStyle } = await import("./map3d.js");
      const st = await buildStyle(S.mode === "day" ? "day" : "night");
      st.layers = st.layers.filter((l) => l.type !== "symbol" && l.type !== "fill-extrusion");
      delete st.sky;
      mini = new maplibregl.Map({ container: "minimap", style: st, center: [m.sample.lng, m.sample.lat], zoom: 12.6, interactive: false,
        attributionControl: false, fadeDuration: 0 });
      mini.on("load", () => {
        mini.addSource("r", { type: "geojson", data: { type: "FeatureCollection", features: [] } });
        mini.addSource("v", { type: "geojson", data: { type: "FeatureCollection", features: [] } });
        mini.addLayer({ id: "r", type: "line", source: "r", paint: { "line-color": ["get", "c"], "line-width": 3 } });
        mini.addLayer({ id: "v2", type: "circle", source: "v", paint: { "circle-radius": 9, "circle-color": "#ff3b4f", "circle-opacity": 0.35 } });
        mini.addLayer({ id: "v", type: "circle", source: "v", paint: { "circle-radius": 4.5, "circle-color": "#ffffff", "circle-stroke-color": "#ff3b4f", "circle-stroke-width": 2 } });
        mini.loadedOnce = true;
        updateMinimap(true);
      });
    } catch { /* minimap is optional */ }
  } else updateMinimap(true);
}

function updateMinimap(routes = false) {
  const m = S.missions.get(S.selected);
  if (!mini?.loadedOnce || !m?.sample) return;
  if (routes || mini.kemsFor !== m.id) {
    mini.kemsFor = m.id;
    mini.getSource("r").setData({ type: "FeatureCollection", features: m.legs.map((l, i) => ({ type: "Feature",
      geometry: { type: "LineString", coordinates: l.c }, properties: { c: LEG_COLOR[i] } })) });
  }
  mini.getSource("v").setData({ type: "Feature", geometry: { type: "Point", coordinates: [m.sample.lng, m.sample.lat] } });
  mini.jumpTo({ center: [m.sample.lng, m.sample.lat] });
}

// =========================================================== style switching
function setModeButtons() { $$("#mapTools [data-mode]").forEach((b) => b.classList.toggle("on", b.dataset.mode === S.mode)); }
async function switchMode(mode) {
  if (mode === S.mode) return;
  S.mode = mode;
  setModeButtons();
  try { await setMapMode(map, mode, () => addAppLayers()); } catch (e) { toast("Map style failed", e.message, "error"); }
  if (mini) {  // rebuild the mini-map in the matching style
    mini.remove();
    mini = null;
    const m = S.missions.get(S.selected);
    if (m) ensureMinimap(m);
  }
}

// ========================================================== road blocks
function setBlockTool(on) {
  S.blockTool = on;
  $("#btnBlock").classList.toggle("on", on);
  $("#toolHint").classList.toggle("hidden", !on);
  map.getCanvas().style.cursor = on ? "crosshair" : "";
}

async function addRoadBlock(lngLat) {
  setBlockTool(false);
  try {
    const r = await post("/api/roadblocks", { lat: lngLat.lat, lng: lngLat.lng, reason: "Road closed by operator" });
    S.blocks.push(r.block);
    updateBlocks();
    toast("Road closed", `${r.block.road} is blocked. Agents will avoid it.`, "warn");
    for (const a of r.affected) {
      const m = S.missions.get(a.dispatch_id);
      if (m) handleBlocked(m, a.leg, r.block);
    }
  } catch (e) { toast("Could not close road", e.message, "error"); }
}

function updateBlocks() {
  const s = map?.getSource("kems-blocks");
  if (s) s.setData({ type: "FeatureCollection", features: S.blocks.map((b) => ({ type: "Feature", geometry: { type: "MultiLineString", coordinates: b.lines }, properties: { id: b.id } })) });
  for (const [id, mk] of blockMarkers) if (!S.blocks.find((b) => b.id === id)) { mk.remove(); blockMarkers.delete(id); }
  for (const b of S.blocks) {
    if (blockMarkers.has(b.id)) continue;
    const el = h("div", { class: "block-marker", title: `${b.road} - closed (click to reopen)` }, h("i", { class: "ti ti-barrier-block" }));
    el.addEventListener("click", async (ev) => {
      ev.stopPropagation();
      if (!confirm(`Reopen ${b.road}?`)) return;
      try { await (await import("./api.js")).del(`/api/roadblocks/${b.id}`); S.blocks = S.blocks.filter((x) => x.id !== b.id); updateBlocks(); toast("Road reopened", b.road, "success"); }
      catch (e) { toast("Failed", e.message, "error"); }
    });
    blockMarkers.set(b.id, new maplibregl.Marker({ element: el }).setLngLat([b.lng, b.lat]).addTo(map));
  }
}

function handleBlocked(m, legIdx, block) {
  const cur = m.phase === 1 ? 1 : 0;
  if (legIdx < cur) return;
  const leg = m.legs[legIdx];
  if (legIdx === cur && (m.phase === 0 || m.phase === 1)) {
    const route = leg.route;
    const iCur = leg.vertexAt(m.sample.dist);
    let ahead = false;
    route.piece_edge.forEach((e, p) => {
      if (!blockEdges(block).includes(e)) return;
      const end = route.piece_start[p + 1] ?? route.coords.length - 1;
      if (end > iCur) ahead = true;
    });
    if (!ahead) return;
    reroute(m, legIdx, iCur, m.sample.lat, m.sample.lng, m.sample.speed);
  } else {
    const c = leg.c[0];
    reroute(m, legIdx, 0, c[1], c[0], 0);
  }
}
function blockEdges(block) { return block.edge_ids || block.edges || []; }

async function reroute(m, legIdx, vertex, lat, lng, speed) {
  const banner = $("#rerouteBanner");
  banner.classList.remove("hidden");
  const active = legIdx === (m.phase === 1 ? 1 : 0) && (m.phase === 0 || m.phase === 1);
  if (active) m.rerouting = true;
  try {
    const r = await post(`/api/dispatches/${m.id}/reroute`, { leg: legIdx, vertex, lat, lng, speed });
    if (r.skipped) return;
    const old = m.legs[legIdx];
    const extra = r.route.duration_s - (old.T - (active ? m.t : 0));
    m.legs[legIdx] = new RouteMotion(r.route);
    m.data.legs[legIdx] = r.route;
    if (active) { m.t = 0; m.lastDist = 0; }
    map.getSource(legId(m, legIdx))?.setData({ type: "Feature", geometry: { type: "LineString", coordinates: r.route.coords } });
    styleLegs(m);
    if (m.extra?.trace) m.extra.trace.push(...r.trace);
    if (S.selected === m.id) { renderAgents(m); renderSteps(m, true); S.compare.delete(m.id); }
    toast(`${m.data.ambulance?.code} rerouted`, `New route ${r.route.summary} · ${extra >= 0 ? "+" : ""}${fmtMin(Math.abs(extra))} ${extra >= 0 ? "longer" : "shorter"}`, "warn", 6000);
  } catch (e) {
    toast("Reroute failed", e.message, "error");
  } finally {
    m.rerouting = false;
    setTimeout(() => banner.classList.add("hidden"), 1200);
  }
}

// ============================================================ right panel
function showTab(tab) {
  S.tab = tab;
  $$("#tabs button").forEach((b) => b.classList.toggle("on", b.dataset.tab === tab));
  $$(".tab-body").forEach((el) => el.classList.toggle("hidden", el.id !== `tab-${tab}`));
  const m = S.missions.get(S.selected);
  if (!m && EMPTY_TABS[tab]) { $(`#tab-${tab}`).innerHTML = EMPTY_TABS[tab]; return; }
  if (tab === "routes" && m) renderRoutes(m);
  if (tab === "steps" && m) renderSteps(m, true);
}

const EMPTY_TABS = {
  routes: `<div class="empty"><i class="ti ti-route"></i><b>No ambulance on the road yet</b><br><br>
    Mark an accident on the map, choose the emergency and press <b>Dispatch ambulance</b>.
    This tab will then compare <b>BFS, UCS, A* and Greedy</b> on that exact route: time, distance,
    nodes explored, charts, and every algorithm's path drawn on the map.<br><br>
    <a class="btn btn-blue" href="/lab"><i class="ti ti-flask"></i>Open Algorithm Lab</a><br><br>
    <span class="muted">In the Lab you pick any two points and watch the four searches explore Karachi's roads step by step.</span></div>`,
  hospitals: `<div class="empty"><i class="ti ti-building-hospital"></i><b>No emergency yet</b><br><br>
    After you dispatch, the Hospital Agent's score for every candidate hospital appears here: specialty, road time and why the winner was chosen.</div>`,
  steps: `<div class="empty"><i class="ti ti-arrows-split-2"></i><b>No route yet</b><br><br>
    Turn-by-turn directions (like Google Maps) appear here once an ambulance is dispatched.</div>`,
};

function renderAgentsEmpty() {
  $("#tab-agents").innerHTML = `<div class="empty"><i class="ti ti-robot"></i><b>Five AI agents are ready</b><br>
    Triage · Hospital · Dispatch · Routing · Fleet<br><br>Mark an accident on the map, choose the emergency and press <b>Dispatch</b>.
    Every decision the agents make will appear here.</div>`;
}

async function renderAgents(m) {
  const box = $("#tab-agents");
  let trace = m.extra?.trace || m.trace;
  const triage = m.extra?.triage || m.triage;
  if (!trace && m.data) {
    try {
      const d = await get(`/api/emergencies/${m.data.emergency_id}`);
      trace = d.agent_logs.map((l) => ({ ...l, ...(AGENT_STYLE[l.agent] || {}) }));
      m.trace = trace;
    } catch { trace = []; }
  }
  box.innerHTML = "";
  if (m.data) {
    const e = m.data.emergency;
    box.append(h("div", { class: "mission-head" },
      h("div", { class: "ic", style: `background:${e.color}` }, h("i", { class: `ti ti-${e.icon}` })),
      h("div", { class: "grow" }, h("div", { class: "t1" }, e.label), h("div", { class: "t2" }, e.area || "")),
      h("div", { html: priorityBadge(e.priority) })));
  }
  (trace || []).forEach((en, i) => {
    const st = AGENT_STYLE[en.agent] || {};
    box.append(h("div", { class: "agent-item", style: `animation-delay:${Math.min(i * 70, 1800)}ms` },
      h("div", { class: "agent-av", style: `background:${en.color || st.color || "#64748b"}` }, h("i", { class: `ti ti-${en.icon || st.icon || "robot"}` })),
      h("div", { class: "grow" },
        h("div", { class: "agent-name" }, en.agent, h("span", { class: `agent-step ${en.step}` }, en.step),
          en.ms !== undefined ? h("span", { class: "agent-ms" }, `${en.ms} ms`) : null),
        h("div", { class: "agent-type" }, en.agent_type || ""),
        h("div", { class: "agent-msg" }, en.message))));
  });
  if (triage?.first_aid) {
    box.append(h("div", { class: "first-aid" }, h("b", {}, h("i", { class: "ti ti-first-aid-kit" }), "First aid while the ambulance comes"),
      h("ol", {}, triage.first_aid.map((x) => h("li", {}, x)))));
  }
}
const AGENT_STYLE = {
  "Triage Agent": { icon: "stethoscope", color: "#ef4444" }, "Routing Agent": { icon: "route", color: "#3b82f6" },
  "Hospital Agent": { icon: "building-hospital", color: "#10b981" }, "Dispatch Agent": { icon: "ambulance", color: "#f59e0b" },
  "Fleet Agent": { icon: "steering-wheel", color: "#8b5cf6" }, Coordinator: { icon: "topology-star-3", color: "#64748b" },
};

function renderHospitals(m) {
  const box = $("#tab-hospitals");
  const hosp = m.extra?.hospital;
  const ranking = hosp?.ranking || m.data.hospital_ranking || [];
  box.innerHTML = "";
  if (!ranking.length) { box.innerHTML = '<div class="empty"><i class="ti ti-building-hospital"></i>No ranking available.</div>'; return; }
  if (hosp?.note) box.append(h("div", { class: "note-box" }, h("i", { class: "ti ti-alert-triangle" }), hosp.note));
  box.append(h("div", { class: "muted", style: "font-size:12px;margin-bottom:8px" },
    "Utility = specialty (50 centre / 35 department / 15 general) + road-time score (40) + 24/7 ER (5). Real road time, not straight distance."));
  for (const r of ranking) {
    box.append(h("div", { class: `hcard ${r.chosen ? "chosen" : ""}` },
      h("div", { class: "top" }, h("div", { class: "rank" }, r.rank || "•"),
        h("div", { class: "grow" }, h("div", { class: "name" }, r.name), h("div", { class: "area" }, `${r.area || ""} · ${r.km} km away · ${fmtMin(r.time_s)} by road`)),
        h("div", { class: "score" }, h("b", {}, Math.round(r.score)), h("span", {}, "/ 95"))),
      h("div", { class: "scorebar" }, h("div", { style: `width:${(r.score / 95) * 100}%` })),
      h("div", { class: "reasons" }, r.reasons.map((x) => h("div", {}, h("span", {}, x.text), h("em", {}, `+${x.points}`)))),
      h("div", { class: "row", style: "margin-top:7px" },
        h("span", { class: `badge ${r.level === "centre" ? "green" : r.level === "department" ? "blue" : "gray"}` },
          r.level === "centre" ? "Specialist centre" : r.level === "department" ? "Has department" : "General ER"),
        h("span", { class: `badge ${r.available > 0 ? "green" : "red"}` }, `${r.available}/${r.total} ambulances free`),
        r.chosen ? h("span", { class: "badge green" }, h("i", { class: "ti ti-check" }), "Chosen") : null)));
  }
  if (hosp?.specialists?.length) {
    box.append(h("div", { class: "card", style: "margin-top:6px;font-size:12px" }, h("b", {}, "All specialist centres in Karachi for this case: "),
      hosp.specialists.map((s) => `${s.short_name} (${s.km} km)`).join(" · ")));
  }
}

function renderSteps(m, full) {
  const box = $("#tab-steps");
  const legIdx = m.phase === 1 || m.phase === "handover" ? 1 : 0;
  const leg = m.legs[legIdx];
  const steps = leg.route.steps || [];
  const k = leg.stepIndex(m.sample?.dist || 0);
  if (full || !box.querySelector(".steps")) {
    box.innerHTML = "";
    box.append(h("div", { class: "row", style: "margin-bottom:8px" },
      h("span", { class: `badge ${legIdx ? "red" : "blue"}` }, legIdx ? `Leg 2 · to ${m.data.destination?.short_name}` : "Leg 1 · to patient"),
      h("span", { class: "muted", style: "font-size:12px" }, `${fmtKm(leg.D)} · ${fmtMin(leg.T)} · ${leg.route.summary || ""}`)));
    const ul = h("ul", { class: "steps" });
    steps.forEach((st, i) => ul.append(h("li", { "data-i": i }, h("i", { class: `ti ti-${stepIcon(st)}` }), h("span", {}, st.text),
      h("span", { class: "d" }, st.dist_m ? fmtKm(st.dist_m) : ""))));
    box.append(ul);
  }
  $$(".steps li", box).forEach((li) => {
    const i = +li.dataset.i;
    li.classList.toggle("cur", i === k);
    li.classList.toggle("done", i < k);
  });
}

async function renderRoutes(m) {
  const box = $("#tab-routes");
  let cmp = S.compare.get(m.id);
  if (!cmp) {
    box.innerHTML = `<div class="empty"><div class="spinner dark" style="margin:0 auto 10px;width:26px;height:26px"></div>Running BFS, UCS, A* and Greedy on the real road graph…</div>`;
    try { cmp = await get(`/api/dispatches/${m.id}/compare`); S.compare.set(m.id, cmp); }
    catch (e) { box.innerHTML = `<div class="empty">${esc(e.message)}</div>`; return; }
    if (S.selected !== m.id || S.tab !== "routes") return;
  }
  const items = cmp.legs[S.compareLeg];
  const unit = cmp.optimize === "distance" ? "m" : "s";
  box.innerHTML = "";
  const seg = h("div", { class: "seg leg-seg" },
    h("button", { class: S.compareLeg === "to_scene" ? "on" : "", onclick: () => { S.compareLeg = "to_scene"; renderRoutes(m); updateAlgPaths(); } }, "Ambulance → patient"),
    h("button", { class: S.compareLeg === "to_hospital" ? "on" : "", onclick: () => { S.compareLeg = "to_hospital"; renderRoutes(m); updateAlgPaths(); } }, "Patient → hospital"));
  box.append(seg);
  const tbl = h("table", { class: "table compact alg-table" });
  tbl.innerHTML = `<thead><tr><th>Algorithm</th><th>Time</th><th>Dist</th><th>Expanded</th><th>ms</th><th></th></tr></thead>`;
  const tb = h("tbody");
  for (const it of items) {
    tb.append(h("tr", {}, h("td", {}, h("span", { class: "alg-dot", style: `background:${ALG_COLOR[it.algorithm]}` }), it.short),
      h("td", {}, fmtMin(it.duration_s)), h("td", {}, fmtKm(it.distance_m)), h("td", {}, fmtNum(it.nodes_expanded)),
      h("td", {}, Math.round(it.runtime_ms)),
      h("td", { html: it.is_optimal ? '<span class="badge green">optimal</span>' : `<span class="badge amber">+${it.extra_pct}%</span>` })));
  }
  tbl.append(tb);
  box.append(tbl);
  box.append(h("label", { class: "row", style: "margin:10px 0 0;font-size:12.5px;cursor:pointer" },
    h("input", { type: "checkbox", checked: S.showAlgPaths, onchange: (e) => { S.showAlgPaths = e.target.checked; updateAlgPaths(); } }),
    "Draw every algorithm's path on the map"));
  box.append(h("div", { class: "chart-box" }, h("canvas", { id: "chartNodes" })));
  box.append(h("div", { class: "chart-box" }, h("canvas", { id: "chartCost" })));
  box.append(h("div", { class: "alg-explain" },
    h("div", {}, h("b", {}, "BFS"), " expands level by level and ignores road length → many turns, not the fastest."),
    h("div", {}, h("b", {}, "UCS"), " (Dijkstra) always expands the cheapest path g(n) → optimal but explores in every direction."),
    h("div", {}, h("b", {}, "A*"), " uses f(n) = g(n) + h(n), h = straight-line distance ÷ max speed (admissible) → same optimal route, far fewer nodes."),
    h("div", {}, h("b", {}, "Greedy"), " follows h(n) only → very fast but can miss the best route.")));
  renderCharts(items, unit);
}

let charts = [];
function renderCharts(items, unit) {
  const m = S.missions.get(S.selected);
  if (!items) { if (m && S.compare.get(m.id) && S.tab === "routes") renderRoutes(m); return; }
  charts.forEach((c) => c.destroy());
  charts = [];
  if (!window.Chart) return;
  const css = getComputedStyle(document.documentElement);
  Chart.defaults.color = css.getPropertyValue("--text-2").trim();
  Chart.defaults.borderColor = css.getPropertyValue("--line").trim();
  Chart.defaults.font.family = "Inter";
  const labels = items.map((i) => i.short);
  const colors = items.map((i) => ALG_COLOR[i.algorithm]);
  const opts = (title) => ({ responsive: true, maintainAspectRatio: false, plugins: { legend: { display: false }, title: { display: true, text: title } },
    scales: { y: { beginAtZero: true } } });
  const c1 = $("#chartNodes"), c2 = $("#chartCost");
  if (c1) charts.push(new Chart(c1, { type: "bar", data: { labels, datasets: [{ data: items.map((i) => i.nodes_expanded), backgroundColor: colors, borderRadius: 6 }] }, options: opts("Nodes expanded (less = smarter search)") }));
  if (c2) charts.push(new Chart(c2, { type: "bar", data: { labels, datasets: [{ data: items.map((i) => +(i.duration_s / 60).toFixed(2)), backgroundColor: colors, borderRadius: 6 }] }, options: opts("Driving time of the route (min)") }));
}

function updateAlgPaths() {
  const s = map?.getSource("kems-algpaths");
  if (!s) return;
  const cmp = S.compare.get(S.selected);
  if (!S.showAlgPaths || !cmp) { s.setData({ type: "FeatureCollection", features: [] }); return; }
  s.setData({ type: "FeatureCollection", features: cmp.legs[S.compareLeg].filter((i) => i.coords).map((i) => ({
    type: "Feature", geometry: { type: "LineString", coordinates: i.coords }, properties: { color: ALG_COLOR[i.algorithm] } })) });
}

function renderGuide() {
  const box = $("#tab-guide");
  box.innerHTML = "";
  box.append(h("div", { class: "muted", style: "font-size:12px;margin-bottom:6px" },
    "Disease → specialist hospital knowledge the Hospital Agent uses. Green = dedicated centre, grey = hospital with that department."));
  for (const g of S.guide) {
    box.append(h("div", { class: "guide-item" },
      h("div", { class: "g1" }, h("i", { class: `ti ti-${g.icon}`, style: `color:${g.color}` }), g.label,
        h("span", { class: `badge ${g.priority === "P1" ? "red" : g.priority === "P2" ? "amber" : "green"}`, style: "margin-left:auto" }, g.priority)),
      h("div", { class: "g2" }, `${g.specialty_label} · golden time ${g.golden_min} min`),
      h("div", { class: "hs" }, g.specialty === "emergency" ? h("span", { class: "dep" }, "Nearest 24/7 emergency department")
        : [...g.centres.map((c) => h("span", { title: c.name, onclick: () => flyToHospital(c.id) }, c.short_name)),
          ...g.departments.slice(0, 5).map((c) => h("span", { class: "dep", onclick: () => flyToHospital(c.id) }, c.short_name))])));
  }
}
function flyToHospital(id) {
  const x = S.hospitals.find((q) => q.id === id);
  if (!x) return;
  setCam("free");
  map.flyTo({ center: [x.lng, x.lat], zoom: 16, pitch: 60, duration: 2200 });
  setTimeout(() => hospitalPopup(id), 2300);
}

// ============================================================ sync & stats
async function refreshStats() {
  if (!S.meta?.db?.ok) return;
  try {
    const st = await get("/api/stats");
    S.stats = st;
    S.heat = st.heat || [];
    $("#stTotal").textContent = fmtNum(st.total_emergencies);
    $("#stActive").textContent = st.active_missions + (st.queued ? ` +${st.queued}q` : "");
    $("#stFree").textContent = `${st.ambulances_available}/${st.ambulances_total}`;
    $("#stResp").textContent = st.avg_response_s ? `${(st.avg_response_s / 60).toFixed(1)}m` : "–";
    updateHeat();
    const tr = await get("/api/traffic");
    $("#stTraffic").textContent = tr.label;
    $("#stClock").textContent = `Karachi ${tr.karachi_time}`;
  } catch { /* ignore */ }
}

async function syncMissions() {
  if (!S.meta?.db?.ok) return;
  try {
    const r = await get("/api/missions/active?routes=false");
    const ids = new Set(r.missions.map((x) => x.dispatch_id));
    for (const x of r.missions) {
      if (!S.missions.has(x.dispatch_id)) {
        const full = await get(`/api/missions/${x.dispatch_id}`);
        addMission(full, null);
      }
    }
    for (const [id, m] of S.missions) if (!ids.has(id) && m.phase !== "done" && m.phase !== "handover") removeMission(id);
  } catch { /* ignore */ }
}

// top-down ambulance icon for low zoom levels
const AMB_SVG = `<svg width="22" height="36" viewBox="0 0 22 36"><rect x="2" y="1" width="18" height="34" rx="5" fill="#fff" stroke="#c81e2d" stroke-width="1.6"/>
<rect x="4.5" y="4" width="13" height="6" rx="2" fill="#1b2a44"/><rect x="4" y="11.5" width="6.5" height="3" rx="1" fill="#ff2335"/>
<rect x="11.5" y="11.5" width="6.5" height="3" rx="1" fill="#2f6bff"/><path d="M11 19v11M5.5 24.5h11" stroke="#d7192d" stroke-width="3.4"/></svg>`;
