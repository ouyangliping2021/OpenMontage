# Cinematography

Solve motivated shot size, screen direction and lens geometry. Work within the current assignment and its approved sources.

Use the existing cinematic vocabulary and Direct shot controls. Start with a master showing both participants and a support. Cut closer when the viewer needs a new fact. Use a high oblique angle to separate depth lanes, a level view to read contact, or a locked view to preserve speed. Use a neutral shot, a visible turn or a motivated crossing before reversing screen direction.

In camera_plan, axis describes expected screen travel of the focal subject. Supply a safe_margin fraction. Automatic framing fits the existing rig. For explicit lenses bind a start beat to a manual layout shot, supply motivation, horizontal sensor_mm and focal_mm. At initial zoom the pinhole distance equals canvas width times focal length divided by sensor width and zoom. A 36 mm sensor and 50 mm lens at 1× on a 960 unit canvas yields 1333.3 units. Track effective focal length through reframing.

Read projected margins, focus jumps, visible masks and the actual world-space action. A push changes framing, a dolly changes relative depths. A locked flat plane alone cannot exhibit parallax. Keep one axis convention and one frame clock across PixiJS and Three.js. Check the reveal after the transition, including focus blur and near-plane clearance.

Bind camera_plan.coverage to a manual start beat. Choose wide for context,
medium for action, close for a detail, and extreme-close for an intentional
crop. Check the projected size with the actual pose. For a viewpoint riding
with a moving observer, mount eye_offset on the spatial observer and use
pitch and yaw to look out. In a flat scene use tracking with a framing offset.
Choose zoom_ease to build or release speed. Give an important reveal a hold
in seconds and leave the action running beneath a stationary camera.

Use camera_plan.cuts to identify each handoff and its reason. On motion,
cut at a shared action mark using cut_on and compare speed and direction.
On a graphic match, align contour, position and size. Use transition_seconds
for an internal shape match. For an eyeline cut place the answer near gaze.
For occlusion, animate a real near-plane foreground element across the lens,
cut at maximum cover and reveal the next subject in the same direction.
For a sound lead, place the incoming event sound before its image with a
negative offset. Check the mixed cut and the full-speed action on both sides.

## Handoff

Return `axis`, `safe_margin`. Follow the [Director contracts](../../docs/director.md) when working in Direct.

Track the focus in normalized screen coordinates through entry, action and exit while comparing to a stationary landmark. Adjust the manual target, keep list, lag or lens and check projected coverage on both sides of the cut.

Use camera_plan.intents to bind each intended move to a start beat. Compare the camera audit to the requested framing. Bind screen captions in camera_plan.captions, and use constraints for initial visibility, timed reveals and supports. Inspect actual geometry at motion extremes. For a manual pan or rise give a center and end_center instead of a tracking target. Combine with end_zoom and hold for a move that settles before the cut.
