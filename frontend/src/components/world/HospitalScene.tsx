"use client";

import { Environment, KeyboardControls, MapControls, useKeyboardControls } from "@react-three/drei";
import { EffectComposer, N8AO, SMAA, ToneMapping } from "@react-three/postprocessing";
import { ToneMappingMode } from "postprocessing";
import { Canvas, useFrame, useThree } from "@react-three/fiber";
import { Suspense, useEffect, useMemo, useRef } from "react";
import { Vector3, type Group } from "three";
import { patientAvatar, staffAvatar, type Clip } from "@/lib/avatars";
import { patientPosition, staffPosition, type Placement } from "@/lib/layout";
import { useSim } from "@/lib/store";
import { ACUITY, type Patient, type Staff, type Zone } from "@/lib/types";
import { Building } from "./Building";
import { Npc } from "./Npc";
import { preloadPeople } from "./Person";
import { Player, type Controls } from "./Player";

const KEYMAP = [
  { name: "forward", keys: ["ArrowUp", "KeyW"] },
  { name: "back", keys: ["ArrowDown", "KeyS"] },
  { name: "left", keys: ["ArrowLeft", "KeyA"] },
  { name: "right", keys: ["ArrowRight", "KeyD"] },
  { name: "run", keys: ["ShiftLeft", "ShiftRight"] },
  { name: "interact", keys: ["KeyE"] },
];

preloadPeople();

function restClipFor(s: Staff, attending: boolean): Clip {
  if (attending) return s.role === "doctor" ? "talk" : "documents";
  if (s.role === "receptionist" || s.role === "pharmacist" || s.role === "administrator") return "documents";
  return "idle";
}

/** Press E to inspect the nearest character. */
function Interact({ playerRef, registry }: { playerRef: React.RefObject<Group | null>; registry: Map<string, Group> }) {
  const [sub] = useKeyboardControls<Controls>();
  const select = useSim((s) => s.select);
  useEffect(
    () =>
      sub(
        (s) => s.interact,
        (pressed) => {
          const p = playerRef.current;
          if (!pressed || !p) return;
          let best: string | null = null;
          let bestD = 3.2;
          registry.forEach((g, id) => {
            const d = g.position.distanceTo(p.position);
            if (d < bestD) {
              bestD = d;
              best = id;
            }
          });
          select(best);
        },
      ),
    [sub, playerRef, registry, select],
  );
  return null;
}

function CameraDrag({ yaw }: { yaw: React.RefObject<number> }) {
  // Right/left mouse drag on the canvas rotates the follow camera; Q/E keys handled via keyboard.
  useEffect(() => {
    let dragging = false;
    let lastX = 0;
    const down = (e: PointerEvent) => {
      if ((e.target as HTMLElement).tagName !== "CANVAS") return;
      dragging = true;
      lastX = e.clientX;
    };
    const move = (e: PointerEvent) => {
      if (!dragging) return;
      yaw.current = (yaw.current ?? 0) - (e.clientX - lastX) * 0.006;
      lastX = e.clientX;
    };
    const up = () => (dragging = false);
    const key = (e: KeyboardEvent) => {
      if (e.code === "KeyQ") yaw.current = (yaw.current ?? 0) + 0.12;
      if (e.code === "KeyR") yaw.current = (yaw.current ?? 0) - 0.12;
    };
    window.addEventListener("pointerdown", down);
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", up);
    window.addEventListener("keydown", key);
    return () => {
      window.removeEventListener("pointerdown", down);
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", up);
      window.removeEventListener("keydown", key);
    };
  }, [yaw]);
  return null;
}

/** Overhead (top-down) view: pan with drag, zoom with wheel, rotate with right-drag. */
function OverheadCamera() {
  const { camera } = useThree();
  useEffect(() => {
    camera.position.set(0, 40, 24);
    camera.lookAt(0, 0, 1);
  }, [camera]);
  return <MapControls makeDefault target={[0, 0, 1]} maxPolarAngle={Math.PI / 2.4} minDistance={12} maxDistance={80} />;
}

/** Autoplay camera: slow orbit around the hospital, swinging in on the selected (most urgent) patient. */
function TourCamera({ registry }: { registry: Map<string, Group> }) {
  const { camera } = useThree();
  const angle = useRef(0.6);
  const look = useRef(new Vector3(0, 0, 1));
  const goal = useMemo(() => new Vector3(), []);
  const aim = useMemo(() => new Vector3(), []);
  useFrame((_, rawDt) => {
    const dt = Math.min(rawDt, 0.1);
    angle.current += dt * 0.07;
    const sel = useSim.getState().selected;
    const g = sel ? registry.get(sel) : undefined;
    if (g) {
      // close, slowly circling shot of the focused patient
      aim.set(g.position.x, 1.0, g.position.z);
      goal.set(aim.x + Math.sin(angle.current) * 8, 12, aim.z + Math.cos(angle.current) * 8);
    } else {
      aim.set(0, 0, 1);
      goal.set(Math.sin(angle.current) * 30, 24, 1 + Math.cos(angle.current) * 30);
    }
    camera.position.lerp(goal, Math.min(1, dt * 0.9));
    look.current.lerp(aim, Math.min(1, dt * 1.6));
    camera.lookAt(look.current);
  });
  return null;
}

function Spin() {
  // keeps frameloop alive; in dev, exposes renderer stats for profiling
  useFrame(({ gl, scene }) => {
    if (process.env.NODE_ENV !== "production") Object.assign(window, { __medflowGl: gl.info.render, __medflowScene: scene });
  });
  return null;
}

export default function HospitalScene() {
  const snapshot = useSim((s) => s.snapshot);
  const selected = useSim((s) => s.selected);
  const select = useSim((s) => s.select);
  const cameraMode = useSim((s) => s.cameraMode);
  const toggleCamera = useSim((s) => s.toggleCamera);
  const quality = useSim((s) => s.quality);
  const high = quality === "high";
  const playerRef = useRef<Group>(null);
  const yaw = useRef(0);
  const registry = useMemo(() => new Map<string, Group>(), []);

  const patients = useMemo(() => snapshot?.patients ?? [], [snapshot]);
  const staff = snapshot?.staff ?? [];

  const patientViews = useMemo(
    () =>
      patients.map((p: Patient) => ({ p, place: patientPosition(p) })),
    [patients],
  );
  const patientPos = useMemo(() => {
    const m = new Map<string, Placement>();
    patientViews.forEach((v) => m.set(v.p.id, v.place));
    return m;
  }, [patientViews]);
  const patientZone = useMemo(() => new Map(patients.map((p) => [p.id, p.zone as Zone])), [patients]);

  const setQuality = useSim((s) => s.setQuality);
  useEffect(() => {
    if (new URLSearchParams(window.location.search).has("lite")) setQuality("low");
  }, [setQuality]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.code === "KeyV" && !(e.target instanceof HTMLInputElement)) toggleCamera();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [toggleCamera]);

  return (
    <KeyboardControls map={KEYMAP}>
      <Canvas shadows camera={{ position: [0, 9, 30], fov: 50 }} onPointerMissed={() => select(null)} dpr={high ? [1, 1.75] : 1}>
        <color attach="background" args={["#c9d6e2"]} />
        <fog attach="fog" args={["#c9d6e2", 45, 110]} />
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
        <Suspense fallback={null}>
          <Building
            beds={snapshot?.beds ?? []}
            focus={playerRef}
            waiting={snapshot?.metrics?.waiting_patients ?? 0}
            avgWait={snapshot?.metrics?.avg_current_wait ?? 0}
          />
        </Suspense>
        {patientViews.map(({ p, place }) => (
          <Npc
            key={p.id}
            id={p.id}
            label={p.acuity ? `${p.name} · ESI ${p.acuity}` : p.name}
            zone={p.zone}
            place={place}
            avatar={patientAvatar(p)}
            restClip={p.zone === "exit" ? "walk" : "idle"}
            walkClip={p.acuity && p.acuity <= 2 ? "injured" : "walk"}
            ring={p.acuity ? ACUITY[p.acuity].color : null}
            pulse={p.escalated && p.status === "waiting_care"}
            selected={selected === p.id}
            onSelect={select}
            registry={registry}
          />
        ))}
        {staff
          .filter((s) => s.available || s.role !== "doctor" || s.zone === "office")
          .map((s) => {
            const sp = staffPosition(s, patientPos);
            const zone: Zone =
              sp.attending && s.busy_with && patientZone.get(s.busy_with) ? (patientZone.get(s.busy_with) as Zone) : s.zone;
            return (
              <Npc
                key={s.id}
                id={s.id}
                label={s.name.replace(" (Reception)", "").replace(" (on call)", "")}
                zone={zone}
                place={{ pos: sp.pos, pose: "stand", yaw: sp.yaw }}
                avatar={staffAvatar(s)}
                restClip={restClipFor(s, sp.attending)}
                ring={s.busy_with ? "#38bdf8" : null}
                selected={selected === s.id}
                onSelect={select}
                registry={registry}
              />
            );
          })}
        <Suspense fallback={null}>
          <Player playerRef={playerRef} cameraYaw={yaw} />
        </Suspense>
        {cameraMode === "overhead" && <OverheadCamera />}
        {cameraMode === "tour" && <TourCamera registry={registry} />}
        <Interact playerRef={playerRef} registry={registry} />
        <Spin />
        {high && (
          <EffectComposer multisampling={0}>
            <N8AO aoRadius={0.8} distanceFalloff={0.6} intensity={2.2} halfRes />
            <ToneMapping mode={ToneMappingMode.AGX} />
            <SMAA />
          </EffectComposer>
        )}
      </Canvas>
      {cameraMode === "follow" && <CameraDrag yaw={yaw} />}
    </KeyboardControls>
  );
}
