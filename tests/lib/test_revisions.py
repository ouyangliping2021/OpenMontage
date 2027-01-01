"""End-to-end post-finish edits use real encoded media in disposable projects."""

import argparse
import json
import shutil
import subprocess

import pytest
import yaml
from PIL import Image

from lib import revision_media as media
from lib.checkpoint import init_project, write_checkpoint
from lib.direct import run as direct
from lib.file_digest import fingerprint
from lib.paths import REPO_ROOT
from lib.production import next_action
from lib.revision_scene import ranges, selection
from lib.revisions import add_parser, run
from tests.lib.test_animation import requires_browser


def edit(project, *args):
    parser = argparse.ArgumentParser()
    add_parser(parser.add_subparsers())
    return run(project, parser.parse_args(["revise", project.name, *map(str, args)]))


def example(name):
    return yaml.safe_load((REPO_ROOT / f"examples/production/{name}.yaml").read_text(encoding="utf8"))


def clip(path, count, *, audio=False):
    command = [
        "ffmpeg",
        "-v",
        "error",
        "-f",
        "lavfi",
        "-i",
        f"testsrc2=size=160x90:rate=12:duration={count / 12}",
    ]
    if audio:
        command += ["-f", "lavfi", "-i", "sine=frequency=400:duration=1", "-c:a", "aac"]
    command += ["-c:v", "libx264", "-threads", "1", "-frames:v", str(count), str(path)]
    subprocess.run(command, check=True, timeout=30)


@pytest.fixture
def finished(tmp_path):
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        pytest.skip("FFmpeg required")
    data = dict(example("trim"), duration_seconds=1, resolution="160x90")
    project = init_project("edit", pipeline_dir=tmp_path, title="Edit", production_plan=data)
    write_checkpoint(tmp_path, project.name, "compose", "in_progress", {})
    video = "renders/out.mp4"
    clip(project / video, 12, audio=True)
    report = dict(
        version="1.0", outputs=[dict(path=video, format="mp4", duration_seconds=1, resolution="160x90")]
    )
    write_checkpoint(tmp_path, project.name, "compose", "completed", {"render_report": report})
    Image.new("RGB", (160, 90), "red").save(project / "assets/red.png")
    return project


def preview(project, frames, *extra):
    return edit(
        project, "preview", "--scene", "video", "--frames", frames, "--replace", "assets/red.png", *extra
    )


def accept(project, row, *extra):
    return edit(project, "accept", row["revision"], "--observation", "Fixture playback observation", *extra)


@pytest.mark.parametrize("spec", ["", "0", "-1", "2-1", "4", "1,1", "1-2,2-3", "1.5", "1,,3"])
def test_reject_invalid_or_overlapping_ranges(spec):
    with pytest.raises(ValueError):
        selection((10, 13), spec)


def test_local_frame_numbers():
    assert selection((10, 34), "1,3-4,24") == {10, 12, 13, 33}
    assert ranges({10, 12, 13, 33}, 10) == "1,3-4,24"
    assert selection((10, 34), None, True) == set(range(10, 34))
    with pytest.raises(ValueError):
        selection((10, 34), "1", True)


def test_local_rectangle_exact_and_reversible(finished):
    p = finished
    original = p / "renders/out.mp4"
    stored = {
        f: fingerprint(f) for f in [original, p / "checkpoint_compose.json", p / "production_plan.json"]
    }
    status = edit(p, "status")
    assert status["total_frames"] == 12 and status["current"] == "original"
    sheet = edit(p, "extract", "--scene", "video", "--frames", "1,12")
    assert sorted(f.name for f in (p / sheet["directory"]).iterdir()) == [
        "frame-00000001.png",
        "frame-00000012.png",
    ]
    change = preview(p, 7, "--box", 20, 16, 32, 24)
    assert change["changed"] == "7" and change["verified_unchanged"] == 11
    assert change["audio_tracks"] == 1
    assert next_action(p)["delivery"][0]["path"] == "renders/out.mp4"
    candidate = p / change["video"]["path"]
    movie = media.inspect(original)
    assert media._audio(original) == media._audio(candidate)
    with media._decode(original, movie) as a, media._decode(candidate, movie) as b:
        for i in range(12):
            old, new = a.read(movie.size), b.read(movie.size)
            if i != 6:
                assert old == new
            else:
                assert old != new
                for offset, w, x, y, dx, dy, h in [
                    (0, 160, 20, 16, 32, 24, 90),
                    (14400, 80, 10, 8, 16, 12, 45),
                    (18000, 80, 10, 8, 16, 12, 45),
                ]:
                    for j in range(h):
                        k = offset + w * j
                        if y <= j < y + dy:
                            assert (
                                old[k : k + x] == new[k : k + x]
                                and old[k + x + dx : k + w] == new[k + x + dx : k + w]
                            )
                        else:
                            assert old[k : k + w] == new[k : k + w]
    accept(p, change)
    assert next_action(p)["delivery"][0] == change["video"]
    later = preview(p, 12)
    assert later["parent"] == change["revision"]
    accept(p, later)
    assert media._decoded_hashes(p / later["video"]["path"])[:11] == media._decoded_hashes(candidate)[:11]
    assert edit(p, "undo", later["revision"])["current"] == change["revision"]
    assert edit(p, "undo", change["revision"])["current"] == "original"
    assert next_action(p)["action"] == "finished"
    assert all(fingerprint(f) == sha for f, sha in stored.items())


def test_decisions_bound_to_video_and_generation(finished):
    a, b = preview(finished, 3), preview(finished, 6)
    accept(finished, a)
    with pytest.raises(ValueError, match="Stale"):
        accept(finished, b)
    edit(finished, "undo", a["revision"])
    with pytest.raises(ValueError, match="Stale"):
        accept(finished, b)
    edit(finished, "discard", b["revision"])
    c = preview(finished, 4)
    (finished / c["video"]["path"]).write_bytes(b"modified")
    with pytest.raises(ValueError, match="changed or missing"):
        accept(finished, c)
    assert edit(finished, "history")["current"] == "original"


def test_replacement_scope_and_guardrails(finished, monkeypatch):
    p = finished
    with pytest.raises(ValueError, match="one full-resolution"):
        preview(p, "3,5")
    with pytest.raises(ValueError, match="chroma"):
        preview(p, 3, "--box", 3, 4, 6, 6)
    with pytest.raises(ValueError, match="Unknown scene"):
        edit(p, "preview", "--scene", "typo", "--whole-scene", "--replace", "assets/red.png")
    with pytest.raises(ValueError, match="assets"):
        edit(p, "preview", "--scene", "video", "--whole-scene", "--replace", "renders/out.mp4")
    with pytest.raises(ValueError, match="without symlinks"):
        (p / "assets/link.png").symlink_to(p / "assets/red.png")
        edit(p, "preview", "--scene", "video", "--frames", "1", "--replace", "assets/link.png")
    clip(p / "assets/pair.mp4", 2)
    with pytest.raises(ValueError, match="match selected"):
        edit(p, "preview", "--scene", "video", "--whole-scene", "--replace", "assets/pair.mp4")
    monkeypatch.setattr(media, "_decoded_hashes", lambda path: [])
    with pytest.raises(ValueError, match="verification failed"):
        preview(p, 5)
    assert not edit(p, "history")["events"]
    (p / "renders/out.mp4").write_bytes(b"damaged")
    with pytest.raises(ValueError, match="verified finished"):
        preview(p, 1)


@requires_browser
def test_finished_two_scene_native_edits_only_render_selected_frames(tmp_path):
    from examples.pixijs.relay import relay

    p = tmp_path / "film"
    data = example("relay")
    data["fps"] = 12
    data["production"]["duration_seconds"] = 6
    data["scenes"].append(dict(data["scenes"][0], id="second"))
    direct(p, "plan", data)
    with pytest.raises(ValueError, match="verified finished"):
        edit(p, "status")
    for key in ("relay", "second"):
        design = relay()
        design["id"] = key
        treatments = design["direction"]["treatments"]
        treatments[key] = treatments.pop("relay")
        proof = direct(p, "design", design)[key]
        direct(
            p,
            "review",
            dict(
                id=key,
                revision=proof["revision"],
                accepted=True,
                at=1.1,
                observation="Fixture contact on the horizontal rail",
            ),
        )
    direct(p, "finish")
    original = {
        f: (fingerprint(f), f.stat().st_mtime_ns) for f in (p / "artifacts").rglob("*") if f.is_file()
    }
    base = media._decoded_hashes(p / "renders/final.mp4")
    patch = tmp_path / "patch.json"
    patch.write_text(json.dumps({"art": {"nodes": {"wheel": {"parts": {"1": {"position": [40, 30]}}}}}}))
    a = edit(p, "preview", "--scene", "second", "--frames", "1,9-10,36", "--patch", patch)
    assert a["rendered_frames"] == 4 and a["absolute_frames"] == "37,45-46,72"
    hashes = media._decoded_hashes(p / a["video"]["path"])
    assert [i + 1 for i, pair in enumerate(zip(base, hashes)) if pair[0] != pair[1]] == [37, 45, 46, 72]
    accept(p, a)
    b = edit(p, "preview", "--scene", "relay", "--whole-scene", "--patch", patch)
    assert b["rendered_frames"] == 36 and b["verified_unchanged"] >= 36
    assert media._decoded_hashes(p / b["video"]["path"])[36:] == hashes[36:]
    accept(p, b)
    assert direct(p, "status")["delivery"][0]["path"] == b["video"]["path"]
    patch.write_text(json.dumps({"art": {"nodes": {"ball": {"parts": {"1": {"size": [10, 10]}}}}}}))
    c = edit(p, "preview", "--scene", "second", "--whole-scene", "--patch", patch)
    assert c["rendered_frames"] == 36
    versions = {}
    for item in c["designs"]:
        design = json.loads((p / item["path"]).read_text())
        assert design["art"]["nodes"]["ball"]["parts"][1]["size"] == [10, 10]
        versions[item["frames"]] = design["art"]["nodes"]["wheel"]["parts"][1]["position"]
    assert versions == {"1,9-10,36": [40, 30], "2-8,11-35": [40, 16]}
    assert (
        media._decoded_hashes(p / c["video"]["path"])[:36]
        == media._decoded_hashes(p / b["video"]["path"])[:36]
    )
    assert all((fingerprint(f), f.stat().st_mtime_ns) == signature for f, signature in original.items())


def test_sparse_png_folder_preserves_order_and_ignores_other_files(finished):
    p = finished
    path = p / "assets/frames"
    path.mkdir()
    for n, color in ((1, "yellow"), (2, "lime"), (7, "blue"), (12, "black")):
        Image.new("RGB", (160, 90), color).save(path / f"frame-{n:08d}.png")
    change = edit(p, "preview", "--scene", "video", "--frames", "12,1,7", "--replace", "assets/frames")
    assert change["changed"] == "1,7,12"
    assert len(change["replacement"]["files"]) == 3
    hashes = media._decoded_hashes(p / change["video"]["path"])
    assert len({hashes[i] for i in (0, 6, 11)}) == 3
    assert hashes[1] == media._decoded_hashes(p / "renders/out.mp4")[1]
    with pytest.raises(ValueError, match="Missing"):
        edit(p, "preview", "--scene", "video", "--frames", "8,12", "--replace", "assets/frames")


def test_independent_and_human_evidence_bound_to_new_preview(tmp_path):
    from lib.revisions import _approval

    row = dict(checks=["playback", "viewer", "reviewer", "human"], revision="v2", video={"sha256": "hash"})
    args = argparse.Namespace(observation="Fixture", human_approved=False, evidence=None)
    with pytest.raises(ValueError, match="human"):
        _approval(row, args)
    args.human_approved = True
    with pytest.raises(ValueError, match="Independent"):
        _approval(row, args)
    args.evidence = tmp_path / "evidence.json"
    doc = dict(
        revision="v1",
        sha256="hash",
        viewer=dict(task_id="v", observation="Fixture"),
        reviewer=dict(task_id="v", observation="Fixture"),
        creator="a",
        accepted=True,
    )
    args.evidence.write_text(json.dumps(doc))
    with pytest.raises(ValueError, match="Stale"):
        _approval(row, args)
    doc["revision"] = "v2"
    args.evidence.write_text(json.dumps(doc))
    with pytest.raises(ValueError, match="independent reviewer"):
        _approval(row, args)
    doc["reviewer"]["task_id"] = "r"
    args.evidence.write_text(json.dumps(doc))
    assert _approval(row, args)["evidence"]["revision"] == "v2"


@pytest.mark.skipif(not shutil.which("ffmpeg") or not shutil.which("ffprobe"), reason="Requires FFmpeg")
def test_auto_approved_scenes_and_multiple_outputs(tmp_path):
    plan = dict(example("trim"), duration_seconds=1, resolution="160x90", require_audio=False)
    plan["steps"].insert(
        0, dict(name="shots", skills=["scenes"], goal="Locate two cuts", outputs=["scene_plan"])
    )
    plan["steps"][-1]["inputs"] = ["scene_plan"]
    project = init_project("auto", pipeline_dir=tmp_path, title="Two exports", production_plan=plan)
    cuts = [
        dict(id=key, start_seconds=a, end_seconds=b, description=key, type="broll")
        for key, a, b in (("first", 0, 0.5), ("last", 0.5, 1))
    ]
    write_checkpoint(tmp_path, "auto", "shots", "in_progress", {})
    write_checkpoint(tmp_path, "auto", "shots", "completed", {"scene_plan": dict(version="1.0", scenes=cuts)})
    write_checkpoint(tmp_path, "auto", "compose", "in_progress", {})
    outputs = []
    for name in ("red", "blue"):
        path = f"renders/{name}.mp4"
        clip(project / path, 12)
        outputs.append(dict(path=path, format="mp4", duration_seconds=1, resolution="160x90"))
    write_checkpoint(
        tmp_path, "auto", "compose", "completed", {"render_report": dict(version="1.0", outputs=outputs)}
    )
    original = (project / "checkpoint_shots.json").read_bytes()
    with pytest.raises(ValueError, match="one export"):
        edit(project, "status")
    assert edit(project, "status", "--output", 2)["scenes"]["last"]["first"] == 7
    clip(project / "assets/take.mp4", 6)
    row = edit(
        project, "preview", "--output", 2, "--scene", "last", "--whole-scene", "--replace", "assets/take.mp4"
    )
    assert row["absolute_frames"] == "7-12" and row["rendered_frames"] == 0
    accept(project, row, "--output", 2)
    result = next_action(project)["delivery"]
    assert result[0]["path"] == "renders/red.mp4" and result[1] == row["video"]
    assert (project / "checkpoint_shots.json").read_bytes() == original
