"""Contract tests for Backlot Phase 0: gate enforcement, checkpoint history,
project markers, and tool-event instrumentation."""

import json

import pytest
from tests.lib.auto_fixture import auto_plan

from lib.checkpoint import PROJECT_MARKER_FILENAME, init_project
from lib.events import emit_event, infer_project_dir, read_events


class TestInitProject:
    def test_creates_layout_and_marker(self, tmp_path):
        pdir = init_project(
            "my-film", title="My Film", production_plan=auto_plan(),
            pipeline_dir=tmp_path, style_playbook="clean-professional",
        )
        assert (pdir / "artifacts").is_dir()
        assert (pdir / "assets" / "images").is_dir()
        assert (pdir / "renders").is_dir()
        marker = json.loads((pdir / PROJECT_MARKER_FILENAME).read_text())
        assert marker["project_id"] == "my-film"
        assert marker["pipeline_type"] == "auto"
        assert marker["style_playbook"] == "clean-professional"
        assert "created_at" in marker

    def test_idempotent_preserves_created_at(self, tmp_path):
        pdir = init_project("p", title="P", production_plan=auto_plan(), pipeline_dir=tmp_path)
        created = json.loads((pdir / PROJECT_MARKER_FILENAME).read_text())["created_at"]
        init_project("p", title="P2", production_plan=auto_plan(), pipeline_dir=tmp_path)
        marker = json.loads((pdir / PROJECT_MARKER_FILENAME).read_text())
        assert marker["created_at"] == created
        assert marker["title"] == "P2"

    def test_series_is_optional_and_preserved(self, tmp_path):
        pdir = init_project("p", title="P", production_plan=auto_plan(), pipeline_dir=tmp_path)
        assert "series" not in json.loads((pdir / PROJECT_MARKER_FILENAME).read_text())
        init_project("p", title="P", production_plan=auto_plan(), pipeline_dir=tmp_path, series="my-show")
        init_project("p", title="P", production_plan=auto_plan(), pipeline_dir=tmp_path)
        marker = json.loads((pdir / PROJECT_MARKER_FILENAME).read_text())
        assert marker["series"] == "my-show"


class TestEvents:
    def test_emit_and_read_roundtrip(self, tmp_path):
        emit_event(tmp_path, {"tool": "t1", "event": "start", "scene_id": "sc1"})
        emit_event(tmp_path, {"tool": "t1", "event": "finish", "duration_s": 1.2})
        events = read_events(tmp_path)
        assert len(events) == 2
        assert events[0]["event"] == "start"
        assert events[1]["duration_s"] == 1.2
        assert all("ts" in e for e in events)

    def test_read_tolerates_garbage_lines(self, tmp_path):
        (tmp_path / "events.jsonl").write_text('{"ok": 1}\nnot json\n{"ok": 2}\n')
        events = read_events(tmp_path)
        assert [e["ok"] for e in events] == [1, 2]

    def test_infer_project_dir_from_output_path(self):
        from lib.events import PROJECTS_DIR
        target = PROJECTS_DIR / "some-proj" / "assets" / "images" / "x.png"
        assert infer_project_dir({"output_path": str(target)}) == PROJECTS_DIR / "some-proj"
        assert infer_project_dir({"output_path": "C:/elsewhere/x.png"}) is None
        assert infer_project_dir("not-a-dict") is None


class TestBaseToolInstrumentation:
    def test_execute_emits_events(self, tmp_path, monkeypatch):
        import lib.events as events_mod
        monkeypatch.setattr(events_mod, "PROJECTS_DIR", tmp_path)

        from tools.base_tool import BaseTool, ToolResult

        class FakeTool(BaseTool):
            name = "fake_tool"

            def execute(self, inputs):
                return ToolResult(success=True, cost_usd=0.05)

        project = tmp_path / "proj-x"
        project.mkdir()
        out = project / "assets" / "clip.mp4"
        FakeTool().execute({"output_path": str(out), "scene_id": "sc3"})

        events = read_events(project)
        assert [e["event"] for e in events] == ["start", "finish"]
        assert events[0]["scene_id"] == "sc3"
        assert events[1]["success"] is True
        assert events[1]["cost_usd"] == 0.05

    def test_execute_emits_error_event_and_reraises(self, tmp_path, monkeypatch):
        import lib.events as events_mod
        monkeypatch.setattr(events_mod, "PROJECTS_DIR", tmp_path)

        from tools.base_tool import BaseTool

        class BoomTool(BaseTool):
            name = "boom_tool"

            def execute(self, inputs):
                raise RuntimeError("kaput")

        project = tmp_path / "proj-y"
        project.mkdir()
        with pytest.raises(RuntimeError, match="kaput"):
            BoomTool().execute({"output_path": str(project / "a.png")})
        events = read_events(project)
        assert [e["event"] for e in events] == ["start", "error"]
        assert "kaput" in events[1]["error"]

    def test_unattributable_call_emits_nothing_and_works(self, tmp_path):
        from tools.base_tool import BaseTool, ToolResult

        class PlainTool(BaseTool):
            name = "plain_tool"

            def execute(self, inputs):
                return ToolResult(success=True)

        result = PlainTool().execute({"text": "hello"})
        assert result.success is True
