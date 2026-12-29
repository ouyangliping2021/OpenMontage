"""Cost and camera regressions using disposable production projects."""

import json
import subprocess
import wave

import pytest

from examples.director.cuts import study
from examples.pixijs.relay import relay
from lib.direct import run
from lib.director import proofs
from lib.export_probe import probe_output
from tests.lib.test_animation import requires_browser
from tests.lib.test_director import docs, prepare, read


def sequence_project(project, count):
    film, inputs = read("production/director"), docs()
    film["production"]["duration_seconds"] = 3 * count
    film["fps"] = 30
    designs = {}
    for i in range(count):
        key = "relay" if not i else f"part{i}"
        design = relay()
        if i:
            film["scenes"].append(dict(film["scenes"][0], id=key))
            grades = inputs["color"]["scenes"]
            grades[key] = dict(grades["relay"])
            nodes = inputs["causality"]["nodes"]
            for n in nodes[:2]:
                nodes.append(
                    dict(n, scene=key, id=key + n["id"], after=[key + a for a in n.get("after", [])])
                )
            design["id"] = key
            treatments = design["direction"]["treatments"]
            treatments[key] = treatments.pop("relay")
        designs[key] = design
    run(project, "plan", film)
    for op, data in inputs.items():
        run(project, op, data)
    return film, designs


def test_early_constraints_and_compact_queries(tmp_path):
    project = tmp_path / "film"
    prepare(project)
    assert run(project, "query", scene_id="relay")["focus"] == "#FFC362"
    draft = relay()
    draft["direction"]["treatments"]["relay"]["style"]["materials"]["rail"]["fill"] = "#FFFFFF"
    draft["camera_plan"] = {"captions": ["rail"]}
    draft["art"]["nodes"]["rail"]["layer"] = "far"
    draft["staging"]["beats"][0]["focus"] = "missing"
    bad = run(project, "preflight", draft)
    assert not bad["ok"]
    assert all(s in bad["error"] for s in ("approved palette", "foreground caption", "visible focus"))
    with pytest.raises(ValueError, match="foreground caption"):
        run(project, "design", draft)
    assert run(project, "status")["next"] == "design"
    draft = relay()
    draft["camera_plan"] = {"captions": ["rail"]}
    # Put the title under the moving ball with almost all text outside the safe area.
    draft["art"]["nodes"]["rail"]["parts"][0].update(kind="text", data="Contact")
    draft["layout"]["placements"]["rail"]["box"][1] = 116
    for name in ("ball", "wheel"):
        draft["sets"]["objects"][name]["support"] = draft["sets"]["world"]
    result = run(project, "preflight", draft)
    assert result["ok"], result
    assert {"caption_margin", "caption_overlap"} <= {w["issue"] for w in result["warnings"]}
    assert not (project / "artifacts/scenes/relay/design.json").exists()
    run(project, "design", relay())
    info = run(project, "query", scene_id="relay", node="wheel")
    assert info["node"]["parts"] == 2 and "data" not in json.dumps(info)
    assert run(project, "summary")["stages"]["design"]["failures"] == 1


def test_incremental_media_quality_and_corrupt_cache(tmp_path, monkeypatch):
    p = tmp_path / "film"
    film, drafts = sequence_project(p, 2)
    for draft in drafts.values():
        run(p, "design", draft)
    calls = []

    def track(fn):
        def wrapper(scene, *args):
            calls.append((fn.__name__, scene["scene"]["id"]))
            return fn(scene, *args)

        return wrapper

    for op in ("storyboard_render", "animatic_render"):
        monkeypatch.setattr(proofs, op, track(getattr(proofs, op)))

    def render(keys):
        calls.clear()
        run(p, "storyboard")
        result = run(p, "animatic")
        assert calls == [(op, k) for op in ("storyboard_render", "animatic_render") for k in keys]
        assert probe_output(p / result["clip"])["duration_seconds"] == 6
        return result["revision"]

    before = render(list(drafts))
    drafts["part1"]["staging"]["beats"][-1]["at"] = 2.7
    run(p, "design", drafts["part1"])
    assert render(["part1"]) != before
    assert run(p, "summary")["recent"][-1]["reused"] == 1
    run(p, "plan", dict(film, proxy_quality="full"))
    render(list(drafts))
    run(p, "plan", film)
    render([])
    # Reassemble with a different mix. Valid scene clips do not need painting.
    audio = "assets/audio/mix.wav"

    def sound(value):
        with wave.open(str(p / audio), "wb") as stream:
            stream.setparams((1, 2, 48000, 0, "NONE", ""))
            stream.writeframes(value * 48000)

    sound(b"\0\0")
    calls.clear()
    assert run(p, "plan", dict(film, audio=audio))["next"] == "animatic"
    run(p, "animatic")
    assert calls == []
    (p / ".director-cache/fast/animatic/relay/animatic.mp4").write_bytes(b"damaged")
    sound(b"\x01\0")
    run(p, "animatic")
    assert calls == [("animatic_render", "relay")]
    assert run(p, "summary")["last_next"] == "review"


def test_sound_lead_and_cross_scene_cut(tmp_path):
    p = tmp_path / "film"
    film, drafts = sequence_project(p, 2)
    audio = "assets/audio/cue.wav"
    with wave.open(str(p / audio), "wb") as stream:
        stream.setparams((1, 2, 48000, 0, "NONE", ""))
        stream.writeframes(b"\xff\x2f\0\0" * 2400)
    sound = dict(event="roll", asset=audio, offset=-0.25)
    first = relay()
    first["events"]["sounds"] = [sound]
    assert not run(p, "preflight", first)["ok"]
    second = drafts["part1"]
    second["events"]["sounds"] = [sound]
    second["camera_plan"] = dict(
        cuts=[
            dict(
                start=0,
                kind="eyeline",
                outgoing="wheel",
                incoming="ball",
                gaze=[0.25, 0.5],
                reason="Track the incoming disc",
            )
        ]
    )
    for draft in drafts.values():
        run(p, "design", draft)
    run(p, "storyboard")
    cuts = json.loads((p / "artifacts/storyboard/edit_list.json").read_text())
    assert len(cuts) == 3
    cut = next(item for item in cuts if item["kind"] == "eyeline")
    assert cut["at"] == 3 and cut["before"]["frame"] == 89 and "gaze_error" in cut
    result = run(p, "animatic")
    pcm = subprocess.check_output(
        [
            "ffmpeg",
            "-v",
            "error",
            "-i",
            str(p / result["clip"]),
            "-ar",
            "48000",
            "-ac",
            "1",
            "-f",
            "s16le",
            "-",
        ]
    )
    assert any(pcm[2 * 132480 : 2 * 135000]) and not any(pcm[2 * 48000 : 2 * 96000])
    # A referenced sound affects only its own scene's cached proxy and the reassembled mix.
    with wave.open(str(p / audio), "wb") as stream:
        stream.setparams((1, 2, 48000, 0, "NONE", ""))
        stream.writeframes(bytes(9600))
    assert run(p, "status")["next"] == "storyboard"
    run(p, "storyboard")
    run(p, "animatic")
    assert run(p, "summary")["recent"][-1]["changed"] == ["part1"]


@pytest.mark.parametrize(("kind", "clue"), [("motion", "direction_cosine"), ("occlusion", "coverage")])
def test_cut_warnings(tmp_path, kind, clue):
    p = tmp_path / "film"
    prepare(p)
    scene = study()
    scene["camera_plan"]["cuts"][0]["kind"] = kind
    run(p, "design", scene)
    run(p, "storyboard")
    (cut,) = json.loads((p / "artifacts/storyboard/edit_list.json").read_text())
    assert cut["checks"] and (clue in cut or clue in cut["before"])
    assert run(p, "animatic")["edit_review"]["first_times"] == [1.0]


@requires_browser
def test_match_cut_native_masks_and_hold(tmp_path):
    p = tmp_path / "film"
    prepare(p)
    scene = study()
    check = run(p, "preflight", scene, pixels=True)
    assert all(f["visible_pixels"] for f in check["frames"])
    assert run(p, "preflight", scene, pixels=True)["cache"]["rendered_frames"] == 0
    assert run(p, "status")["next"] == "design"
    run(p, "design", scene)
    run(p, "storyboard")
    (edit,) = json.loads((p / "artifacts/storyboard/edit_list.json").read_text())
    assert edit["kind"] == "graphic" and edit["size_change"] < 0.01
    assert edit["focus_jump"] < 0.05 and edit["checks"] == []
    result = run(p, "preview", scene_id="relay", clip=True)
    assert probe_output(p / result["path"])["duration_seconds"] == 3
    scene["camera_plan"]["cuts"][0]["transition_seconds"] = 0.15
    matched = run(p, "preview", scene, at=[1.08])
    assert matched["cache"]["rendered_frames"] == 1
