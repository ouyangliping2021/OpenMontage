import {
  Matrix4,
  Vector3,
  Container3D,
  Mesh3D,
  Model3D,
  Quaternion,
  parseGltf,
  type Scene3DSource,
} from "@pixi/3d";
import { Texture, type Ticker } from "pixi.js";
import type { Setup } from "./output";
import type { Track, Timeline, Vertex } from "./world";
import { smooth, clamp } from "./world";
import type { Studio } from "./pixiPbr";
import { animateShader, shader } from "./pixiFx";

export type Bundle = {
  doc: Parameters<typeof parseGltf>[0];
  buffers: string[];
  images: string[];
};
type Clip = {
  clip: string;
  start: number;
  duration: number;
  offset: number;
  blend: number;
  speed: number;
  loop: boolean;
};
type Channel = {
  node: string;
  bone: boolean;
  property: "rotation" | "position" | "scale" | "weights";
  keys: { at: number; value: number[] }[];
  ease: "linear" | "smooth" | "step";
};
export type Model = {
  asset: string;
  scene?: string;
  units: number;
  offset: Vertex;
  rotation: Vertex;
  override_material: boolean;
  clips: Clip[];
  channels: Channel[];
};
export type Sources = Map<string, Scene3DSource>;
const rad = Math.PI / 180;

function decode(s: string) {
  return Uint8Array.from(atob(s), (x) => x.charCodeAt(0)).buffer;
}
export async function load(setup: Setup) {
  const sources: Sources = new Map();
  for (const [asset, bundle] of Object.entries(setup.models ?? {})) {
    const images = await Promise.all(
      bundle.images.map(async (data) => {
        const bitmap = await createImageBitmap(new Blob([decode(data)]), {
          colorSpaceConversion: "none",
        });
        return Texture.from(bitmap, true);
      }),
    );
    sources.set(
      asset,
      await parseGltf(bundle.doc, bundle.buffers.map(decode), images),
    );
  }
  return sources;
}

export function sampleChannel(channel: Channel, at: number) {
  const { keys, ease } = channel;
  const i = keys.findIndex((k) => k.at > at);
  if (i < 0) return keys[keys.length - 1].value;
  if (!i || ease === "step") return keys[Math.max(0, i - 1)].value;
  const a = keys[i - 1],
    b = keys[i],
    t = (at - a.at) / (b.at - a.at);
  return a.value.map(
    (x, j) => x + (b.value[j] - x) * (ease === "smooth" ? smooth(t) : t),
  );
}
function bind(model: Model3D, channel: Channel) {
  const name = channel.node,
    prop = channel.property;
  if (channel.bone) {
    const skeletons = model.skeletons.filter((s) => s.indexOf(name) >= 0);
    if (skeletons.length !== 1) throw Error("Expected one bone named " + name);
    const s = skeletons[0],
      i = s.indexOf(name);
    const q = new Quaternion();
    return (at: number) => {
      const v = sampleChannel(channel, at);
      if (prop === "rotation") {
        q.setFromEuler({ x: v[0] * rad, y: v[1] * rad, z: v[2] * rad });
        s.localRotation.set([q.x, q.y, q.z, q.w], i * 4);
      } else
        (prop === "position" ? s.localPosition : s.localScale).set(v, i * 3);
      s.dirty = true;
    };
  }
  const matches = model.getChildrenByLabel(name, true);
  if (matches.length !== 1) throw Error("Expected one glTF node named " + name);
  const node = matches[0];
  if (prop === "weights") {
    const meshes = [node, ...node.children].filter(
      (m): m is Mesh3D => m instanceof Mesh3D && !!m.weights,
    );
    if (
      !meshes.length ||
      meshes.some((m) => m.weights!.length !== channel.keys[0].value.length)
    )
      throw Error(name + ": morph weight count mismatch");
    return (at: number) => {
      const values = sampleChannel(channel, at);
      for (const mesh of meshes) mesh.weights!.set(values);
    };
  }
  return (at: number) => {
    const [x, y, z] = sampleChannel(channel, at);
    if (prop === "rotation")
      node.rotation = { x: x * rad, y: y * rad, z: z * rad };
    else node[prop].set(x, y, z);
  };
}

// Always evaluate clips from the bind pose. No state from another seek, QA mask
// or shutter subframe may contribute to the blend.
function playback(model: Model3D, clips: Clip[]) {
  if (!clips.length) return () => {};
  const player = model.player;
  if (!player) throw Error("This model has no animation clips");
  const reset: (() => void)[] = [];
  function snapshot(node: Container3D) {
    const { x, y, z } = node.position,
      q = node.quaternion,
      s = node.scale;
    const rotation = { x: q.x, y: q.y, z: q.z, w: q.w },
      scale = [s.x, s.y, s.z] as Vertex;
    const weights = node instanceof Mesh3D ? node.weights?.slice() : undefined;
    reset.push(() => {
      node.position.set(x, y, z);
      node.quaternion = rotation;
      node.scale.set(...scale);
      if (weights && node instanceof Mesh3D) node.weights!.set(weights);
    });
    node.children.forEach(snapshot);
  }
  model.children.forEach(snapshot);
  for (const s of model.skeletons) {
    const pos = s.localPosition.slice(),
      rot = s.localRotation.slice(),
      size = s.localScale.slice();
    reset.push(() => {
      s.localPosition.set(pos);
      s.localRotation.set(rot);
      s.localScale.set(size);
      s.dirty = true;
    });
  }
  for (const c of clips)
    if (!player.getAnimation(c.clip))
      throw Error("Missing model animation " + c.clip);
  function apply(c: Clip, t: number, weight: number) {
    const state = player!.getState(c.clip);
    state.loop = c.loop;
    state.weight = weight;
    state.gotoAndPlay(
      c.offset + Math.min(c.duration, Math.max(0, t - c.start)) * c.speed,
    );
  }
  return (at: number) => {
    player.stop();
    reset.forEach((f) => f());
    let i = clips.length - 1;
    while (i >= 0 && clips[i].start > at) i--;
    if (i < 0) return;
    const c = clips[i],
      prior = clips[i - 1];
    const weight =
      c.blend && prior && prior.clip !== c.clip
        ? smooth(clamp((at - c.start) / c.blend))
        : 1;
    if (weight < 1) apply(prior, at, 1 - weight);
    apply(c, at, weight);
    player.update({ deltaMS: 0 } as Ticker);
  };
}

export function instance(
  parent: Container3D,
  track: Track,
  sources: Sources,
  studio: Studio,
  spec: Timeline,
) {
  const config = track.model3d!,
    source = sources.get(config.asset);
  if (!source) throw Error("Missing approved model " + config.asset);
  if (config.scene && !source.scene[config.scene])
    throw Error("Missing model scene " + config.scene);
  const { fill, pbr } = track.mesh[0];
  const program = pbr?.shader;
  const model = Model3D.from(source, {
    scene: config.scene ?? undefined,
    autoUpdate: false,
    autoPlay: false,
    castShadow: pbr?.cast_shadow ?? true,
    receiveShadow: pbr?.receive_shadow ?? true,
    materials: (material) =>
      config.override_material && pbr
        ? studio!.material(parseInt(fill.slice(1, 7), 16), pbr)
        : material.clone(program ? { extraBits: [shader(program)] } : {}),
  });
  parent.addChild(model);
  model.position.set(...config.offset);
  const [x, y, z] = config.rotation;
  model.rotation.set(x * rad, y * rad, z * rad);
  model.scale.set(config.units, config.units, config.units);
  const play = playback(model, config.clips);
  const channels = config.channels.map((c) => bind(model, c));
  const materials = model.materials.map((m) => ({
    m,
    alpha: m.alpha,
    mode: m.alphaMode,
  }));
  const pose = (at: number, opacity: number) => {
    play(at - spec.start);
    for (const update of channels) update(at - spec.start);
    for (const { m, alpha, mode } of materials) {
      m.alpha = alpha * opacity;
      m.alphaMode = opacity < 1 ? "blend" : mode;
      if (program) animateShader(m, program, at, spec);
    }
  };
  return { model, pose };
}

export type Socket = {
  target: string;
  node: string;
  bone: boolean;
  start: number;
  end: number;
  blend: number;
  offset: Vertex;
  orient: boolean;
};

// A skeleton's worldMatrix is the skinning palette, including inverse bind matrices.
// A prop needs the posed joint itself, with no inverse bind transform.
function socketMatrix(model: Model3D, config: Socket) {
  const name = config.node;
  if (!config.bone) {
    const matches = model.getChildrenByLabel(name, true);
    if (matches.length !== 1) throw Error("Expected one socket named " + name);
    return () => matches[0].getGlobalTransform();
  }
  const matches = model.skeletons.filter((s) => s.indexOf(name) >= 0);
  if (matches.length !== 1) throw Error("Expected one joint named " + name);
  const s = matches[0],
    chain: number[] = [];
  for (let j = s.indexOf(name); j >= 0; j = s.parent[j]) chain.unshift(j);
  const m = new Matrix4(),
    q = new Quaternion(),
    pos = new Vector3(),
    scale = new Vector3();
  return () => {
    s.updateWorld();
    const result = model.getGlobalTransform();
    for (const j of chain) {
      const i = j * 3,
        k = j * 4,
        p = s.localPosition,
        r = s.localRotation,
        b = s.localScale;
      pos.set(p[i], p[i + 1], p[i + 2]);
      q.set(r[k], r[k + 1], r[k + 2], r[k + 3]);
      scale.set(b[i], b[i + 1], b[i + 2]);
      result.multiply(m.compose(pos, q, scale));
    }
    return result;
  };
}

export function attachment(config: Socket, model: Model3D, prop: Container3D) {
  const transform = socketMatrix(model, config);
  const target = new Vector3(),
    ignore = new Vector3(),
    rot = new Quaternion(),
    base = new Quaternion();
  return (t: number) => {
    const distance = Math.max(config.start - t, t - config.end);
    if (distance > config.blend) return;
    const mix = distance <= 0 ? 1 : smooth(1 - distance / config.blend);
    const matrix = transform();
    matrix.decompose(target, rot, ignore);
    target.set(...config.offset).applyMatrix4(matrix);
    const origin = prop.position;
    origin.set(
      origin.x + (target.x - origin.x) * mix,
      origin.y + (target.y - origin.y) * mix,
      origin.z + (target.z - origin.z) * mix,
    );
    if (config.orient) {
      // Pixi converts Euler angles lazily. Resolve the current authored rotation,
      // even if the previous draw was a mask with an identical Euler value.
      prop.updateLocalTransform();
      const q = prop.quaternion;
      base.set(q.x, q.y, q.z, q.w);
      prop.quaternion = base.slerp(rot.multiply(q), mix);
    }
  };
}
