"""Project-local layout studies and frame proofs. No model, scoring or approval."""
from __future__ import annotations

from io import BytesIO
import json
from math import isfinite
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from typing import Annotated

from PIL import Image, ImageDraw, ImageOps
from pydantic import Field, model_validator

from lib.export_probe import probe_output
from lib.file_digest import fingerprint
from lib.production_plan import Contract, Name, Text, digest, load_plan

Box = Annotated[list[float], Field(min_length=4, max_length=4)]
Key = Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]


class Prop(Contract):
    job: Text
    design: Text
    support: Text
    z: int
    box: Box


class Beat(Contract):
    at: float = Field(ge=0)
    focus: Name
    action: Text
    cue: Text
    state: Text
    # Overrides persist. A null box takes a prop offstage.
    move: dict[Name, Box | None] = Field(default_factory=dict)


class Board(Contract):
    canvas: Annotated[list[int], Field(min_length=2, max_length=2)] = Field(
        default_factory=lambda: [1920, 1080])
    inference: Text
    world: Text
    shape_language: Text
    clearances: Text
    objects: dict[Name, Prop] = Field(min_length=1)
    beats: list[Beat] = Field(min_length=3, max_length=24)

    def poses(self):
        boxes = {name: prop.box for name, prop in self.objects.items()}
        for beat in self.beats:
            boxes.update(beat.move)
            yield beat, {name: box for name, box in boxes.items() if box is not None}

    @model_validator(mode="after")
    def check_blocking(self):
        w, h = self.canvas
        if min(w, h) < 1:
            raise ValueError("Use positive canvas dimensions")
        for prop in self.objects.values():
            if min(prop.box[2:]) <= 0:
                raise ValueError("Object dimensions must be positive")
        last = -1
        for beat, boxes in self.poses():
            if beat.at <= last or beat.move.keys() - self.objects.keys() or beat.focus not in boxes:
                raise ValueError("Use increasing times, declared props and a visible focus")
            last = beat.at
            for name, (x, y, width, height) in boxes.items():
                if (width <= 0 or height <= 0 or x >= w or y >= h or x + width <= 0 or y + height <= 0
                        or not isfinite(x + width + y + height)):
                    raise ValueError(f"{name} outside canvas at {beat.at}s; hide it with null")
        return self


class Study(Contract):
    proof: Key
    observations: list[Text]
    weakest: int = Field(ge=0)
    decision: Text
    previous: Key | None = None
    correction: Text | None = None


def layout_warnings(board):
    """Where to look, never an automatic verdict about occlusion or aesthetics."""
    for beat, boxes in board.poses():
        x, y, w, h = boxes[beat.focus]
        if min(x, y) < 0 or x+w > board.canvas[0] or y+h > board.canvas[1]:
            yield f"{beat.at:g}s: check cropped focus {beat.focus}"
        for name, (a, b, width, height) in boxes.items():
            if board.objects[name].z <= board.objects[beat.focus].z:
                continue
            if a <= x+w/2 <= a+width and b <= y+h/2 <= b+height:
                yield f"{beat.at:g}s: check {name} over the center of {beat.focus}"


def _frame(video, at):
    result = subprocess.run([
        "ffmpeg", "-nostdin", "-v", "error", "-protocol_whitelist", "file", "-ss", str(at),
        "-i", str(video), "-frames:v", "1", "-an", "-c:v", "png", "-f", "image2pipe", "-",
    ], capture_output=True, timeout=45)
    if result.returncode or not result.stdout:
        raise ValueError(f"No decoded frame at {at}s")
    return Image.open(BytesIO(result.stdout)).convert("RGB")


def _sheet(folder, board, video):
    cols = 3
    cell = (384, 216)
    height = 24 + cell[1] * (2 if video else 1)
    sheet = Image.new("RGB", (cell[0] * cols, height * ((len(board.beats) + 2) // cols)), "#161b28")
    for i, (beat, boxes) in enumerate(board.poses()):
        x, y = i % cols * cell[0], i // cols * height
        ImageDraw.Draw(sheet).text((x + 8, y + 4), f"{i}   {beat.at:g}s   {beat.focus}", fill="white")
        y += 24
        if video:
            frame = _frame(video, beat.at)
            frame.save(folder / f"{i}.png")
            tile = ImageOps.contain(frame, cell)
            sheet.paste(tile, (x + (cell[0] - tile.width) // 2, y + (cell[1] - tile.height) // 2))
            y += cell[1]
            tile = ImageOps.grayscale(tile).convert("RGB")
        else:
            scale = min(a / b for a, b in zip(cell, board.canvas))
            size = tuple(max(1, round(length * scale)) for length in board.canvas)
            tile = Image.new("RGB", size, "#ede9df")
        draw = ImageDraw.Draw(tile)
        sx, sy = tile.width / board.canvas[0], tile.height / board.canvas[1]
        for name in sorted(boxes, key=lambda k: board.objects[k].z):
            a, b, w, h = boxes[name]
            rect = (a*sx, b*sy, (a+w)*sx, (b+h)*sy)
            color = "#ff5324" if name == beat.focus else "#1879bc"
            draw.rectangle(rect, outline=color, width=3 if name == beat.focus else 1)
            draw.text((max(0, a*sx)+3, max(0, b*sy)+2), name, fill=color,
                      stroke_width=1, stroke_fill="white")
        sheet.paste(tile, (x + (cell[0] - tile.width) // 2, y + (cell[1] - tile.height) // 2))
    sheet.save(folder / "sheet.png")


def _local(project, path):
    resolved = (project / path).resolve()
    if not resolved.is_relative_to(project.resolve()):
        raise ValueError("Artwork files must stay inside the project")
    return resolved


def make_study(project: Path, data: dict, video: str | None = None, *, workflow=None, media_hash=None):
    plan = load_plan(project)
    source = _local(project, video) if video else None
    if source and plan.visual_process and not workflow:
        raise ValueError("Use visual ID proof VIDEO after completing the visual workflow")
    board = Board.model_validate(data)
    if not plan.authored:
        raise ValueError("Expected an authored Auto project")
    resolution = "%dx%d" % tuple(board.canvas)
    if plan.resolution and resolution != plan.resolution:
        raise ValueError("Design at the planned resolution")
    if source and not media_hash:
        info = probe_output(source)
        if info["resolution"] != resolution or board.beats[-1].at >= info["duration_seconds"]:
            raise ValueError("Check board dimensions and sample times against the actual export")
    elif plan.duration_seconds and board.beats[-1].at >= plan.duration_seconds:
        raise ValueError("Beat outside planned duration")
    root = _local(project, "artwork")
    root.mkdir(exist_ok=True)
    media = media_hash or (fingerprint(source) if source else None)
    with TemporaryDirectory(dir=root) as tmp:
        folder = Path(tmp)
        _sheet(folder, board, source)
        if source and not media_hash and fingerprint(source) != media:
            raise ValueError("Render changed during capture")
        record = {"board": board.model_dump(), "media": media,
                  "files": {f.name: fingerprint(f) for f in folder.iterdir()}}
        if workflow:
            record["workflow"] = workflow
        key = digest(record)
        target = _local(project, root / key)
        if not target.exists():
            (folder / "record.json").write_text(json.dumps(record, ensure_ascii=False), encoding="utf-8")
            folder.rename(target)
    read_study(project, key)
    return {"proof" if source else "blocking": key, "sheet": str(target / "sheet.png"),
            "inspect": list(layout_warnings(board)),
            "frames": [str(target / f"{i}.png") for i in range(len(board.beats))] if source else []}


def read_study(project, key):
    root = _local(project, Path("artwork") / key)
    record = json.loads(_local(project, root / "record.json").read_text(encoding="utf-8"))
    if not isinstance(record, dict) or digest(record) != key:
        raise ValueError("Artwork receipt changed")
    board = Board.model_validate(record["board"])
    expected = {"sheet.png"}
    if record["media"]:
        expected.update(f"{i}.png" for i in range(len(board.beats)))
    if set(record["files"]) != expected or any(
        fingerprint(_local(project, root / name)) != record["files"][name] for name in expected
    ):
        raise ValueError("Artwork frames changed")
    return record


def verify_studies(project, outputs, studies):
    """Bind each export to the author’s frame study without inferring quality."""
    if not isinstance(studies, dict) or set(studies) != {o["path"] for o in outputs.values()}:
        raise ValueError("Submit artwork for every export using its exact output path")
    plan = load_plan(project)
    if plan.direct:
        from lib.direct import verify_delivery
        return verify_delivery(project, plan, outputs, studies)
    if plan.visual_process:
        from lib.visual_workflow import verify_film
        return verify_film(project, plan, outputs, studies)
    sample_times = {}
    for output in outputs.values():
        record = verify_one(project, output, Study.model_validate(studies[output["path"]]))
        sample_times[output["path"]] = [beat["at"] for beat in record["board"]["beats"]]
    return sample_times


def verify_one(project, output, study):
    record = read_study(project, study.proof)
    beats = record["board"]["beats"]
    if record["media"] != output["sha256"]:
        raise ValueError("Artwork proof does not match the actual export")
    if len(study.observations) != len(beats) or study.weakest >= len(beats):
        raise ValueError("Observe every sampled frame and identify the weakest index")
    if bool(study.previous) != bool(study.correction):
        raise ValueError("A correction needs both the previous proof and the change")
    if study.previous:
        prior = read_study(project, study.previous)
        at = beats[study.weakest]["at"]
        match = next((i for i, b in enumerate(prior["board"]["beats"]) if b["at"] == at), None)
        if (not prior["media"] or prior["media"] == record["media"] or match is None
                or prior["files"][f"{match}.png"] == record["files"][f"{study.weakest}.png"]):
            raise ValueError("Compare the repaired instant against a different render at the same time")
    return record
