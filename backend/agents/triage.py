"""Triage Agent - simple reflex agent with a learning component.

Condition-action rules map the emergency (type + danger flags) to the hospital
specialty, priority and ambulance unit. When the operator only types a
description, the Naive Bayes model (learned from examples) recognises the type.
"""
from __future__ import annotations

from ..knowledge import EMERGENCY_TYPES, FLAG_LABELS, PRIORITY_LABEL, SPECIALTIES
from .base import Agent
from .nlp import NaiveBayes, detect_flags

DANGER_FLAGS = {"unconscious", "not_breathing", "heavy_bleeding"}


class TriageAgent(Agent):
    name = "Triage Agent"
    agent_type = "Simple reflex agent + learning"
    icon = "stethoscope"
    color = "#ef4444"

    def __init__(self, trace, model: NaiveBayes):
        super().__init__(trace)
        self.model = model

    def classify(self, text: str) -> dict | None:
        probs = self.model.predict_proba(text) if text.strip() else []
        if not probs:
            return None
        top = [{"type": k, "label": EMERGENCY_TYPES[k]["label"], "p": round(p, 3)} for k, p in probs[:3]]
        return {"type": probs[0][0], "confidence": round(probs[0][1], 3), "top": top}

    def run(self, etype: str | None, description: str, flags: list[str]) -> dict:
        description = (description or "").strip()
        chosen = EMERGENCY_TYPES.get(etype or "", {}).get("label", "not selected")
        self.perceive(f"Report received - type: {chosen}" + (f'; description: "{description[:90]}"' if description else ""))
        ai = self.classify(description) if description else None
        text_flags = detect_flags(description) if description else []

        if etype not in EMERGENCY_TYPES:
            if ai and ai["confidence"] >= 0.35:
                etype = ai["type"]
                self.think(f"No type selected. Naive Bayes read the description as "
                           f"{EMERGENCY_TYPES[etype]['label']} ({ai['confidence']:.0%} confidence).", {"ai": ai})
            else:
                etype = "general"
                self.think("No type selected and the text is unclear - treating it as a general emergency.")
        elif ai and ai["type"] != etype and ai["confidence"] >= 0.6:
            self.think(f"Description sounds like {EMERGENCY_TYPES[ai['type']]['label']} "
                       f"({ai['confidence']:.0%}); keeping the operator's choice.", {"ai": ai})
        elif ai:
            self.think(f"Text model agrees: {EMERGENCY_TYPES[ai['type']]['label']} ({ai['confidence']:.0%}).", {"ai": ai})

        t = EMERGENCY_TYPES[etype]
        all_flags = sorted(set(flags or []) | set(text_flags))
        if text_flags:
            self.think("Danger signs found in the text: " + ", ".join(FLAG_LABELS[f] for f in text_flags))
        priority = t["priority"]
        rules = [f"IF type = {t['label']} THEN specialty = {t['specialty']}, priority = {priority}"]
        if DANGER_FLAGS & set(all_flags) and priority != "P1":
            priority = "P1"
            rules.append("IF danger sign present THEN priority = P1 (critical)")
        unit = "ALS" if (priority == "P1" or t["unit"] == "ALS") else "BLS"
        if unit == "ALS":
            rules.append("IF priority = P1 THEN send ALS (advanced life support) ambulance")
        nearest_first = "not_breathing" in all_flags
        if nearest_first:
            rules.append("IF not breathing THEN nearest emergency unit first (resuscitation)")
        for r in rules:
            self.think("Rule fired: " + r)

        decision = {
            "type": etype, "label": t["label"], "color": t["color"], "icon": t["icon"],
            "specialty": t["specialty"], "specialty_label": SPECIALTIES[t["specialty"]],
            "priority": priority, "priority_label": PRIORITY_LABEL[priority],
            "golden_min": t["golden_min"], "unit": unit, "flags": all_flags,
            "nearest_first": nearest_first, "why": t["why"], "first_aid": t["first_aid"],
            "ai": ai, "rules": rules,
        }
        self.act(f"{t['label']} -> needs {SPECIALTIES[t['specialty']]}. Priority {priority} "
                 f"({PRIORITY_LABEL[priority]}), {unit} unit, golden time {t['golden_min']} min.",
                 {"specialty": t["specialty"], "priority": priority, "unit": unit})
        return decision
