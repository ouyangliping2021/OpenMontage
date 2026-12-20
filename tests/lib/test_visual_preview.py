"""Exercise the low-cost rehearsal with real local frames and no providers."""
import json
from pathlib import Path
import shutil

from PIL import Image
import pytest
import yaml

from lib import production
from lib.checkpoint import CheckpointValidationError, init_project, write_checkpoint
from lib.execution_limits import authorize_extension, note_failure, status
from lib.independent_review import StageReview
from lib.production_plan import Plan, catalog, digest
from lib.production_policy import PolicyDenied
from lib.units import start
from lib.visual_preview import preview_stage, record_preview, require_preview
from tests.lib.test_independent_review import TESTS, agent, capabilities


def visual_plan():
    return yaml.safe_load((Path(__file__).parents[2] / "examples/production/auto.yaml").read_text())


def sample(project, step="compose", name="trial.gif", color="orange"):
    write_checkpoint(project.parent, project.name, step, "in_progress", {})
    clip = project / "previews" / name
    first = Image.new("RGB", (160, 90), "navy")
    second = first.copy()
    second.paste(color, (10, 42, 135, 52))
    first.save(clip, save_all=True, append_images=[second], duration=500, loop=0)
    return dict(clip=f"previews/{name}", times=[0.1, 0.6], decision="use", observations=dict(
        art="A bright bar stands out against navy.", camera="Locked framing shows the bar extending.",
        graphics="No text competes with the bar at phone width."))


def rehearse(project, step):
    return record_preview(project, sample(project, step))


def project_at_compose(tmp_path, **kwargs):
    plan = visual_plan()
    plan.update(steps=[dict(name="compose", skills=["code", "compose"], goal="Compare",
                            tools=["video_compose", "audio_probe"])], runtime="ffmpeg", **kwargs)
    return init_project("film", title="Test", production_plan=plan, pipeline_dir=tmp_path)


def test_scope_and_existing_project(tmp_path):
    plan = visual_plan()
    assert preview_stage(Plan.model_validate(plan)) == "visual_test"
    assert not preview_stage(Plan.model_validate({**plan, "level": "lite"}))
    project = project_at_compose(tmp_path)
    marker = project / "project.json"
    data = json.loads(marker.read_text())
    del data["visual_preview_stage"]
    marker.write_text(json.dumps(data))
    with pytest.raises(CheckpointValidationError, match="digest"):
        production.next_action(project)
    # Before the upgrade the identity was the digest of just the plan.
    data["plan_id"] = digest(json.loads((project / "production_plan.json").read_text()))
    marker.write_text(json.dumps(data))
    info = production.next_action(project)
    assert "visual_preview" not in info and "visual_tests" in info


def test_no_charge_before_trial_and_stale_clip(tmp_path):
    project = project_at_compose(tmp_path)
    assert production.next_action(project)["visual_preview"]["state"] == "needed"
    trial = sample(project)
    def render(path):
        return production.execute_tool(project, "video_compose", {
            "operation": "compose", "output_path": str(path), "clips": [],
        })
    target = project / "renders/full.mp4"
    with pytest.raises(PolicyDenied, match="preview needed"):
        render(target)
    assert status(project, "compose")["calls"] == 0
    # Preview scope only lifts the rehearsal guard. Ordinary validation still applies.
    assert not render(project / "previews/test.mp4").success
    assert status(project, "compose")["calls"] == 1
    assert record_preview(project, trial)["state"] == "ready"
    assert production.next_action(project)["visual_preview"]["reuse"] == trial["observations"]
    assert not render(target).success
    assert status(project, "compose")["calls"] == 2
    (project / trial["clip"]).write_bytes(b"changed")
    with pytest.raises(PolicyDenied, match="preview stale"):
        render(target)
    assert status(project, "compose")["calls"] == 2


def test_observations_and_clip_scope(tmp_path):
    project = project_at_compose(tmp_path)
    trial = sample(project)
    outside = tmp_path / "outside.gif"
    shutil.copy(project / trial["clip"], outside)
    (project / "previews/link.gif").symlink_to(outside)
    for bad in (dict(times=[0, 1]), dict(times=[.1, .1]), dict(times=[False, .2]),
                dict(times=[.1, float("nan")]), dict(clip="previews/link.gif"),
                dict(clip=str(outside)), dict(clip="previews/missing.mp4"),
                dict(observations=dict(art="x", camera="y")), dict(decision="revise")):
        with pytest.raises(ValueError):
            record_preview(project, {**trial, **bad})
    assert production.next_action(project)["visual_preview"]["state"] == "needed"


def test_limit_and_reuse(tmp_path):
    project = project_at_compose(tmp_path, limits={"max_revisions": 0})
    trial = sample(project)
    record_preview(project, {**trial, "decision": "revise", "change": "Cool the background"})
    assert production.next_action(project)["action"] == "paused"
    authorize_extension(project, "compose", revisions=1, user_decision="One new trial")
    assert production.next_action(project)["visual_preview"]["next"] == "Cool the background"
    with pytest.raises(ValueError, match="changed preview"):
        record_preview(project, trial)
    revised = sample(project, name="blue.gif", color="blue")
    assert record_preview(project, revised) == record_preview(project, revised)
    def failed(key):
        note_failure(project, {"stage": "compose", "review": {"checks": {key: {"result": "fail"}}}})
    marker = json.loads((project / "project.json").read_text())
    failed("sound")
    assert require_preview(project, marker)
    failed("visual_art")
    with pytest.raises(CheckpointValidationError, match="stale"):
        require_preview(project, marker)


def test_pro_director_and_unit_get_guidance_before_creation(tmp_path):
    data = visual_plan()
    data["level"] = "pro"
    data["steps"] = data["steps"][1:]
    data["steps"][0]["inputs"] = []
    data["steps"][1]["inputs"] = ["frame_design"]
    project = init_project("example", title="Test", production_plan=data, pipeline_dir=tmp_path)
    trial = sample(project, "visual_test")
    review = StageReview(project, "visual_test")
    packet = review.criteria_packet()
    job = review.freeze(packet, TESTS, host=capabilities(), coordinator="host", designer=agent("designer"))
    assert "visual_preview" not in packet
    assert job["visual_preview"]["state"] == "needed"
    assert job["visual_direction"]["camera"] == data["visual_direction"]["camera"]
    record_preview(project, trial)
    unit = start(project, dict(skill="code", unit="shot", actor="maker",
                               inputs={key: "fixture" for key in catalog()["code"]["input_fields"]}))
    assert unit["visual_preview"]["reuse"] == trial["observations"]
    assert unit["visual_direction"] == job["visual_direction"]


def test_changed_material_approval_reopens_preview(tmp_path):
    from lib.material_inventory import index_materials, set_role
    sources = tmp_path / "materials"
    sources.mkdir()
    Image.new("RGB", (120, 80), "navy").save(sources / "logo.png")
    project = project_at_compose(tmp_path, materials=[str(sources)], method="code_with_assets")
    item, = index_materials(project)
    set_role(project, item["id"], "brand", confirmed=True, version=0)
    rehearse(project, "compose")
    assert production.next_action(project)["visual_preview"]["state"] == "ready"
    set_role(project, item["id"], "excluded", confirmed=True, version=1)
    assert production.next_action(project)["visual_preview"]["state"] == "stale"


def test_preview_brief_and_real_generation_guard(tmp_path, capsys, monkeypatch):
    from lib.visual_preview import guard_render
    from tools.tool_registry import registry
    project = project_at_compose(tmp_path)
    trial = sample(project)
    marker = json.loads((project / "project.json").read_text())
    registry.ensure_discovered()
    for name, operation in (("seedance_video", "text_to_video"), ("image_selector", "generate"),
                            ("hyperframes_compose", "render_existing"), ("blender_world", "render_animation")):
        with pytest.raises(CheckpointValidationError, match="preview needed"):
            guard_render(project, marker, registry.get(name), {"operation": operation})
    guard_render(project, marker, registry.get("video_selector"), {"operation": "rank"})
    guard_render(project, marker, registry.get("hyperframes_compose"), {"operation": "lint"})
    payload = tmp_path / "trial.yaml"
    payload.write_text(yaml.safe_dump(trial))
    monkeypatch.setattr(production, "PROJECTS_DIR", tmp_path)
    monkeypatch.setattr("sys.argv", ["production", "preview", project.name, str(payload)])
    production.main()
    assert json.loads(capsys.readouterr().out)["state"] == "ready"
    monkeypatch.setattr("sys.argv", ["production", "status", project.name, "--brief"])
    production.main()
    brief = json.loads(capsys.readouterr().out)
    assert brief["visual_preview"] == "ready" and "visual_tests" not in brief
    assert brief["usage"]["calls"] == 0


def test_early_code_preview_reused_without_a_new_stage(tmp_path):
    plan = visual_plan()
    plan["steps"] = [
        dict(name="shot", goal="Prototype", skills=["code"], outputs=["prototype"]),
        dict(name="second", goal="Repeat the setup", skills=["code"],
             inputs=["prototype"], outputs=["second_shot"]),
        dict(name="compose", goal="Cut", skills=["compose"], inputs=["second_shot"]),
    ]
    project = init_project("film", title="Shot", pipeline_dir=tmp_path, production_plan=plan)
    first = production.next_action(project)
    assert first["visual_direction"] == plan["visual_direction"]
    assert "visual_tests" not in first
    trial = sample(project, "shot")
    record_preview(project, trial)
    write_checkpoint(tmp_path, "film", "shot", "completed", {"prototype": "bars"})
    second = production.next_action(project)
    assert second["stage"] == "second"
    assert second["visual_preview"]["reuse"] == trial["observations"]
    write_checkpoint(tmp_path, "film", "second", "completed", {"second_shot": "labels"})
    final = production.next_action(project)
    assert final["stage"] == "compose" and final["visual_preview"] == second["visual_preview"]
    assert final["usage"]["calls"] == 0
