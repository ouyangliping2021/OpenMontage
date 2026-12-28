"""Resolve a Direct scene's renderer choices once, before starting the browser."""

from typing import Annotated, Literal

from pydantic import Field, model_validator

from lib.production_plan import Contract

Renderer = Literal["pixijs", "threejs", "auto"]
Coordinate = Annotated[float, Field(ge=-100000, le=100000)]
Point3D = Annotated[list[Coordinate], Field(min_length=3, max_length=3)]


class Tube(Contract):
    """A Catmull-Rom path in world pixels relative to the object's pivot (Y down)."""

    kind: Literal["tube"]
    points: list[Point3D] = Field(min_length=2, max_length=256)
    radius: float = Field(gt=0, le=10000)
    closed: bool = False

    @model_validator(mode="after")
    def path(self):
        if any(a == b for a, b in zip(self.points, self.points[1:])):
            raise ValueError("Use distinct consecutive tube points")
        if self.closed and (len(self.points) < 3 or self.points[0] == self.points[-1]):
            raise ValueError("Use at least three points and omit the closing point")
        return self


class Lathe(Contract):
    """A profile of [radius, y] pairs revolved around the object's Y axis."""

    kind: Literal["lathe"]
    profile: list[Annotated[list[Coordinate], Field(min_length=2, max_length=2)]] = Field(
        min_length=2, max_length=128
    )

    @model_validator(mode="after")
    def radii(self):
        if any(r < 0 for r, _ in self.profile) or not any(r > 0 for r, _ in self.profile):
            raise ValueError("Lathe radii must be nonnegative with at least one positive radius")
        return self


def _pixi_requirement(rig):
    if not rig.get("depth_range"):
        return "Three.js requires art.depth_range with spatial artwork"
    for node in rig["nodes"].values():
        for key in ("socket3d", "cable"):
            if node.get(key):
                return key
        for part in node["parts"]:
            for key in ("toon", "shader"):
                if (part.get("pbr") or {}).get(key):
                    return f"pbr.{key}"
    if any(m.get("gpu_particles") for m in rig["moves"].values()):
        return "gpu_particles"
    if (rig["style"].get("lighting") or {}).get("tone_mapping") == "uncharted2":
        return "uncharted2 tone mapping"
    return None


def route_shots(scene, default: Renderer | None):
    rig = scene["rig"]
    nodes = rig["nodes"]
    procedural = [name for name, node in nodes.items() if node.get("geometry3d")]
    if default is None:
        if procedural or any(s.get("renderer") for s in rig["shots"]):
            raise ValueError("Use Direct for renderer selection and geometry3d")
        return
    for name in procedural:
        node = nodes[name]
        if node["depth"] is None or node.get("model3d") or node.get("cable") or len(node["parts"]) != 1:
            raise ValueError(f"{name}: geometry3d needs one spatial proxy part without model3d or cable")

    requires_pixi = _pixi_requirement(rig)
    surfaces = [part["pbr"] for node in nodes.values() for part in node["parts"] if part.get("pbr")]
    prefer_three = (
        bool(procedural)
        or any(n.get("model3d") for n in nodes.values())
        or any(s["transmission"] or s["clearcoat"] or s["iridescence"] or s["anisotropy"] for s in surfaces)
        or any(l["shadows"] for l in (rig["style"].get("lighting") or {}).get("lights", []))
    )
    for shot, summary in zip(rig["shots"], scene["shot_list"], strict=True):
        requested = shot.get("renderer") or default
        constraint = requires_pixi or next((k for k in ("dof", "ssao") if shot.get(k)), None)
        selected = requested
        if requested == "auto":
            selected = "threejs" if prefer_three and not constraint else "pixijs"
        label = f"{scene['scene']['id']} at {shot['at']:g}s"
        if selected == "threejs" and constraint:
            raise ValueError(f"{label}: {constraint}. Use pixijs or revise the Three.js shot")
        if selected == "pixijs" and procedural:
            reason = f" (conflicts with {constraint})" if constraint else ""
            raise ValueError(f"{label}: geometry3d on {procedural[0]} requires threejs{reason}")
        shot["renderer"] = selected
        summary.update(renderer=selected, requested_renderer=requested)
