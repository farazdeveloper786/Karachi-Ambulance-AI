"""
Traffic model for Karachi.

Live traffic feeds (like Google's) are not freely available, so the environment
simulates congestion by time of day. Every road class has a speed factor for
three traffic levels. Karachi is UTC+5 all year (no daylight saving).
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

KARACHI_TZ = timezone(timedelta(hours=5), name="PKT")

# Road class -> traffic group
CLASS_GROUP = {
    "motorway": "highway", "motorway_link": "highway", "trunk": "highway", "trunk_link": "highway",
    "primary": "arterial", "primary_link": "arterial", "secondary": "arterial", "secondary_link": "arterial",
    "tertiary": "collector", "tertiary_link": "collector", "unclassified": "collector",
    "residential": "local", "living_street": "local",
}

# Fraction of free-flow speed an ambulance (with siren) can keep.
LEVEL_FACTORS = {
    "free": {"highway": 1.0, "arterial": 1.0, "collector": 1.0, "local": 1.0},
    "normal": {"highway": 0.86, "arterial": 0.76, "collector": 0.82, "local": 0.9},
    "rush": {"highway": 0.64, "arterial": 0.52, "collector": 0.64, "local": 0.8},
}

LEVEL_LABEL = {"free": "Light traffic", "normal": "Normal traffic", "rush": "Rush hour"}


def karachi_now() -> datetime:
    return datetime.now(KARACHI_TZ)


def level_for_hour(hour: int) -> str:
    if hour >= 23 or hour < 6:
        return "free"
    if 8 <= hour < 11 or 17 <= hour < 21:
        return "rush"
    return "normal"


def resolve_level(level: str | None) -> str:
    """'live' (or None) -> level from the current Karachi clock."""
    if level in LEVEL_FACTORS:
        return level
    return level_for_hour(karachi_now().hour)


def traffic_status(level: str | None = None) -> dict:
    lv = resolve_level(level)
    now = karachi_now()
    return {
        "level": lv,
        "label": LEVEL_LABEL[lv],
        "mode": "manual" if level in LEVEL_FACTORS else "live",
        "karachi_time": now.strftime("%I:%M %p"),
        "factors": LEVEL_FACTORS[lv],
    }
