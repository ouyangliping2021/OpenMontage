/** One absolute film clock for movement, constraints, camera and optical effects. */
import { createComputed, createSignal, tween } from "@revideo/core";
import { Artwork, drawTracks } from "./graphics";
import type { Node, Path, Shape } from "@revideo/2d";
import { clamp, type Timeline, type Pair } from "./world";
import type { Camera } from "./camera";
import {
  evaluator,
  verifySample,
  gain,
  focusBlur,
  type Sample,
} from "./evaluation";
export type { Sample } from "./evaluation";
export type { Timeline } from "./world";

export function timeline(spec: Timeline, canvas: Pair) {
  const [w, h] = canvas;
  const time = createSignal(spec.first);
  const legacyView = createSignal<Camera>([w / 2, h / 2, 1, 0, 0, 1600, 0, 0]);
  const evaluate = evaluator(spec, canvas);
  const frameAtTime = createComputed(() => {
    // A Revideo computed signal can retain its last value if its callback
    // throws. Propagate invalid states explicitly to the export driver.
    try {
      return evaluate(time(), legacyView());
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
      group.position(() => {
        const {
          box: [x, y, a, b],
          pivot: [u, v],
        } = pose();
        return [x + a * u - w / 2, y + b * v - h / 2];
      });
      group.rotation(() => pose().angle);
      group.scale(() => {
        const s = reactive?.channel === "scale" ? 1 + gain(track, time()) : 1;
        return [(pose().box[2] * s) / size[0], (pose().box[3] * s) / size[1]];
      });
      group.zIndex(z);
      group.opacity(() =>
        !sources.has(id) && ((only() && only() !== id) || omit() === id)
          ? 0
          : pose().opacity *
            (reactive?.channel === "opacity" ? clamp(gain(track, time())) : 1),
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
    const state = current();
    verifySample(frame, state);
    return state.poses;
  }
  function isolate(focus?: string, hidden?: string) {
    only(focus ?? "");
    omit(hidden ?? "");
  }
  function seek(at: number) {
    time(at);
    return current().poses;
  }
  return {
    run,
    update,
    isolate,
    focusBlur: (layer: string, base: number) =>
      focusBlur(spec, time(), layer, base),
    seek,
    time,
    current,
    solo: () => !!only(),
  };
}
