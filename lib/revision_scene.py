"""Map user frame numbers to a single scene and paint only its requested samples."""

from __future__ import annotations

import math
import re
from pathlib import Path

from lib import direct
from lib.animation_media import resolve
from lib.animation_render import ENGINE, browser, installed, runtime_id
from lib.animation_stream import paint_shots, shots
from lib.checkpoint import read_checkpoint
from lib.visual_workflow import _read


def windows(project, plan, movie):
    """Return zero-based, half-open windows on the actual export's frame clock."""
    if plan.direct:
        film = direct._film(project, plan)
        result, start = {}, 0
        for scene in film.scenes:
            end = start + round(scene.duration * film.fps)
            result[scene.id] = (start, end)
            start = end
        if movie.fps != film.fps or start != movie.frames:
            raise ValueError("Film and export clocks do not match")
        return film, result
    # Older Auto edits may have no scene metadata at all. Never guess cut points.
    scenes = None
    for step in plan.steps:
        if "scene_plan" in step.outputs:
            cp = read_checkpoint(project.parent, project.name, step.name)
            scenes = cp["artifacts"]["scene_plan"]
    if scenes is None and plan.visual_process:
        path = direct._local(project, "artifacts/scene_plan.json")
        if path.is_file():
            scenes = _read(path)
    if scenes is None:
        return None, {"video": (0, movie.frames)}
    # The approved Auto artifact may lack animation-specific fields such as shot_intent.
    # Only the clock and unique scene IDs are needed to locate pictures.
    result, end = {}, 0
    for row in scenes["scenes"]:
        key = row["id"]
        start, stop = (math.ceil(row[k] * movie.fps - 1e-8) for k in ("start_seconds", "end_seconds"))
        if not key.strip() or key in result or start != end or start >= stop or stop > movie.frames:
            raise ValueError("Invalid or ambiguous scene window on the export clock")
        result[key] = (start, stop)
        end = stop
    if end != movie.frames:
        raise ValueError("Scene plan does not cover this export")
    return None, result


def selection(bounds, frames, whole=False):
    start, stop = bounds
    if whole and frames is None:
        return set(range(start, stop))
    if whole or not frames:
        raise ValueError("Select --frames or explicitly request --whole-scene")
    selected = set()
    for item in frames.split(","):
        if not re.fullmatch(r"[1-9][0-9]*(?:-[1-9][0-9]*)?", item):
            raise ValueError("Use 1-based scene frames, e.g. 2,5-8")
        numbers = list(map(int, item.split("-")))
        first, last = numbers[0], numbers[-1]
        if not 1 <= first <= last <= stop - start:
            raise ValueError(f"Frame range outside scene (1 to {stop - start})")
        current = range(start + first - 1, start + last)
        if not selected.isdisjoint(current):
            raise ValueError("Overlapping or duplicate frame ranges")
        selected.update(current)
    return selected


def ranges(indices, start=0):
    result = []
    for index in sorted(indices):
        n = index - start + 1
        if not result or result[-1][1] + 1 != n:
            result.append([n, n])
        else:
            result[-1][1] = n
    return ",".join(str(a) if a == b else f"{a}-{b}" for a, b in result)


def paint(folder: Path, project, plan, film, key, design, local, positions):
    """Keep the original motion clock and shot context, without updating any production cache."""
    entry = next(s for s in film.scenes if s.id == key)
    if not isinstance(design, dict) or design.get("id") != key:
        raise ValueError("Design must name exactly the selected scene")
    allowed = plan.steps[-1].operations.get(plan.animation_tool)
    if (
        not plan.permissions.allow_code_animation
        or plan.animation_tool in plan.permissions.denied_tools
        or (allowed and not {"master", "final"}.intersection(allowed))
    ):
        raise ValueError("Scene rendering is disabled by the project")
    if film.workflow == "director":
        from lib.director.planning import compile_directed
        from lib.director.workflow import context

        params = context(project, key)
        params.pop("brief")
        scene = compile_directed(project, plan, entry, design, fps=film.fps, **params)
    else:
        scene = direct.compile_design(project, plan, entry, design)
    resolve(project, plan, [scene])
    scene["rig"]["supersample"] = film.supersample
    runtime = "threejs" if any(s["renderer"] == "threejs" for s in scene["shot_list"]) else "pixijs"
    if not browser() or not installed(runtime):
        raise ValueError("Install Chromium and run make install-animation")
    jobs = []
    for name, payload, shot, frames in shots([scene], film.fps, False, runtime_id(runtime), {}):
        wanted = [(at, focus) for at, focus in frames if round(at * film.fps) in local]
        if wanted:
            jobs.append((name, payload, shot, wanted))
    node = ["node", str(ENGINE / "render.mjs"), browser(), "frames.jsonl", "packed", runtime]

    def save(i, info, png, mask):
        (folder / f"{positions[i]:08d}.png").write_bytes(png)

    # A single sample need not contain motion. No cache keys from full shots may be reused.
    counts = paint_shots(folder, node, jobs, film.fps, True, {}, None, save)
    if counts["rendered_frames"] != len(local):
        raise ValueError("Missing scene samples")
    return counts
