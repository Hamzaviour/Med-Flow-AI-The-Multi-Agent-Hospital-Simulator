"use client";

// Third-person player: the hospital supervisor (Microsoft Rocketbox avatar, MIT licence).
import { useKeyboardControls } from "@react-three/drei";
import { useFrame, useThree } from "@react-three/fiber";
import { useRef, useState } from "react";
import { Group, Vector3 } from "three";
import { PLAYER_AVATAR, type Clip } from "@/lib/avatars";
import { BOUNDS, blocked } from "@/lib/layout";
import { useSim } from "@/lib/store";
import { Person } from "./Person";

/** Player position, shared with NPC labels and the wall cutaway without React re-renders. */
export const playerFocus = new Vector3(0, 0, 20);

export type Controls = "forward" | "back" | "left" | "right" | "run" | "interact";

const WALK = 1.9;
const RUN = 4.5;

export function Player({
  playerRef,
  cameraYaw,
}: {
  playerRef: React.RefObject<Group | null>;
  cameraYaw: React.RefObject<number>;
}) {
  const [, getKeys] = useKeyboardControls<Controls>();
  const { camera } = useThree();
  const camTarget = useRef(new Vector3());
  const cameraMode = useSim((s) => s.cameraMode);
  const [clip, setClip] = useState<Clip>("idle");
  const clipRef = useRef<Clip>("idle");

  useFrame((_, rawDt) => {
    const g = playerRef.current;
    if (!g) return;
    const dt = Math.min(rawDt, 0.1);
    if (process.env.NODE_ENV !== "production") (window as unknown as { __medflowPlayer?: unknown }).__medflowPlayer = g.position;
    playerFocus.copy(g.position);
    const { forward, back, left, right, run } = getKeys();
    const yaw = cameraMode === "follow" ? (cameraYaw.current ?? 0) : 0;
    let mx = 0;
    let mz = 0;
    if (forward) mz -= 1;
    if (back) mz += 1;
    if (left) mx -= 1;
    if (right) mx += 1;
    const moving = mx !== 0 || mz !== 0;
    if (moving) {
      const len = Math.hypot(mx, mz);
      mx /= len;
      mz /= len;
      const sin = Math.sin(yaw);
      const cos = Math.cos(yaw);
      const wx = mx * cos + mz * sin;
      const wz = -mx * sin + mz * cos;
      const speed = run ? RUN : WALK;
      // move each axis separately so the player slides along walls
      const nx = Math.min(BOUNDS.x2 + 14, Math.max(BOUNDS.x1 - 14, g.position.x + wx * speed * dt));
      if (!blocked(nx, g.position.z)) g.position.x = nx;
      const nz = Math.min(BOUNDS.z2 + 18, Math.max(BOUNDS.z1 - 8, g.position.z + wz * speed * dt));
      if (!blocked(g.position.x, nz)) g.position.z = nz;
      let diff = Math.atan2(wx, wz) - g.rotation.y;
      diff = Math.atan2(Math.sin(diff), Math.cos(diff));
      g.rotation.y += diff * Math.min(1, dt * 12);
    }
    const next: Clip = moving ? (run ? "run" : "walk") : "idle";
    if (next !== clipRef.current) {
      clipRef.current = next;
      setClip(next);
    }
    if (cameraMode !== "follow") return; // overhead mode: MapControls owns the camera
    const dist = 7.5;
    const height = 6.2;
    camTarget.current.set(g.position.x + Math.sin(yaw) * dist, height, g.position.z + Math.cos(yaw) * dist);
    camera.position.lerp(camTarget.current, Math.min(1, dt * 5));
    camera.lookAt(g.position.x, 1.1, g.position.z);
  });

  return (
    <group ref={playerRef} position={[0, 0, 20]} rotation={[0, Math.PI, 0]}>
      <Person model={PLAYER_AVATAR.model} sex={PLAYER_AVATAR.sex} clip={clip} timeScale={clip === "walk" ? 1.2 : 1} />
      <mesh rotation={[-Math.PI / 2, 0, 0]} position={[0, 0.03, 0]}>
        <ringGeometry args={[0.38, 0.46, 40]} />
        <meshBasicMaterial color="#2dd4bf" transparent opacity={0.8} depthWrite={false} />
      </mesh>
    </group>
  );
}
