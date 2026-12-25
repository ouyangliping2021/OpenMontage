"""Reference-only analysis and bounded handoff to the Auto director."""
from pathlib import Path
from uuid import uuid4

from lib.artwork import _local
from lib.checkpoint import get_next_stage, read_checkpoint, write_checkpoint
from lib.production_plan import load_plan
from schemas.artifacts import validate_artifact

BRIEF = "video_analysis_brief"


def analyze(project: Path, source: str, *, depth="standard", save=False):
    """Run the registered tool under the current plan, preserving prior attempts."""
    from lib.production import execute_tool

    plan = load_plan(project)
    stage = get_next_stage(project.parent, project.name)
    step = next((s for s in plan.steps if s.name == stage), None)
    if not step or "reference" not in step.skills or BRIEF not in step.outputs:
        raise ValueError("Start a reference step that produces video_analysis_brief")
    if save and (step.outputs != [BRIEF] or next(
            s for s in plan.manifest()["stages"] if s["name"] == stage)["review"] != "local"):
        raise ValueError("Submit all declared outputs and independent review through the normal handoff")
    if not source.startswith(("http://", "https://", "www.")):
        path = Path(source).expanduser().resolve()
        if not path.is_file():
            raise ValueError("Reference file does not exist")
        source = str(path)
    folder = _local(project, f"artifacts/references/{uuid4().hex}")
    result = execute_tool(project, "video_analyzer", dict(
        source=source, analysis_depth=depth, output_dir=str(folder), max_keyframes=20,
    ))
    if not result.success:
        raise ValueError(result.error or "Reference analysis failed")
    brief = result.data
    validate_artifact(BRIEF, brief)
    if (brief["source"]["duration_seconds"] <= 0 or not brief["structure_analysis"]["scenes"]
            or not brief.get("keyframes") or not brief["style_profile"]["color_palette"]["primary_colors"]):
        raise ValueError("No usable reference shots. Check access, FFmpeg and source format, or supply a local copy.")
    if save:
        write_checkpoint(project.parent, project.name, stage,
                         "awaiting_human" if step.gate else "completed", {BRIEF: brief})
    return {"file": str(folder / f"{BRIEF}.json"), "analysis": brief["_analysis_meta"], **summary(brief)}


def summary(brief):
    """Only measured cues go in the task. The source clip stays out of the render."""
    structure = brief["structure_analysis"]
    return {
        "duration_seconds": brief["source"]["duration_seconds"],
        "pacing": structure["pacing_profile"],
        "total_scenes": structure["total_scenes"],
        "shots": [{key: shot[key] for key in ("start_time", "end_time", "motion_type") if key in shot}
                  for shot in structure["scenes"][:20]],
        "palette": brief.get("style_profile", {}).get("color_palette", {}).get("primary_colors", [])[:8],
        "guidance": "Inspect timed frames. State what to retain and change. Design original subjects and actions.",
    }


def handoff(project, plan, step):
    if BRIEF not in step.inputs:
        return {}
    owner = next(s.name for s in plan.steps if BRIEF in s.outputs)
    checkpoint = read_checkpoint(project.parent, project.name, owner)
    if not checkpoint or checkpoint["status"] != "completed":
        raise ValueError("Reference analysis must be approved first")
    return {"reference": {"checkpoint": f"checkpoint_{owner}.json", **summary(checkpoint["artifacts"][BRIEF])}}
