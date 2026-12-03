// Realistic vehicle motion along a road-following route.
// The backend sends, for every vertex of the polyline: cumulative distance (d),
// cumulative time (t) and speed (v), plus the cruise speed of each piece (vc).
// Inside a piece the vehicle accelerates, cruises and brakes exactly like the
// backend's kinematic model, so movement, speedometer and ETA all agree.

const R = Math.PI / 180;

export function bearing(a, b) {
  const y = Math.sin((b[0] - a[0]) * R) * Math.cos(b[1] * R);
  const x = Math.cos(a[1] * R) * Math.sin(b[1] * R) - Math.sin(a[1] * R) * Math.cos(b[1] * R) * Math.cos((b[0] - a[0]) * R);
  return (Math.atan2(y, x) / R + 360) % 360;
}

export function angleDiff(a, b) { return ((b - a + 540) % 360) - 180; }
export function lerpAngle(a, b, f) { return (a + angleDiff(a, b) * f + 360) % 360; }

function search(arr, x) {
  let lo = 0, hi = arr.length - 2;
  if (x <= arr[0]) return 0;
  if (x >= arr[arr.length - 1]) return arr.length - 2;
  while (lo < hi) {
    const mid = (lo + hi + 1) >> 1;
    if (arr[mid] <= x) lo = mid; else hi = mid - 1;
  }
  return lo;
}

export class RouteMotion {
  constructor(route) {
    this.route = route;
    this.c = route.coords;
    this.d = route.d;
    this.t = route.t;
    this.v = route.v;
    this.vc = route.vc;
    this.a = route.accel || 1.7;
    this.T = this.t[this.t.length - 1];
    this.D = this.d[this.d.length - 1];
  }

  // distance travelled inside piece i after tau seconds, and the speed there
  _inside(i, tau) {
    const a = this.a, d = this.d[i + 1] - this.d[i];
    const v0 = this.v[i], v1 = this.v[i + 1];
    const vc = Math.max(this.vc[i] || 1, v0, v1, 0.5);
    const dAcc = (vc * vc - v0 * v0) / (2 * a), dDec = (vc * vc - v1 * v1) / (2 * a);
    let s, sp, total;
    if (dAcc + dDec <= d) {
      const tAcc = (vc - v0) / a, tCru = (d - dAcc - dDec) / vc, tDec = (vc - v1) / a;
      total = tAcc + tCru + tDec;
      const k = total > 0 ? total / Math.max(this.t[i + 1] - this.t[i], 1e-6) : 1;
      const x = tau * k;
      if (x < tAcc) { s = v0 * x + 0.5 * a * x * x; sp = v0 + a * x; }
      else if (x < tAcc + tCru) { s = dAcc + vc * (x - tAcc); sp = vc; }
      else { const y = Math.min(x - tAcc - tCru, tDec); s = dAcc + vc * tCru + vc * y - 0.5 * a * y * y; sp = vc - a * y; }
    } else {
      const vp = Math.sqrt(Math.max(a * d + (v0 * v0 + v1 * v1) / 2, 0.01));
      const t1 = (vp - v0) / a, t2 = (vp - v1) / a;
      total = t1 + t2;
      const k = total > 0 ? total / Math.max(this.t[i + 1] - this.t[i], 1e-6) : 1;
      const x = tau * k;
      if (x < t1) { s = v0 * x + 0.5 * a * x * x; sp = v0 + a * x; }
      else { const y = Math.min(x - t1, t2); s = (vp * vp - v0 * v0) / (2 * a) + vp * y - 0.5 * a * y * y; sp = vp - a * y; }
    }
    return [Math.max(0, Math.min(d, s)), Math.max(0, sp)];
  }

  pointAtDist(dist) {
    dist = Math.max(0, Math.min(this.D, dist));
    const i = search(this.d, dist);
    const seg = this.d[i + 1] - this.d[i];
    const f = seg > 0 ? (dist - this.d[i]) / seg : 0;
    const a = this.c[i], b = this.c[i + 1];
    return [a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f];
  }

  /** Smooth heading: look a few metres behind and ahead (rounds corners like a real car). */
  headingAt(dist, span = 7) {
    const a = this.pointAtDist(dist - span * 0.6);
    const b = this.pointAtDist(dist + span);
    if (a[0] === b[0] && a[1] === b[1]) return null;
    return bearing(a, b);
  }

  sample(time) {
    if (time >= this.T) {
      const n = this.c.length - 1;
      return { lng: this.c[n][0], lat: this.c[n][1], dist: this.D, speed: 0, i: n - 1, done: true };
    }
    time = Math.max(0, time);
    const i = search(this.t, time);
    const [s, speed] = this._inside(i, time - this.t[i]);
    const dist = this.d[i] + s;
    const [lng, lat] = this.pointAtDist(dist);
    return { lng, lat, dist, speed, i, done: false };
  }

  /** Vertex index at a given distance (for "which street am I on"). */
  vertexAt(dist) { return search(this.d, dist); }

  /** Index of the next maneuver step after the current distance. */
  stepIndex(dist) {
    const steps = this.route.steps || [];
    for (let k = 0; k < steps.length; k++) if (steps[k].at_m > dist + 2) return k;
    return steps.length - 1;
  }
}

export const STEP_ICON = {
  depart: "arrow-up", straight: "arrow-up", "slight right": "arrow-bear-right", "slight left": "arrow-bear-left",
  right: "corner-up-right", left: "corner-up-left", "sharp right": "arrow-sharp-turn-right",
  "sharp left": "arrow-sharp-turn-left", uturn: "arrow-back-up", arrive: "flag-3",
};
export function stepIcon(step) {
  if (!step) return "arrow-up";
  if (step.type === "arrive") return "flag-3";
  return STEP_ICON[step.modifier] || "arrow-up";
}
