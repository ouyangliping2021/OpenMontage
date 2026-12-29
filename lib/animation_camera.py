"""Event coverage and perspective projection. World Y is down, Z toward the audience."""

from functools import cache
import itertools
import math
from typing import Literal

from pydantic import Field

from lib.production_plan import Contract, Name
from lib.visual_actions import point
from lib.rigid_body import changes_motion, rotate3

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
    rig = scene["rig"]
    beats = scene["board"]["beats"]
    start, end = scene["scene"]["start_seconds"], scene["scene"]["end_seconds"]
    cuts = {0: ("establish", beats[0]["focus"])}
    depth_runs = {}
    contacts = _contacts(scene)
    approaches = set()
    pairs = {}
    for step in scene["events"]["steps"]:
        i, subject = step["start"], step["subject"]
        view = step["emphasis"]
        if rig["moves"][step["id"]].get("depth_delta") and step["phase"] in ("process", "reaction"):
            depth_runs[i, subject] = beats[step["end"]]["at"]
            view = view or "align"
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
        if (
            i not in cuts
            or view == "contact"
            or ((step["emphasis"] or (i, subject) in depth_runs) and cuts[i][0] != "contact")
        ):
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
        fixed_action = (
            view == "follow" and depth is None and not rig["nodes"][name]["dynamic"] and i not in pairs
        )
        if fixed_action:
            framing, reason = "action", "Show the path against a fixed background"
        depth_end = depth_runs.get((i, name))
        if (
            shots
            and not depth_end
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
            if fixed_action:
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
                if rig.get("depth_range") and depth is not None:
                    aim = {"center": [state["x"], state["y"]], "aim_depth": state["depth"]}
            if view == "contact":
                aim["center"][1] += h * 0.09
                zoom = min(zoom, 0.8 * h / max(1, state["sy"]))
        if depth_end:
            # A moving aim would erase depth travel. Keep the path in one fixed frame.
            a, b = (world_at(scene, t)[name] for t in (at, depth_end))
            aim = dict(
                center=[(a[k] + b[k]) / 2 for k in ("x", "y")],
                aim_depth=(a["depth"] + b["depth"]) / 2,
                keep=[name],
                yaw=-25 if view != "contact" else 0,
            )
            reason = "Keep the depth path visible against a fixed set"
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


def _contacts(scene):
    rig = scene["rig"]
    contacts = {n["suspension"]["contact"] for n in rig["nodes"].values() if n["suspension"]}
    for action in rig["actions"]:
        if (action["relation"] or {}).get("kind") == "contact":
            if action["end"] >= len(scene["board"]["beats"]):
                raise ValueError("Invalid contact beat")
            contacts.add(action["end"])
    return contacts


def _fit_action(scene, shot, until, world_at, world_point):
    """Frame flat inserts over the whole trajectory, including both sides of a handoff."""
    rig = scene["rig"]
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
        if any(rig["nodes"][n]["layer"] != "middle" for n in names):
            return
        if any(rig["nodes"][n]["depth"] is not None for n in names):
            if len(names) == 2:
                shot["keep"] = list(dict.fromkeys(shot.get("keep", []) + names))
            continue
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


def _focus_at_cut(scene, shot):
    beats = scene["board"]["beats"]
    i = shot["start"]
    if i and beats[i - 1]["focus"] == beats[i]["focus"]:
        return beats[i]["focus"]


def _jump(scene, shot, sample):
    """Measure a cut at one film instant so subject travel is excluded."""
    name = _focus_at_cut(scene, shot)
    if not name or shot["blend"]:
        return None
    t = shot["at"]
    before = sample(scene, math.nextafter(t, -math.inf))[name]
    after = sample(scene, t)[name]
    if min(before["opacity"], after["opacity"]) <= 0:
        return None
    a, b = (point(pose, (0.5, 0.5)) for pose in (before, after))
    return [y - x for x, y in zip(a, b)]


def _match_offset(scene, shot, shift, camera_at, sample):
    """Use one offset for the take. Leave room for its focus changes and landmarks."""
    rig = scene["rig"]
    beats = scene["board"]["beats"]
    canvas = scene["board"]["canvas"]
    times = [shot["at"]] + [b["at"] for b in beats if shot["at"] < b["at"] < shot["until"]]
    times.append(math.nextafter(shot["until"], -math.inf))
    for t in times + [(a + b) / 2 for a, b in itertools.pairwise(times)]:
        focus = next((b["focus"] for b in reversed(beats) if b["at"] <= t), beats[0]["focus"])
        marks = [(focus, uv) for uv in ((0, 0), (0, 1), (1, 0), (1, 1))]
        for action in scene["actions"]:
            if beats[action["start"]]["at"] <= t <= beats[action["end"]]["at"]:
                marks.extend((action["subject"], uv) for uv in ((0, 0), (0, 1), (1, 0), (1, 1)))
                if relation := action["relation"]:
                    marks.append((relation["target"], relation["target_anchor"]))
        poses = sample(scene, t)
        zoom = camera_at(scene, t)[2]
        for name, uv in marks:
            node = rig["nodes"][name]
            if node["depth"] is not None or node["layer"] != "middle":
                return
            for axis, pos in enumerate(point(poses[name], uv)):
                size = canvas[axis]
                margin = size * rig["margin"]
                # Already cropped edges may move inward, never further outward.
                lo = min(0, (pos - size + margin) / zoom)
                hi = max(0, (pos - margin) / zoom)
                shift[axis] = max(lo, min(hi, shift[axis]))
    shot["offset"] = [x + dx for x, dx in zip(shot["offset"], shift)]


def _join_zoom(prior, current):
    """Join consecutive pushes or pulls on the same axis without a jump back."""
    if not prior["end_zoom"] or not current["end_zoom"]:
        return
    if any(prior[k] != current[k] for k in ("center", "target", "offset", "lag", "look_ahead")):
        return
    first = prior["end_zoom"] - prior["zoom"]
    second = current["end_zoom"] - current["zoom"]
    total = current["end_zoom"] - prior["zoom"]
    if first * second > 0 and (current["zoom"] - prior["end_zoom"]) * second < 0 and total * second >= 0:
        u = (current["at"] - prior["at"]) / (current["until"] - prior["at"])
        prior["end_zoom"] = current["zoom"] = prior["zoom"] + u * total


def stabilize(scene, camera_at, sample):
    """Resolve unintended same-subject reframing before the storyboard is sealed."""
    shots = scene["rig"]["shots"]
    board = scene["board"]
    impacts = [board["beats"][i]["at"] for i in _contacts(scene)]
    for i, current in enumerate(shots[1:], 1):
        prior = shots[i - 1]
        if not current["match_cut"] or not _focus_at_cut(scene, current):
            continue
        if any(
            s["blend"] or s["shake"] or s["keep"] or s["pitch"] or s["angle"] or s.get("yaw")
            for s in (prior, current)
        ):
            continue
        _join_zoom(prior, current)
        delta = _jump(scene, current, sample)
        impact = any(0 <= current["at"] - t < 0.45 for t in impacts)
        if not delta or not impact and max(abs(d) / size for d, size in zip(delta, board["canvas"])) < 0.10:
            continue
        # Prefer adjusting the track. Never break an earlier match to fix the next one.
        choices = [(current, current["zoom"])]
        if prior["match_cut"] and not _focus_at_cut(scene, prior):
            choices.append((prior, -(prior["end_zoom"] or prior["zoom"])))
        if prior["target"] and current["center"]:
            choices.reverse()
        for shot, scale in choices:
            _match_offset(scene, shot, [d / scale for d in delta], camera_at, sample)
            delta = _jump(scene, current, sample)
            if max(map(abs, delta)) < 0.01:
                break


def coverage(scene, camera_at, sample):
    rig = scene["rig"]
    cuts = rig["shots"]
    report = []
    for i, shot in enumerate(cuts):
        finish = cuts[i + 1]["at"] if i + 1 < len(cuts) else scene["scene"]["end_seconds"]
        views = []
        for t in (shot["at"], (shot["at"] + finish) / 2, math.nextafter(finish, -math.inf)):
            x, y, zoom, roll, pitch, _, yaw, aim_depth = camera_at(scene, t)
            views.append(
                {
                    "at": t,
                    "center": [x, y],
                    "zoom": zoom,
                    "roll": roll,
                    "pitch": pitch,
                    "yaw": yaw,
                    "aim_depth": aim_depth,
                }
            )
        delta = _jump(scene, shot, sample)
        report.append(
            dict(
                at=shot["at"],
                duration=round(finish - shot["at"], 3),
                framing=shot["framing"],
                pitch=shot["pitch"],
                zoom=shot["zoom"],
                end_zoom=shot["end_zoom"],
                purpose=shot["purpose"],
                views=views,
                cut_delta_px=[round(d, 2) for d in delta] if delta else None,
            )
        )
    return report


def camera_model(camera, canvas):
    """Pinhole camera orbiting a fixed aim. Positive pitch looks down onto a deck."""
    cx, cy, zoom, roll, pitch, distance = camera[:6]
    yaw, aim_depth = camera[6:] or (0, 0)
    ca, sa = math.cos(math.radians(yaw)), math.sin(math.radians(yaw))
    r, p = math.radians(-roll), math.radians(pitch)
    cr, sr, cp, sp = math.cos(r), math.sin(r), math.cos(p), math.sin(p)
    w, h = canvas

    def project(x, y, z):
        dx, dy, z = x - cx, y - cy, z - aim_depth
        dx, z = ca * dx - sa * z, sa * dx + ca * z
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
        if q := state.get("rotation"):
            rx, ry, rz = rotate3(q, dx, dy, z * state["scale"])
            return project(state["x"] + rx, state["y"] + ry, depth + rz)
        return project(
            state["x"] + dx * c - dy * s, state["y"] + dx * s + dy * c, depth + z * state["scale"]
        )

    return local


@cache
def sphere_faces(proxy=False):
    return tuple(_sphere_bands(8, 5) if proxy else _sphere_bands())


def _sphere_bands(columns=16, rows=10):
    # Latitude bands with shared poles and distinct UVs at the longitude seam.
    for j in range(rows):
        for i in range(columns):
            a, b = i / columns, (i + 1) / columns
            c, d = j / rows, (j + 1) / rows
            if j == 0:
                yield [((a + b) / 2, c), (b, d), (a, d)]
            elif j == rows - 1:
                yield [(a, c), (b, c), ((a + b) / 2, d)]
            else:
                yield [(a, c), (b, c), (b, d), (a, d)]


def sphere_point(u, v):
    return (
        math.sin(u * math.tau) * math.sin(v * math.pi),
        -math.cos(v * math.pi),
        math.cos(u * math.tau) * math.sin(v * math.pi),
    )


def _faces(part, local, *, proxy=False):
    """Project oriented cuboids and tapered cylinders, including both end caps."""
    x, y = part["position"]
    w, h = part["size"]
    z, thickness = part["offset_z"], part["thickness"]
    a = math.radians(part["angle"])
    c, s = math.cos(a), math.sin(a)

    def vertex(dx, dy, dz):
        return local(x + dx * c - dy * s, y + dx * s + dy * c, z + dz)

    if part["kind"] == "sphere":
        for uv in sphere_faces(proxy):
            normals = [sphere_point(*p) for p in uv]
            light = sum(0.8 + 0.16 * n[0] - 0.3 * n[1] + 0.2 * n[2] for n in normals) / len(normals)
            yield [vertex(dx * w / 2, dy * h / 2, dz * thickness / 2) for dx, dy, dz in normals], light
        return
    if part["kind"] == "cylinder":
        ring = [(math.sin(i * math.pi / 10), math.cos(i * math.pi / 10)) for i in range(20)]
    else:
        ring = [(-1, 1), (1, 1), (1, -1), (-1, -1)]
    top = [
        vertex(dx * w * part["taper"] / 2, -h / 2, dz * thickness * part["taper"] / 2) for dx, dz in ring
    ]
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
        depth = left["depth"] + (right["depth"] - left["depth"]) * t
        if attached:
            base = left["depth"] + (right["depth"] - left["depth"]) * f
            depth += (load["depth"] - base) * min(1, t / (f - radius), (1 - t) / (1 - f - radius))
        points.append(project(x, y, depth + spec["offset_z"]))
    return points


def spatial_pose(name, frames, rig, at, project):
    node, state = rig["nodes"][name], frames[name]
    local = _local(state, project, state["depth"], node["size"])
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
                    **(
                        {"vertices": points}
                        if rig.get("depth_range")
                        else {"xy": [[round(x, 2), round(y, 2)] for x, y, _ in points]}
                    ),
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
            for points, factor in _faces(part, local, proxy=rig.get("proxy_geometry", False)):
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
    rig = scene["rig"]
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
            s["to"] > at
            and (
                s["intent"]
                or any(rig["moves"][s["id"]]["delta"])
                or rig["moves"][s["id"]].get("depth_delta")
            )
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
        if rig.get("depth_range"):
            frame = world_at(scene, at)
            depth_offset = frame[name]["depth"] - frame[spec["support"]]["depth"]
        else:
            depth_offset = None
        node["catch"] = dict(at=at, offset=offset, velocity=velocity, depth_offset=depth_offset)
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
            if not j and abs(a["depth"] + (b["depth"] - a["depth"]) * f - c["depth"]) > 0.1:
                raise ValueError(f"{name}: load misses cable in depth")
            gap = a["y"] + (b["y"] - a["y"]) * f + 4 * wire["sag"] * f * (1 - f) - c["y"]
            if (not j and (abs(gap) > 0.1 or not 0.01 < f < 0.99)) or (j and 0 < f < 1 and gap <= 0):
                raise ValueError(f"{name}: load misses cable or hits before declared contact at {t:g}s")


def suspend(node, frames, state, at):
    spec, start = node["suspension"], node["catch"]
    base = frames[spec["support"]]
    t = at - start["at"]
    if start.get("depth_offset") is not None:
        state["depth"] = base["depth"] + start["depth_offset"]
    w = math.tau * spec["frequency"]
    d = spec["damping"]
    for k, x, v in zip(("x", "y"), start["offset"], start["velocity"]):
        rest = spec["drop"] if k == "y" else 0
        # Relative displacement and its first derivative agree at handoff.
        shift = rest + math.exp(-d * t) * (-rest * math.cos(w * t) + (v - d * rest) * math.sin(w * t) / w)
        state[k] = base[k] + x + shift


def validate_coverage(scene):
    shots = scene["rig"]["shots"]
    nodes = scene["rig"]["nodes"]
    length = scene["scene"]["end_seconds"] - scene["scene"]["start_seconds"]
    if any(s["pitch"] for s in shots) and not any(n["depth"] is not None for n in nodes.values()):
        raise ValueError("Pitch needs spatial geometry. Give the subject and set depth.")
    for index in _contacts(scene):
        at = scene["board"]["beats"][index]["at"]
        if any(not s["blend"] and abs(s["at"] - at) < 0.25 for s in shots[1:]):
            raise ValueError("Hold the contact shot through capture. Cut earlier or on the reaction.")
    if (
        length >= 10
        and len(
            {
                (
                    round(s["pitch"]),
                    round(s.get("yaw", 0)),
                    round(s.get("aim_depth", 0)),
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
        raise ValueError(
            "Long single view. Stage a distinct cause and reaction shot or omit shots for Auto."
        )
    if all(all(p["kind"] == "text" for p in nodes[a["subject"]]["parts"]) for a in scene["actions"]):
        raise ValueError("Moving labels cannot carry the primary action")
    steps = [s for s in scene["events"]["steps"] if s["phase"] in ("process", "reaction")]
    moves = scene["rig"]["moves"]

    def slide(s):
        move = moves[s["id"]]
        node = nodes[s["subject"]]
        if track := node.get("baked"):
            beats = scene["board"]["beats"]
            if changes_motion(track, beats[s["start"]]["at"], beats[s["end"]]["at"]):
                return False
        return (
            not s["intent"]
            and not node["parent"]
            and not node["arm"]
            and not node["suspension"]
            and not node["response"]
            and not node["sway"]
            and not node["pin"]
            and not node["dynamic"]
            and not move.get("performance")
            and not move["turn"]
            and not move["via"]
            and not move.get("depth_delta")
            and not move["hop"]
            and move["behavior"] == "move"
        )

    if all(slide(s) for s in steps):
        raise ValueError("Slide-only sequence. Show articulation, trajectory, or a physical response.")
