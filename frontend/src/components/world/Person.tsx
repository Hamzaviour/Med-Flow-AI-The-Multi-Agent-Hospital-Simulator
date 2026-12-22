"use client";

// Animated, skinned human built from a Microsoft Rocketbox avatar (MIT) and shared Rocketbox motion clips.
import { useGLTF } from "@react-three/drei";
import { useFrame } from "@react-three/fiber";
import { useEffect, useMemo, useRef } from "react";
import {
  AnimationClip,
  AnimationMixer,
  VectorKeyframeTrack,
  type AnimationAction,
  type KeyframeTrack,
  type Mesh,
  type Object3D,
} from "three";
import { clone } from "three/examples/jsm/utils/SkeletonUtils.js";
import { ALL_MODELS, CLIPS, clipUrl, modelUrl, type Clip, type Sex } from "@/lib/avatars";

const LOCOMOTION: Clip[] = ["walk", "run", "injured"];
const clipCache = new Map<string, Record<Clip, AnimationClip>>();

/** Remove horizontal root motion so locomotion clips play in place (the sim moves the character). */
function inPlace(track: KeyframeTrack): KeyframeTrack {
  if (track.name !== "Bip01.position") return track;
  const v = track.values.slice();
  for (let i = 0; i < v.length; i += 3) {
    v[i] = v[0];
    v[i + 2] = v[2];
  }
  return new VectorKeyframeTrack(track.name, Array.from(track.times), Array.from(v));
}

function buildClips(sex: Sex, sources: { animations: AnimationClip[] }[]): Record<Clip, AnimationClip> {
  const cached = clipCache.get(sex);
  if (cached) return cached;
  const out = {} as Record<Clip, AnimationClip>;
  CLIPS.forEach((name, i) => {
    const src = sources[i].animations[0];
    const tracks = src.tracks
      .filter((t) => !t.name.startsWith("Bip01_Footsteps"))
      .map((t) => (LOCOMOTION.includes(name) ? inPlace(t) : t));
    out[name] = new AnimationClip(name, src.duration, tracks);
  });
  clipCache.set(sex, out);
  return out;
}

export function Person({ model, sex, clip, timeScale = 1 }: { model: string; sex: Sex; clip: Clip; timeScale?: number }) {
  const { scene } = useGLTF(modelUrl(model));
  const sources = useGLTF(CLIPS.map((c) => clipUrl(sex, c)));
  const clips = useMemo(() => buildClips(sex, sources), [sex, sources]);

  const object = useMemo(() => {
    const o = clone(scene) as Object3D;
    o.traverse((child) => {
      const m = child as Mesh;
      if (m.isMesh) {
        m.castShadow = true;
        m.frustumCulled = false; // skinned bounds don't follow the animation
      }
    });
    return o;
  }, [scene]);

  const mixer = useMemo(() => new AnimationMixer(object), [object]);
  const current = useRef<AnimationAction | null>(null);

  useEffect(() => {
    const next = mixer.clipAction(clips[clip]);
    if (current.current === next) return;
    next.reset();
    if (!current.current) next.time = Math.random() * next.getClip().duration; // desync crowds
    next.fadeIn(0.3).play();
    current.current?.fadeOut(0.3);
    current.current = next;
  }, [clip, clips, mixer]);

  useEffect(() => {
    current.current?.setEffectiveTimeScale(timeScale);
  }, [timeScale, clip]);

  useEffect(
    () => () => {
      mixer.stopAllAction();
      current.current = null; // StrictMode re-runs effects: let the clip effect start again
    },
    [mixer],
  );

  useFrame((_, dt) => mixer.update(Math.min(dt, 0.1)));

  return <primitive object={object} />;
}

/** Warm the loader cache so characters don't pop in one by one. */
export function preloadPeople() {
  ALL_MODELS.forEach((m) => useGLTF.preload(modelUrl(m)));
  (["m", "f"] as Sex[]).forEach((s) => CLIPS.forEach((c) => useGLTF.preload(clipUrl(s, c))));
}
