"""Compile a host-authored plan into project-local stage contracts.

No model calls or task scheduler. Stage order is the approved execution order.
Only declared inputs cross a handoff.
"""
from __future__ import annotations

import hashlib
import json
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from lib.paths import REPO_ROOT
from lib.operation_contracts import local_only
from tools.web import WEB_TOOLS

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
Name = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_-]{0,63}$")]
PLAN = "production_plan.json"
DESIGN = ("scene_design", "illustration", "spatial_layout", "staging")
CREATION = frozenset({
    *DESIGN, "code", "motion", "drawing", "ink", "diagram", "world", "animation",
    "math", "cutout", "remotion", "hyperframes", "render_study", "images", "video",
})


def digest(value) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, allow_nan=False,
                                     separators=(",", ":")).encode()).hexdigest()


@lru_cache(maxsize=1)
def catalog() -> dict:
    return yaml.safe_load((REPO_ROOT / "skills/catalog.yaml").read_text(encoding="utf-8"))


def skill_contract(key: str) -> dict:
    """Shared handoff for standalone assignments and planned work."""
    entry = catalog()[key]
    return {field: entry[field] for field in
            ("inputs", "input_fields", "output", "fields", "verify", "revise")}


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)


class Permissions(Contract):
    allow_existing_assets: bool = True
    allow_code_animation: bool = True
    allow_stock_media: bool = False
    allow_image_generation: bool = False
    allow_video_generation: bool = False
    allow_audio_generation: bool = False
    allow_web_search: bool = False
    allow_network: bool = False
    denied_tools: list[Name] = Field(default_factory=list)


class Limits(Contract):
    max_revisions: int = Field(default=2, ge=0)
    max_send_backs: int = Field(default=3, ge=0)
    max_pair_returns: int = Field(default=1, ge=0)
    max_arbitrations: int = Field(default=1, ge=0)
    max_cost_usd: float = Field(default=0, ge=0)
    max_minutes: float | None = Field(default=None, gt=0)
    max_tokens: int | None = Field(default=None, gt=0)
    max_calls: int = Field(default=100, gt=0)


class Step(Contract):
    name: Name
    goal: Text
    skills: list[Name] = Field(min_length=1)
    tools: list[Name] = Field(default_factory=list)
    operations: dict[Name, list[Name]] = Field(default_factory=dict)
    techniques: dict[Name, Name] = Field(default_factory=dict)
    inputs: list[Name] = Field(default_factory=list)
    outputs: list[Name] = Field(default_factory=list)
    gate: bool = False
    critical: bool = False


ANIMATION_TOOLS = {"pixijs": "pixijs_compose"}
RENDER_TOOLS = {*ANIMATION_TOOLS.values(), "video_compose", "hyperframes_compose", "remotion_render"}


def constructs_film(step):
    # A style exercise may use the same language and runtime as the film.
    if (step.name in {"build", "animate", "animation", "composition", "compose"}
            or {"composition", "timeline", "animation", "film"}.intersection(step.outputs)
            or RENDER_TOOLS.intersection(step.tools)):
        return True
    stills = {"frame_design", "style_frames", "style_frame", "visual_style"}
    return bool({"code", "motion", "animation", "hyperframes", "remotion", "compose"}.intersection(step.skills)
                and not set(step.outputs) <= stills)


class VisualDirection(Contract):
    art: Text
    camera: Text
    graphics: Text


class Plan(Contract):
    version: Literal["1.0", "1.1", "1.2", "1.3", "1.4", "1.5", "1.6", "1.7", "2.0"] = "1.5"
    mode: Literal["auto"] = "auto"
    level: Literal["standard", "pro"] = "standard"
    request: Text
    intent: Text
    audience: Text
    assumptions: list[Text] = Field(default_factory=list)
    constraints: list[Text] = Field(default_factory=list)
    core_strength: Text
    success_test: Text
    visual_direction: VisualDirection | None = None
    method: Literal["auto", "code_only", "provided_assets", "code_with_assets",
                    "stock_footage", "generative", "hybrid"] = "auto"
    runtime: Literal["pixijs", "remotion", "hyperframes", "ffmpeg"] | None = None
    research: Literal["none", "local_only", "gap_fill", "deep_research"] = "gap_fill"
    permissions: Permissions = Field(default_factory=Permissions)
    limits: Limits = Field(default_factory=Limits)
    steps: list[Step] = Field(min_length=1)
    material_needs: list[Literal["evidence", "footage", "reference", "brand", "audio"]] = Field(default_factory=list)
    unresolved_media: Literal["reference", "exclude", "review"] = "review"
    materials: list[Text] = Field(default_factory=list)
    blind_review: bool | None = Field(None, description="Anonymous viewing. Off by default in Standard, required in Pro.")
    final_review: bool | None = Field(None, description="Independent final review. Off by default in Standard, required in Pro.")
    duration_seconds: float | None = Field(default=None, gt=0)
    resolution: Annotated[str, StringConstraints(pattern=r"^[1-9]\d*x[1-9]\d*$")] | None = None
    require_audio: bool = False

    @model_validator(mode="after")
    def validate_order(self):
        ids = [s.name for s in self.steps]
        if len(ids) != len(set(ids)) or ids[-1] != "compose" or "publish" in ids:
            raise ValueError("Unique ordered steps ending with compose are required. Release is separate.")
        self._resolve_reviews()
        if self.research == "none" and "research" in ids:
            raise ValueError("Remove research when mode is none")
        if self.research == "deep_research" and "research" not in ids:
            raise ValueError("Deep research needs a research step")
        p = self.permissions
        if p.allow_web_search and (not p.allow_network or self.research in ("none", "local_only")):
            raise ValueError("Web search conflicts with network or research policy")
        if self.research == "local_only" and p.allow_network:
            raise ValueError("Local-only research requires network off")
        if self.method in ("code_only", "code_with_assets", "provided_assets", "stock_footage"):
            if p.allow_image_generation or p.allow_video_generation:
                raise ValueError("Method conflicts with generated visuals")
            if p.allow_stock_media and self.method != "stock_footage":
                raise ValueError("Method conflicts with stock media")
        if self.runtime == "hyperframes" and not p.allow_network:
            raise ValueError("HyperFrames requires network access")
        if self.runtime in {*ANIMATION_TOOLS, "remotion", "hyperframes"} and not p.allow_code_animation:
            raise ValueError("The selected runtime requires code animation")
        if self.direct and (self.runtime != "pixijs" or self.visual_stage != "compose"):
            raise ValueError("Direct animation uses pixijs and one compose step after preparation")
        if self.direct and (ops := self.steps[-1].operations.get(self.animation_tool)):
            if not {"master", "final"} <= set(ops):
                raise ValueError("PixiJS Direct needs master and final operations")
        if self.animation_tool:
            if not self.directed or self.method not in {"code_only", "code_with_assets", "auto"}:
                raise ValueError(f"{self.runtime} requires an Auto code film")
            for step in self.steps:
                if step.name in {self.visual_stage, "compose"} and self.animation_tool not in step.tools:
                    raise ValueError(f"Declare {self.animation_tool} on {step.name}")
        if self.method.startswith("code_") and not p.allow_code_animation:
            raise ValueError("Code animation is disabled")
        if self.material_needs and not self.materials:
            raise ValueError("Declare material roots for required roles")
        if self.materials and not p.allow_existing_assets:
            raise ValueError("Provided materials are disabled")
        seen = set()
        for step in self.steps:
            if not set(step.skills) <= catalog().keys():
                raise ValueError(f"Unknown skill in {step.name}")
            if step.techniques:
                from lib.techniques import resolve
                if step.techniques.keys() - set(step.skills):
                    raise ValueError("A technique requires its skill in the same step")
                for key, technique in step.techniques.items():
                    resolve(key, technique)
            for name in step.skills:
                required = catalog()[name].get("requires")
                if required and not getattr(p, required):
                    raise ValueError(f"{name} is disabled by {required}")
            if set(step.inputs) - seen:
                raise ValueError(f"Missing or forward inputs for {step.name}")
            if self.visual_process and step.name not in ("compose", "research"):
                # Keep custom deliverables alongside the canonical planning artifact.
                planning = step.name == "scene_plan" or (
                    "scenes" in step.skills and not any(
                        s.name == "scene_plan" or "scene_plan" in s.outputs for s in self.steps))
                if planning and "scene_plan" not in step.outputs:
                    step.outputs.append("scene_plan")
            if step.name in ("compose", "research"):
                required = ["render_report", "final_review"] if step.name == "compose" else ["evidence_notes"]
                if not self.final_review and step.name == "compose":
                    required = ["render_report"]
                    if "review" in step.skills:
                        raise ValueError("Enable final_review to use the independent review skill at delivery")
                if step.outputs and step.outputs != required:
                    raise ValueError(f"{step.name} produces {required}")
                step.outputs = required
            if not step.outputs or len(set(step.outputs)) != len(step.outputs) or seen.intersection(step.outputs):
                raise ValueError("Each step must declare unique outputs")
            if "decision_log" in step.outputs:
                raise ValueError("decision_log is supplemental")
            seen.update(step.outputs)
            if step.operations.keys() - set(step.tools) or any(
                not ops or len(ops) != len(set(ops)) for ops in step.operations.values()
            ):
                raise ValueError("Declare tools with a nonempty list of distinct operations")
            if set(step.tools) & set(p.denied_tools):
                raise ValueError("Denied tool in production plan")
            # Only explicit, policy-checked operations can narrow a tool's default scope.
            unrestricted = {name for name in step.tools if not local_only(name, step.operations.get(name))}
            for skill, allowed in (("images", p.allow_image_generation), ("video", p.allow_video_generation),
                                   ("code", p.allow_code_animation), ("stock", p.allow_stock_media)):
                if not allowed and (skill in step.skills or unrestricted & set(catalog()[skill].get("tools", []))
                                    and skill != "code"):
                    raise ValueError(f"{skill} is disabled")
            if not p.allow_code_animation and set(step.skills) & {"math", "world", "animation"}:
                raise ValueError("Code animation is disabled")
            if not p.allow_web_search and set(step.tools).intersection(WEB_TOOLS):
                raise ValueError("Web search is disabled")
        if self.visual_process and "scene_plan" in seen and "scene_plan" not in self.steps[-1].inputs:
            self.steps[-1].inputs.append("scene_plan")
        if self.directed:
            owner = self.visual_stage
            prior = []
            for step in self.steps:
                if step.name == owner:
                    # Bind the actual script, measured timing and approved studies,
                    # even when a host forgot to declare their handoff.
                    step.inputs.extend(k for k in prior if k not in step.inputs)
                    break
                prior.extend(step.outputs)
            if owner != "compose":
                build = next(s for s in self.steps if s.name == owner)
                self.steps[-1].inputs.extend(k for k in build.outputs if k not in self.steps[-1].inputs)
                for step in self.steps[self.steps.index(build)+1:-1]:
                    early = {"scene_plan", "narration_script", "style_frames", "audio_assets"}
                    if constructs_film(step) or early.intersection(step.outputs):
                        raise ValueError(f"Keep animation in {owner} and complete its inputs before it")
        return self

    def parents(self, stage: str) -> list[str]:
        """Only direct data dependencies. Delivery must bind every approval."""
        step = next(s for s in self.steps if s.name == stage)
        return [s.name for s in self.steps if s.name != stage and
                (stage == "compose" or set(s.outputs).intersection(step.inputs))]

    def affected(self, target: str) -> set[str]:
        changed = {target}
        for step in self.steps:
            if changed.intersection(self.parents(step.name)):
                changed.add(step.name)
        return changed

    def brief(self):
        return self.model_dump(include={"request", "intent", "audience", "assumptions", "constraints"})

    def _resolve_reviews(self):
        required = self.level == "pro"
        if required and (self.blind_review is False or self.final_review is False):
            raise ValueError("Pro requires both blind_review and final_review")
        if self.blind_review is None:
            self.blind_review = required
        if self.final_review is None:
            self.final_review = required

    @property
    def local_delivery(self):
        return not (self.blind_review or self.final_review)

    @property
    def single_pass(self):
        return self.version != "1.0"

    @model_validator(mode="before")
    @classmethod
    def staged_default(cls, data):
        # A saved plan always has a version. Never retrofit a new phase order on resume.
        if isinstance(data, dict) and data.get("runtime") in tuple(ANIMATION_TOOLS) and "version" not in data:
            return {**data, "version": "2.0"}
        return data

    @property
    def direct(self):
        return self.version == "2.0"

    @property
    def animation_tool(self):
        return ANIMATION_TOOLS.get(self.runtime)

    @property
    def staged(self):
        return self.version in {"1.6", "1.7"} and bool(self.animation_tool)

    @property
    def code_film(self):
        skills = {k for s in self.steps for k in s.skills}
        return self.permissions.allow_code_animation and (
            self.method in {"code_only", "code_with_assets"}
            or self.runtime in {*ANIMATION_TOOLS, "remotion", "hyperframes"}
            or bool(skills.intersection(CREATION - {"images", "video", "render_study"}))
            or self.method == "auto" and (
                "scenes" in skills or any(s.name == "scene_plan" for s in self.steps)
                or not self.materials and not skills.intersection({"edit", "images", "video", "stock"})
            )
        )

    @property
    def visual_process(self):
        return self.version in {"1.4", "1.5", "1.6", "1.7", "2.0"} and self.code_film

    @property
    def directed(self):
        return self.version in {"1.5", "1.6", "1.7", "2.0"} and self.code_film

    @property
    def visual_stage(self):
        if self.directed:
            for step in self.steps:
                if constructs_film(step):
                    return step.name
        return "compose"

    @property
    def authored(self):
        return self.visual_process or self.version != "1.0" and (
            self.method in {"code_only", "code_with_assets", "generative"}
            or any(CREATION.intersection(s.skills) for s in self.steps)
        )

    def manifest(self) -> dict:
        stages = []
        for s in self.steps:
            final = s.name == "compose"
            full = self.level == "pro" or s.critical or self.research == "deep_research" and s.name == "research"
            review = "full" if full else "local"
            if final:
                if self.final_review:
                    review = "full" if full else "final"
                else:
                    review = "blind" if self.blind_review else "local"
            craft = list(s.skills)
            direction = {}
            planning = self.visual_process and ("scenes" in craft or s.name == "scene_plan" or "scene_plan" in s.outputs)
            owner = self.directed and self.visual_stage == s.name
            if self.direct and final:
                from lib.direct import STEPS
                direction["artwork"] = {
                    "process": list(STEPS), "guide": "docs/direct.md", "stage": "compose",
                    "role": "scene_author", "proof_per_export": True, "canvas": self.resolution or "1920x1080",
                    "renderers": ["pixijs", "threejs", "auto"],
                    "workflow": (
                        "Choose scenes[].renderer for each design. Use pixijs for 2D and ordinary solids, "
                        "threejs for complex depth_range scenes, or auto for capability-based selection. "
                        "Override with layout.shots[].renderer at camera cuts. "
                        "Watch each clip, then join accepted scenes."
                    ),
                }
            elif self.authored and (final or planning or owner or CREATION.intersection(craft)):
                extra = ("motion", "cinematography") if self.visual_process else ()
                for key in (*DESIGN, *extra, "render_study"):
                    if key not in craft:
                        craft.append(key)
                direction["artwork"] = {
                    "canvas": self.resolution or "1920x1080",
                    "intent": self.intent,
                    "board_example": "examples/production/staging.yaml",
                    "layout_command": "python -m lib.production block ID BOARD.yaml",
                    "proof_command": "python -m lib.production proof ID VIDEO BOARD.yaml",
                    "workflow": "Block the action, draw, inspect real frames and repair before submission.",
                    "proof_per_export": final,
                }
                if self.visual_process:
                    from lib.visual_workflow import phases
                    direction["artwork"] = {
                        "canvas": self.resolution or "1920x1080",
                        "process": list(phases(self)), "intent": self.intent,
                        "guide": "docs/animation-controls.md" if self.animation_tool else "docs/visual-workflow.md",
                        "workflow": "Use the canonical scene_plan. Complete ordered visual steps during compose.",
                        "proof_command": "python -m lib.production visual ID proof VIDEO",
                        "proof_per_export": final, "per_scene": True,
                    }
                    if self.directed:
                        role = "director" if owner else "export" if final else "preparation"
                        direction["artwork"].update(
                            stage=self.visual_stage, role=role, director="artifacts/director.json",
                            workflow={
                                "director": "Follow director.json in order. No timeline until inspect passes.",
                                "export": "Use the accepted build unchanged. Capture and inspect every export.",
                                "preparation": "Planning or still studies only. No production timeline or film.",
                            }[role])
            skills = [catalog()[key]["skill"] for key in craft]
            contracts = {key: skill_contract(key) for key in craft}
            if final and not self.final_review:
                if "compose" in contracts:
                    contracts["compose"].update(fields=["render_report"], output="Verified render report",
                                                 revise="Repair and recheck the affected export locally")
                if self.local_delivery and "artwork" in direction:
                    direction["artwork"]["save_as"] = "render_report.metadata.artwork"
            stages.append({
                "name": s.name, "skill": skills[0], "skills": skills, "produces": s.outputs,
                **direction, "craft": craft, "operations": s.operations, "techniques": s.techniques,
                "required_artifacts_in": s.inputs, "tools_available": s.tools,
                "human_approval_default": s.gate, "acceptance_challenge": s.goal,
                "review_focus": [s.goal], "success_criteria": [self.success_test if final else s.goal],
                "review": review, "blind": final and self.blind_review,
                "skill_contracts": contracts,
            })
        return {"name": self.mode, "stages": stages, "orchestration": {"mode": "multi-agent"}}


class _LegacyPlan(Plan):
    """Read only already-frozen pre-switch plans under their original rules."""
    level: Literal["lite", "standard", "pro"] = "standard"

    def _resolve_reviews(self):
        self.final_review = self.version != "1.2"
        if not self.final_review:
            self.blind_review = False
        elif self.blind_review is None:
            self.blind_review = self.level != "lite"


def load_plan(project: Path) -> Plan:
    from lib.checkpoint import CheckpointValidationError
    try:
        marker = json.loads((project / "project.json").read_text(encoding="utf-8"))
        data = json.loads((project / PLAN).read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError("expected a plan object")
        legacy = data.get("version") in {"1.0", "1.1", "1.2"} and "final_review" not in data
        plan = (_LegacyPlan if legacy else Plan).model_validate(data)
        if (marker["plan_id"] != digest(data) or marker["pipeline_type"] != plan.mode
                or marker["project_id"] != project.name or marker["review_mode"] != "multi-agent"):
            raise ValueError("identity or digest mismatch")
        return plan
    except (OSError, KeyError, TypeError, ValueError) as e:
        raise CheckpointValidationError(f"Invalid production plan: {e}") from e


def manifest_for(project: Path, pipeline: str) -> dict:
    if pipeline != "auto":
        from lib.checkpoint import CheckpointValidationError
        raise CheckpointValidationError("Only Auto projects are supported")
    return load_plan(project).manifest()


def step_for(project: Path, pipeline: str, name: str) -> dict:
    from lib.checkpoint import CheckpointValidationError
    for stage in manifest_for(project, pipeline)["stages"]:
        if stage["name"] == name:
            return stage
    raise CheckpointValidationError(f"Undeclared stage {name!r}")
