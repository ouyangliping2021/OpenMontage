import { Node } from "@revideo/2d";
import {
  anchor,
  rotate,
  worldAt,
  type Timeline,
  type Pair,
  type Track,
  type Move,
} from "./world";
import { lens, type Camera } from "./camera";

export type Emitter = {
  seed: number;
  count: number;
  lifetime: number;
  duration: number;
  offset: number;
  anchor: Pair;
  speed: Pair;
  direction: number;
  spread: number;
  turbulence: number;
  gravity: number;
  size: Pair;
  colors: string[];
  shape: "disc" | "spark" | "confetti" | "trail";
};

// Freeze each origin in world space at emission. A camera change reprojects
// existing particles, a seek never consumes random state from a previous frame.
export function particles(
  spec: Timeline,
  track: Track,
  move: Move,
  canvas: Pair,
  time: () => number,
  view: () => Camera,
  solo: () => boolean,
) {
  const fx = move.emitter!;
  let seed = fx.seed;
  const random = () =>
    (seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0) / 4294967296;
  const between = ([a, b]: Pair) => a + (b - a) * random();
  const start =
    move.from + (move.window?.[0] ?? 0) * (move.to - move.from) + fx.offset;
  const origins = new Map<number, { x: number; y: number; z: number }>();
  const points = Array.from({ length: fx.count }, (_, i) => {
    const birth = start + (i * fx.duration) / fx.count;
    let origin = origins.get(birth);
    if (!origin) {
      const state = worldAt(
        spec,
        Math.max(spec.start, Math.min(spec.end, birth)),
      ).get(track.id)!.state;
      const [x, y] = anchor(state, fx.anchor);
      origin = { x, y, z: state.depth };
      origins.set(birth, origin);
    }
    const angle = fx.direction + (random() - 0.5) * fx.spread;
    const [vx, vy] = rotate(between(fx.speed), 0, angle);
    return {
      ...origin,
      birth,
      vx,
      vy,
      phase: random() * 6.28,
      size: between(fx.size),
      color: fx.colors[Math.floor(random() * fx.colors.length)],
    };
  });
  class Spray extends Node {
    protected override async draw(ctx: CanvasRenderingContext2D) {
      if (solo()) return;
      const camera = view(),
        [cx, cy, zoom, roll] = camera,
        [w, h] = canvas;
      const project = lens(camera, canvas);
      for (const p of points) {
        const age = time() - p.birth;
        if (age < 0 || age >= fx.lifetime) continue;
        const t = age / fx.lifetime;
        const x =
          p.x + p.vx * age + fx.turbulence * Math.sin(age * 10 + p.phase) * t;
        const y =
          p.y +
          p.vy * age +
          (fx.gravity * age * age) / 2 +
          fx.turbulence * Math.cos(age * 8 + p.phase) * t;
        const [dx, dy] = rotate(
          x - w / 2 - (cx - w / 2) * track.depth,
          y - h / 2 - (cy - h / 2) * track.depth,
          -roll,
        );
        const [a, b] =
          track.worldDepth != null
            ? project(x, y, p.z)
            : [w / 2 + dx * zoom, h / 2 + dy * zoom];
        const r = p.size * zoom * (1 - 0.55 * t);
        ctx.save();
        ctx.translate(a - w / 2, b - h / 2);
        ctx.fillStyle = p.color;
        ctx.globalAlpha *= 1 - t * t;
        if (fx.shape === "disc") {
          ctx.beginPath();
          ctx.arc(0, 0, r, 0, Math.PI * 2);
          ctx.fill();
        } else if (fx.shape === "confetti") {
          ctx.rotate(p.phase + age * 6);
          ctx.fillRect(-r, -r / 2, 2 * r, r * Math.cos(age * 9 + p.phase));
        } else {
          ctx.rotate(
            Math.atan2(p.vy + fx.gravity * age, p.vx) - (roll * Math.PI) / 180,
          );
          ctx.fillRect(-3 * r, -r / 3, 4 * r, (r * 2) / 3);
          if (fx.shape === "spark") ctx.fillRect(-r / 4, -r, r / 2, r * 2);
        }
        ctx.restore();
      }
    }
  }
  return new Spray({ zIndex: track.z + 0.1 });
}
