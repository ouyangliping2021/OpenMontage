# Auto animation from an empty canvas

> For Auto 1.5 with `runtime: revideo`, follow the [Revideo workflow](../docs/revideo.md).
> Use it for original vector scenes driven by world-space actions and reactions.
> Select `revideo_compose` explicitly. Its events, source binding and render commands
> replace the browser and React entry instructions below.


When the assignment has `artwork.per_scene`, follow this sequence in both Standard and Pro. For plan 1.5 the first stage that constructs the animation owns the visual workflow.
Read `artwork.stage` and `artwork.role`. The owner can be build, a custom stage or compose.
Finish narration, measured audio timing and any style gate first. Limit preparation
to planning and still studies (outputs style_frames, style_frame, visual_style or frame_design).
Store studies outside composition/ and input footage in assets/. A separate compose
step exports the accepted build unchanged. Frozen 1.4 films retain their original
compose workflow without subjects, actions, sources or master reuse. The CLI stores evidence and validates dependencies. The author must draw, inspect and correct the film. Keep the scheduled assessments together, one dispatch per role. Leave existing footage edits on their assigned path.

Use `python -m lib.production start ID` when the owner becomes current. Hand off the returned director task
verbatim, also stored in artifacts/director.json. Never delegate an advance full build.
Submit each phase as soon as it is done. For independent review freeze the criteria before production. Read `python -m lib.production status ID --brief` to resume at `visual.next`. Run each step as `python -m lib.production visual ID PHASE INPUT.yaml`. JSON or standard input (`-`) also works. Media and source paths in inputs are project relative.

## Author in order

[Sample inputs](../examples/visual-direction/steps) and [worked example](auto-visual-review.zh-CN.md) show a silent lever demonstration. Design a new world for each brief. Keep the same IDs across the whole film. Think in film seconds, including for later scenes.

1. **scenes**. Plan the entire film before drawing keyframes. Use the canonical scene_plan schema, including a visible event in description and the inference in shot_intent. Start at zero, use consecutive nonempty windows and cover the duration. Use any approved upstream scene_plan unchanged. The saved artifacts/scene_plan.json links every ID to its design.
2. **direction**. Establish a shared palette, shape language, materials and lighting in artifacts/art_direction.json. Decide what must survive a change of viewpoint or scale.
3. **sets**. For each ID invent a world and its functional objects. List the primary object IDs in `subjects`, excluding decoration and labels. Describe each object's job, distinctive silhouette, construction, texture and physical support. A setting should make the action possible. Account for depth, foreground occlusion and contact surfaces where relevant.
4. **layout**. For each scene give a camera, clearances and placements for every object. Use z order and pixel boxes [left, top, width, height] on the planned canvas (default 1920×1080). Leave space for the action, supporting graphics and exits.
5. **staging**. Specify continuity and 3–24 ordered beats per scene. Include anticipation, contact or the turning point, and a readable result. For each beat specify at, focus object, action, cue guiding the eye and resulting state. Check the focus without labels. For a continuous camera handoff list object IDs
   in `carry` to match the previous end pose exactly. Leave it empty across a cut.
6. **motion**. Define moving object tracks. Use a normalized pivot, constraint and one pose per beat beginning at the layout box. Set box, unwrapped angle in degrees, opacity and outgoing ease (linear, in, out, smooth or hold). Describe how momentum, contact, secondary motion and settling work. Declare actions as described below. Inspect the returned layout sheets and occlusion warnings. Resolve problems at the earliest affected phase.
7. **keyframes**. Read artifacts/scenes/ID.json. The compiled board, tracks, direction, camera and continuity drive the shot. Use lib.visual_workflow.pose_at(scene, film_seconds) or implement equivalent sampling in the chosen renderer. Draw actual finished artwork at each beat before building the full animation. Provide a list of full-resolution still paths per scene in beat order. Keep a separate file per beat. Layout boxes are planning aids only.
8. **inspect**. Open the stills at full size and at thumbnail scale. Check silhouette, light, depth, sight lines, tangencies and contact. Repair defects and resubmit changed inputs. Record one concrete finding and decision per scene as a mapping from scene ID to text.
9. **sources**. Only now author the production entry. Inspect releases artifacts/visual/timeline.js and timeline.json. Use the JS sampler or Python pose_at in the entry. Submit `{entry: composition/index.html, sources: [composition/index.html, assets/mix.wav]}` with all local dependencies. Composition code and SVG are included automatically. For a split build return the matching project-relative composition.entry.
10. **preview**. Render the whole timeline at the planned aspect. Pass `visual_purpose: preview` to managed tools. Submit `{video: renders/preview.mp4}`. To deliver that exact file use full resolution, final audio and `master: true` now. The CLI compares decoded frames with stills and samples primary motion.
11. **ready**. Watch the preview at speed and muted. Inspect the hardest handoff frame by frame. Check continuity across cuts. Record each scene's remaining risk, visible evidence and decision as a mapping from ID to text. Fix any problems before proceeding.

## Plan and test visible actions

Each motion scene needs at least one action. Use zero-based inclusive beat indices.
Name a tracked subject in focus during this interval. Describe cause and effect.
Select stable, distinctive patches of the actual illustration. Coordinates are
normalized within the unrotated box. Never add markers to the picture. For
rotation use two landmarks at least 0.25 apart in local coordinates. Choose a
moving interval without holds and a preview rate that resolves the movement.

```yaml
actions:
  - subject: leg
    cause: The vehicle finishes its descent.
    effect: The foot meets the pad.
    start: 1
    end: 2
    landmarks:
      - {uv: [0.5, 0.9], color: "#ea7135"}
    relation:
      kind: contact
      target: pad
      anchor: [0.5, 1]
      target_anchor: [0.3, 0]
      target_color: "#304554"
```

Use a relation for physical contact or separation. Anchors must meet within two
canvas pixels for contact or move at least four pixels farther apart for separate.
The first landmark color must also appear at the subject's contact surface.
The checker looks near predicted locations at beats and intermediate video frames.
It can miss incorrect motion elsewhere or reject a tiny, obscured or changing patch.
Check the whole picture and revise from the first bad phase.

For SVG load the generated timeline.js (copy it unchanged beside the entry if
the renderer confines URLs). In the seek callback call
`OMTimeline.place(group, OMTimeline.sample("s1", seconds).leg, 80, 160)`
for an 80 by 160 local drawing. In Python read the timeline.json scene map and
call `pose_at(scenes["s1"], seconds)`. Use absolute film seconds in both cases.

## Render and inspect

After ready submit the build if separate and start compose. Render a fresh
full-resolution export. For an accepted master use the original path directly.
A renamed copy of a draft is rejected. Run `python -m lib.production visual ID proof renders/cut.mp4` per output. Open every returned sheet and inspect playback. Save the [author study](../skills/meta/adaptive-production.md#making-the-picture) for each scene under its exact output path, then scene ID. For local delivery use render_report.metadata.artwork. For scheduled viewing or review pass artwork to run.submit. A passing independent visual criterion must cite an exact sampled time for each scene in each version.

Before submission, resubmit a changed phase to invalidate its successors. For example, changes to the animation source require resubmitting sources, a new preview and ready check. A changed silhouette also requires new stills. Keep prior proof IDs for corrections. Never edit sealed records or rerun an assessment to repair an author's omission.

After completion `status ID --brief` identifies each delivered path and SHA-256. File hashes, sequence and media times protect against stale submissions. Thumbnail differences and intermediate frames are approximate checks. A small movement can be missed and irrelevant movement can pass. The CLI cannot evaluate composition, verify that the author looked at an image or control unrelated shell processes. Inspect the actual pictures.
