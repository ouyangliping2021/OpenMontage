import { test } from "node:test";
import assert from "node:assert/strict";
import { openStage } from "./render.mjs";

function both(name, check) {
  for (const backend of ["revideo", "pixijs"]) {
    test(backend + " " + name, async () =>
      check(
        await openStage(process.env.CHROMIUM || "/usr/bin/chromium", backend),
      ),
    );
  }
}
both(
  "real nodes: seek determinism, movement, occlusion and focus masks",
  async (stage) => {
    try {
      const disc = (fill) => ({
        size: [40, 40],
        parts: [
          {
            kind: "ellipse",
            fill,
            size: [40, 40],
            light: [0, -1],
            position: [0, 0],
            angle: 0,
            width: 0,
            stroke: "#000000",
            opacity: 1,
            shadow: 0,
          },
        ],
      });
      await stage.setup({
        canvas: [160, 90],
        background: "#ddeeff",
        grain: 0.04,
        objects: { ball: disc("#cc3311"), screen: disc("#008811") },
      });
      const pose = (x, z) => ({
        box: [x, 20, 40, 40],
        pivot: [0.5, 0.5],
        opacity: 1,
        angle: 0,
        z,
        reveal: 1,
      });
      const at = (x) =>
        stage.sample({
          focus: "ball",
          poses: { ball: pose(x, 1), screen: pose(90, 2) },
        });
      const first = await at(10);
      assert.ok(first.fraction > 0.95);
      assert.ok(Math.abs(first.centroid[0] - 30) < 1);
      const covered = await at(90);
      assert.ok(covered.fraction < 0.06);
      assert.notEqual(covered.image, first.image);
      assert.deepEqual(await at(10), first);
    } finally {
      await stage.close();
    }
  },
);

test("volume masks follow face order across objects even when layer indices are fixed", async () => {
  const stage = await openStage(process.env.CHROMIUM || "/usr/bin/chromium");
  try {
    const solid = { spatial: true, parts: [], size: [40, 40] };
    await stage.setup({
      canvas: [160, 90],
      volume: true,
      effects: { middle: { contrast: 1.05 } },
      background: "#ddeeff",
      grain: 0,
      objects: { parcel: solid, panel: solid },
    });
    const face = (order, fill, pad = 0) => ({
      xy: [
        [40 - pad, 20 - pad],
        [80 + pad, 20 - pad],
        [80 + pad, 60 + pad],
        [40 - pad, 60 + pad],
      ],
      order,
      fill,
      light: 1,
      width: 0,
      alpha: 1,
    });
    const frame = (front) =>
      stage.sample({
        focus: "parcel",
        poses: {
          parcel: { z: 1, opacity: 1, paths: [face(front ? 1 : 0, "#cc3311")] },
          panel: {
            z: 2,
            opacity: 1,
            paths: [face(front ? 0 : 1, "#008811", 5)],
          },
        },
      });
    const first = await frame(true);
    assert.ok(first.fraction > 0.95);
    const behind = await frame(false);
    assert.equal(behind.visible, 0);
    assert.deepEqual(await frame(true), first);
  } finally {
    await stage.close();
  }
});

both(
  "native clock drives nodes without per-frame boxes and can seek exact stills",
  async (stage) => {
    try {
      const size = [20, 20];
      const track = {
        id: "ball",
        origin: [20, 45],
        size,
        pivot: [0.5, 0.5],
        depth: 1,
        angle: 0,
        z: 0,
        opacity: 1,
        moves: [
          {
            from: 1,
            to: 2,
            delta: [100, 0],
            turn: 12,
            hop: 0,
            squash: 0,
            scale: 1,
            fade: 0,
            ease: "linear",
          },
        ],
      };
      const setup = {
        canvas: [160, 90],
        background: "#FFFFFF",
        grain: 0,
        timeline: {
          first: 1.25,
          last: 1.75,
          fps: 12,
          still: false,
          tracks: [track],
        },
        objects: {
          ball: {
            size,
            parts: [
              {
                kind: "ellipse",
                fill: "#092844",
                size,
                light: [0, -1],
                position: [0, 0],
                angle: 0,
                width: 0,
                stroke: "#000000",
                opacity: 1,
                shadow: 0,
              },
            ],
          },
        },
      };
      const frame = (at) =>
        stage.sample({ at, poses: {}, camera: [80, 45, 1, 0], focus: "ball" });
      await stage.setup(setup);
      let middle;
      for (let i = 0; i <= 6; i++) {
        const at = 1.25 + i / 12;
        const sample = await frame(at);
        assert.ok(Math.abs(sample.centroid[0] - (20 + 100 * (at - 1))) < 1);
        if (i === 3) middle = sample.image;
      }
      await stage.setup({
        ...setup,
        timeline: { ...setup.timeline, still: true },
      });
      await frame(1.75);
      assert.equal((await frame(1.5)).image, middle);
    } finally {
      await stage.close();
    }
  },
);

both(
  "native layer filters, animated defocus and WebGL bloom change actual pixels without shifting focus",
  async (stage) => {
    try {
      const size = [26, 26];
      const setup = {
        canvas: [220, 120],
        background: "#131738",
        grain: 0,
        objects: {
          disc: {
            size,
            layer: "middle",
            parts: [
              {
                kind: "ellipse",
                size,
                fill: "#fff5aa",
                light: [0, -1],
                position: [0, 0],
                width: 0,
                stroke: "#000000",
                opacity: 1,
                shadow: 0,
                angle: 0,
              },
            ],
          },
        },
        timeline: {
          still: true,
          fps: 24,
          first: 0,
          last: 1,
          start: 0,
          end: 1,
          shot: {
            at: 0,
            until: 1,
            center: [110, 60],
            offset: [0, 0],
            zoom: 1,
            angle: 0,
            pitch: 0,
            distance: 1600,
            shake: 0,
            keep: [],
            focus_blur: { middle: [0, 6] },
          },
          tracks: [
            {
              id: "disc",
              origin: [157, 63],
              pivot: [0.5, 0.5],
              size,
              angle: 0,
              depth: 1,
              z: 0,
              opacity: 1,
              moves: [],
            },
          ],
        },
      };
      const sample = (at) => stage.sample({ at, poses: {}, focus: "disc" });
      await stage.setup(setup);
      const sharp = await sample(0);
      const blurred = await sample(1);
      assert.notEqual(sharp.image, blurred.image);
      assert.ok(blurred.area > sharp.area);
      assert.deepEqual(await sample(0), sharp);
      await stage.setup({
        ...setup,
        effects: { middle: { bloom: 1.2, radius: 16 } },
      });
      const glow = await sample(0);
      assert.notEqual(glow.image, sharp.image);
      assert.ok(glow.visible > sharp.visible);
      assert.ok(Math.abs(glow.centroid[0] - 156.5) < 1);
      await sample(1);
      assert.deepEqual(await sample(0), glow);
      await stage.setup({ ...setup, effects: { far: { brightness: 0.5 } } });
      assert.equal((await sample(0)).image, sharp.image);
    } finally {
      await stage.close();
    }
  },
);

both(
  "crossing solids split at contact and an invalid seek cannot replay a cached pose",
  async (stage) => {
    try {
      const solid = (id, z, tilt, fill, moves = []) => ({
        id,
        z,
        origin: [80, 45],
        pivot: [0.5, 0.5],
        size: [80, 40],
        worldDepth: 0,
        angle: 0,
        opacity: 1,
        moves,
        mesh: [
          {
            vertices: [
              [-40, -20, -tilt],
              [40, -20, tilt],
              [40, 20, tilt],
              [-40, 20, -tilt],
            ],
            light: 1,
            alpha: 1,
            fill,
          },
        ],
      });
      const advance = {
        from: 0,
        to: 1,
        delta: [0, 0],
        depth_delta: 48,
        ease: "linear",
        turn: 0,
        hop: 0,
        squash: 0,
        scale: 1,
        fade: 0,
      };
      const art = { spatial: true, parts: [], size: [80, 40] };
      const sample = (at) => stage.sample({ at, poses: {}, focus: "tilted" });
      for (const z of [-1, 1]) {
        await stage.setup({
          canvas: [160, 90],
          volume: true,
          background: "#ffffff",
          grain: 0,
          objects: { tilted: art, wall: art },
          timeline: {
            first: 0,
            last: 1,
            fps: 24,
            still: true,
            depthRange: [-30, 30],
            tracks: [
              solid("tilted", z, 20, "#ee3300", [advance]),
              solid("wall", 0, 0, "#112288"),
            ],
          },
        });
        const crossing = await sample(0);
        assert.ok(Math.abs(crossing.fraction - 0.5) < 0.04);
        assert.ok(Math.abs(crossing.centroid[0] - 100) < 2);
        assert.ok((await sample(0.5)).fraction > 0.98);
        await assert.rejects(sample(1), /pivot outside depth range/);
        assert.deepEqual(await sample(0), crossing);
      }
    } finally {
      await stage.close();
    }
  },
);

both(
  "directed graphics preserve masks, subframes, clipped cuts and deterministic emitters",
  async (stage) => {
    const size = [48, 32],
      canvas = [200, 120];
    const shape = {
      kind: "rect",
      size,
      fill: "#f19539",
      light: [0, -1],
      position: [0, 0],
      width: 0,
      stroke: "#204050",
      opacity: 1,
      shadow: 0,
      angle: 0,
    };
    const move = {
      from: 0,
      to: 1,
      delta: [120, 0],
      ease: "linear",
      turn: 0,
      scale: 1,
      fade: 0,
      squash: 0,
      hop: 0,
    };
    const track = {
      id: "body",
      size,
      angle: 0,
      opacity: 1,
      origin: [40, 60],
      depth: 1,
      pivot: [0.5, 0.5],
      moves: [move],
      z: 1,
    };
    const shot = {
      at: 0,
      until: 1,
      center: [100, 60],
      offset: [0, 0],
      zoom: 1,
      angle: 0,
      pitch: 0,
      distance: 1600,
      shake: 0,
      keep: [],
    };
    const timeline = {
      first: 0,
      last: 1,
      start: 0,
      end: 1,
      still: true,
      fps: 12,
      shot,
      tracks: [track],
    };
    const art = { size, parts: [shape] };
    const base = {
      canvas,
      background: "#142331",
      objects: { body: art },
      timeline,
    };
    const sample = (at) => stage.sample({ at, poses: {}, focus: "body" });
    try {
      await stage.setup(base);
      const normal = await sample(0.5);
      const masked = {
        ...base,
        objects: { body: art, gate: art },
        timeline: {
          ...timeline,
          tracks: [
            { ...track, matte: "gate" },
            { ...track, id: "gate", origin: [124, 60], moves: [], z: 2 },
          ],
        },
      };
      await stage.setup(masked);
      const half = await sample(0.5);
      assert.ok(
        half.area > normal.area * 0.45 && half.area < normal.area * 0.55,
      );
      assert.ok(half.centroid[0] > 110);
      assert.equal((await sample(0)).area, 0);
      assert.deepEqual(await sample(0.5), half);
      await stage.setup({
        ...base,
        timeline: {
          ...timeline,
          tracks: [{ ...track, clip: "M-24 -16H0V16H-24Z" }],
        },
      });
      assert.ok((await sample(0.5)).centroid[0] < 90);
      await stage.setup({ ...base, shutter: { samples: 5, angle: 360 } });
      const blurred = await sample(0.5);
      assert.notEqual(blurred.image, normal.image);
      assert.ok(Math.abs(blurred.centroid[0] - normal.centroid[0]) < 1);
      await sample(0.9);
      assert.deepEqual(await sample(0.5), blurred);
      for (const shape of ["disc", "trail", "confetti", "spark"]) {
        const emitter = {
          seed: 21,
          count: 25,
          lifetime: 1,
          duration: 0.4,
          offset: 0,
          anchor: [0.5, 0],
          speed: [55, 80],
          direction: -90,
          spread: 60,
          gravity: 20,
          turbulence: 4,
          size: [3, 7],
          colors: ["#ffeeaa"],
          shape,
        };
        await stage.setup({
          ...base,
          timeline: {
            ...timeline,
            tracks: [{ ...track, moves: [{ ...move, emitter }] }],
          },
        });
        const burst = await sample(0.5);
        assert.notEqual(burst.image, normal.image);
        await sample(0.8);
        assert.deepEqual(await sample(0.5), burst);
      }
      for (const kind of ["iris", "wipe", "mask", "shape_match"]) {
        const transition = {
          kind,
          duration: 1,
          center: [0.5, 0.5],
          direction: "right",
          path: "M-1 0L0 -1L1 0L0 1Z",
          source: "body",
          target: "body",
        };
        await stage.setup({
          ...base,
          previous: { ...base, background: "#bb1033" },
          timeline: { ...timeline, shot: { ...shot, transition } },
        });
        const start = await sample(0),
          during = await sample(0.2);
        assert.notEqual(start.image, during.image);
        assert.notEqual(during.image, (await sample(1)).image);
        assert.deepEqual(await sample(0.2), during);
        if (kind === "wipe") assert.equal(start.visible, 0);
      }
    } finally {
      await stage.close();
    }
  },
);
