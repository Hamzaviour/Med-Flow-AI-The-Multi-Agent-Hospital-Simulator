"""Allocation problems: a deterministic scorer, a brute-force optimum, and a greedy rule policy.

The scorer is the "simulation engine validates" step: any plan, from any
technique, is checked against the same feasibility rules and cost function.
"""

from __future__ import annotations

from typing import Any

# Cost of leaving a patient unassigned, by acuity (higher acuity = higher cost).
UNASSIGNED_COST = {1: 100, 2: 50, 3: 10, 4: 3, 5: 1}
DEPT_MISMATCH_COST = 4  # emergency patient seen by a general doctor (or vice versa)
WORKLOAD_COST = 0.5  # per patient already seen by the chosen doctor (load balancing)
VIOLATION_COST = 1000


def needs_bed(acuity: int) -> bool:
    return acuity <= 3


def bed_ok(acuity: int, bed_zone: str) -> bool:
    return bed_zone == "emergency" if acuity <= 2 else True


def score_plan(situation: dict[str, Any], plan: list[dict[str, Any]]) -> dict[str, Any]:
    patients = {p["id"]: p for p in situation["patients"]}
    doctors = {d["id"]: d for d in situation["doctors"]}
    beds = {b["id"]: b for b in situation["beds"]}
    violations: list[str] = []
    used_doctors: set[str] = set()
    used_beds: set[str] = set()
    assigned: set[str] = set()
    cost = 0.0
    for item in plan:
        pid, did, bid = item.get("patient_id"), item.get("doctor_id"), item.get("bed_id")
        patient = patients.get(pid)
        if patient is None:
            violations.append(f"unknown patient {pid}")
            continue
        if pid in assigned:
            violations.append(f"{pid} assigned twice")
            continue
        doctor = doctors.get(did)
        if doctor is None:
            violations.append(f"{pid}: unknown doctor {did}")
            continue
        if did in used_doctors:
            violations.append(f"doctor {did} double-booked")
            continue
        acuity = patient["acuity"]
        if needs_bed(acuity):
            bed = beds.get(bid) if bid else None
            if bed is None:
                violations.append(f"{pid} (acuity {acuity}) needs a bed")
                continue
            if bid in used_beds:
                violations.append(f"bed {bid} double-booked")
                continue
            if not bed_ok(acuity, bed["zone"]):
                violations.append(f"{pid} (acuity {acuity}) needs an emergency bed, got {bid}")
                continue
            used_beds.add(bid)
        used_doctors.add(did)
        assigned.add(pid)
        wants = "emergency" if acuity <= 2 else "general"
        if doctor["department"] != wants:
            cost += DEPT_MISMATCH_COST
        cost += WORKLOAD_COST * doctor.get("workload", 0)
    for pid, patient in patients.items():
        if pid not in assigned:
            cost += UNASSIGNED_COST[patient["acuity"]]
    cost += VIOLATION_COST * len(violations)
    return {"cost": round(cost, 2), "violations": violations, "feasible": not violations,
            "assigned": sorted(assigned)}


def optimal_plan(situation: dict[str, Any]) -> dict[str, Any]:
    """Exhaustive search over assignments (situations are small by design)."""
    patients = situation["patients"]
    doctors = [d["id"] for d in situation["doctors"]]
    beds = situation["beds"]
    best: dict[str, Any] = {"cost": float("inf"), "plan": []}

    def search(index: int, plan: list[dict[str, Any]], used_d: set[str], used_b: set[str]) -> None:
        if index == len(patients):
            result = score_plan(situation, plan)
            if result["cost"] < best["cost"]:
                best.update(cost=result["cost"], plan=list(plan))
            return
        patient = patients[index]
        search(index + 1, plan, used_d, used_b)  # leave unassigned
        for did in doctors:
            if did in used_d:
                continue
            if needs_bed(patient["acuity"]):
                for bed in beds:
                    if bed["id"] in used_b or not bed_ok(patient["acuity"], bed["zone"]):
                        continue
                    plan.append({"patient_id": patient["id"], "doctor_id": did, "bed_id": bed["id"]})
                    search(index + 1, plan, used_d | {did}, used_b | {bed["id"]})
                    plan.pop()
            else:
                plan.append({"patient_id": patient["id"], "doctor_id": did, "bed_id": None})
                search(index + 1, plan, used_d | {did}, used_b)
                plan.pop()

    search(0, [], set(), set())
    return best


def greedy_plan(situation: dict[str, Any], cross_department_wait: float = 10.0,
                allow_overflow: bool = True) -> list[dict[str, Any]]:
    """Rule-based policy used by the live Doctor Allocation Agent."""
    queue = sorted(situation["patients"], key=lambda p: (p["acuity"], -p.get("waited", 0)))
    free_doctors = sorted(situation["doctors"], key=lambda d: d.get("workload", 0))
    free_beds = list(situation["beds"])
    plan = []
    for patient in queue:
        acuity = patient["acuity"]
        wants = "emergency" if acuity <= 2 else "general"
        doctor = next((d for d in free_doctors if d["department"] == wants), None)
        if doctor is None:
            critical_waiting = any(p["acuity"] <= 2 for p in queue if p is not patient
                                   and not any(x["patient_id"] == p["id"] for x in plan))
            may_cross = acuity <= 2 and patient.get("waited", 0) >= cross_department_wait
            may_cross |= acuity >= 3 and not critical_waiting
            if may_cross:
                doctor = next(iter(free_doctors), None)
        if doctor is None:
            continue
        bed = None
        if needs_bed(acuity):
            preferred = "emergency" if acuity <= 2 else "ward"
            bed = next((b for b in free_beds if b["zone"] == preferred), None)
            if bed is None and acuity == 3 and allow_overflow:
                bed = next((b for b in free_beds if bed_ok(acuity, b["zone"])), None)
            if bed is None:
                continue
            free_beds.remove(bed)
        free_doctors.remove(doctor)
        plan.append({"patient_id": patient["id"], "doctor_id": doctor["id"], "bed_id": bed["id"] if bed else None})
    return plan


# Hand-built allocation situations for evaluation (resource contention by design).
ALLOCATION_SITUATIONS: list[dict[str, Any]] = [
    {
        "name": "Three critical arrivals, one ED doctor, one ED bed",
        "patients": [
            {"id": "P-A", "acuity": 2, "waited": 4, "complaint": "Crushing chest pain"},
            {"id": "P-B", "acuity": 1, "waited": 1, "complaint": "Major trauma after road collision"},
            {"id": "P-C", "acuity": 2, "waited": 6, "complaint": "Stroke symptoms"},
        ],
        "doctors": [
            {"id": "D1", "name": "Dr. Ahmed", "department": "emergency", "workload": 3},
            {"id": "D3", "name": "Dr. Sara", "department": "general", "workload": 1},
        ],
        "beds": [{"id": "E2", "zone": "emergency"}, {"id": "W1", "zone": "ward"}],
    },
    {
        "name": "Mixed queue with ward beds full",
        "patients": [
            {"id": "P-D", "acuity": 3, "waited": 25, "complaint": "Abdominal pain"},
            {"id": "P-E", "acuity": 4, "waited": 30, "complaint": "Twisted ankle"},
            {"id": "P-F", "acuity": 2, "waited": 2, "complaint": "Anaphylaxis"},
            {"id": "P-G", "acuity": 5, "waited": 40, "complaint": "Prescription renewal"},
        ],
        "doctors": [
            {"id": "D2", "name": "Dr. Omar", "department": "emergency", "workload": 2},
            {"id": "D4", "name": "Dr. Lina", "department": "general", "workload": 4},
        ],
        "beds": [{"id": "E1", "zone": "emergency"}, {"id": "E3", "zone": "emergency"}],
    },
    {
        "name": "Doctor unavailable, critical patient re-queued",
        "patients": [
            {"id": "P-H", "acuity": 1, "waited": 12, "complaint": "Respiratory distress"},
            {"id": "P-I", "acuity": 3, "waited": 18, "complaint": "Suspected fracture"},
            {"id": "P-J", "acuity": 3, "waited": 9, "complaint": "Dehydration"},
        ],
        "doctors": [
            {"id": "D3", "name": "Dr. Sara", "department": "general", "workload": 2},
            {"id": "D4", "name": "Dr. Lina", "department": "general", "workload": 5},
        ],
        "beds": [{"id": "E1", "zone": "emergency"}, {"id": "W5", "zone": "ward"}],
    },
    {
        "name": "Bed shortage, many low-acuity patients",
        "patients": [
            {"id": "P-K", "acuity": 3, "waited": 15, "complaint": "Asthma flare"},
            {"id": "P-L", "acuity": 3, "waited": 22, "complaint": "Fever and cough"},
            {"id": "P-M", "acuity": 4, "waited": 35, "complaint": "Cut on hand"},
            {"id": "P-N", "acuity": 5, "waited": 50, "complaint": "Sore throat"},
        ],
        "doctors": [
            {"id": "D1", "name": "Dr. Ahmed", "department": "emergency", "workload": 1},
            {"id": "D3", "name": "Dr. Sara", "department": "general", "workload": 3},
            {"id": "D4", "name": "Dr. Lina", "department": "general", "workload": 3},
        ],
        "beds": [{"id": "W6", "zone": "ward"}],
    },
    {
        "name": "Two emergencies, two ED doctors, balanced load",
        "patients": [
            {"id": "P-O", "acuity": 2, "waited": 3, "complaint": "Chest pain"},
            {"id": "P-P", "acuity": 2, "waited": 5, "complaint": "Head injury on blood thinners"},
            {"id": "P-Q", "acuity": 4, "waited": 20, "complaint": "Ear pain"},
        ],
        "doctors": [
            {"id": "D1", "name": "Dr. Ahmed", "department": "emergency", "workload": 6},
            {"id": "D2", "name": "Dr. Omar", "department": "emergency", "workload": 1},
            {"id": "D3", "name": "Dr. Sara", "department": "general", "workload": 2},
        ],
        "beds": [{"id": "E1", "zone": "emergency"}, {"id": "E2", "zone": "emergency"}],
    },
]
