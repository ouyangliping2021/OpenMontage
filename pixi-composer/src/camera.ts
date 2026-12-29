import {
  anchor,
  clamp,
  rotate,
  rotate3,
  smooth,
  worldAt,
  type Pair,
  type Shot,
  type State,
  type Timeline,
  type Track,
  type Vertex,
  type World,
} from "./world";
import { meanDepth, projectFaces, type Face, type Surface } from "./visibility";

export type Camera = [
  number,
  number,
  number,
  number,
  number,
  number,
  number,
  number,
];
export type Pose = {
  box: number[];
  angle: number;
  opacity: number;
  pivot: Pair;
  reveal: number;
  z: number;
  paths?: Face[];
  quad?: Vertex[];
};
const radians = Math.PI / 180;
// Both native renderers orbit in Y-up space, in yaw/pitch/roll order.
export function orbit(
  [x, y, zoom, roll, pitch, distance, yaw, aim]: Camera,
  height: number,
) {
  return {
    x,
    y: -y,
    z: aim,
    yaw: yaw * radians,
    pitch: -pitch * radians,
    roll: -roll * radians,
    distance,
    fov: (2 * Math.atan(height / (2 * distance * zoom))) / radians,
    near: distance * 0.025,
    far: distance * 1000,
  };
}

export function lens(
  [cx, cy, zoom, roll, pitch, distance, yaw, aim]: Camera,
  [w, h]: Pair,
) {
  const ca = Math.cos(yaw * radians),
    sa = Math.sin(yaw * radians);
  const cr = Math.cos(-roll * radians),
    sr = Math.sin(-roll * radians);
  const cp = Math.cos(pitch * radians),
    sp = Math.sin(pitch * radians);
  return (x: number, y: number, z: number): Vertex => {
    const dx = x - cx,
      dy = y - cy,
      dz = z - aim;
    const horizontal = ca * dx - sa * dz,
      axial = sa * dx + ca * dz;
    const vertical = cp * dy + sp * axial,
      depth = cp * axial - sp * dy;
    if (depth >= 0.97 * distance)
      throw Error("Geometry crosses camera near plane");
    const scale = (zoom * distance) / (distance - depth);
    return [
      w / 2 + scale * (cr * horizontal - sr * vertical),
      h / 2 + scale * (sr * horizontal + cr * vertical),
      depth,
    ];
  };
}

export function cable(
  track: Track,
  world: World,
  at: number,
  project: ReturnType<typeof lens>,
) {
  const spec = track.cable!;
  const load = world.get(spec.load)!;
  const left = world.get(spec.left)!.state,
    right = world.get(spec.right)!.state;
  const span = right.x - left.x;
  if (span <= 0) throw Error("Inverted cable span");
  const f = (load.state.x - left.x) / span,
    radius = spec.grip / span;
  const attached = at >= load.track.catch!.at;
  const times = new Set(Array.from({ length: 33 }, (_, i) => i / 32));
  if (attached) {
    if (f <= Math.max(0.01, radius) || f >= Math.min(0.99, 1 - radius))
      throw Error("Cable load outside supports");
    for (const t of [f - radius, f, f + radius]) times.add(t);
  }
  const y = (t: number) =>
    left.y + (right.y - left.y) * t + 4 * spec.sag * t * (1 - t);
  const z = (t: number) => left.depth + (right.depth - left.depth) * t;
  return [...times]
    .sort((a, b) => a - b)
    .map((t) => {
      const deflection = attached
        ? Math.min(1, t / (f - radius), (1 - t) / (1 - f - radius))
        : 0;
      return project(
        left.x + t * span,
        y(t) + (load.state.y - y(f)) * deflection,
        z(t) + (load.state.depth - z(f)) * deflection + spec.offset_z,
      );
    });
}

const corners: Pair[] = [
  [0, 0],
  [1, 0],
  [0, 1],
  [1, 1],
];
function solid(
  track: Track,
  state: State,
  world: World,
  at: number,
  project: ReturnType<typeof lens>,
) {
  const [w, h] = track.size;
  const [u, v] = track.pivot;
  const c = Math.cos(state.angle * radians),
    s = Math.sin(state.angle * radians);
  const local = ([x, y, z]: Vertex) => {
    const dx = (x * state.sx) / w,
      dy = (y * state.sy) / h;
    if (state.rotation) {
      const [rx, ry, rz] = rotate3(state.rotation, dx, dy, z * state.scale);
      return project(state.x + rx, state.y + ry, state.depth + rz);
    }
    return project(
      state.x + dx * c - dy * s,
      state.y + dx * s + dy * c,
      state.depth + z * state.scale,
    );
  };
  const quad = corners.map(([a, b]) => local([(a - u) * w, (b - v) * h, 0]));
  let x0 = Infinity,
    y0 = Infinity,
    x1 = -Infinity,
    y1 = -Infinity;
  const surfaces: Surface[] = [];
  for (const part of track.mesh) {
    const points = track.cable
      ? cable(track, world, at, project)
      : part.vertices.map(local);
    if (!track.cable) {
      const area = points.reduce((sum, p, i) => {
        const q = points[(i + 1) % points.length];
        return sum + (p[0] * q[1] - p[1] * q[0]);
      }, 0);
      if (area <= 0.001) continue;
    }
    for (const [x, y] of points) {
      x0 = Math.min(x0, x);
      y0 = Math.min(y0, y);
      x1 = Math.max(x1, x);
      y1 = Math.max(y1, y);
    }
    surfaces.push({
      points,
      fill: part.fill,
      light: part.light,
      alpha: part.alpha,
      width: track.cable?.width ?? 0,
    });
  }
  if (!surfaces.length)
    throw Error(track.id + ": no visible geometry at " + at);
  surfaces.sort((a, b) => meanDepth(a.points) - meanDepth(b.points));
  return {
    surfaces,
    quad,
    box: [x0, y0, Math.max(0.01, x1 - x0), Math.max(0.01, y1 - y0)],
  };
}

function protect(
  view: Camera,
  shot: Shot,
  world: World,
  at: number,
  spec: Timeline,
  canvas: Pair,
): Camera {
  if (!shot.keep.length) return view;
  const safe = canvas.map((n) => n * (0.5 - spec.margin));
  const [x, y, , roll] = view;
  const lower = [Infinity, Infinity],
    upper = [-Infinity, -Infinity];
  const subjects = shot.keep.map((id) => world.get(id)!);
  for (const { track, state } of subjects) {
    if (state.opacity <= 0)
      throw Error(track.id + ": invisible camera subject at " + at);
    for (const uv of corners) {
      const point = rotate(...anchor(state, uv), -roll);
      for (let i = 0; i < 2; i++) {
        lower[i] = Math.min(lower[i], point[i]);
        upper[i] = Math.max(upper[i], point[i]);
      }
    }
  }
  let zoom = view[2];
  for (let i = 0; i < 2; i++)
    if (upper[i] > lower[i])
      zoom = Math.min(zoom, (2 * safe[i]) / (upper[i] - lower[i]));
  const center = rotate(x, y, -roll).map((n, i) =>
    Math.max(upper[i] - safe[i] / zoom, Math.min(n, lower[i] + safe[i] / zoom)),
  );
  const corrected: Camera = [...view];
  [corrected[0], corrected[1]] = rotate(center[0], center[1], roll);
  corrected[2] = 1;
  const project = lens(corrected, canvas);
  for (const { track, state } of subjects) {
    if (track.worldDepth == null) continue;
    const { box } = solid(track, state, world, at, project);
    for (let i = 0; i < 2; i++) {
      const radius = Math.max(
        Math.abs(box[i] - canvas[i] / 2),
        Math.abs(box[i] + box[i + 2] - canvas[i] / 2),
      );
      if (radius) zoom = Math.min(zoom, safe[i] / radius);
    }
  }
  corrected[2] = zoom;
  return corrected;
}

export function shotProgress(shot: Shot, at: number) {
  const u = clamp((at - shot.at) / (shot.until - shot.at - (shot.hold ?? 0)));
  if (shot.zoom_ease === "in") return u * u;
  if (shot.zoom_ease === "out") return u * (2 - u);
  if (shot.zoom_ease === "linear") return u;
  return smooth(u);
}

function aim(
  shot: Shot,
  world: World,
  at: number,
  spec: Timeline,
  [w, h]: Pair,
): Camera {
  if (shot.hold && at > shot.until - shot.hold) {
    at = shot.until - shot.hold;
    world = worldAt(spec, at);
  }
  let x,
    y,
    depth = shot.aim_depth ?? 0;
  if (shot.target) {
    const follow = Math.min(
      spec.end,
      Math.max(spec.start, at + shot.look_ahead - shot.lag),
    );
    const { track, state } = (
      follow === at ? world : worldAt(spec, follow)
    ).get(shot.target)!;
    if (track.worldDepth != null) {
      x = state.x;
      y = state.y;
      if (spec.depthRange) {
        depth = state.depth;
        if (shot.eye_offset) {
          const [dx, dy, dz] = shot.eye_offset;
          const pitch = shot.pitch * radians;
          const yaw = (shot.yaw ?? 0) * radians;
          const reach = shot.distance * Math.cos(pitch);
          x += dx - reach * Math.sin(yaw);
          y += dy + shot.distance * Math.sin(pitch);
          depth += dz - reach * Math.cos(yaw);
        }
      } else y += track.worldDepth * Math.tan(shot.pitch * radians);
    } else {
      if (!track.depth) throw Error("Cannot track a fixed backdrop");
      x = w / 2 + (state.x - w / 2) / track.depth;
      y = h / 2 + (state.y - h / 2) / track.depth;
    }
  } else [x, y] = shot.center;
  const age = at - shot.at,
    shake = shot.shake * Math.exp(-5 * age);
  const progress = shotProgress(shot, at);
  const zoom = shot.zoom + ((shot.end_zoom ?? shot.zoom) - shot.zoom) * progress;
  if (shot.end_center) {
    x += (shot.end_center[0] - x) * progress;
    y += (shot.end_center[1] - y) * progress;
  }
  return [
    x + shot.offset[0] + shake * Math.sin(85 * age),
    y + shot.offset[1] + shake * Math.sin(63 * age),
    zoom,
    shot.angle,
    shot.pitch,
    shot.distance,
    shot.yaw ?? 0,
    depth,
  ];
}

export function cameraTrack(spec: Timeline, canvas: Pair) {
  const shot = spec.shot!;
  const previous = spec.previous;
  let start: Camera | undefined;
  if (previous && shot.blend) {
    const world = worldAt(spec, shot.at);
    start = protect(
      aim(previous, world, shot.at, spec, canvas),
      previous,
      world,
      shot.at,
      spec,
      canvas,
    );
  }
  return (world: World, at: number) => {
    let view = aim(shot, world, at, spec, canvas);
    if (start && at < shot.at + shot.blend) {
      const t = smooth((at - shot.at) / shot.blend);
      view = start.map((a, i) => a + (view[i] - a) * t) as Camera;
    }
    return protect(view, shot, world, at, spec, canvas);
  };
}

export function projectWorld(
  spec: Timeline,
  world: World,
  view: Camera,
  at: number,
  canvas: Pair,
  vectorFaces = true,
) {
  const [w, h] = canvas,
    [cx, cy, zoom, roll] = view;
  const project = lens(view, canvas);
  const poses: Record<string, Pose> = Object.create(null);
  const layers: { surfaces: Surface[]; paths: Face[]; z: number }[] = [];
  for (const [id, { track, state }] of world) {
    const { opacity, pivot } = state;
    const { z } = track;
    if (track.worldDepth != null) {
      const { surfaces, quad, box } = solid(track, state, world, at, project);
      const paths: Face[] = [];
      layers.push({ surfaces, paths, z });
      poses[id] = { paths, quad, box, pivot, opacity, z, reveal: 1, angle: 0 };
      if (
        spec.shot?.keep.includes(id) &&
        canvas.some(
          (n, i) =>
            Math.min(box[i], n - box[i] - box[i + 2]) / n < spec.margin - 1e-6,
        )
      )
        throw Error(id + ": protected geometry cropped at " + at);
      continue;
    }
    const depth = track.screen ? 0 : track.depth;
    const magnification = track.screen ? 1 : zoom;
    const rotation = track.screen ? 0 : roll;
    const [x, y] = rotate(
      state.x - w / 2 - (cx - w / 2) * depth,
      state.y - h / 2 - (cy - h / 2) * depth,
      -rotation,
    );
    const a = state.sx * magnification,
      b = state.sy * magnification;
    poses[id] = {
      box: [
        w / 2 + x * magnification - a * pivot[0],
        h / 2 + y * magnification - b * pivot[1],
        a,
        b,
      ],
      angle: state.angle - rotation,
      pivot,
      opacity,
      z,
      reveal: state.reveal,
    };
  }
  if (vectorFaces) projectFaces(layers, view[5], !!spec.depthRange);
  if (spec.cover) {
    const {
      box: [x, y, a, b],
      pivot: [u, v],
      opacity,
      angle,
    } = poses[spec.cover];
    for (const [i, j] of corners) {
      const [dx, dy] = rotate(i * w - x - u * a, j * h - y - v * b, -angle);
      if (
        opacity < 1 ||
        Math.min(dx + u * a, dy + v * b, (1 - u) * a - dx, (1 - v) * b - dy) <
          -1e-6
      )
        throw Error("Camera exposes backdrop edge at " + at);
    }
  }
  return poses;
}
