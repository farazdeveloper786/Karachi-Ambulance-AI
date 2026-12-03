"""Meta data, hospitals, place search, live triage."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session

from .. import db as dbm
from ..agents.nlp import detect_flags
from ..agents.triage import TriageAgent
from ..agents.base import Trace
from ..knowledge import EMERGENCY_NUMBERS, EMERGENCY_TYPES, FLAG_LABELS, PRIORITY_LABEL, SPECIALTIES, public_types
from ..places import nominatim
from ..routing.search import ALGORITHMS
from ..routing.traffic import traffic_status
from .state import state

router = APIRouter(prefix="/api", tags=["core"])


@router.get("/health")
def health():
    ok = dbm.SessionLocal is not None or dbm.init_engine()
    return {"ok": state.ready, "graph": state.G is not None, "db": ok, "db_error": None if ok else dbm.db_error,
            "error": state.error}


@router.get("/meta")
def meta():
    ok = dbm.SessionLocal is not None or dbm.init_engine()
    m = state.model
    return {
        "types": public_types(), "specialties": SPECIALTIES, "flags": FLAG_LABELS, "priorities": PRIORITY_LABEL,
        "algorithms": ALGORITHMS, "traffic": traffic_status(), "graph": state.G.stats() if state.G else None,
        "emergency_numbers": EMERGENCY_NUMBERS,
        "triage_model": {"name": "Multinomial Naive Bayes (from scratch)", "accuracy": round(m.accuracy, 3),
                         "train_samples": m.n_train, "test_samples": m.n_test, "vocabulary": len(m.vocab)} if m else None,
        "db": {"ok": ok, "error": None if ok else dbm.db_error},
    }


@router.get("/traffic")
def traffic(level: str | None = None):
    return traffic_status(level)


@router.get("/hospitals")
def hospitals(db: Session = Depends(dbm.get_db)):
    rows = state.coordinator.hospitals_state(db)
    out = []
    for h in rows:
        h = dict(h)
        sn = h.pop("snap")
        h["road_point"] = [round(sn.lon, 6), round(sn.lat, 6)] if sn else None
        h["centre_labels"] = [SPECIALTIES.get(s, s) for s in h["centres"]]
        h["department_labels"] = [SPECIALTIES.get(s, s) for s in h["departments"]]
        out.append(h)
    return out


@router.get("/guide")
def disease_guide(db: Session = Depends(dbm.get_db)):
    """Disease -> specialist hospitals of Karachi (what the Hospital Agent knows)."""
    hs = state.coordinator.hospitals_state(db)
    out = []
    for key, t in EMERGENCY_TYPES.items():
        spec = t["specialty"]
        centres = [h for h in hs if spec in h["centres"]]
        depts = [h for h in hs if spec in h["departments"]]
        if spec == "emergency":
            depts = [h for h in hs if h["general_er"]]
        out.append({"key": key, "label": t["label"], "icon": t["icon"], "color": t["color"], "specialty": spec,
                     "specialty_label": SPECIALTIES[spec], "priority": t["priority"], "golden_min": t["golden_min"],
                     "why": t["why"], "first_aid": t["first_aid"],
                     "centres": [{"id": h["id"], "short_name": h["short_name"], "name": h["name"], "area": h["area"]} for h in centres],
                     "departments": [{"id": h["id"], "short_name": h["short_name"], "area": h["area"]} for h in depts]})
    return out


@router.get("/places/search")
def place_search(q: str = Query(..., min_length=2, max_length=80)):
    res = state.places.search(q)
    if len(res) < 3 and len(q) >= 4:
        known = {r["name"].lower() for r in res}
        res += [r for r in nominatim(q + " Karachi") if r["name"].lower() not in known][: 6 - len(res)]
    return res


@router.get("/places/reverse")
def place_reverse(lat: float, lng: float):
    sn = state.G.snap(lat, lng)
    if sn is None:
        return {"area": state.places.area_name(lat, lng), "road": None, "snap_m": None}
    e = state.G.seg_fwd[sn.seg] if state.G.seg_fwd[sn.seg] >= 0 else state.G.seg_bwd[sn.seg]
    return {"area": state.places.area_name(lat, lng), "road": state.G.edge_name_str(e) or None,
            "snap_m": round(sn.dist, 1), "point": [round(sn.lon, 6), round(sn.lat, 6)],
            "inside": state.G.bounds[0] <= lng <= state.G.bounds[2] and state.G.bounds[1] <= lat <= state.G.bounds[3]}


class TriageIn(BaseModel):
    text: str = ""
    type: str | None = None


@router.post("/triage")
def triage(body: TriageIn):
    agent = TriageAgent(Trace(), state.model)
    ai = agent.classify(body.text)
    return {"ai": ai, "flags": detect_flags(body.text),
            "suggestion": EMERGENCY_TYPES[ai["type"]]["label"] if ai and ai["confidence"] >= 0.35 else None}
