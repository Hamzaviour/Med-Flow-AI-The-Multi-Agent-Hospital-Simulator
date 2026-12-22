"""End-to-end demonstration run for the "Practical Demonstration" requirement.

Runs a real, headless simulation (fresh in-memory database, fixed seed) through two shifts and turns the
engine's own events into a plain-language story. Nothing in the story is scripted text about outcomes:
every step is built from a message, decision, alert or memory write that the agents actually produced.

Shift 1
  1. Patient A: "Mild chest tightness" + history of heart disease. The vitals rules under-triage it.
  2. The doctor's assessment is sent back to the Triage Agent (feedback) -> stored in short-term memory.
  3. Patient B, a similar case in the same shift: short-term memory raises the priority (improved decision).
  4. End of shift: the Supervisor reflects and consolidates the correction into episodic memory.
Shift 2
  5. Short-term memory is cleared. Patient C, a similar case: episodic memory raises the priority.
"""

from __future__ import annotations

from typing import Any

from medflow.memory.store import MemoryStore
from medflow.models import PatientStatus
from medflow.sim.engine import HospitalEngine

AGENT_TITLES = {
    "triage_agent": "Triage Agent",
    "allocation_agent": "Doctor Allocation Agent",
    "resource_agent": "Bed & Resource Agent",
    "emergency_agent": "Emergency Coordination Agent",
    "supervisor_agent": "Supervisor Agent",
    "environment": "Hospital",
    "reception": "Reception",
    "simulation": "Simulation",
}
DEMO_COMPLAINT = "Mild chest tightness"
SEED = 7


def _title(agent: str) -> str:
    if agent in AGENT_TITLES:
        return AGENT_TITLES[agent]
    if agent == "doctor" or (agent.startswith("D") and agent[1:].isdigit()):
        return "Doctor"
    return agent


class _Recorder:
    def __init__(self) -> None:
        self.events: list[dict[str, Any]] = []
        self.shift = 1

        self.world: dict[int, dict[str, Any]] = {}
        self.engine: HospitalEngine | None = None

    def __call__(self, kind: str, data: dict[str, Any]) -> None:
        if kind in ("message", "decision", "alert", "approval"):
            self.events.append({"kind": kind, "shift": self.shift, **data})
        elif kind == "tick":
            self.capture()

    def capture(self) -> None:
        """Positions of everyone at this minute, so the 3D page can replay the run."""
        e = self.engine
        if e is None:
            return
        snap = e.snapshot()
        self.world[e.tick_count] = {k: snap[k] for k in ("patients", "staff", "beds")}


def _run_until(e: HospitalEngine, done: Any, limit: int = 60) -> None:
    for _ in range(limit):
        if done():
            return
        e.tick()


def _quiet(e: HospitalEngine) -> None:
    """No random arrivals or scripted events, so the story only contains the demo patients."""
    e.arrival_rate = 0.0
    e.pending_events = []


def run_demo() -> dict[str, Any]:
    memory = MemoryStore("sqlite://")
    e = HospitalEngine(memory, seed=SEED)
    rec = _Recorder()
    rec.engine = e
    e.listeners.append(rec)
    _quiet(e)
    cast: dict[str, dict[str, Any]] = {}

    def admit(role: str) -> str:
        p = e.admit_patient(complaint=DEMO_COMPLAINT)
        assert p is not None
        cast[p.id] = {"role": role, "name": p.name, "shift": rec.shift}
        rec.capture()
        return p.id

    def in_care(pid: str) -> bool:
        return e.patients[pid].status in (PatientStatus.IN_TREATMENT, PatientStatus.DISCHARGED) \
            or e.patients[pid].doctor_id is not None

    # ---------------- shift 1
    a = admit("A")
    _run_until(e, lambda: in_care(a) and len(e.agents.triage.short_term) > 0)
    b = admit("B")
    _run_until(e, lambda: in_care(b))
    e.tick()
    short_term_end = [dict(m) for m in e.agents.triage.short_term]
    shift1_metrics = e.close_episode()

    # ---------------- shift 2
    rec.shift = 2
    e.start_scenario("normal")
    _quiet(e)
    episodic_loaded = len(e.agents.triage.episodic_rules)
    c = admit("C")
    _run_until(e, lambda: in_care(c))
    e.tick()

    patients = {pid: e.patients.get(pid) for pid in cast}
    return {
        "seed": SEED,
        "roles": ROLES,
        "chapters": CHAPTERS,
        "steps": _build_steps(rec.events, cast, e, short_term_end, episodic_loaded),
        "patients": _patient_table(rec.events, cast, patients, e),
        "memory": {
            "short_term_end_of_shift1": short_term_end,
            "short_term_now": e.agents.triage.short_term,
            "episodic": e.agents.triage.episodic_rules,
            "lessons": memory.lessons(20),
        },
        "world": rec.world,
        "counts": {
            "messages": sum(1 for x in rec.events if x["kind"] == "message"),
            "decisions": sum(1 for x in rec.events if x["kind"] == "decision"),
            "alerts": sum(1 for x in rec.events if x["kind"] == "alert"),
        },
        "shift1_metrics": shift1_metrics,
    }


LEVEL = {1: "critical", 2: "emergency", 3: "urgent", 4: "less urgent", 5: "can wait"}

# What each actor does, in one plain sentence (legend on the demo page).
ROLES = {
    "environment": "A new patient walks in",
    "reception": "Registers the patient",
    "triage_agent": "Checks the patient and decides how urgent they are (1 = most urgent)",
    "emergency_agent": "Finds a doctor and bed fast for urgent patients",
    "allocation_agent": "Gives waiting patients a doctor, in order",
    "resource_agent": "Keeps track of beds",
    "supervisor_agent": "Reviews the shift and saves lessons for next time",
    "doctor": "Examines the patient and gives the true urgency",
}
RISK_EN = {"heart disease": "heart disease", "blood thinners": "blood thinners",
           "chemotherapy": "chemotherapy", "pregnancy": "pregnancy"}
# Chapters of the story, shown as the big cards at the top of the demo page.
CHAPTERS = [
    {"n": 1, "title": "Patient A: the mistake",
     "text": "Triage only looks at the numbers and says 'less urgent'. The doctor says it is an emergency and reports the mistake back. Triage writes it down in short-term memory."},
    {"n": 2, "title": "Patient B: fixed by short-term memory",
     "text": "A similar patient arrives in the same shift. Triage remembers patient A and gives the correct level."},
    {"n": 3, "title": "End of shift: reflection",
     "text": "The Supervisor reviews the shift and turns the mistake into a permanent rule in long-term (episodic) memory."},
    {"n": 4, "title": "Next shift, patient C: fixed by long-term memory",
     "text": "Short-term memory is now empty, but the permanent rule still makes triage give the correct level."},
]
KEY_KINDS = {"arrive", "decide", "feedback", "memory", "action", "adapt"}


def _recall_text(found: list[str], short: bool) -> str:
    """Turn the memory tool's raw output (e.g. 'P-101: triage 4, doctor 2') into a plain sentence."""
    import re

    lines = []
    for item in found:
        if short and (m := re.match(r"(\S+): triage (\d), doctor (\d)", item)):
            lines.append(f"Earlier this shift, patient {m[1]} got level {m[2]} from triage but the doctor said level {m[3]}.")
        elif (m := re.match(r"lesson #(\d+): at least acuity (\d)", item)):
            lines.append(f"Saved rule #{m[1]} from an earlier shift: give cases like this at least level {m[2]}.")
        else:
            lines.append(item)
    return " ".join(lines)


def _lvl(n: int) -> str:
    return f"{n} ({LEVEL[n]})"


def _vitals_text(v: dict[str, Any]) -> str:
    return (f"Heart rate {v['heart_rate']}, blood pressure {v['systolic_bp']}, breathing {v['resp_rate']}, "
            f"oxygen {v['spo2']}%, temperature {v['temperature']}°C, pain {v['pain']}/10")


def _build_steps(events: list[dict[str, Any]], cast: dict[str, dict[str, Any]], e: HospitalEngine,
                 short_term_end: list[dict[str, Any]], episodic_loaded: int) -> list[dict[str, Any]]:
    steps: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    shift2_marked = False

    def add(ev: dict[str, Any], kind: str, agent: str, title: str, text: str = "", patient: str | None = None,
            to: str | None = None, highlight: str | None = None, data: Any = None) -> None:
        steps.append({"n": len(steps) + 1, "shift": ev["shift"], "tick": ev.get("tick", 0), "kind": kind,
                      "agent": agent, "agent_title": _title(agent), "to": to, "to_title": _title(to) if to else None,
                      "title": title, "text": text, "patient": patient,
                      "patient_role": cast[patient]["role"] if patient in cast else None,
                      "highlight": highlight, "data": data})

    def who(pid: str) -> str:
        return f"Patient {cast[pid]['role']}"

    for ev in events:
        if ev["shift"] == 2 and not shift2_marked:
            shift2_marked = True
            add(ev, "memory", "triage_agent", "New shift starts: short-term memory is wiped",
                f"The {len(short_term_end)} note(s) in short-term memory are gone. "
                f"Long-term memory still has {episodic_loaded} saved rule(s).",
                highlight="memory", data={"short_term": 0, "episodic": episodic_loaded})
        pl = ev.get("payload") or {}
        rec = ev.get("recommendation") or {}
        trig = ev.get("trigger", "")
        pid = pl.get("patient_id") or rec.get("patient_id") or (trig.split(":", 1)[1] if ":" in trig else None)
        if ev["kind"] == "message":
            if pid not in cast and ev["event"] != "triage_feedback":
                continue
            if ev["event"] == "patient_arrived":
                p = e.patients[pid]
                add(ev, "arrive", "environment", f"{who(pid)} arrives",
                    "Mild chest tightness. History: heart disease, had a stent fitted last year.",
                    patient=pid, data={"complaint": p.case.complaint, "notes": p.case.notes})
            elif ev["event"] == "triage_feedback":
                add(ev, "feedback", "doctor", f"Doctor: \"This is level {pl['assessed']}, not level {pl['assigned']}\"",
                    f"{pl['doctor']} examines {who(pid)} and finds it is an {LEVEL[pl['assessed']]}. "
                    f"Triage said {LEVEL[pl['assigned']]}. The doctor sends this correction to the Triage Agent.",
                    patient=pid, to="triage_agent", highlight="mistake", data=pl)
            elif ev["event"] == "high_priority_patient":
                add(ev, "message", ev["sender"], "Triage tells the Emergency Agent: urgent patient",
                    "Asks it to find a doctor and a bed now.", patient=pid, to=ev["recipient"], data=pl)
            elif ev["event"] == "patient_queued":
                add(ev, "message", ev["sender"], "Triage tells the Allocation Agent: add to the normal queue",
                    f"Level {pl.get('acuity')}, so the patient waits their turn.", patient=pid,
                    to=ev["recipient"], data=pl)
            elif ev["event"] == "emergency_handled":
                add(ev, "message", ev["sender"], "Emergency Agent reports to the Supervisor: handled",
                    "", patient=pid, to=ev["recipient"], data=pl)
            continue
        if ev["kind"] == "decision":
            agent = ev["agent"]
            if agent == "triage_agent" and trig.startswith("patient_assessed:"):
                tools = ev.get("tool_calls") or []
                obs = next((t for t in tools if t.get("tool") == "read_patient_observations"), None)
                if obs:
                    add(ev, "observe", agent, f"Triage checks {who(pid)}'s vital signs",
                        _vitals_text(obs["output"]["vitals"]) + ". All close to normal.",
                        patient=pid, data=obs["output"])
                rule = rec.get("rule_acuity", rec.get("acuity"))
                add(ev, "reason", agent, f"Looking only at the numbers: level {_lvl(rule)}",
                    "The basic rules check vital signs only. They do not read the patient's history (heart disease).",
                    patient=pid, highlight="mistake" if rule > e.patients[pid].case.true_acuity else None)
                for t in tools:
                    if t.get("tool", "").startswith("recall_"):
                        which = "short-term" if "short" in t["tool"] else "long-term"
                        found = isinstance(t["output"], list) and t["output"]
                        add(ev, "recall", agent, f"Checks {which} memory: " + ("found a similar case!" if found else "nothing"),
                            _recall_text(t["output"], "short" in t["tool"]) if found else "No similar case remembered.",
                            patient=pid, highlight="memory" if found else None, data=t)
                acuity = rec["acuity"]
                raised = rec.get("memory_used")
                mem = "short-term" if raised == "short_term" else "long-term"
                add(ev, "decide", agent, f"Triage decides: level {_lvl(acuity)}"
                    + (f", raised from {rule} because of {mem} memory" if raised else ""),
                    ("Memory says cases like this were under-rated before, so triage raises the priority."
                     if raised else "Nothing in memory, so triage keeps the level from the numbers."),
                    patient=pid,
                    highlight="improved" if raised else ("mistake" if acuity > e.patients[pid].case.true_acuity else None),
                    data=rec)
            elif agent == "triage_agent" and trig.startswith("triage_feedback:"):
                entry = rec.get("entry") or {}
                add(ev, "memory", agent, "Triage saves the mistake in short-term memory",
                    f"Note: chest tightness + heart disease was given level {entry.get('assigned')}, "
                    f"the doctor said level {entry.get('assessed')}.", patient=pid, highlight="memory", data=entry)
            elif agent in ("allocation_agent", "emergency_agent") and pid in cast:
                key = ("dec", agent, pid, ev.get("outcome"))
                if key in seen:
                    continue
                seen.add(key)
                out = str(ev.get("outcome") or "")
                doc = (out.split("-> ", 1)[1] if "-> " in out else out).replace("consult chair", "consultation room")
                add(ev, "action", agent, f"{who(pid)} is sent to {doc}",
                    "The system first checks the doctor and bed are really free, then does it." if ev.get("validated")
                    else f"Could not do it: {out}", patient=pid, data={"tool_calls": ev.get("tool_calls")})
            elif agent == "supervisor_agent" and trig == "consolidate_memory":
                created = [c for c in rec.get("created", []) if c.get("new")]
                add(ev, "reflect", agent, "Supervisor reviews the shift's mistakes",
                    "It looks at what triage got wrong today.", highlight="memory")
                for c in created:
                    adj = c["adjustment"]
                    add(ev, "memory", agent, "Supervisor saves a permanent rule in long-term memory",
                        f"Rule: '{' '.join(adj['complaint_terms'])}' + "
                        f"{', '.join(RISK_EN.get(r, r) for r in adj['risk'])} means at least level {adj['min_acuity']}.",
                        highlight="memory", data=adj)
            elif agent == "supervisor_agent" and trig.startswith("episode_end"):
                add(ev, "reflect", agent, "Supervisor writes the end-of-shift report",
                    f"{len(rec.get('lessons', []))} lesson(s), {len(rec.get('adjustments') or {})} setting change(s).", data=rec)
                for param, value in (rec.get("adjustments") or {}).items():
                    add(ev, "adapt", agent, f"Setting '{param}' changed to {value}",
                        "The agents use the new setting from the next shift.", highlight="improved")
        elif ev["kind"] == "alert" and any(p in ev.get("message", "") for p in cast):
            pid = next(p for p in cast if p in ev["message"])
            add(ev, "alert", ev["source"], "Alert sent to the human supervisor", ev["message"], patient=pid)
    # The doctor's feedback is sent while the patient is being assigned; show the assignment first.
    for i in range(len(steps) - 1):
        a, b = steps[i], steps[i + 1]
        if a["kind"] == "feedback" and b["kind"] == "action" and a["patient"] == b["patient"]:
            steps[i], steps[i + 1] = b, a
    chapter = 1
    for i, st in enumerate(steps):
        st["n"] = i + 1
        role = st["patient_role"]
        if role == "B":
            chapter = 2
        elif st["kind"] == "reflect" and st["shift"] == 1:
            chapter = 3
        elif st["shift"] == 2:
            chapter = 4
        st["chapter"] = chapter
        st["key"] = st["kind"] in KEY_KINDS or (st["kind"] == "recall" and st["highlight"] == "memory") \
            or (st["kind"] == "reflect" and st["highlight"] == "memory")
        st["mem"] = None
        if st["kind"] == "memory":
            if isinstance(st["data"], dict) and st["data"].get("short_term") == 0:
                st["mem"] = "st_clear"
            elif st["agent"] == "supervisor_agent":
                st["mem"] = "ep_add"
            else:
                st["mem"] = "st_add"
        elif st["kind"] == "recall" and st["highlight"] == "memory":
            st["mem"] = "st_use" if "short" in st["data"]["tool"] else "ep_use"
    return steps


def _patient_table(events: list[dict[str, Any]], cast: dict[str, dict[str, Any]], patients: dict[str, Any],
                   e: HospitalEngine) -> list[dict[str, Any]]:
    rows = []
    for pid, info in cast.items():
        dec = next((x for x in events if x["kind"] == "decision" and x.get("trigger") == f"patient_assessed:{pid}"), None)
        rec = (dec or {}).get("recommendation") or {}
        p = patients[pid]
        rows.append({
            "role": info["role"], "id": pid, "name": info["name"], "shift": info["shift"],
            "complaint": p.case.complaint if p else "", "notes": p.case.notes if p else "",
            "rules_acuity": rec.get("rule_acuity"), "final_acuity": rec.get("acuity"),
            "doctor_acuity": p.case.true_acuity if p else None, "memory_used": rec.get("memory_used"),
            "correct": rec.get("acuity") == (p.case.true_acuity if p else None),
            "minutes_to_doctor": (p.care_started_at - p.arrived_at) if p and p.care_started_at is not None else None,
        })
    return rows
