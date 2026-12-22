"""Agent 2 - Doctor Allocation Agent."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from medflow.models import Patient
from medflow.reasoning.allocation import greedy_plan

if TYPE_CHECKING:
    from medflow.sim.engine import HospitalEngine


class AllocationAgent:
    name = "allocation_agent"

    def __init__(self, engine: HospitalEngine) -> None:
        self.engine = engine

    def doctors_for_planning(self) -> list[dict[str, Any]]:
        return [{"id": d.id, "name": d.name, "department": d.department, "workload": d.patients_seen}
                for d in self.engine.available_doctors()]

    def situation(self, patients: list[Patient] | None = None) -> dict[str, Any]:
        e = self.engine
        queue = patients if patients is not None else [p for p in e.waiting_queue() if p.bed_id is None]
        return {
            "patients": [{"id": p.id, "acuity": p.acuity or 5, "waited": p.wait_minutes(e.tick_count),
                          "complaint": p.case.complaint} for p in queue],
            "doctors": self.doctors_for_planning(),
            "beds": e.agents.resource.beds_for_planning(),
        }

    def find_doctor(self, patient: Patient) -> dict[str, Any] | None:
        e = self.engine
        wants = "emergency" if (patient.acuity or 5) <= 2 else "general"
        candidates = sorted(e.available_doctors(wants), key=lambda d: d.patients_seen)
        if not candidates and patient.wait_minutes(e.tick_count) >= e.policy["cross_department_wait"]:
            candidates = sorted(e.available_doctors(), key=lambda d: d.patients_seen)
        if not candidates:
            return None
        d = candidates[0]
        return {"id": d.id, "name": d.name, "department": d.department, "workload": d.patients_seen}

    def step(self) -> None:
        e = self.engine
        # 1) Patients who already hold a bed but lost their doctor get the next free doctor.
        for patient in [p for p in e.waiting_queue() if p.bed_id is not None]:
            doctor = self.find_doctor(patient) or next(iter(self.doctors_for_planning()), None)
            if doctor:
                ok, msg = e.assign_care(patient.id, doctor["id"], None, by=self.name)
                e.log_decision(self.name, f"reassign:{patient.id}", "rules",
                               f"Reassigned {patient.id} (kept bed {patient.bed_id}) to {doctor['name']}",
                               recommendation={"patient_id": patient.id, "doctor_id": doctor["id"]},
                               tool_calls=[{"tool": "find_available_doctor", "output": doctor}],
                               validated=ok, outcome=msg if ok else f"rejected: {msg}")
        # 2) Plan the queue.
        situation = self.situation()
        if not situation["patients"] or not situation["doctors"]:
            return
        plan = greedy_plan(situation, e.policy["cross_department_wait"],
                           allow_overflow=e.agents.resource.overflow_allowed())
        for item in plan:
            ok, msg = e.assign_care(item["patient_id"], item["doctor_id"], item["bed_id"], by=self.name)
            doctor = e.staff[item["doctor_id"]]
            e.log_decision(
                self.name, f"queue_cycle:{item['patient_id']}", "rules",
                f"Assign {item['patient_id']} to {doctor.name}" + (f" with bed {item['bed_id']}" if item["bed_id"] else ""),
                recommendation=item,
                tool_calls=[
                    {"tool": "get_available_doctors", "output": [d["id"] for d in situation["doctors"]]},
                    {"tool": "request_bed (resource_agent)", "output": [b["id"] for b in situation["beds"]]},
                    {"tool": "engine.validate_and_execute", "output": msg},
                ],
                validated=ok, outcome=msg if ok else f"rejected: {msg}",
            )
            if item["bed_id"]:
                e.send(self.name, "resource_agent", "bed_assigned", bed_id=item["bed_id"], patient_id=item["patient_id"])
