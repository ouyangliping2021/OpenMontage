"""Compile Rapier contacts and seekable body transforms during blocking."""

from __future__ import annotations

import json
import math
import subprocess
from typing import Annotated, Literal

from pydantic import Field

from lib.paths import REPO_ROOT
from lib.production_plan import Contract, Name
from lib.revideo_design import Unit

Vector = Annotated[list[float], Field(min_length=2, max_length=3)]
Positive = Annotated[float, Field(gt=0)]
Shape = Literal["box", "ball", "capsule", "cylinder"]


class Joint(Contract):
    kind: Literal["fixed", "revolute", "prismatic", "spherical", "spring", "rope"]
    a: Name
    b: Name
    anchor_a: Vector
    anchor_b: Vector
    axis: Vector | None = None
    limits: Annotated[list[float], Field(min_length=2, max_length=2)] | None = None
    length: Positive | None = None
    stiffness: Positive | None = None
    damping: float | None = Field(default=None, ge=0)
    collide: bool = False


class Physics(Contract):
    joints: list[Joint] = Field(default_factory=list, max_length=512)
    gravity: Vector
    hz: int = Field(default=120, ge=30, le=480)
    pixels_per_meter: Positive = 100
    iterations: int = Field(default=8, ge=1, le=32)


class Collider(Contract):
    shape: Shape | Literal["hull"] = "box"
    size: Vector | None = None
    points: list[Vector] = Field(default_factory=list, max_length=256)
    offset: Vector | None = None
    angle: float = 0
    weight: Positive = 1


class Body(Contract):
    mode: Literal["dynamic", "fixed", "kinematic"] = "dynamic"
    shape: Shape | None = None
    colliders: list[Collider] = Field(default_factory=list, max_length=32)
    mass: Positive = 1
    friction: float = Field(default=0.5, ge=0)
    restitution: Unit = 0
    linear_damping: float = Field(default=0, ge=0)
    angular_damping: float = Field(default=0, ge=0)
    gravity_scale: float = 1
    velocity: Vector | None = None
    spin: float | Vector | None = None
    ccd: bool = True
    lock_rotation: bool = False
    planar: bool = False


class Impulse(Contract):
    vector: Vector
    offset: Vector | None = None


def _geometry(node, dim, name):
    body = node["body"]
    shapes = body["colliders"]
    if shapes and body["shape"]:
        raise ValueError(f"{name}: choose one shape or an explicit compound collider")
    if not shapes:
        w, h = node["size"]
        u, v = node["pivot"]
        size, offset = [w, h], [w * (0.5 - u), h * (0.5 - v)]
        if dim == 3:
            parts = node["parts"]
            low = min(p["offset_z"] - p["thickness"] / 2 for p in parts)
            high = max(p["offset_z"] + p["thickness"] / 2 for p in parts)
            size.append(high - low)
            offset.append((high + low) / 2)
        shapes = [Collider(shape=body["shape"] or "box", size=size, offset=offset).model_dump()]
    total = sum(c["weight"] for c in shapes)
    for c in shapes:
        kind, size, points = c["shape"], c["size"], c["points"]
        offset = c["offset"] or [0] * dim
        if len(offset) != dim or any(len(p) != dim for p in points):
            raise ValueError(f"{name}: collider dimension mismatch")
        if kind == "hull":
            if size or len(points) < dim + 1:
                raise ValueError(f"{name}: supply vertices of a convex hull")
        else:
            if not size or len(size) != dim or min(size) <= 0 or points:
                raise ValueError(f"{name}: collider needs {dim} positive dimensions")
            if kind == "cylinder" and dim != 3:
                raise ValueError(f"{name}: cylinder collider needs 3D")
            if kind != "box" and (
                (dim == 3 and size[0] != size[2])
                or (kind == "ball" and size[0] != size[1])
                or (kind == "capsule" and size[0] > size[1])
            ):
                raise ValueError(f"{name}: inconsistent {kind} dimensions")
        yield {**c, "offset": offset, "share": c["weight"] / total, "size": size or []}


def _body(name, node, dim):
    b = node["body"]
    if (node["depth"] is None) != (dim == 2) or node["layer"] != "middle":
        raise ValueError(f"{name}: bodies must share the middle plane and gravity dimension")
    if any(
        node.get(k) is not None
        for k in (
            "ground",
            "parent",
            "pin",
            "look_at",
            "arm",
            "limits",
            "response",
            "cable",
            "suspension",
            "attachment",
            "velocity",
            "reactive",
        )
    ) or (node.get("gravity") or node["supports"] or node["sway"] and b["mode"] != "kinematic"):
        raise ValueError(f"{name}: rigid bodies need an independent pivot and a single motion driver")
    if b["mode"] != "dynamic" and (b["velocity"] or b["spin"]):
        raise ValueError(f"{name}: initial velocities require a dynamic body")
    velocity = b["velocity"] or [0] * dim
    spin = b["spin"] if b["spin"] is not None else (0 if dim == 2 else [0] * 3)
    if (
        len(velocity) != dim
        or (dim == 3 and (not isinstance(spin, list) or len(spin) != 3))
        or (dim == 2 and (isinstance(spin, list) or b["planar"]))
    ):
        raise ValueError(f"{name}: use a vector velocity and spin in degrees/s (scalar in 2D, XYZ in 3D)")
    if (b["lock_rotation"] and (any(spin) if dim == 3 else spin)) or (
        b["planar"] and (velocity[2] or any(spin[:2]))
    ):
        raise ValueError(f"{name}: initial velocity conflicts with locked axes")
    return {
        **b,
        "name": name,
        "velocity": velocity,
        "spin": spin,
        "colliders": list(_geometry(node, dim, name)),
    }


def _validate_joints(settings, bodies, dim):
    for j in settings["joints"]:
        a, b, kind = j["a"], j["b"], j["kind"]
        if (
            a == b
            or a not in bodies
            or b not in bodies
            or all(bodies[n]["mode"] != "dynamic" for n in (a, b))
        ):
            raise ValueError(f"{kind}: link two distinct rigid bodies including a dynamic body")
        if any(len(j[k]) != dim for k in ("anchor_a", "anchor_b")) or (kind == "spherical" and dim != 3):
            raise ValueError(f"{kind}: joint dimension mismatch")
        axis = j["axis"]
        if kind == "prismatic" or (kind == "revolute" and dim == 3):
            if not axis or len(axis) != dim or not math.hypot(*axis):
                raise ValueError(f"{kind}: supply a nonzero local joint axis")
        elif axis is not None:
            raise ValueError(f"{kind}: unexpected joint axis")
        if limits := j["limits"]:
            if kind not in ("revolute", "prismatic") or limits[0] >= limits[1]:
                raise ValueError(f"{kind}: use increasing hinge or slider limits")
        if (j["length"] is not None) != (kind in ("spring", "rope")):
            raise ValueError(f"{kind}: specify length only for a spring or rope")
        if any((j[k] is not None) != (kind == "spring") for k in ("stiffness", "damping")):
            raise ValueError(f"{kind}: specify stiffness and damping only for a spring")


def bake(scene, world_at):
    rig = scene["revideo"]
    nodes = rig["nodes"]
    settings = rig.get("physics")
    names = [n for n in rig["order"] if nodes[n].get("body")]
    if not names and not settings and not any(m.get("impulse") for m in rig["moves"].values()):
        return
    if not settings or not names:
        raise ValueError("Provide physics settings and body definitions for rigid simulation")
    dim = len(settings["gravity"])
    if dim == 3 and not rig.get("depth_range"):
        raise ValueError("3D physics requires a shared depth_range")
    start, end = (scene["scene"][k] for k in ("start_seconds", "end_seconds"))
    hz = settings["hz"]
    steps = math.ceil((end - start) * hz)
    if steps < 1 or steps * len(names) > 500000:
        raise ValueError("Use shorter physics scenes or fewer rigid bodies (500000 body steps maximum)")
    bodies = {n: _body(n, nodes[n], dim) for n in names}
    _validate_joints(settings, bodies, dim)
    impulses = {}
    for n, node in nodes.items():
        body = bodies.get(n)
        if dim == 3 and node["parent"] in bodies and bodies[node["parent"]]["mode"] == "dynamic":
            raise ValueError(f"{n}: use a compound solid for parts on a freely rotating body")
        for step in rig["channels"][n]:
            move = rig["moves"][step["id"]]
            if hit := move.get("impulse"):
                if not body or body["mode"] != "dynamic":
                    raise ValueError(f"{n}: impulses need a dynamic body")
                if len(hit["vector"]) != dim or hit["offset"] and len(hit["offset"]) != dim:
                    raise ValueError(f"{n}: impulse dimension mismatch")
                at = step["from"] + (move.get("window") or [0])[0] * (step["to"] - step["from"])
                index = math.ceil((at - start) * hz - 1e-8)
                if index >= steps:
                    raise ValueError(f"{n}: impulse falls after the last solver step")
                impulses.setdefault(index, []).append(dict(name=n, **hit))
            if not body:
                continue
            if (
                step["intent"]
                or move["scale"] != 1
                or move["squash"]
                or (
                    body["mode"] != "kinematic"
                    and (
                        any(move["delta"])
                        or move["turn"]
                        or move["via"]
                        or move["hop"]
                        or move["depth_delta"]
                        or move["foot"]
                    )
                )
            ):
                raise ValueError(
                    f"{n}: rigid motion conflicts with authored transforms or analytic dynamics"
                )
    driven = [b for b in bodies.values() if b["mode"] == "kinematic"]
    for b in driven:
        b["path"] = []
    for index in range(steps + 1 if driven else 1):
        poses = world_at(scene, start + index / hz)
        for b in driven if index else bodies.values():
            p = poses[b["name"]]
            pos = [p["x"], p["y"], p["depth"]][:dim]
            if not index:
                b.update(position=pos, angle=p["angle"])
            if b["mode"] == "kinematic":
                b["path"].append([*pos, p["angle"]])
    payload = dict(
        bodies=list(bodies.values()),
        settings=settings,
        dimension=dim,
        steps=steps,
        start=start,
        impulses=impulses,
    )
    try:
        process = subprocess.run(
            ["node", str(REPO_ROOT / "revideo-composer/physics.mjs")],
            input=json.dumps(payload, allow_nan=False),
            text=True,
            capture_output=True,
            timeout=120,
        )
    except (OSError, subprocess.TimeoutExpired) as e:
        raise ValueError(f"Cannot run Rapier. Check Node and make install-animation. {e}") from e
    if process.returncode:
        raise ValueError("Rigid solver failed. Check make install-animation. " + process.stderr[-1000:])
    data = json.loads(process.stdout)
    if set(data["tracks"]) != {n for n, b in bodies.items() if b["mode"] == "dynamic"}:
        raise ValueError("Incomplete rigid body simulation")
    for n, values in data["tracks"].items():
        if len(values) != steps + 1:
            raise ValueError(f"{n}: incomplete rigid body track")
        if dim == 3:
            lo, hi = rig["depth_range"]
            if any(not lo <= row[2] <= hi for row in values):
                raise ValueError(f"{n}: rigid trajectory outside depth_range")
        nodes[n]["baked"] = dict(start=start, hz=hz, values=values)
    rig["simulation"] = dict(
        solver=data["solver"],
        dimension=dim,
        steps=steps,
        hz=hz,
        contacts=[c for c in data["contacts"] if c["at"] <= end],
    )


def sample_body(state, track, at):
    rows = track["values"]
    f = min(len(rows) - 1, max(0, (at - track["start"]) * track["hz"]))
    i = math.floor(f)
    a, b = rows[i], rows[min(i + 1, len(rows) - 1)]
    t = f - i
    state["x"], state["y"], state["depth"], state["angle"] = [v + (w - v) * t for v, w in zip(a[:4], b)]
    if len(a) == 8:
        sign = -1 if sum(x * y for x, y in zip(a[4:], b[4:])) < 0 else 1
        q = [x + (sign * y - x) * t for x, y in zip(a[4:], b[4:])]
        length = math.hypot(*q)
        state["rotation"] = [v / length for v in q]


def rotate3(q, x, y, z):
    a, b, c, w = q
    i, j, k = 2 * (b * z - c * y), 2 * (c * x - a * z), 2 * (a * y - b * x)
    return x + w * i + b * k - c * j, y + w * j + c * i - a * k, z + w * k + a * j - b * i


def turn(a, b):
    if not a.get("rotation"):
        return abs(b["angle"] - a["angle"])
    dot = abs(sum(x * y for x, y in zip(a["rotation"], b["rotation"])))
    return math.degrees(2 * math.acos(min(1, dot)))


def changes_motion(track, start, end):
    """Distinguish angular motion and acceleration from a constant-speed slide."""
    first = math.floor((start - track["start"]) * track["hz"])
    last = math.ceil((end - track["start"]) * track["hz"])
    poses = track["values"][max(0, first) : last + 1]
    if len(poses) < 2:
        return False

    def rotation(p):
        return dict(angle=p[3], rotation=p[4:])

    # Test departures from the straight chord, tolerating subpixel solver jitter.
    a, b = poses[0], poses[-1]
    for i, pose in enumerate(poses[1:], 1):
        if turn(rotation(a), rotation(pose)) > 0.1:
            return True
        chord = [x + (y - x) * i / (len(poses) - 1) for x, y in zip(a[:3], b[:3])]
        if math.dist(chord, pose[:3]) > 0.25:
            return True
    return False
