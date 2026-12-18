"""Project-scoped guard for BaseTool.execute, including selector children and cache hits."""
from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
import functools
import json
import os
from pathlib import Path

from lib.production_plan import DYNAMIC, PLAN, load_plan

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
            marker = json.loads((project / "project.json").read_text())
            if marker.get("pipeline_type") in DYNAMIC or marker.get("enforce_limits"):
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
    if name == "hyperframes_compose":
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
        runtime in {"remotion", "hyperframes"} or decisions.get("composition_mode") == "atelier"
    ), name)


def check_tool(plan, tool, inputs):
    """Resolved providers must pass these checks even if their selector was allowed."""
    p = plan.permissions
    name, cap = tool.name, tool.capability
    _deny(name in p.denied_tools or cap == "publish", name)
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
    if name in {"video_compose", "hyperframes_compose"}:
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
    names = {t for step in plan.steps for t in step.tools} - {"web_search", "web_fetch"}
    if not names:
        return
    registry.ensure_discovered()
    for name in sorted(names):
        tool = registry.get(name)
        if tool is None:
            raise ValueError(f"Unknown tool {name}")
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

        marker = json.loads((project / "project.json").read_text())
        dynamic = marker["pipeline_type"] in DYNAMIC or (project / PLAN).exists()
        outer = _depth.get() == 0
        if dynamic:
            plan = load_plan(project)
            check_tool(plan, tool, inputs)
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
                stage = get_next_stage(project.parent, project.name)
                if dynamic:
                    _deny(not stage, "tools on a completed project")
                    step = next(s for s in plan.steps if s.name == stage)
                    _deny(tool.name not in step.tools, f"{tool.name} during {stage}")
                    cp = project / f"checkpoint_{stage}.json"
                    _deny(not cp.is_file() or json.loads(cp.read_text())["status"] != "in_progress",
                          f"work outside active step {stage}")
                rank = tool.name in {"video_selector", "image_selector", "tts_selector"} and inputs.get("operation") == "rank"
                cost = 0 if rank else tool.estimate_cost(inputs)
                _deny(cost is None, "unpriced call")
                reservation = reserve(project, stage or "post", cost=cost, label=tool.name)
            token = _depth.set(_depth.get() + 1)
            try:
                result = fn(tool, inputs, *args, **kwargs)
            finally:
                _depth.reset(token)
            if reservation and (result.success or result.cost_usd):
                settle(project, reservation, cost=0 if result.from_cache else result.cost_usd or cost)
            return result
    return invoke
