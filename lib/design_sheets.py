"""Inspectable, self-contained vector studies before any browser rendering."""

from math import ceil
from xml.etree.ElementTree import Element, SubElement, tostring


def sheet(total, columns, width, height):
    root = Element(
        "svg",
        xmlns="http://www.w3.org/2000/svg",
        width=str(columns * width),
        height=str(ceil(total / columns) * (height + 34)),
    )
    SubElement(root, "rect", width="100%", height="100%", fill="#122035")

    def cell(i, title, w, h, background):
        x, y = i % columns * width, i // columns * (height + 34)
        SubElement(
            root,
            "text",
            x=str(x + 10),
            y=str(y + 22),
            fill="white",
            **{"font-family": "sans-serif", "font-size": "14"},
        ).text = title
        scale = min((width - 10) / w, height / h)
        dx, dy = x + (width - w * scale) / 2, y + 30 + (height - h * scale) / 2
        group = SubElement(root, "g", transform=f"translate({dx} {dy}) scale({scale})")
        clip = SubElement(SubElement(group, "defs"), "clipPath", id=f"tile{i}")
        SubElement(clip, "rect", width=str(w), height=str(h))
        tile = SubElement(group, "g", **{"clip-path": f"url(#tile{i})"})
        SubElement(tile, "rect", width=str(w), height=str(h), fill=background)
        return tile

    return root, cell


def draw(group, part, size, material):
    x, y = part["position"]
    w, h = part["size"] or size
    attrs = dict(
        fill=material["fill"],
        stroke=material["stroke"],
        opacity=str(part["opacity"]),
        transform=f"translate({x} {y}) rotate({part['angle']})",
    )
    attrs["stroke-width"] = str(material["width"])
    kind = part["kind"]
    if kind in ("ellipse", "sphere"):
        SubElement(group, "ellipse", rx=str(w / 2), ry=str(h / 2), **attrs)
    elif kind == "path":
        SubElement(group, "path", d=part["data"], **attrs)
    elif kind == "text":
        SubElement(
            group,
            "text",
            **attrs,
            **{"font-size": str(h), "text-anchor": "middle", "dominant-baseline": "central"},
        ).text = part["data"]
    elif kind == "cylinder":
        r = w * part["taper"] / 2
        SubElement(
            group, "polygon", points=f"{-r},{-h / 2} {r},{-h / 2} {w / 2},{h / 2} {-w / 2},{h / 2}", **attrs
        )
    else:
        SubElement(
            group,
            "rect",
            x=str(-w / 2),
            y=str(-h / 2),
            width=str(w),
            height=str(h),
            rx=str(part["radius"] or 0),
            **attrs,
        )


def _draw_face(obj, path):
    line = path["width"]
    fill = path["fill"]
    rgb = [min(255, int(int(fill[j : j + 2], 16) * path["light"] + 0.5)) for j in (1, 3, 5)]
    color = "#" + bytes(rgb).hex() + fill[7:]
    SubElement(
        obj,
        "polyline" if line else "polygon",
        points=" ".join(f"{x},{y}" for x, y in path["xy"]),
        fill="none" if line else color,
        stroke=color,
        opacity=str(path["alpha"]),
        **{
            "stroke-width": str(line or 0.65),
            "stroke-linejoin": "round",
            "stroke-linecap": "round",
        },
    )


def _solid_study(node, size, materials):
    """Fit the actual projected art, including overhangs beyond the rig's placement box."""
    from lib.revideo_camera import camera_model, spatial_pose
    from lib.revideo_space import resolve_visibility

    w, h = size
    parts = [
        dict(part, size=part["size"] or size, fill=materials[part["material"]]["fill"])
        for part in node["parts"]
    ]
    extent = max(
        sum(map(abs, p["position"]))
        + abs(p["offset_z"])
        + (sum(p["size"]) + p["thickness"]) * max(1, p["taper"])
        for p in parts
    )
    distance = 4 * (extent + w + h)
    project = camera_model((w / 2, h / 2, 1, 0, 24, distance, -24, 0), size)
    # Parts are still in top-left artwork coordinates. No animation or rig is evaluated.
    rig = dict(nodes={"art": dict(parts=parts, size=size, z=0, cable=None)}, depth_range=True)
    state = dict(x=0, y=0, depth=0, pivot=[0, 0], sx=w, sy=h, angle=0, scale=1, opacity=1)
    pose = spatial_pose("art", {"art": state}, rig, 0, project)
    resolve_visibility({"art": pose}, distance)
    return pose


def art_sheet(art, style):
    root, cell = sheet(len(art["nodes"]), 4, 260, 144)
    for i, (name, node) in enumerate(art["nodes"].items()):
        size = art["sizes"][name]
        if art.get("depth_range") and node["depth"] is not None and not node["cable"]:
            pose = _solid_study(node, size, style["materials"])
            x, y, w, h = pose["box"]
            pad = max(w, h) * 0.045
            tile = cell(i, f"{name}  /  z {node['depth']:g}", w + 2 * pad, h + 2 * pad, style["background"])
            group = SubElement(tile, "g", transform=f"translate({pad - x} {pad - y})")
            for face in pose["paths"]:
                _draw_face(group, face)
            continue
        tile = cell(i, f"{name}  /  {node['layer']}", *size, style["background"])
        for part in node["parts"]:
            draw(tile, part, size, style["materials"][part["material"]])
    return tostring(root, encoding="unicode")


def _layers(rig, poses):
    layers = []
    for name, pose in poses.items():
        node = rig["nodes"][name]
        if rig.get("depth_range") and "paths" in pose:
            for face in pose["paths"]:
                layers.append(((1, face["order"]), node, dict(pose, paths=[face])))
        else:
            layers.append(((0 if node["layer"] == "far" else 2, node["z"]), node, pose))
    return sorted(layers, key=lambda item: item[0])


def draw_pose(tile, scene, at):
    from lib.revideo_scene import sample

    rig = scene["revideo"]
    hidden = {n.get("matte") for n in rig["nodes"].values()}
    poses = {name: p for name, p in sample(scene, at).items() if name not in hidden}
    for _, node, pose in _layers(rig, poses):
        obj = SubElement(tile, "g", opacity=str(pose["opacity"]))
        if "paths" in pose:
            for path in pose["paths"]:
                _draw_face(obj, path)
        else:
            x, y, w, h = pose["box"]
            u, v = pose["pivot"]
            a, b = node["size"]
            obj.set(
                "transform",
                f"translate({x + w * u} {y + h * v}) rotate({pose['angle']}) scale({w / a} {h / b})",
            )
            for part in node["parts"]:
                draw(obj, part, node["size"], part)


def storyboard(scene):
    from lib.revideo_scene import camera_at

    rig = scene["revideo"]
    beats = scene["board"]["beats"]
    times = {beat["at"]: "" for beat in beats}
    for marks in scene.get("timing", {}).get("suspensions", {}).values():
        for edge, at in marks.items():
            times[at] = edge
    for shot in scene["shot_list"]:
        start, mid, end = shot["views"]
        times[start["at"]] = "in"
        times[mid["at"]] = "mid"
        times[end["at"]] = "out"
    root, cell = sheet(len(times), 2, 520, 284)
    for i, (at, label) in enumerate(sorted(times.items())):
        beat = next((b for b in reversed(beats) if b["at"] <= at), beats[0])
        shot = next(s for s in reversed(scene["shot_list"]) if s["at"] <= at)
        _, _, zoom, _, pitch, _, yaw, _ = camera_at(scene, at)
        title = f"{at:g}s {label}   {beat['focus']}   pitch {pitch:.1f}°   yaw {yaw:.1f}°   {zoom:.2f}×   {shot['framing']}"
        tile = cell(i, title, *scene["board"]["canvas"], rig["style"]["background"])
        draw_pose(tile, scene, at)
    return tostring(root, encoding="unicode")


def space_sheet(plan, coverage=None):
    """Orthographic staging guides. Point symbols are pivots, not collision hulls."""
    nodes = [(k, v) for k, v in plan["objects"].items() if v["depth"] is not None]
    w, h = plan["world"]
    back, front = plan["depth_range"]
    root = Element(
        "svg",
        xmlns="http://www.w3.org/2000/svg",
        width="1320",
        height=str(max(560, 90 + len(nodes) * 26)),
        **{"font-family": "sans-serif"},
    )
    SubElement(root, "rect", width="100%", height="100%", fill="#122035")

    def label(x, y, text, color="#E9FAFF", size=15):
        SubElement(root, "text", x=str(x), y=str(y), fill=color, **{"font-size": str(size)}).text = text

    label(
        24,
        34,
        "Solved pivot paths  /  dots mark endpoints" if coverage else "Initial pivots  /  placement guides",
        size=20,
    )
    actors = {item["event"]["subject"] for item in plan["events"].values()}
    colors = ["#FFD177" if key in actors else "#86DCD6" for key, _ in nodes]
    for i, (key, obj) in enumerate(nodes):
        label(1050, 89 + 26 * i, f"{i + 1}   {key}   z {obj['depth']:g}", colors[i])
    for axis, span, heading in [
        (1, h, "Front   X / Y     ↓ down"),
        (2, front - back, "Top   X / Z     ↓ toward viewer"),
    ]:
        x0 = 24 + (axis - 1) * 510
        label(x0, 77, heading)
        scale = min(485 / w, 425 / span)
        y0 = 96 - (back * scale if axis == 2 else 0)
        SubElement(
            root, "rect", x=str(x0), y="96", width=str(w * scale), height=str(span * scale), fill="#213653"
        )
        labels = []
        for i, (_, obj) in enumerate(nodes):
            x, y, a, b = obj["box"]
            px = x0 + (x + a * obj["pivot"][0]) * scale
            py = y0 + (y + b * obj["pivot"][1] if axis == 1 else obj["depth"]) * scale
            if axis == 1:
                SubElement(
                    root,
                    "rect",
                    x=str(x0 + x * scale),
                    y=str(y0 + y * scale),
                    width=str(a * scale),
                    height=str(b * scale),
                    fill="none",
                    stroke=colors[i],
                    opacity=".5",
                )
            SubElement(root, "circle", cx=str(px), cy=str(py), r="4", fill=colors[i])
            # A vertical stack often projects onto a single point in the top view.
            lx, ly = px + 7, py - 6
            while any(abs(lx - a) < 28 and abs(ly - b) < 16 for a, b in labels):
                ly += 18
            labels.append((lx, ly))
            label(lx, ly, str(i + 1), colors[i], 13)
        for entry in (coverage or {}).values():
            points = [
                (x0 + sample["position"][0] * scale, y0 + sample["position"][axis] * scale)
                for sample in entry["samples"]
            ]
            SubElement(
                root,
                "polyline",
                points=" ".join(f"{x},{y}" for x, y in points),
                fill="none",
                stroke="#FF866B",
                **{"stroke-width": "2.5"},
            )
            x, y = points[-1]
            SubElement(root, "circle", cx=str(x), cy=str(y), r="4", fill="#FF866B")
    return tostring(root, encoding="unicode")
