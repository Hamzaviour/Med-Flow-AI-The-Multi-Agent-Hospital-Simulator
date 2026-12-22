"use client";

import { Text, useTexture } from "@react-three/drei";
import { useFrame } from "@react-three/fiber";
import { memo, useMemo, useRef } from "react";
import {
  BoxGeometry,
  BufferAttribute,
  Color,
  PlaneGeometry,
  RepeatWrapping,
  SRGBColorSpace,
  type BufferGeometry,
  type Group,
  type Texture,
} from "three";
import { mergeGeometries } from "three/examples/jsm/utils/BufferGeometryUtils.js";
import {
  BED_POS,
  BED_YAW,
  BOUNDS,
  ED_CHAIRS,
  NODES,
  ROOMS,
  SEAT_GAP,
  TRIAGE_BAYS,
  WAITING_BLOCKS,
  WAITING_ROWS,
  WARD_CHAIRS,
  type V2,
} from "@/lib/layout";
import { useSim } from "@/lib/store";
import type { Bed, Zone } from "@/lib/types";
import { StaticBatch } from "./StaticBatch";
import {
  Ambulance,
  BeamSeating,
  Chair,
  Counter,
  CrashCart,
  Curtain,
  ExamCouch,
  HospitalBed,
  M,
  OfficeChair,
  Prop,
  Sign,
  StockedShelf,
  WallTv,
  WaterCooler,
} from "./Furniture";

const WALL_H = 2.7;
const T = 0.14;
const DOOR = 2.6;
const LINTEL = 2.25;

export const DEPT: Record<Zone, { accent: string; pastel: string; floor: string }> = {
  reception: { accent: "#0f766e", pastel: "#cfe9e5", floor: "#ffffff" },
  waiting: { accent: "#2563eb", pastel: "#d4e2f6", floor: "#dfe8f5" },
  triage: { accent: "#d97706", pastel: "#f5e4c6", floor: "#f3ead8" },
  emergency: { accent: "#dc2626", pastel: "#f3d2d2", floor: "#f1dede" },
  ward: { accent: "#16a34a", pastel: "#d3ecd9", floor: "#dcefe2" },
  pharmacy: { accent: "#7c3aed", pastel: "#e3daf6", floor: "#e9e2f6" },
  office: { accent: "#64748b", pastel: "#dfe4ea", floor: "#e5e8ec" },
  entrance: { accent: "#0f766e", pastel: "#dde3e8", floor: "#ffffff" },
  exit: { accent: "#0f766e", pastel: "#dde3e8", floor: "#ffffff" },
};

// ------------------------------------------------------------------ textures
type Pbr = Record<"map" | "normalMap" | "roughnessMap", Texture>;

function configure(t: Pbr) {
  for (const tex of Object.values(t)) {
    tex.wrapS = tex.wrapT = RepeatWrapping;
    tex.anisotropy = 8;
    tex.needsUpdate = true;
  }
  t.map.colorSpace = SRGBColorSpace;
}

function usePbr(name: string): Pbr {
  return useTexture(
    {
      map: `/textures/${name}/diff.jpg`,
      normalMap: `/textures/${name}/nor.jpg`,
      roughnessMap: `/textures/${name}/arm.jpg`,
    },
    configure,
  );
}

/** Plane with UVs in world metres / tile, so one shared texture tiles at a constant scale. */
function tiledPlane(w: number, d: number, tile: number) {
  const g = new PlaneGeometry(w, d);
  const uv = g.attributes.uv;
  for (let i = 0; i < uv.count; i++) uv.setXY(i, (uv.getX(i) * w) / tile, (uv.getY(i) * d) / tile);
  return g;
}

function Floor({ x1, x2, z1, z2, tile, tex, tint, y = 0 }: { x1: number; x2: number; z1: number; z2: number; tile: number; tex: ReturnType<typeof usePbr>; tint: string; y?: number }) {
  const geom = useMemo(() => tiledPlane(x2 - x1, z2 - z1, tile), [x1, x2, z1, z2, tile]);
  return (
    <mesh geometry={geom} rotation={[-Math.PI / 2, 0, 0]} position={[(x1 + x2) / 2, y, (z1 + z2) / 2]} receiveShadow>
      <meshStandardMaterial {...tex} color={tint} roughness={1} />
    </mesh>
  );
}

// ------------------------------------------------------------------ walls with cutaway
interface WallSeg {
  a: V2;
  b: V2;
  pastel: string;
  lintel?: boolean; // the piece above a doorway
  exterior?: boolean;
}

function split(a: V2, b: V2, gapAt: number | undefined, gap: number, pastel: string, exterior = false): WallSeg[] {
  if (gapAt === undefined) return [{ a, b, pastel, exterior }];
  const horizontal = a[1] === b[1];
  const p1: V2 = horizontal ? [gapAt - gap / 2, a[1]] : [a[0], gapAt - gap / 2];
  const p2: V2 = horizontal ? [gapAt + gap / 2, a[1]] : [a[0], gapAt + gap / 2];
  return [
    { a, b: p1, pastel, exterior },
    { a: p2, b, pastel, exterior },
    { a: p1, b: p2, pastel, exterior, lintel: true },
  ];
}

const WALLS: WallSeg[] = (() => {
  const out: WallSeg[] = [];
  for (const r of ROOMS) {
    if (r.zone === "reception") continue;
    const [x1, x2, z1, z2] = r.rect;
    const c = DEPT[r.zone].pastel;
    out.push(...split([x1, z1], [x2, z1], r.doorSide === "n" ? r.doorAt : undefined, DOOR, c));
    out.push(...split([x1, z2], [x2, z2], r.doorSide === "s" ? r.doorAt : undefined, DOOR, c));
    out.push(...split([x1, z1], [x1, z2], r.doorSide === "w" ? r.doorAt : undefined, DOOR, c));
    out.push(...split([x2, z1], [x2, z2], r.doorSide === "e" ? r.doorAt : undefined, DOOR, c));
  }
  const { x1, x2, z1, z2 } = BOUNDS;
  const c = "#d9dee3";
  out.push(...split([x1, z1], [x2, z1], undefined, 0, c, true));
  out.push(...split([x1, z2], [x2, z2], 0, 5, c, true));
  out.push(...split([x1, z1], [x1, z2], undefined, 0, c, true));
  out.push(...split([x2, z1], [x2, z2], undefined, 0, c, true));
  return out.filter((w) => Math.hypot(w.b[0] - w.a[0], w.b[1] - w.a[1]) > 0.05);
})();

function coloredBox(w: number, h: number, d: number, y: number, color: string): BufferGeometry {
  const g = new BoxGeometry(w, h, d).toNonIndexed();
  g.translate(0, y, 0);
  const c = new Color(color);
  const n = g.attributes.position.count;
  const arr = new Float32Array(n * 3);
  for (let i = 0; i < n; i++) arr.set([c.r, c.g, c.b], i * 3);
  g.setAttribute("color", new BufferAttribute(arr, 3));
  return g;
}

/** One draw call per wall piece: plaster, department-coloured lower panel, bumper rail and skirting (vertex colours). */
function WallPiece({ seg, register }: { seg: WallSeg; register: (g: Group | null) => void }) {
  const { a, b, pastel, lintel, exterior } = seg;
  const geometry = useMemo(() => {
    const len = Math.hypot(b[0] - a[0], b[1] - a[1]);
    const parts = lintel
      ? [coloredBox(len, WALL_H - LINTEL, T, (LINTEL + WALL_H) / 2, "#f1f2ef"), coloredBox(len, 0.08, T + 0.04, LINTEL - 0.04, "#8d969f")]
      : [
          coloredBox(len, WALL_H, T, WALL_H / 2, exterior ? "#eceeea" : "#f1f2ef"),
          coloredBox(len, 0.85, T + 0.02, 0.5, pastel),
          coloredBox(len, 0.07, T + 0.09, 0.95, "#b98d62"),
          coloredBox(len, 0.1, T + 0.03, 0.05, "#4b5563"),
        ];
    const g = mergeGeometries(parts)!;
    parts.forEach((x) => x.dispose());
    if (Math.abs(b[1] - a[1]) > 1e-6) g.rotateY(Math.PI / 2); // runs along z
    return g;
  }, [a, b, pastel, lintel, exterior]);
  return (
    <group ref={register} position={[(a[0] + b[0]) / 2, 0, (a[1] + b[1]) / 2]}>
      <mesh geometry={geometry} castShadow receiveShadow>
        <meshStandardMaterial vertexColors roughness={0.85} />
      </mesh>
    </group>
  );
}

function segIntersect(p: V2, q: V2, a: V2, b: V2): boolean {
  const d = (u: V2, v: V2, w: V2) => (v[0] - u[0]) * (w[1] - u[1]) - (v[1] - u[1]) * (w[0] - u[0]);
  const d1 = d(a, b, p);
  const d2 = d(a, b, q);
  const d3 = d(p, q, a);
  const d4 = d(p, q, b);
  return d1 * d2 < 0 && d3 * d4 < 0;
}

/** Sims-style cutaway: walls between the camera and the player fade; overhead view drops walls to half height. */
function Walls({ focus }: { focus: React.RefObject<Group | null> }) {
  const groups = useRef<(Group | null)[]>([]);
  const cameraMode = useSim((s) => s.cameraMode);

  useFrame(({ camera }, dt) => {
    const f = focus.current;
    const overhead = cameraMode === "overhead";
    const cam: V2 = [camera.position.x, camera.position.z];
    let fx = 0;
    let fz = -1;
    if (f) {
      fx = f.position.x - cam[0];
      fz = f.position.z - cam[1];
      const n = Math.hypot(fx, fz) || 1;
      fx /= n;
      fz /= n;
    }
    const playerDepth = f ? (f.position.x - cam[0]) * fx + (f.position.z - cam[1]) * fz : 0;
    WALLS.forEach((w, i) => {
      const g = groups.current[i];
      if (!g) return;
      let cut = overhead;
      if (!overhead && f) {
        // Sims-style cutaway: walls nearer than ~5 m beyond the player (seen from the camera) drop down,
        // so you can see into the rooms you walk past; walls further away stay full height.
        const mx = (w.a[0] + w.b[0]) / 2;
        const mz = (w.a[1] + w.b[1]) / 2;
        const depth = (mx - cam[0]) * fx + (mz - cam[1]) * fz;
        const lateral = Math.abs((mx - f.position.x) * -fz + (mz - f.position.z) * fx);
        const blocksView = segIntersect(cam, [f.position.x, f.position.z], w.a, w.b);
        cut = blocksView || (depth < playerDepth + 5 && lateral < 16);
      }
      const sy = cut ? (w.lintel ? 0.001 : 0.38) : 1;
      g.scale.y += (sy - g.scale.y) * Math.min(1, dt * 6);
      g.visible = g.scale.y > 0.01;
    });
  });

  return (
    <group userData={{ dynamic: true }}>
      {WALLS.map((w, i) => (
        <WallPiece key={i} seg={w} register={(g) => (groups.current[i] = g)} />
      ))}
    </group>
  );
}

// ------------------------------------------------------------------ wayfinding floor lines
const WAYFINDING: { path: string[]; color: string; offset: number }[] = [
  { path: ["L", "LE", "EM", "E", "ESM"], color: "#dc2626", offset: 0.28 },
  { path: ["L", "LE", "EM"], color: "#d97706", offset: 0 },
  { path: ["L", "LE", "EM", "E", "ESM", "SE"], color: "#7c3aed", offset: 0.56 },
  { path: ["L", "LW", "WM", "W", "WSM"], color: "#16a34a", offset: 0.28 },
  { path: ["L", "LW", "WM"], color: "#2563eb", offset: 0 },
];

function Wayfinding() {
  const segs = useMemo(() => {
    const out: { x: number; z: number; len: number; horizontal: boolean; color: string }[] = [];
    for (const w of WAYFINDING) {
      for (let i = 0; i < w.path.length - 1; i++) {
        const [ax, az] = NODES[w.path[i]];
        const [bx, bz] = NODES[w.path[i + 1]];
        const horizontal = Math.abs(bz - az) < 1e-6;
        const len = Math.hypot(bx - ax, bz - az) + 0.08;
        out.push({
          x: (ax + bx) / 2 + (horizontal ? 0 : w.offset * Math.sign(ax || 1)),
          z: (az + bz) / 2 + (horizontal ? -w.offset : 0),
          len,
          horizontal,
          color: w.color,
        });
      }
    }
    return out;
  }, []);
  return (
    <>
      {segs.map((s, i) => (
        <mesh key={i} rotation={[-Math.PI / 2, 0, s.horizontal ? 0 : Math.PI / 2]} position={[s.x, 0.008, s.z]}>
          <planeGeometry args={[s.len, 0.1]} />
          <meshStandardMaterial color={s.color} roughness={0.6} />
        </mesh>
      ))}
    </>
  );
}

/** Entrance canopy; hidden while the player stands under it so it never blocks the follow camera. */
function Canopy({ focus, children }: { focus: React.RefObject<Group | null>; children?: React.ReactNode }) {
  const ref = useRef<Group>(null);
  const cameraMode = useSim((s) => s.cameraMode);
  useFrame(() => {
    const f = focus.current;
    if (!ref.current || !f) return;
    const under = Math.abs(f.position.x) < 9 && f.position.z > BOUNDS.z2 - 9 && f.position.z < BOUNDS.z2 + 7;
    ref.current.visible = cameraMode !== "overhead" && !under; // the roof would hide the entrance from above
  });
  return (
    <group ref={ref} userData={{ dynamic: true }}>
      <mesh position={[0, 3.05, 1.8]} castShadow receiveShadow>
        <boxGeometry args={[9, 0.25, 3.8]} />
        <meshStandardMaterial color="#e5e7eb" roughness={0.6} />
      </mesh>
      {children}
    </group>
  );
}

// ------------------------------------------------------------------ building
const Furnishings = memo(function Furnishings({ focus }: { focus: React.RefObject<Group | null> }) {
  const { x1, x2, z1, z2 } = BOUNDS;
  const vinyl = usePbr("vinyl"); // generated light hospital vinyl (tools/README)
  const paving = usePbr("large_grey_tiles");

  return (
    <>
      {/* ---------------- exterior ---------------- */}
      <mesh rotation={[-Math.PI / 2, 0, 0]} position={[0, -0.02, 10]} receiveShadow>
        <planeGeometry args={[160, 160]} />
        <meshStandardMaterial color="#7d8f68" roughness={1} />
      </mesh>
      <Floor x1={-26} x2={26} z1={z2} z2={33} tile={2.5} tex={paving} tint="#e4e4e0" y={-0.005} />
      <mesh rotation={[-Math.PI / 2, 0, 0]} position={[0, -0.004, 37]} receiveShadow>
        <planeGeometry args={[80, 8]} />
        <meshStandardMaterial color="#3b3f45" roughness={0.95} />
      </mesh>
      {Array.from({ length: 16 }, (_, i) => (
        <mesh key={i} rotation={[-Math.PI / 2, 0, 0]} position={[-37.5 + i * 5, 0.002, 37]}>
          <planeGeometry args={[2.4, 0.15]} />
          <meshBasicMaterial color="#e5e7eb" />
        </mesh>
      ))}
      {/* ambulance bay markings */}
      <mesh rotation={[-Math.PI / 2, 0, 0]} position={[8, 0.003, 25]}>
        <planeGeometry args={[3.6, 7.5]} />
        <meshStandardMaterial color="#facc15" transparent opacity={0.18} />
      </mesh>
      <Text position={[8, 0.01, 28.2]} rotation={[-Math.PI / 2, 0, 0]} fontSize={0.6} color="#facc15">
        AMBULANCE
      </Text>
      <Ambulance p={[8, 0, 24.5]} />
      {/* parking */}
      {[-18, -15, -12, 12, 15, 18].map((x) => (
        <mesh key={x} rotation={[-Math.PI / 2, 0, 0]} position={[x, 0.003, 27]}>
          <planeGeometry args={[0.12, 5]} />
          <meshBasicMaterial color="#f1f5f9" />
        </mesh>
      ))}
      {/* entrance canopy + sign */}
      <group position={[0, 0, z2]}>
        <Canopy focus={focus}>
        {[-4.2, 4.2].map((x) => (
          <mesh key={x} position={[x, 1.5, 3.5]} castShadow>
            <cylinderGeometry args={[0.12, 0.12, 3, 16]} />
            <meshStandardMaterial {...M.chrome} />
          </mesh>
        ))}
        <mesh position={[0, 3.45, 0.25]}>
          <boxGeometry args={[8.6, 0.6, 0.12]} />
          <meshStandardMaterial color="#0f3b46" />
        </mesh>
        <Text position={[0.5, 3.45, 0.33]} fontSize={0.36} color="#ffffff" anchorX="center" anchorY="middle">
          MEDFLOW GENERAL HOSPITAL
        </Text>
        <group position={[-3.6, 3.45, 0.33]}>
          <mesh>
            <planeGeometry args={[0.42, 0.13]} />
            <meshBasicMaterial color="#ef4444" />
          </mesh>
          <mesh>
            <planeGeometry args={[0.13, 0.42]} />
            <meshBasicMaterial color="#ef4444" />
          </mesh>
        </group>
        </Canopy>
        {/* sliding glass doors (open) */}
        {[-2, 2].map((x) => (
          <mesh key={x} position={[x, 1.1, 0.05]}>
            <boxGeometry args={[1.0, 2.2, 0.04]} />
            <meshStandardMaterial color="#bfe3f0" transparent opacity={0.35} roughness={0.05} metalness={0.2} />
          </mesh>
        ))}
        <Text position={[0, 0.01, 1.3]} rotation={[-Math.PI / 2, 0, 0]} fontSize={0.35} color="#dc2626">
          EMERGENCY ENTRANCE
        </Text>
      </group>
      <Prop name="potted_plant_01" p={[-5.2, 0, z2 + 1.2]} />
      <Prop name="potted_plant_01" p={[5.2, 0, z2 + 1.2]} />

      {/* ---------------- floors ---------------- */}
      <Floor x1={x1} x2={x2} z1={z1} z2={z2} tile={1.2} tex={vinyl} tint="#f4f2ee" />
      {ROOMS.filter((r) => r.zone !== "reception").map((r) => {
        const [rx1, rx2, rz1, rz2] = r.rect;
        return <Floor key={r.zone} x1={rx1} x2={rx2} z1={rz1} z2={rz2} tile={1.2} tex={vinyl} tint={DEPT[r.zone].floor} y={0.003} />;
      })}
      <Wayfinding />

      {/* ---------------- walls ---------------- */}
      <Walls focus={focus} />
      {ROOMS.filter((r) => r.zone !== "reception").map((r) => {
        const [rx1, rx2, rz1, rz2] = r.rect;
        const pos: [number, number, number] =
          r.doorSide === "e" ? [rx2 + 0.1, 2.48, r.doorAt] : r.doorSide === "w" ? [rx1 - 0.1, 2.48, r.doorAt] : r.doorSide === "n" ? [r.doorAt, 2.48, rz1 - 0.1] : [r.doorAt, 2.48, rz2 + 0.1];
        const yaw = r.doorSide === "e" ? Math.PI / 2 : r.doorSide === "w" ? -Math.PI / 2 : r.doorSide === "n" ? Math.PI : 0;
        return <Sign key={r.zone} p={pos} yaw={yaw} text={r.label} color={DEPT[r.zone].accent} width={Math.max(2.2, r.label.length * 0.15)} />;
      })}

      {/* ---------------- reception / lobby ---------------- */}
      <Counter p={[0, 0, 8.6]} w={6.5} front="#0f766e" />
      <Prop name="classic_laptop" p={[-2, 0.8, 8.45]} rot={Math.PI} scale={0.6} />
      <Prop name="classic_laptop" p={[2, 0.8, 8.45]} rot={Math.PI} scale={0.6} />
      <Prop name="clipboard" p={[0.6, 1.14, 9.05]} />
      <OfficeChair p={[-3.4, 0, 7.4]} yaw={0.4} />
      <OfficeChair p={[3.4, 0, 7.4]} yaw={-0.4} />
      <Sign p={[0, 2.45, 9.1]} text="Reception · Registration" color="#0f766e" width={3.4} />
      <Prop name="drawer_cabinet" p={[-4.2, 0, 6.4]} scale={0.7} />
      <Prop name="sofa_02" p={[-13, 0, 17.3]} rot={Math.PI} />
      <Prop name="sofa_02" p={[13, 0, 17.3]} rot={Math.PI} />
      <Prop name="potted_plant_01" p={[-21.2, 0, 17.2]} />
      <Prop name="potted_plant_01" p={[21.2, 0, 17.2]} />
      <Prop name="potted_plant_01" p={[-7.6, 0, 13.4]} />
      <Prop name="wheelchair_01" p={[5.6, 0, 16.8]} rot={-2.4} />
      <Prop name="wheelchair_01" p={[6.5, 0, 16.6]} rot={-2.4} />
      <WaterCooler p={[-21.4, 0, 13.2]} />
      <Prop name="korean_fire_extinguisher_01" p={[-6, 0, 17.65]} rot={Math.PI} />
      <Prop name="WetFloorSign_01" p={[1.8, 0, 1.2]} rot={0.6} />

      {/* ---------------- waiting area ---------------- */}
      {WAITING_ROWS.map((z) =>
        WAITING_BLOCKS.map((x0) => <BeamSeating key={`${z}${x0}`} p={[x0 + 5 * SEAT_GAP, 0, z]} seats={6} gap={SEAT_GAP} yaw={Math.PI} />),
      )}

      <WaterCooler p={[-19.6, 0, 12.1]} />
      <Prop name="potted_plant_01" p={[-19.4, 0, 2.6]} />
      <Prop name="side_table_01" p={[-15.8, 0, 12.0]} />
      <Prop name="potted_plant_04" p={[-15.8, 0.55, 12.0]} />
      <Prop name="wall_clock" p={[-20 + 0.1, 2.15, 8]} rot={Math.PI / 2} />

      {/* ---------------- triage ---------------- */}
      {TRIAGE_BAYS.map(([x, z], i) => (
        <group key={i}>
          <ExamCouch p={[x, 0, z - 0.05]} />
          <Prop name="metal_office_desk" p={[x + 0.4, 0, 11.95]} rot={Math.PI} scale={0.8} />
          <Prop name="classic_laptop" p={[x + 0.4, 0.63, 11.85]} scale={0.55} />
          <OfficeChair p={[x + 0.4, 0, 10.9]} yaw={Math.PI} />
          <Prop name="medical_box" p={[x - 0.4, 0.63, 12.0]} rot={0.3} />
          <group position={[x + 1.25, 0, z - 0.45]}>
            <mesh position={[0, 0.65, 0]}>
              <cylinderGeometry args={[0.02, 0.02, 1.3, 8]} />
              <meshStandardMaterial {...M.chrome} />
            </mesh>
            <mesh position={[0, 1.3, 0]}>
              <boxGeometry args={[0.3, 0.22, 0.12]} />
              <meshStandardMaterial {...M.darkPlastic} />
            </mesh>
          </group>
        </group>
      ))}
      <Curtain x1={4.6} x2={10.4} z={14} alongZ open={0.2} />
      <Prop name="drawer_cabinet" p={[19.4, 0, 6.5]} rot={-Math.PI / 2} scale={0.8} />

      {/* ---------------- emergency department ---------------- */}

      {[12.1, 15.1, 18.1].map((x) => (
        <Curtain key={x} x1={-13.8} x2={-10.4} z={x} alongZ color="#a7c4d9" />
      ))}
      {ED_CHAIRS.map(([x, z], i) => (
        <Chair key={i} p={[x, 0, z]} color="#7a3b45" />
      ))}
      <Counter p={[14.2, 0, -3.9]} w={4.6} front="#b91c1c" yaw={Math.PI} />
      <Prop name="classic_laptop" p={[13.2, 0.8, -3.75]} scale={0.6} />
      <Prop name="classic_laptop" p={[15.2, 0.8, -3.75]} scale={0.6} />
      <CrashCart p={[20.4, 0, -8.2]} yaw={-Math.PI / 2} />
      <Prop name="wheelchair_01" p={[9.3, 0, -2.0]} rot={Math.PI / 2} />
      <Prop name="vintage_crutches_01" p={[20.8, 0, -2.0]} rot={-Math.PI / 2} />
      <Prop name="medical_box" p={[20.4, 1.16, -8.0]} />
      <Prop name="wall_clock" p={[14.2, 2.2, -14.4]} />
      <Prop name="korean_fire_extinguisher_01" p={[8.75, 0, -1.5]} rot={Math.PI / 2} />

      {/* ---------------- general ward ---------------- */}

      {[-16.5, -12.5].map((x) => (
        <group key={x}>
          <Curtain x1={-14.0} x2={-10.6} z={x} alongZ color="#b9d7c3" />
          <Curtain x1={-5.4} x2={-2.0} z={x} alongZ color="#b9d7c3" />
        </group>
      ))}
      {WARD_CHAIRS.map(([x, z], i) => (
        <Chair key={i} p={[x, 0, z]} color="#3f7a57" />
      ))}
      <Prop name="modern_arm_chair_01" p={[-20.2, 0, -10.6]} rot={Math.PI / 2} scale={0.9} />
      <Prop name="modern_arm_chair_01" p={[-20.2, 0, -5.4]} rot={Math.PI / 2} scale={0.9} />
      <Prop name="potted_plant_01" p={[-20.4, 0, -7.9]} />
      <Prop name="wall_clock" p={[-14.5, 2.2, -14.4]} />

      {/* ---------------- pharmacy ---------------- */}
      <Counter p={[0, 0, -11.6]} w={5.4} front="#7c3aed" />
      <mesh position={[0, 1.75, -11.25]}>
        <boxGeometry args={[5.4, 1.1, 0.03]} />
        <meshStandardMaterial color="#dbeafe" transparent opacity={0.25} roughness={0.05} />
      </mesh>
      {[-3.6, -2.4, -1.2, 0, 1.2, 2.4, 3.6].map((x) => (
        <StockedShelf key={x} p={[x, 0, -14.15]} />
      ))}
      <Prop name="classic_laptop" p={[1.6, 0.8, -11.75]} rot={Math.PI} scale={0.6} />
      <Prop name="plastic_crate_01" p={[-1.8, 0.8, -11.7]} />
      <Prop name="cardboard_box_01" p={[4.3, 0, -9.0]} rot={0.4} />

      {/* ---------------- admin office ---------------- */}
      {[-2.6, 0, 2.6].map((x, i) => (
        <group key={x}>
          <Prop name="metal_office_desk" p={[x, 0, -4.35]} scale={[0.95, 1, 0.8]} />
          <Prop name="classic_laptop" p={[x, 0.79, -4.45]} scale={0.6} />
          {i === 1 && <Prop name="potted_plant_04" p={[x + 0.7, 0.79, -4.6]} />}
        </group>
      ))}
      <Prop name="drawer_cabinet" p={[-4.3, 0, -5.6]} scale={0.8} />
      <Prop name="potted_plant_01" p={[4.4, 0, -5.5]} />
      <Prop name="wall_clock" p={[0, 2.2, -5.92]} />
    </>
  );
});

const Beds = memo(function Beds({ beds }: { beds: Bed[] }) {
  const bedById = new Map(beds.map((b) => [b.id, b]));
  return (
    <>
      {(["E1", "E2", "E3", "E4"] as const).map((id) => (
        <HospitalBed key={id} id={id} p={[BED_POS[id][0], 0, BED_POS[id][1]]} state={bedById.get(id)} blanket="#9fb7c9" />
      ))}
      {(["W1", "W2", "W3", "W4", "W5", "W6"] as const).map((id) => (
        <group key={id}>
          <HospitalBed id={id} p={[BED_POS[id][0], 0, BED_POS[id][1]]} yaw={BED_YAW[id] ?? 0} state={bedById.get(id)} />
          <Prop name="side_table_01" p={[BED_POS[id][0] + 0.95, 0, BED_POS[id][1] + (BED_YAW[id] ? 0.75 : -0.75)]} scale={0.95} />
        </group>
      ))}
    </>
  );
});

export function Building({ beds, focus, waiting, avgWait }: { beds: Bed[]; focus: React.RefObject<Group | null>; waiting: number; avgWait: number }) {
  return (
    <StaticBatch>
      <Furnishings focus={focus} />
      <Beds beds={beds} />
      <WallTv
        p={[-14.2, 1.85, 2.1]}
        lines={["MedFlow · Waiting room", `Patients waiting: ${waiting}`, `Average wait: ${Math.round(avgWait)} min`, "Critical cases are seen first.", "Please stay seated until called."]}
      />
    </StaticBatch>
  );
}
