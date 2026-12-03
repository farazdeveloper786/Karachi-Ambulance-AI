"""
Turn a search result into a drivable route:

* full road-following polyline (every curve of every street),
* a realistic speed profile (accelerate, cruise, slow down before sharp turns,
  stop at the destination) -> exact ETA and smooth game-like animation,
* Google-Maps-style turn-by-turn instructions.
"""
from __future__ import annotations

import math

from .geo import bearing, cardinal, haversine, turn_angle

ACCEL = 1.7  # m/s^2 used for both speeding up and braking


def corner_speed(angle: float) -> float | None:
    """Safe speed (m/s) through a turn of the given angle (degrees)."""
    a = abs(angle)
    if a < 18:
        return None
    if a < 35:
        return 14.0
    if a < 60:
        return 9.5
    if a < 100:
        return 6.5
    if a < 150:
        return 4.5
    return 3.0


def _segment_time(d: float, v0: float, v1: float, vc: float) -> float:
    """Time to drive d metres starting at v0, ending at v1, cruising at most vc."""
    if d <= 0:
        return 0.0
    vc = max(vc, v0, v1, 0.5)
    d_acc = (vc * vc - v0 * v0) / (2 * ACCEL)
    d_dec = (vc * vc - v1 * v1) / (2 * ACCEL)
    if d_acc + d_dec <= d:
        return (vc - v0) / ACCEL + (vc - v1) / ACCEL + (d - d_acc - d_dec) / vc
    vp = math.sqrt(max(ACCEL * d + (v0 * v0 + v1 * v1) / 2, 0.01))
    return max((vp - v0) / ACCEL + (vp - v1) / ACCEL, d / max(vp, 0.5))


def build_route(G, res, origin_opts: dict, dest_opts: dict, time_w: list[float],
                start_speed: float = 0.0, dest_label: str = "destination") -> dict:
    """Assemble pieces (partial start edge, path edges, partial end edge) into a route."""
    pieces = []  # (coords[(lat,lon)], length_m, seconds, edge)
    o = origin_opts[res.source_node]
    if len(o["coords"]) >= 2:
        frac_t = time_w[o["edge"]] * (o["len"] / max(G.edge_len[o["edge"]], 0.1))
        pieces.append((o["coords"], o["len"], frac_t, o["edge"]))
    for e in res.path_edges:
        pieces.append((G.edge_coords(e), G.edge_len[e], time_w[e], e))
    d_opt = dest_opts[res.goal_node]
    if len(d_opt["coords"]) >= 2:
        frac_t = time_w[d_opt["edge"]] * (d_opt["len"] / max(G.edge_len[d_opt["edge"]], 0.1))
        pieces.append((d_opt["coords"], d_opt["len"], frac_t, d_opt["edge"]))

    # ---- polyline + per-subsegment cruise speed
    pts: list[tuple[float, float]] = []
    vc: list[float] = []
    piece_start: list[int] = []
    piece_edge: list[int] = []
    for coords, length, secs, e in pieces:
        cruise = (length / secs) if secs > 0 else 8.0
        cruise = max(2.0, min(cruise, 30.0))
        piece_start.append(max(len(pts) - 1, 0))
        piece_edge.append(e)
        for k, c in enumerate(coords):
            if pts and k == 0:
                if haversine(*pts[-1], *c) < 0.3:
                    continue
            if pts and haversine(*pts[-1], *c) < 0.3:
                continue
            if pts:
                vc.append(cruise)
            pts.append(c)
    if len(pts) < 2:
        p = pts[0] if pts else (0.0, 0.0)
        pts = [p, p]
        vc = [5.0]

    n = len(pts)
    seg_d = [haversine(*pts[i], *pts[i + 1]) for i in range(n - 1)]
    cum_d = [0.0]
    for d in seg_d:
        cum_d.append(cum_d[-1] + d)
    brg = [bearing(*pts[i], *pts[i + 1]) for i in range(n - 1)]

    # ---- speed limits at vertices (turns), forward/backward kinematic passes
    vlim = [0.0] * n
    vlim[0] = start_speed
    for k in range(1, n - 1):
        lim = min(vc[k - 1], vc[k])
        cs = corner_speed(turn_angle(_smooth_bearing(pts, cum_d, k, back=True), _smooth_bearing(pts, cum_d, k, back=False)))
        if cs is not None:
            lim = min(lim, cs)
        vlim[k] = lim
    vlim[-1] = 0.0
    v = vlim[:]
    for k in range(1, n):
        v[k] = min(v[k], math.sqrt(v[k - 1] ** 2 + 2 * ACCEL * seg_d[k - 1]))
    for k in range(n - 2, -1, -1):
        v[k] = min(v[k], math.sqrt(v[k + 1] ** 2 + 2 * ACCEL * seg_d[k]))
    cum_t = [0.0]
    for k in range(n - 1):
        cum_t.append(cum_t[-1] + _segment_time(seg_d[k], v[k], v[k + 1], vc[k]))

    steps = _maneuvers(G, pieces, pts, cum_d, piece_start, dest_label)
    names_by_len: dict[str, float] = {}
    for coords, length, secs, e in pieces:
        nm = G.edge_name_str(e)
        if nm:
            names_by_len[nm] = names_by_len.get(nm, 0) + length
    main_roads = [k for k, _ in sorted(names_by_len.items(), key=lambda x: -x[1])[:2]]

    return {
        "coords": [[round(lon, 6), round(lat, 6)] for lat, lon in pts],
        "d": [round(x, 1) for x in cum_d],
        "t": [round(x, 2) for x in cum_t],
        "v": [round(x, 2) for x in v],
        "vc": [round(x, 2) for x in vc],
        "accel": ACCEL,
        "distance_m": round(cum_d[-1], 1),
        "duration_s": round(cum_t[-1], 1),
        "steps": steps,
        "summary": ("via " + " and ".join(main_roads)) if main_roads else "via local roads",
        "edges": res.path_edges,
        "piece_start": piece_start,
        "piece_edge": piece_edge,
    }


def _smooth_bearing(pts, cum_d, k, back: bool, span: float = 12.0) -> float:
    """Heading arriving at (back) or leaving (forward) vertex k, measured over ~span metres."""
    if back:
        j = k - 1
        while j > 0 and cum_d[k] - cum_d[j] < span:
            j -= 1
        return bearing(*pts[j], *pts[k])
    j = k + 1
    while j < len(pts) - 1 and cum_d[j] - cum_d[k] < span:
        j += 1
    return bearing(*pts[k], *pts[j])


def _maneuvers(G, pieces, pts, cum_d, piece_start, dest_label: str) -> list[dict]:
    steps: list[dict] = []
    if not pieces:
        return steps
    # group consecutive pieces that are the same named road
    groups = []  # [start_piece_index, name]
    for i, (_, _, _, e) in enumerate(pieces):
        nm = G.edge_name_str(e)
        if groups and nm and nm == groups[-1][1]:
            continue
        if groups and not nm and not groups[-1][1]:
            # unnamed -> unnamed: only split on a real turn
            k = piece_start[i]
            if 0 < k < len(pts) - 1:
                ang = turn_angle(_smooth_bearing(pts, cum_d, k, True), _smooth_bearing(pts, cum_d, k, False))
                if abs(ang) < 35:
                    continue
        groups.append([i, nm])

    first_name = groups[0][1]
    b0 = bearing(*pts[0], *pts[min(len(pts) - 1, 3)])
    steps.append({"type": "depart", "modifier": "straight", "name": first_name, "at_m": 0.0, "i": 0,
                  "text": f"Head {cardinal(b0)}" + (f" on {first_name}" if first_name else "")})
    for gi in range(1, len(groups)):
        pi, nm = groups[gi]
        k = piece_start[pi]
        if k <= 0 or k >= len(pts) - 1:
            continue
        ang = turn_angle(_smooth_bearing(pts, cum_d, k, True), _smooth_bearing(pts, cum_d, k, False))
        a = abs(ang)
        side = "right" if ang > 0 else "left"
        if a < 20:
            mod, verb = "straight", "Continue"
        elif a < 55:
            mod, verb = f"slight {side}", f"Keep {side}" if not nm else f"Slight {side}"
        elif a < 135:
            mod, verb = side, f"Turn {side}"
        elif a < 165:
            mod, verb = f"sharp {side}", f"Sharp {side}"
        else:
            mod, verb = "uturn", "Make a U-turn"
        if mod == "straight" and not nm:
            continue
        text = verb + (f" onto {nm}" if nm else "")
        steps.append({"type": "turn" if mod != "straight" else "continue", "modifier": mod, "name": nm,
                      "at_m": round(cum_d[k], 1), "i": k, "text": text})
    steps.append({"type": "arrive", "modifier": "straight", "name": dest_label, "at_m": round(cum_d[-1], 1),
                  "i": len(pts) - 1, "text": f"Arrive at {dest_label}"})
    # distance of each step = until next maneuver
    for i in range(len(steps) - 1):
        steps[i]["dist_m"] = round(steps[i + 1]["at_m"] - steps[i]["at_m"], 1)
    steps[-1]["dist_m"] = 0.0
    # drop tiny steps (a few metres of side street) - the driver would never notice them
    merged = [steps[0]]
    for st in steps[1:]:
        if st["type"] != "arrive" and st["dist_m"] < 18:
            merged[-1]["dist_m"] = round(merged[-1]["dist_m"] + st["dist_m"], 1)
            continue
        if st["modifier"] == "straight" and merged[-1]["type"] != "depart" and merged[-1]["dist_m"] < 25 and st["type"] != "arrive":
            merged[-1]["dist_m"] = round(merged[-1]["dist_m"] + st["dist_m"], 1)
            continue
        merged.append(st)
    return merged
