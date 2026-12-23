"""Production entry for the inspected orchard study."""
import argparse
import json
from pathlib import Path

from lib.visual_workflow import pose_at
from render import render


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--preview", action="store_true")
    args = parser.parse_args()
    timeline = Path(__file__).resolve().parents[1] / "artifacts/visual/timeline.json"
    scene = json.loads(timeline.read_text(encoding="utf-8"))["lever"]
    render(args.output, preview=args.preview, sample=lambda t: pose_at(scene, t))
