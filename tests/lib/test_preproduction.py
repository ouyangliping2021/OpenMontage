"""Cross-subject contracts, feedback and portable evidence for staged films."""

import json
from contextlib import ExitStack
from xml.etree import ElementTree
from zipfile import ZipFile

import pytest

from examples.revideo.studies import apple, capture, lever, shot, transfer, water
from lib.artifact_audit import audit
from lib.checkpoint import init_project, write_checkpoint
from lib.file_digest import fingerprint
from lib.production import next_action
from lib.production_plan import Plan, load_plan
from lib.production_policy import preflight_plan
from lib.revideo_render import still_input
from lib.visual_workflow import _publish, advance, phases
from tests.lib.test_revideo import review_fixture, submit_fixture


def start(tmp_path, factory):
    drafts = factory().inputs()
    project = init_project(
        "study", title="Preproduction", production_plan=drafts.pop("plan"), pipeline_dir=tmp_path
    )
    write_checkpoint(tmp_path, project.name, "compose", "in_progress", {})
    return project, drafts


def until(project, drafts, stop):
    current = next_action(project)["visual"]
    while current["next"] != stop:
        phase = current["next"]
        current = advance(project, phase, review_fixture(current) if "review" in current else drafts[phase])
    return current


def test_four_gates_bind_real_revisions(tmp_path):
    project, inputs = start(tmp_path, water)
    root = project / "artifacts"
    assert load_plan(project).version == "1.7"
    for gate, following in [
        ("direction_review", "sets"),
        ("art_review", "layout"),
        ("choreography_review", "blocking"),
        ("storyboard_review", "motion"),
    ]:
        current = until(project, inputs, gate)
        assert all((project / name).is_file() for name in current["review"]["files"])
        assert not (root / "visual/motion.json").exists()
        assert not (root / "scenes/water.json").exists()
        assert not (root / "revideo").exists()
        with pytest.raises(ValueError, match=gate):
            advance(project, following, {})
        with pytest.raises(ValueError, match=gate):
            still_input(project, load_plan(project))
        payload = review_fixture(current)
        with pytest.raises(ValueError, match="stale review"):
            advance(project, gate, dict(payload, revision="previous"))
        del payload["scenes"]["water"]["evidence"][current["review"]["scenes"]["water"][0]]
        with pytest.raises(ValueError, match="evidence"):
            advance(project, gate, payload)
        advance(project, gate, review_fixture(current))
    advance(project, "motion", None)
    for path in ("04_art_design/water.svg", "05_layout_staging/water/storyboard.svg"):
        assert ElementTree.parse(root / path).getroot().tag.endswith("svg")
    assert (root / "scenes/water.json").read_bytes() == (
        root / "05_layout_staging/water/scene.json"
    ).read_bytes()
    assert audit(root)["consistency"] == "consistent"


def test_cannot_replace_a_design_or_reuse_an_approval(tmp_path):
    p, drafts = start(tmp_path, apple)
    current = until(p, drafts, "art_review")
    stale = review_fixture(current)
    submit_fixture(p, drafts)
    root = p / "artifacts"
    first = json.loads((root / "workflow.json").read_text())
    revision = first["active"][-1]["revision"]
    path = root / "scenes/apple.json"
    old = path.read_bytes()
    wrong = dict(drafts["blocking"]["apple"], style={})
    with pytest.raises(ValueError, match="Extra inputs"):
        advance(p, "blocking", {"apple": wrong})
    wrong = dict(drafts["layout"]["apple"], camera="auto", shots=[])
    with pytest.raises(ValueError, match="camera policy"):
        advance(p, "layout", {"apple": wrong})
    assert path.read_bytes() == old
    current = advance(p, "art", drafts["art"])
    assert not path.exists()
    assert not (root / "visual/motion.json").exists()
    assert (root / f"history/{revision}/artifacts/scenes/apple.json").read_bytes() == old
    with pytest.raises(ValueError, match="stale review"):
        advance(p, "art_review", stale)
    (root / "04_art_design/apple.svg").write_text("changed")
    with pytest.raises(ValueError, match="Changed art input"):
        advance(p, "art_review", review_fixture(current))
    assert audit(root)["consistency"] == "conflict"


def test_storyboard_shows_effective_camera_and_requires_contact_review(tmp_path):
    project, drafts = start(tmp_path, apple)
    current = until(project, drafts, "storyboard_review")
    review = current["review"]
    assert "contact:drop" in review["scenes"]["apple"]
    assert "animatic" in review["scenes"]["apple"]
    assert not (project / "artifacts/scenes/apple.json").exists()
    assert not (project / "artifacts/visual/motion.json").exists()
    for name in ("animatic.mp4", "timing.json"):
        rel = f"artifacts/05_layout_staging/apple/{name}"
        assert rel in review["files"] and (project / rel).is_file()
    decision = review_fixture(current)
    del decision["scenes"]["apple"]["evidence"]["animatic"]
    with pytest.raises(ValueError, match="evidence"):
        advance(project, "storyboard_review", decision)
    folder = project / "artifacts/05_layout_staging/apple"
    shots = json.loads((folder / "shots.json").read_text())
    assert shots[1]["views"][0]["zoom"] == shots[0]["zoom"]
    assert shots[1]["views"][-1]["zoom"] == shots[1]["zoom"]
    svg = (folder / "storyboard.svg").read_text()
    assert "1.2s out" in svg and "1.2s in" in svg and "s mid" in svg
    (folder / "animatic.mp4").write_bytes(b"changed after review")
    with pytest.raises(ValueError, match="Changed blocking input"):
        advance(project, "storyboard_review", review_fixture(current))


def test_failed_revision_restores_published_artifacts_and_receipts(tmp_path, monkeypatch):
    project, drafts = start(tmp_path, lever)
    submit_fixture(project, drafts)
    root = project / "artifacts"

    def files():
        return {p: p.read_bytes() for p in root.rglob("*") if p.is_file()}

    before = files()

    def fail(*args):
        raise OSError("journal failure")

    with monkeypatch.context() as m:
        m.setattr("lib.execution_limits._event", fail)
        with pytest.raises(OSError, match="journal failure"):
            advance(project, "layout", drafts["layout"])
    assert files() == before
    assert next_action(project)["visual"]["next"] == "keyframes"
    assert audit(root)["consistency"] == "consistent"
    (root / "workflow.json").unlink()
    assert next_action(project)["visual"]["next"] == "motion"
    with pytest.raises(ValueError, match="Changed workflow.json"):
        still_input(project, load_plan(project))
    advance(project, "motion", None)
    assert audit(root)["consistency"] == "consistent"
    last = json.loads((root / "workflow.json").read_text())["active"][-1]
    receipt = root / "history" / last["revision"] / "receipt.json"
    receipt.write_text("{}")
    with pytest.raises(ValueError, match="Changed motion receipt"):
        still_input(project, load_plan(project))
    (root / "scenes/lever.json").write_text("local changes")
    advance(project, "layout", drafts["layout"])
    assert not (root / "scenes/lever.json").exists()
    assert (receipt.parent / "modified/artifacts/scenes/lever.json").read_text() == "local changes"


def test_old_journal_retires_compiled_scenes_without_archiving_inputs_or_media(tmp_path):
    scene = "artifacts/scenes/rain.json"
    timeline = "artifacts/visual/timeline.json"
    audio, video = "assets/audio/mix.wav", "renders/master.mp4"
    entries = []
    for phase, paths in [
        ("motion", [scene]),
        ("inspect", [timeline]),
        ("sources", [timeline, audio]),
        ("preview", [video]),
    ]:
        files = {}
        for rel in paths:
            path = tmp_path / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(rel)
            files[rel] = fingerprint(path)
        entries.append({"phase": phase, "revision": phase, "files": files})
    with ExitStack() as undo:
        _publish(tmp_path, tmp_path / "staged", entries, undo)
        undo.pop_all()
    for phase, rel in [("motion", scene), ("inspect", timeline)]:
        assert not (tmp_path / rel).exists()
        assert (tmp_path / "artifacts/history" / phase / rel).read_text() == rel
    for rel in [audio, video]:
        assert (tmp_path / rel).read_text() == rel


def test_camera_policy_and_materials_reach_render_inputs(tmp_path):
    p, drafts = start(tmp_path, capture)
    treatment = drafts["direction"]["treatments"]["capture"]
    treatment["required_angles"] = ["low", "high", "level"]
    result = submit_fixture(p, drafts)
    assert any(s["pitch"] for s in result["boards"]["capture"]["shot_list"])
    treatment["camera"] = drafts["layout"]["capture"]["camera"] = "level"
    with pytest.raises(ValueError, match="Level camera"):
        advance(p, "direction", drafts["direction"])
    treatment["required_angles"] = ["level"]
    treatment["style"]["materials"]["brass"]["fill"] = "#975634"
    with pytest.raises(ValueError, match="palette"):
        advance(p, "direction", drafts["direction"])
    drafts["direction"]["palette"].append("#975634")
    advance(p, "direction", drafts["direction"])
    result = submit_fixture(p, drafts)
    assert all(s["pitch"] == 0 for s in result["boards"]["capture"]["shot_list"])
    scene = json.loads((p / "artifacts/scenes/capture.json").read_text())
    assert any(part["fill"] == "#975634" for n in scene["revideo"]["nodes"].values() for part in n["parts"])


def test_director_angle_requires_spatial_art_and_effective_pitch(tmp_path):
    project, drafts = start(tmp_path / "flat", water)
    drafts["direction"]["treatments"]["water"]["required_angles"] = ["high"]
    with pytest.raises(ValueError, match="required angles need spatial art"):
        submit_fixture(project, drafts)
    project, drafts = start(tmp_path / "spatial", capture)
    drafts["direction"]["treatments"]["capture"].update(camera="manual", required_angles=["high"])
    shots = [shot(), shot(2, zoom=1.05)]
    shots[1]["framing"] = "High angle"
    drafts["layout"]["capture"].update(camera="manual", shots=shots)
    with pytest.raises(ValueError, match="missing required angles"):
        submit_fixture(project, drafts)
    assert not (project / "artifacts/05_layout_staging/capture/scene.json").exists()


def test_two_scenes_need_separate_decisions_and_geometry(tmp_path):
    first, second = lever().inputs(), water().inputs()
    first["plan"]["duration_seconds"] = 12
    first["scenes"]["scenes"].append(dict(second["scenes"]["scenes"][0], start_seconds=6, end_seconds=12))
    first["direction"]["treatments"].update(second["direction"]["treatments"])
    first["direction"]["palette"] += second["direction"]["palette"]
    for phase in ("events", "sets", "art", "layout", "staging", "choreography", "blocking"):
        first[phase].update(second[phase])
    event = first["events"]["water"]
    event["cues"] = {k: t + 6 for k, t in event["cues"].items()}
    p = init_project("pair", title="Pair", production_plan=first.pop("plan"), pipeline_dir=tmp_path)
    write_checkpoint(tmp_path, p.name, "compose", "in_progress", {})
    current = until(p, first, "direction_review")
    invalid = review_fixture(current)
    del invalid["scenes"]["water"]
    with pytest.raises(ValueError, match="expected exactly"):
        advance(p, "direction_review", invalid)
    result = submit_fixture(p, first)
    assert set(result["boards"]) == {"lever", "water"}
    assert result["boards"]["water"]["shot_list"][0]["at"] == 6
    root = p / "artifacts"
    with ZipFile(tmp_path / "export.zip", "w") as z:
        for path in root.rglob("*"):
            if path.is_file():
                z.write(path, path.relative_to(p))
    assert audit(tmp_path / "export.zip")["consistency"] == "consistent"


def test_mixed_timeline_is_detectable_even_without_a_database(tmp_path):
    with ZipFile(tmp_path / "old.zip", "w") as z:
        z.writestr("scene_plan.json", '{"scenes":[{"id":"rain"}]}')
        z.writestr("visual/timeline.json", '{"rain":{"events":[1]}}')
        z.writestr("scenes/rain.json", '{"events":[2]}')
    report = audit(tmp_path / "old.zip")
    assert report["timeline_scene_differences"] == {"rain": ["events"]}
    assert report["consistency"] == "conflict"


def test_old_plans_retain_their_order_but_new_films_cannot_skip_reviews():
    v15 = Plan.model_validate(dict(lever().plan, version="1.5"))
    assert "art_review" not in phases(v15)
    with pytest.raises(ValueError, match="1.7"):
        preflight_plan(v15)


def test_joint_design_precedes_solving_and_owns_the_motion(tmp_path, monkeypatch):
    project, drafts = start(tmp_path, transfer)
    root = project / "artifacts/05_layout_staging/transfer"
    with monkeypatch.context() as m:
        m.setattr("lib.revideo_scene.compile_scene", lambda *a: pytest.fail("premature compilation"))
        until(project, drafts, "choreography")
        feed = drafts["choreography"]["transfer"]["feed"]
        for field, bad, error in [
            ("reference", "parcel", "another designed object"),
            ("expect", None, "expected spatial change"),
            ("view", "align", "conflicts"),
        ]:
            old = feed.get(field)
            feed[field] = bad
            with pytest.raises(ValueError, match=error):
                advance(project, "choreography", drafts["choreography"])
            feed[field] = old
        assert not root.exists()
        review = advance(project, "choreography", drafts["choreography"])
        assert review["next"] == "choreography_review"
        assert not (root / "scene.json").exists()
        assert ElementTree.parse(root / "space.svg").getroot().tag.endswith("svg")
        entry = json.loads((root / "plan.json").read_text())["events"]["feed"]
        assert entry["camera"][0]["yaw"] and entry["route"]["reference"] == "scanner"
        assert [b["at"] for b in entry["beats"]] == [0, 2.2]
        advance(project, "choreography_review", review_fixture(review))
        with pytest.raises(ValueError, match="Extra inputs"):
            advance(project, "blocking", {"transfer": dict(drafts["blocking"]["transfer"], moves={})})
    submit_fixture(project, drafts)
    report = json.loads((root / "coverage.json").read_text())
    assert report["feed"]["change"] == 525 and len(report["feed"]["samples"]) == 17
    assert report["compress"]["change"] == 54
    assert (root / "routes.svg").is_file()
    feed["expect"] = "back"
    current = advance(project, "choreography", drafts["choreography"])
    assert not (root / "coverage.json").exists()
    assert not (project / "artifacts/scenes/transfer.json").exists()
    with pytest.raises(ValueError, match="stale review"):
        advance(project, "choreography_review", review_fixture(review))
    advance(project, "choreography_review", review_fixture(current))
    with pytest.raises(ValueError, match="expected back relative to scanner"):
        advance(project, "blocking", drafts["blocking"])
    assert not (root / "scene.json").exists()


def test_auto_joint_view_reaches_the_spatial_camera(tmp_path):
    project, drafts = start(tmp_path, transfer)
    drafts["layout"]["transfer"].update(camera="auto", shots=[])
    drafts["direction"]["treatments"]["transfer"].update(camera="auto", required_angles=["high", "level"])
    until(project, drafts, "choreography")
    with pytest.raises(ValueError, match="camera emphasis"):
        advance(project, "choreography", drafts["choreography"])
    for key, view in {"feed": "align", "press": "contact", "compress": "detail", "signal": "settle"}.items():
        drafts["choreography"]["transfer"][key]["view"] = view
    submit_fixture(project, drafts)
    scene = json.loads((project / "artifacts/scenes/transfer.json").read_text())
    first = scene["revideo"]["shots"][0]
    assert first["yaw"] and first["pitch"] > 5 and first["target"] is None
    assert scene["events"]["steps"][0]["emphasis"] == "align"


def test_frozen_16_keeps_original_blocking_contract():
    from lib.preproduction import contract
    from pydantic import TypeAdapter

    study = apple()
    plan = Plan.model_validate(dict(study.plan, version="1.6"))
    assert "choreography" not in phases(plan) and "storyboard_review" in phases(plan)
    TypeAdapter(contract("legacy-blocking")).validate_python(
        {"apple": {k: study.motion[k] for k in ("moves", "actions")}}
    )


def test_spatial_art_study_includes_overhanging_parts():
    from lib.design_sheets import _solid_study
    from lib.preproduction import Art

    study = transfer()
    art = Art.model_validate(study.inputs()["art"]["transfer"]).model_dump()
    size = art["sizes"]["plunger"]
    pose = _solid_study(art["nodes"]["plunger"], size, study.motion["style"]["materials"])
    assert pose["box"][2] > size[0] * 2
    assert {p["fill"] for p in pose["paths"]} == {"#1D66BA", "#3499C7"}


def test_patch_reuses_only_reviewed_evidence_and_resumes(tmp_path):
    project, drafts = start(tmp_path, apple)
    submit_fixture(project, drafts)
    change = {"apple": {"shots": {2: {"center": [492, 268]}}}}
    current = advance(project, "layout", change, patch=True)
    assert current["next"] == "choreography_review"
    assert current["replayed"] == ["staging", "choreography"]
    assert "drop" in current["review"]["scenes"]["apple"]
    assert "retained" in current["review"]
    with pytest.raises(ValueError, match="stale review"):
        advance(project, current["next"], dict(review_fixture(current), revision="previous"))
    current = advance(project, current["next"], review_fixture(current))
    assert current["next"] == "storyboard_review"
    assert "0" in current["review"]["retained"]["items"]["apple"]
    current = advance(project, current["next"], review_fixture(current))
    assert current["next"] == "keyframes"
    assert audit(project / "artifacts")["consistency"] == "consistent"
    scene = json.loads((project / "artifacts/scenes/apple.json").read_text())
    assert scene["revideo"]["shots"][2]["center"] == [492, 268]


def test_patch_swatch_only_requests_affected_objects(tmp_path):
    project, drafts = start(tmp_path, apple)
    submit_fixture(project, drafts)
    color = {"sun": {"fill": "#F5B33D"}}
    patch = {"treatments": {"apple": {"style": {"materials": color}}}}
    current = advance(project, "direction", patch, patch=True)
    assert current["next"] == "direction_review"
    current = advance(project, current["next"], review_fixture(current))
    assert current["next"] == "art_review"
    assert current["review"]["scenes"] == {"apple": ["sun"]}
    current = advance(project, current["next"], review_fixture(current))
    assert current["next"] == "storyboard_review"
    assert "choreography_review" in current["replayed"]
    current = advance(project, current["next"], review_fixture(current))
    assert current["next"] == "keyframes"
    assert audit(project / "artifacts")["consistency"] == "consistent"


def test_patch_cannot_replay_modified_archived_input(tmp_path):
    project, drafts = start(tmp_path, apple)
    submit_fixture(project, drafts)
    patch = {"apple": {"shots": {2: {"center": [492, 268]}}}}
    current = advance(project, "layout", patch, patch=True)
    (path,) = (project / "artifacts/history").glob("*/artifacts/05_layout_staging/blocking.json")
    path.write_text("{}")
    with pytest.raises(ValueError, match="Changed revision input"):
        advance(project, current["next"], review_fixture(current))
    assert next_action(project)["visual"]["next"] == "blocking"


def test_patch_does_not_recompile_independent_scene(tmp_path, monkeypatch):
    from copy import deepcopy
    from lib import revideo_scene

    drafts = apple().inputs()
    plan = drafts.pop("plan")
    plan["duration_seconds"] = 12
    drafts["scenes"]["scenes"].append(
        dict(drafts["scenes"]["scenes"][0], id="repeat", start_seconds=6, end_seconds=12)
    )
    drafts["direction"]["treatments"]["repeat"] = deepcopy(drafts["direction"]["treatments"]["apple"])
    for stage in ("events", "sets", "art", "layout", "staging", "choreography", "blocking"):
        drafts[stage]["repeat"] = deepcopy(drafts[stage]["apple"])
    cues = drafts["events"]["repeat"]["cues"]
    cues.update({key: t + 6 for key, t in cues.items()})
    project = init_project("study", title="Two scenes", production_plan=plan, pipeline_dir=tmp_path)
    write_checkpoint(tmp_path, project.name, "compose", "in_progress", {})
    submit_fixture(project, drafts)
    calls = []
    compile_scene = revideo_scene.compile_scene

    def record(key, *args):
        calls.append(key)
        return compile_scene(key, *args)

    monkeypatch.setattr(revideo_scene, "compile_scene", record)
    current = advance(project, "layout", {"apple": {"shots": {2: {"center": [492, 268]}}}}, patch=True)
    while "review" in current:
        assert set(current["review"]["scenes"]) == {"apple"}
        current = advance(project, current["next"], review_fixture(current))
    assert calls == ["apple"]
    assert current["next"] == "keyframes"
    assert audit(project / "artifacts")["consistency"] == "consistent"
