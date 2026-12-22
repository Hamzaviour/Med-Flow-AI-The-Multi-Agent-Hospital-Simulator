"""Agent 1 - Patient Triage Agent."""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING, Any

import re

from medflow.models import ACUITY_LABELS, AgentMessage, Patient, PatientCase, PatientStatus, Zone
from medflow.reasoning import llm, techniques
from medflow.sim.engine import TRIAGE_MIN

if TYPE_CHECKING:
    from medflow.sim.engine import HospitalEngine

HIGH_RISK_KEYWORDS = ("chest pain", "weakness on one side", "slurred", "difficulty breathing", "trauma",
                      "allergic", "not breathing")


def rules_triage(case: PatientCase) -> tuple[int, list[str]]:
    """Deterministic baseline: vital-sign thresholds + complaint keywords. Ignores free-text context."""
    v = case.vitals
    c = case.complaint.lower()
    if (v.consciousness in ("pain", "unresponsive") or v.spo2 < 85 or v.systolic_bp < 80
            or v.resp_rate >= 35 or v.resp_rate <= 8 or v.heart_rate >= 150 or v.heart_rate <= 40):
        return 1, ["critical vital signs or reduced consciousness"]
    hits = [k for k in HIGH_RISK_KEYWORDS if k in c]
    if hits:
        return 2, [f"high-risk complaint keyword: {hits[0]}"]
    if (v.spo2 < 92 or v.systolic_bp < 90 or v.heart_rate >= 120 or v.resp_rate >= 28
            or v.temperature >= 39.5 or v.pain >= 8 or v.consciousness == "voice"):
        return 2, ["marked vital-sign derangement"]
    if v.pain >= 5 or v.temperature >= 38.3 or v.heart_rate >= 100 or v.spo2 <= 95 or v.resp_rate >= 20:
        return 3, ["moderate pain, fever or abnormal vitals"]
    if v.pain >= 2 or v.temperature >= 37.6:
        return 4, ["mild symptoms"]
    return 5, ["no abnormal findings"]


# Context in the notes that the vitals/keyword rules ignore. Used to recognise "similar" cases in memory.
RISK_TERMS = {
    "coronary": "heart disease", "stent": "heart disease", "heart attack": "heart disease",
    "anticoagulant": "blood thinners", "blood thinner": "blood thinners",
    "chemotherapy": "chemotherapy", "pregnant": "pregnancy",
}
STOPWORDS = {"a", "an", "the", "of", "on", "in", "at", "for", "and", "or", "to", "with", "after", "for", "mild",
             "severe", "sudden", "small", "home", "two", "days", "day", "four", "while", "that", "needs", "more"}


def case_features(case: PatientCase) -> dict[str, list[str]]:
    """What the triage agent remembers about a case: complaint words + risk context from the notes."""
    words = {w for w in re.findall(r"[a-z]+", case.complaint.lower()) if w not in STOPWORDS and len(w) > 2}
    notes = case.notes.lower()
    risks = {label for term, label in RISK_TERMS.items() if term in notes}
    return {"complaint_terms": sorted(words), "risk": sorted(risks)}


def similar(features: dict[str, list[str]], other: dict[str, list[str]]) -> bool:
    return bool(set(features["complaint_terms"]) & set(other["complaint_terms"])) and bool(
        set(features["risk"]) & set(other["risk"]))


class TriageAgent:
    name = "triage_agent"

    def __init__(self, engine: HospitalEngine) -> None:
        self.engine = engine
        self.strategy = "rules"
        self.pending: dict[str, asyncio.Task[dict[str, Any]]] = {}
        self.lessons: list[str] = []
        # Short-term (working) memory: corrections received during the current shift only.
        self.short_term: list[dict[str, Any]] = []
        # Episodic memory: triage rules consolidated from earlier shifts by the supervisor's reflection.
        self.episodic_rules: list[dict[str, Any]] = []
        self.load_episodic()

    # ---------------------------------------------------------------- memory
    def load_episodic(self) -> None:
        self.episodic_rules = [
            {**l["adjustment"], "lesson_id": l["id"], "lesson": l["lesson"], "run_id": l["run_id"]}
            for l in self.engine.memory.lessons(200) if l["adjustment"].get("type") == "triage_rule"
        ]

    def new_shift(self) -> None:
        """A new episode starts: working memory is cleared, long-term memory is reloaded."""
        self.short_term = []
        self.load_episodic()

    def handle(self, msg: AgentMessage) -> None:
        if msg.event != "triage_feedback":
            return
        e = self.engine
        patient = e.patients.get(msg.payload["patient_id"])
        case = patient.case if patient else None
        entry = {
            "patient_id": msg.payload["patient_id"], "tick": msg.tick, "assigned": msg.payload["assigned"],
            "assessed": msg.payload["assessed"], "doctor": msg.payload["doctor"],
            "complaint": case.complaint if case else "", "features": case_features(case) if case else {},
        }
        self.short_term.append(entry)
        direction = "under-triaged" if entry["assessed"] < entry["assigned"] else "over-triaged"
        e.log_decision(self.name, f"triage_feedback:{entry['patient_id']}", "memory update",
                       f"Stored feedback in short-term memory: {entry['patient_id']} was {direction} "
                       f"({entry['assigned']} -> {entry['assessed']})",
                       recommendation={"memory": "short_term", "entry": entry, "size": len(self.short_term)},
                       tool_calls=[{"tool": "write_short_term_memory", "input": entry}], validated=True)

    def recall(self, case: PatientCase) -> tuple[list[dict[str, Any]], dict[str, Any] | None]:
        """Look in short-term memory first, then episodic memory. Returns (tool trace, best match)."""
        feats = case_features(case)
        trace: list[dict[str, Any]] = []
        st_hits = [m for m in self.short_term if m["assessed"] < m["assigned"] and similar(feats, m["features"])]
        trace.append({"tool": "recall_short_term_memory", "input": feats,
                      "output": [f"{m['patient_id']}: triage {m['assigned']}, doctor {m['assessed']}" for m in st_hits]
                      or "no similar correction this shift"})
        if st_hits:
            m = st_hits[-1]
            return trace, {"memory": "short_term", "min_acuity": m["assessed"],
                           "reason": f"short-term memory: similar case {m['patient_id']} this shift was assessed "
                                     f"acuity {m['assessed']} by {m['doctor']} (triage had said {m['assigned']})"}
        ep_hits = [r for r in self.episodic_rules if similar(feats, r)]
        trace.append({"tool": "recall_episodic_memory", "input": feats,
                      "output": [f"lesson #{r['lesson_id']}: at least acuity {r['min_acuity']}" for r in ep_hits]
                      or "no matching lesson from earlier shifts"})
        if ep_hits:
            r = min(ep_hits, key=lambda x: x["min_acuity"])
            return trace, {"memory": "episodic", "min_acuity": r["min_acuity"], "lesson_id": r["lesson_id"],
                           "reason": f"episodic memory: lesson #{r['lesson_id']} from an earlier shift - "
                                     f"{', '.join(r['risk'])} + '{' '.join(r['complaint_terms'])}' needs at least "
                                     f"acuity {r['min_acuity']}"}
        return trace, None

    def nurses(self) -> list[Any]:
        return [s for s in self.engine.staff.values()
                if s.role == "nurse" and s.department == "triage" and s.available]

    def step(self) -> None:
        e = self.engine
        # Call the next patients into free triage bays.
        # Reception "quick look": visibly critical patients jump the triage queue.
        queue = sorted((p for p in e.patients.values() if p.status == PatientStatus.WAITING_TRIAGE),
                       key=lambda p: (0 if rules_triage(p.case)[0] <= 2 else 1, p.arrived_at))
        for nurse in self.nurses():
            if nurse.busy_with is None and queue:
                patient = queue.pop(0)
                nurse.busy_with = patient.id
                patient.status = PatientStatus.IN_TRIAGE
                patient.zone, patient.slot = Zone.TRIAGE, nurse.slot
                patient.timer = TRIAGE_MIN
        # Classify patients whose assessment is complete.
        for patient in [p for p in e.patients.values() if p.status == PatientStatus.IN_TRIAGE and p.timer <= 0]:
            if patient.id in self.pending:
                task = self.pending[patient.id]
                if task.done():
                    del self.pending[patient.id]
                    try:
                        self._apply(patient, task.result(), self.strategy)
                    except Exception as exc:  # noqa: BLE001 - LLM failure: fall back to rules
                        self._classify_rules(patient, fallback_reason=str(exc)[:160])
                elif patient.timer < -6:  # 6 simulated minutes without an answer: do not keep patients waiting
                    task.cancel()
                    del self.pending[patient.id]
                    self._classify_rules(patient, fallback_reason="LLM timeout")
                else:
                    patient.timer -= 1
                continue
            if self.strategy == "rules" or not llm.available() or not self._loop_running():
                self._classify_rules(patient)
            else:
                self.pending[patient.id] = asyncio.get_running_loop().create_task(
                    techniques.triage(self.strategy, patient.case, lessons=self.lessons))
                self.engine.send(self.name, "llm", "triage_request", patient_id=patient.id, technique=self.strategy)

    @staticmethod
    def _loop_running() -> bool:
        try:
            asyncio.get_running_loop()
            return True
        except RuntimeError:
            return False

    def _classify_rules(self, patient: Patient, fallback_reason: str | None = None) -> None:
        acuity, factors = rules_triage(patient.case)
        rule_acuity = acuity
        trace, hit = self.recall(patient.case)
        strategy = "rules" if not fallback_reason else f"rules (fallback from {self.strategy})"
        if hit and hit["min_acuity"] < acuity:
            acuity = hit["min_acuity"]
            factors = factors + [hit["reason"]]
            strategy += f" + {hit['memory'].replace('_', '-')} memory"
        result = {"acuity": acuity, "key_factors": factors, "escalate_to_human": acuity == 1,
                  "summary": f"Rule-based category {acuity} ({ACUITY_LABELS[acuity]})"
                             + (f", raised from {rule_acuity} by {hit['memory'].replace('_', '-')} memory"
                                if acuity != rule_acuity and hit else ""),
                  "memory_trace": trace, "rule_acuity": rule_acuity, "memory_hit": hit}
        if fallback_reason:
            result["summary"] += f" - fallback after: {fallback_reason}"
        self._apply(patient, result, strategy)

    def _apply(self, patient: Patient, result: dict[str, Any], strategy: str) -> None:
        e = self.engine
        acuity = int(result["acuity"])
        patient.acuity = acuity
        patient.triage_source = strategy
        patient.triaged_at = e.tick_count
        patient.status = PatientStatus.WAITING_CARE
        for nurse in self.nurses():
            if nurse.busy_with == patient.id:
                nurse.busy_with = None
        e.move(patient, Zone.WAITING)
        tool_calls = [{"tool": "read_patient_observations", "input": {"patient_id": patient.id},
                       "output": {"complaint": patient.case.complaint, "vitals": patient.case.vitals.model_dump()}}]
        tool_calls += result.get("memory_trace", [])
        if result.get("trace"):
            tool_calls.append({"tool": "reasoning_trace", "output": result["trace"]})
        recommendation = {"patient_id": patient.id, "acuity": acuity, "label": ACUITY_LABELS[acuity],
                          "key_factors": result.get("key_factors", [])}
        if "agreement" in result:
            recommendation["agreement"] = result["agreement"]
        if "rule_acuity" in result:
            recommendation["rule_acuity"] = result["rule_acuity"]
            recommendation["memory_used"] = result["memory_hit"]["memory"] if result.get("memory_hit") else None
        e.log_decision(self.name, f"patient_assessed:{patient.id}", strategy, result.get("summary", ""),
                       recommendation=recommendation, tool_calls=tool_calls, validated=True,
                       outcome=f"acuity {acuity}")
        if acuity <= 2:
            e.send(self.name, "emergency_agent", "high_priority_patient", patient_id=patient.id,
                   department="Emergency", priority="critical" if acuity == 1 else "high",
                   requested_actions=["find_available_doctor", "check_bed_availability", "notify_supervisor"])
        else:
            e.send(self.name, "allocation_agent", "patient_queued", patient_id=patient.id, acuity=acuity)
        if acuity == 1 or result.get("escalate_to_human"):
            patient.escalated = True
            e.alert("critical", self.name, f"{patient.id} triaged acuity {acuity} ({ACUITY_LABELS[acuity]}): "
                                           f"immediate human review requested", requires_human=True)
