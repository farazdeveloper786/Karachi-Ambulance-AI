"""
Download Karachi hospitals and searchable place names from OpenStreetMap.

    python scripts/fetch_places.py

Creates:
  data/osm_hospitals.json   every hospital OSM knows inside Karachi (name + exact location)
  data/karachi_places.json  areas, blocks, chowrangis and landmarks for the search box
"""
from __future__ import annotations

import json
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
from osm_common import KARACHI_BBOX, overpass  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "data")


def center(el):
    if "lat" in el:
        return el["lat"], el["lon"]
    if "center" in el:
        return el["center"]["lat"], el["center"]["lon"]
    return None


def save(name, obj):
    os.makedirs(DATA, exist_ok=True)
    path = os.path.join(DATA, name)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
    print(f"  saved {path} ({len(obj)} records)")


def kind_of(tags):
    if "place" in tags:
        return {"suburb": "Area", "neighbourhood": "Neighbourhood", "quarter": "Area", "town": "Town",
                "village": "Village", "locality": "Locality", "hamlet": "Village",
                "city_block": "Block"}.get(tags["place"], "Area")
    if tags.get("aeroway") == "aerodrome":
        return "Airport"
    if tags.get("amenity") in ("university", "college"):
        return "University"
    if tags.get("amenity") == "marketplace":
        return "Market"
    if tags.get("amenity") == "bus_station" or tags.get("railway") == "station":
        return "Station"
    if tags.get("shop") == "mall":
        return "Mall"
    if tags.get("leisure") == "stadium":
        return "Stadium"
    if tags.get("leisure") == "park":
        return "Park"
    if tags.get("natural") == "beach" or tags.get("leisure") == "beach_resort":
        return "Beach"
    if "tourism" in tags or "historic" in tags:
        return "Landmark"
    if "landuse" in tags:
        return {"residential": "Housing area", "commercial": "Commercial area",
                "industrial": "Industrial area"}.get(tags["landuse"], "Area")
    return "Junction"


def main():
    s, w, n, e = KARACHI_BBOX
    bb = f"{s},{w},{n},{e}"

    print("Hospitals ...")
    data = overpass(f"""[out:json][timeout:240];
(
  nwr["amenity"="hospital"]({bb});
  nwr["healthcare"="hospital"]({bb});
);
out center tags qt;""")
    hospitals, seen = [], set()
    for el in data["elements"]:
        c, tags = center(el), el.get("tags", {})
        name = tags.get("name:en") or tags.get("name")
        key = f"{el['type']}/{el['id']}"
        if not c or not name or key in seen:
            continue
        seen.add(key)
        hospitals.append({
            "osm": key, "name": name, "name_local": tags.get("name"),
            "lat": round(c[0], 6), "lng": round(c[1], 6),
            "emergency": tags.get("emergency"),
            "speciality": tags.get("healthcare:speciality"),
            "operator": tags.get("operator"),
            "street": tags.get("addr:street") or tags.get("addr:full"),
            "phone": tags.get("phone") or tags.get("contact:phone"),
        })
    hospitals.sort(key=lambda h: h["name"].lower())
    save("osm_hospitals.json", hospitals)

    print("Places ...")
    data = overpass(f"""[out:json][timeout:300];
(
  node["place"~"^(suburb|neighbourhood|quarter|town|village|locality|hamlet|city_block)$"]["name"]({bb});
  nwr["aeroway"="aerodrome"]["name"]({bb});
  nwr["amenity"~"^(university|college|marketplace|bus_station)$"]["name"]({bb});
  nwr["railway"="station"]["name"]({bb});
  nwr["shop"="mall"]["name"]({bb});
  nwr["tourism"~"^(attraction|museum|zoo|theme_park)$"]["name"]({bb});
  nwr["historic"]["name"]({bb});
  nwr["leisure"~"^(stadium|park|beach_resort)$"]["name"]({bb});
  nwr["natural"="beach"]["name"]({bb});
  nwr["landuse"~"^(residential|commercial|industrial)$"]["name"]({bb});
  node["name"~"chowrangi|chowk|roundabout|interchange|flyover|morr",i]({bb});
);
out center tags qt;""")
    places, seen = [], set()
    for el in data["elements"]:
        c, tags = center(el), el.get("tags", {})
        name = tags.get("name:en") or tags.get("name")
        if not c or not name:
            continue
        key = (name.lower().strip(), round(c[0], 3), round(c[1], 3))
        if key in seen:
            continue
        seen.add(key)
        places.append({"name": name.strip(), "kind": kind_of(tags), "lat": round(c[0], 6), "lng": round(c[1], 6)})
    places.sort(key=lambda p: p["name"].lower())
    save("karachi_places.json", places)


if __name__ == "__main__":
    main()
