// Shared UI helpers: theme, toasts, formatting, navigation.
const THEME_KEY = "kems-theme";

export function getTheme() {
  try { return localStorage.getItem(THEME_KEY) || "dark"; } catch { return "dark"; }
}
export function applyTheme(t) {
  document.documentElement.dataset.theme = t;
  try { localStorage.setItem(THEME_KEY, t); } catch { /* ignore */ }
  window.dispatchEvent(new CustomEvent("themechange", { detail: t }));
}
export function initTheme() {
  document.documentElement.dataset.theme = getTheme();
  document.querySelectorAll("[data-theme-toggle]").forEach((b) =>
    b.addEventListener("click", () => applyTheme(getTheme() === "dark" ? "light" : "dark")));
}

export const $ = (s, el = document) => el.querySelector(s);
export const $$ = (s, el = document) => [...el.querySelectorAll(s)];

export function h(tag, attrs = {}, ...children) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === undefined || v === null || v === false) continue;
    if (k === "class") el.className = v;
    else if (k === "style" && typeof v === "object") Object.assign(el.style, v);
    else if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (k === "html") el.innerHTML = v;
    else el.setAttribute(k, v === true ? "" : v);
  }
  for (const c of children.flat()) {
    if (c === undefined || c === null || c === false) continue;
    el.append(c instanceof Node ? c : document.createTextNode(String(c)));
  }
  return el;
}

export function esc(s) {
  return String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

let toastBox;
export function toast(title, msg = "", type = "info", ms = 4200) {
  if (!toastBox) {
    toastBox = h("div", { class: "toasts", role: "status", "aria-live": "polite" });
    document.body.append(toastBox);
  }
  const icon = { success: "circle-check", error: "alert-octagon", warn: "alert-triangle", info: "info-circle" }[type] || "info-circle";
  const el = h("div", { class: `toast ${type}` },
    h("div", { class: "ti-icon" }, h("i", { class: `ti ti-${icon}` })),
    h("div", { class: "grow" }, h("div", { class: "t1" }, title), msg ? h("div", { class: "t2" }, msg) : null));
  toastBox.append(el);
  setTimeout(() => { el.classList.add("out"); setTimeout(() => el.remove(), 320); }, ms);
}

export function fmtMin(sec) {
  if (sec === null || sec === undefined || isNaN(sec)) return "—";
  if (sec < 60) return `${Math.round(sec)} s`;
  return `${(sec / 60).toFixed(sec < 600 ? 1 : 0)} min`;
}
export function fmtClock(sec) {
  if (sec === null || sec === undefined || isNaN(sec)) return "--:--";
  sec = Math.max(0, Math.round(sec));
  const m = Math.floor(sec / 60), s = sec % 60;
  return `${m}:${String(s).padStart(2, "0")}`;
}
export function fmtKm(m) {
  if (m === null || m === undefined || isNaN(m)) return "—";
  return m < 1000 ? `${Math.round(m)} m` : `${(m / 1000).toFixed(1)} km`;
}
export function fmtNum(n) { return n === null || n === undefined ? "—" : Number(n).toLocaleString(); }
export function fmtDate(iso) {
  if (!iso) return "—";
  const d = new Date(iso);
  return d.toLocaleString(undefined, { day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit" });
}

export const STATUS_BADGE = {
  queued: ["amber", "Queued"], dispatched: ["blue", "En route"], on_scene: ["purple", "On scene"],
  transporting: ["red", "To hospital"], completed: ["green", "Completed"], cancelled: ["gray", "Cancelled"],
  available: ["green", "Available"], maintenance: ["gray", "Maintenance"],
};
export function statusBadge(s) {
  const [c, l] = STATUS_BADGE[s] || ["gray", s];
  return `<span class="badge ${c}"><span class="dot"></span>${esc(l)}</span>`;
}
export function priorityBadge(p) {
  const c = { P1: "red", P2: "amber", P3: "green" }[p] || "gray";
  const l = { P1: "P1 Critical", P2: "P2 Urgent", P3: "P3 Standard" }[p] || p;
  return `<span class="badge ${c}">${esc(l)}</span>`;
}

export function markActiveNav() {
  const path = location.pathname.replace(/\/$/, "") || "/";
  document.querySelectorAll(".nav a").forEach((a) => {
    const href = a.getAttribute("href").replace(/\/$/, "") || "/";
    a.classList.toggle("active", href === path);
  });
}

export function debounce(fn, ms = 250) {
  let t;
  return (...a) => { clearTimeout(t); t = setTimeout(() => fn(...a), ms); };
}

export const TOPBAR_HTML = (extra = "") => `
  <a class="brand" href="/">
    <div class="brand-logo"><i class="ti ti-ambulance"></i></div>
    <div><div class="brand-name">KARACHI EMERGENCY AI</div><div class="brand-sub">Agentic ambulance dispatch</div></div>
  </a>
  <nav class="nav">
    <a href="/"><i class="ti ti-map-2"></i><span>Live map</span></a>
    <a href="/lab"><i class="ti ti-flask"></i><span>Algorithm Lab</span></a>
    <a href="/history"><i class="ti ti-history"></i><span>History</span></a>
    <a href="/admin"><i class="ti ti-settings"></i><span>Admin</span></a>
    <a href="/workflow"><i class="ti ti-topology-star-3"></i><span>Workflow</span></a>
  </nav>
  <div class="topbar-right">${extra}
    <button class="btn btn-icon theme-toggle" data-theme-toggle title="Dark / light theme" aria-label="Toggle theme">
      <i class="ti ti-sun"></i><i class="ti ti-moon"></i></button>
  </div>`;
