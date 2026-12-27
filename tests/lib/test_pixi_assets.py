"""Offline model binding, event timing and native WebGL regression probes."""

import json
import subprocess
from copy import deepcopy
from math import dist

import pytest
from PIL import Image, ImageChops

from examples.revideo.cells import build as make_assets
from examples.revideo.studies import backend_inputs, transfer
from lib.animation_render import ENGINE, browser
from lib.pixi_assets import Model, Shader, Spray, _document
from lib.production_plan import Plan
from lib.revideo_media import inspect_model, media_files, resolve
from lib.revideo_stream import _samples
from tests.lib.test_revideo import build, requires_browser


def plan_for(study, runtime="pixijs"):
    return Plan.model_validate(backend_inputs(study, runtime)["plan"])


def rigged():
    s = transfer()
    nodes = s.motion["nodes"]
    nodes["parcel"]["model3d"] = {
        "asset": "assets/lymphocyte.glb",
        "units": 0.83,
        "channels": [
            {
                "node": "membrane",
                "property": "weights",
                "keys": [{"at": 0, "value": [0]}, {"at": 0.8, "value": [1]}],
            }
        ],
    }
    nodes["socket"]["model3d"] = {
        "asset": "assets/antibody.glb",
        "units": 1.52,
        "clips": [
            {"clip": "float", "start": 0, "duration": 1},
            {"clip": "dock", "start": 0.5, "duration": 1, "blend": 0.32},
        ],
        "channels": [
            {
                "node": "hinge",
                "bone": True,
                "property": "rotation",
                "keys": [{"at": 0, "value": [0, 0, 0]}, {"at": 0.8, "value": [0, 12, -50]}],
            }
        ],
    }
    nodes["plunger"]["socket3d"] = {
        "target": "socket",
        "node": "leftArm",
        "bone": True,
        "offset": [-52, -76, 0],
        "start": 0.15,
        "end": {"event": "feed", "edge": "end"},
        "blend": 0.1,
    }
    s.motion["style"].update(
        grain=0,
        lighting={
            "environment": "none",
            "lights": [
                {
                    "position": [-2, -3, 4],
                    "shadows": True,
                    "intensity": 4,
                    "keys": [
                        {
                            "event": "feed",
                            "edge": "end",
                            "position": [2, -2, 3],
                            "color": "#88BAFF",
                            "intensity": 3,
                        }
                    ],
                }
            ],
        },
    )
    s.motion["style"]["materials"]["gold"] = {
        "fill": "#FFC040",
        "pbr": {
            "toon": {},
            "shader": {
                "color": "rgb + vec3(0.1, 0.03, 0.25) * (sin(t + p.x * 0.06) + 1.0)",
                "displacement": "2.0 * sin(t + p.y)",
            },
        },
    }
    s.motion["shots"][0].update(ssao={"samples": 4}, dof={"focus": "parcel", "end_focus": "socket"})
    s.motion["moves"]["feed"]["gpu_particles"] = {
        "count": 100000,
        "continuous": True,
        "space": "local",
        "colors": ["#008FFF", "#FFF014"],
        "extent": [275, 210, 100],
        "size": 3,
        "alpha": 0.35,
    }
    return s


def test_pixi_event_bindings_and_limits():
    s = rigged()
    s.motion["moves"]["feed"]["performance"] = {"clip": "walk", "speed": 0.7}
    scene = build(s)
    rig = scene["revideo"]
    assert rig["style"]["lighting"]["lights"][0]["keys"][0]["at"] == 2.2
    assert rig["nodes"]["plunger"]["socket3d"]["end"] == 2.2
    assert rig["nodes"]["parcel"]["model3d"]["clips"][0]["duration"] == 2.2
    for value in ("rgb; discard", "rgb/*", "texture(p, u)", "vec3(gl_FragCoord.x)"):
        with pytest.raises(ValueError):
            Shader(color=value)
    with pytest.raises(ValueError):
        Spray(count=100001, colors=["#ABCDEF"])
    with pytest.raises(ValueError):
        Model(asset="https://example.org/node.glb")
    s.motion["nodes"]["plunger"]["socket3d"]["target"] = "plunger"
    with pytest.raises(ValueError, match="socket3d"):
        build(s)
    s = rigged()
    s.motion["shots"][0]["dof"]["focus"] = "missing"
    with pytest.raises(ValueError, match="focus"):
        build(s)


def external(project):
    folder = project / "assets"
    make_assets(folder)
    doc, data = _document((folder / "lymphocyte.glb").read_bytes())
    doc["buffers"][0]["uri"] = "parts.bin"
    doc["images"] = [{"uri": "cell%20texture.png"}]
    doc["textures"] = [{"source": 0}]
    doc["materials"][0]["pbrMetallicRoughness"]["baseColorTexture"] = {"index": 0}
    (folder / "parts.bin").write_bytes(data)
    Image.new("RGB", (16, 16), "#BBFFE0").save(folder / "cell texture.png")
    model = folder / "cell.gltf"
    model.write_text(json.dumps(doc))
    s = rigged()
    s.motion["nodes"]["parcel"]["model3d"]["asset"] = "assets/cell.gltf"
    return build(s), plan_for(s), model, doc


def test_pixi_assets_approval_and_dependency_hashes(tmp_path):
    scene, plan, model, doc = external(tmp_path)
    scene["media"] = media_files(tmp_path, plan, scene)
    assert set(scene["media"]) == {
        "assets/antibody.glb",
        "assets/cell.gltf",
        "assets/parts.bin",
        "assets/cell texture.png",
    }
    info = scene["model_inventory"]["assets/antibody.glb"]
    assert inspect_model(tmp_path, plan, "assets/antibody.glb")["model"] == info
    assert info["bones"] == [["hinge", "leftArm", "rightArm"]]
    assert info["clips"] == ["float", "dock"] and "leftArm" in info["nodes"]
    assert scene["model_inventory"]["assets/cell.gltf"]["morphs"] == [1, 1, 1]
    with pytest.raises(ValueError, match="PixiJS"):
        media_files(tmp_path, plan_for(transfer(), "revideo"), scene)
    Image.new("RGB", (16, 16), "#000000").save(model.parent / "cell texture.png")
    with pytest.raises(ValueError, match="Changed animation assets"):
        resolve(tmp_path, plan, [scene])
    broken = deepcopy(doc)
    broken["nodes"][0]["children"] = [0]
    model.write_text(json.dumps(broken))
    with pytest.raises(ValueError, match="glTF root"):
        media_files(tmp_path, plan, scene)
    (tmp_path / "outside.bin").write_bytes(b"hidden")
    for bad in ["https://example.org/a.bin", "../outside.bin", "%2e%2e/outside.bin", "//example.org/b.bin"]:
        doc["buffers"][0]["uri"] = bad
        model.write_text(json.dumps(doc))
        with pytest.raises(ValueError, match="assets/"):
            media_files(tmp_path, plan, scene)
    with pytest.raises(ValueError, match="GLB"):
        _document(b"glTF")


@requires_browser
def test_pixi_native_seek_and_particle_pixels(tmp_path):
    scene, plan, _, _ = external(tmp_path)
    scene["media"] = media_files(tmp_path, plan, scene)
    resolve(tmp_path, plan, [scene])
    path = tmp_path / "frames.jsonl"
    with path.open("w") as f:

        def samples(s, frames):
            _samples(f, s, s["revideo"]["shots"][0], frames, 24, True, {})

        samples(scene, [(0.63, "plunger"), (0.21, "plunger"), (0.63, "plunger")])
        other = deepcopy(scene)
        other["revideo"]["moves"]["feed"]["gpu_particles"] = None
        samples(other, [(0.63, "plunger")])
        other["revideo"]["nodes"]["plunger"]["socket3d"] = None
        samples(other, [(0.63, "plunger")])
    subprocess.run(
        ["node", str(ENGINE / "render.mjs"), browser(), str(path), "stills", "pixijs"],
        cwd=tmp_path,
        check=True,
        timeout=180,
    )

    def rgb(i):
        return Image.open(tmp_path / f"{i}.png").convert("RGB")

    assert not ImageChops.difference(rgb(0), rgb(2)).getbbox()
    assert ImageChops.difference(rgb(0), rgb(1)).getbbox()
    assert sum(ImageChops.difference(rgb(2), rgb(3)).getchannel("B").histogram()[15:]) > 300

    # Mask probes must still evaluate the hidden animated skeleton driving the prop.
    def center(i):
        return json.loads((tmp_path / f"{i}.json").read_text())["centroid"]

    assert (tmp_path / "0.mask.png").read_bytes() == (tmp_path / "2.mask.png").read_bytes()
    report = json.loads((tmp_path / "0.json").read_text())
    assert report["native3d"]["socket"] == {"target": "socket", "node": "leftArm"}
    assert dist(report["native3d"]["screen"], center(0)) < 10
    assert report["visibleBounds"][2] > 40
    assert center(0) == center(2) == center(3)
    assert dist(center(0), center(1)) > 10
    assert dist(center(0), center(4)) > 30


def test_pixijs_art_catalog_precedes_layout_and_survives_assembly(tmp_path):
    from lib.checkpoint import init_project, write_checkpoint
    from lib.production import next_action
    from tests.lib.test_revideo import submit_fixture

    study = transfer()
    study.motion["nodes"]["parcel"]["model3d"] = {"asset": "assets/antibody.glb", "units": 1.1}
    study.motion["moves"]["feed"]["performance"] = {"clip": "float", "loop": True}
    data = backend_inputs(study, "pixijs")
    p = init_project("film", title="Model", production_plan=data.pop("plan"), pipeline_dir=tmp_path)
    make_assets(p / "assets")
    write_checkpoint(tmp_path, "film", "compose", "in_progress", {})
    submit_fixture(p, data)
    assert next_action(p)["visual"]["next"] == "keyframes"
    before = p / "artifacts/04_art_design/transfer/models.json"
    after = p / "artifacts/05_layout_staging/transfer/models.json"
    assert before.read_bytes() == after.read_bytes()
    scene = json.loads((after.parent / "scene.json").read_text())
    assert scene["revideo"]["nodes"]["parcel"]["model3d"]["clips"][0]["clip"] == "float"
    assert "models" not in scene["revideo"]


@requires_browser
def test_pixi_depth_passes_and_light_tracks_preserve_foreground(tmp_path):
    """A 2D overlay sits above a semi-transparent solid and two crossing rails."""
    from io import BytesIO

    from lib.revideo_stream import _read_frame

    study = transfer()
    study.add(
        "legend",
        [490, 225, 144, 24],
        100,
        "Opaque 2D key",
        [{"kind": "rect", "position": [72, 12], "size": [144, 24], "material": "label"}],
        layer="near",
    )
    study.motion["nodes"]["plunger"]["opacity"] = 0.55
    style = study.motion["style"]
    style["grain"] = 0
    style["lighting"] = {
        "environment": "none",
        "lights": [
            {
                "position": [-1, -2, 2],
                "intensity": 3,
                "keys": [{"at": 1.6, "position": [2, 0, 1], "color": "#FFAE8A"}],
            }
        ],
    }
    style["materials"]["label"] = {"fill": "#E000FE"}
    style["materials"]["coral"] = {
        "fill": "#E34838",
        "pbr": {
            "toon": {"bands": 3},
            "shader": {"color": "rgb + vec3(0.04,0.6,0.3) * (0.7 + 0.3 * sin(p.x + t))"},
        },
    }
    study.motion["shots"][0].update(
        dof={"focus": "socket", "range": 5, "falloff": 100, "blur": 12, "quality": "high"},
        ssao={"radius": 55, "bias": 0.4, "samples": 8, "intensity": 3.5},
    )
    scene = build(study)
    path = tmp_path / "frames.jsonl"
    with path.open("w") as f:
        for feature in ("baseline", "ssao", "dof", "lighting", "toon", "shader"):
            trial = deepcopy(scene)
            rig = trial["revideo"]
            shot = rig["shots"][0]
            if feature in ("ssao", "dof"):
                shot[feature] = None
            elif feature == "lighting":
                rig["style"]["lighting"]["lights"][0]["keys"] = []
            elif feature in ("shader", "toon"):
                rig["nodes"]["parcel"]["parts"][0]["pbr"][feature] = None
            _samples(f, trial, shot, [(1.50, None)], 24, True, {})
    result = subprocess.run(
        ["node", str(ENGINE / "render.mjs"), browser(), str(path), "packed", "pixijs"],
        cwd=tmp_path,
        check=True,
        timeout=240,
        stdout=subprocess.PIPE,
    )
    pipe = BytesIO(result.stdout)
    images = [Image.open(BytesIO(_read_frame(pipe, None)[1])).convert("RGB") for _ in range(6)]
    # Distinct native passes should each affect rendered pixels while leaving the 2D colour key intact.
    base = images[0]
    counts = [im.getcolors(maxcolors=960 * 540) for im in images]
    pixels = [sum(n for n, (r, g, b) in colors if r > 205 and g < 12 and b > 240) for colors in counts]
    assert min(pixels) > 300 and max(pixels) - min(pixels) < 5
    for name, im in zip(("ssao", "dof", "lighting", "toon", "shader"), images[1:]):
        assert sum(ImageChops.difference(base, im).convert("L").histogram()[2:]) > 80, name


def test_example_reuses_saved_chapter_design(tmp_path):
    from examples.revideo.melanoma import STORY, compile_study, run, validate_drafts
    from examples.revideo.melanoma_finish import CUES, DURATION, FPS, captions

    make_assets(tmp_path / "assets")
    assert len(STORY) == len(CUES) == len(DURATION)
    captions(tmp_path)
    srt = (tmp_path / "captions.srt").read_text()
    assert srt.count("-->") == sum(map(len, CUES))
    assert "PD-L1" in srt and "PD-1" in srt
    for i, entry in enumerate(STORY):
        run(tmp_path, i, "design")
        draft = json.loads((tmp_path / str(i) / "design.json").read_text())
        scene = compile_study(tmp_path, i, validate_drafts(draft))
        assert scene["scene"]["id"] == entry[0]
        assert scene["scene"]["end_seconds"] == DURATION[i]
        assert DURATION[i] * FPS == int(DURATION[i] * FPS)
        assert len(scene["shot_list"]) == 2
        assert scene["model_inventory"]
        if entry[0] == "block":
            clips = scene["revideo"]["nodes"]["antibody"]["model3d"]["clips"]
            assert [clip["clip"] for clip in clips] == ["float", "dock"]
            assert clips[1]["start"] == scene["timing"]["events"]["reply"]["marks"]["start"]
