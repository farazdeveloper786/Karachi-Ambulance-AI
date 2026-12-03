"""Fleet Agent - model-based reflex agent.

Keeps an internal model (state) of every ambulance and mission and reacts to
events: dispatch -> on scene -> transporting -> completed. On completion it frees
the ambulance and immediately serves the oldest queued emergency.
"""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import select

from ..models import Ambulance, Dispatch
from .base import Agent

NEXT = {"dispatched": {"on_scene", "cancelled"}, "on_scene": {"transporting", "cancelled"},
        "transporting": {"completed", "cancelled"}}


class FleetAgent(Agent):
    name = "Fleet Agent"
    agent_type = "Model-based reflex agent"
    icon = "steering-wheel"
    color = "#8b5cf6"

    def reserve(self, db, hospital_id: int, unit: str) -> Ambulance | None:
        """Lock one free ambulance of the wanted type (row lock prevents double dispatch)."""
        for want in ([unit, "BLS" if unit == "ALS" else "ALS"]):
            amb = db.execute(
                select(Ambulance).where(Ambulance.hospital_id == hospital_id, Ambulance.status == "available",
                                        Ambulance.unit_type == want)
                .order_by(Ambulance.id).limit(1).with_for_update(skip_locked=True)
            ).scalar_one_or_none()
            if amb:
                amb.status = "dispatched"
                amb.updated_at = datetime.now(timezone.utc)
                self.act(f"{amb.code} ({amb.unit_type}) marked BUSY - hospital availability updated.")
                return amb
        return None

    def transition(self, db, d: Dispatch, new_status: str, sim_seconds: float | None = None) -> bool:
        if new_status not in NEXT.get(d.status, set()):
            return False
        now = datetime.now(timezone.utc)
        d.status = new_status
        e = d.emergency
        if new_status == "on_scene":
            d.arrived_scene_at = now
            d.actual_to_scene_s = sim_seconds if sim_seconds is not None else d.eta_to_scene_s
            d.sim_phase, d.sim_progress_s = 1, 0
            e.status = "on_scene"
        elif new_status == "transporting":
            e.status = "transporting"
            d.sim_phase, d.sim_progress_s = 1, 0
        elif new_status in ("completed", "cancelled"):
            if new_status == "completed":
                d.arrived_hospital_at = now
                d.actual_to_hospital_s = sim_seconds if sim_seconds is not None else d.eta_to_hospital_s
            d.completed_at = now
            e.status = new_status
            e.completed_at = now
            d.sim_phase = 2
        if d.ambulance:
            d.ambulance.status = {"on_scene": "on_scene", "transporting": "transporting"}.get(new_status, "available")
            d.ambulance.updated_at = now
            if d.ambulance.status == "available":
                self.act(f"{d.ambulance.code} is FREE again at its base.")
        return True
