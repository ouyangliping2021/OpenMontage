import * as T from "three";
import { GLTFLoader, type GLTF } from "three/addons/loaders/GLTFLoader.js";
import { clone } from "three/addons/utils/SkeletonUtils.js";
import type { Setup } from "./output";
import { sampleChannel, type Bundle, type Model } from "./pixiModel";
import type { Studio } from "./threePbr";
import { clamp, smooth, type Track } from "./world";

// Python has already checked every dependency and stripped its original URI.
// Give the loader only those bytes, including images extracted from GLB views.
async function parse(bundle: Bundle) {
  const doc = structuredClone(bundle.doc);
  doc.nodes?.forEach((node, i) => {
    node.name ||= "node_" + i;
  });
  const approved = new Set<string>();
  function resource(type: string, data: string) {
    const uri = "data:" + type + ";base64," + data;
    approved.add(uri);
    return uri;
  }
  doc.buffers = bundle.buffers.map((raw, i) => ({
    ...doc.buffers![i],
    uri: resource("application/octet-stream", raw),
  }));
  doc.images = bundle.images.map((raw) => {
    const type = raw.startsWith("/9j/")
      ? "image/jpeg"
      : raw.startsWith("UklG")
        ? "image/webp"
        : "image/png";
    return { uri: resource(type, raw), mimeType: type };
  });
  const manager = new T.LoadingManager();
  manager.setURLModifier((uri) => {
    if (!approved.has(uri)) throw Error("Unbound glTF resource");
    return uri;
  });
  let failed = false;
  manager.onError = () => {
    failed = true;
  };
  const result = await new GLTFLoader(manager).parseAsync(
    JSON.stringify(doc),
    "",
  );
  if (failed) throw Error("Could not decode approved glTF resource");
  return result;
}

export async function models(setup: Setup) {
  const sources = new Map<string, GLTF>();
  for (const [name, bundle] of Object.entries(setup.models ?? {}))
    sources.set(name, await parse(bundle));
  return sources;
}

function bind(root: T.Object3D, channel: Model["channels"][number]) {
  // GLTFLoader sanitizes Three.js names for animation paths, but preserves
  // the source glTF label on the node. Use the same label as model-info.
  const matches: T.Object3D[] = [];
  root.traverse((node) => {
    if (
      node.userData.name === channel.node &&
      (!channel.bone || node instanceof T.Bone)
    )
      matches.push(node);
  });
  if (matches.length !== 1)
    throw Error("Expected one glTF node named " + channel.node);
  const node = matches[0];
  if (channel.property === "weights") {
    const weights = [node, ...node.children].flatMap((child) =>
      child instanceof T.Mesh && child.morphTargetInfluences
        ? [child.morphTargetInfluences]
        : [],
    );
    if (
      !weights.length ||
      weights.some((w) => w.length !== channel.keys[0].value.length)
    )
      throw Error("Morph target count mismatch on " + channel.node);
    return (time: number) => {
      const values = sampleChannel(channel, time);
      for (const target of weights)
        values.forEach((v, i) => {
          target[i] = v;
        });
    };
  }
  const property = channel.property;
  return (time: number) => {
    const [x, y, z] = sampleChannel(channel, time);
    if (property === "rotation") {
      const radians = Math.PI / 180;
      node.rotation.set(x * radians, y * radians, z * radians);
    } else node[property].set(x, y, z);
  };
}

function playback(root: T.Object3D, source: GLTF, config: Model) {
  const mixer = new T.AnimationMixer(root);
  const actions = config.clips.map((c) => {
    const index = source.parser.json.animations.findIndex(
      (a: { name?: string }, i: number) => (a.name || "anim_" + i) === c.clip,
    );
    if (index < 0) throw Error("Missing glTF clip " + c.clip);
    return mixer.clipAction(source.animations[index]);
  });
  function apply(i: number, time: number, weight: number) {
    const clip = config.clips[i];
    const action = actions[i].reset();
    const elapsed = Math.min(clip.duration, Math.max(0, time - clip.start));
    const t = clip.offset + elapsed * clip.speed;
    const duration = action.getClip().duration;
    action.time = clip.loop && duration ? t % duration : Math.min(duration, t);
    action.paused = true;
    action.setEffectiveWeight(weight).play();
  }
  return (time: number) => {
    // Restore the bind pose before every seek, including visibility and shutter probes.
    mixer.stopAllAction();
    let i = config.clips.length - 1;
    while (i >= 0 && config.clips[i].start > time) i--;
    if (i < 0) return;
    const clip = config.clips[i];
    const u =
      i && clip.blend && config.clips[i - 1].clip !== clip.clip
        ? smooth(clamp((time - clip.start) / clip.blend))
        : 1;
    if (u < 1) apply(i - 1, time, 1 - u);
    apply(i, time, u);
    mixer.update(0);
  };
}

export function instance(
  track: Track,
  sources: Map<string, GLTF>,
  studio: Studio,
) {
  const config = track.model3d!;
  const source = sources.get(config.asset);
  if (!source) throw Error("Missing approved model " + config.asset);
  const index = config.scene
    ? source.parser.json.scenes.findIndex(
        (s: { name?: string }) => s.name === config.scene,
      )
    : (source.parser.json.scene ?? 0);
  if (!source.scenes[index]) throw Error("Missing glTF scene " + config.scene);
  const model = clone(source.scenes[index]);
  model.position.set(...config.offset);
  const [x, y, z] = config.rotation.map(T.MathUtils.degToRad);
  model.rotation.set(x, y, z);
  model.scale.setScalar(config.units);
  const { fill, pbr } = track.mesh[0];
  const copy = (material: T.Material) =>
    config.override_material
      ? studio.material(parseInt(fill.slice(1, 7), 16), pbr)
      : material.clone();
  model.traverse((child) => {
    if (
      child instanceof T.Mesh ||
      child instanceof T.Line ||
      child instanceof T.Points
    ) {
      child.material = Array.isArray(child.material)
        ? child.material.map(copy)
        : copy(child.material);
      child.castShadow = pbr?.cast_shadow ?? true;
      child.receiveShadow = pbr?.receive_shadow ?? true;
    }
  });
  const play = playback(model, source, config);
  const channels = config.channels.map((channel) => bind(model, channel));
  return {
    model,
    play(time: number) {
      play(time);
      for (const update of channels) update(time);
    },
  };
}
