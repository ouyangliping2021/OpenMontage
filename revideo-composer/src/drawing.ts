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

export function drawing(
  spec: Timeline,
  track: Track,
  part: number,
  time: () => number,
) {
  const keys: { m: Move; d: Drawing }[] = [];
  for (const m of [...track.moves].sort((a, b) => a.from - b.from)) {
    for (const d of m.drawing ?? []) if (d.part === part) keys.push({ m, d });
  }
  const progress = (m: Move) =>
    clamp(ease(moveTime(time(), m), m.ease || spec.ease, spec, m));
  function channel(
    property: "trim_start" | "trim_end" | "dash_offset" | "stroke_width",
  ) {
    const curve = keys.filter(({ d }) => d[property]);
    if (!curve.length) return undefined;
    return () => {
      let key = curve[0];
      for (const k of curve) if (k.m.from <= time()) key = k;
      const [a, b] = key.d[property]!;
      return a + (b - a) * progress(key.m);
    };
  }
  const shape = keys.some(({ d }) => d.morph)
    ? (initial: string) => {
        let path = initial;
        for (const { m, d } of keys) {
          if (!d.morph) continue;
          if (time() < m.from) break;
          path = morph(path, d.morph, progress(m));
        }
        return path;
      }
    : undefined;
  return {
    start: channel("trim_start"),
    end: channel("trim_end"),
    offset: channel("dash_offset"),
    width: channel("stroke_width"),
    shape,
  };
}
