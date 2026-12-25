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
    if kind == "ellipse":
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


def art_sheet(art, style):
    root, cell = sheet(len(art["nodes"]), 4, 260, 144)
    for i, (name, node) in enumerate(art["nodes"].items()):
        size = art["sizes"][name]
        tile = cell(i, f"{name}  /  {node['layer']}", *size, style["background"])
        for part in node["parts"]:
            draw(tile, part, size, style["materials"][part["material"]])
    return tostring(root, encoding="unicode")


def storyboard(scene):
    from lib.revideo_scene import camera_at, sample

    rig = scene["revideo"]
    beats = scene["board"]["beats"]
    times = {beat["at"]: "" for beat in beats}
    for shot in scene["shot_list"]:
        start, mid, end = shot["views"]
        times[start["at"]] = "in"
        times[mid["at"]] = "mid"
        times[end["at"]] = "out"
    root, cell = sheet(len(times), 2, 520, 284)
    for i, (at, label) in enumerate(sorted(times.items())):
        beat = next((b for b in reversed(beats) if b["at"] <= at), beats[0])
        shot = next(s for s in reversed(scene["shot_list"]) if s["at"] <= at)
        _, _, zoom, _, pitch, _ = camera_at(scene, at)
        title = f"{at:g}s {label}   {beat['focus']}   pitch {pitch:.1f}°   {zoom:.2f}×   {shot['framing']}"
        tile = cell(i, title, *scene["board"]["canvas"], rig["style"]["background"])
        poses = sample(scene, at)
        for name, node in sorted(rig["nodes"].items(), key=lambda item: item[1]["z"]):
            pose = poses[name]
            obj = SubElement(tile, "g", opacity=str(pose["opacity"]))
            if "paths" in pose:
                for path in pose["paths"]:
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
    return tostring(root, encoding="unicode")
