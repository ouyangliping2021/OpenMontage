"""Start a fresh silent study and stop for review of its actual beat artwork."""

import argparse
import json
from pathlib import Path

from examples.revideo.studies import apple, lever, water
from lib.checkpoint import init_project, write_checkpoint
from lib.paths import PROJECTS_DIR
from lib.revideo_render import run_stage
from lib.visual_workflow import advance


def prepare(name, project):
    if Path(project).name != project or project in {"", ".", ".."}:
        raise ValueError("Use a project ID")
    inputs = {"lever": lever, "apple": apple, "water": water}[name]().inputs()
    folder = PROJECTS_DIR / project
    if folder.exists() or folder.is_symlink():
        raise ValueError("Choose a new project ID. Existing work has been preserved.")
    target = init_project(project, title=name, production_plan=inputs.pop("plan"))
    write_checkpoint(PROJECTS_DIR, project, "compose", "in_progress", {})
    for phase, data in inputs.items():
        result = advance(target, phase, data)
    return dict(boards=result["boards"], **run_stage(target, "stills"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("study", choices=["lever", "apple", "water"])
    parser.add_argument("project")
    args = parser.parse_args()
    print(json.dumps(prepare(args.study, args.project), indent=2, ensure_ascii=False))
