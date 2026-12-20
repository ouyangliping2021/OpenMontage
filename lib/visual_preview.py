"""A single project-local rehearsal before scaling up original Auto visuals.

The host inspects the clip. Python checks the evidence, not aesthetic quality.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Literal
from uuid import uuid4

from pydantic import Field, model_validator

from lib.checkpoint import CheckpointValidationError, get_next_stage
from lib.execution_limits import _entries, _event, _journal
from lib.export_probe import probe_output
from lib.file_digest import fingerprint
from lib.material_inventory import approved_media_digest
from lib.production_plan import Contract, Plan, Text, VisualDirection, digest
from lib.visual_review import AUTHORED, visual_tests

# Design and data preparation can happen before the first physical shot.
MAKE = {"feasibility_test", "images", "video", "animation", "world", "motion"}
GUIDE = AUTHORED | {"scenes", "type", "feasibility_test", "compose", "shot_slots", "caption_layout"}


def preview_stage(plan: Plan) -> str | None:
    if plan.mode != "auto" or plan.level == "lite":
        return None
    if not plan.visual_direction and not any(AUTHORED.intersection(s.skills) for s in plan.steps):
        return None
    return next((s.name for s in plan.steps if MAKE.intersection(s.skills)), "compose")


class Trial(Contract):
    clip: Text
    times: list[float] = Field(min_length=2, max_length=2)
    observations: VisualDirection
    decision: Literal["use", "revise"]
    change: Text | None = None

    @model_validator(mode="after")
    def check_trial(self):
        if not 0 <= self.times[0] < self.times[1]:
            raise ValueError("Inspect two different times in playback order")
        if self.decision == "revise" and not self.change:
            raise ValueError("Name the smallest change to try")
        return self


def _clip(project: Path, name: str) -> Path:
    root = project.resolve() / "previews"
    path = (project / name).resolve()
    if not path.is_relative_to(root) or not path.is_file():
        raise CheckpointValidationError("Use a local clip inside the project's previews/ directory")
    return path


def _scope(project, marker):
    return digest([marker["plan_id"], approved_media_digest(project)])


def _state(project, marker):
    if not (project / "execution.sqlite3").exists():
        return {"state": "needed"}
    with _journal(project, readonly=True) as db:
        trials = _entries(db, "visual_preview")
        if not trials:
            return {"state": "needed"}
        row = trials[-1]
        # A new final visual rejection needs a new rehearsal. Audio-only fixes reuse it.
        failures = _visual_failures(db)
    if row["scope"] != _scope(project, marker) or row["failures"] != failures:
        return {"state": "stale"}
    if row["state"] == "revise":
        return row
    try:
        if fingerprint(_clip(project, row["clip"])) != row["sha256"]:
            return {"state": "stale"}
    except (OSError, CheckpointValidationError):
        return {"state": "stale"}
    return row


def _visual_failures(db):
    return sum(any(k.startswith("visual_") for k in f["issues"]) for f in _entries(db, "failure"))


def assignment(project, marker, stage, skills, plan, *, unit=False):
    """Only the working director needs rehearsal notes. Never send them to a blind viewer."""
    first = marker.get("visual_preview_stage")
    if not first or ((unit or stage != "compose") and not GUIDE.intersection(skills)):
        return {}
    # Planning and individual craft units get decisions, not the final review rubric.
    guidance = {}
    if stage != "compose" or unit:
        guidance["visual_direction"] = {
            key.removeprefix("visual_"): check["test"] for key, check in visual_tests(plan).items()
        }
    row = _state(project, marker)
    if (row["state"] == "needed" and stage not in (first, "compose")
            and not (MAKE | {"code", "hyperframes", "remotion"}).intersection(skills)):
        return guidance
    info = {"stage": first, "state": row["state"]}
    if row["state"] == "ready":
        info.update(clip=row["clip"], reuse=row["observations"])
    else:
        info["next"] = row.get("change") or (
            "Plan focal subject, camera change and text hierarchy. Test the riskiest beat muted at "
            "phone width in previews/ before full production. Record with lib.production preview."
        )
    return {**guidance, "visual_preview": info}


def record_preview(project: Path, data: dict) -> dict:
    marker = json.loads((project / "project.json").read_text())
    stage = get_next_stage(project.parent, project.name)
    if not marker.get("visual_preview_stage") or not stage:
        raise ValueError("No visual rehearsal scheduled")
    cp = project / f"checkpoint_{stage}.json"
    active = cp.is_file() and json.loads(cp.read_text())["status"] == "in_progress"
    if not active:
        raise ValueError("Start the current step before recording a rehearsal")
    trial = Trial.model_validate(data)
    path = _clip(project, trial.clip)
    if trial.times[-1] >= probe_output(path)["duration_seconds"]:
        raise ValueError("Preview times must be inside the clip")
    row = {**trial.model_dump(), "stage": stage, "scope": _scope(project, marker),
           "sha256": fingerprint(path), "state": "ready" if trial.decision == "use" else "revise"}
    with _journal(project) as db:
        row["failures"] = _visual_failures(db)
        rows = _entries(db, "visual_preview")
        if rows and rows[-1] == row:
            return {"state": row["state"], "clip": trial.clip}
        if rows and rows[-1]["sha256"] == row["sha256"] and (
            rows[-1]["state"] == "revise" or rows[-1]["failures"] != row["failures"]
        ):
            raise ValueError("Inspect a changed preview before continuing")
        _event(db, uuid4().hex, "visual_preview", row)
        if trial.decision == "revise":
            # Same revision ceiling as other failures. Never dispatch a retry here.
            _event(db, uuid4().hex, "failure", {
                "stage": stage, "target": stage, "issues": [], "round": 0, "kind": "visual_preview",
            })
    return {"state": row["state"], "clip": trial.clip}


def require_preview(project, marker):
    row = _state(project, marker)
    if row["state"] != "ready":
        raise CheckpointValidationError(
            f"Visual preview {row['state']}. Inspect a short clip and run python -m lib.production preview "
            f"{project.name} FILE.yaml before full rendering."
        )
    return digest(row)


def guard_render(project, marker, tool, inputs):
    """Block production calls before estimation, reservation or a provider/cache lookup."""
    if not marker.get("visual_preview_stage"):
        return
    op = inputs.get("operation")
    render = (
        tool.name == "video_compose" and op in {"render", "remotion_render", "compose", "encode"}
        or tool.name == "hyperframes_compose" and op in {"render", "render_existing"}
        or tool.name == "blender_world" and op == "render_animation"
        or tool.name == "math_animate"
        or tool.capability in {"image_generation", "video_generation", "3d_asset_generation"}
        and tool.tier != "source" and op != "rank"
    )
    if not render:
        return
    output = inputs.get("output_path")
    if output and Path(output).resolve().is_relative_to(project.resolve() / "previews"):
        return
    require_preview(project, marker)
