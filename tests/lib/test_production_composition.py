"""A direct edit needs no proposal. An approved creative contract still binds."""
from pathlib import Path
import shutil
import subprocess

import pytest
import yaml

from lib.checkpoint import init_project, write_checkpoint
from lib.production import execute_tool, next_action
from lib.production_plan import Plan
from lib.production_policy import PolicyDenied, check_tool, preflight_plan
from tools.video.video_compose import VideoCompose


def edit_plan(**changes):
    path = Path(__file__).resolve().parents[2] / "examples/production/direct.yaml"
    plan = yaml.safe_load(path.read_text(encoding="utf-8"))
    plan["steps"][0]["tools"] = ["video_compose"]
    plan.update(changes)
    return Plan.model_validate(plan)


@pytest.mark.parametrize("mode", ["auto", "direct"])
@pytest.mark.skipif(not shutil.which("ffmpeg") or not shutil.which("ffprobe"), reason="Requires FFmpeg")
def test_local_edit_and_encode_without_proposal(tmp_path, mode):
    plan = edit_plan(mode=mode, duration_seconds=1, require_audio=False,
                     permissions={"allow_code_animation": False})
    project = init_project("preview", title="Preview", production_plan=plan, pipeline_dir=tmp_path)
    write_checkpoint(tmp_path, project.name, "compose", "in_progress", {})
    source = tmp_path / "source.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=160x90:rate=10",
                    "-t", "1", "-c:v", "libx264", str(source)], check=True)
    timeline = {"cuts": [{"source": str(source), "in_seconds": 0, "out_seconds": 1}]}
    rendered = project / "renders" / "edit.mp4"
    result = execute_tool(project, "video_compose", {
        "operation": "render", "edit_decisions": timeline, "output_path": str(rendered),
    })
    assert result.success, result.error
    assert result.data["final_review_status"] != "fail"
    assert set(timeline) == {"cuts"}
    encoded = rendered.with_name("preview.mp4")
    result = execute_tool(project, "video_compose", {
        "operation": "encode", "input_path": str(rendered), "output_path": str(encoded),
    })
    assert result.success, result.error
    duration = subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                                        "-of", "csv=p=0", str(encoded)], text=True)
    assert float(duration) == pytest.approx(1, abs=0.1)
    assert not (project / "checkpoint_proposal.json").exists()
    assert next_action(project)["action"] == "resume"  # A render is not independent acceptance.
    assert next_action(project)["mode"] == mode
    assert next_action(project)["core_strength"] == plan.core_strength


@pytest.mark.parametrize("operation", ["encode", "overlay", "burn_subtitles"])
def test_file_operations_do_not_choose_a_composition_engine(operation):
    tool = VideoCompose()
    check_tool(edit_plan(runtime="remotion"), tool, {"operation": operation})
    plan = edit_plan(runtime=None, permissions={"allow_code_animation": False})
    preflight_plan(plan)
    check_tool(plan, tool, {"operation": operation})
    with pytest.raises(PolicyDenied):
        check_tool(plan, tool, {"operation": "remotion_render", "render_runtime": "ffmpeg"})


@pytest.mark.parametrize(("locked", "operation", "claimed"), [
    ("ffmpeg", "render", "remotion"),
    ("ffmpeg", "remotion_render", "ffmpeg"),
    ("remotion", "compose", "remotion"),
    ("ffmpeg", "compose", "hyperframes"),
    (None, "render", "hyperframes"),
])
def test_actual_operation_and_declared_runtime_must_agree(locked, operation, claimed):
    with pytest.raises(PolicyDenied):
        check_tool(edit_plan(runtime=locked), VideoCompose(),
                   {"operation": operation, "edit_decisions": {"render_runtime": claimed}})


def test_motion_and_template_checks_still_block():
    tool = VideoCompose()
    stills = [{"source": "still.png", "type": "image"}]
    promise = {"promise_type": "motion_led", "motion_required": True}
    blocked = tool._pre_compose_validation({"render_runtime": "ffmpeg", "delivery_promise": promise}, stills)
    assert "Delivery promise violation" in blocked.error
    blocked = tool._pre_compose_validation({"render_runtime": "remotion"}, stills)
    assert "renderer_family" in blocked.error and "proposal" not in blocked.error
    blocked = tool._render({
        "edit_decisions": {"render_runtime": "ffmpeg", "cuts": stills},
        "proposal_packet": {"production_plan": {"renderer_family": "cinematic-trailer"}},
    })
    assert "cinematic-trailer" in blocked.error


def test_unavailable_remotion_cannot_silently_change_the_approved_look(tmp_path, monkeypatch):
    tool = VideoCompose()
    monkeypatch.setattr(tool, "_remotion_available", lambda: False)
    monkeypatch.setattr(tool, "_compose", lambda *_: pytest.fail("silent FFmpeg fallback"))
    result = tool._render({
        "output_path": str(tmp_path / "never.mp4"),
        "edit_decisions": {"render_runtime": "remotion", "renderer_family": "animation-first",
                           "cuts": [{"source": "clip.mp4"}]},
        "asset_manifest": {"assets": []},
    })
    assert not result.success and "Remotion runtime is unavailable" in result.error


@pytest.mark.parametrize("effects", [
    {"require_remotion": True},
    {"overlays": [{"type": "stat_card", "stat": "92%"}]},
    {"caption_props": {"fontSize": 72}},
])
def test_required_caption_effects_are_not_dropped(tmp_path, monkeypatch, effects):
    from tools.video.remotion_caption_burn import RemotionCaptionBurn

    tool = RemotionCaptionBurn()
    monkeypatch.setattr(tool, "_remotion_available", lambda: False)
    monkeypatch.setattr(tool, "_render_ffmpeg", lambda *a, **kw: pytest.fail("dropped an effect"))
    source = tmp_path / "captions.mp4"
    source.touch()
    result = tool.execute({
        "input_path": str(source), "output_path": str(tmp_path / "out.mp4"),
        "segments": [{"text": "Example", "start": 0, "end": 1}],
        **effects,
    })
    assert not result.success and "Remotion is required" in result.error


def test_project_rejects_implicit_caption_downgrade(tmp_path, monkeypatch):
    from tools.video.remotion_caption_burn import RemotionCaptionBurn

    data = edit_plan(runtime="remotion").model_dump()
    data["steps"][0]["tools"] = ["remotion_caption_burn"]
    project = init_project("caption", title="Caption", production_plan=data, pipeline_dir=tmp_path)
    write_checkpoint(tmp_path, project.name, "compose", "in_progress", {})
    source = tmp_path / "source.mp4"
    source.touch()
    monkeypatch.setattr(RemotionCaptionBurn, "_remotion_available", lambda self: False)
    args = {"input_path": str(source), "output_path": str(project / "renders" / "out.mp4"),
            "segments": [{"text": "Example", "start": 0, "end": 1}]}
    result = execute_tool(project, "remotion_caption_burn", args)
    assert not result.success and "Remotion is required" in result.error
    with pytest.raises(PolicyDenied):
        execute_tool(project, "remotion_caption_burn", {**args, "force_ffmpeg": True})


def test_approved_motion_is_checked_against_resolved_sources(tmp_path, monkeypatch):
    tool = VideoCompose()
    timeline = {"render_runtime": "ffmpeg", "cuts": [{"source": "hero"}]}
    promise = {"promise_type": "motion_led", "motion_required": True}
    asset = {"id": "hero", "path": "frame.png"}
    inputs = {
        "edit_decisions": timeline, "asset_manifest": {"assets": [asset]},
        "proposal_packet": {"production_plan": {"delivery_promise": promise}},
        "output_path": str(tmp_path / "test.mp4"),
    }
    assert "Delivery promise violation" in tool._render(inputs).error
    asset["path"] = "action.mp4"
    monkeypatch.setattr(tool, "_render_via_ffmpeg", lambda **kw: kw["edit_decisions"])
    checked = tool._render(inputs)
    assert checked["metadata"]["delivery_promise"] == promise
    assert checked["cuts"][0]["source"] == "action.mp4"
    assert "metadata" not in timeline and timeline["cuts"][0]["source"] == "hero"
