"use client";

import dynamic from "next/dynamic";
import { ActivityFeed, ApprovalsPanel, ControlPanel, InspectPanel, StatsPanel } from "@/components/hud/Hud";
import { AutoplayButton, AutoplayDirector } from "@/components/hud/Autoplay";
import { useSim } from "@/lib/store";

const HospitalScene = dynamic(() => import("@/components/world/HospitalScene"), { ssr: false });

export default function Home() {
  const connected = useSim((s) => s.connected);
  const cameraMode = useSim((s) => s.cameraMode);
  const toggleCamera = useSim((s) => s.toggleCamera);
  const quality = useSim((s) => s.quality);
  const setQuality = useSim((s) => s.setQuality);
  return (
    <div className="absolute inset-0">
      <HospitalScene />
      <div className="pointer-events-none absolute inset-0 p-3 flex justify-between">
        <div className="flex flex-col gap-3 pointer-events-auto">
          <StatsPanel />
          <ControlPanel />
        </div>
        <div className="flex flex-col gap-3 items-end pointer-events-auto">
          <ApprovalsPanel />
          <ActivityFeed />
          <InspectPanel />
        </div>
      </div>
      <AutoplayDirector />
      <div className="absolute bottom-3 left-1/2 -translate-x-1/2 panel px-3 py-1.5 text-xs text-muted flex items-center gap-3 whitespace-nowrap">
        <AutoplayButton />
        <button className="btn" onClick={toggleCamera}>
          {cameraMode === "follow" ? "Overhead view (V)" : "Third-person view (V)"}
        </button>
        <button className="btn" onClick={() => setQuality(quality === "high" ? "low" : "high")} title="Ambient occlusion, anti-aliasing and shadow resolution">
          Graphics: {quality === "high" ? "High" : "Low"}
        </button>
        {cameraMode === "tour"
          ? "Autoplay · camera follows the most urgent patient · V or Stop to take control"
          : cameraMode === "follow"
          ? "WASD move · Shift run · drag / Q R rotate camera · E inspect nearby · click anyone to inspect"
          : "Drag to pan · wheel to zoom · right-drag to rotate · WASD still moves the robot · click anyone to inspect"}
      </div>
      {!connected && (
        <div className="absolute top-1/2 left-1/2 -translate-x-1/2 -translate-y-1/2 panel p-4 text-sm max-w-sm">
          Waiting for the MedFlow backend at port 8100. Start it with{" "}
          <code className="text-accent">uv run uvicorn medflow.api.main:app --port 8100</code> in <code>backend/</code>.
        </div>
      )}
    </div>
  );
}
