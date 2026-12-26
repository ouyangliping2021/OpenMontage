import { timeline, type Timeline } from "./timeline";
import {
  makeScene2D,
  Node,
  Rect,
  Circle,
  Path,
  Txt,
  Gradient,
} from "@revideo/2d";
import {
  Logger,
  PlaybackManager,
  PlaybackStatus,
  Vector2,
  SharedWebGLContext,
} from "@revideo/core";

type Pair = [number, number];
type Part = {
  kind: "path" | "rect" | "ellipse" | "text";
  position: Pair;
  size: Pair;
  angle: number;
  opacity: number;
  fill: string;
  shade?: string;
  stroke: string;
  width: number;
  light: Pair;
  radius: number;
  data: string;
  shadow: number;
};
type ObjectArt = { size: Pair; parts: Part[]; spatial?: boolean };
type Face = {
  xy: Pair[];
  fill: string;
  light: number;
  width: number;
  alpha: number;
  order?: number;
};

// Vector faces use the same Revideo scene, z order and focus passes as flat art.
class Projection extends Node {
  public faces: Face[] = [];
  public alpha = 1;
  protected override async draw(ctx: CanvasRenderingContext2D) {
    for (const { xy, fill, light, width, alpha } of this.faces) {
      const color = [1, 3, 5].map((i) =>
        Math.min(255, Math.round(parseInt(fill.slice(i, i + 2), 16) * light)),
      );
      ctx.save();
      ctx.globalAlpha *=
        alpha *
        this.alpha *
        (fill.length === 9 ? parseInt(fill.slice(7), 16) / 255 : 1);
      ctx.beginPath();
      for (const [x, y] of xy) ctx.lineTo(x, y);
      ctx.lineWidth = width || 0.65;
      ctx.lineJoin = ctx.lineCap = "round";
      ctx.strokeStyle = ctx.fillStyle = "rgb(" + color.join(",") + ")";
      if (!width) {
        ctx.closePath();
        ctx.fill();
      }
      ctx.stroke();
      ctx.restore();
    }
  }
}
type Pose = {
  box: [number, number, number, number];
  pivot: Pair;
  angle: number;
  opacity: number;
  z: number;
  reveal: number;
  paths?: Face[];
};
type Setup = {
  timeline?: Timeline;
  volume?: boolean;
  canvas: Pair;
  background: string;
  grain: number;
  objects: Record<string, ObjectArt>;
};
type Sample = {
  poses: Record<string, Pose>;
  focus?: string;
  at?: number;
  camera?: [number, number, number, number];
  check?: Record<string, Pose>;
};

function shape(part: Part) {
  const h = part.size[1] / 2;
  const [dx, dy] = part.light;
  const fill = part.shade
    ? new Gradient({
        type: "linear",
        from: [dx * h, dy * h],
        to: [-dx * h, -dy * h],
        stops: [
          { offset: 0, color: part.fill },
          { offset: 1, color: part.shade },
        ],
      })
    : part.fill;
  const paint = {
    position: part.position,
    rotation: part.angle,
    opacity: part.opacity,
    fill,
    stroke: part.stroke,
    lineWidth: part.width,
    lineJoin: "round" as const,
    shadowOffsetX: -dx * part.shadow,
    shadowOffsetY: -dy * part.shadow,
    shadowBlur: part.shadow * 1.5,
    shadowColor: "#10203644",
  };
  switch (part.kind) {
    case "ellipse":
      return new Circle({ ...paint, size: part.size });
    case "rect":
      return new Rect({ ...paint, size: part.size, radius: part.radius });
    case "path":
      return new Path({ ...paint, data: part.data });
    case "text":
      return new Txt({
        ...paint,
        text: part.data,
        fontSize: h * 2,
        fontFamily: "sans-serif",
      });
  }
}

// A fixed paper texture makes paused frames, seeks and exports reproducible.
function paper(ctx: CanvasRenderingContext2D, strength: number) {
  const tile = document.createElement("canvas");
  tile.width = tile.height = 256;
  const brush = tile.getContext("2d")!;
  const ink = brush.createImageData(256, 256);
  let seed = 73;
  for (let i = 0; i < ink.data.length; i += 4) {
    seed = (Math.imul(seed, 1664525) + 1013904223) | 0;
    ink.data[i] = ink.data[i + 1] = ink.data[i + 2] = seed < 0 ? 255 : 0;
    ink.data[i + 3] = strength * (seed & 255);
  }
  brush.putImageData(ink, 0, 0);
  return ctx.createPattern(tile, "repeat")!;
}

async function stage(setup: Setup) {
  const [w, h] = setup.canvas;
  const canvas = document.createElement("canvas");
  canvas.width = w;
  canvas.height = h;
  const ctx = canvas.getContext("2d", { willReadFrequently: true })!;
  const grain = setup.grain && paper(ctx, setup.grain);
  const groups = new Map<string, Node>();
  const paths = new Map<string, Path[]>();
  const animator = setup.timeline && timeline(setup.timeline, setup.canvas);
  let volume: Projection | undefined;
  const description = makeScene2D("OpenMontage", function* (view) {
    if (setup.volume) {
      volume = new Projection({ position: [-w / 2, -h / 2] });
      view.add(volume);
    }
    for (const [id, art] of Object.entries(setup.objects)) {
      if (art.spatial) {
        if (volume) continue;
        const projection = new Projection({ position: [-w / 2, -h / 2] });
        groups.set(id, projection);
        view.add(projection);
        continue;
      }
      const layers = art.parts.map(shape);
      paths.set(
        id,
        layers.filter((p): p is Path => p instanceof Path),
      );
      const group = new Node({ children: layers });
      groups.set(id, group);
      view.add(group);
    }
    if (animator) yield* animator.run(groups, paths);
    else yield;
  });
  const playback = new PlaybackManager();
  playback.fps = setup.timeline?.fps ?? 30;
  const logger = new Logger();
  const scene = new description.klass({
    ...description,
    logger,
    playback: new PlaybackStatus(playback),
    size: new Vector2(w, h),
    resolutionScale: 1,
    sharedWebGLContext: new SharedWebGLContext(logger),
  });
  await scene.reset();

  return async ({ poses, focus, at, camera, check }: Sample) => {
    if (animator)
      await animator.update(at!, camera!, () => scene.next(), check);
    function apply(only?: string, omit?: string) {
      animator?.isolate(only, omit);
      if (volume) {
        // All solids share one ordered face stream. Keep its ordering when
        // omitting the focus or rendering its silhouette for inspection.
        const faces: Face[] = [];
        for (const [id, pose] of Object.entries(poses)) {
          if (!pose.paths) continue;
          volume.zIndex(pose.z);
          if ((only && only !== id) || id === omit) continue;
          for (const face of pose.paths) {
            faces.push({ ...face, alpha: face.alpha * pose.opacity });
          }
        }
        volume.faces = faces.sort((a, b) => a.order! - b.order!);
      }
      for (const [id, group] of groups) {
        if (!Object.hasOwn(poses, id)) continue;
        const p = poses[id];
        if (group instanceof Projection) {
          group.faces = p.paths!;
          group.zIndex(p.z);
          group.alpha = (only && only !== id) || omit === id ? 0 : p.opacity;
          continue;
        }
        const [x, y, width, height] = p.box;
        const [u, v] = p.pivot;
        const [a, b] = setup.objects[id].size;
        // The group origin is the pivot. Art coordinates start at the top left.
        group.position([x + width * u - w / 2, y + height * v - h / 2]);
        group.rotation(p.angle);
        group.scale([width / a, height / b]);
        group.zIndex(p.z);
        group.opacity((only && only !== id) || omit === id ? 0 : p.opacity);
        for (const path of paths.get(id)!) path.end(p.reveal);
      }
    }
    const backdrop = () => {
      ctx.save();
      ctx.globalCompositeOperation = "destination-over";
      ctx.fillStyle = setup.background;
      ctx.fillRect(0, 0, w, h);
      ctx.restore();
    };
    apply();
    await scene.render(ctx);
    backdrop();
    const rgb = focus && ctx.getImageData(0, 0, w, h).data;
    if (grain) {
      ctx.fillStyle = grain;
      ctx.fillRect(0, 0, w, h);
    }
    const encode = () => canvas.toDataURL("image/png").split(",")[1];
    const image = encode();
    if (!focus || !rgb) return { image };
    // Compare the real composite with/without focus. This measures lost contrast
    // as well as occlusion, which geometric intersections alone cannot detect.
    apply(undefined, focus);
    await scene.render(ctx);
    backdrop();
    const under = ctx.getImageData(0, 0, w, h).data;
    apply(focus);
    await scene.render(ctx);
    const solo = ctx.getImageData(0, 0, w, h);
    let area = 0,
      visible = 0,
      sx = 0,
      sy = 0;
    for (let i = 0; i < rgb.length; i += 4) {
      if (solo.data[i + 3] < 80) continue;
      area++;
      const contrast =
        Math.abs(rgb[i] - under[i]) +
        Math.abs(rgb[i + 1] - under[i + 1]) +
        Math.abs(rgb[i + 2] - under[i + 2]);
      if (contrast < 48) {
        solo.data[i + 3] = 0;
        continue;
      }
      visible++;
      sx += (i / 4) % w;
      sy += Math.floor(i / 4 / w);
    }
    ctx.putImageData(solo, 0, 0);
    return {
      image,
      mask: encode(),
      focus,
      area,
      visible,
      fraction: visible / Math.max(1, area),
      centroid: visible ? [sx / visible, sy / visible] : null,
    };
  };
}

Object.assign(globalThis, { stage });
