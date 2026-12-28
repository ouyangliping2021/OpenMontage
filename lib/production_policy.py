"""Project-scoped guard for BaseTool.execute, including selector children and cache hits."""
from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
import functools
import json
import os
from pathlib import Path

from lib.production_plan import ANIMATION_TOOLS, PLAN, RENDER_TOOLS, load_plan
from lib.operation_contracts import (
    SELECTORS, contract, local_only, operation, operation_map, validate, validate_result,
)

_active = ContextVar("production", default=None)
_depth = ContextVar("production_depth", default=0)


class PolicyDenied(PermissionError):
    pass


@contextmanager
def project_scope(project: Path):
    """Bind even pathless calls to a project in the current execution context."""
    project = Path(project).resolve()
    if not (project / "project.json").is_file():
        raise PolicyDenied("Missing project marker")
    if _active.get() and _active.get() != project:
        raise PolicyDenied("Cannot change project within a tool call")
    token = _active.set(project)
    try:
        yield
    finally:
        _active.reset(token)


def _project(inputs):
    from lib.events import infer_project_dir

    bound = _active.get() or os.getenv("OPENMONTAGE_PROJECT")
    projects = set()
    if bound:
        projects.add(Path(bound).resolve())
    if isinstance(inputs, dict):
        for key in ("project_dir", "project_path", "output_path", "output_dir", "output_file",
                    "input_path", "video_path", "audio_path", "image_path", "file_path"):
            value = inputs.get(key)
            if not isinstance(value, (str, Path)) or not value:
                continue
            owner = infer_project_dir({key: value})
            if owner:
                projects.add(owner.resolve())
            elif key in ("project_dir", "project_path") and (Path(value) / "project.json").is_file():
                projects.add(Path(value).resolve())
    for project in projects:
        if (project / PLAN).exists() or (project / "project.json").is_file():
            if len(projects) > 1 and (bound or (project / PLAN).exists()):
                raise PolicyDenied("Conflicting project paths")
            if (project / PLAN).exists():
                return project
            if bound or json.loads((project / "project.json").read_text()).get("pipeline_type"):
                return project
        elif bound:
            raise PolicyDenied("Missing project marker")
    return None


def _deny(condition, name):
    if condition:
        raise PolicyDenied(f"Production policy forbids {name}")


def _check_composition(plan, name, inputs):
    """Distinguish file processing from selecting a composition engine."""
    operation = inputs.get("operation")
    decisions = inputs.get("edit_decisions") or {}
    if name == "video_compose" and operation in {"encode", "overlay", "burn_subtitles"}:
        # These operate on a finished file, even one authored in a different engine.
        return
    if name in ANIMATION_TOOLS.values():
        _deny(plan.animation_tool != name, f"select runtime {name.removesuffix('_compose')} explicitly")
        runtime = plan.runtime
    elif name == "hyperframes_compose":
        runtime = "hyperframes"
    elif operation == "compose":
        runtime = "ffmpeg"
    elif operation == "remotion_render":
        runtime = "remotion"
    elif operation == "render":
        runtime = decisions.get("render_runtime", plan.runtime)
        _deny(runtime and runtime not in {"ffmpeg", "remotion", "hyperframes"}, "unsupported render_runtime")
    else:
        # Plan preflight does not yet know the requested operation.
        runtime = plan.runtime
    _deny(plan.runtime and runtime != plan.runtime, "changing the selected runtime")
    for declared in (inputs.get("render_runtime"), decisions.get("render_runtime")):
        _deny(declared and runtime and declared != runtime, "conflicting runtime declaration")
    _deny(runtime == "hyperframes" and not plan.permissions.allow_network, "network-dependent runtime")
    _deny(not plan.permissions.allow_code_animation and (
        runtime in {"remotion", "hyperframes", *ANIMATION_TOOLS} or decisions.get("composition_mode") == "atelier"
    ), name)


def _local_paths(project, plan, name, inputs):
    """Local-only exceptions never authorize arbitrary filesystem reads or publication."""
    roots = [project.resolve(), *(Path(p).resolve() for p in plan.materials)]

    def inside(value):
        _deny(not isinstance(value, (str, Path)) or not value, f"{name} requires an explicit path")
        path = Path(value).expanduser().resolve()
        _deny(not any(path.is_relative_to(root) for root in roots), f"{name} path outside project or materials")
        return path

    if name == "threejs_asset_catalog" and inputs.get("operation") == "inspect":
        inside(inside(inputs.get("output_path")) / "catalog-manifest.json")
    elif name == "clip_search":
        folder = inside(inputs.get("corpus_dir"))
        for filename in ("index.jsonl", "embeddings.npy", "tag_embeddings.npy"):
            inside(folder / filename)
    elif name == "music_library":
        folder = inside(inputs.get("library_dir"))
        _deny(not folder.is_dir(), "missing local music folder")
        for item in folder.rglob("*"):
            _deny(item.is_symlink(), "symbolic link in local music folder")
    elif name == "export_bundle":
        # A fresh project-local directory prevents overwrites and symlink escapes.
        for key in ("video_path", "subtitles_path", "thumbnail_path"):
            if inputs.get(key):
                inside(inputs[key])
        target = inside(inputs.get("export_dir"))
        _deny(not target.is_relative_to(project.resolve() / "exports") or target.exists(),
              "local bundle requires a new project exports directory")


def _metadata_rank(tool, inputs, plan):
    """Deterministic offline comparison. Do not call availability, pricing or upload hooks."""
    from tools.base_tool import ToolResult
    from tools.tool_registry import registry

    target = inputs.get("target_operation")
    candidates = []
    for option in registry.get_by_capability(tool.capability):
        if option.name == tool.name or option.name in plan.permissions.denied_tools:
            continue
        if inputs.get("allowed_providers") and option.provider not in inputs["allowed_providers"]:
            continue
        choices = option.input_schema.get("properties", {}).get("operation", {}).get("enum", [])
        if target and choices and target not in choices:
            continue
        score = int(option.name == inputs.get("preferred_tool")) * 4
        score += int(option.provider == inputs.get("preferred_provider")) * 2
        score += int(bool(target and target in choices))
        candidates.append({"tool": option.name, "provider": option.provider, "score": score})
    candidates.sort(key=lambda item: (-item["score"], item["tool"]))
    return ToolResult(success=True, data={"rankings": candidates, "metadata_only": True,
                      "explanation": "Declared preferences and operation support only. Availability, cost "
                                     "and execution permissions have not been checked."})


def check_tool(plan, tool, inputs, *, allowed=None, project=None):
    """Resolved providers must pass these checks even if their selector was allowed."""
    p = plan.permissions
    name, cap = tool.name, tool.capability
    _deny(name in p.denied_tools, name)
    if allowed is not None:
        try:
            op = operation(tool, inputs, allowed)
        except ValueError as exc:
            raise PolicyDenied(str(exc)) from exc
        if local_only(name, [op]):
            if name not in SELECTORS and (name, op) != ("threejs_asset_catalog", "list"):
                _deny(not p.allow_existing_assets or plan.method == "code_only", name)
                if project is not None:
                    _local_paths(project, plan, name, inputs)
            return
    _deny(cap == "publish", name)
    if name in {"shot_analyzer", "motion_analyzer", "composition_analyzer", "palette_analyzer", "revision_compare"}:
        _deny(not p.allow_existing_assets, name)
        if project is not None:
            for field in tool.input_schema["required"]:
                raw = inputs.get(field)
                _deny(not isinstance(raw, (str, Path)) or not raw
                      or not Path(raw).resolve().is_relative_to(project.resolve()), "non-project media")
    if name == "video_analyzer" and inputs.get("source"):
        _deny(not p.allow_network and tool._is_url(inputs["source"]), "online source analysis")
    stock = cap in {"clip_acquisition", "clip_retrieval", "corpus_population", "music_search",
                    "music_library", "3d_asset_acquisition"} or (
        tool.tier == "source" and cap in {"image_generation", "video_generation"})
    if cap in {"screen_capture", "source_ingest"}:
        _deny(not p.allow_existing_assets or plan.method == "code_only", name)
    if stock:
        _deny(not p.allow_stock_media, name)
    elif cap == "image_generation":
        _deny(not p.allow_image_generation, name)
    elif cap in {"video_generation", "avatar", "avatar_generation", "3d_asset_generation"}:
        _deny(not p.allow_video_generation, name)
    elif cap in {"tts", "music_generation", "sound_effects", "voice_conversion", "realtime_audio"}:
        _deny(not p.allow_audio_generation, name)
    if name in {"web_search", "web_fetch"}:
        _deny(not p.allow_web_search, name)
    _deny(not p.allow_network and (tool.runtime == "api" or tool.resource_profile.network_required), name)
    if name in {"math_animate", "threejs_world", "blender_world", "hyperframes_compose"}:
        _deny(not p.allow_code_animation, name)
    if name == "remotion_caption_burn" and "input_path" in inputs:
        engine = "ffmpeg" if inputs.get("force_ffmpeg") else "remotion"
        _deny(plan.runtime and plan.runtime != engine, "changing the selected caption runtime")
        _deny(engine == "remotion" and not p.allow_code_animation, name)
    if name in {"video_compose", "hyperframes_compose", *ANIMATION_TOOLS.values()}:
        _check_composition(plan, name, inputs)
    _deny(not p.allow_existing_assets and any(inputs.get(k) for k in (
        "reference_image_path", "reference_image_url", "reference_image_urls", "image_path", "image_url",
        "image_paths", "image_urls", "reference_video_path", "video_url",
    )), "reference media")


def preflight_plan(plan):
    """Validate registered tool identities and metadata once, before freezing a plan.

    No status probes, provider requests or fallback selection. The execution
    guard rechecks the actual runtime, provider, inputs and estimated price.
    """
    from tools.tool_registry import registry
    if plan.animation_tool and not plan.direct:
        raise ValueError("New animation projects require PixiJS Direct 2.0. Omit version for new work.")
    if plan.code_film and not plan.directed:
        raise ValueError("New authored Auto films require plan version 1.5. Omit version for new work.")
    if not any(s.tools for s in plan.steps):
        return
    registry.ensure_discovered()
    for step in plan.steps:
        for name in step.tools:
            allowed = step.operations.get(name)
            if name in {"web_search", "web_fetch"} and not allowed:
                continue
            tool = registry.get(name)
            if tool is None:
                raise ValueError(f"Unknown tool {name}")
            if allowed:
                operations = operation_map(tool)
                for op in allowed:
                    if op not in operations:
                        raise ValueError(f"Unknown operation {name}.{op}")
                    check_tool(plan, tool, operations[op], allowed=allowed)
            else:
                check_tool(plan, tool, {"render_runtime": plan.runtime})


def permitted_providers(tools):
    """Exclude forbidden candidates before a selector probes, estimates or uploads."""
    project = _active.get()
    if project is None or not (project / PLAN).exists():
        return tools
    plan = load_plan(project)
    allowed = []
    for tool in tools:
        try:
            check_tool(plan, tool, {})
        except PolicyDenied:
            continue
        allowed.append(tool)
    return allowed


def guarded(fn):
    @functools.wraps(fn)
    def invoke(tool, inputs, *args, **kwargs):
        project = _project(inputs)
        if project is None:
            return fn(tool, inputs, *args, **kwargs)
        from lib.checkpoint import get_next_stage
        from lib.execution_limits import reserve, settle

        outer = _depth.get() == 0
        scoped_contract = None
        plan = load_plan(project)
        stage = get_next_stage(project.parent, project.name)
        _deny(not stage, "tools on a completed project")
        step = next(s for s in plan.steps if s.name == stage)
        if outer and plan.direct and tool.name in RENDER_TOOLS:
            raise PolicyDenied("Use python -m lib.production direct ID for scene production")
        if outer and plan.visual_process and (stage == "compose" or plan.directed) and tool.name in RENDER_TOOLS:
            from lib.visual_workflow import require_render
            inputs = dict(inputs)
            purpose = inputs.pop("visual_purpose", "final")
            studies = tool.name in ANIMATION_TOOLS.values() and inputs.get("mode") == "stills"
            _deny(purpose not in ("preview", "final"), "unknown visual render purpose")
            preview = purpose == "preview"
            if tool.name in ANIMATION_TOOLS.values():
                _deny(preview != (inputs.get("mode") in {"preview", "master"}),
                      "mismatched animation render purpose")
            _deny(stage != (plan.visual_stage if preview or studies else "compose"),
                  "render outside the designated visual stage")
            try:
                if studies:
                    from lib.animation_render import still_input
                    still_input(project, plan)
                else:
                    require_render(project, plan, preview=preview)
            except (ValueError, OSError) as exc:
                raise PolicyDenied(str(exc)) from exc
        allowed = step.operations.get(tool.name)
        check_tool(plan, tool, inputs, allowed=allowed, project=project)
        if allowed:
            scoped_contract = contract(tool, operation(tool, inputs, allowed))
            validate(scoped_contract["inputs"], inputs)
        if tool.name == "remotion_caption_burn" and not inputs.get("force_ffmpeg"):
            inputs = {**inputs, "require_remotion": True}
        # Resolve a missing engine from the frozen plan before caching. Never
        # overwrite an explicit value or mutate the caller's timeline.
        if tool.name == "video_compose" and inputs.get("operation") == "render" and plan.runtime:
            decisions = inputs.get("edit_decisions")
            if decisions and "render_runtime" not in decisions:
                inputs = {**inputs, "edit_decisions": {**decisions, "render_runtime": plan.runtime}}
        from lib.material_inventory import check_media_inputs
        try:
            check_media_inputs(project, tool.name, inputs)
        except PermissionError as exc:
            raise PolicyDenied(str(exc)) from exc
        with project_scope(project):
            reservation = None
            if outer:
                _deny(tool.name not in step.tools, f"{tool.name} during {stage}")
                cp = project / f"checkpoint_{stage}.json"
                _deny(not cp.is_file() or json.loads(cp.read_text())["status"] != "in_progress",
                      f"work outside active step {stage}")
                rank = tool.name in SELECTORS and inputs.get("operation") == "rank"
                cost = 0 if rank else tool.estimate_cost(inputs)
                _deny(cost is None, "unpriced call")
                reservation = reserve(project, stage or "post", cost=cost, label=tool.name)
            token = _depth.set(_depth.get() + 1)
            try:
                if allowed and tool.name in SELECTORS and inputs.get("operation") == "rank":
                    result = _metadata_rank(tool, inputs, plan)
                else:
                    result = fn(tool, inputs, *args, **kwargs)
            finally:
                _depth.reset(token)
            if reservation and (result.success or result.cost_usd):
                # A tool's default zero is ambiguous if its quote was positive.
                # Hold the quote until a receipt exists, without reporting it as actual.
                actual = 0 if result.from_cache else result.cost_usd
                settle(project, reservation, cost=None if cost and not actual and not result.from_cache else actual)
            if scoped_contract and result.success:
                validate_result(scoped_contract, result.data, result.artifacts)
            return result
    return invoke
