"""Regression cases for bounded coordinator reads and production stops."""
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path

import pytest
import yaml

from lib import production, units
from lib.checkpoint import CheckpointValidationError, init_project, write_checkpoint
from lib.execution_limits import (
    ProductionPaused, _event, _journal, authorize_extension, reserve, settle, usage_report,
)


@pytest.fixture
def project(tmp_path, monkeypatch):
    monkeypatch.setattr(production, "PROJECTS_DIR", tmp_path)
    plan = yaml.safe_load((Path(__file__).parents[2] / "examples/production/auto.yaml").read_text())
    plan["limits"] = {"max_tokens": 5, "max_calls": 1, "max_cost_usd": 1}
    result = init_project("film", title="film", production_plan=plan, pipeline_dir=tmp_path)
    write_checkpoint(tmp_path, "film", "balances", "in_progress", {})
    return result


def test_overrun_is_not_the_last_permitted_result(project):
    key = reserve(project, "balances", tokens=5)
    settle(project, key, tokens=6, model="fixture", input_tokens=4, cached_input_tokens=3, output_tokens=2)
    assert production.next_action(project)["action"] == "paused"
    with pytest.raises(ProductionPaused, match="tokens limit"):
        write_checkpoint(project.parent, project.name, "balances", "completed", {"monthly_totals": [1]})
    report = usage_report(project, details=True)
    assert report["reported_tokens"] == 6 and report["receipts"][0]["reserved_tokens"] == 5
    assert report["receipts"][0]["cached_input_tokens"] == 3
    authorize_extension(project, "balances", user_decision="Grant one token", tokens=1)
    assert production.next_action(project)["action"] == "resume"


def test_exhausted_calls_cannot_mask_cost_overrun(project):
    key = reserve(project, "balances", cost=1)
    settle(project, key, cost=1.25)
    assert "cost limit" in production.next_action(project)["reason"]


def test_old_and_partial_receipts_remain_unknown(project):
    key = reserve(project, "balances", tokens=4)
    with pytest.raises(ValueError):
        settle(project, key, input_tokens=-1)
    settle(project, key, cost=0)
    with _journal(project) as db:
        _event(db, "legacy", "usage", dict(stage="balances", tokens=10, cost=0, settled=True))
    report = usage_report(project, details=True)
    assert report["budget_tokens"] == 14 and report["reported_tokens"] is None
    assert report["reported_cost_usd"] == 0 and report["unknown_cost_calls"] == 1
    assert report["stages"]["balances"]["unknown_tokens_calls"] == 2


def test_duplicate_host_attempt_after_restart_and_concurrent_claim(project):
    authorize_extension(project, "balances", user_decision="Allow two retries", calls=2)

    def submit(_):
        try:
            return reserve(project, "balances", task_id="take", label="host", tokens=2)
        except ProductionPaused as exc:
            assert "already reserved" in str(exc)

    with ThreadPoolExecutor(max_workers=3) as executor:
        keys = list(filter(None, executor.map(submit, range(3))))
    assert len(keys) == usage_report(project)["unsettled"] == 1
    settle(project, keys[0], tokens=1)
    assert submit(None) is None
    reserve(project, "balances", task_id="take", attempt=2, tokens=2)
    assert usage_report(project)["budget_tokens"] == 3


def test_brief_routing_never_reuses_a_previous_plan(project, monkeypatch, capsys):
    monkeypatch.setattr("sys.argv", ["production", "status", "film", "--brief"])
    production.main()
    brief = json.loads(capsys.readouterr().out)
    assert brief["action"] == "resume" and "skill_contracts" not in brief and "usage" in brief
    path = project / "production_plan.json"
    path.write_text(path.read_text().replace("monthly", "weekly"))
    with pytest.raises(CheckpointValidationError, match="digest"):
        production.next_action(project)


def test_shared_file_read_once_then_rechecked(tmp_path, monkeypatch):
    src = tmp_path / "clip"
    src.write_bytes(b"one")
    hashes = units._hashes([src])
    rows = {name: dict(hashes=hashes, parents={}, state="accepted") for name in ("left", "right")}
    calls = []
    original = units.fingerprint

    def read(file):
        calls.append(file)
        return original(file)

    monkeypatch.setattr(units, "fingerprint", read)
    assert set(units._states(rows).values()) == {"accepted"}
    assert calls == [src]
    src.write_bytes(b"two")
    assert set(units._states(rows).values()) == {"stale"}
    assert calls == [src, src]


@pytest.mark.parametrize("value", [None, 2, "source.missing"])
def test_invalid_unit_reference_is_actionable(value):
    with pytest.raises(ValueError, match="unit.field|Unknown output"):
        units._resolve({"$from": value}, set(), {"source": {"state": "accepted", "output": {}}})
