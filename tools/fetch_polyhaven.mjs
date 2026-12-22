// Download CC0 assets from Poly Haven (https://polyhaven.com, CC0) and pack them for the web.
// Models -> frontend/public/models/props/<id>.glb (textures downscaled to 512px)
// Textures -> frontend/public/textures/<id>/{diff,nor,arm}.jpg
// HDRI -> frontend/public/hdri/<id>.hdr
import { mkdirSync, writeFileSync, existsSync } from "node:fs";
import path from "node:path";
import { NodeIO } from "@gltf-transform/core";
import { ALL_EXTENSIONS } from "@gltf-transform/extensions";
import { dedup, prune, textureCompress } from "@gltf-transform/functions";
import sharp from "sharp";

const ROOT = path.resolve("..");
const PUB = path.join(ROOT, "frontend", "public");
const SRC = path.join(ROOT, "assets-src", "polyhaven");
const io = new NodeIO().registerExtensions(ALL_EXTENSIONS);

const MODELS = process.env.SKIP_MODELS ? [] : [
  "wheelchair_01", "potted_plant_01", "potted_plant_04", "metal_trash_can", "wall_clock", "medical_box",
  "steel_frame_shelves_01", "metal_office_desk", "drawer_cabinet", "side_table_01", "WetFloorSign_01",
  "korean_fire_extinguisher_01", "Television_01", "sofa_02", "classic_laptop", "clipboard", "vintage_crutches_01",
  "modern_arm_chair_01", "plastic_crate_01", "cardboard_box_01",
];
const TEXTURES = ["painted_plaster_wall", "large_grey_tiles"]; // floors use a generated vinyl texture
const HDRIS = ["hospital_room"];

async function download(url, dest) {
  if (existsSync(dest)) return;
  const r = await fetch(url);
  if (!r.ok) throw new Error(`${r.status} ${url}`);
  mkdirSync(path.dirname(dest), { recursive: true });
  writeFileSync(dest, Buffer.from(await r.arrayBuffer()));
}

async function files(id) {
  const r = await fetch(`https://api.polyhaven.com/files/${id}`);
  if (!r.ok) throw new Error(`files ${id}: ${r.status}`);
  return r.json();
}

async function model(id) {
  const f = (await files(id)).gltf["1k"].gltf;
  const dir = path.join(SRC, id);
  const main = path.join(dir, path.basename(f.url));
  await download(f.url, main);
  for (const [rel, inc] of Object.entries(f.include)) await download(inc.url, path.join(dir, rel));
  const doc = await io.read(main);
  await doc.transform(
    dedup(),
    prune(),
    textureCompress({ encoder: sharp, targetFormat: "jpeg", resize: [512, 512], quality: 82 }),
  );
  mkdirSync(path.join(PUB, "models", "props"), { recursive: true });
  await io.write(path.join(PUB, "models", "props", `${id}.glb`), doc);
  console.log("model", id);
}

async function texture(id) {
  const f = await files(id);
  const out = path.join(PUB, "textures", id);
  mkdirSync(out, { recursive: true });
  const pick = { diff: f.Diffuse, nor: f.nor_gl, arm: f.arm };
  for (const [name, entry] of Object.entries(pick)) {
    if (!entry) continue;
    const url = entry["1k"].jpg?.url ?? entry["1k"].png?.url;
    const raw = path.join(SRC, "tex", id, `${name}${path.extname(url)}`);
    await download(url, raw);
    await sharp(raw).resize(1024, 1024).jpeg({ quality: 82 }).toFile(path.join(out, `${name}.jpg`));
  }
  console.log("texture", id);
}

async function hdri(id) {
  const f = await files(id);
  mkdirSync(path.join(PUB, "hdri"), { recursive: true });
  await download(f.hdri["1k"].hdr.url, path.join(PUB, "hdri", `${id}.hdr`));
  console.log("hdri", id);
}

for (const id of MODELS) await model(id).catch((e) => console.error("FAIL", id, e.message));
for (const id of TEXTURES) await texture(id).catch((e) => console.error("FAIL", id, e.message));
for (const id of HDRIS) await hdri(id).catch((e) => console.error("FAIL", id, e.message));
