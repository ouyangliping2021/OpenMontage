# Auto animation from an empty canvas

When the assignment has `artwork.per_scene`, follow this sequence in both Standard and Pro. One author does the work inside compose. The CLI stores evidence and validates dependencies. The author must draw, inspect and correct the film. Keep the scheduled assessments together, one dispatch per role. Leave existing footage edits on their assigned path.

Use `python -m lib.production start ID` at the beginning of compose. For independent review freeze the criteria before production. Read `python -m lib.production status ID --brief` to resume at `visual.next`. Run each step as `python -m lib.production visual ID PHASE INPUT.yaml`. JSON or standard input (`-`) also works. Media and source paths in inputs are project relative.

## Author in order

[Sample inputs](../examples/visual-direction/steps) and [worked example](auto-visual-review.zh-CN.md) show a silent lever demonstration. Design a new world for each brief. Keep the same IDs across the whole film. Think in film seconds, including for later scenes.

1. **scenes**. Plan the entire film before drawing keyframes. Use the canonical scene_plan schema, including a visible event in description and the inference in shot_intent. Start at zero, use consecutive nonempty windows and cover the duration. Use any approved upstream scene_plan unchanged. The saved artifacts/scene_plan.json links every ID to its design.
2. **direction**. Establish a shared palette, shape language, materials and lighting in artifacts/art_direction.json. Decide what must survive a change of viewpoint or scale.
3. **sets**. For each ID invent a world and its functional objects. Describe each object's job, distinctive silhouette, construction, texture and physical support. A setting should make the action possible. Account for depth, foreground occlusion and contact surfaces where relevant.
4. **layout**. For each scene give a camera, clearances and placements for every object. Use z order and pixel boxes [left, top, width, height] on the planned canvas (default 1920×1080). Leave space for the action, supporting graphics and exits.
5. **staging**. Specify continuity and 3–24 ordered beats per scene. Include anticipation, contact or the turning point, and a readable result. For each beat specify at, focus object, action, cue guiding the eye and resulting state. Check the focus without labels.
6. **motion**. Define moving object tracks. Use a normalized pivot, constraint and one pose per beat beginning at the layout box. Set box, unwrapped angle in degrees, opacity and outgoing ease (linear, in, out, smooth or hold). Describe how momentum, contact, secondary motion and settling work. Inspect the returned layout sheets and occlusion warnings. Resolve problems at the earliest affected phase.
7. **keyframes**. Read artifacts/scenes/ID.json. The compiled board, tracks, direction, camera and continuity drive the shot. Use lib.visual_workflow.pose_at(scene, film_seconds) or implement equivalent sampling in the chosen renderer. Draw actual finished artwork at each beat before building the full animation. Provide a list of full-resolution still paths per scene in beat order. Keep a separate file per beat. Layout boxes are planning aids only.
8. **inspect**. Open the stills at full size and at thumbnail scale. Check silhouette, light, depth, sight lines, tangencies and contact. Repair defects and resubmit changed inputs. Record one concrete finding and decision per scene as a mapping from scene ID to text.
9. **preview**. Animate the approved artwork and render the entire timeline cheaply at the same aspect ratio. For guarded composition calls pass `visual_purpose: preview`. Supply video and a list of project source files used by the renderer. The CLI compares decoded frames with the stills and samples between beats in each scene.
10. **ready**. Watch the preview at speed and muted. Inspect the hardest handoff frame by frame. Check continuity across cuts. Record each scene's remaining risk, visible evidence and decision as a mapping from ID to text. Fix any problems before proceeding.

## Render and inspect

Render a fresh, separate full-resolution export after ready. Run `python -m lib.production visual ID proof renders/cut.mp4` per output. Open every returned sheet and inspect playback. Save the [author study](../skills/meta/adaptive-production.md#making-the-picture) for each scene under its exact output path, then scene ID. For local delivery use render_report.metadata.artwork. For scheduled viewing or review pass artwork to run.submit. A passing independent visual criterion must cite an exact sampled time for each scene in each version.

Before submission, resubmit a changed phase to invalidate its successors. For example, changes to the animation source require a new preview and ready check. A changed silhouette also requires new stills. Keep prior proof IDs for corrections. Never edit sealed records or rerun an assessment to repair an author's omission.

File hashes, sequence and media times protect against stale submissions. Thumbnail differences and intermediate frames are approximate checks. A small movement can be missed and irrelevant movement can pass. The CLI cannot evaluate composition, verify that the author looked at an image or control unrelated shell processes. Inspect the actual pictures.
