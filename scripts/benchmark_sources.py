"""Reproduce shared media and document workloads on any of the four commits."""
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

import yaml

sys.path.insert(0, str(Path.cwd()))
from lib import material_inventory as media, units
from lib.checkpoint import init_project, write_checkpoint
from lib.production import next_action
from lib.execution_limits import reserve, settle
from benchmark_core import measure


def run(root):
    data = yaml.safe_load(Path("examples/production/auto.yaml").read_text())
    folder = root / "docs"
    folder.mkdir()
    for i in range(100):
        (folder / f'{i}.txt').write_text(f"tide data {i}")
    plan = {**data, "materials": [str(folder)], "research": "local_only", "limits": {"max_tokens": 5}}
    project = init_project("film", title="tides", pipeline_dir=root, production_plan=plan)
    items = media.index_materials(project)
    out = {"count": len(items), "scan": measure(lambda: media.index_materials(project), 5)}
    notes = {"findings": [
        {"source": item["id"], "locator": media.excerpt(project, item["id"])["parts"][0]["locator"],
         "claim": "tides"} for item in items
    ]}
    out["findings"] = measure(lambda: media.validate_findings(project, notes), 7)
    src = root / "shared"
    src.write_bytes(b"x" * 4194304)
    hashes = units._hashes([src])
    rows = {f"caption{i}": {"hashes": hashes, "state": "accepted", "parents": {}} for i in range(20)}
    out["shared"] = measure(lambda: units._states(rows), 7)
    with patch.object(Path, "open", autospec=True, side_effect=Path.open) as op:
        assert units._states(rows) == dict.fromkeys(rows, "accepted")
        out["media_reads"] = sum(c.args[0] == src for c in op.call_args_list)
        media.validate_findings(project, notes)
        out["index_reads"] = sum(c.args[0].name == "materials.json" for c in op.call_args_list)
    write_checkpoint(root, "film", "balances", "in_progress", {})
    key = reserve(project, "balances", tokens=5)
    settle(project, key, tokens=6)
    out["overrun"] = next_action(project)["action"]
    return out


if __name__ == "__main__":
    with TemporaryDirectory() as d:
        print(json.dumps(run(Path(d)), indent=2))
