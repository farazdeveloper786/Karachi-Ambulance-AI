"""Shared in-memory state created once at start-up (road graph, AI model, places, coordinator)."""
from __future__ import annotations


class AppState:
    G = None
    model = None
    places = None
    coordinator = None
    ready = False
    error: str | None = None


state = AppState()
