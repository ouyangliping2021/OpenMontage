import { Node, Path, type Shape } from "@revideo/2d";
import {
  clamp,
  ease,
  moveTime,
  type Pair,
  type Move,
  type Timeline,
  type Track,
} from "./world";

export type Drawing = {
  part: number;
  trim_start?: Pair;
  trim_end?: Pair;
  dash_offset?: Pair;
  stroke_width?: Pair;
  morph?: string;
};

export function surface(w: number, h: number) {
  const canvas = document.createElement("canvas");
  canvas.width = w;
  canvas.height = h;
  return canvas.getContext("2d", { willReadFrequently: true })!;
}

const numbers = /[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?/g;
function morph(from: string, to: string, t: number) {
  if (t === 0) return from;
  if (t === 1) return to;
  const next = to.match(numbers)!.map(Number);
  let i = 0;
  return from.replace(
    numbers,
    (s) => " " + (Number(s) + (next[i++] - Number(s)) * t) + " ",
  );
}

// Assemble property tracks once. Evaluating a still never depends on the
// previous seek, including the hold between two changes to the same path.
export function drawTracks(
  spec: Timeline,
  track: Track,
  parts: Shape[],
  time: () => number,
) {
  const ordered = [...track.moves].sort((a, b) => a.from - b.from);
  for (const [i, shape] of parts.entries()) {
    const keys: { m: Move; d: Drawing }[] = [];
    for (const m of ordered)
      for (const d of m.drawing ?? []) if (d.part === i) keys.push({ m, d });
    const progress = (m: Move) =>
      clamp(ease(moveTime(time(), m), m.ease || spec.ease, spec, m));
    for (const property of [
      "trim_start",
      "trim_end",
      "dash_offset",
      "stroke_width",
    ] as const) {
      const curve = keys.filter(({ d }) => d[property]);
      if (!curve.length) continue;
      const value = () => {
        let key = curve[0];
        for (const k of curve) if (k.m.from <= time()) key = k;
        const [a, b] = key.d[property]!;
        return a + (b - a) * progress(key.m);
      };
      if (property === "dash_offset") shape.lineDashOffset(value);
      if (property === "stroke_width") shape.lineWidth(value);
      if (shape instanceof Path) {
        if (property === "trim_start") shape.start(value);
        if (property === "trim_end") shape.end(value);
      }
    }
    if (shape instanceof Path && keys.some(({ d }) => d.morph)) {
      const initial = shape.data();
      shape.data(() => {
        let path = initial;
        for (const { m, d } of keys) {
          if (!d.morph) continue;
          if (time() < m.from) break;
          path = morph(path, d.morph, progress(m));
        }
        return path;
      });
    }
  }
}

export class Artwork extends Node {
  public matte?: Artwork;
  public sourceOnly = false;
  private readonly clipPath?: Path2D;
  private readonly useWipe: boolean;
  constructor(
    parts: Shape[],
    private readonly track: Track,
    private readonly reveal: () => number,
  ) {
    super({ children: parts });
    if (track.clip) this.clipPath = new Path2D(track.clip);
    this.useWipe =
      parts.some((part) => !(part instanceof Path)) &&
      track.moves.some((m) => m.reveal);
  }
  override async render(ctx: CanvasRenderingContext2D) {
    if (!this.sourceOnly) await super.render(ctx);
  }
  private async mask(ctx: CanvasRenderingContext2D) {
    await super.render(ctx);
  }
  protected override async draw(ctx: CanvasRenderingContext2D) {
    if (this.clipPath) ctx.clip(this.clipPath);
    if (this.useWipe) {
      const [w, h] = this.track.size,
        [u, v] = this.track.pivot;
      ctx.beginPath();
      ctx.rect(-u * w, -v * h, w * this.reveal(), h);
      ctx.clip();
    }
    if (!this.matte) return super.draw(ctx);
    const { width, height } = ctx.canvas;
    const color = surface(width, height),
      mask = surface(width, height);
    color.setTransform(ctx.getTransform());
    await super.draw(color);
    mask.setTransform(
      ctx.getTransform().multiply(this.localToParent().inverse()),
    );
    await this.matte.mask(mask);
    color.resetTransform();
    color.globalCompositeOperation = this.track.invert_matte
      ? "destination-out"
      : "destination-in";
    color.drawImage(mask.canvas, 0, 0);
    ctx.resetTransform();
    ctx.drawImage(color.canvas, 0, 0);
  }
}
