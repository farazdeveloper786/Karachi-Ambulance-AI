"""Routing Agent - problem-solving agent that plans routes with search algorithms."""
from __future__ import annotations

import bisect

from ..routing.directions import build_route
from ..routing.geo import haversine
from ..routing.graph import RoadGraph, Snap
from ..routing.search import ALGORITHMS, search, ucs_many
from .base import Agent


class RoutingAgent(Agent):
    name = "Routing Agent"
    agent_type = "Problem-solving (search) agent"
    icon = "route"
    color = "#3b82f6"

    def __init__(self, trace, G: RoadGraph, level: str, optimize: str = "time"):
        super().__init__(trace)
        self.G = G
        self.level = level
        self.optimize = optimize if optimize in ("time", "distance") else "time"
        self.w = G.weights(self.optimize, level)      # what the search minimises
        self.time_w = G.weights("time", level)        # used for ETA / speed profile

    # ------------------------------------------------------------------ snapping
    def snap(self, lat: float, lng: float, label: str, log: bool = True) -> Snap:
        sn = self.G.snap(lat, lng)
        if sn is None:
            raise ValueError("No road found near this point")
        if log:
            road = self.G.edge_name_str(self.G.seg_fwd[sn.seg] if self.G.seg_fwd[sn.seg] >= 0 else self.G.seg_bwd[sn.seg])
            self.perceive(f"{label.capitalize()} snapped to the nearest drivable road"
                          + (f" ({road})" if road else "") + f", {sn.dist:.0f} m from the pin.")
        return sn

    def road_name(self, sn: Snap) -> str:
        e = self.G.seg_fwd[sn.seg] if self.G.seg_fwd[sn.seg] >= 0 else self.G.seg_bwd[sn.seg]
        return self.G.edge_name_str(e)

    # ------------------------------------------------- one search, many goals
    def times_from(self, src: Snap, targets: dict) -> dict:
        """Road time from src to every target snap (one multi-goal UCS)."""
        sources = {n: o["cost"] for n, o in self.G.origin_options(src, self.time_w).items()}
        tg = {k: {n: o["cost"] for n, o in self.G.dest_options(s, self.time_w).items()} for k, s in targets.items()}
        out, expanded = ucs_many(self.G, self.time_w, sources, tg, reverse=False, blocked=self.G.blocked)
        self.think(f"One multi-goal Uniform Cost Search from the accident reached {len(out)} hospitals "
                   f"({expanded:,} intersections expanded).")
        return out

    def times_to(self, dst: Snap, origins: dict) -> dict:
        """Road time from every origin snap to dst (one UCS on the reversed graph)."""
        sources = {n: o["cost"] for n, o in self.G.dest_options(dst, self.time_w).items()}
        tg = {k: {n: o["cost"] for n, o in self.G.origin_options(s, self.time_w).items()} for k, s in origins.items()}
        out, expanded = ucs_many(self.G, self.time_w, sources, tg, reverse=True, blocked=self.G.blocked)
        self.think(f"Reverse Uniform Cost Search (on the reversed road graph) measured drive time from "
                   f"{len(out)} ambulance bases to the patient ({expanded:,} intersections expanded).")
        return out

    # ------------------------------------------------------------- planning
    def _run(self, algorithm: str, a: Snap, b: Snap, record: bool = False):
        oo = self.G.origin_options(a, self.w)
        do = self.G.dest_options(b, self.w)
        res = search(algorithm, self.G, self.w, {n: o["cost"] for n, o in oo.items()},
                     {n: o["cost"] for n, o in do.items()}, (b.lat, b.lon), self.optimize,
                     blocked=self.G.blocked, record=record)
        return res, oo, do

    def plan(self, a: Snap, b: Snap, algorithm: str = "astar", dest_label: str = "destination",
             leg_name: str = "", log: bool = True, start_speed: float = 0.0, record: bool = False) -> dict:
        res, oo, do = self._run(algorithm, a, b, record=record)
        if not res.found:
            raise ValueError("No route found (roads may be blocked)")
        oo_t = self.G.origin_options(a, self.time_w)
        do_t = self.G.dest_options(b, self.time_w)
        route = build_route(self.G, res, oo_t, do_t, self.time_w, start_speed=start_speed, dest_label=dest_label)
        route.update({
            "algorithm": algorithm, "cost": round(res.cost, 1), "optimize": self.optimize,
            "nodes_expanded": res.nodes_expanded, "nodes_generated": res.nodes_generated,
            "max_frontier": res.max_frontier, "runtime_ms": round(res.runtime_ms, 1),
            "start": [round(a.lon, 6), round(a.lat, 6)], "end": [round(b.lon, 6), round(b.lat, 6)],
            "pin_start": [round(a.query_lon, 6), round(a.query_lat, 6)],
            "pin_end": [round(b.query_lon, 6), round(b.query_lat, 6)],
        })
        if record:  # intersections in the order the algorithm expanded them (for the live animation)
            ex = res.explored
            step = max(1, len(ex) // 2500)
            route["explored"] = [[round(float(self.G.node_lon[v]), 5), round(float(self.G.node_lat[v]), 5)] for v in ex[::step]]
            route["explored_total"] = len(ex)
        if log:
            self.act(f"{ALGORITHMS[algorithm]['short']} planned the {leg_name}: {route['distance_m'] / 1000:.1f} km, "
                     f"ETA {route['duration_s'] / 60:.1f} min {route['summary']} "
                     f"({res.nodes_expanded:,} nodes expanded in {res.runtime_ms:.0f} ms, "
                     f"{len(route['steps'])} turn-by-turn steps).",
                     {"leg": leg_name, "distance_m": route["distance_m"], "duration_s": route["duration_s"]})
        return route

    def compare(self, a: Snap, b: Snap, algorithms=("bfs", "ucs", "astar", "greedy"),
                record: bool = False, sample: int = 4000) -> list[dict]:
        out = []
        best = None
        for alg in algorithms:
            res, oo, do = self._run(alg, a, b, record=record)
            item = {"algorithm": alg, **ALGORITHMS[alg], "found": res.found,
                    "nodes_expanded": res.nodes_expanded, "nodes_generated": res.nodes_generated,
                    "max_frontier": res.max_frontier, "runtime_ms": round(res.runtime_ms, 1),
                    "path_edges": len(res.path_edges)}
            if res.found:
                route = build_route(self.G, res, self.G.origin_options(a, self.time_w),
                                    self.G.dest_options(b, self.time_w), self.time_w)
                item.update({"cost": round(res.cost, 1), "distance_m": route["distance_m"],
                             "duration_s": route["duration_s"], "coords": route["coords"][::max(1, len(route["coords"]) // 600)] + [route["coords"][-1]]})
                if alg in ("ucs", "astar"):
                    best = res.cost if best is None else min(best, res.cost)
            if record:
                ex = res.explored
                step = max(1, len(ex) // sample)
                pts = ex[::step]
                item["explored"] = [[round(float(self.G.node_lon[v]), 5), round(float(self.G.node_lat[v]), 5)] for v in pts]
                item["explored_total"] = len(ex)
            out.append(item)
        for item in out:
            if item.get("cost") is not None and best is not None:
                item["is_optimal"] = abs(item["cost"] - best) < 0.5
                item["extra_pct"] = round((item["cost"] / best - 1) * 100, 1) if best else 0.0
        return out

    # ------------------------------------------------------------- re-routing
    def reroute(self, route: dict, vertex: int, cur_lat: float, cur_lng: float, b: Snap,
                speed: float, dest_label: str) -> dict:
        """Plan again from the ambulance's current position (mid-street) after a road block."""
        G = self.G
        starts, edges = route["piece_start"], route["piece_edge"]
        idx = max(0, bisect.bisect_right(starts, vertex) - 1)
        e = edges[idx]
        end_v = starts[idx + 1] if idx + 1 < len(starts) else len(route["coords"]) - 1
        coords = [(c[1], c[0]) for c in route["coords"]]
        here = (cur_lat, cur_lng)
        ahead = [here] + coords[vertex + 1:end_v + 1]
        rem = sum(haversine(*ahead[i], *ahead[i + 1]) for i in range(len(ahead) - 1))
        L = max(G.edge_len[e], 1.0)
        sources_w: dict[int, float] = {}
        sources_t: dict[int, dict] = {}
        if not (e in G.blocked):
            node = G.edge_v[e]
            sources_w[node] = self.w[e] * min(1.0, rem / L)
            sources_t[node] = {"cost": self.time_w[e] * min(1.0, rem / L), "len": rem, "coords": ahead, "edge": e}
        back_e = G.edge_rev[e]
        if (e in G.blocked or not sources_w) and back_e >= 0 and back_e not in G.blocked:
            behind = [here] + coords[starts[idx]:vertex + 1][::-1]
            done = sum(haversine(*behind[i], *behind[i + 1]) for i in range(len(behind) - 1))
            node = G.edge_v[back_e]
            sources_w[node] = self.w[back_e] * min(1.0, done / L)
            sources_t[node] = {"cost": self.time_w[back_e] * min(1.0, done / L), "len": done, "coords": behind, "edge": back_e}
            self.think("The current street itself is closed - the ambulance makes a U-turn.")
        if not sources_w:
            raise ValueError("Ambulance is trapped by road blocks")
        do = G.dest_options(b, self.w)
        res = search("astar", G, self.w, sources_w, {n: o["cost"] for n, o in do.items()}, (b.lat, b.lon),
                     self.optimize, blocked=G.blocked)
        if not res.found:
            raise ValueError("No alternative route - every way is blocked")
        new_route = build_route(G, res, sources_t, G.dest_options(b, self.time_w), self.time_w,
                                start_speed=speed, dest_label=dest_label)
        new_route.update({"algorithm": "astar", "cost": round(res.cost, 1), "optimize": self.optimize,
                          "nodes_expanded": res.nodes_expanded, "runtime_ms": round(res.runtime_ms, 1),
                          "start": new_route["coords"][0], "end": [round(b.lon, 6), round(b.lat, 6)],
                          "pin_start": new_route["coords"][0], "pin_end": [round(b.query_lon, 6), round(b.query_lat, 6)]})
        self.act(f"Re-planned with A* from the ambulance's current position: {new_route['distance_m'] / 1000:.1f} km, "
                 f"ETA {new_route['duration_s'] / 60:.1f} min {new_route['summary']}.")
        return new_route
