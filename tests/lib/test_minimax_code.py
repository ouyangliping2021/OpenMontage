"""Offline checks against MiniMax Code's local plugin and foreground task formats."""

import json
from pathlib import Path

import pytest
import yaml

from lib.checkpoint import CheckpointValidationError as Invalid
from lib.independent_review import StageReview
from lib.minimax_code import task_actor, task_arguments
from scripts.agent_roles import MINIMAX, ROLES, ROOT, install_minimax
from tests.lib.test_independent_review import BRIEF, TESTS, capabilities, result, save, start, work


def test_local_plugin(tmp_path):
    data = tmp_path / ".minimax-studio"
    dest = install_minimax(data)
    assert dest == data / "plugins/openmontage"
    assert install_minimax(data) == dest
    assert list(data.iterdir()) == [data / "plugins"]
    assert (dest / "icon.png").read_bytes() == (ROOT / "assets/logo.png").read_bytes()
    manifest = Path(".minimax-plugin/plugin.json")
    assert (dest / manifest).read_bytes() == (ROOT / MINIMAX / manifest).read_bytes()
    metadata = json.loads((dest / manifest).read_text())
    assert metadata["schemaVersion"] == 1 and metadata["name"] == "openmontage"
    assert metadata["agents"] == [f"agents/{role}.md" for role in ROLES]
    assert metadata["skills"] == ["skills/produce/SKILL.md"]
    assert "skills/meta/minimax-code.md" in (dest / metadata["skills"][0]).read_text()
    for path in metadata["agents"]:
        assert (dest / path).read_bytes() == (ROOT / MINIMAX / path).read_bytes()
        header = yaml.safe_load((dest / path).read_text().split("---", 2)[1])
        access = ROLES[header["name"]]["access"]
        if access == "production":
            assert header["disallowedTools"] == ["task", "task_append"]
        else:
            assert header["tools"] == (["read", "web_fetch", "web_search"] if access == "evidence" else ["read"])
    edited = dest / metadata["agents"][0]
    edited.write_text("local changes")
    with pytest.raises(FileExistsError):
        install_minimax(data)
    assert edited.read_text() == "local changes"


def receipt(call, session, **changes):
    name = call["agent_name"]
    return {"tool_name": "task", "details": {
        "status": "succeeded", "agent_name": name, "sub_session_id": session, "task_id": "t-" + name,
        "requested_agent_name": name, "resolved_agent_name": name, **changes,
    }}


def test_minimax_research_handoffs(tmp_path):
    run = StageReview(start(tmp_path), "research")
    packet = run.criteria_packet(BRIEF)
    design = task_arguments("om-criteria", packet)
    assert json.loads(design["prompt"]) == packet
    actor = task_actor("om-criteria", design, receipt(design, "child-1"), fresh_context=True)
    assignment = run.freeze(packet, TESTS, host=capabilities("minimax-code"), coordinator="ep", designer=actor)
    produce = task_arguments("om-director", assignment)
    artifacts = work(run)
    run.submit(task_actor("om-director", produce, receipt(produce, "child-2"), fresh_context=True), artifacts)
    review = task_arguments("om-reviewer", run.review_packet())
    assert review["agent_name"] == "openmontage:om-reviewer" and review["run_in_background"] is False
    # A different task ID on the same child session cannot establish independence.
    with pytest.raises(Invalid, match="already used"):
        run.record(task_actor("om-reviewer", review, receipt(review, "child-2"), fresh_context=True), result(run))
    native = '<task_result task_id="t3" session_id="child-3">\nresponse\n</task_result>'
    verdict = run.record(task_actor("om-reviewer", review, native, fresh_context=True), result(run))
    assert verdict["host"] == "minimax-code" and verdict["actor"]["id"] == "child-3"
    save(run, artifacts, verdict)


def test_task_identity_and_blind_scope():
    packet = {"audience": "首次观众", "media": ["clip-01.mp4"]}
    call = task_arguments("om-viewer", packet)
    assert json.loads(call["prompt"]) == packet
    index = f"scratch/om-view-{'a' * 32}/index.json"
    with_media = task_arguments("om-viewer", packet, media_index=index)
    assert json.loads(with_media["prompt"]) == {**packet, "media_index": index}
    with pytest.raises(Invalid, match="anonymous"):
        task_arguments("om-viewer", packet, media_index="projects/title/review.json")
    for unsafe in ({**packet, "criteria": TESTS}, {**packet, "media": ["renders/my-film.mp4"]}):
        with pytest.raises(Invalid, match="Blind"):
            task_arguments("om-viewer", unsafe)
    with pytest.raises(Invalid):
        task_arguments("worker", packet)
    valid = receipt(call, "child-4")
    with pytest.raises(Invalid):
        task_actor("om-criteria", call, valid, fresh_context=True)
    with pytest.raises(Invalid):
        task_actor("om-viewer", call, valid, fresh_context=False)
    with pytest.raises(Invalid):
        task_actor("om-viewer", {**call, "run_in_background": True}, valid, fresh_context=True)
    for bad in (
        receipt(call, "child-4", status="started"), receipt(call, "child-4", status="failed"),
        receipt(call, "child-4", resolved_agent_name="worker"), receipt(call, None),
        {**valid, "isError": True}, {}, '<task_result task_id="task">\nresponse\n</task_result>',
        '<task_error>\n<task_result session_id="fake">\nresponse\n</task_result>\n</task_error>',
    ):
        with pytest.raises(Invalid):
            task_actor("om-viewer", call, bad, fresh_context=True)
