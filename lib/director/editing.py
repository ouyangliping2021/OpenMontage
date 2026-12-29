"""Cut decisions measured on the same frame clock as the native renders."""

import math

from lib.animation_scene import _bounds, sample


def track(scene, name, start, stop, fps, entering):
    node = scene["rig"]["nodes"].get(name)
    if not node:
        raise ValueError(f"{scene['scene']['id']}: missing cut subject {name}")
    first, end = math.ceil(start * fps - 1e-8), math.ceil(stop * fps - 1e-8) - 1
    if first > end:
        raise ValueError("Cut needs at least one rendered frame on both sides")
    index = first if entering else end
    span = min(end - first, max(1, round(fps * 0.12)))
    w, h = scene["board"]["canvas"]

    def position(i):
        pose = sample(scene, i / fps)[name]
        x, y, a, b = pose["box"]
        return dict(
            center=[(x + a / 2) / w, (y + b / 2) / h],
            size=[a / w, b / h],
            visible=bool(_bounds(pose, (w, h))),
            opacity=pose["opacity"],
            coverage=max(0, min(w, x + a) - max(x, 0)) * max(0, min(h, y + b) - max(y, 0)) / (w * h),
        )

    edge = position(index)
    near = position(index + (span if entering else -span))
    delta = [b - a for a, b in zip(edge["center"], near["center"])]
    return dict(
        edge,
        frame=index,
        node=name,
        layer=node["layer"],
        speed=math.hypot(*delta) * fps / max(1, span),
        travel=delta if entering else [-v for v in delta],
    )


def _measure(cut, out, inc):
    notes = []
    if not out["visible"] or not inc["visible"] or min(out["opacity"], inc["opacity"]) < 0.2:
        notes.append("Check the reveal of the matched subject")
    jump = math.dist(out["center"], inc["center"])
    data = dict(focus_jump=round(jump, 4))
    kind = cut["kind"]
    if kind == "graphic":
        size = math.dist(out["size"], inc["size"])
        data["size_change"] = round(size, 4)
        if size > 0.18 or jump > 0.12:
            notes.append("Align the silhouettes and compare their projected scale")
    elif kind == "motion":
        a, b = out["travel"], inc["travel"]
        speed = math.hypot(*a) * math.hypot(*b)
        cosine = sum(x * y for x, y in zip(a, b)) / speed if speed > 1e-8 else None
        data["direction_cosine"] = None if cosine is None else round(cosine, 4)
        speeds = sorted([out["speed"], inc["speed"]])
        if cosine is None or cosine < 0.7 or jump > 0.28 or speeds[1] > 2 * speeds[0]:
            notes.append("Check motion direction, speed and position across the cut")
    elif kind == "eyeline":
        distance = math.dist(cut["gaze"], inc["center"])
        data["gaze_error"] = round(distance, 4)
        if distance > 0.12:
            notes.append("Move the incoming subject toward the intended gaze point")
    elif kind == "occlusion":
        if out["layer"] != "near" or out["coverage"] < 0.65 or out["opacity"] < 0.8:
            notes.append("Check foreground coverage on the last outgoing frame")
    return dict(**data, checks=notes)


def edit_list(shots, measure, edges):
    """A new neighbour changes the cut check, never the other scene's pixels."""
    decisions = []
    for i, shot in enumerate(shots):
        if i == 0:
            if shot.get("cut"):
                raise ValueError("An opening shot has no outgoing scene to match")
            continue
        prior = shots[i - 1]
        if not (cut := shot.get("cut")):
            left, right = edges[i - 1][1], edges[i][0]
            jump = math.dist(left["center"], right["center"])
            decisions.append(
                dict(
                    at=shot["film_at"],
                    kind="cut",
                    outgoing=prior["scene"],
                    incoming=shot["scene"],
                    before=left,
                    after=right,
                    focus_jump=round(jump, 4),
                    checks=["Check focus handoff"] if jump > 0.28 else [],
                )
            )
            continue
        out = measure(prior, cut["outgoing"], False)
        inc = measure(shot, cut["incoming"], True)
        decisions.append(
            dict(
                at=shot["film_at"],
                kind=cut["kind"],
                reason=cut["reason"],
                outgoing=prior["scene"],
                incoming=shot["scene"],
                before=out,
                after=inc,
                **_measure(cut, out, inc),
            )
        )
    return decisions
