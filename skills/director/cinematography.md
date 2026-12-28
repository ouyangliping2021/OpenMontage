# Cinematography

Solve motivated shot size, screen direction and lens geometry. Work within the current assignment and its approved sources.

Use the existing cinematic vocabulary and Direct shot controls. Start with a master showing both participants and a support. Cut closer when the viewer needs a new fact. Use a high oblique angle to separate depth lanes, a level view to read contact, or a locked view to preserve speed. Use a neutral shot, a visible turn or a motivated crossing before reversing screen direction.

In camera_plan, axis describes expected screen travel of the focal subject. Supply a safe_margin fraction. Automatic framing fits the existing rig. For explicit lenses bind a start beat to a manual layout shot, supply motivation, horizontal sensor_mm and focal_mm. At initial zoom the pinhole distance equals canvas width times focal length divided by sensor width and zoom. A 36 mm sensor and 50 mm lens at 1× on a 960 unit canvas yields 1333.3 units. Track effective focal length through reframing.

Read projected margins, focus jumps, visible masks and the actual world-space action. A push changes framing, a dolly changes relative depths. A locked flat plane alone cannot exhibit parallax. Keep one axis convention and one frame clock across PixiJS and Three.js. Check the reveal after the transition, including focus blur and near-plane clearance.

## Handoff

Return `axis`, `safe_margin`. Follow the [Director contracts](../../docs/director.md) when working in Direct.

Track the focus in normalized screen coordinates through entry, action and exit while comparing to a stationary landmark. Adjust the manual target, keep list, lag or lens and check projected coverage on both sides of the cut.
