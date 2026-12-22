// Hospital floor plan (metres). x: west(-) to east(+), z: north(-) to south(+). Entrance is south.
import type { Bed, Patient, Staff, Zone } from "./types";

export type V2 = [number, number];

export interface Room {
  zone: Zone;
  label: string;
  rect: [number, number, number, number]; // x1, x2, z1, z2
  color: string;
  door: string; // waypoint id of the doorway
  doorSide: "n" | "s" | "e" | "w";
  doorAt: number; // coordinate along the door wall
}

export const BOUNDS = { x1: -22, x2: 22, z1: -15.5, z2: 18 };

export const ROOMS: Room[] = [
  { zone: "reception", label: "Reception", rect: [-5, 5, 6, 12], color: "#1d3b4f", door: "R", doorSide: "s", doorAt: 0 },
  { zone: "waiting", label: "Waiting Area", rect: [-20, -8.5, 2, 12.5], color: "#23324a", door: "WM", doorSide: "e", doorAt: 7 },
  { zone: "triage", label: "Triage", rect: [8.5, 20, 4, 12.5], color: "#3a3320", door: "EM", doorSide: "w", doorAt: 9 },
  { zone: "emergency", label: "Emergency Department", rect: [8.5, 21, -14.5, -1], color: "#45232a", door: "ESM", doorSide: "w", doorAt: -5 },
  { zone: "ward", label: "General Ward", rect: [-21, -8.5, -14.5, -1], color: "#1f3d30", door: "WSM", doorSide: "e", doorAt: -5 },
  { zone: "pharmacy", label: "Pharmacy", rect: [-5, 5, -14.5, -8], color: "#2f2747", door: "SE", doorSide: "e", doorAt: -11 },
  { zone: "office", label: "Admin Office", rect: [-5, 5, -6, -2], color: "#2a2f38", door: "C", doorSide: "s", doorAt: 0 },
];

// Corridor waypoint graph.
export const NODES: Record<string, V2> = {
  OUT: [0, 18],
  L: [0, 15],
  LW: [-7, 15],
  LE: [7, 15],
  R: [0, 12.8],
  WM: [-7, 7],
  W: [-7, 0],
  WSM: [-7, -5],
  SW: [-7, -11],
  EM: [7, 9],
  E: [7, 0],
  ESM: [7, -5],
  SE: [7, -11],
  C: [0, 0],
};

const EDGES: [string, string][] = [
  ["OUT", "L"], ["L", "LW"], ["L", "LE"], ["L", "R"],
  ["LW", "WM"], ["WM", "W"], ["W", "WSM"], ["WSM", "SW"],
  ["LE", "EM"], ["EM", "E"], ["E", "ESM"], ["ESM", "SE"],
  ["W", "C"], ["C", "E"],
];

const ADJ: Record<string, string[]> = {};
for (const [a, b] of EDGES) {
  (ADJ[a] ??= []).push(b);
  (ADJ[b] ??= []).push(a);
}

const ZONE_NODE: Record<Zone, string> = {
  entrance: "L",
  exit: "OUT",
  reception: "R",
  waiting: "WM",
  triage: "EM",
  emergency: "ESM",
  ward: "WSM",
  pharmacy: "SE",
  office: "C",
};

function bfs(from: string, to: string): string[] {
  const prev: Record<string, string | null> = { [from]: null };
  const queue = [from];
  while (queue.length) {
    const n = queue.shift()!;
    if (n === to) break;
    for (const m of ADJ[n] ?? []) {
      if (!(m in prev)) {
        prev[m] = n;
        queue.push(m);
      }
    }
  }
  const path: string[] = [];
  for (let n: string | null = to; n; n = prev[n] ?? null) path.unshift(n);
  return path;
}

/** Waypoints from one zone's doorway to another's, ending at `target`. */
export function route(fromZone: Zone, toZone: Zone, target: V2): V2[] {
  if (fromZone === toZone) return [target];
  return [...bfs(ZONE_NODE[fromZone], ZONE_NODE[toZone]).map((n) => NODES[n]), target];
}

// ---------------------------------------------------------------- slots
// Characters face +z at yaw 0; yaw = PI faces north (-z).
export const BED_POS: Record<string, V2> = {
  E1: [10.6, -12], E2: [13.6, -12], E3: [16.6, -12], E4: [19.6, -12],
  W1: [-18.5, -12.3], W2: [-14.5, -12.3], W3: [-10.5, -12.3],
  W4: [-18.5, -3.7], W5: [-14.5, -3.7], W6: [-10.5, -3.7],
};
/** Bed heading: 0 = head of the bed to the north wall, PI = head to the south wall. */
export const BED_YAW: Record<string, number> = { W4: Math.PI, W5: Math.PI, W6: Math.PI };

export const TRIAGE_BAYS: V2[] = [[11.5, 7.6], [16.5, 7.6]];

/** Waiting room: three rows of beam seating facing the TV on the north wall. */
export const WAITING_ROWS = [4.6, 7.4, 10.2];
export const WAITING_BLOCKS = [-18.9, -14.1]; // x of the first seat in each 6-seat block
export const SEAT_GAP = 0.66;
const WAITING_CHAIRS: V2[] = [];
for (const z of WAITING_ROWS) for (const x0 of WAITING_BLOCKS) for (let i = 0; i < 6; i++) WAITING_CHAIRS.push([x0 + i * SEAT_GAP, z]);
export { WAITING_CHAIRS };

/** Holding chairs (patients waiting for a doctor) in ED and ward. */
export const ED_CHAIRS: V2[] = Array.from({ length: 10 }, (_, i) => [10.2 + (i % 5) * 2.1, -6.6 - Math.floor(i / 5) * 1.6] as V2);
export const WARD_CHAIRS: V2[] = Array.from({ length: 10 }, (_, i) => [-19.2 + (i % 5) * 2.1, -8.2 - Math.floor(i / 5) * 1.3] as V2);

export const CHAIR_SEAT = 0.46;
export const COUCH_SEAT = 0.66;

export interface Placement {
  pos: V2;
  pose: "stand" | "sit" | "lie";
  yaw: number;
  seat?: number; // seat height for "sit"
  bedYaw?: number;
}

function grid(origin: V2, cols: number, dx: number, dz: number, slot: number): V2 {
  return [origin[0] + (slot % cols) * dx, origin[1] + Math.floor(slot / cols) * dz];
}

export function patientPosition(p: Patient): Placement {
  if (p.bed_id && BED_POS[p.bed_id]) return { pos: BED_POS[p.bed_id], pose: "lie", yaw: 0, bedYaw: BED_YAW[p.bed_id] ?? 0 };
  switch (p.zone) {
    case "entrance":
      return { pos: [((p.slot % 3) - 1) * 1.2, 15.8], pose: "stand", yaw: Math.PI };
    case "reception":
      return { pos: [p.slot % 2 === 0 ? -2 : 2, 9.9], pose: "stand", yaw: Math.PI };
    case "waiting": {
      if (p.slot < WAITING_CHAIRS.length) return { pos: WAITING_CHAIRS[p.slot], pose: "sit", yaw: Math.PI, seat: CHAIR_SEAT };
      return { pos: grid([-9.6, 3.2], 1, 0, 0.9, p.slot - WAITING_CHAIRS.length), pose: "stand", yaw: -Math.PI / 2 };
    }
    case "triage":
      return { pos: TRIAGE_BAYS[p.slot % 2], pose: "sit", yaw: 0, seat: COUCH_SEAT };
    case "emergency":
      return { pos: ED_CHAIRS[p.slot % ED_CHAIRS.length], pose: "sit", yaw: 0, seat: CHAIR_SEAT };
    case "ward":
      return { pos: WARD_CHAIRS[p.slot % WARD_CHAIRS.length], pose: "sit", yaw: 0, seat: CHAIR_SEAT };
    case "pharmacy":
      return { pos: p.slot === 0 ? [0, -10.5] : [3.6 - (p.slot - 1) * 0.9, -9], pose: "stand", yaw: Math.PI };
    case "exit":
      return { pos: [((p.id.charCodeAt(p.id.length - 1) % 3) - 1) * 1.5, 21], pose: "stand", yaw: 0 };
    default:
      return { pos: [0, 0], pose: "stand", yaw: 0 };
  }
}

export interface StaffPlacement {
  pos: V2;
  yaw: number;
  attending: boolean;
}

export function staffPosition(s: Staff, patients: Map<string, Placement>): StaffPlacement {
  if (s.busy_with && (s.role === "doctor" || (s.role === "nurse" && s.department !== "triage"))) {
    const pp = patients.get(s.busy_with);
    if (pp) {
      const side = s.role === "doctor" ? 1 : -1;
      const dz = pp.pose === "lie" ? 0.1 : 0.9;
      return { pos: [pp.pos[0] + side * 0.95, pp.pos[1] + dz], yaw: side > 0 ? -Math.PI / 2 : Math.PI / 2, attending: true };
    }
  }
  switch (s.zone) {
    case "reception":
      return { pos: [s.slot === 0 ? -2 : 2, 7.3], yaw: 0, attending: false };
    case "triage": {
      const bay = TRIAGE_BAYS[s.slot % 2];
      return { pos: [bay[0] + 0.2, bay[1] + 1.15], yaw: Math.PI, attending: !!s.busy_with };
    }
    case "emergency":
      return { pos: grid([11.6, -2.5], 4, 1.4, 0, s.slot), yaw: Math.PI, attending: false };
    case "ward":
      return { pos: grid([-17, -6.2], 4, 2.6, 0, s.slot + 2), yaw: Math.PI, attending: false };
    case "pharmacy":
      return { pos: [0, -12.6], yaw: 0, attending: false };
    case "office":
      return { pos: [-2.6 + s.slot * 2.6, -3.2], yaw: Math.PI, attending: false };
    default:
      return { pos: [0, 0], yaw: 0, attending: false };
  }
}

export function bedPosition(b: Bed): V2 {
  return BED_POS[b.id] ?? [0, 0];
}

// ------------------------------------------------------------ collision
export interface Box {
  x1: number;
  x2: number;
  z1: number;
  z2: number;
}

const DOOR_GAP = 2.6;

function segment(a: V2, b: V2, gapAt?: number, gap = DOOR_GAP): [V2, V2][] {
  if (gapAt === undefined) return [[a, b]];
  if (a[1] === b[1]) {
    return [
      [a, [gapAt - gap / 2, a[1]]],
      [[gapAt + gap / 2, a[1]], b],
    ];
  }
  return [
    [a, [a[0], gapAt - gap / 2]],
    [[a[0], gapAt + gap / 2], b],
  ];
}

/** Axis-aligned wall boxes (rooms + outer shell), for player collision. */
export const WALL_BOXES: Box[] = (() => {
  const segs: [V2, V2][] = [];
  for (const r of ROOMS) {
    if (r.zone === "reception") continue;
    const [x1, x2, z1, z2] = r.rect;
    segs.push(...segment([x1, z1], [x2, z1], r.doorSide === "n" ? r.doorAt : undefined));
    segs.push(...segment([x1, z2], [x2, z2], r.doorSide === "s" ? r.doorAt : undefined));
    segs.push(...segment([x1, z1], [x1, z2], r.doorSide === "w" ? r.doorAt : undefined));
    segs.push(...segment([x2, z1], [x2, z2], r.doorSide === "e" ? r.doorAt : undefined));
  }
  const { x1, x2, z1, z2 } = BOUNDS;
  segs.push([[x1, z1], [x2, z1]], ...segment([x1, z2], [x2, z2], 0, 5), [[x1, z1], [x1, z2]], [[x2, z1], [x2, z2]]);
  return segs.map(([a, b]) => ({
    x1: Math.min(a[0], b[0]) - 0.1,
    x2: Math.max(a[0], b[0]) + 0.1,
    z1: Math.min(a[1], b[1]) - 0.1,
    z2: Math.max(a[1], b[1]) + 0.1,
  }));
})();

export function blocked(x: number, z: number, radius = 0.35): boolean {
  return WALL_BOXES.some((b) => x > b.x1 - radius && x < b.x2 + radius && z > b.z1 - radius && z < b.z2 + radius);
}
