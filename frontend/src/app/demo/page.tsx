"use client";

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
} from "@/components/demo/common";

export default function DemoPage() {
  const p = useStoryPlayer();

  if (p.error)
    return (
      <div className="p-8 text-sm">
        Could not load the demo from the backend: <span className="text-red-400">{p.error}</span>. Is the backend running on port 8100?
      </div>
    );
  if (!p.story || !p.step) return <div className="p-8 text-muted text-sm">Running the demo…</div>;

  return (
    <div className="h-full overflow-y-auto">
      <div className="max-w-6xl mx-auto px-4 py-5 space-y-4">
        <div className="flex flex-wrap items-start gap-4">
          <div className="flex-1 min-w-72">
            <div className="flex flex-wrap items-center gap-3 mb-1">
              <h1 className="text-xl font-semibold">How the agents learn from a mistake</h1>
              <DemoTabs />
            </div>
            <p className="text-sm text-muted leading-relaxed">
              Three patients arrive with the <b className="text-text">same problem</b>: mild chest pain, plus a history of heart disease.
              The vital signs look normal, so the computer rules think it is <b className="text-text">not urgent</b>. But because of the heart
              disease, it is really an <b className="text-text">emergency</b>. Watch the agents get it wrong once, get corrected, remember, and get
              it right next time.
            </p>
          </div>
          <div className="panel rounded-lg p-3">
            <LevelLegend />
          </div>
        </div>

        <ChapterCards p={p} />
        <Controls p={p} />

        <div className="grid lg:grid-cols-[1fr_340px] gap-4">
          <div className="space-y-4">
            <div className="rounded-xl p-5 border-2 transition-colors" style={{ borderColor: highlightColor(p.step.highlight), background: "var(--panel)" }}>
              <StepCard p={p} large />
              <div className="mt-4 pt-3 border-t border-line">
                <ActorChips p={p} />
              </div>
            </div>
            <MemoryPanel p={p} row />
            <div className="panel rounded-xl p-3">
              <div className="text-sm font-medium mb-2">Result: did triage give the right level?</div>
              <Scoreboard p={p} />
            </div>
          </div>
          <div className="panel rounded-xl p-3 lg:max-h-[760px] overflow-y-auto">
            <div className="text-xs text-muted mb-1">All steps (click one to jump)</div>
            <StepList p={p} />
          </div>
        </div>
        <p className="text-[11px] text-muted">
          Keys: ← → move between steps, Space plays or pauses. All patients are made up (synthetic); this is not medical advice.
        </p>
      </div>
    </div>
  );
}
