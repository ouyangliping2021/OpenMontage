"""Checkpoint writer/reader for pipeline state persistence.

Each stage writes a checkpoint after completion. The orchestrator uses
checkpoints to resume pipelines and to present state at human checkpoints.
"""

from __future__ import annotations

import json
from functools import lru_cache
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

import jsonschema

from schemas.validation import validate as validate_schema

from lib.production_plan import PLAN, Plan, digest, load_plan, step_for
from schemas.artifacts import ARTIFACT_NAMES, validate_artifact


def get_pipeline_stages(pipeline_type: str | None, project: Path | None = None) -> list[str]:
    """Resolve the stage order from the frozen Auto plan."""
    if pipeline_type != "auto" or project is None:
        raise CheckpointValidationError("An Auto project and its plan are required")
    return [step.name for step in load_plan(project).steps]


CHECKPOINT_SCHEMA_PATH = (
    Path(__file__).resolve().parent.parent
    / "schemas"
    / "checkpoints"
    / "checkpoint.schema.json"
)

# Canonical project root. Checkpoints, artifacts, and the project marker all
# live under PROJECTS_DIR/<project_id>/ — this is the location the Backlot
# board watches. Callers may still pass a different pipeline_dir (tests do),
# but production runs should use the default.
from lib.paths import PROJECTS_DIR  # noqa: E402  (single source of truth)

PROJECT_MARKER_FILENAME = "project.json"
HISTORY_DIRNAME = "history"


class CheckpointValidationError(ValueError):
    """Raised when a checkpoint or its canonical artifacts are invalid."""


def _validate_style_playbook(style_playbook: str | None) -> None:
    """Fail closed when a checkpoint names a visual identity that cannot load."""

    if style_playbook is None:
        return
    try:
        from styles.playbook_loader import list_playbooks, load_playbook

        load_playbook(style_playbook)
    except Exception as exc:
        try:
            available = list_playbooks()
        except Exception:
            available = []
        raise CheckpointValidationError(
            f"Unknown or invalid style_playbook {style_playbook!r}. "
            f"Available playbooks: {available}. Underlying error: {exc}"
        ) from exc


@lru_cache(maxsize=1)
def _load_checkpoint_schema() -> dict[str, Any]:
    with open(CHECKPOINT_SCHEMA_PATH, encoding="utf-8") as f:
        return json.load(f)


def _validate_artifacts_for_stage(
    artifacts: dict[str, Any],
) -> None:
    for artifact_name, artifact_data in artifacts.items():
        if artifact_name not in ARTIFACT_NAMES:
            continue
        if not isinstance(artifact_data, dict):
            raise CheckpointValidationError(
                f"Artifact {artifact_name!r} must be a JSON object matching its schema"
            )
        try:
            validate_artifact(artifact_name, artifact_data)
        except Exception as exc:
            raise CheckpointValidationError(
                f"Artifact {artifact_name!r} failed schema validation: {exc}"
            ) from exc


def validate_checkpoint(checkpoint: dict[str, Any], *, project: Path | None = None) -> None:
    """Validate the checkpoint against its frozen Auto plan and artifact schemas."""
    _validate_checkpoint(checkpoint, project)


def _validate_checkpoint(checkpoint, project, specs=None):
    stage = checkpoint.get("stage")
    status = checkpoint.get("status")
    artifacts = checkpoint.get("artifacts")
    pipeline_type = checkpoint.get("pipeline_type")

    if specs is None:
        valid_stages = set(get_pipeline_stages(pipeline_type, project))
    else:
        valid_stages = specs.keys()

    if not isinstance(stage, str) or stage not in valid_stages:
        raise CheckpointValidationError(
            f"Invalid stage: {stage!r} for pipeline {pipeline_type!r}. "
            f"Valid stages: {sorted(valid_stages)}"
        )
    if not isinstance(status, str):
        raise CheckpointValidationError(f"Invalid status: {status!r}")
    if not isinstance(artifacts, dict):
        raise CheckpointValidationError("Checkpoint artifacts must be a dictionary")

    _validate_artifacts_for_stage(artifacts)
    if status in {"completed", "awaiting_human"}:
        spec = specs[stage] if specs else step_for(project, pipeline_type, stage)
        if set(artifacts) - set(spec["produces"]) - {"decision_log"}:
            raise CheckpointValidationError("Undeclared step output")
        for key in spec["produces"]:
            if key not in artifacts or artifacts[key] in (None, "", [], {}):
                raise CheckpointValidationError(f"Missing output {key} from {stage}")
        if "scene_plan" in artifacts and spec.get("artwork", {}).get("per_scene"):
            from lib.visual_workflow import timeline
            try:
                timeline(artifacts["scene_plan"], load_plan(project))
            except ValueError as exc:
                raise CheckpointValidationError(str(exc)) from exc
        if stage == "research":
            from lib.material_inventory import validate_findings
            validate_findings(project, artifacts["evidence_notes"])

    try:
        validate_schema(instance=checkpoint, schema=_load_checkpoint_schema())
    except jsonschema.ValidationError as exc:
        raise CheckpointValidationError(f"Checkpoint failed schema validation: {exc.message}") from exc


def _checkpoint_path(pipeline_dir: Path, project_id: str, stage: str) -> Path:
    return pipeline_dir / project_id / f"checkpoint_{stage}.json"


def _read_json_object(path: Path) -> dict[str, Any]:
    try:
        marker = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return marker if isinstance(marker, dict) else {}


def init_project(
    project_id: str,
    *,
    title: str,
    pipeline_type: str | None = None,
    production_plan: dict | Plan | None = None,
    pipeline_dir: Optional[Path] = None,
    style_playbook: Optional[str] = None,
    series: Optional[str] = None,
    simulation: bool = False,
) -> Path:
    """Initialize a project workspace with the canonical layout + marker file.

    Creates projects/<project_id>/ with the standard subdirectories and writes
    project.json — the marker the Backlot board uses to render a project's
    identity and stage rail before the first checkpoint exists.

    ``series`` optionally groups several projects (episodes of one show) into
    a single section of the Backlot library. Projects stay flat on disk.

    Idempotent: re-running preserves the original created_at and merges fields.
    Returns the project directory.
    """
    plan = None
    if production_plan is not None:
        plan = Plan.model_validate(production_plan.model_dump() if isinstance(production_plan, Plan) else production_plan)
        if simulation or pipeline_type and pipeline_type != plan.mode:
            raise CheckpointValidationError("Plan conflicts with pipeline type or simulation")
        plan.materials = [str(Path(src).resolve()) for src in plan.materials]
        pipeline_type = plan.mode
    if pipeline_type != "auto" or simulation:
        raise CheckpointValidationError("An Auto production plan is required")
    if not project_id or project_id in {".", ".."} or Path(project_id).name != project_id:
        raise CheckpointValidationError("Supply a valid project ID and Auto production plan")
    _validate_style_playbook(style_playbook)
    base = pipeline_dir or PROJECTS_DIR
    project_dir = base / project_id
    marker_path = project_dir / PROJECT_MARKER_FILENAME
    marker = _read_json_object(marker_path)

    if marker_path.exists():
        saved = load_plan(project_dir)
        if pipeline_type != saved.mode or plan and plan != saved:
            raise CheckpointValidationError("Production plan is frozen. Use a new project ID for changed goals.")
    elif plan is None or any(project_dir.glob("checkpoint_*.json")):
        raise CheckpointValidationError("A new Auto project needs its own production plan")
    else:
        from lib.production_policy import preflight_plan
        preflight_plan(plan)
        project_dir.mkdir(parents=True, exist_ok=True)
        data = plan.model_dump()
        with (project_dir / PLAN).open("x", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        marker.update(plan_id=digest(data), review_mode="multi-agent", creative_review_required=plan.final_review)
    for sub in (
        "artifacts",
        "assets/images",
        "assets/video",
        "assets/audio",
        "assets/music",
        "renders",
    ):
        (project_dir / sub).mkdir(parents=True, exist_ok=True)

    marker.setdefault("version", "1.0")
    marker.setdefault("created_at", datetime.now(timezone.utc).isoformat())
    marker["project_id"] = project_id
    marker["title"] = title
    marker["pipeline_type"] = pipeline_type
    if style_playbook is not None:
        marker["style_playbook"] = style_playbook
    if series is not None:
        marker["series"] = series

    with open(marker_path, "w", encoding="utf-8") as f:
        json.dump(marker, f, indent=2)

    return project_dir


def _stage_requires_approval(pipeline_type: Optional[str], stage: str, project: Path | None = None) -> Optional[bool]:
    return step_for(project, pipeline_type, stage)["human_approval_default"]


def _enforce_stage_prerequisites(
    pipeline_dir: Path,
    project_id: str,
    pipeline_type: str | None,
    stage: str,
    status: str,
    *,
    reviewing_failure: bool = False,
) -> dict[str, dict]:
    """Return validated predecessor artifacts for advancing or reviewing a stage.

    ``in_progress`` and failure heartbeats remain writable so an operator can
    inspect or resume a broken run. A creative send-back also changes
    stage state, so it requires the same approved inputs as a completion.
    """

    if status not in {"awaiting_human", "completed"} and not reviewing_failure:
        return {}

    project = pipeline_dir / project_id
    stages = get_pipeline_stages(pipeline_type, project)
    if stage not in stages:
        return {}

    inputs = {}
    incomplete: list[str] = []
    unapproved: list[str] = []
    for predecessor in stages[: stages.index(stage)]:
        path = _checkpoint_path(pipeline_dir, project_id, predecessor)
        if not path.exists():
            incomplete.append(predecessor)
            continue
        try:
            with open(path, encoding="utf-8") as handle:
                checkpoint = json.load(handle)
            validate_checkpoint(checkpoint, project=project)
        except (OSError, json.JSONDecodeError, CheckpointValidationError):
            incomplete.append(predecessor)
            continue
        if (
            checkpoint.get("project_id") != project_id
            or checkpoint.get("pipeline_type") != pipeline_type
            or checkpoint.get("stage") != predecessor
        ):
            incomplete.append(predecessor)
            continue
        if checkpoint.get("status") != "completed":
            incomplete.append(predecessor)
            continue
        if _stage_requires_approval(pipeline_type, predecessor, project) and not checkpoint.get(
            "human_approved"
        ):
            unapproved.append(predecessor)
        _verify_stage(project, checkpoint, inputs)
        inputs[predecessor] = checkpoint["artifacts"]

    if incomplete or unapproved:
        details = []
        if incomplete:
            details.append(f"incomplete or missing: {incomplete}")
        if unapproved:
            details.append(f"completed without required approval: {unapproved}")
        raise CheckpointValidationError(
            f"PREREQUISITE VIOLATION: stage {stage!r} cannot advance; "
            + "; ".join(details)
            + f". Pipeline order: {stages}."
        )
    return inputs


def _local_record(project, stage, artifacts, plan=None, *, prepare=False):
    plan = plan or load_plan(project)
    parents = [_read_json_object(project / f"checkpoint_{name}.json").get("review", {}).get("packet_id")
               for name in plan.parents(stage)]
    frozen = _read_json_object(project / PLAN)
    payload = [frozen, stage, parents, artifacts]
    if plan.directed and stage == plan.visual_stage and stage != "compose":
        from lib.visual_workflow import build_token
        payload.append(build_token(project, plan, artifacts))
    if stage == "compose" and plan.local_delivery:
        from lib.export_probe import export_records
        from lib.material_inventory import approved_media_digest, verify_materials

        if plan.materials:
            verify_materials(project, plan)
            payload.append(approved_media_digest(project))
        outputs = export_records(project, artifacts, probe_plan=plan if prepare else None)
        payload.append(outputs)
        if plan.authored:
            from lib.artwork import verify_studies
            studies = artifacts["render_report"].get("metadata", {}).get("artwork")
            try:
                verify_studies(project, outputs, studies)
            except (ValueError, OSError, KeyError) as exc:
                raise CheckpointValidationError(f"Invalid artwork: {exc}") from exc
    return {"kind": "local", "packet_id": digest(payload)}


def _verify_stage(project, checkpoint, inputs, *, plan=None, spec=None):
    from lib.independent_review import StageReview
    stage = checkpoint["stage"]
    if checkpoint.get("status") in {"completed", "awaiting_human"}:
        from lib.units import check_units
        check_units(project, stage)
    pipeline = checkpoint["pipeline_type"]
    if (spec or step_for(project, pipeline, stage))["review"] == "local":
        if checkpoint.get("review") != _local_record(project, stage, checkpoint["artifacts"], plan):
            raise CheckpointValidationError("Local stage content changed")
        return None
    return StageReview(project, stage).verify(checkpoint, inputs)


def _check_creative_review(
    strategy: dict, artifacts: dict, *, advancing: bool, stages: list[str]
) -> str | None:
    """Verify the agent's verdict and evidence. Never infer quality from a probe."""
    review = artifacts.get("final_review", {})
    check = review.get("checks", {}).get("creative_strength")
    if not check:
        raise CheckpointValidationError("Missing final_review.checks.creative_strength")
    if any(check[key] != strategy[key] for key in ("core_strength", "success_test")):
        raise CheckpointValidationError("Review must use the approved core_strength and success_test")

    outputs = artifacts.get("render_report", {}).get("outputs", [])
    durations = {item["path"]: item["duration_seconds"] for item in outputs}
    if review["output_path"] not in durations:
        raise CheckpointValidationError("Review output_path must match the render_report")
    observed = set()
    for item in check["evidence"]:
        path = item["output_path"]
        if path not in durations or not 0 <= item["at_seconds"] < durations[path]:
            raise CheckpointValidationError("Creative evidence must point inside a reported output")
        observed.add(path)

    verdict = check["verdict"]
    if advancing:
        if review["status"] != "pass" or verdict != "holds":
            raise CheckpointValidationError("Delivery requires a passing review and a core strength that holds")
        checks = review["checks"]
        promise = checks["promise_preservation"]
        if (
            not checks["technical_probe"].get("valid_container")
            or not checks["visual_spotcheck"].get("frames_sampled")
            or not promise.get("delivery_promise_honored")
            or promise.get("silent_downgrade_detected")
        ):
            raise CheckpointValidationError("Creative success cannot override failed or missing render checks")
        if observed != durations.keys():
            raise CheckpointValidationError("Creative evidence is required for every output")
        if review.get("recommended_action", "present_to_user") != "present_to_user":
            raise CheckpointValidationError("Resolve the recommended revision before delivery")
        return None

    if review["status"] == "pass" or review.get("recommended_action") == "present_to_user":
        raise CheckpointValidationError("A failed compose review cannot recommend delivery")
    if verdict == "holds":  # A technical failure may still block a strong treatment.
        return None

    target = check["return_to"]
    if not {"proposal", "idea"}.intersection(stages):
        if target not in stages:
            raise CheckpointValidationError("Unknown revision target")
        return target
    plan = "proposal" if "proposal" in stages else "idea"
    execution = stages[stages.index(plan) + 1 : stages.index("compose") + 1]
    allowed = [plan] if verdict == "strategy_gap" else execution
    if target not in allowed:
        raise CheckpointValidationError(f"{verdict} requires return_to in {allowed}")
    return target


def _archive_revision_stages(
    project_dir: Path, stages: list[str], target: str, *, keep: str
) -> None:
    """Retire stale approvals, keeping the current review active as feedback.

    Move downstream first, so reopening a stage cannot leave later approvals
    in force. Unlike best-effort version copies these moves must succeed.
    """
    history = project_dir / HISTORY_DIRNAME
    history.mkdir(exist_ok=True)
    affected = load_plan(project_dir).affected(target) if (project_dir / PLAN).exists() else set(stages)
    for name in reversed(stages[stages.index(target):]):
        if name == keep or name not in affected:
            continue
        path = project_dir / f"checkpoint_{name}.json"
        if path.exists():
            # A send-back invalidates the previous verdict too. Otherwise an
            # unchanged upstream file could replay its old independent pass.
            review = _read_json_object(path).get("review") or {}
            if review.get("packet_id") and isinstance(review.get("round"), int):
                attempt = project_dir / "reviews" / name / str(review["round"])
                if attempt.is_dir():
                    (attempt / "retired").touch()
            stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
            path.rename(history / f"checkpoint_{name}_{stamp}.json")


def _archive_superseded_checkpoint(path: Path, stage: str) -> None:
    """Copy an existing checkpoint into history/ before it is overwritten.

    Preserves the full run record: stage re-runs (script v1 → v2) and gate
    transitions (awaiting_human → completed) remain reconstructable. Repeated
    in_progress refreshes are NOT archived — they are partial-progress
    heartbeats, not versions.

    Archiving is best-effort and must never crash a checkpoint write: the
    Backlot watcher may hold the file open (Windows denies renames of open
    files), so we copy rather than move, and swallow archival I/O failures.
    """
    if not path.exists():
        return
    try:
        with open(path, encoding="utf-8") as f:
            existing = json.load(f)
    except (json.JSONDecodeError, OSError):
        existing = {}
    if existing.get("status") == "in_progress":
        return

    try:
        import shutil
        stamp = str(existing.get("timestamp", ""))
        safe_stamp = "".join(c for c in stamp if c.isalnum()) or f"{path.stat().st_mtime_ns}"
        history_dir = path.parent / HISTORY_DIRNAME
        history_dir.mkdir(parents=True, exist_ok=True)
        target = history_dir / f"checkpoint_{stage}_{safe_stamp}.json"
        if target.exists():
            target = history_dir / f"checkpoint_{stage}_{safe_stamp}_{path.stat().st_mtime_ns}.json"
        shutil.copyfile(path, target)
    except OSError:
        import logging
        logging.getLogger(__name__).warning(
            "Could not archive superseded checkpoint %s to history/", path
        )


def _decision_log_path(pipeline_dir: Path, project_id: str) -> Path:
    return pipeline_dir / project_id / "decision_log.json"


def _merge_decision_log(
    pipeline_dir: Path, project_id: str, new_log: dict[str, Any]
) -> None:
    """Append new decisions to the project-level decision log.

    Each stage may produce decisions. This function merges them into a
    single cumulative file so reviewers and the bench can inspect the
    full audit trail.
    """
    path = _decision_log_path(pipeline_dir, project_id)
    if path.exists():
        with open(path, encoding="utf-8") as f:
            existing = json.load(f)
    else:
        existing = {
            "version": "1.0",
            "project_id": project_id,
            "decisions": [],
        }

    existing_ids = {d["decision_id"] for d in existing.get("decisions", [])}
    for decision in new_log.get("decisions", []):
        if decision.get("decision_id") not in existing_ids:
            existing["decisions"].append(decision)

    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(existing, f, indent=2)


def write_checkpoint(
    pipeline_dir: Path,
    project_id: str,
    stage: str,
    status: str,
    artifacts: dict[str, Any],
    *,
    pipeline_type: Optional[str] = None,
    style_playbook: Optional[str] = None,
    checkpoint_policy: str = "guided",
    human_approval_required: bool = False,
    human_approved: bool = False,
    review: Optional[dict] = None,
    cost_snapshot: Optional[dict] = None,
    error: Optional[str] = None,
    metadata: Optional[dict] = None,
) -> Path:
    """Write a stage checkpoint.

    A failed review carrying a send-back archives affected stages so resume
    and approval checks use the same active stages.
    """
    # Backfill identity fields from the project marker so omitted kwargs
    # cannot bypass either gate enforcement or style validation.
    marker = _read_json_object(pipeline_dir / project_id / PROJECT_MARKER_FILENAME)
    project = pipeline_dir / project_id
    frozen = load_plan(project)
    if pipeline_type and pipeline_type != frozen.mode:
        raise CheckpointValidationError("Pipeline does not match multi-agent project")
    pipeline_type = frozen.mode
    if not style_playbook and marker.get("style_playbook"):
        style_playbook = marker["style_playbook"]
    _validate_style_playbook(style_playbook)

    valid_stages = set(get_pipeline_stages(pipeline_type, project))
    if stage not in valid_stages:
        raise ValueError(
            f"Invalid stage: {stage!r} for pipeline {pipeline_type!r}. "
            f"Valid stages: {sorted(valid_stages)}"
        )

    # --- Gate enforcement (GI-4) ---
    # The pipeline manifest is the binding source of truth for whether a stage
    # gates on human approval; a caller may gate MORE strictly (e.g. a
    # manual_all checkpoint policy) but never less. A gated stage can only be
    # written "completed" with explicit evidence of approval
    # (human_approved=True). Skipping a gate is a hard error.
    #
    # Enforcement happens at write time only: pre-existing checkpoints written
    # before gating (or by hand) still read as completed — deliberate
    # back-compat so in-flight and legacy projects keep resuming.
    spec = step_for(project, pipeline_type, stage)
    local = spec.get("review") == "local"
    if status in {"in_progress", "completed", "awaiting_human"}:
        from lib.execution_limits import check_start
        check_start(project, stage, resume=status != "in_progress")
    if status == "in_progress":
        _enforce_stage_prerequisites(pipeline_dir, project_id, pipeline_type, stage, "completed")
        if spec.get("artwork", {}).get("role") == "director":
            from lib.visual_workflow import start_director
            start_director(project, load_plan(project))
    manifest_gate = spec["human_approval_default"]
    gated = bool(manifest_gate) or human_approval_required
    if gated:
        human_approval_required = True
        if status == "completed" and not human_approved:
            gate_source = (
                f"human_approval_default: true in the {pipeline_type!r} manifest"
                if manifest_gate
                else "human_approval_required=True was passed by the caller"
            )
            raise CheckpointValidationError(
                f"GATE VIOLATION: stage {stage!r} requires human approval "
                f"({gate_source}) but status='completed' was written without "
                f"human_approved=True. Correct protocol: write "
                f"status='awaiting_human', present the artifact summary to the "
                f"user, END YOUR TURN, and only after the user approves "
                f"re-write with status='completed', human_approved=True."
            )

    checkpoint = {
        "version": "1.0",
        "project_id": project_id,
        "pipeline_type": pipeline_type,
        "stage": stage,
        "status": status,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "checkpoint_policy": checkpoint_policy,
        "human_approval_required": human_approval_required,
        "human_approved": human_approved,
        "artifacts": artifacts,
    }
    if style_playbook is not None:
        checkpoint["style_playbook"] = style_playbook
    if review is not None:
        checkpoint["review"] = review
    if cost_snapshot is not None:
        checkpoint["cost_snapshot"] = cost_snapshot
    if error is not None:
        checkpoint["error"] = error
    if metadata is not None:
        checkpoint["metadata"] = metadata

    # Merge decision_log: if this checkpoint carries new decisions,
    # append them to the project-level decision log file, then write the
    # reference back into relevant artifacts so downstream consumers can find it.
    if "decision_log" in artifacts and isinstance(artifacts["decision_log"], dict):
        log_ref = str(_decision_log_path(pipeline_dir, project_id))

        # Write decision_log_ref into proposal_packet and render_report
        # artifacts if they are present in this checkpoint.
        for artifact_key in ("proposal_packet", "render_report"):
            if artifact_key in artifacts and isinstance(artifacts[artifact_key], dict):
                plan_or_top = artifacts[artifact_key]
                # proposal_packet stores it under production_plan
                if artifact_key == "proposal_packet":
                    plan = plan_or_top.get("production_plan")
                    if isinstance(plan, dict):
                        plan["decision_log_ref"] = log_ref
                else:
                    plan_or_top["decision_log_ref"] = log_ref

    if local and review is not None:
        raise CheckpointValidationError("Local stages do not accept agent verdicts")
    validate_checkpoint(checkpoint, project=project)

    advancing = status in {"completed", "awaiting_human"}
    if local and advancing:
        review = checkpoint["review"] = _local_record(project, stage, artifacts, prepare=True)
    independent_final = stage == "compose" and spec.get("review") not in {"local", "blind"}
    reviewing_render = (
        independent_final and status == "failed"
        and "creative_strength" in artifacts.get("final_review", {}).get("checks", {})
    )
    reviewing_failure = reviewing_render or (status == "failed" and review is not None)
    inputs = _enforce_stage_prerequisites(
        pipeline_dir, project_id, pipeline_type, stage, status,
        reviewing_failure=reviewing_failure,
    )
    target = None
    if independent_final and (advancing or reviewing_render):
        _check_creative_review(
            frozen.model_dump(), artifacts, advancing=advancing, stages=[step.name for step in frozen.steps],
        )
    if advancing or reviewing_failure:
        target = _verify_stage(project, checkpoint, inputs)

    path = _checkpoint_path(pipeline_dir, project_id, stage)
    path.parent.mkdir(parents=True, exist_ok=True)
    previous = _read_json_object(path) if path.exists() else {}
    if status == "completed" and (gated or previous.get("status") == "awaiting_human"):
        if (previous.get("status") not in {"awaiting_human", "completed"}
                or previous.get("artifacts") != artifacts or previous.get("review") != review or not human_approved):
            raise CheckpointValidationError("Approve exactly the submitted work after the human gate")
    # Do not persist decisions from rejected gate or review transitions.
    if "decision_log" in artifacts and isinstance(artifacts["decision_log"], dict):
        _merge_decision_log(pipeline_dir, project_id, artifacts["decision_log"])
    if previous.get("status") == "completed" and (status != "completed" or previous.get("review") != review):
        # Reopening a completed stage also invalidates any downstream approvals.
        target = target or stage
    # Serialize to a temp file first so a mid-write failure (disk full,
    # unserializable metadata) can never leave the stage with a truncated
    # current checkpoint; then archive the superseded file and swap in the
    # new one atomically.
    tmp_path = path.with_suffix(".json.tmp")
    with open(tmp_path, "w", encoding="utf-8") as f:
        json.dump(checkpoint, f, indent=2)
    # Preserve run history: a superseded completed/awaiting_human checkpoint
    # is copied to history/ (stage versioning, gate audit trail, replay).
    _archive_superseded_checkpoint(path, stage)
    import os
    os.replace(tmp_path, path)
    if target:
        _archive_revision_stages(path.parent, get_pipeline_stages(pipeline_type, project), target, keep=stage)
    if status == "failed":
        from lib.execution_limits import note_failure
        note_failure(project, checkpoint)

    return path


def read_checkpoint(
    pipeline_dir: Path, project_id: str, stage: str
) -> Optional[dict[str, Any]]:
    """Read a checkpoint file. Returns None if not found."""
    return _read_checkpoint(pipeline_dir / project_id, stage)


def _read_checkpoint(project, stage, plan=None, specs=None):
    path = _checkpoint_path(project.parent, project.name, stage)
    if not path.exists():
        return None
    with open(path, encoding="utf-8") as f:
        checkpoint = json.load(f)
    if plan and checkpoint.get("pipeline_type") != plan.mode:
        raise CheckpointValidationError("Production mode mismatch")
    _validate_checkpoint(checkpoint, project, specs)
    return checkpoint


def get_latest_checkpoint(
    pipeline_dir: Path, project_id: str
) -> Optional[dict[str, Any]]:
    """Find the most recent checkpoint for a project (by file mtime)."""
    project_dir = pipeline_dir / project_id
    if not project_dir.exists():
        return None

    checkpoints = sorted(
        project_dir.glob("checkpoint_*.json"),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    if not checkpoints:
        return None

    with open(checkpoints[0], encoding="utf-8") as f:
        checkpoint = json.load(f)
    validate_checkpoint(checkpoint, project=pipeline_dir / project_id)
    return checkpoint


def get_completed_stages(
    pipeline_dir: Path, project_id: str, pipeline_type: str | None = None
) -> list[str]:
    """Return the verified consecutive approvals of this project's Auto plan."""
    project = pipeline_dir / project_id
    plan = load_plan(project)
    if pipeline_type is not None and pipeline_type != plan.mode:
        raise CheckpointValidationError("Production mode mismatch")
    specs = {s["name"]: s for s in plan.manifest()["stages"]}
    inputs = {}
    for stage, spec in specs.items():
        cp = _read_checkpoint(project, stage, plan, specs)
        if not cp or cp["status"] != "completed":
            break
        if cp.get("project_id") != project_id or cp.get("stage") != stage:
            break
        if spec["human_approval_default"] and not cp.get("human_approved"):
            break
        try:
            _verify_stage(project, cp, inputs, plan=plan, spec=spec)
        except CheckpointValidationError:
            break
        inputs[stage] = cp["artifacts"]
    return list(inputs)


def get_next_stage(
    pipeline_dir: Path, project_id: str, pipeline_type: str | None = None
) -> Optional[str]:
    """Determine the next stage to run based on completed checkpoints.

    Use the saved plan order and the verified prefix of completed steps.
    """
    if pipeline_type is None:
        marker = pipeline_dir / project_id / PROJECT_MARKER_FILENAME
        pipeline_type = _read_json_object(marker).get("pipeline_type")
    stages = get_pipeline_stages(pipeline_type, pipeline_dir / project_id)
    completed = set(get_completed_stages(pipeline_dir, project_id, pipeline_type))
    for stage in stages:
        if stage not in completed:
            from lib.execution_limits import check_start
            check_start(pipeline_dir / project_id, stage, resume=True)
            return stage
    return None
