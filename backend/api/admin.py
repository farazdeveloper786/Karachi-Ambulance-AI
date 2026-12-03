"""Login and admin control room (users, hospitals, fleet, reset, demo data)."""
from __future__ import annotations

import random
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session, selectinload

from .. import db as dbm
from ..agents.base import Trace
from ..agents.hospital import HospitalAgent
from ..agents.routing_agent import RoutingAgent
from ..agents.triage import TriageAgent
from ..knowledge import EMERGENCY_TYPES, SPECIALTIES
from ..models import Ambulance, Dispatch, Emergency, Hospital, RoadBlock, User
from ..routing.traffic import level_for_hour
from ..security import create_token, current_user, hash_password, require_admin, verify_password
from .state import state

router = APIRouter(prefix="/api", tags=["admin"])


class LoginIn(BaseModel):
    username: str
    password: str


@router.post("/auth/login")
def login(body: LoginIn, db: Session = Depends(dbm.get_db)):
    u = db.execute(select(User).where(User.username == body.username.strip())).scalar_one_or_none()
    if not u or not verify_password(body.password, u.password_hash):
        raise HTTPException(401, "Wrong username or password")
    return {"token": create_token(u.id, u.username, u.role),
            "user": {"id": u.id, "username": u.username, "full_name": u.full_name, "role": u.role}}


@router.get("/auth/me")
def me(user: dict = Depends(current_user)):
    return user


# ------------------------------------------------------------------- users
class UserIn(BaseModel):
    username: str = Field(..., min_length=3, max_length=50)
    full_name: str = ""
    password: str = Field(..., min_length=6)
    role: str = "operator"


@router.get("/admin/users")
def users(_: dict = Depends(require_admin), db: Session = Depends(dbm.get_db)):
    return [{"id": u.id, "username": u.username, "full_name": u.full_name, "role": u.role,
             "created_at": u.created_at.isoformat() if u.created_at else None}
            for u in db.execute(select(User).order_by(User.id)).scalars()]


@router.post("/admin/users")
def add_user(body: UserIn, _: dict = Depends(require_admin), db: Session = Depends(dbm.get_db)):
    if body.role not in ("admin", "operator"):
        raise HTTPException(400, "Role must be admin or operator")
    if db.scalar(select(User.id).where(User.username == body.username)):
        raise HTTPException(400, "Username already exists")
    u = User(username=body.username, full_name=body.full_name, password_hash=hash_password(body.password), role=body.role)
    db.add(u)
    db.commit()
    return {"id": u.id}


# --------------------------------------------------------------- hospitals
@router.get("/admin/hospitals")
def admin_hospitals(_: dict = Depends(require_admin), db: Session = Depends(dbm.get_db)):
    hs = db.execute(select(Hospital).options(selectinload(Hospital.ambulances)).order_by(Hospital.name)).scalars()
    return [{"id": h.id, "name": h.name, "short_name": h.short_name, "area": h.area, "category": h.category,
             "lat": h.lat, "lng": h.lng, "centres": h.centres, "departments": h.departments,
             "general_er": h.general_er, "is_active": h.is_active,
             "ambulances": [{"id": a.id, "code": a.code, "unit_type": a.unit_type, "status": a.status} for a in h.ambulances]}
            for h in hs]


class HospitalPatch(BaseModel):
    general_er: bool | None = None
    is_active: bool | None = None
    centres: list[str] | None = None
    departments: list[str] | None = None


@router.patch("/admin/hospitals/{hospital_id}")
def patch_hospital(hospital_id: int, body: HospitalPatch, _: dict = Depends(require_admin), db: Session = Depends(dbm.get_db)):
    h = db.get(Hospital, hospital_id)
    if not h:
        raise HTTPException(404, "Hospital not found")
    for field in ("centres", "departments"):
        val = getattr(body, field)
        if val is not None:
            bad = [s for s in val if s not in SPECIALTIES]
            if bad:
                raise HTTPException(400, f"Unknown specialty: {bad[0]}")
            setattr(h, field, val)
    if body.general_er is not None:
        h.general_er = body.general_er
    if body.is_active is not None:
        h.is_active = body.is_active
    db.commit()
    return {"ok": True}


class AmbulanceIn(BaseModel):
    unit_type: str = "BLS"


@router.post("/admin/hospitals/{hospital_id}/ambulances")
def add_ambulance(hospital_id: int, body: AmbulanceIn, _: dict = Depends(require_admin), db: Session = Depends(dbm.get_db)):
    h = db.get(Hospital, hospital_id)
    if not h or body.unit_type not in ("ALS", "BLS"):
        raise HTTPException(400, "Invalid hospital or unit type")
    n = (db.scalar(select(func.max(Ambulance.id))) or 0) + 1
    a = Ambulance(code=f"KHI-{n:03d}", hospital_id=h.id, unit_type=body.unit_type, status="available")
    db.add(a)
    db.commit()
    serve = state.coordinator.serve_queue(db)
    db.commit()
    return {"id": a.id, "code": a.code, "new_missions": serve}


class AmbulancePatch(BaseModel):
    status: str


@router.patch("/admin/ambulances/{ambulance_id}")
def patch_ambulance(ambulance_id: int, body: AmbulancePatch, _: dict = Depends(require_admin), db: Session = Depends(dbm.get_db)):
    a = db.get(Ambulance, ambulance_id)
    if not a:
        raise HTTPException(404, "Ambulance not found")
    if body.status not in ("available", "maintenance"):
        raise HTTPException(400, "Status can be set to available or maintenance")
    if a.status not in ("available", "maintenance"):
        raise HTTPException(409, "Ambulance is on a mission")
    a.status = body.status
    a.updated_at = datetime.now(timezone.utc)
    db.commit()
    if body.status == "available":
        state.coordinator.serve_queue(db)
        db.commit()
    return {"ok": True}


@router.delete("/admin/ambulances/{ambulance_id}")
def delete_ambulance(ambulance_id: int, _: dict = Depends(require_admin), db: Session = Depends(dbm.get_db)):
    a = db.get(Ambulance, ambulance_id)
    if not a:
        raise HTTPException(404, "Ambulance not found")
    if a.status not in ("available", "maintenance"):
        raise HTTPException(409, "Ambulance is on a mission")
    db.delete(a)
    db.commit()
    return {"ok": True}


# ------------------------------------------------------------ maintenance
@router.post("/admin/reset")
def reset(_: dict = Depends(require_admin), db: Session = Depends(dbm.get_db)):
    db.execute(delete(Emergency))
    db.execute(update(Ambulance).where(Ambulance.status != "maintenance").values(status="available"))
    db.execute(update(RoadBlock).values(active=False))
    db.commit()
    state.G.blocked = set()
    return {"ok": True}


class SimIn(BaseModel):
    count: int = Field(20, ge=1, le=40)
    days: int = Field(30, ge=1, le=120)


@router.post("/admin/simulate")
def simulate(body: SimIn, _: dict = Depends(require_admin), db: Session = Depends(dbm.get_db)):
    """Create realistic past incidents (computed with the real agents and A* routes) for history & analytics."""
    rnd = random.Random()
    areas = [p for p in state.places.items if p["kind"] in ("Area", "Neighbourhood", "Housing area", "Block")]
    weights = {"road_accident": 22, "heart_attack": 14, "general": 12, "pregnancy": 10, "child": 8, "breathing": 6,
               "stroke": 6, "fracture": 6, "burns": 4, "gunshot": 4, "heat_stroke": 3, "poisoning": 3, "dog_bite": 3,
               "kidney": 2, "seizure": 3, "mental_health": 1}
    keys, wts = zip(*weights.items())
    hospitals = state.coordinator.hospitals_state(db)
    made = 0
    for _ in range(body.count):
        p = rnd.choice(areas)
        lat, lng = p["lat"] + rnd.uniform(-0.004, 0.004), p["lng"] + rnd.uniform(-0.004, 0.004)
        when = datetime.now(timezone.utc) - timedelta(days=rnd.uniform(0, body.days), hours=rnd.uniform(0, 24))
        level = level_for_hour((when + timedelta(hours=5)).hour)
        etype = rnd.choices(keys, wts)[0]
        trace = Trace()
        try:
            decision = TriageAgent(trace, state.model).run(etype, "", [])
            r = RoutingAgent(trace, state.G, level, "time")
            acc = r.snap(lat, lng, "accident", log=False)
            hosp = HospitalAgent(trace).choose(decision, acc, [dict(h) for h in hospitals], r)
            dest = next(h for h in hospitals if h["id"] == hosp["chosen"]["hospital_id"])
            base = min((h for h in hospitals if h["total"] > 0),
                       key=lambda h: (h["lat"] - lat) ** 2 + (h["lng"] - lng) ** 2)
            leg1 = r.plan(base["snap"], acc, "astar", dest_label="the patient", log=False)
            leg2 = r.plan(acc, dest["snap"], "astar", dest_label=dest["short_name"], log=False)
        except Exception:
            continue
        area = f"{r.road_name(acc)}, {state.places.area_name(lat, lng)}" if r.road_name(acc) else state.places.area_name(lat, lng)
        e = Emergency(lat=lat, lng=lng, area_name=area[:200], road_name=r.road_name(acc) or None, emergency_type=etype,
                      priority=decision["priority"], flags=[], status="completed", reported_at=when,
                      completed_at=when + timedelta(seconds=leg1["duration_s"] + leg2["duration_s"] + 300))
        db.add(e)
        db.flush()
        amb = db.execute(select(Ambulance).where(Ambulance.hospital_id == base["id"]).limit(1)).scalar_one_or_none()
        db.add(Dispatch(emergency_id=e.id, ambulance_id=amb.id if amb else None, base_hospital_id=base["id"],
                        destination_hospital_id=dest["id"], algorithm="astar", optimize="time", traffic_level=level,
                        distance_to_scene_m=leg1["distance_m"], eta_to_scene_s=leg1["duration_s"],
                        distance_to_hospital_m=leg2["distance_m"], eta_to_hospital_s=leg2["duration_s"],
                        nodes_explored=leg1["nodes_expanded"] + leg2["nodes_expanded"], route_to_scene=leg1,
                        route_to_hospital=leg2, hospital_ranking=hosp["ranking"], status="completed", sim_phase=2,
                        actual_to_scene_s=leg1["duration_s"], actual_to_hospital_s=leg2["duration_s"],
                        dispatched_at=when, arrived_scene_at=when + timedelta(seconds=leg1["duration_s"]),
                        arrived_hospital_at=when + timedelta(seconds=leg1["duration_s"] + leg2["duration_s"] + 240),
                        completed_at=when + timedelta(seconds=leg1["duration_s"] + leg2["duration_s"] + 300)))
        state.coordinator.save_trace(db, e.id, trace)
        made += 1
    db.commit()
    return {"created": made}
