import { test } from "node:test";
import assert from "node:assert/strict";
import { openStage } from "./render.mjs";

test("real Revideo nodes: seek determinism, movement, occlusion and focus masks", async () => {
  const stage = await openStage(process.env.CHROMIUM || "/usr/bin/chromium");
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
});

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
      xy: [[40-pad, 20-pad], [80+pad, 20-pad], [80+pad, 60+pad], [40-pad, 60+pad]],
      order, fill, light: 1, width: 0, alpha: 1,
    });
    const frame = (front) => stage.sample({
      focus: "parcel",
      poses: {
        parcel: { z: 1, opacity: 1, paths: [face(front ? 1 : 0, "#cc3311")] },
        panel: { z: 2, opacity: 1, paths: [face(front ? 0 : 1, "#008811", 5)] },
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

test("native clock drives nodes without per-frame boxes and can seek exact stills", async () => {
  const stage = await openStage(process.env.CHROMIUM || "/usr/bin/chromium");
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
});

test("native layer filters, animated defocus and WebGL bloom change actual pixels without shifting focus", async () => {
  const stage = await openStage(process.env.CHROMIUM || "/usr/bin/chromium");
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
});

test("crossing solids split at contact and an invalid seek cannot replay a cached pose", async () => {
  const stage = await openStage(process.env.CHROMIUM || "/usr/bin/chromium");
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
});
