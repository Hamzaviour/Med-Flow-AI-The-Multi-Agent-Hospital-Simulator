"use client";

import { useEffect, useState } from "react";
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { get, post } from "@/lib/api";

interface EvalRow {
  id: number;
  suite: string;
  technique: string;
  model: string;
  metrics: Record<string, unknown>;
  details: unknown;
  created_at: string;
}
interface Job {
  id: string;
  status: string;
  progress: number;
  total: number;
  error: string | null;
}

const AXIS = { stroke: "#64748b", fontSize: 11 };
const TIP = { contentStyle: { background: "#111a24", border: "1px solid #22303f" } };

function latestPerTechnique(rows: EvalRow[], suite: string): EvalRow[] {
  const seen = new Map<string, EvalRow>();
  for (const r of rows) if (r.suite === suite && !seen.has(r.technique)) seen.set(r.technique, r);
  return [...seen.values()].reverse();
}

function MetricTable({ rows, cols }: { rows: EvalRow[]; cols: string[] }) {
  return (
    <table className="w-full text-xs">
      <thead className="label text-left">
        <tr>
          <th>Technique</th>
          {cols.map((c) => (
            <th key={c}>{c.replaceAll("_", " ")}</th>
          ))}
          <th>Run</th>
        </tr>
      </thead>
      <tbody>
        {rows.map((r) => (
          <tr key={r.id} className="border-t border-line">
            <td className="py-1 font-medium">{r.technique}</td>
            {cols.map((c) => (
              <td key={c} className="tabular-nums">
                {r.metrics[c] === null || r.metrics[c] === undefined ? "—" : String(r.metrics[c])}
              </td>
            ))}
            <td className="text-muted">{new Date(r.created_at).toLocaleString()}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

const COMPARISON_ORDER = [
  "rules",
  "zero_shot",
  "few_shot",
  "cot",
  "cot_few_shot",
  "self_consistency",
  "tree_of_thoughts",
  "react",
  "react_reflection",
];

function pct(v: unknown): string {
  return typeof v === "number" ? `${Math.round(v * 100)}%` : "—";
}
function num(v: unknown, digits = 0): string {
  return typeof v === "number" ? v.toLocaleString(undefined, { maximumFractionDigits: digits }) : "—";
}

function ComparisonTable({ rows }: { rows: EvalRow[] }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-xs">
        <thead className="label text-left">
          <tr>
            <th className="py-1">Reasoning technique</th>
            <th title="Exact category match over every run">Correctness</th>
            <th title="Critical cases (category 1-2) recognised as critical">Critical recall</th>
            <th title="Predicted less urgent than the truth">Under-triage</th>
            <th title="Share of repeats agreeing with the case's most common answer">Consistency</th>
            <th title="Model time per decision (API duration)">Execution time</th>
            <th title="Recorded reasoning units per decision">Reasoning steps</th>
            <th>LLM calls</th>
            <th>Tokens</th>
            <th>Runs</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => {
            const m = r.metrics;
            return (
              <tr key={r.id} className="border-t border-line tabular-nums">
                <td className="py-1 font-medium">{String(m.label ?? r.technique)}</td>
                <td>{pct(m.accuracy)}</td>
                <td>{pct(m.critical_recall)}</td>
                <td>{pct(m.undertriage_rate)}</td>
                <td>{pct(m.consistency)}</td>
                <td>{typeof m.avg_latency_ms === "number" ? `${(m.avg_latency_ms / 1000).toFixed(1)} s` : "—"}</td>
                <td>{num(m.avg_steps, 1)}</td>
                <td>{num(m.avg_calls, 1)}</td>
                <td>{num(m.avg_tokens)}</td>
                <td>
                  {num(m.runs)}
                  {m.errors ? <span className="text-red-400"> ({String(m.errors)} err)</span> : null}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

export default function Evaluation() {
  const [rows, setRows] = useState<EvalRow[]>([]);
  const [llm, setLlm] = useState<{ llm_available: boolean; model: string; llm_provider?: string } | null>(null);
  const [job, setJob] = useState<Job | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [simScenario, setSimScenario] = useState("overcrowding");
  const [busy, setBusy] = useState(false);

  const load = () => get<EvalRow[]>("/api/evaluations").then(setRows).catch(() => {});
  useEffect(() => {
    load();
    get<{ llm_available: boolean; model: string; llm_provider?: string }>("/api/techniques").then(setLlm).catch(() => {});
  }, []);
  useEffect(() => {
    if (!job || job.status !== "running") return;
    const id = setInterval(async () => {
      const j = await get<Job>(`/api/evaluate/jobs/${job.id}`);
      setJob(j);
      if (j.status !== "running") load();
    }, 1500);
    return () => clearInterval(id);
  }, [job]);

  const start = async (path: string, body: unknown = {}) => {
    setError(null);
    try {
      setJob(await post<Job>(path, body));
    } catch (e) {
      setError((e as Error).message);
    }
  };

  const comparison = latestPerTechnique(rows, "comparison").sort(
    (a, b) => COMPARISON_ORDER.indexOf(a.technique) - COMPARISON_ORDER.indexOf(b.technique),
  );
  const triage = latestPerTechnique(rows, "triage");
  const allocation = latestPerTechnique(rows, "allocation");
  const reflection = rows.find((r) => r.suite === "reflection");
  const reflSim = rows.filter((r) => r.suite === "reflection-sim").slice(0, 5);

  return (
    <div className="absolute inset-0 overflow-y-auto scroll-thin p-4 flex flex-col gap-4">
      <section className="panel p-4 flex flex-col gap-3">
        <div className="flex flex-wrap items-center gap-2">
          <h1 className="text-lg font-semibold mr-4">Comparative evaluation of reasoning techniques</h1>
          <span className="text-xs text-muted">
            {llm?.llm_available
              ? `LLM: ${llm.model} via ${llm.llm_provider === "claude_cli" ? "Claude Code CLI (subscription)" : "Anthropic API"}`
              : "LLM not configured: only the rule baselines can run"}
          </span>
        </div>
        <p className="text-sm text-muted max-w-4xl">
          The main table runs every reasoning technique on the same 12 held-out triage cases (every category, five
          with context that changes the category), three times each. Secondary experiments use 23 triage cases and 5
          resource-contention situations whose optimal plan is found by exhaustive search. Every number is measured
          from real runs and stored in the database.
        </p>
        <div className="flex flex-wrap gap-2">
          <button
            className="btn btn-accent"
            disabled={!llm?.llm_available}
            onClick={() => start("/api/evaluate/comparison", { repeats: 3 })}
          >
            Main comparison: all techniques × 12 cases × 3 repeats
          </button>
          <button className="btn" onClick={() => start("/api/evaluate/triage", { techniques: ["rules"] })}>
            Triage: rules baseline
          </button>
          <button className="btn btn-accent" disabled={!llm?.llm_available} onClick={() => start("/api/evaluate/triage", {})}>
            Triage: all LLM techniques + rules (23 cases)
          </button>
          <button
            className="btn"
            disabled={!llm?.llm_available}
            onClick={() => start("/api/evaluate/triage", { techniques: ["zero_shot", "few_shot", "cot"], repeats: 3 })}
          >
            Consistency (3 repeats)
          </button>
          <button className="btn" onClick={() => start("/api/evaluate/allocation", { techniques: ["rules"] })}>
            Allocation: greedy baseline
          </button>
          <button className="btn btn-accent" disabled={!llm?.llm_available} onClick={() => start("/api/evaluate/allocation", {})}>
            Allocation: Tree of Thoughts + ReAct
          </button>
          <button className="btn btn-accent" disabled={!llm?.llm_available} onClick={() => start("/api/evaluate/reflection")}>
            Reflection (before / after lessons)
          </button>
        </div>
        {job && (
          <div className="text-sm">
            Job {job.id}: {job.status} {job.progress}/{job.total}
            {job.error && <span className="text-red-400"> · {job.error}</span>}
          </div>
        )}
        {error && <div className="text-sm text-red-400">{error}</div>}
      </section>

      <section className="panel p-3">
        <div className="label mb-2">Comparison of reasoning techniques (assignment section 5)</div>
        {comparison.length ? (
          <>
            <div className="h-64">
              <ResponsiveContainer>
                <BarChart
                  data={comparison.map((r) => ({
                    technique: r.technique,
                    correctness: r.metrics.accuracy,
                    consistency: r.metrics.consistency,
                    critical_recall: r.metrics.critical_recall,
                  }))}
                >
                  <CartesianGrid stroke="#1f2a36" />
                  <XAxis dataKey="technique" {...AXIS} interval={0} angle={-15} textAnchor="end" height={45} />
                  <YAxis domain={[0, 1]} {...AXIS} />
                  <Tooltip {...TIP} />
                  <Legend />
                  <Bar dataKey="correctness" fill="#3fb8a9" />
                  <Bar dataKey="consistency" fill="#60a5fa" />
                  <Bar dataKey="critical_recall" fill="#f97316" />
                </BarChart>
              </ResponsiveContainer>
            </div>
            <ComparisonTable rows={comparison} />
          </>
        ) : (
          <div className="text-sm text-muted">
            No comparison run yet. Run it here or with <code>uv run python -m medflow.eval.run_all</code>.
          </div>
        )}
      </section>

      <section className="grid xl:grid-cols-2 gap-4">
        <div className="panel p-3">
          <div className="label mb-2">Triage classification (all 23 cases)</div>
          {triage.length ? (
            <>
              <div className="h-60">
                <ResponsiveContainer>
                  <BarChart data={triage.map((r) => ({ technique: r.technique, ...r.metrics }))}>
                    <CartesianGrid stroke="#1f2a36" />
                    <XAxis dataKey="technique" {...AXIS} />
                    <YAxis domain={[0, 1]} {...AXIS} />
                    <Tooltip {...TIP} />
                    <Legend />
                    <Bar dataKey="accuracy" fill="#3fb8a9" />
                    <Bar dataKey="critical_recall" fill="#f97316" />
                    <Bar dataKey="undertriage_rate" fill="#ef4444" />
                  </BarChart>
                </ResponsiveContainer>
              </div>
              <MetricTable
                rows={triage}
                cols={["accuracy", "within_one", "critical_recall", "undertriage_rate", "consistency", "avg_self_agreement", "avg_latency_ms", "avg_tokens", "errors"]}
              />
            </>
          ) : (
            <div className="text-sm text-muted">No triage runs yet.</div>
          )}
        </div>
        <div className="panel p-3">
          <div className="label mb-2">Resource allocation planning</div>
          {allocation.length ? (
            <>
              <div className="h-60">
                <ResponsiveContainer>
                  <BarChart data={allocation.map((r) => ({ technique: r.technique, ...r.metrics }))}>
                    <CartesianGrid stroke="#1f2a36" />
                    <XAxis dataKey="technique" {...AXIS} />
                    <YAxis {...AXIS} />
                    <Tooltip {...TIP} />
                    <Legend />
                    <Bar dataKey="optimal_rate" fill="#3fb8a9" />
                    <Bar dataKey="feasible_rate" fill="#60a5fa" />
                    <Bar dataKey="avg_cost_gap" fill="#ef4444" />
                  </BarChart>
                </ResponsiveContainer>
              </div>
              <MetricTable rows={allocation} cols={["optimal_rate", "feasible_rate", "avg_cost_gap", "avg_latency_ms", "avg_tokens", "errors"]} />
            </>
          ) : (
            <div className="text-sm text-muted">No allocation runs yet.</div>
          )}
        </div>
      </section>

      <section className="grid xl:grid-cols-2 gap-4 pb-6">
        <div className="panel p-3 text-sm">
          <div className="label mb-2">Reflection · triage lessons</div>
          {reflection ? (
            <>
              <div className="grid grid-cols-3 gap-3 mb-2">
                <div>Accuracy before: {String(reflection.metrics.accuracy_before)}</div>
                <div>after: {String(reflection.metrics.accuracy_after)}</div>
                <div>Δ {String(reflection.metrics.reflection_improvement)}</div>
              </div>
              <ul className="list-disc pl-5 text-xs text-muted">
                {(reflection.metrics.lessons as string[]).map((l, i) => (
                  <li key={i}>{l}</li>
                ))}
              </ul>
            </>
          ) : (
            <div className="text-muted">Score the test split, learn lessons from training-split errors, re-score.</div>
          )}
        </div>
        <div className="panel p-3 text-sm">
          <div className="flex items-center gap-2 mb-2">
            <span className="label">Reflection · simulation feedback loop</span>
            <select className="btn ml-auto" value={simScenario} onChange={(e) => setSimScenario(e.target.value)}>
              {["overcrowding", "doctor_unavailable", "bed_shortage", "emergency_arrival", "normal"].map((s) => (
                <option key={s}>{s}</option>
              ))}
            </select>
            <button
              className="btn btn-accent"
              disabled={busy}
              onClick={async () => {
                setBusy(true);
                try {
                  await post("/api/evaluate/reflection-sim", { scenario: simScenario, seeds: [1, 2, 3, 4, 5] });
                  await load();
                } catch (e) {
                  setError((e as Error).message);
                } finally {
                  setBusy(false);
                }
              }}
            >
              {busy ? "Running…" : "Run 5 seeds"}
            </button>
          </div>
          <p className="text-xs text-muted mb-2">
            Runs the scenario on 5 seeds, lets the supervisor reflect and adjust policy, then re-runs the same seeds.
          </p>
          {reflSim.map((r) => {
            const d = r.details as { scenario: string; before: Record<string, number>; after: Record<string, number>; lessons: string[] }[];
            const x = d[0];
            return (
              <div key={r.id} className="border-t border-line py-2 text-xs">
                <div className="font-medium">{x.scenario}</div>
                <table className="w-full tabular-nums">
                  <thead className="label text-left">
                    <tr>
                      <th />
                      {Object.keys(x.before).map((k) => (
                        <th key={k}>{k.replaceAll("_", " ")}</th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {(["before", "after"] as const).map((phase) => (
                      <tr key={phase}>
                        <td className="text-muted">{phase}</td>
                        {Object.keys(x.before).map((k) => (
                          <td key={k}>{x[phase][k]}</td>
                        ))}
                      </tr>
                    ))}
                  </tbody>
                </table>
                <div className="text-muted mt-1">{x.lessons.length ? x.lessons.join(" · ") : "No lessons: policy unchanged."}</div>
              </div>
            );
          })}
        </div>
      </section>
    </div>
  );
}
