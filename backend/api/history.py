"""History of emergencies (filters, search, CSV export) and dashboard statistics."""
from __future__ import annotations

import csv
import io
import math
from datetime import date, datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from sqlalchemy import Integer, String, and_, cast, func, or_, select
from sqlalchemy.orm import Session, aliased, selectinload

from .. import db as dbm
from ..knowledge import EMERGENCY_TYPES, FLAG_LABELS, PRIORITY_LABEL
from ..models import AgentLog, AlgorithmRun, Ambulance, Dispatch, Emergency, Hospital
from ..routing.traffic import KARACHI_TZ
from .state import state

router = APIRouter(prefix="/api", tags=["history"])


def _row(e: Emergency) -> dict:
    d = e.dispatches[-1] if e.dispatches else None
    t = EMERGENCY_TYPES.get(e.emergency_type, EMERGENCY_TYPES["general"])
    resp = (d.actual_to_scene_s or d.eta_to_scene_s) if d else None
    total = None
    if d:
        total = (d.actual_to_scene_s or d.eta_to_scene_s or 0) + (d.actual_to_hospital_s or d.eta_to_hospital_s or 0)
    return {
        "id": e.id, "reported_at": e.reported_at.isoformat() if e.reported_at else None,
        "area": e.area_name, "lat": e.lat, "lng": e.lng, "type": e.emergency_type, "label": t["label"],
        "color": t["color"], "icon": t["icon"], "priority": e.priority, "priority_label": PRIORITY_LABEL.get(e.priority),
        "status": e.status, "description": e.description, "flags": [FLAG_LABELS.get(f, f) for f in (e.flags or [])],
        "ai_type": e.ai_type, "ai_confidence": e.ai_confidence,
        "dispatch_id": d.id if d else None,
        "ambulance": d.ambulance.code if d and d.ambulance else None,
        "unit_type": d.ambulance.unit_type if d and d.ambulance else None,
        "base": d.base_hospital.short_name if d and d.base_hospital else None,
        "hospital": d.destination_hospital.short_name if d and d.destination_hospital else None,
        "hospital_id": d.destination_hospital_id if d else None,
        "algorithm": d.algorithm if d else None, "response_s": resp, "total_s": total,
        "distance_km": round(((d.distance_to_scene_m or 0) + (d.distance_to_hospital_m or 0)) / 1000, 2) if d else None,
        "reroutes": d.reroute_count if d else 0,
    }


def _query(q, etype, status, priority, hospital_id, date_from, date_to):
    stmt = select(Emergency).options(selectinload(Emergency.dispatches).selectinload(Dispatch.ambulance),
                                     selectinload(Emergency.dispatches).selectinload(Dispatch.base_hospital),
                                     selectinload(Emergency.dispatches).selectinload(Dispatch.destination_hospital))
    conds = []
    if etype:
        conds.append(Emergency.emergency_type == etype)
    if status:
        conds.append(Emergency.status == status)
    if priority:
        conds.append(Emergency.priority == priority)
    if hospital_id:
        conds.append(Emergency.dispatches.any(Dispatch.destination_hospital_id == hospital_id))
    if date_from:
        conds.append(Emergency.reported_at >= datetime.combine(date_from, datetime.min.time(), KARACHI_TZ))
    if date_to:
        conds.append(Emergency.reported_at < datetime.combine(date_to + timedelta(days=1), datetime.min.time(), KARACHI_TZ))
    if q:
        like = f"%{q.strip()}%"
        hosp = aliased(Hospital)
        amb = aliased(Ambulance)
        conds.append(or_(
            Emergency.area_name.ilike(like), Emergency.description.ilike(like), Emergency.emergency_type.ilike(like),
            cast(Emergency.id, String) == q.strip().lstrip("#"),
            Emergency.dispatches.any(Dispatch.destination_hospital.has(or_(Hospital.name.ilike(like), Hospital.short_name.ilike(like)))),
            Emergency.dispatches.any(Dispatch.ambulance.has(Ambulance.code.ilike(like))),
        ))
    if conds:
        stmt = stmt.where(and_(*conds))
    return stmt


@router.get("/emergencies")
def list_emergencies(q: str | None = None, type: str | None = None, status: str | None = None,
                     priority: str | None = None, hospital_id: int | None = None,
                     date_from: date | None = None, date_to: date | None = None,
                     sort: str = "-reported_at", page: int = Query(1, ge=1), page_size: int = Query(15, ge=1, le=100),
                     db: Session = Depends(dbm.get_db)):
    stmt = _query(q, type, status, priority, hospital_id, date_from, date_to)
    total = db.scalar(select(func.count()).select_from(stmt.order_by(None).subquery()))
    col = {"reported_at": Emergency.reported_at, "id": Emergency.id, "priority": Emergency.priority,
           "type": Emergency.emergency_type, "status": Emergency.status}.get(sort.lstrip("-"), Emergency.reported_at)
    stmt = stmt.order_by(col.desc() if sort.startswith("-") else col.asc(), Emergency.id.desc())
    items = db.execute(stmt.offset((page - 1) * page_size).limit(page_size)).scalars().all()
    return {"items": [_row(e) for e in items], "total": total, "page": page,
            "pages": max(1, math.ceil(total / page_size))}


@router.get("/emergencies/export.csv")
def export_csv(q: str | None = None, type: str | None = None, status: str | None = None, priority: str | None = None,
               hospital_id: int | None = None, date_from: date | None = None, date_to: date | None = None,
               db: Session = Depends(dbm.get_db)):
    stmt = _query(q, type, status, priority, hospital_id, date_from, date_to).order_by(Emergency.reported_at.desc())
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["id", "reported_at", "area", "type", "priority", "status", "ambulance", "unit", "base", "hospital",
                "algorithm", "response_min", "total_min", "distance_km", "reroutes", "description"])
    for e in db.execute(stmt).scalars():
        r = _row(e)
        w.writerow([r["id"], r["reported_at"], r["area"], r["label"], r["priority"], r["status"], r["ambulance"],
                    r["unit_type"], r["base"], r["hospital"], r["algorithm"],
                    round(r["response_s"] / 60, 1) if r["response_s"] else "", round(r["total_s"] / 60, 1) if r["total_s"] else "",
                    r["distance_km"], r["reroutes"], (r["description"] or "").replace("\n", " ")])
    buf.seek(0)
    return StreamingResponse(iter([buf.getvalue()]), media_type="text/csv",
                             headers={"Content-Disposition": "attachment; filename=karachi_emergencies.csv"})


@router.get("/emergencies/{emergency_id}")
def emergency_detail(emergency_id: int, db: Session = Depends(dbm.get_db)):
    e = db.execute(_query(None, None, None, None, None, None, None).where(Emergency.id == emergency_id)).scalar_one_or_none()
    if e is None:
        raise HTTPException(404, "Emergency not found")
    out = _row(e)
    d = e.dispatches[-1] if e.dispatches else None
    if d:
        out["mission"] = state.coordinator.mission_payload(d)
        runs = db.execute(select(AlgorithmRun).where(AlgorithmRun.dispatch_id == d.id).order_by(AlgorithmRun.id)).scalars()
        out["algorithm_runs"] = [{"leg": r.leg, "algorithm": r.algorithm, "cost": r.cost, "distance_m": r.distance_m,
                                  "duration_s": r.duration_s, "nodes_expanded": r.nodes_expanded,
                                  "runtime_ms": r.runtime_ms, "is_optimal": r.is_optimal} for r in runs]
    logs = db.execute(select(AgentLog).where(AgentLog.emergency_id == e.id).order_by(AgentLog.seq)).scalars()
    out["agent_logs"] = [{"agent": l.agent, "agent_type": l.agent_type, "step": l.step, "message": l.message,
                          "at": l.created_at.isoformat() if l.created_at else None} for l in logs]
    return out


@router.get("/stats")
def stats(db: Session = Depends(dbm.get_db)):
    now = datetime.now(KARACHI_TZ)
    start_today = datetime.combine(now.date(), datetime.min.time(), KARACHI_TZ)
    total = db.scalar(select(func.count(Emergency.id))) or 0
    today = db.scalar(select(func.count(Emergency.id)).where(Emergency.reported_at >= start_today)) or 0
    by_status = dict(db.execute(select(Emergency.status, func.count()).group_by(Emergency.status)).all())
    amb_total = db.scalar(select(func.count(Ambulance.id))) or 0
    amb_free = db.scalar(select(func.count(Ambulance.id)).where(Ambulance.status == "available")) or 0
    als_free = db.scalar(select(func.count(Ambulance.id)).where(Ambulance.status == "available", Ambulance.unit_type == "ALS")) or 0
    resp = func.coalesce(Dispatch.actual_to_scene_s, Dispatch.eta_to_scene_s)
    tot = resp + func.coalesce(Dispatch.actual_to_hospital_s, Dispatch.eta_to_hospital_s)
    avg_resp, avg_total = db.execute(select(func.avg(resp), func.avg(tot)).where(Dispatch.status != "cancelled")).one()
    by_type = db.execute(select(Emergency.emergency_type, func.count()).group_by(Emergency.emergency_type)
                         .order_by(func.count().desc())).all()
    hour = cast(func.extract("hour", func.timezone("Asia/Karachi", Emergency.reported_at)), Integer)
    by_hour = dict(db.execute(select(hour, func.count()).group_by(hour)).all())
    top = db.execute(select(Hospital.short_name, func.count(Dispatch.id)).join(Dispatch, Dispatch.destination_hospital_id == Hospital.id)
                     .group_by(Hospital.short_name).order_by(func.count(Dispatch.id).desc()).limit(6)).all()
    resp_by_type = db.execute(select(Emergency.emergency_type, func.avg(resp)).join(Dispatch, Dispatch.emergency_id == Emergency.id)
                              .group_by(Emergency.emergency_type)).all()
    heat = db.execute(select(Emergency.lng, Emergency.lat, Emergency.priority).order_by(Emergency.id.desc()).limit(800)).all()
    return {
        "total_emergencies": total, "today": today, "by_status": by_status,
        "active_missions": sum(by_status.get(s, 0) for s in ("dispatched", "on_scene", "transporting")),
        "queued": by_status.get("queued", 0), "completed": by_status.get("completed", 0),
        "ambulances_total": amb_total, "ambulances_available": amb_free, "als_available": als_free,
        "avg_response_s": round(avg_resp, 1) if avg_resp else None, "avg_total_s": round(avg_total, 1) if avg_total else None,
        "by_type": [{"type": t, "label": EMERGENCY_TYPES.get(t, {}).get("label", t),
                     "color": EMERGENCY_TYPES.get(t, {}).get("color", "#888"), "count": c} for t, c in by_type],
        "by_hour": [by_hour.get(h, 0) for h in range(24)],
        "top_hospitals": [{"name": n, "count": c} for n, c in top],
        "response_by_type": [{"type": t, "label": EMERGENCY_TYPES.get(t, {}).get("label", t),
                              "avg_s": round(a, 1) if a else None} for t, a in resp_by_type],
        "heat": [[round(x, 5), round(y, 5), 1.0 if p == "P1" else 0.6] for x, y, p in heat],
    }
