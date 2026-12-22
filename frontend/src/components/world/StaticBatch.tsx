"use client";

// Merges static meshes that share a look into a few draw calls (hundreds of furniture boxes -> ~40 meshes).
// Meshes marked userData.dynamic, skinned meshes and text are left alone.
import { useLayoutEffect, useRef, useState } from "react";
import { BufferAttribute, BufferGeometry, Matrix4, Mesh, type Group, type Material, type MeshStandardMaterial } from "three";
import { mergeGeometries } from "three/examples/jsm/utils/BufferGeometryUtils.js";

function materialKey(m: Material): string {
  const s = m as MeshStandardMaterial;
  return [
    m.type,
    s.color?.getHexString(),
    s.roughness,
    s.metalness,
    s.map?.uuid,
    s.normalMap?.uuid,
    s.roughnessMap?.uuid,
    s.metalnessMap?.uuid,
    s.aoMap?.uuid,
    s.emissiveMap?.uuid,
    s.emissive?.getHexString(),
    m.transparent,
    m.opacity,
    m.side,
    m.alphaTest,
  ].join("|");
}

function normalise(g: BufferGeometry): BufferGeometry {
  const out = (g.index ? g.toNonIndexed() : g.clone()) as BufferGeometry;
  for (const name of Object.keys(out.attributes)) if (!["position", "normal", "uv"].includes(name)) out.deleteAttribute(name);
  if (!out.attributes.normal) out.computeVertexNormals();
  if (!out.attributes.uv) out.setAttribute("uv", new BufferAttribute(new Float32Array(out.attributes.position.count * 2), 2));
  out.morphAttributes = {};
  return out;
}

export function StaticBatch({ children }: { children: React.ReactNode }) {
  const src = useRef<Group>(null);
  const [merged, setMerged] = useState<Mesh[]>([]);

  useLayoutEffect(() => {
    const root = src.current;
    if (!root) return;
    root.updateWorldMatrix(true, true);
    const inv = new Matrix4().copy(root.matrixWorld).invert();
    const buckets = new Map<string, { material: Material; geoms: BufferGeometry[]; cast: boolean }>();
    const hidden: Mesh[] = [];
    root.traverse((o) => {
      const mesh = o as Mesh & { isSkinnedMesh?: boolean; isTroikaText?: boolean };
      if (!mesh.isMesh || mesh.isSkinnedMesh || mesh.isTroikaText || mesh.userData.dynamic || Array.isArray(mesh.material)) return;
      if ((mesh.geometry as BufferGeometry & { isInstancedBufferGeometry?: boolean }).isInstancedBufferGeometry) return; // troika text
      let p: typeof o | null = mesh;
      while (p && p !== root) {
        if (p.userData.dynamic) return;
        p = p.parent;
      }
      const material = mesh.material as Material;
      const key = materialKey(material);
      const g = normalise(mesh.geometry).applyMatrix4(new Matrix4().multiplyMatrices(inv, mesh.matrixWorld));
      const b = buckets.get(key) ?? { material, geoms: [], cast: false };
      b.geoms.push(g);
      b.cast ||= mesh.castShadow;
      buckets.set(key, b);
      hidden.push(mesh);
    });
    const meshes: Mesh[] = [];
    buckets.forEach(({ material, geoms, cast }) => {
      const geometry = mergeGeometries(geoms, false);
      geoms.forEach((g) => g.dispose());
      if (!geometry) return;
      const m = new Mesh(geometry, material);
      m.castShadow = cast;
      m.receiveShadow = true;
      m.matrixAutoUpdate = false;
      meshes.push(m);
    });
    hidden.forEach((m) => (m.visible = false));
    setMerged(meshes);
    return () => {
      hidden.forEach((m) => (m.visible = true));
      meshes.forEach((m) => m.geometry.dispose());
    };
  }, []);

  return (
    <>
      <group ref={src}>{children}</group>
      {merged.map((m) => (
        <primitive key={m.uuid} object={m} />
      ))}
    </>
  );
}
