"""Resumable director pass. Proofs are signed against their actual inputs and output bytes."""

import json
import shutil
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

from lib import direct as d
from lib.artwork import _local
from lib.execution_limits import reserve, settle
from lib.file_digest import fingerprint
from lib.material_inventory import check_media_inputs
from lib.production_plan import digest
from lib.visual_workflow import _read, _write

from . import INPUTS, SCOPED, SKILLS, TOOLS, proofs, story
from .analysis import revision_compare, visual_reference_board
from .cache import Entry, compiled_scene
from .contracts import SCHEMAS, CameraPlan, Constraints, Repair, VisualReview
from .editing import track
from .planning import causal_graph_compile, color_board, compile_directed
from .preflight import report
from .review import review_requirements, validate_review

DOCUMENTS = {
    "research": "research/research",
    "direction": "direction/creative_brief",
    "style": "art_direction/style_bible",
    "color": "art_direction/color_script",
    "causality": "direction/causal_graph",
}
MISSING = (OSError, ValueError, KeyError, TypeError, sqlite3.Error)


def path(project, name):
    return _local(project, "artifacts/" + name)


def doc(project, op):
    return _read(path(project, DOCUMENTS[op] + ".json"))


def context(project, key):
    brief = doc(project, "direction")
    features = story.bindings(doc(project, "research"), brief, key)
    # The full story is signed by the direction and sequence receipts. Keep
    # each scene's render identity local to its own beat and handoffs.
    if arc := brief.get("story"):
        brief["story"] = {
            "concept": arc["concept"],
            "beat": next(b for b in arc["beats"] if b["scene"] == key),
            "connections": [c for c in arc["connections"] if key in (c["outgoing"], c["incoming"])],
        }
    return dict(
        **({"features": features} if features else {}),
        brief=brief,
        bible=doc(project, "style"),
        grade=doc(project, "color")["scenes"][key],
        nodes=[n for n in doc(project, "causality")["nodes"] if n["scene"] == key],
    )


def engine_id():
    sources = (
        "planning.py",
        "geometry.py",
        "audit.py",
        "story.py",
        "review.py",
        "proofs.py",
        "analysis.py",
        "editing.py",
        "contracts.py",
        "preflight.py",
        "cache.py",
    )
    return digest(
        [
            d._engine(),
            fingerprint(Path(__file__).parents[1] / "design_sheets.py"),
            *[fingerprint(Path(__file__).with_name(name)) for name in sources],
        ]
    )


def compile_scene(project, plan, scene, design):
    params = context(project, scene.id)
    params.pop("brief")
    params["fps"] = _read(_local(project, d.FILM)).get("fps", 30)
    signature = [
        engine_id(),
        d._canvas(plan),
        scene.model_dump(),
        params,
        json.dumps(design, allow_nan=False),
    ]
    return compiled_scene(
        project, plan, scene, signature, lambda: compile_directed(project, plan, scene, design, **params)
    )


def sources(project, plan, research):
    files = {}
    if research.sources and not plan.permissions.allow_existing_assets:
        raise ValueError("Existing reference assets are disabled")
    for source in research.sources:
        p = _local(project, source.path)
        if (
            Path(source.path).is_absolute()
            or not p.is_relative_to(project.resolve() / "assets")
            or not p.is_file()
        ):
            raise ValueError("Use project-relative reference files under assets/")
        check_media_inputs(project, "video_analyzer", {"input_path": str(p)})
        files[source.id] = p
    return files


class Director:
    def __init__(self, project, plan, film, *, frozen=False):
        self.p, self.plan, self.film = project, plan, film
        self.scenes = {s.id: s for s in film.scenes}
        self.frozen = frozen
        self.engine = None if frozen else engine_id()

    def record(self, name):
        return path(self.p, f"director/records/{name}.json")

    def check(self, name, inputs):
        try:
            row = _read(self.record(name))
            stamp = d._stamp(self.p, "director_proof", row)
            if row["name"] != name or row["input"] != digest(inputs):
                return None
            if not self.frozen and row["engine"] and row["engine"] != self.engine:
                return None
            for rel, sha in row["files"].items():
                if fingerprint(path(self.p, rel)) != sha:
                    return None
            for rel, sha in row["media"].items():
                if fingerprint(_local(self.p, rel)) != sha:
                    return None
            return stamp
        except MISSING:
            return None

    @contextmanager
    def produce(self, name, inputs, media=None):
        ticket = reserve(self.p, "compose", label="director:" + name)
        try:
            with TemporaryDirectory(dir=self.p) as tmp:
                folder = Path(tmp)
                yield folder
                files = {
                    f.relative_to(folder).as_posix(): fingerprint(f) for f in folder.rglob("*") if f.is_file()
                }
                if not files:
                    raise ValueError("No proof generated")
                if any(fingerprint(_local(self.p, rel)) != sha for rel, sha in (media or {}).items()):
                    raise ValueError("Input changed during proof generation")
                record = dict(
                    name=name,
                    input=digest(inputs),
                    files=files,
                    media=media or {},
                    engine=None if name in INPUTS else self.engine,
                )
                for rel in files:
                    target = path(self.p, rel)
                    target.parent.mkdir(exist_ok=True, parents=True)
                    (folder / rel).replace(target)
                d._stamp(self.p, "director_proof", record, write=True)
                _write(self.record(name), record)
        finally:
            settle(self.p, ticket, cost=0, tokens=0)

    def upstream(self, op, candidate=None):
        # Legacy films without scene bindings retain their original proof digests.
        inputs = self.base_input(op)
        if op not in ("research", "direction", "causality"):
            return inputs
        if op == "causality":
            bound = doc(self.p, "direction").get("story")
        else:
            if candidate is None:
                try:
                    candidate = doc(self.p, op)
                except MISSING:
                    candidate = {}
            bound = candidate.get("landmarks" if op == "research" else "story")
        if bound or self.film.director_profile == "promo":
            return [
                self.film.director_profile,
                list(self.scenes),
                inputs,
                bound if op == "causality" else None,
            ]
        return inputs

    def base_input(self, op):
        if op == "research":
            return self.plan.request
        if op == "direction":
            return [doc(self.p, "research"), self.film.direction]
        if op == "style":
            return doc(self.p, "direction")
        if op == "color":
            return [doc(self.p, "style"), list(self.scenes)]
        return [[s.id, s.script] for s in self.scenes.values()]

    def author(self, op, data):
        stem = DOCUMENTS[op]
        obj = SCHEMAS[Path(stem).name].model_validate(data)
        files = sources(self.p, self.plan, obj) if op == "research" else {}
        media = {p.relative_to(self.p.resolve()).as_posix(): fingerprint(p) for p in files.values()}
        inputs = self.upstream(op, obj.model_dump())
        if self.check(op, inputs) and doc(self.p, op) == obj.model_dump():
            return
        with self.produce(op, inputs, media) as folder:
            dest = folder / (stem + ".json")
            _write(dest, obj.model_dump())
            if op == "research":
                visual_reference_board(folder, obj, files)
                story.research_study(folder, obj, self.film)
            elif op == "direction":
                story.plan_story(dest.parent, obj, self.film)
                _write(
                    dest.with_name("visual_strategy.json"),
                    dict(strategy=obj.visual_strategy, test=obj.success_test),
                )
            elif op == "style":
                for key in ("shape_language", "materials", "lighting", "typography", "palette", "motion"):
                    _write(dest.with_name(key + ".json"), {key: getattr(obj, key)})
            elif op == "color":
                color_board(
                    dest.parent, SCHEMAS["style_bible"].model_validate(doc(self.p, "style")), obj, self.film
                )
            elif op == "causality":
                causal_graph_compile(obj, self.film, dest.parent)
                story.validate_links(obj, doc(self.p, "direction"))

    def identity(self, key):
        return d._identity(self.p, self.plan, self.film, self.scenes[key], None)

    def compiled(self, key):
        return compile_scene(self.p, self.plan, self.scenes[key], _read(d._path(self.p, key, "design.json")))

    def sequence(self, op):
        """Reuse local pictures, always reassemble the current film clock and evidence."""
        is_board = op == "storyboard"
        inputs = self.inputs if is_board else self.animatic_inputs
        media, rebuilt, reused = {}, [], []
        signatures = {}

        def measure(shot, node, entering):
            key = shot["scene"]
            stage = f"edge-{shot['start']}-{'in' if entering else 'out'}"
            cache = Entry(self.p, self.plan, stage, "full", key, [signatures[key], node])
            if cache.restore() is not None:
                return _read(cache.root / "track.json")
            row = track(self.compiled(key), node, shot["at"], shot["until"], self.film.fps, entering)
            with TemporaryDirectory(dir=self.p) as tmp:
                _write(Path(tmp) / "track.json", row)
                cache.publish(Path(tmp), {})
            return row

        quality = self.film.proxy_quality
        with self.produce(op, inputs, media) as folder:
            for key in self.scenes:
                scene_input = self.inputs[1][key]
                cache = Entry(self.p, self.plan, op, quality, key, [self.engine, scene_input])
                out = folder / "scenes" / key
                assets = cache.restore(out)
                if assets is None:
                    scene = self.compiled(key)
                    scene["rig"]["proxy_geometry"] = quality == "fast"
                    if is_board:
                        proofs.storyboard_render(scene, out)
                    else:
                        proofs.animatic_scene(self.p, self.plan, self.film, scene, out)
                    assets = scene["media"]
                    cache.publish(out, assets)
                    rebuilt.append(key)
                else:
                    reused.append(key)
                signatures[key] = [self.engine, scene_input, assets]
                media.update(assets)
            if is_board:
                proofs.board_book(folder, self.film, measure, doc(self.p, "direction"))
            else:
                proofs.animatic_cut(self.p, self.plan, self.film, folder)
            if any(self.identity(k) != v for k, v in self.inputs[1].items()):
                raise ValueError("Scene changed while making director proofs")
        return dict(quality=quality, rebuilt=len(rebuilt), reused=len(reused), changed=rebuilt[:12])

    def draft(self, data):
        if not isinstance(data, dict):
            raise ValueError("Expected one editable scene design")
        payload = dict(data)
        request = CameraPlan.model_validate(payload.pop("camera_plan", {}))
        constraints = Constraints.model_validate(payload.pop("constraints", {}))
        design = d.single_design(payload)
        key = design["id"]
        if not isinstance(key, str) or key not in self.scenes:
            raise ValueError("Unknown scene ID")
        design["camera_plan"] = request.model_dump(exclude_unset=True)
        if constraints.model_fields_set:
            design["constraints"] = constraints.model_dump(exclude_unset=True)
        return design

    def preview(self, data, key, *, at, clip, check=False, pixels=False):
        """Check the same upstream choices as design, even while other scenes are missing."""
        if pending := self.pending_input():
            raise ValueError(f"Complete {pending} first")
        if key is not None:
            if key not in self.scenes:
                raise ValueError("Unknown scene ID")
            data = _read(d._path(self.p, key, "design.json"))
        try:
            design = self.draft(data)
            if key is not None and design["id"] != key:
                raise ValueError("Saved scene ID does not match --scene")
            scene = self.scenes[design["id"]]
            if check:
                compiled = self.check_design(design)
                result = report(compiled, self.film.fps)
                if not pixels:
                    return result
        except (ValueError, KeyError, TypeError, IndexError, AttributeError) as exc:
            if check:
                return dict(ok=False, error=str(exc)[:1300])
            raise
        from .preview import render_preview

        if check:
            study = render_preview(
                self.p, self.plan, self.film, scene, design, at=None, clip=False, checked_scene=compiled
            )
            result.update(sheet=study["path"], cache=study["cache"], frames=study["frames"])
            for frame in study["frames"]:
                if frame["visible_fraction"] < 0.2:
                    result["warnings"].insert(0, dict(issue="focus_pixel_visibility", **frame))
                    result["warning_count"] += 1
            result["warnings"] = result["warnings"][:12]
            return result
        return render_preview(self.p, self.plan, self.film, scene, design, at=at, clip=clip)

    def check_design(self, design):
        from lib.animation_direction import cue_time

        key = design["id"]
        scene = compile_scene(self.p, self.plan, self.scenes[key], design)
        offset = 0
        for item in self.film.scenes:
            if item.id == key:
                break
            offset += item.duration
        if offset == 0 and any(c["start"] == 0 for c in scene["director_camera"]["cuts"]):
            raise ValueError("The first shot of the film has no incoming cut")
        for sound in scene["events"].get("sounds", []):
            if not -offset <= cue_time(scene["timing"]["events"], sound) < self.scenes[key].duration:
                raise ValueError("Sound cue outside the film or after this scene")
        return scene

    def save_design(self, data):
        design = self.draft(data)
        key = design["id"]
        self.preflight = report(self.check_design(design), self.film.fps)
        dest = d._path(self.p, key, "design.json")
        if dest.is_file():
            if _read(dest) == design:
                return
            self.archive(key)
        _write(dest, design)

    def repair(self, data, state):
        patch = Repair.model_validate(data)
        if not state.get("fix") or patch.id != state["scene"] or patch.revision != state["revision"]:
            raise ValueError("Repair requires the current rejected revision and scene")
        design = _read(d._path(self.p, patch.id, "design.json"))
        for change in patch.changes:
            target = design
            for field in change.path[:-1]:
                target = target[field]
            field = change.path[-1]
            if not isinstance(target, (list, dict)) or target[field] == change.value:
                raise ValueError("Replace an existing design value with a different value")
            target[field] = change.value
        self.save_design(design)

    def archive(self, key):
        """Keep previous design and matching proof images without retaining duplicate movies."""
        root = d._path(self.p, key, "design.json").parent
        rev = fingerprint(root / "design.json")
        # An intermediate edit may have no render at all. Never relabel a
        # previous movie's evidence with an unrendered design's revision.
        try:
            d._current(self.p, self.plan, self.film, self.scenes[key], self.engine)
            rendered = True
        except MISSING:
            rendered = False
        files = ["design.json"]
        if rendered:
            files.extend(["sheet.png", "timing.json", "review.json", "quality.json", "storyboard.png"])
        for filename in files:
            f = d._path(self.p, key, filename)
            if f.is_file():
                dest = d._path(self.p, key, f"revisions/{rev}/{filename}")
                dest.parent.mkdir(exist_ok=True, parents=True)
                with f.open("rb") as src, TemporaryDirectory(dir=dest.parent) as tmp:
                    copy = Path(tmp) / filename
                    with copy.open("wb") as dst:
                        shutil.copyfileobj(src, dst)
                    copy.replace(dest)
        if rendered:
            _write(d._path(self.p, key, "previous.json"), {"design": rev})

    def compare(self, key):
        previous = d._path(self.p, key, "previous.json")
        if not previous.is_file():
            raise ValueError("Compare requires two rendered designs")
        prev = _read(previous)["design"]
        d._current(self.p, self.plan, self.film, self.scenes[key], self.engine)
        current = d._path(self.p, key, "sheet.png")
        old = d._path(self.p, key, f"revisions/{prev}/sheet.png")
        if not old.is_file():
            raise ValueError("Compare requires two rendered designs")
        with self.produce("compare-" + key, [fingerprint(old), fingerprint(current)]) as folder:
            out = folder / "scenes" / key
            out.mkdir(parents=True)
            report = revision_compare(old, current, out / "comparison.png")
            report.update(
                before=prev,
                after=fingerprint(d._path(self.p, key, "design.json")),
                image=f"artifacts/scenes/{key}/comparison.png",
            )
            _write(out / "comparison.json", report)
        return report

    def audio(self):
        mix = d._audio(self.p, self.plan, self.film)
        return fingerprint(mix) if mix else None

    def review_path(self, scope, key):
        return path(self.p, f"director/reviews/{scope}/{key}.json")

    def gate(self, scope, key, rev, *, ready=True, **evidence):
        try:
            row = VisualReview.model_validate(_read(self.review_path(scope, key)))
            if (row.scope, row.id, row.revision) == (scope, key, rev):
                stamp = d._stamp(self.p, "director_review", row.model_dump())
                if row.accepted:
                    if not ready:
                        raise ValueError("Scene review missing")
                    self.approvals.append(stamp)
                    return None
                target = key
                local = row.at
                if scope in ("animatic", "blind", "cut"):
                    for scene in self.film.scenes:
                        if local < scene.duration:
                            target = scene.id
                            break
                        local -= scene.duration
                return self.task(
                    "design",
                    scene=target,
                    fix=row.observation,
                    at=local,
                    findings=row.model_dump()["findings"],
                    rejected=scope,
                    revision=rev,
                )
        except MISSING:
            pass
        return self.task("review", scope=scope, id=key, revision=rev, **evidence)

    def review(self, data, state):
        row = VisualReview.model_validate(data)
        if state["next"] != "review" or any(getattr(row, k) != state[k] for k in ("id", "scope", "revision")):
            raise ValueError("Stale review. Inspect the requested proof and revision")
        duration = (
            self.film.duration if row.scope in ("animatic", "blind", "cut") else self.scenes[row.id].duration
        )
        if any(t >= duration for t in [row.at, *[f.at for f in row.findings]]):
            raise ValueError("Review time outside proof")
        validate_review(self.p, row, self.film, doc(self.p, "direction"))
        if row.scope == "scene":
            note = d.Review(
                id=row.id,
                revision=state["clip_revision"],
                at=row.at,
                accepted=row.accepted,
                observation=row.observation,
            ).model_dump()
            d._stamp(self.p, "scene_review", note, write=True)
            _write(d._path(self.p, row.id, "review.json"), note)
        d._stamp(self.p, "director_review", row.model_dump(), write=True)
        _write(self.review_path(row.scope, row.id), row.model_dump())

    def task(self, op, **kwargs):
        result = dict(
            workflow="director",
            next=op,
            guide="docs/director.md",
            skills=list(SKILLS.get(op, [])),
            completed=self.done,
            total=len(self.scenes),
            **kwargs,
        )
        result["tools"] = [name for name, action in TOOLS.items() if action == op]
        if kwargs.get("scope") == "blind":
            return dict(
                workflow="director",
                next="review",
                skills=["director_first_viewing"],
                schema="visual_review",
                **kwargs,
            )
        if self.film.director_profile == "promo":
            result["director_profile"] = "promo"
            result["skills"].append("promotional_direction")
            if op == "review" and kwargs.get("scope") == "cut":
                result["skills"].append("director_creative_review")
                result["first_viewing"] = "artifacts/director/reviews/blind/film.json"
        if op == "design":
            result["constraints_schema"] = "constraints"
            result["preview"] = (
                "Use direct ID query --scene KEY for constraints, preflight FILE before preview FILE. Keep one project ID."
            )
        result["summary"] = "artifacts/director/summary.json"
        if op in DOCUMENTS:
            result["schema"] = Path(DOCUMENTS[op]).name
        if op == "review":
            result["schema"] = "visual_review"
            if kwargs.get("scope") in ("animatic", "cut"):
                facts, checks = review_requirements(self.p, kwargs["scope"])
                result["facts"] = facts
                result["checks"] = checks[:12]
                result["check_count"] = len(checks)
                result["check_list"] = "artifacts/" + (
                    "review/checks.json" if kwargs["scope"] == "cut" else "storyboard/checks.json"
                )
                result["camera_audit"] = "artifacts/storyboard/camera_audit.json"
                edits = path(self.p, "storyboard/edit_list.json")
                if edits.exists():
                    times = [round(row["at"], 4) for row in _read(edits) if row["checks"]]
                    result["edit_review"] = dict(
                        path="artifacts/storyboard/edit_list.json", count=len(times), first_times=times[:12]
                    )
            if kwargs.get("scope") == "cut":
                cuts = _read(path(self.p, "continuity_report.json"))
                flagged = [round(row["at"], 4) for row in cuts if row["check"]]
                result["cut_review"] = {
                    "meaning": "check=true flags a cut for visual review. Inspect both sides in motion.",
                    "count": len(flagged),
                    "first_times": flagged[:12],
                }
        from .feedback import notes

        feedback = notes(self.p)
        if feedback:
            result["feedback"] = feedback[-12:]
        return result

    def pending_input(self):
        self.approvals = []
        for op in INPUTS:
            proof = self.check(op, self.upstream(op))
            if not proof:
                return op
            self.approvals.append(proof)
        return None

    def status(self):
        self.done = []
        if pending := self.pending_input():
            return self.task(pending)
        for key in self.scenes:
            if not d._path(self.p, key, "design.json").exists():
                return self.task("design", scene=key)
        self.inputs = [list(self.approvals), {k: self.identity(k) for k in self.scenes}]
        if self.film.proxy_quality != "fast":
            self.inputs.append(self.film.proxy_quality)
        self.board = self.check("storyboard", self.inputs)
        if not self.board:
            return self.task("storyboard")
        if self.film.audio and not _local(self.p, self.film.audio).is_file():
            return self.task(
                "animatic",
                board="artifacts/storyboard/storyboard.pdf",
                blocked_by="Missing narration mix",
                required=self.film.audio,
            )
        self.animatic_inputs = [self.board, self.audio()]
        animatic = self.check("animatic", self.animatic_inputs)
        if not animatic:
            return self.task("animatic", board="artifacts/storyboard/storyboard.pdf")
        if todo := self.gate(
            "animatic",
            "film",
            animatic,
            clip="artifacts/animatic/full_film.mp4",
            board="artifacts/storyboard/storyboard.png",
            proxy_quality=self.film.proxy_quality,
        ):
            return todo
        for key in self.scenes:
            proof = self.check("style-" + key, self.identity(key))
            if not proof:
                return self.task("style-frames", scene=key)
            root = f"artifacts/art_direction/style_frames/{key}"
            if todo := self.gate(
                "style-frames",
                key,
                proof,
                scene=key,
                sheet=root + "/sheet.png",
                visibility=root + "/visibility.json",
            ):
                return todo
        for key, scene in self.scenes.items():
            state = d._state(self.p, self.plan, self.film, scene, self.engine)
            if state["next"] == "render":
                return self.task("render", scene=key, **{k: v for k, v in state.items() if k != "next"})
            rev = state.get("revision")
            if not rev:
                _, rev = d._current(self.p, self.plan, self.film, scene, self.engine)
            qa = self.check("inspect-" + key, rev)
            if not qa:
                return self.task("inspect", scene=key)
            root = f"artifacts/scenes/{key}"
            if todo := self.gate(
                "scene",
                key,
                digest([rev, qa]),
                ready=state["next"] == "done",
                scene=key,
                clip_revision=rev,
                clip=root + "/" + self.film.movie,
                sheet=root + "/sheet.png",
                quality=root + "/quality.json",
            ):
                return todo
            self.done.append(key)
        self.cut_inputs = [list(self.approvals), self.audio(), self.film.model_dump()]
        cut = self.check("continuity", self.cut_inputs)
        if not cut:
            return self.task("continuity")
        if self.film.director_profile == "promo":
            if todo := self.gate(
                "blind",
                "film",
                cut,
                clip="artifacts/review/" + self.film.movie,
                packet="artifacts/review/first_viewing.json",
            ):
                return todo
            cut = digest([cut, self.approvals[-1]])
        if todo := self.gate(
            "cut",
            "film",
            cut,
            clip="artifacts/review/" + self.film.movie,
            continuity="artifacts/continuity_report.json",
            quality="artifacts/quality_report.json",
        ):
            return todo
        return self.task("finish")

    def receipt(self):
        if self.status()["next"] != "finish":
            raise ValueError("Director evidence or review changed")
        return digest(self.approvals)

    def run(self, op, data, key):
        if key and key not in self.scenes:
            raise ValueError("Unknown scene ID")
        if op == "compare" and not key:
            raise ValueError("Select a scene with --scene")
        for tool, action in TOOLS.items():
            if (
                op == "research"
                and isinstance(data, dict)
                and not data.get("sources")
                and tool.endswith("_analyzer")
            ):
                continue
            if action == op and tool in self.plan.permissions.denied_tools:
                raise ValueError(f"Director tool disabled by project permissions: {tool}")
        state = self.status()
        if op in INPUTS:
            if state["next"] in INPUTS and INPUTS.index(op) > INPUTS.index(state["next"]):
                raise ValueError(f"Complete {state['next']} first")
            self.author(op, data)
        elif state["next"] in INPUTS:
            raise ValueError(f"Complete {state['next']} first")
        elif op == "design":
            self.save_design(data)
        elif op == "repair":
            try:
                self.repair(data, state)
            except (TypeError, KeyError, IndexError) as exc:
                raise ValueError("Use an existing editable design path") from exc
        elif op == "review":
            self.review(data, state)
        elif op == "compare" and key:
            return self.compare(key)
        elif op == "storyboard" and state["next"] == "animatic":
            return state
        elif op != state["next"] or (op in SCOPED and key and key != state.get("scene")):
            raise ValueError(f"Complete {state['next']} for {state.get('scene', 'film')} first")
        elif op in ("storyboard", "animatic"):
            if state.get("blocked_by"):
                raise ValueError(state["blocked_by"])
            stats = self.sequence(op)
            try:
                following = self.status()
            except Exception as exc:
                exc.director_proof = op
                raise
            return dict(following, incremental=dict(stats, published=op))
        elif op == "continuity":
            _, cues, _ = d._accepted(self.p, self.plan, self.film, frozen=True)
            with self.produce(op, self.cut_inputs) as folder:
                proofs.continuity(self.p, self.plan, self.film, folder, cues)
        elif op == "finish":
            return d._finish(self.p, self.plan, self.film)
        else:
            key = state["scene"]
            if op == "style-frames":
                scene = self.compiled(key)
                with self.produce("style-" + key, self.identity(key), scene["media"]) as folder:
                    proofs.style_frame_render(self.p, self.plan, self.film, scene, folder)
            elif op == "render":
                d._render(self.p, self.plan, self.film, self.scenes[key], self.engine)
            elif op == "inspect":
                _, revision = d._current(self.p, self.plan, self.film, self.scenes[key], self.engine)
                with self.produce("inspect-" + key, revision) as folder:
                    proofs.visual_qa(self.p, self.film, key, folder)
        result = self.status()
        if op in ("design", "repair"):
            result["preflight"] = self.preflight
        return result
