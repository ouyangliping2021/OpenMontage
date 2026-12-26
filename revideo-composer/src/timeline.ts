/** One absolute film clock for movement, constraints, camera and optical effects. */
import { createComputed, createSignal, tween } from "@revideo/core";
import { Artwork, drawTracks } from "./graphics";
import type { Node, Path, Shape } from "@revideo/2d";
import {
  checkSupports,
  clamp,
  smooth,
  worldAt,
  type Pair,
  type State,
  type Timeline,
} from "./world";
import {
  cameraTrack,
  projectWorld,
  shotProgress,
  type Camera,
  type Pose,
} from "./camera";
export type { Timeline } from "./world";

export type Sample = {
  at?: number;
  poses: Record<string, Pose>;
  focus?: string;
  camera?: [number, number, number, number];
  check?: Record<string, Pose>;
  worldCheck?: Record<string, State>;
  cameraCheck?: Camera;
};

function compare(label: string, actual: number[], expected: number[]) {
  const index = expected.findIndex((v, i) => !(Math.abs(v - actual[i]) < 1e-4));
  if (index >= 0)
    throw Error(
      label +
        " diverged at component " +
        index +
        ": " +
        actual[index] +
        " vs " +
        expected[index],
    );
}

export function timeline(spec: Timeline, canvas: Pair) {
  const [w, h] = canvas;
  const time = createSignal(spec.first);
  const legacyView = createSignal<Camera>([w / 2, h / 2, 1, 0, 0, 1600, 0, 0]);
  const evaluateCamera = spec.shot && cameraTrack(spec, canvas);
  const frameAtTime = createComputed(() => {
    // A Revideo computed signal can retain its last value if its callback
    // throws. Propagate invalid states explicitly to the export driver.
    try {
      const at = time();
      const world = worldAt(spec, at);
      checkSupports(spec, world, at);
      const camera = evaluateCamera ? evaluateCamera(world, at) : legacyView();
      return {
        world,
        camera,
        poses: projectWorld(spec, world, camera, at, canvas),
      };
    } catch (error) {
      return error instanceof Error ? error : new Error(String(error));
    }
  });
  function current() {
    const frame = frameAtTime();
    if (frame instanceof Error) throw frame;
    return frame;
  }
  const only = createSignal(""),
    omit = createSignal("");
  function* run(groups: Map<string, Node>, paths: Map<string, Path[]>) {
    const sources = new Set(spec.tracks.map((t) => t.matte).filter(Boolean));
    for (const track of spec.tracks) {
      const { id, size, z, worldDepth } = track;
      if (worldDepth != null) continue;
      const group = groups.get(id)!;
      const pose = () => current().poses[id];
      const reactive = track.reactive;
      const gain = () => {
        if (!reactive) return 1;
        const i = (time() - reactive.offset) * 60;
        const index = Math.floor(i);
        const a = reactive.envelope[index] ?? 0,
          b = reactive.envelope[index + 1] ?? 0;
        return (a + (b - a) * (i - index)) * reactive.gain;
      };
      group.position(() => {
        const {
          box: [x, y, a, b],
          pivot: [u, v],
        } = pose();
        return [x + a * u - w / 2, y + b * v - h / 2];
      });
      group.rotation(() => pose().angle);
      group.scale(() => {
        const s = reactive?.channel === "scale" ? 1 + gain() : 1;
        return [(pose().box[2] * s) / size[0], (pose().box[3] * s) / size[1]];
      });
      group.zIndex(z);
      group.opacity(() =>
        !sources.has(id) && ((only() && only() !== id) || omit() === id)
          ? 0
          : pose().opacity *
            (reactive?.channel === "opacity" ? clamp(gain()) : 1),
      );
      for (const path of paths.get(id)!) path.end(() => pose().reveal);
      if (group instanceof Artwork) {
        group.sourceOnly = sources.has(id);
        if (track.matte) group.matte = groups.get(track.matte) as Artwork;
        drawTracks(spec, track, group.children() as Shape[], time);
      }
    }
    if (!spec.still && spec.last > spec.first) {
      yield* tween(spec.last - spec.first, (_, elapsed) => {
        // Snap elapsed time to the frame grid to keep exact contact inequalities at cuts.
        time(Math.round((spec.first + elapsed) * spec.fps) / spec.fps);
      });
    }
    yield;
  }

  async function update(frame: Sample, next: () => Promise<unknown>) {
    const at = frame.at!;
    if (frame.camera) legacyView([...frame.camera, 0, 1600, 0, 0]);
    if (spec.still) time(at);
    else if (at > time() + 1e-6) await next();
    if (Math.abs(time() - at) > 1e-6)
      throw Error("Revideo clock diverged at " + at + " got " + time());
    const { world, camera, poses } = current();
    if (frame.cameraCheck)
      compare("Camera at " + at, camera, frame.cameraCheck);
    for (const [id, expected] of Object.entries(frame.worldCheck ?? {})) {
      const values = (s: State) => [
        s.x,
        s.y,
        s.depth,
        s.sx,
        s.sy,
        s.angle,
        s.scale,
        s.opacity,
        s.reveal,
      ];
      compare(
        id + " world at " + at,
        values(world.get(id)!.state),
        values(expected),
      );
    }
    for (const [id, expected] of Object.entries(frame.check ?? {})) {
      const values = (s: Pose) => [
        ...s.box,
        s.angle,
        s.opacity,
        s.reveal,
        ...(s.quad?.flat() ?? []),
      ];
      compare(id + " screen at " + at, values(poses[id]), values(expected));
    }
    return poses;
  }
  function isolate(focus?: string, hidden?: string) {
    only(focus ?? "");
    omit(hidden ?? "");
  }
  function focusBlur(layer: string, base: number) {
    const shot = spec.shot,
      range = shot?.focus_blur?.[layer];
    if (!shot) return base;
    const target = range
      ? range[0] + (range[1] - range[0]) * shotProgress(shot, time())
      : base;
    if (!spec.previous || !shot.blend) return target;
    const prior = spec.previous.focus_blur?.[layer]?.[1] ?? base;
    return (
      prior + (target - prior) * smooth(clamp((time() - shot.at) / shot.blend))
    );
  }
  function seek(at: number) {
    time(at);
    return current().poses;
  }
  return {
    run,
    update,
    isolate,
    focusBlur,
    seek,
    time,
    current,
    solo: () => !!only(),
  };
}
