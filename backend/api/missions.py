"""Emergencies, live missions, status updates, re-routing, road blocks and algorithm comparison."""
from __future__ import annotations

import bisect
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from .. import db as dbm
from ..agents.base import Trace
from ..agents.routing_agent import RoutingAgent
from ..models import AlgorithmRun, Dispatch, Emergency, RoadBlock
from ..routing.traffic import resolve_level
from .state import state

router = APIRouter(prefix="/api", tags=["missions"])


class EmergencyIn(BaseModel):
    lat: float = Field(..., ge=24.6, le=25.3)
    lng: float = Field(..., ge=66.7, le=67.6)
    type: str | None = None
    description: str = Field("", max_length=600)
    flags: list[str] = []
    algorithm: str = "astar"
    optimize: str = "time"
    traffic: str | None = None


@router.post("/emergencies")
def create_emergency(body: EmergencyIn, db: Session = Depends(dbm.get_db)):
    if body.algorithm not in ("astar", "ucs", "bfs", "greedy"):
        raise HTTPException(400, "Unknown algorithm")
    try:
        return state.coordinator.new_emergency(db, body.lat, body.lng, body.type, body.description, body.flags,
                                               body.algorithm, body.optimize, body.traffic)
    except ValueError as exc:
        db.rollback()
        raise HTTPException(400, str(exc))


def _load(db: Session, dispatch_id: int) -> Dispatch:
    d = db.execute(select(Dispatch).where(Dispatch.id == dispatch_id).options(
        selectinload(Dispatch.emergency), selectinload(Dispatch.ambulance),
        selectinload(Dispatch.base_hospital), selectinload(Dispatch.destination_hospital))).scalar_one_or_none()
    if d is None:
        raise HTTPException(404, "Mission not found")
    return d


@router.get("/missions/active")
def active_missions(db: Session = Depends(dbm.get_db), routes: bool = True):
    c = state.coordinator
    queued = db.scalar(select(Emergency.id).where(Emergency.status == "queued").limit(1))
    return {"missions": [c.mission_payload(d, with_routes=routes) for d in c.active_dispatches(db)],
            "queued": queued is not None}


@router.get("/missions/{dispatch_id}")
def mission(dispatch_id: int, db: Session = Depends(dbm.get_db)):
    return state.coordinator.mission_payload(_load(db, dispatch_id))


class StatusIn(BaseModel):
    status: str
    sim_seconds: float | None = None


@router.post("/dispatches/{dispatch_id}/status")
def set_status(dispatch_id: int, body: StatusIn, db: Session = Depends(dbm.get_db)):
    if body.status not in ("on_scene", "transporting", "completed", "cancelled"):
        raise HTTPException(400, "Invalid status")
    d = _load(db, dispatch_id)
    return state.coordinator.update_status(db, d, body.status, body.sim_seconds)


class ProgressIn(BaseModel):
    phase: int
    progress_s: float


@router.post("/dispatches/{dispatch_id}/progress")
def set_progress(dispatch_id: int, body: ProgressIn, db: Session = Depends(dbm.get_db)):
    d = db.get(Dispatch, dispatch_id)
    if d and d.status in ("dispatched", "on_scene", "transporting"):
        d.sim_phase, d.sim_progress_s = body.phase, max(0.0, body.progress_s)
        db.commit()
    return {"ok": True}


class RerouteIn(BaseModel):
    leg: int = Field(..., ge=0, le=1)
    vertex: int = Field(..., ge=0)
    lat: float
    lng: float
    speed: float = 0.0


@router.post("/dispatches/{dispatch_id}/reroute")
def reroute(dispatch_id: int, body: RerouteIn, db: Session = Depends(dbm.get_db)):
    d = _load(db, dispatch_id)
    route = d.route_to_scene if body.leg == 0 else d.route_to_hospital
    if not route or d.status in ("completed", "cancelled"):
        raise HTTPException(400, "Mission is not active")
    idx = max(0, bisect.bisect_right(route["piece_start"], body.vertex) - 1)
    if idx >= len(route["piece_start"]) - 1:
        return {"skipped": True, "reason": "Already on the destination street"}
    trace = Trace()
    router_agent = RoutingAgent(trace, state.G, d.traffic_level or resolve_level(None), d.optimize)
    if body.leg == 0:
        e = d.emergency
        target = router_agent.snap(e.lat, e.lng, "patient", log=False)
        label = "the patient"
    else:
        h = d.destination_hospital
        target = state.coordinator.hospital_snap(h)
        label = h.short_name
    router_agent.perceive("Road closure detected ahead on the planned route.")
    try:
        new_route = router_agent.reroute(route, body.vertex, body.lat, body.lng, target, body.speed, label)
    except ValueError as exc:
        raise HTTPException(409, str(exc))
    if body.leg == 0:
        d.route_to_scene = new_route
    else:
        d.route_to_hospital = new_route
    d.reroute_count += 1
    d.sim_progress_s = 0
    state.coordinator.save_trace(db, d.emergency_id, trace)
    db.commit()
    return {"skipped": False, "leg": body.leg, "route": new_route, "trace": trace.entries}


@router.post("/dispatches/{dispatch_id}/cancel")
def cancel(dispatch_id: int, db: Session = Depends(dbm.get_db)):
    d = _load(db, dispatch_id)
    return state.coordinator.update_status(db, d, "cancelled", None)


@router.get("/dispatches/{dispatch_id}/compare")
def compare(dispatch_id: int, db: Session = Depends(dbm.get_db)):
    """Run BFS, UCS, A* and Greedy on both legs of a mission and compare them."""
    d = _load(db, dispatch_id)
    trace = Trace()
    r = RoutingAgent(trace, state.G, d.traffic_level or resolve_level(None), d.optimize)
    e = d.emergency
    acc = r.snap(e.lat, e.lng, "patient", log=False)
    base = state.coordinator.hospital_snap(d.base_hospital)
    dest = state.coordinator.hospital_snap(d.destination_hospital)
    legs = {"to_scene": r.compare(base, acc), "to_hospital": r.compare(acc, dest)}
    if not db.scalar(select(AlgorithmRun.id).where(AlgorithmRun.dispatch_id == d.id).limit(1)):
        for leg, items in legs.items():
            for it in items:
                db.add(AlgorithmRun(dispatch_id=d.id, leg=leg, algorithm=it["algorithm"], cost=it.get("cost"),
                                    distance_m=it.get("distance_m"), duration_s=it.get("duration_s"),
                                    nodes_expanded=it["nodes_expanded"], nodes_generated=it["nodes_generated"],
                                    max_frontier=it["max_frontier"], runtime_ms=it["runtime_ms"],
                                    path_edges=it["path_edges"], is_optimal=it.get("is_optimal")))
        db.commit()
    return {"dispatch_id": d.id, "optimize": d.optimize, "legs": legs}


# ------------------------------------------------------------------ road blocks
class BlockIn(BaseModel):
    lat: float
    lng: float
    reason: str = Field("Road closed", max_length=120)


def _block_payload(b: RoadBlock) -> dict:
    G = state.G
    segs = sorted({G.edge_seg[e] for e in (b.edge_ids or []) if 0 <= e < G.m} or {b.segment_id})
    lines = [[[round(lon, 6), round(lat, 6)] for lat, lon in G.seg_coords(s)] for s in segs]
    return {"id": b.id, "lat": b.lat, "lng": b.lng, "road": b.road_name, "reason": b.reason,
            "edge_ids": list(b.edge_ids or []), "lines": lines,
            "created_at": b.created_at.isoformat() if b.created_at else None}


@router.get("/roadblocks")
def list_blocks(db: Session = Depends(dbm.get_db)):
    return [_block_payload(b) for b in db.execute(select(RoadBlock).where(RoadBlock.active.is_(True))).scalars()]


@router.post("/roadblocks")
def add_block(body: BlockIn, db: Session = Depends(dbm.get_db)):
    G = state.G
    sn = G.snap(body.lat, body.lng)
    if sn is None or sn.dist > 120:
        raise HTTPException(400, "Click directly on a road to close it")
    edges = G.segment_edges(sn.seg)
    name = G.edge_name_str(edges[0])
    if name:
        # divided roads are two one-way carriageways in OSM: close both directions
        for s, _ in G.segments_near(sn.lat, sn.lon, 40):
            if s != sn.seg and G.edge_name_str(G.segment_edges(s)[0]) == name:
                edges += G.segment_edges(s)
    edges = sorted(set(edges))
    name = name or "Unnamed road"
    b = RoadBlock(segment_id=sn.seg, edge_ids=edges, lat=sn.lat, lng=sn.lon, road_name=name, reason=body.reason)
    db.add(b)
    db.commit()
    G.blocked.update(edges)
    affected = []
    for d in state.coordinator.active_dispatches(db):
        for leg, route in ((0, d.route_to_scene), (1, d.route_to_hospital)):
            if route and set(edges) & set(route.get("piece_edge", [])):
                affected.append({"dispatch_id": d.id, "leg": leg})
    return {"block": _block_payload(b), "affected": affected}


@router.delete("/roadblocks/{block_id}")
def remove_block(block_id: int, db: Session = Depends(dbm.get_db)):
    b = db.get(RoadBlock, block_id)
    if not b:
        raise HTTPException(404, "Road block not found")
    b.active = False
    b.removed_at = datetime.now(timezone.utc)
    db.commit()
    still = set()
    for other in db.execute(select(RoadBlock).where(RoadBlock.active.is_(True))).scalars():
        still.update(other.edge_ids)
    state.G.blocked = still
    return {"ok": True}
