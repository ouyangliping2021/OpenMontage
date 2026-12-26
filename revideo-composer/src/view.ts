import { grade, transition, type Lut } from "./composite";
import type { Pose } from "./camera";
import { Artwork, surface } from "./graphics";
import { particles } from "./particles";
import { timeline, type Timeline, type Sample } from "./timeline";
import { effectLayer, bloomShader, type Effects, type Layer } from "./effects";
import type { Face } from "./visibility";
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
  createSignal,
  startScene,
  endScene,
  startPlayback,
  endPlayback,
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
  shadow_color?: string;
  dash?: number[];
  gradient?: {
    kind: "linear" | "radial";
    start: Pair;
    end: Pair;
    radius: number;
    stops: { offset: number; color: string }[];
  };
};
type ObjectArt = {
  size: Pair;
  parts: Part[];
  spatial?: boolean;
  layer?: Layer;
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
type Setup = {
  shutter?: { samples: number; angle: number };
  previous?: Setup;
  transparent?: boolean;
  supersample?: number;
  vignette?: number;
  lut?: Lut;
  effects?: Partial<Record<Layer, Effects>>;
  timeline?: Timeline;
  volume?: boolean;
  canvas: Pair;
  background: string;
  grain: number;
  objects: Record<string, ObjectArt>;
};
function shape(part: Part) {
  const h = part.size[1] / 2;
  const [dx, dy] = part.light;
  const gradient = part.gradient;
  const fill = gradient
    ? new Gradient({
        type: gradient.kind,
        from: gradient.start,
        to: gradient.end,
        fromRadius: 0,
        toRadius: gradient.radius,
        stops: gradient.stops,
      })
    : part.shade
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
    shadowColor: part.shadow_color ?? "#10203644",
    lineDash: part.dash ?? [],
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

async function stage(
  setup: Setup,
): Promise<
  ((frame: Sample) => Promise<unknown>) & {
    canvas: HTMLCanvasElement;
    pose: (id: string) => Pose | undefined;
    dispose: () => void;
  }
> {
  const [w, h] = setup.canvas;
  const canvas = document.createElement("canvas");
  canvas.width = w;
  canvas.height = h;
  const ctx = canvas.getContext("2d", { willReadFrequently: true })!;
  const scale = setup.supersample ?? 1;
  const raster = scale > 1 ? surface(w * scale, h * scale) : ctx;
  const shutter = setup.shutter;
  const accumulation = shutter ? surface(w, h) : null;
  const fx = setup.timeline?.shot?.transition;
  let previous: HTMLCanvasElement | undefined, sourceBox: number[] | undefined;
  if (setup.previous && fx) {
    const source = await stage(setup.previous);
    try {
      await source({ at: setup.previous.timeline!.first, poses: {} });
      previous = source.canvas;
      if (fx.source) sourceBox = source.pose(fx.source)?.box;
    } finally {
      source.dispose();
    }
  }
  const grain = setup.grain && paper(ctx, setup.grain);
  const groups = new Map<string, Node>();
  const paths = new Map<string, Path[]>();
  const animator = setup.timeline && timeline(setup.timeline, setup.canvas);
  const renderPass = createSignal(0);
  let volume: Projection | undefined;
  const description = makeScene2D("OpenMontage", function* (view) {
    const planes = new Map<Layer, Node>();
    if (
      Object.keys(setup.effects ?? {}).length ||
      Object.keys(setup.timeline?.shot?.focus_blur ?? {}).length ||
      Object.keys(setup.timeline?.previous?.focus_blur ?? {}).length
    ) {
      for (const name of ["far", "middle", "near"] as const) {
        const fx = setup.effects?.[name] ?? {};
        const group = effectLayer(
          setup.canvas,
          planes.size,
          renderPass,
          fx,
          () => animator?.focusBlur(name, fx.blur ?? 0) ?? fx.blur ?? 0,
        );
        planes.set(name, group);
        view.add(group);
      }
    }
    if (setup.volume) {
      volume = new Projection({ position: [-w / 2, -h / 2] });
      (planes.get("middle") ?? view).add(volume);
    }
    for (const [id, art] of Object.entries(setup.objects)) {
      const parent = planes.get(art.layer ?? "middle") ?? view;
      const track = setup.timeline?.tracks.find((t) => t.id === id);
      if (track && animator)
        for (const m of track.moves) {
          if (m.emitter)
            parent.add(
              particles(
                setup.timeline!,
                track,
                m,
                setup.canvas,
                animator.time,
                () => animator.current().camera,
                animator.solo,
              ),
            );
        }
      if (art.spatial) {
        if (volume) continue;
        const projection = new Projection({ position: [-w / 2, -h / 2] });
        groups.set(id, projection);
        parent.add(projection);
        continue;
      }
      const layers = art.parts.map(shape);
      paths.set(
        id,
        layers.filter((p): p is Path => p instanceof Path),
      );
      const group =
        track && animator
          ? new Artwork(
              layers,
              track,
              () => animator.current().poses[id].reveal,
            )
          : new Node({ children: layers });
      groups.set(id, group);
      parent.add(group);
    }
    if (animator) yield* animator.run(groups, paths);
    else yield;
  });
  const playback = new PlaybackManager();
  playback.fps = setup.timeline?.fps ?? 30;
  const logger = new Logger();
  const sharedWebGLContext = new SharedWebGLContext(logger);
  const hasBloom = Object.values(setup.effects ?? {}).some(
    (effect) => !!effect.bloom,
  );
  const scene = new description.klass({
    experimentalFeatures: hasBloom,
    ...description,
    logger,
    playback: new PlaybackStatus(playback),
    size: new Vector2(w, h),
    resolutionScale: scale,
    sharedWebGLContext,
  });
  if (hasBloom) {
    try {
      scene.shaders.getGL();
      if (!scene.shaders.getProgram(bloomShader))
        throw Error("Bloom program did not link");
    } catch (error) {
      sharedWebGLContext.dispose();
      throw Error("Bloom requires Chromium WebGL2: " + error);
    }
  }
  await scene.reset();

  // Revideo 0.11's scene.execute pops the scene stack before asynchronous
  // cached nodes call shaderCanvas. Keep it live through the whole pass.
  async function render() {
    renderPass(renderPass() + 1);
    startScene(scene);
    startPlayback(scene.playback);
    try {
      await scene.render(raster);
      if (scale > 1) {
        ctx.clearRect(0, 0, w, h);
        ctx.imageSmoothingQuality = "high";
        ctx.drawImage(raster.canvas, 0, 0, w, h);
      }
    } finally {
      endPlayback(scene.playback);
      endScene(scene);
    }
  }
  const paint = async (frame: Sample) => {
    const { focus } = frame;
    let poses = animator
      ? await animator.update(frame, () => scene.next())
      : frame.poses;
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
        if (animator && !(group instanceof Projection)) continue;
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
    async function composite(only?: string, omit?: string) {
      if (shutter && animator && accumulation) {
        const at = frame.at!;
        const shot = setup.timeline!.shot!;
        const exposure = shutter.angle / 360 / setup.timeline!.fps;
        accumulation.clearRect(0, 0, w, h);
        accumulation.globalCompositeOperation = "lighter";
        accumulation.globalAlpha = 1 / shutter.samples;
        try {
          for (let i = 0; i < shutter.samples; i++) {
            const t = at + ((i + 0.5) / shutter.samples - 0.5) * exposure;
            poses = animator.seek(
              Math.max(shot.at, Math.min(shot.until - 1e-9, t)),
            );
            apply(only, omit);
            await render();
            accumulation.drawImage(canvas, 0, 0);
          }
        } finally {
          poses = animator.seek(at);
        }
        ctx.clearRect(0, 0, w, h);
        ctx.drawImage(accumulation.canvas, 0, 0);
      } else {
        apply(only, omit);
        await render();
      }
      if (!only && !setup.transparent) backdrop();
      if (!only) grade(ctx, setup.vignette ?? 0, setup.lut);
      if (fx && previous)
        transition(
          ctx,
          fx,
          frame.at! - setup.timeline!.shot!.at,
          previous,
          sourceBox,
          poses,
          !!only,
        );
    }
    await composite();
    const rgb = focus && ctx.getImageData(0, 0, w, h).data;
    if (grain) {
      ctx.save();
      if (setup.transparent) ctx.globalCompositeOperation = "source-atop";
      ctx.fillStyle = grain;
      ctx.fillRect(0, 0, w, h);
      ctx.restore();
    }
    const encode = () => canvas.toDataURL("image/png").split(",")[1];
    const image = encode();
    if (!focus || !rgb) return { image };
    // Compare the real composite with/without focus. This measures lost contrast
    // as well as occlusion, which geometric intersections alone cannot detect.
    await composite(undefined, focus);
    const under = ctx.getImageData(0, 0, w, h).data;
    await composite(focus);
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
        Math.abs(rgb[i + 2] - under[i + 2]) +
        Math.abs(rgb[i + 3] - under[i + 3]);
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
  return Object.assign(paint, {
    canvas,
    pose: (id: string): Pose | undefined => animator?.current().poses[id],
    dispose: () => sharedWebGLContext.dispose(),
  });
}

Object.assign(globalThis, { stage });
