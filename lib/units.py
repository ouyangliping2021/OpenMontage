"""Small, versioned work items within a production step.

The host executes creative instructions and authenticates its actors. This module
dispatches tools, validates handoffs and tracks independent decisions. No model,
automatic retry, stage creation or authority to approve a stage lives here.
"""
from __future__ import annotations

import json
import math
from pathlib import Path
from uuid import uuid4

from pydantic import Field, TypeAdapter

from lib.file_digest import fingerprint
from lib.checkpoint import CheckpointValidationError, get_next_stage
from lib.techniques import choices, resolve
from lib.execution_limits import ProductionPaused, _entries, _event, _journal, _limits, check_start
from lib.operation_contracts import contract, operation as resolve_operation, validate, validate_result
from lib.production_plan import Contract, Name, Text, catalog, digest, skill_contract, step_for


class Request(Contract):
    unit: Name
    actor: Text
    skill: Name | None = None
    technique: Name | None = None
    tool: Name | None = None
    operation: Name | None = None
    inputs: dict
    requires: list[Name] = Field(default_factory=list)
    source_files: list[Text] = Field(default_factory=list)
    retry: int | None = Field(default=None, ge=1)


def _tool(name):
    from tools.tool_registry import registry
    registry.ensure_discovered()
    tool = registry.get(name)
    if tool is None:
        raise ValueError(f"Unknown tool {name}")
    return tool


def acceptance(key, technique=None):
    check = catalog()[key]["verify"]
    if technique:
        failure = resolve(key, technique)["reject_when"]
        check = f"{check.rstrip('.')}. Reject when {failure[0].lower()}{failure[1:]}"
    return check


def skill_packet(key, inputs, technique=None):
    """An unbound creative assignment can also be used outside a project."""
    if not isinstance(inputs, dict) or not inputs:
        raise ValueError("Supply the source inputs for this skill")
    entry = catalog()[key]
    validate({"type": "object", "required": entry["input_fields"],
              "properties": {k: {"not": {"enum": [None, ""]}} for k in entry["input_fields"]}}, inputs)
    packet = {"skill": key, "guide": "skills/" + entry["skill"] + ".md", "inputs": inputs,
            "contract": {"use": entry["use"], **skill_contract(key)},
            "requires": entry.get("requires"), "tools": entry.get("tools", [])}
    if technique:
        item = resolve(key, technique)
        packet["technique"] = item
        packet["contract"]["verify"] = acceptance(key, technique)
    return packet


def validate_skill(key, output):
    entry = catalog()[key]
    optional_collections = {"gaps", "exceptions", "overlaps", "open_decisions", "redactions", "corrections"}
    fields = {
        name: {"type": ["array", "object"]} if name in optional_collections else
        {"not": {"enum": [None, "", [], {}]}}
        for name in entry["fields"]
    }
    validate({"type": "object", "required": entry["fields"], "properties": fields}, output)
    if key == "shot_selection":
        validate({"properties": {"in_seconds": {"type": "number", "minimum": 0},
                                 "out_seconds": {"type": "number", "minimum": 0}}}, output)
        if output["out_seconds"] <= output["in_seconds"]:
            raise ValueError("Shot must have positive duration")
    if key == "rights_check":
        validate({"properties": {"decision": {"enum": ["cleared", "blocked", "needs_consent"]}}}, output)
    if key == "retime":
        validate({"properties": {"duration_seconds": {"type": "number", "exclusiveMinimum": 0},
                                 "segments": {"type": "array", "minItems": 1}}}, output)
        boundary = 0.0
        fields = ["source_start", "source_end", "target_start", "target_end", "speed"]
        for segment in output["segments"]:
            validate({"type": "object", "required": fields,
                      "properties": {k: {"type": "number", "minimum": 0} for k in fields}}, segment)
            duration = segment["source_end"] - segment["source_start"]
            if duration <= 0 or segment["speed"] <= 0 or not math.isclose(
                segment["target_start"], boundary, abs_tol=0.001
            ):
                raise ValueError("Invalid source range, speed or discontinuous time map")
            boundary += duration / segment["speed"]
            if not math.isclose(boundary, segment["target_end"], abs_tol=0.001):
                raise ValueError("Incorrect time mapping")
        if not math.isclose(output["duration_seconds"], boundary, abs_tol=0.001):
            raise ValueError("Timeline length differs from mapped duration")


def _hashes(files, *, seen=None):
    result = {}
    if seen is None:
        seen = {}
    for path in files:
        file = Path(path).resolve()
        if not file.is_file() or not file.stat().st_size:
            raise ValueError(f"Missing or empty file {path}")
        if file not in seen:
            seen[file] = fingerprint(file)
        result[str(file)] = seen[file]
    return result


def _current(db, stage):
    rows = {}
    for item in _entries(db, "unit"):
        if item["stage"] == stage:
            rows[item["unit"]] = item
    return rows


def _record(db, row, **changes):
    version = {**row, **changes}
    _event(db, uuid4().hex, "unit", version)
    return version


def _states(rows):
    """Resolve each parent once. A superseded input invalidates only its descendants."""
    states = {}
    seen = {}  # One read per original in this traversal only.

    def state(name):
        if name not in states:
            row = rows[name]
            states[name] = "stale"
            if all(rows[parent]["revision"] == rev and state(parent) == "accepted"
                   for parent, rev in row["parents"].items()):
                try:
                    if _hashes(row["hashes"], seen=seen) == row["hashes"]:
                        states[name] = row["state"]
                except (OSError, ValueError):
                    pass
        return states[name]

    for key in rows:
        state(key)
    return states


def summary(project, stage):
    if not (project / "execution.sqlite3").exists():
        return {}
    with _journal(project, readonly=True) as db:
        rows = _current(db, stage)
    return {name: {"revision": rows[name]["revision"], "state": state,
                   **({"cost_usd": rows[name]["cost_usd"]} if "cost_usd" in rows[name] else {})}
            for name, state in _states(rows).items()}


def check_units(project, stage):
    pending = [name for name, row in summary(project, stage).items() if row["state"] != "accepted"]
    if pending:
        raise CheckpointValidationError(f"Unaccepted or stale units in {stage}: {pending}")


def _active(project):
    marker = json.loads((project / "project.json").read_text())
    stage = get_next_stage(project.parent, project.name)
    cp = project / f"checkpoint_{stage}.json"
    if not stage or not cp.is_file() or json.loads(cp.read_text())["status"] != "in_progress":
        raise ValueError("Start the current step before working on units")
    return marker, stage, step_for(project, marker["pipeline_type"], stage)


def _resolve(value, parents, rows):
    if isinstance(value, dict):
        if "$from" in value:
            if not isinstance(value["$from"], str):
                raise ValueError("Expected a reference to unit.field")
            name, _, field = value["$from"].partition(".")
            if len(value) != 1 or not field or name not in rows:
                raise ValueError("Expected a reference to unit.field")
            if rows[name]["state"] != "accepted":
                raise ValueError("Every parent must be accepted and current")
            if field not in rows[name]["output"]:
                raise ValueError(f"Unknown output field {name}.{field}")
            parents.add(name)
            return rows[name]["output"][field]
        return {k: _resolve(v, parents, rows) for k, v in value.items()}
    if isinstance(value, list):
        return [_resolve(v, parents, rows) for v in value]
    return value


def start(project, request):
    from lib.production import execute_tool
    req = Request.model_validate(request)
    marker, stage, spec = _active(project)
    check_start(project, stage)
    limit = _limits(project, marker).max_revisions
    if bool(req.skill) == bool(req.tool) or (req.skill and req.operation):
        raise ValueError("Name one skill or one tool operation")
    if req.skill and req.skill not in spec.get("craft", []):
        raise ValueError("Skill outside this step")
    if req.tool and req.tool not in spec.get("tools_available", []):
        raise ValueError("Tool outside this step")
    technique = choices(spec).get(req.skill) if req.skill else None
    if req.technique and req.technique != technique:
        raise ValueError("Technique outside this step")
    operation = (req.operation or "run") if req.tool else None
    if operation and operation not in spec.get("operations", {}).get(req.tool, [operation]):
        raise ValueError("Operation outside this step")
    with _journal(project) as db:
        rows = _current(db, stage)
        if any(e.get("reviewer") == req.actor for e in _entries(db, "unit")):
            raise ValueError("Reviewer cannot produce a unit in this project")
        states = _states(rows)
        old = rows.get(req.unit)
        if req.retry != (old["revision"] if old else None):
            raise ValueError("New ID or explicit retry of the current revision required")
        if old:
            limit += sum(g.get("revisions", 0) for g in _entries(db, "grant") if g["stage"] == stage)
            if old["revision"] > limit:
                raise ProductionPaused(f"Revision limit reached for {req.unit}")
            if (req.skill, req.tool, operation) != (old["skill"], old["tool"], old["operation"]):
                raise ValueError("Cannot change the identity of a unit")
        parents = set(req.requires)
        inputs = _resolve(req.inputs, parents, rows)
        if any(states.get(k) != "accepted" for k in parents):
            raise ValueError("Every parent must be accepted and current")
        ancestors = set(parents)
        pending = list(parents)
        while pending:
            for k in rows[pending.pop()]["parents"]:
                if k not in ancestors:
                    ancestors.add(k)
                    pending.append(k)
        if req.unit in ancestors:
            raise ValueError("Cyclic unit dependency")
        if req.skill:
            packet = skill_packet(req.skill, inputs, technique)
            if marker.get("visual_preview_stage"):
                from lib.visual_preview import assignment
                from lib.production_plan import load_plan
                packet.update(assignment(project, marker, stage, [req.skill], load_plan(project), unit=True))
            verify = packet["contract"]["verify"]
            revise = packet["contract"]["revise"]
        else:
            tool = _tool(req.tool)
            definition = contract(tool, operation)
            inputs = {**definition["dispatch"], **inputs}
            resolve_operation(tool, inputs, [operation])
            validate(definition["inputs"], inputs)
            if marker.get("visual_preview_stage"):
                from lib.visual_preview import guard_render
                guard_render(project, marker, tool, inputs)
            verify = definition["verify"]
            revise = definition["revise"]
        # Hash declared originals and local input paths, never output destinations.
        sources = set(req.source_files)
        for k in ("input_path", "audio_path", "video_path", "image_path", "subtitle_path", "source"):
            if isinstance(inputs.get(k), str) and len(inputs[k]) < 1024 and Path(inputs[k]).is_file():
                sources.add(inputs[k])
        row = _record(db, {}, unit=req.unit, stage=stage, revision=(req.retry or 0) + 1,
                      state="working", actor=req.actor, skill=req.skill, tool=req.tool, operation=operation,
                      technique=technique,
                      parents={k: rows[k]["revision"] for k in sorted(parents)}, inputs=inputs,
                      hashes=_hashes(sources), verify=verify, revise=revise)
    if req.skill:
        return {**packet, "unit": req.unit, "revision": row["revision"]}
    # Commit the working attempt first. A crash or ambiguous provider outcome
    # must never automatically replay a request or hold the accounting lock.
    try:
        result = execute_tool(project, req.tool, inputs)
        if not result.success:
            raise ValueError(result.error or "Tool failed")
        files = validate_result(definition, result.data, result.artifacts)
        # An explicit no-op may return the original file. It is already hashed
        # as an input and must not be claimed as a newly written deliverable.
        files = [f for f in files if str(Path(f).resolve()) not in row["hashes"]]
        return _submit(project, stage, row, result.data, files, cost_usd=result.cost_usd)
    except Exception as exc:
        with _journal(project) as db:
            if _current(db, stage)[req.unit] == row:
                _record(db, row, state="failed", error=str(exc))
        raise


def _submit(project, stage, row, output, files, **info):
    hashes = _hashes(files)
    if any(not Path(f).is_relative_to(project.resolve()) for f in hashes):
        raise ValueError("Store unit artifacts inside the project")
    with _journal(project) as db:
        rows = _current(db, stage)
        if rows[row["unit"]] != row or _states(rows)[row["unit"]] != "working":
            raise ValueError("Superseded attempt or changed input")
        record = _record(db, row, state="review", review_id=uuid4().hex, output=output, files=hashes,
                         hashes={**row["hashes"], **hashes}, **info)
    return review_packet(record)


def review_packet(row):
    # Do not send revision history, production dialogue or creator identity.
    packet = {k: row[k] for k in ("stage", "unit", "revision", "skill", "tool", "operation",
                                 "inputs", "output", "files", "verify")}
    # New submissions have an opaque identity, even with identical text in two
    # projects. Preserve the original digest for in-flight legacy submissions.
    if "review_id" in row:
        packet["review_id"] = row["review_id"]
    if row.get("technique"):
        packet["technique"] = row["technique"]
    return {**packet, "receipt": digest(packet)}


def run(project, message):
    """Single JSON/YAML interface for any host client."""
    action = message["action"]
    if action == "start":
        return start(project, {k: v for k, v in message.items() if k != "action"})
    _, stage, _ = _active(project)
    with _journal(project, readonly=True) as db:
        rows = _current(db, stage)
    name = message["unit"]
    row = rows[name]
    if type(message["revision"]) is not int or row["revision"] != message["revision"]:
        raise ValueError("Superseded revision")
    state = _states(rows)[name]
    if action == "submit" and row["skill"] and state == "working":
        if message["actor"] != row["actor"]:
            raise ValueError("Only the assigned creator may submit")
        validate_skill(row["skill"], message["output"])
        files = TypeAdapter(list[Text]).validate_python(message.get("files", []))
        return _submit(project, stage, row, message["output"], files)
    if action == "inspect" and state in {"review", "accepted"}:
        return review_packet(row)
    if action == "feedback":
        return {k: row[k] for k in ("unit", "revision", "evidence", "error", "revise") if k in row} | {"state": state}
    if action != "review" or state != "review" or message["receipt"] != review_packet(row)["receipt"]:
        raise ValueError("Review requires the current output receipt")
    if message.get("context") != "fresh":
        raise ValueError("Independent unit review requires a fresh context")
    reviewer = TypeAdapter(Text).validate_python(message["actor"])
    evidence = TypeAdapter(Text).validate_python(message["evidence"])
    if reviewer == row["actor"] or type(message["passed"]) is not bool:
        raise ValueError("Use a distinct reviewer and an explicit boolean verdict")
    with _journal(project) as db:
        current = _current(db, stage)
        if current[name] != row or _states(current)[name] != "review":
            raise ValueError("Review input changed")
        if any(reviewer in (entry["actor"], entry.get("reviewer")) for entry in _entries(db, "unit")):
            raise ValueError("Use an unused reviewer task ID")
        _record(db, row, state="accepted" if message["passed"] else "rejected",
                reviewer=reviewer, evidence=evidence)
    return summary(project, stage)
