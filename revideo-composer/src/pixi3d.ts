import {
  Container3D,
  FlatMaterial,
  Geometry3D,
  Mesh3D,
  Quaternion,
  Vector3,
  View3D,
} from "@pixi/3d";
import type { Studio, Surface } from "./pixiPbr";
import { cable, lens } from "./camera";
import type { Evaluation } from "./evaluation";
import { instance, attachment, type Sources } from "./pixiModel";
import { animateShader, optics, spray } from "./pixiFx";
import type { Pair, Track, Vertex, Timeline } from "./world";

const radians = Math.PI / 180;

// Decorative plates often sit flush with a larger face of the same solid.
// Bias only later coplanar faces, in authoring order, to avoid depth flicker.
type Plate = { min: number[]; max: number[]; order: number };
function separate(vertices: Vertex[], planes: Map<string, Plate[]>): Vertex[] {
  if (vertices.length < 3) return vertices;
  const [a, b, c] = vertices;
  const u = b.map((v, i) => v - a[i]),
    v = c.map((v, i) => v - a[i]);
  const n = [
    u[2] * v[1] - u[1] * v[2],
    u[0] * v[2] - u[2] * v[0],
    u[1] * v[0] - u[0] * v[1],
  ];
  const length = Math.hypot(...n);
  if (!length) return vertices;
  const normal = n.map((k) => -k / length);
  const plane = [...normal, normal.reduce((s, k, i) => s + k * a[i], 0)]
    .map((k) => Math.round(k * 1e5))
    .join(",");
  const min = a.map((_, i) => Math.min(...vertices.map((v) => v[i])));
  const max = a.map((_, i) => Math.max(...vertices.map((v) => v[i])));
  const plates = planes.get(plane) ?? [];
  let order = 0;
  for (const p of plates) {
    if (min.every((lo, i) => lo <= p.max[i] && max[i] >= p.min[i]))
      order = Math.max(order, p.order + 1);
  }
  plates.push({ min, max, order });
  planes.set(plane, plates);
  return order
    ? vertices.map(
        (p) => p.map((x, i) => x + normal[i] * order * 0.02) as Vertex,
      )
    : vertices;
}

// The art director supplies baked face lighting. Preserve it across engines,
// while letting the hardware depth buffer resolve visibility per fragment.
function solid(
  track: Track,
  parent: Container3D,
  studio: Studio,
  sources: Sources,
  spec: Timeline,
) {
  const node = parent.addChild(new Container3D());
  const model = track.model3d
    ? instance(node, track, sources, studio, spec)
    : null;
  const planes = new Map<string, Plate[]>();
  const batches = new Map<
    string,
    {
      color: number;
      alpha: number;
      positions: number[];
      indices: number[];
      pbr?: Surface;
      normals: number[];
      uvs: number[];
    }
  >();
  for (const { vertices, fill, alpha, light, pbr, normals, uv } of model
    ? []
    : track.mesh) {
    const color = [1, 3, 5].reduce(
      (rgb, i) =>
        rgb * 256 +
        Math.min(
          255,
          Math.round(parseInt(fill.slice(i, i + 2), 16) * (pbr ? 1 : light)),
        ),
      0,
    );
    const opacity =
      alpha * (fill.length === 9 ? parseInt(fill.slice(7), 16) / 255 : 1);
    const key = color + "/" + opacity + (pbr ? JSON.stringify(pbr) : "");
    if (!batches.has(key))
      batches.set(key, {
        color,
        alpha: opacity,
        positions: [],
        indices: [],
        pbr,
        normals: [],
        uvs: [],
      });
    const batch = batches.get(key)!;
    if (pbr) {
      batch.normals.push(...normals!.flat());
      batch.uvs.push(...uv!.flat());
    }
    const { positions, indices } = batch;
    const base = positions.length / 3;
    for (const [x, y, z] of separate(vertices, planes))
      positions.push(x, -y, z);
    // Inverting screen Y reverses winding. Compiler faces are convex.
    for (let i = 2; i < vertices.length; i++)
      indices.push(base, base + i, base + i - 1);
  }
  const meshes = Array.from(
    batches.values(),
    ({ color, alpha, positions, indices, pbr, normals, uvs }) => {
      if (track.cable) {
        // 33 uniform samples plus three grip samples. Collapse unused quads.
        for (let i = 0; i < 35; i++) {
          const k = i * 2;
          indices.push(k, k + 1, k + 2, k + 1, k + 3, k + 2);
        }
      }
      const geometry = new Geometry3D({
        positions: track.cable
          ? new Float32Array(36 * 6)
          : new Float32Array(positions),
        ...(pbr && {
          normals: new Float32Array(normals),
          uvs: new Float32Array(uvs),
        }),
        indices: new Uint32Array(indices),
        dynamic: !!track.cable,
        interleave: false,
      });
      const material = pbr
        ? studio!.material(color, pbr)
        : new FlatMaterial({
            baseColor: color,
            doubleSided: !!track.cable,
          });
      node.addChild(
        new Mesh3D({
          geometry,
          material,
          castShadow: pbr?.cast_shadow ?? false,
          receiveShadow: pbr?.receive_shadow ?? false,
        }),
      );
      return { geometry, material, alpha, program: pbr?.shader };
    },
  );
  function pose(frame: Evaluation, at: number, only?: string, omit?: string) {
    const s = frame.world.get(track.id)!.state;
    node.visible =
      s.opacity > 0 && (!only || track.id === only) && omit !== track.id;
    if (!node.visible && !model && !track.socket3d) return;
    model?.pose(at, s.opacity);
    for (const { material, alpha, program } of meshes) {
      if (program) animateShader(material, program, at, spec);
      material.alpha = alpha * s.opacity;
      material.alphaMode = material.alpha < 1 ? "blend" : "opaque";
    }
    if (track.cable) {
      const points = cable(track, frame.world, at, (x, y, z) => [x, -y, z]);
      const geo = meshes[0].geometry,
        r = track.cable.width / 2;
      const data = geo.positions;
      for (let i = 0; i < 36; i++) {
        const [x, y, z] = points[Math.min(i, points.length - 1)];
        data.set([x, y - r, z, x, y + r, z], i * 6);
      }
      geo.getBuffer("aPosition").update();
    } else {
      node.position.set(s.x, -s.y, s.depth);
      if (s.rotation) {
        const [x, y, z, w] = s.rotation;
        node.quaternion = { x: -x, y, z: -z, w };
      } else node.rotation = { x: 0, y: 0, z: -s.angle * radians };
      node.scale.set(s.sx / track.size[0], s.sy / track.size[1], s.scale);
    }
  }
  return { pose, node, model: model?.model };
}

export function volume(
  canvas: Pair,
  tracks: Track[],
  studio: Studio,
  sources: Sources,
  spec: Timeline,
) {
  const [width, height] = canvas;
  const view = new View3D({
    width,
    height,
    anchor: 0,
    autoResize: false,
    background: null,
    cull: "off",
    resolution: "inherit",
  });
  const lights = studio?.configure(view);
  const focus = optics(view, spec);
  const sprays = tracks.flatMap((track) =>
    track.moves
      .filter((m) => m.gpu_particles)
      .map((m) => spray(view, spec, track, m)),
  );
  const origin = view.root;
  const update = tracks.map((track) =>
    solid(track, origin, studio, sources, spec),
  );
  const attachments = tracks.flatMap((track, i) => {
    const grip = track.socket3d;
    if (!grip) return [];
    const source = update[tracks.findIndex((t) => t.id === grip.target)]?.model;
    if (!source) throw Error("Missing socket model " + grip.target);
    return [attachment(grip, source, update[i].node)];
  });
  const index = new Map(tracks.map((track, i) => [track.id, i]));
  function point(name: string): Vertex | undefined {
    const i = index.get(name);
    if (i === undefined) return;
    const { model, node } = update[i];
    if (!model && !tracks[i].socket3d) return;
    const p = (model ?? node).getGlobalPosition();
    return [p.x, -p.y, p.z];
  }
  function pose(frame: Evaluation, at: number, only?: string, omit?: string) {
    for (const move of update) move.pose(frame, at, only, omit);
    for (const attach of attachments) attach(at - spec.start);
    return focus(frame, at, point);
  }
  const orientation = new Quaternion(),
    axis = new Quaternion(),
    eye = new Vector3();
  const { camera } = view;
  function sync(frame: Evaluation, at: number, only?: string, omit?: string) {
    const [x, y, zoom, r, p, d, a, z] = frame.camera;
    // Invert the shared view transform on the camera so that lights and
    // the radiance map stay fixed in world space during an orbit.
    orientation
      .setFromAxisAngle({ x: 0, y: 1, z: 0 }, a * radians)
      .multiply(axis.setFromAxisAngle({ x: 1, y: 0, z: 0 }, -p * radians))
      .multiply(axis.setFromAxisAngle({ x: 0, y: 0, z: 1 }, -r * radians));
    eye.set(0, 0, d).applyQuaternion(orientation);
    camera.quaternion = orientation;
    camera.position.set(x + eye.x, -y + eye.y, z + eye.z);
    camera.fov = (2 * Math.atan(height / (2 * d * zoom))) / radians;
    camera.near = d * 0.025;
    camera.far = d * 1000;
    lights?.(at - spec.start);
    pose(frame, at, only, omit);
    for (const fx of sprays) fx.sync(frame, at, !!only);
    // Detect changes in Pixi's projection convention before exporting a drifting shot.
    const project = lens(frame.camera, canvas);
    for (const t of tracks) {
      if (t.cable) continue;
      const s = frame.world.get(t.id)!.state;
      const actual = view.worldToScreen(
        origin.toGlobal({ x: s.x, y: -s.y, z: s.depth }),
      );
      const [u, v] = project(s.x, s.y, s.depth);
      if (!actual || !(Math.hypot(actual.x - u, actual.y - v) < 0.25))
        throw Error(
          t.id +
            ": Pixi 3D projection diverged at " +
            at +
            "s (" +
            actual?.x +
            "," +
            actual?.y +
            " vs " +
            u +
            "," +
            v +
            ")",
        );
    }
  }
  return {
    view,
    sync,
    inspect(id: string, frame: Evaluation, at: number) {
      const i = index.get(id);
      if (i === undefined || (!tracks[i].model3d && !tracks[i].socket3d))
        return;
      // Shutter samples can end on a different subframe. Report the nominal pose.
      const focusDistance = pose(frame, at);
      const world = point(id)!;
      const [x, y, z] = lens(frame.camera, canvas)(...world);
      const model = tracks[i].model3d;
      const socket = tracks[i].socket3d;
      const time = at - spec.start;
      const playing = model?.clips.filter((clip) => clip.start <= time).at(-1);
      return {
        world,
        screen: [x, y],
        distance: frame.camera[5] - z,
        focusDistance,
        asset: model?.asset,
        clip: playing?.clip,
        socket:
          socket && time >= socket.start && time <= socket.end
            ? { target: socket.target, node: socket.node }
            : undefined,
      };
    },
    dispose() {
      for (const fx of sprays) fx.dispose();
    },
  };
}
