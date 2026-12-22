"use client";

import { useEffect, useState } from "react";
import { CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { ApprovalsPanel, Bar, Stat } from "@/components/hud/Hud";
import { get } from "@/lib/api";
import { useSim } from "@/lib/store";
import { AGENT_NAMES, type Decision, type Metrics } from "@/lib/types";

interface AgentStatus {
  name: string;
  title: string;
  strategy: string;
  last_decision: Decision | null;
  [k: string]: unknown;
}
interface Lesson {
  id: number;
  source: string;
  lesson: string;
  adjustment: Record<string, number>;
  created_at: string;
}
interface Episode {
  id: number;
  scenario: string;
  metrics: Record<string, unknown>;
  created_at: string;
}

function usePoll<T>(path: string, ms: number, init: T): T {
  const [data, setData] = useState<T>(init);
  useEffect(() => {
    let alive = true;
    const load = () => get<T>(path).then((d) => alive && setData(d)).catch(() => {});
    load();
    const id = setInterval(load, ms);
    return () => {
      alive = false;
      clearInterval(id);
    };
  }, [path, ms]);
  return data;
}

const AXIS = { stroke: "#64748b", fontSize: 11 };

function DecisionRow({ d }: { d: Decision }) {
  const [open, setOpen] = useState(false);
  return (
    <>
      <tr className="border-t border-line hover:bg-[#15202b] cursor-pointer align-top" onClick={() => setOpen(!open)}>
        <td className="py-1.5 pr-2 tabular-nums text-muted">m{d.tick}</td>
        <td className="pr-2">{AGENT_NAMES[d.agent] ?? d.agent}</td>
        <td className="pr-2 text-muted">{d.trigger}</td>
        <td className="pr-2 text-muted">{d.strategy}</td>
        <td className="pr-2">{d.summary}</td>
        <td className="pr-2">
          {d.validated === null ? "—" : d.validated ? <span className="text-green-400">validated</span> : <span className="text-red-400">rejected</span>}
        </td>
        <td className="text-muted">{d.tool_calls.length} steps</td>
      </tr>
      {open && (
        <tr>
          <td colSpan={7} className="pb-2">
            <div className="grid md:grid-cols-2 gap-2 text-xs">
              <pre className="bg-[#0d151d] p-2 rounded overflow-auto max-h-64 scroll-thin">
                {JSON.stringify(d.tool_calls, null, 1)}
              </pre>
              <pre className="bg-[#0d151d] p-2 rounded overflow-auto max-h-64 scroll-thin">
                {JSON.stringify({ recommendation: d.recommendation, outcome: d.outcome }, null, 1)}
              </pre>
            </div>
          </td>
        </tr>
      )}
    </>
  );
}

export default function Dashboard() {
  const snapshot = useSim((s) => s.snapshot);
  const decisions = useSim((s) => s.decisions);
  const messages = useSim((s) => s.messages);
  const agents = usePoll<AgentStatus[]>("/api/agents", 2000, []);
  const history = usePoll<{ history: Metrics[] }>("/api/metrics", 3000, { history: [] }).history;
  const lessons = usePoll<Lesson[]>("/api/memory/lessons", 5000, []);
  const episodes = usePoll<Episode[]>("/api/memory/episodes", 5000, []);
  const policy = usePoll<{ stored: Record<string, number>; active: Record<string, number> }>("/api/memory/policy", 5000, {
    stored: {},
    active: {},
  });
  const [agentFilter, setAgentFilter] = useState<string>("all");
  const m = snapshot?.metrics;

  const shown = decisions.filter((d) => agentFilter === "all" || d.agent === agentFilter).slice(-60).reverse();

  return (
    <div className="absolute inset-0 overflow-y-auto scroll-thin p-4 flex flex-col gap-4">
      {/* Operations */}
      <section className="grid grid-cols-2 md:grid-cols-4 xl:grid-cols-8 gap-3">
        {m &&
          [
            ["Total patients", m.active_patients],
            ["Emergency", m.emergency_patients],
            ["Waiting", m.waiting_patients],
            ["Avg wait (min)", m.avg_current_wait],
            ["Free doctors", `${m.available_doctors}/${m.on_duty_doctors}`],
            ["Free beds", m.available_beds],
            ["Discharged", m.discharged],
            ["Pending approvals", m.pending_approvals],
          ].map(([l, v]) => (
            <div key={l} className="panel p-3">
              <Stat label={l as string} value={v as string} />
            </div>
          ))}
      </section>

      <section className="grid lg:grid-cols-3 gap-4">
        <div className="panel p-3 lg:col-span-2 h-72">
          <div className="label mb-2">Patient flow (simulated minutes)</div>
          <ResponsiveContainer width="100%" height="90%">
            <LineChart data={history}>
              <CartesianGrid stroke="#1f2a36" />
              <XAxis dataKey="tick" {...AXIS} />
              <YAxis {...AXIS} />
              <Tooltip contentStyle={{ background: "#111a24", border: "1px solid #22303f" }} />
              <Legend />
              <Line dataKey="active_patients" name="Active" stroke="#94a3b8" dot={false} />
              <Line dataKey="waiting_patients" name="Waiting" stroke="#eab308" dot={false} />
              <Line dataKey="emergency_patients" name="Emergency" stroke="#ef4444" dot={false} />
              <Line dataKey="avg_current_wait" name="Avg wait" stroke="#3fb8a9" dot={false} />
            </LineChart>
          </ResponsiveContainer>
        </div>
        <div className="panel p-3 flex flex-col gap-3">
          <div className="label">Department occupancy</div>
          {m && (
            <>
              <Bar label="Emergency beds" value={m.ed_occupancy} />
              <Bar label="Ward beds" value={m.ward_occupancy} />
              <Bar label="Doctors busy" value={m.on_duty_doctors ? 1 - m.available_doctors / m.on_duty_doctors : 0} />
            </>
          )}
          <div className="label mt-2">Doctors</div>
          <div className="text-xs flex flex-col gap-1">
            {snapshot?.staff
              .filter((s) => s.role === "doctor")
              .map((d) => (
                <div key={d.id} className="flex justify-between">
                  <span className={d.available ? "" : "text-muted line-through"}>{d.name}</span>
                  <span className="text-muted">
                    {d.busy_with ? `with ${d.busy_with}` : d.available ? "free" : "off duty"} · {d.patients_seen} seen
                  </span>
                </div>
              ))}
          </div>
          <ApprovalsPanel />
        </div>
      </section>

      {/* Agents */}
      <section>
        <h2 className="label mb-2">AI agents</h2>
        <div className="grid md:grid-cols-5 gap-3">
          {agents.map((a) => (
            <div key={a.name} className="panel p-3 text-xs flex flex-col gap-1">
              <div className="text-sm font-semibold">{a.title}</div>
              <div className="text-muted">strategy: {a.strategy}</div>
              {a.last_decision ? (
                <>
                  <div className="text-muted">
                    last active m{a.last_decision.tick} · trigger {a.last_decision.trigger}
                  </div>
                  <div>{a.last_decision.summary}</div>
                </>
              ) : (
                <div className="text-muted">no decisions yet</div>
              )}
            </div>
          ))}
        </div>
      </section>

      <section className="grid xl:grid-cols-3 gap-4">
        <div className="panel p-3 xl:col-span-2">
          <div className="flex items-center gap-2 mb-2">
            <span className="label">Decisions · tool calls · validation</span>
            <select className="btn ml-auto" value={agentFilter} onChange={(e) => setAgentFilter(e.target.value)}>
              <option value="all">All agents</option>
              {Object.entries(AGENT_NAMES).map(([k, v]) => (
                <option key={k} value={k}>
                  {v}
                </option>
              ))}
            </select>
          </div>
          <div className="max-h-[420px] overflow-y-auto scroll-thin">
            <table className="w-full text-xs">
              <thead className="text-left label">
                <tr>
                  <th>Time</th>
                  <th>Agent</th>
                  <th>Trigger</th>
                  <th>Strategy</th>
                  <th>Recommendation</th>
                  <th>Engine</th>
                  <th>Trace</th>
                </tr>
              </thead>
              <tbody>
                {shown.map((d) => (
                  <DecisionRow key={d.id} d={d} />
                ))}
              </tbody>
            </table>
          </div>
        </div>
        <div className="panel p-3">
          <div className="label mb-2">Inter-agent messages</div>
          <div className="max-h-[420px] overflow-y-auto scroll-thin flex flex-col gap-1 text-xs font-mono">
            {messages
              .slice(-80)
              .reverse()
              .map((msg) => (
                <div key={msg.id}>
                  <span className="text-muted">m{msg.tick} </span>
                  {msg.sender} → {msg.recipient}: <span className="text-accent">{msg.event}</span>{" "}
                  <span className="text-muted">{JSON.stringify(msg.payload)}</span>
                </div>
              ))}
          </div>
        </div>
      </section>

      {/* Memory */}
      <section className="grid lg:grid-cols-3 gap-4 pb-6">
        <div className="panel p-3">
          <div className="label mb-2">Long-term memory · lessons</div>
          <div className="flex flex-col gap-2 text-xs max-h-72 overflow-y-auto scroll-thin">
            {lessons.length === 0 && <div className="text-muted">Lessons appear when a scenario episode ends.</div>}
            {lessons.map((l) => (
              <div key={l.id}>
                <span className="text-muted">[{l.source}] </span>
                {l.lesson}
                {Object.keys(l.adjustment).length > 0 && (
                  <span className="text-accent"> → {JSON.stringify(l.adjustment)}</span>
                )}
              </div>
            ))}
          </div>
        </div>
        <div className="panel p-3">
          <div className="label mb-2">Operating policy (updated by reflection)</div>
          <table className="w-full text-xs">
            <tbody>
              {Object.entries(policy.stored).map(([k, v]) => (
                <tr key={k} className="border-t border-line">
                  <td className="py-1">{k}</td>
                  <td className="tabular-nums text-right">{v}</td>
                  <td className="tabular-nums text-right text-muted">active {policy.active[k]}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <div className="panel p-3">
          <div className="label mb-2">Episode history</div>
          <div className="text-xs max-h-72 overflow-y-auto scroll-thin">
            <table className="w-full">
              <thead className="label text-left">
                <tr>
                  <th>Scenario</th>
                  <th>Arrivals</th>
                  <th>Avg wait</th>
                  <th>Critical wait</th>
                  <th>Triage acc.</th>
                </tr>
              </thead>
              <tbody>
                {episodes.map((e) => (
                  <tr key={e.id} className="border-t border-line">
                    <td className="py-1">{e.scenario}</td>
                    <td>{String(e.metrics.arrivals)}</td>
                    <td>{String(e.metrics.avg_wait)}</td>
                    <td>{String(e.metrics.avg_wait_critical)}</td>
                    <td>{String(e.metrics.triage_accuracy ?? "—")}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      </section>
    </div>
  );
}
