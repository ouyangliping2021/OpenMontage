"""The PixiJS scene path, including actual clip reuse and a frame-exact audio join."""

import json
import subprocess
import wave
from copy import deepcopy
from pathlib import Path

import pytest
import yaml

from examples.pixijs.relay import relay
from examples.pixijs.studies import transfer
from lib.artifact_audit import audit
from lib.direct import STEPS, run
from lib.direct_scene import compile_design
from lib.export_probe import probe_output
from lib.production import next_action
from lib.production_plan import Plan, load_plan
from lib.production_policy import preflight_plan
from lib.visual_workflow import phases
from tests.lib.test_animation import requires_browser

EXAMPLE = Path(__file__).resolve().parents[2] / "examples/production/relay.yaml"


def film():
    return yaml.safe_load(EXAMPLE.read_text())


def test_direct_default_and_errors_are_resumable(tmp_path):
    project = tmp_path / "film"
    data = film()
    state = run(project, "plan", data)
    assert run(project, "plan", data) == state
    assert state["scene"] == "relay" and state["next"] == "design"
    plan = load_plan(project)
    assert plan.direct and phases(plan) == STEPS
    assert next_action(project)["artwork"]["process"] == list(STEPS)
    assert not (project / "artifacts/director.json").exists()
    with pytest.raises(ValueError, match="2.0"):
        preflight_plan(Plan.model_validate(dict(data["production"], version="1.7")))
    with pytest.raises(ValueError, match="runtime"):
        Plan.model_validate(dict(data["production"], runtime="revideo"))
    broken = relay()
    broken["events"]["steps"][1]["after"] = []
    with pytest.raises(ValueError, match="preceding process"):
        run(project, "design", broken)
    assert "preceding process" in run(project, "status")["last_error"]
    assert (project / "artifacts/scenes/relay/design.json").is_file()
    with pytest.raises(ValueError, match="Review"):
        run(project, "finish")
    with pytest.raises(ValueError, match="Unknown scene"):
        run(project, "design", dict(broken, id="../film"))


def test_direct_local_timing_and_plan_limits(tmp_path):
    project = tmp_path / "film"
    data = film()
    scene = data["scenes"][0]
    with pytest.raises(ValueError, match="unique"):
        run(project, "plan", dict(data, scenes=[scene, scene]))
    with pytest.raises(ValueError, match="integer"):
        run(project, "plan", dict(data, scenes=[dict(scene, duration=2.987)]))
    with pytest.raises(ValueError, match="stay inside the project"):
        run(project, "plan", dict(data, audio="../external.wav"))
    assert not project.exists()
    run(project, "plan", data)
    from lib.direct import Scene

    s = Scene.model_validate(scene)
    design = relay()
    design["staging"]["beats"][-1]["at"] = 6
    with pytest.raises(ValueError, match="scene-local"):
        compile_design(project, load_plan(project), s, design)


@requires_browser
def test_two_scenes_repair_review_and_stream_copy(tmp_path):
    p = tmp_path / "two"
    source = transfer()
    # Native depth and a separate flat design share the same output canvas and local clock.
    draft = source.inputs()
    plan = dict(source.plan, duration_seconds=9, require_audio=True)
    data = dict(
        production=plan,
        fps=12,
        direction="One response follows each contact",
        audio="assets/audio/mix.wav",
        scenes=[
            dict(id=source.name, duration=6, script=plan["request"], shot=plan["intent"]),
            film()["scenes"][0],
        ],
    )
    run(p, "plan", data)
    with wave.open(str(p / data["audio"]), "w") as wav:
        wav.setparams((1, 2, 48000, 0, "NONE", ""))
        wav.writeframes(bytes(2 * 48000 * 9))
    first = run(p, "design", draft)["transfer"]
    assert first["next"] == "review" and (p / first["sheet"]).is_file()
    assert run(p, "render", scene_id="transfer")["transfer"]["reused"]
    saved = (p / first["clip"]).stat().st_mtime_ns
    note = dict(
        id="transfer",
        revision=first["revision"],
        accepted=True,
        at=3.6,
        observation="Parcel reaches the blue pressure pad in the side view.",
    )
    run(p, "review", note)
    second = relay()
    # Match the world and shot to this film's 960x540 canvas.
    second["art"]["world"] = [960, 540]
    for obj in second["layout"]["placements"].values():
        obj["box"][0] += 240
        obj["box"][1] += 135
    info = run(p, "design", second)["relay"]
    feedback = dict(
        id="relay",
        revision=info["revision"],
        accepted=False,
        at=1.3,
        observation="Give the blue disc more contrast against the rail.",
    )
    assert run(p, "review", feedback)["fix"] == feedback["observation"]
    with pytest.raises(ValueError, match="Review"):
        run(p, "finish")
    update = deepcopy(second)
    update["direction"]["treatments"]["relay"]["style"]["materials"]["blue"]["fill"] = "#51D6E1"
    update["direction"]["palette"].append("#51D6E1")
    change = run(p, "design", update)["relay"]
    assert change["revision"] != info["revision"]
    with pytest.raises(ValueError, match="Stale review"):
        run(p, "review", dict(feedback, accepted=True))
    result = run(
        p,
        "review",
        dict(
            feedback,
            revision=change["revision"],
            accepted=True,
            observation="Bright rim is now distinct as the wheel turns.",
        ),
    )
    assert result["next"] == "finish"
    assert all(v["reused"] for v in run(p, "render").values())
    assert saved == (p / first["clip"]).stat().st_mtime_ns
    output = run(p, "finish")
    assert next_action(p)["action"] == "finished"
    path = p / output["video"]
    assert probe_output(path)["audio_codec"] == "aac"
    assert probe_output(path)["duration_seconds"] == 9
    frames = subprocess.check_output(
        [
            "ffprobe",
            "-v",
            "error",
            "-select_streams",
            "v:0",
            "-show_entries",
            "stream=nb_frames",
            "-of",
            "json",
            str(path),
        ]
    )
    assert json.loads(frames)["streams"][0]["nb_frames"] == "108"
    assert audit(p / "artifacts")["consistency"] == "consistent"
    (p / first["clip"]).write_bytes(b"changed")
    assert audit(p / "artifacts")["consistency"] == "conflict"
    resume = next_action(p)
    assert resume["action"] == "start"
    assert resume["visual"]["scene"] == "transfer" and resume["visual"]["next"] == "render"
