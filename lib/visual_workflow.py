"""Ordered, per-scene preproduction for authored Auto films.

Each author operation consumes the preceding sealed files. Receipts cover bytes
and timing, never artistic quality. No host tasks or renderer scripts run here.
"""
from __future__ import annotations

import json
from pathlib import Path
from tempfile import NamedTemporaryFile
import time
from typing import Annotated, Literal
from uuid import uuid4

from PIL import Image, ImageChops, ImageStat
from pydantic import Field, TypeAdapter

from lib.artwork import Board, Box, _frame, _local, make_study, read_study
from lib.export_probe import probe_output
from lib.file_digest import fingerprint
from lib.production_plan import Contract, Name, Text, digest, load_plan
from schemas.artifacts import validate_artifact

PHASES = ("scenes", "direction", "sets", "layout", "staging", "motion",
          "keyframes", "inspect", "preview", "ready")
FILES = {"scenes": "scene_plan.json", "direction": "art_direction.json"}


class Direction(Contract):
    palette: list[Text] = Field(min_length=2)
    shape_language: Text
    materials: Text
    lighting: Text


class ObjectDesign(Contract):
    job: Text
    design: Text
    support: Text


class Setting(Contract):
    world: Text
    objects: dict[Name, ObjectDesign] = Field(min_length=1)


class Placement(Contract):
    box: Box
    z: int


class Layout(Contract):
    camera: Text
    clearances: Text
    placements: dict[Name, Placement]


class Cue(Contract):
    at: float = Field(ge=0)
    focus: Name
    action: Text
    cue: Text
    state: Text


class Staging(Contract):
    continuity: Text
    beats: list[Cue] = Field(min_length=3, max_length=24)


class Pose(Contract):
    box: Box
    angle: float = 0
    opacity: float = Field(default=1, ge=0, le=1)
    ease: Literal["linear", "in", "out", "smooth", "hold"]


class Track(Contract):
    pivot: Annotated[list[float], Field(min_length=2, max_length=2)]
    constraint: Text
    poses: list[Pose]


class Motion(Contract):
    tracks: dict[Name, Track] = Field(min_length=1)


class Preview(Contract):
    video: Text
    sources: list[Text] = Field(min_length=1)


PER_SCENE = {"sets": Setting, "layout": Layout, "staging": Staging, "motion": Motion,
             "keyframes": list[Text], "inspect": Text, "ready": Text}


def _require(ok, message):
    if not ok:
        raise ValueError(message)


def timeline(data, plan):
    try:
        validate_artifact("scene_plan", data)
    except Exception as exc:
        raise ValueError(f"Invalid scene_plan: {exc}") from exc
    scenes = {}
    end = 0
    for scene in data["scenes"]:
        key = TypeAdapter(Name).validate_python(scene["id"])
        _require(key == scene["id"] and key not in scenes, "Unique scene IDs required")
        _require(scene["start_seconds"] == end and scene["end_seconds"] > end,
                 f"{key}: contiguous nonempty scene windows must start at zero")
        _require(scene["description"].strip() and scene.get("shot_intent", "").strip(),
                 f"{key}: describe the visible event and shot_intent")
        scenes[key] = scene
        end = scene["end_seconds"]
    _require(not plan.duration_seconds or abs(end - plan.duration_seconds) < .001,
             "Scene windows must cover the planned duration")
    return scenes


def _same(actual, expected, label):
    _require(set(actual) == set(expected), f"{label}: expected exactly {list(expected)}")


def _canvas(plan):
    return list(map(int, (plan.resolution or "1920x1080").split("x")))


def _visible(box, canvas):
    x, y, w, h = box
    return w > 0 and h > 0 and x < canvas[0] and y < canvas[1] and x+w > 0 and y+h > 0


def _scene(key, scene, data, canvas):
    """Compile the same positions into the renderer timeline and preflight board."""
    setting = data["sets"][key]
    layout = data["layout"][key]
    staging = data["staging"][key]
    tracks = data["motion"][key]["tracks"]
    beats = staging["beats"]
    objects = {name: {**obj, **layout["placements"][name]} for name, obj in setting["objects"].items()}
    _require(tracks.keys() <= objects.keys(), f"{key}: unknown animation target")
    moves = [{} for _ in beats]
    changed = False
    for name, track in tracks.items():
        poses = track["poses"]
        _require(len(poses) == len(beats) and poses[0]["box"] == objects[name]["box"],
                 f"{key}/{name}: one pose per beat, starting at layout box")
        _require(all(0 <= n <= 1 for n in track["pivot"]), f"{key}/{name}: normalized pivot required")
        for i, pose in enumerate(poses):
            _require(min(pose["box"][2:]) > 0, f"{key}/{name}: invalid size")
            visible = pose["opacity"] > 0 and _visible(pose["box"], canvas)
            moves[i][name] = pose["box"] if visible else None
            if i and any(pose[k] != poses[i-1][k] for k in ("box", "angle", "opacity")):
                changed = True
    _require(changed, f"{key}: no motion between key poses")
    board = Board.model_validate(dict(
        canvas=canvas, inference=scene["shot_intent"], world=setting["world"],
        shape_language=data["direction"]["shape_language"], clearances=layout["clearances"],
        objects=objects, beats=[dict(b, move=m) for b, m in zip(beats, moves)]))
    return {"scene": scene, "direction": data["direction"], "board": board.model_dump(),
            "camera": layout["camera"], "continuity": staging["continuity"], "tracks": tracks}


def pose_at(scene, at):
    """Sample a compiled scene at film seconds. Angles are unwrapped degrees."""
    board = scene["board"]
    times = [b["at"] for b in board["beats"]]
    i = max(0, sum(t <= at for t in times) - 1)
    j = min(i+1, len(times)-1)
    t = max(0., (at-times[i])/(times[j]-times[i])) if j != i else 0.
    result = {}
    for name, obj in board["objects"].items():
        if name not in scene["tracks"]:
            result[name] = dict(box=obj["box"], angle=0., opacity=1., pivot=[.5, .5], z=obj["z"])
            continue
        track = scene["tracks"][name]
        a, b = track["poses"][i], track["poses"][j]
        u = {"linear": t, "in": t*t, "out": 1-(1-t)**2, "smooth": t*t*(3-2*t), "hold": 0.}[a["ease"]]

        def lerp(x, y):
            return x + u*(y-x)

        result[name] = dict(box=[lerp(x, y) for x, y in zip(a["box"], b["box"])],
                            angle=lerp(a["angle"], b["angle"]), opacity=lerp(a["opacity"], b["opacity"]),
                            z=obj["z"], pivot=track["pivot"])
    return result


def _read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def _write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False) as f:
        json.dump(data, f, indent=2, ensure_ascii=False, allow_nan=False)
    Path(f.name).replace(path)


def _binding(project, plan):
    parents = []
    for name in plan.parents("compose"):
        cp = _read(project / f"checkpoint_{name}.json")
        _require(cp["status"] == "completed", f"Finish {name} before visual production")
        parents.append(cp["review"]["packet_id"])
    return digest([_read(project / "project.json")["plan_id"], parents])


def _phase_path(phase):
    return "artifacts/" + FILES.get(phase, f"visual/{phase}.json")


def _index(project, db=None):
    from lib.execution_limits import _journal
    if db is None:
        if not (project / "execution.sqlite3").exists():
            return []
        with _journal(project, readonly=True) as reader:
            return _index(project, reader)
    row = db.execute("SELECT payload FROM events WHERE kind='visual' ORDER BY rowid DESC LIMIT 1").fetchone()
    return json.loads(row[0]) if row else []


def _load(project, plan, records, *, progress=None):
    data = {}
    prev = _binding(project, plan)
    for phase, entry in zip(PHASES, records, strict=False):
        _require(entry["phase"] == phase and prev == entry["parent"], f"Stale {phase} dependencies")
        for rel, sha in entry["files"].items():
            file = _local(project, rel)
            _require(file.is_file() and fingerprint(file) == sha, f"Changed {phase} input {rel}. Redo {phase}")
        data[phase] = _read(_local(project, _phase_path(phase)))
        prev = digest(entry)
        if progress is not None:
            progress.append(phase)
    return data, prev


def status(project, plan):
    records = _index(project)
    completed = []
    result = {"completed": completed}
    try:
        _load(project, plan, records, progress=completed)
    except (ValueError, OSError, KeyError) as exc:
        result["stale"] = str(exc)
    phase = PHASES[len(completed)] if len(completed) < len(PHASES) else "render"
    command = f"python -m lib.production visual {project.name}"
    result.update(next=phase, command=f"{command} {phase} FILE" if phase != "render" else
                  f"Render a new export, then {command} proof VIDEO")
    return result


def _media(project, rel, after):
    _require(not Path(rel).is_absolute(), "Use a project-relative media path")
    path = _local(project, rel)
    _require(path.is_file() and path.stat().st_size, f"Missing media {rel}")
    _require(path.stat().st_mtime_ns >= after, f"{rel} predates the required design or inspection")
    return path


def _thumb(image):
    return image.convert("RGB").resize((96, 54))


def _distance(a, b):
    return sum(ImageStat.Stat(ImageChops.difference(a, b)).mean) / 3


def _check_images(images, key):
    _require(all(max(ImageStat.Stat(im).stddev) > 1 for im in images),
             f"{key}: blank image")
    _require(any(_distance(images[0], im) > .15 for im in images[1:]),
             f"{key}: no visible change across poses")


def _compare(images, reference, key):
    _check_images(images, key)
    # Allow compression and fine detail changes, reject grossly mismatched frames.
    _require(all(_distance(a, b) < 28 for a, b in zip(images, reference, strict=True)),
             f"{key}: rendered frames differ substantially from the inspected design")


def _keyframes(project, paths, canvas):
    images = []
    for rel in paths:
        with Image.open(_local(project, rel)) as image:
            _require(list(image.size) == canvas and not getattr(image, "is_animated", False),
                     f"{rel}: expected one still at the planned resolution")
            images.append(_thumb(image))
    return images


def _video(path, scenes, canvas, *, exact=False):
    info = probe_output(path)
    duration = max(s["end_seconds"] for s in scenes.values())
    w, h = map(int, info["resolution"].split("x"))
    if exact:
        _require([w, h] == canvas, "Render the final at the planned resolution")
    _require(abs(info["duration_seconds"] - duration) <= .15 and abs(w/h - canvas[0]/canvas[1]) < .02,
             "Video duration or aspect differs from scenes")


def _frames(path, beats):
    return [_thumb(_frame(path, b["at"])) for b in beats]


def _moving(path, beats, images, key):
    """Look for an intermediate pose, not just a cut between two held stills."""
    for i in sorted(range(len(beats)-1), key=lambda n: -_distance(images[n], images[n+1])):
        a, b = images[i:i+2]
        distance = _distance(a, b)
        if distance <= .15:
            continue
        middle = _thumb(_frame(path, (beats[i]["at"] + beats[i+1]["at"]) / 2))
        if min(_distance(middle, a), _distance(middle, b)) > max(.15, .06*distance):
            return
    raise ValueError(f"{key}: no intermediate motion detected, adjust pose times or animate the transition")


def advance(project, phase, payload):
    """Replace one phase atomically in the index, dropping all its dependents."""
    from lib.execution_limits import _journal, _event, check_start
    from lib.checkpoint import get_next_stage
    plan = load_plan(project)
    _require(plan.visual_process, "Expected a new authored Auto project")
    checkpoint = project / "checkpoint_compose.json"
    _require(get_next_stage(project.parent, project.name) == "compose" and checkpoint.is_file() and
             _read(checkpoint)["status"] == "in_progress",
             "Start compose before visual production")
    if not plan.local_delivery:
        from lib.independent_review import StageReview
        attempt = StageReview(project, "compose").attempt
        _require(not (attempt / "submission.json").exists(), "Submitted artwork is sealed")
    check_start(project, "compose", resume=True)
    i = PHASES.index(phase)
    records = _index(project)
    if len(records) < i:
        raise ValueError(f"Complete {PHASES[len(records)]} first")
    history = records[:i]
    data, parent = _load(project, plan, history)
    canvas = _canvas(plan)
    files = {}
    generated = {}
    result = {}
    if phase == "scenes":
        roster = timeline(payload, plan)
        for name in plan.parents("compose"):
            upstream = _read(project / f"checkpoint_{name}.json")["artifacts"]
            if "scene_plan" in upstream:
                _require(payload == upstream["scene_plan"], "Use the approved upstream scene_plan unchanged")
        payload = {**payload, "metadata": {**payload.get("metadata", {}),
                   "visual_design": {k: f"artifacts/scenes/{k}.json" for k in roster}}}
    else:
        scenes = timeline(data["scenes"], plan)
        if phase in PER_SCENE:
            payload = TypeAdapter(dict[Name, PER_SCENE[phase]]).validate_python(payload, strict=True)
            _same(payload, scenes, phase)
            payload = {k: v.model_dump() if isinstance(v, Contract) else v for k, v in payload.items()}
        if phase == "direction":
            payload = Direction.model_validate(payload).model_dump()
        elif phase == "layout":
            for key, layout in payload.items():
                _same(layout["placements"], data["sets"][key]["objects"], key)
                for p in layout["placements"].values():
                    _require(min(p["box"][2:]) > 0, f"{key}: invalid placement")
        elif phase == "staging":
            for key, staging in payload.items():
                scene = scenes[key]
                last = -1
                for beat in staging["beats"]:
                    _require(scene["start_seconds"] <= beat["at"] < scene["end_seconds"]
                             and beat["at"] > last and beat["focus"] in data["sets"][key]["objects"],
                             f"{key}: increasing in-scene seconds and a declared focus required")
                    last = beat["at"]
        elif phase == "motion":
            data["motion"] = payload
            for key, scene in scenes.items():
                compiled = _scene(key, scene, data, canvas)
                block = make_study(project, compiled["board"])
                compiled["blocking"] = block["blocking"]
                generated[f"artifacts/scenes/{key}.json"] = compiled
                result[key] = {"layout": block["sheet"], "inspect": block["inspect"]}
        elif phase == "keyframes":
            for key, paths in payload.items():
                compiled = _read(_local(project, f"artifacts/scenes/{key}.json"))
                read_study(project, compiled["blocking"])
                _require(len(paths) == len(data["staging"][key]["beats"]), f"{key}: one still per beat")
                for rel in paths:
                    src = _media(project, rel, history[-1]["at"])
                    _require(rel not in files, "Use a separate still for each pose")
                    files[rel] = fingerprint(src)
                _check_images(_keyframes(project, paths, canvas), key)
        elif phase == "preview":
            payload = Preview.model_validate(payload).model_dump()
            for rel in payload["sources"]:
                files[rel] = fingerprint(_media(project, rel, 0))
            path = _media(project, payload["video"], history[-1]["at"])
            files[payload["video"]] = fingerprint(path)
            _video(path, scenes, canvas)
            for key in scenes:
                images = _frames(path, data["staging"][key]["beats"])
                _compare(images, _keyframes(project, data["keyframes"][key], canvas), key)
                _moving(path, data["staging"][key]["beats"], images, key)
    generated[_phase_path(phase)] = payload
    with _journal(project) as db:
        _require(_index(project, db) == records, "Concurrent visual revision, reload status")
        for rel, value in generated.items():
            path = _local(project, rel)
            _write(path, value)
            files[rel] = fingerprint(path)
        history.append({"phase": phase, "parent": parent, "files": files,
                        "at": time.time_ns(), "revision": uuid4().hex})
        _event(db, history[-1]["revision"], "visual", history)
    return {**status(project, plan), "saved": _phase_path(phase), **({"boards": result} if result else {})}


def require_render(project, plan, *, preview=False):
    records = _index(project)
    n = PHASES.index("preview") if preview else len(PHASES)
    if len(records) < n:
        raise ValueError(f"Finish visual phase {PHASES[len(records)]} before rendering")
    data, token = _load(project, plan, records[:n])
    return data, token, records[n-1]["at"]


def _boards(project, data):
    for scene in data["scenes"]["scenes"]:
        key = scene["id"]
        compiled = _read(_local(project, f"artifacts/scenes/{key}.json"))
        read_study(project, compiled["blocking"])
        yield key, compiled["board"]


def _final(project, plan, video, data, after):
    path = _media(project, video, after)
    _require(path != _local(project, data["preview"]["video"]), "Use a separate final export")
    canvas = _canvas(plan)
    _video(path, timeline(data["scenes"], plan), canvas, exact=True)
    return path


def capture(project, video):
    """Decode each scene from one fresh export. No author-supplied replacement board."""
    plan = load_plan(project)
    _require(plan.visual_process, "Expected an authored Auto visual workflow")
    data, token, after = require_render(project, plan)
    path = _final(project, plan, video, data, after)
    media = fingerprint(path)
    results = {}
    for key, board in _boards(project, data):
        proof = make_study(project, board, video, workflow=token, media_hash=media)
        with_images = []
        for frame_path in proof["frames"]:
            with Image.open(frame_path) as frame:
                with_images.append(_thumb(frame))
        _compare(with_images, _keyframes(project, data["keyframes"][key], _canvas(plan)), key)
        _moving(path, board["beats"], with_images, key)
        results[key] = proof
    _require(fingerprint(path) == media, "Export changed during capture")
    from lib.execution_limits import _journal, _event
    proofs = {k: row["proof"] for k, row in results.items()}
    with _journal(project) as db:
        _require(digest(_index(project, db)[-1]) == token, "Visual design changed during capture")
        _event(db, digest([token, media, proofs]), "film_proof", proofs)
    return results


def verify_film(project, plan, outputs, studies):
    from lib.artwork import Study, verify_one
    data, token, after = require_render(project, plan)
    boards = dict(_boards(project, data))
    times = {}
    for output in outputs.values():
        path = output["path"]
        rows = studies[path]
        _require(isinstance(rows, dict), "Expected artwork keyed by scene ID")
        _same(rows, boards, "artwork")
        _require(abs(output["duration"] - data["scenes"]["scenes"][-1]["end_seconds"]) <= .15,
                 "Export must cover the whole planned film")
        _require(_local(project, path).stat().st_mtime_ns >= after and
                 _local(project, path) != _local(project, data["preview"]["video"]),
                 "Final export must follow preview inspection")
        times[path] = []
        for key, board in boards.items():
            study = Study.model_validate(rows[key])
            record = verify_one(project, output, study)
            _require(record.get("workflow") == token and record["board"] == board,
                     f"{key}: proof does not match the inspected scene")
            # The capture event binds these checked file hashes to the motion check.
            # Reopening checkpoints never needs to decode every image again.
            times[path].extend(b["at"] for b in board["beats"])
        from lib.execution_limits import _journal
        identity = digest([token, output["sha256"], {k: row["proof"] for k, row in rows.items()}])
        with _journal(project, readonly=True) as db:
            _require(db.execute("SELECT 1 FROM events WHERE id=? AND kind='film_proof'", (identity,)).fetchone(),
                     "Capture all scenes together with visual proof")
    return times
