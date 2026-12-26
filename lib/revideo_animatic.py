"""Low-resolution staging proof. Uses solved film time, without a browser or final effects."""

import math
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image, ImageDraw, ImageColor

from lib.design_sheets import _layers
from lib.revideo_scene import sample


def _caption(scene, at):
    shot = next(s for s in reversed(scene["revideo"]["shots"]) if s["at"] <= at)
    labels = [
        key
        for event in scene["timing"]["events"].values()
        for key, t in event["marks"].items()
        if key not in ("start", "end", "peak_speed") and 0 <= at - t < 0.32
    ]
    framing = shot["framing"][:26]
    return f"{at:06.2f}s   {framing}   {'  '.join(dict.fromkeys(labels))}", bool(labels)


def _frame(scene, at, w, h, scale):
    rig = scene["revideo"]
    image = Image.new("RGB", (w, h + 28), rig["style"]["background"][:7])
    draw = ImageDraw.Draw(image, "RGBA")
    poses = sample(scene, at)
    hidden = {n.get("matte") for n in rig["nodes"].values()}
    visible = {k: p for k, p in poses.items() if k not in hidden and p["opacity"] > 0}
    for _, node, pose in _layers(rig, visible):
        if "paths" in pose:
            for face in pose["paths"]:
                points = [(x * scale, y * scale) for x, y in face["xy"]]
                color = ImageColor.getrgb(face["fill"][:7])
                color = tuple(min(255, round(v * face["light"])) for v in color) + (
                    round(255 * pose["opacity"] * face["alpha"]),
                )
                if face["width"]:
                    draw.line(points, fill=color, width=max(1, round(scale * face["width"])))
                else:
                    draw.polygon(points, fill=color)
            continue
        x, y, a, b = pose["box"]
        u, v = pose["pivot"]
        sx, sy = a / node["size"][0], b / node["size"][1]
        angle = math.radians(pose["angle"])
        ca, sa = math.cos(angle), math.sin(angle)
        for part in node["parts"]:
            px, py = part["position"]
            pw, ph = part["size"]
            alpha = round(pose["opacity"] * part["opacity"] * 255)
            color = ImageColor.getrgb(part["fill"][:7]) + (alpha,)
            if part["kind"] == "ellipse":
                corners = [
                    (0.5 * math.cos(i * math.pi / 8), 0.5 * math.sin(i * math.pi / 8)) for i in range(16)
                ]
            elif part["kind"] == "path":
                # A path's origin is its upper left. Use an outline proxy so
                # decorative paths do not hide the action behind their boxes.
                corners = [(0, 0), (pose["reveal"], 0), (pose["reveal"], 1), (0, 1)]
            else:
                corners = [(-0.5, -0.5), (0.5, -0.5), (0.5, 0.5), (-0.5, 0.5)]
            points = []
            r = math.radians(part["angle"])
            for i, j in corners:
                dx = (px + i * pw * math.cos(r) - j * ph * math.sin(r)) * sx
                dy = (py + i * pw * math.sin(r) + j * ph * math.cos(r)) * sy
                points.append(
                    ((x + a * u + dx * ca - dy * sa) * scale, (y + b * v + dx * sa + dy * ca) * scale)
                )
            if part["kind"] == "path":
                draw.polygon(points, outline=color)
            else:
                draw.polygon(points, fill=color)
    caption, highlight = _caption(scene, at)
    draw.rectangle((0, h, w, h + 28), fill="#102136")
    draw.text((7, h + 6), caption, fill="#ffda87" if highlight else "#ffffff")
    return image


def _vector_frames(folder, scene, w, h, scale, times):
    # Keep curves and type recognizable on platforms with FFmpeg's SVG decoder.
    from xml.etree.ElementTree import Element, SubElement, tostring
    from lib.design_sheets import draw_pose

    for i, at in enumerate(times):
        root = Element("svg", xmlns="http://www.w3.org/2000/svg", width=str(w), height=str(h + 28))
        rig = scene["revideo"]
        SubElement(root, "rect", width=str(w), height=str(h), fill=rig["style"]["background"][:7])
        tile = SubElement(root, "g", transform=f"scale({scale})")
        draw_pose(tile, scene, at)
        caption, highlight = _caption(scene, at)
        SubElement(root, "rect", y=str(h), width=str(w), height="28", fill="#102136")
        SubElement(
            root,
            "text",
            x="8",
            y=str(h + 18),
            fill="#ffda87" if highlight else "#fff",
            **{"font-size": "13", "font-family": "sans-serif"},
        ).text = caption
        (folder / f"{i:06d}.svg").write_bytes(tostring(root, encoding="utf-8"))


def animatic(scene):
    w, h = scene["board"]["canvas"]
    scale = min(480 / max(w, h), 1.0)
    w, h = [max(2, 2 * round(size * scale / 2)) for size in (w, h)]
    start, end = [scene["scene"][k] for k in ("start_seconds", "end_seconds")]
    fps = 12
    with TemporaryDirectory() as tmp:
        path = Path(tmp) / "animatic.mp4"
        base = ["ffmpeg", "-v", "error", "-nostdin"]
        output = [
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-threads",
            "1",
            "-preset",
            "veryfast",
            "-crf",
            "21",
            str(path),
        ]
        count = math.ceil((end - start) * fps - 1e-8)
        if count <= 720 and not any(n["depth"] is not None for n in scene["revideo"]["nodes"].values()):
            decoders = subprocess.check_output([*base, "-decoders"], timeout=10)
            if b"librsvg" in decoders:
                _vector_frames(Path(tmp), scene, w, h, scale, (start + i / fps for i in range(count)))
                subprocess.run(
                    [
                        *base,
                        "-framerate",
                        str(fps),
                        "-c:v",
                        "librsvg",
                        "-i",
                        str(Path(tmp) / "%06d.svg"),
                        *output,
                    ],
                    check=True,
                    timeout=120,
                )
                return path.read_bytes()
        command = [
            *base,
            "-f",
            "rawvideo",
            "-pix_fmt",
            "rgb24",
            "-s",
            f"{w}x{h + 28}",
            "-r",
            str(fps),
            "-i",
            "pipe:0",
            *output,
        ]
        with subprocess.Popen(command, stdin=subprocess.PIPE) as encoder:
            for i in range(count):
                at = start + i / fps
                encoder.stdin.write(_frame(scene, at, w, h, scale).tobytes())
            encoder.stdin.close()
            if encoder.wait(timeout=40):
                raise ValueError("Cannot encode staging animatic")
        return path.read_bytes()
