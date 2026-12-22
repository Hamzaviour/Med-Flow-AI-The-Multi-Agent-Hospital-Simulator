"""The five demonstration scenarios plus a normal baseline day."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class ScheduledEvent:
    at: int  # minutes after scenario start
    kind: str  # inject_patient | doctor_off | doctor_on | beds_out | beds_in | arrival_rate | zaheen_alert
    params: dict = field(default_factory=dict)


@dataclass(frozen=True)
class Scenario:
    key: str
    title: str
    description: str
    duration: int
    arrival_rate: float  # patients per simulated minute
    events: tuple[ScheduledEvent, ...] = ()
    demonstrates: str = ""


SCENARIOS: dict[str, Scenario] = {
    s.key: s
    for s in [
        Scenario(
            key="normal",
            title="Normal day",
            description="Baseline arrivals with a typical acuity mix.",
            duration=120,
            arrival_rate=0.12,
            demonstrates="Baseline for comparison",
        ),
        Scenario(
            key="emergency_arrival",
            title="Emergency patient arrival",
            description="Three high-acuity patients arrive within three minutes, including crushing chest pain.",
            duration=60,
            arrival_rate=0.08,
            events=(
                ScheduledEvent(1, "inject_patient", {"complaint": "Crushing chest pain"}),
                ScheduledEvent(2, "inject_patient", {"complaint": "Major trauma"}),
                ScheduledEvent(3, "inject_patient", {"complaint": "Sudden weakness"}),
            ),
            demonstrates="Multi-agent coordination",
        ),
        Scenario(
            key="overcrowding",
            title="Hospital overcrowding",
            description="Arrivals quadruple for 30 minutes; the supervisor must detect congestion and redistribute.",
            duration=90,
            arrival_rate=0.12,
            events=(
                ScheduledEvent(0, "arrival_rate", {"rate": 0.8}),
                ScheduledEvent(30, "arrival_rate", {"rate": 0.12}),
            ),
            demonstrates="Planning and reflection",
        ),
        Scenario(
            key="doctor_unavailable",
            title="Doctor unavailability",
            description="An emergency doctor is called away mid-shift; the allocation agent must re-plan.",
            duration=90,
            arrival_rate=0.15,
            events=(
                ScheduledEvent(5, "inject_patient", {"complaint": "Crushing chest pain"}),
                ScheduledEvent(8, "doctor_off", {"doctor_id": "D1"}),
                ScheduledEvent(10, "inject_patient", {"complaint": "Severe allergic reaction"}),
                ScheduledEvent(60, "doctor_on", {"doctor_id": "D1"}),
            ),
            demonstrates="Autonomous decision-making",
        ),
        Scenario(
            key="bed_shortage",
            title="Bed shortage",
            description="Several beds go out of service for maintenance while urgent arrivals continue.",
            duration=90,
            arrival_rate=0.15,
            events=(
                ScheduledEvent(0, "beds_out", {"bed_ids": ["W1", "W2", "W3", "W4", "E4"]}),
                ScheduledEvent(4, "inject_patient", {"complaint": "Abdominal pain"}),
                ScheduledEvent(6, "inject_patient", {"complaint": "Persistent vomiting"}),
                ScheduledEvent(7, "inject_patient", {"complaint": "Fever and productive cough"}),
                ScheduledEvent(70, "beds_in", {"bed_ids": ["W1", "W2", "W3", "W4", "E4"]}),
            ),
            demonstrates="Resource optimization",
        ),
        Scenario(
            key="remote_supervision",
            title="Remote hospital supervision",
            description="A normal shift with an emergency mid-way; Zaheen pushes alerts and asks for approvals.",
            duration=90,
            arrival_rate=0.14,
            events=(
                ScheduledEvent(10, "inject_patient", {"complaint": "Collapsed in waiting room"}),
                ScheduledEvent(11, "inject_patient", {"complaint": "Crushing chest pain"}),
                ScheduledEvent(12, "zaheen_alert", {"message": "Emergency department occupancy has increased. "
                                                               "Review staffing recommendation."}),
            ),
            demonstrates="Zaheen integration",
        ),
    ]
}
