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
from lib.direct import STEPS, Scene, run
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
    s = Scene.model_validate(scene)
    design = relay()
    design["staging"]["beats"][-1]["at"] = 6
    with pytest.raises(ValueError, match="scene-local"):
        compile_design(project, load_plan(project), s, design)


@requires_browser
@pytest.mark.parametrize("mixed", [False, True])
def test_two_scenes_repair_review_and_stream_copy(tmp_path, mixed):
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
    if mixed:
        data["scenes"][0]["renderer"] = "threejs"
        shots = draft["layout"]["transfer"]["shots"]
        shots[1]["renderer"] = "pixijs"
        shots[2]["transition"] = dict(kind="wipe", duration=0.15)
    run(p, "plan", data)
    with wave.open(str(p / data["audio"]), "w") as wav:
        wav.setparams((1, 2, 48000, 0, "NONE", ""))
        wav.writeframes(bytes(2 * 48000 * 9))
    first = run(p, "design", draft)["transfer"]
    assert first["next"] == "review" and (p / first["sheet"]).is_file()
    expected = ["threejs", "pixijs", "threejs"] if mixed else ["pixijs"] * 3
    assert first["shot_renderers"] == expected
    timing = json.loads((p / first["clip"]).with_name("timing.json").read_text())
    assert [shot["renderer"] for shot in timing["shots"]] == expected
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
    assert set(info["shot_renderers"]) == {"pixijs"}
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
    if mixed:
        # Changing the default must only invalidate the scene that owns it.
        changed = deepcopy(data)
        changed["scenes"][0]["renderer"] = "pixijs"
        state = run(p, "plan", changed)
        assert state["completed"] == ["relay"] and state["next"] == "render"
        assert run(p, "plan", data)["next"] == "finish"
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


def test_renderer_selection_and_constraints(tmp_path):
    source = transfer()
    plan = Plan.model_validate(source.plan)
    scene = Scene(id="transfer", duration=6, script=plan.request, shot=plan.intent, renderer="auto")

    def choices():
        compiled = compile_design(tmp_path, plan, scene, source.inputs())
        return [s["renderer"] for s in compiled["shot_list"]]

    assert choices() == ["pixijs"] * 3
    source.motion["style"]["materials"]["coral"]["pbr"] = {"clearcoat": 0.8}
    shots = source.motion["shots"]
    shots[0]["ssao"] = {}
    shots[2]["renderer"] = "pixijs"
    assert choices() == ["pixijs", "threejs", "pixijs"]
    shots[0]["renderer"] = "threejs"
    with pytest.raises(ValueError, match="ssao"):
        choices()
    shots[0]["renderer"] = "unknown"
    with pytest.raises(ValueError, match="renderer"):
        choices()
    flat = Scene.model_validate(dict(film()["scenes"][0], renderer="threejs"))
    with pytest.raises(ValueError, match="depth_range"):
        compile_design(tmp_path, Plan.model_validate(film()["production"]), flat, relay())


@requires_browser
def test_three_procedural_glb_and_layers_seek(tmp_path):
    from tests.lib.test_pixi_assets import external
    from lib.animation_media import resolve
    from lib.animation_render import ENGINE, browser
    from lib.animation_stream import _samples
    from lib.director.contracts import Constraints
    from lib.director.geometry import geometry_checks

    source = transfer()
    plan = Plan.model_validate(source.plan)
    entry = Scene(id="transfer", duration=6, script=plan.request, shot=plan.intent, renderer="auto")
    # The second model uses a local BIN, a percent-encoded image path and morph weights.
    base, _, _, _ = external(tmp_path)
    source.motion["nodes"]["socket"]["model3d"] = base["rig"]["nodes"]["parcel"]["model3d"]
    source.motion["nodes"]["parcel"]["model3d"] = dict(
        asset="assets/antibody.glb",
        units=1.25,
        clips=[dict(clip="float", start=0, duration=2.2)],
        channels=[
            dict(
                node="hinge",
                bone=True,
                property="rotation",
                keys=[dict(at=0, value=[0, 0, 0]), dict(at=1, value=[0, 5, 20])],
            )
        ],
    )
    source.motion["style"]["materials"]["blue"]["pbr"] = {"clearcoat": 0.7}
    source.add(
        "pipe",
        [370, 120, 180, 90],
        10,
        "A curved tube",
        [dict(kind="rect", material="blue", position=[90, 45], thickness=20)],
        depth=120,
        geometry3d=dict(kind="tube", radius=10, points=[[-80, 30, 0], [0, -30, 0], [80, 30, 0]]),
    )
    source.add(
        "vase",
        [450, 230, 70, 80],
        11,
        "Turned spindle",
        [dict(kind="rect", material="gold", position=[35, 40], thickness=70)],
        depth=120,
        geometry3d=dict(kind="lathe", profile=[[0, 40], [35, 30], [20, -40], [0, -40]]),
    )
    source.add(
        "overlay",
        [380, 60, 30, 30],
        12,
        "Flat registration mark",
        [dict(kind="ellipse", material="ink", position=[15, 15], size=[30, 30])],
        layer="near",
    )
    data = source.inputs()
    with pytest.raises(ValueError, match="geometry3d"):
        compile_design(tmp_path, plan, entry.model_copy(update={"renderer": "pixijs"}), data)
    scene = compile_design(tmp_path, plan, entry, data)
    assert scene["shot_list"][0]["renderer"] == "threejs"
    assert set(scene["media"]) == {
        "assets/antibody.glb",
        "assets/cell.gltf",
        "assets/parts.bin",
        "assets/cell texture.png",
    }
    resolve(tmp_path, plan, [scene])
    path = tmp_path / "frames.jsonl"
    with path.open("w") as file:
        frames = [
            (0.6, "parcel"),
            (1.8, "parcel"),
            (0.6, "parcel"),
            (0.6, "pipe"),
            (0.6, "vase"),
            (0.6, "overlay"),
        ]
        _samples(file, scene, scene["rig"]["shots"][0], frames, 24, True, {})
    subprocess.run(
        ["node", str(ENGINE / "render.mjs"), browser(), str(path), "stills", "threejs"],
        cwd=tmp_path,
        check=True,
        timeout=120,
    )
    stats = [json.loads((tmp_path / f"{i}.json").read_text()) for i in range(len(frames))]
    # Compare the native pass to preflight for both fixed procedural meshes.
    bounds = geometry_checks(scene, Constraints(), 24)["bounds"]
    for index, key in [(3, "pipe"), (4, "vase")]:
        actual = stats[index]["native3d"]["bounds"]
        assert actual["min"] == pytest.approx(bounds[key][0], abs=0.0001)
        assert actual["max"] == pytest.approx(bounds[key][1], abs=0.0001)
    assert stats[0]["native3d"]["bounds"] == stats[2]["native3d"]["bounds"]
    assert stats[0]["native3d"]["bounds"] != stats[1]["native3d"]["bounds"]
    assert stats[0]["native3d"]["clip"] == "float"
    assert stats[0]["native3d"]["asset"] == "assets/antibody.glb"
    assert stats[0]["native3d"]["screen"] != stats[1]["native3d"]["screen"]
    assert (tmp_path / "0.png").read_bytes() == (tmp_path / "2.png").read_bytes()
    assert (tmp_path / "0.png").read_bytes() != (tmp_path / "1.png").read_bytes()
    assert all(s["visible"] > 40 for s in stats)
    (tmp_path / "assets/parts.bin").write_bytes(b"changed")
    with pytest.raises(ValueError, match="buffer|GLB|glTF"):
        resolve(tmp_path, plan, [scene])
