"""Exercise phase order, shot coverage, real motion, invalidation and renderer gates."""
from copy import deepcopy
import json
import shutil

import pytest
from PIL import Image

from lib.artwork import make_study
from lib.checkpoint import CheckpointValidationError, write_checkpoint
from lib.production import next_action, execute_tool
from lib.production_plan import load_plan, Plan
from lib.production_policy import PolicyDenied
from lib.visual_workflow import advance, capture, pose_at, require_render
from tests.lib.test_adaptive_production import create, example
from tests.lib.visual_fixtures import phases, produce, draw, prepare, render

media = pytest.mark.skipif(not shutil.which("ffmpeg") or not shutil.which("ffprobe"), reason="Needs FFmpeg")


def start(tmp_path, count=1, **kwargs):
    data = dict(example("direct"), mode="auto", method="code_only", duration_seconds=count,
                resolution="160x90", require_audio=False, **kwargs)
    data["steps"] = [dict(name="compose", skills=["code", "compose"], tools=["video_compose"], goal="Animate")]
    project = create(tmp_path, data)
    write_checkpoint(tmp_path, "film", "compose", "in_progress", {})
    return project


def test_plan_step_has_design_skills_and_is_binding(tmp_path):
    data = example()
    data["steps"] = [dict(name="scene_plan", skills=["scenes"], goal="What changes"),
                     dict(name="compose", skills=["compose"], goal="Animate")]
    data["duration_seconds"] = 1
    project = create(tmp_path, data)
    action = next_action(project)
    assert {"scene_design", "illustration", "spatial_layout", "staging",
            "cinematography", "motion"} <= set(action["craft"])
    scenes = phases()["scenes"]
    weak = deepcopy(scenes)
    del weak["scenes"][0]["shot_intent"]
    with pytest.raises(CheckpointValidationError, match="shot_intent"):
        write_checkpoint(tmp_path, "film", "scene_plan", "completed", {"scene_plan": weak})
    write_checkpoint(tmp_path, "film", "scene_plan", "completed", {"scene_plan": scenes})
    assert "scene_plan" in next_action(project)["inputs"]
    write_checkpoint(tmp_path, "film", "compose", "in_progress", {})
    weak["scenes"][0]["shot_intent"] = "Different"
    with pytest.raises(ValueError, match="upstream"):
        advance(project, "scenes", weak)
    assert advance(project, "scenes", scenes)["next"] == "direction"


@pytest.mark.parametrize("level", ["standard", "pro"])
def test_cannot_skip_or_downgrade(tmp_path, level):
    project = start(tmp_path, level=level)
    assert next_action(project)["visual"]["next"] == "scenes"
    with pytest.raises(ValueError, match="scenes"):
        advance(project, "motion", {})
    with pytest.raises(ValueError, match="scenes"):
        capture(project, "renders/preexisting.mp4")
    with pytest.raises(PolicyDenied, match="scenes"):
        execute_tool(project, "video_compose", {"operation": "render"})
    with pytest.raises(ValueError, match="visual ID proof"):
        board = example("staging")
        board["canvas"] = [160, 90]
        make_study(project, board, "renders/preexisting.mp4")
    with pytest.raises(ValueError, match="version 1.4"):
        create(tmp_path / "old", dict(example(), version="1.3"))
    assert not Plan.model_validate(example("direct")).visual_process


def test_auto_blank_canvas_cannot_skip_by_omitting_method(tmp_path):
    data = dict(example(), method="auto", runtime=None,
                steps=[dict(name="compose", skills=["compose"], goal="Draw")])
    project = create(tmp_path, data)
    assert next_action(project)["artwork"]["per_scene"]
    with pytest.raises(ValueError, match="Start compose"):
        advance(project, "scenes", phases()["scenes"])


def test_every_scene_and_placement_required(tmp_path):
    project = start(tmp_path, 7)
    inputs = phases(7)
    for phase, payload in inputs.items():
        bad = deepcopy(payload)
        if phase == "scenes":
            bad["scenes"][-1]["start_seconds"] += .3
        elif phase == "direction":
            del bad["lighting"]
        elif phase == "sets":
            del bad["s6"]
        elif phase == "layout":
            bad["s5"]["placements"] = {}
        elif phase == "staging":
            bad["s6"]["beats"][0]["at"] = 0
        elif phase == "motion":
            bad["s4"]["tracks"]["disc"]["poses"].pop()
        with pytest.raises(ValueError):
            advance(project, phase, bad)
        assert next_action(project)["visual"]["next"] == phase
        advance(project, phase, payload)
    assert len(list((project / "artifacts/scenes").glob("*.json"))) == 7
    scene = json.loads((project / "artifacts/scenes/s0.json").read_text())
    assert pose_at(scene, .25)["disc"]["box"][0] == pytest.approx(35)
    with pytest.raises(ValueError, match="keyframes"):
        require_render(project, load_plan(project), preview=True)
    with pytest.raises(ValueError, match="expected exactly"):
        advance(project, "keyframes", {"s0": []})
    assert advance(project, "layout", inputs["layout"])["next"] == "staging"


def test_no_static_or_blank_poses(tmp_path):
    project = start(tmp_path)
    for phase, payload in phases().items():
        advance(project, phase, payload)
    scene = json.loads((project / "artifacts/scenes/s0.json").read_text())
    paths = [f"{i}.png" for i in range(3)]
    for image, reason in [(Image.new("RGB", (160, 90)), "blank"), (draw(scene, .1), "no visible change")]:
        for path in paths:
            image.save(project / path)
        with pytest.raises(ValueError, match=reason):
            advance(project, "keyframes", {"s0": paths})


@media
def test_multiscene_export_and_stale_files(tmp_path):
    project = start(tmp_path, 2)
    path = "renders/cut.mp4"
    old = project / "renders/old.mp4"
    old.write_bytes(b"old")
    produce(project, project / path, 2)
    with pytest.raises(ValueError, match="predates"):
        capture(project, "renders/old.mp4")
    proofs = capture(project, path)
    studies = {k: dict(proof=row["proof"], observations=["left", "middle", "right"],
                       decision="Keep roll", weakest=1) for k, row in proofs.items()}
    report = {"version": "1.0", "outputs": [dict(path=path, format="mp4", resolution="160x90",
                                                 duration_seconds=2)], "metadata": {"artwork": {path: studies}}}

    def finish():
        write_checkpoint(tmp_path, "film", "compose", "completed", {"render_report": report})

    second = studies.pop("s1")
    with pytest.raises(CheckpointValidationError, match="expected exactly"):
        finish()
    studies["s1"] = studies["s0"]
    with pytest.raises(CheckpointValidationError, match="inspected scene"):
        finish()
    studies["s1"] = second
    finish()
    assert next_action(project)["action"] == "finished"
    for rel in ("animation.py", "artifacts/scenes/s1.json", "renders/test.mp4", "artifacts/s0-0.png"):
        target = project / rel
        original = target.read_bytes()
        target.write_bytes(b"changed")
        action = next_action(project)
        assert action["stage"] == "compose" and "stale" in action["visual"]
        target.write_bytes(original)
        assert next_action(project)["action"] == "finished"


@media
def test_preview_needs_motion_and_new_export(tmp_path):
    project = start(tmp_path)
    plan = load_plan(project)
    prepare(project)
    require_render(project, plan, preview=True)
    with pytest.raises(ValueError, match="preview"):
        require_render(project, plan)
    path = "renders/draft.mp4"
    preview = dict(video=path, sources=["animation.py"])
    render(project, project / path, cuts=True)
    with pytest.raises(ValueError, match="intermediate motion"):
        advance(project, "preview", preview)
    render(project, project / path, draft=True)
    advance(project, "preview", preview)
    render(project, project / "renders/early.mp4")
    with pytest.raises(ValueError, match="ready"):
        capture(project, "renders/early.mp4")
    advance(project, "ready", {"s0": "Arc smooth through midpoint"})
    with pytest.raises(ValueError, match="predates"):
        capture(project, "renders/early.mp4")
    render(project, project / "renders/cuts.mp4", cuts=True)
    with pytest.raises(ValueError, match="intermediate motion"):
        capture(project, "renders/cuts.mp4")
