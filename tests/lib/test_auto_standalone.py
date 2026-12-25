"""The Auto checkout must work without named workflows or migration of foreign projects."""

import json
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

from lib import production
from lib.checkpoint import init_project, write_checkpoint
from lib.production_plan import Plan
from lib.techniques import index
from tests.lib.auto_fixture import auto_plan


ROOT = Path(__file__).resolve().parents[2]


def test_standalone_inventory():
    for path in ("pipeline_defs/*.yaml", "skills/pipelines/*/*.md", "lib/pipeline_loader.py", "schemas/pipelines/*.json"):
        assert not any(ROOT.glob(path))
    assert Plan.model_json_schema()["properties"]["mode"]["const"] == "auto"
    assert len(index()) >= 140
    for path in (ROOT / "examples/production").glob("*.yaml"):
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
        if "steps" in raw:
            assert Plan.model_validate(raw).mode == "auto"


@pytest.mark.parametrize("mode", ["direct", "cinematic", "unknown"])
def test_no_foreign_project_writes(tmp_path, monkeypatch, mode):
    monkeypatch.setattr(production, "PROJECTS_DIR", tmp_path)
    with pytest.raises(ValueError):
        init_project("other", title="foreign", pipeline_dir=tmp_path, pipeline_type=mode)
    project = tmp_path / "other"
    assert not project.exists()
    project.mkdir()
    marker = project / "project.json"
    original = json.dumps({"project_id": "other", "pipeline_type": mode})
    marker.write_text(original)
    with pytest.raises(ValueError):
        init_project("other", title="Auto", pipeline_dir=tmp_path, production_plan=auto_plan())
    with pytest.raises(ValueError):
        write_checkpoint(tmp_path, "other", "research", "in_progress", {})
    with pytest.raises(ValueError):
        production.run(SimpleNamespace(project="other", command="scan", roots=[str(tmp_path)]))
    assert list(project.iterdir()) == [marker]
    assert marker.read_text() == original
