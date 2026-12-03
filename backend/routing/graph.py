"""
The Karachi road graph used by every search algorithm.

* Nodes  = road intersections / dead ends (real OpenStreetMap points).
* Edges  = directed road segments (one-way streets have one edge, two-way
           streets have two). Each edge stores its length, free-flow speed,
           road class, street name and the full curved geometry.
* Adjacency is stored in CSR form (offsets + flat lists) so that Python
  search loops are fast.
"""
from __future__ import annotations

import json
import math
import re
import threading
import time
from dataclasses import dataclass

import numpy as np

from .geo import haversine
from .traffic import CLASS_GROUP, LEVEL_FACTORS

CELL_M = 250.0  # spatial index cell size (metres)
_BIDI = re.compile(r"[‎‏‪-‮⁦-⁩]")


def clean_name(name: str) -> str:
    """Remove invisible direction marks; keep the English part of mixed English/Urdu names."""
    name = _BIDI.sub("", name).strip()
    if name and not name.isascii():
        latin = re.sub(r"\s{2,}", " ", re.sub(r"[^\x20-\x7E]+", " ", name)).strip(" -,")
        if sum(c.isalpha() for c in latin) >= 4:
            return latin
    return name


@dataclass
class Snap:
    """A point on the road network closest to a clicked location."""
    lat: float
    lon: float
    seg: int          # geometry segment id
    piece: int        # index of the straight piece inside the segment
    frac: float       # 0..1 position along the whole segment
    dist: float       # metres from the clicked point to the road
    query_lat: float
    query_lon: float


class RoadGraph:
    def __init__(self, path: str):
        t0 = time.time()
        z = np.load(path)
        self.node_lat = z["node_lat"].astype(np.float64)
        self.node_lon = z["node_lon"].astype(np.float64)
        self.n = int(self.node_lat.size)
        eu = z["edge_u"].astype(np.int64)
        ev = z["edge_v"].astype(np.int64)
        self.m = int(eu.size)
        self.edge_u = eu.tolist()
        self.edge_v = ev.tolist()
        self.edge_len = z["edge_len"].astype(np.float64).tolist()
        speed = z["edge_speed"].astype(np.float64)
        self.edge_speed = speed.tolist()
        self.edge_class = z["edge_class"].astype(np.int64).tolist()
        self.edge_name = z["edge_name"].astype(np.int64).tolist()
        self.edge_seg = z["edge_seg"].astype(np.int64).tolist()
        self.edge_dir = z["edge_dir"].astype(np.int64).tolist()
        self.edge_rev = z["edge_rev"].astype(np.int64).tolist()
        self.seg_off = z["seg_off"].astype(np.int64)
        self.seg_lat = z["seg_lat"]
        self.seg_lon = z["seg_lon"]
        self.names = [clean_name(n) for n in bytes(z["names"]).decode("utf-8").split("\x1f")]
        self.classes = bytes(z["classes"]).decode("utf-8").split("\x1f")
        self.meta = json.loads(bytes(z["meta"]).decode("utf-8"))
        self.n_seg = int(self.seg_off.size - 1)

        # CSR adjacency (outgoing and incoming)
        order = np.argsort(eu, kind="stable")
        self.out_off = np.concatenate([[0], np.cumsum(np.bincount(eu, minlength=self.n))]).tolist()
        self.out_edge = order.tolist()
        self.out_to = ev[order].tolist()
        rorder = np.argsort(ev, kind="stable")
        self.in_off = np.concatenate([[0], np.cumsum(np.bincount(ev, minlength=self.n))]).tolist()
        self.in_edge = rorder.tolist()
        self.in_from = eu[rorder].tolist()

        # Local metric projection (equirectangular) for fast heuristics
        self.lat0 = float(self.node_lat.mean())
        self.lon0 = float(self.node_lon.mean())
        self.kx = 111320.0 * math.cos(math.radians(self.lat0))
        self.ky = 110770.0
        self.nx = ((self.node_lon - self.lon0) * self.kx).tolist()
        self.ny = ((self.node_lat - self.lat0) * self.ky).tolist()

        # segment -> forward / backward edge
        self.seg_fwd = [-1] * self.n_seg
        self.seg_bwd = [-1] * self.n_seg
        for e in range(self.m):
            if self.edge_dir[e] == 0:
                self.seg_fwd[self.edge_seg[e]] = e
            else:
                self.seg_bwd[self.edge_seg[e]] = e

        self.vmax = float(speed.max()) / 3.6  # m/s, used by admissible A* heuristic
        self._weights: dict[str, list[float]] = {}
        self._vmax_cache: dict[int, float] = {}
        self._lock = threading.Lock()
        self.blocked: set[int] = set()
        self._build_spatial_index()
        self.bounds = [float(self.node_lon.min()), float(self.node_lat.min()),
                       float(self.node_lon.max()), float(self.node_lat.max())]
        self.load_seconds = time.time() - t0

    # ------------------------------------------------------------------ weights
    def weights(self, optimize: str = "time", level: str = "normal") -> list[float]:
        """Edge cost list: seconds (traffic-aware) or metres."""
        if optimize == "distance":
            return self.edge_len
        key = f"time:{level}"
        w = self._weights.get(key)
        if w is None:
            with self._lock:
                factors = LEVEL_FACTORS[level]
                group_factor = [factors[CLASS_GROUP.get(c, "local")] for c in self.classes]
                w = [self.edge_len[e] / (self.edge_speed[e] / 3.6 * group_factor[self.edge_class[e]])
                     for e in range(self.m)]
                self._weights[key] = w
        return w

    def h_scale(self, optimize: str, w: list[float] | None = None) -> float:
        """Multiply straight-line metres by this to get an admissible cost estimate.

        For travel time we divide by the fastest speed that exists under the current
        traffic weights, so h(n) never overestimates (admissible) but stays tight."""
        if optimize == "distance":
            return 0.995
        if w is None:
            return 0.995 / self.vmax
        key = id(w)
        v = self._vmax_cache.get(key)
        if v is None:
            v = max(l / t for l, t in zip(self.edge_len, w) if t > 0)
            self._vmax_cache[key] = v
        return 0.995 / v

    def xy(self, lat: float, lon: float) -> tuple[float, float]:
        return (lon - self.lon0) * self.kx, (lat - self.lat0) * self.ky

    # ----------------------------------------------------------------- geometry
    def seg_coords(self, s: int) -> list[tuple[float, float]]:
        o, o2 = int(self.seg_off[s]), int(self.seg_off[s + 1])
        lat = (self.seg_lat[o:o2] / 1e6).tolist()
        lon = (self.seg_lon[o:o2] / 1e6).tolist()
        return list(zip(lat, lon))

    def edge_coords(self, e: int) -> list[tuple[float, float]]:
        pts = self.seg_coords(self.edge_seg[e])
        return pts if self.edge_dir[e] == 0 else pts[::-1]

    def edge_name_str(self, e: int) -> str:
        return self.names[self.edge_name[e]] if e >= 0 else ""

    def edge_class_str(self, e: int) -> str:
        return self.classes[self.edge_class[e]] if e >= 0 else "residential"

    def node_point(self, v: int) -> tuple[float, float]:
        return float(self.node_lat[v]), float(self.node_lon[v])

    # ------------------------------------------------------------ spatial index
    def _build_spatial_index(self):
        lat = self.seg_lat.astype(np.float64) / 1e6
        lon = self.seg_lon.astype(np.float64) / 1e6
        counts = np.diff(self.seg_off)
        seg_of_pt = np.repeat(np.arange(self.n_seg, dtype=np.int64), counts)
        # densify long straight pieces so that every ~100 m of road is indexed
        ia = np.nonzero(seg_of_pt[:-1] == seg_of_pt[1:])[0]
        ib = ia + 1
        plen = np.hypot((lat[ib] - lat[ia]) * self.ky, (lon[ib] - lon[ia]) * self.kx)
        k = (plen // 100.0).astype(np.int64)
        rep = np.repeat(np.arange(ia.size), k)
        starts = np.repeat(np.cumsum(k) - k, k)
        j = np.arange(rep.size) - starts + 1
        frac = j / (k[rep] + 1)
        s_lat = lat[ia[rep]] + (lat[ib[rep]] - lat[ia[rep]]) * frac
        s_lon = lon[ia[rep]] + (lon[ib[rep]] - lon[ia[rep]]) * frac
        all_lat = np.concatenate([lat, s_lat])
        all_lon = np.concatenate([lon, s_lon])
        all_seg = np.concatenate([seg_of_pt, seg_of_pt[ia[rep]]])

        self._cell_dlat = CELL_M / self.ky
        self._cell_dlon = CELL_M / self.kx
        self._lat_min = float(all_lat.min())
        self._lon_min = float(all_lon.min())
        ci = ((all_lat - self._lat_min) / self._cell_dlat).astype(np.int64)
        cj = ((all_lon - self._lon_min) / self._cell_dlon).astype(np.int64)
        self._ncols = int(cj.max()) + 1
        cell = ci * self._ncols + cj
        key = np.unique(cell * self.n_seg + all_seg)
        cells = key // self.n_seg
        segs = key % self.n_seg
        uniq, first = np.unique(cells, return_index=True)
        ends = np.append(first[1:], cells.size)
        self._cell_segs = segs
        self._cells = {int(c): (int(a), int(b)) for c, a, b in zip(uniq, first, ends)}

    def _cell_of(self, lat: float, lon: float) -> tuple[int, int]:
        return int((lat - self._lat_min) / self._cell_dlat), int((lon - self._lon_min) / self._cell_dlon)

    def snap(self, lat: float, lon: float, max_rings: int = 24) -> Snap | None:
        """Nearest point on any drivable road (exact projection, not just a node)."""
        ci, cj = self._cell_of(lat, lon)
        qx, qy = self.xy(lat, lon)
        best = None  # (dist, seg, piece, t, plat, plon)
        seen: set[int] = set()
        for r in range(0, max_rings + 1):
            cand = []
            for di in range(-r, r + 1):
                for dj in range(-r, r + 1):
                    if max(abs(di), abs(dj)) != r:
                        continue
                    rng = self._cells.get((ci + di) * self._ncols + (cj + dj))
                    if rng:
                        for s in self._cell_segs[rng[0]:rng[1]].tolist():
                            if s not in seen:
                                seen.add(s)
                                cand.append(s)
            for s in cand:
                pts = self.seg_coords(s)
                for p in range(len(pts) - 1):
                    ax, ay = self.xy(*pts[p])
                    bx, by = self.xy(*pts[p + 1])
                    dx, dy = bx - ax, by - ay
                    ll = dx * dx + dy * dy
                    t = 0.0 if ll == 0 else max(0.0, min(1.0, ((qx - ax) * dx + (qy - ay) * dy) / ll))
                    px, py = ax + t * dx, ay + t * dy
                    d = math.hypot(qx - px, qy - py)
                    if best is None or d < best[0]:
                        best = (d, s, p, t, pts[p][0] + t * (pts[p + 1][0] - pts[p][0]),
                                pts[p][1] + t * (pts[p + 1][1] - pts[p][1]))
            # unseen cells are >= r*CELL_M away; indexed points are <= ~100 m apart
            if best is not None and best[0] <= r * CELL_M - 100.0:
                break
        if best is None:
            return None
        d, s, p, t, plat, plon = best
        pts = self.seg_coords(s)
        lens = [haversine(*pts[i], *pts[i + 1]) for i in range(len(pts) - 1)]
        total = sum(lens) or 1.0
        along = sum(lens[:p]) + t * lens[p]
        return Snap(lat=plat, lon=plon, seg=s, piece=p, frac=min(1.0, max(0.0, along / total)),
                    dist=d, query_lat=lat, query_lon=lon)

    def segments_near(self, lat: float, lon: float, radius: float) -> list[tuple[int, float]]:
        """All road segments passing within `radius` metres of a point (segment, distance)."""
        ci, cj = self._cell_of(lat, lon)
        qx, qy = self.xy(lat, lon)
        rings = int(radius // CELL_M) + 1
        out = {}
        for di in range(-rings, rings + 1):
            for dj in range(-rings, rings + 1):
                rng = self._cells.get((ci + di) * self._ncols + (cj + dj))
                if not rng:
                    continue
                for s in self._cell_segs[rng[0]:rng[1]].tolist():
                    if s in out:
                        continue
                    pts = self.seg_coords(s)
                    best = math.inf
                    for p in range(len(pts) - 1):
                        ax, ay = self.xy(*pts[p])
                        bx, by = self.xy(*pts[p + 1])
                        dx, dy = bx - ax, by - ay
                        ll = dx * dx + dy * dy
                        t = 0.0 if ll == 0 else max(0.0, min(1.0, ((qx - ax) * dx + (qy - ay) * dy) / ll))
                        best = min(best, math.hypot(qx - ax - t * dx, qy - ay - t * dy))
                    out[s] = best
        return sorted(((s, d) for s, d in out.items() if d <= radius), key=lambda x: x[1])

    def segment_edges(self, s: int) -> list[int]:
        return [e for e in (self.seg_fwd[s], self.seg_bwd[s]) if e >= 0]

    # --------------------------------------------------- virtual start / finish
    def origin_options(self, sn: Snap, w: list[float]) -> dict[int, dict]:
        """Ways to leave the snapped point: graph node -> cost & geometry to reach it."""
        pts = self.seg_coords(sn.seg)
        p = (sn.lat, sn.lon)
        opts: dict[int, dict] = {}
        fwd, bwd = self.seg_fwd[sn.seg], self.seg_bwd[sn.seg]
        if fwd >= 0:
            L = self.edge_len[fwd]
            opts[self.edge_v[fwd]] = {"cost": w[fwd] * (1 - sn.frac), "len": L * (1 - sn.frac),
                                      "coords": [p] + pts[sn.piece + 1:], "edge": fwd}
        if bwd >= 0:
            L = self.edge_len[bwd]
            node = self.edge_v[bwd]
            cost = w[bwd] * sn.frac
            if node not in opts or cost < opts[node]["cost"]:
                opts[node] = {"cost": cost, "len": L * sn.frac,
                              "coords": [p] + pts[:sn.piece + 1][::-1], "edge": bwd}
        return opts

    def dest_options(self, sn: Snap, w: list[float]) -> dict[int, dict]:
        """Ways to arrive at the snapped point: graph node -> remaining cost & geometry."""
        pts = self.seg_coords(sn.seg)
        p = (sn.lat, sn.lon)
        opts: dict[int, dict] = {}
        fwd, bwd = self.seg_fwd[sn.seg], self.seg_bwd[sn.seg]
        if fwd >= 0:
            L = self.edge_len[fwd]
            opts[self.edge_u[fwd]] = {"cost": w[fwd] * sn.frac, "len": L * sn.frac,
                                      "coords": pts[:sn.piece + 1] + [p], "edge": fwd}
        if bwd >= 0:
            L = self.edge_len[bwd]
            node = self.edge_u[bwd]
            cost = w[bwd] * (1 - sn.frac)
            if node not in opts or cost < opts[node]["cost"]:
                opts[node] = {"cost": cost, "len": L * (1 - sn.frac),
                              "coords": pts[sn.piece + 1:][::-1] + [p], "edge": bwd}
        return opts

    def stats(self) -> dict:
        return {"nodes": self.n, "edges": self.m, "segments": self.n_seg,
                "geometry_points": int(self.seg_lat.size), "load_seconds": round(self.load_seconds, 1),
                "source": self.meta.get("source"), "built": self.meta.get("built"), "bounds": self.bounds}
