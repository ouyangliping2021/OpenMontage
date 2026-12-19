"""Offline acceptance tests for shared craft, tool permissions and versioned work."""
import shutil
import subprocess
from pathlib import Path

import jsonschema
import pytest
import yaml

from lib.checkpoint import CheckpointValidationError, init_project, write_checkpoint
from lib.execution_limits import ProductionPaused
from lib.operation_contracts import contract, operation, operation_map
from lib.pipeline_loader import list_pipelines, load_pipeline_readonly
from lib.production import execute_tool, next_action
from lib.production_plan import Plan, catalog
from lib.production_policy import PolicyDenied, preflight_plan
from lib.units import check_units, run, skill_packet, start, summary, validate_skill
from tools.tool_registry import registry

ROOT = Path(__file__).resolve().parents[2]


def plan(skills, operations, **overrides):
    data = yaml.safe_load((ROOT / "examples/production/direct.yaml").read_text())
    data["steps"][0].update(skills=skills, tools=list(operations), operations=operations)
    data.update(overrides)
    return Plan.model_validate(data)


def active(tmp_path, skills, operations, **overrides):
    project = init_project("example", title="Test", pipeline_dir=tmp_path,
                           production_plan=plan(skills, operations, **overrides))
    write_checkpoint(tmp_path, project.name, "compose", "in_progress", {})
    return project


def submit(project, key, data, inputs=None, unit=None, **options):
    unit = unit or key
    packet = start(project, dict(skill=key, unit=unit, actor="creator", inputs=inputs or {
                                     key: "fixture" for key in catalog()[key]["input_fields"]},
                                 **options))
    return run(project, dict(action="submit", unit=unit, revision=packet["revision"],
                             actor="creator", output=data))


def review(project, packet, passed=True, actor="reviewer"):
    return run(project, dict(action="review", unit=packet["unit"], revision=packet["revision"],
                             actor=actor if actor != "reviewer" else actor + packet["receipt"], context="fresh",
                             receipt=packet["receipt"], passed=passed,
                             evidence="Checked the input and result at the first and last timecodes"))


def test_complete_operation_inventory():
    registry.ensure_discovered()
    assert len(registry.list_all()) >= 164
    for name in registry.list_all():
        tool = registry.get(name)
        assert tool.output_schema["properties"], name
        for op, inputs in operation_map(tool).items():
            item = contract(tool, op)
            assert operation(tool, inputs, [op]) == op
            assert item["verify"] and item["revise"] and item["cost"]
            for key in ("inputs", "data"):
                schema = item[key]
                jsonschema.Draft202012Validator.check_schema(schema)
                assert schema["properties"], (name, op)
                assert set(schema.get("required", [])) <= schema["properties"].keys(), (name, op)


def test_each_skill_has_a_standalone_task_and_rejects_missing_output():
    for name, entry in catalog().items():
        packet = skill_packet(name, {k: "test" for k in entry["input_fields"]})
        with pytest.raises(ValueError):
            skill_packet(name, {"wrong": "field"})
        assert (ROOT / packet["guide"]).exists()
        assert packet["contract"]["revise"] and packet["contract"]["verify"]
        with pytest.raises(ValueError):
            validate_skill(name, {})
    assigned = set()
    for p in set(list_pipelines()) - {"framework-smoke"}:
        for spec in load_pipeline_readonly(p)["stages"]:
            assert set(spec["craft"]) <= catalog().keys()
            assigned.update(spec["craft"])
    assert {k for k, v in catalog().items() if v["skill"].startswith("craft/")} <= assigned


def test_plans_fail_closed():
    with pytest.raises(ValueError):
        preflight_plan(plan(["compose"], {"threejs_asset_catalog": ["typo"]}))
    with pytest.raises(PolicyDenied):
        preflight_plan(plan(["compose"], {"threejs_asset_catalog": ["list", "install"]}))
    with pytest.raises(ValueError):
        plan(["compose"], {"clip_search": ["rank_for_slot"]})
    with pytest.raises(ValueError):
        plan(["compose"], {"video_selector": ["rank", "text_to_video"]})
    with pytest.raises(ValueError):
        plan(["compose"], {"music_library": []})
    with pytest.raises(ValueError):
        plan(["compose"], {"music_library": ["run"]}, permissions={"denied_tools": ["music_library"]})


def test_local_catalogs_and_offline_ranking(tmp_path, monkeypatch):
    project = active(tmp_path, ["compose"], {
        "threejs_asset_catalog": ["list", "inspect"], "music_library": ["run"],
        "clip_search": ["stats"], "video_selector": ["rank"],
    })
    def call(name, **kwargs):
        return execute_tool(project, name, kwargs)
    assert call("threejs_asset_catalog", operation="list").data["catalogs"]
    with pytest.raises(PolicyDenied):
        call("threejs_asset_catalog", operation="install")
    with pytest.raises(PolicyDenied):
        call("threejs_asset_catalog")
    with pytest.raises(PolicyDenied):
        call("clip_search", operation="rank_for_slot", corpus_dir=str(project))
    with pytest.raises(PolicyDenied):
        call("music_library", library_dir=str(tmp_path))
    folder = project / "local"
    folder.mkdir()
    assert call("music_library", library_dir=str(folder)).data["track_count"] == 0
    assert call("clip_search", operation="stats", corpus_dir=str(folder)).data["rows"] == 0
    (folder / "escape").symlink_to(tmp_path)
    with pytest.raises(PolicyDenied):
        call("music_library", library_dir=str(folder))
    monkeypatch.setattr(registry.get("video_selector"), "_providers", lambda: pytest.fail("probed"))
    result = call("video_selector", operation="rank", prompt="one shot")
    assert result.data["metadata_only"] and result.data["rankings"]
    with pytest.raises(PolicyDenied):
        call("video_selector", operation="text_to_video", prompt="one shot")


def test_documentary_reject_revise_and_propagate_only_to_readers(tmp_path):
    project = active(tmp_path, ["shot_selection", "reuse_check", "rights_check"], {}, mode="auto")
    slot = dict(slot_id="first", asset_id="harbor", in_seconds=3, out_seconds=7, rationale="reveal")
    packet = submit(project, "shot_selection", slot)
    with pytest.raises(ValueError, match="distinct reviewer"):
        review(project, packet, actor="creator")
    with pytest.raises(ValueError):
        review(project, {**packet, "receipt": "not-the-receipt"})
    review(project, packet, False)
    with pytest.raises(ValueError, match="accepted"):
        start(project, dict(skill="reuse_check", unit="reuse", actor="maker",
                            inputs={"clip": {"$from": "shot_selection.asset_id"}}))
    packet2 = submit(project, "shot_selection", {**slot, "out_seconds": 6}, retry=1)
    with pytest.raises(ValueError, match="Superseded"):
        review(project, packet)
    review(project, packet2)
    other = submit(project, "rights_check", dict(asset_id="theme", decision="cleared", evidence="license"))
    review(project, other)
    check = submit(project, "reuse_check", dict(overlaps=[], disposition="unique"),
                   inputs={"assignments": [{"$from": "shot_selection.asset_id"}]})
    assert check["inputs"]["assignments"] == ["harbor"]
    review(project, check)
    check_units(project, "compose")
    with pytest.raises(ValueError, match="Cyclic"):
        submit(project, "shot_selection", slot, retry=2, requires=["reuse_check"])
    review(project, submit(project, "shot_selection", slot, retry=2))
    states = next_action(project)["units"]
    assert states["rights_check"] == {"revision": 1, "state": "accepted"}
    assert states["reuse_check"]["state"] == "stale"
    with pytest.raises(CheckpointValidationError, match="reuse_check"):
        check_units(project, "compose")
    with pytest.raises(ProductionPaused):
        submit(project, "shot_selection", slot, retry=3)


def test_opted_in_work_blocks_stage_without_replacing_review(tmp_path):
    data = plan(["compose"], {}, mode="auto").model_dump()
    data["steps"].insert(0, {"name": "pick", "goal": "Select an opening", "skills": ["audience_hook"],
                             "outputs": ["opening"]})
    project = init_project("example", title="Test", pipeline_dir=tmp_path, production_plan=data)
    write_checkpoint(tmp_path, project.name, "pick", "in_progress", {})
    packet = submit(project, "audience_hook", {"opening": "question", "payoff": "answer"})
    artifacts = {"opening": {"text": "question"}}
    with pytest.raises(CheckpointValidationError, match="Unaccepted"):
        write_checkpoint(tmp_path, project.name, "pick", "completed", artifacts)
    review(project, packet)
    write_checkpoint(tmp_path, project.name, "pick", "completed", artifacts)
    assert next_action(project)["stage"] == "compose"


@pytest.mark.skipif(not shutil.which("ffmpeg") or not shutil.which("ffprobe"), reason="Needs FFmpeg")
def test_talking_head_real_retime_probe_and_reuse(tmp_path):
    project = active(tmp_path, ["retime", "caption_layout", "reframe"],
                     {"video_trimmer": ["speed"], "audio_probe": ["run"], "video_analyzer": ["transcript_only"]})
    src = project / "speaker.mp4"
    out = project / "retimed.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=160x90:rate=25",
                    "-f", "lavfi", "-i", "sine=frequency=440", "-t", "2", "-c:v", "libx264",
                    "-c:a", "aac", str(src)], check=True)
    trim = start(project, dict(unit="speed", actor="editor", tool="video_trimmer", operation="speed",
                               inputs={"input_path": str(src), "output_path": str(out), "speed_factor": 2},
                               source_files=[str(src)]))
    assert out.is_file()
    time_map = {"duration_seconds": 1, "segments": trim["output"]["segments"]}
    validate_skill("retime", time_map)
    with pytest.raises(ValueError, match="Timeline length"):
        validate_skill("retime", {**time_map, "duration_seconds": 2})
    review(project, trim)
    probe = start(project, dict(unit="probe", actor="editor", tool="audio_probe",
                                inputs={"input_path": {"$from": "speed.output"}}))
    assert probe["output"]["duration_seconds"] == pytest.approx(1, abs=.12)
    review(project, probe)
    caption = submit(project, "caption_layout", {"style": "white", "cues": ["first"]}, requires=["speed"])
    review(project, caption)
    framing = submit(project, "reframe", {"framing": "center", "keyframes": [0]})
    review(project, framing)
    transcript = {"segments": [{"text": "line", "start": 0, "end": 1}]}
    reused = execute_tool(project, "video_analyzer", {"analysis_depth": "transcript_only",
                          "source": str(src), "transcript": transcript, "output_dir": str(project / "analysis")})
    assert "transcript_reused" in reused.data["_analysis_meta"]["steps_completed"]
    out.write_bytes(b"changed media")
    states = summary(project, "compose")
    assert all(states[k]["state"] == "stale" for k in ["speed", "probe", "caption_layout"])
    assert states["reframe"]["state"] == "accepted"


def test_operation_alias_and_resume_cannot_change_approved_route():
    registry.ensure_discovered()
    tool = registry.get("flux3_fal_image")
    assert set(operation_map(tool)) == {"generate", "edit"}
    assert operation(tool, {"operation": "edit"}, ["edit"]) == "edit"
    for override in ({"generation_mode": "generate"}, {"resume_job": {"operation": "generate"}}):
        with pytest.raises(ValueError, match="Conflicting"):
            operation(tool, {"operation": "edit", **override}, ["edit"])
    with pytest.raises(ValueError):
        operation(registry.get("seedance_ark"), {"operation": "text_to_video", "task_action": "cancel"},
                  ["text_to_video"])


def test_search_cannot_download_or_inherit_another_step_permission(tmp_path, monkeypatch):
    import requests
    calls = []

    class Reply:
        def raise_for_status(self):
            pass

        def json(self):
            return {"photos": [{"id": 1, "alt": "harbor"}]}

    def search(url, **kwargs):
        calls.append(url)
        return Reply()

    monkeypatch.setenv("PEXELS_API_KEY", "fake-key")
    monkeypatch.setattr(requests, "get", search)
    project = active(tmp_path, ["compose"], {"pexels_image": ["search"]},
                     method="stock_footage", permissions={"allow_network": True, "allow_stock_media": True})
    result = start(project, {"unit": "lookup", "tool": "pexels_image", "actor": "searcher",
                             "operation": "search", "inputs": {"query": "harbor"}})
    assert result["output"]["candidates"][0]["id"] == 1
    assert not result["files"]
    for data in ({"acquisition": "download"}, {}):
        with pytest.raises(PolicyDenied):
            execute_tool(project, "pexels_image", {"query": "harbor", **data})
    assert len(calls) == 1


def test_fixed_pipeline_exposes_only_its_stage_craft(tmp_path):
    project = init_project("talk", title="Talk", pipeline_type="talking-head", pipeline_dir=tmp_path)
    write_checkpoint(tmp_path, project.name, "idea", "in_progress", {})
    assert "audience_hook" in next_action(project)["craft"]
    with pytest.raises(ValueError, match="outside"):
        start(project, {"unit": "layout", "actor": "editor", "skill": "caption_layout", "inputs": {}})
    packet = submit(project, "audience_hook", {"opening": "a", "payoff": "b"})
    with pytest.raises(ValueError, match="fresh"):
        run(project, {"action": "review", "unit": "audience_hook", "revision": 1, "receipt": packet["receipt"]})
    review(project, packet)
    assert next_action(project)["gate"]


def test_local_delivery_writes_only_a_new_export(tmp_path):
    project = active(tmp_path, ["compose"], {"export_bundle": ["run"]})
    video = project / "source.mp4"
    video.write_bytes(b"fixture")
    request = {"video_path": str(video), "title": "Test"}
    with pytest.raises(PolicyDenied):
        execute_tool(project, "export_bundle", {**request, "export_dir": str(tmp_path / "outside")})
    folder = project / "exports" / "preview"
    request["export_dir"] = str(folder)
    result = execute_tool(project, "export_bundle", request)
    assert result.success, result.error
    assert (folder / "video/output.mp4").read_bytes() == b"fixture"
    with pytest.raises(PolicyDenied):
        execute_tool(project, "export_bundle", request)


def test_zero_input_tool_review_and_scoped_dispatch(tmp_path):
    project = active(tmp_path, ["compose"], {"threejs_asset_catalog": ["list"]})
    req = {"unit": "catalogs", "actor": "editor", "tool": "threejs_asset_catalog",
           "operation": "list", "inputs": {}}
    with pytest.raises(ValueError, match="outside"):
        start(project, {**req, "operation": "install"})
    packet = start(project, req)
    assert packet["output"]["catalogs"]
    review(project, packet)
    assert next_action(project)["units"]["catalogs"]["state"] == "accepted"


def test_empty_corrections_and_no_match_are_explicit():
    validate_skill("transcript_fix", {"corrections": {}, "transcript": "An unchanged line."})
    with pytest.raises(ValueError):
        validate_skill("transcript_fix", {"corrections": None, "transcript": "Unverified."})
    with pytest.raises(ValueError):
        validate_skill("rights_check", {"asset_id": "clip", "evidence": "file present", "decision": "maybe"})
    with pytest.raises(ValueError, match="positive duration"):
        validate_skill("shot_selection", {"slot_id": "a", "asset_id": "clip", "rationale": "same view",
                                          "in_seconds": 3, "out_seconds": 1})


def test_failed_tool_cannot_be_replaced_by_manual_result(tmp_path):
    project = active(tmp_path, ["compose"], {"audio_probe": ["run"]})
    with pytest.raises(ValueError):
        start(project, {"unit": "check", "actor": "maker", "tool": "audio_probe",
                        "inputs": {"input_path": str(project / "missing.mp4")}})
    assert summary(project, "compose")["check"]["state"] == "failed"
    with pytest.raises(ValueError):
        run(project, {"action": "submit", "unit": "check", "revision": 1,
                      "actor": "maker", "output": {"duration_seconds": 1}})
    assert run(project, {"action": "feedback", "unit": "check", "revision": 1})["error"]
