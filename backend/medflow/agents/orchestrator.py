"""Agent orchestrator: routes structured messages and runs each agent once per tick.

Order per tick: messages -> triage -> emergency coordination -> allocation ->
resources -> supervisor. Agents only propose; the engine validates and executes.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from medflow.agents.allocation import AllocationAgent
from medflow.agents.emergency import EmergencyAgent
from medflow.agents.resource import ResourceAgent
from medflow.agents.supervisor import SupervisorAgent
from medflow.agents.triage import TriageAgent

if TYPE_CHECKING:
    from medflow.sim.engine import HospitalEngine


class Orchestrator:
    def __init__(self, engine: HospitalEngine) -> None:
        self.engine = engine
        self.triage = TriageAgent(engine)
        self.allocation = AllocationAgent(engine)
        self.resource = ResourceAgent(engine)
        self.emergency = EmergencyAgent(engine)
        self.supervisor = SupervisorAgent(engine)
        self._cursor = 0

    def _route(self) -> None:
        for msg in list(self.engine.messages):
            if msg.id <= self._cursor:
                continue
            self._cursor = msg.id
            if msg.recipient == "emergency_agent":
                self.emergency.handle(msg)
            elif msg.recipient == "supervisor_agent":
                self.supervisor.handle(msg)
            elif msg.recipient == "triage_agent":
                self.triage.handle(msg)

    def step(self) -> None:
        self.triage.step()
        self._route()
        self.emergency.step()
        self.allocation.step()
        self.resource.step()
        self.supervisor.step()

    def status(self) -> list[dict[str, object]]:
        decisions = list(self.engine.decisions)

        def last(agent: str) -> dict[str, object] | None:
            for d in reversed(decisions):
                if d.agent == agent:
                    return d.model_dump()
            return None

        return [
            {"name": "triage_agent", "title": "Patient Triage Agent", "strategy": self.triage.strategy,
             "pending_llm": len(self.triage.pending), "short_term_memory": len(self.triage.short_term),
             "episodic_rules": len(self.triage.episodic_rules), "last_decision": last("triage_agent")},
            {"name": "allocation_agent", "title": "Doctor Allocation Agent", "strategy": "rules (greedy, validated)",
             "last_decision": last("allocation_agent")},
            {"name": "resource_agent", "title": "Bed & Resource Agent", "strategy": "rules",
             "last_decision": last("resource_agent")},
            {"name": "emergency_agent", "title": "Emergency Coordination Agent", "strategy": "react (rules)",
             "watching": sorted(self.emergency.watch), "last_decision": last("emergency_agent")},
            {"name": "supervisor_agent", "title": "Hospital Supervisor Agent", "strategy": "rules + llm reflection",
             "overcrowded": self.supervisor.overcrowded, "last_decision": last("supervisor_agent")},
        ]
