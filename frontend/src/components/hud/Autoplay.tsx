"use client";

// Autoplay: a hands-free tour of the 3D hospital. It runs every scenario in turn at 2x speed,
// flies a cinematic camera around the building, and keeps the most urgent patient selected so the
// inspect panel and the agent feed show what the agents are doing with them.
import { useCallback, useEffect, useState } from "react";
import { post } from "@/lib/api";
import { useSim } from "@/lib/store";
import type { Patient } from "@/lib/types";

export const TOUR: { key: string; title: string; shows: string }[] = [
  { key: "emergency_arrival", title: "Emergency patient arrival", shows: "Triage → Emergency → Allocation → Resource agents coordinate a critical patient" },
  { key: "overcrowding", title: "Hospital overcrowding", shows: "Supervisor observes the queue, asks for approval, reflects and adapts policy" },
  { key: "doctor_unavailable", title: "Doctor unavailability", shows: "Allocation Agent adapts: a general doctor takes the critical patient" },
  { key: "bed_shortage", title: "Bed shortage", shows: "Bed & Resource Agent reallocates beds and warns the Supervisor" },
  { key: "normal", title: "Normal day", shows: "Baseline patient flow with doctor feedback into triage memory" },
];
export const STAGE_MS = 45_000;
const FOCUS_MS = 7_000;

/** Most urgent patient still in the hospital: escalated first, then lowest acuity, then longest wait. */
export function urgentPatient(patients: Patient[]): Patient | null {
  const active = patients.filter((p) => p.zone !== "exit" && p.status !== "discharged");
  if (!active.length) return null;
  return [...active].sort(
    (a, b) =>
      Number(b.escalated) - Number(a.escalated) ||
      (a.acuity ?? 6) - (b.acuity ?? 6) ||
      a.arrived_at - b.arrived_at,
  )[0];
}

export function AutoplayButton() {
  const autoplay = useSim((s) => s.autoplay);
  const setAutoplay = useSim((s) => s.setAutoplay);
  return (
    <button
      className={`btn ${autoplay ? "btn-accent" : ""}`}
      onClick={() => setAutoplay(!autoplay)}
      title="Hands-free tour: runs every scenario in turn with a cinematic camera"
    >
      {autoplay ? "■ Stop autoplay" : "▶ Autoplay"}
    </button>
  );
}

/** Drives the tour while autoplay is on, and shows what is playing. */
export function AutoplayDirector() {
  const autoplay = useSim((s) => s.autoplay);
  return autoplay ? <AutoplayRun /> : null; // mounting fresh restarts the tour at scenario 1
}

function AutoplayRun() {
  const setAutoplay = useSim((s) => s.setAutoplay);
  const select = useSim((s) => s.select);
  const [stage, setStage] = useState(0);
  const [stageStart, setStageStart] = useState(() => Date.now());
  const [now, setNow] = useState(() => Date.now());
  const advance = useCallback(() => {
    setStage((n) => n + 1);
    setStageStart(Date.now());
  }, []);

  // Speed the simulation up while touring, restore 1x afterwards.
  useEffect(() => {
    post("/api/sim/resume").catch(() => {});
    post("/api/sim/speed", { tick_seconds: 0.5 }).catch(() => {});
    const clock = setInterval(() => setNow(Date.now()), 250);
    return () => {
      clearInterval(clock);
      post("/api/sim/speed", { tick_seconds: 1 }).catch(() => {});
    };
  }, []);

  // Each stage: start its scenario, then advance after STAGE_MS (loops forever).
  useEffect(() => {
    post(`/api/scenarios/${TOUR[stage % TOUR.length].key}/run`, { fresh: false }).catch(() => {});
    const next = setTimeout(advance, STAGE_MS);
    return () => clearTimeout(next);
  }, [stage, advance]);

  // Keep the most urgent patient in focus (the tour camera follows the selection).
  useEffect(() => {
    const pick = () => {
      const p = urgentPatient(useSim.getState().snapshot?.patients ?? []);
      select(p ? p.id : null);
    };
    const first = setTimeout(pick, 2500);
    const every = setInterval(pick, FOCUS_MS);
    return () => {
      clearTimeout(first);
      clearInterval(every);
    };
  }, [stage, select]);

  const s = TOUR[stage % TOUR.length];
  const elapsed = Math.max(0, now - stageStart);
  const pct = Math.min(100, (elapsed / STAGE_MS) * 100);
  return (
    <div className="absolute top-3 left-1/2 -translate-x-1/2 panel px-4 py-2.5 w-[520px] pointer-events-auto">
      <div className="flex items-center gap-3">
        <span className="inline-block w-2 h-2 rounded-full bg-red-500 animate-pulse" />
        <span className="label">Autoplay · scenario {(stage % TOUR.length) + 1} of {TOUR.length}</span>
        <span className="text-xs text-muted ml-auto tabular-nums">{Math.max(0, Math.ceil((STAGE_MS - elapsed) / 1000))}s</span>
        <button className="btn" onClick={advance}>
          Next ›
        </button>
        <button className="btn" onClick={() => setAutoplay(false)}>
          Stop
        </button>
      </div>
      <div className="font-semibold mt-1">{s.title}</div>
      <div className="text-xs text-muted">{s.shows}</div>
      <div className="h-1 bg-[#1f2a36] rounded mt-2">
        <div className="h-full rounded bg-[#3fb8a9]" style={{ width: `${pct}%` }} />
      </div>
    </div>
  );
}
