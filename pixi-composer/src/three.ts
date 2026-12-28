import * as T from "three";
import { register, type VolumePass } from "./pixi";
import { lens, orbit, type Camera } from "./camera";
import { batchesFor } from "./mesh";
import type { Setup } from "./output";
import { instance, models } from "./threeModel";
import { lighting, type Studio } from "./threePbr";
import type { Evaluation } from "./evaluation";
import type { Pair, Track, Vertex } from "./world";

function geometry(shape: NonNullable<Track["geometry3d"]>) {
  if (shape.kind === "lathe") {
    const points = shape.profile.map(
      ([radius, y]) => new T.Vector2(radius, -y),
    );
    return new T.LatheGeometry(points, 64);
  }
  const curve = new T.CatmullRomCurve3(
    shape.points.map(([x, y, z]) => new T.Vector3(x, -y, z)),
    shape.closed,
  );
  return new T.TubeGeometry(
    curve,
    Math.max(64, shape.points.length * 4),
    shape.radius,
    12,
    shape.closed,
  );
}

function solid(track: Track, node: T.Group, studio: Studio) {
  const shape = track.geometry3d;
  if (shape) {
    const { fill, alpha, pbr } = track.mesh[0];
    const material = studio.material(parseInt(fill.slice(1, 7), 16), pbr);
    material.opacity =
      alpha * (fill.length === 9 ? parseInt(fill.slice(7), 16) / 255 : 1);
    const mesh = new T.Mesh(geometry(shape), material);
    mesh.castShadow = pbr?.cast_shadow ?? false;
    mesh.receiveShadow = pbr?.receive_shadow ?? false;
    node.add(mesh);
    return;
  }
  for (const batch of batchesFor(track)) {
    const geo = new T.BufferGeometry();
    geo.setAttribute(
      "position",
      new T.Float32BufferAttribute(batch.positions, 3),
    );
    geo.setIndex(batch.indices);
    if (batch.pbr) {
      geo.setAttribute(
        "normal",
        new T.Float32BufferAttribute(batch.normals, 3),
      );
      geo.setAttribute("uv", new T.Float32BufferAttribute(batch.uvs, 2));
    }
    const material = studio.material(batch.color, batch.pbr);
    material.opacity = batch.alpha;
    const mesh = new T.Mesh(geo, material);
    mesh.castShadow = batch.pbr?.cast_shadow ?? false;
    mesh.receiveShadow = batch.pbr?.receive_shadow ?? false;
    node.add(mesh);
  }
}

function object(
  track: Track,
  scene: T.Scene,
  sources: Awaited<ReturnType<typeof models>>,
  studio: Studio,
) {
  const node = new T.Group();
  scene.add(node);
  const source = track.model3d && instance(track, sources, studio);
  if (source) node.add(source.model);
  else solid(track, node, studio);
  const surfaces: {
    material: T.Material;
    opacity: number;
    transparent: boolean;
  }[] = [];
  node.traverse((child) => {
    if (
      child instanceof T.Mesh ||
      child instanceof T.Line ||
      child instanceof T.Points
    ) {
      for (const material of [child.material].flat())
        surfaces.push({
          material,
          opacity: material.opacity,
          transparent: material.transparent,
        });
    }
  });
  function pose(frame: Evaluation, time: number, only?: string, omit?: string) {
    const state = frame.world.get(track.id)!.state;
    node.visible =
      state.opacity > 0 && (!only || only === track.id) && omit !== track.id;
    node.position.set(state.x, -state.y, state.depth);
    if (state.rotation) {
      const [x, y, z, w] = state.rotation;
      node.quaternion.set(-x, y, -z, w);
    } else node.rotation.set(0, 0, -T.MathUtils.degToRad(state.angle));
    node.scale.set(
      state.sx / track.size[0],
      state.sy / track.size[1],
      state.scale,
    );
    source?.play(time);
    for (const { material, opacity, transparent } of surfaces) {
      material.opacity = state.opacity * opacity;
      material.transparent = transparent || material.opacity < 1;
    }
  }
  return { track, node, origin: source?.model ?? node, pose };
}

function setCamera(camera: T.PerspectiveCamera, [w, h]: Pair, pose: Camera) {
  const view = orbit(pose, h);
  camera.rotation.set(view.pitch, view.yaw, view.roll, "YXZ");
  camera.position.set(0, 0, view.distance).applyQuaternion(camera.quaternion);
  camera.position.add(new T.Vector3(view.x, view.y, view.z));
  camera.fov = view.fov;
  camera.aspect = w / h;
  camera.near = view.near;
  camera.far = view.far;
  camera.updateProjectionMatrix();
  camera.updateMatrixWorld();
}

async function three(setup: Setup): Promise<VolumePass> {
  const spec = setup.timeline;
  if (!spec || !setup.volume)
    throw Error("Three.js needs a depth_range timeline");
  const [w, h] = setup.canvas;
  const renderer = new T.WebGLRenderer({
    alpha: true,
    antialias: true,
    preserveDrawingBuffer: true,
  });
  renderer.setPixelRatio(setup.supersample ?? 1);
  renderer.setSize(w, h, false);
  const scene = new T.Scene();
  const camera = new T.PerspectiveCamera();
  const studio = await lighting(setup, scene, renderer);
  const sources = await models(setup);
  const objects = spec.tracks
    .filter((t) => t.worldDepth != null)
    .map((track) => object(track, scene, sources, studio));
  const point = new T.Vector3();
  return {
    canvas: renderer.domElement,
    sync(frame, at, only, omit) {
      setCamera(camera, setup.canvas, frame.camera);
      const project = lens(frame.camera, setup.canvas);
      const time = at - spec.start;
      studio.sync(time);
      for (const item of objects) {
        item.pose(frame, time, only, omit);
        const { x, y, z } = item.node.position;
        const [u, v] = project(x, -y, z);
        point.copy(item.node.position).project(camera);
        if (
          !(
            Math.hypot(
              ((point.x + 1) * w) / 2 - u,
              ((1 - point.y) * h) / 2 - v,
            ) < 0.25
          )
        )
          throw Error(
            item.track.id + ": Three.js projection diverged at " + at + "s",
          );
      }
      renderer.render(scene, camera);
      if (renderer.getContext().isContextLost())
        throw Error("Three.js lost the WebGL context");
    },
    inspect(id, frame, at) {
      const item = objects.find((o) => o.track.id === id);
      if (!item) return;
      const time = at - spec.start;
      item.pose(frame, time);
      const p = item.origin.getWorldPosition(point);
      const world: Vertex = [p.x, -p.y, p.z];
      const [x, y, z] = lens(frame.camera, setup.canvas)(...world);
      const model = item.track.model3d;
      return {
        world,
        screen: [x, y],
        distance: frame.camera[5] - z,
        asset: model?.asset,
        clip: model?.clips.filter((c) => c.start <= time).at(-1)?.clip,
      };
    },
    dispose() {
      scene.traverse((child) => {
        if (
          child instanceof T.Mesh ||
          child instanceof T.Line ||
          child instanceof T.Points
        ) {
          child.geometry.dispose();
          for (const material of [child.material].flat()) material.dispose();
        }
        if (child instanceof T.SkinnedMesh) child.skeleton.dispose();
        if (child instanceof T.Light) child.dispose();
      });
      studio.dispose();
      renderer.dispose();
      renderer.forceContextLoss();
    },
  };
}

register(three);
