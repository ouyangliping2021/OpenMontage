import {
  Container3D,
  FlatMaterial,
  Geometry3D,
  Mesh3D,
  View3D,
} from "@pixi/3d";
import { cable, lens } from "./camera";
import type { Evaluation } from "./evaluation";
import type { Pair, Track, Vertex } from "./world";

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
function solid(track: Track, parent: Container3D) {
  const node = parent.addChild(new Container3D());
  const planes = new Map<string, Plate[]>();
  const batches = new Map<
    string,
    { color: number; alpha: number; positions: number[]; indices: number[] }
  >();
  for (const { vertices, fill, alpha, light } of track.mesh) {
    const color = [1, 3, 5].reduce(
      (rgb, i) =>
        rgb * 256 +
        Math.min(255, Math.round(parseInt(fill.slice(i, i + 2), 16) * light)),
      0,
    );
    const opacity =
      alpha * (fill.length === 9 ? parseInt(fill.slice(7), 16) / 255 : 1);
    const key = color + "/" + opacity;
    if (!batches.has(key))
      batches.set(key, { color, alpha: opacity, positions: [], indices: [] });
    const { positions, indices } = batches.get(key)!;
    const base = positions.length / 3;
    for (const [x, y, z] of separate(vertices, planes))
      positions.push(x, -y, z);
    // Inverting screen Y reverses winding. Compiler faces are convex.
    for (let i = 2; i < vertices.length; i++)
      indices.push(base, base + i, base + i - 1);
  }
  const meshes = Array.from(
    batches.values(),
    ({ color, alpha, positions, indices }) => {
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
        indices: new Uint32Array(indices),
        dynamic: !!track.cable,
        interleave: false,
      });
      const material = new FlatMaterial({
        baseColor: color,
        doubleSided: !!track.cable,
      });
      node.addChild(new Mesh3D({ geometry, material }));
      return { geometry, material, alpha };
    },
  );
  return (frame: Evaluation, at: number, only?: string, omit?: string) => {
    const s = frame.world.get(track.id)!.state;
    node.visible =
      s.opacity > 0 && (!only || track.id === only) && omit !== track.id;
    if (!node.visible) return;
    for (const { material, alpha } of meshes) {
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
      node.rotation.z = -s.angle * radians;
      node.scale.set(s.sx / track.size[0], s.sy / track.size[1], s.scale);
    }
  };
}

export function volume(canvas: Pair, tracks: Track[]) {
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
  const roll = view.root.addChild(new Container3D());
  const pitch = roll.addChild(new Container3D());
  const yaw = pitch.addChild(new Container3D());
  const origin = yaw.addChild(new Container3D());
  const update = tracks.map((track) => solid(track, origin));
  const { camera } = view;
  function sync(frame: Evaluation, at: number, only?: string, omit?: string) {
    const [x, y, zoom, r, p, d, a, z] = frame.camera;
    origin.position.set(-x, y, -z);
    yaw.rotation.y = -a * radians;
    pitch.rotation.x = p * radians;
    roll.rotation.z = r * radians;
    camera.position.set(0, 0, d);
    camera.fov = (2 * Math.atan(height / (2 * d * zoom))) / radians;
    camera.near = d * 0.025;
    camera.far = d * 1000;
    for (const move of update) move(frame, at, only, omit);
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
  return { view, sync };
}
