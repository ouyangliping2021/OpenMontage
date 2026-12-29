"""Compare authored intentions to solved poses, then aggregate on the film clock."""

import math
import re
from collections import Counter
from itertools import pairwise

from lib.animation_scene import _bounds, sample, world_at

from .geometry import geometry_checks


def movement(shot):
    views = shot["views"]
    first = views[0]
    result = set()
    for a, b in pairwise(views):
        factor = b["zoom"] / a["zoom"]
        if abs(factor - 1) > 0.001:
            result.add("push" if factor > 1 else "pull")
        dx, dy = [v - u for u, v in zip(a["center"], b["center"])]
        if abs(dx) > 1 or abs(a["yaw"] - b["yaw"]) > 0.1:
            result.add("pan")
        if abs(dy) > 1:
            result.add("rise" if dy < 0 else "descend")
        if abs(a["yaw"] - b["yaw"]) > 0.1 or abs(a["pitch"] - b["pitch"]) > 0.1:
            result.add("orbit")
        if abs(a["roll"] - b["roll"]) > 0.1:
            result.add("roll")
    if not result and first["aim_depth"] == views[-1]["aim_depth"]:
        result.add("locked")
    if shot.get("hold"):
        result.add("hold")
    return sorted(result)


def camera_checks(scene):
    camera = scene["director_camera"]
    setups = scene["rig"]["shots"]
    shots = {
        setup["start"]: dict(shot, hold=setup.get("hold"), target=setup.get("target"))
        for shot, setup in zip(scene["shot_list"], setups, strict=True)
    }
    moves = {i: movement(shot) for i, shot in shots.items()}
    for request in camera["intents"]:
        start, move = request["start"], request["move"]
        if start not in shots:
            raise ValueError("Camera intent must reference an actual shot start beat")
        shot = shots[start]
        if move == "track":
            if not request["subject"] or shot["target"] != request["subject"]:
                raise ValueError(f"Shot {start}: tracking needs the same target as the camera")
        elif move not in moves[start]:
            raise ValueError(f"Shot {start}: expected {move}, measured {moves[start]}")
    for view in camera["coverage"]:
        if not view["size"]:
            continue
        shot = shots[view["start"]]
        pose = sample(scene, shot["at"])[shot["target"]]
        w, h = scene["board"]["canvas"]
        fraction = max(pose["box"][2] / w, pose["box"][3] / h)
        low, high = {
            "wide": (0, 0.36),
            "medium": (0.3, 0.65),
            "close": (0.6, 1.05),
            "extreme-close": (1, math.inf),
        }[view["size"]]
        if not low <= fraction <= high:
            yield {
                "issue": "shot_size",
                "at": shot["at"],
                "expected": view["size"],
                "fraction": round(fraction, 3),
            }
    intent = scene["scene"]["shot_intent"]
    for move, pattern in (
        ("pull", r"后拉|拉远|拉开镜头|pull[ -]?(out|back)|zoom out"),
        ("push", r"推近|推入|push in|zoom in"),
        ("orbit", r"环绕|orbit"),
        ("rise", r"镜头升起|从.{1,8}升起|镜头.{0,5}拉升|crane up"),
    ):
        if re.search(pattern, intent, re.IGNORECASE) and not any(move in row for row in moves.values()):
            yield {"issue": "camera_intent", "at": 0, "expected": move}


def _visible(pose, canvas):
    return pose.get("reveal") != 0 and bool(_bounds(pose, canvas))


def _early_effects(scene, constraints):
    # A delayed reaction that only expands and fades may already be visible
    # before its cause. The author can confirm a deliberately visible prop.
    for step in scene["events"]["steps"]:
        name, event = step["subject"], step["id"]
        if step["phase"] != "reaction" or name in constraints.initial or name in constraints.hidden_until:
            continue
        move = scene["rig"]["moves"][event]
        start = scene["timing"]["events"][event]["marks"]["start"]
        if not start or move["scale"] <= 1 or move["fade"] >= 0:
            continue
        if _visible(sample(scene, 0)[name], scene["board"]["canvas"]):
            yield {
                "issue": "possible_early_effect",
                "at": 0,
                "node": name,
                "event": event,
                "starts_at": start,
            }


def _initial(scene, constraints, fps):
    if not (constraints.initial or constraints.hidden_until):
        return
    canvas = scene["board"]["canvas"]
    poses = sample(scene, 0)
    for name in set(constraints.initial) | set(constraints.hidden_until):
        if name not in poses:
            raise ValueError(f"Unknown initial state subject {name}")
    for name, state in constraints.initial.items():
        if state == "still":
            a, b = (world_at(scene, t)[name] for t in (0, 1 / fps))
            if any(abs(a[k] - b[k]) > 1e-5 for k in ("x", "y", "depth", "angle", "sx", "sy")):
                raise ValueError(f"{name}: expected a stationary first frame")
        elif _visible(poses[name], canvas) != (state == "visible"):
            raise ValueError(f"{name}: expected {state} at 0s")
    deadlines = {}
    for name, event in constraints.hidden_until.items():
        times = scene["timing"]["events"]
        if event not in times:
            raise ValueError(f"{name}: unknown reveal event {event}")
        deadlines[name] = math.ceil(times[event]["marks"]["start"] * fps - 1e-8)
    # Evaluate the world once per frame for all pending reveals. Only project
    # a full scene when a subject could actually be visible.
    for i in range(max(deadlines.values(), default=0)):
        frame = world_at(scene, i / fps)
        projected = None
        for name, stop in deadlines.items():
            if i >= stop or not frame[name]["opacity"] or frame[name].get("reveal") == 0:
                continue
            if projected is None:
                projected = sample(scene, i / fps)
            if _visible(projected[name], canvas):
                raise ValueError(f"{name}: visible at {i / fps:.4f}s before {constraints.hidden_until[name]}")


def _captions(scene, fps):
    names = scene["director_camera"]["captions"]
    if not names:
        return
    for shot in scene["shot_list"][1:]:
        index = math.ceil(shot["at"] * fps - 1e-8)
        before, after = [sample(scene, t / fps) for t in (index - 1, index)]
        for name in names:
            a, b = before[name], after[name]
            if min(a["opacity"], b["opacity"]) < 0.2:
                continue
            change = max(abs(v - u) for u, v in zip(a["box"], b["box"]))
            if change > 2 or abs(a["angle"] - b["angle"]) > 0.1:
                yield {"issue": "caption_jump", "at": shot["at"], "node": name, "change_px": round(change, 2)}


def audit_scene(scene, constraints, fps):
    _initial(scene, constraints, fps)
    geometry = geometry_checks(scene, constraints, fps)
    notes = [
        *geometry.pop("warnings"),
        *_early_effects(scene, constraints),
        *camera_checks(scene),
        *_captions(scene, fps),
    ]
    return {"geometry": geometry, "warnings": notes, "captions": len(scene["director_camera"]["captions"])}


def camera_audit(film, shots, reports):
    rows = [
        {"scene": s["scene"], "at": s["film_at"], "moves": movement(s), "framing": s["framing"]}
        for s in shots
    ]
    counts = Counter(move for row in rows for move in row["moves"])
    warnings = []
    for move, count in counts.items():
        if len(rows) >= 3 and count / len(rows) >= 0.8:
            warnings.append({"issue": "repeated_camera", "at": 0, "move": move, "count": count})
    # A common template for all voice gaps is useful for slide narration
    # but merits a deliberate rhythm decision for a longer sequence.
    pairs = [s.sections for s in film.scenes if len(s.sections) == 2]
    if len(pairs) == len(film.scenes) >= 3:
        gaps = [(x.get("start_seconds"), x.get("end_seconds"), y.get("start_seconds")) for x, y in pairs]
        if all(isinstance(t, (int, float)) for triple in gaps for t in triple):
            timing = {(round(a, 2), round(c - b, 2)) for a, b, c in gaps}
            if len(timing) == 1:
                lead, pause = timing.pop()
                warnings.append({"issue": "repeated_narration_timing", "at": 0, "lead": lead, "pause": pause})
    offset = 0
    for entry in film.scenes:
        for note in reports[entry.id]["warnings"]:
            warnings.append(dict(note, scene=entry.id, at=round(offset + note["at"], 6)))
        offset += entry.duration
    return {
        "shots": rows,
        "histogram": dict(counts),
        "warnings": warnings,
        "facts": {
            "shots": len(rows),
            "captions": sum(item["captions"] for item in reports.values()),
            "sections": sum(len(s.sections) for s in film.scenes),
        },
    }
