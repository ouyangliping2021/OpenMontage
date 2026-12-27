"""Compare decoded frames with the actual composite, independent of palette."""

from __future__ import annotations

from contextlib import closing
from hashlib import sha256
import json
import math
import subprocess

from PIL import Image, ImageChops, ImageStat

from lib.revideo_scene import sample


def inspection_plan(scenes, fps):
    probes, actions = {}, []
    for scene in scenes:
        beats = scene["board"]["beats"]
        stop = math.ceil(scene["scene"]["end_seconds"] * fps - 1e-8) - 1
        for action in scene["actions"]:
            name = action["subject"]
            times = [b["at"] for b in beats[action["start"] : action["end"] + 1]]
            indices = []
            for a, b in zip(times, times[1:]):
                count = 4 if scene["revideo"]["nodes"][name].get("dynamics") else 2
                frames = [
                    min(stop, math.ceil((a + (b - a) * i / count) * fps - 1e-8)) for i in range(count + 1)
                ]
                if len(set(frames)) < len(frames):
                    raise ValueError(f"{name}: increase fps for motion review at {a:g}s")
                indices.extend(frames)
            timing = scene.get("timing", {})
            marks = list(timing.get("suspensions", {}).get(name, {}).values())
            for key, event in timing.get("events", {}).items():
                move = scene["revideo"]["moves"][key]
                if event["subject"] == name and (
                    move.get("window") or move.get("drawing") or move.get("reveal")
                ):
                    start, end = (event["marks"][edge] for edge in ("start", "end"))
                    marks.extend([start, (start + end) / 2, end])
            for hit in timing.get("simulation", {}).get("contacts", []):
                if name in hit["bodies"] and times[0] <= hit["at"] <= times[-1]:
                    marks.extend(hit["at"] + delta / fps for delta in (-1, 0, 1))
            for mark in marks:
                if times[0] <= mark <= times[-1]:
                    indices.append(max(indices[0], min(indices[-1], round(mark * fps))))
            indices = sorted(set(indices))
            for frame in indices:
                probes.setdefault(frame, set()).add(name)
            if relation := action["relation"]:
                probes[indices[-1]].add(relation["target"])
            actions.append((scene, name, sorted(set(indices))))
    return {n: sorted(ids) for n, ids in probes.items()}, actions


def _decoded(folder, indices, fps, count):
    path = folder / ("movie.mov" if (folder / "movie.mov").is_file() else "movie.mp4")
    info = json.loads(
        subprocess.check_output(
            [
                "ffprobe",
                "-v",
                "error",
                "-select_streams",
                "v:0",
                "-show_entries",
                "stream=width,height:packet=pts_time",
                "-of",
                "json",
                str(path),
            ],
            timeout=120,
        )
    )
    pts = sorted(float(p["pts_time"]) for p in info["packets"])
    if len(pts) != count or any(abs(t - i / fps) > 1e-4 for i, t in enumerate(pts)):
        raise ValueError("Missing or mistimed animation frames")
    w, h = (info["streams"][0][k] for k in ("width", "height"))
    # Decode once. The filter file keeps long shot lists out of argv.
    select = folder / "select.txt"
    select.write_text("select='" + "+".join(f"eq(n,{n})" for n in indices) + "'")
    cmd = [
        "ffmpeg",
        "-nostdin",
        "-v",
        "error",
        "-xerror",
        "-i",
        str(path),
        "-an",
        "-filter_script:v",
        str(select),
        "-vsync",
        "0",
        "-pix_fmt",
        "rgb24",
        "-f",
        "rawvideo",
        "-",
    ]
    with subprocess.Popen(cmd, stdout=subprocess.PIPE) as proc:
        try:
            for n in indices:
                data = proc.stdout.read(w * h * 3)
                if len(data) != w * h * 3:
                    raise ValueError(f"Missing decoded frame {n}")
                yield n, Image.frombytes("RGB", (w, h), data)
            if proc.stdout.read(1) or proc.wait(timeout=60):
                raise ValueError("Cannot verify animation frames")
        finally:
            if proc.poll() is None:
                proc.kill()


def _compare(source, decoded, poses, frame):
    reference = source.convert("RGB").resize(decoded.size, Image.Resampling.LANCZOS)
    diff = ImageChops.difference(reference, decoded)
    if sum(ImageStat.Stat(diff).mean) / 3 > 18:
        raise ValueError(f"Animation composite mismatch at frame {frame}")
    for name, pose in poses.items():
        x, y, w, h = pose["box"]
        # Conservative window around the pivot also covers rotated slim parts.
        u, v = pose["pivot"]
        cx, cy = x + w * u, y + h * v
        radius = math.hypot(w, h)
        axes = [
            (c * scale / total, radius * scale / total, scale)
            for c, scale, total in zip((cx, cy), decoded.size, source.size)
        ]
        box = tuple(max(0, int(c - r)) for c, r, _ in axes) + tuple(
            min(bound, math.ceil(c + r)) for c, r, bound in axes
        )
        if box[0] < box[2] and box[1] < box[3] and sum(ImageStat.Stat(diff.crop(box)).mean) / 3 > 30:
            raise ValueError(f"Animation subject mismatch for {name} at frame {frame}")


def verify_export(folder, fps, count, probes, actions, visible):
    by_frame = {frame: scene for scene, _, frames in actions for frame in frames}
    signatures = {}
    with closing(_decoded(folder, sorted(probes), fps, count)) as decoded:
        for n, image in decoded:
            poses = sample(by_frame[n], n / fps)
            with Image.open(folder / f"ref-{n}.png") as source:
                _compare(source, image, {k: poses[k] for k in probes[n]}, n)
                signatures[n] = (sha256(source.tobytes()).digest(), sha256(image.tobytes()).digest())
    notes, checks = [], []
    for scene, name, frames in actions:
        label = f"{scene['scene']['id']}/{name} at {frames[0] / fps:g}s"
        masks = [visible[n][name] for n in frames]
        centers = [m["centroid"] for m in masks if m["pixels"]]
        if not centers:
            raise ValueError(f"{label}: subject invisible throughout action")
        weakest = min(frames, key=lambda n: visible[n][name]["fraction"])
        fraction = visible[weakest][name]["fraction"]
        travel = sum(math.dist(a, b) for a, b in zip(centers, centers[1:]))
        checks.append(
            dict(
                subject=name,
                scene=scene["scene"]["id"],
                start=frames[0] / fps,
                end=frames[-1] / fps,
                centroid_travel_px=round(travel, 2),
                weakest_at=weakest / fps,
                min_visible_fraction=round(fraction, 3),
            )
        )
        if fraction < 0.25:
            notes.append(f"{label}: inspect occlusion or contrast at {weakest / fps:g}s")
        if travel < 4 or any(len({signatures[n][k] for n in frames}) < 3 for k in (0, 1)):
            # A small or perfectly tracked action can be stationary on screen.
            # Only fail a frozen scene, and flag individual beats for inspection.
            notes.append(f"{label}: inspect screen motion and camera tracking")
    for scene in {id(s): s for s, _, _ in actions}.values():
        frames = {n for s, _, indices in actions if s is scene for n in indices}
        if any(len({signatures[n][k] for n in frames}) < 2 for k in (0, 1)):
            raise ValueError(f"{scene['scene']['id']}: frozen rendered action samples")
        for action in scene["actions"]:
            if relation := action["relation"]:
                end = scene["board"]["beats"][action["end"]]["at"]
                n = min(max(frames), math.ceil(end * fps - 1e-8))
                target = relation["target"]
                if target in visible[n] and not visible[n][target]["pixels"]:
                    notes.append(f"{target}: inspect the hidden {relation['kind']} target at {n / fps:g}s")
    return dict(samples=len(probes), actions=checks, notes=notes)
