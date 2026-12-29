"""Disposable native scene studies. They never supply a render or review receipt."""

import math
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic

from PIL import Image

from lib.animation_media import resolve
from lib.animation_render import _paint
from lib.artwork import _local
from lib.execution_limits import reserve, settle
from lib.visual_workflow import _read, _write

from .analysis import grid
from .workflow import compile_scene


def _times(entry, fps, at):
    if at is None:
        last = round(entry.duration * fps) - 1
        return [i / fps for i in (0, last // 2, last)]
    if not 1 <= len(at) <= 12 or any(not math.isfinite(t) or not 0 <= t < entry.duration for t in at):
        raise ValueError("Choose 1–12 scene-local times inside the planned duration")
    return sorted(set(at))


def _sample_beats(scene, times):
    # Motion and shot times have already been solved. Only change the still
    # sampling schedule, retaining the focus active at each requested time.
    beats = scene["board"]["beats"]
    samples = []
    for t in times:
        active = next((b for b in reversed(beats) if b["at"] <= t), beats[0])
        samples.append(dict(at=t, focus=active["focus"]))
    scene["board"] = dict(scene["board"], beats=samples)
    return samples


def _sheet(folder, samples):
    tiles, frames = [], []
    for i, beat in enumerate(samples):
        with Image.open(folder / f"{i}.png") as img:
            if len(samples) > 1:
                img.thumbnail((640, 360))
            tiles.append((img.copy(), f"{beat['at']:.3f}s   {beat['focus']}"))
        stats = _read(folder / f"{i}.json")
        frames.append(
            dict(
                at=beat["at"],
                focus=beat["focus"],
                visible_fraction=stats["fraction"],
                visible_pixels=stats["visible"],
                bounds=(stats.get("native3d") or {}).get("bounds"),
            )
        )
    sheet = tiles[0][0] if len(tiles) == 1 else grid(tiles, size=(640, 360))
    sheet.save(folder / "sheet.png")
    return frames


def render_preview(project, plan, film, entry, design, *, at, clip, checked_scene=None):
    mode = "preview" if clip else "stills"
    allowed = plan.steps[-1].operations.get(plan.animation_tool)
    if allowed and mode not in allowed:
        raise ValueError(f"Project does not permit {mode} for {plan.animation_tool}")
    if not clip and "style_frame_render" in plan.permissions.denied_tools:
        raise ValueError("Director tool disabled by project permissions: style_frame_render")
    times = [] if clip else _times(entry, film.fps, at)
    dest = f"artifacts/previews/{entry.id}"
    name = "movie.mp4" if clip else "sheet.png"
    ticket = reserve(project, "compose", label=f"director:preview:{entry.id}:{mode}")
    try:
        start = monotonic()
        scene = checked_scene or compile_scene(project, plan, entry, design)
        resolve(project, plan, [scene])
        compiled = monotonic()
        engines = [shot["renderer"] for shot in scene["shot_list"]]
        runtime = "threejs" if "threejs" in engines else "pixijs"
        with TemporaryDirectory(dir=project) as tmp:
            folder = Path(tmp)
            if not clip:
                samples = scene["board"]["beats"] if checked_scene else _sample_beats(scene, times)
            result = _paint(
                folder,
                [scene],
                film.fps,
                mode,
                None,
                runtime=runtime,
                project=project,
                supersample=film.supersample if checked_scene else 1,
            )
            details = (
                {"motion_notes": result["motion_check"]["notes"]}
                if clip
                else {"frames": _sheet(folder, samples)}
            )
            report = dict(
                scene=entry.id,
                draft=True,
                shot_renderers=engines,
                path=f"{dest}/{name}",
                cache=result["cache"],
                compile_seconds=round(compiled - start, 3),
                render_seconds=round(monotonic() - compiled, 3),
                **details,
            )
            output = _local(project, report["path"])
            if output != project.resolve() / report["path"]:
                raise ValueError("Use a project preview directory without symlinks")
            output.parent.mkdir(parents=True, exist_ok=True)
            (folder / name).replace(output)
            _write(output.with_suffix(".json"), report)
            return report
    finally:
        settle(project, ticket, cost=0, tokens=0)
