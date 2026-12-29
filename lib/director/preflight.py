"""Checks on the effective palette, authored planes and projected beat poses."""

from lib.animation_scene import _bounds, sample


def static_errors(design, palette, captions):
    """Report independent authoring mistakes together, before solving motion."""
    key = design["id"]
    style = design["direction"]["treatments"][key]["style"]
    materials = style["materials"]
    nodes = design["art"]["nodes"]
    approved = {c.lower() for c in palette}
    for name, material in materials.items():
        colors = {k: material.get(k) for k in ("fill", "shade", "shadow_color")}
        if material.get("width"):
            colors["stroke"] = material.get("stroke", "#00000000")
        for i, stop in enumerate((material.get("gradient") or {}).get("stops", [])):
            colors[f"gradient.stops.{i}"] = stop["color"]
        for field, value in colors.items():
            if value and value.lower() not in approved:
                yield f"materials.{name}.{field}: {value} outside the approved palette"
    for name in captions:
        if name not in nodes:
            yield f"captions: unknown node {name}"
    volume = bool(design["art"].get("depth_range"))
    for name, node in nodes.items():
        layer = node.get("layer", "middle")
        parent = node.get("parent")
        flat = node.get("depth") is None
        if volume and flat == (layer == "middle"):
            yield f"{name}: use middle for solids, near or far for flat overlays"
        if parent in nodes and layer != nodes[parent].get("layer", "middle"):
            yield f"{name}: match parent {parent} layer"
        if name in captions and (parent or node.get("pin") or node.get("look_at")):
            yield f"{name}: screen captions must be independent of world objects"
        if name in captions and (not flat or layer == "far" or (volume and layer != "near")):
            yield f"{name}: use a flat foreground caption"
        for part in node["parts"]:
            if part["material"] not in materials:
                yield f"{name}: unknown material {part['material']}"
    for shot in design["layout"].get("shots", []):
        if shot.get("target") in captions or set(shot.get("keep", [])) & set(captions):
            yield "Camera tracking and framing cannot target screen captions"
    masks = {n.get("matte") for n in nodes.values()}
    for name in captions:
        if name in masks:
            yield f"captions: matte source {name} is hidden"
    for i, beat in enumerate(design["staging"]["beats"]):
        name = beat["focus"]
        if name not in nodes or name in masks:
            yield f"beat {i}: {name} must be a visible focus node"
        elif not any(part.get("opacity", 1) > 0 for part in nodes[name]["parts"]):
            yield f"beat {i}: focus {name} has only transparent parts"


def _area(box, other):
    x, y, w, h = box
    a, b, u, v = other
    return max(0, min(x + w, a + u) - max(x, a)) * max(0, min(y + h, b + v) - max(y, b)) / max(1e-9, w * h)


def projected_checks(scene, fps):
    """Use existing world projections. Bounding boxes suggest reviews, not pixel verdicts."""
    rig, board = scene["rig"], scene["board"]
    nodes, (w, h) = rig["nodes"], board["canvas"]
    margin = rig["margin"]
    captions = set(scene["director_camera"]["captions"])
    captions.update(k for k, n in nodes.items() if any(p["kind"] == "text" for p in n["parts"]))
    masks = {n.get("matte") for n in nodes.values()}
    beats = board["beats"]
    seen = set()

    def samples():
        for i, b in enumerate(beats):
            yield (
                b["at"],
                b["focus"],
                b["move"],
                {k: t["poses"][i]["opacity"] for k, t in scene["tracks"].items()},
            )
        last = (round(fps * scene["scene"]["end_seconds"]) - 1) / fps
        if captions and all(abs(last - b["at"]) > 1e-6 for b in beats):
            poses = sample(scene, last)
            yield (
                last,
                next((b["focus"] for b in reversed(beats) if b["at"] <= last), beats[0]["focus"]),
                {k: _bounds(p, (w, h)) for k, p in poses.items()},
                {k: p["opacity"] for k, p in poses.items()},
            )

    for at, focus, boxes, opacity in samples():
        for key in dict.fromkeys([focus, *sorted(captions)]):
            role = "caption" if key in captions else "focus"
            box = boxes.get(key)
            if not box:
                if key == focus:
                    yield dict(at=at, node=key, issue="focus_hidden")
                continue
            x, y, a, b = box
            seen.add(key)
            if min(x / w, y / h, 1 - (x + a) / w, 1 - (y + b) / h) < margin:
                yield dict(at=at, node=key, issue=role + "_margin")
            if opacity[key] < 0.2:
                yield dict(at=at, node=key, issue=role + "_low_opacity")
            for other, rect in boxes.items():
                if not rect or other in masks or nodes[other]["z"] <= nodes[key]["z"] or opacity[other] < 0.2:
                    continue
                if nodes[key].get("depth") is not None and nodes[other].get("depth") is not None:
                    continue  # The depth buffer decides visibility, not authored layer order.
                ratio = _area(box, rect)
                if ratio >= (0.05 if key in captions or other in captions else 0.5):
                    yield dict(
                        at=at, node=key, issue=role + "_overlap", above=other, box_fraction=round(ratio, 3)
                    )
    for key in sorted(set(scene["director_camera"]["captions"]) - seen):
        yield dict(node=key, issue="caption_absent_at_all_samples")


def report(scene, fps):
    warnings = [*scene["audit"]["warnings"], *projected_checks(scene, fps)]
    return dict(
        scene=scene["scene"]["id"],
        ok=True,
        warning_count=len(warnings),
        warnings=warnings[:12],
        contacts=scene["audit"]["geometry"]["contacts"][:12],
    )
