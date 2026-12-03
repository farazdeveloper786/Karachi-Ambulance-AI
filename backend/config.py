"""Application settings (read from the .env file in the project root)."""
from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

DATABASE_URL = os.getenv("DATABASE_URL", "").strip()
JWT_SECRET = os.getenv("JWT_SECRET", "dev-secret-change-me")
JWT_HOURS = int(os.getenv("JWT_HOURS", "12"))
GRAPH_PATH = ROOT / "data" / "karachi_roads.npz"
PLACES_PATH = ROOT / "data" / "karachi_places.json"
HOSPITALS_PATH = ROOT / "data" / "hospitals.json"
FRONTEND_DIR = ROOT / "frontend"
APP_NAME = "Karachi Emergency AI"
STALE_MISSION_HOURS = float(os.getenv("STALE_MISSION_HOURS", "3"))
