"""MedFlow MCP server for Zaheen (WhatsApp supervisory interface).

Zaheen is an *external* supervisor: these tools call the MedFlow REST API and the
hospital keeps running whether or not Zaheen is connected.

Run (stdio):  uv run python -m medflow.mcp_server
Env:          MEDFLOW_BACKEND_URL (default http://127.0.0.1:8100), MEDFLOW_API_KEY
"""

from __future__ import annotations

from typing import Any

import httpx
from mcp.server.mcpserver import MCPServer

from medflow import config

server = MCPServer(
    name="medflow",
    instructions=(
        "Tools for supervising the MedFlow AI hospital simulation (all patients are fictional). "
        "Read tools are safe to call any time. State-changing commands are two-step: request_action creates "
        "an approval, and confirm_action executes it. Only call confirm_action after the administrator has "
        "explicitly said yes in this conversation, quoting the approval id back to them first."
    ),
)


def _client() -> httpx.Client:
    return httpx.Client(base_url=config.BACKEND_URL, headers={"X-MedFlow-Key": config.API_KEY}, timeout=20)


def _get(path: str, **params: Any) -> Any:
    with _client() as c:
        r = c.get(path, params=params)
        r.raise_for_status()
        return r.json()


def _post(path: str, body: dict[str, Any] | None = None) -> Any:
    with _client() as c:
        r = c.post(path, json=body or {})
        if r.status_code >= 400:
            return {"error": r.json().get("detail", r.text)}
        return r.json()


@server.tool()
def hospital_status() -> dict[str, Any]:
    """Live hospital overview: active, emergency and waiting patients, free doctors and beds, ED activity,
    pending approvals and anything needing supervisor attention."""
    return _get("/api/zaheen/status")


@server.tool()
def emergency_patients() -> list[dict[str, Any]]:
    """High-priority (acuity 1-2) patients currently in the hospital. Patient details are redacted unless the
    backend allows sharing them."""
    return _get("/api/zaheen/emergency-patients")


@server.tool()
def available_doctors() -> dict[str, Any]:
    """Doctors with department, duty status, workload, and the allocation agent's current recommendation."""
    return _get("/api/zaheen/doctors")


@server.tool()
def bed_availability() -> dict[str, Any]:
    """Free, total and out-of-service beds for the emergency department and the general ward."""
    return _get("/api/zaheen/beds")


@server.tool()
def doctor_workload() -> list[dict[str, Any]]:
    """Workload summary per doctor (patients seen and minutes busy)."""
    data = _get("/api/zaheen/doctors")
    return sorted(data["doctors"], key=lambda d: -d["minutes_busy"])


@server.tool()
def daily_report() -> dict[str, Any]:
    """Operational report from the supervisor agent: metrics, doctor activity, escalations, recent lessons
    and the last reflection."""
    return _get("/api/report")


@server.tool()
def recent_agent_decisions(agent: str | None = None, limit: int = 10) -> list[dict[str, Any]]:
    """Latest decisions by the AI agents (triage_agent, allocation_agent, resource_agent, emergency_agent,
    supervisor_agent), with tool calls and outcomes."""
    return _get("/api/decisions", **({"agent": agent} if agent else {}), limit=limit)


@server.tool()
def new_alerts(since_id: int = 0) -> list[dict[str, Any]]:
    """Critical alerts and items needing a human since `since_id`. Poll this to push WhatsApp notifications;
    remember the largest id you have sent."""
    return _get("/api/zaheen/notifications", since=since_id)


@server.tool()
def list_scenarios() -> list[dict[str, Any]]:
    """Predefined simulation scenarios that can be run."""
    return _get("/api/scenarios")


@server.tool()
def request_action(action: str, scenario: str | None = None, doctor_id: str | None = None) -> dict[str, Any]:
    """Step 1 of a state-changing command. Creates a pending approval and returns its id; nothing changes yet.
    action: pause | resume | run_scenario (needs scenario) | call_in_doctor | open_second_triage |
    enable_ed_overflow."""
    params: dict[str, Any] = {}
    if scenario:
        params["scenario"] = scenario
    if doctor_id:
        params["doctor_id"] = doctor_id
    return _post("/api/zaheen/request-action", {"action": action, "params": params})


@server.tool()
def pending_approvals() -> list[dict[str, Any]]:
    """Approvals waiting for the administrator (from agents or from request_action)."""
    return _get("/api/approvals")


@server.tool()
def confirm_action(approval_id: int, approve: bool) -> dict[str, Any]:
    """Step 2: approve or reject a pending approval. Only call after the administrator explicitly confirmed."""
    return _post(f"/api/approvals/{approval_id}", {"approve": approve, "by": "administrator via Zaheen"})


def main() -> None:
    server.run("stdio")


if __name__ == "__main__":
    main()
