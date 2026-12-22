"use client";

// Shared pieces of the two demo pages (step-by-step and 3D story).
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useCallback, useEffect, useMemo, useState } from "react";
import { get } from "@/lib/api";
import type { Bed, Patient, Staff } from "@/lib/types";

export interface Step {
  n: number;
  shift: number;
  tick: number;
  chapter: number;
  key: boolean;
  kind: string;
  agent: string;
  agent_title: string;
  to: string | null;
  to_title: string | null;
  title: string;
  text: string;
  patient: string | null;
  patient_role: string | null;
  highlight: "mistake" | "improved" | "memory" | null;
  mem: "st_add" | "st_clear" | "ep_add" | "st_use" | "ep_use" | null;
}
export interface PatientRow {
  role: string;
  id: string;
  name: string;
  shift: number;
  rules_acuity: number;
  final_acuity: number;
  doctor_acuity: number;
  memory_used: string | null;
  correct: boolean;
}
export interface Chapter {
  n: number;
  title: string;
  text: string;
}
export interface World {
  patients: Patient[];
  staff: Staff[];
  beds: Bed[];
}
export interface Story {
  steps: Step[];
  patients: PatientRow[];
  roles: Record<string, string>;
  chapters: Chapter[];
  world: Record<string, World>;
  counts: { messages: number; decisions: number; alerts: number };
}

// Each step type, with the assignment term it demonstrates.
export const KIND: Record<string, { label: string; color: string }> = {
  arrive: { label: "Patient arrives", color: "#94a3b8" },
  observe: { label: "Observation", color: "#38bdf8" },
  reason: { label: "Reasoning", color: "#a78bfa" },
  recall: { label: "Using memory", color: "#f472b6" },
  decide: { label: "Decision", color: "#3fb8a9" },
  message: { label: "Communication", color: "#facc15" },
  action: { label: "Action", color: "#22c55e" },
  feedback: { label: "Feedback", color: "#ef4444" },
  memory: { label: "Memory update", color: "#f472b6" },
  reflect: { label: "Reflection", color: "#fb923c" },
  adapt: { label: "Adaptation", color: "#22c55e" },
  alert: { label: "Alert", color: "#ef4444" },
};
export const kindOf = (k: string) => KIND[k] ?? { label: k, color: "#94a3b8" };

export const ACTORS: { id: string; name: string; short: string; color: string }[] = [
  { id: "triage_agent", name: "Triage Agent", short: "T", color: "#38bdf8" },
  { id: "doctor", name: "Doctor", short: "Dr", color: "#e2e8f0" },
  { id: "emergency_agent", name: "Emergency Agent", short: "E", color: "#ef4444" },
  { id: "allocation_agent", name: "Allocation Agent", short: "A", color: "#22c55e" },
  { id: "supervisor_agent", name: "Supervisor Agent", short: "S", color: "#fb923c" },
];
export const actorIdOf = (agent: string) => (/^D\d$/.test(agent) ? "doctor" : agent);

export const LEVEL: Record<number, string> = { 1: "critical", 2: "emergency", 3: "urgent", 4: "less urgent", 5: "can wait" };
export const LEVEL_COLOR: Record<number, string> = { 1: "#ef4444", 2: "#f97316", 3: "#eab308", 4: "#22c55e", 5: "#60a5fa" };

export function highlightColor(h: Step["highlight"]): string {
  return h === "mistake" ? "#ef4444" : h === "improved" ? "#22c55e" : h === "memory" ? "#f472b6" : "var(--line)";
}

export function Level({ n }: { n: number | null | undefined }) {
  if (!n) return <span className="text-muted">–</span>;
  return (
    <span className="inline-flex items-center gap-1.5">
      <span className="w-6 h-6 text-xs rounded-full grid place-items-center font-bold text-black" style={{ background: LEVEL_COLOR[n] }}>
        {n}
      </span>
      <span className="text-xs text-muted">{LEVEL[n]}</span>
    </span>
  );
}

export function DemoTabs() {
  const path = usePathname();
  const tabs = [
    { href: "/demo/3d", label: "3D story" },
    { href: "/demo", label: "Step by step" },
  ];
  return (
    <div className="flex gap-1 text-sm">
      {tabs.map((t) => (
        <Link
          key={t.href}
          href={t.href}
          className={`px-3 py-1.5 rounded-md border ${path === t.href ? "border-accent bg-[#3fb8a91a] text-text" : "border-line text-muted hover:text-text"}`}
        >
          {t.label}
        </Link>
      ))}
    </div>
  );
}

/** Loads the demo run and plays it step by step. */
export function useStoryPlayer(stepMs = 3200) {
  const [story, setStory] = useState<Story | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [pos, setPos] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [detailed, setDetailedState] = useState(false);
  const [speed, setSpeed] = useState(1);

  const load = useCallback(() => {
    setError(null);
    setPlaying(false);
    get<Story>("/api/demo/story")
      .then((s) => {
        setStory(s);
        setPos(0);
      })
      .catch((e) => setError(String(e)));
  }, []);
  useEffect(() => {
    const t = setTimeout(load, 0);
    return () => clearTimeout(t);
  }, [load]);

  // Simple view walks through the key steps only; detailed view shows every step.
  const steps = useMemo(() => (story ? story.steps.filter((s) => detailed || s.key) : []), [story, detailed]);
  const total = steps.length;
  const i = Math.min(pos, Math.max(0, total - 1));
  const step: Step | undefined = steps[i];

  useEffect(() => {
    if (!playing) return;
    const t = setTimeout(() => {
      if (i >= total - 1) setPlaying(false);
      else setPos(i + 1);
    }, stepMs / speed);
    return () => clearTimeout(t);
  }, [playing, i, total, stepMs, speed]);

  const next = useCallback(() => setPos((x) => Math.min(total - 1, x + 1)), [total]);
  const back = useCallback(() => setPos((x) => Math.max(0, x - 1)), []);
  const go = useCallback((idx: number) => {
    setPlaying(false);
    setPos(idx);
  }, []);
  const togglePlay = useCallback(() => {
    if (i >= total - 1) setPos(0);
    setPlaying((p) => !p);
  }, [i, total]);
  const goChapter = useCallback(
    (c: number) => {
      setPlaying(false);
      setPos(Math.max(0, steps.findIndex((s) => s.chapter === c)));
    },
    [steps],
  );
  const setDetailed = useCallback(
    (on: boolean) => {
      if (!story) return;
      const keep = step?.n ?? 0;
      const list = story.steps.filter((s) => on || s.key);
      setDetailedState(on);
      setPos(Math.max(0, list.findIndex((s) => s.n >= keep)));
    },
    [story, step],
  );

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.target instanceof HTMLInputElement || e.target instanceof HTMLSelectElement) return;
      if (e.key === "ArrowRight") next();
      if (e.key === "ArrowLeft") back();
      if (e.key === " ") {
        e.preventDefault();
        togglePlay();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [next, back, togglePlay]);

  const doneUpTo = step?.n ?? 0; // position in the full step list
  const memory = useMemo(() => {
    const st: string[] = [];
    const ep: string[] = [];
    if (story)
      for (const s of story.steps) {
        if (s.n > doneUpTo) break;
        if (s.mem === "st_add") st.push(s.text);
        if (s.mem === "st_clear") st.length = 0;
        if (s.mem === "ep_add") ep.push(s.text);
      }
    const use = step?.mem === "st_use" ? "st" : step?.mem === "ep_use" ? "ep" : null;
    const changed = step?.mem === "st_add" || step?.mem === "st_clear" ? "st" : step?.mem === "ep_add" ? "ep" : null;
    return { st, ep, use, changed };
  }, [story, doneUpTo, step]);

  const progress = useMemo(() => {
    const past = story ? story.steps.filter((s) => s.n <= doneUpTo) : [];
    return {
      decided: new Set(past.filter((s) => s.kind === "decide").map((s) => s.patient)),
      corrected: new Set(past.filter((s) => s.kind === "feedback").map((s) => s.patient)),
    };
  }, [story, doneUpTo]);

  return {
    story, error, load, steps, total, i, step, playing, togglePlay, next, back, go, goChapter,
    detailed, setDetailed, speed, setSpeed, memory, progress,
  };
}
export type StoryPlayer = ReturnType<typeof useStoryPlayer>;

export function Controls({ p, compact }: { p: StoryPlayer; compact?: boolean }) {
  return (
    <div className="flex flex-wrap items-center gap-2">
      <button className="px-3 py-1.5 rounded-md border border-line hover:bg-[#1b2836] text-sm" onClick={p.back}>
        ← Back
      </button>
      <button className="px-5 py-1.5 rounded-md bg-accent text-black font-medium text-sm" onClick={p.togglePlay}>
        {p.playing ? "Pause" : p.i >= p.total - 1 ? "Play again" : "Play"}
      </button>
      <button className="px-3 py-1.5 rounded-md border border-line hover:bg-[#1b2836] text-sm" onClick={p.next}>
        Next →
      </button>
      <div className={`flex-1 ${compact ? "min-w-20" : "min-w-32"} h-1.5 rounded bg-[#1b2836] overflow-hidden mx-1`}>
        <div className="h-full bg-accent transition-all" style={{ width: `${((p.i + 1) / p.total) * 100}%` }} />
      </div>
      <span className="text-xs text-muted">
        step {p.i + 1} of {p.total}
      </span>
      <select
        className="bg-transparent border border-line rounded-md text-xs px-1.5 py-1 text-muted"
        value={p.speed}
        onChange={(e) => p.setSpeed(Number(e.target.value))}
        title="Play speed"
      >
        <option value={0.5}>slow</option>
        <option value={1}>normal</option>
        <option value={2}>fast</option>
      </select>
      <label className="flex items-center gap-1.5 text-xs text-muted cursor-pointer">
        <input type="checkbox" checked={p.detailed} onChange={(e) => p.setDetailed(e.target.checked)} />
        Every step
      </label>
      <button className="px-2.5 py-1 rounded-md border border-line text-muted hover:text-text text-xs" onClick={p.load}>
        Run again
      </button>
    </div>
  );
}

export function ChapterCards({ p, small }: { p: StoryPlayer; small?: boolean }) {
  if (!p.story || !p.step) return null;
  const cur = p.step.chapter;
  return (
    <div className={`grid ${small ? "grid-cols-4" : "sm:grid-cols-2 lg:grid-cols-4"} gap-2`}>
      {p.story.chapters.map((c) => {
        const active = c.n === cur;
        const done = c.n < cur;
        return (
          <button
            key={c.n}
            onClick={() => p.goChapter(c.n)}
            className="text-left rounded-xl p-2.5 border-2 transition-all"
            style={{
              borderColor: active ? "var(--accent)" : "var(--line)",
              background: active ? "#3fb8a926" : "var(--panel)",
              opacity: active || done ? 1 : 0.65,
            }}
          >
            <div className="flex items-center gap-2">
              <span
                className="w-6 h-6 shrink-0 rounded-full grid place-items-center text-xs font-bold"
                style={{ background: active ? "var(--accent)" : done ? "#334155" : "#1b2836", color: active ? "#000" : "inherit" }}
              >
                {done ? "✓" : c.n}
              </span>
              <span className="text-sm font-semibold leading-tight">{c.title}</span>
            </div>
            {!small && <div className="text-xs text-muted leading-snug mt-1">{c.text}</div>}
          </button>
        );
      })}
    </div>
  );
}

export function MemoryBox({ title, sub, items, state }: { title: string; sub: string; items: string[]; state: "used" | "changed" | null }) {
  const on = state !== null;
  return (
    <div className="rounded-xl p-3 border-2" style={{ borderColor: on ? "#f472b6" : "var(--line)", background: on ? "#f472b614" : "var(--panel)" }}>
      <div className="flex items-center justify-between">
        <span className="font-semibold text-sm">{title}</span>
        <span className="text-xs text-muted">
          {items.length} item{items.length === 1 ? "" : "s"}
        </span>
      </div>
      <div className="text-[11px] text-muted mb-2">{sub}</div>
      {items.length === 0 ? (
        <div className="text-xs text-muted italic">empty</div>
      ) : (
        <ul className="space-y-1">
          {items.map((t, k) => (
            <li key={k} className="text-xs rounded bg-[#0b1117] border border-line px-2 py-1.5">
              {t}
            </li>
          ))}
        </ul>
      )}
      {state === "used" && <div className="text-xs text-pink-300 mt-2 font-medium">← Triage is reading this memory right now</div>}
      {state === "changed" && <div className="text-xs text-pink-300 mt-2 font-medium">← This memory just changed</div>}
    </div>
  );
}

export function MemoryPanel({ p, row }: { p: StoryPlayer; row?: boolean }) {
  const m = p.memory;
  return (
    <div className={`grid ${row ? "sm:grid-cols-2" : ""} gap-3`}>
      <MemoryBox
        title="Short-term memory"
        sub="A notepad for this shift only. Wiped when the shift ends."
        items={m.st}
        state={m.use === "st" ? "used" : m.changed === "st" ? "changed" : null}
      />
      <MemoryBox
        title="Long-term (episodic) memory"
        sub="Permanent rules learned from past shifts. Kept in the database."
        items={m.ep}
        state={m.use === "ep" ? "used" : m.changed === "ep" ? "changed" : null}
      />
    </div>
  );
}

function Row({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="flex items-center justify-between gap-2">
      <span className="text-xs text-muted">{label}</span>
      {children}
    </div>
  );
}

export function Scoreboard({ p, cols = 3 }: { p: StoryPlayer; cols?: 1 | 3 }) {
  if (!p.story) return null;
  const { decided, corrected } = p.progress;
  return (
    <div className={`grid ${cols === 3 ? "sm:grid-cols-3" : ""} gap-2`}>
      {p.story.patients.map((r) => {
        const shown = decided.has(r.id);
        return (
          <div key={r.id} className="rounded-lg border border-line p-3" style={{ opacity: shown ? 1 : 0.35 }}>
            <div className="flex items-center justify-between mb-2">
              <span className="font-semibold">Patient {r.role}</span>
              <span className="text-[11px] text-muted">shift {r.shift}</span>
            </div>
            {shown ? (
              <div className="space-y-1.5">
                <Row label="Numbers only">
                  <Level n={r.rules_acuity} />
                </Row>
                <Row label="Triage decided">
                  <Level n={r.final_acuity} />
                </Row>
                <Row label="Correct answer">
                  {corrected.has(r.id) || r.correct ? <Level n={r.doctor_acuity} /> : <span className="text-muted text-xs">not known yet</span>}
                </Row>
                <div className={`text-sm font-semibold pt-1 ${r.correct ? "text-green-400" : "text-red-400"}`}>
                  {r.correct ? `✓ Right, thanks to ${r.memory_used === "short_term" ? "short-term" : "long-term"} memory` : "✗ Wrong: too low"}
                </div>
              </div>
            ) : (
              <div className="text-xs text-muted">not arrived yet</div>
            )}
          </div>
        );
      })}
    </div>
  );
}

export function StepList({ p }: { p: StoryPlayer }) {
  if (!p.story) return null;
  return (
    <div>
      {p.story.chapters.map((c) => (
        <div key={c.n} className="mb-1">
          <div className="text-[11px] uppercase tracking-wide text-muted mt-2 mb-1">
            {c.n}. {c.title}
          </div>
          {p.steps
            .map((s, idx) => ({ s, idx }))
            .filter(({ s }) => s.chapter === c.n)
            .map(({ s, idx }) => (
              <button
                key={s.n}
                onClick={() => p.go(idx)}
                className={`w-full text-left flex gap-2 items-start px-2 py-1 rounded text-xs ${idx === p.i ? "bg-[#1b2836]" : "hover:bg-[#151f2a]"} ${idx > p.i ? "opacity-45" : ""}`}
              >
                <span className="w-2 h-2 rounded-full mt-1 shrink-0" style={{ background: kindOf(s.kind).color }} />
                <span className="leading-snug">{s.title}</span>
              </button>
            ))}
        </div>
      ))}
      <div className="text-[11px] text-muted mt-3 border-t border-line pt-2">
        A real simulation run, not a script: {p.story.counts.messages} agent messages and {p.story.counts.decisions} logged decisions.
      </div>
    </div>
  );
}

export function ActorChips({ p }: { p: StoryPlayer }) {
  if (!p.step || !p.story) return null;
  const actorId = actorIdOf(p.step.agent);
  return (
    <div>
      <div className="flex flex-wrap items-center gap-1.5">
        {ACTORS.map((a) => {
          const active = a.id === actorId;
          const target = a.id === p.step!.to;
          return (
            <span
              key={a.id}
              className="flex items-center gap-1.5 rounded-full pl-1 pr-2.5 py-0.5 border text-xs transition-all"
              title={p.story!.roles[a.id]}
              style={{
                borderColor: active ? a.color : target ? "#facc15" : "var(--line)",
                background: active ? `${a.color}26` : "transparent",
                opacity: active || target ? 1 : 0.4,
              }}
            >
              <span className="w-5 h-5 rounded-full grid place-items-center text-[10px] font-bold text-black" style={{ background: a.color }}>
                {a.short}
              </span>
              {a.name}
              {active && p.step!.to && " →"}
              {target && " (receives)"}
            </span>
          );
        })}
      </div>
      {p.story.roles[actorId] && (
        <div className="text-xs text-muted mt-1.5">
          <b className="text-text">{p.step.agent_title}:</b> {p.story.roles[actorId]}
        </div>
      )}
    </div>
  );
}

export function StepCard({ p, large }: { p: StoryPlayer; large?: boolean }) {
  const s = p.step;
  if (!s) return null;
  const k = kindOf(s.kind);
  return (
    <div>
      <div className="flex flex-wrap items-center gap-2 mb-2 text-xs">
        <span className="font-semibold px-2 py-1 rounded text-black" style={{ background: k.color }}>
          {k.label}
        </span>
        <span className="px-2 py-0.5 rounded bg-[#1b2836]">Shift {s.shift}</span>
        {s.patient_role && <span className="px-2 py-0.5 rounded-full border border-line">Patient {s.patient_role}</span>}
        {s.highlight === "mistake" && <span className="text-red-400 font-semibold">✗ mistake</span>}
        {s.highlight === "improved" && <span className="text-green-400 font-semibold">✓ better decision</span>}
      </div>
      <div className={`${large ? "text-xl" : "text-lg"} font-semibold leading-snug`}>{s.title}</div>
      {s.text && <div className="text-sm text-muted mt-1.5 leading-relaxed">{s.text}</div>}
    </div>
  );
}

export const LevelLegend = () => (
  <div className="text-xs">
    <div className="text-muted mb-1.5">Urgency level (triage)</div>
    <div className="flex flex-col gap-1">
      {[1, 2, 3, 4, 5].map((n) => (
        <Level key={n} n={n} />
      ))}
    </div>
  </div>
);
