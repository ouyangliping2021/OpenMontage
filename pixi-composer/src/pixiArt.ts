import { Sprite, Texture } from "pixi.js";
import { drawing, surface } from "./drawing";
import type { Pose } from "./camera";
import { gain } from "./evaluation";
import { clamp, type Track, type Timeline } from "./world";
import type { Part } from "./output";

const radians = Math.PI / 180;
const svg = "http://www.w3.org/2000/svg";
function path(data: string) {
  const element = document.createElementNS(svg, "path");
  element.setAttribute("d", data);
  return element;
}

function trimmed(data: string, start: number, end: number, res: number) {
  if (start === 0 && end === 1) return new Path2D(data);
  const p = new Path2D();
  if (end <= start) return p;
  const element = path(data);
  const length = element.getTotalLength(),
    steps = Math.ceil((end - start) * length * res);
  for (let i = 0; i <= steps && steps; i++) {
    const point = element.getPointAtLength(
      length * (start + ((end - start) * i) / steps),
    );
    p.lineTo(point.x, point.y);
  }
  return p;
}

function fill(c: CanvasRenderingContext2D, p: Part) {
  const g = p.gradient;
  if (g) {
    const color =
      g.kind === "radial"
        ? c.createRadialGradient(...g.start, 0, ...g.end, g.radius)
        : c.createLinearGradient(...g.start, ...g.end);
    for (const s of g.stops) color.addColorStop(s.offset, s.color);
    return color;
  }
  if (!p.shade) return p.fill;
  const x = (p.light[0] * p.size[1]) / 2,
    y = (p.light[1] * p.size[1]) / 2;
  const color = c.createLinearGradient(x, y, -x, -y);
  color.addColorStop(0, p.fill);
  color.addColorStop(1, p.shade);
  return color;
}

function paint(
  c: CanvasRenderingContext2D,
  p: Part,
  d: Partial<ReturnType<typeof drawing>>,
  reveal: number,
  res: number,
) {
  c.save();
  c.translate(...p.position);
  c.rotate(p.angle * radians);
  c.globalAlpha = p.opacity;
  c.fillStyle = fill(c, p);
  c.strokeStyle = p.stroke;
  const width = d.width?.() ?? p.width;
  c.lineWidth = width;
  c.lineJoin = "round";
  c.setLineDash(p.dash ?? []);
  c.lineDashOffset = d.offset?.() ?? 0;
  if (p.shadow) {
    c.shadowBlur = p.shadow * 1.5 * res;
    c.shadowColor = p.shadow_color ?? "#10203644";
    c.shadowOffsetX = -p.light[0] * p.shadow * res;
    c.shadowOffsetY = -p.light[1] * p.shadow * res;
  }
  const [w, h] = p.size;
  if (p.kind === "text") {
    c.font = h + "px sans-serif";
    c.textBaseline = "middle";
    c.textAlign = "center";
    c.fillText(p.data, 0, 0);
    if (width) c.strokeText(p.data, 0, 0);
  } else {
    let shape = new Path2D();
    if (p.kind === "ellipse")
      shape.ellipse(0, 0, w / 2, h / 2, 0, 0, 2 * Math.PI);
    else if (p.kind === "rect")
      shape.roundRect(-w / 2, -h / 2, w, h, p.radius ?? 0);
    else
      shape = trimmed(
        d.shape?.(p.data) ?? p.data,
        d.start?.() ?? 0,
        d.end?.() ?? reveal,
        res,
      );
    c.fill(shape);
    if (width) c.stroke(shape);
  }
  c.restore();
}

// A pivot is not necessarily the center of the art. Include overhanging
// parts, stroke animation and morph targets in the immutable texture bounds.
function bounds(parts: Part[], track: Track) {
  let left = 0,
    top = 0,
    right = 0,
    bottom = 0;
  const root = document.createElementNS(svg, "svg");
  document.body.append(root);
  const ctx = surface(1, 1);
  try {
    for (const [i, p] of parts.entries()) {
      const keys = track.moves
        .flatMap((m) => m.drawing ?? [])
        .filter((d) => d.part === i);
      const pad =
        2 +
        Math.max(p.width, ...keys.flatMap((d) => d.stroke_width ?? [])) +
        4 * p.shadow;
      const matrix = new DOMMatrix().translate(...p.position).rotate(p.angle);
      const include = (x: number, y: number, w: number, h: number) => {
        for (const a of [x, x + w])
          for (const b of [y, y + h]) {
            const pt = matrix.transformPoint({ x: a, y: b });
            left = Math.min(left, pt.x - pad);
            right = Math.max(right, pt.x + pad);
            top = Math.min(top, pt.y - pad);
            bottom = Math.max(bottom, pt.y + pad);
          }
      };
      if (p.kind === "path") {
        for (const data of [p.data, ...keys.map((d) => d.morph)]) {
          if (!data) continue;
          const node = root.appendChild(path(data));
          const box = node.getBBox();
          include(box.x, box.y, box.width, box.height);
        }
      } else {
        let [w, h] = p.size;
        if (p.kind === "text") {
          ctx.font = h + "px sans-serif";
          w = ctx.measureText(p.data).width + 2 * h;
          h *= 2;
        }
        include(-w / 2, -h / 2, w, h);
      }
    }
  } finally {
    root.remove();
  }
  return {
    left: Math.floor(left),
    top: Math.floor(top),
    width: Math.ceil(right) - Math.floor(left),
    height: Math.ceil(bottom) - Math.floor(top),
  };
}

export function artwork(
  parts: Part[],
  track: Track,
  spec: Timeline | undefined,
  time: () => number,
  res: number,
) {
  const { width, height, left, top } = bounds(parts, track);
  if (
    width * height * res * res > 33554432 ||
    Math.max(width, height) * res > 8192
  )
    throw Error(track.id + ": artwork exceeds texture budget");
  const c = surface(width * res, height * res);
  const sprite = new Sprite(Texture.from(c.canvas, true));
  sprite.pivot.set(-left * res, -top * res);
  const clip = track.clip ? new Path2D(track.clip) : null;
  const channels = parts.map((_, i) =>
    spec ? drawing(spec, track, i, time) : {},
  );
  const dynamic = track.moves.some((m) => m.drawing?.length);
  const wipe =
    parts.some((p) => p.kind !== "path") && track.moves.some((m) => m.reveal);
  let lastTime: number | undefined, lastReveal: number | undefined;
  function sync(p: Pose) {
    const [x, y, w, h] = p.box,
      [u, v] = p.pivot,
      [a, b] = track.size;
    const scale =
      track.reactive?.channel === "scale" ? 1 + gain(track, time()) : 1;
    sprite.position.set(x + w * u, y + h * v);
    sprite.angle = p.angle;
    sprite.scale.set(((w / a) * scale) / res, ((h / b) * scale) / res);
    sprite.alpha =
      p.opacity *
      (track.reactive?.channel === "opacity" ? clamp(gain(track, time())) : 1);
    sprite.zIndex = p.z;
    if (lastReveal === p.reveal && (!dynamic || lastTime === time())) return;
    c.clearRect(0, 0, c.canvas.width, c.canvas.height);
    c.save();
    c.setTransform(res, 0, 0, res, -left * res, -top * res);
    if (clip) c.clip(clip);
    if (wipe) {
      c.beginPath();
      c.rect(-u * a, -v * b, p.reveal * a, b);
      c.clip();
    }
    parts.forEach((part, i) => paint(c, part, channels[i], p.reveal, res));
    c.restore();
    sprite.texture.source.update();
    lastReveal = p.reveal;
    lastTime = time();
  }
  return { sprite, sync };
}
