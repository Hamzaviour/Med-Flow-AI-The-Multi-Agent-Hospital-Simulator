"use client";

import { useEffect, useState } from "react";
import { get, post } from "@/lib/api";
import { useSim } from "@/lib/store";
import { ACUITY, AGENT_NAMES, type Decision } from "@/lib/types";

export function Stat({ label, value, tone }: { label: string; value: React.ReactNode; tone?: string }) {
  return (
    <div className="flex flex-col">
      <span className="label">{label}</span>
      <span className="text-xl font-semibold tabular-nums" style={tone ? { color: tone } : undefined}>
        {value}
      </span>
    </div>
  );
}

export function StatsPanel() {
  const m = useSim((s) => s.snapshot?.metrics);
  if (!m) return null;
  return (
    <div className="panel p-3 grid grid-cols-3 gap-x-5 gap-y-2 w-[330px]">
      <Stat label="Active" value={m.active_patients} />
      <Stat label="Emergency" value={m.emergency_patients} tone={m.emergency_patients ? "#f97316" : undefined} />
      <Stat label="Waiting" value={m.waiting_patients} tone={m.waiting_patients >= 8 ? "#ef4444" : undefined} />
      <Stat label="Avg wait" value={`${m.avg_current_wait}m`} />
      <Stat label="Free doctors" value={`${m.available_doctors}/${m.on_duty_doctors}`} />
      <Stat label="Free beds" value={m.available_beds} />
      <div className="col-span-3 grid grid-cols-2 gap-3 mt-1">
        <Bar label="ED occupancy" value={m.ed_occupancy} />
        <Bar label="Ward occupancy" value={m.ward_occupancy} />
      </div>
    </div>
  );
}

export function Bar({ label, value }: { label: string; value: number }) {
  const color = value >= 0.85 ? "#ef4444" : value >= 0.6 ? "#eab308" : "#3fb8a9";
  return (
    <div>
      <div className="flex justify-between label">
        <span>{label}</span>
        <span>{Math.round(value * 100)}%</span>
      </div>
      <div className="h-1.5 bg-[#1f2a36] rounded mt-1">
        <div className="h-full rounded" style={{ width: `${Math.min(100, value * 100)}%`, background: color }} />
      </div>
    </div>
  );
}

interface ScenarioInfo {
  key: string;
  title: string;
  description: string;
  demonstrates: string;
}

export function ControlPanel() {
  const snapshot = useSim((s) => s.snapshot);
  const [scenarios, setScenarios] = useState<ScenarioInfo[]>([]);
  const [strategies, setStrategies] = useState<string[]>(["rules"]);
  const [llm, setLlm] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);

  useEffect(() => {
    get<ScenarioInfo[]>("/api/scenarios").then(setScenarios).catch(() => {});
    get<{ triage: string[]; llm_available: boolean }>("/api/techniques")
      .then((t) => {
        setStrategies(t.triage);
        setLlm(t.llm_available);
      })
      .catch(() => {});
  }, []);

  const run = async (fn: () => Promise<unknown>, ok?: string) => {
    try {
      await fn();
      setMsg(ok ?? null);
    } catch (e) {
      setMsg((e as Error).message);
    }
  };

  return (
    <div className="panel p-3 w-[330px] flex flex-col gap-2">
      <div className="label">Scenarios</div>
      <div className="grid grid-cols-2 gap-1.5">
        {scenarios.map((s) => (
          <button
            key={s.key}
            title={`${s.description} (${s.demonstrates})`}
            className={`btn text-left ${snapshot?.scenario.key === s.key ? "btn-accent" : ""}`}
            onClick={() => run(() => post(`/api/scenarios/${s.key}/run`, { fresh: false }), `Started: ${s.title}`)}
          >
            {s.title}
          </button>
        ))}
      </div>
      <div className="flex gap-1.5 flex-wrap">
        <button className="btn" onClick={() => run(() => post("/api/patients", {}))}>
          + Patient
        </button>
        <button className="btn" onClick={() => run(() => post("/api/patients", { complaint: "Crushing chest pain" }))}>
          + Chest pain
        </button>
        <button
          className="btn"
          onClick={() => run(() => post(snapshot?.paused ? "/api/sim/resume" : "/api/sim/pause"))}
        >
          {snapshot?.paused ? "Resume" : "Pause"}
        </button>
        <select
          className="btn"
          defaultValue="1"
          onChange={(e) => run(() => post("/api/sim/speed", { tick_seconds: Number(e.target.value) }))}
        >
          <option value="2">0.5x</option>
          <option value="1">1x (1 min/s)</option>
          <option value="0.5">2x</option>
          <option value="0.25">4x</option>
        </select>
      </div>
      <div className="flex items-center gap-2">
        <span className="label">Triage reasoning</span>
        <select
          className="btn flex-1"
          value={snapshot?.triage_strategy ?? "rules"}
          onChange={(e) => run(() => post("/api/triage/strategy", { strategy: e.target.value }))}
        >
          {strategies.map((s) => (
            <option key={s} value={s} disabled={s !== "rules" && !llm}>
              {s}
              {s !== "rules" && !llm ? " (needs API key)" : ""}
            </option>
          ))}
        </select>
      </div>
      {msg && <div className="text-xs text-muted">{msg}</div>}
    </div>
  );
}

export function ApprovalsPanel() {
  const approvals = useSim((s) => s.approvals);
  if (!approvals.length) return null;
  return (
    <div className="panel p-3 border-yellow-600/60 w-[360px] flex flex-col gap-2">
      <div className="label text-yellow-400">Human approval required</div>
      {approvals.map((a) => (
        <div key={a.id} className="text-sm flex flex-col gap-1.5 border-t border-line pt-2 first:border-0 first:pt-0">
          <div>
            <span className="text-muted">#{a.id} · {AGENT_NAMES[a.requested_by] ?? a.requested_by}:</span> {a.reason}
          </div>
          <div className="flex gap-2">
            <button className="btn btn-accent" onClick={() => post(`/api/approvals/${a.id}`, { approve: true })}>
              Approve
            </button>
            <button className="btn" onClick={() => post(`/api/approvals/${a.id}`, { approve: false })}>
              Reject
            </button>
          </div>
        </div>
      ))}
    </div>
  );
}

export function DecisionLine({ d }: { d: Decision }) {
  return (
    <div className="text-xs leading-snug border-l-2 pl-2 py-0.5" style={{ borderColor: d.validated === false ? "#ef4444" : "#3fb8a9" }}>
      <span className="text-muted tabular-nums">m{d.tick} </span>
      <span className="font-medium">{AGENT_NAMES[d.agent] ?? d.agent}</span>
      <span className="text-muted"> [{d.strategy}] </span>
      {d.summary}
    </div>
  );
}

export function ActivityFeed() {
  const decisions = useSim((s) => s.decisions);
  const alerts = useSim((s) => s.alerts);
  const [tab, setTab] = useState<"agents" | "alerts">("agents");
  const items = tab === "agents" ? decisions.slice(-40).reverse() : alerts.slice(-30).reverse();
  return (
    <div className="panel w-[380px] flex flex-col max-h-[52vh]">
      <div className="flex gap-1 p-2 border-b border-line">
        {(["agents", "alerts"] as const).map((t) => (
          <button key={t} className={`btn ${tab === t ? "btn-accent" : ""}`} onClick={() => setTab(t)}>
            {t === "agents" ? "Agent decisions" : `Alerts (${alerts.filter((a) => a.level !== "info").length})`}
          </button>
        ))}
      </div>
      <div className="overflow-y-auto scroll-thin p-2 flex flex-col gap-1.5">
        {tab === "agents"
          ? (items as Decision[]).map((d) => <DecisionLine key={d.id} d={d} />)
          : alerts
              .slice(-30)
              .reverse()
              .map((a) => (
                <div key={a.id} className="text-xs leading-snug">
                  <span
                    className="inline-block w-1.5 h-1.5 rounded-full mr-1.5 align-middle"
                    style={{ background: a.level === "critical" ? "#ef4444" : a.level === "warning" ? "#eab308" : "#64748b" }}
                  />
                  <span className="text-muted tabular-nums">m{a.tick} </span>
                  {a.message}
                </div>
              ))}
      </div>
    </div>
  );
}

export function InspectPanel() {
  const selected = useSim((s) => s.selected);
  const snapshot = useSim((s) => s.snapshot);
  const decisions = useSim((s) => s.decisions);
  const select = useSim((s) => s.select);
  if (!selected || !snapshot) return null;
  const patient = snapshot.patients.find((p) => p.id === selected);
  const staff = snapshot.staff.find((s) => s.id === selected);
  const related = decisions.filter((d) => JSON.stringify(d.recommendation).includes(selected)).slice(-4).reverse();

  return (
    <div className="panel p-3 w-[360px] flex flex-col gap-2 text-sm">
      <div className="flex justify-between items-start">
        <div>
          <div className="font-semibold">{patient ? `${patient.id} · ${patient.name}` : staff?.name}</div>
          <div className="text-xs text-muted">
            {patient ? patient.status.replaceAll("_", " ") : `${staff?.role} · ${staff?.department}`}
          </div>
        </div>
        <button className="btn" onClick={() => select(null)}>
          ×
        </button>
      </div>
      {patient && (
        <>
          <div>{patient.case.complaint}</div>
          {patient.case.notes && <div className="text-xs text-muted">{patient.case.notes}</div>}
          <div className="grid grid-cols-4 gap-1 text-xs">
            <span>HR {patient.case.vitals.heart_rate}</span>
            <span>BP {patient.case.vitals.systolic_bp}</span>
            <span>RR {patient.case.vitals.resp_rate}</span>
            <span>SpO₂ {patient.case.vitals.spo2}%</span>
            <span>T {patient.case.vitals.temperature}°</span>
            <span>Pain {patient.case.vitals.pain}</span>
            <span className="col-span-2">{patient.case.vitals.consciousness}</span>
          </div>
          <div className="flex gap-3 text-xs">
            <span>
              Acuity:{" "}
              {patient.acuity ? (
                <b style={{ color: ACUITY[patient.acuity].color }}>
                  {patient.acuity} {ACUITY[patient.acuity].label}
                </b>
              ) : (
                "pending"
              )}
            </span>
            <span className="text-muted">ground truth {patient.case.true_acuity}</span>
          </div>
          <div className="text-xs text-muted">
            Waited {(patient.care_started_at ?? snapshot.tick) - patient.arrived_at} min
            {patient.triage_source && ` · triaged by ${patient.triage_source}`}
            {patient.doctor_id && ` · doctor ${patient.doctor_id}`}
            {patient.bed_id && ` · bed ${patient.bed_id}`}
          </div>
        </>
      )}
      {staff && (
        <div className="text-xs text-muted">
          {staff.available ? (staff.busy_with ? `Attending ${staff.busy_with}` : "Available") : "Off duty"} · seen{" "}
          {staff.patients_seen} · busy {staff.minutes_busy} min
          {staff.role === "doctor" && (
            <button
              className="btn ml-2"
              onClick={() => post(`/api/doctors/${staff.id}/availability`, { available: !staff.available })}
            >
              {staff.available ? "Make unavailable" : "Bring on duty"}
            </button>
          )}
        </div>
      )}
      {related.length > 0 && (
        <div className="flex flex-col gap-1 border-t border-line pt-2">
          <div className="label">Agent decisions</div>
          {related.map((d) => (
            <DecisionLine key={d.id} d={d} />
          ))}
        </div>
      )}
    </div>
  );
}
