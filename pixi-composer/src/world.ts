/** Seekable world motion in compiler order. Displacements are evaluated from the sealed boundary data. */
export type Pair = [number, number];
import type { Drawing } from "./drawing";
import type { Emitter } from "./emitter";
export type Move = {
  gpu_particles?: import("./pixiFx").Spray;
  drawing?: Drawing[];
  emitter?: Emitter;
  bezier?: number[];
  window?: Pair;
  damping?: number;
  overshoot?: number;
  from: number;
  to: number;
  delta: Pair;
  depth_delta?: number;
  via?: Pair;
  turn: number;
  stride: number;
  foot?: string;
  hop: number;
  squash: number;
  scale: number;
  fade: number;
  reveal: boolean;
  behavior: string;
  ease: string;
};
export type Track = {
  screen?: boolean;
  geometry3d?:
    | { kind: "tube"; points: Vertex[]; radius: number; closed: boolean }
    | { kind: "lathe"; profile: Pair[] };
  socket3d?: import("./pixiModel").Socket;
  model3d?: import("./pixiModel").Model;
  baked?: { start: number; hz: number; values: number[][] };
  matte?: string;
  invert_matte?: boolean;
  clip?: string;
  reactive?: {
    gain: number;
    channel: "scale" | "opacity";
    offset: number;
    envelope: number[];
  };
  id: string;
  origin: Pair;
  pivot: Pair;
  size: Pair;
  depth: number;
  angle: number;
  z: number;
  opacity: number;
  parent?: string;
  upright: boolean;
  moves: Move[];
  worldDepth?: number | null;
  mesh: {
    vertices: Vertex[];
    fill: string;
    light: number;
    alpha: number;
    pbr?: import("./pixiPbr").Surface;
    uv?: Pair[];
    normals?: Vertex[];
  }[];
  released?: State & { at: number; dx: number; dy: number };
  dynamics?: Dynamics;
  dynamic?: boolean;
  sway?: {
    period: number;
    phase: number;
    drift: number;
    rise: number;
    roll: number;
  };
  pin?: { target: string; anchor: Pair; radius: number };
  arm?: {
    target: string;
    lower: string;
    lengths: Pair;
    bend: "left" | "right";
  };
  ground?: number;
  supports?: Record<string, Pair>;
  look_at?: string;
  limits?: Pair;
  suspension?: {
    support: string;
    drop: number;
    frequency: number;
    damping: number;
  };
  catch?: { at: number; depth_offset?: number; offset: Pair; velocity: Pair };
  cable?: {
    left: string;
    right: string;
    load: string;
    sag: number;
    offset_z: number;
    grip: number;
    width: number;
  };
  response?: {
    source: string;
    signal: "exhaust" | "speed" | "proximity";
    decay: number;
    flutter: number;
    full: number;
  };
  attachment?: {
    driver: string;
    anchor: Pair;
    driver_anchor: Pair;
    at: number;
  };
};
export type Vertex = [number, number, number];
type Dynamics = {
  at: number;
  touchdown: number | null;
  segments: {
    at: number;
    offset: Pair;
    velocity: Pair;
    acceleration: Pair;
    drive: Pair;
  }[];
};
export type Shot = {
  renderer?: "pixijs" | "threejs";
  dof?: import("./pixiFx").Dof;
  ssao?: import("./pixiFx").Occlusion;
  transition?: import("./composite").Transition;
  at: number;
  until: number;
  pitch: number;
  yaw: number;
  zoom: number;
  end_zoom?: number;
  end_center?: Pair;
  zoom_ease?: "smooth" | "linear" | "in" | "out";
  hold?: number;
  eye_offset?: Vertex;
  angle: number;
  distance: number;
  aim_depth: number;
  target?: string;
  center: Pair;
  offset: Pair;
  look_ahead: number;
  lag: number;
  blend: number;
  shake: number;
  keep: string[];
  focus_blur?: Record<string, Pair>;
};
export type Timeline = {
  start: number;
  end: number;
  shot?: Shot;
  previous?: Shot;
  cover?: string;
  locks?: { body: string; points: [string, number][] }[];
  depthRange?: Pair;
  margin: number;
  first: number;
  last: number;
  fps: number;
  still: boolean;
  ease: string;
  damping: number;
  overshoot: number;
  tracks: Track[];
};
export type State = {
  rotation?: [number, number, number, number];
  depth: number;
  pivot: Pair;
  x: number;
  y: number;
  angle: number;
  scale: number;
  sx: number;
  sy: number;
  opacity: number;
  reveal: number;
};
export const clamp = (x: number) => Math.max(0, Math.min(1, x));
export const smooth = (x: number) => x * x * (3 - 2 * x);

export function moveTime(at: number, m: Move) {
  const t = clamp((at - m.from) / (m.to - m.from));
  return m.window ? clamp((t - m.window[0]) / (m.window[1] - m.window[0])) : t;
}
export function ease(t: number, kind: string, style: Timeline, m: Move) {
  if (t === 0 || t === 1) return t;
  const damping = m.damping ?? style.damping,
    overshoot = m.overshoot ?? style.overshoot;
  if (kind === "cubic_bezier") {
    const [x1, y1, x2, y2] = m.bezier!;
    const cubic = (u: number, a: number, b: number) =>
      u * (3 * (1 - u) ** 2 * a + 3 * u * (1 - u) * b + u * u);
    let lo = 0,
      hi = 1;
    for (let i = 0; i < 40; i++) {
      const mid = (lo + hi) / 2;
      if (cubic(mid, x1, x2) < t) lo = mid;
      else hi = mid;
    }
    return cubic((lo + hi) / 2, y1, y2);
  }
  if (kind.includes("_")) {
    const family = kind.split("_")[0];
    const base = (x: number) =>
      family === "quint"
        ? x ** 5
        : family === "expo"
          ? (2 ** (10 * x) - 1) / 1023
          : 1 - Math.sqrt(Math.max(0, 1 - x * x));
    if (kind.endsWith("_in_out"))
      return t < 0.5 ? base(2 * t) / 2 : 1 - base(2 - 2 * t) / 2;
    return kind.endsWith("_in") ? base(t) : 1 - base(1 - t);
  }
  switch (kind) {
    case "spring":
      return (
        (1 - Math.exp(-damping * t) * Math.cos(4 * Math.PI * t)) /
        -Math.expm1(-damping)
      );
    case "back":
      return 1 + (overshoot + 1) * (t - 1) ** 3 + overshoot * (t - 1) ** 2;
    case "smooth":
      return smooth(t);
    case "linear":
      return t;
    case "in":
    case "gravity":
      return t * t;
    case "out":
      return t * (2 - t);
    default:
      throw Error("Unknown easing " + kind);
  }
}

export function rotate(x: number, y: number, degrees: number): Pair {
  const a = (degrees * Math.PI) / 180;
  return [x * Math.cos(a) - y * Math.sin(a), x * Math.sin(a) + y * Math.cos(a)];
}

function motion(
  track: Track,
  at: number,
  style: Timeline,
  world: World,
): State {
  let x = 0,
    y = 0,
    depth = track.worldDepth ?? 0;
  let { angle, opacity } = track;
  let scale = 1,
    stretch = 1,
    reveal = 1,
    hasReveal = false;
  for (const m of track.moves) {
    const t = moveTime(at, m);
    let u = ease(t, m.ease || style.ease, style, m);
    const progress = m.ease ? clamp(u) : t;
    depth += u * (m.depth_delta ?? 0);
    const phase = t * (m.stride || 1);
    let wave = t > 0 && t < 1 ? Math.abs(Math.sin(Math.PI * phase)) : 0;
    if (m.foot) {
      const step = Math.floor(phase);
      const swing = clamp(2 * (phase - step) - Number(m.foot === "right"));
      u = (step + smooth(swing)) / (m.stride || 1);
      wave = Math.sin(Math.PI * swing);
    }
    if (m.behavior === "bounce") wave *= (1 - t) ** 2;
    const offset = (axis: number) =>
      m.via
        ? 2 * (1 - u) * u * m.via[axis] + u * u * m.delta[axis]
        : u * m.delta[axis];
    x += offset(0);
    y += offset(1) - m.hop * wave;
    stretch *= 1 - m.squash * wave;
    angle +=
      u *
      (m.behavior === "roll" && !m.turn
        ? (360 * m.delta[0]) / (Math.PI * track.size[1])
        : m.turn);
    scale *= 1 + (m.scale - 1) * u;
    opacity += m.fade * progress;
    if (m.reveal && (!hasReveal || at >= m.from)) {
      reveal = progress;
      hasReveal = true;
    }
  }
  if (track.dynamics) [x, y] = body(track.dynamics, at).position;
  if (track.parent) {
    const parent = world.get(track.parent)!;
    const released =
      track.released && at >= track.released.at ? track.released : undefined;
    const state = released ?? parent.state;
    if (style.depthRange && track.worldDepth != null)
      depth += state.depth - (parent.track.worldDepth ?? 0);
    // On release the parent transform freezes. All subsequent travel uses world axes.
    const [dx, dy] = rotate(
      ((track.origin[0] + (released?.dx ?? x) - parent.track.origin[0]) *
        state.sx) /
        parent.track.size[0],
      ((track.origin[1] + (released?.dy ?? y) - parent.track.origin[1]) *
        state.sy) /
        parent.track.size[1],
      state.angle,
    );
    x = state.x + dx + (released ? x - released.dx : 0);
    y = state.y + dy + (released ? y - released.dy : 0);
    scale *= state.scale;
    if (!track.upright) angle += state.angle;
  } else {
    x += track.origin[0];
    y += track.origin[1];
  }
  if (track.sway) {
    const s = track.sway;
    const t = (2 * Math.PI * (at - style.start)) / s.period + s.phase;
    x += s.drift * Math.sin(t);
    y += s.rise * Math.sin(t);
    angle += s.roll * Math.cos(t);
  }
  if (!(scale > 0 && stretch > 0)) throw Error("Invalid scale on " + track.id);
  return {
    x,
    y,
    depth,
    pivot: track.pivot,
    angle,
    scale,
    sx: (track.size[0] * scale) / stretch,
    sy: track.size[1] * scale * stretch,
    opacity: clamp(opacity),
    reveal,
  };
}

export type World = Map<string, { track: Track; state: State }>;
type Joint = Pick<State, "x" | "y" | "angle">;

export function rotate3(
  q: NonNullable<State["rotation"]>,
  x: number,
  y: number,
  z: number,
): Vertex {
  const [a, b, c, w] = q;
  const i = 2 * (b * z - c * y),
    j = 2 * (c * x - a * z),
    k = 2 * (a * y - b * x);
  return [
    x + w * i + b * k - c * j,
    y + w * j + c * i - a * k,
    z + w * k + a * j - b * i,
  ];
}

function replay(state: State, track: NonNullable<Track["baked"]>, at: number) {
  const rows = track.values;
  const f = Math.max(
    0,
    Math.min(rows.length - 1, (at - track.start) * track.hz),
  );
  const i = Math.floor(f),
    t = f - i;
  const a = rows[i],
    b = rows[Math.min(i + 1, rows.length - 1)];
  const lerp = (j: number, sign = 1) => a[j] + (sign * b[j] - a[j]) * t;
  state.x = lerp(0);
  state.y = lerp(1);
  state.depth = lerp(2);
  state.angle = lerp(3);
  if (a.length === 8) {
    const dot = a.slice(4).reduce((v, x, k) => v + x * b[k + 4], 0);
    const q = [4, 5, 6, 7].map((k) => lerp(k, dot < 0 ? -1 : 1));
    const length = Math.hypot(...q);
    state.rotation = [
      q[0] / length,
      q[1] / length,
      q[2] / length,
      q[3] / length,
    ];
  }
}

export function anchor(state: State, uv: Pair): Pair {
  if (state.rotation) {
    const [x, y] = rotate3(
      state.rotation,
      (uv[0] - state.pivot[0]) * state.sx,
      (uv[1] - state.pivot[1]) * state.sy,
      0,
    );
    return [state.x + x, state.y + y];
  }
  const [x, y] = rotate(
    (uv[0] - state.pivot[0]) * state.sx,
    (uv[1] - state.pivot[1]) * state.sy,
    state.angle,
  );
  return [x + state.x, y + state.y];
}

function body(
  plan: Dynamics,
  at: number,
): { position: Pair; velocity: Pair; drive: Pair } {
  if (at < plan.at)
    return { position: [0, 0], velocity: [0, 0], drive: [0, 0] };
  let index = plan.segments.length - 1;
  while (index >= 0 && at < plan.segments[index].at) index--;
  const segment = plan.segments[index];
  if (!segment) throw Error("Missing initial motion segment");
  const { offset, velocity, acceleration, drive } = segment;
  const dt = at - segment.at;
  const positionAt = (i: number) =>
    offset[i] + dt * (velocity[i] + (acceleration[i] * dt) / 2);
  return {
    position: [positionAt(0), positionAt(1)],
    velocity: [
      velocity[0] + acceleration[0] * dt,
      velocity[1] + acceleration[1] * dt,
    ],
    drive,
  };
}

function joints(
  track: Track,
  state: State,
  world: World,
  elbows: Map<string, Joint>,
) {
  if (track.pin) {
    const link = track.pin;
    const [x, y] = anchor(world.get(link.target)!.state, link.anchor);
    const angle = Math.atan2(state.y - y, state.x - x);
    state.x = x + link.radius * Math.cos(angle);
    state.y = y + link.radius * Math.sin(angle);
  }
  if (track.ground != null && !track.dynamic)
    state.y = Math.min(state.y, track.ground);
  const joint = elbows.get(track.id);
  if (joint) Object.assign(state, joint);
  const arm = track.arm;
  const target = arm?.target ?? track.look_at;
  if (target) {
    const end = world.get(target)!.state;
    const dx = end.x - state.x,
      dy = end.y - state.y;
    let angle = Math.atan2(dy, dx);
    if (arm) {
      const [a, b] = arm.lengths;
      const d = Math.max(
        1e-8,
        Math.min(a + b, Math.max(Math.abs(a - b), Math.hypot(dx, dy))),
      );
      const spread = Math.acos(
        Math.max(-1, Math.min(1, (a * a + d * d - b * b) / (2 * a * d))),
      );
      const upper = angle + (arm.bend === "left" ? spread : -spread);
      const ex = a * Math.cos(upper),
        ey = a * Math.sin(upper);
      const lower = Math.atan2(
        d * Math.sin(angle) - ey,
        d * Math.cos(angle) - ex,
      );
      elbows.set(arm.lower, {
        x: state.x + ex,
        y: state.y + ey,
        angle: (lower * 180) / Math.PI,
      });
      angle = upper;
    }
    state.angle = (angle * 180) / Math.PI;
  }
  if (track.limits)
    state.angle = Math.max(
      track.limits[0],
      Math.min(track.limits[1], state.angle),
    );
}

function interactions(track: Track, state: State, world: World, at: number) {
  const start = track.catch;
  if (start && at >= start.at) {
    const spec = track.suspension!;
    const base = world.get(spec.support)!.state;
    if (start.depth_offset != null)
      state.depth = base.depth + start.depth_offset;
    const t = at - start.at,
      w = 2 * Math.PI * spec.frequency,
      d = spec.damping;
    const deflection = (rest: number, v: number) =>
      rest +
      Math.exp(-d * t) *
        (-rest * Math.cos(w * t) + ((v - d * rest) * Math.sin(w * t)) / w);
    state.x = base.x + start.offset[0] + deflection(0, start.velocity[0]);
    state.y =
      base.y + start.offset[1] + deflection(spec.drop, start.velocity[1]);
  }
  const spec = track.response;
  if (spec) {
    const source = world.get(spec.source)!;
    const plan = source.track.dynamics!;
    const { drive, velocity } = body(plan, at);
    let value;
    if (spec.signal === "exhaust") {
      value = Math.hypot(...drive);
      state.angle = value
        ? (Math.atan2(drive[0], -drive[1]) * 180) / Math.PI
        : 0;
    } else if (spec.signal === "speed") {
      value = Math.hypot(...velocity);
    } else {
      value = spec.full - (source.track.ground! - source.state.y);
    }
    let strength = clamp(value / spec.full);
    if (spec.decay && plan.touchdown != null)
      strength *= Math.exp(-Math.max(0, at - plan.touchdown) / spec.decay);
    state.opacity *= strength;
    const gain = Math.max(
      0.001,
      strength * (1 + spec.flutter * Math.sin(37 * at)),
    );
    state.sy *= gain;
    if (spec.signal !== "exhaust") state.sx *= gain;
  }
  const link = track.attachment;
  if (link && at > link.at) {
    const driver = world.get(link.driver)!.state;
    const [x, y] = anchor(state, link.anchor);
    const [tx, ty] = anchor(driver, link.driver_anchor);
    state.x += tx - x;
    state.y += ty - y;
    state.depth = driver.depth;
  }
}

export function worldAt(spec: Timeline, at: number): World {
  const world: World = new Map();
  const elbows = new Map<string, Joint>();
  for (const track of spec.tracks) {
    const state = motion(track, at, spec, world);
    if (track.baked) replay(state, track.baked, at);
    joints(track, state, world, elbows);
    interactions(track, state, world, at);
    if (
      track.worldDepth != null &&
      spec.depthRange &&
      (state.depth < spec.depthRange[0] || state.depth > spec.depthRange[1])
    )
      throw Error(track.id + ": pivot outside depth range at " + at);
    world.set(track.id, { track, state });
  }
  return world;
}

export function checkSupports(spec: Timeline, world: World, at: number) {
  for (const { track, state } of world.values()) {
    if (track.dynamic && track.ground != null && state.y > track.ground + 1e-5)
      throw Error(track.id + ": ground penetration at " + at);
  }
  for (const lock of spec.locks ?? []) {
    const body = world.get(lock.body)!.track;
    let last = -Infinity;
    for (const [id, expected] of lock.points) {
      const { state } = world.get(id)!;
      const [x, y] = anchor(state, body.supports![id]);
      const gap = y - body.ground!;
      const planted = at >= body.dynamics!.touchdown!;
      if (
        x < last - 1e-5 ||
        gap > 1e-5 ||
        (planted &&
          (Math.abs(gap) > 0.1 ||
            Math.abs(x - expected) > 0.1 ||
            !state.opacity))
      )
        throw Error(id + ": invalid ground support at " + at);
      last = x;
    }
  }
}
