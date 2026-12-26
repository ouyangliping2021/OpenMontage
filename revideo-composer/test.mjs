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
