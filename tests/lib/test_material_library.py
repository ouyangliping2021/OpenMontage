import json
from pathlib import Path
import shutil
import subprocess

from PIL import Image
import pytest
import yaml

from backlot.state import load_board_state
from lib.checkpoint import CheckpointValidationError, init_project, write_checkpoint
from lib.material_inventory import (
    check_media_inputs, describe, index_materials, inspection_packet, inventory, material_summary,
    set_role, transcribe, validate_findings, verify_materials,
)
from lib.production import next_action
from lib.production_plan import load_plan


def project_with_inputs(tmp_path):
    path = Path(__file__).resolve().parents[2] / "examples/production/local.yaml"
    plan = yaml.safe_load(path.read_text(encoding="utf-8"))
    sources = tmp_path / "mixed"
    sources.mkdir()
    plan["materials"] = [str(sources)]
    plan["steps"][0]["critical"] = False
    project = init_project("test", title="Local", production_plan=plan, pipeline_dir=tmp_path)
    return project, sources


def test_dedup_role_priority_and_corruption_isolation(tmp_path):
    project, sources = project_with_inputs(tmp_path)
    (sources / "a-bad.pdf").write_bytes(b"not a pdf")
    (sources / "bad.png").write_bytes(b"not an image")
    (sources / "skipped.zzz").write_text("unsupported")
    (sources / "sales.txt").write_text("内部参考，禁止上屏\nPRIVATE-SENTENCE")
    (sources / "facts.md").write_text("产品说明书")
    (sources / ".private").write_text("not indexed")
    (sources / "link.md").symlink_to(sources / "facts.md")
    (sources / "nested").mkdir()
    Image.new("RGB", (300, 100), "blue").save(sources / "logo.png")
    shutil.copyfile(sources / "logo.png", sources / "nested/duplicate.png")
    Image.new("RGB", (250, 150), "red").save(sources / "参考.png")
    rows = index_materials(project)
    assert len(rows) == 7
    summary = material_summary(project)
    assert summary["duplicates"] == 1
    assert summary["roles"] == {"invalid": 3, "evidence": 1, "pending": 1, "brand": 1, "reference": 1}
    board = json.dumps(load_board_state(project))
    assert "PRIVATE-SENTENCE" not in board and str(sources) not in board
    mark = next(e for e in rows if e["role"] == "brand")
    assert mark["features"]["color"] == "#0000ff"
    assert Path(inspection_packet(project, mark["id"])["preview"]).is_file()
    assert next_action(project)["materials"]["gaps"]
    with pytest.raises(CheckpointValidationError):
        verify_materials(project, load_plan(project))
    with pytest.raises(PermissionError):
        check_media_inputs(project, "video_compose", {"segments": [{"image_path": mark["aliases"][0]}]})
    check_media_inputs(project, "frame_sampler", {"input_path": mark["path"]})
    set_role(project, mark["id"], "brand", confirmed=True, version=0)
    check_media_inputs(project, "video_compose", {"image_path": mark["path"]})
    verify_materials(project, load_plan(project))
    assert index_materials(project)
    with pytest.raises(CheckpointValidationError):
        set_role(project, mark["id"], "footage", confirmed=True, version=0)
    describe(project, mark["id"], "Verified wordmark", suggestion="footage")
    assert inspection_packet(project, mark["id"])["role"] == "brand"
    assert inspection_packet(project, mark["id"])["description"] == "Verified wordmark"
    Image.new("RGB", (300, 100), "yellow").save(sources / "logo.png")
    with pytest.raises(CheckpointValidationError):
        verify_materials(project, load_plan(project))
    fresh = index_materials(project)
    assert not next(item for item in fresh if Path(item["path"]).name == "logo.png")["confirmed"]


def test_decision_reopens_only_affected_work_and_disallows_citation(tmp_path):
    project, sources = project_with_inputs(tmp_path)
    (sources / "manual.md").write_text("Step one")
    doc, = index_materials(project)
    work = {"evidence_notes": {"findings": [{"source": doc["id"], "claim": "Step one", "locator": "line 1"}]}}
    write_checkpoint(tmp_path, "test", "research", "completed", work)
    assert next_action(project)["stage"] == "compose"
    set_role(project, doc["id"], "reference", confirmed=True, version=0)
    assert next_action(project)["stage"] == "research"
    with pytest.raises(CheckpointValidationError):
        validate_findings(project, work["evidence_notes"])
    set_role(project, doc["id"], "excluded", confirmed=True, version=1)
    with pytest.raises(ValueError):
        inspection_packet(project, doc["id"])
    assert (sources / "manual.md").read_text() == "Step one"


@pytest.mark.skipif(not shutil.which("ffmpeg") or not shutil.which("ffprobe"), reason="Requires FFmpeg")
def test_video_samples_audio_waveform_and_optional_transcript(tmp_path, monkeypatch):
    project, sources = project_with_inputs(tmp_path)
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "sine=frequency=440:duration=1",
                    str(sources / "music.wav")], check=True)
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=red:s=160x90:d=1",
                    "-f", "lavfi", "-i", "color=blue:s=160x90:d=1", "-filter_complex", "concat=n=2:v=1:a=0",
                    str(sources / "访谈.mp4")], check=True)
    audio, video = index_materials(project)
    assert audio["role"] == "audio" and audio["features"]["peak"] > .01
    assert video["role"] == "footage" and len(video["features"]["samples"]) >= 4
    assert video["features"]["possible_scene_changes"]
    with pytest.raises(ValueError, match="installed"):
        transcribe(project, audio["id"], tmp_path / "not-a-model")
    calls = []
    def mock_transcribe(path, model):
        calls.append(path)
        return [{"locator": "0.00-0.80s", "text": "sample speech"}]
    monkeypatch.setattr("lib.material_inventory.transcribe_local", mock_transcribe)
    for _ in range(2):
        assert transcribe(project, audio["id"], tmp_path) == 1
    assert len(calls) == 1
    assert inspection_packet(project, audio["id"])["parts"][0]["locator"] == "0.00-0.80s"
    assert "sample speech" not in json.dumps(load_board_state(project))


def test_prescan_and_auto_plan(tmp_path):
    folder = tmp_path / "source"
    folder.mkdir()
    (folder / "guide.md").write_text("Guide")
    project = tmp_path / "fixed"
    rows = index_materials(project, [folder])
    init_project("fixed", title="Auto", production_plan=yaml.safe_load(
        (Path(__file__).resolve().parents[2] / "examples/production/trim.yaml").read_text()), pipeline_dir=tmp_path)
    assert inventory(project) == rows
    assert next_action(project)["materials"]["unique"] == 1
    assert set_role(project, rows[0]["id"], "evidence", confirmed=True, version=0)["confirmed"]


def test_material_choices_bound_to_the_current_review(tmp_path):
    from lib.independent_review import StageReview
    from tests.lib.test_independent_review import TESTS, capabilities

    folder = tmp_path / "inbox"
    folder.mkdir()
    Image.new("RGB", (640, 480), "teal").save(folder / "product.png")
    plan = yaml.safe_load((Path(__file__).resolve().parents[2] / "examples/production/trim.yaml").read_text())
    plan.update(materials=[str(folder)], material_needs=["footage"], final_review=True)
    project = init_project("film", title="Film", pipeline_dir=tmp_path, production_plan=plan)
    item, = index_materials(project)
    assert next_action(project)["action"] == "review_materials"
    set_role(project, item["id"], "footage", confirmed=True, version=0)
    assert next_action(project)["action"] == "start"
    review = StageReview(project, "compose")
    review.freeze(review.criteria_packet(), TESTS, host=capabilities(), coordinator="producer")
    set_role(project, item["id"], "reference", confirmed=True, version=1)
    with pytest.raises(CheckpointValidationError, match="material decisions changed"):
        review.submit(None, {})
    assert next_action(project)["action"] == "review_materials"
