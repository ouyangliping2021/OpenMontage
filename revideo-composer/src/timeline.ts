/** Absolute film time keeps the same motion when seeking or reusing a shot. */
import { createComputed, createSignal, tween } from "@revideo/core";
import type { Node, Path } from "@revideo/2d";

type Pair = [number, number];
type Move = {
  from: number;
  to: number;
  delta: Pair;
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
type Track = {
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
};
export type Timeline = {
  first: number;
  last: number;
  fps: number;
  still: boolean;
  ease: string;
  damping: number;
  overshoot: number;
  tracks: Track[];
};
type State = {
  x: number;
  y: number;
  angle: number;
  scale: number;
  sx: number;
  sy: number;
  opacity: number;
  reveal: number;
};
type Camera = [number, number, number, number];
type Expected = {
  box: number[];
  angle: number;
  opacity: number;
  reveal: number;
};

const clamp = (x: number) => Math.max(0, Math.min(1, x));
const smooth = (x: number) => x * x * (3 - 2 * x);

function ease(t: number, kind: string, style: Timeline) {
  if (t === 0 || t === 1) return t;
  switch (kind) {
    case "spring":
      return (
        (1 - Math.exp(-style.damping * t) * Math.cos(4 * Math.PI * t)) /
        -Math.expm1(-style.damping)
      );
    case "back":
      return (
        1 +
        (style.overshoot + 1) * (t - 1) ** 3 +
        style.overshoot * (t - 1) ** 2
      );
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

function rotate(x: number, y: number, degrees: number): Pair {
  const a = (degrees * Math.PI) / 180;
  return [x * Math.cos(a) - y * Math.sin(a), x * Math.sin(a) + y * Math.cos(a)];
}

function motion(
  track: Track,
  at: number,
  style: Timeline,
  parent?: State,
  origin?: Pair,
): State {
  let [x, y] = track.origin;
  let { angle, opacity } = track;
  let scale = 1,
    stretch = 1,
    reveal = 1;
  for (const m of track.moves) {
    const t = clamp((at - m.from) / (m.to - m.from));
    let u = ease(t, m.ease || style.ease, style);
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
    opacity += m.fade * t;
    if (m.reveal) reveal = t;
  }
  if (parent && origin) {
    const [dx, dy] = rotate(
      (x - origin[0]) * parent.sx,
      (y - origin[1]) * parent.sy,
      parent.angle,
    );
    x = parent.x + dx;
    y = parent.y + dy;
    scale *= parent.scale;
    if (!track.upright) angle += parent.angle;
  }
  if (!(scale > 0 && stretch > 0)) throw Error("Invalid scale on " + track.id);
  return {
    x,
    y,
    angle,
    scale,
    sx: scale / stretch,
    sy: scale * stretch,
    opacity: clamp(opacity),
    reveal,
  };
}

export function timeline(spec: Timeline, [w, h]: Pair) {
  const time = createSignal(spec.first);
  const camera = createSignal<Camera>([w / 2, h / 2, 1, 0]);
  const groupsForMask = new Map<string, Node>();
  const states = new Map<string, { origin: Pair; read: () => State }>();
  const projections = new Map<string, () => Expected>();
  function* run(groups: Map<string, Node>, paths: Map<string, Path[]>) {
    for (const track of spec.tracks) {
      const parent = track.parent ? states.get(track.parent) : undefined;
      const state = createComputed(() =>
        motion(track, time(), spec, parent?.read(), parent?.origin),
      );
      states.set(track.id, { origin: track.origin, read: state });
      const screen = createComputed(() => {
        const [cx, cy, zoom, roll] = camera();
        const s = state();
        const [x, y] = rotate(
          s.x - w / 2 - (cx - w / 2) * track.depth,
          s.y - h / 2 - (cy - h / 2) * track.depth,
          -roll,
        );
        return {
          x: x * zoom,
          y: y * zoom,
          angle: s.angle - roll,
          sx: s.sx * zoom,
          sy: s.sy * zoom,
        };
      });
      const group = groups.get(track.id)!;
      groupsForMask.set(track.id, group);
      group.position(() => [screen().x, screen().y]);
      group.rotation(() => screen().angle);
      group.scale(() => [screen().sx, screen().sy]);
      group.zIndex(track.z);
      group.opacity(() => state().opacity);
      for (const path of paths.get(track.id)!) path.end(() => state().reveal);
      projections.set(track.id, () => {
        const { x, y, angle, sx, sy } = screen();
        const a = sx * track.size[0],
          b = sy * track.size[1];
        return {
          box: [
            x + w / 2 - a * track.pivot[0],
            y + h / 2 - b * track.pivot[1],
            a,
            b,
          ],
          angle,
          opacity: state().opacity,
          reveal: state().reveal,
        };
      });
    }
    if (!spec.still && spec.last > spec.first) {
      yield* tween(spec.last - spec.first, (_, elapsed) =>
        time(spec.first + elapsed),
      );
    }
    yield;
  }
  async function update(
    at: number,
    view: Camera,
    next: () => Promise<unknown>,
    check?: Record<string, Expected>,
  ) {
    camera(view);
    if (spec.still) time(at);
    else if (at > time() + 1e-6) await next();
    if (Math.abs(time() - at) > 1e-6)
      throw Error("Revideo clock diverged at " + at + " got " + time());
    for (const [id, expected] of Object.entries(check || {})) {
      const values = (s: Expected) => [...s.box, s.angle, s.opacity, s.reveal];
      const actual = values(projections.get(id)!());
      if (values(expected).some((v, i) => !(Math.abs(v - actual[i]) < 1e-4)))
        throw Error("Revideo pose diverged on " + id + " at " + at);
    }
  }
  function isolate(only?: string, omit?: string) {
    for (const [id, state] of states) {
      groupsForMask
        .get(id)!
        .opacity(
          (only && id !== only) || id === omit ? 0 : () => state.read().opacity,
        );
    }
  }
  return { run, update, isolate };
}
