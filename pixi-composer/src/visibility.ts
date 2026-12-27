/** Split crossing faces in reciprocal camera distance, which is affine on a projected plane. */
import type { Pair, Vertex } from "./world";

export type Face = {
  xy: Pair[];
  fill: string;
  light: number;
  width: number;
  alpha: number;
  order?: number;
};
export type Surface = Omit<Face, "xy" | "order"> & { points: Vertex[] };
type Fragment = {
  surface: Surface;
  vertices: Vertex[];
  plane?: Vertex;
  output: Face[];
};

function plane(vertices: Vertex[]) {
  const [x, y, q] = vertices[0];
  let best = 0,
    result: Vertex | undefined;
  for (let i = 2; i < vertices.length; i++) {
    const a = vertices[i - 1],
      b = vertices[i];
    const dx = a[0] - x,
      dy = a[1] - y,
      dq = a[2] - q;
    const ex = b[0] - x,
      ey = b[1] - y,
      eq = b[2] - q;
    const det = dx * ey - dy * ex;
    if (Math.abs(det) <= best) continue;
    best = Math.abs(det);
    const u = (dq * ey - dy * eq) / det,
      v = (dx * eq - dq * ex) / det;
    result = [u, v, q - u * x - v * y];
  }
  return result;
}

function partition(face: Fragment, divider: Vertex, groups: Fragment[][]) {
  const [a, b, c] = divider;
  if (face.plane?.every((n, i) => n === divider[i])) {
    groups[1].push(face);
    return;
  }
  const points = face.vertices;
  const gaps = points.map(([x, y, q]) => q - a * x - b * y - c);
  const sides = gaps.map((g) => (Math.abs(g) <= 1e-8 ? 0 : Math.sign(g)));
  const low = Math.min(...sides),
    high = Math.max(...sides);
  if (low >= 0 || high <= 0) {
    groups[1 + (low >= 0 ? high : low)].push(face);
    return;
  }
  const back: Vertex[] = [],
    front: Vertex[] = [];
  for (let i = 0; i < points.length; i++) {
    const prior = (i + points.length - 1) % points.length;
    if (sides[i] * sides[prior] < 0 && (face.plane || i)) {
      const t = gaps[prior] / (gaps[prior] - gaps[i]);
      const cross = points[prior].map(
        (x, j) => x + (points[i][j] - x) * t,
      ) as Vertex;
      back.push(cross);
      front.push(cross);
    }
    if (sides[i] <= 0) back.push(points[i]);
    if (sides[i] >= 0) front.push(points[i]);
  }
  groups[0].push({ ...face, vertices: back });
  groups[2].push({ ...face, vertices: front });
}

export function meanDepth(points: Vertex[]) {
  return points.reduce((sum, p) => sum + p[2], 0) / points.length;
}

function coordinates(points: Vertex[], precision: number): Pair[] {
  return points.map(([x, y]) => [
    Math.round(x * precision) / precision,
    Math.round(y * precision) / precision,
  ]);
}

export function projectFaces(
  layers: { surfaces: Surface[]; paths: Face[]; z: number }[],
  distance: number,
  volume: boolean,
) {
  const initial: Fragment[] = [];
  for (const { surfaces, paths } of layers.sort((a, b) => a.z - b.z)) {
    for (const surface of surfaces) {
      if (!volume) {
        const { points, ...style } = surface;
        paths.push({ ...style, xy: coordinates(points, 100) });
        continue;
      }
      const vertices = surface.points.map(
        ([x, y, z]): Vertex => [x, y, distance / (distance - z)],
      );
      if (surface.width) {
        for (let i = 1; i < vertices.length; i++)
          initial.push({
            surface,
            vertices: [vertices[i - 1], vertices[i]],
            output: paths,
          });
      } else {
        initial.push({
          surface,
          vertices,
          plane: plane(vertices),
          output: paths,
        });
      }
    }
  }
  let order = 0;
  const pending = [initial];
  while (pending.length) {
    const batch = pending.pop()!;
    if (!batch.length) continue;
    const planes = batch.filter((f) => f.plane);
    if (!planes.length) {
      batch.sort((a, b) => meanDepth(a.vertices) - meanDepth(b.vertices));
      for (const { surface, vertices, output } of batch) {
        const { fill, light, width, alpha } = surface;
        output.push({
          fill,
          light,
          width,
          alpha,
          xy: coordinates(vertices, 1000),
          order: order++,
        });
      }
      continue;
    }
    const divider = planes[Math.floor(planes.length / 2)].plane!;
    const groups: Fragment[][] = [[], [], []];
    for (const face of batch) partition(face, divider, groups);
    for (const face of groups[1]) face.plane = undefined;
    pending.push(groups[2], groups[1], groups[0]);
  }
}
