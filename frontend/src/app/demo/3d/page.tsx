"use client";

import dynamic from "next/dynamic";
import { useEffect, useMemo, useState } from "react";
import {
  ActorChips,
  ChapterCards,
  Controls,
  DemoTabs,
  LevelLegend,
  MemoryPanel,
  Scoreboard,
  StepCard,
  StepList,
  highlightColor,
  useStoryPlayer,
  type World,
} from "@/components/demo/common";
import { useSim } from "@/lib/store";

const DemoScene = dynamic(() => import("@/components/world/DemoScene"), { ssr: false });

type Tab = "memory" | "results" | "steps";
interface Layout {
  parts: boolean; // story chapters at the top
  side: boolean; // right-hand panel
  caption: boolean; // bottom caption + controls
  legend: boolean;
  names: boolean;
  autoCam: boolean;
  tab: Tab;
}
const DEFAULT_LAYOUT: Layout = { parts: true, side: true, caption: true, legend: false, names: true, autoCam: true, tab: "memory" };
const KEY = "medflow-demo3d-layout";

function readLayout(): Layout {
  try {
    const raw = window.localStorage.getItem(KEY);
    return raw ? { ...DEFAULT_LAYOUT, ...JSON.parse(raw) } : DEFAULT_LAYOUT;
  } catch {
    return DEFAULT_LAYOUT;
  }
}

export default function Demo3DPage() {
  const p = useStoryPlayer(4200);
  const [layout, setLayout] = useState<Layout>(DEFAULT_LAYOUT);
  const quality = useSim((s) => s.quality);
  const setQuality = useSim((s) => s.setQuality);

  // Restore the viewer's panel choices; the 3D story always uses the top-down camera (walls cut away).
  useEffect(() => {
    const t = setTimeout(() => setLayout(readLayout()), 0);
    const before = useSim.getState().cameraMode;
    useSim.setState({ cameraMode: "overhead" });
    return () => {
      clearTimeout(t);
      useSim.setState({ cameraMode: before });
    };
  }, []);
  const set = (patch: Partial<Layout>) =>
    setLayout((l) => {
      const next = { ...l, ...patch };
      try {
        window.localStorage.setItem(KEY, JSON.stringify(next));
      } catch {
        /* storage unavailable: keep the choice for this visit only */
      }
      return next;
    });

  const world: World | null = useMemo(() => {
    if (!p.story?.world || !p.step) return null;
    const ticks = Object.keys(p.story.world)
      .map(Number)
      .sort((a, b) => a - b);
    const t = [...ticks].reverse().find((x) => x <= p.step!.tick) ?? ticks[0];
    const w = p.story.world[String(t)];
    // Show only this shift's patients: the earlier ones are on their way home and would clutter the view.
    const shiftOf = new Map(p.story.patients.map((r) => [r.id, r.shift]));
    return { ...w, patients: w.patients.filter((x) => (shiftOf.get(x.id) ?? p.step!.shift) === p.step!.shift) };
  }, [p.story, p.step]);
  const roles = useMemo(() => Object.fromEntries((p.story?.patients ?? []).map((r) => [r.id, r.role])), [p.story]);

  if (p.error)
    return (
      <div className="p-8 text-sm">
        Could not load the demo from the backend: <span className="text-red-400">{p.error}</span>. Is the backend running on port 8100?
      </div>
    );

  return (
    <div className="relative h-full w-full overflow-hidden bg-[#c9d6e2]">
      {world && p.step && (
        <DemoScene world={world} step={p.step} roles={roles} autoCam={layout.autoCam} names={layout.names} high={quality === "high"} />
      )}
      {!world && <div className="absolute inset-0 grid place-items-center text-slate-700 text-sm">Running the demo…</div>}

      {/* top bar: page tabs + layout switches */}
      <div className="absolute top-3 left-3 right-3 flex flex-wrap items-start gap-2 pointer-events-none">
        <div className="panel rounded-xl px-3 py-2 flex items-center gap-3 pointer-events-auto">
          <span className="font-semibold text-sm">How the agents learn</span>
          <DemoTabs />
        </div>
        <div className="panel rounded-xl px-3 py-2 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs pointer-events-auto ml-auto">
          <span className="text-muted">Show:</span>
          {(
            [
              ["parts", "Story parts"],
              ["caption", "Caption"],
              ["side", "Side panel"],
              ["legend", "Levels"],
              ["names", "Names"],
              ["autoCam", "Auto camera"],
            ] as [keyof Layout, string][]
          ).map(([k, label]) => (
            <label key={k} className="flex items-center gap-1 cursor-pointer">
              <input type="checkbox" checked={layout[k] as boolean} onChange={(e) => set({ [k]: e.target.checked })} />
              {label}
            </label>
          ))}
          <button
            className="px-2 py-0.5 rounded border border-line text-muted hover:text-text"
            onClick={() => setQuality(quality === "high" ? "low" : "high")}
            title="Low is smoother on laptops"
          >
            Graphics: {quality === "high" ? "High" : "Low"}
          </button>
        </div>
      </div>

      {layout.parts && p.story && p.step && (
        <div className={`absolute top-[68px] left-3 ${layout.side ? "right-[372px]" : "right-3"} pointer-events-auto`}>
          <ChapterCards p={p} small />
        </div>
      )}

      {layout.legend && (
        <div className={`absolute ${layout.parts ? "top-[124px]" : "top-[68px]"} left-3 panel rounded-xl p-3 pointer-events-auto`}>
          <LevelLegend />
        </div>
      )}

      {layout.side && p.story && p.step && (
        <div className="absolute top-[68px] right-3 bottom-3 w-[356px] panel rounded-xl flex flex-col pointer-events-auto">
          <div className="flex border-b border-line text-sm">
            {(
              [
                ["memory", "Memory"],
                ["results", "Results"],
                ["steps", "All steps"],
              ] as [Tab, string][]
            ).map(([t, label]) => (
              <button
                key={t}
                onClick={() => set({ tab: t })}
                className={`flex-1 py-2 ${layout.tab === t ? "text-text border-b-2 border-accent" : "text-muted hover:text-text"}`}
              >
                {label}
              </button>
            ))}
            <button className="px-3 text-muted hover:text-text" onClick={() => set({ side: false })} title="Hide panel">
              ×
            </button>
          </div>
          <div className="p-3 overflow-y-auto flex-1">
            {layout.tab === "memory" && <MemoryPanel p={p} />}
            {layout.tab === "results" && <Scoreboard p={p} cols={1} />}
            {layout.tab === "steps" && <StepList p={p} />}
          </div>
        </div>
      )}

      {layout.caption && p.story && p.step && (
        <div className={`absolute bottom-3 left-3 ${layout.side ? "right-[372px]" : "right-3"} pointer-events-auto`}>
          <div className="rounded-xl p-4 border-2 backdrop-blur" style={{ borderColor: highlightColor(p.step.highlight), background: "var(--panel)" }}>
            <StepCard p={p} />
            <div className="mt-2">
              <ActorChips p={p} />
            </div>
            <div className="mt-3 pt-3 border-t border-line">
              <Controls p={p} compact />
            </div>
          </div>
        </div>
      )}
      {!layout.caption && (
        <button className="absolute bottom-3 left-3 panel rounded-lg px-3 py-1.5 text-sm pointer-events-auto" onClick={() => set({ caption: true })}>
          Show caption
        </button>
      )}
    </div>
  );
}
