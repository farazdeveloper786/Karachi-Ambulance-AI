"""Shared helpers for talking to the OpenStreetMap Overpass API."""
from __future__ import annotations

import json
import time
import urllib.parse
import urllib.request

# Greater Karachi: Hawksbay (west) to Port Qasim / Steel Town (east),
# Clifton coast (south) to Surjani / Northern Bypass / Bahria Town (north).
KARACHI_BBOX = (24.74, 66.82, 25.16, 67.48)  # (south, west, north, east)

OVERPASS_ENDPOINTS = [
    "https://overpass-api.de/api/interpreter",
    "https://lz4.overpass-api.de/api/interpreter",
    "https://z.overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
    "https://overpass.private.coffee/api/interpreter",
]

USER_AGENT = "KarachiEmergencyAI/1.0 (OSM routing course project)"


def overpass(query: str, retries: int = 5, timeout: int = 240) -> dict:
    """Run an Overpass QL query, trying several public mirrors."""
    data = urllib.parse.urlencode({"data": query}).encode()
    last_err: Exception | None = None
    for attempt in range(retries):
        for url in OVERPASS_ENDPOINTS:
            try:
                t0 = time.time()
                req = urllib.request.Request(url, data=data, headers={"User-Agent": USER_AGENT})
                with urllib.request.urlopen(req, timeout=timeout) as resp:
                    raw = resp.read()
                print(f"    {url.split('/')[2]}: {len(raw) / 1e6:.1f} MB in {time.time() - t0:.0f}s", flush=True)
                return json.loads(raw)
            except Exception as exc:  # network error, 429, 504 ...
                last_err = exc
                print(f"    {url.split('/')[2]} failed: {exc}", flush=True)
        wait = 15 * (attempt + 1)
        print(f"  all mirrors failed, retrying in {wait}s ...", flush=True)
        time.sleep(wait)
    raise RuntimeError(f"Overpass query failed: {last_err}")
