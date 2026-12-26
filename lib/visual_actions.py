"""Scene-space constraints and spot checks on the rendered subject.

Landmarks are distinctive areas of the illustration (e.g. a painted fin).
No tracking overlay is drawn. Sampling is evidence, not a semantic verdict.
"""
from __future__ import annotations

from bisect import bisect_left
import json
import subprocess
from math import cos, dist, radians, sin
from typing import Annotated, Literal

from PIL import ImageColor
from pydantic import Field

from lib.production_plan import Contract, Name, Text

Unit = Annotated[float, Field(ge=0, le=1)]
Point = Annotated[list[Unit], Field(min_length=2, max_length=2)]
Color = Annotated[str, Field(pattern=r"^#[0-9a-fA-F]{6}$")]


class Landmark(Contract):
    uv: Point
    color: Color


class Relation(Contract):
    kind: Literal["contact", "separate"]
    target: Name
    anchor: Point
    target_anchor: Point
    target_color: Color | None = None
    after: Literal["release", "attach_subject", "attach_target"] | None = None


class Action(Contract):
    subject: Name
    cause: Text
    effect: Text
    start: int = Field(ge=0)
    end: int = Field(gt=0)
    landmarks: list[Landmark] = Field(default_factory=list, max_length=6)
    relation: Relation | None = None


def pose_at(scene, at):
    """Sample a compiled scene at film seconds. Angles are unwrapped degrees."""
    if "revideo" in scene:
        from lib.revideo_scene import sample
        return sample(scene, at)
    board = scene["board"]
    times = [b["at"] for b in board["beats"]]
    i = max(0, sum(t <= at for t in times) - 1)
    j = min(i+1, len(times)-1)
    t = max(0., (at-times[i])/(times[j]-times[i])) if j != i else 0.
    result = {}
    for name, obj in board["objects"].items():
        if name not in scene["tracks"]:
            result[name] = dict(box=obj["box"], angle=0., opacity=1., pivot=[.5, .5], z=obj["z"])
            continue
        track = scene["tracks"][name]
        a, b = track["poses"][i], track["poses"][j]
        u = {"linear": t, "in": t*t, "out": 1-(1-t)**2, "smooth": t*t*(3-2*t), "hold": 0.}[a["ease"]]

        def lerp(x, y):
            return x + u*(y-x)

        result[name] = dict(box=[lerp(x, y) for x, y in zip(a["box"], b["box"])],
                            angle=lerp(a["angle"], b["angle"]), opacity=lerp(a["opacity"], b["opacity"]),
                            z=obj["z"], pivot=track["pivot"])
    return result


def point(pose, uv):
    if "quad" in pose:
        u, v = uv
        weights = [(1-u)*(1-v), u*(1-v), (1-u)*v, u*v]
        pts = pose["quad"]
        factors = [q*(pose["distance"]-p[2]) for q,p in zip(weights,pts)]
        return tuple(sum(f*p[k] for f,p in zip(factors,pts))/sum(factors) for k in (0,1))
    x, y, w, h = pose["box"]
    u, v = pose["pivot"]
    dx, dy = (uv[0]-u)*w, (uv[1]-v)*h
    a = radians(pose["angle"])
    return (x + u*w + dx*cos(a) - dy*sin(a), y + v*h + dx*sin(a) + dy*cos(a))


def validate_actions(scene, previous):
    beats = scene["board"]["beats"]
    key = scene["scene"]["id"]
    if not scene["actions"]:
        raise ValueError(f"{key}: design a primary action with visible landmarks")
    for name in scene["carry"]:
        if not previous or name not in previous["board"]["objects"] or name not in scene["board"]["objects"]:
            raise ValueError(f"{key}: missing carried object {name}")
        before = pose_at(previous, previous["board"]["beats"][-1]["at"])[name]
        after = pose_at(scene, beats[0]["at"])[name]
        if any(before[k] != after[k] for k in ("box", "angle", "opacity", "pivot")):
            raise ValueError(f"{key}: discontinuous carried pose for {name}")
    for action in scene["actions"]:
        name = action["subject"]
        label = f"{key}/{name}"
        i, j = action["start"], action["end"]
        if not i < j < len(beats) or name not in scene["tracks"] or name not in scene["subjects"]:
            raise ValueError(f"{label}: expected a tracked subject and ordered beat indices")
        if not any(b["focus"] == name for b in beats[i:j+1]):
            raise ValueError(f"{label}: stage the primary action in focus")
        poses = scene["tracks"][name]["poses"][i:j+1]
        if any(p["opacity"] <= 0 for p in poses) or any(p["ease"] == "hold" for p in poses[:-1]):
            raise ValueError(f"{label}: keep the subject visible and interpolate the action")
        # Revideo checks motion before projection and verifies the actual composite
        # against the export. Other backends still need painted tracking points.
        if "revideo" not in scene:
            if not action["landmarks"] or (action["relation"] and not action["relation"]["target_color"]):
                raise ValueError(f"{label}: provide visible landmarks and relation colors")
            if any(p["angle"] != poses[0]["angle"] for p in poses):
                marks = [m["uv"] for m in action["landmarks"]]
                if max(dist(a, b) for a in marks for b in marks) < .25:
                    raise ValueError(f"{label}: rotation requires two spaced landmarks")
            for k in range(i, j):
                a, b = (pose_at(scene, beat["at"])[name] for beat in beats[k:k+2])
                delta = max(dist(point(a, m["uv"]), point(b, m["uv"])) for m in action["landmarks"])
                if delta < max(4, .005 * min(scene["board"]["canvas"])):
                    raise ValueError(f"{label}: no measurable subject motion at beat {k}")
        if relation := action["relation"]:
            if relation.get("after") and ("revideo" not in scene or relation["kind"] != "contact"):
                raise ValueError(f"{label}: after requires a Revideo contact")
            target = relation["target"]
            end = pose_at(scene, beats[j]["at"])
            if name == target or target not in end or end[target]["opacity"] <= 0:
                raise ValueError(f"{label}: invalid relation target")

            if "revideo" in scene:
                from lib.revideo_scene import _contact_gap
                # Contact is checked in XYZ by _check_contacts, including attachments.
                if relation["kind"] == "separate" and (
                    _contact_gap(scene, name, relation, beats[j]["at"]) <=
                    _contact_gap(scene, name, relation, beats[i]["at"]) + 1e-5
                ):
                    raise ValueError(f"{label}: separate fails in world space")
                continue

            def gap(at):
                poses = pose_at(scene, at)
                return dist(point(poses[name], relation["anchor"]),
                            point(poses[target], relation["target_anchor"]))

            start_gap, end_gap = gap(beats[i]["at"]), gap(beats[j]["at"])
            contact = relation["kind"] == "contact"
            if (contact and end_gap > 2) or (not contact and end_gap < start_gap + 4):
                raise ValueError(f"{label}: {relation['kind']} fails, final gap {end_gap:.1f}px")


def _matches(image, xy, color, canvas):
    """Allow antialiasing, video compression and rounding at reduced resolution."""
    x, y = (round(c * size / total) for c, size, total in zip(xy, image.size, canvas))
    region = (max(0, x-3), max(0, y-3), min(image.width, x+4), min(image.height, y+4))
    if region[0] >= region[2] or region[1] >= region[3]:
        return False
    rgb = ImageColor.getrgb(color)
    tile = image.crop(region).convert("RGB")
    return sum(dist(tile.getpixel((u, v)), rgb) <= 55
               for u in range(tile.width) for v in range(tile.height)) >= 3


def frame_clock(video):
    """Accurate seek returns the first presentation timestamp at or after the request."""
    raw = subprocess.run([
        "ffprobe", "-v", "error", "-protocol_whitelist", "file", "-select_streams", "v:0",
        "-show_entries", "packet=pts_time", "-of", "json", str(video.resolve()),
    ], capture_output=True, check=True, timeout=45)
    pts = sorted(float(p["pts_time"]) for p in json.loads(raw.stdout).get("packets", []) if "pts_time" in p)
    if not pts:
        raise ValueError("Missing frame timestamps")

    def clock(at):
        return pts[min(bisect_left(pts, at-1e-6), len(pts)-1)]
    return clock


def check_pixels(scene, read_frame, *, clock=None):
    """Check exact beat artwork, then sample each declared movement between beats."""
    beats = scene["board"]["beats"]
    canvas = scene["board"]["canvas"]
    key = scene["scene"]["id"]
    for action in scene["actions"]:
        name = action["subject"]
        times = [b["at"] for b in beats[action["start"]:action["end"]+1]]
        for index, t in enumerate(times):
            pose = pose_at(scene, clock(t) if clock else t)[name]
            frame = read_frame(t)
            for mark in action["landmarks"]:
                xy = point(pose, mark["uv"])
                if not _matches(frame, xy, mark["color"], canvas):
                    raise ValueError(f"{key}/{name} at {t:g}s: missing landmark near {xy}")
            if clock and index:
                start = times[index-1]
                mid = (t+start)/2
                middle = read_frame(mid)
                if not clock(start) < clock(mid) < clock(t):
                    raise ValueError(f"{key}/{name}: no intermediate frame at {mid:g}s, increase preview fps")
                middle_pose = pose_at(scene, clock(mid))[name]
                for mark in action["landmarks"]:
                    xy = point(middle_pose, mark["uv"])
                    if not _matches(middle, xy, mark["color"], canvas):
                        raise ValueError(f"{key}/{name}: missing intermediate motion at {mid:g}s near {xy}")
                # A physical beat can match endpoints and midpoint yet jump between them.
                if scene.get("revideo", {}).get("nodes", {}).get(name, {}).get("dynamics"):
                    for fraction in (0.25, 0.75):
                        when = start + fraction*(t-start)
                        pts = clock(when)
                        if pts in (clock(start), clock(t), clock(mid)):
                            raise ValueError(f"{key}/{name}: increase fps for motion review at {when:g}s")
                        sample_pose = pose_at(scene, pts)[name]
                        sample_frame = read_frame(when)
                        for mark in action["landmarks"]:
                            if not _matches(sample_frame, point(sample_pose, mark["uv"]), mark["color"], canvas):
                                raise ValueError(f"{key}/{name}: missing dynamic landmark at {pts:g}s")
                # A static backdrop matching every expected colour is not motion.
                earlier = read_frame(start)
                first = pose_at(scene, clock(start))[name]
                if all(_matches(earlier, point(pose, m["uv"]), m["color"], canvas)
                       and _matches(frame, point(first, m["uv"]), m["color"], canvas)
                       for m in action["landmarks"]):
                    raise ValueError(f"{key}/{name}: indistinct landmarks or static subject at {t:g}s")
        if relation := action["relation"]:
            end = pose_at(scene, clock(times[-1]) if clock else times[-1])
            for target, uv, color in [(name, relation["anchor"], action["landmarks"][0]["color"]),
                                      (relation["target"], relation["target_anchor"], relation["target_color"])]:
                if not _matches(frame, point(end[target], uv), color, canvas):
                    raise ValueError(f"{key}/{target}: missing rendered {relation['kind']} surface")
