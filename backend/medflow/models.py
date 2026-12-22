"""Shared domain models (Pydantic) for hospital state, agent messages and decisions."""

from __future__ import annotations

from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, Field


class Zone(str, Enum):
    ENTRANCE = "entrance"
    RECEPTION = "reception"
    WAITING = "waiting"
    TRIAGE = "triage"
    EMERGENCY = "emergency"
    WARD = "ward"
    PHARMACY = "pharmacy"
    OFFICE = "office"
    EXIT = "exit"


class PatientStatus(str, Enum):
    ARRIVING = "arriving"
    REGISTERING = "registering"
    WAITING_TRIAGE = "waiting_triage"
    IN_TRIAGE = "in_triage"
    WAITING_CARE = "waiting_care"
    IN_TREATMENT = "in_treatment"
    AT_PHARMACY = "at_pharmacy"
    DISCHARGED = "discharged"


# Simulated 5-level acuity scale (1 = most urgent). Academic simulation only.
ACUITY_LABELS = {
    1: "Resuscitation",
    2: "Emergent",
    3: "Urgent",
    4: "Less urgent",
    5: "Non-urgent",
}


class Vitals(BaseModel):
    heart_rate: int
    systolic_bp: int
    resp_rate: int
    spo2: int
    temperature: float
    pain: int = Field(ge=0, le=10)
    consciousness: Literal["alert", "voice", "pain", "unresponsive"] = "alert"


class PatientCase(BaseModel):
    """Synthetic presentation. `true_acuity` is the scenario ground truth."""

    complaint: str
    age: int
    vitals: Vitals
    notes: str = ""
    true_acuity: int


class Patient(BaseModel):
    id: str
    name: str
    sex: Literal["M", "F"] = "M"
    case: PatientCase
    status: PatientStatus = PatientStatus.ARRIVING
    zone: Zone = Zone.ENTRANCE
    slot: int = 0
    acuity: int | None = None
    triage_source: str | None = None
    arrived_at: int = 0
    triaged_at: int | None = None
    care_started_at: int | None = None
    discharged_at: int | None = None
    doctor_id: str | None = None
    bed_id: str | None = None
    timer: int = 0  # minutes remaining in current activity
    needs_medication: bool = False
    escalated: bool = False

    def wait_minutes(self, now: int) -> int:
        end = self.care_started_at if self.care_started_at is not None else now
        return max(0, end - self.arrived_at)


StaffRole = Literal["doctor", "nurse", "receptionist", "pharmacist", "administrator"]


class Staff(BaseModel):
    id: str
    name: str
    role: StaffRole
    department: Literal["emergency", "general", "triage", "reception", "pharmacy", "admin", "ward"]
    zone: Zone
    slot: int = 0
    available: bool = True  # on duty
    busy_with: str | None = None
    patients_seen: int = 0
    minutes_busy: int = 0
    task_timer: int = 0  # minutes left on current task


class Bed(BaseModel):
    id: str
    zone: Zone
    slot: int
    patient_id: str | None = None
    out_of_service: bool = False


class AgentMessage(BaseModel):
    id: int
    tick: int
    sender: str
    recipient: str
    event: str
    payload: dict[str, Any] = {}


class Decision(BaseModel):
    id: int
    tick: int
    agent: str
    trigger: str
    strategy: str
    tool_calls: list[dict[str, Any]] = []
    recommendation: dict[str, Any] = {}
    summary: str = ""
    validated: bool | None = None
    outcome: str | None = None


class Alert(BaseModel):
    id: int
    tick: int
    level: Literal["info", "warning", "critical"]
    source: str
    message: str
    requires_human: bool = False


class Approval(BaseModel):
    id: int
    tick: int
    action: str
    params: dict[str, Any] = {}
    requested_by: str
    reason: str
    status: Literal["pending", "approved", "rejected", "expired"] = "pending"
