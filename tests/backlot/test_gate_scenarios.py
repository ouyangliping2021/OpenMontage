"""Gate-integrity scenarios for Backlot and checkpoint hardening."""

import json

import pytest

from backlot.state import load_board_state
from lib.checkpoint import (
    init_project,
    CheckpointValidationError,
    write_checkpoint,
)


def _script_artifact() -> dict:
    return {
        "version": "1.0",
        "title": "Gate Test",
        "total_duration_seconds": 5,
        "sections": [{"id": "s1", "text": "Hello.", "start_seconds": 0, "end_seconds": 5}],
    }


@pytest.fixture(autouse=True)
def staged_project(tmp_path):
    from tests.lib.auto_fixture import gated_plan
    init_project("film", title="Test", pipeline_dir=tmp_path, production_plan=gated_plan("script"))


def test_completed_gated_stage_without_approval_is_rejected(tmp_path):
    with pytest.raises(CheckpointValidationError, match="GATE"):
        write_checkpoint(tmp_path, "film", "script", "completed", {"script": _script_artifact()})


def test_typo_pipeline_type_fails_closed(tmp_path):
    with pytest.raises(CheckpointValidationError, match="does not match"):
        write_checkpoint(tmp_path, "film", "script", "in_progress", {}, pipeline_type="atuo")


def test_handwritten_completed_checkpoint_surfaces_gate_skip(tmp_path):
    project = tmp_path / "film"
    path = project / "checkpoint_script.json"
    path.write_text(json.dumps({"version": "1.0", "project_id": "film", "pipeline_type": "auto",
                                "stage": "script", "status": "completed", "timestamp": "2026-07-02T00:00:00Z",
                                "artifacts": {"script": _script_artifact()}}))
    assert load_board_state(project)["stages"][0]["gate_skipped"] is True


def test_awaiting_then_approved_archives_history_without_gate_skip(tmp_path):
    work = {"script": _script_artifact()}
    write_checkpoint(tmp_path, "film", "script", "awaiting_human", work)
    write_checkpoint(tmp_path, "film", "script", "completed", work, human_approved=True)
    script = load_board_state(tmp_path / "film")["stages"][0]
    assert not script.get("gate_skipped")
    assert script["versions"] == 2
    assert script["history_entries"][0]["status"] == "awaiting_human"
