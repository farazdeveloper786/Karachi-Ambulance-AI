"""
Alternative builder: read the Karachi road network from a Geofabrik OpenStreetMap extract
(.osm.pbf file) instead of the Overpass API. Use it when the public Overpass servers are busy.

    pip install osmium
    (download https://download.geofabrik.de/asia/pakistan-latest.osm.pbf)
    python scripts/build_road_graph_pbf.py path\\to\\pakistan-latest.osm.pbf

Produces exactly the same data/karachi_roads.npz as build_road_graph.py
(same graph building, one-way handling and strongly-connected-component step).
"""
from __future__ import annotations

import os
import sys
import time
from array import array

import numpy as np

sys.path.insert(0, os.path.dirname(__file__))
from build_road_graph import CLASS_INDEX, OUT, build  # noqa: E402
from osm_common import KARACHI_BBOX  # noqa: E402

try:
    import osmium
except ImportError:
    sys.exit("This script needs pyosmium:  pip install osmium")

KEEP_TAGS = ("highway", "name", "name:en", "int_name", "official_name:en", "ref", "oneway", "junction", "maxspeed",
             "access", "motor_vehicle", "motorcar", "area")
BLOCKED = {"private", "no"}


class RoadHandler(osmium.SimpleHandler):
    def __init__(self):
        super().__init__()
        self.s, self.w, self.n, self.e = KARACHI_BBOX
        self.ways: dict[int, tuple[list[int], dict]] = {}
        self.node_index: dict[int, int] = {}
        self.lats, self.lons = array("d"), array("d")

    def way(self, w):
        hw = w.tags.get("highway")
        if hw not in CLASS_INDEX:
            return
        if w.tags.get("area") == "yes":
            return
        if (w.tags.get("access") in BLOCKED or w.tags.get("motor_vehicle") in BLOCKED
                or w.tags.get("motorcar") in BLOCKED):
            return
        refs, coords, inside = [], [], False
        for nd in w.nodes:
            if not nd.location.valid():
                return
            lat, lon = nd.location.lat, nd.location.lon
            refs.append(nd.ref)
            coords.append((lat, lon))
            if not inside and self.s <= lat <= self.n and self.w <= lon <= self.e:
                inside = True
        if not inside or len(refs) < 2:
            return
        for ref, (lat, lon) in zip(refs, coords):
            if ref not in self.node_index:
                self.node_index[ref] = len(self.lats)
                self.lats.append(lat)
                self.lons.append(lon)
        tags = {k: w.tags.get(k) for k in KEEP_TAGS if w.tags.get(k) is not None}
        self.ways[w.id] = (refs, tags)


def main():
    path = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(OUT), "osm_cache", "pakistan-latest.osm.pbf")
    if not os.path.exists(path):
        sys.exit(f"File not found: {path}")
    t0 = time.time()
    print(f"Reading {path} (this takes a minute) ...", flush=True)
    h = RoadHandler()
    h.apply_file(path, locations=True, idx="flex_mem")
    print(f"  {len(h.ways)} Karachi road ways, {len(h.lats)} points ({time.time() - t0:.0f}s)", flush=True)
    arrays = build(h.ways, h.node_index, h.lats, h.lons,
                   source="OpenStreetMap contributors (ODbL) via Geofabrik extract")
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    np.savez_compressed(OUT, **arrays)
    print(f"Saved {OUT} ({os.path.getsize(OUT) / 1e6:.1f} MB) in {time.time() - t0:.0f}s", flush=True)


if __name__ == "__main__":
    main()
