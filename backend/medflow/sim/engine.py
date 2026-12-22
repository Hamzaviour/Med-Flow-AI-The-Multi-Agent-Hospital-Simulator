"""Discrete-time hospital simulation. One tick = one simulated minute.

The engine owns the hospital state and is the only component allowed to mutate
it. Agents read state and *propose* actions; the engine validates each proposal
against current resource availability before executing it.
"""

from __future__ import annotations

import random
import uuid
from collections import deque
from statistics import mean, pstdev
from typing import Any, Callable

from medflow.memory.store import MemoryStore
from medflow.models import (
    AgentMessage,
    Alert,
    Approval,
    Bed,
    Decision,
    Patient,
    PatientStatus,
    Staff,
    Zone,
)
from medflow.sim.cases import case_by_complaint, random_case, random_name
from medflow.sim.scenarios import SCENARIOS, Scenario, ScheduledEvent

# Activity durations in simulated minutes.
REGISTRATION_MIN = 2
TRIAGE_MIN = 3
PHARMACY_MIN = 4
BED_TURNOVER_MIN = 3
TREATMENT_MIN = {1: 40, 2: 30, 3: 25, 4: 14, 5: 10}
DOCTOR_MIN = {1: 40, 2: 30, 3: 12, 4: 8, 5: 6}  # how long the doctor is occupied
MAX_ACTIVE_PATIENTS = 32


def initial_staff() -> list[Staff]:
    return [
        Staff(id="D1", name="Dr. Ahmed", role="doctor", department="emergency", zone=Zone.EMERGENCY, slot=0),
        Staff(id="D2", name="Dr. Omar", role="doctor", department="emergency", zone=Zone.EMERGENCY, slot=1),
        Staff(id="D3", name="Dr. Sara", role="doctor", department="general", zone=Zone.WARD, slot=0),
        Staff(id="D4", name="Dr. Lina", role="doctor", department="general", zone=Zone.WARD, slot=1),
        Staff(id="D5", name="Dr. Bilal (on call)", role="doctor", department="emergency", zone=Zone.OFFICE,
              slot=1, available=False),
        Staff(id="N1", name="Nurse Hina", role="nurse", department="triage", zone=Zone.TRIAGE, slot=0),
        Staff(id="N2", name="Nurse Kashif", role="nurse", department="emergency", zone=Zone.EMERGENCY, slot=2),
        Staff(id="N3", name="Nurse Mehwish", role="nurse", department="ward", zone=Zone.WARD, slot=2),
        Staff(id="R1", name="Ayesha (Reception)", role="receptionist", department="reception", zone=Zone.RECEPTION, slot=0),
        Staff(id="R2", name="Danish (Reception)", role="receptionist", department="reception", zone=Zone.RECEPTION, slot=1),
        Staff(id="P1", name="Pharmacist Rehan", role="pharmacist", department="pharmacy", zone=Zone.PHARMACY, slot=0),
        Staff(id="A1", name="Administrator Zoya", role="administrator", department="admin", zone=Zone.OFFICE, slot=0),
    ]


def initial_beds() -> list[Bed]:
    beds = [Bed(id=f"E{i + 1}", zone=Zone.EMERGENCY, slot=i) for i in range(4)]
    beds += [Bed(id=f"W{i + 1}", zone=Zone.WARD, slot=i) for i in range(6)]
    return beds


class HospitalEngine:
    def __init__(self, memory: MemoryStore, seed: int | None = None, record: bool = True) -> None:
        self.memory = memory
        self.record = record  # headless evaluation runs can skip persistence
        self.auto_reflect = True  # supervisor reflects when an episode closes
        self.auto_approve = False  # experiments only: approve agent requests without a human
        self.listeners: list[Callable[[str, dict[str, Any]], None]] = []
        self.reset(seed)

    # ------------------------------------------------------------------ setup
    def reset(self, seed: int | None = None, scenario: str = "normal") -> None:
        self.seed = seed if seed is not None else random.randrange(1_000_000)
        self.rng = random.Random(self.seed)
        self.run_id = uuid.uuid4().hex[:12]
        self.tick_count = 0
        self.paused = False
        self.patients: dict[str, Patient] = {}
        self.staff: dict[str, Staff] = {s.id: s for s in initial_staff()}
        self.beds: dict[str, Bed] = {b.id: b for b in initial_beds()}
        self.bed_cleaning: dict[str, int] = {}
        self.messages: deque[AgentMessage] = deque(maxlen=300)
        self.decisions: deque[Decision] = deque(maxlen=300)
        self.alerts: deque[Alert] = deque(maxlen=100)
        self.approvals: dict[int, Approval] = {}
        self.discharged: list[Patient] = []
        self.metrics_history: deque[dict[str, Any]] = deque(maxlen=240)
        self._ids = {"patient": 100, "msg": 0, "decision": 0, "alert": 0, "approval": 0}
        self.policy = self.memory.policy()
        self.scenario: Scenario = SCENARIOS[scenario]
        self.scenario_started = 0
        self.arrival_rate = self.scenario.arrival_rate
        self.pending_events: list[ScheduledEvent] = list(self.scenario.events)
        self.episode_closed = False
        # Agents are attached by the orchestrator (avoids an import cycle).
        from medflow.agents.orchestrator import Orchestrator

        self.agents = Orchestrator(self)

    def start_scenario(self, key: str, fresh: bool = False) -> None:
        """Start a scenario. Live mode keeps the hospital as-is; `fresh` resets it."""
        if key not in SCENARIOS:
            raise KeyError(key)
        if fresh:
            self.reset(scenario=key)
        else:
            if not self.episode_closed and self.tick_count > self.scenario_started:
                self.close_episode()
            self.run_id = uuid.uuid4().hex[:12]
            self.scenario = SCENARIOS[key]
            self.scenario_started = self.tick_count
            self.arrival_rate = self.scenario.arrival_rate
            self.pending_events = list(self.scenario.events)
            self.episode_closed = False
            self.discharged = []
            self.policy = self.memory.policy()
            self.agents.triage.new_shift()
        self.alert("info", "simulation", f"Scenario started: {self.scenario.title}")

    # --------------------------------------------------------------- logging
    def emit(self, kind: str, data: dict[str, Any]) -> None:
        for listener in list(self.listeners):
            try:
                listener(kind, data)
            except Exception:  # noqa: BLE001 - a broken listener must not stop the simulation
                pass

    def send(self, sender: str, recipient: str, event: str, **payload: Any) -> AgentMessage:
        self._ids["msg"] += 1
        msg = AgentMessage(id=self._ids["msg"], tick=self.tick_count, sender=sender,
                           recipient=recipient, event=event, payload=payload)
        self.messages.append(msg)
        self.emit("message", msg.model_dump())
        return msg

    def log_decision(self, agent: str, trigger: str, strategy: str, summary: str,
                     recommendation: dict[str, Any] | None = None,
                     tool_calls: list[dict[str, Any]] | None = None,
                     validated: bool | None = None, outcome: str | None = None) -> Decision:
        self._ids["decision"] += 1
        decision = Decision(id=self._ids["decision"], tick=self.tick_count, agent=agent, trigger=trigger,
                            strategy=strategy, summary=summary, recommendation=recommendation or {},
                            tool_calls=tool_calls or [], validated=validated, outcome=outcome)
        self.decisions.append(decision)
        if self.record:
            self.memory.record_decision(self.run_id, decision.model_dump())
        self.emit("decision", decision.model_dump())
        return decision

    def alert(self, level: str, source: str, message: str, requires_human: bool = False) -> Alert:
        self._ids["alert"] += 1
        alert = Alert(id=self._ids["alert"], tick=self.tick_count, level=level,  # type: ignore[arg-type]
                      source=source, message=message, requires_human=requires_human)
        self.alerts.append(alert)
        self.emit("alert", alert.model_dump())
        return alert

    def request_approval(self, action: str, params: dict[str, Any], requested_by: str, reason: str) -> Approval:
        for existing in self.approvals.values():
            if existing.status == "pending" and existing.action == action and existing.params == params:
                return existing
        self._ids["approval"] += 1
        approval = Approval(id=self._ids["approval"], tick=self.tick_count, action=action, params=params,
                            requested_by=requested_by, reason=reason)
        self.approvals[approval.id] = approval
        self.alert("warning", requested_by, f"Approval needed #{approval.id}: {reason}", requires_human=True)
        self.emit("approval", approval.model_dump())
        if self.auto_approve:
            self.resolve_approval(approval.id, True, by="auto-approve (experiment)")
        return approval

    def resolve_approval(self, approval_id: int, approve: bool, by: str) -> Approval:
        approval = self.approvals.get(approval_id)
        if approval is None:
            raise KeyError(approval_id)
        if approval.status != "pending":
            return approval
        approval.status = "approved" if approve else "rejected"
        if approve:
            self.execute_action(approval.action, approval.params, by=by)
        self.alert("info", by, f"Approval #{approval.id} {approval.status}: {approval.action}")
        self.emit("approval", approval.model_dump())
        return approval

    def execute_action(self, action: str, params: dict[str, Any], by: str) -> str:
        """High-impact actions; only reachable through an approval or an authenticated admin."""
        if action == "call_in_doctor":
            doctor = self.staff[params.get("doctor_id", "D5")]
            doctor.available = True
            doctor.zone = Zone.EMERGENCY
            self.send(by, "allocation_agent", "staff_added", doctor_id=doctor.id)
            return f"{doctor.name} is now on duty in the emergency department"
        if action == "enable_ed_overflow":
            self.policy["ed_bed_overflow_limit"] = float(params.get("limit", 0.9))
            return f"Urgent patients may now overflow into ED beds up to {self.policy['ed_bed_overflow_limit']:.0%}"
        if action == "open_second_triage":
            nurse = self.staff["N3"]
            nurse.department = "triage"
            nurse.zone = Zone.TRIAGE
            nurse.slot = 1
            nurse.busy_with = None
            return "Second triage station opened (Nurse Mehwish moved to triage)"
        if action == "close_second_triage":
            nurse = self.staff["N3"]
            if nurse.busy_with is None:
                nurse.department, nurse.zone, nurse.slot = "ward", Zone.WARD, 2
            return "Second triage station closed"
        if action == "pause":
            self.paused = True
            return "Simulation paused"
        if action == "resume":
            self.paused = False
            return "Simulation resumed"
        if action == "run_scenario":
            self.start_scenario(params["scenario"], fresh=bool(params.get("fresh", False)))
            return f"Scenario started: {self.scenario.title}"
        raise ValueError(f"Unknown action {action}")

    # ------------------------------------------------------------- patients
    def admit_patient(self, complaint: str | None = None, acuity: int | None = None) -> Patient | None:
        if len(self.patients) >= MAX_ACTIVE_PATIENTS:
            return None
        self._ids["patient"] += 1
        case = case_by_complaint(complaint, self.rng) if complaint else random_case(self.rng, acuity)
        name, sex = random_name(self.rng, case)
        patient = Patient(
            id=f"P-{self._ids['patient']}",
            name=name,
            sex=sex,
            case=case,
            arrived_at=self.tick_count,
            needs_medication=self.rng.random() < 0.6,
        )
        self.patients[patient.id] = patient
        self.send("environment", "reception", "patient_arrived", patient_id=patient.id)
        return patient

    def _free_slot(self, zone: Zone) -> int:
        used = {p.slot for p in self.patients.values() if p.zone == zone and p.bed_id is None}
        slot = 0
        while slot in used:
            slot += 1
        return slot

    def move(self, patient: Patient, zone: Zone) -> None:
        patient.zone = zone
        patient.slot = self._free_slot(zone) if patient.bed_id is None else self.beds[patient.bed_id].slot

    # --------------------------------------------------------- resources
    def available_doctors(self, department: str | None = None) -> list[Staff]:
        return [s for s in self.staff.values()
                if s.role == "doctor" and s.available and s.busy_with is None
                and (department is None or s.department == department)]

    def free_beds(self, zone: Zone | None = None) -> list[Bed]:
        return [b for b in self.beds.values()
                if b.patient_id is None and not b.out_of_service and b.id not in self.bed_cleaning
                and (zone is None or b.zone == zone)]

    def occupancy(self, zone: Zone) -> float:
        beds = [b for b in self.beds.values() if b.zone == zone and not b.out_of_service]
        if not beds:
            return 1.0
        used = sum(1 for b in beds if b.patient_id is not None or b.id in self.bed_cleaning)
        return used / len(beds)

    def waiting_queue(self) -> list[Patient]:
        queue = [p for p in self.patients.values() if p.status == PatientStatus.WAITING_CARE]
        return sorted(queue, key=lambda p: (p.acuity or 5, p.arrived_at))

    def assign_care(self, patient_id: str, doctor_id: str, bed_id: str | None, by: str) -> tuple[bool, str]:
        """Validate and execute an allocation proposal."""
        patient = self.patients.get(patient_id)
        doctor = self.staff.get(doctor_id)
        if patient is None or patient.status != PatientStatus.WAITING_CARE:
            return False, "patient is not waiting for care"
        if doctor is None or doctor.role != "doctor" or not doctor.available or doctor.busy_with:
            return False, f"doctor {doctor_id} is not available"
        if bed_id is not None:
            bed = self.beds.get(bed_id)
            if bed is None or bed.patient_id or bed.out_of_service or bed_id in self.bed_cleaning:
                return False, f"bed {bed_id} is not available"
            bed.patient_id = patient.id
            patient.bed_id = bed.id
            zone = bed.zone
        elif patient.bed_id:  # re-queued patient keeps the bed they already occupy
            zone = self.beds[patient.bed_id].zone
        else:
            zone = Zone.EMERGENCY if doctor.department == "emergency" else Zone.WARD
        acuity = patient.acuity or 5
        patient.status = PatientStatus.IN_TREATMENT
        patient.doctor_id = doctor.id
        patient.care_started_at = self.tick_count
        patient.timer = TREATMENT_MIN[acuity]
        self.move(patient, zone)
        doctor.busy_with = patient.id
        doctor.patients_seen += 1
        doctor.task_timer = DOCTOR_MIN[acuity]
        nurse_id = "N2" if zone == Zone.EMERGENCY else "N3"
        nurse = self.staff[nurse_id]
        if nurse.busy_with is None:
            nurse.busy_with = patient.id
            nurse.task_timer = 2
        self.send(by, "nurse_agent", "escort_patient", patient_id=patient.id, bed_id=bed_id, nurse_id=nurse_id)
        # Feedback loop: the doctor's own assessment (scenario ground truth) is reported back to triage.
        if patient.acuity is not None and patient.acuity != patient.case.true_acuity:
            self.send(doctor.id, "triage_agent", "triage_feedback", patient_id=patient.id,
                      assigned=patient.acuity, assessed=patient.case.true_acuity, doctor=doctor.name)
        return True, f"{patient.id} -> {doctor.name}" + (f", bed {bed_id}" if bed_id else ", consult chair")

    def set_doctor_availability(self, doctor_id: str, available: bool) -> None:
        doctor = self.staff[doctor_id]
        doctor.available = available
        if not available:
            doctor.zone = Zone.OFFICE
            if doctor.busy_with:
                patient = self.patients.get(doctor.busy_with)
                doctor.busy_with = None
                if patient and patient.status == PatientStatus.IN_TREATMENT and patient.acuity and patient.acuity <= 2:
                    # Critical patient loses their doctor: return to the head of the queue, keep the bed.
                    patient.status = PatientStatus.WAITING_CARE
                    patient.doctor_id = None
                    patient.care_started_at = None
                    self.send("environment", "allocation_agent", "doctor_unavailable",
                              doctor_id=doctor_id, reassign_patient=patient.id)
            self.send("environment", "allocation_agent", "doctor_unavailable", doctor_id=doctor_id)
            self.alert("warning", "environment", f"{doctor.name} became unavailable")
        else:
            doctor.zone = Zone.EMERGENCY if doctor.department == "emergency" else Zone.WARD
            self.send("environment", "allocation_agent", "doctor_available", doctor_id=doctor_id)
            self.alert("info", "environment", f"{doctor.name} is back on duty")

    # ------------------------------------------------------------------ tick
    def _apply_events(self) -> None:
        elapsed = self.tick_count - self.scenario_started
        due = [e for e in self.pending_events if e.at <= elapsed]
        self.pending_events = [e for e in self.pending_events if e.at > elapsed]
        for event in due:
            if event.kind == "inject_patient":
                self.admit_patient(complaint=event.params["complaint"])
            elif event.kind == "arrival_rate":
                self.arrival_rate = event.params["rate"]
            elif event.kind == "doctor_off":
                self.set_doctor_availability(event.params["doctor_id"], False)
            elif event.kind == "doctor_on":
                self.set_doctor_availability(event.params["doctor_id"], True)
            elif event.kind == "beds_out":
                for bed_id in event.params["bed_ids"]:
                    bed = self.beds[bed_id]
                    if bed.patient_id is None:
                        bed.out_of_service = True
                self.alert("warning", "environment", f"Beds out of service: {', '.join(event.params['bed_ids'])}")
                self.send("environment", "resource_agent", "beds_out_of_service", bed_ids=event.params["bed_ids"])
            elif event.kind == "beds_in":
                for bed_id in event.params["bed_ids"]:
                    self.beds[bed_id].out_of_service = False
                self.alert("info", "environment", "Beds returned to service")
            elif event.kind == "zaheen_alert":
                self.alert("warning", "supervisor_agent", event.params["message"], requires_human=True)

    def _arrivals(self) -> None:
        # Poisson arrivals: at most a few per minute.
        lam = self.arrival_rate
        k, p, threshold = 0, 1.0, pow(2.718281828, -lam)
        while True:
            p *= self.rng.random()
            if p <= threshold:
                break
            k += 1
        for _ in range(min(k, 3)):
            self.admit_patient()

    def _advance_patients(self) -> None:
        receptionists = [s for s in self.staff.values() if s.role == "receptionist"]
        for patient in list(self.patients.values()):
            if patient.timer > 0:
                patient.timer -= 1
            status = patient.status
            if status == PatientStatus.ARRIVING:
                free = next((r for r in receptionists if r.busy_with is None), None)
                if free:
                    free.busy_with = patient.id
                    patient.status = PatientStatus.REGISTERING
                    patient.timer = REGISTRATION_MIN
                    patient.zone, patient.slot = Zone.RECEPTION, free.slot
                elif patient.zone != Zone.WAITING:
                    self.move(patient, Zone.WAITING)
            elif status == PatientStatus.REGISTERING and patient.timer <= 0:
                for r in receptionists:
                    if r.busy_with == patient.id:
                        r.busy_with = None
                patient.status = PatientStatus.WAITING_TRIAGE
                self.move(patient, Zone.WAITING)
                self.send("reception", "triage_agent", "patient_registered", patient_id=patient.id)
            elif status == PatientStatus.IN_TREATMENT and patient.timer <= 0:
                self._finish_treatment(patient)
            elif status == PatientStatus.AT_PHARMACY and patient.timer <= 0:
                pharmacist = self.staff["P1"]
                if pharmacist.busy_with == patient.id:
                    pharmacist.busy_with = None
                self._discharge(patient)
            elif status == PatientStatus.DISCHARGED and patient.timer <= 0:
                self.discharged.append(patient)
                del self.patients[patient.id]

        # Pharmacy queue: one patient at a time at the counter.
        pharmacist = self.staff["P1"]
        if pharmacist.busy_with is None:
            nxt = next((p for p in self.patients.values()
                        if p.status == PatientStatus.AT_PHARMACY and p.timer < 0), None)
            if nxt:
                pharmacist.busy_with = nxt.id
                nxt.timer = PHARMACY_MIN
                nxt.slot = 0

    def _finish_treatment(self, patient: Patient) -> None:
        doctor = self.staff.get(patient.doctor_id or "")
        if doctor and doctor.busy_with == patient.id:
            doctor.busy_with = None
        if patient.bed_id:
            self.beds[patient.bed_id].patient_id = None
            self.bed_cleaning[patient.bed_id] = BED_TURNOVER_MIN
            patient.bed_id = None
        self.send("care_team", "supervisor_agent", "treatment_complete", patient_id=patient.id,
                  wait=patient.wait_minutes(self.tick_count), acuity=patient.acuity)
        if patient.needs_medication:
            patient.status = PatientStatus.AT_PHARMACY
            patient.timer = -1  # queued, waiting for the pharmacist
            self.move(patient, Zone.PHARMACY)
            patient.slot += 1  # slot 0 is the counter
        else:
            self._discharge(patient)

    def _discharge(self, patient: Patient) -> None:
        patient.status = PatientStatus.DISCHARGED
        patient.discharged_at = self.tick_count
        patient.zone, patient.slot = Zone.EXIT, 0
        patient.timer = 3  # time to walk out before despawn

    def _advance_staff(self) -> None:
        for staff in self.staff.values():
            if staff.busy_with:
                staff.minutes_busy += 1
            if staff.role == "doctor" and staff.busy_with:
                staff.task_timer -= 1
                if staff.task_timer <= 0:
                    patient = self.patients.get(staff.busy_with)
                    staff.busy_with = None  # patient continues recovering in bed if timer remains
                    if patient:
                        self.send(staff.id, "allocation_agent", "doctor_released", doctor_id=staff.id,
                                  patient_id=patient.id)
            if staff.role == "nurse" and staff.department != "triage" and staff.busy_with:
                staff.task_timer -= 1
                if staff.task_timer <= 0:
                    staff.busy_with = None
        for bed_id in list(self.bed_cleaning):
            self.bed_cleaning[bed_id] -= 1
            if self.bed_cleaning[bed_id] <= 0:
                del self.bed_cleaning[bed_id]

    def tick(self) -> None:
        if self.paused:
            return
        self.tick_count += 1
        self._apply_events()
        self._arrivals()
        self._advance_staff()
        self._advance_patients()
        self.agents.step()
        snapshot = self.metrics()
        self.metrics_history.append(snapshot)
        if not self.episode_closed and self.tick_count - self.scenario_started >= self.scenario.duration:
            self.close_episode()
        self.emit("tick", {"tick": self.tick_count})

    # ---------------------------------------------------------------- metrics
    def metrics(self) -> dict[str, Any]:
        active = list(self.patients.values())
        waiting = [p for p in active if p.status in (PatientStatus.WAITING_TRIAGE, PatientStatus.WAITING_CARE,
                                                      PatientStatus.ARRIVING)]
        emergency = [p for p in active if p.acuity is not None and p.acuity <= 2
                     and p.status not in (PatientStatus.DISCHARGED, PatientStatus.AT_PHARMACY)]
        current_waits = [p.wait_minutes(self.tick_count) for p in waiting]
        doctors = [s for s in self.staff.values() if s.role == "doctor"]
        return {
            "tick": self.tick_count,
            "active_patients": len([p for p in active if p.status != PatientStatus.DISCHARGED]),
            "waiting_patients": len(waiting),
            "emergency_patients": len(emergency),
            "in_treatment": len([p for p in active if p.status == PatientStatus.IN_TREATMENT]),
            "avg_current_wait": round(mean(current_waits), 1) if current_waits else 0.0,
            "available_doctors": len(self.available_doctors()),
            "on_duty_doctors": len([d for d in doctors if d.available]),
            "available_beds": len(self.free_beds()),
            "ed_occupancy": round(self.occupancy(Zone.EMERGENCY), 2),
            "ward_occupancy": round(self.occupancy(Zone.WARD), 2),
            "discharged": len(self.discharged),
            "pending_approvals": len([a for a in self.approvals.values() if a.status == "pending"]),
        }

    def episode_metrics(self) -> dict[str, Any]:
        """Outcome measures for one scenario run (used by reflection and evaluation)."""
        patients = self.discharged + [p for p in self.patients.values() if p.arrived_at >= self.scenario_started]
        patients = [p for p in patients if p.arrived_at >= self.scenario_started]
        triaged = [p for p in patients if p.acuity is not None]
        seen = [p for p in patients if p.care_started_at is not None]

        def wait_of(p: Patient) -> int:
            return p.wait_minutes(self.tick_count)

        critical = [p for p in patients if p.case.true_acuity <= 2]
        critical_waits = [wait_of(p) for p in critical]
        # Time from triage decision to start of care: the part allocation policy controls.
        care_waits = [wait_of(p) - ((p.triaged_at or self.tick_count) - p.arrived_at)
                      for p in critical if p.triaged_at is not None]
        doctors = [s for s in self.staff.values() if s.role == "doctor" and s.patients_seen > 0]
        duration = max(1, self.tick_count - self.scenario_started)
        undertriage = [p for p in triaged if p.acuity > p.case.true_acuity]  # type: ignore[operator]
        return {
            "scenario": self.scenario.key,
            "duration": duration,
            "arrivals": len(patients),
            "seen": len(seen),
            "discharged": len([p for p in patients if p.status == PatientStatus.DISCHARGED]),
            "avg_wait": round(mean(wait_of(p) for p in patients), 1) if patients else 0.0,
            "avg_wait_critical": round(mean(critical_waits), 1) if critical_waits else 0.0,
            "max_wait_critical": max(critical_waits) if critical_waits else 0,
            "avg_care_wait_critical": round(mean(care_waits), 1) if care_waits else 0.0,
            "critical_within_10": round(sum(1 for w in critical_waits if w <= 10) / len(critical_waits), 2)
            if critical_waits else 1.0,
            "avg_wait_by_acuity": {
                str(a): round(mean(wait_of(p) for p in patients if p.case.true_acuity == a), 1)
                for a in range(1, 6) if any(p.case.true_acuity == a for p in patients)
            },
            "triage_accuracy": round(sum(1 for p in triaged if p.acuity == p.case.true_acuity) / len(triaged), 2)
            if triaged else None,
            "undertriaged": len(undertriage),
            "doctor_load_stdev": round(pstdev([d.minutes_busy for d in doctors]), 1) if len(doctors) > 1 else 0.0,
            "doctor_utilisation": round(mean(d.minutes_busy for d in doctors) / duration, 2) if doctors else 0.0,
            "peak_queue": max((m["waiting_patients"] for m in self.metrics_history
                               if m["tick"] > self.scenario_started), default=0),
        }

    def close_episode(self) -> dict[str, Any]:
        self.episode_closed = True
        metrics = self.episode_metrics()
        if self.record:
            self.memory.record_episode(self.run_id, self.scenario.key, metrics["duration"], metrics, self.policy)
        if self.auto_reflect:
            self.agents.supervisor.reflect(metrics)
        self.emit("episode", metrics)
        return metrics

    # --------------------------------------------------------------- snapshot
    def snapshot(self) -> dict[str, Any]:
        return {
            "tick": self.tick_count,
            "paused": self.paused,
            "run_id": self.run_id,
            "scenario": {"key": self.scenario.key, "title": self.scenario.title,
                         "elapsed": self.tick_count - self.scenario_started, "duration": self.scenario.duration,
                         "closed": self.episode_closed},
            "triage_strategy": self.agents.triage.strategy,
            "patients": [p.model_dump(mode="json") for p in self.patients.values()],
            "staff": [s.model_dump(mode="json") for s in self.staff.values()],
            "beds": [{**b.model_dump(mode="json"), "cleaning": b.id in self.bed_cleaning} for b in self.beds.values()],
            "metrics": self.metrics(),
            "policy": self.policy,
        }
