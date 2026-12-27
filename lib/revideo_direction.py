"""Solve editorial cues from the same world transforms as the renderer."""

import math
import re
from itertools import pairwise

from lib.revideo_camera import _contacts
from lib.rigid_body import turn


_NUMBER = re.compile(r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?")


def _topology(path):
    # Preserve the number of implicit segments after *each* drawing command.
    return re.sub(r"[\s,]+", "", _NUMBER.sub("#", path))


def validate_art(scene):
    rig = scene["revideo"]
    nodes = rig["nodes"]
    mattes = {n["matte"] for n in nodes.values() if n.get("matte")}
    for name, node in nodes.items():
        matte = node.get("matte")
        if matte and (matte not in nodes or nodes[matte].get("matte") or nodes[matte]["depth"] is not None):
            raise ValueError(f"{name}: use a separate flat matte without nested mattes")
        if node.get("invert_matte") and not matte:
            raise ValueError(f"{name}: inverted matte needs a source")
        if node["depth"] is not None and (matte or node.get("clip") or node.get("reactive")):
            raise ValueError(f"{name}: clip, matte and audio reaction require flat art")
        if node["depth"] is not None and any(p.get("gradient") or p.get("dash") for p in node["parts"]):
            raise ValueError(f"{name}: gradients and dashes need flat parts")
        ends = {}
        for step in sorted(rig["channels"][name], key=lambda s: s["from"]):
            move = rig["moves"][step["id"]]
            if node["depth"] is not None and (move.get("drawing") or move["reveal"]):
                raise ValueError(f"{name}: animate flat contours only")
            for d in move.get("drawing", []):
                i = d["part"]
                if i >= len(node["parts"]):
                    raise ValueError(f"{name}: missing part {i}")
                part = node["parts"][i]
                if part["kind"] != "path" and any(
                    d[k] is not None for k in ("morph", "trim_start", "trim_end")
                ):
                    raise ValueError(f"{name}: morph and trim require a path")
                if d["dash_offset"] and not part.get("dash"):
                    raise ValueError(f"{name}: dash_offset requires dash lengths")
                if d["morph"]:
                    source, target = part["data"], d["morph"]
                    if (
                        not re.match(r"\s*[Mm]", target)
                        or re.search("[Aa]", target)
                        or _topology(source) != _topology(target)
                    ):
                        raise ValueError(
                            f"{name}: morph needs matching SVG commands and coordinates; use cubic curves for arcs"
                        )
                for prop, val in d.items():
                    if val is None or prop == "part":
                        continue
                    if ends.get((i, prop), -1) > step["from"]:
                        raise ValueError(f"{name}: overlapping {prop} on part {i}")
                    ends[i, prop] = step["to"]
    if any(b["focus"] in mattes for b in scene["board"]["beats"]):
        raise ValueError("Choose visible artwork as focus, matte sources are hidden")


def changes_contour(rig, step):
    move = rig["moves"][step["id"]]
    if move["reveal"] or move.get("performance"):
        return True
    for d in move.get("drawing", []):
        if d["morph"] and d["morph"] != rig["nodes"][step["subject"]]["parts"][d["part"]]["data"]:
            return True
        if any(isinstance(v, list) and v[0] != v[1] for v in d.values()):
            return True
    return False


def suspension_marks(node, end):
    # Derivative of the damped displacement in support space. Its first
    # positive zero is the peak, independent of frame rate and platform drift.
    spec, catch = node["suspension"], node["catch"]
    w, d, rest = math.tau * spec["frequency"], spec["damping"], spec["drop"]
    v = catch["velocity"][1]
    b = (v - d * rest) / w
    at = catch["at"]
    peak = at + math.atan2(v, d * b - w * rest) / w
    settle = at + math.log(math.hypot(rest, b) / (0.02 * rest)) / d
    marks = {"contact": at}
    if peak < end:
        marks["peak"] = peak
    if settle < end:
        marks["settle"] = settle
    return marks


def plan_motion(scene, world_at):
    rig = scene["revideo"]
    end = scene["scene"]["end_seconds"]
    moments = {}
    for name, node in rig["nodes"].items():
        if node.get("catch"):
            moments[name] = suspension_marks(node, end)
    result = {}
    contacts = {
        (a["subject"], a["end"]) for a in scene["actions"] if (a["relation"] or {}).get("kind") == "contact"
    }
    for name, steps in rig["channels"].items():
        for s in steps:
            move = rig["moves"][s["id"]]
            length = s["to"] - s["from"]
            start, stop = [s["from"] + t * length for t in (move.get("window") or [0, 1])]
            marks = dict(start=start, end=stop)
            if target := move.get("impact_with"):
                pair = sorted([name, target])
                impacts = [
                    hit["at"]
                    for hit in rig.get("simulation", {}).get("contacts", [])
                    if hit["bodies"] == pair and start <= hit["at"] <= stop
                ]
                if not impacts:
                    raise ValueError(
                        f"{s['id']}: no simulated contact between {name} and {target} in the event window"
                    )
                marks["contact"] = impacts[0]
            elif (name, s["end"]) in contacts:
                marks["contact"] = s["to"]
            if s["intent"] == "separate":
                marks["release"] = s["from"]
            released = rig["nodes"][name].get("released")
            if released and s["from"] <= released["at"] <= s["to"]:
                marks["release"] = released["at"]
            if s["phase"] == "settle":
                marks["settle"] = stop
            for k, t in moments.get(name, {}).items():
                if s["from"] <= t <= s["to"]:
                    marks[k] = t
            # Report speed and spacing separately. Direction changes can be
            # invisible if only the net endpoint displacement is inspected.
            times = [start + (stop - start) * i / 16 for i in range(17)]
            poses = [world_at(scene, t)[name] for t in times]
            positions = [(p["x"], p["y"], p["depth"]) for p in poses]
            distances = [math.dist(a, b) for a, b in pairwise(positions)]
            fastest = max(range(16), key=distances.__getitem__)
            if distances[fastest] > 1e-6:
                marks["peak_speed"] = (times[fastest] + times[fastest + 1]) / 2
            result[s["id"]] = dict(
                subject=name,
                phase=s["phase"],
                marks=marks,
                holds_seconds=[start - s["from"], s["to"] - stop],
                rotation_deg=[
                    round(turn(a, b) if a.get("rotation") else b["angle"] - a["angle"], 3)
                    for a, b in pairwise(poses)
                ],
                spacing_px=[round(x, 3) for x in distances],
                fastest_interval=[times[fastest], times[fastest + 1]],
                peak_speed_px_s=round(distances[fastest] * 16 / (stop - start), 3),
            )
    for sound in scene["events"].get("sounds", []):
        cue_time(result, sound)
    timing = dict(events=result, suspensions=moments, cuts=[])
    if "simulation" in rig:
        timing["simulation"] = rig["simulation"]
    return timing


def cue_time(events, cue):
    try:
        return events[cue["event"]]["marks"][cue["edge"]] + cue["offset"]
    except KeyError as exc:
        raise ValueError(f"Unresolved {cue['event']}/{cue['edge']} cue") from exc


def direct_cuts(scene, automatic, previous, world_at):
    rig = scene["revideo"]
    shots = rig["shots"]
    timing = scene["timing"]
    end = scene["scene"]["end_seconds"]
    contacts = [scene["board"]["beats"][i]["at"] for i in _contacts(scene)]
    for i, shot in enumerate(shots):
        if not i and rig["style"].get("transition"):
            if shot.get("transition"):
                raise ValueError("Choose one entry transition")
            shot["transition"] = rig["style"]["transition"]
        if cue := shot.get("cut_on"):
            if not i:
                raise ValueError("First shot starts with the scene")
            shot["at"] = cue_time(timing["events"], cue)
        if not automatic or not i or shot["framing"] != "medium":
            continue
        name = shot["target"]
        marks = timing["suspensions"].get(name, {})
        if "peak" not in marks or shots[i - 1]["framing"] != "insert":
            continue
        contact, peak = marks["contact"], marks["peak"]
        # Prefer seeing the span before its greatest deflection. Keep the
        # approach and both sides of contact in one unbroken insert.
        proposed = max(contact + 0.45, peak - 0.35)
        if not (shots[i - 1]["at"] < contact and proposed < peak < shot["at"] + 0.35):
            continue
        if any(abs(t - proposed) < 0.25 for t in contacts):
            continue
        refs = [name]
        for node in rig["nodes"].values():
            wire = node["cable"]
            if wire and wire["load"] == name:
                refs.extend([wire["left"], wire["right"]])
        if any(rig["nodes"][x]["layer"] != "middle" for x in refs):
            continue
        timing["cuts"].append(
            dict(
                subject=name,
                planned=shot["at"],
                selected=proposed,
                peak=peak,
                keep=list(dict.fromkeys(refs)),
            )
        )
        pivot = world_at(scene, peak)[name]
        shot.update(
            at=proposed,
            target=None,
            lag=0,
            center=[pivot["x"], pivot["y"]],
            aim_depth=pivot["depth"] if rig.get("depth_range") else 0,
            keep=list(dict.fromkeys(refs)),
            purpose="Keep support and load visible through peak deflection",
        )
    for i, shot in enumerate(shots):
        until = shots[i + 1]["at"] if i + 1 < len(shots) else end
        if until <= shot["at"] or shot["at"] + shot["blend"] > until:
            raise ValueError("camera blends overlap or exceed scene, or solved cuts are out of order")
        if fx := shot.get("transition"):
            outgoing = rig if i else previous and previous["revideo"]
            if not outgoing or shot["blend"] or shot["at"] + fx["duration"] > until:
                raise ValueError(
                    "Graphic transition needs a preceding shot and must fit without camera blend"
                )
            if fx["kind"] == "shape_match" and (
                fx["source"] not in outgoing["nodes"] or fx["target"] not in rig["nodes"]
            ):
                raise ValueError("Missing shape match objects")

    for event in timing["events"].values():
        start, stop = (event["marks"][edge] for edge in ("start", "end"))
        event["coverage"] = [
            dict(shot=i, framing=shot["framing"], start=max(start, shot["at"]), end=min(stop, until))
            for i, shot in enumerate(shots)
            if (until := (shots[i + 1]["at"] if i + 1 < len(shots) else end)) > start and shot["at"] < stop
        ]
        event["inspect"] = [
            dict(cut_at=shot["at"], edge=edge, at=at)
            for shot in shots[1:]
            for edge, at in event["marks"].items()
            if edge not in ("start", "end") and abs(shot["at"] - at) < 0.12
        ]
