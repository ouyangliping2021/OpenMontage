"""Submit example drafts only up to the next review. Never invent inspection notes."""

import argparse
import json
from pathlib import Path

import yaml
from PIL import ImageColor

from examples.revideo.studies import STUDIES, backend_inputs
from lib.checkpoint import init_project, write_checkpoint
from lib.paths import PROJECTS_DIR
from lib.production_plan import load_plan
from lib.animation_render import run_stage
from lib.visual_workflow import advance, status


def reference_inputs(inputs):
    """Add a local reference step while keeping the study's original event and geometry."""
    template = Path(__file__).resolve().parents[1] / "production/reference.yaml"
    step = yaml.safe_load(template.read_text(encoding="utf-8"))["steps"][0]
    plan = inputs["plan"]
    plan["method"] = "code_with_assets"
    plan["steps"].insert(0, step)
    plan["steps"][-1]["inputs"] = step["outputs"].copy()


def apply_reference(project, inputs, source):
    """Tint only the landscape, preserving contrast at the action and contact points."""
    from lib.reference import analyze

    write_checkpoint(project.parent, project.name, "reference", "in_progress", {})
    cues = analyze(project, str(source), save=True)
    colors = [ImageColor.getrgb(c) for c in cues["palette"]]
    colors.sort(key=lambda rgb: 299 * rgb[0] + 587 * rgb[1] + 114 * rgb[2])
    for motion in inputs["direction"]["treatments"].values():
        materials = motion["style"]["materials"]
        for name, tint in [("haze", colors[-1]), ("mint", colors[len(colors) // 2]), ("jade", colors[0])]:
            base = ImageColor.getrgb(materials[name]["fill"])
            mixed = tuple(round(0.55 * a + 0.45 * b) for a, b in zip(base, tint))
            materials[name]["fill"] = "#{:02X}{:02X}{:02X}".format(*mixed)
        inputs["direction"]["palette"] = sorted(
            set(inputs["direction"]["palette"]) | {item["fill"] for item in materials.values()}
        )
    return cues


def prepare(name, project, reference=None, *, resume=False, runtime=None):
    if Path(project).name != project or project in {"", ".", ".."}:
        raise ValueError("Use a project ID")
    study = STUDIES[name]()
    inputs = backend_inputs(study, runtime or "revideo")
    folder = PROJECTS_DIR / project
    if resume:
        if reference:
            raise ValueError("Reference belongs to project initialization")
        plan = load_plan(folder)
        if runtime and runtime != plan.runtime:
            raise ValueError("Project already uses " + plan.runtime)
        current = status(folder, plan)
        if plan.version == "1.6":
            inputs["blocking"] = {name: {k: study.motion[k] for k in ("moves", "actions")}}
        if current["next"] not in {"sets", "layout", "blocking", "motion"}:
            raise ValueError(f"Finish the current review first: {current['next']}")
        if json.loads((folder / "artifacts/scene_plan.json").read_text())["scenes"][0]["id"] != name:
            raise ValueError("Study does not match project")
        return submit_drafts(folder, inputs, current)
    if folder.exists() or folder.is_symlink():
        raise ValueError("Choose a new project ID. Existing work has been preserved.")
    if reference:
        reference = Path(reference).resolve(strict=True)
        reference_inputs(inputs)
    target = init_project(project, title=name, production_plan=inputs.pop("plan"))
    evidence = {"reference": apply_reference(target, inputs, reference)} if reference else {}
    write_checkpoint(PROJECTS_DIR, project, "compose", "in_progress", {})
    return {**evidence, **submit_drafts(target, inputs, status(target, load_plan(target)))}


def submit_drafts(target, inputs, current):
    while current["next"] in inputs:
        phase = current["next"]
        current = advance(target, phase, inputs[phase])
    if current["next"] == "motion":
        result = advance(target, "motion", None)
        return dict(boards=result["boards"], **run_stage(target, "stills"))
    return current


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("study", choices=STUDIES)
    parser.add_argument("project")
    parser.add_argument("--runtime", choices=("revideo", "pixijs"))
    parser.add_argument("--reference", help="Use a local reference video for landscape colors")
    parser.add_argument("--resume", action="store_true", help="Continue after submitting real review notes")
    args = parser.parse_args()
    print(
        json.dumps(
            prepare(args.study, args.project, args.reference, resume=args.resume, runtime=args.runtime),
            indent=2,
            ensure_ascii=False,
        )
    )
