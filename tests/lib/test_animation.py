"""Exercise the authored workflow, including real decoded frames when installed."""

import json
import shutil
from copy import deepcopy
from math import dist

import pytest

from examples.pixijs.studies import apple, backend_inputs, descent, impact, lever, shot, transfer, water
from examples.pixijs.studies import capture as capture_study
from lib.checkpoint import write_checkpoint
from lib.export_probe import probe_output
from lib.production import execute_tool, next_action
from lib.production_plan import Plan, load_plan
from lib.production_policy import PolicyDenied
from lib.animation_camera import camera_model
from lib.animation_render import ENGINE, browser, run_stage
from lib.animation_scene import (
    Animation,
    EventDesign,
    _camera,
    camera_at,
    compile_scene,
    sample,
    world_at,
)
from lib.visual_actions import point
from lib.visual_workflow import advance, capture, require_render


def frozen_project(project_id, *, title, production_plan, pipeline_dir):
    """Exercise only the resume path for a saved 1.7 project. New films use Direct."""
    from lib.checkpoint import init_project
    from lib.production_plan import PLAN, digest

    project = init_project(project_id, title=title, production_plan=production_plan, pipeline_dir=pipeline_dir)
    saved = json.loads((project / PLAN).read_text())
    saved["version"] = "1.7"
    marker = json.loads((project / "project.json").read_text())
    marker["plan_id"] = digest(saved)
    (project / PLAN).write_text(json.dumps(saved))
    (project / "project.json").write_text(json.dumps(marker))
    return project


def build(study, previous=None):
    data = study.inputs()
    key = study.name
    data["events"][key] = EventDesign.model_validate(study.events).model_dump()
    data["motion"] = {key: Animation.model_validate(study.motion).model_dump()}
    stage = deepcopy(study.staging)
    stage["carry"] = []
    for beat in stage["beats"]:
        beat["at"] = study.events["cues"][beat["at"]]
    data["staging"][key] = stage
    return compile_scene(key, data["scenes"]["scenes"][0], data, [960, 540], previous)


def test_animation_policy():
    plan = lever().plan
    with pytest.raises(ValueError, match="code animation"):
        Plan.model_validate(dict(plan, permissions={"allow_code_animation": False}))
    with pytest.raises(ValueError, match="mode"):
        Plan.model_validate(dict(plan, mode="direct"))
    plan["steps"][0]["tools"] = ["video_compose"]
    with pytest.raises(ValueError, match="pixijs_compose"):
        Plan.model_validate(plan)


def test_backend_selection_and_isolation():
    from lib.animation_render import runtime_id
    from lib.animation_stream import shots

    scene = build(transfer())
    plan = backend_inputs(transfer(), "pixijs")["plan"]
    parsed = Plan.model_validate(plan)
    assert parsed.animation_tool == "pixijs_compose"
    with pytest.raises(ValueError, match="runtime"):
        Plan.model_validate(dict(plan, runtime="removed-backend"))
    assert list(shots([scene], 24, True, runtime_id(), {}))
    with pytest.raises(ValueError, match="Unknown animation backend"):
        runtime_id("unrecognized")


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


def review_fixture(status):
    request = status["review"]
    return dict(
        revision=request["revision"],
        scenes={
            key: dict(
                evidence={item: f"Fixture check for {key} / {item}" for item in items},
                decision="Accept test fixture",
                accepted=True,
            )
            for key, items in request["scenes"].items()
        },
    )


def submit_fixture(project, drafts):
    current = next_action(project)["visual"]
    while current["next"] != "keyframes":
        phase = current["next"]
        assert next_action(project)["visual"]["next"] == phase
        if phase in {"events", "motion", "blocking"}:
            assert current["guidance"]
        payload = (
            review_fixture(current) if "review" in current else (None if phase == "motion" else drafts[phase])
        )
        current = advance(project, phase, payload)
    return current


def prepare(tmp_path, factory, reference=None, runtime="pixijs"):
    from examples.pixijs.prepare import apply_reference, reference_inputs

    data = backend_inputs(factory(), runtime)
    if reference:
        reference_inputs(data)
    p = frozen_project("film", title="Test", production_plan=data.pop("plan"), pipeline_dir=tmp_path)
    if reference:
        before = data["direction"]["treatments"]["lever"]["style"]["materials"]["jade"]["fill"]
        cues = apply_reference(p, data, reference)
        assert data["direction"]["treatments"]["lever"]["style"]["materials"]["jade"]["fill"] != before
        assert next_action(p)["director"]["reference"]["palette"] == cues["palette"]
    write_checkpoint(tmp_path, "film", "compose", "in_progress", {})
    submit_fixture(p, data)
    return p


def test_stages_and_stale_receipts(tmp_path):
    p = prepare(tmp_path, lever)
    with pytest.raises(ValueError, match="Inspect"):
        run_stage(p, "bind")
    with pytest.raises(PolicyDenied, match="keyframes"):
        execute_tool(p, "pixijs_compose", {"mode": "preview", "visual_purpose": "preview"})
    with pytest.raises(ValueError, match="Missing or stale"):
        advance(p, "keyframes", {"lever": []})
    # A declared phase can be re-submitted directly. No compiled state leaks into it.
    raw = json.loads((p / "artifacts/visual/motion.json").read_text())
    assert "order" not in raw["lever"]
    with pytest.raises(ValueError, match="locked"):
        advance(p, "motion", raw)
    advance(p, "motion", None)
    assert next_action(p)["visual"]["next"] == "keyframes"


requires_browser = pytest.mark.skipif(
    not (
        browser()
        and shutil.which("ffmpeg")
        and shutil.which("ffprobe")
        and (ENGINE / "node_modules/@pixi/3d").is_dir()
    ),
    reason="Run make install-animation with Chromium",
)


@requires_browser
@pytest.mark.parametrize("factory", [lever, apple, water, descent])
def test_auto_flat_preview(tmp_path, factory):
    study = factory()
    del study.motion["shots"]
    project = prepare(tmp_path, lambda: study)
    stills = run_stage(project, "stills")
    assert all(i["visible"] for i in stills["inspection"])
    advance(
        project,
        "inspect",
        {study.name: "Fixture assertion: focus and action landmarks survived the auto cuts."},
    )
    run_stage(project, "bind")
    assert run_stage(project, "preview", fps=20)["next"] == "ready"
    # Replanning cannot leave a previous preview or timeline in the active artifacts.
    from lib.artifact_audit import audit

    root = project / "artifacts"
    assert audit(root)["consistency"] == "consistent"
    assert advance(project, "events", study.inputs()["events"])["next"] == "direction_review"
    assert all(
        not (root / "visual" / f"{name}.json").exists()
        for name in ("motion", "timeline", "preview", "sources", "keyframes", "inspect")
    )
    assert len(list((root / "history").glob("*/artifacts/visual/timeline.json"))) == 1
    assert audit(root)["consistency"] == "consistent"


@requires_browser
@pytest.mark.parametrize("runtime", ["pixijs"])
@pytest.mark.parametrize(
    "factory,reference",
    [
        (lever, None),
        (apple, None),
        (water, None),
        (descent, None),
        (capture_study, None),
        (transfer, None),
        (impact, None),
        (lever, ENGINE.parent / "examples/pixijs/water.mp4"),
    ],
)
def test_export(tmp_path, factory, reference, runtime):
    study = factory()
    p = prepare(tmp_path, factory, reference, runtime)
    stills = run_stage(p, "stills")
    state = json.loads((p / stills["state"]).read_text())
    assert state["runtime"] == runtime == stills["runtime"]
    assert state["frames"] == stills["inspection"]
    assert all(len(i["camera"]) == 8 and i["world"] and i["subject"] for i in state["frames"])
    assert all((p / i["mask"]).is_file() and i["visible"] for i in stills["inspection"])
    advance(p, "inspect", {study.name: "Fixture assertion: focus survives the contrast and pose checks."})
    bound = run_stage(p, "bind")
    master = factory != lever
    output = run_stage(p, "master" if master else "preview", fps=20)
    assert output["next"] == "ready"
    if factory == impact:
        expected = "pbr"
        assert stills["shading"] == output["shading"] == expected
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
        outputs=[
            dict(
                path=video,
                format="mp4",
                resolution="960x540",
                duration_seconds=study.plan["duration_seconds"],
            )
        ],
        metadata=dict(artwork=meta),
    )
    write_checkpoint(tmp_path, "film", "compose", "completed", dict(render_report=report))
    assert next_action(p)["action"] == "finished"
    (p / bound["entry"]).write_text("{}")
    with pytest.raises(ValueError, match="Changed sources"):
        require_render(p, load_plan(p))


def test_narration_retiming_and_ambiguity():
    from lib.animation_scene import resolve_cues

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
    from lib.animation_scene import Movement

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
    from lib.animation_dynamics import evaluate

    scene = build(descent())
    plan = scene["rig"]["nodes"]["pod"]["dynamics"]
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
    from lib.animation_dynamics import evaluate

    scene = build(descent())
    plan = scene["rig"]["nodes"]["pod"]["dynamics"]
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
    scene["rig"]["shots"][0].update(center=[710, 150], zoom=3, angle=13)
    poses = sample(scene, 1.4)
    for name in ("carrier", "pod"):
        for uv in ((0, 0), (0, 1), (1, 0), (1, 1)):
            x, y = point(poses[name], uv)
            assert 47.99 <= x <= 912.01 and 26.99 <= y <= 513.01
    bad = descent()
    bad.motion["cover"] = "deck"
    with pytest.raises(ValueError, match="backdrop edge"):
        build(bad)


def test_fixed_guard_does_not_pan_or_jump_when_blend_changes_keep():
    scene = build(descent())
    start = camera_at(scene, 0)
    for t in [1.8, 0.5, 1.8 - 1e-8, 1.4, 0, 1.8 + 1e-8]:
        assert camera_at(scene, t) == pytest.approx(start)


def test_same_focus_cut_matches_screen_position_and_respects_explicit_reframe():
    study = water()
    study.motion["shots"] = [shot(), shot(3, target="drop", offset=[-180, 0])]
    matched = build(study)
    assert matched["shot_list"][1]["cut_delta_px"] == [0, 0]
    study.motion["shots"][1]["match_cut"] = False
    authored = build(study)
    assert authored["shot_list"][1]["cut_delta_px"] == [72, -108]
    assert world_at(matched, 4) == world_at(authored, 4)
    study.motion["shots"] = [shot(zoom=1.1, end_zoom=1), shot(3, zoom=1.2, end_zoom=0.95)]
    first, second = build(study)["shot_list"]
    assert first["end_zoom"] == second["zoom"]
    assert 1.1 > second["zoom"] > 0.95


def test_contact_protection_and_persistent_anchor_are_independent_of_emphasis():
    study = apple()
    study.events["steps"][1]["emphasis"] = "detail"
    study.motion["shots"] = [shot(), shot(2, zoom=1.1)]
    with pytest.raises(ValueError, match="Hold the contact"):
        build(study)
    study.motion["shots"] = []
    released = build(study)
    assert not any(s["at"] == 2.2 for s in released["shot_list"])
    assert released["motion_review"][0]["post_contact_gap_px"] > 2
    relation = study.motion["actions"][0]["relation"]
    relation["after"] = "attach_subject"
    held = build(study)
    for at in (3.3, 2.2, 2, 4.8, 2.21):
        if at < 2.2:
            assert world_at(held, at) == world_at(released, at)
        else:
            poses = sample(held, at)
            assert point(poses["apple"], [0.5, 1]) == pytest.approx(point(poses["head"], [0.5, 0]))
    study.motion["moves"]["drop"]["delta"][1] -= 3
    with pytest.raises(ValueError, match="world gap"):
        build(study)


def test_spatial_contact_fits_projected_geometry_and_rejects_false_depth():
    study = apple()
    study.motion["shots"] = []
    for name in ("apple", "head"):
        size = study.layout["placements"][name]["box"][2:]
        part = dict(kind="rect", material="coral", position=[x / 2 for x in size])
        study.motion["nodes"][name].update(parts=[part], depth=180)
    scene = build(study)
    insert = scene["rig"]["shots"][1]
    assert insert["keep"] == ["apple", "head"]
    for at in [1.2, 2.2, 2.45, 3.59]:
        poses = sample(scene, at)
        for name in insert["keep"]:
            x, y, w, h = poses[name]["box"]
            assert 47.99 <= x < x + w <= 912.01 and 26.99 <= y < y + h <= 513.01
    study.motion["nodes"]["head"]["depth"] = 120
    with pytest.raises(ValueError, match="same depth plane"):
        build(study)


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
    p = frozen_project("valley", title="Motion", production_plan=data.pop("plan"), pipeline_dir=tmp_path)
    write_checkpoint(tmp_path, "valley", "compose", "in_progress", {})
    result = submit_fixture(p, data)
    compiled = json.loads((p / "artifacts/scenes/descent.json").read_text())
    assert result["boards"]["descent"]["motion_review"] == compiled["motion_review"]
    assert compiled["motion_review"][-1]["end_velocity"] == [0, 0]


@pytest.fixture(scope="module")
def recovery():
    return build(capture_study())


def test_auto_camera_directs_attention_and_holds_contact(recovery):

    assert [s["framing"] for s in recovery["shot_list"]] == [
        "wide",
        "low",
        "high",
        "insert",
        "medium",
        "wide",
    ]
    peak = recovery["timing"]["suspensions"]["load"]["peak"]
    assert peak == pytest.approx(11.04, abs=0.03)
    assert [s["at"] for s in recovery["shot_list"]] == [0, 2.4, 5, 8.5, peak - 0.35, 13.55]
    for side in ("west", "east"):
        x, _, width, _ = sample(recovery, peak)[side]["box"]
        assert 0 < x < x + width < 960

    def camera(t):
        return _camera(recovery, t, world_at(recovery, t))

    assert camera(2.4)[4] < 0 < camera(5)[4]
    assert camera(2.4)[2] < camera(4.9)[2]
    assert camera(9.8) == camera(10.2)
    assert camera(9)[2] > camera(0)[2]
    assert sample(recovery, 7.2) == sample(json.loads(json.dumps(recovery)), 7.2)


def test_true_elevation_and_landmark_reprojection(recovery):

    for t, sign in [(3, -1), (6, 1)]:
        frames = world_at(recovery, t)
        camera = _camera(recovery, t, frames)
        project = camera_model(camera, (960, 540))
        x, y = camera[:2]
        assert (project(x, y, 25)[1] - project(x, y, -25)[1]) * sign > 0
        assert project(x + 40, y, 25)[0] > project(x + 40, y, -25)[0]
        load = frames["load"]
        pose = sample(recovery, t)["load"]
        assert point(pose, [0.5, 0.2]) == pytest.approx(project(load["x"], load["y"], 0)[:2])
        # The cap and the bottom are different projected surfaces.
        caps = [face for face in pose["paths"] if len(face["xy"]) == 20]
        assert any((c["light"] - 1) * sign > 0 for c in caps)
    with pytest.raises(ValueError, match="near plane"):
        camera_model((0, 0, 1, 0, 0, 100), (960, 540))(0, 0, 100)


def test_wire_deflects_and_load_rebounds_in_support_space(recovery):
    def drop(t):
        frame = world_at(recovery, t)
        return frame["load"]["y"] - frame["ship"]["y"]

    dt = 0.0001
    assert (drop(10) - drop(10 - dt)) / dt == pytest.approx((drop(10 + dt) - drop(10)) / dt, abs=0.03)
    assert drop(11.45) > drop(10) + 24
    assert drop(15.8) == pytest.approx(drop(10) + 24, abs=0.04)
    for t in (10, 10.7, 11.45, 13.8, 15.8):
        poses = sample(recovery, t)

        frame = world_at(recovery, t)
        project = camera_model(_camera(recovery, t, frame), (960, 540))
        for cable, z in [("line", -32), ("foreline", 32)]:
            anchor = project(frame["load"]["x"], frame["load"]["y"], z)
            polyline = poses[cable]["paths"][0]["xy"]
            assert min(dist(anchor[:2], p) for p in polyline) < 0.01
    assert world_at(recovery, 14)["ship"]["y"] != world_at(recovery, 15)["ship"]["y"]


def test_bad_camera_and_false_contact_are_blocked():
    study = capture_study()
    study.motion["nodes"]["line"]["cable"]["sag"] = 20
    with pytest.raises(ValueError, match="misses cable"):
        build(study)
    study = capture_study()
    study.motion["shots"] = [shot(), shot(5, zoom=1.1)]
    with pytest.raises(ValueError, match="Hold the contact"):
        build(study)
    study = capture_study()
    study.motion["shots"] = [shot()]
    with pytest.raises(ValueError, match="Long single view"):
        build(study)
    study = water()
    study.motion["shots"][0]["pitch"] = 45
    with pytest.raises(ValueError, match="Pitch needs spatial"):
        build(study)


def test_slide_deck_and_moving_labels_cannot_pass():
    study = water()
    for step in study.events["steps"]:
        if step["phase"] in ("process", "reaction"):
            move = study.motion["moves"][step["id"]]
            move.pop("via", None)
            move.pop("behavior", None)
    with pytest.raises(ValueError, match="Slide-only"):
        build(study)
    study = lever()
    for action in study.motion["actions"]:
        study.motion["nodes"][action["subject"]]["parts"] = [dict(kind="text", data="Slide", material="ink")]
    with pytest.raises(ValueError, match="Moving labels"):
        build(study)


def test_planner_does_not_need_authored_shot_list_or_explicit_emphasis():
    study = capture_study()
    del study.motion["shots"]
    assert not any(s.get("emphasis") for s in study.events["steps"])
    shots = build(study)["shot_list"]
    assert [s["pitch"] for s in shots[:4]] == [0, -34, 56, 0]
    study = descent()
    del study.motion["shots"]
    shots = build(study)["rig"]["shots"]
    assert shots[1]["keep"] == ["pod", "carrier"]
    assert all(s["pitch"] == 0 and s["framing"] not in ("low", "high") for s in shots)
    assert not any(s["start"] == 5 for s in shots)


def test_explicit_pitch_blend_and_locked_camera_compatibility(recovery):

    copy = deepcopy(recovery)
    shot2 = copy["rig"]["shots"][1]
    shot2["blend"] = 1
    at = shot2["at"] + 0.5
    assert _camera(copy, at, world_at(copy, at))[4] == pytest.approx(-17)
    old = build(lever())
    assert len(old["shot_list"]) == 1
    assert "paths" not in sample(old, 0.5)["bird"]


def test_follow_accounts_for_subject_depth(recovery):
    scene = deepcopy(recovery)
    shot = scene["rig"]["shots"][1]
    shot.update(lag=0, offset=[0, 0])
    scene["rig"]["nodes"][shot["target"]]["depth"] = 80
    frames = world_at(scene, 3)
    target = frames[shot["target"]]
    project = camera_model(_camera(scene, 3, frames), (960, 540))
    assert project(target["x"], target["y"], 80)[:2] == pytest.approx((480, 270))


def test_camera_review_catches_repeated_angles_across_short_scenes():
    from lib.visual_workflow import _review_camera_sequence

    def board(at, pitch):
        return dict(inspect=[], shot_list=[dict(at=at, pitch=pitch, duration=5)])

    boards = dict(wide=board(0, 0), closer=board(5, 1), overhead=board(10, 56), level=board(15, 0))
    _review_camera_sequence(boards)
    assert "0–10s" in boards["closer"]["inspect"][0]
    assert all(not boards[key]["inspect"] for key in ("wide", "overhead", "level"))


@pytest.mark.parametrize("factory", [lever, apple, water, descent])
def test_auto_framing_preserves_flat_landmarks_and_contact(factory):
    study = factory()
    del study.motion["shots"]
    scene = build(study)
    beats = scene["board"]["beats"]
    width, height = scene["board"]["canvas"]
    for action in scene["actions"]:
        start, end = (beats[action[k]]["at"] for k in ("start", "end"))
        marks = [(action["subject"], m["uv"]) for m in action["landmarks"]]
        for j in range(17):
            poses = sample(scene, start + (end - start) * j / 16 if j < 16 else end)
            if j == 16 and (relation := action["relation"]):
                marks.extend(
                    [(action["subject"], relation["anchor"]), (relation["target"], relation["target_anchor"])]
                )
            for name, uv in marks:
                x, y = point(poses[name], uv)
                assert 0 <= x < width and 0 <= y < height


def test_depth_anchors_parent_motion_release_and_tracking():
    study = transfer()
    study.add(
        "tag",
        [285, 240, 7, 6],
        -5,
        "Label",
        [dict(kind="rect", material="jade", position=[3, 3], size=[7, 6], thickness=1)],
        depth=-302,
        parent="parcel",
        release=1,
    )
    scene = build(study)
    assert world_at(scene, 1.1)["tag"]["depth"] == pytest.approx(-39.5)
    assert world_at(scene, 2.6)["tag"]["depth"] == pytest.approx(223)
    assert world_at(scene, 2.6)["tag"]["x"] == world_at(scene, 0)["tag"]["x"]
    scene["rig"]["shots"][0].update(target="parcel", center=None)
    for t in (0, 0.5, 1.9):
        camera = camera_at(scene, t)
        state = world_at(scene, t)["parcel"]
        assert camera[7] == state["depth"]
        assert camera_model(camera, [960, 540])(state["x"], state["y"], state["depth"])[:2] == pytest.approx(
            [480, 270]
        )
    study = transfer()
    study.motion["nodes"]["plunger"]["depth"] += 4
    with pytest.raises(ValueError, match="world gap"):
        build(study)
    study = transfer()
    study.motion["depth_range"] = [-400, 130]
    with pytest.raises(ValueError, match="depth_range"):
        build(study)


def test_visibility_splits_crossing_faces_and_ignores_authored_order():
    from lib.animation_space import resolve_visibility

    def polygon(z, left, right):
        vertices = [(0, 0, left), (10, 0, right), (10, 10, right), (0, 10, left)]
        return dict(z=z, paths=[dict(vertices=vertices, width=0)])

    for z in (-1, 1):
        poses = dict(a=polygon(z, -10, 10), b=polygon(0, 0, 0))
        resolve_visibility(poses, 100)
        faces = sorted(
            (part["order"], key, part["xy"]) for key, pose in poses.items() for part in pose["paths"]
        )
        assert len(faces) == 3
        # Each end of a tilted face has a different visible object.
        for x, expected in ((1, "b"), (9, "a")):
            assert [key for _, key, xy in faces if min(p[0] for p in xy) < x < max(p[0] for p in xy)][
                -1
            ] == expected


def test_follow_and_small_rotation_need_no_tracking_paint():
    from io import StringIO
    from lib.animation_stream import _samples

    study = lever()
    shot = study.motion["shots"][0]
    shot.pop("center")
    shot["target"] = "bird"
    study.motion["moves"]["tip"]["turn"] = 0.35
    for action in study.motion["actions"]:
        action["landmarks"] = []
    scene = build(study)
    times = [b["at"] for b in scene["board"]["beats"]]
    assert sample(scene, times[1])["bird"]["box"] == sample(scene, times[2])["bird"]["box"]
    rig = scene["rig"]
    output = StringIO()
    _samples(output, scene, rig["shots"][0], [(i / 24, None) for i in range(5)], 24, False, {})
    setup, *frames = map(json.loads, output.getvalue().splitlines())
    tracks = {t["id"]: t for t in setup["setup"]["timeline"]["tracks"]}
    assert tracks["beam"]["moves"][0]["turn"] == 0.35
    assert tracks["bird"]["parent"] == "beam"
    assert all(not f["poses"] for f in frames)
    assert not frames[2]["check"]


@requires_browser
def test_pixijs_repeatable_projection_and_coverage(tmp_path):
    from lib.animation_render import _paint

    scene = build(transfer())
    count = len(scene["board"]["beats"])
    rendered = {}
    for runtime in ("first", "repeat"):
        folder = tmp_path / runtime
        folder.mkdir()
        _paint(folder, [scene], 24, "stills", None, runtime="pixijs")
        rendered[runtime] = [json.loads((folder / f"{i}.json").read_text()) for i in range(count)]
    for a, b in zip(rendered["first"], rendered["repeat"], strict=True):
        assert a["focus"] == b["focus"]
        assert a["world"] == b["world"]
        assert a["camera"] == b["camera"]
        assert a["subject"] == pytest.approx(b["subject"])
        assert dist(a["centroid"], b["centroid"]) < 2
        assert a["fraction"] == pytest.approx(b["fraction"], abs=0.04)


@requires_browser
@pytest.mark.parametrize("runtime", ["pixijs"])
def test_reuses_shots_and_rejects_changed_cache(tmp_path, runtime):
    project = prepare(tmp_path, apple, runtime=runtime)
    before = run_stage(project, "stills")
    assert before["cache"] == {"shots": 3, "reused": 0, "rendered_frames": 6}
    change = {"apple": {"shots": {2: {"center": [492, 268]}}}}
    current = advance(project, "layout", change, patch=True)
    while "review" in current:
        current = advance(project, current["next"], review_fixture(current))
    assert current["next"] == "keyframes"
    after = run_stage(project, "stills")
    assert after["cache"] == {"shots": 3, "reused": 2, "rendered_frames": 4}
    assert (project / before["keyframes"]["apple"][0]).read_bytes() == (
        project / after["keyframes"]["apple"][0]
    ).read_bytes()
    for path in (project / ".animation-cache").glob("*.bin"):
        path.write_bytes(b"corrupt")
    repaired = run_stage(project, "stills")
    assert repaired["cache"]["reused"] == 0


@requires_browser
def test_real_tracking_shot_survives_compression_without_color_marks(tmp_path):
    study = lever()
    shot = study.motion["shots"][0]
    shot.pop("center")
    shot["target"] = "bird"
    study.motion["moves"]["tip"]["turn"] = 0.35
    project = prepare(tmp_path, lambda: study)
    current = advance(project, "blocking", {"lever": {}})
    advance(project, current["next"], review_fixture(current))
    advance(project, "motion", None)
    scene = json.loads((project / "artifacts/scenes/lever.json").read_text())
    assert all(not action["landmarks"] for action in scene["actions"])
    run_stage(project, "stills")
    advance(project, "inspect", {"lever": "Test fixture with tracked anchor and tiny rotation."})
    run_stage(project, "bind")
    preview = run_stage(project, "preview", fps=20)
    assert preview["next"] == "ready"
    assert preview["motion_check"]["samples"] >= 5
    master = run_stage(project, "master", fps=20)
    assert master["cache"] == {"shots": 1, "reused": 1, "rendered_frames": 0}


def test_decoded_check_rejects_frozen_composite_and_invisible_action(tmp_path, monkeypatch):
    from PIL import Image
    from lib import animation_evidence as evidence

    scene = build(lever())
    probes, actions = evidence.inspection_plan([scene], 20)
    frame = Image.new("RGB", (160, 90), "navy")
    for i in probes:
        frame.save(tmp_path / f"ref-{i}.png")
    monkeypatch.setattr(evidence, "_decoded", lambda *args: ((i, frame) for i in probes))
    masks = {
        i: {n: dict(pixels=100, centroid=[45, 23], fraction=1) for n in names} for i, names in probes.items()
    }
    with pytest.raises(ValueError, match="frozen rendered action"):
        evidence.verify_export(tmp_path, 20, 120, probes, actions, masks)
    for data in masks.values():
        if "bird" in data:
            data["bird"]["pixels"] = 0
    with pytest.raises(ValueError, match="invisible throughout"):
        evidence.verify_export(tmp_path, 20, 120, probes, actions, masks)
    with pytest.raises(ValueError, match="composite mismatch"):
        evidence._compare(frame, Image.new("RGB", (80, 45), "white"), {}, 5)


def test_native_volume_stream_uses_reference_samples_only_for_checks():
    from io import StringIO
    from lib.animation_stream import _samples

    scene = build(transfer())
    rig = scene["rig"]
    output = StringIO()
    _samples(output, scene, rig["shots"][0], [(0, None), (1, None), (2, None)], 24, False, {})
    setup, first, middle, last = map(json.loads, output.getvalue().splitlines())
    timeline = setup["setup"]["timeline"]
    assert timeline["shot"]["yaw"] == -18
    tracks = {track["id"]: track for track in timeline["tracks"]}
    assert tracks["parcel"]["mesh"]
    assert any(m["depth_delta"] for m in tracks["parcel"]["moves"])
    assert len(first["cameraCheck"]) == 8
    assert first["worldCheck"]["parcel"]["depth"] != last["worldCheck"]["parcel"]["depth"]
    assert not middle["poses"] and not middle["check"] and "camera" not in middle
    assert "paths" not in first["check"]["parcel"]


@requires_browser
def test_native_ik_pin_and_tracking_with_real_optics(tmp_path):
    study = lever()
    nodes = study.motion["nodes"]
    nodes["stand"]["arm"] = dict(target="pivot", lower="leaves", lengths=[50, 50])
    nodes["leaves"].update(parent="stand", layer="middle")
    nodes["sun"]["pin"] = dict(target="pivot", anchor=[0.5, 0.5], radius=110)
    nodes["wing"]["look_at"] = "sun"
    study.motion["shots"] = [
        shot(target="bird", lag=0.12, look_ahead=0.035, end_zoom=1.06, focus_blur={"far": [1, 5]})
    ]
    study.motion["style"]["effects"] = {"middle": dict(contrast=1.04, bloom=0.35, threshold=0.9)}
    project = prepare(tmp_path, lambda: study)
    result = run_stage(project, "stills")
    assert all(item["visible"] > 0 for item in result["inspection"])
    assert result["cache"]["rendered_frames"] == len(study.staging["beats"])


@pytest.mark.parametrize(
    "curve",
    [f"{family}_{kind}" for family in ("quint", "expo", "circ") for kind in ("in", "out", "in_out")],
)
def test_directed_easing_endpoints(curve):
    from lib.animation_design import ease

    samples = [ease(i / 32, curve, {}) for i in range(33)]
    assert samples == sorted(samples)
    assert samples[0] == 0 and samples[-1] == 1


def test_window_bezier_and_event_cut_are_independent_of_frame_rate():
    s = apple()
    s.motion["moves"]["bend"].update(window=[0.25, 0.75], bezier=[0.3, 0.1, 0.7, 0.9])
    s.motion["shots"][1]["cut_on"] = dict(event="bend", edge="end")
    scene = build(s)
    assert scene["shot_list"][1]["at"] == pytest.approx(0.25 + 0.75 * (1.2 - 0.25))
    timing = scene["timing"]["events"]["bend"]
    assert timing["holds_seconds"] == pytest.approx([0.2375] * 2)
    assert len(timing["rotation_deg"]) == 16
    assert sum(timing["rotation_deg"]) == pytest.approx(3, abs=0.01)
    assert len(timing["coverage"]) == 1
    assert timing["coverage"][0]["end"] == pytest.approx(0.9625)
    assert "peak_speed" in scene["timing"]["events"]["drop"]["marks"]
    assert world_at(scene, 0.2)["branch"]["angle"] == -3
    assert world_at(scene, 0.725)["branch"]["angle"] == pytest.approx(-1.5)
    assert world_at(scene, 1.1)["branch"]["angle"] == 0
    s.motion["moves"]["bend"]["bezier"][0] = -1
    with pytest.raises(ValueError, match="x controls"):
        build(s)


@requires_browser
@pytest.mark.parametrize("runtime", ["pixijs"])
def test_directed_mixed_media_master(tmp_path, runtime):
    import subprocess
    import wave
    from examples.pixijs.studies import COLORS
    from lib.export_probe import probe_output

    s = apple()
    moves = s.motion["moves"]
    moves["bend"].update(
        window=[0, 0.85],
        bezier=[0.42, 0, 0.58, 1],
        drawing=[
            dict(
                part=0,
                morph="M0 0 Q170 47 350 0 L350 8 Q177 57 0 38 Z",
                trim_start=[0, 0.05],
                trim_end=[0.85, 1],
                stroke_width=[1, 3],
                dash_offset=[0, 24],
            )
        ],
    )
    moves["look"].update(overshoot=0.55)
    moves["release"].update(damping=9)
    moves["jolt"].update(ease="expo_out")
    moves["recoil"].update(
        ease="quint_out",
        emitter=dict(
            count=14, lifetime=0.4, spread=180, anchor=[0.5, 0], shape="spark", colors=[COLORS["gold"]]
        ),
    )
    style = s.motion["style"]
    style.update(transparent=True, vignette=0.2, lut="assets/identity.cube")
    style["materials"]["ink"].update(dash=[8, 6], stroke=COLORS["clay"], shadow_color=COLORS["ink"])
    style["materials"]["sun"]["gradient"] = dict(
        kind="radial",
        radius=76,
        stops=[dict(offset=i / 2, color=COLORS[c]) for i, c in enumerate(["cream", "sun", "gold"])],
    )
    s.motion["shots"][1].update(
        blend=0, transition=dict(kind="iris", duration=0.32), shutter=dict(samples=3, angle=180)
    )
    s.motion["nodes"]["sun"].update(reactive=dict(asset="assets/hit.wav", offset=2.2))
    s.events["grid"] = dict(bpm=100, beats={"cue1": 2})
    del s.events["cues"]["cue1"]
    s.events["sounds"] = [dict(event="drop", edge="contact", asset="assets/hit.wav")]
    drafts = backend_inputs(s, runtime)
    p = frozen_project("film", title="Test", production_plan=drafts.pop("plan"), pipeline_dir=tmp_path)
    assets = p / "assets"
    assets.mkdir(exist_ok=True)
    (assets / "identity.cube").write_text(
        "LUT_3D_SIZE 2\n" + "".join(f"{r} {g} {b}\n" for b in range(2) for g in range(2) for r in range(2))
    )
    with wave.open(str(assets / "hit.wav"), "wb") as wav:
        wav.setparams((1, 2, 48000, 0, "NONE", ""))
        wav.writeframes(b"\x00\x30" * 1200 + b"\x00\x00" * 1200)
    write_checkpoint(tmp_path, "film", "compose", "in_progress", {})
    submit_fixture(p, drafts)
    root = p / "artifacts/05_layout_staging/apple"
    assert probe_output(root / "animatic.mp4")["duration_seconds"] == pytest.approx(6)
    assert json.loads((root / "timing.json").read_text())["events"]["drop"]["marks"]["contact"] == 2.2
    run_stage(p, "stills", supersample=2)
    advance(p, "inspect", {"apple": "Fixture with an incoming iris and a moving branch."})
    run_stage(p, "bind")
    result = run_stage(p, "master", fps=12, profile="prores4444", supersample=2)
    assert result["sound_cues"][0]["at"] == 2.2
    path = p / result["video"]
    assert probe_output(path)["codec"] == "prores"
    audio = subprocess.check_output(
        ["ffmpeg", "-v", "error", "-i", str(path), "-ac", "1", "-ar", "48000", "-f", "s16le", "-"]
    )
    assert not any(audio[: 2 * 48000 * 2]) and any(audio[int(2.2 * 96000) : int(2.23 * 96000)])
    alpha = subprocess.check_output(
        [
            "ffmpeg",
            "-v",
            "error",
            "-i",
            str(path),
            "-frames:v",
            "1",
            "-vf",
            "alphaextract",
            "-pix_fmt",
            "gray",
            "-f",
            "rawvideo",
            "-",
        ]
    )
    assert min(alpha) < 5 and max(alpha) > 245


def test_invalid_drawing_and_matte_do_not_reach_the_renderer():
    s = apple()
    s.motion["moves"]["bend"]["drawing"] = [{"morph": "M0 0 Q1 2 3 4 Z"}]
    with pytest.raises(ValueError, match="matching SVG"):
        build(s)
    s.motion["moves"]["bend"]["drawing"] = [{"dash_offset": [0, 42]}]
    with pytest.raises(ValueError, match="dash lengths"):
        build(s)
    s = apple()
    s.motion["nodes"]["sun"]["matte"] = "sun"
    with pytest.raises(ValueError, match="separate flat matte"):
        build(s)


def test_reject_missing_editorial_sources_and_invalid_cut_times():
    s = apple()
    s.events["sounds"] = [dict(event="bend", edge="contact", asset="assets/hit.wav")]
    with pytest.raises(ValueError, match="Unresolved bend/contact"):
        build(s)
    s = apple()
    s.motion["shots"][1]["cut_on"] = dict(event="drop", edge="end", offset=0.3)
    with pytest.raises(ValueError, match="cuts are out of order"):
        build(s)
    s = apple()
    s.motion["style"]["transition"] = dict(kind="wipe", duration=0.3)
    with pytest.raises(ValueError, match="preceding shot"):
        build(s)


def test_cross_scene_match_uses_outgoing_art_and_revision_identity():
    from lib.animation_revision import scene_input

    s = apple()
    s.motion["style"]["transition"] = dict(kind="shape_match", source="sun", target="branch", duration=0.3)
    compiled = build(s, previous=build(apple()))
    assert compiled["rig"]["shots"][0]["transition"]["source"] == "sun"
    inputs = s.inputs()
    inputs["staging"]["apple"]["carry"] = []
    inputs["art"]["apple"]["match_world"] = []
    assert scene_input(inputs, "apple", "v", "A") != scene_input(inputs, "apple", "v", "B")
    s.motion["style"]["transition"]["source"] = "no_such_prop"
    with pytest.raises(ValueError, match="Missing shape match"):
        build(s, previous=build(apple()))


def test_timing_marks_follow_retuned_suspension(recovery):
    s = capture_study()
    s.motion["nodes"]["load"]["suspension"]["frequency"] *= 1.08
    scene = build(s)
    timing = scene["timing"]
    peak = timing["suspensions"]["load"]["peak"]
    assert peak < recovery["timing"]["suspensions"]["load"]["peak"]
    assert timing["cuts"][0]["selected"] == pytest.approx(peak - 0.35)
    assert timing["events"]["flex"]["coverage"][-1]["framing"] == "medium"


requires_solver = pytest.mark.skipif(
    not (ENGINE / "node_modules/@dimforge/rapier3d-compat").is_dir(), reason="Run make install-animation"
)


@requires_solver
def test_rigid_impact_is_repeatable_and_cues_follow_the_contact_pair():
    from lib.animation_direction import cue_time
    from lib.rigid_body import turn

    scene = build(impact())
    rig = scene["rig"]
    assert rig["simulation"]["dimension"] == 3
    assert rig["simulation"]["steps"] == 480
    events = scene["timing"]["events"]
    t = cue_time(events, dict(event="strike", edge="contact", offset=0))
    assert 0.8 < t < 0.9
    assert t < events["relay"]["marks"]["contact"] < events["finish"]["marks"]["contact"]
    assert turn(world_at(scene, 1)["tile5"], world_at(scene, 3.75)["tile5"]) > 85
    before = world_at(scene, t - 0.15)["tile1"]
    assert abs(before["angle"]) < 0.1
    # Seek in reverse and evaluate between integration steps on a fresh bake.
    repeat = build(impact())
    assert rig["simulation"] == repeat["rig"]["simulation"]
    for at in (3.2, t, 0.155, 1.625):
        assert world_at(scene, at) == world_at(repeat, at)
    altered = impact()
    altered.motion["moves"]["strike"]["impact_with"] = "tile5"
    with pytest.raises(ValueError, match="no simulated contact"):
        build(altered)


@requires_solver
def test_rigid_2d_compound_body_and_kinematic_driver():
    from lib.animation_scene import Rig, Movement
    from lib.rigid_body import Physics, bake, sample_body, changes_motion

    def actor(**params):
        return dict(
            Rig.model_validate(dict(parts=[dict(kind="rect", material="paper")], body=params)).model_dump(),
            size=[20, 20],
        )

    nodes = dict(
        push=actor(mode="kinematic"),
        puck=actor(
            mass=2,
            lock_rotation=True,
            colliders=[
                dict(shape="ball", size=[12, 12], offset=[-4, 0]),
                dict(shape="hull", points=[[-4, -6], [10, 0], [-4, 6]], weight=2),
            ],
        ),
        ball=actor(shape="ball", restitution=1),
        floor=actor(mode="fixed", restitution=1, colliders=[dict(size=[400, 10])]),
    )
    rig = dict(
        physics=Physics(gravity=[0, 200]).model_dump(),
        nodes=nodes,
        order=list(nodes),
        channels={n: [] for n in nodes},
        moves={},
    )
    scene = {"scene": dict(start_seconds=2, end_seconds=4), "rig": rig}

    def world(scene, t):
        return {
            k: dict(x=x, y=y, depth=0, angle=0)
            for k, (x, y) in dict(
                push=(min(60, (t - 2) * 100), 85), puck=(45, 85), ball=(140, 15), floor=(80, 100)
            ).items()
        }

    bake(scene, world)
    contacts = rig["simulation"]["contacts"]
    assert any(c["bodies"] == ["puck", "push"] for c in contacts)
    assert any(c["bodies"] == ["ball", "floor"] and 2.8 < c["at"] < 2.9 for c in contacts)
    state = {}
    sample_body(state, nodes["puck"]["baked"], 2.65)
    assert state["x"] > 75 and state["angle"] == 0 and "rotation" not in state
    sample_body(state, nodes["ball"]["baked"], 3.5)
    assert state["y"] < 40
    assert changes_motion(nodes["ball"]["baked"], 2, 3)
    assert not changes_motion(dict(start=0, hz=30, values=[[i, 1, 0, 0] for i in range(31)]), 0, 1)
    rig["channels"]["ball"] = [dict(id="jump", intent=None)]
    rig["moves"]["jump"] = Movement(delta=[5, 0]).model_dump()
    with pytest.raises(ValueError, match="conflicts with authored"):
        bake(scene, world)


def test_rigid_invalid_inputs_and_pbr_limits():
    from lib.pbr import Light, Surface
    from lib.rigid_body import rotate3
    from lib.animation_scene import _solve

    q = [0.5**0.5, 0, 0, 0.5**0.5]
    assert rotate3(q, 0, 5, 0) == pytest.approx((0, 0, 5))
    ref = dict(x=5, y=7, depth=10, angle=0, rotation=q, pivot=[0.5, 0.5], sx=10, sy=10)
    pin = dict(
        pin=dict(target="ball", anchor=[0.5, 1], radius=0), ground=None, arm=None, look_at=None, limits=None
    )
    marker = dict(x=0, y=0)
    _solve(pin, marker, {"ball": ref}, {}, "marker")
    assert marker == pytest.approx(dict(x=5, y=7))
    with pytest.raises(ValueError):
        Light(position=[0, 0, 0])
    with pytest.raises(ValueError):
        Surface(roughness=1.5)
    with pytest.raises(ValueError):
        Surface(normal_map="https://example.com/unsafe.png")
    s = impact()
    s.motion["nodes"]["tile2"]["body"].update(velocity=[5, 0])
    with pytest.raises(ValueError, match="vector velocity"):
        build(s)
    s = impact()
    s.motion["moves"]["launch"]["impulse"]["vector"] = [20, 0]
    with pytest.raises(ValueError, match="impulse dimension"):
        build(s)


@requires_browser
@pytest.mark.parametrize("renderer", ["pixijs", "threejs"])
def test_pbr_local_texture_and_hdr_change_actual_pixels(tmp_path, renderer):
    from PIL import Image, ImageChops
    from lib.animation_render import _paint
    from lib.animation_media import media_files, resolve

    s = transfer()
    plan = Plan.model_validate(backend_inputs(s, "pixijs")["plan"])
    assets = tmp_path / "assets"
    assets.mkdir()
    env = assets / "light.hdr"
    env.write_bytes(b"#?RADIANCE\nFORMAT=32-bit_rle_rgbe\n\n-Y 2 +X 4\n" + bytes([180, 180, 180, 128]) * 8)
    image = assets / "albedo.png"
    s.motion["style"]["lighting"] = dict(
        environment="assets/light.hdr",
        lights=[
            dict(position=[-150, -400, 500], target=[480, 270, 0], shadows=True),
            dict(kind="spot", position=[500, -80, 300], target=[200, 220, -360], intensity=40000),
        ],
    )
    s.motion["style"]["materials"]["coral"] = dict(
        fill="#FFFFFF",
        pbr=dict(base_color_map="assets/albedo.png", metallic=0.2, roughness=0.45, clearcoat=0.4),
    )
    scene = build(s)
    scene["board"]["beats"] = scene["board"]["beats"][:1]
    frames = []
    for i, color in enumerate(["#FF1010", "#1010FF"]):
        Image.new("RGB", (8, 8), color).save(image)
        if i:
            with pytest.raises(ValueError, match="Changed animation assets"):
                resolve(tmp_path, plan, [scene])
        scene["media"] = media_files(tmp_path, plan, scene)
        assert set(scene["media"]) == {"assets/light.hdr", "assets/albedo.png"}
        resolve(tmp_path, plan, [scene])
        folder = tmp_path / str(i)
        folder.mkdir()
        _paint(folder, [scene], 24, "stills", None, runtime=renderer)
        frames.append(Image.open(folder / "0.png").convert("RGB"))
    diff = ImageChops.difference(*frames)
    assert sum(diff.getchannel("R").histogram()[30:]) > 1000
    assert sum(diff.getchannel("B").histogram()[30:]) > 1000


@requires_solver
@pytest.mark.parametrize("dim", [2, 3])
def test_rigid_joints_hold_in_local_space(dim):
    from lib.animation_scene import Rig
    from lib.rigid_body import Physics, bake, sample_body

    def actor(**params):
        node = Rig.model_validate(
            dict(
                parts=[dict(kind="rect", material="iron", thickness=10)],
                depth=0 if dim == 3 else None,
                body=params,
            )
        )
        return dict(node.model_dump(), size=[10, 10])

    def vector(x, y):
        return [x, y, 0][:dim]

    nodes = {}
    initial = {}
    joints = []
    kinds = ["revolute", "fixed", "prismatic", "spring", "rope"]
    if dim == 3:
        kinds.append("spherical")
    for i, kind in enumerate(kinds):
        fixed = "support" + str(i)
        nodes[fixed] = actor(mode="fixed")
        nodes[kind] = actor(velocity=vector(85, 0))
        initial[fixed] = dict(x=200 * i, y=0, depth=0, angle=0)
        initial[kind] = dict(x=200 * i, y=50, depth=0, angle=0)
        spec = dict(kind=kind, a=fixed, b=kind, anchor_a=vector(0, 0), anchor_b=vector(0, -50))
        if kind == "revolute":
            spec.update(limits=[-20, 20])
            if dim == 3:
                spec.update(axis=[0, 0, 1])
        if kind == "prismatic":
            spec.update(axis=vector(1, 0), limits=[-10, 10])
        if kind in ("spring", "rope"):
            spec.update(length=50, anchor_b=vector(0, 0))
        if kind == "spring":
            spec.update(stiffness=50, damping=4)
        joints.append(spec)
    rig = dict(
        nodes=nodes,
        order=list(nodes),
        moves={},
        channels={k: [] for k in nodes},
        depth_range=[-100, 100],
        physics=Physics(gravity=vector(0, 200), joints=joints).model_dump(),
    )
    bake(dict(scene=dict(start_seconds=0, end_seconds=1), rig=rig), lambda scene, t: initial)
    for i, kind in enumerate(kinds):
        pose = {}
        sample_body(pose, nodes[kind]["baked"], 0.45)
        x, y = pose["x"] - 200 * i, pose["y"]
        if kind == "fixed":
            assert (x, y) == pytest.approx((0, 50), abs=0.1)
        elif kind == "prismatic":
            assert 0 < x < 10.2 and y == pytest.approx(50, abs=0.1)
        elif kind == "spring":
            assert 50 < dist((0, 0), (x, y)) < 70
        else:
            assert dist((0, 0), (x, y)) == pytest.approx(50, abs=0.3)
            if kind == "revolute":
                assert 1 < abs(pose["angle"]) < 20.2
