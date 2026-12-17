"""Exercise the production contract through the same checkpoints used on resume."""

import json

import pytest

from backlot.state import load_board_state
from lib.checkpoint import (
    CANONICAL_STAGE_ARTIFACTS,
    CheckpointValidationError,
    get_next_stage,
    init_project,
    read_checkpoint,
    write_checkpoint,
)
from lib.pipeline_loader import get_stage_order, list_pipelines, load_pipeline_readonly
from tests.contracts.test_phase0_contracts import sample_artifact


def start(root, pipeline):
    return init_project("film", simulation=True, title="The Last Lighthouse", pipeline_type=pipeline, pipeline_dir=root)


def complete_until(root, pipeline, stop):
    stage = get_next_stage(root, "film", pipeline)
    while stage != stop:
        assert stage is not None
        name = CANONICAL_STAGE_ARTIFACTS.get(stage)
        artifacts = {name: sample_artifact(name)} if name else {}
        if stage in {"idea", "proposal"}:
            artifacts["creative_strategy"] = sample_artifact("creative_strategy")
        if stage == "edit":
            artifacts["edit_decisions"]["render_runtime"] = "remotion"
        if stage == "compose":
            artifacts["final_review"] = sample_artifact("final_review")
        write_checkpoint(root, "film", stage, "completed", artifacts, human_approved=True)
        stage = get_next_stage(root, "film", pipeline)


def review(verdict="holds", target=None):
    artifacts = {key: sample_artifact(key) for key in ("render_report", "final_review")}
    if target:
        final = artifacts["final_review"]
        final["status"] = "revise"
        final["checks"]["creative_strength"].update(
            verdict=verdict, return_to=target, reason="The first sweep is already missing.",
            next_change="Establish a rhythm before breaking it.",
        )
    return artifacts


@pytest.mark.parametrize("pipeline", sorted(set(list_pipelines()) - {"framework-smoke"}))
def test_all_production_manifests_carry_strategy_through_compose(pipeline):
    manifest = load_pipeline_readonly(pipeline)
    assert "meta/creative-strategy" in manifest["required_skills"]
    order = get_stage_order(manifest)
    plan = order.index("proposal" if "proposal" in order else "idea")
    assert "creative_strategy" in manifest["stages"][plan]["produces"]
    for stage in manifest["stages"][plan + 1:order.index("compose") + 1]:
        assert "creative_strategy" in stage["required_artifacts_in"]
    assert "final_review" in manifest["stages"][order.index("compose")]["produces"]


@pytest.mark.parametrize("pipeline,plan", [("cinematic", "proposal"), ("documentary-montage", "idea")])
def test_strategy_required_at_original_approval_gate(tmp_path, pipeline, plan):
    start(tmp_path, pipeline)
    complete_until(tmp_path, pipeline, plan)
    key = CANONICAL_STAGE_ARTIFACTS[plan]
    artifacts = {key: sample_artifact(key)}
    with pytest.raises(CheckpointValidationError, match="creative_strategy"):
        write_checkpoint(tmp_path, "film", plan, "awaiting_human", artifacts)
    strategy = sample_artifact("creative_strategy")
    artifacts["creative_strategy"] = strategy
    for change in ({"core_strength": " "}, {"approaches": ["same", "same"]}, {"approaches": ["one"]}):
        artifacts["creative_strategy"] = {**strategy, **change}
        with pytest.raises(CheckpointValidationError, match="creative_strategy"):
            write_checkpoint(tmp_path, "film", plan, "completed", artifacts, human_approved=True)
    artifacts["creative_strategy"] = strategy
    write_checkpoint(tmp_path, "film", plan, "awaiting_human", artifacts)
    assert load_board_state(tmp_path / "film")["artifacts"]["creative_strategy"] == strategy
    with pytest.raises(CheckpointValidationError, match="GATE VIOLATION"):
        write_checkpoint(tmp_path, "film", plan, "completed", artifacts)


@pytest.mark.parametrize("pipeline,verdict,target", [
    ("cinematic", "strategy_gap", "proposal"),
    ("documentary-montage", "strategy_gap", "idea"),
    ("documentary-montage", "execution_gap", "scene_plan"),
    ("character-animation", "execution_gap", "rig_plan"),
    ("hybrid", "execution_gap", "edit"),
    ("hybrid", "execution_gap", "compose"),
])
def test_send_back_preserves_history_and_requires_fresh_approvals(tmp_path, pipeline, verdict, target):
    project = start(tmp_path, pipeline)
    complete_until(tmp_path, pipeline, None)
    order = get_stage_order(load_pipeline_readonly(pipeline))
    rejected = review(verdict, target)
    write_checkpoint(tmp_path, "film", "compose", "failed", rejected)
    assert get_next_stage(tmp_path, "film") == target
    assert read_checkpoint(tmp_path, "film", "compose")["artifacts"] == rejected
    for stage in order[:order.index(target)]:
        assert read_checkpoint(tmp_path, "film", stage)["status"] == "completed"
    for stage in order[order.index(target):]:
        if stage != "compose":
            assert read_checkpoint(tmp_path, "film", stage) is None
        assert list((project / "history").glob(f"checkpoint_{stage}_*.json"))
    if target != "compose":
        with pytest.raises(CheckpointValidationError, match="PREREQUISITE"):
            write_checkpoint(tmp_path, "film", "compose", "completed", review(), human_approved=True)
    complete_until(tmp_path, pipeline, None)
    assert any(json.loads(p.read_text())["status"] == "failed"
               for p in (project / "history").glob("checkpoint_compose_*.json"))


def test_delivery_requires_actual_output_evidence_and_matching_test(tmp_path):
    start(tmp_path, "hybrid")
    complete_until(tmp_path, "hybrid", "compose")
    artifacts = review()
    final = artifacts["final_review"]
    check = final["checks"].pop("creative_strength")

    def reject():
        with pytest.raises(CheckpointValidationError):
            write_checkpoint(tmp_path, "film", "compose", "completed", artifacts, human_approved=True)
        assert not (tmp_path / "film" / "checkpoint_compose.json").exists()

    reject()  # automatic technical pass alone
    for change in ({"core_strength": "new"}, {"success_test": "new"}, {"evidence": []}):
        final["checks"]["creative_strength"] = {**check, **change}
        reject()
    final["checks"]["creative_strength"] = check
    for change in ({"output_path": "old.mp4"}, {"at_seconds": 60}, {"observation": " "}):
        check["evidence"][0].update(change)
        reject()
        check["evidence"] = review()["final_review"]["checks"]["creative_strength"]["evidence"]
    final["checks"]["technical_probe"]["valid_container"] = False
    reject()
    final["checks"]["technical_probe"]["valid_container"] = True
    final["status"] = "fail"
    reject()
    final["status"] = "pass"
    outputs = artifacts["render_report"]["outputs"]
    outputs.append({**outputs[0], "path": "short.mp4"})
    reject()
    check["evidence"].append({**check["evidence"][0], "output_path": "short.mp4"})
    write_checkpoint(tmp_path, "film", "compose", "completed", artifacts, human_approved=True)
    assert get_next_stage(tmp_path, "film", "hybrid") == "publish"


def test_publish_rechecks_the_compose_verdict(tmp_path):
    project = start(tmp_path, "hybrid")
    complete_until(tmp_path, "hybrid", "publish")
    path = project / "checkpoint_compose.json"
    checkpoint = json.loads(path.read_text())
    checkpoint["artifacts"]["final_review"]["status"] = "revise"
    path.write_text(json.dumps(checkpoint))

    with pytest.raises(CheckpointValidationError, match="passing review"):
        write_checkpoint(tmp_path, "film", "publish", "awaiting_human",
                         {"publish_log": sample_artifact("publish_log")})


def test_wrong_send_back_cannot_retire_valid_approvals(tmp_path):
    start(tmp_path, "hybrid")
    complete_until(tmp_path, "hybrid", "compose")
    for verdict, target in (("execution_gap", "idea"), ("execution_gap", "publish"),
                            ("strategy_gap", "edit"), ("strategy_gap", "proposal")):
        with pytest.raises(CheckpointValidationError, match="return_to"):
            write_checkpoint(tmp_path, "film", "compose", "failed", review(verdict, target))
    with pytest.raises(CheckpointValidationError, match="passing review"):
        write_checkpoint(tmp_path, "film", "compose", "completed",
                         review("execution_gap", "edit"), human_approved=True)
    assert get_next_stage(tmp_path, "film", "hybrid") == "compose"


def test_existing_project_does_not_gain_new_requirements_on_resume(tmp_path):
    project = tmp_path / "film"
    project.mkdir()
    (project / "project.json").write_text('{"pipeline_type":"hybrid"}')
    start(tmp_path, "hybrid")
    write_checkpoint(tmp_path, "film", "idea", "completed",
                     {"brief": sample_artifact("brief")}, human_approved=True)
    assert get_next_stage(tmp_path, "film", "hybrid") == "script"
