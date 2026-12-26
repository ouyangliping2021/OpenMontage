"""Analytic, seekable 2D motion in world pixels and seconds (+Y points down)."""

import math
from typing import Literal

from pydantic import Field

from lib.production_plan import Contract, Name


class Response(Contract):
    source: Name
    signal: Literal["exhaust", "proximity", "speed"]
    full: float = Field(gt=0)
    flutter: float = Field(default=0, ge=0, le=0.4)
    decay: float = Field(default=0, ge=0)


def _advance(x, v, a, dt):
    return (
        [p + dt * (u + g * dt / 2) for p, u, g in zip(x, v, a)],
        [u + g * dt for u, g in zip(v, a)],
    )


def evaluate(plan, at):
    """Channels start at release. Between commands a free body keeps its velocity."""
    if at < plan["at"]:
        return [0, 0], [0, 0], [0, 0]
    for segment in reversed(plan["segments"]):
        if at >= segment["at"]:
            pos, velocity = _advance(
                segment["offset"], segment["velocity"], segment["acceleration"], at - segment["at"]
            )
            return pos, velocity, segment["drive"]
    raise ValueError("Missing initial motion segment")


def _check_intent(label, kind, v, end, a, drive):
    speed, final = math.hypot(*v), math.hypot(*end)
    if kind == "coast" and math.hypot(*drive) > 1e-7:
        raise ValueError(f"{label}: coasting requires zero applied drive")
    if kind == "accelerate" and (final <= speed or sum(u * g for u, g in zip(v, a)) < -1e-6):
        raise ValueError(f"{label}: acceleration must increase speed throughout")
    # v(t) dot a is linear and increasing. Its maximum is at the end.
    if kind in {"brake", "touchdown"} and (final >= speed or sum(u * g for u, g in zip(end, a)) > 1e-6):
        raise ValueError(f"{label}: braking must reduce speed without reversing")
    if kind == "steer" and abs(v[0] * end[1] - v[1] * end[0]) < 1e-6:
        raise ValueError(f"{label}: steering needs a change in heading")
    if kind == "touchdown" and (v[1] <= 0 or final > 1e-6):
        raise ValueError(f"{label}: touchdown must descend to rest")


def compile_body(scene, name, previous, world_at):
    rig = scene["revideo"]
    node = rig["nodes"][name]
    steps = rig["channels"][name]
    commands = sorted((s for s in steps if s.get("intent")), key=lambda s: s["from"])
    if not node["dynamic"]:
        return
    if node["pin"] or node["arm"] or node["response"] or (node["parent"] and "released" not in node):
        raise ValueError(f"{name}: a dynamic pivot must be free or released")
    for s in steps:
        m = rig["moves"][s["id"]]
        if any(m["delta"]) or m["via"] or m["hop"] or m["foot"] or m["squash"] or m["scale"] != 1:
            raise ValueError(f"{name}: do not mix rigid dynamics with translation or deformation")
    start = scene["scene"]["start_seconds"]
    v = node["velocity"]
    y0 = rig["origins"][name][1]
    if "released" in node:
        at = node["released"]["at"]
        if v is not None or at <= start:
            raise ValueError(f"{name}: release inherits motion and needs a preceding interval")
        # The pivot velocity includes parent rotation, scale and articulated ancestors.
        h = min(1e-4, (at - start) / 3)
        samples = [world_at(scene, at - i * h)[name] for i in range(3)]
        v = [(3 * samples[0][k] - 4 * samples[1][k] + samples[2][k]) / (2 * h) for k in ("x", "y")]
        y0 = samples[0]["y"]
        start = at
    elif name in rig["match_world"] and previous:
        prior = previous["revideo"]["nodes"].get(name, {}).get("dynamics")
        if prior:
            inherited = evaluate(prior, previous["scene"]["end_seconds"])[1]
            if v is not None and math.dist(v, inherited) > 1e-5:
                raise ValueError(f"{name}: velocity discontinuity across cut")
            v = inherited
    v = v or [0, 0]
    ground = node["ground"]
    gravity = node["gravity"]
    plan = {"at": start, "segments": [], "touchdown": None}
    offset = [0, 0]
    cursor = start

    def segment(until, acceleration, label):
        nonlocal offset, v, cursor
        dt = until - cursor
        if dt < 0:
            raise ValueError(f"{name}/{label}: overlapping motion or command before release")
        plan["segments"].append(
            {
                "at": cursor,
                "offset": offset,
                "velocity": v,
                "acceleration": acceleration,
                "step": label,
                "drive": [acceleration[0], acceleration[1] - gravity]
                if plan["touchdown"] is None
                else [0, 0],
            }
        )
        if ground is not None:
            times = [0, dt]
            if acceleration[1] < 0:
                times.append(max(0, min(dt, -v[1] / acceleration[1])))
            if any(y0 + _advance(offset, v, acceleration, t)[0][1] > ground + 1e-5 for t in times):
                raise ValueError(f"{name}/{label}: ground penetration")
        offset, v = _advance(offset, v, acceleration, dt)
        cursor = until

    for s in commands:
        label, kind = s["id"], s["intent"]
        if plan["touchdown"] is not None:
            raise ValueError(f"{name}/{label}: movement after locked touchdown")
        if s["from"] != cursor:
            segment(s["from"], [0, gravity], "drift")
        if kind == "separate" and (node["release"] != s["start"] or not node["parent"]):
            raise ValueError(f"{label}: separation must start at attachment release")
        move = rig["moves"][label]
        dt = s["to"] - cursor
        ax, ay = move["acceleration"] or [0, 0]
        a = [ax, ay + gravity]
        if move["end_velocity"] is not None:
            a = [(end - u) / dt for end, u in zip(move["end_velocity"], v)]
        end_v = _advance(offset, v, a, dt)[1]
        _check_intent(label, kind, v, end_v, a, [a[0], a[1] - gravity])
        segment(s["to"], a, label)
        if kind == "touchdown":
            if ground is None or abs(y0 + offset[1] - ground) > 1e-5:
                raise ValueError(f"{name}/{label}: touchdown pivot must reach ground at {cursor:g}s")
            plan["touchdown"] = cursor
            v = [0, 0]
    segment(scene["scene"]["end_seconds"], [0, 0 if plan["touchdown"] is not None else gravity], "drift")
    node["dynamics"] = plan


def respond(node, state, rig, frames, at):
    """Map measured motion to secondary art without independent animation clocks."""
    spec = node["response"]
    source = spec["source"]
    parent = rig["nodes"][source]
    plan = parent["dynamics"]
    _, velocity, drive = evaluate(plan, at)
    signal = spec["signal"]
    if signal == "exhaust":
        value = math.hypot(*drive)
        # Art extends from the nozzle along local +Y, opposite the applied acceleration.
        state["angle"] = math.degrees(math.atan2(drive[0], -drive[1])) if value else 0.0
    elif signal == "speed":
        value = math.hypot(*velocity)
    else:
        value = spec["full"] - (parent["ground"] - frames[source]["y"])
    strength = min(1, max(0, value / spec["full"]))
    if spec["decay"] and plan["touchdown"] is not None:
        strength *= math.exp(-max(0, at - plan["touchdown"]) / spec["decay"])
    state["opacity"] *= strength
    gain = max(0.001, strength * (1 + spec["flutter"] * math.sin(37 * at)))
    state["sy"] *= gain
    if signal != "exhaust":
        state["sx"] *= gain
