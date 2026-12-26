import { Node, Path, type Shape } from "@revideo/2d";
import type { Timeline, Track } from "./world";
import { drawing, surface } from "./drawing";
// Assemble property tracks once. Evaluating a still never depends on the
// previous seek, including the hold between two changes to the same path.
export function drawTracks(
  spec: Timeline,
  track: Track,
  parts: Shape[],
  time: () => number,
) {
  for (const [index, shape] of parts.entries()) {
    const d = drawing(spec, track, index, time);
    if (d.width) shape.lineWidth(d.width);
    if (d.offset) shape.lineDashOffset(d.offset);
    if (shape instanceof Path) {
      if (d.start) shape.start(d.start);
      if (d.end) shape.end(d.end);
      if (d.shape) {
        const path = shape.data(),
          morph = d.shape;
        shape.data(() => morph(path));
      }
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
