"""Dispatch Agent - goal-based agent.

Goal: get a suitable ambulance to the patient as fast as possible.
It only considers bases that currently have a free ambulance (percept from the
database), measures the real road time from each base to the patient, and
prefers an ALS (advanced life support) unit for critical cases when it is not
much further away.
"""
from __future__ import annotations

from ..places import km
from .base import Agent

ALS_EXTRA_S = 180  # accept up to 3 extra minutes to get an ALS unit for a critical patient


class DispatchAgent(Agent):
    name = "Dispatch Agent"
    agent_type = "Goal-based agent"
    icon = "ambulance"
    color = "#f59e0b"

    def choose(self, decision: dict, acc, hospitals: list[dict], router) -> dict | None:
        free = [h for h in hospitals if h["available"] > 0]
        busy = sum(h["total"] - h["available"] for h in hospitals)
        self.perceive(f"Fleet status: {sum(h['available'] for h in hospitals)} ambulances free, {busy} busy, "
                      f"at {len(free)} bases.")
        if not free:
            self.act("Every ambulance is busy. Emergency added to the queue - it will be dispatched "
                     "automatically when an ambulance becomes free.")
            return None
        for h in free:
            h["km"] = km(acc.query_lat, acc.query_lon, h["lat"], h["lng"])
        cands = sorted(free, key=lambda h: h["km"])[:10]
        times = router.times_to(acc, {h["id"]: h["snap"] for h in cands})
        ranked = sorted([h for h in cands if h["id"] in times], key=lambda h: times[h["id"]])
        if not ranked:
            self.act("No base can reach the patient by road.")
            return None
        fastest = ranked[0]
        choice, unit = fastest, ("ALS" if fastest["als_available"] > 0 else "BLS")
        if decision["unit"] == "ALS" and fastest["als_available"] == 0:
            als = next((h for h in ranked if h["als_available"] > 0), None)
            if als and times[als["id"]] <= times[fastest["id"]] + ALS_EXTRA_S:
                choice, unit = als, "ALS"
                self.think(f"Critical case: {als['short_name']} has an ALS unit only "
                           f"{(times[als['id']] - times[fastest['id']]) / 60:.1f} min further - worth it.")
            else:
                self.think("No ALS unit close enough - sending the fastest basic (BLS) ambulance now.")
        elif decision["unit"] == "BLS" and fastest["available"] - fastest["als_available"] > 0:
            unit = "BLS"  # keep ALS units free for critical calls
        alts = [{"hospital_id": h["id"], "short_name": h["short_name"], "time_s": round(times[h["id"]], 1),
                 "available": h["available"], "als_available": h["als_available"]} for h in ranked[:5]]
        self.think("Drive time to patient: " + "; ".join(f"{a['short_name']} {a['time_s'] / 60:.1f} min" for a in alts[:4]) + ".")
        self.act(f"Dispatching a {unit} ambulance from {choice['short_name']} "
                 f"(ETA {times[choice['id']] / 60:.1f} min, {choice['available']}/{choice['total']} free there).",
                 {"hospital_id": choice["id"], "unit": unit})
        return {"base": choice, "time_s": times[choice["id"]], "unit": unit, "alternatives": alts}
