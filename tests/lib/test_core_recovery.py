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


def test_receipt_cannot_approve_identical_work_in_another_project(tmp_path):
    from tests.lib.test_atomic_work import active, review, submit
    first, second = [active(tmp_path / name, ["audience_hook", "compose"], {}) for name in ("one", "two")]
    work = {"opening": "question", "payoff": "answer"}
    packet = submit(first, "audience_hook", work)
    current = submit(second, "audience_hook", work)
    with pytest.raises(ValueError, match="receipt"):
        review(second, packet)
    assert review(second, current)["audience_hook"]["state"] == "accepted"


def test_replaced_material_cache_cannot_supply_outside_excerpt(tmp_path):
    from lib.material_inventory import excerpt, index_materials
    project = tmp_path / "mixed"
    doc = tmp_path / "notice.txt"
    doc.write_text("approved text")
    row, = index_materials(project, [doc])
    cache = project / ".materials"
    cache.rename(tmp_path / "old")
    outside = tmp_path / "external"
    outside.mkdir()
    (outside / Path(row["cache"]).name).write_text('{"notes":"outside"}')
    cache.symlink_to(outside, target_is_directory=True)
    with pytest.raises(ValueError, match="cache"):
        excerpt(project, row["id"])


def test_changed_local_model_refreshes_transcript_and_retires_evidence(tmp_path, monkeypatch):
    from lib import material_inventory as media
    from tests.lib.test_material_library import project_with_inputs
    import wave
    project, sources = project_with_inputs(tmp_path)
    with wave.open(str(sources / "speech.wav"), "wb") as stream:
        stream.setparams((1, 2, 16000, 0, "NONE", ""))
        stream.writeframes(b"\0\0" * 16000)
    row, = media.index_materials(project)
    model = tmp_path / "model"
    model.mkdir()
    weights = model / "model.bin"
    weights.write_bytes(b"old")
    calls = []

    def recognize(path, directory):
        calls.append(path)
        return [{"text": weights.read_text(), "locator": "0-1"}]

    monkeypatch.setattr(media, "transcribe_local", recognize)
    media.transcribe(project, row["id"], model)
    media.transcribe(project, row["id"], model)
    assert len(calls) == 1
    media.set_role(project, row["id"], "evidence", confirmed=True, version=0)
    work = {"evidence_notes": {"findings": [{"source": row["id"], "claim": "old", "locator": "0-1"}]}}
    write_checkpoint(tmp_path, project.name, "research", "completed", work)
    weights.write_bytes(b"new")
    media.transcribe(project, row["id"], model)
    assert len(calls) == 2
    assert media.excerpt(project, row["id"])["parts"][0]["text"] == "new"
    assert production.next_action(project)["stage"] == "research"


@pytest.mark.parametrize("kind", ["findings", "media"])
def test_revocation_during_batch_validation_fails_closed(tmp_path, monkeypatch, kind):
    from lib import material_inventory as media
    from lib.production_plan import load_plan
    from tests.lib.test_material_library import project_with_inputs
    from PIL import Image
    project, sources = project_with_inputs(tmp_path)
    if kind == "findings":
        (sources / "fact.md").write_text("a fact")
    else:
        Image.new("RGB", (256, 128), "blue").save(sources / "logo.png")
    row, = media.index_materials(project)
    if kind == "media":
        row = media.set_role(project, row["id"], "brand", confirmed=True, version=0)
    original = media.inventory

    def revoke_after_read(folder):
        snapshot = original(folder)
        monkeypatch.setattr(media, "inventory", original)
        media.set_role(folder, row["id"], "excluded", confirmed=True, version=row["version"])
        return snapshot

    monkeypatch.setattr(media, "inventory", revoke_after_read)
    with pytest.raises(CheckpointValidationError, match="changed|unavailable"):
        if kind == "findings":
            media.validate_findings(project, {"findings": [dict(source=row["id"], locator="line 1", claim="x")]})
        else:
            media.verify_materials(project, load_plan(project))


def test_late_receipts_survive_restart_and_pause_on_overrun(project):
    key = reserve(project, "balances", cost=.5, tokens=3)
    settle(project, key, tokens=2)
    pending = usage_report(project, details=True)
    assert pending["unsettled"] == 1 and pending["reported_cost_usd"] is None
    assert pending["receipts"][0]["reservation_id"] == key
    settle(project, pending["receipts"][0]["reservation_id"], cost=1.5)
    assert usage_report(project)["unsettled"] == 0
    assert "cost limit" in production.next_action(project)["reason"]
    with pytest.raises(ValueError, match="Already settled"):
        settle(project, key, cost=1)


def test_unreported_cost_is_still_reserved(project):
    key = reserve(project, "balances", cost=.5)
    settle(project, key)
    pending = usage_report(project)
    assert pending["unsettled"] == 1 and pending["budget_cost_usd"] == .5
    settle(project, key, cost=0)
    assert usage_report(project)["reported_cost_usd"] == 0


def test_missing_total_uses_largest_known_lower_bound(project):
    key = reserve(project, "balances", tokens=1)
    settle(project, key, input_tokens=8, cached_input_tokens=6)
    assert "tokens limit" in production.next_action(project)["reason"]
    assert usage_report(project)["budget_tokens"] == 8
    assert usage_report(project)["reported_tokens"] is None
    with pytest.raises(ValueError, match="smaller"):
        settle(project, key, tokens=4)
    settle(project, key, tokens=10)
    assert usage_report(project)["reported_tokens"] == 10


def test_pending_approval_blocks_host_reservation(project):
    write_checkpoint(project.parent, "film", "balances", "completed", {"monthly_totals": [1]})
    from tests.lib.test_visual_preview import rehearse
    rehearse(project, "visual_test")
    write_checkpoint(project.parent, "film", "visual_test", "awaiting_human", {"frame_design": "A"})
    assert production.next_action(project)["action"] == "wait_for_user"
    with pytest.raises(ProductionPaused, match="approval"):
        reserve(project, "visual_test", task_id="retry")
