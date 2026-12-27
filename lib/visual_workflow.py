"""Ordered, per-scene preproduction for authored Auto films.

Each author operation consumes the preceding sealed files. Receipts cover bytes
and timing, never artistic quality. No host tasks or renderer scripts run here.
"""
from __future__ import annotations

from contextlib import ExitStack
import json
from pathlib import Path
from tempfile import NamedTemporaryFile, TemporaryDirectory
import time
from typing import Annotated, Literal
from uuid import uuid4

from PIL import Image, ImageChops, ImageStat
from pydantic import Field, TypeAdapter

from lib.artwork import Board, Box, _frame, _local, make_study, read_study
from lib.visual_actions import Action, check_pixels, frame_clock, pose_at as pose_at, validate_actions
from lib.export_probe import probe_output
from lib.file_digest import fingerprint
from lib.production_plan import Contract, Name, Text, digest, load_plan
from schemas.artifacts import validate_artifact

LEGACY_PHASES = ("scenes", "direction", "sets", "layout", "staging", "motion",
          "keyframes", "inspect", "preview", "ready")
PHASES = (*LEGACY_PHASES[:-2], "sources", "preview", "ready")


def phases(plan):
    if plan.direct:
        from lib.direct import STEPS
        return STEPS
    if plan.staged:
        from lib.preproduction import PHASES as staged_order
        if plan.version == "1.6":
            return tuple(p for p in staged_order if p not in {"choreography", "choreography_review"})
        return staged_order
    if plan.animation_tool:
        return (*PHASES[:2], "events", *PHASES[2:])
    return PHASES if plan.directed else LEGACY_PHASES


FILES = {"scenes": "scene_plan.json", "direction": "art_direction.json",
         "direction_review": "03_direction/review.json", "art": "04_art_design/design.json",
         "art_review": "04_art_design/review.json", "blocking": "05_layout_staging/blocking.json",
         "choreography": "05_layout_staging/choreography.json",
         "choreography_review": "05_layout_staging/choreography_review.json",
         "storyboard_review": "05_layout_staging/review.json"}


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
    subjects: list[Name] = Field(default_factory=list)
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
    carry: list[Name] = Field(default_factory=list)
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
    actions: list[Action] = Field(default_factory=list)
    tracks: dict[Name, Track] = Field(min_length=1)


class Sources(Contract):
    entry: Text
    sources: list[Text] = Field(min_length=1)


class Preview(Contract):
    master: bool = False
    video: Text
    sources: list[Text] = Field(default_factory=list)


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


def _read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def _write(path, data, *, script=False):
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False) as f:
        if script:
            f.write(data)
        else:
            json.dump(data, f, indent=2, ensure_ascii=False, allow_nan=False)
    Path(f.name).replace(path)


def director_task(project, plan):
    from lib.reference import handoff
    stage = plan.visual_stage
    step = next(s for s in plan.steps if s.name == stage)
    if plan.direct:
        return {"guide": "docs/direct.md", "steps": list(phases(plan)), **handoff(project, plan, step)}
    return {
        **handoff(project, plan, step),
        "project": project.name, "stage": stage, "goal": step.goal,
        "plan": _read(project / "project.json")["plan_id"],
        "brief": plan.brief(), "success_test": plan.success_test, "runtime": plan.runtime,
        "canvas": _canvas(plan), "guide": "docs/animation-controls.md" if plan.animation_tool else "docs/visual-workflow.md",
        "inputs": [{"checkpoint": f"checkpoint_{name}.json", "packet": _read(
            project / f"checkpoint_{name}.json")["review"]["packet_id"]} for name in plan.parents(stage)],
        "steps": list(phases(plan)), "submit": f"python -m lib.production visual {project.name} PHASE FILE",
        "instructions": ([
            "Design a visible process and its reaction before drawing. Bind steps to world objects, not camera motion.",
            f"Use python -m lib.production {plan.runtime} ID stills, bind, preview or master, then final as documented.",
        ] if plan.animation_tool else []) + ([
            "Use a shared depth_range for staging in depth. Plan the route, relative motion, contact and camera "
            "for every event in choreography. Review plan.json before submitting any blocking landmarks.",
        ] if plan.staged and plan.version == "1.7" else []) + [
            "Read approved inputs and measured timing. Save each phase immediately. No full timeline before inspect.",
            "Stage a cause, turning point and visible result in every scene. State what changes without labels.",
            "Design original silhouettes, environment, depth, contact surfaces, camera and focus handoffs.",
            "Plan primary movement and visible landmarks. Draw beat stills from compiled poses. Inspect and repair.",
            "Drive animation from the generated timeline. Register entry and dependencies before preview.",
            "Watch the preview muted. Check subject motion, contact and continuity before ready. Export only in compose.",
        ],
        **({"preproduction": {
            "rule": "Author one phase at a time. Read current artifacts and inspect the sheets before each review. "
                    "Do not generate approvals from drafts. Revise the earliest affected phase on failure.",
            "history": "artifacts/workflow.json", "schema": f"python -m lib.production {plan.runtime}-schema PHASE",
        }} if plan.staged else {}),
        "outputs": step.outputs,
    }


def start_director(project, plan):
    _write(_local(project, "artifacts/director.json"), director_task(project, plan))


def _binding(project, plan):
    parents = []
    for name in plan.parents(plan.visual_stage):
        cp = _read(project / f"checkpoint_{name}.json")
        _require(cp["status"] == "completed", f"Finish {name} before visual production")
        parents.append(cp["review"]["packet_id"])
    if plan.directed:
        task = director_task(project, plan)
        _require(_read(_local(project, "artifacts/director.json")) == task,
                 f"Director task changed. Run python -m lib.production start {project.name}")
        return digest(task)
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


def _generated_files(entry):
    if "generated" in entry:
        return entry["generated"]
    # Older journals mixed compiled files with inputs and renders under "files".
    phase = entry["phase"]
    paths = []
    for rel in entry["files"]:
        if rel == _phase_path(phase):
            paths.append(rel)
        elif phase == "motion" and Path(rel).parent == Path("artifacts/scenes") and rel.endswith(".json"):
            paths.append(rel)
        elif phase == "inspect" and rel in {"artifacts/visual/timeline.json", "artifacts/visual/timeline.js"}:
            paths.append(rel)
    return paths


def _publish(project, staged, entries, undo):
    """Publish prepared files with reversible renames until the SQLite commit succeeds."""
    def move(source, dest):
        dest.parent.mkdir(parents=True, exist_ok=True)
        _require(not dest.exists(), f"Artifact already exists: {dest}")
        source.replace(dest)
        undo.callback(dest.replace, source)

    for entry in entries:
        for rel in _generated_files(entry):
            path = _local(project, rel)
            if path.is_file():
                prefix = "" if fingerprint(path) == entry["files"][rel] else "modified/"
                move(path, _local(project, f"artifacts/history/{entry['revision']}/{prefix}{rel}"))
    for source in sorted((staged / "artifacts").rglob("*")):
        if source.is_file():
            rel = source.relative_to(staged)
            dest = _local(project, rel)
            if dest.is_file():
                move(dest, staged / "backup" / rel)
            move(source, dest)


def _record_history(project, staged, history, replaced, plan):
    from datetime import datetime, timezone
    entry = history[-1]
    entry["submitted_utc"] = datetime.fromtimestamp(entry["at"] / 1e9, timezone.utc).isoformat()
    entry["supersedes"] = [r["revision"] for r in replaced]
    receipt = f"artifacts/history/{entry['revision']}/receipt.json"
    _write(staged / receipt, entry)
    _write(staged / "artifacts/workflow.json", _manifest(project, plan, history))


def _manifest(project, plan, history):
    chain = [dict(r, digest=digest(r)) for r in history]
    order = list(phases(plan))
    return {
        "project": project.name, "plan": _read(project / "project.json")["plan_id"],
        "order": order, "active": chain,
        "next": order[len(history)] if len(history) < len(order) else "render",
    }


def _production_files(project):
    """Include adjacent HyperFrames modules even if omitted from the host handoff."""
    import os
    folder = _local(project, "composition")
    for root, dirs, files in os.walk(folder):
        dirs[:] = [d for d in dirs if d not in {"node_modules", ".git", ".cache", "renders"}]
        for name in files:
            path = Path(root) / name
            if path.suffix.lower() in {".html", ".js", ".ts", ".mjs", ".tsx", ".jsx", ".css", ".svg", ".json"}:
                yield path.relative_to(project.resolve()).as_posix()


def _check_early_work(project):
    """First production only. A revision must be able to retain superseded exports."""
    from lib.execution_limits import _journal
    with _journal(project) as db:
        if db.execute("SELECT 1 FROM events WHERE kind='visual_inspected' LIMIT 1").fetchone():
            return
    if (project / "composition/index.html").exists():
        raise ValueError("Production composition exists before inspect. Keep still studies outside composition/")
    for folder in (project, project / "renders"):
        for path in folder.glob("*"):
            if path.suffix.lower() in {".mp4", ".mov", ".webm", ".mkv"} and path.is_file():
                try:
                    probe_output(path)
                except ValueError:
                    continue
                raise ValueError(f"{path.name} exists before inspect. Keep input media in assets/")


def _load(project, plan, records, *, progress=None, revising=False):
    data = {}
    prev = _binding(project, plan)
    for phase, entry in zip(phases(plan), records, strict=False):
        _require(entry["phase"] == phase and prev == entry["parent"], f"Stale {phase} dependencies")
        if "generated" in entry:
            receipt = _local(project, f"artifacts/history/{entry['revision']}/receipt.json")
            _require(receipt.is_file() and _read(receipt) == entry, f"Changed {phase} receipt. Redo {phase}")
            if entry is records[-1] and not revising:
                active = records if progress is not None else _index(project)
                manifest = _local(project, "artifacts/workflow.json")
                _require(active[:len(records)] == records and manifest.is_file() and
                         _read(manifest) == _manifest(project, plan, active),
                         f"Changed workflow.json. Resubmit {phase} to rebuild it")
        if phase == "sources":
            _require(set(_production_files(project)) <= entry["files"].keys(),
                     "New composition source. Redo sources")
        for rel, sha in entry["files"].items():
            file = _local(project, rel)
            _require(file.is_file() and fingerprint(file) == sha, f"Changed {phase} input {rel}. Redo {phase}")
        data[phase] = _read(_local(project, _phase_path(phase)))
        prev = digest(entry)
        if progress is not None:
            progress.append(phase)
    return data, prev


# Keep stage coaching outside the hashed director packet so new guidance does
# not invalidate approved scripts, direction or prior artwork.
ANIMATION_GUIDANCE = {
    "direction": "Stage the spatial questions before drawing. Plan a wide establishing view, a low view "
                 "for scale, a high view for alignment and a level insert held across contact. Only cut when "
                 "the audience needs different evidence. Preserve direction and the same world across cuts.",
    "events": "Use emphasis (establish, approach, align, contact, absorb, settle, detail, follow) to motivate "
              "each shot. Start contact before the impact. Show the driver, process, contact and response without captions. For physical motion "
              "declare step.intent (coast, accelerate, separate, steer, brake, touchdown). Use during "
              "for simultaneous responses and after for delayed consequences.",
    "sets": "Identify the underside and upper surfaces to model later for spatial subjects and structures. "
            "Separate moving mechanisms, contact surfaces and secondary effects into named objects.",
    "staging": "Reserve distinct beats for release, course change, braking, contact and settling as needed. "
               "Leave at least four frame intervals for each physical beat.",
    "motion": "Model the subject and interacting set with depth and rect, sphere or cylinder solids for high and low views. "
              "Omit shots for event-driven camera coverage or supply motivated cuts with pitch and distance. "
              "Use velocity, gravity and acceleration or end_velocity for physical motion. Attach supports "
              "and drive secondary art with response. Keep interacting subjects together with shots.keep "
              "and check backdrop edges with cover. See docs/animation-controls.md and examples/pixijs/studies.py.",
    "ready": "Review motion_review in artifacts/scenes/<scene>.json. Watch muted with captions covered. "
             "Identify the cause, change of speed, contact and reaction. Rework any unexplained slide or jump.",
}


def _review_camera_sequence(boards):
    """Call out repeated angles spanning short scenes without forcing an arbitrary cut."""
    start = first_scene = pitch = None
    warned = False
    for key, board in boards.items():
        for shot in board["shot_list"]:
            angle = shot["views"][1]["pitch"] if "views" in shot else shot["pitch"]
            if pitch is None or abs(angle - pitch) >= 5:
                start, first_scene, pitch = shot["at"], key, angle
                warned = False
            end = shot["at"] + shot["duration"]
            if not warned and end - start >= 10:
                span = key if first_scene == key else f"across {first_scene} and {key}"
                board["inspect"].append(
                    f"{start:g}–{end:g}s {span} stays near {pitch:g}° pitch. "
                    "Check whether scale or alignment needs a different angle. Give the set and subject "
                    "depth for a spatial view, or use a detail shot for flat art."
                )
                warned = True


def status(project, plan):
    if plan.direct:
        from lib.direct import status as scene_status
        return scene_status(project, plan)
    records = _index(project)
    completed = []
    order = phases(plan)
    result = {"completed": completed, "stage": plan.visual_stage}
    if plan.directed:
        result["director"] = "artifacts/director.json"
        if not records and not (project / "artifacts/director.json").exists():
            return {**result, "next": "scenes", "command": f"python -m lib.production start {project.name}"}
    try:
        data, _ = _load(project, plan, records, progress=completed)
    except (ValueError, OSError, KeyError) as exc:
        result["stale"] = str(exc)
    phase = order[len(completed)] if len(completed) < len(order) else "render"
    command = f"python -m lib.production visual {project.name}"
    result.update(next=phase, command=f"{command} {phase} FILE" if phase != "render" else
                  f"Render a new export, then {command} proof VIDEO")
    if plan.animation_tool and phase in ANIMATION_GUIDANCE:
        result["guidance"] = ANIMATION_GUIDANCE[phase]
    if plan.staged:
        if plan.version == "1.7" and completed:
            result["revise"] = f"{command} PHASE PATCH_FILE --patch"
        from lib.preproduction import DRAFTS, GUIDE, REVIEWS, review_request
        result["history"] = "artifacts/workflow.json"
        if phase in GUIDE:
            result["guidance"] = GUIDE[phase]
        if phase in REVIEWS or phase in DRAFTS:
            result["schema"] = f"python -m lib.production {plan.runtime}-schema {phase}"
        if plan.version == "1.6" and phase == "blocking":
            result["schema"] = f"python -m lib.production {plan.runtime}-schema legacy-blocking"
            result["guidance"] = "Submit moves and actions for the approved staging."
        if phase in REVIEWS:
            result["review"] = review_request(phase, records[len(completed)-1])
            result["guidance"] = ("Inspect the listed files and record a distinct observation per evidence key "
                                  "and a decision for each scene. Only set accepted=true after checking the evidence. "
                                  "Resubmit the affected design if it fails.")
        if phase=="storyboard_review" and plan.version=="1.7":
            result["guidance"] += (" Watch animatic.mp4 at speed. Compare timing.json with contact, peak and recovery. "
                                   "Cite the weakest film time and whether the view shows both cause and response. "
                                   "Revise choreography or layout before motion.")
        if phase == "motion":
            result["command"] = f"{command} motion"
    if plan.animation_tool and phase in {"keyframes", "sources", "preview", "render"}:
        mode = {"keyframes": "stills", "sources": "bind", "preview": "preview", "render": "final"}[phase]
        result.update(command=f"python -m lib.production {plan.runtime} {project.name} {mode}")
    if phase == "render" and plan.directed:
        if plan.visual_stage != "compose" and _read(project / f"checkpoint_{plan.visual_stage}.json")["status"] != "completed":
            result.update(next="submit", command=f"Submit {plan.visual_stage} before compose")
        elif data["preview"]["master"]:
            result.update(command=f"{command} proof {data['preview']['video']}")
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


def _check_images(images, key, *, verified=False):
    _require(all(max(ImageStat.Stat(im).stddev) > 1 for im in images),
             f"{key}: blank image")
    _require(verified or any(_distance(images[0], im) > .15 for im in images[1:]),
             f"{key}: no visible change across poses")


def _compare(images, reference, key, *, verified=False):
    _check_images(images, key, verified=verified)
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


def _moving(path, beats, images, key, samples=None):
    """Look for an intermediate pose, not just a cut between two held stills."""
    for i in sorted(range(len(beats)-1), key=lambda n: -_distance(images[n], images[n+1])):
        a, b = images[i:i+2]
        distance = _distance(a, b)
        if distance <= .15:
            continue
        at = (beats[i]["at"] + beats[i+1]["at"]) / 2
        middle = samples[at] if samples and at in samples else _thumb(_frame(path, at))
        if min(_distance(middle, a), _distance(middle, b)) > max(.15, .06*distance):
            return
    raise ValueError(f"{key}: no intermediate motion detected, adjust pose times or animate the transition")


def _check_action_video(project, key, path, clock, stills=None):
    from functools import lru_cache
    scene = _read(_local(project, f"artifacts/scenes/{key}.json"))
    thumbs = {}

    @lru_cache(3)
    def read(at):
        if stills and at in stills:
            with Image.open(stills[at]) as image:
                return image.convert("RGB")
        frame = _frame(path, at)
        thumbs[at] = _thumb(frame)
        return frame

    check_pixels(scene, read, clock=clock)
    return thumbs


def advance(project, phase, payload, *, patch=False):
    from lib.preproduction import REVIEWS
    if patch or phase in REVIEWS:
        from lib.animation_revision import revise
        records = _index(project)
        if patch or (records and records[-1].get("baseline") and
                     phases(load_plan(project))[len(records):len(records)+1] == (phase,)):
            return revise(project, phase, payload, patch=patch)
    return _advance(project, phase, payload)


def _advance(project, phase, payload, *, source=None, expected=None, original=None):
    """Replace one phase atomically in the index, dropping all its dependents."""
    from lib.execution_limits import _journal, _event, check_start
    from lib.checkpoint import get_next_stage
    plan = load_plan(project)
    _require(not plan.direct, "Use python -m lib.production direct ID for scene production")
    _require(plan.visual_process, "Expected a new authored Auto project")
    stage = plan.visual_stage
    checkpoint = project / f"checkpoint_{stage}.json"
    _require(get_next_stage(project.parent, project.name) == stage and checkpoint.is_file() and
             _read(checkpoint)["status"] == "in_progress",
             f"Start {stage} before visual production")
    if next(s for s in plan.manifest()["stages"] if s["name"] == stage)["review"] != "local":
        from lib.independent_review import StageReview
        attempt = StageReview(project, stage).attempt
        _require(not (attempt / "submission.json").exists(), "Submitted artwork is sealed")
    check_start(project, stage, resume=True)
    order = phases(plan)
    i = order.index(phase)
    records = _index(project)
    if expected:
        _require(records and records[-1]["revision"] == expected, "Concurrent visual revision, reload status")
    if len(records) < i:
        raise ValueError(f"Complete {order[len(records)]} first")
    history = records[:i]
    data, parent = _load(project, plan, history, revising=i < len(records))
    if plan.directed and i <= order.index("inspect"):
        _check_early_work(project)
    canvas = _canvas(plan)
    files = {}
    generated = {}
    result = {}
    scene_inputs = {}
    incremental = plan.staged and plan.version == "1.7"
    if plan.staged:
        from lib import preproduction as design
    if incremental:
        from lib import animation_revision as revision
        compiler = revision.compiler_id(plan.runtime)
    if phase == "scenes":
        roster = timeline(payload, plan)
        for name in plan.parents(plan.visual_stage):
            upstream = _read(project / f"checkpoint_{name}.json")["artifacts"]
            if "scene_plan" in upstream:
                _require(payload == upstream["scene_plan"], "Use the approved upstream scene_plan unchanged")
        payload = {**payload, "metadata": {**payload.get("metadata", {}),
                   "visual_design": {k: f"artifacts/scenes/{k}.json" for k in roster}}}
    else:
        scenes = timeline(data["scenes"], plan)
        contracts = PER_SCENE
        if plan.animation_tool:
            from lib.animation_scene import Animation, EventDesign, compile_scene, framing_notes
            contracts = {**PER_SCENE, "events": EventDesign, "motion": Animation}
            if plan.staged:
                contracts = {k: v for k, v in PER_SCENE.items() if k in {"keyframes", "inspect", "ready"}}
                if phase in design.REVIEWS:
                    if source:
                        payload = revision.complete_review(project, phase, history[-1], payload, original)
                    payload = design.review(phase, payload, history[-1])
            if phase == "staging":
                from lib.animation_scene import resolve_cues
                scripts = []
                for parent_stage in plan.parents(plan.visual_stage):
                    upstream = _read(project / f"checkpoint_{parent_stage}.json")["artifacts"]
                    scripts.extend(upstream[k] for k in ("script","narration_script") if k in upstream)
                payload = resolve_cues(payload, data["events"], scripts)
        if plan.staged and phase in design.DRAFTS:
            if phase != "direction":
                _require(isinstance(payload, dict), "Expected a scene map")
                _same(payload, scenes, phase)
            schema = "legacy-blocking" if phase == "blocking" and plan.version == "1.6" else phase
            adapter = TypeAdapter(design.contract(schema))
            payload = adapter.dump_python(adapter.validate_python(payload, strict=True))
            # Validate defaults as well: replaying stored numeric defaults (0 vs
            # 0.0) must not change the review signatures or invalidate cached shots.
            if incremental:
                payload = adapter.dump_python(adapter.validate_python(payload, strict=True))
            data[phase] = payload
        if phase in contracts:
            payload = TypeAdapter(dict[Name, contracts[phase]]).validate_python(payload, strict=True)
            _same(payload, scenes, phase)
            payload = {k: v.model_dump() if isinstance(v, Contract) else v for k, v in payload.items()}
        if phase == "events":
            for name, event in payload.items():
                bounds = scenes[name]
                _require(all(bounds["start_seconds"] <= t < bounds["end_seconds"]
                             for t in event["cues"].values()), f"{name}: event cue outside scene")
        elif phase == "direction" and not plan.staged:
            payload = Direction.model_validate(payload).model_dump()
        elif phase == "sets" and plan.directed:
            for key, setting in payload.items():
                _require(setting["subjects"] and set(setting["subjects"]) <= setting["objects"].keys(),
                         f"{key}: declare the story subjects, excluding captions and decoration")
        elif phase == "art" and plan.staged:
            from lib.animation_media import media_files

            for key, art in payload.items():
                if any(n.get("model3d") for n in art["nodes"].values()):
                    rig = {"nodes": art["nodes"], "style": {}}
                    scene = {"rig": rig, "events": {}}
                    files.update(media_files(project, plan, scene))
                    generated[f"artifacts/04_art_design/{key}/models.json"] = scene["model_inventory"]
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
        elif phase == "motion" and plan.staged:
            _require(payload is None, "Motion is locked. Revise direction, art, layout or blocking first")
            payload = design.assemble(data)
            for key in scenes:
                compiled = _read(_local(project, f"artifacts/05_layout_staging/{key}/scene.json"))
                generated[f"artifacts/scenes/{key}.json"] = compiled
                payload[key]["shots"] = [
                    {k: v for k, v in shot.items() if k not in {"at", "until"}}
                    for shot in compiled["rig"]["shots"]
                ]
                result[key] = {"motion_review": compiled["motion_review"], "shot_list": compiled["shot_list"]}
        elif phase in {"motion", "blocking"}:
            data["motion"] = design.assemble(data) if plan.staged else payload
            previous = None
            for key, scene in scenes.items():
                if plan.animation_tool:
                    if incremental:
                        identity = revision.scene_input(data, key, compiler, previous)
                        scene_inputs[key] = identity
                        if original and (cached := revision.reuse_scene(project, original, key, identity)):
                            artifacts, previous, result[key] = cached
                            previous["direction"] = data["direction"]
                            files.update(previous.get("media",{}))
                            generated.update(artifacts)
                            continue
                    inputs = data
                    if "choreography" in data:
                        routes = data["choreography"][key]
                        event = data["events"][key]
                        steps = [dict(s, emphasis=routes[s["id"]]["view"] or s["emphasis"]) for s in event["steps"]]
                        inputs = dict(data, events={key: dict(event, steps=steps)})
                    compiled = compile_scene(key, scene, inputs, canvas, previous)
                    if previous and compiled["rig"]["shots"][0].get("transition"):
                        compiled["incoming_scene"] = digest(previous["rig"])
                    from lib.animation_media import media_files
                    if media := media_files(project, plan, compiled):
                        compiled["media"] = media
                        files.update(media)
                    if compiled.get("model_inventory"):
                        generated[f"artifacts/05_layout_staging/{key}/models.json"] = compiled["model_inventory"]
                    if plan.staged:
                        design.check_angles(compiled)
                    if "choreography" in data:
                        report = design.verify_routes(compiled, routes)
                        generated[f"artifacts/05_layout_staging/{key}/coverage.json"] = report
                        if compiled["rig"].get("depth_range"):
                            from lib.design_sheets import space_sheet
                            base = f"artifacts/05_layout_staging/{key}"
                            generated[f"{base}/routes.svg"] = space_sheet(
                                _read(_local(project, f"{base}/plan.json")), report)
                    previous = compiled
                else:
                    compiled = _scene(key, scene, data, canvas)
                if plan.directed and not plan.animation_tool:
                    compiled.update(actions=payload[key]["actions"], carry=data["staging"][key]["carry"],
                                    subjects=data["sets"][key]["subjects"])
                    validate_actions(compiled, previous)
                    previous = compiled
                block = make_study(project, compiled["board"])
                compiled["blocking"] = block["blocking"]
                result[key] = {"layout": block["sheet"], "inspect": block["inspect"]}
                if plan.staged:
                    from lib.design_sheets import storyboard
                    base = f"artifacts/05_layout_staging/{key}"
                    if incremental:
                        from lib.animation_animatic import animatic
                        generated[f"{base}/animatic.mp4"] = animatic(compiled)
                        generated[f"{base}/timing.json"] = compiled["timing"]
                        result[key]["animatic"] = f"{base}/animatic.mp4"
                        result[key]["timing"] = f"{base}/timing.json"
                    generated[f"{base}/scene.json"] = compiled
                    generated[f"{base}/storyboard.svg"] = storyboard(compiled)
                    generated[f"{base}/shots.json"] = design.shot_plan(compiled)
                    result[key]["storyboard"] = f"{base}/storyboard.svg"
                else:
                    generated[f"artifacts/scenes/{key}.json"] = compiled
                if plan.animation_tool:
                    result[key]["inspect"].extend(framing_notes(compiled))
                    result[key]["motion_review"] = compiled["motion_review"]
                    result[key]["shot_list"] = compiled["shot_list"]
            if plan.animation_tool:
                if incremental:
                    local_notes = {key:list(board["inspect"]) for key,board in result.items()}
                _review_camera_sequence(result)
                if plan.staged:
                    generated["artifacts/05_layout_staging/notes.json"] = {
                        key: board["inspect"] for key, board in result.items()
                    }
        elif phase == "keyframes":
            if plan.animation_tool:
                from lib.animation_render import verify_receipt
                verify_receipt(project, parent, "stills", [p for k in scenes for p in payload[k]])
            for key, paths in payload.items():
                compiled = _read(_local(project, f"artifacts/scenes/{key}.json"))
                read_study(project, compiled["blocking"])
                _require(len(paths) == len(data["staging"][key]["beats"]), f"{key}: one still per beat")
                for rel in paths:
                    src = _media(project, rel, history[-1]["at"])
                    _require(rel not in files, "Use a separate still for each pose")
                    files[rel] = fingerprint(src)
                _check_images(_keyframes(project, paths, canvas), key, verified=bool(plan.animation_tool))
                if plan.directed and not plan.animation_tool:
                    by_time = {b["at"]: rel for b, rel in zip(compiled["board"]["beats"], paths)}
                    def still(at):
                        with Image.open(_local(project, by_time[at])) as image:
                            return image.convert("RGB")
                    check_pixels(compiled, still)
        elif phase == "inspect" and plan.directed:
            # Only release the animation bundle after the actual beat artwork was inspected.
            bundle = {k: _read(_local(project, f"artifacts/scenes/{k}.json")) for k in scenes}
            generated["artifacts/visual/timeline.json"] = bundle
            if not plan.animation_tool:
                runtime = Path(__file__).with_name("visual_timeline.js").read_text(encoding="utf-8")
                generated["artifacts/visual/timeline.js"] = (
                    runtime + "\nglobalThis.OMTimeline = createOMTimeline(" + json.dumps(bundle) + ")\n")
        elif phase == "sources":
            payload = Sources.model_validate(payload).model_dump()
            entry = payload["entry"]
            _require(entry in payload["sources"], "Register entry among sources")
            payload["sources"] = sorted(set(payload["sources"]).union(_production_files(project)))
            source_path = _media(project, entry, history[-1]["at"])
            if plan.animation_tool:
                from lib.animation_render import verify_entry
                verify_entry(project, plan, payload)
            else:
                code = source_path.read_text(encoding="utf-8")
                _require(("timeline.js" in code and "OMTimeline" in code) or
                         ("timeline.json" in code and "pose_at" in code),
                         "Use the generated timeline.js with OMTimeline or timeline.json with pose_at in entry")
            for rel in payload["sources"]:
                files[rel] = fingerprint(_media(project, rel, 0))
                if Path(rel).name in ("timeline.js", "timeline.json"):
                    bundle = _local(project, f"artifacts/visual/{Path(rel).name}")
                    _require(files[rel] == fingerprint(bundle), f"{rel}: stale timeline copy")
        elif phase == "preview":
            payload = Preview.model_validate(payload).model_dump()
            if plan.directed:
                if payload["sources"]:
                    _same(payload["sources"], data["sources"]["sources"], "sources")
            else:
                _require(payload["sources"] and not payload["master"], "Expected preview sources")
                for rel in payload["sources"]:
                    files[rel] = fingerprint(_media(project, rel, 0))
            path = _media(project, payload["video"], history[-1]["at"])
            files[payload["video"]] = fingerprint(path)
            if plan.animation_tool:
                from lib.animation_render import verify_receipt
                verify_receipt(project, parent, "master" if payload["master"] else "preview", [payload["video"]])
            _video(path, scenes, canvas, exact=payload["master"])
            clock = frame_clock(path) if plan.directed and not plan.animation_tool else None
            for key in scenes:
                samples = _check_action_video(project, key, path, clock) if clock else {}
                beats = data["staging"][key]["beats"]
                images = [samples[t] if t in samples else _thumb(_frame(path, t))
                          for t in (b["at"] for b in beats)]
                _compare(images, _keyframes(project, data["keyframes"][key], canvas), key, verified=bool(plan.animation_tool))
                if not plan.animation_tool:
                    _moving(path, beats, images, key, samples)
        if plan.staged and phase in design.DRAFTS and phase != "blocking":
            generated.update(design.check_design(phase, data, scenes))
    generated[_phase_path(phase)] = payload
    with TemporaryDirectory(dir=project) as folder, ExitStack() as undo:
        staged = Path(folder)
        for rel, value in generated.items():
            path = _local(staged, rel)
            if isinstance(value, bytes):
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(value)
            else:
                _write(path, value, script=rel.endswith((".js", ".svg")))
            files[rel] = fingerprint(path)
        history.append({"phase": phase, "parent": parent, "files": files,
                        "at": time.time_ns(), "revision": uuid4().hex})
        if plan.directed:
            entry = history[-1]
            entry["generated"] = list(generated)
            if source:
                entry["baseline"] = source
            if scene_inputs:
                entry["scene_inputs"] = scene_inputs
                entry["local_notes"] = local_notes
            if plan.staged and (items := design.review_items(phase, data, result)):
                entry["review_items"] = items
                if incremental:
                    revision.scope_review(project, entry, original or {}, phase, data, generated, items, compiler)
            _record_history(project, staged, history, records[i:], plan)
        with _journal(project) as db:
            _require(_index(project, db) == records, "Concurrent visual revision, reload status")
            _load(project, plan, records[:i], revising=i < len(records))
            for rel, expected in files.items():
                if rel not in generated:
                    _require(fingerprint(_local(project, rel)) == expected, f"Changed {phase} input {rel}")
            _publish(project, staged, records[i:] if plan.directed else [], undo)
            _event(db, history[-1]["revision"], "visual", history)
            if phase == "inspect" and plan.directed:
                _event(db, digest(history[-1]), "visual_inspected", history[-1]["revision"])
        undo.pop_all()
    response = {**status(project, plan), "saved": _phase_path(phase)}
    if source:
        response["_revision"] = history[-1]["revision"]
    if result:
        response["boards"] = result
    return response


def require_render(project, plan, *, preview=False):
    records = _index(project)
    order = phases(plan)
    n = order.index("preview") if preview else len(order)
    if len(records) < n:
        raise ValueError(f"Finish visual phase {order[len(records)]} before rendering")
    data, token = _load(project, plan, records[:n])
    return data, token, records[n-1]["at"]


def build_token(project, plan, artifacts):
    """Include the exact approved animation in both local and independent receipts."""
    from lib.checkpoint import CheckpointValidationError
    try:
        data, token, _ = require_render(project, plan)
        if "composition" in artifacts:
            item = artifacts["composition"]
            _require(isinstance(item, dict) and item.get("entry") == data["sources"]["entry"],
                     "composition.entry must match the registered source entry")
        return token
    except (ValueError, OSError, KeyError) as exc:
        raise CheckpointValidationError(f"Invalid visual build: {exc}") from exc


def _boards(project, data):
    for scene in data["scenes"]["scenes"]:
        key = scene["id"]
        compiled = _read(_local(project, f"artifacts/scenes/{key}.json"))
        read_study(project, compiled["blocking"])
        yield key, compiled["board"]


def _final(project, plan, video, data, after):
    preview = _local(project, data["preview"]["video"])
    master = data["preview"].get("master", False)
    path = _media(project, video, 0 if master else after)
    if master:
        _require(path == preview, "Use the exact accepted master")
    else:
        _require(path != preview, "Use a separate final export")
        if plan.directed:
            _require(fingerprint(path) != fingerprint(preview),
                     "Identical preview bytes. Declare master before inspection or render a fresh export")
    canvas = _canvas(plan)
    _video(path, timeline(data["scenes"], plan), canvas, exact=True)
    return path


def capture(project, video):
    """Decode each scene from one fresh export. No author-supplied replacement board."""
    plan = load_plan(project)
    _require(plan.visual_process, "Expected an authored Auto visual workflow")
    data, token, after = require_render(project, plan)
    if plan.directed:
        from lib.checkpoint import get_next_stage
        _require(get_next_stage(project.parent, project.name) == "compose" and
                 (project / "checkpoint_compose.json").is_file() and
                 _read(project / "checkpoint_compose.json")["status"] == "in_progress",
                 "Start compose before capturing final proof")
        if plan.visual_stage != "compose":
            after = max(after, (project / "checkpoint_compose.json").stat().st_mtime_ns)
    path = _final(project, plan, video, data, after)
    if plan.animation_tool and not data["preview"]["master"]:
        from lib.animation_render import verify_receipt
        verify_receipt(project, token, "final", [video])
    media = fingerprint(path)
    results = {}
    clock = frame_clock(path) if plan.directed and not plan.animation_tool else None
    for key, board in _boards(project, data):
        proof = make_study(project, board, video, workflow=token, media_hash=media)
        with_images = []
        for frame_path in proof["frames"]:
            with Image.open(frame_path) as frame:
                with_images.append(_thumb(frame))
        _compare(with_images, _keyframes(project, data["keyframes"][key], _canvas(plan)), key, verified=bool(plan.animation_tool))
        samples = {}
        if clock:
            frames = {b["at"]: f for b, f in zip(board["beats"], proof["frames"])}
            samples = _check_action_video(project, key, path, clock, frames)
        if not plan.animation_tool:
            _moving(path, board["beats"], with_images, key, samples)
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
        preview = _local(project, data["preview"]["video"])
        if data["preview"].get("master"):
            _require(_local(project, path) == preview, "Expected the accepted master")
        else:
            _require(_local(project, path).stat().st_mtime_ns >= after and _local(project, path) != preview,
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
