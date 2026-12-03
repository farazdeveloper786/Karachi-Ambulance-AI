"""Hospital Agent - utility-based agent.

For every candidate hospital it computes a utility score:

    U = specialty points + time points + emergency-unit points
        specialty : dedicated centre 50 | has the department 35 | general ER only 15
        time      : 40 x (1 - road_time / golden_time)   (real road time, not straight line)
        24/7 ER   : 5

and picks the hospital with the highest utility. Special rules:
  * patient not breathing  -> nearest emergency unit first (resuscitation)
  * no specialist reachable -> stabilise at the nearest ER, then transfer
"""
from __future__ import annotations

from ..knowledge import SPECIALTIES
from ..places import km
from .base import Agent


class HospitalAgent(Agent):
    name = "Hospital Agent"
    agent_type = "Utility-based agent"
    icon = "building-hospital"
    color = "#10b981"

    def choose(self, decision: dict, acc, hospitals: list[dict], router) -> dict:
        spec = decision["specialty"]
        for h in hospitals:
            h["km"] = km(acc.query_lat, acc.query_lon, h["lat"], h["lng"])

        def level(h):
            if spec != "emergency" and spec in h["centres"]:
                return "centre"
            if spec != "emergency" and spec in h["departments"]:
                return "department"
            return "general" if h["general_er"] else None

        centres = sorted([h for h in hospitals if level(h) == "centre"], key=lambda h: h["km"])
        depts = sorted([h for h in hospitals if level(h) == "department"], key=lambda h: h["km"])
        generals = sorted([h for h in hospitals if h["general_er"]], key=lambda h: h["km"])

        if decision["nearest_first"]:
            cands = generals[:6]
            self.perceive("Patient not breathing - only the closest emergency units are considered.")
        else:
            seen, cands = set(), []
            for h in centres[:5] + depts[:4] + generals[:5]:
                if h["id"] not in seen:
                    seen.add(h["id"])
                    cands.append(h)
            if spec != "emergency":
                names = ", ".join(h["short_name"] for h in centres) or "none"
                self.perceive(f"Specialist {SPECIALTIES[spec].lower()} centres in Karachi: {names}. "
                              f"Checking {len(cands)} candidates (specialists + nearest emergency units).")
            else:
                self.perceive(f"Any emergency department can treat this - checking the {len(cands)} closest ones.")

        times = router.times_from(acc, {h["id"]: h["snap"] for h in cands})
        golden_s = max(30, min(decision["golden_min"], 90)) * 60
        ranking = []
        for h in cands:
            t = times.get(h["id"])
            if t is None:
                continue
            lv = level(h) or "general"
            if spec == "emergency":
                spec_pts = 35
            else:
                spec_pts = {"centre": 50, "department": 35, "general": 15}[lv]
            time_pts = 40 * max(0.0, 1 - t / golden_s)
            er_pts = 5 if h["general_er"] else 0
            reasons = []
            if spec == "emergency":
                reasons.append(("24/7 emergency department", spec_pts))
            elif lv == "centre":
                reasons.append((f"Dedicated {SPECIALTIES[spec].lower()} centre", spec_pts))
            elif lv == "department":
                reasons.append((f"Has {SPECIALTIES[spec].lower()}", spec_pts))
            else:
                reasons.append(("General emergency only (no specialist)", spec_pts))
            reasons.append((f"{t / 60:.0f} min by road", round(time_pts, 1)))
            if er_pts:
                reasons.append(("24/7 casualty", er_pts))
            ranking.append({
                "hospital_id": h["id"], "name": h["name"], "short_name": h["short_name"], "area": h["area"],
                "lat": h["lat"], "lng": h["lng"], "level": lv, "time_s": round(t, 1), "km": round(h["km"], 1),
                "score": round(spec_pts + time_pts + er_pts, 1),
                "reasons": [{"text": r, "points": round(p, 1)} for r, p in reasons],
                "available": h["available"], "total": h["total"],
            })
        if not ranking:
            raise ValueError("No reachable hospital")

        note = None
        if decision["nearest_first"]:
            chosen = min(ranking, key=lambda r: r["time_s"])
            note = "Resuscitation first: the nearest emergency unit is chosen."
        else:
            ranking.sort(key=lambda r: -r["score"])
            chosen = ranking[0]
            if spec != "emergency" and chosen["level"] == "general":
                best_spec = next((r for r in ranking if r["level"] != "general"), None)
                note = ("No specialist hospital is reachable in time - stabilise at the nearest emergency unit"
                        + (f", then transfer to {best_spec['short_name']}." if best_spec else "."))
        ranking.sort(key=lambda r: (r is not chosen, -r["score"]))
        for i, r in enumerate(ranking):
            r["rank"] = i + 1
            r["chosen"] = r is chosen

        self.think(f"Computed utility for {len(ranking)} hospitals: " + "; ".join(
            f"{r['short_name']} {r['score']:.0f}" for r in ranking[:4]) + ".")
        runner = next((r for r in ranking if not r["chosen"]), None)
        why = f"{chosen['short_name']} scores {chosen['score']:.0f}/95 ({chosen['time_s'] / 60:.0f} min, {chosen['level']})"
        if runner:
            why += f" vs {runner['short_name']} {runner['score']:.0f} ({runner['time_s'] / 60:.0f} min, {runner['level']})"
        self.act(f"Destination: {chosen['name']}. {why}." + (f" {note}" if note else ""),
                 {"hospital_id": chosen["hospital_id"]})
        return {"chosen": chosen, "ranking": ranking[:8], "note": note,
                "specialists": [{"id": h["id"], "short_name": h["short_name"], "name": h["name"],
                                 "km": round(h["km"], 1)} for h in centres]}
