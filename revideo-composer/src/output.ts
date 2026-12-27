import { grade, transition, type Lut } from "./composite";
import { surface } from "./drawing";
import type { Pose } from "./camera";
import type { Evaluation, Sample } from "./evaluation";
import type { Timeline } from "./world";
import type { Layer, Effects } from "./effects";
type Pair = [number, number];
export type Part = {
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
export type Setup = {
  models?: Record<string, import("./pixiModel").Bundle>;
  lighting?: import("./pixiPbr").Lighting;
  textures?: Record<string, string>;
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

type Backend = {
  update: (frame: Sample) => Promise<Record<string, Pose>>;
  seek?: (at: number) => Record<string, Pose>;
  current?: () => Evaluation;
  inspect3d?: (id: string) => unknown;
  draw: (
    poses: Record<string, Pose>,
    only?: string,
    omit?: string,
  ) => Promise<void>;
  dispose: () => void;
};
type Factory = (
  setup: Setup,
  raster: CanvasRenderingContext2D,
) => Promise<Backend>;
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

export async function stage(
  factory: Factory,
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
    const source = await stage(factory, setup.previous);
    try {
      await source({ at: setup.previous.timeline!.first, poses: {} });
      previous = source.canvas;
      if (fx.source) sourceBox = source.pose(fx.source)?.box;
    } finally {
      source.dispose();
    }
  }
  const grain = setup.grain && paper(ctx, setup.grain);

  const backend = await factory(setup, raster);
  async function render(
    poses: Record<string, Pose>,
    only?: string,
    omit?: string,
  ) {
    await backend.draw(poses, only, omit);
    if (scale > 1) {
      ctx.clearRect(0, 0, w, h);
      ctx.imageSmoothingQuality = "high";
      ctx.drawImage(raster.canvas, 0, 0, w, h);
    }
  }
  const paint = async (frame: Sample) => {
    const { focus } = frame;
    let poses = await backend.update(frame);
    const backdrop = () => {
      ctx.save();
      ctx.globalCompositeOperation = "destination-over";
      ctx.fillStyle = setup.background;
      ctx.fillRect(0, 0, w, h);
      ctx.restore();
    };
    async function composite(only?: string, omit?: string) {
      if (shutter && backend.seek && accumulation) {
        const at = frame.at!;
        const shot = setup.timeline!.shot!;
        const exposure = shutter.angle / 360 / setup.timeline!.fps;
        accumulation.clearRect(0, 0, w, h);
        accumulation.globalCompositeOperation = "lighter";
        accumulation.globalAlpha = 1 / shutter.samples;
        try {
          for (let i = 0; i < shutter.samples; i++) {
            const t = at + ((i + 0.5) / shutter.samples - 0.5) * exposure;
            poses = backend.seek(
              Math.max(shot.at, Math.min(shot.until - 1e-9, t)),
            );

            await render(poses, only, omit);
            accumulation.drawImage(canvas, 0, 0);
          }
        } finally {
          poses = backend.seek(at);
        }
        ctx.clearRect(0, 0, w, h);
        ctx.drawImage(accumulation.canvas, 0, 0);
      } else {
        await render(poses, only, omit);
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
      sy = 0,
      left = w,
      right = -1,
      top = h,
      bottom = -1;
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
      const x = (i / 4) % w,
        y = Math.floor(i / 4 / w);
      sx += x;
      sy += y;
      left = Math.min(left, x);
      right = Math.max(right, x);
      top = Math.min(top, y);
      bottom = Math.max(bottom, y);
    }
    ctx.putImageData(solo, 0, 0);
    return {
      image,
      mask: encode(),
      ...(backend.current && {
        camera: backend.current().camera,
        subject: poses[focus]?.box,
        world: backend.current().world.get(focus)?.state,
      }),
      focus,
      area,
      visible,
      fraction: visible / Math.max(1, area),
      visibleBounds: visible
        ? [left, top, right - left + 1, bottom - top + 1]
        : null,
      native3d: backend.inspect3d?.(focus),
      centroid: visible ? [sx / visible, sy / visible] : null,
    };
  };
  return Object.assign(paint, {
    canvas,

    pose: (id: string) => backend.current?.().poses[id],
    dispose: backend.dispose,
  });
}
