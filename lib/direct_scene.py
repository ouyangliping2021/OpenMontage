"""One local clock, one editable design and one independently renderable Direct scene."""

from __future__ import annotations

import subprocess
from functools import lru_cache
from pathlib import Path

from pydantic import TypeAdapter

from lib.animation_media import media_files, resolve
from lib.animation_render import _paint
from lib.animation_scene import compile_scene, resolve_cues
from lib.preproduction import DRAFTS, assemble, check_design, contract
from lib.visual_workflow import _canvas, _write


def single_design(data):
    """Convert a one-scene Python study to the on-disk format. Never accept a compiled timeline."""
    if not isinstance(data, dict):
        raise ValueError("Expected one scene design object")
    if "id" in data:
        if set(data) - DRAFTS - {"id"} or not (DRAFTS - {"blocking"}) <= data.keys():
            raise ValueError(f"Expected id and scene fields {sorted(DRAFTS)} (blocking optional)")
        return {"blocking": {}, **data}
    if set(data) - DRAFTS - {"plan", "scenes"}:
        raise ValueError("Only editable design inputs are allowed")
    if not isinstance(data.get("events"), dict):
        raise ValueError("Expected scene id and events")
    keys = list(data["events"])
    if len(keys) != 1:
        raise ValueError("Submit exactly one scene per design")
    key = keys[0]
    design = {"id": key, "direction": data["direction"]}
    for part in DRAFTS - {"direction", "blocking"}:
        if list(data[part]) != keys:
            raise ValueError(f"{part} must contain only {key}")
        design[part] = data[part][key]
    design["blocking"] = data.get("blocking", {}).get(key, {})
    return design


@lru_cache(maxsize=8)
def _adapter(name):
    return TypeAdapter(contract(name))


def compile_design(project, plan, entry, design, *, captions=()):
    key = entry.id
    design = single_design(design)
    if design["id"] != key:
        raise ValueError(f"Expected scene {key}")
    window = dict(
        id=key,
        type="animation",
        description=entry.script,
        shot_intent=entry.shot,
        start_seconds=0,
        end_seconds=entry.duration,
    )
    data = {}
    for part in ("direction", "events", "sets", "art", "layout", "staging", "choreography", "blocking"):
        value = design[part] if part == "direction" else {key: design[part]}
        if part == "staging":
            value = resolve_cues(value, data["events"], [{"sections": entry.sections}])
        adapter = _adapter(part)
        data[part] = adapter.dump_python(adapter.validate_python(value, strict=True))
        if part in {"direction", "sets", "art", "layout", "staging"}:
            check_design(part, data, {key: window})
    staging = data["staging"][key]
    if staging["carry"]:
        raise ValueError("Keep continuous motion inside one design. Use shots for camera changes.")
    beats = staging["beats"]
    if any(b["at"] > entry.duration for b in beats) or any(
        b["at"] <= a["at"] for a, b in zip(beats, beats[1:])
    ):
        raise ValueError("Use increasing scene-local beat times inside the planned duration")
    if data["layout"][key]["placements"].keys() != data["art"][key]["nodes"].keys():
        raise ValueError("Place every scene object exactly once")
    events = data["events"][key]["steps"]
    if {s["id"] for s in events} != data["choreography"][key].keys():
        raise ValueError("Give each event one choreography entry")
    data["motion"] = assemble(data)
    for name in captions:
        data["motion"][key]["nodes"][name]["screen"] = True
    scene = compile_scene(key, window, data, _canvas(plan), None, renderer=entry.renderer)
    scene["media"] = media_files(project, plan, scene)
    return scene


def render_clip(folder: Path, project, plan, film, scene):
    """Render once at delivery quality. Inspect decoded pixels from the same clip used at the cut."""
    cues = resolve(project, plan, [scene])
    renderers = [shot["renderer"] for shot in scene["shot_list"]]
    result = _paint(
        folder,
        [scene],
        film.fps,
        "master",
        None,
        runtime="threejs" if "threejs" in renderers else "pixijs",
        supersample=film.supersample,
        profile=film.profile,
    )
    clip = folder / film.movie
    beats = scene["board"]["beats"]
    count = round(scene["scene"]["end_seconds"] * film.fps)
    frames = sorted({0, count - 1, *(min(count - 1, round(b["at"] * film.fps)) for b in beats)})
    select = "+".join(f"eq(n\\,{n})" for n in frames)
    w, h = scene["board"]["canvas"]
    scale = min(320 / w, 220 / h)
    size = f"{max(2, round(w * scale))}:{max(2, round(h * scale))}"
    vf = f"select={select},scale={size},tile={min(4, len(frames))}x{(len(frames) + 3) // 4}:padding=2"
    subprocess.run(
        [
            "ffmpeg",
            "-nostdin",
            "-v",
            "error",
            "-i",
            str(clip),
            "-vf",
            vf,
            "-frames:v",
            "1",
            "-threads",
            "1",
            str(folder / "sheet.png"),
        ],
        check=True,
        timeout=120,
    )
    _write(
        folder / "timing.json",
        dict(
            shots=scene["shot_list"],
            timing=scene["timing"],
            models=scene.get("model_inventory", {}),
            beats=beats,
            sheet_frames=frames,
        ),
    )
    return dict(
        shot_renderers=renderers,
        media=scene["media"],
        cues=cues,
        motion=result["motion_check"],
        times=[b["at"] for b in beats],
    )
