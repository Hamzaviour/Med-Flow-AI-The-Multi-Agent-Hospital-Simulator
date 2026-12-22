// Build web-ready GLBs from Microsoft Rocketbox avatars (MIT licence).
// Usage: node build_people.mjs   (after fetch_avatar.sh + shrink_textures.py have run)
import { execFileSync } from "node:child_process";
import { existsSync, mkdirSync, readFileSync, readdirSync } from "node:fs";
import path from "node:path";
import { NodeIO } from "@gltf-transform/core";
import { prune, dedup, resample } from "@gltf-transform/functions";

const ROOT = path.resolve("..");
const SRC = path.join(ROOT, "assets-src");
const OUT = path.join(ROOT, "frontend", "public", "models");
const FBX2GLTF = path.join("node_modules", "fbx2gltf", "bin", "Windows_NT", "FBX2glTF.exe");
const io = new NodeIO();

function fbxToGlb(input, outBase) {
  execFileSync(FBX2GLTF, ["--binary", "--input", input, "--output", outBase], { stdio: "pipe" });
  return outBase + ".glb";
}

async function buildAvatar(name) {
  const dir = path.join(SRC, "avatars", name);
  const tex = path.join(dir, "Textures");
  const raw = fbxToGlb(path.join(dir, `${name}.fbx`), path.join(dir, "raw"));
  const doc = await io.read(raw);
  const files = readdirSync(tex);
  const find = (stem, kind) => {
    const hit = files.find((f) => f.toLowerCase().startsWith(`${stem}_${kind}`.toLowerCase()) && /\.(jpg|png)$/.test(f));
    return hit ? path.join(tex, hit) : null;
  };
  for (const mat of doc.getRoot().listMaterials()) {
    const stem = mat.getName();
    mat.setBaseColorTexture(null).setNormalTexture(null).setMetallicFactor(0).setRoughnessFactor(0.85);
    mat.setBaseColorFactor([1, 1, 1, 1]);
    // hair/eyelash cards are materials named "<id>_opacity" whose texture is "<id>_opacity_color.png" (RGBA)
    const color = find(stem, "color");
    if (color) {
      const t = doc.createTexture(path.basename(color)).setImage(readFileSync(color))
        .setMimeType(color.endsWith(".png") ? "image/png" : "image/jpeg");
      mat.setBaseColorTexture(t);
      if (color.endsWith(".png")) mat.setAlphaMode("MASK").setAlphaCutoff(0.4).setDoubleSided(true);
    }
    const normal = find(stem, "normal");
    if (normal) {
      const t = doc.createTexture(path.basename(normal)).setImage(readFileSync(normal)).setMimeType("image/jpeg");
      mat.setNormalTexture(t);
    }
    console.log(`  ${name}: material ${stem} color=${color ? path.basename(color) : "-"} normal=${normal ? "yes" : "-"}`);
  }
  for (const anim of doc.getRoot().listAnimations()) anim.dispose();
  await doc.transform(prune(), dedup());
  mkdirSync(path.join(OUT, "people"), { recursive: true });
  await io.write(path.join(OUT, "people", `${name}.glb`), doc);
}

async function buildAnim(file, clip) {
  const dir = path.join(SRC, "anims");
  const raw = fbxToGlb(path.join(dir, file), path.join(dir, clip + "_raw"));
  const doc = await io.read(raw);
  const anims = doc.getRoot().listAnimations();
  anims.forEach((a) => a.setName(clip));
  for (const mesh of doc.getRoot().listMeshes()) mesh.dispose();
  await doc.transform(prune({ keepLeaves: true }), resample());
  mkdirSync(path.join(OUT, "anims"), { recursive: true });
  await io.write(path.join(OUT, "anims", `${clip}.glb`), doc);
  console.log(`  anim ${clip}: ${anims.length} clip(s)`);
}

const avatars = readdirSync(path.join(SRC, "avatars")).filter((d) => existsSync(path.join(SRC, "avatars", d, `${d}.fbx`)));
for (const a of avatars) await buildAvatar(a);

const CLIPS = {
  idle: "idle_neutral_01",
  walk: "walk_neutral_01",
  run: "run_neutral_01",
  sit: "sit_chair_idle_neutral_01",
  talk: "gestic_talk_neutral_01",
  breathe: "idle_breathe_01",
  documents: "documents_idle",
};
for (const g of ["m", "f"]) {
  for (const [clip, src] of Object.entries(CLIPS)) await buildAnim(`${g}_${src}.max.fbx`, `${g}_${clip}`);
  await buildAnim(g === "f" ? "f_walk_injured.max.fbx" : "m_walk_bruised.max.fbx", `${g}_injured`);
}
