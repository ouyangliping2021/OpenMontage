"""Exercise the Auto reference step with real decoded frames and local HTTP."""

from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import threading

import pytest
import yaml

from lib.checkpoint import init_project, write_checkpoint
from lib.production import next_action
from lib.production_policy import PolicyDenied
from lib.reference import analyze


EXAMPLES = Path(__file__).resolve().parents[2] / "examples"
CLIP = EXAMPLES / "revideo/apple.mp4"


def start(tmp_path, *, online=False, gate=False, critical=False):
    data = yaml.safe_load((EXAMPLES / "production/reference.yaml").read_text(encoding="utf-8"))
    data["permissions"]["allow_network"] = online
    data["steps"][0].update(gate=gate, critical=critical)
    project = init_project("film", title="Study", production_plan=data, pipeline_dir=tmp_path)
    write_checkpoint(tmp_path, project.name, "reference", "in_progress", {})
    return project


def test_reference_gate_and_resume(tmp_path):
    project = start(tmp_path, gate=True)
    result = analyze(project, str(CLIP), save=True)
    brief = json.loads(Path(result["file"]).read_text(encoding="utf-8"))
    assert result["total_scenes"] == 1 and result["pacing"]["cuts_per_minute"] == 0
    assert result["palette"] and all(Path(k["path"]).is_file() for k in brief["keyframes"])
    assert next_action(project)["action"] == "wait_for_user"
    write_checkpoint(tmp_path, project.name, "reference", "completed",
                     {"video_analysis_brief": brief}, human_approved=True)
    info = next_action(project)
    assert info["stage"] == "compose" and info["reference"]["duration_seconds"] == 6
    assert info["director"]["reference"] == info["reference"]
    assert str(CLIP) not in json.dumps(info["director"])


def test_no_implicit_authority(tmp_path):
    project = start(tmp_path)
    with pytest.raises(PolicyDenied, match="online"):
        analyze(project, "https://example.com/video.mp4", save=True)
    with pytest.raises(ValueError, match="does not exist"):
        analyze(project, str(tmp_path / "absent.mp4"), save=True)
    assert next_action(project)["stage"] == "reference"
    with pytest.raises(ValueError, match="independent review"):
        analyze(start(tmp_path / "critical", critical=True), str(CLIP), save=True)


def test_url_reference_via_loopback(tmp_path):
    pytest.importorskip("yt_dlp")
    project = start(tmp_path, online=True)
    handler = partial(SimpleHTTPRequestHandler, directory=str(CLIP.parent))
    with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            cues = analyze(project, f"http://127.0.0.1:{server.server_port}/{CLIP.name}", save=True)
        finally:
            server.shutdown()
            thread.join()
    assert cues["duration_seconds"] == 6 and cues["palette"]
    assert next_action(project)["director"]["reference"]["shots"] == cues["shots"]
