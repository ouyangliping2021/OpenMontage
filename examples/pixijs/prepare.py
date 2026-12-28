"""Render an editable Direct scene. Watch the clip before submitting a review."""

import argparse
import json
from pathlib import Path

import yaml
from PIL import ImageColor

from examples.pixijs.studies import STUDIES, backend_inputs
from lib.checkpoint import init_project, write_checkpoint
from lib.direct import run
from lib.paths import PROJECTS_DIR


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


def prepare(name, project, reference=None, *, resume=False, runtime=None, renderer=None):
    if Path(project).name != project or project in {"", ".", ".."}:
        raise ValueError("Use a project ID")
    study = STUDIES[name]()
    inputs = backend_inputs(study, runtime or "pixijs")
    folder = PROJECTS_DIR / project
    if resume:
        if reference or renderer:
            raise ValueError("Reference and renderer belong to project initialization")
        return run(folder, "render", scene_id=name)
    if folder.exists() or folder.is_symlink():
        raise ValueError("Choose a new project ID. Existing work has been preserved.")
    if reference:
        reference = Path(reference).resolve(strict=True)
        reference_inputs(inputs)
    target = init_project(project, title=name, production_plan=inputs.pop("plan"))
    evidence = {"reference": apply_reference(target, inputs, reference)} if reference else {}
    shot = inputs["scenes"]["scenes"][0]
    film = dict(
        direction=inputs["direction"]["shape_language"],
        scenes=[
            dict(
                id=name,
                duration=shot["end_seconds"],
                script=shot["description"],
                shot=shot["shot_intent"],
                renderer=renderer or "pixijs",
            )
        ],
    )
    run(target, "plan", film)
    return {**evidence, **run(target, "design", inputs)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("study", choices=STUDIES)
    parser.add_argument("project")
    parser.add_argument("--runtime", choices=("pixijs",))
    parser.add_argument("--renderer", choices=("pixijs", "threejs", "auto"))
    parser.add_argument("--reference", help="Use a local reference video for landscape colors")
    parser.add_argument("--resume", action="store_true", help="Reuse or rerender the stored scene design")
    args = parser.parse_args()
    print(
        json.dumps(
            prepare(
                args.study,
                args.project,
                args.reference,
                resume=args.resume,
                runtime=args.runtime,
                renderer=args.renderer,
            ),
            indent=2,
            ensure_ascii=False,
        )
    )
