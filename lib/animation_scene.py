"""Event design and random-access 2D scene evaluation for the PixiJS stage.

All geometry starts in world pixels at rest. Child translations are local.
A frame is a pure function of the sealed scene and film time, including release
from a moving parent. No integration step depends on the preview frame rate.
"""

from __future__ import annotations

import itertools
import math
from copy import deepcopy
from typing import Annotated, Literal

from pydantic import Field, model_validator

from lib import animation_camera as lens, rigid_body, pixi_assets
from lib.pbr import Lighting, Surface
from lib.scene_renderers import Lathe, Renderer, Tube, route_shots
from lib.animation_space import resolve_visibility
from lib.artwork import Board
from lib.production_plan import Contract, Name, Text
from lib.animation_dynamics import Response, compile_body, evaluate, respond
from lib.visual_actions import Action, Point, point, validate_actions

from lib.animation_design import (
    Pair,
    Unit,
    Hex,
    Ease,
    Timing,
    Gradient,
    Drawing,
    Emitter,
    Shutter,
    Transition,
    BeatGrid,
    Cue,
    Sound,
    Reactive,
    ease as _ease,
)


class EventStep(Contract):
    id: Name
    subject: Name
    phase: Literal["anticipation", "process", "reaction", "settle", "secondary"]
    start: int = Field(ge=0)
    end: int = Field(gt=0, lt=24)
    after: list[Name] = Field(default_factory=list)
    action: Text
    intent: Literal["coast", "accelerate", "brake", "steer", "separate", "touchdown"] | None = None
    during: Name | None = None
    emphasis: lens.Emphasis | None = None


class NarrationCue(Contract):
    section: Text
    edge: Literal["start", "end"] = "start"
    offset: float = 0


class EventDesign(Contract):
    initial: Text
    trigger: Text
    result: Text
    invariants: list[Text] = Field(min_length=1)
    grid: BeatGrid | None = None
    sounds: list[Sound] = Field(default_factory=list, max_length=128)
    cues: dict[Name, Annotated[float, Field(ge=0)]] = Field(default_factory=dict)
    narration: dict[Name, NarrationCue] = Field(default_factory=dict)
    steps: list[EventStep] = Field(min_length=2, max_length=128)

    @model_validator(mode="after")
    def dependencies(self):
        if self.cues.keys() & self.narration.keys():
            raise ValueError("Use either a measured time or narration reference for each cue")
        if self.grid and self.grid.beats.keys() & (self.cues.keys() | self.narration.keys()):
            raise ValueError("Give each beat-grid cue its own name")
        seen = {}
        caused = set()
        for step in self.steps:
            if step.id in seen or step.start >= step.end:
                raise ValueError(f"{step.id}: duplicate ID or empty action")
            for parent in step.after:
                if parent not in seen or seen[parent].end > step.start:
                    raise ValueError(f"{step.id}: {parent} must finish before its consequence")
            if step.during:
                cause = seen.get(step.during)
                if not cause or not cause.start <= step.start < step.end <= cause.end:
                    raise ValueError(f"{step.id}: during must fit inside an earlier declared driver")
            if step.phase == "process" or caused.intersection(step.after) or step.during in caused:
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
        if grid := events[name].get("grid"):
            times.update(
                {key: grid["origin"] + 60 * beat / grid["bpm"] for key, beat in grid["beats"].items()}
            )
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
    pbr: Surface | None = None
    fill: Hex
    gradient: Gradient | None = None
    shadow_color: Hex | None = None
    dash: list[Annotated[float, Field(gt=0)]] = Field(default_factory=list, max_length=32)
    shade: Hex | None = None
    stroke: Hex = "#00000000"
    width: float = Field(default=0, ge=0)
    shadow: float = Field(default=0, ge=0)


Layer = Literal["far", "middle", "near"]
Blur = Annotated[float, Field(ge=0, le=64)]
FocusRange = Annotated[list[Blur], Field(min_length=2, max_length=2)]


class LayerEffects(Contract):
    """PixiJS filters and an optional luminance-selective glow."""

    blur: Blur = 0
    brightness: float = Field(default=1, ge=0, le=4)
    contrast: float = Field(default=1, ge=0, le=4)
    saturate: float = Field(default=1, ge=0, le=4)
    bloom: float = Field(default=0, ge=0, le=3)
    threshold: Unit = 0.7
    radius: float = Field(default=12, gt=0, le=64)


class Style(Contract):
    lighting: Lighting | None = None
    shutter: Shutter | None = None
    vignette: Unit = 0
    transparent: bool = False
    lut: Text | None = None
    transition: Transition | None = None

    @model_validator(mode="after")
    def default_ease(self):
        if self.ease == "cubic_bezier":
            raise ValueError("Specify cubic_bezier on the move with its four controls")
        return self

    effects: dict[Layer, LayerEffects] = Field(default_factory=dict)
    background: Hex
    materials: dict[Name, Material] = Field(min_length=1)
    grain: float = Field(default=0, ge=0, le=0.3)
    radius: float = Field(default=0, ge=0)
    ease: Ease = "smooth"
    overshoot: float = Field(default=1.5, ge=0, le=4)
    damping: float = Field(default=6, gt=0)
    light: Pair = Field(default_factory=lambda: [0.0, -1.0])


class Part(Contract):
    kind: Literal["ellipse", "rect", "path", "text", "cylinder", "sphere"]
    material: Name
    thickness: float = Field(default=1, gt=0)
    offset_z: float = 0
    taper: float = Field(default=1, gt=0, le=8)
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
    geometry3d: Tube | Lathe | None = None
    model3d: pixi_assets.Model | None = None
    socket3d: pixi_assets.Socket | None = None
    body: rigid_body.Body | None = None
    matte: Name | None = None
    invert_matte: bool = False
    clip: str | None = Field(default=None, min_length=1, max_length=50000)
    reactive: Reactive | None = None
    parts: list[Part] = Field(min_length=1, max_length=512)
    pivot: Point = Field(default_factory=lambda: [0.5, 0.5])
    layer: Layer = "middle"
    parent: Name | None = None
    release: int | None = Field(default=None, ge=0)
    upright: bool = False
    pin: Link | None = None
    look_at: Name | None = None
    arm: Arm | None = None
    ground: float | None = None
    velocity: Pair | None = None
    gravity: float = Field(default=0, ge=0)
    supports: dict[Name, Point] = Field(default_factory=dict, max_length=32)
    response: Response | None = None
    depth: float | None = None
    sway: lens.Sway | None = None
    cable: lens.Cable | None = None
    suspension: lens.Suspension | None = None
    limits: Pair | None = None
    angle: float = 0
    opacity: Unit = 1


class Movement(Timing):
    performance: pixi_assets.Performance | None = None
    gpu_particles: pixi_assets.Spray | None = None
    impact_with: Name | None = None
    impulse: rigid_body.Impulse | None = None
    drawing: list[Drawing] = Field(default_factory=list, max_length=128)
    emitter: Emitter | None = None
    # Net change over this event. A quadratic control is relative to the start.
    delta: Pair = Field(default_factory=lambda: [0.0, 0.0])
    depth_delta: float = 0
    via: Pair | None = None
    acceleration: Pair | None = None
    end_velocity: Pair | None = None
    turn: float = 0
    scale: float = Field(default=1, gt=0)
    fade: float = Field(default=0, ge=-1, le=1)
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
        if self.acceleration is not None and self.end_velocity is not None:
            raise ValueError("Choose acceleration or end_velocity")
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
    renderer: Renderer | None = None
    dof: pixi_assets.Dof | None = None
    ssao: pixi_assets.Occlusion | None = None
    cut_on: Cue | None = None
    transition: Transition | None = None
    shutter: Shutter | None = None
    # A pair overrides the layer blur over the course of this shot.
    focus_blur: dict[Layer, FocusRange] = Field(default_factory=dict)
    start: int = Field(ge=0)
    framing: Text
    pitch: float = Field(default=0, ge=-85, le=85)
    yaw: float = Field(default=0, ge=-180, le=180)
    aim_depth: float = 0
    distance: float = Field(default=1600, gt=0)
    end_zoom: float | None = Field(default=None, gt=0, le=20)
    end_center: Pair | None = Field(default=None, exclude_if=lambda v: v is None)
    zoom_ease: Literal["smooth", "linear", "in", "out"] = "smooth"
    hold: float = Field(default=0, ge=0)
    eye_offset: list[float] | None = Field(default=None,min_length=3,max_length=3)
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
    keep: list[Name] = Field(default_factory=list, max_length=32)
    match_cut: bool = True


class Animation(Contract):
    physics: rigid_body.Physics | None = None
    world: Pair
    depth_range: Pair | None = None
    style: Style
    nodes: dict[Name, Rig] = Field(min_length=1, max_length=512)
    moves: dict[Name, Movement]
    shots: list[Shot] = Field(default_factory=list, max_length=24)
    actions: list[Action] = Field(min_length=2)
    match_world: list[Name] = Field(default_factory=list)
    cover: Name | None = None
    far: Unit = 0.25
    near: float = Field(default=1.3, ge=1, le=4)
    margin: float = Field(default=0.05, ge=0, lt=0.5)


def _rotate(x, y, angle):
    a = math.radians(angle)
    return x * math.cos(a) - y * math.sin(a), x * math.sin(a) + y * math.cos(a)


def _movement(scene, name, at):
    rig = scene["rig"]
    style = rig["style"]
    dx = dy = dz = angle = fade = 0
    scale = stretch = 1
    reveal = None
    for step in rig["channels"][name]:
        move = rig["moves"][step["id"]]
        t = min(1.0, max(0.0, (at - step["from"]) / (step["to"] - step["from"])))
        if window := move.get("window"):
            t = min(1.0, max(0.0, (t - window[0]) / (window[1] - window[0])))
        u = _ease(t, move["ease"] or style["ease"], style, move)
        dz += move.get("depth_delta", 0) * u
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
        progress = min(1.0, max(0.0, u)) if move["ease"] else t
        fade += move["fade"] * progress
        if move["reveal"] and (reveal is None or at >= step["from"]):
            reveal = progress
    if scale <= 0:
        raise ValueError(f"{name}: overshoot produced a non-positive scale")
    return dx, dy, angle, scale, stretch, fade, 1 if reveal is None else reveal, dz


def _solve(node, state, frames, elbows, name):
    """Kinematic constraints in world space, before camera projection."""
    if link := node["pin"]:
        ref = frames[link["target"]]
        x, y = _world_point(ref, link["anchor"])
        angle = math.atan2(state["y"] - y, state["x"] - x)
        state.update(x=x + link["radius"] * math.cos(angle), y=y + link["radius"] * math.sin(angle))
    if node["ground"] is not None and not node.get("dynamic"):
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
    rig = scene["rig"]
    frames = {}
    elbows = {}
    for name in rig["order"]:
        node = rig["nodes"][name]
        x, y, w, h = scene["board"]["objects"][name]["box"]
        u, v = node["pivot"]
        dx, dy, angle, scale, stretch, fade, reveal, dz = _movement(scene, name, at)
        depth = (node.get("depth") or 0) + dz
        if plan := node.get("dynamics"):
            dx, dy = evaluate(plan, at)[0]
        x, y = x + w * u, y + h * v
        parent = node["parent"]
        if parent:
            frozen = node.get("released")
            p = frozen if frozen and at >= frozen["at"] else frames[parent]
            if rig.get("depth_range") and node["depth"] is not None:
                depth += p["depth"] - (rig["nodes"][parent]["depth"] or 0)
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
        if sway := node.get("sway"):
            t = math.tau * (at - scene["scene"]["start_seconds"]) / sway["period"] + sway["phase"]
            dx += sway["drift"] * math.sin(t)
            dy += sway["rise"] * math.sin(t)
            angle += sway["roll"] * math.cos(t)
        frames[name] = dict(
            x=x + dx,
            y=y + dy,
            depth=depth,
            angle=angle + node["angle"],
            scale=scale,
            pivot=node["pivot"],
            sx=w * scale / stretch,
            sy=h * scale * stretch,
            reveal=reveal,
            opacity=max(0.0, min(1.0, node["opacity"] + fade)),
        )
        if baked := node.get("baked"):
            rigid_body.sample_body(frames[name], baked, at)
        _solve(node, frames[name], frames, elbows, name)
        if node.get("catch") and at >= node["catch"]["at"]:
            lens.suspend(node, frames, frames[name], at)
        if node.get("response") and "dynamics" in rig["nodes"][node["response"]["source"]]:
            respond(node, frames[name], rig, frames, at)
        # Evaluate the actual approach at impact. Snapping early would mask a miss.
        if (link := node.get("attachment")) and at > link["at"]:
            state = frames[name]
            x, y = _world_point(state, link["anchor"])
            tx, ty = _world_point(frames[link["driver"]], link["driver_anchor"])
            state["x"] += tx - x
            state["y"] += ty - y
            state["depth"] = frames[link["driver"]]["depth"]
        if (limits := rig.get("depth_range")) and node["depth"] is not None:
            if not limits[0] <= frames[name]["depth"] <= limits[1]:
                raise ValueError(f"{name}: pivot outside depth_range at {at:g}s")
    return frames


def _camera(scene, at, frames):
    rig = scene["rig"]
    shots = rig["shots"]
    i = max(j for j, s in enumerate(shots) if s["at"] <= at)
    shot = shots[i]

    def aim(s, t, states):
        if s.get("hold") and t > s["until"] - s["hold"]:
            t = s["until"] - s["hold"]
            states = world_at(scene, t)
        aim_depth = s.get("aim_depth", 0)
        if s["target"]:
            follow = min(
                scene["scene"]["end_seconds"],
                max(scene["scene"]["start_seconds"], t + s["look_ahead"] - s["lag"]),
            )
            subject = (states if t == follow else world_at(scene, follow))[s["target"]]
            w, h = scene["board"]["canvas"]
            node = rig["nodes"][s["target"]]
            if node.get("depth") is not None:
                x, y = subject["x"], subject["y"]
                if rig.get("depth_range"):
                    aim_depth = subject["depth"]
                    if eye := s.get("eye_offset"):
                        # Convert a mounted eye position to the orbit model's aim point.
                        pitch, yaw = math.radians(s["pitch"]), math.radians(s["yaw"])
                        reach = s["distance"] * math.cos(pitch)
                        x += eye[0] - reach * math.sin(yaw)
                        y += eye[1] + s["distance"] * math.sin(pitch)
                        aim_depth += eye[2] - reach * math.cos(yaw)
                else:
                    y += node["depth"] * math.tan(math.radians(s["pitch"]))
            else:
                depth = {"near": rig["near"], "middle": 1, "far": rig["far"]}[node["layer"]]
                if not depth:
                    raise ValueError("Cannot track an object on a fixed backdrop")
                x, y = w / 2 + (subject["x"] - w / 2) / depth, h / 2 + (subject["y"] - h / 2) / depth
        else:
            x, y = s["center"]
        age = t - s["at"]
        shake = s["shake"] * math.exp(-5 * age)
        zoom = s["zoom"]
        if s.get("end_zoom") or s.get("end_center"):
            travel = s["until"] - s["at"] - s.get("hold", 0)
            u = _ease(min(1, age / travel), s.get("zoom_ease", "smooth"), rig["style"])
            if s.get("end_zoom"):
                zoom += (s["end_zoom"] - zoom) * u
            if s.get("end_center"):
                x += (s["end_center"][0] - x) * u
                y += (s["end_center"][1] - y) * u
        return (
            x + s["offset"][0] + shake * math.sin(85 * age),
            y + s["offset"][1] + shake * math.sin(63 * age),
            zoom,
            s["angle"],
            s.get("pitch", 0),
            s.get("distance", 1600),
            s.get("yaw", 0),
            aim_depth,
        )

    end = aim(shot, at, frames)
    if not i or at >= shot["at"] + shot["blend"]:
        return end
    initial = world_at(scene, shot["at"])
    prior = shots[i - 1]
    start = _protect(scene, initial, shot["at"], aim(prior, shot["at"], initial), shot=prior)
    u = _ease((at - shot["at"]) / shot["blend"], "smooth", rig["style"])
    return tuple(a + (b - a) * u for a, b in zip(start, end))


def _world_anchor(state, uv):
    u, v = state["pivot"]
    x, y = (uv[0] - u) * state["sx"], (uv[1] - v) * state["sy"]
    if q := state.get("rotation"):
        dx, dy, dz = rigid_body.rotate3(q, x, y, 0)
    else:
        dx, dy = _rotate(x, y, state["angle"])
        dz = 0
    return state["x"] + dx, state["y"] + dy, state["depth"] + dz


def _world_point(state, uv):
    return _world_anchor(state, uv)[:2]


def _protect(scene, frames, at, camera, *, shot=None, samples=None):
    """Keep the least possible correction to the director's blended aim and zoom."""
    rig = scene["rig"]
    if shot is None:
        shot = next(s for s in reversed(rig["shots"]) if s["at"] <= at)
    if not shot.get("keep"):
        return camera
    x, y, zoom, angle, pitch, distance, yaw, aim_depth = camera
    corners = []
    states = samples or [(at, frames, shot["keep"])]
    for t, poses, protected in states:
        for name in protected:
            if poses[name]["opacity"] <= 0:
                raise ValueError(f"{name}: invisible camera subject at {t:g}s")
            for uv in ((0, 0), (0, 1), (1, 0), (1, 1)):
                corners.append(_rotate(*_world_point(poses[name], uv), -angle))
    extents = [(min(axis), max(axis)) for axis in zip(*corners)]
    safe = [size * (0.5 - rig["margin"]) for size in scene["board"]["canvas"]]
    for half, (lo, hi) in zip(safe, extents):
        if hi > lo:
            zoom = min(zoom, 2 * half / (hi - lo))
    local = _rotate(x, y, -angle)
    corrected = [
        max(hi - half / zoom, min(center, lo + half / zoom))
        for center, half, (lo, hi) in zip(local, safe, extents)
    ]
    cx, cy = _rotate(*corrected, angle)
    canvas = scene["board"]["canvas"]
    project = lens.camera_model((cx, cy, 1, angle, pitch, distance, yaw, aim_depth), canvas)
    for t, poses, protected in states:
        for name in protected:
            if rig["nodes"][name].get("depth") is None:
                continue
            box = lens.spatial_pose(name, poses, rig, t, project)["box"]
            for i, size in enumerate(canvas):
                radius = max(abs(box[i] - size / 2), abs(box[i] + box[i + 2] - size / 2))
                if radius:
                    zoom = min(zoom, safe[i] / radius)
    return cx, cy, zoom, angle, pitch, distance, yaw, aim_depth


def camera_at(scene, at):
    frames = world_at(scene, at)
    return _protect(scene, frames, at, _camera(scene, at, frames))


def _lock_composition(scene, shot, following):
    """Fit a fixed camera once, so protection doesn't chase the subject at the frame edge."""
    if (not shot["keep"] or shot["target"] or shot["shake"] or shot["blend"]
            or shot["end_zoom"] or shot.get("end_center")):
        return
    start, stop = shot["at"], math.nextafter(shot["until"], -math.inf)
    times = [start] + [b["at"] for b in scene["board"]["beats"] if start < b["at"] < stop] + [stop]
    samples = []
    required = set(shot["keep"])
    for name in shot["keep"]:
        if cable := scene["rig"]["nodes"][name]["cable"]:
            required.update(cable[k] for k in ("left", "right", "load"))
    for a, b in itertools.pairwise(times):
        for i in range(32):
            at = a + (b - a) * i / 32
            poses = world_at(scene, at)
            samples.append((at, {name: poses[name] for name in required}, shot["keep"]))
    protected = set(shot["keep"])
    if following and following["blend"]:
        protected.update(following["keep"])
    samples.append((stop, world_at(scene, stop), protected))
    frames = samples[0][1]
    camera = _camera(scene, start, frames)
    x, y, shot["zoom"], *_ = _protect(scene, frames, start, camera, samples=samples)
    shot["center"] = [x - shot["offset"][0], y - shot["offset"][1]]


def _check_cover(pose, canvas, at):
    x, y, w, h = pose["box"]
    u, v = pose["pivot"]
    for a in (0, canvas[0]):
        for b in (0, canvas[1]):
            dx, dy = _rotate(a - x - u * w, b - y - v * h, -pose["angle"])
            if (
                pose["opacity"] < 1
                or not -u * w - 1e-6 <= dx <= (1 - u) * w + 1e-6
                or not -v * h - 1e-6 <= dy <= (1 - v) * h + 1e-6
            ):
                raise ValueError(f"Camera exposes backdrop edge at {at:g}s. Extend cover or tighten shot")


def _check_supports(rig, frames, at):
    for lock in rig.get("locks", []):
        body = rig["nodes"][lock["body"]]
        grounded = at >= body["dynamics"]["touchdown"]
        last = -math.inf
        for name, expected in lock["points"]:
            state = frames[name]
            x, y = _world_point(state, body["supports"][name])
            if x < last - 1e-5:
                raise ValueError(f"{name}: supports cross at {at:g}s")
            if y > body["ground"] + 1e-5:
                raise ValueError(f"{name}: support penetrates ground at {at:g}s")
            if grounded and (
                abs(y - body["ground"]) > 0.1 or abs(x - expected) > 0.1 or not state["opacity"]
            ):
                raise ValueError(f"{name}: support must stay planted at {at:g}s")
            last = x


def _bind_supports(scene):
    rig = scene["rig"]
    rig["locks"] = []
    for name, node in rig["nodes"].items():
        if not node["supports"]:
            continue
        at = node.get("dynamics", {}).get("touchdown")
        if at is None:
            raise ValueError(f"{name}: supports require touchdown")
        poses = world_at(scene, at)
        points = []
        for child, uv in node["supports"].items():
            leg = rig["nodes"].get(child)
            if not leg or leg["parent"] != name or leg["release"] is not None:
                raise ValueError(f"{child}: support must be an attached child of {name}")
            points.append((child, _world_point(poses[child], uv)[0]))
        rig["locks"].append(dict(body=name, points=sorted(points, key=lambda pair: pair[1])))


def sample(scene, at, *, with_camera=False):
    poses, camera, _ = reference_frame(scene, at)
    return (poses, camera[:4]) if with_camera else poses


def reference_frame(scene, at):
    """Solve all three validation spaces in a single evaluation."""
    rig = scene["rig"]
    frames = world_at(scene, at)
    _check_supports(rig, frames, at)
    camera = _protect(scene, frames, at, _camera(scene, at, frames))
    cx, cy, zoom, angle, _pitch, distance = camera[:6]
    project = lens.camera_model(camera, scene["board"]["canvas"])
    w, h = scene["board"]["canvas"]
    result = {}
    for name, state in frames.items():
        node = rig["nodes"][name]
        if node.get("dynamic") and node["ground"] is not None and state["y"] > node["ground"] + 1e-5:
            raise ValueError(f"{name}: pivot penetrates ground at {at:g}s")
        if node.get("depth") is not None:
            result[name] = lens.spatial_pose(name, frames, rig, at, project)
            result[name]["distance"] = distance
            continue
        screen = node.get("screen")
        depth = 0 if screen else {"far": rig["far"], "middle": 1, "near": rig["near"]}[node["layer"]]
        magnification, roll = (1, 0) if screen else (zoom, angle)
        x, y = _rotate(
            state["x"] - w / 2 - (cx - w / 2) * depth, state["y"] - h / 2 - (cy - h / 2) * depth, -roll
        )
        u, v = node["pivot"]
        width, height = state["sx"] * magnification, state["sy"] * magnification
        result[name] = dict(
            box=[w / 2 + x * magnification - u * width, h / 2 + y * magnification - v * height, width, height],
            angle=state["angle"] - roll,
            opacity=state["opacity"],
            pivot=node["pivot"],
            z=node["z"],
            reveal=state["reveal"],
        )
    if rig.get("depth_range"):
        resolve_visibility(result, distance)
    shot = next(s for s in reversed(rig["shots"]) if s["at"] <= at)
    for n in shot.get("keep", []):
        if "paths" in result[n]:
            x, y, a, b = result[n]["box"]
            if min(x / w, y / h, 1 - (x + a) / w, 1 - (y + b) / h) < rig["margin"] - 1e-6:
                raise ValueError(
                    f"{n}: protected geometry cropped at {at:g}s. Widen shot or adjust distance"
                )
    if rig.get("cover"):
        _check_cover(result[rig["cover"]], (w, h), at)
    return result, camera, frames


def _bounds(pose, canvas):
    if "paths" in pose:
        x, y, w, h = pose["box"]
        if not pose["opacity"] or x >= canvas[0] or y >= canvas[1] or x + w <= 0 or y + h <= 0:
            return None
        return pose["box"]
    corners = [point(pose, uv) for uv in ((0, 0), (0, 1), (1, 0), (1, 1))]
    xs, ys = zip(*corners)
    if not pose["opacity"] or min(xs) >= canvas[0] or min(ys) >= canvas[1] or max(xs) <= 0 or max(ys) <= 0:
        return None
    return [min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys)]


def validate_space(key, rig):
    nodes = rig["nodes"]
    if limits := rig.get("depth_range"):
        if limits[0] >= limits[1] or not any(n["depth"] is not None for n in nodes.values()):
            raise ValueError(f"{key}: depth_range needs increasing bounds and spatial geometry")
        for name, node in nodes.items():
            if (node["depth"] is None) == (node["layer"] == "middle"):
                raise ValueError(f"{name}: use middle for solids, near or far for flat overlays")
            if node["depth"] is not None and not limits[0] <= node["depth"] <= limits[1]:
                raise ValueError(f"{name}: initial pivot outside depth_range")


def _order(nodes):
    ordered = []
    dependencies = {}
    for name, node in nodes.items():
        dependencies[name] = {
            v
            for v in (
                node["parent"],
                node["look_at"],
                (node["response"] or {}).get("source"),
                (node["suspension"] or {}).get("support"),
                (node["pin"] or {}).get("target"),
                (node.get("attachment") or {}).get("driver"),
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
            if node["depth"] is not None and part["kind"] not in ("rect", "cylinder", "sphere"):
                raise ValueError(f"{name}: spatial art uses rect, sphere or cylinder solids")
            if node["depth"] is None and part["kind"] in ("cylinder", "sphere"):
                raise ValueError(f"{name}: cylinder or sphere needs a spatial depth")
            material = part.pop("material")
            if material not in style["materials"]:
                raise ValueError(f"{name}: missing material {material}")
            part.update(style["materials"][material], light=style["light"])
            if part.get("pbr") and (node["depth"] is None or node["cable"]):
                raise ValueError(f"{name}: PBR requires a solid with depth")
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


def _bind_contacts(rig, beats):
    nodes = rig["nodes"]
    for action in rig["actions"]:
        name, i, j = action["subject"], action["start"], action["end"]
        if name not in nodes or not 0 <= i < j < len(beats):
            raise ValueError(f"{name}: expected a tracked subject and ordered beat indices")
        relation = action["relation"]
        if not relation:
            continue
        target = relation["target"]
        if target not in nodes or target == name:
            raise ValueError(f"{name}: invalid relation target")
        if relation["kind"] != "contact":
            continue
        a, b = nodes[name], nodes[target]
        if (
            a["layer"] != b["layer"]
            or (a["depth"] is None) != (b["depth"] is None)
            or (not rig.get("depth_range") and a["depth"] != b["depth"])
        ):
            raise ValueError(f"{name}: contact needs the same depth plane")
        if relation.get("after") not in {"attach_subject", "attach_target"}:
            continue
        follower, driver = name, target
        anchor, other = relation["anchor"], relation["target_anchor"]
        if relation["after"] == "attach_target":
            follower, driver, anchor, other = driver, follower, other, anchor
        node = nodes[follower]
        if any(node.get(k) for k in ("attachment", "pin", "arm", "cable", "response", "suspension")):
            raise ValueError(f"{follower}: conflicting contact constraints")
        node["attachment"] = {
            "at": beats[j]["at"],
            "driver": driver,
            "anchor": anchor,
            "driver_anchor": other,
        }


def _contact_gap(scene, name, relation, at):
    return _anchor_distance(world_at(scene, at), name, relation)


def _anchor_distance(frame, name, relation):
    return math.dist(
        _world_anchor(frame[name], relation["anchor"]),
        _world_anchor(frame[relation["target"]], relation["target_anchor"]),
    )


def _check_contacts(scene):
    beats = scene["board"]["beats"]
    for action in scene["actions"]:
        relation = action["relation"]
        if not relation or relation["kind"] != "contact":
            continue
        name = action["subject"]
        t = beats[action["end"]]["at"]
        gap = _contact_gap(scene, name, relation, t)
        attached = relation.get("after") in {"attach_subject", "attach_target"}
        if gap > (0.1 if attached else 2):
            raise ValueError(f"{name}: contact fails at {t:g}s, world gap {gap:g}px")


def compile_scene(key, scene, data, canvas, previous, *, renderer: Renderer | None = None):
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
    _bind_contacts(rig, beats)
    validate_space(key, rig)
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
        if step["phase"] in {"process", "reaction"} and (n, i, j) not in proofs:
            raise ValueError(f"{key}/{step['id']}: missing subject motion proof")
        move = rig["moves"][step["id"]]
        if step["intent"] and move.get("window"):
            raise ValueError(f"{n}: time physical commands with event cues instead of window")
        if move.get("depth_delta") and (not rig.get("depth_range") or nodes[n]["depth"] is None):
            raise ValueError(f"{n}: depth travel requires a solid and depth_range")
        if not step["intent"] and (move["acceleration"] is not None or move["end_velocity"] is not None):
            raise ValueError(f"{n}: declare the event intent before planning acceleration")
        if step["intent"] in {"separate", "touchdown"}:
            kind = "contact" if step["intent"] == "touchdown" else "separate"
            if not any(
                (a["subject"], a["start"], a["end"]) == (n, i, j)
                and a["relation"]
                and a["relation"]["kind"] == kind
                and (kind == "contact" or a["relation"]["target"] == nodes[n]["parent"])
                for a in rig["actions"]
            ):
                raise ValueError(f"{n}: {step['intent']} needs a {kind} motion proof")
        rig["channels"][n].append({**step, "from": beats[i]["at"], "to": beats[j]["at"]})
    if rig["cover"] is not None and (rig["cover"] not in nodes or nodes[rig["cover"]]["depth"] is not None):
        raise ValueError(f"{key}: cover needs a known flat backdrop")
    end = scene["end_seconds"]
    objects = {
        n: {**obj, **layout["placements"][n], "z": nodes[n]["z"]} for n, obj in setting["objects"].items()
    }
    compiled = dict(
        scene=scene,
        direction=data["direction"],
        events=events,
        rig=rig,
        board=dict(objects=objects, beats=beats, canvas=canvas),
        camera=layout["camera"],
        continuity=staging["continuity"],
        carry=staging["carry"],
        subjects=setting["subjects"],
        actions=rig["actions"],
    )
    for n in rig["order"]:
        node = nodes[n]
        node["dynamic"] = (
            node["velocity"] is not None
            or node["gravity"] > 0
            or any(s["intent"] for s in rig["channels"][n])
            or bool(
                n in rig["match_world"]
                and previous
                and previous["rig"]["nodes"].get(n, {}).get("dynamics")
            )
        )
        if node.get("attachment") and node["dynamic"]:
            raise ValueError(f"{n}: use touchdown or suspension for a dynamic body")
        if node["release"] is not None:
            if node["release"] >= len(beats):
                raise ValueError(f"{n}: release outside beats")
            at = beats[node["release"]]["at"]
            dx, dy, *_ = _movement(compiled, n, at)
            node["released"] = dict(world_at(compiled, at)[node["parent"]], at=at, dx=dx, dy=dy)
        compile_body(compiled, n, previous, world_at)
        if node["dynamic"] and any((nodes[m]["arm"] or {}).get("lower") == n for m in nodes):
            raise ValueError(f"{n}: an IK driven joint cannot own a dynamic pivot")
        if response := node["response"]:
            source = response["source"]
            if "dynamics" not in nodes[source]:
                raise ValueError(f"{n}: response needs a dynamic source")
            if response["signal"] == "proximity" and nodes[source]["ground"] is None:
                raise ValueError(f"{n}: proximity needs source ground")
            if response["signal"] == "exhaust" and (
                node["parent"] != source
                or node["pivot"] != [0.5, 0]
                or node["release"] is not None
                or node["pin"]
                or node["angle"]
                or rig["channels"][n]
            ):
                raise ValueError(f"{n}: exhaust must be a fixed top-center child of its driver")
    rigid_body.bake(compiled, world_at)
    lens.bind_catches(compiled, world_at)
    _check_contacts(compiled)
    from lib.animation_direction import plan_motion, direct_cuts, validate_art

    validate_art(compiled)
    compiled["timing"] = plan_motion(compiled, world_at)
    automatic = not rig["shots"]
    if automatic:
        rig["shots"] = [
            Shot.model_validate(s).model_dump() for s in lens.direct(compiled, world_at, _world_point)
        ]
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
        if any(nodes.get(n, {}).get("screen") for n in [s["target"], *s["keep"]]):
            raise ValueError(f"{key}: camera cannot track or frame screen captions")
        if s.get("end_center") and s["target"]:
            raise ValueError(f"{key}: end_center requires a manual center instead of tracking")
        if (s.get("yaw") or s.get("aim_depth")) and not rig.get("depth_range"):
            raise ValueError(f"{key}: yaw and aim_depth require depth_range")
        if s["target"] and s.get("aim_depth"):
            raise ValueError(f"{key}: tracking supplies its own aim_depth")
        if s.get("eye_offset") and (
            not rig.get("depth_range") or not s["target"] or nodes[s["target"]]["depth"] is None
            or s["keep"] or any(s["offset"])
        ):
            raise ValueError("Mount eye_offset on a spatial target without keep or a second offset")
        if any(n not in nodes or nodes[n]["layer"] != "middle" for n in s["keep"]):
            raise ValueError(f"{key}: keep requires known middle-plane subjects")
        s["at"] = beats[s["start"]]["at"] if index else scene["start_seconds"]
    direct_cuts(compiled, automatic, previous, world_at)
    pixi_assets.direct(compiled)
    for i, shot in enumerate(shots):
        following = shots[i + 1] if i + 1 < len(shots) else None
        shot["until"] = following["at"] if following else end
        if shot.get("hold") and (
            shot["hold"] + shot["blend"] >= shot["until"] - shot["at"] or shot["keep"]
        ):
            raise ValueError("Camera hold needs time after the blend and no automatic keep correction")
        if automatic and shot["target"] and not shot["end_zoom"] and not shot["keep"]:
            # Let small recoil or sway play against a stable set.
            a, b = shot["at"], math.nextafter(shot["until"], -math.inf)
            path = [camera_at(compiled, a + (b - a) * k / 16) for k in range(16)] + [camera_at(compiled, b)]
            axes = list(zip(*path))[:2]
            if all(v[7] == path[0][7] for v in path) and all(
                (max(v) - min(v)) * shot["zoom"] <= size * 0.05 for v, size in zip(axes, canvas)
            ):
                shot["aim_depth"] = path[0][7]
                shot.update(target=None, lag=0, center=[(min(v) + max(v)) / 2 for v in axes], offset=[0, 0])
        _lock_composition(compiled, shot, following)
    _bind_supports(compiled)
    lens.stabilize(compiled, camera_at, sample)
    # Reject a camera pan presented as the event, even if it moves the landmarks.
    for step in events["steps"]:
        if step["phase"] not in {"process", "reaction"}:
            continue
        n = step["subject"]
        start, end = (beats[step[k]]["at"] for k in ("start", "end"))
        a = world_at(compiled, start)[n]
        if not any(
            not math.isclose(a[k], b[k], abs_tol=1e-5)
            or (a.get("rotation") and rigid_body.turn(a, b) > 1e-5)
            for t in (1, 0.5, 0.25, 0.75, 0.125, 0.375, 0.625, 0.875)
            for b in (world_at(compiled, start + (end - start) * t)[n],)
            for k in ("x", "y", "depth", "angle", "sx", "sy")
        ):
            from lib.animation_direction import changes_contour

            if not changes_contour(rig, step):
                raise ValueError(f"{key}/{n}: camera or opacity alone cannot prove an action")
    for name in rig["match_world"]:
        if not previous or name not in previous["rig"]["nodes"] or name not in nodes:
            raise ValueError(f"{name}: missing world handoff")
        before = world_at(previous, previous["scene"]["end_seconds"])[name]
        after = world_at(compiled, scene["start_seconds"])[name]
        if (
            before.keys() != after.keys()
            or any(
                not math.isclose(value, after[field], abs_tol=1e-6, rel_tol=0)
                if isinstance(value, (float, int))
                else value != after[field]
                for field, value in before.items()
                if field != "rotation"
            )
            or (before.get("rotation") and rigid_body.turn(before, after) > 1e-4)
            or previous["rig"]["nodes"][name]["parts"] != nodes[name]["parts"]
            or (previous["rig"]["nodes"][name].get("depth") is None) != (nodes[name]["depth"] is None)
        ):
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
    compiled["motion_review"] = review_motion(compiled)
    lens.validate_coverage(compiled)
    compiled["shot_list"] = lens.coverage(compiled, camera_at, sample)
    route_shots(compiled, renderer)
    return compiled


def framing_notes(scene):
    """Check composition in projected pixels at every focus handoff."""
    w, h = scene["board"]["canvas"]
    margin = scene["rig"]["margin"]
    for shot in scene["shot_list"]:
        delta = shot.get("cut_delta_px")
        if delta and max(abs(delta[0]) / w, abs(delta[1]) / h) >= 0.1:
            yield f"{shot['at']:g}s: focus jumps {delta}px at cut. Check the handoff or change the framing."
    pushes = sum(bool(s["end_zoom"] and s["end_zoom"] != s["zoom"]) for s in scene["shot_list"])
    if len(scene["shot_list"]) >= 3 and pushes * 3 >= 2 * len(scene["shot_list"]):
        yield f"{pushes} shots change magnification. Check that each push or pull reveals new information."
    for b in scene["board"]["beats"]:
        name = b["focus"]
        x, y, a, c = b["move"][name]
        if min(x / w, y / h, 1 - (x + a) / w, 1 - (y + c) / h) < margin:
            yield f"{b['at']:g}s: {name} enters the reserved frame margin"


def review_motion(scene):
    """Inspect paths between beats before the more expensive decoded-video checks."""
    rig = scene["rig"]
    beats = scene["board"]["beats"]
    report = []
    for step in scene["events"]["steps"]:
        if step["phase"] not in {"process", "reaction"} and not step.get("intent"):
            continue
        name, i, j = step["subject"], step["start"], step["end"]
        start, end = beats[i]["at"], beats[j]["at"]
        times = [start + (end - start) * k / 16 for k in range(16)] + [end]
        states = [world_at(scene, t) for t in times]
        path = [(frame[name]["x"], frame[name]["y"], frame[name]["depth"]) for frame in states]
        distances = [math.dist(a, b) for a, b in itertools.pairwise(path)]
        entry = dict(
            step=step["id"],
            subject=name,
            intent=step["intent"],
            travel_px=round(sum(distances), 3),
            warnings=[],
        )
        for action in scene["actions"]:
            relation = action["relation"]
            if (action["subject"], action["start"], action["end"]) != (name, i, j):
                continue
            if not relation or relation["kind"] != "contact":
                continue
            duration = min(1.0, scene["scene"]["end_seconds"] - end)
            peak = max(_contact_gap(scene, name, relation, end + duration * k / 16) for k in range(17))
            entry["post_contact_gap_px"] = max(entry.get("post_contact_gap_px", 0), round(peak, 3))
            if not relation.get("after") and peak > 2:
                entry["warnings"].append(
                    f"Contact with {relation['target']} opens by {peak:.1f}px. Confirm rebound or set relation.after."
                )
        if step["intent"]:
            plan = rig["nodes"][name]["dynamics"]
            entry.update(start_velocity=evaluate(plan, start)[1], end_velocity=evaluate(plan, end)[1])
            for t in times:
                pose = sample(scene, t)[name]
                if _bounds(pose, scene["board"]["canvas"]) is None:
                    raise ValueError(f"{name}: motion leaves frame at {t:g}s")
        else:
            if sum(distances) and max(distances) > sum(distances) * 0.45:
                entry["warnings"].append("Abrupt travel. Check for a slide change or a missed contact.")
            move = rig["moves"][step["id"]]
            if (
                any(move["delta"])
                and move["behavior"] == "move"
                and not move["via"]
                and not move["turn"]
                and not move["hop"]
                and not rig["nodes"][name]["parent"]
            ):
                entry["warnings"].append(
                    "Translation alone. Check the driver, path and environmental response."
                )
        if step["intent"] in {"separate", "touchdown"}:
            kind = "separate" if step["intent"] == "separate" else "contact"
            relation = next(
                a["relation"]
                for a in scene["actions"]
                if (a["subject"], a["start"], a["end"]) == (name, i, j)
                and a["relation"]
                and a["relation"]["kind"] == kind
                and (kind == "contact" or a["relation"]["target"] == rig["nodes"][name]["parent"])
            )
            target = relation["target"]
            if rig["nodes"][target]["layer"] != rig["nodes"][name]["layer"]:
                raise ValueError(f"{name}: contact needs the same depth plane")

            gaps = [_anchor_distance(frame, name, relation) for frame in states]
            if kind == "separate":
                if gaps[0] > 2 or gaps[-1] < 4 or any(a > b + 0.1 for a, b in itertools.pairwise(gaps)):
                    raise ValueError(f"{name}: separation must open from a shared anchor")
            else:
                if relation["anchor"] != rig["nodes"][name]["pivot"]:
                    raise ValueError(f"{name}: use the contact pivot for touchdown")
                finish = scene["scene"]["end_seconds"]
                for k in range(17):
                    t = end + (finish - end) * k / 16
                    frame = world_at(scene, t)
                    _check_supports(rig, frame, t)
                    if _anchor_distance(frame, name, relation) > 0.1:
                        raise ValueError(f"{name}: contact slides after touchdown at {t:g}s")
        report.append(entry)
    return report
