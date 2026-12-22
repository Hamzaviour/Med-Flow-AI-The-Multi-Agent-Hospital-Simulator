"use client";

import { Billboard, Text } from "@react-three/drei";
import { useFrame } from "@react-three/fiber";
import { Suspense, useEffect, useRef, useState } from "react";
import type { Group, Mesh } from "three";
import type { Avatar, Clip } from "@/lib/avatars";
import { route, type Placement, type V2 } from "@/lib/layout";
import type { Zone } from "@/lib/types";
import { Person } from "./Person";
import { playerFocus } from "./Player";
import { useSim } from "@/lib/store";

export interface NpcProps {
  id: string;
  label: string;
  zone: Zone;
  place: Placement;
  avatar: Avatar;
  restClip: Clip; // what they do once they arrive (standing)
  walkClip?: Clip;
  ring?: string | null;
  pulse?: boolean;
  selected?: boolean;
  showLabel?: boolean;
  labelSize?: number;
  onSelect: (id: string) => void;
  registry: Map<string, Group>;
}

const WALK_SPEED = 1.7;
const RUN_SPEED = 4.2;
const RUN_IF_FARTHER = 7; // metres left on the route

function pathLength(from: { x: number; z: number }, path: V2[]): number {
  let d = 0;
  let px = from.x;
  let pz = from.z;
  for (const [x, z] of path) {
    d += Math.hypot(x - px, z - pz);
    px = x;
    pz = z;
  }
  return d;
}

type Gait = "rest" | "walk" | "run";

export function Npc(props: NpcProps) {
  const { id, label, zone, place, avatar, restClip, walkClip = "walk", ring, pulse, selected, showLabel, labelSize = 0.17, onSelect, registry } = props;
  const group = useRef<Group>(null);
  const figure = useRef<Group>(null);
  const ringRef = useRef<Mesh>(null);
  const labelRef = useRef<Group>(null);
  const overhead = useSim((st) => st.cameraMode === "overhead");
  const path = useRef<V2[]>([]);
  const lastZone = useRef<Zone | null>(null);
  const [gait, setGait] = useState<Gait>("rest");
  const gaitRef = useRef<Gait>("rest");

  useEffect(() => {
    const g = group.current;
    if (!g) return;
    registry.set(id, g);
    return () => {
      registry.delete(id);
    };
  }, [id, registry]);

  const [tx, tz] = place.pos;
  useEffect(() => {
    const g = group.current;
    if (!g) return;
    if (lastZone.current === null) {
      // first appearance: patients walk in from the street, staff start at their post
      if (id.startsWith("P-") && zone !== "exit") {
        g.position.set(tx * 0.2, 0, 22);
        path.current = [[tx * 0.2, 18.5], ...route("entrance", zone, [tx, tz])];
      } else {
        g.position.set(tx, 0, tz);
        path.current = [];
      }
    } else {
      path.current = route(lastZone.current, zone, [tx, tz]);
    }
    lastZone.current = zone;
  }, [zone, tx, tz, id]);

  useFrame((state, rawDt) => {
    const g = group.current;
    const f = figure.current;
    if (!g || !f) return;
    const dt = Math.min(rawDt, 0.1);
    const next = path.current[0];
    let nextGait: Gait = "rest";
    if (next) {
      const remaining = pathLength(g.position, path.current);
      nextGait = remaining > RUN_IF_FARTHER ? "run" : "walk";
      const speed = nextGait === "run" ? RUN_SPEED : WALK_SPEED;
      const dx = next[0] - g.position.x;
      const dz = next[1] - g.position.z;
      const dist = Math.hypot(dx, dz);
      const step = speed * dt;
      if (dist <= step) {
        g.position.x = next[0];
        g.position.z = next[1];
        path.current.shift();
      } else {
        g.position.x += (dx / dist) * step;
        g.position.z += (dz / dist) * step;
        turnTowards(g, Math.atan2(dx, dz), dt * 10);
      }
    }
    if (nextGait !== gaitRef.current) {
      gaitRef.current = nextGait;
      setGait(nextGait);
    }

    const arrived = path.current.length === 0;
    if (arrived && place.pose === "lie") {
      // lie on the bed: pivot at the feet, head towards the bed head
      g.rotation.y = place.bedYaw ?? 0;
      f.rotation.set(-Math.PI / 2, 0, 0);
      f.position.set(0, 0.74, 0.86);
    } else if (arrived && place.pose === "sit") {
      turnTowards(g, place.yaw, dt * 8);
      f.rotation.set(0, 0, 0);
      f.position.set(0, (place.seat ?? 0.46) - 0.46, 0.12);
    } else {
      if (arrived) turnTowards(g, place.yaw, dt * 6);
      f.rotation.set(0, 0, 0);
      f.position.set(0, 0, 0);
    }
    if (labelRef.current) {
      const near = !overhead && g.position.distanceTo(playerFocus) < 6.5;
      labelRef.current.visible = !!selected || !!pulse || !!showLabel || near;
    }
    if (ringRef.current) {
      const s = pulse ? 1 + 0.25 * Math.sin(state.clock.elapsedTime * 6) : 1;
      ringRef.current.scale.set(s, s, s);
    }
  });

  const arrivedPose = gait === "rest" ? place.pose : "stand";
  const clip: Clip =
    gait === "run" ? "run" : gait === "walk" ? walkClip : arrivedPose === "lie" ? "breathe" : arrivedPose === "sit" ? "sit" : restClip;

  return (
    <group ref={group}>
      <group ref={figure}>
        <Suspense fallback={null}>
          <Person model={avatar.model} sex={avatar.sex} clip={clip} timeScale={gait === "walk" ? 1.15 : 1} />
        </Suspense>
      </group>
      {/* invisible hit box: skinned meshes are expensive to raycast */}
      <mesh
        position={[0, 0.9, 0]}
        onClick={(e) => {
          e.stopPropagation();
          onSelect(id);
        }}
      >
        <boxGeometry args={[0.7, 1.8, 0.7]} />
        <meshBasicMaterial transparent opacity={0} depthWrite={false} />
      </mesh>
      {ring && (
        <mesh ref={ringRef} rotation={[-Math.PI / 2, 0, 0]} position={[0, 0.03, 0]}>
          <ringGeometry args={[0.42, 0.52, 40]} />
          <meshBasicMaterial color={ring} transparent opacity={0.85} depthWrite={false} />
        </mesh>
      )}
      {selected && (
        <mesh rotation={[-Math.PI / 2, 0, 0]} position={[0, 0.035, 0]}>
          <ringGeometry args={[0.62, 0.7, 40]} />
          <meshBasicMaterial color="#ffffff" depthWrite={false} />
        </mesh>
      )}
      <Billboard ref={labelRef} position={[0, arrivedPose === "lie" ? 1.45 : 2.05, 0]}>
        <Text
          fontSize={labelSize}
          color={ring ?? "#f1f5f9"}
          outlineWidth={labelSize * 0.1}
          outlineColor="#0b1117"
          anchorY="bottom"
          fillOpacity={selected ? 1 : 0.9}
        >
          {label}
        </Text>
      </Billboard>
    </group>
  );
}

function turnTowards(g: Group, target: number, k: number) {
  let diff = target - g.rotation.y;
  diff = Math.atan2(Math.sin(diff), Math.cos(diff));
  g.rotation.y += diff * Math.min(1, k);
}
