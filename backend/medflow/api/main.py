"""FastAPI backend: REST + WebSocket for the dashboard, 3D world and Zaheen (via MCP)."""

from __future__ import annotations

import asyncio
import json
from contextlib import asynccontextmanager
from typing import Any

from fastapi import Depends, FastAPI, Header, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from medflow import config
from medflow.eval import runner
from medflow.memory.store import MemoryStore
from medflow.models import ACUITY_LABELS, PatientStatus
from medflow.reasoning import llm, techniques
from medflow.sim.engine import HospitalEngine
from medflow.sim.scenarios import SCENARIOS

memory = MemoryStore()
engine = HospitalEngine(memory)


class Hub:
    """Fan-out of simulation events to WebSocket clients."""

    def __init__(self) -> None:
        self.clients: set[WebSocket] = set()
        self.buffer: list[dict[str, Any]] = []

    def on_event(self, kind: str, data: dict[str, Any]) -> None:
        if kind != "tick":
            self.buffer.append({"kind": kind, "data": data})

    async def flush(self) -> None:
        events, self.buffer = self.buffer, []
        if not self.clients:
            return
        payload = json.dumps({"type": "tick", "state": engine.snapshot(), "events": events}, default=str)
        dead = []
        for ws in self.clients:
            try:
                await ws.send_text(payload)
            except Exception:  # noqa: BLE001
                dead.append(ws)
        for ws in dead:
            self.clients.discard(ws)


hub = Hub()
engine.listeners.append(hub.on_event)
tick_seconds = config.TICK_SECONDS


async def sim_loop() -> None:
    while True:
        try:
            engine.tick()
            await hub.flush()
        except Exception as exc:  # noqa: BLE001 - keep the hospital running
            engine.alert("warning", "simulation", f"Tick error: {exc}")
        await asyncio.sleep(tick_seconds)


@asynccontextmanager
async def lifespan(_: FastAPI):
    task = asyncio.create_task(sim_loop())
    engine.start_scenario("normal")
    yield
    task.cancel()


app = FastAPI(title="MedFlow AI", version="0.1.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=config.CORS_ORIGINS, allow_methods=["*"], allow_headers=["*"])


def require_key(x_medflow_key: str | None = Header(default=None)) -> str:
    if x_medflow_key != config.API_KEY:
        raise HTTPException(status_code=401, detail="Missing or invalid X-MedFlow-Key")
    return x_medflow_key


# ------------------------------------------------------------------ read
@app.get("/api/health")
def health() -> dict[str, Any]:
    return {"ok": True, "tick": engine.tick_count, "llm_available": llm.available(), "model": llm.model_name(), "llm_provider": llm.provider()}


@app.get("/api/state")
def state() -> dict[str, Any]:
    return engine.snapshot()


@app.get("/api/metrics")
def metrics() -> dict[str, Any]:
    return {"current": engine.metrics(), "history": list(engine.metrics_history)}


@app.get("/api/agents")
def agents() -> list[dict[str, Any]]:
    return engine.agents.status()


@app.get("/api/decisions")
def decisions(agent: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
    rows = [d.model_dump() for d in engine.decisions if agent is None or d.agent == agent]
    return rows[-limit:][::-1]


@app.get("/api/messages")
def messages(limit: int = 80) -> list[dict[str, Any]]:
    return [m.model_dump() for m in list(engine.messages)[-limit:]][::-1]


@app.get("/api/alerts")
def alerts(limit: int = 50) -> list[dict[str, Any]]:
    return [a.model_dump() for a in list(engine.alerts)[-limit:]][::-1]


@app.get("/api/approvals")
def approvals(status: str | None = "pending") -> list[dict[str, Any]]:
    return [a.model_dump() for a in engine.approvals.values() if status is None or a.status == status]


@app.get("/api/report")
def report() -> dict[str, Any]:
    return engine.agents.supervisor.report()


@app.get("/api/scenarios")
def scenarios() -> list[dict[str, Any]]:
    return [{"key": s.key, "title": s.title, "description": s.description, "duration": s.duration,
             "demonstrates": s.demonstrates} for s in SCENARIOS.values()]


@app.get("/api/memory/lessons")
def lessons() -> list[dict[str, Any]]:
    return memory.lessons(30)


@app.get("/api/memory/episodes")
def episodes() -> list[dict[str, Any]]:
    return memory.episodes(50)


@app.get("/api/memory/policy")
def policy() -> dict[str, Any]:
    return {"stored": memory.policy(), "active": engine.policy}


@app.get("/api/memory/agents")
def agent_memory() -> list[dict[str, Any]]:
    return memory.agent_stats()


@app.get("/api/demo/story")
def demo_story() -> dict[str, Any]:
    """Practical demonstration: a fresh, seeded two-shift run narrated step by step (read-only, in-memory DB)."""
    from medflow.demo import run_demo

    return run_demo()


@app.get("/api/techniques")
def technique_list() -> dict[str, Any]:
    return {"triage": ["rules", *techniques.TRIAGE_TECHNIQUES], "allocation": ["rules", *techniques.ALLOCATION_TECHNIQUES],
            "reflection": ["reflection"], "llm_available": llm.available(), "model": llm.model_name(), "llm_provider": llm.provider()}


@app.get("/api/evaluations")
def evaluations() -> list[dict[str, Any]]:
    return memory.evaluations()


@app.get("/api/evaluate/jobs/{job_id}")
def job(job_id: str) -> dict[str, Any]:
    if job_id not in runner.JOBS:
        raise HTTPException(404, "unknown job")
    return runner.JOBS[job_id]


# --------------------------------------------------------------- commands
class ScenarioRun(BaseModel):
    fresh: bool = False


class InjectPatient(BaseModel):
    complaint: str | None = None
    acuity: int | None = Field(default=None, ge=1, le=5)


class Strategy(BaseModel):
    strategy: str


class Resolve(BaseModel):
    approve: bool
    by: str = "dashboard"


class Speed(BaseModel):
    tick_seconds: float = Field(ge=0.1, le=10)


class Availability(BaseModel):
    available: bool


@app.post("/api/sim/pause", dependencies=[Depends(require_key)])
def pause() -> dict[str, str]:
    return {"result": engine.execute_action("pause", {}, by="admin")}


@app.post("/api/sim/resume", dependencies=[Depends(require_key)])
def resume() -> dict[str, str]:
    return {"result": engine.execute_action("resume", {}, by="admin")}


@app.post("/api/sim/reset", dependencies=[Depends(require_key)])
def reset() -> dict[str, Any]:
    strategy = engine.agents.triage.strategy
    engine.reset()
    engine.agents.triage.strategy = strategy
    engine.start_scenario("normal")
    return engine.snapshot()


@app.post("/api/sim/speed", dependencies=[Depends(require_key)])
def speed(body: Speed) -> dict[str, float]:
    global tick_seconds
    tick_seconds = body.tick_seconds
    return {"tick_seconds": tick_seconds}


@app.post("/api/scenarios/{key}/run", dependencies=[Depends(require_key)])
def run_scenario(key: str, body: ScenarioRun) -> dict[str, Any]:
    if key not in SCENARIOS:
        raise HTTPException(404, "unknown scenario")
    strategy = engine.agents.triage.strategy
    engine.start_scenario(key, fresh=body.fresh)
    engine.agents.triage.strategy = strategy
    return {"result": f"Scenario started: {SCENARIOS[key].title}", "run_id": engine.run_id}


@app.post("/api/patients", dependencies=[Depends(require_key)])
def inject_patient(body: InjectPatient) -> dict[str, Any]:
    try:
        patient = engine.admit_patient(complaint=body.complaint, acuity=body.acuity)
    except KeyError:
        raise HTTPException(400, "no case template matches that complaint") from None
    if patient is None:
        raise HTTPException(409, "hospital at simulation capacity")
    return patient.model_dump(mode="json")


@app.post("/api/triage/strategy", dependencies=[Depends(require_key)])
def set_strategy(body: Strategy) -> dict[str, Any]:
    allowed = ["rules", *techniques.TRIAGE_TECHNIQUES]
    if body.strategy not in allowed:
        raise HTTPException(400, f"strategy must be one of {allowed}")
    if body.strategy != "rules" and not llm.available():
        raise HTTPException(400, "LLM not configured: set ANTHROPIC_API_KEY, or install Claude Code and run `claude login`")
    engine.agents.triage.strategy = body.strategy
    return {"strategy": body.strategy}


@app.post("/api/approvals/{approval_id}", dependencies=[Depends(require_key)])
def resolve(approval_id: int, body: Resolve) -> dict[str, Any]:
    try:
        return engine.resolve_approval(approval_id, body.approve, by=body.by).model_dump()
    except KeyError:
        raise HTTPException(404, "unknown approval") from None


@app.post("/api/doctors/{doctor_id}/availability", dependencies=[Depends(require_key)])
def doctor_availability(doctor_id: str, body: Availability) -> dict[str, Any]:
    if doctor_id not in engine.staff or engine.staff[doctor_id].role != "doctor":
        raise HTTPException(404, "unknown doctor")
    engine.set_doctor_availability(doctor_id, body.available)
    return engine.staff[doctor_id].model_dump(mode="json")


@app.post("/api/memory/policy/reset", dependencies=[Depends(require_key)])
def reset_policy() -> dict[str, float]:
    memory.reset_policy()
    engine.policy = memory.policy()
    return engine.policy


class EvalRequest(BaseModel):
    techniques: list[str] | None = None
    limit: int | None = None
    repeats: int = Field(default=1, ge=1, le=5)


class ReflectionSimRequest(BaseModel):
    scenario: str = "overcrowding"
    seeds: list[int] = [1, 2, 3, 4, 5]


def _need_llm(selected: list[str]) -> None:
    if any(t != "rules" for t in selected) and not llm.available():
        raise HTTPException(400, "LLM not configured: set ANTHROPIC_API_KEY, or install Claude Code and run `claude login`. "
                                 "Only the 'rules' baseline can run without it.")


def _spawn(job: dict[str, Any], coro: Any) -> None:
    async def wrapped() -> None:
        try:
            await coro
            job["status"] = "done"
        except Exception as exc:  # noqa: BLE001
            job["status"], job["error"] = "failed", str(exc)

    asyncio.get_running_loop().create_task(wrapped())


@app.post("/api/evaluate/triage", dependencies=[Depends(require_key)])
async def evaluate_triage(body: EvalRequest) -> dict[str, Any]:
    selected = body.techniques or ["rules", *techniques.TRIAGE_TECHNIQUES]
    unknown = set(selected) - {"rules", *techniques.TRIAGE_TECHNIQUES}
    if unknown:
        raise HTTPException(400, f"unknown techniques {sorted(unknown)}")
    _need_llm(selected)
    job = runner.new_job("triage")
    _spawn(job, runner.run_triage_eval(job, memory, selected, body.limit, body.repeats))
    return job


@app.post("/api/evaluate/comparison", dependencies=[Depends(require_key)])
async def evaluate_comparison(body: EvalRequest) -> dict[str, Any]:
    """Assignment table: every technique on the same 12 held-out cases, `repeats` times (cached)."""
    selected = body.techniques or runner.COMPARISON_TECHNIQUES
    unknown = set(selected) - set(runner.COMPARISON_TECHNIQUES)
    if unknown:
        raise HTTPException(400, f"unknown techniques {sorted(unknown)}")
    _need_llm(selected)
    job = runner.new_job("comparison")
    _spawn(job, runner.run_comparison(job, memory, selected, repeats=max(body.repeats, 1)))
    return job


@app.post("/api/evaluate/allocation", dependencies=[Depends(require_key)])
async def evaluate_allocation(body: EvalRequest) -> dict[str, Any]:
    selected = body.techniques or ["rules", *techniques.ALLOCATION_TECHNIQUES]
    unknown = set(selected) - {"rules", *techniques.ALLOCATION_TECHNIQUES}
    if unknown:
        raise HTTPException(400, f"unknown techniques {sorted(unknown)}")
    _need_llm(selected)
    job = runner.new_job("allocation")
    _spawn(job, runner.run_allocation_eval(job, memory, selected))
    return job


@app.post("/api/evaluate/reflection", dependencies=[Depends(require_key)])
async def evaluate_reflection() -> dict[str, Any]:
    _need_llm(["reflection"])
    job = runner.new_job("reflection")
    _spawn(job, runner.run_reflection_triage_eval(job, memory))
    return job


@app.post("/api/evaluate/reflection-sim", dependencies=[Depends(require_key)])
async def evaluate_reflection_sim(body: ReflectionSimRequest) -> dict[str, Any]:
    if body.scenario not in SCENARIOS:
        raise HTTPException(404, "unknown scenario")
    result = await asyncio.to_thread(runner.run_reflection_sim, body.scenario, body.seeds[:10])
    memory.record_eval("reflection-sim", "reflection (rules)", "rules",
                       {"before": result["before"], "after": result["after"], "lessons": result["lessons"]}, [result])
    return result


# ------------------------------------------------------------ Zaheen views
def _patient_view(p: Any) -> dict[str, Any]:
    view = {"id": p.id, "acuity": p.acuity, "acuity_label": ACUITY_LABELS.get(p.acuity or 0),
            "status": p.status.value, "waited_min": p.wait_minutes(engine.tick_count)}
    if config.ZAHEEN_SHARE_PATIENT_DETAILS:
        view.update(name=p.name, complaint=p.case.complaint)
    return view


@app.get("/api/zaheen/status", dependencies=[Depends(require_key)])
def zaheen_status() -> dict[str, Any]:
    m = engine.metrics()
    ed = m["ed_occupancy"]
    activity = "High" if ed >= 0.75 or m["emergency_patients"] >= 3 else "Moderate" if ed >= 0.4 else "Low"
    needs_attention = [a.message for a in list(engine.alerts)[-20:] if a.requires_human]
    return {
        "scenario": engine.scenario.title,
        "paused": engine.paused,
        "sim_minute": engine.tick_count,
        "total_active_patients": m["active_patients"],
        "emergency_patients": m["emergency_patients"],
        "waiting_patients": m["waiting_patients"],
        "average_wait_min": m["avg_current_wait"],
        "available_doctors": m["available_doctors"],
        "available_beds": m["available_beds"],
        "emergency_department_activity": activity,
        "pending_approvals": [a.model_dump() for a in engine.approvals.values() if a.status == "pending"],
        "needs_attention": needs_attention[-3:],
    }


@app.get("/api/zaheen/emergency-patients", dependencies=[Depends(require_key)])
def zaheen_emergency() -> list[dict[str, Any]]:
    return [_patient_view(p) for p in engine.patients.values()
            if p.acuity is not None and p.acuity <= 2 and p.status != PatientStatus.DISCHARGED]


@app.get("/api/zaheen/doctors", dependencies=[Depends(require_key)])
def zaheen_doctors() -> dict[str, Any]:
    doctors = [{"id": d.id, "name": d.name, "department": d.department, "on_duty": d.available,
                "free": d.available and d.busy_with is None, "patients_seen": d.patients_seen,
                "minutes_busy": d.minutes_busy} for d in engine.staff.values() if d.role == "doctor"]
    recommendation = None
    critical = [p for p in engine.waiting_queue() if (p.acuity or 5) <= 2]
    if critical:
        doc = engine.agents.allocation.find_doctor(critical[0])
        if doc:
            recommendation = f"Allocation agent recommends {doc['name']} for {critical[0].id} (acuity {critical[0].acuity})"
    return {"doctors": doctors, "recommendation": recommendation}


@app.get("/api/zaheen/beds", dependencies=[Depends(require_key)])
def zaheen_beds() -> dict[str, Any]:
    beds = list(engine.beds.values())
    return {
        "emergency": {"free": [b.id for b in engine.free_beds() if b.zone.value == "emergency"],
                      "total": sum(1 for b in beds if b.zone.value == "emergency"),
                      "occupancy": engine.metrics()["ed_occupancy"]},
        "ward": {"free": [b.id for b in engine.free_beds() if b.zone.value == "ward"],
                 "total": sum(1 for b in beds if b.zone.value == "ward"),
                 "occupancy": engine.metrics()["ward_occupancy"]},
        "out_of_service": [b.id for b in beds if b.out_of_service],
    }


@app.get("/api/zaheen/notifications", dependencies=[Depends(require_key)])
def zaheen_notifications(since: int = 0) -> list[dict[str, Any]]:
    """Alerts worth pushing to WhatsApp: critical, or needing a human. Poll with the last seen id."""
    return [a.model_dump() for a in engine.alerts
            if a.id > since and (a.level == "critical" or a.requires_human)]


# --------------------------------------------------------------- websocket
@app.websocket("/ws")
async def ws(websocket: WebSocket) -> None:
    await websocket.accept()
    hub.clients.add(websocket)
    await websocket.send_text(json.dumps({"type": "tick", "state": engine.snapshot(), "events": []}, default=str))
    try:
        while True:
            await websocket.receive_text()  # keepalive; commands go through REST
    except WebSocketDisconnect:
        hub.clients.discard(websocket)


ZAHEEN_ACTIONS = {"pause", "resume", "run_scenario", "call_in_doctor", "open_second_triage", "enable_ed_overflow"}


class ActionRequest(BaseModel):
    action: str
    params: dict[str, Any] = {}
    reason: str = "Requested by administrator via Zaheen"


@app.post("/api/zaheen/request-action", dependencies=[Depends(require_key)])
def zaheen_request_action(body: ActionRequest) -> dict[str, Any]:
    """High-impact commands from WhatsApp become approvals; nothing executes until confirmed."""
    if body.action not in ZAHEEN_ACTIONS:
        raise HTTPException(400, f"action must be one of {sorted(ZAHEEN_ACTIONS)}")
    if body.action == "run_scenario" and body.params.get("scenario") not in SCENARIOS:
        raise HTTPException(400, f"params.scenario must be one of {sorted(SCENARIOS)}")
    approval = engine.request_approval(body.action, body.params, "zaheen", body.reason)
    return approval.model_dump()
