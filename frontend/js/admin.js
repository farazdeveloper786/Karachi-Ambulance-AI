// Admin control room: login (JWT), analytics, hospitals & fleet, users, system tools.
import { get, post, patch, setToken, token } from "./api.js";
import { $, $$, h, esc, toast, initTheme, fmtMin, fmtNum, fmtDate, TOPBAR_HTML, markActiveNav } from "./ui.js";

$("#topbar").innerHTML = TOPBAR_HTML();
initTheme();
markActiveNav();

let meta = null, charts = [], hospitals = [];

$("#loginForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  try {
    const r = await post("/api/auth/login", { username: $("#u").value, password: $("#p").value });
    setToken(r.token);
    $("#p").value = "";
    start();
  } catch (err) { toast("Login failed", err.message, "error"); }
});
$("#logout").onclick = () => { setToken(null); showLogin(); };
$$("#adminTabs button").forEach((b) => b.addEventListener("click", () => showView(b.dataset.t)));

start();
async function start() {
  if (!token()) return showLogin();
  try {
    const me = await get("/api/auth/me", { auth: true });
    if (me.role !== "admin") { toast("Admin only", "This account is an operator.", "warn"); setToken(null); return showLogin(); }
    $("#loginView").classList.add("hidden");
    $("#adminView").classList.remove("hidden");
    $("#who").textContent = `Signed in as ${me.username} (admin)`;
    meta = await get("/api/meta");
    showView("overview");
  } catch { setToken(null); showLogin(); }
}
function showLogin() { $("#adminView").classList.add("hidden"); $("#loginView").classList.remove("hidden"); }

function showView(v) {
  $$("#adminTabs button").forEach((b) => b.classList.toggle("on", b.dataset.t === v));
  $$("[data-view]").forEach((el) => el.classList.toggle("hidden", el.dataset.view !== v));
  ({ overview: loadOverview, fleet: loadFleet, users: loadUsers, system: loadSystem })[v]();
}

// --------------------------------------------------------------- analytics
async function loadOverview() {
  const s = await get("/api/stats");
  const k = (icon, color, v, l) => h("div", { class: "glass kpi" }, h("div", { class: "ic", style: `background:${color}22;color:${color}` }, h("i", { class: `ti ti-${icon}` })),
    h("div", {}, h("div", { class: "v" }, v), h("div", { class: "l" }, l)));
  $("#kpis").replaceChildren(
    k("urgent", "#ff3b4f", fmtNum(s.total_emergencies), "Total emergencies"),
    k("ambulance", "#3b9eff", fmtNum(s.active_missions), "Active missions"),
    k("hourglass", "#f59e0b", fmtNum(s.queued), "Queued (no free unit)"),
    k("steering-wheel", "#22c55e", `${s.ambulances_available}/${s.ambulances_total}`, `Free ambulances (${s.als_available} ALS)`),
    k("clock-bolt", "#a78bfa", s.avg_response_s ? fmtMin(s.avg_response_s) : "—", "Avg response time"));
  charts.forEach((c) => c.destroy());
  charts = [];
  const css = getComputedStyle(document.documentElement);
  Chart.defaults.color = css.getPropertyValue("--text-2").trim();
  Chart.defaults.borderColor = css.getPropertyValue("--line").trim();
  const noLegend = { responsive: true, maintainAspectRatio: false, plugins: { legend: { display: false } }, scales: { y: { beginAtZero: true } } };
  charts.push(new Chart($("#cType"), { type: "doughnut",
    data: { labels: s.by_type.map((t) => t.label), datasets: [{ data: s.by_type.map((t) => t.count), backgroundColor: s.by_type.map((t) => t.color), borderWidth: 0 }] },
    options: { responsive: true, maintainAspectRatio: false, cutout: "62%", plugins: { legend: { position: "right", labels: { boxWidth: 10, font: { size: 11 } } } } } }));
  charts.push(new Chart($("#cHour"), { type: "bar",
    data: { labels: [...Array(24).keys()].map((x) => `${x}`), datasets: [{ data: s.by_hour, backgroundColor: s.by_hour.map((_, i) => (i >= 8 && i < 11) || (i >= 17 && i < 21) ? "#ff3b4f" : "#3b9eff"), borderRadius: 4 }] },
    options: noLegend }));
  charts.push(new Chart($("#cHosp"), { type: "bar",
    data: { labels: s.top_hospitals.map((x) => x.name), datasets: [{ data: s.top_hospitals.map((x) => x.count), backgroundColor: "#22c55e", borderRadius: 4 }] },
    options: { responsive: true, maintainAspectRatio: false, indexAxis: "y", plugins: { legend: { display: false } },
      scales: { x: { beginAtZero: true, ticks: { precision: 0 } } } } }));
  const rt = s.response_by_type.filter((x) => x.avg_s);
  charts.push(new Chart($("#cResp"), { type: "bar",
    data: { labels: rt.map((x) => x.label.split(" / ")[0]), datasets: [{ data: rt.map((x) => +(x.avg_s / 60).toFixed(1)), backgroundColor: "#f59e0b", borderRadius: 4 }] },
    options: noLegend }));
}

// ------------------------------------------------------------ hospitals & fleet
async function loadFleet() {
  hospitals = await get("/api/admin/hospitals", { auth: true });
  renderFleet();
  $("#hq").oninput = renderFleet;
}
function renderFleet() {
  const q = $("#hq").value.trim().toLowerCase();
  const body = $("#hRows");
  body.innerHTML = "";
  for (const x of hospitals.filter((y) => !q || `${y.name} ${y.area}`.toLowerCase().includes(q))) {
    const tags = [...x.centres.map((s) => `<span class="c">${esc(meta.specialties[s])} ★</span>`), ...x.departments.map((s) => `<span>${esc(meta.specialties[s])}</span>`)].join("");
    const tr = h("tr");
    tr.innerHTML = `<td><b>${esc(x.name)}</b><div class="muted" style="font-size:12px">${esc(x.area || "")} · ${esc(x.category || "")}</div></td>
      <td class="spec-tags" style="max-width:340px">${tags || '<span>General</span>'}</td><td></td><td class="amb-cell"></td><td></td>`;
    const er = h("input", { type: "checkbox", checked: x.general_er, title: "Accepts any emergency 24/7" });
    er.onchange = async () => { try { await patch(`/api/admin/hospitals/${x.id}`, { general_er: er.checked }, { auth: true }); x.general_er = er.checked; toast("Saved", x.short_name, "success"); } catch (e) { toast("Failed", e.message, "error"); er.checked = !er.checked; } };
    tr.children[2].append(er);
    for (const a of x.ambulances) {
      const busy = !["available", "maintenance"].includes(a.status);
      const pill = h("span", { class: `amb-pill ${busy ? "busy" : a.status}`, title: busy ? `On mission (${a.status})` : "Toggle maintenance" },
        h("i", { class: `ti ti-${a.unit_type === "ALS" ? "heart-rate-monitor" : "ambulance"}` }), `${a.code} ${a.unit_type}`);
      if (!busy) pill.onclick = async () => {
        const next = a.status === "available" ? "maintenance" : "available";
        try { await patch(`/api/admin/ambulances/${a.id}`, { status: next }, { auth: true }); a.status = next; renderFleet(); } catch (e) { toast("Failed", e.message, "error"); }
      };
      tr.children[3].append(pill);
    }
    for (const unit of ["ALS", "BLS"]) {
      tr.children[4].append(h("button", { class: "btn btn-sm", style: "margin:2px", onclick: async () => {
        try { const r = await post(`/api/admin/hospitals/${x.id}/ambulances`, { unit_type: unit }, { auth: true }); toast("Ambulance added", `${r.code} (${unit}) at ${x.short_name}`, "success"); loadFleet(); }
        catch (e) { toast("Failed", e.message, "error"); } } }, h("i", { class: "ti ti-plus" }), unit));
    }
    body.append(tr);
  }
}

// ------------------------------------------------------------------- users
async function loadUsers() {
  const users = await get("/api/admin/users", { auth: true });
  $("#uRows").innerHTML = users.map((u) => `<tr><td><b>${esc(u.username)}</b></td><td>${esc(u.full_name || "")}</td>
    <td><span class="badge ${u.role === "admin" ? "red" : "blue"}">${esc(u.role)}</span></td><td>${fmtDate(u.created_at)}</td></tr>`).join("");
  $("#userForm").onsubmit = async (e) => {
    e.preventDefault();
    const f = new FormData(e.target);
    try {
      await post("/api/admin/users", Object.fromEntries(f.entries()), { auth: true });
      toast("User created", f.get("username"), "success");
      e.target.reset();
      loadUsers();
    } catch (err) { toast("Failed", err.message, "error"); }
  };
}

// ------------------------------------------------------------------ system
async function loadSystem() {
  const m = await get("/api/meta");
  const g = m.graph || {};
  const row = (l, v) => h("div", { class: "card row" }, h("span", { class: "muted grow" }, l), h("b", {}, v));
  $("#sysInfo").replaceChildren(
    row("Road network intersections (nodes)", fmtNum(g.nodes)),
    row("Directed road segments (edges)", fmtNum(g.edges)),
    row("Road geometry points", fmtNum(g.geometry_points)),
    row("Map data", `${g.source || ""} · built ${g.built || ""}`),
    row("Triage model", m.triage_model ? `${m.triage_model.name}` : "—"),
    row("Triage accuracy (held-out)", m.triage_model ? `${(m.triage_model.accuracy * 100).toFixed(1)}% on ${m.triage_model.test_samples} samples` : "—"),
    row("Vocabulary size", m.triage_model ? fmtNum(m.triage_model.vocabulary) : "—"),
    row("Traffic model", `${m.traffic.label} (Karachi ${m.traffic.karachi_time})`));
  $("#simBtn").onclick = async () => {
    const btn = $("#simBtn");
    btn.disabled = true;
    btn.querySelector("span").textContent = "Agents are working…";
    try {
      const r = await post("/api/admin/simulate", { count: +$("#simCount").value || 20, days: 30 }, { auth: true });
      toast("Demo history created", `${r.created} past incidents added.`, "success");
    } catch (e) { toast("Failed", e.message, "error"); }
    btn.disabled = false;
    btn.querySelector("span").textContent = "Generate past incidents";
  };
  $("#resetBtn").onclick = async () => {
    if (!confirm("Delete ALL emergencies and dispatch history, free every ambulance and reopen all roads?")) return;
    try { await post("/api/admin/reset", {}, { auth: true }); toast("Reset complete", "", "success"); } catch (e) { toast("Failed", e.message, "error"); }
  };
}
