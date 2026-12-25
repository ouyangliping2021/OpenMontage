"""Event design and random-access 2D scene evaluation for the Revideo stage.

All geometry starts in world pixels at rest. Child translations are local.
A frame is a pure function of the sealed scene and film time, including release
from a moving parent. No integration step depends on the preview frame rate.
"""

from __future__ import annotations

from copy import deepcopy
import math
from typing import Annotated, Literal

from pydantic import Field, model_validator

from lib.artwork import Board
from lib.production_plan import Contract, Name, Text
from lib.visual_actions import Action, Point, point, validate_actions

Pair = Annotated[list[float], Field(min_length=2, max_length=2)]
Unit = Annotated[float, Field(ge=0, le=1)]
Hex = Annotated[str, Field(pattern=r"^#[0-9a-fA-F]{6}([0-9a-fA-F]{2})?$")]
Ease = Literal["linear", "smooth", "in", "out", "spring", "back", "gravity"]


class EventStep(Contract):
    id: Name
    subject: Name
    phase: Literal["anticipation", "process", "reaction", "settle", "secondary"]
    start: int = Field(ge=0)
    end: int = Field(gt=0, lt=24)
    after: list[Name] = Field(default_factory=list)
    action: Text


class NarrationCue(Contract):
    section: Text
    edge: Literal["start", "end"] = "start"
    offset: float = 0


class EventDesign(Contract):
    initial: Text
    trigger: Text
    result: Text
    invariants: list[Text] = Field(min_length=1)
    cues: dict[Name, Annotated[float, Field(ge=0)]] = Field(default_factory=dict)
    narration: dict[Name, NarrationCue] = Field(default_factory=dict)
    steps: list[EventStep] = Field(min_length=2, max_length=128)

    @model_validator(mode="after")
    def dependencies(self):
        if self.cues.keys() & self.narration.keys():
            raise ValueError("Use either a measured time or narration reference for each cue")
        seen = {}
        caused = set()
        for step in self.steps:
            if step.id in seen or step.start >= step.end:
                raise ValueError(f"{step.id}: duplicate ID or empty action")
            for parent in step.after:
                if parent not in seen or seen[parent].end > step.start:
                    raise ValueError(f"{step.id}: {parent} must finish before its consequence")
            if step.phase == "process" or caused.intersection(step.after):
                caused.add(step.id)
            if step.phase == "reaction" and step.id not in caused:
                raise ValueError(f"{step.id}: a reaction needs a preceding process")
            seen[step.id] = step
        if not any(s.phase == "reaction" for s in self.steps):
            raise ValueError("Show a process and its visible reaction")
        return self


def resolve_cues(staging, events, scripts):
    """Use a fresh copy so a later narration revision can retime the same design."""
    inputs = deepcopy(staging)
    if not isinstance(inputs, dict):
        return inputs
    for name, entry in inputs.items():
        if name not in events or not isinstance(entry, dict) or not isinstance(entry.get("beats"), list):
            continue
        times = dict(events[name]["cues"])
        for cue, ref in events[name]["narration"].items():
            matches = [
                s
                for script in scripts
                if isinstance(script, dict)
                for s in script.get("sections", [])
                if isinstance(s, dict) and s.get("id") == ref["section"]
            ]
            edge = ref["edge"] + "_seconds"
            if len(matches) != 1 or not isinstance(matches[0].get(edge), (int, float)):
                raise ValueError(f"{name}: expected one approved timed section for {cue}")
            times[cue] = matches[0][edge] + ref["offset"]
        for beat in entry["beats"]:
            if isinstance(beat, dict) and isinstance(beat.get("at"), str):
                if beat["at"] not in times:
                    raise ValueError(f"{name}: unknown narration cue {beat['at']}")
                beat["at"] = times[beat["at"]]
    return inputs


class Material(Contract):
    fill: Hex
    shade: Hex | None = None
    stroke: Hex = "#00000000"
    width: float = Field(default=0, ge=0)
    shadow: float = Field(default=0, ge=0)


class Style(Contract):
    background: Hex
    materials: dict[Name, Material] = Field(min_length=1)
    grain: float = Field(default=0, ge=0, le=0.3)
    radius: float = Field(default=0, ge=0)
    ease: Ease = "smooth"
    overshoot: float = Field(default=1.5, ge=0, le=4)
    damping: float = Field(default=6, gt=0)
    light: Pair = Field(default_factory=lambda: [0.0, -1.0])


class Part(Contract):
    kind: Literal["ellipse", "rect", "path", "text"]
    material: Name
    position: Pair = Field(default_factory=lambda: [0.0, 0.0])
    size: Pair | None = None
    angle: float = 0
    opacity: Unit = 1
    radius: float | None = Field(default=None, ge=0)
    data: str = Field(default="", max_length=50000)

    @model_validator(mode="after")
    def content(self):
        if self.size and min(self.size) <= 0:
            raise ValueError("Part sizes must be positive")
        if self.kind in ("path", "text") and not self.data.strip():
            raise ValueError("Paths and labels need data")
        return self


class Link(Contract):
    """Place this pivot on a moving anchor, or maintain a fixed radius."""

    target: Name
    anchor: Point
    radius: float = Field(default=0, ge=0)


class Arm(Contract):
    """A two-segment IK chain. The child starts at the tip of its parent."""

    target: Name
    lower: Name
    lengths: Pair
    bend: Literal["left", "right"] = "left"


class Rig(Contract):
    parts: list[Part] = Field(min_length=1, max_length=512)
    pivot: Point = Field(default_factory=lambda: [0.5, 0.5])
    layer: Literal["far", "middle", "near"] = "middle"
    parent: Name | None = None
    release: int | None = Field(default=None, ge=0)
    upright: bool = False
    pin: Link | None = None
    look_at: Name | None = None
    arm: Arm | None = None
    ground: float | None = None
    limits: Pair | None = None
    angle: float = 0
    opacity: Unit = 1


class Movement(Contract):
    # Net change over this event. A quadratic control is relative to the start.
    delta: Pair = Field(default_factory=lambda: [0.0, 0.0])
    via: Pair | None = None
    turn: float = 0
    scale: float = Field(default=1, gt=0)
    fade: float = Field(default=0, ge=-1, le=1)
    ease: Ease | None = None
    stride: int = Field(default=0, ge=0, le=64)
    hop: float = 0
    squash: float = Field(default=0, ge=0, lt=1)
    reveal: bool = False
    foot: Literal["left", "right"] | None = None
    behavior: Literal[
        "move", "walk", "run", "jump", "fall", "bounce", "roll", "land", "recoil", "settle", "reveal"
    ] = "move"

    @model_validator(mode="after")
    def choreograph(self):
        """Expand action vocabulary to editable movement parameters."""
        kind = self.behavior
        if kind in ("walk", "run"):
            self.stride = self.stride or max(1, min(64, round(math.hypot(*self.delta) / 40)))
            self.hop = self.hop or (14 if kind == "run" else 6)
            self.squash = self.squash or 0.05
        if kind == "jump":
            self.via = self.via or [
                self.delta[0] / 2,
                min(0.0, self.delta[1]) - max(60.0, abs(self.delta[0]) * 0.7),
            ]
            self.ease = self.ease or "linear"
        if kind == "fall":
            if self.delta[1] <= 0:
                raise ValueError("A fall must travel downwards")
            self.ease = self.ease or "gravity"
        if kind == "bounce":
            self.hop = self.hop or 24
            self.stride = self.stride or 3
            self.ease = self.ease or "out"
        if kind == "land":
            self.squash = self.squash or 0.18
        if kind in ("settle", "recoil"):
            self.ease = self.ease or ("spring" if kind == "settle" else "back")
        if kind == "reveal":
            self.reveal = True
        return self


class Shot(Contract):
    start: int = Field(ge=0)
    framing: Text
    purpose: Text
    target: Name | None = None
    center: Pair | None = None
    offset: Pair = Field(default_factory=lambda: [0.0, 0.0])
    zoom: float = Field(default=1, gt=0, le=20)
    angle: float = 0
    blend: float = Field(default=0, ge=0)
    lag: float = Field(default=0, ge=0)
    look_ahead: float = Field(default=0, ge=0)
    shake: float = Field(default=0, ge=0)


class Animation(Contract):
    world: Pair
    style: Style
    nodes: dict[Name, Rig] = Field(min_length=1, max_length=512)
    moves: dict[Name, Movement]
    shots: list[Shot] = Field(min_length=1, max_length=24)
    actions: list[Action] = Field(min_length=2)
    match_world: list[Name] = Field(default_factory=list)
    far: Unit = 0.25
    near: float = Field(default=1.3, ge=1, le=4)
    margin: float = Field(default=0.05, ge=0, lt=0.5)


def _rotate(x, y, angle):
    a = math.radians(angle)
    return x * math.cos(a) - y * math.sin(a), x * math.sin(a) + y * math.cos(a)


def _ease(t, kind, style):
    if t in (0, 1):
        return t
    if kind == "spring":
        k = style["damping"]
        return (1 - math.exp(-k * t) * math.cos(4 * math.pi * t)) / -math.expm1(-k)
    if kind == "back":
        s = style["overshoot"]
        return 1 + (s + 1) * (t - 1) ** 3 + s * (t - 1) ** 2
    return {"smooth": t * t * (3 - 2 * t), "linear": t, "in": t * t, "gravity": t * t, "out": t * (2 - t)}[
        kind
    ]


def _movement(scene, name, at):
    rig = scene["revideo"]
    style = rig["style"]
    dx = dy = angle = fade = 0
    scale = stretch = reveal = 1
    for step in rig["channels"][name]:
        move = rig["moves"][step["id"]]
        t = min(1.0, max(0.0, (at - step["from"]) / (step["to"] - step["from"])))
        u = _ease(t, move["ease"] or style["ease"], style)
        x, y = move["delta"]
        if move["foot"]:
            # Alternate support and swing. The planted foot stays fixed on
            # the parent surface for the other half of each gait cycle.
            cycles = move["stride"] or 1
            phase = t * cycles
            base = math.floor(phase)
            swing = min(1.0, max(0.0, 2 * (phase - base) - (move["foot"] == "right")))
            u = (base + swing * swing * (3 - 2 * swing)) / cycles
        if move["via"]:
            a, b = move["via"]
            dx += 2 * (1 - u) * u * a + u * u * x
            dy += 2 * (1 - u) * u * b + u * u * y
        else:
            dx += u * x
            dy += u * y
        wave = abs(math.sin(math.pi * (move["stride"] or 1) * t)) if 0 < t < 1 else 0
        if move["foot"]:
            wave = math.sin(math.pi * swing)
        if move["behavior"] == "bounce":
            wave *= (1 - t) ** 2
        dy -= move["hop"] * wave
        stretch *= 1 - move["squash"] * wave
        if move["behavior"] == "roll" and not move["turn"]:
            radius = rig["nodes"][name]["size"][1] / 2
            angle += math.degrees(u * x / radius)
        else:
            angle += move["turn"] * u
        scale *= 1 + (move["scale"] - 1) * u
        fade += move["fade"] * t
        if move["reveal"]:
            reveal = t
    if scale <= 0:
        raise ValueError(f"{name}: overshoot produced a non-positive scale")
    return dx, dy, angle, scale, stretch, fade, reveal


def _solve(node, state, frames, elbows, name):
    """Kinematic constraints in world space, before camera projection."""
    if link := node["pin"]:
        ref = frames[link["target"]]
        a, b = link["anchor"]
        u, v = ref["pivot"]
        x, y = _rotate((a - u) * ref["sx"], (b - v) * ref["sy"], ref["angle"])
        x += ref["x"]
        y += ref["y"]
        angle = math.atan2(state["y"] - y, state["x"] - x)
        state.update(x=x + link["radius"] * math.cos(angle), y=y + link["radius"] * math.sin(angle))
    if node["ground"] is not None:
        state["y"] = min(state["y"], node["ground"])
    if name in elbows:
        state.update(elbows[name])
    if node["look_at"] or node["arm"]:
        arm = node["arm"]
        target = frames[arm["target"] if arm else node["look_at"]]
        dx, dy = target["x"] - state["x"], target["y"] - state["y"]
        angle = math.atan2(dy, dx)
        if arm:
            a, b = arm["lengths"]
            d = max(1e-8, min(a + b, max(abs(a - b), math.hypot(dx, dy))))
            spread = math.acos(max(-1, min(1, (a * a + d * d - b * b) / (2 * a * d))))
            upper = angle + (spread if arm["bend"] == "left" else -spread)
            ex, ey = a * math.cos(upper), a * math.sin(upper)
            lower = math.atan2(d * math.sin(angle) - ey, d * math.cos(angle) - ex)
            elbows[arm["lower"]] = dict(x=state["x"] + ex, y=state["y"] + ey, angle=math.degrees(lower))
            angle = upper
        state["angle"] = math.degrees(angle)
    if limits := node["limits"]:
        state["angle"] = max(limits[0], min(limits[1], state["angle"]))


def world_at(scene, at):
    rig = scene["revideo"]
    frames = {}
    elbows = {}
    for name in rig["order"]:
        node = rig["nodes"][name]
        x, y, w, h = scene["board"]["objects"][name]["box"]
        u, v = node["pivot"]
        dx, dy, angle, scale, stretch, fade, reveal = _movement(scene, name, at)
        x, y = x + w * u, y + h * v
        parent = node["parent"]
        if parent:
            frozen = node.get("released")
            p = frozen if frozen and at >= frozen["at"] else frames[parent]
            a, b = rig["origins"][parent]
            # Freeze the attachment transform on release; subsequent displacements
            # use world axes so gravity remains vertical.
            if p is frozen:
                dx -= frozen["dx"]
                dy -= frozen["dy"]
                x += frozen["dx"]
                y += frozen["dy"]
            else:
                x += dx
                y += dy
                dx = dy = 0
            rx, ry = _rotate(
                (x - a) * p["sx"] / rig["nodes"][parent]["size"][0],
                (y - b) * p["sy"] / rig["nodes"][parent]["size"][1],
                p["angle"],
            )
            x, y = p["x"] + rx, p["y"] + ry
            scale *= p["scale"]
            if not node["upright"]:
                angle += p["angle"]
        frames[name] = dict(
            x=x + dx,
            y=y + dy,
            angle=angle + node["angle"],
            scale=scale,
            pivot=node["pivot"],
            sx=w * scale / stretch,
            sy=h * scale * stretch,
            reveal=reveal,
            opacity=max(0.0, min(1.0, node["opacity"] + fade)),
        )
        _solve(node, frames[name], frames, elbows, name)
    return frames


def _camera(scene, at, frames):
    rig = scene["revideo"]
    shots = rig["shots"]
    i = max(j for j, s in enumerate(shots) if s["at"] <= at)
    shot = shots[i]

    def aim(s, t, states):
        if s["target"]:
            follow = min(
                scene["scene"]["end_seconds"],
                max(scene["scene"]["start_seconds"], t + s["look_ahead"] - s["lag"]),
            )
            subject = (states if t == follow else world_at(scene, follow))[s["target"]]
            w, h = scene["board"]["canvas"]
            layer = rig["nodes"][s["target"]]["layer"]
            depth = {"near": rig["near"], "middle": 1, "far": rig["far"]}[layer]
            if not depth:
                raise ValueError("Cannot track an object on a fixed backdrop")
            x, y = w / 2 + (subject["x"] - w / 2) / depth, h / 2 + (subject["y"] - h / 2) / depth
        else:
            x, y = s["center"]
        age = t - s["at"]
        shake = s["shake"] * math.exp(-5 * age)
        return (
            x + s["offset"][0] + shake * math.sin(85 * age),
            y + s["offset"][1] + shake * math.sin(63 * age),
            s["zoom"],
            s["angle"],
        )

    end = aim(shot, at, frames)
    if not i or at >= shot["at"] + shot["blend"]:
        return end
    start = aim(shots[i - 1], shot["at"], world_at(scene, shot["at"]))
    u = _ease((at - shot["at"]) / shot["blend"], "smooth", rig["style"])
    return tuple(a + (b - a) * u for a, b in zip(start, end))


def sample(scene, at):
    rig = scene["revideo"]
    frames = world_at(scene, at)
    cx, cy, zoom, angle = _camera(scene, at, frames)
    w, h = scene["board"]["canvas"]
    result = {}
    for name, state in frames.items():
        node = rig["nodes"][name]
        depth = {"far": rig["far"], "middle": 1, "near": rig["near"]}[node["layer"]]
        x, y = _rotate(
            state["x"] - w / 2 - (cx - w / 2) * depth, state["y"] - h / 2 - (cy - h / 2) * depth, -angle
        )
        u, v = node["pivot"]
        width, height = state["sx"] * zoom, state["sy"] * zoom
        result[name] = dict(
            box=[w / 2 + x * zoom - u * width, h / 2 + y * zoom - v * height, width, height],
            angle=state["angle"] - angle,
            opacity=state["opacity"],
            pivot=node["pivot"],
            z=node["z"],
            reveal=state["reveal"],
        )
    return result


def _bounds(pose, canvas):
    corners = [point(pose, uv) for uv in ((0, 0), (0, 1), (1, 0), (1, 1))]
    xs, ys = zip(*corners)
    if not pose["opacity"] or min(xs) >= canvas[0] or min(ys) >= canvas[1] or max(xs) <= 0 or max(ys) <= 0:
        return None
    return [min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys)]


def _order(nodes):
    ordered = []
    dependencies = {}
    for name, node in nodes.items():
        dependencies[name] = {
            v
            for v in (
                node["parent"],
                node["look_at"],
                (node["pin"] or {}).get("target"),
                (node["arm"] or {}).get("target"),
            )
            if v
        }
        if arm := node["arm"]:
            lower = nodes.get(arm["lower"])
            if not lower or lower["parent"] != name or min(arm["lengths"]) <= 0:
                raise ValueError(f"{name}: IK needs positive lengths and a lower child")
        if node["limits"] and node["limits"][0] > node["limits"][1]:
            raise ValueError(f"{name}: inverted rotation limits")
    pending = set(nodes)
    while pending:
        available = [n for n in nodes if n in pending and dependencies[n].issubset(ordered)]
        if not available:
            raise ValueError(f"Unknown parent or attachment cycle: {sorted(pending)}")
        ordered.extend(available)
        pending.difference_update(available)
    return ordered


def _build_art(rig, placements):
    style = rig["style"]
    origins = {}
    for name in rig["order"]:
        node = rig["nodes"][name]
        x, y, w, h = placements[name]["box"]
        u, v = node["pivot"]
        origins[name] = [x + w * u, y + h * v]
        node["size"] = [w, h]
        parent = node["parent"]
        if parent and node["layer"] != rig["nodes"][parent]["layer"]:
            raise ValueError(f"{name}: attached nodes must share a depth plane")
        if not parent and node["release"] is not None:
            raise ValueError(f"{name}: release needs a parent")
        for part in node["parts"]:
            material = part.pop("material")
            if material not in style["materials"]:
                raise ValueError(f"{name}: missing material {material}")
            part.update(style["materials"][material], light=style["light"])
            if part["radius"] is None:
                part["radius"] = style["radius"]
            part["size"] = part["size"] or [w, h]
            a, b = part["position"]
            part["position"] = [a - u * w, b - v * h]
    rig["origins"] = origins
    planes = {"far": 0, "middle": 1, "near": 2}
    order = sorted(rig["nodes"], key=lambda n: (planes[rig["nodes"][n]["layer"]], placements[n]["z"], n))
    for z, name in enumerate(order):
        rig["nodes"][name]["z"] = z


def compile_scene(key, scene, data, canvas, previous):
    """Resolve event windows, drawing parts and camera shots before any stills."""
    setting = data["sets"][key]
    layout = data["layout"][key]
    staging = data["staging"][key]
    beats = staging["beats"]
    events = data["events"][key]
    rig = deepcopy(data["motion"][key])
    nodes = rig["nodes"]
    if nodes.keys() != setting["objects"].keys() or min(rig["world"]) <= 0:
        raise ValueError(f"{key}: provide a positive world and one rig per object")
    if any(
        not (0 <= x + w / 2 <= rig["world"][0] and 0 <= y + h / 2 <= rig["world"][1])
        for x, y, w, h in (p["box"] for p in layout["placements"].values())
    ):
        raise ValueError(f"{key}: initial object center outside world")
    rig["order"] = _order(nodes)
    _build_art(rig, layout["placements"])
    rig["channels"] = {n: [] for n in nodes}
    if set(rig["moves"]) != {s["id"] for s in events["steps"]}:
        raise ValueError(f"{key}: bind every event step to a movement exactly once")
    proofs = {(a["subject"], a["start"], a["end"]) for a in rig["actions"]}
    for step in events["steps"]:
        i, j, n = step["start"], step["end"], step["subject"]
        if n not in nodes or j >= len(beats):
            raise ValueError(f"{key}/{step['id']}: unknown subject or missing beat")
        if step["phase"] in {"process", "reaction"}:
            if (n, i, j) not in proofs:
                raise ValueError(f"{key}/{step['id']}: missing subject motion proof")
        rig["channels"][n].append({**step, "from": beats[i]["at"], "to": beats[j]["at"]})
    end = scene["end_seconds"]
    shots = rig["shots"]
    for index, s in enumerate(shots):
        if (
            s["start"] >= len(beats)
            or not index
            and s["start"] != 0
            or index
            and s["start"] <= shots[index - 1]["start"]
        ):
            raise ValueError(f"{key}: ordered shots must start at beat zero")
        if bool(s["center"]) == bool(s["target"]) or s["target"] and s["target"] not in nodes:
            raise ValueError(f"{key}: choose one camera center or known target")
        s["at"] = beats[s["start"]]["at"] if index else scene["start_seconds"]
        if (
            index
            and shots[index - 1]["at"] + shots[index - 1]["blend"] > s["at"]
            or s["at"] + s["blend"] > end
        ):
            raise ValueError(f"{key}: camera blends overlap or exceed scene")
    objects = {
        n: {**obj, **layout["placements"][n], "z": nodes[n]["z"]} for n, obj in setting["objects"].items()
    }
    compiled = dict(
        scene=scene,
        direction=data["direction"],
        events=events,
        revideo=rig,
        board=dict(objects=objects, beats=beats, canvas=canvas),
        camera=layout["camera"],
        continuity=staging["continuity"],
        carry=staging["carry"],
        subjects=setting["subjects"],
        actions=rig["actions"],
    )
    for n in rig["order"]:
        node = nodes[n]
        if node["release"] is not None:
            if node["release"] >= len(beats):
                raise ValueError(f"{n}: release outside beats")
            at = beats[node["release"]]["at"]
            dx, dy, *_ = _movement(compiled, n, at)
            node["released"] = dict(world_at(compiled, at)[node["parent"]], at=at, dx=dx, dy=dy)
    # Reject a camera pan presented as the event, even if it moves the landmarks.
    for step in events["steps"]:
        if step["phase"] not in {"process", "reaction"}:
            continue
        n = step["subject"]
        a, b = (world_at(compiled, beats[step[k]]["at"])[n] for k in ("start", "end"))
        if all(math.isclose(a[k], b[k], abs_tol=1e-5) for k in ("x", "y", "angle", "sx", "sy")):
            raise ValueError(f"{key}/{n}: camera or opacity alone cannot prove an action")
    for name in rig["match_world"]:
        if not previous or name not in previous["revideo"]["nodes"] or name not in nodes:
            raise ValueError(f"{name}: missing world handoff")
        before = world_at(previous, previous["scene"]["end_seconds"])[name]
        after = world_at(compiled, scene["start_seconds"])[name]
        if before != after or previous["revideo"]["nodes"][name]["parts"] != nodes[name]["parts"]:
            raise ValueError(f"{name}: world pose or art changed across camera cut")
    poses = [sample(compiled, b["at"]) for b in beats]
    compiled["tracks"] = {
        n: dict(
            pivot=node["pivot"],
            constraint=setting["objects"][n]["support"],
            poses=[dict(frame[n], ease="linear") for frame in poses],
        )
        for n, node in nodes.items()
    }
    board_beats = [
        dict(b, move={n: _bounds(p, canvas) for n, p in frame.items()}) for b, frame in zip(beats, poses)
    ]
    compiled["board"] = Board(
        canvas=canvas,
        objects=objects,
        beats=board_beats,
        inference=scene["shot_intent"],
        world=setting["world"],
        shape_language=data["direction"]["shape_language"],
        clearances=layout["clearances"],
    ).model_dump()
    validate_actions(compiled, previous)
    return compiled


def framing_notes(scene):
    """Check composition in projected pixels at every focus handoff."""
    w, h = scene["board"]["canvas"]
    margin = scene["revideo"]["margin"]
    for b in scene["board"]["beats"]:
        name = b["focus"]
        x, y, a, c = b["move"][name]
        if min(x / w, y / h, 1 - (x + a) / w, 1 - (y + c) / h) < margin:
            yield f"{b['at']:g}s: {name} enters the reserved frame margin"
