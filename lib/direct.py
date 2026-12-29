"""Direct production. One film plan, durable independent scenes, review and lossless joins."""

from __future__ import annotations

import math
import re
import sqlite3
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter
from typing import Literal

from pydantic import Field, model_validator

from lib.animation_media import AUDIO, mix
from lib.animation_render import runtime_id
from lib.artwork import _local
from lib.checkpoint import get_next_stage, init_project, write_checkpoint
from lib.direct_scene import compile_design, render_clip, single_design
from lib.execution_limits import _event, _journal, check_start, reserve, settle
from lib.export_probe import verify_output
from lib.file_digest import fingerprint
from lib.material_inventory import check_media_inputs
from lib.production_plan import Contract, Name, Plan, Text, digest, load_plan
from lib.scene_renderers import Renderer
from lib.visual_workflow import _canvas, _read, _write

STEPS = ("plan", "design", "render", "review", "finish")
FILM = "artifacts/film.json"
ROOT = "artifacts/scenes"
DELIVERY = "artifacts/delivery.json"


class Scene(Contract):
    id: Name
    duration: float = Field(gt=0)
    script: Text
    shot: Text
    # Keep the serialized identity of existing Pixi-only films and frozen receipts.
    renderer: Renderer = Field(default="pixijs", exclude_if=lambda value: value == "pixijs")
    narration: str = ""
    sections: list[dict] = Field(default_factory=list)


class Film(Contract):
    workflow: Literal["standard", "director"] = Field(
        default="standard", exclude_if=lambda v: v == "standard"
    )
    direction: Text
    scenes: list[Scene] = Field(min_length=1, max_length=512)
    audio: Text | None = None
    fps: int = Field(default=30, ge=12, le=60)
    profile: Literal["h264", "prores422", "prores4444"] = "h264"
    supersample: Literal[1, 2, 3] = 1
    director_profile: Literal["general", "promo"] = Field(
        default="general", exclude_if=lambda v: v == "general"
    )
    proxy_quality: Literal["fast", "full"] = Field(default="fast", exclude_if=lambda q: q == "fast")

    @property
    def duration(self):
        return round(sum(s.duration for s in self.scenes) * self.fps) / self.fps

    @property
    def movie(self):
        return "movie.mp4" if self.profile == "h264" else "movie.mov"

    @model_validator(mode="after")
    def timeline(self):
        if self.workflow != "director" and self.director_profile != "general":
            raise ValueError("Use workflow: director for a promotional film")
        if self.workflow != "director" and self.proxy_quality != "fast":
            raise ValueError("Proxy quality is a director setting")
        if len({s.id for s in self.scenes}) != len(self.scenes):
            raise ValueError("Use unique scene IDs")
        for scene in self.scenes:
            frames = scene.duration * self.fps
            if frames < 3 or abs(round(frames) - frames) > 1e-6:
                raise ValueError(
                    f"{scene.id}: duration must cover an integer number of frames at {self.fps} fps"
                )
        return self


class Review(Contract):
    id: Name
    revision: Text
    accepted: bool
    at: float = Field(ge=0)
    observation: Text


def _path(project, key, name):
    return _local(project, f"{ROOT}/{key}/{name}")


def _film(project, plan, data=None):
    if isinstance(data, dict) and data.get("workflow") == "director" and "director_profile" not in data:
        existing = _local(project, FILM)
        if existing.exists():
            profile = _read(existing).get("director_profile", "general")
        else:
            profile = (
                "promo"
                if re.search(
                    r"宣传片|宣传短片|文旅宣传|promotional (?:film|video)|promo film",
                    plan.request,
                    re.IGNORECASE,
                )
                else "general"
            )
        data = dict(data, director_profile=profile)
    film = Film.model_validate(data if data is not None else _read(_local(project, FILM)))
    operations = plan.steps[-1].operations.get(plan.animation_tool)
    if film.workflow == "director" and operations and "stills" not in operations:
        raise ValueError("Include stills in pixijs_compose operations for Director style frames")
    if plan.duration_seconds and not math.isclose(plan.duration_seconds, film.duration, abs_tol=0.001):
        raise ValueError("Planned scene durations must cover the project duration")
    if film.audio and (
        Path(film.audio).is_absolute()
        or not plan.permissions.allow_existing_assets
        or not _local(project, film.audio).is_relative_to(project.resolve() / "assets")
        or Path(film.audio).suffix.lower() not in AUDIO
    ):
        raise ValueError("Use a permitted project-relative mix under assets/")
    return film


def _engine():
    return digest(
        [
            runtime_id(),
            *[
                fingerprint(Path(__file__).with_name(name))
                for name in ("direct_scene.py", "preproduction.py")
            ],
        ]
    )


def _identity(project, plan, film, scene, engine):
    extras = []
    if film.workflow == "director":
        from lib.director.workflow import context

        extras.append(context(project, scene.id))
    return digest(
        [
            engine,
            _canvas(plan),
            film.direction,
            film.fps,
            film.profile,
            film.supersample,
            scene.model_dump(),
            fingerprint(_path(project, scene.id, "design.json")),
            *extras,
        ]
    )


def _stamp(project, kind, data, *, write=False):
    key = digest([kind, data])
    if not write and not (project / "execution.sqlite3").is_file():
        raise ValueError("Missing production journal")
    with _journal(project, readonly=not write) as db:
        if write:
            _event(db, key, kind, data)
        elif not db.execute("SELECT 1 FROM events WHERE id=? AND kind=?", (key, kind)).fetchone():
            raise ValueError(f"Missing or changed {kind} receipt")
    return key


def _current(project, plan, film, scene, engine):
    key = scene.id
    record = _read(_path(project, key, "render.json"))
    revision = _stamp(project, "scene_render", record)
    if record["input"] != _identity(project, plan, film, scene, engine or record["engine"]):
        raise ValueError("Design or renderer changed")
    for asset, sha in record["media"].items():
        if fingerprint(_local(project, asset)) != sha:
            raise ValueError(f"Changed asset {asset}")
    for name, sha in record["files"].items():
        if fingerprint(_path(project, key, name)) != sha:
            raise ValueError(f"Changed {name}")
    return record, revision


def _state(project, plan, film, scene, engine):
    key = scene.id
    if not _path(project, key, "design.json").is_file():
        return {"next": "design"}
    try:
        record, revision = _current(project, plan, film, scene, engine)
    except (ValueError, OSError, KeyError, TypeError, sqlite3.Error):
        error = _path(project, key, "error.json")
        return {"next": "render", **({"last_error": _read(error)["error"]} if error.exists() else {})}
    note = _path(project, key, "review.json")
    if note.is_file():
        try:
            review = Review.model_validate(_read(note))
            if review.revision == revision and review.id == key:
                _stamp(project, "scene_review", review.model_dump())
                if review.accepted:
                    return {"next": "done", "revision": revision}
                return {"next": "design", "fix": review.observation, "at": review.at}
        except (ValueError, OSError):
            # Invalid notes cannot approve a clip. The author can review it again.
            pass
    return {
        "next": "review",
        "revision": revision,
        "clip": f"{ROOT}/{key}/{film.movie}",
        "sheet": f"{ROOT}/{key}/sheet.png",
        "warnings": record["motion"]["notes"],
        "shot_renderers": record.get("shot_renderers", ["pixijs"]),
    }


def status(project, plan):
    if not _local(project, FILM).exists():
        return {"next": "plan", "guide": "docs/direct.md"}
    film = _film(project, plan)
    if film.workflow == "director":
        from lib.director.workflow import Director

        return Director(project, plan, film).status()
    engine = _engine()
    states = {s.id: dict(renderer=s.renderer, **_state(project, plan, film, s, engine)) for s in film.scenes}
    complete = [key for key, row in states.items() if row["next"] == "done"]
    # Keep resume context limited to the next useful action, even for long films.
    for scene, row in states.items():
        if row["next"] != "done":
            return dict(completed=complete, total=len(states), scene=scene, **row)
    return dict(completed=complete, total=len(states), next="finish")


def _render(project, plan, film, scene, engine):
    key = scene.id
    current = _state(project, plan, film, scene, engine)
    if current["next"] in ("review", "done"):
        return dict(reused=True, **current)
    if current["next"] == "design":
        raise ValueError(f"{key}: submit a new design before rendering")
    root = _path(project, key, "design.json").parent
    signature = _identity(project, plan, film, scene, engine)
    ticket = reserve(project, "compose", label=f"direct:{key}")
    try:
        design = _read(root / "design.json")
        if film.workflow == "director":
            from lib.director.workflow import compile_scene

            compiled = compile_scene(project, plan, scene, design)
        else:
            compiled = compile_design(project, plan, scene, design)
        with TemporaryDirectory(dir=root) as tmp:
            folder = Path(tmp)
            result = render_clip(folder, project, plan, film, compiled)
            names = [film.movie, "sheet.png", "timing.json"]
            record = dict(
                engine=engine,
                design=fingerprint(root / "design.json"),
                input=signature,
                files={n: fingerprint(folder / n) for n in names},
                **result,
            )
            if signature != _identity(project, plan, film, scene, engine):
                raise ValueError("Design changed while rendering")
            for name in names:
                (folder / name).replace(root / name)
            _stamp(project, "scene_render", record, write=True)
            _write(root / "render.json", record)
            (root / "error.json").unlink(missing_ok=True)
    except (OSError, ValueError, KeyError, TypeError, IndexError, subprocess.SubprocessError) as exc:
        message = f"{key}: {exc}"[:1200]
        _write(root / "error.json", dict(error=message, input=signature))
        raise ValueError(message) from exc
    finally:
        settle(project, ticket, cost=0, tokens=0)
    return dict(reused=False, **_state(project, plan, film, scene, engine))


def _accepted(project, plan, film, *, frozen=False):
    engine = None if frozen else _engine()
    if film.workflow == "director" and not frozen:
        from lib.director.workflow import Director

        engine = Director(project, plan, film).engine
    rows, cues, times = {}, [], {}
    start = 0
    for scene in film.scenes:
        key = scene.id
        record, revision = _current(project, plan, film, scene, engine)
        review = Review.model_validate(_read(_path(project, key, "review.json")))
        if review.id != key or review.revision != revision or not review.accepted:
            raise ValueError(f"{key}: review the current clip before delivery")
        rows[key] = _stamp(project, "scene_review", review.model_dump())
        times[key] = [start + t for t in record["times"]]
        cues.extend(dict(c, at=start + c["at"]) for c in record["cues"])
        start += scene.duration
    return rows, cues, times


def _audio(project, plan, film):
    if not film.audio:
        return None
    path = _local(project, film.audio)
    if not path.is_file():
        raise ValueError("Missing narration mix")
    check_media_inputs(project, plan.animation_tool, {"audio_path": str(path)})
    return path


def _join(project, film, audio, cues, dest, *, parts=None):
    """Re-use reviewed video packets. Only audio is mixed and encoded here."""
    if any(not 0 <= c["at"] < film.duration for c in cues):
        raise ValueError("Sound lead starts outside the film")
    dest.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=dest.parent) as tmp:
        folder = Path(tmp)
        lines = []
        for i, scene in enumerate(film.scenes):
            name = f"part{i}{dest.suffix}"
            (folder / name).hardlink_to(parts[i] if parts else _path(project, scene.id, film.movie))
            lines.extend([f"file {name}", f"duration {scene.duration:.9f}"])
        (folder / "list.txt").write_text("\n".join(lines) + "\n")
        track = mix(folder, project, audio, cues, film.duration)
        command = ["ffmpeg", "-nostdin", "-v", "error", "-f", "concat", "-safe", "1", "-i", "list.txt"]
        if track:
            command += [
                "-protocol_whitelist",
                "file",
                "-i",
                str(track),
                "-map",
                "0:v",
                "-map",
                "1:a:0",
                "-af",
                "apad",
                "-t",
                str(film.duration),
                "-c:a",
                "aac" if dest.suffix == ".mp4" else "pcm_s24le",
            ]
        command += ["-c:v", "copy", "-movflags", "+faststart", dest.name]
        subprocess.run(command, cwd=folder, timeout=300, check=True)
        result = folder / dest.name
        pts = subprocess.check_output(
            [
                "ffprobe",
                "-v",
                "error",
                "-select_streams",
                "v:0",
                "-show_entries",
                "packet=pts_time",
                "-of",
                "csv=p=0",
                str(result),
            ],
            text=True,
            timeout=120,
        )
        times = sorted(float(t) for t in pts.splitlines())
        if len(times) != round(film.duration * film.fps) or any(
            abs(t - i / film.fps) > 0.0002 for i, t in enumerate(times)
        ):
            raise ValueError("Missing or mistimed frames at scene joins")
        result.replace(dest)


def _delivery(project, film, rows, audio, video):
    extra = {}
    if film.workflow == "director":
        from lib.director.workflow import Director

        extra["director"] = Director(project, load_plan(project), film, frozen=True).receipt()
    return dict(
        **extra,
        film=digest(film.model_dump()),
        reviews=rows,
        mix=fingerprint(audio) if audio else None,
        video=video,
    )


def _finish(project, plan, film):
    rows, cues, _ = _accepted(project, plan, film)
    audio = _audio(project, plan, film)
    if plan.require_audio and not (audio or cues):
        raise ValueError("The film requires audio")
    video = "renders/final" + Path(film.movie).suffix
    target = _local(project, video)
    ticket = reserve(project, "compose", label="direct:join")
    try:
        if film.workflow == "director":
            # Deliver the exact approved cut, including the mix. Do not remux it.
            import shutil

            target.parent.mkdir(parents=True, exist_ok=True)
            with TemporaryDirectory(dir=target.parent) as tmp:
                staged = Path(tmp) / film.movie
                approved = _local(project, "artifacts/review/" + film.movie)
                shutil.copyfile(approved, staged)
                if fingerprint(staged) != fingerprint(approved):
                    raise ValueError("Reviewed cut changed during delivery")
                staged.replace(target)
        else:
            _join(project, film, audio, cues, target)
        output = dict(
            path=video,
            format=target.suffix[1:],
            resolution="x".join(map(str, _canvas(plan))),
            duration_seconds=film.duration,
        )
        verify_output(plan, target, output)
        stamp = _stamp(
            project,
            "direct_delivery",
            _delivery(project, film, rows, audio, fingerprint(target)),
            write=True,
        )
    finally:
        settle(project, ticket, cost=0, tokens=0)
    report = dict(version="1.0", outputs=[output], metadata={"artwork": {video: stamp}})
    _write(_local(project, DELIVERY), {"render_report": report})
    outcome = "review_required"
    if plan.local_delivery:
        outcome = "awaiting_human" if plan.steps[-1].gate else "completed"
        write_checkpoint(project.parent, project.name, "compose", outcome, {"render_report": report})
    return dict(video=video, report=DELIVERY, status=outcome)


def verify_delivery(project, plan, outputs, studies):
    film = _film(project, plan)
    rows, _, times = _accepted(project, plan, film, frozen=True)
    audio = _audio(project, plan, film)
    if len(outputs) != 1:
        raise ValueError("Expected the single reviewed assembly")
    output = next(iter(outputs.values()))
    stamp = _stamp(project, "direct_delivery", _delivery(project, film, rows, audio, output["sha256"]))
    if studies[output["path"]] != stamp:
        raise ValueError("Delivery no longer matches reviewed clips")
    return {output["path"]: [t for beats in times.values() for t in beats]}


def review_evidence(project):
    plan = load_plan(project)
    _, _, times = _accepted(project, plan, _film(project, plan), frozen=True)
    return {"scene_times": times, "frame_studies": {k: f"{ROOT}/{k}/sheet.png" for k in times}}


def run(project, operation, source=None, scene_id=None, *, at=None, clip=False, node=None, pixels=False):
    from lib.director import INPUTS, SCOPED
    from lib.director import STEPS as DIRECTOR_STEPS
    from lib.production import _read as read_input

    started = perf_counter()
    if pixels and operation != "preflight":
        raise ValueError("--pixels applies only to preflight")
    if node is not None and operation != "query":
        raise ValueError("--node applies only to query")
    if operation in ("preview", "preflight"):
        if (source is None) == (scene_id is None):
            raise ValueError("Select one draft file or one saved --scene")
        if operation == "preflight" and (clip or at is not None):
            raise ValueError("--at and --clip apply only to preview")
        if clip and at is not None:
            raise ValueError("Choose --clip or --at for a preview")
    elif at is not None or clip:
        raise ValueError("--at and --clip apply only to preview")
    elif (operation in {"plan", "design", "review", "repair", "host-usage", *INPUTS}) != (source is not None):
        raise ValueError(f"Unexpected or missing input file for {operation}")
    if scene_id and operation not in (*SCOPED, "preview", "preflight", "query"):
        raise ValueError(
            "--scene selects a stored design for preview, render, style-frames, inspect or compare"
        )
    data = read_input(source) if isinstance(source, (str, Path)) else source
    if project.is_symlink():
        raise ValueError("Expected a project directory")
    if operation == "plan" and isinstance(data, dict) and "production" in data:
        data = data.copy()
        production = data.pop("production")
        if not (project / "project.json").exists():
            plan = Plan.model_validate(production)
            if not plan.direct or len(plan.steps) != 1 or plan.materials:
                raise ValueError("Use init and finish upstream steps before planning this film")
            _film(project, plan, data)
            init_project(project.name, title=project.name, production_plan=plan, pipeline_dir=project.parent)
        elif load_plan(project) != Plan.model_validate(production):
            raise ValueError("Project brief is frozen")
    plan = load_plan(project)
    if not plan.direct:
        raise ValueError("Expected a PixiJS Direct project")
    if operation == "status":
        from lib.production import next_action

        info = next_action(project)
        if info.get("action") in {"finished", "paused", "wait_for_user"} or info.get("stage") != "compose":
            return info
        return info["visual"]
    if operation in ("summary", "query", "host-usage"):
        from lib.director.session import query, record_usage, summary

        film = _film(project, plan)
        if film.workflow != "director":
            raise ValueError("Use a director project")
        if operation == "host-usage":
            return record_usage(project, film, data)
        if operation == "summary":
            return summary(project)
        if scene_id not in {s.id for s in film.scenes}:
            raise ValueError("Select a known --scene")
        return query(project, scene_id, node)
    if operation not in (*DIRECTOR_STEPS, "preview", "preflight", "compare", "repair"):
        raise ValueError("Unsupported production action")
    if get_next_stage(project.parent, project.name) != "compose":
        raise ValueError("Finish upstream steps first or use an open project")
    cp = project / "checkpoint_compose.json"
    if operation == "plan" and not cp.exists():
        write_checkpoint(project.parent, project.name, "compose", "in_progress", {})
    if not cp.exists() or _read(cp)["status"] != "in_progress":
        raise ValueError(f"Start compose with python -m lib.production start {project.name} before editing")
    check_start(project, "compose", resume=True)
    if plan.materials:
        from lib.material_inventory import verify_materials

        verify_materials(project, plan)
    if not plan.local_delivery:
        from lib.independent_review import StageReview

        if (StageReview(project, "compose").attempt / "submission.json").exists():
            raise ValueError("Submitted film is sealed")
    if operation == "plan":
        film = _film(project, plan, data)
        if _local(project, FILM).exists():
            old = Film.model_validate(_read(_local(project, FILM)))
            if film.workflow == "director" and old == film:
                return status(project, plan)
            if old.director_profile != film.director_profile:
                raise ValueError("Keep the original director profile when revising the film")
            if old.workflow != film.workflow:
                raise ValueError("Keep the original workflow when revising the film")

        def save_plan():
            _write(_local(project, FILM), film.model_dump())
            return status(project, plan)

        if film.workflow == "director":
            from lib.director.session import measured

            return measured(project, operation, None, started, save_plan)
        return save_plan()
    film = _film(project, plan)
    scenes = {s.id: s for s in film.scenes}
    if film.workflow == "director":
        from lib.director.session import measured
        from lib.director.workflow import Director

        director = Director(project, plan, film)

        def execute():
            if operation in ("preview", "preflight"):
                return director.preview(
                    data, scene_id, at=at, clip=clip, check=operation == "preflight", pixels=pixels
                )
            return director.run(operation, data, scene_id)

        key = scene_id or (data.get("id") if isinstance(data, dict) else None)
        return measured(
            project, operation, key, started, execute, review=data if operation == "review" else None
        )
    if operation not in STEPS:
        raise ValueError("Use workflow: director in a new film to enable this action")
    if operation == "finish":
        if status(project, plan)["next"] != "finish":
            raise ValueError("Review every current scene before delivery")
        return _finish(project, plan, film)
    if operation == "design":
        design = single_design(data)
        key = design["id"]
        if not isinstance(key, str) or key not in scenes:
            raise ValueError("Unknown scene ID")
        _write(_path(project, key, "design.json"), design)
        scene_id = key
    if operation == "review":
        review = Review.model_validate(data)
        if review.id not in scenes or review.at >= scenes[review.id].duration:
            raise ValueError("Review must name a planned scene and a local time inside it")
        _, rev = _current(project, plan, film, scenes[review.id], _engine())
        if rev != review.revision:
            raise ValueError("Stale review. Watch the current clip.")
        _stamp(project, "scene_review", review.model_dump(), write=True)
        _write(_path(project, review.id, "review.json"), review.model_dump())
        return status(project, plan)
    if scene_id and scene_id not in scenes:
        raise ValueError("Unknown scene ID")
    engine = _engine()
    selected = [scenes[scene_id]] if scene_id else list(scenes.values())
    return {s.id: _render(project, plan, film, s, engine) for s in selected}
