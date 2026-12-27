import {
  checkSupports,
  clamp,
  smooth,
  worldAt,
  type Pair,
  type State,
  type Timeline,
  type Track,
} from "./world";
import {
  cameraTrack,
  projectWorld,
  shotProgress,
  type Camera,
  type Pose,
} from "./camera";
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

// Sample by absolute film time. Rendering, blur subframes and QA use identical transforms.
export function evaluator(spec: Timeline, canvas: Pair, vectorFaces = true) {
  const [w, h] = canvas;
  const cameraFor = spec.shot && cameraTrack(spec, canvas);
  return (
    at: number,
    fallback: Camera = [w / 2, h / 2, 1, 0, 0, 1600, 0, 0],
  ) => {
    const world = worldAt(spec, at);
    checkSupports(spec, world, at);
    const camera = cameraFor ? cameraFor(world, at) : fallback;
    const poses = projectWorld(spec, world, camera, at, canvas, vectorFaces);
    return { world, camera, poses };
  };
}
export type Evaluation = ReturnType<ReturnType<typeof evaluator>>;
export function verifySample(
  frame: Sample,
  { camera, world, poses }: Evaluation,
) {
  const at = frame.at!;
  if (frame.cameraCheck) compare("Camera at " + at, camera, frame.cameraCheck);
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
      ...(s.rotation ?? []),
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
}
export function gain(track: Track, at: number) {
  const reactive = track.reactive;

  if (!reactive) return 1;
  const i = (at - reactive.offset) * 60;
  const index = Math.floor(i);
  const a = reactive.envelope[index] ?? 0,
    b = reactive.envelope[index + 1] ?? 0;
  return (a + (b - a) * (i - index)) * reactive.gain;
}
export function focusBlur(
  spec: Timeline,
  at: number,
  layer: string,
  base: number,
) {
  const shot = spec.shot,
    range = shot?.focus_blur?.[layer];
  if (!shot) return base;
  const target = range
    ? range[0] + (range[1] - range[0]) * shotProgress(shot, at)
    : base;
  if (!spec.previous || !shot.blend) return target;
  const prior = spec.previous.focus_blur?.[layer]?.[1] ?? base;
  return prior + (target - prior) * smooth(clamp((at - shot.at) / shot.blend));
}
