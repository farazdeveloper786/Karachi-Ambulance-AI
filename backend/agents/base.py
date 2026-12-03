"""Common agent base class and the reasoning trace (perceive -> think -> act)."""
from __future__ import annotations

import time


class Trace:
    """Ordered log of every agent step. Shown live in the UI and saved to agent_logs."""

    def __init__(self):
        self.entries: list[dict] = []
        self.t0 = time.perf_counter()

    def add(self, agent: "Agent", step: str, message: str, data: dict | None = None):
        self.entries.append({
            "agent": agent.name, "agent_type": agent.agent_type, "icon": agent.icon, "color": agent.color,
            "step": step, "message": message, "data": data,
            "ms": round((time.perf_counter() - self.t0) * 1000, 1),
        })


class Agent:
    name = "Agent"
    agent_type = ""
    icon = "robot"
    color = "#64748b"

    def __init__(self, trace: Trace):
        self.trace = trace

    def perceive(self, message: str, data: dict | None = None):
        self.trace.add(self, "perceive", message, data)

    def think(self, message: str, data: dict | None = None):
        self.trace.add(self, "think", message, data)

    def act(self, message: str, data: dict | None = None):
        self.trace.add(self, "act", message, data)
