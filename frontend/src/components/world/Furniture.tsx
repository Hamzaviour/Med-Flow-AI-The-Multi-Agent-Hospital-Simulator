"use client";

// Procedural hospital furniture + CC0 Poly Haven props.
import { Text, useGLTF } from "@react-three/drei";
import { useMemo } from "react";
import { DoubleSide, PlaneGeometry, type Mesh, type Object3D } from "three";
import type { Bed } from "@/lib/types";

type P3 = [number, number, number];

// ------------------------------------------------------------------ materials (shared look)
export const M = {
  chrome: { color: "#c9ced4", metalness: 0.85, roughness: 0.28 },
  steel: { color: "#8d969f", metalness: 0.7, roughness: 0.45 },
  white: { color: "#f3f4f2", metalness: 0, roughness: 0.55 },
  sheet: { color: "#f7f8fa", metalness: 0, roughness: 0.9 },
  vinylBlue: { color: "#2f6690", metalness: 0, roughness: 0.6 },
  vinylTeal: { color: "#2a7f7a", metalness: 0, roughness: 0.6 },
  darkPlastic: { color: "#2b2f35", metalness: 0.1, roughness: 0.5 },
  wood: { color: "#b98d62", metalness: 0, roughness: 0.55 },
  solidSurface: { color: "#e9e6df", metalness: 0, roughness: 0.35 },
} as const;

type Mat = (typeof M)[keyof typeof M];

function Box({ p, s, m, color, cast = true }: { p: P3; s: P3; m: Mat; color?: string; cast?: boolean }) {
  return (
    <mesh position={p} castShadow={cast} receiveShadow>
      <boxGeometry args={s} />
      <meshStandardMaterial {...m} color={color ?? m.color} />
    </mesh>
  );
}

function Cyl({ p, r, h, m, color, rot }: { p: P3; r: number; h: number; m: Mat; color?: string; rot?: P3 }) {
  return (
    <mesh position={p} rotation={rot} castShadow>
      <cylinderGeometry args={[r, r, h, 12]} />
      <meshStandardMaterial {...m} color={color ?? m.color} />
    </mesh>
  );
}

// ------------------------------------------------------------------ GLB props
export function Prop({ name, p, rot = 0, scale = 1 }: { name: string; p: P3; rot?: number; scale?: number | P3 }) {
  const { scene } = useGLTF(`/models/props/${name}.glb`);
  const obj = useMemo(() => {
    const o = scene.clone(true) as Object3D;
    o.traverse((c) => {
      const m = c as Mesh;
      if (m.isMesh) {
        m.castShadow = true;
        m.receiveShadow = true;
      }
    });
    return o;
  }, [scene]);
  return <primitive object={obj} position={p} rotation={[0, rot, 0]} scale={scale} />;
}

export const PROP_NAMES = [
  "wheelchair_01", "potted_plant_01", "potted_plant_04", "wall_clock", "medical_box", "steel_frame_shelves_01",
  "metal_office_desk", "drawer_cabinet", "side_table_01", "WetFloorSign_01", "korean_fire_extinguisher_01",
  "sofa_02", "classic_laptop", "clipboard", "vintage_crutches_01", "modern_arm_chair_01", "plastic_crate_01",
  "cardboard_box_01",
];
PROP_NAMES.forEach((n) => useGLTF.preload(`/models/props/${n}.glb`));

// ------------------------------------------------------------------ beds
const STATUS = (b?: Bed) =>
  b?.out_of_service ? { c: "#6b7280", t: "OUT OF SERVICE" } : b?.cleaning ? { c: "#a78bfa", t: "CLEANING" } : b?.patient_id ? { c: "#ef4444", t: b.patient_id } : { c: "#22c55e", t: "AVAILABLE" };

/** Adjustable hospital bed. Origin at the bed centre, head of the bed towards -z. */
export function HospitalBed({ id, p, yaw = 0, state, blanket = "#5b8fb9" }: { id: string; p: P3; yaw?: number; state?: Bed; blanket?: string }) {
  const st = STATUS(state);
  return (
    <group position={p} rotation={[0, yaw, 0]}>
      {/* chassis + wheels */}
      <Box p={[0, 0.3, 0]} s={[0.9, 0.08, 1.9]} m={M.steel} />
      {[-0.38, 0.38].map((x) =>
        [-0.82, 0.82].map((z) => (
          <group key={`${x}${z}`}>
            <Cyl p={[x, 0.18, z]} r={0.025} h={0.24} m={M.chrome} />
            <Cyl p={[x, 0.06, z]} r={0.06} h={0.05} m={M.darkPlastic} rot={[0, 0, Math.PI / 2]} />
          </group>
        )),
      )}
      {/* deck + mattress (head section raised) */}
      <Box p={[0, 0.42, 0.25]} s={[0.92, 0.04, 1.4]} m={M.steel} />
      <Box p={[0, 0.52, 0.25]} s={[0.88, 0.16, 1.35]} m={M.sheet} />
      <group position={[0, 0.5, -0.45]} rotation={[0.38, 0, 0]}>
        <Box p={[0, 0.02, -0.3]} s={[0.88, 0.16, 0.62]} m={M.sheet} />
        <Box p={[0, 0.15, -0.45]} s={[0.6, 0.1, 0.3]} m={M.white} />
      </group>
      {/* blanket folded at the foot */}
      <Box p={[0, 0.62, 0.62]} s={[0.92, 0.05, 0.6]} m={M.sheet} color={blanket} />
      {/* head + foot boards */}
      <Box p={[0, 0.75, -1.0]} s={[0.98, 0.7, 0.05]} m={M.white} color="#e8ecef" />
      <Box p={[0, 0.62, 1.0]} s={[0.98, 0.44, 0.05]} m={M.white} color="#e8ecef" />
      <Box p={[0, 0.86, 1.0]} s={[0.98, 0.05, 0.07]} m={M.vinylBlue} color="#9fb3c4" />
      {/* side rails (lowered on one side) */}
      <Box p={[-0.48, 0.72, -0.25]} s={[0.03, 0.18, 0.9]} m={M.chrome} />
      <Box p={[0.48, 0.55, -0.25]} s={[0.03, 0.12, 0.9]} m={M.chrome} />
      {/* IV pole */}
      <Cyl p={[-0.62, 1.0, -0.9]} r={0.015} h={2.0} m={M.chrome} />
      <Box p={[-0.62, 1.82, -0.9]} s={[0.3, 0.015, 0.015]} m={M.chrome} />
      <Box p={[-0.72, 1.68, -0.9]} s={[0.12, 0.2, 0.04]} m={M.sheet} color="#dbeafe" />
      {/* bedside vitals monitor */}
      <Cyl p={[0.68, 0.7, -0.95]} r={0.02} h={1.4} m={M.chrome} />
      <group position={[0.68, 1.45, -0.95]} rotation={[0, -0.5, 0]}>
        <Box p={[0, 0, 0]} s={[0.4, 0.3, 0.07]} m={M.darkPlastic} />
        <mesh position={[0, 0.01, 0.037]}>
          <planeGeometry args={[0.34, 0.22]} />
          <meshBasicMaterial color="#04140f" />
        </mesh>
        <Text position={[0, 0.06, 0.04]} fontSize={0.035} color={st.c} anchorX="center">
          {st.t}
        </Text>
        <Text position={[0, -0.04, 0.04]} fontSize={0.05} color="#34d399" anchorX="center">
          {state?.patient_id ? "HR 88  SpO2 97" : "— —"}
        </Text>
      </group>
      {/* bed number plate on the foot board */}
      <Text position={[0, 0.65, 1.03]} fontSize={0.12} color="#1e293b" anchorX="center">
        {id}
      </Text>
      {/* floor status light */}
      <mesh rotation={[-Math.PI / 2, 0, 0]} position={[0, 0.012, 1.25]} userData={{ dynamic: true }}>
        <planeGeometry args={[0.9, 0.08]} />
        <meshBasicMaterial color={st.c} />
      </mesh>
    </group>
  );
}

/** Ceiling-hung privacy curtain (wavy fabric). Runs along x from x1 to x2 at z. */
export function Curtain({ x1, x2, z, color = "#9cc7c3", alongZ = false, open = 0 }: { x1: number; x2: number; z: number; color?: string; alongZ?: boolean; open?: number }) {
  const len = Math.abs(x2 - x1) * (1 - open);
  const geom = useMemo(() => {
    const g = new PlaneGeometry(len, 1.9, Math.max(8, Math.round(len * 14)), 1);
    const pos = g.attributes.position;
    for (let i = 0; i < pos.count; i++) pos.setZ(i, Math.sin(pos.getX(i) * 18) * 0.04);
    g.computeVertexNormals();
    return g;
  }, [len]);
  const cx = Math.min(x1, x2) + len / 2;
  return (
    <group position={alongZ ? [z, 0, cx] : [cx, 0, z]} rotation={[0, alongZ ? Math.PI / 2 : 0, 0]}>
      <mesh position={[0, 1.25, 0]} geometry={geom} castShadow>
        <meshStandardMaterial color={color} roughness={0.95} side={DoubleSide} />
      </mesh>
      <Box p={[0, 2.25, 0]} s={[Math.abs(x2 - x1), 0.03, 0.03]} m={M.chrome} cast={false} />
    </group>
  );
}

/** Padded examination couch, length along x. */
export function ExamCouch({ p }: { p: P3 }) {
  return (
    <group position={p}>
      <Box p={[0, 0.3, 0]} s={[1.6, 0.5, 0.5]} m={M.white} color="#dfe5ea" />
      <Box p={[0, 0.6, 0]} s={[1.9, 0.1, 0.68]} m={M.vinylTeal} />
      <group position={[-0.72, 0.65, 0]} rotation={[0, 0, 0.35]}>
        <Box p={[-0.15, 0.05, 0]} s={[0.5, 0.09, 0.66]} m={M.vinylTeal} />
      </group>
      {/* paper roll */}
      <Box p={[0.1, 0.655, 0]} s={[1.5, 0.005, 0.5]} m={M.sheet} cast={false} />
    </group>
  );
}

/** Row of linked waiting-room seats. Seats sit along +x from p, facing yaw. */
export function BeamSeating({ p, seats, gap, yaw = 0, color = "#2f6690" }: { p: P3; seats: number; gap: number; yaw?: number; color?: string }) {
  const len = (seats - 1) * gap;
  return (
    <group position={p} rotation={[0, yaw, 0]}>
      <Box p={[len / 2, 0.36, 0.05]} s={[len + 0.5, 0.05, 0.06]} m={M.chrome} />
      {[0, len].map((x) => (
        <group key={x}>
          <Box p={[x, 0.18, 0.05]} s={[0.05, 0.36, 0.05]} m={M.chrome} />
          <Box p={[x, 0.02, 0.05]} s={[0.07, 0.03, 0.5]} m={M.chrome} />
        </group>
      ))}
      {Array.from({ length: seats }, (_, i) => (
        <group key={i} position={[i * gap, 0, 0]}>
          <Box p={[0, 0.44, 0.05]} s={[0.56, 0.07, 0.5]} m={M.vinylBlue} color={color} />
          <group position={[0, 0.72, -0.2]} rotation={[-0.12, 0, 0]}>
            <Box p={[0, 0, 0]} s={[0.56, 0.48, 0.06]} m={M.vinylBlue} color={color} />
          </group>
          {i < seats - 1 && <Box p={[gap / 2, 0.56, 0.08]} s={[0.05, 0.04, 0.4]} m={M.darkPlastic} />}
        </group>
      ))}
    </group>
  );
}

/** Simple stacking chair (used for holding areas). */
export function Chair({ p, yaw = 0, color = "#3f6f8f" }: { p: P3; yaw?: number; color?: string }) {
  return (
    <group position={p} rotation={[0, yaw, 0]}>
      <Box p={[0, 0.44, 0.04]} s={[0.5, 0.06, 0.48]} m={M.vinylBlue} color={color} />
      <group position={[0, 0.72, -0.2]} rotation={[-0.1, 0, 0]}>
        <Box p={[0, 0, 0]} s={[0.5, 0.44, 0.05]} m={M.vinylBlue} color={color} />
      </group>
      {[-0.21, 0.21].map((x) =>
        [-0.17, 0.25].map((z) => <Box key={`${x}${z}`} p={[x, 0.21, z]} s={[0.03, 0.42, 0.03]} m={M.chrome} />),
      )}
    </group>
  );
}

export function OfficeChair({ p, yaw = 0 }: { p: P3; yaw?: number }) {
  return (
    <group position={p} rotation={[0, yaw, 0]}>
      <Box p={[0, 0.48, 0]} s={[0.5, 0.08, 0.48]} m={M.darkPlastic} />
      <Box p={[0, 0.82, -0.22]} s={[0.46, 0.55, 0.06]} m={M.darkPlastic} />
      <Cyl p={[0, 0.25, 0]} r={0.03} h={0.42} m={M.chrome} />
      {[0, 1, 2, 3, 4].map((i) => (
        <group key={i} rotation={[0, (i * Math.PI * 2) / 5, 0]}>
          <Box p={[0, 0.05, 0.2]} s={[0.04, 0.04, 0.36]} m={M.darkPlastic} />
        </group>
      ))}
    </group>
  );
}

/** Counter / nurse station with a solid-surface top and coloured front panel. Length along x. */
export function Counter({ p, w, d = 0.7, front = "#0f766e", yaw = 0, high = true }: { p: P3; w: number; d?: number; front?: string; yaw?: number; high?: boolean }) {
  return (
    <group position={p} rotation={[0, yaw, 0]}>
      <Box p={[0, 0.38, 0]} s={[w, 0.76, d]} m={M.white} color="#e7e9ea" />
      <Box p={[0, 0.78, 0]} s={[w + 0.06, 0.04, d + 0.06]} m={M.solidSurface} />
      {high && (
        <>
          <Box p={[0, 0.55, d / 2 + 0.08]} s={[w, 1.1, 0.08]} m={M.white} color={front} />
          <Box p={[0, 1.12, d / 2 + 0.1]} s={[w + 0.08, 0.04, 0.3]} m={M.solidSurface} />
          <Box p={[0, 0.05, d / 2 + 0.13]} s={[w, 0.1, 0.02]} m={M.darkPlastic} />
        </>
      )}
    </group>
  );
}

/** Wall-mounted flat-screen TV showing queue information. */
export function WallTv({ p, yaw = 0, lines }: { p: P3; yaw?: number; lines: string[] }) {
  return (
    <group position={p} rotation={[0, yaw, 0]}>
      <Box p={[0, 0, 0]} s={[1.9, 1.1, 0.06]} m={M.darkPlastic} color="#111317" />
      <mesh position={[0, 0, 0.032]}>
        <planeGeometry args={[1.8, 1.0]} />
        <meshBasicMaterial color="#0c2a3a" />
      </mesh>
      {lines.map((l, i) => (
        <Text key={i} position={[-0.82, 0.36 - i * 0.17, 0.04]} fontSize={i === 0 ? 0.11 : 0.085} color={i === 0 ? "#7dd3fc" : "#e2e8f0"} anchorX="left">
          {l}
        </Text>
      ))}
    </group>
  );
}

/** Department sign mounted on a wall. */
export function Sign({ p, yaw = 0, text, color, width = 2.4 }: { p: P3; yaw?: number; text: string; color: string; width?: number }) {
  return (
    <group position={p} rotation={[0, yaw, 0]}>
      <Box p={[0, 0, 0]} s={[width, 0.42, 0.04]} m={M.darkPlastic} color="#16324a" cast={false} />
      <Box p={[-width / 2 + 0.12, 0, 0.022]} s={[0.12, 0.42, 0.005]} m={M.white} color={color} cast={false} />
      <Text position={[0.06, 0, 0.03]} fontSize={0.2} color="#ffffff" anchorX="center" anchorY="middle">
        {text}
      </Text>
    </group>
  );
}

/** Red crash cart with drawers. */
export function CrashCart({ p, yaw = 0 }: { p: P3; yaw?: number }) {
  return (
    <group position={p} rotation={[0, yaw, 0]}>
      <Box p={[0, 0.55, 0]} s={[0.75, 0.9, 0.5]} m={M.white} color="#b91c1c" />
      {[0.25, 0.45, 0.65, 0.85].map((y) => (
        <Box key={y} p={[0, y, 0.255]} s={[0.66, 0.015, 0.01]} m={M.darkPlastic} cast={false} />
      ))}
      <Box p={[0, 1.02, 0]} s={[0.8, 0.04, 0.55]} m={M.steel} />
      <Box p={[0.12, 1.12, 0]} s={[0.3, 0.16, 0.25]} m={M.darkPlastic} color="#f59e0b" />
      {[-0.3, 0.3].map((x) => [-0.2, 0.2].map((z) => <Cyl key={`${x}${z}`} p={[x, 0.05, z]} r={0.05} h={0.04} m={M.darkPlastic} rot={[0, 0, Math.PI / 2]} />))}
    </group>
  );
}

export function WaterCooler({ p }: { p: P3 }) {
  return (
    <group position={p}>
      <Box p={[0, 0.5, 0]} s={[0.34, 1.0, 0.34]} m={M.white} />
      <mesh position={[0, 1.2, 0]} castShadow>
        <cylinderGeometry args={[0.14, 0.14, 0.42, 16]} />
        <meshStandardMaterial color="#93c5fd" transparent opacity={0.6} roughness={0.1} />
      </mesh>
    </group>
  );
}

/** Ambulance parked at the entrance (procedural). Length along z. */
export function Ambulance({ p, yaw = 0 }: { p: P3; yaw?: number }) {
  return (
    <group position={p} rotation={[0, yaw, 0]}>
      <Box p={[0, 1.35, -0.6]} s={[2.1, 2.1, 3.6]} m={M.white} color="#f8fafc" />
      <Box p={[0, 0.95, 1.85]} s={[2.0, 1.3, 1.4]} m={M.white} color="#f8fafc" />
      <mesh position={[0, 1.45, 2.56]} rotation={[-0.35, 0, 0]}>
        <planeGeometry args={[1.8, 0.7]} />
        <meshStandardMaterial color="#1e293b" metalness={0.6} roughness={0.15} />
      </mesh>
      <Box p={[0, 0.95, -0.6]} s={[2.12, 0.22, 3.62]} m={M.white} color="#dc2626" />
      <Box p={[0, 0.82, 1.85]} s={[2.02, 0.16, 1.42]} m={M.white} color="#dc2626" />
      <Box p={[0, 2.45, 1.0]} s={[1.6, 0.12, 0.25]} m={M.white} color="#ef4444" />
      <Box p={[0, 2.45, -2.3]} s={[0.6, 0.1, 0.15]} m={M.white} color="#3b82f6" />
      {[[1.065, 0], [-1.065, Math.PI]].map(([x, r]) => (
        <group key={x} position={[x, 1.65, -0.6]} rotation={[0, (r as number) + Math.PI / 2, 0]}>
          <Text fontSize={0.32} color="#dc2626" anchorX="center">
            AMBULANCE
          </Text>
          <Box p={[0, 0.5, 0]} s={[0.36, 0.1, 0.01]} m={M.white} color="#dc2626" cast={false} />
          <Box p={[0, 0.5, 0]} s={[0.1, 0.36, 0.01]} m={M.white} color="#dc2626" cast={false} />
        </group>
      ))}
      {[-0.95, 0.95].map((x) =>
        [-1.6, 1.8].map((z) => <Cyl key={`${x}${z}`} p={[x, 0.36, z]} r={0.36} h={0.26} m={M.darkPlastic} rot={[0, 0, Math.PI / 2]} />),
      )}
    </group>
  );
}

/** Pharmacy shelving stocked with boxes. */
export function StockedShelf({ p, yaw = 0 }: { p: P3; yaw?: number }) {
  const boxes = useMemo(() => {
    const out: { x: number; y: number; w: number; h: number; c: string }[] = [];
    const colors = ["#f8fafc", "#dbeafe", "#fde68a", "#fecaca", "#bbf7d0", "#e9d5ff"];
    let seed = Math.abs(Math.round(p[0] * 13 + p[2] * 7));
    const rnd = () => ((seed = (seed * 9301 + 49297) % 233280) / 233280);
    for (const y of [0.42, 0.95, 1.48]) {
      let x = -0.45;
      while (x < 0.45) {
        const w = 0.08 + rnd() * 0.1;
        out.push({ x: x + w / 2, y, w, h: 0.12 + rnd() * 0.16, c: colors[Math.floor(rnd() * colors.length)] });
        x += w + 0.015;
      }
    }
    return out;
  }, [p]);
  return (
    <group position={p} rotation={[0, yaw, 0]}>
      <Prop name="steel_frame_shelves_01" p={[0, 0, 0]} scale={0.1} />
      {boxes.map((b, i) => (
        <Box key={i} p={[b.x, b.y + b.h / 2, 0]} s={[b.w, b.h, 0.22]} m={M.white} color={b.c} cast={false} />
      ))}
    </group>
  );
}
