"""
Build the real Karachi drivable road network from OpenStreetMap.

    python scripts/build_road_graph.py

Steps (the same ideas OSMnx uses internally, written out so we can explain them):
  1. Download every drivable road (motorway ... residential) of Karachi from the
     Overpass API, tile by tile.
  2. Turn OSM "ways" into a directed graph: graph nodes are intersections and
     dead ends, edges are road segments between them. Every edge keeps its full
     curved geometry, length, speed, road class and street name.
  3. Respect one-way streets (oneway=yes / -1, motorways, roundabouts).
  4. Keep only the largest strongly connected component, so that every node can
     reach every other node (no dead routes).
  5. Save compact numpy arrays to data/karachi_roads.npz.
"""
from __future__ import annotations

import json
import math
import os
import sys
import time
from array import array

import numpy as np

sys.path.insert(0, os.path.dirname(__file__))
from osm_common import KARACHI_BBOX, overpass  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "data", "karachi_roads.npz")
CACHE = os.path.join(ROOT, "data", "osm_cache")  # raw tiles, so an interrupted download can resume

# Road classes kept for ambulances, with realistic free-flow speeds (km/h) for Karachi.
ROAD_CLASSES = [
    "motorway", "motorway_link", "trunk", "trunk_link", "primary", "primary_link",
    "secondary", "secondary_link", "tertiary", "tertiary_link", "unclassified",
    "residential", "living_street",
]
CLASS_SPEED = {
    "motorway": 85, "motorway_link": 50, "trunk": 60, "trunk_link": 40,
    "primary": 48, "primary_link": 35, "secondary": 40, "secondary_link": 30,
    "tertiary": 34, "tertiary_link": 28, "unclassified": 26, "residential": 22,
    "living_street": 12,
}
CLASS_INDEX = {c: i for i, c in enumerate(ROAD_CLASSES)}

TILES = (5, 5)  # rows x cols over the bounding box (small tiles = fewer server time-outs)


def haversine(lat1, lon1, lat2, lon2):
    r = 6371008.8
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def parse_speed(value: str | None, default: float) -> float:
    if not value:
        return default
    v = value.lower().strip()
    num = ""
    for ch in v:
        if ch.isdigit() or ch == ".":
            num += ch
        elif num:
            break
    if not num:
        return default
    speed = float(num) * (1.609 if "mph" in v else 1.0)
    return max(10.0, min(speed, 100.0))


def download():
    s, w, n, e = KARACHI_BBOX
    rows, cols = TILES
    dlat, dlon = (n - s) / rows, (e - w) / cols
    regex = "|".join(ROAD_CLASSES)
    ways: dict[int, tuple[list[int], dict]] = {}
    node_index: dict[int, int] = {}
    lats, lons = array("d"), array("d")
    for r in range(rows):
        for c in range(cols):
            ts, tw = s + r * dlat, w + c * dlon
            tn, te = ts + dlat, tw + dlon
            print(f"[{r * cols + c + 1}/{rows * cols}] tile {ts:.3f},{tw:.3f} -> {tn:.3f},{te:.3f}", flush=True)
            cache = os.path.join(CACHE, f"roads_{r}_{c}.json")
            if os.path.exists(cache):
                with open(cache, encoding="utf-8") as f:
                    data = json.load(f)
                print("    (from cache)", flush=True)
            else:
                q = f"""
[out:json][timeout:300][maxsize:1073741824];
way["highway"~"^({regex})$"]["area"!="yes"]["access"!~"^(private|no)$"]["motor_vehicle"!~"^(private|no)$"]["motorcar"!~"^(private|no)$"]({ts},{tw},{tn},{te});
out body qt;
>;
out skel qt;
"""
                data = overpass(q)
                os.makedirs(CACHE, exist_ok=True)
                with open(cache, "w", encoding="utf-8") as f:
                    json.dump(data, f, separators=(",", ":"))
                time.sleep(2)
            nw = 0
            for el in data["elements"]:
                if el["type"] == "node":
                    if el["id"] not in node_index:
                        node_index[el["id"]] = len(lats)
                        lats.append(el["lat"])
                        lons.append(el["lon"])
                elif el["type"] == "way":
                    if el["id"] not in ways:
                        ways[el["id"]] = (el["nodes"], el.get("tags", {}))
                        nw += 1
            print(f"    +{nw} ways (total {len(ways)} ways, {len(lats)} points)", flush=True)
            del data
    return ways, node_index, lats, lons


def oneway_mode(tags: dict) -> int:
    """1 = forward only, -1 = reverse only, 0 = both directions."""
    ow = str(tags.get("oneway", "")).lower()
    if ow in ("yes", "true", "1"):
        return 1
    if ow in ("-1", "reverse"):
        return -1
    if ow in ("no", "false", "0"):
        return 0
    if tags.get("highway") == "motorway" or tags.get("junction") in ("roundabout", "circular"):
        return 1
    return 0


def road_name(tags: dict) -> str:
    """Prefer an English street name; fall back to the road number, then the local-script name."""
    for key in ("name:en", "int_name", "official_name:en"):
        if tags.get(key):
            return str(tags[key]).strip()
    name = str(tags.get("name") or "").strip()
    if name and name.isascii():
        return name
    if tags.get("ref"):
        return str(tags["ref"]).strip()
    return name


def largest_scc(n: int, eu: list[int], ev: list[int]) -> list[int]:
    """Iterative Kosaraju. Returns component id for every node."""
    fu = np.asarray(eu, dtype=np.int64)
    fv = np.asarray(ev, dtype=np.int64)
    order = np.argsort(fu, kind="stable")
    offs = np.concatenate([[0], np.cumsum(np.bincount(fu, minlength=n))]).tolist()
    tg = fv[order].tolist()
    rorder = np.argsort(fv, kind="stable")
    roffs = np.concatenate([[0], np.cumsum(np.bincount(fv, minlength=n))]).tolist()
    rtg = fu[rorder].tolist()

    visited = bytearray(n)
    finish: list[int] = []
    for s in range(n):
        if visited[s]:
            continue
        visited[s] = 1
        stack = [(s, offs[s])]
        while stack:
            node, i = stack[-1]
            if i < offs[node + 1]:
                stack[-1] = (node, i + 1)
                w = tg[i]
                if not visited[w]:
                    visited[w] = 1
                    stack.append((w, offs[w]))
            else:
                stack.pop()
                finish.append(node)
    comp = [-1] * n
    c = 0
    for s in reversed(finish):
        if comp[s] != -1:
            continue
        comp[s] = c
        stack = [s]
        while stack:
            node = stack.pop()
            for i in range(roffs[node], roffs[node + 1]):
                w = rtg[i]
                if comp[w] == -1:
                    comp[w] = c
                    stack.append(w)
        c += 1
    return comp


def build(ways, node_index, lats, lons, source="OpenStreetMap contributors (ODbL) via Overpass API"):
    print("Building graph ...", flush=True)
    # 1) find graph nodes: intersections (used >= 2 times) and way end points
    use = {}
    for nodes, _ in ways.values():
        for nid in nodes:
            use[nid] = use.get(nid, 0) + 1
        use[nodes[0]] = use.get(nodes[0], 0) + 2
        use[nodes[-1]] = use.get(nodes[-1], 0) + 2

    names: list[str] = [""]
    name_id = {"": 0}
    gnode: dict[int, int] = {}  # osm id -> graph index

    def gidx(osm_id):
        k = gnode.get(osm_id)
        if k is None:
            k = gnode[osm_id] = len(gnode)
        return k

    seg_off = array("q", [0])
    seg_lat, seg_lon = array("i"), array("i")
    eu, ev, elen, espeed, eclass, ename, eseg, edir, erev = ([] for _ in range(9))

    for nodes, tags in ways.values():
        hw = tags.get("highway")
        if hw not in CLASS_INDEX:
            continue
        mode = oneway_mode(tags)
        nm = road_name(tags)
        if nm not in name_id:
            name_id[nm] = len(names)
            names.append(nm)
        nmi = name_id[nm]
        speed = parse_speed(tags.get("maxspeed"), CLASS_SPEED[hw])
        speed = min(speed, CLASS_SPEED[hw] * 1.15)
        cls = CLASS_INDEX[hw]

        start = 0
        for i in range(1, len(nodes)):
            nid = nodes[i]
            if use.get(nid, 0) >= 2 or i == len(nodes) - 1:
                seg = nodes[start:i + 1]
                start = i
                # drop missing points / duplicates
                pts = []
                for x in seg:
                    j = node_index.get(x)
                    if j is None:
                        pts = []
                        break
                    if pts and pts[-1][0] == x:
                        continue
                    pts.append((x, j))
                if len(pts) < 2 or pts[0][0] == pts[-1][0]:
                    continue
                length = 0.0
                for k in range(1, len(pts)):
                    a, b = pts[k - 1][1], pts[k][1]
                    length += haversine(lats[a], lons[a], lats[b], lons[b])
                if length < 0.5:
                    continue
                sid = len(seg_off) - 1
                for _, j in pts:
                    seg_lat.append(int(round(lats[j] * 1e6)))
                    seg_lon.append(int(round(lons[j] * 1e6)))
                seg_off.append(len(seg_lat))
                a, b = gidx(pts[0][0]), gidx(pts[-1][0])
                fwd = rev = -1
                if mode in (0, 1):
                    fwd = len(eu)
                    eu.append(a); ev.append(b); edir.append(0)
                    elen.append(length); espeed.append(speed); eclass.append(cls)
                    ename.append(nmi); eseg.append(sid); erev.append(-1)
                if mode in (0, -1):
                    rev = len(eu)
                    eu.append(b); ev.append(a); edir.append(1)
                    elen.append(length); espeed.append(speed); eclass.append(cls)
                    ename.append(nmi); eseg.append(sid); erev.append(-1)
                if fwd >= 0 and rev >= 0:
                    erev[fwd] = rev
                    erev[rev] = fwd

    n = len(gnode)
    print(f"  raw graph: {n} nodes, {len(eu)} edges, {len(seg_off) - 1} segments", flush=True)

    # 2) keep largest strongly connected component
    comp = largest_scc(n, eu, ev)
    counts: dict[int, int] = {}
    for c in comp:
        counts[c] = counts.get(c, 0) + 1
    big = max(counts, key=counts.get)
    keep_node = [c == big for c in comp]
    new_id = [-1] * n
    k = 0
    for i in range(n):
        if keep_node[i]:
            new_id[i] = k
            k += 1
    keep_edges = [i for i in range(len(eu)) if keep_node[eu[i]] and keep_node[ev[i]]]
    edge_new = {old: new for new, old in enumerate(keep_edges)}
    print(f"  largest SCC: {k} nodes ({k / n:.1%}), {len(keep_edges)} edges", flush=True)

    osm_ids = [0] * n
    for osm, gi in gnode.items():
        osm_ids[gi] = osm
    node_lat = np.zeros(k)
    node_lon = np.zeros(k)
    for osm, gi in gnode.items():
        ni = new_id[gi]
        if ni >= 0:
            j = node_index[osm]
            node_lat[ni] = lats[j]
            node_lon[ni] = lons[j]

    # 3) compact segment geometry to the kept edges only
    used_segs = sorted({eseg[i] for i in keep_edges})
    seg_new = {s: i for i, s in enumerate(used_segs)}
    so = np.frombuffer(seg_off, dtype=np.int64)
    sl = np.frombuffer(seg_lat, dtype=np.int32)
    sn = np.frombuffer(seg_lon, dtype=np.int32)
    parts_lat, parts_lon, new_off = [], [], [0]
    for s in used_segs:
        parts_lat.append(sl[so[s]:so[s + 1]])
        parts_lon.append(sn[so[s]:so[s + 1]])
        new_off.append(new_off[-1] + int(so[s + 1] - so[s]))

    arrays = dict(
        node_lat=node_lat,
        node_lon=node_lon,
        edge_u=np.array([new_id[eu[i]] for i in keep_edges], dtype=np.int32),
        edge_v=np.array([new_id[ev[i]] for i in keep_edges], dtype=np.int32),
        edge_len=np.array([elen[i] for i in keep_edges], dtype=np.float32),
        edge_speed=np.array([espeed[i] for i in keep_edges], dtype=np.float32),
        edge_class=np.array([eclass[i] for i in keep_edges], dtype=np.uint8),
        edge_name=np.array([ename[i] for i in keep_edges], dtype=np.int32),
        edge_seg=np.array([seg_new[eseg[i]] for i in keep_edges], dtype=np.int32),
        edge_dir=np.array([edir[i] for i in keep_edges], dtype=np.uint8),
        edge_rev=np.array([edge_new.get(erev[i], -1) if erev[i] >= 0 else -1 for i in keep_edges], dtype=np.int32),
        seg_off=np.array(new_off, dtype=np.int64),
        seg_lat=np.concatenate(parts_lat).astype(np.int32),
        seg_lon=np.concatenate(parts_lon).astype(np.int32),
        names=np.frombuffer("\x1f".join(names).encode("utf-8"), dtype=np.uint8),
        classes=np.frombuffer("\x1f".join(ROAD_CLASSES).encode("utf-8"), dtype=np.uint8),
        meta=np.frombuffer(json.dumps({
            "source": source,
            "bbox": KARACHI_BBOX,
            "built": time.strftime("%Y-%m-%d %H:%M"),
            "nodes": int(k), "edges": len(keep_edges), "segments": len(used_segs),
        }).encode("utf-8"), dtype=np.uint8),
    )
    return arrays


def main():
    t0 = time.time()
    ways, node_index, lats, lons = download()
    arrays = build(ways, node_index, lats, lons)
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    np.savez_compressed(OUT, **arrays)
    size = os.path.getsize(OUT) / 1e6
    print(f"Saved {OUT} ({size:.1f} MB) in {time.time() - t0:.0f}s", flush=True)


if __name__ == "__main__":
    main()
