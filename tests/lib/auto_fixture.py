"""Small Auto plan for persistence tests, with an explicit approval gate."""
from pathlib import Path
import yaml


def auto_plan():
    data = yaml.safe_load((Path(__file__).resolve().parents[2] / "examples/production/trim.yaml").read_text())
    data["research"] = "local_only"
    data["steps"].insert(0, dict(name="research", goal="Verify the source", skills=["research"], gate=True))
    return data


def gated_plan(*names):
    data = auto_plan()
    data["steps"][:1] = [
        dict(name=name, goal=f"Verify {name}", skills=["data"], outputs=[name], gate=True)
        for name in names
    ]
    return data
