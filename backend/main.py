"""
Karachi Emergency AI - FastAPI application.

    uvicorn backend.main:app --port 8000

Serves the REST API under /api and the web app (frontend/) at /.
"""
from __future__ import annotations

import asyncio
import logging
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import select

from . import config
from . import db as dbm
from .agents.coordinator import Coordinator
from .agents.nlp import train_model
from .api import admin, core, history, lab, missions
from .api.state import state
from .models import RoadBlock
from .places import Places
from .routing.graph import RoadGraph

log = logging.getLogger("karachi-ems")
logging.basicConfig(level=logging.INFO, format="%(asctime)s  %(message)s", datefmt="%H:%M:%S")


def load_state():
    t0 = time.time()
    if not config.GRAPH_PATH.exists():
        state.error = "Road network file missing. Run: python scripts/build_road_graph.py"
        log.error(state.error)
        return
    log.info("Loading Karachi road network ...")
    state.G = RoadGraph(str(config.GRAPH_PATH))
    log.info("  %s intersections, %s road segments (%.1fs)", f"{state.G.n:,}", f"{state.G.m:,}", state.G.load_seconds)
    state.model = train_model()
    log.info("  Naive Bayes triage model: %.1f%% accuracy on %d held-out samples", state.model.accuracy * 100, state.model.n_test)
    state.places = Places()
    state.coordinator = Coordinator(state.G, state.model, state.places)
    if dbm.init_engine():
        s = dbm.session()
        try:
            for b in s.execute(select(RoadBlock).where(RoadBlock.active.is_(True))).scalars():
                state.G.blocked.update(b.edge_ids)
        finally:
            s.close()
        log.info("  PostgreSQL connected")
    else:
        log.warning("  %s", dbm.db_error)
    state.ready = True
    log.info("Ready in %.1fs -> open http://localhost:8000", time.time() - t0)


async def fleet_monitor():
    """Fleet Agent background loop: frees ambulances of abandoned missions."""
    while True:
        await asyncio.sleep(60)
        s = dbm.session()
        if s is None:
            continue
        try:
            n = state.coordinator.release_stale(s, config.STALE_MISSION_HOURS)
            if n:
                log.info("Fleet monitor released %d stale mission(s)", n)
                state.coordinator.serve_queue(s)
                s.commit()
        except Exception as exc:  # keep the loop alive
            log.warning("fleet monitor: %s", exc)
        finally:
            s.close()


@asynccontextmanager
async def lifespan(app: FastAPI):
    await asyncio.to_thread(load_state)
    task = asyncio.create_task(fleet_monitor())
    yield
    task.cancel()


app = FastAPI(title=config.APP_NAME, version="1.0",
              description="Agentic emergency response & ambulance dispatch for Karachi", lifespan=lifespan)

for r in (core.router, missions.router, history.router, lab.router, admin.router):
    app.include_router(r)


@app.middleware("http")
async def not_ready_guard(request, call_next):
    if request.url.path.startswith("/api/") and not state.ready and request.url.path != "/api/health":
        return JSONResponse({"detail": state.error or "Server is starting, please wait..."}, status_code=503)
    response = await call_next(request)
    if request.url.path.startswith("/static/"):
        response.headers["Cache-Control"] = "no-cache"  # always revalidate (ETag) so updates show at once
    return response


app.mount("/static", StaticFiles(directory=str(config.FRONTEND_DIR)), name="static")

PAGES = {"/": "index.html", "/lab": "lab.html", "/history": "history.html", "/admin": "admin.html",
         "/workflow": "workflow.html"}


def _page(name: str):
    def handler():
        return FileResponse(config.FRONTEND_DIR / name, headers={"Cache-Control": "no-cache"})
    return handler


for path, file in PAGES.items():
    app.add_api_route(path, _page(file), include_in_schema=False)
