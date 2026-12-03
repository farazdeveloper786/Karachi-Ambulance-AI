// Algorithm Lab - visualise uninformed vs informed search on the Karachi road graph.
// Two modes:
//   * Emergency mission: click an accident; agents pick the ambulance base and hospital, then every
//     algorithm is compared on BOTH legs (ambulance -> accident, accident -> hospital).
//   * Any two points: free experiment between A and B.
import { get, post } from "./api.js";
import { $, $$, h, toast, initTheme, getTheme, fmtMin, fmtKm, fmtNum, TOPBAR_HTML, markActiveNav } from "./ui.js";
import { createMap, setMapMode } from "./map3d.js";

const ALGS = [
  { key: "bfs", name: "Breadth-First Search", short: "BFS", color: "#f59e0b", note: "Uninformed · FIFO queue" },
  { key: "ucs", name: "Uniform Cost Search", short: "UCS", color: "#a78bfa", note: "Uninformed · lowest g(n)" },
  { key: "astar", name: "A* Search", short: "A*", color: "#22c55e", note: "Informed · g(n) + h(n)" },
  { key: "greedy", name: "Greedy Best-First", short: "Greedy", color: "#ec4899", note: "Informed · lowest h(n)" },
];
const colorOf = Object.fromEntries(ALGS.map((a) => [a.key, a.color]));
const LEG_LABEL = { to_scene: "Ambulance → accident", to_hospital: "Accident → hospital" };
const L = { mode: "mission", a: null, b: null, acc: null, active: "a", opt: "time", traffic: "normal", view: "race",
  sel: "astar", data: null, mission: null, leg: "to_scene", anim: null };
let map, mA, mB, charts = [];
const missionMarkers = [];

$("#topbar").innerHTML = TOPBAR_HTML();
initTheme();
markActiveNav();

$("#algChecks").innerHTML = "";
for (const a of ALGS) {
  $("#algChecks").append(h("label", { class: "alg-check" }, h("input", { type: "checkbox", value: a.key, checked: true }),
    h("span", { class: "sw", style: `background:${a.color}` }), h("div", {}, h("b", {}, a.name), h("span", {}, a.note))));
}
const seg = (id, key, after) => $$(`#${id} button`).forEach((b) => b.addEventListener("click", () => {
  $$(`#${id} button`).forEach((x) => x.classList.toggle("on", x === b));
  L[key] = b.dataset.v;
  after && after();
}));
seg("optSeg", "opt");
seg("trafficSeg", "traffic");
seg("viewSeg", "view", () => { if (L.data) play(); });
seg("modeSeg", "mode", () => {
  $("#missionBox").classList.toggle("hidden", L.mode !== "mission");
  $("#pointsBox").classList.toggle("hidden", L.mode !== "points");
  clearResults();
});
$("#ptA").onclick = () => setActive("a");
$("#ptB").onclick = () => setActive("b");
$("#swapBtn").onclick = () => { [L.a, L.b] = [L.b, L.a]; drawPoints(); };
$("#presetBtn").onclick = () => {
  L.a = { lat: 24.9512, lng: 66.9936, name: "Orangi Town" };
  L.b = { lat: 24.8517, lng: 67.0471, name: "JPMC" };
  drawPoints();
  map.fitBounds([[66.98, 24.84], [67.06, 24.96]], { padding: 60, pitch: 40, duration: 1500 });
};
$("#runBtn").onclick = run;

function setActive(p) {
  L.active = p;
  $("#ptA").classList.toggle("on", p === "a");
  $("#ptB").classList.toggle("on", p === "b");
}

init();
async function init() {
  try {
    const meta = await get("/api/meta");
    for (const t of meta.types) $("#typeSel").append(h("option", { value: t.key }, t.label));
  } catch { /* server offline */ }
  map = await createMap("labMap", { mode: getTheme() === "light" ? "day" : "night", zoom: 11.3, pitch: 35, bearing: -10 });
  map.on("style.load", addLayers);
  map.on("load", addLayers);
  clearResults();
  map.on("click", (e) => {
    const p = { lat: e.lngLat.lat, lng: e.lngLat.lng, name: `${e.lngLat.lat.toFixed(4)}, ${e.lngLat.lng.toFixed(4)}` };
    if (L.mode === "mission") {
      L.acc = p;
      clearMissionMarkers();
      missionMarkers.push(new maplibregl.Marker({ element: pin("!", "#ff3b4f") }).setLngLat([p.lng, p.lat]).addTo(map));
      $("#accV").textContent = p.name;
      return;
    }
    L[L.active] = p;
    setActive(L.active === "a" ? "b" : "a");
    drawPoints();
  });
  window.addEventListener("themechange", (e) => setMapMode(map, e.detail === "light" ? "day" : "night", () => { addLayers(); if (L.data) showFinal(); }));
}

function addLayers() {
  if (map.getLayer("paths")) return;
  const empty = { type: "FeatureCollection", features: [] };
  if (!map.getSource("explored")) map.addSource("explored", { type: "geojson", data: empty });
  if (!map.getSource("paths")) map.addSource("paths", { type: "geojson", data: empty });
  map.addLayer({ id: "explored", type: "circle", source: "explored", filter: ["<=", ["get", "k"], -1],
    paint: { "circle-radius": ["interpolate", ["linear"], ["zoom"], 10, 1.6, 15, 4], "circle-color": ["get", "c"],
      "circle-opacity": 0.75, "circle-blur": 0.2 } });
  map.addLayer({ id: "paths-glow", type: "line", source: "paths", layout: { "line-cap": "round", "line-join": "round" },
    paint: { "line-color": ["get", "c"], "line-width": 12, "line-blur": 6, "line-opacity": 0.35 } });
  map.addLayer({ id: "paths", type: "line", source: "paths", layout: { "line-cap": "round", "line-join": "round" },
    paint: { "line-color": ["get", "c"], "line-width": ["interpolate", ["linear"], ["zoom"], 10, 3, 16, 7], "line-offset": ["get", "off"] } });
}

function pin(label, color) {
  return h("div", { style: `width:34px;height:34px;border-radius:50%;display:grid;place-items:center;font-weight:800;color:#fff;
    background:${color};box-shadow:0 0 0 3px #fff,0 6px 18px rgba(0,0,0,.45);font-family:var(--font-hud);font-size:18px` }, label);
}
function drawPoints() {
  if (L.a) { mA = mA || new maplibregl.Marker({ element: pin("A", "#22c55e") }); mA.setLngLat([L.a.lng, L.a.lat]).addTo(map); }
  if (L.b) { mB = mB || new maplibregl.Marker({ element: pin("B", "#ff3b4f") }); mB.setLngLat([L.b.lng, L.b.lat]).addTo(map); }
  $("#ptAv").textContent = L.a ? L.a.name : "Click the map";
  $("#ptBv").textContent = L.b ? L.b.name : "Then click the goal";
}
function clearMissionMarkers() { missionMarkers.splice(0).forEach((m) => m.remove()); }

function clearResults() {
  cancelAnimationFrame(L.anim);
  L.data = null; L.mission = null;
  clearMissionMarkers();
  mA?.remove(); mB?.remove();
  if (L.mode === "points") drawPoints();
  $("#missionSummary").innerHTML = "";
  $("#labOverlay").innerHTML = "";
  $("#resultCards").innerHTML = '<div class="empty" style="padding:30px 10px"><i class="ti ti-flask"></i>' +
    (L.mode === "mission" ? "Click the accident on the map, choose the emergency, then press <b>Run search</b>."
      : "Pick A and B, then press <b>Run search</b>.") + "</div>";
  const empty = { type: "FeatureCollection", features: [] };
  map?.getSource("explored")?.setData(empty);
  map?.getSource("paths")?.setData(empty);
}

async function run() {
  const algorithms = $$("#algChecks input:checked").map((i) => i.value);
  if (!algorithms.length) return toast("Select at least one algorithm", "", "warn");
  if (L.mode === "mission" && !L.acc) return toast("Mark the accident", "Click anywhere on the map of Karachi first.", "warn");
  if (L.mode === "points" && (!L.a || !L.b)) return toast("Choose two points", "Click the map for A, then B (or use the example).", "warn");
  const btn = $("#runBtn");
  btn.disabled = true;
  btn.querySelector("span").textContent = "Agents and searches working…";
  try {
    if (L.mode === "mission") {
      L.mission = await post("/api/lab/mission", { lat: L.acc.lat, lng: L.acc.lng, type: $("#typeSel").value,
        optimize: L.opt, traffic: L.traffic });
      for (const k of Object.keys(L.mission.legs)) L.mission.legs[k] = L.mission.legs[k].filter((r) => algorithms.includes(r.algorithm));
      L.mission.totals = L.mission.totals.filter((r) => algorithms.includes(r.algorithm));
      clearMissionMarkers();
      const ms = L.mission;
      missionMarkers.push(
        new maplibregl.Marker({ element: pin("🚑", "#2f8bff") }).setLngLat([ms.base.lng, ms.base.lat]).addTo(map),
        new maplibregl.Marker({ element: pin("!", "#ff3b4f") }).setLngLat([L.acc.lng, L.acc.lat]).addTo(map),
        new maplibregl.Marker({ element: pin("H", "#16a34a") }).setLngLat([ms.hospital.lng, ms.hospital.lat]).addTo(map));
      renderSummary();
      setLeg("to_scene");
    } else {
      L.data = await post("/api/lab/search", { start: { lat: L.a.lat, lng: L.a.lng }, goal: { lat: L.b.lat, lng: L.b.lng },
        algorithms, optimize: L.opt, traffic: L.traffic });
      L.sel = L.data.results.find((r) => r.algorithm === "astar")?.algorithm || L.data.results[0].algorithm;
      renderResults();
      play();
    }
  } catch (e) {
    toast("Search failed", e.message, "error");
  } finally {
    btn.disabled = false;
    btn.querySelector("span").textContent = "Run search";
  }
}

/** Show one leg of the mission: its results, charts and search animation. */
function setLeg(leg) {
  const ms = L.mission;
  L.leg = leg;
  $$("#legSeg button").forEach((b) => b.classList.toggle("on", b.dataset.leg === leg));
  const from = leg === "to_scene" ? ms.base : { lat: L.acc.lat, lng: L.acc.lng };
  const to = leg === "to_scene" ? { lat: L.acc.lat, lng: L.acc.lng } : ms.hospital;
  L.a = { lat: from.lat, lng: from.lng };
  L.b = { lat: to.lat, lng: to.lng };
  L.data = { results: ms.legs[leg], optimize: ms.optimize, traffic: ms.traffic,
    title: leg === "to_scene" ? `${ms.base.short_name} → accident` : `Accident → ${ms.hospital.short_name}` };
  L.sel = "astar";
  renderResults();
  play();
}

function renderSummary() {
  const ms = L.mission;
  const box = $("#missionSummary");
  box.innerHTML = "";
  const best = Math.min(...ms.totals.map((t) => t.total_s));
  box.append(h("div", { class: "card", style: "font-size:12.5px;margin-bottom:8px" },
    h("div", {}, h("b", {}, ms.emergency.label), ` · ${ms.emergency.priority}`),
    h("div", { class: "muted", style: "margin-top:3px" },
      `Ambulance from ${ms.base.short_name} → accident → ${ms.hospital.short_name}`),
    h("div", { class: "muted" }, "Why this hospital: " + ms.hospital_reason.map((r) => r.text).join(", "))));
  const tbl = h("table", { class: "table compact" });
  tbl.innerHTML = `<thead><tr><th>Algorithm</th><th>To accident</th><th>To hospital</th><th>Total</th><th>Nodes</th></tr></thead>`;
  const tb = h("tbody");
  for (const t of ms.totals) {
    const used = t.algorithm === ms.used_algorithm;
    tb.append(h("tr", { style: used ? "background:var(--green-soft)" : "" },
      h("td", {}, h("span", { class: "legend-dot", style: `background:${colorOf[t.algorithm]};margin-right:6px` }), t.short,
        used ? h("span", { class: "badge green", style: "margin-left:6px" }, "used") : null),
      h("td", {}, fmtMin(t.to_scene_s)), h("td", {}, fmtMin(t.to_hospital_s)),
      h("td", { style: "font-weight:700" }, fmtMin(t.total_s) + (t.total_s > best + 1 ? ` (+${fmtMin(t.total_s - best)})` : "")),
      h("td", {}, fmtNum(t.nodes))));
  }
  tbl.append(tb);
  box.append(tbl);
  box.append(h("div", { class: "muted", style: "font-size:11.5px;margin:6px 0 10px" },
    "The ambulance follows the A* route: same optimal time as UCS but far fewer nodes explored."));
  box.append(h("div", { class: "seg", id: "legSeg" },
    ...Object.entries(LEG_LABEL).map(([k, label]) => h("button", { "data-leg": k, class: k === L.leg ? "on" : "", onclick: () => setLeg(k) }, label))));
}

function renderResults() {
  const d = L.data;
  $("#resMeta").textContent = `${d.title ? d.title + " · " : ""}${d.straight_line_m ? "straight line " + fmtKm(d.straight_line_m) + " · " : ""}cost = ${d.optimize} · ${d.traffic} traffic`;
  const box = $("#resultCards");
  box.innerHTML = "";
  for (const r of d.results) {
    const a = ALGS.find((x) => x.key === r.algorithm);
    box.append(h("div", { class: `result-card ${L.sel === r.algorithm ? "on" : ""}`, style: `--c:${a.color}`,
      onclick: () => { L.sel = r.algorithm; renderResults(); if (L.view === "one") play(); } },
      h("div", { class: "hd" }, h("span", { class: "legend-dot", style: `background:${a.color}` }), a.name,
        h("span", { style: "margin-left:auto", html: r.found ? (r.is_optimal ? '<span class="badge green">optimal</span>' : `<span class="badge amber">+${r.extra_pct}% cost</span>`) : '<span class="badge red">no path</span>' })),
      h("div", { class: "grid4" },
        h("div", {}, h("span", {}, "Route time"), h("b", {}, fmtMin(r.duration_s))),
        h("div", {}, h("span", {}, "Distance"), h("b", {}, fmtKm(r.distance_m))),
        h("div", {}, h("span", {}, "Nodes expanded"), h("b", {}, fmtNum(r.nodes_expanded))),
        h("div", {}, h("span", {}, "Runtime"), h("b", {}, `${Math.round(r.runtime_ms)} ms`)),
        h("div", {}, h("span", {}, "Max frontier"), h("b", {}, fmtNum(r.max_frontier))),
        h("div", {}, h("span", {}, "Road segments"), h("b", {}, fmtNum(r.path_edges))))));
  }
  drawCharts();
}

function play() {
  cancelAnimationFrame(L.anim);
  if (!map.getLayer("paths")) addLayers();
  const d = L.data;
  const list = L.view === "one" ? d.results.filter((r) => r.algorithm === L.sel) : d.results;
  const feats = [];
  for (const r of list) {
    const stride = r.explored_total / Math.max(r.explored.length, 1);
    r.explored.forEach((p, j) => feats.push({ type: "Feature", geometry: { type: "Point", coordinates: p },
      properties: { k: Math.round(j * stride), c: colorOf[r.algorithm] } }));
  }
  map.getSource("explored").setData({ type: "FeatureCollection", features: feats });
  map.getSource("paths").setData({ type: "FeatureCollection", features: [] });
  const maxN = Math.max(...list.map((r) => r.explored_total), 1);
  const dur = 6500;
  const t0 = performance.now();
  const done = new Set();
  map.fitBounds([[L.a.lng, L.a.lat], [L.b.lng, L.b.lat]], { padding: 110, pitch: 35, duration: 900, maxZoom: 14 });
  const tick = (now) => {
    const f = Math.min(1, (now - t0) / dur);
    const K = Math.round(maxN * f * f * (3 - 2 * f) * 1.0001);
    map.setFilter("explored", ["<=", ["get", "k"], K]);
    const ov = $("#labOverlay");
    ov.innerHTML = "";
    for (const r of list) {
      const a = ALGS.find((x) => x.key === r.algorithm);
      const n = Math.min(K, r.explored_total);
      if (n >= r.explored_total && !done.has(r.algorithm)) { done.add(r.algorithm); showFinal(list.filter((x) => done.has(x.algorithm))); }
      ov.append(h("div", { class: "glass lab-counter" }, h("span", { class: "legend-dot", style: `background:${a.color}` }), ` ${a.short} `,
        h("b", {}, fmtNum(n)), " nodes", done.has(r.algorithm) ? h("span", { class: "badge green", style: "margin-left:6px" }, `goal · ${fmtMin(r.duration_s)}`) : null));
    }
    if (f < 1) L.anim = requestAnimationFrame(tick);
  };
  L.anim = requestAnimationFrame(tick);
}

function showFinal(list) {
  list = list || L.data.results;
  const offs = { bfs: -3, ucs: -1, astar: 1, greedy: 3 };
  map.getSource("paths")?.setData({ type: "FeatureCollection", features: list.filter((r) => r.coords).map((r) => ({
    type: "Feature", geometry: { type: "LineString", coordinates: r.coords }, properties: { c: colorOf[r.algorithm], off: offs[r.algorithm] } })) });
}

function drawCharts() {
  charts.forEach((c) => c.destroy());
  charts = [];
  const css = getComputedStyle(document.documentElement);
  Chart.defaults.color = css.getPropertyValue("--text-2").trim();
  Chart.defaults.borderColor = css.getPropertyValue("--line").trim();
  const rs = L.data.results;
  const labels = rs.map((r) => ALGS.find((a) => a.key === r.algorithm).short);
  const colors = rs.map((r) => colorOf[r.algorithm]);
  const opt = (t) => ({ responsive: true, maintainAspectRatio: false, plugins: { legend: { display: false }, title: { display: true, text: t } }, scales: { y: { beginAtZero: true } } });
  charts.push(new Chart($("#chNodes"), { type: "bar", data: { labels, datasets: [{ data: rs.map((r) => r.nodes_expanded), backgroundColor: colors, borderRadius: 6 }] }, options: opt("Nodes expanded") }));
  charts.push(new Chart($("#chCost"), { type: "bar", data: { labels, datasets: [{ data: rs.map((r) => +((r.duration_s || 0) / 60).toFixed(2)), backgroundColor: colors, borderRadius: 6 }] }, options: opt("Route driving time (min)") }));
}
window.addEventListener("themechange", () => { if (L.data) drawCharts(); });
