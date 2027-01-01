"""Non-destructive post-delivery edits. The original compose receipt remains sealed."""

from __future__ import annotations

import shutil
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from lib import direct
from lib import revision_media as media
from lib.animation_revision import _merge
from lib.checkpoint import get_next_stage, read_checkpoint
from lib.execution_limits import _entries, _event, _journal, reserve, settle
from lib.export_probe import export_path, export_records
from lib.file_digest import fingerprint
from lib.material_inventory import check_media_inputs
from lib.production_plan import Contract, Text, digest, load_plan
from lib.revision_scene import paint, ranges, selection, windows
from lib.visual_workflow import _read, _write

KIND = "delivery_revision"


def _path(project, name):
    path = project.resolve() / name
    if path != path.resolve() or not path.is_relative_to(project.resolve()):
        raise ValueError("Revision paths must stay in the project without symlinks")
    return path


def _verified(project, record):
    path = _path(project, record["path"])
    if not path.is_file() or fingerprint(path) != record["sha256"]:
        raise ValueError(f"Revision changed or missing: {record['path']}")
    return path


def _source(project, output):
    if project.is_symlink() or get_next_stage(project.parent, project.name) is not None:
        raise ValueError("Local revisions require a verified finished project")
    cp = read_checkpoint(project.parent, project.name, "compose")
    exports = list(export_records(project, cp["artifacts"]).values())
    if output is None and len(exports) != 1:
        raise ValueError("Select one export with --output NUMBER (starting at 1)")
    number = 1 if output is None else output
    if not 1 <= number <= len(exports):
        raise ValueError("Unknown output number")
    item = exports[number - 1]
    record = {**item, "path": export_path(project, item["path"]).relative_to(project.resolve()).as_posix()}
    return number, digest([number, cp["review"], record]), record


class History:
    """A preview is valid only against the exact version and generation it was built on."""

    def __init__(self, project, output, source, original, db=None):
        self.project, self.output, self.source = project, output, source
        self.original = original
        self.head = self.generation = "original"
        self.previews, self.pending, self.events = {}, set(), []
        if db is not None:
            rows = _entries(db, KIND)
        elif (project / "execution.sqlite3").is_file():
            with _journal(project, readonly=True) as journal:
                rows = _entries(journal, KIND)
        else:
            rows = []
        for row in rows:
            if row["source"] != source:
                continue
            self.events.append(row)
            key, op = row["revision"], row["action"]
            if op == "preview":
                self.previews[key] = row
                self.pending.add(key)
            else:
                self.pending.discard(key)
                if op in ("accept", "undo"):
                    self.head = key if op == "accept" else self.previews[key]["parent"]
                    self.generation = row["event"]

    @property
    def current(self):
        return self.original if self.head == "original" else self.previews[self.head]["video"]

    def summary(self):
        pending = [
            k
            for k in self.previews
            if k in self.pending and self.previews[k]["generation"] == self.generation
        ]
        return dict(
            output=self.output,
            current=self.head,
            video=self.current,
            pending=pending,
            revision_status="preview" if pending else "original" if self.head == "original" else "accepted",
        )

    def append(self, action, revision, *, staging=None, **data):
        if _source(self.project, self.output)[1] != self.source:
            raise ValueError("Original delivery changed during revision")
        row = dict(
            action=action,
            revision=revision,
            source=self.source,
            output=self.output,
            event=uuid4().hex,
            at=datetime.now(timezone.utc).isoformat(),
            **data,
        )
        with _journal(self.project) as db:
            now = History(self.project, self.output, self.source, self.original, db)
            if now.generation != self.generation or (action != "preview" and now.pending != self.pending):
                raise ValueError("Revision history changed, inspect status before retrying")
            if staging is not None:
                staging.rename(_path(self.project, f"renders/revisions/{revision}"))
            _event(db, row["event"], KIND, row)
        return row

    def designs(self, key, bounds, selected):
        """Walk accepted edits newest first. Each frame inherits exactly one design."""
        remaining = selected.copy()
        revision = self.head
        while revision != "original" and remaining:
            row = self.previews[revision]
            revision = row["parent"]
            if row["scene"] != key:
                continue
            changed = selection(bounds, row["changed"]) & remaining
            if not changed:
                continue
            if row["box"] or not row.get("designs"):
                raise ValueError("Flattened frames. Narrow the selection or supply --design/--replace")
            for design in row["designs"]:
                group = selection(bounds, design["frames"]) & changed
                if group:
                    yield group, _read(_verified(self.project, design))
                    remaining -= group
        if remaining:
            yield remaining, _read(direct._path(self.project, key, "design.json"))


def finished_status(project):
    """Show accepted cuts separately. Sealed checkpoint validation always uses originals."""
    info = {"action": "finished"}
    if not (project / "execution.sqlite3").is_file():
        return info
    with _journal(project, readonly=True) as db:
        if not db.execute("SELECT 1 FROM events WHERE kind=? LIMIT 1", (KIND,)).fetchone():
            return info
        cp = read_checkpoint(project.parent, project.name, "compose")
        records = list(export_records(project, cp["artifacts"]).values())
        summaries = []
        for i, item in enumerate(records, 1):
            path = export_path(project, item["path"]).relative_to(project.resolve()).as_posix()
            original = {**item, "path": path}
            state = History(project, i, digest([i, cp["review"], original]), original, db)
            if state.events:
                _verified(project, state.current)
                summaries.append(state.summary())
                records[i - 1] = state.current
        if summaries:
            info.update(delivery=records, revisions=summaries)
    return info


def _replacement(project, plan, relative, movie, local, folder):
    path = _path(project, relative)
    if (
        not plan.permissions.allow_existing_assets
        or Path(relative).is_absolute()
        or not path.is_relative_to(project.resolve() / "assets")
        or "%" in relative
    ):
        raise ValueError("Supply a permitted project-relative replacement under assets/")

    def validate(item, count):
        if item.is_symlink() or not item.is_file():
            raise ValueError(f"Missing or unsafe replacement file: {item.name}")
        check_media_inputs(project, "revision", {"input_path": str(item)})
        media.check_replacement(item, movie, count)
        return fingerprint(item)

    if path.is_file():
        return path, dict(path=relative, sha256=validate(path, len(local)))
    # A folder of edited PNGs uses extract's scene-local frame names. Never import other frames.
    samples = folder / "samples"
    samples.mkdir()
    inputs = {}
    for i, frame in enumerate(sorted(local)):
        item = path / f"frame-{frame + 1:08d}.png"
        inputs[item.name] = validate(item, 1)
        target = samples / f"{i:08d}.png"
        shutil.copyfile(item, target)
        if fingerprint(target) != inputs[item.name]:
            raise ValueError("Replacement image changed during copy")
    return samples / "%08d.png", dict(path=relative, files=inputs)


def _native(history, args, plan, film, bounds, selected, folder, dest):
    from lib.production import _read as read_input

    if not film:
        raise ValueError("This export has no Direct design. Use --replace")
    data = read_input(args.patch or args.design)
    if not isinstance(data, dict) or not data:
        raise ValueError("Expected one scene design or a non-empty patch")
    if args.patch:
        groups = []
        for group, original in history.designs(args.scene, bounds, selected):
            design = _merge(original, data)
            if design != original:
                groups.append((group, design))
    else:
        groups = [(selected, data)]
    if not groups:
        raise ValueError("No design changes for selected frames")
    # Already matching frames keep their current pixels, including compression details.
    active = set().union(*(group for group, _ in groups))
    if not active <= selected:
        raise ValueError("Design scope exceeds the selected frames")
    samples = folder / "samples"
    samples.mkdir()
    order = {n: i for i, n in enumerate(sorted(active))}
    total = dict(rendered_frames=0, shots=0, designs=[])
    for i, (group, design) in enumerate(groups):
        if design.get("id") != args.scene:
            raise ValueError("Design must name exactly the selected scene")
        name = f"design-{i}.json"
        _write(folder / name, design)
        total["designs"].append(
            dict(
                path=(dest / name).relative_to(history.project).as_posix(),
                sha256=fingerprint(folder / name),
                frames=ranges(group, bounds[0]),
            )
        )
        positions = [order[n] for n in sorted(group)]
        try:
            counts = paint(
                samples,
                history.project,
                plan,
                film,
                args.scene,
                design,
                {n - bounds[0] for n in group},
                positions,
            )
        except (AttributeError, IndexError, TypeError, KeyError) as exc:
            raise ValueError(f"Invalid local scene design: {exc}") from exc
        total["rendered_frames"] += counts["rendered_frames"]
        total["shots"] += counts["shots"]
    return samples / "%08d.png", total, active


def _checks(plan, film, project):
    cp = read_checkpoint(project.parent, project.name, "compose")
    checks = ["playback"]
    if plan.blind_review or (film and film.director_profile == "promo"):
        checks.append("viewer")
    if plan.final_review:
        checks.append("reviewer")
    if plan.steps[-1].gate or cp.get("human_approved"):
        checks.append("human")
    return checks


class Witness(Contract):
    task_id: Text
    observation: Text


class Independent(Contract):
    revision: Text
    sha256: Text
    creator: Text
    viewer: Witness | None = None
    reviewer: Witness | None = None
    accepted: bool


def _approval(row, args):
    from lib.production import _read as read_input

    if not args.observation.strip():
        raise ValueError("Inspect playback and record an observation at the changed frames")
    if "human" in row["checks"] and not args.human_approved:
        raise ValueError("Awaiting human approval of this revision")
    evidence = {}
    if {"viewer", "reviewer"}.intersection(row["checks"]):
        if not args.evidence:
            raise ValueError("Independent evidence for this revision is required")
        doc = Independent.model_validate(read_input(args.evidence))
        if doc.revision != row["revision"] or doc.sha256 != row["video"]["sha256"] or not doc.accepted:
            raise ValueError("Stale or rejected independent review")
        ids = {doc.creator}
        for role in ("viewer", "reviewer"):
            person = getattr(doc, role)
            if role in row["checks"] and (not person or person.task_id in ids):
                raise ValueError(f"Missing independent {role} evidence")
            if person:
                ids.add(person.task_id)
        evidence = doc.model_dump()
    return dict(observation=args.observation.strip(), human_approved=args.human_approved, evidence=evidence)


def _decision(history, args):
    key = args.revision
    row = history.previews.get(key)
    if not row:
        raise ValueError("Unknown revision on this output")
    if args.operation == "undo":
        if key != history.head:
            raise ValueError("Can only undo the current revision")
        prior = row["parent"]
        _verified(
            history.project, history.original if prior == "original" else history.previews[prior]["video"]
        )
        history.append("undo", key)
    elif key not in history.pending:
        raise ValueError("Revision already decided")
    elif args.operation == "discard":
        history.append("discard", key)
    else:
        if row["generation"] != history.generation or row["parent"] != history.head:
            raise ValueError("Stale preview. Preview against the current revision")
        _verified(history.project, history.current)
        _verified(history.project, row["video"])
        for design in row.get("designs", []):
            _verified(history.project, design)
        history.append("accept", key, **_approval(row, args))
    return History(history.project, history.output, history.source, history.original).summary()


def _preview(history, args, plan, film, movie, bounds, selected, base, folder):
    project, start = history.project, bounds[0]
    key = uuid4().hex
    dest = folder.parent / key
    suffix = (
        ".mov"
        if (base.suffix.lower() == ".mov" or "yuva" in movie.fmt or movie.fmt.endswith(("12le", "16le")))
        else ".mp4"
    )
    candidate = folder / ("video" + suffix)
    if args.replace is not None:
        updates, receipt = _replacement(
            project, plan, args.replace, movie, {n - start for n in selected}, folder
        )
        details = dict(replacement=receipt, rendered_frames=0)
        active = selected
    else:
        updates, details, active = _native(history, args, plan, film, bounds, selected, folder, dest)
    changed = media.splice(base, movie, active, updates, candidate, args.box)
    if "sha256" in details.get("replacement", {}):
        _verified(project, details["replacement"])
    _verified(project, history.current)
    report = dict(
        parent=history.head,
        generation=history.generation,
        scene=args.scene,
        reason=args.reason,
        frames=ranges(selected, start),
        absolute_frames=ranges(selected),
        changed=ranges(changed, start),
        box=args.box,
        verified_unchanged=movie.frames - len(changed),
        audio_tracks=len(movie.audio),
        checks=_checks(plan, film, project),
        video=dict(
            path=(dest / candidate.name).relative_to(project).as_posix(),
            sha256=fingerprint(candidate),
            duration=history.original["duration"],
        ),
        **details,
    )
    # Only verified outputs are published. The journal commit decides which take is current.
    with TemporaryDirectory(dir=folder.parent) as staging:
        target = Path(staging)
        candidate.replace(target / candidate.name)
        for design in folder.glob("design-*.json"):
            design.replace(target / design.name)
        _write(target / "report.json", dict(revision=key, **report))
        return history.append("preview", key, staging=target, **report)


def run(project: Path, args):
    if project.is_symlink():
        raise ValueError("Expected a project without symlinks")
    project = project.resolve()
    history = History(project, *_source(project, args.output))
    if args.operation == "history":
        return dict(**history.summary(), events=history.events)
    if args.operation in ("accept", "discard", "undo"):
        return _decision(history, args)
    plan = load_plan(project)
    base = _verified(project, history.current)
    movie = media.inspect(base)
    film, scenes = windows(project, plan, movie)
    if args.operation == "status":
        return dict(
            **history.summary(),
            fps=str(movie.fps),
            total_frames=movie.frames,
            frame_origin=1,
            resolution=[movie.width, movie.height],
            checks=_checks(plan, film, project),
            scenes={
                k: dict(
                    first=a + 1,
                    last=b,
                    frames=b - a,
                    **({"original_design": f"{direct.ROOT}/{k}/design.json"} if film else {}),
                )
                for k, (a, b) in scenes.items()
            },
        )
    if args.scene not in scenes:
        raise ValueError("Unknown scene. See revise ID status")
    bounds = scenes[args.scene]
    selected = selection(bounds, args.frames, args.whole_scene)
    if args.operation == "preview" and args.box:
        movie.check_box(args.box)
    root = _path(project, "renders/revisions")
    root.mkdir(parents=True, exist_ok=True)
    ticket = reserve(project, "compose", label=f"revision:{args.operation}:{args.scene}")
    try:
        with TemporaryDirectory(dir=root) as tmp:
            folder = Path(tmp)
            if args.operation == "extract":
                media.extract(base, folder, sorted(selected), bounds[0])
                target = root / ("extract-" + uuid4().hex)
                folder.rename(target)
                return dict(
                    directory=target.relative_to(project).as_posix(),
                    frames=ranges(selected, bounds[0]),
                    scene=args.scene,
                    parent=history.head,
                )
            return _preview(history, args, plan, film, movie, bounds, selected, base, folder)
    finally:
        settle(project, ticket, cost=0, tokens=0)


def add_parser(sub):
    cmd = sub.add_parser("revise", help="Local scene and frame edits on a finished project")
    cmd.add_argument("project")
    actions = cmd.add_subparsers(dest="operation", required=True)
    for name in ("status", "history", "extract", "preview", "accept", "discard", "undo"):
        action = actions.add_parser(name)
        action.add_argument("--output", type=int, help="1-based output number for multi-export projects")
        if name in ("extract", "preview"):
            action.add_argument("--scene", required=True)
            scope = action.add_mutually_exclusive_group(required=True)
            scope.add_argument("--whole-scene", action="store_true")
            scope.add_argument("--frames", help="1-based scene-local frames, e.g. 2,5-8 inclusive")
        if name == "preview":
            edit = action.add_mutually_exclusive_group(required=True)
            edit.add_argument("--patch", help="JSON/YAML patch to a saved scene design")
            edit.add_argument("--design", help="One complete Direct or Director design")
            edit.add_argument("--replace", help="PNG, frame folder or matching clip under assets/")
            action.add_argument("--box", nargs=4, type=int, metavar=("X", "Y", "WIDTH", "HEIGHT"))
            action.add_argument("--reason", default="")
        if name in ("accept", "discard", "undo"):
            action.add_argument("revision")
        if name == "accept":
            action.add_argument("--observation", required=True, help="What changed on playback")
            action.add_argument("--human-approved", action="store_true")
            action.add_argument("--evidence", help="Fresh independent review JSON/YAML when scheduled")
