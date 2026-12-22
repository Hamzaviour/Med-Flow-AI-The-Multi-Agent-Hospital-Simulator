"""Agent 4 - Emergency Coordination Agent."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from medflow.models import AgentMessage, PatientStatus

if TYPE_CHECKING:
    from medflow.sim.engine import HospitalEngine

ESCALATE_AFTER = 5  # minutes an acuity 1-2 patient may wait before human escalation


class EmergencyAgent:
    name = "emergency_agent"

    def __init__(self, engine: HospitalEngine) -> None:
        self.engine = engine
        self.watch: set[str] = set()

    def handle(self, msg: AgentMessage) -> None:
        if msg.event == "high_priority_patient":
            self.watch.add(msg.payload["patient_id"])
            self.coordinate(msg.payload["patient_id"], trigger="high_priority_patient")

    def coordinate(self, patient_id: str, trigger: str) -> None:
        """ReAct-style coordination with the allocation and resource agents (rule-based policy)."""
        e = self.engine
        patient = e.patients.get(patient_id)
        if patient is None or patient.status != PatientStatus.WAITING_CARE:
            self.watch.discard(patient_id)
            return
        trace: list[dict[str, Any]] = [
            {"type": "thought", "text": f"{patient_id} is acuity {patient.acuity}; needs an emergency doctor and bed."}]
        doctor = e.agents.allocation.find_doctor(patient)
        trace += [{"type": "action", "tool": "find_available_doctor", "input": {"patient_id": patient_id}},
                  {"type": "observation", "output": doctor or "no suitable doctor free"}]
        bed = e.agents.resource.find_bed(patient.acuity or 2) if patient.bed_id is None else {"bed_id": patient.bed_id}
        trace += [{"type": "action", "tool": "check_bed_availability", "input": {"zone": "emergency"}},
                  {"type": "observation", "output": bed}]
        e.send(self.name, "allocation_agent", "find_available_doctor", patient_id=patient_id)
        e.send(self.name, "resource_agent", "check_bed_availability", patient_id=patient_id, zone="emergency")
        if doctor and bed["bed_id"]:
            ok, msg = e.assign_care(patient_id, doctor["id"], None if patient.bed_id else bed["bed_id"], by=self.name)
            trace.append({"type": "observation", "tool": "engine.validate_and_execute", "output": msg})
            e.log_decision(self.name, trigger, "react (rules)", f"Emergency workflow for {patient_id}: {msg}",
                           recommendation={"patient_id": patient_id, "doctor_id": doctor["id"], "bed_id": bed["bed_id"]},
                           tool_calls=trace, validated=ok, outcome=msg if ok else f"rejected: {msg}")
            if ok:
                self.watch.discard(patient_id)
                e.send(self.name, "supervisor_agent", "emergency_handled", patient_id=patient_id)
            return
        missing = []
        if not doctor:
            missing.append("emergency doctor")
        if not bed["bed_id"]:
            missing.append("emergency bed")
        e.log_decision(self.name, trigger, "react (rules)",
                       f"{patient_id} queued at highest priority; missing {', '.join(missing)}",
                       recommendation={"patient_id": patient_id, "queue_position": 1, "missing": missing},
                       tool_calls=trace, validated=True, outcome="queued")
        self._maybe_escalate(patient_id, missing)

    def _maybe_escalate(self, patient_id: str, missing: list[str]) -> None:
        e = self.engine
        patient = e.patients[patient_id]
        waited = patient.wait_minutes(e.tick_count) - ((patient.triaged_at or e.tick_count) - patient.arrived_at)
        if patient.escalated and waited < ESCALATE_AFTER:
            return
        if waited >= ESCALATE_AFTER or patient.acuity == 1:
            if not patient.escalated:
                patient.escalated = True
                e.alert("critical", self.name,
                        f"{patient_id} (acuity {patient.acuity}) waiting {waited} min: no {' / '.join(missing)} available",
                        requires_human=True)
            e.send(self.name, "supervisor_agent", "escalation", patient_id=patient_id, missing=missing)
            on_call = e.staff.get("D5")
            if "emergency doctor" in missing and on_call and not on_call.available:
                e.request_approval("call_in_doctor", {"doctor_id": "D5"}, self.name,
                                   f"Call in on-call emergency doctor for {patient_id} (acuity {patient.acuity})")

    def step(self) -> None:
        for patient_id in list(self.watch):
            patient = self.engine.patients.get(patient_id)
            if patient is None or patient.status != PatientStatus.WAITING_CARE:
                self.watch.discard(patient_id)
            elif self.engine.tick_count % 2 == 0:
                self.coordinate(patient_id, trigger="emergency_recheck")
