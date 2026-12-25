"""Event coverage and perspective projection. World Y is down, Z toward the audience."""

import math
from typing import Literal

from pydantic import Field

from lib.production_plan import Contract, Name

Emphasis = Literal["establish", "approach", "align", "contact", "absorb", "settle", "detail", "follow"]


class Sway(Contract):
    period: float = Field(gt=0)
    rise: float = 0
    drift: float = 0
    roll: float = 0
    phase: float = 0


class Suspension(Contract):
    support: Name
    contact: int = Field(gt=0)
    drop: float = Field(gt=0)
    frequency: float = Field(gt=0)
    damping: float = Field(gt=0)


class Cable(Contract):
    left: Name
    right: Name
    load: Name
    sag: float = Field(ge=0)
    width: float = Field(gt=0)
    offset_z: float = 0
    grip: float = Field(default=0, ge=0)


# Pitch, nominal magnification, framing and reason. No subject-name heuristics.
VIEWS = {
    "establish": (0, 0.91, "wide", "Establish scale and spatial relationships"),
    "approach": (-34, 1.23, "low", "Look up into the approach and keep a foreground reference"),
    "align": (56, 1.08, "high", "Read the gap and lateral correction from above"),
    "contact": (0, 2.55, "insert", "Hold both sides of the contact through impact"),
    "absorb": (-12, 1.43, "medium", "Follow the load into the support"),
    "settle": (0, 0.96, "wide", "Restore the full space and show residual motion"),
    "detail": (0, 2.1, "insert", "Isolate the active mechanism"),
    "follow": (0, 1.24, "medium", "Follow the moving subject"),
}


def direct(scene, world_at, world_point):
    """Cut on a change of visual question. Leave room before and after impact."""
    rig = scene["revideo"]
    beats = scene["board"]["beats"]
    start, end = scene["scene"]["start_seconds"], scene["scene"]["end_seconds"]
    cuts = {0: ("establish", beats[0]["focus"])}
    contacts = {n["suspension"]["contact"] for n in rig["nodes"].values() if n["suspension"]}
    approaches = set()
    pairs = {}
    for step in scene["events"]["steps"]:
        i, subject = step["start"], step["subject"]
        view = step["emphasis"]
        node = rig["nodes"][subject]
        support = node["suspension"]
        if step["intent"] == "separate":
            pairs[i] = [subject, node["parent"]]
        if support and step["end"] == support["contact"]:
            view = "contact"
        elif support and not view and i:
            if i > support["contact"] and step["phase"] != "settle":
                view = "absorb"
            elif i < support["contact"] and subject not in approaches:
                approaches.add(subject)
                view = "approach"
        if not view and step["phase"] not in ("process", "reaction", "settle"):
            continue
        if not view:
            view = {
                "steer": "align",
                "accelerate": "approach",
                "touchdown": "contact",
                "brake": "follow",
                "separate": "follow",
            }.get(step["intent"])
            if any(
                a["subject"] == subject
                and a["start"] == i
                and a["relation"]
                and a["relation"]["kind"] == "contact"
                for a in rig["actions"]
            ):
                view = "contact"
            if not view:
                view = {"reaction": "detail", "settle": "settle"}.get(step["phase"], "follow")
        if view == "contact":
            contacts.add(step["end"])
        if step["emphasis"] or i not in cuts or view == "contact":
            cuts[i] = (view, subject)
    shots = []
    protected_times = [beats[k]["at"] for k in contacts]
    last_subject = None
    for i, (view, name) in sorted(cuts.items()):
        at = beats[i]["at"] if i else start
        if i and (
            any(-0.25 < at - t < 0.45 for t in protected_times)
            or end - at < 0.6
            or at - shots[-1]["at"] < 0.7
        ):
            continue
        pitch, zoom, framing, reason = VIEWS[view]
        depth = rig["nodes"][name]["depth"]
        if depth is None or scene.get("camera") == "level":
            pitch = 0
            if view == "approach":
                framing, reason = "push", "Follow the approach and push in"
            elif view == "align":
                framing, reason = "alignment", "Hold the lateral correction in frame"
        if (
            shots
            and shots[-1]["framing"] == framing
            and (last_subject == name or framing == "wide")
            and i not in pairs
        ):
            continue
        w, h = scene["board"]["canvas"]
        aim = {"center": [w / 2, h / 2]}
        if view not in {"establish", "settle"}:
            state = world_at(scene, at)[name]
            # A tight track can cancel the screen travel of a falling or sliding object.
            if view == "follow" and depth is None and not rig["nodes"][name]["dynamic"] and i not in pairs:
                framing, reason = "action", "Show the path against a fixed background"
                aim = {"center": [state["x"], state["y"]]}
            elif view in {"follow", "detail", "approach", "absorb"}:
                aim = {"target": name, "lag": 0.12}
                if view == "approach":
                    aim["offset"] = [0, h * 0.085]
                    aim["distance"] = h * 1.02
                    aim["end_zoom"] = 1.82
            else:
                # Maintain a fixed frame of reference during alignment and impact.
                aim = {"center": [state["x"], state["y"] + (depth or 0) * math.tan(math.radians(pitch))]}
            if view == "contact":
                aim["center"][1] += h * 0.09
                zoom = min(zoom, 0.8 * h / max(1, state["sy"]))
        if i in pairs and all(rig["nodes"][n]["layer"] == "middle" for n in pairs[i]):
            aim["keep"] = pairs[i]
            reason = "Keep both released bodies in frame until the handoff"
        last_subject = name
        shots.append(dict(start=i, at=at, framing=framing, purpose=reason, pitch=pitch, zoom=zoom, **aim))
    for j, shot in enumerate(shots):
        if shot["framing"] not in {"insert", "alignment", "action"}:
            continue
        until = shots[j + 1]["at"] if j + 1 < len(shots) else end
        _fit_action(scene, shot, until, world_at, world_point)
    return [{k: v for k, v in shot.items() if k != "at"} for shot in shots]


def _fit_action(scene, shot, until, world_at, world_point):
    """Frame flat inserts over the whole trajectory, including both sides of a handoff."""
    rig = scene["revideo"]
    beats = scene["board"]["beats"]
    points = []
    samples = {}
    for action in rig["actions"]:
        if not action["start"] < action["end"] < len(beats):
            raise ValueError("Invalid action window for camera framing")
        start = max(shot["at"], beats[action["start"]]["at"])
        end = min(until, beats[action["end"]]["at"])
        if start > end or start >= until:
            continue
        subject = action["subject"]
        relation = action["relation"]
        names = [subject]
        if relation and relation["kind"] == "contact":
            names.append(relation["target"])
        if any(n not in rig["nodes"] for n in names):
            raise ValueError("Unknown action subject or contact surface")
        if any(rig["nodes"][n]["depth"] is not None or rig["nodes"][n]["layer"] != "middle" for n in names):
            return
        for j in range(17 if end > start else 1):
            at = start + (end - start) * j / 16
            if at not in samples:
                samples[at] = world_at(scene, at)
            for name in names:
                state = samples[at][name]
                for uv in ((0, 0), (1, 0), (1, 1), (0, 1)):
                    points.append(world_point(state, uv))
    if not points:
        return
    center = []
    for axis, extent in zip(zip(*points), scene["board"]["canvas"]):
        lo, hi = min(axis), max(axis)
        center.append((lo + hi) / 2)
        shot["zoom"] = min(shot["zoom"], extent * (1 - 2 * rig["margin"]) / max(1, hi - lo))
    shot.pop("target", None)
    shot.pop("lag", None)
    shot["center"] = center


def coverage(scene):
    rig = scene["revideo"]
    cuts = rig["shots"]
    report = []
    for i, shot in enumerate(cuts):
        finish = cuts[i + 1]["at"] if i + 1 < len(cuts) else scene["scene"]["end_seconds"]
        report.append(
            dict(
                at=shot["at"],
                duration=round(finish - shot["at"], 3),
                framing=shot["framing"],
                pitch=shot["pitch"],
                zoom=shot["zoom"],
                end_zoom=shot["end_zoom"],
                purpose=shot["purpose"],
            )
        )
    return report


def camera_model(camera, canvas):
    """Pinhole camera orbiting a fixed aim. Positive pitch looks down onto a deck."""
    cx, cy, zoom, roll, pitch, distance = camera
    r, p = math.radians(-roll), math.radians(pitch)
    cr, sr, cp, sp = math.cos(r), math.sin(r), math.cos(p), math.sin(p)
    w, h = canvas

    def project(x, y, z):
        dx, dy = x - cx, y - cy
        vertical = cp * dy + sp * z
        depth = cp * z - sp * dy
        if depth >= 0.97 * distance:
            raise ValueError("Geometry crosses camera near plane. Increase shot distance")
        scale = zoom * distance / (distance - depth)
        return w / 2 + scale * (cr * dx - sr * vertical), h / 2 + scale * (sr * dx + cr * vertical), depth

    return project


def _local(state, project, depth, size):
    a = math.radians(state["angle"])
    c, s = math.cos(a), math.sin(a)

    def local(x, y, z=0):
        dx, dy = x * state["sx"] / size[0], y * state["sy"] / size[1]
        return project(state["x"] + dx * c - dy * s, state["y"] + dx * s + dy * c, depth + z * state["scale"])

    return local


def _faces(part, local):
    """Project oriented cuboids and tapered cylinders, including both end caps."""
    x, y = part["position"]
    w, h = part["size"]
    z, thickness = part["offset_z"], part["thickness"]
    a = math.radians(part["angle"])
    c, s = math.cos(a), math.sin(a)

    def vertex(dx, dy, dz):
        return local(x + dx * c - dy * s, y + dx * s + dy * c, z + dz)

    if part["kind"] == "cylinder":
        ring = [(math.sin(i * math.pi / 10), math.cos(i * math.pi / 10)) for i in range(20)]
    else:
        ring = [(-1, 1), (1, 1), (1, -1), (-1, -1)]
    top = [vertex(dx * w * part["taper"] / 2, -h / 2, dz * thickness * part["taper"] / 2) for dx, dz in ring]
    bottom = [vertex(dx * w / 2, h / 2, dz * thickness / 2) for dx, dz in ring]
    yield top[::-1], 1.18
    yield bottom, 0.56
    for i in range(len(ring)):
        shade = 1.0 if len(ring) == 4 else 0.84 + 0.21 * math.cos((i - 0.5) * math.pi / 10 + 0.8)
        yield [top[i - 1], top[i], bottom[i], bottom[i - 1]], shade


def _cable(node, rig, frames, at, project):
    spec = node["cable"]
    load = frames[spec["load"]]
    left, right = (frames[spec[k]] for k in ("left", "right"))
    span = right["x"] - left["x"]
    if span <= 0:
        raise ValueError("Cable endpoints must be ordered left to right")
    f = (load["x"] - left["x"]) / span
    attached = at >= rig["nodes"][spec["load"]]["catch"]["at"]
    if attached and not 0.01 < f < 0.99:
        raise ValueError("Cable load outside support span")
    radius = spec["grip"] / span
    if attached and not (radius < f < 1 - radius):
        raise ValueError("Cable grip exceeds available span")
    points = []
    for t in sorted({i / 32 for i in range(33)} | ({f - radius, f, f + radius} if attached else set())):
        x = left["x"] + t * span
        y = left["y"] + (right["y"] - left["y"]) * t
        y += 4 * spec["sag"] * t * (1 - t)
        if attached:
            slack = left["y"] + (right["y"] - left["y"]) * f + 4 * spec["sag"] * f * (1 - f)
            y += (load["y"] - slack) * min(1, t / (f - radius), (1 - t) / (1 - f - radius))
        points.append(project(x, y, node["depth"] + spec["offset_z"]))
    return points


def spatial_pose(name, frames, rig, at, project):
    node, state = rig["nodes"][name], frames[name]
    local = _local(state, project, node["depth"], node["size"])
    u, v = state["pivot"]
    w, h = node["size"]
    # Homogeneous corners let landmark checks reproject the actual local UV.
    quad = [local((a - u) * w, (b - v) * h) for a, b in ((0, 0), (1, 0), (0, 1), (1, 1))]
    paths = []
    vertices = []

    def add(points, part, factor, width=0):
        vertices.extend(points)
        paths.append(
            (
                sum(p[2] for p in points) / len(points),
                dict(
                    xy=[[round(x, 2), round(y, 2)] for x, y, _ in points],
                    fill=part["fill"],
                    light=round(factor, 3),
                    width=width,
                    alpha=part["opacity"],
                ),
            )
        )

    if node["cable"]:
        add(_cable(node, rig, frames, at, project), node["parts"][0], 1, node["cable"]["width"])
    else:
        for part in node["parts"]:
            for points, factor in _faces(part, local):
                area = sum(a[0] * b[1] - a[1] * b[0] for a, b in zip(points, points[1:] + points[:1]))
                if area > 0.001:
                    add(points, part, factor)
    if not vertices:
        raise ValueError(f"{name}: no visible geometry")
    xs, ys, _ = zip(*vertices)
    return dict(
        box=[min(xs), min(ys), max(0.01, max(xs) - min(xs)), max(0.01, max(ys) - min(ys))],
        pivot=state["pivot"],
        opacity=state["opacity"],
        z=node["z"],
        reveal=1,
        angle=0,
        quad=quad,
        paths=[p for _, p in sorted(paths, key=lambda pair: pair[0])],
    )


def bind_catches(scene, world_at):
    rig = scene["revideo"]
    nodes = rig["nodes"]
    for name in rig["order"]:
        node = nodes[name]
        spec = node["suspension"]
        if not spec:
            continue
        beats = scene["board"]["beats"]
        if spec["contact"] >= len(beats) or node["parent"] or node["pin"] or node["ground"] is not None:
            raise ValueError(f"{name}: suspension needs an in-scene contact and free load")
        at = beats[spec["contact"]]["at"]
        if any(
            s["to"] > at and (s["intent"] or any(rig["moves"][s["id"]]["delta"]))
            for s in rig["channels"][name]
        ):
            raise ValueError(f"{name}: suspension owns travel after capture")
        dt = min(0.0001, (at - scene["scene"]["start_seconds"]) / 2)

        def relative(t, name=name, support=spec["support"]):
            frame = world_at(scene, t)
            return [frame[name][k] - frame[support][k] for k in ("x", "y")]

        offset, before = relative(at), relative(at - dt)
        velocity = [(x - y) / dt for x, y in zip(offset, before)]
        if velocity[1] <= 0:
            raise ValueError(f"{name}: load must descend into the catch")
        node["catch"] = dict(at=at, offset=offset, velocity=velocity)
    for name, node in nodes.items():
        wire = node["cable"]
        if not wire:
            continue
        if any(k not in nodes for k in (wire["load"], wire["left"], wire["right"])):
            raise ValueError(f"{name}: unknown cable attachment")
        load = nodes[wire["load"]]
        if not load.get("catch") or node["depth"] is None:
            raise ValueError(f"{name}: cable requires a suspended load and depth")
        if any(nodes[wire[k]]["depth"] != node["depth"] for k in ("load", "left", "right")):
            raise ValueError(f"{name}: cable contact must share one depth plane")
        at = load["catch"]["at"]
        for j in range(17):
            t = at - (at - scene["scene"]["start_seconds"]) * j / 16
            frame = world_at(scene, t)
            a, b, c = (frame[wire[k]] for k in ("left", "right", "load"))
            if b["x"] <= a["x"]:
                raise ValueError(f"{name}: inverted cable span")
            f = (c["x"] - a["x"]) / (b["x"] - a["x"])
            gap = a["y"] + (b["y"] - a["y"]) * f + 4 * wire["sag"] * f * (1 - f) - c["y"]
            if (not j and (abs(gap) > 0.1 or not 0.01 < f < 0.99)) or (j and 0 < f < 1 and gap <= 0):
                raise ValueError(f"{name}: load misses cable or hits before declared contact at {t:g}s")


def suspend(node, frames, state, at):
    spec, start = node["suspension"], node["catch"]
    base = frames[spec["support"]]
    t = at - start["at"]
    w = math.tau * spec["frequency"]
    d = spec["damping"]
    for k, x, v in zip(("x", "y"), start["offset"], start["velocity"]):
        rest = spec["drop"] if k == "y" else 0
        # Relative displacement and its first derivative agree at handoff.
        shift = rest + math.exp(-d * t) * (-rest * math.cos(w * t) + (v - d * rest) * math.sin(w * t) / w)
        state[k] = base[k] + x + shift


def validate_coverage(scene):
    shots = scene["revideo"]["shots"]
    nodes = scene["revideo"]["nodes"]
    length = scene["scene"]["end_seconds"] - scene["scene"]["start_seconds"]
    if any(s["pitch"] for s in shots) and not any(n["depth"] is not None for n in nodes.values()):
        raise ValueError("Pitch needs spatial geometry. Give the subject and set depth.")
    for node in nodes.values():
        if node.get("catch") and any(abs(s["at"] - node["catch"]["at"]) < 0.25 for s in shots[1:]):
            raise ValueError("Hold the contact shot through capture. Cut earlier or on the reaction.")
    if (
        length >= 10
        and len(
            {
                (
                    round(s["pitch"]),
                    round(s["zoom"], 2),
                    s["target"],
                    tuple(round(x) for x in (s["center"] or [])),
                    tuple(round(x) for x in s["offset"]),
                    round(s["angle"]),
                )
                for s in shots
            }
        )
        < 2
    ):
        raise ValueError("Long single view. Stage a distinct cause and reaction shot or omit shots for Auto.")
    if all(all(p["kind"] == "text" for p in nodes[a["subject"]]["parts"]) for a in scene["actions"]):
        raise ValueError("Moving labels cannot carry the primary action")
    steps = [s for s in scene["events"]["steps"] if s["phase"] in ("process", "reaction")]
    moves = scene["revideo"]["moves"]

    def slide(s):
        move = moves[s["id"]]
        node = nodes[s["subject"]]
        return (
            not s["intent"]
            and not node["parent"]
            and not node["arm"]
            and not node["suspension"]
            and not node["response"]
            and not node["sway"]
            and not node["pin"]
            and not node["dynamic"]
            and not move["turn"]
            and not move["via"]
            and not move["hop"]
            and move["behavior"] == "move"
        )

    if all(slide(s) for s in steps):
        raise ValueError("Slide-only sequence. Show articulation, trajectory, or a physical response.")
