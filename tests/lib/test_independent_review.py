"""Replay synthetic host handoffs against the real persistence and approval gates."""

import json
from copy import deepcopy
from pathlib import Path

import pytest
import yaml

from lib.checkpoint import CheckpointValidationError as Invalid
from lib.checkpoint import get_next_stage, init_project, read_checkpoint, write_checkpoint
from lib.independent_review import StageReview, validate_host
from lib.pipeline_loader import list_pipelines, load_pipeline_readonly
from scripts.agent_roles import ROLES, portable_role, profiles
from tests.contracts.test_phase0_contracts import sample_artifact

ROOT = Path(__file__).resolve().parents[2]
PRODUCTIONS = sorted(set(list_pipelines()) - {"framework-smoke"})
STRATEGY = sample_artifact("creative_strategy")
BRIEF = {"request": "Make a lighthouse short", "intent": STRATEGY["intent"],
         "audience": STRATEGY["audience"], "assumptions": ["First-time visitors"]}
TESTS = {"pulse": {"test": "Viewers notice the missed sweep.", "failure": "An early cut hides it.",
                   "evidence": "Identify the two sweeps and the first missed beat."}}


def agent(name):
    return {"id": name, "context": "fresh"}


def start(tmp_path, pipeline="cinematic"):
    return init_project("film", title="Keeper", pipeline_type=pipeline, pipeline_dir=tmp_path)


def capabilities(name="codex", dispatch="subagent"):
    return {"name": name, "dispatch": dispatch, "fresh_context": True, "task_ids": True}


def freeze(project, stage, host="codex"):
    run = StageReview(project, stage)
    task = run.freeze(run.criteria_packet(BRIEF), TESTS, host=capabilities(host), coordinator="producer",
                      designer=agent(f"{stage}-criteria-{run.round+1}"))
    assert task["skill"] == run.spec["skill"]
    return run


def work(run):
    artifacts = {k: sample_artifact(k) for k in run.spec["produces"] if k != "decision_log"}
    if run.stage == "edit":
        artifacts["edit_decisions"]["render_runtime"] = "remotion"
    if run.stage == "compose":
        for output in artifacts["render_report"]["outputs"]:
            (run.project / output["path"]).write_bytes(b"test export")
    return artifacts


def result(run, target=None):
    packet = run.review_packet()
    response = {
        "packet_id": packet["packet_id"], "decision": "revise" if target else "pass",
        "counterevidence": "Checked whether the keeper is visible earlier.",
        "checks": {"manifest": {"result": "pass", "evidence": "Verified beat order."},
                   "pulse": {"result": "fail" if target else "pass", "evidence": "Beat 3 at 12s."}},
    }
    if run.stage == "research":
        response["source_checks"] = [{"claim": "73% of users prefer X", "locator": "Study, table 1",
                                      "finding": "73 of 100", "result": "supported"}]
    if run.stage == "compose":
        response.update(comparison={alias: "The dark horizon registers." for alias in packet["blind"]},
                        creative_strength=sample_artifact("final_review")["checks"]["creative_strength"])
    if target:
        response.update(return_to=target, next_change="Verify the premise.")
    return response


def save(run, artifacts, review, status="completed", approved=True):
    return write_checkpoint(run.project.parent, run.project.name, run.stage, status, artifacts,
                            review=review, human_approved=approved)


def complete(project, stage):
    run = freeze(project, stage)
    artifacts = work(run)
    run.submit(agent(stage+"-director"), artifacts)
    verdict = run.record(agent(stage+"-reviewer"), result(run))
    save(run, artifacts, verdict)
    return run


def test_manifests_and_host_roles():
    assert len(PRODUCTIONS) == 12
    for name in PRODUCTIONS:
        manifest = load_pipeline_readonly(name)
        policy = manifest["orchestration"]
        assert policy["mode"] == "multi-agent"
        assert policy["context"] == "fresh" and policy["on_unavailable"] == "block"
        for stage in manifest["stages"]:
            assert stage["acceptance_challenge"] and stage["checkpoint_required"]
        for skill in ("multi-agent-orchestration", "context-isolation", "acceptance-criteria",
                      "independent-reviewer", "audience-blind-review", "review-arbitration"):
            assert f"meta/{skill}" in manifest["required_skills"]
            assert (ROOT / "skills/meta" / f"{skill}.md").is_file()
        ep = (ROOT / "skills" / (policy["skill"]+".md")).read_text()
        assert "multi-agent-orchestration.md" in ep
        roles = ("director", "criteria_designer", "reviewer", "blind_reviewer", "arbiter")
        assert {policy[role] for role in roles} == set(ROLES)


def test_bundled_profiles_match_portable_roles():
    generated = dict(profiles())
    assert len(generated) == 7 * len(ROLES)
    for path, expected in generated.items():
        body = (ROOT / path).read_text(encoding="utf-8")
        assert body == expected
        name = Path(path).name.split(".")[0]
        assert (ROOT / ROLES[name]["skill"]).is_file()
        assert portable_role(name)["instructions"] in body
        if path.startswith(".codex/"):
            assert f'name = "{name}"' in body
            continue
        header = yaml.safe_load(body.split("---", 2)[1])
        assert header.get("name", name) == name
        if name == "om-director":
            continue
        if path.startswith(".cursor/"):
            assert header["readonly"] is True
        elif path.startswith(".opencode/"):
            assert header["mode"] == "subagent"
            assert all(header["permission"][key] == "deny" for key in ("edit", "bash", "task"))
        else:
            tools = header["tools"]
            assert not any(tool in tools for tool in ("Write", "Bash", "execute", "edit", "run_shell_command"))
    assert "om-reviewer" not in json.dumps(portable_role("om-viewer"))


@pytest.mark.parametrize("name,dispatch", [
    ("cursor", "subagent"), ("copilot", "subagent"), ("opencode", "subagent"),
    ("gemini-cli", "subagent"), ("my-local-client", "isolated-session"),
    ("custom-runner.v2", "subagent"), ("minimax-code", "subagent"),
])
def test_host_neutral_reviews(tmp_path, name, dispatch):
    run = StageReview(start(tmp_path), "research")
    host = validate_host(capabilities(name, dispatch))
    run.freeze(run.criteria_packet(BRIEF), TESTS, host=host, coordinator="ep", designer=agent("designer"))
    artifacts = work(run)
    run.submit(agent("maker"), artifacts)
    with pytest.raises(Invalid, match="already used"):
        run.record(agent("maker"), result(run))
    review = run.record(agent("reviewer"), result(run))
    assert (review["host"], review["dispatch"]) == (name, dispatch)
    save(run, artifacts, review)
    assert get_next_stage(tmp_path, "film") == "proposal"


@pytest.mark.parametrize("host", [
    "codex", {}, {**capabilities(), "name": " "}, {**capabilities(), "fresh_context": False},
    {**capabilities(), "task_ids": False}, {**capabilities(), "fresh_context": "true"},
    {**capabilities(), "dispatch": "same-session"}, {**capabilities(), "conversation": ["private"]},
])
def test_client_name_never_waives_isolation(tmp_path, host):
    run = StageReview(start(tmp_path), "research")
    with pytest.raises(Invalid, match="host"):
        run.freeze(run.criteria_packet(BRIEF), TESTS, host=host, coordinator="ep", designer=agent("designer"))
    assert not run.folder.exists()


@pytest.mark.parametrize("pipeline", PRODUCTIONS)
def test_no_self_approval_at_any_entry(tmp_path, pipeline):
    project = start(tmp_path, pipeline)
    first = get_next_stage(tmp_path, "film")
    run = StageReview(project, first)
    init_project("film", title="Rename", pipeline_type=pipeline, pipeline_dir=tmp_path, simulation=True)
    for status in ("completed", "awaiting_human"):
        with pytest.raises(Invalid, match="independent review|Independent review"):
            save(run, work(run), {"decision": "pass"}, status)
    with pytest.raises(Invalid, match="match multi-agent"):
        write_checkpoint(tmp_path, "film", first, "completed", work(run), pipeline_type="framework-smoke")
    write_checkpoint(tmp_path, "film", first, "in_progress", {})
    assert get_next_stage(tmp_path, "film") == first


def test_isolation_evidence_and_tampering(tmp_path):
    project = start(tmp_path)
    run = StageReview(project, "research")
    with pytest.raises(Invalid, match="private context"):
        run.criteria_packet({**BRIEF, "conversation": ["My work is great."]})
    packet = run.criteria_packet(BRIEF)
    for designer, tests in [(agent("producer"), TESTS), ({"id": "a", "context": "fork"}, TESTS),
                            (agent("a"), {})]:
        with pytest.raises(Invalid):
            run.freeze(packet, tests, host=capabilities(), coordinator="producer", designer=designer)
    run = freeze(project, "research", "claude-code")
    artifacts = work(run)
    artifacts["decision_log"] = {"conversation": "do not share"}
    with pytest.raises(Invalid, match="already used"):
        run.submit(agent("research-criteria-1"), artifacts)
    artifacts.pop("decision_log")
    artifacts["research_brief"]["metadata"] = {"history": "do not share"}
    run.submit(agent("writer"), artifacts)
    assert "do not share" not in json.dumps(run.review_packet())
    response = result(run)
    for bad in ({"source_checks": []}, {"checks": {}}, {"packet_id": "old"},
                {"source_checks": [{**response["source_checks"][0], "result": "unverified"}]},
                {"source_checks": [{**response["source_checks"][0], "claim": "Unrelated claim"}]},
                {"counterevidence": "  "}):
        with pytest.raises(Invalid):
            run.record(agent("critic"), {**response, **bad})
    with pytest.raises(Invalid, match="already used"):
        run.record(agent("writer"), response)
    verdict = run.record(agent("critic"), response)
    assert verdict["host"] == "claude-code"
    with pytest.raises(Invalid, match="already frozen"):
        run.record(agent("new"), response)
    with pytest.raises(Invalid, match="verdict"):
        save(run, artifacts, {**verdict, "actor": agent("forged")})
    modified = deepcopy(artifacts)
    modified["research_brief"]["topic"] = "Changed"
    with pytest.raises(Invalid, match="artifact changed"):
        save(run, modified, verdict)
    save(run, artifacts, verdict)
    path = project / "checkpoint_research.json"
    checkpoint = json.loads(path.read_text())
    checkpoint["artifacts"] = modified
    path.write_text(json.dumps(checkpoint))
    assert get_next_stage(tmp_path, "film") == "research"
    with pytest.raises(Invalid, match="artifact changed"):
        freeze(project, "proposal")


def test_upstream_return_and_human_gate(tmp_path):
    project = start(tmp_path)
    original = complete(project, "research")
    prior = read_checkpoint(tmp_path, "film", "research")
    run = freeze(project, "proposal")
    artifacts = work(run)
    run.submit(agent("writer"), artifacts)
    with pytest.raises(Invalid, match="already used"):
        run.record(agent("research-director"), result(run))
    with pytest.raises(Invalid, match="return_to"):
        run.record(agent("critic"), result(run, "script"))
    verdict = run.record(agent("critic"), result(run, "research"))
    with pytest.raises(Invalid, match="did not pass"):
        save(run, artifacts, verdict, "awaiting_human")
    save(run, artifacts, verdict, "failed", False)
    assert get_next_stage(tmp_path, "film") == "research"
    assert list((project / "history").glob("checkpoint_research*"))
    assert read_checkpoint(tmp_path, "film", "proposal")["status"] == "failed"
    with pytest.raises(Invalid, match="retired"):
        save(original, prior["artifacts"], prior["review"])
    rerun = freeze(project, "research")
    rerun.submit(agent("new-writer"), prior["artifacts"])
    save(rerun, prior["artifacts"], rerun.record(agent("new-critic"), result(rerun)))
    assert get_next_stage(tmp_path, "film") == "proposal"


def test_arbitration_requires_new_round_and_cannot_replace_approval(tmp_path):
    project = start(tmp_path, "hybrid")
    run = freeze(project, "idea")
    artifacts = work(run)
    run.submit(agent("writer"), artifacts)
    verdict = run.record(agent("critic"), result(run))
    save(run, artifacts, verdict, "awaiting_human", False)
    with pytest.raises(Invalid, match="GATE"):
        save(run, artifacts, verdict, approved=False)
    kwargs = dict(host=capabilities(), coordinator="producer", designer=agent("new"))
    revised = {"clarity": TESTS["pulse"]}
    with pytest.raises(Invalid, match="arbitration"):
        run.freeze(run.criteria_packet(BRIEF), revised, **kwargs)
    run.arbitrate(agent("referee"), action="redesign", reason="Wrong audience goal", evidence="Brief, line 1")
    with pytest.raises(Invalid, match="disputed"):
        save(run, artifacts, verdict)
    run.freeze(run.criteria_packet(BRIEF), revised, **kwargs)
    assert run.round == 2 and (run.folder / "1/verdict.json").exists()
    with pytest.raises(Invalid, match="verdict"):
        save(run, artifacts, verdict)


def test_blind_review_and_export_binding(tmp_path):
    project = start(tmp_path, "hybrid")
    for stage in ("idea", "script", "scene_plan", "assets", "edit"):
        complete(project, stage)
    run = freeze(project, "compose")
    artifacts = work(run)
    outputs = artifacts["render_report"]["outputs"]
    outputs.append({**outputs[0], "path": "renders/secret-title.mp4"})
    (project / outputs[-1]["path"]).write_bytes(b"different cut")
    final = artifacts["final_review"]
    del final["checks"]["creative_strength"]
    run.submit(agent("editor"), artifacts)
    with pytest.raises(Invalid, match="blind.json"):
        run.review_packet()
    assert run.blind_packet() == {"audience": BRIEF["audience"], "media": ["clip-01.mp4", "clip-02.mp4"]}
    observation = {"takeaway": "The light is broken.", "observation": "No third sweep.", "at_seconds": 12}
    observations = {"clip-01.mp4": observation, "clip-02.mp4": observation}
    for bad in ({"clip-01.mp4": observation}, {**observations, "clip-02.mp4": {**observation, "at_seconds": 60}}):
        with pytest.raises(Invalid, match="blind"):
            run.record_blind(agent("viewer"), bad)
    run.record_blind(agent("viewer"), observations)
    with pytest.raises(Invalid, match="already frozen"):
        run.record_blind(agent("another"), observations)
    response = result(run)
    with pytest.raises(Invalid, match="already used"):
        run.record(agent("viewer"), response)
    with pytest.raises(Invalid, match="compare"):
        run.record(agent("critic"), {**response, "comparison": {}})
    evidence = response["creative_strength"]["evidence"]
    evidence.append({**evidence[0], "output_path": outputs[-1]["path"]})
    verdict = run.record(agent("critic"), response)
    final["checks"]["creative_strength"] = response["creative_strength"]
    save(run, artifacts, verdict)
    assert get_next_stage(tmp_path, "film") == "publish"
    publish = freeze(project, "publish")
    release = work(publish)
    publish.submit(agent("publisher"), release)
    rejection = publish.record(agent("release-reviewer"), result(publish, "publish"))
    save(publish, release, rejection, "failed", False)
    assert read_checkpoint(tmp_path, "film", "compose")["status"] == "completed"
    assert get_next_stage(tmp_path, "film") == "publish"
    (project / outputs[-1]["path"]).write_bytes(b"substituted cut")
    with pytest.raises(Invalid, match="export bytes"):
        freeze(project, "publish")
    assert get_next_stage(tmp_path, "film") == "compose"
