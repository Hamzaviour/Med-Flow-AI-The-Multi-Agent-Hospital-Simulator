// Casting: which Microsoft Rocketbox avatar (MIT licence) plays which character.
import type { Patient, Staff } from "./types";

export type Sex = "m" | "f";
export type Clip = "idle" | "walk" | "run" | "sit" | "talk" | "breathe" | "documents" | "injured";

export const CLIPS: Clip[] = ["idle", "walk", "run", "sit", "talk", "breathe", "documents", "injured"];

export interface Avatar {
  model: string; // file in /models/people
  sex: Sex;
}

const a = (model: string): Avatar => ({ model, sex: model.includes("Female") ? "f" : "m" });

const STAFF: Record<string, Avatar> = {
  D1: a("Medical_Male_03"), // white coat + stethoscope
  D2: a("Medical_Male_01"),
  D3: a("Medical_Female_02"),
  D4: a("Medical_Female_02"),
  D5: a("Medical_Male_04"), // green scrubs (on call)
  N1: a("Medical_Female_01"),
  N2: a("Medical_Male_05"),
  N3: a("Medical_Female_01"),
  R1: a("Business_Female_01"),
  R2: a("Business_Male_02"),
  P1: a("Business_Female_02"),
  A1: a("Business_Male_03"),
};

const ROLE_FALLBACK: Record<Staff["role"], Avatar> = {
  doctor: a("Medical_Male_03"),
  nurse: a("Medical_Female_01"),
  receptionist: a("Business_Female_01"),
  pharmacist: a("Business_Female_02"),
  administrator: a("Business_Male_03"),
};

const MALE_PATIENTS = ["Male_Adult_01", "Male_Adult_05", "Male_Adult_08"].map(a);
const FEMALE_PATIENTS = ["Female_Adult_01", "Female_Adult_05", "Female_Adult_08"].map(a);

export const PLAYER_AVATAR = a("Business_Male_01");

export const ALL_MODELS = Array.from(
  new Set([...Object.values(STAFF), ...MALE_PATIENTS, ...FEMALE_PATIENTS, PLAYER_AVATAR].map((x) => x.model)),
);

function hash(s: string): number {
  let h = 0;
  for (const c of s) h = (h * 31 + c.charCodeAt(0)) | 0;
  return Math.abs(h);
}

export function staffAvatar(s: Staff): Avatar {
  return STAFF[s.id] ?? ROLE_FALLBACK[s.role];
}

export function patientAvatar(p: Patient): Avatar {
  const pool = p.sex === "F" ? FEMALE_PATIENTS : MALE_PATIENTS;
  return pool[hash(p.id) % pool.length];
}

export const modelUrl = (model: string) => `/models/people/${model}.glb`;
export const clipUrl = (sex: Sex, clip: Clip) => `/models/anims/${sex}_${clip}.glb`;
