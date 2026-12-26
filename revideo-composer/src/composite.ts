import { clamp, smooth, type Pair } from "./world";
import { surface } from "./graphics";
import type { Pose } from "./camera";

export type Transition = {
  kind: "wipe" | "iris" | "mask" | "shape_match";
  duration: number;
  direction: "up" | "down" | "left" | "right";
  center: Pair;
  path?: string;
  source?: string;
  target?: string;
};
export type Lut = { size: number; colors: number[] };

export function grade(
  ctx: CanvasRenderingContext2D,
  vignette: number,
  lut?: Lut,
) {
  const { width: w, height: h } = ctx.canvas;
  if (vignette) {
    ctx.save();
    const shade = ctx.createRadialGradient(
      w / 2,
      h / 2,
      0,
      w / 2,
      h / 2,
      Math.hypot(w, h) / 2,
    );
    shade.addColorStop(0.32, "rgba(0,0,0,0)");
    shade.addColorStop(1, "rgba(0,0,0," + vignette + ")");
    ctx.globalCompositeOperation = "source-atop";
    ctx.fillStyle = shade;
    ctx.fillRect(0, 0, w, h);
    ctx.restore();
  }
  if (!lut) return;
  const image = ctx.getImageData(0, 0, w, h),
    data = image.data;
  const n = lut.size,
    c = lut.colors;
  for (let i = 0; i < data.length; i += 4) {
    if (!data[i + 3]) continue;
    const r = (data[i] * (n - 1)) / 255,
      g = (data[i + 1] * (n - 1)) / 255,
      b = (data[i + 2] * (n - 1)) / 255;
    const x = Math.min(n - 2, Math.floor(r)),
      y = Math.min(n - 2, Math.floor(g)),
      z = Math.min(n - 2, Math.floor(b));
    const u = r - x,
      v = g - y,
      s = b - z;
    const row = (j: number) => c[j] * (1 - u) + c[j + 3] * u;
    const plane = (j: number) => row(j) * (1 - v) + row(j + 3 * n) * v;
    for (let k = 0; k < 3; k++) {
      const j = 3 * (x + n * (y + n * z)) + k;
      data[i + k] = 255 * (plane(j) * (1 - s) + plane(j + 3 * n * n) * s);
    }
  }
  ctx.putImageData(image, 0, 0);
}

export function transition(
  ctx: CanvasRenderingContext2D,
  fx: Transition,
  elapsed: number,
  prior: HTMLCanvasElement,
  source: number[] | undefined,
  poses: Record<string, Pose>,
  solo: boolean,
) {
  const t = smooth(clamp(elapsed / fx.duration));
  if (t >= 1) return;
  const { width: w, height: h } = ctx.canvas;
  const incoming = surface(w, h);
  incoming.drawImage(ctx.canvas, 0, 0);
  ctx.clearRect(0, 0, w, h);
  const path = new Path2D();
  let [x, y] = [w * fx.center[0], h * fx.center[1]];
  if (fx.kind === "shape_match") {
    const [a, b, sw, sh] = source!,
      [c, d, tw, th] = poses[fx.target!].box;
    x = c + tw / 2;
    y = d + th / 2;
    // At the cut the incoming silhouette occupies the outgoing object's
    // screen bounds. Release the match as the iris opens.
    if (!solo) ctx.drawImage(prior, 0, 0);
    const cx = (a + sw / 2) * (1 - t) + x * t,
      cy = (b + sh / 2) * (1 - t) + y * t;
    ctx.save();
    ctx.beginPath();
    ctx.ellipse(
      cx,
      cy,
      (sw / 2) * (1 - t) + Math.hypot(w, h) * t,
      (sh / 2) * (1 - t) + Math.hypot(w, h) * t,
      0,
      0,
      Math.PI * 2,
    );
    ctx.clip();
    ctx.clearRect(0, 0, w, h);
    ctx.translate(cx, cy);
    ctx.scale((sw / tw) * (1 - t) + t, (sh / th) * (1 - t) + t);
    ctx.drawImage(incoming.canvas, -x, -y);
    ctx.restore();
    return;
  }
  if (!solo) ctx.drawImage(prior, 0, 0);
  if (t === 0) return;
  if (fx.kind === "wipe") {
    const horizontal = fx.direction === "left" || fx.direction === "right";
    path.rect(
      fx.direction === "left" ? w * (1 - t) : 0,
      fx.direction === "up" ? h * (1 - t) : 0,
      horizontal ? w * t : w,
      horizontal ? h : h * t,
    );
  } else if (fx.kind === "mask") {
    path.addPath(
      new Path2D(fx.path!),
      new DOMMatrix().translate(x, y).scale(Math.hypot(w, h) * t),
    );
  } else
    path.arc(
      x,
      y,
      Math.hypot(Math.max(x, w - x), Math.max(y, h - y)) * t,
      0,
      Math.PI * 2,
    );
  ctx.save();
  ctx.clip(path);
  ctx.clearRect(0, 0, w, h);
  ctx.drawImage(incoming.canvas, 0, 0);
  ctx.restore();
}
