"""Exercise the authored workflow, including real decoded frames when installed."""

import json
import shutil
from copy import deepcopy
from math import dist

import pytest

from examples.revideo.studies import apple, descent, lever, water
from lib.checkpoint import init_project, write_checkpoint
from lib.export_probe import probe_output
from lib.production import execute_tool, next_action
from lib.production_plan import Plan, load_plan
from lib.production_policy import PolicyDenied
from lib.revideo_render import ENGINE, browser, run_stage
from lib.revideo_scene import Animation, EventDesign, compile_scene, sample, world_at
from lib.visual_actions import point
from lib.visual_workflow import advance, capture, require_render


def build(study, previous=None):
    data = study.inputs()
    key = study.name
    data["events"][key] = EventDesign.model_validate(study.events).model_dump()
    data["motion"][key] = Animation.model_validate(study.motion).model_dump()
    stage = deepcopy(study.staging)
    stage["carry"] = []
    for beat in stage["beats"]:
        beat["at"] = study.events["cues"][beat["at"]]
    data["staging"][key] = stage
    return compile_scene(key, data["scenes"]["scenes"][0], data, [960, 540], previous)


def test_revideo_policy():
    plan = lever().plan
    with pytest.raises(ValueError, match="code animation"):
        Plan.model_validate(dict(plan, permissions={"allow_code_animation": False}))
    with pytest.raises(ValueError, match="mode"):
        Plan.model_validate(dict(plan, mode="direct"))
    plan["steps"][0]["tools"] = ["video_compose"]
    with pytest.raises(ValueError, match="revideo_compose"):
        Plan.model_validate(plan)


def test_dependency_graph_and_camera_only_motion():
    study = lever()
    next(s for s in study.events["steps"] if s["id"] == "tip")["after"] = []
    with pytest.raises(ValueError, match="preceding process"):
        build(study)
    study = lever()
    next(s for s in study.events["steps"] if s["id"] == "walk")["after"] = ["tip"]
    with pytest.raises(ValueError, match="must finish"):
        build(study)
    study = lever()
    study.motion["shots"].append(dict(start=2, framing="pan", purpose="slide", center=[450, 270]))
    study.motion["moves"]["walk"] = {}
    with pytest.raises(ValueError, match="camera or opacity"):
        build(study)
    study = lever()
    study.motion["moves"].pop("tip")
    with pytest.raises(ValueError, match="bind every"):
        build(study)
    study = lever()
    study.motion["actions"][1]["end"] = 4
    with pytest.raises(ValueError, match="missing subject"):
        build(study)


def test_parent_motion_changes_pear_and_bird_and_can_be_retimed():
    base = build(lever())
    early = world_at(base, 1)
    mid = world_at(base, 3.4)
    end = world_at(base, 4.6)
    assert early["bird"]["x"] < mid["bird"]["x"]
    assert end["pear"]["y"] < mid["pear"]["y"]
    assert end["bird"]["y"] > mid["bird"]["y"]
    assert end["pivot"] == early["pivot"]
    changed = lever()
    changed.motion["moves"]["walk"]["delta"][0] -= 60
    assert world_at(build(changed), 3.4)["bird"]["x"] < mid["bird"]["x"] - 50
    retimed = lever()
    retimed.events["cues"]["cue2"] = 3.9
    assert world_at(build(retimed), 3.8)["beam"]["angle"] == -8
    assert world_at(base, 3.8)["beam"]["angle"] > -8
    broken = lever()
    broken.motion["nodes"]["beam"]["parent"] = "wing"
    with pytest.raises(ValueError, match="cycle"):
        build(broken)


def test_release_preserves_position_and_contact():
    scene = build(apple())
    for t in (1.2 - 1e-8, 1.2, 1.2 + 1e-8):
        assert world_at(scene, t)["apple"]["x"] == pytest.approx(480)
    assert world_at(scene, 1.7)["apple"]["y"] == pytest.approx(107 + 102 / 4)
    p = sample(scene, 2.2)
    assert dist(point(p["apple"], [0.5, 1]), point(p["head"], [0.5, 0])) < 1e-5
    bad = apple()
    bad.motion["moves"]["drop"]["delta"][1] -= 20
    with pytest.raises(ValueError, match="contact fails"):
        build(bad)


def test_camera_and_world_cut():
    study = water()
    a = build(study)
    shot = study.motion["shots"][0]
    shot["center"] = [500, 270]
    study.motion["match_world"] = ["sun"]
    b = build(study, a)
    assert world_at(a, 0.4) == world_at(b, 0.4)
    first, second = sample(a, 0.4), sample(b, 0.4)
    for name, amount in [("sun", 5), ("lake", 20), ("leaves", 26)]:
        assert first[name]["box"][0] - second[name]["box"][0] == pytest.approx(amount)
    study.layout["placements"]["sun"]["box"][0] += 10
    with pytest.raises(ValueError, match="world pose"):
        build(study, a)


def test_constraints_and_ik():
    s = lever()
    s.motion["nodes"]["stand"]["pin"] = dict(target="pivot", anchor=[0.5, 0.5], radius=15)
    s.motion["nodes"]["wing"]["look_at"] = "sun"
    scene = build(s)
    p = world_at(scene, 2)
    assert dist([p["stand"]["x"], p["stand"]["y"]], [480, 336]) == pytest.approx(15)
    s = lever()
    s.motion["nodes"]["stand"]["arm"] = dict(target="pivot", lower="leaves", lengths=[50, 50])
    s.motion["nodes"]["leaves"].update(parent="stand", layer="middle")
    p = world_at(build(s), 2)
    a, b, c = ([p[n]["x"], p[n]["y"]] for n in ("stand", "leaves", "pivot"))
    assert dist(a, b) == pytest.approx(50)
    assert dist(b, c) == pytest.approx(50)


def prepare(tmp_path, factory, reference=None):
    from examples.revideo.prepare import apply_reference, reference_inputs

    data = factory().inputs()
    if reference:
        reference_inputs(data)
    p = init_project("film", title="Test", production_plan=data.pop("plan"), pipeline_dir=tmp_path)
    if reference:
        before = data["motion"]["lever"]["style"]["materials"]["jade"]["fill"]
        cues = apply_reference(p, data, reference)
        assert data["motion"]["lever"]["style"]["materials"]["jade"]["fill"] != before
        assert next_action(p)["director"]["reference"]["palette"] == cues["palette"]
    write_checkpoint(tmp_path, "film", "compose", "in_progress", {})
    for phase, payload in data.items():
        assert next_action(p)["visual"]["next"] == phase
        advance(p, phase, payload)
    return p


def test_stages_and_stale_receipts(tmp_path):
    p = prepare(tmp_path, lever)
    with pytest.raises(ValueError, match="Inspect"):
        run_stage(p, "bind")
    with pytest.raises(PolicyDenied, match="keyframes"):
        execute_tool(p, "revideo_compose", {"mode": "preview", "visual_purpose": "preview"})
    with pytest.raises(ValueError, match="Missing or stale"):
        advance(p, "keyframes", {"lever": []})
    # A declared phase can be re-submitted directly. No compiled state leaks into it.
    raw = json.loads((p / "artifacts/visual/motion.json").read_text())
    assert "order" not in raw["lever"]
    advance(p, "motion", raw)
    assert next_action(p)["visual"]["next"] == "keyframes"


@pytest.mark.skipif(
    not (
        browser()
        and shutil.which("ffmpeg")
        and shutil.which("ffprobe")
        and (ENGINE / "node_modules/@revideo/2d").is_dir()
    ),
    reason="Run make install-revideo with Chromium",
)
@pytest.mark.parametrize(
    "factory,reference",
    [
        (lever, None),
        (apple, None),
        (water, None),
        (descent, None),
        (lever, ENGINE.parent / "examples/revideo/water.mp4"),
    ],
)
def test_export(tmp_path, factory, reference):
    study = factory()
    p = prepare(tmp_path, factory, reference)
    stills = run_stage(p, "stills")
    assert all((p / i["mask"]).is_file() and i["visible"] for i in stills["inspection"])
    advance(p, "inspect", {study.name: "Fixture assertion: focus survives the contrast and pose checks."})
    bound = run_stage(p, "bind")
    master = factory != lever
    output = run_stage(p, "master" if master else "preview", fps=20)
    assert output["next"] == "ready"
    advance(
        p, "ready", {study.name: "Fixture assertion: decoded action landmarks match at beats and midpoints."}
    )
    if not master:
        assert probe_output(p / output["video"])["resolution"] == "480x270"
        output = run_stage(p, "final", fps=20)
    video = output["video"]
    assert probe_output(p / video)["resolution"] == "960x540"
    proof = capture(p, video)[study.name]
    assert len(proof["frames"]) == len(study.staging["beats"])
    meta = {
        video: {
            study.name: dict(
                proof=proof["proof"],
                weakest=0,
                decision="Keep this test fixture.",
                observations=[b["action"] for b in study.staging["beats"]],
            )
        }
    }
    report = dict(
        version="1.0",
        outputs=[dict(path=video, format="mp4", resolution="960x540", duration_seconds=6)],
        metadata=dict(artwork=meta),
    )
    write_checkpoint(tmp_path, "film", "compose", "completed", dict(render_report=report))
    assert next_action(p)["action"] == "finished"
    (p / bound["entry"]).write_text("{}")
    with pytest.raises(ValueError, match="Changed sources"):
        require_render(p, load_plan(p))


def test_narration_retiming_and_ambiguity():
    from lib.revideo_scene import resolve_cues

    events = {
        "s1": {"cues": {"landing": 4.5}, "narration": {"leap": dict(section="verb", edge="end", offset=-0.2)}}
    }
    staging = {"s1": {"beats": [{"at": "leap"}, {"at": "landing"}]}}
    script = {"sections": [{"id": "verb", "end_seconds": 2.2}]}
    for duration in (2.2, 3.2):
        script["sections"][0]["end_seconds"] = duration
        result = resolve_cues(staging, events, [script])
        assert result["s1"]["beats"][0]["at"] == pytest.approx(duration - 0.2)
        assert staging["s1"]["beats"][0]["at"] == "leap"
    with pytest.raises(ValueError, match="one approved"):
        resolve_cues(staging, events, [script, script])


def test_semantic_actions():
    from lib.revideo_scene import Movement

    leap = Movement(behavior="jump", delta=[150, 0])
    assert leap.via[1] < -60
    assert Movement(behavior="bounce").stride == 3
    assert Movement(behavior="walk", delta=[100, 0]).hop > 0
    with pytest.raises(ValueError, match="downwards"):
        Movement(behavior="fall", delta=[10, -20])


def test_alternating_steps_keep_support_foot_on_plank():
    scene = build(lever())
    start = world_at(scene, 1.0)
    swinging = world_at(scene, 1.2)
    assert swinging["right"]["x"] == start["right"]["x"]
    assert swinging["left"]["x"] > start["left"]["x"]
    assert world_at(scene, 1.4)["left"]["x"] == pytest.approx(world_at(scene, 1.6)["left"]["x"])


def test_release_carries_velocity_and_free_fall_has_no_plume():
    from lib.revideo_dynamics import evaluate

    scene = build(descent())
    plan = scene["revideo"]["nodes"]["pod"]["dynamics"]
    assert evaluate(plan, 0.8)[1] == pytest.approx([80, 40])
    assert evaluate(plan, 1.8)[1] == pytest.approx([80, 100])
    assert world_at(scene, 1.3)["jet"]["opacity"] == 0
    for axis in ("x", "y"):
        p, q, r = [world_at(scene, t)["pod"][axis] for t in (0.7999, 0.8, 0.8001)]
        assert (q - p) / 0.0001 == pytest.approx((r - q) / 0.0001, abs=0.005)
    assert sample(scene, 1.5) == sample(json.loads(json.dumps(scene)), 1.5)
    study = descent()
    study.motion["nodes"]["pod"]["velocity"] = [300, 0]
    with pytest.raises(ValueError, match="inherits"):
        build(study)


def test_steering_braking_and_secondary_motion_share_one_clock():
    from lib.revideo_dynamics import evaluate

    scene = build(descent())
    plan = scene["revideo"]["nodes"]["pod"]["dynamics"]
    assert evaluate(plan, 2.55)[1] == pytest.approx([50, 100])
    assert evaluate(plan, 3.3)[1] == pytest.approx([20, 100])
    assert evaluate(plan, 4.05)[1] == pytest.approx([10, 50])
    assert evaluate(plan, 4.8)[1] == [0, 0]
    assert [s["intent"] for s in scene["motion_review"]] == [
        "separate",
        "steer",
        "steer",
        "brake",
        "touchdown",
    ]
    assert world_at(scene, 2.6)["jet"]["angle"] < world_at(scene, 4.0)["jet"]["angle"] < 0
    assert world_at(scene, 4.2)["jet"]["opacity"] > 0.9
    assert world_at(scene, 4.8)["jet"]["opacity"] == 0
    assert world_at(scene, 3)["port_wash"]["opacity"] == 0
    assert world_at(scene, 4.8)["port_wash"]["opacity"] > world_at(scene, 5.2)["port_wash"]["opacity"] > 0


@pytest.mark.parametrize(
    ("step", "move", "reason"),
    [
        ("slow", {"acceleration": [0, 100]}, "braking"),
        ("slow", {"end_velocity": [-5, -1]}, "braking"),
        ("correct", {"end_velocity": [40, 50]}, "heading"),
        ("land", {"end_velocity": [0, 5]}, "descend to rest"),
        ("land", {"delta": [0, 18]}, "rigid dynamics"),
        ("land", {"acceleration": [0, 0], "end_velocity": [0, 0]}, "Choose acceleration"),
    ],
)
def test_reject_impossible_intents(step, move, reason):
    study = descent()
    study.motion["moves"][step] = move
    with pytest.raises(ValueError, match=reason):
        build(study)


def test_reject_wrong_cause_release_and_contact():
    study = descent()
    study.events["steps"][1]["during"] = "slow"
    with pytest.raises(ValueError, match="during"):
        build(study)
    study = descent()
    study.motion["nodes"]["pod"]["release"] = 2
    with pytest.raises(ValueError, match="before release"):
        build(study)
    study = descent()
    study.motion["actions"][0]["relation"]["anchor"][0] = 0.7
    with pytest.raises(ValueError, match="shared anchor"):
        build(study)
    for ground, message in [(430, "penetration"), (480, "reach ground")]:
        study = descent()
        study.motion["nodes"]["pod"]["ground"] = ground
        with pytest.raises(ValueError, match=message):
            build(study)


def test_feet_lock_and_bad_hinge_is_caught_between_beats():
    scene = build(descent())
    for t in (4.8, 5.12, 5.9):
        poses = sample(scene, t)
        for name, u, target in (("port", 0.2, 0.35), ("starboard", 0.8, 0.65)):
            assert point(poses[name], [u, 1]) == pytest.approx(point(poses["deck"], [target, 0]))
    study = descent()
    for side in ("port", "starboard"):
        study.motion["nodes"][side]["angle"] *= -1
        study.motion["moves"][side]["turn"] *= -1
    with pytest.raises(ValueError, match="supports cross"):
        build(study)
    study = descent()
    study.step("slip", "port", "secondary", 5, 6, "Wrong drift", {"delta": [30, 0]})
    with pytest.raises(ValueError, match="stay planted"):
        build(study)


def test_camera_guard_preserves_rotated_group_and_rejects_exposed_edges():
    scene = build(descent())
    scene["revideo"]["shots"][0].update(center=[710, 150], zoom=3, angle=13)
    poses = sample(scene, 1.4)
    for name in ("carrier", "pod"):
        for uv in ((0, 0), (0, 1), (1, 0), (1, 1)):
            x, y = point(poses[name], uv)
            assert 47.99 <= x <= 912.01 and 26.99 <= y <= 513.01
    bad = descent()
    bad.motion["cover"] = "deck"
    with pytest.raises(ValueError, match="backdrop edge"):
        build(bad)


def test_ballistic_apex_and_cross_cut_inertia():
    study = water()
    study.motion["nodes"]["sun"].update(velocity=[1, 0])
    first = build(study)
    next_study = water()
    next_study.motion["match_world"] = ["sun"]
    next_study.layout["placements"]["sun"]["box"][0] += 6
    second = build(next_study, first)
    assert world_at(second, 2)["sun"]["x"] == world_at(first, 0)["sun"]["x"] + 8
    next_study.motion["nodes"]["sun"]["velocity"] = [2, 0]
    with pytest.raises(ValueError, match="velocity discontinuity"):
        build(next_study, first)
    # Endpoints above ground can still hide a penetration in between.
    bad = water()
    bad.motion["nodes"]["sun"].update(velocity=[1, 100], ground=140)
    bad.step("curve", "sun", "secondary", 0, 1, "Upward force", {"acceleration": [0, -160]}, intent="steer")
    with pytest.raises(ValueError, match="penetration"):
        build(bad)


def test_decoded_quarter_frame_catches_jump_hidden_at_midpoint():
    from PIL import Image, ImageDraw

    from lib.visual_actions import check_pixels

    scene = build(descent())
    action = scene["actions"][0]
    scene["actions"] = [action]
    mark = action["landmarks"][0]

    def draw(at):
        frame = Image.new("RGB", (960, 540), "white")
        # At 25 percent, hold the previous beat. The midpoint still matches.
        pose = sample(scene, 0.8 if at == 1.05 else at)["pod"]
        x, y = point(pose, mark["uv"])
        ImageDraw.Draw(frame).rectangle((x - 5, y - 5, x + 5, y + 5), fill=mark["color"])
        return frame

    with pytest.raises(ValueError, match="dynamic landmark at 1.05"):
        check_pixels(scene, draw, clock=lambda t: t)


def test_unpowered_drift_and_wrong_exhaust_attachment():
    study = water()
    study.motion["nodes"]["sun"]["velocity"] = [20, 10]
    study.step("sun_glide", "sun", "secondary", 0, 1, "Glide", {}, intent="coast")
    scene = build(study)
    assert world_at(scene, 2)["sun"]["x"] == pytest.approx(780)
    study.motion["moves"]["sun_glide"] = {"acceleration": [2, 5]}
    with pytest.raises(ValueError, match="coasting"):
        build(study)
    study = descent()
    study.motion["nodes"]["jet"]["angle"] = 180
    with pytest.raises(ValueError, match="exhaust"):
        build(study)


def test_physical_guidance_and_review_survive_resume(tmp_path):
    data = descent().inputs()
    p = init_project("valley", title="Motion", production_plan=data.pop("plan"), pipeline_dir=tmp_path)
    write_checkpoint(tmp_path, "valley", "compose", "in_progress", {})
    for phase, payload in data.items():
        if phase in {"events", "motion"}:
            assert "guidance" in next_action(p)["visual"]
        result = advance(p, phase, payload)
    compiled = json.loads((p / "artifacts/scenes/descent.json").read_text())
    assert result["boards"]["descent"]["motion_review"] == compiled["motion_review"]
    assert compiled["motion_review"][-1]["end_velocity"] == [0, 0]
