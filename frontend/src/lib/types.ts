export type Zone =
  | "entrance"
  | "reception"
  | "waiting"
  | "triage"
  | "emergency"
  | "ward"
  | "pharmacy"
  | "office"
  | "exit";

export interface Vitals {
  heart_rate: number;
  systolic_bp: number;
  resp_rate: number;
  spo2: number;
  temperature: number;
  pain: number;
  consciousness: string;
}

export interface Patient {
  id: string;
  name: string;
  sex?: "M" | "F";
  case: { complaint: string; age: number; vitals: Vitals; notes: string; true_acuity: number };
  status: string;
  zone: Zone;
  slot: number;
  acuity: number | null;
  triage_source: string | null;
  arrived_at: number;
  triaged_at: number | null;
  care_started_at: number | null;
  doctor_id: string | null;
  bed_id: string | null;
  escalated: boolean;
}

export interface Staff {
  id: string;
  name: string;
  role: "doctor" | "nurse" | "receptionist" | "pharmacist" | "administrator";
  department: string;
  zone: Zone;
  slot: number;
  available: boolean;
  busy_with: string | null;
  patients_seen: number;
  minutes_busy: number;
}

export interface Bed {
  id: string;
  zone: Zone;
  slot: number;
  patient_id: string | null;
  out_of_service: boolean;
  cleaning: boolean;
}

export interface Metrics {
  tick: number;
  active_patients: number;
  waiting_patients: number;
  emergency_patients: number;
  in_treatment: number;
  avg_current_wait: number;
  available_doctors: number;
  on_duty_doctors: number;
  available_beds: number;
  ed_occupancy: number;
  ward_occupancy: number;
  discharged: number;
  pending_approvals: number;
}

export interface Snapshot {
  tick: number;
  paused: boolean;
  run_id: string;
  scenario: { key: string; title: string; elapsed: number; duration: number; closed: boolean };
  triage_strategy: string;
  patients: Patient[];
  staff: Staff[];
  beds: Bed[];
  metrics: Metrics;
  policy: Record<string, number>;
}

export interface Decision {
  id: number;
  tick: number;
  agent: string;
  trigger: string;
  strategy: string;
  tool_calls: Record<string, unknown>[];
  recommendation: Record<string, unknown>;
  summary: string;
  validated: boolean | null;
  outcome: string | null;
}

export interface AgentMessage {
  id: number;
  tick: number;
  sender: string;
  recipient: string;
  event: string;
  payload: Record<string, unknown>;
}

export interface Alert {
  id: number;
  tick: number;
  level: "info" | "warning" | "critical";
  source: string;
  message: string;
  requires_human: boolean;
}

export interface Approval {
  id: number;
  tick: number;
  action: string;
  params: Record<string, unknown>;
  requested_by: string;
  reason: string;
  status: string;
}

export const ACUITY: Record<number, { label: string; color: string }> = {
  1: { label: "Resuscitation", color: "#ef4444" },
  2: { label: "Emergent", color: "#f97316" },
  3: { label: "Urgent", color: "#eab308" },
  4: { label: "Less urgent", color: "#22c55e" },
  5: { label: "Non-urgent", color: "#60a5fa" },
};

export const AGENT_NAMES: Record<string, string> = {
  triage_agent: "Triage",
  allocation_agent: "Allocation",
  resource_agent: "Resources",
  emergency_agent: "Emergency",
  supervisor_agent: "Supervisor",
};
