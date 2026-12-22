import { NodeIO } from "@gltf-transform/core";
import { ALL_EXTENSIONS } from "@gltf-transform/extensions";
import { getBounds } from "@gltf-transform/functions";
import { readdirSync, statSync } from "node:fs";
const io = new NodeIO().registerExtensions(ALL_EXTENSIONS);
for (const f of readdirSync(".")) {
  const doc = await io.read(f);
  const b = getBounds(doc.getRoot().listScenes()[0]);
  const size = b.max.map((v, i) => (v - b.min[i]).toFixed(2));
  console.log(f.padEnd(34), (statSync(f).size / 1e6).toFixed(2) + "MB", "size", size.join(" x "), "minY", b.min[1].toFixed(2), "center", ((b.max[0]+b.min[0])/2).toFixed(2), ((b.max[2]+b.min[2])/2).toFixed(2));
}
