"""Agent 3 - Bed & Resource Management Agent."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from medflow.models import PatientStatus, Zone

if TYPE_CHECKING:
    from medflow.sim.engine import HospitalEngine


class ResourceAgent:
    name = "resource_agent"

    def __init__(self, engine: HospitalEngine) -> None:
        self.engine = engine
        self._warned: set[str] = set()

    def beds_for_planning(self) -> list[dict[str, Any]]:
        return [{"id": b.id, "zone": b.zone.value} for b in self.engine.free_beds()]

    def overflow_allowed(self) -> bool:
        """Acuity-3 patients may use ED beds only while ED pressure is low and one ED bed stays free."""
        e = self.engine
        return (e.occupancy(Zone.EMERGENCY) < e.policy["ed_bed_overflow_limit"]
                and len(e.free_beds(Zone.EMERGENCY)) >= 2)

    def find_bed(self, acuity: int) -> dict[str, Any]:
        e = self.engine
        preferred = Zone.EMERGENCY if acuity <= 2 else Zone.WARD
        beds = e.free_beds(preferred)
        if not beds and acuity == 3 and self.overflow_allowed():
            beds = e.free_beds(Zone.EMERGENCY)
        return {"bed_id": beds[0].id if beds else None, "zone": preferred.value,
                "free": [b.id for b in e.free_beds()]}

    def step(self) -> None:
        e = self.engine
        if e.tick_count % 3:
            return
        ed = e.occupancy(Zone.EMERGENCY)
        ward = e.occupancy(Zone.WARD)
        key = f"ed>{e.policy['ed_capacity_warning']}"
        if ed >= e.policy["ed_capacity_warning"]:
            if key not in self._warned:
                self._warned.add(key)
                e.alert("warning", self.name, f"Emergency department beds {ed:.0%} occupied")
                e.send(self.name, "supervisor_agent", "capacity_warning", zone="emergency", occupancy=ed)
        else:
            self._warned.discard(key)
        waiting_urgent = [p for p in e.patients.values()
                          if p.status == PatientStatus.WAITING_CARE and p.acuity == 3 and p.bed_id is None]
        if ward >= 1.0 and len(waiting_urgent) >= 2 and e.policy["ed_bed_overflow_limit"] < 0.9:
            e.log_decision(
                self.name, "ward_full", "rules",
                f"Ward is full with {len(waiting_urgent)} urgent patients waiting; recommending ED bed overflow.",
                recommendation={"action": "enable_ed_overflow", "limit": 0.9},
                tool_calls=[{"tool": "check_bed_availability", "output": {"ward_occupancy": ward,
                                                                           "ed_occupancy": ed}}],
            )
            e.request_approval("enable_ed_overflow", {"limit": 0.9}, self.name,
                               f"Ward full; allow urgent patients to use free ED beds ({len(waiting_urgent)} waiting)")
