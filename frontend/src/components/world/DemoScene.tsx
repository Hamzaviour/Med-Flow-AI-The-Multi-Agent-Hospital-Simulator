"use client";

// Replays the demo run in the 3D hospital: everyone stands where the simulation had them at that minute,
// the camera follows whoever the current step is about, and a speech bubble says what is happening.
import { Environment, Html, MapControls } from "@react-three/drei";
import { EffectComposer, N8AO, SMAA, ToneMapping } from "@react-three/postprocessing";
import { Canvas, useFrame, useThree } from "@react-three/fiber";
import { ToneMappingMode } from "postprocessing";
import { Suspense, useEffect, useMemo, useRef } from "react";
import { Vector3, type Group } from "three";
import type { MapControls as MapControlsImpl } from "three-stdlib";
import { actorIdOf, kindOf, LEVEL_COLOR, type Step, type World } from "@/components/demo/common";
import { patientAvatar, staffAvatar, type Clip } from "@/lib/avatars";
import { patientPosition, staffPosition, type Placement } from "@/lib/layout";
import type { Staff, Zone } from "@/lib/types";
import { Building } from "./Building";
import { Npc } from "./Npc";
import { preloadPeople } from "./Person";

preloadPeople();

const ACTOR_NAME: Record<string, string> = {
  triage_agent: "Triage Agent",
  doctor: "Doctor",
  emergency_agent: "Emergency Agent",
  allocation_agent: "Allocation Agent",
  supervisor_agent: "Supervisor Agent",
  environment: "Hospital",
};

function restClipFor(s: Staff, attending: boolean): Clip {
  if (attending) return s.role === "doctor" ? "talk" : "documents";
  if (s.role !== "doctor" && s.role !== "nurse") return "documents";
  return "idle";
}

/** Who the camera and the bubble should point at for a step. */
function focusIdOf(step: Step | undefined, world: World): string | null {
  if (!step) return null;
  if (step.agent === "supervisor_agent") return "A1"; // the administrator in the office stands in for the supervisor
  if (step.patient && world.patients.some((p) => p.id === step.patient)) return step.patient;
  if (step.agent === "triage_agent") return "N1";
  return null;
}

function Director({ registry, focusId, auto }: { registry: Map<string, Group>; focusId: string | null; auto: boolean }) {
  const { camera, controls } = useThree();
  const target = useMemo(() => new Vector3(), []);
  const offset = useMemo(() => new Vector3(), []);
  useEffect(() => {
    camera.position.set(4, 15, 17);
    camera.lookAt(4, 0, 4);
  }, [camera]);
  useFrame((_, dt) => {
    const c = controls as unknown as MapControlsImpl | null;
    const g = focusId ? registry.get(focusId) : null;
    if (!auto || !c || !g) return;
    target.set(g.position.x, 0, g.position.z);
    offset.copy(camera.position).sub(c.target);
    const k = Math.min(1, dt * 2.2);
    c.target.lerp(target, k);
    camera.position.copy(c.target).add(offset);
    c.update();
  });
  return <MapControls makeDefault target={[4, 0, 4]} maxPolarAngle={Math.PI / 2.4} minDistance={8} maxDistance={70} />;
}

function Bubble({ registry, focusId, step }: { registry: Map<string, Group>; focusId: string | null; step: Step }) {
  const ref = useRef<Group>(null);
  useFrame(() => {
    const g = focusId ? registry.get(focusId) : null;
    if (!ref.current) return;
    ref.current.visible = !!g;
    if (g) ref.current.position.set(g.position.x, 2.6, g.position.z);
  });
  const k = kindOf(step.kind);
  const actor = ACTOR_NAME[actorIdOf(step.agent)] ?? step.agent_title;
  return (
    <group ref={ref}>
      <Html center style={{ pointerEvents: "none" }} zIndexRange={[20, 0]}>
        <div
          style={{
            transform: "translateY(-50%)",
            width: 260,
            background: "rgba(11,17,23,0.92)",
            border: `2px solid ${k.color}`,
            borderRadius: 12,
            padding: "8px 10px",
            color: "#e6edf3",
            fontSize: 13,
            lineHeight: 1.35,
            boxShadow: "0 6px 20px rgba(0,0,0,0.35)",
          }}
        >
          <div style={{ fontSize: 11, color: k.color, fontWeight: 600, marginBottom: 3 }}>
            {actor}
            {step.to_title ? ` → ${step.to_title}` : ""} · {k.label}
          </div>
          <div style={{ fontWeight: 600 }}>{step.title}</div>
        </div>
        <div style={{ width: 0, height: 0, margin: "0 auto", borderLeft: "8px solid transparent", borderRight: "8px solid transparent", borderTop: `8px solid ${k.color}`, transform: "translateY(-50%)" }} />
      </Html>
    </group>
  );
}

export default function DemoScene({
  world,
  step,
  roles,
  autoCam,
  names,
  high,
}: {
  world: World;
  step: Step | undefined;
  roles: Record<string, string>; // patient id -> "A" | "B" | "C"
  autoCam: boolean;
  names: boolean;
  high: boolean;
}) {
  const registry = useMemo(() => new Map<string, Group>(), []);
  const focusRef = useRef<Group>(null);
  const focusId = focusIdOf(step, world);

  const patientViews = useMemo(() => world.patients.filter((p) => p.zone !== "exit").map((p) => ({ p, place: patientPosition(p) })), [world]);
  const patientPos = useMemo(() => {
    const m = new Map<string, Placement>();
    patientViews.forEach((v) => m.set(v.p.id, v.place));
    return m;
  }, [patientViews]);
  const patientZone = useMemo(() => new Map(world.patients.map((p) => [p.id, p.zone as Zone])), [world]);

  return (
    <Canvas shadows camera={{ position: [4, 15, 17], fov: 50 }} dpr={high ? [1, 1.75] : 1}>
      <color attach="background" args={["#c9d6e2"]} />
      <fog attach="fog" args={["#c9d6e2", 55, 120]} />
      <Suspense fallback={null}>
        <Environment files="/hdri/hospital_room.hdr" environmentIntensity={0.55} />
      </Suspense>
      <hemisphereLight args={["#eef5ff", "#8a8f7a", 0.55]} />
      <directionalLight
        position={[14, 26, 16]}
        intensity={2.2}
        color="#fff6e8"
        castShadow
        shadow-mapSize={high ? [2048, 2048] : [1024, 1024]}
        shadow-bias={-0.0004}
        shadow-normalBias={0.03}
        shadow-camera-left={-32}
        shadow-camera-right={32}
        shadow-camera-top={34}
        shadow-camera-bottom={-28}
      />
      <group ref={focusRef} />
      <Suspense fallback={null}>
        <Building beds={world.beds} focus={focusRef} waiting={world.patients.filter((p) => p.zone === "waiting").length} avgWait={0} />
      </Suspense>
      {patientViews.map(({ p, place }) => {
        const role = roles[p.id];
        return (
          <Npc
            key={p.id}
            id={p.id}
            label={`Patient ${role ?? p.id}${p.acuity ? ` · level ${p.acuity}` : ""}`}
            zone={p.zone}
            place={place}
            avatar={patientAvatar(p)}
            restClip="idle"
            walkClip="walk"
            ring={p.acuity ? LEVEL_COLOR[p.acuity] : "#94a3b8"}
            selected={focusId === p.id}
            showLabel={names}
            labelSize={0.34}
            onSelect={() => {}}
            registry={registry}
          />
        );
      })}
      {world.staff
        .filter((s) => s.available || s.role !== "doctor" || s.zone === "office")
        .map((s) => {
          const sp = staffPosition(s, patientPos);
          const zone: Zone = sp.attending && s.busy_with && patientZone.get(s.busy_with) ? (patientZone.get(s.busy_with) as Zone) : s.zone;
          const isSupervisor = s.id === "A1";
          return (
            <Npc
              key={s.id}
              id={s.id}
              label={isSupervisor ? "Supervisor Agent (office)" : s.id === "N1" ? `${s.name} · Triage` : s.name.replace(" (Reception)", "").replace(" (on call)", "")}
              zone={zone}
              place={{ pos: sp.pos, pose: "stand", yaw: sp.yaw }}
              avatar={staffAvatar(s)}
              restClip={restClipFor(s, sp.attending)}
              ring={isSupervisor ? "#fb923c" : s.busy_with ? "#38bdf8" : null}
              selected={focusId === s.id}
              showLabel={names && (s.role === "doctor" || s.id === "N1" || isSupervisor)}
              labelSize={0.3}
              onSelect={() => {}}
              registry={registry}
            />
          );
        })}
      {step && <Bubble registry={registry} focusId={focusId} step={step} />}
      <Director registry={registry} focusId={focusId} auto={autoCam} />
      {high && (
        <EffectComposer multisampling={0}>
          <N8AO aoRadius={0.8} distanceFalloff={0.6} intensity={2.2} halfRes />
          <ToneMapping mode={ToneMappingMode.AGX} />
          <SMAA />
        </EffectComposer>
      )}
    </Canvas>
  );
}
