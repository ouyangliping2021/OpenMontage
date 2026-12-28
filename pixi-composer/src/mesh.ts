import type { Track, Vertex } from "./world";
import type { Surface } from "./pixiPbr";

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
export function batchesFor(track: Track) {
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
  for (const { vertices, fill, alpha, light, pbr, normals, uv } of track.mesh) {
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
  return batches.values();
}
