# Simulation trace: `overcrowding` scenario, seed 3

90 ticks (simulated minutes). 229 agent messages, 70 logged decisions, 9 alerts, 2 approval requests (auto-approved for this log).

## Communication: message types

| Event | Count |
|---|---|
| `patient_arrived` | 34 |
| `patient_registered` | 34 |
| `find_available_doctor` | 28 |
| `check_bed_availability` | 28 |
| `escort_patient` | 22 |
| `doctor_released` | 17 |
| `patient_queued` | 14 |
| `treatment_complete` | 13 |
| `escalation` | 13 |
| `high_priority_patient` | 8 |
| `emergency_handled` | 7 |
| `bed_assigned` | 6 |
| `triage_feedback` | 2 |
| `capacity_warning` | 2 |
| `staff_added` | 1 |

## Communication: sender → recipient

| Channel | Count |
|---|---|
| environment → reception | 34 |
| reception → triage_agent | 34 |
| emergency_agent → allocation_agent | 28 |
| emergency_agent → resource_agent | 28 |
| emergency_agent → supervisor_agent | 20 |
| allocation_agent → nurse_agent | 15 |
| triage_agent → allocation_agent | 14 |
| care_team → supervisor_agent | 13 |
| triage_agent → emergency_agent | 8 |
| emergency_agent → nurse_agent | 7 |
| allocation_agent → resource_agent | 6 |
| D3 → allocation_agent | 6 |
| D4 → allocation_agent | 5 |
| D5 → allocation_agent | 3 |
| resource_agent → supervisor_agent | 2 |

## First 40 messages (direct messaging)

```
t=  2       environment → reception        patient_arrived        {"patient_id": "P-101"}
t=  3       environment → reception        patient_arrived        {"patient_id": "P-102"}
t=  4       environment → reception        patient_arrived        {"patient_id": "P-103"}
t=  4       environment → reception        patient_arrived        {"patient_id": "P-104"}
t=  4         reception → triage_agent     patient_registered     {"patient_id": "P-101"}
t=  5       environment → reception        patient_arrived        {"patient_id": "P-105"}
t=  5       environment → reception        patient_arrived        {"patient_id": "P-106"}
t=  5         reception → triage_agent     patient_registered     {"patient_id": "P-102"}
t=  6       environment → reception        patient_arrived        {"patient_id": "P-107"}
t=  6       environment → reception        patient_arrived        {"patient_id": "P-108"}
t=  6         reception → triage_agent     patient_registered     {"patient_id": "P-103"}
t=  7         reception → triage_agent     patient_registered     {"patient_id": "P-104"}
t=  7      triage_agent → allocation_agent patient_queued         {"patient_id": "P-101", "acuity": 3}
t=  7  allocation_agent → nurse_agent      escort_patient         {"patient_id": "P-101", "bed_id": "W1", "nurse_id": "N3"}
t=  7                D3 → triage_agent     triage_feedback        {"patient_id": "P-101", "assigned": 3, "assessed": 4, "doctor": "Dr. Sara"}
t=  7  allocation_agent → resource_agent   bed_assigned           {"bed_id": "W1", "patient_id": "P-101"}
t=  8       environment → reception        patient_arrived        {"patient_id": "P-109"}
t=  8       environment → reception        patient_arrived        {"patient_id": "P-110"}
t=  8         reception → triage_agent     patient_registered     {"patient_id": "P-105"}
t=  9         reception → triage_agent     patient_registered     {"patient_id": "P-106"}
t= 10         reception → triage_agent     patient_registered     {"patient_id": "P-107"}
t= 11       environment → reception        patient_arrived        {"patient_id": "P-111"}
t= 11       environment → reception        patient_arrived        {"patient_id": "P-112"}
t= 11         reception → triage_agent     patient_registered     {"patient_id": "P-108"}
t= 11      triage_agent → emergency_agent  high_priority_patient  {"patient_id": "P-102", "department": "Emergency", "priority": "high", "requested_actions"
t= 11   emergency_agent → allocation_agent find_available_doctor  {"patient_id": "P-102"}
t= 11   emergency_agent → resource_agent   check_bed_availability {"patient_id": "P-102", "zone": "emergency"}
t= 11   emergency_agent → nurse_agent      escort_patient         {"patient_id": "P-102", "bed_id": "E1", "nurse_id": "N2"}
t= 11   emergency_agent → supervisor_agent emergency_handled      {"patient_id": "P-102"}
t= 12       environment → reception        patient_arrived        {"patient_id": "P-113"}
t= 12       environment → reception        patient_arrived        {"patient_id": "P-114"}
t= 12         reception → triage_agent     patient_registered     {"patient_id": "P-109"}
t= 13       environment → reception        patient_arrived        {"patient_id": "P-115"}
t= 13         reception → triage_agent     patient_registered     {"patient_id": "P-110"}
t= 14       environment → reception        patient_arrived        {"patient_id": "P-116"}
t= 14       environment → reception        patient_arrived        {"patient_id": "P-117"}
t= 14         reception → triage_agent     patient_registered     {"patient_id": "P-111"}
t= 15         reception → triage_agent     patient_registered     {"patient_id": "P-112"}
t= 15      triage_agent → emergency_agent  high_priority_patient  {"patient_id": "P-108", "department": "Emergency", "priority": "high", "requested_actions"
t= 15   emergency_agent → allocation_agent find_available_doctor  {"patient_id": "P-108"}
```

## Request–response: approvals

- t=15 `open_second_triage` requested by supervisor_agent: 9 patients waiting for triage; open a second triage station → **approved**
- t=40 `call_in_doctor` requested by emergency_agent: Call in on-call emergency doctor for P-125 (acuity 2) → **approved**

## Decisions with observation / action traces (sample)

### t=11 · emergency_agent · strategy `react (rules)`
Emergency workflow for P-102: P-102 -> Dr. Ahmed, bed E1  
```json
[
 {
  "type": "thought",
  "text": "P-102 is acuity 2; needs an emergency doctor and bed."
 },
 {
  "type": "action",
  "tool": "find_available_doctor",
  "input": {
   "patient_id": "P-102"
  }
 },
 {
  "type": "observation",
  "output": {
   "id": "D1",
   "name": "Dr. Ahmed",
   "department": "emergency",
   "workload": 0
  }
 },
 {
  "type": "action",
  "tool": "check_bed_availability",
  "input": {
   "zone": "emergency"
  }
 },
 {
  "type": "observation",
  "output": {
   "bed_id": "E1",
   "zone": "emergency",
   "free": [
    "E1",
    "E2",
    "E3",
    "E4",
    "W2",
    "W3",
    "W4",
    "W5",
    "W6"
   ]
  }
 },
 {
  "type": "observation",
  "tool": "engine.validate_and_execute",
  "output": "P-102 -> Dr. Ahmed, bed E1"
 }
]
```
### t=15 · emergency_agent · strategy `react (rules)`
Emergency workflow for P-108: P-108 -> Dr. Omar, bed E2  
```json
[
 {
  "type": "thought",
  "text": "P-108 is acuity 2; needs an emergency doctor and bed."
 },
 {
  "type": "action",
  "tool": "find_available_doctor",
  "input": {
   "patient_id": "P-108"
  }
 },
 {
  "type": "observation",
  "output": {
   "id": "D2",
   "name": "Dr. Omar",
   "department": "emergency",
   "workload": 0
  }
 },
 {
  "type": "action",
  "tool": "check_bed_availability",
  "input": {
   "zone": "emergency"
  }
 },
 {
  "type": "observation",
  "output": {
   "bed_id": "E2",
   "zone": "emergency",
   "free": [
    "E2",
    "E3",
    "E4",
    "W2",
    "W3",
    "W4",
    "W5",
    "W6"
   ]
  }
 },
 {
  "type": "observation",
  "tool": "engine.validate_and_execute",
  "output": "P-108 -> Dr. Omar, bed E2"
 }
]
```
### t=15 · supervisor_agent · strategy `rules`
Queue above threshold; recommending resource redistribution  
```json
[
 {
  "tool": "get_hospital_metrics",
  "output": {
   "tick": 15,
   "active_patients": 17,
   "waiting_patients": 12,
   "emergency_patients": 2,
   "in_treatment": 3,
   "avg_current_wait": 6.4,
   "available_doctors": 1,
   "on_duty_doctors": 4,
   "available_beds": 7,
   "ed_occupancy": 0.5,
   "ward_occupancy": 0.17,
   "discharged": 0,
   "pending_approvals": 0
  }
 }
]
```
### t=31 · emergency_agent · strategy `react (rules)`
P-122 queued at highest priority; missing emergency doctor  
```json
[
 {
  "type": "thought",
  "text": "P-122 is acuity 2; needs an emergency doctor and bed."
 },
 {
  "type": "action",
  "tool": "find_available_doctor",
  "input": {
   "patient_id": "P-122"
  }
 },
 {
  "type": "observation",
  "output": "no suitable doctor free"
 },
 {
  "type": "action",
  "tool": "check_bed_availability",
  "input": {
   "zone": "emergency"
  }
 },
 {
  "type": "observation",
  "output": {
   "bed_id": "E3",
   "zone": "emergency",
   "free": [
    "E3",
    "E4",
    "W3",
    "W4",
    "W5",
    "W6"
   ]
  }
 }
]
```
### t=32 · emergency_agent · strategy `react (rules)`
P-122 queued at highest priority; missing emergency doctor  
```json
[
 {
  "type": "thought",
  "text": "P-122 is acuity 2; needs an emergency doctor and bed."
 },
 {
  "type": "action",
  "tool": "find_available_doctor",
  "input": {
   "patient_id": "P-122"
  }
 },
 {
  "type": "observation",
  "output": "no suitable doctor free"
 },
 {
  "type": "action",
  "tool": "check_bed_availability",
  "input": {
   "zone": "emergency"
  }
 },
 {
  "type": "observation",
  "output": {
   "bed_id": "E3",
   "zone": "emergency",
   "free": [
    "E3",
    "E4",
    "W3",
    "W4",
    "W5",
    "W6"
   ]
  }
 }
]
```
### t=35 · emergency_agent · strategy `react (rules)`
P-125 queued at highest priority; missing emergency doctor  
```json
[
 {
  "type": "thought",
  "text": "P-125 is acuity 2; needs an emergency doctor and bed."
 },
 {
  "type": "action",
  "tool": "find_available_doctor",
  "input": {
   "patient_id": "P-125"
  }
 },
 {
  "type": "observation",
  "output": "no suitable doctor free"
 },
 {
  "type": "action",
  "tool": "check_bed_availability",
  "input": {
   "zone": "emergency"
  }
 },
 {
  "type": "observation",
  "output": {
   "bed_id": "E4",
   "zone": "emergency",
   "free": [
    "E4",
    "W1",
    "W3",
    "W4",
    "W5",
    "W6"
   ]
  }
 }
]
```
### t=36 · emergency_agent · strategy `react (rules)`
P-125 queued at highest priority; missing emergency doctor  
```json
[
 {
  "type": "thought",
  "text": "P-125 is acuity 2; needs an emergency doctor and bed."
 },
 {
  "type": "action",
  "tool": "find_available_doctor",
  "input": {
   "patient_id": "P-125"
  }
 },
 {
  "type": "observation",
  "output": "no suitable doctor free"
 },
 {
  "type": "action",
  "tool": "check_bed_availability",
  "input": {
   "zone": "emergency"
  }
 },
 {
  "type": "observation",
  "output": {
   "bed_id": "E4",
   "zone": "emergency",
   "free": [
    "E4",
    "W1",
    "W3",
    "W4",
    "W5",
    "W6"
   ]
  }
 }
]
```
### t=38 · emergency_agent · strategy `react (rules)`
P-125 queued at highest priority; missing emergency doctor  
```json
[
 {
  "type": "thought",
  "text": "P-125 is acuity 2; needs an emergency doctor and bed."
 },
 {
  "type": "action",
  "tool": "find_available_doctor",
  "input": {
   "patient_id": "P-125"
  }
 },
 {
  "type": "observation",
  "output": "no suitable doctor free"
 },
 {
  "type": "action",
  "tool": "check_bed_availability",
  "input": {
   "zone": "emergency"
  }
 },
 {
  "type": "observation",
  "output": {
   "bed_id": "E4",
   "zone": "emergency",
   "free": [
    "E4",
    "W1",
    "W3",
    "W4",
    "W5",
    "W6"
   ]
  }
 }
]
```

## Episode metrics

```json
{
 "scenario": "overcrowding",
 "duration": 90,
 "arrivals": 34,
 "seen": 22,
 "discharged": 12,
 "avg_wait": 45.1,
 "avg_wait_critical": 24.5,
 "max_wait_critical": 73,
 "avg_care_wait_critical": 4.5,
 "critical_within_10": 0.36,
 "avg_wait_by_acuity": {
  "1": 6,
  "2": 26.3,
  "3": 54.8,
  "4": 51.8,
  "5": 61.2
 },
 "triage_accuracy": 0.91,
 "undertriaged": 0,
 "doctor_load_stdev": 13.3,
 "doctor_utilisation": 0.72,
 "peak_queue": 22
}
```

## Reflection after the episode (supervisor)

- Queue peaked at 22; detect overcrowding earlier.  
  adjustment: `{"overcrowding_queue": 6.0}`
- Urgent (acuity 3) patients waited 54.8 min; allow ED-bed overflow earlier.  
  adjustment: `{"ed_bed_overflow_limit": 0.75}`
- Critical patients spent 20.0 min before triage was complete; triage capacity, not doctors, was the bottleneck.  
  adjustment: `{}`

## Policy after reflection (adaptation)

```json
{
 "cross_department_wait": 10.0,
 "overcrowding_queue": 6.0,
 "ed_capacity_warning": 0.75,
 "ed_bed_overflow_limit": 0.75
}
```