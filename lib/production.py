"""Small, model-free commands for a host agent. Run python -m lib.production --help."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
import subprocess

import yaml

from lib.checkpoint import get_next_stage, init_project, read_checkpoint, write_checkpoint
from lib.execution_limits import ProductionPaused, status, usage_report
from lib.export_probe import probe_output
from lib.material_inventory import (
    describe, excerpt, index_materials, inspection_packet, inventory, material_summary, set_role, transcribe,
)
from lib.paths import PROJECTS_DIR
from lib.production_plan import Plan, catalog, load_plan, step_for
from lib.production_policy import preflight_plan, project_scope
from lib.techniques import available, choices


def next_action(project: Path) -> dict:
    """Bounded handoff for the coordinator. Never send the whole project to a child."""
    marker = json.loads((project / "project.json").read_text(encoding="utf-8"))
    pipeline = marker["pipeline_type"]
    try:
        stage = get_next_stage(project.parent, project.name)
    except ProductionPaused as exc:
        return {"action": "paused", "reason": str(exc),
                "next": "Check usage and review evidence. Resolve the stop with the user before retrying."}
    if not stage:
        from lib.revisions import finished_status
        return finished_status(project)
    cp = read_checkpoint(project.parent, project.name, stage) or {}
    spec = step_for(project, pipeline, stage)
    action = {"awaiting_human": "wait_for_user", "in_progress": "resume",
              "failed": "revise"}.get(cp.get("status"), "start")
    result = {"action": action, "stage": stage, "goal": spec.get("acceptance_challenge"),
              "skills": spec.get("skills", [spec["skill"]]), "tools": spec.get("tools_available", []),
              "inputs": spec.get("required_artifacts_in", []), "outputs": spec["produces"],
              "gate": spec.get("human_approval_default", False),
              "review": spec.get("review", "full"), "blind": spec.get("blind", stage == "compose")}
    from lib.units import summary
    units = summary(project, stage)
    if units:
        result["units"] = units
    if techniques := choices(spec):
        result["techniques"] = techniques
    for key in ("craft", "operations", "artwork"):
        if spec.get(key):
            result[key] = spec[key]
    result["usage"] = status(project, stage)
    plan = load_plan(project)
    result.update(mode=plan.mode, level=plan.level)
    from lib.reference import handoff
    result.update(handoff(project, plan, next(s for s in plan.steps if s.name == stage)))
    if plan.visual_process and stage in {plan.visual_stage, "compose"}:
        from lib.visual_workflow import status as visual_status
        result["visual"] = visual_status(project, plan)
        if result["visual"].get("workflow") == "director":
            from lib.director import STEPS
            result["artwork"] = dict(result["artwork"], process=list(STEPS), guide="docs/director.md",
                                     workflow="Follow visual.next and inspect the current revision before review")
            result["director"] = result["visual"]
        elif plan.directed and stage == plan.visual_stage:
            from lib.visual_workflow import director_task
            result["director"] = director_task(project, plan)
    if stage == "compose":
        result["final_review"] = plan.final_review
    if plan.single_pass:
        result["review_policy"] = "single_pass"
    result["core_strength"] = plan.core_strength
    result["permissions"] = plan.permissions.model_dump()
    result["skill_contracts"] = spec["skill_contracts"]
    result["research"] = plan.research
    result["method"] = plan.method
    result["runtime"] = plan.runtime
    result["audience"] = plan.audience
    result["success_test"] = plan.success_test
    from lib.visual_review import visual_tests
    if not plan.final_review:
        if stage == "compose":
            result["review_policy"] = "local_delivery" if plan.local_delivery else "blind_only"
        if plan.visual_direction:
            result["visual_direction"] = plan.visual_direction.model_dump()
    elif checks := visual_tests(plan):
        result["visual_tests"] = checks
    if (project / "materials.json").exists():
        result["materials"] = material_summary(project, plan)
        if stage == "compose" and result["materials"]["gaps"] and action in {"start", "revise"}:
            result["action"] = "review_materials"
    return result


def execute_tool(project: Path, name: str, inputs: dict):
    from tools.tool_registry import registry
    with project_scope(project):
        registry.ensure_discovered()
        tool = registry.get(name)
        if tool is None:
            raise ValueError(f"Unknown tool {name}")
        return tool.execute({**inputs, "project_dir": str(project.resolve())})


def _read(path):
    raw = sys.stdin.read() if path == "-" else Path(path).read_text(encoding="utf-8")
    if raw.lstrip().startswith(("{", "[")):
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            pass  # Flow-style YAML can also start with a brace or bracket.
    return yaml.safe_load(raw)


def run(args):
    if args.command == "contract":
        from lib.operation_contracts import contract, operation_map
        from lib.units import _tool
        tool = _tool(args.tool)
        if args.operation:
            return contract(tool, args.operation)
        return operation_map(tool)
    if args.command in ("packet", "validate"):
        from lib.units import acceptance, skill_packet, validate_skill
        payload = _read(args.path)
        if args.command == "packet":
            return skill_packet(args.skill, payload, args.technique)
        validate_skill(args.skill, payload)
        return {"structure_valid": True, "review_required": acceptance(args.skill, args.technique)}
    if args.command == "intake":
        from lib.intake import Intake
        return Intake.model_validate(_read(args.path)).prepare()
    if args.command == "catalog":
        if args.skill:
            return {**catalog()[args.skill], "techniques": available(args.skill)}
        return {key: entry["use"] for key, entry in catalog().items()}
    if args.command in {"pixijs-schema", "animation-schema"}:
        from lib.animation_scene import Animation
        from lib.preproduction import contract
        from pydantic import TypeAdapter
        if args.phase == "motion":
            return {"type": "null", "description": "Auto generates motion from reviewed design."}
        if args.phase == "legacy-motion":
            return Animation.model_json_schema()
        return TypeAdapter(contract(args.phase)).json_schema()
    if args.command == "director-tools":
        from lib.director import TOOLS
        return {tool: {"direct": operation} for tool, operation in TOOLS.items()}
    if args.command == "director-schema":
        from lib.director.contracts import SCHEMAS
        return SCHEMAS[args.contract].model_json_schema()
    if args.command == "schema":
        return Plan.model_json_schema()
    if args.command == "probe":
        return probe_output(Path(args.path))
    if args.command == "check":
        plan = Plan.model_validate(_read(args.path))
        preflight_plan(plan)
        return plan.manifest()
    if Path(args.project).name != args.project or args.project in {"", ".", ".."}:
        raise ValueError("Expected a project ID")
    project = PROJECTS_DIR / args.project
    if args.command != "init" and (project / "project.json").exists():
        load_plan(project)
    if args.command == "revise":
        from lib.revisions import run as revise
        return revise(project, args)
    if args.command == "direct":
        from lib.direct import run as direct
        return direct(project, args.operation, args.input, args.scene,
                      at=args.at, clip=args.clip, node=args.node, pixels=args.pixels)
    if args.command in {"animation", "pixijs", "visual"} and load_plan(project).direct:
        raise ValueError("Use python -m lib.production direct ID for scene production")
    if args.command == "model-info":
        from lib.animation_media import inspect_model
        return inspect_model(project, load_plan(project), args.asset)
    if args.command == "reference":
        from lib.reference import analyze
        return analyze(project, args.source, depth=args.depth, save=args.save)
    if args.command in {"pixijs", "animation"}:
        if args.command != "animation" and load_plan(project).runtime != args.command:
            raise ValueError("Use the selected project runtime or the animation command")
        from lib.animation_render import run_stage
        return run_stage(project, args.mode, audio=args.audio, fps=args.fps,
                         profile=args.profile, supersample=args.supersample)
    if args.command == "visual":
        from lib.visual_workflow import advance, capture
        if not args.path and args.phase != "motion":
            raise ValueError("Provide a phase file or - for stdin")
        if args.patch and args.phase == "proof":
            raise ValueError("Cannot patch an export")
        if args.phase == "proof":
            return capture(project, args.path)
        return advance(project, args.phase, _read(args.path) if args.path else None, patch=args.patch)
    if args.command in ("block", "proof"):
        from lib.artwork import make_study
        return make_study(project, _read(args.path), getattr(args, "video", None))
    if args.command == "usage":
        return usage_report(project, details=args.details)
    if args.command == "unit":
        from lib.units import run as run_unit
        return run_unit(project, _read(args.path))
    if args.command == "scan":
        index_materials(project, args.roots)
        return material_summary(project)
    if args.command == "inspect":
        return inspection_packet(project, args.identity)
    if args.command == "describe":
        return describe(project, args.identity, args.text, suggestion=args.role)
    if args.command == "decide":
        return set_role(project, args.identity, args.role, confirmed=args.confirm, version=args.version)
    if args.command == "transcribe":
        return {"segments": transcribe(project, args.identity, args.model)}
    if args.command == "init":
        from lib.intake import Intake
        if args.intake:
            plan = Intake.model_validate(_read(args.intake)).apply(_read(args.plan))
        else:
            plan = Plan.model_validate(_read(args.plan))
        project = init_project(args.project, title=args.title or args.project, production_plan=plan)
        if plan and (plan.materials or (project / "materials.json").exists()):
            index_materials(project)
        return next_action(project)
    if args.command == "materials":
        rows = index_materials(project) if args.refresh else inventory(project)
        if args.role:
            rows = [row for row in rows if row.get("role") == args.role]
        return rows[args.start:args.start+args.limit]
    if args.command == "excerpt":
        return excerpt(project, args.identity, query=args.query, start=args.start)
    if args.command == "tool":
        result = execute_tool(project, args.tool, _read(args.path))
        if not result.success:
            raise ValueError(result.error)
        return {"files": result.artifacts, "cost": result.cost_usd,
                "data": result.data if args.full else {k: v for k, v in result.data.items()
                                                       if k in ("selected_tool", "selection_reason", "output_path")}}
    info = next_action(project)
    if args.command == "status" and info["action"] == "finished" and "delivery" not in info:
        if load_plan(project).directed:
            from lib.export_probe import export_records
            cp = read_checkpoint(project.parent, project.name, "compose")
            info["delivery"] = list(export_records(project, cp["artifacts"]).values())
    if args.command == "status" and getattr(args, "brief", False):
        keep = {"review_policy", "action", "stage", "reason", "next", "gate", "review",
                "blind", "final_review", "visual", "level", "mode", "materials", "usage", "delivery", "revisions"}
        return {k: v for k, v in info.items() if k in keep}
    if args.command == "start" and info["action"] == "resume" and "director" in info and not load_plan(project).direct:
        # Recover an interrupted or damaged task handoff without restarting work or review.
        from lib.visual_workflow import start_director
        start_director(project, load_plan(project))
        return next_action(project)
    if args.command == "start" and info["action"] in {"start", "revise"}:
        write_checkpoint(project.parent, project.name, info["stage"], "in_progress", {})
        return next_action(project)
    if args.command == "save":
        doc = _read(args.path)
        if info.get("stage") != doc["stage"] or info["action"] not in {"resume", "wait_for_user"}:
            raise ValueError("Start the current step first or resolve its blocking decision")
        permitted = {"stage", "status", "artifacts", "human_approved", "review", "error", "cost_snapshot"}
        if not doc.keys() <= permitted:
            raise ValueError("Unexpected checkpoint fields")
        write_checkpoint(project.parent, project.name, **doc)
        return next_action(project)
    return info


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    from lib.revisions import add_parser
    add_parser(sub)
    sub.add_parser("catalog").add_argument("--skill")
    sub.add_parser("schema")
    from lib.director import STEPS as DIRECTOR_STEPS
    from lib.director.contracts import SCHEMAS
    sub.add_parser("director-tools")
    sub.add_parser("director-schema").add_argument("contract", choices=sorted(SCHEMAS))
    from lib.preproduction import DRAFTS, PHASES, REVIEWS
    direct = sub.add_parser("direct", help="PixiJS and Three.js scene production and local repairs")
    direct.add_argument("project")
    direct.add_argument("operation", choices=[*DIRECTOR_STEPS, "preview", "preflight", "query", "summary", "host-usage", "repair", "compare", "status"])
    direct.add_argument("--node", help="Return only this node's placement and material summary for query")
    direct.add_argument("input", nargs="?", help="Director input, plan, design or review file, or - for stdin")
    direct.add_argument("--scene", help="Select one saved scene for preview, proofs, render, inspection or comparison")
    mode = direct.add_mutually_exclusive_group()
    mode.add_argument("--pixels", action="store_true", help="Preflight all beat masks with the native renderer")
    mode.add_argument("--at", type=float, nargs="+", help="Preview at scene-local times in seconds")
    mode.add_argument("--clip", action="store_true", help="Preview a silent scene clip instead of stills")
    sub.add_parser("animation-schema", aliases=["pixijs-schema"]).add_argument(
        "phase", choices=sorted(DRAFTS | set(REVIEWS) | {"motion", "legacy-motion", "legacy-blocking"}))
    op = sub.add_parser("contract", help="List tool operations or inspect one complete contract")
    op.add_argument("tool")
    op.add_argument("operation", nargs="?")
    for action in ("packet", "validate", "unit"):
        cmd = sub.add_parser(action)
        if action != "unit":
            cmd.add_argument("--technique")
        cmd.add_argument("project" if action == "unit" else "skill")
        cmd.add_argument("path")
    for name in ("check", "probe", "intake"):
        sub.add_parser(name).add_argument("path")
    model = sub.add_parser("model-info", help="Inspect local glTF scenes, nodes, clips and joints")
    model.add_argument("project")
    model.add_argument("asset")
    reference = sub.add_parser("reference", help="Analyze an authorized reference video in the active step")
    reference.add_argument("project")
    reference.add_argument("source", help="Local video path or permitted URL")
    reference.add_argument("--depth", choices=("standard", "deep"), default="standard")
    reference.add_argument("--save", action="store_true", help="Save local analysis, respecting human gates")
    animation = sub.add_parser("animation", aliases=["pixijs"], help="Render a frozen staged animation project")
    animation.add_argument("project")
    animation.add_argument("mode", choices=("stills", "bind", "preview", "master", "final"))
    animation.add_argument("--audio", help="Existing project-relative final mix (bind only)")
    animation.add_argument("--profile", choices=("h264", "prores422", "prores4444"), default="h264")
    animation.add_argument("--supersample", type=int, choices=(1, 2, 3), default=1)
    animation.add_argument("--fps", type=int, default=30)
    visual = sub.add_parser("visual", help="Advance an authored Auto film or capture its final frames")
    visual.add_argument("project")
    visual.add_argument("--patch", action="store_true", help="Revise part of a sealed animation design and replay valid inputs")
    visual.add_argument("phase", choices=(*PHASES, "proof"))
    visual.add_argument("path", nargs="?", help="YAML or JSON input, or a project-relative video for proof")
    for action in ("block", "proof"):
        cmd = sub.add_parser(action, help="Preview composition or examine exported frames against layout")
        cmd.add_argument("project")
        if action == "proof":
            cmd.add_argument("video")
        cmd.add_argument("path", help="Art board YAML or JSON")
    init = sub.add_parser("init")
    init.add_argument("project")
    init.add_argument("--title")
    init.add_argument("--intake", help="Bind resolved answers and reject conflicting plan terms")
    init.add_argument("--plan", required=True, help="YAML or JSON path, or - for standard input")
    scan = sub.add_parser("scan", help="Inspect designated folders before planning")
    scan.add_argument("project")
    scan.add_argument("roots", nargs="+")
    for name in ("inspect", "describe", "decide", "transcribe"):
        cmd = sub.add_parser(name)
        cmd.add_argument("project")
        cmd.add_argument("identity")
        if name == "describe":
            cmd.add_argument("text")
            cmd.add_argument("--role")
        if name == "decide":
            cmd.add_argument("role")
            cmd.add_argument("--version", type=int, required=True)
            cmd.add_argument("--confirm", action="store_true")
        if name == "transcribe":
            cmd.add_argument("--model", required=True)
    usage = sub.add_parser("usage", help="Separate held budget from known receipts and missing usage")
    usage.add_argument("project")
    usage.add_argument("--details", action="store_true", help="Include individual reservations and receipts")
    for name in ("status", "start", "save", "materials", "excerpt", "tool"):
        cmd = sub.add_parser(name)
        cmd.add_argument("project")
        if name == "status":
            cmd.add_argument("--brief", action="store_true", help="Coordinator routing only. Read full status before work")
        if name == "materials":
            cmd.add_argument("--refresh", action="store_true")
            cmd.add_argument("--role")
            cmd.add_argument("--start", type=int, default=0)
            cmd.add_argument("--limit", type=int, default=50)
        if name == "excerpt":
            cmd.add_argument("identity")
            cmd.add_argument("--start", type=int, default=0)
            cmd.add_argument("--query", default="")
        if name == "tool":
            cmd.add_argument("tool")
            cmd.add_argument("--full", action="store_true")
        if name in ("tool", "save"):
            cmd.add_argument("path")
    try:
        print(json.dumps(run(parser.parse_args()), ensure_ascii=False, indent=2, default=str))
    except (OSError, ValueError, KeyError, yaml.YAMLError, subprocess.SubprocessError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
