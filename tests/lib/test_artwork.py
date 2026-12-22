"""Authored Auto design, actual local frames, recovery and one-pass dispatch."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from pathlib import Path
import shutil
import subprocess

from PIL import Image
import pytest

from lib.artwork import Board, make_study, read_study, verify_studies
from lib.execution_limits import ProductionPaused, reserve, settle
from lib.file_digest import fingerprint
from lib.independent_review import StageReview
from lib.production import next_action
from lib.production_plan import Plan
from tests.lib.test_adaptive_production import create, example
from tests.lib.test_independent_review import TESTS, agent, capabilities, result, save


def test_auto_adds_craft_without_changing_permissions_or_order(tmp_path):
    data = example()
    spec = Plan.model_validate(data).manifest()["stages"]
    assert [s["name"] for s in spec] == ["balances", "visual_test", "compose"]
    assert "artwork" not in spec[0]
    for s in spec[1:]:
        assert s["artwork"]["canvas"] == "1920x1080"
        assert {"scene_design", "illustration", "spatial_layout", "staging",
                "render_study"} <= s["skill_contracts"].keys()
    assert spec[-1]["tools_available"] == data["steps"][-1]["tools"]
    for other in [dict(data, version="1.0"), example("direct"), dict(example("direct"), mode="auto")]:
        assert all("artwork" not in s for s in Plan.model_validate(other).manifest()["stages"])
    assert next_action(create(tmp_path, data))["review_policy"] == "single_pass"


def test_layout_and_visibility(tmp_path):
    board = example("staging")
    model = Board.model_validate(board)
    assert list(model.poses())[-1][1]["pivot"] == model.objects["pivot"].box
    project = create(tmp_path, example())
    report = make_study(project, board)
    assert Image.open(report["sheet"]).size == (1152, 240)
    assert report["blocking"] == make_study(project, board)["blocking"]
    for change in [dict(at=.1), dict(focus="missing"), dict(move={"bird": None}),
                   dict(move={"bird": [-200, 0, 30, 40]}), dict(move={"missing": None})]:
        invalid = deepcopy(board)
        invalid["beats"][1].update(change)
        with pytest.raises(ValueError):
            Board.model_validate(invalid)
    occluded = deepcopy(board)
    occluded["objects"]["beam"].update(z=10, box=[0, 0, 1920, 1080])
    assert "center of pear" in make_study(project, occluded)["inspect"][0]
    with pytest.raises(ValueError, match="inside"):
        make_study(project, board, "../other.mp4")


@pytest.mark.skipif(not shutil.which("ffmpeg") or not shutil.which("ffprobe"), reason="Needs FFmpeg")
def test_pixels_correction_and_tampering(tmp_path):
    from tests.lib.visual_fixtures import frozen
    project = frozen(tmp_path, dict(example(), resolution="160x90"))
    board = example("staging")
    board["canvas"] = [160, 90]
    board["objects"] = {"bar": dict(job="Rise", design="Stripe", support="Base", z=1, box=[0, 0, 80, 50])}
    for i, beat in enumerate(board["beats"]):
        beat.update(at=.1 + i*.2, focus="bar", move={})
    video = project / "renders/out.mp4"
    def render(color):
        subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i",
                        f"color=c={color}:s=160x90:d=1", str(video)], check=True)
        return make_study(project, board, "renders/out.mp4")

    before = render("red")
    after = render("blue")
    assert Image.open(after["frames"][0]).getpixel((50, 50))[2] > 240
    outputs = {"clip": dict(path="video", sha256=fingerprint(video))}
    study = dict(proof=after["proof"], previous=before["proof"], weakest=1,
                 decision="Higher contrast", correction="Change red to blue", observations=["a", "b", "c"])
    verify_studies(project, outputs, {"video": study})
    for patch in [dict(proof=before["proof"]), dict(previous=after["proof"]),
                  dict(observations=["a"]), dict(weakest=3), dict(correction=None)]:
        with pytest.raises(ValueError):
            verify_studies(project, outputs, {"video": {**study, **patch}})
    with pytest.raises(ValueError):
        verify_studies(project, outputs, {})
    Path(after["frames"][1]).write_bytes(b"not a frame")
    with pytest.raises(ValueError, match="frames changed"):
        read_study(project, after["proof"])


@pytest.mark.parametrize("role", ["om-criteria", "om-reviewer", "om-viewer", "om-arbiter", "om-unit:pear"])
def test_one_role_claim_even_on_restart_or_concurrent_calls(tmp_path, role):
    project = create(tmp_path, dict(example(), level="pro"))
    def claim(i):
        try:
            return reserve(project, "compose", label=role, task_id=f"client-{i}")
        except ProductionPaused:
            return None
    with ThreadPoolExecutor(2) as pool:
        claims = list(filter(None, pool.map(claim, range(2))))
    assert len(claims) == 1
    settle(project, claims[0], tokens=1)
    with pytest.raises(ProductionPaused, match="already dispatched"):
        reserve(project, "compose", label="openmontage:" + role, attempt=2)


def test_rejected_stage_pauses_instead_of_repeating_agents(tmp_path):
    plan = example()
    plan["steps"][0]["critical"] = True
    project = create(tmp_path, plan)
    run = StageReview(project, "balances")
    packet = run.criteria_packet()
    run.freeze(packet, TESTS, host=capabilities(), coordinator="ep", designer=agent("designer"))
    work = {"monthly_totals": [40]}
    run.submit(agent("creator"), work)
    save(run, work, run.record(agent("critic"), result(run, "balances")), "failed")
    assert next_action(project)["action"] == "paused"
    with pytest.raises(ProductionPaused, match="single review pass"):
        StageReview(project, "balances").freeze(packet, TESTS, host=capabilities(),
                                              coordinator="ep", designer=agent("new"))
