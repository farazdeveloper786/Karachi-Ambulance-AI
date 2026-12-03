"""Offline place search + reverse geocoding using OpenStreetMap place names of Karachi."""
from __future__ import annotations

import json
import json as _json
import math
import re
import urllib.parse
import urllib.request

import numpy as np

from . import config

AREA_KINDS = {"Area", "Neighbourhood", "Housing area", "Town", "Village", "Locality", "Block",
              "Commercial area", "Industrial area"}
KIND_RANK = {"Area": 0, "Town": 0, "Neighbourhood": 1, "Landmark": 1, "Airport": 1, "University": 2, "Mall": 2,
             "Stadium": 2, "Beach": 2, "Station": 2, "Market": 2, "Junction": 2, "Housing area": 3, "Block": 3,
             "Locality": 3, "Village": 3, "Commercial area": 4, "Industrial area": 4, "Park": 5}


class Places:
    def __init__(self, path=config.PLACES_PATH):
        try:
            with open(path, encoding="utf-8") as f:
                self.items = json.load(f)
        except FileNotFoundError:
            self.items = []
        self.lat = np.array([p["lat"] for p in self.items] or [0.0])
        self.lng = np.array([p["lng"] for p in self.items] or [0.0])
        self.area_idx = np.array([i for i, p in enumerate(self.items) if p["kind"] in AREA_KINDS], dtype=np.int64)
        self.lower = [p["name"].lower() for p in self.items]

    def search(self, q: str, limit: int = 8) -> list[dict]:
        q = q.strip().lower()
        if len(q) < 2:
            return []
        words = re.findall(r"[a-z0-9]+", q)
        scored = []
        for i, name in enumerate(self.lower):
            if q in name:
                score = 0 if name.startswith(q) else 1
            elif words and all(w in name for w in words):
                score = 2
            else:
                continue
            scored.append((score, KIND_RANK.get(self.items[i]["kind"], 5), len(name), i))
        scored.sort()
        out, seen = [], set()
        for *_, i in scored:
            p = self.items[i]
            key = p["name"].lower()
            if key in seen:
                continue
            seen.add(key)
            out.append(p | {"near": self.area_name(p["lat"], p["lng"], exclude=p["name"])})
            if len(out) >= limit:
                break
        return out

    def area_name(self, lat: float, lng: float, exclude: str | None = None) -> str:
        if self.area_idx.size == 0:
            return "Karachi"
        dy = (self.lat[self.area_idx] - lat) * 110770
        dx = (self.lng[self.area_idx] - lng) * 101000
        d = dx * dx + dy * dy
        for j in np.argsort(d)[:3]:
            p = self.items[int(self.area_idx[j])]
            if p["name"] != exclude:
                return p["name"]
        return "Karachi"


def nominatim(q: str, limit: int = 5) -> list[dict]:
    """Online fallback (OpenStreetMap Nominatim), limited to Karachi."""
    url = "https://nominatim.openstreetmap.org/search?" + urllib.parse.urlencode(
        {"q": q, "format": "json", "limit": limit, "viewbox": "66.82,25.16,67.48,24.74", "bounded": 1})
    req = urllib.request.Request(url, headers={"User-Agent": "KarachiEmergencyAI/1.0 (course project)"})
    try:
        with urllib.request.urlopen(req, timeout=8) as r:
            res = _json.loads(r.read())
    except Exception:
        return []
    out = []
    for x in res:
        name = x.get("name") or x["display_name"].split(",")[0]
        out.append({"name": name, "kind": (x.get("type") or "place").replace("_", " ").title(),
                    "lat": float(x["lat"]), "lng": float(x["lon"]),
                    "near": ", ".join(x["display_name"].split(",")[1:3]).strip()})
    return out


def km(a_lat, a_lng, b_lat, b_lng) -> float:
    return math.hypot((a_lat - b_lat) * 110.77, (a_lng - b_lng) * 101.0)
