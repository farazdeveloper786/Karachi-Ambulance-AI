"""Coordinator - runs the multi-agent pipeline and persists everything to PostgreSQL.

    report -> Triage Agent -> Routing Agent (snap) -> Hospital Agent -> Dispatch Agent
           -> Fleet Agent (reserve) -> Routing Agent (A* routes) -> database -> mission
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import selectinload

from ..knowledge import EMERGENCY_TYPES, FLAG_LABELS
from ..models import AgentLog, Ambulance, Dispatch, Emergency, Hospital
from ..routing.traffic import resolve_level
from .base import Agent, Trace
from .dispatch import DispatchAgent
from .fleet import FleetAgent
from .hospital import HospitalAgent
from .routing_agent import RoutingAgent
from .triage import TriageAgent

ACTIVE = ("dispatched", "on_scene", "transporting")


class CoordinatorAgent(Agent):
    name = "Coordinator"
    agent_type = "Multi-agent orchestrator"
    icon = "topology-star-3"
    color = "#64748b"


class Coordinator:
    def __init__(self, G, model, places):
        self.G = G
        self.model = model
        self.places = places
        self._snaps: dict[tuple, object] = {}

    # ----------------------------------------------------------------- helpers
    def hospital_snap(self, h: Hospital):
        key = (h.id, round(h.lat, 6), round(h.lng, 6))
        sn = self._snaps.get(key)
        if sn is None:
            sn = self.G.snap(h.lat, h.lng)
            self._snaps[key] = sn
        return sn

    def hospitals_state(self, db) -> list[dict]:
        rows = db.execute(
            select(Hospital, func.count(Ambulance.id),
                   func.count(Ambulance.id).filter(Ambulance.status == "available"),
                   func.count(Ambulance.id).filter(Ambulance.status == "available", Ambulance.unit_type == "ALS"))
            .outerjoin(Ambulance, Ambulance.hospital_id == Hospital.id)
            .where(Hospital.is_active.is_(True)).group_by(Hospital.id).order_by(Hospital.id)
        ).all()
        out = []
        for h, total, avail, als in rows:
            out.append({"id": h.id, "key": h.key, "name": h.name, "short_name": h.short_name, "area": h.area,
                        "category": h.category, "lat": h.lat, "lng": h.lng, "centres": list(h.centres or []),
                        "departments": list(h.departments or []), "general_er": h.general_er,
                        "total": int(total), "available": int(avail), "als_available": int(als),
                        "snap": self.hospital_snap(h)})
        return out

    @staticmethod
    def save_trace(db, emergency_id: int, trace: Trace):
        start = db.scalar(select(func.coalesce(func.max(AgentLog.seq), 0)).where(AgentLog.emergency_id == emergency_id))
        for i, en in enumerate(trace.entries, start=start + 1):
            db.add(AgentLog(emergency_id=emergency_id, seq=i, agent=en["agent"], agent_type=en["agent_type"],
                            step=en["step"], message=en["message"], data=en.get("data")))

    def location_name(self, router: RoutingAgent, sn) -> tuple[str, str]:
        road = router.road_name(sn)
        area = self.places.area_name(sn.query_lat, sn.query_lon)
        return (f"{road}, {area}" if road else area), road

    # ------------------------------------------------------------ new report
    def new_emergency(self, db, lat: float, lng: float, etype: str | None, description: str, flags: list[str],
                      algorithm: str = "astar", optimize: str = "time", traffic: str | None = None) -> dict:
        trace = Trace()
        level = resolve_level(traffic)
        coord = CoordinatorAgent(trace)
        coord.perceive(f"New emergency at ({lat:.5f}, {lng:.5f}). Traffic model: {level}.")
        decision = TriageAgent(trace, self.model).run(etype, description, flags)
        router = RoutingAgent(trace, self.G, level, optimize)
        acc = router.snap(lat, lng, "accident location")
        area, road = self.location_name(router, acc)
        e = Emergency(lat=lat, lng=lng, area_name=area[:200], road_name=(road or None), emergency_type=decision["type"],
                      priority=decision["priority"], description=description or None, flags=decision["flags"],
                      ai_type=(decision["ai"] or {}).get("type"), ai_confidence=(decision["ai"] or {}).get("confidence"),
                      status="queued")
        db.add(e)
        db.flush()
        result = self._dispatch(db, e, decision, router, trace, acc, algorithm)
        self.save_trace(db, e.id, trace)
        db.commit()
        result.update({"emergency_id": e.id, "triage": decision, "trace": trace.entries, "area": area})
        return result

    def _dispatch(self, db, e: Emergency, decision: dict, router: RoutingAgent, trace: Trace, acc, algorithm: str) -> dict:
        hospitals = self.hospitals_state(db)
        hosp = HospitalAgent(trace).choose(decision, acc, hospitals, router)
        disp = DispatchAgent(trace).choose(decision, acc, hospitals, router)
        if disp is None:
            e.status = "queued"
            return {"queued": True, "hospital": hosp, "mission": None}
        fleet = FleetAgent(trace)
        amb = fleet.reserve(db, disp["base"]["id"], disp["unit"])
        if amb is None:
            e.status = "queued"
            return {"queued": True, "hospital": hosp, "mission": None}
        dest = next(h for h in hospitals if h["id"] == hosp["chosen"]["hospital_id"])
        base = disp["base"]
        leg1 = router.plan(base["snap"], acc, algorithm, dest_label="the patient", leg_name="route to the patient", record=True)
        leg2 = router.plan(acc, dest["snap"], algorithm, dest_label=dest["short_name"], leg_name=f"route to {dest['short_name']}", record=True)
        # exploration data is only for the live animation - not stored in the database
        search = {name: {"algorithm": algorithm, "explored": leg.pop("explored"), "total": leg.pop("explored_total"),
                         "runtime_ms": leg["runtime_ms"], "nodes_generated": leg["nodes_generated"],
                         "max_frontier": leg["max_frontier"], "distance_m": leg["distance_m"], "duration_s": leg["duration_s"]}
                  for name, leg in (("to_scene", leg1), ("to_hospital", leg2))}
        d = Dispatch(emergency_id=e.id, ambulance_id=amb.id, base_hospital_id=base["id"], destination_hospital_id=dest["id"],
                     algorithm=algorithm, optimize=router.optimize, traffic_level=router.level,
                     distance_to_scene_m=leg1["distance_m"], eta_to_scene_s=leg1["duration_s"],
                     distance_to_hospital_m=leg2["distance_m"], eta_to_hospital_s=leg2["duration_s"],
                     nodes_explored=leg1["nodes_expanded"] + leg2["nodes_expanded"],
                     route_to_scene=leg1, route_to_hospital=leg2, hospital_ranking=hosp["ranking"], status="dispatched")
        db.add(d)
        e.status = "dispatched"
        db.flush()
        total = (leg1["duration_s"] + leg2["duration_s"]) / 60
        CoordinatorAgent(trace).act(f"Mission #{d.id} started: {amb.code} -> patient ({leg1['duration_s'] / 60:.1f} min) "
                                    f"-> {dest['short_name']} ({leg2['duration_s'] / 60:.1f} min). Total {total:.1f} min.")
        db.refresh(d)
        return {"queued": False, "hospital": hosp, "dispatch": {"alternatives": disp["alternatives"], "unit": disp["unit"]},
                "mission": self.mission_payload(d), "search": search}

    # ------------------------------------------------------------- missions
    @staticmethod
    def hospital_brief(h: Hospital | None) -> dict | None:
        if h is None:
            return None
        return {"id": h.id, "name": h.name, "short_name": h.short_name, "area": h.area, "lat": h.lat, "lng": h.lng,
                "centres": list(h.centres or []), "departments": list(h.departments or [])}

    def mission_payload(self, d: Dispatch, with_routes: bool = True) -> dict:
        e = d.emergency
        t = EMERGENCY_TYPES.get(e.emergency_type, EMERGENCY_TYPES["general"])
        out = {
            "dispatch_id": d.id, "emergency_id": e.id, "status": d.status,
            "emergency": {"type": e.emergency_type, "label": t["label"], "color": t["color"], "icon": t["icon"],
                          "priority": e.priority, "lat": e.lat, "lng": e.lng, "area": e.area_name, "road": e.road_name,
                          "flags": [FLAG_LABELS.get(f, f) for f in (e.flags or [])], "golden_min": t["golden_min"],
                          "reported_at": e.reported_at.isoformat() if e.reported_at else None,
                          "description": e.description},
            "ambulance": {"id": d.ambulance.id, "code": d.ambulance.code, "unit_type": d.ambulance.unit_type} if d.ambulance else None,
            "base": self.hospital_brief(d.base_hospital), "destination": self.hospital_brief(d.destination_hospital),
            "algorithm": d.algorithm, "optimize": d.optimize, "traffic_level": d.traffic_level,
            "eta_to_scene_s": d.eta_to_scene_s, "eta_to_hospital_s": d.eta_to_hospital_s,
            "distance_to_scene_m": d.distance_to_scene_m, "distance_to_hospital_m": d.distance_to_hospital_m,
            "sim": {"phase": d.sim_phase, "progress_s": d.sim_progress_s}, "reroute_count": d.reroute_count,
            "dispatched_at": d.dispatched_at.isoformat() if d.dispatched_at else None,
        }
        if with_routes:
            out["legs"] = [d.route_to_scene, d.route_to_hospital]
            out["hospital_ranking"] = d.hospital_ranking
        return out

    def active_dispatches(self, db) -> list[Dispatch]:
        return list(db.execute(
            select(Dispatch).where(Dispatch.status.in_(ACTIVE))
            .options(selectinload(Dispatch.emergency), selectinload(Dispatch.ambulance),
                     selectinload(Dispatch.base_hospital), selectinload(Dispatch.destination_hospital))
            .order_by(Dispatch.id)).scalars())

    def update_status(self, db, d: Dispatch, status: str, sim_seconds: float | None) -> dict:
        trace = Trace()
        fleet = FleetAgent(trace)
        changed = fleet.transition(db, d, status, sim_seconds)
        new_missions = []
        if changed:
            label = {"on_scene": "reached the patient", "transporting": "is taking the patient to hospital",
                     "completed": f"delivered the patient to {d.destination_hospital.short_name if d.destination_hospital else 'hospital'}",
                     "cancelled": "mission cancelled"}[status]
            fleet.perceive(f"{d.ambulance.code if d.ambulance else 'Ambulance'} {label}"
                           + (f" after {sim_seconds / 60:.1f} min." if sim_seconds else "."))
            self.save_trace(db, d.emergency_id, trace)
            db.flush()
            if status in ("completed", "cancelled"):
                new_missions = self.serve_queue(db)
        db.commit()
        return {"changed": changed, "status": d.status, "new_missions": new_missions}

    def serve_queue(self, db, limit: int = 3) -> list[dict]:
        """Fleet Agent reaction: an ambulance became free -> dispatch queued emergencies."""
        out = []
        queued = list(db.execute(select(Emergency).where(Emergency.status == "queued")
                                 .order_by(Emergency.priority, Emergency.reported_at).limit(limit)).scalars())
        for e in queued:
            trace = Trace()
            FleetAgent(trace).perceive(f"An ambulance is free - serving queued emergency #{e.id} ({e.emergency_type}).")
            decision = TriageAgent(trace, self.model).run(e.emergency_type, e.description or "", list(e.flags or []))
            router = RoutingAgent(trace, self.G, resolve_level(None), "time")
            acc = router.snap(e.lat, e.lng, "accident location", log=False)
            res = self._dispatch(db, e, decision, router, trace, acc, "astar")
            self.save_trace(db, e.id, trace)
            db.flush()
            if res.get("mission"):
                out.append(res["mission"])
            else:
                break
        return out

    def release_stale(self, db, hours: float) -> int:
        """Safety net: missions left running (browser closed) are completed automatically."""
        limit = datetime.now(timezone.utc) - timedelta(hours=hours)
        stale = list(db.execute(select(Dispatch).where(Dispatch.status.in_(ACTIVE), Dispatch.dispatched_at < limit)).scalars())
        for d in stale:
            for st in ("on_scene", "transporting", "completed"):
                FleetAgent(Trace()).transition(db, d, st, None)
        if stale:
            db.commit()
        return len(stale)
