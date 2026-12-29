"""Integration fixtures exercise review receipts, never sign an actual production."""

import json
import wave

import pytest
import yaml
from PIL import Image

from examples.pixijs.relay import relay
from examples.pixijs.studies import transfer
from lib.direct import run
from lib.director import INPUTS
from lib.director.contracts import SCHEMAS
from lib.export_probe import probe_output
from lib.paths import REPO_ROOT
from lib.production import next_action
from tests.lib.test_animation import requires_browser


def read(name):
    return yaml.safe_load((REPO_ROOT / "examples" / f"{name}.yaml").read_text())


def docs():
    return {op: read("director/" + op) for op in INPUTS}


def review(project, state, accept=True, at=0.5):
    assert state["next"] == "review"
    payload = {k: state[k] for k in ("scope", "id", "revision")}
    if accept and state["scope"] in ("animatic", "cut"):
        checks = json.loads((project / state["check_list"]).read_text())
        payload["decisions"] = [
            dict(check=q["id"], decision="keep", reason="Test fixture: verify decision binding")
            for q in checks
        ]
        payload["facts"] = state["facts"]
    fixes = (
        []
        if accept
        else [dict(at=at, severity="fix", category="color", symptom="Marks merge", correction="Darken rail")]
    )
    return run(
        project,
        "review",
        dict(
            **payload,
            at=at,
            accepted=accept,
            observation="Test fixture at the disc approach",
            findings=fixes,
        ),
    )


def prepare(p):
    run(p, "plan", read("production/director"))
    for op, data in docs().items():
        run(p, op, data)


@requires_browser
def test_single_project_preview_is_disposable(tmp_path):
    p = tmp_path / "film"
    prepare(p)
    state = run(p, "status")
    draft = relay()
    result = run(p, "preview", draft)
    assert result["cache"]["rendered_frames"] == 3
    assert result["path"] == "artifacts/previews/relay/sheet.png"
    assert (p / result["path"]).is_file()
    assert run(p, "status") == state
    assert not (p / "artifacts/scenes/relay/design.json").exists()
    run(p, "design", draft)
    run(p, "storyboard")
    pending = run(p, "animatic")
    change = relay()
    change["staging"]["beats"][-1]["at"] = 2.6
    frame = run(p, "preview", change, at=[2.5])
    assert frame["path"] == result["path"]
    with Image.open(p / frame["path"]) as img:
        assert img.size == (480, 270)
    clip = run(p, "preview", scene_id="relay", clip=True)
    assert probe_output(p / clip["path"])["duration_seconds"] == 3
    assert run(p, "status") == pending
    assert not (p / "artifacts/scenes/relay/render.json").exists()
    assert list(tmp_path.iterdir()) == [p]


def test_preview_checks_scope(tmp_path):
    p = tmp_path / "film"
    run(p, "plan", read("production/director"))
    with pytest.raises(ValueError, match="research"):
        run(p, "preview", relay())
    prepare(p)
    with pytest.raises(ValueError, match="Unknown scene"):
        run(p, "preview", scene_id="../elsewhere")
    with pytest.raises(ValueError, match="inside"):
        run(p, "preview", relay(), at=[3])
    with pytest.raises(ValueError, match="preview"):
        run(p, "design", relay(), clip=True)


def test_schemas_and_protocol(tmp_path):
    p = tmp_path / "test"
    for name, model in SCHEMAS.items():
        assert model.model_json_schema() == json.loads(
            (REPO_ROOT / f"schemas/director/{name}.schema.json").read_text()
        )
    prepare(p)
    assert next_action(p)["visual"]["next"] == "design"
    with pytest.raises(ValueError, match="workflow"):
        run(p, "plan", read("production/relay"))
    graph = docs()["causality"]
    graph["nodes"][0]["after"] = ["transfer"]
    with pytest.raises(ValueError, match="cycle"):
        run(p, "causality", graph)
    with pytest.raises(ValueError, match="first"):
        run(p, "render")
    design = relay()
    design["events"]["steps"][1]["after"] = []
    with pytest.raises(ValueError, match="causal predecessor"):
        run(p, "design", design)
    run(p, "design", relay())
    assert run(p, "storyboard")["next"] == "animatic"
    art = p / "artifacts"
    assert (art / "storyboard/storyboard.pdf").read_bytes().startswith(b"%PDF")
    assert json.loads((art / "storyboard/storyboard.json").read_text())["panels"][2]["focus"] == "wheel"
    state = run(p, "animatic")
    assert probe_output(p / state["clip"])["duration_seconds"] == 3
    with pytest.raises(ValueError, match="outside"):
        review(p, state, at=3.0)
    with pytest.raises(ValueError, match="Stale"):
        review(p, dict(state, revision="old"))
    from backlot.director import snapshot

    assert review(p, state, False)["scene"] == "relay"
    assert "animatic/full_film.mp4" in snapshot(p)["assets"]
    revised = relay()
    revised["staging"]["beats"][-1]["at"] = 2.6
    run(p, "design", revised)
    assert "animatic/full_film.mp4" not in snapshot(p)["assets"]
    assert run(p, "status")["next"] == "storyboard"
    (art / "direction/causal_graph.svg").write_text("changed")
    assert run(p, "status")["next"] == "causality"


def test_references(tmp_path):
    p = tmp_path / "reference"
    run(p, "plan", read("production/director"))
    ref = docs()["research"]
    ref["sources"] = [dict(id="a", path="../out.jpg", attribution="Fixture", rights="Owned")]
    ref["observations"][0]["source"] = "a"
    with pytest.raises(ValueError, match="stay inside"):
        run(p, "research", ref)
    f = p / "assets/look.png"
    Image.new("RGB", (80, 80), "#ff0011").save(f)
    ref["sources"][0]["path"] = "assets/look.png"
    assert run(p, "research", ref)["next"] == "direction"
    colors = json.loads((p / "artifacts/reference/a/color_analysis.json").read_text())
    assert colors[0]["colors"][0]["color"] == "#FF0011"
    Image.new("RGB", (80, 80), "#00ff00").save(f)
    assert run(p, "status")["next"] == "research"


@requires_browser
def test_native_mixed_cut_and_local_repair(tmp_path):
    p = tmp_path / "factory"
    film = read("production/director")
    sample = transfer()
    design = sample.inputs()
    film.update(
        fps=12,
        production=dict(sample.plan, duration_seconds=9, require_audio=True),
        audio="assets/audio/mix.wav",
    )
    film["scenes"].insert(
        0,
        dict(
            id="transfer",
            duration=6,
            renderer="threejs",
            script=sample.plan["request"],
            shot=sample.plan["intent"],
        ),
    )
    design["layout"]["transfer"]["shots"][1]["renderer"] = "pixijs"
    run(p, "plan", film)
    with wave.open(str(p / film["audio"]), "wb") as wav:
        wav.setparams((1, 2, 48000, 0, "NONE", ""))
        wav.writeframes(bytes(2 * 48000 * 9))
    inputs = docs()
    inputs["style"]["palette"].extend(design["direction"]["palette"])
    style = design["direction"]["treatments"]["transfer"]["style"]
    inputs["color"]["scenes"]["transfer"] = dict(
        purpose="Track the parcel",
        background=style["background"],
        focus=style["materials"]["coral"]["fill"],
    )
    for step in design["events"]["transfer"]["steps"]:
        inputs["causality"]["nodes"].append(
            dict(
                id=step["id"],
                scene="transfer",
                event=step["id"],
                subject=step["subject"],
                after=step["after"],
                visible_change=step["action"],
            )
        )
    for op, data in inputs.items():
        run(p, op, data)
    # Mount the camera on the rail with a nonzero pitch and yaw. Native and
    # Python projections must agree at sampled frames in the mixed clip.
    from copy import deepcopy

    mounted = deepcopy(design)
    mounted["camera_plan"] = dict(coverage=[dict(start=0, observer="track")])
    mounted["layout"]["transfer"]["shots"][0]["eye_offset"] = [-352.3, -924.4, 1290.4]
    assert run(p, "preview", mounted, at=[0.5])["frames"][0]["visible_pixels"] > 0
    preview = run(p, "preview", design, at=[0.5, 3.6, 5.5])
    assert preview["shot_renderers"] == ["threejs", "pixijs", "threejs"]
    assert preview["cache"]["rendered_frames"] == 3
    assert run(p, "status")["next"] == "design"
    run(p, "design", design)
    flat = relay()
    flat["art"]["world"] = [960, 540]
    for obj in flat["layout"]["placements"].values():
        obj["box"][0] += 240
        obj["box"][1] += 135
    run(p, "design", flat)
    run(p, "storyboard")
    assert review(p, run(p, "animatic"))["next"] == "style-frames"
    for key in ("transfer", "relay"):
        request = run(p, "style-frames", scene_id=key)
        assert (p / request["sheet"]).is_file()
        review(p, request)
    for key in ("transfer", "relay"):
        assert run(p, "render", scene_id=key)["next"] == "inspect"
        request = run(p, "inspect", scene_id=key)
        state = review(p, request, accept=key == "transfer")
    assert state["next"] == "design" and state["scene"] == "relay"
    first = p / "artifacts/scenes/transfer"
    stamp = (first / "movie.mp4").stat().st_mtime_ns
    assert [s["renderer"] for s in json.loads((first / "camera_plan.json").read_text())["shots"]] == [
        "threejs",
        "pixijs",
        "threejs",
    ]
    patch = dict(
        id="relay",
        revision=state["revision"],
        changes=[
            dict(
                path=["direction", "treatments", "relay", "style", "materials", "rail", "fill"],
                value="#125254",
            )
        ],
    )
    with pytest.raises(ValueError, match="current rejected"):
        run(p, "repair", dict(patch, revision="stale"))
    run(p, "repair", patch)
    run(p, "storyboard")
    assert review(p, run(p, "animatic"))["scene"] == "relay"
    assert review(p, run(p, "style-frames"))["scene"] == "relay"
    run(p, "render")
    assert run(p, "compare", scene_id="relay")["mean_absolute_error"] > 0
    state = run(p, "inspect")
    with pytest.raises(ValueError, match="Stale"):
        review(p, request)
    assert review(p, state)["next"] == "continuity"
    cut = run(p, "continuity")
    boundaries = json.loads((p / cut["continuity"]).read_text())
    assert len(boundaries) == 1 and boundaries[0]["check"]
    assert cut["cut_review"]["first_times"] == [6.0]
    assert review(p, cut)["next"] == "finish"
    result = run(p, "finish")
    assert result["status"] == "completed"
    assert (p / result["video"]).read_bytes() == (p / cut["clip"]).read_bytes()
    assert (first / "movie.mp4").stat().st_mtime_ns == stamp
    media = probe_output(p / result["video"])
    assert media["audio_codec"] == "aac" and media["duration_seconds"] == 9


def test_measurement_tools_and_camera(tmp_path):
    import subprocess

    import numpy as np

    from lib.director.analysis import motion_analyzer
    from lib.director.contracts import CameraPlan
    from lib.director.planning import camera_solver
    from lib.production_plan import Plan
    from tools.tool_registry import registry

    frames = np.random.default_rng(114).integers(0, 256, size=(128, 160), dtype=np.uint8)
    motion = motion_analyzer(frames, np.roll(frames, 5, axis=1))
    assert motion["motion"] == "horizontal" and motion["dx"] == pytest.approx(5 / 160, abs=0.004)
    f = tmp_path / "study.mp4"
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "color=red:s=160x90:d=1:r=12",
            "-f",
            "lavfi",
            "-i",
            "color=blue:s=160x90:d=1:r=12",
            "-filter_complex",
            "[0:v][1:v]concat=n=2:v=1:a=0",
            "-c:v",
            "libx264",
            "-threads",
            "1",
            str(f),
        ],
        check=True,
    )
    registry.ensure_discovered()
    for name in ("shot", "motion", "composition", "palette"):
        result = registry.get(name + "_analyzer").execute({"input_path": str(f)})
        assert result.success, result.error
        report = result.data["measurements"]
        if name == "shot":
            assert report["pacing"]["lengths"] == [1.0, 1.0]
        if name == "motion":
            assert report["motion_analysis"][6]["motion"] == "cut"
        if name == "composition":
            assert report["composition_analysis"][0]["contrast_centroid"] is None
    design = relay()
    shot = dict(start=0, zoom=1.25)
    design["layout"]["shots"] = [shot]
    request = CameraPlan(lenses=[dict(start=0, focal_mm=50, motivation="Match the adjacent perspective")])
    camera_solver(design, Plan.model_validate(read("production/director")["production"]), request)
    assert shot["distance"] == pytest.approx(480 * 50 / (36 * 1.25))


def test_explicit_tool_policy(tmp_path):
    p = tmp_path / "limited"
    film = read("production/director")
    film["production"]["permissions"] = {"denied_tools": ["motion_analyzer"]}
    run(p, "plan", film)
    data = docs()["research"]
    with pytest.raises(ValueError, match="motion_analyzer"):
        run(p, "research", dict(data, sources=[{"id": "film"}]))
    assert run(p, "research", data)["next"] == "direction"
