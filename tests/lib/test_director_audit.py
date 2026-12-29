"""Director proof failures reproduced with small, synthetic scenes."""

import json
import shutil

import pytest
from PIL import Image

from backlot.director import snapshot
from examples.director.cuts import study
from examples.pixijs.relay import relay
from lib.animation_render import installed
from lib.animation_scene import sample
from lib.direct import Film, _film, run
from lib.director.audit import camera_audit
from lib.director.contracts import Constraints
from lib.director.geometry import geometry_checks
from lib.director.workflow import Director
from lib.production_plan import load_plan
from tests.lib.test_animation import requires_browser
from tests.lib.test_director import docs, prepare, read, review
from tests.lib.test_director_production import sequence_project


def payload(state):
    return {
        "scope": state["scope"],
        "id": state["id"],
        "revision": state["revision"],
        "accepted": True,
        "at": 0.4,
        "observation": "Fixture observation at approach",
    }


def test_preflight_and_screen_caption(tmp_path):
    p = tmp_path / "caption"
    prepare(p)
    design = study()
    design["camera_plan"].update(captions=["rail"], intents=[{"start": 0, "move": "pull"}])
    assert "expected pull" in run(p, "preflight", design)["error"]
    design["camera_plan"]["intents"][0]["move"] = "push"
    design["constraints"] = {"initial": {"ball": "hidden"}}
    assert "expected hidden" in run(p, "preflight", design)["error"]
    design["constraints"] = {"hidden_until": {"wheel": "spin"}}
    assert "before spin" in run(p, "preflight", design)["error"]
    design["constraints"] = {"initial": {"ball": "visible"}}
    run(p, "design", design)
    plan = load_plan(p)
    scene = Director(p, plan, _film(p, plan)).compiled("relay")
    assert sample(scene, 0.95)["rail"]["box"] == sample(scene, 1.05)["rail"]["box"]
    assert scene["audit"]["captions"] == 1
    design["choreography"]["spin"]["move"].update(scale=1.05, fade=-0.2)
    result = run(p, "preflight", design)
    assert result["ok"], result
    assert any(q["issue"] == "possible_early_effect" for q in result["warnings"])


def test_repeated_motion_and_narration_are_reviewed(tmp_path):
    p = tmp_path / "repeated"
    film, _ = sequence_project(p, 3)
    for scene in film["scenes"]:
        scene["sections"] = [
            {"start_seconds": 0.63, "end_seconds": 1},
            {"start_seconds": 1.54, "end_seconds": 2},
        ]
    view = {"zoom": 1, "center": [240, 135], "yaw": 0, "pitch": 0, "roll": 0, "aim_depth": 0}
    model = Film.model_validate({k: v for k, v in film.items() if k != "production"})
    shots = [
        {"scene": s.id, "film_at": 3 * i, "framing": "wide", "views": [view, dict(view, zoom=1.1)]}
        for i, s in enumerate(model.scenes)
    ]
    report = camera_audit(model, shots, {s.id: {"captions": 2, "warnings": []} for s in model.scenes})
    assert report["facts"] == {"shots": 3, "captions": 6, "sections": 6}
    assert {q["issue"] for q in report["warnings"]} == {"repeated_camera", "repeated_narration_timing"}


@pytest.mark.skipif(not installed("threejs") or not shutil.which("node"), reason="Requires Three.js")
def test_mesh_support_gap_and_rotation(monkeypatch):
    from lib.director import geometry

    def world(scene, t):
        return {
            k: {
                "x": 0,
                "y": (300 if k == "bell" else 243),
                "depth": 0,
                "sx": v["size"][0],
                "sy": v["size"][1],
                "angle": (t * 30 if k == "bell" else 0),
                "scale": 1,
            }
            for k, v in nodes.items()
        }

    monkeypatch.setattr(geometry, "world_at", world)
    nodes = {
        "bell": {
            "depth": 0,
            "size": [360, 430],
            "pivot": [0.5, 0],
            "geometry3d": {"kind": "lathe", "profile": [[178, 412], [0, 84]]},
        },
        "hanger": {
            "depth": 0,
            "size": [22, 134],
            "parts": [
                {
                    "kind": "cylinder",
                    "size": [22, 134],
                    "position": [0, 0],
                    "taper": 1,
                    "opacity": 1,
                    "offset_z": 0,
                    "thickness": 22,
                    "angle": 0,
                }
            ],
        },
    }
    scene = {"rig": {"nodes": nodes}, "board": {"beats": [{"at": 0}, {"at": 1}]}, "scene": {"end_seconds": 1}}
    assert geometry_checks(scene, Constraints(), 30)["warnings"][0]["gap"] == 74
    link = {"subject": "bell", "support": "hanger", "kind": "suspended"}
    with pytest.raises(ValueError, match="suspended gap"):
        geometry_checks(scene, Constraints(contacts=[link]), 30)
    nodes["bell"]["geometry3d"]["profile"][-1] = [0, 10]
    still = Constraints(contacts=[dict(link, end=0, anchor=[0, 10, 0], socket=[0, 67, 0])])
    assert geometry_checks(scene, still, 30)["contacts"][0]["max_gap"] == 0
    # Even when the envelopes still overlap, the two sockets separate at the extreme.
    moving = Constraints(contacts=[dict(link, anchor=[0, 10, 0], socket=[0, 67, 0])])
    with pytest.raises(ValueError, match="suspended gap"):
        geometry_checks(scene, moving, 30)


@requires_browser
def test_manual_crane_and_screen_caption_preview(tmp_path):
    p = tmp_path / "crane"
    prepare(p)
    design = study()
    design["layout"]["shots"] = [
        {
            "start": 0,
            "framing": "wide",
            "center": [240, 145],
            "end_center": [240, 135],
            "zoom": 1.05,
            "end_zoom": 1,
            "hold": 0.2,
            "purpose": "rise and pull away",
            "match_cut": False,
        }
    ]
    design["camera_plan"] = {
        "intents": [{"start": 0, "move": "rise"}, {"start": 0, "move": "pull"}],
        "captions": ["rail"],
    }
    run(p, "design", design)
    plan = load_plan(p)
    scene = Director(p, plan, _film(p, plan)).compiled("relay")
    assert sample(scene, 0)["rail"]["box"] == sample(scene, 2.9)["rail"]["box"]
    assert len(run(p, "preview", design, at=[0, 1.5, 2.9])["frames"]) == 3


def test_story_links_and_motif_bindings(tmp_path):
    p = tmp_path / "pair"
    _, designs = sequence_project(p, 2)
    inputs = docs()
    brief = inputs["direction"]
    brief["story"] = {
        "concept": "Follow the mark",
        "opening_promise": "Impact",
        "payoff": "Reversal",
        "beats": [
            {"scene": k, "purpose": "Connect", "emotion": "surprise", "intensity": 0.4, "reveal": "spin"}
            for k in designs
        ],
        "motifs": [{"id": "disc", "meaning": "transfer", "appearances": {"relay": "wheel", "part1": "ball"}}],
    }
    with pytest.raises(ValueError, match="adjacent"):
        run(p, "direction", brief)
    brief["story"]["connections"] = [
        {
            "outgoing": "relay",
            "incoming": "part1",
            "kind": "graphic",
            "motif": "disc",
            "reason": "Wheel becomes a ball",
        }
    ]
    run(p, "direction", brief)
    run(p, "style", inputs["style"])
    grades = inputs["color"]["scenes"]
    grades["part1"] = grades["relay"]
    assert run(p, "color", inputs["color"])["next"] == "causality"
    causal = json.loads((p / "artifacts/direction/causal_graph.json").read_text())
    with pytest.raises(ValueError, match="incoming causal"):
        run(p, "causality", causal)
    causal["nodes"][2]["after"] = ["transfer"]
    run(p, "causality", causal)
    for design in designs.values():
        run(p, "design", design)
    with pytest.raises(ValueError, match="planned graphic"):
        run(p, "storyboard")
    incoming = designs["part1"]
    incoming["camera_plan"] = {
        "cuts": [
            {
                "start": 0,
                "kind": "graphic",
                "outgoing": "wheel",
                "incoming": "ball",
                "reason": "Wheel becomes a ball",
            }
        ]
    }
    run(p, "design", incoming)
    assert run(p, "storyboard")["next"] == "animatic"
    audit = json.loads((p / "artifacts/scenes/part1/audit.json").read_text())
    assert audit["features"][0]["subject"] == "ball"
    # The film graph must be reconfirmed, but the other scene's panels remain usable.
    brief["story"]["beats"][1]["emotion"] = "relief"
    for op, data in [
        ("direction", brief),
        ("style", inputs["style"]),
        ("color", inputs["color"]),
        ("causality", causal),
    ]:
        run(p, op, data)
    run(p, "storyboard")
    assert run(p, "summary")["recent"][-1]["changed"] == ["part1"]


def test_review_checks_and_missing_mix(tmp_path):
    p = tmp_path / "film"
    film = read("production/director")
    film["audio"] = "assets/audio/missing.wav"
    run(p, "plan", film)
    for op, d in docs().items():
        run(p, op, d)
    draft = study()
    draft["camera_plan"]["cuts"][0]["kind"] = "motion"
    run(p, "design", draft)
    status = run(p, "storyboard")
    assert status["next"] == "animatic" and "blocked_by" in status
    assert run(p, "storyboard")["next"] == "animatic"
    with pytest.raises(ValueError, match="Missing narration"):
        run(p, "animatic")
    assert "Missing narration" in run(p, "summary")["last_errors"][-1]["error"]
    del film["audio"]
    run(p, "plan", film)
    state = run(p, "animatic")
    assert state["check_count"] >= 1
    with pytest.raises(ValueError, match="flagged"):
        run(p, "review", payload(state))
    wrong = dict(state["facts"], shots=19)
    with pytest.raises(ValueError, match="disagree"):
        run(p, "review", dict(payload(state), facts=wrong))
    assert review(p, state)["next"] == "style-frames"


def test_host_events_are_idempotent(tmp_path):
    p = tmp_path / "host"
    prepare(p)
    assert run(p, "summary")["host"] is None
    usage = {
        "event_id": "id:1",
        "operation": "design",
        "scene": "relay",
        "seconds": 40,
        "input_tokens": 320,
        "output_tokens": 10,
        "cached_input_tokens": 300,
    }
    for _ in range(2):
        assert run(p, "host-usage", usage)["input_tokens"] == 320
    with pytest.raises(ValueError, match="already used"):
        run(p, "host-usage", dict(usage, seconds=41))
    assert run(p, "summary")["per_scene"]["relay"]["host"]["calls"] == 1


def promo(project):
    film = read("production/director")
    film["production"]["request"] = "制作一部机械传动展宣传片"
    state = run(project, "plan", film)
    assert "promotional_direction" in state["skills"]
    data = docs()
    with pytest.raises(ValueError, match="distinguishing"):
        run(project, "research", data["research"])
    Image.new("RGB", (40, 40), "red").save(project / "assets/ref.png")
    data["research"]["sources"] = [
        {"id": "ref", "path": "assets/ref.png", "attribution": "fixture", "rights": "owned"}
    ]
    data["research"]["observations"][0]["source"] = "ref"
    data["research"]["landmarks"] = [
        {
            "scene": "relay",
            "subject": "wheel",
            "kind": "object",
            "feature": "round rim",
            "treatment": "isolate rim",
            "source": "ref",
        }
    ]
    data["direction"].update(
        author="creator",
        story={
            "concept": "Follow the mark",
            "opening_promise": "Trace the impact",
            "payoff": "Reversal",
            "beats": [
                {
                    "scene": "relay",
                    "purpose": "Demonstrate the exhibit",
                    "emotion": "surprise",
                    "intensity": 0.8,
                    "reveal": "spin",
                }
            ],
            "motifs": [{"id": "disc", "meaning": "connection", "appearances": {"relay": "ball"}}],
        },
    )
    for op, doc in data.items():
        run(project, op, doc)
    assert run(project, "query", scene_id="relay")["features"][0]["source"] == "ref"
    run(project, "design", relay())
    run(project, "storyboard")


@requires_browser
def test_promo_independent_first_viewing_and_facts(tmp_path):
    p = tmp_path / "promo"
    promo(p)
    review(p, run(p, "animatic"))
    review(p, run(p, "style-frames"))
    run(p, "render")
    review(p, run(p, "inspect"))
    state = run(p, "continuity")
    assert state["scope"] == "blind" and "checks" not in state
    assert {
        "review/checks.json",
        "direction/emotional_curve.json",
        "research/landmark_features.json",
        "scenes/relay/audit.json",
        "storyboard/camera_audit.json",
    } <= snapshot(p)["assets"].keys()
    assert "premise" not in json.loads((p / state["packet"]).read_text())
    record = dict(
        payload(state),
        first_viewing={
            "reviewer": "creator",
            "independent": True,
            "recall": ["test"],
            "experience": "transfer",
            "unclear": "contact",
        },
    )
    with pytest.raises(ValueError, match="separate reviewer"):
        run(p, "review", record)
    record["first_viewing"]["reviewer"] = "fixture viewer"
    cut = run(p, "review", record)
    assert cut["scope"] == "cut"
    with pytest.raises(ValueError, match="assess"):
        review(p, cut)
    final = dict(
        payload(cut),
        facts=cut["facts"],
        assessment={"art": "rim", "editing": "shift", "technical": "edges", "audience": "transfer"},
        decisions=[{"check": c["id"], "decision": "keep", "reason": "fixture"} for c in cut["checks"]],
    )
    with pytest.raises(ValueError, match="Caption count"):
        run(p, "review", dict(final, observation="核对了12条字幕"))
    with pytest.raises(ValueError, match="Shot count"):
        run(p, "review", dict(final, observation="全片共12个镜头"))
    final["observation"] = "第 2 条字幕的位置应与轮廓分离"
    assert run(p, "review", final)["next"] == "finish"
    assert run(p, "finish")["status"] == "completed"
