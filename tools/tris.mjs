import { NodeIO } from "@gltf-transform/core";
import { ALL_EXTENSIONS } from "@gltf-transform/extensions";
import { readdirSync } from "node:fs";
const io = new NodeIO().registerExtensions(ALL_EXTENSIONS);
for (const dir of process.argv.slice(2)) for (const f of readdirSync(dir)) {
  const doc = await io.read(`${dir}/${f}`);
  let t = 0;
  for (const m of doc.getRoot().listMeshes()) for (const p of m.listPrimitives()) t += (p.getIndices()?.getCount() ?? p.getAttribute("POSITION").getCount()) / 3;
  console.log(f.padEnd(32), Math.round(t));
}
