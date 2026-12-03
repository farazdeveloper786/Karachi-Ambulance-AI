"""Algorithm Lab: run BFS / UCS / A* / Greedy between any two points and visualise the search."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from .. import db as dbm
from ..agents.base import Trace
from ..agents.routing_agent import RoutingAgent
from ..models import AlgorithmRun
from ..routing.traffic import resolve_level
from .state import state

router = APIRouter(prefix="/api/lab", tags=["lab"])


class Point(BaseModel):
    lat: float
    lng: float


class LabIn(BaseModel):
    start: Point
    goal: Point
    algorithms: list[str] = Field(default_factory=lambda: ["bfs", "ucs", "astar", "greedy"])
    optimize: str = "time"
    traffic: str | None = None


class MissionLabIn(BaseModel):
    lat: float
    lng: float
    type: str = "heart_attack"
    optimize: str = "time"
    traffic: str | None = None


@router.post("/mission")
def lab_mission(body: MissionLabIn):
    """Whole emergency in the Lab: agents pick the ambulance base and hospital (nothing is reserved),
    then BFS / UCS / A* / Greedy are compared on BOTH legs: base -> accident and accident -> hospital."""
    from ..agents.dispatch import DispatchAgent
    from ..agents.hospital import HospitalAgent
    from ..agents.triage import TriageAgent

    session = dbm.session()
    if session is None:
        raise HTTPException(503, dbm.db_error)
    try:
        hospitals = state.coordinator.hospitals_state(session)
    finally:
        session.close()
    trace = Trace()
    level = resolve_level(body.traffic)
    decision = TriageAgent(trace, state.model).run(body.type, "", [])
    r = RoutingAgent(trace, state.G, level, body.optimize)
    try:
        acc = r.snap(body.lat, body.lng, "accident location")
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    hosp = HospitalAgent(trace).choose(decision, acc, [dict(h) for h in hospitals], r)
    disp = DispatchAgent(trace).choose(decision, acc, [dict(h) for h in hospitals], r)
    if disp is None:
        raise HTTPException(409, "No free ambulance right now")
    base = disp["base"]
    dest = next(h for h in hospitals if h["id"] == hosp["chosen"]["hospital_id"])
    legs = {"to_scene": r.compare(base["snap"], acc, record=True, sample=3000),
            "to_hospital": r.compare(acc, dest["snap"], record=True, sample=3000)}
    totals = []
    for i, a in enumerate(legs["to_scene"]):
        b = legs["to_hospital"][i]
        totals.append({"algorithm": a["algorithm"], "short": a["short"],
                       "to_scene_s": a.get("duration_s"), "to_hospital_s": b.get("duration_s"),
                       "total_s": (a.get("duration_s") or 0) + (b.get("duration_s") or 0),
                       "distance_m": (a.get("distance_m") or 0) + (b.get("distance_m") or 0),
                       "nodes": a["nodes_expanded"] + b["nodes_expanded"],
                       "runtime_ms": round(a["runtime_ms"] + b["runtime_ms"], 1),
                       "optimal": bool(a.get("is_optimal") and b.get("is_optimal"))})
    return {"emergency": {"type": decision["type"], "label": decision["label"], "priority": decision["priority"],
                          "lat": body.lat, "lng": body.lng, "road_point": [acc.lon, acc.lat]},
            "base": {k: base[k] for k in ("id", "name", "short_name", "lat", "lng")},
            "hospital": {k: dest[k] for k in ("id", "name", "short_name", "lat", "lng")},
            "hospital_reason": hosp["chosen"]["reasons"], "used_algorithm": "astar",
            "traffic": level, "optimize": r.optimize, "legs": legs, "totals": totals, "trace": trace.entries}


@router.post("/search")
def lab_search(body: LabIn):
    algs = [a for a in body.algorithms if a in ("bfs", "ucs", "astar", "greedy")] or ["astar"]
    level = resolve_level(body.traffic)
    r = RoutingAgent(Trace(), state.G, level, body.optimize)
    try:
        a = r.snap(body.start.lat, body.start.lng, "start", log=False)
        b = r.snap(body.goal.lat, body.goal.lng, "goal", log=False)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    results = r.compare(a, b, algs, record=True)
    session = dbm.session()
    if session is not None:
        try:
            for it in results:
                session.add(AlgorithmRun(dispatch_id=None, leg="lab", algorithm=it["algorithm"], cost=it.get("cost"),
                                         distance_m=it.get("distance_m"), duration_s=it.get("duration_s"),
                                         nodes_expanded=it["nodes_expanded"], nodes_generated=it["nodes_generated"],
                                         max_frontier=it["max_frontier"], runtime_ms=it["runtime_ms"],
                                         path_edges=it["path_edges"], is_optimal=it.get("is_optimal")))
            session.commit()
        finally:
            session.close()
    return {"start": [a.lon, a.lat], "goal": [b.lon, b.lat], "optimize": r.optimize, "traffic": level,
            "straight_line_m": round(((state.G.xy(a.lat, a.lon)[0] - state.G.xy(b.lat, b.lon)[0]) ** 2 +
                                      (state.G.xy(a.lat, a.lon)[1] - state.G.xy(b.lat, b.lon)[1]) ** 2) ** 0.5, 1),
            "results": results}
