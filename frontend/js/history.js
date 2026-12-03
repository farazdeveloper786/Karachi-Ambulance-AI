// Emergency history: filters, search, pagination, CSV export and a detail drawer with route replay.
import { get } from "./api.js";
import { $, $$, h, esc, toast, initTheme, getTheme, fmtMin, fmtKm, fmtDate, fmtNum, TOPBAR_HTML, markActiveNav,
  debounce, statusBadge, priorityBadge } from "./ui.js";
import { buildStyle } from "./map3d.js";

const F = { q: "", type: "", status: "", priority: "", hospital_id: "", date_from: "", date_to: "", page: 1, sort: "-reported_at" };
let types = [];

$("#topbar").innerHTML = TOPBAR_HTML();
initTheme();
markActiveNav();

init();
async function init() {
  try {
    const [meta, hospitals, stats] = await Promise.all([get("/api/meta"), get("/api/hospitals"), get("/api/stats")]);
    types = meta.types;
    for (const t of types) $("#fType").append(h("option", { value: t.key }, t.label));
    for (const x of hospitals.sort((a, b) => a.short_name.localeCompare(b.short_name))) $("#fHospital").append(h("option", { value: x.id }, x.short_name));
    renderKpis(stats);
  } catch (e) { toast("Could not load", e.message, "error"); }
  const params = new URLSearchParams(location.search);
  if (params.get("id")) openDetail(+params.get("id"));
  bind();
  load();
}

function renderKpis(s) {
  const k = (icon, color, v, l) => h("div", { class: "glass kpi" }, h("div", { class: "ic", style: `background:${color}22;color:${color}` }, h("i", { class: `ti ti-${icon}` })),
    h("div", {}, h("div", { class: "v" }, v), h("div", { class: "l" }, l)));
  $("#kpis").replaceChildren(
    k("urgent", "#ff3b4f", fmtNum(s.total_emergencies), "Total emergencies"),
    k("calendar-event", "#3b9eff", fmtNum(s.today), "Reported today"),
    k("circle-check", "#22c55e", fmtNum(s.completed), "Patients delivered"),
    k("clock-bolt", "#f59e0b", s.avg_response_s ? fmtMin(s.avg_response_s) : "—", "Avg response (to patient)"),
    k("route", "#a78bfa", s.avg_total_s ? fmtMin(s.avg_total_s) : "—", "Avg total trip"),
    k("ambulance", "#22d3ee", `${s.ambulances_available}/${s.ambulances_total}`, "Ambulances free now"));
}

function bind() {
  $("#q").addEventListener("input", debounce((e) => { F.q = e.target.value.trim(); F.page = 1; load(); }, 300));
  const sel = (id, key) => $(id).addEventListener("change", (e) => { F[key] = e.target.value; F.page = 1; load(); });
  sel("#fType", "type"); sel("#fStatus", "status"); sel("#fPriority", "priority"); sel("#fHospital", "hospital_id");
  sel("#fFrom", "date_from"); sel("#fTo", "date_to");
  $("#resetF").onclick = () => {
    Object.assign(F, { q: "", type: "", status: "", priority: "", hospital_id: "", date_from: "", date_to: "", page: 1 });
    ["#q", "#fType", "#fStatus", "#fPriority", "#fHospital", "#fFrom", "#fTo"].forEach((s) => { $(s).value = ""; });
    load();
  };
  $("#prev").onclick = () => { if (F.page > 1) { F.page--; load(); } };
  $("#next").onclick = () => { F.page++; load(); };
  $("#csvBtn").onclick = () => { location.href = `/api/emergencies/export.csv?${query(false)}`; };
  $$("#tbl th[data-sort]").forEach((th) => {
    th.style.cursor = "pointer";
    th.onclick = () => {
      const k = th.dataset.sort;
      F.sort = F.sort === `-${k}` ? k : `-${k}`;
      load();
    };
  });
}

function query(withPage = true) {
  const p = new URLSearchParams();
  for (const [k, v] of Object.entries(F)) {
    if (v === "" || v === null) continue;
    if (!withPage && (k === "page" || k === "sort")) continue;
    p.set(k, v);
  }
  if (withPage) p.set("page_size", 15);
  return p.toString();
}

async function load() {
  try {
    const r = await get(`/api/emergencies?${query()}`);
    if (F.page > r.pages) { F.page = r.pages; if (r.total) return load(); }
    const body = $("#rows");
    body.innerHTML = "";
    if (!r.items.length) body.innerHTML = '<tr><td colspan="11"><div class="empty"><i class="ti ti-inbox"></i>No emergencies match. Report one from the Live map.</div></td></tr>';
    for (const e of r.items) {
      const tr = h("tr", { style: "cursor:pointer", onclick: () => openDetail(e.id) });
      tr.innerHTML = `<td class="muted">#${e.id}</td><td class="nowrap">${fmtDate(e.reported_at)}</td>
        <td><div class="type-cell"><div class="ic" style="background:${e.color}"><i class="ti ti-${e.icon}"></i></div>${esc(e.label)}</div></td>
        <td style="max-width:240px">${esc(e.area || "")}</td><td>${priorityBadge(e.priority)}</td>
        <td class="nowrap">${e.ambulance ? `<b>${esc(e.ambulance)}</b> <span class="muted">${esc(e.unit_type || "")}</span><div class="muted" style="font-size:11.5px">from ${esc(e.base || "")}</div>` : "—"}</td>
        <td>${esc(e.hospital || "—")}</td><td class="nowrap">${e.response_s ? fmtMin(e.response_s) : "—"}</td>
        <td class="nowrap">${e.total_s ? fmtMin(e.total_s) : "—"}</td><td>${statusBadge(e.status)}</td>
        <td><button class="btn btn-sm"><i class="ti ti-eye"></i></button></td>`;
      body.append(tr);
    }
    $("#pageInfo").textContent = `${fmtNum(r.total)} emergencies · page ${r.page} of ${r.pages}`;
    $("#prev").disabled = r.page <= 1;
    $("#next").disabled = r.page >= r.pages;
  } catch (e) { toast("Could not load history", e.message, "error"); }
}

async function openDetail(id) {
  let d;
  try { d = await get(`/api/emergencies/${id}`); } catch (e) { return toast("Not found", e.message, "error"); }
  const bg = h("div", { class: "drawer-bg", onclick: close });
  const dr = h("aside", { class: "drawer" });
  function close() { bg.remove(); dr.remove(); }
  document.addEventListener("keydown", function esc1(ev) { if (ev.key === "Escape") { close(); document.removeEventListener("keydown", esc1); } });
  const m = d.mission;
  dr.innerHTML = `
    <div class="row"><div class="grow"><div class="muted">Emergency #${d.id} · ${fmtDate(d.reported_at)}</div><h2>${esc(d.label)}</h2></div>
      <button class="btn btn-icon" id="closeDr"><i class="ti ti-x"></i></button></div>
    <div class="row wrap" style="margin-top:6px">${priorityBadge(d.priority)} ${statusBadge(d.status)}
      ${d.ai_type ? `<span class="badge purple"><i class="ti ti-sparkles"></i>AI read text as ${esc(types.find((t) => t.key === d.ai_type)?.label || d.ai_type)} (${Math.round((d.ai_confidence || 0) * 100)}%)</span>` : ""}
      ${(d.flags || []).map((f) => `<span class="badge red">${esc(f)}</span>`).join("")}</div>
    <div class="muted" style="margin-top:8px"><i class="ti ti-map-pin"></i> ${esc(d.area || "")}</div>
    ${d.description ? `<div class="card" style="margin-top:8px">“${esc(d.description)}”</div>` : ""}
    <div class="mini-map" id="drMap"></div>
    ${m ? `<div class="facts">
      <div><span>Ambulance</span><b>${esc(m.ambulance?.code || "—")}</b><span>${esc(m.ambulance?.unit_type || "")} · from ${esc(m.base?.short_name || "")}</span></div>
      <div><span>Hospital</span><b style="font-size:15px">${esc(m.destination?.short_name || "—")}</b><span>${esc(m.destination?.area || "")}</span></div>
      <div><span>Algorithm</span><b>${esc((m.algorithm || "").toUpperCase())}</b><span>${esc(m.optimize)} · ${esc(m.traffic_level || "")} traffic</span></div>
      <div><span>To patient</span><b>${fmtMin(d.response_s)}</b><span>${fmtKm(m.distance_to_scene_m)}</span></div>
      <div><span>To hospital</span><b>${fmtMin(m.eta_to_hospital_s)}</b><span>${fmtKm(m.distance_to_hospital_m)}</span></div>
      <div><span>Re-routes</span><b>${m.reroute_count}</b><span>road blocks avoided</span></div></div>` : ""}
    ${d.algorithm_runs?.length ? `<h3 style="margin:16px 0 6px;font-size:14px">Algorithm comparison</h3><table class="table compact">
      <thead><tr><th>Leg</th><th>Algorithm</th><th>Time</th><th>Distance</th><th>Expanded</th><th>ms</th></tr></thead><tbody>
      ${d.algorithm_runs.map((r) => `<tr><td>${r.leg === "to_scene" ? "→ patient" : "→ hospital"}</td><td><b>${esc(r.algorithm.toUpperCase())}</b></td><td>${fmtMin(r.duration_s)}</td>
        <td>${fmtKm(r.distance_m)}</td><td>${fmtNum(r.nodes_expanded)}</td><td>${Math.round(r.runtime_ms)}</td></tr>`).join("")}</tbody></table>` : ""}
    <h3 style="margin:16px 0 6px;font-size:14px">Agent reasoning log</h3>
    <div>${(d.agent_logs || []).map((l) => `<div class="log-line"><span class="ag">${esc(l.agent)}</span><span class="agent-step ${esc(l.step)}">${esc(l.step)}</span><span class="grow">${esc(l.message)}</span></div>`).join("") || '<div class="muted">No log</div>'}</div>`;
  document.body.append(bg, dr);
  $("#closeDr", dr).onclick = close;
  if (m?.legs?.[0]) drawMini(m);
}

async function drawMini(m) {
  const style = await buildStyle(getTheme() === "light" ? "day" : "night");
  const all = [...m.legs[0].coords, ...m.legs[1].coords];
  const b = all.reduce((bb, p) => bb.extend(p), new maplibregl.LngLatBounds(all[0], all[0]));
  const mm = new maplibregl.Map({ container: "drMap", style, bounds: b, fitBoundsOptions: { padding: 30 }, attributionControl: false });
  mm.on("load", () => {
    m.legs.forEach((leg, i) => {
      mm.addSource(`l${i}`, { type: "geojson", data: { type: "Feature", geometry: { type: "LineString", coordinates: leg.coords } } });
      mm.addLayer({ id: `l${i}g`, type: "line", source: `l${i}`, paint: { "line-color": i ? "#ff3b4f" : "#2f8bff", "line-width": 10, "line-blur": 6, "line-opacity": 0.35 } });
      mm.addLayer({ id: `l${i}`, type: "line", source: `l${i}`, layout: { "line-cap": "round", "line-join": "round" }, paint: { "line-color": i ? "#ff3b4f" : "#2f8bff", "line-width": 4 } });
    });
    const dot = (c, color, label) => new maplibregl.Marker({ element: h("div", { style: `width:26px;height:26px;border-radius:50%;background:${color};color:#fff;display:grid;place-items:center;font-weight:800;font-size:12px;box-shadow:0 0 0 3px #fff` }, label) }).setLngLat(c).addTo(mm);
    dot(m.legs[0].coords[0], "#2f8bff", "A");
    dot([m.emergency.lng, m.emergency.lat], m.emergency.color, "!");
    dot(m.legs[1].coords[m.legs[1].coords.length - 1], "#22c55e", "H");
    // replay a vehicle dot along both legs
    const path = [...m.legs[0].coords, ...m.legs[1].coords];
    mm.addSource("veh", { type: "geojson", data: { type: "Feature", geometry: { type: "Point", coordinates: path[0] } } });
    mm.addLayer({ id: "veh", type: "circle", source: "veh", paint: { "circle-radius": 7, "circle-color": "#fff", "circle-stroke-width": 3, "circle-stroke-color": "#ff3b4f" } });
    let i = 0;
    const step = Math.max(1, Math.floor(path.length / 400));
    const tick = () => {
      if (!document.getElementById("drMap")) return;
      i = (i + step) % path.length;
      mm.getSource("veh").setData({ type: "Feature", geometry: { type: "Point", coordinates: path[i] } });
      setTimeout(tick, 30);
    };
    tick();
  });
}
