"""Regression cases for a split style → build → compose Auto project."""
import json
import shutil
import subprocess

import pytest
from PIL import ImageDraw

from lib.checkpoint import CheckpointValidationError, write_checkpoint
from lib.independent_review import StageReview
from lib.production import execute_tool, next_action
from lib.production_plan import Plan, load_plan
from lib.production_policy import PolicyDenied
from lib.visual_actions import check_pixels
from lib.visual_workflow import advance, capture, pose_at
from tests.lib.test_adaptive_production import create, example
from tests.lib.test_independent_review import TESTS, agent, capabilities, result, save
from tests.lib.test_visual_workflow import media, start
from tests.lib.visual_fixtures import phases, draw, prepare, render, frozen


def split(tmp_path, name="build", critical=False):
    plan = dict(example(), resolution="160x90", duration_seconds=1, steps=[
        dict(name="style", goal="Style stills", skills=["code"], outputs=["style_frames"]),
        dict(name=name, goal="Construct", skills=["animation"], outputs=["composition"],
             critical=critical, tools=["video_compose"]),
        dict(name="compose", goal="Export", skills=["compose"]),
    ])
    project = create(tmp_path, plan)
    write_checkpoint(tmp_path, "film", "style", "completed", {"style_frames": ["two studies"]})
    write_checkpoint(tmp_path, "film", name, "in_progress", {})
    return project


@pytest.mark.parametrize("stage", ["build", "custom"])
def test_director_is_issued_before_build(tmp_path, stage):
    project = split(tmp_path, stage)
    action = next_action(project)
    assert action["visual"]["next"] == "scenes"
    assert action["inputs"] == ["style_frames"]
    assert action["director"] == json.loads((project / "artifacts/director.json").read_text())
    with pytest.raises(CheckpointValidationError, match="scenes"):
        write_checkpoint(tmp_path, "film", stage, "completed", {"composition": {"entry": "index.html"}})
    for purpose, error in [("preview", "scenes"), ("final", "designated")]:
        with pytest.raises(PolicyDenied, match=error):
            execute_tool(project, "video_compose", {"operation": "render", "visual_purpose": purpose})
    (project / "composition").mkdir(exist_ok=True)
    (project / "composition/index.html").write_text("premature animation")
    with pytest.raises(ValueError, match="before inspect"):
        advance(project, "scenes", phases()["scenes"])


@media
@pytest.mark.parametrize("independent", [True, False])
def test_build_bound_to_approved_source_and_master(tmp_path, independent):
    project = split(tmp_path, critical=independent)
    work = {"composition": {"entry": "animation.py"}}
    if independent:
        run = StageReview(project, "build")
        packet = run.freeze(run.criteria_packet(), TESTS, host=capabilities(), coordinator="producer",
                            designer=agent("designer"))
        assert packet["director"] == next_action(project)["director"]
        with pytest.raises(CheckpointValidationError, match="scenes"):
            run.submit(agent("director"), work)
    prepare(project)
    path = "renders/master.mp4"
    render(project, project / path)
    advance(project, "preview", {"video": path, "master": True})
    assert advance(project, "ready", {"s0": "Disc crossed rail"})["next"] == "submit"
    with pytest.raises(ValueError, match="Start compose"):
        capture(project, path)
    if independent:
        run.submit(agent("director"), work)
        save(run, work, run.record(agent("critic"), result(run)))
    else:
        with pytest.raises(CheckpointValidationError, match="composition.entry"):
            write_checkpoint(tmp_path, "film", "build", "completed", {"composition": {"entry": "wrong"}})
        write_checkpoint(tmp_path, "film", "build", "completed", work)
    assert next_action(project)["stage"] == "compose"
    write_checkpoint(tmp_path, "film", "compose", "in_progress", {})
    assert capture(project, path)["s0"]["proof"]
    (project / "animation.py").write_text("later change")
    action = next_action(project)
    assert action["stage"] == "build" and action["visual"]["next"] == "sources"


@media
def test_renamed_preview_cannot_be_an_export(tmp_path):
    project = start(tmp_path)
    prepare(project)
    path = "renders/preview.mp4"
    render(project, project / path)
    advance(project, "preview", {"video": path})
    advance(project, "ready", {"s0": "Disc crossed rail"})
    shutil.copyfile(project / path, project / "renders/renamed.mp4")
    with pytest.raises(ValueError, match="Identical preview"):
        capture(project, "renders/renamed.mp4")


def test_moving_label_with_stationary_subject(tmp_path):
    project = start(tmp_path)
    for phase, data in phases().items():
        advance(project, phase, data)
    scene = json.loads((project / "artifacts/scenes/s0.json").read_text())
    def fake(t):
        image = draw(scene, .1)
        ImageDraw.Draw(image).text((int(t*80), 4), "moving label", fill="white")
        return image
    with pytest.raises(ValueError, match="missing landmark"):
        check_pixels(scene, fake)
    with pytest.raises(ValueError, match="intermediate"):
        check_pixels(scene, lambda t: draw(scene, t if t in (.1, .4, .6) else .1), clock=lambda t: t)


def test_contact_gap_and_continuity(tmp_path):
    project = start(tmp_path, 2)
    data = phases(2)
    data["sets"]["s0"]["objects"]["pad"] = dict(job="Base", design="Slab", support="Ground")
    data["layout"]["s0"]["placements"]["pad"] = dict(box=[110, 70, 26, 8], z=0)
    data["staging"]["s1"]["carry"] = ["disc"]
    motion = data.pop("motion")
    for phase, payload in data.items():
        advance(project, phase, payload)
    motion["s0"]["actions"][0]["relation"] = dict(kind="contact", target="pad", anchor=[.5, 1],
        target_anchor=[.5, 0], target_color="#ffffff")
    with pytest.raises(ValueError, match="contact fails"):
        advance(project, "motion", motion)
    del motion["s0"]["actions"][0]["relation"]
    with pytest.raises(ValueError, match="discontinuous"):
        advance(project, "motion", motion)


@pytest.mark.skipif(not shutil.which("node"), reason="Requires Node for JS parity")
def test_javascript_sampler_matches_python(tmp_path):
    project = start(tmp_path)
    prepare(project)
    scene = json.loads((project / "artifacts/scenes/s0.json").read_text())
    runtime = project / "artifacts/visual/timeline.js"
    samples = subprocess.check_output(["node", "-e", """
        require(process.argv[1])
        console.log(JSON.stringify([0,.1,.25,.46,.9].map(t => OMTimeline.sample("s0",t).disc)))
    """, str(runtime)])
    for t, actual in zip([0, .1, .25, .46, .9], json.loads(samples), strict=True):
        expected = pose_at(scene, t)["disc"]
        assert actual["box"] == pytest.approx(expected["box"])
        assert actual["angle"] == pytest.approx(expected["angle"])


def test_frozen_14_keeps_compose_and_original_phases(tmp_path):
    project = frozen(tmp_path, dict(example(), version="1.4"))
    plan = load_plan(project)
    assert plan.visual_process and not plan.directed
    assert "sources" not in plan.manifest()["stages"][-1]["artwork"]["process"]
    assert Plan.model_validate(example()).directed


def test_rejects_mismatched_runtime_and_late_module(tmp_path):
    project = start(tmp_path)
    prepare(project)
    folder = project / "composition"
    folder.mkdir(exist_ok=True)
    entry = folder / "index.html"
    entry.write_text('<script src="timeline.js"></script><script>OMTimeline.sample("s0",0)</script>')
    timeline = folder / "timeline.js"
    timeline.write_text("old")
    payload = dict(entry="composition/index.html", sources=["composition/index.html"])
    with pytest.raises(ValueError, match="stale timeline"):
        advance(project, "sources", payload)
    shutil.copyfile(project / "artifacts/visual/timeline.js", timeline)
    advance(project, "sources", payload)
    (folder / "overlay.js").write_text("updated subtitles")
    assert "New composition source" in next_action(project)["visual"]["stale"]


def test_wrong_rotation_and_missing_contact_pixels(tmp_path):
    from PIL import Image
    from lib.visual_actions import point
    project = start(tmp_path)
    for phase, data in phases().items():
        advance(project, phase, data)
    scene = json.loads((project / "artifacts/scenes/s0.json").read_text())
    action = scene["actions"][0]
    scene["board"]["objects"]["pad"] = dict(box=[110, 56, 26, 8], z=0)
    action["landmarks"] = [dict(uv=[.1,.5], color="#ed8730"), dict(uv=[.9,.5], color="#ed8730")]
    action["relation"] = dict(kind="contact", target="pad", anchor=[.5, .5],
                              target_anchor=[.5, 0], target_color="#ffffff")

    def frame(at, error):
        pose = pose_at(scene, at)["disc"]
        pose["angle"] += error
        image = Image.new("RGB", (160, 90), "black")
        pen = ImageDraw.Draw(image)
        for mark in action["landmarks"] + [dict(uv=[.5,.5])]:
            x, y = point(pose, mark["uv"])
            pen.rectangle((x-1, y-1, x+1, y+1), fill="#ed8730")
        return image

    with pytest.raises(ValueError, match="missing landmark"):
        check_pixels(scene, lambda t: frame(t, 35))
    with pytest.raises(ValueError, match="missing rendered contact"):
        check_pixels(scene, lambda t: frame(t, 0))


def test_missing_director_can_be_recovered_without_losing_design(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from lib.production import run
    project = split(tmp_path)
    monkeypatch.setattr("lib.production.PROJECTS_DIR", tmp_path)
    advance(project, "scenes", phases()["scenes"])
    (project / "artifacts/director.json").write_text("{}")
    assert "stale" in next_action(project)["visual"]
    resumed = run(SimpleNamespace(command="start", project="film"))
    assert resumed["visual"]["next"] == "direction"
    assert resumed["director"] == json.loads((project / "artifacts/director.json").read_text())
