"""Agent 5 - Hospital Supervisor Agent: monitoring, reporting and reflection."""

from __future__ import annotations

import asyncio
from statistics import mean
from typing import TYPE_CHECKING, Any

from medflow.models import AgentMessage, PatientStatus
from medflow.reasoning import llm, techniques

if TYPE_CHECKING:
    from medflow.sim.engine import HospitalEngine


class SupervisorAgent:
    name = "supervisor_agent"

    def __init__(self, engine: HospitalEngine) -> None:
        self.engine = engine
        self.overcrowded = False
        self.escalations = 0
        self.last_reflection: dict[str, Any] | None = None
        self.use_llm_reflection = True
        self._task: asyncio.Task[Any] | None = None

    def handle(self, msg: AgentMessage) -> None:
        if msg.event == "escalation":
            self.escalations += 1

    def step(self) -> None:
        e = self.engine
        if e.tick_count % 5:
            return
        m = e.metrics()
        waiting_triage = len([p for p in e.patients.values() if p.status == PatientStatus.WAITING_TRIAGE])
        limit = e.policy["overcrowding_queue"]
        if m["waiting_patients"] >= limit and not self.overcrowded:
            self.overcrowded = True
            e.alert("warning", self.name,
                    f"Overcrowding detected: {m['waiting_patients']} waiting (threshold {limit:.0f}), "
                    f"average wait {m['avg_current_wait']} min")
            recommendation: dict[str, Any] = {"pattern": "overcrowding", "waiting": m["waiting_patients"]}
            if waiting_triage >= 4 and e.staff["N3"].department != "triage":
                recommendation["action"] = "open_second_triage"
                e.request_approval("open_second_triage", {}, self.name,
                                   f"{waiting_triage} patients waiting for triage; open a second triage station")
            e.log_decision(self.name, "periodic_review", "rules",
                           "Queue above threshold; recommending resource redistribution", recommendation=recommendation,
                           tool_calls=[{"tool": "get_hospital_metrics", "output": m}])
        elif m["waiting_patients"] < limit / 2 and self.overcrowded:
            self.overcrowded = False
            e.alert("info", self.name, "Queue back within normal range")
            if e.staff["N3"].department == "triage":
                e.execute_action("close_second_triage", {}, by=self.name)
        # Doctor workload imbalance.
        doctors = [d for d in e.staff.values() if d.role == "doctor" and d.available]
        if len(doctors) > 1 and e.tick_count % 30 == 0:
            loads = {d.name: d.minutes_busy for d in doctors}
            if max(loads.values()) - min(loads.values()) > 0.5 * max(1, e.tick_count - e.scenario_started):
                e.log_decision(self.name, "workload_review", "rules", "Doctor workload imbalance detected",
                               recommendation={"pattern": "workload_imbalance", "minutes_busy": loads})

    # ----------------------------------------------------------- reporting
    def report(self) -> dict[str, Any]:
        e = self.engine
        m = e.metrics()
        doctors = [{"name": d.name, "department": d.department, "on_duty": d.available,
                    "busy": d.busy_with is not None, "patients_seen": d.patients_seen,
                    "minutes_busy": d.minutes_busy} for d in e.staff.values() if d.role == "doctor"]
        discharged = e.discharged
        waits = [p.wait_minutes(e.tick_count) for p in discharged]
        return {
            "tick": e.tick_count,
            "scenario": e.scenario.title,
            "metrics": m,
            "doctors": doctors,
            "discharged_total": len(discharged),
            "avg_wait_discharged": round(mean(waits), 1) if waits else None,
            "escalations": self.escalations,
            "open_alerts": [a.model_dump() for a in list(e.alerts)[-5:]],
            "lessons": e.memory.lessons(5),
            "last_reflection": self.last_reflection,
        }

    # ---------------------------------------------------------- reflection
    def rule_lessons(self, metrics: dict[str, Any]) -> list[dict[str, Any]]:
        p = self.engine.policy
        lessons: list[dict[str, Any]] = []
        care_wait = metrics.get("avg_care_wait_critical", 0)
        if metrics["arrivals"] and care_wait > 5:
            new = max(0.0, p["cross_department_wait"] - 4)
            if new != p["cross_department_wait"]:
                lessons.append({"lesson": f"After triage, critical patients still waited {care_wait} min for a doctor; "
                                          f"let any free doctor start care sooner.",
                                "parameter": "cross_department_wait", "new_value": new})
        triage_wait = metrics["avg_wait_critical"] - care_wait
        if metrics["arrivals"] and triage_wait > 10:
            lessons.append({"lesson": f"Critical patients spent {triage_wait:.1f} min before triage was complete; "
                                      f"triage capacity, not doctors, was the bottleneck.",
                            "parameter": None, "new_value": None})
        wait3 = metrics["avg_wait_by_acuity"].get("3")
        if wait3 is not None and wait3 > 30 and p["ed_bed_overflow_limit"] < 0.75:
            lessons.append({"lesson": f"Urgent (acuity 3) patients waited {wait3} min; allow ED-bed overflow earlier.",
                            "parameter": "ed_bed_overflow_limit", "new_value": round(p["ed_bed_overflow_limit"] + 0.25, 2)})
        if metrics["peak_queue"] > p["overcrowding_queue"] + 4:
            lessons.append({"lesson": f"Queue peaked at {metrics['peak_queue']}; detect overcrowding earlier.",
                            "parameter": "overcrowding_queue", "new_value": max(4.0, p["overcrowding_queue"] - 2)})
        if metrics.get("undertriaged"):
            lessons.append({"lesson": f"{metrics['undertriaged']} patients were under-triaged; context such as heart "
                                      f"disease, anticoagulants or pregnancy must raise priority even with normal vitals.",
                            "parameter": None, "new_value": None})
        return lessons

    def consolidate_triage_memory(self) -> list[dict[str, Any]]:
        """Reflection step: turn this shift's triage corrections (short-term) into lasting rules (episodic)."""
        e = self.engine
        triage = e.agents.triage
        groups: dict[tuple[tuple[str, ...], tuple[str, ...]], list[dict[str, Any]]] = {}
        for m in triage.short_term:
            f = m.get("features") or {}
            if m["assessed"] < m["assigned"] and f.get("risk"):
                groups.setdefault((tuple(f["complaint_terms"]), tuple(f["risk"])), []).append(m)
        created: list[dict[str, Any]] = []
        for (terms, risk), cases in groups.items():
            known = [r for r in triage.episodic_rules
                     if set(r["complaint_terms"]) == set(terms) and set(r["risk"]) == set(risk)]
            min_acuity = min(c["assessed"] for c in cases)
            if known and known[0]["min_acuity"] <= min_acuity:
                created.append({"lesson": f"Already in episodic memory (lesson #{known[0]['lesson_id']}); "
                                          f"{len(cases)} more case(s) confirm it.", "new": False})
                continue
            ids = ", ".join(c["patient_id"] for c in cases)
            lesson = (f"'{cases[0]['complaint']}' with {', '.join(risk)} was triaged {cases[0]['assigned']} by the "
                      f"vitals rules but assessed {min_acuity} by doctors ({ids}). Rule: similar presentations "
                      f"need at least acuity {min_acuity}.")
            adjustment = {"type": "triage_rule", "complaint_terms": list(terms), "risk": list(risk),
                          "min_acuity": min_acuity, "evidence": len(cases), "example": cases[0]["complaint"]}
            e.memory.add_lesson(e.run_id, "reflection: triage memory", lesson, adjustment)
            created.append({"lesson": lesson, "new": True, "adjustment": adjustment})
        triage.load_episodic()
        if created:
            e.log_decision(self.name, "consolidate_memory", "reflection (rules)",
                           f"Consolidated {len(triage.short_term)} short-term correction(s) into "
                           f"{sum(c['new'] for c in created)} new episodic rule(s)",
                           recommendation={"memory": "episodic", "created": created,
                                           "episodic_rules": len(triage.episodic_rules)},
                           tool_calls=[{"tool": "read_short_term_memory", "output": triage.short_term},
                                       {"tool": "write_episodic_memory", "output": created}], validated=True)
        return created

    def reflect(self, metrics: dict[str, Any]) -> dict[str, Any]:
        e = self.engine
        consolidated = self.consolidate_triage_memory()
        lessons = self.rule_lessons(metrics)
        applied = {}
        for item in lessons:
            if item["parameter"]:
                e.memory.set_policy(item["parameter"], float(item["new_value"]))
                applied[item["parameter"]] = item["new_value"]
            e.memory.add_lesson(e.run_id, "rules", item["lesson"],
                                {item["parameter"]: item["new_value"]} if item["parameter"] else {})
            e.agents.triage.lessons.append(item["lesson"])
        e.agents.triage.lessons = e.agents.triage.lessons[-6:]
        self.last_reflection = {"source": "rules", "metrics": metrics, "lessons": [x["lesson"] for x in lessons],
                                "adjustments": applied, "consolidated": consolidated}
        e.log_decision(self.name, f"episode_end:{metrics['scenario']}", "reflection (rules)",
                       f"Reviewed episode: {len(lessons)} lessons, {len(applied)} policy changes",
                       recommendation={"lessons": [x["lesson"] for x in lessons], "adjustments": applied},
                       tool_calls=[{"tool": "get_episode_metrics", "output": metrics}])
        if not lessons:
            e.memory.add_lesson(e.run_id, "rules", "Performance within targets; policy unchanged.", {})
        if self.use_llm_reflection and e.record and llm.available():
            try:
                loop = asyncio.get_running_loop()
            except RuntimeError:
                loop = None
            if loop:
                self._task = loop.create_task(self._llm_reflect(metrics))
        return self.last_reflection

    async def _llm_reflect(self, metrics: dict[str, Any]) -> None:
        e = self.engine
        decisions = [d.model_dump() for d in list(e.decisions)[-25:]]
        try:
            result = await techniques.reflect_on_episode(metrics, e.memory.policy(), decisions)
        except Exception as exc:  # noqa: BLE001
            e.alert("info", self.name, f"LLM reflection unavailable: {str(exc)[:120]}")
            return
        for adj in result["adjustments"]:
            e.memory.set_policy(adj["parameter"], adj["new_value"])
        for lesson in result["lessons"]:
            e.memory.add_lesson(e.run_id, "llm-reflection", lesson,
                                {a["parameter"]: a["new_value"] for a in result["adjustments"]})
        e.agents.triage.lessons = (e.agents.triage.lessons + result["lessons"])[-6:]
        self.last_reflection = {"source": "llm-reflection", "metrics": metrics, **result}
        e.policy = e.memory.policy()
        e.log_decision(self.name, f"episode_end:{metrics['scenario']}", "reflection (llm)", result["assessment"],
                       recommendation={"lessons": result["lessons"], "adjustments": result["adjustments"]},
                       tool_calls=[{"tool": "get_episode_metrics", "output": metrics}])
